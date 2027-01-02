"""Offline analysis helpers behind `p4 flips`, `p4 changes`, `p4 findvalue`, `p4 timein`, `p4 stepsize` and `p4 events`.

Pure functions over snapshot dicts ({"MOD:DID": hex}) and watch-log lines; cli.py does the file lookup and printing.
Nothing here touches the car."""
import bisect
import datetime
import math
import re
from statistics import median_low
from typing import NamedTuple

from . import privacy
from .client import DRAIN_LIMIT_S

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
# Lines start with an ISO timestamp and offset, with milliseconds since 2026-12-27 ("2026-12-27T10:11:12.345+00:00");
# the oldest logs (and hand-written test logs) with HH:MM:SS. Every reader takes all three and, unless it asks for
# the exact time (Clock's `exact`), drops the fraction: that is the stamp a whole-second log would carry, so the same
# recording reads the same in either form.
CLOCK = re.compile(r"^(?:(\d{4}-\d\d-\d\d)T)?(\d\d):(\d\d):(\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)? ")
READING = re.compile(r"^(?:\d{4}-\d\d-\d\dT)?\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)? ([0-9A-F]{4}:[0-9A-F]{4}) (.*)$")
# The watch writes "KEY CHANGE|noisy|baseline-noise|MUTED after old -> new" for a change, "KEY value" on the first pass.
# Values can hold one space ("NRC 22", "no response", "NACK 06"); a decode follows after two spaces.
TRANSITION = re.compile(r"^(CHANGE|noisy|baseline-noise|MUTED after) (.+?) -> (.+?)(?: \(changing more than .*\))?$")
# The line a watch writes after each finished pass (cli.WatchLog.done), after its stamp.
# A watch with --multi adds the requests the pass took (since 2026-12-28).
PASS = re.compile(r"^pass (\d+): (\d+(?:\.\d+)?)s, (\d+) answered, (\d+) failed(?:, (\d+) requests)?$")


# What a watch with --multi writes, in the log only, when it changes how it reads a module (cli.MultiReads), after
# its stamp: `multi: 1601: no answer to 2 DIDs in one request (E37B,2B15); one at a time from now on`. No reading and
# no break: every reader leaves it out, as it does a pass line.
# A watch with --timeout over 1 also notes an answer that took longer than a second: `slow: 1301:EE12: answer after 1.402s`.
NOTE = re.compile(r"^(?:multi|slow): ")


def is_note(line: str) -> bool:
    """True for a `multi:` or `slow:` note of a watch."""
    m = CLOCK.match(line)
    return m is not None and NOTE.match(line[m.end():]) is not None


def is_pass(line: str) -> bool:
    """True for a pass line. It records no value and no break: the readers of values skip it, and the ones that
    time a log by its lines leave it out, so a log reads the same with or without its pass lines."""
    m = CLOCK.match(line)
    return m is not None and PASS.match(line[m.end():].rstrip("\n")) is not None


class Clock:
    """Turns a watch log's line stamps into naive local datetimes. Old logs carry only the clock time, so the date
    comes from the run directory and rolls over when the clock goes backwards by more than 12 h; new lines carry
    their own date and need no guess. Stamps are wall-clock times as written (what marks and the session log are
    compared with); with `utc`, a stamp that carries a UTC offset is turned into naive UTC instead, so durations
    stay true across a clock change (wall time jumps or repeats an hour there). Times are whole seconds, the
    fraction of a millisecond stamp dropped; with `exact` it is kept."""

    def __init__(self, day: datetime.date, utc: bool = False, exact: bool = False):
        self.day, self.utc, self.exact = day, utc, exact
        self.prev: datetime.datetime | None = None

    def __call__(self, line: str) -> datetime.datetime | None:
        m = CLOCK.match(line)
        if not m:
            return None
        try:  # a stamp that is no real time (hour 25, offset +99:00): the line is not understood
            clock = datetime.time(int(m.group(2)), int(m.group(3)), int(m.group(4)),
                                  int(m.group(5)[:6].ljust(6, "0")) if self.exact and m.group(5) else 0)
            date = datetime.date.fromisoformat(m.group(1)) if m.group(1) else None
            tz = (None if not (self.utc and date and m.group(6)) else datetime.timezone.utc if m.group(6) == "Z"
                  else datetime.datetime.strptime(m.group(6), "%z").tzinfo)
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


class Pass(NamedTuple):
    """A pass line: every DID of the watch was read once more, ending at `t`."""
    t: datetime.datetime
    number: int     # counted from 1 in each watch; a new watch appended to the same file starts again at 1
    seconds: float  # from the first read sent to the last answered or given up: the pause between passes is not in it
    answered: int   # reads that gave a value
    failed: int     # reads refused or not answered; each is also a reading line when it is the DID's first failure
    before: int     # reading lines of the log before this line. This pass's are those since the previous pass line,
    #                 or since a `connected:` line if one came later: lines before that are of a pass that was cut
    requests: int | None = None  # requests the pass took, from a watch with --multi; None: one per read


HEADER = re.compile(r"^(connected: |baseline|ERROR )")
CONNECTED = re.compile(r"^connected: (\d+) reads per pass")
# A watch with --gap or --timeout says so there: `connected: 96 reads per pass, gap 0.05s, timeout 3s -> LOG`.
PACED = re.compile(r"^connected: \d+ reads per pass, gap ([\d.]+(?:e-\d+)?)s, timeout ([\d.]+)s ")
USUAL_READ_S = 0.05  # one read at the rate sources.READS_PER_S
# A logged value: hex bytes, or one of the failure texts client.Result writes ("NRC 22", "NACK 06", "no response").
VALUE = re.compile(r"^(?:(?:[0-9a-fA-F]{2})+|(?:NRC|NACK) [0-9a-fA-F]{2}|no response)$")


STALL_S = 60   # the shortest silence that counts as a stall (32,000 real pass intervals on 2026-12-31 were all under 2 s)


def _stalls(seen: list[tuple], passes: dict[int, list], took: dict[int, list[float]], st: dict) -> None:
    """Add the silent stalls of the watches with pass lines to st's breaks and break_info. Such a watch writes a line
    at least once per pass, so much longer without one means it was not polling (a suspended or hung laptop). `seen`:
    every line as (time, keyword, readings before it, place in break_info, connection). The limit is three times the
    connection's usual pass interval (a watch with --interval pauses that long), STALL_S at least. A connection with
    fewer than two pass lines, and a log without them, cannot be judged: there a quiet stretch may be a parked car.
    A silence inside one pass whose own seconds (took; they stand still while the laptop sleeps) account for it is none: every
    read of a module that no longer answers waits for its time-out, and only the first miss writes a line."""
    limit = {c: max(STALL_S, 3 * median_low([(y - x).total_seconds() for x, y in zip(t, t[1:])]))
             for c, t in passes.items() if len(t) > 1}
    began: dict[int, datetime.datetime] = {}
    for t, _, _, _, conn in seen:
        began.setdefault(conn, t)
    # seconds from one pass line to the next that the pass itself did not take: the pause of --interval, or a sleep
    idle = {c: [(y - x).total_seconds() - s for x, y, s in zip([began[c], *ends], ends, took[c])] for c, ends in passes.items()}
    found = []
    for (t, kind, _, _, conn), (t2, kind2, before, place, _) in zip(seen, seen[1:]):
        if kind == "error" or conn not in limit or (t2 - t).total_seconds() <= limit[conn]:
            continue
        i = bisect.bisect_left(passes[conn], t2)
        slack = median_low(idle[conn]) + 2
        if i < len(passes[conn]) and passes[conn][i] - datetime.timedelta(seconds=took[conn][i] + slack) <= t and idle[conn][i] <= slack:
            continue
        add = [(t, "stall", before, None)]
        if kind2 not in ("error", "connected"):  # those say themselves what happened next
            add.append((t2, "resume", before, None))
        found.append((place, add))
        st["breaks"].append(t + datetime.timedelta(microseconds=1))  # after a reading stamped the same second
    for place, add in reversed(found):
        st["break_info"][place:place] = add
    st["breaks"].sort()


def readings(lines, day: datetime.date, stats: dict | None = None, utc: bool = False,
             exact: bool = False) -> list[Reading]:
    """Every reading line of one watch log in file order: first-pass values and CHANGE, noisy, baseline-noise and
    MUTED lines (each carries the value read), failures included. `connected:`, `baseline`, `ERROR` and pass lines
    are skipped, and so are the notes of a watch (NOTE). A watch logs a DID only when its value differs from the previous pass, so between two of its lines
    the DID was read on every pass with the earlier value.
    `stats`, if given, gets "unparsed" (lines that are neither a reading nor a known header, so a format change
    cannot pass unnoticed; also reading lines whose value is neither hex nor a failure text the client writes, and
    lines with an unknown keyword before "->"), "breaks" (times of `connected:` and `ERROR` lines: the polling stopped
    there) and "break_info" (the same lines, and the `baseline` lines, in file order as (time, "connected", "error" or
    "baseline", number of readings before the line, reads per pass of a `connected:` line or None), for readers that
    need to know which side of a reading a break fell on; a `baseline` line is not a break, only a time at which the
    watch was polling; a silent stall (see _stalls) is in "breaks" too, and in "break_info" as "stall" at the last
    line before it and "resume" at the first after it) and "passes" (a Pass per pass line; logs from before 2026-12-27 have none. They are in no
    other list, so everything else reads the same with or without them) and "paced" (only for a watch with --gap or
    --timeout, whose passes do not go at the gateway's usual rate: time of its `connected:` line -> its longest
    pass in seconds, from its pass lines: a missed read makes its own pass longer. The one it was stopped in counts for as long as it ran). `utc`, `exact`: see Clock; without `exact`
    every time is a whole second."""
    clock = Clock(day, utc, exact)
    out: list[Reading] = []
    seen: list[tuple] = []
    passes: dict[int, list] = {}
    took: dict[int, list[float]] = {}
    quiet: dict[int, float] = {}
    paced: dict[int, tuple[datetime.datetime, float]] = {}  # connection -> its `connected:` line, and a pass by the gap alone
    conn = 0
    st = stats if stats is not None else {}
    st.setdefault("unparsed", 0)
    st.setdefault("breaks", [])
    st.setdefault("break_info", [])
    st.setdefault("passes", [])
    for line in lines:
        line = line.rstrip("\n")
        if not line.strip():
            continue
        t = clock(line)
        m = READING.match(line) if t else None
        if t is None or not m:
            body = CLOCK.sub("", line, count=1) if t else line
            done = PASS.match(body)
            if t is not None and (done or NOTE.match(body) or HEADER.match(body)):
                conn += body.startswith("connected")
                word = "pass" if done else body.split(" ", 1)[0].rstrip(":").lower()
                seen.append((t, word, len(out), len(st["break_info"]), conn))
            if t is not None and done:
                passes.setdefault(conn, []).append(t)
                took.setdefault(conn, []).append(float(done.group(2)))
                st["passes"].append(Pass(t, int(done.group(1)), float(done.group(2)), int(done.group(3)),
                                         int(done.group(4)), len(out), int(done.group(5)) if done.group(5) else None))
            elif t is not None and NOTE.match(body):
                pass
            elif t is not None and HEADER.match(body):
                if body.startswith("baseline"):  # polling was running then: not a break, but a time the log proves
                    st["break_info"].append((t, "baseline", len(out), None))
                else:
                    st["breaks"].append(t)
                    per_pass, slow = CONNECTED.match(body), PACED.match(body)
                    if per_pass and slow:
                        paced[conn] = (t, int(per_pass.group(1)) * (float(slow.group(1)) + USUAL_READ_S))
                        quiet[conn] = max(STALL_S, int(per_pass.group(1)) * (float(slow.group(1)) + float(slow.group(2)) + 2))     # 2: the client's own pause after a miss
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
        seen.append((t, "read", len(out), len(st["break_info"]), conn))
        out.append(Reading(t, m.group(1), privacy.screen_partly(m.group(1), value), kind))
    _stalls(seen, passes, took, st)
    end = {c: passes[c][-1] if c in passes else t for c, (t, _) in paced.items()}   # where the pass it was stopped in was last seen reading
    slept = set()       # quiet: the longest a pass can go without a line, every read of it missed
    for line_t, _, _, _, c in seen:       # a laptop that slept in the middle of a pass was not reading: nothing after such a silence counts
        if c in end and c not in slept and line_t > end[c]:
            if (line_t - end[c]).total_seconds() > quiet[c]:
                slept.add(c)
            else:
                end[c] = line_t
    st["paced"] = {t: max(*took[c], (end[c] - passes[c][-1]).total_seconds()) if c in took else max(by_gap, (end[c] - t).total_seconds())
                   for c, (t, by_gap) in paced.items()}
    return out


def payload(value: str) -> bytes | None:
    """The bytes of a reading, or None for a failure (NRC, no response, NACK) or anything that is not hex."""
    return _hex_bytes(value) if value and " " not in value else None


CHANGE_LINE = re.compile(r"^(?:\d{4}-\d\d-\d\dT)?(\d\d:\d\d:\d\d)(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)? (\S+) CHANGE (.+?) -> (.*?)(?:  \[(.*)\])?$")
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
        m = CHANGE_LINE.match(privacy.screen_line(line).rstrip("\n"))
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
    file: it logs every DID again, so the old values end at the last line before it; its value is the number of
    readings before it), and "tick" (a line that
    changes no state of `keys`: another DID or a `baseline` line; it moves the clock, so a line stamped earlier
    than it counts as a backward step, and it proves the watch was polling then).
    A silent stall stops the clock at the last line before it and starts it again at the first after it.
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
        return next((b[2] for b in pending[k + 1:] if b[1] in ("connected", "error")), len(rs))

    def take(t, kind, i, reads, end):
        nonlocal stopped, first, last, per_pass
        if kind == "baseline":  # polling went on until here
            out.append((t, "tick", None, None))
        elif kind == "stall":
            out.append((t, "stop", None, None))
        elif kind == "resume":
            out.append((t, "start", None, None))
        elif kind == "error":
            out.append((t, "stop", None, None))
            stopped = True
        elif stopped:
            segment = rs[i:end]
            new_watch = ((reads is not None and per_pass is not None and reads != per_pass)
                         or any(r.kind == "first" and r.key in seen for r in segment)
                         # the first pass was complete, so a resume has no first-pass line left to write
                         or (per_pass is not None and len(seen) >= per_pass and any(r.kind == "first" for r in segment)))
            out.append((t, "restart", None, i) if new_watch else (t, "start", None, None))
            stopped = False
            if new_watch:
                seen.clear()
                per_pass = reads
        elif last is not None:
            out.append((last, "stop", None, None))
            out.append((t, "restart", None, i))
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

    A watch logs a DID only when its value changes, and times are read to the whole second, so a value is current from its line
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


# -- events: one DID's changes on every module, grouped into car-wide events ---
class Change(NamedTuple):
    t: datetime.datetime  # naive UTC from a stamp with an offset; a bare HH:MM:SS stamp is wall-clock time taken as
    #                       UTC (right while the UK is on GMT, 2026-10-25 to 2027-03-28)
    module: str           # "1A01"
    old: str
    new: str
    log: str              # "<day>/<file>"
    bare: bool = False    # the stamp had no date or offset
    # Set when the time is not exact: the value changed somewhere between `since` and `t`. `why` says how:
    # "gap" (a no response/NACK gap), "break" (in the first pass after polling stopped and restarted), "runs"
    # (between two watch runs appended to one log) or "logs" (between two separate watch logs).
    since: datetime.datetime | None = None
    why: str = ""
    n: int = 0            # which repeat of the same (module, t, old, new) line in its log: 0, 1, ...


GAP_VALUES = ("no response", "NACK")  # the gateway did not answer: a gap in the data, not a value
# Lines that are counted, never listed. A "MUTED after" line is not one: cmd_watch writes it in place of the CHANGE
# line of the change that muted the key, so it is that change; the key's later changes are its noisy lines.
HIDDEN_KINDS = ("noisy", "baseline-noise")
# Worst case for one read in a watch pass: a module that does not answer takes the client's default read timeout
# (client.DoIP.read_did, 1 s), and the client then swallows late answers for up to client.DRAIN_LIMIT_S before the
# next read is sent.
READ_TIMEOUT_S = 1.0
READ_WORST_S = READ_TIMEOUT_S + DRAIN_LIMIT_S


def first_pass_secs(reads_per_pass: int | None) -> float:
    """How long one pass of a watch can take at worst: every read timing out and draining (READ_WORST_S), plus 2 s.
    Used for window starts, where too wide is safe; did_changes ends a first pass earlier when a key logs its second
    line. Known limits: a module that sends response-pending replies (client.MAX_PENDING of them, 5 s each) can take
    longer, and a watch's --interval and --keepalive are not in the log, so with a non-zero interval passes are
    longer and windows start late (the unattended runner uses 0)."""
    return (reads_per_pass or 0) * READ_WORST_S + 2


def pass_reads(body: str) -> int | None:
    """What first_pass_secs takes for a `connected:` line: its reads per pass, and for a watch with --gap or --timeout
    the number of ordinary reads that take as long at worst (each of its own: the gap, the timeout and the drain)."""
    m, paced = CONNECTED.match(body), PACED.match(body)
    if m is None:
        return None
    n = int(m.group(1))
    return math.ceil(n * (float(paced.group(1)) + float(paced.group(2)) + DRAIN_LIMIT_S) / READ_WORST_S) if paced else n


def event_stats(stats: dict | None = None) -> dict:
    """What did_changes found besides the changes it returns, as sets of lines so the same line in two logs (two
    watches, or a copy pulled from the in-car laptop) counts once; created empty when missing."""
    st = stats if stats is not None else {}
    st.setdefault("logs_read", 0)          # logs with a reading line on a kept day
    st.setdefault("gap_lines", set())      # (module, time, old, new) of CHANGE lines into or out of a gateway gap
    st.setdefault("unparsed", set())       # lines of the DID that could not be read
    st.setdefault("read", 0)               # lines of the DID that were understood, of any kind
    st.setdefault("hidden", {k: set() for k in HIDDEN_KINDS})        # (module, time, old, new) per kind
    st.setdefault("hidden_where", {k: set() for k in HIDDEN_KINDS})  # (module, log) with lines of that kind
    st.setdefault("muted_where", set())    # (module, log) of MUTED lines: later changes are its noisy lines
    st.setdefault("baseline_ok", set())    # (module, log) of baseline-noise lines into a value (the key goes noisy)
    st.setdefault("modules_seen", set())
    st.setdefault("cover", [])             # exact changes on days not kept: evidence for drop_covered only
    st.setdefault("spans", [])             # LogSpan per module and watch run, for between_logs
    return st


class LogSpan(NamedTuple):
    """One module's readings of the DID in one watch run (a run: from a new watch's first-pass lines on), as
    between_logs needs them."""
    module: str
    log: str
    first_t: datetime.datetime                  # the module's first line of the DID in the run
    end_t: datetime.datetime                    # its last line of the DID in the run
    entry_t: datetime.datetime | None           # the first line that gave a value (not a gap)
    entry: str | None                           # that value
    end: str | None                             # the value at the end of the run (not a gap)
    end_gap_from: datetime.datetime | None      # when the run ended in a gap: the window start of that gap
    bare: bool
    run_end: datetime.datetime | None = None    # when the run stopped polling (ERROR line, else last reading)
    reads_per_pass: int | None = None           # of the run's connection then
    seq: int = 0                                # the connection it started in: file order within its log
    lines: int = 0                              # its lines of the DID (a part copy cut short has fewer)


def _module_of(line: str, did: str) -> str | None:
    m = re.search(r"(?<![0-9A-Fa-f])([0-9A-F]{4}):%s " % did, line)
    return m.group(1) if m else None


def did_changes(lines, day: datetime.date, did: str, log: str, stats: dict | None = None,
                modules: set[str] | None = None, keep_days: set[datetime.date] | None = None) -> list[Change]:
    """Every change of `did` (four hex digits, upper case) on any module (or only `modules`) in one watch log, in
    file order. Every line moves the clock (Clock with `utc`), so old HH:MM:SS logs roll over at midnight. With
    `keep_days`, only lines whose UTC date is one of them are returned or counted (the rest still set the state);
    a line with no readable time is counted only when the log's own day is one of them.

    Exact changes are CHANGE lines, and MUTED lines (cmd_watch writes one in place of the CHANGE line of the change
    that mutes the key). Some changes have no exact time and are returned with `since` and `why`:
    - "gap": a module's value after a no response/NACK gap differs from its value before it, within one watch run
      (the watch keeps its last values through a reconnect, so through `ERROR` and `connected:` lines).
    - "break": a CHANGE in the first pass after a reconnect (first_pass_secs of the `connected:` line) of a module
      whose previous line came before it: the change fell while polling was stopped.
    `since` is a lower bound on the DID's last good read before the gap or the break: the later of the module's own
    last line of the DID and the gap line (or the stop of polling: the ERROR line, else the last reading line)
    less first_pass_secs. Known limit: response-pending replies can stretch a pass past that bound.
    Changes between watch runs (a new watch's first-pass lines, in this log or another) are between_logs' work:
    stats["spans"] gets a LogSpan per module and run, and each run starts with no value. A run lasts through its
    reconnects until the next run starts, and its end is when the last of its connections that read anything stopped.
    The same (module, time, old, new) line repeated in one log is numbered (Change.n, the last item of the stats
    tuples), so repeats are kept while copies of a log still match.
    Lines into or out of a gap are counted in stats["gap_lines"]; NRC replies are values. noisy and baseline-noise
    lines of the DID update the values but are never returned: they are counted per kind in stats["hidden"] and
    where in stats["hidden_where"]. Lines of the DID that cannot be read are counted in stats["unparsed"] (with
    `modules`, only those whose module can be read and is one of them), the others in stats["read"];
    stats["modules_seen"] gets every module with a line that could be read. See event_stats."""
    clock = Clock(day, utc=True)
    needle = ":%s " % did
    st = event_stats(stats)
    last: dict[str, str] = {}                        # module -> last value that was not a gap, this run
    gap_from: dict[str, datetime.datetime] = {}      # module -> window start of its current gap
    did_last: dict[str, datetime.datetime] = {}      # module -> its latest line of the DID
    seen_at: dict[str, int] = {}                     # module -> number of `connected:` lines before its latest line
    span: dict[str, dict] = {}                       # module -> LogSpan fields of its current watch run
    conns = 0                                        # `connected:` lines so far
    per_pass: int | None = None                      # reads per pass of the current connection
    pass_end: datetime.datetime | None = None        # end of the first pass after the latest `connected:` line
    stop: datetime.datetime | None = None            # when polling stopped before the latest `connected:` line
    stop_per_pass: int | None = None                 # reads per pass of the connection that stopped then
    err: datetime.datetime | None = None             # the first ERROR line since the last reading
    last_t: datetime.datetime | None = None          # the latest reading line of any DID
    read_since_conn = True                           # a reading line since the latest `connected:` line
    pass_keys: set[str] = set()                      # keys with a line since the latest `connected:` line
    pass_over = False                                # a key logged its second line since then: the first pass is over
    conn_end: dict[int, datetime.datetime] = {}      # connection -> when it stopped polling (ERROR, else last reading)
    conn_pp: dict[int, int | None] = {}              # connection -> its reads per pass
    conn_full: dict[int, bool] = {}                  # connection -> its first pass ended (every key was read)
    conn_read: set[int] = set()                      # connections with a reading line
    run_starts: set[int] = set()                     # connections in which a new watch run logged first-pass lines
    occ: dict[tuple, int] = {}                       # (module, t, old, new) -> lines of it so far in this log
    kept_any = False
    out: list[Change] = []

    def bound(mod: str, at: datetime.datetime, reads: int | None) -> datetime.datetime:
        """The later of the DID's last line on the module and `at` less one pass: both precede its last good read.
        The module's own line counts even when it is after `at` (a connection that read it but whose stop was not
        taken), as it is always before the change being placed."""
        lo = at - datetime.timedelta(seconds=first_pass_secs(reads))
        own = did_last.get(mod)
        return max(lo, own) if own is not None else lo

    def full_now() -> bool:
        """The current connection's first pass ended: a key's second line, or the worst-case bound passed."""
        ended = err or last_t
        return pass_over or (pass_end is not None and ended is not None and ended >= pass_end)

    def close(mod: str) -> None:
        """End the module's span. Its run was read, unchanged where it logged nothing, through every connection up
        to the next run's start, so the run stopped polling when the last of those that read every key (its first
        pass ended) did; a connection that did not may not have reached the DID and keeps the earlier stop."""
        sp = span.pop(mod)
        nxt = min((k for k in run_starts if k > sp["conns"]), default=None)
        k = conns if nxt is None else nxt - 1
        conn_full[conns] = full_now()
        # Silent connections just before the next run may be the new watch stalling in its first read: not ours.
        while nxt is not None and k > sp["conns"] and k not in conn_read:
            k -= 1
        while k > sp["conns"] and (k not in conn_end or not conn_full.get(k)):  # it may not have reached the DID
            k -= 1
        st["spans"].append(LogSpan(mod, log, sp["first_t"], sp["end_t"], sp["entry_t"], sp["entry"], last.pop(mod, None),
                                   gap_from.pop(mod, None), sp["bare"], conn_end.get(k), conn_pp.get(k), sp["conns"],
                                   sp.get("lines", 0)))

    for raw in map(privacy.screen_line, lines):
        line = raw.rstrip("\n")
        t = clock(line)
        body = CLOCK.sub("", line, count=1) if t is not None and (needle in line or " ERROR " in line
                                                                   or "connected: " in line) else ""
        if t is not None and body.startswith("ERROR "):
            # A connection with no reading line (the watch logs only changes) still polled every key if it lasted
            # past its first pass.
            if err is None and (read_since_conn or pass_over or (pass_end is not None and t >= pass_end)):
                conn_end[conns] = t
            err = err or t
            continue
        if t is not None and body.startswith("connected: "):
            # Polling stopped when this connection did only if it read every key (its first pass ended: a key's
            # second line, or the worst-case bound passed); otherwise the DID may not have been read in it, and the
            # earlier stop is kept. A reconnect before any reading keeps it too.
            full = conn_full[conns] = full_now()
            if stop is None or full:
                stop, stop_per_pass = err or last_t or t, per_pass
            per_pass = pass_reads(body)
            conn_pp[conns + 1] = per_pass
            pass_end = t + datetime.timedelta(seconds=first_pass_secs(per_pass))
            conns += 1
            err, read_since_conn = None, False
            pass_keys, pass_over = set(), False
            continue
        m = READING.match(line) if t is not None else None
        if t is not None and m:
            # A key's second line since the reconnect (one-pass keys such as clocks log every pass) ends the first pass.
            pass_over = pass_over or m.group(1) in pass_keys
            pass_keys.add(m.group(1))
        if t is not None and m and needle not in line:
            last_t, err, read_since_conn = t, None, True
            conn_end[conns] = t
            conn_read.add(conns)
            if " -> " not in m.group(2):  # a first-pass line of another DID: a new watch run started
                run_starts.add(conns)
            kept_any = kept_any or keep_days is None or t.date() in keep_days
            continue
        if needle not in line or HEADER.match(body) or NOTE.match(body):
            continue
        keep = keep_days is None or (t.date() in keep_days if t is not None else day in keep_days)
        mod = m.group(1).split(":")[0] if m else _module_of(line, did)
        if t is None or not m:
            if keep and (not modules or mod in modules):
                st["unparsed"].add(line)
            continue
        last_t, err, read_since_conn = t, None, True
        conn_end[conns] = t
        conn_read.add(conns)
        kept_any = kept_any or keep
        assert mod is not None
        key_did = m.group(1).split(":")[1]
        if key_did != did or (modules and mod not in modules):
            if " -> " not in m.group(2):  # a first-pass line: a new watch run started, whichever module it is on
                run_starts.add(conns)
            continue
        stamp = CLOCK.match(line)
        bare = stamp is not None and not stamp.group(1)
        rest = m.group(2).split("  [", 1)[0].rstrip()
        tr = TRANSITION.match(rest)
        if tr:
            kind, old, new = tr.groups()
            if not VALUE.match(old) or not VALUE.match(new):
                if keep:
                    st["unparsed"].add(line)
                continue
        elif " -> " in rest or rest.split(" ", 1)[0] in ("CHANGE", "noisy", "baseline-noise", "MUTED") \
                or not VALUE.match(rest):
            if keep:
                st["unparsed"].add(line)
            continue
        else:
            kind, old, new = "first", "", rest
        if kind == "MUTED after":
            if keep:
                st["muted_where"].add((mod, log))
            kind = "CHANGE"
        # The module's previous line came before the latest reconnect and this line is in its first pass.
        # The first pass ends at the earlier of a key's second line and the worst-case bound (first_pass_secs).
        after_break = seen_at.get(mod, conns) < conns and pass_end is not None and t <= pass_end and not pass_over
        if kind == "first":
            run_starts.add(conns)
            if mod in span and span[mod]["conns"] < conns:
                close(mod)  # a new watch run: its own span, starting with no value
        n = 0
        if kind != "first":  # the same line twice in one log (one second, same change) is two changes
            n = occ.get((mod, t, old, new), 0)
            occ[(mod, t, old, new)] = n + 1
        seen_at[mod] = conns
        if keep:
            st["read"] += 1
            st["modules_seen"].add(mod)
        into_gap, out_of_gap = new.startswith(GAP_VALUES), old.startswith(GAP_VALUES)
        sp = span.setdefault(mod, {"first_t": t, "entry_t": None, "entry": None, "bare": bare, "conns": conns})
        sp["end_t"] = t
        sp["lines"] = sp.get("lines", 0) + 1
        if sp["entry"] is None:
            known = old if kind != "first" and old and not out_of_gap else None if into_gap else new
            if known is not None:
                sp["entry_t"], sp["entry"] = t, known
        try:
            if kind == "first":
                if not into_gap:
                    last[mod] = new
                continue
            if kind != "CHANGE" and keep:
                st["hidden"][kind].add((mod, t, old, new, n))
                st["hidden_where"][kind].add((mod, log))
                if kind == "baseline-noise" and payload(new) is not None:  # cmd_watch makes only a value read noisy
                    st["baseline_ok"].add((mod, log))
            if into_gap or out_of_gap:
                if kind == "CHANGE" and keep:
                    st["gap_lines"].add((mod, t, old, new, n))
                if not out_of_gap:      # a value -> a gap
                    last[mod] = old
                    gap_from[mod] = bound(mod, stop or t, stop_per_pass) if after_break else bound(mod, t, per_pass)
                elif not into_gap:      # a gap -> a value
                    before = last.get(mod)
                    if kind == "CHANGE" and before is not None and before != new and keep:
                        out.append(Change(t, mod, before, new, log, bare, gap_from.get(mod), "gap", n))
                    last[mod] = new
                    gap_from.pop(mod, None)
                continue
            if kind == "CHANGE" and keep:
                out.append(Change(t, mod, old, new, log, bare,
                                  bound(mod, stop or t, stop_per_pass) if after_break else None,
                                  "break" if after_break else "", n))
            elif kind == "CHANGE" and not after_break:
                st["cover"].append(Change(t, mod, old, new, log, bare, n=n))
            last[mod] = new
            gap_from.pop(mod, None)
        finally:
            did_last[mod] = t
    for mod in list(span):
        close(mod)
    if kept_any:
        st["logs_read"] += 1
    return out


def between_logs(spans: list[LogSpan], keep_days: set[datetime.date] | None = None,
                 stats: dict | None = None) -> list[Change]:
    """Changes between watch runs: per module, its runs (LogSpan) from every log in time order, each run's first
    value compared with the end value of the latest earlier run that had a value (a run whose every read failed is
    never the base). A difference is a change with no exact time, `since` the base run's gap window start if it
    ended in a gap, else the later of its last line of the DID and its last reading line less one pass. It is "runs"
    when the base run is in the same log, "logs" when it is in another. Identical runs (copies of a log) are one; a
    run that starts before an earlier one stops polling (a part copy) is not compared, and is counted in
    stats["overlapping"] when its first line is on one of `keep_days`."""
    out: list[Change] = []
    st = stats if stats is not None else {}
    st.setdefault("overlapping", 0)
    groups: dict[LogSpan, set[str]] = {}
    seqs: dict[tuple[LogSpan, str], int] = {}
    for s in spans:
        key = s._replace(log="", seq=0)
        groups.setdefault(key, set()).add(s.log)
        seqs[(key, s.log)] = s.seq
    by_mod: dict[str, list[LogSpan]] = {}
    for s in groups:
        by_mod.setdefault(s.module, []).append(s)

    def on_days(t: datetime.datetime | None) -> bool:
        return t is not None and (keep_days is None or t.date() in keep_days)

    def run_end(s: LogSpan) -> datetime.datetime:
        """When the run stopped polling the DID: its last reading, which can be after its last line of the DID."""
        return s.run_end if s.run_end is not None and s.run_end >= s.end_t else s.end_t

    for mod, group in by_mod.items():
        latest: datetime.datetime | None = None   # the latest end of any earlier run
        latest_logs: set[str] = set()             # the logs of the run(s) that end then
        base: LogSpan | None = None               # the latest earlier run with a value at its end
        # Same start: the longer run first, so a part copy that stops early is the one counted as overlapping;
        # but runs of one log keep their file order (back-to-back runs can start in the same second).
        order = sorted(group, key=lambda s: (s.first_t, datetime.datetime.max - run_end(s),
                                             datetime.datetime.max - s.end_t, -s.lines))
        i = 0
        while i < len(order):
            j = i
            while j < len(order) and order[j].first_t == order[i].first_t:
                j += 1
            block = order[i:j]
            for lg in sorted({x for s in block for x in groups[s]}):
                slots = [k for k, s in enumerate(block) if lg in groups[s]]
                for k, s in zip(slots, sorted((block[k] for k in slots), key=lambda s: seqs[(s, lg)])):
                    block[k] = s
            order[i:j] = block
            i = j
        for s in order:
            # Stamps are whole seconds: a run appended to the same log can start in the second the one before ended;
            # a run of another log starting then is taken as overlapping (a part copy), so it is not compared.
            overlapping = latest is not None and (s.first_t < latest or (s.first_t == latest
                                                                         and not groups[s] & latest_logs))
            if overlapping:
                if on_days(s.first_t):
                    st["overlapping"] += 1
            elif base is not None and base.end is not None and s.entry is not None and s.entry != base.end \
                    and on_days(s.entry_t):
                since = base.end_gap_from or max(base.end_t, run_end(base) - datetime.timedelta(
                    seconds=first_pass_secs(base.reads_per_pass)))
                assert s.entry_t is not None
                out.append(Change(s.entry_t, mod, base.end, s.entry, sorted(groups[s])[-1], s.bare,
                                  since, "runs" if groups[s] & groups[base] else "logs"))
            if latest is None or run_end(s) > latest:
                latest, latest_logs = run_end(s), set(groups[s])
            elif run_end(s) == latest:
                latest_logs |= groups[s]
            if s.end is not None and not overlapping and (base is None or s.end_t >= base.end_t):
                base = s  # a run that overlaps an earlier one (a part copy) never replaces it as the base
    return out


def dedupe(changes: list[Change]) -> list[tuple[Change, list[str]]]:
    """One entry per (module, time, old, new, repeat number): a change read by two watches, or kept in two copies of
    a log, is one change; the same line repeated within one log is kept (each repeat has its own number). Each comes
    with every log it was found in. When the copies disagree on the timing, the one with the earliest window start
    is kept."""
    seen: dict[tuple, tuple[Change, list[str]]] = {}
    for c in changes:
        k = (c.module, c.t, c.old, c.new, c.n)
        if k in seen:
            if c.log not in seen[k][1]:
                seen[k][1].append(c.log)
            kept = seen[k][0]
            if c.since is not None and (kept.since is None or c.since < kept.since):
                # Copies of one line disagree on its timing (a part copy starting at a reconnect sees no break):
                # keep the widest window.
                seen[k] = (c, seen[k][1])
        else:
            seen[k] = (c, [c.log])
    return list(seen.values())


def drop_covered(changes: list[Change], evidence: list[Change] | None = None,
                 logs_of: dict[tuple, list[str]] | None = None) -> tuple[list[Change], list[Change]]:
    """(kept, dropped): a change with no exact time is dropped when the exact changes of the same module in its
    window (since, t], in time and file order, form one unbroken chain from its old value to its new one: that is
    the same change, seen when it happened. Changes from two logs in the same second have no known order, so such a
    window keeps its change. `evidence`: more exact changes (on days not listed) that can cover one but are not
    returned. `changes` and `evidence` are each in file order within a log; `logs_of` gives every log a change was
    found in (dedupe), so two lines of one second are ordered when any log holds both."""

    def logs(c: Change) -> set[str]:
        return {c.log, *((logs_of or {}).get((c.module, c.t, c.old, c.new, c.n), ()))}

    exact: dict[str, dict[tuple, tuple[int, Change]]] = {}
    for seq, c in enumerate(changes + (evidence or [])):
        if c.since is None:  # copies of one line are one change
            exact.setdefault(c.module, {}).setdefault((c.t, c.old, c.new, c.n), (seq, c))
    kept, dropped = [], []
    for c in changes:
        if c.since is None:
            kept.append(c)
            continue
        # After `since`: a line at `since` is the module's own last line (usually the change into the old value).
        inside = sorted((e for e in exact.get(c.module, {}).values() if c.since < e[1].t <= c.t),
                        key=lambda e: (e[1].t, e[0]))
        chain = [e[1] for e in inside]
        ordered = all(a.t < b.t or logs(a) & logs(b) for a, b in zip(chain, chain[1:]))
        if chain and ordered and chain[0].old == c.old and chain[-1].new == c.new \
                and all(a.new == b.old for a, b in zip(chain, chain[1:])):
            dropped.append(c)
        else:
            kept.append(c)
    return kept, dropped


def cluster(changes: list[Change], gap: float) -> list[list[Change]]:
    """Car-wide events, in time order: a change joins the open event with the same old -> new when it is at most
    `gap` seconds after that event's latest change (a change with no exact time by the time it was seen) and its
    module is not in the event yet, whatever other changes
    fall in between; otherwise it opens a new event for its old -> new (a module that flaps back and forth starts a
    new event each time)."""
    out: list[list[Change]] = []
    open_: dict[tuple[str, str], list[Change]] = {}
    for c in sorted(changes, key=lambda c: (c.t, c.module, c.log)):
        cur = open_.get((c.old, c.new))
        if cur is not None and (c.t - cur[-1].t).total_seconds() <= gap and all(x.module != c.module for x in cur):
            cur.append(c)
        else:
            cur = [c]
            open_[(c.old, c.new)] = cur
            out.append(cur)
    return out


def utc_naive(text: str) -> datetime.datetime:
    """An ISO time as naive UTC; one without an offset is taken as UTC already. ValueError if it is no time."""
    t = datetime.datetime.fromisoformat(text)
    return t if t.tzinfo is None else t.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def marks_near(marks: list[tuple[datetime.datetime, str]], t0: datetime.datetime,
               window: float, since: datetime.datetime | None = None,
               until: datetime.datetime | None = None) -> list[tuple[int, str]]:
    """(seconds from t0, text) for each mark within `window` seconds of t0 either side, in time order. With `since`
    (the change fell somewhere from `since` to t0), from `window` seconds before `since` instead; with `until` (the
    event's latest change), up to `window` seconds after it."""
    near = []
    lo = (since if since is not None and since < t0 else t0) - datetime.timedelta(seconds=window)
    hi = (until if until is not None and until > t0 else t0) + datetime.timedelta(seconds=window)
    for mt, text in sorted(marks):
        if lo <= mt <= hi:
            near.append((int(round((mt - t0).total_seconds())), text))
    return near
