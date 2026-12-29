"""`./p4 scan A --beside B`: each module's file must hold what its own scan would have written, plus the other's name."""
import json
import os
import time
from types import SimpleNamespace

import pytest

from p4doip import cli, client, store
from p4doip.client import BlockedRead, CautionedRead, DoIP, FunctionalTarget, Lanes, Result, frame
from p4doip.loader import Archive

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
                         ("E37D", {"status": "ok", "data": "00"}), ("E37E", {"status": "nrc", "code": "21", "retryable": True}),
                         ("E37F", {"status": "timeout", "t": store.stamp()})):
            store.append_jsonl(store.scan_path(tgt, "2026-11-12"),
                               {"t": "2026-11-12T10:00:00+00:00", "tgt": "%04X" % tgt, "did": did, **rec})


@pytest.mark.parametrize("extra", [(), ("--rescan",), ("--skip-silent-after", "7")])
def test_two_modules_leave_the_records_of_two_single_scans(p4, sim, root, tmp_path, monkeypatch, extra):
    got, named = {}, {}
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
        recs = {t: timeless(here, t) for t in (A, B)}
        named[name] = [next(r for r in recs[t] if "usage_mode" in r).pop("beside", None) for t in (A, B)]
        got[name] = (recs, {t: sent(sim, t) for t in (A, B)}, sorted(out.splitlines()),
                     sorted(ln.split(" -> ")[0] for ln in err.splitlines()))
    assert got["alone"] == got["beside"]
    recs = got["beside"][0]
    assert named == {"alone": [None, None], "beside": ["1635", "1601"]}
    assert ("E37F" in got["beside"][1][A]) == (extra[:1] != ("--skip-silent-after",))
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


def test_a_late_refusal_is_dropped_and_only_its_module_waits(p4, sim, root, monkeypatch):
    monkeypatch.setattr(client, "DRAIN_QUIET_S", 1.5)
    sim.modules[A][0xE371] = b"\x07"
    sim.delay = {(A, 0xE370): 1.7}  # its refusal comes 0.7 s after the limit and 0.8 s before the quiet time is up; it names no DID
    sim.pending, sim.delay[(A, 0xE371)] = {(A, 0xE371)}, 1.5  # so the next read would still be open when the refusal comes
    p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E377", "--timeout", "1")
    got = {r["did"]: r["status"] for r in records(root, A) if "did" in r}
    assert got["E370"] == "timeout" and got["E371"] == "ok"
    assert sim.seen.index((A, read("E371"))) > sim.seen.index((B, read("E377")))
    assert by_status(root, B, "timeout") == []


class Once(set):
    """Requests that make the gateway drop the connection the first time only."""
    def __contains__(self, x):
        found = super().__contains__(x)
        self.discard(x)
        return found


LONG = "E370-E3EF"  # with a 0.05 s delay on every answer of a module: 6 s of scanning


def slow(sim, tgt):
    sim.delay.update({(tgt, d): 0.05 for d in range(0xE370, 0xE3F0)})


def on_read(sim, monkeypatch, act):
    """act(module, request) before each request is handled; "nack" from it has the gateway refuse the request."""
    real = sim._handle

    def handle(ptype, p):
        tgt, uds = int.from_bytes(p[2:4], "big"), p[4:]
        if ptype == 0x8001 and act(tgt, uds) == "nack":
            sim.seen.append((tgt, uds))
            return [(0, frame(0x8003, p[2:4] + p[:2] + b"\x02"))]
        return real(ptype, p)
    monkeypatch.setattr(sim, "_handle", handle)


def b_fails_then_a(sim, monkeypatch):
    """B leaves two reads unanswered, is refused by the gateway and goes silent; A is refused while B is being checked."""
    def act(tgt, uds):
        if (tgt, uds) == (B, read("E372")):
            sim.silent.add(B)
            return "nack"
        return "nack" if tgt == A and uds[0] == 0x22 and (B, b"\x3e\x00") in sim.seen else None
    sim.ignore = {(B, 0xE370), (B, 0xE371)}
    slow(sim, A)
    on_read(sim, monkeypatch, act)


@pytest.mark.parametrize("order", [("1635", "--beside", "1601"), ("1601", "--beside", "1635")])
def test_a_fault_in_one_leaves_the_other_to_finish_settling_its_own(p4, sim, root, monkeypatch, capsys, order):
    b_fails_then_a(sim, monkeypatch)
    with pytest.raises(SystemExit, match="NACK 02 for 1601"):
        p4("scan", *order, "--ranges", LONG, "--timeout", "0.3")
    err = capsys.readouterr().err
    assert by_status(root, B, "suspect") == ["E370", "E371"]
    assert "1635: gateway NACK 02 for 1635" in err and "The last 2 reads (E370 E371) are recorded as suspect" in err


@pytest.mark.parametrize("presses", [1, 2])
def test_ctrl_c_while_a_failed_module_is_settled(p4, sim, root, monkeypatch, capsys, presses):
    b_fails_then_a(sim, monkeypatch)
    real, left = Lanes.next, [presses]

    def stop(self, until=None):
        if left[0] and (B, b"\x3e\x00") in sim.seen:
            left[0] -= 1
            raise KeyboardInterrupt
        return real(self, until)
    monkeypatch.setattr(Lanes, "next", stop)
    with pytest.raises((KeyboardInterrupt, SystemExit)):
        p4("scan", "1635", "--beside", "1601", "--ranges", LONG, "--timeout", "0.3")
    lost = "1635: 2 unanswered reads were not recorded" in capsys.readouterr().err
    assert (by_status(root, B, "suspect"), lost) == ((["E370", "E371"], False) if presses == 1 else ([], True))


def test_two_silent_modules_both_leave_suspects(p4, sim, root, capsys):
    sim.knockout = {(A, 0xE372), (B, 0xE374)}
    with pytest.raises(SystemExit, match="recorded as suspect") as e:
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "0.3")
    a, b = by_status(root, A, "suspect"), by_status(root, B, "suspect")
    assert a == ["E37%X" % n for n in range(2, 2 + len(a))] and b == ["E37%X" % n for n in range(4, 4 + len(b))]
    assert len(a) >= 4 and len(b) >= 4 and not by_status(root, A, "timeout") + by_status(root, B, "timeout")
    said = capsys.readouterr().err + str(e.value)
    for tgt, other, dids in ((A, B, a), (B, A, b)):
        assert ("%04X stopped answering near DID %s. The last %d reads (%s) are recorded as suspect: a re-run skips them and only "
                "--paced reads them again; %04X was read at the same time (" % (tgt, dids[-1], len(dids), " ".join(dids), other)) in said


def a_fails_while_b_holds_two(sim, monkeypatch):
    sim.ignore = {(B, d) for d in range(0xE370, 0xE3F0)}
    slow(sim, A)
    on_read(sim, monkeypatch, lambda tgt, uds: "nack" if tgt == A and (B, read("E372")) in sim.seen else None)


def test_after_a_fault_the_held_reads_of_the_other_are_written(p4, sim, root, monkeypatch, capsys):
    a_fails_while_b_holds_two(sim, monkeypatch)
    with pytest.raises(SystemExit, match="NACK 02 for 1601"):
        p4("scan", "1601", "--beside", "1635", "--ranges", LONG, "--timeout", "1")
    # B still answers TesterPresent, so these are real timeouts; E372 was cut short and is left for the next run
    assert by_status(root, B, "timeout") == ["E370", "E371"] and not by_status(root, B, "suspect")
    assert sent(sim, B) == ["DD0A", "E370", "E371", "E372"]
    assert "1635: stopped because 1601 failed; re-run to resume" in capsys.readouterr().err


def test_a_module_that_passes_its_check_stops_after_it_when_the_other_failed(p4, sim, root, monkeypatch, capsys):
    """B leaves five reads unanswered; A fails while B is being checked, and B then answers the check."""
    state = {"failed": False, "answered": False}

    def act(tgt, uds):
        if (tgt, uds) == (B, read("E374")):
            sim.silent.add(B)
        elif tgt == A and uds[0] == 0x22 and (B, b"\x3e\x00") in sim.seen:
            state["failed"] = True
            sim.silent.discard(B)
            return "nack"
        elif (tgt, uds) == (B, b"\x3e\x00") and state["failed"]:
            if state["answered"]:  # a further check would find it silent, and a read that was never sent must not take the blame
                sim.silent.add(B)
            state["answered"] = True
    sim.ignore = {(B, d) for d in range(0xE370, 0xE375)}
    slow(sim, A)
    on_read(sim, monkeypatch, act)
    with pytest.raises(SystemExit, match="NACK 02 for 1601"):
        p4("scan", "1601", "--beside", "1635", "--ranges", LONG, "--timeout", "0.3")
    assert state["answered"] and by_status(root, B, "timeout") == ["E37%d" % n for n in range(5)] == sent(sim, B)[1:]
    assert not by_status(root, B, "suspect") and "1635: stopped because 1601 failed" in capsys.readouterr().err


def test_a_stop_while_a_read_waits_its_turn_does_not_mark_that_read(p4, sim, root, monkeypatch):
    sim.knockout = {(A, 0xE372)}
    real, fired = Lanes.next, []

    def stop(self, until=None):
        if not fired and any(a.uds == read("E373") and a.target == A for a in self._queue) and "E372" in sent(sim, A):
            fired.append(1)
            raise KeyboardInterrupt
        return real(self, until)
    monkeypatch.setattr(Lanes, "next", stop)
    with pytest.raises(KeyboardInterrupt):
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "0.3")
    assert by_status(root, A, "suspect") == ["E372"] and "E373" not in sent(sim, A)
    assert not by_status(root, B, "suspect")


def test_a_second_ctrl_c_ends_the_settling_that_the_first_one_began(p4, sim, root, monkeypatch, capsys):
    sim.knockout = {(A, 0xE372)}
    real, presses = Lanes.next, []

    def stop(self, until=None):
        if (not presses and "E373" in sent(sim, A)) or (len(presses) == 1 and (A, b"\x3e\x00") in sim.seen):
            presses.append(1)
            raise KeyboardInterrupt
        return real(self, until)
    monkeypatch.setattr(Lanes, "next", stop)
    with pytest.raises(KeyboardInterrupt):
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "0.5")
    assert len(presses) == 2 and not by_status(root, A, "suspect")
    assert "1601: 2 unanswered reads were not recorded" in capsys.readouterr().err


def test_a_second_fault_of_another_kind_is_printed(p4, sim, root, monkeypatch, capsys):
    a_fails_while_b_holds_two(sim, monkeypatch)
    real = store.append_jsonl

    def full(path, rec):
        if rec.get("tgt") == "1635":
            raise OSError("no space left")
        real(path, rec)
    monkeypatch.setattr(store, "append_jsonl", full)
    with pytest.raises(SystemExit, match="NACK 02 for 1601"):
        p4("scan", "1601", "--beside", "1635", "--ranges", LONG, "--timeout", "1")
    assert "1635: no space left" in capsys.readouterr().err


def test_a_read_that_silences_the_other_module_is_on_record(p4, sim, root, monkeypatch, capsys):
    on_read(sim, monkeypatch, lambda tgt, uds: sim.silent.add(B) if (tgt, uds) == (A, read("E375")) else None)
    slow(sim, A)
    slow(sim, B)
    with pytest.raises(SystemExit) as e:
        p4("scan", "1601", "--beside", "1635", "--ranges", LONG, "--timeout", "0.3")
    recs = [r for r in records(root, B) if r.get("status") == "suspect"]
    assert len(recs) == 5 and [r["beside"] for r in records(root, B) if "usage_mode" in r] == ["1601"]
    for text in (str(e.value), *(r["why"] for r in recs)):
        first, last = text.split("1601 was read at the same time (")[1].split(",")[0].split(" to ")
        assert 0xE373 <= int(first, 16) <= 0xE375 <= int(last, 16)
    assert not by_status(root, A, "suspect")
    capsys.readouterr()
    # everything that reads scan files takes the extra field and the longer text
    assert json.loads(p4("known", "1635", "--json"))["1635"]["suspects"][0]["why"] == recs[0]["why"]
    rows = json.loads(p4("export", "--module", "1635", "--all"))["rows"]
    assert [r["why"] for r in rows if r["status"] == "suspect"] == [recs[0]["why"]] * 5
    p4("didmap")
    assert len([1 for _ in Archive().scans()]) > 0


def test_the_last_read_sent_before_an_answer_is_still_named(p4, sim, root, monkeypatch):
    """A's read of E375 stays open while B answers once more and then goes silent: E375 can still be the cause."""
    after = []

    def act(tgt, uds):
        if (A, read("E375")) in sim.seen and tgt == B and uds[0] == 0x22:
            after.append(uds)
            if len(after) == 2:
                sim.silent.add(B)
    slow(sim, B)
    sim.pending, sim.delay[(A, 0xE375)] = {(A, 0xE375)}, 30
    on_read(sim, monkeypatch, act)
    with pytest.raises(SystemExit) as e:
        p4("scan", "1601", "--beside", "1635", "--ranges", LONG, "--timeout", "0.15")
    assert "1635 stopped answering" in str(e.value) and "1601 was read at the same time (E375" in str(e.value)


def test_a_read_repeated_after_a_dropped_connection_is_named_once(p4, sim, root, monkeypatch):
    sim.knockout = {(B, 0xE371)}  # B is soon silent, while A has its slow reads ahead
    slow(sim, A)
    sim.drop_on = Once([read("E374")])
    sim.pending, sim.delay[(A, 0xE375)] = {(A, 0xE375)}, 30  # A stays there, so the list is short
    with pytest.raises(SystemExit) as e:
        p4("scan", "1601", "--beside", "1635", "--ranges", LONG, "--timeout", "0.15")
    named = str(e.value).split("1601 was read at the same time (")[1].split(")")[0].split()
    assert sent(sim, A).count("E374") == 2 and named[-4:] == ["E372", "E373", "E374", "E375"] and len(set(named)) == len(named)


def test_a_scan_that_had_ended_is_not_named_as_the_cause(p4, sim, root):
    slow(sim, B)
    sim.knockout = {(B, 0xE37E)}
    with pytest.raises(SystemExit, match="recorded as suspect") as e:
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "0.5")
    assert "1601" not in str(e.value) and by_status(root, B, "suspect") == ["E37E", "E37F"]


def test_a_few_reads_are_each_named():
    assert "1601 was read at the same time (E370 E371)" in cli.Beside(A, [0xE370, 0xE371]).note()
    assert cli.Beside(A).note() == ""


def test_a_module_that_does_not_exist_stops_both(p4, sim, root):
    sim.delay = {(A, 0xE370): 0.3}
    with pytest.raises(SystemExit, match="16A1: module address does not exist"):
        p4("scan", "1601", "--beside", "16A1", "--ranges", "E370-E37F")
    assert "E37F" not in sent(sim, A) and not list(root.glob("runs/*/scan-16A1.jsonl"))


def test_a_module_waiting_to_retry_stops_with_the_other(p4, sim, root, monkeypatch, capsys):
    sim.nrc_script = {(A, 0xE370): [0x21] * 3}
    slow(sim, B)
    # after its second busy answer A waits 0.4 s; B reads every 0.05 s and is refused in that time
    on_read(sim, monkeypatch, lambda tgt, uds: "nack" if tgt == B and sent(sim, A).count("E370") == 2 else None)
    with pytest.raises(SystemExit, match="NACK 02 for 1635"):
        p4("scan", "1601", "--beside", "1635", "--ranges", LONG)
    assert sent(sim, A) == ["DD0A", "E370", "E370"]
    assert "1601: stopped because 1635 failed" in capsys.readouterr().err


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


def test_drops_on_different_requests_do_not_add_up(p4, sim, root, tmp_path, monkeypatch):
    got = []
    for name, dids in (("whole", ()), ("dropped", ("E371", "E374", "E377", "E37A", "E37D"))):
        here = new_root(tmp_path, monkeypatch, name, root)
        sim.ignore = {(A, 0xE37F)}
        sim.drop_on = Once(read(d) for d in dids)
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "0.5")
        got.append({t: timeless(here, t) for t in (A, B)})
    assert p4.err.count("connection lost") == 5 and got[0] == got[1]


def no_second_connection(monkeypatch):
    real, tries = cli.connect, []

    def connect(args, *a, **kw):
        tries.append(1)
        assert len(tries) < 20, "the run does not end"
        if len(tries) > 1:
            raise SystemExit("cannot connect")
        return real(args, *a, **kw)
    monkeypatch.setattr(cli, "connect", connect)


def test_a_car_that_went_away_ends_the_run(p4, sim, root, monkeypatch, capsys):
    no_second_connection(monkeypatch)
    sim.ignore = {(A, 0xE370), (A, 0xE371)}
    sim.knockout_drop = {(A, 0xE372)}
    with pytest.raises(SystemExit, match="cannot connect"):
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", *QUICK)
    assert sent(sim, A) == ["DD0A", "E370", "E371", "E372"]
    assert not by_status(root, A, "timeout") and not by_status(root, A, "suspect")
    assert "1601: 3 unanswered reads were not recorded" in capsys.readouterr().err


def test_a_connection_lost_for_good_while_a_stopped_module_settles_ends_the_run(p4, sim, root, monkeypatch):
    a_fails_while_b_holds_two(sim, monkeypatch)
    no_second_connection(monkeypatch)
    sim.drop_on = {b"\x3e\x00"}
    with pytest.raises(SystemExit, match="NACK 02 for 1601"):
        p4("scan", "1601", "--beside", "1635", "--ranges", LONG, "--timeout", "1")
    assert (B, b"\x3e\x00") in sim.seen and not by_status(root, B, "timeout")


@pytest.mark.parametrize("where", ["asking", "message", "new lanes", "asking again"])
def test_a_stop_that_lands_between_two_steps_loses_nothing(p4, sim, root, monkeypatch, where):
    sim.ignore = {(A, 0xE372)}
    sim.pending, sim.delay = {(B, 0xE370)}, {(B, 0xE370): 4}  # B stays at its first read
    if where != "asking":
        sim.drop_on = Once([read("E373")])
    fired = []

    def once(real, when=lambda *a: True):
        def f(*a, **kw):
            if not fired and when(*a):
                fired.append(1)
                raise KeyboardInterrupt
            return real(*a, **kw)
        return f
    if where == "asking":
        monkeypatch.setattr(Lanes, "read_did", once(Lanes.read_did, lambda lanes, who, tgt, did, *a: did == 0xE373))
    elif where == "message":
        monkeypatch.setattr(store, "now", once(store.now))
    elif where == "new lanes":
        monkeypatch.setattr(Lanes, "__init__", once(Lanes.__init__, lambda *a: read("E373") in [u for _, u in sim.seen]))
    else:
        monkeypatch.setattr(Lanes, "read_did", once(Lanes.read_did, lambda *a: read("E373") in [u for _, u in sim.seen]))
    with pytest.raises(KeyboardInterrupt):
        p4("scan", "1601", "--beside", "1635", "--ranges", "E370-E37F", "--timeout", "0.5")
    assert fired and by_status(root, A, "timeout") == ["E372"] and not by_status(root, A, "suspect")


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
        # and nothing at all if it was still waiting its turn to be sent
        dids = [d for d in ("%04X" % n for n in range(0xE372, stopped[tgt] + silent)) if d in sent(sim, tgt)]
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
    sim.ignore = {(A, 0xE370)}
    sim.pending = {(B, 0xE370), (A, 0xEE13)}                # "wait" keeps these reads open past the timeout
    sim.delay = {(B, 0xE370): 2, (A, 0xEE13): 4}
    with pytest.raises(BlockedRead):
        p4("scan", "1601", "--beside", "1635", "--timeout", "0.5")
    assert sent(sim, B) == ["DD0A", "E370"] and sent(sim, A) == ["DD0A", "E370", "EE13"]
    assert by_status(root, A, "timeout") == ["E370"]


class Wire:
    """A connection on a clock of its own: frames from A arrive at the given times, and what is sent is noted with its time."""
    sock, allow_caution = None, False

    def __init__(self, monkeypatch, frames):
        self.now, self.frames, self.sent = 0.0, list(frames), []
        monkeypatch.setattr(client, "time", SimpleNamespace(monotonic=lambda: self.now))

    def _send_diag(self, tgt, uds):
        self.sent.append((round(self.now, 2), uds))

    def _recv(self, deadline):
        assert self.now < 100, "waits for ever"
        if self.frames and self.frames[0][0] <= deadline:
            t, uds = self.frames.pop(0)
            self.now = max(self.now, t)
            return 0x8001, b"\x16\x01\x0e\x80" + uds
        self.now = max(self.now, deadline)
        return None


LATE = b"\x7f\x22\x31"


@pytest.mark.parametrize("frames, at", [
    ([], 1.25),
    ([(1.1, LATE), (1.3, LATE), (1.5, LATE)], 1.75),          # each late frame starts the 0.25 s again
    ([(1 + n / 10, LATE) for n in range(1, 60)], 3.0),        # ...for 2 s at most
])
def test_how_long_a_module_is_left_after_a_timeout(monkeypatch, frames, at):
    wire = Wire(monkeypatch, frames)
    lanes = Lanes(wire)
    lanes.read_did(1, A, 0xE370, 1)
    assert lanes.next() == (1, Result("timeout"))
    lanes.read_did(1, A, 0xE371, 1)
    lanes.next()
    assert [t for t, _ in wire.sent] == [0.0, at]


def test_a_late_reply_to_a_dropped_request_is_not_taken_for_the_next(monkeypatch):
    wire = Wire(monkeypatch, [(0.1, LATE), (0.5, b"\x62\xe3\x71\x07")])
    lanes = Lanes(wire)
    lanes.read_did(1, A, 0xE370, 1)
    assert lanes.next(0.05) is None
    lanes.drop(1)
    lanes.read_did(1, A, 0xE371, 1)
    assert lanes.next() == (1, Result("ok", data=b"\x62\xe3\x71\x07"))
    assert [uds for _, uds in wire.sent] == [read("E370"), read("E371")]


def test_a_dropped_request_leaves_nothing_to_wait_for(monkeypatch):
    wire = Wire(monkeypatch, [])
    lanes = Lanes(wire)
    lanes.read_did(1, A, 0xE370, 1)
    lanes.next()
    lanes.read_did(1, A, 0xE371, 1)
    assert lanes.next(1.1) is None  # it waits for the module to be quiet
    lanes.drop(1)
    assert lanes.next() is None and len(wire.sent) == 1


def test_an_answer_that_came_while_the_caller_was_busy_is_not_a_timeout(sim, root):
    with DoIP("127.0.0.1", sim.port) as c:
        lanes = Lanes(c)
        lanes.read_did(1, A, 0xE37B, 0.2)
        lanes._start()
        time.sleep(1)
        assert lanes.next() == (1, Result("ok", data=bytes.fromhex("62e37b03")))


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
