import os
import re

import pytest
import yaml

from p4doip import decode, privacy

from conftest import REPO

SIGNALS = decode.load(os.path.join(REPO, "catalogue", "signals.yaml"))
with open(os.path.join(REPO, "catalogue", "modules.yaml")) as f:
    MODULES = yaml.safe_load(f)

EXAMPLES = [(s, ex) for s in SIGNALS for ex in s.get("examples", [])]


def test_every_signal_has_an_example():
    assert [s["id"] for s in SIGNALS if not s.get("examples")] == []


@pytest.mark.parametrize("sig,ex", EXAMPLES, ids=["%s:%s" % (s["id"], ex["raw"]) for s, ex in EXAMPLES])
def test_example_decodes_to_recorded_value(sig, ex):
    got = decode.decode(sig, bytes.fromhex(ex["raw"]))
    numeric_list = isinstance(ex["value"], list) and ex["value"] and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in ex["value"])
    if isinstance(ex["value"], float) or numeric_list:  # scaled values: compare with a tolerance
        assert got == pytest.approx(ex["value"], abs=1e-6)
    else:
        assert got == ex["value"]


def test_signal_ids_are_unique():
    ids = [s["id"] for s in SIGNALS]
    assert len(ids) == len(set(ids))


def test_signal_modules_exist_in_module_catalogue():
    known = {m["addr"] for m in MODULES}
    used = {mod for s in SIGNALS for mod in s["module"].split(",")}
    assert used - known == set()


def test_module_addresses_are_unique_quoted_hex():
    addrs = [m["addr"] for m in MODULES]
    assert all(isinstance(a, str) and len(a) == 4 and int(a, 16) for a in addrs)
    assert len(addrs) == len(set(addrs))
    assert {m["status"] for m in MODULES} <= {"confirmed", "unverified", "unknown"}


# The odometer and the 12 V supply read the same on every module that carries them, so they say nothing about which module it is.
CAR_WIDE = {"odometer", "srs_supply_v", "supply_v_dd02", "supply_v_d963_1012", "supply_v_d018_1301", "supply_mv_d992_1314"}


def test_modules_with_confirmed_signals_are_marked_confirmed():
    status = {m["addr"]: m["status"] for m in MODULES}
    for s in SIGNALS:
        if s["confidence"] == "C" and s["id"] not in CAR_WIDE:
            for mod in s["module"].split(","):
                assert status[mod] == "confirmed", "%s has a confirmed signal (%s)" % (mod, s["id"])


def test_short_payload_is_an_error_not_a_wrong_value():
    sig = next(s for s in SIGNALS if s["id"] == "tailgate_position")
    with pytest.raises(ValueError):
        decode.decode(sig, bytes.fromhex("01"))


def test_unknown_enum_value_is_reported_not_guessed():
    sig = next(s for s in SIGNALS if s["id"] == "epb_state")
    assert decode.decode(sig, bytes.fromhex("07")) == "unknown(07)"


def test_unavailable_pattern_is_not_shown_as_a_value():
    sig = next(s for s in SIGNALS if s["id"] == "vehicle_speed_1675")
    assert decode.decode(sig, bytes.fromhex("ffff")) == decode.NOT_AVAILABLE
    assert decode.decode(sig, bytes.fromhex("fffe")) == pytest.approx(65534 * 0.0140625)
    assert decode.describe([sig], bytes.fromhex("ffff")) == "vehicle_speed_1675=not available"


def test_unavailable_pattern_applies_to_the_selected_bytes_only():
    sig = {"id": "w", "offset": 2, "len": 2, "type": "s", "unavailable": ["7fff"]}
    assert decode.decode(sig, bytes.fromhex("7fff0001")) == 1
    assert decode.decode(sig, bytes.fromhex("00017fff")) == decode.NOT_AVAILABLE


@pytest.mark.parametrize("bad", ["[1234]", '["FFFF"]', '["fff"]', "[]", '["ff"]', '"ffff"'])
def test_bad_unavailable_list_is_rejected(tmp_path, bad):
    p = tmp_path / "signals.yaml"
    p.write_text('- {id: x, module: "1675", did: "D941", name: X, len: 2, type: u, unavailable: %s, confidence: P}\n' % bad)
    with pytest.raises(ValueError):
        decode.load(str(p))


def test_unavailable_needs_len_and_is_not_allowed_in_repeat(tmp_path):
    p = tmp_path / "signals.yaml"
    p.write_text('- {id: x, module: "1675", did: "D941", name: X, type: u, unavailable: ["ffff"], confidence: P}\n')
    with pytest.raises(ValueError):
        decode.load(str(p))
    p.write_text('- {id: x, module: "1675", did: "D941", name: X, repeat: {count: 2, len: 2, unavailable: ["ffff"]}, confidence: P}\n')
    with pytest.raises(ValueError):
        decode.load(str(p))


def test_parking_sensor_511_is_not_shown_as_a_distance():
    sensors = [s for s in SIGNALS if s["id"].startswith("park_dist_")]
    assert len(sensors) == 10
    for s in sensors:
        assert decode.decode(s, bytes.fromhex("01ff")) == decode.NOT_AVAILABLE, s["id"]
        assert decode.decode(s, bytes.fromhex("0059")) == 89, s["id"]


def test_signal_without_unavailable_still_decodes_ffff_as_a_number():
    sig = next(s for s in SIGNALS if s["id"] == "vddm_speed")
    assert decode.decode(sig, bytes.fromhex("ffff")) == pytest.approx(65535 * 0.00390625)


def test_ascii_hex_encoding_decodes_the_software_release():
    # 1001 D0D0 holds "4.2.11" as ASCII hex digits written in ASCII (DISCOVERIES.md, docs/findings.md).
    sig = {"id": "release", "encoding": "ascii-hex"}
    assert decode.decode(sig, bytes.fromhex("333432653332326533313331")) == "4.2.11"


def test_ascii_hex_encoding_applies_to_a_byte_slice():
    sig = {"id": "release", "offset": 2, "len": 12, "encoding": "ascii-hex"}
    assert decode.decode(sig, bytes.fromhex("ffff" + "333432653332326533313331" + "00")) == "4.2.11"


def test_ascii_hex_encoding_bad_input_is_an_error_not_a_guess():
    sig = {"id": "release", "encoding": "ascii-hex"}
    with pytest.raises(ValueError):
        decode.decode(sig, bytes.fromhex("2e2e"))  # ".." is not a hex digit


def test_repeat_returns_one_value_per_element():
    # 1635 DA31 shape: 130 x u16 cell-group voltages in mV; valid count is in sibling EE19, so a fixed count.
    sig = {"id": "cell_group_mv", "repeat": {"count": 3, "len": 2}}
    assert decode.decode(sig, bytes.fromhex("0ea30fa0ffff")) == [3747, 4000, 65535]


def test_repeat_scales_each_element():
    # 1635 EE83 shape: 30 temperatures, 0.01 C with a -50 offset; valid count is in sibling EE20.
    sig = {"id": "pack_temps", "repeat": {"count": 3, "len": 2, "scale": 0.01, "add": -50}}
    assert decode.decode(sig, bytes.fromhex("16440fa01684")) == [pytest.approx(7.0), pytest.approx(-10.0), pytest.approx(7.64)]


def test_repeat_within_a_padded_payload():
    # 1BB3/1BB4 7022 shape: 32 segment bytes (two rows of 16) among ff padding.
    sig = {"id": "matrix_segments", "offset": 1, "len": 4, "repeat": {"count": 4, "len": 1}}
    assert decode.decode(sig, bytes.fromhex("10000f5000ff")) == [0, 15, 80, 0]


def test_repeat_with_raw_encoding_returns_hex_entries():
    # 1A12 D938 shape: rolling log, newest first, 10-byte entries whose field layout is not yet confirmed.
    sig = {"id": "window_log", "repeat": {"count": 2, "len": 10, "encoding": "raw"}}
    assert decode.decode(sig, bytes.fromhex("aa" * 10 + "bb" * 10)) == ["aa" * 10, "bb" * 10]


def test_repeat_short_payload_is_an_error_not_a_wrong_value():
    sig = {"id": "cell_group_mv", "repeat": {"count": 3, "len": 2}}
    with pytest.raises(ValueError):
        decode.decode(sig, bytes.fromhex("0ea3"))


def test_unquoted_hex_in_catalogue_is_rejected(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("- {id: x, module: 1635, did: \"4801\", name: n, confidence: C}\n")
    with pytest.raises(ValueError, match="quoted hex"):
        decode.load(str(p))


# -- decoder extensions ------------------------------------------------------
def test_ascii_encoding():
    sig = {"id": "part", "encoding": "ascii"}
    assert decode.decode(sig, b"P3145678\x00\x00") == "P3145678"


def test_utf16_encodings():
    assert decode.decode({"id": "u", "encoding": "utf-16le"}, "SOFTWARE".encode("utf-16-le")) == "SOFTWARE"
    assert decode.decode({"id": "u", "encoding": "utf-16be"}, "SOFTWARE".encode("utf-16-be")) == "SOFTWARE"


def test_utf8_encoding():
    assert decode.decode({"id": "u", "encoding": "utf-8"}, "Batterie".encode()) == "Batterie"


def test_little_endian_integer():
    sig = {"id": "v", "type": "u", "len": 2, "endian": "little", "scale": 0.1}
    assert decode.decode(sig, bytes.fromhex("e803")) == pytest.approx(100.0)


def test_repeat_count_from_a_sibling_did():
    sig = {"id": "cells", "repeat": {"len": 2,
                                     "count_from": {"did": "EE19", "offset": 0, "len": 2, "max": 4}}}
    context = {0xEE19: bytes.fromhex("0002")}
    assert decode.decode(sig, bytes.fromhex("0ea30fa0ffffffff"), context) == [3747, 4000]


def test_repeat_count_from_is_clamped_and_needs_context():
    sig = {"id": "cells", "repeat": {"len": 2, "count_from": {"did": "EE19", "max": 2}}}
    assert decode.decode(sig, bytes.fromhex("000100020003"), {0xEE19: bytes.fromhex("0009")}) == [1, 2]
    with pytest.raises(ValueError, match="context"):
        decode.decode(sig, bytes.fromhex("00010002"), None)
    with pytest.raises(ValueError, match="missing"):
        decode.decode(sig, bytes.fromhex("00010002"), {})


def test_describe_passes_the_context():
    sig = {"id": "cells", "repeat": {"len": 2, "count_from": {"did": "EE19"}}}
    out = decode.describe([sig], bytes.fromhex("00010002"), {0xEE19: bytes.fromhex("0001")})
    assert out == "cells=[1]"


def test_dtc_registry_loader(tmp_path):
    p = tmp_path / "dtc.yaml"
    p.write_text('- {dtc: "D12345", name: "example", module: "1601"}\n')
    reg = decode.load_dtcs(str(p))
    assert reg[0xD12345]["name"] == "example"


def test_dtc_registry_rejects_bad_code(tmp_path):
    p = tmp_path / "dtc.yaml"
    p.write_text('- {dtc: "123", name: "short"}\n')
    with pytest.raises(ValueError, match="6-hex"):
        decode.load_dtcs(str(p))


FAILURE_TYPES = decode.load_failure_types(os.path.join(REPO, "catalogue", "dtc-failure-types.yaml"))


def test_failure_types_catalogue():
    assert FAILURE_TYPES[0x00] == "No failure type information"
    assert FAILURE_TYPES[0x87] == "Missing message" and FAILURE_TYPES[0x4B] == "Over temperature"
    assert [FAILURE_TYPES[b] for b in (0x11, 0x12, 0x13, 0x16, 0x17)] == [
        "Circuit short to ground", "Circuit short to battery", "Circuit open",
        "Circuit voltage below threshold", "Circuit voltage above threshold"]
    assert FAILURE_TYPES[0x9D] == "Component or system under temperature" and FAILURE_TYPES[0xA1] == "System voltage"
    assert not {0x0A, 0x8C} & set(FAILURE_TYPES)  # left out: the file header says so
    with open(os.path.join(REPO, "catalogue", "dtc-failure-types.yaml")) as f:
        for e in yaml.safe_load(f):
            tags = set(e["sources"].split(", "))
            assert tags <= {"mack", "penta", "ford", "d13", "lists", "article"}, e
            if e["ftb"] in ("7C", "99", "9D", "A1"):  # fewer than two separate sources; the file header says so
                assert tags <= {"penta", "d13"}, e
                continue
            assert len({"volvo group" if t in ("mack", "penta", "d13") else t for t in tags}) >= 2, e


@pytest.mark.parametrize("text,match", [
    ("- {ftb: 11, name: x}", "2-hex"), ('- {ftb: "111", name: x}', "2-hex"), ('- {ftb: "G1", name: x}', "2-hex"),
    ("- {name: x}", "2-hex"), ('- {ftb: "11"}', "no name"), ('- {ftb: "11", name: " "}', "no name"),
    ('- {ftb: "1a", name: x}\n- {ftb: "1A", name: y}', "twice")])
def test_failure_types_loader_rejects_bad_entries(tmp_path, text, match):
    p = tmp_path / "ft.yaml"
    p.write_text(text + "\n")
    with pytest.raises(ValueError, match=match):
        decode.load_failure_types(str(p))


def test_failure_types_missing_or_empty_file_is_fine(tmp_path):
    assert decode.load_failure_types(str(tmp_path / "none.yaml")) == {}
    (tmp_path / "empty.yaml").write_text("")
    assert decode.load_failure_types(str(tmp_path / "empty.yaml")) == {}


@pytest.mark.parametrize("dtc,code,rng", [
    (0x000000, "P0000-00", "standard"), (0x0FFFFF, "P0FFF-FF", "standard"), (0x100000, "P1000-00", "maker"),
    (0x1FFFFF, "P1FFF-FF", "maker"), (0x200000, "P2000-00", "standard"), (0x2FFFFF, "P2FFF-FF", "standard"),
    (0x300000, "P3000-00", "mixed"), (0x3FFFFF, "P3FFF-FF", "mixed"),
    (0x400000, "C0000-00", "standard"), (0x500000, "C1000-00", "maker"), (0x6FFFFF, "C2FFF-FF", "maker"),
    (0x7FFFFF, "C3FFF-FF", "mixed"), (0x800000, "B0000-00", "standard"), (0x9B4835, "B1B48-35", "maker"),
    (0xAFFFFF, "B2FFF-FF", "maker"), (0xBFFFFF, "B3FFF-FF", "mixed"), (0xC00000, "U0000-00", "standard"),
    (0xD00000, "U1000-00", "maker"), (0xEFFFFF, "U2FFF-FF", "maker"), (0xF00000, "U3000-00", "mixed"),
    (0xFFFFFF, "U3FFF-FF", "mixed")])
def test_dtc_code_and_range(dtc, code, rng):
    assert (decode.dtc_code(dtc), decode.dtc_range(dtc)) == (code, rng)


@pytest.mark.parametrize("bad", [-1, 0x1000000])
def test_dtc_code_rejects_more_than_three_bytes(bad):
    with pytest.raises(ValueError, match="3 bytes"):
        decode.dtc_code(bad)


def test_dtc_label():
    names = {0x0AA800: {"name": "P0AA8-00 Isolation sensor"}, 0x127900: {"name": "P127900, a bulletin code"}}
    ft = {0x00: "No failure type information", 0x35: "Signal high time above maximum"}
    assert decode.dtc_label(0x0AA800, names, ft) == "P0AA8-00 Isolation sensor; failure type 00: No failure type information"
    assert decode.dtc_label(0x127900, names, ft) == "P1279-00 a bulletin code; failure type 00: No failure type information"
    assert decode.dtc_label(0x9B4835, names, ft) == (
        "B1B48-35 maker's own code, meaning not known; failure type 35: Signal high time above maximum")
    assert decode.dtc_label(0x00018C, names, ft) == (
        "P0001-8C standard code, no description found; failure type 8C: meaning not known")
    assert "standard or maker's own not settled, meaning not known" in decode.dtc_label(0xF5DB00, names, ft)


def test_dtc_label_uses_the_sae_description_for_an_unlisted_ending():
    names = {0x056200: {"name": "P0562-00 System voltage low", "source": decode.SAE_SOURCE},
             0x0AA800: {"name": "P0AA8-00 Bulletin text", "source": "https://example.invalid/tj"}}
    ft = {0x16: "Circuit voltage below threshold"}
    assert decode.dtc_label(0x056216, names, ft) == (
        "P0562-16 System voltage low; failure type 16: Circuit voltage below threshold")
    assert decode.describe_dtc(0x056216, names, ft)["name"] == "P0562-16 System voltage low"
    assert decode.describe_dtc(0x0AA816, names, ft)["name"] is None  # a bulletin speaks for its own ending only


@pytest.mark.parametrize("text,match", [
    ('- {dtc: "D12345"}', "no name"), ('- {dtc: "D12345", name: 12}', "no name"),
    ('- {dtc: "D12345", name: x}\n- {dtc: "d12345", name: y}', "twice")])
def test_dtc_registry_rejects_bad_names_and_duplicates(tmp_path, text, match):
    p = tmp_path / "dtc.yaml"
    p.write_text(text + "\n")
    with pytest.raises(ValueError, match=match):
        decode.load_dtcs(str(p))


def test_every_named_dtc_opens_with_its_own_code():
    for dtc, e in decode.load_dtcs(os.path.join(REPO, "catalogue", "dtc.yaml")).items():
        assert e["name"].replace("-", "", 1).startswith(decode.dtc_code(dtc).replace("-", "")), e
        assert decode._without_code(dtc, e["name"]) not in ("", e["name"]), e  # else --names prints the code twice


with open(os.path.join(REPO, "catalogue", "hardware.yaml")) as f:
    HARDWARE = yaml.safe_load(f)


def test_hardware_covers_every_module_once():
    addrs = [m["addr"] for m in HARDWARE["modules"]]
    assert sorted(addrs) == sorted(m["addr"] for m in MODULES)
    # labels are copied from modules.yaml (which the public site shows); keep the two from drifting apart
    assert {m["addr"]: m["label"] for m in HARDWARE["modules"]} == {m["addr"]: str(m["label"]) for m in MODULES}


def test_hardware_fields_are_part_numbers_only():
    # Part numbers are shared by every car of a build; serials (F18C and friends) are per-car and must never land here.
    allowed = {"addr", "label", "core", "delivery", "core_80", "f18a", "box", "part", "note"}
    for m in HARDWARE["modules"]:
        assert set(m) <= allowed, m["addr"]
        assert re.fullmatch(r"\d{10} [A-Z]", m["core"]) and re.fullmatch(r"\d{10} [A-Z]", m["delivery"]), m["addr"]
        assert re.fullmatch(r"\d{8} [A-Z]{2}", m["core_80"]), m["addr"]
    for c in HARDWARE["components"]:
        assert set(c) == {"name", "detail", "conf", "source"}, c["name"]


def test_hardware_part_numbers_fit_every_reply_length():
    """Every part number DID that answers is listed, and the listed numbers fill the reply (docs/did-map.csv) exactly."""
    from p4doip import decode
    from p4doip.site import gate
    with open(os.path.join(REPO, "catalogue", "hardware.yaml")) as f:
        parts = gate.load_parts(f.read())
    entries = decode.load_did_entries(os.path.join(REPO, "catalogue", "dids.yaml"))
    want = {}
    with open(os.path.join(REPO, "docs", "did-map.csv")) as f:
        for r in csv.DictReader(f):
            entry = decode.did_entry(entries, r["module"], r["did"]) or {}
            if r["status"] == "ok" and "part number" in entry.get("name", "") and not entry.get("private"):
                want[r["module"], r["did"]] = (int(r["length_bytes"]), entry["name"])
    assert {(a, d) for a, dids in parts.items() for d in dids} == set(want) and len(want) == 525
    for (addr, did), (length, name) in want.items():
        values = parts[addr][did]
        size = sum(len(v.split()[0]) // 2 + 3 for v in values) + name.startswith("list of")
        if "record" in name or "as text" in name:
            assert size <= length + 3 and len(values) == len(set(values)), (addr, did)
            continue
        assert size == length and len({len(v.split()[0]) for v in values}) == 1, (addr, did)


def test_hardware_has_no_bare_eight_digit_numbers():
    # ECU serials (F18C) are 8 digits; the only 8-digit numbers allowed are core_80 parts ("80012345 AA") and the
    # placeholder serials named in the header comment.
    with open(os.path.join(REPO, "catalogue", "hardware.yaml")) as f:
        text = f.read()
    found = set(re.findall(r"(?<![\d,])\d{8}(?![\d,]| [A-Z]{2}\b)", text))
    assert found <= {"12345678", "99999999"}


def test_hardware_shared_units_name_both_addresses():
    boxes = {}
    for m in HARDWARE["modules"]:
        if "box" in m:
            boxes.setdefault(m["box"], set()).add(m["addr"])
    assert boxes and all(len(members) >= 2 for members in boxes.values())
    assert boxes and all(set(b.split("+")) == members for b, members in boxes.items())
    by_addr = {m["addr"]: m for m in HARDWARE["modules"]}
    for members in boxes.values():  # one physical unit carries one hardware part
        assert len({(by_addr[a]["core"], by_addr[a]["core_80"]) for a in members}) == 1, members


PART = re.compile(r"\b(?:66|88)\d{8}\b")  # Geely-format catalogue part numbers, shared by every car of a build


def test_hardware_free_text_hides_no_identifiers():
    # Free-text fields must pass privacy.mask once catalogue part numbers are set aside: a pasted serial, VIN,
    # TPMS ID or phone number would be changed by it.
    texts = [str(m[k]) for m in HARDWARE["modules"] for k in ("f18a", "part", "note") if k in m]
    texts += [str(c[k]) for c in HARDWARE["components"] for k in ("name", "detail", "source")]
    for t in texts:
        bare = PART.sub("", t)
        assert privacy.mask(bare) == bare, t


def test_hardware_components_are_sourced():
    for c in HARDWARE["components"]:
        assert c["source"] and c["conf"] in ("C", "P", "doc", "owner"), c["name"]


def test_software_timeline_is_ordered_and_gapless():
    # Records will be mapped to releases by these dates: a bad boundary would file readings under the wrong release.
    import datetime

    with open(os.path.join(REPO, "catalogue", "software.yaml")) as f:
        timeline = yaml.safe_load(f)
    assert timeline and len({e["release"] for e in timeline}) == len(timeline)
    for e in timeline:
        assert isinstance(e["release"], str) and isinstance(e["from"], str)
        datetime.date.fromisoformat(e["from"])
    for e, nxt in zip(timeline, timeline[1:]):
        assert isinstance(e["to"], str), "only the last entry may be open: %s" % e["release"]
        datetime.date.fromisoformat(e["to"])
        assert e["from"] <= e["to"] == nxt["from"], (e, nxt)
    assert not timeline[-1].get("to"), "the last entry is the current release"


# -- catalogue vs docs/did-map.csv (the recorded answer length of every module/DID) ------------------------
import csv  # noqa: E402

with open(os.path.join(REPO, "docs", "did-map.csv"), newline="") as f:
    DIDMAP = {(r["module"], r["did"]): r for r in csv.DictReader(f)}

# Modules that answer DD01 with something other than the shared odometer: 1213 reads 000000, 1615 ffffff,
# and 1635 carries its own counter that runs ahead and rises while parked (docs/findings.md, common block).
ODOMETER_EXCLUDED = {"1213", "1615", "1635"}


def _span(sig):
    """Bytes the decode needs from the payload: offset + len, or offset + count x element len for a repeat."""
    need = sig.get("offset", 0) + sig.get("len", 0)
    r = sig.get("repeat")
    if r and "count" in r:
        need = max(need, sig.get("offset", 0) + r["count"] * r["len"])
    return need


# other_car: a signal read only on another owner's car (it does not answer here), so this car's did-map cannot check it.
SIG_MODULES = [(s, m) for s in SIGNALS if "other_car" not in s for m in s["module"].split(",")]


@pytest.mark.parametrize("sig,mod", SIG_MODULES, ids=["%s@%s" % (s["id"], m) for s, m in SIG_MODULES])
def test_signal_did_answers_on_each_listed_module_and_fits(sig, mod):
    row = DIDMAP.get((mod, sig["did"]))
    assert row is not None and row["status"] == "ok", "%s:%s not an ok row in did-map.csv" % (mod, sig["did"])
    assert _span(sig) <= int(row["length_bytes"])


def test_whole_payload_examples_match_a_recorded_length():
    bad = []
    for s, ex in EXAMPLES:
        if "len" in s or "other_car" in s:
            continue
        lengths = {int(DIDMAP[(m, s["did"])]["length_bytes"]) for m in s["module"].split(",")
                   if (m, s["did"]) in DIDMAP}
        if len(ex["raw"]) // 2 not in lengths:
            bad.append((s["id"], ex["raw"][:20], sorted(lengths)))
    assert bad == []


def _answering(did):
    return {m for (m, d), r in DIDMAP.items() if d == did and r["status"] == "ok"}


def _modules_of(sig_id):
    return set(next(s for s in SIGNALS if s["id"] == sig_id)["module"].split(","))


def test_power_mode_lists_every_module_that_answers_dd0a():
    assert _modules_of("power_mode") == _answering("DD0A")


def test_odometer_lists_every_dd01_module_except_the_known_odd_ones():
    assert ODOMETER_EXCLUDED <= _answering("DD01")
    assert _modules_of("odometer") == _answering("DD01") - ODOMETER_EXCLUDED


def test_other_car_signals_do_not_answer_here():
    # other_car is only for DIDs this car does not answer; a DID that answers here is checked like any other.
    for s in SIGNALS:
        if "other_car" in s:
            for m in s["module"].split(","):
                row = DIDMAP.get((m.strip().upper(), s["did"].strip().upper()))
                assert row is None or row["status"] != "ok", "%s: %s:%s answers here, drop other_car" % (s["id"], m, s["did"])


@pytest.mark.parametrize("key", ["other_car", "tested_on"])
@pytest.mark.parametrize("bad", ['""', '"  "', "true", "null", "1"])
def test_other_car_must_be_a_non_empty_string(tmp_path, bad, key):
    from p4doip import decode
    p = tmp_path / "signals.yaml"
    p.write_text('- {id: x, module: "1635", did: "F4B2", name: x, confidence: P, %s: %s}\n' % (key, bad))
    with pytest.raises(ValueError, match=key):
        decode.load(str(p))


def test_other_car_names_the_car(tmp_path):
    from p4doip import decode
    p = tmp_path / "signals.yaml"
    p.write_text('- {id: x, module: "1635", did: "F4B2", name: x, confidence: P, other_car: "US-spec, issue #2"}\n')
    assert decode.load(str(p))[0]["other_car"] == "US-spec, issue #2"


def test_other_car_and_tested_on_are_not_both_set(tmp_path):
    from p4doip import decode
    p = tmp_path / "signals.yaml"
    p.write_text('- {id: x, module: "1635", did: "F4B2", name: x, confidence: P, other_car: "a", tested_on: "b"}\n')
    with pytest.raises(ValueError, match="not both"):
        decode.load(str(p))
