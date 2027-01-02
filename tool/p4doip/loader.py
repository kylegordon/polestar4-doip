"""The one way to read runs/ for an analysis: watch logs, snapshots, scans and marks. Offline, read-only.

    from p4doip import loader
    runs = loader.Archive()                      # or Archive(root, days=[...])
    for w in runs.watches(having=["1631:D003"]): # one watch log at a time
        w.spans("1631:D003")                     # when each value was current
        w.changes("1631:D003")                   # its changes, only those whose time is known
        w.at("1631:D003", t)                     # its value at a time, or None
    for s in runs.snapshots(): s.values          # {"MOD:DID": hex}
    for s in runs.scans(): s.reads               # {"MOD:DID": [(time or None, hex)]}
    runs.marks().steps                           # [(time, text)], marks made by hand

It builds on analysis.readings (the lines), analysis.clock_events (when the watch was polling) and sources.Runs, and settles
what each script used to settle for itself:
- a failed read (NRC, NACK, no response) is no value: it ends the one before it;
- a watch logs a DID only when its value differs from the pass before, so a value stands until the DID's next line, but never
  through time in which nothing was polled. After a lost connection the same watch goes on: a DID that stays silent was read
  again unchanged, which is certain once its first pass is over: at its pass line, or in a log without them after
  sources.Runs.settle seconds. A new watch in the same file starts with no value;
- a change first seen in that first pass happened at an unknown time while nothing was polled, so changes() leaves it out;
- a log that was copied from another machine under a second name counts once: the longest copy (`copies` names the others);
- a last line without its end was cut while it was written: it is not read, and counted with the lines not understood;
- noisy, baseline-noise and MUTED lines are readings like any other;
- bare HH:MM:SS stamps roll over at midnight and count as UTC, stamps with an offset are turned into UTC;
- DIDs that hold an identifier or a position (privacy.identifier_key) are dropped before anything is kept. Their number is
  given (`private`), never their names or values. A reply of which only some bytes are private (privacy.PARTLY_PRIVATE) is kept, with
  zeros for those bytes: a change in them alone is not seen;

Times are UTC, in seconds since 1970, cut to the whole second so that old logs and those with millisecond stamps read the same.
Archive(exact=True) keeps the milliseconds.

The index. What was read is kept in local/index/runs.sqlite, one row per file and DID, so a second analysis does not read the
logs again. Every Archive compares the size and time of each file with it first: a new or changed file is read again, and so is
one that could not be opened; a deleted one is dropped, and everything is read again when the code that reads the files has changed. The index holds no
private DID. It can be deleted at any time. Where it cannot be written, the files are read into memory instead.
"""
import bisect
import collections
import datetime
import glob
import hashlib
import itertools
import json
import math
import os
import re
import sqlite3
import statistics
import sys
import urllib.request
import zlib
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Callable, Iterable, Iterator, NamedTuple

from . import analysis, crosscheck, privacy, sources, store
from .sources import Runs, Span, epoch

INDEX = ("local", "index", "runs.sqlite")   # under the root; P4_INDEX puts it elsewhere (a root that cannot be written)
KEY = re.compile(r"[0-9A-F]{4}:[0-9A-F]{4}")
WORKERS = 8
POOL_FROM = 32   # fewer files than this are read in this process
HEAD = 5         # reading lines (none of a private DID) by which a copy of a log is known: the gateway serves one watch at a time
BATCH = 200      # files per transaction: a build that is stopped keeps what it has
WAIT_S = 60      # for another process that is writing the index
IN_ONE_QUERY = 200
KINDS = ("watch", "snap", "scan")


class Read(NamedTuple):
    t: float
    value: str   # hex, or a failure text ("NRC 22", "NACK 06", "no response")
    kind: str    # analysis.Reading.kind
    n: int       # position among the log's reading lines: gives the order within one second


class Segment(NamedTuple):
    """A stretch in which the watch was polling."""
    start: float
    end: float
    new: bool    # a new watch began here: no value from before counts
    first: int   # reading lines of the log before it
    read: float | None = None   # when its first finished pass ended, by the pass lines
    read_n: int = 0             # reading lines of the log before that pass line


class Change(NamedTuple):
    t: float
    old: str
    new: str


class Pair(NamedTuple):
    t: float
    a: Any
    b: Any


class Watch:
    """One watch log. `reads` holds the DIDs asked for (every one that is not private, unless `keys` was given)."""

    def __init__(self, day: str, name: str, info: dict, reads: dict[str, list[Read]]):
        self.day, self.name, self.reads = day, "%s/%s" % (day, name), reads
        self.segments = [Segment(*s) for s in info["segments"]]
        self.runs = Runs([(s.start, s.end) for s in self.segments], info["per_pass"], info["slowed"])
        self._lost = info["lost"]          # per stretch: a lost connection ended it, which can be in the middle of a pass
        self.per_pass = info["per_pass"]   # DIDs read per pass, 0 when the log does not say
        self._slowed = info["slowed"]      # the longest pass of a watch with --gap or --timeout (analysis.readings, "paced"), else 0
        self.passes: list[Any] = [analysis.Pass(*p) for p in info["passes"]]   # Pass.t is in seconds since 1970 here
        self.lines, self.unparsed, self.private = info["lines"], info["unparsed"], info["private"]
        self._starts = [s.first for s in self.segments]
        self._spans: dict[str, list[Span]] = {}

    @property
    def pass_s(self) -> float:
        """Seconds one pass can take: at the gateway's usual rate, or as long as a watch with --gap or --timeout took. 0 when the log does not say."""
        return max(self.per_pass / sources.READS_PER_S, self._slowed)

    @property
    def usual_pass_s(self) -> float:
        """Seconds a pass usually takes, for counting passes: one pass full of missed reads does not make a slowed watch slower throughout."""
        return statistics.median(p.seconds for p in self.passes) if self._slowed and self.passes else self.pass_s

    def _segment(self, n: int) -> int:
        """The segment that reading line n belongs to. By line and not by time: two can share a second."""
        return max(bisect.bisect_right(self._starts, n) - 1, 0)

    def _known_from(self, k: int) -> tuple[float, int]:
        """(time, reading line) from which stretch k, a resumed one, has read every DID again. The line is 0 when only the time is known."""
        seg = self.segments[k]
        if not any(lo <= seg.first <= hi and lo < p.before <= hi for lo, hi in self.watches() for p in self.passes):
            return seg.start + self.runs.settle, 0
        return (seg.read, seg.read_n) if seg.read is not None else (math.inf, sys.maxsize)

    def seconds(self) -> float:
        return sum(s.end - s.start for s in self.segments)

    def spans(self, key: str) -> list[Span]:
        """(start, end, hex value) of each stretch in which the DID's value is known, in time order. One value has several
        when polling stopped in between. The last ends with the last reading or pass line of the log: nothing shows how long it went on."""
        if key not in self._spans:
            self._spans[key] = self._make_spans(self.reads.get(key, []))
        return self._spans[key]

    def _make_spans(self, reads: list[Read]) -> list[Span]:
        out: list[Span] = []
        for i, r in enumerate(reads):
            if analysis.payload(r.value) is None:
                continue
            nxt = reads[i + 1] if i + 1 < len(reads) else None
            k = self._segment(r.n)
            last = self._segment(nxt.n) if nxt else len(self.segments) - 1
            start = r.t
            while True:
                seg = self.segments[k]
                end = nxt.t if nxt and k == last else seg.end
                if start <= end or k == self._segment(r.n):
                    out.append(Span(start, max(start, end), r.value))
                k += 1
                if k > last or self.segments[k].new:
                    break
                start = self._known_from(k)[0]
        return sorted(out, key=lambda s: s.start)

    def at(self, key: str, t: float) -> str | None:
        """The value read at t, or None when it is not known. Where one value ends and the next begins, the new one."""
        spans = self.spans(key)
        i = bisect.bisect_right(spans, t, key=lambda s: s.start) - 1
        return spans[i].value if i >= 0 and t <= spans[i].end else None

    def _in_first_pass(self, k: int, r: Read) -> bool:
        t, n = self._known_from(k)
        return r.n < n if n else r.t < t

    def changes(self, key: str) -> list[Change]:
        """Changes from one read value to another whose time is known to about one pass."""
        out = []
        for a, b in zip(self.reads.get(key, []), self.reads.get(key, [])[1:]):
            if a.value == b.value or analysis.payload(a.value) is None or analysis.payload(b.value) is None:
                continue
            i, k = self._segment(a.n), self._segment(b.n)
            if any(s.new for s in self.segments[i + 1:k + 1]) or i != k and self._in_first_pass(k, b):
                continue
            out.append(Change(b.t, a.value, b.value))
        return out

    def readings(self, keys: Iterable[str] | None = None) -> list[analysis.Reading]:
        """The kept readings (of `keys`) as analysis.Reading in file order, for the functions that take those."""
        rows = sorted((r.n, key, r) for key in (self.reads if keys is None else keys) for r in self.reads.get(key, []))
        return [analysis.Reading(_naive(r.t), key, r.value, r.kind) for _, key, r in rows]

    def watches(self) -> list[tuple[int, int]]:
        """The reading lines (from, up to) of each watch in the file; a resumed one is one watch."""
        firsts = [s.first for s in self.segments if s.new]
        return [(lo, hi) for lo, hi in zip([0, *firsts], [*firsts, self.lines + 1]) if lo < hi]

    def apart(self, a: str, b: str, lo: int, hi: int) -> float | None:
        """Seconds from a's read to b's within a pass, in the watch of the lines lo to hi; None when it does not read both. A DID's place
        in the pass is that of its first line, counted from the start of the stretch of polling the line is in: the first pass can be cut
        short by a lost connection, and the rest of it comes minutes later."""
        first = [next((r for r in self.reads.get(k, []) if lo <= r.n < hi), None) for k in (a, b)]
        if first[0] is None or first[1] is None:
            return None
        x, y = (r.t - self.segments[self._segment(r.n)].start for r in first if r)
        return y - x

    def pairs(self, a: str, b: str, ta: Callable, tb: Callable, max_age: float | None = None) -> list[Pair]:
        """The polling passes in which a or b logged a reading, with both values (crosscheck.pair_reads; ta and tb turn a payload
        into what is wanted of it). Each watch in the file is paired by itself. Empty when the two are read more than max_age apart in a pass (None: any
        distance the pass lines show to be one pass, else as far as a pass of that many reads takes).
        With pass lines in the log a pass is what lies between two of them, and one that was cut is left out. Without them the lines
        of one pass are told by their times, to about a second, so a watch that comes round faster can pair readings a few passes
        apart; and nothing is paired in the first pass after a break, when the DID that is silent may not have been read again, nor in
        the last one before a lost connection, unless the DID read second has a line there."""
        out: list[Pair] = []
        for lo, hi in self.watches():
            part = Watch.__new__(Watch)
            part.reads = {k: [r for r in self.reads.get(k, []) if lo <= r.n < hi] for k in (a, b)}
            rs = part.readings()
            gap = self.apart(a, b, lo, hi)
            by_pass = any(lo < p.before <= hi for p in self.passes)
            limit = max_age or (math.inf if by_pass else max(crosscheck.DEFAULT_MAX_AGE, self.pass_s))
            if gap is None or abs(gap) > limit:
                continue
            if by_pass:
                out += self._pairs_by_pass(sorted((r for k in (a, b) for r in part.reads[k]), key=lambda r: r.n), {id(r) for r in part.reads[a]}, ta, tb, lo, hi)
                continue
            second = [r.t for r in max((part.reads[k] for k in (a, b)), key=lambda x: x[0].n)]     # by line: both can carry one second
            for p in crosscheck.pair_reads(rs, a, b, ta, tb, limit):
                t = epoch(p.t)
                i = self.runs.at(t)
                if i is not None and self._lost[i] and self.segments[i].end - t <= max(1.0, self.pass_s) and not any(
                        t <= x <= self.segments[i].end for x in second):
                    continue
                if i is None or self.segments[i].new or not self.runs.fresh(i, t):
                    out.append(Pair(t, p.a, p.b))
        return out

    def _pairs_by_pass(self, reads: list[Read], of_a: set[int], ta: Callable, tb: Callable, lo: int, hi: int) -> list[Pair]:
        ends = {p.before: p.t for p in reversed(self.passes)}
        edges = sorted({n for n in (*ends, *self._starts, hi) if lo < n <= hi})
        out = []
        now: list[Any] = [None, None]
        i = 0
        first = None      # the time of the first reading not in a pair yet: that of a cut pass counts in the next one that is finished
        for edge in edges:
            while i < len(reads) and reads[i].n < edge:
                r = reads[i]
                first = r.t if first is None else first
                p = analysis.payload(r.value)
                side = 0 if id(r) in of_a else 1
                now[side] = (ta, tb)[side](p) if p else None
                i += 1
            if first is not None and edge in ends:
                if None not in now:
                    out.append(Pair(ends[edge] if any(first < s.start <= ends[edge] for s in self.segments) else first, now[0], now[1]))
                first = None
        return out


class Snapshot(NamedTuple):
    day: str
    name: str
    t: float | None          # None: the file gives no usable time
    values: dict[str, str]   # answered reads only
    failed: int
    private: int


class Scan(NamedTuple):
    day: str
    name: str
    reads: dict[str, list[tuple[float | None, str]]]  # answered reads only; None: the record gives a date alone
    status: dict[str, int]   # records per status, answered ones included
    broken: int              # records that cannot be used
    private: int


def _naive(t: float) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).replace(tzinfo=None)


# -- reading one file ----------------------------------------------------------
def _watch(day: str, path: str) -> tuple[dict, dict[str, list]]:
    st: dict = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    cut = bool(lines) and not lines[-1].endswith("\n")
    rs = analysis.readings(lines[:-1] if cut else lines, datetime.date.fromisoformat(day), st, utc=True, exact=True)
    st["unparsed"] += cut
    events, _, last = analysis.clock_events(rs, st["break_info"], {r.key for r in rs})
    segments: list[list] = []
    start: tuple[float, bool, int] | None = None
    n = 0
    for at, kind, _, _ in events:
        t = epoch(at)
        if kind == "stop":
            if start:
                segments.append([start[0], max(start[0], t), *start[1:]])
            start = None
        elif kind == "restart" or start is None:
            start = (t, kind == "restart", n)
        n += kind == "read"
    if start and last is not None:
        segments.append([start[0], max(start[0], epoch(last)), *start[1:]])
    errors = {epoch(b[0]) for b in st["break_info"] if b[1] == "error"}
    lost = [s[1] in errors for s in segments]
    # A pass line belongs to the stretch that was running. It proves that the polling went on until then, though nothing changed.
    for p in st["passes"]:
        seg = next((s for s in reversed(segments) if s[0] <= epoch(p.t) and s[3] <= p.before), None)
        if seg:
            seg[1] = max(seg[1], epoch(p.t))
            if len(seg) == 4:
                seg += [epoch(p.t), p.before]
    reads: dict[str, list] = {}
    private = set()
    for n, r in enumerate(rs):
        if privacy.identifier_key(r.key):
            private.add(r.key)
        else:
            reads.setdefault(r.key, []).append([epoch(r.t), r.value, r.kind, n])
    first = [[r.t.isoformat(), r.key, r.value] for r in itertools.islice((r for r in rs if not privacy.identifier_key(r.key)), HEAD)]
    reads_per_pass = st["break_info"][0][3] if st["break_info"] else None
    heads = [hashlib.sha256(json.dumps([reads_per_pass, first[:n + 1]]).encode()).hexdigest() for n in range(len(first))]
    return {"heads": heads, "segments": segments, "lost": lost, "per_pass": max((b[3] or 0 for b in st["break_info"]), default=0), "slowed": max(st["paced"].values(), default=0), "lines": len(rs),
            "passes": [[epoch(p.t), *p[1:]] for p in st["passes"]], "unparsed": st["unparsed"], "private": len(private)}, reads


def _usable(key: str) -> bool:
    return bool(KEY.fullmatch(key))


def _is_hex(value) -> bool:
    return isinstance(value, str) and analysis.payload(value) is not None


def _snap(day: str, path: str) -> tuple[dict, dict[str, list]]:
    with open(path, encoding="utf-8") as f:
        snap = json.load(f)
    values = {str(k).upper(): v for k, v in snap["values"].items()}
    kept = {k: v for k, v in values.items() if _usable(k) and not privacy.identifier_key(k)}
    good = {k: privacy.screen_partly(k, v.lower()) for k, v in kept.items() if _is_hex(v)}
    return ({"t": sources._utc(snap.get("t")), "failed": len(kept) - len(good), "private": len([k for k in values if _usable(k)]) - len(kept)},
            {k: [v] for k, v in good.items()})


def _scan(day: str, path: str) -> tuple[dict, dict[str, list]]:
    status: collections.Counter[str] = collections.Counter()
    reads: dict[str, list] = {}
    broken = 0
    private = set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except ValueError:
                broken += 1
                continue
            if not isinstance(r, dict):
                broken += 1
                continue
            if "did" not in r:   # a run's header, or the mark of a repaired file
                continue
            status[str(r.get("status"))] += 1
            if r.get("status") != "ok":
                continue
            key = "%s:%s" % (str(r.get("tgt")).upper(), str(r["did"]).upper())
            if not _usable(key) or not _is_hex(r.get("data")):
                broken += 1
            elif privacy.identifier_key(key):
                private.add(key)
            else:
                reads.setdefault(key, []).append([sources._utc(r.get("t")), privacy.screen_partly(key, r["data"].lower())])
    return {"status": status, "broken": broken, "private": len(private)}, reads


def _parse(item: tuple[str, str, str]) -> tuple[str, dict[str, bytes]]:
    """(info as JSON, {DID: its rows as packed JSON}) of one file. One that cannot be read has "error" in its info."""
    kind, day, path = item
    try:
        info, reads = {"watch": _watch, "snap": _snap, "scan": _scan}[kind](day, path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        info, reads = {"error": type(e).__name__, "again": isinstance(e, OSError)}, {}    # "again": the file may be fine
    return json.dumps(info), {k: zlib.compress(json.dumps(v, separators=(",", ":")).encode(), 1) for k, v in reads.items()}


# -- the index -----------------------------------------------------------------
def _fingerprint() -> str:
    """Of the code that decides what the index holds."""
    h = hashlib.sha256()
    for module in (analysis, crosscheck, privacy, sources, sys.modules[__name__]):
        with open(str(module.__file__), "rb") as f:
            h.update(f.read())
    return h.hexdigest()


SCHEMA = """
CREATE TABLE IF NOT EXISTS code(fingerprint TEXT);
CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, day TEXT, name TEXT, size INTEGER, mtime INTEGER,
                                 info TEXT, UNIQUE(day, name));
CREATE TABLE IF NOT EXISTS reads(file INTEGER, key TEXT, data BLOB, PRIMARY KEY(file, key)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS reads_key ON reads(key);
"""


def _open(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=WAIT_S, isolation_level=None)
    try:
        db.execute("PRAGMA synchronous=OFF")   # it can always be built again
        db.executescript(SCHEMA)
        want = _fingerprint()
        if db.execute("SELECT fingerprint FROM code").fetchall() != [(want,)]:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT fingerprint FROM code").fetchall() != [(want,)]:
                for table in ("reads", "files", "code"):
                    db.execute("DELETE FROM %s" % table)
                db.execute("INSERT INTO code VALUES (?)", (want,))
            db.execute("COMMIT")
    except BaseException:
        db.close()
        raise
    return db


def _listed(root: str, days: Iterable[str]) -> dict[tuple[str, str], tuple[str, str, int, int]]:
    """(day, file name) -> (kind, path, size, time) of the files to read."""
    out = {}
    for day in days:
        d = os.path.join(root, "runs", day)
        for kind, paths in (("watch", crosscheck.watch_log_paths(root, day)), ("snap", glob.glob(os.path.join(d, "snap-*.json"))),
                            ("scan", glob.glob(os.path.join(d, "scan-*.jsonl")))):
            for p in sorted(paths):
                try:
                    st = os.stat(p)
                except FileNotFoundError:   # removed since it was listed
                    continue
                out[(day, os.path.basename(p))] = (kind, p, st.st_size, st.st_mtime_ns)
    return out


def index_path(root: str) -> str:
    return os.environ.get("P4_INDEX") or os.path.join(root, *INDEX)


def _may_write(path: str) -> bool:
    """Whether a path given in P4_INDEX may be written: nothing there, an empty file, or a database that is an index."""
    if not os.path.exists(path) or os.path.isfile(path) and not os.path.getsize(path):
        return True
    db = sqlite3.connect("file:%s?mode=ro" % urllib.request.pathname2url(os.path.abspath(path)), uri=True)
    try:
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        db.close()
    return not names or {"reads", "files", "code"} <= names


class Archive:
    """runs/, read through the index. `days`: only these run days (folder names); all of them when None."""

    def __init__(self, root: str | None = None, days: Iterable[str] | None = None, exact: bool = False, _as_it_is: bool = False):
        self.root = root or store.root()
        every = crosscheck.run_days(self.root)
        days = None if days is None else list(days)
        self.days = every if days is None else sorted(set(days) & set(every))
        self.exact = exact
        self._days = set(self.days)
        self.in_memory = False
        self._db = _open(index_path(self.root)) if _as_it_is else self._ready()
        # What an analysis should say about its input: files that cannot be read, lines that were not understood, copies left out.
        self.problems: list[str] = ["no run day %s" % d for d in sorted(set(days or ()) - set(every))]
        self.unparsed = 0
        self.unparsed_in: dict[str, int] = {}
        self.copies: list[tuple[str, str]] = []
        logs = []
        for day, name, info in self._select("SELECT day, name, info FROM files"):
            if day in self._days:
                i = json.loads(info)
                if "error" in i:
                    self.problems.append("%s/%s: not read (%s)" % (day, name, i["error"]))
                if n := i.get("unparsed", 0) + i.get("broken", 0):
                    self.unparsed += n
                    self.unparsed_in["%s/%s" % (day, name)] = n
                if i.get("heads"):
                    logs.append((-i["lines"], -max((s[1] for s in i["segments"]), default=0), day, name, i["heads"]))
        # A copy taken while the log was written holds its first lines: its last mark is one of the longer log's.
        known: set[str] = set()
        for *_, day, name, heads in sorted(logs):
            if heads[-1] in known:
                self.copies.append((day, name))
            else:
                known.update(heads)
        self.problems.sort()

    def _ready(self) -> sqlite3.Connection:
        path = index_path(self.root)
        given = bool(os.environ.get("P4_INDEX"))     # a path someone typed: nothing there is ever deleted
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            if given and not _may_write(path):
                raise OSError("P4_INDEX names a file that is not an index; it is left alone")
            try:
                return self._refreshed(path)
            except sqlite3.OperationalError:   # cannot be written, or another process holds it
                raise
            except sqlite3.DatabaseError as e:
                if given:
                    raise
                print("the index is damaged (%s): building it again" % e, file=sys.stderr)
                os.unlink(path)
                return self._refreshed(path)
        except (OSError, sqlite3.Error) as e:
            print("no index on disk (%s): reading the files into memory" % e, file=sys.stderr)
            self.in_memory = True
            return self._refreshed(":memory:")

    def _refreshed(self, path: str) -> sqlite3.Connection:
        db = _open(path)
        try:
            self._refresh(db)
        except BaseException:
            db.close()
            raise
        return db

    def _refresh(self, db: sqlite3.Connection) -> None:
        now = _listed(self.root, self.days)
        kept = {(day, name): (id_, size, mtime) for id_, day, name, size, mtime in
                db.execute("SELECT id, day, name, size, mtime FROM files WHERE info NOT LIKE '{\"error\"%\"again\": true}'").fetchall()}
        there = set(crosscheck.run_days(self.root))
        gone = [k for k in db.execute("SELECT day, name FROM files").fetchall() if k not in now and (k[0] in self._days or k[0] not in there)]
        todo = [k for k in now if k not in kept or kept[k][1:] != now[k][2:]]
        for i in range(0, len(gone), BATCH):
            self._write(db, [(k, None, "", {}) for k in gone[i:i + BATCH]])
        if not todo:
            return
        items = [(now[k][0], k[0], now[k][1]) for k in todo]
        if len(todo) < POOL_FROM:
            self._write(db, [(k, now[k], *_parse(x)) for k, x in zip(todo, items)])
            return
        print("reading %d new or changed files of runs/ ..." % len(todo), file=sys.stderr)
        with ProcessPoolExecutor(min(WORKERS, os.cpu_count() or 1)) as pool:
            for i in range(0, len(todo), BATCH):
                part = todo[i:i + BATCH]
                self._write(db, [(k, now[k], *got) for k, got in zip(part, pool.map(_parse, items[i:i + BATCH], chunksize=4))])

    @staticmethod
    def _write(db: sqlite3.Connection, rows: list) -> None:
        db.execute("BEGIN IMMEDIATE")
        try:
            for (day, name), meta, info, reads in rows:
                if meta and db.execute("SELECT 1 FROM files WHERE day=? AND name=? AND size=? AND mtime=? AND info=?", (day, name, *meta[2:], info)).fetchone():
                    continue     # another process was faster
                for (old,) in db.execute("SELECT id FROM files WHERE day=? AND name=?", (day, name)).fetchall():
                    db.execute("DELETE FROM reads WHERE file=?", (old,))
                    db.execute("DELETE FROM files WHERE id=?", (old,))
                if meta is None:
                    continue
                kind, _, size, mtime = meta
                new = db.execute("INSERT INTO files(kind, day, name, size, mtime, info) VALUES (?,?,?,?,?,?)",
                                 (kind, day, name, size, mtime, info)).lastrowid
                db.executemany("INSERT INTO reads VALUES (?,?,?)", [(new, k, v) for k, v in reads.items()])
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise

    def _select(self, sql: str, args: Iterable = ()) -> list[tuple]:
        try:
            return self._db.execute(sql, tuple(args)).fetchall()
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError as e:     # damage in a part that opening it did not touch
            raise SystemExit("the index is damaged (%s): delete %s and run this again" % (e, os.environ.get("P4_INDEX") or os.path.join(*INDEX)))

    def files(self, kind: str, having: Iterable[str] = ()) -> list[tuple[str, str]]:
        """(day, file name) of the chosen days' files of a kind ("watch", "snap", "scan") that hold every DID of `having`,
        without the copies of a log."""
        having = [k.upper() for k in having]
        sql = "SELECT day, name, info FROM files WHERE kind=?" + " AND id IN (SELECT file FROM reads WHERE key=?)" * len(having)
        return sorted((day, name) for day, name, info in self._select(sql, [kind, *having])
                      if day in self._days and not info.startswith('{"error"') and (day, name) not in self.copies)

    def _load(self, day: str, name: str, keys: list[str] | None) -> tuple[dict, dict[str, list]]:
        # One transaction, so that another process cannot replace the file between the statements, and read to its end: no lock is held
        # while the caller works.
        self._select("BEGIN")
        try:
            return self._loaded(day, name, keys)
        finally:
            self._select("COMMIT")

    def _loaded(self, day: str, name: str, keys: list[str] | None) -> tuple[dict, dict[str, list]]:
        rows: list[tuple] = []
        info = self._select("SELECT id, info FROM files WHERE day=? AND name=?", (day, name))
        if not info:
            raise FileNotFoundError("runs/%s/%s was removed while it was being read" % (day, name))
        if keys is None:
            rows = self._select("SELECT key, data FROM reads WHERE file=?", (info[0][0],))
        else:
            for i in range(0, len(keys), IN_ONE_QUERY):
                part = keys[i:i + IN_ONE_QUERY]
                rows += self._select("SELECT key, data FROM reads WHERE file=? AND key IN (%s)" % ",".join("?" * len(part)), [info[0][0], *part])
        return json.loads(info[0][1]), {k: json.loads(zlib.decompress(v)) for k, v in rows}

    def _time(self, t):
        return t if t is None or self.exact else float(math.floor(t))

    def _each(self, kind: str, having: Iterable[str], keys: Iterable[str] | None) -> Iterator[tuple[str, str, dict, dict]]:
        wanted = None if keys is None else sorted({k.upper() for k in keys})
        for day, name in self.files(kind, having):
            yield (day, name, *self._load(day, name, wanted))

    def watch(self, day: str, name: str, keys: Iterable[str] | None = None) -> Watch:
        """One watch log by day and file name."""
        return self._make_watch(day, name, *self._load(day, name, None if keys is None else sorted({k.upper() for k in keys})))

    def _make_watch(self, day: str, name: str, info: dict, reads: dict[str, list]) -> Watch:
        info["segments"] = [[self._time(a), self._time(b), new, n, *([self._time(done[0]), done[1]] if done else [])] for a, b, new, n, *done in info["segments"]]
        info["passes"] = [[self._time(p[0]), *p[1:]] for p in info["passes"]]
        return Watch(day, name, info, {k: [Read(self._time(t), v, kind, n) for t, v, kind, n in rs] for k, rs in reads.items()})

    def watches(self, having: Iterable[str] = (), keys: Iterable[str] | None = None) -> Iterator[Watch]:
        """The watch logs that hold every DID of `having`, in order of day and name, with the readings of `keys` (all: None)."""
        for x in self._each("watch", having, keys):
            yield self._make_watch(*x)

    def snapshots(self, having: Iterable[str] = (), keys: Iterable[str] | None = None) -> Iterator[Snapshot]:
        for day, name, info, reads in self._each("snap", having, keys):
            yield Snapshot(day, "%s/%s" % (day, name), self._time(info["t"]), {k: v[0] for k, v in reads.items()}, info["failed"], info["private"])

    def scans(self, having: Iterable[str] = (), keys: Iterable[str] | None = None) -> Iterator[Scan]:
        for day, name, info, reads in self._each("scan", having, keys):
            yield Scan(day, "%s/%s" % (day, name), {k: [(self._time(t), v) for t, v in rs] for k, rs in reads.items()},
                       info["status"], info["broken"], info["private"])

    def map(self, fn: Callable, items: list, long: bool = False) -> list:
        """[fn(archive, item) for each item], in several processes when that is worth it and the index is on disk. fn is a
        function of a module, not a lambda. long: each item reads all the files, so a few of them are worth it too."""
        if (len(self.files("watch")) if long else len(items)) < POOL_FROM or self.in_memory:
            return [fn(self, x) for x in items]
        with ProcessPoolExecutor(min(WORKERS, os.cpu_count() or 1), initializer=_worker, initargs=(self.root, self.days, self.exact)) as pool:
            return list(pool.map(_in_worker, [(fn, x) for x in items], chunksize=1 if long else 4))

    def marks(self) -> sources.Marks:
        """The hand-made marks of the chosen days (marks.jsonl and local/session-log.md), taken-back ones left out."""
        return sources.load_marks(self.root, self.days)

    def outside(self) -> sources.Outside:
        """The app's, charger's and gauge's values up to the day after the last chosen day."""
        return sources.load_outside(self.root, self.days[-1] if self.days else "0001-01-01")

    def close(self) -> None:
        self._db.close()


_ARCHIVE: Archive | None = None   # of a worker process


def _worker(root: str, days: list[str], exact: bool) -> None:
    global _ARCHIVE
    _ARCHIVE = Archive(root, days, exact, _as_it_is=True)    # what the parent read: a log can be growing


def _in_worker(job: tuple[Callable, Any]) -> Any:
    return job[0](_ARCHIVE, job[1])
