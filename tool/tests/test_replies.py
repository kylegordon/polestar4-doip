"""scripts/replies.py: the report of every byte, and the check that a write-up says what the replies hold. Every value here is made up."""
import importlib.util
import json
import random
import re
import shutil
import sys
import time
from pathlib import Path

import pytest

from test_relate import DAY, log

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("replies", ROOT / "scripts/replies.py")
assert spec and spec.loader
replies = importlib.util.module_from_spec(spec)
sys.modules["replies"] = replies
spec.loader.exec_module(replies)

KEY, TWIN, FAR = "1601:AAAA", "1A01:BBBB", "1314:AAAA"
CLOCK = 0x16000000
VIN = "YSMABCDE" + "FGH123456"      # made up, like every number here; in halves for scripts/prepublish-check.sh
UUID = "9f3ac071-8e5d-24b6-e147-0bd895fc6a33"
NAMES = ["ALPHA-ONE", "BRAVO-TWO", "DELTA-SIX", "GAMMA-TEN", "KAPPA-NINE", "OMEGA-FIVE"]
RANDOM = "9f3ac0718e5d24b6e1470bd895fc6a33"
OTHER, THIRD = "c81d73e90b5fa2468ed13c97f5602ab4", "5ec2197fb40ad36891e72c8b0f64dd35"
KEYED = "".join("%s%08x" % (x, CLOCK - 7000 * i) for i, x in enumerate((RANDOM, OTHER, THIRD), 1))      # a key, then a stamp
LOG = "".join("%02x%08x" % (4 + i % 3, CLOCK - 7000 * i) for i in range(1, 6))
SETTLE = " | to settle: another car"


@pytest.fixture
def go(root, capsys, monkeypatch):
    """go(values, argv, note, findings): one snapshot of these values; returns (exit code, output)."""
    def run(values, *argv, note=None, findings=""):
        d = root / "runs" / "2025-03-10"
        d.mkdir(parents=True, exist_ok=True)
        (d / "snap-a.json").write_text(json.dumps({"t": "2025-03-10T10:00:00+00:00", "values": {"1001:DD00": "%08x" % CLOCK, **values}}))
        (root / "docs").mkdir(exist_ok=True)
        (root / "docs/findings.md").write_text("# F\n\n## 1601 Brakes\n\n%s\n\n## 1602 Other\n\n- `AAAA`: another module's line\n" % findings)
        (root / "local/next").mkdir(parents=True, exist_ok=True)
        (root / "local/next/unexplained.tsv").write_text("" if note is None else "2025-03-11\t%s\tseen: %s%s\n" % (KEY, note, SETTLE))
        code = replies.main(["--root", str(root), *argv])
        return code, capsys.readouterr().out
    return run


@pytest.fixture
def check(go, root):
    """The complaints about one write-up of KEY; "" when it passes."""
    def run(values, note=None, findings=""):
        (root / "keys").write_text(KEY + "\n")
        code, out = go(values, "--check", str(root / "keys"), note=note, findings=findings)
        assert code == (3 if out else 0)
        return out.partition("\t")[2].strip()
    return run


TEXT = "0a01" + b"CAMERA-LEFT".hex() + "00" * 287
@pytest.mark.parametrize("values, bad, says, good", [
    ({KEY: TEXT}, "300 bytes, one value, text at places", "text is not quoted", 'bytes 0-1 a number, then "CAMERA-LEFT", then zeros'),
    ({KEY: b"? at\n".hex() + "00" * 295}, "300 bytes, one value, text at places", "text is not quoted", '300 bytes: the text "? at" and zeros'),
    ({KEY: RANDOM, TWIN: RANDOM}, "16 random-looking bytes", "also in 1A01:BBBB", "16 random-looking bytes, the same as 1A01:BBBB"),
    ({KEY: RANDOM, TWIN: "00" * 90 + RANDOM}, "16 random-looking bytes, in no other DID", "also in 1A01:BBBB", "16 random-looking bytes, part of 1A01:BBBB"),
    ({KEY: RANDOM}, "16 random-looking bytes", "no other DID holds the same", "16 random-looking bytes, in no other DID"),
    ({KEY: "00" * 80, FAR: LOG}, "80 zero bytes", "filled on 1314", "80 zero bytes; a log of state and clock on 1314"),
    ({KEY: "00" * 80, FAR: LOG}, "80 zero bytes, no other module has it", "filled on 1314", "80 zero bytes; 1314 has it filled"),
    ({KEY: "00" * 80, FAR: "00" * 80}, "80 zero bytes", "no other module has it filled", "80 zero bytes, and no other module has it filled"),
    ({KEY: "ff" * 80}, "all ff", "no other module has it filled", "all ff; no other module has it"),
    ({KEY: LOG}, "25 bytes, many values", "clock stamps every 5 bytes from byte 1", "five entries of a state and a clock stamp"),
    ({KEY: RANDOM, TWIN: RANDOM}, "16 random-looking bytes, the same as on 1A01", "also in 1A01:BBBB", "random-looking, 1A01:BBBB holds the same"),
    ({KEY: RANDOM}, "16 random-looking bytes, different on every read", "no other DID holds the same", "random-looking, nowhere else"),
    ({KEY: LOG + RANDOM, TWIN: RANDOM}, "five entries of a state and a clock stamp", "also in 1A01:BBBB", "five entries with a clock stamp, then what 1A01:BBBB holds"),
    ({KEY: "01" + b"CAMERA-LEFT".hex() + "0001" + b"SUPPLIER-XYZ".hex()}, 'byte 1 on: "CAMERA-LEFT" and a private text', "not quoted (1 of 2)", 'byte 1: "CAMERA-LEFT", byte 14: "SUPPLIER-XYZ"'),
    ({KEY: VIN.encode().hex()}, "17 bytes of text", "may be an identifier", "text that reads as the VIN: private"),
    ({KEY: "0102" * 100}, "a log of 200 bytes", "does not say what is where", "records of a 2-byte number"),
    ({KEY: "0102" * 100}, "a 200-byte record of no known field", "does not say what is where", "a 2-byte number, 100 times"),
    ({KEY: RANDOM}, "random-looking, no other DID checked yet", "no other DID holds the same", "random-looking, no other DID holds it"),
    ({KEY: LOG}, "records of 5 bytes, seen 12 times", "clock stamps", "records of 5 bytes, each with a clock stamp"),
    ({KEY: RANDOM + "00" * 8 + OTHER, TWIN: RANDOM, FAR: OTHER}, "random-looking, 1A01:BBBB holds the same", "also in 1314:AAAA", "1A01:BBBB holds the first 16 bytes, 1314:AAAA the last"),
    ({KEY: KEYED, TWIN: RANDOM}, "3 records of 16 bytes and a clock stamp", "also in 1A01:BBBB", "3 records: 16 bytes, in the first those of 1A01:BBBB (no other DID holds the rest), and a clock stamp"),
    ({KEY: b"SN7F3KQ92XLM".hex()}, "a text", "may be an identifier", "a serial number, private"),
    ({KEY: b"Part SN7F3KQ92XLM".hex()}, "a text, of 1 part", "may be an identifier", "a serial number, private"),
    ({KEY: (UUID + "2026-11-18T17:07 STARTED").encode().hex()}, "a text", "may be an identifier", 'an ID, then a time and "STARTED"'),
    ({KEY: "01" + "00" * 200}, "zeros", "does not say what is where", "byte 0 is 1, the rest zero"),
    ({KEY: "20" * 80}, "all spaces", "no other module has it filled", "all spaces; no other module has it filled"),
    ({KEY: "0001".join(n.encode().hex() for n in NAMES)}, "byte 0 on: " + ", ".join('"%s"' % n for n in NAMES[:3]), "not quoted (3 of 6)",
     "byte 0 on: " + ", ".join('"%s"' % n for n in NAMES[:4])),
    ({KEY: LOG}, "the same each time, no dates", "clock stamps", "records of a state and a clock stamp"),
    ({KEY: "0501" + VIN.encode("utf-16-le").hex() + "07"}, "bytes 0-1, then more", "may be an identifier", "bytes 0-1, then the VIN"),
    ({KEY: "0001", "1601:AAAB": "0001", FAR: "0001"}, None, "no write-up", "01"),
    ({KEY: b"CAMERA-LEFT".hex()}, "a text, private", "text is not quoted", 'the text "CAMERA-LEFT"'),
    ({KEY: "0102" * 10}, "changes a lot", "20 bytes: does not say what is where", "bytes 0-1 repeat ten times"),
])
def test_a_write_up_says_what_the_reply_holds(check, values, bad, says, good):
    assert says in check(values, bad)
    assert check(values, good) == ""
    assert check(values, findings="- **Leads**: `AAAA` " + good) == ""       # a findings line counts as much as a note


def test_what_counts_as_a_write_up(check, capsys, root):
    v = {KEY: "01"}
    assert check(v) == "no write-up"                                        # 1602's line is not 1601's
    assert check(v, findings="- `AAA9`-`AAAB`: 01 in every read") == ""     # a range names the DIDs in it
    assert check(v, findings="- seen beside `1602:AAAA`") == "no write-up"
    assert check(v, findings="- `A000`-`AFFF` were all scanned") == "no write-up"
    assert check(v, findings="- 01 in `%s`" % KEY) == ""
    text = {KEY: b"SUPPLIER NAME".hex()}                                    # a point under the line belongs to it, one of another DID does not
    assert check(text, findings="- `AAAA` (maker):\n  - \"SUPPLIER NAME\"") == ""
    assert "not quoted" in check(text, findings="- `AAAA` (maker):\n  - `BBBB`: \"SUPPLIER NAME\"")
    (root / "local/next/unexplained.tsv").write_text("2025-03-11\t%s\tseen: 01\n" % KEY)
    assert replies.main(["--root", str(root), "--check"]) == 3              # nothing that would settle it
    assert "not in the form" in capsys.readouterr().out


def test_what_would_settle_it_is_not_what_was_seen(root, check, go, capsys):
    """A comparison named only as the next step was not made."""
    for values, seen, settle in (({KEY: RANDOM, TWIN: RANDOM}, "random", "compare with 1A01:BBBB"), ({KEY: "00" * 80, FAR: LOG}, "80 zero bytes", "compare with 1314"),
                                 ({KEY: "0102" * 100}, "changes", "read bytes 0-3 while charging"), ({KEY: RANDOM}, "random", "see that no other DID holds the same")):
        go(values, KEY)
        (root / "local/next/unexplained.tsv").write_text("2025-03-11\t%s\tseen: %s | to settle: %s\n" % (KEY, seen, settle))
        assert replies.main(["--root", str(root), "--check"]) == 3, seen


@pytest.mark.parametrize("value, note", [
    (VIN[:9].encode().hex() + "00" * 5 + VIN[9:].encode().hex(), "bytes 0-8 and 14-21: the VIN in two fields, private"),
    (b"SN-4471-8823".hex(), "the unit's serial, private"),
    (RANDOM, "random-looking; no other DID holds the same. Its meaning is not known yet"),
    (b"BOOTLOADER\0APPLICATION\0".hex(), 'the texts "BOOTLOADER" and "APPLICATION"'),
    ("000000" + RANDOM + "00", "random-looking; no other DID holds the same"),
])
def test_a_good_write_up_passes(check, value, note):
    assert check({KEY: value}, note) == ""


def test_no_packed_number_gets_out_in_any_layout():
    """Made-up 15-digit numbers, packed in each way, beside text, zeros and other bytes."""
    rng, tried = random.Random(2), 0
    for _ in range(3000):
        n = "35" + "".join(rng.choice("123456789") for _ in range(13))
        if rng.random() < .3:
            k = rng.choice((4, 6, 8, 10, 12))
            n = n[:k] + "00" + n[k + 2:]
        swapped = "".join(y + x for x, y in zip((n + "f")[::2], (n + "f")[1::2]))
        for form in (n + "f", "0" + n, n + "8", swapped, "08" + n[0] + "a" + "".join(y + x for x, y in zip(n[1::2], n[2::2]))):
            b = bytes.fromhex(form)
            if len(set(b)) < 7 or len(re.findall(rb"[0-9A-Z a-z]", b)) > 4:      # the limit packed() names
                continue
            tried += 1
            value = rng.choice(("", "00", "0000000000", b"TCAM    ".hex(), b"TCAM02".hex(), "ff01")) + form + rng.choice(("", "00", "00000000", b"TCAM02".hex(), b"VERSION 12".hex(), "ff"))
            out = "\n".join(replies.show(value, []) + replies.texts_of(value))
            flat = re.sub(r"[^0-9a-f]", "", re.sub(r'"([^"]*)"', lambda m: m[1].encode().hex(), out))
            assert form[4:12] not in flat and form[-10:-2] not in flat, (form, value, out)
            whole = bytes.fromhex(value)
            assert not replies.dates_in(bytes(0 if i in replies.packed(whole) else c for i, c in enumerate(whole))), value
    assert tried > 8000


def test_a_packed_date_and_time_is_not_taken_for_one(go):
    assert "2026-11-23 (packed digits)" in go({KEY: "20261123" + "14053000"}, KEY)[1] and "2026-11-23" in go({KEY: "00202611" + "23140530"}, KEY)[1]


def test_bytes_near_the_clock_are_quick():
    start = time.monotonic()
    assert replies.stamps_of(bytes(0x0F + i % 3 for i in range(4096)), 0x12000000) is None and time.monotonic() - start < 5


def test_a_table_in_no_order_is_no_clock_log():
    rng = random.Random(1)
    seen = [replies.stamps_of(b"".join(rng.randrange(CLOCK - 50 * 864000, CLOCK).to_bytes(4, "big") + bytes(pad) for _ in range(n)), CLOCK)
            for n in (12, 20, 40) for pad in (0, 4) for _ in range(20)]
    assert sum(x is not None for x in seen) <= 2, seen


def test_a_long_reply_of_one_stamp_is_quick():
    start = time.monotonic()
    assert replies.stamps_of((CLOCK.to_bytes(4, "big") + bytes(4)) * 512, CLOCK) is None
    assert time.monotonic() - start < 5


def test_a_word_beside_a_length_is_shown(go):
    assert '"acDesignBase_pqrCdefXyz"' in go({KEY: "000000000000" + b"acDesignBase_pqrCdefXyz".hex() + "00"}, KEY)[1]
    assert '"BASE1234"' in go({KEY: "08" + b"BASE1234".hex() + "0000"}, KEY)[1]


@pytest.mark.parametrize("value", [
    "".join("%08x0102ff03" % (CLOCK - x) for x in (1000, 900, 800, 5000, 4000, 3000)),                 # it went round once
    "".join("%08x%08x" % (CLOCK - 9000 * i + 20000, CLOCK - 9000 * i) for i in range(8, 2, -1)),            # last and first seen, overlapping
    "".join("%08x%08x01020304" % (CLOCK - 9000 * i, CLOCK - 9000 * i + 600) for i in range(6, 0, -1)),   # a start and an end
])
def test_other_clock_logs_are_seen(check, value):
    assert "clock stamps" in check({KEY: value}, "6 records, rising numbers")


def test_a_twin_in_the_same_module_needs_no_module_name(check):
    assert check({KEY: RANDOM, "1601:BBBB": RANDOM}, findings="- `AAAA`: 16 random-looking bytes, the same as `BBBB`") == ""


def test_numbers_are_not_taken_for_clock_stamps(root, check):
    """A table near the clock's first byte, and small counts beside a clock that began lately."""
    table = "".join("%04x" % (0x1400 + 37 * i % 251) for i in range(8))
    assert "stamps" not in check({KEY: table}, "x") and "stamps" not in check({KEY: "0000000500000046000000c8", "1601:DD00": "000f0000"}, "x")
    assert "stamps" in check({KEY: "".join("01%08x" % (0xE0000 - 99 * i) for i in range(5)), "1601:DD00": "000f0000"}, "x")


def test_the_newest_note_counts(root, go, capsys):
    go({KEY: RANDOM}, KEY)
    f = root / "local/next/unexplained.tsv"
    f.write_text("a\t%s\tseen: 16 random-looking bytes, in no other DID%s\nb\t%s\tseen: 16 random-looking bytes%s\n" % (KEY, SETTLE, KEY, SETTLE))
    assert replies.main(["--root", str(root), "--check"]) == 3


def test_a_private_did_is_judged_by_its_wording(check):
    """Its values are not in the index, so the twin cannot be looked up: the note has to speak of the comparison."""
    def says(note):
        return "; ".join(replies.lacking("1011:FD50", None, "seen: " + note + SETTLE, []))
    assert "not compared" in says("32 random-looking bytes")
    assert says("32 random-looking bytes, the same as 1023:D973") == ""
    assert "not quoted" in says("300 bytes, text at places")
    assert "no readable reply" in check({}, "01 in every read")             # any other DID has to have a reply


def test_a_number_that_spells_something_now_and_then_is_not_text(root, check):
    d = root / "runs" / "2025-03-09"
    d.mkdir(parents=True)
    for i in range(8):
        (d / ("snap-%d.json" % i)).write_text(json.dumps({"t": "2025-03-09T10:0%d:00+00:00" % i, "values": {KEY: "3%d3%d3132" % (i, i)}}))
    assert check({KEY: "00000001"}, "a 4-byte number, moves all the time") == ""


def test_the_report_accounts_for_every_byte_and_hides_what_is_private(go):
    vin = VIN
    code, out = go({KEY: "0102" + b"HELLO".hex() + "00" * 200 + "7f", "1601:AAAB": RANDOM, TWIN: RANDOM, "1601:AAAC": "05" + vin.encode().hex() + "99",
                    "1601:AAAD": LOG, "1601:AAAE": "00" * 5, "1314:AAAE": "01" * 5}, "1601")
    assert code == 0
    assert '       2  "HELLO"' in out and "200 x 00" in out and "     207  7f" in out.replace("       207", "     207")
    assert RANDOM not in out and "random-looking: bytes 0-15; also in: 1A01:BBBB" in out
    assert vin not in out and vin.encode().hex() not in out and "[VIN hidden]" in out
    assert "car clock stamps: 5, every 5 bytes from byte 1" in out and "2025-03-10 09:48:20" in out
    assert "same DID on: 1314 filled" in out
    assert "5 DIDs of 1 snapshots" in out


def test_values_left_out_are_counted(root, go):
    d = root / "runs" / "2025-03-09"
    d.mkdir(parents=True)
    for i in range(4):
        (d / ("snap-%d.json" % i)).write_text(json.dumps({"t": "2025-03-09T10:0%d:00+00:00" % i, "values": {KEY: "0%d00" % i}}))
    _, out = go({KEY: "0400"}, KEY, "--values", "2")
    assert "3 more value(s) not printed: --values 5" in out and "0 (00-04)" in out


def several(root, values, other=None):
    d = root / "runs" / "2025-03-09"
    d.mkdir(parents=True, exist_ok=True)
    for i, v in enumerate(values):
        (d / ("snap-%02d.json" % i)).write_text(json.dumps({"t": "2025-03-09T10:%02d:00+00:00" % i, "values": {KEY: v, **(other or {})}}))


def test_a_fixed_value_in_a_reply_that_grows_is_still_compared(root, check):
    several(root, [RANDOM + "01" * i for i in range(6)], {TWIN: RANDOM})
    assert "also in 1A01:BBBB" in check({}, "bytes 16 on grow in number")


def test_a_reading_that_moves_has_to_be_placed(root, check):
    """Six packed numbers look random in each read, but are no identifier: the note says which bytes are what."""
    several(root, ["".join("%04x" % (k * 4801 + i * 977 + 311 & 65535) for k in range(1, 7)) for i in range(8)])
    assert "does not say what is where" in check({}, "moves")
    assert check({}, "six 2-byte numbers") == ""


def test_an_empty_read_does_not_hide_a_fixed_value(root, check):
    several(root, [RANDOM + "%06x" % i for i in range(6)] + ["00" * 19], {TWIN: RANDOM})
    assert "also in 1A01:BBBB" in check({}, "bytes 16-18 count up")


def pieces(value, n=4):
    """Every n bytes in a row of a value: none may be in a report."""
    return [value[i:i + 2 * n] for i in range(0, len(value) - 2 * n + 1, 2)]


@pytest.mark.parametrize("values, secret", [
    ([RANDOM + "%06x" % i for i in range(6)], RANDOM),                              # beside a counter
    ([RANDOM[2 * i:] + RANDOM[:2 * i] for i in range(7)], RANDOM),                  # another each time
    ([KEYED], RANDOM),
    ([RANDOM.encode().hex()], RANDOM.encode().hex()),                               # a key as text
    (["01" + VIN[:8].encode().hex() + "00" + VIN[8:].encode().hex()], VIN[:8].encode().hex()),       # split in two fields
    ([UUID.encode().hex()], UUID.encode().hex()),
    (["02" + b"qZ7xR2mK9vB4nT6wY1pL8sD3".hex()], b"qZ7xR2mK9vB4nT6wY1pL8sD3".hex()),
    (["353261704895127f"], "353261704895127f"),                                     # with a filler, and partly printable
    (["53231607845921f7"], "53231607845921f7"),
    (["00" * 8, "86123405" + "67890123"], "86123405" + "67890123"),                 # empty once: "bytes that move" gives the highest
    (["86123400" + "67890123"], "86123400" + "67890123"),                                     # a pair 00 in it
    (["083a65748391015647"], "3a65748391015647"),                                   # a mobile identity
    (["86202711" + "30456789"], "86202711" + "30456789"),                                     # would read as a date
    (["03455261" + "73846952"], "03455261" + "73846952"),
    (["".join(x.encode("utf-16-le").hex() + "00" * 6 for x in (VIN[:9], VIN[9:]))], VIN[:9].encode("utf-16-le").hex()),
    (["0000" + "35123456" + "78901237" + "0000"], "35123456" + "78901237"),                   # packed digits
    ([LOG + RANDOM], RANDOM),                                                       # after a log
    ([RANDOM, RANDOM[::-1]], RANDOM),                                               # two: lowest and highest are both whole
    (["00" * 17, VIN.encode().hex()], VIN.encode().hex()),
    (["01" + VIN.encode().hex().encode().hex() + "02"], VIN[:6].encode().hex()),    # written as hex digits
    (["0501" + VIN.encode("utf-16-le").hex() + "07"], VIN[:6].encode("utf-16-le").hex()),
])
def test_a_private_or_random_value_is_never_printed(root, go, values, secret):
    several(root, values)
    _, out = go({}, KEY, "--values", "50")
    flat = out.lower().replace("-", "")
    assert not [p for p in pieces(secret) if p in flat or bytes.fromhex(p).decode("latin-1") in out] and VIN[:6] not in out
    assert "(%s-" % secret[:2] not in out and "-%s)" % secret[:2] not in out
    assert "not shown" in out or "hidden]" in out


def test_a_fixed_value_beside_a_counter_is_still_compared(root, check):
    several(root, [RANDOM + "%06x" % i for i in range(6)], {TWIN: RANDOM})
    assert "also in 1A01:BBBB" in check({}, "bytes 16-18 count up")
    assert check({}, "bytes 0-15 the same as 1A01:BBBB, bytes 16-18 count up") == ""


def test_watch_logs_and_scans_are_read(root, go, check):
    text = b"CAMERA-LEFT".hex()
    log(root, "watch-1.txt", [{KEY: "00"}, {KEY: text}])
    assert "not quoted" in check({}, "moves")
    next((root / "runs" / DAY).glob("watch-*")).unlink()
    (root / "runs" / DAY / "scan-1601.jsonl").write_text(json.dumps({"tgt": "1601", "did": "AAAA", "status": "ok", "data": text, "t": "2025-03-10T10:00:00+00:00"}) + "\n")
    assert "not quoted" in check({}, "moves")


def test_a_check_without_data_does_not_pass(root, go, tmp_path):
    for drop in ("runs", "docs/findings.md", "local/next/unexplained.tsv"):
        go({KEY: "01"}, KEY)
        p = root / drop
        shutil.rmtree(p) if p.is_dir() else p.unlink()
        for keys in ([], [str(root / "keys")]):
            (root / "keys").write_text(KEY + "\n")
            with pytest.raises(SystemExit) as e:
                replies.main(["--root", str(root), "--check", *keys])
            assert e.value.code == 2


def test_a_catalogued_did_passes_and_its_neighbour_does_not(root, go, capsys):
    go({"1601:E4A9": "00", KEY: "00"}, KEY)
    (root / "keys").write_text("1601:E4A9\n%s\n" % KEY)
    assert replies.main(["--root", str(root), "--check", str(root / "keys")]) == 3
    assert capsys.readouterr().out == KEY + "\tno write-up\n"


def test_the_bytes_that_a_signal_leaves_out_have_to_be_written_up(root, go, capsys):
    """KEY has a signal here that names its byte 0."""
    (root / "catalogue").unlink()
    (root / "catalogue").mkdir()
    (root / "catalogue/signals.yaml").write_text('- {id: one, module: "1601", did: "AAAA", name: One, offset: 0, len: 1, type: u, confidence: C, examples: [{raw: "01", value: 1}]}\n')
    keys = root / "keys"
    keys.write_text(KEY + "\n")

    def judged(value, note):
        code, out = go({KEY: value}, "--check", str(keys), note=note)
        return code, out.partition("\t")[2].strip()
    assert judged("0500", None) == (0, "") == judged("05", None)               # nothing but padding is left
    assert judged("0507", None) == (3, "no write-up")
    assert judged("050708" + "00" * 70 + "09", "`one` is byte 0, bytes 1-2 a count")[1] == 'no signal names all of byte 73: does not say what is there ("byte 73: ...")'
    assert judged("050708" + "00" * 70 + "09", "`one` is byte 0, bytes 1-2 a count; byte 73 is not decoded")[0] == 3
    assert judged("050708" + "00" * 70 + "09", "`one` is byte 0, bytes 1, 2 and 73 the same count") == (0, "")
    assert "also" not in judged("05" + RANDOM, "bytes 1-16 random-looking")[1] and "no other DID holds the same" in judged("05" + RANDOM, "bytes 1-16 random-looking")[1]
    assert judged("05" + RANDOM, "bytes 1-16 random-looking, in no other DID") == (0, "")


@pytest.mark.parametrize("text, left", [
    ("bytes 3-4 a count", [7]), ("bytes 3, 4 and 7: counts", []), ("byte 3 to 7", []), ("bytes 3 to 7: x", []), ("records of 4 bytes", []), ("bytes 3-7 not decoded", [3, 4, 7]),
    ("The rest copies 1601:BBBB. Byte 3 is unknown.", []), ("13-17 and 3.4 V", [3, 4, 7]),
    ("0 at rest, 40 in a drive", [3, 4, 7]), ("the same for the rest of the drive", [3, 4, 7]), ("the rest of the reply is zero", []), ("fault records carry it too", [3, 4, 7]), ("3-byte records", []), ("byte 3 is the count, a 2-byte field at bytes 5-6", [4, 7]), ("bytes 0-3: 4-byte records", [4, 7]), ("bytes 3-4 a count, the rest zero", []),
    ("434 of 437 such reads, the rest during change-over", [3, 4, 7]), ("two values in 60 reads, the rest was 0", [3, 4, 7]), ("Rest of the reply: always zero", []), ("the other 5 bytes are zero", []),
    ("byte 3, 7.1 V a count", [4, 7]), ("byte 3, 7 values in 40 reads", [4, 7]), ("bytes 3 and 4 distinct values", [4, 7]), ("byte 3, 4 and 7 the same", []), ("bytes 3-4, 7 V", [7]), ("byte 3 and bytes 4, 7", []),
    ("bytes 3, 4 and 7 a count each", []), ("bytes 3, 4 and 7 hold values", []), ("bytes 3 and 7 count up", [4]), ("bytes 3 and 4 are counts", [7])])
def test_which_bytes_a_write_up_places(text, left):
    assert replies.unplaced([3, 4, 7], text) == left
