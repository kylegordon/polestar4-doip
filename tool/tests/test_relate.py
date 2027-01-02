"""`p4 pair`, `copies`, `findseries` and `refsweep` (p4doip/relate.py). Every value here is made up."""
import json
import random
import re
import time

import pytest

from p4doip import loader, relate, sources
from p4doip.cli import main

DAY, NEXT = "2025-03-10", "2025-03-11"
A, B, C, D = "1601:AAAA", "1601:BBBB", "1601:CCCC", "1602:DDDD"


def clock(sec):
    return "%02d:%02d:%02d" % (10 + sec // 3600, sec // 60 % 60, sec % 60)


def log(root, name, passes, day=DAY, every=1, per_pass=None):
    """A change-only watch log. passes: one {DID: value} per pass, `every` seconds apart; "lost" stops the polling for 100 s,
    "new" begins a new watch."""
    out, last, t = [], {}, 0
    n = per_pass or len(next(p for p in passes if isinstance(p, dict)))
    out.append("%s connected: %d reads per pass -> x" % (clock(t), n))
    for p in passes:
        if p == "lost":
            out.append("%s ERROR connection lost: x; reconnecting" % clock(t))
        if isinstance(p, str):
            t += 100
            last = {} if p == "new" else last
            out.append("%s connected: %d reads per pass -> x" % (clock(t), n))
            continue
        for key, v in p.items():
            if key not in last:
                out.append("%s %s %s" % (clock(t), key, v))
            elif last[key] != v:
                out.append("%s %s CHANGE %s -> %s" % (clock(t), key, last[key], v))
            last[key] = v
        t += every
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / ("watch-%s.log" % name)).write_text("\n".join(out) + "\n")


def snap(root, i, values, day=DAY):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / ("snap-s%02d.json" % i)).write_text(json.dumps({"t": "%sT%s+00:00" % (day, clock(60 * i)), "values": values}))


@pytest.fixture
def run(root, capsys):
    def go(*argv):
        main(list(argv))
        return capsys.readouterr().out
    return go


# -- references ----------------------------------------------------------------
def test_a_reference_is_a_signal_a_did_or_some_of_its_bytes():
    sigs = [{"id": "speed", "module": "1631", "did": "D003", "type": "u", "len": 2, "scale": 0.5, "confidence": "C"},
            {"id": "odo", "module": "1601,1650", "did": "DD01", "type": "u", "confidence": "C"},
            {"id": "state", "module": "1601", "did": "E37B", "values": {"01": "on"}, "confidence": "P"},
            {"id": "whose", "module": "1601", "did": "F190", "type": "u", "confidence": "C"}]
    p = bytes.fromhex("0102030405")
    ref = relate.ref_of("speed", sigs)
    assert (ref.key, ref.word(p), ref.number(p)) == ("1631:D003", b"\x01\x02", 129)
    assert relate.ref_of("odo@1650", sigs).key == "1650:DD01"
    assert relate.ref_of("state", sigs).number(b"\x01") is None
    ref = relate.ref_of("1601:aaaa@1+2", sigs)
    assert (ref.key, ref.word(p), ref.number(p), ref.number(b"\x01")) == (A, b"\x02\x03", 0x0203, None)
    assert relate.ref_of("1601:AAAA@3", sigs).word(p) == b"\x04\x05"
    for bad, why in (("odo", "several modules: odo@1601, odo@1650"), ("nothing", "neither a signal"), ("1601:AAAA@1+0", "at least one byte"),
                     ("1601:F190", "private"), ("whose", "private"), ("1011:FD50", "private"), ("1A01:ED20@4+2", "identifier")):
        with pytest.raises(SystemExit, match=re.escape(why)):
            relate.ref_of(bad, sigs)


def test_a_value_that_reads_as_an_identifier_is_not_shown():
    assert relate.shown("0102") == "0102"
    assert relate.shown("00" * 9) == "(9 bytes)"
    assert relate.shown("0A" * 8) == "0A" * 8
    assert relate.shown(b"a@bcd.ef".hex()) == "[hidden]"
    assert relate.num(12345678901) == "[number hidden]"


# -- pair ----------------------------------------------------------------------
def test_pair_finds_the_line_and_counts_passes_not_seconds(root, run):
    log(root, "a", [{A: "%04x" % (3 * x + 7), B: "%02x" % x} for x in (1, 5, 5, 5, 9, 2, 30)])
    snap(root, 1, {A: "0010", B: "03"})
    out = run("pair", A, B)
    assert "passes in 1 watch log(s): 5;" in out                 # the passes in which both stood still add nothing
    assert "a = 3 * b +7, r 1.0000; error: middle 0, 95 % within 0, largest 0" in out
    assert "snapshots and scans: 1;" in out


def test_pair_moved_reads_b_that_much_later(root, run):
    x = [(i * 37) % 101 for i in range(80)]
    log(root, "a", [{A: "%02x" % x[i], B: "%02x" % x[i - 6]} for i in range(80)], every=10)
    out = run("pair", A, B)
    assert re.search(r"moved: b read 60 s later, r 1\.0000", out)
    assert "r 1.0000; error" not in out and not re.search(r"300 s later, r 1\.0000", out)


def test_pair_takes_no_value_across_a_new_watch_or_from_the_first_pass_after_a_break(root):
    log(root, "a", [{A: "01", B: "01"}, {A: "02", B: "02"}, "new", {A: "05", B: "05"}, {A: "06", B: "06"}, "lost", {A: "07", B: "06"}]
        + [{A: "07", B: "07"}] * 20 + [{A: "08", B: "08"}])
    number = relate.ref_of(A, []).number
    w = next(loader.Archive().watches())
    assert [(p.a, p.b) for p in w.pairs(A, B, number, number)] == [(1, 1), (2, 2), (5, 5), (6, 6), (8, 8)]


def test_a_new_watch_without_one_of_the_two_gives_no_pair(root):
    log(root, "a", [{A: "01", B: "01"}, {A: "02", B: "02"}, "new", {A: "05"}, {A: "06"}, {A: "07"}])
    number = relate.ref_of(A, []).number
    w = next(loader.Archive().watches())
    assert [(p.a, p.b) for p in w.pairs(A, B, number, number)] == [(1, 1), (2, 2)]


def test_a_first_pass_cut_short_does_not_lose_the_log(root, run):
    lines = ["10:00:00 connected: 2 reads per pass -> x", "10:00:00 %s 00" % A, "10:00:01 ERROR connection lost: x; reconnecting",
             "10:10:00 connected: 2 reads per pass -> x", "10:10:01 %s 00" % B]
    for i in range(1, 9):
        lines += ["10:%02d:00 %s CHANGE %02x -> %02x" % (10 + i, A, i - 1, i), "10:%02d:01 %s CHANGE %02x -> %02x" % (10 + i, B, i - 1, i)]
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    (d / "watch-a.log").write_text("\n".join(lines) + "\n")
    assert "passes in 1 watch log(s): 8;" in run("pair", A, B)


def test_scans_without_times_are_not_called_far_apart(root, run):
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    (d / "scan-1601.jsonl").write_text("".join(json.dumps({"did": did, "tgt": "1601", "status": "ok", "data": "01", "t": DAY}) + "\n" for did in ("AAAA", "BBBB")))
    out = run("pair", A, B)
    assert "2 read(s) in scans carry no time" in out and "apart" not in out


def test_a_scan_that_reads_the_two_far_apart_is_named(root, run):
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    (d / "scan-1601.jsonl").write_text("".join(json.dumps({"did": did, "tgt": "1601", "status": "ok", "data": "01", "t": DAY + "T10:%02d:00+00:00" % i}) + "\n"
                                               for i, did in enumerate(("AAAA", "BBBB"))))
    assert "1 scan(s) hold both but read them more than 3 s apart" in run("pair", A, B)


def test_pair_uses_the_scans_too(root, run):
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    def rec(at, did, data):
        return {"did": did, "tgt": "1601", "status": "ok", "data": data, "t": DAY + at}
    recs = [r for i, x in enumerate((1, 4, 9)) for r in (rec("T10:%02d:00+00:00" % i, "AAAA", "%02x" % (2 * x)), rec("T10:%02d:01+00:00" % i, "BBBB", "%02x" % x))]
    recs += [rec("T10:30:00+00:00", "AAAA", "63"), rec("", "AAAA", "64")]     # nothing of B near it, and no time of day
    (d / "scan-1601.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    out = run("pair", A, B)
    assert "1 read(s) in scans carry no time of day" in out
    assert "snapshots and scans: 3;" in out and "a = 2 * b" in out


def test_pair_says_when_the_two_only_share_a_trend(root, run):
    log(root, "a", [{A: "%04x" % (1000 + x), B: "%04x" % (2 * x)} for x in range(200)], every=5)
    assert re.search(r"moved: b read 300 s later, r 1\.0000", run("pair", A, B))


def test_two_dids_read_far_apart_in_a_wide_watch_are_paired_only_when_the_pass_is_that_long(root, run):
    for name, per_pass in (("wide", 200), ("narrow", 2)):
        lines = ["10:00:00 connected: %d reads per pass -> x" % per_pass]
        for i in range(5):
            lines += ["10:%02d:00 %s %s%02x" % (i, A, "CHANGE %02x -> " % (i - 1) if i else "", i), "10:%02d:07 %s %s%02x" % (i, B, "CHANGE %02x -> " % (i - 1) if i else "", i)]
        d = root / "runs" / DAY
        d.mkdir(parents=True, exist_ok=True)
        (d / ("watch-%s.log" % name)).write_text("\n".join(lines) + "\n")
    out = run("pair", A, B)
    assert "passes in 1 watch log(s): 5;" in out and "equal in 5" in out and "1 log(s) hold both but gave no pair" in out
    assert "passes in 2 watch log(s): 10;" in run("pair", A, B, "--max-age", "8")


# -- copies --------------------------------------------------------------------
def test_copies_finds_the_bytes_at_any_place_and_either_way_round(root, run):
    for i in range(12):
        x = 0x1234 + 257 * i + i * i
        snap(root, i, {A: "%04x" % x, B: "ff%04x00" % x, C: x.to_bytes(2, "little").hex(), D: "%04x" % (x + 1)})
    out = run("copies", A)
    assert "2 place(s) hold the same bytes" in out
    assert re.search(r"1601:BBBB byte 1  snapshots: 12 of 12 equal, 12 values, by chance 8%", out)
    assert "1601:CCCC byte 0 (bytes reversed)" in out and D not in out


def test_two_flags_that_are_mostly_nought_are_no_copies(root, run):
    log(root, "a", [{A: "01" if x % 20 == 3 else "00", B: "01" if x % 20 == 11 else "00", C: "01" if x % 20 == 3 else "00"} for x in range(200)])
    out = run("copies", A)
    assert C in out and B not in out
    assert "changed with it at 20 of 20 changes" in out


def test_a_signal_of_bits_is_compared_with_all_bits_of_its_bytes(root, run, monkeypatch):
    monkeypatch.setattr(relate.decode, "load", lambda *a: [{"id": "flag", "module": "1601", "did": "AAAA", "bits": {"80": "on"}, "confidence": "C"}])
    relate._signals.cache_clear()
    for i in range(12):
        snap(root, i, {A: "c2" if i % 2 else "42", B: "c2" if i % 2 else "42"})
    assert "1601:BBBB byte 0" in run("copies", "flag")
    relate._signals.cache_clear()


def test_the_best_of_what_agrees_too_seldom_is_named(root, run):
    log(root, "a", [{A: "%02x" % x, B: "%02x" % (x if x % 5 < 2 else 255 - x % 3)} for x in range(200)])
    out = run("copies", A)
    assert "0 place(s) hold the same bytes" in out and "the nearest agrees too seldom: 1601:BBBB byte 0, 80 of 200 equal" in out


def test_copies_of_a_constant_are_not_claimed(root, run):
    log(root, "a", [{A: "07", B: "07"}] * 9)
    snap(root, 1, {A: "07", B: "07"})
    assert "it never changed" in run("copies", A)


def test_half_agreement_on_few_values_is_no_copy(root, run):
    for i in range(12):
        snap(root, i, {A: "%02x" % (i + 1), B: "%02x" % (i + 1 if i < 8 else 200 + i)})
    assert "0 place(s) hold the same bytes" in run("copies", A)


def test_a_long_value_that_moves_between_two_reads_of_a_snapshot_is_still_a_copy(root, run):
    for i in range(20):
        x = 0x12345678 + 99999 * i
        snap(root, i, {A: "%08x" % x, B: "%08x" % (x if i % 3 else x + 5), C: "%08x" % (x if i % 5 == 0 else 1)})
    out = run("copies", A)
    assert B in out and C not in out


def test_logs_in_which_the_two_never_met_speak_against_a_copy(root, run):
    log(root, "a", [{A: "%02x" % x, B: "%02x" % x} for x in range(20)])
    log(root, "b", [{A: "%02x" % (x % 100), B: "%02x" % (x % 100 + 100)} for x in range(400)])
    assert "0 place(s) hold the same bytes" in run("copies", A)
    log(root, "b", [{A: "05", B: "%02x" % (x % 100 + 100)} for x in range(400)])       # the reference stood still
    assert "0 place(s) hold the same bytes" in run("copies", A)


def test_a_copy_that_stands_still_in_each_log_is_found(root, run):
    for i in range(10):
        log(root, "w%d" % i, [{A: "%02x" % (i + 10), B: "%02x" % (i + 10), C: "%02x" % x} for x in range(6)])
    out = run("copies", A)
    assert "1601:BBBB byte 0  passes: 10 of 10 equal, 10 values" in out and "1 place(s)" in out


def test_a_reading_without_a_copy_did_change(root, run):
    log(root, "a", [{A: "%02x" % x, B: "ff"} for x in range(20)])
    out = run("copies", A)
    assert "20 different value(s) in 0 snapshot(s) and 1 watch log(s)" in out and "0 place(s) hold" in out


# -- findseries ----------------------------------------------------------------
SERIES = [3, 9, 4, 30, 12, 25, 7, 18, 1, 22, 16, 28]


def test_findseries_finds_a_line_of_the_series_at_any_width_order_and_sign(root, run):
    for i, x in enumerate(SERIES):
        noise = (i * 7919) % 251
        snap(root, i, {A: "%02x" % x, B: "%02x%04x" % (noise, 40 * x + 1000), "1601:BB03": (70000 * x).to_bytes(3, "little").hex(),
                       C: ((x - 10) & 0xFFFF).to_bytes(2, "big").hex(), D: "%02x" % noise})
    out = run("findseries", A)
    assert re.search(r"1601:BBBB byte 1, 2 bytes big  series = 0\.025 \* it -25; 12 snapshots, largest error [\d.e-]+ \(0\.0 %\)", out)
    assert "1601:BB03 byte 0, 3 bytes little" in out
    assert "1601:CCCC byte 0, 2 bytes big signed" in out
    assert D not in out and "3 DID(s) follow it" in out
    assert re.search(r"1601:BBBB byte 1, .*moved [1-9]\d* %", out)
    assert re.search(r"turned round by a quarter, a half and three quarters fits 0, 0 and 0 places", out)


def test_findseries_takes_values_from_a_file_and_from_the_app(root, run):
    for i, x in enumerate(SERIES):
        snap(root, i, {B: "%04x" % (10 * x)})
    path = root / "values.txt"
    path.write_text("# tyre\n" + "".join("snap-s%02d.json %g\n" % (i, x) for i, x in enumerate(SERIES)))
    assert "1601:BBBB byte 0, 2 bytes big  series = 0.1 * it" in run("findseries", "--values", str(path))
    path.write_text("".join("s%02d %g\n" % (i, x) for i, x in enumerate(SERIES)))
    assert "1601:BBBB byte 0, 2 bytes big" in run("findseries", "--values", str(path))
    path.write_text("".join("%sT%s+00:00 %g\n" % (DAY, clock(60 * i + 20), x) for i, x in enumerate(SERIES)))
    assert "1601:BBBB byte 0" in run("findseries", "--values", str(path), "--max-age", "25")
    path.write_text(path.read_text().replace("-", "").replace(":", "").replace("+0000", "Z"))
    assert "1601:BBBB byte 0" in run("findseries", "--values", str(path), "--max-age", "25")       # compact times
    path.write_text("".join("%sT%s+00:00 %g\n" % (DAY, clock(60 * i + 20), x) for i, x in enumerate(SERIES)))
    assert "0 snapshot(s) have a value" in run("findseries", "--values", str(path), "--max-age", "10")
    (root / "runs" / DAY / "outside.jsonl").write_text("".join(
        json.dumps({"t": "%sT%s+00:00" % (DAY, clock(60 * i)), "name": "app.range", "value": x, "unit": "km"}) + "\n" for i, x in enumerate(SERIES)))
    assert "1601:BBBB byte 0" in run("findseries", "app.range", "--max-age", "25")
    with pytest.raises(SystemExit, match="there is app.range"):
        run("findseries", "app.odometer")
    path.write_text("2025-03-10T10:00:00 5\n")
    with pytest.raises(SystemExit, match="line 1"):
        run("findseries", "--values", str(path))
    for argv in ([], [A, "--values", str(path)]):
        with pytest.raises(SystemExit, match="one of them"):
            run("findseries", *argv)


def test_a_reading_missing_from_a_snapshot_is_taken_from_the_nearest_read(root, run):
    log(root, "a", [{A: "%02x" % x} for x in SERIES], every=60)
    for i, x in enumerate(SERIES):
        snap(root, i, {B: "%04x" % (10 * x)})
    snap(root, 0, {B: "ffff"}, day=NEXT)                    # no read of A near it
    out = run("findseries", A)
    assert "12 snapshots" in out and "1601:BBBB byte 0, 2 bytes big" in out


def test_the_series_turned_round_is_searched_too(root, run):
    turned = SERIES[6:] + SERIES[:6]
    for i, x in enumerate(SERIES):
        snap(root, i, {A: "%02x" % x, B: "%02x" % turned[i]})
    assert re.search(r"fits 0, [1-9]\d* and 0 places", run("findseries", A))


def test_findseries_shows_that_a_counter_only_shares_the_trend(root, run):
    for i in range(24):
        snap(root, i, {A: "%04x" % (500 + 10 * i), B: "%04x" % (3 * i)})
    out = run("findseries", A)
    assert re.search(r"1601:BBBB .*moved 0 %", out)


def test_the_end_of_a_long_reply_is_searched(root, run):
    for i, x in enumerate(SERIES):
        snap(root, i, {A: "%02x" % x, B: "00" * 300 + "%02x" % (2 * x)})
    assert re.search(r"1601:BBBB byte (297|298|299|300), ", run("findseries", A))


def test_an_outside_value_stands_until_the_next_row():
    rows = [(0, 3.0), (1000, None), (2000, 5.0), (9000, 6.0), (9500, 7.0)]
    value = relate.standing_series(rows, 600)
    at = {-5: None, 10: 3, 990: 3, 1000: None, 1990: None, 2000: 5, 8000: 5, 8500: None, 9200: 6, 9400: None, 9500: 7, 9500 + relate.sources.STANDS + 1: None}
    assert {t: value(loader.Snapshot(DAY, "x", t, {}, 0, 0)) for t in at} == at


def test_an_outside_value_is_uncertain_before_the_next_number_though_a_gap_lies_between():
    for back in ([], [(3575, 3.0)]):     # the old value can come back before the new one
        value = relate.standing_series([(0, 3.0), (3570, None), *back, (3600, 5.0)], 600)
        assert [value(loader.Snapshot(DAY, "x", t, {}, 0, 0)) for t in (1200, 3540, 3572, 3600)] == [3, None, None, 5]


def test_a_snapshot_name_that_is_there_on_two_days_is_refused(root, run):
    for day in (DAY, NEXT):
        for i, x in enumerate(SERIES):
            snap(root, i, {B: "%02x" % (x + (day == NEXT))}, day=day)
    path = root / "values.txt"
    path.write_text("".join("s%02d %g\n" % (i, x) for i, x in enumerate(SERIES)))
    with pytest.raises(SystemExit, match="line 1: s00 is there on 2025-03-10 and on 2025-03-11: write DAY/s00"):
        run("findseries", "--values", str(path))
    for name in ("%s/s%02d", "%s/snap-s%02d", "%s/snap-s%02d.json"):
        path.write_text("".join(name % (NEXT, i) + " %g\n" % x for i, x in enumerate(SERIES)))
        out = run("findseries", "--values", str(path))
        assert "1601:BBBB byte 0" in out and "12 other snapshot(s) had no value of it" in out


def test_input_that_could_not_be_used_is_named(root, run):
    for i, x in enumerate(SERIES):
        snap(root, i, {A: "%02x" % x, B: "%02x" % x, **({C: "%02x" % x} if i < 3 else {})})
    path = root / "values.txt"
    path.write_text("".join("snap-s%02d.json %g\n" % (i, x) for i, x in enumerate(SERIES)) + "snap-S13.json 7\n20250310T230000Z 9\n")
    out = run("findseries", "--values", str(path))
    assert "2 line(s) of the file were used for no snapshot: 13, 14" in out and "1 are in too few of them" in out
    rows = [{"t": "%sT%s+00:00" % (DAY, clock(60 * i)), "name": "app.range", "value": x, "unit": "km"} for i, x in enumerate(SERIES)]
    outside = root / "runs" / DAY / "outside.jsonl"
    rows[-1]["value"] = None                                                  # none from then on
    outside.write_text("".join(json.dumps(r) + "\n" for r in [*rows, dict(rows[0], t="x")]))
    out = run("findseries", "app.range")
    assert "app.range: 11 snapshots" in out and "1 line(s) of outside.jsonl could not be used" in out
    outside.write_text("".join(json.dumps(r) + "\n" for r in [*rows, dict(rows[0], t="2025-03-10T12:00:00+00:00", unit="mi")]))
    with pytest.raises(SystemExit, match="more than one unit"):
        run("findseries", "app.range")
    outside.write_text("".join(json.dumps({k: v for k, v in r.items() if k != "unit"}) + "\n" for r in rows))
    with pytest.raises(SystemExit, match=r"there is none; 12 line\(s\) of outside.jsonl could not be used"):
        run("findseries", "app.range")
    path.write_text("2025-03-10T10:00:00Z 1\n2025-03-10T10:00:00+00:00 2\n")
    with pytest.raises(SystemExit, match="line 2: the same time as line 1"):
        run("findseries", "--values", str(path))


# -- refsweep ------------------------------------------------------------------
def test_a_stretch_of_a_state_goes_on_while_the_rest_of_the_reply_changes(root, run):
    log(root, "a", [{A: "%02x%02x" % (i >= 100, i), B: "0b" if i >= 100 else "0a"} for i in range(200)])
    out = run("refsweep", A + "@0+1")
    assert "changed 1 time(s)" in out
    assert re.search(r"tell its states apart: none \(2 DIDs not judged", out)
    w = next(loader.Archive().watches())
    assert {s[3] for s in relate._stretches(w, relate.ref_of(A + "@0+1", []))} == {0, 1}


def test_the_place_in_the_pass_is_that_of_the_watch_that_was_running(root, run):
    """A second watch in the file reads another DID, 4 s after the reference in every pass."""
    for n in "ab":
        lines = ["10:00:00 connected: 2 reads per pass -> x", "10:00:00 %s 00" % A, "10:00:01 %s 0%s" % (B, "1" if n == "a" else "2"),
                 "11:00:00 connected: 90 reads per pass -> x", "11:00:00 %s 00" % A, "11:00:04 %s 00" % C]
        for i in range(1, 12):
            lines += ["11:%02d:10 %s CHANGE %02x -> %02x" % (4 * i, A, i - 1, i), "11:%02d:14 %s CHANGE %02x -> %02x" % (4 * i, C, i - 1, i)]
        d = root / "runs" / DAY
        d.mkdir(parents=True, exist_ok=True)
        (d / ("watch-%s.log" % n)).write_text("\n".join(lines) + "\n")
    assert re.search(r"1601:CCCC: 22 of its changes, \d\.\d expected, in 2 log", run("refsweep", A))


def test_each_watch_has_its_own_place_in_the_pass(root):
    lines = []
    for hour, gap in ((10, 0), (11, 4)):
        lines += ["%d:00:00 connected: 2 reads per pass -> x" % hour, "%d:00:00 %s 00" % (hour, A), "%d:00:%02d %s 00" % (hour, gap, C)]
        for i in range(1, 4):
            lines += ["%d:%02d:10 %s CHANGE %02x -> %02x" % (hour, i, A, i - 1, i), "%d:%02d:%02d %s CHANGE %02x -> %02x" % (hour, i, 10 + gap, C, i - 1, i)]
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    (d / "watch-a.log").write_text("\n".join(lines) + "\n")
    w = next(loader.Archive().watches())
    # A pass of two DIDs is short, so an age of 4 s has to come from the number of reads per pass.
    w.per_pass = 200
    apart = relate._apart(w, A, C)
    assert [apart(c.t) for c in w.changes(A)] == [0, 0, 0, 4, 4, 4]


@pytest.mark.parametrize("header,place,settle", [("connected: 96 reads per pass, gap 0.05s, timeout 3s -> x", 8, 13), ("connected: 96 reads per pass -> x", 0, 5)])
def test_a_slowed_watch_is_taken_at_the_length_its_passes_had(root, header, place, settle):
    """Passes of 13 s, two DIDs read 8 s apart in each: further than the gateway's usual rate would put them."""
    lines = ["%s %s" % (clock(0), header), "%s %s 00" % (clock(1), A), "%s %s 00" % (clock(9), C), "%s pass 1: 13.0s, 96 answered, 0 failed" % clock(13)]
    for i in range(1, 8):
        lines += ["%s %s CHANGE %02x -> %02x" % (clock(13 * i + s), k, i - 1, i) for s, k in ((1, A), (9, C))]
        lines.append("%s pass %d: 13.0s, 96 answered, 0 failed" % (clock(13 * i + 13), i + 1))
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    (d / "watch-a.log").write_text("\n".join(lines) + "\n")
    w = next(loader.Archive().watches())
    assert {relate._apart(w, A, C)(c.t) for c in w.changes(A)} == {place}
    assert w.runs.settle == max(settle, sources.SETTLED) and w.pass_s == (13 if place else 4.8)
    with open(d / "watch-a.log", "a") as f:
        f.write("%s pass 9: 50.0s, 0 answered, 96 failed\n" % clock(154))      # one pass of missed reads
    w = next(loader.Archive().watches())
    assert (w.pass_s, w.usual_pass_s) == ((50, 13) if place else (4.8, 4.8))


@pytest.mark.parametrize("between,stretches", [("new", {0, 1}), ("lost", {0})])
def test_a_state_goes_on_through_a_lost_connection_but_not_into_a_new_watch(root, between, stretches):
    log(root, "a", [{A: "01", B: "00"}] * 30 + [between] + [{A: "01", B: "01"}] * 30)
    w = next(loader.Archive().watches())
    assert {s[3] for s in relate._stretches(w, relate.ref_of(A, []))} == stretches


def test_one_day_can_be_judged_and_what_was_not_is_counted(root, run):
    for n, k in (("a", 0), ("b", 5)):
        log(root, n, [{A: "%02x" % ((i * 37 + k) % 101), B: "%02x" % (200 - (i * 37 + k) % 101)} for i in range(60)], every=9)
    log(root, "c", [{A: "%02x" % (i * 31 % 101), C: "%02x" % (i % 7)} for i in range(5)])
    out = run("refsweep", A, "--date", DAY)
    assert re.search(r"rise and fall with it: 1 \(1 DIDs not judged: under 30 passes or 1 day", out) and "1601:BBBB: r -1.000" in out


def test_none_is_not_said_of_what_could_not_be_judged(root, run):
    for i in range(3):                                      # the reference stands still in each log and in every snapshot
        log(root, "w%d" % i, [{A: "%02x" % i, B: "%02x" % x} for x in range(40)])
    for i in range(14):
        snap(root, i, {A: "00", B: "%02x" % i})
    out = run("refsweep", "--number", A)
    assert "and in 14 snapshot(s)" in out
    for title in ("change with it", "rise and fall with it", "the same, in snapshots"):
        assert "%s: none (1 DIDs not judged" % title in out
    for i in range(3, 9):                                   # B moves in one log of six in which the reference changes
        log(root, "w%d" % i, [{A: "%02x" % (x + i), B: "%02x" % (x // 9 if i == 3 else 0)} for x in range(40)])
    assert "change with it: none\n" in run("refsweep", "--number", A)


def test_refsweep_state(root, run):
    for day in (DAY, NEXT):
        states = ["00"] * 40 + ["01"] * 40 + ["00"] * 50 + ["01"] * 45 + ["00"] * 40
        log(root, "a", [{A: s, B: "a%s" % s[1], C: "%02x" % (i // 7)} for i, s in enumerate(states)], day=day)
        for i, s in enumerate(["00", "01"] * 3):
            snap(root, i, {A: s, B: "a%s" % s[1], C: "05"}, day=day)
    out = run("refsweep", A)
    assert "== 1601:AAAA (a state)" in out
    assert "read in 2 watch log(s) on 2 day(s) and in 12 snapshot(s); changed 8 time(s), on 2 day(s)" in out
    assert re.search(r"change with it: 1\n  1601:BBBB: 8 of its changes, \d\.\d expected, in 2 log\(s\) on 2 day\(s\)", out)
    assert re.search(r"tell its states apart: 1 \(1 DIDs left out: more than 24 different replies\)\n  1601:BBBB: 1\.00; 00 \(6 times\): a0 250 s \| 01 \(4 times\): a1 170 s", out)
    assert re.search(r"the same, in snapshots: 1\n  1601:BBBB: 1\.00; 00: a0 6 \| 01: a1 6", out)


def test_refsweep_number(root, run):
    values = [(i * 37) % 101 for i in range(80)]
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % x, B: "00%02x" % (200 - x), C: "%02x" % ((i * 53) % 97)} for i, x in enumerate(values)], day=day, every=9)
    out = run("refsweep", A)
    assert "== 1601:AAAA (a number)" in out
    assert re.search(r"rise and fall with it: 1\n  1601:BBBB: r -1\.000 over 160 passes on 2 day\(s\); the same way in 2 of 2 single logs", out)


def test_refsweep_number_in_a_long_reply_and_in_snapshots(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % x, B: "000000%02x0000" % (200 - x)} for x in ((i * 37) % 101 for i in range(80))], day=day, every=9)
    for i, x in enumerate(SERIES + [40, 50]):
        snap(root, i, {A: "%02x" % x, B: "000000%02x0000" % (200 - x), C: "%02x" % (i * 53 % 97)})
    out = run("refsweep", "--number", A)
    assert "rise and fall with it: 1\n  1601:BBBB byte 3: r -1.000" in out
    assert re.search(r"the same, in snapshots: 1\n  1601:BBBB byte 3: r -1\.000 over 14", out)


def test_refsweep_compares_every_byte_that_moves(root, run):
    """A byte and a 2-byte word past byte 64, and a state beside a counter that makes every reply different."""
    values = [(i * 37) % 101 for i in range(80)]
    def reply(x, i):
        return "00" * 70 + "%02x" % (200 - x) + "00" * 5 + "%04x" % (20000 + 50 * x) + "%02x" % (i % 200)
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % x, B: reply(x, i)} for i, x in enumerate(values)], day=day, every=9)
    for i, x in enumerate(values[:16]):
        snap(root, i, {A: "%02x" % x, B: reply(x, i)})
    out = run("refsweep", "--number", A)
    assert "rise and fall with it: 3\n" in out and "the same, in snapshots: 3\n" in out      # those two and byte 76 alone, not every word that holds one
    assert out.count("1601:BBBB byte 70: r -1.000") == 2 and out.count("1601:BBBB byte 76-77: r 1.000") == 2 and "only the first" not in out


def test_refsweep_state_in_one_byte_of_a_long_reply(root, run):
    states = (["00"] * 30 + ["01"] * 30) * 3
    for day in (DAY, NEXT):
        log(root, "a", [{A: s, B: "00" * 70 + "a%s%02x" % (s[1], i % 200)} for i, s in enumerate(states)], day=day)
    for i, s in enumerate(states[20:50]):
        snap(root, i, {A: s, B: "00" * 70 + "a%s%02x" % (s[1], i)})
    out = run("refsweep", "--state", A)
    assert re.search(r"tell its states apart: 1 \(2 part\(s\) of 1 DIDs left out: [^)]*\)\n  1601:BBBB byte 70: 1\.00; 00 \(6 times\): a0 \d+ s \| 01 \(6 times\): a1 ", out)
    assert re.search(r"the same, in snapshots: 1 \(2 part\(s\) of 1 DIDs left out: [^)]*\)\n  1601:BBBB byte 70: 1\.00;", out)


def only_hidden(out):
    """Bytes of 1601:BBBB are listed, and none with a value."""
    rows = [x for x in out.splitlines() if "1601:BBBB byte" in x]
    return bool(rows) and all(re.fullmatch(r"(\[hidden\] \d+( s)?(, )?)+", part.split(": ")[-1]) for x in rows if "of its changes" not in x for part in x.split("; ", 1)[1].split(" | "))


def test_a_byte_of_an_identifier_is_not_shown_as_a_state(root, run):
    x, y = b"a@bcd.ef".hex(), b"g@hij.kl".hex()
    log(root, "a", [{A: s, B: (y if s == "01" else x) + "%02x" % (i % 200)} for i, s in enumerate((["00"] * 30 + ["01"] * 30) * 3)])
    assert only_hidden(run("refsweep", "--state", A))


def test_a_byte_of_packed_digits_is_not_shown_as_a_state(root, run):
    x, y = "8944" "1000" "123456" "789012", "8944" "1000" "987654" "321098"
    log(root, "a", [{A: s, B: (y if s == "01" else x) + "%02x" % (i % 200)} for i, s in enumerate((["00"] * 30 + ["01"] * 30) * 3)])
    out = run("refsweep", "--state", A)
    assert only_hidden(out)


def test_a_part_with_too_many_values_is_counted_beside_one_that_fits(root, run):
    states = (["00"] * 30 + ["01"] * 30) * 3
    log(root, "a", [{A: s, B: "%02x%02x" % (i % 2, i % 90 + 100 * int(s))} for i, s in enumerate(states)])
    for i, s in enumerate(states[20:50]):
        snap(root, i, {A: s, B: "%02x%02x" % (i % 2, i + 100 * int(s))})
    out = run("refsweep", "--state", A)
    assert "tell its states apart: none (2 part(s) of 1 DIDs left out: more than 24 different replies)" in out
    assert "the same, in snapshots: none (2 part(s) of 1 DIDs left out: more than 12 different replies)" in out


def test_parts_of_a_short_reply_are_compared(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % x, B: "%02x00%02x" % (i * 53 % 97, x)} for i, x in enumerate(i * 37 % 101 for i in range(80))], day=day, every=9)
    for i, x in enumerate(SERIES):
        snap(root, i, {A: "%02x" % x, B: "%02x00%02x" % (i * 53 % 97, x)})
    assert run("refsweep", "--number", A).count("1601:BBBB byte 2: r 1.000") == 2


def test_a_part_read_too_seldom_is_counted(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % x, B: "%02x" % (i * 53 % 97) + "00" * 9 + ("00" * 60 + "%02x" % x if i % 8 == 0 else "")} for i, x in enumerate(i * 37 % 101 for i in range(80))], day=day, every=9)
    assert re.search(r"rise and fall with it: none \(\d+ part\(s\) of 1 DIDs not judged", run("refsweep", "--number", A))


def test_a_byte_some_replies_are_too_short_for_is_absent_there(root, run):
    log(root, "a", [{A: s, B: "000000" if i % 3 else "00" * 5 + "07"} for i, s in enumerate((["00"] * 30 + ["01"] * 30) * 3)])
    out = run("refsweep", "--state", A)
    assert "tell its states apart: none" in out
    log(root, "a", [{A: s, B: "000000" if s == "00" else "00" * 5 + "07"} for s in (["00"] * 30 + ["01"] * 30) * 3])
    assert "1601:BBBB: 1.00; 00 (3 times): 000000" in run("refsweep", "--state", A)


def test_the_byte_is_named_when_a_counter_makes_every_reply_different(root, run):
    log(root, "a", [{A: s} for s in (["00"] * 30 + ["01"] * 30) * 3])
    for i, s in enumerate(["00", "01"] * 6):
        snap(root, i, {A: s, B: "00" * 70 + s + "%02x" % i})
    assert re.search(r"the same, in snapshots: 1 .*\n  1601:BBBB byte 70: 1\.00;|the same, in snapshots: 1\n  1601:BBBB byte 70: 1\.00;", run("refsweep", "--state", A))


def test_a_byte_that_switches_beside_a_counter_changes_with_it(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: s, B: "00" * 70 + s + "%02x" % (i % 200)} for i, s in enumerate(["00"] * 40 + ["01"] * 47 + ["00"] * 55 + ["01"] * 38 + ["00"] * 44)], day=day)
    assert "change with it: 1\n  1601:BBBB byte 70: 8 of its changes" in run("refsweep", "--state", A)


def test_snapshots_too_short_for_the_reference_are_not_counted_as_read(root, run):
    log(root, "a", [{A: "000000%02x" % (i % 30)} for i in range(60)])
    for i in range(16):
        snap(root, i, {A: "0000", B: "%02x" % i})
    out = run("refsweep", "--number", A + "@3+1")
    assert "in 0 snapshot(s)" in out and "16 more snapshot(s) hold a reply that gives no value" in out


def test_a_byte_that_moves_only_from_log_to_log_is_compared(root, run):
    for day, base, b in ((DAY, 0, "10"), (NEXT, 100, "80")):
        log(root, "a", [{A: "%02x" % (base + i * 37 % 40), B: "00" * 70 + b} for i in range(40)], day=day, every=9)
    assert "1601:BBBB byte 70: r 0.866" in run("refsweep", "--number", A)


def test_a_long_reply_only_snapshots_hold_is_compared(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % (i * 37 % 101)} for i in range(80)], day=day, every=9)
    for i, x in enumerate(SERIES):
        snap(root, i, {A: "%02x" % x, D: "00" * 70 + "%02x" % (200 - x)})
    assert "1602:DDDD byte 70: r -1.000" in run("refsweep", "--number", A)


def test_a_byte_of_an_identifier_only_snapshots_hold_is_not_shown(root, run):
    x, y = b"a@bcd.ef".hex(), b"g@hij.kl".hex()
    log(root, "a", [{A: s} for s in (["00"] * 30 + ["01"] * 30) * 3])
    for i, s in enumerate(["00", "01"] * 10):      # the counter: without it the whole reply does as well as its bytes, which are then not listed anyway
        snap(root, i, {A: s, B: (y if s == "01" else x) + "%02x" % i})
    assert only_hidden(run("refsweep", "--state", A))


def test_a_signed_word_in_a_long_reply(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % x, B: "00" * 70 + "%04x" % (((x - 50) * 50) & 0xFFFF)} for x in (i * 37 % 101 for i in range(80))], day=day, every=9)
    assert "1601:BBBB byte 70-71 signed: r 1.000" in run("refsweep", "--number", A)


STATES = ["00"] * 40 + ["01"] * 47 + ["00"] * 55 + ["01"] * 38 + ["00"] * 44


def test_a_byte_counts_in_a_log_where_it_alone_moves(root, run):
    log(root, "a", [{A: s, B: "00" * 70 + s + "00"} for s in STATES])
    log(root, "a", [{A: s, B: "00" * 70 + s + "%02x" % (i % 200)} for i, s in enumerate(STATES)], day=NEXT)
    assert "1601:BBBB byte 70: 8 of its changes" in run("refsweep", "--state", A)


def test_the_byte_is_listed_beside_a_busy_reply_that_also_qualifies(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: s, B: s + "%02x" % (i // 20)} for i, s in enumerate(STATES * 3)], day=day)
    out = run("refsweep", "--state", A).split("tell its")[0]
    assert "1601:BBBB byte 0: " in out


@pytest.mark.parametrize("where", ["log", "snapshots"])
@pytest.mark.parametrize("x, y", [("00" * 8, b"g@hij.kl".hex()), ("1234567890" + "00" * 10, "1987654320" + "00" * 10), ("00" * 10 + "0123456789", "00" * 10 + "0987654321")])
def test_an_identifier_in_some_replies_hides_the_bytes_of_all(root, run, where, x, y):
    rows = [{A: s, B: (y if s == "01" else x) + "%02x" % (i % 200)} for i, s in enumerate((["00"] * 3 + ["01"] * 3) * 20)]
    if where == "log":
        log(root, "a", rows)
    else:
        log(root, "a", [{A: r[A]} for r in rows])
        for i, r in enumerate(rows[:20]):
            snap(root, i, r)
    assert only_hidden(run("refsweep", "--state", A))


def test_the_reference_is_not_shown_when_it_is_part_of_packed_digits(root, run):
    x, y = "8944" "1000" "123456" "789012", "8944" "1000" "987654" "321098"
    rows = [{A: y if s == "01" else x, B: s} for s in STATES]
    log(root, "a", rows)
    for i, r in enumerate(rows[30:50]):
        snap(root, i, r)
    for part, digits in (("@4+4", ("12345678", "98765432")), ("@4+1", ("12 ", "98 ", "12:", "98:"))):
        out = run("refsweep", "--state", A + part)
        assert "1601:BBBB: 1.00; [hidden]" in out and not any(d in line for line in out.splitlines() if "1601:BBBB" in line or line.startswith("values") for d in digits)


def test_a_byte_only_one_state_has_is_told_by_its_absence(root, run):
    log(root, "a", [{A: s, B: "00%02x" % (i % 200) + ("07" if s == "01" else "")} for i, s in enumerate((["00"] * 30 + ["01"] * 30) * 3)])
    out = run("refsweep", "--state", A)
    assert "1601:BBBB byte 2: 1.00; 00 (3 times): absent" in out


def test_one_byte_replies_count_for_byte_0(root, run):
    log(root, "a", [{A: "00"}, {A: "01"}])
    for i, x in enumerate(SERIES + SERIES[::-1]):
        snap(root, i, {A: "%02x" % x, B: "%02x" % x + ("00000001" if i % 2 else "")})
    assert "1601:BBBB byte 0: r 1.000 over %d" % (2 * len(SERIES)) in run("refsweep", "--number", A)


def test_a_signed_number_after_a_reply_of_another_length(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % x, B: "%04x" % (3 * (x - 50) & 0xFFFF) if i else "00000000"} for i, x in enumerate(i * 37 % 101 for i in range(80))], day=day, every=9)
    assert "1601:BBBB (2 bytes) signed: r 1.000" in run("refsweep", "--number", A)


LONG = [(i * 7919) % 2003 for i in range(80)]


def turned(x, size=2):
    return (x & (1 << 8 * size) - 1).to_bytes(size, "little").hex()


@pytest.mark.parametrize("reply, name", [
    (lambda x: turned(x), "1601:BBBB low byte first"), (lambda x: turned(x, 4), "1601:BBBB low byte first"),
    (lambda x: "00" * 70 + turned(x), "1601:BBBB byte 70-71 low byte first"), (lambda x: "00" * 70 + turned(x - 900), "1601:BBBB byte 70-71 low byte first signed")])
def test_a_number_stored_low_byte_first_is_found(root, run, reply, name):
    rows = [{A: "%04x" % x, B: reply(x)} for x in LONG]
    for day in (DAY, NEXT):
        log(root, "a", rows, day=day, every=9)
    for i, r in enumerate(rows[:16]):
        snap(root, i, r)
    out = run("refsweep", "--number", A)
    assert "  %s: r 1.000 over 160 passes" % name in out and "  %s: r 1.000 over 16\n" % name in out


def test_a_number_read_low_byte_first_is_listed_only_where_it_goes_better():
    def left(**r):
        names = {"whole": "K", "low": "K low byte first", "b0": "K byte 0", "b1": "K byte 1", "word": "K byte 4-5", "turned": "K byte 4-5 low byte first signed", "b5": "K byte 5"}
        kept = [x[0] for x in relate._worth([(names[k], v) for k, v in r.items()])]
        return [k for k in r if names[k] in kept]
    assert left(whole=.95, low=.95) == ["whole"] and left(whole=.95, low=.99) == ["low"]
    assert left(low=.99, b1=.99) == ["b1"] and left(low=.99, b1=.98) == ["low"]
    assert left(whole=.93, low=.95, b1=.95) == ["whole", "b1"]          # not listed itself, so it hides nothing
    assert left(low=.99, turned=.98) == ["low"] and left(low=.955, b1=.96, turned=.95) == ["b1", "turned"]
    assert left(word=-.99, turned=.9, b5=.85) == ["word", "b5"] and left(word=.9, turned=-.99, b5=.98) == ["turned", "b5"]


def test_the_faster_count_of_common_changes_is_the_plain_one():
    def plain(own, other, apart, polled):
        def count(by):
            return sum(any(abs(x - t - by - d) <= relate.CO_S for x in other for d in (0.0, apart(t))) for t in own)
        width = 2 * relate.CO_S + 1
        rate = sum(min(1.0, len(other) * (width + min(width, abs(apart(t)))) / polled) for t in own)
        return count(0), max(rate, sum(count(by) for by in relate.MOVED) / 4)
    rnd = random.Random(4)
    for _ in range(60):
        own, other = (sorted(float(rnd.randrange(900)) for _ in range(rnd.randrange(1, 40))) for _ in range(2))
        gap = rnd.choice([0.0, 1.0, 7.0, -12.0])
        which = sorted(rnd.sample(range(len(other)), rnd.randrange(len(other) + 1)))
        apart = lambda t: gap if t > 300 else 0.0      # noqa: E731, B023
        got = relate.Meetings(own, other, apart, 1000.0).of(which)
        assert got == pytest.approx(plain(own, [other[i] for i in which], apart, 1000.0))


def test_the_faster_rank_correlation_is_the_plain_one():
    rnd = random.Random(8)
    for values in (range(20), range(65500, 65536), [3, 256, 40000], range(0, 65536, 77)):
        entries = [relate.Entry(day, [float(rnd.randrange(15)) for _ in range(90)], [rnd.choice(values).to_bytes(2, "big") for _ in range(90)]) for day in (DAY, NEXT)]
        xs = [x for e in entries for x in e.numbers]
        whole = next(c for c in relate.columns(B, entries, relate.Shape((0, 1), False)) if c.channel == B)
        got = relate.best_r(whole)
        assert len(got) == 2
        for name, r, how in got:
            ys = [int.from_bytes(p, "little" if relate.LOW in name else "big", signed="signed" in name) for e in entries for p in e.replies]
            assert r == pytest.approx(relate.rank_r(xs, ys)) and ys == [how(y) for y in whole.own]


def test_only_missing_bytes_with_the_same_figures_share_a_line():
    gone = {B: frozenset({1, 2, 3, 4})}
    rows = [("%s byte %d" % (B, i), n, 2.5) for i, n in ((1, 8), (2, 8), (3, 6), (4, 8), (5, 8))] + [(B, 8, 2.5), (C + " byte 1", 8, 2.5)]
    got = relate._once(rows, gone)
    assert sorted(x[0] for x in got) == sorted([B + " bytes 1-2, 4, missing in some replies and else the same", B + " byte 3", B + " byte 5", B, C + " byte 1"])
    assert all(x[1:] == ((6, 2.5) if x[0].endswith("byte 3") else (8, 2.5)) for x in got)


def test_a_long_random_reply_is_quick(root, run):
    rnd = random.Random(1)
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%04x" % x, B: "%0800x" % rnd.getrandbits(3200)} for x in LONG * 4], day=day)
    begin = time.perf_counter()
    assert "rise and fall with it: none\n" in run("refsweep", "--number", A)
    assert time.perf_counter() - begin < 20      # 2 s on the owner's PC


def test_reads_without_a_value_are_counted(root, run):
    log(root, "a", [{A: "NRC 22" if i == 9 else "%02x" % i, B: "no response" if i % 10 == 5 else "01", C: "00"} for i in range(40)])
    (root / "runs" / DAY / "snap-s1.json").write_text(json.dumps({"t": "%sT11:00:00+00:00" % DAY, "values": {A: "05", B: "NRC 31", C: "no response"}}))
    (root / "runs" / DAY / "snap-s2.json").write_text(json.dumps({"t": "%sT11:10:00+00:00" % DAY, "values": {B: "NRC 31"}}))
    out = run("refsweep", "--number", A)
    assert "times a read gave no value (refused or no answer; a log has one line however long it lasts), not compared: 1 of the reference and 4 of 1 other DIDs in those logs, 2 in those snapshots\n" in out
    log(root, "a", [{A: "%02x" % i} for i in range(9)], day=NEXT)
    assert "gave no value" not in run("refsweep", "--number", A, "--date", NEXT)


def test_bytes_that_are_only_missing_in_some_replies_give_one_line(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: s, B: "%02x" % (i % 200) + ("00" * 69 + "0705a%s" % s[1] if s == "01" else "")} for i, s in enumerate(STATES)], day=day)
    for i, s in enumerate(STATES[30:60]):
        snap(root, i, {A: s, B: "%02x" % i + ("00" * 69 + "0705a%s" % s[1] if s == "01" else "")})
    out = run("refsweep", "--state", A)
    line = "  1601:BBBB bytes 1-72, missing in some replies and else the same: "
    assert out.count(line) == 3 and out.count("1601:BBBB") == 3
    assert line + "8 of its changes" in out and line + "1.00; 00 (6 times): absent" in out and re.search(r"01 \(4 times\): there \d+ s", out) and "01: there" in out


def test_a_byte_that_also_differs_is_not_called_only_missing():
    first, differ, missing = relate._moving([b"\x01", b"\x01\x02\x03", b"\x01\x02\x04", b"\x01\x02"])
    assert len(first) == 3 and differ == {2} and missing == {1, 2}


def test_a_short_reply_does_not_hide_a_part_of_the_long_ones(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x" % x, B: "00" * 70 + "%02x" % (x // 3) if i % 4 else "%02x" % x} for i, x in enumerate(i * 37 % 101 for i in range(160))], day=day, every=9)
    assert "1601:BBBB byte 70: r " in run("refsweep", "--number", A)


def test_a_reply_too_short_for_the_reference_is_no_change(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "0000" if i % 7 == 3 else "000000" + s, B: s} for i, s in enumerate(STATES)], day=day)
    n = int(re.search(r"changed (\d+) time", run("refsweep", "--state", A + "@3+1"))[1])
    assert 4 <= n <= 8


def test_the_rest_of_the_references_own_reply_is_compared(root, run):
    log(root, "a", [{A: "00"}, {A: "01"}])
    for i, x in enumerate(SERIES):
        snap(root, i, {A: "%02x00%02x" % (x, 200 - x)})
    out = run("refsweep", "--number", A + "@0+1")
    assert "1601:AAAA byte 2: r -1.000" in out and "1601:AAAA byte 0" not in out


def test_bytes_too_few_logs_reach_are_counted_as_not_judged(root, run):
    log(root, "a", [{A: s, B: "000000"} for s in STATES])
    log(root, "a", [{A: s, B: "00" * 70 + s + "00"} for s in STATES], day=NEXT)
    assert re.search(r"change with it: none \(69 part\(s\) of 1 DIDs not judged", run("refsweep", "--state", A))


@pytest.mark.parametrize("value, private", [("123456789f", True), ("a123456789", True), ("12345678", True), ("8944" "1000" "123456" "789012", True), ("1234567890" + "00" * 10, True),
    ("00" * 10 + "0123456789", True), ("000001", False), ("00000001", False), ("010203", False), ("ff12345678ff", True), ("0000000102", False), ("00" * 70 + "a031", False), ("12" + "00" * 10 + "34", False),
    ("1234567f", True), ("f1234567", True), ("00001234567f", True), ("ab1234567fcd", True), ("a1234567fb", False), ("123456ff", False), ("0000012f", False), ("ff34567f", False),
    ("ffff1234567f", True), ("fff1234567ff", True), ("ffff123456ff", False), ("a1234567ff", False)])
def test_what_may_be_an_identifier(value, private):
    assert relate._may_identify(relate._suspect([value])) is private


def test_a_catalogued_did_is_hidden_for_text_only():
    digits, text = relate._suspect(["12345678"]), relate._suspect([b"g@hij.kl".hex()])
    assert relate._may_identify(digits) and not relate._may_identify(digits, known=True) and relate._may_identify(text, known=True)


def test_an_empty_reply_in_many_logs_does_not_unhide_an_identifier(root, run):
    log(root, "a", [{A: s, B: "12345678ff" if s == "01" else "ffffffffff"} for s in STATES])
    for day in ("2026-12-03", "2026-12-04", "2026-12-05"):
        log(root, "a", [{A: "00", B: "ffffff00ff"}] * 5, day=day)
    out = run("refsweep", "--state", A)
    assert "[hidden]" in out and "12345678" not in out


def test_a_reference_whose_last_byte_never_changes_is_not_its_own_rest(root, run):
    log(root, "a", [{A: s + "00"} for s in STATES])
    assert "change with it: none\n" in run("refsweep", "--state", A + "@0+2")


def test_the_rest_of_the_own_reply_is_counted_when_not_judged(root, run):
    log(root, "a", [{A: s + s} for s in STATES])
    assert re.search(r"change with it: none \(1 DIDs not judged", run("refsweep", "--state", A + "@0+1"))


def test_a_measurement_with_digits_by_chance_is_shown(root, run):
    log(root, "a", [{A: s, B: "1234567%d" % i if i % 9 == 0 else "00%02xabcd" % (i % 7)} for i, s in enumerate(["00"] * 30 + ["01"] * 30)])
    assert "[hidden]" not in run("refsweep", "--state", A)


def test_a_whole_reply_of_packed_digits_is_not_shown(root, run):
    for i, s in enumerate(STATES[30:60]):
        snap(root, i, {A: s, B: "123456789f" if s == "00" else "198765432f"})
    log(root, "a", [{A: s, B: "123456789f" if s == "00" else "198765432f"} for s in STATES])
    out = run("refsweep", "--state", A)
    assert re.search(r"1601:BBBB: 1\.00; 00 \(\d times\): \[hidden\]", out) and re.search(r"1601:BBBB: 1\.00; 00: \[hidden\]", out) and "123456789" not in out and "198765432" not in out


def test_a_word_in_the_rest_of_the_references_own_reply_is_compared(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%02x%04x" % (x, 0x0ff0 + 3 * x)} for x in (i * 37 % 101 for i in range(80))], day=day, every=9)
    out = run("refsweep", "--number", A + "@0+1")
    assert "1601:AAAA byte 1-2: r 1.000" in out and "byte 0" not in out.split("rise and fall")[1]


def test_refsweep_finds_a_value_that_crosses_zero(root, run, monkeypatch):
    monkeypatch.setattr(relate.decode, "load", lambda *a: [{"id": "angle", "module": "1601", "did": "AAAA", "type": "s", "confidence": "C"}])
    relate._signals.cache_clear()
    values = [(i * 37) % 101 - 50 for i in range(80)]
    for day in (DAY, NEXT):
        log(root, "a", [{A: "%04x" % (x & 0xFFFF), B: "%04x" % (x & 0xFFFF)} for x in values], day=day, every=9)
    for i, x in enumerate(values[:16]):
        snap(root, i, {A: "%04x" % (x & 0xFFFF), B: "%04x" % (x & 0xFFFF)})
    out = run("refsweep", "angle")
    assert "1601:BBBB signed: r 1.000 over 160 passes on 2 day(s); the same way in 2 of 2" in out and "1601:BBBB signed: r 1.000 over 16\n" in out
    relate._signals.cache_clear()


def test_replies_with_too_many_values_are_counted(root, run):
    states = (["00"] * 30 + ["01"] * 30) * 3
    log(root, "a", [{A: s, B: "%02x" % (i % 200), C: "NRC 22"} for i, s in enumerate(states)])
    for i, s in enumerate(states[25:45]):
        snap(root, i, {A: s, B: "%02x" % i})
    out = run("refsweep", "--state", A)
    assert "tell its states apart: none (1 DIDs left out: more than 24 different replies)" in out
    assert "the same, in snapshots: none (1 DIDs left out: more than 12 different replies)" in out


def test_readings_that_only_change_in_the_same_minutes_do_not_change_together():
    """Both change every few seconds while driving and never when parked: by the rate over the whole log they meet far too often."""
    drive = [float(t) for t in range(1000, 1600, 10)]
    other = [t + 4 for t in drive]
    met, expected = relate._met(drive, [t + 1 for t in drive], lambda t: 0, 20000)
    assert met == 60 and expected >= 40 and relate.CO_LIFT * expected > met
    assert relate._met(drive, other, lambda t: 0, 20000)[0] == 0
    assert relate._met(drive, other, lambda t: 4, 20000)[0] == 60          # read 4 s later in every pass
    met, expected = relate._met([1000.0, 3000.0, 7000.0], [1001.0, 3001.0, 7001.0], lambda t: 0, 20000)
    assert met == 3 and expected < 0.01


def test_a_state_is_told_by_its_number_of_values_unless_said(root, run):
    log(root, "a", [{A: "%02x" % (x % 3), B: "00"} for x in range(20)])
    log(root, "b", [{B: "%02x" % x, C: "00"} for x in range(20)])
    out = run("refsweep", A, B)
    assert "1601:AAAA (a state)" in out and "1601:BBBB (a number)" in out
    assert "1601:AAAA (a number)" in run("refsweep", "--number", A)


@pytest.mark.parametrize("ref,why", [(A, "name some of its 9 bytes"), (A + "@20", "no reply reaches those bytes, the longest has 9"), ("a_state", "is a state, not a number")])
def test_a_reference_without_a_number_is_refused_with_the_reason(root, run, monkeypatch, ref, why):
    monkeypatch.setattr(relate.decode, "load", lambda *a: [{"id": "a_state", "module": "1601", "did": "AAAA", "values": {"01": "on"}, "confidence": "P"}])
    relate._signals.cache_clear()
    log(root, "a", [{A: "%018x" % x, B: "%02x" % x} for x in range(20)])
    for argv in (["pair", ref, B], ["findseries", ref], ["refsweep", "--number", ref]):
        with pytest.raises(SystemExit, match=why):
            run(*argv)
    assert "20 of" in run("copies", A + "@8+1")
    with pytest.raises(SystemExit, match="no reply reaches"):
        run("copies", A + "@20")
    relate._signals.cache_clear()


@pytest.mark.parametrize("where", ["snap", "scan"])
def test_an_identifier_outside_the_watches_is_refused_on_either_side(root, run, where):
    vin = (b"YSMTEST" + b"0000123456").hex()
    log(root, "a", [{B: "%02x" % x} for x in range(9)])
    if where == "snap":
        snap(root, 1, {A: vin, B: "01"})
    else:
        (root / "runs" / DAY / "scan-1601.jsonl").write_text(json.dumps({"did": "AAAA", "tgt": "1601", "status": "ok", "data": vin, "t": DAY}) + "\n")
    for argv in (["pair", A + "@13+4", B], ["pair", B, A + "@13+4"], ["findseries", A + "@13+4"], ["refsweep", A + "@13+4"]):
        with pytest.raises(SystemExit, match="reads as an identifier"):
            run(*argv)


def test_refsweep_hides_the_identifiers_of_another_did(root, run):
    x, y = b"a@bcd.ef".hex(), b"g@hij.kl".hex()
    log(root, "a", [{A: s, B: y if s == "01" else x} for s in (["00"] * 30 + ["01"] * 30) * 3])
    for i, s in enumerate(["00", "01"] * 3):
        snap(root, i, {A: s, B: y if s == "01" else x})
    out = run("refsweep", "--state", A)
    assert out.count(B + ": 1.00") == 2 and "[hidden]" in out and x not in out and y not in out


def test_some_bytes_of_an_identifier_are_not_shown(root, run):
    vin = (b"YSMTEST" + b"0000123456").hex()
    log(root, "a", [{A: vin if x else "00" * 17, B: "%02x" % x} for x in range(20)])      # a placeholder first
    for argv in (["pair", A + "@13+4", B], ["refsweep", A + "@13+4"], ["findseries", A + "@13+4"]):
        with pytest.raises(SystemExit, match="reads as an identifier"):
            run(*argv)


def test_a_copied_log_counts_once(root, run):
    log(root, "a", [{A: "%02x" % x, B: "%02x" % x} for x in range(20)])
    d = root / "runs" / DAY
    text = (d / "watch-a.log").read_text()
    (d / "pi-watch-a.log").write_text("".join(text.splitlines(True)[:12]))      # pulled while it was being written
    out = run("pair", A, B)
    assert "passes in 1 watch log(s): 20;" in out and "1 log(s) left out as copies: 2025-03-10/pi-watch-a.log" in out


@pytest.mark.parametrize("argv", [["pair", A, B], ["findseries", A]])
def test_an_age_of_nought_is_refused(root, run, argv):
    with pytest.raises(SystemExit, match="above 0"):
        run(*argv, "--max-age", "0")


# -- all four ------------------------------------------------------------------
@pytest.mark.parametrize("argv", [["pair", A, B], ["copies", A], ["findseries", A], ["refsweep", A], ["refsweep", "--state", C]])
def test_several_processes_give_the_same_as_one(root, run, monkeypatch, argv):
    for day in (DAY, NEXT, "2025-03-12"):
        for k, n in enumerate("ab"):
            log(root, n, [{A: "%02x" % (i * 37 % 101 + k), B: "%02x" % (i * 37 % 101 + k), C: "%02x" % (i // 9 % 2)} for i in range(60)], day=day, every=3)
        for i, x in enumerate(SERIES):
            snap(root, i, {A: "%02x" % x, B: "%02x" % x, C: "00"}, day=day)
    argv = [*argv, "--since", NEXT]
    one = run(*argv)
    assert re.search(r"2 day\(s\)|24 snapshot|in 4 watch log", one) and "copies:" not in one
    used = []
    pool = loader.ProcessPoolExecutor
    for module in (loader, relate):
        monkeypatch.setattr(module, "ProcessPoolExecutor", lambda *a, **k: used.append(1) or pool(*a, **k))
    monkeypatch.setattr(loader, "POOL_FROM", 1)
    assert run(*argv) == one and used


@pytest.mark.parametrize("argv", [["pair", "1601:F190", A], ["copies", "1201:F13F"], ["findseries", "1A01:281F"], ["refsweep", "1601:F18C"]])
def test_private_dids_are_refused(root, run, argv):
    with pytest.raises(SystemExit, match="private or carries an identifier"):
        run(*argv)


def test_days_can_be_chosen_and_unread_input_is_named(root, run):
    log(root, "a", [{A: "%02x" % x, B: "%02x" % x} for x in range(9)])
    log(root, "b", [{A: "%02x" % x, B: "%02x" % x} for x in range(5)], day=NEXT)
    with open(root / "runs" / NEXT / "watch-b.log", "a") as f:
        f.write("10:20:00 nonsense\n")
    (root / "runs" / NEXT / "snap-x.json").write_text("{")
    out = run("pair", A, B, "--date", NEXT)
    assert "passes in 1 watch log(s): 5;" in out
    assert "2025-03-11/snap-x.json: not read" in out and "1 line(s) of the files read were not understood" in out
    assert "not understood" not in run("pair", A, B, "--date", DAY)


def test_empty_runs_say_so(root, run):
    (root / "runs").mkdir()
    assert "passes in 0 watch log(s): none" in run("pair", A, B)
    assert "0 snapshot(s) have a value" in run("findseries", A)
    assert "it is in no snapshot or watch log" in run("copies", A)
    assert "read in 0 watch log(s)" in run("refsweep", A)


def test_a_signal_that_never_had_a_value_says_so(root, run):
    snap(root, 1, {"1015:B120": "01ff"})
    with pytest.raises(SystemExit, match='every reply means "not available"'):
        run("findseries", "park_dist_b120")
