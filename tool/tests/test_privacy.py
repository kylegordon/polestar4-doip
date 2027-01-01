"""privacy.py: one masking and text-extraction implementation for CLI, web and tests."""
import os
import re

import pytest

from p4doip import privacy


def test_masked_dids_are_the_registry_contract():
    assert privacy.MASKED_DIDS == {0xF190, 0xF18C, 0xF192, 0xF198}


def test_stored_value_masks_every_identifier_did():
    assert privacy.stored_value(0xF190, b"VIN") == "000000"
    assert privacy.stored_value(0xF18C, b"abcd") == "00000000"
    assert privacy.stored_value(0xE37B, b"\x03") == "03"


@pytest.mark.parametrize("text,hidden", [
    ("VIN YSM" + "4ZPAA0TF000000", "[VIN hidden]"),
    ("mail a.b" + "@example.com", "[email hidden]"),
    ("tel +" + "44 7700 900123", "[phone hidden]"),
    ("id 89" + "441234567890123456", "[number hidden]"),
    ("no identifiers here", "no identifiers here"),
])
def test_mask(text, hidden):
    assert hidden in privacy.mask(text)


def test_android_build_ids_stay_but_numbers_around_them_do_not():
    fp = "Brand/product/device:15/AAG5.251031.001/0000000:user/release-keys"
    assert privacy.mask(fp) == fp
    assert privacy.mask("was SAG3.230621.002") == "was SAG3.230621.002"
    # a serial next to a build ID is still hidden, and a build-ID-shaped run inside a longer number is not exempt
    assert privacy.mask("AAG5.251031.001 sn 1234567890") == "AAG5.251031.001 sn [number hidden]"
    assert privacy.mask("Android AAG5.251031.001.") == "Android AAG5.251031.001."
    assert "1234567890" not in privacy.mask("AAG5.251031.001-1234567890")
    for joined in ("9AAG5.251031.0019", "AAG5.251031.001.123", "AAG5.251031.001-234567890",
                   "AAG5.251031.001 1234 5678", "12345678 AAG5.251031.001", "aag5.251031.001"):
        assert "251031" not in privacy.mask(joined), joined


def test_readable_text_keeps_the_whole_payload_contract():
    assert privacy.readable_text(b"BOOT v1.2.3".hex()) == "BOOT v1.2.3"
    assert privacy.readable_text(b"\x01\x02\x03\x04\x05".hex()) == ""


def test_runs_find_text_after_a_binary_header():
    raw = bytes.fromhex("deadbeefcafebabe") + b"HELLO" + b"\x00\x01"
    assert privacy.readable_runs(raw.hex()) == ["HELLO"]


def test_runs_find_text_before_a_binary_tail():
    raw = b"HELLO" + bytes.fromhex("cafebabe")
    assert privacy.readable_runs(raw.hex()) == ["HELLO"]


def test_runs_find_utf16le_and_be():
    le = "SOFTWARE".encode("utf-16-le") + b"\x00\x00"
    be = "P417_EU".encode("utf-16-be") + b"\x00\x00"
    assert "SOFTWARE" in privacy.readable_runs((b"\x01\x02" + le).hex())
    assert "P417_EU" in privacy.readable_runs((b"\x01\x02" + be).hex())


def test_runs_find_hexwrapped_text_inside_a_payload():
    inner = b"RELEASE 4.2.11".hex().encode()  # ASCII hex digits inside a binary record
    raw = bytes.fromhex("aabbccdd") + inner + bytes.fromhex("eeff")
    assert "RELEASE 4.2.11" in privacy.readable_runs(raw.hex())


def test_runs_mask_identifiers_and_dedupe():
    vin = "YSM" + "4ZPAA0TF000000"
    raw = b"SW " + vin.encode() + b"\x00\x00" + b"SW " + vin.encode()
    runs = privacy.readable_runs(raw.hex())
    assert runs == ["SW [VIN hidden]"]


def test_text_of_prefers_whole_payload_then_falls_back():
    assert privacy.text_of(b"BOOT v1".hex()) == "BOOT v1"
    raw = bytes.fromhex("deadbeefcafe") + b"EMBEDDED"
    assert privacy.text_of(raw.hex()) == "EMBEDDED"


def test_readable_text_keeps_an_android_build_id():
    assert "AAG5.251031.001" in privacy.readable_text(b'{"build_fingerprint":"x:15/AAG5.251031.001/y"}'.hex())


FAKE_VIN = "YSM" + "4ZPAA0TF012345"  # split so this file never holds a whole VIN


@pytest.mark.parametrize("before", ["", FAKE_VIN[:7], FAKE_VIN[:3], "YSM4ZP", FAKE_VIN, "x " + FAKE_VIN[:7]])
@pytest.mark.parametrize("after", ["", " rest", "AB12", "\x00"])
def test_no_part_of_a_vin_survives_the_mask_next_to_a_copy_of_its_own_start(before, after):
    out = privacy.mask(before + FAKE_VIN + after)
    assert "[VIN hidden]" in out
    assert not [i for i in range(len(FAKE_VIN) - 4) if FAKE_VIN[i:i + 5] in out]  # no five characters of it in a row


def test_private_keys_cover_the_readings_that_hold_parts_of_the_vin():
    for key in ("1601:EFE8", "1691:efe8", "1601:F802", "1691:F802", "1A01:F114", "1011:FD50", "1A01:281F", "1316:F190"):
        assert privacy.private_key(key)
    assert not privacy.private_key("1601:E37B") and not privacy.private_key("1635:EFE8")


# -- identifiers inside ED20, EDA0 and F13F: keyed stand-ins when stored, zeros on export -------------------
SERIAL = bytes.fromhex("deadbeef")  # made up
PART = bytes.fromhex("66080000" "00412020")  # made-up part number field, 8 bytes
ENTRY = b"000011112222"  # made-up 12-byte F13F entry


def record(serial=SERIAL, entries=()):
    """An ED20-shaped record: three 8-byte fields, the F18C copy, one counted 8-byte list, then optional F13F."""
    out = b"\xf1\xa0" + PART + b"\xf1\xaa" + PART + b"\xf1\xab" + PART + b"\xf1\x8c" + serial + b"\xf1\xae\x01" + PART
    if entries:
        out += b"\xf1\x3f" + bytes([len(entries)]) + b"".join(entries)
    return out


@pytest.fixture
def keyroot(tmp_path, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(tmp_path))
    return tmp_path


def test_embedded_serial_is_replaced_and_the_rest_kept(keyroot):
    raw = record()
    out = bytes.fromhex(privacy.stored_value(0xED20, raw))
    at = raw.index(b"\xf1\x8c") + 2
    assert len(out) == len(raw) and out[:at] == raw[:at] and out[at + 4:] == raw[at + 4:]
    assert out[at:at + 4] not in (SERIAL, bytes(4)) and SERIAL not in out
    key = bytes.fromhex((keyroot / "local" / "privacy-key").read_text().strip())
    assert len(key) == 32 and (keyroot / "local" / "privacy-key").stat().st_mode & 0o077 == 0
    assert out == privacy.mask_embedded(0xED20, raw, key)


def test_stand_in_keeps_same_or_different(keyroot):
    def field(raw, did=0xED20):
        return bytes.fromhex(privacy.stored_value(did, raw))[raw.index(b"\xf1\x8c") + 2:][:4]
    a = field(record())
    assert a == field(record()) == field(record(), 0xEDA0)  # same serial: same stand-in, on any record and module
    eda0 = b"\xf1\x20" + PART[:7] + b"\xf1\x8c" + SERIAL + b"\xf1\x2e\x00"
    assert a == field(eda0, 0xEDA0)
    assert a != field(record(bytes.fromhex("deadbef0")))
    privacy._keys.clear()  # a new process reads the same key back from the file
    assert a == field(record())


def test_a_different_key_gives_a_different_stand_in(tmp_path, monkeypatch):
    seen = []
    for name in ("one", "two"):
        (tmp_path / name).mkdir()
        monkeypatch.setenv("P4_ROOT", str(tmp_path / name))
        seen.append(privacy.stored_value(0xED20, record()))
    assert seen[0] != seen[1] and len(seen[0]) == len(seen[1])
    raw = record()
    assert privacy.mask_embedded(0xED20, raw, b"k" * 32) != privacy.mask_embedded(0xED20, raw, b"j" * 32)


def zeroed(raw, serial=SERIAL):
    at = raw.index(b"\xf1\x8c") + 2
    return raw[:at] + bytes(len(serial)) + raw[at + len(serial):]


def test_no_key_means_zeros_never_the_value(tmp_path, monkeypatch, capsys):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the project root should be")
    monkeypatch.setenv("P4_ROOT", str(blocker))  # local/ cannot be created under a file
    raw = record()
    assert bytes.fromhex(privacy.stored_value(0xED20, raw)) == zeroed(raw)
    assert bytes.fromhex(privacy.stored_value(0xEDA0, raw)) == zeroed(raw)  # and again: warns once, still zeros
    assert capsys.readouterr().err.count("stored as zeros") == 1


@pytest.mark.parametrize("content", ["", "not a key\n", "ab" * 31 + "\n"])
def test_a_damaged_key_file_means_zeros_and_is_left_alone(keyroot, content):
    (keyroot / "local").mkdir()
    (keyroot / "local" / "privacy-key").write_text(content)
    raw = record()
    assert bytes.fromhex(privacy.stored_value(0xED20, raw)) == zeroed(raw)
    assert (keyroot / "local" / "privacy-key").read_text() == content


def test_an_unreadable_key_file_means_zeros(keyroot, monkeypatch):
    def refuse(path):
        raise PermissionError(13, "Permission denied", path)
    monkeypatch.setattr(privacy, "_read_key", refuse)
    raw = record()
    assert bytes.fromhex(privacy.stored_value(0xED20, raw)) == zeroed(raw)


def test_records_without_the_tag_are_unchanged(keyroot):
    walkable = b"\xf1\xa0" + PART + b"\xf1\xae\x02" + PART + PART
    for raw in (walkable, b"", b"\x00", bytes.fromhex("0102030405"), b"plain text, no tags"):
        assert privacy.stored_value(0xED20, raw) == raw.hex()
    assert privacy.stored_value(0xE37B, record()) == record().hex()  # other DIDs are never touched
    assert not (keyroot / "local").exists()  # and no key is made for them


@pytest.mark.parametrize("tail", [b"", SERIAL[:1], SERIAL[:3], SERIAL])
def test_tag_at_the_end_or_a_cut_short_record(keyroot, tail):
    head = b"\xf1\xa0" + PART + b"\xf1\x8c"
    raw = head + tail
    out = bytes.fromhex(privacy.stored_value(0xED20, raw))
    assert len(out) == len(raw) and out[:len(head)] == head
    fixed = privacy.mask_embedded(0xED20, raw, b"k" * 32)  # a fixed key: a one-byte stand-in cannot match by chance
    assert fixed[:len(head)] == head and len(fixed) == len(raw)
    assert not tail or (fixed[len(head):] != tail and tail not in fixed)
    assert bytes.fromhex(privacy.export_value(0xED20, raw.hex())) == head + bytes(len(tail))


def test_a_record_with_an_unknown_field_still_loses_its_serial(keyroot):
    raw = b"\xf1\xa0" + PART + b"\xab\xcd\x01\x02\x03" + b"\xf1\x8c" + SERIAL + b"\xf1\xae\x01" + PART
    out = bytes.fromhex(privacy.stored_value(0xED20, raw))
    at = raw.index(b"\xf1\x8c") + 2
    assert out[:at] == raw[:at] and out[at + 4:] == raw[at + 4:] and SERIAL not in out
    cut = raw[:at] + SERIAL + b"\xf1\x3f\x02" + ENTRY + ENTRY[:5]  # entry list cut short: all of it goes
    out = bytes.fromhex(privacy.stored_value(0xED20, cut))
    assert len(out) == len(cut) and ENTRY not in out and ENTRY[:5] not in out and out[:at] == cut[:at]
    low = raw[:at] + SERIAL + b"\xf1\x3f\x01" + ENTRY + b"999988887777"  # count too low: the uncounted entry goes too
    out = bytes.fromhex(privacy.stored_value(0xED20, low))
    assert len(out) == len(low) and ENTRY not in out and b"999988887777" not in out and out[:at] == low[:at]


def test_tag_bytes_inside_a_field_are_not_taken_for_a_tag(keyroot):
    lookalike = b"\xf1\x8c" + bytes.fromhex("010203040506")  # an 8-byte part field that starts with the tag's bytes
    raw = b"\xf1\xa0" + lookalike + b"\xf1\x8c" + SERIAL
    out = bytes.fromhex(privacy.stored_value(0xED20, raw))
    assert out[:12] == raw[:12] and len(out) == len(raw) and out[12:] != SERIAL


def test_f13f_entries_are_replaced_one_by_one(keyroot):
    other = b"999988887777"
    raw = record(entries=(ENTRY, other, ENTRY))
    out = bytes.fromhex(privacy.stored_value(0xED20, raw))
    at = raw.index(b"\xf1\x3f") + 3
    got = [out[at + 12 * k:at + 12 * k + 12] for k in range(3)]
    assert len(out) == len(raw) and out[at - 3:at] == b"\xf1\x3f\x03"  # tag and count stay
    assert got[0] == got[2] != got[1] and ENTRY not in out and other not in out and SERIAL not in out
    alone = bytes([3]) + ENTRY + other + ENTRY  # the same list as the module gives it under F13F itself
    stored = bytes.fromhex(privacy.stored_value(0xF13F, alone))
    assert stored == bytes([3]) + got[0] + got[1] + got[2]
    odd = bytes.fromhex(privacy.stored_value(0xF13F, alone[:-1]))  # not count + 12-byte entries: nothing is kept
    assert len(odd) == len(alone) - 1 and ENTRY not in odd and other not in odd and odd[0] != 3
    assert privacy.stored_value(0xF13F, b"") == ""


def test_export_value_zeros_real_values_and_stand_ins_alike(keyroot):
    raw = record(entries=(ENTRY,))
    want = zeroed(raw)[:-12] + bytes(12)
    assert bytes.fromhex(privacy.export_value(0xED20, raw.hex())) == want
    assert privacy.export_value(0xF13F, (b"\x01" + ENTRY).hex()) == "01" + "00" * 12
    assert privacy.export_value(0xF13F, (b"\x02" + ENTRY + b"999988887777").hex()) == "02" + "00" * 24
    assert privacy.export_value(0xE37B, "03") == "03" and privacy.export_value(0xED20, "zz") == "00"
    assert not (keyroot / "local").exists()  # export never needs the key
    assert bytes.fromhex(privacy.export_value(0xEDA0, privacy.stored_value(0xEDA0, raw))) == want


@pytest.mark.parametrize("gap", [0, 2, 4])
@pytest.mark.parametrize("did", [0xED20, 0xEDA0])
def test_bytes_that_look_like_the_tag_do_not_hide_the_real_one(keyroot, did, gap):
    # an unknown field (so the record is searched, not walked) that ends in the tag's bytes, `gap` bytes before the tag
    raw = b"\xab\xcd\x01\x02\x03\xf1\x8c" + b"\x07\x08\x09\x0a"[:gap] + b"\xf1\x8c" + SERIAL + b"\xab\xcd\x01"
    assert len(privacy.stored_value(did, raw)) == 2 * len(raw)
    stored = privacy.mask_embedded(did, raw, b"k" * 32)  # a fixed key: no chance match with the made-up serial
    assert stored[-3:] == raw[-3:]
    exported = bytes.fromhex(privacy.export_value(did, raw.hex()))
    assert exported == raw[:7] + bytes(len(raw) - 7)  # nothing after the first tag is given out
    assert bytes.fromhex(privacy.export_value(did, stored.hex())) == exported  # the same from the stored copy
    for out in (stored, exported):
        assert len(out) == len(raw) and out[:7] == raw[:7]
        at = len(raw) - 3 - 4
        assert not [k for k in range(4) if out[at + k] == SERIAL[k]]  # no serial byte left where it was
        assert not [n for n in (SERIAL[:2], SERIAL[1:3], SERIAL[2:]) if n in out]


def test_a_lookalike_inside_a_known_field_then_an_unknown_one(keyroot):
    raw = b"\xf1\xa0" + bytes(6) + b"\xf1\x8c" + b"\xf1\x8c" + SERIAL + b"\xab\xcd\x01"
    for out in (privacy.mask_embedded(0xED20, raw, b"k" * 32), bytes.fromhex(privacy.export_value(0xED20, raw.hex()))):
        assert len(out) == len(raw) and not [n for n in (SERIAL[:2], SERIAL[1:3], SERIAL[2:]) if n in out]


def test_the_serial_did_itself_is_still_zeros_not_a_stand_in(keyroot):
    assert privacy.stored_value(0xF18C, SERIAL) == "00000000"
    assert privacy.stored_value(0xF190, b"A" * 17) == "00" * 17
    assert not (keyroot / "local").exists()


def test_an_empty_value_makes_no_key(keyroot):
    for did in (0xF13F, 0xED20, 0xEDA0):
        assert privacy.stored_value(did, b"") == ""
    assert not (keyroot / "local").exists()


def test_key_file_is_linked_into_place_whole(keyroot, monkeypatch):
    seen = []
    real_link = os.link

    def link(src, dst):
        seen.append(len(open(src).read().strip()))  # the key is complete before the name exists
        assert not os.path.exists(dst)
        real_link(src, dst)
    monkeypatch.setattr(os, "link", link)
    privacy.stored_value(0xED20, record())
    assert seen == [64] and sorted(p.name for p in (keyroot / "local").iterdir()) == ["privacy-key"]


def test_losing_the_race_to_make_the_key_uses_the_winner(keyroot, monkeypatch):
    winner = "ab" * 32

    def link(src, dst):
        with open(dst, "w") as f:
            f.write(winner + "\n")
        raise FileExistsError(17, "File exists", dst)
    monkeypatch.setattr(os, "link", link)
    out = privacy.stored_value(0xED20, record())
    assert bytes.fromhex(out) == privacy.mask_embedded(0xED20, record(), bytes.fromhex(winner))
    assert sorted(p.name for p in (keyroot / "local").iterdir()) == ["privacy-key"]


def test_a_failed_link_leaves_no_key_file_and_gives_zeros(keyroot, monkeypatch):
    def link(src, dst):
        raise PermissionError(1, "Operation not permitted", dst)
    monkeypatch.setattr(os, "link", link)
    raw = record()
    assert bytes.fromhex(privacy.stored_value(0xED20, raw)) == zeroed(raw)
    assert list((keyroot / "local").iterdir()) == []


def test_hides_text_covers_masked_and_embedded_dids():
    assert all(privacy.hides_text(d) for d in (0xF190, 0xF18C, 0xF192, 0xF198, 0xED20, 0xEDA0, 0xF13F))
    assert not privacy.hides_text(0xE37B) and not privacy.hides_text(0xF1AA)


def test_export_of_a_stored_unknown_layout_gives_out_no_stand_in(keyroot):
    # saving this replaces the second tag's own bytes (they sit where the first tag's value would be), so the
    # export cannot find that tag again in the stored copy
    raw = b"\xf1\x8c\x34\x00\xf1\x8c" + SERIAL
    stored = bytes.fromhex(privacy.stored_value(0xED20, raw))
    assert stored[:2] == raw[:2] and stored[2:] != raw[2:] and bytes(4) not in stored
    out = bytes.fromhex(privacy.export_value(0xED20, stored.hex()))
    assert out == b"\xf1\x8c" + bytes(8)  # zeros: no stand-in byte, no serial byte
    assert bytes.fromhex(privacy.export_value(0xED20, raw.hex())) == out
    assert privacy.export_value(0xEDA0, "0102030405") == "00" * 5  # unknown layout and no tag: nothing given out


def test_a_project_root_that_does_not_exist_is_not_created(tmp_path, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(tmp_path / "typo" / "deeper"))
    raw = record()
    assert bytes.fromhex(privacy.stored_value(0xED20, raw)) == zeroed(raw)
    assert not (tmp_path / "typo").exists()


def test_a_temporary_file_that_cannot_be_removed_does_not_lose_the_key(keyroot, monkeypatch):
    def unlink(path):
        raise PermissionError(1, "Operation not permitted", path)
    monkeypatch.setattr(os, "unlink", unlink)
    out = privacy.stored_value(0xED20, record())
    key = bytes.fromhex((keyroot / "local" / "privacy-key").read_text().strip())
    assert bytes.fromhex(out) == privacy.mask_embedded(0xED20, record(), key)


def test_a_new_key_is_synced_into_its_folder(keyroot, monkeypatch):
    synced = []
    monkeypatch.setattr(privacy, "_sync_dir", lambda folder: synced.append(folder))
    key = privacy.stand_in_key()
    assert key is not None
    assert str(keyroot / "local") in synced and str(keyroot) in synced  # the key's name, and local/ made for it


def test_a_folder_that_cannot_be_flushed_still_gives_the_key(keyroot, monkeypatch, capsys):
    real_open = privacy.os.open
    def refuse_folders(path, flags, *a):
        if flags & privacy.os.O_DIRECTORY:
            raise PermissionError(13, "Permission denied", path)
        return real_open(path, flags, *a)
    monkeypatch.setattr(privacy.os, "open", refuse_folders)
    key = privacy.stand_in_key()
    assert key is not None and key == privacy._read_key(str(keyroot / "local" / "privacy-key"))
    assert "may not survive a power cut" in capsys.readouterr().err


def test_decodes_to_identifier_reads_every_text_form_and_skips_plain_values():
    for payload in (b"\x01me@example.com", "me@example.com".encode("utf-16-be"), b"me@example.com".hex().encode(),
                    b"call 0123456789 now", b"SN 01234\x0156789 rev AB",
                    b"\x01" + "me@example.com".encode("utf-16-le"),  # UTF-16 at an odd offset
                    ("YV1" + "Z" * 14).encode("utf-16-le") + bytes(range(1, 40)),  # UTF-16 in a mostly binary value
                    b"\xaa" * 40 + "jo@ko.no".encode("utf-16-be"),  # UTF-16BE in a mostly binary value
                    b"\x01\x02" + b"me@example.com".hex().encode() + b"\x03"):  # hex-wrapped inside binary
        assert privacy.decodes_to_identifier(payload.hex()), payload
    for text in ("zoë@ex.no", "a@exämple.com", "٠١٢٣٤٥٦٧٨٩٠١٢٣", "๐๑๒๓๔๕๖๗๘๙๐๑๒๓"):  # UTF-8: non-ASCII letters, digits
        assert privacy.decodes_to_identifier((b"\xaa" + text.encode("utf-8")).hex()), text
    for text in ("zoë@ex.no", "jörg@mäil.de", "０１２３４５６７８９０"):  # non-ASCII email, full-width digits
        for enc in ("utf-16-le", "utf-16-be"):
            for pad in (b"", b"\xaa", b"\xaa" * 40):
                assert privacy.decodes_to_identifier((pad + text.encode(enc)).hex()), (text, enc, len(pad))
    for hexdata in ("01", "0a1b", b"BOOT v1.2".hex(), "1234abcd", "", "NRC 31", "NACK 02", "no response",
                    "Größe 12".encode("utf-8").hex()):
        assert not privacy.decodes_to_identifier(hexdata)
    assert not privacy.decodes_to_identifier("0e500e510e520e530e540e550e560e570e580e59")  # 16-bit values that read as Thai digits
    assert not privacy.decodes_to_identifier("0e300e310e320e330e340e350e360e370e380e39")  # ten cell voltages, binary
    for text in ("zz", "NRC 31 me@example.com", "no response!"):  # not hex, nor exactly a watch failure text
        assert privacy.decodes_to_identifier(text), text
    assert privacy.decodes_to_identifier((b"LPS" + b"KMNZJKLMNZJKLM").hex() + "0")  # odd length: not readable, so hidden


def test_every_private_entry_of_the_catalogue_is_kept_private_and_the_reverse():
    """What the public pages call private (catalogue/dids.yaml) is exactly what export and strings leave out."""
    from p4doip import decode
    entries = decode.load_did_entries(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "catalogue", "dids.yaml"))
    keyed = {"%s:%s" % (m, e["did"]) for e in entries if e.get("private") and "module" in e for m in e["module"].split(",")}
    assert keyed == privacy.PRIVATE_KEYS
    assert {int(e["did"], 16) for e in entries if e.get("private") and "module" not in e} == privacy.MASKED_DIDS | privacy.EMBEDDED_ID_DIDS


# -- the leftover buffers, the VIN pattern and what goes on screen ---------------------------------------------
@pytest.mark.parametrize("did", [0xFEFF, 0xFD86, 0x440B, 0x4123])
def test_leftover_buffers_are_stored_as_stand_ins(keyroot, did):
    raw = b"\x01" + ENTRY * 7  # longer than one SHA-256 digest
    out = bytes.fromhex(privacy.stored_value(did, raw))
    assert len(out) == len(raw) and ENTRY not in out and out != bytes(len(raw))
    assert privacy.stored_value(did, raw) == out.hex()  # same stays the same
    assert privacy.stored_value(did, raw[:-1] + b"9") != out.hex()  # different stays different
    assert out[32:64] != out[:32] and len(set(out[64:])) > 1  # the whole length is filled, not one digest and zeros
    assert privacy.export_value(did, raw.hex()) == "00" * len(raw)
    assert privacy.hides_text(did)


def test_leftover_buffers_are_zeros_without_a_key(tmp_path, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(tmp_path / "missing"))
    assert privacy.stored_value(0xFEFF, ENTRY) == "00" * len(ENTRY)


@pytest.mark.parametrize("vin", [
    "YSM " + "ED3KA4PL 000000", "YSM" + "ED3KA4-PL000000", "LPS" + "VSEDEE_ML000000",
    *(maker + "ABC12345678901" for maker in ("LYV", "LVY", "YV4", "7JR", "L6T", "LB3"))])
def test_vin_pattern_takes_separators_and_other_makers(vin):
    assert privacy.mask("x " + vin + " y") == "x [VIN hidden] y"


@pytest.mark.parametrize("text", ["YSM and LPS are maker prefixes used to find a car number",
                                  "LPS 11 of 12 modules answered in 2026", "YSM-ECU software version 4.2.11"])
def test_vin_pattern_leaves_prose(text):
    assert privacy.mask(text) == text


def test_screen_value():
    assert privacy.screen_value("1011:FD50", "aabbccdd") == "[private]"
    assert privacy.screen_value("1011:FD50", "NRC 31") == "NRC 31"
    assert privacy.screen_value("1601:E37B", "03") == "03"
    assert privacy.screen_value("1001:ED20", record().hex()) == zeroed(record()).hex()


def test_screen_rest_of_a_change_line():
    assert privacy.screen_change("1A01:F114", "aa11 -> aa22  [x=1]") == "[private] -> [private]"
    assert privacy.screen_change("1A01:F114", "no response -> aa22") == "no response -> [private]"
    assert privacy.screen_change("1601:E37B", "03 -> 05  [epb_state=moving]") == "03 -> 05  [epb_state=moving]"
    assert privacy.screen_change("1601:E37B", "05") == "05"


def test_shared_patterns_name_the_same_makers():
    with open(os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "patterns.txt")) as f:
        text = f.read()
    assert "(%s)[A-HJ" % "|".join(privacy.VIN_MAKERS) in text
    assert "(%s)[0-9a-f]{28}" % "|".join(m.encode().hex() for m in privacy.VIN_MAKERS) in text
    assert "(%s)([ ._-]?" % "|".join(privacy.VIN_MAKERS) in text
    assert "(%s)([ ,:-]+" % "|".join("[ ,:-]+(0x)?".join("%02x" % c for c in m.encode()) for m in privacy.VIN_MAKERS) in text


def test_copies_of_serials_under_other_dids_are_private_on_their_module_only():
    for key, other in (("1001:F1F1", "1BB3:F1F1"), ("1011:D912", "1601:D912"), ("1301:EE05", "1601:EE05")):
        assert privacy.private_key(key) and not privacy.private_key(other)


def test_leftover_buffers_are_private():
    for key in ("1201:FEFF", "1023:FD86", "1A01:440B", "1A01:4123"):
        assert privacy.private_key(key)


UNIT_VALUES = ("1001:C006", "1011:C02B", "1011:D03A", "1011:D907", "1011:D9BA", "1011:D9C1", "1011:FEA0", "1023:D913", "1023:D957", "1023:D973",
               "1023:D995", "1023:D999", "1301:D01C", "1301:D970", "1A01:C01F", "1A01:C021", "1A01:C024", "1A01:C02B",
               "1023:52AC", "1023:7204", "1BB3:437C", "1BB4:437C")


def test_constant_values_that_may_identify_a_unit_are_private():
    for key in UNIT_VALUES:
        assert privacy.private_key(key), key
        assert privacy.screen_value(key, "a1b2") == "[private]"
    for other in ("1A15:D907", "1601:D970", "1601:D973", "1201:D957", "1656:D995", "1A01:D999"):  # the same codes, other readings
        assert not privacy.private_key(other), other


def test_d03a_is_private_on_every_module_that_answers_it():
    """Two-sided, from the published map: a module that starts to answer D03A has to be added."""
    import csv
    with open(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "did-map.csv")) as f:
        answering = {r["module"] for r in csv.DictReader(f) if r["did"] == "D03A" and r["status"] == "ok"}
    assert len(answering) > 40 and {k[:4] for k in privacy.PRIVATE_KEYS if k.endswith(":D03A")} == answering


def test_codes_unrelated_elsewhere_are_hidden_by_module():
    from p4doip import cli
    private_on = {"D907": ["1011"], "D90B": ["1001"], "D913": ["1011", "1023"], "D957": ["1023"], "D970": ["1301"], "D973": ["1023"], "D995": ["1023"],
                  "D999": ["1023"]}
    assert privacy.UNRELATED_ELSEWHERE == {int(d, 16) for d in private_on}
    for did, modules in private_on.items():
        assert not cli.private_did(did, {"1601"}) and modules == sorted(k[:4] for k in privacy.PRIVATE_KEYS if k[5:] == did)
        assert all(cli.private_did(did, {"1601", module}) for module in modules)


def private_rows() -> list[str]:
    """The table of docs/private-data.md as catalogue/dids.yaml and privacy.py have it, one row per entry."""
    from p4doip import decode
    why = {"identity": "identifies the car", "possible": "may identify the car", "position": "shows where the car is", "contact": "a phone number"}
    rows = []
    for e in decode.load_did_entries(os.path.join(os.path.dirname(__file__), "..", "..", "catalogue", "dids.yaml")):
        if not e.get("private"):
            continue
        did, mods = int(e["did"], 16), e.get("module", "").split(",") if e.get("module") else []
        where = ", ".join("`%s`" % m for m in mods) if 0 < len(mods) <= 10 else "%d modules" % len(mods) if mods else "every module that answers it"
        saved = ("zeros" if did in privacy.MASKED_DIDS else "stand-in, identifier bytes only" if did in privacy.EMBEDDED_ID_DIDS
                 else "stand-in, whole value" if did in privacy.BUFFER_DIDS else "**as read**")
        rows.append("| `%s` | %s | %s | %s | %s |" % (e["did"], where, e["name"], why[e["private"]], saved))
    return rows


def test_the_private_data_page_lists_every_private_did():
    with open(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "private-data.md")) as f:
        listed = [line for line in f.read().splitlines() if re.match(r"\| `[0-9A-F]{4}` \|", line)]
    assert listed == private_rows()  # a new private DID needs its row: copy it from this message


# -- replies of which only some bytes are private -------------------------------------------------------------
NEW_ID = b"0a1b2c3d-1111-4222-8333-44445555aaaa"  # made up
OTHER_ID = b"0a1b2c3d-1111-4222-8333-44445555aaab"


def camera(hidden: int = 0x5A) -> bytes:
    """A 1015 camera reply as the car lays it out: text at 4-19, 24-28 and 36-67, numbers around it."""
    raw = bytearray([hidden]) * 248
    raw[4:20], raw[24:29], raw[36:68] = b"CAM0000610000000", b"194OF", b"OX03C10".ljust(32, b"x")
    return bytes(raw)


def test_an_update_id_is_hidden_and_the_rest_of_the_reply_kept(keyroot):
    raw = NEW_ID + b"PACKAGE_4.3.0" + bytes(5)
    for module, key in ((0x1011, "1011:FD4A"), (0x1001, "1001:D904")):
        did = int(key[5:], 16)
        saved = bytes.fromhex(privacy.stored_value(did, raw, module))
        assert len(saved) == len(raw) and saved[36:] == raw[36:] and NEW_ID not in saved and any(saved[32:36])  # filled past one digest
        assert privacy.stored_value(did, raw, module) == saved.hex()
        assert privacy.stored_value(did, OTHER_ID + raw[36:], module) != saved.hex()  # different stays different
        for value in (saved.hex(), raw.hex(), raw.hex().upper()):  # a stand-in, and the real bytes of an older run
            assert bytes.fromhex(privacy.screen_partly(key, value)) == bytes(36) + raw[36:]
            assert privacy.screen_value(key, value) == privacy.screen_partly(key, value)


def test_every_place_of_an_id_is_hidden(keyroot):
    raw = NEW_ID + b"\x00 2026  " + bytes(16) + OTHER_ID + b"tail"
    assert bytes.fromhex(privacy.screen_partly("1001:D901", raw.hex())) == bytes(36) + raw[36:60] + bytes(36) + b"tail"
    moved = b"\x01\x02" + NEW_ID + b"rest" + OTHER_ID + b"end"  # an entry count before it, and a second entry
    for out in (privacy.stored_value(0xFD47, moved, 0x1011), privacy.screen_partly("1011:FD47", moved.hex())):
        out = bytes.fromhex(out)
        assert out[:38] == bytes(38) or privacy.screen_partly("1011:FD47", out.hex())[:76] == "00" * 38
        assert NEW_ID[-12:] not in out and OTHER_ID not in out and out[38:42] == b"rest" and out[-3:] == b"end"
    assert privacy.screen_partly("1011:FD47", NEW_ID[:20].hex()) == "00" * 20  # cut short
    assert privacy.screen_partly("1011:FD47", NEW_ID.hex()[:-1]) == "00" * 36  # half a byte missing


@pytest.mark.parametrize("key,raw", [
    ("1011:FD47", b"\x01\x02" + NEW_ID + b"rest" + OTHER_ID + b"end"), ("1011:FD47", bytes(36) + b"zz" + NEW_ID + b"end"), ("1011:FD4A", NEW_ID + b"PACK"),
    ("1001:D901", bytes(2) + NEW_ID + bytes(21) + OTHER_ID + b"x"), ("1011:FD47", b"\x05"), ("1015:E30D", camera()), ("1015:E30D", camera()[:9]),
    ("1001:D904", NEW_ID[:35] + OTHER_ID), ("1011:FD47", NEW_ID + b"ab" + NEW_ID[:35] + OTHER_ID)])
def test_a_saved_reply_reads_back_as_the_old_file_does(keyroot, key, raw):
    saved = privacy.stored_value(int(key[5:], 16), raw, int(key[:4], 16))
    assert privacy.screen_partly(key, saved) == privacy.screen_partly(key, raw.hex()) and len(saved) == 2 * len(raw)
    for text in (saved, privacy.screen_partly(key, raw.hex())):
        assert NEW_ID[-12:].hex() not in text and OTHER_ID[-12:].hex() not in text


def test_an_empty_field_stays_empty_and_needs_no_key(keyroot):
    raw = bytes(36) + b"20261101120000"
    assert privacy.stored_value(0xD9AE, raw, 0x1011) == raw.hex() == privacy.screen_partly("1011:D9AE", raw.hex())
    assert privacy.stored_value(0xFD47, b"", 0x1011) == "" == privacy.screen_partly("1011:FD47", "")
    assert not (keyroot / "local").exists()
    for failure in ("NRC 22", "NACK 06", "no response"):
        assert privacy.screen_partly("1015:E30D", failure) == failure


def test_a_camera_reply_keeps_its_text_only(keyroot):
    raw = camera()
    saved = bytes.fromhex(privacy.stored_value(0xE30D, raw, 0x1015))
    shown = bytes.fromhex(privacy.screen_partly("1015:E30D", saved.hex()))
    for out in (saved, shown):
        assert len(out) == 248 and all(out[a:b] == raw[a:b] for a, b in ((4, 20), (24, 29), (36, 68)))
        assert b"\x5a" * 4 not in out
    assert sum(map(bool, shown)) == 16 + 5 + 32 and any(saved[200:])
    for odd in (raw[:-1], raw + b"\x01", raw[:40] + b"\x07" + raw[41:]):  # another length, or a number where the text was: hidden whole
        assert privacy.screen_partly("1015:E30D", odd.hex()) == "00" * len(odd)


def test_partly_private_goes_by_module_and_is_safe_without_one(keyroot):
    assert privacy.stored_value(0xE30F, b"\x01", 0x1601) == "01" == privacy.screen_partly("1601:E30F", "01")  # the gear direction
    assert privacy.stored_value(0xE30F, b"\x01" * 16, 0x1015) != "01" * 16   # one byte alone equals its stand-in once in 256 keys
    assert NEW_ID.hex() not in privacy.stored_value(0xFD4A, NEW_ID)  # no module given: hidden
    assert not privacy.PRIVATE_KEYS & set(privacy.PARTLY_PRIVATE) and not any(privacy.identifier_key(k) for k in privacy.PARTLY_PRIVATE)
    assert all(privacy.withheld_key(k) for k in ("1011:FD4A", "1011:FD50", "1601:ED20", "1A01:F18C")) and not privacy.withheld_key("1601:E30F")


def test_without_a_key_the_hidden_bytes_are_zeros(keyroot, capsys):
    (keyroot / "local").mkdir()
    (keyroot / "local" / "privacy-key").write_text("not a key\n")
    assert privacy.stored_value(0xFD4A, NEW_ID + b"rest", 0x1011) == (bytes(36) + b"rest").hex()


def test_watch_lines_are_screened(keyroot):
    old, new = (NEW_ID + b"a").hex(), (OTHER_ID + b"b").hex()
    zero = "00" * 36
    head = "2026-11-20T10:00:00.123+00:00 1001:D904 "
    for body, want in ((old, zero + "61"), ("CHANGE %s -> %s  [x=%s]" % (old, new, NEW_ID.decode()), "CHANGE %s61 -> %s62" % (zero, zero)),
                       ("MUTED after %s -> %s (changing more than 20 times)" % (old, new), "MUTED after %s61 -> %s62 (changing more than 20 times)" % (zero, zero)),
                       ("CHANGE NRC 22 (conditionsNotCorrect) -> " + old, "CHANGE NRC 22 (conditionsNotCorrect) -> " + zero + "61"),
                       ("noisy NRC 22 -> " + old, "noisy NRC 22 -> " + zero + "61"), ("CHANGE no response -> " + old[:-3], "CHANGE no response -> " + "00" * 36)):
        assert privacy.screen_line(head + body + "\n") == head + want + "\n", body
    other = head.replace("1001", "1601") + "CHANGE 01 -> 02  [gear=D]\n"
    assert privacy.screen_line(other) == other and privacy.screen_line("connected: 2 reads per pass -> x\n") == "connected: 2 reads per pass -> x\n"


def test_the_private_data_page_lists_every_partly_private_did():
    with open(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "private-data.md")) as f:
        rows = [line.split("|") for line in f.read().splitlines() if re.match(r"\| `[0-9A-F]{4}:", line)]
    hidden = {}
    for row in rows:
        for a, b in re.findall(r"`([0-9A-F]{4}:[0-9A-F]{4})`(?: to `([0-9A-F]{4}:[0-9A-F]{4})`)?", row[1]):
            for did in range(int(a[5:], 16), int((b or a)[5:], 16) + 1):
                hidden["%s:%04X" % (a[:4], did)] = re.sub(r"\s", "", row[3])
    want = {}
    for key, rule in privacy.PARTLY_PRIVATE.items():
        if rule[0] == "ids":
            want[key] = ",".join("%d-%d" % (a, a + 35) for a in rule[1])
        else:
            want[key] = "allbut" + ",".join("%d-%d" % (a, b - 1) for a, b in rule[2])
    assert hidden == want
