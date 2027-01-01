"""The pooled comparison of `p4 census`: a DID's numbers against the Confirmed numbers over the same-pass pairs of all watch logs together.

For readings that one log holds only a few times (slow sweeps). The level comparison of census.py wants MIN_GRID moments and a shift of 60 s
inside one log; what it could judge that way is not judged here again, but by the size of the reference, which it does not try.

Each log gives at most PER pairs, evenly spread, so that no long one decides; one of fewer than ROWS pairs, or in which both stand still, gives none.
A reference that takes both signs is tried by its size (|x|) too. A pair of readings is judged from LEAST pairs in LOGS logs in which both
move, HALF or more in each half of the days. It matches when all of these hold:
- the rank correlation is R_MIN or more, and HALF_R or more the same way in each half of the days (taken in turn): what one half shows the other has
  to show too. The halves are allowed less than the whole because one of them may hold no fast drive;
- turned round inside each log, each log by its own random share between a quarter and three quarters, the reference leaves in every one of SHIFTS
  draws at least BETTER times as much unexplained. What only differs from log to log or day to day survives the turning and so is no match;
- the steps from one pair to the next inside a log go together the same way: STEPS or more, LEAD more than with the steps one place on or back, and
  more than in any of the draws. Two readings that both warm up in every log pass the turning but not this;
- in SIGN of the logs in which both move (WORTH_SIGN pairs or more, or ROWS where fewer than SIGNS logs have that many) they go the same way.
The limits were set on 2027-01-01 so that the twelve torque and force readings of 1601 found by hand that day are found; the control below found nothing.
The whole search is made once more with the reference turned by half in every log: what it finds when nothing is there.

To be quick, a number is first held against the reference on SCREEN pairs spread over all of them, and left there when |r| is under SCREEN_R. The scatter of
r on that many pairs is about 0.07 at an |r| of R_MIN, so one that would match is hardly ever lost that way.
"""
import math
import random
from typing import Callable, Iterable, NamedTuple

from . import decode, loader, relate

PER, ROWS = 12, 3
LEAST, LOGS, HALF = 60, 6, 20
HALF_R = 0.4
R_MIN, BETTER, SHIFTS = 0.7, 1.5, 200
SIGN, SIGNS, WORTH_SIGN = 0.85, 3, 4
STEPS, LEAD = 0.3, 0.2
SCREEN, SCREEN_R = 60, 0.5
STATES = 3              # different values both have to take


class Log(NamedTuple):
    """The pairs of one DID and the DID of a reference in one log."""
    day: str
    pairs: list[tuple[str, str]]


class Found(NamedTuple):
    field: int              # number of the field
    ref: int                # number of the reference
    size: bool              # by the size of the reference
    r: float
    text: str


class Result(NamedTuple):
    found: list[Found]
    judged: set[tuple[int, int]]     # (field, reference) with enough data
    by_chance: int                   # pairs of a field and a reference that match with the reference turned by half
    thin: int                        # pairs of a field and a reference that some log read together, but too seldom to judge
    by_size: tuple[int, int] = (0, 0)     # of the settled pairs: judged by the size of the reference; those with too little data for that


def thinned(rows: list, most: int) -> list:
    return rows if len(rows) <= most else [rows[i * (len(rows) - 1) // (most - 1)] for i in range(most)]


def log_pairs(w: loader.Watch, key: str, other: str, rest: Callable[[str], str]) -> list[tuple[str, str]]:
    """(reply of the DID, reply of the reference) in one pass each, where either logged a reading. rest: the reply without its signals."""
    mine, theirs = w.spans(key), w.spans(other)
    still, stands = (len({f(s.value) for s in spans}) == 1 for spans, f in ((mine, rest), (theirs, str)))
    if not mine or not theirs or still and stands:
        return []
    if key == other:
        return thinned([(rest(s.value), s.value) for s in mine], PER)
    if still or stands:      # which of its passes the other is paired with makes no difference
        spans, fixed = (theirs, other) if still else (mine, key)
        rows = [s for s in thinned(spans, PER) if w.at(key if fixed == other else other, s.start) is not None]
        return [(rest(mine[0].value), s.value) if still else (rest(s.value), theirs[0].value) for s in rows]
    return thinned([(rest(p.a.hex()), p.b.hex()) for p in w.pairs(key, other, bytes, bytes)], PER)


def turned(n: int, by: int) -> list[int]:
    return [(i + by) % n for i in range(n)]


def _centred(xs: list) -> list[float]:
    middle = (len(xs) - 1) / 2
    return [x - middle for x in relate.ranks(xs)]


def _r(a: list[float], b: list[float]) -> float:
    """The correlation of two lists of centred ranks; 0 when one stands still."""
    va, vb = math.sumprod(a, a), math.sumprod(b, b)
    return math.sumprod(a, b) / math.sqrt(va * vb) if va > 0 and vb > 0 else 0.0


def _unexplained(r: float) -> float:
    return max(1 - r * r, 1e-9)


class Series(NamedTuple):
    """Two numbers in the same rows, log by log."""
    xs: list
    ys: list
    ends: list[int]         # where each log ends, from 0
    days: list[str]         # of each log


def _rows(s: Series, want: Callable[[int], bool]) -> tuple[list, list, int]:
    """The rows of the logs `want` names, and how many of these logs show both moving."""
    xs, ys, n = [], [], 0
    for k, (i, j) in enumerate(zip(s.ends, s.ends[1:])):
        if want(k):
            xs += s.xs[i:j]
            ys += s.ys[i:j]
            n += len(set(s.xs[i:j])) > 1 and len(set(s.ys[i:j])) > 1
    return xs, ys, n


def enough(s: Series) -> bool:
    odd = {d for i, d in enumerate(sorted(set(s.days))) if i % 2}
    halves = [_rows(s, lambda k, side=side: (s.days[k] in odd) == side) for side in (False, True)]      # type: ignore[misc]
    return len(s.xs) >= LEAST and sum(n for *_, n in halves) >= LOGS and all(len(xs) >= HALF and n for xs, _, n in halves) and min(len(set(s.xs)), len(set(s.ys))) >= STATES


def judge(s: Series, seed: str) -> tuple[float, str] | None:
    """(rank correlation, the evidence in words) when the two match by the rules at the top."""
    odd = {d for i, d in enumerate(sorted(set(s.days))) if i % 2}
    halves = []
    for side in (False, True):
        xs, ys, _ = _rows(s, lambda k: (s.days[k] in odd) == side)      # noqa: B023
        halves.append(relate.rank_r(xs, ys) or 0.0)
        if abs(halves[-1]) < HALF_R or halves[0] * halves[-1] < 0:
            return None
    a = _centred(s.xs)
    r = _r(a, _centred(s.ys))
    if abs(r) < R_MIN:
        return None
    logs = list(zip(s.ends, s.ends[1:]))
    here = [k for i, j in logs for k in range(i, j - 1)]           # each step by the row it starts from
    dx = _centred([s.xs[k + 1] - s.xs[k] for k in here])

    def of_steps(ys: list) -> float:
        return _r(dx, _centred([ys[k + 1] - ys[k] for k in here]))
    together = of_steps(s.ys)
    if together * r <= 0 or abs(together) < STEPS:
        return None
    beside = []
    for by in (-1, 1):
        q = [(s.xs[k + 1] - s.xs[k], s.ys[k + by + 1] - s.ys[k + by]) for i, j in logs for k in range(i, j - 1) if i <= k + by < j - 1]
        beside.append(relate.rank_r([x for x, _ in q], [y for _, y in q]) or 0.0)
    if max(map(abs, beside)) > abs(together) - LEAD:
        return None
    rnd, worst, worst_step = random.Random(seed), 0.0, 0.0
    for _ in range(SHIFTS):
        moved: list = []
        for i, j in logs:
            by = rnd.randint(max(1, (j - i + 3) // 4), max(1, j - i - (j - i + 3) // 4))
            moved += s.ys[i + by:j] + s.ys[i:i + by]
        worst = max(worst, abs(_r(a, _centred(moved))))
        worst_step = max(worst_step, abs(of_steps(moved)))
        if _unexplained(worst) < BETTER * _unexplained(r) or worst_step >= abs(together):
            return None
    alone: list[float] = []
    for least in (WORTH_SIGN, ROWS):      # the short ones, whose own correlation says less, only where there is no more
        if len(alone) < SIGNS:
            alone = [x for i, j in logs if j - i >= least and (x := relate.rank_r(s.xs[i:j], s.ys[i:j])) is not None]
    same = sum(x * r > 0 for x in alone)
    if len(alone) < SIGNS or same < SIGN * len(alone):
        return None
    return r, "r %.2f over %d pairs of %d logs on %d days together, %.2f and %.2f on every other day; turned round inside the logs at most %.2f in %d draws; of the steps %.2f, one place on or back %.2f and %.2f, turned at most %.2f; the same way in %d of %d single logs" % (
        r, len(s.xs), len(logs), len(set(s.days)), halves[0], halves[1], worst, SHIFTS, together, beside[0], beside[1], worst_step, same, len(alone))


def compare(key: str, fields: list[Callable[[str], int | None]], logs: dict[str, list[Log]], refs: dict[str, list[tuple[int, Callable[[str], float | None]]]],
            settled: set[tuple[int, int]]) -> Result:
    """One DID against every reference. logs: DID of the reference -> its logs; refs: that DID -> (number of the reference, its value in a reply)."""
    found: list[Found] = []
    judged: set[tuple[int, int]] = set()
    by_chance: set[tuple[int, int]] = set()
    tried = by_size = lacking = 0
    for other, got in logs.items():
        for i, number in refs[other]:
            alone = {n for n in range(len(fields)) if (n, i) in settled}
            tried += len(fields) - len(alone)
            value = {v: number(v) for v in {b for log in got for _, b in log.pairs}}
            signs = {y > 0 for y in value.values() if y}
            if len(signs) < 2 and len(alone) == len(fields):      # a settled number is only tried by the size of a reference with both signs
                continue
            kept = [(log.day, [(a, y) for a, b in log.pairs if (y := value[b]) is not None]) for log in got]
            whole: _Rows | None = None
            for n, field in enumerate(fields):
                of = {v: field(v) for v in {a for _, rows in kept for a, _ in rows}}
                if None in of.values():      # replies too short for this number: rows of its own
                    use = _rows_of([(day, [(a, y) for a, y in rows if of[a] is not None]) for day, rows in kept])
                else:
                    use = whole = whole or _rows_of(kept)
                xs = [of[a] for a in use.replies]
                if not enough(use.with_(xs, use.kinds[0][1])):
                    lacking += n in alone and len(signs) > 1
                    continue
                if n not in alone:
                    judged.add((n, i))
                elif len(signs) > 1:
                    by_size += 1
                some = _centred([xs[k] for k in use.screen])
                seed = "%s %d %d" % (key, n, i)
                for size, real, null, real_ranks, null_ranks in use.kinds:
                    if n in alone and not size:
                        continue
                    if abs(_r(some, real_ranks)) >= SCREEN_R and (hit := judge(use.with_(xs, real), seed)):
                        found.append(Found(n, i, size, *hit))
                    if abs(_r(some, null_ranks)) >= SCREEN_R:
                        by_chance |= {(n, i)} if judge(use.with_(xs, null), seed) else set()
    return Result(found, judged, len(by_chance), tried - len(judged), (by_size, lacking))


class _Rows(NamedTuple):
    """The rows of one reference with the replies of a DID, and what does not depend on the number taken from these."""
    replies: list[str]
    ends: list[int]
    days: list[str]
    screen: list[int]
    kinds: list[tuple[bool, list[float], list[float], list[float], list[float]]]     # by size?, the reference, it turned by half, the ranks of both on the screen

    def with_(self, xs: list, ys: list) -> Series:
        return Series(xs, ys, self.ends, self.days)


def _rows_of(logs: list[tuple[str, list[tuple[str, float]]]]) -> _Rows:
    logs = [(day, rows) for day, rows in logs if len(rows) >= ROWS]
    ys = [y for _, rows in logs for _, y in rows]
    ends = [0]
    for _, rows in logs:
        ends.append(ends[-1] + len(rows))
    half = [ys[a + k] for a, b in zip(ends, ends[1:]) for k in turned(b - a, max(1, (b - a) // 2))]
    screen = thinned(list(range(len(ys))), SCREEN)
    both = [(False, ys, half)] + ([(True, [abs(y) for y in ys], [abs(y) for y in half])] if ys and min(ys) < 0 < max(ys) else [])
    return _Rows([a for _, rows in logs for a, _ in rows], ends, [d for d, _ in logs], screen,
                 [(size, real, null, _centred([real[k] for k in screen]), _centred([null[k] for k in screen])) for size, real, null in both])


def collect(runs: loader.Archive, keys: list[str], others: Iterable[str], rest: decode.Rest) -> dict[str, dict[str, list[Log]]]:
    """DID -> DID of a reference that some log read too -> those with enough pairs."""
    out: dict[str, dict[str, list[Log]]] = {k: {} for k in keys}
    others = sorted(others)
    for w in runs.watches(keys=sorted({*keys, *others})):
        theirs = [o for o in others if w.spans(o)]
        for key in keys:
            if not w.spans(key):
                continue
            for o in theirs:
                logs = out[key].setdefault(o, [])
                if len(pairs := log_pairs(w, key, o, lambda v: rest.of(key, v))) >= ROWS:      # noqa: B023
                    logs.append(Log(w.day, pairs))
    return out
