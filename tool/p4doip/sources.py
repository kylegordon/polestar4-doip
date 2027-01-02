"""The other sources `p4 crosscheck` compares the runs with: marked steps (marks.jsonl and local/session-log.md),
outside measures (runs/<date>/outside.jsonl) and DIDs read together in a snapshot or scan. Offline, read-only.

All times here are UTC, in seconds since 1970. A bare HH:MM:SS stamp counts as UTC, as in `p4 events`.

Marked steps. A change counts for the latest mark at or before it, up to AFTER (60) seconds after that mark and only if
the DID was being polled at the mark (or first read within BEFORE, 2 s, of it: a watch started at the step). Time in
which the watch was not polling counts for nothing: a new watch appended to a log ends the earlier one at its last line.
A change is counted for neither, and only listed as such, when it was first seen after a break (within one pass of its
end) or after a failed read, when its mark was not covered by polling, or in the 2 s before a mark that no earlier mark
explains. Marks the tools write themselves (AUTOMATIC) are left out.
- One step counts once: the same change in overlapping logs (within SAME_CHANGE, 30 s, about the widest pass) is one
  change, dated by the log that saw it first, and marks at most SAME_MARK (5 s) apart are one step.
- A value with at most FEW distinct words: each old -> new change, by how many different marks it followed and how
  often it came with no mark near. Proposed when a change and its reverse each followed at least two marks, unless
  the pair is as frequent without marks: from the rate of each change away from marks, in the logs in which the
  signal changed at all, the chance that so many marks are followed by it is worked out (Poisson), and the two chances
  multiplied must be below CHANCE_MAX squared (0.0001). That rate needs at least MIN_AWAY (300 s) of polling away from
  marks: a value that flips by itself once a minute shows about five changes in it, and none with a chance below 1 %
  (e^-5). With less, no change seen there says nothing, so the pair is listed as "cannot be judged".
  A mark followed by both the change and its reverse is jitter and counts for neither. All reasons are printed, so
  nothing is dropped unseen.
- A number with more words than that drifts by itself, so only the on/off actions in ACTIONS are used: the change from
  just before the step to 60 and 180 s after, against control windows of the same length at least 10 minutes from any
  mark. Proposed when at least two on steps all moved one way, at least two off steps all moved the other way, and
  that is unlikely by chance: with u and d the shares of control windows that moved the on way and the off way
  (one added to each count so neither is 0), 2 * u^(on steps) * d^(off steps) is below CHANCE_MAX (0.01). The 2 is
  for the two possible directions. At least MIN_CONTROLS control windows are needed. Steps where the value did not
  move are counted and stop a proposal, since a step the reading missed is evidence against it.
"""
import bisect
import collections
import datetime
import glob
import json
import math
import os
import re
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from typing import Any, Callable, Iterable, Literal, NamedTuple

from . import analysis, crosscheck, decode
from .privacy import mask, private_key, screen_partly

BEFORE, AFTER = 2, 60        # a change counts for a mark up to AFTER s after it; BEFORE is the slack of the two clocks
SAME_CHANGE = 30
SAME_MARK = 5
MIN_AWAY = 300
FEW = 10
WINDOWS = (60, 180)
CONTROL_AWAY = 600
MIN_CONTROLS = 20
CHANCE_MAX = 0.01
SETTLED = 10                 # least seconds after a reconnect before a change-only log is taken to show every current value
READS_PER_S = 20             # a wide watch needs longer: one pass at this rate (the gateway gives about 24 reads/s)
SAME_STEP = 120              # the same action marked again within this many seconds is one step
RESTART = "restart"          # stands in a DID's readings where a new watch began in the same log
STANDS = 86400               # seconds an outside value is taken to stand at most with no new row
HOLD = 1800                  # seconds an outside value stands before the car's reading can count as holding with it
WORKERS = 8
POOL_FROM = 32               # fewer files than this are read in this process

# Where a number may come from: the car's screen, the app, the charger's display or a gauge (AGENTS.md, Evidence).
# Letters only after the dot, so an entity id or a serial cannot be used as a name.
OUTSIDE_NAME = re.compile(r"(?:app|screen|charger|gauge)\.[a-z]+(?:_[a-z]+)*")

# Marks the tools write themselves: the unattended runner, xscan, the charge guard, and a prompt's lines other than the
# step itself ("now", "release"). Anchored: a hand mark can mention a watch or a session.
AUTOMATIC = re.compile(r"(?:unattended|xscan|charge guard):|(?:start|end) (?:watch|scan) |session (?:start|end)$|cleared hazard\b"
                       r"|prompt (?!.*: (?:now|release)$)", re.I)
# (family, direction, pattern). ON and OFF in capitals are actions in the marks; "climate on" describes a state.
ACTIONS = [("climate", "on", re.compile(r"\b[Cc]limate ON\b")),
           ("climate", "off", re.compile(r"\b[Cc]limate OFF\b")),
           ("charge", "on", re.compile(r"\b(?:wallbox|zaptec) (?:resume|start(?!/| automation)|authori[sz]e)\b|\bHA resume\b|\bresume charging\b|\bcharge (?-i:START)\b", re.I)),
           ("charge", "off", re.compile(r"\b(?:wallbox|zaptec) (?:stop(?! automation)|deauthori[sz]e)\b|\bHA stop\b(?! automation| at)|\bstop charging\b|\bcharge (?-i:STOP)\b", re.I))]
_WORDS = r"climate|charg(?:e|ing)|wallbox|zaptec|resume|start|stop|authori[sz]e|deauthori[sz]e"
NOT_AN_ACTION = re.compile(
    r"about to|took effect|by itself|requesting|\bafter (?:climate|wallbox|zaptec)|\bnot (?:pressed|sent)|rejected|\bverified \d|HA confirmed"
    # announced for later; "climate ON - will check at 60 s" is a step
    r"|\b(?:will|later)\b:?(?: [\w']+){0,3} (?:" + _WORDS + r")\b|\b(?:ON|OFF|start|stop|resume) (?:will|later)\b"
    # it did not work
    r"|\b(?:did|does|could|would|was)(?: not|n't)(?: \w+){0,2} (?:start|stop|resume|turn|switch|respond|react|work|take|accept|press)"
    r"|\b(?:on|off|command|request|press|" + _WORDS + r")\b(?: \d+)?(?: \([^()]*\))?(?: \w+){0,2} failed\b|\bfailed to\b|\bno effect\b", re.I)
# Heating switched together with the charging: the two effects cannot be told apart.
HEAT = re.compile(r"\b(?:[Hh]eat|[Cc]limate) (?:ON|OFF)\b")
# "within the last 10 s": the mark was written after the step, so its time is moved back by that much.
LATE = re.compile(r"\bwithin the last (\d{1,2}) s\b")


def epoch(t: datetime.datetime) -> float:
    return t.replace(tzinfo=datetime.timezone.utc).timestamp()


def day_of(t: float) -> str:
    """The local date, as in the names of the runs/<date> folders and in scripts/outside-export.py."""
    return datetime.datetime.fromtimestamp(t).date().isoformat()


# -- marks -------------------------------------------------------------------
def action(text: str) -> tuple[str, str] | None:
    """(family, "on" or "off") when a mark says one on/off step was taken; ("mixed", "") when it says that charging and
    heating, or both directions, were switched together; else None."""
    if NOT_AN_ACTION.search(text):
        return None
    hits = {(family, way) for family, way, rx in ACTIONS if rx.search(text)}
    if len(hits) > 1 or any(family == "charge" for family, _ in hits) and HEAT.search(text):
        return "mixed", ""
    return hits.pop() if hits else None


def automatic(text: str) -> bool:
    return bool(AUTOMATIC.match(text))


def read_objects(path: str) -> tuple[list[dict], int]:
    """The JSON objects of a JSONL file and how many lines are not one (counted, so one bad line costs only itself)."""
    out, bad = [], 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                rec = None
            if not isinstance(rec, dict):
                bad += 1
            elif not rec.get("_p4_repaired"):
                out.append(rec)
    return out, bad


class Marks(NamedTuple):
    steps: list[tuple[float, str]]  # marks made by hand, in time order
    files: dict                     # marks.jsonl: days, records, bad
    log: dict | None                # session log: days, records, added, undated, untimed; None when there is no file
    void: tuple[tuple[float, str], ...] = ()  # spoken steps taken back later: not in `steps`


LOG_LINE = re.compile(r"^(?:- )?(?:(\d{4}-\d\d-\d\d)[ T])?(\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:?\d\d)? (.+)$")
UNTIMED = re.compile(r"^- (?:\d{4}-\d\d-\d\d )?\d\d:\d\d\b")  # a line with a time but no seconds
LOG_HEADING = re.compile(r"^#+ .*?(\d{4}-\d\d-\d\d)")


OPENS_WITH_DATE = re.compile(r"(\d{4}-\d\d-\d\d): ")

VOID = re.compile(r"(prompt .+): .*\bdo not count$")


def _taken_back(marks: list[tuple[int, str]]) -> set[int]:
    """Which marks (in time order) are the spoken steps a later "do not count" mark takes back: the step's last
    `now` before it and any `release` since."""
    drop: set[int] = set()
    for i, (_, text) in enumerate(marks):
        if m := VOID.match(text):
            for k in range(i - 1, -1, -1):
                if marks[k][1] in (m[1] + ": now", m[1] + ": release"):
                    drop.add(k)
                    if marks[k][1].endswith(": now"):
                        break
    return drop


def without_void(marks: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """The marks (in time order) without the taken-back ones."""
    drop = _taken_back(marks)
    return [x for i, x in enumerate(marks) if i not in drop]


def load_marks(root: str, days: list[str]) -> Marks:
    """Marks of the given run days, from both places `p4 mark` writes, each once. Session log lines carry only a
    clock time. A line gets its date from itself, from the heading above it (the next day once the clock has passed
    midnight), or from the nearest lines before and after it that are also in marks.jsonl, when only one date and UTC
    offset fit between them. No line is older than the first run day (`p4 mark` makes the day's folder), so that day
    stands in for the line before when there is none. When more than one date fits, a date the text opens with
    ("2026-11-16: ...") decides if it is one of them; any other line is counted, not used."""
    found: dict[tuple[int, str], None] = {}
    stamps: dict[tuple[str, str], set[datetime.datetime]] = {}  # (clock, text) -> times, to date the session log
    files: dict = {"days": collections.Counter(), "records": 0, "bad": 0}
    for day in days:
        d = os.path.join(root, "runs", day)
        for path in sorted(set(glob.glob(os.path.join(d, "marks.jsonl")) + glob.glob(os.path.join(d, "*-marks.jsonl")))):
            records, bad = read_objects(path)
            files["bad"] += bad
            for r in records:
                t, text = r.get("t"), r.get("mark")
                try:
                    if not (isinstance(t, str) and "T" in t and isinstance(text, str) and text.strip()):
                        raise ValueError(t)
                    at = datetime.datetime.fromisoformat(t)
                    at = at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)
                    found.setdefault((int(at.timestamp()), text.strip()))
                except (ValueError, OverflowError):
                    files["bad"] += 1
                    continue
                files["records"] += 1
                files["days"][day] += 1
                stamps.setdefault((at.strftime("%H:%M:%S"), text.strip()), set()).add(at)
    log = _session_log(os.path.join(root, "local", "session-log.md"), stamps, found, days[0], days[-1]) if days else None
    every = sorted(found, key=lambda f: (f[0], bool(VOID.match(f[1]))))
    return Marks(sorted((float(t - (int(m[1]) if (m := LATE.search(x)) else 0)), x) for t, x in without_void(every) if not automatic(x)),
                 files, log, tuple((float(every[i][0]), every[i][1]) for i in sorted(_taken_back(every))))


def _zone(offset: str) -> datetime.tzinfo:
    """A written offset (Z, +01:00 or +0100)."""
    if offset == "Z":
        return datetime.timezone.utc
    size = datetime.timedelta(hours=int(offset[1:3]), minutes=int(offset[-2:]))
    return datetime.timezone(size if offset[0] == "+" else -size)


def _session_log(path: str, stamps: dict, found: dict, first_day: str, last_day: str) -> dict | None:
    if not os.path.exists(path):
        return None
    st: dict = {"days": collections.Counter(), "records": 0, "added": 0, "undated": 0, "untimed": 0}
    dated = sorted({at for same in stamps.values() for at in same})
    zone: datetime.tzinfo = datetime.timezone.utc
    heading: datetime.date | None = None         # date of the heading the lines being read stand under
    previous = ""                                # clock of the line before, under that heading
    before: datetime.datetime | None = None      # the last line that is also in marks.jsonl
    oldest = True                                # nothing but undated lines so far
    waiting: list[tuple[str, str, str]] = []     # (clock, offset, text) after it, until the next one confirms the date

    def add(at: datetime.datetime | None, text: str) -> None:
        if at is None:
            st["undated"] += not automatic(text)
        elif at.date().isoformat() <= last_day:
            st["days"][at.date().isoformat()] += 1
            t = int(at.timestamp())
            if not any((t + k, text) in found for k in (-1, 0, 1)):
                found[(t, text)] = None
                st["added"] += 1

    def one(day: datetime.date, clock: str, offset: str) -> datetime.datetime | None:
        """A line's time on a known day, at the offset the marks around it have (two on the day the clocks change)."""
        naive = datetime.datetime.combine(day, datetime.time.fromisoformat(clock))
        if offset:
            return naive.replace(tzinfo=_zone(offset))
        zones = {at.utcoffset(): at.tzinfo for at in dated if at.date() == day}
        if len(zones) < 2:
            return naive.replace(tzinfo=next(iter(zones.values()), zone))
        fits = []
        for size, tz in zones.items():
            at = naive.replace(tzinfo=tz)
            i = bisect.bisect_right(dated, at)
            if any(m.utcoffset() == size for m in dated[max(i - 1, 0):i + 1]):
                fits.append(at)
        return fits[0] if len(fits) == 1 else None

    def between(first: datetime.datetime, last: datetime.datetime, clock: str, offset: str, text: str, late: bool = True) -> datetime.datetime | None:
        """A line's time between two marks of a log written in time order, when only one fits or the text says which. `late`: between
        marks of one day, a time before both is a note written late, not another day."""
        zones = [_zone(offset)] if offset else list({at.utcoffset(): at.tzinfo or zone for at in (first, last)}.values())
        days = [first.date() + datetime.timedelta(days=k) for k in range((last.date() - first.date()).days + 1)]
        times = [datetime.datetime.combine(d, datetime.time.fromisoformat(clock), tzinfo=z) for d in days for z in zones]
        if len(times) > 1 or not late:
            times = [x for x in times if first.replace(microsecond=0) <= x <= last]
            if len(times) > 1 and (m := OPENS_WITH_DATE.match(text)):
                times = [x for x in times if x.date().isoformat() == m[1]]
        return times[0] if len(times) == 1 and times[0] <= last else None

    def drop() -> None:
        st["undated"] += sum(not automatic(text) for _, _, text in waiting)
        waiting.clear()

    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            head = LOG_HEADING.match(line)
            if head:
                drop()
                oldest = False
                try:
                    heading, previous, before = datetime.date.fromisoformat(head[1]), "", None
                except ValueError:
                    heading = before = None
                continue
            m = LOG_LINE.match(line.rstrip("\n"))
            if not m:
                st["untimed"] += bool(UNTIMED.match(line))
                continue
            day, clock, offset, text = m[1], m[2], m[3] or "", m[4].strip()
            st["records"] += 1
            try:
                # `p4 mark` reads the clock twice, so the two copies can be a second apart.
                later = (datetime.datetime.strptime(clock, "%H:%M:%S") + datetime.timedelta(seconds=1)).strftime("%H:%M:%S")
                if day:
                    add(datetime.datetime.combine(datetime.date.fromisoformat(day), datetime.time.fromisoformat(clock),
                                                  tzinfo=_zone(offset) if offset else zone), text)
                    continue
            except ValueError:
                st["undated"] += 1
                continue
            same = stamps.get((clock, text)) or stamps.get((later, text))
            if same:
                if len({at.date() for at in same}) == 1:
                    # twice on the day the clocks go back: the first one not before the line above
                    at = min((x for x in same if before is None or x >= before), default=min(same))
                    start = before
                    if start is None and oldest:
                        start = datetime.datetime.combine(datetime.date.fromisoformat(first_day), datetime.time(), tzinfo=at.tzinfo)
                    for c, o, x in waiting:
                        add(between(start, at, c, o, x, before is not None) if start else None, x)
                    oldest = False
                    waiting.clear()
                    heading, before, zone = None, at, at.tzinfo or zone
                    st["days"][at.date().isoformat()] += 1
            elif heading:
                if previous and int(previous[:2]) - int(clock[:2]) > 12:  # past midnight; a smaller step back is a late note
                    heading += datetime.timedelta(days=1)
                previous = clock
                add(one(heading, clock, offset), text)
            else:
                waiting.append((clock, offset, text))
    drop()
    return st


def action_steps(marks: list[tuple[float, str]]) -> list[tuple[float, str, str]]:
    """(time, family, direction) of the on/off steps; an action marked again within SAME_STEP seconds counts once.
    A "mixed" one is no step of either family, but it spoils the windows it falls in."""
    out: list[tuple[float, str, str]] = []
    last: dict[str, tuple[float, str]] = {}
    for t, text in marks:
        a = action(text)
        if not a:
            continue
        prev = last.get(a[0])
        last[a[0]] = (t, a[1])
        if a[0] == "mixed" or prev is None or prev[1] != a[1] or t - prev[0] > SAME_STEP:
            out.append((t, *a))
    return out


# -- reading runs/ -----------------------------------------------------------
class Wanted(NamedTuple):
    """What the readers keep, sent to each worker process."""
    signals: dict[str, list[dict]]  # MOD:DID -> Provisional signals
    keys: frozenset[str]            # DIDs whose readings are kept for outside measures and same-file pairs
    marks: list[tuple[float, str]]
    steps: list[tuple[float, str, str]]


class Span(NamedTuple):
    start: float
    end: float
    value: str      # hex; a single read has start == end
    gap: float = 0.0    # most seconds between two reads while the value stood: inside the span the last read can be that old
    early: float = 0.0  # a single read that can have been made up to this many seconds before `start` (a snapshot has one time)


def _word(sig: dict, p: bytes) -> bytes | None:
    """The bytes a signal decodes, with the bits a `bits` signal does not name set to 0."""
    off, n = sig.get("offset", 0), sig.get("len")
    w = p[off:off + n] if n else p[off:]
    if not w or n and len(w) != n:
        return None
    if "bits" in sig:
        named = 0
        for mask_hex in sig["bits"]:
            named |= int(mask_hex, 16)
        order: Literal["little", "big"] = "little" if sig.get("endian") == "little" else "big"
        return (int.from_bytes(w, order) & named).to_bytes(len(w), order)
    return w


def _is_number(sig: dict) -> bool:
    return not any(k in sig for k in ("values", "bits", "encoding", "repeat"))


def _number(sig: dict, p: bytes) -> float | None:
    if _word(sig, p) is None or len(p) - sig.get("offset", 0) > 4 and "len" not in sig:
        return None
    v = decode.decode(sig, p)
    return float(v) if isinstance(v, (int, float)) else None


class Runs:
    """The times a log's watch was polling, as (start, end). Between them nothing is known about any value."""

    def __init__(self, runs: list[tuple[float, float]], reads_per_pass: int = 0, longest: float = 0):
        """`longest`: the longest pass in seconds of a watch with --gap or --timeout (analysis.readings, "paced")."""
        self.runs = sorted(runs)
        self.settle = max(SETTLED, reads_per_pass / READS_PER_S, longest)
        self.starts = [a for a, _ in self.runs]

    def at(self, t: float) -> int | None:
        """The run t falls in, or None."""
        i = bisect.bisect_right(self.starts, t) - 1
        return i if i >= 0 and t <= self.runs[i][1] else None

    def fresh(self, i: int, t: float) -> bool:
        """Whether t is in the first pass or so of a run after a break, when old values may not have been read again."""
        return i > 0 and t - self.starts[i] < self.settle

    def settled(self, t: float) -> bool:
        i = self.at(t)
        return i is not None and not self.fresh(i, t)


def _timeline(rs: list, break_info: list, keys: set[str], paced: dict | None = None) -> tuple[Runs, dict[str, list]]:
    """When the watch polled, and per DID its readings as (time, payload or None, text). A new watch appended to the same
    file ends every held value: a (time, None, RESTART) entry."""
    events, _, last = analysis.clock_events(rs, break_info, keys)
    runs: list[tuple[float, float]] = []
    seqs: dict[str, list] = {}
    start: float | None = None
    for at, kind, key, value in events:
        if kind == "tick" and start is not None:
            continue
        t = epoch(at)
        if kind == "stop":
            if start is not None:
                runs.append((start, max(start, t)))
            start = None
            continue
        if kind in ("start", "restart") or start is None:
            start = t
        if kind == "restart":
            for seq in seqs.values():
                seq.append((t, None, RESTART))
        elif kind == "read":
            seqs.setdefault(key, []).append((t, analysis.payload(value), value))
    if start is not None and last is not None:
        runs.append((start, max(start, epoch(last))))
    return Runs(runs, max((b[3] or 0 for b in break_info), default=0),
                max((paced or {}).values(), default=0)), seqs


class Passes:
    """How far apart a DID's reads were in one watch log: the passes of each stretch of polling. A log with pass lines gives the time between
    them, and what came before the first and after the last. One without has the time its first pass took and its reads per pass at
    READS_PER_S (of a watch with --gap or --timeout, the longest pass its log gives), whichever is longer (a pause between passes is not in it)."""

    def __init__(self, rs: list, st: dict, runs: Runs):
        self.edges = [[a] for a in runs.starts]
        lined = [False] * len(runs.runs)
        for p in st["passes"]:   # a stretch ends at its last reading line, and the pass lines after it are still its own
            if (k := bisect.bisect_right(runs.starts, epoch(p.t)) - 1) >= 0:
                self.edges[k].append(max(epoch(p.t), self.edges[k][-1]))
                lined[k] = True
        for k, (_, end) in enumerate(runs.runs):
            self.edges[k].append(max(end, self.edges[k][-1]))
        first = [0.0] * len(runs.runs)
        for r in rs:
            if r.kind == "first" and (n := runs.at(t := epoch(r.t))) is not None:
                first[n] = max(first[n], t - runs.starts[n])
        connected = [(epoch(b[0]), b[3], st["paced"].get(b[0], b[3] / READS_PER_S)) for b in st["break_info"] if b[3]]
        self.flat: list[float | None] = []   # per stretch without pass lines, the seconds of a pass
        before = (0, 0.0)
        for k, start in enumerate(runs.starts):
            reads, usual = next(((count, secs) for at, count, secs in reversed(connected) if at <= start), (0, 0.0))
            took = max(first[k], usual, before[1] if before[0] == reads else 0.0)   # a resumed watch logs no first pass, or the rest of it
            before = (reads, took)
            if any(epoch(p.t) <= start for p in st["passes"]):     # a watch that writes a line when a pass ends: this stretch held no whole one
                took = max(took, runs.runs[k][1] - start)
            self.flat.append(None if lined[k] else took)

    def gap(self, k: int, start: float, end: float) -> float:
        """The most seconds between two reads of a DID from `start` to `end`, in stretch k."""
        if (flat := self.flat[k]) is not None:
            return flat
        edges = self.edges[k]
        i = max(bisect.bisect_right(edges, start) - 1, 0)
        j = min(bisect.bisect_left(edges, end, i), len(edges) - 1)
        return max((b - a for a, b in zip(edges[i:j + 1], edges[i + 1:j + 1])), default=0.0)

    def spans(self, k: int, start: float, end: float, value: str) -> list[Span]:
        """The span of a value, cut after a first pass that took much longer than the rest: a watch with --multi reads its first pass
        one DID at a time, and that says nothing about how old the value is hours later. Only if it outlived the second pass, in which it was then read again."""
        if self.flat[k] is None:
            first, second = self.edges[k][1:3]   # with a pass line there are three: the start, the line and the end
            if start < first and second < end:
                slow, rest = self.gap(k, start, first), self.gap(k, first, end)
                if slow > max(SETTLED, 2 * rest):
                    return [Span(start, first, value, slow), Span(first, end, value, rest)]
        return [Span(start, end, value, self.gap(k, start, end))]


def read_watch(want: Wanted, item: tuple[str, str]) -> dict:
    """One watch log: per wanted DID the spans in which each value was current, and per Provisional signal its marked
    and unmarked changes and its moves after on/off steps and in control windows."""
    day, path = item
    st: dict = {}
    with open(path) as f:
        rs = analysis.readings(f, datetime.date.fromisoformat(day), st, utc=True)
    out: dict = {"day": day, "name": "%s/%s" % (day, os.path.basename(path)), "n": len(rs), "spans": {}, "changes": {}, "moves": {}}
    if not rs:
        return out
    runs, seqs = _timeline(rs, st["break_info"], set(want.signals) | want.keys, st["paced"])
    passes = Passes(rs, st, runs)
    for key, seq in seqs.items():
        if key in want.keys:
            spans = []
            for i, (t, p, text) in enumerate(seq):
                if p is not None:
                    k = runs.at(t)
                    till = runs.runs[k][1] if k is not None else t
                    end = max(t, min(till, seq[i + 1][0]) if i + 1 < len(seq) else till)
                    spans += passes.spans(k, t, end, text) if k is not None else [Span(t, end, text)]
            out["spans"][key] = spans
        live = _live(seq, runs) if key in want.signals else []
        for sig in want.signals.get(key, ()):
            out["changes"][(sig["id"], key)] = _changes(sig, seq, runs, live, want.marks)
            if _is_number(sig):
                out["moves"][(sig["id"], key)] = _moves(sig, seq, runs, want)
    return out


Spans = list[tuple[float, float]]  # sorted, apart from each other


def _live(seq: list, runs: Runs) -> Spans:
    """When this DID was polled: the watch's runs, from the DID's first reading in each watch in the file."""
    first: list[tuple[float, float]] = []  # (start of a watch, the DID's first reading in it)
    start: float | None = -math.inf
    for t, _, text in seq:
        if text == RESTART:
            start = t
        elif start is not None:
            first.append((start, t))
            start = None
    ends = [t for t, _, text in seq if text == RESTART] + [math.inf]
    out = []
    for _, t in first:
        end = ends[bisect.bisect_right(ends, t)]
        out += [(max(a, t), b) for a, b in runs.runs if b >= t and a < end]
    return out


def _within(spans: Spans, t: float, slack: float = 0) -> bool:
    i = bisect.bisect_right(spans, (t + slack, math.inf)) - 1
    return i >= 0 and t <= spans[i][1]


def _joined(spans: Iterable[tuple[float, float]]) -> Spans:
    out: Spans = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _overlap(x: Spans, y: Spans) -> Spans:
    out, i, j = [], 0, 0
    while i < len(x) and j < len(y):
        a, b = max(x[i][0], y[j][0]), min(x[i][1], y[j][1])
        if b > a:
            out.append((a, b))
        if x[i][1] < y[j][1]:
            i += 1
        else:
            j += 1
    return out


def _seconds(spans: Iterable[tuple[float, float]]) -> float:
    return sum(b - a for a, b in _joined(spans))


def _near_and_away(live: Spans, marks: list[tuple[float, str]]) -> tuple[Spans, Spans]:
    """The polled time in which a change counts for a mark, and that in which it counts as unmarked. Time in which it would
    count for neither (see _changes) is in no list."""
    near: Spans = []
    neither: Spans = []
    last = -math.inf
    for i in range(bisect.bisect_left(marks, (live[0][0] - AFTER, "")), bisect.bisect_right(marks, (live[-1][1] + BEFORE, "\U0010ffff"))):
        t = marks[i][0]
        end = min(t + AFTER, marks[i + 1][0] if i + 1 < len(marks) else math.inf)
        (near if _within(live, t, BEFORE) else neither).append((t, end))
        if t - BEFORE > last:
            neither.append((t - BEFORE, t))
        last = end
    taken = _joined(near + neither)
    free = list(zip([-math.inf] + [b for _, b in taken], [a for a, _ in taken] + [math.inf]))
    return _overlap(_joined(near), live), _overlap(free, live)


def _changes(sig: dict, seq: list, runs: Runs, live: Spans, marks: list[tuple[float, str]]) -> dict:
    """{"words", "events": [(time, old, new, mark index or None)], "unknown": n, "near", "away"}; the changes are left out
    once the value has more than FEW words. unknown: changes that count neither for a mark nor as unmarked (module
    docstring). near and away are given for a log with events only: one in which the value never changed (a parked
    night) says nothing about how often it does."""
    words: set[str] = set()
    events: list[tuple[float, str, str, int | None]] = []
    unknown = 0
    last: tuple[str, int | None] | None = None  # value and the run it was logged in
    lost: str | None = None                     # the value a restart or a failed read ended
    for t, p, text in seq:
        w = _word(sig, p) if p is not None else None
        if w is None:  # a restart, or a read refused or too short
            lost = last[0] if last else lost
            last = None
            continue
        run = runs.at(t)
        new, old = w.hex(), last
        last = (new, run)
        unknown += lost is not None and lost != new
        lost = None
        words.add(new)
        if len(words) > FEW:
            return {"words": words, "events": [], "unknown": 0, "near": [], "away": []}
        if old is None or old[0] == new:
            continue
        i = bisect.bisect_right(marks, (t, "\U0010ffff")) - 1
        since = marks[i][0] if i >= 0 and t - marks[i][0] <= AFTER else None
        if since is None:
            unclear = i + 1 < len(marks) and marks[i + 1][0] - t <= BEFORE
        else:
            unclear = not _within(live, since, BEFORE)
        if not unclear and (run is None or old[1] != run and runs.fresh(run, t)):
            seen_in = runs.at(since) if since is not None else None
            unclear = seen_in is None or seen_in == run or runs.fresh(seen_in, since or 0.0)
        if unclear:
            unknown += 1
        else:
            events.append((t, old[0], new, i if since is not None else None))
    near, away = _near_and_away(live, marks) if events else ([], [])
    return {"words": words, "events": events, "unknown": unknown, "near": near, "away": away}


def _moves(sig: dict, seq: list, runs: Runs, want: Wanted) -> dict:
    """{"steps": {(family, way, window): {step time: change}}, "control": {window: {start: 1 up, -1 down, 0 same}}}. A control window lies
    within one run of polling; a step may span a break, since the values at both of its ends were read."""
    ts = [t for t, _, _ in seq]
    vals = [_number(sig, p) if p is not None else None for _, p, _ in seq]
    steps: dict[tuple[str, str, int], dict[float, float]] = {}
    control: dict[int, dict[float, int]] = {w: {} for w in WINDOWS}

    def change(t: float, w: int) -> float | None:
        a, b = t - BEFORE, t + w
        if a < ts[0] or not runs.settled(a) or not runs.settled(b):
            return None
        x, y = vals[bisect.bisect_right(ts, a) - 1], vals[bisect.bisect_right(ts, b) - 1]
        return None if x is None or y is None else round(y - x, 6)

    for w in WINDOWS:
        for i, (t, family, way) in enumerate(want.steps):
            if family == "mixed" or any(t < u <= t + w for u, _, _ in want.steps[i + 1:i + 3]):
                continue  # or another step inside the window
            c = change(t, w)
            if c is not None:
                steps.setdefault((family, way, w), {})[t] = c
        for k, (start, end) in enumerate(runs.runs):
            t = max(start + (runs.settle if k else 0), ts[0]) + BEFORE
            while t + w <= end:
                i = bisect.bisect_left(want.marks, (t - CONTROL_AWAY, ""))
                if i < len(want.marks) and want.marks[i][0] <= t + w + CONTROL_AWAY:
                    t = max(t + w, want.marks[i][0] + CONTROL_AWAY + 1)
                    continue
                c = change(t, w)
                if c is not None:
                    control[w][t] = (c > 0) - (c < 0)
                t += w
    return {"steps": steps, "control": control}


def _is_hex(v: Any) -> bool:
    return isinstance(v, str) and analysis.payload(v) is not None


def _utc(text: Any) -> float | None:
    """An ISO date and time as seconds since 1970, or None (a date alone too: it does not say when)."""
    try:
        return epoch(analysis.utc_naive(text)) if isinstance(text, str) and "T" in text else None
    except (ValueError, OverflowError):
        return None


def read_scan(want: Wanted, item: tuple[str, str]) -> dict:
    """One scan file: its answered reads (counted), the wanted DIDs' reads, and the answered lines that could not be used."""
    day, path = item
    n = broken = untimed = 0
    spans: dict[str, list[Span]] = {}
    with open(path) as f:
        for line in f:
            if '"ok"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                broken += 1
                continue
            if not isinstance(r, dict) or r.get("status") != "ok":
                continue
            if not _is_hex(r.get("data")):
                broken += 1
                continue
            n += 1
            t = _utc(r.get("t"))
            untimed += t is None
            key = "%s:%s" % (str(r.get("tgt")).upper(), str(r.get("did")).upper())
            if key in want.keys and t is not None:
                spans.setdefault(key, []).append(Span(t, t, screen_partly(key, r["data"])))
    return {"day": day, "name": "%s/%s" % (day, os.path.basename(path)), "n": n, "spans": spans, "broken": broken, "untimed": untimed}


def read_snapshot(want: Wanted, item: tuple[str, str]) -> dict:
    """One snapshot: its values (counted) and the wanted DIDs' values, all at the snapshot's one time. `untimed`: no
    usable time, so its values pair with each other but not with an outside measure. `took`: the seconds from its first read to
    that time, which is when it was saved; one from before 2027-01-01 does not say when it began (nor does one whose clock was set back), so its reads at READS_PER_S."""
    day, path = item
    out: dict = {"day": day, "name": "%s/%s" % (day, os.path.basename(path)), "n": 0, "spans": {}, "untimed": 0, "broken": 0, "took": 0.0}
    try:
        with open(path) as f:
            snap = json.load(f)
        items = list(snap.get("values", {}).items())
    except (OSError, ValueError, AttributeError):
        return out | {"broken": 1}  # named by crosscheck.other_values
    t = _utc(snap.get("t"))
    out["n"] = sum(_is_hex(v) for _, v in items)
    out["untimed"] = int(t is None and out["n"] > 0)
    began = _utc(snap.get("started"))
    out["took"] = t - began if t is not None and began is not None and began <= t else len(items) / READS_PER_S
    for k, v in items:
        if k.upper() in want.keys and _is_hex(v):
            out["spans"][k.upper()] = [Span(t or 0.0, t or 0.0, screen_partly(k, v))]
    return out


def _each(fn: Callable, want: Wanted, items: list[tuple[str, str]]) -> list[dict]:
    if len(items) < POOL_FROM:
        return [fn(want, x) for x in items]
    with ProcessPoolExecutor(min(WORKERS, os.cpu_count() or 1)) as pool:
        return list(pool.map(partial(fn, want), items, chunksize=8))


def _files(root: str, days: list[str], pattern: str) -> list[tuple[str, str]]:
    return [(d, p) for d in days for p in sorted(glob.glob(os.path.join(root, "runs", d, pattern)))]


# -- outside measures --------------------------------------------------------
class Outside(NamedTuple):
    values: dict[str, list[tuple[float, float | None]]]  # name -> (time, value) in time order; None: no value from then on
    units: dict[str, str]
    days: collections.Counter                     # run day -> rows
    gaps: int
    bad: int
    mixed: list[str]                              # names given in more than one unit: not compared


def load_outside(root: str, last_day: str) -> Outside:
    """Every runs/<date>/outside.jsonl up to the day after last_day (a run can pass midnight): {"t": ISO time with offset, "name", "value": number, "unit"}. A null
    value says that the source had none from that time on."""
    rows: dict[str, dict[float, float | None]] = {}
    units: dict[str, set[str]] = {}
    days: collections.Counter[str] = collections.Counter()
    gaps = bad = 0
    limit = (datetime.date.fromisoformat(last_day) + datetime.timedelta(days=1)).isoformat()
    for path in sorted(glob.glob(os.path.join(root, "runs", "*", "outside.jsonl"))):
        day = os.path.basename(os.path.dirname(path))
        if day > limit:
            continue
        recs, n = read_objects(path)
        bad += n
        for r in recs:
            name, value, unit = r.get("name"), r.get("value", ""), r.get("unit")
            try:
                at = datetime.datetime.fromisoformat(str(r.get("t")))
                number = float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else math.nan
            except (ValueError, OverflowError):
                bad += 1
                continue
            if not (at.tzinfo and (value is None or math.isfinite(number)) and isinstance(unit, str) and isinstance(name, str)
                    and OUTSIDE_NAME.fullmatch(name)):
                bad += 1
                continue
            days[day] += 1
            gaps += value is None
            rows.setdefault(name, {})[at.timestamp()] = None if value is None else number
            units.setdefault(name, set()).add(unit)
    mixed = sorted(n for n, u in units.items() if len(u) > 1)
    return Outside({n: sorted(v.items(), key=lambda x: x[0]) for n, v in rows.items() if n not in mixed},
                   {n: next(iter(u)) for n, u in units.items() if n not in mixed}, days, gaps, bad, mixed)


class Match(NamedTuple):
    t: float      # time of the outside value
    a: float      # the car's reading
    b: float      # the outside value
    ok: bool = False


class Matched(NamedTuple):
    matches: list[Match]
    holds: int     # different levels at which both stood still
    old: int       # outside values not paired: the nearest reading can be older than max_age, by its watch's pass or its snapshot's length
    repeated: int  # outside values not paired: the source gave the same value again
    short: int     # outside values not paired: the nearest reply is too short for the word


def _age(s: Span, t: float, standing: bool) -> float:
    """The most seconds between t and the nearest read of a span. `standing`: a value counts as read for as long as it stood."""
    outside = max(s.start - t, t - s.end, 0.0)
    if standing:
        return outside
    if s.early:
        return max(s.start - t, t - s.start + s.early)
    return outside if t < s.start else min(t - s.start, outside + s.gap)


def _read_since(s: Span) -> float:
    """A time at or after which the value was certainly read."""
    return s.start - s.early if s.early else max(s.start, s.end - s.gap)


class Nearest:
    """The reading nearest in time among spans. A time inside a span is 0 s away, or as far as the span's `gap` and `early` allow."""

    def __init__(self, spans: Iterable[Span]):
        self.spans = sorted(spans)
        self.starts = [s.start for s in self.spans]
        # Apart from the others: a snapshot next to t can be older than a reading further on.
        self.single = [s for s in self.spans if s.early]
        self.known = [s for s in self.spans if not s.early]
        self.at = [s.start for s in self.single], [s.start for s in self.known]
        self.longest: list[int] = []  # per position in `known`, the span so far that ends last
        for i, s in enumerate(self.known):
            self.longest.append(i if not i or s.end >= self.known[self.longest[-1]].end else self.longest[-1])

    def __call__(self, t: float, max_age: float, since: float = -math.inf, until: float = math.inf, standing: bool = False) -> Span | None:
        """`since`, `until`: a reading that can be from before or starts after them is not used (`standing`: that ended before)."""
        i, k = bisect.bisect_right(self.at[1], t) - 1, bisect.bisect_right(self.at[0], t)
        near = ([self.known[i], self.known[self.longest[i]]] if i >= 0 else []) + self.known[i + 1:i + 2] + self.single[max(k - 3, 0):k + 3]
        best = min((s for s in near if (s.end if standing else _read_since(s)) >= since and s.start <= until), key=lambda s: _age(s, t, standing), default=None)
        return best if best and _age(best, t, standing) <= max_age else None


def match_outside(check: dict, spans: list[Span], values: list[tuple[float, float | None]]) -> Matched:
    """Each outside value with the car's nearest reading within max_age, taken after the outside value before it had come
    and before this one was replaced or ended, and at how many different levels both held: the outside value stood for at
    least HOLD seconds, and the car's value was read for that long, by one watch that polled throughout or by two readings
    at least that far apart, with no other value in between. A value stands until the next row, for STANDS seconds
    at most; the last row says nothing about later times. A reading's age is counted from when it was last read (see Span).
    The app's and the charger's rows are changes, so one equal to the value before it is no new reading: Home Assistant gives the old value again
    at midnight and after a gap. With no gap between, the value just went on; after a gap it is neither paired nor held."""
    number = crosscheck.number_or_none(check["a"])
    changes_only = check["b"].get("outside", "").startswith(("app.", "charger."))
    near, age = Nearest(spans), float(check.get("max_age", crosscheck.OUTSIDE_MAX_AGE))
    tol = check["bar"].get("tolerance", 0.0)
    out: list[Match] = []
    held: set[float] = set()
    old = repeated = short = 0
    if changes_only:
        kept = [v for i, v in enumerate(values) if v[1] is None or not i or v[1] != values[i - 1][1]]
        values, repeated = kept, len(values) - len(kept)
    given: float | None = None   # the last value that was one
    for i, (t, b) in enumerate(values):
        again = changes_only and b is not None and b == given
        given = given if b is None else b
        following = values[i + 1][0] if i + 1 < len(values) else None
        since, until = values[i - 1][0] if i else -math.inf, math.inf if following is None else following
        if again:
            repeated += 1
        if b is None or again:
            continue
        s = near(t, age, since, until)
        if s is None:
            old += near(t, age, since, until, standing=True) is not None or any(x.start - x.early <= t <= x.start for x in near.single)
            continue
        a = number(bytes.fromhex(s.value))
        if a is None:   # another reading is not used in its place: it can be one that this reply replaced
            short += 1
            continue
        m = Match(t, a, b, abs(a - b) <= tol + 1e-9)
        out.append(m)
        till = min(t if following is None else following, t + STANDS)
        if not m.ok or t + HOLD > till:
            continue
        goal = max(t, s.start) + HOLD
        k = bisect.bisect_left(near.starts, goal)
        while k < len(near.spans) and near.spans[k].start - near.spans[k].early < goal:
            k += 1
        later = near(goal, 0, standing=True)
        if later is None or later.early:
            later = near.spans[k] if k < len(near.spans) else None
        between = near.spans[bisect.bisect_right(near.starts, t):k]
        if goal <= till and later and later.start <= till and all(number(bytes.fromhex(x.value)) == m.a for x in [later, *between]):
            held.add(b)
    return Matched(out, len(held), old, repeated, short)


def drop_outliers(matches: list[Match], tol: float) -> list[Match]:
    """A counter's matches with each single value that stands out (the ones around it go on without it) no longer ok, so
    that it counts as a mismatch. A fall that lasts stays."""
    good = [i for i, m in enumerate(matches) if m.ok]
    out = list(matches)
    k = 0
    while k + 1 < len(good):
        x, y = matches[good[k]].b, matches[good[k + 1]].b
        if y >= x - 2 * tol:
            k += 1
            continue
        if k + 2 >= len(good) or matches[good[k + 2]].b >= x - 2 * tol:
            odd = k + 1                                              # one low value
        elif not k or y >= matches[good[k - 1]].b - 2 * tol:
            odd = k                                                  # one high value
        else:
            k += 1
            continue
        out[good[odd]] = out[good[odd]]._replace(ok=False)
        del good[odd]
        k = max(k - 1, 0)
    return out


def separate_moves(matches: list[Match], tol: float, counter: bool) -> dict:
    """Separate rises and falls among the matched values, and the different outside levels matched in each direction.
    A move counts when it is larger than twice the tolerance, so a reading that stood still cannot match both of its ends.
    With falls, a new rise needs a fall before it. A counter never falls: its rises are apart when HOLD seconds
    or more passed between two outside values."""
    good = [m for m in matches if m.ok]
    legs: list[tuple[int, set[float]]] = []
    if counter:
        base = good[0].b if good else 0.0
        group: list[Match] = []
        for i, m in enumerate(good):
            group.append(m)
            if i + 1 == len(good) or good[i + 1].t - m.t >= HOLD:
                if m.b - base > 2 * tol:
                    legs.append((1, {g.b for g in group if g.b > base}))
                    base = m.b
                group = []
        if any(y.b < x.b - 2 * tol for x, y in zip(good, good[1:])):
            legs.append((-1, set()))
    elif good:
        b = [m.b for m in good]
        way, lo, hi = 0, 0, 0     # direction, and positions of the lowest and highest value since the last turn
        turns: list[int] = []
        for i, x in enumerate(b):
            if way <= 0 and x - b[lo] > 2 * tol:
                turns.append(lo)
                way, hi = 1, i
            elif way >= 0 and b[hi] - x > 2 * tol:
                turns.append(hi)
                way, lo = -1, i
            lo, hi = lo if b[lo] <= x else i, hi if b[hi] >= x else i
        if way:
            turns.append(hi if way > 0 else lo)
        legs = [(1 if b[q] > b[p] else -1, set(b[p:q + 1])) for p, q in zip(turns, turns[1:])]
    return {"rises": sum(d > 0 for d, _ in legs), "falls": sum(d < 0 for d, _ in legs),
            "up_levels": len(set().union(*(v for d, v in legs if d > 0))),
            "down_levels": len(set().union(*(v for d, v in legs if d < 0)))}


# -- everything the report needs ---------------------------------------------
class Evidence(NamedTuple):
    days: list[str]  # run days, up to the newest new one
    marks: Marks
    outside: Outside
    watch: list[dict]
    scans: list[dict]
    snaps: list[dict]
    unused: collections.Counter  # kind of file -> how many under runs/<date>/ nothing here reads

    def spans(self, key: str) -> list[Span]:
        return [s for f in self.watch + self.scans for s in f["spans"].get(key, ())] + [
            s._replace(early=f["took"]) for f in self.snaps if not f["untimed"] for s in f["spans"].get(key, ())]


def gather(root: str, days: list[str], checks: list[dict], sigs_by_key: dict[str, list[dict]]) -> Evidence:
    marks = load_marks(root, days)
    provisional = {k: ps for k, v in sigs_by_key.items() if not private_key(k) and (ps := [s for s in v if s["confidence"] == "P"])}
    keys = frozenset(c[side]["did"] for c in checks for side in ("a", "b") if "did" in c[side])
    want = Wanted(provisional, keys, marks.steps, action_steps(marks.steps))
    watch = [(d, p) for d in days for p in crosscheck.watch_log_paths(root, d)]
    return Evidence(days, marks, load_outside(root, days[-1]), _each(read_watch, want, watch),
                    _each(read_scan, want, _files(root, days, "scan-*.jsonl")),
                    _each(read_snapshot, want, _files(root, days, "snap-*.json")), _unused(root, days, {p for _, p in watch}))


def _unused(root: str, days: list[str], watch: set[str]) -> collections.Counter:
    """The files of these run days that no source covers, by kind; a name not known here counts as "other"."""
    out: collections.Counter[str] = collections.Counter()
    for _, path in _files(root, days, "*"):
        name = os.path.basename(path)
        if path in watch or name in ("outside.jsonl", "crosscheck.md") or re.fullmatch(r"scan-.*\.jsonl|snap-.*\.json|(?:.*-)?marks\.jsonl", name):
            continue
        kind = re.match(r"(?:\w+-)?(dtc|ext|discover|identify|unattended|hazard-clears)\b", name)
        out[kind[1] if kind else "other"] += 1
    return out


def same_file_pairs(check: dict, files: list[dict]) -> tuple[list, int, int]:
    """Both of a check's DIDs read in one snapshot (one time for all values), or in one scan within max_age; the files that gave a pair, and
    the pairs left out because a reply was too short for the word."""
    a, b = check["a"]["did"], check["b"]["did"]
    ta, tb = crosscheck.number_or_none(check["a"]), crosscheck.number_or_none(check["b"])
    age, floor = float(check.get("max_age", crosscheck.DEFAULT_MAX_AGE)), check.get("active_above")
    pairs, used, short = [], 0, 0
    for f in files:
        if a not in f["spans"] or b not in f["spans"]:
            continue
        near = Nearest(f["spans"][b])
        got = []
        for s in f["spans"][a]:
            o = near(s.start, age)
            if o:
                x, y = ta(bytes.fromhex(s.value)), tb(bytes.fromhex(o.value))
                if x is None or y is None:
                    short += 1
                    continue
                p = crosscheck.Pair(datetime.datetime.fromtimestamp(s.start), x, y, 0.0)
                if floor is None or abs(p.a) > floor or abs(p.b) > floor:
                    got.append(p)
        pairs += got
        used += bool(got)
    return pairs, used, short


# -- the "Marked steps" section ----------------------------------------------
def _quote(text: str, width: int = 70) -> str:
    """A mark's text, masked before it is cut (a cut identifier would no longer match) and safe inside a table."""
    text = mask(" ".join(text.split())).replace("|", "/")
    return text if len(text) <= width else text[:width] + "..."


def _stamp(t: float) -> str:
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d, %H:%M:%S")


def _hex(word: str) -> str:
    return word if len(word) <= 2 * crosscheck.SHOW_BYTES else word[:2 * crosscheck.SHOW_BYTES] + ".."


def at_least(k: int, expected: float) -> float:
    """Chance of k or more events when `expected` are expected (Poisson)."""
    if not expected:
        return float(k <= 0)
    return max(0.0, 1 - sum(math.exp(i * math.log(expected) - expected - math.lgamma(i + 1)) for i in range(k)))


def seen_words(sid: str, key: str, watch: list[dict]) -> tuple[set[str], int]:
    """A signal's different values over all logs, and its changes that count neither way."""
    got = [f["changes"][(sid, key)] for f in watch if (sid, key) in f["changes"]]
    return set().union(*(c["words"] for c in got)), sum(c["unknown"] for c in got)


def single_changes(logs: list[tuple[str, dict]]) -> list[tuple[tuple[str, str], int | None, float, set[str]]]:
    """(change, mark index or None, time, logs) of each change, one that several logs saw taken once."""
    out: list[tuple[tuple[str, str], int | None, float, set[str]]] = []
    last: dict[tuple[str, str], int] = {}
    for t, name, old, new, mark in sorted(((t, n, a, b, i) for n, c in logs for t, a, b, i in c["events"]), key=lambda x: x[:2]):
        at = last.get((old, new))
        if at is not None and t - out[at][2] <= SAME_CHANGE and name not in out[at][3]:
            out[at][3].add(name)
            continue
        last[(old, new)] = len(out)
        out.append(((old, new), mark, t, {name}))
    return out


def few_state_result(sig: dict, key: str, watch: list[dict], marks: list[tuple[float, str]]) -> tuple[list[str], str, list[str]]:
    """(report lines, evidence when a change and its reverse each followed two marks, logs) of one signal."""
    sid = sig["id"]
    used = [(f["name"], c) for f in watch if (c := f["changes"].get((sid, key))) and c["events"]]
    marked: dict[tuple[str, str], dict[int, int]] = {}
    alone: collections.Counter[tuple[str, str]] = collections.Counter()
    logs: dict[tuple[str, str], set[str]] = {}
    for tr, i, t, names in single_changes(used):
        if i is None:
            alone[tr] += 1
            continue
        logs.setdefault(tr, set()).update(names)
        by = marked.setdefault(tr, {})
        if not any(abs(marks[i][0] - marks[j][0]) <= SAME_MARK for j in by):
            by[i] = round(t - marks[i][0])
    if len(seen_words(sid, key, watch)[0]) > FEW or not marked:
        return [], "", []
    near = _seconds(x for _, c in used for x in c["near"])
    away = _seconds(x for _, c in used for x in c["near"] + c["away"]) - near
    counted: dict[tuple[str, str], list[int]] = {}  # marks that count towards a proposal
    why: dict[tuple[str, str], str] = {}
    for tr, by in marked.items():
        both_ways = set(by) & set(marked.get(tr[::-1], ()))
        counted[tr] = sorted(set(by) - both_ways)
        if both_ways:
            why[tr] = " %d also followed by the reverse: jitter." % len(both_ways)
    both = [tr for tr in marked if tr[0] < tr[1] and len(counted[tr]) >= 2 and len(counted.get(tr[::-1], ())) >= 2]
    for tr in list(both):
        reason = ""
        if away < MIN_AWAY:
            reason = " Only %d s without marks: cannot be judged." % away
        elif math.prod(at_least(len(counted[x]), alone[x] / away * near) for x in (tr, tr[::-1])) >= CHANCE_MAX ** 2:
            reason = " As frequent without marks: not proposed."
        if reason:
            both.remove(tr)
            for x in (tr, tr[::-1]):
                why[x] = why.get(x, "") + reason
    lines = []
    ranked = sorted(marked, key=lambda tr: (-len(marked[tr]), tr))
    for tr in ranked[:8]:
        by = marked[tr]
        shown = "; ".join("%s %+d s \"%s\"" % (_stamp(marks[i][0]), secs, _quote(marks[i][1])) for i, secs in sorted(by.items())[:3])
        lines.append("  - %s -> %s: %d mark(s), %d time(s) with no mark near.%s %s%s" % (
            _hex(tr[0]), _hex(tr[1]), len(by), alone[tr], why.get(tr, ""), shown, "; ..." if len(by) > 3 else ""))
    if len(ranked) > 8:
        lines.append("  - %d more change(s) after marks" % (len(ranked) - 8))
    both.sort(key=ranked.index)

    def texts(tr: tuple[str, str]) -> str:
        named = list(dict.fromkeys(_quote(marks[i][1], 40) for i in counted[tr]))
        return ", ".join('"%s"' % x for x in named[:3]) + (", ..." if len(named) > 3 else "")

    evidence = "; ".join("%s -> %s after %d marks (%d with no mark near): %s; back after %d (%d): %s" % (
        _hex(x), _hex(y), len(counted[(x, y)]), alone[(x, y)], texts((x, y)),
        len(counted[(y, x)]), alone[(y, x)], texts((y, x))) for x, y in both)
    return lines, evidence, sorted(set().union(*(logs[tr] | logs[tr[::-1]] for tr in both)))


def chance(on: int, off: int, with_on: int, with_off: int, n: int) -> float:
    """The module docstring's probability; with_on and with_off are the control windows that moved the on and off way."""
    return min(1.0, 2 * ((with_on + 1) / (n + 1)) ** on * ((with_off + 1) / (n + 1)) ** off)


def quantity_result(sid: str, key: str, watch: list[dict]) -> tuple[list[str], str, list[str]]:
    """As few_state_result, for a number's moves after on/off steps against its control windows."""
    steps: dict[tuple[str, str, int], dict[float, float]] = {}
    control: dict[int, dict[float, int]] = {w: {} for w in WINDOWS}  # by start, so a copied log adds nothing
    logs: dict[str, set[str]] = {}
    for f in watch:
        m = f["moves"].get((sid, key))
        if m:
            for (family, way, w), by in m["steps"].items():
                for t, c in by.items():
                    steps.setdefault((family, way, w), {}).setdefault(t, c)
                logs.setdefault(family, set()).add(f["name"])
            for w in WINDOWS:
                control[w].update(m["control"][w])
    lines: list[str] = []
    evidence = ""
    used: set[str] = set()
    for family in sorted({a[0] for a in ACTIONS}):
        best: tuple[float, str] | None = None
        for w in WINDOWS:
            on, off = list(steps.get((family, "on", w), {}).values()), list(steps.get((family, "off", w), {}).values())
            if len(on) < 2 or len(off) < 2:
                continue
            up, down, same = (sum(c == way for c in control[w].values()) for way in (1, -1, 0))
            n = up + down + same
            sign = 1 if sum(c > 0 for c in on) >= sum(c < 0 for c in on) else -1
            hit_on, hit_off = sum(c * sign > 0 for c in on), sum(c * sign < 0 for c in off)
            text = "%s, %d s: on %d of %d %s (median %+g), off %d of %d %s (median %+g); control windows %d up, %d down, %d same" % (
                family, w, hit_on, len(on), "up" if sign > 0 else "down", sorted(on)[len(on) // 2],
                hit_off, len(off), "down" if sign > 0 else "up", sorted(off)[len(off) // 2], up, down, same)
            p = chance(len(on), len(off), up if sign > 0 else down, down if sign > 0 else up, n)
            good = hit_on == len(on) and hit_off == len(off)
            if good and n >= MIN_CONTROLS:
                text += "; by chance %.2g" % p
                if p < CHANCE_MAX and (best is None or p < best[0]):
                    best = (p, text)
            elif good:
                text += "; too few control windows to judge"
            lines.append("  - " + text)
        if best:
            evidence += ("; " if evidence else "") + best[1]
            used |= logs[family]
    return lines, evidence, sorted(used)


def marked_steps(ev: Evidence, sigs_by_key: dict[str, list[dict]]) -> tuple[list[str], list[tuple[str, str, str, str]]]:
    """The section's lines and its rows for "Proposed changes"."""
    marks = ev.marks.steps
    seen = {k for f in ev.watch for k in f["changes"]}
    counts = collections.Counter(a[1:] for a in action_steps(marks))
    out = ["Provisional signals in all watch logs up to these runs. A change counts for a mark up to %d s after it; numbers with more "
           "than %d values are only compared around on/off steps (%s)." % (
               AFTER, FEW, ", ".join("%s %s %d" % (f, w, counts[(f, w)]) for f, w, _ in ACTIONS)), ""]
    rows = []
    left: dict[str, list[str]] = {}  # why a signal has no lines -> signals
    private = 0
    for key in sorted(sigs_by_key):
        for sig in sigs_by_key[key]:
            sid = sig["id"]
            if sig["confidence"] != "P":
                continue
            if private_key(key):
                private += 1
                continue
            name = "%s on %s" % (sid, key[:4])
            if (sid, key) not in seen:
                left.setdefault("In no watch log, so not tested", []).append(name)
                continue
            state = few_state_result(sig, key, ev.watch, marks)
            number = quantity_result(sid, key, ev.watch) if _is_number(sig) else ([], "", [])
            words, unknown = seen_words(sid, key, ev.watch)
            if not words:
                left.setdefault("No usable reading (refused, no response or too short), not tested", []).append(name)
                continue
            many = len(words) > FEW
            if many and not number[0]:
                left.setdefault("More than %d values and fewer than two on and two off steps with a value at both ends, not tested" % FEW
                                if _is_number(sig) else "Too many values (more than %d), not tested" % FEW, []).append(name)
                continue
            lines = state[0] + number[0]
            if not lines:
                left.setdefault("Watched, but no change after a mark", []).append(
                    name + (" (%d change(s) counted for neither: polling gap or failed read)" % unknown if unknown else ""))
                continue
            if unknown and not many:
                lines.append("  - %d change(s) counted for neither: first seen after a break in polling or a failed read, mark not covered by polling, or just before a mark" % unknown)
            out += ["- %s on %s:" % (sid, key)] + lines
            for (_, evidence, logs), what in ((state, "changed at 2+ marks in both directions"),
                                              (number, "moved one way at every on step and back at every off step (2+ each)")):
                if evidence:
                    more = " +%d more" % (len(logs) - 4) if len(logs) > 4 else ""
                    rows.append(("%s (P) on %s" % (sid, key[:4]), what + ": ready for owner review for C",
                                 evidence, ", ".join(logs[:4]) + more))
    for reason, names in sorted(left.items()):
        out += ["", "%s (%d): %s." % (reason, len(names), ", ".join(names))]
    if private:
        out += ["", "Private, never read by crosscheck: %d." % private]
    return out, rows


# -- the "Sources" section ---------------------------------------------------
def source_lines(ev: Evidence, new_days: list[str]) -> list[str]:
    rows = []

    def row(label: str, days: collections.Counter, records: str, notes: list[str]) -> None:
        missing = [d for d in new_days if not days[d]]
        new = "%d" % sum(days[d] for d in new_days) + ("; **none on %s**" % ", ".join(missing) if missing else "")
        rows.append("| %s | %d | %s | %s | %s |" % (label, len([d for d in days if days[d]]), records, new, "; ".join(notes) or "-"))

    def absent(label: str) -> None:
        rows.append("| %s | **absent** | - | - | - |" % label)

    def files(label: str, got: list[dict], unit: str, notes: dict[str, str]) -> None:
        if not got:
            absent(label)
            return
        days: collections.Counter[str] = collections.Counter()
        for f in got:
            days[f["day"]] += f["n"]
        counts = {k: sum(f.get(k, 0) for f in got) for k in notes} | {"empty": sum(not f["n"] and not f.get("broken") for f in got)}
        row(label, days, "%d %s in %d file(s)" % (sum(days.values()), unit, len(got)),
            ["%d %s" % (counts[k], text) for k, text in (notes | {"empty": "file(s) with no " + unit}).items() if counts[k]])

    files("Watch logs", ev.watch, "readings", {})
    files("Snapshots", ev.snaps, "values", {"broken": "file(s) that cannot be read", "untimed": "with no usable time: not compared with outside measures"})
    files("Scans", ev.scans, "answered reads", {"broken": "answered line(s) cut short or with no hex data", "untimed": "read(s) with no time of day: not paired"})
    m = ev.marks.files
    if m["records"] or m["bad"]:
        row("Marks (marks.jsonl)", m["days"], str(m["records"]), ["%d line(s) not read" % m["bad"]])
    else:
        absent("Marks (marks.jsonl)")
    log = ev.marks.log
    if log is None:
        absent("Session log (local/session-log.md)")
    else:
        row("Session log (local/session-log.md)", log["days"], str(log["records"]), [
            "%d not in marks.jsonl and added; %d left out, no date; %d left out, no seconds in the time" % (
                log["added"], log["undated"], log["untimed"])])
    o = ev.outside
    if o.days or o.bad:
        notes = ["%d line(s) not read" % o.bad] + ["%s has more than one unit: not compared" % n for n in o.mixed]
        notes += ["%d gap(s)" % o.gaps] if o.gaps else []
        notes += ["%s (%s) %d" % (n, _quote(o.units[n], 10), len(v)) for n, v in sorted(o.values.items())]
        row("Outside measures (outside.jsonl)", o.days, str(sum(o.days.values())), notes)
    else:
        absent("Outside measures (outside.jsonl)")
    if ev.unused:
        rows.append("| Not used | - | %d file(s) | - | %s |" % (sum(ev.unused.values()), ", ".join("%s %d" % kv for kv in sorted(ev.unused.items()))))
    return ["| Source | Days | Records | On the new day(s) | Notes |", "|---|---|---|---|---|", *rows, "",
            "%d mark(s) made by hand, each counted once; automatic ones left out." % len(ev.marks.steps)]
