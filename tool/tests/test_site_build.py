"""The public site build: right content, every hazard shown, no private data or exact dates in the output."""
import csv
import functools
import html
import itertools
import os
import re
import shutil
from html import unescape

import pytest
import yaml

pytest.importorskip("markdown", reason="markdown not installed: rebuild the image (./p4 build) or install tool/requirements.txt")

from p4doip import decode, hazards  # noqa: E402
from p4doip.site import build as site_build  # noqa: E402
from p4doip.site import diagram, gate  # noqa: E402
from p4doip.site.__main__ import main  # noqa: E402
from p4doip.site.inputs import Inputs  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# What the builder reads; a tree holding only these (plus poisoned private dirs) must build.
INPUTS = ["catalogue/signals.yaml", "catalogue/hazards.yaml", "catalogue/dids.yaml", "catalogue/hardware.yaml", "catalogue/modules.yaml", "catalogue/networks.yaml", "catalogue/links.yaml", "catalogue/dtc.yaml", "catalogue/software.yaml", "catalogue/checks.yaml", "docs/coverage.csv", "docs/did-map.csv", "docs/findings.md",
          "DISCOVERIES.md", "docs/did-entries.md", "docs/did-sessions.md", "scripts/patterns.txt"]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "out"
    inputs = Inputs(REPO, frozenset(INPUTS))
    pages = site_build.build(inputs, str(out), commit="0123456789abcdef")
    return out, pages, inputs


def blocked(last=" or "):
    """The reads never to be made, in words, from the hazards file: adding one there must not break these tests."""
    reads = ["%04X:%04X" % (h.module, h.did) for h in hazards.load(os.path.join(REPO, "catalogue", "hazards.yaml")) if h.action == "block"]
    return ", ".join(reads[:-1]) + last + reads[-1]


def page(site, name):
    return (site[0] / name).read_text()


def test_builds_the_phase1_pages(site):
    assert site[1] == ["index.html", "modules.html", "hazards.html", "signals.html", "findings.html", "networks.html", "help.html",
                       "contribute.html", "glossary.html", "ai.html"] + ["module-%s.html" % a for a in module_addrs()]


def test_networks_page_matches_the_catalogue(site):
    nets = decode.load_networks(os.path.join(REPO, "catalogue", "networks.yaml"))
    text = page(site, "networks.html")
    grid = text.split('<table class="grid">')[1].split("</table>")[0]
    codes = re.findall(r"<th><code>(\w+)</code></th>", grid)
    shown = {c: set() for c in codes}
    for row in re.findall(r"<tr><td>.*?</tr>", grid, re.S):
        addr = re.search(r"<code>(\w{4})</code>", row)[1]
        cells = re.findall(r'<td( class="on")?>(?:&#9679;|)</td>', row)
        assert len(cells) == len(codes)
        for c, on in zip(codes, cells):
            shown[c] |= {addr} if on else set()
    assert shown == {n["code"]: set(n["modules"]) for n in nets.named.values() if len(n["modules"]) > 1}
    alone, none, silent = (text.split("<h2>%s</h2>" % h)[1].split("<h2>")[0].split("<footer")[0]
                           for h in ("Named by one module only", "Modules that name no network", "Not known"))
    single = {}
    for n in nets.named.values():
        if len(n["modules"]) == 1:
            single.setdefault(n["modules"][0], []).append(n["code"])
    rows = [re.findall(r"<code>(\w+)</code>", row) for row in re.findall(r"<tr><td>.*?</tr>", alone, re.S)]
    assert {r[0]: r[1:] for r in rows} == single
    assert set(re.findall(r"<li><a [^>]*><code>(\w{4})", none)) == nets.no_network
    assert set(re.findall(r"<li><a [^>]*><code>(\w{4})", silent)) == nets.no_list
    assert "Provisional" in text and "\u25cf" in (site[0] / "networks.md").read_text()


def test_networks_page_draws_the_catalogued_links(site):
    links = decode.load_links(os.path.join(REPO, "catalogue", "links.yaml"))
    text = page(site, "networks.html")
    want = {(m, x["from"]): x["match"] == "plain" for x in links.expects for m in x["module"]}
    drawn = {(a, b): not guess for guess, a, b in re.findall(r'<path class="arrow( guess)?" data-a="(\w+)" data-b="(\w+)"', text)}
    assert drawn == want and len(want) == 19 and sum(want.values()) == 4
    assert sorted(re.findall(r'<g class="node" data-m="(\w+)"', text)) == sorted(module_addrs())
    rows = text.split("<h2>Who expects data from whom</h2>")[1].split("</table>")[0]
    shown = {tuple(re.findall(r"<code>(\w{4})</code>", r)): "Provisional" in r for r in re.findall(r"<tr><td>.*?</tr>", rows, re.S)}
    assert shown == want
    options = dict(re.findall(r'<option value="all:([\w,]+)">(.*?): \d+ modules', text))
    nets = decode.load_networks(os.path.join(REPO, "catalogue", "networks.yaml")).named.values()
    assert all(options.get(",".join(n["modules"])) for n in nets if len(n["modules"]) > 1)
    assert all(",".join(m) in options for m in links.values.values())


def test_a_guessed_code_keeps_its_grade_beside_a_plain_one(tmp_path):
    s = site_build.Site(Inputs(REPO, frozenset(INPUTS)), str(tmp_path / "out"))
    s.links.expects.append({"code": "U0110", "module": ["1635"], "from": "1637", "match": "plain"})
    s.links.expects.append({"code": "U0292", "module": ["1635"], "from": "1637", "match": "guess"})
    s.links.expects[:] = [x for x in s.links.expects if not (x["code"] == "U0110" and x["match"] == "guess")]
    (tmp_path / "out").mkdir()
    s.networks_page()
    text = (tmp_path / "out" / "networks.html").read_text()
    rows = re.findall(r"<tr><td>.*?</tr>", text.split("<h2>Who expects data from whom</h2>")[1].split("</table>")[0], re.S)
    pair = [(re.findall(r"\bU\w{4}\b", r), "Provisional" in r, "Unconfirmed" in r) for r in rows if re.findall(r"<code>(\w{4})</code>", r) == ["1635", "1637"]]
    assert pair == [(["U0110"], True, False), (["U0292"], False, True)]
    drawn = re.findall(r'<path class="arrow( guess)?" data-a="1635" data-b="1637"[^>]*><title>.*?(U\w{4})', text)
    assert drawn == [(" guess", "U0292"), ("", "U0110")]


def test_networks_drawing_is_laid_out_right(site):
    """Arrows start at the module that expects data and end at the other; no module box covers another."""
    text = page(site, "networks.html")
    w, h = (int(x) for x in re.search(r'<svg id="net" viewBox="0 0 (\d+) (\d+)"', text).groups())
    at = {m: (int(x), int(y)) for m, x, y in re.findall(r'data-m="(\w+)" transform="translate\((\d+) (\d+)\)"', text)}
    nw, nh = diagram.NODE_W, diagram.NODE_H
    assert all(0 <= x <= w - nw and 0 <= y <= h - nh for x, y in at.values())
    for a, b in itertools.combinations(at, 2):
        assert abs(at[a][0] - at[b][0]) >= nw or abs(at[a][1] - at[b][1]) >= nh, (a, b)

    def beside(m, x, y):
        return -5 <= x - at[m][0] <= nw + 5 and -5 <= y - at[m][1] <= nh + 5
    arrows = re.findall(r'data-a="(\w+)" data-b="(\w+)" d="M(-?\d+),(-?\d+) Q\S+ (-?\d+),(-?\d+)" marker-end="url\(#tip\)"', text)
    assert len(arrows) == text.count('<path class="arrow')
    for a, b, x1, y1, x2, y2 in arrows:
        assert beside(a, int(x1), int(y1)) and beside(b, int(x2), int(y2)), (a, b)


def test_modules_joined_through_others_share_a_box():
    assert diagram.joined({"A": ["1", "2"], "B": ["3", "4"], "C": ["2", "3"], "D": ["5", "6"], "E": ["7"]}) == [["1", "2", "3", "4"], ["5", "6"]]


def test_networks_tables_give_the_codes_and_values(site):
    links = decode.load_links(os.path.join(REPO, "catalogue", "links.yaml"))
    text = page(site, "networks.html")
    codes = {}
    for x in links.expects:
        for m in x["module"]:
            codes.setdefault((m, x["from"]), set()).add(x["code"])
    rows = re.findall(r"<tr><td>.*?</tr>", text.split("<h2>Who expects data from whom</h2>")[1].split("</table>")[0], re.S)
    assert {tuple(re.findall(r"<code>(\w{4})</code>", r)): set(re.findall(r"\bU\w{4}\b", r)) for r in rows} == codes
    tips = re.findall(r'data-a="(\w+)" data-b="(\w+)"[^>]*><title>(.*?)</title>', text)
    assert {(a, b): set(re.findall(r"\bU\w{4}\b", tip)) for a, b, tip in tips} == codes
    rows = re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td></tr>", text.split("<h2>Modules that give the same value</h2>")[1].split("</table>")[0])
    assert {name: re.findall(r"<code>(\w+)</code>", mods) for name, mods in rows} == links.values


def test_every_unmatched_code_is_listed(site):
    links = decode.load_links(os.path.join(REPO, "catalogue", "links.yaml"))
    matched = {(x["code"], m) for x in links.expects for m in x["module"]}
    rest = page(site, "networks.html").split("not matched to another module: ")[1].split("</table>")[0]
    shown = {(r[0], m) for r in (re.findall(r"<code>(\w+)</code>", row) for row in re.findall(r"<tr><td>.*?</tr>", rest)) for m in r[1:]}
    every = {(c, m) for c, (_, mods) in decode.link_codes(decode.load_dtcs(os.path.join(REPO, "catalogue", "dtc.yaml"))).items() for m in mods}
    assert shown == every - matched and shown


def test_module_pages_name_their_networks(site):
    assert '<span class="badge p">Provisional</span> <code>U0037</code> (with 6 others)' in page(site, "module-1A12.html")
    assert "<code>U1C78</code> (no other module)" in page(site, "module-1344.html")
    assert "its fault codes name none" in page(site, "module-1650.html") and "it gave no list of fault codes" in page(site, "module-1A27.html")


def module_addrs():
    with open(os.path.join(REPO, "catalogue", "modules.yaml")) as f:
        return [str(m["addr"]).upper() for m in yaml.safe_load(f)]


DID_ENTRIES = decode.load_did_entries(os.path.join(REPO, "catalogue", "dids.yaml"))
NOTHING = '<span class="mut">meaning not known yet</span>'
ELSEWHERE = r'<a href="findings\.html#f[-0-9A-Za-z]+">see Findings</a>|<a href="%s(?:DISCOVERIES\.md">see the discovery log|docs/did-(?:entries|sessions)\.md">see the project\'s notes)</a>' % re.escape(site_build.SOURCE_URL)


def table_rows(site, addr):
    """The rows of a module page's one table: (DIDs, bytes, what it is, value, unit, status)."""
    part = page(site, "module-%s.html" % addr).split("<h2>Data items</h2>")[1].split("<details")[0].split("<h2>")[0]
    known = sorted({d for d, _ in answering(addr)})
    out = []
    for row in re.findall(r"<tr><td.*?</tr>", part, re.S):
        cells = re.fullmatch(r'<tr><td data-label="DID">(.*?)</td>\n<td data-label="Bytes">(\d*)</td>\n<td data-label="What it is">(.*?)</td>\n'
                             r'<td data-label="Value">(.*?)</td>\n<td data-label="Unit">(.*?)</td>\n<td data-label="Status">(.*?)</td></tr>', row, re.S)
        assert cells and row.count("<td") == 6, (addr, row)
        dids = []
        for codes in re.sub("<[^>]+>", "", cells.group(1)).split(", "):
            lo, _, hi = codes.partition(" to ")
            dids += [d for d in known if lo <= d <= hi] if hi else [lo]
        out.append((dids, *cells.groups()[1:]))
    return out


def unknown_rows(site, addr):
    """DID: bytes for the folded list of DIDs nothing is known about."""
    part = page(site, "module-%s.html" % addr).split("<h2>Data items</h2>")[1].split("<h2>")[0].partition("<details")[2]
    got = re.findall(r'<tr><td data-label="DID"><code>([0-9A-F]{4})</code></td>\n<td data-label="Bytes">(\d+)</td></tr>', part)
    assert part.count("<td") == 2 * len(got) and len(dict(got)) == len(got), addr
    return dict(got)


def answering(addr):
    with open(os.path.join(REPO, "docs", "did-map.csv")) as f:
        return [(r["did"], r["length_bytes"]) for r in csv.DictReader(f) if r["status"] == "ok" and r["module"] == addr and r["session"] == "default"]


def answered_cells(site, addr):
    """DID: everything the page's table says about it (all its rows joined), or NOTHING for one in the folded list."""
    out = {d: NOTHING for d in unknown_rows(site, addr)}
    here = {d for d, _ in answering(addr)}
    for dids, _, *cells in table_rows(site, addr):
        for d in dids:
            if d in here:
                assert out.get(d) != NOTHING, (addr, d)
                out[d] = out.get(d, "") + " | ".join(cells) + "\n"
    return out


def findings_dids(addr, answered):
    """Answering DIDs the module's own section of docs/findings.md names in code, read from the Markdown (not the builder's way)."""
    with open(os.path.join(REPO, "docs", "findings.md")) as f:
        m = re.search(r"^## %s .*?\n(.*?)(?=^## |\Z)" % addr, f.read(), re.M | re.S)
    if not m:
        return set()
    body, mods, out, prev = m.group(1), set(module_addrs()), set(), None
    for span in re.finditer(r"`([^`]*)`", body):
        x = re.fullmatch(r"(?:([0-9A-F]{4})[: ])?([0-9A-F]{4})", span.group(1))
        if not x or (not x.group(1) and x.group(2) in mods):
            prev = None
            continue
        ours = x.group(1) in (None, addr)
        gap = body[prev[2]:span.start()] if prev else ""
        if prev and not x.group(1) and prev[3] and re.fullmatch(r"\s*(?:/|,|and|,\s*and)\s*", gap):
            ours = False  # a list carried on from another module's DID (`1601:EF06`, `EFA5` and `EFA6`)
        elif prev and re.fullmatch(r"[ \t]*-[ \t]*", gap):
            ours = prev[1] if not x.group(1) else ours
            if ours and prev[0] in answered and x.group(2) in answered:
                out |= {d for d in answered if prev[0] <= d <= x.group(2)}
        elif ours:
            out.add(x.group(2))
        prev = (x.group(2), ours, span.end(), x.group(1) not in (None, addr) or (prev is not None and prev[3] and not x.group(1)))
    return out & set(answered)


def test_a_did_named_in_its_findings_section_is_never_shown_as_nothing(site):
    named = 0
    for addr in module_addrs():
        cells = answered_cells(site, addr)
        for did in findings_dids(addr, cells):
            named += 1
            assert NOTHING not in cells[did] and re.search(r'<a href="#[^"]+">Read (the lead|more)</a>', cells[did]), (addr, did)
    assert named > 500


def test_every_private_did_shows_withheld_text(site):
    from p4doip import privacy
    seen = 0
    for addr in module_addrs():
        for did, cell in answered_cells(site, addr).items():
            key = "%s:%s" % (addr, did)
            if int(did, 16) in privacy.MASKED_DIDS | privacy.EMBEDDED_ID_DIDS or key in privacy.PRIVATE_KEYS:
                seen += 1
                assert "| withheld: it " in cell, key
    assert seen > 90


def test_every_in_page_link_has_a_target(site):
    findings_ids = set(re.findall(r' id="([^"]+)"', page(site, "findings.html")))
    for name in ["findings.html"] + ["module-%s.html" % a for a in module_addrs()]:
        text = page(site, name)
        ids = re.findall(r' id="([^"]+)"', text)
        assert len(ids) == len(set(ids)), name
        assert set(re.findall(r'href="#([^"]+)"', text)) <= set(ids), name
        assert set(re.findall(r'href="findings\.html#([^"]+)"', text)) <= findings_ids, name
        for other, ident in re.findall(r'href="(module-[0-9A-F]{4}\.html)#([^"]+)"', text):
            assert ' id="%s"' % ident in page(site, other), (name, other, ident)


def keyed_mentions(text, mods):
    """(module, DID) pairs that code spans name with a module address, read from the Markdown (not the builder's way):
    `A:D`, `A D`, `A/B:D`, `A:D,B:E`, `A`/`B:D`, `A:D`/`E` and ranges `A:D`-`E` or `A:D`-`A:E` (as (module, D, E))."""
    out, spans = [], list(re.finditer(r"`([^`\n]+)`", text))
    for i, span in enumerate(spans):
        code = span.group(1).strip()
        gap = text[spans[i - 1].end():span.start()] if i else ""
        before = spans[i - 1].group(1).strip() if i else ""
        two = re.fullmatch(r"([0-9A-F]{4}) ([0-9A-F]{4})", code)
        if two and two.group(2) not in mods:
            out.append((two.group(1), two.group(2), two.group(2)))
        for k in re.finditer(r"\b([0-9A-F]{4}(?:/[0-9A-F]{4})*):([0-9A-F]{4})\b", code):
            out += [(a, k.group(2), k.group(2)) for a in k.group(1).split("/")]
            if gap.strip() == "/" and before in mods and code == k.group(0):
                out.append((before, k.group(2), k.group(2)))
        prev = re.fullmatch(r"([0-9A-F]{4})[: ]([0-9A-F]{4})", before)
        bare = re.fullmatch(r"(?:([0-9A-F]{4}):)?([0-9A-F]{4})", code)
        if prev and bare and prev.group(2) not in mods and (bare.group(1) in (None, prev.group(1))):
            if re.fullmatch(r"\s*(-|&ndash;|\u2013)\s*", gap):
                out.append((prev.group(1), prev.group(2), bare.group(2)))
            elif gap.strip() == "/" and not bare.group(1):
                out.append((prev.group(1), bare.group(2), bare.group(2)))
    return out


def test_a_did_written_up_elsewhere_with_its_module_is_never_shown_as_unknown(site):
    mods = set(module_addrs())
    cells = {a: answered_cells(site, a) for a in mods}
    seen = set()
    for path in ["docs/findings.md", "DISCOVERIES.md", "docs/did-entries.md", "docs/did-sessions.md"]:
        with open(os.path.join(REPO, path)) as f:
            for addr, lo, hi in keyed_mentions(f.read(), mods):
                seen |= {(addr, d) for d in cells.get(addr, {}) if lo <= d <= hi}
    for addr, did in seen:
        assert NOTHING not in cells[addr][did], (addr, did)
    assert len(seen) > 100 and ("1A29", "40A8") in seen and ("1A13", "D938") in seen


def test_common_dids_say_only_what_holds_on_each_module(site):
    """findings.md "Common to every module": DD00 to DD02 are the clock, odometer and supply except on 1213 and 1615,
    where they hold no reading, and DD01 on 1635 is another counter."""
    for addr in module_addrs():
        cells = answered_cells(site, addr)
        for did in ("DD00", "DD01", "DD02"):
            if did not in cells:
                continue
            if addr in ("1213", "1615"):
                assert "no reading on this module" in cells[did] and not re.search("odometer|supply|clock", cells[did], re.I), (addr, did)
            elif did == "DD01":
                assert ("odometer" in cells[did].lower()) == (addr != "1635"), addr


def test_every_module_entry_answers_on_its_modules():
    with open(os.path.join(REPO, "docs", "did-map.csv")) as f:
        answered = {(r["module"], r["did"]) for r in csv.DictReader(f) if r["status"] == "ok" and r["session"] == "default"}
    entries = [(e, m.strip()) for e in DID_ENTRIES if e.get("module") for m in e["module"].split(",")]
    missing = {(m, e["did"]) for e, m in entries if (m, e["did"]) not in answered}
    assert entries and missing == {("1201", "FD80"), ("1201", "FD81"), ("1201", "FD82")}  # these answer in the extended session only


@pytest.mark.parametrize("text, home, want", [
    ("`1601:D94B` and `1A12`/`1A13:D938`", None, {("1601", "D94B"), ("1A12", "D938"), ("1A13", "D938")}),
    ("`1A29:40A3`/`40A8`", None, {("1A29", "40A3"), ("1A29", "40A8")}),
    ("`1601:E4CA`-`1601:E4CE` and `1631:D003,1637:D003`", None,
     {("1601", "E4CA"), ("1601", "E4CC"), ("1601", "E4CE"), ("1631", "D003"), ("1637", "D003")}),
    ("`1601:E4CA`-`E4CE`", "1011", {("1601", "E4CA"), ("1601", "E4CC"), ("1601", "E4CE")}),
    ("bare `D94B`, `1601:EF06`, `EFA5`", None, {("1601", "EF06"), ("1601", "EFA5")}),
    ("`1601:EF06`, `EFA5` and `EFA6`", None, {("1601", "EF06"), ("1601", "EFA5"), ("1601", "EFA6")}),
    ("`1601:EF06`, `EFA5`, and `EFA6`", None, {("1601", "EF06"), ("1601", "EFA5"), ("1601", "EFA6")}),
    ("`1601:EF06` and `EFA5` here", "1011", {("1601", "EF06")}),  # EFA5 answers on both: credit neither
    ("`1601:EF06` and `EFA6` here", "1011", {("1601", "EF06"), ("1601", "EFA6")}),
    ("a full `0000`-`FFFF` scan", "1601", set()),
    ("`E4CA`-`E4CF`", "1601", {("1601", "E4CA")}),  # E4CF did not answer: no range
    ("- `E4CA`\n- `E4CE`", "1601", {("1601", "E4CA"), ("1601", "E4CE")}),  # two bullets are not a range
    ("`1A12 1A13` and `1A12 D938`", None, {("1A12", "D938")})])
def test_did_mentions_forms(text, home, want):
    spans = [(m.group(1), m.start(), m.end()) for m in site_build.MD_CODE.finditer(text)]
    mods = {a: {} for a in ("1011", "1601", "1631", "1637", "1A12", "1A13", "1A29")}
    answered = {"1601": ["D94B", "E4CA", "E4CC", "E4CE", "EF06", "EFA5", "EFA6"], "1011": ["EFA5"], "1A12": ["D938"], "1A13": ["D938"],
                "1A29": ["40A3", "40A8"], "1631": ["D003"], "1637": ["D003"]}
    assert {(a, d) for _, a, d in site_build.did_mentions(text, spans, home, mods, answered)} == want


def item_text(text, ident):
    """The text of the page item with this id, up to the next item (its own words, not its children's)."""
    m = re.search(r' id="%s"[^>]*>(.*?)(?= id="|</main>|\Z)' % re.escape(ident), text, re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", m.group(1))) if m else ""


def names(item, addr, did, answered):
    """Whether an item's words name the DID, alone, with its module's address, or in a range whose ends both answered."""
    for m in re.finditer(r"(?<![0-9A-F])((?:1[0-9A-F]{3}[/,:] ?)*)(1[0-9A-F]{3}:)?%s(?![0-9A-F])" % did, item):
        mods = re.findall(r"[0-9A-F]{4}", (m.group(1) or "") + (m.group(2) or ""))
        if not mods or ":" not in m.group(0) or addr in mods:
            return True
    return any(lo in answered and hi in answered and lo <= did <= hi
               for lo, hi in re.findall(r"(?<![0-9A-F])(?:%s:)?([0-9A-F]{4})[ \t]*[-\u2013][ \t]*(?:%s:)?([0-9A-F]{4})(?![0-9A-F])" % (addr, addr), item))


def test_every_link_target_names_the_did(site):
    """Read from the rendered pages: each item a cell links to names that DID, or a range of it whose ends both answered
    (so a scan of 0000 to FFFF never earns a link)."""
    findings = page(site, "findings.html")
    seen = 0
    for addr in module_addrs():
        text = page(site, "module-%s.html" % addr)
        cells = answered_cells(site, addr)
        for did, cell in cells.items():
            for target in re.findall(r'href="((?:findings\.html)?#[^"]+)"', cell):
                src, ident = target.split("#")
                seen += 1
                assert names(item_text(findings if src else text, ident), addr, did, cells), (addr, did, target)
    assert seen > 700


def test_a_known_did_links_to_what_supports_it_before_a_lead(site):
    ident = re.search(r'href="#([^"]+)"', answered_cells(site, "1601")["E391"]).group(1)
    assert "withdrawn" not in item_text(page(site, "module-1601.html"), ident)


def test_every_notes_link_leads_to_a_file_that_names_the_did(site):
    seen = 0
    for addr in module_addrs():
        for did, cell in answered_cells(site, addr).items():
            for path in re.findall(r'href="[^"]*?/((?:docs/)?[A-Za-z-]+\.md)"', cell):
                seen += 1
                with open(os.path.join(REPO, path)) as f:
                    text = f.read()
                section = r"#### [^\n]*%s(?:(?!\n#)[\s\S])*?\b%s\b" % (addr, did)
                assert re.search(r"%s[^\n]{0,400}?\b%s\b" % (addr, did), text) or re.search(section, text) or any(
                    lo <= did <= hi for lo, hi in re.findall(r"%s:([0-9A-F]{4})`-`(?:%s:)?([0-9A-F]{4})" % (addr, addr), text)), (addr, did, path)
    assert seen > 20


def test_scan_ranges_and_other_modules_earn_no_link(site):
    full = re.compile(r"0000\s*[-\u2013]\s*FFFF")
    for addr in ("1012", "1301", "1C01"):
        text = page(site, "module-%s.html" % addr)
        cells = answered_cells(site, addr)
        for did, cell in cells.items():
            for ident in re.findall(r'href="#([^"]+)"', cell):
                assert names(full.sub("", item_text(text, ident)), addr, did, cells), (addr, did)
    for addr, did in (("1601", "E315"), ("1C01", "20A8")):  # named in another module's sentence
        assert 'href="#' not in answered_cells(site, addr)[did], (addr, did)


def test_the_best_item_is_linked(site):
    text = page(site, "module-1601.html")
    own = re.search(r'href="#([^"]+)"', answered_cells(site, "1601")["E314"]).group(1)
    assert item_text(text, own).startswith("E314, E316, E31D")
    text = page(site, "module-1301.html")
    for did in ("D910", "D912", "D949"):
        ident = re.search(r'href="#([^"]+)"', answered_cells(site, "1301")[did]).group(1)
        assert item_text(text, ident).startswith("Version strings"), did


# What the pages say about private DIDs, written out: a dids.yaml entry that loses `private` or changes its kind fails here.
WITHHELD_TEXT = {
    ("1011", "41AE"): "it identifies the car", ("1011", "CF05"): "it identifies the car", ("1011", "D917"): "it identifies the car",
    ("1011", "D913"): "it may identify the car", ("1011", "D080"): "it is a phone number", ("1011", "D930"): "it is a phone number",
    ("1601", "E331"): "it may identify the car", ("1691", "E331"): "it may identify the car", ("1650", "E331"): "it may identify the car",
    ("1301", "D0B4"): "it may identify the car", ("1301", "D945"): "it may identify the car", ("1631", "E331"): "it identifies the car", ("1637", "E331"): "it identifies the car", ("1C01", "FA11"): "it identifies the car",
    ("1015", "D0B4"): "it may identify the car", ("1344", "D0B4"): "it may identify the car",
    ("1656", "CF46"): "it may identify the car", ("1023", "FD86"): "it may identify the car",
    ("1201", "FEFF"): "it may identify the car", ("1601", "F190"): "it identifies the car", ("1601", "F13F"): "it may identify the car",
    ("1011", "FD50"): "it shows where the car is",
    **{(key[:4], key[5:]): "it may identify the car" for key in (
        "1001:C006", "1011:C02B", "1011:D03A", "1011:D907", "1011:D9BA", "1011:D9C1", "1011:FEA0", "1023:D913", "1023:D957", "1023:D973",
        "1023:D995", "1023:D999", "1301:D01C", "1301:D970", "1601:D03A", "1A01:C01F", "1A01:C021", "1A01:C024", "1A01:C02B",
        "1023:52AC", "1023:7204", "1BB3:437C", "1BB4:437C")}}


def test_private_dids_say_why_the_value_is_withheld(site):
    for (addr, did), why in WITHHELD_TEXT.items():
        assert "| withheld: %s |" % why in answered_cells(site, addr)[did], (addr, did)


def test_known_rows_carry_no_unconfirmed_badge(site):
    badge, seen = site_build.unconfirmed(), 0
    for addr in module_addrs():
        for did, cell in answered_cells(site, addr).items():
            entry = decode.did_entry(DID_ENTRIES, addr, did)
            if (re.search(r'badge [cp]"', cell) or (entry and entry.get("basis"))) and not (entry and entry.get("private")):
                seen += 1
                assert badge not in cell and "Read the lead" not in cell, (addr, did)
                if '<a href="#' in cell:
                    assert re.search(r'<a href="#f%s-\d+">Read more</a>' % addr, cell), (addr, did)
    assert seen > 1000
    for addr, did in (("1635", "4974"), ("1023", "D960"), ("1A15", "DD01"), ("1A01", "DD00")):
        cell = answered_cells(site, addr)[did]
        assert re.search(r'<a href="#f%s-\d+">Read more</a>' % addr, cell) and badge not in cell, (addr, did)
    assert site_build.KNOWN_BADGE in answered_cells(site, "1011")["FD50"] and badge not in answered_cells(site, "1011")["FD50"]


def test_a_heading_naming_one_module_homes_bare_dids_in_the_notes(tmp_path):
    root = _tree(tmp_path)
    (root / "DISCOVERIES.md").write_text("# Discovery log\n\n#### 1601 Vehicle dynamics (VDDM)\n\n- `F12A` here.\n\n"
                                         "#### 1011, 1601 Two modules\n\n- `F125` on both.\n\n### Next\n\n- `F120` nowhere.\n")
    s = site_build.Site(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))
    s._index_notes()
    url = (site_build.SOURCE_URL + "DISCOVERIES.md", "see the discovery log")
    assert s.elsewhere.get("1601", {}).get("F12A") == url
    assert "F125" not in s.elsewhere.get("1601", {}) and "F125" not in s.elsewhere.get("1011", {})
    assert "F120" not in s.elsewhere.get("1601", {})


MENTIONS = """# Findings

## 1011 Telematics

- **Leads**: `D9AE`-`D9B7`, not `1601:F120`-`F12B` nor `1601`.
  - `FD4D`, nested under the lead.
  - **Not found**: `FD4E`.
  - **Signals (2026-12-01)**: `FD4C` byte 0, nested under the lead.
- Plain: `1011 FD4A` and `1011:FD4F`.
- `FD4F` (2 bytes): its subject; `FD4A` comes later.

## 1601 Vehicle dynamics / parking brake

- Other modules: `1011:F120`-`F12B` and `1011:F125`; ours: `F12A`.

## Open questions

- A question.
"""


def test_findings_mentions_ranges_and_other_modules(tmp_path):
    root = _tree(tmp_path)
    (root / "docs" / "findings.md").write_text(MENTIONS)
    s = site_build.Site(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))
    os.makedirs(tmp_path / "out")
    s.findings_page()
    answered = {a: [d for d, _ in s.did_map[a]] for a in ("1011", "1601")}
    in_range = {d for d in answered["1011"] if "D9AE" <= d <= "D9B7"}
    assert len(in_range) > 1 and {"FD4A", "FD4D", "FD4E", "FD4F"} <= set(answered["1011"]) and "F12A" in answered["1601"]
    kinds = {d: sorted("lead" if is_lead else "other" for _, _, is_lead in v) for d, v in s.mentions["1011"].items()}
    assert kinds == {**{d: ["lead"] for d in in_range}, "FD4D": ["lead"], "FD4E": ["other"], "FD4C": ["other"],
                     "FD4A": ["other", "other"], "FD4F": ["other", "other"]}
    plain, subject = s.mentions["1011"]["FD4A"][0][1], s.mentions["1011"]["FD4F"][0][1]
    assert s.mentions["1011"]["FD4F"][0][0] == 0 and subject != plain  # the item about it wins over an earlier mention
    assert set(s.mentions["1601"]) == {"F12A"}
    assert {d for d in answered["1601"] if "F120" <= d <= "F12B"} == set(s.elsewhere["1601"])
    assert {d for d in answered["1011"] if "F120" <= d <= "F12B"} | {"F125"} == set(s.elsewhere["1011"])
    assert {v for m in s.elsewhere.values() for v in m.values()} <= {("findings.html#" + i, "see Findings")
                                                                       for i in re.findall(r' id="(f[^"]+)"', (tmp_path / "out" / "findings.html").read_text())}
    html_text = (tmp_path / "out" / "findings.html").read_text()
    for d, v in s.mentions["1011"].items():
        for _, ident, _ in v:
            assert ' id="%s"' % ident in html_text and ident.startswith("f1011-"), d


@pytest.mark.parametrize("old, new, msg", [
    (", private: identity, masked: true, note: 17 bytes", ", masked: true, note: 17 bytes", "F190 answers .* no private text"),
    ('- {did: "FD50", module: "1011"', '- {did: "FD50", module: "1A01"', "1011: FD50 answers .* no private text"),
    ('- {did: "ED20", name: "identity record: part numbers and a serial", private: identity,',
     '- {did: "ED20", name: "identity record: part numbers and a serial",', "ED20 answers .* no private text")])
def test_a_private_did_without_private_text_fails_the_build(tmp_path, old, new, msg):
    root = _tree(tmp_path)
    path = root / "catalogue" / "dids.yaml"
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new, 1))
    with pytest.raises(ValueError, match=msg):
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


def test_modules_page_links_every_module_page(site):
    text = page(site, "modules.html")
    for addr in module_addrs():
        assert '<a href="module-%s.html"><code>%s</code></a>' % (addr, addr) in text
        own = page(site, "module-%s.html" % addr)
        assert 'href="modules.html" aria-current="page"' in own
        assert "/module-%s.md)" % addr in page(site, "llms.txt")


def test_module_page_lists_its_signals_hazards_and_dids(site):
    sigs = decode.load(os.path.join(REPO, "catalogue", "signals.yaml"))
    with open(os.path.join(REPO, "docs", "did-map.csv")) as f:
        answered = {(r["module"], r["did"]): r["length_bytes"] for r in csv.DictReader(f)
                    if r["status"] == "ok" and r["session"] == "default"}
    risky = hazards.load(os.path.join(REPO, "catalogue", "hazards.yaml"))
    for addr in module_addrs():
        text = page(site, "module-%s.html" % addr)
        for s in sigs:
            mine = addr in [a.strip().upper() for a in s["module"].split(",")]
            assert ('<code class="mut">%s</code>' % s["id"] in text) == mine, (addr, s["id"])
            if mine:
                row, = [x for x in table_rows(site, addr) if '<code class="mut">%s</code>' % s["id"] in x[2]]
                assert row[0] == [str(s["did"]).upper()] and row[5] == site_build.badge(s["confidence"]), s["id"]
                assert site_build.t(site_build.Site.signal_name(s)) in row[2], s["id"]
        for h in risky:
            item = '<li><code>%04X:%04X</code> <span class="badge %s">%s</span>: %s</li>' % (
                h.module, h.did, h.action, {"block": "Never read", "caution": "Caution"}[h.action], site_build.t(h.why))
            assert (item in text) == ("%04X" % h.module == addr), (addr, h.did)
        assert text.count("<h2>Data items</h2>") == 1 and "<h2>Data items that answered</h2>" not in text
        assert "not decoded" not in text.split("<h2>Data items</h2>")[1].split("<h2>")[0], addr  # findings text may say it
        want = {d for a, d in answered if a == addr}
        rows, folded = table_rows(site, addr), unknown_rows(site, addr)
        shown = [d for r in rows for d in r[0]]
        decoded = [s for s in sigs if addr in [a.strip().upper() for a in s["module"].split(",")]]
        mine = {str(s["did"]).upper() for s in decoded if not s.get("other_car")}
        assert not set(folded) & set(shown) and want == set(folded) | (set(shown) & want), addr
        assert set(shown) - want <= {str(s["did"]).upper() for s in decoded}, addr  # a signal read on another car or not by a scan
        assert all(size == answered[addr, d] for d, size in folded.items()), addr
        for dids, size, what, value, unit, status in rows:
            for d in dids:
                assert size == answered.get((addr, d), ""), (addr, d)
                marks = [h.action for h in risky if ("%04X" % h.module, "%04X" % h.did) == (addr, d)]
                assert re.findall(r'<span class="badge (block|caution)">(.*?)</span>', what) == [
                    (a, {"block": "Never read", "caution": "Caution"}[a]) for a in marks], (addr, d)
            assert_row(addr, dids, what, value, unit, status)
        for d in want - mine:
            assert (shown + list(folded)).count(d) == 1 + sum(str(s["did"]).upper() == d for s in decoded), (addr, d)


def assert_row(addr, dids, what, value, unit, status):
    """A row holds only what it may, so a value planted in it fails: signals and named DIDs in full, a value only from the list
    of part numbers or as the reason it is withheld, a unit only on a signal."""
    entry = decode.did_entry(DID_ENTRIES, addr, dids[0]) or {}
    parts = parts_shown()
    what = re.sub(r'^<span class="badge (?:block|caution)">[^<]*</span> ', "", what)
    more = r'(?: <a href="#f%s-\d+">Read more</a>)?' % addr
    if entry.get("private"):
        assert value == site_build.WITHHELD[entry["private"]], (addr, dids)
    elif value:
        assert value == ", ".join("<code>%s</code>" % v for v in parts[addr][dids[0]]), (addr, dids)
    if status in (site_build.badge("C"), site_build.badge("P")):
        code = re.search(r'<br><code class="mut">([a-z0-9_]+)</code>', what)
        assert code, (addr, dids, what)
        s = signals_by_id()[code.group(1)]
        private = "<br>" + site_build.t(entry["name"]) if entry.get("private") else ""
        name = site_build.t(site_build.Site.signal_name(s)) + '<br><code class="mut">%s</code>' % s["id"] + private
        assert re.fullmatch(re.escape(name) + more, what), (addr, dids, what)
        assert unit == site_build.t(str(s.get("unit", "")).strip()) and status == site_build.badge(s["confidence"]), (addr, dids)
        assert dids == [str(s["did"]).upper()], (addr, dids)
        return
    assert unit == "", (addr, dids)
    if entry.get("private") or entry.get("basis"):
        assert len(dids) == 1 and re.fullmatch(re.escape(site_build.t(entry["name"])) + more, what), (addr, dids, what)
        iso = " per ISO 14229-1" if entry.get("basis") == "standard" else ""
        assert status in (site_build.KNOWN_BADGE + iso, site_build.unconfirmed(), '<span class="mut">Meaning not known</span>'), (addr, dids)
        assert not (site_build.KNOWN_BADGE in status and "not known" in what), (addr, dids)
        return
    kind = "Read the lead" if status == site_build.unconfirmed() else "Read more"
    assert kind == "Read the lead" or status == '<span class="mut">Not graded</span>', (addr, dids, status)
    other = r'On <a href="module-([0-9A-F]{4})\.html#f\1-\d+">\1</a>: [^<]+|Same as on <a href="module-([0-9A-F]{4})\.html">\2</a>\.'
    link = re.fullmatch(r'(?:%s|[^<]+) <a href="#f%s-\d+">%s</a>' % (other, addr, kind), what)
    assert link or kind == "Read more" and re.fullmatch("Written up elsewhere: (?:%s)" % ELSEWHERE, what), (addr, dids, what)
    words = re.sub(r"<[^>]+>", "", what)
    assert kind == "Read the lead" or not site_build.LEAD_WORDS.search(words.rsplit(" Read more", 1)[0]), (addr, dids, what)


@functools.cache
def signals_by_id():
    return {s["id"]: s for s in decode.load(os.path.join(REPO, "catalogue", "signals.yaml"))}


@functools.cache
def parts_shown():
    """The part numbers catalogue/hardware.yaml lets a page show, by module and DID."""
    with open(os.path.join(REPO, "catalogue", "hardware.yaml")) as f:
        return gate.load_parts(f.read())


def test_module_page_counts_match_the_modules_page(site):
    rows = re.findall(r'<code>([0-9A-F]{4})</code></a></td>.*?Answering">(\d+)<.*?Confirmed">(\d+)<.*?Provisional">(\d+)<', page(site, "modules.html"))
    assert len(rows) == len(module_addrs())
    for addr, *want in rows:
        text = page(site, "module-%s.html" % addr)
        assert re.findall(r"<div><b>(\d+)</b>(data items answering|Confirmed signals|Provisional signals)</div>", text) == list(
            zip(want, ("data items answering", "Confirmed signals", "Provisional signals"))), addr


def top_table(site, addr):
    """DIDs as text: (what it is and its value, status) for the rows of a module page's table."""
    return {" ".join(r[0]): (r[2] + " | " + r[3], r[5]) for r in table_rows(site, addr)}


def test_the_table_names_private_data_and_leads(site):
    rows = top_table(site, "1011")
    assert "vehicle VIN" in rows["F190"][0] and "withheld: it identifies the car" in rows["F190"][0] and "Known" in rows["F190"][1]
    assert "latest update package" in rows["FD4A"][0] and "Unconfirmed" in rows["FD4A"][1]
    assert any("D9AE" in key and "D9B0" in key and "update campaign log" in text for key, (text, _) in rows.items())
    assert "it shows where the car is" in rows["FD50"][0] and rows["FD50"][1] == site_build.KNOWN_BADGE
    assert "Known" not in rows["D134"][1]
    slots, = [text for key, (text, _) in top_table(site, "1301").items() if "D387" in key]
    assert "twelve 27-byte slots" in slots  # its own sentence, not the one on the scan of 0000 to FFFF


def test_the_table_shows_part_numbers(site):
    rows = top_table(site, "1011")
    assert "<code>6608141149 A</code>" in rows["F1AA"][0] and rows["F1AE"][0].count("<code>") > 1
    assert "`6608141149 A`" in page(site, "module-1011.md")


def test_lead_extract_keeps_what_a_sentence_leans_on():
    item = '<li id="x" class="lead"><b>Leads</b>: `A`. <code>988D</code> is the valve. E34E agrees with it. ee_sig (EE32) is a light.</li>'
    item = item.replace("`A`. ", "")
    assert site_build.lead_extract(item, "x", "E34E") == "988D is the valve. E34E agrees with it."
    with pytest.raises(ValueError, match="no text"):
        site_build.lead_extract('<li id="x"></li>', "x", "E34E")
    with pytest.raises(ValueError, match="no item"):
        site_build.lead_extract(item, "y", "E34E")


def test_a_long_extract_keeps_the_words_that_name_the_did():
    long = " ".join(["word"] * 200)
    item = '<li id="x">Its label is long, %s. Its software is in E104.</li>' % long
    assert site_build.lead_extract(item, "x", "E104") == "Its software is in E104."  # what it leans on does not fit
    item = '<li id="x">A sentence with %s and then E104 near its end.</li>' % long
    got = site_build.lead_extract(item, "x", "E104")
    assert got.startswith("\u2026 ") and "E104" in got and len(got) <= site_build.EXTRACT + 4
    item = '<li id="x">A sentence with %s and then E100-E108 near its end, %s.</li>' % (long, long)
    got = site_build.lead_extract(item, "x", "E104")
    assert "E100-E108" in got and got.endswith(" \u2026") and len(got) <= site_build.EXTRACT + 4


def test_an_extract_keeps_its_label_and_a_sentence_that_counts_back():
    item = '<li id="x"><strong>Extended diagnostic session</strong> (parked): It held. 4982 and 4983 went unanswered.</li>'
    assert site_build.lead_extract(item, "x", "4982") == "Extended diagnostic session: 4982 and 4983 went unanswered."
    for label in ("Leads", "Signals (2026-12-01)", "What it is"):
        item = '<li id="x"><strong>%s</strong>: body. 4982 is a counter.</li>' % label
        assert site_build.lead_extract(item, "x", "4982") == "4982 is a counter.", label
    item = '<li id="x"><strong>What it is</strong>: the brakes; 4982 reads a name.</li>'
    assert site_build.lead_extract(item, "x", "4982") == "the brakes; 4982 reads a name."
    for grade in ("(C)", "(P, 2026-12-01)", "(two drives, marked)"):
        item = '<li id="x"><strong>Brake words</strong> %s: FE08 is pressure. 4982 changes too.</li>' % grade
        assert site_build.lead_extract(item, "x", "4982") == "4982 changes too.", grade
        item = '<li id="x"><strong>Brake words</strong> %s: 4982 changes.</li>' % grade
        assert site_build.lead_extract(item, "x", "4982") == "4982 changes.", grade
    item = '<li id="x"><strong>Brake words</strong> (December 2026, parked): FE08 is pressure. 4982 changes too.</li>'
    assert site_build.lead_extract(item, "x", "4982") == "Brake words: 4982 changes too."
    for words, lead in (("4982 read differently: leads for a watch.", True), ("4982 rose (lead).", True),
                        ("4982 leads the odometer.", False), ("4982 reads: leadsheet.", False)):
        assert bool(site_build.LEAD_WORDS.search(words)) == lead, words
    item = ('<li id="x"><strong>4.3.0</strong>: EE11 and EE21 now refuse. EE15 changes size. Other text. '
            'The map still lists the two that now refuse.</li>')
    assert site_build.lead_extract(item, "x", "EE11") == (
        "4.3.0: EE11 and EE21 now refuse. \u2026 The map still lists the two that now refuse.")
    assert site_build.lead_extract(item, "x", "EE15") == "4.3.0: EE15 changes size."
    item = '<li id="x">as 1A12 (D008). 400E rises while held; it is the same level as 4019.</li>'
    assert site_build.lead_extract(item, "x", "400E") == "400E rises while held; it is the same level as 4019."


def test_a_row_that_only_says_as_another_module_takes_its_words(site):
    rows = {" ".join(r[0]): (r[2], r[5]) for r in table_rows(site, "1A13")}
    for did, words in (("D909", "every door event"),):
        what, status = rows[did]
        assert re.match(r'On <a href="module-1A12\.html#f1A12-\d+">1A12</a>: %s' % did, what) and words in what, did
        assert status == site_build.unconfirmed(), did
    assert "as 1A12" not in rows["400E"][0]


def test_words_from_another_module_or_a_link_to_it():
    s = site_build.Site.__new__(site_build.Site)
    s.module_findings = {"1A12": ("", "", '<li class="lead" id="f1A12-1"><strong>Leads</strong>: 4096 follows the drive.</li>'),
                         "1A13": ("", "", "")}
    s.mentions = {"1A12": {"4096": [(0, "f1A12-1", True)]}}
    assert s._words("1A13", "4096", "as 1A12 (4096, D909).") == (
        'On <a href="module-1A12.html#f1A12-1">1A12</a>: 4096 follows the drive.')
    assert s._words("1A13", "D909", "as 1A12 (4096, D909).") == 'Same as on <a href="module-1A12.html">1A12</a>.'
    assert s._words("1A13", "D909", "as 1B00 (D909).") == "as 1B00 (D909)."  # no such module page
    assert s._words("1A13", "D909", "D909 & more, as 1A12.") == "D909 &amp; more, as 1A12."


def test_a_row_whose_words_call_it_a_lead_is_unconfirmed(site):
    for addr, did in (("1201", "D91C"), ("1650", "EE51"), ("1650", "EE6A"), ("1650", "EE78")):
        cell = answered_cells(site, addr)[did]
        assert site_build.unconfirmed() in cell and "Read the lead" in cell and "Not graded" not in cell, (addr, did)


def test_extracts_keep_their_label_and_what_counts_back(site):
    cells = answered_cells(site, "1635")
    assert "Extended diagnostic session: 4982 and 4983 went unanswered." in cells["4982"]
    cells = answered_cells(site, "1C01")
    assert "still lists the three that now refuse" in cells["EE11"]
    assert "still lists the three" not in cells["EE15"]
    assert "Brake pressure words" not in answered_cells(site, "1675")["D952"]
    assert "Creep in Park" not in answered_cells(site, "1601")["D3A0"]
    assert "What it is:" not in answered_cells(site, "1701")["F80A"]


def test_words_that_say_what_a_did_is_not_are_no_lead(site):
    for did in ("D111", "EE22"):
        assert "Not graded" in answered_cells(site, "1650")[did]
    assert not {d for d, (_, status) in top_table(site, "1601").items() if "E340" in d and "Unconfirmed" in status}
    assert [d for d in top_table(site, "1601") if "E3D2" in d]  # a lead, with a caveat after it
    assert "lock/unlock events" in "".join(text for text, _ in top_table(site, "1023").values())


def test_module_page_says_how_it_was_identified(site):
    with open(os.path.join(REPO, "catalogue", "modules.yaml")) as f:
        for m in yaml.safe_load(f):
            assert not set(m) - {"addr", "label", "role", "status", "note"}, m["addr"]  # an unquoted comma splits a role
            text = page(site, "module-%s.html" % str(m["addr"]).upper())
            start = {"confirmed": "Yes, on this car", "unverified": "Not confirmed on this car", "unknown": "Not yet."}[m["status"]]
            assert "<b>Identified:</b> " + start in text, m["addr"]
            if m.get("role") not in (None, "", "?"):
                assert "<b>Role:</b> " + site_build.t(m["role"]) in text, m["addr"]


def test_did_list_that_disagrees_with_the_counts_fails_the_build(tmp_path):
    root = _tree(tmp_path)
    path = root / "docs" / "did-map.csv"
    path.write_text("".join(x for x in path.read_text().splitlines(True) if not x.startswith("1656,")))
    with pytest.raises(ValueError, match="1656: .*lists 0"):
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


@pytest.mark.parametrize("heading, msg", [
    ("1a01 Central electronics", "in capitals"), ("Module 1601: brakes", "in capitals"), ("1316 / 1317 Pair", "in capitals"),
    ("1001 Again", "two sections"), ("1234 Nothing", "not in catalogue"), ("2027 plans", None)])
def test_findings_heading_forms(tmp_path, heading, msg):
    if msg is None:
        assert "## 2027 plans" in findings_tree(tmp_path, "\n## %s\n\n- x\n" % heading)
        return
    with pytest.raises(ValueError, match=msg):
        findings_tree(tmp_path, "\n## %s\n\n- x\n" % heading)


@pytest.mark.parametrize("marks", ["#", "###"])
def test_a_module_section_at_the_wrong_level_fails_the_build(tmp_path, marks):
    with pytest.raises(ValueError, match="module 1691 must start"):
        findings_tree(tmp_path, "\n### 2026 drives\n\n- y\n\n%s 1691 Copy\n\n- x\n" % marks)


def test_telematics_page_lists_codes_and_lengths_only(site):
    section = page(site, "module-1011.html").split("<h2>Data items</h2>")[1].split("<h2>")[0]
    assert '<p class="mut">Values that identify the car or show where it is are withheld.' in section
    assert "Readings from the car are not listed" not in section
    assert "Not graded: " in section and "Meaning not known: " in section
    assert "<th>DID</th><th>Bytes</th><th>What it is</th><th>Value</th><th>Unit</th><th>Status</th></tr>" in section
    assert "<thead><tr><th>DID</th><th>Bytes</th></tr></thead>" in section
    want = dict(answering("1011"))
    assert len(want) == 119
    rows, listed = table_rows(site, "1011"), unknown_rows(site, "1011")
    for dids, size, *_ in rows:
        for d in dids:
            if d in want:
                assert d not in listed and size == want[d], d
                listed[d] = size
    assert listed == want
    parts = parts_shown().get("1011", {})
    for dids, _, what, value, unit, status in rows:
        assert_row("1011", dids, what, value, unit, status)
        assert value in ("", *site_build.WITHHELD.values()) or value == ", ".join(
            "<code>%s</code>" % v for v in parts[dids[0]]), dids  # no value but this car's part numbers
    by = {" ".join(r[0]): r for r in rows}
    assert "Read the lead" in by["FD4A"][2] and by["FD4A"][5] == site_build.unconfirmed()
    assert by["FD50"][3] == "withheld: it shows where the car is"
    assert by["F190"][2].startswith("vehicle VIN") and by["F190"][3] == "withheld: it identifies the car"


def test_module_page_carries_its_findings_section(site):
    text = page(site, "module-1001.html")
    assert "<title>1001 Gateway" in text and 'href="findings.html#1001-gateway"' in text
    assert 'class="lead"' in text and "SIM and modem identifiers" not in text  # 1011's section stays on 1011's page
    findings = page(site, "findings.html")
    ids = set(re.findall(r'id="([^"]+)"', findings))
    own = 0
    for part in re.split(r"(?=<h2)", findings.split("</main>")[0]):
        m = re.match(r'<h2 id="[^"]+">([0-9A-F]{4}) [^\n]*</h2>\n<p class="copy-row">[^\n]*</p>', part)
        if m:
            own += 1
            shown = page(site, "module-%s.html" % m.group(1)).split("<h2>What has been learned</h2>")[1].split('<p class="mut"><a href="findings.html">')[0]
            assert shown.split("</p>\n", 1)[1].strip() == part[m.end():].strip(), m.group(1)
    assert own == len(re.findall(r"^## 1[0-9A-F]{3} ", open(os.path.join(REPO, "docs", "findings.md")).read(), re.M))
    for addr in module_addrs():
        assert set(re.findall(r'href="findings\.html#([^"]+)"', page(site, "module-%s.html" % addr))) <= ids


@pytest.mark.parametrize("csv_text, msg", [
    ("module,did,status,length_bytes,nrc,session,value\n1001,6049,ok,1,,default,AB\n", "columns"),
    ("module,did,status,length_bytes,nrc,session\n1001,6049,ok,41 42,,default\n", "bad row"),
    ("module,did,status,length_bytes,nrc,session\n1001,6049,ok,1,,other\n", "bad row"),
    ("module,did,status,length_bytes,nrc,session\n1001,6049,ok,1,,default\n1001,6049,ok,1,,default\n", "twice"),
])
def test_bad_did_map_fails_the_build(tmp_path, csv_text, msg):
    root = _tree(tmp_path)
    (root / "docs" / "did-map.csv").write_text(csv_text)
    with pytest.raises(ValueError, match=msg):
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


def test_extended_session_rows_change_no_page(tmp_path):
    """The pages count and list what answers in the default session: a row from the extended session is not one of them."""
    root = _tree(tmp_path)
    path = root / "docs" / "did-map.csv"
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "without"))
    with open(path, "a") as f:
        f.write("1656,0001,ok,3,,extended\n1656,0002,nrc,,33,extended\n")
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "with"))
    names = sorted(p.name for p in (tmp_path / "without").iterdir() if p.is_file())
    assert "module-1656.html" in names
    for n in names:
        assert (tmp_path / "with" / n).read_bytes() == (tmp_path / "without" / n).read_bytes(), n


def test_reads_only_the_named_inputs(site):
    assert set(site[2].read_paths) <= set(INPUTS)


def test_every_hazard_is_on_the_hazards_page(site):
    text = page(site, "hazards.html")
    hazards.clear_cache()
    every = {(h.module, h.did) for h in hazards.load(os.path.join(REPO, "catalogue", "hazards.yaml"))}
    every |= set(hazards.BUILTIN_BLOCKED)
    assert every
    for module, did in every:
        assert "%04X:%04X" % (module, did) in text
    assert "tool code" in text and "Never read" in text and "Caution" in text
    for step in ("Stop.", "Do not retry", "Wait", "unplug the adaptor"):
        assert step in text


def test_signal_count_matches_the_catalogue(site):
    text = page(site, "signals.html")
    with open(os.path.join(REPO, "catalogue", "signals.yaml")) as f:
        n = len(yaml.safe_load(f))  # the raw file, not the loader the build uses
    assert n == len(decode.load(os.path.join(REPO, "catalogue", "signals.yaml")))
    assert text.count("<tr data-mod=") == n
    assert "Every decoded signal in the catalogue: %d in all." % n in text
    assert "Confirmed" in text and "Provisional" in text and 'class="badge u">Unconfirmed' in text


def test_output_has_month_and_year_only(site):
    for name in site[1]:
        text = page(site, name)
        assert not gate.DATE.search(text), name
        assert not gate.TIME.search(text), name
    assert "November 2026" in page(site, "findings.html")


def test_output_scan_is_clean(site):
    with open(os.path.join(REPO, "scripts", "patterns.txt")) as f:
        patterns = gate.load_patterns(f.read())
    with open(os.path.join(REPO, "catalogue", "hardware.yaml")) as f:
        assert gate.scan_dir(str(site[0]), patterns, gate.load_parts(f.read())) == []


def test_every_page_links_its_source_and_the_footer_is_there(site):
    for name in site[1]:
        text = page(site, name)
        assert site_build.SOURCE_URL in text, name
        assert "Built from commit <code>0123456</code>" in text  # 7 hex digits: never a 10-digit run
        assert "one UK Polestar 4, customer software 4.3.0" in text


def test_findings_leads_and_links(site):
    text = page(site, "findings.html")
    assert 'class="lead"' in text
    assert 'href="%scatalogue/signals.yaml"' % site_build.SOURCE_URL in text
    assert 'id="1301-mobileye-supervision-ecu"' in text
    assert 'href="#1001-gateway"' in text  # the contents list


def test_contribute_has_prerequisites_steps_and_stop_lines(site):
    text = page(site, "contribute.html")
    for must in ("Linux", "Docker", "terminal", "Without a scan", "Never share", "cut -d, -f1-4"):
        assert must in text
    assert text.count('class="stop">Stop if') >= 4


def test_poisoned_private_dirs_never_reach_the_output(tmp_path):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    for d in ("runs/2026-11-14", "local", "captures", "external"):
        (root / d).mkdir(parents=True)
        (root / d / "x.md").write_text("PRIVATECANARY\n")
    (root / "NEXT.md").write_text("PRIVATECANARY\n")
    inputs = Inputs(str(root), frozenset(INPUTS))
    out = tmp_path / "out"
    site_build.build(inputs, str(out))
    for name in os.listdir(out):
        assert "PRIVATECANARY" not in (out / name).read_text()
    assert not any(re.search(r"(^|/)(runs|local|captures|external)/|NEXT\.md", p) for p in inputs.read_paths)


def test_refuses_to_replace_a_directory_that_is_not_a_build(tmp_path):
    keep = tmp_path / "keep"
    keep.mkdir()
    (keep / "important.txt").write_text("x")
    inputs = Inputs(REPO, frozenset(INPUTS))
    with pytest.raises(ValueError, match="not an earlier site build"):
        site_build.build(inputs, str(keep))
    assert (keep / "important.txt").exists()
    with pytest.raises(ValueError, match="contains the repository"):
        site_build.build(inputs, REPO)


def test_rebuild_replaces_an_earlier_build(tmp_path):
    inputs = Inputs(REPO, frozenset(INPUTS))
    out = tmp_path / "out"
    site_build.build(inputs, str(out))
    (out / "stale.html").write_text("old")
    site_build.build(inputs, str(out))
    assert not (out / "stale.html").exists()


def test_cli_build_and_scan(tmp_path, capsys):
    manifest = tmp_path / "manifest"
    manifest.write_text("\n".join(INPUTS) + "\n")
    out = tmp_path / "out"
    assert main(["build", "--root", REPO, "--manifest", str(manifest), "--out", str(out), "--commit", "abc1234"]) == 0
    assert "output scan OK" in capsys.readouterr().out
    patterns = os.path.join(REPO, "scripts", "patterns.txt")
    assert main(["scan", str(out), "--patterns", patterns, "--parts", os.path.join(REPO, "catalogue", "hardware.yaml")]) == 0
    (out / "planted.html").write_text("serial 1234" + "5678" + "9012\n")
    assert main(["scan", str(out), "--patterns", patterns, "--parts", os.path.join(REPO, "catalogue", "hardware.yaml")]) == 1
    assert "planted.html:1:" in capsys.readouterr().err


def test_cli_missing_input_is_an_error(tmp_path, capsys):
    manifest = tmp_path / "manifest"
    manifest.write_text("catalogue/signals.yaml\n")  # patterns.txt not tracked: refused
    assert main(["build", "--root", REPO, "--manifest", str(manifest), "--out", str(tmp_path / "o")]) == 2
    assert "not tracked" in capsys.readouterr().err


def test_built_in_blocks_show_even_when_the_catalogue_omits_them(tmp_path):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    with open(root / "catalogue" / "hazards.yaml") as f:
        doc = yaml.safe_load(f)
    kept = [h for h in doc if h["module"] != "1301"]
    assert kept and len(kept) < len(doc)
    (root / "catalogue" / "hazards.yaml").write_text(yaml.safe_dump(kept))
    out = tmp_path / "out"
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(out))
    text = (out / "hazards.html").read_text()
    for module, did in hazards.BUILTIN_BLOCKED:
        row = re.search(r"<tr><td[^>]*><code>%04X:%04X</code>.*?</tr>" % (module, did), text)
        assert row and "tool code" in row.group(0) and "Never read" in row.group(0)
    for h in kept:
        assert "%s:%s" % (h["module"], h["did"]) in text


def test_unknown_module_fails_the_build(tmp_path):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    with open(root / "catalogue" / "modules.yaml") as f:
        mods = [m for m in yaml.safe_load(f) if m["addr"] != "1635"]
    (root / "catalogue" / "modules.yaml").write_text(yaml.safe_dump(mods))
    with pytest.raises(ValueError, match="1635"):
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


@pytest.mark.parametrize("line,rc", [
    ("Seen on 2026-11-22 to 11-25 in the logs.", 1),
    ("Seen on `2026-11-22` and `11-25`.", 1),  # split by markup: only the markup-removed view sees it
    ("Seen on the 2026-11-12/13 drives.", 1),
    ("Seen 2026-11-22, 10-20 A at the wallbox.", 0),
])
def test_a_short_date_after_a_full_one_fails_the_whole_build(tmp_path, capsys, line, rc):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    with open(root / "docs" / "findings.md", "a") as f:
        f.write("\n" + line + "\n")
    manifest = tmp_path / "manifest"
    manifest.write_text("\n".join(INPUTS) + "\n")
    assert main(["build", "--root", str(root), "--manifest", str(manifest), "--out", str(tmp_path / "out")]) == rc
    assert ("exact date" in capsys.readouterr().err) == bool(rc)


def _coverage_rows():
    with open(os.path.join(REPO, "docs", "coverage.csv")) as f:
        return list(csv.DictReader(f))


def _catalogue_tried():
    """Tried DIDs on catalogued modules only: the page leaves out addresses modules.yaml does not name."""
    known = {str(m["addr"]).upper() for m in yaml.safe_load(open(os.path.join(REPO, "catalogue", "modules.yaml")))}
    return sum(int(r["dids_tried"]) for r in _coverage_rows() if r["module"] in known)


def test_coverage_csv_is_counts_only():
    with open(os.path.join(REPO, "docs", "coverage.csv")) as f:
        assert f.readline().strip() == "module,dids_tried,dids_answering,refused"
    rows = _coverage_rows()
    assert rows
    for r in rows:
        assert set(r) == {"module", "dids_tried", "dids_answering", "refused"}
        assert re.fullmatch(r"[0-9A-F]{4}", r["module"])
        assert all(re.fullmatch(r"[0-9]+", r[k]) for k in ("dids_tried", "dids_answering", "refused"))


def test_modules_page_shows_every_module_and_the_whole_car_share(site):
    text = page(site, "modules.html")
    with open(os.path.join(REPO, "catalogue", "modules.yaml")) as f:
        mods = yaml.safe_load(f)
    assert len(re.findall(r"<tr><td data-label=\"Module\">", text)) == len(mods)
    for m in mods:
        assert "<code>%s</code>" % str(m["addr"]).upper() in text
    tried = _catalogue_tried()
    space = 65536 * len(mods)
    assert "%d of %d data items tried" % (tried, space) in text
    assert "<title>Modules" in text and 'aria-current="page">Modules' in text


def test_start_here_says_how_much_was_asked(site):
    text = page(site, "index.html")
    assert "asked about" in text and 'href="modules.html"' in text


@pytest.mark.parametrize("name", ["index.html", "modules.html", "help.html"])
def test_scan_state_replaces_the_bars(site, name):
    text = page(site, name)
    assert "class=bar" not in text and ">Tried</th>" not in text
    assert ("Every possible data item on every catalogued module has been tried" in text) != ("Still to finish:" in text)


def _scan_state(tmp_path, tried):
    """The Help wanted page built with every module fully scanned except those in `tried`."""
    mods = [str(m["addr"]).upper() for m in yaml.safe_load(open(os.path.join(REPO, "catalogue", "modules.yaml")))]
    root = _tree(tmp_path, "module,dids_tried,dids_answering,refused\n" + "".join(
        "%s,%d,0,0\n" % (a, tried.get(a, 65536)) for a in mods if tried.get(a, 0) is not None))
    out = tmp_path / "out"
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(out))
    return (out / "help.html").read_text()


def test_scan_state_all_tried(tmp_path):
    text = _scan_state(tmp_path, {})
    assert "every catalogued module has been tried." in text


def test_scan_state_blocked_reads_are_not_missing(tmp_path):
    text = _scan_state(tmp_path, {"1301": 65534})  # EE13 and EE14 are blocked
    assert "has been tried, apart from" in text and "Still to finish" not in text


def test_scan_state_names_unfinished_modules(tmp_path):
    text = _scan_state(tmp_path, {"1301": 65533, "1001": 65535, "1011": None, "1251": 65535})  # None: no coverage row at all
    assert "<code>1301</code> (65533 of 65536 tried)" in text
    assert "<code>1001</code> (65535 of 65536 tried)" in text
    assert "<code>1011</code> (0 of 65536 tried)" in text
    assert "<code>1251</code> (65535 of 65536 tried)" in text  # caution reads are not blocked: they still count
    assert "Every possible data item" not in text


def test_module_signal_counts_match_the_catalogue(site):
    text = page(site, "modules.html")
    with open(os.path.join(REPO, "catalogue", "signals.yaml")) as f:
        sigs = yaml.safe_load(f)
    for m in yaml.safe_load(open(os.path.join(REPO, "catalogue", "modules.yaml"))):
        addr = str(m["addr"]).upper()
        want = {k: sum(1 for s in sigs if s["confidence"] == k and not s.get("other_car") and addr in [a.strip().upper() for a in s["module"].split(",")])
                for k in "CP"}
        row = re.search(r'<tr><td data-label="Module"><a [^>]*><code>%s</code>.*?</tr>' % addr, text, re.S).group(0)
        assert re.search(r'data-label="Confirmed">%d<' % want["C"], row), addr
        assert re.search(r'data-label="Provisional">%d<' % want["P"], row), addr


def _tree(tmp_path, coverage=None):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    if coverage is not None:
        (root / "docs" / "coverage.csv").write_text(coverage)
        rows = [r.split(",") for r in coverage.splitlines()[1:]]  # a DID list to match: the build compares the two
        (root / "docs" / "did-map.csv").write_text("module,did,status,length_bytes,nrc,session\n" + "".join(
            "%s,%04X,ok,1,,default\n" % (r[0], n) for r in rows if r[2].isdigit() for n in range(int(r[2]))))
    return root


@pytest.mark.parametrize("csv_text, msg", [
    ("module,dids_tried,dids_answering,refused,value\n1001,1,1,0,AB\n", "columns"),
    ("module,dids_tried,dids_answering,refused\n1001,1.5,1,0\n", "whole numbers"),
    ("module,dids_tried,dids_answering,refused\n1001,1,2,0\n", "inconsistent"),
    ("module,dids_tried,dids_answering,refused\n1001,70000,1,0\n", "inconsistent"),
    ("module,dids_tried,dids_answering,refused\n1001,1,1,0\n1001,1,1,0\n", "twice"),
])
def test_bad_coverage_csv_fails_the_build(tmp_path, csv_text, msg):
    root = _tree(tmp_path, csv_text)
    with pytest.raises(ValueError, match=msg):
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


def test_module_without_a_coverage_row_shows_zero(tmp_path):
    root = _tree(tmp_path, "module,dids_tried,dids_answering,refused\n1001,10,5,1\n")
    out = tmp_path / "out"
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(out))
    assert "(0 of 65536 tried)" in (out / "modules.html").read_text()


def test_uncatalogued_module_in_coverage_is_left_out(tmp_path):
    root = _tree(tmp_path, "module,dids_tried,dids_answering,refused\n1001,10,5,1\nFFFF,500,5,0\n")
    out = tmp_path / "out"
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(out))
    text = (out / "modules.html").read_text()
    assert "FFFF" not in text
    assert "10 of %d data items tried" % (65536 * len(yaml.safe_load(open(root / "catalogue" / "modules.yaml")))) in text


def test_banner_release_comes_from_the_timeline():
    assert site_build.car_release([{"release": "4.2.11", "to": "2026-11-22"}, {"release": "4.3.0", "to": None}]) == "4.3.0"
    assert site_build.car_release([{"release": "4.2.11", "from": "2026-11-10"}]) == "4.2.11"  # no "to" key = open
    for bad in ([], [{"release": "4.2.11", "to": "2026-11-22"}],  # none open
                [{"release": "4.2.11", "to": None}, {"release": "4.3.0", "to": None}],  # two open
                [{"release": 4.3, "to": None}]):  # unquoted version loaded as a float
        with pytest.raises(ValueError):
            site_build.car_release(bad)


def test_banner_on_every_page_follows_the_timeline(site):
    with open(os.path.join(REPO, "catalogue", "software.yaml")) as f:
        car = site_build.CAR_TEMPLATE % site_build.car_release(yaml.safe_load(f))
    for name in site[1]:
        assert car in page(site, name), name



def test_help_wanted_lists_open_work(site):
    text = page(site, "help.html")
    for must in ("Data items not decoded yet", "Modules not identified", "Provisional signals", "Leads",
                 "Open questions", "Looked for, not found", "How you can help"):
        assert must in text
    sigs = decode.load(os.path.join(REPO, "catalogue/signals.yaml"))
    assert "%d signals are" % sum(1 for s in sigs if s["confidence"] == "P") in text
    checks = yaml.safe_load(open(os.path.join(REPO, "catalogue/checks.yaml")))
    not_c = {s["id"] for s in sigs if s["confidence"] != "C"}
    still_open = [c for c in checks if c["signal"].startswith("lead:") or c["signal"] in not_c]
    assert still_open and text.count("(queued ") == len(still_open)
    assert 'href="findings.html#1001-gateway"' in text  # leads link to their findings section
    mods = yaml.safe_load(open(os.path.join(REPO, "catalogue/modules.yaml")))
    assert "%d of %d modules are not confirmed" % (
        sum(1 for m in mods if m.get("status") in ("unverified", "unknown")), len(mods)) in text


def test_help_wanted_leaves_out_checks_of_confirmed_signals(tmp_path):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    sigs = decode.load(os.path.join(REPO, "catalogue/signals.yaml"))
    not_c = {s["id"] for s in sigs if s["confidence"] != "C"}
    c_id = next(s["id"] for s in sigs if s["id"] not in not_c)
    base = yaml.safe_load((root / "catalogue/checks.yaml").read_text())[0]
    kinds = {"Confirmed question.": c_id, "Provisional question.": min(not_c), "Lead question.": "lead:" + base["a"]["did"]}
    (root / "catalogue/checks.yaml").write_text(yaml.safe_dump(
        [dict(base, id="c%d" % i, signal=sig, hypothesis=text) for i, (text, sig) in enumerate(kinds.items())]))
    out = tmp_path / "out"
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(out))
    help_text = (out / "help.html").read_text()
    assert "Confirmed question." not in help_text
    assert "Provisional question." in help_text and "Lead question." in help_text


def test_help_wanted_fails_without_leads(tmp_path):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    f = root / "docs/findings.md"
    f.write_text("# Findings\n\n## 1001 Gateway\n\n- **Leads**: one\n\n## Open questions\n\n- **Tyre pressure**: none\n")
    with pytest.raises(ValueError, match="Help wanted"):  # no Not found item
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


def test_help_wanted_counts_every_lead_and_not_found_block(site):
    text = page(site, "help.html")
    findings = open(os.path.join(REPO, "docs/findings.md")).read()
    findings = findings[findings.index("\n## "):]  # the key above the first module defines "Lead"; it is not one
    kinds = re.findall(r"^- \*\*(Leads?|Not found)\b", findings, re.M)
    n_leads = sum(1 for k in kinds if k.startswith("Lead"))
    n_nf = len(kinds) - n_leads
    got_leads = int(re.search(r"(\d+) groups of leads", text).group(1))
    got_nf = int(re.search(r"(\d+) searches that found nothing", text).group(1))
    assert n_leads and n_nf and got_leads >= n_leads and got_nf >= n_nf
    help_body = text[text.index("<h2>Leads</h2>"):]
    # nested and plain-label forms are found too, with their sub-lines
    for nested in ("<code>E500</code> begins with the odometer", "<code>41F8</code>", "<code>EE71</code> bytes 5 and 19",
                   "Rear auto against manual", "one-pedal level"):
        assert nested.lower() in help_body.lower(), nested
    assert "Tyre pressure" in text  # findings' own Open questions section


def test_findings_blocks_keep_blank_lines_and_continuations():
    lines = ["- **Leads**:", "", "  - first", "  - second", "lazy text", "- **Signals**: x", "  - Not found: y"]
    got = site_build.Site._blocks(lines, site_build.Site._kind)
    assert got[0] == ("- **Leads**:\n\n  - first\n  - second\nlazy text", "lead")
    assert got[1] == ("- Not found: y", "nf")


def test_help_wanted_anchors_exist_on_the_findings_page(site):
    help_text, findings = page(site, "help.html"), page(site, "findings.html")
    anchors = set(re.findall(r'href="findings\.html#([^"]+)"', help_text))
    assert anchors
    for a in anchors:
        assert 'id="%s"' % a in findings, a


def test_help_wanted_table_rows_and_order(tmp_path):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    out = tmp_path / "out"
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(out))
    text = (out / "help.html").read_text()
    sigs = decode.load(os.path.join(REPO, "catalogue/signals.yaml"))
    dec: dict = {}
    for s in sigs:
        if s.get("other_car"):
            continue  # read only on another car: not decoded here
        for a in {m.strip().upper() for m in s["module"].split(",")}:
            dec.setdefault(a, set()).add(str(s["did"]).upper())
    cov = {r["module"].upper(): int(r["dids_answering"]) for r in csv.DictReader(open(root / "docs/coverage.csv"))}
    mods = {str(m["addr"]).upper() for m in yaml.safe_load(open(root / "catalogue/modules.yaml"))}
    left = {a: max(cov.get(a, 0) - len(dec.get(a, ())), 0) for a in mods}
    rows = re.findall(r'<tr><td data-label="Module"><code>([0-9A-F]{4})</code>.*?data-label="Not decoded">(\d+)</td>',
                      text, re.S)
    assert len(rows) == len(mods)
    assert {a: int(n) for a, n in rows} == left
    assert [int(n) for _, n in rows] == sorted(left.values(), reverse=True)


def test_help_wanted_open_questions_are_cleaned(tmp_path):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    checks = yaml.safe_load((root / "catalogue/checks.yaml").read_text())[:1]
    checks[0]["hypothesis"] = "Seen on 2026-12-20 when the lid opened."
    (root / "catalogue/checks.yaml").write_text(yaml.safe_dump(checks))
    out = tmp_path / "out"
    site_build.build(Inputs(str(root), frozenset(INPUTS)), str(out))
    text = (out / "help.html").read_text()
    assert "December 2026" in text and "2026-12-20" not in text
    (root / "catalogue/checks.yaml").write_text("id: x\n")
    with pytest.raises(ValueError, match="checks.yaml"):
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out2"))


def test_findings_blocks_nested_kinds_lazy_lines_and_unlabelled_questions():
    lines = ["- **Leads**:", "  - Lead: a", "  - Not found: y", "- **Signals**:", "  - **Leads**: b", "lazy c"]
    got = site_build.Site._blocks(lines, site_build.Site._kind)
    assert [k for _, k in got] == ["lead", "nf", "lead"]
    assert got[1][0] == "- Not found: y"
    assert got[2][0].endswith("\nlazy c")
    qs = site_build.Site._blocks(["- **Tyre**: a", "  - sub", "- Why does X change?"],
                                 lambda label: "top", any_bullet=True)
    assert [b for b, _ in qs] == ["- **Tyre**: a\n  - sub", "- Why does X change?"]


def test_plain_labels_with_code_and_lowercase_are_found():
    lines = ["- Leads (`D211`, seen once): moves before the lock.", "- **12 V lead-acid battery**: x",
             "- **Signals**:", "  - lead: y"]
    got = site_build.Site._blocks(lines, site_build.Site._kind)
    assert [b for b, _ in got] == ["- Leads (`D211`, seen once): moves before the lock.", "- lead: y"]


def test_signals_from_another_car_are_labelled(site):
    sigs = decode.load(os.path.join(REPO, "catalogue", "signals.yaml"))
    other = [x for x in sigs if x.get("other_car")]
    tested = [x for x in sigs if x.get("tested_on") and not x.get("other_car")]
    assert other and tested, "the catalogue has both kinds to test with"
    signals = page(site, "signals.html").replace("&quot;", '"').replace("&#x27;", "'")
    for x in other:
        assert "read on another car: %s" % x["other_car"] in signals
    for x in tested:
        assert "tested on another car: %s" % x["tested_on"] in signals
    assert "read on another car" in page(site, "help.html")  # the Provisional list marks it too


@pytest.mark.parametrize("bullet, fails", [
    ("  - `E3B7` (`pilot_assist_state`): moves with the other two.", True),        # a graded signal left as a lead
    ("  - Health (`battery_health_2051`, P): constant.", True),
    ("  - `E3B7` (`pilot_assist_state`; seen: 2026-11-15, C): switch together.", True),  # a colon inside brackets
    ("  - `D211` moves with `charge_cable_lock`: 2 s before.", False),                  # a reference in the subject
    ("  - `EE18` bytes 2-3 (bytes 0-1 are `ac_inlet_voltage`, C): move with AC power.", False),
    ("  - **Leads (P, `pilot_assist_state`)**: moves together.", True),                # an id in a bold label
    ("  1. `E3B7` (`pilot_assist_state`): moves.", True),                            # a numbered item
    ("    - `E3B7` (`pilot_assist_state`): one level deeper.", True),
    ("  - `D211`: changes 1 to 2 s before `charge_cable_lock` moves.", False),        # a reference after the colon
    ("  - `D211` moves with `charge_cable_lock` (C), see above.", False),             # no colon: not checked
    ("  - `D211` moves; `charge_cable_lock` (C): see above.", False),                 # colon after the first sentence
    ("  - **Not found**: nothing new.\n    - `X123` (`pilot_assist_state`): no change.", False),  # a Not found inside
    ("  + `E3B7` (`pilot_assist_state`): moves.", True),
    ("  - Health (`battery_health_2051`,\n    P): constant.", True),                  # the subject wraps
    ("  - __Leads (`pilot_assist_state`)__: moves together.", True),
    ("  - `E3B7` byte 0: `pilot_assist_state` moves.", True),                         # the id follows "byte N:"
    ("  - Torque vs. speed (`pilot_assist_state`, P): moves.", True),
    ("  - `EE13`: rises with the pack.", True),                                      # a catalogued DID and nothing else
    ("  - `1601:EE13` (the outside voltage): rises with the pack.", True),
    ("  - `EE13` bytes 4-5: rise with the pack.", False),                             # other bytes may be a lead
    ("  - `2047` bytes 4-5: `pilot_assist_state` moved too.", False),                   # a signal of another DID is a mention
    ("  - `2047` follows motor revs. Compared with (`pilot_assist_state`, C): lags.", False),  # "revs." ends the sentence
    ("  - Health\n    of the pack\n    (`battery_health_2051`, P): constant.", True),   # wraps twice
    ("  - `EE13` against the pack: 2 V apart.", False),
    ("  - `1BB3:435C`: the other bytes move.", False),                                 # its signal has a length but no offset
    ("  - `D39F`: moves with the pack.", False),                                     # its signal covers only two bytes
])
def test_a_catalogued_signal_left_under_leads_fails_the_build(tmp_path, bullet, fails):
    root = _tree(tmp_path)
    f = root / "docs" / "findings.md"
    text = f.read_text()
    anchor = "## 1601 Vehicle dynamics / parking brake\n"
    assert anchor in text
    i = text.index("- **Leads**:\n", text.index(anchor)) + len("- **Leads**:\n")
    f.write_text(text[:i] + bullet + "\n" + text[i:])
    if fails:
        with pytest.raises(ValueError, match="catalogued signal"):
            site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))
    else:
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


@pytest.mark.parametrize("line, fails", [
    ("- **Leads (2026-12-21)**: `E3B7` (`pilot_assist_state`, C): switch together on drives.", True),
    ("- Lead: `E3B7` (`pilot_assist_state`, P): begins with it.", True),
    ("- **Leads (2026-12-21)**: `D211` changes before `charge_cable_lock` moves.", False),
    ("+ Lead: `E3B7` (`pilot_assist_state`, P): begins with it.", True),
    ("1. __Leads (2026-12-21)__: `E3B7` (`pilot_assist_state`, C): switch together.", True),
    ("- **Leads\n  (2026-12-21)**: `E3B7` (`pilot_assist_state`, C): switch together.", True),
])
def test_a_catalogued_signal_on_the_leads_label_line_fails_the_build(tmp_path, line, fails):
    root = _tree(tmp_path)
    f = root / "docs" / "findings.md"
    text = f.read_text()
    anchor = "## 1601 Vehicle dynamics / parking brake\n\n"
    assert anchor in text
    i = text.index(anchor) + len(anchor)
    f.write_text(text[:i] + line + "\n" + text[i:])
    if fails:
        with pytest.raises(ValueError, match="catalogued signal"):
            site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))
    else:
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


def md_page(site, name):
    return (site[0] / (name[:-5] + ".md")).read_text()


def test_every_page_has_a_markdown_copy(site):
    for name in site[1]:
        text, html = md_page(site, name), page(site, name)
        blocks = text.split("\n\n")
        assert blocks[0].startswith("# ") and "\n" not in blocks[0]
        assert blocks[1].startswith("> From %s%s, version 0123456. Unofficial notes from one UK Polestar 4, software 4.3.0;"
                                    % (site_build.SITE_URL, name))
        assert "\n" not in blocks[1] and site_build.SITE_URL + "llms.txt" in blocks[1]
        for h in hazards.load(os.path.join(REPO, "catalogue", "hazards.yaml")):
            if h.action == "block":
                assert "%04X:%04X" % (h.module, h.did) in blocks[1]
        assert '<link rel="alternate" type="text/markdown" href="%s.md">' % name[:-5] in html
        for bad in ("<script", "<option", "data-label", "<button", "Any module"):
            assert bad not in text, name
        assert all(re.match(r"https?://", u) for u in re.findall(r"\]\(([^)]*)\)", text)), name
        assert "\nSources: " in text


def spec_quotes():
    """The agreed texts quoted in docs/site-ai-design.md (top text, then the three prompts), braces filled in."""
    with open(os.path.join(REPO, "docs", "site-ai-design.md")) as f:
        quotes = [m.strip()[2:] for m in re.findall(r"^ *> .+$", f.read(), re.M)]
    fill = {"{version}": "", "{commit}": "0123456", "{release}": "4.3.0", "{hazards.md}": site_build.SITE_URL + "hazards.md",
            "{contribute.md}": site_build.SITE_URL + "contribute.md", "{llms.txt}": site_build.SITE_URL + "llms.txt",
            "{repo}": site_build.REPO_URL}
    assert len(quotes) == 4
    out = []
    for i, q in enumerate(quotes):
        q = q.replace("{blocked reads}", blocked(", ") if i == 2 else blocked())
        for k, v in fill.items():
            q = q.replace(k, v)
        out.append(q)
    return out


def test_warnings_and_prompts_are_the_agreed_texts(site):
    top, *prompts = spec_quotes()
    for name in site[1]:
        assert md_page(site, name).split("\n\n")[1] == "> " + top.replace("{url}", site_build.SITE_URL + name)
    shown = re.findall(r'<pre class="prompt"[^>]*>(.*?)</pre>', page(site, "ai.html"), re.S)
    assert [unescape(x) for x in shown] == prompts
    assert ("Never read " + blocked() + ", directly, by broadcast or in a range; other reads need care, see "
            + site_build.SITE_URL + "hazards.md.") in (site[0] / "llms.txt").read_text()


def test_markdown_copy_holds_all_the_text_of_the_page(site):
    def bare(text):
        return re.sub(r"[\s*`|\\\[\]#-]", "", text)
    for name in site[1]:
        html = page(site, name).split("</h1>")[1].split("</main>")[0]
        html = re.sub(r"<(script|select|button|svg)\b.*?</\1>|<a [^>]*>View as Markdown</a>", "", html, flags=re.S)
        body = md_page(site, name).split("\n\n", 2)[2].rsplit("\nSources: ", 1)[0]
        body = re.sub(r"^ *\d+\. ", "", re.sub(r"\]\(https?://[^)]*\)", "", body), flags=re.M)
        want, got = bare(unescape(gate.TAG.sub("", html))), bare(body)
        at = next((i for i, (x, y) in enumerate(zip(got, want)) if x != y), min(len(got), len(want)))
        same = got == want  # not asserted directly: pytest's diff of two long strings takes minutes
        assert same, "%s differs at ...%r, page has %r" % (name, got[max(at - 40, 0):at + 40], want[max(at - 40, 0):at + 40])


def test_hazards_markdown_has_every_rule_and_the_recovery_steps(site):
    body = md_page(site, "hazards.html").split("\n\n", 2)[2]
    for h in hazards.load(os.path.join(REPO, "catalogue", "hazards.yaml")):
        row = next(x for x in body.splitlines() if x.startswith("| `%04X:%04X` |" % (h.module, h.did)))
        assert ("| Never read |" if h.action == "block" else "| Caution |") in row
    for step in ("## If a module stops answering", "docker stop p4-live", "Do not retry", "unplug the adaptor"):
        assert step in body


def test_sub_bullets_stay_under_their_leads(site):
    """Flattened, a lead would stand beside the facts with no Unconfirmed mark."""
    with open(os.path.join(REPO, "docs", "findings.md")) as f:
        nested = len(re.findall(r"^  - ", f.read(), re.M))
    assert nested and len(re.findall(r"^  - ", md_page(site, "findings.html"), re.M)) == nested
    lead = md_page(site, "findings.html").split("- Unconfirmed **Leads**:\n", 1)[1]
    assert lead.startswith("  - ")
    assert re.search(r"^  - ", md_page(site, "help.html"), re.M)


def test_no_commit_leaves_no_version(tmp_path):
    site_build.build(Inputs(REPO, frozenset(INPUTS)), str(tmp_path / "out"))
    top = (tmp_path / "out" / "index.md").read_text().split("\n\n")[1]
    assert top.startswith("> From %sindex.html. Unofficial" % site_build.SITE_URL)


def test_signals_markdown_has_every_signal(site):
    rows = [r for r in md_page(site, "signals.html").splitlines() if r.startswith("| ")]
    assert len(rows) == len(decode.load(os.path.join(REPO, "catalogue", "signals.yaml"))) + 2
    assert {len(re.findall(r"(?<!\\)\|", r)) for r in rows} == {6}


def test_scan_command_survives(site):
    assert "./p4 export --format csv --no-data | cut -d, -f1-4 > my-scan.csv" in md_page(site, "contribute.html")


def test_markdown_links(site):
    s = site_build.Site(site[2], str(site[0]))
    assert s.md_link("hazards.html") == site_build.SITE_URL + "hazards.md"
    assert s.md_link("findings.html#1001-gateway") == site_build.SITE_URL + "findings.md#1001-gateway"
    assert s.md_link("#x") is None
    assert s.md_link("http://static.nhtsa.gov/a.pdf") == "http://static.nhtsa.gov/a.pdf"
    assert s.md_link(site_build.SOURCE_URL + "catalogue/signals.yaml") == site_build.RAW_URL + "catalogue/signals.yaml"
    assert s.md_link(site_build.SOURCE_URL + "README.md") == site_build.SOURCE_URL + "README.md"


def test_every_page_has_the_copy_controls(site):
    for name in site[1]:
        text, md = page(site, name), name[:-5] + ".md"
        assert '<button type="button" class="copy" hidden data-md="%s">Copy page for AI</button>' % md in text
        assert '<a href="%s">View as Markdown</a>' % md in text
        assert site_build.COPY_JS in text


def test_module_buttons_point_at_their_own_section(site):
    html = page(site, "findings.html")
    sections = re.split(r"^## ", md_page(site, "findings.html"), flags=re.M)[1:]
    heads = re.findall(r"<h2[^>]*>(.*?)</h2>", html.split("<main>")[1], re.S)
    assert len(heads) == len(sections)
    got = [int(n) for n in re.findall(r'data-section="(\d+)">Copy this module for AI', html)]
    for head, n in re.findall(r'data-head="([0-9A-F]{4})" data-section="(\d+)"', html):  # COPY_JS refuses a section with another heading
        assert sections[int(n)].lstrip("`").startswith(head)
    assert len(re.findall(r'<h2[^>]*>(?:<code>)?([0-9A-F]{4})\b[^\n]*</h2>\n<p class="copy-row"><button[^>]* data-head="\1"', html)) == len(got)
    assert got == [i for i, s in enumerate(sections) if re.match(r"[0-9A-F]{4}\b", s)] and got


def test_copy_script_never_copies_a_failed_fetch():
    assert "if(!r.ok)throw" in site_build.COPY_JS and "Could not copy" in site_build.COPY_JS
    assert 'if(t.slice(0,2)!=="# ")throw' in site_build.COPY_JS  # a Wi-Fi login page answers 200
    # A module copy is the title and warning, then its own section (data-section counts from 0, before the first "## ").
    assert 't.split(/^## /m)[+b.dataset.section+1]' in site_build.COPY_JS
    assert 't.split("\\n\\n").slice(0,2)' in site_build.COPY_JS


def test_llms_txt_lists_every_page_and_its_links_resolve(site):
    text = (site[0] / "llms.txt").read_text()
    assert text.startswith("# Polestar 4 DoIP\n\n> ")
    assert "Never read " + blocked() in text
    urls = re.findall(r"^- \[[^\]]+\]\(([^)]+)\): \S", text, re.M)
    local = [u[len(site_build.SITE_URL):] for u in urls if u.startswith(site_build.SITE_URL)]
    assert local == [n[:-5] + ".md" for n in site[1]]
    assert all((site[0] / n).is_file() for n in local)
    raw = [u[len(site_build.RAW_URL):] for u in urls if u.startswith(site_build.RAW_URL)]
    assert raw == ["catalogue/signals.yaml", "catalogue/hazards.yaml", "docs/did-map.csv"]
    assert all(os.path.isfile(os.path.join(REPO, p)) for p in raw)


def test_use_with_ai_page(site):
    text = page(site, "ai.html")
    prompts = re.findall(r'<pre class="prompt" id="([a-z]+)">(.*?)</pre>', text, re.S)
    assert [i for i, _ in prompts] == ["ask", "scan", "fix"]
    for i, body in prompts:
        assert 'data-text="%s">Copy prompt</button>' % i in text
        assert "{" not in body
    assert blocked() in prompts[0][1] and blocked(", ") in prompts[1][1]
    for must in ("--allow-caution", "--paced", "identify", "whois", "strings", "runs/"):
        assert must in prompts[1][1]
    for must in ("not the project's maintainer", "never contact a car", "other tools or websites"):
        assert must in unescape(prompts[2][1])
    assert "Home Assistant" not in text


def test_footer_points_to_the_ai_files(site):
    for name in site[1]:
        assert '<a href="ai.html">Use with AI</a>' in page(site, name).split("<footer>")[1]
        assert '<a href="llms.txt">llms.txt</a>' in page(site, name).split("<footer>")[1]


def test_a_page_without_a_description_fails_the_build(tmp_path, monkeypatch):
    monkeypatch.delitem(site_build.PAGE_NOTES, "glossary.html")
    with pytest.raises(ValueError, match="glossary.html"):
        site_build.build(Inputs(REPO, frozenset(INPUTS)), str(tmp_path / "out"))


def test_three_blocked_reads_are_listed_in_words(site):
    s = site_build.Site(site[2], str(site[0]))
    s.hazards = [hazards.Hazard(module=0x1301, did=d, action="block", why="x") for d in (1, 2, 3)]
    assert s.blocked_reads() == "1301:0001, 1301:0002 or 1301:0003"


def test_an_unknown_relative_link_fails(site):
    with pytest.raises(ValueError, match="nowhere.html"):
        site_build.Site(site[2], str(site[0])).md_link("nowhere.html")


def findings_tree(tmp_path, extra):
    root = tmp_path / "repo"
    for rel in INPUTS:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, rel), root / rel)
    path = root / "docs" / "findings.md"
    path.write_text(path.read_text().replace("\n## Open questions\n", extra + "\n## Open questions\n", 1))
    s = site_build.Site(Inputs(str(root), frozenset(INPUTS)), str(tmp_path))
    s.findings_page()
    return (tmp_path / "findings.md").read_text()


def test_every_kind_of_lead_label_is_marked(tmp_path):
    text = findings_tree(tmp_path, "\n- **Fine (2026-11-14)**: a.\n  - Lead: b.\n- **Counters (2026-11-14, leads)**: c.\n- Lead on `D910`: e.\n- **Leads (x,\n  night)**: f.\n- Misleading: d.\n")
    assert "\n  - Unconfirmed Lead: b.\n- Unconfirmed **Counters (November 2026, leads)**: c.\n- Unconfirmed Lead on `D910`: e.\n- Unconfirmed **Leads (x, night)**: f.\n- Misleading: d.\n" in text


@pytest.mark.parametrize("bullet", ["- Lead: a.", "+ Lead: a.", "* __Leads__: a.", "1. Lead: a.", "- **Leads (x,\n  night)**: a.",
                                    "- Lead\n  on `D910`: a."])
def test_help_wanted_finds_every_form_of_lead_bullet(bullet):
    assert [k for _, k in site_build.Site._blocks(bullet.split("\n"), site_build.Site._kind)] == ["lead"]


def test_a_numbered_or_plus_bullet_ends_the_block_before_it():
    blocks = site_build.Site._blocks(["- Lead: a.", "+ b.", "- Lead: c.", "2. d."], site_build.Site._kind)
    assert [b for b, _ in blocks] == ["- Lead: a.", "- Lead: c."]


def test_the_definition_of_a_lead_is_not_badged(site):
    assert "<strong>Lead</strong> =" in page(site, "findings.html")
    assert not re.search(r"Unconfirmed</span> <strong>Lead</strong> =", page(site, "findings.html"))


def test_a_badged_lead_that_help_wanted_would_miss_fails_the_build(tmp_path):
    root = _tree(tmp_path)
    f = root / "docs" / "findings.md"
    text = f.read_text()
    i = text.index("## ")  # Help wanted lists module sections only
    f.write_text(text[:i] + "- **Lead** on `D910`: before the first section.\n\n" + text[i:])
    with pytest.raises(ValueError, match="Help wanted lists"):
        site_build.build(Inputs(str(root), frozenset(INPUTS)), str(tmp_path / "out"))


def test_markdown_copies_link_to_markdown_pages_with_anchors(site):
    links = [u for name in site[1] for u in re.findall(r"\]\(([^)]*#[^)]*)\)", md_page(site, name))
             if u.startswith(site_build.SITE_URL)]
    assert links and not [u for u in links if ".html#" in u]


def test_a_bullet_that_would_be_flattened_fails_the_build(tmp_path):
    with pytest.raises(ValueError, match="findings.md: .* bullets"):
        findings_tree(tmp_path, "\n- **Signals**:\n    - **Leads**: x\n")


@pytest.mark.parametrize("name", ["signals.md", "llms.txt"])
def test_scan_finds_a_split_vin_in_the_ai_files(site, tmp_path, name):
    out = tmp_path / "out"
    shutil.copytree(site[0], out)
    patterns = os.path.join(REPO, "scripts", "patterns.txt")
    assert main(["scan", str(out), "--patterns", patterns, "--parts", os.path.join(REPO, "catalogue", "hardware.yaml")]) == 0
    with open(out / name, "a") as f:
        f.write("vin YSM4ZP**" + "AA0TF000000**\n")
    assert main(["scan", str(out), "--patterns", patterns, "--parts", os.path.join(REPO, "catalogue", "hardware.yaml")]) == 1
