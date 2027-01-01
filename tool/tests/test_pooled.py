"""The pooled comparison of `p4 census` (p4doip/pooled.py). Every value here is made up."""
import random

import pytest

from p4doip import census, decode, pooled
from p4doip.pooled import Log, Series
from test_census import SPEED, X, run, walk  # noqa: F401
from test_relate import log, snap

DAYS = ["2025-03-%02d" % i for i in range(10, 16)]


def series(pair, logs=18, rows=8, days=6, seed=5):
    """pair(rnd, log) -> a function of the row that gives (x, y)."""
    rnd = random.Random(seed)
    xs, ys = [], []
    for n in range(logs):
        of = pair(rnd, n)
        for i in range(rows):
            x, y = of(i)
            xs.append(x)
            ys.append(y)
    return Series(xs, ys, list(range(0, logs * rows + 1, rows)), [DAYS[n % days] for n in range(logs)])


def follows(rnd, n):
    def of(i):
        y = rnd.randrange(1000)
        return y * 3 + rnd.randrange(60), y
    return of


def test_a_number_that_follows_in_many_short_logs_matches():
    s = series(follows)
    assert pooled.enough(s)
    r, text = pooled.judge(s, "seed")
    assert r > 0.95 and "over 144 pairs of 18 logs on 6 days together" in text and "the same way in 18 of 18 single logs" in text
    assert pooled.judge(s, "seed") == (r, text)                                                      # the draws are the same every time
    assert pooled.judge(s._replace(ys=[-y for y in s.ys]), "seed")[0] == pytest.approx(-r)


def test_logs_of_three_passes_are_judged_and_can_match():
    s = series(follows, logs=40, rows=3)
    assert pooled.enough(s) and "the same way in 40 of 40 single logs" in pooled.judge(s, "seed")[1]


def test_a_level_that_differs_only_from_log_to_log_is_no_match():
    def level(rnd, n):
        return lambda i: (n * 1000 + rnd.randrange(300), n * 50 + rnd.randrange(15))
    s = series(level)
    assert pooled.relate.rank_r(s.xs, s.ys) > 0.95 and pooled.judge(s, "seed") is None


def test_two_that_warm_up_in_every_log_are_no_match():
    def warm(rnd, n):
        return lambda i: (i * 100 + rnd.randrange(60), i * 7 + rnd.randrange(5))
    s = series(warm)
    assert pooled.relate.rank_r(s.xs, s.ys) > 0.9 and pooled.judge(s, "seed") is None


def test_a_match_on_every_other_day_alone_is_no_match():
    def half(rnd, n):
        of = follows(rnd, n)
        return of if DAYS.index(DAYS[n % 6]) % 2 else lambda i: (rnd.randrange(3000), of(i)[1])
    assert pooled.judge(series(half), "seed") is None


def test_logs_that_go_the_other_way_are_no_match():
    """Three logs in four follow over a wide range; the rest, over a narrow one, run against it."""
    def mixed(rnd, n):
        of = follows(rnd, n)
        if n % 4:
            return of

        def against(i):
            y = 480 + rnd.randrange(40)
            return 3000 - y * 3, y
        return against
    s = series(mixed, logs=24)
    assert pooled.relate.rank_r(s.xs, s.ys) > pooled.R_MIN and pooled.judge(s, "seed") is None


def test_steps_that_agree_do_not_save_a_match_that_survives_the_turning():
    """Inside a log the two agree, but nearly all of the correlation is the level of each log, and turning leaves that."""
    def both(rnd, n):
        def of(i):
            e = rnd.randrange(15)
            return n * 1000 + e * 20 + rnd.randrange(600), n * 50 + e
        return of
    s = series(both)
    assert pooled.relate.rank_r(s.xs, s.ys) > 0.95 and pooled.judge(s, "seed") is None


def test_a_narrow_half_that_does_not_agree_is_no_match_though_the_whole_does():
    def half(rnd, n):
        of = follows(rnd, n)
        return of if n % 2 else lambda i: (1485 + rnd.randrange(30), 495 + rnd.randrange(10))
    s = series(half)
    assert pooled.relate.rank_r(s.xs, s.ys) > pooled.R_MIN and pooled.judge(s, "seed") is None


def test_steps_that_agree_as_well_one_place_on_are_no_match():
    def faster(rnd, n):
        return lambda i: (10 * i * i + rnd.randrange(5), i * i)
    assert pooled.judge(series(faster), "seed") is None


def test_the_control_counts_what_matches_the_reference_turned_by_half():
    logs = []
    for x in made(lambda y: "%04x" % y):
        ys = [b for _, b in x.pairs]
        logs.append(Log(x.day, [(ys[(i + 4) % 8], b) for i, b in enumerate(ys)]))
    got = compared(logs, [at(0)])
    assert got.found == [] and got.by_chance == 1


def test_only_what_single_logs_could_judge_and_hold_against_a_shift_is_settled():
    sums = [0.0] * 12
    sums[0], sums[2] = census.CHANGES, census.LOGS
    assert not census.settled(sums)
    sums[6] = sums[9] = sums[0]
    assert census.settled(sums)
    sums[2] = census.LOGS - 1
    assert not census.settled(sums)


def test_the_noise_of_a_whole_search_gives_nothing():
    def noise(rnd, n):
        a, b = walk(rnd.random(), 8), walk(rnd.random(), 8)
        return lambda i: (a[i], b[i])
    assert [pooled.judge(series(noise, seed=i), str(i)) for i in range(150)] == [None] * 150


@pytest.mark.parametrize("change, ok", [({}, True), ({"logs": 5}, False), ({"rows": 3}, False), ({"days": 1}, False)])
def test_what_is_enough_to_judge(change, ok):
    assert pooled.enough(series(follows, **change)) == ok


def test_two_values_are_not_a_number_to_compare():
    s = series(follows)
    assert not pooled.enough(s._replace(xs=[x > 1500 for x in s.xs]))


def test_rows_are_thinned_evenly_and_keep_both_ends():
    assert pooled.thinned(list(range(5)), 12) == [0, 1, 2, 3, 4]
    got = pooled.thinned(list(range(1000)), 12)
    assert len(got) == 12 and got[0] == 0 and got[-1] == 999 and max(b - a for a, b in zip(got, got[1:])) < 95


def made(number, size=2, logs=18):
    """Logs of a DID whose reply number(y) holds the reference y."""
    rnd = random.Random(3)
    return [Log(DAYS[n % 6], [(number(y), "%04x" % y) for y in (rnd.randrange(1000) for _ in range(8))]) for n in range(logs)]


def compared(logs, fields, settled=(), value=lambda v: int(v, 16)):
    return pooled.compare(X, fields, {SPEED: logs}, {SPEED: [(7, value)]}, set(settled))


def at(i, n=2):
    return lambda v: int(v[2 * i:2 * i + 2 * n], 16) if len(v) >= 2 * i + 2 * n else None


def test_a_reference_is_tried_by_its_size_too():
    logs = made(lambda y: "%04x" % abs(y - 500))
    got = compared(logs, [at(0)], value=lambda v: int(v, 16) - 500)
    assert [(f.field, f.ref, f.size) for f in got.found] == [(0, 7, True)] and got.judged == {(0, 7)} and got.by_chance == 0


def test_what_single_logs_settled_is_not_judged_again_and_too_little_is_counted():
    logs = made(lambda y: "%04x" % y)
    assert compared(logs, [at(0)], settled=[(0, 7)]) == pooled.Result([], set(), 0, 0)      # it takes one sign
    assert compared(logs[:4], [at(0)]) == pooled.Result([], set(), 0, 1)


def test_a_number_that_only_some_replies_are_long_enough_for():
    """Every third reply stops before it; the others hold it past byte 64."""
    logs = [Log(x.day, [(a[:4] if i % 3 == 0 else a, b) for i, (a, b) in enumerate(x.pairs)]) for x in made(lambda y: "00" * 70 + "%04x" % y)]
    got = compared(logs, [at(70), at(71, 1)])
    assert [(f.field, f.size) for f in got.found if f.field == 0] == [(0, False)] and "over 90 pairs" in got.found[0].text


def test_short_replies_do_not_end_the_search_by_size_nor_the_control():
    logs = [Log(x.day, [("", "%04x" % 1)] + x.pairs) for x in made(lambda y: "%04x" % abs(y - 500))]
    got = compared(logs, [at(0)], value=lambda v: int(v, 16) - 500)
    assert [(f.field, f.size) for f in got.found] == [(0, True)] and got.judged == {(0, 7)}
    back = [Log(x.day, [("", "0001")] + [(x.pairs[(i + 4) % 8][1], b) for i, (_, b) in enumerate(x.pairs)]) for x in made(str)]
    assert compared(back, [at(0)]).by_chance == 1


def test_what_single_logs_settled_is_still_tried_by_the_size_of_the_reference():
    logs = made(lambda y: "%04x" % abs(y - 500))
    got = compared(logs, [at(0)], settled=[(0, 7)], value=lambda v: int(v, 16) - 500)
    assert [f.size for f in got.found] == [True] and (got.judged, got.thin, got.by_size) == (set(), 0, (1, 0))
    assert compared(logs[:5], [at(0)], settled=[(0, 7)], value=lambda v: int(v, 16) - 500).by_size == (0, 1)


def test_a_match_both_ways_is_one_match_of_the_control_and_one_sign_is_not_tried_by_size():
    logs = []
    for x in made(lambda y: "%04x" % y, logs=30):
        ys = [b for _, b in x.pairs]
        logs.append(Log(x.day, [(ys[(i + 4) % 8], b) for i, b in enumerate(ys)]))
    assert compared(logs, [at(0)], value=lambda v: int(v, 16) - 40).by_chance == 1
    assert compared(logs, [at(0), at(1, 1)], settled=[(0, 7)]).by_size == (0, 0)


def test_a_reference_read_too_seldom_in_every_log_is_counted(root):
    for n in range(8):
        log(root, "w%d" % n, [{SPEED: "%04x" % (i * 9), X: "%02x" % (i + n)} for i in range(2)], day=DAYS[n % 6], every=30)
    got = pooled.collect(pooled.loader.Archive(), [X], [SPEED], decode.Rest([]))[X]
    assert got == {SPEED: []} and compared(got[SPEED], [at(0, 1)]).thin == 1


# -- in the census -------------------------------------------------------------
def sweep(root, reply):
    """30 logs of 4 passes, 30 s apart, on 6 days: too short for the comparison inside single logs."""
    for n in range(30):
        rnd = random.Random(n)
        speeds = [rnd.randrange(20000) for _ in range(4)]
        log(root, "w%d" % n, [{SPEED: "%04x" % x, X: reply(x)} for x in speeds], day=DAYS[n % 6], every=30)


def test_a_number_past_byte_64_read_a_few_times_a_log_is_found(root, run):  # noqa: F811
    sweep(root, lambda x: "00" * 70 + "%04x" % (x // 2))
    _, report, rows = run()
    row = rows[X]
    assert (row["claim"], row["signal"], row["tier"]) == ("pooled", "vddm_speed@1601", "1") and row["evidence"].startswith("bytes 70-71: r 1.00 over 120 pairs of 30 logs")
    assert "follows over all logs together `vddm_speed@1601`" in report
    assert "with the signal turned round by half of each log in its place 0 do" in report


def test_a_number_that_has_nothing_to_do_with_it_is_judged_and_does_not_match(root, run):  # noqa: F811
    other = random.Random(99)
    sweep(root, lambda x: "%04x" % other.randrange(20000))
    _, report, rows = run()
    assert rows[X]["claim"] != "pooled" and int(rows[X]["judged"]) >= 1 and "could be judged (0 had too few pairs or stood still), and 0 that single logs had judged were tried by the size of a signal that takes both signs (0 had too little for that): 0 match" in report


def test_the_bytes_of_a_signal_are_not_compared_with_another(root, monkeypatch):
    sig = {"id": "own", "module": "1601", "did": "AAAA", "type": "u", "byte": 0, "len": 2, "confidence": "C"}
    rest = decode.Rest([sig])
    sweep(root, lambda x: "%04x%04x" % (x, x))
    got = pooled.collect(pooled.loader.Archive(), [X], [SPEED], rest)[X][SPEED]
    assert len(got) == 30 and all(a[:4] == "0000" and a[4:] == b for x in got for a, b in x.pairs)


def test_a_did_that_stands_still_gives_no_evidence_and_one_side_at_rest_keeps_its_rows(root):
    log(root, "a", [{SPEED: "%04x" % i, X: "01"} for i in range(8)], day=DAYS[0], every=30)
    log(root, "b", [{SPEED: "0005", X: "01"} for i in range(8)], day=DAYS[1], every=30)
    snap(root, 0, {X: "01"})
    got = pooled.collect(pooled.loader.Archive(), [X], [SPEED], decode.Rest([]))[X][SPEED]
    assert [(x.day, [b for _, b in x.pairs]) for x in got] == [(DAYS[0], ["%04x" % i for i in range(8)])]
