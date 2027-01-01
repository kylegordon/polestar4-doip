"""catalogue/sessions.yaml, the session-request guard in the client, and ./p4 xscan."""
import os
import signal
import struct

import pytest
import yaml

from p4doip import cli, client, sessions, store
from p4doip.client import DoIP, ReadOnlyViolation, SessionRefused, blocked_reason, check_session_request, read_dids
from p4doip.sim import SimGateway

from conftest import REPO

CAR = {
    "1001": {"DD0A": "0d"},
    "1601": {"E4A9": "00", "DD0A": "0d"},
    "1212": {"F186": "01", "DD0A": "0d", "D900": "aa", "D905": "cc"},
    "1A01": {"F186": "01", "DD0A": "0d"},
}


@pytest.fixture(autouse=True)
def _fresh_cache():
    sessions.clear_cache()
    client._ASKED_IN.clear()
    yield
    sessions.clear_cache()
    client._ASKED_IN.clear()


@pytest.fixture
def sim():
    with SimGateway({t: dict(d) for t, d in CAR.items()}) as s:
        s.extended[0x1212] = {0xD901: bytes.fromhex("bb")}
        yield s
        assert {uds[0] for _, uds in s.seen} <= {0x22, 0x19, 0x3E, 0x10}
        assert all(uds in (b"\x10\x01", b"\x10\x03") and tgt == getattr(s, "xscanned", 0x1212) for tgt, uds in s.seen if uds[0] == 0x10)
        assert not [1 for tgt, uds in s.seen for did in read_dids(uds) if blocked_reason(tgt, did)], "a blocked read was sent"


@pytest.fixture
def c(sim, root):
    with DoIP("127.0.0.1", sim.port) as conn:
        yield conn


def write_sessions(root, text):
    """Into a real directory: the root fixture's catalogue is a symlink to the repo."""
    d = os.path.join(str(root), "catalogue")
    if os.path.islink(d):
        os.unlink(d)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "sessions.yaml"), "w") as f:
        f.write(text)
    sessions.clear_cache()


def session_requests(sim):
    return [(tgt, uds.hex()) for tgt, uds in sim.seen if uds[0] == 0x10]


def ext_records(root, tgt="1212"):
    files = list(root.glob("runs/*/ext-%s.jsonl" % tgt))
    assert len(files) == 1
    return store.read_jsonl(str(files[0]))


# -- the list ---------------------------------------------------------------
def test_repo_list_is_valid_and_names_known_modules_outside_the_never_list(root):
    listed = sessions.load()
    assert listed
    with open(os.path.join(REPO, "catalogue", "modules.yaml")) as f:
        known = {int(m["addr"], 16) for m in yaml.safe_load(f)}
    assert set(listed) <= known
    assert not set(listed) & set(sessions.BUILTIN_NEVER)


def test_missing_file_allows_no_module(root):
    d = root / "catalogue"
    d.unlink()
    d.mkdir()
    assert sessions.load() == {}
    assert "not listed" in sessions.refusal(0x1212)


@pytest.mark.parametrize("text, error", [
    ('- {module: "1301", approved: x, why: y}', "can never be listed"),
    ('- {module: "1212", approved: x, why: y}\n- {module: "1212", approved: x, why: y}', "duplicates"),
    ('- {module: "1212", why: y}', "approved is required"),
    ('- {module: "1212", approved: x}', "why is required"),
    ('- {module: 1212, approved: x, why: y}', "quoted hex"),
    ('- {module: "zz", approved: x, why: y}', "not hex"),
    ('- {module: "1212", approved: x, why: y, all: true}', "unknown keys"),
    ('{module: "1212"}', "must be a list"),
    ('- "1212"', "not a mapping"),
    ('- {module: "1212"', "cannot read"),
])
def test_a_bad_list_stops_the_tool(root, text, error):
    write_sessions(root, text)
    with pytest.raises(ValueError, match=error):
        sessions.load()


def test_never_list_wins_even_without_a_file_entry(root):
    for module in sessions.BUILTIN_NEVER:
        assert "can never" in sessions.refusal(module)


# -- the guard --------------------------------------------------------------
def test_the_never_list_is_exactly_this():
    """Spelled out, so a change to it cannot pass unnoticed. Only modules with evidence against them (owner 2026-12-27)."""
    assert set(sessions.BUILTIN_NEVER) == {0x1301}


def test_an_address_outside_the_list_is_refused(root):
    """Every module but the never-list is approved since 2026-12-27 (owner, by name), so the unlisted case uses an address no module has."""
    assert 0x1999 not in sessions.load()
    assert "not listed" in sessions.refusal(0x1999)


@pytest.mark.parametrize("target", ["1FFF", "E400", "E000"])
def test_a_broadcast_address_is_refused_even_if_listed(root, target):
    write_sessions(root, '- {module: "%s", approved: x, why: y}' % target)
    for uds in (b"\x10\x03", b"\x10\x01"):
        with pytest.raises(SessionRefused, match="broadcast"):
            check_session_request(int(target, 16), uds)


def test_session_refusal_is_a_read_only_violation():
    assert issubclass(SessionRefused, ReadOnlyViolation)


def test_listed_module_can_be_asked_in_and_out(sim, c):
    r = c.session(0x1212, True)
    assert r.status == "ok" and r.data[:2] == b"\x50\x03"
    assert c.read_did(0x1212, 0xF186).payload == b"\x03"
    assert c.session(0x1212, False).status == "ok"
    assert c.read_did(0x1212, 0xF186).payload == b"\x01"
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]


@pytest.mark.parametrize("target", [0x1999, 0x1301, 0x1FFF, 0xE400, 0xE000])
def test_unlisted_never_listed_and_broadcast_targets_are_refused(sim, c, target):
    for extended in (True, False):
        with pytest.raises(ReadOnlyViolation):
            c.session(target, extended)
    assert sim.seen == []


@pytest.mark.parametrize("uds", ["1002", "1004", "1083", "1081", "100300", "10", "", "1101", "2701", "2e2b2400", "3101ff00", "22d900", "3e00"])
def test_only_the_two_exact_requests_pass_as_session_requests(sim, c, uds):
    with pytest.raises(SessionRefused):
        check_session_request(0x1212, bytes.fromhex(uds))
    with pytest.raises(ReadOnlyViolation):
        c.request(0x1212, bytes.fromhex(uds), session=True)
    assert sim.seen == []


def test_session_request_is_refused_on_the_ordinary_read_path(sim, c):
    for uds in ("1003", "1001"):
        with pytest.raises(ReadOnlyViolation):
            c.request(0x1212, bytes.fromhex(uds))
        with pytest.raises(ReadOnlyViolation):
            c.request_all(0x1FFF, bytes.fromhex(uds), window=0.1)
    assert sim.seen == []


def test_a_list_edit_takes_the_module_out(sim, c, root):
    write_sessions(root, '- {module: "1A30", approved: x, why: y}')
    with pytest.raises(SessionRefused, match="not listed"):
        c.session(0x1212, True)
    assert sim.seen == []


# -- xscan ------------------------------------------------------------------
def test_xscan_finds_what_only_the_extended_session_answers_and_leaves_it(p4, root, sim):
    p4("scan", "1212", "--ranges", "D900-D905")
    out = p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert "new D901 bb (default: NRC 31)" in out
    assert "1 answer only there, 0 answer only in the default session" in out
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]
    assert sim.session[0x1212] == 1
    recs = ext_records(root)
    assert {r["did"]: r["status"] for r in recs if "did" in r} == {
        "D900": "ok", "D901": "ok", "D902": "nrc", "D903": "nrc", "D904": "nrc", "D905": "ok"}
    assert [r["event"] for r in recs if "event" in r] == ["enter", "leave", "dtc-after"]
    assert recs[-2]["session"] == "01" and recs[-1]["dtc_after"] == recs[0]["dtc_before"]
    assert "back in the default session (F186 reads 01); fault codes unchanged (supported list refused before and after: not compared)" in out
    # the default-session scan store is untouched: D901 is still not a known DID there
    assert 0xD901 not in store.known_ok(0x1212)


def test_xscan_resumes_without_reading_again(p4, root, sim):
    p4("xscan", "1212", "--ranges", "D900-D902", "--timeout", "0.05")
    sim.seen.clear()
    p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    reads = [uds.hex() for tgt, uds in sim.seen if tgt == 0x1212 and uds[0] == 0x22 and uds.hex() not in ("22f186", "22dd0a")]
    assert reads == ["22d903", "22d904", "22d905"]
    sim.seen.clear()
    assert "nothing left" in p4("xscan", "1212", "--ranges", "D900-D905")
    assert sim.seen == []


@pytest.mark.parametrize("target, why", [("1999", "not listed"), ("1301", "can never"), ("1FFF", "broadcast")])
def test_xscan_refuses_other_modules_before_connecting(p4, sim, target, why):
    with pytest.raises(SystemExit, match=why):
        p4("xscan", target, "--ranges", "D900-D905")
    assert sim.seen == []


@pytest.mark.parametrize("gear", ["01", "02", "03", None])
def test_xscan_refuses_unless_the_car_reads_park(p4, sim, gear):
    if gear is None:
        del sim.modules[0x1601][0xE4A9]
    else:
        sim.set(0x1601, 0xE4A9, gear)
    with pytest.raises(SystemExit, match="does not read Park"):
        p4("xscan", "1212", "--ranges", "D900-D905")
    assert session_requests(sim) == []


def test_xscan_refuses_a_module_whose_session_cannot_be_read(p4, sim):
    del sim.modules[0x1212][0xF186]
    with pytest.raises(SystemExit, match="cannot be checked"):
        p4("xscan", "1212", "--ranges", "D900-D905")
    assert session_requests(sim) == []


def test_xscan_records_a_refusal_by_the_module(p4, root, sim):
    sim.session_nrc[0x1212] = 0x22
    with pytest.raises(SystemExit, match="did not enter the extended session: NRC 22"):
        p4("xscan", "1212", "--ranges", "D900-D905")
    recs = ext_records(root)
    assert [(r["event"], r.get("status")) for r in recs if "event" in r][0] == ("enter", "nrc")
    assert not [r for r in recs if "did" in r]
    assert session_requests(sim)[-1] == (0x1212, "1001")


def test_xscan_repeats_a_block_read_after_the_session_was_lost(p4, root, sim, monkeypatch):
    monkeypatch.setattr("p4doip.cli.XSCAN_BLOCK", 3)
    sim.session_drops[0x1212] = 2  # falls back to the default session during the first block
    out = p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert "new D901 bb" in out
    recs = ext_records(root)
    assert [r["did"] for r in recs if "did" in r] == ["D900", "D901", "D902", "D903", "D904", "D905"]
    assert [r["event"] for r in recs if "event" in r] == ["enter", "session-lost", "enter", "leave", "dtc-after"]
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1003"), (0x1212, "1001")]


def test_xscan_gives_up_when_the_session_keeps_dropping(p4, root, sim, monkeypatch):
    monkeypatch.setattr("p4doip.cli.XSCAN_BLOCK", 3)
    monkeypatch.setattr("p4doip.cli.XSCAN_MAX_LOSSES", 1)
    real = sim._uds

    def dropping(addr, uds):  # every read puts the module back in the default session
        out = real(addr, uds)
        if uds[:1] == b"\x22" and uds[1:3] != b"\xf1\x86":
            sim.session[addr] = 1
        return out
    monkeypatch.setattr(sim, "_uds", dropping)
    with pytest.raises(SystemExit, match="giving up"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert not [r for r in ext_records(root) if "did" in r]
    assert session_requests(sim)[-1] == (0x1212, "1001")


def test_xscan_stops_and_marks_suspects_when_the_module_goes_silent(p4, root, sim):
    sim.knockout.add((0x1212, 0xD902))
    with pytest.raises(SystemExit, match="stopped answering near DID D906 in the extended session"):
        p4("xscan", "1212", "--ranges", "D900-D90F", "--timeout", "0.05")
    recs = [r for r in ext_records(root) if "did" in r]
    # D900 and D901 answered, but the session was never checked after them: not recorded, read again next time
    # ...except D901, the last answer before the silence, which is a suspect with the unanswered reads
    assert [(r["did"], r["status"]) for r in recs] == [(d, "suspect") for d in ("D901", "D902", "D903", "D904", "D905", "D906")]
    assert session_requests(sim)[-1] == (0x1212, "1001")
    sim.silent.clear()
    sim.knockout.clear()
    sim.seen.clear()
    sim.session[0x1212] = 1  # the simulator has no timer: a real module falls back by itself
    p4("xscan", "1212", "--ranges", "D900-D90F", "--timeout", "0.05")
    reads = {uds.hex() for tgt, uds in sim.seen if tgt == 0x1212 and uds[0] == 0x22}
    assert not reads & {"22d902", "22d903", "22d904", "22d905", "22d906"}
    assert {"22d900", "22d907", "22d90f"} <= reads and "22d901" not in reads
    sim.seen.clear()
    p4("xscan", "1212", "--ranges", "D900-D90F", "--timeout", "0.05", "--rescan")
    reads = {uds.hex() for tgt, uds in sim.seen if tgt == 0x1212 and uds[0] == 0x22}
    assert "22d900" in reads and not reads & {"22d902", "22d903", "22d904", "22d905", "22d906"}


def test_xscan_marks_suspects_when_the_module_goes_silent_at_the_end_of_a_block(p4, root, sim):
    sim.knockout.add((0x1212, 0xD904))  # two unanswered reads, then the session read goes unanswered too
    with pytest.raises(SystemExit, match="stopped answering near DID D905"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    recs = ext_records(root)
    assert [(r["did"], r["status"]) for r in recs if "did" in r] == [("D903", "suspect"), ("D904", "suspect"), ("D905", "suspect")]
    assert "session-lost" not in [r.get("event") for r in recs]


def test_xscan_honours_suspects_from_an_earlier_day_and_hazards_from_ordinary_scans(p4, root, sim):
    day = root / "runs" / "2026-01-01"
    day.mkdir(parents=True)
    store.append_jsonl(str(day / "ext-1212.jsonl"), {"t": "2026-01-01T10:00:00", "tgt": "1212", "did": "D902", "status": "suspect"})
    store.append_jsonl(str(day / "scan-1212.jsonl"), {"t": "2026-01-01T10:00:00", "tgt": "1212", "did": "D903", "status": "hazard", "why": "test"})
    store.append_jsonl(str(day / "scan-1212.jsonl"), {"t": "2026-01-01T10:00:01", "tgt": "1212", "did": "D904", "status": "suspect", "why": "test"})
    for extra in ((), ("--rescan",)):
        sim.seen.clear()
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", *extra)
        reads = [uds.hex() for tgt, uds in sim.seen if tgt == 0x1212 and uds[0] == 0x22 and uds.hex() not in ("22f186", "22dd0a")]
        assert reads == ["22d900", "22d901", "22d905"]


def test_xscan_leaves_the_session_when_interrupted(p4, root, sim, monkeypatch):
    real = DoIP.read_did

    def interrupted(self, target, did, timeout=1.0):
        if did == 0xD902:
            raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", interrupted)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]
    recs = ext_records(root)
    assert recs[-2]["event"] == "leave" and recs[-2]["session"] == "01"
    assert not [r for r in recs if "did" in r]


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_xscan_leaves_the_session_on_every_stop_signal(p4, root, sim, monkeypatch, sig):
    before = [signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)]
    real, real_session = DoIP.read_did, DoIP.session

    def terminated(self, target, did, timeout=1.0):
        if did == 0xD902:
            os.kill(os.getpid(), sig)
        return real(self, target, did, timeout)

    def stopped_again(self, target, extended, timeout=2.0):
        if not extended:  # a second stop while leaving must not cut it short
            for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                os.kill(os.getpid(), s)
        return real_session(self, target, extended, timeout)
    monkeypatch.setattr(DoIP, "read_did", terminated)
    monkeypatch.setattr(DoIP, "session", stopped_again)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert session_requests(sim)[-1] == (0x1212, "1001")
    assert [r["event"] for r in ext_records(root) if "event" in r] == ["enter", "leave", "dtc-after"]
    assert [signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)] == before


def test_xscan_sends_10_01_even_if_the_request_to_enter_is_cut_short(p4, root, sim, monkeypatch):
    real = DoIP.session

    def cut(self, target, extended, timeout=2.0):
        r = real(self, target, extended, timeout)
        if extended:
            raise KeyboardInterrupt
        return r
    monkeypatch.setattr(DoIP, "session", cut)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]
    assert sim.session[0x1212] == 1


def test_xscan_leaves_the_session_when_the_gateway_refuses_a_read(p4, root, sim):
    sim.ignore.add((0x1212, 0xD901))
    sim.nack_dids.add((0x1212, 0xD902))
    with pytest.raises(SystemExit, match="was refused by the gateway"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert session_requests(sim)[-1] == (0x1212, "1001")
    # the read that went unanswered before the refusal, the one before it and the refused one are not sent again
    assert sorted((r["did"], r["status"]) for r in ext_records(root) if "did" in r) == [(d, "suspect") for d in ("D900", "D901", "D902")]


def test_xscan_never_repeats_a_read_that_dropped_the_connection(p4, root, sim):
    sim.knockout.add((0x1212, 0xD902))
    sim.knockout_drop.add((0x1212, 0xD902))
    with pytest.raises(SystemExit, match="dropped the connection"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [uds.hex() for _, uds in sim.seen].count("22d902") == 1
    assert ("D902", "suspect") in [(r.get("did"), r.get("status")) for r in ext_records(root)]
    assert session_requests(sim)[-1] == (0x1212, "1001")
    sim.silent.clear()
    sim.session[0x1212] = 1


def test_xscan_marks_suspects_when_stopped_after_the_module_went_silent(p4, root, sim, monkeypatch):
    sim.knockout.add((0x1212, 0xD901))
    real = DoIP.read_did

    def interrupted(self, target, did, timeout=1.0):
        if did == 0xD903:
            raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", interrupted)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [(r["did"], r["status"]) for r in ext_records(root) if "did" in r] == [(d, "suspect") for d in ("D900", "D901", "D902", "D903")]
    sim.silent.clear()
    sim.session[0x1212] = 1


def test_xscan_asks_for_the_session_once_even_if_the_connection_drops(p4, root, sim, monkeypatch):
    from p4doip.client import ConnectionLost
    real = DoIP.session
    asked = []

    def dropped(self, target, extended, timeout=2.0):
        if extended:
            asked.append(target)
            raise ConnectionLost("test")
        return real(self, target, extended, timeout)
    monkeypatch.setattr(DoIP, "session", dropped)
    with pytest.raises(SystemExit, match="connection dropped while asking 1212"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert asked == [0x1212]
    assert session_requests(sim) == [(0x1212, "1001")]


def test_xscan_does_not_enter_again_once_the_car_has_left_park(p4, root, sim, monkeypatch):
    monkeypatch.setattr("p4doip.cli.XSCAN_BLOCK", 3)
    real = sim._uds

    def driven_off(addr, uds):  # the first DID read in the session: the car leaves Park and the session drops
        out = real(addr, uds)
        if addr == 0x1212 and uds == bytes.fromhex("22d900"):
            sim.session[addr] = 1
            sim.set(0x1601, 0xE4A9, "03")
        return out
    monkeypatch.setattr(sim, "_uds", driven_off)
    with pytest.raises(SystemExit, match="does not read Park"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [r for r in session_requests(sim) if r[1] == "1003"] == [(0x1212, "1003")]
    assert not [r for r in ext_records(root) if "did" in r]


def test_xscan_refuses_a_module_not_in_the_default_session(p4, sim):
    sim.session[0x1212] = 3
    with pytest.raises(SystemExit, match="reads 03, not 01"):
        p4("xscan", "1212", "--ranges", "D900-D905")
    assert session_requests(sim) == []


def test_xscan_stops_if_the_module_accepts_but_stays_in_the_default_session(p4, root, sim, monkeypatch):
    real = sim._uds

    def stuck(addr, uds):
        out = real(addr, uds)
        if uds == b"\x10\x03":
            sim.session[addr] = 1
        return out
    monkeypatch.setattr(sim, "_uds", stuck)
    with pytest.raises(SystemExit, match="accepted 10 03 but"):
        p4("xscan", "1212", "--ranges", "D900-D905")
    assert not [r for r in ext_records(root) if "did" in r]
    assert session_requests(sim)[-1] == (0x1212, "1001")


def test_xscan_waits_for_a_module_that_changes_session_late(p4, root, sim, capsys):
    """1650 on 2026-12-28: F186 read 01 just after 10 03 was accepted, and 03 just after 10 01."""
    sim.session_slow[0x1212] = 0.5
    p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    got = {r["did"]: r["status"] for r in ext_records(root) if "did" in r}
    assert got["D901"] == "ok" and len(got) == 6   # D901 answers only in the extended session
    assert [r["session"] for r in ext_records(root) if r.get("event") == "leave"] == ["01"]
    assert "WARNING" not in capsys.readouterr().err
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]   # each asked once, however long it takes


def test_xscan_gives_up_on_a_module_that_changes_session_too_late(p4, root, sim, monkeypatch, capsys):
    monkeypatch.setattr(cli, "XSCAN_LATE_S", 0.3)
    sim.session_slow[0x1212] = 60
    with pytest.raises(SystemExit, match="accepted 10 03 but"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert not [r for r in ext_records(root) if "did" in r]
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]
    assert "WARNING: 1212 never read session 03" in capsys.readouterr().err


def test_xscan_stopped_while_the_module_is_still_entering_leaves_it_in_the_default_session(p4, root, sim, monkeypatch):
    """The stop comes at the first F186 read after 10 03. A 10 01 and a check straight away would read 01 and miss the late entry."""
    monkeypatch.setattr(cli, "XSCAN_LATE_S", 1.0)
    sim.session_slow[0x1212] = 0.5
    real, asked = cli.time.sleep, []

    def stop(s):
        if not asked and session_requests(sim):
            asked.append(1)
            raise KeyboardInterrupt
        real(s)
    monkeypatch.setattr(cli.time, "sleep", stop)
    with pytest.raises((KeyboardInterrupt, SystemExit)):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert asked
    leave = [r for r in ext_records(root) if r.get("event") == "leave"]
    assert leave[-1]["session"] == "01"
    assert not sim._changing[0x1212]   # nothing was still to come when the check read 01
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]


def test_xscan_waits_out_a_request_to_enter_whose_answer_was_lost(p4, root, sim, monkeypatch):
    """The module got 10 03 and acts on it late; its answer never came. Leaving must not check before it has acted."""
    monkeypatch.setattr(cli, "XSCAN_LATE_S", 1.0)
    sim.session_slow[0x1212] = 0.5
    real = DoIP.session

    def lost(self, target, extended, *a, **kw):
        r = real(self, target, extended, *a, **kw)
        return client.Result("timeout") if extended else r
    monkeypatch.setattr(DoIP, "session", lost)
    with pytest.raises(SystemExit, match="did not enter the extended session"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [r["session"] for r in ext_records(root) if r.get("event") == "leave"] == ["01"]
    assert not sim._changing[0x1212]


def test_xscan_counts_the_wait_from_the_answer_to_the_request_to_enter(p4, root, sim, monkeypatch):
    """The answer itself took longer than the whole wait; the scan is then stopped before 03 was read."""
    monkeypatch.setattr(cli, "XSCAN_LATE_S", 1.0)
    sim.session_slow[0x1212] = 1.7
    real, sleep, asked = DoIP.session, cli.time.sleep, []

    def slow(self, target, extended, *a, **kw):
        r = real(self, target, extended, *a, **kw)
        if extended:
            sleep(1.2)
        return r

    def stop(s):
        if not asked and session_requests(sim):
            asked.append(1)
            raise KeyboardInterrupt
        sleep(s)
    monkeypatch.setattr(DoIP, "session", slow)
    monkeypatch.setattr(cli.time, "sleep", stop)
    with pytest.raises((KeyboardInterrupt, SystemExit)):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert asked
    # in the session by the time 10 01 went out, so the check waited for the module to leave it
    assert [new for _, new in sim._changing[0x1212]] in ([], [1])


def test_xscan_never_stores_a_serial(p4, root, sim):
    sim.extended[0x1212][0xF18C] = bytes.fromhex("12345678")
    out = p4("xscan", "1212", "--ranges", "F18C", "--timeout", "0.05")
    rec = [r for r in ext_records(root) if r.get("did") == "F18C"][0]
    assert rec["status"] == "ok" and rec["data"] == "00000000"
    assert "12345678" not in out


def test_xscan_skips_blocked_and_caution_reads(p4, root, sim):
    d = os.path.join(str(root), "catalogue")
    os.unlink(d)
    os.makedirs(d)
    with open(os.path.join(d, "sessions.yaml"), "w") as f:
        f.write('- {module: "1212", approved: x, why: y}\n')
    with open(os.path.join(d, "hazards.yaml"), "w") as f:
        f.write('- {module: "1212", did: "D903", action: block, why: test}\n- {module: "1212", did: "D904", action: caution, why: test}\n')
    from p4doip import hazards
    hazards.clear_cache()
    try:
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    finally:
        hazards.clear_cache()
    assert [r["did"] for r in ext_records(root) if "did" in r] == ["D900", "D901", "D902", "D905"]


def test_xscan_stops_and_marks_the_unanswered_reads_when_the_module_comes_back_out_of_the_session(p4, root, sim):
    """A read that restarts the module: it answers again, in the default session. Never repeat that read."""
    sim.ignore.add((0x1212, 0xD901))
    sim.session_drops[0x1212] = 2  # the usage mode read before entering, then D900
    with pytest.raises(SystemExit, match="left the extended session in block D900-D905 with 1 reads unanswered"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    recs = ext_records(root)
    # the unanswered read, the one before it, and the last read of the block
    assert [(r["did"], r["status"]) for r in recs if "did" in r] == [("D900", "suspect"), ("D901", "suspect"), ("D905", "suspect")]
    assert [uds.hex() for _, uds in sim.seen].count("22d901") == 1
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]


def test_xscan_does_not_blame_reads_when_the_whole_car_stops_answering(p4, root, sim, monkeypatch):
    real = sim._handle

    def asleep(ptype, p):
        out = real(ptype, p)
        if ptype == 0x8001 and p[4:] == bytes.fromhex("22d902"):
            sim.silent.update({0x1212, 0x1001, 0x1601})
            return real(ptype, p)[:1]
        return out
    monkeypatch.setattr(sim, "_handle", asleep)
    with pytest.raises(SystemExit, match="the car stopped answering"):
        p4("xscan", "1212", "--ranges", "D900-D90F", "--timeout", "0.05")
    assert not [r for r in ext_records(root) if "did" in r]


@pytest.mark.parametrize("others, alone", [({0x1601}, True), (set(), False)])
def test_xscan_of_the_gateway_marks_reads_for_their_own_test_when_nothing_else_answers(p4, root, sim, monkeypatch, capsys, others, alone):
    write_sessions(root, '- {module: "1001", approved: "test", why: "test"}\n')
    sim.set(0x1001, 0xF186, "01")
    sim.xscanned = 0x1001
    real = sim._handle

    def quiet(ptype, p):
        if ptype == 0x8001 and p[4:] == bytes.fromhex("22d902"):
            sim.silent.update({0x1001} | others)
        return real(ptype, p)
    monkeypatch.setattr(sim, "_handle", quiet)
    with pytest.raises(SystemExit, match="no other module answers either" if alone else "the gateway still answers"):
        p4("xscan", "1001", "--ranges", "D900-D90F", "--timeout", "0.05")
    marked = [r for r in ext_records(root, "1001") if r.get("status") == "suspect"]
    assert "D902" in [r["did"] for r in marked]
    assert {r.get("test") for r in marked} == ({"alone"} if alone else {None})
    err = capsys.readouterr().err
    assert ("./p4 scan 1001 --ranges" in err) == alone
    sim.silent.clear()
    monkeypatch.setattr(sim, "_handle", real)
    sim.session.clear()
    sim.seen.clear()
    p4("xscan", "1001", "--ranges", "D902", "--rescan", "--timeout", "0.05")
    assert "22d902" not in [uds.hex() for _, uds in sim.seen]  # still waiting for its own test
    p4("scan", "1001", "--ranges", "D902", "--paced", "0", "--rescan")  # its own test: refused, so answered
    p4("xscan", "1001", "--ranges", "D902", "--rescan", "--timeout", "0.05")
    assert [uds.hex() for _, uds in sim.seen].count("22d902") == (2 if alone else 1)  # only a cleared "alone" is read again


def test_xscan_of_the_gateway_that_drops_the_connection_gives_the_test_command(p4, root, sim, capsys):
    write_sessions(root, '- {module: "1001", approved: "test", why: "test"}\n')
    sim.set(0x1001, 0xF186, "01")
    sim.xscanned = 0x1001
    sim.drop_on.add(bytes.fromhex("22d902"))
    with pytest.raises(SystemExit, match="until their own test has had an answer"):
        p4("xscan", "1001", "--ranges", "D900-D90F", "--timeout", "0.05")
    marked = {r["did"]: r.get("test") for r in ext_records(root, "1001") if r.get("status") == "suspect"}
    assert "D902" in marked and set(marked.values()) == {"alone"}
    assert "D902" in capsys.readouterr().err.split("--ranges ")[1].split()[0]


def test_xscan_refuses_without_a_fault_code_baseline(p4, sim, monkeypatch):
    real = sim._uds
    monkeypatch.setattr(sim, "_uds", lambda addr, uds: b"\x7f\x19\x31" if uds[:2] == b"\x19\x02" else real(addr, uds))
    with pytest.raises(SystemExit, match="stored fault codes of 1212 could not be read first"):
        p4("xscan", "1212", "--ranges", "D900-D905")
    assert session_requests(sim) == []


def test_xscan_fails_when_the_fault_codes_changed(p4, root, sim, monkeypatch):
    real = sim._uds
    monkeypatch.setattr(sim, "_uds", lambda addr, uds: real(addr, uds) + (b"\xc1\x23\x45\x08" if uds[:2] == b"\x19\x02" and sim.session.get(0x1212) == 1 and (0x1212, b"\x10\x01") in sim.seen else b""))
    with pytest.raises(SystemExit, match="stored fault codes differ after the scan"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")


def test_xscan_fails_when_the_module_does_not_come_back_to_the_default_session(p4, root, sim, monkeypatch, capsys):
    real = sim._uds

    def stays(addr, uds):
        out = real(addr, uds)
        if uds == b"\x10\x01":
            sim.session[addr] = 3
        return out
    monkeypatch.setattr(sim, "_uds", stays)
    with pytest.raises(SystemExit, match="reads session 03 after 10 01"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert "not confirmed back in the default session" in capsys.readouterr().err
    sim.session[0x1212] = 1


@pytest.mark.parametrize("text", ["[]", '- {module: "1212"'])
def test_xscan_leaves_even_if_the_list_is_edited_or_broken_meanwhile(p4, root, sim, monkeypatch, text):
    real = DoIP.read_did

    def edited(self, target, did, timeout=1.0):
        if did == 0xD902:
            write_sessions(root, text)
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", edited)
    p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]


def test_xscan_still_warns_when_the_request_to_leave_fails(p4, root, sim, monkeypatch, capsys):
    real = DoIP.session

    def fails(self, target, extended, timeout=2.0):
        if not extended:
            raise SessionRefused("test")
        return real(self, target, extended, timeout)
    monkeypatch.setattr(DoIP, "session", fails)
    with pytest.raises(SystemExit, match="could not finish leaving the extended session on 1212"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert "not confirmed back in the default session" in capsys.readouterr().err
    assert session_requests(sim) == [(0x1212, "1003")]


def test_xscan_fails_when_a_fault_code_list_went_unanswered_both_times(p4, root, sim, monkeypatch):
    sim.supported[0x1212] = [bytes.fromhex("d1234508")]
    real = sim._handle
    monkeypatch.setattr(sim, "_handle", lambda ptype, p: real(ptype, p)[:1] if ptype == 0x8001 and p[4:6] == b"\x19\x0a" else real(ptype, p))
    with pytest.raises(SystemExit, match="supported fault codes could not be compared"):
        p4("xscan", "1212", "--ranges", "D900-D901", "--timeout", "0.05")


def test_xscan_blames_the_read_before_the_silence_even_after_an_earlier_harmless_timeout(p4, root, sim):
    sim.ignore.add((0x1212, 0xD901))       # simply unanswered; the module carries on
    real = sim._uds

    def dies_after(addr, uds):             # D907 answers, then the module is gone
        out = real(addr, uds)
        if addr == 0x1212 and uds == bytes.fromhex("22d907"):
            sim.silent.add(0x1212)
        return out
    sim._uds = dies_after
    with pytest.raises(SystemExit, match="stopped answering"):
        p4("xscan", "1212", "--ranges", "D900-D90F", "--timeout", "0.05")
    suspects = [r["did"] for r in ext_records(root) if r.get("status") == "suspect"]
    assert "D907" in suspects and {"D908", "D909", "D90A", "D90B", "D90C"} <= set(suspects)
    sim.silent.clear()
    sim.session[0x1212] = 1


def test_xscan_blames_the_read_in_flight_when_stopped_during_it(p4, root, sim, monkeypatch):
    real = DoIP.read_did

    def interrupted(self, target, did, timeout=1.0):
        if did == 0xD902:
            sim.silent.add(0x1212)  # this read silences the module, and the stop lands while it waits
            raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", interrupted)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [r["did"] for r in ext_records(root) if r.get("status") == "suspect"] == ["D901", "D902"]
    sim.silent.clear()
    sim.session[0x1212] = 1


def test_xscan_blames_the_block_when_stopped_during_the_session_check(p4, root, sim, monkeypatch):
    sim.knockout.add((0x1212, 0xD904))
    real = DoIP.read_did
    state = {"entered": 0}

    def interrupted(self, target, did, timeout=1.0):
        if did == 0xF186:
            state["entered"] += 1
            if state["entered"] == 3:  # before, after entering, then the check after the block
                raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", interrupted)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [r["did"] for r in ext_records(root) if r.get("status") == "suspect"] == ["D903", "D904", "D905"]
    sim.silent.clear()
    sim.session[0x1212] = 1


def test_xscan_blames_the_last_read_when_stopped_after_a_block_that_was_answered_in_full(p4, root, sim, monkeypatch):
    real = DoIP.read_did
    state = {"checks": 0}

    def interrupted(self, target, did, timeout=1.0):
        if did == 0xF186:
            state["checks"] += 1
            if state["checks"] == 3:  # the check after the block
                sim.silent.add(0x1212)
                raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", interrupted)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [r["did"] for r in ext_records(root) if r.get("status") == "suspect"] == ["D905"]
    sim.silent.clear()
    sim.session[0x1212] = 1


def test_xscan_stops_when_the_connection_drops_at_the_check_after_a_block(p4, root, sim, monkeypatch):
    real = DoIP.read_did
    state = {"checks": 0}

    def dropped(self, target, did, timeout=1.0):
        if did == 0xF186:
            state["checks"] += 1
            if state["checks"] == 3:
                self._lost("test")
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", dropped)
    with pytest.raises(SystemExit, match="dropped the connection"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert {(r["did"], r["status"]) for r in ext_records(root) if "did" in r} == {("D905", "suspect")}
    assert [uds.hex() for _, uds in sim.seen].count("22d905") == 1
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]


@pytest.mark.parametrize("block, every", [(3, 1e9), (100, 0.0)])
def test_xscan_stops_when_the_car_leaves_park_with_the_session_still_held(p4, root, sim, monkeypatch, block, every):
    """Once through the check after each block, once through the timed check inside a block."""
    monkeypatch.setattr("p4doip.cli.XSCAN_BLOCK", block)
    monkeypatch.setattr("p4doip.cli.XSCAN_PARK_S", every)
    real = sim._uds

    def driven_off(addr, uds):
        if addr == 0x1212 and uds == bytes.fromhex("22d902"):
            sim.set(0x1601, 0xE4A9, "03")
        return real(addr, uds)
    monkeypatch.setattr(sim, "_uds", driven_off)
    with pytest.raises(SystemExit, match="does not read Park"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert "22d903" not in [uds.hex() for _, uds in sim.seen]
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]


def test_xscan_repeats_a_block_that_drops_the_session_only_once(p4, root, sim, monkeypatch):
    real = sim._uds

    def drops(addr, uds):
        out = real(addr, uds)
        if addr == 0x1212 and uds == bytes.fromhex("22d905"):
            sim.session[addr] = 1
        return out
    monkeypatch.setattr(sim, "_uds", drops)
    with pytest.raises(SystemExit, match="twice in block D900-D905"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [uds.hex() for _, uds in sim.seen].count("22d905") == 2


def test_xscan_records_the_read_when_the_connection_drops_and_the_gateway_stays_away(p4, root, sim, monkeypatch):
    from p4doip import cli
    real, real_connect = DoIP.read_did, cli.connect
    state = {"checks": 0, "gone": False}

    def dropped(self, target, did, timeout=1.0):
        if did == 0xF186:
            state["checks"] += 1
            if state["checks"] == 3:
                state["gone"] = True
                self._lost("test")
        return real(self, target, did, timeout)

    def connect(*a, **kw):
        if state["gone"]:
            raise SystemExit("cannot connect")
        return real_connect(*a, **kw)
    monkeypatch.setattr(DoIP, "read_did", dropped)
    monkeypatch.setattr(cli, "connect", connect)
    with pytest.raises(SystemExit, match="could not|stopped answering"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    recs = ext_records(root)
    assert [(r["did"], r["status"]) for r in recs if "did" in r] == [("D905", "suspect")]
    assert [r["event"] for r in recs if "event" in r] == ["enter", "leave"] and recs[-1]["status"] == "failed"


def test_xscan_records_the_read_in_flight_when_stopped_and_the_gateway_is_gone(p4, root, sim, monkeypatch, capsys):
    from p4doip import cli
    real, real_connect = DoIP.read_did, cli.connect
    state = {"gone": False}

    def stopped(self, target, did, timeout=1.0):
        if did == 0xD902:
            state["gone"] = True
            self.close()
            raise KeyboardInterrupt
        return real(self, target, did, timeout)

    def connect(*a, **kw):
        if state["gone"]:
            raise SystemExit("cannot connect")
        return real_connect(*a, **kw)
    monkeypatch.setattr(DoIP, "read_did", stopped)
    monkeypatch.setattr(cli, "connect", connect)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [(r["did"], r["status"]) for r in ext_records(root) if "did" in r] == [("D901", "suspect"), ("D902", "suspect")]
    err = capsys.readouterr().err
    assert "stopped at DID D902 with the connection or the gateway gone" in err and "not confirmed back in the default session" in err


def test_a_stopped_link_tries_to_reconnect_only_once(monkeypatch):
    from types import SimpleNamespace
    from p4doip import cli
    tries, waits = [], []

    def refuse(self):
        tries.append(1)
        raise client.ConnectionLost("test")
    monkeypatch.setattr(DoIP, "connect", refuse)
    monkeypatch.setattr(cli.time, "sleep", waits.append)
    link = object.__new__(cli.Link)
    link.args, link.hurry = SimpleNamespace(host="127.0.0.1", port=1, retries=3, retry_wait=5.0), True
    link.c = DoIP("127.0.0.1", 1)
    with pytest.raises(SystemExit, match="cannot connect"):
        link.do("read_did", 0x1212, 0xF186)
    assert len(tries) == 1 and not waits


def test_a_module_already_asked_in_still_needs_the_list_to_be_asked_in_again(sim, c, root):
    c.session(0x1212, True)
    write_sessions(root, "[]")
    with pytest.raises(SessionRefused, match="not listed"):
        c.session(0x1212, True)
    assert c.session(0x1212, False).status == "ok"


@pytest.mark.parametrize("answered", [True, False])
def test_xscan_records_the_read_before_the_one_that_noticed_the_drop(p4, root, sim, monkeypatch, answered):
    real = DoIP.read_did
    if not answered:
        sim.ignore.add((0x1212, 0xD901))

    def dropped(self, target, did, timeout=1.0):
        if did == 0xD902:
            self._lost("test")
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", dropped)
    monkeypatch.setattr("p4doip.cli.Link.do", lambda self, *a, **kw: (_ for _ in ()).throw(SystemExit("cannot connect"))
                        if self.c.sock is None else getattr(self.c, a[0])(*a[1:], **kw))
    with pytest.raises(SystemExit):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    want = ["D901", "D902"] if answered else ["D900", "D901", "D902"]
    assert [r["did"] for r in ext_records(root) if r.get("status") == "suspect"] == want


@pytest.mark.parametrize("park_every", [1e9, 0.0])
def test_xscan_stops_when_the_connection_drops_at_a_check_inside_a_block(p4, root, sim, monkeypatch, park_every):
    """At the check after five unanswered reads, and at the timed Park check."""
    monkeypatch.setattr("p4doip.cli.XSCAN_PARK_S", park_every)
    for did in range(0xD902, 0xD907):
        sim.ignore.add((0x1212, did))
    real_tp, real_read, state = DoIP.tester_present, DoIP.read_did, {"in": False, "dropped": False}

    def drop_once(self):
        if state["in"] and not state["dropped"]:
            state["dropped"] = True
            self._lost("test")

    def tester_present(self, target, *a, **kw):
        if park_every:
            drop_once(self)
        return real_tp(self, target, *a, **kw)

    def read_did(self, target, did, timeout=1.0):
        if target == 0x1601 and not park_every:
            drop_once(self)
        state["in"] = state["in"] or did == 0xD902
        return real_read(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "tester_present", tester_present)
    monkeypatch.setattr(DoIP, "read_did", read_did)
    with pytest.raises(SystemExit, match="dropped the connection"):
        p4("xscan", "1212", "--ranges", "D900-D90F", "--timeout", "0.05")
    assert "D902" in [r["did"] for r in ext_records(root) if r.get("status") == "suspect"]
    assert not [r for r in ext_records(root) if r.get("status") == "timeout"]


def test_xscan_marks_suspects_when_park_is_lost_and_the_module_is_silent(p4, root, sim, monkeypatch, capsys):
    monkeypatch.setattr("p4doip.cli.XSCAN_PARK_S", 0.0)
    real = sim._uds

    def silenced(addr, uds):
        out = real(addr, uds)
        if addr == 0x1212 and uds == bytes.fromhex("22d902"):
            sim.silent.add(0x1212)
            sim.set(0x1601, 0xE4A9, "03")
        return out
    monkeypatch.setattr(sim, "_uds", silenced)
    with pytest.raises(SystemExit, match="does not read Park"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [r["did"] for r in ext_records(root) if r.get("status") == "suspect"] == ["D902"]
    assert "1 reads of this block are recorded as suspect" in capsys.readouterr().err
    sim.silent.clear()
    sim.session[0x1212] = 1


def test_xscan_records_the_read_when_it_drops_the_connection_as_the_scan_is_stopped(p4, root, sim, monkeypatch):
    """The gateway is back at once, so a reconnect would have hidden the drop."""
    real = DoIP.read_did

    def stopped(self, target, did, timeout=1.0):
        if did == 0xD902:
            self.close()
            raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", stopped)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert [r["did"] for r in ext_records(root) if r.get("status") == "suspect"] == ["D901", "D902"]
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]


def test_xscan_does_not_keep_reconnecting_once_stopped(p4, root, sim, monkeypatch):
    from p4doip import cli
    real, real_connect, waits, state = DoIP.read_did, DoIP.connect, [], {"gone": False}

    def stopped(self, target, did, timeout=1.0):
        if did == 0xD902:
            state["gone"] = True
            self.close()
            os.kill(os.getpid(), signal.SIGTERM)
        return real(self, target, did, timeout)

    def connect(self):
        if state["gone"]:
            raise client.ConnectionLost("test")
        return real_connect(self)
    monkeypatch.setattr(DoIP, "read_did", stopped)
    monkeypatch.setattr(DoIP, "connect", connect)
    monkeypatch.setattr(cli.time, "sleep", waits.append)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert waits == []


def test_xscan_does_not_keep_a_busy_reply_as_an_answer(p4, root, sim, monkeypatch):
    real = DoIP.read_did

    def busy(self, target, did, timeout=1.0):
        return client.Result("nrc", code=0x21) if did == 0xD902 else real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", busy)
    assert "1 reads stayed busy" in p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert "D902" not in [r["did"] for r in ext_records(root) if "did" in r]


def test_xscan_marks_suspects_when_the_silenced_module_is_the_gateway_itself(p4, root, sim, monkeypatch):
    sim.knockout.add((0x1212, 0xD902))
    real = DoIP.connect

    def connect(self):
        real(self)
        self.gateway = 0x1212
        return self
    monkeypatch.setattr(DoIP, "connect", connect)
    with pytest.raises(SystemExit, match="recorded as suspect"):
        p4("xscan", "1212", "--ranges", "D900-D90F", "--timeout", "0.05")
    assert "D902" in [r["did"] for r in ext_records(root) if r.get("status") == "suspect"]
    sim.silent.clear()
    sim.session[0x1212] = 1


# -- xscan --snapshot-check and --twin (scan ladder rung X2) --------------------------------------------
def test_xscan_refuses_a_module_without_fault_code_service_as_before(p4, sim):
    sim.no_dtc_service.add(0x1212)
    with pytest.raises(SystemExit, match="stored fault codes of 1212 could not be read first"):
        p4("xscan", "1212", "--ranges", "D900-D905")
    assert session_requests(sim) == []


@pytest.mark.parametrize("knob", ["no_dtc_service", "stored_silent"])
def test_xscan_snapshot_check_stands_in_where_the_fault_codes_cannot_be_read(p4, root, sim, knob):
    getattr(sim, knob).add(0x1212)
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    out = p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]
    assert "snapshot check in place of the fault code lists: 3 DIDs the same" in out
    recs = ext_records(root)
    assert recs[0]["snapshot_before"] == {"D900": "aa", "D905": "cc", "DD0A": "0d"}
    after = [r for r in recs if r.get("event") == "snapshot-after"]
    assert len(after) == 1 and after[0]["values"] == recs[0]["snapshot_before"]
    # the snapshot is of the default session: taken before 10 03 and after 10 01
    seen = [(tgt, uds.hex()) for tgt, uds in sim.seen]
    enter, leave = seen.index((0x1212, "1003")), seen.index((0x1212, "1001"))
    assert seen[:enter].count((0x1212, "22dd0a")) >= 2 and (0x1212, "22dd0a") in seen[leave:]


def test_xscan_snapshot_check_needs_known_dids(p4, sim):
    sim.no_dtc_service.add(0x1212)
    with pytest.raises(SystemExit, match="needs DIDs 1212 is known to answer"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--snapshot-check")
    assert sim.seen == []


def test_xscan_snapshot_check_refuses_if_too_few_dids_answer_to_stand_in(p4, sim):
    sim.no_dtc_service.add(0x1212)
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    sim.ignore.update({(0x1212, 0xD900), (0x1212, 0xD905)})
    with pytest.raises(SystemExit, match="only 1 of its 3 known DIDs answered, too few to stand in"):
        p4("xscan", "1212", "--ranges", "D901-D904", "--snapshot-check")
    assert session_requests(sim) == []


def test_xscan_snapshot_check_stops_on_a_changed_value_that_never_changed_before(p4, root, sim, capsys):
    sim.no_dtc_service.add(0x1212)
    sim.script[(0x1212, 0xD905)] = ["cc", "cc", "cc", "dd"]  # the scan, the snapshot before, the xscan read, the snapshot after
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    with pytest.raises(SystemExit, match="the scan finished, but: 1212 snapshot check: 1 DIDs that had only ever shown one value changed: D905"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    assert sim.session[0x1212] == 1
    assert "WARNING: 1212 snapshot check" in capsys.readouterr().err


def test_xscan_snapshot_check_allows_a_value_that_changes_by_itself(p4, root, sim):
    sim.no_dtc_service.add(0x1212)
    sim.script[(0x1212, 0xD905)] = ["c0", "cc", "cc", "dd"]  # two values before the scan ever started: it changes by itself
    sim.set(0x1212, 0xD906, "11")
    p4("scan", "1212", "--ranges", "D900-D906,DD0A")
    out = p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    assert "snapshot check in place of the fault code lists: 3 DIDs the same, 1 that change by themselves differ" in out


def test_xscan_snapshot_check_needs_three_dids_that_read_the_same(p4, root, sim):
    """Values that all change by themselves show nothing: the check has not been made."""
    sim.no_dtc_service.add(0x1212)
    sim.script[(0x1212, 0xD905)] = ["c0", "cc", "cc", "dd"]
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    with pytest.raises(SystemExit, match="1212 snapshot check: only 2 DIDs read the same before and after, too few to stand in"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    assert sim.session[0x1212] == 1


def test_xscan_snapshot_leaves_out_identifier_dids(p4, root, sim):
    sim.no_dtc_service.add(0x1212)
    sim.set(0x1212, 0xF190, "57" * 17)
    sim.set(0x1212, 0xF18C, "31" * 8)
    p4("scan", "1212", "--ranges", "D900-D905,DD0A,F18C,F190")
    sim.seen.clear()
    p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    asked = [uds.hex() for tgt, uds in sim.seen if tgt == 0x1212]
    assert "22f190" not in asked and "22f18c" not in asked
    assert sorted([r for r in ext_records(root) if "snapshot_before" in r][0]["snapshot_before"]) == ["D900", "D905", "DD0A"]


def test_xscan_snapshot_is_only_a_note_where_the_fault_codes_were_compared(p4, root, sim):
    sim.script[(0x1212, 0xD905)] = ["cc", "cc", "cc", "dd"]
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    out = p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    assert "fault codes unchanged; snapshot: 2 DIDs the same; 1 DIDs that had only ever shown one value changed: D905" in out


def test_xscan_snapshot_verdict(root):
    from p4doip.cli import xscan_snapshot_verdict
    store.append_jsonl(store.scan_path(0x1212), {"t": store.stamp(), "tgt": "1212", "did": "D900", "status": "ok", "data": "a9"})
    with open(os.path.join(store.run_dir(), "snap-x.json"), "w") as f:
        f.write('{"t": "x", "values": {"1212:D902": "01", "1212:D903": "no response", "1A01:D905": "ff"}}')
    before = {"D900": "aa", "D901": "bb", "D902": "02", "D903": "10", "D904": "no response", "D905": "cc", "D906": "01"}
    after = {"D900": "ab", "D901": "bb", "D902": "03", "D903": "11", "D904": "20", "D905": "NRC 31"}
    bad, note, same = xscan_snapshot_verdict(0x1212, before, after)
    assert same == 1
    assert bad == ["2 DIDs answered before the scan and not after: D905 (NRC 31) D906 (not read)",
                   "1 DIDs that had only ever shown one value changed: D903"]
    assert note == "1 DIDs the same, 2 that change by themselves differ"
    assert xscan_snapshot_verdict(0x1212, {"D901": "bb"}, {"D901": "bb"}) == ([], "1 DIDs the same", 1)


def test_xscan_twin_fault_codes_are_read_before_and_after(p4, root, sim):
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    sim.stored[0x1A01] = [bytes.fromhex("d1234508")]
    sim.no_dtc_service.add(0x1212)
    out = p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check", "--twin", "1A01")
    assert "snapshot check in place of the fault code lists: 3 DIDs the same; 1A01 fault codes unchanged" in out
    seen = [(tgt, uds.hex()) for tgt, uds in sim.seen]
    enter, leave = seen.index((0x1212, "1003")), seen.index((0x1212, "1001"))
    assert (0x1A01, "1902ff") in seen[:enter] and (0x1A01, "1902ff") in seen[leave:]
    assert not [1 for tgt, uds in seen[enter:leave] if tgt == 0x1A01], "the twin is only read outside the session"
    recs = ext_records(root)
    assert recs[0]["twin"] == "1A01" and recs[0]["twin_dtc_before"]["stored"].startswith("5902")
    assert [r for r in recs if r.get("event") == "twin-dtc-after"][0]["twin_dtc_after"] == recs[0]["twin_dtc_before"]
    # the twin's lists are not the scanned module's: the fault history reads every dtc_before and dtc_after of this file as 1212's
    assert not [r for r in recs if r.get("event") == "twin-dtc-after" and "dtc_after" in r]
    from p4doip import faults
    twins = set(faults.records(bytes.fromhex(recs[0]["twin_dtc_before"]["stored"])))
    mine = {c for r in faults.load(str(root)).reads.get("1212", []) for c in r.codes}
    assert twins and not twins & mine, "the twin's codes are not filed under the scanned module"


def test_xscan_twin_fault_code_change_is_a_problem(p4, root, sim, capsys):
    real = sim._uds

    def uds(addr, req):  # a code appears on the twin once the module has been asked into the session
        if req == b"\x10\x03":
            sim.stored[0x1A01] = [bytes.fromhex("d1234508"), bytes.fromhex("c0730009")]
        return real(addr, req)
    sim._uds = uds
    with pytest.raises(SystemExit, match="1A01 .the other address of 1212. stored fault codes differ after the scan"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--twin", "1A01")
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]


def test_xscan_twin_must_give_its_fault_codes_first(p4, sim):
    sim.stored_silent.add(0x1A01)
    with pytest.raises(SystemExit, match="stored fault codes of 1A01 .the other address of 1212. could not be read first"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--twin", "1A01")
    assert session_requests(sim) == []


@pytest.mark.parametrize("twin, why", [("1212", "not 1212 again"), ("1FFF", "broadcast address")])
def test_xscan_refuses_a_bad_twin_before_connecting(p4, sim, twin, why):
    with pytest.raises(SystemExit, match=why):
        p4("xscan", "1212", "--ranges", "D900-D905", "--twin", twin)
    assert sim.seen == []


def test_xscan_snapshot_check_never_reads_a_did_an_earlier_extended_scan_recorded_as_suspect(p4, root, sim):
    sim.no_dtc_service.add(0x1212)
    sim.set(0x1212, 0xD906, "11")
    p4("scan", "1212", "--ranges", "D900-D906,DD0A")
    store.append_jsonl(os.path.join(store.run_dir(), "ext-1212.jsonl"), {"t": store.stamp(), "tgt": "1212", "did": "D906", "status": "suspect"})
    sim.seen.clear()
    p4("xscan", "1212", "--ranges", "D900-D906", "--timeout", "0.05", "--snapshot-check")
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]
    assert (0x1212, "22d906") not in [(tgt, uds.hex()) for tgt, uds in sim.seen]
    head = [r for r in ext_records(root) if "snapshot_before" in r][0]
    assert sorted(head["snapshot_before"]) == ["D900", "D905", "DD0A"]


@pytest.mark.parametrize("known, ignored, said", [
    # 3 or more, but under 3 in 4 (never three unanswered in a row, which would end the snapshot early)
    ("D8F0-D8F1,D900-D907,DD0A,DE00", (0xD8F0, 0xD8F1, 0xD906, 0xD907, 0xDE00), "only 3 of its 8 known DIDs answered"),
    ("D900-D905", (), "only 2 of its 2 known DIDs answered"),  # all of them, but under 3
])
def test_xscan_snapshot_check_needs_three_dids_and_three_in_four(p4, sim, known, ignored, said):
    sim.no_dtc_service.add(0x1212)
    for d in ignored:
        sim.set(0x1212, d, "11")
    p4("scan", "1212", "--ranges", known)
    sim.ignore.update((0x1212, d) for d in ignored)
    with pytest.raises(SystemExit, match=said + ", too few to stand in"):
        p4("xscan", "1212", "--ranges", "D901-D904", "--snapshot-check")
    assert session_requests(sim) == []


def lose_the_list_in_the_session(sim, then=lambda: None):
    real = sim._uds

    def uds(addr, req):  # the stored list comes before the scan and no longer after
        if req == b"\x10\x03":
            sim.stored_silent.add(0x1212)
            then()
        return real(addr, req)
    sim._uds = uds


def test_xscan_fault_codes_lost_after_the_scan_stay_a_problem_without_the_snapshot_check(p4, sim):
    lose_the_list_in_the_session(sim)
    with pytest.raises(SystemExit, match="1212 stored fault codes could not be compared .before: read, after: "):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")


def test_xscan_fault_codes_lost_after_the_scan_are_a_problem_with_the_snapshot_check_too(p4, sim, capsys):
    """The snapshot stands in only where the list did not come before the scan."""
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    lose_the_list_in_the_session(sim)
    with pytest.raises(SystemExit, match="1212 stored fault codes could not be compared .before: read, after: "):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    out = capsys.readouterr().out
    assert "1212: checks on leaving: snapshot: 3 DIDs the same" in out and "fault codes unchanged" not in out
    assert "in place of the fault code lists" not in out


def test_xscan_snapshot_check_stops_when_dids_no_longer_answer(p4, sim, capsys):
    sim.no_dtc_service.add(0x1212)
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    real = sim._uds

    def uds(addr, req):
        if req == b"\x10\x03":
            sim.ignore.update({(0x1212, 0xD900), (0x1212, 0xDD0A)})
        return real(addr, req)
    sim._uds = uds
    with pytest.raises(SystemExit, match="1212 snapshot check: 2 DIDs answered before the scan and not after: D900 .* DD0A"):
        p4("xscan", "1212", "--ranges", "D901-D905", "--timeout", "0.05", "--snapshot-check")
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")] and sim.session[0x1212] == 1
    assert "1212: checks on leaving: none passed" in capsys.readouterr().out


def test_xscan_says_what_it_checked_on_leaving_even_when_it_ends_on_a_problem(p4, sim, capsys):
    """The job on the car reads this line: a scan that ends on the twin's list has still made its snapshot check."""
    sim.no_dtc_service.add(0x1212)
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    real = sim._uds

    def uds(addr, req):
        if req == b"\x10\x03":
            sim.stored[0x1A01] = [bytes.fromhex("d1234508"), bytes.fromhex("c0730009")]
        return real(addr, req)
    sim._uds = uds
    with pytest.raises(SystemExit, match="1A01 .the other address of 1212. stored fault codes differ after the scan"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check", "--twin", "1A01")
    out = capsys.readouterr().out
    assert "1212: checks on leaving: snapshot check in place of the fault code lists: 3 DIDs the same\n" in out


def test_xscan_twin_fault_codes_lost_after_the_scan_are_a_problem(p4, sim, capsys):
    real = sim._uds

    def uds(addr, req):
        if req == b"\x10\x03":
            sim.stored_silent.add(0x1A01)
        return real(addr, req)
    sim._uds = uds
    with pytest.raises(SystemExit, match="1A01 .the other address of 1212. stored fault codes could not be compared"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--twin", "1A01")
    assert session_requests(sim) == [(0x1212, "1003"), (0x1212, "1001")]
    assert "1A01 fault codes unchanged" not in capsys.readouterr().out


def test_xscan_snapshot_dids_that_no_longer_answer_are_a_problem_even_where_the_fault_codes_compared(p4, sim):
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    real = sim._uds

    def uds(addr, req):
        if req == b"\x10\x03":
            sim.ignore.update({(0x1212, 0xD900), (0x1212, 0xDD0A)})
        return real(addr, req)
    sim._uds = uds
    with pytest.raises(SystemExit, match="1212 snapshot check: 2 DIDs answered before the scan and not after: D900 .* DD0A"):
        p4("xscan", "1212", "--ranges", "D901-D905", "--timeout", "0.05", "--snapshot-check")


def test_xscan_snapshot_check_does_not_hide_a_supported_list_lost_after_the_scan(p4, sim):
    """The stored list never comes, so the snapshot stands in; the supported list came before and not after."""
    sim.stored_silent.add(0x1212)
    sim.supported[0x1212] = [bytes.fromhex("d1234508")]
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    real = sim._uds

    def uds(addr, req):
        if req == b"\x10\x03":
            sim.no_dtc_service.add(0x1212)
        return real(addr, req)
    sim._uds = uds
    with pytest.raises(SystemExit, match="1212 supported fault codes could not be compared .before: read, after: NRC 11"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")


def test_xscan_snapshot_leaves_out_position_dids(p4, root, sim, monkeypatch):
    from p4doip import privacy
    monkeypatch.setattr(privacy, "PRIVATE_KEYS", set(privacy.PRIVATE_KEYS) | {"1212:D906"})
    sim.no_dtc_service.add(0x1212)
    sim.set(0x1212, 0xD906, "11")
    p4("scan", "1212", "--ranges", "D900-D906,DD0A")
    sim.seen.clear()
    p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    assert (0x1212, "22d906") not in [(tgt, uds.hex()) for tgt, uds in sim.seen]
    assert sorted([r for r in ext_records(root) if "snapshot_before" in r][0]["snapshot_before"]) == ["D900", "D905", "DD0A"]


def test_xscan_never_prints_a_private_value(p4, root, sim):
    for did, value in ((0xD03A, "a1b2c3d4e5f6"), (0xD03B, "0102")):
        sim.set(0x1212, did, value)
    p4("scan", "1212", "--ranges", "D900-D905,DD0A")
    out = p4("xscan", "1212", "--ranges", "D039-D03C", "--timeout", "0.05")
    assert "1212 D03A OK [private, 6 bytes]" in out and "1212 D03B OK 0102" in out
    assert "a1b2c3d4e5f6" not in out + p4.err


def test_xscan_after_snapshot_gives_way_to_a_stop(p4, root, sim, monkeypatch):
    """Stopped (the container has 30 s to end): the after-snapshot reads only a few DIDs and compares only those."""
    from p4doip import cli
    monkeypatch.setattr(cli, "XSCAN_SNAP_HURRY", 3)
    sim.no_dtc_service.add(0x1212)
    for d in (0xD906, 0xD907):
        sim.set(0x1212, d, "11")
    p4("scan", "1212", "--ranges", "D900-D907,DD0A")
    real = cli.Link.do

    def do(self, name, *a, **k):  # the stop arrives while the scan is leaving the session
        if name == "session" and a[1:] == (False,):
            self.hurry = True
        return real(self, name, *a, **k)
    monkeypatch.setattr(cli.Link, "do", do)
    out = p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    after = [r for r in ext_records(root) if r.get("event") == "snapshot-after"][0]
    assert list(after["values"]) == ["D900", "D905", "D906"] and after["of"] == 5
    assert "3 DIDs the same (the first 3 of 5: the scan was stopped)" in out


def test_xscan_refuses_when_the_module_goes_silent_in_the_snapshot_before(p4, root, sim):
    """Its list came, so the too-few-answered rule does not apply: three known DIDs in a row unanswered still stop it."""
    for d in (0xD906, 0xD907, 0xD908):
        sim.set(0x1212, d, "11")
    p4("scan", "1212", "--ranges", "D900-D908,DD0A")
    sim.ignore |= {(0x1212, 0xD906), (0x1212, 0xD907), (0x1212, 0xD908)}
    sim.seen.clear()
    with pytest.raises(SystemExit, match="refusing: 1212 left three of its known DIDs in a row unanswered"):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05", "--snapshot-check")
    assert session_requests(sim) == [], "no session request"


# -- bookkeeping between scan and xscan (2026-12-31) ---------------------------
def ext_suspect(root, did, t="2026-11-20T10:00:00+00:00", tgt="1212"):
    d = root / "runs" / t[:10]
    d.mkdir(parents=True, exist_ok=True)
    store.append_jsonl(str(d / ("ext-%s.jsonl" % tgt)), {"t": t, "tgt": tgt, "did": did, "status": "suspect"})


def sent(sim, did, tgt=0x1212):
    return [uds.hex() for t, uds in sim.seen if t == tgt].count("22" + did.lower())


@pytest.mark.parametrize("rescan", [(), ("--rescan",)])
def test_scan_skips_what_xscan_recorded_as_suspect(p4, root, sim, rescan):
    ext_suspect(root, "D905")
    p4("scan", "1212", "--ranges", "D900,D905", *rescan)
    assert sent(sim, "D905") == 0 and sent(sim, "D900") == 1
    assert "skipping D905" in p4.err and "--paced" in p4.err


def test_a_later_paced_scan_settles_an_xscan_suspect(p4, root, sim):
    ext_suspect(root, "D905")
    p4("scan", "1212", "--ranges", "D905", "--paced", "0")
    assert sent(sim, "D905") == 1
    sim.seen.clear()
    p4("scan", "1212", "--ranges", "D905", "--rescan")
    assert sent(sim, "D905") == 1


def test_an_older_scan_answer_does_not_settle_an_xscan_suspect(p4, root, sim):
    p4("scan", "1212", "--ranges", "D905")
    ext_suspect(root, "D905", t="2099-01-01T00:00:00+00:00")
    sim.seen.clear()
    p4("scan", "1212", "--ranges", "D905", "--rescan")
    assert sent(sim, "D905") == 0


def late_refusal(sim, monkeypatch, first, then, tgt=0x1212):
    """`first` gets no answer in time; its refusal (which names no DID) arrives just ahead of the answer to `then`."""
    real = sim._handle

    def handle(ptype, p):
        out = real(ptype, p)
        uds = p[4:] if ptype == 0x8001 else b""
        if uds == bytes.fromhex("22" + first):
            return out[:1]
        if uds == bytes.fromhex("22" + then) and not getattr(sim, "_late_done", False):
            sim._late_done = True
            late = (0, client.frame(0x8001, struct.pack(">HH", tgt, 0x0E80) + b"\x7f\x22\x31"))
            return out[:1] + [late] + out[1:]
        return out
    monkeypatch.setattr(sim, "_handle", handle)


def test_scan_does_not_credit_a_late_refusal_to_the_next_did(p4, root, sim, monkeypatch):
    late_refusal(sim, monkeypatch, "d900", "d905")
    p4("scan", "1212", "--ranges", "D900,D905", "--timeout", "0.05")
    assert store.load_scans(0x1212)[0xD905]["status"] == "ok"


def test_xscan_does_not_credit_a_late_refusal_to_the_next_did(p4, root, sim, monkeypatch):
    late_refusal(sim, monkeypatch, "d904", "d905")
    p4("xscan", "1212", "--ranges", "D904-D905", "--timeout", "0.05")
    assert {r["did"]: r["status"] for r in ext_records(root) if "did" in r}["D905"] == "ok"


def test_xscan_reads_unanswered_dids_again_and_counts_them(p4, root, sim):
    sim.ignore.add((0x1212, 0xD901))
    out = p4("xscan", "1212", "--ranges", "D900-D902", "--timeout", "0.05")
    assert "1 unanswered" in out
    sim.ignore.clear()
    sim.seen.clear()
    out = p4("xscan", "1212", "--ranges", "D900-D902", "--timeout", "0.05")
    assert [sent(sim, d) for d in ("D900", "D901", "D902")] == [0, 1, 0]
    assert "unanswered" not in out


@pytest.mark.parametrize("left", [False, True])
def test_xscan_says_when_an_earlier_run_never_left(p4, root, sim, left):
    d = root / "runs" / "2026-11-20"
    d.mkdir(parents=True)
    for what in ["enter"] + (["leave"] if left else []):
        store.append_jsonl(str(d / "ext-1212.jsonl"), {"t": "2026-11-20T10:00:00+00:00", "tgt": "1212", "event": what})
    p4("xscan", "1212", "--ranges", "D900", "--timeout", "0.05")
    assert ("never recorded leaving" in p4.err) is not left
    assert "WARNING" not in p4.err  # the job that runs a series stops at that word


def test_xscan_stopped_after_the_module_left_the_session_by_itself_marks_suspects(p4, root, sim, monkeypatch):
    sim.ignore.add((0x1212, 0xD901))
    real = DoIP.read_did

    def stopped(self, target, did, timeout=1.0):
        if (target, did) == (0x1212, 0xD903):
            sim.session[0x1212] = 1
            raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", stopped)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert "D901" in [r["did"] for r in ext_records(root) if r.get("status") == "suspect"]


@pytest.mark.parametrize("session, blamed", [("01", True), ("no response", False), ("NRC 21", False), ("03", False)])
def test_xscan_stopped_during_a_read_blames_it_only_when_01_was_read(p4, root, sim, monkeypatch, session, blamed):
    real, halted = DoIP.read_did, []

    def read(self, target, did, timeout=1.0):
        if (target, did) == (0x1212, 0xD903):
            halted.append(1)
            raise KeyboardInterrupt
        if (target, did) == (0x1212, 0xF186) and halted and len(halted) < 3:  # both tries of the check after the stop
            halted.append(1)
            return {"01": client.Result("ok", b"\x62\xf1\x86\x01"), "03": client.Result("ok", b"\x62\xf1\x86\x03"), "NRC 21": client.Result("nrc", code=0x21),
                    "no response": client.Result("timeout")}[session]
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", read)
    with pytest.raises(KeyboardInterrupt):
        p4("xscan", "1212", "--ranges", "D900-D905", "--timeout", "0.05")
    assert ("D903" in [r["did"] for r in ext_records(root) if r.get("status") == "suspect"]) is blamed


def test_xscan_sends_10_01_again_when_the_first_one_is_lost(p4, root, sim, monkeypatch):
    real, lost = DoIP.session, []

    def once(self, target, extended, *a, **kw):
        if not extended and not lost:
            lost.append(1)
            return client.Result("timeout")
        return real(self, target, extended, *a, **kw)
    monkeypatch.setattr(DoIP, "session", once)
    p4("xscan", "1212", "--ranges", "D900", "--timeout", "0.05")
    assert session_requests(sim)[-1] == (0x1212, "1001") and sim.session[0x1212] == 1
    assert "WARNING" not in p4.err and "asking once more" in p4.err


def test_xscan_counts_03_read_while_leaving(p4, root, sim, monkeypatch, capsys):
    monkeypatch.setattr(cli, "XSCAN_LATE_S", 0.3)
    real, after = sim._uds, []

    def late(addr, uds):
        out = real(addr, uds)
        if uds == b"\x10\x01":
            after.append(b"\x62\xf1\x86\x03")
        if uds == bytes.fromhex("22f186"):
            return after.pop() if after else b"\x62\xf1\x86\x01"
        return out
    monkeypatch.setattr(sim, "_uds", late)
    with pytest.raises(SystemExit, match="accepted 10 03 but"):
        p4("xscan", "1212", "--ranges", "D900", "--timeout", "0.05")
    assert "never read session 03" not in capsys.readouterr().err


def test_xscan_waits_through_a_busy_reply_to_the_session_read(p4, root, sim, monkeypatch):
    real, busy = sim._uds, []

    def answer(addr, uds):
        out = real(addr, uds)
        if uds == b"\x10\x03":
            busy.extend([b"\x7f\x22\x21"] * 2)
        if uds == bytes.fromhex("22f186") and busy:
            return busy.pop()
        return out
    monkeypatch.setattr(sim, "_uds", answer)
    out = p4("xscan", "1212", "--ranges", "D900", "--timeout", "0.05")
    assert "back in the default session" in out


def test_xscan_waits_after_a_dropped_connection_on_10_03(p4, root, sim, monkeypatch):
    from p4doip.client import ConnectionLost
    monkeypatch.setattr(cli, "XSCAN_LATE_S", 1.0)
    sim.session_slow[0x1212] = 0.5
    real = DoIP.session

    def dropped(self, target, extended, *a, **kw):
        r = real(self, target, extended, *a, **kw)
        if extended:
            self.close()
            raise ConnectionLost("test")
        return r
    monkeypatch.setattr(DoIP, "session", dropped)
    with pytest.raises(SystemExit, match="connection dropped while asking"):
        p4("xscan", "1212", "--ranges", "D900", "--timeout", "0.05")
    assert [r["session"] for r in ext_records(root) if r.get("event") == "leave"] == ["01"]
    assert not sim._changing[0x1212]


def test_the_listed_modules_are_exactly_these(root):
    """A module is added only on the owner's word for that module: a change here has to be deliberate."""
    assert " ".join("%04X" % m for m in sorted(sessions.load())) == "1001 1011 1012 1015 1023 1201 1202 1212 1213 1251 1314 1316 1317 1344 1601 1614 1615 1631 1633 1635 1637 1650 1656 1670 1672 1676 1691 1701 1A01 1A11 1A12 1A13 1A15 1A21 1A22 1A27 1A28 1A29 1A30 1B61 1BB3 1BB4 1C01"


def test_a_missing_file_is_named_in_the_refusal(root):
    write_sessions(root, "[]")
    os.unlink(os.path.join(str(root), "catalogue", "sessions.yaml"))
    assert "missing" in sessions.refusal(0x1212)


def test_an_empty_mapping_is_not_a_list(root):
    write_sessions(root, "{}")
    with pytest.raises(ValueError, match="list of modules"):
        sessions.load()
