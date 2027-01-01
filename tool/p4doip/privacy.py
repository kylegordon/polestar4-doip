"""Text extraction and identifier masking shared by the CLI and the status site.

One implementation, one set of tests: the VIN, serials, emails, phone numbers and long
digit runs (except Android build IDs) are hidden the same way wherever a DID value is shown. `stored_value` is also
the single definition of which DIDs may never be written to `runs/` in the clear: the masked DIDs as zeros, and
the identifiers inside `ED20`, `EDA0` and `F13F` as keyed stand-ins (see `EMBEDDED_ID_DIDS`), and so the hidden bytes of the
replies in `PARTLY_PRIVATE`.
"""
import errno
import hashlib
import hmac
import os
import re
import secrets
import sys
import tempfile

# DIDs whose value identifies this car (docs/did-identity.md): recorded as zeros, never printed.
# The machine-readable twin is catalogue/dids.yaml (`masked: true`); a test keeps them in step.
MASKED_DIDS = {0xF190, 0xF18C, 0xF192, 0xF198}
# Readings whose values offline reports never print: the GPS position (1011:FD50), the TPMS sensor IDs
# (1A01:281F) and the values outside the masked DIDs that hold the VIN: 1601/1691 F802 (the VIN alone) and three
# that hold it next to shorter copies of parts of it, which no pattern can catch (1601/1691 EFE8: its first seven
# characters; 1A01:F114: its last six digits as a separate field), plus every masked DID on any module. They are
# still recorded in runs/ as read; strings, export, known and the text of read leave them out.
# Since 2026-12-30 also: the SIM, modem and phone numbers of 1011; texts with a serial or shaped like one (E331, D0B4, 1301:D945, 1656:CF46,
# 1201:FD80 to FD82); four leftover reply buffers (BUFFER_DIDS); part of the VIN (1C01:FA11).
# Also: copies of a serial under another DID (1001:F1F1 as hex text, 1011:D912) and the D945 and D0B4 texts in 1301:EE05.
# Since 2027-01-01 also: values that never change and look like a key, a hash, a serial or a number (1001, 1011, 1023, 1301, 1A01),
# and D03A on every module that answers it: 32 bytes, different on every unit and the same before and after a software update.
# 1023:D973 is a copy of 1011:C02B, 1A01:C021 of 1011:D9C1, 1A01:C01F of 1023:D913;
# 1023:D995 and D999 hold the same value. 1023:52AC is a table of 16 slots of 9 bytes, six filled, on the key system module: it may
# list keys; 1023:7204 holds its first 30 bytes after a copy of the 12 V reading in 7001. 1BB3/1BB4:437C differs between the lamps.
# catalogue/dids.yaml says what each one is; a test keeps the two in step.
_D03A_MODULES = ("1001 1011 1012 1015 1023 1201 1212 1213 1301 1314 1316 1317 1344 1601 1614 "
                 "1631 1633 1635 1637 1650 1656 1670 1672 1675 1676 1691 1701 1A01 1A11 1A12 "
                 "1A13 1A15 1A21 1A22 1A27 1A28 1A29 1A30 1BB3 1BB4 1C01").split()
PRIVATE_KEYS = {"1011:FD50", "1A01:281F", "1601:EFE8", "1691:EFE8", "1601:F802", "1691:F802", "1A01:F114",
                "1011:41AE", "1011:CF05", "1011:D080", "1011:D913", "1011:D917", "1011:D930",
                "1601:E331", "1631:E331", "1637:E331", "1650:E331", "1691:E331", "1015:D0B4", "1301:D0B4", "1344:D0B4",
                "1301:D945", "1656:CF46", "1C01:FA11",
                "1023:FD86", "1201:FD80", "1201:FD81", "1201:FD82", "1201:FEFF", "1A01:4123", "1A01:440B",
                "1001:D90B", "1001:F1F1", "1011:D912", "1301:EE05",
                "1011:C02B", "1011:D907", "1011:D9BA", "1011:D9C1", "1011:FEA0", "1301:D01C", "1301:D970", "1001:C006",
                "1BB3:437C", "1BB4:437C", "1023:52AC", "1023:7204", "1023:D913", "1023:D957", "1023:D973", "1023:D995", "1023:D999",
                "1A01:C01F", "1A01:C021", "1A01:C024", "1A01:C02B", *(m + ":D03A" for m in _D03A_MODULES)}
# Codes of PRIVATE_KEYS that are an unrelated reading on other modules (1A15:D907 is the tailgate's movement):
# `p4 events` hides these only on the module they are private on, every other private code on all modules.
UNRELATED_ELSEWHERE = {0xD907, 0xD90B, 0xD913, 0xD957, 0xD970, 0xD973, 0xD995, 0xD999}

# Replies of which only some bytes are private (owner 2027-01-01), by module and DID: the same codes are other readings elsewhere (1601:E30F
# is the gear direction). "ids": a 36-character ID starts at each of these bytes, and any other text of that form in the reply is hidden
# too. "text": a reply of exactly this length keeps these ranges, which are text, and hides the rest; any other layout is hidden whole.
# A field that is all zeros is empty and stays. Unlike PRIVATE_KEYS the rest of the reply is used everywhere, so the bytes are hidden at
# both ends: stored_value saves stand-ins, and everything that reads runs/ passes values through screen_partly (or screen_line), which
# gives zeros, also for the real bytes in runs from before. docs/private-data.md has a table of these; a test compares the two.
_ASSIGNMENT = ("ids", (0,))
_CAMERA = ("text", 248, ((4, 20), (24, 29), (36, 68)))
PARTLY_PRIVATE: dict[str, tuple] = {
    "1001:D901": ("ids", (0, 60)), "1001:D904": _ASSIGNMENT,
    **{"1011:" + d: _ASSIGNMENT for d in ("FD47 FD48 FD4A FD4D FD4E FD4F D9AE D9AF D9B0 D9B1 D9B2 D9B3 D9B4 D9B5 D9B6 D9B7").split()},
    **{"1015:" + d: _CAMERA for d in ("E30D", "E30E", "E30F", "E310")}}
_ID_LEN = 36
_ID_TEXT = re.compile(rb"(?=([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}))")  # lookahead: overlapping matches count too


def private_key(key: str) -> bool:
    """True for a "MOD:DID" whose values must never be printed (position, TPMS IDs, masked identity DIDs)."""
    key = key.upper()
    return key in PRIVATE_KEYS or int(key.split(":")[1], 16) in MASKED_DIDS

# Polestar/Volvo/Geely WMIs. The whole run of VIN characters goes, not just 17: a VIN straight after a copy of
# its own first characters used to match from the copy and leave the last characters of the VIN in view.
# A VIN written with separators (in its sections) is taken only when it ends in six digits, so prose that
# starts with a maker prefix stays. scripts/patterns.txt has the same prefixes; a test keeps them in step.
VIN_MAKERS = ("YSM", "LPS", "LRW", "YV1", "YV4", "LYV", "LVY", "7JR", "L6T", "LB3")
VIN_LIKE = re.compile(r"(?:%s)(?:[A-HJ-NPR-Z0-9]{14,}|(?:[ ._-]?[A-HJ-NPR-Z0-9]){8}(?:[ ._-]?\d){6})"
                      % "|".join(VIN_MAKERS), re.I)
LONG_NUMBER = re.compile(r"\d(?:[ .-]?\d){9,}")  # ICCID, IMEI, phone numbers, serials; separators allowed
# Android build IDs (AAG5.251031.001, SAG3.230621.002): public release names, owner 2026-11-25; kept out of LONG_NUMBER
# Not exempt when digits join it across a separator (the whole run is then masked as before).
ANDROID_BUILD = re.compile(r"(?<![\w.])(?<!\d[ -])[A-Z]{2,3}\d[A-Z]?\.\d{6}\.\d{3}(?!\w|\.\w|[ .-]?\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+[1-9][0-9]{1,2}[ -]?[0-9]{2,4}[ -]?[0-9]{3,4}[ -]?[0-9]{3,4}")

PRINTABLE_RUN = re.compile(rb"[\x20-\x7e]{4,}")
HEX_RUN = re.compile(rb"(?:[0-9a-fA-F]{2}){4,}")
OTHER_DIGITS = re.compile(r"[^\W0-9\uff10-\uff19_\D]")  # a decimal digit, not ASCII or full-width
FAILURE_TEXT = re.compile(r"(?:NRC|NACK) [0-9a-fA-F]{2}|no response")


# DIDs that carry identifiers next to public part numbers. ED20 and EDA0 are tagged identity records: a run of
# [DID number, value] fields holding the same values the module gives for those DIDs on their own, among them a copy
# of F18C (4 bytes) and, on six modules, of F13F. F13F is a count byte and 12-byte entries, unit-specific and mostly
# 12 ASCII digits (what they identify is not known; treated as serials). Only those identifier bytes are replaced
# when a value is stored; tags, lengths and part numbers stay byte for byte.
EMBEDDED_ID_DIDS = {0xED20, 0xEDA0, 0xF13F}
# Leftover reply buffers (1201:FEFF, 1023:FD86, 1A01:440B, 1A01:4123): pieces of other replies of the module at no
# fixed place, so they can hold identifiers (F13F entries, F18C, F114, the TPMS IDs). The whole value is replaced when
# stored, so only "same or different" is left. By DID code: no other module answers these four (docs/did-map.csv).
BUFFER_DIDS = {0x4123, 0x440B, 0xFD86, 0xFEFF}
# Field layouts seen on all 45 modules (2026-11-10 to 2026-12-18): value length per tag, and for the counted tags
# the entry length after a one-byte count.
_FIXED_FIELDS = {0xF1A0: 8, 0xF1AA: 8, 0xF1AB: 8, 0xF18C: 4, 0xF120: 7, 0xF12A: 7, 0xF12B: 7}
_COUNTED_FIELDS = {0xF1AE: 8, 0xF12E: 7, 0xF13F: 12}
_SERIAL_TAG, _ENTRIES_TAG, _SERIAL_LEN, _ENTRY_LEN = b"\xf1\x8c", b"\xf1\x3f", 4, 12


def identifier_key(key: str) -> bool:
    """True for a "MOD:DID" whose values the offline analyses never read out: private keys, and on every module the
    DIDs that carry a serial inside a longer value (a word cut out of one would print it as a number)."""
    return private_key(key) or int(key.split(":")[1], 16) in EMBEDDED_ID_DIDS


KEY_FILE = ("local", "privacy-key")  # under the project root; local/ is never tracked, exported or published

_keys: dict[str, bytes] = {}
_warned: set[str] = set()


def _key_path() -> str:
    return os.path.join(os.environ.get("P4_ROOT", os.getcwd()), *KEY_FILE)


def _read_key(path: str) -> bytes | None:
    with open(path) as f:
        text = f.read().strip()
    return bytes.fromhex(text) if re.fullmatch(r"[0-9a-f]{64}", text) else None


def _sync_dir(folder: str) -> None:
    """Flush a folder's entries to disk. Never raises: the key is in place either way, and the caller would treat
    any error as "no key" and store zeros. A file system that cannot fsync a folder is silent; any other failure
    is reported, since the key might then not survive a power cut."""
    try:
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as e:
        if e.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EROFS):
            print(f"warning: cannot flush {folder} ({e}); the privacy key may not survive a power cut", file=sys.stderr)


def _create_key(path: str) -> bytes | None:
    """Make the key file and return the key in it. The key is written to a temporary file first and linked into
    place, so the file never exists empty or half written; if another p4 got there first, its key is the one read."""
    folder = os.path.dirname(path)
    try:
        os.mkdir(folder)  # local/ only: a project root that does not exist is an error, not something to create
        _sync_dir(os.path.dirname(folder))
    except FileExistsError:
        pass
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".privacy-key.")  # mode 0600
    try:
        fresh = secrets.token_bytes(32)
        with os.fdopen(fd, "w") as f:
            f.write(fresh.hex() + "\n")
            f.flush()
            os.fsync(f.fileno())  # a power cut after the link must not leave an empty key
        try:
            os.link(tmp, path)
        except FileExistsError:
            return _read_key(path)
        _sync_dir(folder)  # and the name itself: otherwise a power cut could lose the key and a new one be made
        return fresh
    finally:
        try:
            os.unlink(tmp)
        except OSError:  # the key is in place (or not) either way; a leftover temporary file changes nothing
            pass


def hides_text(did: int) -> bool:
    """True for a DID whose readable text is never printed or stored next to its value: the masked DIDs and the
    ones with identifiers inside them (the text would be a second, unmasked copy)."""
    return did in MASKED_DIDS or did in EMBEDDED_ID_DIDS or did in BUFFER_DIDS


def stand_in_key() -> bytes | None:
    """This install's secret for identifier stand-ins, made on first use. None when it cannot be read or created
    (the caller then writes zeros): never raises, so a running watch keeps going."""
    path = _key_path()
    if path in _keys:
        return _keys[path]
    key, why = None, "is not a 64-digit hex key"
    try:
        try:
            key = _read_key(path)
        except FileNotFoundError:
            key = _create_key(path)
    except (OSError, ValueError) as e:
        why = "cannot be read or created (%s)" % e
    if key is None:
        if path not in _warned:
            _warned.add(path)
            print("warning: %s %s; identifiers inside ED20, EDA0 and F13F, the private bytes of partly private replies, and FEFF, FD86, 440B and 4123, are stored as zeros" % (path, why),
                  file=sys.stderr)
        return None
    _keys[path] = key
    return key


def _walk_fields(payload: bytes) -> list[tuple[int, int, int]] | None:
    """(tag, value offset, value length) for a tagged identity record, or None when it is not exactly a run of
    known fields."""
    out, i = [], 0
    while i < len(payload):
        tag = int.from_bytes(payload[i:i + 2], "big")
        i += 2
        if tag in _FIXED_FIELDS:
            n = _FIXED_FIELDS[tag]
        elif tag in _COUNTED_FIELDS and i < len(payload):
            n = 1 + payload[i] * _COUNTED_FIELDS[tag]
        else:
            return None
        if i + n > len(payload):
            return None
        out.append((tag, i, n))
        i += n
    return out


def _entry_spans(start: int, end: int) -> list[tuple[int, int]]:
    return [(a, min(a + _ENTRY_LEN, end)) for a in range(start, end, _ENTRY_LEN)]


def _id_spans(did: int, payload: bytes) -> list[tuple[int, int]]:
    """Byte ranges of `payload` that hold an identifier: the F18C copy and each F13F entry."""
    if not payload:
        return []
    if did == 0xF13F:
        if len(payload) == 1 + payload[0] * _ENTRY_LEN:
            return _entry_spans(1, len(payload))
        return _entry_spans(0, len(payload))  # not the known layout: nothing in it is kept
    fields = _walk_fields(payload)
    spans: list[tuple[int, int]] = []
    if fields is not None:
        for tag, off, n in fields:
            if tag == 0xF18C:
                spans.append((off, off + n))
            elif tag == 0xF13F:
                spans += _entry_spans(off + 1, off + n)
        return spans
    # A layout not seen before (new field, cut-short record): find the two tags by their bytes instead. Every
    # place the tag bytes occur counts, also inside what an earlier match took for a value: bytes that only look
    # like a tag must not hide the real one. That can replace more than the identifier, never less.
    for i in range(len(payload) - 1):
        pair, at = payload[i:i + 2], i + 2
        if pair == _SERIAL_TAG:
            spans.append((at, min(at + _SERIAL_LEN, len(payload))))
        elif pair == _ENTRIES_TAG:
            # The count byte is not trusted here: a count that does not match the entries is one reason the walk
            # failed, so everything after it goes.
            spans += _entry_spans(at + 1, len(payload))
    merged: list[tuple[int, int]] = []
    for a, b in sorted(s for s in spans if s[0] < s[1]):
        if merged and a < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def mask_embedded(did: int, payload: bytes, key: bytes | None) -> bytes:
    """`payload` with each identifier inside it replaced, same length. With a key the replacement is a stand-in:
    HMAC-SHA256 of the identifier cut to its length, so equal identifiers stay equal and different ones stay
    different (as far as the length allows) without the value being recoverable from the stored file. Without a
    key it is zeros."""
    out = bytearray(payload)
    for a, b in _id_spans(did, payload):
        if key is None or b - a > hashlib.sha256().digest_size:
            out[a:b] = bytes(b - a)
        else:
            out[a:b] = hmac.new(key, payload[a:b], hashlib.sha256).digest()[:b - a]
    return bytes(out)


def _buffer_stand_in(payload: bytes, key: bytes | None) -> bytes:
    """A keyed stand-in for a whole value of any length (one HMAC-SHA256 block per 32 bytes); zeros without a key."""
    if key is None:
        return bytes(len(payload))
    seed = hmac.new(key, payload, hashlib.sha256).digest()
    blocks = (hmac.new(key, seed + i.to_bytes(4, "big"), hashlib.sha256).digest() for i in range(len(payload) // 32 + 1))
    return b"".join(blocks)[:len(payload)]


def _hidden_spans(rule: tuple, payload: bytes) -> list[tuple[int, int]]:
    """Byte ranges of a PARTLY_PRIVATE reply that are hidden, without the ones that are empty (all zeros)."""
    n = len(payload)
    if rule[0] == "ids":
        spans = [(a, min(a + _ID_LEN, n)) for a in rule[1]]
        # one that overlaps a fixed place (an ID that sits a byte or two further on) is hidden to its own end too
        spans += [m.span(1) for m in _ID_TEXT.finditer(payload)]
    else:
        _, size, kept = rule
        if n != size or not all(32 <= c < 127 for a, b in kept for c in payload[a:b]):
            spans = [(0, n)]
        else:
            edges = [0, *(x for ab in kept for x in ab), n]
            spans = list(zip(edges[::2], edges[1::2]))
    merged: list[tuple[int, int]] = []
    for a, b in sorted(s for s in spans if s[0] < s[1]):
        if merged and a < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return [(a, b) for a, b in merged if any(payload[a:b])]


def partly_private(key: str) -> bool:
    """True for a "MOD:DID" of which some bytes are private and the rest is an ordinary reading."""
    return key.upper() in PARTLY_PRIVATE


def hidden_note(key: str) -> str:
    """One line for a command that was asked about a partly private "MOD:DID": without it, "it never changed" would be wrong."""
    rule = PARTLY_PRIVATE[key.upper()]
    where = ("bytes " + " and ".join("%d-%d" % (a, a + _ID_LEN - 1) for a in rule[1]) if rule[0] == "ids"
             else "all but bytes " + ", ".join("%d-%d" % (a, b - 1) for a, b in rule[2]))
    return "%s: %s are private and given as zeros; a change in them alone is not shown, or shows the same value on both sides (docs/private-data.md)" % (key.upper(), where)


def withheld_key(key: str) -> bool:
    """True when any byte of the "MOD:DID" is private: its raw reply is not shown, and a test read of it is not asked."""
    return private_key(key) or partly_private(key) or hides_text(int(key.split(":")[1], 16))


def screen_partly(key: str, value: str) -> str:
    """A saved value of "MOD:DID" with the private bytes of a PARTLY_PRIVATE reply as zeros, whether the file holds the real bytes (runs/
    saved before this was added on 2027-01-01) or stand-ins. Every other DID, and a failed read, is given back as it is."""
    rule = PARTLY_PRIVATE.get(key.upper())
    if rule is None or FAILURE_TEXT.fullmatch(value):
        return value
    try:
        out = bytearray.fromhex(value)
    except ValueError:  # cut short while it was written: nothing of it is kept
        return "00" * ((len(value) + 1) // 2)
    for a, b in _hidden_spans(rule, bytes(out)):
        out[a:b] = bytes(b - a)
    return out.hex()


_KEYED = re.compile(r"(?<![0-9A-Fa-f])([0-9A-F]{4}:[0-9A-F]{4}) ")
_LOGGED = re.compile(r"(?:NRC|NACK) [0-9a-fA-F]{2}\b|\b[0-9a-fA-F]{2,}\b")


def screen_line(line: str) -> str:
    """A line of a watch log with its values passed through screen_partly. The decoded text of a PARTLY_PRIVATE reading is dropped."""
    m = _KEYED.search(line)
    if not m or not partly_private(m[1]):
        return line
    body = line[m.end():].rstrip("\n")
    values, remark = re.match(r"(.*?)((?: \(changing .*)?)$", body.split("  [", 1)[0], re.S).groups()  # type: ignore[union-attr]
    shown = _LOGGED.sub(lambda v: screen_partly(m[1], v[0]), values)
    return line[:m.end()] + shown + remark + ("\n" if line.endswith("\n") else "")


def screen_value(key: str, value: str) -> str:
    """A logged value of "MOD:DID" as the offline commands print it: private readings are not shown, and identifiers
    inside other values are zeros (runs/ from before 2026-12-18 hold them as read). A failed read is not a value."""
    if FAILURE_TEXT.fullmatch(value):
        return value
    if private_key(key):
        return "[private]"
    if partly_private(key):
        return screen_partly(key, value)
    return export_value(int(key.split(":")[1], 16), value)


def screen_change(key: str, rest: str) -> str:
    """What follows the key (and CHANGE) on a watch line, "old -> new  [decoded]", as it may be shown. For a private
    reading or one with identifiers inside, the decoded text and any remark are dropped."""
    if partly_private(key):
        return screen_line("%s %s" % (key, rest))[len(key) + 1:]
    if not identifier_key(key):
        return rest
    values = re.split(r"\s+[\[(]", rest, maxsplit=1)[0]
    return " -> ".join(screen_value(key, v) for v in values.split(" -> "))


def export_value(did: int, hexdata: str) -> str:
    """A stored value as `p4 export` gives it out: identifiers inside ED20, EDA0 and F13F as zeros, whether the
    stored copy holds the real value (runs/ from before 2026-12-18) or a stand-in."""
    if did not in EMBEDDED_ID_DIDS and did not in BUFFER_DIDS:
        return hexdata
    if did in BUFFER_DIDS:
        return "00" * (len(hexdata) // 2)
    try:
        raw = bytes.fromhex(hexdata)
        if did != 0xF13F and _walk_fields(raw) is None:
            # Not a plain run of known fields. When such a value was saved, the stand-ins may have covered the
            # bytes of a tag, so the fields cannot be found again: nothing after the first tag is given out, and
            # nothing at all when there is no tag.
            at = [x + 2 for x in (raw.find(_SERIAL_TAG), raw.find(_ENTRIES_TAG)) if x >= 0]
            keep = min(at) if at else 0
            return (raw[:keep] + bytes(len(raw) - keep)).hex()
        return mask_embedded(did, raw, None).hex()
    except ValueError:
        return "00" * (len(hexdata) // 2)


def stored_value(did: int, payload: bytes, module: int | None = None) -> str:
    """Hex of a DID value as written to runs/ and logs. Masked DIDs are recorded as zeros of the same length;
    the identifiers inside ED20, EDA0 and F13F, and the private bytes of PARTLY_PRIVATE replies, as stand-ins (zeros when this
    install's key is unavailable). Without `module` a DID that is partly private on any module is treated as that one.
    For a payload as read from the car only: a value that already went through here must not be passed again
    (the stand-ins would be replaced a second time and no longer compare with the stored ones)."""
    if did in MASKED_DIDS:
        return "00" * len(payload)
    if did in BUFFER_DIDS:
        return _buffer_stand_in(payload, stand_in_key()).hex()
    if did in EMBEDDED_ID_DIDS and _id_spans(did, payload):  # no identifier in it: no key needed or made
        return mask_embedded(did, payload, stand_in_key()).hex()
    code = "%04X" % did
    rule = (PARTLY_PRIVATE.get("%04X:%s" % (module, code)) if module is not None
            else next((r for k, r in PARTLY_PRIVATE.items() if k[5:] == code), None))
    if rule is not None and (spans := _hidden_spans(rule, payload)):
        out, secret = bytearray(payload), stand_in_key()
        for a, b in spans:
            out[a:b] = bytes(b - a)
            # Stand-ins only where screen_partly finds them again: an ID found by its text is no longer text once it is replaced.
            for c, d in (((x, x + _ID_LEN) for x in rule[1]) if rule[0] == "ids" else ((a, b),)):
                c, d = max(a, c), min(b, d)
                if c < d and any(payload[c:d]):
                    out[c:d] = _buffer_stand_in(payload[c:d], secret)
        return out.hex()
    return payload.hex()


def mask(s: str) -> str:
    """Hide every identifier class we know about, in a stable order (VIN before numbers)."""
    s = VIN_LIKE.sub("[VIN hidden]", s)
    s = EMAIL.sub("[email hidden]", s)
    s = PHONE.sub("[phone hidden]", s)
    out, last = [], 0
    for m in ANDROID_BUILD.finditer(s):
        out += [LONG_NUMBER.sub("[number hidden]", s[last:m.start()]), m.group()]
        last = m.end()
    return "".join(out) + LONG_NUMBER.sub("[number hidden]", s[last:])


def utf16_ascii(raw: bytes) -> bytes:
    """UTF-16LE ASCII text ('S\\0W\\0...'): every odd byte is 0x00, so keep just the even ones. Tested on
    the payload as-is and stripped of padding, so trailing padding cannot shift the byte lanes."""
    for data in (raw, raw.strip(b"\x00\xff\x20")):
        if len(data) >= 8:
            even, odd = data[0::2], data[1::2]
            if sum(c == 0 for c in odd) / len(odd) >= 0.9 and sum(32 <= c < 127 for c in even) / len(even) >= 0.9:
                return even
    return raw


def hexwrapped(raw: bytes) -> bytes:
    """DIDs that store text as an ASCII hex string ('424f4f54...' = 'BOOT...'): unwrap the inner text."""
    if len(raw) >= 8 and len(raw) % 2 == 0 and all(c in b"0123456789abcdefABCDEF" for c in raw):
        inner = bytes.fromhex(raw.decode())
        if len(inner) >= 4 and all(32 <= c < 127 for c in inner):
            return inner
    return raw


def readable_text(hexdata: str) -> str:
    """Printable text in a DID value with identifiers masked, or '' if the value isn't mostly text.

    Plain ASCII, UTF-16LE ('S\\0W\\0...') and ASCII-hex-wrapped ('424f4f54...' = 'BOOT...') payloads all reach
    the same masking: VIN-like strings, email addresses, phone numbers and any run of 10+ digits (spaces, dots
    or dashes allowed between them; Android build IDs such as AAG5.251031.001 excepted) are hidden, so the output can go into a web search. Wider than
    scripts/prepublish-check.sh on purpose.
    """
    try:
        raw = bytes.fromhex(hexdata)
    except ValueError:
        return ""
    # Unwrap order: UTF-16LE first, then hex-unwrap — hexwrapped only fires on all-hex-digit payloads,
    # so it cannot re-transform UTF-16 output. utf16_ascii tests both the raw lanes and the stripped
    # payload, so NUL/FF/space padding cannot shift the even/odd byte lanes.
    raw = hexwrapped(utf16_ascii(raw)).strip(b"\x00\xff\x20")
    if len(raw) < 4 or sum(1 for c in raw if 32 <= c < 127) / len(raw) < 0.9:
        return ""
    s = "".join(chr(c) if 32 <= c < 127 else "." for c in raw)
    if not re.search(r"[A-Za-z0-9]{3}", s):
        return ""
    return mask(s)


def _utf16_runs(raw: bytes, min_len: int) -> list[str]:
    """Printable runs in UTF-16LE/BE text, only when the payload really looks like UTF-16 lanes."""
    out: list[str] = []
    for endian, zero_lane in (("utf-16-le", raw[1::2]), ("utf-16-be", raw[0::2])):
        if len(zero_lane) < 4 or sum(c == 0 for c in zero_lane) / len(zero_lane) < 0.5:
            continue
        try:
            text = raw.decode(endian, errors="replace")
        except (LookupError, UnicodeError):
            continue
        for run in re.findall(r"[ -~]{%d,}" % min_len, text):
            out.append(run)
    return out


def _hex_runs(raw: bytes, min_len: int) -> list[str]:
    """Text stored as an ASCII hex string inside a larger binary value ('...48454c4c4f...')."""
    out: list[str] = []
    for m in HEX_RUN.finditer(raw):
        digits = m.group()
        if len(digits) % 2:
            digits = digits[:-1]
        try:
            inner = bytes.fromhex(digits.decode())
        except ValueError:
            continue
        if len(inner) >= min_len and sum(1 for c in inner if 32 <= c < 127) / len(inner) >= 0.9:
            out.extend(r.group().decode("ascii") for r in PRINTABLE_RUN.finditer(inner))
    return out


def _raw_runs(raw: bytes, min_len: int) -> list[str]:
    """Unmasked printable runs: plain ASCII, UTF-16LE/BE and hex-wrapped text anywhere in a payload."""
    return ([m.group().decode("ascii") for m in PRINTABLE_RUN.finditer(raw)]
            + _utf16_runs(raw, min_len) + _hex_runs(raw, min_len))


def decodes_to_identifier(hexdata: str) -> bool:
    """True when any text this value decodes to would be changed by `mask`: an identifier carried as text in a DID
    that is not on the private lists. It reads what `readable_text` and `readable_runs` read, before masking, and
    also UTF-16 text at any offset or in any share of the value. Fails closed: a value that is not hex, nor a
    watch's `NRC xx`, `NACK xx` or `no response`, counts as holding one."""
    try:
        raw = bytes.fromhex(hexdata)
    except ValueError:
        return not FAILURE_TEXT.fullmatch(hexdata)
    whole = hexwrapped(utf16_ascii(raw)).strip(b"\x00\xff\x20")
    texts = _raw_runs(raw, 4)
    if whole and sum(1 for c in whole if 32 <= c < 127) / len(whole) >= 0.9:  # the whole-text reading, as readable_text
        texts.append("".join(chr(c) if 32 <= c < 127 else "." for c in whole))
    # UTF-16 text at any byte offset and in any share of the payload (_utf16_runs needs half a lane of zeros), whole
    # and not split into ASCII runs, so an email with non-ASCII letters or full-width digits is matched too.
    # Digits of other scripts become "." (a table of 16-bit values 0x0E50-0x0E59, such as cell voltages of about
    # 3.66 V, reads as Thai digits).
    texts += [OTHER_DIGITS.sub(".", raw[k:].decode(enc, errors="replace"))
              for enc in ("utf-16-le", "utf-16-be") for k in (0, 1)]
    # UTF-8 text (non-ASCII letters and digits). Its digits of other scripts are kept for the mask: a table of
    # 16-bit words such as 0xD9A5 reads the same as Arabic-Indic digits, and such a value is hidden rather than
    # risk showing an identifier (none of the values logged to 2026-12-19 is).
    texts.append(raw.decode("utf-8", errors="replace"))
    return any(mask(t) != t for t in texts)


def readable_runs(hexdata: str, min_len: int = 4) -> list[str]:
    """Every printable text run anywhere in a DID value, masked and de-duplicated.

    Unlike `readable_text`, this finds text after a binary header or in the middle of a
    struct, and handles UTF-16LE/BE and hex-wrapped text inside larger payloads. It is the
    fallback used by `p4 strings` and the status site when the whole payload is not text.
    """
    try:
        raw = bytes.fromhex(hexdata)
    except ValueError:
        return []
    runs = _raw_runs(raw, min_len)
    out: list[str] = []
    for run in runs:
        run = run.strip()
        if len(run) < min_len or not re.search(r"[A-Za-z0-9]{3}", run):
            continue
        masked = mask(run)
        if masked not in out:
            out.append(masked)
    return out


def text_of(hexdata: str) -> str:
    """One display string: the whole-payload reading when it is text, else the runs found inside."""
    whole = readable_text(hexdata)
    if whole:
        return whole
    return " | ".join(readable_runs(hexdata))
