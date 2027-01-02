"""catalogue/networks.yaml, its loader, and scripts/networks.py, which compares it with the fault code lists in runs/."""
import importlib.util
import os

import pytest
import yaml

from p4doip import decode, faults

from conftest import REPO

spec = importlib.util.spec_from_file_location("networks", os.path.join(REPO, "scripts", "networks.py"))
N = importlib.util.module_from_spec(spec)
spec.loader.exec_module(N)
PATH = os.path.join(REPO, "catalogue", "networks.yaml")
NETS = decode.Networks({"C03788": {"code": "U0037", "modules": ["1A01", "1A12"]}}, {"1650"}, {"1B61"})
GOOD = {"1A01": [["C03788", "C03787"]], "1A12": [["C03788"], ["C03788"]], "1650": [["123488"]]}


def saved(lists, silent=("1B61",), no_list=None):
    """The reads of a module are a day apart, oldest first."""
    reads = {m: [faults.Read(i * 86400.0, "supported", dict.fromkeys(codes, 0)) for i, codes in enumerate(ls)] for m, ls in lists.items()}
    return faults.Saved(reads, dict.fromkeys(silent, 1), {}, no_list or {})


def test_every_module_is_in_one_group():
    nets = decode.load_networks(PATH)
    with open(os.path.join(REPO, "catalogue", "modules.yaml")) as f:
        known = {m["addr"] for m in yaml.safe_load(f)}
    assert {m for e in nets.named.values() for m in e["modules"]} | nets.no_network | nets.no_list == known


def test_catalogue_agrees_with_the_fault_code_catalogue():
    """The standard codes, their names and their modules are the same in both files."""
    nets = decode.load_networks(PATH).named
    dtcs = {"%06X" % c: d for c, d in decode.load_dtcs(os.path.join(REPO, "catalogue", "dtc.yaml")).items()
            if c & 0xFF == decode.BUS_OFF and decode.dtc_code(c)[0] == "U"}
    standard = {c: e for c, e in nets.items() if decode.dtc_range(int(c, 16)) == "standard"}
    assert standard and set(standard) == set(dtcs) == {c for c, e in nets.items() if e.get("name")}
    for c, e in standard.items():
        assert dtcs[c]["name"] == "%s-88 %s" % (e["code"], e["name"]) and dtcs[c]["module"].split(",") == e["modules"]


@pytest.mark.parametrize("change,want", [
    ({}, []),
    ({"1A12": [["C03788"], ["C03787"]]}, ["1A12 U0037-88: catalogued, but not in its newest list (1970-01-02)"]),
    ({"1A12": [["C03788"], []]}, ["1A12 U0037-88: catalogued, but not in its newest list (1970-01-02)"]),
    ({"1601": [["C03788"]]}, ["1601 U0037-88: not catalogued, but in its newest list (1970-01-01)"]),
    ({"1A01": [["C03788"], ["C03788", "DC4088"]]}, ["1A01 U1C40-88: not catalogued, but in its newest list (1970-01-02)"]),
    ({"1650": [["C03788"]]}, ["1650 U0037-88: not catalogued, but in its newest list (1970-01-01)"]),
    ({"1601": [["C03787", "505B88"]]}, ["1601: its newest list (1970-01-01) names no network, and it is not under no_network"]),
    ({"1A12": []}, ["1A12: no list in runs/, and it is not under no_list"]),
    ({"1B61": [["C03787"]]}, ["1B61: under no_list, but it gave 1 list(s)"])])
def test_differences(change, want):
    assert N.compare(NETS, saved({**GOOD, **change}))[0] == want


def test_a_change_after_an_update_is_settled_by_cataloguing_it():
    """A code gained and one lost: once the catalogue has them, the old lists are history."""
    lists = {"1A01": [["C03788"]], "1A12": [["DC4088"], ["DC4088"], ["C03788"]], "1650": [[]]}
    assert N.compare(NETS, saved(lists)) == ([], [
        "1A12 U0037-88: in 1 of its 3 lists, the first of them 1970-01-03, the last 1970-01-03",
        "1A12 U1C40-88: in 2 of its 3 lists, the first of them 1970-01-01, the last 1970-01-02"])


def test_a_module_that_never_answers_is_named():
    assert N.compare(NETS, saved(GOOD, silent=("1B61", "1202")))[0] == ["1202: no list in runs/, and it is not under no_list"]


def test_requests_without_a_list_after_the_newest_are_said():
    s = saved(GOOD, no_list={"1A12": [0.5, 90000.0, 99999.0], "1A01": [-1.0]})
    assert N.compare(NETS, s) == ([], ["1A12: 2 later request(s) without a list, so this rests on the list of 1970-01-02"])


def test_a_stored_list_proves_nothing():
    s = saved(GOOD)
    s.reads["1A12"].append(faults.Read(9e9, "stored", {}))
    assert N.compare(NETS, s) == ([], [])


ENTRY = '{code: U0037, dtc: "C03788", modules: "1A01"}'


def text(*entries, tail='no_network: "1650"\nno_list: "1B61"\n'):
    return "networks:\n" + "".join("- %s\n" % x for x in entries) + tail


@pytest.mark.parametrize("bad,match", [
    (text('{code: U0037, dtc: "C03787", modules: "1A01"}'), "bus-off"), (text('{code: U0038, dtc: "C03788", modules: "1A01"}'), "not U0038"),
    (text('{code: U0037, dtc: "C03788", modules: "1A12,1A01"}'), "in order"), (text('{code: U0037, dtc: "C03788", modules: "1A01,1A01"}'), "in order"),
    (text('{code: U0037, dtc: "C03788", modules: 1001}'), "quoted"), (text(ENTRY, ENTRY), "twice"), (text(ENTRY, tail='no_list: "1B61"\n'), "no_network"),
    (text(ENTRY, tail='no_network: "1650"\nno_list: "1A01"\n'), "more than one group: 1A01"), ("", "nothing else")])
def test_a_wrong_file_is_refused(tmp_path, bad, match):
    p = tmp_path / "n.yaml"
    p.write_text(bad)
    with pytest.raises(ValueError, match=match):
        decode.load_networks(str(p))


@pytest.mark.parametrize("entry,match", [
    ('{code: U0111, module: "1601", from: "1635", match: plain}', "no such code"), ('{code: U0111, module: "1631", from: "1635", match: sure}', "plain or guess"),
    ('{code: U0111, module: "1631", from: "1631", match: plain}', "one other module"), ('{code: U0111, module: "1637,1631", from: "1635", match: plain}', "in order"),
    ('{code: U0111, module: "1631", from: "1635,1637", match: plain}', "one other module")])
def test_a_wrong_link_is_refused(tmp_path, entry, match):
    p = tmp_path / "l.yaml"
    p.write_text('expects:\n- %s\nvalues:\n- {name: "Speed", modules: "1601,1701"}\n' % entry)
    with pytest.raises(ValueError, match=match):
        decode.load_links(str(p), decode.load_dtcs(os.path.join(REPO, "catalogue", "dtc.yaml")))


LINK = '{code: U0111, module: "1631", from: "1635", match: plain}'


def test_codes_about_another_module_are_found_however_they_are_written():
    got = decode.link_codes({0xC12287: {"name": "Lost communication with X", "module": "1701"}, 0xC41183: {"name": "U0411-83 Invalid Data Received From Y", "module": "1631"},
                             0xC03788: {"name": "U0037-88 Vehicle Communication Bus B", "module": "1A01"}})
    assert got == {"U0122": ("Lost communication with X", {"1701"}), "U0411": ("Invalid Data Received From Y", {"1631"})}
    for bad in (None, "1701, 1999"):
        with pytest.raises(ValueError, match="needs the modules"):
            decode.link_codes({0xC12287: {"name": "Lost Communication With X", "module": bad}})


@pytest.mark.parametrize("links,values,match", [
    ([LINK, LINK.replace("1635", "1601")], ['{name: "Speed", modules: "1601,1701"}'], "once"),
    ([LINK], ['{name: "Speed", modules: "1601,1701"}', '{name: "Speed", modules: "1631,1637"}'], "each value once"),
    ([LINK], ['{name: "Speed", modules: "1601"}'], "two modules")])
def test_links_and_values_are_given_once(tmp_path, links, values, match):
    p = tmp_path / "l.yaml"
    p.write_text("".join("%s:\n%s" % (k, "".join("- %s\n" % x for x in xs)) for k, xs in (("expects", links), ("values", values))))
    with pytest.raises(ValueError, match=match):
        decode.load_links(str(p), decode.load_dtcs(os.path.join(REPO, "catalogue", "dtc.yaml")))


@pytest.mark.parametrize("code,body,end,said", [
    ("C03788", text(ENTRY), 0, "2 lists of supported codes read: no difference from each module"),
    ("C03787", text(ENTRY), 1, "1A01 U0037-88: catalogued, but not in its newest list (2026-12-22)"),
    (None, text(ENTRY), 2, "no lists of supported codes"), ("C03788", "networks: [", 2, "catalogue/networks.yaml"), ("C03788", text("5"), 2, "catalogue/networks.yaml")])
def test_exit_codes(tmp_path, monkeypatch, capsys, code, body, end, said):
    (tmp_path / "catalogue").mkdir()
    (tmp_path / "catalogue" / "networks.yaml").write_text(body)
    day = tmp_path / "runs" / "2026-12-22"
    day.mkdir(parents=True)
    for mod, raw in (("1A01", code), ("1650", "123400")) if code else ():
        (day / ("dtc-%s.jsonl" % mod)).write_text('{"kind": "supported", "status": "ok", "t": "2026-12-22T10:00:00+00:00", "raw": "590aff%s00"}\n' % raw)
    monkeypatch.setattr(N.store, "root", lambda: str(tmp_path))
    assert N.main() == end
    got = capsys.readouterr()
    assert said in got.out + got.err


@pytest.mark.parametrize("damage", ['{"kind": "supp\n{"kind": "supported"}\n', '{"kind": "supported", "status": "ok", "t": "2026-12-22T10:00:00+00:00", "raw": "590af"}\n'])
def test_a_damaged_file_is_not_no_difference(tmp_path, monkeypatch, capsys, damage):
    test_exit_codes(tmp_path, monkeypatch, capsys, "C03788", text(ENTRY), 0, "no difference")
    (tmp_path / "runs" / "2026-12-22" / "dtc-1601.jsonl").write_text(damage)
    assert N.main() == 2
    assert "not every list was read" in (err := capsys.readouterr().err) or "could not be read" in err


def test_an_unanswered_request_is_printed(tmp_path, monkeypatch, capsys):
    test_exit_codes(tmp_path, monkeypatch, capsys, "C03788", text(ENTRY), 0, "no difference")
    with open(tmp_path / "runs" / "2026-12-22" / "dtc-1A01.jsonl", "a") as f:
        f.write('{"kind": "stored", "status": "timeout", "t": "2026-12-23T10:00:00+00:00"}\n{"kind": "supported", "status": "timeout", "t": "2026-12-24T10:00:00+00:00"}\n')
    assert N.main() == 0
    assert "1A01: 1 later request(s) without a list, so this rests on the list of 2026-12-22" in capsys.readouterr().out
