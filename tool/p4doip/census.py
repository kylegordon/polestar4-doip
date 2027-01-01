"""`p4 census`: every answering MOD:DID of which no catalogued signal says the whole, what runs/ says about it, and which to decode next.

Offline and read-only through loader.Archive. It writes local/census.md (a ranked list, the states still missing per module, the
claims) and local/census.tsv (one line per pair). What it finds are leads: a match in the logs is at most Provisional (AGENTS.md).

Car states, from Confirmed signals but for the power mode and the times since a start (Provisional):
- moving, by road speed in the bands of BANDS (from 5 km/h);
- charging: the charging flag;
- climate: one of two climate readings not at rest, or the app's climate state;
- parked: Park, speed 0 for STILL (300 s), or a power mode of a car that is not switched on; time spent charging is not counted here;
- waking: the first WAKE_S (300 s) after a start that runs/ can date, from the readings that count the time since one (UPTIME) or a mark
  that says the gateway came up.
Two readings of a state at most NEAR (600 s) apart that agree hold between them, and one holds for EDGE (60 s) around itself. A DID was
read in a state when the two overlap for a whole pass of the watch, or its first reading in a log, or a snapshot or scan, lies in it. Where
no such reading was taken the state is not known, so a DID that is "not known to have been read" in a state may have been. A snapshot is
stamped at its end, minutes after its first reads.

Classes: "once" (a single read), "constant", "clock" (rises at one steady rate, the same in at least STEADY of the watch logs it moves
in), "counter" (at least COUNTS different values, all of them dated and never lower than before in time order), "few
states" (at most FEW values) and "number" (the rest). The bytes that move are counted from 0.

Groups: "open" (no signal), "part" (signals that leave some of its bytes out: decode.Rest; only those bytes are looked at here, the others
count as 00, and its values, changes and class are theirs), "housekeeping" (clocks, rolling logs, part numbers), "identifier" (reads as one: compared, its values never shown),
"second address" (adds nothing to the first) and "catalogued" (its signals name every byte but padding). All but the last two are compared and ranked.

What a DID follows. Its moving bytes (as big-endian numbers: single bytes, 2-byte words at any place, and a run of up to 4 as a whole) are compared with every Confirmed signal:
- level: the rank correlation inside each watch log at GRID or more evenly spaced moments, averaged over the logs by the number of
  changes, so that a drift from day to day does not count. A log in which one moves and the other stands still has no correlation: it is
  counted in the evidence;
- switch: the changes of the whole reply (of a "part" DID: of the bytes no signal names) that come with a change of the signal (relate.py, _met), against the number expected without a link (at least CO_LIFT times it
  and CO_SIGMA standard deviations above it, so that two that change in every pass of a slow watch are no match) and against all changes
  either made in the logs that polled both, but for logs in which both change more than CO_BUSY (300) times;
- snapshots: the rank correlation of the values and that of the steps from one snapshot to the next. The time itself is one more signal
  here ("clock"). A snapshot has one time for all its DIDs, though it takes minutes.
- pooled: what too few logs could say at all, or could not hold against the signal shifted by 60 s, over the same-pass pairs of all logs
  together: pooled.py, with its own controls.
Levels and snapshots are then held against the same signal shifted in time (LAGS, 60 and 300 s either way; one snapshot either way).
A match is claimed only when the shifted signal leaves at least TWICE as much unexplained (1 - r2) as the signal read together with the
DID over the same moments, a level only when the logs allow the shift by 60 s; one that does not is listed as "same trend": it goes up and down with the signal, but the data does not say that it follows it. The report gives how many
pairs pass the same rule when the signal shifted by 300 s is put in place of the real one: what the search finds when nothing is there.
"""
import collections
import functools
import itertools
import math
import os
import re
from typing import Iterable, NamedTuple

from . import analysis, decode, hazards, loader, pooled, relate, sources, store
from .privacy import decodes_to_identifier

Spans = list[tuple[float, float]]

SPEED = ("vehicle_speed@1631", "vddm_speed@1601", "obd_speed_bscm@1701")
CHARGE, GEAR = ("charging_flag@1635", "00"), ("selected_gear@1601", "00")
CLIMATE = ("climate_level_e39e@1601", "front_climate_mode@1A11")     # 0 at rest
OFF_MODES = ("1601:DD0A", ("01", "02"))
BANDS = ((5, 30), (30, 60), (60, 90), (90, 400))
MOVING = ["%d-%d km/h" % b if b[1] < 400 else "over %d km/h" % b[0] for b in BANDS]
STATES = ["waking", "parked", "charging", "climate", *MOVING]
STILL, NEAR, EDGE = 300, 600, 60
WAKE_S = 300
LATE = 1800            # a snapshot's stamp can lie this long after its first reads
UPTIME = {"1601:E4AF": 0.1, "1691:E4AF": 0.1, "1301:EE04": 0.001}    # seconds per count
STARTED = re.compile(r"\bgateway (?:is )?(?:up|answers)\b", re.I)
STEADY, SAME_RATE = 0.9, 0.03

FEW, COUNTS = 10, 5
GRID, MIN_GRID = 200, 20
LAGS = (60, 300)
R_MIN, TWICE = 0.8, 2
CHANGES, LOGS = 20, 2
CO_MIN, CO_LIFT, CO_SHARE, CO_SIGMA = 4, 2, 0.5, 5
CO_BUSY = 300          # a reading that changes more often than this in one log is no switch
SNAPS, SNAP_R, SNAP_STEPS = 12, 0.95, 6
GROUPS = 64
SECOND = {"1691": "1601"}    # a second address of the same unit (catalogue/modules.yaml): its DIDs are listed only where they add something
COMPARED = {"open": "", "part": "the bytes beside a catalogued signal", "housekeeping": "a clock, log or part number by its DID", "identifier": "reads as an identifier"}
IDENTITY = range(0xF100, 0xF1F0), {0xED20, 0xEDA0}     # part numbers, versions and serials


class Field(NamedTuple):
    first: int
    size: int
    signed: bool = False

    def of(self, value: str) -> int | None:
        w = value[2 * self.first:2 * (self.first + self.size)]
        return int.from_bytes(bytes.fromhex(w), "big", signed=self.signed) if len(w) == 2 * self.size else None

    def __str__(self) -> str:
        return ("byte %d" % self.first if self.size == 1 else "bytes %d-%d" % (self.first, self.first + self.size - 1)) + (" signed" if self.signed else "")


class Stat:
    """What the files say about one DID."""

    def __init__(self) -> None:
        self.logs = self.snaps = self.scans = self.changes = self.passes = 0
        self.seconds = 0.0
        self.days: set[str] = set()
        self.states: set[str] = set()
        self.values: dict[str, float] = {}      # value -> the first time it was seen
        self.rest_changes = 0                   # changes in the bytes that no signal names

    def add(self, other: "Stat") -> None:
        for name in ("logs", "snaps", "scans", "changes", "rest_changes", "passes", "seconds"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.days |= other.days
        self.states |= other.states
        for v, t in other.values.items():
            self.values[v] = min(t, self.values.get(v, math.inf))

    def part(self, key: str, rest: decode.Rest) -> "Stat":
        """The same of the bytes that no signal names."""
        out = Stat()
        out.add(self)
        out.changes, out.values = self.rest_changes, {}
        for v, t in self.values.items():
            x = rest.of(key, v)
            out.values[x] = min(t, out.values.get(x, math.inf))
        return out

    @property
    def reads(self) -> int:
        return self.passes + self.snaps + self.scans


# -- car states ----------------------------------------------------------------
@functools.lru_cache(1)
def _signals() -> list[dict]:
    return decode.load()


@functools.lru_cache(None)
def _ref(text: str) -> relate.Ref:
    return relate.ref_of(text, _signals())


def _band(kmh: float) -> str:
    return next((name for name, (lo, hi) in zip(MOVING, BANDS) if lo <= kmh < hi), "still" if kmh < 0.5 else "slow")


def _labels(values: dict[str, str]) -> dict[str, str]:
    """kind -> label from one set of readings (MOD:DID -> hex)."""
    out: dict[str, str] = {}
    for text in SPEED:
        ref = _ref(text)
        if ref.key in values and (v := ref.number(bytes.fromhex(values[ref.key]))) is not None:
            out.setdefault("speed", _band(v))
    for kind, (text, yes) in (("charging", CHARGE), ("gear", GEAR)):
        ref = _ref(text)
        if ref.key in values and (w := ref.word(bytes.fromhex(values[ref.key]))) is not None:
            out[kind] = "yes" if w.hex() == yes else "no"
    if OFF_MODES[0] in values:
        out["off"] = "yes" if values[OFF_MODES[0]] in OFF_MODES[1] else "no"
    for text in CLIMATE:
        ref = _ref(text)
        if ref.key in values and (w := ref.word(bytes.fromhex(values[ref.key]))) is not None:
            out[text] = "yes" if any(w) else "no"
    return out


def _state_keys() -> list[str]:
    return [_ref(t).key for t in (*SPEED, CHARGE[0], GEAR[0], *CLIMATE)] + [OFF_MODES[0]]


def _starts(key: str, t: float, value: str) -> list[float]:
    """When the module started, from a reading that counts the time since."""
    return [t - int(value, 16) * UPTIME[key]] if key in UPTIME and len(value) <= 16 else []


def _log_states(runs: loader.Archive, job: tuple[str, str]) -> tuple[list[float], list[tuple[str, str, float, float]]]:
    """(starts of the car, [(kind, label, start, end)])."""
    w = runs.watch(*job, keys=[*_state_keys(), *UPTIME])
    starts = {round(x) for key in UPTIME for s in w.spans(key) for x in _starts(key, s.start, s.value)}
    return sorted(starts), [(kind, label, s.start, s.end) for key in w.reads if key not in UPTIME for s in w.spans(key) for kind, label in _labels({key: s.value}).items()]


def _held(readings: list[tuple[float, float, str]]) -> dict[str, Spans]:
    """label -> when it held, from (start, end, label) of the readings of one kind."""
    out: dict[str, Spans] = {}
    rows = sorted(readings)
    for (a, b, x), after in zip(rows, [*rows[1:], None]):
        if after is None or after[0] - b > NEAR:
            end = b + EDGE
        elif after[2] == x:
            end = after[0]
        else:
            end = min(b + EDGE, max(b, after[0]))
        out.setdefault(x, []).append((a, max(b, end)))
    # the same towards the reading before, for the first of a stretch
    for (a, _, x), before in zip(rows, [None, *rows]):
        gap = a - before[1] if before else math.inf
        if gap > NEAR:
            out[x].append((a - EDGE, a))
        elif before and before[2] != x and gap > 0:
            out[x].append((max(before[1], a - EDGE), a))
    return {x: sources._joined(spans) for x, spans in out.items()}


def _without(x: Spans, y: Spans) -> Spans:
    """x with the time in y taken out."""
    edges = [-math.inf, *itertools.chain.from_iterable(y), math.inf]
    return sources._overlap(x, list(zip(edges[::2], edges[1::2])))


def timeline(starts: Iterable[float], readings: list[tuple[str, str, float, float]], app: list[tuple[float, float | None]] = (),  # type: ignore[assignment]
             late: Iterable[float] = ()) -> dict[str, Spans]:
    """state -> when the car was in it. `starts`: when it woke; `late`: the same from snapshots; `app`: the app's climate state."""
    by: dict[str, list[tuple[float, float, str]]] = {}
    for kind, label, a, b in readings:
        by.setdefault(kind, []).append((a, b, label))
    held = {kind: _held(rows) for kind, rows in by.items()}
    speed = held.get("speed", {})
    out = {name: speed.get(name, []) for name in MOVING}
    moving = sources._joined(itertools.chain.from_iterable(out.values()))
    out["charging"] = held.get("charging", {}).get("yes", [])
    on = [(t, min(after[0] if after else t, t + sources.STANDS)) for (t, v), after in zip(app, [*app[1:], None]) if v]
    out["climate"] = sources._joined([s for text in CLIMATE for s in held.get(text, {}).get("yes", [])] + on)
    still = [s for s in speed.get("still", []) if s[1] - s[0] >= STILL + 2 * EDGE]
    parked = sources._joined(still + held.get("gear", {}).get("yes", []) + held.get("off", {}).get("yes", []))
    out["parked"] = _without(_without(parked, out["charging"]), moving)
    woke: list[float] = []
    for t in sorted(starts):       # units come up one after another: the first is the start
        if not woke or t - woke[-1] > WAKE_S:
            woke.append(t)
    for t in sorted(late):         # these date it too late: only where nothing better does
        if not any(-WAKE_S <= t - w <= LATE for w in woke):
            woke.append(t)
    woke.sort()
    out["waking"] = [(t, t + WAKE_S) for t in woke]
    return out


def car_states(runs: loader.Archive, snaps: list[loader.Snapshot]) -> dict[str, Spans]:
    starts, late = [t for t, text in runs.marks().steps if STARTED.search(text)], []
    readings: list[tuple[str, str, float, float]] = []
    for found, got in runs.map(_log_states, runs.files("watch")):
        starts += found
        readings += got
    for s in snaps:
        if s.t is not None:
            late += [x for key in UPTIME if key in s.values for x in _starts(key, s.t, s.values[key])]
            readings += [(kind, label, s.t, s.t) for kind, label in _labels(s.values).items()]
    return timeline(starts, readings, runs.outside().values.get("app.climate", []), late)


# -- what was read, and when ---------------------------------------------------
def _groups(runs: loader.Archive) -> list[list[tuple[str, str]]]:
    """The watch logs in groups of about the same size, for the worker processes."""
    size = {(d, n): os.path.getsize(os.path.join(runs.root, "runs", d, n)) for d, n in runs.files("watch")}
    groups: list[tuple[int, list]] = [(0, []) for _ in range(min(GROUPS, len(size)))]
    for f in sorted(size, key=lambda x: (-size[x], x)):
        total, files = min(groups, key=lambda g: g[0])
        groups[groups.index((total, files))] = (total + size[f], [*files, f])
    return [files for _, files in groups]


def _stats(runs: loader.Archive, job: tuple[list[tuple[str, str]], dict[str, Spans], decode.Rest]) -> tuple[dict[str, Stat], dict[str, float]]:
    """({DID: what the logs say}, {state: seconds the logs polled in it; "": in any of them; "all": altogether})."""
    files, car, rest = job
    out: dict[str, Stat] = {}
    polled: dict[str, float] = {}
    for day, name in files:
        w = runs.watch(day, name)
        if not w.segments:
            continue
        a, b = w.segments[0].start, w.segments[-1].end
        near = {x: [s for s in spans if s[0] <= b and s[1] >= a] for x, spans in car.items()}
        lines = sources._joined((s.start, s.end) for s in w.segments)
        for x, yes in [*near.items(), ("", sources._joined(itertools.chain.from_iterable(near.values())))]:
            polled[x] = polled.get(x, 0) + sources._seconds(sources._overlap(lines, yes))
        polled["all"] = polled.get("all", 0) + sources._seconds(lines)
        one_pass = min(w.per_pass / sources.READS_PER_S, 60) if w.per_pass else 1
        for key in w.reads:
            spans = w.spans(key)
            if not spans:
                continue
            st = out.setdefault(key, Stat())
            known = sources._joined((s.start, s.end) for s in spans)
            st.logs += 1
            st.days.add(day)
            seconds = sum(y - x for x, y in known)
            st.seconds += seconds
            st.passes += max(1 + int(seconds / one_pass), len(spans))
            changes = w.changes(key)
            st.changes += len(changes)
            st.rest_changes += sum(rest.of(key, c.old) != rest.of(key, c.new) for c in changes) if key in rest.sigs else len(changes)
            for x, yes in near.items():
                if yes and x not in st.states and (sum(q - p for p, q in sources._overlap(known, yes)) >= one_pass or any(sources._within(yes, s.start) for s in spans[:1])):
                    st.states.add(x)
            for s in spans:
                st.values[s.value] = min(s.start, st.values.get(s.value, math.inf))
    return out, polled


class Course(NamedTuple):
    """How a DID's number went in one log, snapshot or scan."""
    start: float
    end: float
    first: int
    last: int
    falls: bool = False
    rate: float | None = None    # per second; None: too short to say
    steady: bool = False


def course(got: list[tuple[float, int]], slack: float) -> Course:
    """`got`: (time, number) of each change; `slack`: seconds by which a reading can be late."""
    (t0, x0), (t1, x1) = got[0], got[-1]
    falls = any(a[1] > b[1] for a, b in zip(got, got[1:]))
    if falls or len(got) <= COUNTS or t1 - t0 < 60:
        return Course(t0, t1, x0, x1, falls)
    rate = (x1 - x0) / (t1 - t0)
    return Course(t0, t1, x0, x1, False, rate, all(abs(x - x0 - rate * (t - t0)) <= max(rate * slack, 1.01) for t, x in got))


def _in_order(runs: loader.Archive, job: tuple[list[tuple[str, str]], dict[str, Field], decode.Rest]) -> dict[str, list[Course]]:
    files, wanted, rest = job
    out: dict[str, list[Course]] = {}
    for day, name in files:
        w = runs.watch(day, name, wanted)
        for key in w.reads:
            got = [(s.start, x) for s in w.spans(key) if (x := wanted[key].of(rest.of(key, s.value))) is not None]
            if key in rest.sigs:      # a change in the bytes of a signal is none of these
                got = [q for i, q in enumerate(got) if not i or q[1] != got[i - 1][1]]
            if got:
                out.setdefault(key, []).append(course(got, 2 + w.per_pass / sources.READS_PER_S))
    return out


def clock_rate(courses: list[Course]) -> float | None:
    """The rate of a clock, per second; None when it is none."""
    judged = sorted(c.rate for c in courses if c.rate)
    moved = [c for c in courses if c.rate or c.falls]
    if len(judged) < LOGS:
        return None
    middle = judged[len(judged) // 2]
    good = sum(c.steady and abs((c.rate or 0) / middle - 1) <= SAME_RATE for c in moved)
    return middle if good >= LOGS and good >= STEADY * len(moved) else None


def moving(values: Iterable[str]) -> list[int]:
    """The bytes that differ between replies; with replies of several lengths, those that differ or are missing in some."""
    rows = [bytes.fromhex(v) for v in values]
    longest = max(map(len, rows), default=0)
    return [i for i in range(longest) if len({r[i] if i < len(r) else None for r in rows}) > 1]


def _is_signed(field: Field, values: Iterable[str]) -> bool:
    """Whether the numbers sit at both ends of the range and never in the middle half: a value that crosses zero. All bits set alone is
    no such number: it is what many units send for "no value"."""
    top = 1 << 8 * field.size
    got = {x for v in values if (x := field.of(v)) is not None}
    return any(x < top // 4 for x in got) and any(3 * top // 4 <= x < top - 1 for x in got) and not any(top // 4 <= x < 3 * top // 4 for x in got)


def fields(values: Iterable[str]) -> list[Field]:
    """The numbers of a DID that are compared: each run of moving bytes of up to 4, its single bytes, and every 2-byte word that holds two of them."""
    values = list(values)
    runs: list[list[int]] = []
    for i in moving(values):
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    out = [Field(r[0], len(r)) for r in runs if len(r) <= 4]
    for r in runs:
        if len(r) > 2:
            out += [Field(i, 2) for i in r[:-1]]
        if len(r) > 4 and r[0] % 2:      # a word whose high byte never moved
            out.append(Field(r[0] - 1, 2))
        if len(r) > 1:
            out += [Field(i, 1) for i in r]
    return [f._replace(signed=_is_signed(f, values)) for f in out]


# -- what it follows -----------------------------------------------------------
class Vector(NamedTuple):
    ranks: list[float]               # centred; 0 where nothing is known
    total: list[float]               # running sum of them
    square: list[float]              # running sum of their squares
    changes: int


def vector(xs: list[float | None]) -> Vector | None:
    """None when it stands still or a fifth of it is not known."""
    known = [x for x in xs if x is not None]
    if len(known) < 0.8 * len(xs) or len(known) < MIN_GRID or len(set(known)) < 2:
        return None
    mean = (len(known) - 1) / 2
    it = iter(relate.ranks(known))
    ranks = [next(it) - mean if x is not None else 0.0 for x in xs]
    return Vector(ranks, [0.0, *itertools.accumulate(ranks)], [0.0, *itertools.accumulate(x * x for x in ranks)], sum(a != b for a, b in zip(known, known[1:])))


def _window_r(a: Vector, b: Vector, i: int, j: int, k: int, product: float) -> float:
    """The correlation of a[i:i+k] with b[j:j+k], whose products add up to `product`."""
    def part(xs: list[float], at: int) -> float:
        return xs[at + k] - xs[at]
    sa, sb = part(a.total, i), part(b.total, j)
    va, vb = part(a.square, i) - sa * sa / k, part(b.square, j) - sb * sb / k
    return (product - sa * sb / k) / math.sqrt(va * vb) if va > 1e-6 and vb > 1e-6 else 0.0


def _stands(xs: list[float | None]) -> bool:
    """Whether it was known for four fifths of the time and had one value."""
    known = [x for x in xs if x is not None]
    return len(known) >= max(MIN_GRID, 0.8 * len(xs)) and len(set(known)) == 1


def shifted_r(a: Vector, b: Vector, lag: int, whole: float) -> tuple[float, float]:
    """(the correlation of a with b read `lag` moments later, earlier when negative; that of the two read together over the same moments).
    `whole`: the sum of the products of all their ranks. A shift leaves a shorter stretch, on which a common drift alone gives a lower
    correlation, so the two are only fair to each other over the same moments: those of a and those of b, averaged."""
    n, cut = len(a.ranks), abs(lag)
    k = n - cut
    i, j = max(0, -lag), max(0, lag)
    moved = _window_r(a, b, i, j, k, math.sumprod(a.ranks[i:i + k], b.ranks[j:j + k]))
    first = _window_r(a, b, 0, 0, k, whole - math.sumprod(a.ranks[k:], b.ranks[k:]))
    last = _window_r(a, b, cut, cut, k, whole - math.sumprod(a.ranks[:cut], b.ranks[:cut]))
    return moved, (first + last) / 2


def moments(w: loader.Watch) -> tuple[list[float], float]:
    """(evenly spaced moments of the time the watch polled, the seconds between two: small enough for the shortest shift unless one pass takes longer)."""
    step = max(1.0, w.per_pass / sources.READS_PER_S, min(w.seconds() / GRID, LAGS[0] / 2))
    out, left = [], 0.0
    for s in w.segments:
        t = s.start + left
        while t <= s.end:
            out.append(t)
            t += step
        left = t - s.end
    return out, step


def _at(spans: list[sources.Span], times: list[float], number) -> list[float | None]:
    out: list[float | None] = []
    seen: dict[str, float | None] = {}
    i = 0
    for t in times:
        while i + 1 < len(spans) and spans[i + 1].start <= t:
            i += 1
        s = spans[i]
        if not s.start <= t <= s.end:
            out.append(None)
            continue
        if s.value not in seen:
            seen[s.value] = number(s.value)
        out.append(seen[s.value])
    return out


def references(sigs: list[dict]) -> list[str]:
    """Every Confirmed signal, on each of its modules."""
    return ["%s@%04X" % (s["id"], tgt) for (tgt, _), ss in sorted(decode.index(sigs).items()) for s in ss if s["confidence"] == "C" and "repeat" not in s]


def _number(ref: relate.Ref, value: str) -> float | None:
    p = bytes.fromhex(value)
    if ref.numeric:
        return ref.number(p)
    w = ref.word(p)
    return None if w is None or len(w) > 8 else int.from_bytes(w, "big")


LEVEL = 4 + 3 * 2 * len(LAGS)   # weight, sum, logs, logs in which only one moved, then for each shift: sum shifted, sum together over the same moments, weight


def _compare(runs: loader.Archive, job: tuple[list[tuple[str, str]], dict[str, list[Field]], list[str], decode.Rest]) -> tuple[dict, dict]:
    """({(DID, field no., reference no.): level sums}, {(DID, reference no.): [together, expected, changes of the reference, its own, logs]})."""
    files, wanted, texts, rest = job
    refs = [(i, _ref(t)) for i, t in enumerate(texts)]
    keys = {*wanted, *(r.key for _, r in refs)}
    level: dict[tuple, list[float]] = {}
    switch: dict[tuple, list[float]] = {}
    for day, name in files:
        w = runs.watch(day, name, keys)
        own = {k: [s._replace(value=rest.of(k, s.value)) for s in spans] if k in rest.sigs else spans for k in w.reads if k in wanted and (spans := w.spans(k))}
        if not own:
            continue
        times, step = moments(w)
        lags = [round(s / step) for s in LAGS]       # 0 where one pass takes too long for the shift
        polled = max(1.0, w.seconds())
        passes = max(1.0, polled * sources.READS_PER_S / w.per_pass) if w.per_pass else polled
        theirs = []
        for i, r in refs:
            if spans := w.spans(r.key):
                xs = _at(spans, times, functools.partial(_number, r)) if len(times) >= MIN_GRID else []
                theirs.append((i, r, vector(xs), relate._changed(w, r), _stands(xs)))
        for key, spans in own.items():
            changes = [c.t for c in w.changes(key) if key not in rest.sigs or rest.of(key, c.old) != rest.of(key, c.new)]
            for i, r, _, ts, _ in theirs:
                if ts and changes and max(len(ts), len(changes)) <= CO_BUSY:
                    near, expected = relate._met(ts, changes, relate._apart(w, r.key, key), polled)
                    counts = near, max(expected, len(ts) * len(changes) / passes), len(ts), len(changes), near > 0
                elif min(len(ts), len(changes)) <= CO_BUSY and (ts or changes):
                    counts = 0, 0.0, len(ts), len(changes), False
                else:
                    continue
                got = switch.setdefault((key, i), [0, 0.0, 0, 0, 0])
                for n, x in enumerate(counts):
                    got[n] += x
            if len(times) < MIN_GRID:
                continue
            for n, field in enumerate(wanted[key]):
                xs = _at(spans, times, field.of)
                a, stands = vector(xs), _stands(xs)
                if a is None and not stands:
                    continue
                for i, _, b, _, still in theirs:
                    if a is None or b is None:
                        if stands and b and b.changes >= CHANGES or still and a and a.changes >= CHANGES:
                            level.setdefault((key, n, i), [0.0] * LEVEL)[3] += 1
                        continue
                    weight = min(a.changes, b.changes, 50)
                    got = level.setdefault((key, n, i), [0.0] * LEVEL)
                    got[0] += weight
                    product = math.sumprod(a.ranks, b.ranks)
                    got[1] += weight * _window_r(a, b, 0, 0, len(times), product)
                    got[2] += 1
                    for x, lag in enumerate((lags[0], -lags[0], lags[1], -lags[1])):
                        if 0 < abs(lag) <= len(times) // 2:
                            moved, together = shifted_r(a, b, lag, product)
                            got[4 + 3 * x] += weight * moved
                            got[5 + 3 * x] += weight * together
                            got[6 + 3 * x] += weight
    return level, switch


class Claim(NamedTuple):
    kind: str            # level, switch, pooled, snapshots, or trend: not told apart from the signal shifted in time
    ref: str
    strength: float      # |r|, or the share of the changes made together
    text: str
    field: Field | None = None
    tie: float = 0       # tells claims of the same strength apart


def _unexplained(r: float) -> float:
    return max(1 - r * r, 1e-9)


def _beats(r: float, shifted: Iterable[float]) -> bool:
    """Whether every shifted signal leaves at least TWICE as much unexplained."""
    return abs(r) >= R_MIN and all(_unexplained(x) >= TWICE * _unexplained(r) for x in shifted)


class Judged(NamedTuple):
    claim: Claim | None
    chance: bool = False       # the signal shifted by the longest lag would have passed in its place
    tried: bool = False        # that shift could be tested


def level_claim(got: list[float], ref: str, field: Field) -> Judged | None:
    """None: too little data to compare the two."""
    weight, total, logs, alone = got[:4]
    if weight < CHANGES or logs < LOGS:
        return None
    r = total / weight
    pairs = [(got[x] / got[x + 2], got[x + 1] / got[x + 2]) if got[x + 2] >= weight / 2 else None for x in range(4, LEVEL, 3)]
    known = [p for p in pairs if p is not None]
    far = [p for p in pairs[-2:] if p is not None]
    by_chance = alone <= logs and any(_beats(p[0], [p[1], *(q[0] for q in known if q is not p)]) for p in far)
    if abs(r) < R_MIN:
        return Judged(None, by_chance, bool(far))
    text = "%s: r %.2f inside %d logs, shifted %s" % (field, r, logs, ", ".join(
        "%d s %s" % (lag, " and ".join("%.2f" % p[0] for p in two if p) or "not tested (logs too short or passes too slow)") for lag, two in zip(LAGS, zip(pairs[::2], pairs[1::2]))))
    if alone:
        text += "; in %d more logs only one of the two moved" % alone
    beats = pairs[0] is not None and pairs[1] is not None and all(_unexplained(moved) >= TWICE * _unexplained(together) for moved, together in known)
    return Judged(Claim("level" if beats and alone <= logs else "trend", ref, abs(r), text, field), by_chance, bool(far))


def switch_claim(got: list[float], ref: str) -> Claim | None:
    near, expected, theirs, own, logs = got
    share = near / max(theirs, own, 1)
    if near < CO_MIN or logs < LOGS or near < CO_LIFT * expected or near - expected < CO_SIGMA * math.sqrt(expected) or share < CO_SHARE:
        return None
    return Claim("switch", ref, share, "%d changes together in %d logs, %.1f expected; the signal changed %d times, it %d" % (near, logs, expected, theirs, own))


def _pearson_of_ranks(xs: list, ys: list) -> float:
    return relate.rank_r(xs, ys) or 0.0


def snapshot_claim(ab: list[tuple[float, float]], ref: str, field: Field) -> Judged | None:
    """ab: (the signal, the field) in time order. None: too little data to compare the two."""
    if len(ab) < SNAPS:
        return None
    xs, ys = [a for a, _ in ab], [b for _, b in ab]
    if min(len(set(xs)), len(set(ys))) < SNAP_STEPS:
        return None
    r = _pearson_of_ranks(xs, ys)
    if abs(r) < SNAP_R:
        return Judged(None)
    dx, dy = ([b - a for a, b in zip(z, z[1:])] for z in (xs, ys))
    steps = _pearson_of_ranks(dx, dy)
    moved = [_pearson_of_ranks(dx[1:], dy[:-1]), _pearson_of_ranks(dx[:-1], dy[1:])]
    enough = sum(x != 0 for x in dx) >= SNAP_STEPS and sum(y != 0 for y in dy) >= SNAP_STEPS
    text = "%s: r %.2f over %d snapshots, of the steps %.2f, shifted by one %.2f and %.2f" % (field, r, len(ab), steps, moved[0], moved[1])
    return Judged(Claim("snapshots" if enough and steps * r > 0 and _beats(steps, moved) else "trend", ref, abs(r), text, field, round(abs(steps), 2) + len(ab) / 1e4))


def _snap_job(runs: loader.Archive, job: tuple[str, list[Field], dict[str, str], list[tuple[str, dict[str, float]]]]) -> tuple[list[Claim], set[str], set[Field]]:
    """(the claims, the signals there was enough data for, the numbers there was enough of)."""
    _, ffs, values, refs = job
    out, judged, enough = [], set(), set()
    for field in ffs:
        mine = {name: x for name, v in values.items() if (x := field.of(v)) is not None}
        for text, theirs in refs:
            if c := snapshot_claim([(theirs[n], mine[n]) for n in mine if n in theirs], text, field):
                judged.add(text)
                if text != "clock":
                    enough.add(field)
                if c.claim:
                    out.append(c.claim)
    return out, judged, enough


ORDER = {"clock": -1, "level": 0, "pooled": 1, "switch": 2, "snapshots": 3, "trend": 4}


def settled(got: list[float]) -> bool:
    """Whether the logs by themselves could judge a number: enough of them, and the signal shifted by LAGS[0] either way."""
    return got[0] >= CHANGES and got[2] >= LOGS and min(got[6], got[9]) >= got[0] / 2


def _pool_job(runs: loader.Archive, job: tuple[dict[str, list[Field]], list[str], dict[str, set[tuple[int, int]]], decode.Rest]) -> dict[str, pooled.Result]:
    wanted, texts, done, rest = job
    refs: dict[str, list] = {}
    for i, text in enumerate(texts):
        if (ref := _ref(text)).numeric:
            refs.setdefault(ref.key, []).append((i, functools.partial(_number, ref)))
    logs = pooled.collect(runs, list(wanted), refs, rest)
    return {key: pooled.compare(key, [f.of for f in ffs], logs[key], refs, done.get(key, set())) for key, ffs in wanted.items()}


# -- the census ----------------------------------------------------------------
class Row(NamedTuple):
    key: str
    group: str           # see "Groups" at the top
    kind: str
    stat: Stat
    bytes_: int
    moving: list[int]
    claims: list[Claim]  # best first
    compared: int        # Confirmed signals there was enough data to compare it with
    numbers: int         # numbers it holds (fields)
    judged: int          # those there was enough data to compare with a signal
    hidden: bool = False     # its whole replies may be an identifier: no values shown


class Census(NamedTuple):
    rows: list[Row]
    polled: dict[str, float]    # state -> seconds; see _stats
    by_chance: int
    tried: int           # comparisons in which the signal shifted by the longest lag could be put in place of the real one
    unused: list[str]    # what of the input could not be used, besides relate.input_notes
    claimed: int         # level claims, one per DID, field and signal
    refs: int
    pooled: tuple[int, ...]    # numbers with a signal judged over all logs together, those with too little data, those judged in single logs that were tried by the size of the signal, those with too little data for that, matches, matches with the signal turned by half of each log


def others(row: Row) -> set[str]:
    """The signals it matches in the same way as the one it is listed with."""
    return {c.ref for c in row.claims if c.kind == row.claims[0].kind and c.ref != row.claims[0].ref}


def housekeeping(key: str) -> bool:
    """Clocks, rolling logs, identification and part number DIDs."""
    did = int(key[5:], 16)
    return analysis.is_noise(key) or any(did in x for x in IDENTITY)


def _unused(runs: loader.Archive, snaps: list[loader.Snapshot], scans: list[loader.Scan]) -> list[str]:
    outside = runs.outside()
    counts = ((sum(s.t is None for s in snaps), "snapshot(s) without a usable time: their values count, but in no state and no comparison"),
              (sum(t is None for f in scans for rs in f.reads.values() for t, _ in rs), "scan read(s) with a date alone: their values count, but in no state"),
              (sum(f.broken for f in scans), "scan record(s) that cannot be used"),
              (runs.marks().files["bad"], "line(s) of marks.jsonl not read"),
              (outside.bad, "line(s) of outside.jsonl not read"))
    return ["%d %s" % x for x in counts if x[0]] + ["%s is given in more than one unit: not used" % x for x in outside.mixed]


def take(runs: loader.Archive) -> Census:
    sigs = _signals()
    rest = decode.Rest(sigs)
    snaps, scans = list(runs.snapshots()), list(runs.scans())
    car = car_states(runs, snaps)
    groups = _groups(runs)
    stats: dict[str, Stat] = {}
    polled: dict[str, float] = {}
    for part, seconds in runs.map(_stats, [(g, car, rest) for g in groups]):
        for key, st in part.items():
            stats.setdefault(key, Stat()).add(st)
        for x, n in seconds.items():
            polled[x] = polled.get(x, 0) + n

    def one(key: str, day: str, t: float | None, value: str) -> Stat:
        st = stats.setdefault(key, Stat())
        st.days.add(day)
        st.values[value] = min(t if t is not None else math.inf, st.values.get(value, math.inf))
        if t is not None:
            st.states |= now(t)
        return st

    @functools.lru_cache(None)
    def now(t: float) -> frozenset[str]:
        return frozenset(x for x, spans in car.items() if sources._within(spans, t))

    in_time: dict[str, list[tuple[float, str]]] = {}
    for s in snaps:
        for key, v in s.values.items():
            one(key, s.day, s.t, v).snaps += 1
            if s.t is not None:
                in_time.setdefault(key, []).append((s.t, v))
    for f in scans:
        for key, rs in f.reads.items():
            for t, v in rs:
                one(key, f.day, t, v).scans += 1
                if t is not None:
                    in_time.setdefault(key, []).append((t, v))

    def group_of(key: str, st: Stat) -> str:
        first = stats.get(SECOND.get(key[:4], "") + key[4:])
        part = key in rest.sigs
        if part and not rest.left(key, st.values):
            return "catalogued"
        if first and not (st.changes and not first.changes or len(first.values) == 1 and set(st.values) - set(first.values)):
            return "second address"
        if not part and housekeeping(key):
            return "housekeeping"
        return "identifier" if any(len(v) >= 8 and decodes_to_identifier(v) for v in st.values) else "part" if part else "open"

    group = {key: group_of(key, st) for key, st in stats.items()}
    def hides() -> set[str]:
        return {key for key, st in stats.items() if group[key] in COMPARED and (group[key] == "identifier" or relate._may_identify(relate._suspect(st.values)))}
    hidden = hides()      # by the whole reply, and below by what the signals leave of it: a signal's byte can hide the digits or be one of them
    stats = {key: st.part(key, rest) if key in rest.sigs and group[key] in COMPARED else st for key, st in stats.items()}
    hidden |= hides()
    wide = {key: fields(st.values) for key, st in stats.items() if group[key] in COMPARED and len(st.values) > 1}
    wanted = dict(wide)

    # a counter: the bytes that move, taken together, never fall in time order; every value has to have a time and those bytes
    whole = {key: Field(m[0], m[-1] - m[0] + 1) for key in wanted if len(stats[key].values) >= COUNTS and len(m := moving(stats[key].values)) and m[-1] - m[0] < 8}
    courses: dict[str, list[Course]] = {key: [Course(t, t, x, x) for t, v in in_time.get(key, []) if (x := f.of(rest.of(key, v))) is not None] for key, f in whole.items()}
    for part in runs.map(_in_order, [(g, whole, rest) for g in groups]):
        for key, rows in part.items():
            courses[key] += rows
    counters, clocks = set(), {}
    for key, rows in courses.items():
        rows.sort()
        if rate := clock_rate(rows):
            clocks[key] = rate
        elif all(t < math.inf and whole[key].of(v) is not None for v, t in stats[key].values.items()) and not any(
                c.falls for c in rows) and all(a.last <= b.first for a, b in zip(rows, rows[1:])):
            counters.add(key)

    refs = references(sigs)
    wanted = {key: f for key, f in wanted.items() if key not in clocks}
    level: dict[tuple, list[float]] = {}
    switch: dict[tuple, list[float]] = {}
    for lv, sw in runs.map(_compare, [(g, wanted, refs, rest) for g in groups]):
        for total, part in ((level, lv), (switch, sw)):
            for k, got in part.items():
                total[k] = [a + b for a, b in zip(total[k], got)] if k in total else got
    claims: dict[str, list[Claim]] = {key: [Claim("clock", "", 1, "runs at %.4g a second" % rate, whole[key])] for key, rate in clocks.items()}
    by_chance = tried = claimed = 0
    compared: dict[str, set[str]] = {}
    enough: dict[str, set[Field]] = {}      # the numbers of it that could be compared with one
    for (key, n, i), got in level.items():
        if j := level_claim(got, refs[i], wanted[key][n]):
            compared.setdefault(key, set()).add(refs[i])
            enough.setdefault(key, set()).add(wanted[key][n])
            by_chance += j.chance
            tried += j.tried
            if j.claim:
                claimed += j.claim.kind == "level"
                claims.setdefault(key, []).append(j.claim)
    for (key, i), got in switch.items():
        if min(got[2:4]) >= CO_MIN:
            compared.setdefault(key, set()).add(refs[i])
        if c := switch_claim(got, refs[i]):
            claims.setdefault(key, []).append(c)
    done: dict[str, set[tuple[int, int]]] = {}
    for (key, n, i), got in level.items():
        if settled(got):
            done.setdefault(key, set()).add((n, i))
    by_work = sorted(wanted, key=lambda k: (-len(wanted[k]) * min(stats[k].logs, 100), k))
    parts = [{k: wanted[k] for k in by_work[i::loader.WORKERS]} for i in range(min(loader.WORKERS, len(by_work)))]      # each reads the signals of every log
    pool = [0] * 6
    for results in runs.map(_pool_job, [(p, refs, {k: done[k] for k in p if k in done}, rest) for p in parts], long=True):
        for key, res in results.items():
            compared.setdefault(key, set()).update(refs[i] for _, i in res.judged)
            enough.setdefault(key, set()).update(wanted[key][n] for n, _ in res.judged)
            claims.setdefault(key, []).extend(Claim("pooled", refs[f.ref], abs(f.r), "%s%s: %s" % (wanted[key][f.field], " with its size" if f.size else "", f.text), wanted[key][f.field]) for f in res.found)
            pool = [a + b for a, b in zip(pool, (len(res.judged), res.thin, *res.by_size, len({(f.field, f.ref) for f in res.found}), res.by_chance))]
    timed = sorted((s for s in snaps if s.t is not None), key=lambda s: s.t or 0)
    theirs: list[tuple[str, dict[str, float]]] = [("clock", {s.name: s.t or 0 for s in timed})]
    for text in refs:
        ref = _ref(text)
        found_in = {s.name: num for s in timed if ref.key in s.values and (num := _number(ref, s.values[ref.key])) is not None}
        if len(set(found_in.values())) >= SNAP_STEPS:
            theirs.append((text, found_in))
    mine = {key: {s.name: rest.of(key, s.values[key]) for s in timed if key in s.values} for key in wanted}
    jobs = [(key, wanted[key], got, theirs) for key, got in mine.items() if len(set(got.values())) >= SNAP_STEPS]
    for (key, *_), (found, judged, fit) in zip(jobs, runs.map(_snap_job, jobs)):
        claims.setdefault(key, []).extend(found)
        compared.setdefault(key, set()).update(judged - {"clock"})
        enough.setdefault(key, set()).update(fit)

    rows = []
    for key, st in sorted(stats.items()):
        kind = ("once" if st.reads == 1 else "constant") if len(st.values) == 1 else "clock" if key in clocks else "counter" if key in counters else "few states" if len(st.values) <= FEW else "number"
        best = sorted(claims.get(key, []), key=lambda c: (ORDER[c.kind], -round(c.strength, 2), -c.tie, c.ref))
        rows.append(Row(key, group[key], kind, st, max(len(v) for v in st.values) // 2, moving(st.values), best, len(compared.get(key, ())), len(wide.get(key, ())), len(enough.get(key, ())), key in hidden))
    return Census(rows, polled, by_chance, tried, _unused(runs, snaps, scans), claimed, len(refs), tuple(pool))


# -- the report ----------------------------------------------------------------
def missing(row: Row) -> list[str]:
    return [x for x in STATES if x not in row.stat.states]


def rank(row: Row) -> tuple | None:
    """What the next step costs, cheapest first: (tier, order inside it). None: nothing to go on yet."""
    best = row.claims[0] if row.claims else None
    st = row.stat
    if best and best.kind != "trend":
        return 1, "clock" in (best.kind, best.ref), -round(best.strength, 2), row.key
    if row.kind == "few states" and st.changes >= 2:
        return 2, len(st.values), -min(st.changes, 50), row.key
    if row.kind in ("number", "counter") and st.changes >= CHANGES:
        return 3, len(row.moving), -min(st.changes, 1000), row.key
    if row.kind not in ("constant", "once"):
        return 4, len(row.moving), -len(st.values), row.key
    return None


TIERS = {1: "Follows a Confirmed signal better than that signal shifted in time (in single logs, in all of them together or in snapshots), changes with one far more often than by chance, or (listed last) follows the time itself: check the raw lines (`./p4 pair`, `./p4 copies`), then catalogue it",
         2: "A few states, seen changing in a watch: a marked step can name it",
         3: "A number or counter seen moving in watches, no match among the Confirmed signals it could be compared with: needs an outside measure, or a watch beside other signals",
         4: "Differs between snapshots or logs, hardly ever seen changing: needs a watch while it changes"}


def _shape(row: Row) -> str:
    m = row.moving
    if not m:
        return "%d byte(s)" % row.bytes_
    shortest = min(len(v) for v in row.stat.values) // 2
    runs = [[i for _, i in g] for _, g in itertools.groupby(enumerate(m), key=lambda x: x[1] - x[0])]
    text = ", ".join(str(r[0]) if len(r) == 1 else "%d-%d" % (r[0], r[-1]) for r in runs[:4]) + (", ..." if len(runs) > 4 else "")
    return "byte %s of %s" % (text, row.bytes_ if shortest == row.bytes_ else "%d to %d" % (shortest, row.bytes_))


def _caution(key: str) -> str:
    tgt, did = (int(x, 16) for x in key.split(":"))
    return "never read" if hazards.blocked_reason(tgt, did) else "caution" if hazards.caution_reason(tgt, did) else ""


def _why(row: Row) -> str:
    judged = "compared with %d Confirmed signal(s)" % row.compared + (", %d of its %d numbers had too little data" % (row.numbers - row.judged, row.numbers) if 0 < row.judged < row.numbers else " only by when it changes" if row.compared and not row.judged and row.numbers else "")
    if row.claims:
        judged = ("%d other signal(s) match the same way (see the table); " % len(others(row)) if others(row) else "") + judged
        c = row.claims[0]
        if c.kind == "clock":
            return "a clock: " + c.text
        return "%s `%s`: %s; %s" % ({"level": "follows", "switch": "changes with", "pooled": "follows over all logs together", "snapshots": "follows in snapshots", "trend": "same trend as"}[c.kind], c.ref, c.text, judged)
    if row.kind == "few states" and row.hidden:
        return "values not shown: they may be an identifier; " + judged
    if row.kind == "few states":
        return "values " + ", ".join(relate.shown(v) for v in sorted(row.stat.values)[:FEW]) + "; " + judged
    return judged


def report(c: Census, runs: loader.Archive, modules: dict[str, str], top: int) -> list[str]:
    compared = [r for r in c.rows if r.group in COMPARED]
    by_group = collections.Counter(r.group for r in c.rows)
    kinds = collections.Counter(r.kind for r in compared)
    ranked = sorted((k, r) for r in compared if (k := rank(r)) is not None)
    out = ["# Census of what is not decoded", "",
           "Made by `./p4 census` from %d run day(s), %s to %s. Leads only: a match in the logs is at most Provisional." % (
               len(runs.days), runs.days[0] if runs.days else "-", runs.days[-1] if runs.days else "-"), "",
           "- %d pairs answered; %d with no signal, %d of which a signal leaves bytes out, %d catalogued to the last byte but for padding, %d the same DID at a second address of a unit (%s) that add nothing, %d housekeeping (clocks, logs, part numbers), %d that read as an identifier (values not shown). Private DIDs are left out." % (
               len(c.rows), by_group["open"], by_group["part"], by_group["catalogued"], by_group["second address"], ", ".join("`%s` for `%s`" % x for x in SECOND.items()), by_group["housekeeping"], by_group["identifier"]),
           "- All but the catalogued and the second addresses are compared: " + ", ".join("%d %s" % (n, k) for k, n in kinds.most_common()) + ".",
           "- Hours the watches polled: %.1f, of them " % (c.polled.get("all", 0) / 3600) + ", ".join("%s %.1f" % (x, c.polled.get(x, 0) / 3600) for x in STATES)
           + " (states overlap), and %.1f in no state that is known." % ((c.polled.get("all", 0) - c.polled.get("", 0)) / 3600),
           "- The catalogue has %d Confirmed signals to compare with; a DID is compared only with those read beside it. %d level matches (a DID's number with a signal) beat the signal shifted in time; with the signal shifted by %d s in its place %d do, of %d comparisons in which that could be tried." % (
               c.refs, c.claimed, LAGS[-1], c.by_chance, c.tried),
           "- Over the same-pass pairs of all logs together (at most %d a log) %d more pairs of a number and a signal could be judged (%d had too few pairs or stood still), and %d that single logs had judged were tried by the size of a signal that takes both signs (%d had too little for that): %d match; with the signal turned round by half of each log in its place %d do. Only signals that are numbers. A pair is left at once when its correlation is under %s on %d of its pairs." % (
               pooled.PER, *c.pooled, pooled.SCREEN_R, pooled.SCREEN),
           "- Of the %d numbers of these DIDs, clocks apart, %d had enough data to be compared with a signal (columns `numbers` and `judged` of the table). That a DID changes with a signal is judged by its whole reply, or by all the bytes no signal names." % (
               sum(r.numbers for r in c.rows if r.kind != "clock"), sum(r.judged for r in c.rows)),
           "- Numbers are read big-endian: single bytes, 2-byte words, and runs of 3 or 4 moving bytes as a whole. Of a DID with a catalogued signal the bytes that no signal names are compared, the signal itself is not.",
           *("- Input: " + x for x in [*relate.input_notes(runs), *c.unused]),
           "", "## Cheapest to decode next", ""]
    for tier, title in TIERS.items():
        rows = [r for k, r in ranked if k[0] == tier]
        out += ["### %d. %s" % (tier, title), "", "%d DIDs." % len(rows) + (" The first %d:" % top if len(rows) > top else ""), ""]
        for r in rows[:top]:
            text = "; ".join(x for x in (_caution(r.key), COMPARED[r.group], "%s, %d values, %s" % (r.kind, len(r.stat.values), _shape(r)),
                                         "%d changes in %d watch(es), %d snapshot(s)" % (r.stat.changes, r.stat.logs, r.stat.snaps), _why(r)) if x)
            out.append("- `%s` %s" % (r.key, text))
        out.append("")
    out += ["## States still missing per module", "", "DIDs of those compared that are not known to have been read in each state. Reads in a log or snapshot that has no speed, gear, charging or climate reading near them count for no state.", "",
            "| Module | DIDs | Constant or read once | " + " | ".join(STATES) + " |", "|---" * (3 + len(STATES)) + "|"]
    for tgt in sorted({r.key[:4] for r in compared}):
        rows = [r for r in compared if r.key[:4] == tgt]
        lacks = collections.Counter(x for r in rows for x in missing(r))
        out.append("| `%s` %s | %d | %d | %s |" % (tgt, modules.get(tgt, ""), len(rows), sum(r.kind in ("constant", "once") for r in rows),
                                                     " | ".join(str(lacks[x]) if lacks[x] else "-" for x in STATES)))
    return [*out, ""]


COLUMNS = ("key", "group", "class", "values", "bytes", "moving", "watches", "hours", "changes", "snapshots", "scans", "days", "read_in", "not_known_in", "compared", "numbers", "tier", "claim", "signal", "evidence", "others", "judged")


def table(c: Census) -> list[str]:
    out = ["\t".join(COLUMNS)]
    for r in c.rows:
        best = r.claims[0] if r.claims else None
        tier = rank(r) if r.group in COMPARED else None
        lack = missing(r)
        out.append("\t".join(map(str, (r.key, r.group, r.kind, len(r.stat.values), r.bytes_, ",".join(map(str, r.moving)), r.stat.logs, "%.2f" % (r.stat.seconds / 3600),
                                       r.stat.changes, r.stat.snaps, r.stat.scans, len(r.stat.days), ",".join(x for x in STATES if x not in lack), ",".join(lack), r.compared, r.numbers,
                                       tier[0] if tier else "", best.kind if best else "", best.ref if best else "", best.text if best else "",
                                       ",".join(sorted(others(r))), r.judged))))
    return out


def _write(path: str, lines: list[str]) -> None:
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(path + ".new", path)


def cmd_census(args) -> None:
    from .cli import catalogue_modules
    path = os.path.join(store.root(), args.out)
    beside = path.removesuffix(".md") + ".tsv"
    if path.endswith(".tsv"):
        raise SystemExit("--out names the report; the table goes beside it as .tsv: give a name that does not end in .tsv")
    if args.top < 1:
        raise SystemExit("--top is a number of DIDs from 1 on")
    runs = relate._archive(args)
    c = take(runs)
    if not c.rows:
        raise SystemExit("\n".join(["nothing read in runs/%s: no report written" % (" on the days asked for" if args.date or args.since else ""), *relate.input_notes(runs)]))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lines = report(c, runs, {"%04X" % a: label for a, label in catalogue_modules().items()}, args.top)
    _write(beside, table(c))
    _write(path, lines)
    print("\n".join([x for x in lines[4:lines.index("## Cheapest to decode next")] if x]
                    + ["step %d: %d DIDs. %s" % (t, sum((k := rank(r)) is not None and k[0] == t for r in c.rows if r.group in COMPARED), title) for t, title in TIERS.items()]
                    + ["-> %s and %s.tsv" % (args.out, args.out.removesuffix(".md"))]))


def add_commands(sub) -> None:
    s = sub.add_parser("census", help="what runs/ says about every DID that the catalogue does not explain to the last byte, and which to decode next (offline)")
    s.add_argument("--date", help="only this run day")
    s.add_argument("--since", help="only run days from this one on")
    s.add_argument("--top", type=int, default=60, help="DIDs listed per step of the ranking (default %(default)s)")
    s.add_argument("--out", default=os.path.join("local", "census.md"), help="report file; the table goes beside it as .tsv (default %(default)s)")
    s.set_defaults(fn=cmd_census)

