"""Fault codes over time, from the reads saved in runs/ (offline): what `./p4 dtclog` prints and what `./p4 dtc --frames` still has to read.

A status byte mixes two things. Bits 40 (test not completed this cycle), 10 (not completed since the last clear) and 02 (failed this
cycle) also move when the car wakes and runs its tests again, with no fault involved; the other bits only move when something failed,
passed or was cleared. real_change() keeps the two apart.

A freeze frame holds DD00 (the car's clock, 0.1 s) and DD01 (the odometer, km), so a code can be dated. CarClock turns DD00 into time,
from the DD00 values the watches and scans read next to this computer's clock."""
import collections
import datetime
import glob
import json
import os
import re
import statistics
import sys
from typing import NamedTuple

from . import analysis, store
from .client import is_transient

FAILED = 0x2F     # failing, failed this cycle, pending, confirmed, failed since the last clear
NOW = 0x03        # failing now, failed this cycle: the freeze frame may be newer than the last one read
STICKY = 0xAD     # bits that a new cycle alone does not move
RISES = [(0x01, "failing"), (0x02, "failed this cycle"), (0x04, "pending"), (0x08, "confirmed"), (0x80, "warning lamp on")]
FALLS = [(0x01, "not failing now"), (0x04, "no longer pending"), (0x08, "no longer confirmed"), (0x80, "warning lamp off")]
CLOCK_DID, ODOMETER_DID = 0xDD00, 0xDD01


def records(data: bytes) -> dict[str, int]:
    """Code -> status from a 59 02 or 59 0A reply (4-byte records after the availability byte)."""
    return {data[i:i + 3].hex().upper(): data[i + 3] for i in range(3, len(data) - 3, 4)}


def real_change(a: int, b: int) -> bool:
    """False when the two differ only as a new cycle makes them: bit 40 either way, 10 or 02 going off."""
    return bool((a ^ b) & STICKY or b & ~a & 0x12)


def was_reset(a: int, b: int) -> bool:
    """Only clearing the stored results takes 'failed since the last clear' away or brings 'not completed since the last clear' back."""
    return bool(a & ~b & 0x20 or b & ~a & 0x10)


def words(a: int, b: int) -> str:
    out = ["results reset"] if was_reset(a, b) else []
    out += [name for bit, name in RISES if b & ~a & bit]
    if not was_reset(a, b):
        out += [name for bit, name in FALLS if a & ~b & bit]
    return ", ".join(out or ["failed since the last clear"])


# -- saved reads -------------------------------------------------------------
class Read(NamedTuple):
    t: float               # epoch seconds
    kind: str              # "stored" (codes with any status bit set) or "supported" (every code the module knows)
    codes: dict[str, int]  # code -> status


class Frame(NamedTuple):
    t: float               # when it was read
    code: str              # "" in records from before 2026-12-28 that got no answer: the code was not saved
    status: str            # ok, nrc, timeout, nack or lost
    data: bytes            # the whole 59 04 reply
    bits: int | None       # the code's status when the frame was asked for (None: not saved, and the reply does not say)
    refused: bool = False  # the module said no; a timeout, a NACK or a busy reply is not that


class Saved(NamedTuple):
    reads: dict[str, list[Read]]     # module -> its answered lists, oldest first
    silent: dict[str, int]           # module -> lists it refused or did not answer
    frames: dict[str, list[Frame]]
    no_list: dict[str, list[float]]  # module -> when it was asked for the supported codes and gave no list


def epoch(text: object) -> float | None:
    """A record's stamp as epoch seconds; one without an offset is this computer's local time."""
    try:
        return datetime.datetime.fromisoformat(str(text)).timestamp()
    except ValueError:
        return None


def load(root: str, modules: set[str] | None = None) -> Saved:
    """Every fault code list and freeze frame in runs/: ./p4 dtc files, and the lists xscan reads before and after a scan."""
    out = Saved(collections.defaultdict(list), collections.Counter(), collections.defaultdict(list), collections.defaultdict(list))
    for path in sorted(glob.glob(os.path.join(root, "runs", "*", "dtc-????.jsonl")) + glob.glob(os.path.join(root, "runs", "*", "ext-????.jsonl"))):
        name = os.path.basename(path)
        mod = name[4:8].upper()
        if modules is not None and mod not in modules:
            continue
        try:
            recs = list(store.read_jsonl(path))
        except ValueError as e:  # one damaged file must not stop the read of every other module
            print("warning: %s left out: %s" % (path, e), file=sys.stderr)
            continue
        for rec in recs:
            t = epoch(rec.get("t") or rec.get("run"))
            if t is None:
                continue
            if name.startswith("ext-"):
                lists = [(kind, raw) for key in ("dtc_before", "dtc_after") for kind, raw in rec.get(key, {}).items()]
            elif rec.get("kind") == "freeze":
                out.frames[mod].append(_frame(t, rec))
                continue
            elif rec.get("kind") in ("stored", "supported"):
                lists = [(rec["kind"], rec.get("raw") if rec.get("status") == "ok" else "")]
            else:
                continue
            for kind, raw in lists:
                want = "5902" if kind == "stored" else "590a"
                if isinstance(raw, str) and raw[:4].lower() == want:
                    out.reads[mod].append(Read(t, kind, records(bytes.fromhex(raw))))
                else:
                    out.silent[mod] += 1
                    if kind == "supported":
                        out.no_list[mod].append(t)
    for reads in out.reads.values():
        reads.sort(key=lambda r: r.t)
    for frames in out.frames.values():
        frames.sort(key=lambda f: f.t)
    return out


def _frame(t: float, rec: dict) -> Frame:
    data = bytes.fromhex(rec.get("raw") or "") if rec.get("status") == "ok" else b""
    code = data[2:5].hex().upper() if len(data) >= 5 else str(rec.get("dtc") or "")
    asked = rec.get("dtc_status")
    bits = int(asked, 16) if isinstance(asked, str) else data[5] if len(data) > 5 else None
    nrc = rec.get("code")
    return Frame(t, code, str(rec.get("status")), data, bits, rec.get("status") == "nrc" and not (isinstance(nrc, str) and is_transient(int(nrc, 16))))


# -- timeline ----------------------------------------------------------------
class Step(NamedTuple):
    code: str
    old: int
    new: int
    after: float   # last read with the old status
    by: float      # first read with the new one
    real: bool     # False: only the cycle bits moved
    lists: bool    # between the two lists of one read, seconds apart: the module may give the code a different status in each


def history(reads: list[Read]) -> dict[str, list[tuple[float, int]]]:
    """Code -> every (time, status), oldest first. A code missing from a stored list has no status bit set, so it counts as 00 there; one missing
    from a supported list was not reported at all."""
    every = sorted({c for r in reads for c in r.codes})
    return {c: [(r.t, r.codes.get(c, 0)) for r in reads if r.kind == "stored" or c in r.codes] for c in every}


def steps(reads: list[Read]) -> list[Step]:
    """Every change between two reads of a code, oldest first."""
    out = []
    for code, seen in history(reads).items():
        for (t0, a), (t1, b) in zip(seen, seen[1:], strict=False):
            if a != b:
                out.append(Step(code, a, b, t0, t1, real_change(a, b), t1 - t0 < 5))
    return sorted(out, key=lambda s: (s.by, s.after, s.old, s.new, s.code))


def spans(seen: list[tuple[float, int]]) -> list[dict]:
    """One code's statuses in a row, each with its first and last read."""
    out: list[dict] = []
    for t, status in seen:
        if out and out[-1]["status"] == status:
            out[-1]["last"], out[-1]["reads"] = t, out[-1]["reads"] + 1
        else:
            out.append({"status": status, "first": t, "last": t, "reads": 1})
    return out


# -- freeze frames -----------------------------------------------------------
class Snapshot(NamedTuple):
    record: int
    values: dict[int, bytes]  # DID -> value, up to the first DID of unknown length
    whole: bool


def snapshots(data: bytes, lengths: dict[int, int]) -> list[Snapshot]:
    """The records in a 59 04 reply: record number, number of DIDs, then each DID and its value. The reply gives no lengths, so a
    record is read only as far as they are known, and nothing after it."""
    out: list[Snapshot] = []
    i = 6
    while i + 2 <= len(data):
        record, count = data[i], data[i + 1]
        i += 2
        values: dict[int, bytes] = {}
        for _ in range(count):
            did = int.from_bytes(data[i:i + 2], "big")
            n = lengths.get(did)
            if n is None or i + 2 + n > len(data):
                return [*out, Snapshot(record, values, False)]
            values[did] = data[i + 2:i + 2 + n]
            i += 2 + n
        out.append(Snapshot(record, values, True))
    return out


def lengths_for(didmap: dict[str, list[tuple[str, str, int]]], module: str) -> dict[int, int]:
    """DID -> value length: the module's own from docs/did-map.csv, else the one length every other module that answers it has."""
    own, others = {}, collections.defaultdict(set)
    for mod, rows in didmap.items():
        for did, status, n in rows:
            if status == "ok" and n:
                others[int(did, 16)].add(n)
                if mod == module:
                    own[int(did, 16)] = n
    return {d: next(iter(ns)) for d, ns in others.items() if len(ns) == 1} | own


def frames_due(codes: dict[str, int], frames: list[Frame], reads: list[Read], now: float, tries: int = 2) -> list[str]:
    """Codes whose freeze frame is worth a read: they failed at some time, and no frame was read since their failure bits last changed
    or they failed again this cycle. reads: the module's earlier lists. A code whose frame was refused `tries` times is left alone until those
    bits change; one that got no answer `tries` times (the car going to sleep) for a day."""
    out = []
    past = history(reads)
    for code, status in codes.items():
        if not status & FAILED:
            continue
        changed = max((t for t, s in past.get(code, []) if s & FAILED != status & FAILED), default=0.0)  # the same status again may be a new failure
        same = [f for f in frames if f.code == code and f.t > changed and f.bits is not None and f.bits & FAILED == status & FAILED]
        if any(f.status == "lost" for f in same):  # the connection dropped at that very request (--survey): not by itself again
            continue
        got = any(f.status == "ok" for f in same)
        if got and not status & NOW:  # failing or failed this cycle: it may have failed again since, so the caller's own pace decides
            continue
        silent = sum(f.status != "ok" and not f.refused and now - f.t < 86400 for f in same)
        if silent < tries and (got or sum(f.refused for f in same) < tries):
            out.append(code)
    return out


def failed_again(reads: list[Read], frames: list[Frame]) -> set[str]:
    """Codes with a freeze frame that is older than their latest failure: a failure bit came on after it was read."""
    got = {f.code: f.t for f in frames if f.status == "ok"}  # oldest first: the last one stays
    return {s.code for s in steps(reads) if s.new & ~s.old & FAILED and s.by > got.get(s.code, float("inf"))}


# -- the car's clock ---------------------------------------------------------
def clock_seconds(value: bytes) -> float | None:
    """A DD00 value in seconds; None when the module has no time (all FF) or has not been given it yet (counting from 0 for under a day)."""
    n = int.from_bytes(value, "big")
    return None if len(value) != 4 or set(value) == {0xFF} or n < 864000 else n / 10


class CarClock:
    """DD00 (0.1 s) against this computer's clock. The car's clock has stopped for a while at least once, so the readings fall into
    stretches with their own difference; a time between two stretches is only known to lie between two moments."""

    GAP = 60.0  # seconds: differences further apart than this are different stretches

    def __init__(self, points: list[tuple[float, float, str]]):
        """points: (epoch seconds, car clock in seconds, module)."""
        diffs = sorted((t - c, c, mod) for t, c, mod in points)
        groups: list[list[tuple[float, float, str]]] = []
        for p in diffs:
            if groups and p[0] - groups[-1][-1][0] <= self.GAP:
                groups[-1].append(p)
            else:
                groups.append([p])
        # A module whose own DD00 is not the shared clock (not yet set after a restart, or minutes out) makes a group of its own.
        shared = [g for g in groups if len({m for _, _, m in g}) > 1] or sorted(groups, key=len)[-1:]
        # One module alone still shows a new stop of the shared clock when it followed that clock before and counts on from there.
        known, last = {m for g in shared for _, _, m in g}, max((c for g in shared for _, c, _ in g), default=0.0)
        shared += [g for g in groups if g not in shared and {m for _, _, m in g} <= known and min(c for _, c, _ in g) > last]
        # A group that lies inside another's span was read while this computer's clock was wrong: the car's clock only ever loses time.
        ends = [(min(c for _, c, _ in g), max(c for _, c, _ in g)) for g in shared]
        shared = [g for g, (a, b) in zip(shared, ends, strict=True) if not any(x < a and b < y for x, y in ends)]
        self.stretches = []
        for g in shared:
            days = collections.defaultdict(list)
            for d, c, _ in g:
                days[int(c // 86400)].append((c, d))
            knots = [(statistics.median(c for c, _ in v), statistics.median(d for _, d in v)) for _, v in sorted(days.items())]
            self.stretches.append((min(c for _, c, _ in g), max(c for _, c, _ in g), knots))
        self.stretches.sort()

    @staticmethod
    def _at(knots: list[tuple[float, float]], c: float) -> float:
        for (c0, d0), (c1, d1) in zip(knots, knots[1:], strict=False):
            if c0 <= c <= c1:
                return c + d0 + (d1 - d0) * (c - c0) / (c1 - c0)
        return c + (knots[0][1] if c < knots[0][0] else knots[-1][1])

    def when(self, c: float) -> tuple[float, float] | None:
        """The epoch time of a car clock value (seconds) as (earliest, latest); None with no clock readings."""
        if not self.stretches:
            return None
        before = [s for s in self.stretches if s[0] <= c]
        after = [s for s in self.stretches if s[0] > c]
        if not before:
            t = self._at(after[0][2], c)
            return t, t
        t = self._at(before[-1][2], c)
        if c > before[-1][1] and after:  # the clock stopped somewhere between the two stretches
            u = self._at(after[0][2], c)
            return min(t, u), max(t, u)
        return t, t

    @property
    def first(self) -> float | None:
        """The car clock value of the first reading: earlier times assume it never stopped before that."""
        return self.stretches[0][0] if self.stretches else None


def clock_points(root: str) -> list[tuple[float, float, str]]:
    """Every DD00 value read by a watch or scan, with the time it was read."""
    out = []

    def add(t: float | None, value: object, mod: str) -> None:
        if t is not None and isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{8}", value) and (c := clock_seconds(bytes.fromhex(value))) is not None:
            out.append((t, c, mod))

    for path in sorted(glob.glob(os.path.join(root, "runs", "*", "watch-*.log"))):
        try:
            day = datetime.date.fromisoformat(os.path.basename(os.path.dirname(path)))
        except ValueError:
            continue
        with open(path, errors="replace") as f:
            lines = [ln for ln in f if ":DD00 " in ln]
        for r in analysis.readings(lines, day, {}, utc=True) if lines else []:
            if r.key.endswith(":DD00"):
                add(r.t.replace(tzinfo=datetime.timezone.utc).timestamp(), r.value, r.key[:4])
    for path in sorted(glob.glob(os.path.join(root, "runs", "*", "scan-????.jsonl"))):
        with open(path, errors="replace") as f:
            for ln in f:
                if '"DD00"' not in ln:
                    continue
                try:
                    rec = json.loads(ln)
                except ValueError:
                    continue
                if rec.get("did") == "DD00" and "T" in str(rec.get("t")):  # early records have the day only
                    add(epoch(rec["t"]), rec.get("data"), str(rec.get("tgt")))
    return out
