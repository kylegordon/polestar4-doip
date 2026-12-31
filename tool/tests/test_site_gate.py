"""The public site's privacy gate: dates reduced on the way in, identifiers caught on the way out."""
import os

import pytest

from p4doip.site import gate

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FAKE_VIN = "YSM" + "4ZPAA0TF000000"  # split so this file never holds a whole VIN


@pytest.fixture(scope="module")
def patterns():
    with open(os.path.join(REPO, "scripts", "patterns.txt")) as f:
        return gate.load_patterns(f.read())


@pytest.mark.parametrize("raw,want", [
    ("seen 2026-11-14", "seen November 2026"),
    ("entry 2026.11.12 correction", "entry November 2026 correction"),
    ("release 2026.11.14.2 notes", "release November 2026 notes"),
    ("(2026-11-14 16:32, parked)", "(November 2026, parked)"),
    ("on 2026/01/05", "on January 2026"),
    ("changed at 16:01-16:02 on the drive", "changed at a recorded time on the drive"),
    ("at 09:15:30 exactly", "at a recorded time exactly"),
    ("snap_2026-11-14_16:01 x", "snap_November 2026 x"),
    ("t 2026-11-14T16:01Z", "t November 2026"),
    ("folder 20261114T160130", "folder November 2026"),
    ("log 20261114_1601 x", "log November 2026 x"),
    ("on 2026-11-14 1500 frames", "on November 2026 1500 frames"),
])
def test_reduce_dates(raw, want):
    assert gate.reduce_dates(raw) == want


@pytest.mark.parametrize("text", ["1A01:4209 and 1601:D928", "release 4.2.11", "1635:4801 SoC", "x 0.08 V",
                                  "December 2025", "ratio 3:1", "P417_4.2.11_x", "Nov 2026"])
def test_reduce_dates_leaves_did_references_and_versions(text):
    assert gate.reduce_dates(text) == text


def test_clean_masks_identifiers_after_dates():
    assert gate.clean("part 6608017285 on 2026-11-14") == "part [number hidden] on November 2026"
    assert FAKE_VIN not in gate.clean("vin " + FAKE_VIN)


def kinds(text, patterns):
    return {k for _n, k in gate.scan_text(text, patterns)}


def test_clean_page_passes(patterns):
    assert gate.scan_text("<p>1635:4801 state of charge, November 2026, release 4.2.11</p>\n", patterns) == []


@pytest.mark.parametrize("text", [
    "vin " + FAKE_VIN,                                                     # plain
    "vin " + "\x00".join(FAKE_VIN),                                        # UTF-16 text (NUL lanes)
    "hex " + FAKE_VIN.encode().hex(),                                      # hex-wrapped
    "hex " + FAKE_VIN.encode("utf-16-le").hex(),                           # hex of UTF-16LE
    "hex " + FAKE_VIN.encode("utf-16-be").hex(),                           # hex of UTF-16BE
])
def test_planted_vin_is_caught(patterns, text):
    hits = gate.scan_text("<p>ok</p>\n<p>" + text + "</p>\n", patterns)
    assert hits and all(n == 2 for n, _k in hits)


def test_twelve_digit_serial_is_caught(patterns):
    assert "privacy.mask would change it" in kinds("serial 1234" + "5678" + "9012", patterns)


def test_shared_pattern_is_caught(patterns):
    assert any(k.startswith("matches shared pattern") for k in kinds("x " + FAKE_VIN, patterns))
    assert any(k.startswith("matches shared pattern") for k in kinds("/ho" + "me/someone/x", patterns))


@pytest.mark.parametrize("text", ["on 2026-11-14", "on 14 November", "Nov 14th", "release 2026.11.12",
                                  "log_2026-11-14.md", "14/11/2026", "14.11.2026", "11-14-2026", "14/11/26",
                                  "20261114", "snap-20261114T160130", "November 14 2026", "Nov. 14",
                                  "on the 14th of November", "on 14/11/2026.", "2026_11_14", "14-Nov-2026",
                                  "Nov14", "2026-1-5"])
def test_exact_date_is_caught(patterns, text):
    assert "exact date" in kinds(text, patterns)


def test_time_of_day_is_caught(patterns):
    assert "time of day" in kinds("at 16:32 parked", patterns)


def test_findings_never_show_the_value(patterns, tmp_path):
    (tmp_path / "p.html").write_text("vin %s\n" % FAKE_VIN)
    problems = gate.scan_dir(str(tmp_path), patterns)
    assert problems and not any(FAKE_VIN in p for p in problems)
    assert problems[0].startswith("p.html:1:")


def test_utf16_file_is_decoded_and_caught(patterns, tmp_path):
    (tmp_path / "x.txt").write_bytes(("vin %s\n" % FAKE_VIN).encode("utf-16"))
    assert gate.scan_dir(str(tmp_path), patterns)


def test_empty_output_is_a_failure(patterns, tmp_path):
    assert gate.scan_dir(str(tmp_path), patterns) == ["%s: no files to scan" % tmp_path]


def test_pattern_file_must_have_patterns():
    with pytest.raises(ValueError):
        gate.load_patterns("# only a comment\n\n")


@pytest.mark.parametrize("text", ["release 4.2.11", "P417_4.2.11_EU", "November 2026", "Nov 2026", "1A01:4209"])
def test_versions_and_months_are_not_dates(patterns, text):
    assert gate.scan_text(text, patterns) == []


@pytest.mark.parametrize("text", [
    "YSM" + "4ZPAA0<wbr>TF000000",                  # split by a tag
    "&#89;SM" + "4ZPAA0TF000000",                   # entity
    "1234<b>56789</b>012",                          # digits split by markup
    "YSM" + "4ZPAA0\nTF000000",                    # split across lines
])
def test_identifier_split_by_markup_is_caught(patterns, text):
    assert gate.scan_text("<p>" + text + "</p>\n", patterns)


def test_hex_of_a_path_or_date_is_caught(patterns):
    assert gate.scan_text("x " + ("/ho" + "me/someone").encode().hex(), patterns)
    assert gate.scan_text("x " + "on 2026-11-14 ok".encode().hex(), patterns)
    assert gate.scan_text("x a" + FAKE_VIN.encode("utf-16-le").hex(), patterns)  # odd alignment


@pytest.mark.parametrize("pair", ["55.8#642, -4.2518", "55.8#642 -4.2518", "lat 55.8#642 lon -4.2518",
                                  "55.8#642N 4.2518W", "55.8#642;-4.2518"])
def test_coordinates_are_caught(patterns, pair):
    pair = pair.replace("#", "")  # '#' keeps this file itself clear of the pattern
    assert any(k.startswith("matches shared pattern") for k in kinds("at " + pair, patterns))


def test_symlink_in_output_is_a_failure(patterns, tmp_path):
    (tmp_path / "ok.html").write_text("fine\n")
    os.symlink(tmp_path / "ok.html", tmp_path / "link.html")
    assert any("symlink" in p for p in gate.scan_dir(str(tmp_path), patterns))


def test_crlf_pattern_file_is_refused():
    with pytest.raises(ValueError, match="CR"):
        gate.load_patterns("abc\r\ndef\r\n")


# A VIN whose hex has no long digit runs and whose UTF-16 hex does not start with a shared-pattern WMI:
# only the hex/UTF-16 decoding can catch these.
LETTER_VIN = "YSM" + "JZKLMNZJKLMNZJ"


@pytest.mark.parametrize("encoded", [LETTER_VIN.encode("utf-16-le").hex(), LETTER_VIN.encode("utf-16-be").hex(),
                                     "a" + LETTER_VIN.encode("utf-16-le").hex()])
def test_hex_utf16_vin_needs_the_decoder(patterns, encoded):
    hits = gate.scan_text("x " + encoded + "\n", patterns)
    assert (1, "identifier, path or date in UTF-16 or hex-wrapped text") in hits


def test_numbers_in_adjacent_table_cells_are_not_joined(patterns):
    assert gate.scan_text("<td>12345</td>\n<td>67890</td>\n<td>2026</td>\n<td>11</td>\n<td>14</td>\n", patterns) == []


def test_crlf_pattern_file_fails_the_cli(tmp_path, capsys):
    from p4doip.site.__main__ import main
    (tmp_path / "p.txt").write_bytes(b"abc\r\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "a.html").write_text("x\n")
    assert main(["scan", str(tmp_path / "out"), "--patterns", str(tmp_path / "p.txt")]) == 2


@pytest.mark.parametrize("raw", ["(2026-11-22 to 11-25; x)", "on 2026-11-21, 11-23, 12-07 and 12-08, left",
                                 "the colder 2026-11-12/13 drives", "watches, 2026-12-08/10/11): the",
                                 "2026-11-14 and 11-22 snapshots", "from 2026-11-13 to 2026-12-07, 12-08",
                                 "the 2026-11-12/13-14 drives", "2026-11-12/13th", "2026-11-22 then 11-25", "2026-11-22 (11-25)",
                                 "2026-11-22 And 11-25", "2026-11-22 + 11-25", "2026-11-22 11-25",
                                 "on 2026-11-22 and 11-25 a door was opened", "2026-12-06 and 12-07 reads",
                                 "2026-11-22 and 11-25 passes", "2026-11-22 and 11-25 timestamps", "2026-11-12-13 drives",
                                 "2026-11-12–13", "2026-11-12 / 13", "Nov 2026 to 11-25", "2026-11-22 and on 11-25",
                                 "2026-11-22 and then 11-25", "2026-11-22 (and the 11-25 drive)", "2026-11-22 till 11-25",
                                 "<code>2026-11-22</code> to <b>11-25</b>", "2026-11-22 &ndash; 11-25",
                                 "2026-11-22 or 11-25", "2026-11-22 through 11-25", "2026-11-22 until 11-25", "2026-11-22 and again 11-25",
                                 "2026-11-22, also 11-25", "2026-11-22 plus 11-25", "2026-11-22 vs 11-25", "2026-11-22 after 11-25",
                                 "2026-11-22 before 11-25", "2026-11-22 since 11-25", "2026-11-22 from 11-25", "2026-11-22 with 11-25",
                                 "2026-11-22 -- 11-25", "from 2026-11-22 to 11-25.", "the 2026-11-12/13.", "2026-11-12/3"])
def test_a_short_date_after_a_full_one_fails_the_output_scan(raw):
    text = gate.reduce_dates(raw)  # not rewritten: the day is still there, and the scan must say so
    # the whole scan: per line, then with markup removed
    assert any("exact date" in kind for _, kind in gate.scan_text(text, []))


@pytest.mark.parametrize("raw", ["2026-11-22: 30-31 / 11-12 / 6 / 19-20 A", "2026-11-22, 10-20 A at the wallbox",
                                 "2026-11-22 and 2026-12-07, 11-12 counts", "2026-11-22/4.3.0", "in 2026-11-22 it read 11-12",
                                 "the 2026-11-10/2026-11-11 scans", "2026-11-21, 2026-11-23 and 2026-12-07",
                                 "2026-11-22, 11-12 V", "2026-11-22, 11-12 s", "2026-11-22, 11-12 m", "2026-11-22, 11-12 x", "2026-11-22, 11-12%",
                                 "2026-11-22, 11-12 °C", "2026-11-22, 11-12 kW", "2026-11-22, 11-12 km", "2026-11-22, 11-12 mm",
                                 "2026-11-22, 11-12 ms", "2026-11-22, 11-12 min", "2026-11-22, 11-12 deg", "2026-11-22, 11-12 bytes",
                                 "2026-11-22, 11-12.5 V", "2026-11-22, 11-12-13"])
def test_number_ranges_and_full_dates_pass_the_output_scan(raw):
    assert gate._problems(gate.reduce_dates(raw), []) == [] and gate._view_problems(gate.reduce_dates(raw), []) == []


@pytest.mark.parametrize("text", [
    FAKE_VIN[:6] + "**" + FAKE_VIN[6:] + "**", FAKE_VIN[:6] + "\\" + FAKE_VIN[6:],
    "> " + FAKE_VIN[:6] + "\n> " + FAKE_VIN[6:], "v < 5 " + FAKE_VIN[:6] + "`" + FAKE_VIN[6:] + "` > 3",
    "123456**789012**", "at 16:**01**", "2026-**11**-14", "2026\\-11\\-14"])
def test_identifiers_split_by_markdown_marks_are_found(text, patterns):
    assert gate.scan_text(text + "\n", patterns)


@pytest.mark.parametrize("text", ["| 1001 | 65536 | 12345 |", "`123456` `789012`", "- **306** signals\n- **221** more"])
def test_ordinary_markdown_numbers_pass(text, patterns):
    assert gate.scan_text(text + "\n", patterns) == []


PARTS = {"1011": {"F1AA": ["6608141149 A"], "F12A": ["80016544 AA"]}}


@pytest.mark.parametrize("name, text, ok", [
    ("module-1011.html", "<code>6608141149 A</code>, <code>80016544 AA</code>", True),
    ("module-1011.md", "`6608141149 A`", True),
    ("module-1012.html", "<code>6608141149 A</code>", False),  # another module's page
    ("findings.html", "<code>6608141149 A</code>", False),
    ("module-1011.html", "<code>6608141149 B</code>", False),
    ("module-1011.html", "<code>6608141148 A</code>", False),
    ("module-1011.html", "<code>6608141149</code>", False),
    ("module-1011.html", "12 6608141149 A", False),
    ("module-1011.html", "16608141149 A", False),
    ("module-1011.html", "<code>6608141149 A</code> %s" % FAKE_VIN, False)])
def test_only_a_modules_own_part_numbers_pass_the_scan(tmp_path, patterns, name, text, ok):
    (tmp_path / name).write_text("<p>%s</p>\n" % text)
    assert (gate.scan_dir(str(tmp_path), patterns, PARTS) == []) is ok
    if "66" in text:
        assert gate.scan_dir(str(tmp_path), patterns)  # without the list, none passes


@pytest.mark.parametrize("did, value", [("F120", '"12345678"'), ("F120", "8001654412"), ("F120", "[]"), ("F120", '"123456789012 A"'),
                                        ("F18C", '"80016544 AA"'), ("ED20", '"80016544 AA"'), ("D917", '"6608141149 A"'), ("F1AA", '"6608141149 A"')])
def test_the_part_list_takes_nothing_but_part_numbers(did, value):
    text = 'modules:\n  - {addr: "1011", core: "6608141149 A"}\npart_numbers:\n  "1011": {%s: %s}\n'
    assert gate.load_parts(text % ("F120", '"80016544 AA"')) == {"1011": {"F1AA": ["6608141149 A"], "F120": ["80016544 AA"]}}
    with pytest.raises(ValueError):
        gate.load_parts(text % (did, value))


# -- forms the scan used to miss ---------------------------------------------------------------------------
_HEX = ("59", "53", "4d") + ("34",) * 14  # a made-up VIN as byte pairs


@pytest.mark.parametrize("text", [
    ":".join(_HEX), " ".join(_HEX), ", ".join("0x" + b for b in _HEX), "-".join(_HEX),
    "57" + "\u00b0 42' 12.5\" N", "57" + "\u00b0 42.123\u2032 N", "N 57" + "\u00b0 42.123'", "57.70" + "49\u00b0 N",
    "57.70" + "49\u00b0, 11.97" + "46\u00b0", "57&deg; 42&#x27; 12&quot; N",
    "VIN YSM" + "ED3KA4 PL000000"])
def test_degree_form_positions_and_separated_hex_vins_are_caught(patterns, text):
    assert gate.scan_text(text, patterns)


@pytest.mark.parametrize("text", ["seen on 2026-11-12 and 13", "from 2026-11-12, and 13.", "on 14.11.26",
                                  "the log ownertest1214.out", "pi-watch-drive_1114.log"])
def test_short_dates_are_caught(patterns, text):
    assert gate.scan_text(gate.clean(text), patterns)


@pytest.mark.parametrize("text", ["release 4.2.11", "version 20.30.10", "an angle of 12.5\u00b0",
                                  "22\u00b0C and 2.4\u00b0", "November 2026 and 13 reads", "December 2026 and 03 -> 04 later", "<p>December 2026 and 03 -&gt; 04</p>", "November 2026 and 12 V",
                                  "scan-1201.jsonl", "log 1231 counts", "59 53 volts"])
def test_new_forms_leave_ordinary_text(patterns, text):
    assert not gate.scan_text(text, patterns)


@pytest.mark.parametrize("text", ["Built from commit <code>dec5cc7</code>.", "version feb12ab, x", "commit dec1e0f4a9b"])
def test_a_commit_id_that_cannot_be_a_date_passes(patterns, text):
    assert not gate.scan_text(text, patterns)


@pytest.mark.parametrize("text", ["on dec5", "Dec5cc7", "DEC5CC7", "dec5th", "dec5cc", "dec 5cc7ab", "dec-5cc7ab",
                                  "dec5cc7x", "dec5b2026", "5dec", "1 Feb", "feb12", "dec24dec25"])
def test_anything_that_could_be_a_date_still_fails(patterns, text):
    assert gate.scan_text(text, patterns)
