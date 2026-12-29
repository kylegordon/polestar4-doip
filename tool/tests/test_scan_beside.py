"""`./p4 scan A --beside B`: each module's file must hold what its own scan would have written."""
import os
import time

import pytest

from p4doip import cli, store
from p4doip.client import BlockedRead, CautionedRead, DoIP, FunctionalTarget, Lanes, Result

A, B = 0x1601, 0x1635
RANGES = "E370-E37F,F190,4801,DA19,EE13"
QUICK = ("--timeout", "0.3")


def records(root, tgt):
    return [r for p in sorted(root.glob("runs/*/scan-%04X.jsonl" % tgt)) for r in store.read_jsonl(str(p))]


def timeless(root, tgt):
    return [{k: v for k, v in r.items() if k not in ("t", "run")} for r in records(root, tgt)]


def by_status(root, tgt, status):
    return [r["did"] for r in records(root, tgt) if r.get("status") == status]


def read(did):
    return b"\x22" + bytes.fromhex(did)


def sent(sim, tgt):
    return [uds[1:].hex().upper() for t, uds in sim.seen if t == tgt and uds[:1] == b"\x22"]


def new_root(tmp_path, monkeypatch, name, root):
    new = tmp_path / name
    new.mkdir()
    os.symlink(root / "catalogue", new / "catalogue")
    monkeypatch.setenv("P4_ROOT", str(new))
    return new


def busy_modules(sim):
    """Every kind of answer, in both modules."""
    sim.modules[A][0xF190] = b"NOTAREALVIN000000"
    sim.modules[A][0xDA19] = b"\x01"
    sim.modules[B][0xE371] = b"\x02\x03"
    sim.ignore = {(A, 0xE372), (A, 0xE373), (B, 0xE375), (B, 0xDA19)}       # timeouts, then an answer; B's last stays open to the end
    sim.nrc_script = {(A, 0xE374): [0x21], (A, 0xE376): [0x21] * 3, (B, 0xE371): [0x24]}
    sim.pending = {(A, 0xE37B), (B, 0xE379)}
    sim.stale = {(B, 0x4801)}
    sim.delay = {(A, 0xE377): 0.05, (B, 0xE37A): 0.05}


def earlier_records():
    """A hazard, a suspect, an answer and a transient refusal from an earlier day."""
    for tgt in (A, B):
        for did, rec in (("E378", {"status": "hazard", "why": "w"}), ("E37C", {"status": "suspect", "why": "w"}),
                         ("E37D", {"status": "ok", "data": "00"}), ("E37E", {"status": "nrc", "code": "21", "retryable": True})):
            store.append_jsonl(store.scan_path(tgt, "2026-11-12"),
                               {"t": "2026-11-12T10:00:00+00:00", "tgt": "%04X" % tgt, "did": did, **rec})


@pytest.mark.parametrize("extra", [(), ("--rescan",), ("--skip-silent-after", "7")])
def test_two_modules_leave_the_records_of_two_single_scans(p4, sim, root, tmp_path, monkeypatch, extra):
    got = {}
    for name in ("alone", "beside"):
        here = new_root(tmp_path, monkeypatch, name, root)
        earlier_records()
        busy_modules(sim)
        sim.seen.clear()
        if name == "alone":
            out = p4("scan", "1601", "--ranges", RANGES, *extra, *QUICK)
            err = p4.err
            out += p4("scan", "1635", "--ranges", RANGES, *extra, *QUICK)
            err += p4.err
        else:
            out = p4("scan", "1601", "--beside", "1635", "--ranges", RANGES, *extra, *QUICK)
            err = p4.err
        got[name] = ({t: timeless(here, t) for t in (A, B)}, {t: sent(sim, t) for t in (A, B)}, sorted(out.splitlines()),
                     sorted(ln.split(" -> ")[0] for ln in err.splitlines()))
    assert got["alone"] == got["beside"]
    recs = got["beside"][0]
    assert {r.get("status") for t in recs for r in recs[t]} >= {"ok", "nrc", "timeout", "hazard", "suspect"}
    assert "E378" not in got["beside"][1][A] and "E37C" not in got["beside"][1][B]


def test_a_second_run_reads_only_what_is_left(p4, sim, root):
    sim.ignore = {(B, 0xE372)}
    p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E375", *QUICK)
    sim.seen.clear()
    p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E375", *QUICK)
    assert sent(sim, A) == [] and sent(sim, B) == ["DD0A", "E372"]
    sim.ignore = set()
    p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E375", *QUICK)
    sim.seen.clear()
    p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E375", *QUICK)
    assert sim.seen == []


def test_a_slow_module_does_not_hold_up_the_other(p4, sim, root):
    sim.delay = {(A, 0xE370): 1.5}
    p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E379", "--timeout", "10")
    order = [(t, uds) for t, uds in sim.seen]
    assert order.index((A, read("E371"))) > order.index((B, read("E379")))
    assert by_status(root, A, "nrc") == by_status(root, B, "nrc") == ["E37%d" % n for n in range(10)]


def test_waiting_to_retry_a_busy_module_does_not_hold_up_the_other(p4, sim, root):
    sim.nrc_script = {(A, 0xE370): [0x21, 0x21, 0x21]}  # 0.2 s and 0.4 s of waiting
    p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E374", "--timeout", "10")
    assert sent(sim, A)[1:5] == ["E370"] * 3 + ["E371"]
    assert sim.seen.index((A, read("E371"))) > sim.seen.index((B, read("E374")))
    assert [r.get("retryable") for r in records(root, A) if r.get("did") == "E370"] == [True]


def test_a_late_refusal_is_dropped_and_only_its_module_waits(p4, sim, root):
    sim.modules[A][0xE371] = b"\x07"
    sim.delay = {(A, 0xE370): 1.15}  # its refusal comes after the 1 s limit; it names no DID
    p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E377", "--timeout", "1")
    got = {r["did"]: r["status"] for r in records(root, A) if "did" in r}
    assert got["E370"] == "timeout" and got["E371"] == "ok"
    assert sim.seen.index((A, read("E371"))) > sim.seen.index((B, read("E377")))
    assert by_status(root, B, "timeout") == []


def test_when_one_module_goes_silent_both_stop_and_each_settles_its_own(p4, sim, root):
    sim.knockout = {(A, 0xE372)}
    sim.ignore = {(B, d) for d in range(0xE370, 0xE380)}
    sim.delay = {(B, 0xDD0A): 0.4}  # B is behind, so its unanswered reads are still held when A stops
    with pytest.raises(SystemExit, match="1601 stopped answering near DID E376.*recorded as suspect"):
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "1")
    assert by_status(root, A, "suspect") == ["E372", "E373", "E374", "E375", "E376"]
    assert not by_status(root, B, "suspect") and by_status(root, B, "timeout") == ["E37%X" % n for n in range(len(by_status(root, B, "timeout")))]
    assert by_status(root, B, "timeout")  # B still answers TesterPresent, so these are real timeouts
    assert "E37F" not in sent(sim, B)


def test_a_module_that_does_not_exist_stops_both(p4, sim, root):
    sim.delay = {(A, 0xE370): 0.3}
    with pytest.raises(SystemExit, match="16A1: module address does not exist"):
        p4("scan", "1601", "--beside", "16A1", "--ranges", "E370-E37F")
    assert "E37F" not in sent(sim, A) and not list(root.glob("runs/*/scan-16A1.jsonl"))


def test_a_module_waiting_to_retry_stops_with_the_other(p4, sim, root):
    sim.nrc_script = {(A, 0xE370): [0x21] * 3}
    with pytest.raises(SystemExit, match="does not exist"):
        p4("scan", "1601", "--beside", "16A1", "--ranges", "E370-E37F")
    assert "E371" not in sent(sim, A)


def test_both_carry_on_after_the_gateway_drops_the_connection(p4, sim, root, tmp_path, monkeypatch):
    got = []
    for name, drop in (("whole", None), ("dropped", 9)):
        here = new_root(tmp_path, monkeypatch, name, root)
        sim.ignore = {(A, 0xE373)}
        sim.drop_after = drop
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", *QUICK)
        got.append({t: timeless(here, t) for t in (A, B)})
    assert "connection lost" in p4.err and got[0] == got[1]


@pytest.mark.parametrize("busy", [False, True])
def test_a_connection_that_keeps_dropping_stops_both_after_three_tries(p4, sim, root, busy):
    if busy:  # the other module waits to retry a busy answer when the run gives up
        sim.nrc_script = {(B, 0xE370): [0x21] * 3}
    sim.drop_on = {read("E372")}
    with pytest.raises(SystemExit, match="keeps dropping"):
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "2")
    assert max(sent(sim, t).count("E372") for t in (A, B)) == 3 and "E373" not in sent(sim, A) + sent(sim, B)
    assert by_status(root, A, "nrc") == ["E370", "E371"]


def test_a_car_that_went_away_ends_the_run(p4, sim, root, monkeypatch):
    real, tries = cli.connect, []

    def connect(args, *a, **kw):
        tries.append(1)
        if len(tries) > 1:
            raise SystemExit("cannot connect")
        return real(args, *a, **kw)
    monkeypatch.setattr(cli, "connect", connect)
    sim.ignore = {(A, 0xE370), (A, 0xE371)}
    sim.drop_on = {read("E372")}
    with pytest.raises(SystemExit, match="cannot connect"):
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", *QUICK)
    assert not by_status(root, A, "timeout") and not by_status(root, A, "suspect")


@pytest.mark.parametrize("silent", [False, True])
def test_a_stop_settles_the_open_reads_of_both(p4, sim, root, monkeypatch, silent):
    sim.ignore = {(t, d) for t in (A, B) for d in range(0xE372, 0xE380)}
    real, stopped = Lanes.next, {}  # stopped: the read each module had open

    def stop(self, until=None):
        if not stopped and all("E374" in sent(sim, t) for t in (A, B)):
            stopped.update({a.who: int(a.uds[1:].hex(), 16) for a in [*self._open.values(), *self._queue]})
            if silent:
                sim.silent.update((A, B))
            raise KeyboardInterrupt
        return real(self, until)
    monkeypatch.setattr(Lanes, "next", stop)
    with pytest.raises(KeyboardInterrupt):
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "0.3")
    for tgt in (A, B):
        # the read cut short had no time to answer: never a timeout, but a suspect with the rest if the module is silent
        dids = ["%04X" % d for d in range(0xE372, stopped[tgt] + silent)]
        assert len(dids) >= 2
        assert [(r["did"], r["status"]) for r in records(root, tgt) if r.get("status") in ("timeout", "suspect")] == \
            [(d, "suspect" if silent else "timeout") for d in dids]
        assert "%04X" % (stopped[tgt] + 1) not in sent(sim, tgt)


@pytest.mark.parametrize("argv, says", [
    (("1601", "--beside", "1601"), "second module"),
    (("1601", "--beside", "1FFF"), "broadcast"),
    (("1FFF", "--beside", "1601"), "broadcast"),
    (("1601", "--beside", "1635", "--paced", "0"), "not with --paced"),
    (("1601", "--beside", "1635", "--adaptive-timeout"), "not with --adaptive-timeout"),
    *(((a, "--beside", b), "%s is not scanned beside" % n) for n in ("1301", "1344", "1251") for a, b in ((n, "1601"), ("1601", n))),
])
def test_what_it_refuses_before_sending_anything(p4, sim, argv, says):
    with pytest.raises(SystemExit, match=says):
        p4("scan", *argv, "--ranges", "E370")
    assert sim.seen == []


def test_it_refuses_allow_caution_and_xscan_does_not_have_it(p4, sim):
    with pytest.raises(SystemExit, match="not with --allow-caution"):
        p4("--allow-caution", "scan", "1601", "--beside", "1635", "--ranges", "E370")
    with pytest.raises(SystemExit):
        p4("xscan", "1601", "--beside", "1635")
    assert sim.seen == []


def test_the_guard_checks_every_request_before_it_is_sent(p4, sim, root):
    with DoIP("127.0.0.1", sim.port) as c:
        lanes = Lanes(c)
        for tgt, did, why in ((0x1301, 0xEE13, BlockedRead), (0x1251, 0xD110, CautionedRead), (0x1FFF, 0xF190, FunctionalTarget)):
            with pytest.raises(why):
                lanes.read_did(1, tgt, did)
        with pytest.raises(FunctionalTarget):
            lanes.tester_present(1, 0x1FFF)
        assert lanes.next() is None
        lanes.read_did(1, A, 0xE37B)
        assert lanes.next() == (1, Result("ok", data=bytes.fromhex("62e37b03")))
    assert [uds for _, uds in sim.seen] == [read("E37B")]


def test_a_read_the_guard_refuses_stops_both_scans(p4, sim, root, monkeypatch):
    monkeypatch.setattr(cli, "scan_todo", lambda args, tgt, dids, paced: ([0xE370, 0xEE13, 0xE371], store.scan_path(tgt)))
    monkeypatch.setattr("p4doip.client.blocked_reason", lambda tgt, did: "blocked" if (tgt, did) == (B, 0xEE13) else None)
    sim.delay = {(A, 0xEE13): 0.5}
    with pytest.raises(BlockedRead):
        p4("scan", "1601", "--beside", "1635", "--timeout", "5")
    assert sent(sim, B) == ["DD0A", "E370"] and "E371" not in sent(sim, A)


def test_one_request_at_a_time_to_the_same_address(sim, root):
    sim.delay = {(A, 0xE37B): 0.5}
    with DoIP("127.0.0.1", sim.port) as c:
        lanes = Lanes(c)
        lanes.read_did(1, A, 0xE37B, 5)
        lanes.read_did(2, A, 0x2B15, 5)
        assert lanes.next(time.monotonic() + 0.1) is None
        assert sent(sim, A) == ["E37B"]
        assert [lanes.next()[0], lanes.next()[0]] == [1, 2]


def test_a_module_that_only_says_wait_is_given_up_like_in_a_single_read(sim, root):
    sim.pending, sim.pending_count, sim.delay = {(A, 0xE37B)}, {(A, 0xE37B): 9}, {(A, 0xE37B): 0.2}
    with DoIP("127.0.0.1", sim.port) as c:
        lanes = Lanes(c)
        lanes.read_did(1, A, 0xE37B)
        lanes.read_did(2, B, 0x4801)
        got = dict([lanes.next(), lanes.next()])
        assert got[2].status == "ok" and got[1].status == "timeout" and "limit 8" in got[1].note
        lanes.read_did(1, A, 0x2B15)  # its late answer to the first is dropped
        assert lanes.next() == (1, Result("ok", data=bytes.fromhex("622b1500")))
