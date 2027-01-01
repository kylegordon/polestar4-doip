"""`p4 crosscheck`: compare new runs with every earlier run and with the open questions in catalogue/checks.yaml.

Offline and read-only: reads runs/ and catalogue/, returns a Markdown report of proposed catalogue changes for the
owner to approve. It never edits catalogue/ or docs/ and never decides a confidence: AGENTS.md's C rule (the same
change twice, both directions, with the action written down) stays the owner's call; the report only
says whether a check's statistical bar is met.

Pairing. A watch logs a DID only when its value differs from the previous pass (analysis.readings), so between two
of its lines the DID was read on every pass with the earlier value. A paired read is one polling pass in which at
least one of the two DIDs logged a reading: its new value, with the other DID's value from the same pass (its own
next line, if it is read later in the pass and that line is within the two DIDs' first-pass gap plus 1 s, at
most `max_age`; else its last logged value, which that pass read again unchanged). n counts those passes, never
seconds, and pairs never cross a log file (one file = one suite).

The other sources (marks, the session log, outside measures, snapshots and scans) are read by sources.py. Pairs from
snapshots and scans are listed on their own and never count towards a bar. A check against an outside measure is judged
on all days together: its levels are absolute, so days that each sit at one level are evidence.
"""
import bisect
import datetime
import glob
import json
import math
import re
import os
from collections import Counter
from typing import Callable, NamedTuple

import yaml

from . import analysis, decode, store
from .privacy import mask, private_key, screen_partly

KINDS = {"linear", "zero_together", "equal"}
CHECK_REQUIRED = {"id", "signal", "hypothesis", "kind", "a", "b", "bar", "opened"}
CHECK_OPTIONAL = {"max_age", "active_above", "note", "since"}
DID_KEYS = {"did", "scale", "add", "signed", "byte", "bytes"}
BAR_KEYS = {
    "linear": ({"min_pairs", "r_min"}, {"slope"}),
    "zero_together": ({"min_pairs", "max_mismatch", "dead_band_a", "dead_band_b"}, {"min_each"}),
    "equal": ({"min_pairs", "tolerance", "min_rises", "min_levels"}, {"min_falls", "min_holds", "max_mismatch"}),
}
DEFAULT_MAX_AGE = 3.0
SHORT = "%d reply value(s) too short for the word, left out"
OUTSIDE_MAX_AGE = 3600.0  # against an outside measure: a parked car's value stands until it is read again
MEETS = "meets bar: ready for owner review for C"
MEETS_LEAD = "new lead: meets bar, owner review for a P entry"
EQUAL_MISMATCH = 0.1      # share of pairs an `equal` check may have outside its tolerance (the app can lag the car)
ENUM_MAX = 16       # a DID with at most this many distinct earlier values is treated as a state, not a quantity
SHOW_BYTES = 8      # longer payloads are counted, not printed
RATE_JUMP = 0.2     # a failure or all-ff share this much above the earlier share is reported


# -- catalogue/checks.yaml ---------------------------------------------------
def _key(text) -> str:
    if not isinstance(text, str) or len(text) != 9 or text[4] != ":":
        raise ValueError("%r is not MOD:DID" % (text,))
    try:
        int(text[:4], 16)
        int(text[5:], 16)
    except ValueError:
        raise ValueError("%r is not MOD:DID" % (text,))
    return text.upper()


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _fit(cid: str, check: dict, sig: dict) -> None:
    """ValueError unless the check's a is the DID, byte field and signedness of the signal it names."""
    a = check["a"]
    if a["did"] not in {"%s:%s" % (m.upper(), sig["did"].upper()) for m in sig["module"].split(",")}:
        raise ValueError("check %s: signal %s is not on a.did %s" % (cid, sig["id"], a["did"]))
    if ("offset" in sig or "len" in sig) and (a.get("byte", 0), a.get("bytes")) != (sig.get("offset", 0), sig.get("len")):
        raise ValueError("check %s: signal %s is byte %s, bytes %s of the reply: give a that byte and bytes" % (
            cid, sig["id"], sig.get("offset", 0), sig.get("len", "the rest")))
    if "bits" in sig:
        raise ValueError("check %s: signal %s is only bits of the reply, which a check cannot read" % (cid, sig["id"]))
    if sig.get("type") == "s" and not a.get("signed"):
        raise ValueError("check %s: signal %s is signed, a is not" % (cid, sig["id"]))


def load_checks(path: str | None = None, signal_ids: set[str] | None = None, signals: list[dict] | None = None) -> list[dict]:
    """catalogue/checks.yaml, validated: required and known keys only, known kind, a bar with the kind's
    thresholds, DIDs as MOD:DID (never a private one) or, for b, an outside measure's name, and a signal that is a
    signals.yaml id or lead:<MOD:DID>. A signal id must fit `a` (see _fit), judged with `signals`, or the catalogue
    when neither argument is given (with signal_ids alone only the id is looked up)."""
    from .sources import OUTSIDE_NAME
    path = path or os.path.join(store.root(), "catalogue", "checks.yaml")
    with open(path) as f:
        checks = yaml.safe_load(f) or []
    if not isinstance(checks, list):
        raise ValueError("checks.yaml must be a list of checks")
    if signals is None and signal_ids is None:
        signals = decode.load()
    by_id = {s["id"]: s for s in signals or []}
    if signal_ids is None:
        signal_ids = set(by_id)
    seen = set()
    for c in checks:
        cid = c.get("id") if isinstance(c, dict) else None
        if not isinstance(c, dict) or not isinstance(cid, str):
            raise ValueError("check %r: each check is a mapping with a string id" % (c,))
        missing, unknown = CHECK_REQUIRED - set(c), set(c) - CHECK_REQUIRED - CHECK_OPTIONAL
        if missing or unknown:
            raise ValueError("check %s: missing %s, unknown %s" % (cid, sorted(missing), sorted(unknown)))
        if cid in seen:
            raise ValueError("check %s: duplicate id" % cid)
        seen.add(cid)
        if c["kind"] not in KINDS:
            raise ValueError("check %s: kind must be one of %s" % (cid, sorted(KINDS)))
        for side in ("a", "b"):
            d = c[side]
            if side == "b" and isinstance(d, dict) and "outside" in d:
                if (set(d) != {"outside", "unit"} or not isinstance(d["outside"], str) or not OUTSIDE_NAME.fullmatch(d["outside"])
                        or not isinstance(d["unit"], str) or not d["unit"].strip()):
                    raise ValueError("check %s: b must be {outside: name, unit: text}, the name app., screen., charger. or "
                                     "gauge. and lower-case letters" % cid)
                continue
            if not isinstance(d, dict) or "did" not in d or set(d) - DID_KEYS:
                raise ValueError("check %s: %s must be {did, scale?, add?, signed?}" % (cid, side))
            d["did"] = _key(d["did"])
            if private_key(d["did"]):
                raise ValueError("check %s: %s is private and never read by crosscheck" % (cid, d["did"]))
            for k in ("scale", "add"):
                if not _is_num(d.get(k, 0)):
                    raise ValueError("check %s: %s.%s must be a number" % (cid, side, k))
            for k, least in (("byte", 0), ("bytes", 1)):
                if k in d and (not isinstance(d[k], int) or isinstance(d[k], bool) or d[k] < least):
                    raise ValueError("check %s: %s.%s must be a whole number of at least %d" % (cid, side, k, least))
            if not isinstance(d.get("signed", False), bool):
                raise ValueError("check %s: %s.signed must be true or false" % (cid, side))
        outside = "outside" in c["b"]
        if (c["kind"] == "equal" and not outside) or (c["kind"] == "zero_together" and outside):
            raise ValueError("check %s: kind %s does not fit b (equal is for an outside measure, zero_together for a DID)" % (
                cid, c["kind"]))
        if outside and "active_above" in c:
            raise ValueError("check %s: active_above is not used with an outside measure" % cid)
        if c["a"]["did"] == c["b"].get("did"):
            raise ValueError("check %s: a and b are the same DID" % cid)
        sig = c["signal"]
        if not isinstance(sig, str):
            raise ValueError("check %s: signal must be a string" % cid)
        if sig.startswith("lead:"):
            if _key(sig[5:]) not in (c["a"]["did"], c["b"].get("did")):
                raise ValueError("check %s: a lead must name one of the check's DIDs" % cid)
        elif sig not in signal_ids:
            raise ValueError("check %s: signal %r is not in signals.yaml" % (cid, sig))
        elif sig in by_id:
            _fit(cid, c, by_id[sig])
        need, extra = BAR_KEYS[c["kind"]]
        bar = c["bar"]
        if not isinstance(bar, dict) or need - set(bar) or set(bar) - need - extra:
            raise ValueError("check %s: bar needs %s (optional %s)" % (cid, sorted(need), sorted(extra)))
        if c["kind"] == "equal" and ("min_falls" in bar) == ("min_holds" in bar):
            raise ValueError("check %s: bar needs one of min_falls and min_holds (a counter that never falls)" % cid)
        for k in ("min_pairs", "min_each", "min_rises", "min_falls", "min_holds", "min_levels"):
            if k in bar and (not isinstance(bar[k], int) or isinstance(bar[k], bool) or bar[k] < 1):
                raise ValueError("check %s: bar.%s must be a whole number of at least 1" % (cid, k))
        for k in ("r_min", "max_mismatch", "dead_band_a", "dead_band_b", "tolerance"):
            if k in bar and (not _is_num(bar[k]) or bar[k] < 0):
                raise ValueError("check %s: bar.%s must be a number of at least 0" % (cid, k))
        if "slope" in bar and not (isinstance(bar["slope"], list) and len(bar["slope"]) == 2
                                   and all(_is_num(x) for x in bar["slope"]) and bar["slope"][0] <= bar["slope"][1]):
            raise ValueError("check %s: bar.slope must be [low, high]" % cid)
        if outside and c["b"]["unit"] == "on/off" and bar.get("max_mismatch") != 0:
            raise ValueError("check %s: a check against an on/off series is kind equal with bar.max_mismatch: 0" % cid)
        # Month only: checks.yaml is tracked and published, and session dates go out as month and year (AGENTS.md).
        if not (isinstance(c["opened"], str) and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", c["opened"])):
            raise ValueError("check %s: opened must be a month (YYYY-MM)" % cid)
        if "since" in c and not (isinstance(c["since"], str) and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", c["since"])):
            raise ValueError("check %s: since must be a month (YYYY-MM)" % cid)
        if "active_above" in c and (not _is_num(c["active_above"]) or c["active_above"] < 0):
            raise ValueError("check %s: active_above must be a number of at least 0" % cid)
        if not _is_num(c.get("max_age", DEFAULT_MAX_AGE)) or c.get("max_age", DEFAULT_MAX_AGE) <= 0:
            raise ValueError("check %s: max_age must be a positive number of seconds" % cid)
    return checks


def word(spec: dict) -> Callable[[bytes], bytes | None]:
    """Payload -> the bytes a spec decodes: the whole payload, or with `byte` (counted from 0) and/or `bytes` that
    slice of it. None when the payload is too short to hold the slice (or empty): such a reply is never decoded."""
    start, n = spec.get("byte", 0), spec.get("bytes")

    def cut(b: bytes) -> bytes | None:
        end = len(b) if n is None else start + n
        return b[start:end] if b and start < end <= len(b) else None
    return cut


def transform(spec: dict) -> Callable[[bytes], float]:
    """Payload -> number: the payload (or the `byte`/`bytes` slice of it, see word) as a big-endian integer (two's
    complement if signed) * scale + add. ValueError when the payload is too short for the slice."""
    scale, add, signed = spec.get("scale", 1), spec.get("add", 0), bool(spec.get("signed", False))
    if "byte" not in spec and "bytes" not in spec:
        return lambda b: int.from_bytes(b, "big", signed=signed) * scale + add
    cut = word(spec)

    def number(b: bytes) -> float:
        w = cut(b)
        if w is None:
            raise ValueError("payload of %d bytes is too short for the word" % len(b))
        return int.from_bytes(w, "big", signed=signed) * scale + add
    return number


def number_or_none(spec: dict) -> Callable[[bytes], float | None]:
    """transform(), with None for a payload too short for the word, so that one such reply costs only itself."""
    cut, number = word(spec), transform(spec)
    return lambda b: number(b) if cut(b) is not None else None


# -- runs/ -------------------------------------------------------------------
class Log(NamedTuple):
    day: str
    name: str                       # "<day>/watch-x.log"
    readings: list[analysis.Reading]
    unparsed: int = 0               # lines that were neither readings nor known headers
    breaks: tuple = ()              # times of connected:/ERROR lines (polling stopped or restarted)
    break_info: tuple = ()          # the same lines as (time, "connected", "error", "baseline", "stall" or "resume", readings before, reads per pass)
    passes: tuple = ()              # for each pass line, the readings before it


def run_days(root: str) -> list[str]:
    days = []
    for d in sorted(glob.glob(os.path.join(root, "runs", "*"))):
        try:
            datetime.date.fromisoformat(os.path.basename(d))
        except ValueError:
            continue
        names = os.listdir(d)
        # a day with only exported app values (sources.py reads them), a report or an unfinished export is no run
        if not names or any(n not in ("outside.jsonl", "crosscheck.md") and not n.startswith(".outside-") for n in names):
            days.append(os.path.basename(d))
    return days


def watch_log_paths(root: str, day: str) -> list[str]:
    """The watch logs of a run day (`watch-*.log`, and `*-watch-*.log` pulled from another machine), sorted."""
    d = os.path.join(root, "runs", day)
    return sorted(set(glob.glob(os.path.join(d, "watch-*.log")) + glob.glob(os.path.join(d, "*-watch-*.log"))))


def watch_logs(root: str, day: str, utc: bool = False) -> list[Log]:
    """Every watch log of a run day, read with analysis.readings (`utc`: see analysis.Clock)."""
    out = []
    for p in watch_log_paths(root, day):
        st: dict = {}
        with open(p) as f:
            rs = analysis.readings(f, datetime.date.fromisoformat(day), st, utc)
        out.append(Log(day, "%s/%s" % (day, os.path.basename(p)), rs, st["unparsed"], tuple(st["breaks"]),
                       tuple(st["break_info"]), tuple(p.before for p in st["passes"])))
    return out


def other_values(root: str, day: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(key, hex) of every answered read in a day's scans and snapshots, for the per-DID history, and a list of
    what could not be read (bad scan lines per file, unreadable snapshots) for the report's inputs section."""
    d = os.path.join(root, "runs", day)
    out = []
    problems = []
    for p in sorted(glob.glob(os.path.join(d, "scan-*.jsonl"))):
        bad = 0
        with open(p) as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                if not isinstance(r, dict):
                    bad += 1
                elif r.get("status") == "ok":
                    tgt, did, data = r.get("tgt"), r.get("did"), r.get("data")
                    if (isinstance(tgt, str) and isinstance(did, str) and isinstance(data, str)
                            and re.fullmatch(r"[0-9A-Fa-f]{4}", tgt) and re.fullmatch(r"[0-9A-Fa-f]{4}", did)):
                        key = "%s:%s" % (tgt.upper(), did.upper())
                        out.append((key, screen_partly(key, data)))
                    else:
                        bad += 1  # an answered read missing its module, DID or data
        if bad:
            problems.append("%s/%s: %d unreadable line(s)" % (day, os.path.basename(p), bad))
    for p in sorted(glob.glob(os.path.join(d, "snap-*.json"))):
        try:
            with open(p) as f:
                vals = json.load(f).get("values", {})
            if not isinstance(vals, dict):
                raise ValueError("no values mapping")
        except (OSError, ValueError, AttributeError) as e:
            problems.append("%s/%s: not read (%s)" % (day, os.path.basename(p), type(e).__name__))
            continue
        out += [(k, screen_partly(k, v)) for k, v in vals.items() if isinstance(v, str)]
    return out, problems


# -- pairing and statistics --------------------------------------------------
class Pair(NamedTuple):
    t: datetime.datetime
    a: float
    b: float
    held: float  # seconds until the next reading of either DID in this log (time this state was seen)


def pass_gap(readings: list[analysis.Reading], a_key: str, b_key: str) -> float | None:
    """Seconds between the first lines of a and b (their first-pass reads), or None if one never appears."""
    first: dict[str, datetime.datetime] = {}
    for r in readings:
        if r.key in (a_key, b_key) and r.key not in first:
            first[r.key] = r.t
            if len(first) == 2:
                return abs((first[a_key] - first[b_key]).total_seconds())
    return None


def watches(readings: list[analysis.Reading], break_info=()) -> list[tuple[int, int]]:
    """The readings of each watch in one log, as (first, end) numbers. A new watch starts at a restart (see
    analysis.clock_events) and, for a log without its connected: lines, at a first-pass line for a DID that has one already."""
    events, _, _ = analysis.clock_events(readings, break_info, set())
    starts = {e[3] for e in events if e[1] == "restart"}
    edges, seen = [0], set[str]()
    for i, r in enumerate(readings):
        if i in starts or r.kind == "first" and r.key in seen:
            edges.append(i)
            seen.clear()
        seen.add(r.key)
    return [(x, y) for x, y in zip(edges, [*edges[1:], len(readings)]) if x < y]


def pair_reads(readings: list[analysis.Reading], a_key: str, b_key: str, ta, tb, max_age: float,
               breaks=(), passes=(), break_info=(), skip_apart: bool = False) -> list[Pair]:
    """Paired reads of a and b in one log (see the module docstring). Failures, and values ta or tb gives None for, clear a side until it reads again.
    `held` stops at the next break (a connected: or ERROR line, or a stall), so time with no polling is not counted.
    A new watch appended to the file is paired by itself (see watches): no value carries over. skip_apart leaves out a
    watch that reads the two DIDs further apart than max_age. Two lines with a pass line between them (`passes`: the readings before each) are not of one pass,
    however close their times."""
    stops, marks = sorted(breaks), sorted(passes)
    out: list[Pair] = []
    for lo, hi in watches(readings, break_info):
        gap = pass_gap(readings[lo:hi], a_key, b_key) if skip_apart else None
        if gap is None or gap <= max_age:
            out += _pair_watch(readings[lo:hi], lo, a_key, b_key, ta, tb, max_age, stops, marks)
    return out


def _pair_watch(readings, offset: int, a_key: str, b_key: str, ta, tb, max_age: float, stops: list, marks: list) -> list[Pair]:
    """pair_reads for one watch, whose first reading is number `offset` of its log."""
    at = [offset + n for n, r in enumerate(readings) if r.key in (a_key, b_key)]
    ev = [readings[n - offset] for n in at]
    if not ev:
        return []
    end = max(r.t for r in readings)
    # A pass reads the suite in a fixed order, which the first pass shows. Only a line of the DID read first can
    # take the other DID's next line as its same-pass partner; looking ahead from the DID read second would reach
    # into the next pass.
    # The window for that partner is the gap between the two DIDs' first-pass lines plus 1 s (stamps are whole
    # seconds, so the same gap can stamp one second longer), capped by max_age: further away is a later pass.
    first_read = ev[0].key
    second = next((r for r in ev if r.key != first_read), None)
    window = max_age if second is None else min(max_age, (second.t - ev[0].t).total_seconds() + 1.0)
    cur: dict[str, float | None] = {a_key: None, b_key: None}

    def value(r):
        p = analysis.payload(r.value)
        return (ta if r.key == a_key else tb)(p) if p else None

    raw = []
    i = 0
    while i < len(ev):
        r = ev[i]
        cur[r.key] = value(r)
        j = i + 1
        if (r.key == first_read and j < len(ev) and ev[j].key != r.key
                and (ev[j].t - r.t).total_seconds() <= window
                and bisect.bisect_right(marks, at[i]) == bisect.bisect_right(marks, at[j])):  # no pass line between
            cur[ev[j].key] = value(ev[j])  # the other DID changed in the same pass
            j += 1
        raw.append((r.t, cur[a_key], cur[b_key]))
        i = j
    out = []
    for k, (t, a, b) in enumerate(raw):
        nxt = raw[k + 1][0] if k + 1 < len(raw) else end
        k_stop = bisect.bisect_right(stops, t)
        if k_stop < len(stops):
            nxt = min(nxt, stops[k_stop])
        if a is not None and b is not None:
            out.append(Pair(t, a, b, (nxt - t).total_seconds()))
    return out


def linear_stats(pairs: list[Pair]) -> dict:
    """n, Pearson r, and a = slope * b + intercept by least squares (None where undefined)."""
    n = len(pairs)
    res: dict = {"n": n, "r": None, "slope": None, "intercept": None}
    if n < 3:
        return res
    # Compared as values, not through the sums: rounding in the mean leaves a constant side a tiny non-zero spread.
    flat_a, flat_b = len({p.a for p in pairs}) == 1, len({p.b for p in pairs}) == 1
    ma = sum(p.a for p in pairs) / n
    mb = sum(p.b for p in pairs) / n
    sab = sum((p.a - ma) * (p.b - mb) for p in pairs)
    saa = sum((p.a - ma) ** 2 for p in pairs)
    sbb = sum((p.b - mb) ** 2 for p in pairs)
    if sbb and not flat_b:
        res["slope"] = sab / sbb
        res["intercept"] = ma - res["slope"] * mb
    if saa and sbb and not flat_a and not flat_b:
        res["r"] = sab / math.sqrt(saa * sbb)
    return res


def zero_stats(pairs: list[Pair], band_a: float, band_b: float) -> dict:
    """Crosstab of a-at-zero against b-at-zero (|value| <= its dead band), in paired reads and in seconds."""
    cells: Counter[tuple[bool, bool]] = Counter()
    secs: dict[tuple[bool, bool], float] = {}
    for p in pairs:
        cell = (abs(p.a) <= band_a, abs(p.b) <= band_b)
        cells[cell] += 1
        secs[cell] = secs.get(cell, 0.0) + p.held
    n = len(pairs)
    mism = cells[(True, False)] + cells[(False, True)]
    return {"n": n, "both_zero": cells[(True, True)], "a_zero_only": cells[(True, False)],
            "b_zero_only": cells[(False, True)], "both_nonzero": cells[(False, False)],
            "mismatch": mism / n if n else None,
            "secs_both_zero": secs.get((True, True), 0.0), "secs_both_nonzero": secs.get((False, False), 0.0),
            "secs_mismatch": secs.get((True, False), 0.0) + secs.get((False, True), 0.0)}


def passes(check: dict, st: dict) -> tuple[bool | None, str]:
    """Whether one day's (or the overall) statistics meet the check's bar, and the verdict as printed. None (no
    verdict, neither for nor against) says why: too few pairs, one side constant, or only one state seen."""
    bar = check["bar"]
    if st["n"] < bar["min_pairs"]:
        return None, "too few pairs (%d of %d)" % (st["n"], bar["min_pairs"])
    if check["kind"] == "linear":
        if st["r"] is None:
            return None, "one side constant"
        if st["r"] < bar["r_min"]:
            return False, "FAILS (r below %g)" % bar["r_min"]
        lo, hi = bar.get("slope", (-math.inf, math.inf))
        if st["slope"] is None or not lo <= st["slope"] <= hi:
            return False, "FAILS (slope outside %g..%g)" % (lo, hi)
        return True, "meets"
    most = bar.get("max_mismatch", EQUAL_MISMATCH)
    if st["mismatch"] > most:
        if check["kind"] == "equal" and round(st["mismatch"] * st["n"]) == 1:
            return None, "one mismatch in %d pairs, too few to judge" % st["n"]
        return False, "FAILS (mismatch above %.0f%%)" % (100 * most)
    if check["kind"] == "equal":
        if "min_holds" in bar and st["falls"]:
            return False, "FAILS (a counter that fell)"
        thin = ["%s %d of %d" % (label, st[k], bar[need]) for k, need, label in (
            ("rises", "min_rises", "separate rises"), ("falls", "min_falls", "separate falls"), ("holds", "min_holds", "levels held"),
            ("up_levels", "min_levels", "levels matched rising"), ("down_levels", "min_levels", "levels matched falling"))
                if need in bar and st[k] < bar[need] and not (k == "down_levels" and "min_falls" not in bar)]
        return (None, "too little movement (%s)" % ", ".join(thin)) if thin else (True, "meets")
    need = bar.get("min_each", 1)
    if st["both_zero"] < need or st["both_nonzero"] < need:
        # agreeing, but one state is missing or thin: says nothing about zero together
        return None, "one state only (both zero %d, both non-zero %d; %d each needed)" % (
            st["both_zero"], st["both_nonzero"], need)
    return True, "meets"


def evaluate(check: dict, logs: list[Log], new_days: set[str]) -> dict:
    """Per-day and overall results of one check over all logs up to the newest new day."""
    a, b = check["a"]["did"], check["b"]["did"]
    ta, tb = number_or_none(check["a"]), number_or_none(check["b"])
    short = 0
    age = float(check.get("max_age", DEFAULT_MAX_AGE))
    floor = check.get("active_above")
    per_day: dict[str, list[Pair]] = {}
    day_logs: dict[str, list[str]] = {}
    read_new = {a: False, b: False}
    together_new = False
    apart: list[str] = []
    start = check["since"] + "-01" if "since" in check else ""
    left_out: set[str] = set()
    for log in logs:
        keys = {r.key for r in log.readings}
        if log.day in new_days:
            for k in (a, b):
                read_new[k] = read_new[k] or k in keys
        if a not in keys or b not in keys:
            continue
        if log.day < start:
            left_out.add(log.day)
            continue
        together_new = together_new or log.day in new_days
        gaps = [g for lo, hi in watches(log.readings, log.break_info)
                if (g := pass_gap(log.readings[lo:hi], a, b)) is not None and g > age]
        if gaps:
            # read too far apart within a pass: a held value could be a pass old, so pair_reads leaves that watch out
            apart.append("%s (%gs apart)" % (log.name, max(gaps)))
        short += sum((ta if r.key == a else tb)(p) is None for r in log.readings if r.key in (a, b) and (p := analysis.payload(r.value)))
        ps = pair_reads(log.readings, a, b, ta, tb, age, log.breaks, log.passes, log.break_info, skip_apart=True)
        if floor is not None:
            ps = [p for p in ps if abs(p.a) > floor or abs(p.b) > floor]
        if ps:
            per_day.setdefault(log.day, []).extend(ps)
            day_logs.setdefault(log.day, []).append(log.name)
    stat = linear_stats if check["kind"] == "linear" else (
        lambda ps: zero_stats(ps, check["bar"]["dead_band_a"], check["bar"]["dead_band_b"]))
    days = {d: stat(ps) for d, ps in sorted(per_day.items())}
    for d, st in days.items():
        st["pass"], st["why"] = passes(check, st)
    overall = stat([p for ps in per_day.values() for p in ps])
    overall["pass"], overall["why"] = passes(check, overall)
    good = [d for d, st in days.items() if st["pass"]]
    bad = [d for d, st in days.items() if st["pass"] is False]
    # One passing day is enough: a bar never waits for more days. It must pass within a day, because pooling days that
    # each sit at their own steady level can fit a line that no single day shows.
    return {"days": days, "overall": overall, "good_days": good, "bad_days": bad,
            "met": bool(good) and not bad and overall["pass"] is True,
            "new_bad": [d for d in bad if d in new_days], "new_good": [d for d in good if d in new_days],
            "new_days_paired": [d for d in days if d in new_days],
            "read_new": read_new, "together_new": together_new, "apart": apart, "short": short, "left_out": sorted(left_out), "logs": [n for d in sorted(day_logs) if d in new_days for n in day_logs[d]]}


def evaluate_outside(check: dict, ev, new_days: set[str]) -> dict:
    """evaluate() for a check against an outside measure; `ev` is sources.Evidence. The keys the report shares are the same."""
    from . import sources
    key, name = check["a"]["did"], check["b"]["outside"]
    # In another unit nothing is compared: the report lists it under Gaps, never as a failed check.
    values = ev.outside.values.get(name, []) if ev.outside.units.get(name) == check["b"]["unit"] else []
    start = check["since"] + "-01" if "since" in check else ""
    left_out = sorted({sources.day_of(t) for t, _ in values if sources.day_of(t) < start})
    values = [v for v in values if sources.day_of(v[0]) >= start]
    got = sources.match_outside(check, ev.spans(key), values) if values else sources.Matched([], 0, 0, 0, 0)
    matches, holds = got.matches, got.holds
    if check["kind"] == "linear":
        st = linear_stats([Pair(datetime.datetime.fromtimestamp(m.t), m.a, m.b, 0.0) for m in matches])
    else:
        if "min_holds" in check["bar"]:
            matches = sources.drop_outliers(matches, check["bar"]["tolerance"])
        n = len(matches)
        st = {"n": n, "mismatch": sum(not m.ok for m in matches) / n if n else None, "holds": holds,
              **sources.separate_moves(matches, check["bar"]["tolerance"], "min_holds" in check["bar"])}
    st["pass"], st["why"] = passes(check, st)
    days = {d: sum(sources.day_of(m.t) == d for m in matches) for d in sorted({sources.day_of(m.t) for m in matches})}
    # the hours after midnight belong to the run of the day before, unless that day has runs of its own
    new = [d for d in days if d in new_days or d not in ev.days and
           (datetime.date.fromisoformat(d) - datetime.timedelta(days=1)).isoformat() in new_days]
    return {"overall": st, "days": days, "left_out": left_out, "met": st["pass"] is True, "new_days_paired": new, "new_good": new if st["pass"] else [],
            "new_bad": new if st["pass"] is False else [], "logs": [], "values": sum(v is not None for _, v in values),
            "old": got.old, "repeated": got.repeated, "short": got.short,
            "worst": sorted((m for m in matches if not m.ok), key=lambda m: -abs(m.a - m.b))[:3]}


# -- per-DID history ---------------------------------------------------------
class KeyDay:
    __slots__ = ("n", "values", "fails", "allff")

    def __init__(self):
        self.n = 0
        self.values: Counter = Counter()
        self.fails: Counter = Counter()
        self.allff = 0

    def add(self, value: str) -> None:
        self.n += 1
        p = analysis.payload(value)
        if p is None:
            self.fails[value] += 1
            return
        self.values[value] += 1
        if len(p) >= 2 and p == b"\xff" * len(p):
            self.allff += 1


def key_history(logs: list[Log], extra: dict[str, list[tuple[str, str]]]) -> dict[str, dict[str, KeyDay]]:
    """key -> day -> KeyDay over watch readings plus scan/snapshot values. Private keys are left out."""
    out: dict[str, dict[str, KeyDay]] = {}
    for log in logs:
        for r in log.readings:
            if not private_key(r.key):
                out.setdefault(r.key, {}).setdefault(log.day, KeyDay()).add(r.value)
    for day, kv in extra.items():
        for k, v in kv:
            if not private_key(k):
                out.setdefault(k, {}).setdefault(day, KeyDay()).add(v)
    return out


def _num(value: str) -> int | None:
    p = analysis.payload(value)
    return int.from_bytes(p, "big") if p and len(p) <= 4 else None


def _range(values) -> tuple[int, int] | None:
    nums = [x for x in (_num(v) for v in values) if x is not None]
    return (min(nums), max(nums)) if nums else None


def _span(rg: tuple[int, int]) -> str:
    """lo..hi, in hex above eight digits so a 4-byte value is not taken for a long number by privacy.mask."""
    return "..".join(("%d" % x) if x < 10 ** 8 else ("0x%x" % x) for x in rg)


def _share(days: list[KeyDay], attr: str) -> float | None:
    n = sum(d.n for d in days)
    if not n:
        return None
    return sum(d.allff if attr == "allff" else sum(d.fails.values()) for d in days) / n


def _enum_map(sig: dict) -> tuple[int, int | None, set[str]]:
    return sig.get("offset", 0), sig.get("len"), {k.lower() for k in sig["values"]}


def novelties(hist: dict[str, dict[str, KeyDay]], new_days: set[str], sigs_by_key: dict[str, list[dict]]) -> dict:
    """What the new runs show that earlier runs did not, per DID: first reads, new values (state-like DIDs),
    widened ranges (quantities), values outside a catalogued values: map, new failures and higher failure or
    all-ff shares. Only DIDs with something new are returned."""
    first: list[str] = []
    items: list[tuple[str, list[str], int, list[str]]] = []
    enums: list[tuple[str, str, str, bool]] = []
    issues: set[tuple[str, str, str]] = set()  # values a values: map cannot be applied to (too short, too long)
    for key in sorted(hist):
        days = hist[key]
        new = [days[d] for d in days if d in new_days]
        old = [days[d] for d in days if d not in new_days]
        if not new:
            continue
        if not old:
            first.append(key)
        notes = []
        new_vals = set().union(*(set(d.values) for d in new))
        old_vals = set().union(*(set(d.values) for d in old)) if old else set()
        for sig in sigs_by_key.get(key, []):
            if "values" not in sig:
                continue
            off, ln, known = _enum_map(sig)
            unavailable = {u.lower() for u in sig.get("unavailable", ())}
            for v in sorted(new_vals):
                part = v[2 * off:2 * (off + ln)] if ln else v[2 * off:]
                if len(v) < 2 * (off + (ln or 1)):
                    issues.add((key, sig["id"], "a %d-byte value is shorter than offset %d%s" % (
                        len(v) // 2, off, " + len %d" % ln if ln else "")))
                    continue
                if part in known or part in unavailable:
                    continue
                if len(part) > 2 * SHOW_BYTES:
                    issues.add((key, sig["id"], "a value outside the map, too long to show (%d bytes)" % (len(part) // 2)))
                    continue
                enums.append((key, sig["id"], part, part in {
                    (o[2 * off:2 * (off + ln)] if ln else o[2 * off:]) for o in old_vals}))
        if old:
            fresh = new_vals - old_vals
            if fresh and len(old_vals) <= ENUM_MAX:
                if all(len(v) <= 2 * SHOW_BYTES for v in fresh):
                    notes.append("new values %s (earlier: %s)" % (", ".join(sorted(fresh)[:8]) + (" ..." if len(fresh) > 8 else ""),
                                                                 ", ".join(sorted(old_vals)[:8]) + (" ..." if len(old_vals) > 8 else "")))
                else:
                    notes.append("%d new values (long payload, not shown)" % len(fresh))
            elif fresh:
                rn, ro = _range(new_vals), _range(old_vals)
                if rn and ro and (rn[0] < ro[0] or rn[1] > ro[1]):
                    notes.append("raw range %s, earlier %s" % (_span(rn), _span(ro)))
            new_f = set().union(*(set(d.fails) for d in new)) - set().union(*(set(d.fails) for d in old))
            if new_f:
                notes.append("new failures: %s" % ", ".join(sorted(new_f)))
            for attr, label in (("fails", "failure"), ("allff", "all-ff")):
                sn, so = _share(new, attr), _share(old, attr)
                if sn is not None and so is not None and sn - so >= RATE_JUMP and sum(d.n for d in new) >= 5:
                    notes.append("%s share of logged lines %.0f%% (earlier %.0f%%)" % (label, 100 * sn, 100 * so))
        if notes:
            per_day = []
            for d in sorted(days)[-6:]:
                kd = days[d]
                rg = _range(kd.values)
                per_day.append("%s%s: %s%s" % (d, "*" if d in new_days else "", _span(rg) if rg else "%d values" % len(kd.values),
                                              ", %d%% failed" % round(100 * sum(kd.fails.values()) / kd.n) if kd.fails else ""))
            items.append((key, notes, len(days) - len(new), per_day))
    return {"first": first, "items": items, "enums": sorted(set(enums)), "enum_issues": sorted(issues)}


# -- report ------------------------------------------------------------------
def _f(x, nd=3) -> str:
    return "-" if x is None else ("%.*f" % (nd, x))


def _label(check: dict, sigs: dict[str, dict]) -> str:
    s = check["signal"]
    return "%s (lead)" % s[5:] if s.startswith("lead:") else "%s (%s)" % (s, sigs[s]["confidence"])


def _evidence(check: dict, res: dict) -> str:
    since = "; since %s, %d earlier day(s) left out" % (check["since"], len(res["left_out"])) if res["left_out"] else ""
    return _figures(check, res) + since


def _figures(check: dict, res: dict) -> str:
    o = res["overall"]
    if "outside" in check["b"]:
        text = "%d pairs with %s on %d day(s)" % (o["n"], check["b"]["outside"], len(res["days"]))
        if check["kind"] == "linear":
            return "%s, r %s, slope %s" % (text, _f(o["r"]), _f(o["slope"], 4))
        return "%s, %s outside the tolerance, %d separate rise(s), %s" % (
            text, "-" if o["mismatch"] is None else "%.1f%%" % (100 * o["mismatch"]), o["rises"],
            "%d level(s) held" % o["holds"] if "min_holds" in check["bar"] else "%d separate fall(s)" % o["falls"])
    days = "%d day(s) passing (%s)" % (len(res["good_days"]), ", ".join(res["good_days"]) or "none")
    if check["kind"] == "linear":
        return "%s; overall %d pairs, r %s, slope %s" % (days, o["n"], _f(o["r"]), _f(o["slope"], 4))
    return "%s; overall %d pairs, %s mismatch" % (days, o["n"], "-" if o["mismatch"] is None else "%.1f%%" % (100 * o["mismatch"]))


def _confirmed(spec: dict, sigs: dict[str, dict]) -> bool:
    """Whether a Confirmed signal covers what a check's side reads: its DID, and the whole reply or the same bytes."""
    mod, did = spec["did"].split(":")
    return any(s["confidence"] == "C" and s["did"].upper() == did and mod in s["module"].upper().split(",")
               and "bits" not in s and (("offset" not in s and "len" not in s)
                    or (s.get("offset", 0), s.get("len")) == (spec.get("byte", 0), spec.get("bytes")))
               for s in sigs.values())


def proposals(checks: list[dict], results: dict[str, dict], sigs: dict[str, dict], nov: dict) -> list[tuple[str, str, str, str]]:
    rows = []
    for c in checks:
        res = results[c["id"]]
        lead = c["signal"].startswith("lead:")
        conf = None if lead else sigs[c["signal"]]["confidence"]
        if res["new_bad"]:
            what = "contradicts C: review" if conf == "C" else "fails the bar on a new day: review"
        elif conf == "C" and res["overall"]["pass"] is False and res["new_days_paired"]:
            what = "contradicts C on all days together: review"  # no new day fails by itself (too few pairs, say)
        elif res["met"] and res["new_good"]:  # a new day too thin to judge is not new evidence
            what = {"C": "", "P": MEETS, None: MEETS_LEAD}[conf]
        elif res["met"] and "outside" in c["b"]:  # an export can fill in earlier days later
            what = {"C": "", "P": MEETS, None: MEETS_LEAD}[conf]
            what = what and what + ", on earlier days only"
        else:
            continue
        if what == MEETS and "did" in c["b"] and not _confirmed(c["b"], sigs):
            what = "meets bar, but the reference %s is not graded C: not enough for C" % c["b"]["did"]
        if what:
            rows.append((_label(c, sigs), "%s [%s]" % (what, c["id"]), _evidence(c, res), ", ".join(res["logs"]) or "-"))
    for key, sid, part, seen_before in nov["enums"]:
        if not seen_before:
            rows.append(("%s (%s)" % (sid, sigs[sid]["confidence"]), "new enum value %s on %s" % (part, key),
                         "not in the values: map", "-"))
    for key, sid, text in nov["enum_issues"]:
        rows.append(("%s (%s)" % (sid, sigs[sid]["confidence"]), "values: map does not fit %s: review" % key, text, "-"))
    return rows


def _outside_detail(c: dict, res: dict, sigs: dict) -> list[str]:
    out = ["### %s: %s" % (c["id"], _label(c, sigs)), "", c["hypothesis"].strip(), "",
           "%s of %s against %s (outside measure); bar: %s; nearest reading within %gs." % (
               c["kind"], c["a"]["did"], c["b"]["outside"], ", ".join("%s %s" % kv for kv in c["bar"].items()),
               c.get("max_age", OUTSIDE_MAX_AGE))]
    if c.get("note"):
        out += ["", "Note: " + c["note"].strip()]
    if res["left_out"]:
        out += ["", "Left out (before since %s): %s." % (c["since"], ", ".join(res["left_out"]))]
    o = res["overall"]
    skipped = [text % n for n, text in (
        (res["old"], "%%d outside value(s) not paired: the nearest reading can be more than %gs away or from before the value before it (a slow watch or a long snapshot)"
         % c.get("max_age", OUTSIDE_MAX_AGE)),
        (res["repeated"], "%d not paired: the same value given again"),
        (res["short"], "%d not paired: the nearest reply is too short for the word")) if n]
    if skipped:
        out += ["", "; ".join(skipped) + "."]
    if not o["n"]:
        return out + ["", "No pairs (%d outside value(s))." % res["values"], ""]
    out += ["", "%s of %d outside value(s). Pairs per day: %s." % (
        _evidence(c, res), res["values"], ", ".join("%s: %d" % kv for kv in res["days"].items()))]
    if c["kind"] == "linear":
        out[-1] += " Intercept %s." % _f(o["intercept"], 1)
    elif res["worst"]:
        out[-1] += " Largest differences: %s." % ", ".join("%g against %g" % (round(m.a, 3), m.b) for m in res["worst"])
    return out + ["", "bar met." if res["met"] else "bar not met (%s)." % o["why"], ""]


def _same_file_lines(c: dict, ev) -> list[str]:
    """What the snapshots and scans say about a pair of DIDs; not part of the bar."""
    from . import sources
    out = []
    for label, files in (("Snapshots", ev.snaps), ("Scans", ev.scans)):
        pairs, used, short = sources.same_file_pairs(c, files)
        if short:
            out.append("%s: %d pair(s) left out, a reply too short for the word." % (label, short))
        if not pairs:
            continue
        if c["kind"] == "linear":
            st = linear_stats(pairs)
            text = "r %s, slope %s, intercept %s" % (_f(st["r"]), _f(st["slope"], 4), _f(st["intercept"], 1))
        else:
            st = zero_stats(pairs, c["bar"]["dead_band_a"], c["bar"]["dead_band_b"])
            text = "both zero %d, a zero only %d, b zero only %d, both non-zero %d" % (
                st["both_zero"], st["a_zero_only"], st["b_zero_only"], st["both_nonzero"])
        out.append("%s (not counted in the bar): %d pair(s) from %d file(s), %s." % (label, len(pairs), used, text))
    return out + [""] if out else []


def _check_detail(c: dict, res: dict, sigs: dict, new_days: set[str]) -> list[str]:
    bar = ", ".join("%s %s" % (k, v) for k, v in c["bar"].items())
    out = ["### %s: %s" % (c["id"], _label(c, sigs)), "", c["hypothesis"].strip(), "",
           "%s of %s against %s; bar: %s; pairs within %gs%s." % (
               c["kind"], c["a"]["did"], c["b"]["did"], bar, c.get("max_age", DEFAULT_MAX_AGE),
               "; pairs with either side above %g only" % c["active_above"] if "active_above" in c else "")]
    if c.get("note"):
        out += ["", "Note: " + c["note"].strip()]
    out.append("")
    if res["left_out"]:
        out += ["Left out (before since %s): %s." % (c["since"], ", ".join(res["left_out"])), ""]
    if res["apart"]:
        out += ["Not paired (the two DIDs are read too far apart in one pass): %s." % ", ".join(res["apart"]), ""]
    if res["short"]:
        out += [SHORT % res["short"] + ".", ""]
    if not res["days"]:
        out.append("No paired reads on any day.")
        return out + [""]
    if c["kind"] == "linear":
        out += ["| Day | Pairs | r | Slope | Intercept | Bar |", "|---|---|---|---|---|---|"]
        rows = [(d + ("*" if d in new_days else ""), st) for d, st in res["days"].items()] + [("overall", res["overall"])]
        out += ["| %s | %d | %s | %s | %s | %s |" % (d, st["n"], _f(st["r"]), _f(st["slope"], 4), _f(st["intercept"], 1),
                                                   st["why"]) for d, st in rows]
    else:
        out += ["| Day | Pairs | Both zero | a zero only | b zero only | Both non-zero | Mismatch | Seconds both zero / both non-zero / mismatched | Bar |",
                "|---|---|---|---|---|---|---|---|---|"]
        rows = [(d + ("*" if d in new_days else ""), st) for d, st in res["days"].items()] + [("overall", res["overall"])]
        out += ["| %s | %d | %d | %d | %d | %d | %s | %.0f / %.0f / %.0f | %s |" % (
            d, st["n"], st["both_zero"], st["a_zero_only"], st["b_zero_only"], st["both_nonzero"],
            "-" if st["mismatch"] is None else "%.1f%%" % (100 * st["mismatch"]),
            st["secs_both_zero"], st["secs_both_nonzero"], st["secs_mismatch"], st["why"]) for d, st in rows]
    why = []
    if not res["good_days"]:
        why.append("no single day meets it")
    if res["bad_days"]:
        why.append("failing days: " + ", ".join(res["bad_days"]))
    if res["overall"]["pass"] is not True:
        why.append("overall: " + res["overall"]["why"])
    status = "bar met" if res["met"] else "bar not met (%s)" % "; ".join(why)
    return out + ["", status + ". * = new run day.", ""]


def report(root: str, new_days: list[str], checks: list[dict], sig_list: list[dict]) -> str:
    """The whole Markdown report, masked."""
    from . import sources  # it imports this module
    all_days = [d for d in run_days(root) if d <= max(new_days)]
    new = set(new_days)
    logs = [log for d in all_days for log in watch_logs(root, d)]
    sigs = {s["id"]: s for s in sig_list}
    by_key: dict[str, list[dict]] = {}
    for s in sig_list:
        for mod in s["module"].split(","):
            by_key.setdefault("%s:%s" % (mod.upper(), s["did"].upper()), []).append(s)
    ev = sources.gather(root, all_days, checks, by_key)
    results = {c["id"]: evaluate_outside(c, ev, new) if "outside" in c["b"] else evaluate(c, logs, new) for c in checks}
    step_lines, step_rows = sources.marked_steps(ev, by_key)
    others = {d: other_values(root, d) for d in all_days}
    nov = novelties(key_history(logs, {d: v for d, (v, _) in others.items()}), new, by_key)
    earlier = [d for d in all_days if d not in new]
    out = ["# Cross-check: %s against %d earlier run day(s)" % (", ".join(new_days), len(earlier)), "",
           "Proposals for the owner to approve; nothing here changes the catalogue. The tool reports whether a check's "
           "statistical bar is met; C still needs the same change twice, both directions, with the action written "
           "down with the time (AGENTS.md).", "", "## Inputs", ""]
    for d in new_days:
        dl = [log for log in logs if log.day == d]
        n_read = sum(len(log.readings) for log in dl)
        out.append("- %s: %d watch log(s), %d readings; %d scan/snapshot values" % (d, len(dl), n_read, len(others[d][0])))
        if not n_read and not others[d][0]:
            out.append("- **%s has no watch readings, scans or snapshots: nothing below covers it.**" % d)
    problems = ["%s: %d line(s) not parsed" % (log.name, log.unparsed) for log in logs if log.unparsed]
    problems += [p for d in all_days for p in others[d][1]]
    if problems:
        out.append("- **Not read** (earlier days too, since they set the baseline): " + "; ".join(problems))
    out += ["", "## Sources", "", *sources.source_lines(ev, new_days), "", "## Proposed changes", ""]
    rows = proposals(checks, results, sigs, nov) + step_rows
    if rows:
        out += ["| Signal | Proposal | Evidence | Logs |", "|---|---|---|---|"]
        out += ["| %s | %s | %s | %s |" % r for r in rows]
    else:
        out.append("_none_")
    out += ["", "## Checks (catalogue/checks.yaml)", ""]
    for c in checks:
        if "outside" in c["b"]:
            out += _outside_detail(c, results[c["id"]], sigs)
        else:
            out += _check_detail(c, results[c["id"]], sigs, new) + _same_file_lines(c, ev)
    out += ["## Marked steps", "", *step_lines, ""]
    out += ["## New in these runs, per DID", ""]
    if nov["first"]:
        mods: dict[str, list[str]] = {}
        for k in nov["first"]:
            mods.setdefault(k[:4], []).append(k[5:])
        out.append("Read for the first time (%d DIDs): %s" % (len(nov["first"]), "; ".join(
            "%s %s" % (m, " ".join(ds[:12]) + (" +%d more" % (len(ds) - 12) if len(ds) > 12 else "")) for m, ds in sorted(mods.items()))))
        out.append("")
    for key, sid, part, seen in nov["enums"]:
        out.append("- %s: %s not in %s's values: map%s" % (key, part, sid, " (also seen earlier)" if seen else ""))
    for key, sid, text in nov["enum_issues"]:
        out.append("- %s: %s's values: map does not fit: %s" % (key, sid, text))
    for key, notes, n_old, per_day in nov["items"]:
        out.append("- %s (%d earlier day(s)): %s. Days: %s" % (key, n_old, "; ".join(notes), "; ".join(per_day)))
    if not (nov["first"] or nov["enums"] or nov["enum_issues"] or nov["items"]):
        out.append("_nothing new_")
    out += ["", "## Gaps", ""]
    gaps = []
    for c in checks:
        res = results[c["id"]]
        if "outside" in c["b"]:
            name = c["b"]["outside"]
            if name in ev.outside.mixed:
                gaps.append("- %s: %s is given in more than one unit, not compared" % (c["id"], name))
            elif ev.outside.units.get(name, c["b"]["unit"]) != c["b"]["unit"]:
                gaps.append("- %s: %s is in %s, the check expects %s: not compared" % (
                    c["id"], name, ev.outside.units[name], c["b"]["unit"]))
            elif not res["values"]:
                gaps.append("- %s: no outside data for %s (runs/<date>/outside.jsonl)" % (c["id"], name))
            elif not res["overall"]["n"]:
                gaps.append("- %s: %s has values, but %s was never read near them" % (c["id"], name, c["a"]["did"]))
            elif res["overall"]["pass"] is None:
                gaps.append("- %s: paired but no verdict (%s)" % (c["id"], res["overall"]["why"]))
            if res["overall"]["n"] and not res["new_days_paired"] and any(ev.outside.days[d] for d in new_days):
                gaps.append("- %s: no pair with %s on the new day(s), which have other outside values" % (c["id"], name))
            continue
        missing = [k for k, seen in res["read_new"].items() if not seen]
        if missing:
            gaps.append("- %s: %s not read in the new runs" % (c["id"], " and ".join(missing)))
        elif not res["together_new"]:
            gaps.append("- %s: not read together (add both to one suite)" % c["id"])
        elif not res["new_days_paired"] and any(x.split("/")[0] in new for x in res["apart"]):
            gaps.append("- %s: read in one suite but too far apart in the pass to pair (a smaller suite, or both "
                        "next to each other)" % c["id"])
        elif any(x.split("/")[0] in new for x in res["apart"]):
            gaps.append("- %s: some logs not paired, the two DIDs too far apart in the pass: %s" % (
                c["id"], ", ".join(x for x in res["apart"] if x.split("/")[0] in new)))
        elif not res["new_days_paired"]:
            gaps.append("- %s: read together but no paired reads left (failures on one side%s)" % (
                c["id"], ", or none with either side above %g" % c["active_above"] if "active_above" in c else ""))
        undecided = [d for d in res["new_days_paired"] if res["days"][d]["pass"] is None]
        if undecided:
            gaps.append("- %s: paired but no verdict on %s" % (
                c["id"], "; ".join("%s (%s)" % (d, res["days"][d]["why"]) for d in undecided)))
    out += gaps or ["_none_"]
    return mask("\n".join(out) + "\n")


def pick_days(root: str, date: str | None, since: str | None) -> list[str]:
    days = run_days(root)
    for v in (date, since):
        if v is not None:
            try:
                if not re.fullmatch(r"\d{4}-\d\d-\d\d", v):
                    raise ValueError(v)
                datetime.date.fromisoformat(v)
            except ValueError:
                raise SystemExit("dates are YYYY-MM-DD, got %r" % v)
    if date:
        if date not in days:
            raise SystemExit("no runs/%s" % date)
        return [date]
    if since:
        picked = [d for d in days if d >= since]
        if not picked:
            raise SystemExit("no run days since %s" % since)
        return picked
    if not days:
        raise SystemExit("no run days in runs/")
    return [days[-1]]
