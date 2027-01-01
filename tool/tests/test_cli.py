import datetime
import json
import os
import shutil
import re
import signal
import time
from types import SimpleNamespace

import pytest

from p4doip import analysis, store
from p4doip.cli import diff_snapshots, main, parse_ranges
from p4doip.client import DoIP, Result, read_dids


def scan_records(root, tgt):
    files = list(root.glob("runs/*/scan-%s.jsonl" % tgt))
    assert len(files) == 1
    return [r for r in store.read_jsonl(str(files[0])) if "did" in r]


def reads_seen(sim):
    return [uds.hex() for _, uds in sim.seen if uds.hex() != "22dd0a" and uds[0] == 0x22]


def test_parse_ranges():
    assert parse_ranges("E37A-E37C,2B24") == [0xE37A, 0xE37B, 0xE37C, 0x2B24]
    assert parse_ranges("") == []  # a watch-only sweep slot scans nothing
    with pytest.raises(SystemExit):
        parse_ranges("2000-1000")


# -- scan -------------------------------------------------------------------
def test_scan_records_ok_and_nrc_and_car_state(p4, root):
    out = p4("scan", "1601", "--ranges", "E37A-E37C")
    assert "1601 E37B OK 03" in out
    recs = {r["did"]: r for r in scan_records(root, "1601")}
    assert recs["E37B"]["status"] == "ok" and recs["E37B"]["data"] == "03"
    assert recs["E37A"]["status"] == "nrc" and recs["E37A"]["code"] == "31"
    header = store.read_jsonl(str(next(root.glob("runs/*/scan-1601.jsonl"))))[0]
    assert "run" in header and "usage_mode" in header


def test_scan_never_stores_the_vin(p4, root, sim):
    sim.set(0x1601, 0xF190, "59534d" + "3458585858585858585858585858")  # split: no whole hex VIN in this file
    out = p4("scan", "1601", "--ranges", "F190")
    assert "59534d" not in out
    assert scan_records(root, "1601")[0]["data"] == "00" * 17


def test_scan_skips_dids_already_answered(p4, root, sim):
    p4("scan", "1601", "--ranges", "E37A-E37B")
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E37A-E37C")
    assert reads_seen(sim) == ["22e37c"]
    assert len(scan_records(root, "1601")) == 3


def test_scan_skips_dids_answered_on_an_earlier_day(p4, root, sim):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-10"), {"tgt": "1601", "did": "E37A", "status": "nrc", "code": "31"})
    p4("scan", "1601", "--ranges", "E37A-E37B")
    assert reads_seen(sim) == ["22e37b"]
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E37A-E37B", "--rescan")
    assert reads_seen(sim) == ["22e37a", "22e37b"]


def test_scan_like_copies_sibling_dids(p4, root):
    p4("scan", "1316", "--ranges", "F18C,DD0A")
    out = p4("scan", "1317", "--like", "1316")
    assert "1317 F18C OK 00000000" in out  # F18C is a masked DID (ECU serial number per docs/did-identity.md)
    assert {r["did"] for r in scan_records(root, "1317")} == {"F18C", "DD0A"}


def test_scan_of_missing_module_stops(p4):
    with pytest.raises(SystemExit, match="does not exist"):
        p4("scan", "16A1", "--ranges", "2B24")


def test_scan_other_nack_is_not_called_missing(p4, sim):
    sim.nack_code = 0x06
    with pytest.raises(SystemExit, match="unreachable"):
        p4("scan", "16A1", "--ranges", "2B24")


@pytest.mark.parametrize("ranges", ["E370-E37F", "E370-E372"])
def test_scan_of_dead_module_records_nothing_and_resumes(p4, root, sim, ranges):
    sim.silent.add(0x1601)
    with pytest.raises(SystemExit, match="stopped answering"):
        p4("scan", "1601", "--ranges", ranges, "--timeout", "0.05")
    assert scan_records(root, "1601") == []
    sim.silent.clear()
    p4("scan", "1601", "--ranges", ranges, "--timeout", "0.05")
    assert len(scan_records(root, "1601")) == len(parse_ranges(ranges))


def test_a_module_knocked_out_mid_scan_leaves_one_suspect_that_resume_does_not_resend(p4, root, sim):
    """T1: 1301:EE13 was read twice on 2026-11-11 because the held timeouts were dropped and the re-run began there."""
    sim.knockout.add((0x1601, 0xE372))
    with pytest.raises(SystemExit, match="are recorded as suspect"):
        p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    recs = scan_records(root, "1601")
    held = ["E372", "E373", "E374", "E375", "E376"]  # the read that did it and the four sent before the module was checked
    assert [r["did"] for r in recs if r["status"] == "suspect"] == held
    assert not [r for r in recs if r["status"] == "timeout"]
    sim.silent.clear()
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    sent = reads_seen(sim)
    assert not [d for d in held if "22" + d.lower() in sent] and "22e377" in sent
    sim.seen.clear()
    sim.knockout.clear()
    p4("scan", "1601", "--ranges", "E370-E37F", "--rescan", "--timeout", "0.05")  # --rescan does not lift it either
    assert "22e372" not in reads_seen(sim) and "22e370" in reads_seen(sim)
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E370-E37F", "--paced", "0", "--timeout", "0.05")  # a careful scan settles them
    assert reads_seen(sim) == ["22" + d.lower() for d in held]
    assert not [r for r in store.load_scans(0x1601).values() if r["status"] == "suspect"]


def test_a_stall_while_rereading_known_dids_does_not_mark_them_suspect(p4, root, sim):
    """Daily re-reads (--rescan) of DIDs that have answered before: a stall there must not empty the known-OK lists."""
    p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    known = store.known_ok(0x1601)
    assert 0xE37B in known
    sim.silent.add(0x1601)
    sim.ignore = {(0x1601, d) for d in range(0xE370, 0xE380)}
    with pytest.raises(SystemExit):
        p4("scan", "1601", "--ranges", "E370-E37F", "--rescan", "--timeout", "0.05")
    assert store.known_ok(0x1601) == known


@pytest.mark.parametrize("stop", [KeyboardInterrupt(), SystemExit("gateway NACK")])
def test_a_scan_stopped_with_unanswered_reads_pending_still_settles_them(p4, root, sim, monkeypatch, stop):
    """Fewer than five timeouts held when the scan ends early: they used to be dropped and sent again next run."""
    from p4doip.client import DoIP
    sim.knockout.add((0x1601, 0xE372))
    real = DoIP.read_did

    def cut(self, target, did, timeout=1.0):
        if did == 0xE374:
            real(self, target, did, timeout)  # sent, then the stop lands
            raise stop
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", cut)
    with pytest.raises(type(stop)):
        p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    # E374 was in flight when the scan stopped: it may be the one that did it, so it is marked with the rest
    assert [(r["did"], r["status"]) for r in scan_records(root, "1601") if r["status"] not in ("ok", "nrc")] == \
        [("E372", "suspect"), ("E373", "suspect"), ("E374", "suspect")]


def test_a_scan_stopped_before_the_next_read_goes_out_does_not_mark_that_read(p4, root, sim, monkeypatch):
    """After a timeout the client waits for late answers before it sends; a stop there leaves the next DID unsent."""
    from p4doip.client import DoIP
    sim.knockout.add((0x1601, 0xE372))
    real, fired = DoIP._drain, []

    def drain(self, *a):
        if not fired:
            fired.append(1)
            raise KeyboardInterrupt
        real(self, *a)
    monkeypatch.setattr(DoIP, "_drain", drain)
    with pytest.raises(KeyboardInterrupt):
        p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    assert [r["did"] for r in scan_records(root, "1601") if r["status"] == "suspect"] == ["E372"]
    assert "22e372" in reads_seen(sim) and "22e373" not in reads_seen(sim)


def test_a_scan_stopped_before_a_second_try_marks_the_read_that_was_sent_once(p4, root, sim, monkeypatch):
    sim.nrc_script[(0x1601, 0xE372)] = [0x21]

    def sleep(_):
        sim.silent.add(0x1601)
        raise KeyboardInterrupt
    monkeypatch.setattr("p4doip.cli.time.sleep", sleep)
    with pytest.raises(KeyboardInterrupt):
        p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    assert [r["did"] for r in scan_records(root, "1601") if r["status"] == "suspect"] == ["E372"]


def test_a_scan_stopped_during_the_read_that_silenced_the_module_marks_that_read(p4, root, sim, monkeypatch):
    from p4doip.client import DoIP
    sim.knockout.add((0x1601, 0xE372))
    real = DoIP.read_did

    def cut(self, target, did, timeout=1.0):
        if did == 0xE372:
            real(self, target, did, timeout)  # sent, the module goes silent, and the stop lands before the timeout is noted
            raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", cut)
    with pytest.raises(KeyboardInterrupt):
        p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    assert [(r["did"], r["status"]) for r in scan_records(root, "1601")][-1] == ("E372", "suspect")


def test_suspects_show_in_known_json_and_stay_out_of_export(p4, root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"t": "2026-11-12T10:00:00+00:00", "tgt": "1601", "did": "E372", "status": "suspect", "why": "w"})
    assert json.loads(p4("known", "1601", "--json"))["1601"]["suspects"] == [{"did": "E372", "why": "w"}]
    assert not [r for r in json.loads(p4("export", "--module", "1601"))["rows"] if r["did"] == "E372"]
    assert [r["status"] for r in json.loads(p4("export", "--module", "1601", "--all"))["rows"] if r["did"] == "E372"] == ["suspect"]


def test_a_scan_stopped_with_timeouts_from_a_live_module_records_them_as_timeouts(p4, root, sim, monkeypatch):
    from p4doip.client import DoIP
    sim.ignore = {(0x1601, 0xE372), (0x1601, 0xE373)}
    real = DoIP.read_did

    def cut(self, target, did, timeout=1.0):
        if did == 0xE374:
            raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", cut)
    with pytest.raises(KeyboardInterrupt):
        p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    recs = [(r["did"], r["status"]) for r in scan_records(root, "1601")]
    assert recs[-2:] == [("E372", "timeout"), ("E373", "timeout")]  # the module answers: real timeouts
    assert "E374" not in [d for d, _ in recs]                         # the read cut short is not one: the next run sends it


def test_a_module_silent_because_the_gateway_went_too_leaves_no_suspect(p4, root, sim):
    sim.knockout.add((0x1601, 0xE372))
    sim.silent.add(0x1001)  # the car going to sleep takes the gateway with it
    with pytest.raises(SystemExit, match="Re-run to resume"):
        p4("scan", "1601", "--ranges", "E370-E37F", "--timeout", "0.05")
    assert not [r for r in scan_records(root, "1601") if r["status"] == "suspect"]


def test_a_scan_of_the_gateway_that_goes_quiet_marks_its_reads_for_a_test_on_their_own(p4, root, sim):
    sim.set(0x1001, 0xD900, "01")
    sim.set(0x1001, 0xD904, "01")
    sim.knockout.add((0x1001, 0xD901))
    with pytest.raises(SystemExit) as e:
        p4("scan", "1001", "--ranges", "D900-D90F", "--timeout", "0.05")
    command = str(e.value).split("./p4 ")[1].split()
    del e  # it holds the first run's connection open, and the gateway takes one tester
    assert command[:4] == ["scan", "1001", "--ranges", "D901,D902,D903,D904,D905"]
    marked = [r for r in scan_records(root, "1001") if r["status"] == "suspect"]
    assert [r["did"] for r in marked] == ["D901", "D902", "D903", "D904", "D905"] and {r["test"] for r in marked} == {"alone"}
    sim.silent.clear()  # the car is awake again
    sim.knockout.clear()
    sim.seen.clear()
    p4("scan", "1001", "--ranges", "D900-D905", "--rescan", "--timeout", "0.05")
    assert reads_seen(sim) == ["22d900"]
    assert command[4:] == ["--paced", "2", "--rescan"]
    p4(*["0" if w == "2" else w for w in command])  # as printed, without the pauses
    assert store.load_scans(0x1001)[0xD904]["status"] == "ok"  # its own test clears it


def test_a_gateway_that_drops_the_connection_and_stays_away_marks_the_read_in_flight(p4, root, sim, monkeypatch):
    from p4doip import cli
    sim.set(0x1001, 0xD900, "01")
    sim.knockout_drop.add((0x1001, 0xD901))
    real = cli.connect

    def gone(args, *a, **kw):
        if 0x1001 in sim.silent:
            raise SystemExit("cannot connect to the gateway")
        return real(args, *a, **kw)
    monkeypatch.setattr(cli, "connect", gone)
    with pytest.raises(SystemExit):
        p4("scan", "1001", "--ranges", "D900-D90F", "--timeout", "0.05")
    marked = [r for r in scan_records(root, "1001") if r["status"] == "suspect"]
    assert [(r["did"], r["test"]) for r in marked] == [("D901", "alone")]


def test_a_gateway_that_drops_every_try_of_a_read_and_comes_back_marks_it(p4, root, sim, capsys):
    sim.set(0x1001, 0xD900, "01")
    sim.drop_on.add(bytes.fromhex("22d901"))
    with pytest.raises(SystemExit):
        p4("scan", "1001", "--ranges", "D900-D90F", "--timeout", "0.05")
    marked = [r for r in scan_records(root, "1001") if r["status"] == "suspect"]
    assert [(r["did"], r["test"]) for r in marked] == [("D901", "alone")]
    assert "--ranges D901 --paced 2 --rescan" in capsys.readouterr().err


def test_another_module_that_drops_every_try_of_a_read_is_handled_as_before(p4, root, sim):
    sim.drop_on.add(bytes.fromhex("22e37b"))
    with pytest.raises(SystemExit):
        p4("scan", "1601", "--ranges", "E37A-E37F", "--timeout", "0.05")
    assert not [r for r in scan_records(root, "1601") if r["status"] == "suspect"]


@pytest.mark.parametrize("answered_before", [False, True])
def test_the_gateway_has_to_go_quiet_twice_in_its_own_test_before_a_read_is_a_hazard(p4, root, sim, answered_before):
    if answered_before:
        sim.set(0x1001, 0xD901, "01")
        p4("scan", "1001", "--ranges", "D901", "--timeout", "0.05")
    sim.knockout.add((0x1001, 0xD901))
    test = ("scan", "1001", "--ranges", "D901", *PACED, "--rescan", "--recover", "0.2")
    with pytest.raises(SystemExit, match="test it once more"):
        p4(*test)
    assert store.load_scans(0x1001)[0xD901]["status"] == "suspect"
    sim.silent.clear()
    sim.seen.clear()
    p4("scan", "1001", "--ranges", "D901", "--rescan", "--timeout", "0.05")
    assert "22d901" not in reads_seen(sim) and 0xD901 not in store.known_ok(0x1001)
    with pytest.raises(SystemExit, match="hazards.yaml"):
        p4(*test)
    assert store.load_scans(0x1001)[0xD901]["status"] == "hazard"


def test_the_scan_that_marked_a_gateway_read_does_not_count_as_one_of_its_two_tests(p4, root, sim):
    sim.set(0x1001, 0xD900, "01")
    sim.knockout.add((0x1001, 0xD901))
    test = ("scan", "1001", "--ranges", "D901", *PACED, "--rescan", "--recover", "0.2")
    with pytest.raises(SystemExit):
        p4("scan", "1001", "--ranges", "D900-D901", "--timeout", "0.05")
    assert store.load_scans(0x1001)[0xD901]["test"] == "alone"
    sim.silent.clear()
    with pytest.raises(SystemExit, match="test it once more"):
        p4(*test)
    sim.silent.clear()
    sim.knockout.clear()
    p4(*test)  # answered (refused): the count starts again
    sim.knockout.add((0x1001, 0xD901))
    with pytest.raises(SystemExit, match="test it once more"):
        p4(*test)
    assert "hazard" not in [r["status"] for r in scan_records(root, "1001")]


def test_a_read_the_gateway_itself_refuses_is_a_hazard_at_once(p4, root, sim):
    sim.nack_dids.add((0x1001, 0xD901))
    with pytest.raises(SystemExit):
        p4("scan", "1001", "--ranges", "D901", *PACED, "--recover", "0.2")
    assert store.load_scans(0x1001)[0xD901]["status"] == "hazard"


def test_a_cleared_hazard_of_the_gateway_takes_two_quiet_tests_again(root):
    recs = [{"t": "2026-12-30T10:00:00+00:00", "status": "suspect", "test": "alone", "paced": True},
            {"t": "2026-12-30T11:00:00+00:00", "status": "hazard"}]
    for r in recs:
        store.append_jsonl(store.scan_path(0x1001), {**r, "tgt": "1001", "did": "D901"})
        assert store.went_quiet_alone(0x1001, 0xD901) == (r["status"] == "suspect")


def test_a_gateway_that_never_answered_in_the_run_marks_nothing(p4, root, sim):
    sim.silent.add(0x1001)
    with pytest.raises(SystemExit):
        p4("scan", "1001", "--ranges", "D900-D90F", "--timeout", "0.05")
    assert not [r for r in scan_records(root, "1001") if r["status"] == "suspect"]


def test_timeouts_from_a_live_module_are_recorded_but_retried_next_time(p4, root, sim):
    sim.ignore = {(0x1601, d) for d in range(0xE370, 0xE376)}
    p4("scan", "1601", "--ranges", "E370-E375", "--timeout", "0.05")
    assert [r["status"] for r in scan_records(root, "1601")] == ["timeout"] * 6
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E370-E375", "--timeout", "0.05")
    assert len(reads_seen(sim)) == 6


def test_scan_survives_the_gateway_dropping_the_connection(p4, root, sim):
    sim.drop_after = 2
    p4("scan", "1601", "--ranges", "E378-E37C")
    assert {r["did"] for r in scan_records(root, "1601")} == {"E378", "E379", "E37A", "E37B", "E37C"}


# -- adaptive timeout ----------------------------------------------------------
def adaptive_spy(monkeypatch):
    """Record the timeout asked for every DID read (usage-mode reads pass none, so they stay out)."""
    from p4doip import cli
    asked = []
    real = cli.Link.do

    def spy(self, method, *a, **kw):
        if method == "read_did" and len(a) >= 3:
            asked.append(a[2])
        return real(self, method, *a, **kw)
    monkeypatch.setattr(cli.Link, "do", spy)
    return asked


def test_adaptive_timeout_drops_probes_and_restores():
    from p4doip.cli import ADAPT_AFTER, ADAPT_PROBE_EVERY, AdaptiveTimeout
    assert AdaptiveTimeout(0.5).short == 0.2 and AdaptiveTimeout(1.0).short == 0.4
    assert AdaptiveTimeout(0.4).short == 0.2  # the 0.2 s floor
    a = AdaptiveTimeout(0.5)
    seq = []
    for _ in range(ADAPT_PROBE_EVERY + ADAPT_AFTER):
        seq.append(a.next())
        a.seen("timeout")
    assert seq[:ADAPT_AFTER] == [0.5] * ADAPT_AFTER
    assert set(seq[ADAPT_AFTER:ADAPT_AFTER + ADAPT_PROBE_EVERY - 1]) == {0.2}
    assert seq[ADAPT_AFTER + ADAPT_PROBE_EVERY - 1] == 0.5  # every 50th DID in the short state probes at full
    assert a.next() == 0.2                                  # and the state carries on afterwards
    a.seen("nrc")                                           # any non-timeout answer restores the full timeout
    assert a.next() == 0.5


def test_scan_adaptive_timeout_shortens_after_silent_dids(p4, root, sim, monkeypatch):
    asked = adaptive_spy(monkeypatch)
    sim.ignore = {(0x1601, d) for d in range(0xE370, 0xE386)}  # 22 DIDs the (alive) module never answers
    p4("scan", "1601", "--ranges", "E370-E385", "--adaptive-timeout", "--timeout", "0.05")
    assert asked[:20] == [0.05] * 20       # the first 20 silences cost the full timeout
    assert asked[20:] == [0.2] * 2         # then 40% of it, min 0.2 s
    assert [r["status"] for r in scan_records(root, "1601")] == ["timeout"] * 22  # recorded exactly as before


def test_scan_adaptive_timeout_an_answer_restores_the_full_timeout(p4, root, sim, monkeypatch):
    asked = adaptive_spy(monkeypatch)
    sim.ignore = {(0x1601, d) for d in range(0xE370, 0xE385)} | {(0x1601, 0xE386)}
    sim.set(0x1601, 0xE385, "07")
    p4("scan", "1601", "--ranges", "E370-E386", "--adaptive-timeout", "--timeout", "0.05")
    # E384 times out short, E385 answers (still asked short), E386 is back at the full timeout
    assert asked == [0.05] * 20 + [0.2, 0.2] + [0.05]


def test_adaptive_timeout_is_refused_with_paced(p4):
    with pytest.raises(SystemExit, match="paced"):
        p4("scan", "1601", "--ranges", "E37A", "--adaptive-timeout", "--paced", "0")


# -- stored results ------------------------------------------------------------
def test_a_later_timeout_or_refusal_does_not_demote_a_known_ok(root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-10"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-11"), {"tgt": "1601", "did": "E37B", "status": "timeout"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37B", "status": "nrc", "code": "22"})
    assert store.known_ok(0x1601) == [0xE37B]
    store.append_jsonl(store.scan_path(0x1601, "2026-11-13"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "09"})
    assert store.load_scans(0x1601)[0xE37B]["data"] == "09"


def test_import_legacy(p4, root):
    reads = root / "local" / "reads"
    reads.mkdir(parents=True)
    reads.joinpath("x-sweep.txt").write_text(
        "routing activation 0e8010011000000000\n1601 2B24 OK 00010000\n1601 2B00 NRC 31\n"
        "16A1 2B24 NACK 03\n1601 2B01 no response\n1601 2B24 OK 00010000\ngarbage\n")
    out = p4("import-legacy")
    assert "1601: 3 DIDs" in out
    assert store.known_ok(0x1601) == [0x2B24]
    with pytest.raises(SystemExit, match="already has scan files"):
        p4("import-legacy")


# -- discover ----------------------------------------------------------------
def test_discover_finds_modules_the_broadcast_misses(p4):
    out = p4("discover", "--start", "1250", "--end", "1320", "--timeout", "0.1")
    assert "1251 HUD" in out
    assert "1316" in out and "1317" in out
    assert "answering: 3" in out


def test_discover_reports_silent_and_missing_within_range_only(p4, sim):
    sim.silent.add(0x1316)
    out = p4("discover", "--start", "1310", "--end", "1320", "--timeout", "0.1")
    assert "1316 silent" in out
    missing = next(line for line in out.splitlines() if line.startswith("in catalogue but not answering"))
    assert "1316" in missing and "1314" in missing and "1601" not in missing


def test_discover_warns_when_nacks_are_not_unknown_address(p4, sim):
    sim.nack_code = 0x02
    out = p4("discover", "--start", "1310", "--end", "1315", "--timeout", "0.1")
    assert "WARNING" in out and "NACK 02" in out


# -- snapshot / diff -----------------------------------------------------------
def test_snapshot_then_diff_shows_only_what_changed(p4, sim):
    p4("scan", "1601", "--ranges", "E37B,2B1A,2B20")
    p4("snapshot", "before", "1601")
    sim.set(0x1601, 0xE37B, "09")
    sim.set(0x1601, 0x2B1A, "00000400")
    p4("snapshot", "after", "1601")
    out = p4("diff", "before", "after")
    assert "1601:E37B 03 -> 09" in out and "Parking brake state" in out
    assert "1601:2B1A 00000100 -> 00000400" in out
    assert "2 changed" in out


def test_diff_finds_snapshots_from_other_days(p4, root):
    for day, val in (("2026-11-10", "03"), ("2026-11-11", "09")):
        d = root / "runs" / day
        d.mkdir(parents=True)
        (d / ("snap-%s.json" % day[-2:])).write_text(json.dumps({"values": {"1601:E37B": val}}))
    assert "1601:E37B 03 -> 09" in p4("diff", "10", "11")
    with pytest.raises(SystemExit, match="no snapshot"):
        p4("diff", "10", "nope")


@pytest.mark.parametrize("flag", [[], ["--json"]])
def test_diff_never_prints_a_private_value(p4, root, flag):
    for name, values in (("a", {"1011:41AE": "aa01", "1601:E37B": "01"}), ("b", {"1011:41AE": "aa02", "1601:E37B": "02"}), ("c", {}),
                         ("d", {"1011:41AE": "NRC 22"})):
        path = root / "runs" / "2026-12-30" / ("snap-%s.json" % name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"t": "x", "values": values}))
    out = p4("diff", "a", "b", *flag)
    assert "aa01" not in out and "aa02" not in out and "1011:41AE" in out and "[private]" in out and "02" in out
    out = p4("diff", "a", "c", *flag)
    assert "aa01" not in out and "[private]" in out
    out = p4("diff", "a", "d", *flag)
    assert "aa01" not in out and "[private]" in out and "NRC 22" in out  # a failed read is not a value


def test_diff_snapshots_handles_missing_keys():
    assert diff_snapshots({"a": "1"}, {"a": "1", "b": "2"}) == [("b", None, "2")]


# -- watch -------------------------------------------------------------------
def test_watch_prints_changes_with_decoded_value(p4, sim, root):
    sim.script[(0x1601, 0xE37B)] = ["03", "05", "09"]
    out = p4("watch", "1601:E37B", "--passes", "3", "--name", "t", "--baseline", "0")
    assert "1601:E37B CHANGE 03 -> 05  [epb_state=moving]" in out
    assert "1601:E37B CHANGE 05 -> 09  [epb_state=released]" in out
    assert "1601:E37B 03" not in out.replace("CHANGE 03", "")  # first value is quiet by default
    assert "1601:E37B 03" in next(root.glob("runs/*/watch-t.log")).read_text()


def test_watch_never_hides_a_value_by_default(p4, sim):
    sim.script[(0x1601, 0xE37B)] = ["03", "05", "09", "05", "03", "05", "09", "05"]  # two quick apply/release cycles
    out = p4("watch", "1601:E37B", "--passes", "8", "--baseline", "0")
    assert out.count("CHANGE") == 7 and "MUTED" not in out


def test_watch_baseline_hides_only_values_that_move_on_their_own(p4, sim, root):
    sim.script[(0x1601, 0x2B20)] = ["%08x" % n for n in range(40)]          # drifts constantly
    sim.script[(0x1601, 0xE37B)] = ["03"] * 12 + ["09"]                      # changes once, after the baseline
    out = p4("watch", "1601:2B20,E37B", "--passes", "14", "--baseline", "0.3", "--interval", "0.05", "--name", "b")
    assert "baseline over: 1 noisy values hidden" in out
    assert "1601:E37B CHANGE 03 -> 09" in out
    assert "1601:2B20 CHANGE" not in out
    assert "1601:2B20 noisy" in next(root.glob("runs/*/watch-b.log")).read_text()


def test_watch_mute_option_logs_the_change_that_triggered_it(p4, sim, root):
    sim.script[(0x1601, 0x2B20)] = ["%08x" % n for n in range(8)]
    out = p4("watch", "1601:2B20", "--passes", "8", "--mute", "3", "--name", "m", "--baseline", "0")
    assert out.count("CHANGE") == 3
    assert "MUTED after 00000003 -> 00000004" in out
    assert "noisy" in next(root.glob("runs/*/watch-m.log")).read_text()


def test_watch_whole_module_uses_known_dids_and_hide(p4, sim):
    p4("scan", "1601", "--ranges", "E37B,2B15")
    sim.script[(0x1601, 0x2B15)] = ["00", "03"]
    sim.script[(0x1601, 0xE37B)] = ["03", "09"]
    out = p4("watch", "1601", "--passes", "2", "--hide", "1601:E37B", "--baseline", "0")
    assert "1601:2B15 CHANGE 00 -> 03" in out and "E37B" not in out


def test_watch_keeps_going_when_the_gateway_drops_it(p4, sim):
    sim.script[(0x1601, 0xE37B)] = ["03", "03", "09"]
    sim.drop_after = 1
    out = p4("watch", "1601:E37B", "--passes", "3", "--baseline", "0")
    assert "ERROR connection lost" in out and "1601:E37B CHANGE 03 -> 09" in out


def test_watch_without_known_dids_says_what_to_do(p4):
    with pytest.raises(SystemExit, match="run scan first"):
        p4("watch", "1635", "--passes", "1")


# -- watch --multi: several DIDs of a module in one request, logged as single reads would be -------------------
def reads_sent(sim):
    """Each 0x22 the simulator received, as (module, [DIDs])."""
    return [("%04X" % tgt, ["%04X" % d for d in read_dids(uds)]) for tgt, uds in sim.seen if uds[:1] == b"\x22"]


def log_lines(root, name):
    return [ln.split(" ", 1)[1] for ln in next(root.glob("runs/*/watch-%s.log" % name)).read_text().splitlines()]


def value_lines(root, name):
    """A watch log without its stamps, header and pass lines: what was read, in order."""
    return [ln for ln in log_lines(root, name) if not re.match(r"pass \d+: |connected: |multi: ", ln)]


def bare(lines):
    """Lines without the decoded value in brackets."""
    return [ln.split("  [")[0] for ln in lines]


def values_by_pass(root, name):
    """The value lines of each pass, sorted: a watch with --multi reads a module's DIDs together, so within a pass
    the order of the lines may differ from the watch list's."""
    out = [[]]
    for ln in log_lines(root, name):
        if re.match(r"pass \d+: ", ln):
            out.append([])
        elif not ln.startswith(("connected: ", "multi: ")):
            out[-1].append(ln)
    return [sorted(p) for p in out]


def pass_lines(root, name):
    return [ln.split("s, ", 1)[1] for ln in log_lines(root, name) if re.match(r"pass \d+: ", ln)]


def test_watch_multi_learns_lengths_alone_then_asks_for_a_module_in_one_request(p4, sim, root):
    sim.script[(0x1601, 0xE37B)] = ["03", "05", "09"]
    out = p4("watch", "1601:E37B,2B15", "1635:4801", "1601:2B1A", "--passes", "3", "--multi", "8", "--name", "m", "--baseline", "0")
    assert "1601:E37B CHANGE 03 -> 05  [epb_state=moving]" in out and "1601:E37B CHANGE 05 -> 09  [epb_state=released]" in out
    assert reads_sent(sim) == [("1601", ["E37B"]), ("1601", ["2B15"]), ("1635", ["4801"]), ("1601", ["2B1A"]),
                               ("1601", ["E37B", "2B15", "2B1A"]), ("1635", ["4801"]),
                               ("1601", ["E37B", "2B15", "2B1A"]), ("1635", ["4801"])]
    assert pass_lines(root, "m") == ["4 answered, 0 failed, 4 requests", "4 answered, 0 failed, 2 requests", "4 answered, 0 failed, 2 requests"]


def test_watch_without_multi_writes_the_pass_line_as_before(p4, sim, root):
    p4("watch", "1601:E37B,2B15", "--passes", "2", "--name", "s", "--baseline", "0")
    assert pass_lines(root, "s") == ["2 answered, 0 failed", "2 answered, 0 failed"]
    assert reads_sent(sim) == [("1601", ["E37B"]), ("1601", ["2B15"])] * 2


# -- watch --gap and --timeout: for a module that misses reads sent back to back --------------------------------
def test_watch_gap_pauses_before_every_read(p4, sim, root):
    sim.script[(0x1601, 0xE37B)] = ["03", "05"]
    t = time.monotonic()
    out = p4("watch", "1601:E37B,2B15", "--passes", "2", "--name", "g1", "--baseline", "0", "--gap", "0.1")
    assert time.monotonic() - t >= 0.4                     # two passes of two reads
    assert "1601:E37B CHANGE 03 -> 05" in out
    assert reads_sent(sim) == [("1601", ["E37B"]), ("1601", ["2B15"])] * 2
    assert pass_lines(root, "g1") == ["2 answered, 0 failed"] * 2
    assert float(re.match(r"pass 1: ([\d.]+)s", [ln for ln in log_lines(root, "g1") if ln.startswith("pass 1")][0])[1]) >= 0.2


def test_watch_timeout_tells_a_late_answer_from_none(p4, sim, root, capsys):
    sim.delay[(0x1601, 0xE37B)] = 1.2
    sim.ignore.add((0x1601, 0x2B15))
    out = p4("watch", "1601:E37B,2B15,2B1A", "--passes", "1", "--name", "late", "--baseline", "0", "--timeout", "3", "--show-first")
    lines = log_lines(root, "late")
    slow = [ln for ln in lines if ln.startswith("slow: ")]
    assert len(slow) == 1 and re.match(r"slow: 1601:E37B: answer after [12]\.\d{3}s$", slow[0])
    assert lines.index(slow[0]) < [i for i, ln in enumerate(lines) if ln.startswith("1601:E37B 03")][0]
    assert "1601:2B15 no response" in lines and pass_lines(root, "late") == ["2 answered, 1 failed"]
    assert "slow:" not in out


def test_watch_slow_note_leaves_out_the_wait_after_an_unanswered_read(p4, sim, root):
    sim.ignore.add((0x1601, 0xE37B))
    sim.delay[(0x1601, 0x2B15)] = 0.7                      # with the quarter second of listening before it: close to 1 s
    sim.delay[(0x1601, 0x2B1A)] = 1.2
    p4("watch", "1601:E37B,2B15,E37B,2B1A", "--passes", "1", "--name", "dr", "--baseline", "0", "--timeout", "1.9")
    slow = [ln for ln in log_lines(root, "dr") if ln.startswith("slow: ")]
    assert [ln.split(": ")[1] for ln in slow] == ["1601:2B1A"]
    assert 1.2 <= float(slow[0].split("after ")[1].rstrip("s")) < 1.45


def test_a_paced_watch_names_its_settings_and_events_allows_for_them(p4, sim, root):
    p4("watch", "1601:E37B,2B15", "--passes", "1", "--name", "n1", "--baseline", "0", "--gap", "0.05", "--timeout", "3")
    p4("watch", "1601:E37B,2B15", "--passes", "1", "--name", "n2", "--baseline", "0")
    paced, plain = log_lines(root, "n1")[0], log_lines(root, "n2")[0]
    assert paced.startswith("connected: 2 reads per pass, gap 0.05s, timeout 3s -> ") and plain.startswith("connected: 2 reads per pass -> ")
    assert analysis.pass_reads(plain) == 2 and analysis.pass_reads("ERROR x") is None
    assert analysis.first_pass_secs(analysis.pass_reads(paced)) >= 2 * (0.05 + 3 + 2) + 2

    assert analysis.pass_reads("connected: 2 reads per pass, gap %gs, timeout %gs -> x" % (0.00005, 6)) == 6

    def change(header):
        day = "2027-01-01T10:%s.000+00:00 "
        log = [day % "00:00" + "connected: 1 reads per pass -> x", day % "00:01" + "1601:E37B 03", day % "01:00" + "ERROR connection lost: x; reconnecting",
               day % "05:00" + header, day % "05:07" + "1601:E37B CHANGE 03 -> 05"]
        return analysis.did_changes(log, datetime.date(2027, 1, 1), "E37B", "x")[0]
    assert change("connected: 1 reads per pass, gap 0s, timeout 6s -> x").why == "break"
    assert change("connected: 1 reads per pass -> x").why == ""


def test_watch_gap_is_not_counted_as_a_slow_answer(p4, sim, root):
    p4("watch", "1601:E37B", "--passes", "1", "--name", "both", "--baseline", "0", "--gap", "1", "--timeout", "2")
    assert pass_lines(root, "both") == ["1 answered, 0 failed"]
    assert not [ln for ln in log_lines(root, "both") if ln.startswith("slow: ")]


def test_watch_waits_one_second_unless_told_otherwise(p4, sim, root):
    sim.delay[(0x1601, 0xE37B)] = 1.3
    p4("watch", "1601:E37B", "--passes", "1", "--name", "std", "--baseline", "0")
    assert "1601:E37B no response" in log_lines(root, "std")
    assert not [ln for ln in log_lines(root, "std") if ln.startswith("slow: ")]


def test_watch_without_a_longer_wait_notes_no_slow_answer(p4, sim, root):
    """A DID that says "pending" first may take seconds within the standard wait: existing logs must not grow a line for it."""
    sim.pending.add((0x1601, 0xE37B))
    sim.delay[(0x1601, 0xE37B)] = 1.2
    p4("watch", "1601:E37B", "--passes", "1", "--name", "pend", "--baseline", "0")
    assert pass_lines(root, "pend") == ["1 answered, 0 failed"]
    assert not [ln for ln in log_lines(root, "pend") if ln.startswith("slow: ")]


def test_a_slow_note_is_no_reading_and_no_break():
    log = ["2027-01-01T10:00:00.000+00:00 connected: 1 reads per pass -> x", "2027-01-01T10:00:01.300+00:00 slow: 1301:EE12: answer after 1.300s",
           "2027-01-01T10:00:01.301+00:00 1301:EE12 01", "2027-01-01T10:00:01.302+00:00 pass 1: 1.302s, 1 answered, 0 failed"]
    assert [analysis.is_note(ln) for ln in log] == [False, True, False, False]
    day = datetime.date(2027, 1, 1)
    log += ["2027-01-01T10:00:02.700+00:00 slow: 1301:EE12: answer after 1.390s", "2027-01-01T10:00:02.701+00:00 1301:EE12 CHANGE 01 -> 02"]
    with_note, without = {}, {}
    plain = [ln for ln in log if " slow: " not in ln]
    assert analysis.readings(log, day, with_note) == analysis.readings(plain, day, without)
    assert not with_note["unparsed"] and with_note["breaks"] == without["breaks"]
    counts = {}
    assert analysis.did_changes(log, day, "EE12", "x", counts) == analysis.did_changes(plain, day, "EE12", "x")
    assert not counts.get("unparsed")


@pytest.mark.parametrize("flags", [["--gap", "-1"], ["--gap", "1.1"], ["--gap", "nan"], ["--timeout", "0.9"], ["--timeout", "11"], ["--timeout", "nan"],
                                   ["--gap", "0.1", "--multi", "4"], ["--timeout", "2", "--multi", "4"]])
def test_watch_gap_and_timeout_refuse_what_they_cannot_do(p4, sim, flags):
    with pytest.raises(SystemExit, match="--gap|--timeout"):
        p4("watch", "1601:E37B", "--passes", "1", *flags)
    assert reads_sent(sim) == []


def scripted(sim):
    sim.script[(0x1601, 0xE37B)] = ["03", "05", "05", "09", "03"]
    sim.script[(0x1601, 0x2B20)] = ["%08x" % n for n in range(3)]
    sim.nrc_script[(0x1601, 0x2B15)] = [0x22, 0x22]   # refused twice, then it answers
    sim.script[(0x1635, 0x49EF)] = ["01", "01", "02"]


@pytest.mark.parametrize("knob", ["plain", "omit", "limit", "reply_limit", "silent", "refuses_one_in_a_request"])
def test_watch_multi_logs_what_single_reads_log(p4, sim, root, knob):
    specs = ["1601:E37B,2B15,2B20,2B1A,2B24", "1635:4801,49EF,DA19", "1A01:42F2", "1601:9999"]
    scripted(sim)
    p4("watch", *specs, "--passes", "6", "--name", "single", "--baseline", "0")
    sim.seen.clear()
    scripted(sim)
    if knob == "omit":
        sim.multi_omit.update({0x1601, 0x1635})
    elif knob == "limit":
        sim.multi_limit[0x1601] = 3
    elif knob == "reply_limit":
        sim.multi_reply_limit[0x1601] = 12
    elif knob == "silent":
        sim.multi_silent.add(0x1635)
    elif knob == "refuses_one_in_a_request":
        sim.multi_nrc[(0x1601, 0x2B1A)] = 0x31
    p4("watch", *specs, "--passes", "6", "--multi", "8", "--name", "multi", "--baseline", "0")
    assert values_by_pass(root, "multi") == values_by_pass(root, "single") and len(values_by_pass(root, "multi")) == 7
    assert any(len(dids) > 1 for _, dids in reads_sent(sim))
    assert len(reads_sent(sim)) < 6 * 10


def test_watch_multi_halves_the_request_when_the_module_says_it_is_too_long(p4, sim, root):
    sim.multi_limit[0x1601] = 2
    p4("watch", "1601:E37B,2B15,2B1A,2B20,2B24", "--passes", "4", "--multi", "5", "--name", "h", "--baseline", "0")
    sent = [dids for _, dids in reads_sent(sim)]
    assert sent[5] == ["E37B", "2B15", "2B1A", "2B20", "2B24"] and sent[6:11] == [[d] for d in sent[5]]  # refused: alone this pass
    assert sent[11:] == [["E37B", "2B15"], ["2B1A", "2B20"], ["2B24"]] * 2
    assert "1601: NRC 13 to 5 DIDs in one request; 2 at most from now on" in p4.err
    notes = [ln for ln in log_lines(root, "h") if ln.startswith("multi: ")]  # in the log too, where an unattended run keeps it
    assert notes == ["multi: 1601: a request for 5 DIDs (E37B,2B15,2B1A,2B20,2B24) failed (NRC 13); each DID is read alone",
                     "multi: 1601: NRC 13 to 5 DIDs in one request; 2 at most from now on"]
    stats: dict = {}
    analysis.readings(next(root.glob("runs/*/watch-h.log")).open(), datetime.date.today(), stats)
    assert stats["unparsed"] == 0 and len(stats["breaks"]) == 1 and len(stats["passes"]) == 4
    assert pass_lines(root, "h")[1:] == ["5 answered, 0 failed, 6 requests", "5 answered, 0 failed, 3 requests", "5 answered, 0 failed, 3 requests"]


def test_watch_multi_gives_up_on_a_module_that_does_not_answer_such_requests(p4, sim, root):
    sim.multi_silent.add(0x1601)
    p4("watch", "1601:E37B,2B15", "1635:4801,49EF", "--passes", "4", "--multi", "8", "--name", "g", "--baseline", "0")
    sent = reads_sent(sim)
    assert sent.count(("1601", ["E37B", "2B15"])) == 1 and sent.count(("1635", ["4801", "49EF"])) == 3
    assert "1601: no answer to 2 DIDs in one request (E37B,2B15); one at a time from now on" in p4.err
    assert "1601: 2 of the 2 single reads after it answered" in p4.err
    assert "multi: 1601: no answer to 2 DIDs in one request (E37B,2B15); one at a time from now on" in log_lines(root, "g")


def test_watch_multi_gives_up_on_a_module_that_keeps_refusing(p4, sim, root):
    sim.multi_nrc[(0x1601, 0x2B15)] = 0x31  # refused in a request with others, answered alone; the module fails the whole request
    p4("watch", "1601:E37B,2B15", "--passes", "5", "--multi", "8", "--name", "r", "--baseline", "0")
    assert reads_sent(sim).count(("1601", ["E37B", "2B15"])) == 2
    assert "1601: a request for 2 DIDs (E37B,2B15) failed (NRC 31); each DID is read alone" in p4.err
    assert "1601: 2 requests for these DIDs failed in a row, though single reads answer; one at a time from now on" in p4.err
    assert pass_lines(root, "r")[-1] == "2 answered, 0 failed, 2 requests"


def test_watch_multi_reads_a_did_alone_once_replies_have_left_it_out_twice(p4, sim, root):
    sim.multi_omit.add(0x1601)
    sim.multi_nrc[(0x1601, 0x2B15)] = 0x31
    p4("watch", "1601:E37B,2B15,2B1A", "--passes", "5", "--multi", "8", "--name", "o", "--baseline", "0")
    whole = [("1601", ["E37B", "2B15", "2B1A"]), ("1601", ["E37B"]), ("1601", ["2B15"]), ("1601", ["2B1A"])]  # a reply that leaves one out is not used
    assert reads_sent(sim)[3:] == whole * 2 + [("1601", ["E37B", "2B1A"]), ("1601", ["2B15"])] * 2
    assert "1601: the reply to 3 DIDs (E37B,2B15,2B1A) left out 2B15; it is not used, each DID is read alone" in p4.err
    assert "1601:2B15 is left out of replies to several DIDs, though it answers alone" in p4.err
    assert bare(value_lines(root, "o")) == ["1601:E37B 03", "1601:2B15 00", "1601:2B1A 00000100"]


def test_watch_multi_never_repeats_a_request_that_cost_the_connection(p4, sim, root):
    sim.multi_drop.add(0x1601)  # without the rule this watch never ends: connect, request, drop
    sim.script[(0x1601, 0xE37B)] = ["03", "03", "09"]
    out = p4("watch", "1601:E37B,2B15", "1635:4801,49EF", "--passes", "4", "--multi", "8", "--name", "d", "--baseline", "0")
    sent = reads_sent(sim)
    assert sent.count(("1601", ["E37B", "2B15"])) == 1 and sent.count(("1635", ["4801", "49EF"])) == 3
    assert "ERROR connection lost" in out and "1601:E37B CHANGE 03 -> 09" in out
    assert "1601: the link was lost at a request for 2 DIDs (E37B,2B15); one at a time from now on (" in p4.err
    assert [ln for ln in log_lines(root, "d") if ln.startswith("multi: 1601: the link was lost at a request for 2 DIDs (E37B,2B15); one at a time from now on (")]


def test_watch_multi_never_repeats_a_request_after_which_the_module_was_silent(p4, sim, root):
    sim.multi_mute[0x1601] = 2  # no answer to the request for both nor to the two single reads after it; then it answers again
    p4("watch", "1601:E37B,2B15", "--passes", "5", "--multi", "8", "--name", "q", "--baseline", "0")
    assert reads_sent(sim).count(("1601", ["E37B", "2B15"])) == 1
    notes = [ln for ln in log_lines(root, "q") if ln.startswith("multi: ")]
    assert notes == ["multi: 1601: no answer to 2 DIDs in one request (E37B,2B15); one at a time from now on",
                     "multi: 1601: no single read answered after it either"]
    assert log_lines(root, "q").index(notes[0]) < log_lines(root, "q").index("1601:E37B CHANGE 03 -> no response")
    assert bare(value_lines(root, "q")) == ["1601:E37B 03", "1601:2B15 00", "1601:E37B CHANGE 03 -> no response", "1601:2B15 CHANGE 00 -> no response",
                                            "1601:E37B CHANGE no response -> 03", "1601:2B15 CHANGE no response -> 00"]


def test_watch_multi_survives_a_did_listed_twice_whose_request_fails(p4, sim, root):
    real, asked = sim._did, []

    def did(addr, d, peek=False):  # E37B answers in the first pass (twice: it is listed twice) and is refused from then on
        if d == 0xE37B:
            if len(asked) >= 2:
                return 0x22
            if not peek:
                asked.append(d)
        return real(addr, d, peek)
    sim._did = did
    p4("watch", "1601:E37B,2B15,E37B,2B1A", "--passes", "3", "--multi", "8", "--name", "k", "--baseline", "0")
    assert "1601:E37B CHANGE 03 -> NRC 22" in bare(value_lines(root, "k"))
    assert pass_lines(root, "k")[-1].startswith("2 answered, 2 failed")


def test_watch_multi_never_guesses_when_a_value_changes_length(p4, sim, root):
    sim.script[(0x1601, 0x2B15)] = ["00", "00", "00ab", "00ab", "00ab"]
    sim.script[(0x1601, 0xE37B)] = ["03", "03", "03", "05", "09"]
    p4("watch", "1601:2B15,E37B,2B1A", "--passes", "5", "--multi", "8", "--name", "v", "--baseline", "0")
    assert bare(value_lines(root, "v")) == ["1601:2B15 00", "1601:E37B 03", "1601:2B1A 00000100", "1601:2B15 CHANGE 00 -> 00ab",
                                            "1601:E37B CHANGE 03 -> 05", "1601:E37B CHANGE 05 -> 09"]
    assert "1601:2B15 changed length (1 to 2 bytes)" in p4.err
    assert reads_sent(sim)[-2:] == [("1601", ["2B15"]), ("1601", ["E37B", "2B1A"])]


def test_watch_multi_reads_identifier_and_caution_dids_alone(p4, sim, root):
    sim.set(0x1601, 0xF18C, "0a0b0c0d")
    sim.set(0x1601, 0xED20, "f18c0a0b0c0d")
    sim.set(0x1601, 0xF802, "41424344")  # private on 1601
    sim.set(0x1251, 0xD110, "01")        # caution
    sim.set(0x1251, 0x2B15, "00")
    sim.set(0x1251, 0x2B16, "00")
    p4("--allow-caution", "watch", "1601:F18C,E37B,ED20,2B15,F802", "1251:D110,2B15,2B16", "--passes", "3", "--multi", "8", "--name", "i", "--baseline", "0")
    several = [x for x in reads_sent(sim) if len(x[1]) > 1]
    assert several == [("1601", ["E37B", "2B15"]), ("1251", ["2B15", "2B16"])] * 2
    assert "0a0b0c0d" not in next(root.glob("runs/*/watch-i.log")).read_text()


def test_watch_multi_never_sends_a_blocked_did(p4, sim):
    sim.modules[0x1301] = {0xEE12: b"\x01", 0xEE13: b"\x02", 0xEE15: b"\x03"}
    p4("watch", "1301:EE12,EE13,EE15", "--passes", "3", "--multi", "8", "--baseline", "0")
    assert reads_sent(sim)[2:] == [("1301", ["EE12", "EE15"])] * 2  # the sim fixture checks that no blocked DID was sent


def test_watch_multi_keeps_going_when_the_gateway_drops_it(p4, sim):
    sim.script[(0x1601, 0xE37B)] = ["03", "03", "09"]
    sim.drop_after = 2  # in the second pass, at the request for both
    out = p4("watch", "1601:E37B,2B15", "--passes", "3", "--multi", "8", "--baseline", "0")
    assert "ERROR connection lost" in out and "1601:E37B CHANGE 03 -> 09" in out


def test_watch_multi_puts_a_did_listed_twice_in_two_requests(p4, sim):
    p4("watch", "1601:E37B,2B15,E37B", "--passes", "2", "--multi", "8", "--baseline", "0")
    assert reads_sent(sim)[3:] == [("1601", ["E37B", "2B15"]), ("1601", ["E37B"])]


class FakeCar:
    """A client for MultiReads that answers from lists: `alone` for single reads, `several` for requests of more."""

    def __init__(self, alone, several):
        self.asked: list[list[str]] = []
        self.alone, self.several = [self.result(x) for x in alone], [self.result(x) for x in several]

    @staticmethod
    def result(x):
        from p4doip.client import Result
        if x in ("timeout", "nack"):
            return Result(x, code=6 if x == "nack" else None)
        return Result("nrc", code=int(x[4:], 16)) if x.startswith("7f22") else Result("ok", data=bytes.fromhex(x))

    def read_did(self, tgt, did):
        self.asked.append(["%04X" % did])
        return self.alone.pop(0)

    def read_dids(self, tgt, dids):
        self.asked.append(["%04X" % d for d in dids])
        return self.several.pop(0)


def multi_passes(car, n, pairs=((0x1601, 0xE37B), (0x1601, 0x2B15))):
    """n passes of a MultiReads over the fake car: per pass, what each DID read as. Its notes go to car.notes."""
    from p4doip.cli import MultiReads
    car.notes = []
    multi = MultiReads(list(pairs), 8, car.notes.append)
    return [{"%04X" % key[1]: r.payload.hex() if r.status == "ok" else r.text() for key, r in multi.read(car)} for _ in range(n)]


def test_watch_multi_asks_again_when_a_late_reply_for_several_answers_a_single_read():
    # The request for both gets no answer in time; its reply then arrives as if it answered the single read of E37B.
    car = FakeCar(["62e37b03", "622b1500", "62e37b032b1500", "62e37b05", "622b1500"], ["timeout"])
    assert multi_passes(car, 2) == [{"E37B": "03", "2B15": "00"}, {"E37B": "05", "2B15": "00"}]
    assert car.asked[2:] == [["E37B", "2B15"], ["E37B"], ["E37B"], ["2B15"]]
    assert car.notes == ["1601: no answer to 2 DIDs in one request (E37B,2B15); one at a time from now on",
                         "1601:E37B: an answer of 4 bytes where 1 was expected was not used; asked again", "1601: 2 of the 2 single reads after it answered"]


def test_watch_multi_asks_again_when_the_late_reply_comes_a_pass_later():
    # Nothing answers in the second pass, so E37B has no current length when the late reply arrives in the third.
    car = FakeCar(["62e37b03", "622b1500", "timeout", "timeout", "62e37b032b1500", "62e37b05", "622b1500"], ["timeout"])
    assert multi_passes(car, 3)[2] == {"E37B": "05", "2B15": "00"}
    assert car.asked[-3:] == [["E37B"], ["E37B"], ["2B15"]]


def test_watch_multi_is_not_fooled_by_an_old_single_reply_arriving_at_a_request_for_several():
    # An old answer to a single read of 2B15 is taken as the reply to the request for both; the real reply then
    # arrives at the single read of E37B. Both are read alone, E37B twice, and it stays in the request: one reply
    # without it proves nothing.
    car = FakeCar(["62e37b03", "622b1500", "62e37b052b1500", "62e37b05", "622b1500"], ["622b1500", "62e37b092b1500"])
    assert multi_passes(car, 3) == [{"E37B": "03", "2B15": "00"}, {"E37B": "05", "2B15": "00"}, {"E37B": "09", "2B15": "00"}]
    assert car.asked[2:] == [["E37B", "2B15"], ["E37B"], ["E37B"], ["2B15"], ["E37B", "2B15"]]


def test_watch_multi_takes_a_new_length_only_when_two_reads_in_a_row_have_it():
    car = FakeCar(["62e37b03", "622b1500", "62e37b0305", "62e37b0306", "622b1500"], ["timeout"])
    assert multi_passes(car, 2)[1] == {"E37B": "0306", "2B15": "00"}
    car = FakeCar(["62e37b03", "622b1500", "62e37b0305", "62e37b030607", "62e37b03060708", "622b1500"], ["timeout"])
    assert multi_passes(car, 2)[1] == {"E37B": "03060708", "2B15": "00"}  # at most one of three is a late answer, and not the last
    assert "1601:E37B: three reads gave 2, 3 and 4 bytes (1 before); the last is logged" in car.notes


def test_watch_multi_asks_again_when_a_refusal_follows_an_unanswered_request_for_several():
    # 7F 22 xx names no DID: the late refusal of the request for both would be logged as E37B's.
    car = FakeCar(["62e37b03", "622b1500", "7f2213", "62e37b03", "622b1500"], ["timeout"])
    assert multi_passes(car, 2)[1] == {"E37B": "03", "2B15": "00"}
    car = FakeCar(["62e37b03", "622b1500", "7f2222", "7f2222", "622b1500"], ["timeout"])
    assert multi_passes(car, 2)[1] == {"E37B": "NRC 22", "2B15": "00"}  # refused twice: that is the DID's own answer


def test_watch_multi_r3_a_reread_that_fails_is_what_gets_logged():
    # The late reply is never taken: if asking again gets no answer, or a refusal, that is the DID's reading.
    car = FakeCar(["62e37b03", "622b1500", "62e37b032b1500", "timeout", "622b1500"], ["timeout"])
    assert multi_passes(car, 2)[1] == {"E37B": "no response", "2B15": "00"}
    car = FakeCar(["62e37b03", "622b1500", "62e37b032b1500", "7f2231", "7f2231", "622b1500"], ["timeout"])
    assert multi_passes(car, 2)[1] == {"E37B": "NRC 31", "2B15": "00"}
    assert "1601:E37B: an answer of 4 bytes where 1 was expected was not used; asked again" in car.notes


def test_watch_multi_r3_stops_asking_a_module_whose_refusal_was_followed_by_silence():
    for refusal in ("7f2231", "62e37b03ff"):  # refused, or a reply that does not fit; then no single read is answered
        car = FakeCar(["62e37b03", "622b1500", "timeout", "timeout", "62e37b03", "622b1500", "62e37b03", "622b1500"], [refusal])
        assert multi_passes(car, 4)[3] == {"E37B": "03", "2B15": "00"}
        assert [a for a in car.asked if len(a) > 1] == [["E37B", "2B15"]]
        assert car.notes[-1] == "1601: 2 of the 2 single reads after it got no answer; one at a time from now on"


def test_watch_multi_r3_stops_asking_a_module_when_the_link_goes_after_a_failed_request():
    from p4doip.cli import MultiReads
    from p4doip.client import ConnectionLost

    class Dropping(FakeCar):
        def read_did(self, tgt, did):
            if len(self.asked) == 3:  # the first single read after the refused request
                self.asked.append(["lost"])
                raise ConnectionLost("gone")
            return super().read_did(tgt, did)
    car, notes = Dropping(["62e37b03", "622b1500", "62e37b03", "622b1500"], ["7f2231"]), []
    multi = MultiReads([(0x1601, 0xE37B), (0x1601, 0x2B15)], 8, notes.append)
    list(multi.read(car))
    with pytest.raises(ConnectionLost):
        list(multi.read(car))
    assert [key for key, _ in multi.read(car)] == [(0x1601, 0xE37B), (0x1601, 0x2B15)] and car.asked[-2:] == [["E37B"], ["2B15"]]
    assert notes == ["1601: a request for 2 DIDs (E37B,2B15) failed (NRC 31); each DID is read alone",
                     "1601: the link was lost at the single reads after it (gone); one at a time from now on"]


def test_watch_multi_r3_counts_a_busy_refusal_as_a_failure_like_any_other():
    car = FakeCar(["62e37b03", "622b1500"] * 4, ["7f2221", "7f2221"])
    multi_passes(car, 4)
    assert [a for a in car.asked if len(a) > 1] == [["E37B", "2B15"]] * 2
    assert car.notes[-1] == "1601: 2 requests for these DIDs failed in a row, though single reads answer; one at a time from now on"


def test_watch_multi_r3_says_how_many_single_reads_answered_after_an_unanswered_request():
    car = FakeCar(["62e37b03", "622b1500", "62e37b03", "timeout"], ["timeout"])
    multi_passes(car, 2)
    assert car.notes[-1] == "1601: 1 of the 2 single reads after it answered"


def test_watch_multi_r3_a_request_that_times_out_keeps_the_modules_later_requests_back(p4, sim, root):
    sim.multi_silent.add(0x1601)
    out = p4("watch", "1601:E37B,2B15,2B1A,2B20", "--passes", "3", "--multi", "2", "--name", "t", "--baseline", "0")
    assert [dids for _, dids in reads_sent(sim) if len(dids) > 1] == [["E37B", "2B15"]]  # not the second request of that pass either
    assert "multi:" not in out  # notes are in the log and on stderr, never on the screen that scripts read


def test_watch_multi_r3_gives_up_on_replies_that_do_not_fit(p4, sim, root):
    sim.multi_value[(0x1601, 0x2B15)] = "7f7f"  # two bytes next to others, one alone: no reply can be cut
    p4("watch", "1601:E37B,2B15", "--passes", "5", "--multi", "8", "--name", "f", "--baseline", "0")
    assert reads_sent(sim).count(("1601", ["E37B", "2B15"])) == 2
    assert "multi: 1601: a request for 2 DIDs (E37B,2B15) failed (a reply that does not fit the known lengths); each DID is read alone" in log_lines(root, "f")
    assert bare(value_lines(root, "f")) == ["1601:E37B 03", "1601:2B15 00"]


def test_watch_multi_r3_keeps_a_did_that_starts_refusing_out_of_later_requests(p4, sim, root):
    real, asked = sim._did, []

    def did(addr, d, peek=False):  # 2B15 answers in the first pass and is refused from then on
        if d == 0x2B15:
            if asked:
                return 0x31
            if not peek:
                asked.append(d)
        return real(addr, d, peek)
    sim._did = did
    p4("watch", "1601:E37B,2B15,2B1A", "--passes", "4", "--multi", "8", "--name", "x", "--baseline", "0")
    assert reads_sent(sim)[3:] == [("1601", ["E37B", "2B15", "2B1A"]), ("1601", ["E37B"]), ("1601", ["2B15"]), ("1601", ["2B1A"])] + [
        ("1601", ["E37B", "2B1A"]), ("1601", ["2B15"])] * 2
    assert "1601:2B15 CHANGE 00 -> NRC 31" in bare(value_lines(root, "x"))


def test_watch_multi_r3_halves_the_request_when_the_reply_would_be_too_long(p4, sim, root):
    sim.multi_reply_limit[0x1601] = 13
    p4("watch", "1601:E37B,2B15,2B1A,2B20", "--passes", "3", "--multi", "4", "--name", "y", "--baseline", "0")
    assert "1601: NRC 14 to 4 DIDs in one request; 2 at most from now on" in p4.err
    assert reads_sent(sim)[-2:] == [("1601", ["E37B", "2B15"]), ("1601", ["2B1A", "2B20"])]


def test_watch_multi_r3_changes_and_events_leave_the_notes_out(p4, sim, root, capsys):
    day = root / "runs" / "2026-12-28"
    day.mkdir(parents=True)
    body = ["2026-12-28T10:00:01.000+00:00 connected: 2 reads per pass -> x", "2026-12-28T10:00:02.000+00:00 1601:2B15 00",
            "2026-12-28T10:00:03.000+00:00 1601:2B15 CHANGE 00 -> 01", "2026-12-28T10:00:04.000+00:00 pass 1: 1.000s, 2 answered, 0 failed, 2 requests"]
    notes = ["2026-12-28T09:59:00.000+00:00 multi: 1601:2B15 changed length (1 to 2 bytes); reading it alone from now on",
             "2026-12-28T10:30:00.000+00:00 multi: 1601:2B15 is left out of replies to several DIDs, though it answers alone; reading it alone from now on"]
    (day / "watch-n.log").write_text("\n".join(body) + "\n")
    from p4doip.cli import watch_changes
    plain = (watch_changes(str(day / "watch-n.log"), datetime.date(2026, 12, 28)), p4("events", "2B15", "--date", "2026-12-28", "--json"))
    (day / "watch-n.log").write_text("\n".join(notes[:1] + body + notes[1:]) + "\n")
    assert (watch_changes(str(day / "watch-n.log"), datetime.date(2026, 12, 28)), p4("events", "2B15", "--date", "2026-12-28", "--json")) == plain
    assert json.loads(plain[1])["unparsed"] == 0


LONG = ((0x1601, 0x2B1A), (0x1601, 0x2B15))  # four bytes, then one


def test_watch_multi_r4_a_value_that_got_shorter_does_not_swallow_its_neighbour():
    # 2B1A goes from four bytes to one: 62 2B1A 11 2B15 55 fits the old lengths as 2B1A = 11 2B 15 55 with 2B15 left out.
    car = FakeCar(["622b1a00000100", "622b1500", "622b1a11", "622b1a11", "622b1555"], ["622b1a000001002b1500", "622b1a112b1555"])
    assert multi_passes(car, 3, LONG)[2] == {"2B1A": "11", "2B15": "55"}
    assert car.notes[-1] == "1601:2B1A changed length (4 to 1 bytes); reading it alone from now on"
    assert not [n for n in car.notes if "is left out of replies" in n]


@pytest.mark.parametrize("after", [["62e37b03", "timeout"], ["nack", "nack"], ["7f2231", "timeout"]])
@pytest.mark.parametrize("reply", ["7f2222", "62e37b03ff", "62e37b03"])  # refused, a misfit, a reply that leaves one out
def test_watch_multi_r4_any_silence_after_a_request_that_was_not_used_ends_such_requests(after, reply):
    car = FakeCar(["62e37b03", "622b1500"] + after + ["62e37b03", "622b1500"] * 2, [reply])
    assert multi_passes(car, 4)[3] == {"E37B": "03", "2B15": "00"}
    assert [a for a in car.asked if len(a) > 1] == [["E37B", "2B15"]]
    assert car.notes[-1] == "1601: %d of the 2 single reads after it got no answer; one at a time from now on" % (2 if after[0] == "nack" else 1)


def test_watch_multi_r4_stops_asking_when_the_link_goes_after_a_reply_that_left_dids_out():
    from p4doip.cli import MultiReads
    from p4doip.client import ConnectionLost

    class Dropping(FakeCar):
        def read_did(self, tgt, did):
            if len(self.asked) == 3:
                self.asked.append(["lost"])
                raise ConnectionLost("gone")
            return super().read_did(tgt, did)
    car, notes = Dropping(["62e37b03", "622b1500", "62e37b03", "622b1500"], ["62e37b03"]), []
    multi = MultiReads([(0x1601, 0xE37B), (0x1601, 0x2B15)], 8, notes.append)
    list(multi.read(car))
    with pytest.raises(ConnectionLost):
        list(multi.read(car))
    list(multi.read(car))
    assert car.asked[-2:] == [["E37B"], ["2B15"]] and notes[-1] == "1601: the link was lost at the single reads after it (gone); one at a time from now on"


def test_watch_multi_r4_reads_a_caution_did_once_a_pass_whatever_it_answers(root):
    # On a module that has had a shared request, a single read of a new length is asked again: never a caution DID.
    pairs = ((0x1251, 0xD110), (0x1251, 0xD001), (0x1251, 0xD002))
    car = FakeCar(["62d11001", "62d00101", "62d00201", "62d11001", "62d1100102", "7f2231"], ["62d00101d00201"] * 3)
    got = multi_passes(car, 4, pairs)
    assert [p["D110"] for p in got] == ["01", "01", "0102", "NRC 31"] and car.asked.count(["D110"]) == 4 and not car.notes


def test_watch_multi_r4_counts_failures_in_a_row_per_request(p4, sim, root):
    sim.multi_nrc[(0x1601, 0x2B15)] = 0x31  # the module's other request is answered in between: still two in a row for this one
    p4("watch", "1601:E37B,2B15,2B1A,2B20", "--passes", "5", "--multi", "2", "--name", "s", "--baseline", "0")
    assert reads_sent(sim).count(("1601", ["E37B", "2B15"])) == 2 and reads_sent(sim).count(("1601", ["2B1A", "2B20"])) == 1


def test_watch_multi_r4_a_request_that_is_used_in_between_sets_the_count_back():
    car = FakeCar(["62e37b03", "622b1500"] * 3, ["7f2231", "62e37b032b1500", "7f2231", "62e37b032b1500"])
    multi_passes(car, 5)
    assert len([a for a in car.asked if len(a) > 1]) == 4


@pytest.mark.parametrize("n", ["1", "0", "-3"])
def test_watch_multi_needs_two_or_more(p4, n):
    with pytest.raises(SystemExit, match="--multi needs 2 or more"):
        p4("watch", "1601:E37B,2B15", "--passes", "1", "--multi", n)


# -- multitest: what a module does with several DIDs in one request, each value beside single reads --------------
FIVE = "1601:E37B,2B15,2B1A,2B20,2B24"


def multitest_record(root):
    return [json.loads(ln) for ln in next(root.glob("runs/*/multitest-1601.jsonl")).read_text().splitlines()][-1]


def test_multitest_times_each_request_size_with_single_reads_beside_it(p4, sim, root):
    out = p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "2")
    sent = [dids for _, dids in reads_sent(sim)]
    several = [i for i, dids in enumerate(sent) if len(dids) > 1]
    assert [sent[i] for i in several] == [["E37B", "2B15"], ["2B1A", "2B20"]] * 2 + [["E37B", "2B15", "2B1A", "2B20"]] * 2
    for i in several:  # every DID of the request read alone straight before it and straight after it
        n = len(sent[i])
        assert sent[i - n:i] == [[d] for d in sent[i]] == sent[i + 1:i + 1 + n]
    assert "1601: 5 DIDs answer alone" in out and "single reads: " in out
    rows = [ln.split() for ln in out.splitlines() if re.match(r" +\d+ ", ln)]
    assert [(r[0], r[1], r[2]) for r in rows] == [("2", "4", "4"), ("4", "2", "2")]
    assert "largest request that passed: 4 DIDs" in out
    rec = multitest_record(root)
    assert rec["module"] == "1601" and rec["dids"] == ["E37B", "2B15", "2B1A", "2B20", "2B24"] and rec["best"] == 4
    assert [(z["size"], z["requests"], z["ok"], z["same"], z["moved"], z["differs"], z["left_out"], z["stopped"]) for z in rec["sizes"]] == [
        (2, 4, 4, 8, 0, 0, 0, None), (4, 2, 2, 8, 0, 0, 0, None)]
    assert rec["single"]["reads"] > 0 and rec["single"]["per_s"] > 0 and all(z["dids_per_s"] > 0 for z in rec["sizes"])


def test_multitest_stops_at_the_first_size_the_module_refuses(p4, sim, root):
    sim.multi_limit[0x1601] = 2
    out = p4("multitest", FIVE, "--sizes", "2,4,5", "--rounds", "3")
    lens = [len(dids) for _, dids in reads_sent(sim)]
    assert lens.count(4) == 1 and 5 not in lens  # one refusal ends the test: no second try, no larger size
    assert "stopped at 4 DIDs per request: NRC 13 (incorrectMessageLengthOrInvalidFormat)" in out
    assert "largest request that passed: 2 DIDs" in out
    rec = multitest_record(root)
    assert rec["best"] == 2 and rec["sizes"][-1]["stopped"].startswith("NRC 13")


def test_multitest_stops_at_a_value_that_differs_from_both_single_reads(p4, sim, root):
    sim.multi_value[(0x1601, 0x2B15)] = "7f"  # the module gives another value in a request with others
    out = p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "3")
    assert "stopped at 2 DIDs per request: 1601:2B15 read 7f with others, 00 alone before and after" in out
    assert "no request size passed" in out
    rec = multitest_record(root)
    assert rec["best"] is None and rec["sizes"][0]["differs"] == 1 and len(rec["sizes"]) == 1


def test_multitest_counts_a_value_that_was_changing_as_moved_not_as_wrong(p4, sim, root):
    sim.script[(0x1601, 0x2B20)] = ["%08x" % n for n in range(200)]  # another value at every read
    p4("multitest", FIVE, "--sizes", "2", "--rounds", "2")
    rec = multitest_record(root)
    z = rec["sizes"][0]
    assert (z["same"], z["moved"], z["differs"], z["stopped"]) == (6, 2, 0, None)
    assert rec["best"] == 2 and rec["never_same"] == ["2B20"]
    assert "never equal to a single read beside it (changing at every read, so not checked): 2B20" in p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")


def test_multitest_does_not_pass_a_size_at_which_no_value_could_be_checked(p4, sim, root):
    sim.script[(0x1601, 0x2B20)] = ["%08x" % n for n in range(200)]
    sim.script[(0x1601, 0x2B1A)] = ["%08x" % n for n in range(200)]
    out = p4("multitest", "1601:2B20,2B1A", "--sizes", "2", "--rounds", "2")
    assert "stopped at 2 DIDs per request: no value could be checked: every one was changing between its two single reads" in out
    assert "no request size passed" in out and multitest_record(root)["best"] is None


def silent_after(monkeypatch, sim, n):
    """The module stops answering once its nth request for several DIDs has been answered."""
    real, count = DoIP.read_dids, [0]

    def read_dids(self, tgt, dids, timeout=1.0):
        r = real(self, tgt, dids, timeout)
        count[0] += 1
        if count[0] == n:
            sim.silent.add(tgt)
        return r
    monkeypatch.setattr(DoIP, "read_dids", read_dids)


def test_multitest_ends_when_the_single_reads_after_a_request_are_not_answered(p4, sim, root, monkeypatch):
    silent_after(monkeypatch, sim, 1)
    with pytest.raises(SystemExit, match="1601 stopped answering after a request for 2 DIDs"):
        p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "2")
    sent = [dids for _, dids in reads_sent(sim)]
    assert [len(d) for d in sent].count(2) == 1 and sent[-1] == ["E37B"]  # one single read not answered is enough
    rec = multitest_record(root)
    assert rec["best"] is None and rec["sizes"][0]["ok"] == 0 and rec["sizes"][0]["same"] == 0
    assert rec["sizes"][0]["stopped"] == "1601:E37B alone after the request: no response; no answer to TesterPresent either"
    assert rec["fatal"].startswith("1601 stopped answering after a request for 2 DIDs")


def test_multitest_stops_when_a_single_read_beside_a_request_is_refused(p4, sim, root):
    real, asked = sim._did, []

    def did(addr, d, peek=False):  # 2B1A answers in the first pass and is refused alone after it: conditions changed under the test
        if d == 0x2B1A and not peek:
            asked.append(d)
            if len(asked) > 1:
                return 0x22
        return real(addr, d, peek)
    sim._did = did
    out = p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "2")
    assert "stopped at 2 DIDs per request: 1601:2B1A alone before the next request: NRC 22" in out
    rec = multitest_record(root)
    assert rec["best"] is None and rec["sizes"][0]["ok"] == 1
    assert [len(dids) for _, dids in reads_sent(sim) if len(dids) > 1] == [2]


def test_multitest_says_so_when_reads_stop_but_testerpresent_still_answers(p4, sim, root):
    sim.multi_silent.add(0x1601)
    real = sim._did
    sim._did = lambda addr, d, peek=False: real(addr, d, peek) if len(sim.seen) < 8 else 0x22  # after the request, reads are refused
    out = p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    assert "stopped at 2 DIDs per request: no response; then 1601:E37B alone: NRC 22" in out
    assert "single reads still answered" not in out


def test_multitest_ends_when_the_module_is_silent_after_a_refused_request(p4, sim, root, monkeypatch):
    sim.multi_limit[0x1601] = 1
    silent_after(monkeypatch, sim, 1)
    with pytest.raises(SystemExit, match="1601 stopped answering after a request for 2 DIDs"):
        p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    assert multitest_record(root)["sizes"][0]["stopped"] == "NRC 13 (incorrectMessageLengthOrInvalidFormat), and no single read answered after it"


def test_multitest_ends_when_the_module_is_silent_after_a_reply_that_does_not_fit(p4, sim, root, monkeypatch):
    sim.multi_value[(0x1601, 0x2B15)] = "7f7f"
    silent_after(monkeypatch, sim, 1)
    with pytest.raises(SystemExit, match="1601 stopped answering after a request for 2 DIDs"):
        p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")


def test_multitest_counts_only_requests_of_the_full_size(p4, sim, root):
    sim.set(0x1601, 0x2B25, "00")
    p4("multitest", FIVE + ",2B25", "--sizes", "4", "--rounds", "2")  # six DIDs: one request of four; the other two are not sent as "4"
    assert [dids for _, dids in reads_sent(sim) if len(dids) > 1] == [["E37B", "2B15", "2B1A", "2B20"]] * 2
    assert multitest_record(root)["sizes"][0]["requests"] == 2


def test_multitest_r3_ends_when_the_module_goes_silent_between_requests(p4, sim, root, monkeypatch):
    real, count = DoIP.read_did, [0]

    def read_did(self, tgt, did, timeout=1.0):  # 5 reads in the first pass, 2 before and 2 after the first request; then silence
        count[0] += 1
        if count[0] == 10:
            sim.silent.add(tgt)
        return real(self, tgt, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", read_did)
    with pytest.raises(SystemExit, match="1601 stopped answering single reads between requests"):
        p4("multitest", FIVE, "--sizes", "2", "--rounds", "2")
    rec = multitest_record(root)
    assert [len(d) for _, d in reads_sent(sim)].count(2) == 1 and rec["fatal"].startswith("1601 stopped answering single reads")
    assert rec["sizes"][0]["stopped"] == "1601:2B1A alone before the next request: no response; no answer to TesterPresent either"


def test_multitest_r3_does_not_call_a_did_that_differs_one_that_was_changing(p4, sim, root):
    sim.multi_value[(0x1601, 0x2B15)] = "7f"
    out = p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    assert "never equal" not in out and multitest_record(root)["never_same"] == [] and multitest_record(root)["fatal"] is None


def test_multitest_r3_waits_longer_than_a_single_read_for_the_answer_to_a_request(p4, sim, root):
    for key in ((0x1601, 0xE37B), (0x1601, 0x2B1A)):
        sim.multi_delay[key] = 1.3  # slower than the 1 s a single read gets: still an answer, and its time is recorded
    p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    z = multitest_record(root)["sizes"][0]
    assert (z["ok"], z["same"], z["stopped"]) == (2, 4, None) and z["ms_median"] > 1300
    assert z["dids_per_s"] == pytest.approx(2 / 1.3, rel=0.3)  # DIDs per second of request time, not per millisecond


def test_multitest_r3_says_when_the_module_kept_saying_pending(p4, sim, root):
    sim.pending.add((0x1601, 0xE37B))
    sim.pending_count[(0x1601, 0xE37B)] = 50
    real = sim._handle

    def handle(ptype, p):  # pending only for requests of several DIDs
        if ptype == 0x8001 and len(p) == 7:
            saved, sim.pending = sim.pending, set()
            try:
                return real(ptype, p)
            finally:
                sim.pending = saved
        return real(ptype, p)
    sim._handle = handle
    out = p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    assert "stopped at 2 DIDs per request: no response (8 response-pending replies (limit 8))" in out


def test_multitest_r4_writes_its_record_when_docker_stops_it(p4, sim, root, monkeypatch):
    import signal
    real, before = DoIP.read_dids, signal.getsignal(signal.SIGTERM)

    def read_dids(self, tgt, dids, timeout=1.0):
        r = real(self, tgt, dids, timeout)
        os.kill(os.getpid(), signal.SIGTERM)
        return r
    monkeypatch.setattr(DoIP, "read_dids", read_dids)
    with pytest.raises(KeyboardInterrupt):
        p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    z = multitest_record(root)["sizes"][0]
    assert (z["requests"], z["stopped"]) == (1, "interrupted") and signal.getsignal(signal.SIGTERM) is before


def test_multitest_r4_a_refused_tester_present_is_still_an_answer(p4, sim, root, monkeypatch):
    from p4doip.client import Result
    real, asked = sim._did, []

    def did(addr, d, peek=False):  # 2B1A answers in the first pass and is refused alone after it
        if d == 0x2B1A and not peek:
            asked.append(d)
            if len(asked) > 1:
                return 0x22
        return real(addr, d, peek)
    sim._did = did
    monkeypatch.setattr(DoIP, "tester_present", lambda self, tgt: Result("nrc", code=0x11))
    p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    assert multitest_record(root)["fatal"] is None


def test_multitest_r4_a_value_equal_to_only_one_of_the_reads_beside_it_is_the_same(p4, sim, root):
    sim.script[(0x1601, 0x2B15)] = ["00", "00", "01", "01"]  # first pass, before, in the request, after: equal to the one after
    sim.script[(0x1601, 0x2B20)] = ["05", "05", "05", "06"]  # ...and equal to the one before
    p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    z = multitest_record(root)["sizes"][0]
    assert (z["same"], z["moved"], z["differs"], z["stopped"]) == (4, 0, 0, None)


def test_multitest_r4_says_when_the_link_went_after_a_failed_request(p4, sim, root):
    sim.multi_value[(0x1601, 0x2B15)] = "7f7f"
    sim.drop_after = 5 + 2 + 1  # the first pass, two single reads, the request: then the single read that checks the module
    with pytest.raises(SystemExit, match="the gateway dropped the connection"):
        p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    stopped = multitest_record(root)["sizes"][0]["stopped"]
    assert stopped.startswith("a reply that does not fit") and stopped.endswith("; then the connection was lost")


def test_multitest_r4_max_dids_and_sizes_that_do_not_apply(p4, sim, root):
    out = p4("multitest", FIVE, "--max-dids", "2", "--sizes", "2,8", "--rounds", "1")  # a list is never cut short
    rec = multitest_record(root)
    assert len(rec["dids"]) == 5 and [z["size"] for z in rec["sizes"]] == [2]
    assert "not tried: 8 DIDs per request (only 5 DIDs in the test)" in out


def test_multitest_records_a_connection_lost_at_the_request_itself(p4, sim, root):
    sim.multi_drop.add(0x1601)
    with pytest.raises(SystemExit, match="the gateway dropped the connection"):
        p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "2")
    z = multitest_record(root)["sizes"][0]
    assert (z["requests"], z["ok"], z["stopped"]) == (1, 0, "connection lost at a request for 2 DIDs (E37B,2B15)")


def test_multitest_marks_a_run_that_was_interrupted(p4, sim, root, monkeypatch):
    def read_dids(self, tgt, dids, timeout=1.0):
        raise KeyboardInterrupt
    monkeypatch.setattr(DoIP, "read_dids", read_dids)
    with pytest.raises(KeyboardInterrupt):
        p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    rec = multitest_record(root)
    assert rec["sizes"][0]["stopped"] == "interrupted" and rec["best"] is None


def test_multitest_says_when_the_answer_came_late(p4, sim, root, monkeypatch):
    from p4doip.client import Result
    real, late = DoIP.read_did, []

    def read_dids(self, tgt, dids, timeout=1.0):  # no answer in time...
        late.append(Result("ok", data=bytes.fromhex("62e37b032b1500")))
        return Result("timeout")

    def read_did(self, tgt, did, timeout=1.0):    # ...it arrives at the single read that checks the module still answers
        return late.pop() if late else real(self, tgt, did, timeout)
    monkeypatch.setattr(DoIP, "read_dids", read_dids)
    monkeypatch.setattr(DoIP, "read_did", read_did)
    out = p4("multitest", FIVE, "--sizes", "2", "--rounds", "1")
    assert "stopped at 2 DIDs per request: no response; an answer of 4 bytes where 1 was expected came at the next single read (the request answered late?)" in out
    assert "single reads still answered" not in out


def test_multitest_records_the_dids_it_left_out_and_those_no_request_held(p4, sim, root):
    sim.set(0x1601, 0xF18C, "0a0b0c0d")
    out = p4("multitest", FIVE + ",F18C,9999", "--sizes", "2,4", "--rounds", "1")
    rec = multitest_record(root)
    assert rec["untested"] == ["2B24"] and rec["left_out"] == ["F18C (identifier or private)", "9999 (NRC 31)"]
    assert "in no request (the DIDs did not fill another one): 2B24" in out


def test_multitest_ends_when_the_gateway_drops_the_connection(p4, sim, root):
    sim.drop_after = 5 + 4  # the first pass, two single reads, the request, two single reads: then the next single read
    with pytest.raises(SystemExit, match="the gateway dropped the connection"):
        p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "2")
    rec = multitest_record(root)
    assert rec["best"] is None and rec["sizes"][-1]["stopped"] == "connection lost"


def test_multitest_reads_a_did_given_twice_once(p4, sim, root):
    p4("multitest", "1601:E37B,E37B,2B15", "--sizes", "2", "--rounds", "1")
    rec = multitest_record(root)
    assert rec["dids"] == ["E37B", "2B15"] and rec["sizes"][0]["stopped"] is None and rec["best"] == 2


def test_multitest_stops_when_a_reply_leaves_a_did_out(p4, sim, root):
    sim.multi_omit.add(0x1601)
    sim.multi_nrc[(0x1601, 0x2B1A)] = 0x31
    out = p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "2")
    assert "stopped at 2 DIDs per request: 1601:2B1A left out of the reply, though it answers alone" in out


def test_multitest_stops_at_a_reply_that_does_not_fit_the_lengths(p4, sim, root):
    sim.multi_value[(0x1601, 0x2B15)] = "7f7f"
    out = p4("multitest", FIVE, "--sizes", "2", "--rounds", "2")
    assert "stopped at 2 DIDs per request: a reply that does not fit the lengths of the single reads" in out


def test_multitest_ends_at_once_when_the_module_stops_answering(p4, sim, root):
    sim.multi_knockout.add(0x1601)  # silent from its first request for several DIDs on
    with pytest.raises(SystemExit, match="1601 stopped answering after a request for 2 DIDs"):
        p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "3")
    lens = [len(dids) for _, dids in reads_sent(sim)]
    assert lens.count(2) == 1 and 4 not in lens and len(lens) - lens.index(2) <= 4  # two single reads and one more to be sure
    assert multitest_record(root)["sizes"][0]["stopped"] == "no response, and no single read answered after it"


def test_multitest_a_request_that_is_not_answered_while_single_reads_are_stops_the_ladder_only(p4, sim, root):
    sim.multi_silent.add(0x1601)
    out = p4("multitest", FIVE, "--sizes", "2,4", "--rounds", "2")
    assert "stopped at 2 DIDs per request: no response (single reads still answered)" in out
    assert [len(dids) for _, dids in reads_sent(sim) if len(dids) > 1] == [2] and multitest_record(root)["best"] is None


def test_multitest_takes_one_module_and_leaves_out_identifier_caution_and_blocked_dids(p4, sim, root):
    sim.set(0x1601, 0xF18C, "0a0b0c0d")
    sim.set(0x1601, 0xF802, "41424344")
    sim.set(0x1601, 0xED20, "f18c0a0b0c0d")
    out = p4("multitest", "1601:F18C,E37B,F802,ED20,2B15,9999", "--sizes", "2", "--rounds", "1")
    assert "left out: F18C, F802 and ED20 (identifier or private), 9999 (NRC 31)" in out
    assert all(dids in (["E37B", "2B15"], ["E37B"], ["2B15"], ["9999"]) for _, dids in reads_sent(sim))
    sim.seen.clear()
    sim.set(0x1251, 0xD110, "01")
    sim.set(0x1251, 0x2B15, "00")
    sim.set(0x1251, 0x2B16, "00")
    p4("--allow-caution", "multitest", "1251:D110,F18C,2B15,2B16", "--sizes", "2")
    assert "D110" not in [d for _, dids in reads_sent(sim) for d in dids]
    assert "never part of a multitest" in p4.err and "--allow-caution" not in p4.err
    with pytest.raises(SystemExit, match="fewer than two DIDs"):
        p4("multitest", "1601:E37B,9999")
    with pytest.raises(SystemExit, match="one module"):
        p4("multitest", "1601:E37B,2B15,1635:4801")
    with pytest.raises(SystemExit):
        p4("multitest", "1FFF:E37B,2B15")
    sim.modules[0x1301] = {0xEE12: b"\x01", 0xEE13: b"\x02", 0xEE15: b"\x03"}
    p4("multitest", "1301:EE12,EE13,EE15", "--sizes", "2", "--rounds", "1")  # EE13 is blocked: the sim fixture checks none was sent
    assert ("1301", ["EE12", "EE15"]) in reads_sent(sim)


def test_multitest_takes_a_whole_module_from_its_scans_up_to_max_dids(p4, sim, root):
    p4("scan", "1601", "--ranges", "E37B,2B15,2B1A,2B20,2B24")
    sim.seen.clear()
    out = p4("multitest", "1601", "--sizes", "2", "--rounds", "1", "--max-dids", "3", "--json")
    doc = json.loads(out)
    assert doc["dids"] == ["2B15", "2B1A", "2B20"] and doc["sizes"][0]["requests"] == 1
    assert {d for _, dids in reads_sent(sim) for d in dids} == {"2B15", "2B1A", "2B20"}


@pytest.mark.parametrize("bad, why", [(["--sizes", "1,2"], "2 or more"), (["--sizes", "x"], "whole numbers"), (["--sizes", ""], "whole numbers"),
                                      (["--rounds", "0"], "--rounds must be"), (["--max-dids", "1"], "--max-dids must be")])
def test_multitest_refuses_settings_that_make_no_test(p4, sim, bad, why):
    with pytest.raises(SystemExit, match=why):
        p4("multitest", FIVE, *bad)
    assert sim.seen == []


# -- identify / dtc / mark -----------------------------------------------------
def test_dtc_lists_stored_codes_and_records_refusals(p4, root):
    out = p4("dtc", "1601")
    assert "1601 stored: 1 DTCs" in out and "D12345 status 08" in out
    assert "1601 supported: NRC 12" in out
    recs = store.read_jsonl(str(next(root.glob("runs/*/dtc-1601.jsonl"))))
    assert [(r["kind"], r["status"]) for r in recs] == [("stored", "ok"), ("supported", "nrc")]


def test_identify_prints_answers_and_does_not_overwrite_with_nothing(p4, root, sim):
    out = p4("identify", "1316")
    assert "1316 F18C 00000000" in out  # masked DID: recorded as zeros, text not printed
    path = next(root.glob("runs/*/identify-1316.json"))
    assert json.loads(path.read_text()) == {"DD0A": "0d", "F18C": "00000000"}
    sim.silent.add(0x1316)
    assert "nothing written" in p4("identify", "1316")
    assert json.loads(path.read_text()) == {"DD0A": "0d", "F18C": "00000000"}


def test_all_means_every_catalogue_module(p4, sim):
    p4("dtc", "all")
    asked = {t for t, uds in sim.seen if uds[0] == 0x19}
    assert {0x1601, 0x1316, 0x1A01, 0x1BB4} <= asked and len(asked) == 45


def test_mark_goes_to_session_log_and_run_dir(p4, root):
    p4("mark", "left", "front", "door")
    assert root.joinpath("local", "session-log.md").read_text().rstrip().endswith("left front door")
    rec = store.read_jsonl(str(next(root.glob("runs/*/marks.jsonl"))))[0]
    assert rec["mark"] == "left front door" and "T" in rec["t"]


# -- whois ---------------------------------------------------------------------
def test_whois_profiles_a_module_with_masking_and_similar(p4, root, sim):
    docs = root / "docs"
    docs.mkdir()
    (docs / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n"
                                      "1316,F18C,ok,4,\n1316,DD0A,ok,1,\n1317,F18C,ok,4,\n1317,DD0A,ok,1,\n")
    out = p4("whois", "1316")
    assert "1316: usage mode 0d" in out
    assert "00000000" in out and "02160038" not in out  # masked serial: zeros, raw value never printed
    assert "ECU serial number" in out                   # name from catalogue/dids.yaml
    assert "stored DTCs: 1" in out and "supported DTCs: NRC 12" in out
    assert "similar: 1317  1.00  2 shared, 0 only-here" in out


def test_whois_hints_when_the_module_is_not_in_did_map(p4, root, sim):
    docs = root / "docs"
    docs.mkdir()
    (docs / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1601,E37B,ok,1,\n")
    out = p4("whois", "1316")
    assert "not in did-map yet: run ./p4 scan 1316 to fingerprint it" in out
    assert "similar" not in out


def test_whois_on_a_missing_module_says_so(p4):
    with pytest.raises(SystemExit, match="does not exist"):
        p4("whois", "16A1")


def test_cannot_connect_is_a_clear_error(root, sim):
    sim.close()
    with pytest.raises(SystemExit, match="cannot connect"):
        main(["--host", "127.0.0.1", "--port", "1", "--retries", "1", "--retry-wait", "0", "identify", "1601"])


def test_refused_activation_is_a_clear_error(root, sim):
    sim.activation_code = 0x00
    with pytest.raises(SystemExit, match="cannot connect"):
        main(["--host", "127.0.0.1", "--port", str(sim.port), "--retries", "1", "--retry-wait", "0", "identify", "1601"])


def test_scan_skips_blocked_dids(p4, root, sim):
    sim.modules.setdefault(0x1301, {})
    sim.set(0x1301, 0xEE12, "01")
    sim.set(0x1301, 0xEE15, "02")
    p4("scan", "1301", "--ranges", "EE12-EE15")
    assert "22ee13" not in reads_seen(sim) and "22ee14" not in reads_seen(sim)  # both blocked (EE14 since 2026-11-14)
    assert {r["did"] for r in scan_records(root, "1301")} == {"EE12", "EE15"}


def test_scan_like_never_copies_a_blocked_did(p4, root, sim):
    sim.set(0x1635, 0xEE13, "00d46d97")
    sim.modules.setdefault(0x1301, {})
    sim.set(0x1301, 0xEE12, "01")
    p4("scan", "1635", "--ranges", "EE13")
    sim.seen.clear()
    p4("scan", "1301", "--like", "1635")
    assert "22ee13" not in reads_seen(sim)


def test_watch_refuses_a_blocked_did(p4, sim):
    sim.modules.setdefault(0x1301, {})
    sim.set(0x1301, 0xEE12, "01")
    with pytest.raises(SystemExit, match="nothing left to watch"):
        p4("watch", "1301:EE13", "--passes", "1", "--baseline", "0")
    assert "22ee13" not in reads_seen(sim)


def test_snapshot_skips_a_blocked_did_even_if_recorded_ok(p4, root, sim):
    sim.modules.setdefault(0x1301, {})
    sim.set(0x1301, 0xEE12, "01")
    for did in ("EE12", "EE13"):  # an old or hand-made record must not revive a blocked read
        store.append_jsonl(store.scan_path(0x1301), {"tgt": "1301", "did": did, "status": "ok", "data": "01"})
    p4("snapshot", "s", "1301")
    assert "22ee13" not in reads_seen(sim)
    assert "22ee12" in reads_seen(sim)


def test_snapshot_and_watch_never_store_the_vin(p4, root, sim):
    sim.set(0x1601, 0xF190, "59534d" + "3458585858585858585858585858")
    p4("scan", "1601", "--ranges", "F190")
    p4("snapshot", "v", "1601")
    p4("watch", "1601:F190", "--passes", "1", "--baseline", "0", "--name", "v", "--show-first")
    assert "59534d" not in next(root.glob("runs/*/snap-v.json")).read_text()
    assert "59534d" not in next(root.glob("runs/*/watch-v.log")).read_text()


# -- offline analysis ---------------------------------------------------------
def test_global_options_cannot_be_abbreviated(root):
    # The ./p4 wrapper finds the subcommand by skipping the full option names only.
    with pytest.raises(SystemExit):
        main(["--ho", "127.0.0.1", "signals"])


def test_strings_masks_identifiers(root, capsys):
    vin = "YSM" + "4ZPAA0XX000000"  # split: no whole VIN in this file
    iccid, imei = "8944" + "12345678" + "90123456", "1234567" + "89012345"  # split so prepublish-check passes
    rows = [("E001", ("SW " + vin).encode().hex()), ("E002", iccid.encode().hex()),
            ("E003", b"BOOT v1.2.3".hex()), ("E004", "0102030405"), ("E005", ("IMEI:" + imei).encode().hex()),
            ("E006", ("vin " + vin.lower()).encode().hex()), ("E007", ("tel +" + "44 7700 900123").encode().hex()),
            ("E008", ("id " + "35-209900-" + "176148-1").encode().hex()), ("E009", ("to a.b" + "@example.com").encode().hex()),
            ("F18C", b"SER 0216A0038".hex()), ("F190", ("ABC" + "4ZPAA0XX000000").encode().hex())]
    for did, data in rows:
        store.append_jsonl(store.scan_path(0x1316, "2026-11-11"), {"tgt": "1316", "did": did, "status": "ok", "data": data})
    main(["strings", "1316"])
    out = capsys.readouterr().out
    assert "1316:E001 SW [VIN hidden]" in out
    assert "1316:E002 [number hidden]" in out
    assert "1316:E003 BOOT v1.2.3" in out
    assert "E004" not in out
    assert "1316:E005 IMEI:[number hidden]" in out
    assert "1316:E006 vin [VIN hidden]" in out
    assert "1316:E007 tel [phone hidden]" in out
    assert "1316:E008 id [number hidden]" in out
    assert "1316:E009 to [email hidden]" in out
    assert "F18C" not in out and "F190" not in out  # identity DIDs (serials, VIN) are never printed
    assert "4ZPAA0" not in out.upper() and "8944123" not in out and "1234567890" not in out and "900123" not in out


def write_day(root, marks, log_lines, day="2026-11-11", log="watch-drive.log"):
    import datetime
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "marks.jsonl", "w") as f:
        for hms, text in marks:
            t = datetime.datetime.combine(datetime.date.fromisoformat(day), datetime.time(*hms)).astimezone()
            f.write(json.dumps({"t": t.isoformat(timespec="seconds"), "mark": text}) + "\n")
    if log_lines:
        (d / log).write_text("".join(l + "\n" for l in log_lines))


def test_correlate_lists_changes_near_each_mark(root, capsys):
    write_day(root, [((16, 0, 10), "chassis Firm"), ((16, 5, 0), "nothing happens")], [
        "16:00:00 connected: 2 reads per pass -> x",
        "16:00:01 1614:D90F 00",
        "16:00:07 1631:D003 CHANGE 0000 -> 0100",       # 3 s before: outside the default 2 s
        "16:00:09 1001:D111 baseline-noise 96 -> 97",
        "16:00:11 1001:D112 MUTED after 01 -> 02 (changing more than 5 times in 10s; still logged)",
        "16:00:12 1614:D90F CHANGE 00 -> 40",
        "16:00:26 1631:D003 CHANGE 0100 -> 0200",       # 16 s after: outside the default 15 s
    ])
    main(["correlate", "2026-11-11"])
    out = capsys.readouterr().out
    assert "== 16:00:10 chassis Firm (3 changes)" in out
    assert "  +2s 1614:D90F 00 -> 40  (watch-drive.log)" in out
    assert "  -1s 1001:D111 baseline-noise 96 -> 97" in out
    assert "  +1s 1001:D112 MUTED 01 -> 02" in out
    assert "D003" not in out
    assert "== 16:05:00 nothing happens (0 changes; no watch log covers this time)" in out
    main(["correlate", "2026-11-11", "--before", "5"])
    assert "  -3s 1631:D003 0000 -> 0100" in capsys.readouterr().out


def test_correlate_rolls_over_midnight(root, capsys):
    write_day(root, [((23, 59, 58), "late")], ["23:59:50 connected", "00:00:03 1614:D90F CHANGE 00 -> 40"])
    main(["correlate", "2026-11-11"])
    out = capsys.readouterr().out
    assert "== 23:59:58 late (1 changes)" in out
    assert "  +5s 1614:D90F 00 -> 40" in out


def test_correlate_reads_a_watch_started_the_day_before(root, capsys):
    write_day(root, [], ["23:59:50 connected", "00:00:03 1614:D90F CHANGE 00 -> 40", "00:01:00 1614:D90F CHANGE 40 -> 00"])
    write_day(root, [((0, 0, 1), "after midnight")], [], day="2026-11-12")
    main(["correlate", "2026-11-12"])
    out = capsys.readouterr().out
    assert "== 00:00:01 after midnight (1 changes)" in out
    assert "  +2s 1614:D90F 00 -> 40" in out


def test_correlate_refuses_paths_and_bad_dates(root):
    write_day(root, [((16, 0, 0), "m")], ["16:00:00 connected"])
    with pytest.raises(SystemExit, match="file names"):
        main(["correlate", "2026-11-11", "../x.log"])
    with pytest.raises(SystemExit, match="YYYY-MM-DD"):
        main(["correlate", "../2026"])


def test_correlate_without_marks_says_so(root):
    with pytest.raises(SystemExit, match="no marks"):
        main(["correlate", "2026-11-11"])


# -- similar / ranges (offline, from docs/did-map.csv) ------------------------------------------
def test_similar_ranks_1317_first_and_scores_symmetrically(monkeypatch, capsys):
    from conftest import REPO
    monkeypatch.setenv("P4_ROOT", REPO)
    main(["similar", "1316", "--top", "1"])
    assert re.match(r"1317  1\.00  \d+ shared, \d+ only-here$", capsys.readouterr().out.strip())
    main(["similar", "1317", "--top", "1"])
    assert capsys.readouterr().out.strip().startswith("1316  1.00")  # symmetric: each is the other's best

    def score_of(target, module):
        main(["similar", target, "--top", "64"])
        line = next(line for line in capsys.readouterr().out.splitlines() if line.startswith(module + "  "))
        return float(line.split()[1])
    assert score_of("1316", "1A30") == score_of("1A30", "1316")


def test_merge_did_ranges_gap_semantics():
    from p4doip.cli import merge_did_ranges, ranges_spec
    assert merge_did_ranges([0x103, 0x100, 0x101], 0) == [(0x100, 0x101), (0x103, 0x103)]
    assert merge_did_ranges([0x100, 0x103], 2) == [(0x100, 0x103)]
    assert ranges_spec([(0x100, 0x101), (0x103, 0x103)]) == "0100-0101,0103"


def test_ranges_specs_are_parseable_and_cover_every_answered_did(monkeypatch, capsys):
    from conftest import REPO
    monkeypatch.setenv("P4_ROOT", REPO)
    main(["ranges", "--module", "1601"])
    head, spec = capsys.readouterr().out.splitlines()[:2]
    m = re.match(r"1601: (\d+) ranges cover (\d+) of (\d+) answered; DEFAULT_RANGES cover (\d+) of them$", head)
    assert m and int(m.group(4)) <= int(m.group(3))  # the default sweep can only cover a subset
    assert m and int(m.group(1)) >= 1 and m.group(2) == m.group(3)  # every answered DID is covered
    parts = [tuple(int(x, 16) for x in p.split("-")) for p in spec.strip().split(",")]
    assert all(len(t) in (1, 2) for t in parts) and all(len(t) == 1 or t[0] <= t[1] for t in parts)
    for prev, nxt in zip(parts, parts[1:]):  # neighbours stay more than --gap apart or they would have merged
        assert nxt[0] - prev[-1] > 0x40 + 1
    main(["ranges", "--all"])
    head, spec = capsys.readouterr().out.splitlines()[:2]
    assert re.match(r"all: (\d+) ranges cover (\d+) of (\d+) answered \(DIDs on >= 3 modules\)$", head)
    assert all(t[0] <= 0xFFFF and (len(t) == 1 or t[0] <= t[1])
               for t in (tuple(int(x, 16) for x in p.split("-")) for p in spec.strip().split(",")))


# -- scandiff / dtcdiff (offline, from runs/) ---------------------------------------------------
def write_scan_day(root, day, tgt, rows):
    for did, status, extra in rows:
        store.append_jsonl(store.scan_path(int(tgt, 16), day), {"tgt": tgt, "did": did, "status": status, **extra})


def write_dtc_day(root, day, tgt, recs):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    for rec in recs:
        store.append_jsonl(str(d / ("dtc-%s.jsonl" % tgt)), rec)


def test_scandiff_groups_status_transitions(root, capsys):
    write_scan_day(root, "2026-11-10", "1601", [
        ("2B10", "ok", {"data": "01"}), ("2B11", "nrc", {"code": "31"}), ("2B13", "ok", {"data": "01"}),
        ("2B14", "ok", {"data": "01"}), ("2B15", "timeout", {}), ("2B16", "nrc", {"code": "12"}),
        ("2B17", "ok", {"data": "01"})])
    write_scan_day(root, "2026-11-11", "1601", [
        ("2B10", "ok", {"data": "02"}), ("2B11", "ok", {"data": "05"}), ("2B12", "ok", {"data": "01"}),
        ("2B13", "nrc", {"code": "22"}), ("2B14", "timeout", {}), ("2B15", "nrc", {"code": "33"}),
        ("2B16", "nrc", {"code": "12"})])
    main(["scandiff", "1601"])
    out = capsys.readouterr().out
    assert "newly answered OK:\n  2B12" in out
    assert "refused -> OK:\n  2B11" in out
    assert "was OK now refused:\n  2B13 NRC 22 (conditionsNotCorrect)" in out
    assert "was OK now silent:\n  2B14" in out
    assert "newly refused:\n  2B15 NRC 33 (securityAccessDenied)" in out
    assert ("2026-11-10 -> 2026-11-11: 5 changed (1 newly answered OK, 1 refused -> OK, "
            "1 was OK now refused, 1 was OK now silent, 1 newly refused)") in out
    assert "2B10" not in out and "2B16" not in out and "2B17" not in out  # unchanged, or not recorded on day B


def test_scandiff_needs_two_run_days(root):
    with pytest.raises(SystemExit, match="no runs"):
        main(["scandiff", "1601"])  # runs/ absent
    store.append_jsonl(store.scan_path(0x1601, "2026-11-10"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    with pytest.raises(SystemExit, match="only one run day"):
        main(["scandiff", "1601"])
    with pytest.raises(SystemExit, match="no runs/2099-01-01/scan-1601"):
        main(["scandiff", "1601", "--day-a", "2099-01-01"])


def test_dtcdiff_reports_new_and_cleared_codes(root, capsys):
    write_dtc_day(root, "2026-11-10", "1601", [{"kind": "supported", "status": "nrc", "code": "12"},
                                               {"kind": "stored", "status": "ok", "raw": "5902ffd1234508d1234609"}])
    write_dtc_day(root, "2026-11-11", "1601", [{"kind": "stored", "status": "ok", "raw": "5902ffd1234609d1234708"}])
    main(["dtcdiff", "1601"])
    out = capsys.readouterr().out
    assert "1601 2026-11-10 -> 2026-11-11: 1 new, 1 gone, 1 unchanged" in out
    assert "  new   DTC D12347 status 08" in out
    assert "  gone  DTC D12345 status 08" in out
    main(["dtcdiff"])  # no targets = every module with dtc files
    assert capsys.readouterr().out == out
    write_dtc_day(root, "2026-11-10", "1635", [{"kind": "stored", "status": "nrc", "code": "12"}])
    main(["dtcdiff", "1635"])
    ro = capsys.readouterr()
    assert "1635: no stored-DTC answer recorded on 2026-11-10; skipped" in ro.err and ro.out == ""


def test_dtcdiff_without_run_days_says_so(root):
    with pytest.raises(SystemExit, match="no runs"):
        main(["dtcdiff"])
    write_dtc_day(root, "2026-11-10", "1601", [{"kind": "stored", "status": "ok", "raw": "5902ffd1234508"}])
    with pytest.raises(SystemExit, match="only one run day"):
        main(["dtcdiff", "1601"])


def test_strings_reads_utf16_and_hexwrapped_and_identity_dids(root, capsys):
    vin = "YSM" + "4ZPAA0XX000000"  # split: no whole VIN in this file
    utf16 = ("SW " + vin).encode("utf-16-le").hex()
    wrapped = ("TEL +" + "44 7700 900123").encode().hex().encode().hex()  # text wrapped in ASCII hex
    rows = [("F181", b"P3145678".hex()), ("F18C", b"SER 0216A0038".hex()),
            ("F190", ("ABC" + "4ZPAA0XX000000").encode().hex()), ("E0A0", utf16), ("E0A1", wrapped)]
    for did, data in rows:
        store.append_jsonl(store.scan_path(0x1316, "2026-11-11"), {"tgt": "1316", "did": did, "status": "ok", "data": data})
    main(["strings", "1316"])
    out = capsys.readouterr().out
    assert "1316:F181 P3145678" in out  # identity DIDs are searched now (only masked DIDs stay out)
    assert "1316:E0A0 SW [VIN hidden]" in out  # UTF-16LE text reaches the same masking
    assert "1316:E0A1 TEL [phone hidden]" in out  # ASCII-hex-wrapped text is unwrapped and masked
    assert "F18C" not in out and "F190" not in out  # masked DIDs never print, whatever they hold
    assert "0216A0038" not in out and "4ZPAA0" not in out.upper()


# -- ./p4 wrapper: the one-tester lock ------------------------------------------
@pytest.mark.parametrize("argv,locked", [
    (["scan", "1316"], True), (["--host", "x", "scan", "1316"], True), (["--host=x", "scan", "1316"], True),
    (["--retry-wait", "1", "watch", "1601"], True), (["--ho", "x", "scan", "1316"], True), (["identify", "all"], True),
    (["strings", "all"], False), (["--retries", "3", "correlate", "2026-11-11"], False), (["mark", "x"], False),
    (["known", "1316"], False), (["diff", "a", "b"], False), (["signals"], False), (["--help"], False),
    (["similar", "1316"], False), (["similar", "--identity"], False), (["timein", "1601:E3B5", "--by", "1601:E37B"], False),
    (["stepsize", "1601:E3E4"], False), (["events", "DD0A"], False), (["scandiff", "1601"], False), (["dtcdiff"], False), (["dtclog"], False), (["ranges", "--all"], False),
    (["whois", "1316"], True), (["sweep", "--plan", "plan.yaml"], True), (["read", "1601:E37B"], True),
    (["doctor"], True), (["hazards"], False), (["did", "E37B"], False), (["runs"], False), (["tree"], False),
    (["export"], False), (["report"], False), (["crosscheck"], False), (["crosscheck", "--write"], False),
    (["ledger", "vent"], False),
    (["import-legacy"], False), (["didmap"], False), (["clear-hazard", "1301:EF02", "--why", "x"], False),
])
def test_wrapper_lock(tmp_path, argv, locked):
    import subprocess
    from conftest import REPO
    stub = tmp_path / "docker"
    stub.write_text('#!/bin/sh\n[ "$1" = image ] && exit 0\necho "$@"\n')
    stub.chmod(0o755)
    env = dict(os.environ, PATH="%s:%s" % (tmp_path, os.environ["PATH"]))
    out = subprocess.run(["sh", os.path.join(REPO, "p4"), *argv], env=env, capture_output=True, text=True, check=True).stdout
    assert ("--name p4-live" in out) == locked
    # Offline commands get no network at all; car-facing ones need the host's (the adaptor's link-local route).
    assert ("--network none" in out) == (not locked) and ("--network host" in out) == locked


# -- paced scan (careful mode for modules like 1301) --------------------------
PACED = ("--paced", "0", "--timeout", "0.05", "--recover-poll", "0.05")


def test_paced_scan_checks_module_and_gateway_after_every_read(p4, root, sim):
    p4("scan", "1601", "--ranges", "E37A-E37C", *PACED)
    assert [r["did"] for r in scan_records(root, "1601")] == ["E37A", "E37B", "E37C"]
    sent = [(t, uds.hex()) for t, uds in sim.seen if uds.hex() != "22dd0a"]
    # both answer before anything is read; then read, TesterPresent to the module, TesterPresent to the gateway
    assert sent == [(0x1601, "3e00"), (0x1001, "3e00")] + [
        x for d in ("e37a", "e37b", "e37c") for x in ((0x1601, "22" + d), (0x1601, "3e00"), (0x1001, "3e00"))]


def test_paced_scan_stops_at_a_knockout_did_and_never_reads_it_again(p4, root, sim):
    sim.knockout.add((0x1601, 0xE37B))
    with pytest.raises(SystemExit, match="still silent"):
        p4("scan", "1601", "--ranges", "E37A-E37C", *PACED, "--recover", "0.2")
    recs = {r["did"]: r for r in scan_records(root, "1601")}
    assert recs["E37B"]["status"] == "hazard" and "E37C" not in recs
    assert "22e37c" not in reads_seen(sim)
    sim.silent.clear()
    sim.knockout.clear()
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E37A-E37C", "--rescan", *PACED)
    assert "22e37b" not in reads_seen(sim)
    assert "22e37c" in reads_seen(sim)



def test_paced_scan_reports_recovery_time(p4, root, sim):
    import threading
    import time
    sim.knockout.add((0x1601, 0xE37B))

    def recorded():
        return any('"hazard"' in f.read_text() for f in root.glob("runs/*/scan-1601.jsonl"))

    def revive():  # bring the module back a good second after the scan has recorded the hazard and begun to time the recovery
        deadline = time.monotonic() + 30
        while not recorded() and time.monotonic() < deadline:
            time.sleep(0.01)
        # Counted from the record, not from the knockout: how long the scan takes to notice the silence (a timeout,
        # three TesterPresent attempts, a pause before each) is not this test's business, and it varies with the machine.
        # The clock starts a little after the record: the first request after it is a recovery poll, so it is running.
        before = len(sim.seen)
        while not any(t == 0x1601 for t, _ in sim.seen[before:]) and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(1.5)
        sim.silent.discard(0x1601)
    t = threading.Thread(target=revive)
    t.start()
    with pytest.raises(SystemExit, match=r"answered again [1-9] s after DID E37B"):
        p4("scan", "1601", "--ranges", "E37A-E37C", *PACED, "--recover", "10")
    t.join()
    assert scan_records(root, "1601")[-1]["status"] == "hazard"


def test_paced_scan_reads_nothing_unless_module_and_gateway_answer_first(p4, root, sim):
    sim.silent.add(0x1001)
    with pytest.raises(SystemExit, match="nothing read"):
        p4("scan", "1601", "--ranges", "E37A-E37B", *PACED)
    assert scan_records(root, "1601") == []
    assert "22e37a" not in reads_seen(sim)


def test_paced_scan_reads_a_dropping_did_once_and_records_it(p4, root, sim):
    sim.knockout_drop.add((0x1601, 0xE37B))
    with pytest.raises(SystemExit, match="still silent"):
        p4("scan", "1601", "--ranges", "E37A-E37C", *PACED, "--recover", "0.2")
    assert reads_seen(sim).count("22e37b") == 1
    rec = scan_records(root, "1601")[-1]
    assert rec["did"] == "E37B" and rec["status"] == "hazard" and "dropped" in rec["why"]


def test_paced_scan_treats_a_gateway_nack_as_a_hazard(p4, root, sim):
    sim.nack_dids.add((0x1601, 0xE37B))
    with pytest.raises(SystemExit, match="answered again"):
        p4("scan", "1601", "--ranges", "E37A-E37C", *PACED, "--recover", "2")
    rec = scan_records(root, "1601")[-1]
    assert rec["did"] == "E37B" and rec["status"] == "hazard" and "NACK" in rec["why"]
    assert "22e37c" not in reads_seen(sim)


def test_paced_scan_records_nrc_and_timeouts_from_a_live_module(p4, root, sim):
    sim.ignore.add((0x1601, 0xE37C))
    p4("scan", "1601", "--ranges", "E37A-E37C", *PACED)
    assert [(r["did"], r["status"], r.get("code")) for r in scan_records(root, "1601")] == [
        ("E37A", "nrc", "31"), ("E37B", "ok", None), ("E37C", "timeout", None)]


def test_a_hazard_outranks_a_later_answer_and_is_skipped_by_every_scan(p4, root, sim):
    sim.set(0x1635, 0xE37B, "01")
    day1 = root / "runs" / "2026-01-01"
    day1.mkdir(parents=True)
    store.append_jsonl(str(day1 / "scan-1601.jsonl"), {"t": "x", "tgt": "1601", "did": "E37B", "status": "hazard", "why": "test"})
    p4("scan", "1601", "--ranges", "E37A")  # today's file
    day2 = root / "runs" / "2026-01-02"
    day2.mkdir(parents=True)
    store.append_jsonl(str(day2 / "scan-1601.jsonl"), {"t": "x", "tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    assert store.load_scans(0x1601)[0xE37B]["status"] == "hazard"
    assert 0xE37B not in store.known_ok(0x1601)
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E37A-E37C", "--rescan")
    p4("scan", "1635", "--ranges", "E37B")
    p4("scan", "1601", "--like", "1635")
    assert ("1601", "22e37b") not in [("%04X" % t, u.hex()) for t, u in sim.seen]
    assert "HAZARD" in p4("known", "1601", "--list")


def test_clear_hazard_clears_one_record_and_a_later_hazard_still_counts(p4, root, sim):
    day1 = root / "runs" / "2026-01-01"
    day1.mkdir(parents=True)
    scan = str(day1 / "scan-1601.jsonl")
    store.append_jsonl(scan, {"t": "2026-01-01T10:00:00+00:00", "tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    store.append_jsonl(scan, {"t": "2026-01-01T11:00:00+00:00", "tgt": "1601", "did": "E37B", "status": "hazard", "why": "scan interrupted"})
    store.append_jsonl(scan, {"t": "2026-01-01T11:00:01+00:00", "tgt": "1601", "did": "E37C", "status": "hazard", "why": "car asleep"})
    assert 0xE37B not in store.known_ok(0x1601)
    out = p4("clear-hazard", "1601:E37B,E37C", "--why", "stopped", "during", "the", "pause")
    assert "1601:E37B" in out and "now ok" in out and "untried" in out
    # the scan records themselves are untouched; the clear is its own file and a session-log line
    assert [r["status"] for r in store.read_jsonl(scan)] == ["ok", "hazard", "hazard"]
    clears = store.read_jsonl(str(next(root.glob("runs/*/hazard-clears.jsonl"))))
    assert [(c["did"], c["hazard_t"], c["why"]) for c in clears] == [
        ("E37B", "2026-01-01T11:00:00+00:00", "stopped during the pause"),
        ("E37C", "2026-01-01T11:00:01+00:00", "stopped during the pause")]
    assert "cleared hazard record 1601:E37B" in (root / "local" / "session-log.md").read_text()
    scans = store.load_scans(0x1601)
    assert scans[0xE37B]["status"] == "ok" and 0xE37C not in scans  # the earlier answer shows again; E37C is untried
    assert 0xE37B in store.known_ok(0x1601) and "HAZARD" not in p4("known", "1601", "--list")
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E37C")  # a scan reads the cleared DID again
    assert "22e37c" in reads_seen(sim)
    # a hazard recorded after the clear is a new record and blocks again
    store.append_jsonl(scan, {"t": "2026-01-03T09:00:00+00:00", "tgt": "1601", "did": "E37B", "status": "hazard", "why": "real"})
    assert store.load_scans(0x1601)[0xE37B]["status"] == "hazard"


def test_clear_hazard_refuses_without_a_hazard_record_or_on_a_blocked_read(p4, root, sim):
    day1 = root / "runs" / "2026-01-01"
    day1.mkdir(parents=True)
    store.append_jsonl(str(day1 / "scan-1601.jsonl"), {"t": "2026-01-01T10:00:00+00:00", "tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    store.append_jsonl(str(day1 / "scan-1601.jsonl"), {"t": "2026-01-01T10:00:01+00:00", "tgt": "1601", "did": "E37C", "status": "hazard", "why": "x"})
    store.append_jsonl(str(day1 / "scan-1301.jsonl"), {"t": "2026-01-01T10:00:00+00:00", "tgt": "1301", "did": "EE14", "status": "hazard", "why": "real"})
    with pytest.raises(SystemExit, match="no hazard record"):
        p4("clear-hazard", "1601:E37C,E37B", "--why", "x")  # one bad DID: nothing is written, not even for E37C
    with pytest.raises(SystemExit, match="blocked"):
        p4("clear-hazard", "1301:EE14", "--why", "x")
    with pytest.raises(SystemExit, match="bad spec"):
        p4("clear-hazard", "1601", "--why", "x")
    assert not list(root.glob("runs/*/hazard-clears.jsonl"))
    assert store.load_scans(0x1601)[0xE37C]["status"] == "hazard" and store.load_scans(0x1301)[0xEE14]["status"] == "hazard"
    assert sim.seen == []


def test_a_hazard_clear_names_one_module_and_one_record_and_bad_clear_lines_clear_nothing(p4, root, sim):
    day1 = root / "runs" / "2026-01-01"
    day1.mkdir(parents=True)
    t = "2026-01-01T11:00:00+00:00"
    for tgt in ("1601", "1635"):  # the same DID and the same second on two modules
        store.append_jsonl(str(day1 / ("scan-%s.jsonl" % tgt)), {"t": t, "tgt": tgt, "did": "E37B", "status": "hazard", "why": "x"})
    store.append_jsonl(str(day1 / "scan-1601.jsonl"), {"tgt": "1601", "did": "E37C", "status": "hazard", "why": "no time"})
    # hand-made clear lines with no usable timestamp must not match anything, not even a record without one
    store.append_jsonl(str(day1 / "hazard-clears.jsonl"), {"tgt": "1601", "did": "E37C"})
    store.append_jsonl(str(day1 / "hazard-clears.jsonl"), {"tgt": "1601", "did": "E37C", "hazard_t": None})
    assert store.load_scans(0x1601)[0xE37C]["status"] == "hazard"
    with pytest.raises(SystemExit, match="no timestamp"):
        p4("clear-hazard", "1601:E37C", "--why", "x")
    p4("clear-hazard", "1601:E37B", "--why", "x")
    assert 0xE37B not in store.load_scans(0x1601) and 0xE37B not in store.load_scans(0x1601, "2026-01-01")
    assert store.load_scans(0x1635)[0xE37B]["status"] == "hazard"  # the other module's record stands
    assert store.load_scans(0x1601)[0xE37C]["status"] == "hazard"
    # an older hazard record under the cleared one still stands, and the command says so
    for t2 in ("2026-01-02T09:00:00+00:00", "2026-01-02T10:00:00+00:00"):
        store.append_jsonl(str(day1 / "scan-1635.jsonl"), {"t": t2, "tgt": "1635", "did": "E37A", "status": "hazard", "why": "x"})
    with pytest.raises(SystemExit, match="still a hazard"):
        p4("clear-hazard", "1635:E37A", "--why", "x")
    assert store.load_scans(0x1635)[0xE37A]["t"] == "2026-01-02T09:00:00+00:00"
    p4("clear-hazard", "1635:E37A", "--why", "x")
    assert 0xE37A not in store.load_scans(0x1635)
    store.append_jsonl(str(day1 / "scan-1635.jsonl"), {"t": "2026-01-03", "tgt": "1635", "did": "E37C", "status": "hazard", "why": "x"})
    with pytest.raises(SystemExit, match="no timestamp"):  # a date-only stamp could name several records
        p4("clear-hazard", "1635:E37C", "--why", "x")


def test_paced_scan_interrupted_after_a_read_records_that_did(p4, root, sim, monkeypatch):
    import time as _time
    real_sleep = _time.sleep

    def interrupt(secs):
        if secs == 0.01:
            raise KeyboardInterrupt
        real_sleep(secs)
    monkeypatch.setattr("p4doip.cli.time.sleep", interrupt)
    with pytest.raises(SystemExit, match="interrupted after reading 1601 E37A; the module and the gateway answered"):
        p4("scan", "1601", "--ranges", "E37A-E37B", "--paced", "0.01", "--timeout", "0.05")
    recs = scan_records(root, "1601")
    # a suspect first, in case of a kill before the check ends; then the checked answer, which replaces it. No hazard.
    assert [(r["did"], r["status"]) for r in recs] == [("E37A", "suspect"), ("E37A", "nrc")]
    assert store.load_scans(0x1601)[0xE37A]["status"] == "nrc"
    assert len(reads_seen(sim)) == 1  # E37B was never sent


def test_paced_scan_interrupted_again_during_the_check_leaves_a_suspect_not_a_hazard(p4, root, sim, monkeypatch):
    import time as _time
    from p4doip.client import DoIP
    real_sleep, real_tp, state = _time.sleep, DoIP.tester_present, {"cut": False}

    def interrupt(secs):
        if secs == 0.01:
            state["cut"] = True
            raise KeyboardInterrupt
        real_sleep(secs)

    def tp(self, *a, **kw):
        if state["cut"]:
            raise KeyboardInterrupt
        return real_tp(self, *a, **kw)
    monkeypatch.setattr("p4doip.cli.time.sleep", interrupt)
    monkeypatch.setattr(DoIP, "tester_present", tp)
    with pytest.raises(SystemExit, match="recorded as suspect"):
        p4("scan", "1601", "--ranges", "E37A-E37B", "--paced", "0.01", "--timeout", "0.05")
    assert [(r["did"], r["status"]) for r in scan_records(root, "1601")] == [("E37A", "suspect")]


def test_paced_scan_interrupted_early_in_a_long_pause_records_a_suspect_not_an_early_check(p4, root, sim, monkeypatch):
    import time as _time
    real_sleep = _time.sleep

    def interrupt(secs):
        if secs == 30:
            raise KeyboardInterrupt
        real_sleep(secs)
    monkeypatch.setattr("p4doip.cli.time.sleep", interrupt)
    with pytest.raises(SystemExit, match="recorded as suspect"):
        p4("scan", "1601", "--ranges", "E37A-E37B", "--paced", "30", "--timeout", "0.05")
    assert [(r["did"], r["status"]) for r in scan_records(root, "1601")] == [("E37A", "suspect")]


def test_paced_scan_interrupted_after_a_knockout_read_still_records_the_hazard(p4, root, sim, monkeypatch):
    import time as _time
    real_sleep = _time.sleep
    sim.knockout.add((0x1601, 0xE37A))

    def interrupt(secs):
        if secs == 0.01:
            raise KeyboardInterrupt
        real_sleep(secs)
    monkeypatch.setattr("p4doip.cli.time.sleep", interrupt)
    with pytest.raises(SystemExit):
        p4("scan", "1601", "--ranges", "E37A-E37B", "--paced", "0.01", "--timeout", "0.05", "--recover", "0.1", "--recover-poll", "0.05")
    rec = scan_records(root, "1601")[-1]
    assert rec["did"] == "E37A" and rec["status"] == "hazard" and "no TesterPresent answer" in rec["why"]


def test_paced_scan_interrupted_during_the_read_records_a_suspect_that_only_paced_retries(p4, root, sim, monkeypatch):
    from p4doip.client import DoIP
    real = DoIP.read_did

    def cut(self, target, did, timeout=1.0):
        if did == 0xE37A:
            real(self, target, did, timeout)  # the request reaches the car
            raise KeyboardInterrupt
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_did", cut)
    with pytest.raises(SystemExit, match="recorded as suspect"):
        p4("scan", "1601", "--ranges", "E37A-E37B", "--paced", "0", "--timeout", "0.05")
    rec = scan_records(root, "1601")[-1]
    assert rec["did"] == "E37A" and rec["status"] == "suspect"
    monkeypatch.setattr(DoIP, "read_did", real)
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E37A-E37B", "--timeout", "0.05")          # normal scan: skips the suspect
    assert reads_seen(sim) == ["22e37b"]
    assert "E37A SUSPECT" in p4("known", "1601")
    sim.seen.clear()
    p4("scan", "1601", "--ranges", "E37A-E37B", "--paced", "0", "--timeout", "0.05")  # careful scan: reads it, checked
    assert reads_seen(sim) == ["22e37a"]
    assert store.load_scans(0x1601)[0xE37A]["status"] == "nrc" and "SUSPECT" not in p4("known", "1601")


# -- sweep (unattended scan plans) ---------------------------------------------
def write_plan(root, text):
    p = root / "sweep-plan.yaml"
    p.write_text(text)
    return str(p)


def test_sweep_runs_slots_watches_and_writes_progress(p4, root, sim):
    sim.script[(0x1601, 0xE37B)] = ["03", "05", "09"]  # the scan takes 03; the watch sees 05 then 09
    plan = write_plan(root, "slots:\n"
                            "  - {module: '1601', ranges: 'E37A-E37B', watch: 'E37B', watch_secs: 0.4}\n"
                            "  - {module: '1635', ranges: ''}\n")  # empty ranges: watch-only slot, scans nothing
    p4("sweep", "--plan", plan, "--timeout", "0.05")
    recs = {r["did"]: r["status"] for r in scan_records(root, "1601")}
    assert recs == {"E37A": "nrc", "E37B": "ok"}
    assert not list(root.glob("runs/*/scan-1635.jsonl")) and "224801" not in reads_seen(sim)
    log = next(root.glob("runs/*/watch-sweep-1601.log")).read_text()
    assert "1601:E37B CHANGE 05 -> 09" in log
    prog = json.loads(next(root.glob("runs/*/sweep.progress.json")).read_text())
    assert prog["current"] == "done" and prog["total"] == 2 and prog["remaining"] == []
    assert prog["gated"] == [] and prog["parked"] is False and "since" in prog and "watch_secs" in prog


def test_sweep_accepts_a_mapping_plan_and_records_parked(p4, root, sim):
    plan = write_plan(root, "parked: true\nslots:\n  - {module: '1601', ranges: 'E37B'}\n")
    p4("sweep", "--plan", plan, "--timeout", "0.05")
    prog = json.loads(next(root.glob("runs/*/sweep.progress.json")).read_text())
    assert prog["parked"] is True and prog["current"] == "done" and prog["total"] == 1
    assert scan_records(root, "1601")[0]["did"] == "E37B"


def test_sweep_budget_stops_between_slots(p4, root, sim):
    plan = write_plan(root, "slots:\n"
                            "  - {module: '1601', ranges: 'E37A-E37B', watch: 'E37B', watch_secs: 1.0}\n"
                            "  - {module: '1635', ranges: '4801'}\n"
                            "  - {module: '1A01', ranges: '42F2'}\n")
    out = p4("sweep", "--plan", plan, "--max-minutes", "0.01", "--timeout", "0.05")  # 0.6 s: gone after slot 1's watch
    assert [r["did"] for r in scan_records(root, "1601")] == ["E37A", "E37B"]  # slot 1 ran to the end
    assert not list(root.glob("runs/*/scan-1635.jsonl")) and not list(root.glob("runs/*/scan-1A01.jsonl"))
    assert "224801" not in reads_seen(sim) and "2242f2" not in reads_seen(sim)
    assert "stopping before 1635:4801; 2 slots left" in out
    prog = json.loads(next(root.glob("runs/*/sweep.progress.json")).read_text())
    assert prog["current"].startswith("stopped") and prog["remaining"] == ["1635:4801", "1A01:42F2"]


def test_sweep_sigterm_stops_after_the_current_slot(p4, root, sim, monkeypatch):
    import signal as py_signal
    import threading
    from p4doip import cli
    delivered = threading.Event()
    real_signal = py_signal.signal

    def capture(sig, fn):
        if sig == py_signal.SIGTERM:
            if not delivered.is_set():
                delivered.set()
                threading.Timer(0.25, fn, args=(sig, None)).start()  # SIGTERM arrives during slot 1's watch
            return None  # the test delivers the signal itself; nothing installed for real
        return real_signal(sig, fn)
    monkeypatch.setattr(py_signal, "signal", capture)
    plan = write_plan(root, "slots:\n"
                            "  - {module: '1601', ranges: 'E37A-E37B', watch: 'E37B', watch_secs: 0.8}\n"
                            "  - {module: '1635', ranges: '4801'}\n")
    p4("sweep", "--plan", plan, "--timeout", "0.05")
    assert [r["did"] for r in scan_records(root, "1601")] == ["E37A", "E37B"]  # slot 1 completed, watch included
    assert not list(root.glob("runs/*/scan-1635.jsonl"))
    prog = json.loads(next(root.glob("runs/*/sweep.progress.json")).read_text())
    assert prog["current"] == "stopped (SIGTERM)" and prog["remaining"] == ["1635:4801"]


def test_sweep_rejects_a_bad_plan_before_touching_the_car(p4, root):
    with pytest.raises(SystemExit, match="slot 1"):
        p4("sweep", "--plan", write_plan(root, "slots:\n  - {ranges: 'E37B'}\n"))
    with pytest.raises(SystemExit, match="no slots"):
        p4("sweep", "--plan", write_plan(root, "slots: []\n"))
    with pytest.raises(SystemExit, match="bad ranges"):
        p4("sweep", "--plan", write_plan(root, "slots:\n  - {module: '1601', ranges: 'zzzz'}\n"))
    assert not list(root.glob("runs/*/sweep.progress.json")) and not list(root.glob("runs/*/scan-*.jsonl"))


# -- didmap / DID registry / NRC names / masking ----------------------------
def test_stored_value_masks_car_identifiers():
    from p4doip.cli import MASKED_DIDS, stored_value
    assert stored_value(0xF190, b"VIN") == "000000"
    assert stored_value(0xF18C, b"abcd") == "00000000"
    assert stored_value(0xF192, b"abcd") == "00000000"
    assert stored_value(0xF198, b"abcd") == "00000000"
    assert stored_value(0xE37B, b"\x03") == "03"
    assert MASKED_DIDS == {0xF190, 0xF18C, 0xF192, 0xF198}


def test_did_registry_covers_every_identity_did():
    from conftest import REPO
    from p4doip import cli, decode
    reg = decode.load_dids(os.path.join(REPO, "catalogue", "dids.yaml"))
    assert [d for d in cli.IDENTITY_DIDS if d not in reg] == []
    assert {d for d, e in reg.items() if e.get("masked")} == cli.MASKED_DIDS
    identity = {d for d, e in reg.items() if e.get("family") == "identity"}
    assert identity - set(cli.IDENTITY_DIDS) == cli.IDENTITY_SKIP  # F190 only, deliberately unprobed


DIDS_BASE = '- {did: "F190", name: vehicle VIN, family: identity, basis: standard, private: identity, masked: true}\n'


def test_load_dids_ignores_module_entries(tmp_path):
    from p4doip import decode
    path = tmp_path / "dids.yaml"
    path.write_text(DIDS_BASE)
    before = decode.load_dids(str(path))
    path.write_text(DIDS_BASE + '- {did: "F190", module: "1011,1A01", name: other, known: false}\n'
                    '- {did: "DD01", module: "1635", name: a counter, basis: known, note: test}\n')
    assert decode.load_dids(str(path)) == before and list(before) == [0xF190]
    entries = decode.load_did_entries(str(path))
    assert decode.did_entry(entries, "1A01", "F190")["name"] == "other"
    assert decode.did_entry(entries, "1601", "F190")["name"] == "vehicle VIN"
    assert decode.did_entry(entries, "1601", "DD01") is None


@pytest.mark.parametrize("line, msg", [
    ('- {did: "f190", name: x}', "did must be"),
    ("- {did: 0xF190, name: x}", "did must be"),
    ('- {did: "D100", name: x, colour: red}', "unknown field"),
    ('- {did: "D100", name: ""}', "name must be text"),
    ('- {did: "D100", name: x, module: "1a01"}', "module must be"),
    ('- {did: "D100", name: x, module: "1A01, 1011"}', "module must be"),
    ('- {did: "D100", name: x, private: serial}', "private must be"),
    ('- {did: "D100", name: x, basis: guess}', "basis must be"),
    ('- {did: "D100", name: x, known: true}', "known may only be false"),
    ('- {did: "D100", name: x, known: false, basis: known, note: n}', "contradict"),
    ('- {did: "D100", name: x, masked: "yes"}', "masked must be"),
    ('- {did: "D100", name: x, module:}', "module must be"),
    ('- {did: "D100", name: x, private:}', "private must be"),
    ('- {did: "D100", name: x, basis:}', "basis must be"),
    ('- {did: "D100", name: x, masked:}', "masked must be"),
    ('- {did: "D100", name: x, basis: known}', "basis: known needs a note"),
    ('- {did: "D100", name: x, basis: known, note: " "}', "basis: known needs a note"),
    ('- {did: "F190", name: x}', "appears twice"),
    ('- {did: "D100", name: x, module: "1A01"}\n- {did: "D100", name: y, module: "1011,1A01"}', "twice for module 1A01")])
def test_load_did_entries_rejects_bad_fields(tmp_path, line, msg):
    from p4doip import decode
    path = tmp_path / "dids.yaml"
    path.write_text(DIDS_BASE + line + "\n")
    with pytest.raises(ValueError, match=msg):
        decode.load_did_entries(str(path))
    with pytest.raises(ValueError, match=msg):
        decode.load_dids(str(path))


def test_nrc_names():
    from p4doip.client import nrc_name
    assert nrc_name(0x31) == "requestOutOfRange"
    assert nrc_name(0x33) == "securityAccessDenied"
    assert nrc_name(0x66) == "unlisted"


def test_known_prints_nrc_names(p4, root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37A", "status": "nrc", "code": "33"})
    assert "securityAccessDenied" in p4("known", "1601", "--list")


def test_didmap_writes_checks_and_detects_stale(p4, root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37A", "status": "nrc", "code": "31"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "2B1A", "status": "nrc", "code": "22"})
    p4("didmap")
    lines = (root / "docs" / "did-map.csv").read_text().strip().splitlines()
    assert lines[0] == "module,did,status,length_bytes,nrc,session"
    assert "1601,E37B,ok,1,,default" in lines
    assert "1601,2B1A,nrc,,22,default" in lines
    assert not [line for line in lines if "E37A" in line]  # NRC 31 rows are not exported
    cov = (root / "docs" / "coverage.csv").read_text().strip().splitlines()
    assert cov == ["module,dids_tried,dids_answering,refused", "1601,3,1,1"]  # counts only; NRC 31 is tried, not refused
    # a repeat of E37B in a later run is not tried twice; a transient refusal is tried but neither answering nor refused
    store.append_jsonl(store.scan_path(0x1601, "2026-11-13"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    store.append_jsonl(store.scan_path(0x1602, "2026-11-13"), {"tgt": "1602", "did": "0001", "status": "nrc", "code": "21"})
    p4("didmap")
    cov = (root / "docs" / "coverage.csv").read_text().strip().splitlines()
    assert cov == ["module,dids_tried,dids_answering,refused", "1601,3,1,1", "1602,1,0,0"]
    p4("didmap", "--check")  # fresh: no exit
    (root / "docs" / "coverage.csv").write_text("module,dids_tried,dids_answering,refused\n")
    with pytest.raises(SystemExit) as exc:
        p4("didmap", "--check")  # a stale coverage.csv alone fails the gate
    assert exc.value.code == 1
    p4("didmap")
    store.append_jsonl(store.scan_path(0x1601, "2026-11-13"), {"tgt": "1601", "did": "E36E", "status": "ok", "data": "0100"})
    with pytest.raises(SystemExit) as exc:
        p4("didmap", "--check")
    assert exc.value.code == 1


# -- review improvements ------------------------------------------------------
def test_similar_families_groups_twins(monkeypatch, capsys):
    from conftest import REPO
    monkeypatch.setenv("P4_ROOT", REPO)
    main(["similar", "--families"])
    out = capsys.readouterr().out
    fam = [line for line in out.splitlines() if line.startswith("family")]
    assert any("1316" in line and "1317" in line for line in fam)
    assert any("1670" in line and "1676" in line for line in fam)
    assert "modules standalone" in out


def test_similar_refused_scores_rear_door_pairs(monkeypatch, capsys):
    from conftest import REPO
    monkeypatch.setenv("P4_ROOT", REPO)
    main(["similar", "1A21", "--refused", "--top", "3"])
    assert capsys.readouterr().out.splitlines()[0].startswith("1A22")


def test_ranges_reports_default_coverage(monkeypatch, capsys):
    from conftest import REPO
    monkeypatch.setenv("P4_ROOT", REPO)
    main(["ranges", "--module", "1BB3"])
    assert "DEFAULT_RANGES cover" in capsys.readouterr().out


def test_ranges_min_modules_flag(monkeypatch, capsys):
    from conftest import REPO
    monkeypatch.setenv("P4_ROOT", REPO)
    main(["ranges", "--all", "--min-modules", "40"])
    assert ">= 40 modules" in capsys.readouterr().out


def test_utf16_with_padding_still_decodes():
    from p4doip.cli import readable_text
    # "SOFTWARE" as UTF-16LE with extra NUL/space padding around it
    padded = "00" + "SOFTWARE".encode().hex() + "00"  # plain ASCII first: control
    assert readable_text("53004f004600540057004100520005000500") == ""  # odd junk is not text
    inner = "53004f00460054005700410052004500"  # clean UTF-16LE "SOFTWARE"
    assert readable_text(inner) == "SOFTWARE"
    assert readable_text(inner + "0000") == "SOFTWARE"  # even NUL padding
    assert readable_text(inner + "000000") == "SOFTWARE"  # odd NUL padding: lanes must not shift
    assert readable_text("2020" + inner) == "SOFTWARE"  # leading space padding shifts lanes when stripped


# -- transient NRCs and pending caps ------------------------------------------
def test_transient_nrc_is_retried_then_recorded_ok(p4, root, sim):
    sim.nrc_script[(0x1601, 0xE37B)] = [0x21, 0x21]  # busy twice, then the value
    p4("scan", "1601", "--ranges", "E37B", "--timeout", "0.2")
    rec = scan_records(root, "1601")[-1]
    assert (rec["did"], rec["status"]) == ("E37B", "ok")


def test_exhausted_transient_nrc_stays_retryable(p4, root, sim):
    sim.nrc_script[(0x1601, 0xE37B)] = [0x21] * 10  # always busy
    p4("scan", "1601", "--ranges", "E37B", "--timeout", "0.2")
    rec = scan_records(root, "1601")[-1]
    assert rec["status"] == "nrc" and rec["code"] == "21" and rec["retryable"] is True
    before = len(reads_seen(sim))
    p4("scan", "1601", "--ranges", "E37B", "--timeout", "0.2")
    assert len(reads_seen(sim)) > before  # not settled: asked again


def test_retryable_rows_are_not_map_facts(p4, root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"),
                       {"tgt": "1601", "did": "2B1A", "status": "nrc", "code": "22", "retryable": True})
    p4("didmap")
    lines = (root / "docs" / "did-map.csv").read_text().strip().splitlines()
    assert not [line for line in lines if "2B1A" in line]
    assert "transient" in p4("known", "1601", "--list")


# -- catalogue hazards --------------------------------------------------------
def test_hazards_lists_block_and_caution(p4):
    out = p4("hazards")
    assert "1301:EE13" in out and "block" in out
    assert "1251:D110" in out and "caution" in out and "pilot assist" in out.lower()


def test_scan_skips_caution_unless_allowed(p4, root, sim):
    sim.set(0x1251, 0xD110, "01")
    p4("scan", "1251", "--ranges", "D110", "--timeout", "0.05")
    assert "22d110" not in reads_seen(sim)
    p4("--allow-caution", "scan", "1251", "--ranges", "D110", "--timeout", "0.05")
    assert "22d110" in reads_seen(sim)


def test_paced_scan_may_test_a_caution_did(p4, root, sim):
    sim.set(0x1251, 0xD110, "01")
    p4("scan", "1251", "--ranges", "D110", *PACED)
    assert "22d110" in reads_seen(sim)


def test_watch_refuses_a_caution_did_without_the_flag(p4, sim):
    with pytest.raises(SystemExit, match="nothing left to watch"):
        p4("watch", "1251:D110", "--passes", "1")
    out = p4("--allow-caution", "watch", "1251:D110", "--passes", "1")
    assert "1 reads per pass" in out  # the first value is quiet, but the watch ran


# -- sweep failure/dry-run/plan validation ------------------------------------
def test_sweep_failure_is_written_to_progress(p4, root, sim):
    plan = write_plan(root, "slots:\n  - {module: '16A1', ranges: 'E37B'}\n  - {module: '1601', ranges: 'E37B'}\n")
    with pytest.raises(SystemExit, match="NACK 03"):
        p4("sweep", "--plan", plan, "--timeout", "0.05")
    prog = json.loads(next(root.glob("runs/*/sweep.progress.json")).read_text())
    assert prog["current"].startswith("failed:") and prog["remaining"] == ["16A1:E37B", "1601:E37B"]


def test_sweep_dry_run_writes_nothing_and_connects_nothing(p4, root, sim):
    plan = write_plan(root, "slots:\n  - {module: '1601', ranges: 'E37A-E37B', watch: 'E37B', watch_secs: 5}\n")
    out = p4("sweep", "--plan", plan, "--dry-run")
    assert "2 to try" in out and "estimated total" in out
    assert not list(root.glob("runs/*")) and not sim.seen


def test_sweep_rejects_unknown_keys_before_touching_the_car(p4, root, sim):
    plan = write_plan(root, "slots:\n  - {module: '1601', ranges: 'E37B', watch_secs_too_long: 5}\n")
    with pytest.raises(SystemExit, match="unknown key"):
        p4("sweep", "--plan", plan)
    assert not sim.seen


def test_scan_bad_ranges_is_a_clear_error(p4):
    with pytest.raises(SystemExit, match="bad range"):
        p4("scan", "1601", "--ranges", "ZZZZ")


# -- dated watch logs, keepalive ---------------------------------------------
def test_watch_log_lines_carry_the_date(root, tmp_path):
    from p4doip.cli import WatchLog
    p = str(tmp_path / "w.log")
    WatchLog(p)("1601:E37B 03", show=False)
    line = open(p).read().strip()
    assert re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d ", line), line  # milliseconds since 2026-12-27


def test_correlate_uses_the_date_in_a_new_log(root, capsys):
    import datetime
    write_day(root, [((16, 0, 10), "chassis Firm")], [])
    d = root / "runs" / "2026-11-11"
    t = datetime.datetime(2026, 11, 11, 16, 0, 9).astimezone().isoformat(timespec="seconds")
    (d / "watch-drive.log").write_text(
        "%s connected: 1 reads per pass\n%s 1614:D90F CHANGE 00 -> 03\n" % (t, t))
    main(["correlate", "2026-11-11"])
    out = capsys.readouterr().out
    assert "1614:D90F 00 -> 03" in out


def test_watch_keepalive_sends_tester_present(p4, sim):
    p4("watch", "1601:E37B", "--passes", "1", "--interval", "0.4", "--keepalive", "0.1", "--baseline", "0")
    assert sum(1 for _, uds in sim.seen if uds == b"\x3e\x00") >= 2


# -- DTC depth ---------------------------------------------------------------
def test_dtc_supported_success_and_status_legend(p4, sim):
    sim.supported[0x1601] = [bytes.fromhex("d1234508")]
    out = p4("dtc", "1601")
    assert "1601 supported: 1 DTCs" in out
    assert "D12345 status 08 (confirmedDTC)" in out


def test_dtc_freeze_frame(p4, sim):
    sim.freeze[(0x1601, 0xD12345)] = bytes.fromhex("deadbeef")
    out = p4("dtc", "1601", "--freeze", "D12345")
    assert "5904d12345" in out and "deadbeef" in out


def test_dtc_json(p4, sim):
    out = p4("dtc", "1601", "--json")
    recs = json.loads(out)
    assert [r["kind"] for r in recs] == ["stored", "supported"]
    assert recs[0]["dtcs"] == [{"dtc": "D12345", "status": "08"}]


def test_dtc_names_adds_code_and_failure_type(p4, sim, root):
    sim.supported[0x1601] = [bytes.fromhex(h) for h in ("0aa80050", "9b483528", "00018c40")]
    out = p4("dtc", "1601", "--names")
    assert "D12345 status 08 (confirmedDTC)  U1123-45 maker's own code, meaning not known; failure type 45:" in out  # stored
    assert "P0AA8-00 Hybrid/EV" in out and "failure type 00: No failure type information" in out
    assert "9B4835 status 28 (confirmedDTC, testFailedSinceLastClear)  B1B48-35 maker's own code, meaning not known" in out
    assert "failure type 8C: meaning not known" in out
    assert "failure type" not in p4("dtc", "1601")
    recs = json.loads(p4("dtc", "1601", "--names", "--json"))
    assert recs[0]["dtcs"][0]["sae_code"] == "U1123-45" and recs[0]["dtcs"][0]["failure_type"]
    assert recs[1]["dtcs"][1] == {"dtc": "9B4835", "status": "28", "sae_code": "B1B48-35", "range": "maker", "name": None,
                                  "failure_type": "Signal high time above maximum"}
    assert recs[1]["dtcs"][2]["failure_type"] is None
    saved = store.read_jsonl(str(next(root.glob("runs/*/dtc-1601.jsonl"))))
    assert all(set(d) == {"dtc", "status"} for r in saved for d in r["dtcs"])


def test_dtc_names_does_not_label_freeze_bytes_as_codes(p4, sim):
    sim.freeze[(0x1601, 0xD12345)] = bytes.fromhex("deadbeef")
    out = p4("dtc", "1601", "--freeze", "D12345", "--names")
    assert "5904d12345" in out and "failure type" not in out


def _own_catalogue(root):
    """Swap the root fixture's link to the real catalogue for a copy, so a test can change it."""
    real = os.path.realpath(root / "catalogue")
    (root / "catalogue").unlink()
    shutil.copytree(real, root / "catalogue")
    return root / "catalogue"


def test_dtc_names_warns_when_a_table_is_missing(sim, root, capsys):
    from p4doip.cli import main
    argv = ["--host", "127.0.0.1", "--port", str(sim.port), "dtc", "1601", "--names", "--json"]
    main(argv)
    assert "missing or empty" not in capsys.readouterr().err
    (_own_catalogue(root) / "dtc-failure-types.yaml").unlink()
    main(argv)
    got = capsys.readouterr()
    assert "warning: catalogue/dtc-failure-types.yaml is missing or empty" in got.err
    assert json.loads(got.out)[0]["dtcs"][0]["failure_type"] is None  # stdout stays valid JSON


@pytest.mark.parametrize("fname,check", [("dtc.yaml", "dtc registry"), ("dtc-failure-types.yaml", "dtc failure types")])
def test_doctor_fails_on_an_empty_fault_code_table(root, capsys, fname, check):
    from p4doip.cli import main
    (_own_catalogue(root) / fname).write_text("")
    with pytest.raises(SystemExit):
        main(["doctor", "--offline"])
    line = next(x for x in capsys.readouterr().out.splitlines() if check in x)
    assert "FAIL" in line and "missing or empty" in line


# -- read / did / names / dids-file / JSON -----------------------------------
def test_read_one_or_more_dids(p4, sim):
    out = p4("read", "1601:E37B,2B15")
    assert "1601 E37B OK 03" in out and "1601 2B15 OK 00" in out


def test_read_masks_identifiers(p4, sim):
    vin = "YSM" + "4ZPAA0TF000000"
    sim.set(0x1601, 0xF190, vin.encode().hex())
    out = p4("read", "1601:F190")
    assert "OK " + "00" * len(vin) in out and vin not in out


def test_read_refuses_blocked_and_cautioned(p4, sim):
    with pytest.raises(SystemExit, match="refusing"):
        p4("read", "1301:EE13")
    with pytest.raises(SystemExit, match="caution"):
        p4("read", "1251:D110")
    assert p4("--allow-caution", "read", "1251:D110").startswith("1251 D110")


def test_read_repeat_and_json(p4, sim):
    out = p4("read", "1601:E37B", "--repeat", "2")
    assert out.count("1601 E37B OK 03") == 2
    recs = json.loads(p4("read", "1601:E37B", "--json"))
    assert recs[0]["module"] == "1601" and recs[0]["status"] == "ok" and recs[0]["data"] == "03"


def test_did_lookup_by_hex_and_text(p4):
    assert "epb_state" in p4("did", "E37B")
    assert "vehicle_speed" in p4("did", "speed")
    assert json.loads(p4("did", "E37B", "--json"))["signals"][0]["id"] == "epb_state"


def test_scan_dids_file(p4, root, sim):
    p = root / "dids.txt"
    p.write_text("# candidates\nE37A E37B\n2B15,2B20\n")
    p4("scan", "1601", "--dids-file", str(p), "--timeout", "0.05")
    assert [r["did"] for r in scan_records(root, "1601")] == ["E37A", "E37B", "2B15", "2B20"]


def test_scan_names_flag(p4, sim):
    out = p4("scan", "1001", "--ranges", "DD0A", "--names")
    assert "power mode" in out


def test_known_and_strings_names_flag(p4, root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "DD0A", "status": "ok", "data": "0d"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "F181", "status": "ok",
                                                               "data": b"P3145678".hex()})
    assert "power mode" in p4("known", "1601", "--list", "--names")
    assert "P3145678  [application software ID]" in p4("strings", "1601", "--names")


def test_json_outputs_smoke(p4, root, sim):
    p4("scan", "1601", "--ranges", "E37B", "--timeout", "0.05")
    known = json.loads(p4("known", "1601", "--json"))
    assert known["1601"]["ok"][0]["did"] == "E37B"
    assert len(json.loads(p4("signals", "--json"))) > 90
    whois = json.loads(p4("whois", "1601", "--json"))
    assert whois["module"] == "1601" and whois["dtc"]["stored"]["count"] == 1
    assert json.loads(p4("read", "1601:E37B", "--json"))[0]["data"] == "03"


# -- runs / tree / doctor / export / report ----------------------------------
def _populate_day(root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"),
                       {"v": 2, "tool": "x", "run": "2026-11-12T10:00:00+01:00", "usage_mode": "0d"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37A", "status": "nrc", "code": "31"})
    store.append_jsonl(store.scan_path(0x1A01, "2026-11-12"), {"tgt": "1A01", "did": "42F2", "status": "ok", "data": "42"})
    store.append_jsonl(os.path.join(store.run_dir("2026-11-12"), "dtc-1601.jsonl"),
                       {"t": "2026-11-12T10:00:00+01:00", "kind": "stored", "status": "ok", "raw": "5902ffd1234508"})
    store.append_jsonl(os.path.join(store.run_dir("2026-11-12"), "marks.jsonl"),
                       {"t": "2026-11-12T10:05:00+01:00", "mark": "left front door"})
    with open(os.path.join(store.run_dir("2026-11-12"), "watch-1.log"), "w") as f:
        f.write("2026-11-12T10:05:00 1601:E37B CHANGE 03 -> 05\n")


def test_runs_lists_a_day(p4, root):
    _populate_day(root)
    out = p4("runs")
    assert "2026-11-12" in out and "scan  2" in out and "marks yes" in out


def test_tree_shows_answered_blocks(p4, root):
    _populate_day(root)
    out = p4("tree", "--module", "1601")
    assert "1601" in out and "1 ok" in out and "2 tried" in out


def test_doctor_offline_checks_the_project(p4, root):
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n")
    out = p4("doctor", "--offline")
    assert "OK" in out and "hazards" in out and "signals decode" in out
    assert "dtc failure types" in out and "112 described" in out


def test_export_json_and_csv_mask_identifiers(p4, root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"),
                       {"tgt": "1601", "did": "F190", "status": "ok", "data": "41" * 17})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    doc = json.loads(p4("export", "--module", "1601"))
    assert doc["export_schema"] == 1 and doc["release"] is None and "commit" in doc
    f190 = next(r for r in doc["rows"] if r["did"] == "F190")
    assert f190["data"] == "00" * 17
    csv_text = p4("export", "--module", "1601", "--format", "csv")
    assert csv_text.splitlines()[0] == "module,did,status,length_bytes,data,nrc,name,signals,why" and "F190" in csv_text


def test_export_release_from_stored_d0d0_and_no_data(p4, root):
    release = "4.2.11".ljust(30).encode().hex().encode().hex()  # ASCII-hex text, as 1001 sends it
    store.append_jsonl(store.scan_path(0x1001, "2026-11-12"), {"tgt": "1001", "did": "D0D0", "status": "ok", "data": release,
                                                              "t": "2026-11-12T09:00:00+00:00"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "F190", "status": "ok", "data": "41" * 17})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37C", "status": "nrc", "code": "31"})
    doc = json.loads(p4("export", "--module", "1601"))
    assert doc["release"] == "4.2.11" and doc["release_read_on"] == "2026-11"
    bare = json.loads(p4("export", "--module", "1601", "--no-data"))
    assert not [r for r in bare["rows"] if "data" in r]
    row = next(r for r in bare["rows"] if r["did"] == "E37B")
    assert row["length_bytes"] == 1
    csv_rows = p4("export", "--module", "1601", "--format", "csv", "--no-data").splitlines()
    assert any(line.startswith("1601,E37B,ok,1,,") for line in csv_rows)
    assert any(line.startswith("1601,F190,ok,17,,") for line in csv_rows)  # masked DID: no value at all
    # a later update: the latest stored read wins
    newer = "4.3.0".ljust(30).encode().hex().encode().hex()
    store.append_jsonl(store.scan_path(0x1001, "2026-11-23"), {"tgt": "1001", "did": "D0D0", "status": "ok", "data": newer,
                                                              "t": "2026-11-23T10:00:00+00:00"})
    assert json.loads(p4("export", "--module", "1601"))["release"] == "4.3.0"


@pytest.mark.parametrize("rec", [
    {"status": "nrc", "code": "31"},
    {"status": "ok", "data": "ZZ"},
    {"status": "ok", "data": "4.2.11".encode().hex()},  # single-encoded: not how 1001 sends it
    {"status": "ok", "data": "abc".encode().hex().encode().hex()},
    {"status": "ok", "data": None},
])
def test_export_release_is_null_for_unusable_d0d0(p4, root, rec):
    store.append_jsonl(store.scan_path(0x1001, "2026-11-12"), dict({"tgt": "1001", "did": "D0D0"}, **rec))
    assert json.loads(p4("export", "--module", "1001"))["release"] is None


def test_report_summarises_a_day(p4, root):
    _populate_day(root)
    out = p4("report", "2026-11-12")
    assert "# Run 2026-11-12" in out and "| 1601 | 1 | 1 | 0 | 0 |" in out
    assert "left front door" in out and "watch-1.log: 1 changes" in out


# -- experimental multi-DID read ---------------------------------------------
def test_read_multi_splits_with_known_lengths(p4, root, sim):
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text(
        "module,did,status,length_bytes,nrc\n1601,E37B,ok,1,\n1601,2B15,ok,1,\n")
    out = p4("read", "1601:E37B,2B15", "--multi")
    assert "1601 E37B OK 03" in out and "1601 2B15 OK 00" in out


def test_read_multi_without_lengths_reports_raw(p4, sim):
    out = p4("read", "1601:E37B,2B15", "--multi")
    assert "no split" in out and "62e37b032b1500" in out


def test_read_multi_refuses_blocked_batch(p4, sim):
    with pytest.raises(SystemExit, match="refusing"):
        p4("read", "1301:EE13,EE12", "--multi")


# -- provenance, skip-silent, sweep log, doctor live -------------------------
def test_scan_header_records_provenance(p4, root, monkeypatch):
    monkeypatch.setenv("P4_COMMIT", "abc1234")
    p4("scan", "1601", "--ranges", "E37B", "--timeout", "0.05", "--skip-silent-after", "7")
    header = store.read_jsonl(store.scan_path(0x1601))[0]
    assert header["v"] == 2 and header["tool"] and header["commit"] == "abc1234"
    assert header["timeout"] == 0.05 and header["skip_silent_after"] == 7


def test_skip_silent_after_skips_recent_timeouts(p4, root, sim):
    import datetime
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    store.append_jsonl(store.scan_path(0x1601, "2026-11-13"),
                       {"t": now, "tgt": "1601", "did": "E37A", "status": "timeout"})
    p4("scan", "1601", "--ranges", "E37A", "--timeout", "0.05", "--skip-silent-after", "2")
    assert "22e37a" not in reads_seen(sim)


def test_sweep_writes_a_log(p4, root, sim):
    plan = write_plan(root, "slots:\n  - {module: '1601', ranges: 'E37B'}\n")
    p4("sweep", "--plan", plan, "--timeout", "0.05")
    log = next(root.glob("runs/*/sweep.log")).read_text()
    assert "scan 1601:E37B: start" in log and "1 new OK" in log


def test_doctor_with_the_simulated_gateway(p4, root, sim):
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n")
    out = p4("doctor")
    assert "OK" in out and "gateway" in out and "informational" in out


# -- broadcast addresses ---------------------------------------------------------
@pytest.mark.parametrize("argv", [
    ["scan", "1FFF", "--ranges", "E37A-E37C"], ["scan", "E400", "--ranges", "E37B"], ["watch", "1FFF:E37B", "--passes", "2", "--baseline", "0"],
    ["read", "1FFF:E37B"], ["identify", "1FFF"], ["dtc", "1FFF"], ["whois", "1FFF"], ["scan", "1FFF", "--ranges", "E37B", "--paced", "0"],
])
def test_no_command_sends_to_a_broadcast_address(p4, root, sim, argv):
    with pytest.raises(SystemExit, match="broadcast address"):
        p4(*argv)
    assert sim.seen == []  # refused before anything is sent


def test_discover_skips_broadcast_addresses(p4, root, sim):
    out = p4("discover", "--start", "1FFE", "--end", "2000", "--timeout", "0.05")
    assert [t for t, _ in sim.seen] and 0x1FFF not in [t for t, _ in sim.seen]
    assert "skipped 1 broadcast address" in out


def test_a_sweep_plan_naming_a_broadcast_address_is_refused_when_parsed(p4, root, sim, tmp_path):
    plan = tmp_path / "plan.yaml"
    plan.write_text("- {module: '1601', ranges: E37B}\n- {module: '1FFF', ranges: E37B}\n")
    with pytest.raises(SystemExit, match="broadcast address"):
        p4("sweep", "--plan", str(plan))
    assert sim.seen == [] and not list(root.glob("runs/*/sweep.progress.json"))  # before the first slot runs


@pytest.mark.parametrize("argv", [["watch", "1601:E37B", "1FFF:E37B", "--passes", "1", "--baseline", "0"], ["dtc", "1601", "1FFF"],
                                  ["identify", "1601", "1FFF"]])
def test_a_broadcast_address_after_a_real_module_is_refused_before_any_read(p4, root, sim, argv):
    with pytest.raises(SystemExit, match="broadcast address"):
        p4(*argv)
    assert sim.seen == [] and not list(root.glob("runs/*/watch-*.log"))


def test_strings_leaves_out_private_readings(root, capsys):
    tail = "123456"
    store.append_jsonl(store.scan_path(0x1A01, "2026-11-11"), {"tgt": "1A01", "did": "F114", "status": "ok", "data": ("PART " + tail + " END").encode().hex()})
    store.append_jsonl(store.scan_path(0x1A01, "2026-11-11"), {"tgt": "1A01", "did": "E003", "status": "ok", "data": b"BOOT v1.2.3".hex()})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-11"), {"tgt": "1601", "did": "EFE8", "status": "ok", "data": b"ABCDEFG text".hex()})
    main(["strings", "1A01", "1601"])
    out = capsys.readouterr().out
    assert "BOOT v1.2.3" in out and "F114" not in out and tail not in out and "EFE8" not in out
    main(["strings", "1A01", "--json"])
    assert tail not in capsys.readouterr().out


def test_export_writes_zeros_for_private_readings(p4, root):
    for tgt, did in ((0x1601, "EFE8"), (0x1A01, "F114"), (0x1A01, "281F"), (0x1011, "FD50"), (0x1635, "EFE8")):
        store.append_jsonl(store.scan_path(tgt, "2026-11-12"), {"tgt": "%04X" % tgt, "did": did, "status": "ok", "data": "4142" * 4})
    rows = {(r["module"], r["did"]): r for r in json.loads(p4("export"))["rows"] if "data" in r}
    for key in (("1601", "EFE8"), ("1A01", "F114"), ("1A01", "281F"), ("1011", "FD50")):
        assert rows[key]["data"] == "00" * 8 and rows[key]["length_bytes"] == 8
    assert rows[("1635", "EFE8")]["data"] == "4142" * 4  # the key is module and DID, not the DID on every module
    assert "4142" not in p4("export", "--module", "1601", "--format", "csv")


def test_no_offline_command_prints_a_constant_that_may_identify_a_unit(p4, root):
    """Every command that lists stored values, on values that read as text (the mask would leave them as they are)."""
    secret, new = b"LotAbcQwx".hex(), b"LotAbcQwy".hex()
    hidden = ["1001:C006", "1011:D03A", "1011:D907", "1011:FEA0", "1023:D995", "1301:D970", "1A01:C021"]
    for key in hidden + ["1601:D970"]:
        store.append_jsonl(store.scan_path(int(key[:4], 16), "2026-11-12"), {"tgt": key[:4], "did": key[5:], "status": "ok", "data": secret})
    day = root / "runs" / "2026-11-12"
    for name, value in (("a", secret), ("b", new), ("c", secret)):
        (day / ("snap-%s.json" % name)).write_text(json.dumps({"values": {k: value for k in hidden}}))
    (day / "watch-x.log").write_text("".join("2026-11-12T10:00:0%d+00:00 %s CHANGE %s -> %s  [LotAbcQwx]\n" % (i, k, secret, new) for i, k in enumerate(hidden)))
    (day / "marks.jsonl").write_text(json.dumps({"t": "2026-11-12T10:00:03+00:00", "mark": "step"}) + "\n")
    mods = sorted({k[:4] for k in hidden})
    out = [p4("export"), p4("export", "--format", "csv"), p4("known", *mods, "--list"), p4("known", *mods, "--json"), p4("strings", *mods),
           p4("diff", "a", "b"), p4("flips", "a", "b", "c"), p4("changes", "watch-x.log"), p4("correlate", "2026-11-12")]
    assert "1011:D907" in out[5] and "1011:D907" in out[7] and "1011:D907" in out[8]  # listed, without the value
    rest = json.loads(out[0])["rows"]
    assert [r["data"] for r in rest if r.get("data") and set(r["data"]) != {"0"}] == [secret] and p4("strings", "1601").count("LotAbcQwx") == 1
    for text in [json.dumps([r for r in rest if r["module"] != "1601"])] + [x for x in out[1:]]:
        text = "\n".join(line for line in text.splitlines() if not line.startswith("1601,"))
        assert not any(x in text for x in (secret, new, "LotAbcQw")), text[:300]

def test_identity_records_are_stored_with_a_stand_in_and_exported_with_zeros(p4, root, sim):
    serial, part = "deadbeef", "66080000" + "00412020"  # made up; split so no long digit run is tracked
    rec = "f1a0" + part + "f18c" + serial + "f1ae01" + part
    sim.set(0x1601, 0xED20, rec)
    sim.set(0x1601, 0xF13F, "01" + "31" * 12)
    assert serial not in p4("read", "1601:ED20") and "31" * 12 not in p4("read", "1601:F13F")
    p4("scan", "1601", "--ranges", "ED20,F13F")
    scans = store.load_scans(0x1601)
    stored = scans[0xED20]["data"]
    assert len(stored) == len(rec) and serial not in stored and stored[:24] == rec[:24] and stored[32:] == rec[32:]
    assert stored[24:32] != "00000000" and scans[0xF13F]["data"][:2] == "01" and "31" * 12 not in scans[0xF13F]["data"]
    assert (root / "local" / "privacy-key").exists()
    rows = {r["did"]: r for r in json.loads(p4("export", "--module", "1601"))["rows"]}
    assert rows["ED20"]["data"] == rec[:24] + "00000000" + rec[32:] and rows["F13F"]["data"] == "01" + "00" * 12
    # a scan file from before the stand-in (real value on disk) is exported with zeros too
    store.append_jsonl(store.scan_path(0x1635, "2026-11-12"), {"tgt": "1635", "did": "EDA0", "status": "ok", "data": rec})
    assert serial not in p4("export", "--module", "1635") and serial not in p4("export", "--module", "1635", "--format", "csv")


ID_SERIAL = "53" + "4e3432"  # "SN42": made up, printable on purpose
ID_REC = "f1a0" + "66080000" + "00412020" + "f18c" + ID_SERIAL + "f1ae00"
ID_LIST = b"1" + b"A1B2C3D4E5F6"  # an F13F answer that is all printable text (and not the usual count + entries)


def no_identifier(text):
    return ID_SERIAL not in text.lower() and "SN42" not in text and "A1B2C3D4E5F6" not in text and b"A1B2C3D4E5F6".hex() not in text


@pytest.fixture
def id_sim(sim):
    sim.set(0x1601, 0xED20, ID_REC)
    sim.set(0x1601, 0xEDA0, ID_REC)
    sim.set(0x1601, 0xF13F, ID_LIST.hex())
    return sim


def written(root):
    return "".join(p.read_text() for p in sorted(root.glob("runs/*/*")) if p.is_file())


def test_scan_snapshot_and_watch_never_store_the_embedded_identifiers(p4, root, id_sim):
    assert no_identifier(p4("scan", "1601", "--ranges", "ED20,EDA0,F13F"))
    assert no_identifier(p4("snapshot", "ids", "1601"))
    out = p4("watch", "1601:ED20,EDA0,F13F", "--passes", "1", "--baseline", "0", "--name", "ids", "--show-first")
    assert no_identifier(out) and ID_REC[:24] in out
    assert next(root.glob("runs/*/snap-ids.json")).exists() and next(root.glob("runs/*/watch-ids.log")).exists()
    text = written(root)
    assert no_identifier(text) and ID_REC[:24] in text  # the part-number field before the serial is kept
    scans = store.load_scans(0x1601)
    assert scans[0xED20]["data"] == scans[0xEDA0]["data"] != ID_REC and len(scans[0xF13F]["data"]) == 26


def test_read_prints_and_gives_no_embedded_identifier_or_its_text(p4, root, id_sim):
    assert no_identifier(p4("read", "1601:ED20,EDA0,F13F"))
    doc = p4("read", "1601:ED20,F13F", "--json")
    assert no_identifier(doc) and '"text": ""' in doc
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1601,ED20,ok,%d,\n1601,F13F,ok,13,\n" % (len(ID_REC) // 2))
    for out in (p4("read", "1601:ED20,F13F", "--multi"), p4("read", "1601:ED20,F13F", "--multi", "--json")):
        assert no_identifier(out) and ID_REC[:24] in out and "raw" not in out  # split and masked, not the raw answer
    assert no_identifier(written(root))


def test_identify_and_whois_never_store_or_print_embedded_identifiers(p4, root, id_sim, monkeypatch):
    from p4doip import cli
    monkeypatch.setattr(cli, "IDENTITY_DIDS", [0xED20, 0xF13F, 0xF18C])
    id_sim.set(0x1601, 0xF18C, ID_SERIAL)
    assert no_identifier(p4("identify", "1601"))
    saved = json.loads(next(root.glob("runs/*/identify-1601.json")).read_text())
    assert saved["F18C"] == "00000000" and len(saved["F13F"]) == 26 and no_identifier(json.dumps(saved))
    assert saved["ED20"][:24] == ID_REC[:24] and saved["ED20"][24:32] not in (ID_SERIAL, "00000000")
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1601,F18C,ok,4,\n")
    for out in (p4("whois", "1601"), p4("whois", "1601", "--json")):
        assert no_identifier(out) and ID_REC[:24] in out and "00000000" in out
    assert no_identifier(written(root))


def test_doctor_reports_the_privacy_key(p4, root, capsys):
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n")
    out = p4("doctor", "--offline")
    line = next(x for x in out.splitlines() if "privacy key readable" in x)
    key = (root / "local" / "privacy-key").read_text().strip()
    assert "OK" in line and key not in out
    (root / "local" / "privacy-key").write_text("damaged\n")
    from p4doip import privacy
    privacy._keys.clear()
    try:
        out = p4("doctor", "--offline")
    except SystemExit:
        out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if "privacy key readable" in x)
    assert line.startswith("FAIL") and "privacy-key" in line and (root / "local" / "privacy-key").read_text() == "damaged\n"


def test_known_list_and_json_hide_private_readings(p4, root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "EFE8", "status": "ok", "data": "4142" * 4})
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    out = p4("known", "1601", "--list")
    assert "EFE8 (private, 8 bytes)" in out and "4142" not in out and "E37B 03" in out
    ok = {r["did"]: r["data"] for r in json.loads(p4("known", "1601", "--json"))["1601"]["ok"]}
    assert ok == {"EFE8": "00" * 8, "E37B": "03"}


def test_read_prints_no_text_for_a_private_reading(p4, sim):
    sim.set(0x1601, 0xF802, b"ABCDEFGH123456789".hex())
    sim.set(0x1601, 0xE001, b"BOOT v1.2.3".hex())
    out = p4("read", "1601:F802,E001")
    assert "BOOT v1.2.3" in out and "ABCDEFGH" not in out
    assert "ABCDEFGH" not in p4("read", "1601:F802", "--json")


def test_read_multi_prints_no_text_for_a_private_reading(p4, root, sim):
    sim.set(0x1601, 0xF802, b"ABCDEFGH123456789".hex())
    sim.set(0x1601, 0xE001, b"BOOT v1.2.3".hex())
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1601,F802,ok,17,\n1601,E001,ok,11,\n")
    out = p4("read", "1601:F802,E001", "--multi")
    assert "BOOT v1.2.3" in out and "ABCDEFGH" not in out
    assert "ABCDEFGH" not in p4("read", "1601:F802,E001", "--multi", "--json")


def test_unsplit_multi_read_withholds_a_reply_that_holds_identifier_dids(p4, root, id_sim):
    out = p4("read", "1601:ED20,F13F", "--multi")  # no did-map.csv: the reply cannot be split
    assert no_identifier(out) and "raw not shown" in out
    doc = json.loads(p4("read", "1601:ED20,F13F", "--multi", "--json"))
    assert no_identifier(json.dumps(doc)) and "raw" not in doc[0] and doc[0]["raw_len"] > 0
    assert no_identifier(written(root))
    assert "62e37b" in p4("read", "1601:E37B,2B15", "--multi")  # a reply without identifier DIDs is still shown


def test_known_and_strings_hide_identifiers_kept_in_older_runs(p4, root):
    old = store.scan_path(0x1601, "2026-11-12")  # a scan file from before the stand-ins: real values on disk
    for did, data in (("ED20", ID_REC), ("F13F", ID_LIST.hex()), ("F18C", ID_SERIAL), ("E003", b"BOOT v1.2.3".hex())):
        store.append_jsonl(old, {"tgt": "1601", "did": did, "status": "ok", "data": data})
    store.append_jsonl(old, {"tgt": "1601", "did": "F190", "status": "ok", "data": None})  # a record with no value
    listed = p4("known", "1601", "--list")
    assert no_identifier(listed) and ID_REC[:24] in listed
    assert no_identifier(p4("known", "1601", "--json"))
    strings = p4("strings", "1601")
    assert no_identifier(strings) and "BOOT v1.2.3" in strings


def test_import_legacy_masks_identifiers(p4, root):
    reads = root / "local" / "reads"
    reads.mkdir(parents=True)
    reads.joinpath("x-sweep.txt").write_text(
        "1601 ED20 OK %s\n1601 F13F OK %s\n1601 F18C OK %s\n1601 2B24 OK 00010000\n1201 FEFF OK %s\n"
        % (ID_REC, ID_LIST.hex(), ID_SERIAL, ID_LIST.hex()))
    p4("import-legacy")
    assert no_identifier(written(root))
    scans = store.load_scans(0x1601)
    assert scans[0xF18C]["data"] == "00000000" and scans[0x2B24]["data"] == "00010000"
    assert scans[0xED20]["data"][:24] == ID_REC[:24] and len(scans[0xED20]["data"]) == len(ID_REC)


def test_a_multi_reply_that_overruns_the_known_lengths_is_withheld(p4, root, id_sim):
    (root / "docs").mkdir()
    short = len(ID_REC) // 2 - 4  # the map says ED20 is shorter than it is: the split would not end at the reply's end
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1601,E37B,ok,1,\n1601,ED20,ok,%d,\n" % short)
    out = p4("read", "1601:E37B,ED20", "--multi")  # ED20 last: every header matches, only the reply's end does not
    assert no_identifier(out) and "raw not shown" in out


def test_unsplit_multi_read_withholds_a_masked_did_too(p4, root, id_sim):
    id_sim.set(0x1601, 0xF18C, ID_SERIAL)
    out = p4("read", "1601:F18C,E37B", "--multi")
    assert no_identifier(out) and "raw not shown" in out


# -- pairtest: a single read to each of two modules at the same time, checked against the same reads alone ---------
PAIR = ("1601:E37B,1234", "1635:4801,1234")


def pairtest_record(root):
    return [json.loads(ln) for ln in next(root.glob("runs/*/pairtest-1601-1635.jsonl")).read_text().splitlines()][-1]


def test_pairtest_measures_pairs_against_the_same_reads_alone(p4, sim, root):
    for tgt, did in ((0x1601, 0xE37B), (0x1601, 0x1234), (0x1635, 0x4801), (0x1635, 0x1234)):
        sim.delay[(tgt, did)] = 0.3 if tgt == 0x1601 else 0.15  # both modules work at the same time in the simulator
    out = p4("pairtest", *PAIR, "--rounds", "2")
    assert "every pair answered as the single reads did" in out
    rec = pairtest_record(root)
    assert [(k["kind"], k["pairs"], k["ok"], k["moved"]) for k in rec["kinds"]] == [
        ("both answer", 2, 2, 0), ("both refused", 2, 2, 0), ("1601 answers", 2, 2, 0), ("1635 answers", 2, 2, 0)]
    assert all(k["pair_max_ms"] >= k["pair_ms"] >= 295 and k["alone_max_ms"] >= k["alone_ms"] >= 445 and k["gain"] > 1.1 for k in rec["kinds"]) and rec["stopped"] is None and rec["fatal"] is None
    # a round: two reads alone, then the same two as a pair, for each kind; the next round asks the other module first
    first = [("1601", ["E37B"]), ("1635", ["4801"])]
    assert reads_sent(sim)[:4] == first * 2 and reads_sent(sim)[16:20] == first[::-1] * 2
    assert len(reads_sent(sim)) == 2 * 4 * 4 + 2 and all(len(dids) == 1 for _, dids in reads_sent(sim))


def pair_answers(monkeypatch, change):
    """What read_each returns, changed by the test."""
    real = DoIP.read_each

    def read_each(self, reads, timeout=1.0):
        got = real(self, reads, timeout)
        change(got)
        return got
    monkeypatch.setattr(DoIP, "read_each", read_each)


@pytest.mark.parametrize("result, says", [
    (Result("ok", data=bytes.fromhex("62480177a8")), "in a pair: 1635:4801 OK 77a8; alone just before: 1635:4801 OK 77a7; alone just after: 1635:4801 OK 77a7"),
    (Result("ok", data=bytes.fromhex("62480177")), "in a pair: 1635:4801 OK 77; alone just before: 1635:4801 OK 77a7"),
    (Result("nrc", code=0x31), "in a pair: 1635:4801 NRC 31; alone just before: 1635:4801 OK 77a7"),
    (Result("timeout"), "in a pair: 1635:4801 no response; alone just before: 1635:4801 OK 77a7"),
])
def test_pairtest_stops_at_the_first_answer_that_is_not_the_one_alone(p4, sim, root, monkeypatch, result, says):
    pair_answers(monkeypatch, lambda got: got.update({0x1635: (result, 0.01)}))
    with pytest.raises(SystemExit) as e:
        p4("pairtest", *PAIR)
    rec = pairtest_record(root)
    assert e.value.code == 1 and rec["stopped"] == says and rec["fatal"] is None
    assert rec["kinds"][0]["pairs"] == 1 and rec["kinds"][0]["ok"] == 0 and rec["kinds"][1]["pairs"] == 0


def test_pairtest_stops_when_a_refused_did_is_answered_in_a_pair(p4, sim, root, monkeypatch):
    def change(got):
        if got[0x1601][0].status == "nrc":
            got[0x1601] = (Result("ok", data=bytes.fromhex("62123400")), 0.01)
    pair_answers(monkeypatch, change)
    with pytest.raises(SystemExit):
        p4("pairtest", *PAIR)
    assert pairtest_record(root)["stopped"] == "in a pair: 1601:1234 OK 00; alone just before: 1601:1234 NRC 31"


def test_pairtest_stops_when_a_refusal_has_another_code_in_a_pair(p4, sim, root, monkeypatch):
    pair_answers(monkeypatch, lambda got: got.update({0x1635: (Result("nrc", code=0x21), 0.01)}) if got[0x1635][0].status == "nrc" else None)
    with pytest.raises(SystemExit):
        p4("pairtest", *PAIR)
    assert pairtest_record(root)["stopped"] == "in a pair: 1635:1234 NRC 21; alone just before: 1635:1234 NRC 31"


def test_pairtest_takes_a_value_that_changed_before_the_pair_as_right(p4, sim, root):
    sim.script[(0x1635, 0x4801)] = ["0001", "0002"]  # alone, then 0002 in the pair and ever after
    assert "every pair answered as the single reads did" in p4("pairtest", *PAIR, "--rounds", "1")
    assert [(k["ok"], k["moved"]) for k in pairtest_record(root)["kinds"]] == [(1, 0)] * 4


def test_pairtest_does_not_count_a_changing_value_as_right(p4, sim, root):
    sim.script[(0x1635, 0x4801)] = ["0001", "0002", "0003", "0004"]  # the first pair cannot be checked, the last one can
    assert "every pair that could be checked answered as the single reads did; in 1 a value was changing" in p4("pairtest", *PAIR, "--rounds", "1")
    assert [(k["ok"], k["moved"]) for k in pairtest_record(root)["kinds"]] == [(0, 1), (1, 0), (1, 0), (1, 0)]


def test_pairtest_does_not_pass_when_a_value_could_never_be_checked(p4, sim, root):
    sim.script[(0x1635, 0x4801)] = ["%04x" % n for n in range(40)]
    with pytest.raises(SystemExit):
        p4("pairtest", *PAIR, "--rounds", "1")
    assert pairtest_record(root)["stopped"] == "1635:4801 was changing in every pair, so its value could not be checked"


def test_pairtest_a_reread_of_another_length_is_not_a_changing_value(p4, sim, root):
    sim.script[(0x1635, 0x4801)] = ["77a7", "77a8", "77"]
    with pytest.raises(SystemExit):
        p4("pairtest", *PAIR)
    assert "alone just after: 1635:4801 OK 77" in pairtest_record(root)["stopped"]


def test_pairtest_shows_one_slow_pair_the_median_would_hide(p4, sim, root, monkeypatch):
    seen = [0]

    def change(got):
        seen[0] += 1
        if seen[0] == 1:
            got[0x1635] = (got[0x1635][0], 4.0)
    pair_answers(monkeypatch, change)
    assert "4000.0" in p4("pairtest", *PAIR, "--rounds", "3")
    kind = pairtest_record(root)["kinds"][0]
    assert kind["pair_max_ms"] == 4000 and kind["pair_ms"] < 2000


def test_pairtest_a_reread_that_fails_is_not_a_changing_value(p4, sim, root, monkeypatch):
    def change(got):
        got[0x1635] = (Result("ok", data=bytes.fromhex("62480177a8")), 0.01)
        sim.nrc_script[(0x1635, 0x4801)] = [0x22]
    pair_answers(monkeypatch, change)
    with pytest.raises(SystemExit):
        p4("pairtest", *PAIR)
    assert pairtest_record(root)["stopped"].endswith("alone just after: 1635:4801 NRC 22")


def test_pairtest_keeps_what_a_pair_showed_when_the_connection_goes_next(p4, sim, root, monkeypatch):
    def change(got):
        got[0x1601] = (Result("ok", data=bytes.fromhex("62e37b04")), 0.01)
        got[0x1635] = (Result("ok", data=bytes.fromhex("62480177a8")), 0.01)
        sim.drop_after = 0
    pair_answers(monkeypatch, change)
    with pytest.raises(SystemExit, match="dropped the connection at a single read after a pair"):
        p4("pairtest", *PAIR)
    said = pairtest_record(root)["stopped"]
    assert "1601:E37B OK 04" in said and "1635:4801 OK 77a8" in said and "connection lost at a single read after a pair" in said


@pytest.mark.parametrize("tgt, key", [(0x1601, 0xE37B), (0x1635, 0x4801)])
def test_pairtest_checks_both_modules_after_a_clean_run(p4, sim, root, monkeypatch, tgt, key):
    seen = [0]

    def change(got):
        seen[0] += 1
        if seen[0] == 4:
            sim.nrc_script[(tgt, key)] = [0x22]  # refused once at the closing read; TesterPresent answers, so not fatal
    pair_answers(monkeypatch, change)
    with pytest.raises(SystemExit):
        p4("pairtest", *PAIR, "--rounds", "1")
    rec = pairtest_record(root)
    assert rec["stopped"] == "alone at the end: %04X:%04X NRC 22" % (tgt, key) and rec["fatal"] is None


def test_pairtest_names_both_modules_when_both_are_silent(p4, sim, root, monkeypatch):
    def change(got):
        sim.silent.update({0x1601, 0x1635})
        got.update({t: (Result("timeout"), 1.0) for t in got})
    pair_answers(monkeypatch, change)
    with pytest.raises(SystemExit, match="1601 answers neither.*1635 answers neither"):
        p4("pairtest", *PAIR)


def test_pairtest_writes_its_record_when_docker_stops_it(p4, sim, root, monkeypatch):
    was = signal.getsignal(signal.SIGTERM)
    pair_answers(monkeypatch, lambda got: os.kill(os.getpid(), signal.SIGTERM))
    with pytest.raises(KeyboardInterrupt):
        p4("pairtest", *PAIR)
    assert pairtest_record(root)["stopped"].startswith("interrupted at a pair") and signal.getsignal(signal.SIGTERM) is was


def test_pairtest_says_when_a_module_is_silent_afterwards(p4, sim, root, monkeypatch):
    def change(got):
        sim.silent.add(0x1635)
        got[0x1635] = (Result("timeout"), 1.0)
    pair_answers(monkeypatch, change)
    with pytest.raises(SystemExit, match="1635 answers neither a read nor TesterPresent"):
        p4("pairtest", *PAIR)
    rec = pairtest_record(root)
    assert rec["fatal"] and "in a pair: 1635:4801 no response" in rec["stopped"] and "alone at the end: 1635:4801 no response" in rec["stopped"]


def test_pairtest_records_a_lost_connection_and_an_interruption(p4, sim, root, monkeypatch):
    sim.drop_after = 2  # both single reads, then the gateway closes at the pair
    with pytest.raises(SystemExit, match="the gateway dropped the connection"):
        p4("pairtest", *PAIR)
    rec = pairtest_record(root)
    assert rec["stopped"] == "connection lost at a pair (both answer, 1601 asked first)" and (rec["kinds"][0]["pairs"], rec["kinds"][0]["ok"]) == (1, 0)

    def stop(got):
        raise KeyboardInterrupt
    pair_answers(monkeypatch, stop)
    with pytest.raises(KeyboardInterrupt):
        p4("pairtest", *PAIR)
    assert pairtest_record(root)["stopped"] == "interrupted at a pair (both answer, 1601 asked first)"


@pytest.mark.parametrize("argv, why", [
    ((PAIR[0], "1635:4801"), "give MODULE:ANSWERS,REFUSED"),
    ((PAIR[0], "1601:2B15,1234"), "two different modules"),
    ((PAIR[0], "1635:4801,4801"), "two different DIDs"),
    ((PAIR[0], "1635:4801,F18C"), "identifier or is private"),
    ((PAIR[0], "1635:4801,ED20"), "identifier or is private"),
    (("1601:E37B,F802", PAIR[1]), "identifier or is private"),
    ((PAIR[0], "1251:F186,D110"), "two different DIDs"),  # caution, also with --allow-caution
    ((PAIR[0], "1301:EE12,EE13"), "two different DIDs"),  # blocked
    ((PAIR[0], "1FFF:E37B,1234"), "broadcast"),
    ((*PAIR, "--rounds", "0"), "--rounds"),
])
def test_pairtest_refuses_settings_that_make_no_test(p4, sim, argv, why):
    with pytest.raises(SystemExit, match=why):
        p4("--allow-caution", "pairtest", *argv)
    assert sim.seen == []


def test_pairtest_stops_when_the_did_that_should_be_refused_answers_alone(p4, sim, root):
    with pytest.raises(SystemExit):
        p4("pairtest", "1601:E37B,2B15", PAIR[1])
    assert pairtest_record(root)["stopped"] == "alone before a pair: 1601:2B15 OK 00"


def test_pairtest_stops_when_the_did_that_should_answer_is_refused_alone(p4, sim, root):
    with pytest.raises(SystemExit):
        p4("pairtest", "1601:1235,1234", PAIR[1])
    assert pairtest_record(root)["stopped"] == "alone before a pair: 1601:1235 NRC 31; alone at the end: 1601:1235 NRC 31"


def test_pairtest_does_not_take_a_busy_module_for_one_that_refuses(p4, sim, root):
    sim.nrc_script[(0x1635, 0x1234)] = [0x21]
    with pytest.raises(SystemExit):
        p4("pairtest", *PAIR)
    assert pairtest_record(root)["stopped"] == "alone before a pair: 1635:1234 NRC 21"


# -- private readings stay off the screen -----------------------------------------------------------------
def test_read_and_scan_do_not_show_private_values(p4, sim, root):
    sim.script[(0x1A01, 0xF114)] = ["a1b2c3d4"]
    out = p4("read", "1A01:F114,42F2")
    assert "a1b2c3d4" not in out and "1A01 F114 OK [private, 4 bytes]" in out and "1A01 42F2 OK 42" in out
    out = p4("read", "1A01:F114", "--json")
    assert "a1b2c3d4" not in out and '"data": "00000000"' in out and '"private": true' in out
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1A01,F114,ok,4,\n1A01,42F2,ok,%d,\n"
                                               % len(sim.modules[0x1A01][0x42F2]))
    out = p4("read", "1A01:F114,42F2", "--multi")
    assert "a1b2c3d4" not in out and "1A01 42F2 OK 42" in out
    out = p4("read", "1A01:F114,42F2", "--multi", "--json")
    assert "a1b2c3d4" not in out
    out = p4("scan", "1A01", "--ranges", "F114", *PACED)
    assert "a1b2c3d4" not in out and "1A01 F114 OK [private, 4 bytes]" in out
    for path in root.glob("runs/*/scan-1A01.jsonl"):
        path.unlink()
    out = p4("scan", "1A01", "--ranges", "F114")
    assert "a1b2c3d4" not in out and "1A01 F114 OK [private, 4 bytes]" in out
    assert "a1b2c3d4" in next(root.glob("runs/*/scan-1A01.jsonl")).read_text()  # runs/ keeps it as before


def test_watch_does_not_show_private_values(p4, sim, root):
    sim.script[(0x1A01, 0xF114)] = ["a1b2c3d4", "a1b2c3d5", "a1b2c3d6"]
    out = p4("watch", "1A01:F114", "--passes", "3", "--name", "t", "--baseline", "0", "--show-first")
    assert "a1b2c3" not in out and "1A01:F114 CHANGE [private] -> [private]" in out and "1A01:F114 [private]" in out
    assert "1A01:F114 CHANGE a1b2c3d4 -> a1b2c3d5" in next(root.glob("runs/*/watch-t.log")).read_text()


def test_snapshot_keeps_an_earlier_one_of_the_same_name(p4, root):
    store.append_jsonl(store.scan_path(0x1601, "2026-11-12"), {"tgt": "1601", "did": "E37B", "status": "ok", "data": "03"})
    taken = []
    for _ in range(3):
        p4("snapshot", "same", "1601")
        newest, = root.glob("runs/*/snap-same.json")
        newest.write_text(newest.read_text() + " " * len(taken))  # tells them apart
        taken.append(newest.read_text())
    got = {p.name: p.read_text() for p in root.glob("runs/*/snap-*.json")}
    assert got == dict(zip(["snap-same.1.json", "snap-same.2.json", "snap-same.json"], taken))


def test_didmap_takes_the_extended_session_scans(p4, root):
    def put(name, tgt, did, **rec):
        d = root / "runs" / "2026-11-12"
        d.mkdir(parents=True, exist_ok=True)
        store.append_jsonl(str(d / ("%s-%s.jsonl" % (name, tgt))), {"tgt": tgt, "did": did, **rec})
    for did, code in (("D901", "31"), ("D902", "31"), ("D903", "31"), ("D906", "22")):
        put("scan", "1212", did, status="nrc", code=code)
    put("scan", "1212", "D900", status="ok", data="aa")
    put("ext", "1212", "D900", status="ok", data="aa")    # answers in both: the default row says it
    put("ext", "1212", "D901", status="ok", data="bbcc")  # only there
    put("ext", "1212", "D901", status="timeout")          # a later silence does not undo the answer
    put("ext", "1212", "D902", status="nrc", code="33")   # exists, wants security access
    put("ext", "1212", "D903", status="nrc", code="31")
    put("ext", "1212", "D904", status="ok", data="dd")    # never asked in the default session: no claim
    put("ext", "1212", "D906", status="nrc", code="33")   # not 31 in the default session
    p4("didmap")
    lines = (root / "docs" / "did-map.csv").read_text().splitlines()
    assert lines[1:] == ["1212,D900,ok,1,,default", "1212,D901,ok,2,,extended", "1212,D902,nrc,,33,extended",
                         "1212,D906,nrc,,22,default"]
    assert (root / "docs" / "coverage.csv").read_text().splitlines()[1] == "1212,5,1,1"  # the default session only
    from p4doip.cli import load_didmap
    assert load_didmap() == {"1212": [("D900", "ok", 1), ("D906", "nrc", 0)]}


# -- replies of which only some bytes are private ------------------------------------------------------------
PART_ID, PART_ID2 = b"0a1b2c3d-1111-4222-8333-44445555aaaa", b"9f8e7d6c-1111-4222-8333-44445555bbbb"  # made up
PART_NUMBERS = b"\x5a\x5b\x5c\x5d"
PART_CAMERA = (PART_NUMBERS + b"CAM0000610000000" + PART_NUMBERS + b"194OF" + PART_NUMBERS + b"\x5a\x5b\x5c" + b"OX03C10".ljust(32, b"x")
               + PART_NUMBERS * 45)
PART_KEYS = {"1011:FD4A": PART_ID + b"PACKAGE_A", "1001:D904": PART_ID + b"state1", "1001:D901": PART_ID + bytes(24) + PART_ID2 + b"tail", "1015:E30D": PART_CAMERA}


def no_part(text):
    low = text.lower()
    return not any(x in low for x in ("0a1b2c3d", "9f8e7d6c", b"0a1b2c3d".hex(), b"9f8e7d6c".hex(), "5a5b5c5d", "z[\\]"))


def test_partly_private_replies_are_hidden_when_read_and_saved(p4, root, sim):
    assert len(PART_CAMERA) == 248
    for key, raw in PART_KEYS.items():
        sim.modules.setdefault(int(key[:4], 16), {})[int(key[5:], 16)] = raw
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1001,D901,ok,%d,\n1001,D904,ok,%d,\n"
                                               % (len(PART_KEYS["1001:D901"]), len(PART_KEYS["1001:D904"])))
    out = [p4("read", "1011:FD4A"), p4("read", "1015:E30D"), p4("read", "1001:D901,D904", "--multi"), p4("read", "1001:D901,D904", "--multi", "--json"),
           p4("read", "1011:FD4A", "--json"), p4("watch", "1001:D901,D904", "--passes", "2", "--name", "w", "--baseline", "0", "--show-first")]
    for key in PART_KEYS:
        out.append(p4("scan", key[:4], "--ranges", key[5:]))
    out += [p4("scan", "1011", "--ranges", "FD4A", "--rescan", *PACED), p4("snapshot", "s", "1001", "1011", "1015")]
    assert all(no_part(x) for x in out), [x[:200] for x in out if not no_part(x)]
    zeros = "00" * 36 + b"PACKAGE_A".hex()  # on screen and in JSON: zeros, not the stand-ins that are saved
    assert zeros in out[0] and zeros in out[4] and b"OX03C10".hex() in out[1]
    assert all("00" * 36 + b"state1".hex() in x for x in (out[2], out[3], out[5]))
    assert out[3].count('"partly_private": true') == 2 and '"partly_private": true' in out[4]
    saved = written(root)
    assert no_part(saved) and b"PACKAGE_A".hex() in saved and b"OX03C10".hex() in saved and b"tail".hex() in saved


def test_partly_private_replies_of_older_runs_are_hidden_everywhere(p4, root):
    """Runs from before hold the real bytes; no offline command gives them out, and the rest of the reply is still there."""
    day = root / "runs" / "2026-11-20"
    after = {k: v.replace(PART_ID, PART_ID2).replace(b"state1", b"state2").replace(b"PACKAGE_A", b"PACKAGE_B") for k, v in PART_KEYS.items()}
    after["1015:E30D"] = PART_CAMERA[:-1] + b"\x01"  # differs in a hidden byte only
    for key, raw in PART_KEYS.items():
        store.append_jsonl(store.scan_path(int(key[:4], 16), "2026-11-20"), {"t": "2026-11-20T09:00:00+00:00", "tgt": key[:4], "did": key[5:], "status": "ok", "data": raw.hex()})
    for name, values in (("a", PART_KEYS), ("b", after), ("c", PART_KEYS)):
        (day / ("snap-%s.json" % name)).write_text(json.dumps({"t": "2026-11-20T10:00:00+00:00", "values": {k: v.hex() for k, v in values.items()}}))
    lines = ["2026-11-20T10:00:00+00:00 connected: 4 reads per pass -> x"]
    lines += ["2026-11-20T10:00:01+00:00 %s %s" % (k, v.hex()) for k, v in PART_KEYS.items()]
    lines += ["2026-11-20T10:00:05+00:00 %s CHANGE %s -> %s  [x=%s]" % (k, v.hex(), after[k].hex(), PART_ID.decode()) for k, v in PART_KEYS.items()]
    (day / "watch-x.log").write_text("\n".join(lines) + "\n")
    (day / "marks.jsonl").write_text(json.dumps({"t": "2026-11-20T10:00:04+00:00", "mark": "step"}) + "\n")
    mods = ["1001", "1011", "1015"]
    out = {" ".join(a): p4(*a) + p4.err for a in (
        ("export",), ("export", "--format", "csv"), ("known", *mods, "--list"), ("known", *mods, "--json"), ("strings", *mods), ("strings", *mods, "--json"),
        ("diff", "a", "b"), ("diff", "a", "b", "--json"), ("flips", "a", "b", "c"), ("changes", "watch-x.log"), ("correlate", "2026-11-20"),
        ("events", "D904"), ("events", "D904", "--json"), ("events", "FD4A"), ("timein", "1001:D904", "--by", "1011:FD4A"),
        ("stepsize", "1001:D904", "--byte", "36"), ("crosscheck", "--date", "2026-11-20"))}
    for name, text in out.items():
        assert no_part(text), (name, text[:300])
    assert b"PACKAGE_A".hex() in out["export"] and "PACKAGE_A" in out["strings 1001 1011 1015"] and "OX03C10" in out["strings 1001 1011 1015"]
    assert b"state2".hex() in out["diff a b"] and "differ only in bytes that are hidden, and are not listed: 1001:D901 1015:E30D." in out["diff a b"] and "1 module: 1001" in out["events D904"]
    assert "1001:D904" in out["flips a b c"] and "flipped only in bytes that are hidden, and are not listed: 1001:D901 1015:E30D." in out["flips a b c"]
    assert "1011:FD4A: bytes 0-35" in p4("timein", "1001:D904", "--by", "1601:E36E,1011:FD4A") + p4.err
    assert "1001:D904: bytes 0-35 are private" in out["timein 1001:D904 --by 1011:FD4A"] and "1011:FD4A: bytes 0-35" in out["timein 1001:D904 --by 1011:FD4A"]
    from p4doip import analysis, crosscheck, sources
    with open(day / "watch-x.log") as f:
        assert all(no_part(c.old) and no_part(c.new) for c in analysis.did_changes(f, datetime.date(2026, 11, 20), "D904", "x"))
    assert all(no_part(v) for _, v in crosscheck.other_values(str(root), "2026-11-20")[0])
    want = SimpleNamespace(keys=set(PART_KEYS))
    for fn, name in ((sources.read_scan, "scan-1011.jsonl"), (sources.read_snapshot, "snap-a.json")):
        spans = fn(want, ("2026-11-20", str(day / name)))["spans"]
        assert spans and all(no_part(str(x)) for x in spans.values())
    from p4doip import loader
    runs = loader.Archive(str(root))
    got = [v for s in runs.snapshots() for v in s.values.values()] + [v for s in runs.scans() for rs in s.reads.values() for _, v in rs]
    got += [r.value for w in runs.watches() for r in w.readings()]
    assert len(got) == 12 + 4 + 8 and all(map(no_part, got)) and any(b"state2".hex() in v for v in got)
    assert all(no_part(p.read_bytes().decode("latin-1")) for p in (root / "local").rglob("*") if p.is_file())  # the index too


def test_diff_names_what_differs_in_hidden_bytes_only(p4, root):
    day = root / "runs" / "2026-11-20"
    day.mkdir(parents=True)
    for name, ident in (("a", PART_ID), ("b", PART_ID2)):
        (day / ("snap-%s.json" % name)).write_text(json.dumps({"t": "x", "values": {"1011:FD4A": (ident + b"same").hex()}}))
    out = p4("diff", "a", "b")
    err = p4.err
    assert "0 changed" in out and "1 differ only in bytes that are hidden" in err + out and "1011:FD4A" in err + out and no_part(err + out)


def test_flips_names_what_flips_in_hidden_bytes_only(p4, root):
    day = root / "runs" / "2026-11-20"
    day.mkdir(parents=True)
    for name, ident, rest in (("a", PART_ID, b"1"), ("b", PART_ID2, b"2"), ("c", PART_ID, b"1")):
        (day / ("snap-%s.json" % name)).write_text(json.dumps({"t": "x", "values": {
            "1011:FD4A": (ident + b"same").hex(), "1001:D904": (PART_ID + rest).hex(), "1011:FD4D": (PART_ID + b"same").hex()}}))
    out = p4("flips", "a", "b", "c")
    assert "1 flipped over 3 snapshots" in out and "1001:D904" in out and "1011" not in out
    assert "1 flipped only in bytes that are hidden, and are not listed: 1011:FD4A." in p4.err and no_part(out + p4.err)


@pytest.mark.parametrize("argv,keys", [
    (["timein", "1001:D904", "--by", "1601:E36E,1011:FD4A"], ["1001:D904", "1011:FD4A"]),
    (["watch", "1001:D901,d904"], ["1001:D901", "1001:D904"]),
    (["events", "FD4A"], ["1011:FD4A"]), (["events", "fd4a", "--module", "1011"], ["1011:FD4A"]), (["events", "0xFD4A", "--module=1601,1011"], ["1011:FD4A"]),
    (["events", "E30F", "--module", "1601"], []),        # the gear direction
    (["events", "E30F", "--date", "2026-11-20"], ["1015:E30F"]),
    (["events", "FD4A", "--window", "1800"], ["1011:FD4A"]), (["watch", "1601:E30F,E310"], []),
    (["scan", "1015", "--ranges", "E30D,E30E"], ["1015:E30D", "1015:E30E"]), (["snapshot", "s", "1011"], []), (["read", "1601:E37B"], [])])
def test_which_partly_private_dids_a_command_line_names(argv, keys, monkeypatch):
    from p4doip import cli
    monkeypatch.setattr(cli, "catalogue_modules", lambda: dict.fromkeys((0x1001, 0x1011, 0x1015, 0x1601), "x"))
    assert cli.asked_partly_private(argv) == keys


def test_a_command_that_ends_in_an_error_still_says_which_bytes_are_hidden(p4, root, capsys):
    (root / "runs" / "2026-11-20").mkdir(parents=True)
    with pytest.raises(SystemExit):
        p4("events", "FD4A", "--date", "2026-11-31")
    assert "1011:FD4A: bytes 0-35 are private" in capsys.readouterr().err


def test_ledger_by_word_says_which_dids_it_found_are_private_in_part(p4, root):
    day = root / "runs" / "2026-11-20"
    day.mkdir(parents=True)
    (day / "marks.jsonl").write_text("".join(json.dumps({"t": "2026-11-20T10:0%d:00+00:00" % m, "mark": "seat " + x}) + "\n" for m, x in ((1, "on"), (2, "off"))))
    raw = [PART_ID + b"state1", PART_ID2 + b"state1"]
    (day / "watch-x.log").write_text("\n".join(["2026-11-20T10:00:00+00:00 connected: 2 reads per pass -> x", "2026-11-20T10:00:01+00:00 1001:D904 " + raw[0].hex(),
        "2026-11-20T10:00:01+00:00 1601:E37B 03", "2026-11-20T10:01:02+00:00 1001:D904 CHANGE %s -> %s" % (raw[0].hex(), raw[1].hex()),
        "2026-11-20T10:03:30+00:00 1601:E37B CHANGE 03 -> 05"]) + "\n")
    for argv in (("ledger", "seat"), ("ledger", "--now"), ("ledger", "seat", "--json")):
        out = p4(*argv)
        assert "private in part, given as zeros, so a change in those bytes alone is not shown: 1001:D904 (docs" in p4.err and no_part(out + p4.err), argv
    p4("ledger", "seat", "1601:E37B")
    assert "private in part" not in p4.err
    p4("ledger", "seat", "1001:D904")
    assert "private in part" not in p4.err and "1001:D904: bytes 0-35 are private" in p4.err


def test_import_legacy_hides_partly_private_bytes(p4, root, tmp_path):
    src = tmp_path / "old.txt"
    src.write_text("1011 FD4A OK %s\n1601 E30F OK 01\n" % PART_KEYS["1011:FD4A"].hex())
    store.import_legacy([str(src)], "2026-11-10")
    saved = written(root)
    assert no_part(saved) and b"PACKAGE_A".hex() in saved and '"01"' in saved
    lines, _ = store.legacy_watch(["10:00:00 1011:FD4A %s" % PART_KEYS["1011:FD4A"].hex(), "10:00:00 1601:E30F 01"])
    assert lines == ["10:00:00 1601:E30F 01"]


def test_a_real_change_counts_against_a_history_from_before_the_stand_ins(root):
    """xscan's health check: an old real value and its stand-in are one value, so the camera reply has only ever shown one."""
    from p4doip import cli, privacy
    day = root / "runs" / "2026-11-20"
    day.mkdir(parents=True)
    (day / "snap-a.json").write_text(json.dumps({"values": {"1015:E30D": PART_CAMERA.hex()}}))
    before = {"E30D": privacy.stored_value(0xE30D, PART_CAMERA, 0x1015)}
    after = {"E30D": privacy.stored_value(0xE30D, PART_CAMERA[:-1] + b"\x01", 0x1015)}
    assert "E30D" in cli.xscan_snapshot_verdict(0x1015, before, after)[0][0]
    (day / "snap-a.json").unlink()  # the same when the history is a scan
    store.append_jsonl(store.scan_path(0x1015, "2026-11-20"), {"tgt": "1015", "did": "E30D", "status": "ok", "data": PART_CAMERA.hex()})
    other = {"E30D": privacy.stored_value(0xE30D, PART_CAMERA[:4] + b"XAM" + PART_CAMERA[7:], 0x1015)}
    assert "E30D" in cli.xscan_snapshot_verdict(0x1015, before, other)[0][0]


def test_the_same_codes_on_other_modules_are_saved_and_shown_as_read(p4, root, sim):
    """A hidden byte is lost for good: 1601:E30F is the gear direction, and a module without private bytes keeps every one."""
    gear, other = "01", "ab" * 40
    sim.set(0x1601, 0xE30F, gear)
    sim.set(0x1601, 0xD904, other)
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1601,E30F,ok,1,\n1601,D904,ok,40,\n")
    for out in (p4("read", "1601:E30F,D904"), p4("read", "1601:E30F,D904", "--multi"), p4("read", "1601:E30F,D904", "--json"),
                p4("watch", "1601:E30F,D904", "--passes", "1", "--name", "w", "--baseline", "0", "--show-first")):
        assert other in out
    p4("scan", "1601", "--ranges", "D904,E30F")
    p4("snapshot", "s", "1601")
    for path in root.glob("runs/*/scan-1601.jsonl"):
        assert other in path.read_text() and '"data": "01"' in path.read_text()
        path.unlink()
    p4("scan", "1601", "--ranges", "D904,E30F", *PACED)
    for pattern in ("scan-1601.jsonl", "snap-s.json", "watch-w.log"):
        assert other in next(root.glob("runs/*/" + pattern)).read_text(), pattern


def test_partly_private_dids_are_never_read_together_with_others(p4, root, sim):
    sim.modules[0x1001] = {0xD904: PART_KEYS["1001:D904"], 0xD111: b"\x7b", 0xD112: b"\x7c"}
    p4("watch", "1001:D904,D111,D112", "--passes", "3", "--multi", "8", "--name", "m", "--baseline", "0")
    together = [dids for _, dids in reads_sent(sim) if len(dids) > 1]
    assert together and not any("D904" in dids for dids in together)
    assert "left out: D904 (identifier or private)" in p4("multitest", "1001:D904,D111,D112", "--sizes", "2", "--rounds", "1")
    with pytest.raises(SystemExit, match="1001:D904 holds an identifier or is private"):
        p4("pairtest", "1001:D904,D111", "1601:E37B,2B15")
    (root / "docs").mkdir()  # a length that does not fit: nothing of the reply is shown or saved
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n1001,D904,ok,40,\n1001,D111,ok,1,\n")
    out = p4("read", "1001:D904,D111", "--multi")
    assert no_part(out) and "raw not shown" in out


def test_xscan_summary_and_verdict_with_partly_private_bytes(root, capsys):
    from p4doip import cli, privacy
    path = str(root / "runs" / "2026-11-20" / "ext-1011.jsonl")
    os.makedirs(os.path.dirname(path))
    store.append_jsonl(path, {"tgt": "1011", "did": "FD4A", "status": "ok", "data": PART_KEYS["1011:FD4A"].hex()})
    cli.xscan_summary(0x1011, path)
    out = capsys.readouterr().out
    assert no_part(out) and "new FD4A " + "00" * 36 in out
    a, b = ({"FD4A": privacy.stored_value(0xFD4A, x + b"same", 0x1011)} for x in (PART_ID, PART_ID2))
    assert "FD4A" in cli.xscan_snapshot_verdict(0x1011, a, b)[0][0]  # never seen to change before
    zeros = root / "runs" / "2026-11-20" / "snap-z.json"  # saved when there was no key: says nothing about the ID
    zeros.write_text(json.dumps({"values": {"1011:FD4A": "00" * 36 + b"same".hex()}}))
    store.append_jsonl(store.scan_path(0x1011, "2026-11-20"), {"tgt": "1011", "did": "FD4A", "status": "ok", "data": "012"})  # odd length, as an import can leave it
    assert "FD4A" in cli.xscan_snapshot_verdict(0x1011, a, b)[0][0]
    for name, ident in (("x", PART_ID), ("y", b"77777777" + PART_ID[8:])):  # two IDs in older files: this reply changes by itself
        (root / "runs" / "2026-11-20" / ("snap-%s.json" % name)).write_text(json.dumps({"values": {"1011:FD4A": (ident + b"same").hex()}}))
    bad, note, same = cli.xscan_snapshot_verdict(0x1011, a, b)
    assert not bad and same == 0 and "1 that change by themselves differ" in note
    zeros.write_text(json.dumps({"values": {"1011:FD4A": b["FD4A"]}}))
    for name in "xy":
        (root / "runs" / "2026-11-20" / ("snap-%s.json" % name)).unlink()
    assert not cli.xscan_snapshot_verdict(0x1011, a, b)[0]  # the value after the scan was seen before it: changes by itself
    zeros.write_text(json.dumps({"values": {"1011:FD4A": a["FD4A"]}}))
    assert "FD4A" in cli.xscan_snapshot_verdict(0x1011, a, b)[0][0]  # a history of one stand-in is one value


def test_every_saved_value_names_its_module():
    """Without the module a code that is partly private elsewhere is hidden on every module, and its bytes are lost."""
    import ast
    from p4doip import cli
    with open(cli.__file__) as f:
        calls = [n for n in ast.walk(ast.parse(f.read())) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "stored_value"]
    assert len(calls) > 5 and [n.lineno for n in calls if len(n.args) + len(n.keywords) < 3] == []


def test_a_watch_writes_no_decoded_text_for_a_partly_private_did(p4, root, sim, monkeypatch):
    from p4doip import cli
    sim.modules.setdefault(0x1011, {})[0xFD4A] = PART_KEYS["1011:FD4A"]
    monkeypatch.setattr(cli.decode, "index", lambda sigs: {(0x1011, 0xFD4A): ["x"], (0x1601, 0xE37B): ["x"]})
    monkeypatch.setattr(cli.decode, "describe", lambda sigs, payload, *a: "text=" + payload[:36].decode("latin-1"))
    p4("watch", "1011:FD4A", "1601:E37B", "--passes", "1", "--name", "t", "--baseline", "0")
    text = next(root.glob("runs/*/watch-t.log")).read_text()
    assert text.count("text=") == 1 and no_part(text)


def test_a_sweep_watch_writes_no_decoded_text_for_a_partly_private_did(p4, root, sim, monkeypatch):
    from p4doip import cli
    sim.modules.setdefault(0x1011, {}).update({0xFD4A: PART_KEYS["1011:FD4A"], 0xFD40: b"\x01"})
    monkeypatch.setattr(cli.decode, "index", lambda sigs: {(0x1011, 0xFD4A): ["x"], (0x1011, 0xFD40): ["x"]})
    monkeypatch.setattr(cli.decode, "describe", lambda sigs, payload, *a: "text=" + payload[:36].decode("latin-1"))
    p4("sweep", "--plan", write_plan(root, "slots:\n  - {module: '1011', ranges: '', watch: 'FD40,FD4A', watch_secs: 0.4}\n"), "--timeout", "0.05")
    text = next(root.glob("runs/*/watch-sweep-1011.log")).read_text()
    assert "1011:FD4A " in text and text.count("text=") == 1 and no_part(text)
