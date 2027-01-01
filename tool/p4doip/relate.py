"""`p4 pair`, `p4 copies`, `p4 findseries` and `p4 refsweep`: how one reading goes with the others, over all of runs/.

Offline and read-only, through loader.Archive. What they print are leads: a match between readings of the car is never more
than Provisional (AGENTS.md, Evidence). Next to what they find stands what chance or a shared trend would give, but for the
correlations and purities of refsweep.

A reference is a signal id of catalogue/signals.yaml (id@MODULE when several modules have it), a MOD:DID, or some bytes of one:
MOD:DID@2 (from byte 2, counted from 0) and MOD:DID@2+1 (one byte). A signal is decoded; a DID is taken as an unsigned big-endian number.

pair. Paired by polling pass (loader.Watch.pairs): one pair for each pass in which either of the two logged a reading, so a value
that stands still for an hour counts once. The line is a = slope * b + intercept by least squares. "Moved" is the same
correlation with b read LATER (60 and 300) seconds after a: two readings that only share a slow trend keep theirs.

copies. The reference's bytes, in either byte order, at any place in another reply. A share of equal pairs says little by itself
(two flags that are mostly 0 are mostly equal), so it is set against the share expected if the two had nothing to do with each
other: agreement = (equal - by chance) / (1 - by chance), over every log that reads both, also those in which they never met. Listed from AGREE (0.8) with MIN_EQUAL (5) equal pairs and MIN_VALUES (3) different equal values, or
every value of the reference when it has fewer, in the snapshots or in the watches. A snapshot reads its DIDs one after another, so a
moving value differs a little there: with MANY (10) different equal values HALF (0.5) is enough.

findseries. Every place in every snapshot (1 to 4 bytes, both orders, signed too where that makes a difference) whose number is a
straight line of a series: a reading, an outside measure (app., charger., screen., gauge.) or values from a file. Listed when the
largest error is at most WORST of the series' range. An outside measure is taken as it stood when the snapshot was made; a snapshot
shortly before it changed is left out, since the source can lag the car. "Moved" is the error against the series of later snapshots: when it is as
small, the place only shares the trend. The last line gives how many places fit the series turned round by a quarter, a half
and three quarters: what the search finds in a series that is not there.

refsweep. For each reference, over the watch logs that hold it and the snapshots:
- DIDs that change with it, within 2 s or in the same pass (as far apart as the two were in the first pass, within 2 s),
  against the number expected without a link: from how often they change, or the number met with the reference's changes MOVED
  (30 and 60 s either way), whichever is larger. Two readings that both change only while driving meet often by themselves;
- a number: DIDs that rise and fall with it (rank correlation of the paired passes), and in how many single logs they do. A reply
  of up to 4 bytes is compared as one number, and of every reply each byte that differs in any one read beside a reference, and each 2-byte word
  that holds one (a part is listed only when it goes better with the reference than the whole, a word than its bytes, and of the two byte orders the better). A reply too short to
  have a byte has no number there; each number is tried signed too, and one of 2 to 4 bytes also low byte first. Two readings that both only grow
  go together too: `p4 pair` shows whether more than a trend links them;
- a state (at most FEW values): DIDs whose value, or one byte of it that moves, tells its states apart (the byte instead of the whole when
  it does as well with fewer values; its values are not shown where the DID may hold an identifier). A reply too short to have the byte counts as "absent". Purity weighs each state the same; two states count
  from PURE_2, more from PURE_N, when each was seen at least twice. With two states 0.5 is what a DID that knows nothing gets.
Bytes that only some replies of a DID are long enough for, and that are the same in all of those, are listed in one line. The times a DID gave no
value are counted (a log has one line for each, however many reads it lasted). Each section says how many DIDs, and parts of others, had too little data to be judged there: "none" says nothing about those.
"""
import bisect
import collections
import datetime
import fnmatch
import functools
import itertools
import math
import os
import re
import zlib
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Callable, Iterable, NamedTuple, Sequence

from . import analysis, crosscheck, decode, loader, sources
from .privacy import decodes_to_identifier, identifier_key, mask

LATER = (60, 300)
AGREE = 0.8
MIN_VALUES = 3
MANY, HALF = 10, 0.5
MIN_EQUAL = 5          # equal pairs a copy needs in one source
WORTH = 0.2            # agreement from which the best miss is named
WORST = 0.06
LEAST, DISTINCT = 8, 6
WIDTHS = (1, 2, 3, 4)
FEW = sources.FEW
CO_S = 2               # stamps are whole seconds
MOVED = (-60, -30, 30, 60)
CO_MIN, CO_LOGS, CO_LIFT = 4, 2, 5
RANK_MIN, RANK_N, RANK_DAYS = 0.8, 30, 2
SNAP_N = 12
PURE_2, PURE_N, PURE_VALUES = 0.85, 0.7, 24
SNAP_PURE_2, SNAP_PURE_N, SNAP_VALUES = 0.95, 0.8, 12
DATES = 12             # days listed one by one
SHOW = analysis.SHOW_BYTES


# -- references ----------------------------------------------------------------
class Ref(NamedTuple):
    text: str
    key: str
    word: Callable[[bytes], bytes | None]      # the bytes compared
    number: Callable[[bytes], float | None]    # their value: decoded for a signal, else unsigned
    raw: Callable[[bytes], bytes | None]       # word with every bit of its bytes: a signal of bits names only some
    numeric: bool = True                       # False: a signal whose values are states, flags or text


REF = re.compile(r"([0-9A-Fa-f]{4}:[0-9A-Fa-f]{4})(?:@(\d+)(?:\+(\d+))?)?")


def ref_of(text: str, sigs: list[dict]) -> Ref:
    """A Ref from what was typed; SystemExit with the reason when it names nothing usable or something private."""
    m = REF.fullmatch(text.strip())
    numeric = True
    if m:
        key = m[1].upper()
        spec: dict = {} if m[2] is None else {"byte": int(m[2])} | ({} if m[3] is None else {"bytes": int(m[3])})
        if spec.get("bytes") == 0:
            raise SystemExit("%s: at least one byte" % text)
        word = raw = crosscheck.word(spec)

        def number(p: bytes) -> float | None:
            w = word(p)
            return None if w is None or len(w) > SHOW else int.from_bytes(w, "big")
    else:
        name, _, module = text.strip().partition("@")
        found = {(k, s["id"]): s for (tgt, did), ss in decode.index(sigs).items() for s in ss
                 if s["id"] == name and (not module or module.upper() == "%04X" % tgt) for k in ["%04X:%04X" % (tgt, did)]}
        if not found:
            raise SystemExit("%r is neither a signal of catalogue/signals.yaml nor MOD:DID[@byte[+bytes]]" % text)
        if len(found) > 1:
            raise SystemExit("%s is on several modules: %s" % (name, ", ".join(sorted("%s@%s" % (n, k[:4]) for k, n in found))))
        (key, _), sig = found.popitem()

        numeric = sources._is_number(sig)

        def word(p: bytes) -> bytes | None:
            return sources._word(sig, p)

        def raw(p: bytes) -> bytes | None:
            return sources._word({k: v for k, v in sig.items() if k != "bits"}, p)

        def number(p: bytes) -> float | None:
            return sources._number(sig, p) if numeric else None
    if identifier_key(key):
        raise SystemExit("%s is private or carries an identifier: its values are never read out" % key)
    return Ref(text.strip(), key, word, number, raw, numeric)


def _replies(runs: loader.Archive, ref: Ref) -> set[str]:
    """Every different reply of the reference's DID."""
    out = {r.value for w in runs.watches([ref.key], [ref.key]) for r in w.reads[ref.key] if analysis.payload(r.value) is not None}
    out |= {s.values[ref.key] for s in runs.snapshots([ref.key], [ref.key])}
    return out | {v for f in runs.scans([ref.key], [ref.key]) for _, v in f.reads[ref.key]}


def need_bytes(ref: Ref, replies: Iterable[str]) -> None:
    """SystemExit when no reply is long enough for the bytes that were asked for."""
    got = [bytes.fromhex(v) for v in replies]
    if got and all(ref.word(p) is None for p in got):
        raise SystemExit("%s: no reply reaches those bytes, the longest has %d" % (ref.text, max(map(len, got))))


def refuse_identifier(runs: loader.Archive, ref: Ref) -> None:
    """SystemExit when a reply of the DID reads as an identifier in text: some bytes of it would not look like one."""
    if any(decodes_to_identifier(v) for v in _replies(runs, ref)):
        raise SystemExit("%s reads as an identifier: its values are never read out" % ref.key)


def need_number(runs: loader.Archive, ref: Ref) -> None:
    """SystemExit with the reason when none of the reference's replies gives a number: "nothing found" would be wrong."""
    refuse_identifier(runs, ref)
    if not ref.numeric:
        raise SystemExit("%s is a state, not a number" % ref.text)
    replies = [bytes.fromhex(v) for v in _replies(runs, ref)]
    if not replies or any(ref.number(p) is not None for p in replies):
        return
    need_bytes(ref, [p.hex() for p in replies])
    longest = max(len(p) for p in replies)
    if longest <= SHOW:
        raise SystemExit("%s: every reply means \"not available\" (or is too short), so there is no number to compare" % ref.text)
    raise SystemExit("%s: a value of more than %d bytes is no number; name some of its %d bytes, as in %s@0+2" % (ref.text, SHOW, longest, ref.key))


@functools.lru_cache(1)
def _signals() -> list[dict]:
    """The catalogue, read once in each worker process."""
    return decode.load()


def names(sigs: list[dict]) -> dict[str, str]:
    """MOD:DID -> " [signal/C, signal/P]" for the catalogued ones."""
    out: dict[str, str] = {}
    for (tgt, did), ss in decode.index(sigs).items():
        got = list(dict.fromkeys("%s/%s" % (s["id"], s["confidence"]) for s in ss))
        out["%04X:%04X" % (tgt, did)] = " [%s%s]" % (", ".join(got[:3]), ", ..." if len(got) > 3 else "")
    return out


def shown(value: str) -> str:
    """A reply as printed: short ones only, and none that reads as an identifier."""
    if len(value) > 2 * SHOW:
        return "(%d bytes)" % (len(value) // 2)
    return "[hidden]" if decodes_to_identifier(value) or mask(value) != value else value


def num(x: float) -> str:
    text = "%d" % x if float(x).is_integer() and abs(x) < 1e15 else "%.5g" % x
    return text if mask(text) == text else "[number hidden]"


def _bytes(p: bytes) -> bytes:
    return p


def _age(w: loader.Watch) -> float:
    """Seconds two reads of one pass can be apart: a wide watch takes longer than DEFAULT_MAX_AGE to come round."""
    return max(crosscheck.DEFAULT_MAX_AGE, w.per_pass / sources.READS_PER_S)


def _changed(w: loader.Watch, ref: Ref) -> list[float]:
    """When the reference's own bytes changed, from one reply that has them to the next one; a reply too short for them is no change."""
    words = [(c.t, ref.word(bytes.fromhex(c.old)), ref.word(bytes.fromhex(c.new))) for c in w.changes(ref.key)]
    return [t for t, old, new in words if old is not None and new is not None and old != new]


# -- statistics ----------------------------------------------------------------
class Line(NamedTuple):
    n: int
    r: float | None
    slope: float | None
    intercept: float | None
    errors: list[float]   # sizes, sorted


def line(ab: list[tuple[float, float]]) -> Line:
    st = crosscheck.linear_stats([crosscheck.Pair(datetime.datetime.min, a, b, 0.0) for a, b in ab])
    m, c = st["slope"], st["intercept"]
    if m is None:
        return Line(len(ab), st["r"], m, c, [])
    noise = 1e-12 * max(abs(a) for a, _ in ab)     # what the arithmetic itself leaves
    return Line(len(ab), st["r"], m, c, sorted(e if e > noise else 0.0 for e in (abs(a - m * b - c) for a, b in ab)))


def ranks(xs: list) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    out = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2
        i = j + 1
    return out


def rank_r(xs: list, ys: list) -> float | None:
    """Spearman's rank correlation; None when either side stands still."""
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    a, b = ranks(xs), ranks(ys)
    m = (len(a) - 1) / 2
    sab = sum((x - m) * (y - m) for x, y in zip(a, b))
    return sab / math.sqrt(sum((x - m) ** 2 for x in a) * sum((y - m) ** 2 for y in b))


def by_chance(ab: collections.Counter) -> float:
    """The share of equal pairs if the two sides had nothing to do with each other; ab counts (a, b)."""
    left: collections.Counter = collections.Counter()
    right: collections.Counter = collections.Counter()
    for (a, b), n in ab.items():
        left[a] += n
        right[b] += n
    total = sum(left.values())
    return sum(n * right[v] for v, n in left.items()) / total ** 2 if total else 0.0


# -- pair ----------------------------------------------------------------------
class PairDay(NamedTuple):
    watch: list[tuple[float, float]]
    moved: dict[int, list[tuple[float, float]]]
    other: list[tuple[float, float]]            # snapshots and scans


def _pair_log(runs: loader.Archive, job: tuple) -> tuple[str, list, dict]:
    day, name, ta, tb, age = job
    a, b = (ref_of(x, _signals()) for x in (ta, tb))
    w = runs.watch(day, name, [a.key, b.key])
    got = [(p.t, p.a, p.b) for p in w.pairs(a.key, b.key, a.number, b.number, age)]
    moved: dict[int, list] = {}
    for later in LATER:
        for t, x, _ in got:
            v = w.at(b.key, t + later)
            y = b.number(bytes.fromhex(v)) if v is not None else None
            if y is not None:
                moved.setdefault(later, []).append((x, y))
    return day, [(x, y) for _, x, y in got], moved


def pair_days(runs: loader.Archive, a: Ref, b: Ref, max_age: float | None) -> tuple[dict[str, PairDay], int, int, int, int]:
    """Per day the pairs of (a, b), the logs that gave some, the logs that hold both but gave none, the reads in scans that carry a
    date without a time, and the scans that hold both but gave no pair."""
    files = runs.files("watch", [a.key, b.key])
    out: dict[str, PairDay] = {}
    used = untimed = far = 0
    for day, got, moved in runs.map(_pair_log, [(d, n, a.text, b.text, max_age) for d, n in files]):
        used += bool(got)
        d = out.setdefault(day, PairDay([], {}, []))
        d.watch.extend(got)
        for k, v in moved.items():
            d.moved.setdefault(k, []).extend(v)
    for s in runs.snapshots([a.key, b.key], [a.key, b.key]):
        x, y = a.number(bytes.fromhex(s.values[a.key])), b.number(bytes.fromhex(s.values[b.key]))
        if x is not None and y is not None:
            out.setdefault(s.day, PairDay([], {}, [])).other.append((x, y))
    if a.key[:4] == b.key[:4]:       # a scan file holds one module
        for f in runs.scans([a.key, b.key], [a.key, b.key]):
            untimed += sum(t is None for k in (a.key, b.key) for t, _ in f.reads[k])
            near = sources.Nearest([sources.Span(t, t, v) for t, v in f.reads[b.key] if t is not None])
            paired = not all(any(t is not None and x.number(bytes.fromhex(v)) is not None for t, v in f.reads[x.key]) for x in (a, b))
            for t, v in f.reads[a.key]:
                o = near(t, max_age or crosscheck.DEFAULT_MAX_AGE) if t is not None else None
                x, y = a.number(bytes.fromhex(v)), b.number(bytes.fromhex(o.value)) if o else None
                if x is not None and y is not None:
                    paired = True
                    out.setdefault(f.day, PairDay([], {}, [])).other.append((x, y))
            far += not paired
    return out, used, len(files) - used, untimed, far


def pair_report(runs: loader.Archive, a: Ref, b: Ref, max_age: float | None) -> list[str]:
    days, used, unused, untimed, far = pair_days(runs, a, b, max_age)
    out = ["a = %s, b = %s" % (a.text, b.text)]

    def describe(label: str, ab: list[tuple[float, float]]) -> list[str]:
        if not ab:
            return ["%s: none" % label]
        xs, ys = [x for x, _ in ab], [y for _, y in ab]
        rows = ["%s: %d; a %s to %s, b %s to %s; equal in %d" % (
            label, len(ab), num(min(xs)), num(max(xs)), num(min(ys)), num(max(ys)), sum(x == y for x, y in ab))]
        fit = line(ab)
        if fit.r is None or fit.slope is None or fit.intercept is None:
            return rows + ["  no line: %s" % ("fewer than three pairs" if fit.n < 3 else "one side stands still")]
        e = fit.errors
        rows.append("  a = %.6g * b %+.6g, r %.4f; error: middle %.4g, 95 %% within %.4g, largest %.4g" % (
            fit.slope, fit.intercept, fit.r, e[len(e) // 2], e[int(0.95 * (len(e) - 1))], e[-1]))
        ratio = sorted(x / y for x, y in ab if y)
        if len(ratio) == len(ab):
            rows.append("  a / b: middle %.5g, 90 %% from %.5g to %.5g" % (ratio[len(ratio) // 2], ratio[len(ratio) // 20], ratio[-1 - len(ratio) // 20]))
        return rows

    watch = [p for d in days.values() for p in d.watch]
    out += describe("passes in %d watch log(s)" % used, watch)
    for later in LATER:
        ab = [p for d in days.values() for p in d.moved.get(later, [])]
        r = line(ab).r
        if watch and r is not None:
            out.append("  moved: b read %d s later, r %.4f (%d pairs)" % (later, r, len(ab)))
    if unused:
        out.append("  %d log(s) hold both but gave no pair: one of them gave no value, or they are read too far apart in a pass" % unused)
    out += describe("snapshots and scans", [p for d in days.values() for p in d.other])
    if far:
        out.append("  %d scan(s) hold both but read them more than %g s apart" % (far, max_age or crosscheck.DEFAULT_MAX_AGE))
    if untimed:
        out.append("  %d read(s) in scans carry no time of day and were not paired" % untimed)
    if len(days) > 1:
        out.append("per day (passes):")
        for day in sorted(days):
            if days[day].watch:
                f = line(days[day].watch)
                text = "one side stands still" if f.n > 2 else "too few"
                if f.r is not None and f.slope is not None:
                    text = "r %.4f, slope %.5g, largest error %.4g" % (f.r, f.slope, f.errors[-1])
                out.append("  %s  %5d  %s" % (day, f.n, text))
    return out


# -- copies --------------------------------------------------------------------
Place = tuple[str, int, bool]  # MOD:DID, first byte, True when the bytes are reversed


class Tally(NamedTuple):
    words: dict[Place, collections.Counter]    # place -> (reference's bytes, the bytes there) -> pairs
    together: collections.Counter              # place -> changes of the reference it made too, to the same value
    changes: collections.Counter               # MOD:DID -> changes of the reference while both were paired
    own: set[bytes]                            # the values of the reference


def _places_of(key: str, pairs: list[tuple[bytes, bytes]]) -> set[Place]:
    """Where the reply held the reference's bytes at least once; pairs of (reference's bytes, whole reply)."""
    return {(key, i, turned) for ref, reply in set(pairs) for turned in (False, True) if not (turned and (len(ref) < 2 or ref == ref[::-1]))
            for i in _finds(reply, ref[::-1] if turned else ref)}


def _count(t: Tally, key: str, pairs: list[tuple[bytes, bytes]], places: Iterable[Place], changes: bool = False) -> None:
    for place in places:
        _, i, turned = place
        c = t.words.setdefault(place, collections.Counter())
        for ref, reply in pairs:
            w = reply[i:i + len(ref)]
            c[(ref, w[::-1] if turned else w)] += 1
        if changes:
            for (r0, p0), (r1, p1) in zip(pairs, pairs[1:]):
                if r0 != r1:
                    x0, x1 = (p[i:i + len(r1)][::-1 if turned else 1] for p in (p0, p1))
                    t.together[place] += x0 == r0 and x1 == r1
    if changes:
        t.changes[key] += sum(x[0] != y[0] for x, y in zip(pairs, pairs[1:]))


def _finds(reply: bytes, word: bytes) -> Iterable[int]:
    i = reply.find(word)
    while i >= 0:
        yield i
        i = reply.find(word, i + 1)


def _copies_log(runs: loader.Archive, job: tuple) -> Tally:
    """One log's pairs at `places`; None: at every place that held the reference's bytes at least once in this log."""
    day, name, text, places = job
    ref = ref_of(text, _signals())
    w = runs.watch(day, name, None if places is None else [ref.key, *(p[0] for p in places)])
    out = Tally({}, collections.Counter(), collections.Counter(), {x for s in w.spans(ref.key) if (x := ref.raw(bytes.fromhex(s.value))) is not None})
    for key in w.reads:
        if key != ref.key:
            got = [(p.a, p.b) for p in w.pairs(ref.key, key, ref.raw, _bytes)]
            if got:
                _count(out, key, got, _places_of(key, got) if places is None else [p for p in places if p[0] == key], changes=True)
    return out


class Copy(NamedTuple):
    equal: int
    n: int
    values: int       # different values that were equal
    chance: float

    @property
    def agreement(self) -> float:
        return (self.equal / self.n - self.chance) / (1 - self.chance) if self.n and self.chance < 1 else 0.0


def copy_of(c: collections.Counter) -> Copy:
    return Copy(sum(n for (a, b), n in c.items() if a == b), sum(c.values()), len({a for a, b in c if a == b}), by_chance(c))


def find_copies(runs: loader.Archive, ref: Ref) -> tuple[list[tuple[Place, Copy, Copy, int, int]], int, int, int, tuple[Place, Copy] | None]:
    """(place, in snapshots, in watch passes, changes made together, changes) of each copy, best first; the snapshots, logs and
    different values of the reference looked at; the best place that agrees too seldom, in the logs in which it ever did."""
    snap = Tally({}, collections.Counter(), collections.Counter(), set())
    pairs: dict[str, list[tuple[bytes, bytes]]] = {}
    own: set[bytes] = set()
    snaps = 0
    for s in runs.snapshots([ref.key]):
        w = ref.raw(bytes.fromhex(s.values[ref.key]))
        if w is None:
            continue
        snaps += 1
        own.add(w)
        for k, v in s.values.items():
            if k != ref.key:
                pairs.setdefault(k, []).append((w, bytes.fromhex(v)))
    for k, got in pairs.items():
        _count(snap, k, got, _places_of(k, got))
    files = runs.files("watch", [ref.key])

    def in_watches(jobs: list[tuple]) -> Tally:
        total = Tally({}, collections.Counter(), collections.Counter(), set())
        for t in runs.map(_copies_log, jobs):
            for place, c in t.words.items():
                total.words.setdefault(place, collections.Counter()).update(c)
            total.own.update(t.own)
            total.together.update(t.together)
            total.changes.update(t.changes)
        return total

    def good(c: Copy) -> bool:
        return need > 1 and c.values >= need and c.equal >= MIN_EQUAL and c.agreement >= (HALF if c.values >= MANY else AGREE)

    # First where the bytes ever met, then those places in every log: one where they never met speaks against a copy.
    met = in_watches([(d, n, ref.text, None) for d, n in files])
    own |= met.own
    need = min(MIN_VALUES, len(own))
    maybe = sorted({p for t in (snap, met) for p, c in t.words.items() if good(copy_of(c))})
    holding: dict[tuple[str, str], list[Place]] = {}
    for p in maybe:
        for f in runs.files("watch", [ref.key, p[0]]):
            holding.setdefault(f, []).append(p)
    watch = in_watches([(d, n, ref.text, ps) for (d, n), ps in sorted(holding.items())])
    out = []
    for place in maybe:
        a, b = (copy_of(t.words.get(place, collections.Counter())) for t in (snap, watch))
        if good(a) or good(b):
            out.append((place, a, b, watch.together[place], watch.changes[place[0]]))
    out.sort(key=lambda x: (-max(x[1].agreement, x[2].agreement), -x[1].values - x[2].values, x[0]))
    seldom = max(((c.agreement, p, c) for t in (snap, met) for p, w in t.words.items() if (c := copy_of(w)).equal >= MIN_EQUAL and c.values >= need),
                 key=lambda x: x[0], default=None)
    return out, snaps, len(files), len(own), (seldom[1], seldom[2]) if seldom and seldom[0] >= WORTH and need > 1 else None


def copies_report(runs: loader.Archive, ref: Ref, sigs: list[dict], top: int) -> list[str]:
    got, snaps, logs, values, seldom = find_copies(runs, ref)
    label = names(sigs)
    out = ["%s: %d different value(s) in %d snapshot(s) and %d watch log(s)" % (ref.text + label.get(ref.key, ""), values, snaps, logs)]
    if not values:
        return out + ["it is in no snapshot or watch log (scans are not searched)"]
    if values < 2:
        return out + ["it never changed, so nothing can be told from equal values"]
    out.append("%d place(s) hold the same bytes (agreement from %g, or %g with %d different values)" % (len(got), AGREE, HALF, MANY))
    if not got and seldom:
        (key, i, turned), c = seldom
        out.append("  the nearest agrees too seldom: %s byte %d%s, %d of %d equal where they ever met, by chance %.0f%%" % (
            key, i, " (bytes reversed)" if turned else "", c.equal, c.n, 100 * c.chance))
    for (key, i, turned), a, b, together, changes in got[:top]:
        parts = ["%s %d of %d equal, %d values, by chance %.0f%%" % (what, c.equal, c.n, c.values, 100 * c.chance) for what, c in (("snapshots:", a), ("passes:", b)) if c.n]
        out.append("  %s byte %d%s%s  %s%s" % (key, i, " (bytes reversed)" if turned else "", label.get(key, ""), "; ".join(parts),
                                              "; changed with it at %d of %d changes" % (together, changes) if changes else ""))
    return out + (["  %d more (--top)" % (len(got) - top)] if len(got) > top else [])


# -- findseries ----------------------------------------------------------------
class Fit(NamedTuple):
    worst: float      # largest error as a share of the series' range
    key: str
    off: int
    size: int
    kind: str         # "big", "little", with "signed"
    slope: float
    intercept: float
    n: int
    largest: float
    moved: float | None


def fit_of(xs: list, ys: list[float], least: int, distinct: int) -> tuple[float, float, float, float] | None:
    """(largest error / range of ys, slope, intercept, largest error) of ys = slope * xs + intercept."""
    if len(xs) < least or len(set(xs)) < distinct or len(set(ys)) < distinct:
        return None
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    m = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    if not m:
        return None
    e = max(abs(y - my - m * (x - mx)) for x, y in zip(xs, ys))
    return e / (max(ys) - min(ys)), m, my - m * mx, e


def _places(key: str, rows: list[tuple[float, bytes]], least: int, distinct: int) -> Iterable[tuple[int, int, str, list[int], list[float]]]:
    """(offset, bytes, kind, numbers, series) of every place that changes enough; rows: (series value, reply) in time order."""
    if len({p for _, p in rows}) < distinct:
        return
    longest = max(len(p) for _, p in rows)
    for size in WIDTHS:
        for off in range(longest - size + 1):
            part = [(y, p[off:off + size]) for y, p in rows if len(p) >= off + size]
            if len(part) < least or len({w for _, w in part}) < distinct:
                continue
            ys = [y for y, _ in part]
            for order in ("big", "little") if size > 1 else ("big",):
                xs = [int.from_bytes(w, order) for _, w in part]     # type: ignore[arg-type]
                yield off, size, order, xs, ys
                half = 1 << (8 * size - 1)
                if min(xs) < half <= max(xs):
                    yield off, size, order + " signed", [x - 2 * half if x >= half else x for x in xs], ys


def _search(job: tuple) -> tuple[list[Fit], list[int]]:
    """The places of one DID that fit, and how many fit the series turned round by each quarter."""
    key, rows, least, distinct, worst = job
    out, turned = [], [0, 0, 0]
    for off, size, kind, xs, ys in _places(key, rows, least, distinct):
        n = len(xs)
        for q in (1, 2, 3):
            k = q * n // 4
            f = fit_of(xs, ys[k:] + ys[:k], least, distinct)
            turned[q - 1] += f is not None and f[0] <= worst
        f = fit_of(xs, ys, least, distinct)
        if f is not None and f[0] <= worst:
            k = max(1, n // 4)
            m = fit_of(xs[:-k], ys[k:], 3, 2)
            out.append(Fit(f[0], key, off, size, kind, f[1], f[2], n, f[3], m[0] if m else None))
    return out, turned


def ref_series(runs: loader.Archive, ref: Ref, max_age: float) -> Callable[[loader.Snapshot], float | None]:
    """The reference's value for a snapshot: its own, else the one read nearest in time within max_age."""
    spans = [s for w in runs.watches([ref.key], [ref.key]) for s in w.spans(ref.key)]
    spans += [sources.Span(s.t, s.t, s.values[ref.key]) for s in runs.snapshots([ref.key], [ref.key]) if s.t is not None]
    spans += [sources.Span(t, t, v) for f in runs.scans([ref.key], [ref.key]) for t, v in f.reads[ref.key] if t is not None]
    near = sources.Nearest(spans)

    def value(s: loader.Snapshot) -> float | None:
        v = s.values.get(ref.key)
        if v is None and s.t is not None:
            got = near(s.t, max_age)
            v = got.value if got else None
        return ref.number(bytes.fromhex(v)) if v is not None else None
    return value


def timed_series(values: Sequence[tuple[float, float]], max_age: float) -> Callable[[loader.Snapshot], float | None]:
    """The value given nearest in time to a snapshot, within max_age."""
    values = sorted(values, key=lambda x: x[0])
    ts = [t for t, _ in values]

    def value(s: loader.Snapshot) -> float | None:
        at = s.t
        if at is None or not ts:
            return None
        i = bisect.bisect_left(ts, at)
        t, v = min(values[max(i - 1, 0):i + 1], key=lambda x: abs(x[0] - at))
        return v if abs(t - at) <= max_age else None
    return value


def standing_series(rows: Sequence[tuple[float, float | None]], max_age: float) -> Callable[[loader.Snapshot], float | None]:
    """An outside measure for a snapshot. Its rows are changes, so a value stands until the next row, up to sources.STANDS. The source
    can lag the car: a snapshot nearer to the next different number, that one within max_age, has no certain value."""
    ts = [t for t, _ in rows]

    def value(s: loader.Snapshot) -> float | None:
        i = bisect.bisect_right(ts, s.t) if s.t is not None else 0
        if s.t is None or not i or s.t - ts[i - 1] > sources.STANDS:
            return None
        change = next((t for t, v in itertools.islice(rows, i, None) if v not in (None, rows[i - 1][1])), None)
        if change is not None and change - s.t <= min(max_age, s.t - ts[i - 1]):
            return None
        return rows[i - 1][1]
    return value


def file_series(path: str, max_age: float) -> tuple[Callable[[loader.Snapshot], float | None], Callable[[], list[int]]]:
    """Values from a file, a line each: an ISO time with its offset, or a snapshot's file name (* and ? allowed), then a number. The
    second function gives the lines no snapshot has used."""
    timed: list[tuple[float, float]] = []
    named: list[tuple[str, float, int]] = []
    lines: dict[float, int] = {}
    used: set[int] = set()
    day_of: dict[int, str] = {}     # line with a plain file name -> the day it was used for
    with open(path, encoding="utf-8") as f:
        for n, text in enumerate(f, 1):
            part = text.split("#")[0].split()
            if not part:
                continue
            try:
                what, value = part[0], float(part[1])
                if len(part) != 2 or not math.isfinite(value):
                    raise ValueError
                if re.match(r"\d{4}-?\d\d-?\d\dT", what):
                    at = datetime.datetime.fromisoformat(what)
                    if at.tzinfo is None:
                        raise ValueError
                    if at.timestamp() in lines:
                        raise SystemExit("%s line %d: the same time as line %d" % (path, n, lines[at.timestamp()]))
                    timed.append((at.timestamp(), value))
                    lines[at.timestamp()] = n
                else:
                    named.append((what, value, n))
            except (ValueError, IndexError):
                raise SystemExit("%s line %d: a time with its offset or a snapshot's name, then a number" % (path, n))
    which = timed_series([(t, lines[t]) for t, _ in timed], max_age)
    by_line = {lines[t]: v for t, v in timed}

    def value_of(s: loader.Snapshot) -> float | None:
        for pattern, v, n in named:
            file = os.path.basename(s.name)
            if any(fnmatch.fnmatchcase(x, pattern) for x in (s.name, s.name[:-5], "%s/%s" % (s.day, file[5:-5]), file, file[:-5], file[5:-5])):    # with or without snap- and .json
                used.add(n)
                if not re.search(r"[/*?\[]", pattern) and day_of.setdefault(n, s.day) != s.day:
                    raise SystemExit("%s line %d: %s is there on %s and on %s: write DAY/%s" % (path, n, pattern, day_of[n], s.day, pattern))
                return v
        line_no = which(s)
        if line_no is None:
            return None
        used.add(int(line_no))
        return by_line[int(line_no)]
    return value_of, lambda: sorted({*lines.values(), *(n for _, _, n in named)} - used)


def find_series(runs: loader.Archive, value: Callable[[loader.Snapshot], float | None], skip: str = "", least: int = LEAST, distinct: int = DISTINCT,
                worst: float = WORST) -> tuple[list[Fit], list[int], int, list[float], int, int]:
    """(fits, best first; places that fit the series turned round; DIDs searched; the series; DIDs in too few snapshots; snapshots
    without a value of the series)."""
    rows: dict[str, list[tuple[float, float, bytes]]] = {}
    series = []
    without = 0
    for s in runs.snapshots():
        y = value(s)
        if y is None:
            without += 1
            continue
        series.append(y)
        for k, v in s.values.items():
            if k != skip:
                rows.setdefault(k, []).append((s.t if s.t is not None else datetime.datetime.fromisoformat(s.day + "T00:00+00:00").timestamp(), y, bytes.fromhex(v)))
    jobs = [(k, [(y, p) for _, y, p in sorted(v, key=lambda x: x[0])], least, distinct, worst) for k, v in rows.items() if len(v) >= least]
    if len(jobs) < loader.POOL_FROM:
        got = [_search(j) for j in jobs]
    else:
        with ProcessPoolExecutor(min(loader.WORKERS, os.cpu_count() or 1)) as pool:
            got = list(pool.map(_search, jobs, chunksize=16))
    return (sorted(f for fits, _ in got for f in fits), [sum(t[q] for _, t in got) for q in range(3)], len(jobs), series, len(rows) - len(jobs), without)


def series_report(name: str, found: tuple[list[Fit], list[int], int, list[float], int, int], sigs: list[dict], top: int, least: int, distinct: int, worst: float) -> list[str]:
    fits, turned, dids, series, few, without = found
    lacking = ["%d other snapshot(s) had no value of it, or none near enough in time" % without] if without else []
    label = names(sigs)
    if len(series) < least or len(set(series)) < distinct:
        return ["%s: %d snapshot(s) have a value, %d different; at least %d and %d are needed" % (name, len(series), len(set(series)), least, distinct), *lacking]
    # One DID often fits at several places (the low byte of a word, a wider word): the best one stands for it.
    best: dict[str, list[Fit]] = {}
    for f in fits:
        best.setdefault(f.key, []).append(f)
    out = ["%s: %d snapshots, %d different values, %s to %s; %d DIDs searched%s" % (name, len(series), len(set(series)), num(min(series)), num(max(series)), dids,
                                                                                               ", %d are in too few of them" % few if few else ""),
           *lacking, "%d DID(s) follow it with every error within %g %% of its range (%d places)" % (len(best), 100 * worst, len(fits))]
    for f, *more in list(best.values())[:top]:
        out.append("  %s byte %d, %d %s%s%s  series = %.5g * it %+.5g; %d snapshots, largest error %.3g (%.1f %%), moved %s%s" % (
            f.key, f.off, f.size, "byte" if f.size == 1 else "bytes", "" if f.size == 1 and f.kind == "big" else " " + f.kind, label.get(f.key, ""), f.slope, f.intercept, f.n,
            f.largest, 100 * f.worst, "%.0f %%" % (100 * f.moved) if f.moved is not None else "-", "; %d more place(s)" % len(more) if more else ""))
    if len(best) > top:
        out.append("  %d more (--top)" % (len(best) - top))
    return out + ["the series turned round by a quarter, a half and three quarters fits %d, %d and %d places" % tuple(turned)]


# -- refsweep ------------------------------------------------------------------
class Part(NamedTuple):
    """What one log adds for one reference."""
    seconds: dict[bytes, float]                                             # per value of the reference
    changes: int
    co: dict[str, tuple[int, float, int]]                                   # DID -> together, expected, its changes
    level: dict[str, tuple[list[float], list[bytes], frozenset[int] | None]]    # DID -> the reference's numbers, the replies, the bytes that are the reference
    states: dict[str, dict[bytes, tuple[dict[str, float], int]]]            # DID -> state -> (seconds per value, episodes)
    beside: set[str]                                                        # every DID the log reads
    reach: dict[str, int]                                                   # the longest reply of a DID whose replies differ in length
    failed: dict[str, int]                                                  # DID -> lines of the log that give no value: refused, or no answer


class Shape(NamedTuple):
    at: tuple[int, ...]      # the bytes that differ between the replies of a DID, or are missing in some
    mixed: bool              # replies of several lengths
    gone: frozenset[int] = frozenset()      # those of them that are the same wherever they are there


Moves = dict[str, Shape]     # by DID
STILL = Shape((), False)


def _moving(replies: Iterable[bytes]) -> tuple[bytes, set[int], set[int]]:
    """(the longest reply, the bytes that differ between them, those that are missing in some)."""
    replies = list(dict.fromkeys(replies))
    first = max(replies, key=len, default=b"")      # every other one is compared with it over its whole length
    differ: set[int] = set()
    for p in replies:
        if p != first[:len(p)]:
            differ |= {j for j, (x, y) in enumerate(zip(p, first)) if x != y}
    return first, differ, set(range(min(map(len, replies), default=0), len(first)))


def _moves_log(runs: loader.Archive, job: tuple[str, str]) -> dict[str, tuple[bytes, set[int], dict[int, str], set[int]]]:
    w = runs.watch(*job)
    out = {}
    for k, rs in w.reads.items():
        values = {r.value for r in rs if analysis.payload(r.value) is not None}
        if values:
            first, differ, _ = _moving(map(bytes.fromhex, sorted(values)))
            out[k] = (first, differ, _suspect(values), {len(v) // 2 for v in values})
    return out


def _all_moves(runs: loader.Archive, logs: list[tuple[str, str]], snaps: list[loader.Snapshot]) -> tuple[Moves, set[str]]:
    """(the bytes that move, over all these logs and snapshots; the DIDs that hold an identifier)."""
    firsts: dict[str, set[bytes]] = {}
    moves: dict[str, set[int]] = {}
    sizes: dict[str, set[int]] = {}
    suspect: dict[str, dict[int, str]] = {}
    known = names(_signals())
    for got in runs.map(_moves_log, logs):
        for k, (first, own, private, long) in got.items():
            sizes.setdefault(k, set()).update(long)
            firsts.setdefault(k, set()).add(first)
            moves.setdefault(k, set()).update(own)
            suspect.setdefault(k, {}).update(private)
    for s in snaps:
        for k, v in s.values.items():
            if v and (p := bytes.fromhex(v)) not in firsts.setdefault(k, set()):
                firsts[k].add(p)
                sizes.setdefault(k, set()).add(len(p))
                suspect.setdefault(k, {}).update(_suspect([v]))
    out = {}
    for k, ps in firsts.items():
        if ps and max(sizes[k]) > 1:
            differ = moves.get(k, set()) | _moving(sorted(ps))[1]
            missing = set(range(min(sizes[k]), max(sizes[k])))
            out[k] = Shape(tuple(sorted(differ | missing)), len(sizes[k]) > 1, frozenset(missing - differ))
        elif ps:
            out[k] = STILL
    return out, {k for k, n in suspect.items() if _may_identify(n, k in known)}


def channels(key: str, size: int, shape: Shape) -> dict[str, tuple[int, int]]:
    """The numbers of a reply of `size` bytes that are compared, as (first byte, bytes): the whole of one of up to 4 bytes, each byte that moves and
    each 2-byte word that holds one; replies of each length by themselves where a DID has several. A long one that never moves gives its first
    byte: it was compared, and stands still."""
    whole = "%s (%d bytes)" % (key, size) if shape.mixed else key
    out = {whole: (0, size)} if 0 < size <= 4 else {}
    at = [i for i in shape.at if i < size]
    out.update({"%s byte %d" % (key, i): (i, 1) for i in at or ((0,) if size > 4 else ())})
    if at and (size > 2 or shape.mixed):
        out.update({"%s byte %d-%d" % (key, i, i + 1): (i, 2) for i in sorted({j for i in at for j in (i - 1, i)}) if 0 <= i < size - 1})
    return out


LOW = " low byte first"
PLACE = re.compile(r"(\S+)(?: byte (\d+)(-\d+)?| \((\d+) bytes\))?(%s)?" % LOW)


def _worth(rows: list[tuple]) -> list[tuple]:
    """Without the 2-byte words that go no better with the reference than one of their own bytes, and the parts that go no better than the whole.
    A number read low byte first has to go better than the same bytes read high byte first and than each byte alone (its last byte nearly
    sets the order); then it stands in place of the first, and of a part that goes less well than a whole reply read so."""
    got = {m.groups(): round(abs(x[1]), 3) for x in rows if (m := PLACE.match(x[0]))}

    def beaten(x: tuple) -> bool:
        key, i, more, size, low = PLACE.match(x[0]).groups()   # type: ignore[union-attr]
        mine = round(abs(x[1]), 3)
        over: list[tuple] = [(key, None, None, None, None)] if i else []
        over += [(key, str(int(i) + j), None, None, None) for j in (0, 1)] if more else []
        if low:
            over += [(key, i, more, size, None)]
            over += [(key, None, None, None, LOW)] if i else [(key, str(j), None, None, None) for j in range(4)]
        return any(mine <= got.get(k, 0) for k in over) or not low and any(mine < got.get(k, 0) for k in {(key, i, more, size, LOW), (key, None, None, None, LOW)})
    def turn(x: tuple) -> int:
        return 2 if LOW not in x[0] else 1 if " byte " in x[0].partition(LOW)[0] else 0
    for now in range(3):      # first the whole replies read low byte first, then such parts, then the rest: one that is not listed stands in no other's place
        rows = [x for x in rows if turn(x) != now or not beaten(x)]
        kept = {PLACE.match(x[0]).groups() for x in rows}   # type: ignore[union-attr]
        got = {k: r for k, r in got.items() if k in kept or k[4] is None}
    return rows


def _telling(rows: list[tuple], values: dict[str, int]) -> list[tuple]:
    """Of a whole reply and its bytes those that say something by themselves: a byte with fewer values than the whole, and the whole unless
    such a byte tells the states apart as well. A counter in the reply makes every one of it different, and so the whole fit by chance."""
    rows = [x for x in rows if " " not in x[0] or values[x[0]] < values.get(x[0][:9], math.inf)]
    best: dict[str, float] = {}
    for k, pure, _ in rows:
        if " " in k:
            best[k[:9]] = max(pure, best.get(k[:9], 0))
    return [x for x in rows if " " in x[0] or round(x[1], 3) > round(best.get(x[0], 0), 3)]


def _judge(bad: Iterable[str], good: Iterable[str], wholes: bool = False) -> tuple[int, int, int]:
    """(DIDs of which no part is in `good`, parts of the others that are in `bad`, those others). wholes: a whole reply is such a part too."""
    fine = {k[:9] for k in good}
    parts = [k for k in bad if k[:9] in fine and (wholes or " " in k)]
    return len({k[:9] for k in bad} - fine), len(parts), len({k[:9] for k in parts})


def _packed_digits(value: str) -> bool:
    """Digits packed two to a byte: a run of 8 with the noughts beside it, 7 of them from the first to the last that is not 0, or 7 and a
    filler f that makes the bytes full. Its single bytes would pass any test. Eight zero bytes or more are padding, not part of a number."""
    parts = re.split(rb"\x00{8,}", bytes.fromhex(value))
    if any(len(run.strip("0")) >= 7 for p in parts for run in re.findall(r"\d{8,}", "00%s00" % p.hex())):
        return True
    runs = (m for p in parts for m in re.finditer(r"(?<![\df])f*(\d{7,})f*(?![\df])", p.hex()))
    return any(len(m[1]) % 2 == 1 and len(m[1].strip("0")) >= 7 and "f" in m[0] and (m.start(1) % 2 == 0 or m.start(1) > m.start()) and (m.end(1) % 2 == 0 or m.end(1) < m.end()) for m in runs)


def _suspect(values: Iterable[str]) -> dict[int, str]:
    """The different replies that are not empty (all 00 or all ff), by checksum: "text" reads as an identifier, "packed" holds packed digits."""
    return {zlib.crc32(v.encode()): "text" if decodes_to_identifier(v) else "packed" if _packed_digits(v) else ""
            for v in values if v.strip("0") and v.lower().strip("f")}


def _may_identify(replies: dict[int, str], known: bool = False) -> bool:
    """One reply that reads as an identifier is enough; packed digits in at least half, since a measurement has some by chance, and not in a
    DID with a catalogued signal (known): what it holds has been read."""
    kinds = collections.Counter(replies.values())
    return kinds["text"] > 0 or not known and 0 < len(replies) <= 2 * kinds["packed"]


def _own_bytes(ref: Ref, size: int) -> set[int]:
    """The bytes of a reply of this size that the reference is made of."""
    low, high = ref.raw(bytes(i % 256 for i in range(size))), ref.raw(bytes(i // 256 for i in range(size)))
    return {a + 256 * b for a, b in zip(low or b"", high or b"")}


def _others(ref: Ref, size: int, shape: Shape) -> tuple[Shape, frozenset[int]]:
    """(the shape of the reference's own DID without the reference, the bytes that are the reference): the rest of its reply is compared
    like any other."""
    mine = frozenset(_own_bytes(ref, size))
    return Shape(tuple(i for i in shape.at if i not in mine), True, shape.gone - mine), mine


class Entry(NamedTuple):
    """The numbers of the reference in one log, or in the snapshots, and the replies of another DID read beside them."""
    day: str
    numbers: list[float]
    replies: list[bytes]
    mine: frozenset[int] | None = None      # of the reference's own DID: the bytes that are the reference


class Column(NamedTuple):
    """One number of the replies, in every entry that has it."""
    channel: str
    size: int                # bytes
    numbers: list[float]     # of the reference
    ranks: list[float]       # of those, centred
    own: list[int]           # high byte first
    days: int
    ends: list[int]          # where each entry ends


def columns(key: str, entries: list[Entry], shape: Shape) -> Iterable[Column]:
    """channels() of all these replies. Those that only some replies are long enough for have only the rows of these."""
    where: dict[str, tuple[int, int]] = {}
    groups: dict[str, list[tuple[int, frozenset[int] | None]]] = {}
    for size, mine in dict.fromkeys((len(r), e.mine) for e in entries for r in e.replies):
        left = shape if mine is None else Shape(tuple(i for i in shape.at if i not in mine), True)
        for ch, (first, n) in channels(key, size, left).items():
            if mine is None or " byte " in ch and left.at and not mine & set(range(first, first + n)):
                where[ch] = first, n
                groups.setdefault(ch, []).append((size, mine))
    same: dict[tuple, list[str]] = {}
    for ch, which in groups.items():
        same.setdefault(tuple(which), []).append(ch)
    for have, chs in same.items():
        xs: list[float] = []
        replies: list[bytes] = []
        ends, days = [0], set()
        for e in entries:
            rows = [(x, r) for x, r in zip(e.numbers, e.replies) if (len(r), e.mine) in have]
            if rows:
                xs += [x for x, _ in rows]
                replies += [r for _, r in rows]
                ends.append(len(xs))
                days.add(e.day)
        middle = (len(xs) - 1) / 2
        rx = [x - middle for x in ranks(xs)]
        for ch in chs:
            first, n = where[ch]
            yield Column(ch, n, xs, rx, [r[first] for r in replies] if n == 1 else [int.from_bytes(r[first:first + n], "big") for r in replies], len(days), ends)


def _signed(y: int, size: int) -> int:
    return y - (1 << 8 * size) if y >> 8 * size - 1 else y


def _turned(y: int, size: int) -> int:
    return int.from_bytes(y.to_bytes(size, "big"), "little")


def best_r(c: Column) -> list[tuple[str, float, Callable[[int], int]]]:
    """(channel, rank correlation, how its number is made of the one read high byte first), for each byte order; signed or not, whichever goes better. Empty when either stands still."""
    each: dict[int, list[float]] = {}        # number -> how often, sum of the reference's ranks there
    for x, y in zip(c.ranks, c.own):
        got = each.setdefault(y, [0, 0.0])
        got[0] += 1
        got[1] += x
    varies = math.sumprod(c.ranks, c.ranks)
    if len(c.own) < 3 or len(each) < 2 or varies <= 0:
        return []

    def r_of(order: Callable[[int], int]) -> float:
        below = top = bottom = 0.0
        for y in sorted(each, key=order):
            n, total = each[y]
            rank = below + (n - 1) / 2 - (len(c.own) - 1) / 2
            below += n
            top += total * rank
            bottom += n * rank * rank
        return top / math.sqrt(varies * bottom)
    out = []
    for name, turn in (("", lambda y: y), (LOW, lambda y: _turned(y, c.size))) if c.size > 1 else (("", lambda y: y),):
        ys = {turn(y) for y in each}
        r, how, half = r_of(turn), turn, 1 << 8 * c.size - 1
        if min(ys) < half <= max(ys):
            def both(y: int, turn: Callable[[int], int] = turn) -> int:
                return _signed(turn(y), c.size)
            if abs(other := r_of(both)) > abs(r):
                r, how, name = other, both, name + " signed"
        out.append((c.channel + name, r, how))
    return out


def _level_job(job: tuple[str, list[Entry], Shape, int]) -> tuple[list[tuple], list[str], list[str]]:
    """(the numbers that go with the reference, those there was enough of to judge, those there was too little of) of one DID."""
    key, entries, shape, need_days = job
    out, judged, thin = [], [], []
    for c in columns(key, entries, shape):
        if c.days < need_days or len(c.own) < RANK_N:
            thin.append(c.channel)
            continue
        judged.append(c.channel)
        for name, r, how in best_r(c):
            if abs(r) >= RANK_MIN:
                alone = [x for i, j in zip(c.ends, c.ends[1:]) if j - i >= 8 and (x := rank_r(c.numbers[i:j], [how(y) for y in c.own[i:j]])) is not None]
                out.append((name, r, len(c.own), c.days, sum(x * r > 0 for x in alone), len(alone)))
    return out, judged, thin


def _sweep_log(runs: loader.Archive, job: tuple) -> dict[str, Part]:
    day, name, refs, as_number, moves = job
    w = runs.watch(day, name)
    sigs = _signals()
    out = {}
    polled = max(1.0, w.seconds())
    changed = {k: [c.t for c in w.changes(k)] for k in w.reads}
    reach = {k: max((len(s.value) // 2 for s in w.spans(k)), default=0) for k in w.reads if moves.get(k, STILL).mixed}
    failed = {k: n for k, rs in w.reads.items() if (n := sum(analysis.payload(r.value) is None for r in rs))}
    for text in refs:
        ref = ref_of(text, sigs)
        spans = _stretches(w, ref)
        if not spans:
            continue
        part = Part({}, 0, {}, {}, {}, {k for k in w.reads if k != ref.key and w.spans(k)}, reach, failed)
        for a, b, x, _ in spans:
            part.seconds[x] = part.seconds.get(x, 0.0) + b - a
        own = _changed(w, ref)
        rest, mine = _others(ref, max(len(s.value) // 2 for s in w.spans(ref.key)), moves.get(ref.key, STILL))
        for k in w.reads:
            same = k == ref.key
            at = (rest if same else moves.get(k, STILL)).at
            if same and not at:
                continue
            ts = changed[k]
            if own and ts:
                meet = Meetings(own, ts, _apart(w, ref.key, k), polled)
                if not same:
                    part.co[k] = (*meet.of(range(len(ts))), len(ts))
                by_byte: dict[int, list[int]] = {}
                for n, c in enumerate(w.changes(k)):
                    old, new = bytes.fromhex(c.old), bytes.fromhex(c.new)
                    for i in at:
                        if old[i:i + 1] != new[i:i + 1]:
                            by_byte.setdefault(i, []).append(n)
                for i, which in by_byte.items():
                    part.co["%s byte %d" % (k, i)] = (*meet.of(which), len(which))
            if as_number[text]:
                if len(part.seconds) > 1:
                    both = [(ref.number(b), b) for s in w.spans(k) for b in [bytes.fromhex(s.value)]] if same else [(p.a, p.b) for p in w.pairs(ref.key, k, ref.number, _bytes)]
                    if kept := [(x, b) for x, b in both if x is not None]:
                        part.level[k] = [x for x, _ in kept], [b for _, b in kept], mine if same else None
            else:
                met = _overlaps(spans, w.spans(k))
                if not same:
                    part.states[k] = _held(met, [s.value for s in w.spans(k)])
                replies = [bytes.fromhex(s.value) for s in w.spans(k)]
                for i in at:
                    part.states["%s byte %d" % (k, i)] = _held(met, [b[i:i + 1].hex() for b in replies])      # "": the reply is too short to have it
        out[text] = part._replace(changes=len(own))
    return out


def _apart(w: loader.Watch, a: str, b: str) -> Callable[[float], float]:
    """Seconds from a's read to b's in a pass at time t (0 when that is more than a pass)."""
    starts, gaps = [], []
    for lo, hi in w.watches():
        gap = w.apart(a, b, lo, hi)
        if gap is not None:
            starts.append(next(r.t for r in w.reads[a] if r.n >= lo))
            gaps.append(gap if abs(gap) <= _age(w) else 0.0)
    return lambda t: gaps[max(0, bisect.bisect_right(starts, t) - 1)] if gaps else 0.0


class Meetings:
    """Which changes of the reference (`own`) another DID changed at too (`other`), for all its changes or those of one byte. `apart`: _apart."""

    def __init__(self, own: list[float], other: list[float], apart: Callable[[float], float], polled: float):
        gaps = [apart(t) for t in own]
        width = 2 * CO_S + 1
        self.widths = collections.Counter(width + min(width, abs(g)) for g in gaps)
        self.polled = polled
        # for each shift: change of the other DID -> the changes of the reference it meets, one bit each
        self.meets = [[0] * len(other) for _ in (0, *MOVED)]
        for by, row in zip((0, *MOVED), self.meets):
            for n, (t, gap) in enumerate(zip(own, gaps)):
                for d in {0.0, gap}:
                    for i in range(bisect.bisect_left(other, t + by + d - CO_S), bisect.bisect_right(other, t + by + d + CO_S)):
                        row[i] |= 1 << n

    def of(self, which: Sequence[int]) -> tuple[int, float]:
        """(changes of the reference met by these changes of the other DID, the number expected without a link)."""
        first, *moved = (functools.reduce(int.__or__, map(row.__getitem__, which), 0).bit_count() for row in self.meets)
        rate = sum(n * min(1.0, len(which) * width / self.polled) for width, n in self.widths.items())
        return first, max(rate, sum(moved) / len(MOVED))


def _met(own: list[float], other: list[float], apart: Callable[[float], float], polled: float) -> tuple[int, float]:
    return Meetings(own, other, apart, polled).of(range(len(other)))


def _stretches(w: loader.Watch, ref: Ref) -> list[tuple[float, float, bytes, int]]:
    """(start, end, the reference's bytes, number of the stretch). A stretch goes on while those bytes stay the same, through changes in
    the rest of the reply and through a lost connection."""
    out: list[tuple[float, float, bytes, int]] = []
    starts = [s.start for s in w.segments if s.new]
    for s in w.spans(ref.key):
        x = ref.word(bytes.fromhex(s.value))
        if x is None:
            continue
        same = out and out[-1][2] == x and bisect.bisect_right(starts, out[-1][0]) == bisect.bisect_right(starts, s.start)
        out.append((s.start, s.end, x, out[-1][3] + (not same) if out else 0))
    return out


def _overlaps(ref: list[tuple[float, float, bytes, int]], other: list[sources.Span]) -> list[tuple[bytes, int, float, int]]:
    """(state, number of the stretch, seconds, number of the other DID's span) of each piece of time in which both stood."""
    out = []
    i = j = 0
    while i < len(ref) and j < len(other):
        a, b, x, stretch = ref[i]
        s = other[j]
        lo, hi = max(a, s.start), min(b, s.end)
        if hi > lo:
            out.append((x, stretch, hi - lo, j))
        if b <= s.end:
            i += 1
        else:
            j += 1
    return out


def _held(met: list[tuple[bytes, int, float, int]], values: list[str]) -> dict[bytes, tuple[dict[str, float], int]]:
    """state -> (seconds the other DID held each value in it, stretches of the state in which it was read). `values`: of each of its spans."""
    seconds: dict[bytes, dict[str, float]] = {}
    seen: dict[bytes, set[int]] = {}
    for x, stretch, n, j in met:
        by = seconds.setdefault(x, {})
        by[values[j]] = by.get(values[j], 0.0) + n
        seen.setdefault(x, set()).add(stretch)
    return {x: (by, len(seen[x])) for x, by in seconds.items()}


def purity(by_state: dict[Any, dict[str, float]]) -> tuple[float, int]:
    """(how well a value tells the state, each state weighing the same; how many values): 1 when no value is seen in two states."""
    total = {x: sum(by.values()) for x, by in by_state.items()}
    values = {v for by in by_state.values() for v in by}
    best = sum(max(by.get(v, 0) / total[x] for x, by in by_state.items()) for v in values)
    return best / len(by_state), len(values)


class Swept(NamedTuple):
    ref: Ref
    number: bool
    logs: int
    days: dict[str, int]                         # day -> changes of the reference
    seconds: dict[bytes, float]
    co: list[tuple]                              # DID, together, expected, its changes, logs, days
    level: list[tuple]                           # channel, r, pairs, days, logs with the same sign, logs that can say
    states: list[tuple]                          # DID, purity, {state: (stretches, seconds per value)}
    snap_level: list[tuple]                      # channel, r, snapshots
    snap_states: list[tuple]                     # DID, purity, {state: Counter of values}
    thin: dict[str, Any]                         # section -> DIDs with too little data to be judged there, or _judge of them and their parts
    snaps: int                                   # snapshots that hold the reference
    held: int                                    # those and the ones whose reply does not reach its bytes
    need_days: int                               # days a correlation needs: RANK_DAYS, or 1 when one day was chosen
    hidden: set[str]                             # DIDs that may hold an identifier: their values are not shown
    gone: dict[str, frozenset[int]]              # DID -> its bytes that differ only in being there or not
    failed: tuple[int, int, int, int]            # lines without a value: of the reference, of other DIDs beside it, those DIDs; reads in the snapshots that hold it


def _is_state(runs: loader.Archive, ref: Ref) -> bool:
    return not ref.numeric or len({ref.word(bytes.fromhex(v)) for v in _replies(runs, ref)} - {None}) <= FEW


def sweep(runs: loader.Archive, refs: list[Ref], states: set[str] = frozenset(), numbers: set[str] = frozenset()) -> list[Swept]:  # type: ignore[assignment]
    """The reference sweep of each of `refs`. One of `states` or `numbers` is taken as such; the others by how many values they have."""
    as_number = {r.text: r.text in numbers or r.text not in states and not _is_state(runs, r) for r in refs}
    for r in refs:
        (need_number if as_number[r.text] else refuse_identifier)(runs, r)
    want: dict[tuple[str, str], list[str]] = {}
    for r in refs:
        for f in runs.files("watch", [r.key]):
            want.setdefault(f, []).append(r.text)
    snaps = list(runs.snapshots())
    moves, hidden = _all_moves(runs, sorted(want), snaps)
    items = [(d, n, texts, as_number, moves) for (d, n), texts in sorted(want.items())]
    parts: dict[str, list[tuple[str, Part]]] = {r.text: [] for r in refs}
    for (day, *_), got in zip(items, runs.map(_sweep_log, items)):
        for text, p in got.items():
            parts[text].append((day, p))
    return [_merged(r, as_number[r.text], parts[r.text], snaps, moves, hidden, min(RANK_DAYS, len(runs.days))) for r in refs]


def _merged(ref: Ref, number: bool, parts: list[tuple[str, Part]], snaps: list[loader.Snapshot], moves: Moves, hidden: set[str], need_days: int = RANK_DAYS) -> Swept:
    days: dict[str, int] = {}
    seconds: collections.Counter = collections.Counter()
    beside: dict[str, list[int]] = {}      # DID -> logs in which it was read and the reference changed, those changes
    reach: dict[str, list[tuple[int, int]]] = {}      # DID of several lengths -> (longest reply, changes of the reference) per log
    co: dict[str, list] = {}
    level: dict[str, list[Entry]] = {}
    failed: collections.Counter = collections.Counter()
    states: dict[str, dict[bytes, tuple[collections.Counter, list[int]]]] = {}
    for day, p in parts:
        days[day] = days.get(day, 0) + p.changes
        seconds.update(p.seconds)
        failed.update(p.failed)
        for k in p.beside:
            b = beside.setdefault(k, [0, 0])
            b[0] += p.changes > 0
            b[1] += p.changes
        for k, size in p.reach.items():
            reach.setdefault(k, []).append((size, p.changes))
        for k, (near, expected, own) in p.co.items():
            c = co.setdefault(k, [0, 0.0, 0, 0, set()])
            c[0] += near
            c[1] += expected
            c[2] += own
            if near:
                c[3] += 1
                c[4].add(day)
        for k, (xs, replies, mine) in p.level.items():
            level.setdefault(k, []).append(Entry(day, xs, replies, mine))
        for k, by_state in p.states.items():
            for x, (by, n) in by_state.items():
                total = states.setdefault(k, {}).setdefault(x, (collections.Counter(), [0]))
                total[0].update(by)
                total[1][0] += n
    co_out = sorted(((k, c[0], c[1], c[2], c[3], len(c[4])) for k, c in co.items()
                     if c[0] >= CO_MIN and c[3] >= CO_LOGS and c[0] >= CO_LIFT * c[1]), key=lambda x: (-x[1] / x[2] * min(x[1], 50), x[0]))
    whole = {x[0]: x[1] / x[3] for x in co_out if " " not in x[0]}      # the share of its own changes that come with the reference's
    co_out = [x for x in co_out if " " not in x[0] or x[1] / x[3] > 1.25 * whole.get(x[0][:9], 0)]
    short = []      # bytes that too few logs had a reply long enough for
    for k, logs in reach.items():
        for i in moves[k].at:
            seen = [n for size, n in logs if size > i and n]
            if k != ref.key and (len(seen) < CO_LOGS or sum(seen) < CO_MIN):
                short.append("%s byte %d" % (k, i))
    alone = [p.changes for _, p in parts if p.changes]
    if moves.get(ref.key, STILL).at:      # the rest of the reference's own reply, where each log that has it counts; + 257: the reference can end after the last byte that moves
        for i in _others(ref, max(moves[ref.key].at) + 257, moves[ref.key])[0].at:
            seen = [n for size, n in reach[ref.key] if size > i and n] if ref.key in reach else alone
            if len(seen) < CO_LOGS or sum(seen) < CO_MIN:
                short.append("%s byte %d" % (ref.key, i))
    jobs = [(k, entries, moves.get(k, STILL), need_days) for k, entries in level.items()]
    if len(jobs) < loader.POOL_FROM:
        ranked = [_level_job(j) for j in jobs]
    else:
        with ProcessPoolExecutor(min(loader.WORKERS, os.cpu_count() or 1)) as pool:
            ranked = list(pool.map(_level_job, jobs, chunksize=4))
    level_out = sorted(_worth([x for rows, _, _ in ranked for x in rows]), key=lambda x: (-round(abs(x[1]), 3), -x[2], x[0]))
    judged = {ch for _, chs, _ in ranked for ch in chs}
    thin: dict[str, Any] = {"co": _judge([*(k for k, (n, changes) in beside.items() if n < CO_LOGS or changes < CO_MIN), *short], [k for k, (n, changes) in beside.items() if n >= CO_LOGS and changes >= CO_MIN]), "level": _judge([*beside, *(ch for _, _, chs in ranked for ch in chs)], judged)}
    told: dict[str, int] = {}      # channel -> its values
    state_out = []
    for k, totals in states.items():
        twice = {x: (count[0], dict(held)) for x, (held, count) in totals.items() if count[0] >= 2}
        if len(twice) > 1:
            pure, values = purity({x: held for x, (_, held) in twice.items()})
            told[k] = values
            if 2 <= values <= PURE_VALUES and pure >= (PURE_2 if len(twice) == 2 else PURE_N):
                state_out.append((k, pure, twice))
    state_out = _telling(state_out, told)
    state_out.sort(key=lambda x: (-round(x[1], 3), x[0]))
    thin["states"] = _judge([*beside, *(set(states) - set(told))], told)
    snap_level, snap_states, thin["snap"], snap_many = _in_snapshots(ref, number, snaps, moves)
    thin["many"], thin["snap many"] = _too_many(told, PURE_VALUES), snap_many
    return Swept(ref, number, len(parts), days, dict(seconds), co_out, level_out, state_out, snap_level, snap_states, thin,
                 sum(_usable(ref, number, x) for x in snaps), sum(ref.key in x.values for x in snaps), need_days, hidden, {k: x.gone for k, x in moves.items() if x.gone},
                 (failed[ref.key], sum(n for k, n in failed.items() if k != ref.key), sum(k != ref.key for k in failed), sum(x.failed for x in snaps if ref.key in x.values)))


def _too_many(told: dict[str, int], most: int) -> tuple[int, int, int]:
    """_judge of those with more than `most` values. A part that stands still says nothing for its DID."""
    return _judge([k for k, n in told.items() if n > most], [k for k, n in told.items() if 2 <= n <= most], wholes=True)


def _usable(ref: Ref, number: bool, s: loader.Snapshot) -> bool:
    p = bytes.fromhex(s.values.get(ref.key, ""))
    return (ref.number(p) if number else ref.word(p)) is not None


def _in_snapshots(ref: Ref, number: bool, snaps: list[loader.Snapshot], moves: Moves) -> tuple[list[tuple], list[tuple], tuple, tuple]:
    beside: dict[str, list[Entry]] = {}
    held: dict[str, dict[bytes, collections.Counter]] = {}
    for s in snaps:
        p = bytes.fromhex(s.values.get(ref.key, ""))
        x = ref.number(p) if number else ref.word(p)
        if x is None:
            continue
        rest, mine = _others(ref, len(p), moves.get(ref.key, STILL))
        for k, v in s.values.items():
            same = k == ref.key
            if number:
                rows = beside.setdefault(k, [])
                own = mine if same else None
                if not rows or rows[-1].mine != own:
                    rows.append(Entry("", [], [], own))
                rows[-1].numbers.append(x)   # type: ignore[arg-type]
                rows[-1].replies.append(bytes.fromhex(v))
            else:
                if not same:
                    held.setdefault(k, {}).setdefault(x, collections.Counter())[v] += 1   # type: ignore[arg-type]
                for i in (rest if same else moves.get(k, STILL)).at:
                    held.setdefault("%s byte %d" % (k, i), {}).setdefault(x, collections.Counter())[v[2 * i:2 * i + 2]] += 1   # type: ignore[arg-type]
    found = []
    enough: dict[str, bool] = {}
    for k, entries in beside.items():
        for c in columns(k, entries, moves.get(k, STILL)):
            many = len(set(c.own))
            enough[c.channel] = len(c.own) >= SNAP_N and len(set(c.numbers)) > 1 and (many >= DISTINCT or many == 1)
            if len(c.own) >= SNAP_N and many >= DISTINCT:
                found += [(name, r, len(c.own)) for name, r, _ in best_r(c) if abs(r) >= RANK_MIN]
    states = []
    told: dict[str, int] = {}
    for k, by_state in held.items():
        twice = {x: c for x, c in by_state.items() if sum(c.values()) >= 2}
        enough[k] = len(twice) > 1
        if len(twice) > 1:
            pure, values = purity({x: dict(c) for x, c in twice.items()})
            told[k] = values
            if 2 <= values <= SNAP_VALUES and pure >= (SNAP_PURE_2 if len(twice) == 2 else SNAP_PURE_N):
                states.append((k, pure, twice))
    return (sorted(_worth(found), key=lambda x: (-round(abs(x[1]), 3), -x[2], x[0])), sorted(_telling(states, told), key=lambda x: (-round(x[1], 3), x[0])),
            _judge([k for k, x in enough.items() if not x], [k for k, x in enough.items() if x]), _too_many(told, SNAP_VALUES))


THERE = "there"


def _once(rows: list[tuple], gone: dict[str, frozenset[int]]) -> list[tuple]:
    """Bytes that some replies of a DID are too short for and that are the same in all others say one thing: how long the reply is. Those with the
    same figures give one row."""
    def alike(x: Any) -> Any:
        if isinstance(x, dict):
            return tuple((k, alike(v)) if isinstance(k, bytes) else (k and THERE, v) for k, v in sorted(x.items()))
        return tuple(map(alike, x)) if isinstance(x, tuple) else x

    def named(x: Any) -> Any:
        if isinstance(x, dict):
            return {k if isinstance(k, bytes) or not k else THERE: named(v) for k, v in x.items()}
        return tuple(map(named, x)) if isinstance(x, tuple) else x
    groups: dict[tuple, list[tuple]] = {}
    for n, x in enumerate(rows):
        m = PLACE.match(x[0])
        groups.setdefault((m[1], alike(x[1:])) if m and m[2] and int(m[2]) in gone.get(m[1], ()) else (n,), []).append(x)
    out = []
    for key, same in groups.items():
        if len(same) > 1:
            at = sorted(int(x[0].split()[-1]) for x in same)
            runs = [[i for _, i in g] for _, g in itertools.groupby(enumerate(at), key=lambda q: q[1] - q[0])]
            out.append(("%s bytes %s, missing in some replies and else the same" % (key[0], ", ".join("%d-%d" % (r[0], r[-1]) if len(r) > 1 else str(r[0]) for r in runs)), *named(same[0][1:])))
        else:
            out.append(same[0])
    return out


def sweep_report(found: list[Swept], sigs: list[dict], top: int) -> list[str]:
    label = names(sigs)

    def tag(channel: str) -> str:
        return channel + label.get(channel[:9], "")

    def state(s: Swept, x: bytes) -> str:
        """A state as printed: some bytes of a reply that may be an identifier are not shown."""
        return "[hidden]" if s.ref.key in s.hidden else shown(x.hex())

    def values(by: dict[str, float], unit: str, hide: bool) -> str:
        most = sorted(by.items(), key=lambda x: (-x[1], x[0]))
        return ", ".join("%s %d%s" % ("absent" if not v else THERE if v == THERE else "[hidden]" if hide and len(v) <= 2 * SHOW else shown(v), n, unit) for v, n in most[:3]) + (", +%d" % (len(most) - 3) if len(most) > 3 else "")

    def section(out: list[str], title: str, rows: list[str], thin: int | tuple[int, int, int], needs: str, many: tuple[int, int, int] = (0, 0, 0), most: int = 0) -> None:
        def some(n: int | tuple[int, int, int], what: str) -> list[str]:
            dids, parts, of = (n, 0, 0) if isinstance(n, int) else n
            both = ["%d DIDs" % dids] * bool(dids) + ["%d part(s) of %d %sDIDs" % (parts, of, "other " if dids else "")] * bool(parts)
            return ["%s %s" % (" and ".join(both), what)] if both else []
        why = some(thin, "not judged: under %s" % needs) + some(many, "left out: more than %d different replies" % most)
        out.append("%s: %s%s" % (title, len(rows) or "none", " (%s)" % "; ".join(why) if why else ""))
        out.extend("  " + r for r in rows[:top])
        if len(rows) > top:
            out.append("  %d more (--top)" % (len(rows) - top))

    out: list[str] = []
    for s in found:
        out += ["", "== %s (%s)" % (s.ref.text + label.get(s.ref.key, ""), "a number" if s.number else "a state")]
        out.append("read in %d watch log(s) on %d day(s) and in %d snapshot(s); changed %d time(s), on %d day(s)" % (
            s.logs, len(s.days), s.snaps, sum(s.days.values()), sum(n > 0 for n in s.days.values())))
        dates = [(d, n) for d, n in sorted(s.days.items()) if n]
        if len(dates) > 1:
            out.append("changes per day: " + ", ".join("%s %d" % x for x in dates[-DATES:]) + (", %d day(s) before" % (len(dates) - DATES) if len(dates) > DATES else ""))
        if s.held > s.snaps:
            out.append("%d more snapshot(s) hold a reply that gives no value of the reference" % (s.held - s.snaps))
        refused, beside, dids, in_snaps = s.failed
        if refused or beside or in_snaps:
            out.append("times a read gave no value (refused or no answer; a log has one line however long it lasts), not compared: %d of the reference and %d of %d other DIDs in those logs, %d in those snapshots" % (refused, beside, dids, in_snaps))
        out.append("compared: whole replies and each byte of them that moves%s" % ("; numbers of up to 4 bytes as a whole reply and of 1 or 2 inside one, high byte first and low byte first" if s.number else ""))
        if s.ref.word(b"\xff" * 256) != s.ref.raw(b"\xff" * 256):
            out.append("the other bits of the reference's own bytes are not compared")
        if not s.number:
            out.append("values: " + ", ".join("%s %d s" % (state(s, x), n) for x, n in sorted(s.seconds.items(), key=lambda x: -x[1])))
        section(out, "change with it", ["%s: %d of its changes, %.1f expected, in %d log(s) on %d day(s); %d changes of its own" % (tag(k), near, e, logs, days, own)
                                        for k, near, e, own, logs, days in _once(s.co, s.gone)], s.thin["co"], "%d logs or %d changes of the reference" % (CO_LOGS, CO_MIN))
        if s.number:
            section(out, "rise and fall with it", ["%s: r %.3f over %d passes on %d day(s); the same way in %d of %d single logs" % (tag(ch), r, n, days, same, logs)
                                                   for ch, r, n, days, same, logs in s.level], s.thin["level"], "%d passes or %d day(s) in which it changed" % (RANK_N, s.need_days))
            section(out, "the same, in snapshots", ["%s: r %.3f over %d" % (tag(ch), r, n) for ch, r, n in s.snap_level], s.thin["snap"],
                    "%d snapshots, %d different values or 2 of the reference" % (SNAP_N, DISTINCT))
        else:
            section(out, "tell its states apart", ["%s: %.2f; %s" % (tag(k), p, " | ".join("%s (%d times): %s" % (state(s, x), n, values(by, " s", k[:9] in s.hidden)) for x, (n, by) in sorted(st.items())))
                                                   for k, p, st in _once(s.states, s.gone)], s.thin["states"], "two states seen twice", s.thin["many"], PURE_VALUES)
            section(out, "the same, in snapshots", ["%s: %.2f; %s" % (tag(k), p, " | ".join("%s: %s" % (state(s, x), values(by, "", k[:9] in s.hidden)) for x, by in sorted(st.items())))
                                                    for k, p, st in _once(s.snap_states, s.gone)], s.thin["snap"], "two states seen twice", s.thin["snap many"], SNAP_VALUES)
    return out[1:]


# -- the commands --------------------------------------------------------------
def _archive(args) -> loader.Archive:
    from .cli import analysis_days
    return loader.Archive(days=analysis_days(args) if args.date or args.since else None)


def input_notes(runs: loader.Archive) -> list[str]:
    """What of the input could not be used."""
    out = list(runs.problems)
    if runs.unparsed:
        worst = sorted(runs.unparsed_in.items(), key=lambda x: (-x[1], x[0]))
        out.append("%d line(s) of the files read were not understood: %s%s" % (
            runs.unparsed, ", ".join("%s %d" % x for x in worst[:3]), " and %d more file(s)" % (len(worst) - 3) if len(worst) > 3 else ""))
    if runs.copies:
        out.append("%d log(s) left out as copies: %s" % (len(runs.copies), ", ".join("%s/%s" % x for x in sorted(runs.copies)[:3])))
    return out


def _show(runs: loader.Archive, lines: list[str]) -> None:
    print("\n".join([*lines, *input_notes(runs)]))


def _max_age(args) -> None:
    if args.max_age is not None and args.max_age <= 0:
        raise SystemExit("--max-age is a number of seconds above 0")


def cmd_pair(args) -> None:
    sigs = decode.load()
    a, b = ref_of(args.a, sigs), ref_of(args.b, sigs)
    if a.key == b.key:
        raise SystemExit("a and b are the same DID: they are always read together")
    _max_age(args)
    runs = _archive(args)
    for r in (a, b):
        need_number(runs, r)
    _show(runs, pair_report(runs, a, b, args.max_age))


def cmd_copies(args) -> None:
    sigs = decode.load()
    ref = ref_of(args.ref, sigs)
    runs = _archive(args)
    need_bytes(ref, _replies(runs, ref))
    _show(runs, copies_report(runs, ref, sigs, args.top))


def cmd_findseries(args) -> None:
    sigs = decode.load()
    if (args.ref is None) == (args.values is None):
        raise SystemExit("give a reference, an outside measure or --values FILE, one of them")
    if args.least < 3 or args.distinct < 2 or not 0 < args.worst < 100:
        raise SystemExit("--least is at least 3, --distinct at least 2, --worst a percentage")
    _max_age(args)
    runs = _archive(args)
    skip = ""
    notes: list[str] = []
    unused: Callable[[], list[int]] = list
    if args.values is not None:
        try:
            name = args.values
            value, unused = file_series(args.values, args.max_age or crosscheck.OUTSIDE_MAX_AGE)
        except OSError as e:
            raise SystemExit("%s: %s" % (args.values, e.strerror))
    elif sources.OUTSIDE_NAME.fullmatch(args.ref):
        outside = runs.outside()
        rows = outside.values
        if args.ref in outside.mixed:
            raise SystemExit("%s is given in more than one unit: not compared" % args.ref)
        if outside.bad:
            notes.append("%d line(s) of outside.jsonl could not be used" % outside.bad)
        if args.ref not in rows:
            raise SystemExit("; ".join(["no outside measure %s; there is %s" % (args.ref, ", ".join(sorted(rows)) or "none"), *notes]))
        name, value = args.ref, standing_series(rows[args.ref], args.max_age or crosscheck.OUTSIDE_MAX_AGE)
    else:
        ref = ref_of(args.ref, sigs)
        need_number(runs, ref)
        name, skip, value = ref.text, ref.key, ref_series(runs, ref, args.max_age or 60)
    found = find_series(runs, value, skip, args.least, args.distinct, args.worst / 100)
    if left := unused():
        notes.append("%d line(s) of the file were used for no snapshot: %s%s" % (len(left), ", ".join(map(str, left[:10])), ", ..." if len(left) > 10 else ""))
    _show(runs, series_report(name, found, sigs, args.top, args.least, args.distinct, args.worst / 100) + notes)


def cmd_refsweep(args) -> None:
    sigs = decode.load()
    refs = list({r.text: r for r in (ref_of(x, sigs) for x in args.refs)}.values())
    runs = _archive(args)
    kinds = {r.text for r in refs}
    _show(runs, sweep_report(sweep(runs, refs, kinds if args.state else frozenset(), kinds if args.number else frozenset()), sigs, args.top))  # type: ignore[arg-type]


def add_commands(sub) -> None:
    def add(name: str, fn: Callable, text: str):
        s = sub.add_parser(name, help=text + " (offline)")
        s.add_argument("--date", help="only this run day")
        s.add_argument("--since", help="only run days from this one on")
        s.set_defaults(fn=fn)
        return s
    what = "a signal id (id@MODULE), MOD:DID or MOD:DID@byte+bytes"
    s = add("pair", cmd_pair, "two readings paired by polling pass, with the line through them")
    s.add_argument("a", help=what)
    s.add_argument("b", help=what)
    s.add_argument("--max-age", type=float, help="seconds apart within a pass at most (default: one pass, at least %g)" % crosscheck.DEFAULT_MAX_AGE)
    s = add("copies", cmd_copies, "other DIDs that hold the same bytes as a reading")
    s.add_argument("ref", help=what)
    s.add_argument("--top", type=int, default=40, help="lines shown (default %(default)s)")
    s = add("findseries", cmd_findseries, "every place in the snapshots that follows a reading, an outside measure or values from a file")
    s.add_argument("ref", nargs="?", help=what + ", or an outside measure such as app.odometer")
    s.add_argument("--values", metavar="FILE", help="lines of TIME NUMBER or SNAPSHOT-NAME NUMBER")
    s.add_argument("--max-age", type=float, help="seconds between a snapshot and the value taken for it (default 60 for a reading, 3600 for the others)")
    s.add_argument("--least", type=int, default=LEAST, help="snapshots needed (default %(default)s)")
    s.add_argument("--distinct", type=int, default=DISTINCT, help="different values needed (default %(default)s)")
    s.add_argument("--worst", type=float, default=100 * WORST, help="largest error in %% of the series' range (default %(default)g)")
    s.add_argument("--top", type=int, default=40, help="DIDs shown (default %(default)s)")
    s = add("refsweep", cmd_refsweep, "what changes with a reading, follows it or tells its states apart, over all runs")
    s.add_argument("refs", nargs="+", help=what)
    kind = s.add_mutually_exclusive_group()
    kind.add_argument("--state", action="store_true", help="take the references as states (default: those with at most %d values)" % FEW)
    kind.add_argument("--number", action="store_true", help="take them as numbers")
    s.add_argument("--top", type=int, default=40, help="lines shown per section (default %(default)s)")
