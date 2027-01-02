"""`p4 ledger`: every marked test, the DIDs polled during it and what each did at its steps. Offline, read-only.

Marks come from sources.load_marks (marks.jsonl and local/session-log.md, tool-written ones left out). All times are UTC.

Tests. Marks up to TEST_GAP apart are one test, unless the word they open with ("vents round 2: ...", used by two marks or
more) changes. A mark that reports or starts something (NOTE) is shown with the test, marked as a note, but is no step: what
changed at it counts for no step.

Steps. A mark is written either as the step is asked for (spoken steps, always) or after it was done, and nothing in it says
which. So for each test the changes between two marks vote: nearer the mark before them, or the one after (a change is taken as
made half a pass before it was read; marks within a pass of each other have no vote). The majority decides for the whole
test, the vote is printed, and --marks-written overrides it. A step's time runs from its mark to the next
one, or from the previous mark to its own, AFTER (60) seconds at most. A step counts for a DID only if its value was read at both
ends of that time; when polling began or ended inside it, only a change that was seen counts. The value before and the value at
the end are compared, so a value read on the way there does not matter; one that left and came back inside the step (a button)
counts once each way. Where a test marked before its steps runs into one marked after them, the time between is halved.

Fields. Each catalogued signal's bytes, the bits of them it does not name, and every other byte by itself. A direction is a
change (old -> new), or, when that gives more, the value a step with the same words always ended at ("to 04": a position reached
from different places). Two steps with other words that end at the same value are not added together. When neither gives as much, it is up or down: the words of a step after
which it always rose, and those after which it always fell (a number that never ends at the same value twice).

What is lacking. AGENTS.md's Confirmed rule asks for the same change at two marked steps, in both directions. For the pair of
changes nearest to that, each direction seen fewer than twice in this test is listed, with the step that made it, and the steps
at which the value was already there (no change, so no evidence). The same change at the steps of other tests is listed beside
it and not added: another action may have made it. A field that only ever rose is taken as a count and lacks nothing here.
It counts steps only: whether the change also comes by itself is shown (changes at no step), and the grade stays a decision.

A watch writes only changes, so after its last line nothing proves that it was still polling: a step after that is listed as
not read, and a DID whose last line came up to TEST_GAP before a test as perhaps polled. A narrow watch needs one busy DID to
show that a value stood still.
"""
import bisect
import collections
import datetime
import json
import math
import os
import re
from collections.abc import Callable
from typing import Any, NamedTuple

from . import analysis, crosscheck, sources
from .privacy import decodes_to_identifier, identifier_key, mask

TEST_GAP = 600
ASIDE = 3            # marks
AFTER, BEFORE = sources.AFTER, sources.BEFORE
WANTED = 2           # marked steps each direction needs
SHOWN = 40           # fields listed per test without --all
BUSY = 0.6           # a field that flips about at more than this share of BUSY_FROM or more steps follows no single one
BUSY_FROM = 3
CLOSE = 0.6          # a vote with more than this share against it is called close
REACT = 15           # least seconds of polling after a mark that show that nothing happened
MAX_PATH = 12        # values kept per step
WAYS = ("after", "before")
HALF = "/"           # added to a way: up to halfway to the mark of another test

SPEAKER = re.compile(r"^(?:owner|user|claude|driver)\b(?: \d\d:\d\d(?::\d\d)?(?:\.\d+)?)?:? +(?=\S)", re.I)
PREFIX = re.compile(r"^([A-Za-z][\w+/.-]*)((?: [\w+/.()#-]+){0,5}): +(?=\S)")
PROMPT = re.compile(r"^prompt step \d+(?: round \d+)?: ")
SPOKEN = re.compile(r"^prompt step .*: (?:now|release)$")
NOTE = re.compile(
    r"\bp4-run\b|\b(?:watch|snapshots?|suite|phase|baseline|runner|list)\b(?: [\w-]+){0,2} (?:start(?:s|ed|ing)?|stop(?:s|ped)?|ends?|ended|done|over|running|queued)\b"
    r"|\btests?\b(?: \d+-\d+)? start\b|\btests?\b(?: [\w-]+){0,2} (?:started|starting|stopped|ends?|ended|done|over)\b"
    r"|\b(?:starting|started|stopped) .*\bwatch\b|\bbaseline\b|\bresult\b|\bcorrection\b|\bdo not count\b|\bignore\b|\bwent wrong\b|\bcut short\b|\bcut before now\b"
    r"|\bno change seen\b|\bchanged before now\b|\brelease not heard\b|, (?:he|she|they) (?:says?|said)\b", re.I)
SAID = re.compile(                                                          # who said or asked something: a note only when it comes first
    r"\b(?:says?|said|shows?|cannot see|reports?|reported|confirms?|(?<=: )confirmed|^confirmed|(?<!\w)(?:HA|app|owner|user)\b[\w -]{0,25} confirmed|asked?|asks|wants?|requesting|about to|notified|will check|gateway up)\b|\?$", re.I)
NUMBERED = re.compile(r"\b(?:pass|round|rep|call|step) \d+\b|\b\d(?:st|nd|rd|th)\b(?: (?:pass|time|round))?", re.I)
COUNTED = re.compile(r"\b(on|off|start|stop|open|opened|closed?|shut|lock|unlock|up|down) \d$", re.I)
TIME = re.compile(r"~?\b\d\d:\d\d(?::\d\d)?(?:\.\d+)?\b")
KEY = re.compile(r"^[0-9A-Fa-f]{4}:[0-9A-Fa-f]{4}$")
STAMP = re.compile(rb"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)")


class Mark(NamedTuple):
    t: float
    text: str
    label: str      # what was done, without the test's name, the round and remarks: the same for each repeat
    note: bool
    test: int


class Test(NamedTuple):
    name: str
    first: int      # its marks are marks[first:last + 1]
    last: int


class Outcome(NamedTuple):
    step: int                   # index of the mark
    path: tuple[str, ...]       # hex values from just before the step to its end, repeats left out


NOT_A_NAME = {"result", "results", "note", "correction", "observed", "ha", "now", "read-only"}


# -- marks into tests --------------------------------------------------------
def split_mark(text: str) -> tuple[str, str]:
    """(name of the test the mark opens with, or "", and the rest)."""
    if m := PROMPT.match(text):
        return "prompt", text[m.end():]
    rest = SPEAKER.sub("", text, count=1)
    m = PREFIX.match(rest)
    if m and not rest[m.end() - 1:].startswith("//"):
        return m[1].lower(), SPEAKER.sub("", rest[m.end():], count=1)
    return "", rest


def label_of(rest: str) -> str:
    x = re.sub(r"\([^()]*\)", " ", rest.split(";")[0])
    x = NUMBERED.sub(" ", TIME.sub(" ", x))
    x = re.sub(r": now$", "", x)
    x = " ".join(re.sub(r"[^\w%+.>/-]+", " ", x).split()).strip(" .-").lower()
    return COUNTED.sub(r"\1", x)


def tests_of(steps: list[tuple[float, str]]) -> tuple[list[Mark], list[Test]]:
    marks: list[Mark] = []
    tests: list[Test] = []
    used = collections.Counter(split_mark(text)[0] for _, text in steps)  # a word before a colon once is prose, not a name
    name = ""
    first = 0
    for i, (t, text) in enumerate(steps):
        word, rest = split_mark(mask(text))     # before anything is cut out of it: half an identifier no longer matches
        if used[word] < 2 or word in NOT_A_NAME:
            word = ""
        if i and (t - marks[-1].t > TEST_GAP or word and name and word != name):
            tests.append(Test(name or marks[first].label, first, i - 1))
            first, name = i, ""
        name = name or word
        marks.append(Mark(t, text, label_of(rest), _is_note(text), len(tests)))
    if marks:
        tests.append(Test(name or marks[first].label, first, len(marks) - 1))
    joined: list[Test] = []
    for test in tests:  # a few marks about something else in the middle of a test do not cut it in two
        for back in (2, 1):
            if (len(joined) >= back and joined[-back].name == test.name and marks[test.first].t - marks[test.first - 1].t <= TEST_GAP
                    and (back == 1 or joined[-1].last - joined[-1].first < ASIDE and marks[joined[-1].first].t - marks[joined[-2].last].t <= TEST_GAP)):
                test = Test(test.name, joined[-back].first, test.last)
                del joined[-back:]
                break
        joined.append(test)
    return [m._replace(test=n, label=label) for n, test in enumerate(joined)
            for m, label in zip(marks[test.first:test.last + 1], _repeats([m.label for m in marks[test.first:test.last + 1]]))], joined


def _repeats(labels: list[str]) -> list[str]:
    """The labels without the numbers of rounds: "fwd 1, aft 1, fwd 2, aft 2", words that each count 1, 2, ... in turn with others."""
    count: dict[str, list[int]] = {}
    split = [re.fullmatch(r"(.*\D) (\d{1,2})", x) for x in labels]
    for m in split:
        if m:
            count.setdefault(m[1], []).append(int(m[2]))
    rounds = {x for x, ns in count.items() if len(ns) > 1 and ns == list(range(1, len(ns) + 1))}
    turns = [m[1] for m in split if m and m[1] in rounds]
    rounds -= {a for a, b in zip(turns, turns[1:]) if a == b}     # twice running: levels ("speed 1, speed 2"), not rounds
    return [m[1] if m and m[1] in rounds and len(rounds) > 1 else x for x, m in zip(labels, split)]


# -- one watch log -----------------------------------------------------------
class Wanted(NamedTuple):
    marks: list[Mark]
    keys: frozenset[str]        # DIDs whose steps are wanted; empty: every one but the clocks and event logs
    known: frozenset[str]       # catalogued DIDs: wanted even if they are such a clock or log


def _is_note(text: str) -> bool:
    head = re.sub(r"\([^()]*\)", " ", text).split(";")[0]
    return text.endswith("(taken back)") or not SPOKEN.match(text) and bool(NOTE.search(head) or SAID.search(re.split(r",| - ", head)[0]) or head.rstrip().endswith("?"))


def _span(path: str) -> tuple[float, float] | None:
    """First and last time of a log whose lines carry a date and offset; None when it has to be read to know."""
    with open(path, "rb") as f:
        head = STAMP.match(f.readline())
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - 4096))
        tail = [m for line in f.read().split(b"\n") if (m := STAMP.match(line))]
    if not head or not tail:
        return None
    a, b = (sources.epoch(analysis.utc_naive(x[0].decode())) for x in (head, tail[-1]))
    return a, b


def _bounds(marks: list[Mark], i: int, way: str, lag: dict[int, float]) -> tuple[float, float]:
    """The time a step's change is looked for in. lag: mark -> seconds of a pass at it, so that one step ends where the next begins."""
    t = marks[i].t
    if way.startswith("after"):
        last = min(t + AFTER, marks[i + 1].t - BEFORE if i + 1 < len(marks) else t + AFTER)
        return t - BEFORE, min(last, (t + marks[i + 1].t) / 2) if way.endswith(HALF) else last

    def end(k: int) -> float:  # a change made before the mark can be read up to a pass after it
        one_pass = lag.get(k, 0)
        return marks[k].t + min(one_pass, (marks[k + 1].t - marks[k].t) / 2 if k + 1 < len(marks) else one_pass)
    first = max(t - AFTER, end(i - 1) if i else t - AFTER)
    return max(first, (marks[i - 1].t + t) / 2) if way.endswith(HALF) else first, end(i)


def _half(marks: list[Mark], i: int, way: str) -> bool:
    """Whether the mark on the side where this way looks belongs to another test."""
    k = i + 1 if way.startswith("after") else i - 1
    return 0 <= k < len(marks) and marks[k].test != marks[i].test


def _way(marks: list[Mark], i: int, way: dict[int, str]) -> str:
    """How a mark is read, given how each test is: shared time with a test read the other way is halved."""
    w = way[marks[i].test]
    return w + HALF if _half(marks, i, w) and way[marks[i + 1 if w == "after" else i - 1].test] != w else w


def read_watch(want: Wanted, item: tuple[str, str]) -> dict:
    """{"polled": {test: {DID}}, "steps": {way: {DID: [Outcome]}}, "votes": {test: [after, before]}, "changes": {DID: [(time, old, new)]},
    "pass": {test: seconds}, "lag": {mark: seconds}, "quiet": {test: {DID: time of the log's last line}}, "clocks": {test: {DID left out}}, "unparsed": lines}
    of one log; the changes only while a test was going on. The votes are over every DID, whichever are wanted."""
    day, path = item
    out: dict[str, Any] = {"name": "%s/%s" % (day, os.path.basename(path)), "polled": {}, "steps": {w + h: {} for w in WAYS for h in ("", HALF)}, "votes": {},
                           "changes": {}, "pass": {}, "lag": {}, "quiet": {}, "clocks": {}, "unparsed": 0}
    marks = want.marks
    times = [m.t for m in marks]
    span = _span(path)
    if span and bisect.bisect_left(times, span[0] - AFTER) == bisect.bisect_right(times, span[1] + TEST_GAP):
        return out
    st: dict = {}
    with open(path) as f:
        rs = analysis.readings(f, datetime.date.fromisoformat(day), st, utc=True)
    out["unparsed"] = st["unparsed"]
    every = {r.key for r in rs if not hidden(r.key)}
    clocks = {k for k in every if analysis.is_noise(k) and k not in want.known}
    keys = every & want.keys if want.keys else every - clocks
    runs, seqs = sources._timeline(rs, st["break_info"], every, st["paced"])
    if not runs.runs:
        return out
    lo = bisect.bisect_left(times, runs.runs[0][0] - AFTER)
    hi = bisect.bisect_right(times, runs.runs[-1][1] + AFTER)
    for m in marks[bisect.bisect_right(times, runs.runs[-1][1]):bisect.bisect_right(times, runs.runs[-1][1] + TEST_GAP)]:
        if not m.note:
            out["quiet"][m.test] = {k: runs.runs[-1][1] for k in keys}
    if lo == hi:
        return out
    began = [(sources.epoch(b[0]), st["paced"].get(b[0], b[3] / sources.READS_PER_S)) for b in st["break_info"] if b[3]]
    pass_at = _pass_at(began, st)
    lag = {i: pass_at(marks[i].t, began[0][1] if began else 0) for i in range(max(lo - 1, 0), hi)}
    # for a step that comes after its mark: of every pass until the next mark
    longest = {i: pass_at(marks[i].t, lag[i], marks[i].t, min(marks[i + 1].t if i + 1 < len(marks) else math.inf, marks[i].t + AFTER)) for i in range(lo, hi)}
    out["lag"] = {i: lag[i] for i in lag if runs.runs[0][0] - BEFORE <= marks[i].t <= runs.runs[-1][1] + BEFORE}
    votes: dict[int, list[int]] = collections.defaultdict(lambda: [0, 0])
    for key, seq in seqs.items():
        live = sources._live(seq, runs)
        at = [t for t, _, _ in seq]
        value = [p.hex() if p is not None else None for _, p, _ in seq]
        restarts = [t for t, _, text in seq if text == sources.RESTART]
        moves = [(at[k], value[k - 1], value[k]) for k in range(1, len(seq)) if None not in (value[k - 1], value[k]) and value[k] != value[k - 1]]
        for i in range(lo, hi):
            if sources._within(live, marks[i].t, BEFORE):
                if key in clocks and key not in keys:
                    out["clocks"].setdefault(marks[i].test, set()).add(key)
                if key not in keys:
                    continue
                out["polled"].setdefault(marks[i].test, set()).add(key)
                out["pass"][marks[i].test] = max(out["pass"].get(marks[i].test, 0), longest[i])
            for way in [w + h for w in WAYS for h in ("", HALF) if not h or _half(marks, i, w)]:
                o = None if marks[i].note or key not in keys else _outcome(marks, i, way, longest[i] if way.startswith("after") else lag[i], lag, runs, live, at, value, restarts)
                if o:
                    out["steps"][way].setdefault(key, []).append(o)
        by_test: dict[int, list[tuple[int, float, float]]] = {}
        for t, old, new in moves:
            i = bisect.bisect_right(times, t) - 1   # the mark before it
            since = t - times[i] if i >= 0 else AFTER + 1
            until = times[i + 1] - t if i + 1 < len(times) else AFTER + 1
            close = min(since, until) <= AFTER
            if key in keys and (close or 0 <= i < len(marks) - 1 and marks[i].test == marks[i + 1].test):
                out["changes"].setdefault(key, []).append((t, old, new))
            slow = pass_at(t, 0)
            made = t - slow / 2                                   # on average half a pass before it was read
            i = bisect.bisect_right(times, made) - 1
            since = made - times[i] if i >= 0 else AFTER + 1
            until = times[i + 1] - made if i + 1 < len(times) else AFTER + 1
            if 0 <= i < len(marks) - 1 and times[i + 1] - times[i] <= slow:
                continue                                          # marks so close that it may belong to either
            if min(since, until) <= AFTER and not marks[i if since < until else i + 1].note:
                by_test.setdefault(marks[i if since < until else i + 1].test, []).append((i, since, until))
        for test, got in by_test.items():
            steps = sum(m.test == test and not m.note for m in marks[lo:hi])
            if len(got) <= 2 * max(steps, 1):                    # one that changes all the time says nothing
                for i in {g[0] for g in got}:                    # one vote per DID between two marks: its first change
                    _, since, until = next(g for g in got if g[0] == i)
                    votes[test][since > until] += 1
    out["votes"] = dict(votes)
    return out


def _pass_at(began: list[tuple[float, float]], st: dict) -> Callable[..., float]:
    """The seconds of a pass at time t, or the second argument before the first watch. A watch with --gap or --timeout is taken by its own pass lines:
    the longest of those that ran between a and b (t, when not given) and the ones beside them, since one pass of missed reads says nothing about the rest
    of the log. Where no pass ended after those, the longest of all: the watch may have been stopped in a longer one."""
    slowed = {sources.epoch(t) for t in st["paced"]}
    starts = [t for t, _ in began]
    own: list[tuple[list[float], list[float]]] = [([], []) for _ in began]
    for p in st["passes"]:
        if (k := bisect.bisect_right(starts, sources.epoch(p.t)) - 1) >= 0:
            own[k][0].append(sources.epoch(p.t))
            own[k][1].append(p.seconds)

    def at(t: float, before: float, a: float | None = None, b: float | None = None) -> float:
        k = bisect.bisect_right(starts, t) - 1
        if k < 0:
            return before
        ends, secs = own[k]
        i, j = bisect.bisect_left(ends, t if a is None else a), bisect.bisect_left(ends, t if b is None else b)
        return max(secs[max(i - 1, 0):j + 2]) if starts[k] in slowed and j + 1 < len(ends) else began[k][1]
    return at


def _known(runs: sources.Runs, at: list[float], t: float) -> bool:
    """Whether the value held at t was read since polling last began: a resumed watch writes only what changed in the gap, a pass later."""
    k = runs.at(t)
    x = bisect.bisect_right(at, t) - 1
    return k is not None and x >= 0 and (at[x] >= runs.starts[k] or not runs.fresh(k, t))


def _outcome(marks: list[Mark], i: int, way: str, one_pass: float, lag: dict[int, float], runs: sources.Runs, live: sources.Spans, at: list[float], value: list,
             restarts: list[float]) -> Outcome | None:
    begin, finish = _bounds(marks, i, way, lag)
    way = way.removesuffix(HALF)
    a, b, t = begin, finish, marks[i].t
    k = bisect.bisect_right(live, (b, float("inf"))) - 1
    if k < 0:
        return None
    b = min(b, live[k][1])
    j = bisect.bisect_right(live, (a, float("inf"))) - 1
    if j < 0 or live[j][1] < a:                                   # polling began, or went on, inside the step
        j += 1
        a = live[j][0] if j < len(live) else b + 1
    if not _known(runs, at, a):
        n = runs.at(a)
        a = a if n is None else runs.starts[n] + runs.settle
    if not _known(runs, at, b) and (n := runs.at(b)):             # polling went on just before the end: what was read before the gap stands
        b = runs.runs[n - 1][1]
    # the step itself has to be covered: from its mark on, or up to it
    if a > t + BEFORE or b < t - (0 if way == "after" else one_pass) or a >= b or not _known(runs, at, b):
        return None
    x, y = bisect.bisect_right(at, a) - 1, bisect.bisect_right(at, b) - 1
    y = next((k for k in range(x + 1, y + 1) if value[k] is None and at[k] in restarts), y + 1) - 1  # a new watch: what was seen before it
    if x < 0 or value[x] is None:                                 # not read yet, or the read before the step failed
        return None
    path = [value[x]]
    for v in value[x + 1:y + 1]:
        if v is not None and v != path[-1]:
            path.append(v)
    if len(path) == 1 and (None in value[x:y + 1] or y + 1 < len(at) and at[y + 1] <= b):
        return None                                               # a failed read or a new watch may hide a change
    if len(path) == 1:                                            # no change: it must have been watched for long enough to say so
        if way == "after" and (a > t or b < max(t + one_pass, min(finish, t + REACT + one_pass))) or way == "before" and (a > begin or b < t + one_pass):
            return None                                           # marks closer together than a pass never show it
    return Outcome(i, tuple(path if len(path) <= MAX_PATH else path[:MAX_PATH - 1] + path[-1:]))


hidden = identifier_key


# -- all logs ----------------------------------------------------------------
class Ledger(NamedTuple):
    marks: list[Mark]
    tests: list[Test]
    log: dict | None                            # what load_marks says about the session log
    polled: dict[int, set[str]]                 # test -> DIDs
    votes: dict[int, tuple[int, int]]
    way: dict[int, str]
    steps: dict[str, dict[int, Outcome]]        # DID -> mark -> outcome
    changes: dict[str, list[tuple[float, str, str]]]
    one_pass: dict[int, float]                   # test -> seconds of its longest pass
    lag: dict[int, float]                        # mark -> seconds of a pass at it
    quiet: dict[int, dict[str, float]]          # test -> DID not shown to be polled -> its last log line shortly before
    clocks: dict[int, set[str]]                 # test -> clocks and event logs polled but left out
    unparsed: dict[str, int]                    # log -> lines not understood
    bad_marks: int
    told: bool                                  # the caller said how the marks were written


def gather(root: str, days: list[str], keys: set[str], marks_are: str | None = None, until: str = "9999",
           known: frozenset[str] = frozenset()) -> Ledger:
    """Nothing recorded after `until` is used, except that the marks of later days still date the session log. `marks_are`: "after" when the changes come after the marks, "before" when the marks were written afterwards, for every
    test; None: decided per test (module docstring)."""
    loaded = sources.load_marks(root, days)
    taken_back = [(t, x + " (taken back)") for t, x in loaded.void]  # no step, but the one before it ended there
    marks, tests = tests_of([(t, x) for t, x in sorted([*loaded.steps, *taken_back]) if sources.day_of(t) <= until])
    days = [d for d in days if d <= until]
    want = Wanted(marks, frozenset(keys), known)
    files = sources._each(read_watch, want, [(d, p) for d in days for p in crosscheck.watch_log_paths(root, d)])  # type: ignore[arg-type]
    polled: dict[int, set[str]] = {}
    votes: dict[int, list[int]] = {}
    changes: dict[str, list[tuple[float, str, str, int]]] = {}
    one_pass: dict[int, float] = {}
    lag: dict[int, float] = {}
    quiet: dict[int, dict[str, float]] = {}
    clocks: dict[int, set[str]] = {}
    for number, f in enumerate(files):
        for test, got in f["clocks"].items():
            clocks.setdefault(test, set()).update(got)
        for test, last in f["quiet"].items():
            seen = quiet.setdefault(test, {})
            seen.update({k: max(t, seen.get(k, t)) for k, t in last.items()})
        for test, got in f["polled"].items():
            polled.setdefault(test, set()).update(got)
            one_pass[test] = max(one_pass.get(test, 0), f["pass"][test])
        for i, secs in f["lag"].items():
            lag[i] = max(lag.get(i, 0), secs)
        for test, (a, b) in f["votes"].items():
            v = votes.setdefault(test, [0, 0])
            v[0] += a
            v[1] += b
        for key, c in f["changes"].items():
            changes.setdefault(key, []).extend((t, a, b, number) for t, a, b in c)
    way = {}
    for n, test in enumerate(tests):
        a, b = votes.get(n, (0, 0))
        spoken = any(SPOKEN.match(m.text) for m in marks[test.first:test.last + 1])
        way[n] = marks_are or ("after" if spoken or a >= b else "before")
    steps: dict[str, dict[int, Outcome]] = {}
    for f in files:
        for w in f["steps"]:
            for key, outcomes in f["steps"][w].items():
                for o in outcomes:
                    if _way(marks, o.step, way) == w:
                        old = steps.setdefault(key, {}).get(o.step)
                        if old is None or len(o.path) > len(old.path):  # two logs saw the step: the one that saw more
                            steps[key][o.step] = o
    return Ledger(marks, tests, loaded.log, polled, {n: (v[0], v[1]) for n, v in votes.items()}, way, steps,
                  {k: _once(v) for k, v in changes.items()}, one_pass, lag,
                  {n: left for n, q in quiet.items() if (left := {k: t for k, t in q.items() if k not in polled.get(n, set())})}, clocks,
                  {f["name"]: f["unparsed"] for f in files if f["unparsed"]}, loaded.files["bad"], marks_are is not None)


def _once(found: list[tuple[float, str, str, int]]) -> list[tuple[float, str, str]]:
    """Changes in time order, one that several logs saw taken once."""
    out: list[tuple[float, str, str]] = []
    last: dict[tuple[str, str], tuple[float, set[int]]] = {}
    for t, old, new, log in sorted(found):
        before = last.get((old, new))
        if before and t - before[0] <= sources.SAME_CHANGE and log not in before[1]:
            before[1].add(log)
            continue
        last[(old, new)] = (t, {log})
        out.append((t, old, new))
    return out


# -- fields ------------------------------------------------------------------
class Field(NamedTuple):
    key: str
    where: str                  # "byte 1", "bytes 2-3" or "" for the whole reply
    sig: dict | None
    cut: tuple[int, int] | None
    bits: int = 0xFF            # of an uncatalogued byte: those no signal names

    def word(self, value: str) -> str | None:
        p = bytes.fromhex(value)
        if self.sig is not None:
            w = sources._word(self.sig, p)
            return w.hex() if w is not None else None
        a, b = self.cut or (0, len(p))
        if len(p) < b:
            return None
        return p[a:b].hex() if self.bits == 0xFF else "%02x" % (p[a] & self.bits)

    def number(self, word: str) -> int:
        sig = self.sig or {}
        return int.from_bytes(bytes.fromhex(word), "little" if sig.get("endian") == "little" else "big", signed=sig.get("type") == "s")


def _where(off: int, n: int | None) -> str:
    return ("" if not off else "bytes %d on" % off) if n is None else "byte %d" % off if n == 1 else "bytes %d-%d" % (off, off + n - 1)


def fields_of(key: str, sigs: list[dict], size: int) -> list[Field]:
    out = [Field(key, _where(s.get("offset", 0), s.get("len")), s, None) for s in sigs]
    taken: set[int] = set()
    free: dict[int, int] = {}                                 # byte -> bits none of its signals names
    for s in sigs:
        off = s.get("offset", 0)
        its = range(off, off + s["len"] if s.get("len") else size)
        taken.update(its)
        named = sources._word(s, b"\xff" * size)
        for i in its:
            if i < size:
                free[i] = free.get(i, 0xFF) & ~(named[i - off] if named is not None else 0xFF)
    out += [Field(key, _where(i, 1) + ", bits no signal names", None, (i, i + 1), left) for i, left in sorted(free.items()) if left]
    return out + [Field(key, _where(i, 1) if size > 1 else "", None, (i, i + 1)) for i in range(size) if i not in taken]


class Tally(NamedTuple):
    field: Field
    held: dict[int, str]                                    # step -> value, where it did not change
    moved: dict[tuple[str, str], list[int]]                 # (old, new) -> steps
    away: int                                               # changes at no step, while a test went on
    busy: bool
    pair: tuple[tuple[str, str], tuple[str, str]] | None    # the two directions, or None when it never changed
    seen: tuple[list[int], list[int]]                       # steps of each
    counts: bool                                            # it only ever rose, more than once
    already: tuple[list[int], list[int]]                    # steps that ask for that direction and found it there
    missed: tuple[int, int]                                 # steps with the same words that left another value unchanged
    ask: tuple[int | None, int | None]                      # a step that made it

    @property
    def lacks(self) -> tuple[int, int]:
        if self.counts:
            return 0, 0
        return max(0, WANTED - len(self.seen[0])), max(0, WANTED - len(self.seen[1]))


def tally(led: Ledger, field: Field, only: set[int] | None = None) -> Tally | None:
    """A field over the marks in `only` (all: None); None when it was read at none of them."""
    held: dict[int, str] = {}
    moved: dict[tuple[str, str], list[int]] = {}
    ends: dict[int, tuple[str, str]] = {}
    flipped: dict[int, int] = {}
    for i, o in sorted(led.steps.get(field.key, {}).items()):
        if only is not None and i not in only:
            continue
        words = [w for v in o.path if (w := field.word(v)) is not None]
        if not words:
            continue
        first, last = words[0], words[-1]
        ends[i] = (first, last)
        flipped[i] = sum(a != b for a, b in zip(words, words[1:]))
        between = next((w for w in words if w != first), None)
        if first != last:
            moved.setdefault((first, last), []).append(i)
        elif between is not None:
            moved.setdefault((first, between), []).append(i)
            moved.setdefault((between, first), []).append(i)
        else:
            held[i] = first
    if not ends:
        return None
    changed = set().union(*moved.values())
    away = _away(led, field, only)
    label = {i: led.marks[i].label for i in ends}
    count = len(moved) > 1 and _only_rose(led, field, ends)
    pair: Pair | None
    seen: tuple[list[int], list[int]]
    if count:
        pair, seen = UP_DOWN, (sorted(changed), [])
    else:
        ways = [_by_value(moved), _by_end(label, ends, held), _by_label(field, label, moved)]
        pair, seen = max(ways, key=lambda x: min(WANTED, len(x[1][0])) + min(WANTED, len(x[1][1])))  # the first of equals
    flips = sum(flipped[i] for i in changed)
    busy = (len(ends) >= BUSY_FROM and len(changed) > BUSY * len(ends) and (flips > 2 * len(changed) or away > len(changed))
            and bool({label[i] for i in seen[0]} & {label[i] for i in seen[1]}))
    already: list[list[int]] = [[], []]
    missed = [0, 0]
    ask: list[int | None] = [None, None]
    if pair and not count:
        for side in (0, 1):
            asks = {label[i] for i in seen[side]} - {label[i] for i in seen[1 - side]}
            already[side] = [i for i in held if label[i] in asks and held[i] == pair[side][1]]
            missed[side] = sum(label[i] in asks for i in held) - len(already[side])
            ask[side] = next((i for i in reversed(seen[side]) if label[i] in asks), seen[side][-1] if seen[side] else None)
    return Tally(field, held, moved, away, busy, pair, seen, count, (already[0], already[1]), (missed[0], missed[1]), (ask[0], ask[1]))


Pair = tuple[tuple[str, str], tuple[str, str]]
TO = "to"
UP_DOWN: Pair = (("up", "up"), ("down", "down"))


def _by_value(moved: dict[tuple[str, str], list[int]]) -> tuple[Pair | None, tuple[list[int], list[int]]]:
    """The change and its reverse nearest to two steps each; the one seen more often first."""
    best = max(moved, key=lambda c: (sum(min(WANTED, len(moved.get(x, ()))) for x in (c, c[::-1])),
                                     len(moved[c]) + len(moved.get(c[::-1], ())), len(moved[c]), -moved[c][0]), default=None)
    if best is None:
        return None, ([], [])
    back = (best[1], best[0])
    return (best, back), (moved[best], moved.get(back, []))


def _by_end(label: dict[int, str], ends: dict[int, tuple[str, str]], held: dict[int, str]) -> tuple[Pair | None, tuple[list[int], list[int]]]:
    """The two values at which all steps with the same words ended, nearest to two changes each."""
    at: dict[str, set[str]] = {}
    steps: dict[str, list[int]] = {}
    for i, (_, last) in ends.items():
        at.setdefault(label[i], set()).add(last)
        if i not in held:
            steps.setdefault(label[i], []).append(i)
    ranked = sorted((x for x in steps if len(at[x]) == 1), key=lambda x: (-min(WANTED, len(steps[x])), -len(steps[x]), x))
    for x in ranked[:1]:
        for y in ranked[1:]:
            if at[y] != at[x]:
                (a,), (b,) = at[x], at[y]
                return ((TO, a), (TO, b)), (steps[x], steps[y])
    return None, ([], [])


def _only_rose(led: Ledger, field: Field, ends: dict[int, tuple[str, str]]) -> bool:
    """Whether the value never fell: not at a step, from one step to the next, nor at any other time in these tests."""
    words = [field.number(w) for i in sorted(ends) for w in ends[i]]
    tests = [led.tests[n] for n in {led.marks[i].test for i in ends}]
    spans = [(led.marks[x.first].t - AFTER, led.marks[x.last].t + AFTER) for x in tests]
    falls = any((x := field.word(old)) is not None and (y := field.word(new)) is not None and field.number(y) < field.number(x)
                for t, old, new in led.changes.get(field.key, ()) if any(a <= t <= b for a, b in spans))
    return not falls and all(x <= y for x, y in zip(words, words[1:]))


def _by_label(field: Field, label: dict[int, str], moved: dict[tuple[str, str], list[int]]) -> tuple[Pair | None, tuple[list[int], list[int]]]:
    """A number: the words of a step after which it always rose, and those after which it always fell."""
    ways: dict[str, dict[int, list[int]]] = {}
    for (a, b), steps in moved.items():
        for i in steps:
            ways.setdefault(label[i], {}).setdefault(1 if field.number(b) > field.number(a) else -1, []).append(i)
    seen: list[list[int]] = []
    for d in (1, -1):
        always: list[list[int]] = [by[d] for by in ways.values() if set(by) == {d}]
        seen.append(sorted(sorted(always, key=len)[-1]) if always else [])
    if not (seen[0] or seen[1]):
        return None, ([], [])
    return UP_DOWN, (seen[0], seen[1])


def _away(led: Ledger, field: Field, only: set[int] | None) -> int:
    n = 0
    tests = None if only is None else {led.marks[i].test for i in only}
    times = [m.t for m in led.marks]
    for t, old, new in led.changes.get(field.key, ()):
        if field.word(old) == field.word(new):
            continue
        i = bisect.bisect_right(times, t) - 1
        beside = [k for k in (i, i + 1) if 0 <= k < len(times)]
        near = [k for k in beside if abs(times[k] - t) <= AFTER]
        if not near and len(beside) == 2 and led.marks[i].test == led.marks[i + 1].test:
            near = beside
        if tests is not None and not any(led.marks[k].test in tests for k in near):
            continue
        if not any(not led.marks[k].note and _covers(led, k, t) for k in near):
            n += 1
    return n


def _covers(led: Ledger, i: int, t: float) -> bool:
    a, b = _bounds(led.marks, i, _way(led.marks, i, led.way), led.lag)
    return a <= t <= b


def veiled(got: list[Outcome]) -> bool:
    """Whether a value reads as text that holds an identifier: then none of the DID's values is shown."""
    return any(decodes_to_identifier(v) for v in {v for o in got for v in o.path})


def tallies(led: Ledger, sigs_by_key: dict[str, list[dict]], keys: list[str], only: set[int] | None) -> list[Tally]:
    out: list[Tally] = []
    for key in keys:
        got = [o for i, o in led.steps.get(key, {}).items() if only is None or i in only]
        if not got or veiled(got):
            continue
        size = max(len(v) // 2 for o in got for v in o.path)
        out += [t for f in fields_of(key, sigs_by_key.get(key, []), size) if (t := tally(led, f, only))]
    return out


# -- text --------------------------------------------------------------------
def quote(m: Mark, width: int = 60) -> str:
    return '"%s"' % sources._quote(m.text, width)


def _clock(t: float) -> str:
    return sources._stamp(t)[-8:]


def change_text(c: tuple[str, str]) -> str:
    if c[0] == TO:
        return "to %s" % sources._hex(c[1])
    return c[0] if c[0] in ("up", "down") else "%s -> %s" % (sources._hex(c[0]), sources._hex(c[1]))


def field_name(f: Field) -> str:
    sig = " %s (%s)" % (f.sig["id"], f.sig["confidence"]) if f.sig else ""
    return f.key + (" " + f.where if f.where else "") + sig


def lacks_text(led: Ledger, t: Tally) -> str:
    """What the field still needs for the same change at two marked steps each way."""
    if t.pair is None:
        return "no change at a step"
    if t.counts:
        return "only rose, as a count does"
    parts = []
    for side, n in enumerate(t.lacks):
        if not n:
            continue
        ask = t.ask[side]
        text = "%d more %s" % (n, change_text(t.pair[side]))
        if ask is not None:
            text += ", as at %s" % quote(led.marks[ask])
        elif t.pair != UP_DOWN:
            text += " (never seen at a step: the way back)"
        if t.already[side]:
            text += " (already there at %s, so no change)" % ", ".join(_clock(led.marks[i].t) for i in t.already[side][:3])
        parts.append(text)
    return "lacks " + "; ".join(parts) if parts else "both directions at 2 or more steps"


def _times(led: Ledger, steps: list[int]) -> str:
    return ", ".join(_clock(led.marks[i].t) for i in steps[:8]) + (", +%d" % (len(steps) - 8) if len(steps) > 8 else "")


def tally_lines(led: Ledger, t: Tally, name: str, test: int) -> list[str]:
    out = ["    %s: %s" % (name, lacks_text(led, t))]
    if t.pair:
        rows = list(zip(t.pair, t.seen))
        if t.pair != UP_DOWN and t.pair[0][0] != TO:
            rows += [(c, s) for c, s in sorted(t.moved.items(), key=lambda x: -len(x[1])) if c not in t.pair][:3]
        for k, (c, steps) in enumerate(rows):
            if steps:
                missed = t.missed[k] if k < 2 and not t.counts else 0
                out.append("      %s at %d step(s): %s%s" % (change_text(c), len(steps), _times(led, steps),
                                                            "; not at %d other(s) with the same words" % missed if missed else ""))
        listed = {i for _, steps in rows for i in steps}
        if other := sorted({i for s in t.moved.values() for i in s} - listed):
            out.append("      other changes at %d step(s): %s" % (len(other), _times(led, other)))
    rest = ["no change at %d step(s)" % len(t.held)]
    first, last = led.tests[test].first, led.tests[test].last
    unread = [i for i in range(first, last + 1) if not led.marks[i].note and i not in led.steps.get(t.field.key, {})]
    if unread:
        rest.append("not read at %d" % len(unread) + (": " + _times(led, unread) if len(unread) <= 8 else " others"))
    if t.away:
        rest.append("%d change(s) at no step" % t.away)
    out.append("      " + "; ".join(rest))
    if t.pair and not t.counts and (more := elsewhere(led, t, test)):
        out.append("      in other tests: " + more)
    return out


def elsewhere(led: Ledger, t: Tally, test: int) -> str:
    """The same two changes at the steps of other tests, with the tests' dates and names."""
    if t.pair is None or t.pair == UP_DOWN or t.pair[0][0] == TO:
        return ""
    every = tally(led, t.field)
    parts = []
    for c in t.pair:
        steps = [i for i in (every.moved.get(c, []) if every else []) if led.marks[i].test != test]
        if steps:
            names = list(dict.fromkeys("%s %s" % (sources._stamp(led.marks[i].t)[:10], sources._quote(led.tests[led.marks[i].test].name, 30)) for i in steps))
            parts.append("%s at %d step(s) (%s%s)" % (change_text(c), len(steps), ", ".join(names[-3:]), ", ..." if len(names) > 3 else ""))
    return "; ".join(parts)


def merged(ts: list[Tally]) -> list[tuple[str, Tally]]:
    """Uncatalogued bytes of one reply that changed at the same steps, and as often at no step, are one line with the first's values."""
    groups: dict[tuple, list[Tally]] = {}
    for n, t in enumerate(ts):
        same = (t.field.key, tuple(sorted({i for s in t.moved.values() for i in s})), t.pair is None, t.lacks, t.counts, t.away, t.busy,
                frozenset(tuple(s) for s in t.moved.values())) if t.field.sig is None and t.field.bits == 0xFF else (n,)
        groups.setdefault(same, []).append(t)
    out = []
    for g in groups.values():
        name = field_name(g[0].field)
        if len(g) > 1:
            where = [t.field.where.split()[-1] for t in g]
            name = "%s bytes %s (values of byte %s)" % (g[0].field.key, ", ".join(where), where[0])
        out.append((name, g[0]))
    return out


def polled_text(keys: set[str]) -> str:
    mods: dict[str, list[str]] = {}
    for k in sorted(keys):
        mods.setdefault(k[:4], []).append(k[5:])
    return "; ".join("%s %s" % (m, " ".join(d) if len(d) <= 12 else "(%d DIDs)" % len(d)) for m, d in mods.items()) or "nothing"


def way_text(led: Ledger, n: int) -> str:
    a, b = led.votes.get(n, (0, 0))
    if led.told:
        return "marks taken as written %s the step, as asked" % ("before" if led.way[n] == "after" else "after")
    if not a + b:
        return "no change says whether the marks were written before or after the steps: taken as before"
    spoken = any(SPOKEN.match(m.text) for m in led.marks[led.tests[n].first:led.tests[n].last + 1])
    close = "; a close vote: compare --marks-written before and after" if min(a, b) > CLOSE * max(a, b) and not spoken else ""
    # way "after": the change comes after the mark
    return "marks taken as written %s the step (%d changes nearer the mark before them, %d nearer the one after)%s" % (
        "before" if led.way[n] == "after" else "after", a, b, close)


def heading(led: Ledger, n: int, plain: bool = False) -> str:
    """One line on a test; `plain`: without counts of DIDs, for a test at which only some were looked up."""
    test = led.tests[n]
    marks = led.marks[test.first:test.last + 1]
    steps = sum(not m.note for m in marks)
    moved = {k for k, got in led.steps.items() if any(test.first <= i <= test.last and len(o.path) > 1 for i, o in got.items())}
    counts = "" if plain else ", %d DID(s) polled, %d changed at a step" % (len(led.polled.get(n, set())), len(moved))
    return "%s to %s  %s: %d step(s)%s%s" % (
        sources._stamp(marks[0].t).replace(",", ""), _clock(marks[-1].t), sources._quote(test.name, 40), steps,
        ", %d note(s)" % (len(marks) - steps) if len(marks) > steps else "", counts)


def candidates(ts: list[Tally], everything: bool, named: bool) -> tuple[list[tuple[str, Tally]], dict[str, int]]:
    """The fields worth a line, those nearest to complete first, and how many of each kind are left out."""
    left: collections.Counter[str] = collections.Counter()
    keep = []
    for name, t in merged([t for t in ts if named or t.pair]):
        if not (everything or named):
            if t.busy:
                left["flipping about at most steps"] += 1
                continue
            if t.field.sig and t.field.sig["confidence"] == "C":
                left["already Confirmed"] += 1
                continue
        keep.append((name, t))
    keep.sort(key=lambda x: (8 if x[1].counts else sum(x[1].lacks) + (x[1].pair == UP_DOWN) if x[1].pair else 9, x[1].away, x[0]))
    if not (everything or named) and len(keep) > SHOWN:
        left["further from complete"] += len(keep) - SHOWN
        keep = keep[:SHOWN]
    return keep, dict(left)


def has_words(text: str, words: list[str]) -> bool:
    return all(w.lower() in text.lower() for w in words)


def pass_line(led: Ledger, n: int) -> list[str]:
    slow = led.one_pass.get(n, 0)
    return ["  slowest watch: one pass about %d s" % round(slow)] if slow >= 2 else []


def silent(led: Ledger, n: int, keys: set[str]) -> dict[str, set[str]]:
    """The DIDs of a test (of `keys`, if any) with no change to show, by the reason."""
    test = led.tests[n]
    span = range(test.first, test.last + 1)
    got = {k: [o for i in span if (o := led.steps.get(k, {}).get(i))] for k in led.polled.get(n, set()) if not keys or k in keys}
    return {"unread": {k for k, os_ in got.items() if not os_}, "secret": {k for k, os_ in got.items() if veiled(os_)},
            "still": {k for k, os_ in got.items() if os_ and not veiled(os_) and all(len(o.path) == 1 for o in os_)}}


def strays(led: Ledger, n: int, keys: set[str]) -> str:
    """For DIDs that did not change at a step: those that did at other times of the test."""
    a, b = led.marks[led.tests[n].first].t - AFTER, led.marks[led.tests[n].last].t + AFTER
    some = {k: c for k in sorted(keys) if (c := sum(a <= t <= b for t, _, _ in led.changes.get(k, ())))}
    return "; changed, but not at a step that was read: " + ", ".join("%s %d time(s)" % x for x in list(some.items())[:8]) + (", ..." if len(some) > 8 else "") if some else ""


def test_lines(led: Ledger, n: int, sigs_by_key: dict[str, list[dict]], words: list[str], keys: set[str], everything: bool) -> list[str]:
    """One test in full. With control words and no DIDs, the fields that changed at a step with those words; of a long test only the
    marks with the words and the one on each side."""
    test = led.tests[n]
    span = set(range(test.first, test.last + 1))
    out = [heading(led, n), "  " + way_text(led, n)]
    out += pass_line(led, n)
    out.append("  polled: " + polled_text(led.polled.get(n, set())))
    if left_out := led.clocks.get(n):
        out.append("  polled, not compared: %d clock(s) and event log(s); name one to see it" % len(left_out))
    if quiet := led.quiet.get(n):
        out.append("  perhaps polled: %d DID(s) whose log has no line after %s: %s" % (len(quiet), _clock(max(quiet.values())), polled_text(set(quiet))))
    for kind, what in (("unread", "polled, but not read at any step (no answer, polling too short, or notes only)"),
                       ("still", "polled, but no change at a step"), ("secret", "polled, not shown, the value reads as an identifier")):
        if some := silent(led, n, keys)[kind]:
            out.append("  %s: %d DID(s): %s%s" % (what, len(some), polled_text(some), strays(led, n, some) if kind == "still" else ""))
    if absent := keys - led.polled.get(n, set()) - led.quiet.get(n, {}).keys():
        out.append("  not polled here: " + ", ".join(sorted(absent)))
    asked = {i for i in span if has_words(led.marks[i].text, words)}
    shown = span if len(span) <= SHOWN else {i for a in asked for i in (a - 1, a, a + 1) if i in span}
    if len(shown) < len(span):
        out.append("  %d of its %d marks:" % (len(shown), len(span)))
    for i in sorted(shown):
        m = led.marks[i]
        out.append("  %s %s%s" % (_clock(m.t), "note: " if m.note else "", sources._quote(m.text, 160)))
    ts = tallies(led, sigs_by_key, sorted(keys or led.polled.get(n, set())), span)
    elsewhere_only = 0
    unseen = shapeless(led, n, ts, keys)
    if words and not keys:
        every = [t for t in ts if t.pair]
        ts = [t for t in every if any(asked.intersection(steps) for steps in t.moved.values())]
        elsewhere_only = len(every) - len(ts)
    rows, left = candidates(ts, everything, bool(keys))
    if rows:
        out.append("  Changes at these steps:")
    for name, t in rows:
        out += tally_lines(led, t, name, n)
    if elsewhere_only:
        out.append("  Not listed: %d field(s) that changed only at steps without these words" % elsewhere_only)
    if unseen:
        out.append("  changed, but in no field that can be compared (the reply's length changed): " + ", ".join(unseen))
    if left:
        out.append("  Not listed (--all shows them): " + ", ".join("%d %s" % (v, k) for k, v in sorted(left.items())))
    return out


def signals_by_key(sigs: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for s in sigs:
        for mod in s["module"].split(","):
            out.setdefault("%s:%s" % (mod.strip().upper(), s["did"].upper()), []).append(s)
    return out


def pick_tests(led: Ledger, words: list[str], keys: set[str], since: str = "") -> list[int]:
    """Tests that end on or after `since`, with every word in one of their marks' texts and at least one of the DIDs polled."""
    out = []
    for n, test in enumerate(led.tests):
        if sources._stamp(led.marks[test.last].t)[:10] < since:
            continue
        if words and not any(has_words(m.text, words) for m in led.marks[test.first:test.last + 1]):
            continue
        if keys and not keys & (led.polled.get(n, set()) | led.quiet.get(n, {}).keys()):
            continue
        out.append(n)
    return out


def split_args(items: list[str]) -> tuple[list[str], set[str]]:
    """(control words, DIDs) of the command line; a private DID ends the command."""
    keys = {x.upper() for x in items if KEY.match(x)}
    if private := sorted(k for k in keys if hidden(k)):
        raise SystemExit("private, never shown: " + ", ".join(private))
    return [x for x in items if not KEY.match(x)], keys


def never_polled(led: Ledger, keys: set[str]) -> list[str]:
    return sorted(k for k in keys if not any(k in got for got in [*led.polled.values(), *led.quiet.values()]))


def newest(led: Ledger) -> list[int]:
    """The latest test with a step at which something was polled."""
    return [n for n, test in enumerate(led.tests) if led.polled.get(n) and any(not m.note for m in led.marks[test.first:test.last + 1])][-1:]


def newer(led: Ledger, picked: list[int]) -> list[int]:
    """Tests with steps that came after the one --now shows."""
    return [n for n in range((picked or [-1])[-1] + 1, len(led.tests)) if any(not m.note for m in led.marks[led.tests[n].first:led.tests[n].last + 1])]


def shapeless(led: Ledger, n: int, ts: list[Tally], keys: set[str]) -> list[str]:
    """DIDs that changed at a step without any of their fields changing."""
    quiet = silent(led, n, keys)
    read = {k for k in led.polled.get(n, set()) if not keys or k in keys} - quiet["unread"] - quiet["still"] - quiet["secret"]
    return sorted(read - {t.field.key for t in ts if t.pair})


def did_lines(led: Ledger, sigs_by_key: dict[str, list[dict]], picked: list[int], keys: set[str]) -> list[str]:
    """What the named DIDs did at the steps of each test; the tests at which none of them changed on one line."""
    out: list[str] = []
    still: list[str] = []
    unread: list[str] = []
    odd: list[str] = []
    secret = {k for k in keys if veiled(list(led.steps.get(k, {}).values()))}

    def short(n: int, some: set[str]) -> str:
        return "%s %s%s" % (sources._stamp(led.marks[led.tests[n].first].t)[:10], sources._quote(led.tests[n].name, 30),
                            " (%s)" % ", ".join(sorted(some)) if len(keys) > 1 else "")
    for n in picked:
        span = set(range(led.tests[n].first, led.tests[n].last + 1))
        rows, _ = candidates([t for t in tallies(led, sigs_by_key, sorted(keys), span) if t.pair], True, True)
        quiet = silent(led, n, keys)
        still += [short(n, quiet["still"]) + strays(led, n, quiet["still"])] if quiet["still"] else []
        unread += [short(n, quiet["unread"])] if quiet["unread"] else []
        odd += [short(n, set(strange))] if (strange := shapeless(led, n, [t for _, t in rows], keys)) else []
        if rows:
            out += ["", heading(led, n), "  " + way_text(led, n), *pass_line(led, n)]
            for name, t in rows:
                out += tally_lines(led, t, name, n)
    for title, tests in (("polled, but no change at a step", still), ("polled, but not read at any step (no answer, polling too short, or notes only)", unread),
                         ("changed, but in no field that can be compared (the reply's length changed)", odd)):
        if tests:
            out += ["", "%s, in %d test(s): %s" % (title, len(tests), ", ".join(tests))]
    perhaps = [short(n, some) + " (last line %s)" % _clock(max(q[k] for k in some)) for n in picked if (some := keys & (q := led.quiet.get(n, {})).keys())]
    if perhaps:
        out += ["", "perhaps polled (no log line at or after the marks), in %d test(s): %s" % (len(perhaps), ", ".join(perhaps))]
    if secret:
        out += ["", "value reads as an identifier, not shown: " + ", ".join(sorted(secret))]
    return out


def report(led: Ledger, sigs_by_key: dict[str, list[dict]], picked: list[int], words: list[str], keys: set[str], now: bool, everything: bool) -> list[str]:
    log = led.log
    note = "" if log is None else "; session log lines left out: %d with no date, %d with no seconds" % (log["undated"], log["untimed"])
    out = ["%d marked test(s), %d mark(s), times in UTC%s" % (len(led.tests), len(led.marks), note)]
    if led.bad_marks:
        out.append("lines in marks.jsonl not understood: %d" % led.bad_marks)
    if led.unparsed:
        out.append("watch log lines not understood: %d, in %s%s" % (sum(led.unparsed.values()), ", ".join(sorted(led.unparsed)[:3]),
                                                                     " and %d more" % (len(led.unparsed) - 3) if len(led.unparsed) > 3 else ""))
    never = never_polled(led, keys)
    if now:
        what = "none of the DIDs asked for shown to be polled" if keys else "nothing shown to be polled"
        out += ["newer, with %s: %s" % (what, heading(led, n, bool(keys))) for n in newer(led, picked)]
    if never:
        out.append("polled at no mark: " + ", ".join(never))
    if not picked:
        return out + ["no test matches"]
    if not (words or keys or now):
        return out + [heading(led, n) for n in picked]
    if keys and not words and not now:
        return out + did_lines(led, sigs_by_key, picked, keys)
    for n in picked:
        out += [""] + test_lines(led, n, sigs_by_key, [] if now else words, keys, everything)
    return out


def as_json(led: Ledger, sigs_by_key: dict[str, list[dict]], picked: list[int], keys: set[str], now: bool = False) -> str:
    tests = []
    for n in picked:
        test = led.tests[n]
        span = set(range(test.first, test.last + 1))
        fields = []
        for t in tallies(led, sigs_by_key, sorted(keys or led.polled.get(n, set())), span):
            if t.pair or keys:
                fields.append({"key": t.field.key, "where": t.field.where, "signal": t.field.sig["id"] if t.field.sig else None,
                               "changes": [{"from": a, "to": b, "steps": [i - test.first for i in s]} for (a, b), s in sorted(t.moved.items())],
                               "held": sorted(i - test.first for i in t.held),
                               "not_read": [i - test.first for i in sorted(span) if not led.marks[i].note and i not in led.steps[t.field.key]], "away": t.away, "lacks": lacks_text(led, t)})
        tests.append({"name": mask(test.name), "marks_written": "before" if led.way[n] == "after" else "after",
                      "votes": dict(zip(("before", "after"), led.votes.get(n, (0, 0)))),
                      "marks": [{"t": sources._stamp(m.t).replace(", ", "T") + "Z", "text": mask(m.text), "note": m.note} for m in led.marks[test.first:test.last + 1]],
                      "polled": sorted(led.polled.get(n, set())), "perhaps_polled": sorted(led.quiet.get(n, {})),
                      **{name: sorted(silent(led, n, keys)[k]) for name, k in (("not_read", "unread"), ("no_change", "still"), ("not_shown", "secret"))},
                      "not_compared": sorted(led.clocks.get(n, set())), "fields": fields})
    left_out = {k: led.log[k] for k in ("undated", "untimed")} if led.log else {}
    skipped = [{"name": mask(led.tests[n].name), "from": sources._stamp(led.marks[led.tests[n].first].t).replace(", ", "T") + "Z"} for n in newer(led, picked)] if now else []
    return json.dumps({"tests": tests, "newer_without_these_dids" if keys else "newer_with_nothing_polled": skipped, "never_polled": never_polled(led, keys), "not_understood": {"marks": led.bad_marks, "logs": led.unparsed},
                       "session_log_left_out": left_out}, indent=1)
