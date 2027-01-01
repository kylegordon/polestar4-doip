#!/usr/bin/env python3
"""Every byte of every reply of a module, and whether a write-up of a DID says what its replies hold. Offline, read-only.

    ./p4 replies MODULE[:DID] ...        each reply in full: zero runs folded, text quoted, clock stamps and dates read, copies named
    ./p4 replies --check [KEYS]          judge the write-ups of the DIDs in the file KEYS (one MODULE:DID a line; - for stdin), or without
                                         it of every DID in local/next/unexplained.tsv. Prints "KEY<tab>what is missing" and ends with 3 if any is.

The rule (AGENTS.md, "No reply is written off unread"): a DID counts as worked through when its write-up accounts for the whole reply. A
write-up is what the DID's last line in local/next/unexplained.tsv says was seen (not what would settle it), with every docs/findings.md line
that names it in its module's section (or as MODULE:DID) and the points under that line. A DID whose signals in catalogue/signals.yaml name
every byte but padding passes; of one whose signals leave bytes out, those bytes are judged by the same rules, and each of them has to be
placed ("byte 3 ...", "records of 5 bytes ..."; a sentence that says "not decoded" places nothing; of a byte that a signal names in part, its other bits are not asked for by themselves). What a script can judge, from runs/:
- each text in the reply is quoted in part (SHOWN characters in a row), FEW of them where there are more; one that is hidden here is called private;
- a reply that is all 00 (or spaces), or all ff, from EMPTY_FROM bytes, names a module on which the same DID is filled, or says that there is none;
- each random-looking stretch (RANDOM_FROM bytes or more; with more than FEW values only the bytes that never change) names another DID that
  holds the same, or says that no other does;
- a row of car clock stamps is called a clock or stamps;
- for a longer reply (from LONG bytes) with more in it than padding, text and such stretches it says which bytes, fields, records or entries
  hold what: the size alone is not enough;
- a line in unexplained.tsv says what was seen and what would settle it.
It goes by wording: each refusal names a wording that passes. Whether the meaning is right, or the comparison was made, it cannot judge, and it
asks nothing of a reply under LONG bytes without text. Limits: values of private DIDs are not in the index, so their notes are judged by wording
alone and a copy held by one is not found; copies are looked for in snapshots and scans, not in watch logs; clock stamps are looked for in
snapshots, the only reads with a car clock beside them, high byte first, in a row without gaps and at most CLOCK_DAYS old; text in binary data
counts from SHOWN characters.
The report hides what the identifier mask knows, UUIDs, words of 10 or more mixed letters and digits, long packed digits and random-looking stretches,
also when they change (a table of numbers can look random: read that one in a script). It still shows values from a car: never share it.
A check that cannot run (no runs/, no write-ups, no DID to judge) ends with 2.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import functools
import os
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
from p4doip import decode, loader, privacy  # noqa: E402

KEY = re.compile(r"[0-9A-F]{4}:[0-9A-F]{4}")
PAD = b"\x00\xff\x20"
EMPTY_FROM, LONG, SHOWN = 4, 8, 6
RANDOM_FROM = 10          # bytes: a shorter stretch of different bytes is as likely a few numbers
FEW = 4                   # values: a stretch that takes more than these is a reading, not a fixed identifier
STAMPS, CLOCK_DAYS = 3, 60
VALUES = 12               # values printed per DID unless --values says otherwise; the rest are counted
NOT_YET = re.compile(r"not (?:yet )?compared|compared with no other", re.I)
UNSHARED = re.compile(r"no other (?:DID|reply|module|unit)s?\b[^.;|]*\b(?:holds?|has|have|shows?)\b|(?:on|in) no other (?:DID|reply|module)|nowhere else"
                      r"|different on every(?: other)? (?:module|unit)", re.I)
UNFILLED = re.compile(r"no other module\b[^.;|]*\b(?:filled|has it|holds?|answers)\b|nowhere else|(?:empty|zero|blank) on (?:every|all)(?: the)?(?: other)? modules?\b", re.I)
PRIVATE = re.compile(r"private|identifier|serial|not shown|masked|hidden|\bVIN\b", re.I)
TIMED = re.compile(r"\b(?:clocks?|timestamps?|stamps?)\b", re.I)
PLACED = re.compile(r"\bbytes? \d|-byte (?:number|value|record|field|counter|word|entr|block|list)|\bbits?\b|\bfields?\b|\brecords?\b|\bentr(?:y|ies)\b|\bslots?\b|\bx \d|\blist of (?:other )?DIDs\b|\blist of `|\bcopies of\b", re.I)
# What privacy.mask does not know but may be one unit's own: a UUID, a fingerprint, a long hex number, a word that mixes letters and digits.
OWN = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|(?:[0-9a-f]{2}[:-]){5,}[0-9a-f]{2}|[0-9a-f]{16,}"
                 r"|(?<![a-z0-9])(?=(?:[a-z]*\d){3})(?=(?:\d*[a-z]){3})[a-z0-9+/]{10,}=*", re.I)
SERIAL = re.compile(r"(?=\S*\d)(?=\S*[a-z])[a-z0-9_-]{8,}", re.I)      # shorter or with dashes: shown, but may be called private instead of quoted
# "byte 3, 0.1 V" and "byte 3 and 7 reads" name byte 3 alone: a decimal, or a number with a unit or a count behind it, is no byte
NUMBER = r"(?!\d+\.\d|\d+ ?(?:%|(?-i:(?:[mk]?[VAWs]|Nm|N|C|K|Hz|kPa|bar|km|km/h|mm|ms|min|h)\b)|(?:bytes|bits|(?:distinct |different |such )?(?:values?|reads?|times|changes|snapshots?|logs|days|drives|lines|DIDs|modules))\b))\d+"
PLACES = re.compile(r"\bbytes? (\d+(?:(?:[-\u2013]| to )\d+)?(?:(?:, and |, | and )%s(?:(?:[-\u2013]| to )\d+)?)*)" % NUMBER, re.I)
THE_REST = re.compile(r"\bthe rest\b(?! of\b)|\brest of (?:the|its) (?:reply|bytes)\b|\b(?:other|remaining) (?:\d+ )?bytes\b"
                      r"|\b\d+[- ]bytes? (?:records|entries|slots|fields)\b|\b(?:records|entries|slots|fields) of \d+ bytes\b", re.I)
COUNTED = re.compile(r"\d (?:\w+ )?(?:reads?|values?|snapshots?|times|lines|days|logs)\b", re.I)      # "the rest" of these is no byte
OPEN = re.compile(r"not (?:yet )?(?:decoded|known|tested|read)|undecoded|unknown|unexplained", re.I)
RANGE = 64                # DIDs: a longer range in findings.md is a scan, not a write-up
QUOTED = re.compile(r"[\"'`“][^\"'`”]{2,}[\"'`”]")


class Reply(NamedTuple):
    """What the reads of one DID held."""
    values: dict[str, int]                     # hex -> reads (in a watch: lines)
    days: set[str]
    clocked: list[tuple[str, int, float]]      # (hex, car clock in 0.1 s, time) where a snapshot gave all three


class Facts(NamedTuple):
    sizes: list[int]
    texts: list[str]                           # masked
    masked: bool
    loose: int                                 # the most bytes a value has that are not padding, text or random-looking
    empty: bool
    filled_on: list[str]                       # modules with a filled reply to the same DID
    random: dict[tuple[int, int], list[str]]   # the fixed random-looking stretches (first byte, bytes) -> the DIDs that hold the same
    stamps: tuple[int, int, int] | None        # first byte, distance, number
    left: list[int]                            # the bytes its catalogued signals leave out; empty for a DID without signals


# -- one value ------------------------------------------------------------------------------------------------
def veil(text: str) -> str:
    """A text with everything hidden that may be one car's or one unit's own."""
    return OWN.sub("[possible identifier hidden]", privacy.mask(text))


def private(value: str) -> bool:
    """The mask would hide some of it, also with the text put together over what splits it (a VIN in two fields)."""
    b = bytes.fromhex(value)
    joined = re.sub(rb"[^0-9A-Za-z]", b"", b).decode()
    return privacy.decodes_to_identifier(value) or bool(privacy.VIN_LIKE.search(joined))


def packed(b: bytes) -> set[int]:
    """Where a value holds 8 bytes or more of packed decimal digits: an IMEI, a card number. With or without a filler f, one pair 00 (not at the end) or
    the lead of a mobile identity (?a). Words (letters of one case, digits; or 12 characters) with two bytes more are texts and what is between them; so a number
    that is nearly all such characters is shown as text."""
    word = {i for m in re.finditer(rb"[A-Z0-9 _.-]{6,}|[a-z0-9 _.-]{6,}|[A-Z][a-z]{5,}|[A-Za-z0-9 _.-]{12,}", b) for i in range(m.start(), m.end())}
    kinds = "".join("0" if not c else "x" if h.isdigit() else "f" if re.fullmatch(r"f\d|\df", h) else "a" if re.fullmatch(r"\da", h) else "."
                    for c in b for h in ["%02x" % c])
    hits = [range(m.start(1), m.end(1)) for m in re.finditer("(?=([fa]?x+(?:0x+f?|0?f)?))", kinds) if len(m[1]) >= 8]
    return {i for h in hits if len({b[i] for i in h}) >= 6 and sum(i not in word for i in h) > 2 for i in h}


def filled(value: str) -> bool:
    b = bytes.fromhex(value)
    return bool(b.strip(b"\x00\x20") and b.strip(b"\xff"))


def texts_of(value: str) -> list[str]:
    """The text in a value, masked. A run inside binary data counts from SHOWN characters with a word or a number in it."""
    if private(value) and not privacy.decodes_to_identifier(value):      # split over two fields: neither half may be shown or asked for
        return ["[possible identifier hidden]"]
    b = bytes.fromhex(value)
    s = b.strip(PAD + b"\r\n")
    if len(b) >= EMPTY_FROM and len(s) >= 3 and all(32 <= c < 127 for c in s) and len(re.findall(rb"[0-9A-Za-z]", s)) >= 2:
        return [veil(s.decode())]
    whole, long = privacy.readable_text(value), packed(b)

    def plain(t: str) -> str:      # what the report hides as a number is not asked for
        at = b.find(t.encode()) if t.isascii() else -1
        return "[possible identifier hidden]" if at >= 0 and long & set(range(at, at + len(t))) else veil(t)
    return [veil(whole)] if whole else [plain(t) for t in privacy.readable_runs(value, SHOWN) if re.search(r"[A-Za-z]{4}|\d{6}|hidden\]", t)]


def words_in(b: bytes) -> set[int]:
    """The positions of plain text in a value: runs of SHOWN characters or more with a word or a number in them."""
    return {i for m in re.finditer(rb"[\x20-\x7e]{%d,}" % SHOWN, b) if re.search(rb"[A-Za-z]{4}|\d{6}", m[0]) for i in range(m.start(), m.end())}


def loose(b: bytes, fixed: Iterable[tuple[int, int]]) -> int:
    """How many bytes are neither padding, text nor a fixed random-looking stretch: what a write-up has to place."""
    told = words_in(b) | {i for first, n in fixed for i in range(first, first + n)}
    told |= {i for m in re.finditer(rb"[\x00\xff\x20]{4,}", b) for i in range(m.start(), m.end())}
    for order in (range(len(b)), range(len(b) - 1, -1, -1)):      # shorter padding at an end, or beside what is told
        beside = True
        for i in order:
            beside = i in told or beside and b[i] in PAD
            if beside:
                told.add(i)
    return len(b) - len(told)


def random_stretches(b: bytes) -> list[tuple[int, int]]:
    """(first, length) of the stretches in which any 8 bytes in a row are nearly all different, outside text and steady counts."""
    def mixed(w: bytes) -> bool:
        return len(set(w) - {0, 255}) >= 7 and sum(32 <= c < 127 for c in w) < 7 and len({(y - x) % 256 for x, y in zip(w, w[1:])}) > 4
    out: list[tuple[int, int]] = []
    text = words_in(b)
    for i in range(len(b) - 7):
        if mixed(b[i:i + 8]) and i not in text and i + 7 not in text:
            if out and i <= sum(out[-1]):
                out[-1] = (out[-1][0], i + 8 - out[-1][0])
            else:
                out.append((i, 8))
    return [x for x in out if x[1] >= RANDOM_FROM]


@functools.lru_cache(maxsize=4096)
def stamps_of(b: bytes, clock: int) -> tuple[int, int, int] | None:
    """A row of STAMPS or more car clock readings (4 bytes, 0.1 s) at one distance: (first byte, distance, number)."""
    oldest = max(clock - CLOCK_DAYS * 864000, clock // 2)      # half: a clock that began lately would make every small number a stamp
    at = {i: n for i in range(len(b) - 3) if oldest < (n := int.from_bytes(b[i:i + 4], "big")) <= clock}

    if 2 * len(at) > len(b):      # a stamp takes 4 bytes: these are numbers near the clock's first byte
        return None

    def ordered(times: list[int]) -> bool:
        """A log is in order, or goes round once."""
        ups = sum(x < y for x, y in zip(times, times[1:]))
        downs = sum(x > y for x, y in zip(times, times[1:]))
        return ups + downs > 0 and min(ups, downs) <= (len(times) > 4)
    # Stamps that mostly lie one distance apart are judged at that distance: at a multiple of it a table in no order gives short rows in order,
    # so there each of the rows side by side has to be in order, without a turn (records of two stamps).
    gaps = collections.Counter(y - x for x, y in zip(at, list(at)[1:]))
    usual, often = gaps.most_common(1)[0] if gaps else (0, 0)
    steady = usual if usual >= 4 and often >= .8 * sum(gaps.values()) else 0
    best = None
    for p in range(4, len(b) // 2 + 1):
        if steady and p > steady and p % steady == 0:
            rows_at = [[at[j] for j in range(min(at) + o, len(b), p) if j in at] for o in range(0, p, steady)]
            if any(len(x) < STAMPS or x not in (sorted(x), sorted(x, reverse=True)) for x in rows_at):
                continue
        for i in at:
            if i - p in at:
                continue
            n = 1
            while i + n * p in at:
                n += 1
            if n < STAMPS or best and n <= best[2] or not ordered([at[i + k * p] for k in range(n)]):
                continue
            # A table of numbers near the clock's first bytes has "stamps" all over, unlike records with a second stamp of their own.
            rows = [0]
            for o in range(4, p - 3):
                if o - rows[-1] >= 4 and all(i + o + k * p in at for k in range(n)) and ordered([at[i + o + k * p] for k in range(n)]):
                    rows.append(o)
            if len(at) <= 1.5 * n * len(rows):
                best = (i, p, n)
    return best


def period(b: bytes) -> int | None:
    """The distance at which the reply repeats itself best, if more than half of its filled bytes do."""
    scores = {}
    for p in range(2, len(b) // 3 + 1):
        pairs = [(x, y) for x, y in zip(b, b[p:]) if x or y]
        if len(pairs) >= 8:
            scores[p] = sum(x == y for x, y in pairs) / len(pairs)
    top = max(scores.values(), default=0)
    return min((p for p, s in scores.items() if s >= top * .8), default=None) if top > .5 else None


def dates_in(b: bytes) -> list[str]:
    """Dates from 2020 to 2035: as digits in text, and as packed digits."""
    out = []
    for raw, what, step in ((b.decode("latin-1"), "text", 1), (b.hex(), "packed digits", 2)):
        for m in re.finditer(r"(?=(20[23]\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])))", raw):
            if m.start() % step == 0 and not (step == 2 and re.search(r"[a-f]", m[1])):
                try:
                    out.append("byte %d: %s (%s)" % (m.start() // step, datetime.datetime.strptime(m[1], "%Y%m%d").date(), what))
                except ValueError:
                    pass
    return out


def show(value: str, hide: list[tuple[int, int]]) -> list[str]:
    """Every byte of a value, one line per stretch."""
    b, out = bytes.fromhex(value), []
    parts = list(re.finditer(rb"\x00{4,}|\xff{4,}|\x20{4,}|[\x20-\x7e]{4,}|(?:(?!\x00{4}|\xff{4}|[\x20-\x7e]{4})[\s\S])+", b))
    secret = private(value)
    # In a private value a text is shown only if the texts that are private by themselves are all there is to hide.
    own = [m for m in parts if secret and privacy.decodes_to_identifier(m[0].hex())]
    rest = bytearray(b)
    for m in own:
        rest[m.start():m.end()] = bytes(len(m[0]))
    split = secret and (not own or private(rest.hex()))
    cover, long = {i for first, n in hide for i in range(first, first + n)}, packed(b)
    for m in parts:
        part, where = m[0], set(range(m.start(), m.end()))
        if where & long:
            text = "%d bytes with a long number in packed digits (not shown)" % len(part)
        elif len(set(part)) == 1 and len(part) >= 4:
            text = "%d x %02x" % (len(part), part[0])
        elif where & cover:
            text = "%d bytes, random-looking in part or whole (not shown)" % len(part)
        elif all(32 <= c < 127 for c in part) and len(part) >= 4 and not split and not (secret and re.search(rb"[0-9a-fA-F]{16}", part)):
            text = '"%s"' % veil(part.decode())
        elif secret:
            text = "%d bytes (not shown: the value holds a masked text)" % len(part)
        else:
            text = part.hex() + (" = %d" % int.from_bytes(part, "big") if len(b) <= 4 else "")
        out.append("%5d  %s" % (m.start(), text))
    return out


def outside(stretches: list[tuple[int, int]], stamps: tuple[int, int, int] | None) -> list[tuple[int, int]]:
    """The stretches without the clock stamps of a row, which look random too. What lies between two stamps counts from 8 bytes."""
    for k in range(stamps[2] if stamps else 0):
        at = stamps[0] + k * stamps[1] if stamps else 0
        stretches = [x for a, n in stretches for x in ((a, min(n, at - a)), (max(a, at + 4), a + n - max(a, at + 4))) if x[1] > 0]
    return [x for x in stretches if x[1] >= 8]


# -- all of runs/ ---------------------------------------------------------------------------------------------
class Replies:
    def __init__(self, runs: loader.Archive, wanted: Iterable[str], sigs: Iterable[dict] = ()):
        self.all: dict[str, Reply] = {}
        self.rest = decode.Rest(list(sigs))      # of a DID with signals, facts() are about the bytes they leave out
        self.failed = 0      # reads that gave no value: refused, no answer, or not hex
        for s in runs.snapshots():
            self.failed += s.failed
            for key, v in s.values.items():
                r = self._add(key, v, s.day)
                for clock in {s.values.get(key[:4] + ":DD00"), s.values.get("1001:DD00")} - {None}:
                    if s.t is not None:
                        r.clocked.append((v, int(clock, 16), s.t))
        for f in runs.scans():
            self.failed += f.broken
            for key, rs in f.reads.items():
                for _, v in rs:
                    self._add(key, v, f.day)
        want = set(wanted)
        for w in runs.watches(keys=sorted(want)) if want else ():
            for key in w.reads:
                for read in w.reads[key]:
                    if re.fullmatch(r"(?:[0-9a-fA-F]{2})+", read.value):
                        self._add(key, read.value.lower(), w.day)
                    else:
                        self.failed += 1
        self.blobs = {key: " ".join(r.values) for key, r in self.all.items()}
        self.by_did: dict[str, list[str]] = collections.defaultdict(list)
        for key in sorted(self.all):
            self.by_did[key[5:]].append(key)

    def _add(self, key: str, value: str, day: str) -> Reply:
        r = self.all.setdefault(key, Reply({}, set(), []))
        r.values[value] = r.values.get(value, 0) + 1
        r.days.add(day)
        return r

    def filled(self, key: str) -> bool:
        return any(map(filled, self.all[key].values))

    def holders(self, key: str, piece: str) -> set[str]:
        """The other DIDs with RANDOM_FROM of these bytes in a row anywhere in a reply, on a byte boundary."""
        n = 2 * RANDOM_FROM
        parts = [piece[i:i + n] for i in range(0, max(2, len(piece) - n + 2), 2)]
        return {k for k, blob in self.blobs.items() if k != key for x in parts if x in blob
                and any(m.start() % 2 == 0 for v in self.all[k].values for m in re.finditer("(?=%s)" % x, v))}

    def facts(self, key: str) -> Facts:
        r, left = self.all[key], []
        if key in self.rest.sigs:
            left = self.rest.left(key, r.values)
            r = Reply({self.rest.of(key, v): n for v, n in r.values.items()}, r.days, [(self.rest.of(key, v), clock, t) for v, clock, t in r.clocked])
        found = {v: texts_of(v) for v in r.values}
        if sum(map(bool, found.values())) * 2 < len(found) or len(found) > FEW:      # a number that now and then spells something
            found = {v: [t for t in ts if len(t) >= SHOWN] for v, ts in found.items()}
        texts = dict.fromkeys(t for ts in found.values() for t in ts)
        stamps = max((t for v, clock, _ in r.clocked if (t := stamps_of(bytes.fromhex(v), clock))), key=lambda t: t[2], default=None)
        raw = [bytes.fromhex(v) for v in r.values]
        pieces: set[tuple[int, int, str]] = set()
        if len(raw) <= FEW:
            pieces = {(a, n, b[a:a + n].hex()) for b in raw for a, n in outside(random_stretches(b), stamps)}
        elif len(set(map(len, raw))) == 1:      # fixed bytes beside ones that move
            filled = [b for b in raw if b.strip(PAD)] or raw      # an empty read does not make the rest move
            still = [len(set(c)) == 1 for c in zip(*filled)]
            for m in re.finditer("1{%d,}" % RANDOM_FROM, "".join("01"[x] for x in still)):
                found_at = [(m.start() + a, n) for a, n in random_stretches(filled[0][m.start():m.end()])]
                pieces |= {(a, n, filled[0][a:a + n].hex()) for a, n in outside(found_at, stamps)}
        else:
            seen = collections.Counter((a, n, b[a:a + n].hex()) for b in raw for a, n in outside(random_stretches(b), stamps))
            pieces = {x for x, n in seen.items() if n > len(raw) / 2}
        random: dict[tuple[int, int], list[str]] = {}
        for a, n, piece in sorted(pieces):
            random[a, n] = sorted({*random.get((a, n), []), *self.holders(key, piece)})
        return Facts(sorted({len(v) // 2 for v in r.values}), list(texts), any("hidden]" in t for t in texts) or any(map(private, r.values)),
                     0 if texts and all(all(32 <= c < 127 for c in b.strip(PAD + b"\r\n")) for b in raw) else max(loose(b, random) for b in raw) if not stamps else max(map(len, raw)),
                     not left and not self.filled(key) and max(len(v) for v in r.values) // 2 >= EMPTY_FROM,
                     [k[:4] for k in self.by_did[key[5:]] if k != key and self.filled(k)],
                     random, stamps, left)


# -- the write-ups --------------------------------------------------------------------------------------------
def read_notes(path: Path) -> dict[str, str]:
    """The last line of each DID: date, MODULE:DID, text."""
    out = {}
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines() if path.exists() else (), 1):
        parts = line.split("\t", 2)
        if len(parts) == 3 and KEY.fullmatch(parts[1]):
            out[parts[1]] = parts[2]
        elif line.strip():
            print("note: line %d of %s is not date, MODULE:DID and text with tabs between: not read" % (i, path.name), file=sys.stderr)
    return out


def read_findings(path: Path) -> dict[str, list[str]]:
    """The findings lines that name each DID, `DID` or `DID`-`DID` (RANGE at most) in its module's section or `MODULE:DID` anywhere, each with
    the points under it that name no DID of their own."""
    out: dict[str, list[str]] = collections.defaultdict(list)
    module, above = "", []      # above: (indent, keys) of the lines this one may be a point of
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            module, above = m[1] if (m := re.match(r"## ([0-9A-F]{4}) ", line)) else "", []
            continue
        keys = set()
        for m in re.finditer(r"`(?:([0-9A-F]{4}):)?([0-9A-F]{4})(?:@[^`]*)?`(?:(?:[-\u2013]| to )`([0-9A-F]{4})`)?", line):
            first, last = int(m[2], 16), int(m[3] or m[2], 16)
            if (m[1] or module) and last - first < RANGE:
                keys |= {"%s:%04X" % (m[1] or module, d) for d in range(first, last + 1)}
        indent = len(line) - len(line.lstrip())
        above = [x for x in above if x[0] < indent] if line.strip() else []
        for key in keys or (above[-1][1] if above else set()):
            out[key].append(line)
        if keys:
            above.append((indent, keys))
    return out


def spans(at: list[int]) -> str:
    """[1, 2, 3, 7] as "bytes 1-3, 7"."""
    runs: list[list[int]] = []
    for i in at:
        if runs and runs[-1][1] == i - 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return ("bytes " if len(at) > 1 else "byte ") + ", ".join("%d-%d" % (a, b) if b > a else str(a) for a, b in runs)


def unplaced(left: list[int], text: str) -> list[int]:
    """The bytes of `left` of which no sentence of the write-up says what they hold."""
    told: set[int] = set()
    for part in re.split(r"[;|\n]|\.(?= |$)", text):
        if OPEN.search(part):
            continue
        named = list(PLACES.finditer(part))
        for m in named:
            told |= {i for a, b in re.findall(r"(\d+)(?:(?:[-\u2013]| to )(\d+))?", m[1]) for i in range(int(a), int(b or a) + 1)}
        if (m := THE_REST.search(part)) and not (named and m[0][:1].isdigit()) and not (m[0].lower() == "the rest" and COUNTED.search(part)):      # records at bytes that are named are only there
            return []
    return [i for i in left if i not in told]


def lacking(key: str, facts: Facts | None, note: str | None, findings: list[str]) -> list[str]:
    """What the write-up of a DID leaves out, each with a wording that passes. Empty: it counts as worked through."""
    if note is None and not findings:
        return ["no write-up"]
    out = []
    if note is not None and not re.match(r"seen: \S.* \| to settle: \S", note):
        out.append('not in the form "seen: ... | to settle: ..."')
    # a comparison named only as what would settle it was not made
    text = "\n".join([(note or "").partition("| to settle:")[0], *findings])
    if facts is None and not privacy.identifier_key(key):
        return out + ["no readable reply in runs/ to judge it by"]
    unshared = any(UNSHARED.search(x) and not NOT_YET.search(x) for x in re.split(r"[.;|\n]", text))

    def names(did: str) -> bool:      # findings lines leave their own module out
        return bool(re.search(r"\b%s\b" % did[5:], text) and (did[:4] == key[:4] or re.search(r"\b%s\b" % did[:4], text)))
    if facts is None:       # a private DID: the wording is all there is
        if re.search(r"random", text, re.I) and not unshared and not re.search(r"(?!%s)%s" % (key, KEY.pattern), text):
            out.append('random-looking: not compared with other DIDs (name one that holds the same, or "no other DID holds the same")')
        if re.search(r"\btext\b", text, re.I) and not QUOTED.search(text) and not PRIVATE.search(text):
            out.append("text is not quoted")
        return out
    low = text.lower()

    def quoted(t: str) -> bool:
        return any(t[i:i + min(SHOWN, len(t))].lower() in low for i in range(max(1, len(t) - SHOWN + 1)))
    plain = [t for t in facts.texts if "hidden]" not in t]
    if PRIVATE.search(text):
        plain = [t for t in plain if not SERIAL.fullmatch(t)]
    unquoted = [t for t in plain if not quoted(t)]
    if len(plain) - len(unquoted) < min(len(plain), FEW):
        out.append("text is not quoted (%d of %d)" % (len(unquoted), len(plain)))
    # a text with a hidden part: the rest of it is quoted, or it is called private
    if facts.masked and not PRIVATE.search(text):
        parts = [x for t in facts.texts if "hidden]" in t for x in re.split(r"\[[a-zA-Z ]+ hidden\]", t) if len(x.strip()) >= SHOWN]
        if not any(map(quoted, parts)):
            out.append('holds a text that may be an identifier: not called so ("private")')
    if facts.empty:
        if facts.filled_on and not any(re.search(r"\b%s\b(?! (?:reads|times|snapshots))" % m, text) for m in facts.filled_on):
            out.append("empty here, but filled on %s: not compared (name one)" % ", ".join(facts.filled_on))
        elif not facts.filled_on and not UNFILLED.search(text):
            out.append('empty: does not say "no other module has it filled"')
    for (first, n), twins in facts.random.items():
        where = "random-looking bytes %d-%d" % (first, first + n - 1)
        if twins and not any(map(names, twins)):
            out.append("%s also in %s: not named" % (where, ", ".join(twins[:6]) + (" and %d more" % (len(twins) - 6) if len(twins) > 6 else "")))
        elif not twins and not unshared:
            out.append(where + ': does not say "no other DID holds the same"')
    if missing := unplaced(facts.left, text):
        out.append('no signal names all of %s: does not say what is there ("%s: ...")' % (spans(missing), spans(missing)))
    if facts.stamps and not TIMED.search(text):
        out.append("car clock stamps every %d bytes from byte %d: not named" % (facts.stamps[1], facts.stamps[0]))
    size = max(facts.sizes)
    # the size of the whole reply places nothing ("a 200-byte record"), but for one number
    sizes = "|".join(map(str, facts.sizes))
    placing = re.sub(r"\b(?:%s)-byte \w+|\brecord of (?:%s) bytes" % (sizes, sizes), "", text) if size > LONG else text
    if size >= LONG and facts.loose and not facts.empty and not PLACED.search(re.sub(r"\bno known \w+", "", placing)):
        out.append('%d bytes: does not say what is where ("bytes 0-3 ...", "records of 5 bytes ...")' % size)
    return out


# -- output ---------------------------------------------------------------------------------------------------
def report(data: Replies, key: str, most: int) -> list[str]:
    r, f = data.all[key], data.facts(key)
    out = ["== %s | %s bytes | %d value(s) in %d read(s) on %d day(s)" % (key, "/".join(map(str, f.sizes)), len(r.values), sum(r.values.values()), len(r.days))]
    others = [k for k in data.by_did[key[5:]] if k != key]
    out.append("   same DID on: " + (", ".join("%s %s" % (k[:4], "filled" if data.filled(k) else "empty") for k in others) or "no other module, as far as snapshots and scans show"))
    for (first, n), twins in f.random.items():
        out.append("   random-looking: bytes %d-%d; also in: %s" % (first, first + n - 1, ", ".join(twins) or "no other DID in snapshots and scans (private DIDs not searched)"))
    if f.stamps:
        out.append("   car clock stamps: %d, every %d bytes from byte %d" % (f.stamps[2], f.stamps[1], f.stamps[0]))
        v, clock, t = max((c for c in r.clocked if stamps_of(bytes.fromhex(c[0]), c[1])), key=lambda c: c[2])
        first, step, n = stamps_of(bytes.fromhex(v), clock) or f.stamps
        when = [t - (clock - int.from_bytes(bytes.fromhex(v)[i:i + 4], "big")) / 10 for i in range(first, first + n * step, step)]
        out.append("     in the newest: " + ", ".join(datetime.datetime.fromtimestamp(x, datetime.timezone.utc).strftime("%F %T") for x in when) + " UTC")
    hide = {v: outside(random_stretches(bytes.fromhex(v)), f.stamps) for v in r.values}
    if len(f.sizes) == 1 and len(r.values) > 1:
        secret = any(map(private, r.values)) or any(veil(t) != t for v in r.values for t in [bytes.fromhex(v).decode("latin-1")])      # lowest and highest would spell it out
        cover = {i for spans in hide.values() for first, n in spans for i in range(first, first + n)}.union(*(packed(bytes.fromhex(v)) for v in r.values))
        columns = list(zip(*map(bytes.fromhex, r.values)))
        out.append("   bytes that move (lowest-highest): " + ", ".join(
            "%d" % i if secret or i in cover else "%d (%02x-%02x)" % (i, min(c), max(c)) for i, c in enumerate(columns) if len(set(c)) > 1))
    shown = sorted(r.values.items(), key=lambda x: -x[1])
    for v, n in shown[:most]:
        b = bytes.fromhex(v)
        out.append("   -- %d read(s), %d bytes" % (n, len(b)))
        out += ["   " + x for x in show(v, hide[v])]
        if f.texts and not any(t[:SHOWN] in b.decode("latin-1") for t in f.texts):
            out += ['        reads as "%s"' % t for t in texts_of(v)]      # UTF-16, or hex digits that spell it
        if not private(v) and not OWN.search(b.decode("latin-1")):
            covered = {i for first, n in hide[v] for i in range(first, first + n)} | packed(b)
            out += ["        perhaps a date at " + x for x in dates_in(bytes(0 if i in covered else c for i, c in enumerate(b)))]
        if not f.stamps and (p := period(b)):
            out.append("        perhaps records of %d bytes" % p)
    if len(shown) > most:
        out.append("   %d more value(s) not printed: --values %d" % (len(shown) - most, len(shown)))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="p4 replies", description="every byte of every reply of a module; --check judges the write-ups (offline)")
    ap.add_argument("what", nargs="*", help="MODULE or MODULE:DID; with --check, a file of MODULE:DID lines (- for stdin)")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--values", type=int, default=VALUES, help="values printed per DID (default %d); the rest are counted" % VALUES)
    ap.add_argument("--root", default=os.environ.get("P4_ROOT") or ".", help="the folder with runs/, docs/, catalogue/ and local/")
    a = ap.parse_args(argv)
    root = Path(a.root)
    runs = loader.Archive(str(root))
    for p in runs.problems:
        print("note: " + p, file=sys.stderr)
    if runs.unparsed:
        print("note: %d line(s) in %d file(s) of runs/ not understood" % (runs.unparsed, len(runs.unparsed_in)), file=sys.stderr)
    if not runs.files("snap") and not runs.files("scan"):
        ap.error("no snapshots or scans under %s/runs: nothing to read" % root)
    if not a.check:
        want = [x.upper() for x in a.what]
        if not want or any(not re.fullmatch(r"[0-9A-F]{4}(:[0-9A-F]{4})?", x) for x in want):
            ap.error("give MODULE or MODULE:DID")
        names = {k for s in runs.snapshots() for k in s.values} | {k for s in runs.scans() for k in s.reads}
        data = Replies(runs, {k for k in names if k in want or k[:4] in want} | {x for x in want if ":" in x})
        keys = [k for k in sorted(data.all) if k in want or k[:4] in want]
        for key in keys:
            print("\n".join(report(data, key, a.values)))
        missing = [x for x in want if not any(k == x or k[:4] == x for k in keys)]
        print("%d DIDs of %d snapshots, %d scans and %d watch logs. Private DIDs are left out; a DID seen only in watch logs has to be named in full. %d reads gave no value.%s" % (
            len(keys), len(runs.files("snap")), len(runs.files("scan")), len(runs.files("watch")), data.failed, " No readable value: " + ", ".join(missing) if missing else ""))
        return 0
    for p in (root / "docs/findings.md", root / "local/next/unexplained.tsv", root / "catalogue/signals.yaml", *(Path(x) for x in a.what if x != "-")):
        if not p.exists():
            ap.error("no %s: nothing to judge" % p)
    notes = read_notes(root / "local/next/unexplained.tsv")
    findings = read_findings(root / "docs/findings.md")
    if len(a.what) > 1:
        ap.error("--check takes one file")
    if a.what:
        lines = (sys.stdin if a.what[0] == "-" else open(a.what[0], encoding="utf-8")).read().split()
        if bad := [x for x in lines if not KEY.fullmatch(x)]:
            ap.error("not MODULE:DID: " + ", ".join(bad[:5]))
        keys = sorted(set(lines))
    else:
        keys = sorted(notes)
    if not keys:
        ap.error("no DID to judge")
    data = Replies(runs, keys, decode.load(str(root / "catalogue/signals.yaml")))
    known = {k for k in keys if k in data.rest.sigs and k in data.all and not data.rest.left(k, data.all[k].values)}
    unseen = {k for k in keys if k in data.rest.sigs and k not in data.all}      # nothing to compare its signals with
    failed = 0
    for key in keys:
        if key in known or key in unseen:
            continue
        if out := lacking(key, data.facts(key) if key in data.all else None, notes.get(key), findings.get(key, [])):
            failed += 1
            print("%s\t%s" % (key, "; ".join(out)))
    by_name = [k for k in keys if k not in known | unseen and k not in data.all]
    print("%d DIDs: %d in the catalogue to the last byte (pass), %d with a signal but no reply to hold it against (pass), %d judged by their replies, %d by wording alone or without a reply; %d fail (%d reads of them and of all snapshots and scans gave no value)" % (
        len(keys), len(known), len(unseen), len(keys) - len(known) - len(unseen) - len(by_name), len(by_name), failed, data.failed), file=sys.stderr)
    return 3 if failed else 0      # not 1: that is a script that broke


if __name__ == "__main__":
    sys.exit(main())
