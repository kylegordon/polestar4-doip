"""Identity evidence for `p4 similar --identity`: whether two module addresses report the same parts and serial.

Offline. Everything public here answers in words only. A serial is never returned, printed, logged, hashed,
shortened or measured: the bytes stay in private attributes and only a verdict leaves this module.

Serial verdicts are same-day only. Masked DIDs are stored as zeros (privacy.stored_value), and the copy embedded
in ED20/EDA0 is stored as a keyed stand-in (raw in records written before that change); a stand-in still compares
equal or different against another one written the same day, but not against a value from an earlier day. So a verdict
is only as good as that day's masking.
"""
import functools
import sys
from typing import Callable, Iterable

from . import privacy

SERIAL_DID = 0xF18C
EMBEDDED_DIDS = (0xED20, 0xEDA0)                # identity blocks that carry a copy of the serial
PART_DIDS = (0xF1AA, 0xF1AB, 0xF1A0, 0xF12A)    # part numbers: the same on every car of a build (catalogue/hardware.yaml)
SERIAL_LEN = 4
RARE_MAX = 4                                    # a DID answered by this many modules or fewer is rare
# DIDs that carry a serial inside a longer value, on every module: the two identity blocks and F13F. The offline
# value commands (timein, stepsize) refuse them as they refuse privacy.private_key keys.
EMBEDDED_ID_DIDS = frozenset(privacy.EMBEDDED_ID_DIDS)

EQUAL, DIFFERENT, PLACEHOLDER, MASKED, NOT_COMPARABLE, NOT_READ, UNREADABLE = (
    "equal", "different", "placeholder", "masked", "not comparable", "not read", "unreadable")
VERDICTS = (EQUAL, DIFFERENT, PLACEHOLDER, MASKED, NOT_COMPARABLE, NOT_READ, UNREADABLE)
# Fillers some units return instead of a serial: one hex digit repeated (99999999) or a run of rising digits
# (12345678). catalogue/hardware.yaml names those two in a comment; there is no machine-readable list.
_RISING = "0123456789abcdef"


def overlap(a: set, b: set) -> float:
    """Jaccard overlap of two fingerprint sets (0 when both are empty): the score `p4 similar` prints."""
    return len(a & b) / len(a | b) if a or b else 0.0


def _fillers(n: int) -> list[bytes]:
    """Every n-byte value _kind calls a filler: one hex digit repeated, or a run of rising digits."""
    digits = 2 * n
    return ([bytes.fromhex(c * digits) for c in _RISING]
            + [bytes.fromhex(_RISING[i:i + digits]) for i in range(len(_RISING) - digits + 1)])


_key_warned: set[str] = set()


@functools.lru_cache(maxsize=4)
def _filler_stand_ins_for(key: bytes) -> frozenset[bytes]:
    tag = SERIAL_DID.to_bytes(2, "big")
    return frozenset(privacy.mask_embedded(EMBEDDED_DIDS[0], tag + f, key)[2:] for f in _fillers(SERIAL_LEN))


def _filler_stand_ins() -> frozenset[bytes]:
    """The stand-ins privacy.mask_embedded writes for the filler serials under this install's key: since that
    change a stored filler copy no longer looks like one. Empty when there is no readable key (none is made here),
    so fillers stored under another install's key still read as real values. A key file that is there but cannot
    be used is warned about once: filler copies stored under it would read as real values, and two of them as equal."""
    path = privacy._key_path()
    why = "is not a 64-digit hex key"
    try:
        key = privacy._read_key(path)
    except FileNotFoundError:
        return frozenset()
    except OSError as e:
        key, why = None, "cannot be read (%s)" % e.strerror
    except ValueError:  # not text: the message would quote a byte of the file
        key = None
    if key is None:
        if path not in _key_warned:
            _key_warned.add(path)
            print("warning: %s %s; filler serials stored as stand-ins read as real values" % (path, why), file=sys.stderr)
        return frozenset()
    return _filler_stand_ins_for(key)


def _kind(raw: bytes) -> str:
    text = raw.hex()
    if not any(raw):
        return MASKED
    if len(raw) >= 2 and (len(set(text)) == 1 or text in _RISING):
        return PLACEHOLDER
    if len(raw) == SERIAL_LEN and raw in _filler_stand_ins():
        return PLACEHOLDER
    return "real"


def _compare(a: bytes | None, b: bytes | None) -> str:
    """The verdict for two values read the same day. Different fillers, or a filler against a real value, are
    not comparable: a filler says nothing about which unit answered."""
    if not a or not b:
        return NOT_COMPARABLE
    ka, kb = _kind(a), _kind(b)
    if MASKED in (ka, kb):
        return MASKED
    if ka != kb:
        return NOT_COMPARABLE
    if ka == PLACEHOLDER:
        return PLACEHOLDER if a == b else NOT_COMPARABLE
    return EQUAL if a == b else DIFFERENT


def _bytes(text) -> bytes | None:
    try:
        return bytes.fromhex(text) if isinstance(text, str) else None
    except ValueError:
        return None


# One identity block is a run of fields, each a two-byte DID followed by its value: a fixed length, or one count
# byte and that many entries of a fixed length. The order of the fields varies between modules.
_FIXED = {0xF1A0: 8, 0xF1AA: 8, 0xF1AB: 8, 0xF120: 7, 0xF12A: 7, 0xF12B: 7, SERIAL_DID: SERIAL_LEN}
_COUNTED = {0xF1AE: 8, 0xF12E: 7, 0xF13F: 12}


def _walk(raw: bytes) -> tuple[bool, list[bytes]]:
    """An identity block read field by field: (whether it parsed to its last byte, its serial fields)."""
    found = []
    i = 0
    while i < len(raw):
        if i + 2 > len(raw):
            return False, []
        tag = int.from_bytes(raw[i:i + 2], "big")
        i += 2
        if tag in _FIXED:
            n = _FIXED[tag]
        elif tag in _COUNTED and i < len(raw):
            n = raw[i] * _COUNTED[tag]
            i += 1
        else:
            return False, []
        if i + n > len(raw):
            return False, []
        if tag == SERIAL_DID:
            found.append(raw[i:i + n])
        i += n
    return True, found


def _embedded(raw: bytes | None) -> tuple[bytes | None, str]:
    """(the serial copy inside an identity block, "ok"), or (None, why): "absent" for a block that parses and has
    no serial field (or no block), "bad" for a block that does not parse to its last byte or holds more than one
    serial field. The block is only ever read field by field: the tag bytes are never searched for, so they
    cannot be picked out of another field's value or out of bytes that were not understood."""
    if not raw:
        return None, "absent"
    parsed, found = _walk(raw)
    if not parsed or len(found) > 1:
        return None, "bad"
    return (found[0], "ok") if found else (None, "absent")


def serial_verdict(a: str | None, b: str | None) -> str:
    """Verdict for two stored F18C values (hex) read the same day."""
    return _compare(_bytes(a), _bytes(b))


def embedded_verdict(a: str | None, b: str | None) -> str:
    """Verdict for the serial copies inside two stored ED20 (or two EDA0) values (hex) read the same day:
    `not read` when a block has no serial field, `unreadable` when a block cannot be read."""
    (va, sa), (vb, sb) = _embedded(_bytes(a)), _embedded(_bytes(b))
    if "absent" in (sa, sb):
        return NOT_READ
    if "bad" in (sa, sb):
        return UNREADABLE
    return _compare(va, vb)


class Evidence:
    """What each module's scans hold for the serial and part DIDs, kept private; answers in words and days.

    `load(module, day)` returns that day's scan records per DID (store.load_scans); `days` are the run days.
    Only the records of SERIAL_DID, EMBEDDED_DIDS and PART_DIDS are kept."""

    def __init__(self, load: Callable[[int, str], dict], days: Iterable[str]):
        self._load = load
        self._days = sorted(days, reverse=True)
        self._values: dict[str, dict[int, dict[str, bytes]]] = {}   # module -> DID -> day -> value
        self._read: dict[str, set[int]] = {}                        # module -> DIDs with an answered record
        self._bad: dict[str, dict[int, set[str]]] = {}              # module -> identity block -> days it could not be read
        self._scan_days: dict[str, set[str]] = {}                   # module -> days with any scan record

    def __repr__(self) -> str:
        return "Evidence(%d modules)" % len(self._values)

    def _module(self, module: str) -> None:
        if module in self._values:
            return
        dids = (SERIAL_DID,) + EMBEDDED_DIDS + PART_DIDS
        values: dict[int, dict[str, bytes]] = {d: {} for d in dids}
        read: set[int] = set()
        bad: dict[int, set[str]] = {}
        scan_days: set[str] = set()
        for day in self._days:
            recs = self._load(int(module, 16), day)
            if recs:
                scan_days.add(day)
            for did in dids:
                rec = recs.get(did)
                raw = _bytes(rec.get("data")) if rec and rec.get("status") == "ok" else None
                if raw and did in EMBEDDED_DIDS:
                    raw, status = _embedded(raw)
                    if status == "bad":
                        bad.setdefault(did, set()).add(day)
                    if status != "absent":   # a block with no serial field is the serial not read
                        read.add(did)
                elif raw:
                    read.add(did)
                if raw:
                    values[did][day] = raw
        self._values[module], self._read[module], self._scan_days[module] = values, read, scan_days
        self._bad[module] = bad

    def coverage(self, modules: Iterable[str]) -> tuple[int, int]:
        """(run days with a scan record of any of the modules, modules with a scan record on any day)."""
        days: set[str] = set()
        with_scans = 0
        for m in modules:
            self._module(m)
            days |= self._scan_days[m]
            with_scans += bool(self._scan_days[m])
        return len(days), with_scans

    def _same_day(self, a: str, b: str, did: int, compare) -> tuple[str, str | None]:
        self._module(a)
        self._module(b)
        if did not in self._read[a] or did not in self._read[b]:
            return NOT_READ, None
        va, vb = self._values[a][did], self._values[b][did]
        ba, bb = self._bad[a].get(did, set()), self._bad[b].get(did, set())
        masked = unreadable = None
        for day in self._days:  # newest first
            if day in va and day in vb:
                v = compare(va[day], vb[day])
                if v != MASKED:
                    return v, day
                masked = masked or day
            elif (day in va or day in ba) and (day in vb or day in bb):
                unreadable = unreadable or day  # both answered that day, but a block could not be read
        if masked:
            return MASKED, masked
        return (UNREADABLE, unreadable) if unreadable else (NOT_COMPARABLE, None)

    def serial(self, a: str, b: str, did: int) -> tuple[str, str | None]:
        """(verdict, day) for modules a and b on one source (SERIAL_DID, or the copy in one of EMBEDDED_DIDS):
        from the latest day on which both have an unmasked value. `masked` when every shared day holds zeros on a
        side, `not read` when a module has no answered record of the DID at all (or its identity block has no
        serial field), `unreadable` (with the day) when both answered on a day but a block could not be read, `not comparable` when no
        day holds the value for both (or the two are of different kinds). The day is the scan day used, if any."""
        return self._same_day(a, b, did, _compare)

    def part(self, a: str, b: str, did: int) -> tuple[str, str | None]:
        """(`equal`, `different`, `not read` or `not comparable`, day) for one part-number DID, from the latest
        day both modules answered it: values read on different days are not compared."""
        return self._same_day(a, b, did, lambda x, y: EQUAL if x == y else DIFFERENT)


def rare_dids(answered: dict[str, set[str]]) -> set[str]:
    """DIDs answered by RARE_MAX modules or fewer, over every module in the DID map."""
    count: dict[str, int] = {}
    for dids in answered.values():
        for d in dids:
            count[d] = count.get(d, 0) + 1
    return {d for d, n in count.items() if n <= RARE_MAX}
