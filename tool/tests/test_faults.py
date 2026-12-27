"""Fault codes over time (p4doip.faults, ./p4 dtclog), and the freeze frame and extended data reads of ./p4 dtc."""
import datetime
import json

import pytest

from p4doip import faults, store
from p4doip.cli import main
from p4doip.client import DoIP

UTC = datetime.timezone.utc
ZERO = datetime.datetime(2025, 8, 23, tzinfo=UTC).timestamp()  # made up: when this test car's clock read 0


def at(text):
    return datetime.datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp()


def clock_hex(when, stopped=0.0):
    return "%08x" % round((at(when) - ZERO - stopped) * 10)


def write(root, day, mod, *recs):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    for rec in recs:
        store.append_jsonl(str(d / ("dtc-%s.jsonl" % mod)), rec)


def lists(t, *codes, supported=()):
    """A stored and a supported list read at t; supported adds codes with status 00."""
    codes = "".join(codes)
    return ({"t": t, "kind": "stored", "status": "ok", "raw": "5902ff" + codes},
            {"t": t, "kind": "supported", "status": "ok", "raw": "590aff" + codes + "".join(c + "00" for c in supported)})


def write_clock(root, day, *points):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "watch-clock.log", "w") as f:
        for t, value in points:
            for mod in ("1316", "1601"):
                f.write("%s+00:00 %s:DD00 %s\n" % (t, mod, value))


# -- what counts as a change ---------------------------------------------------
@pytest.mark.parametrize("a,b,real", [
    (0x00, 0x40, False), (0x40, 0x00, False),  # the flicker at a wake
    (0x50, 0x00, False), (0x50, 0x40, False),  # a test ran and passed for the first time since the last clear
    (0x26, 0x64, False), (0x6C, 0x2C, False),  # a new cycle: failed this cycle goes, nothing else
    (0x20, 0x26, True), (0x26, 0x20, True), (0x00, 0x28, True), (0x20, 0x28, True), (0x6D, 0x2F, True), (0x28, 0xA8, True),
    (0x2F, 0x50, True), (0x20, 0x40, True), (0x00, 0x50, True),  # the stored results were cleared
])
def test_new_cycle_is_told_from_a_real_change(a, b, real):
    assert faults.real_change(a, b) is real


@pytest.mark.parametrize("a,b,text", [
    (0x20, 0x26, "failed this cycle, pending"), (0x26, 0x20, "no longer pending"), (0x40, 0x6C, "pending, confirmed"),
    (0x2F, 0x50, "results reset"), (0x50, 0x6D, "failing, pending, confirmed"), (0x2D, 0x28, "not failing now, no longer pending"), (0x26, 0x28, "confirmed, no longer pending"),
    (0x00, 0x20, "failed since the last clear"), (0x28, 0xA8, "warning lamp on")])
def test_change_in_words(a, b, text):
    assert faults.words(a, b) == text


def test_a_code_missing_from_the_stored_list_has_status_00_but_from_the_supported_list_nothing():
    reads = [faults.Read(1, "stored", {"D12345": 0x28}), faults.Read(2, "stored", {}), faults.Read(3, "supported", {"AAAAAA": 0x00})]
    assert faults.history(reads) == {"D12345": [(1, 0x28), (2, 0)], "AAAAAA": [(1, 0), (2, 0), (3, 0)]}


# -- freeze frames ---------------------------------------------------------------
LENGTHS = {0xDD00: 4, 0xDD01: 3, 0xDD02: 1, 0xDD0A: 1, 0xDD0C: 1}


def test_freeze_frame_records_are_read_in_any_order_of_dids():
    data = bytes.fromhex("5904d12345 28 20 03 dd000000000a dd010045fb dd0a0d 21 02 dd0a02 dd000000000b")
    first, second = faults.snapshots(data, LENGTHS)
    assert (first.record, first.values[0xDD00], first.values[0xDD01], first.whole) == (0x20, b"\0\0\0\x0a", b"\0\x45\xfb", True)
    assert (second.record, second.values[0xDD00], second.whole) == (0x21, b"\0\0\0\x0b", True)


@pytest.mark.parametrize("rest", ["ee1f0102", "dd0100"])
def test_a_freeze_frame_is_read_only_as_far_as_the_lengths_are_known(rest):
    snap, = faults.snapshots(bytes.fromhex("5904d12345 28 20 03 dd000000000a" + rest), LENGTHS)
    assert list(snap.values) == [0xDD00] and not snap.whole


def test_lengths_come_from_the_module_itself_or_from_all_others_alike():
    didmap = {"1601": [("DD00", "ok", 4), ("AAAA", "ok", 2)], "1650": [("AAAA", "ok", 3), ("BBBB", "ok", 1)], "1656": [("BBBB", "ok", 2)]}
    assert faults.lengths_for(didmap, "1601") == {0xDD00: 4, 0xAAAA: 2}
    assert faults.lengths_for(didmap, "1650") == {0xDD00: 4, 0xAAAA: 3, 0xBBBB: 1}


def test_frames_due():
    def frame(code, bits, status="ok", t=1000.0):
        return faults.Frame(t, code, status, b"", bits, status == "nrc")

    def due(codes, frames, reads=(), now=2000.0):
        return faults.frames_due(codes, frames, list(reads), now)
    codes = {"000001": 0x28, "000002": 0x50, "000003": 0x40, "000004": 0x68, "000005": 0x2E}
    assert due(codes, []) == ["000001", "000004", "000005"]  # never failed: no frame to read
    assert due(codes, [frame("000001", 0x68), frame("000004", 0x24), frame("000005", 0x2E)]) == ["000004", "000005"]
    refused = [frame("000001", 0x28, "nrc"), frame("000005", 0x2E, "timeout")]
    assert due(codes, refused) == ["000001", "000004", "000005"]
    assert due(codes, refused * 2) == ["000004"]
    assert due({"000005": 0x2E}, [frame("000005", 0x2E)] + [frame("000005", 0x2E, "nrc")] * 2) == ["000005"]  # it gave one before
    assert due(codes, refused * 2, now=1000 + 86400) == ["000004", "000005"]  # no answer: asked again a day later; a refusal is not
    old = [faults.Frame(0, "", "timeout", b"", None)]  # saved before the code was: says nothing about any
    assert due({"000001": 0x28}, old * 5) == ["000001"]


def test_a_code_that_cleared_and_failed_again_with_the_same_status_is_read_again():
    def due(*seen, status="ok", refused=False):
        frames = [faults.Frame(15.0, "000001", status, b"", 0x28, refused)] * 2
        return faults.frames_due({"000001": 0x28}, frames, [faults.Read(t, "stored", {"000001": s} if s else {}) for t, s in seen], 100.0)
    assert due((10, 0x28)) == [] and due((10, 0x28), (20, 0x68), (30, 0x28)) == []  # only the cycle moved
    assert due((10, 0x28), (20, 0x50)) == ["000001"] and due((10, 0x28), (20, 0)) == ["000001"]
    assert due((10, 0x28), (20, 0), status="nrc", refused=True) == ["000001"]


def test_failed_again_since_the_last_frame():
    reads = [faults.Read(t, "stored", {"000001": s} if s else {}) for t, s in ((10, 0x2C), (20, 0), (30, 0x28))]
    frame = faults.Frame(11.0, "000001", "ok", b"", 0x2C)
    assert faults.failed_again(reads, [frame]) == {"000001"} and faults.failed_again(reads[:2], [frame]) == set()
    assert faults.failed_again(reads, [frame, frame._replace(t=31.0)]) == set() and faults.failed_again(reads, []) == set()


def test_a_damaged_file_is_left_out_with_a_warning(root, capsys):
    write(root, "2026-12-20", "1316", *lists("2026-12-20T10:00:00+00:00", "aaaaaa28"))
    write(root, "2026-12-20", "1601", *lists("2026-12-20T10:00:00+00:00", "aaaaaa28"))
    path = root / "runs/2026-12-20/dtc-1601.jsonl"
    path.write_text("{broken\n" + path.read_text())
    assert list(faults.load(str(root)).reads) == ["1316"]
    assert "dtc-1601.jsonl left out" in capsys.readouterr().err


def test_a_busy_reply_or_no_answer_is_not_a_refusal(root):
    write(root, "2026-12-20", "1601", *({"t": "2026-12-20T10:00:00+00:00", "kind": "freeze", "status": s, "code": c, "dtc": "D12345", "dtc_status": "28"}
                                        for s, c in (("nrc", "31"), ("nrc", "21"), ("timeout", None), ("nack", "06"))))
    assert [f.refused for f in faults.load(str(root)).frames["1601"]] == [True, False, False, False]


# -- the car's clock ---------------------------------------------------------------
def test_clock_with_a_stop_and_modules_that_do_not_follow_it():
    pts = [(ZERO + c, c, m) for c in (1000.0, 1010.0, 90000.0) for m in ("1601", "1316")]
    pts += [(ZERO + 1240 + c, c, m) for c in (100000.0, 200000.0) for m in ("1601", "1316")]
    pts += [(ZERO + c, 429496729.5, "1A28") for c in (1000.0, 1001.0, 1002.0)]  # all FF
    clock = faults.CarClock(pts)
    assert clock.when(1005.0) == (ZERO + 1005, ZERO + 1005)
    assert clock.when(150000.0) == (ZERO + 151240, ZERO + 151240)
    assert clock.when(95000.0) == (ZERO + 95000, ZERO + 96240)  # in between: the stop came before or after it
    assert clock.when(300000.0) == (ZERO + 301240, ZERO + 301240) and clock.when(1.0) == (ZERO + 1, ZERO + 1)
    assert clock.first == 1000.0
    assert faults.CarClock([]).when(5.0) is None


def test_a_clock_that_was_never_set_gives_no_time(root):
    assert [faults.clock_seconds(bytes.fromhex(v)) for v in ("ffffffff", "00000000", "00000c00", "ff", "000d2f00")] == [None, None, None, None, 86400.0]
    write_clock(root, "2026-12-20", ("2026-12-20T10:00:00", "ffffffff"), ("2026-12-20T10:00:05", "00000010"))
    assert faults.clock_points(str(root)) == []


def test_clock_seen_on_one_module_only():
    clock = faults.CarClock([(1000.0 + c, c, "1601") for c in (0.0, 100.0)])
    assert clock.when(50.0) == (1050.0, 1050.0)
    day = 86400.0
    both = [(1000.0 + c, c, m) for c in (0.0, day) for m in ("1316", "1601")]
    later = [(1500.0 + c, c, "1601") for c in (2 * day, 2 * day + 50)]  # the clock stopped again, and only one of the two was read since
    assert faults.CarClock(both + later).when(2 * day + 20) == (1520.0 + 2 * day,) * 2
    assert faults.CarClock(both + later).when(1.5 * day) == (1000.0 + 1.5 * day, 1500.0 + 1.5 * day)
    unset = [(900000.0 + c, c, "1601") for c in (10.0, 20.0)]  # not later on this clock: a module that had lost its time
    assert faults.CarClock(both + unset).when(0.5 * day) == (1000.0 + 0.5 * day,) * 2
    other = [(t, c, "1012") for t, c, _ in later]  # a module that never followed the shared clock says nothing about it
    assert faults.CarClock(both + other).when(2 * day + 20) == (1020.0 + 2 * day,) * 2


def test_readings_taken_with_a_wrong_computer_clock_do_not_move_the_dates():
    day = 86400.0
    good = [(1000.0 + c, c, m) for c in (0.0, 3 * day) for m in ("1316", "1601")]
    wrong = [(4600.0 + c, c, m) for c in (day, day + 60) for m in ("1316", "1601")]
    assert faults.CarClock(good + wrong).when(2 * day) == (1000.0 + 2 * day,) * 2


def test_clock_drift_is_followed_between_days():
    day = 86400.0
    clock = faults.CarClock([(1000.0 + c + d, c, m) for c, d in ((0.0, 0.0), (2 * day, 30.0)) for m in ("1316", "1601")])
    assert clock.when(day) == (1015.0 + day, 1015.0 + day)


def test_clock_points_come_from_watches_and_timed_scan_records(root):
    write_clock(root, "2026-12-01", ("2026-12-01T10:00:00", "00100064"), ("2026-12-01T10:00:01", "NRC 22"))
    store.append_jsonl(store.scan_path(0x1601, "2026-12-02"), {"tgt": "1601", "did": "DD00", "status": "ok", "data": "001000c8", "t": "2026-12-02T00:00:00+00:00"})
    store.append_jsonl(store.scan_path(0x1601, "2026-12-02"), {"tgt": "1601", "did": "DD00", "status": "ok", "data": "001000c8", "t": "2026-12-02"})
    assert faults.clock_points(str(root)) == [(at("2026-12-01T10:00:00"), 104867.6, "1316"), (at("2026-12-01T10:00:00"), 104867.6, "1601"),
                                              (at("2026-12-02T00:00:00"), 104877.6, "1601")]


# -- ./p4 dtclog -------------------------------------------------------------------
@pytest.fixture
def car(root, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    __import__("time").tzset()
    (root / "docs").mkdir()
    (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc\n" + "".join(
        "1601,%04X,ok,%d,\n" % x for x in LENGTHS.items()))
    write_clock(root, "2026-12-20", ("2026-12-20T09:00:00", clock_hex("2026-12-20T09:00:00")), ("2026-12-20T09:10:00", clock_hex("2026-12-20T09:10:00")))
    write_clock(root, "2026-12-22", ("2026-12-22T08:00:00", clock_hex("2026-12-22T08:00:00", 1200)))  # it stopped for 20 min
    write(root, "2026-12-20", "1601", *lists("2026-12-20T10:00:00+00:00", "aaaaaa40", "bbbbbb20", supported=["cccccc"]))
    write(root, "2026-12-22", "1601", *lists("2026-12-22T10:00:00+00:00", "bbbbbb28", "cccccc40"), {"t": "2026-12-22T10:01:00+00:00", "kind": "stored", "status": "timeout"})
    yield root
    monkeypatch.undo()
    __import__("time").tzset()


def freeze(t, code, status, clock, km="004ae4", record="20"):
    return {"t": t, "kind": "freeze", "status": "ok", "raw": "5904" + code + status + record + "02dd00" + clock + "dd01" + km}


def test_dtclog_lists_real_changes_and_counts_the_rest(car, capsys):
    main(["dtclog"])
    out = capsys.readouterr().out
    assert "1601 VDDM (confirmed): 4 lists read, 2026-12-20 10:00 to 2026-12-22 10:00; 1 refused or not answered" in out
    assert "2026-12-20 10:00 -> 2026-12-22 10:00  20 -> 28 confirmed: BBBBBB" in out
    assert "new cycle only (bits 40, 10 and 02): 2 codes, 2 changes" in out and "AAAAAA" not in out
    assert "failed, not dated: BBBBBB 28" in out
    main(["dtclog", "1601", "--all"])
    out = capsys.readouterr().out
    assert "40 -> 00 new cycle: AAAAAA" in out and "00 -> 40 new cycle: CCCCCC" in out


def test_dtclog_dates_a_code_from_its_freeze_frame(car, capsys):
    write(car, "2026-12-22", "1601", freeze("2026-12-22T10:02:00+00:00", "bbbbbb", "28", clock_hex("2026-12-22T08:30:05", 1200)))
    main(["dtclog", "1601"])
    out = capsys.readouterr().out
    assert "set 2026-12-22 08:30:05: BBBBBB, record 20, 19172 km" in out and "not dated" not in out


def test_dtclog_gives_both_ends_when_the_clock_stopped_in_between(car, capsys):
    write(car, "2026-12-22", "1601", freeze("2026-12-22T10:02:00+00:00", "bbbbbb", "28", clock_hex("2026-12-21T12:00:00")))
    main(["dtclog", "1601"])
    assert "set between 2026-12-21 12:00 and 2026-12-21 12:20 (the car's clock stopped in between): BBBBBB" in capsys.readouterr().out


def test_dtclog_keeps_the_date_of_a_frame_that_is_read_again(car, capsys):
    clock = clock_hex("2026-12-20T09:55:00")
    write(car, "2026-12-20", "1601", {**freeze("2026-12-20T10:02:00+00:00", "bbbbbb", "28", clock), "dtc_status": "2E"})
    write(car, "2026-12-22", "1601", {**freeze("2026-12-22T10:02:00+00:00", "bbbbbb", "28", clock), "dtc_status": "28"})
    main(["dtclog", "1601"])
    out = capsys.readouterr().out
    assert out.count("  set ") == 1 and "set 2026-12-20 09:55:00: BBBBBB" in out  # the clock stopped after the first read of it


def test_dtclog_a_clock_that_stopped_after_the_read_leaves_the_date_exact(car, capsys):
    write(car, "2026-12-21", "1601", freeze("2026-12-21T12:05:00+00:00", "bbbbbb", "28", clock_hex("2026-12-21T12:00:00"), km="ffffff"))
    main(["dtclog", "1601"])
    assert "set 2026-12-21 12:00:00: BBBBBB, record 20\n" in capsys.readouterr().out  # an odometer of all FF is no reading


def test_dtclog_says_when_a_code_failed_again_and_when_a_frame_is_not_fully_read(car, capsys):
    rec = freeze("2026-12-20T10:02:00+00:00", "bbbbbb", "20", clock_hex("2026-12-20T09:55:00"))
    rec["raw"] = rec["raw"].replace("2002dd00", "2003dd00") + "abcd01"
    write(car, "2026-12-20", "1601", rec)
    main(["dtclog", "1601"])
    out = capsys.readouterr().out
    assert "19172 km; rest of the frame not read (unknown lengths)" in out
    assert "failed again since the last freeze frame read: BBBBBB 28" in out and "not dated" not in out
    main(["dtclog", "1601", "--json"])
    doc = json.loads(capsys.readouterr().out)[0]
    assert doc["failed_again"] == ["BBBBBB"] and doc["set"][0]["whole"] is False


def test_dtclog_gives_each_time_a_code_was_set_and_leaves_out_one_that_was_cleared(car, capsys):
    write(car, "2026-12-20", "1601", freeze("2026-12-20T10:02:00+00:00", "bbbbbb", "28", clock_hex("2026-12-20T09:55:00")))
    write(car, "2026-12-22", "1601", freeze("2026-12-22T10:02:00+00:00", "bbbbbb", "28", clock_hex("2026-12-22T08:30:00", 1200)))
    main(["dtclog", "1601"])
    out = capsys.readouterr().out
    assert "set 2026-12-20 09:55:00: BBBBBB" in out and "set 2026-12-22 08:30:00: BBBBBB" in out and "failed again" not in out
    write(car, "2026-12-23", "1601", *lists("2026-12-23T10:00:00+00:00", "bbbbbb50", "dddddd2f"), *lists("2026-12-23T11:00:00+00:00", "bbbbbb50", "dddddd50"))
    main(["dtclog", "1601"])
    assert "not dated" not in capsys.readouterr().out  # both were cleared since


def test_lists_from_both_kinds_of_file_are_put_in_order_of_time(root):
    write(root, "2026-12-20", "1601", {"t": "2026-12-20T10:00:00+00:00", "kind": "stored", "status": "ok", "raw": "5902ffbbbbbb20"},
          {"t": "2026-12-22T10:00:00+00:00", "kind": "stored", "status": "ok", "raw": "5902ff"})
    store.append_jsonl(str(root / "runs" / "2026-12-20" / "ext-1601.jsonl"), {"run": "2026-12-21T10:00:00+00:00", "dtc_before": {"stored": "5902ffbbbbbb28"}})
    assert [(s.old, s.new) for s in faults.steps(faults.load(str(root)).reads["1601"])] == [(0x20, 0x28), (0x28, 0)]


def test_dtclog_counts_unanswered_frames_only_for_codes_without_one(car, capsys):
    gone = {"kind": "freeze", "status": "timeout", "dtc_status": "28"}
    write(car, "2026-12-22", "1601", {**gone, "t": "2026-12-22T10:02:00+00:00", "dtc": "BBBBBB"})
    main(["dtclog", "1601"])
    assert "failed, not dated: BBBBBB 28 (asked 1 times, no frame)" in capsys.readouterr().out
    write(car, "2026-12-22", "1601", freeze("2026-12-22T10:03:00+00:00", "bbbbbb", "28", "ffffffff"))
    main(["dtclog", "1601"])
    out = capsys.readouterr().out
    assert "failed, not dated: BBBBBB 28\n" in out and "asked" not in out


def test_dtclog_does_not_date_a_code_later_than_its_read_or_before_the_clock_is_known(car, capsys):
    write(car, "2026-12-22", "1601", freeze("2026-12-22T10:02:00+00:00", "bbbbbb", "28", "ffffffff"),
          freeze("2026-12-22T10:03:00+00:00", "dddddd", "28", clock_hex("2026-11-01T00:00:00")))
    main(["dtclog", "1601"])
    out = capsys.readouterr().out
    assert "set no usable clock in the freeze frame: BBBBBB" in out and "failed, not dated: BBBBBB 28" in out
    assert "set 2026-11-01 00:00:00 or earlier (before the first saved clock reading): DDDDDD" in out


def test_dtclog_reads_the_lists_xscan_saved(car, capsys):
    store.append_jsonl(str(car / "runs" / "2026-12-22" / "ext-1601.jsonl"), {"run": "2026-12-22T11:00:00+00:00", "dtc_before": {
        "stored": "5902ffbbbbbb28", "supported": "NRC 12"}})
    store.append_jsonl(str(car / "runs" / "2026-12-22" / "ext-1601.jsonl"), {"t": "2026-12-22T11:30:00+00:00", "event": "dtc-after", "dtc_after": {
        "stored": "5902ffbbbbbb2f", "supported": "590affbbbbbb2f"}})
    main(["dtclog", "1601"])
    out = capsys.readouterr().out
    assert "2026-12-22 11:00 -> 2026-12-22 11:30  28 -> 2F failing, failed this cycle, pending: BBBBBB" in out and "7 lists read" in out
    assert "; 2 refused or not answered" in out  # one before


def test_dtclog_one_code_and_json(car, capsys):
    main(["dtclog", "--code", "bbbbbb"])
    out = capsys.readouterr().out
    assert "BBBBBB: 20 2026-12-20 10:00 to 2026-12-20 10:00 (2 reads); 28 2026-12-22 10:00" in out
    main(["dtclog", "--json"])
    doc, = json.loads(capsys.readouterr().out)
    assert doc["module"] == "1601" and doc["failed_not_dated"] == ["BBBBBB"] and doc["codes"]["BBBBBB"][1]["status"] == "28"
    assert [(c["code"], c["real"], c["what"]) for c in doc["changes"]] == [("CCCCCC", False, "new cycle"), ("BBBBBB", True, "confirmed"), ("AAAAAA", False, "new cycle")]
    main(["dtclog", "--code", "123456"])
    assert "123456: in no saved list" in capsys.readouterr().out
    for bad in (["dtclog", "1650"], ["dtclog", "--code", "12"]):
        with pytest.raises(SystemExit):
            main(bad)


def test_a_status_that_differs_between_the_two_lists_of_one_read_says_so(car, capsys):
    stored, supported = lists("2026-12-23T10:00:00+00:00", "eeeeee40")
    supported["raw"] = "590affeeeeee50"
    write(car, "2026-12-23", "1601", stored, supported)
    main(["dtclog", "1601"])
    assert "40 -> 50 results reset (or the two lists of one read disagree): EEEEEE" in capsys.readouterr().out


# -- ./p4 dtc: freeze frames and extended data --------------------------------------
def requests(sim):
    return [uds.hex() for _, uds in sim.seen if uds[0] == 0x19]


def test_frames_are_read_for_failed_codes_once(p4, sim, root):
    sim.stored[0x1601] = [bytes.fromhex(x) for x in ("aaaaaa28", "bbbbbb50", "cccccc2e")]
    sim.freeze[(0x1601, 0xAAAAAA)] = bytes.fromhex("dd0a0d")
    sim.freeze[(0x1601, 0xCCCCCC)] = bytes.fromhex("dd0a0d")
    out = p4("dtc", "1601", "--frames")
    assert requests(sim) == ["1902ff", "190a", "1904aaaaaaff", "1904ccccccff"]
    assert "1601 freeze AAAAAA: 11 bytes" in out and "BBBBBB: " not in out
    saved = [r for r in store.read_jsonl(str(next(root.glob("runs/*/dtc-1601.jsonl")))) if r["kind"] == "freeze"]
    assert [(r["dtc"], r["dtc_status"]) for r in saved] == [("AAAAAA", "28"), ("CCCCCC", "2E")]
    sim.seen.clear()
    p4("dtc", "1601", "--frames")
    assert requests(sim) == ["1902ff", "190a", "1904ccccccff"]  # it failed this cycle, so it may have failed again
    sim.seen.clear()
    sim.stored[0x1601][0] = bytes.fromhex("aaaaaa2c")
    p4("dtc", "1601", "--frames")
    assert "1904aaaaaaff" in requests(sim)


def test_frames_use_the_supported_list_when_the_stored_one_is_not_answered(p4, sim):
    sim.supported[0x1601] = [bytes.fromhex("aaaaaa28"), bytes.fromhex("bbbbbb00")]
    sim.stored_silent = {0x1601}
    p4("dtc", "1601", "--frames")
    assert requests(sim)[-1] == "1904aaaaaaff"


def test_a_frame_saved_before_its_status_was_is_not_read_again(p4, sim, root):
    write(root, "2026-12-20", "1601", {"t": "2026-12-20T10:00:00+00:00", "kind": "freeze", "status": "ok", "raw": "5904aaaaaa2801000000"})
    sim.stored[0x1601] = [bytes.fromhex("aaaaaa28")]
    p4("dtc", "1601", "--frames")
    assert not [u for _, u in sim.seen if u[:2] == b"\x19\x04"]


def test_a_frame_is_read_again_when_a_saved_list_shows_the_code_cleared_in_between(p4, sim, root):
    old = {"t": "2026-12-20T10:00:00+00:00", "kind": "freeze", "status": "ok", "raw": "5904aaaaaa2801000000"}
    write(root, "2026-12-20", "1601", old, *lists("2026-12-20T12:00:00+00:00", "aaaaaa50"))
    sim.stored[0x1601] = [bytes.fromhex("aaaaaa28")]
    p4("dtc", "1601", "--frames")
    assert [u for _, u in sim.seen if u[:2] == b"\x19\x04"] == [bytes.fromhex("1904aaaaaaff")]


def test_a_code_without_a_frame_is_asked_twice_and_then_left(p4, sim, root):
    sim.stored[0x1601] = [bytes.fromhex("aaaaaa28")]
    for n in (1, 1, 0):
        sim.seen.clear()
        p4("dtc", "1601", "--frames")
        assert requests(sim).count("1904aaaaaaff") == n
    recs = store.read_jsonl(str(next(root.glob("runs/*/dtc-1601.jsonl"))))
    assert [(r["dtc"], r["code"]) for r in recs if r["kind"] == "freeze"] == [("AAAAAA", "31")] * 2


def test_extended_data_records(p4, sim, root):
    sim.extended_data[(0x1601, 0xD12345)] = {0x01: b"\x05", 0x10: b"\x00\x2a"}
    out = p4("dtc", "1601", "--extended", "D12345,D12346")
    assert "1601 extended D12345: status 08, records 010510002a" in out and "1601 extended D12346: NRC 31" in out
    assert "records 10002a" in p4("dtc", "1601", "--extended", "D12345", "--record", "10")
    assert requests(sim) == ["1906d12345ff", "1906d12346ff", "1906d1234510"]
    recs = store.read_jsonl(str(next(root.glob("runs/*/dtc-1601.jsonl"))))
    assert [(r["kind"], r["dtc"], r["record"], r["status"]) for r in recs] == [
        ("extended", "D12345", "FF", "ok"), ("extended", "D12346", "FF", "nrc"), ("extended", "D12345", "10", "ok")]


def test_freeze_takes_several_codes_and_names_the_one_not_answered(p4, sim, root):
    sim.freeze[(0x1601, 0xBBBBBB)] = b""
    out = p4("dtc", "1601", "--freeze", "aaaaaa,bbbbbb")
    assert "1601 freeze AAAAAA: NRC 31" in out and "1601 freeze BBBBBB: 5904bbbbbb" in out


@pytest.mark.parametrize("argv", [["--freeze", "D123"], ["--extended", "xyz"], ["--freeze", "D12345", "--frames"], ["--record", "01"],
                                  ["--extended", "D12345", "--record", "0"], ["--extended", "D12345", "--record", "100"], ["--extended", "D12345,"]])
def test_bad_options_send_nothing(p4, sim, argv):
    with pytest.raises(SystemExit):
        p4("dtc", "1601", *argv)
    assert not sim.seen


@pytest.mark.parametrize("sub", ["04", "06"])
def test_a_late_reply_about_another_code_is_not_taken(sub):
    ask = bytes.fromhex("19%sd12345ff" % sub)
    assert DoIP._matches(ask, bytes.fromhex("59%sd1234608" % sub)) is None
    assert DoIP._matches(ask, bytes.fromhex("59%sd1234508" % sub)) == "ok"
    assert DoIP._matches(ask, bytes.fromhex("7f1931")) == "nrc"


def test_extended_data_of_the_next_code_after_one_not_answered(p4, sim):
    sim.no_dtc_reply.add((0x1601, 0xD12345))
    sim.extended_data[(0x1601, 0xD12346)] = {1: b"\x07"}
    out = p4("dtc", "1601", "--extended", "D12345,D12346")
    assert "1601 extended D12345: no response" in out and "1601 extended D12346: status 08, records 0107" in out

