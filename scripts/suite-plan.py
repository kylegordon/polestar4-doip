#!/usr/bin/env python3
"""Which open questions the unattended runner's watch suites answer on a drive, and suites that would answer the rest. Offline.

    scripts/suite-plan.py --root DIR [--runner FILE] [--than FILE] [--drives N]

DIR holds runs/, local/ and catalogue/. --runner is the run.sh to judge (default DIR/local/unattended/run.sh); --than is a second one to compare it with.
It only reads and prints: a proposal is put into run.sh by hand, and the report run again on the result.

A question is a set of DIDs to read in one watch:
- every check in catalogue/checks.yaml: its two DIDs (one, against an outside measure);
- every Provisional signal without a check, and every DID that opens a Leads bullet in docs/findings.md: the DID beside a speed (SPEEDS).
What the logs hold decides what is asked of it:
- no look yet     polled for less than LOOK_S while the car moved: a wide look will do, with or without a speed;
- as its sisters  no look yet, but ENOUGH other modules of the same catalogue entry had one: it can wait;
- still           polled that long and it changed at most STILL times: a drive does not answer it, it needs an action or another state;
- has its drives  ENOUGH drives (twice that against an outside measure) already gave the pairs it needs: what is left is a marked step or an outside measure, not more polling;
- needs a yes     no look yet, in a module the runner calls GATED, never read while the car moved and not in its GATED_OK: the owner decides first;
- open            the rest. Rate: 1 pass a second for a check of two DIDs, 0.2 against an outside measure, and for the others 2 where at least half of the reads differ, 1 from a change in 10 s, else 0.2.
The gateway gives about 24 reads a second, so a suite of N DIDs comes round 24 / N times a second.

The score. Every past drive is driven again through scripts/suite-choice.sh with the runner's lists: speed from the logs (the last one
known holds until the next for the choice; seconds without one count as moving in the share the known ones did), position between two gates
on a straight line, a gate when a watch ends. A question gets a pair for each pass of a suite that holds all its DIDs while the car
moves, times the share of passes in which one of them changes, as the logs show it; one a second at most, which is how the logs are counted. A suite
slower than a signal or lead needs gives it nothing. A question with
no look yet is scored by the seconds it is polled while moving, over all the drives, until they reach LOOK_S. Drives are taken in order, so a rotation that goes on from
drive to drive is scored as such. Not in it: the job queue's work, stops for a scan, and changes that come more often than past watches could show.
Positions are used and never printed.
"""
from __future__ import annotations

import argparse
import bisect
import importlib.util
import itertools
import math
import os
import re
import statistics
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tool"))
from p4doip import census, crosscheck, decode, hazards, loader, privacy, sources, store  # noqa: E402

_spec = importlib.util.spec_from_file_location("suite_replay", HERE / "suite-replay.py")
assert _spec and _spec.loader
sr = sys.modules.get("suite_replay") or importlib.util.module_from_spec(_spec)
if "suite_replay" not in sys.modules:
    sys.modules["suite_replay"] = sr
    _spec.loader.exec_module(sr)

SPEED = "1631:D003"
SPEEDS = (SPEED, "1601:E3E9", "1631:E303")  # road speed, rear and front motor speed: one of them beside each signal and lead
READS_S = 24.0
LOOK_S, STILL, ENOUGH = 600, 2, 3
FAST, SOME, SLOW = 2.0, 1.0, 0.2
PAIRS, FEW_PAIRS = 30, 5  # changes on one drive that make a drive's worth, for a reading that moves often and for a slow one (the slowest: 1)
KEPT_OUT = {"1301": "slow reads only, never a watch", "1251": "sustained polling stopped Pilot Assist", "1615": "steering lock: not read on drives",
            "1633": "gear selector: its signals need the stalk moved in Park"}
GATE_S = 4  # from the end of one watch to the start of the next, the gate between them included
TYRE_S = 100  # a drive's tyre snapshot, until the runner's log says otherwise
LENGTHS = (120, 180, 240, 300)
LISTS = ("ROT_FAST", "ROT_MID", "ROT_HOME", "ROT_SLOW", "TYRE_MODS")
MOVES_SHARE = 0.7  # of a watch on a drive, for the length of a proposed suite


# --- the runner's lists -----------------------------------------------------------------------------------
@dataclass
class Runner:
    suites: dict[str, list[str]]  # the name in a rotation -> its DIDs, in reading order
    lists: dict[str, list[str]]
    lens: dict[str, int]
    goes_on: bool
    zone: dict[str, str]
    gated: set[str]  # modules read on a drive only with the owner's yes


def read_runner(text: str, known: dict[str, list[str]]) -> Runner:
    """known: MODULE -> the DIDs a watch of the whole module reads. Stops at anything in the lists it cannot read: a list read in part
    would be scored as if it were the whole."""
    text = re.sub(r"^\s*#.*$", "", text, flags=re.M)
    arrays: dict[str, list[str]] = {}
    for m in re.finditer(r"(?:^|; )(?:declare -A )?([A-Z][A-Z0-9_]*)(\+?)=\(([^()]*)\)", text, re.M):
        old = arrays.get(m[1], ["[doors]=120"] if m[1] == "SUITE_LENS" else [])
        arrays[m[1]] = (old if m[2] else []) + m[3].split()
    used = set(re.findall(r"do_watch [a-z0-9]+ \"\$2\" \"\$\{([A-Z0-9]+)\[@\]\}\"", text)) | set(LISTS) | {"SUITE_LENS", "GATED"}
    for name in used:
        found = len(re.findall(rf"(?<![A-Z0-9_]){name}\+?=\(", text))
        if found != len(re.findall(rf"(?:^|; )(?:declare -A )?{name}\+?=\([^()]*\)", text, flags=re.M)):
            raise SystemExit(f"cannot read every assignment of {name} in the runner")
    if re.search(r"SUITE_LENS\[", text):
        raise SystemExit("cannot read SUITE_LENS[...] in the runner: set the lengths in one SUITE_LENS=(...)")
    suites = {}
    for m in re.finditer(r"^\s+([a-z][a-z0-9]*)\) .*?do_watch [a-z0-9]+ \"\$2\" \"\$\{([A-Z0-9]+)\[@\]\}\"", text, re.M):
        keys: dict[str, None] = {}
        for word in arrays[m[2]]:
            if not re.fullmatch(r"[0-9A-F]{4}(?::[0-9A-F]{4}(?:,[0-9A-F]{4})*)?", word):
                raise SystemExit(f"cannot read {word!r} in {m[2]}")
            module, _, dids = word.partition(":")
            if not dids and not known.get(module):
                raise SystemExit(f"{m[2]} has the whole of {module}, and no scan here says what that is")
            for did in dids.split(",") if dids else known[module]:
                if hazards.blocked_reason(int(module, 16), int(did, 16)) is None and hazards.caution_reason(int(module, 16), int(did, 16)) is None:
                    keys[f"{module}:{did}".upper()] = None
        suites[m[1]] = list(keys)
    lists = {k: arrays[k] for k in LISTS if k in arrays}
    lists = {"ROT_HOME": ["fast"], "ROT_SLOW": ["surround"], "TYRE_MODS": [], **lists}
    if "ROT_FAST" not in lists or "ROT_MID" not in lists:
        raise SystemExit("no ROT_FAST and ROT_MID in the runner")
    missing = {s for k in ("ROT_FAST", "ROT_MID", "ROT_HOME", "ROT_SLOW") for s in lists[k]} - set(suites)
    if missing:
        raise SystemExit("in a rotation but not in run_suite: " + " ".join(sorted(missing)))
    lens = {m[1]: int(m[2]) for x in arrays.get("SUITE_LENS", ["[doors]=120"]) if (m := re.fullmatch(r"\[([a-z0-9]+)\]=(\d+)", x))}
    head = re.search(r"(?:^|; )ROT_HEAD=(\d+)", text, re.M)
    lists["ROT_HEAD"] = [head[1] if head else "1"]
    zone = dict(re.findall(r"""\b(HOME_LL|DEST_LL)=["']([-0-9. ]+)["']""", text))
    if len(zone) != 2:
        raise SystemExit("no HOME_LL and DEST_LL in the runner: its zones decide the suites")
    return Runner(suites, lists, lens, bool(re.search(r"""(?:^|; )ROT_FILE=(?!["']{2})[^\s;]""", text, re.M)), zone, set(arrays.get("GATED", [])))


# --- questions --------------------------------------------------------------------------------------------
@dataclass
class Question:
    name: str
    source: str  # check, signal or lead
    keys: tuple[str, ...]
    outside: bool = False
    speed: bool = False  # one of SPEEDS in the same watch as well
    entry: str = ""  # the catalogue entry, for one that covers several modules
    need: int = PAIRS  # pairs on one drive
    rate: float = SOME
    state: str = "open"
    why: str = ""
    drives: int = 0  # past drives with enough pairs
    share: float = 1.0  # changes a second while moving, of all its DIDs together; math.inf: not known
    above: float = 0.5  # km/h: counted only while the car goes faster

    def held_by(self, dids: Iterable[str]) -> bool:
        there = set(dids)
        return set(self.keys) <= there and (not self.speed or not there.isdisjoint(SPEEDS))

    @property
    def enough(self) -> int:
        return 2 * ENOUGH if self.outside else ENOUGH

    @property
    def wants(self) -> tuple[str, ...]:
        """Its DIDs with a speed to read beside them."""
        return tuple(dict.fromkeys((*self.keys, SPEED))) if self.speed else self.keys


def lead_keys(text: str) -> list[tuple[str, str]]:
    """(MOD:DID, the module's section) of each DID that opens a Leads bullet of docs/findings.md, before its first ': '."""
    from p4doip.site.build import Site
    out: dict[str, str] = {}
    parts = re.split(r"^## (.*)$", text, flags=re.M)
    for head, body in zip(parts[1::2], parts[2::2], strict=True):
        module = m[0] if (m := re.match(r"[0-9A-F]{4}\b", head.strip())) else None
        for block, kind in Site._blocks(body.split("\n"), Site._kind):
            if kind != "lead":
                continue
            for line in block.split("\n"):
                if not (b := re.match(r"\s*[-*] (.*)", line)):
                    continue
                said = re.sub(r"^(?:\*\*[^*]+\*\*|[^:`*]{0,60}\bleads?\b[^:`*]{0,40}):\s*", "", b[1], flags=re.I)
                if re.match(r"(?:\*\*)?not found\b", said, re.I):
                    break
                subject = re.split(r": |\. |; ", said, maxsplit=1)[0]
                for mod, did in re.findall(r"`(?:([0-9A-F]{4})[: ])?([0-9A-F]{4})`", subject):
                    if mod or module:
                        out.setdefault(f"{mod or module}:{did}", head.strip())
    return sorted(out.items())


def questions(checks: list[dict], sigs: list[dict], leads: Iterable[str], answers: set[str]) -> list[Question]:
    out: list[Question] = []
    asked: set[str] = set()
    for c in checks:
        keys = tuple(dict.fromkeys(c[x]["did"].upper() for x in "ab" if "did" in c[x]))
        outside = len(keys) == 1
        asked.add(c["a"]["did"].upper())
        out.append(Question(c["id"], "check", keys, outside=outside, need=1 if outside else int(c["bar"]["min_pairs"]),
                            rate=SLOW if outside else SOME, above=0 if outside else 5))
    grade: dict[str, set[str]] = {}
    for s in sigs:
        for mod in str(s["module"]).split(","):
            grade.setdefault(f"{mod.strip()}:{s['did']}".upper(), set()).add(s["confidence"])
    names: dict[str, list[str]] = {}
    for s in sigs:
        if s["confidence"] == "P" and not s.get("other_car"):
            for mod in str(s["module"]).split(","):
                names.setdefault(f"{mod.strip()}:{s['did']}".upper(), []).append(s["id"])
    rows = [(key, "signal", key + " " + ids[0], ids[0]) for key, ids in names.items()]
    rows += [(k, "lead", k, "") for k in leads if "C" not in grade.get(k, set()) and k not in names]
    for key, source, name, entry in rows:
        if key in asked or key not in answers or privacy.identifier_key(key):
            continue
        out.append(Question(name, source, (key,), speed=key not in SPEEDS, entry=entry))
    for q in out:
        if why := next((KEPT_OUT[k[:4]] for k in q.keys if k[:4] in KEPT_OUT), None):
            q.state, q.why = "kept out", why
        elif why := next((r for k in q.keys if (r := hazards.blocked_reason(*_ints(k)) or hazards.caution_reason(*_ints(k)))), None):
            q.state, q.why = "kept out", why
    return out


def _ints(key: str) -> tuple[int, int]:
    return int(key[:4], 16), int(key[5:], 16)


# --- what the logs hold -----------------------------------------------------------------------------------
Spans = list[tuple[float, float]]


@dataclass
class Seen:
    moving: float = 0  # seconds polled while the car moved
    changes: int = 0
    reads: float = 0


def _look(runs: loader.Archive, job: tuple[str, str, list[Question], Spans]) -> tuple[dict[str, tuple], dict[str, list[float]]]:
    """({DID: (seconds polled while moving, changes, reads)}, {question: times of its pairs}) of one log."""
    day, name, asked, moving = job
    keys = {k for q in asked for k in q.keys} | set(SPEEDS)
    w = runs.watch(day, name, keys)
    if not w.segments:
        return {}, {}
    lines = sources._joined((s.start, s.end) for s in w.segments)
    on = sources._overlap(lines, moving)
    secs = sources._seconds(on)
    if not secs:
        return {}, {}
    rate = READS_S / max(w.per_pass, 1)
    starts = [a for a, _ in on]

    def during(t: float) -> bool:
        i = bisect.bisect_right(starts, t) - 1
        return i >= 0 and t <= on[i][1]

    seen, pairs = {}, {}
    changed = {k: [c.t for c in w.changes(k) if during(c.t)] for k in w.reads}
    for k in w.reads:
        if any(r.kind != "fail" and _good(r.value) for r in w.reads[k]):
            seen[k] = (secs, len(changed[k]), secs * rate)
    for q in asked:
        if not q.held_by(w.reads):
            continue
        # a pass in which one of them changed; as crosscheck pairs them, close enough to count drives by
        times = sorted({int(a) for a, _ in on} if q.outside else {int(t) for k in q.keys for t in changed[k]})
        if q.above and SPEED in w.reads:
            times = [t for t in times if (v := w.at(SPEED, t)) and _kmh(v) > q.above]
        pairs[q.name] = [float(t) for t in times]
    return seen, pairs


def _good(value: str) -> bool:
    return re.fullmatch(r"(?:[0-9a-f]{2})+", value) is not None


def _kmh(value: str) -> float:
    return int(value, 16) * 9 / 640 if re.fullmatch("[0-9a-f]{4}", value) else 0


def judge(qs: list[Question], seen: dict[str, Seen], pairs: dict[str, dict[int, int]], gated: Iterable[str] = (), moved: Iterable[str] = ()) -> None:
    """Sets the state, rate and need of each question from what the logs hold. moved: DIDs read in a snapshot while the car moved, or allowed to be."""
    read = {k for k, s in seen.items() if s.moving} | set(moved)
    for q in qs:
        got = [seen.get(k, Seen()) for k in q.keys]
        # A reading not looked at for long enough counts as one that changes at every pass; one that did, as the logs show it.
        q.share = math.inf if q.outside or any(s.moving < LOOK_S for s in got) else max(sum(s.changes / s.moving for s in got), 1e-4)
        if q.state != "open":
            continue
        if new := [k for k in q.keys if k[:4] in gated and k not in read]:
            q.state, q.why = "needs a yes", "gated, never read while moving: " + " ".join(new)
            continue
        if q.source != "check":
            s = got[0]
            if s.moving < LOOK_S:
                q.speed = False
                q.state, q.rate, q.need, q.why = "no look yet", SLOW, FEW_PAIRS, f"{s.moving / 60:.0f} min polled while moving"
                continue
            if s.changes <= STILL:
                q.state, q.why = "still", f"{s.changes} changes in {s.moving / 60:.0f} min on drives"
                continue
            if s.changes / s.reads >= 0.5:  # it changed between most reads, so the logs do not show how often it really does
                q.rate, q.need, q.share = FAST, PAIRS, math.inf
            else:
                q.rate = SOME if q.share >= 0.1 else SLOW
                expected = q.share * LENGTHS[-1] * MOVES_SHARE  # changes in the longest watch
                q.need = PAIRS if expected >= PAIRS else FEW_PAIRS if expected >= FEW_PAIRS else 1
        q.drives = sum(n >= q.need for n in pairs.get(q.name, {}).values())
        if q.drives >= q.enough:
            q.state, q.why = "has its drives", f"{q.drives} drives with {q.need} or more"
    for q in qs:
        looked = [x for x in qs if q.entry and x.entry == q.entry and x.state in ("open", "still", "has its drives")]
        if q.state == "no look yet" and len(looked) >= ENOUGH:
            q.state, q.why = "as its sisters", f"{len(looked)} other modules looked at"


# --- past drives, driven again ----------------------------------------------------------------------------
@dataclass
class Trace:
    """One drive: speed (raw reply) by time, and position by time, for any moment."""

    start: float
    end: float
    speed: list[tuple[float, float, str]]  # from, until, reply
    place: list[tuple[float, float, float]]  # time, longitude and latitude in milliarcseconds
    parked: str = "-"  # the position reply of the gate in Park before it
    waited: float = 1e9  # seconds since the drive before it ended

    def kmh(self, t: float) -> str:
        i = bisect.bisect_right(self.speed, t, key=lambda x: x[0]) - 1
        return self.speed[max(i, 0)][2]

    def known(self, t: float) -> bool:
        i = bisect.bisect_right(self.speed, t, key=lambda x: x[0]) - 1
        return i >= 0 and t <= self.speed[i][1]

    def gps(self, t: float) -> str:
        i = bisect.bisect_right(self.place, t, key=lambda x: x[0])
        if not self.place:
            return "-"
        a, b = self.place[max(i - 1, 0)], self.place[min(i, len(self.place) - 1)]
        f = min(max((t - a[0]) / (b[0] - a[0]), 0), 1) if b[0] > a[0] else 0
        return "".join(f"{round(x + (y - x) * f) & 0xFFFFFFFF:08x}" for x, y in ((a[1], b[1]), (a[2], b[2])))


def place(gps: str) -> tuple[float, float] | None:
    if not re.match(r"[0-9a-f]{16}", gps):
        return None
    lon, lat = (int.from_bytes(bytes.fromhex(gps[i:i + 8]), "big", signed=True) for i in (0, 8))
    return lon, lat


def traces(drives: list[Any], speeds: list[tuple[float, float, str]]) -> list[Trace]:
    """speeds: (start, end, reply) of every stretch in which a log knows the speed, in time order."""
    begin = [s[0] for s in speeds]
    out = []
    last = 0.0
    for d in drives:
        a, b = d.gates[0].t.timestamp(), d.gates[-1].t.timestamp()
        stopped, last = last, b  # the stop began when the drive before ended, however late the runner woke
        known = {s[0]: (s[1], s[2]) for s in speeds[bisect.bisect_left(begin, a - 5):bisect.bisect_right(begin, b)] if re.fullmatch("[0-9a-f]{4}", s[2])}
        known |= {t: (t, v) for g in d.gates if re.fullmatch("[0-9a-f]{4}", v := g.reads.get(SPEED, "-")) and (t := g.t.timestamp()) not in known}
        where = [(g.t.timestamp(), *p) for g in d.gates if (p := place(g.reads.get("1011:FD50", "-")))]
        if not known or b - a < 60:
            continue
        before = d.parked
        out.append(Trace(a, b, [(t, end, v) for t, (end, v) in sorted(known.items())], where, before.reads.get("1011:FD50", "-") if before else "-",
                         a - stopped if stopped else 1e9))
    return out


class Chooser:
    """scripts/suite-choice.sh, one gate at a time."""

    key = ""  # whose turn the last suite was

    def __init__(self, r: Runner, lib: Path | None = None):
        env = {**os.environ, **({"SUITE_CHOICE": str(lib)} if lib else {})}
        self.p = subprocess.Popen(["bash", str(HERE / "suite-replay.sh")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        for k in ("ROT_FAST", "ROT_MID", "ROT_HOME", "ROT_SLOW", "ROT_HEAD", "TYRE_MODS"):
            self.say(" ".join(["set", k, *r.lists[k]]))
        for k, v in r.zone.items():
            self.say(f"set {k} {v}")
        self.say("set SUITE_LENS " + " ".join(f"{k}={v}" for k, v in r.lens.items()))
        self.say("set ROT_FILE " + ("on" if r.goes_on else "off"))

    def say(self, line: str) -> None:
        assert self.p.stdin
        self.p.stdin.write(line + "\n")

    def gate(self, t: float, gear: str, speed: str, gps: str) -> str:
        """The last decision at this gate: "watch NAME SECONDS", "tyres-drive ...", "idle"."""
        assert self.p.stdin and self.p.stdout
        self.say(f"gate {int(t)} {gear} {speed} - {gps}\nkey\nsay done")
        self.p.stdin.flush()
        last = ""
        for line in self.p.stdout:
            text = line.split(" ", 1)[1].strip()
            if text == "done":
                return last
            if text.startswith("key "):
                self.key = text[4:]
            if re.match(r"watch |tyres-drive |idle|tyres-parked", text):
                last = text
        raise SystemExit("suite-replay.sh stopped")

    def close(self) -> None:
        self.p.communicate()


@dataclass
class Ran:
    suite: str
    secs: float
    moving: dict[float, float]  # speed limit in km/h -> seconds of it above that
    at: float = 0  # km/h at the gate that chose it
    turn: str = ""  # its list and name, as suite-choice.sh counts turns


OVER = (0, 0.5, 5)  # km/h


def moving_share(drives: list[Trace]) -> dict[float, float]:
    """Of the seconds with a known speed, the share above each limit."""
    known = [_kmh(d.kmh(t)) for d in drives for t in range(int(d.start) + 1, int(d.end)) if d.known(t)]
    return {v: sum(x > v for x in known) / len(known) if known else 1.0 for v in OVER}


def drive_again(r: Runner, drives: list[Trace], lib: Path | None = None) -> list[list[Ran]]:
    """The suites each drive would have had, in the order of the drives."""
    c = Chooser(r, lib)
    share = moving_share(drives)
    over = 0.0
    out = []
    try:
        for i, d in enumerate(drives):
            if i == 0:
                c.say(f"start {int(d.start) - 7200}\nmoved {int(d.start) - 90000}")
            day = datetime.fromtimestamp(d.start).date()
            c.say(f"tyres-parked-done {day}")
            # the car parks, and the watch it ended in runs to its end before the gate is read
            c.gate(min(max(d.start - min(d.waited, 7000), drives[i - 1].end + 1 if i else 0, over), d.start), "00", "0000", d.parked)
            t, ran = d.start, []
            while t < d.end:
                got = c.gate(t, "01", d.kmh(t), d.gps(t)).split()
                if not got or got[0] != "watch":
                    t += TYRE_S if got and got[0] == "tyres-drive" else 60
                    continue
                over = t + float(got[2]) + 1
                secs = min(float(got[2]), d.end - t)
                steps = [_kmh(d.kmh(t + s)) if d.known(t + s) else None for s in range(int(secs))]
                ran.append(Ran(got[1], secs, {v: sum(share[v] if x is None else float(x > v) for x in steps) for v in OVER}, _kmh(d.kmh(t)), c.key))
                t += secs + GATE_S
            out.append(ran)
    finally:
        c.close()
    return out


def pairs_on(q: Question, r: Runner, ran: list[Ran]) -> float:
    """The pairs a drive with these watches gives the question."""
    total = 0.0
    for x in ran:
        dids = r.suites[x.suite]
        if q.held_by(dids):
            rate = READS_S / len(dids)
            if rate >= q.rate * 0.95 or q.source == "check":
                total += x.moving[q.above] * min(rate, q.share, 1)
    return total


def polled_on(q: Question, r: Runner, ran: list[Ran]) -> float:
    """Seconds this drive polls a question with no look yet while the car moves."""
    return sum(x.moving[0.5] for x in ran if q.held_by(r.suites[x.suite]) and READS_S / len(r.suites[x.suite]) >= q.rate * 0.95)


# --- proposal ---------------------------------------------------------------------------------------------
def pack(qs: list[Question]) -> list[tuple[list[Question], list[str]]]:
    """Questions into as few suites as their rates allow: the fastest first, each where it adds the fewest DIDs."""
    out: list[tuple[list[Question], list[str], float]] = []
    for q in sorted(qs, key=lambda q: (-q.rate, -len(q.wants), q.name)):
        fits = []
        for i, (_, keys, rate) in enumerate(out):
            both = list(dict.fromkeys([*keys, *q.wants]))
            if READS_S / len(both) >= max(rate, q.rate) * 0.95:
                fits.append((len(both) - len(keys), i, both))
        if fits:
            _, i, both = min(fits, key=lambda f: f[:2])
            out[i] = ([*out[i][0], q], both, max(out[i][2], q.rate))
        else:
            out.append(([q], list(q.wants), q.rate))
    return [(a, b) for a, b, _ in out]


def length(qs: list[Question], keys: list[str]) -> int:
    """Seconds after which each question has its pairs, from LENGTHS."""
    rate = READS_S / len(keys)
    want = max(q.need / (min(rate, q.share) * MOVES_SHARE) for q in qs)
    return next((x for x in LENGTHS if x >= want), LENGTHS[-1])


def specs(keys: list[str]) -> str:
    """As a watch takes them: DIDs of one module in a row are joined."""
    return " ".join(f"{mod}:{','.join(k[5:] for k in ks)}" for mod, ks in ((m, list(g)) for m, g in itertools.groupby(keys, key=lambda k: k[:4])))


# --- report -----------------------------------------------------------------------------------------------
def coverage(qs: list[Question], r: Runner, again: list[list[Ran]]) -> dict[str, tuple[float, int, int | None]]:
    """question -> (median pairs a drive, drives with enough, which drive brought the last one it needs). For one with no look yet:
    (median seconds polled while moving, drives with any, the drive that reaches LOOK_S). The slowest readings change less than once a
    watch, so theirs are added up over the drives."""
    out = {}
    for q in qs:
        got = [polled_on(q, r, ran) if q.state == "no look yet" else pairs_on(q, r, ran) for ran in again]
        if q.state == "no look yet":
            total = list(itertools.accumulate(got))
            done = next((i + 1 for i, n in enumerate(total) if n >= LOOK_S), None)
            out[q.name] = (statistics.median(got) if got else 0, sum(n > 0 for n in got), done)
            continue
        if q.need == 1 and not q.outside:
            total = [int(x) for x in itertools.accumulate(got)]
            ok = [i for i, (a, b) in enumerate(zip([0, *total], total)) if b > a]
        else:
            ok = [i for i, n in enumerate(got) if n >= q.need]
        out[q.name] = (statistics.median(got) if got else 0, len(ok), ok[q.enough - 1] + 1 if len(ok) >= q.enough else None)
    return out


def slots(again: list[list[Ran]]) -> str:
    n: dict[str, int] = {}
    for ran in again:
        for s in {x.suite for x in ran}:
            n[s] = n.get(s, 0) + 1
    return ", ".join(f"{s} {k}" for s, k in sorted(n.items(), key=lambda x: (-x[1], x[0])))


def gates(texts: list[str]) -> tuple[set[str], set[str]]:
    """GATED, the modules read on a drive only with the owner's yes, and GATED_OK, the DIDs of theirs that have it, of all the runners."""
    words = {k: [w for x in texts for m in re.finditer(rf"(?:^|; ){k}\+?=\(([^()]*)\)", x, re.M) for w in m[1].split()] for k in ("GATED", "GATED_OK")}
    return set(words["GATED"]), {f"{w[:4]}:{d}" for w in words["GATED_OK"] for d in w[5:].split(",")}


def load(root: Path, gated: Iterable[str] = (), allowed: Iterable[str] = ()) -> tuple[list[Question], list[Trace], dict[str, list[str]], loader.Archive]:
    os.environ["P4_ROOT"] = str(root)
    runs = loader.Archive(str(root))
    here = HERE.parent
    sigs = decode.load(str(here / "catalogue/signals.yaml"))
    checks = crosscheck.load_checks(str(here / "catalogue/checks.yaml"), {s["id"] for s in sigs})
    modules = sorted({str(k).upper()[:4] for d, n in runs.files("scan") for k in [n.split("-")[1].split(".")[0]] if re.fullmatch("[0-9A-Fa-f]{4}", k)})
    known = {m: [f"{d:04X}" for d in store.known_ok(int(m, 16))] for m in modules}
    answers = {f"{m}:{d}" for m, ds in known.items() for d in ds}
    leads = [k for k, _ in lead_keys((here / "docs/findings.md").read_text())]
    qs = questions(checks, sigs, leads, answers)
    if lost := sorted(k for k in leads if k not in answers and not privacy.identifier_key(k)):
        print(f"{len(lost)} names in Leads bullets that no scan here has an answer from (a module named beside another among them): {' '.join(lost)}")

    states = census.car_states(runs, list(runs.snapshots()))
    moving = sources._joined(itertools.chain.from_iterable(states[x] for x in census.MOVING))
    days = sorted(p for p in (root / "runs").iterdir() if re.fullmatch(r"\d{4}-\d\d-\d\d", p.name))
    drives = [d for d in sr.drives(sr.read_sessions(days)) if d.gates[0].moving]
    logs = runs.files("watch")
    speeds = sorted((s.start, s.end, s.value) for w in runs.watches([SPEED], [SPEED]) for s in w.spans(SPEED))
    found = runs.map(_look, [(d, n, qs, moving) for d, n in logs])
    trace = traces(drives, speeds)
    seen: dict[str, Seen] = {}
    pairs: dict[str, dict[int, int]] = {}
    begins = [x[0] for x in moving]
    for a, b in found:
        for k, (secs, n, reads) in a.items():
            s = seen.setdefault(k, Seen())
            seen[k] = Seen(s.moving + secs, s.changes + n, s.reads + reads)
        for name, times in b.items():
            for t in times:  # by stretch of driving, those less than half an hour apart as one drive
                i = bisect.bisect_right(begins, t) - 1
                while i > 0 and begins[i] - moving[i - 1][1] < 1800:
                    i -= 1
                per = pairs.setdefault(name, {})
                per[i] = per.get(i, 0) + 1
    ends = [x[1] for x in moving]
    moved = {k for s in runs.snapshots(keys=[k for q in qs for k in q.keys]) if s.t is not None
             and (i := bisect.bisect_right(begins, s.t) - 1) >= 0 and s.t <= ends[i] for k in s.values}
    judge(qs, seen, pairs, gated, moved | set(allowed))
    return qs, trace, known, runs


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--root", type=Path, required=True, help="folder that holds runs/ and local/")
    ap.add_argument("--runner", type=Path, help="the run.sh to judge (default: ROOT/local/unattended/run.sh)")
    ap.add_argument("--than", type=Path, help="a second run.sh, scored beside it")
    ap.add_argument("--drives", type=int, default=30, help="the newest N past drives (default 30)")
    a = ap.parse_args()
    files = [a.runner or a.root / "local/unattended/run.sh", *([a.than] if a.than else [])]
    texts = [f.read_text() for f in files]
    gated, allowed = gates(texts)
    qs, trace, known, runs = load(a.root, gated, allowed)
    trace = trace[-a.drives:]
    for p in runs.problems:
        print("not read:", p)
    if not trace:
        raise SystemExit("no past drive to score with")
    runners = [read_runner(x, known) for x in texts]
    again = [drive_again(r, trace) for r in runners]
    cover = [coverage(qs, r, x) for r, x in zip(runners, again, strict=True)]

    mins = [(t.end - t.start) / 60 for t in trace]
    print(f"{len(trace)} past drives, {min(mins):.0f} to {max(mins):.0f} min (median {statistics.median(mins):.0f}); {runs.unparsed} log lines not understood")
    secs = [d.known(t) for d in trace for t in range(int(d.start) + 1, int(d.end))]
    print(f"The logs know the speed for {100 * sum(secs) / max(len(secs), 1):.0f} % of those drives' seconds; the rest count as moving in the share the known ones did "
          f"({100 * moving_share(trace)[0.5]:.0f} %)\n")
    groups = {s: [q for q in qs if q.state == s] for s in ("open", "no look yet", "as its sisters", "has its drives", "still", "needs a yes", "kept out")}
    print("Questions: " + ", ".join(f"{len(v)} {k}" for k, v in groups.items()) + "\n")
    want = groups["open"] + groups["no look yet"]
    for f, r, x, c in zip(files, runners, again, cover, strict=True):
        per = [sum(y.turn == y.suite for y in ran) for ran in x]
        done, looked = ([q for q in groups[g] if c[q.name][2]] for g in ("open", "no look yet"))
        print(f"{f.name if len(files) == 1 else f}: in these {len(trace)} drives {len(done)} of {len(groups['open'])} open questions get the drives they need, "
              f"and {len(looked)} of {len(groups['no look yet'])} with no look yet get their {LOOK_S // 60} min; median {statistics.median(per):.0f} rotation watches a drive")
        print("  drives each suite runs on: " + slots(x))
        fast = [[y for y in ran if y.at >= 25] for ran in x]
        print("  of those, chosen at 25 km/h or more: " + slots(fast))
        print("  DIDs: " + ", ".join(f"{s} {len(r.suites[s])}" for s in dict.fromkeys(s for k in LISTS[:4] for s in r.lists[k])) + "\n")
    head = "median pairs a drive / drives with enough / the drive that completes it; for no look yet: seconds, drives, the drive that reaches 10 min"
    print(f"Open questions ({head}{', for each runner' if len(files) > 1 else ''})")
    for q in sorted(want, key=lambda q: (q.state, q.source, q.name)):
        cells = " | ".join(f"{c[q.name][0]:.0f} / {c[q.name][1]} / {c[q.name][2] or '-'}" for c in cover)
        where = " ".join(s for s, ks in runners[0].suites.items() if q.held_by(ks)) or "in no suite"
        print(f"  {q.source} {q.name} [{q.state}; {q.rate:g}/s, {q.need} pairs; has {q.drives}]: {cells}; {where}")
    print("\nHas its drives (a marked step or an outside measure is what is left)")
    for q in groups["has its drives"]:
        print(f"  {q.source} {q.name}: {q.why}")
    print("\nStill on drives (an action or another state)")
    for q in groups["still"]:
        print(f"  {q.source} {q.name}: {q.why}")
    print("\nAs its sisters: " + "; ".join(f"{q.name} ({q.why})" for q in groups["as its sisters"]))
    print("\nNeeds a yes: " + "; ".join(f"{q.name} ({q.why})" for q in groups["needs a yes"]))
    print("\nKept out: " + "; ".join(f"{q.name} ({q.why})" for q in groups["kept out"]))
    if want:
        print("\nProposed suites for the open questions")
        for i, (some, keys) in enumerate(pack(want), 1):
            print(f"  {i}: {len(keys)} DIDs, {READS_S / len(keys):.1f} a second, {length(some, keys)} s, {len(some)} questions\n     ({specs(keys)})")
        serves = {s: [q for q in want if q.held_by(ks)] for s, ks in runners[0].suites.items()}
        print("\nOpen questions each suite holds the DIDs of (their rate not weighed): " + ", ".join(f"{s} {len(v)}" for s, v in sorted(serves.items(), key=lambda x: -len(x[1]))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
