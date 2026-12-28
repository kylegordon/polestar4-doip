#!/usr/bin/env python3
"""Replay past drives through scripts/suite-choice.sh and compare with what the runner logged. Offline.

    scripts/suite-replay.py --root DIR [--runner local/unattended/run.sh] [DAY...]
    scripts/suite-replay.py --root DIR --fixtures OUT PICK...

The first form reads DIR/runs/*/watch-gate.log (what each gate read) and unattended.log (what was decided), takes the two zones from the
runner's HOME_LL and DEST_LL lines, and lists each decision that differs. The suite lists come from the log itself: the runner writes
its "drive plan" at every start. The second form writes the picked drives (--drives lists them) as
fixtures without positions, dates or clock times: see fixture(). Which scan slot comes next is not replayed (the slot is taken from
the log), only that a scan was due. Exit 1 on any difference, or when there was nothing to compare. Needs bash; run it in the p4doip image.
"""
from __future__ import annotations

import argparse
import math
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE_DIDS = ("1201:D938", "1631:D003", "1635:4802", "1011:FD50")
PLAN = re.compile(r"drive plan: 40 km/h: ([a-z0-9 ]+); 90 km/h: ([a-z0-9 ]+);")
GOES_ON = re.compile(r"goes on after the first (\d+); home: ([a-z0-9 ]+); below 25 km/h: ([a-z0-9 ]+); seconds:([a-z0-9= ]*);")
DECIDED = re.compile(r"suite choice: |suite cut to |car is charging: |scan \S+: start$|tyre snapshot \((?:drive|parked)\): start |"
                     r"CEM scan while moving: start|key card test: |tyre snapshot: due in |drive starts near |tyre snapshot \(drive\): not complete|"
                     r"1301 drive read \d|1301 drive reads: ended|fault codes: (?:start|giving up)|watch (?!charge|keycard)\w+: start |queue: start ")
CUT = re.compile(r"suite choice: (\w+) for (\d+)s (.*) \(cut: nearing (home|the destination)\)")
HOME_M, ARRIVE_M = 1000, 1500  # the library's zone sizes
RULES_SINCE = datetime(2026, 12, 14, 19, 24)  # the choice rules in the library; earlier drives followed older ones


@dataclass
class Gate:
    t: datetime
    reads: dict[str, str] = field(default_factory=dict)
    logged: list[str] = field(default_factory=list)  # decisions, in the replay's wording
    slot: str = ""
    missed: str = ""
    nofault: str = ""  # modules the fault code read missed, or "stop": it was stopped, which is not a try
    queue: str = ""  # the job queue's unit at this gate: the runner did it and read the gate again
    turn: str = "none"  # the turn of a rotation that goes on which the watch chosen here had
    moved: bool = False  # the runner made its last-moved file here, whatever drives came before
    then: str = ""  # wide 1301 pass at this gate: SPEED:POSITION of the last gate read inside it
    then_secs: int = 0  # and how long after this gate the suite was chosen
    no_suite: bool = False  # that pass stopped in Park, or the runner stopped inside it: no suite was chosen
    wide_ended: bool = False  # that pass ended the wide reads, so the watch after it is not shortened
    mob_off: bool = False  # the slow 1301 reads ended after this gate

    def line(self, t: int, pos: str | None = None) -> str:
        gear, speed, cur, gps = (self.reads.get(d, "-") for d in GATE_DIDS)
        extra = (f" slot={self.slot}" if self.slot else "") + (f" missed={self.missed}" if self.missed else "")
        extra += f" nofault={self.nofault}" if self.nofault else ""
        extra += f" queue={self.queue}" if self.queue else ""
        extra += (" then=parked" if self.no_suite else f" then={self.then}:{self.then_secs}" if self.then else "") + (" wide=ended" if self.wide_ended else "")
        return f"gate {t} {gear} {speed} {cur} {gps if pos is None else pos}{extra}"

    @property
    def moving(self) -> bool:
        return self.reads.get("1201:D938") != "00" or self.reads.get("1631:D003") != "0000"


@dataclass
class Session:
    """One start of the runner: its suite lists and gates."""

    t: datetime
    fast: str = ""
    mid: str = ""
    goes_on: tuple[str, ...] = ()  # a rotation that goes on from drive to drive: its head, home list, low speed list and suite lengths
    tyre_after: str = ""
    tyre_mods: str = ""
    tyres: bool = False
    faults: bool = False
    gates: list[Gate] = field(default_factory=list)


def read_gates(files: Iterable[Path]) -> list[Gate]:
    gates: list[Gate] = []
    for f in files:
        for ln in f.read_text(errors="replace").splitlines():
            w = ln.split()
            if len(w) < 3 or not re.match(r"\d{4}-\d\d-\d\dT", w[0]):
                continue
            t = datetime.fromisoformat(w[0]).replace(tzinfo=None, microsecond=0)  # laptop clock and whole seconds, as unattended.log
            if w[1] == "connected:":
                gates.append(Gate(t))
            elif gates and w[1] in GATE_DIDS:
                gates[-1].reads[w[1]] = w[2]
    return sorted(gates, key=lambda g: g.t)


def decision(text: str) -> str:
    """A logged line in the replay's wording."""
    if text.startswith("car is charging"):
        return "charge"
    if text.startswith("key card test"):
        return "keycard"
    if m := re.match(r"scan (\S+): start$", text):
        return f"scan {m[1]}"
    if m := re.match(r"tyre snapshot \((drive|parked)\): start ([0-9A-F ]+?) \(", text):
        return f"tyres-{m[1]} {m[2]}"
    if m := re.match(r"fault codes: start (\d+) modules", text):
        return f"faults {m[1]}"
    if m := re.match(r"queue: start (?:\S*/)?([\w.-]+)", text):  # the unit without its job: a job's name holds the day it was added
        return f"queue {m[1]}"
    if text.startswith("CEM scan"):
        return "cem-scan"
    if text.startswith("1301 drive reads: ended (drive over"):
        return "1301 drive reads end"
    if text.startswith("1301 drive read"):  # answered, or tried and ended by a failed answer
        return "1301 drive read"
    if m := re.match(r"watch (\w+): start \((\d+)s", text):  # what really ran, after every cut
        return f"watch {m[1].replace('twinr', 'twin')} {m[2]}"
    return text


def read_sessions(days: list[Path]) -> list[Session]:
    gates = read_gates(f for d in days if (f := d / "watch-gate.log").exists())
    sessions: list[Session] = []
    plan = ("", "")
    goes_on: tuple[str, ...] = ()
    used = 0
    in_pass = False  # inside a wide 1301 pass the runner reads the gate after every four DIDs, only for speed and position
    tyres = faults = False  # the tyre snapshots and the fault code reads exist from their first line in a log
    for d in days:
        if not (d / "unattended.log").exists():
            continue
        for ln in (d / "unattended.log").read_text(errors="replace").splitlines():
            if m := PLAN.search(ln):
                plan = (m[1], m[2])
                goes_on = m.groups() if (m := GOES_ON.search(ln)) else ()
                continue
            m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (.*)", ln)
            if not m:
                continue
            t, text = datetime.fromisoformat(m[1]), m[2]
            if text.startswith("start (pid"):
                while used < len(gates) and gates[used].t < t:
                    if sessions and not in_pass:
                        sessions[-1].gates.append(gates[used])
                    used += 1
                if in_pass:
                    sessions[-1].gates[-1].no_suite = True
                in_pass = False
                sessions.append(Session(t, mid=plan[0], fast=plan[1], goes_on=goes_on, tyres=tyres, faults=faults))
                plan, goes_on = ("", ""), ()  # every start writes its own
                continue
            if not sessions:
                continue
            s = sessions[-1]
            if text.startswith("tyre snapshot"):
                s.tyres = tyres = True
            if text.startswith("fault codes: start"):
                s.faults = faults = True
            slow = text.startswith("1301 slow reads: ")
            if DECIDED.match(text) or slow:  # any other line may be older than the gate read in the same second
                while used < len(gates) and gates[used].t <= t:
                    if in_pass:
                        s.gates[-1].then = ":".join(gates[used].reads.get(d, "-") for d in ("1631:D003", "1011:FD50"))
                    else:
                        s.gates.append(gates[used])
                    used += 1
            if slow and s.gates:
                in_pass = " from DID " in text
                if in_pass:
                    s.gates[-1].then = ":".join(s.gates[-1].reads.get(d, "-") for d in ("1631:D003", "1011:FD50"))
                elif " parked at DID " in text:
                    s.gates[-1].no_suite = True
                elif text.endswith(" done"):  # the last DIDs of a full pass, in Park or not: a suite is chosen
                    s.gates[-1].no_suite = False
                elif text.startswith("1301 slow reads: ended"):
                    s.gates[-1].wide_ended = True
                    if "ended (no speed" in text and not s.gates[-1].then.startswith("-:"):
                        s.gates[-1].then = "-:-"  # that gate answered nothing at all, so it is not in the gate log
            if "no record of the last drive" in text and used < len(gates):
                gates[used].moved = True
            if s.gates and (m := re.match(r"rotation: ([a-z0-9.]+) had its turn$", text)):
                s.gates[-1].turn = m[1]
            if m := re.match(r"tyre snapshot \((?:drive|parked)\): incomplete, missing (.*)", text):
                if s.gates:
                    s.gates[-1].missed = m[1].replace(" ", ",")
            if (m := re.match(r"fault codes: incomplete, missing (.*)", text)) and s.gates:
                s.gates[-1].nofault = m[1].replace(" ", ",")
            if text.startswith("fault codes: exit 130") and s.gates:
                s.gates[-1].nofault = "stop"
            if not DECIDED.match(text):
                continue
            what = decision(text)
            choice = what.startswith("suite choice")
            in_pass = in_pass and not choice
            g = s.gates[-1] if s.gates else None
            if g is None or (choice and (any(x.startswith("suite choice") for x in g.logged) or (not g.moving and (t - g.t).seconds > 5))):
                g = Gate(t)  # a gate whose reads all failed leaves no block in the gate log
                s.gates.append(g)
            g.logged.append(what)
            if choice and g.then:
                g.then_secs = int((t - g.t).total_seconds())
            g.mob_off = g.mob_off or text.startswith("1301 drive reads: ended (") and what == "1301 drive read"
            if what.startswith("scan "):
                g.slot = what.split()[1]
            if what.startswith("queue "):
                g.queue = what.split()[1]
            if m := re.match(r"tyre snapshot: due in (\d+)s", text):
                s.tyre_after = m[1]
            if what.startswith("tyres-") and not s.tyre_mods:
                s.tyre_mods = what.split(" ", 1)[1]
    if sessions:
        if in_pass:
            sessions[-1].gates[-1].no_suite = True
        else:
            sessions[-1].gates += gates[used:]
    mods = ""
    for s in reversed(sessions):  # a start that logged no snapshot had the list of the next one that did
        s.tyre_mods = mods = (s.tyre_mods or mods) if s.tyres else ""
    return sessions


def replay(lines: list[str]) -> list[tuple[int, str]]:
    r = subprocess.run(["bash", str(HERE / "suite-replay.sh")], input="\n".join(lines) + "\n", capture_output=True, text=True)
    if r.returncode or r.stderr:
        raise SystemExit(f"replay failed ({r.returncode}): {r.stderr[:500]}")
    return [(int(a), b) for a, b in (ln.split(" ", 1) for ln in r.stdout.splitlines())]


def zones(runner: Path) -> dict[str, str]:
    """The two zone centres from the local runner. Never printed."""
    got = dict(re.findall(r'\b(HOME_LL|DEST_LL)="([-0-9. ]+)"', runner.read_text()))
    if len(got) != 2:
        raise SystemExit(f"no HOME_LL and DEST_LL in {runner}")
    return got


def epoch(t: datetime) -> int:
    return int((t - datetime(1970, 1, 1)).total_seconds())


def session_lines(s: Session) -> list[str]:
    after = [f"set TYRE_AFTER {s.tyre_after}"] if s.tyre_after else []
    return [*rotation_lines(s), f"set TYRE_MODS {s.tyre_mods}", *after, f"start {epoch(s.t)}"]


def rotation_lines(s: Session) -> list[str]:
    out = [f"set ROT_FAST {s.fast}", f"set ROT_MID {s.mid}"]
    if not s.goes_on:
        return [*out, "set ROT_FILE off", "set ROT_HOME fast", "set ROT_SLOW surround", "set SUITE_LENS doors=120"]
    head, home, slow, lens = s.goes_on
    return [*out, "set ROT_FILE on", f"set ROT_HEAD {head}", f"set ROT_HOME {home}", f"set ROT_SLOW {slow}", f"set SUITE_LENS {lens.strip()}"]


def full_replay(sessions: list[Session], zone: dict[str, str]) -> list[tuple[Gate, list[str]]]:
    """Every gate with the replayed decisions, in one run so that what outlives a restart (the flag files) does so here too."""
    lines = [f"set {k} {v}" for k, v in zone.items()]
    order: dict[int, Gate] = {}
    done, mob = "", False
    count = 0
    for s in sessions:
        count = next((int(x.split()[1]) for g in s.gates for x in g.logged if x.startswith("faults ")), count)  # a start asks for all of them first
        if s.faults:
            lines.append("faults " + " ".join(f"M{i}" for i in range(count)))  # how many matters, not which
        lines += session_lines(s)
        if any("cem-scan" in g.logged for g in s.gates):
            lines.append("flag cem off")
        for g in s.gates:
            t = epoch(g.t)
            while t in order:
                t += 1
            order[t] = g
            if not s.tyres and str(g.t.date()) != done:  # before the tyre snapshots existed
                done = str(g.t.date())
                lines.append(f"tyres-parked-done {done}")
            if g.moved:
                lines.append(f"moved {t}")
            if "keycard" in g.logged:
                lines.append("flag keycard on")
            if "1301 drive read" in g.logged and not mob:
                lines.append("flag mob on")
                mob = True
            if g.mob_off or "1301 drive reads end" in g.logged:
                mob = False
            if g.then:
                lines.append("flag mobw on")
            lines.append(g.line(t) + (f" turn={g.turn}" if s.goes_on else ""))
            if g.then:
                lines.append("flag mobw off")
            if g.mob_off:
                lines.append("flag mob off")
    out: dict[int, list[str]] = {t: [] for t in order}
    for at, text in replay(lines):
        out[at].append(text)
    return [(order[t], out[t]) for t in order]


NOT_LOGGED = re.compile(r"idle|1301 slow reads end|tyre snapshot \(parked\)")  # the replay's own lines


def same(logged: str, replayed: str) -> bool:
    """Equal, or a tyre cut within 2 s: the runner's clock starts a moment before its first gate."""
    if logged == replayed:
        return True
    a, b = (re.fullmatch(r"(suite cut to |watch \w+ )(\d+)(s: tyre snapshot due)?", x) for x in (logged, replayed))
    return bool(a and b and a[1] == b[1] and abs(int(a[2]) - int(b[2])) <= 2)


def compare(pairs: list[tuple[Gate, list[str]]]) -> tuple[dict[str, list[int]], list[str]]:
    """Per day [suite choices logged, reproduced, other decisions logged, reproduced], and the differences."""
    days: dict[str, list[int]] = {}
    diffs = []
    for g, got in pairs:
        n = days.setdefault(str(g.t.date()), [0, 0, 0, 0])
        rest = [x for x in got if not NOT_LOGGED.match(x)]
        missing = []
        for want in g.logged:
            i = 0 if want.startswith("suite choice") else 2
            n[i] += 1
            hit = next((x for x in rest if same(want, x)), None)
            if hit is None:
                missing.append(want)
            else:
                rest.remove(hit)
                n[i + 1] += 1
        if missing or rest:
            diffs.append(f"{g.t:%Y-%m-%d %H:%M:%S} logged {missing} replayed {rest}")
    return days, diffs


# --- fixtures without positions --------------------------------------------------------------------------
STAND_IN = {"home": "0 0", "dest": "0 1"}  # two made-up points on the equator, 111 km apart
TOP_KMH, TOP_RAW = 110, 7823  # a fixture shows no higher speed: the rules are the same from 70 km/h up
ZONE_M = {"home": HOME_M, "dest": ARRIVE_M}
HEADER = """\
# One drive's gates as the runner read them, for tool/tests/test_suite_choice.py. Made by scripts/suite-replay.py --fixtures.
# Not real: the clock, the parked gate when the fixture is a later part of a drive, every position (far = away from both zones, home and dest = inside one, home-200 = 200 s short of
# its edge at that gate's speed), speeds over 110 km/h (shown as 110) and the seconds of a suite cut for a zone, with the time to the next gate. Lines with > are the
# runner's own log for that gate, with those seconds replaced.
"""


def position(word: str, speed: str) -> str:
    """A fixture's position word as an FD50 reply round the made-up points."""
    if word == "-":
        return word
    zone, _, secs = word.partition("-")
    if zone == "far":
        lat, lon = 0.45, 0.5
    else:
        metres = ZONE_M[zone] + int(secs) * (int(speed, 16) * 140625 // 10000000) / 3.6 + 2 if secs else 0.0
        lat, lon = metres / 6371000 * 180 / 3.14159265, float(STAND_IN[zone].split()[1])
    return "".join(f"{round(x * 3600000) & 0xFFFFFFFF:08x}" for x in (lon, lat))


def fixture_input(text: str) -> tuple[list[str], dict[int, list[str]]]:
    """A fixture as replay lines, and the decisions it expects at each gate."""
    lines = [f"set {k.upper()}_LL {v}" for k, v in STAND_IN.items()]
    want: dict[int, list[str]] = {}
    t = 0
    for ln in text.splitlines():
        if ln.startswith(">"):
            want[t].append(ln[2:])
        elif ln.startswith("gate "):
            w = ln.split()
            t = int(w[1])
            want[t] = []
            w[5] = position(w[5], w[3])
            lines.append(" ".join(w))
        elif ln and not ln.startswith("#"):
            lines.append(ln)
    return lines, want


def metres(gps: str, zone: str) -> float:
    """As m_from in suite-choice.sh."""
    if not re.match(r"[0-9a-f]{16}", gps):
        return 9999000
    lon, lat = (int.from_bytes(bytes.fromhex(gps[i:i + 8]), "big", signed=True) / 3600000 for i in (0, 8))
    zlat, zlon = map(float, zone.split())
    x = math.radians(lon - zlon) * math.cos(math.radians((lat + zlat) / 2))
    return math.hypot(x, math.radians(lat - zlat)) * 6371000


@dataclass
class Drive:
    session: Session
    parked: Gate | None
    gates: list[Gate]  # from the first moving gate to the first parked one after it

    def words(self, zone: dict[str, str]) -> list[str]:
        out, cuts = [], 0
        for g in self.gates:
            gps = g.reads.get("1011:FD50", "-")
            cut = next((m for x in g.logged if (m := CUT.match(x))), None)
            if not re.match(r"[0-9a-f]{16}", gps):
                out.append("-")
            elif cut:
                out.append(f"{'home' if cut[4] == 'home' else 'dest'}-{max(30, 200 - 100 * cuts)}")
                cuts += 1
            else:
                near = [z for z in ("dest", "home") if metres(gps, zone[f"{z.upper()}_LL"]) < ZONE_M[z]]
                out.append(near[0] if near else "far")
        return out


def drives(sessions: list[Session]) -> list[Drive]:
    out: list[Drive] = []
    for s in sessions:
        prev: Gate | None = None
        now: Drive | None = None
        for g in s.gates:
            if g.moving and now is None:
                now = Drive(s, prev, [])
                out.append(now)
            if now:
                now.gates.append(g)
            if not g.moving:
                prev, now = g, None
    return out


def fixture(d: Drive, zone: dict[str, str], part: slice) -> str:
    """The drive, or a part of it, as text. Refuses a drive that touches both zones, the parked gate before it included and whatever the
    part: with the clock it would give the distance between them. A part that starts later gets a made-up parked gate before it."""
    words = d.words(zone)[part]
    gates = d.gates[part]
    whole = not part.start
    before = Drive(d.session, None, [d.parked]).words(zone)[0] if d.parked and whole else "far"
    every = d.words(zone) + (Drive(d.session, None, [d.parked]).words(zone) if d.parked else [])
    if len({w.split("-")[0] for w in every} & set(STAND_IN)) > 1:
        raise SystemExit("refusing a drive with both zones in it")
    if d.session.goes_on:
        raise SystemExit("refusing a drive whose rotation goes on from the drive before: a fixture starts with an empty one")
    if any(g.then for g in gates):
        raise SystemExit("refusing a drive with wide 1301 passes: a fixture cannot hold the gates inside them")
    out = [HEADER + f"set ROT_FAST {d.session.fast}", f"set ROT_MID {d.session.mid}"]
    if d.session.tyres:
        out.append(f"set TYRE_MODS {d.session.tyre_mods}")
        out += [f"set TYRE_AFTER {d.session.tyre_after}"] if d.session.tyre_after else []
    t = 1_000_000_000  # 2001-09-09
    out += [f"start {t}", f"moved {t - 7200}", "tyres-parked-done 2001-09-09"]
    said = {x for g in gates for x in g.logged}
    out += ["flag mob on"] if "1301 drive read" in said else []
    if d.parked:
        out.append(f"gate {t} 00 0000 4000 {before}")
        t += min(1500, int((gates[0].t - d.parked.t).total_seconds())) if whole else 600
    for i, (g, word) in enumerate(zip(gates, words, strict=True)):
        if "cem-scan" in g.logged:
            out.append("flag cem off")
        kmh = int(raw, 16) * 140625 // 10000000 if re.fullmatch("[0-9a-f]{4}", raw := g.reads.get("1631:D003", "-")) else 0
        shown = {**g.reads, "1631:D003": f"{TOP_RAW:04x}"} if kmh > TOP_KMH else g.reads
        out.append(Gate(g.t, shown, missed=g.missed, queue=g.queue).line(t, word))  # no scan slot: that is the scan list's business, not the drive's
        secs = int((gates[i + 1].t - g.t).total_seconds()) if i + 1 < len(gates) else 0
        for x in g.logged:
            if x.startswith(("scan ", "watch ", "faults ", "fault codes: ")):  # a fixture's runner reads no fault codes
                continue
            if m := CUT.match(x):
                made_up = max(60, int(word.split("-")[1]))
                x = f"suite choice: {m[1]} for {made_up}s {m[3]} (cut: nearing {m[4]})"
                secs = made_up + 3
            out.append("> " + (x.replace(f"(speed {kmh} km/h)", f"(speed {TOP_KMH} km/h)") if kmh > TOP_KMH else x))
        t += secs
    return "\n".join(out) + "\n"


def check(text: str) -> list[str]:
    """Each gate where the replay decides something else than the fixture says, or in another order."""
    lines, want = fixture_input(text)
    got: dict[int, list[str]] = {t: [] for t in want}
    for t, x in replay(lines):
        if not NOT_LOGGED.match(x) and not x.startswith("watch "):  # the watch as run follows from the choice and the cuts
            got[t].append(x)
    return [f"gate {t}: fixture {want[t]}, replayed {got[t]}" for t in want
            if len(want[t]) != len(got[t]) or not all(map(same, want[t], got[t]))]


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--root", type=Path, required=True, help="folder that holds runs/ and local/")
    ap.add_argument("--runner", type=Path, help="script with HOME_LL and DEST_LL (default: ROOT/local/unattended/run.sh)")
    ap.add_argument("--fixtures", type=Path, metavar="OUT", help="write the picked drives to OUT instead of comparing")
    ap.add_argument("--drives", action="store_true", help="list the drives, for picking")
    ap.add_argument("what", nargs="*", help="days to compare, or drives to write: DAY/HH:MM[:FIRST:LAST]=NAME")
    a = ap.parse_args()
    zone = zones(a.runner or a.root / "local/unattended/run.sh")
    every = read_sessions(sorted(p for p in (a.root / "runs").iterdir() if re.fullmatch(r"\d{4}-\d\d-\d\d", p.name)))
    sessions = [s for s in every if s.fast]
    if a.drives or a.fixtures:
        found = {f"{d.gates[0].t:%Y-%m-%d/%H:%M}": d for d in drives(sessions) if d.gates[0].t >= RULES_SINCE}
        if a.drives:
            for name, d in found.items():
                said = [" + ".join(x.removeprefix("suite choice: ") for x in g.logged if not x.startswith("watch ")) or "nothing" for g in d.gates]
                print(name, "after a parked gate" if d.parked else "from the start of the runner")
                print(*(f"  {i} {w}: {x}" for i, (w, x) in enumerate(zip(d.words(zone), said, strict=True))), sep="\n")
            return 0
        if not a.what:
            ap.error("--fixtures needs the drives to write")
        for pick in a.what:
            m = re.fullmatch(r"(\d{4}-\d\d-\d\d/\d\d:\d\d)(?::(\d+):(\d+))?=([a-z0-9-]+)", pick)
            if not m or m[1] not in found:
                raise SystemExit(f"no such drive: {pick}")
            text = fixture(found[m[1]], zone, slice(int(m[2] or 0), int(m[3]) if m[3] else None))
            if bad := check(text):
                raise SystemExit("\n".join([f"{pick} does not replay as logged:", *bad]))
            (a.fixtures / f"{m[4]}.txt").write_text(text)
        return 0
    def chosen(g: Gate) -> bool:
        return not a.what or str(g.t.date()) in a.what

    pairs = [p for p in full_replay(sessions, zone) if p[0].t >= RULES_SINCE and chosen(p[0])]
    days, diffs = compare(pairs)
    for day, (c, cr, o, other) in days.items():
        print(f"{day}: {cr} of {c} suite choices, {other} of {o} other decisions reproduced")
    older = [x for s in every for g in s.gates for x in g.logged if g.t < RULES_SINCE and chosen(g)]
    if older:
        print(f"not compared, older rules before {RULES_SINCE}: {sum(x.startswith('suite choice') for x in older)} suite choices, "
              f"{sum(not x.startswith('suite choice') for x in older)} other decisions")
    diffs += [f"{g.t:%Y-%m-%d %H:%M:%S} logged {g.logged}, not compared: no drive plan in the log before this start"
              for s in every if not s.fast for g in s.gates if g.logged and g.t >= RULES_SINCE and chosen(g)]
    empty = [d for d in a.what if not any(days.get(d, []))] if a.what else [] if any(map(any, days.values())) else ["any day"]
    diffs += [f"nothing to compare on {d}" for d in empty]
    print(*diffs, sep="\n")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
