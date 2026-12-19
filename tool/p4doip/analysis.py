"""Offline analysis helpers behind `p4 flips`, `p4 changes`, `p4 findvalue`, `p4 timein` and `p4 stepsize`.

Pure functions over snapshot dicts ({"MOD:DID": hex}) and watch-log lines; cli.py does the file lookup and printing.
Nothing here touches the car."""
import datetime
import math
import re
from typing import NamedTuple

# DIDs that tick on their own: clocks and counters (DD00-DD02), the rolling logs (D200-D2FF) and 9007.
NOISE_DIDS = {0xDD00, 0xDD01, 0xDD02, 0x9007}
NOISE_RANGE = (0xD200, 0xD2FF)


def is_noise(key: str) -> bool:
    did = int(key.split(":")[1], 16)
    return did in NOISE_DIDS or NOISE_RANGE[0] <= did <= NOISE_RANGE[1]


def shorten(text: str, width: int | None) -> str:
    if width is None or width < 3 or len(text) <= width:
        return text
    return text[:width - 2] + ".."


def flips(snaps: list[dict], include_noise: bool = False, stats: dict | None = None) -> list[tuple[str, list[str]]]:
    """Keys whose value alternates over the snapshots: even positions all equal, odd positions all equal, and the
    two differ (A==C!=B, or A==C!=B==D with four). Keys missing from any snapshot are skipped.
    Returns (key, [value per snapshot]) sorted by key."""
    if len(snaps) < 3:
        raise ValueError("flips needs at least three snapshots")
    out = []
    if stats is not None:
        stats["skipped"] = len(set(snaps[0]).union(*snaps[1:]) - set(snaps[0]).intersection(*snaps[1:]))
    for key in sorted(set(snaps[0]).intersection(*snaps[1:])):
        vals = [s[key] for s in snaps]
        if len(set(vals[0::2])) == 1 and len(set(vals[1::2])) == 1 and vals[0] != vals[1]:
            if include_noise or not is_noise(key):
                out.append((key, vals))
    return out


# -- watch logs: one parser for every reading line ---------------------------
# New logs start each line with an ISO timestamp and offset; old ones (and hand-written test logs) with HH:MM:SS.
CLOCK = re.compile(r"^(?:(\d{4}-\d\d-\d\d)T)?(\d\d):(\d\d):(\d\d)(Z|[+-]\d\d:\d\d)? ")
READING = re.compile(r"^(?:\d{4}-\d\d-\d\dT)?\d\d:\d\d:\d\d(?:Z|[+-]\d\d:\d\d)? ([0-9A-F]{4}:[0-9A-F]{4}) (.*)$")
# The watch writes "KEY CHANGE|noisy|baseline-noise|MUTED after old -> new" for a change, "KEY value" on the first pass.
# Values can hold one space ("NRC 22", "no response", "NACK 06"); a decode follows after two spaces.
TRANSITION = re.compile(r"^(CHANGE|noisy|baseline-noise|MUTED after) (.+?) -> (.+?)(?: \(changing more than .*\))?$")


class Clock:
    """Turns a watch log's line stamps into naive local datetimes. Old logs carry only the clock time, so the date
    comes from the run directory and rolls over when the clock goes backwards by more than 12 h; new lines carry
    their own date and need no guess. Stamps are wall-clock times as written (what marks and the session log are
    compared with); with `utc`, a stamp that carries a UTC offset is turned into naive UTC instead, so durations
    stay true across a clock change (wall time jumps or repeats an hour there)."""

    def __init__(self, day: datetime.date, utc: bool = False):
        self.day, self.utc = day, utc
        self.prev: datetime.datetime | None = None

    def __call__(self, line: str) -> datetime.datetime | None:
        m = CLOCK.match(line)
        if not m:
            return None
        try:  # a stamp that is no real time (hour 25, offset +99:00): the line is not understood
            clock = datetime.time(int(m.group(2)), int(m.group(3)), int(m.group(4)))
            date = datetime.date.fromisoformat(m.group(1)) if m.group(1) else None
            tz = (None if not (self.utc and date and m.group(5)) else datetime.timezone.utc if m.group(5) == "Z"
                  else datetime.datetime.strptime(m.group(5), "%z").tzinfo)
        except ValueError:
            return None
        if date and tz:
            t = datetime.datetime.combine(date, clock, tzinfo=tz).astimezone(datetime.timezone.utc).replace(tzinfo=None)
        elif date:
            t = datetime.datetime.combine(date, clock)
        else:
            t = datetime.datetime.combine(self.day, clock)
            while self.prev is not None and t < self.prev - datetime.timedelta(hours=12):
                t += datetime.timedelta(days=1)
        self.prev = t
        return t


class Reading(NamedTuple):
    t: datetime.datetime
    key: str    # "1601:E3E8"
    value: str  # hex payload, or a failure text ("NRC 22", "no response", "NACK 06")
    kind: str   # "first", "CHANGE", "noisy", "baseline-noise" or "MUTED after"


HEADER = re.compile(r"^(connected: |baseline|ERROR )")
CONNECTED = re.compile(r"^connected: (\d+) reads per pass")
# A logged value: hex bytes, or one of the failure texts client.Result writes ("NRC 22", "NACK 06", "no response").
VALUE = re.compile(r"^(?:(?:[0-9a-fA-F]{2})+|(?:NRC|NACK) [0-9a-fA-F]{2}|no response)$")


def readings(lines, day: datetime.date, stats: dict | None = None, utc: bool = False) -> list[Reading]:
    """Every reading line of one watch log in file order: first-pass values and CHANGE, noisy, baseline-noise and
    MUTED lines (each carries the value read), failures included. `connected:`, `baseline` and `ERROR` lines are
    skipped. A watch logs a DID only when its value differs from the previous pass, so between two of its lines
    the DID was read on every pass with the earlier value.
    `stats`, if given, gets "unparsed" (lines that are neither a reading nor a known header, so a format change
    cannot pass unnoticed; also reading lines whose value is neither hex nor a failure text the client writes, and
    lines with an unknown keyword before "->"), "breaks" (times of `connected:` and `ERROR` lines: the polling stopped
    there) and "break_info" (the same lines, and the `baseline` lines, in file order as (time, "connected", "error" or
    "baseline", number of readings before the line, reads per pass of a `connected:` line or None), for readers that
    need to know which side of a reading a break fell on; a `baseline` line is not a break, only a time at which the
    watch was polling). `utc`: see Clock."""
    clock = Clock(day, utc)
    out: list[Reading] = []
    st = stats if stats is not None else {}
    st.setdefault("unparsed", 0)
    st.setdefault("breaks", [])
    st.setdefault("break_info", [])
    for line in lines:
        line = line.rstrip("\n")
        if not line.strip():
            continue
        t = clock(line)
        m = READING.match(line) if t else None
        if t is None or not m:
            body = CLOCK.sub("", line, count=1) if t else line
            if t is not None and HEADER.match(body):
                if body.startswith("baseline"):  # polling was running then: not a break, but a time the log proves
                    st["break_info"].append((t, "baseline", len(out), None))
                else:
                    st["breaks"].append(t)
                    per_pass = CONNECTED.match(body)
                    st["break_info"].append((t, "connected" if body.startswith("connected") else "error", len(out),
                                             int(per_pass.group(1)) if per_pass else None))
            else:
                st["unparsed"] += 1
            continue
        rest = m.group(2).split("  [", 1)[0].rstrip()
        tr = TRANSITION.match(rest)
        if tr:
            value, kind = tr.group(3), tr.group(1)
        elif " -> " not in rest and rest.split(" ", 1)[0] not in ("CHANGE", "noisy", "baseline-noise", "MUTED"):
            value, kind = rest, "first"
        else:  # an unknown keyword with "->", or a keyword without one: a format this reader does not know
            st["unparsed"] += 1
            continue
        if not VALUE.match(value):  # neither hex nor a failure text the client writes: not a car failure
            st["unparsed"] += 1
            continue
        out.append(Reading(t, m.group(1), value, kind))
    return out


def payload(value: str) -> bytes | None:
    """The bytes of a reading, or None for a failure (NRC, no response, NACK) or anything that is not hex."""
    return _hex_bytes(value) if value and " " not in value else None


CHANGE_LINE = re.compile(r"^(?:\d{4}-\d\d-\d\dT)?(\d\d:\d\d:\d\d)(?:Z|[+-]\d\d:\d\d)? (\S+) CHANGE (.+?) -> (.*?)(?:  \[(.*)\])?$")
HIDDEN_LINE = re.compile(r" (?:MUTED after|noisy|baseline-noise) ")
HMS = re.compile(r"^\d\d:\d\d:\d\d$")


def check_hms(text: str | None, what: str) -> str | None:
    if text is not None and not HMS.match(text):
        raise SystemExit("%s must be HH:MM:SS, got %r" % (what, text))
    return text


def _hex_bytes(text: str) -> bytes | None:
    try:
        return bytes.fromhex(text)
    except ValueError:
        return None


def byte_jitter(old: str, new: str) -> int | None:
    """Size of a change in counts: the smallest of the largest per-byte step and the BE and LE integer steps,
    so one count on one field and a carry (01ff -> 0200) both read as 1. None when the values are not same-length
    hex (a state change such as 'no response'): always significant."""
    a, b = _hex_bytes(old), _hex_bytes(new)
    if a is None or b is None or len(a) != len(b) or not a:
        return None
    return min(max(abs(x - y) for x, y in zip(a, b)),
               abs(int.from_bytes(a, "big") - int.from_bytes(b, "big")),
               abs(int.from_bytes(a, "little") - int.from_bytes(b, "little")))


def changes(lines, since: str | None = None, until: str | None = None, keys: set[str] | None = None,
            significant: int | None = None, stats: dict | None = None) -> list[tuple[str, str, str, str, str]]:
    """(time, key, old, new, decode) for each CHANGE line, filtered by clock time (HH:MM:SS, no date or midnight
    handling), key, and change size (kept only when larger than `significant` counts). `stats`, if given, gets
    counts of lines not shown: hidden (MUTED/noisy/baseline-noise), unparsed (CHANGE-like but malformed) and
    jitter (dropped by `significant`)."""
    out = []
    st = stats if stats is not None else {}
    for k in ("hidden", "unparsed", "jitter"):
        st.setdefault(k, 0)
    for line in lines:
        m = CHANGE_LINE.match(line.rstrip("\n"))
        if not m:
            if HIDDEN_LINE.search(line):
                st["hidden"] += 1
            elif " CHANGE " in line:
                st["unparsed"] += 1
            continue
        t, key, old, new, dec = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5) or ""
        if (since and t < since) or (until and t > until) or (keys and key not in keys):
            continue
        if significant is not None:
            size = byte_jitter(old, new)
            if size is not None and size <= significant:
                st["jitter"] += 1
                continue
        out.append((t, key, old, new, dec))
    return out


# (label, scale, offset): decoded = raw * scale + offset. The usual automotive packings.
TRANSFORMS = [
    ("raw", 1, 0), ("raw*2", 2, 0), ("raw*10", 10, 0), ("raw*100", 100, 0),
    ("raw/2", 0.5, 0), ("raw/10", 0.1, 0), ("raw/100", 0.01, 0),
    ("raw-40", 1, -40), ("raw+40", 1, 40),
    ("raw/2-40", 0.5, -40), ("raw/2+40", 0.5, 40), ("raw*2-40", 2, -40), ("raw*2+40", 2, 40),
    ("raw/10-273.15 (Kelvin*10)", 0.1, -273.15),
]
WIDTHS = (1, 2, 4)


def decodings(data: bytes, target: float, tol: float = 0.5):
    """Every (offset, width, endian, transform label, decoded value) in `data` whose decoded value is within
    tolerance of `target`. The tolerance is half the transform's step, capped at `tol`."""
    for width in WIDTHS:
        for order in ("be",) if width == 1 else ("be", "le"):
            for off in range(len(data) - width + 1):
                raw = int.from_bytes(data[off:off + width], "big" if order == "be" else "little")
                for label, scale, add in TRANSFORMS:
                    val = raw * scale + add
                    if abs(val - target) <= min(abs(scale) / 2, tol) + 1e-9:
                        yield off, width, order, label, val


def _fmt(x: float) -> str:
    return ("%.4f" % x).rstrip("0").rstrip(".")


def findvalue(a: dict, x: float, b: dict | None = None, y: float | None = None, tol: float = 0.5):
    """Positions where a value decodes to x in `a` (and, with `b`, to y in `b` at the same position under the same
    encoding). Returns (key, "u16be raw/10 @2", decoded_a, decoded_b or None) sorted by key then position."""
    out = []
    for key in sorted(a):
        da = _hex_bytes(a[key])
        if not da:
            continue
        hits_a = {(o, w, e, lab): v for o, w, e, lab, v in decodings(da, x, tol)}
        if b is None:
            out += [(key, _where(*h), v, None) for h, v in hits_a.items()]
            continue
        db = _hex_bytes(b.get(key, ""))
        if not db or y is None:
            continue
        hits_b = {(o, w, e, lab): v for o, w, e, lab, v in decodings(db, y, tol)}
        out += [(key, _where(*h), v, hits_b[h]) for h, v in hits_a.items() if h in hits_b]
    return out


def _where(off: int, width: int, order: str, label: str) -> str:
    return "u%d%s %s @%d" % (width * 8, "" if width == 1 else order, label, off)


def fmt_hit(hit) -> str:
    key, where, va, vb = hit
    vals = _fmt(va) if vb is None else "%s -> %s" % (_fmt(va), _fmt(vb))
    return "%s  %s  %s" % (key, where, vals)


# -- timein: seconds each value was current, from change-only logs ------------
UNKNOWN = "unknown"   # the state of a DID after a failed read, until its next good line
SHOW_BYTES = 8        # longer raw values are grouped by length, not printed (and cannot be put into bands)
MAX_HOLD = 600.0      # a single stretch in one state longer than this many seconds is flagged (still counted)


def raw_label(payload: bytes) -> str:
    """A reply as a state: its hex, or its length when it is longer than SHOW_BYTES."""
    return payload.hex() if len(payload) <= SHOW_BYTES else "(%d bytes)" % len(payload)


class BandError(ValueError):
    """A reply that cannot be put into bands."""


class Bands:
    """Numeric states: `number(payload)` put into the ranges cut at `edges` (a value on an edge is in the range
    above it). Edges 0.001, 10, 80 give "<0.001", "0.001 to <10", "10 to <80" and ">=80". A reply longer than
    SHOW_BYTES is refused (ValueError): it is not one number."""

    def __init__(self, edges: list[float], number, name: str = "value"):
        if not edges or any(not math.isfinite(e) for e in edges) or sorted(set(edges)) != list(edges):
            raise ValueError("band edges must be rising finite numbers")
        self.edges, self.number, self.name = list(edges), number, name
        g = "%.15g"  # enough digits that distinct edges give distinct labels (%g keeps six)
        self.labels = (["<" + g % edges[0]] + [(g + " to <" + g) % (lo, hi) for lo, hi in zip(edges, edges[1:])]
                       + [">=" + g % edges[-1]])
        if len({g % e for e in edges}) != len(edges):
            raise ValueError("band edges too close together to tell apart")

    def __call__(self, payload: bytes) -> str:
        if len(payload) > SHOW_BYTES:
            raise BandError("%s: a reply of %d bytes cannot be put into bands (at most %d)" % (
                self.name, len(payload), SHOW_BYTES))
        x = self.number(payload)
        return self.labels[sum(1 for e in self.edges if x >= e)]


def label_order(labeller, label: str) -> tuple:
    """Sort key for a state: bands in range order, raw values as text, unknown last."""
    if label == UNKNOWN:
        return (2, 0, "")
    if isinstance(labeller, Bands):
        return (0, labeller.labels.index(label), "")
    return (1, 0, label)


def clock_events(rs: list[Reading], break_info, keys) -> tuple[list[tuple], datetime.datetime | None, datetime.datetime | None]:
    """One log as (time, kind, key, value) in file order, with the times of its first and last line. Kinds: "read"
    (a line of one of `keys`), "stop" (polling stopped), "start" (polling resumed in the same watch, which keeps
    its last values and logs any that changed on its first pass) and "restart" (a new watch appended to the same
    file: it logs every DID again, so the old values end at the last line before it), and "tick" (a line that
    changes no state of `keys`: another DID or a `baseline` line; it moves the clock, so a line stamped earlier
    than it counts as a backward step, and it proves the watch was polling then).
    An ERROR line stops the clock; the next `connected:` line starts it, as a resume when the watch went on and as a
    restart when a new watch began after the error: one with another number of reads per pass, or one that logs
    a first-pass line (before the next break) for a DID the current watch already logged, or any first-pass line
    once the current watch has logged as many DIDs as it reads per pass; a resumed watch does neither. A new watch
    that fails before logging anything looks like a resume until its next connected: line. A `connected:` line with no ERROR
    before it is a restart: the clock stops at the last line before it, since nothing says how long the earlier
    watch kept polling after that."""
    out: list[tuple] = []
    first: datetime.datetime | None = None
    last: datetime.datetime | None = None
    stopped = False
    pending = sorted(break_info, key=lambda b: b[2])
    j = 0

    seen: set[str] = set()  # every DID the current watch has logged, the keys or not
    per_pass: int | None = None  # reads per pass of the current watch

    def segment_end(k: int) -> int:
        """Readings before the next break after pending[k] (baseline lines are not breaks)."""
        return next((b[2] for b in pending[k + 1:] if b[1] != "baseline"), len(rs))

    def take(t, kind, i, reads, end):
        nonlocal stopped, first, last, per_pass
        if kind == "baseline":  # polling went on until here
            out.append((t, "tick", None, None))
        elif kind == "error":
            out.append((t, "stop", None, None))
            stopped = True
        elif stopped:
            segment = rs[i:end]
            new_watch = ((reads is not None and per_pass is not None and reads != per_pass)
                         or any(r.kind == "first" and r.key in seen for r in segment)
                         # the first pass was complete, so a resume has no first-pass line left to write
                         or (per_pass is not None and len(seen) >= per_pass and any(r.kind == "first" for r in segment)))
            out.append((t, "restart" if new_watch else "start", None, None))
            stopped = False
            if new_watch:
                seen.clear()
                per_pass = reads
        elif last is not None:
            out.append((last, "stop", None, None))
            out.append((t, "restart", None, None))
            seen.clear()
            per_pass = reads
        else:  # the first connected: line of the file
            per_pass = reads
        first = t if first is None else first
        last = t if last is None else max(last, t)

    for i, r in enumerate(rs):
        while j < len(pending) and pending[j][2] <= i:
            take(pending[j][0], pending[j][1], i, pending[j][3], segment_end(j))
            j += 1
        out.append((r.t, "read", r.key, r.value) if r.key in keys else (r.t, "tick", None, None))
        seen.add(r.key)
        first = r.t if first is None else first
        last = r.t if last is None else max(last, r.t)
    for k in range(j, len(pending)):
        take(pending[k][0], pending[k][1], len(rs), pending[k][3], len(rs))
    return out, first, last


def timein(logs, keys: list[str], labellers: dict, max_hold: float = MAX_HOLD) -> dict:
    """Seconds each combination of states of `keys` was current, over `logs` ((day, readings, break_info) each).

    A watch logs a DID only when its value changes, with whole-second stamps, so a value is current from its line
    until the DID's next line, the next stop of polling, or the last line of the log (time after the last line is
    not counted: nothing says how long the watch ran on). Within a log the clock runs only once every key has a
    line. A failed read makes that key UNKNOWN until its next good line; that time is counted under UNKNOWN, never
    under the old value. Time while polling was stopped is counted nowhere. Stretches of 0 s (two changes in the
    same second) are not counted as intervals; the later line in the file sets the state.

    Returns {"buckets": {states: {"seconds", "intervals", "days", "long_intervals", "long_seconds"}}, "logs": used,
    "skipped": {key: logs lacking it, counted under the first missing key}, "uncounted": seconds of the used logs
    in no bucket ("gaps": polling stopped; "before_first": before every key had a line; "after_restart": after a
    new watch started in the file, until every key had a line again), "backward_steps": lines or break events stamped earlier
    than the latest time seen (counted as 0 s), "long": stretches in one state longer than `max_hold` seconds (still
    counted: a laptop that slept with no ERROR line credits the whole sleep to the last state)}.
    `labellers[key]` turns a payload into its state."""
    buckets: dict[tuple, dict] = {}
    skipped: dict[str, int] = {}
    uncounted = {"gaps": 0.0, "before_first": 0.0, "after_restart": 0.0}
    long = {"intervals": 0, "seconds": 0.0, "max_hold": max_hold}
    used = backward = 0
    want = set(keys)

    def credit(day, bucket, secs):
        if bucket is not None and secs > 0:
            b = buckets.setdefault(bucket, {"seconds": 0.0, "intervals": 0, "days": set(),
                                            "long_intervals": 0, "long_seconds": 0.0})
            b["seconds"] += secs
            b["intervals"] += 1
            b["days"].add(day)
            if secs > max_hold:
                b["long_intervals"] += 1
                b["long_seconds"] += secs
                long["intervals"] += 1
                long["seconds"] += secs

    for day, rs, break_info in logs:
        seen = {r.key for r in rs if r.key in want}
        missing = [k for k in keys if k not in seen]
        if missing:
            skipped[missing[0]] = skipped.get(missing[0], 0) + 1
            continue
        used += 1
        events, prev, end = clock_events(rs, break_info, want)
        state: dict[str, str] = {}
        on, restarted = True, False
        bucket = None
        secs = 0.0
        for t, kind, key, value in events + [(end, "end", None, None)]:
            dt = (t - prev).total_seconds()
            if dt < 0:  # a line stamped earlier than one before it: 0 s, and the clock stays at the latest time seen
                backward += 1
                dt = 0.0
            else:
                prev = t
            if bucket is not None:
                secs += dt
            else:
                uncounted["gaps" if not on else "after_restart" if restarted else "before_first"] += dt
            if kind == "read":
                p = payload(value)
                state[key] = UNKNOWN if not p else labellers[key](p)
            elif kind in ("stop", "end"):
                on = False
            elif kind == "tick":
                pass
            else:
                on = True
                if kind == "restart":
                    state.clear()
                    restarted = True
            new = tuple(state[k] for k in keys) if on and len(state) == len(keys) else None
            if new != bucket:
                credit(day, bucket, secs)
                bucket, secs = new, 0.0
    return {"buckets": buckets, "logs": used, "skipped": skipped, "uncounted": uncounted,
            "backward_steps": backward, "long": long}


# -- stepsize: value resolution of one DID ------------------------------------
def stepsize(values: dict[str, int], word, number, floor: float | None = None, skip=frozenset(), show: int = 5) -> dict:
    """Resolution fingerprint of one DID from its logged values ({value text: lines}).

    `word(payload)` gives the bytes to decode (None when the reply is too short: skipped, never decoded) and
    `number(bytes)` their value. Failed reads are skipped, never counted as 0. A word whose hex is in `skip` (a
    "not available" sentinel) is skipped before any decoding. Words of more than one length are not one quantity:
    they are reported by length (`word_lengths`, `mixed`) and nothing is decoded. `step` is the greatest common
    divisor of the distinct values' differences from the smallest (None with fewer than two distinct values:
    `step_note` says why). `below_floor` counts the non-zero values whose magnitude is below `floor`."""
    counts: dict[float, int] = {}
    skipped = {"failed": 0, "short": 0, "sentinel": 0}
    lengths: dict[int, int] = {}
    words = []
    seen: set[str] = set()
    for text, n in values.items():
        p = payload(text)
        w = word(p) if p else None
        if not p:
            skipped["failed"] += n
        elif w is None:
            skipped["short"] += n
        elif w.hex() in skip:  # before the length check: a sentinel of another length does not make the rest mixed
            skipped["sentinel"] += n
            seen.add(w.hex())
        else:
            lengths[len(w)] = lengths.get(len(w), 0) + n
            words.append((w, n))
    mixed = len(lengths) > 1
    for w, n in ([] if mixed else words):
        v = number(w)
        counts[v] = counts.get(v, 0) + n
    res: dict = {"lines": sum(counts.values()), "skipped": skipped, "distinct": len(counts),
                 "zero_lines": counts.get(0, 0), "step": None, "step_note": None, "below_floor": None,
                 "word_lengths": dict(sorted(lengths.items())), "mixed": mixed,
                 "sentinels_seen": sorted(seen)}
    nonzero = sorted({abs(v) for v in counts if v})
    res["smallest_nonzero"] = nonzero[:show]
    if mixed:
        res["step_note"] = "replies of mixed lengths"
    elif len(counts) < 2:
        res["step_note"] = ("no values" if not counts else "zeros only" if 0 in counts else "one value only")
    else:
        lo = min(counts)
        diffs = [v - lo for v in counts if v != lo]
        if all(isinstance(d, int) or float(d).is_integer() for d in diffs):
            res["step"] = math.gcd(*(int(d) for d in diffs))
        else:
            res["step_note"] = "values are not whole numbers"
    if floor is not None and not mixed:
        low = sorted(v for v in counts if v and abs(v) < floor)
        res["below_floor"] = {"floor": floor, "lines": sum(counts[v] for v in low), "values": low}
    return res
