"""Render the public site's pages from git-tracked files. See the package docstring and docs/site-design.md.

Every page links to the file it was built from on GitHub. Free text from the repository passes through
`gate.clean` before it is placed in a page; the finished output is scanned by `gate.scan_dir`.
"""
import csv
import html
import io
import itertools
import os
import re
import shutil
import sys

import markdown
from markdown.extensions.toc import slugify as toc_slug
import yaml

from .. import crosscheck, decode, hazards, privacy
from ..render import DID_SPACE, TOKENS, e
from . import diagram, gate
from .inputs import Inputs
from .to_markdown import convert

REPO_URL = "https://github.com/kylegordon/polestar4-doip"
SOURCE_URL = REPO_URL + "/blob/main/"
SITE_URL = "https://kylegordon.github.io/polestar4-doip/"
RAW_URL = "https://raw.githubusercontent.com/kylegordon/polestar4-doip/main/"
OWNER = "kylegordon"  # the owner's GitHub handle; the site names no one else
CAR_TEMPLATE = "one UK Polestar 4, customer software %s"


def car_release(timeline: list) -> str:
    """The current release from catalogue/software.yaml: the one entry with no "to" (missing, null or empty).

    Exactly one open entry is required, and release must be quoted text (an unquoted 4.30 would load as the float 4.3)."""
    entries = [t for t in timeline or [] if isinstance(t, dict)]
    current = [t for t in entries if t.get("to") in (None, "")]
    if len(current) != 1:
        raise ValueError("catalogue/software.yaml: expected one entry with no 'to', found %d" % len(current))
    release = current[0].get("release")
    if not isinstance(release, str) or not release:
        raise ValueError("catalogue/software.yaml: release must be quoted text, got %r" % (release,))
    return release


NAV = (("index.html", "Start here"), ("modules.html", "Modules"), ("networks.html", "Networks"), ("hazards.html", "Hazards"), ("signals.html", "Signals"),
       ("findings.html", "Findings"), ("help.html", "Help wanted"), ("contribute.html", "Contribute"),
       ("glossary.html", "Glossary"), ("ai.html", "Use with AI"))
# One line per page for llms.txt; a page without one fails the build.
PAGE_NOTES = {
    "index.html": "what the project is and how sure its facts are",
    "modules.html": "every module, with counts of data items and signals",
    "networks.html": "which modules are probably on the same network, from their fault codes",
    "hazards.html": "reads that upset the car, and how to recover. Read before suggesting any command",
    "signals.html": "every decoded value, with module, DID, unit and grade",
    "findings.html": "what is known about each module, leads included. Long",
    "help.html": "what is not decoded yet, and open questions",
    "contribute.html": "how to scan a car safely and send results",
    "glossary.html": "terms in plain English",
    "ai.html": "starter prompts",
}
RAW_DATA = (("catalogue/signals.yaml", "every signal with its encoding, scaling and examples"),
            ("catalogue/hazards.yaml", "the reads to avoid, with the evidence"),
            ("docs/did-map.csv", "every DID that answered, per module, with its length (no values)"))

COVERAGE_COLUMNS = ["module", "dids_tried", "dids_answering", "refused"]  # counts only; see `p4 didmap`
DID_MAP_COLUMNS = ["module", "did", "status", "length_bytes", "nrc", "session"]  # never a value; see `p4 didmap`
STATUS = {"confirmed": "Yes, on this car, by its behaviour or its part numbers.",
          "unverified": "Not confirmed on this car: the name or role is the usual one for this address on related cars.",
          "unknown": "Not yet."}
LABEL = {"C": "Confirmed", "P": "Provisional"}
LIST_INDENT = 2  # docs/findings.md nests by two spaces; the package's default of 4 would flatten leads in among the facts
WITHHELD = {"identity": "withheld: it identifies the car", "possible": "withheld: it may identify the car",
            "position": "withheld: it shows where the car is",
            "contact": "withheld: it is a phone number"}
# In docs/findings.md: the blocks that get an id, and code spans that may name a DID.
FINDINGS_TOKEN = re.compile(r"<(/?)(li|p|tr)\b([^>]*)>|<code>([^<]*)</code>")
DID_SPAN = re.compile(r"(?:([0-9A-F]{4})[: ])?([0-9A-F]{4})")
KEYED_SPAN = re.compile(r"\b([0-9A-F]{4})((?:/[0-9A-F]{4})*):([0-9A-F]{4})\b")  # `1A12/1A13:D938`, `1631:D003,1637:D003`
RANGE_GAP = re.compile(r"[ \t]*(?:-|&ndash;|\u2013)[ \t]*")  # one line: two neighbouring bullets are not a range
LIST_GAP = re.compile(r"\s*(?:/|,|and|,\s*and)\s*")
MD_CODE = re.compile(r"`([^`\n]+)`")
MONTHS = set("january february march april may june july august september october november december "
             "jan feb mar apr jun jul aug sep sept oct nov dec".split())
# Other tracked files that write DIDs up with their module address, in the order a module page links to them.
NOTES = (("DISCOVERIES.md", "see the discovery log"), ("docs/did-entries.md", "see the project's notes"),
         ("docs/did-sessions.md", "see the project's notes"))


def did_mentions(text: str, spans: list[tuple[str, int, int]], home: str | None, modules: dict,
                 answered: dict[str, list[str]]) -> list[tuple[int, str, str]]:
    """The answering DIDs that code spans in text name: (span index, module, DID). spans: (code, start, end) in order.
    A span names a DID bare (on home; none when home is None), as `<addr>:<DID>` or `<addr> <DID>`, several as
    `<addr>/<addr>:<DID>` or `<addr>:<DID>,<addr>:<DID>`, or with the span before it as `<addr>`/`<addr>:<DID>`.
    A bare DID after "/", "," or "and" following a DID of another module than home is on that module too
    (`1601:EF06`, `EFA5` and `EFA6`); when home is set and the DID answers on both, neither is credited. A span
    `A`-`B` on the same line after one naming A covers the answering DIDs from A to B on A's module, when A and B
    both answered there (so a scan of `0000`-`FFFF` names nothing). A bare module address names the module, and
    `<addr> <addr>` lists modules. Only DIDs that answered on the module count, so a value is rarely taken for a DID."""
    out: list[tuple[int, str, str]] = []
    prev: tuple[str | None, str] | None = None  # the last span, when it named one DID: module (None: neither), DID
    prev_mod: str | None = None  # the last span, when it was a bare module address
    last_end: int | None = None
    for i, (code, start, end) in enumerate(spans):
        gap = text[last_end:start] if last_end is not None else None
        last_end = end
        code = code.strip()
        m = DID_SPAN.fullmatch(code)
        if m and not m.group(1) and m.group(2) in modules:
            prev, prev_mod = None, m.group(2)
            continue
        if m and m.group(1) and " " in code and m.group(2) in modules:
            prev = prev_mod = None
            continue
        keys: list[tuple[str | None, str]]
        if m:
            keys = [(m.group(1) or home, m.group(2))]
        else:
            keys = [(k.group(1), k.group(3)) for k in KEYED_SPAN.finditer(code)]
            keys += [(a, k.group(3)) for k in KEYED_SPAN.finditer(code) for a in k.group(2).split("/")[1:]]
        if m and m.group(1) and prev_mod and gap is not None and gap.strip() == "/":
            keys.append((prev_mod, m.group(2)))
        carried = (m and not m.group(1) and prev and prev[0] and prev[0] != home and gap is not None
                   and LIST_GAP.fullmatch(gap))
        if m and prev and carried:
            did = m.group(2)
            if did in answered.get(prev[0] or "", []):
                keys = [(None if home and did in answered.get(home, []) else prev[0], did)]
        found = [(a, d) for a, d in keys if a]
        if (m and prev and prev[0] and gap is not None and RANGE_GAP.fullmatch(gap)
                and (not m.group(1) or m.group(1) == prev[0])):
            ends = answered.get(prev[0], [])
            if prev[1] in ends and m.group(2) in ends:
                found = [(prev[0], d) for d in ends if prev[1] <= d <= m.group(2)]
        out += [(i, a, d) for a, d in found if a and d in answered.get(a, [])]
        if m and carried and prev:
            prev = (prev[0], m.group(2))
        else:
            prev = (keys[0][0], keys[0][1]) if m and keys[0][0] and len(keys) == 1 else None
        prev_mod = None
    return out


KNOWN_BADGE = '<span class="badge k">Known</span>'
EXTRACT = 600  # characters of a lead or note shown in a module page's table
# A sentence that leans on the one before it, and one that says a DID is not something.
LEANS = re.compile(r"\b(?:it|its|same reason|the presses)\b(?! (?:on|off)\b)", re.I)
NEGATIVE = re.compile(r"^[^;]*\bdo(?:es)? not follow\b|\bnothing shows\b|\bruled out\b|\bwithdrawn\b")  # case as written: a log on 1011 says WITHDRAWN
COUNTS_BACK = re.compile(r"\bthe (?:two|three|four|five|six|seven|eight|nine|ten) that (\w+(?: \w+)?)")  # "...lists the three that now refuse"
LEAD_WORDS = re.compile(r"\(leads?\b[^)]*\)|:\s*leads?(?:\.?$| for\b)")  # "(lead)", "...: leads.", "...: leads for a watch"
GRADED = re.compile(r"\((?:[^)]*[ ,;])?(?:C|P|marked)\)|\((?:C|P|marked)[ ,;][^)]*\)")  # "(C)", "(P, ...)", "(..., marked)"


def lead_extract(learned: str, ident: str, did: str) -> str:
    """Plain text of the sentence of a lead or note (the page item with this id) that names the DID, alone or in a range,
    after the item's bold label unless that is Leads or Signals, and with a later sentence that counts back to it."""
    m = re.search(r' id="%s"[^>]*>(.*?)(?=<(?:li|tr)\b|<p id=|\Z)' % re.escape(ident), learned, re.S)
    if not m:
        raise ValueError("no item %s on the page for the lead on %s" % (ident, did))
    bold = re.match(r'\s*(?:<span class="badge[^"]*">[^<]*</span>\s*)?<strong>(.*?)</strong>', m.group(1), re.S)
    label = " ".join(html.unescape(re.sub(r"<[^>]+>", "", bold.group(1))).split()) if bold else ""
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).split())
    head = re.match(r"%s[^:]{0,80}: " % re.escape(label), text) if label else None
    if re.match(r"(?:Leads?|Signals?|What it is)\b", label) or head and GRADED.search(head.group(0)):
        if head and GRADED.search(head.group(0)):
            text = text[head.end():]
        label = ""  # a label with a grade, "Brake pressure words (C)", belongs to its own signals
    text = re.sub(r"^(?:Unconfirmed )?(?:(?:Leads?|Signals?|What it is)\b[^:]{0,80}: )?", "", text)
    if not text:
        raise ValueError("item %s, the lead on %s, has no text" % (ident, did))
    said = re.split(r"(?<=[.]) (?=[0-9A-Z]|[a-z0-9]+_[a-z0-9_]+\b)", text)
    alone = [s for s in said if re.search(r"(?<![0-9A-F])%s(?![0-9A-F])" % did, s)]
    ranged = sorted((int(hi, 16) - int(lo, 16), n) for n, words in enumerate(said) for lo, hi in re.findall(
        r"\b([0-9A-F]{4})\s*[-\u2013]\s*([0-9A-F]{4})\b", words) if lo <= did <= hi and (lo, hi) != ("0000", "FFFF"))
    if not alone and not ranged:
        return "Named in a longer note."
    hit: str = alone[0] if alone else said[ranged[0][1]]  # the narrowest range
    at, own = said.index(hit), hit
    last = at
    leans = bool(LEANS.search(hit.split("; ")[0]))  # "400E ... held; it is the same level ...": "it" is its own subject
    while at and leans and len(said[at - 1]) + 1 + len(hit) <= EXTRACT:
        at -= 1
        hit = said[at] + " " + hit
        leans = bool(LEANS.search(said[at]))
    if at and leans:  # what it leans on does not fit: the DID's own sentence alone
        hit = own
    if len(hit) > EXTRACT:
        # Too long: keep the words that name the DID, from the start of the sentence if they fall within the limit.
        if alone:
            named = re.search(r"(?<![0-9A-F])%s(?![0-9A-F])" % did, hit)
        else:
            named = next((r for r in re.finditer(r"\b([0-9A-F]{4})\s*[-\u2013]\s*([0-9A-F]{4})\b", hit)
                          if r.group(1) <= did <= r.group(2)), None)
        pos = named.start() if named else 0
        start = 0 if pos < EXTRACT - 150 else hit.rfind(" ", 0, pos - 150) + 1
        if start + EXTRACT >= len(hit):
            hit = "\u2026 " + hit[start:]
        else:
            hit = ("\u2026 " if start else "") + hit[start:start + EXTRACT].rsplit(" ", 1)[0] + " \u2026"
    for n in range(last + 1, len(said)):
        back = COUNTS_BACK.search(said[n])
        if back and back.group(1).rstrip(".") in hit:
            hit += (" " if n == last + 1 and not hit.endswith("\u2026") else " \u2026 ") + said[n]
            last = n
    return hit if not label or hit.startswith(label) else "%s: %s" % (label, hit)


def did_runs(dids: list[str]) -> str:
    """The codes as HTML, a run of three or more consecutive ones as first to last."""
    runs: list[list[str]] = []
    for did in dids:
        if runs and int(did, 16) == int(runs[-1][-1], 16) + 1:
            runs[-1].append(did)
        else:
            runs.append([did])
    return ", ".join("<code>%s</code> to <code>%s</code>" % (r[0], r[-1]) if len(r) > 2 else ", ".join("<code>%s</code>" % d for d in r)
                     for r in runs)


def subject_end(part: str, pos: int) -> int | None:
    """Where the subject of a list item starting at pos ends: the first ": " outside brackets and code in its first
    sentence (AGENTS.md, the site's subject rule), or None when the first sentence has no such colon."""
    depth, i = 0, pos
    while i < len(part):
        if part.startswith("<code>", i):
            i = part.find("</code>", i) + 7
            continue
        if part.startswith(("<ul", "<ol", "<li", "</li", "<p", "</p", "<tr", "</tr"), i):
            return None
        c = part[i]
        if c == "<":
            i = part.find(">", i) + 1
            continue
        if c in "([":
            depth += 1
        elif c in ")]":
            depth = max(0, depth - 1)
        elif depth == 0 and c in ":." and part[i + 1:i + 2] in (" ", "\n", ""):
            return i if c == ":" else None
        i += 1
    return None

SITE_CSS = TOKENS + """
:root{color-scheme:light dark;--bad:#b3261e}
@media (prefers-color-scheme: dark){:root{--bad:#ff8a80}}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,sans-serif;margin:0}
header,main,footer,.banner{max-width:980px;margin:0 auto;padding:0 16px}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 16px;padding-top:14px;padding-bottom:10px;border-bottom:1px solid var(--line)}
header .brand{font-weight:700;color:var(--fg);text-decoration:none;margin-right:8px}
nav{display:flex;flex-wrap:wrap;gap:4px 14px}nav a{color:var(--acc);text-decoration:none}nav a[aria-current]{color:var(--fg);font-weight:600}
.banner{color:var(--mut);font-size:14px;padding-top:8px;padding-bottom:8px}
main{padding-bottom:32px}
h1{font-size:26px;line-height:1.25;margin:16px 0 8px}h2{font-size:20px;margin-top:32px}h3{font-size:17px}
a{color:var(--acc)}
code,pre{font-family:ui-monospace,Menlo,monospace;font-size:14px}
pre{background:var(--card);padding:10px 12px;border-radius:6px;overflow-x:auto}
.mut{color:var(--mut)}
.card{background:var(--card);padding:12px 14px;border-radius:8px;margin:12px 0}
.warn{border:2px solid var(--bad);border-radius:8px;padding:12px 14px;margin:16px 0}
.warn h2{margin-top:0;color:var(--bad);font-size:18px}
.stats{display:flex;flex-wrap:wrap;gap:12px;margin:12px 0}.stats div{background:var(--card);border-radius:8px;padding:10px 14px;min-width:140px}
.stats b{display:block;font-size:24px}
.table{overflow-x:auto}
.grid td.on{text-align:center;color:var(--acc);background:var(--card)}.grid tr>*:first-child{min-width:210px}
table{border-collapse:collapse;width:100%;font-size:15px}th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:600}
.badge{display:inline-block;border-radius:4px;padding:0 6px;font-size:13px;font-weight:600;white-space:nowrap}
.badge.c{color:var(--ok);border:1px solid var(--ok)}.badge.p{color:var(--warn);border:1px solid var(--warn)}
.badge.k{color:var(--fg);border:1px solid var(--mut)}
.badge.u{color:var(--mut);border:1px dashed var(--mut)}
.badge.block{color:var(--bad);border:1px solid var(--bad)}.badge.caution{color:var(--warn);border:1px solid var(--warn)}
li.lead{list-style:none;margin-left:-1.2em;border-left:3px dashed var(--mut);padding-left:10px}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.filters input,.filters select{font:inherit;padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
.filters input{flex:1 1 220px}
ol.steps>li{margin-bottom:18px}.stop{color:var(--bad);font-weight:600}
dl dt{font-weight:700;margin-top:14px}dl dd{margin-left:0}
button.copy{font:inherit;font-size:14px;padding:4px 10px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);cursor:pointer}
button.copy:hover{border-color:var(--acc)}button.copy:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.copy-row{font-size:14px;margin:8px 0}.copy-row a{margin-left:8px}
pre.prompt{white-space:pre-wrap}
footer{border-top:1px solid var(--line);padding-top:12px;padding-bottom:24px;font-size:14px;color:var(--mut)}
""" + diagram.CSS + """@media (max-width:640px){
 table.cards thead{display:none}table.cards tr{display:block;border-bottom:1px solid var(--line);padding:6px 0}
 table.cards td{display:block;border:0;padding:2px 0}table.cards td[data-label]::before{content:attr(data-label) ": ";color:var(--mut)}
}
"""

# The clipboard call has to start inside the click, with the fetch passed to it as a promise, or Safari refuses it.
COPY_JS = r"""
(function(){
function get(b){
  if(b.dataset.text)return Promise.resolve(document.getElementById(b.dataset.text).textContent);
  return fetch(b.dataset.md).then(function(r){if(!r.ok)throw new Error(r.status);return r.text();}).then(function(t){
    if(t.slice(0,2)!=="# ")throw new Error("not the file");
    if(!b.dataset.section)return t;
    var s=t.split(/^## /m)[+b.dataset.section+1];
    if(!s||s.replace("`","").indexOf(b.dataset.head)!==0)throw new Error("section");
    return t.split("\n\n").slice(0,2).join("\n\n")+"\n\n## "+s;});
}
function put(p){
  if(!navigator.clipboard)return Promise.reject(new Error("clipboard"));
  if(window.ClipboardItem&&navigator.clipboard.write)try{
    return navigator.clipboard.write([new ClipboardItem({"text/plain":p.then(function(t){return new Blob([t],{type:"text/plain"});})})]);
  }catch(e){return Promise.reject(e);}
  return p.then(function(t){return navigator.clipboard.writeText(t);});
}
document.querySelectorAll("button.copy").forEach(function(b){
  var label=b.textContent,out=b.nextElementSibling;b.hidden=false;
  b.addEventListener("click",function(){
    var p=get(b);p.catch(function(){});
    put(p).then(function(){b.textContent="Copied";out.textContent="";setTimeout(function(){b.textContent=label;},2000);},
      function(){b.textContent=label;out.textContent=b.dataset.text?"Could not copy. Select the text instead.":"Could not copy. Use View as Markdown instead.";});});});
})();
"""


def copy_button(label: str, **data: str) -> str:
    """A copy button, hidden until COPY_JS runs, and the place where COPY_JS reports a failure."""
    attrs = "".join(' data-%s="%s"' % (k, e(v)) for k, v in data.items())
    return '<button type="button" class="copy" hidden%s>%s</button><span class="mut" role="status"></span>' % (attrs, label)


def md_name(page: str) -> str:
    return page.removesuffix(".html") + ".md"


def module_page_name(addr: str) -> str:
    return "module-%s.html" % addr


def badge(conf: str) -> str:
    return '<span class="badge %s">%s</span>' % (conf.lower(), LABEL[conf])


def unconfirmed() -> str:
    return '<span class="badge u">Unconfirmed</span>'


def t(text: object) -> str:
    """Free text from the repository, cleaned (dates, identifiers) and escaped."""
    return e(gate.clean(str(text)))


def source_link(path: str) -> str:
    return '<a href="%s%s">%s</a>' % (SOURCE_URL, e(path), e(path))


class Site:
    def __init__(self, inputs: Inputs, out_dir: str, commit: str = ""):
        self.inputs = inputs
        self.out = out_dir
        # Short id only: 7 characters cannot form the 10-digit run privacy.mask hides.
        self.commit = commit if re.fullmatch(r"[0-9a-f]{7,40}", commit or "") else ""
        self.pages: list[str] = []
        self.modules = self._modules()
        self.coverage = self._coverage()
        self.did_map = self._did_map()
        self.module_findings: dict[str, tuple[str, str, str]] = {}  # address: heading, anchor, HTML; set by findings_page
        self.module_titles: dict[str, str] = {}  # page name: title; set by module_pages
        # address: DID: candidate items naming it, best first: (rank 0 subject, 1 lead, 2 other; item id; is a lead)
        self.mentions: dict[str, dict[str, list[tuple[int, str, bool]]]] = {}
        self.elsewhere: dict[str, dict[str, tuple[str, str]]] = {}  # module -> DID -> (link, words)
        self.did_entries = decode.load_did_entries(inputs.input_path("catalogue/dids.yaml"))
        self.parts = gate.load_parts(inputs.read_input("catalogue/hardware.yaml"))
        self.signals = decode.load(inputs.input_path("catalogue/signals.yaml"))
        hazards.clear_cache()
        self.hazards = hazards.load(inputs.input_path("catalogue/hazards.yaml"))
        self.networks = decode.load_networks(inputs.input_path("catalogue/networks.yaml"))
        self.dtcs = decode.load_dtcs(inputs.input_path("catalogue/dtc.yaml"))
        self.links = decode.load_links(inputs.input_path("catalogue/links.yaml"), self.dtcs)
        self.release = car_release(yaml.safe_load(inputs.read_input("catalogue/software.yaml")))
        self.car = CAR_TEMPLATE % self.release
        known = set(self.modules)
        for sig in self.signals:
            for addr in sig["module"].split(","):
                if addr.strip().upper() not in known:
                    raise ValueError("signal %s: module %s is not in catalogue/modules.yaml" % (sig["id"], addr))
        grouped = {a for net in self.networks.named.values() for a in net["modules"]} | self.networks.no_network | self.networks.no_list
        if grouped != known:
            raise ValueError("catalogue/networks.yaml and catalogue/modules.yaml differ on: %s" % ", ".join(sorted(grouped ^ known)))
        linked = {m for x in self.links.expects for m in [*x["module"], x["from"]]} | {m for _, ms in decode.link_codes(self.dtcs).values() for m in ms} | {m for v in self.links.values.values() for m in v}
        if linked - known:
            raise ValueError("catalogue/links.yaml or dtc.yaml: not in catalogue/modules.yaml: %s" % ", ".join(sorted(linked - known)))
        for h in self.hazards:
            if "%04X" % h.module not in known:
                raise ValueError("hazard %04X:%04X: module is not in catalogue/modules.yaml" % (h.module, h.did))

    def _modules(self) -> dict[str, dict]:
        doc = yaml.safe_load(self.inputs.read_input("catalogue/modules.yaml")) or []
        mods: dict[str, dict] = {}
        for m in doc:
            addr = str(m["addr"]).upper()
            if addr in mods:
                raise ValueError("catalogue/modules.yaml: module %s appears twice" % addr)
            if m.get("status") not in ("confirmed", "unverified", "unknown"):
                raise ValueError("catalogue/modules.yaml: %s: status must be confirmed, unverified or unknown" % addr)
            mods[addr] = m
        return mods

    def _coverage(self) -> dict[str, dict[str, int]]:
        """docs/coverage.csv: per module counts of DIDs tried / answering / refused, for catalogued modules.
        Any other shape fails the build."""
        reader = csv.reader(io.StringIO(self.inputs.read_input("docs/coverage.csv")))
        header = next(reader, None)
        if header != COVERAGE_COLUMNS:
            raise ValueError("docs/coverage.csv: columns must be exactly %s, found %s" % (COVERAGE_COLUMNS, header))
        cov: dict[str, dict[str, int]] = {}
        for row in reader:
            if len(row) != len(COVERAGE_COLUMNS):
                raise ValueError("docs/coverage.csv: bad row %r" % (row,))
            addr = row[0].upper()
            if addr in cov:
                raise ValueError("docs/coverage.csv: module %s appears twice" % row[0])
            if not all(re.fullmatch(r"[0-9]{1,6}", v) for v in row[1:]):
                raise ValueError("docs/coverage.csv: %s: counts must be whole numbers" % row[0])
            tried, answering, refused = (int(v) for v in row[1:])
            if tried > DID_SPACE or answering + refused > tried:
                raise ValueError("docs/coverage.csv: %s: counts are inconsistent" % row[0])
            if addr not in self.modules:
                print("site: coverage.csv: skipping %s (not in catalogue/modules.yaml)" % row[0], file=sys.stderr)
                continue  # scanned but not named in catalogue/modules.yaml yet: same as the private status site
            cov[addr] = {"tried": tried, "answering": answering, "refused": refused}
        return cov

    def _did_map(self) -> dict[str, list[tuple[str, int]]]:
        """docs/did-map.csv: (DID, length) of every DID that answered in the default session, per catalogued module (the
        extended-session rows are left out of the pages). Any other shape fails the build."""
        reader = csv.reader(io.StringIO(self.inputs.read_input("docs/did-map.csv")))
        header = next(reader, None)
        if header != DID_MAP_COLUMNS:
            raise ValueError("docs/did-map.csv: columns must be exactly %s, found %s" % (DID_MAP_COLUMNS, header))
        found: dict[str, dict[str, int]] = {}
        for n, row in enumerate(reader, 2):
            if (len(row) != len(DID_MAP_COLUMNS) or not re.fullmatch(r"[0-9A-F]{4}", row[0])
                    or not re.fullmatch(r"[0-9A-F]{4}", row[1]) or row[2] not in ("ok", "nrc") or row[5] not in ("default", "extended")
                    or (row[2] == "ok" and not re.fullmatch(r"[0-9]{1,5}", row[3]))):
                raise ValueError("docs/did-map.csv: bad row on line %d" % n)
            addr, did, status, length = row[:4]
            if status != "ok" or row[5] != "default" or addr not in self.modules:
                continue
            if did in found.setdefault(addr, {}):
                raise ValueError("docs/did-map.csv: %s:%s appears twice" % (addr, did))
            found[addr][did] = int(length)
        return {addr: sorted(dids.items()) for addr, dids in found.items()}

    def coverage_totals(self) -> dict[str, int]:
        tried = sum(c["tried"] for c in self.coverage.values())
        return {"tried": tried, "space": DID_SPACE * len(self.modules),
                "answering": sum(c["answering"] for c in self.coverage.values())}

    def scan_state(self) -> str:
        """One sentence: every data item tried, or which modules are not fully scanned. Blocked reads do not count as missing."""
        blocked = {(h.module, h.did) for h in self.hazards if h.action == "block"}
        short, skipped = [], False
        for addr in self.modules:
            tried = self.coverage.get(addr, {"tried": 0})["tried"]
            if tried < DID_SPACE - sum(1 for m, _ in blocked if m == int(addr, 16)):
                short.append("<code>%s</code> (%d of %d tried)" % (e(addr), tried, DID_SPACE))
            elif tried < DID_SPACE:
                skipped = True
        if short:
            return "Not every module has been fully scanned yet. Still to finish: %s." % ", ".join(short)
        return "Every possible data item on every catalogued module has been tried%s." % (
            ', apart from <a href="hazards.html">reads that are never made</a>' if skipped else "")

    def blocked_reads(self, last: str = " or ") -> str:
        reads = ["%04X:%04X" % (h.module, h.did) for h in self.hazards if h.action == "block"]
        return last.join([", ".join(reads[:-1]), reads[-1]] if len(reads) > 1 else reads)

    def ai_top(self, name: str) -> str:
        """The one-line warning at the top of every Markdown copy."""
        version = ", version %s" % self.commit[:7] if self.commit else ""
        return ("> From %s%s%s. Unofficial notes from one UK Polestar 4, software %s; other cars may differ. Facts are "
                "marked Confirmed, Provisional or Unconfirmed (a lead only). Never read %s, directly, by broadcast or in a "
                "range; other reads need care, see %shazards.md. Do not paste VINs, serial numbers or locations into an AI "
                "chat. All pages: %sllms.txt" % (SITE_URL, name, version, self.release, self.blocked_reads(), SITE_URL, SITE_URL))

    def md_link(self, href: str) -> str | None:
        """Where a page's link goes in its Markdown copy: always a full address, or None for a link within the page."""
        if href.startswith("#"):
            return None
        if href.startswith(SOURCE_URL) and href.endswith((".yaml", ".csv")):
            return RAW_URL + href[len(SOURCE_URL):]
        if href.startswith(("https://", "http://")):
            return href
        pages = set(dict(NAV)) | {module_page_name(a) for a in self.modules}
        name, mark, anchor = href.partition("#")
        if name not in pages and href != "llms.txt":
            raise ValueError("no full address for the link %r" % href)
        return SITE_URL + (md_name(name) + mark + anchor if name in pages else href)

    def write_markdown(self, name: str, title: str, body: str, sources: list[str]) -> None:
        try:
            text = convert(body, self.md_link)
            src = ", ".join("[%s](%s)" % (p, self.md_link(SOURCE_URL + p)) for p in sources)
        except ValueError as err:
            raise ValueError("%s: Markdown copy: %s" % (name, err)) from err
        with open(os.path.join(self.out, md_name(name)), "w", encoding="utf-8") as f:
            f.write("# %s\n\n%s\n\n%s\nSources: %s\n" % (title, self.ai_top(name), text, src))

    def write(self, name: str, title: str, body: str, sources: list[str], menu: str = "") -> None:
        """menu: the menu entry to highlight, for a page that is not in the menu itself."""
        nav = "".join('<a href="%s"%s>%s</a>' % (href, ' aria-current="page"' if href == (menu or name) else "", label)
                      for href, label in NAV)
        src = ", ".join(source_link(p) for p in sources)
        built = " Built from commit <code>%s</code>." % self.commit[:7] if self.commit else ""
        doc = (
            '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<link rel="alternate" type="text/markdown" href="%s">'
            '<title>%s · Polestar 4 DoIP</title><style>%s</style></head><body>\n'
            '<header><a class="brand" href="index.html">Polestar 4 DoIP</a><nav>%s</nav></header>\n'
            '<p class="banner">Everything here comes from %s. Other markets and software versions may differ.</p>\n'
            '<main><h1>%s</h1>\n<p class="copy-row">%s <a href="%s">View as Markdown</a></p>\n%s\n</main>\n'
            '<footer><p>This page is built from %s in the <a href="%s">project repository</a>.%s '
            'Read-only diagnostic reads only; read <a href="hazards.html">Hazards</a> before connecting anything. '
            'No cookies, analytics or third-party scripts. Maintained by %s on GitHub. MIT licence.</p>'
            '<p>For AI tools: <a href="ai.html">Use with AI</a>, <a href="llms.txt">llms.txt</a>.</p></footer>\n'
            '<script>%s</script>\n</body></html>\n'
        ) % (md_name(name), e(title), SITE_CSS, nav, e(self.car), e(title), copy_button("Copy page for AI", md=md_name(name)),
             md_name(name), body, src, REPO_URL, built, e(OWNER), COPY_JS)
        with open(os.path.join(self.out, name), "w", encoding="utf-8") as f:
            f.write(doc)
        self.write_markdown(name, title, body, sources)
        self.pages.append(name)

    # -- pages ---------------------------------------------------------------------------------------------

    def counts(self) -> dict[str, int]:
        return {
            "signals": len(self.signals),
            "confirmed": sum(1 for s in self.signals if s["confidence"] == "C"),
            "provisional": sum(1 for s in self.signals if s["confidence"] == "P"),
            "modules": len(self.modules),
            "blocked": sum(1 for h in self.hazards if h.action == "block"),
            "caution": sum(1 for h in self.hazards if h.action == "caution"),
        }

    def hazard_box(self) -> str:
        blocks = ", ".join("<code>%04X:%04X</code>" % (h.module, h.did) for h in self.hazards if h.action == "block")
        return ('<div class="warn"><h2>Before you connect anything</h2><p>Some reads knock a module off the car\'s '
                'network. Never read %s. The project\'s tool refuses them, but other tools will not. '
                '<a href="hazards.html">Read the hazards and what to do if something goes wrong</a>.</p></div>' % blocks)

    def index(self) -> None:
        c = self.counts()
        cov = self.coverage_totals()
        body = """
<p>This project records what a Polestar 4 reports through its diagnostic (OBD) port when you only ask it
questions. Each car module answers numbered data items. We work out what they mean by watching values change
while doing something to the car: opening a door, pressing the brake, driving. Nothing is written to the car.</p>
<p>It is useful if you own a Polestar 4 and want to know what your car exposes, or if you want to check these
findings against your own car. You do not need to connect anything to read it.</p>
<div class="stats">
<div><b>%(signals)d</b>signals decoded</div>
<div><b>%(confirmed)d</b>Confirmed</div>
<div><b>%(provisional)d</b>Provisional</div>
<div><b>%(modules)d</b>modules answering</div>
<div><b>%(answering)d</b>data items answering</div>
<div><b>%(blocked)d + %(caution)d</b>hazards (never read + caution)</div>
</div>
%(box)s
<h2>How much of the car have we looked at?</h2>
<p>%(scan)s</p>
<p>This is how much we have <em>asked about</em>, not how much we understand. Each module can have up to
65,536 numbered data items. Most are empty. A scan asks for each one and records which answer; working out
what an answer means is a separate, slower job.</p>
<h2>Where to go next</h2>
<ul>
<li><a href="modules.html">Modules</a>: every module, how many data items answer and how many signals are decoded.</li>
<li><a href="findings.html">Findings</a>: what each module is and what has been learned, including leads.</li>
<li><a href="help.html">Help wanted</a>: what is not decoded yet, open leads and questions, and how you can help.</li>
<li><a href="signals.html">Signals</a>: every decoded value, searchable, with how sure we are.</li>
<li><a href="hazards.html">Hazards</a>: reads to avoid and how to recover if a module stops answering.</li>
<li><a href="contribute.html">Contribute</a>: compare with your car, report a correction, or run a scan.</li>
<li><a href="glossary.html">Glossary</a>: the terms used on this site in plain English.</li>
<li><a href="ai.html">Use with AI</a>: give an AI chat or coding agent these pages, with prompts to start from.</li>
</ul>
<h2>How sure are we?</h2>
<ul>
<li>%(c)s: the same change was seen at least twice, in both directions, with the action written down.</li>
<li>%(p)s: seen once, or the meaning fits but has not been repeated.</li>
<li>%(u)s: a lead, something that moved once or at a plausible time. Not in the catalogue yet.</li>
</ul>
<p>Most of this comes from one car; signals read or tested on another owner's car say so in their name. Your car may run
different software and answer differently.</p>
""" % dict(c, answering=cov["answering"], scan=self.scan_state(), box=self.hazard_box(), c=badge("C"), p=badge("P"), u=unconfirmed())
        self.write("index.html", "Start here", body,
                   ["README.md", "catalogue/signals.yaml", "catalogue/modules.yaml", "docs/coverage.csv"])

    def _signal_counts(self) -> dict[str, dict[str, int]]:
        per_conf: dict[str, dict[str, int]] = {a: {"C": 0, "P": 0} for a in self.modules}
        for sig in self.signals:
            if sig.get("other_car"):
                continue  # read only on another car: not one of this car's modules' signals
            for addr in {a.strip().upper() for a in sig["module"].split(",")}:
                if sig["confidence"] in per_conf[addr]:
                    per_conf[addr][sig["confidence"]] += 1
        return per_conf

    def modules_page(self) -> None:
        per_conf = self._signal_counts()
        rows = []
        for addr, m in self.modules.items():
            cov = self.coverage.get(addr, {"tried": 0, "answering": 0, "refused": 0})
            rows.append(
                '<tr><td data-label="Module"><a href="%s"><code>%s</code></a></td><td data-label="Name">%s</td>'
                '<td data-label="Role">%s</td>'
                '<td data-label="Answering">%d</td><td data-label="Confirmed">%d</td>'
                '<td data-label="Provisional">%d</td></tr>' % (
                    module_page_name(addr), e(addr), t(m.get("label", "")), t(m.get("role", "")),
                    cov["answering"], per_conf[addr]["C"], per_conf[addr]["P"]))
        tot = self.coverage_totals()
        c = self.counts()
        body = """
<p>Every catalogued module on this car. Select an address for that module's own page. %s That says nothing about how much we <b>understand</b>: most data items
are empty, and an answer still has to be decoded before it becomes a signal.</p>
<div class="card"><b>Whole car:</b> <span class="mut">%d of %d data items tried; %d answered.
%d signals are %s and %d are %s.</span></div>
<ul>
<li><b>Tried</b>: asked for at least once, in any scan. Each module has 65,536 possible data items (DIDs).</li>
<li><b>Answering</b>: data items that returned a value. Values are not shown here.</li>
<li>%s and %s: decoded signals in the catalogue (see <a href="signals.html">Signals</a>),
counted under every module they use.</li>
</ul>
<div class="table"><table class="cards"><thead><tr><th>Module</th><th>Name</th><th>Role</th>
<th>Answering</th><th>Confirmed</th><th>Provisional</th></tr></thead><tbody>
%s
</tbody></table></div>
<p class="mut">Each module's page says whether it has been identified on this car or only carries the usual name for that address on related cars.
The numbers are counts only; they are regenerated from the project's scan records on every release.</p>
""" % (self.scan_state(), tot["tried"], tot["space"], tot["answering"],
       c["confirmed"], badge("C"), c["provisional"], badge("P"), badge("C"), badge("P"), "\n".join(rows))
        self.write("modules.html", "Modules", body, ["catalogue/modules.yaml", "catalogue/signals.yaml", "docs/coverage.csv"])

    def module_pages(self) -> None:
        """One page per module: findings, signals, hazards and the DIDs that answered (code and length, never a value)."""
        self._index_notes()
        per_conf = self._signal_counts()
        for addr, m in self.modules.items():
            name = module_page_name(addr)
            heading, anchor, learned = self.module_findings.get(addr, ("", "", ""))
            label = "" if m.get("label") in (None, "", "?") else str(m["label"])
            title = heading or gate.clean(("%s %s" % (addr, label)).strip())
            self.module_titles[name] = title
            parts = ['<p><a href="modules.html">All modules</a></p>']
            role = "" if m.get("role") in (None, "", "?") else t(m["role"])
            facts = [("Name", t(label)), ("Role", role), ("Identified", STATUS[m["status"]]), ("Note", t(m.get("note") or "")),
                     ("Networks", self._networks_of(addr))]
            parts.append('<div class="card">%s</div>' % "".join("<p><b>%s:</b> %s</p>" % f for f in facts if f[1]))

            cov = self.coverage.get(addr, {"tried": 0, "answering": 0, "refused": 0})
            dids = self.did_map.get(addr, [])
            if len(dids) != cov["answering"]:
                raise ValueError("module %s: docs/coverage.csv counts %d answering DIDs but docs/did-map.csv lists %d; "
                                 "regenerate both with ./p4 didmap" % (addr, cov["answering"], len(dids)))
            hazard = {"%04X" % h.did: h for h in self.hazards if "%04X" % h.module == addr}
            sigs = sorted((s for s in self.signals if addr in {a.strip().upper() for a in s["module"].split(",")}),
                          key=lambda s: (str(s["did"]).upper(), s["id"]))
            groups, unknown = self._did_rows(addr, dids, sigs, hazard, learned)
            parts.append('<div class="stats">\n<div><b>%d</b>data items answering</div>\n<div><b>%d</b>Confirmed signals</div>\n'
                         '<div><b>%d</b>Provisional signals</div>\n<div><b>%d</b>other named items</div>\n<div><b>%d</b>unconfirmed leads</div>\n</div>'
                         % (cov["answering"], per_conf[addr]["C"], per_conf[addr]["P"], len(groups["known"]), len(groups["lead"])))

            if hazard:
                parts.append('<div class="warn"><h2>Reads to avoid on this module</h2><ul>%s</ul>'
                             '<p><a href="hazards.html">All hazards, and what to do if a module stops answering</a>.</p></div>' % "".join(
                                 '<li><code>%s:%s</code> <span class="badge %s">%s</span>: %s</li>' % (
                                     addr, did, h.action, "Never read" if h.action == "block" else "Caution", t(h.why))
                                 for did, h in sorted(hazard.items())))

            parts.append("<h2>Data items</h2>")
            rows = [r for g in groups.values() for r in g]
            if rows:
                if any(s.get("other_car") for s in sigs):
                    parts.append('<p class="mut">Signals read only on another car are listed but not counted above.</p>')
                parts.append('<p class="mut">Values that identify the car or show where it is are '
                             'withheld. Part numbers are this car\'s, and the same on every car of the same build. '
                             '%s: the reply itself, or the ISO standard, says what it is. Not graded: the findings mention it, '
                             'but no test has graded it. Meaning not known: it answers, and what it holds is not known yet. '
                             '<a href="index.html">What the other labels mean</a>.</p>' % KNOWN_BADGE)
                parts.append('<div class="table"><table class="cards"><thead><tr><th>DID</th><th>Bytes</th><th>What it is</th><th>Value</th>'
                             '<th>Unit</th><th>Status</th></tr></thead><tbody>\n%s\n</tbody></table></div>' % "\n".join(rows))
            if unknown:
                parts.append('<details class="card"><summary>Show %s</summary><div class="table"><table class="cards">'
                             '<thead><tr><th>DID</th><th>Bytes</th></tr></thead><tbody>\n%s\n</tbody></table></div></details>' % (
                                 "the one more that answered, meaning not known yet" if len(unknown) == 1 else
                                 "the %d more that answered, meaning not known yet" % len(unknown), "\n".join(
                                     '<tr><td data-label="DID"><code>%s</code></td>\n<td data-label="Bytes">%d</td></tr>' % u for u in unknown)))
            if not rows and not unknown:
                parts.append("<p>None recorded.</p>")

            parts.append("<h2>What has been learned</h2>")
            if learned:
                parts.append('<p class="mut">Items marked %s are leads: seen once or only plausible. Same text as on '
                             '<a href="findings.html#%s">Findings</a>.</p>\n%s' % (unconfirmed(), e(anchor), learned))
            else:
                parts.append('<p>This module has no section of its own on <a href="findings.html">Findings</a> yet.</p>')
            parts.append('<p class="mut"><a href="findings.html">Findings</a> also has sections that cover several modules, such as '
                         'fault codes; those are not repeated here.</p>')

            self.write(name, title, "\n".join(parts), ["catalogue/modules.yaml", "catalogue/signals.yaml", "catalogue/hazards.yaml",
                                                       "catalogue/dids.yaml", "catalogue/hardware.yaml", "docs/findings.md", "docs/coverage.csv",
                                                       "docs/did-map.csv"] + [p for p, _ in NOTES], menu="modules.html")

    def _networks_of(self, addr: str) -> str:
        """The line on a module's own page."""
        if addr in self.networks.no_list:
            return 'not known, it gave no list of fault codes (<a href="networks.html">Networks</a>)'
        nets = [(net["code"], len(net["modules"]) - 1) for net in self.networks.named.values() if addr in net["modules"]]
        if not nets:
            return 'its fault codes name none (<a href="networks.html">Networks</a>)'
        return '%s %s. <a href="networks.html">Which modules name the same ones</a>' % (badge("P"), ", ".join(
            "<code>%s</code> (%s)" % (code, "with %d other%s" % (n, "s" * (n > 1)) if n else "no other module") for code, n in nets))

    def networks_page(self) -> None:
        """After findings_page: the module names are its headings."""
        def plain(addr: str) -> str:
            heading = self.module_findings.get(addr, ("", "", ""))[0].removeprefix(addr).strip()
            return heading or gate.clean(str(self.modules[addr].get("label") or ""))

        def name(addr: str) -> str:
            return '<a href="%s"><code>%s</code></a> %s' % (module_page_name(addr), addr, e(plain(addr)))

        def names(addrs: set[str]) -> str:
            return "<ul>\n%s\n</ul>" % "\n".join("<li>%s</li>" % name(a) for a in sorted(addrs))
        nets = {net["code"]: net["modules"] for net in self.networks.named.values()}
        left = {c: set(m) for c, m in nets.items() if len(m) > 1}
        order: list[str] = []  # each network next to the one it shares most modules with, so that the marks sit together
        while left:
            order.append(min(left, key=lambda c: (-len(left[c] & set(nets[order[-1]])) if order else 0, c)))
            del left[order[-1]]
        rows = list(dict.fromkeys(a for c in order for a in nets[c]))
        grid = "\n".join("<tr><td>%s</td>%s</tr>" % (name(a), "".join(
            '<td class="on">&#9679;</td>' if a in nets[c] else "<td></td>" for c in order)) for a in rows)
        alone: dict[str, list[str]] = {}
        for code, mods in nets.items():
            if len(mods) == 1:
                alone.setdefault(mods[0], []).append("<code>%s</code>" % code)
        codes = decode.link_codes(self.dtcs)
        pairs: dict[tuple[bool, str, str], list[dict]] = {}  # a guess first, so that a sure arrow between the same two is drawn over it
        for x in self.links.expects:
            for m in x["module"]:
                pairs.setdefault((x["match"] == "plain", m, x["from"]), []).append(x)
        short = {a: re.sub(r" *\(.*?\)", "", plain(a)) for a in self.modules}
        said = {k: "; ".join("%s %s" % (x["code"], codes[x["code"]][0]) for x in xs) for k, xs in pairs.items()}
        drawing = diagram.svg(short, nets, [(a, b, sure, "%s %s expects data from %s %s: %s" % (a, short[a], b, short[b], said[sure, a, b])) for sure, a, b in sorted(pairs)])
        expected = "\n".join("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            name(a), name(b), e(said[sure, a, b]), badge("P") if sure else unconfirmed()) for sure, a, b in sorted(pairs, key=lambda k: (not k[0], k)))
        matched = {(x["code"], m) for x in self.links.expects for m in x["module"]}
        open_codes = "\n".join("<tr><td><code>%s</code> %s</td><td>%s</td></tr>" % (c, e(codes[c][0]), ", ".join("<code>%s</code>" % m for m in left_over))
                               for c in sorted(codes) if (left_over := sorted(m for m in codes[c][1] if (c, m) not in matched)))
        values = "\n".join("<tr><td>%s</td><td>%s</td></tr>" % (e(v), ", ".join("<code>%s</code>" % m for m in mods)) for v, mods in self.links.values.items())
        options = "".join('<optgroup label="%s">%s</optgroup>' % (label, "".join('<option value="%s:%s">%s</option>' % (kind, to, e(text)) for to, text in items)) for kind, label, items in (
            ("all", "Same network", [(",".join(nets[c]), "%s: %d modules" % (c, len(nets[c]))) for c in order]),
            ("all", "Same value", [(",".join(m), "%s: %d modules" % (v, len(m))) for v, m in self.links.values.items()]),
            ("one", "Arrows of one module", [(a, "%s %s" % (a, short[a])) for a in sorted({m for k in pairs for m in k[1:]})])))
        body = """
<p>A module that can report "bus off" for a network is taken to be connected to it, so modules that list the same code are
probably on the same network. %s: this comes from the lists of fault codes the modules support, not from wiring or traffic, and
it takes the car maker's own codes to mean the same on every module. A code in a list is a check the module can make, not a fault.</p>
<h2>How the modules are joined</h2>
<p>Modules in one box share a network, directly or through another module in it. The small codes are the shared networks each one names;
those only one module names are in a table below. The tables hold everything in the drawing.
An arrow runs from a module to the one it expects data from, by its "lost communication" and "invalid data" fault codes. Solid (%s): the code's
name says which module. Dashed (%s): the name is a general one, and the module is our match to this car.</p>
<div class="filters"><select id="share" aria-label="Highlight modules that share"><option value="">Highlight modules that share...</option>%s</select></div>
<div class="table">%s</div>
%s
<h2>Networks named by several modules</h2>
<p>One column per network, under its code. A mark means the module names it.</p>
<div class="table"><table class="grid"><thead><tr><th>Module</th>%s</tr></thead><tbody>
%s
</tbody></table></div>
<h2>Named by one module only</h2>
<p>No other module that gave a list names these. The other end can be a part that does not answer here, or a module without a list.</p>
<div class="table"><table><thead><tr><th>Module</th><th>Networks</th></tr></thead><tbody>
%s
</tbody></table></div>
<h2>Who expects data from whom</h2>
<p>The arrows as a table. Names of codes are per SAE J2012. No traffic was looked at.</p>
<div class="table"><table><thead><tr><th>Module</th><th>Expects data from</th><th>Fault code</th><th>How sure</th></tr></thead><tbody>
%s
</tbody></table></div>
<p>Codes of the same kind not matched to another module: it is not known which one is meant, or the name fits the module that lists
the code:</p>
<div class="table"><table><thead><tr><th>Code</th><th>Listed by</th></tr></thead><tbody>
%s
</tbody></table></div>
<h2>Modules that give the same value</h2>
<p>%s: the readings follow each other in recordings of this car. That does not say which module is the source.
<code>1691</code> is left out: it is a second address of <code>1601</code>. <code>1650</code> is left out of the battery voltage: with
the high-voltage system off it reads about 26 V while the battery keeps its voltage. <code>1631</code> and <code>1637</code> are left out of
the battery current: each gives its own motor's share.</p>
<div class="table"><table><thead><tr><th>Value</th><th>Modules</th></tr></thead><tbody>
%s
</tbody></table></div>
<h2>Modules that name no network</h2>
%s
<h2>Not known</h2>
<p>These modules gave no list, so they can be on any of the networks above.</p>
%s
""" % (badge("P"), badge("P"), unconfirmed(), options, drawing, diagram.SCRIPT, "".join("<th><code>%s</code></th>" % c for c in order), grid,
       "\n".join("<tr><td>%s</td><td>%s</td></tr>" % (name(a), ", ".join(c)) for a, c in sorted(alone.items())),
       expected, open_codes, badge("P"), values, names(self.networks.no_network), names(self.networks.no_list))
        self.write("networks.html", "Networks", body, ["catalogue/networks.yaml", "catalogue/links.yaml", "catalogue/dtc.yaml", "catalogue/modules.yaml", "docs/findings.md"])

    @staticmethod
    def _recorded_in(h: hazards.Hazard) -> str:
        where = [] if h.source == "built-in" else ["catalogue/hazards.yaml"]
        if (h.module, h.did) in hazards.BUILTIN_BLOCKED:
            where.append("tool code")
        return " and ".join(where)

    def hazards_page(self) -> None:
        rows = []
        rules = []
        for h in self.hazards:
            rule = "Never read" if h.action == "block" else "Caution"
            mod = self.modules.get("%04X" % h.module, {})
            rows.append('<tr><td data-label="Read"><code>%04X:%04X</code></td><td data-label="Module">%s</td>'
                        '<td data-label="Rule"><span class="badge %s">%s</span></td><td data-label="What happened">%s</td>'
                        '<td data-label="Evidence">%s</td><td data-label="Recorded in">%s</td></tr>' % (
                            h.module, h.did, t(mod.get("role", "")), h.action, rule, t(h.why),
                            t(h.evidence) or '<span class="mut">none recorded</span>',
                            self._recorded_in(h)))
            rules.append("%04X:%04X %s" % (h.module, h.did, h.action))
        body = """
<p>A few reads have upset a module on this car: it restarted or stopped answering, and one read left a fault code
set in it. After one such read the car also refused new diagnostic connections until the adaptor was unplugged; that
is not shown to come from the read. These reads are best avoided. The project's tool refuses them before anything is sent.</p>
<h2>Two kinds of rule</h2>
<ul>
<li><span class="badge block">Never read</span>: the read is refused, on that module and on any broadcast that would
reach it. Seen to knock a module off the network.</li>
<li><span class="badge caution">Caution</span>: refused by default. The read upset the car once under particular conditions
(see "What happened" for each); the tool only allows it with <code>--allow-caution</code> or a
careful (<code>--paced</code>) scan.</li>
</ul>
<div class="warn"><h2>If a module stops answering</h2>
<ol>
<li><b>Stop.</b> Press Ctrl-C, or run <code>docker stop p4-live</code> in another terminal.</li>
<li><b>Do not retry</b> the read that caused it, and do not start another scan.</li>
<li><b>Wait</b> a minute or two. Modules on this car have come back on their own within about a minute.</li>
<li>If the car still refuses diagnostic connections, <b>unplug the adaptor from the OBD port and plug it back
in</b>. Then check with a single harmless command before doing anything else.</li>
<li>Tell us in an issue what you read and what happened, so the rule can be added.</li>
</ol></div>
<h2>The list</h2>
<div class="table"><table class="cards"><thead><tr><th>Read</th><th>Module</th><th>Rule</th><th>What happened</th>
<th>Evidence</th><th>Recorded in</th></tr></thead><tbody>
%s
</tbody></table></div>
<p class="mut">Read = module address : data identifier, both in hexadecimal. A broadcast (functional address
<code>1FFF</code>) or a range sweep through one of these also reaches the module, so the tool refuses those too.
Entries recorded in the tool code as well hold even if the catalogue file is missing.</p>
<h2>The exact rules</h2>
<p>For anyone writing their own tool: one rule per line, <code>module:did action</code>.</p>
<pre>%s</pre>
""" % ("\n".join(rows), e("\n".join(rules)))
        self.write("hazards.html", "Hazards", body, ["catalogue/hazards.yaml", "tool/p4doip/hazards.py"])

    @staticmethod
    def signal_name(s: dict) -> str:
        """The signal's name, marked when it was read only on another owner's car (other_car) or its grade rests on tests
        there (tested_on)."""
        if s.get("other_car"):
            return "%s (read on another car: %s)" % (s["name"], s["other_car"])
        if s.get("tested_on"):
            return "%s (tested on another car: %s)" % (s["name"], s["tested_on"])
        return s["name"]

    def signals_page(self) -> None:
        rows = []
        mods = sorted({m.strip().upper() for s in self.signals for m in s["module"].split(",")})
        for s in sorted(self.signals, key=lambda s: (s["module"], s["did"], s["id"])):
            addrs = [m.strip().upper() for m in s["module"].split(",")]
            labels = " / ".join(str(self.modules.get(a, {}).get("label", "?")) for a in addrs)
            rows.append(
                '<tr data-mod="%s" data-conf="%s"><td data-label="Signal">%s<br><code class="mut">%s</code></td>'
                '<td data-label="Module"><code>%s</code> <span class="mut">%s</span></td><td data-label="DID"><code>%s</code></td>'
                '<td data-label="Unit">%s</td><td data-label="How sure">%s</td></tr>' % (
                    e(",".join(addrs)), s["confidence"], t(self.signal_name(s)), e(s["id"]), e(", ".join(addrs)), t(labels),
                    e(str(s["did"]).upper()), t(str(s.get("unit", "")).strip()), badge(s["confidence"])))
        options = "".join('<option value="%s">%s %s</option>' % (m, m, t(self.modules.get(m, {}).get("label", "")))
                          for m in mods)
        body = """
<p>Every decoded signal in the catalogue: %d in all. Module and DID are hexadecimal addresses. Leads (things
that moved once) are not listed here; they are on the <a href="findings.html">Findings</a> page marked
%s.</p>
<div class="filters" role="search">
<input id="q" type="search" placeholder="Search name, id, module or DID" aria-label="Search signals">
<select id="conf" aria-label="How sure"><option value="">Any confidence</option><option value="C">Confirmed</option><option value="P">Provisional</option></select>
<select id="mod" aria-label="Module"><option value="">Any module</option>%s</select>
</div>
<p id="count" class="mut" aria-live="polite"></p>
<div class="table"><table class="cards" id="sigs"><thead><tr><th>Signal</th><th>Module</th><th>DID</th><th>Unit</th><th>How sure</th></tr></thead><tbody>
%s
</tbody></table></div>
<p class="mut">Encodings, scaling and real examples are in the catalogue file linked below.</p>
<script>
(function(){
var q=document.getElementById("q"),c=document.getElementById("conf"),m=document.getElementById("mod");
var rows=Array.prototype.slice.call(document.querySelectorAll("#sigs tbody tr")),out=document.getElementById("count");
function run(){var s=q.value.toLowerCase(),n=0;rows.forEach(function(r){
var ok=(!c.value||r.dataset.conf===c.value)&&(!m.value||r.dataset.mod.split(",").indexOf(m.value)>=0)&&(!s||r.textContent.toLowerCase().indexOf(s)>=0);
r.hidden=!ok;if(ok)n++;});out.textContent=n+" of "+rows.length+" signals shown";}
[q,c,m].forEach(function(el){el.addEventListener("input",run);});run();
})();
</script>
""" % (len(self.signals), unconfirmed(), options, "\n".join(rows))
        self.write("signals.html", "Signals", body, ["catalogue/signals.yaml", "catalogue/modules.yaml"])

    def _github_links(self, html_text: str, base: str) -> str:
        """Relative links in a rendered document point at the file on GitHub."""
        def fix(m: re.Match) -> str:
            href = m.group(1)
            if re.match(r"[a-z][a-z0-9+.-]*:|#|/", href, re.I):
                return m.group(0)
            path = os.path.normpath(os.path.join(base, href)).replace(os.sep, "/")
            return 'href="%s%s"' % (SOURCE_URL, path)
        return re.sub(r'href="([^"]*)"', fix, html_text)

    def findings_page(self) -> None:
        src = gate.clean(self.inputs.read_input("docs/findings.md"))
        src = re.sub(r"\A# .*\n", "", src)  # the page has its own title
        md = markdown.Markdown(extensions=["tables", "toc", "sane_lists"], extension_configs={"toc": {"toc_depth": "2"}},
                               tab_length=LIST_INDENT)
        html_text = md.convert(src)
        bullets, items = len(re.findall(r"^ *(?:[-*+]|\d+\.) +\S", src, re.M)), html_text.count("<li>")
        if bullets != items:  # a bullet joined to the text above it would lose its lead mark
            self._findings_sections()  # a catalogued signal left under Leads has its own, clearer error
            raise ValueError("docs/findings.md: %d bullets but %d list items; nest bullets by exactly %d spaces"
                             % (bullets, items, LIST_INDENT))
        html_text = self._github_links(html_text, "docs")
        html_text = self._mark_leads(html_text)
        leads = html_text.count('<li class="lead">')
        if not leads:  # the page promises leads are marked; a format change must not drop the badges silently
            raise ValueError("docs/findings.md: no '**Leads**' list items found to mark as Unconfirmed")
        self._compare_leads(html_text)
        html_text = self._index_findings(html_text)
        self._keep_module_findings(html_text)
        html_text = self._module_buttons(html_text)
        body = ('<p>What has been learned, module by module, in the project\'s own words. Paragraphs marked %s are '
                'leads: seen once or only plausible. Signal names in <code>code</code> are catalogue ids '
                '(<a href="signals.html">Signals</a>). Session dates are shown as month and year.</p>'
                '<details class="card"><summary>Contents</summary>%s</details>\n%s') % (unconfirmed(), getattr(md, "toc", ""), html_text)  # set by the toc extension
        self.write("findings.html", "Findings", body, ["docs/findings.md"])

    def _mark_leads(self, html_text: str) -> str:
        """An Unconfirmed badge on every list item labelled as a lead. "**Lead** = ..." defines the word, so it has none."""
        def mark(m: re.Match[str]) -> str:
            # The same labels Help wanted lists.
            if m.string.startswith(" =", m.end()) or self._kind(gate.TAG.sub("", m.group(3) or m.group(4))) != "lead":
                return m.group(0)
            return '<li class="lead">%s%s %s' % (m.group(1) or "", unconfirmed(), m.group(2))
        return re.sub(r"<li>(\s*<p>)?\s*(<strong>(.*?)</strong>|([A-Za-z](?:[^:*<]|</?code>){0,60}):)", mark, html_text, flags=re.S)

    def _compare_leads(self, html_text: str) -> None:
        """Every section has as many badged items on Findings as Help wanted lists for it, so none is missed there."""
        mark = '<li class="lead">'
        listed = {anchor: (head, sum(self._mark_leads(markdown.markdown(
                      blk, extensions=["sane_lists", "tables"], tab_length=LIST_INDENT)).count(mark) for blk in leads))
                  for head, anchor, leads, _ in self._findings_sections()[0]}
        for part in re.split(r"(?=<h2)", html_text):
            m = re.match(r'<h2 id="([^"]+)">(.*?)</h2>', part, re.S)
            title = html.unescape(gate.TAG.sub("", m.group(2))) if m else "the text before the first section"
            if title == self.OPEN_SECTION:  # Help wanted shows that whole section
                continue
            head, count = listed.get(m.group(1) if m else "", (title, 0))
            if part.count(mark) != count:
                raise ValueError("docs/findings.md, %s: %d items are badged Unconfirmed but Help wanted lists %d; write each "
                                 "lead as a plain bullet with its label first" % (head, part.count(mark), count))

    def _keep_module_findings(self, html_text: str) -> None:
        """Each module's rendered section, for its own page. Links within Findings become links to that page.

        A heading that names a module in any other form than "1A01 Name" fails the build: its page would say it has none."""
        for low in re.findall(r"<h[13-6][^>]*>\s*(?:<[^>]+>\s*)*([0-9A-F]{4})\b", html_text):
            if low in self.modules:  # its text would land on the page of the module above it
                raise ValueError("docs/findings.md: the section for module %s must start with '## '" % low)
        for part in re.split(r"(?=<h2)", html_text):
            m = re.match(r'<h2 id="([^"]+)">(.*?)</h2>', part, re.S)
            if not m:
                continue
            heading = html.unescape(gate.TAG.sub("", m.group(2)))
            addr = re.match(r"(?!(?:19|20)\d\d\b)[0-9A-F]{4}\b", heading)  # a year is not an address
            named = [a for a in re.findall(r"\b[0-9A-F]{4}\b", heading.upper()) if a in self.modules]
            if named != ([addr.group()] if addr and addr.group() in self.modules else []):
                raise ValueError("docs/findings.md: heading %r must start with its one module address, in capitals" % heading)
            if not addr:
                continue
            if addr.group() not in self.modules:
                raise ValueError("docs/findings.md: section %s is not in catalogue/modules.yaml" % addr.group())
            if addr.group() in self.module_findings:
                raise ValueError("docs/findings.md: module %s has two sections" % addr.group())
            self.module_findings[addr.group()] = (heading, m.group(1),
                                                  part[m.end():].replace('href="#', 'href="findings.html#').strip())

    def _index_findings(self, html_text: str) -> str:
        """Give each item of docs/findings.md an id, and note which answering DIDs it names: in a module's own section
        (self.mentions), and with their module address anywhere else (self.elsewhere)."""
        out = []
        for part in re.split(r"(?=<h2)", html_text):
            m = re.match(r"<h2[^>]*>(.*?)</h2>", part, re.S)
            title = html.unescape(gate.TAG.sub("", m.group(1))) if m else ""
            addr = re.match(r"(?!(?:19|20)\d\d\b)[0-9A-F]{4}\b", title)
            if addr and addr.group() in self.modules:
                part = self._index_section(addr.group(), "f" + addr.group(), part)
            else:
                # letters only, before any bracket and without month names: ids must not read as dates
                words = re.findall(r"[a-z]+", title.split("(")[0].lower())
                slug = "-".join(w for w in words if w not in MONTHS) or "intro"
                part = self._index_section(None, "f-" + slug, part)
            out.append(part)
        return "".join(out)

    def _index_section(self, addr: str | None, prefix: str, part: str) -> str:
        """List items, and paragraphs and table rows outside lists, get ids "<prefix>-<n>", numbered in order within
        the section. The DIDs named (did_mentions) on this module go in self.mentions; those named with another module's
        address in self.elsewhere for that module. An item is a lead when it, or the nearest list item around it with a
        label, is labelled as one (_kind, as the Unconfirmed badges and Help wanted); a child with its own "Signals" label
        is not. Each DID's items are ranked: one whose subject (subject_end) names it, then leads, then the rest."""
        stack: list[tuple[str, str | None]] = []  # open list items: id, own kind ("" for a label that ends a lead)
        block = ""  # the open paragraph or table row outside any list
        number = itertools.count(1)
        pieces, pos = [], 0
        spans: list[tuple[str, int, int]] = []
        where: list[tuple[str, str | None]] = []  # per span: the item holding it, its kind
        subjects: dict[str, tuple[int, int]] = {}  # item id: where its subject is
        for tok in FINDINGS_TOKEN.finditer(part):
            closing, tag, attrs, code = tok.groups()
            if tag:
                if closing:
                    if tag == "li" and stack:
                        stack.pop()
                    elif not stack:
                        block = ""
                    continue
                if tag != "li" and stack:
                    continue
                ident = "%s-%d" % (prefix, next(number))
                pieces += [part[pos:tok.end() - 1], ' id="%s">' % ident]
                pos = tok.end()
                if tag == "li":
                    kind = "lead" if 'class="lead"' in attrs else None
                    label = re.match(r"(\s*<p>)?\s*(<strong>(.*?)</strong>|([A-Za-z](?:[^:*<]|</?code>){0,60}):)", part[tok.end():], re.S)
                    if kind is None and label:
                        kind = self._kind(gate.TAG.sub("", label.group(3) or label.group(4)))
                        if kind is None and label.group(3) and gate.TAG.sub("", label.group(3)).startswith("Signals"):
                            kind = ""
                    stack.append((ident, kind))
                    start = self._subject_start(part, tok.end())
                    stop = subject_end(part, start)
                    if stop is not None:
                        subjects[ident] = (start, stop)
                else:
                    block = ident
                continue
            spans.append((html.unescape(code), tok.start(), tok.end()))
            where.append((stack[-1][0] if stack else block, next((k for _, k in reversed(stack) if k is not None), None)))
        answered = {a: [d for d, _ in v] for a, v in self.did_map.items()}
        found: dict[str, list[tuple[int, str, bool]]] = {}
        for i, module, did in did_mentions(part, spans, addr, self.modules, answered):
            owner, kind = where[i]
            if not owner:
                continue
            if module == addr:
                lo, hi = subjects.get(owner, (0, -1))
                rank = 0 if lo <= spans[i][1] < hi else 1 if kind == "lead" else 2
                if (rank, owner, kind == "lead") not in found.get(did, []):
                    found.setdefault(did, []).append((rank, owner, kind == "lead"))
            else:
                self.elsewhere.setdefault(module, {}).setdefault(did, ("findings.html#" + owner, "see Findings"))
        if addr:
            self.mentions[addr] = {d: sorted(c, key=lambda x: x[0]) for d, c in found.items()}  # stable: in page order
        return "".join(pieces) + part[pos:]

    def _subject_start(self, part: str, pos: int) -> int:
        """Where an item's subject starts: after any paragraph tag, Unconfirmed badge and label (bold, or plain words
        naming a lead or something not found, before a colon)."""
        m = re.match(r"\s*(?:<p>)?\s*(?:<span class=\"badge[^\"]*\">[^<]*</span>)?\s*", part[pos:])
        pos += m.end() if m else 0
        label = re.match(r"<strong>.*?</strong>:?\s*|([A-Za-z](?:[^:*<]|</?code>){0,60}):\s*", part[pos:], re.S)
        if label and (not label.group(1) or self._kind(gate.TAG.sub("", label.group(1)))):
            pos += label.end()
        return pos

    def _index_notes(self) -> None:
        """DIDs that DISCOVERIES.md and the DID notes name with their module address (self.elsewhere, after Findings).
        Under a "#### " heading that names exactly one module, a bare DID is that module's; any other heading ends it."""
        answered = {a: [d for d, _ in v] for a, v in self.did_map.items()}
        for path, words in NOTES:
            text = self.inputs.read_input(path)
            for chunk in re.split(r"(?m)^(?=#)", text):
                head = re.match(r"#### (.*)", chunk)
                addrs = {a for a in re.findall(r"\b[0-9A-F]{4}\b", head.group(1)) if a in self.modules} if head else set()
                home = addrs.pop() if len(addrs) == 1 else None
                spans = [(m.group(1), m.start(), m.end()) for m in MD_CODE.finditer(chunk)]
                for _, module, did in did_mentions(chunk, spans, home, self.modules, answered):
                    self.elsewhere.setdefault(module, {}).setdefault(did, (SOURCE_URL + path, words))

    def _lead(self, addr: str, did: str) -> str | None:
        """The page item that holds a lead on this DID; none when its words only say what the DID is not."""
        return next((owner for _, owner, is_lead in self.mentions.get(addr, {}).get(did, [])
                     if is_lead and not NEGATIVE.search(lead_extract(self.module_findings[addr][2], owner, did))), None)

    def _did_rows(self, addr: str, dids: list[tuple[str, int]], sigs: list[dict], hazard: dict[str, hazards.Hazard],
                  learned: str) -> tuple[dict[str, list[str]], list[tuple[str, int]]]:
        """The module page's table rows by kind (signals, known names, leads, ungraded notes), and the DIDs nothing is known about.
        A lead or note has one row for the DIDs it covers with the same words and reply length."""
        def row(codes: list[str], size: str, what: str, status: str, value: str = "", unit: str = "") -> str:
            # One cell per line: the output scan's joined-text view would read adjacent numbers as one.
            h = hazard.get(codes[0])
            mark = '<span class="badge %s">%s</span> ' % (h.action, "Never read" if h.action == "block" else "Caution") if h else ""
            return ('<tr><td data-label="DID">%s</td>\n<td data-label="Bytes">%s</td>\n<td data-label="What it is">%s</td>\n'
                    '<td data-label="Value">%s</td>\n<td data-label="Unit">%s</td>\n<td data-label="Status">%s</td></tr>' % (
                        did_runs(codes), size, mark + what, value, unit, status))

        groups: dict[str, list[str]] = {"signal": [], "known": [], "lead": [], "note": []}
        shared: dict[tuple[str, str, str, int, str], list[str]] = {}  # (kind, item, words, length, hazard DID) -> DIDs
        unknown: list[tuple[str, int]] = []
        length = dict(dids)
        ungraded = '<span class="mut">Not graded</span>'
        for s in sigs:
            did = str(s["did"]).upper()
            what = '%s<br><code class="mut">%s</code>' % (t(self.signal_name(s)), e(s["id"]))
            entry = decode.did_entry(self.did_entries, addr, did) or {}
            if entry.get("private"):
                what += "<br>" + t(entry["name"])
            groups["signal"].append(row([did], str(length.get(did, "")), what + self._more(addr, did), badge(s["confidence"]),
                                        WITHHELD[entry["private"]] if entry.get("private") else "", t(str(s.get("unit", "")).strip())))
        decoded = {str(s["did"]).upper() for s in sigs if not s.get("other_car")}
        for did, size in dids:
            entry = decode.did_entry(self.did_entries, addr, did) or {}
            private = entry.get("private")
            if not private and (int(did, 16) in privacy.MASKED_DIDS | privacy.EMBEDDED_ID_DIDS or "%s:%s" % (addr, did) in privacy.PRIVATE_KEYS):
                raise ValueError("module %s: %s answers and tool/p4doip/privacy.py keeps its value private, but catalogue/dids.yaml "
                                 "gives it no private text" % (addr, did))
            if did in decoded:
                continue
            seen = self.mentions.get(addr, {}).get(did, [])
            lead = self._lead(addr, did)
            if private or entry.get("basis"):
                sure = KNOWN_BADGE + (" per ISO 14229-1" if entry.get("basis") == "standard" else "")
                if "not known" in entry["name"]:
                    sure = '<span class="mut">Meaning not known</span>'
                elif lead and not entry.get("basis"):
                    sure = unconfirmed()
                numbers = [] if private else self.parts.get(addr, {}).get(did, [])
                value = WITHHELD[private] if private else ", ".join("<code>%s</code>" % e(v) for v in numbers)
                groups["known"].append(row([did], str(size), t(entry["name"]) + self._more(addr, did), sure, value))
            elif lead or seen:
                item = lead or seen[0][1]
                text = lead_extract(learned, item, did)
                kind = "lead" if lead or LEAD_WORDS.search(text) else "note"
                key = (kind, item, self._words(addr, did, text), size, did if did in hazard else "")
                shared.setdefault(key, []).append(did)
            elif did in self.elsewhere.get(addr, {}):
                groups["note"].append(row([did], str(size), 'Written up elsewhere: <a href="%s">%s</a>' % self.elsewhere[addr][did], ungraded))
            elif did in hazard:
                groups["note"].append(row([did], str(size), "Meaning not known yet", ungraded))
            else:
                unknown.append((did, size))
        for (kind, item, words, size, _), codes in shared.items():
            groups[kind].append(row(codes, str(size), '%s <a href="#%s">%s</a>' % (
                words, item, "Read the lead" if kind == "lead" else "Read more"), unconfirmed() if kind == "lead" else ungraded))
        return groups, unknown

    def _words(self, addr: str, did: str, text: str) -> str:
        """The extract as HTML. One that only says "as <module>" takes that module's words for the DID, or links to its page."""
        m = re.fullmatch(r"(?:[^:]*: )?[Aa]s (?:on )?([0-9A-F]{4})\b[^.;]*\.?", text)
        other = m.group(1) if m else ""
        if other == addr or other not in self.module_findings:
            return e(text)
        seen = self.mentions.get(other, {}).get(did, [])
        item = self._lead(other, did) or (seen[0][1] if seen else None)
        if item:
            words = lead_extract(self.module_findings[other][2], item, did)
            if not re.match(r"(?:[^:]*: )?[Aa]s (?:on )?[0-9A-F]{4}\b", words):
                return 'On <a href="%s#%s">%s</a>: %s' % (module_page_name(other), item, other, e(words))
        return 'Same as on <a href="%s">%s</a>.' % (module_page_name(other), other)

    def _more(self, addr: str, did: str) -> str:
        """A link to what the module's findings say about a DID that is decoded or named; a lead only when nothing else names it."""
        seen = self.mentions.get(addr, {}).get(did, [])
        return ' <a href="#%s">Read more</a>' % min(seen, key=lambda m: (m[2], m[0]))[1] if seen else ""

    @staticmethod
    def _module_buttons(html_text: str) -> str:
        """A copy button under each module's heading. data-section counts every h2, as COPY_JS counts "## " lines."""
        count = itertools.count()

        def add(m: re.Match[str]) -> str:
            n = next(count)
            addr = re.match(r"[0-9A-F]{4}\b", gate.TAG.sub("", m.group(1)))
            if not addr:
                return m.group(0)
            return '%s\n<p class="copy-row">%s</p>' % (
                m.group(0), copy_button("Copy this module for AI", md="findings.md", head=addr.group(), section=str(n)))
        return re.sub(r"<h2[^>]*>(.*?)</h2>", add, html_text, flags=re.S)

    OPEN_SECTION = "Open questions"
    BULLET = r"(?:[-*+]|\d+\.) +"
    LABEL_RX = re.compile(r"(\s*)" + BULLET + r"(?:\*\*([^*]+)\*\*|__(.+?)__|([A-Za-z][^:*]{0,60}):)")

    @classmethod
    def _whole(cls, lines: list[str], i: int) -> str:
        """The bullet starting at lines[i] on one line, so a label or subject that wraps is read whole."""
        text = lines[i]
        if not re.match(r"\s*" + cls.BULLET, text):
            return text
        for line in lines[i + 1:]:
            if not line.strip() or line.startswith("#") or re.match(r"\s*(?:%s|\|)" % cls.BULLET, line):
                break
            text += " " + line.strip()
        return text

    def _findings_sections(self) -> tuple[list[tuple[str, str, list[str], list[str]]], list[str]]:
        """docs/findings.md, cleaned: per module section (heading, anchor, lead blocks, not-found blocks) as Markdown,
        and the bullets of its own "Open questions" section.

        A block is a bullet at any depth whose label (bold, or plain text before a colon) names a lead or something
        not found, with every line under it: deeper lines, blank lines inside it and continuation lines."""
        src = gate.clean(self.inputs.read_input("docs/findings.md"))
        parts = re.split(r"^## (.+)\n", src, flags=re.M)
        sections: list[tuple[str, str, list[str], list[str]]] = []
        open_qs: list[str] = []
        for head, body in zip(parts[1::2], parts[2::2]):
            head = head.strip()
            lines = body.split("\n")
            if head == self.OPEN_SECTION:
                open_qs = [b for b, _ in self._blocks(lines, lambda label: "top", any_bullet=True)]
                continue
            leads: list[str] = []
            nf: list[str] = []
            for blk, kind in self._blocks(lines, self._kind):
                if kind == "lead":
                    self._no_catalogued_lead(head, blk)
                (nf if kind == "nf" else leads).append(blk)
            sections.append((head, toc_slug(head, "-"), leads, nf))
        if not open_qs:
            raise ValueError("docs/findings.md: no bullets under '## %s' for the Help wanted page" % self.OPEN_SECTION)
        return sections, open_qs

    def _no_catalogued_lead(self, head: str, blk: str) -> None:
        """A lead bullet whose subject names a catalogued signal id is a signal left in a Leads list after it was graded:
        the site would show it as Unconfirmed and on Help wanted. The subject is the text, after any leading label such
        as **Leads (date)**: or Lead:, before the first ': ' outside brackets within the first sentence, as in
        `E3B7` (`some_id`, C): ... on the label's own line or nested. Only an id that opens the subject or opens a bracket
        group in it, or any id in the bold label, counts. Not checked: a bullet whose first sentence has no such colon, mentions
        after it or later inside the subject (leads about, or references to, catalogued signals), and Not found bullets
        nested in the block. An id of the same DID straight after "byte N:" counts although that colon ends the subject. A DID counts when
        it is all the subject says (but for a bracket after it) and a catalogued signal covers its whole reply; a DID
        whose signals cover only bytes or bits of it may still have leads."""
        dids = {str(s["id"]): str(s["did"]).upper() for s in self.signals}
        whole: dict[tuple[str, str], list[str]] = {}
        for s in self.signals:
            if not {"offset", "len", "bits"} & set(s):
                for addr in s["module"].split(","):
                    whole.setdefault((addr.strip().upper(), str(s["did"]).upper()), []).append(str(s["id"]))
        skip_deeper = None
        lines = blk.split("\n")
        for n in range(len(lines)):
            m = re.match(r"(\s*)(?:[-*+]|\d+\.) +(.*)", self._whole(lines, n))
            if not m:
                continue
            indent = len(m.group(1))
            if skip_deeper is not None:
                if indent > skip_deeper:
                    continue
                skip_deeper = None
            text = re.sub(r"^(?:\*\*[^*]+\*\*|__.+?__|[^:`*]{0,60}\bleads?\b[^:`*]{0,40}):\s*", "", m.group(2), flags=re.I)
            if re.match(r"(?:\*\*)?not found\b", text, re.I) or re.match(r"(?:\*\*)?not found\b", m.group(2), re.I):
                skip_deeper = indent
                continue
            depth, subject = 0, None
            for i, ch in enumerate(text):
                depth += ch in "([" and 1 or ch in ")]" and -1 or 0
                if depth > 0:
                    continue
                if text.startswith(": ", i):
                    subject = text[:i]
                    break
                if text.startswith(". ", i) and not re.search(r"\bvs$", text[:i]) or text.startswith("; ", i):
                    break
            # The signal itself is written first, or first inside a bracket: `E3B7` (`some_id`, C) or Health (`some_id`, P).
            # A signal named later inside the subject (bytes 0-1 are `other_id`) is a reference, not the lead's subject.
            label = m.group(2)[:len(m.group(2)) - len(text)]
            heads = re.findall(r"(?:^|[(\[])\s*`([A-Za-z][A-Za-z0-9_]*)`", subject or "")
            heads += re.findall(r"`([A-Za-z][A-Za-z0-9_]*)`", label)
            # "`E3B7` byte 0: `some_id`": the colon ends the subject before the signal is named.
            # Only a signal of that DID: "`2047` bytes 4-5: `hv_soc` moved too" is a lead that mentions another one.
            part = re.match(r"((?:`[^`]*`|[^:.;`])*?)\bbytes? [0-9][0-9-]*:\s*`([A-Za-z][A-Za-z0-9_]*)`", text)
            if part and dids.get(part.group(2)) in {c.split(":")[-1] for c in re.findall(r"`([^`]*)`", part.group(1))}:
                heads.append(part.group(2))
            did = re.fullmatch(r"(?:\*\*)?`(?:([0-9A-F]{4}):)?([0-9A-F]{4})`(?:\s*\([^()]*\))?(?:\*\*)?", subject or "")
            if did:
                heads += whole.get((did.group(1) or head[:4], did.group(2)), [])
            named = sorted(set(heads) & set(dids))
            if named:
                raise ValueError("docs/findings.md, %s: a Leads bullet names catalogued signal %s; move it to a Signals "
                                 "line (AGENTS.md, a grade change touches every record)" % (head, ", ".join(named)))

    @staticmethod
    def _kind(label: str) -> str | None:
        low = label.lower()
        return "nf" if "not found" in low else "lead" if re.search(r"\bleads?\b(?!-)", low) else None

    @classmethod
    def _blocks(cls, lines: list[str], kind_of, any_bullet: bool = False) -> list[tuple[str, str]]:
        """(Markdown block, kind) for each bullet kind_of(label) accepts (with any_bullet, every top-level bullet).
        A nested bullet of another kind inside a block is also listed on its own, so it is counted under its kind."""
        out = []
        i = 0
        while i < len(lines):
            m = cls.LABEL_RX.match(cls._whole(lines, i))
            if any_bullet:
                bullet = re.match(cls.BULLET, lines[i])
                kind = "top" if bullet else None
                indent = ""
            else:
                kind = kind_of(m.group(2) or m.group(3) or m.group(4)) if m else None
                indent = m.group(1) if m else ""
            if kind is None:
                i += 1
                continue
            depth = len(indent.expandtabs(4))
            j = i + 1
            while j < len(lines):
                line = lines[j]
                if line.startswith("#"):
                    break
                if not line.strip():
                    nxt = next((x for x in lines[j + 1:] if x.strip()), "").expandtabs(4)
                    if len(nxt) - len(nxt.lstrip()) <= depth:
                        break
                    j += 1
                    continue
                ind = len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())
                if ind <= depth and re.match(r"\s*" + cls.BULLET, line):
                    break
                j += 1
            block = []
            for x in lines[i:j]:
                x = x.expandtabs(4)
                block.append(x[min(depth, len(x) - len(x.lstrip())):] if x.strip() else "")
            out.append(("\n".join(block).rstrip(), kind))
            if not any_bullet:  # another kind nested inside (a Not found under a Leads list): list it under its kind too
                out.extend(b for b in cls._blocks(lines[i + 1:j], kind_of) if b[1] != kind)
            i = j
        return out

    def _checks(self) -> list[dict]:
        return crosscheck.load_checks(self.inputs.input_path("catalogue/checks.yaml"), {s["id"] for s in self.signals})

    def help_page(self) -> None:
        def md(text: str) -> str:
            return self._github_links(markdown.markdown(text, extensions=["sane_lists"], tab_length=LIST_INDENT), "docs")

        decoded: dict[str, set[str]] = {a: set() for a in self.modules}
        for sig in self.signals:
            if sig.get("other_car"):
                continue  # read only on another car: not a decoded DID of this car's scans
            for addr in {a.strip().upper() for a in sig["module"].split(",")}:
                decoded[addr].add(str(sig["did"]).upper())
        rows = []
        for addr, m in sorted(self.modules.items(),
                              key=lambda kv: -max(self.coverage.get(kv[0], {}).get("answering", 0) - len(decoded[kv[0]]), 0)):
            cov = self.coverage.get(addr, {"tried": 0, "answering": 0, "refused": 0})
            left = max(cov["answering"] - len(decoded[addr]), 0)
            # One cell per line: the output scan's joined-text view would read adjacent numbers as one.
            rows.append('<tr><td data-label="Module"><code>%s</code> <span class="mut">%s</span></td>'
                        '\n<td data-label="Answering">%d</td>\n<td data-label="With a signal">%d</td>'
                        '\n<td data-label="Not decoded">%d</td></tr>' % (
                            e(addr), t(m.get("label", "")) if m.get("label") not in (None, "", "?") else "no label",
                            cov["answering"], min(len(decoded[addr]), cov["answering"]), left))
        unid = ['<li><code>%s</code> %s: %s%s</li>' % (
                    e(addr), t(m["label"]) if m.get("label") not in (None, "", "?") else "", "label only, from related cars" if m.get("status") == "unverified"
                    else "no label anywhere", (" (%s)" % t(m["role"])) if m.get("role") not in (None, "", "?") else "")
                for addr, m in self.modules.items() if m.get("status") in ("unverified", "unknown")]
        prov = ['<tr><td data-label="Signal">%s</td><td data-label="Module"><code>%s</code></td>'
                '<td data-label="DID"><code>%s</code></td></tr>' % (
                    t(self.signal_name(s)), e(", ".join(a.strip().upper() for a in s["module"].split(","))), e(str(s["did"]).upper()))
                for s in sorted(self.signals, key=lambda s: (s["module"], s["did"], s["id"])) if s["confidence"] == "P"]
        # A check whose signal is Confirmed only repeats it on new data: not an open question.
        confirmed = {s["id"] for s in self.signals} - {s["id"] for s in self.signals if s["confidence"] != "C"}
        checks = ['<li>%s <span class="mut">(queued %s)</span></li>' % (t(c["hypothesis"]), t(c["opened"]))
                  for c in self._checks() if c["signal"] not in confirmed]
        leads_html, nf_html, n_leads, n_nf = [], [], 0, 0
        sections, open_qs = self._findings_sections()
        for head, anchor, leads, nf in sections:
            link = '<a href="findings.html#%s">%s</a>' % (e(anchor), t(head))
            if leads:
                n_leads += len(leads)
                leads_html.append('<details class="card"><summary>%s: %d</summary>%s</details>' % (
                    link, len(leads), "".join(md(b) for b in leads)))
            if nf:
                n_nf += len(nf)
                nf_html.append('<h3>%s</h3>%s' % (link, "".join(md(b) for b in nf)))
        if not n_leads or not n_nf:  # the page promises both; a findings format change must not empty them silently
            raise ValueError("docs/findings.md: no '**Leads**' or '**Not found**' items found for the Help wanted page")
        body = """
<p>What this project has not worked out yet, gathered in one place for anyone who wants to help. You do not
need to connect anything to help with most of it: comparing a finding with your own car, or knowing what a part
or module is, is useful on its own. See <a href="contribute.html">Contribute</a> for how to send what you find.</p>
<h2>How you can help</h2>
<ul>
<li><b>Repeat a test on your car.</b> A Provisional signal or a lead below needs the same change seen again,
both ways. If you can do the action and watch the same data item on your car, tell us what you saw and which
market and software your car has. The catalogue is shared: your marked test counts towards the grade, credited
and labelled as from your car.</li>
<li><b>Identify a module.</b> Manufacturer documents (technical bulletins, manuals, certification pages) that
name a part or module are welcome, with a link.</li>
<li><b>Find something we could not.</b> The "Looked for, not found" list is features we searched for and did not
find. If your scan or test turns one up, say how.</li>
<li><b>Scan your car.</b> Scans from other cars show which data items differ by market or software
(<a href="contribute.html">how to scan and what to send</a>).</li>
</ul>
<h2>Data items not decoded yet</h2>
<p>%(answering)d data items answer on this car; %(decoded)d of them carry a decoded signal. Per module, most
undecoded first. The full list of what answers is in <a href="%(src)sdocs/did-map.csv">docs/did-map.csv</a>
(addresses and lengths, no values). %(scan)s</p>
<div class="table"><table class="cards"><thead><tr><th>Module</th><th>Answering</th><th>With a signal</th>
<th>Not decoded</th></tr></thead><tbody>
%(rows)s
</tbody></table></div>
<h2>Modules not identified</h2>
<p>%(n_unid)d of %(modules)d modules are not confirmed on this car: the name is a guess from related cars, or
there is none.</p>
<ul>%(unid)s</ul>
<h2>Provisional signals: one more test away</h2>
<p>%(n_prov)d signals are %(p)s: seen once, or the meaning fits but has not been repeated both ways.</p>
<div class="table"><table class="cards"><thead><tr><th>Signal</th><th>Module</th><th>DID</th></tr></thead><tbody>
%(prov)s
</tbody></table></div>
<h2>Leads</h2>
<p>%(n_leads)d groups of leads, %(u)s: something moved once or at a plausible time. Grouped by module, from the
<a href="findings.html">Findings</a> page. Smaller leads mentioned inside other findings are only on that page.</p>
%(leads)s
<h2>Open questions</h2>
<p>The features we set out to find and where each one stands, from the
<a href="findings.html#%(open_anchor)s">Findings</a> page. Some are found; the rest are still open.</p>
%(open_qs)s
<h3>Waiting for more recorded data</h3>
<p>Pairwise checks: one data item against another, tested on every new recording.</p>
<ul>%(checks)s</ul>
<h2>Looked for, not found</h2>
<p>%(n_nf)d searches that found nothing on this car.</p>
%(nf)s
""" % {"answering": sum(c["answering"] for c in self.coverage.values()),
       "decoded": sum(min(len(decoded[a]), c["answering"]) for a, c in self.coverage.items()), "src": SOURCE_URL, "rows": "\n".join(rows), "scan": self.scan_state(),
       "n_unid": len(unid), "modules": len(self.modules), "unid": "".join(unid), "n_prov": len(prov), "p": badge("P"),
       "prov": "\n".join(prov), "n_leads": n_leads, "u": unconfirmed(), "leads": "\n".join(leads_html),
       "checks": "".join(checks), "open_anchor": e(toc_slug(self.OPEN_SECTION, "-")),
       "open_qs": "".join(md(b) for b in open_qs), "n_nf": n_nf, "nf": "\n".join(nf_html)}
        self.write("help.html", "Help wanted", body,
                   ["docs/findings.md", "catalogue/signals.yaml", "catalogue/modules.yaml", "catalogue/checks.yaml",
                    "docs/coverage.csv"])

    def contribute_page(self) -> None:
        body = """
<p>You can help without connecting anything. The <a href="help.html">Help wanted</a> page lists what is still
open: data items nobody has decoded, modules not identified, leads and questions. If you do want to scan your own car, be honest with yourself
about the prerequisites below; the guide assumes them. If an AI is helping you, start from the prompts on
<a href="ai.html">Use with AI</a>.</p>
<h2>Without a scan</h2>
<ul>
<li><b>Compare with your car.</b> If a finding does not match what your car does, or your car has a feature
this one lacks, <a href="%(repo)s/issues/new?template=observation.yml">open an observation issue</a>. Say which
market your car is from and which software version it runs.</li>
<li><b>Report a mistake.</b> Wrong wording, a wrong label or a broken link:
<a href="%(repo)s/issues/new?template=correction.yml">open a correction issue</a>.</li>
</ul>
<h2>With a scan: what you need</h2>
<ul>
<li>A computer running <b>Linux</b>. The car-facing commands need Docker's host networking, which works on Linux.
On a Mac or Windows PC, Docker cannot reach the adaptor; only the offline commands work there.</li>
<li><b>Docker</b> installed and working for your user, and <b>git</b>.</li>
<li>Being comfortable in a <b>terminal</b>: typing commands, reading their output, stopping a command with Ctrl-C.</li>
<li>An OBD-to-Ethernet adaptor that supports DoIP, plugged into the car's OBD port and your computer.</li>
<li>The car parked, with a healthy 12 V battery. About an hour.</li>
</ul>
<p>The commands on this page only send read requests, and the tool refuses the reads on the <a href="hazards.html">Hazards</a> page.
Read-only is still not risk-free: you use it at your own risk.</p>
<h2>Steps</h2>
<ol class="steps">
<li><b>Read the <a href="hazards.html">Hazards</a> page</b>, including what to do if a module stops answering.</li>
<li><b>Get the code.</b><pre>git clone %(repo)s.git
cd polestar4-doip</pre></li>
<li><b>Run the offline tests.</b> No car needed.<pre>./p4 test</pre>
Expected: the first run builds a Docker image, then a summary line ending in <code>passed</code> (some
tests may be reported as skipped).
<br><span class="stop">Stop if</span> any test fails: open an issue with the output instead of going on.</li>
<li><b>Connect.</b> Plug the adaptor into the car and the computer, wake the car (open a door) and leave it in P.
Give the adaptor's network interface a link-local address (169.254.x.x; in NetworkManager, the IPv4 method
"Link-Local Only"). Then:<pre>./p4 doctor</pre>
Expected: one line per check, each starting <code>OK</code>, including the gateway.
<br><span class="stop">Stop if</span> the gateway check fails. Check the cable and the address; do not loop retries.</li>
<li><b>List the modules.</b><pre>./p4 discover</pre>
Expected: <code>answering: N</code> followed by one line per module address. This car has %(modules)d. A line
marked <code>not in catalogue/modules.yaml</code> is a module we have never seen: worth reporting.
<br><span class="stop">Stop if</span> it prints a warning about gateway refusals, or modules disappear between runs.</li>
<li><b>Scan one module.</b> Start with one that is well known, for example the climate module:
<pre>./p4 scan 1A11</pre>
Expected: progress for a few minutes, then a list of the data identifiers that answered.
<br><span class="stop">Stop if</span> a module stops answering, a warning lamp appears or the car goes to sleep.
Follow the recovery steps on the Hazards page and do not repeat the read.</li>
<li><b>Prepare what to send.</b> Share which identifiers answered and their lengths, never their values:
<pre>./p4 export --format csv --no-data | cut -d, -f1-4 &gt; my-scan.csv</pre>
That keeps four columns: module, DID, status and length. Open the file and check it before you share it.</li>
<li><b>Send it.</b> <a href="%(repo)s/issues/new?template=scan-results.yml">Open a scan results issue</a> and attach
<code>my-scan.csv</code> and the <code>./p4 discover</code> output, with your market and software version.</li>
</ol>
<div class="warn"><h2>Never share</h2>
<p>The <code>runs/</code> folder, packet captures, the output of <code>scan</code>, <code>read</code>, <code>identify</code>,
<code>whois</code> or <code>strings</code>, or any value you have not checked. They can hold your car's VIN, serial numbers, SIM and
modem numbers, and its GPS position. If in doubt, leave it out and ask in the issue first.
<a href="%(repo)s/blob/main/docs/private-data.md">Private data</a> lists the identifiers that are kept private and what is not
hidden yet.</p></div>
<p>Pull requests are welcome too. Read the repository's README and CHANGELOG first; every change runs the tests
and the privacy check.</p>
""" % {"repo": REPO_URL, "modules": len(self.modules)}
        self.write("contribute.html", "Contribute", body, ["README.md", ".github/ISSUE_TEMPLATE/scan-results.yml"])

    GLOSSARY = (
        ("OBD port", "The diagnostic socket under the dashboard. Workshops plug in here."),
        ("DoIP", "Diagnostics over Internet Protocol (ISO 13400): car diagnostics carried over Ethernet instead of "
                 "the older CAN-only cables. The Polestar 4 uses it through the OBD port."),
        ("Adaptor", "The cable or box that turns the OBD port into an Ethernet connection your computer can use."),
        ("Gateway", "The module that receives every diagnostic request and passes it on. On this car it is at "
                    "address 1001."),
        ("Module (ECU)", "One of the car's computers: battery, doors, headlamps and so on. Each has a four-digit "
                         "hexadecimal address, such as 1635 for the high-voltage battery."),
        ("UDS", "Unified Diagnostic Services (ISO 14229), the request language the modules speak."),
        ("DID", "Data identifier: a numbered item a module can report, such as 4801. ReadDataByIdentifier (service "
                "0x22) is the only kind of request used to read them here."),
        ("Signal", "The meaning decoded from some or all of a DID's bytes, such as state of charge in percent."),
        ("Hexadecimal", "Base-16 numbers using 0-9 and A-F. Addresses and DIDs are written this way."),
        ("Broadcast (functional address)", "Address 1FFF, which reaches every module at once. A hazardous read "
                                           "sent this way reaches the module it upsets too."),
        ("Scan", "Asking a module for a range of DIDs to see which ones answer."),
        ("Watch", "Asking for known DIDs again and again to see which values change."),
        ("Paced scan", "A careful scan: one read at a time, checking the module still answers after each."),
        ("Confirmed", "The same change seen at least twice, in both directions, with the action written down "
                      "(C in the catalogue)."),
        ("Provisional", "Anything less than Confirmed: seen once, or plausible (P in the catalogue)."),
        ("Unconfirmed (lead)", "An observation that is not in the catalogue yet: something moved once or at a "
                               "plausible time."),
        ("Never read (block)", "A read the tool always refuses, because it knocked a module off the network."),
        ("Caution", "A read the tool refuses unless you ask for it on purpose."),
        ("DTC", "Diagnostic trouble code: a fault a module has stored."),
        ("Link-local address", "An address in 169.254.x.x that a computer can use on a direct cable with no router; "
                               "the car's gateway uses one."),
        ("Masked", "Hidden on purpose. Values that identify a car (VIN, serial numbers) are never stored or shown."),
    )

    def glossary_page(self) -> None:
        items = "".join("<dt>%s</dt><dd>%s</dd>" % (e(term), e(text)) for term, text in self.GLOSSARY)
        self.write("glossary.html", "Glossary", "<p>Terms used on this site, in plain English.</p><dl>%s</dl>" % items,
                   ["tool/p4doip/site/build.py"])

    def ai_page(self) -> None:
        reads = {"site": SITE_URL, "repo": REPO_URL, "blocked": self.blocked_reads(), "blocked_list": self.blocked_reads(", ")}
        # Fixed texts, agreed in docs/site-ai-design.md: change them there first.
        ask = ("Read %(site)sllms.txt and the pages that fit my question. If you can't open them, ask me to paste them. "
               "Answer in plain English, name the page, and say whether each fact is Confirmed, Provisional or Unconfirmed. "
               "My car may differ. Never suggest reading %(blocked)s. Don't ask for my VIN, serial numbers or location. "
               "My question:") % reads
        scan = ("Read %(site)shazards.md, then guide me through %(site)scontribute.md one step at a time. I run every car "
                "command myself, parked, using only `./p4`. Never suggest %(blocked_list)s, `--allow-caution` or `--paced` "
                "(both allow risky reads). If a module goes silent or a warning appears, stop and follow the recovery steps. "
                "Don't open `runs/`, or ask me to paste scan values or the output of `identify`, `whois` or `strings`; they "
                "can hold my VIN or location. I'll read the software version off the car's screen.") % reads
        fix = ("Help me contribute to %(repo)s. I'm not the project's maintainer. Work offline and never contact a car. Ask "
               "me what I want to fix, then show me your plan first. Don't add signal names or meanings from other tools or "
               "websites. Never weaken the hazard checks. Keep VINs, serial numbers, locations and `runs/` out of files, "
               "searches and commits. Use a branch in my fork, run `./p4 test` and `scripts/prepublish-check.sh`, and ask "
               "before opening a pull request.") % reads

        def prompt(key: str, text: str) -> str:
            return '<pre class="prompt" id="%s">%s</pre>\n<p class="copy-row">%s</p>' % (
                key, e(text), copy_button("Copy prompt", text=key))
        body = """
<p>Three ways to use an AI chat or coding agent with this project, each with a prompt to start from. An AI can be
wrong about your car: check what it says against the page it names.</p>
<h2>Ask a question</h2>
<p>You need an AI chat that can open web pages, and no equipment. If yours cannot, open the page here, press
<b>Copy page for AI</b> and paste it into the chat.</p>
%s
<h2>Scan my car</h2>
<p>You need a computer running Linux, Docker and an OBD-to-Ethernet adaptor; the full list is on
<a href="contribute.html">Contribute</a>. Read <a href="hazards.html">Hazards</a> yourself first.</p>
%s
<h2>Fix the tool or docs</h2>
<p>You need Docker and a coding agent that can work in a copy of the repository, and no car. The repository's
<a href="%sAGENTS.md">AGENTS.md</a> holds the rules for the agent.</p>
%s
""" % (prompt("ask", ask), prompt("scan", scan), SOURCE_URL, prompt("fix", fix))
        self.write("ai.html", "Use with AI", body, ["catalogue/hazards.yaml", "tool/p4doip/site/build.py"])

    def llms_txt(self) -> None:
        titles = dict(NAV)
        main = [n for n in self.pages if n not in self.module_titles]
        missing = [n for n in main if n not in PAGE_NOTES or n not in titles]
        if missing:
            raise ValueError("no PAGE_NOTES description or menu entry for %s" % ", ".join(missing))
        lines = ["# Polestar 4 DoIP", "",
                 "> What one UK Polestar 4 (software %s) reports through its diagnostic port, decoded by its owner. Unofficial; "
                 "other cars may differ." % self.release, "",
                 "Never read %s, directly, by broadcast or in a range; other reads need care, see %shazards.md. Facts are "
                 "marked Confirmed, Provisional or Unconfirmed (a lead only). Do not paste VINs, serial numbers or locations "
                 "into an AI chat." % (self.blocked_reads(), SITE_URL), "", "## Pages", ""]
        lines += ["- [%s](%s%s): %s" % (titles[n], SITE_URL, md_name(n), PAGE_NOTES[n]) for n in main]
        lines += ["", "## Modules", ""]
        lines += ["- [%s](%s%s): what is known about it, its signals and reads to avoid" % (title, SITE_URL, md_name(n))
                  for n, title in self.module_titles.items()]
        lines += ["", "## Raw data", ""]
        lines += ["- [%s](%s%s): %s" % (p, RAW_URL, p, note) for p, note in RAW_DATA]
        with open(os.path.join(self.out, "llms.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def build(self) -> list[str]:
        self.index()
        self.modules_page()
        self.hazards_page()
        self.signals_page()
        self.findings_page()
        self.networks_page()
        self.help_page()
        self.contribute_page()
        self.glossary_page()
        self.ai_page()
        self.module_pages()  # after findings_page, which keeps each module's section
        self.llms_txt()
        with open(os.path.join(self.out, ".nojekyll"), "w") as f:
            f.write("")
        return self.pages


def build(inputs: Inputs, out_dir: str, commit: str = "") -> list[str]:
    """Render every page into a fresh out_dir. Returns the page names.

    An existing out_dir is replaced only if it is empty or holds an earlier build (its .nojekyll marker), and
    never if it is the repository or one of its parents, so a mistyped --out cannot delete anything else.
    """
    out = os.path.realpath(out_dir)
    if os.path.commonpath([out, inputs.root]) == out:
        raise ValueError("%s contains the repository; choose another output directory" % out_dir)
    if os.path.isdir(out) and os.listdir(out):
        if not os.path.exists(os.path.join(out, ".nojekyll")):
            raise ValueError("%s is not empty and is not an earlier site build; refusing to replace it" % out_dir)
        shutil.rmtree(out)
    os.makedirs(out, exist_ok=True)
    return Site(inputs, out_dir, commit).build()
