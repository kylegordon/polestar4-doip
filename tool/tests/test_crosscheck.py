"""`p4 crosscheck` and the shared watch-log reader (offline)."""
import datetime
import os
import shutil
import socket

import pytest

from p4doip import analysis, crosscheck, decode
from p4doip.cli import main

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
# Five DIDs from a real drive's leads watch, every other DID of that suite left out. The stamps were moved to a
# made-up date and clock with the relative timing kept, so the numbers below are the drive's own.
LEADS = os.path.join(DATA, "watch-leads-drive.log")


def write_log(root, day, name, lines):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("".join(line + "\n" for line in lines))
    return d / name


def checks_by_id():
    return {c["id"]: c for c in crosscheck.load_checks()}


# A check closed in catalogue/checks.yaml once its signal was Confirmed, kept here for the real drive log below.
FRONT_ZERO = {"id": "front-motor-1631-zero", "signal": "front_motor_speed_1631", "hypothesis": "h.", "kind": "zero_together",
              "a": {"did": "1631:E303", "add": -16384}, "b": {"did": "1601:E3E8", "add": -20000}, "opened": "2025-03",
              "bar": {"min_pairs": 10, "max_mismatch": 0.15, "dead_band_a": 0, "dead_band_b": 3, "min_each": 3}}


# -- the one watch-log reader --------------------------------------------------
def test_readings_returns_every_reading_line_and_skips_headers():
    lines = [
        "23:59:58 connected: 3 reads per pass -> x",
        "23:59:58 baseline: leave the car alone for 20s",
        "23:59:58 1601:E3E8 4e20  [motor_speed_front=0 rpm]",
        "23:59:59 1601:E3E8 baseline-noise 4e20 -> 4e21",
        "00:00:01 1601:E3E8 noisy 4e21 -> 4e22",
        "00:00:02 1A01:42ED CHANGE 1380 -> NRC 22",
        "00:00:03 1A01:42ED CHANGE NRC 22 -> 1386  [x=1]",
        "00:00:04 1675:D941 CHANGE 0f7a -> ffff  [vehicle_speed_1675=not available]",
        "00:00:05 1317:C005 MUTED after 01 -> 02 (changing more than 5 times in 10s; still logged)",
        "00:00:06 1301:DD0A NACK 06",
        "00:00:07 1317:D237 CHANGE 00 -> no response",
        "00:00:08 ERROR connection lost: x; reconnecting",
        "2025-03-11T00:00:09+00:00 1601:E3E8 CHANGE 4e22 -> 4e20",
    ]
    rs = analysis.readings(lines, datetime.date(2025, 3, 10))
    assert [(r.key, r.value, r.kind) for r in rs] == [
        ("1601:E3E8", "4e20", "first"), ("1601:E3E8", "4e21", "baseline-noise"), ("1601:E3E8", "4e22", "noisy"),
        ("1A01:42ED", "NRC 22", "CHANGE"), ("1A01:42ED", "1386", "CHANGE"), ("1675:D941", "ffff", "CHANGE"),
        ("1317:C005", "02", "MUTED after"), ("1301:DD0A", "NACK 06", "first"), ("1317:D237", "no response", "CHANGE"),
        ("1601:E3E8", "4e20", "CHANGE")]
    # HH:MM:SS lines take the run day and roll over at midnight; ISO lines carry their own date
    assert rs[0].t == datetime.datetime(2025, 3, 10, 23, 59, 58)
    assert rs[2].t == datetime.datetime(2025, 3, 11, 0, 0, 1)
    assert rs[-1].t == datetime.datetime(2025, 3, 11, 0, 0, 9)
    assert analysis.payload("NRC 22") is None and analysis.payload("no response") is None
    assert analysis.payload("ffff") == b"\xff\xff" and analysis.payload("") is None


@pytest.mark.parametrize("line", [
    "10:00:00 1601:E3E8 CHANGE 4e20 -> garbage",  # value neither hex nor a failure text
    "10:00:00 1601:E3E8 timeout",                 # not a text the client writes
    "10:00:00 1601:E3E8 4e2",                     # odd number of hex digits
    "10:00:00 1601:E3E8 NRC 2",
    "10:00:00 1601:E3E8 FROB 4e20 -> 4e21",       # unknown keyword before "->"
    "10:00:00 1601:E3E8 4e20 -> 4e21",            # "->" with no keyword at all
    "10:00:00 1601:E3E8 CHANGE 4e20",             # CHANGE without "->"
    "10:00:00 1601:E3E8 noisy 4e20",
])
def test_unknown_reading_lines_are_unparsed_not_car_failures(line):
    st: dict = {}
    assert analysis.readings([line], datetime.date(2025, 3, 10), st) == [] and st["unparsed"] == 1


# -- catalogue/checks.yaml ---------------------------------------------------------
def test_tracked_checks_are_valid_and_name_real_signals():
    sig_ids = {s["id"] for s in decode.load()}
    checks = crosscheck.load_checks()
    assert checks, "catalogue/checks.yaml holds no checks"
    for c in checks:
        assert c["signal"] in sig_ids or c["signal"].startswith("lead:")
        assert set(c) <= crosscheck.CHECK_REQUIRED | crosscheck.CHECK_OPTIONAL
        assert "confidence" not in c  # signals.yaml owns confidence


def test_tracked_checks_name_dids_that_are_in_the_did_map():
    """A mistyped DID would leave its check without pairs for ever."""
    with open(os.path.join(crosscheck.store.root(), "docs", "did-map.csv")) as f:
        mapped = {":".join(line.split(",")[:2]) for line in f}
    named = {c[side]["did"] for c in crosscheck.load_checks() for side in ("a", "b") if "did" in c[side]}
    assert named and named <= mapped, sorted(named - mapped)


GOOD = """
- id: x
  signal: front_motor_speed_1631
  hypothesis: h.
  kind: zero_together
  a: {did: "1631:E303", add: -16384}
  b: {did: "1601:E3E8", add: -20000}
  bar: {min_pairs: 1, max_mismatch: 0.1, dead_band_a: 0, dead_band_b: 3}
  opened: 2025-03
"""


@pytest.mark.parametrize("change,match", [
    (("kind: zero_together", "kind: quadratic"), "kind must be"),
    (("opened: 2025-03", "opened: 2025-03\n  confidence: P"), "unknown"),
    (("  hypothesis: h.\n", ""), "missing"),
    (("signal: front_motor_speed_1631", "signal: no_such_signal"), "not in signals.yaml"),
    (("signal: front_motor_speed_1631", "signal: lead:1637:E301"), "lead must name"),
    (('b: {did: "1601:E3E8", add: -20000}', 'b: {did: "1011:FD50"}'), "private"),
    (('b: {did: "1601:E3E8", add: -20000}', 'b: {did: "1A01:281F"}'), "private"),
    (('b: {did: "1601:E3E8", add: -20000}', 'b: {did: "1316:F18C"}'), "private"),
    (('b: {did: "1601:E3E8", add: -20000}', 'b: {did: "1601"}'), "MOD:DID"),
    (("dead_band_b: 3}", "dead_band_b: 3, r_min: 1}"), "bar needs"),
    (("max_mismatch: 0.1, ", ""), "bar needs"),
    (("opened: 2025-03", "opened: soon"), "opened must be a month"),
    (("opened: 2025-03", "opened: 2025-03-16"), "opened must be a month"),
    (("min_pairs: 1,", "min_pairs: 0,"), "min_pairs must be"),
    (('a: {did: "1631:E303", add: -16384}', 'a: {did: "1601:E3E8"}'), "same DID"),
    (('b: {did: "1601:E3E8", add: -20000}', 'b: {did: "1631:e303"}'), "same DID"),
    (('a: {did: "1631:E303", add: -16384}', 'a: {did: "1631:E303", scael: 2}'), "must be {did"),
    (('b: {did: "1601:E3E8", add: -20000}', 'b: {did: "1601:E3E8", ad: -20000}'), "must be {did"),
    (('a: {did: "1631:E303", add: -16384}', 'a: {did: "1631:E303", scale: "2"}'), "a.scale must be a number"),
    (('a: {did: "1631:E303", add: -16384}', 'a: {did: "1631:E303", add: true}'), "a.add must be a number"),
    (('a: {did: "1631:E303", add: -16384}', 'a: {did: "1631:E303", signed: 1}'), "a.signed must be"),
    (("min_pairs: 1,", "min_pairs: two,"), "min_pairs must be"),
    (("min_pairs: 1,", "min_pairs: 1.5,"), "min_pairs must be"),
    (("min_pairs: 1,", "min_days: 2, min_pairs: 1,"), "bar needs"),  # no check may wait for more days
    (("min_pairs: 1,", "min_pairs: true,"), "min_pairs must be"),
    (("max_mismatch: 0.1", "max_mismatch: high"), "max_mismatch must be"),
    (("dead_band_b: 3}", 'dead_band_b: "3"}'), "dead_band_b must be"),
    (("dead_band_a: 0,", "dead_band_a: -1,"), "dead_band_a must be"),
    (("dead_band_b: 3}", "dead_band_b: 3, min_each: x}"), "min_each must be"),
    (("opened: 2025-03", "opened: 2025-03\n  max_age: soon"), "max_age must be"),
    (("opened: 2025-03", "opened: 2025-03\n  active_above: lots"), "active_above must be"),
])
def test_load_checks_rejects_bad_entries(tmp_path, change, match):
    p = tmp_path / "checks.yaml"
    p.write_text(GOOD)
    assert crosscheck.load_checks(str(p))[0]["id"] == "x"
    p.write_text(GOOD.replace(*change))
    with pytest.raises(ValueError, match=match):
        crosscheck.load_checks(str(p))


LINEAR = GOOD.replace("kind: zero_together", "kind: linear").replace(
    "max_mismatch: 0.1, dead_band_a: 0, dead_band_b: 3}", "r_min: 0.9, slope: [0.9, 1.1]}")


@pytest.mark.parametrize("change,match", [
    (("r_min: 0.9", "r_min: high"), "r_min must be"),
    (("slope: [0.9, 1.1]", "slope: [1]"), "slope must be"),
    (("slope: [0.9, 1.1]", "slope: [a, b]"), "slope must be"),
    (("slope: [0.9, 1.1]", "slope: [1.1, 0.9]"), "slope must be"),
])
def test_load_checks_rejects_bad_linear_bars(tmp_path, change, match):
    p = tmp_path / "checks.yaml"
    p.write_text(LINEAR)
    assert crosscheck.load_checks(str(p))[0]["kind"] == "linear"
    p.write_text(LINEAR.replace(*change))
    with pytest.raises(ValueError, match=match):
        crosscheck.load_checks(str(p))


@pytest.mark.parametrize("extra,ok", [("", False), (", max_mismatch: 0.1", False), (", max_mismatch: 0", True)])
def test_a_check_against_an_on_off_series_allows_no_mismatch(tmp_path, extra, ok):
    """The app's state changes make a C only with no mismatch (owner 2026-12-27); the default allows 10 %."""
    p = tmp_path / "checks.yaml"
    p.write_text("""- id: x
  signal: lead:1001:0001
  hypothesis: h
  kind: equal
  a: {did: "1001:0001"}
  b: {outside: "app.locked", unit: "on/off"}
  bar: {min_pairs: 6, tolerance: 0, min_rises: 2, min_falls: 2, min_levels: 2%s}
  opened: 2025-03
""" % extra)
    if ok:
        assert crosscheck.load_checks(str(p))
    else:
        with pytest.raises(ValueError, match="max_mismatch: 0"):
            crosscheck.load_checks(str(p))


def test_load_checks_rejects_a_duplicate_id(tmp_path):
    p = tmp_path / "checks.yaml"
    p.write_text(GOOD + GOOD)
    with pytest.raises(ValueError, match="check x: duplicate id"):
        crosscheck.load_checks(str(p))


def test_transform_reads_signed_and_scaled_values():
    assert crosscheck.transform({})(b"\xff\xfe") == 65534
    assert crosscheck.transform({"signed": True})(b"\xff\xfe") == -2
    assert crosscheck.transform({"signed": True, "scale": 0.5, "add": 10})(b"\xff\xfe") == 9
    assert crosscheck.transform({"scale": 0.1, "add": -1638.4})(b"\x40\x00") == pytest.approx(0)
    assert crosscheck.transform({"signed": True, "scale": 2})(b"\x7f") == 254


# -- pairing -------------------------------------------------------------------
T = crosscheck.transform({})


def test_pairs_count_passes_and_never_reach_into_the_next_pass():
    # 2 s passes, A read before B. At :10 only B changes; A's next line (:11, next pass) must not be its partner.
    rs = analysis.readings([
        "10:00:00 1601:AAAA 0010", "10:00:01 1601:BBBB 0010",
        "10:00:06 1601:AAAA CHANGE 0010 -> 0020", "10:00:07 1601:BBBB CHANGE 0010 -> 0020",
        "10:00:10 1601:BBBB CHANGE 0020 -> 0030",
        "10:00:11 1601:AAAA CHANGE 0020 -> 0030",
        "10:00:13 1601:AAAA CHANGE 0030 -> NRC 22",
        "10:00:15 1601:BBBB CHANGE 0030 -> 0040",
        "10:00:17 1601:AAAA CHANGE NRC 22 -> 0040",
        # B lags A by one pass: its line 3 s later is beyond the first-pass gap plus 1 s, so it is a pass of its own
        "10:00:19 1601:AAAA CHANGE 0040 -> 0050",
        "10:00:22 1601:BBBB CHANGE 0040 -> 0050",
    ], datetime.date(2025, 3, 16))
    ps = crosscheck.pair_reads(rs, "1601:AAAA", "1601:BBBB", T, T, 3)
    assert [(p.a, p.b) for p in ps] == [(16, 16), (32, 32), (32, 48), (48, 48), (64, 64), (80, 64), (80, 80)]
    assert [p.held for p in ps] == [6, 4, 1, 2, 2, 3, 0]  # seconds until the next line of either DID (or the log's end)
    # max_age caps the window: 0.5 s parts even the first pass's lines
    assert [(p.a, p.b) for p in crosscheck.pair_reads(rs, "1601:AAAA", "1601:BBBB", T, T, 0.5)][:2] == [(16, 16), (32, 16)]


def test_linear_and_zero_stats():
    ps = [crosscheck.Pair(datetime.datetime(2025, 1, 1), a, b, 1) for a, b in ((0, 2), (10, 12), (20, 22), (5, 1))]
    st = crosscheck.linear_stats(ps[:3])
    assert st["n"] == 3 and st["r"] == pytest.approx(1) and st["slope"] == pytest.approx(1) and st["intercept"] == pytest.approx(-2)
    assert crosscheck.linear_stats(ps[:2])["r"] is None
    z = crosscheck.zero_stats(ps, 0, 3)
    assert (z["both_zero"], z["a_zero_only"], z["b_zero_only"], z["both_nonzero"]) == (1, 0, 1, 2)
    assert z["mismatch"] == 0.25 and z["secs_mismatch"] == 1


# -- regression: the leads watch of a real drive --------------------------------
def test_regression_leads_drive(root):
    """Hand numbers for that drive used a 1-s forward-filled grid: 1637:E303 vs E3E9 slope 0.997, r 0.99, n 199
    seconds (pairs with either side above 50); 1631:E303 zero for all 275 s that E3E8 read zero, non-zero for the one
    17 s spell. Paired reads count polling passes in which either DID logged a line (about one every 2 s while
    driving), so n is about half the seconds, and same-pass pairing removes the up-to-1-s skew between the two
    reads that the grid kept, which lifts r and brings the slope to 1. The zero/non-zero split agrees: no pass with
    only one side at zero; in time it is 279 s both zero (280 s in the full log, which ends a second later) and 18 s both turning (the grid's 5 transitional seconds
    fall inside E3E8's +-3 dead band or inside one pass)."""
    d = root / "runs" / "2025-03-16"
    d.mkdir(parents=True)
    shutil.copy(LEADS, d / "watch-leads.log")
    logs = crosscheck.watch_logs(str(root), "2025-03-16")
    checks = checks_by_id()
    rear = crosscheck.evaluate(checks["rear-motor-1637-speed"], logs, {"2025-03-16"})["days"]["2025-03-16"]
    assert rear["n"] == 98
    assert rear["r"] == pytest.approx(0.998, abs=0.001) and rear["slope"] == pytest.approx(0.998, abs=0.001)
    front = crosscheck.evaluate(FRONT_ZERO, logs, {"2025-03-16"})
    z = front["days"]["2025-03-16"]
    assert (z["n"], z["both_zero"], z["a_zero_only"], z["b_zero_only"], z["both_nonzero"]) == (15, 6, 0, 0, 9)
    assert round(z["secs_both_zero"]) == 279 and round(z["secs_both_nonzero"]) == 18 and z["secs_mismatch"] == 0
    assert z["pass"] is True and front["met"] is True  # one day is enough


# -- end to end ----------------------------------------------------------------------
def leads_root(root):
    for day in ("2025-03-15", "2025-03-16"):
        d = root / "runs" / day
        d.mkdir(parents=True)
        shutil.copy(LEADS, d / "watch-leads.log")
    # the copy under 03-15 carries 03-16 stamps; the run folder is what assigns the day


def test_crosscheck_runs_offline_end_to_end(root, monkeypatch, capsys):
    leads_root(root)

    def refuse(*a, **kw):
        raise AssertionError("crosscheck opened a socket")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    tracked = crosscheck.load_checks()
    monkeypatch.setattr(crosscheck, "load_checks", lambda: [*tracked, FRONT_ZERO])
    main(["crosscheck", "--date", "2025-03-16", "--write"])
    assert capsys.readouterr().out == "crosscheck -> runs/2025-03-16/crosscheck.md\n"
    text = (root / "runs" / "2025-03-16" / "crosscheck.md").read_text()
    assert text.startswith("# Cross-check: 2025-03-16 against 1 earlier run day(s)")
    row = [line for line in text.splitlines() if line.startswith("| rear_motor_speed_1637 (P)")]
    assert row and "the reference 1601:E3E9 is not graded C" in row[0] and "2025-03-16/watch-leads.log" in row[0]
    # front_motor_speed_1631 is C in signals.yaml: its check still meets the bar and is reported, with no proposal row
    assert "### front-motor-1631-zero: front_motor_speed_1631 (C)" in text
    assert "bar met." in text.split("### front-motor-1631-zero")[1].split("\n### ")[0]
    assert not any(line.startswith("| front_motor_speed_1631") for line in text.splitlines())
    assert "is C" not in text and "confirmed" not in text.lower()
    # leads whose DIDs this log does not hold are listed as gaps, not as "no correlation"
    assert "- e301-1637-pack-current: 1637:E301 and 1635:4802 not read in the new runs" in text
    main(["crosscheck", "--since", "2025-03-15"])
    assert capsys.readouterr().out.startswith("# Cross-check: 2025-03-15, 2025-03-16 against 0 earlier")


def test_crosscheck_day_arguments(root):
    with pytest.raises(SystemExit, match="no run days"):
        crosscheck.pick_days(str(root), None, None)
    leads_root(root)
    assert crosscheck.pick_days(str(root), None, None) == ["2025-03-16"]
    with pytest.raises(SystemExit, match="no runs/2025-03-17"):
        crosscheck.pick_days(str(root), "2025-03-17", None)
    with pytest.raises(SystemExit, match="YYYY-MM-DD"):
        crosscheck.pick_days(str(root), "03/16", None)
    with pytest.raises(SystemExit, match="no run days since"):
        crosscheck.pick_days(str(root), None, "2027-01-01")
    with pytest.raises(SystemExit):
        main(["crosscheck", "--date", "2025-03-16", "--since", "2025-03-15"])


def test_not_read_together_is_a_gap_and_files_never_pair(root):
    write_log(root, "2025-03-16", "watch-a.log", ["10:00:00 1601:E3E9 5000", "10:00:02 1601:E3E9 CHANGE 5000 -> 5100"])
    write_log(root, "2025-03-16", "watch-b.log", ["10:00:01 1637:E303 4fe0", "10:00:03 1637:E303 CHANGE 4fe0 -> 50e0"])
    check = checks_by_id()["rear-motor-1637-speed"]
    text = crosscheck.report(str(root), ["2025-03-16"], [check], decode.load())
    assert "- rear-motor-1637-speed: not read together (add both to one suite)" in text
    assert "No paired reads on any day." in text and "correlation" not in text


# Stub catalogue, so these tests do not move when signals.yaml does.
STUB_SIGS = [{"id": "stub_c", "module": "1637", "did": "E303", "name": "x", "confidence": "C"},
             {"id": "stub_p", "module": "1637", "did": "E303", "name": "x", "confidence": "P"},
             {"id": "stub_ref", "module": "1601", "did": "E3E9", "name": "x", "confidence": "C"},
             {"id": "stub_enum", "module": "1631", "did": "E307", "name": "x", "confidence": "P",
              "values": {"01": "one", "02": "two"}}]
LIN = {"id": "lin", "signal": "stub_p", "hypothesis": "h.", "kind": "linear", "opened": "2025-03",
       "a": {"did": "1637:E303"}, "b": {"did": "1601:E3E9"}, "bar": {"min_pairs": 10, "r_min": 0.9}}
ZT = {"id": "zt", "signal": "stub_p", "hypothesis": "h.", "kind": "zero_together", "opened": "2025-03",
      "a": {"did": "1637:E303"}, "b": {"did": "1601:E3E9"},
      "bar": {"min_pairs": 10, "max_mismatch": 0.1, "dead_band_a": 0, "dead_band_b": 0, "min_each": 3}}


def pass_log(root, day, a_vals, b_vals, name="watch-x.log", gap=1):
    """2 s passes: 1601:E3E9 (b) read first, 1637:E303 (a) `gap` s later; every value a change."""
    lines = []
    for i, (a, b) in enumerate(zip(a_vals, b_vals)):
        t = 2 * i
        lines += ["10:%02d:%02d 1601:E3E9 %04x" % (t // 60, t % 60, b),
                  "10:%02d:%02d 1637:E303 %04x" % ((t + gap) // 60, (t + gap) % 60, a)]
    write_log(root, day, name, lines)


def test_a_failing_new_day_contradicts_a_c_signal(root):
    pass_log(root, "2025-03-16", range(1000, 1400, 10), range(2000, 1600, -10))  # r = -1
    text = crosscheck.report(str(root), ["2025-03-16"], [dict(LIN, signal="stub_c")], STUB_SIGS)
    assert "| stub_c (C) | contradicts C: review [lin]" in text and "FAILS" in text
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "| stub_p (P) | fails the bar on a new day: review [lin]" in text


def test_an_earlier_failing_day_blocks_the_bar_and_a_thin_day_does_not_count(root):
    up = range(1000, 1400, 10)
    pass_log(root, "2025-03-14", up, up)
    pass_log(root, "2025-03-15", up, range(2000, 1600, -10))  # fails
    pass_log(root, "2025-03-16", up, up)
    res = crosscheck.evaluate(LIN, [log for d in ("2025-03-14", "2025-03-15", "2025-03-16")
                                    for log in crosscheck.watch_logs(str(root), d)], {"2025-03-16"})
    assert res["good_days"] == ["2025-03-14", "2025-03-16"] and res["bad_days"] == ["2025-03-15"] and not res["met"]
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "failing days: 2025-03-15" in text and "meets bar" not in text
    shutil.rmtree(root / "runs" / "2025-03-15")
    pass_log(root, "2025-03-15", up[:5], up[:5])  # 5 pairs: too few, so it counts neither way
    res = crosscheck.evaluate(LIN, [log for d in ("2025-03-15", "2025-03-16")
                                    for log in crosscheck.watch_logs(str(root), d)], {"2025-03-16"})
    assert res["days"]["2025-03-15"]["pass"] is None and res["good_days"] == ["2025-03-16"] and res["met"]


def test_a_new_day_without_a_verdict_proposes_nothing(root):
    up = range(1000, 1400, 10)
    pass_log(root, "2025-03-15", up, up)
    pass_log(root, "2025-03-16", up[:5], up[:5])  # too few pairs
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "bar met." in text and "meets bar" not in text
    text = crosscheck.report(str(root), ["2025-03-15"], [LIN], STUB_SIGS)
    assert "| stub_p (P) | meets bar: ready for owner review for C [lin]" in text


@pytest.mark.parametrize("level", range(0x80, 0x90))
@pytest.mark.parametrize("n", [40, 60])
def test_a_constant_side_gives_no_verdict_whatever_the_scale(level, n):
    """With a fractional scale the mean of equal values can round, which used to leave r near 0 (a failure)."""
    check = dict(LIN, bar={"min_pairs": 10, "r_min": 0.9, "slope": [0.9, 1.1]})
    flat, moving = [level * 0.1] * n, [13.1 + 0.001 * (i % 23) for i in range(n)]
    for a, b in ((flat, moving), (moving, flat)):
        st = crosscheck.linear_stats([crosscheck.Pair(2.0 * i, x, y, 2.0) for i, (x, y) in enumerate(zip(a, b))])
        assert st["r"] is None and crosscheck.passes(check, st) == (None, "one side constant")


def test_pooled_days_without_a_passing_day_do_not_meet_the_bar(root):
    """Two days, each steady at its own level: a line through both fits, but neither day shows the two moving together."""
    for day, level in (("2025-03-15", 1000), ("2025-03-16", 2000)):
        pass_log(root, day, [level + i % 2 for i in range(12)], [level] * 12)
    res = crosscheck.evaluate(LIN, [log for d in ("2025-03-15", "2025-03-16")
                                    for log in crosscheck.watch_logs(str(root), d)], {"2025-03-16"})
    assert res["overall"]["pass"] is True and res["good_days"] == [] == res["bad_days"] and not res["met"]
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "bar not met (no single day meets it)" in text and "meets bar" not in text


def test_proposals_only_for_new_evidence_and_never_for_a_met_c_signal(root):
    up = range(1000, 1400, 10)
    pass_log(root, "2025-03-14", up, up)
    pass_log(root, "2025-03-15", up, up)
    write_log(root, "2025-03-16", "watch-y.log", ["10:00:00 1612:ABCD 00"])
    assert "_none_" in crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS).split("## Proposed changes")[1][:20]
    pass_log(root, "2025-03-16", up, up)
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "| stub_p (P) | meets bar: ready for owner review for C [lin]" in text
    assert "| stub_c" not in crosscheck.report(str(root), ["2025-03-16"], [dict(LIN, signal="stub_c")], STUB_SIGS)
    text = crosscheck.report(str(root), ["2025-03-16"], [dict(LIN, signal="lead:1637:E303")], STUB_SIGS)
    assert "| 1637:E303 (lead) | new lead: meets bar, owner review for a P entry [lin]" in text


def test_zero_together_one_sided_mismatch_fails_and_one_state_is_too_few(root):
    pass_log(root, "2025-03-16", [0x10] * 20, [0] * 20)  # a always turning while b reads zero
    z = crosscheck.evaluate(ZT, crosscheck.watch_logs(str(root), "2025-03-16"), {"2025-03-16"})["days"]["2025-03-16"]
    assert z["b_zero_only"] == 20 and z["pass"] is False
    assert "fails the bar on a new day: review [zt]" in crosscheck.report(str(root), ["2025-03-16"], [ZT], STUB_SIGS)
    shutil.rmtree(root / "runs" / "2025-03-16")
    pass_log(root, "2025-03-16", [0] * 20, [0] * 20)  # agreeing, but only the parked state
    z = crosscheck.evaluate(ZT, crosscheck.watch_logs(str(root), "2025-03-16"), {"2025-03-16"})["days"]["2025-03-16"]
    assert z["pass"] is None


def test_a_reference_that_never_moves_is_not_a_failure(root):
    pass_log(root, "2025-03-16", range(1000, 1400, 10), [0x500] * 40)
    st = crosscheck.evaluate(LIN, crosscheck.watch_logs(str(root), "2025-03-16"), {"2025-03-16"})["days"]["2025-03-16"]
    assert st["r"] is None and st["pass"] is None


def test_dids_far_apart_in_a_pass_and_filtered_pairs_are_gaps_with_the_reason(root):
    pass_log(root, "2025-03-16", range(1000, 1400, 10), range(1000, 1400, 10), gap=25)
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "watch-x.log (25s apart)" in text and "- lin: read in one suite but too far apart" in text
    shutil.rmtree(root / "runs" / "2025-03-16")
    pass_log(root, "2025-03-16", [5] * 20, [5] * 20)
    text = crosscheck.report(str(root), ["2025-03-16"], [dict(LIN, active_above=50)], STUB_SIGS)
    assert "- lin: read together but no paired reads left (failures on one side, or none with either side above 50)" in text


def test_held_time_stops_at_a_reconnect():
    rs_stats: dict = {}
    rs = analysis.readings(["10:00:00 1601:AAAA 0000", "10:00:01 1601:BBBB 0000", "10:00:05 ERROR connection lost: x",
                            "11:00:00 connected: 2 reads per pass -> x", "11:00:01 1601:AAAA CHANGE 0000 -> 0001",
                            "11:00:02 something odd"], datetime.date(2025, 3, 16), rs_stats)
    assert rs_stats["unparsed"] == 1 and len(rs_stats["breaks"]) == 2
    ps = crosscheck.pair_reads(rs, "1601:AAAA", "1601:BBBB", T, T, 3, rs_stats["breaks"])
    assert [p.held for p in ps] == [5, 0]


def test_inputs_section_reports_empty_days_and_unreadable_files(root):
    write_log(root, "2025-03-15", "watch-a.log", ["10:00:00 1612:ABCD 00", "10:00:01 garbage line"])
    d = root / "runs" / "2025-03-15"
    (d / "scan-1612.jsonl").write_text('{"tgt": "1612", "did": "ABCE", "status": "ok", "data": "01"}\n{"status": "ok", "tr\n')
    (d / "snap-broken.json").write_text("{not json")
    (root / "runs" / "2025-03-16").mkdir()
    (root / "runs" / "2025-03-16" / "unattended.state").write_text("x")
    text = crosscheck.report(str(root), ["2025-03-16"], [], STUB_SIGS)
    assert "**2025-03-16 has no watch readings, scans or snapshots: nothing below covers it.**" in text
    assert "2025-03-15/watch-a.log: 1 line(s) not parsed" in text
    assert "2025-03-15/scan-1612.jsonl: 1 unreadable line(s)" in text and "2025-03-15/snap-broken.json: not read" in text


def test_date_before_the_latest_ignores_later_days(root):
    write_log(root, "2025-03-15", "watch-a.log", ["10:00:00 1612:ABCD 00"])
    write_log(root, "2025-03-16", "watch-a.log", ["10:00:00 1612:ABCD 01", "10:00:00 1612:ABCF 01"])
    text = crosscheck.report(str(root), ["2025-03-15"], [], STUB_SIGS)
    assert "against 0 earlier" in text and "ABCF" not in text and "2025-03-16" not in text
    assert "Read for the first time (1 DIDs): 1612 ABCD" in text


def test_history_reports_new_states_ranges_failures_and_first_reads(root):
    write_log(root, "2025-03-15", "watch-a.log", [
        "10:00:00 1631:E307 01", "10:00:02 1631:E307 CHANGE 01 -> 02",
        "10:00:00 1601:E3E9 4e20", "10:00:02 1601:E3E9 CHANGE 4e20 -> 5000"] + [
        "10:01:%02d 1601:E3E9 CHANGE x -> %04x" % (i, 0x5000 + i) for i in range(20)] + [
        "10:00:00 1A01:42ED 1380"] + ["10:02:%02d 1A01:42ED CHANGE x -> %04x" % (i, 0x1380 + i) for i in range(20)])
    write_log(root, "2025-03-16", "watch-a.log", [
        "10:00:00 1631:E307 01", "10:00:02 1631:E307 CHANGE 01 -> 09",
        "10:00:00 1601:E3E9 4e20", "10:00:02 1601:E3E9 CHANGE 4e20 -> 6000",
        "10:00:00 1A01:42ED 1380"] + ["10:02:%02d 1A01:42ED CHANGE x -> %s" % (i, "NRC 22" if i % 2 else "1381") for i in range(20)] + [
        "10:00:00 1612:ABCD 00"])
    text = crosscheck.report(str(root), ["2025-03-16"], [], STUB_SIGS)
    assert "| stub_enum (P) | new enum value 09 on 1631:E307 |" in text
    assert "- 1631:E307 (1 earlier day(s)): new values 09 (earlier: 01, 02)" in text
    assert "raw range 20000..24576, earlier 20000..20499" in text
    assert "new failures: NRC 22" in text and "failure share of logged lines 48% (earlier 0%)" in text
    assert "Read for the first time (1 DIDs): 1612 ABCD" in text
    assert "2025-03-15: 20000..20499" in text and "2025-03-16*: 20000..24576" in text


def test_private_readings_never_reach_the_report(root):
    # Short values (up to 4 bytes), which the report would print as values or ranges if the filter let them through.
    secret = {"1011:FD50": "1a2b3c", "1A01:281F": "4d5e", "1316:F18C": "02160038", "1601:F190": "00" * 17}
    for day, extra in (("2025-03-15", "00"), ("2025-03-16", "11")):
        write_log(root, day, "watch-p.log", ["10:00:00 %s %s%s" % (k, v, extra) for k, v in secret.items()] + [
            "10:00:01 %s CHANGE x -> %s" % (k, v[::-1]) for k, v in secret.items()])
    snapdir = root / "runs" / "2025-03-16"
    (snapdir / "snap-s.json").write_text('{"t": "x", "values": {"1011:FD50": "dead0102", "1A01:281F": "cafe99"}}')
    (snapdir / "scan-1A01.jsonl").write_text('{"tgt": "1A01", "did": "281F", "status": "ok", "data": "7f8e9d"}\n'
                                             '{"tgt": "1011", "did": "FD50", "status": "ok", "data": "6c7b"}\n')
    text = crosscheck.report(str(root), ["2025-03-16"], crosscheck.load_checks(), decode.load())
    for k, v in secret.items():
        assert k not in text and v + "11" not in text and v[::-1] not in text
    for v in ("dead0102", "cafe99", "7f8e9d", "6c7b"):
        assert v not in text and str(int(v, 16)) not in text
    assert "_nothing new_" in text


def test_same_pass_partner_allows_for_whole_second_stamps():
    # first pass stamps the two reads 1 s apart; a later pass stamps them 2 s apart (same pass, rounding)
    rs = analysis.readings(["10:00:00 1601:AAAA 0010", "10:00:01 1601:BBBB 0010",
                            "10:00:04 1601:AAAA CHANGE 0010 -> 0000", "10:00:06 1601:BBBB CHANGE 0010 -> 0000"],
                           datetime.date(2025, 3, 16))
    assert [(p.a, p.b) for p in crosscheck.pair_reads(rs, "1601:AAAA", "1601:BBBB", T, T, 3)] == [(16, 16), (0, 0)]


# -- verdict reasons, inputs, enum maps, pooling ---------------------------------------
def test_no_verdict_says_why_and_is_a_gap(root):
    pass_log(root, "2025-03-16", range(1000, 1400, 10), [0x500] * 40)  # reference never moves
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "| one side constant |" in text and "too few" not in text
    assert "- lin: paired but no verdict on 2025-03-16 (one side constant)" in text
    shutil.rmtree(root / "runs" / "2025-03-16")
    pass_log(root, "2025-03-16", range(1000, 1050, 10), range(1000, 1050, 10))  # 5 pairs, 10 needed
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "| too few pairs (5 of 10) |" in text and "no verdict on 2025-03-16 (too few pairs (5 of 10))" in text
    shutil.rmtree(root / "runs" / "2025-03-16")
    pass_log(root, "2025-03-16", [0] * 20, [0] * 20)  # zero_together, parked only
    text = crosscheck.report(str(root), ["2025-03-16"], [ZT], STUB_SIGS)
    assert "one state only (both zero 20, both non-zero 0; 3 each needed)" in text
    assert "- zt: paired but no verdict on 2025-03-16 (one state only" in text
    assert crosscheck.passes(LIN, {"n": 40, "r": 0.95, "slope": 1.0}) == (True, "meets")
    assert crosscheck.passes(dict(LIN, bar=dict(LIN["bar"], slope=[0.9, 1.1])), {"n": 40, "r": 0.95, "slope": 2.0})[1] \
        == "FAILS (slope outside 0.9..1.1)"


def test_every_scan_line_is_parsed_and_bad_ones_counted(root):
    d = root / "runs" / "2025-03-16"
    d.mkdir(parents=True)
    (d / "scan-1612.jsonl").write_text("\n".join([
        '{"v": 2, "run": "x"}',                                          # header: fine
        '{"tgt": "1612", "did": "ABCE", "status": "ok", "data": "01"}',  # fine
        '{"tgt": "1612", "did": "ABCF", "status": "nrc", "nrc": 49}',    # a refusal: fine, not a value
        '{"tgt": "1612", "did": "ABD0", "status": "nrc", "tr',          # broken, no "ok" in it
        '[1, 2]',                                                        # not a record
        '{"tgt": "1612", "status": "ok", "data": "01"}',                 # ok without a DID
        '{"tgt": "1612", "did": "ABD1", "status": "ok", "data": 1}',     # ok with non-text data
        '{"tgt": "16", "did": "ABD2", "status": "ok", "data": "01"}',    # ok with a bad module
    ]) + "\n")
    vals, problems = crosscheck.other_values(str(root), "2025-03-16")
    assert vals == [("1612:ABCE", "01")]
    assert problems == ["2025-03-16/scan-1612.jsonl: 5 unreadable line(s)"]


def test_a_day_with_logs_but_no_readings_is_flagged(root):
    write_log(root, "2025-03-16", "watch-a.log", ["10:00:00 connected: 2 reads per pass -> x"])
    write_log(root, "2025-03-16", "watch-b.log", ["10:00:00 baseline: leave the car alone for 20s"])
    text = crosscheck.report(str(root), ["2025-03-16"], [], STUB_SIGS)
    assert "- 2025-03-16: 2 watch log(s), 0 readings" in text
    assert "**2025-03-16 has no watch readings, scans or snapshots: nothing below covers it.**" in text


def test_values_map_that_does_not_fit_is_reported(root):
    sigs = STUB_SIGS + [{"id": "stub_off", "module": "1631", "did": "E308", "name": "x", "confidence": "P",
                         "offset": 2, "len": 1, "values": {"01": "one"}},
                        {"id": "stub_long", "module": "1631", "did": "E309", "name": "x", "confidence": "P",
                         "values": {"01": "one"}}]
    write_log(root, "2025-03-15", "watch-a.log", ["10:00:00 1631:E308 000001", "10:00:00 1631:E309 01"])
    write_log(root, "2025-03-16", "watch-a.log", ["10:00:00 1631:E308 0000", "10:00:00 1631:E309 " + "ab" * 9])
    text = crosscheck.report(str(root), ["2025-03-16"], [], sigs)
    assert "| stub_off (P) | values: map does not fit 1631:E308: review | a 2-byte value is shorter than offset 2 + len 1 |" in text
    assert "| stub_long (P) | values: map does not fit 1631:E309: review | a value outside the map, too long to show (9 bytes) |" in text
    assert "- 1631:E308: stub_off's values: map does not fit: a 2-byte value is shorter than offset 2 + len 1" in text
    assert "ab" * 9 not in text


def test_every_day_passing_but_the_pooled_overall_failing_is_not_met(root):
    b = range(1000, 1400, 10)
    pass_log(root, "2025-03-15", b, b)                         # a = b
    pass_log(root, "2025-03-16", [x + 5000 for x in b], b)     # a = b + 5000: r = 1 each day, not pooled
    res = crosscheck.evaluate(LIN, [log for d in ("2025-03-15", "2025-03-16")
                                    for log in crosscheck.watch_logs(str(root), d)], {"2025-03-16"})
    assert res["good_days"] == ["2025-03-15", "2025-03-16"] and not res["bad_days"]
    assert res["overall"]["pass"] is False and res["overall"]["r"] < LIN["bar"]["r_min"] and not res["met"]
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "meets bar" not in text and "bar not met (overall: FAILS (r below 0.9))" in text
    assert "| overall | 80 |" in text and "FAILS (r below 0.9)" in text


def test_two_logs_on_one_day_pool_and_an_apart_log_is_a_gap(root):
    up = range(1000, 1400, 10)
    pass_log(root, "2025-03-16", up, up, name="watch-x.log")
    pass_log(root, "2025-03-16", up[:15], up[:15], name="watch-y.log")
    res = crosscheck.evaluate(LIN, crosscheck.watch_logs(str(root), "2025-03-16"), {"2025-03-16"})
    assert res["days"]["2025-03-16"]["n"] == 40 + 15 and res["overall"]["n"] == 55
    assert res["logs"] == ["2025-03-16/watch-x.log", "2025-03-16/watch-y.log"]
    pass_log(root, "2025-03-16", up, up, name="watch-y.log", gap=25)  # same suite, but read 25 s apart
    res = crosscheck.evaluate(LIN, crosscheck.watch_logs(str(root), "2025-03-16"), {"2025-03-16"})
    assert res["days"]["2025-03-16"]["n"] == 40 and res["apart"] == ["2025-03-16/watch-y.log (25s apart)"]
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], STUB_SIGS)
    assert "- lin: some logs not paired, the two DIDs too far apart in the pass: 2025-03-16/watch-y.log (25s apart)" in text
    assert "read in one suite but too far apart" not in text


# -- stalls, watches in one file, pass lines -----------------------------------
def passed(second, n):
    return "10:%02d:%02d pass %d: 0.500s, 2 answered, 0 failed" % (second // 60, second % 60, n)


STALLED = ["10:00:00 connected: 2 reads per pass -> x", "10:00:00 1601:AAAA 0000", "10:00:00 1601:BBBB 0000", passed(1, 1),
           passed(2, 2), "10:00:03 1601:AAAA CHANGE 0000 -> 0001", passed(3, 3), passed(4, 4),
           "10:10:00 1601:BBBB CHANGE 0000 -> 0001", passed(600, 5), passed(601, 6)]


def test_a_silent_stall_between_pass_lines_is_not_counted_as_polled():
    st: dict = {}
    rs = analysis.readings(STALLED, datetime.date(2025, 3, 16), st)
    ps = crosscheck.pair_reads(rs, "1601:AAAA", "1601:BBBB", T, T, 3, st["breaks"])
    assert [(p.a, p.b, round(p.held)) for p in ps] == [(0, 0, 3), (1, 0, 1), (1, 1, 0)]  # not 597 s in the second state
    events, _, _ = analysis.clock_events(rs, st["break_info"], {"1601:AAAA"})
    assert [(e[0].second, e[1]) for e in events if e[1] in ("stop", "start", "restart")] == [(4, "stop"), (0, "start")]


def test_an_error_after_a_stall_does_not_count_the_stall():
    st: dict = {}
    rs = analysis.readings(STALLED[:8] + ["10:10:00 ERROR connection lost: x"], datetime.date(2025, 3, 16), st)
    ps = crosscheck.pair_reads(rs, "1601:AAAA", "1601:BBBB", T, T, 3, st["breaks"])
    assert round(ps[-1].held) == 0 and round(sum(p.held for p in ps)) == 3
    events, _, _ = analysis.clock_events(rs, st["break_info"], {"1601:AAAA"})
    assert [e[1] for e in events if e[1] != "read" and e[1] != "tick"] == ["stop", "stop"]


@pytest.mark.parametrize("lines", [
    ["10:00:00 1601:AAAA 0000", "10:10:00 1601:AAAA CHANGE 0000 -> 0001"],  # no pass lines: quiet is not a stall
    ["10:00:00 connected: 1 reads per pass -> x", "10:00:00 1601:AAAA 0000", passed(1, 1), passed(121, 2), passed(241, 3),
     passed(361, 4)],                                                       # --interval 120
])
def test_quiet_that_is_no_stall(lines):
    st: dict = {}
    analysis.readings(lines, datetime.date(2025, 3, 16), st)
    assert [b[1] for b in st["break_info"] if b[1] in ("stall", "resume")] == []


def test_a_new_watch_in_the_same_file_does_not_inherit_values():
    st: dict = {}
    rs = analysis.readings(["10:00:00 connected: 2 reads per pass -> x", "10:00:00 1601:AAAA 0001", "10:00:01 1601:BBBB 0001",
                            "11:00:00 connected: 2 reads per pass -> x", "11:00:00 1601:AAAA 0002", "11:00:01 1601:BBBB 0002"],
                           datetime.date(2025, 3, 16), st)
    ps = crosscheck.pair_reads(rs, "1601:AAAA", "1601:BBBB", T, T, 3, st["breaks"])
    assert [(p.a, p.b) for p in ps] == [(1, 1), (2, 2)]


def pairs_of(root, lines):
    write_log(root, "2025-03-16", "watch-a.log", lines)
    log, = crosscheck.watch_logs(str(root), "2025-03-16")
    ps = crosscheck.pair_reads(log.readings, "1601:AAAA", "1601:BBBB", T, T, 3, log.breaks, log.passes, log.break_info)
    return [(p.a, p.b) for p in ps]


def test_a_new_watch_that_opens_with_another_did_is_not_paired_with_the_old_one(root):
    first = ["10:00:00 connected: 2 reads per pass -> x", "10:00:00 1601:AAAA 0001", "10:00:00 1601:CCCC 0001"]
    assert pairs_of(root, first + ["10:00:02 connected: 2 reads per pass -> x", "10:00:02 1601:BBBB 0009", "10:00:02 1601:CCCC 0001"]) == []


def test_a_did_read_alone_by_an_earlier_watch_does_not_keep_the_next_one_from_pairing(root):
    lines = ["09:00:00 connected: 1 reads per pass -> x", "09:00:00 1601:AAAA 0001",
             "10:00:00 connected: 2 reads per pass -> x", "10:00:00 1601:AAAA 0002", "10:00:00 1601:BBBB 0002"]
    assert pairs_of(root, lines) == [(2, 2)]
    check = {**LIN, "a": {"did": "1601:AAAA"}, "b": {"did": "1601:BBBB"}}
    res = crosscheck.evaluate(check, crosscheck.watch_logs(str(root), "2025-03-16"), {"2025-03-16"})
    assert res["overall"]["n"] == 1 and res["apart"] == []


def test_evaluate_uses_the_pass_lines(root):
    write_log(root, "2025-03-16", "watch-a.log", [
        "10:00:00 connected: 2 reads per pass -> x", "10:00:00 1601:AAAA 0000", "10:00:00 1601:BBBB 0000", passed(0, 1),
        "10:00:01 1601:AAAA CHANGE 0000 -> 0001", passed(1, 2), "10:00:02 1601:BBBB CHANGE 0000 -> 0001", passed(2, 3)])
    check = {**LIN, "a": {"did": "1601:AAAA"}, "b": {"did": "1601:BBBB"}}
    res = crosscheck.evaluate(check, crosscheck.watch_logs(str(root), "2025-03-16"), {"2025-03-16"})
    assert res["overall"]["n"] == 3  # (0, 0), (1, 0), (1, 1)


def test_a_stall_belongs_to_its_own_connection():
    st: dict = {}
    lines = ["09:00:00 connected: 1 reads per pass -> x", "09:00:00 1601:AAAA 0000", passed(0, 1).replace("10:", "09:", 1),
             "09:02:00 pass 2: 0.500s, 1 answered, 0 failed", "09:04:00 pass 3: 0.500s, 1 answered, 0 failed", *STALLED]
    analysis.readings(lines, datetime.date(2025, 3, 16), st)
    assert [b[1] for b in st["break_info"] if b[1] in ("stall", "resume")].count("resume") == 1


def test_pass_lines_keep_readings_of_two_passes_apart(root):
    # 1 s passes, so the time window alone pairs B's line of one pass with A's of the pass before
    write_log(root, "2025-03-16", "watch-a.log", [
        "10:00:00 connected: 2 reads per pass -> x", "10:00:00 1601:AAAA 0000", "10:00:00 1637:BBBB 0000",
        "10:00:00 pass 1: 0.500s, 2 answered, 0 failed", "10:00:01 1601:AAAA CHANGE 0000 -> 0001",
        "10:00:01 pass 2: 0.500s, 2 answered, 0 failed", "10:00:02 1637:BBBB CHANGE 0000 -> 0001",
        "10:00:02 pass 3: 0.500s, 2 answered, 0 failed"])
    log, = crosscheck.watch_logs(str(root), "2025-03-16")
    ps = crosscheck.pair_reads(log.readings, "1601:AAAA", "1637:BBBB", T, T, 3, log.breaks, log.passes)
    assert [(p.a, p.b) for p in ps] == [(0, 0), (1, 0), (1, 1)]


# -- the report's proposals ----------------------------------------------------
def test_a_pooled_failure_contradicts_a_c_signal_when_no_single_day_can_be_judged(root):
    for day, a in (("2025-03-15", range(1000, 1050, 10)), ("2025-03-16", range(1050, 1100, 10))):
        pass_log(root, day, a, range(2000, 1950, -10))  # 5 pairs a day: no day has a verdict, together r < 0.9
    text = crosscheck.report(str(root), ["2025-03-16"], [dict(LIN, signal="stub_c")], STUB_SIGS)
    assert "| stub_c (C) | contradicts C on all days together: review [lin]" in text


def test_a_pooled_failure_without_a_new_pair_proposes_nothing(root):
    for day, a in (("2025-03-14", range(1000, 1050, 10)), ("2025-03-15", range(1050, 1100, 10))):
        pass_log(root, day, a, range(2000, 1950, -10))
    write_log(root, "2025-03-16", "watch-z.log", ["10:00:00 1601:CCCC 00"])
    assert "contradicts C" not in crosscheck.report(str(root), ["2025-03-16"], [dict(LIN, signal="stub_c")], STUB_SIGS)


@pytest.mark.parametrize("change", [{"offset": 1, "len": 1}, {"module": "1637"}, {"bits": "0"}])
def test_a_c_signal_elsewhere_in_the_reply_does_not_confirm_the_reference(root, change):
    up = range(1000, 1400, 10)
    pass_log(root, "2025-03-16", up, up)
    sigs = [{**s, **change} if s["id"] == "stub_ref" else s for s in STUB_SIGS]
    assert "is not graded C: not enough for C" in crosscheck.report(str(root), ["2025-03-16"], [LIN], sigs)


def test_a_met_bar_against_a_provisional_reference_is_not_ready_for_c(root):
    up = range(1000, 1400, 10)
    pass_log(root, "2025-03-16", up, up)
    text = crosscheck.report(str(root), ["2025-03-16"], [LIN], [s for s in STUB_SIGS if s["id"] != "stub_ref"])
    assert "| stub_p (P) | meets bar, but the reference 1601:E3E9 is not graded C: not enough for C [lin]" in text
    assert "ready for owner review" not in text


def test_since_leaves_earlier_days_out_of_the_bar_and_says_so(root):
    up = range(1000, 1400, 10)
    pass_log(root, "2025-03-15", up, range(2000, 1600, -10))  # fails
    pass_log(root, "2025-04-16", up, up)
    assert "meets bar" not in crosscheck.report(str(root), ["2025-04-16"], [LIN], STUB_SIGS)
    text = crosscheck.report(str(root), ["2025-04-16"], [dict(LIN, since="2025-04")], STUB_SIGS)
    assert "meets bar: ready for owner review" in text and "since 2025-04, 1 earlier day(s) left out" in text
    assert "Left out (before since 2025-04): 2025-03-15." in text


MATCH_SIGS = [{"id": "front_motor_speed_1631", "module": "1631", "did": "E303", "confidence": "P"},
              {"id": "a_byte", "module": "1631", "did": "E303", "confidence": "P", "offset": 1, "len": 1},
              {"id": "a_signed", "module": "1631", "did": "E303", "confidence": "P", "type": "s"},
              {"id": "a_bit", "module": "1631", "did": "E303", "confidence": "P", "bits": "0"}]


@pytest.mark.parametrize("change,match", [
    ((), None),
    (('a: {did: "1631:E303"', 'a: {did: "1637:E303"'), "is not on a.did"),
    (("signal: front_motor_speed_1631", "signal: a_byte"), "byte 1, bytes 1"),
    (("signal: front_motor_speed_1631", "signal: a_signed"), "signed"),
    (("signal: front_motor_speed_1631", "signal: a_bit"), "only bits"),
])
def test_load_checks_matches_the_signal_to_the_did_and_decode(tmp_path, change, match):
    p = tmp_path / "checks.yaml"
    p.write_text(GOOD.replace(*change) if change else GOOD)
    if match is None:
        assert crosscheck.load_checks(str(p), signals=MATCH_SIGS)
    else:
        with pytest.raises(ValueError, match=match):
            crosscheck.load_checks(str(p), signals=MATCH_SIGS)


def test_load_checks_takes_the_byte_field_of_a_signal_and_a_since_month(tmp_path):
    p = tmp_path / "checks.yaml"
    text = GOOD.replace("signal: front_motor_speed_1631", "signal: a_byte").replace("add: -16384}", "byte: 1, bytes: 1}")
    p.write_text(text.replace("opened: 2025-03", "opened: 2025-03\n  since: 2025-04"))
    assert crosscheck.load_checks(str(p), signals=MATCH_SIGS)[0]["since"] == "2025-04"
    p.write_text(text.replace("opened: 2025-03", "opened: 2025-03\n  since: 2025-04-02"))
    with pytest.raises(ValueError, match="since must be a month"):
        crosscheck.load_checks(str(p), signals=MATCH_SIGS)
