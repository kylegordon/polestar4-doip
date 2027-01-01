"""`p4 census` (p4doip/census.py). Every value here is made up."""
import functools
import json
import random
import re

import pytest

from p4doip import census, decode, loader
from p4doip.census import Course, Field
from p4doip.cli import main
from test_relate import log, snap

DAY, NEXT = "2025-03-10", "2025-03-11"
SPEED, X, Y, Z = "1601:E36E", "1601:AAAA", "1601:BBBB", "1602:DDDD"
SIGS = [
    {"id": "vddm_speed", "module": "1601", "did": "E36E", "type": "u", "scale": 1 / 256, "confidence": "C"},
    {"id": "vehicle_speed", "module": "1631", "did": "D003", "type": "u", "confidence": "C"},
    {"id": "obd_speed_bscm", "module": "1701", "did": "F40D", "type": "u", "confidence": "C"},
    {"id": "charging_flag", "module": "1635", "did": "49EF", "values": {"00": "yes", "01": "no"}, "confidence": "C"},
    {"id": "selected_gear", "module": "1601", "did": "E4A9", "values": {"00": "P"}, "confidence": "C"},
    {"id": "climate_level_e39e", "module": "1601", "did": "E39E", "type": "u", "confidence": "C"},
    {"id": "front_climate_mode", "module": "1A11", "did": "4400", "values": {"00": "off"}, "confidence": "C"},
    {"id": "lamp", "module": "1601", "did": "CCCC", "values": {"00": "off", "01": "on"}, "confidence": "C"},
    {"id": "guess", "module": "1601", "did": "EEEE", "type": "u", "confidence": "P"},
]


@pytest.fixture
def run(root, capsys, monkeypatch):
    """Runs `p4 census` with the signals above; returns (what it printed, the report, {key: row of the table})."""
    monkeypatch.setattr(census, "_signals", lambda: SIGS)
    census._ref.cache_clear()

    def go(*argv):
        main(["census", *argv])
        out = capsys.readouterr().out
        lines = (root / "local" / "census.tsv").read_text().splitlines()
        rows = [dict(zip(lines[0].split("\t"), x.split("\t"))) for x in lines[1:]]
        return out, (root / "local" / "census.md").read_text(), {r["key"]: r for r in rows}
    yield go
    census._ref.cache_clear()


def walk(seed, n, top=20000):
    """A number that wanders, as a speed does."""
    rnd, x, out = random.Random(seed), top // 2, []
    for _ in range(n):
        x = min(top, max(0, x + rnd.randint(-900, 900)))
        out.append(x)
    return out


# -- the bytes and numbers of a reply ------------------------------------------
def test_the_bytes_that_move_are_counted_from_nought():
    assert census.moving(["0011aa", "0012aa", "0011bb"]) == [1, 2]
    assert census.moving(["00", "0001"]) == [1]     # missing in one reply: it moves
    assert census.moving(["00ff"]) == []


def test_a_run_of_moving_bytes_is_compared_whole_and_byte_by_byte():
    assert census.fields(["000010", "010110"]) == [Field(0, 2), Field(0, 1), Field(1, 1)]
    long = census.fields(["00" * 6, "01" * 6])
    assert [f for f in long if f.size == 2] == [Field(i, 2) for i in range(5)]
    assert [f for f in census.fields(["00" * 4, "01" * 4]) if f.size == 2] == [Field(i, 2) for i in range(3)]


def test_all_bits_set_beside_small_numbers_does_not_make_them_signed():
    assert not any(f.signed for f in census.fields(["0000", "0005", "ffff"]))


def test_a_number_that_crosses_nought_is_read_signed():
    f, = census.fields(["0003", "0009"])
    assert not f.signed
    whole = census.fields(["0003", "fffd"])[0]
    assert whole.signed and whole.of("fffd") == -3 and str(whole) == "bytes 0-1 signed"
    assert Field(1, 2).of("0001") is None


# -- constant, clock, counter --------------------------------------------------
def test_a_clock_runs_at_one_rate_in_every_log():
    ticking = [(float(t), 10 * t + 5) for t in range(0, 600, 7)]
    c = census.course(ticking, 2)
    assert c.steady and c.rate == pytest.approx(10)
    assert census.clock_rate([c, c]) == pytest.approx(10)
    assert census.clock_rate([c]) is None                                    # one log is not enough
    assert census.clock_rate([c, c._replace(rate=20.0)]) is None             # another rate
    assert census.clock_rate([c, c, Course(0, 9, 5, 1, True)]) is None       # it fell


def test_a_counter_that_rises_by_fits_and_starts_is_no_clock():
    got = [(float(t), x) for t, x in zip(range(0, 600, 60), (0, 1, 2, 3, 4, 40, 41, 42, 43, 44))]
    assert not census.course(got, 2).steady


@pytest.mark.parametrize("numbers, kind", [
    ([5] * 9, "constant"), ([1, 2, 1, 2, 1, 2, 1, 2, 1], "few states"), ([1, 1, 4, 5, 9, 9, 30, 31, 32], "counter"),
    ([1, 7, 4, 5, 9, 2, 30, 3, 12, 40, 6, 11, 19], "number")])
def test_the_class_of_a_did(root, run, numbers, kind):
    for i, x in enumerate(numbers):
        snap(root, i, {X: "%04x" % x})
    assert run()[2][X]["class"] == kind


def test_a_did_read_once_is_not_called_constant_and_one_polled_for_a_while_is(root, run):
    snap(root, 0, {X: "01"})
    log(root, "a", [{Y: "01", "1601:DD00": "%08x" % i} for i in range(100)])
    rows = run()[2]
    assert (rows[X]["class"], rows[Y]["class"]) == ("once", "constant")


def test_a_did_read_once_in_each_of_two_watches_of_one_file_was_read_twice(root, run):
    log(root, "a", [{X: "01"}, "new", {X: "01"}])
    assert run()[2][X]["class"] == "constant"


def test_a_counter_needs_dated_numbers(root, run):
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    for i, x in enumerate((9, 3, 7, 1, 5)):
        (d / ("snap-u%d.json" % i)).write_text('{"values": {"%s": "%02x"}}' % (X, x))
    rows = run()[2]
    assert rows[X]["values"] == "5" and rows[X]["class"] == "few states"


def test_replies_too_short_for_the_number_make_it_no_counter(root, run):
    for i, x in enumerate(("00", "0001", "0002", "00", "0003", "0004", "0005")):
        snap(root, i, {X: x})
    out, text, rows = run()
    assert rows[X]["class"] == "few states" and "byte 1 of 1 to 2" in text


def test_only_a_change_that_was_seen_counts_as_one(root, run):
    log(root, "a", [*[{X: "00", Y: "00"}] * 5, "new", *[{X: "01", Y: "00"}] * 5, "lost", *[{X: "02", Y: "00"}] * 5])
    log(root, "b", [*[{Y: "00"}] * 5, *[{Y: "01"}] * 5])
    rows = run()[2]
    assert (rows[X]["changes"], rows[X]["values"], rows[X]["tier"]) == ("0", "3", "4") and rows[Y]["changes"] == "1"


def test_a_counter_that_fell_between_two_days_is_none(root, run):
    log(root, "a", [{X: "%04x" % (100 + i), Y: "00"} for i in range(8)])
    log(root, "b", [{X: "%04x" % (50 + i), Y: "00"} for i in range(8)], day=NEXT)
    assert run()[2][X]["class"] == "number"


def test_a_clock_is_named_with_its_rate_and_compared_with_nothing(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{X: "%08x" % (7000 + 3 * i), SPEED: "%04x" % (20 * i)} for i in range(300)], day=day)
    row = run()[2][X]
    assert (row["class"], row["claim"], row["evidence"]) == ("clock", "clock", "runs at 3 a second")


# -- car states ----------------------------------------------------------------
def test_a_state_holds_between_two_readings_that_agree_and_not_across_a_gap():
    held = census._held([(0, 0, "yes"), (500, 500, "yes"), (5000, 5000, "yes"), (5030, 5030, "no")])
    assert held["yes"] == [(-60, 560), (4940, 5030)]
    assert held["no"] == [(5000, 5090)]          # when it changed between the two is not known: both hold


def test_a_state_ends_soon_after_its_last_reading_when_the_next_one_differs():
    assert census._held([(0, 0, "yes"), (500, 500, "no")]) == {"yes": [(-60, 60)], "no": [(440, 560)]}


def test_charging_and_moving_are_taken_out_of_parked():
    car = census.timeline([], [("gear", "yes", 0, 1000), ("charging", "yes", 200, 300), ("charging", "no", 300, 1000), ("speed", "5-30 km/h", 900, 1000)])
    assert car["charging"][0][1] == 300 and car["5-30 km/h"] == [(840, 1060)]
    assert not any(a < 300 and b > 200 or a < 1000 and b > 900 for a, b in car["parked"])
    assert any(a <= 500 <= b for a, b in car["parked"])


def test_what_a_set_of_readings_says_about_the_car(root, run):
    assert census._labels({"1635:49EF": "00", "1601:E4A9": "00", SPEED: "0300", "1601:DD0A": "01"}) == {"charging": "yes", "gear": "yes", "speed": "slow", "off": "yes"}
    assert census._labels({"1635:49EF": "01", "1601:E4A9": "03", SPEED: "0500", "1601:DD0A": "0d"}) == {"charging": "no", "gear": "no", "speed": "5-30 km/h", "off": "no"}
    assert list(census._labels({"1601:E39E": "0000", "1A11:4400": "01"}).values()) == ["no", "yes"]


def test_the_climate_readings_and_the_power_mode_make_states():
    on = census.timeline([], [(census.CLIMATE[0], "yes", 0, 100), (census.CLIMATE[1], "no", 0, 100), ("off", "yes", 1000, 1100)])
    assert on["climate"] == [(-60, 160)] and on["parked"] == [(940, 1160)]


def test_a_snapshot_soon_after_the_start_was_taken_while_waking(root, run):
    snap(root, 0, {"1601:E4AF": "%08x" % 1000, X: "01"})
    snap(root, 30, {"1601:E4AF": "%08x" % 19000, Y: "01"})
    rows = run()[2]
    assert rows[X]["read_in"] == "waking" and rows[Y]["read_in"] == ""


def test_a_mark_that_the_gateway_is_up_dates_a_wake(root, run):
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    (d / "marks.jsonl").write_text(json.dumps({"t": DAY + "T10:00:00+00:00", "mark": "test: gateway up"}) + "\n")
    snap(root, 1, {X: "01"})
    snap(root, 9, {Y: "01"})
    rows = run()[2]
    assert rows[X]["read_in"] == "waking" and rows[Y]["read_in"] == ""


def test_a_short_stop_is_not_parked():
    stop = [("speed", "5-30 km/h", 0, 100), ("speed", "still", 100, 200), ("speed", "5-30 km/h", 200, 300)]
    assert census.timeline([], stop)["parked"] == []


def test_starts_seen_from_several_units_are_one_wake_and_it_is_the_earliest():
    assert census.timeline([1035, 1000, 9000], [])["waking"] == [(1000, 1300), (9000, 9300)]


def test_a_snapshot_dates_a_start_only_where_nothing_better_does():
    assert census.timeline([1000], [], late=[1700, 9000, 9200])["waking"] == [(1000, 1300), (9000, 9300)]


def test_a_car_that_hardly_reads_nought_stands_still():
    assert census._band(1 / 256) == census._band(0) == "still" and census._band(3) == "slow"


def test_the_app_can_say_that_climate_was_on():
    assert census.timeline([], [], [(100, 1.0), (400, 0.0)])["climate"] == [(100, 400)]


def test_the_states_a_did_was_and_was_not_read_in(root, run):
    log(root, "drive", [{SPEED: "2800", X: "01"} for _ in range(30)])               # 40 km/h
    log(root, "park", [{"1601:E4A9": "00", Y: "01"} for _ in range(30)], day=NEXT)
    rows = run()[2]
    assert rows[X]["read_in"] == "30-60 km/h"
    assert rows[Y]["read_in"] == "parked"
    assert "parked" in rows[X]["not_known_in"].split(",") and "waking" in rows[X]["not_known_in"].split(",")


def test_waking_is_dated_from_the_time_since_the_start(root, run):
    log(root, "wake", [{"1601:E4AF": "%08x" % (10 * (20 + i)), X: "01"} for i in range(30)])
    log(root, "late", [{"1601:E4AF": "%08x" % (10 * (5000 + i)), Y: "01"} for i in range(30)], day=NEXT)
    rows = run()[2]
    assert rows[X]["read_in"] == "waking" and "waking" not in rows[Y]["read_in"]


# -- what it follows -----------------------------------------------------------
def test_a_did_that_follows_a_confirmed_signal_is_found_and_ranked_first(root, run):
    for seed, day in ((1, DAY), (2, NEXT)):
        speed, own = walk(seed, 900), walk(seed + 50, 900)
        log(root, "a", [{SPEED: "%04x" % s, X: "aa%04x" % (s // 2 + 7), Y: "%04x" % o} for s, o in zip(speed, own)], day=day)
    out, text, rows = run()
    assert (rows[X]["claim"], rows[X]["signal"], rows[X]["tier"]) == ("level", "vddm_speed@1601", "1")
    assert rows[X]["evidence"].startswith("bytes 1-2: r 1.00 inside 2 logs")
    assert rows[Y]["claim"] in ("", "trend") and rows[Y]["tier"] == "3" and rows[Y]["compared"] == "1"
    assert text.index("`%s`" % X) < text.index("`%s`" % Y)
    assert "-> local/census.md and local/census.tsv" in out


def test_a_did_that_lags_the_signal_by_a_minute_is_no_match_in_long_logs_either(root, run):
    for seed, day in ((1, DAY), (2, NEXT)):
        speed = walk(seed, 7 * 60 + 1)
        log(root, "a", [{SPEED: "%04x" % s, X: "%04x" % x} for s, x in zip(speed[1:], speed)], day=day, every=60, per_pass=24)
    rows = run()[2]
    assert rows[X]["claim"] == "trend", rows[X]["evidence"]


def test_one_that_was_read_beside_nothing_is_not_said_to_follow_nothing(root, run):
    log(root, "a", [{X: "%04x" % x} for x in walk(3, 200)])
    out, text, rows = run()
    assert rows[X]["compared"] == "0" and "compared with 0 Confirmed signal(s)" in text


def test_logs_in_which_the_signal_changed_alone_count_against_a_switch(root, run):
    for n in range(8):
        lamp = [i // 37 % 2 for i in range(400)]
        log(root, "a%d" % n, [{"1601:CCCC": "%02x" % x, X: "%02x" % (0x40 + x if n < 2 else 0x40), SPEED: "0000"} for x in lamp], day="2025-03-%02d" % (10 + n))
    assert run()[2][X]["tier"] == "2"


def test_logs_in_which_it_changes_all_the_time_count_against_a_switch(root, run):
    for n in range(6):
        lamp = [i // 60 % 2 for i in range(400)]
        log(root, "a%d" % n, [{"1601:CCCC": "%02x" % x, X: "%02x" % (x if n < 2 else i % 7), SPEED: "0000"} for i, x in enumerate(lamp)], day="2025-03-%02d" % (10 + n))
    assert run()[2][X]["claim"] != "switch"


def test_a_provisional_signal_is_no_reference(root, run):
    for seed, day in ((1, DAY), (2, NEXT)):
        log(root, "a", [{"1601:EEEE": "%04x" % s, X: "%04x" % s} for s in walk(seed, 600)], day=day)
    rows = run()[2]
    assert rows["1601:EEEE"]["group"] == "catalogued" and rows[X]["claim"] == ""


def test_two_that_only_drift_the_same_way_are_a_trend_and_no_match(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{SPEED: "%04x" % (30 * i), X: "%04x" % (20 * i + 400 * (i // 40 % 2))} for i in range(900)], day=day)
    row = run()[2][X]
    assert row["claim"] == "trend" and row["tier"] == "3"


def level(r, logs, *shifts, weight=100, alone=0):
    return census.level_claim([100, 100 * r, logs, alone, *(x for moved, together in shifts for x in (weight * moved, weight * together, weight))], "s", Field(0, 1))


def test_level_claim_holds_the_signal_against_itself_shifted():
    good = [(.5, .94), (.5, .94), (.1, .9), (.1, .9)]
    got = level(.95, 3, *good)
    assert got.claim.kind == "level" and got.tried and not got.chance
    assert got.claim.text.endswith("shifted 60 s 0.50 and 0.50, 300 s 0.10 and 0.10")
    assert level(.95, 3, (.94, .95), (.94, .95), (.9, .92), (.9, .92)).claim.kind == "trend"
    assert level(.95, 3, *good[:2], (.6, .7), good[3]).claim.kind == "trend"     # one shift is no worse than none over the same moments
    got = level(.2, 3, (.2, .2), (.2, .2), (.95, .2), (.2, .2))
    assert got.claim is None and got.chance                          # the shifted one passes: counted as found by chance
    assert level(.95, 1, *good) is None                              # one log: not compared
    assert census.level_claim([19, 18, 3, 0, *[9, 18, 19] * 4], "s", Field(0, 1)) is None      # too few changes


def test_a_shift_the_logs_are_too_short_for_is_named_and_the_short_one_is_needed():
    f, short = Field(0, 1), [50, 90, 100] * 2
    got = census.level_claim([100, 95, 3, 0, *short, *[0] * 6], "s", f)
    assert got.claim.kind == "level" and not got.tried and got.claim.text.endswith("300 s not tested (logs too short or passes too slow)")
    assert census.level_claim([100, 95, 3, 0, *[0] * 6, *short], "s", f).claim.kind == "trend"


def test_logs_in_which_only_one_of_the_two_moved_speak_against_a_match():
    good = [(.5, .94), (.5, .94), (.1, .9), (.1, .9)]
    got = level(.95, 3, *good, alone=2)
    assert got.claim.kind == "level" and got.claim.text.endswith("in 2 more logs only one of the two moved")
    assert level(.95, 3, *good, alone=4).claim.kind == "trend"
    shifted = [(.4, .5), (.4, .5), (.9, .5), (.4, .5)]                 # the same rule for the shifted one
    assert level(.5, 3, *shifted).chance and not level(.5, 3, *shifted, alone=9).chance


def product(a, b):
    return sum(x * y for x, y in zip(a.ranks, b.ranks))


def test_shifted_r_reads_the_other_one_later_and_the_two_together_over_the_same_moments():
    xs = [float(x) for x in walk(5, 300)]
    a, ahead = census.vector(xs[:-10]), census.vector(xs[10:])       # ahead[i] = xs[i + 10]
    assert census.shifted_r(a, ahead, -10, product(a, ahead))[0] > 0.99 > census.shifted_r(a, ahead, 10, product(a, ahead))[0]
    a, b = census.vector(xs), census.vector([-x for x in xs])
    assert census.shifted_r(a, b, 40, product(a, b))[1] == pytest.approx(-1)


def test_a_common_drift_is_as_good_shifted_as_not():
    a, b = census.vector([float(x) for x in range(300)]), census.vector([3.0 * x for x in range(300)])
    assert census.shifted_r(a, b, 100, product(a, b)) == (pytest.approx(1), pytest.approx(1))


def test_a_match_with_the_shifted_signal_only_is_counted_as_found_by_chance(root, run):
    for seed, day in ((1, DAY), (2, NEXT)):
        speed = walk(seed, 1500)
        log(root, "a", [{SPEED: "%04x" % s, X: "%04x" % x} for s, x in zip(speed[300:], speed)], day=day)
    text = run()[1]
    assert re.search(r"\. 0 level matches .* in its place [123] do, of 3 comparisons", text), text[:1500]      # the number and its two bytes


def test_what_stands_still_or_is_mostly_unknown_is_not_compared():
    assert census.vector([1.0] * 50) is None
    assert census.vector([None] * 20 + [float(x) for x in range(30)]) is None
    assert census.vector([float(x) for x in range(30)]).changes == 29


def test_a_switch_that_changes_with_a_signal_is_found(root, run):
    for day in (DAY, NEXT):
        lamp = [i // 37 % 2 for i in range(400)]
        log(root, "a", [{"1601:CCCC": "%02x" % x, X: "%02x" % (0x40 + x), Y: "%02x" % (i // 53 % 3)} for i, x in enumerate(lamp)], day=day)
    rows = run()[2]
    assert rows[X]["signal"] == "lamp@1601" and rows[X]["claim"] in ("level", "switch") and rows[X]["tier"] == "1"
    assert rows[Y]["tier"] == "2"


def test_two_that_change_in_every_pass_of_a_slow_watch_are_no_match():
    assert census.switch_claim([40, 38.0, 40, 40, 5], "s") is None
    assert census.switch_claim([40, 2.0, 40, 40, 5], "s").strength == 1
    assert census.switch_claim([3, 0.01, 3, 3, 3], "s") is None              # too few
    assert census.switch_claim([10, 0.1, 10, 40, 5], "s") is None            # most of its changes come alone
    assert census.switch_claim([10, 0.1, 10, 10, 1], "s") is None            # one log
    assert census.switch_claim([10, 4.0, 10, 10, 3], "s") is None            # twice as many as expected, but so few that chance does it


def test_a_slow_watch_in_which_everything_moves_every_pass_gives_no_switch(root, run):
    for day in (DAY, NEXT):
        log(root, "a", [{"1601:CCCC": "%02x" % (i % 2), X: "%02x" % (i % 3)} for i in range(15)], day=day, every=60, per_pass=1440)
    assert run()[2][X]["claim"] == ""


def test_a_copy_seen_only_in_snapshots_is_found(root, run):
    values = [500, 900, 200, 1500, 700, 1800, 100, 1100, 300, 1700, 600, 1300, 400, 1600]
    for i, x in enumerate(values):
        snap(root, i, {SPEED: "%04x" % x, X: "%04x" % (x + 3), Y: "%04x" % (i * i)})
    rows = run()[2]
    assert (rows[X]["claim"], rows[X]["signal"]) == ("snapshots", "vddm_speed@1601")
    assert rows[Y]["class"] == "counter" and rows[Y]["claim"] != "snapshots"


def test_a_snapshot_match_whose_steps_do_not_match_is_a_trend():
    rising = [(float(i), float(i + (i % 3))) for i in range(30)]
    assert census.snapshot_claim(rising, "s", Field(0, 1)).claim.kind == "trend"
    assert census.snapshot_claim(rising[:5], "s", Field(0, 1)) is None
    smooth = [(float(i * i), float(i * i)) for i in range(20)]                                 # as good with the steps shifted
    opposed = [(10.0 * i + d, 10.0 * i - d) for i, d in enumerate([0, 3, 1, 4, 0, 2, 4, 1, 3, 0, 4, 2, 0, 3, 1, 4])]
    seldom = [(float(x), float(x)) for x in [1, 1, 1, 9, 9, 9, 30, 30, 30, 70, 70, 75, 75, 200, 200]]    # five steps
    for ab in (smooth, opposed, seldom):
        assert census.snapshot_claim(ab, "s", Field(0, 1)).claim.kind == "trend"


# -- groups, privacy, output ---------------------------------------------------
def test_what_is_left_out_of_the_ranking(root, run):
    for i in range(3):
        snap(root, i, {SPEED: "%04x" % i, "1601:DD00": "%08x" % i, "1601:F1AA": "%04x" % i, "1601:F1F3": "%02x" % i, "1601:EDC1": "%02x" % i, "1691:AAAA": "%02x" % i, "1691:9999": "%02x" % i, X: "%02x" % i})
    rows = run()[2]
    assert {k: r["group"] for k, r in rows.items()} == {
        SPEED: "catalogued", "1601:DD00": "housekeeping", "1601:F1AA": "housekeeping", "1601:F1F3": "open", "1601:EDC1": "open", "1691:AAAA": "second address", "1691:9999": "open", X: "open"}
    assert {k for k, r in rows.items() if r["tier"] == ""} == {SPEED, "1691:AAAA"}


def test_what_follows_only_the_time_comes_last_in_its_step():
    def row(key, kind, ref, strength):
        return census.Row(key, "open", "number", census.Stat(), 1, [0], [census.Claim(kind, ref, strength, "")], 1, 1, 1)
    assert census.rank(row(X, "level", "s", .81)) < census.rank(row(Y, "snapshots", "clock", 1)) and census.rank(row(X, "trend", "s", 1)) is not None
    assert census.references([{"id": "many", "module": "1601", "did": "AAAA", "confidence": "C", "repeat": {"count": 2}}]) == []


def test_a_second_address_that_saw_a_change_the_first_did_not_stays_in(root, run):
    snap(root, 0, {X: "01"})
    log(root, "a", [{"1691:AAAA": "%02x" % (i // 9 % 2)} for i in range(90)])
    rows = run()[2]
    assert rows["1691:AAAA"]["group"] == "open" and rows["1691:AAAA"]["tier"] == "2"


@pytest.mark.parametrize("first, second, group", [("00", ["00"] * 3, "second address"), ("07", ["00"] * 3, "open"), ("00", ["00", "01", "02"], "open")])
def test_a_second_address_that_reads_otherwise_stays_in(root, run, first, second, group):
    for i, v in enumerate(second):
        snap(root, i, {X: first, "1691:AAAA": v})
    assert run()[2]["1691:AAAA"]["group"] == group


def test_all_the_signals_that_match_are_named(root, run):
    for seed, day in ((1, DAY), (2, NEXT)):
        log(root, "a", [{SPEED: "%04x" % s, "1631:D003": "%04x" % s, X: "%04x" % s} for s in walk(seed, 600)], day=day)
    out, text, rows = run()
    assert {rows[X]["signal"], rows[X]["others"]} == {"vddm_speed@1601", "vehicle_speed@1631"}
    assert "1 other signal(s) match the same way" in text and "compared with 2 Confirmed signal(s)" in text


def test_a_shift_that_a_slow_watch_cannot_make_is_not_claimed(root, run):
    for seed, day in ((1, DAY), (2, NEXT)):
        log(root, "a", [{SPEED: "%04x" % s, X: "%04x" % s} for s in walk(seed, 60)], day=day, every=150, per_pass=3600)
    row = run()[2][X]
    assert row["claim"] == "trend" and "60 s not tested" in row["evidence"]


def test_an_identifier_is_counted_and_not_shown(root, run):
    serial = "ABCDE1234567890XY".encode().hex()
    for i in range(3):
        snap(root, i, {X: serial[:-2] + "%02x" % (0x41 + i), Y: "%02x" % i})
    out, text, rows = run()
    assert rows[X]["group"] == "identifier"
    table = (root / "local" / "census.tsv").read_text()
    for shown in (out, text, table):
        assert serial[:16] not in shown and "ABCDE" not in shown


def test_an_identifier_seen_in_one_reply_only_hides_the_did(root, run):
    serial = "ABCDE1234567890XY".encode().hex()
    for i in range(3):
        snap(root, i, {X: "00" * 17 if i < 2 else serial})
    text, rows = run()[1:]
    assert rows[X]["group"] == "identifier" and serial[:16] not in text


def test_a_did_that_needs_care_is_marked(root, run):
    for i in range(3):
        snap(root, i, {"1251:D904": "%02x" % i})
    assert "`1251:D904` caution" in run()[1]


def test_a_private_did_is_in_neither_file(root, run):
    from p4doip.privacy import MASKED_DIDS
    did = "1601:%04X" % sorted(d for d in MASKED_DIDS if isinstance(d, int))[0]
    snap(root, 0, {did: "4a4b4c4d4e4f5051", X: "01"})
    out, text, rows = run()
    assert did not in rows and did not in text and "4a4b4c4d4e4f5051" not in text + out


def test_the_states_missing_are_counted_per_module(root, run):
    log(root, "drive", [{SPEED: "2800", X: "01", Z: "%02x" % (i % 2)} for i in range(30)])
    text = run()[1]
    line = next(x for x in text.splitlines() if x.startswith("| `1602`"))
    cells = [c.strip() for c in line.strip("|").split("|")]
    assert cells[1:3] == ["1", "0"]
    assert dict(zip(census.STATES, cells[3:]))["30-60 km/h"] == "-" and dict(zip(census.STATES, cells[3:]))["parked"] == "1"


def test_a_blocked_did_is_marked(root, run):
    for i in range(3):
        snap(root, i, {"1301:EE13": "%02x" % i})
    assert "`1301:EE13` never read" in run()[1]


def test_days_can_be_chosen_and_the_file_named(root, run, capsys):
    log(root, "a", [{X: "01"}] * 5)
    log(root, "b", [{Y: "01"}] * 5, day=NEXT)
    assert set(run("--date", DAY)[2]) == {X}
    assert set(run("--since", NEXT)[2]) == {Y}
    main(["census", "--out", "local/sub/x.md", "--top", "1"])
    assert (root / "local" / "sub" / "x.md").exists() and (root / "local" / "sub" / "x.tsv").exists()


def test_nothing_read_leaves_the_old_report_alone(root, run):
    (root / "local").mkdir()
    (root / "local" / "census.md").write_text("old")
    with pytest.raises(SystemExit, match="nothing read"):
        main(["census"])
    assert (root / "local" / "census.md").read_text() == "old"


@pytest.mark.parametrize("argv", [["--out", "local/x.tsv"], ["--top", "0"], ["--top", "-1"]])
def test_an_option_that_cannot_work_is_refused(root, run, argv):
    snap(root, 0, {X: "01"})
    with pytest.raises(SystemExit, match="--(out|top)"):
        main(["census", *argv])
    assert not (root / "local" / "x.tsv").exists()


def test_input_that_could_not_be_used_is_in_the_report(root, run):
    snap(root, 0, {X: "01"})
    (root / "runs" / DAY / "snap-bad.json").write_text("{")
    out, text, _ = run()
    assert "- Input: %s/snap-bad.json: not read" % DAY in text and "snap-bad.json" in out
    (root / "runs" / DAY / "snap-undated.json").write_text(json.dumps({"values": {X: "01"}}))
    (root / "runs" / DAY / "marks.jsonl").write_text("{\n")
    (root / "runs" / DAY / "outside.jsonl").write_text("{\n")
    text = run()[1]
    for note in ("1 snapshot(s) without a usable time", "1 line(s) of marks.jsonl", "1 line(s) of outside.jsonl"):
        assert "- Input: " + note in text


def test_hours_are_those_the_watches_polled(root, run):
    log(root, "a", [{SPEED: "2800", X: "%04x" % i} for i in range(361)])           # 6 minutes at 40 km/h
    log(root, "b", [{X: "%04x" % i} for i in range(361)], day=NEXT)
    (root / "runs" / DAY / "outside.jsonl").write_text("".join(json.dumps({"t": "2025-03-0%dT0%d:00:00+00:00" % (d, h), "name": "app.climate", "value": v, "unit": "state"}) + "\n"
                                                               for d in (1, 2) for h, v in ((1, 1), (9, 0))))
    text = run()[1]
    assert "polled: 0.2, of them waking 0.0, parked 0.0, charging 0.0, climate 0.0, 5-30 km/h 0.0, 30-60 km/h 0.1" in text and "0.1 in no state that is known" in text


def test_a_run_of_next_to_nothing_says_so(root, run):
    snap(root, 0, {X: "01"})
    text = run()[1]
    assert "0 level matches" in text and "are compared: 1 once." in text


def test_several_processes_give_the_same_as_one(root, run, monkeypatch):
    for n in range(6):
        speed = walk(n, 300)
        log(root, "a%d" % n, [{SPEED: "%04x" % s, X: "%04x" % (s + 1), Y: "%02x" % (i // 31 % 2)} for i, s in enumerate(speed)], day="2025-03-%02d" % (10 + n))
    # the workers would read the real catalogue: with it in this process too the two can be compared
    monkeypatch.setattr(census, "_signals", functools.lru_cache(1)(decode.load))
    census._ref.cache_clear()
    one = run()[1:]
    used = []
    pool = loader.ProcessPoolExecutor
    monkeypatch.setattr(loader, "ProcessPoolExecutor", lambda *a, **k: used.append(1) or pool(*a, **k))
    monkeypatch.setattr(loader, "POOL_FROM", 1)
    assert run()[1:] == one and used and one[1][X]["signal"].startswith("vddm_speed")


def test_a_number_past_the_24th_is_compared(root, run):
    for seed, day in ((1, DAY), (2, NEXT)):
        rnd = random.Random(seed + 100)
        log(root, "a", [{SPEED: "%04x" % s, X: "".join("%02x00" % rnd.randrange(256) for _ in range(30)) + "%04x" % s} for s in walk(seed, 900)], day=day)
    rows = run()[2]
    assert (rows[X]["claim"], rows[X]["signal"]) == ("level", "vddm_speed@1601")
    assert rows[X]["evidence"].startswith("bytes 60-61")


def test_a_word_at_an_odd_place_is_compared(root, run):
    for seed, day in ((1, DAY), (2, NEXT)):
        rnd = random.Random(seed + 100)
        noise = lambda n: "".join("%02x" % rnd.randrange(256) for _ in range(n))      # noqa: E731
        log(root, "a", [{SPEED: "%04x" % s, X: noise(3) + "%04x" % (s + 215) + noise(2)} for s in walk(seed, 900)], day=day)
    row = run()[2][X]
    assert row["claim"] == "level" and row["evidence"].startswith("bytes 3-4")


@pytest.fixture
def part(monkeypatch, run):
    """The signals above and some that name only a part of 1602:DDDD and 1602:EEEE."""
    extra = [{"id": "first", "module": "1602", "did": "DDDD", "offset": 0, "len": 1, "type": "u", "confidence": "C"},
             {"id": "flag", "module": "1602", "did": "EEEE", "bits": {"01": "on"}, "confidence": "C"}]
    monkeypatch.setattr(census, "_signals", lambda: SIGS + extra)
    return run


def test_the_bytes_that_a_signal_leaves_out_are_compared(root, part):
    for seed, day in ((1, DAY), (2, NEXT)):
        rnd = random.Random(seed)
        log(root, "a", [{SPEED: "%04x" % s, Z: "%02x" % rnd.randrange(256) + "00" * 69 + "%04x" % (s + 9)} for s in walk(seed, 900)], day=day)
    out, text, rows = part()
    row = rows[Z]
    assert (row["group"], row["claim"], row["signal"], row["tier"], row["moving"]) == ("part", "level", "vddm_speed@1601", "1", "70,71")
    assert row["evidence"].startswith("bytes 70-71: r 1.00 inside 2 logs")
    assert "1 of which a signal leaves bytes out" in text and "`1602:DDDD` the bytes beside a catalogued signal" in text


def test_only_what_the_bytes_without_a_signal_do_counts_for_them(root, part):
    log(root, "a", [{Z: "%02x%02x" % (i % 50, i // 100)} for i in range(300)])
    snap(root, 0, {Z: "3302"})
    row = part()[2][Z]
    assert (row["group"], row["class"], row["values"], row["changes"], row["moving"]) == ("part", "few states", "3", "2", "1")


def test_the_other_bits_of_a_flag_byte_are_left_out_by_its_signal(root, part):
    for i, x in enumerate((0x01, 0x80, 0x81, 0x00)):
        snap(root, i, {"1602:EEEE": "%02x" % x})
    row = part()[2]["1602:EEEE"]
    assert (row["group"], row["values"]) == ("part", "2")


@pytest.mark.parametrize("replies", [["0500", "0600"], ["05ffff", "06ffff"], ["05", "06"]])
def test_padding_beside_a_signal_is_nothing_left_out(root, part, replies):
    for i, v in enumerate(replies):
        snap(root, i, {Z: v})
    row = part()[2][Z]
    assert (row["group"], row["tier"]) == ("catalogued", "")


def test_a_counter_and_a_clock_beside_a_signal_are_told_by_their_own_bytes(root, part):
    for k, day in enumerate((DAY, NEXT)):
        log(root, "a", [{Z: "%02x%08x" % (i * 37 % 256, 7000 + 90000 * k + 3 * i), SPEED: "%04x" % (20 * i)} for i in range(300)], day=day)
    row = part()[2][Z]
    assert (row["class"], row["evidence"]) == ("clock", "runs at 3 a second")


def test_clocks_logs_and_identifiers_are_compared_and_no_value_of_an_identifier_is_shown(root, run):
    serial = "ABCDE1234567890XY".encode().hex()
    for seed, day in ((1, DAY), (2, NEXT)):
        log(root, "a", [{SPEED: "%04x" % s, "1601:F1AA": "%04x" % (s + 5), X: serial + "%04x" % s, Y: serial + "%02x" % (i // 50 % 2)}
                        for i, s in enumerate(walk(seed, 900))], day=day)
    out, text, rows = run()
    for key, group in (("1601:F1AA", "housekeeping"), (X, "identifier")):
        assert (rows[key]["group"], rows[key]["signal"], rows[key]["tier"]) == (group, "vddm_speed@1601", "1")
    assert (rows[Y]["class"], rows[Y]["tier"]) == ("few states", "2")
    assert serial[:12] not in out + text + (root / "local" / "census.tsv").read_text()


def test_a_number_without_enough_data_is_not_called_compared(root, run):
    for k, (seed, day) in enumerate(((1, DAY), (2, NEXT))):      # byte 2 differs between the days only
        log(root, "a", [{SPEED: "%04x" % s, X: "%04x%02x" % (s, k)} for s in walk(seed, 900)], day=day)
    row = run()[2][X]
    assert int(row["compared"]) and 0 < int(row["judged"]) < int(row["numbers"])


def test_what_the_signals_of_a_did_name_bit_by_bit():
    def named(size, **sig):
        return decode.covered([{"id": "a", "module": "1602", "did": "DDDD", **sig}], size).hex()
    assert named(2, offset=0, len=2, bits={"0001": "on"}) == "0001"
    assert named(2, offset=0, len=2, bits={"0001": "on"}, endian="little") == "0100"
    assert named(2, offset=1, len=2) == "0000"                            # the reply is too short for it
    assert named(6, offset=0, repeat={"count": 2, "len": 2}) == "ffffffff0000"
    assert named(3, offset=1) == "00ffff"


def test_a_bit_that_no_signal_names_is_not_taken_for_padding():
    rest = decode.Rest([{"id": "a", "module": "1602", "did": "DDDD", "offset": 0, "len": 1, "bits": {"df": "on"}}])
    assert rest.left(Z, ["20", "21"]) == [0] and rest.left(Z, ["00", "01"]) == []
    assert rest.left(Z, ["0020", "0120"]) == []                            # a byte of its own: a space


def test_a_part_did_is_no_switch_by_the_bytes_its_signal_names(root, part):
    """Byte 0, the catalogued one, goes with the lamp; byte 1 changes at other times."""
    for day in (DAY, NEXT):
        log(root, "a", [{"1601:CCCC": "%02x" % (i // 20 % 2), Z: "%02x%02x" % (i // 20 % 2, (i + 9) // 31 % 2)} for i in range(400)], day=day, every=2)
    row = part()[2][Z]
    assert row["group"] == "part" and row["claim"] != "switch"


def test_packed_digits_of_a_part_number_are_not_shown(root, run):
    for i in range(6):
        snap(root, i, {"1601:F1A0": ("12345678", "12345679")[i % 2]})
    _, report, rows = run()
    assert rows["1601:F1A0"]["group"] in ("housekeeping", "identifier") and "1234567" not in report


def test_packed_digits_are_not_shown_when_the_signal_beside_them_varies(root, part):
    for i, v in enumerate(["a%d00000000" % i for i in range(6)] + ["a01234567f"]):
        snap(root, i, {Z: v})
    assert "1234567" not in part()[1]


def test_packed_digits_beside_a_signal_are_not_shown_in_part(root, part):
    for i in range(6):
        snap(root, i, {Z: ("12345678", "12345679")[i % 2]})
    _, report, rows = part()
    assert rows[Z]["group"] == "part" and "345678" not in report and "values not shown" in report
