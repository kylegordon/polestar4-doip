"""The other sources `p4 crosscheck` uses: marked steps, outside measures, snapshots and scans (offline)."""
import datetime
import json
import re
import time

import pytest

from p4doip import crosscheck, decode, sources

DAY = "2025-03-16"
SWITCH = {"id": "stub_switch", "module": "1A01,1A02", "did": "4100", "name": "x", "confidence": "P", "offset": 1, "len": 1}
STATE = dict(SWITCH, values={"00": "off", "01": "on"})
LEVEL = {"id": "stub_level", "module": "1650", "did": "EE13", "name": "x", "confidence": "P", "len": 2, "type": "u"}
CHECK = {"id": "odo", "signal": "stub_odo", "hypothesis": "h.", "kind": "equal", "opened": "2025-03",
         "a": {"did": "1601:DD01"}, "b": {"outside": "app.odometer", "unit": "km"}, "max_age": 21600,
         "bar": {"min_pairs": 3, "tolerance": 1, "min_rises": 2, "min_holds": 2, "min_levels": 2}}
ODO = {"id": "stub_odo", "module": "1601", "did": "DD01", "name": "x", "confidence": "P"}


def at(secs, day=DAY):
    """Seconds after 10:00 as the full stamp new logs and marks carry."""
    t = datetime.datetime.fromisoformat(day + "T10:00:00+00:00") + datetime.timedelta(seconds=secs)
    return t.isoformat()


def put(root, name, lines, day=DAY):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines))


def watch(root, key, points, end, name="watch-a.log", day=DAY):
    """A change-only log of one DID from (second, hex) points; another DID keeps the log running to `end`."""
    lines = [(0, "%s connected: 2 reads per pass -> x" % at(0, day)), (0, "%s 1612:ABCD 00" % at(0, day)),
             (end, "%s 1612:ABCD CHANGE 00 -> 01" % at(end, day))]
    last = None
    for t, v in points:
        lines.append((t, "%s %s %s" % (at(t, day), key, v if last is None else "CHANGE %s -> %s" % (last, v))))
        last = v
    put(root, name, [x for _, x in sorted(lines, key=lambda x: x[0])], day)


def marks(root, points, name="marks.jsonl", day=DAY):
    put(root, name, [{"t": at(t, day), "mark": text} for t, text in points], day)


def report(root, sigs, checks=(), day=DAY):
    return crosscheck.report(str(root), [day], list(checks), sigs)


def section(text, name):
    return text.split("\n## %s" % name)[1].split("\n## ")[0]


# -- marked steps: states ------------------------------------------------------
SWITCHED = [(0, "ff00"), (103, "ff01"), (203, "ff00"), (303, "ff01"), (403, "ff00")]
PRESSES = [(100, "seat on"), (200, "seat off"), (300, "seat on"), (400, "seat off")]


def test_a_change_at_two_marks_each_way_is_proposed_per_module_at_the_signals_bytes(root):
    watch(root, "1A01:4100", SWITCHED, 1000)
    watch(root, "1A02:4100", [(0, "ff00"), (103, "ee00")], 1000, "watch-b.log")  # only a byte outside the signal moves
    marks(root, PRESSES)
    text = report(root, [STATE])
    rows = [x for x in section(text, "Proposed changes").splitlines() if x.startswith("| stub_switch")]
    assert len(rows) == 1 and rows[0].startswith("| stub_switch (P) on 1A01 | changed at 2+ marks in both directions: ready for owner review for C |")
    assert '00 -> 01 after 2 marks (0 with no mark near): "seat on"; back after 2 (0): "seat off"' in rows[0] and DAY + "/watch-a.log" in rows[0]
    assert '- 00 -> 01: 2 mark(s), 0 time(s) with no mark near. 2025-03-16, 10:01:40 +3 s "seat on"' in section(text, "Marked steps")
    assert "stub_switch on 1A02" in section(text, "Marked steps").split("Watched, but no change after a mark (1): ")[1]


@pytest.mark.parametrize("points", [
    PRESSES[:3],                                                 # back only once
    [(100, "seat on"), (200, "seat off"), (290, "x"), (400, "seat off")][:2],
    [(t, "unattended: start watch charge") for t, _ in PRESSES],
    [(t, "xscan: 1A01 block") for t, _ in PRESSES],
    [(t, "charge guard: stop at 80 %") for t, _ in PRESSES],
    [(t, "session start") for t, _ in PRESSES],
    [(t, "prompt step 1: Open the bonnet: no change seen") for t, _ in PRESSES],
    [(t - 70, text) for t, text in PRESSES],                     # more than 60 s before the change
    [(t + 10, text) for t, text in PRESSES],                     # after the change
])
def test_too_few_automatic_or_distant_marks_propose_nothing(root, points):
    watch(root, "1A01:4100", SWITCHED, 1000)
    marks(root, points)
    assert "stub_switch" not in section(report(root, [STATE]), "Proposed changes")


def test_one_mark_followed_by_repeated_changes_counts_once(root):
    watch(root, "1A01:4100", [(0, "ff00"), (102, "ff01"), (104, "ff00"), (106, "ff01"), (108, "ff00")], 1000)
    marks(root, [(100, "seat on")])
    text = report(root, [STATE])
    assert "stub_switch" not in section(text, "Proposed changes") and "00 -> 01: 1 mark(s)" in text


def test_the_same_mark_in_both_files_and_a_copy_counts_once(root):
    watch(root, "1A01:4100", [(0, "ff00"), (103, "ff01"), (203, "ff00")], 1000)
    marks(root, PRESSES[:2])
    marks(root, PRESSES[:2], "pi-marks.jsonl")
    (root / "local").mkdir()
    # p4 mark reads the clock twice: the session log's copy can be a second earlier
    (root / "local" / "session-log.md").write_text("# Session log\n- 10:01:39 seat on\n- 10:03:20 seat off\n")
    ms = sources.load_marks(str(root), [DAY])
    assert [x for _, x in ms.steps] == ["seat on", "seat off"] and ms.log["added"] == 0 and ms.log["records"] == 2
    assert "stub_switch" not in section(report(root, [STATE]), "Proposed changes")


def test_a_change_as_frequent_without_marks_and_jitter_are_not_proposed(root):
    flips = [(0, "ff00")] + [(100 * i + 3, "ff01" if i % 2 else "ff00") for i in range(1, 90)]
    watch(root, "1A01:4100", flips, 9000)
    marks(root, PRESSES)
    text = report(root, [STATE])
    assert "stub_switch" not in section(text, "Proposed changes") and "As frequent without marks: not proposed." in text
    # a number that flickers by one count after every mark of a log made of nothing but marked steps
    watch(root, "1A01:4100", [(0, "ff38")] + [(100 * i + k, "ff39" if k == 5 else "ff38") for i in range(1, 5) for k in (5, 9)], 460)
    text = report(root, [SWITCH])
    assert "stub_switch" not in section(text, "Proposed changes") and "4 also followed by the reverse: jitter." in text


def test_a_change_seen_after_a_reconnect_that_spans_the_mark_does_not_count(root):
    marks(root, PRESSES)
    watch(root, "1A01:4100", SWITCHED, 1000)
    p = root / "runs" / DAY / "watch-a.log"
    lines = p.read_text().splitlines()
    at_mark = next(i for i, x in enumerate(lines) if x.startswith(at(103)))
    lines[at_mark:at_mark] = [at(50) + " ERROR connection lost: x; reconnecting", at(101) + " connected: 2 reads per pass -> x"]
    p.write_text("\n".join(lines) + "\n")
    assert "stub_switch" not in section(report(root, [STATE]), "Proposed changes")
    # polling that stopped only after the mark: the old value was still read at the mark, so the change is the step's
    p.write_text("\n".join(lines).replace(at(50) + " ERROR", at(100) + " ERROR") + "\n")
    assert "| stub_switch (P) on 1A01 |" in report(root, [STATE])


# -- marked steps: numbers -----------------------------------------------------
def level_run(root, moves, step=20, drift=0, end=20000):
    """1650:EE13 falling by 1000 at each charge start and rising at each stop, on top of a slow drift and a wobble."""
    v, points, due = 30000, [], dict(moves)
    for t in range(0, end, step):
        for m in [m for m in due if m <= t]:
            v += due.pop(m)
        points.append((t, "%04x" % (v + (drift * t) // 100 + (t // step) % 3)))
    watch(root, "1650:EE13", points, end)


CHARGE = [(5000, "wallbox RESUME charging"), (5400, "wallbox STOP charging"), (5800, "charge: HA Zaptec authorize 2 (start)"),
          (6200, "charge: HA Zaptec deauthorize 2 (stop)"), (6600, "wallbox RESUME charging"), (7000, "wallbox STOP charging")]


def test_a_number_that_steps_with_the_action_is_proposed_and_one_that_drifts_is_not(root):
    marks(root, CHARGE)
    level_run(root, {t: -1000 if i % 2 == 0 else 1000 for i, (t, _) in enumerate(CHARGE)})
    text = report(root, [LEVEL])
    row = next(x for x in section(text, "Proposed changes").splitlines() if x.startswith("| stub_level (P) on 1650"))
    assert "moved one way at every on step and back at every off step" in row
    assert "charge, 60 s: on 3 of 3 down" in row and "off 3 of 3 up" in row and "by chance" in row
    level_run(root, {}, drift=30)
    text = report(root, [LEVEL])
    assert "stub_level" not in section(text, "Proposed changes") and "on 3 of 3 up" in text and "off 0 of 3 down" in text


def test_a_number_that_happens_to_follow_two_steps_fails_the_chance_limit(root):
    marks(root, [(t - 200, text) for t, text in CHARGE[:4]])
    # 400 s down and 400 s up in turn all day, in time with the steps: 2 of 2 each way says nothing
    level_run(root, {t: 50 if (t // 400) % 2 else -50 for t in range(0, 20000, 20)})
    text = report(root, [LEVEL])
    assert "stub_level" not in section(text, "Proposed changes") and re.search(r"on 2 of 2 .* off 2 of 2 .*by chance 0\.1", text)
    assert sources.chance(2, 2, 50, 50, 100) > sources.CHANCE_MAX > sources.chance(5, 6, 55, 20, 100)


def test_action_classes_and_repeated_marks():
    assert sources.action("HA climate ON 1 (charging)") == ("climate", "on")
    assert sources.action("walltest pass 1: wallbox STOP (HA button)") == ("charge", "off")
    for text in ("owner voltmeter 14.2 V (climate on)", "about to press wallbox STOP 1", "charge STOP 1 took effect", "HA Zaptec start/stop automations off", "phantom braking"):
        assert sources.action(text) is None, text
    assert sources.action("climate ON, then climate OFF") == ("mixed", "")
    steps = sources.action_steps([(0, "climate ON"), (50, "HA climate ON again"), (100, "climate OFF"), (400, "climate OFF")])
    assert steps == [(0, "climate", "on"), (100, "climate", "off"), (400, "climate", "off")]


# -- marks: reading ------------------------------------------------------------
def test_marks_count_bad_lines_and_move_late_ones_back(root):
    put(root, "marks.jsonl", [{"t": at(100), "mark": "climate OFF 1 (HA, within the last 10 s)"}, '{"t": "2025-', "[1]",
                              {"t": DAY, "mark": "no time of day"}, {"t": at(5), "mark": " "}, {"_p4_repaired": True}])
    ms = sources.load_marks(str(root), [DAY])
    assert [sources._stamp(t)[-8:] for t, _ in ms.steps] == ["10:01:30"]
    assert ms.files["bad"] == 4 and ms.files["records"] == 1
    assert "| Marks (marks.jsonl) | 1 | 1 | 1 | 4 line(s) not read |" in report(root, [])


def test_session_log_lines_are_dated_or_counted_never_guessed(root):
    put(root, "marks.jsonl", [{"t": "2025-03-15T09:00:00+00:00", "mark": "one"}], "2025-03-15")
    put(root, "marks.jsonl", [{"t": "2025-03-15T09:30:00+00:00", "mark": "two"}, {"t": "2025-03-16T12:00:00+00:00", "mark": "three"}])
    (root / "local").mkdir()
    (root / "local" / "session-log.md").write_text("\n".join([
        "# Session log", "- 08:00:00 before any date", "- 09:00:00 one", "- 09:10:00 same day", "- 09:30:00 two",
        "- 15:00:00 only the 15th fits", "- 11:00:00 either day fits", "- 12:00:00 three", "- 12:05:00 nothing after it",
        "## 2025-03-14 backfilled", "- 07:00:00 under a heading", "- 2025-03-13 06:00:00 its own date",
        "- 2025-03-17 06:00:00 after these runs", "a plain note"]) + "\n")
    ms = sources.load_marks(str(root), ["2025-03-14", "2025-03-15", DAY])
    assert [(sources._stamp(t)[:10], x) for t, x in ms.steps] == [
        ("2025-03-13", "its own date"), ("2025-03-14", "under a heading"), ("2025-03-15", "one"), ("2025-03-15", "same day"),
        ("2025-03-15", "two"), ("2025-03-15", "only the 15th fits"), (DAY, "three")]
    assert ms.log["undated"] == 3 and ms.log["added"] == 4


def test_lines_before_the_first_known_one_and_lines_that_say_their_date(root):
    """No line is older than the first run day, so an evening before the first mark can only be that day's."""
    put(root, "marks.jsonl", [{"t": "2025-03-15T09:00:00+00:00", "mark": "one"}, {"t": "2025-03-18T09:00:00+00:00", "mark": "two"}], "2025-03-15")
    text = "- 20:00:00 evening\n- 08:00:00 either\n- 09:00:00 one\n- 11:00:00 2025-03-17: said\n- 12:00:00 2025-03-19: too late\n- 09:00:00 two\n"
    got, st = session_log(root, text, ["2025-03-14", "2025-03-15"])
    assert got == [("2025-03-14, 20:00:00", "evening"), ("2025-03-15, 09:00:00", "one"), ("2025-03-18, 09:00:00", "two")]
    assert st["undated"] == 2
    got, st = session_log(root, text, ["2025-03-14", "2025-03-15", "2025-03-18"])
    assert ("2025-03-17, 11:00:00", "2025-03-17: said") in got and st["undated"] == 2
    got, st = session_log(root, "- 21:14:09 indicator\n- 09:00:00 one\n", ["2025-03-15"])
    assert [x for _, x in got] == ["one", "two"] and st["undated"] == 1     # that evening is after the mark that follows the line
    got, st = session_log(root, "- 09:00:00 one\n- 11:00:00 2025-03-16 logs copied, belt on\n- 09:00:00 two\n", ["2025-03-15"])
    assert st["undated"] == 1                                        # a day it talks about, not the day it was written
    got, st = session_log(root, "- 09:00:00 one\n- 23:30:00 x\n- 08:59:00 late\n- 23:00:00 three\n", ["2025-03-15"])
    assert "x" not in [x for _, x in got]                            # after the mark that follows it
    got, _ = session_log(root, "# 2025-02-30 no such day\n- 20:00:00 evening\n- 09:00:00 one\n", ["2025-03-14", "2025-03-15"])
    assert [x for _, x in got] == ["one", "two"]                # after a heading, however wrong, nothing is taken from the first day


def test_mark_text_is_masked_before_it_is_cut(root):
    vin = "LPS" + "ED3KA1RL0" + "12345"
    watch(root, "1A01:4100", SWITCHED, 1000)
    marks(root, [(100, "x" * 60 + " " + vin)])
    text = report(root, [STATE])
    assert "00 -> 01: 1 mark(s)" in text and vin[:6] not in text


# -- outside measures ----------------------------------------------------------
def outside(points, name="app.odometer", unit="km"):
    return [{"t": at(t), "name": name, "value": v, "unit": unit} for t, v in points]


def test_a_counter_meets_its_bar_from_a_log_a_snapshot_and_a_scan(root):
    watch(root, "1601:DD01", [(0, "000064"), (600, "00006e")], 700)                       # 100, then 110 km
    put(root, "snap-a.json", [json.dumps({"t": at(9000), "values": {"1601:DD01": "00006e"}})])
    put(root, "scan-1601.jsonl", [{"t": at(20000), "tgt": "1601", "did": "DD01", "status": "ok", "data": "000078"},
                                  {"t": at(30000), "tgt": "1601", "did": "DD01", "status": "ok", "data": "000078"}])
    put(root, "outside.jsonl", outside([(10, 100), (900, 110), (20100, 120), (40000, 121)]))
    text = report(root, [ODO], [CHECK])
    assert "| stub_odo (P) | meets bar: ready for owner review for C [odo] | 4 pairs with app.odometer on 1 day(s), " \
           "0.0% outside the tolerance, 2 separate rise(s), 2 level(s) held |" in text
    assert "bar met." in section(text, "Checks")
    assert "| Outside measures (outside.jsonl) | 1 | 4 | 4 | 0 line(s) not read; app.odometer (km) 4 |" in text


def test_a_value_that_disagrees_fails_and_a_still_one_gives_no_verdict(root):
    watch(root, "1601:DD01", [(0, "000064")], 700)
    put(root, "outside.jsonl", outside([(10, 150), (20, 160), (30, 170)]))
    text = report(root, [ODO], [CHECK])
    assert "fails the bar on a new day: review [odo]" in text and "Largest differences: 100 against 170" in text
    put(root, "outside.jsonl", outside([(10, 100), (20, 101), (30, 100)]))
    text = report(root, [ODO], [CHECK])
    assert "[odo]" not in section(text, "Proposed changes")
    assert "- odo: paired but no verdict (too little movement (separate rises 0 of 2, levels held 0 of 2" in section(text, "Gaps")


def test_missing_far_mixed_and_malformed_outside_data_are_reported(root):
    watch(root, "1601:DD01", [(0, "000064")], 700)
    text = report(root, [ODO], [CHECK])
    assert "- odo: no outside data for app.odometer (runs/<date>/outside.jsonl)" in section(text, "Gaps")
    assert "| Outside measures (outside.jsonl) | **absent** | - | - | - |" in text
    good = outside([(60000, 100)])
    put(root, "outside.jsonl", good + [
        "not json", dict(good[0], t="2025-03-16T10:00:00"), dict(good[0], value="19306"), dict(good[0], value=True),
        dict(good[0], name="sensor.car_123"), dict(good[0], unit=None), {"name": "app.odometer"}])
    text = report(root, [ODO], [CHECK])
    assert "- odo: app.odometer has values, but 1601:DD01 was never read near them" in section(text, "Gaps")
    assert "| 1 | 1 | 1 | 7 line(s) not read;" in text and "car_123" not in text
    put(root, "outside.jsonl", outside([(10, 100)]) + outside([(20, 62)], unit="mi"))
    text = report(root, [ODO], [CHECK])
    assert "- odo: app.odometer is given in more than one unit, not compared" in section(text, "Gaps")


def test_separate_rises_and_falls():
    def moves(values, tol=0.5, counter=False, every=60):
        return sources.separate_moves([sources.Match(i * every, v, v, True) for i, v in enumerate(values)], tol, counter)
    one_charge = moves([50, 51, 52, 53, 54])
    assert (one_charge["rises"], one_charge["falls"], one_charge["up_levels"]) == (1, 0, 5)
    twice = moves([50, 54, 50, 51, 50, 54, 50])  # the 50-51-50 wobble is within twice the tolerance
    assert (twice["rises"], twice["falls"]) == (2, 2)
    assert moves([50, 51, 50, 51, 50])["rises"] == 0
    assert moves([100, 110, 120], 1, True, every=60)["rises"] == 1      # one drive
    assert moves([100, 110, 120], 1, True, every=7200)["rises"] == 2    # hours apart
    assert moves([100, 110, 90], 1, True)["falls"] == 1


def test_nearest_reading_prefers_the_one_current_at_that_time():
    near = sources.Nearest([sources.Span(0, 100, "01"), sources.Span(10, 12, "02"), sources.Span(200, 200, "03")])
    assert near(50, 0).value == "01" and near(11, 0).value == "02" and near(190, 20).value == "03"
    assert near(150, 20) is None and sources.Nearest([])(5, 99) is None


def test_an_outside_day_alone_is_not_a_run_day_but_its_values_count(root):
    watch(root, "1601:DD01", [(0, "000064")], 700)
    put(root, "outside.jsonl", outside([(10, 100)]), "2025-03-15")
    put(root, "outside.jsonl", outside([(10, 100)]), "2025-03-18")
    assert crosscheck.run_days(str(root)) == [DAY]
    assert sources.load_outside(str(root), DAY).days == {"2025-03-15": 1}  # not the later day's


GOOD = """
- id: x
  signal: odometer
  hypothesis: h.
  kind: equal
  a: {did: "1601:DD01"}
  b: {outside: "app.odometer", unit: "km"}
  bar: {min_pairs: 1, tolerance: 1, min_rises: 2, min_holds: 2, min_levels: 2}
  opened: 2025-03
"""


@pytest.mark.parametrize("change,match", [
    (('"app.odometer"', '"sensor.car_odometer"'), "b must be"),
    (('"app.odometer"', '"app.odometer_123"'), "b must be"),
    (('unit: "km"}', 'did: "1601:DD02", unit: "km"}'), "b must be"),
    ((', unit: "km"', ''), "b must be"),
    (('unit: "km"', 'unit: 1'), "b must be"),
    (('a: {did: "1601:DD01"}', 'a: {outside: "app.odometer"}'), "a must be"),
    (('b: {outside: "app.odometer", unit: "km"}', 'b: {did: "1611:DD01"}'), "does not fit b"),
    (("min_holds: 2", "min_holds: 2, min_falls: 2"), "one of min_falls and min_holds"),
    (("min_holds: 2, ", ""), "one of min_falls and min_holds"),
    (("tolerance: 1", "tolerance: -1"), "tolerance must be"),
    (("min_rises: 2", "min_rises: 0"), "min_rises must be"),
    (("tolerance: 1, ", ""), "bar needs"),
    (("opened: 2025-03", "opened: 2025-03\n  active_above: 5"), "active_above is not used"),
    (("signal: odometer", "signal: lead:1601:DD02"), "lead must name"),
])
def test_load_checks_validates_outside_checks(tmp_path, change, match):
    p = tmp_path / "checks.yaml"
    p.write_text(GOOD)
    assert crosscheck.load_checks(str(p))[0]["b"] == {"outside": "app.odometer", "unit": "km"}
    assert GOOD.count(change[0]) == 1
    p.write_text(GOOD.replace(*change))
    with pytest.raises(ValueError, match=match):
        crosscheck.load_checks(str(p))


def test_the_tracked_outside_checks_pair_real_encodings(root):
    checks = {c["b"]["outside"]: c for c in crosscheck.load_checks() if "outside" in c["b"]}
    assert set(checks) == {"app.odometer", "app.battery_level", "app.outside_temperature", "app.cabin_temperature"}
    put(root, "snap-a.json", [json.dumps({"t": at(0), "values": {"1601:E37A": "0427", "1635:EE07": "1644",
                                                                     "1A11:9800": "0a1503a2032a0c27"}})])
    put(root, "outside.jsonl", outside([(5, 55)], "app.battery_level", "%") + outside([(5, 7.5)], "app.outside_temperature", "°C")
        + outside([(5, 33.0)], "app.cabin_temperature", "°C"))
    text = report(root, decode.load(), checks.values())
    assert text.count("1 pairs with app.") == 3 and text.count(", 0.0% outside the tolerance") == 3


# -- snapshots and scans for pairs of DIDs, and the sources list -----------------
def test_snapshot_and_scan_pairs_are_listed_apart_from_the_watch_pairs(root):
    lin = {"id": "lin", "signal": "stub_p", "hypothesis": "h.", "kind": "linear", "opened": "2025-03",
           "a": {"did": "1637:E303"}, "b": {"did": "1637:E3E9"}, "bar": {"min_pairs": 3, "r_min": 0.9}}
    sig = {"id": "stub_p", "module": "1637", "did": "E303", "name": "x", "confidence": "P"}
    for i, v in enumerate((16, 32, 48)):
        put(root, "snap-%d.json" % i, [json.dumps({"t": at(i), "values": {"1637:E303": "%04x" % v, "1637:E3E9": "%04x" % (2 * v)}})])
    put(root, "snap-one-side.json", [json.dumps({"t": at(9), "values": {"1637:E303": "0001"}})])
    put(root, "scan-1637.jsonl", [{"t": at(t), "tgt": "1637", "did": d, "status": "ok", "data": "0010"}
                                  for t, d in ((0, "E303"), (2, "E3E9"), (100, "E303"))])
    text = report(root, [sig], [lin])
    assert "Snapshots (not counted in the bar): 3 pair(s) from 3 file(s), r 1.000, slope 0.5000, intercept 0.0." in text
    assert "Scans (not counted in the bar): 1 pair(s) from 1 file(s)" in text
    assert "No paired reads on any day." in text and "[lin]" not in section(text, "Proposed changes")


def test_sources_lists_what_was_used_and_what_is_absent(root):
    put(root, "watch-a.log", [at(0) + " 1612:ABCD 00"])
    text = section(report(root, []), "Sources")
    assert "| Watch logs | 1 | 1 readings in 1 file(s) | 1 | - |" in text
    for name in ("Snapshots", "Scans", "Marks (marks.jsonl)", "Session log (local/session-log.md)", "Outside measures (outside.jsonl)"):
        assert "| %s | **absent** | - | - | - |" % name in text


def test_many_files_are_read_by_worker_processes_with_the_same_result(root, monkeypatch):
    marks(root, PRESSES)
    watch(root, "1A01:4100", SWITCHED, 1000)
    for i in range(3):
        put(root, "watch-x%d.log" % i, [at(0) + " 1612:ABCD 00"])
    alone = report(root, [STATE])
    monkeypatch.setattr(sources, "POOL_FROM", 1)
    assert report(root, [STATE]) == alone and re.search(r"\| stub_switch \(P\) on 1A01", alone)


# -- polling that stopped without a word ---------------------------------------
def log(root, *lines, name="watch-a.log"):
    put(root, name, ["%s %s" % (at(t), x) for t, x in lines])


def at_s(secs):
    return datetime.datetime.fromisoformat(at(secs)).timestamp()


def counted(c, mark=500):
    """({change: {mark index: seconds after `mark`}}, {change: unmarked changes}) of one log."""
    marked, alone = {}, {}
    for t, a, b, i in c["events"]:
        if i is None:
            alone[(a, b)] = alone.get((a, b), 0) + 1
        else:
            marked.setdefault((a, b), {})[i] = round(t - at_s(mark))
    return marked, alone


def changes(root, sig=STATE, key="1A01:4100"):
    want = sources.Wanted({key: [sig]}, frozenset([key]), sources.load_marks(str(root), [DAY]).steps, [])
    return sources.read_watch(want, (DAY, str(root / "runs" / DAY / "watch-a.log")))


def test_a_value_is_not_held_over_a_restart_with_no_error_line(root):
    log(root, (0, "connected: 1 reads per pass -> x"), (1, "1601:DD01 000064"), (36000, "connected: 1 reads per pass -> x"),
        (36001, "1601:DD01 000078"))
    put(root, "outside.jsonl", outside([(18000, 100)]))
    check = dict(CHECK, max_age=3600)
    assert "- odo: app.odometer has values, but 1601:DD01 was never read near them" in report(root, [ODO], [check])


def test_a_change_first_read_after_a_restart_is_only_counted(root):
    marks(root, [(36002, "seat on")])
    log(root, (0, "connected: 1 reads per pass -> x"), (1, "1A01:4100 ff00"), (36000, "connected: 1 reads per pass -> x"),
        (36006, "1A01:4100 ff01"), (36100, "1A01:4100 CHANGE ff01 -> ff00"))
    c = changes(root)["changes"][("stub_switch", "1A01:4100")]
    assert counted(c) == ({}, {("01", "00"): 1}) and c["unknown"] == 1
    assert c["near"] == [] and c["away"] == [(at_s(36062), at_s(36100))]  # of 36100 s
    text = report(root, [STATE])
    assert "stub_switch on 1A01 (1 change(s) counted for neither: polling gap or failed read)" in section(text, "Marked steps")


def test_a_reconnect_after_an_error_leaves_an_unmarked_change_undated(root):
    marks(root, [(500, "seat on")])
    log(root, (0, "connected: 2 reads per pass -> x"), (0, "1612:ABCD 00"), (1, "1A01:4100 ff00"), (50, "ERROR connection lost: x"),
        (80, "connected: 2 reads per pass -> x"), (83, "1A01:4100 CHANGE ff00 -> ff01"), (503, "1A01:4100 CHANGE ff01 -> ff00"))
    c = changes(root)["changes"][("stub_switch", "1A01:4100")]
    assert counted(c) == ({("01", "00"): {0: 3}}, {}) and c["unknown"] == 1
    assert "1 change(s) counted for neither: first seen after a break in polling or a failed read" in report(root, [STATE])


def test_a_number_is_not_compared_over_a_gap_in_polling():
    key, steps = "1650:EE13", [(1002.0, "charge", "on")]
    want = sources.Wanted({key: [LEVEL]}, frozenset(), [], steps)
    seq = [(0.0, b"\x00\x01", ""), (1000.0, None, sources.RESTART), (1006.0, b"\x00\x09", "")]
    got = sources._moves(LEVEL, seq, sources.Runs([(0, 100), (1000, 1200)]), want)
    assert got["steps"] == {}
    assert got["control"] == {60: {2: 0, 1012: 0, 1072: 0, 1132: 0}, 180: {1012: 0}}  # 98 s and 188 s polled, not 1200


# -- bits ----------------------------------------------------------------------
@pytest.mark.parametrize("values,proposed", [(("0e", "0f"), False), (("0e", "4f"), True)])
def test_a_bits_signal_changes_only_with_its_own_bits(root, values, proposed):
    sig = dict(SWITCH, bits={"40": "on"}, module="1A01")
    watch(root, "1A01:4100", [(t, "ff" + values[i % 2]) for i, (t, _) in enumerate(SWITCHED)], 1000)
    marks(root, PRESSES)
    text = report(root, [sig])
    assert ("| stub_switch (P) on 1A01 |" in text) is proposed and ("00 -> 40 after 2 marks" in text) is proposed
    assert sources._word(dict(sig, bits={"0040": "x"}, len=2, offset=0, endian="little"), b"\xff\xff") == b"\x40\x00"


# -- nothing is skipped unsaid ---------------------------------------------------
def test_signals_that_could_not_be_tested_are_named(root):
    many = [(10 * i, "%02x" % i) for i in range(12)]
    watch(root, "1A03:4100", many, 200)
    watch(root, "1A04:4100", many, 200, "watch-b.log")
    sigs = [STATE, dict(SWITCH, id="wide", module="1A03", offset=0, values={"00": "x"}), dict(SWITCH, id="num", module="1A04", offset=0)]
    text = section(report(root, sigs), "Marked steps")
    assert "In no watch log, so not tested (2): stub_switch on 1A01, stub_switch on 1A02." in text
    assert "Too many values (more than 10), not tested (1): wide on 1A03." in text
    assert "fewer than two on and two off steps with a value at both ends, not tested (1): num on 1A04." in text


def test_sources_names_the_new_day_a_source_lacks_and_what_could_not_be_used(root):
    old = "2025-03-15"
    put(root, "watch-a.log", [at(0) + " 1612:ABCD 00"])
    put(root, "watch-empty.log", [])
    marks(root, [(0, "x")], day=old)
    ok = {"tgt": "1612", "did": "ABCD", "status": "ok", "data": "01", "t": at(0, old)}
    put(root, "scan-1612.jsonl", [ok, dict(ok, t=old), dict(ok, data="xyz"), '{"status": "ok", "tgt": "16'], old)
    put(root, "snap-a.json", ["{broken"], old)
    put(root, "snap-b.json", ['{"t": "%s", "values": {}}' % at(0)], old)
    put(root, "snap-c.json", ['{"t": "soon", "values": {"1612:ABCD": "00"}}'], old)
    for name in ("dtc-1612.jsonl", "ext-1612.jsonl", "pi-unattended.log", "crosscheck.md", "horn.out"):
        put(root, name, [])
    (root / "local").mkdir()
    (root / "local" / "session-log.md").write_text("- 10:02 climate ON\n- a plain note\n")
    text = section(report(root, []), "Sources")
    assert "| Watch logs | 1 | 1 readings in 2 file(s) | 1 | 1 file(s) with no readings |" in text
    assert "| Marks (marks.jsonl) | 1 | 1 | 0; **none on 2025-03-16** |" in text
    assert "| Scans | 1 | 2 answered reads in 1 file(s) | 0; **none on 2025-03-16** | 2 answered line(s) cut short or with no hex data; " \
           "1 read(s) with no time of day: not paired |" in text
    assert "1 file(s) that cannot be read; 1 with no usable time: not compared with outside measures; 1 file(s) with no values |" in text
    assert "1 left out, no seconds in the time |" in text
    assert "| Not used | - | 4 file(s) | - | dtc 1, ext 1, other 1, unattended 1 |" in text


# -- more marked steps -----------------------------------------------------------
def test_one_on_step_that_did_not_move_stops_the_proposal(root):
    marks(root, CHARGE)
    level_run(root, {5000: -1000, 5400: 1000, 6200: 1000, 6600: -1000, 7000: 1000})  # nothing at 5800
    text = report(root, [LEVEL])
    assert "charge, 60 s: on 2 of 3 down" in text and "off 3 of 3 up" in text
    assert "stub_level" not in section(text, "Proposed changes")


def test_too_few_control_windows_give_no_verdict(root):
    marks(root, CHARGE)
    level_run(root, {t: -1000 if i % 2 == 0 else 1000 for i, (t, _) in enumerate(CHARGE)}, end=7600)
    lines = (root / "runs" / DAY / "watch-a.log").read_text().splitlines()
    put(root, "watch-a.log", [x for x in lines if x.split()[0] >= at(4200)])
    text = report(root, [LEVEL])
    assert "on 3 of 3 down" in text and "too few control windows to judge" in text
    assert "stub_level" not in section(text, "Proposed changes")


def test_an_action_in_a_bookkeeping_mark_is_still_a_hand_action():
    assert not sources.automatic("session start: wallbox RESUME") and sources.automatic("session start")
    assert sources.action("session start: wallbox RESUME") == ("charge", "on")
    assert sources.automatic("unattended: climate ON")


def test_marks_in_local_summer_time_and_their_log_lines(root):
    put(root, "marks.jsonl", [{"t": "2025-03-16T10:00:00+01:00", "mark": "one"}, {"t": "2025-03-16T10:20:00+01:00", "mark": "two"}])
    (root / "local").mkdir()
    (root / "local" / "session-log.md").write_text("- 10:00:00 one\n- 10:10:00 only here\n- 10:20:00 two\n")
    ms = sources.load_marks(str(root), [DAY])
    assert [(sources._stamp(t)[-8:], x) for t, x in ms.steps] == [("09:00:00", "one"), ("09:10:00", "only here"), ("09:20:00", "two")]
    assert ms.log["added"] == 1


# -- more outside measures -------------------------------------------------------
def test_another_unit_is_a_gap_and_never_a_failure(root):
    watch(root, "1601:DD01", [(0, "000064")], 700)
    put(root, "outside.jsonl", outside([(10, 62), (20, 62), (30, 62)], unit="mi"))
    text = report(root, [ODO], [CHECK])
    assert "- odo: app.odometer is in mi, the check expects km: not compared" in section(text, "Gaps")
    assert "[odo]" not in section(text, "Proposed changes") and "FAILS" not in text


def counter_verdict(root, app, car):
    """The counter check over app and car readings at (hour, km)."""
    put(root, "scan-1601.jsonl", [{"t": at(3600 * h), "tgt": "1601", "did": "DD01", "status": "ok", "data": "%06x" % v} for h, v in car])
    put(root, "outside.jsonl", outside([(3600 * h, v) for h, v in app]))
    return crosscheck.evaluate_outside(CHECK, sources.gather(str(root), [DAY], [CHECK], {}), {DAY})["overall"]


def test_a_counter_needs_its_holds_and_must_never_drop(root):
    app = [(0, 100), (3, 110), (6, 120), (9, 120)]
    passing = counter_verdict(root, app, [(0, 100), (1, 100), (3, 110), (4, 110), (6, 120)])
    assert (passing["pass"], passing["rises"], passing["holds"]) == (True, 2, 2)
    no_holds = counter_verdict(root, app[:3], [(0, 100), (3, 110), (6, 120)])
    assert no_holds["pass"] is None and no_holds["rises"] == 2 and "levels held 0 of 2" in no_holds["why"]
    dropped = counter_verdict(root, app[:3] + [(h, 50 + h) for h in range(9, 40)],
                              [(0, 100), (1, 100), (3, 110), (4, 110), (6, 120)] + [(h, 50 + h) for h in range(9, 40)])
    assert (dropped["pass"], dropped["why"]) == (False, "FAILS (a counter that fell)")


def test_equal_needs_separate_falls_too():
    check = {"kind": "equal", "bar": {"min_pairs": 1, "tolerance": 1, "min_rises": 2, "min_falls": 2, "min_levels": 1}}
    st = {"n": 9, "mismatch": 0, "rises": 2, "falls": 1, "holds": 0, "up_levels": 5, "down_levels": 5}
    assert crosscheck.passes(check, st) == (None, "too little movement (separate falls 1 of 2)")
    assert crosscheck.passes(check, dict(st, falls=2)) == (True, "meets")


@pytest.mark.parametrize("car,app,holds", [
    ([(0, 100), (2000, 100)], [(0, 100), (4000, 105)], 1),
    ([(0, 100), (900, 105), (2000, 100)], [(0, 100), (4000, 105)], 0),   # the car's reading changed inside the window
    ([(0, 100), (2000, 105)], [(0, 100), (4000, 105)], 0),
    ([(0, 100), (2000, 100)], [(0, 100), (1700, 101), (4000, 105)], 0),  # the outside value was replaced sooner
    ([(0, 100), (2000, 100)], [(0, 100), (1700, None), (4000, 105)], 0), # or ended
    ([(0, 100), (2000, 100)], [(0, 100)], 0),                            # nothing says how long the last row stood
    ([(0, 100), (90000, 100)], [(0, 100), (100000, 105)], 0),            # longer than a value is taken to stand
])
def test_a_level_is_held_only_while_both_stood_still(car, app, holds):
    spans = [sources.Span(t, t, "%06x" % v) for t, v in car]
    assert sources.match_outside(dict(CHECK, max_age=10), spans, app)[1] == holds


def test_a_gap_ends_an_outside_value(root):
    span = [sources.Span(1000, 1000, "000078")]
    assert len(sources.match_outside(CHECK, span, [(0, 100)])[0]) == 1
    assert sources.match_outside(CHECK, span, [(0, 100), (500, None)]) == ([], 0)
    watch(root, "1601:DD01", [(0, "000064")], 700)
    put(root, "outside.jsonl", outside([(10, 100), (20, None)]))
    text = report(root, [ODO], [CHECK])
    assert "1 gap(s); app.odometer (km) 2 |" in text and "of 1 outside value(s)" in text


def test_a_linear_outside_check_runs_end_to_end(root):
    check = dict(CHECK, kind="linear", max_age=5, bar={"min_pairs": 5, "r_min": 0.99, "slope": [0.9, 1.1]})
    watch(root, "1601:DD01", [(100 * i, "%06x" % (100 + 10 * i)) for i in range(8)], 900)
    put(root, "outside.jsonl", outside([(100 * i + 50, 90 + 10 * i) for i in range(8)]))
    text = report(root, [ODO], [check])
    assert "| stub_odo (P) | meets bar: ready for owner review for C [odo] | 8 pairs with app.odometer on 1 day(s), r 1.000, slope 1.0000 |" in text
    assert "Intercept 10.0." in text and "bar met." in section(text, "Checks")
    put(root, "outside.jsonl", outside([(100 * i + 50, 900 - 10 * i) for i in range(8)]))
    assert "fails the bar on a new day: review [odo]" in report(root, [ODO], [check])


def test_snapshot_pairs_of_a_zero_together_check(root):
    check = {"id": "zt", "signal": "stub_odo", "hypothesis": "h.", "kind": "zero_together", "opened": "2025-03",
             "a": {"did": "1637:E303"}, "b": {"did": "1601:E3E9"}, "bar": {"min_pairs": 1, "max_mismatch": 0.1, "dead_band_a": 0, "dead_band_b": 0}}
    for i, (a, b) in enumerate((("00", "00"), ("01", "05"), ("00", "05"))):
        put(root, "snap-%d.json" % i, [json.dumps({"t": at(i), "values": {"1637:E303": a, "1601:E3E9": b}})])
    assert "Snapshots (not counted in the bar): 3 pair(s) from 3 file(s), both zero 1, a zero only 1, b zero only 0, both non-zero 1." \
        in report(root, [ODO], [check])


# -- second review -------------------------------------------------------------
def test_a_long_log_without_changes_does_not_hide_how_often_the_signal_changes_unmarked(root):
    marks(root, PRESSES)
    unmarked = [(800, "ff01"), (900, "ff00"), (1000, "ff01"), (1100, "ff00")]
    watch(root, "1A01:4100", SWITCHED + unmarked, 1300)
    watch(root, "1A01:4100", [(2000, "ff00")], 86000, "watch-parked.log")
    text = report(root, [STATE])
    assert "As frequent without marks: not proposed." in text and "stub_switch" not in section(text, "Proposed changes")


def test_the_proposal_shows_what_the_marks_said(root):
    marks(root, [(100, "seat on"), (200, "seat off by jane@example.com"), (300, "seat on"), (400, "seat " + "x" * 60)])
    watch(root, "1A01:4100", SWITCHED, 1000)
    row = section(report(root, [STATE]), "Proposed changes")
    assert '00 -> 01 after 2 marks (0 with no mark near): "seat on"; back after 2 (0): "seat off by ' in row
    assert "jane@" not in row and '"seat %s..."' % ("x" * 35) in row


@pytest.mark.parametrize("reads,unknown", [(500, 1), (6, 0)])
def test_a_wide_watch_needs_a_whole_pass_after_a_break(root, reads, unknown):
    log(root, (0, "connected: %d reads per pass -> x" % reads), (1, "1A01:4100 ff00"), (1000, "ERROR connection lost: x"),
        (1100, "connected: %d reads per pass -> x" % reads), (1120, "1A01:4100 CHANGE ff00 -> ff01"), (1300, "1612:ABCD 00"))
    c = changes(root)["changes"][("stub_switch", "1A01:4100")]
    assert c["unknown"] == unknown and len(c["events"]) == 1 - unknown


def test_a_car_reading_from_before_the_previous_outside_value_does_not_pair():
    spans = [sources.Span(0, 0, "32")]
    app = [(600, 52), (1200, 54), (1800, 56)]
    assert [m.b for m in sources.match_outside(CHECK, spans, app)[0]] == [52]
    # a later reading that is further away is used instead of the stale one
    assert [(m.a, m.b) for m in sources.match_outside(CHECK, [*spans, sources.Span(2700, 2700, "38")], app)[0]] == [(50, 52), (56, 56)]


@pytest.mark.parametrize("after,unknown", [("ff01", 1), ("ff00", 0)])
def test_a_change_across_a_failed_read_is_counted_as_unknown(root, after, unknown):
    marks(root, [(200, "seat on")])
    log(root, (0, "1A01:4100 ff00"), (100, "1A01:4100 CHANGE ff00 -> no response"), (201, "1A01:4100 CHANGE no response -> " + after),
        (900, "1612:ABCD 00"))
    c = changes(root)["changes"][("stub_switch", "1A01:4100")]
    assert c["unknown"] == unknown and not c["events"]


def test_a_signal_with_no_usable_reading_is_not_called_watched(root):
    log(root, (0, "1A01:4100 no response"), (0, "1A02:4100 ff"), (900, "1612:ABCD 00"))
    text = section(report(root, [STATE]), "Marked steps")
    assert "No usable reading (refused, no response or too short), not tested (2): stub_switch on 1A01, stub_switch on 1A02." in text
    assert "Watched, but no change" not in text


def test_a_number_with_only_step_lines_still_shows_its_unknown_changes(root):
    marks(root, CHARGE)
    log(root, (0, "connected: 6 reads per pass -> x"), (1, "1650:EE13 0001"), (1000, "ERROR connection lost: x"),
        (1100, "connected: 6 reads per pass -> x"), (1101, "1650:EE13 CHANGE 0001 -> 0002"), (9000, "1612:ABCD 00"))
    text = section(report(root, [LEVEL]), "Marked steps")
    assert "charge, 60 s: on 0 of 3" in text and "1 change(s) counted for neither: first seen after a break in polling or a failed read" in text


def test_failure_texts_in_a_snapshot_are_not_values(root):
    put(root, "watch-a.log", [at(0) + " 1612:ABCD 00"])
    put(root, "snap-a.json", [json.dumps({"t": at(0), "values": {"1612:ABCD": "00", "1612:ABCE": "no response"}})])
    put(root, "snap-b.json", [json.dumps({"t": at(0), "values": {"1612:ABCE": "no response"}})])
    assert "| Snapshots | 1 | 1 values in 2 file(s) | 1 | 1 file(s) with no values |" in section(report(root, []), "Sources")


# -- final review: which changes count for a mark --------------------------------
def test_a_mark_the_watch_was_not_polling_at_counts_for_nothing(root):
    marks(root, [(1000 * i, "door step %d" % i) for i in range(4)])
    for i in range(4):
        old, new = ("ff00", "ff01") if i % 2 == 0 else ("ff01", "ff00")
        t = 1000 * i + 20
        log(root, (t, "connected: 2 reads per pass -> x"), (t, "1A01:4100 " + old), (t, "1612:ABCD 00"),
            (t + 20, "1A01:4100 CHANGE %s -> %s" % (old, new)), (t + 900, "1612:ABCD CHANGE 00 -> 01"), name="watch-%d.log" % i)
    text = report(root, [STATE])
    assert "stub_switch on 1A01 (4 change(s) counted for neither: polling gap or failed read)" in text
    assert "stub_switch" not in section(text, "Proposed changes")


def test_a_watch_started_at_the_step_still_counts_and_a_did_read_later_does_not(root):
    marks(root, [(10, "seat on")])
    log(root, (11, "connected: 2 reads per pass -> x"), (12, "1A01:4100 ff00"), (20, "1A01:4100 CHANGE ff00 -> ff01"), (90, "1612:ABCD 00"))
    assert counted(changes(root)["changes"][("stub_switch", "1A01:4100")], 10) == ({("00", "01"): {0: 10}}, {})
    log(root, (0, "connected: 2 reads per pass -> x"), (13, "1A01:4100 ff00"), (20, "1A01:4100 CHANGE ff00 -> ff01"), (90, "1612:ABCD 00"))
    assert changes(root)["changes"][("stub_switch", "1A01:4100")]["unknown"] == 1


def test_too_little_time_without_marks_cannot_be_judged(root):
    marks(root, PRESSES)
    watch(root, "1A01:4100", SWITCHED, 420)
    text = report(root, [STATE])
    assert "Only 212 s without marks: cannot be judged." in text  # 420 s, less 4 x 60 s after marks and 2 s before the first
    assert "stub_switch" not in section(text, "Proposed changes")
    # a value that flips by itself while the marks never stop
    marks(root, [(37 * i, "window step %d" % i) for i in range(30)])
    watch(root, "1A01:4100", [(0, "ff00")] + [(23 * i, "ff01" if i % 2 else "ff00") for i in range(1, 47)], 1100)
    text = report(root, [STATE])
    assert "s without marks: cannot be judged." in text and "stub_switch" not in section(text, "Proposed changes")


def test_a_change_goes_to_the_mark_before_it_and_never_to_a_later_one(root):
    marks(root, [(100, "climate ON"), (103, "note"), (300, "late")])
    watch(root, "1A01:4100", [(0, "ff00"), (101, "ff01"), (299, "ff00")], 1000)
    c = changes(root)["changes"][("stub_switch", "1A01:4100")]
    assert counted(c, 100) == ({("00", "01"): {0: 1}}, {}) and c["unknown"] == 1  # 1 s before a mark: neither


def test_one_step_marked_twice_or_seen_by_two_logs_counts_once(root):
    marks(root, [(100, "window down"), (104, "window down (again)"), (700, "window up"), (704, "window up (again)")])
    first = [(0, "ff00"), (101, "ff01"), (701, "ff00")]
    watch(root, "1A01:4100", first, 1500)
    watch(root, "1A01:4100", [(0, "ff00"), (109, "ff01"), (709, "ff00")], 1500, "watch-b.log")
    watch(root, "1A01:4100", first, 1500, "watch-copy.log")
    text = report(root, [STATE])
    assert "- 00 -> 01: 1 mark(s), 0 time(s)" in text and "stub_switch" not in section(text, "Proposed changes")
    # two marks 4 s apart with a flicker between them are one step too
    watch(root, "1A01:4100", [(0, "ff00"), (101, "ff01"), (102, "ff00"), (105, "ff01")], 1500)
    (root / "runs" / DAY / "watch-b.log").unlink()
    (root / "runs" / DAY / "watch-copy.log").unlink()
    assert "- 00 -> 01: 1 mark(s)" in report(root, [STATE])


def test_a_copied_log_does_not_change_what_is_proposed(root):
    marks(root, PRESSES)
    extra = [(700, "ff01"), (900, "ff00")]
    watch(root, "1A01:4100", SWITCHED + extra, 3000)
    row = section(report(root, [STATE]), "Proposed changes")
    assert "after 2 marks (1 with no mark near)" in row
    watch(root, "1A01:4100", SWITCHED + extra, 3000, "watch-copy.log")
    both = section(report(root, [STATE]), "Proposed changes")
    assert both.replace(", %s/watch-copy.log" % DAY, "") == row


def test_a_state_that_goes_back_within_the_same_mark_is_jitter_and_is_not_quoted(root):
    marks(root, [*PRESSES, (600, "bump")])
    watch(root, "1A01:4100", [*SWITCHED, (603, "ff01"), (609, "ff00")], 1500)
    text = report(root, [STATE])
    row = section(text, "Proposed changes")
    assert "00 -> 01 after 2 marks" in row and "back after 2" in row and "bump" not in row
    assert "1 also followed by the reverse: jitter." in text
    watch(root, "1A01:4100", [(0, "ff00")] + [(100 * i + k, "ff01" if k == 3 else "ff00") for i in range(1, 5) for k in (3, 9)], 1500)
    assert "stub_switch" not in section(report(root, [STATE]), "Proposed changes")


def test_a_large_expected_count_does_not_overflow():
    assert sources.at_least(400, 1e6) == 1 and sources.at_least(1, 0) == 0 and sources.at_least(0, 0) == 1
    assert 0 <= sources.at_least(400, 5) < 1e-9 and abs(sources.at_least(1, 1) - (1 - 1 / 2.718281828)) < 1e-6


def test_private_dids_never_appear_in_marked_steps(root):
    marks(root, PRESSES)
    sigs = [dict(STATE, id="hidden_a", module="1A01", did="281F"), dict(STATE, id="hidden_b", module="1011", did="FD50")]
    watch(root, "1A01:281F", [(t, v.replace("ff", "ab")) for t, v in SWITCHED], 1000)
    watch(root, "1011:FD50", [(t, v.replace("ff", "ab")) for t, v in SWITCHED], 1000, "watch-b.log")
    text = report(root, sigs)
    steps = section(text, "Marked steps")
    assert "Private, never read by crosscheck: 2." in steps and "hidden_" not in steps and " -> " not in steps
    assert "ab00" not in text and "ab01" not in text


# -- final review: on/off steps --------------------------------------------------
@pytest.mark.parametrize("text,want", [
    ("bat1: charge STOP 2 and heat ON (HA; 28 C, seats + wheel level3)", ("mixed", "")),
    ("watch C: heat OFF and HA resume, charge START 1", ("mixed", "")),
    ("charge STOP 1 (HA stop button); climate off", ("charge", "off")),
    ("climate OFF 1 (HA); charging stays on", ("climate", "off")),
    ("HA resume pressed; the car did not start", None),
    ("wallbox RESUME charging, but it didn't start", None),
    ("the wallbox did not stop charging", None),
    ("wallbox stop failed", None),
    ("HA climate ON (pass 2) failed", None),
    ("wallbox STOP had no effect", None),
    ("will press wallbox STOP next", None),
    ("later: wallbox STOP", None),
    ("Climate ON - will check at 60s", ("climate", "on")),
    ("HA climate ON again 00:26 (snapshot 2 had failed: name in use)", ("climate", "on")),
])
def test_what_counts_as_an_on_or_off_step(text, want):
    assert sources.action(text) == want


def test_a_window_with_another_step_in_it_counts_for_neither(root):
    def want(steps):
        return sources.Wanted({}, frozenset(), [], steps)

    seq = [(0.0, b"\x00\x01", ""), (110.0, b"\x00\x09", "")]
    run = sources.Runs([(0, 1000)])
    alone = sources._moves(LEVEL, seq, run, want([(100.0, "charge", "on")]))["steps"]
    assert alone == {("charge", "on", 60): {100.0: 8.0}, ("charge", "on", 180): {100.0: 8.0}}
    for other in (("climate", "on"), ("mixed", "")):
        got = sources._moves(LEVEL, seq, run, want([(100.0, "charge", "on"), (130.0, *other)]))["steps"]
        assert ("charge", "on", 60) not in got and ("charge", "on", 180) not in got and not any(k[0] == "mixed" for k in got)
    steps = sources.action_steps([(0, "charge STOP and heat ON"), (50, "charge STOP and heat ON")])
    assert steps == [(0, "mixed", ""), (50, "mixed", "")]


@pytest.mark.parametrize("text,auto", [
    ("interior lights: watch start, lights ON (roof switch)", False), ("plugged in, charging session start", False),
    ("passing truck (after matrix watch ended)", False), ("prompt step 2 round 1: Open the bonnet: now", False),
    ("prompt step 2: Hold the button: release", False), ("session start", True), ("start watch fast", True),
    ("unattended: end scan 1", True), ("prompt step 2: Open the bonnet: cut short", True),
    ("prompt step 2: Open the bonnet: changed before now", True),
])
def test_only_the_tools_own_marks_are_automatic(text, auto):
    assert sources.automatic(text) is auto


# -- final review: session log times ---------------------------------------------
def session_log(root, text, days=(DAY,)):
    (root / "local").mkdir(exist_ok=True)
    (root / "local" / "session-log.md").write_text(text)
    ms = sources.load_marks(str(root), list(days))
    return [(sources._stamp(t), x) for t, x in ms.steps], ms.log


def test_times_past_midnight_under_a_heading_and_written_offsets(root):
    got, st = session_log(root, "## 2025-03-15 evening\n- 23:59:00 one\n- 23:58:00 a late note\n- 00:05:00 two\n- 00:10:00+01:00 three\n"
                                "- 2025-03-15T10:00:00+0100 four\n- 2025-02-30 10:00:00 no such day\n", ["2025-03-15", DAY])
    assert got == [("2025-03-15, 09:00:00", "four"), ("2025-03-15, 23:10:00", "three"), ("2025-03-15, 23:58:00", "a late note"),
                   ("2025-03-15, 23:59:00", "one"), ("2025-03-16, 00:05:00", "two")]
    assert st["undated"] == 1


@pytest.mark.parametrize("heading", ["", "## 2025-03-30\n"])
def test_a_local_time_on_the_day_the_clocks_change(root, heading):
    day = "2025-03-30"
    put(root, "marks.jsonl", [{"t": day + "T00:50:00+00:00", "mark": "m1"}, {"t": day + "T03:00:00+01:00", "mark": "m2"}], day)
    lines = "- 02:30:00 by hand\n" if heading else "- 00:50:00 m1\n- 02:30:00 by hand\n- 03:00:00 m2\n"
    got, _ = session_log(root, heading + lines, [day])
    assert (day + ", 01:30:00", "by hand") in got and len(got) == 3


def test_a_clock_time_that_comes_twice_when_the_clocks_go_back(root):
    day = "2025-10-26"
    put(root, "marks.jsonl", [{"t": day + "T%s" % t, "mark": x} for t, x in (
        ("01:50:00+01:00", "m1"), ("01:10:00+00:00", "m2"), ("01:50:00+00:00", "m1"))], day)
    got, st = session_log(root, "- 01:50:00 m1\n- 01:10:00 m2\n- 01:20:00 by hand\n- 01:50:00 m1\n", [day])
    assert [x[-8:] for x, _ in got] == ["00:50:00", "01:10:00", "01:20:00", "01:50:00"] and st["added"] == 1


# -- final review: outside measures ------------------------------------------------
@pytest.mark.parametrize("spans,holds", [
    ([(2000, 2000)], 0),                  # one reading says nothing about 30 minutes
    ([(1000, 1000), (2000, 2000)], 0),    # 1000 s apart
    ([(100, 100), (1950, 1950)], 1),
    ([(0, 1900)], 1),                     # polled throughout
    ([(0, 1000)], 0),
])
def test_a_level_is_held_only_over_readings_that_cover_it(spans, holds):
    car = [sources.Span(a, b, "%06x" % 100) for a, b in spans]
    assert sources.match_outside(dict(CHECK, max_age=3600), car, [(0, 100), (4000, 105)])[1] == holds


def test_one_value_out_of_line_is_a_mismatch_and_a_lasting_drop_fails(root):
    hours = [(h, 100 + h) for h in range(24)]
    for odd in (50, 900):  # in the app and the car, so the pair itself agrees
        got = counter_verdict(root, hours[:9] + [(9, odd)] + hours[10:], hours[:9] + [(9, odd)] + hours[10:])
        assert "fell" not in got["why"] and got["falls"] == 0 and round(got["mismatch"] * 24) == 1
        got = counter_verdict(root, hours[:9] + [(9, odd)] + hours[10:], hours)
        assert "fell" not in got["why"] and round(got["mismatch"] * 24) == 1
    low = hours[:12] + [(h, 40 + h) for h in range(12, 24)]
    assert counter_verdict(root, low, low)["why"] == "FAILS (a counter that fell)"


def night(root):
    """A drive from 14 h after 10:00 on DAY past midnight UTC: the next day's folder holds only the app's values."""
    km = [(3600 * h, 100 + 10 * (h - 9)) for h in range(9, 18)]
    watch(root, "1601:DD01", [(t, "%06x" % v) for t, v in km], 3600 * 18)
    for day in (DAY, "2025-03-17"):
        put(root, "outside.jsonl", outside([(t + 60, v) for t, v in km if at(t).startswith(day)]), day)
    return dict(CHECK, max_age=60, bar=dict(CHECK["bar"], min_pairs=8, min_rises=8, min_holds=8, min_levels=8))


def test_a_drive_over_midnight_reaches_a_proposal_and_a_later_export_does_too(root):
    check = night(root)
    assert crosscheck.run_days(str(root)) == [DAY]
    row = section(report(root, [ODO], [check]), "Proposed changes")
    assert "meets bar: ready for owner review for C [odo]" in row and "on 2 day(s)" in row
    marks(root, [(0, "x")], day="2025-03-18")
    row = section(report(root, [ODO], [check], "2025-03-18"), "Proposed changes")
    assert "meets bar: ready for owner review for C, on earlier days only [odo]" in row
    assert "[odo]" not in section(report(root, [dict(ODO, confidence="C")], [check], "2025-03-18"), "Proposed changes")


def test_folders_without_a_run_are_not_run_days(root):
    for i, names in enumerate((["outside.jsonl", "crosscheck.md"], ["outside.jsonl", ".outside-abc"], ["crosscheck.md"], ["marks.jsonl"])):
        for name in names:
            put(root, name, [], "2025-03-0%d" % (i + 1))
    assert crosscheck.run_days(str(root)) == ["2025-03-04"]


def test_days_are_local_days(monkeypatch):
    monkeypatch.setenv("TZ", "XXX-3")
    time.tzset()
    try:
        assert sources.day_of(at_s(50000)) == "2025-03-17"  # 23:53 UTC is 02:53 there
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_check_with_no_pair_on_a_new_day_that_has_other_values_is_a_gap(root):
    watch(root, "1601:DD01", [(0, "000064")], 700, day="2025-03-15")
    put(root, "outside.jsonl", outside([(10 - 86400, 100)]), "2025-03-15")
    marks(root, [(0, "x")])
    text = "- odo: no pair with app.odometer on the new day(s), which have other outside values"
    assert text not in report(root, [ODO], [CHECK])
    put(root, "outside.jsonl", outside([(10, 50)], "app.battery_level", "%"))
    assert text in section(report(root, [ODO], [CHECK]), "Gaps")


def test_the_bar_of_an_equal_check_at_its_limits():
    check = {"kind": "equal", "bar": {"min_pairs": 1, "tolerance": 1, "min_rises": 2, "min_falls": 2, "min_levels": 4}}
    st = {"n": 100, "mismatch": 0.1, "rises": 2, "falls": 2, "holds": 0, "up_levels": 4, "down_levels": 4}
    assert crosscheck.passes(check, st) == (True, "meets")
    assert crosscheck.passes(check, dict(st, mismatch=0.11)) == (False, "FAILS (mismatch above 10%)")
    wide = dict(check, bar=dict(check["bar"], max_mismatch=0.2))
    assert crosscheck.passes(wide, dict(st, mismatch=0.2))[0] is True and crosscheck.passes(wide, dict(st, mismatch=0.21))[0] is False
    assert crosscheck.passes(check, dict(st, up_levels=3)) == (None, "too little movement (levels matched rising 3 of 4)")
    assert crosscheck.passes(check, dict(st, down_levels=3)) == (None, "too little movement (levels matched falling 3 of 4)")


def test_a_spoken_step_taken_back_does_not_count(root):
    a, b = "prompt step 1: Seat on", "prompt step 2: Press"
    marks(root, [(100, a + ": now"), (200, a + ": now"), (205, a + ": WENT WRONG, do not count"), (300, b + ": now"), (302, b + ": release"),
                 (302, b + ": the watch lost the car, do not count"), (400, b + ": now"), (402, b + ": release"), (500, "seat off")])
    kept = [(round(t - sources.load_marks(str(root), [DAY]).steps[0][0]), x) for t, x in sources.load_marks(str(root), [DAY]).steps]
    assert kept == [(0, a + ": now"), (300, b + ": now"), (302, b + ": release"), (400, "seat off")]


@pytest.mark.parametrize("n, wrong, verdict", [(8, 1, None), (8, 2, False), (11, 1, True)])
def test_one_mismatch_in_a_few_pairs_is_no_verdict(n, wrong, verdict):
    check = {"kind": "equal", "bar": {"min_pairs": 6, "tolerance": 1}}
    ok, why = crosscheck.passes(check, {"n": n, "mismatch": wrong / n, "falls": 0})
    assert ok is verdict and ("too few to judge" in why) is (verdict is None)


def test_since_leaves_earlier_outside_values_out_and_says_so(root):
    for day, km in (("2025-02-15", 500), (DAY, 100)):  # the earlier value is far off
        watch(root, "1601:DD01", [(0, "000064")], 700, day=day)
        put(root, "outside.jsonl", [{"t": at(10, day), "name": "app.odometer", "value": km, "unit": "km"}], day)
    text = report(root, [ODO], [dict(CHECK, since="2025-03")])
    assert "Left out (before since 2025-03): 2025-02-15." in text and "Largest differences" not in text
