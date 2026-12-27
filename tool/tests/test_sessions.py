"""catalogue/sessions.yaml, the session-request guard in the client, and ./p4 xscan."""
import os
import signal

import pytest
import yaml

from p4doip import client, sessions, store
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
        assert all(uds in (b"\x10\x01", b"\x10\x03") and tgt == 0x1212 for tgt, uds in s.seen if uds[0] == 0x10)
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


@pytest.mark.parametrize("module", [0x1001, 0x1601, 0x1615, 0x1631, 0x1633, 0x1635, 0x1637, 0x1670, 0x1672, 0x1675, 0x1676,
                                    0x1691, 0x1701, 0x1C01])
def test_modules_that_matter_most_are_refused_until_the_owner_approves_them(root, module):
    """No longer on the never-list, and none is approved. Take one out of here only with its approval in sessions.yaml."""
    assert "not listed" in sessions.refusal(module)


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


@pytest.mark.parametrize("target", [0x1A01, 0x1601, 0x1701, 0x1C01, 0x1301, 0x1001, 0x1FFF, 0xE400, 0xE000])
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


@pytest.mark.parametrize("target, why", [("1A01", "not listed"), ("1701", "not listed"), ("1601", "not listed"), ("1301", "can never"), ("1FFF", "broadcast")])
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
