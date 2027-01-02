#!/usr/bin/env python3
"""The writing rules of AGENTS.md that a script can check, on what a push would publish (the git index).

Run by scripts/prepublish-check.sh (also in CI, before any package is installed: standard library only).
Exit 0 = clean, 1 = a rule is broken (each line says where and what to do), 2 = the check could not run.

  wording    no "not checked yet" or waiting for "a second day" in catalogue/, docs/ and DISCOVERIES.md
  dates      no short date alone after a word such as "on" or "the" ("on 12-07") there: the site reduces only full
             dates. One straight after a full date is the site build's to find
  grade      a signal added, regraded, moved to another DID or module, or removed since the last release has its
             bullet in the unreleased DISCOVERIES.md entry, under the right heading, and is not still a lead there
  findings   a grade written in brackets after signal ids in docs/ is the catalogue's
  answered   the "Open questions" section of docs/findings.md holds only what is open: no item says found, Confirmed or C
             (a C reading named only as a reference fails too: leave its grade out there)
  hazard     a hazard added, changed or removed since the last release is named in the unreleased entry
  network    a network added, changed or removed in catalogue/networks.yaml since the last release, or a change in its two groups of modules
             without a network, is in the unreleased entry; docs/findings.md has the two groups and each network that several modules share;
             both write it as the code (or "No network", "No list") with exactly its modules: U0037 (`1A01`, `1A12`)
  layout     the unreleased entry: its heading; module headings with the catalogue's addresses and labels, in order; signals
             in DID order, opening with their code, under a heading of their module; "Rest of the reply"; no codes in the
             opening paragraph or as MODULE:DID in evidence; no word on how a test was prompted
  lead       catalogue/checks.yaml does not call a catalogued reading a lead
  ask        a signal this push grades C is not still asked for in NEXT.md (only where that file exists)
  pages      the Pages workflow keeps its jobs, their permissions and its pins; the requirements files are pinned
"""
import os
import re
import subprocess
import sys

HEX = r"[0-9A-F]{4}"
SIGNALS, HAZARDS, MODULES = "catalogue/signals.yaml", "catalogue/hazards.yaml", "catalogue/modules.yaml"
NETWORKS = "catalogue/networks.yaml"
CHECKS, LOG, PAGES = "catalogue/checks.yaml", "DISCOVERIES.md", ".github/workflows/pages.yml"
DID_MAP = "docs/did-map.csv"
FINDINGS = "docs/findings.md"
PINNED = ("tool/requirements.txt", "tool/requirements-dev.txt")
NEEDED = (SIGNALS, HAZARDS, MODULES, NETWORKS, CHECKS, LOG, PAGES, DID_MAP, FINDINGS, *PINNED)


class CannotRun(Exception):
    pass


def git(*args, ok=(0,)):
    p = subprocess.run(("git",) + args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode not in ok:
        raise CannotRun("git %s failed: %s" % (" ".join(args), p.stderr.strip()))
    return p.stdout


def show(ref, path):
    """The file at a commit, or in the index for ref ''."""
    return git("show", "%s:%s" % (ref, path))


# -- small parsers for the one-entry-per-item files (a test compares them with PyYAML) ----------------------

def _items(text):
    """Each top-level '- {...}' or '- key: ...' item as one string, without comment lines."""
    item = None
    for line in text.splitlines():
        if line.startswith("- "):
            if item is not None:
                yield item
            item = line
        elif item is not None and line.startswith(" "):
            item += "\n" + line
        elif item is not None:
            yield item
            item = None
    if item is not None:
        yield item


def _key(item, key):
    m = re.search(r'(?:[{,]|^|\n)[-\s{]*%s: *(?:"([^"]*)"|([^,}\n#]*))' % key, item)
    return (m[1] if m[1] is not None else m[2]).strip() if m else None


def signals(text):
    out = {}
    for item in _items(text):
        sid, mods, did, grade = (_key(item, k) for k in ("id", "module", "did", "confidence"))
        if not (sid and mods and did and grade in ("C", "P")):
            raise CannotRun("%s: cannot read the entry %r" % (SIGNALS, item[:80]))
        plain = re.sub(r"(?<!^- )\{[^{}]*\}", "", re.sub(r'"[^"]*"', '""', item))  # without texts and nested maps (repeat has its own len)
        off, length = _key(plain, "offset"), _key(plain, "len")
        first = int(off or 0)
        part = (first, first + int(length) - 1 if length else 9999) if off or length else None
        out[sid] = {"modules": mods.replace(" ", "").split(","), "did": did, "grade": grade, "bytes": part, "name": _key(item, "name")}
    return out


def labels(text):
    out = {}
    for item in _items(text):
        addr = _key(item, "addr")
        if addr:
            out[addr] = _key(item, "label") or ""
    return out


def hazards(text):
    """{(module, did): action}"""
    out = {}
    for item in _items(text):
        mod, did, action = (_key(item, k) for k in ("module", "did", "action"))
        if not (mod and did and action):
            raise CannotRun("%s: cannot read the entry %r" % (HAZARDS, item[:80]))
        out[mod, did] = action
    return out


def lengths(text):
    """{(module, did): bytes in the reply} from docs/did-map.csv"""
    rows = [r.split(",") for r in text.splitlines()[1:]]
    return {(r[0], r[1]): int(r[3]) for r in rows if len(r) > 3 and r[3].isdigit()}


# -- DISCOVERIES.md -----------------------------------------------------------------------------------------

def entries(text):
    """(version, first line number, lines) of each '## ' entry, newest first."""
    out, fenced = [], False
    for n, line in enumerate(text.splitlines(), 1):
        fenced = (fenced or line.startswith("<!--")) and "-->" not in line
        if line.startswith("## ") and not fenced:
            out.append((line[3:].split(" - ")[0].strip(), n, [line]))
        elif out:
            out[-1][2].append(line)
    return out


def open_entries(text, tag):
    """The entries above the last release's: what the next release will publish."""
    found = entries(text)
    if tag is None:
        return found[:1]
    versions = [v for v, _, _ in found]
    if tag not in versions:
        raise CannotRun("%s has no entry for the released version %s" % (LOG, tag))
    return found[:versions.index(tag)]


BOLD = re.compile(r"\*\*(.+?)\*\*")


def bullets(entry):
    """Each top-level bullet with its section (the bold line above), its module heading and its sub-bullets."""
    out, section, heading, current = [], "", "", None
    for n, line in enumerate(entry[2], entry[1]):
        if line.startswith("- "):
            current = {"line": n, "text": line, "section": section, "heading": heading, "subs": []}
            out.append(current)
        elif line.startswith((" ", "\t")) and current:
            if line.lstrip().startswith("- "):
                current["subs"].append((n, line.strip()))
            elif current["subs"]:          # a wrapped sub-bullet
                current["subs"][-1] = (current["subs"][-1][0], current["subs"][-1][1] + " " + line.strip())
            else:
                current["text"] += " " + line.strip()
        elif line.strip():
            current = None
            if BOLD.match(line):
                section, heading = BOLD.match(line)[1], ""
            elif line.startswith("#### "):
                heading = line[5:]
    return out


def subject(b):
    """The part of a bullet that says what it is about: up to the first ': ' that is outside code and brackets."""
    text = re.sub(r"`[^`]*`|\([^()]*\)", lambda m: m[0].replace(":", "\0"), b["text"][2:])
    return re.split(r":(?:\s|$)", text, maxsplit=1)[0].replace("\0", ":")


def named(b, sig, shared=False):
    """Whether this bullet is about the signal: its DID, on one of its modules, and an overlapping part of the reply.
    shared: other signals sit in the same reply, so the bullet has to speak of its bytes ("one byte each" will do)."""
    text, under = subject(b), set(re.match(r"(?:%s(?:, )?)*" % HEX, b["heading"])[0].split(", ")) - {""}
    for m in re.finditer(r"`(?:(%s):)?(%s)`([^`]*)" % (HEX, HEX), text):
        elsewhere = m[1] and m[1] not in sig["modules"] and not any("`%s`" % a in b["text"] for a in sig["modules"])   # "... and the same on `1637`"
        if m[2] != sig["did"] or elsewhere:
            continue
        if not m[1] and under and not under & set(sig["modules"]):
            continue
        ranges = byte_ranges(m[3])
        if sig["bytes"] is None or not ranges:
            if sig["bytes"] is None or not shared or re.search(r"\b(?:bytes?|bits?)\b", b["text"]):
                return True
        elif any(a <= sig["bytes"][1] and z >= sig["bytes"][0] for a, z in ranges):
            return True
    return False


def says_more(b):
    """Whether the subject sets a condition after its code: a lead about another side of the reading ("`1601:413A` while driving: ...")."""
    return bool(re.search(r"`(?: bytes? [\d, and-]+| bits? \S+)? (?:with|without|while|when|during|after|before)\b", subject(b)))


def byte_ranges(text):
    m = re.match(r"\s*bytes? ((?:\d+|, ?| ?and ?| to |-)+)", text)
    if not m:
        return []
    return [(int(a), int(b or a)) for a, b in re.findall(r"(\d+)(?:(?:-| to )(\d+))?", m[1])]


def kind(section):
    s = section.lower()
    if "unconfirmed" in s:
        return "lead"
    if "correction" in s:
        return "correction"
    if "lead" in s:
        return "lead"
    return "P" if "provisional" in s else "C" if "confirmed" in s else ""


# -- the rules ---------------------------------------------------------------------------------------------

WAITING = re.compile(
    r"\bnot (?:been )?(?:checked|compared|counted) (?:yet|so far)\b|\b(?:not|never) yet (?:been )?(?:checked|compared|counted)\b"
    r"|\bnot (?:been )?(?:checked|compared|counted) (?:[\w'.-]+ ){1,5}yet\b|\b(?:yet|still) to be (?:checked|compared|counted)\b"
    r"|\b(?:needs?|wait(?:s|ing)? for|until|wants?|pending) (?:a (?:second|further|different)|another|one more) (?:drive |test )?day\b"
    r"|\b(?:until|unless|needs?|repeat(?:ed)?|confirm(?:ed)?|to be|would)\b[^.;:]{0,40}\b(?:a second|another) (?:drive |test )?day\b|(?<!\bon )\ba second day\b", re.I)
UNITS = (r"°|%|[munkM]?(?:A|V|W|Ah|Wh|Hz|Ω|m|s|g|J|Pa|bar)\b|(?:K|rpm|mm|cm|kg|Nm|km/h|mph|miles?|seconds?|min|minutes|h|hours|days|counts?|bytes?|bits?|times"
         r"|degrees|steps|passes|reads|readings|stops|starts|pairs|snapshots|modules|signals|DIDs|to \d+(?![-\d]*-))\b")
SHORT_DATE = re.compile(r"\b(?i:on|since|the|until|till|after|before|from|of) ((?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01]))"
                        r"(?![-\w]|[.:/]\d)(?! ?(?:" + UNITS + "))")


def numbered(files, regex):
    for path, text in sorted(files.items()):
        for n, line in enumerate(text.splitlines(), 1):
            for m in regex.finditer(line):
                yield path, n, m


def check_wording(files):
    return ["%s:%d: wording: %r: answer it from runs/ or name the step that is missing" % (p, n, m[0])
            for p, n, m in numbered(files, WAITING)]


def check_dates(files):
    return ["%s:%d: dates: %r: write the date in full (YYYY-MM-DD)" % (p, n, m[1]) for p, n, m in numbered(files, SHORT_DATE)]


def check_grades(new, old, opened):
    out, found = [], [b for e in opened for b in bullets(e)]
    where = [(m, s["did"]) for s in new.values() for m in s["modules"]]
    shared = {k for k in where if where.count(k) > 1}
    is_shared = {sid: any((m, s["did"]) in shared for m in s["modules"]) for sid, s in new.items()}
    renamed = {}                # the same reading and name under a new id is no change
    for sid, sig in new.items():
        same = [k for k, was in old.items() if k not in new and k not in renamed.values() and was == sig]
        if sid not in old and same:
            renamed[sid] = same[0]
    for sid, sig in new.items():
        was = old.get(renamed.get(sid, sid))
        if was and was["grade"] == sig["grade"] and was["did"] == sig["did"] and set(sig["modules"]) <= set(was["modules"]):
            gone = [m for m in was["modules"] if (m, sig["did"]) not in where]
            out += ["%s: grade: %s is no longer on %s:%s: the unreleased entry does not say so" % (LOG, sid, m, sig["did"])
                    for m in gone if not any(named(b, {**sig, "modules": [m]}) for b in found)]
            continue
        added = [m for m in sig["modules"] if was and m not in was["modules"]]
        if added and was["grade"] == sig["grade"] and was["did"] == sig["did"]:
            sig = {**sig, "modules": added}         # wider than before: the bullet has to name a new module
        what = "%s (%s:%s) is %s, %s at the last release" % (
            sid, sig["modules"][0], sig["did"], sig["grade"], "not in the catalogue" if not was else
            was["grade"] if was["grade"] != sig["grade"] else "on %s:%s" % (",".join(was["modules"]), was["did"]))
        mine = [b for b in found if named(b, sig, is_shared[sid])]
        want = {sig["grade"], "correction"}
        if not any(kind(b["section"]) in want for b in mine):
            out.append("%s: grade: %s: it needs its own bullet under a %s heading (or Corrections) of the unreleased entry"
                       % (LOG, what, "Confirmed" if sig["grade"] == "C" else "Provisional"))
        out += ["%s:%d: grade: %s: this bullet still has it under %s" % (LOG, b["line"], what, b["section"])
                for b in mine if (kind(b["section"]) == "lead" and not says_more(b)) or (sig["grade"] == "C" and kind(b["section"]) == "P")]
    for b in found:
        about = [sid for sid, sig in new.items() if kind(b["section"]) == "C" and named(b, sig, is_shared[sid])]
        if about and all(new[sid]["grade"] == "P" for sid in about):
            out.append("%s:%d: grade: under %s, but %s is P in the catalogue" % (LOG, b["line"], b["section"], ", ".join(about)))
    for sid, sig in old.items():
        if sid not in new and sid not in renamed.values() and not any(
                named(b, sig) or re.search(r"\b(?:%s):%s\b" % ("|".join(sig["modules"]), sig["did"]), b["text"]) for b in found):
            out.append("%s: grade: %s (%s:%s) has left the catalogue: the unreleased entry does not say so"
                       % (LOG, sid, sig["modules"][0], sig["did"]))
    return out


GRADE = re.compile(r"(?:^|[,;:] ?|\(|\b(then|now) )([CP])(?=$|[ ,;.:)])(?:,? (?:since |on |from )?(?:the )?(\d{4}-\d\d-\d\d))?")


def written_grade(text):
    """The grade a bracket like (`4801`, P 2026-12-22, C since 2026-12-25) gives now: after "now" or "then", the last dated one, or the first."""
    grades = GRADE.findall(text)
    for pick in ([g for word, g, _ in grades if word], [g for _, g, day in grades if day]):
        if pick:
            return pick[-1]
    return grades[0][1] if grades else None


def check_findings(files, sigs):
    out = []
    for path, n, m in numbered(files, re.compile(r"((?:`\w+`(?:, | and |/))*`\w+`) \(((?:[^()]|\([^()]*\))*)\)")):
        written = {}
        for sid in re.findall(r"\w+", m[1]):
            own = re.search(r"`%s` ([CP])\b" % sid, m[2])            # a list's bracket may give one of them a grade of its own
            written[sid] = own[1] if own else written_grade(m[2])
        inside = re.match(r"`(\w+)`(.*)", m[2], re.S)               # the other way round: `E37A` (`displayed_soc_fine`, C)
        if inside:
            written[inside[1]] = written_grade(inside[2])
        out += ["%s:%d: findings: `%s` is written as %s, the catalogue has %s" % (path, n, sid, grade, sigs[sid]["grade"])
                for sid, grade in written.items() if sid in sigs and grade and grade != sigs[sid]["grade"]]
    return out


NOT_FOUND = re.compile(r"\b(?:not|no|none|nothing|never|cannot|to be)\b(?:(?!\bbut\b)(?:[^.;:,()]|(?<=\w)[,:](?=\w))){0,60}\b(?:found|confirmed)\b"
                       r"|\bfound (?:nothing|no|none)\b", re.I)
ANSWERED = re.compile(r"\b(?i:found|confirmed)\b|(?:[(,;:]|\b(?:is|now|graded)) ?C(?=[ ,;:.)]|$)")


def check_answered(text):
    """An answer noted beside an open question leaves the question listed: it goes to its module's section instead."""
    out, inside = [], False
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            inside = line[3:].strip() == "Open questions"
        m = ANSWERED.search(NOT_FOUND.sub("", line)) if inside else None
        if m:
            out.append("%s:%d: answered: %r under Open questions: take the answered item out, its result goes in the module's section (%s)"
                       % (FINDINGS, n, m[0].strip("(,; "), line.strip()[:60]))
    return out


def check_hazards(new, old, opened):
    text, out = "\n".join("\n".join(e[2]) for e in opened), []
    text += "\n" + "\n".join("%s %s" % (b["heading"], b["text"]) for e in opened for b in bullets(e))     # a bullet with the modules above it
    for m in re.finditer(r"`(?:(%s):)?(%s)`(?:-| to )`(?:%s:)?(%s)`" % (HEX, HEX, HEX, HEX), text):      # a range names each one in it
        ids = range(int(m[2], 16), min(int(m[3], 16), int(m[2], 16) + 255) + 1)
        text = text.replace(m[0], m[0] + " " + " ".join("%s%04X" % (m[1] + ":" if m[1] else "", i) for i in ids))
    for mod, did in sorted({**old, **new}):
        now, was = new.get((mod, did)), old.get((mod, did))
        if now == was or re.search(r"\b%s:%s\b" % (mod, did), text):
            continue
        # a bare DID counts where its module is named on the same line or in the heading above ("`1251` (head-up display): `D110`, `D904` ...")
        if not any(re.search(r"\b%s\b" % mod, line) and re.search(r"(?<!:)\b%s\b" % did, line) for line in text.splitlines()):
            out.append("%s: hazard: %s:%s is %s in hazards.yaml, %s at the last release: the unreleased entry does not say so" % (
                LOG, mod, did, now or "gone", was or "not there"))
    return out


GROUPS = {"no_network": "No network", "no_list": "No list"}


def networks(text):
    """{code: its modules, as written}, and the two groups of modules without a network"""
    out = {_key(i, "code"): _key(i, "modules") for i in _items(text)}
    out.update((GROUPS[k], v) for k, v in re.findall(r'(?m)^(no_network|no_list): *"([^"]*)"', text))
    return out


def network_lines(text):
    """Each statement of a network in a text, as (code, its modules)."""
    return [(m[1], set(re.findall(HEX, m[2]))) for m in re.finditer(r"(?<![\w`])(U[0-3][0-9A-F]{3}|No network|No list) \(((?:`%s`(?:, | and )?)+)\)" % HEX, text)]


def check_networks(new, old, opened, findings):
    entry, out = "\n".join("\n".join(e[2]) for e in opened), []
    now = {code: set(mods.split(",")) for code, mods in new.items()}
    for path, text in ((LOG, entry), (FINDINGS, findings)):
        for code, mods in network_lines(text):
            if mods != now.get(code):
                out.append("%s: network: it gives %s as %s, networks.yaml as %s" % (path, code, ",".join(sorted(mods)), new.get(code) or "gone"))
    said = dict(network_lines(entry))
    for code in sorted({**(old or {}), **new}) if old is not None else ():
        if new.get(code) != old.get(code) and not (code in said if code in new else re.search(r"\b%s\b" % code, entry)):
            out.append("%s: network: %s is %s in networks.yaml, %s at the last release: the unreleased entry does not say so" % (
                LOG, code, new.get(code) or "gone", old.get(code) or "not there"))
    said = dict(network_lines(findings))
    for code in sorted(now):
        if (len(now[code]) > 1 or code in GROUPS.values()) and code not in said:
            out.append("%s: network: it does not give %s with its modules (%s)" % (FINDINGS, code, new[code]))
    return out


def check_layout(text, opened, module_labels, sizes):
    out = []
    versions = [v for v, _, _ in entries(text)]
    if "Unreleased" in versions[1:]:
        out.append("%s: layout: there is an Unreleased entry below the newest one: merge them" % LOG)
    for v in sorted({v for v in versions if versions.count(v) > 1}):
        out.append("%s: layout: more than one entry for %s: merge them" % (LOG, v))
    for entry in opened:
        def bad(n, msg):
            out.append("%s:%d: layout: %s" % (LOG, n, msg))
        if not re.match(r"## (Unreleased|\d{4}\.\d\d\.\d\d(\.\d+)?) - \S", entry[2][0]):
            bad(entry[1], 'the heading must be "## <version> - <title>"')
        section, last = "", ""
        for n, line in enumerate(entry[2], entry[1]):
            if BOLD.match(line):
                section, last = BOLD.match(line)[1], ""
            elif line.startswith("#### "):
                m = re.match(r"#### ((?:%s, )*%s) .*\(([^()]*)\)[^()]*$" % (HEX, HEX), line)
                if m:
                    addrs = m[1].split(", ")
                    unknown = [a for a in addrs if a not in module_labels]
                    if unknown:
                        bad(n, "%s is not in modules.yaml" % ", ".join(unknown))
                    elif list(dict.fromkeys(m[2].split(", "))) != list(dict.fromkeys(module_labels[a] or "?" for a in addrs)):
                        bad(n, "the labels in modules.yaml are (%s)" % ", ".join(module_labels[a] or "?" for a in addrs))
                    if addrs != sorted(addrs) or addrs[0] < last:
                        bad(n, "modules go in address order within a section")
                    last = addrs[0]
                elif re.match(r"#### %s\b" % HEX, line):
                    bad(n, 'a module heading is "#### <address> <name> (<label>)"')
            elif not section and line.strip() and not line.startswith("#") and any(
                    mod or code not in module_labels for mod, code in re.findall(r"`(%s:)?(%s)`" % (HEX, HEX), line)):
                bad(n, "no signal codes in the opening paragraph")
        before = ("", "", "")
        for b in bullets(entry):
            if kind(b["section"]) not in ("C", "P", "lead"):
                continue
            codes = re.findall(r"`(?:%s:)?(%s)`" % (HEX, HEX), subject(b))
            here = (b["section"], b["heading"], codes[0] if len(set(codes)) == 1 and kind(b["section"]) != "lead" else "")
            if here[:2] == before[:2] and here[2] and here[2] < before[2]:
                bad(b["line"], "signals go in DID order under a module")
            before = here if here[2] or here[:2] != before[:2] else before
            first = re.match(r"- `(?:%s:)?%s`" % (HEX, HEX), b["text"])
            if kind(b["section"]) != "lead" and not first and "no DID" not in b["text"]:
                bad(b["line"], "a signal's bullet opens with `MODULE:DID`")
            under, mods = re.findall(r"\b%s\b" % HEX, b["heading"].split("(")[0]), re.findall(r"`(%s):" % HEX, subject(b))
            if first and not b["heading"]:
                bad(b["line"], 'it needs a "#### <address> <name> (<label>)" heading above it')
            elif mods and re.match(HEX, b["heading"]) and not set(mods) & set(under):
                bad(b["line"], "it is under the heading of another module")
            if kind(b["section"]) != "lead" and names_a_part(b, sizes) and not any(re.match(r"- Rest of (the reply|`)", s) for _, s in b["subs"]):
                bad(b["line"], 'the bullet names a part of the reply: end it with a "Rest of the reply:" sub-bullet')
            for n, s in b["subs"]:
                if re.search(r"`%s:%s`" % (HEX, HEX), s) and not s.startswith("- Rest of "):
                    bad(n, "sub-bullets name other signals in words, not codes")
                if re.search(r"\b(spoken|voice prompts?|prompted)\b", s, re.I):
                    bad(n, "evidence gives data only, not how the test was prompted")
    return out


def names_a_part(b, sizes):
    """Whether the bullet's codes come with bytes or bits that leave some of the reply out (its size is in did-map.csv)."""
    for m in re.finditer(r"`(?:(%s):)?(%s)`([^`]*)" % (HEX, HEX), subject(b)):
        ranges = byte_ranges(m[3])
        size = sizes.get((m[1] or b["heading"][:4], m[2]))
        if re.match(r"\s*bits? ", m[3]) or (ranges and not (size and {i for a, z in ranges for i in range(a, z + 1)} >= set(range(size)))):
            return True
    return False


def check_leads(text, sigs):
    known = {(m, s["did"]) for s in sigs.values() for m in s["modules"]}
    return ["%s: lead: %s is in the catalogue now: name the signal's id" % (CHECKS, m[1])
            for m in re.finditer(r"^[-\s{]*signal: *[\"']?lead:(%s:%s)" % (HEX, HEX), text, re.M) if tuple(m[1].split(":")) in known]


ASKS = re.compile(r"\b(needs? (?:a|an|one|two|more|longer|another|the owner|marked|clean)|lacks?|retest|still P|(?:stays?|remains?) P"
                  r"|to (?:make|reach|get) (?:it )?C|pass(?:es)? from C|(?<!evidence )for C|ask the owner"
                  r"|(?:one|two|three|\d+) more|still (?:needs?|wanted)|needs? the \d+|not C|to be tested|wants? an?|test (?:\S+ )?(?:again|next))\b", re.I)


def check_asks(new, old, text):
    out = []
    for sid, sig in new.items():
        if sig["grade"] != "C" or (sid in old and old[sid]["grade"] == "C"):
            continue
        did = re.compile(r"(?<![0-9A-Za-z])%s(?![0-9A-Za-z])|\b%s\b" % (sig["did"], sid))
        for n, line in enumerate(text.splitlines(), 1):
            for part in re.split(r"(?<=[.;])\s+", line):
                other = re.findall(r"\b(%s):%s\b" % (HEX, sig["did"]), part)
                if did.search(part) and ASKS.search(part) and (not other or set(other) & set(sig["modules"])):
                    out.append("NEXT.md:%d: ask: %s (%s) is C now: drop or reword %r" % (n, sid, sig["did"], part[:120]))
    return out


def check_pages(text, requirements):
    out = []
    for m in re.finditer(r"^\s*-? *uses: *(\S+)", text, re.M):
        if not re.search(r"@[0-9a-f]{40}[\"']?$", m[1]):
            out.append("%s: pages: %s is not pinned to a commit" % (PAGES, m[1]))
    top, _, rest = text.partition("\njobs:\n")
    if not re.search(r"^permissions:\n  contents: read *(?:#.*)?\n(?! )", top + "\n", re.M):
        out.append("%s: pages: the top-level permissions must be exactly contents: read" % PAGES)
    jobs = re.split(r"^  ([\w-]+): *(?:#.*)?$", rest, flags=re.M)
    writes = re.compile(r": *[\"']?write(?:-all)?\b")
    if jobs[1::2] != ["build", "deploy"] or writes.search(jobs[2]):
        out.append("%s: pages: the jobs are build, which may not write, and deploy (found: %s)" % (PAGES, ", ".join(jobs[1::2])))
    elif sorted(re.findall(r"^      ([\w-]+: *[\"']?write)\b", jobs[4], re.M)) != ["id-token: write", "pages: write"] or len(writes.findall(jobs[4])) != 2:
        out.append("%s: pages: deploy may write pages and id-token, nothing else" % PAGES)
    for path, req in requirements.items():
        for line in req.splitlines():
            line = line.split("#")[0].strip()
            if line and not line.startswith("-") and "==" not in line:
                out.append("%s: pages: %s is not pinned with ==" % (path, line))
    return out


# -- gathering ----------------------------------------------------------------------------------------------

def last_release():
    tags = [t for t in git("tag", "--list", "--merged", "HEAD").split() if re.fullmatch(r"\d{4}\.\d\d\.\d\d(\.\d+)?", t)]
    return max(tags, key=lambda t: [int(x) for x in t.split(".")]) if tags else None


def next_md():
    """NEXT.md is the owner's and never tracked; from a linked worktree it is the main checkout's."""
    first = git("worktree", "list", "--porcelain").splitlines()[0]
    path = os.path.join(first.split(" ", 1)[1], "NEXT.md")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def main():
    tracked = set(git("ls-files", "-z").split("\0"))
    missing = [p for p in NEEDED if p not in tracked]
    if missing:
        raise CannotRun("not in the index: %s" % ", ".join(missing))
    prose = {p: show("", p) for p in tracked if p == LOG or (p.startswith(("catalogue/", "docs/")) and p.endswith((".md", ".yaml")))}
    docs = {p: t for p, t in prose.items() if p.startswith("docs/")}
    sigs, log = signals(prose[SIGNALS]), prose[LOG]
    have_head = bool(git("rev-parse", "-q", "--verify", "HEAD", ok=(0, 1)).strip())
    tag = last_release() if have_head else None
    opened = open_entries(log, tag)

    problems = check_wording(prose) + check_dates(prose) + check_findings(docs, sigs) + check_answered(prose[FINDINGS])
    problems += check_layout(log, opened, labels(prose[MODULES]), lengths(show("", DID_MAP)))
    problems += check_leads(prose[CHECKS], sigs) + check_pages(show("", PAGES), {p: show("", p) for p in PINNED})
    if tag:
        problems += check_grades(sigs, signals(show(tag, SIGNALS)), opened)
        problems += check_hazards(hazards(prose[HAZARDS]), hazards(show(tag, HAZARDS)), opened)
        before = show(tag, NETWORKS) if git("ls-tree", "--name-only", tag, NETWORKS).strip() else ""    # the file is newer than some releases
        problems += check_networks(networks(prose[NETWORKS]), networks(before), opened, prose[FINDINGS])
    elif have_head and git("rev-parse", "--is-shallow-repository").strip() == "true":
        raise CannotRun("a shallow clone without release tags: fetch the whole history (fetch-depth: 0)")
    else:
        print("NOTE: no release tag here (git fetch --tags): grade, hazard and network changes were not compared with the discovery log")
        problems += check_networks(networks(prose[NETWORKS]), None, opened, prose[FINDINGS])

    asks = next_md()
    base = git("rev-parse", "-q", "--verify", "origin/main", ok=(0, 1)).strip() if have_head else ""
    if asks is not None and base:
        base = git("merge-base", "HEAD", base).strip()
        problems += check_asks(sigs, signals(show(base, SIGNALS)), asks)
    elif asks is not None:
        print("NOTE: no origin/main here: NEXT.md was not checked for asks a grade change leaves behind")

    for p in problems:
        print("FAIL: " + p)
    if tag and any(p.startswith(LOG) for p in problems):
        print("(the unreleased entries are those above %s, the newest release tag here. A newer release is missing: git fetch --tags. "
              "A correction to the released entry itself: move its tag first, OWNER.md.)" % tag)
    return 1 if problems else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except CannotRun as e:
        print("ERROR: rules-check: %s" % e)
        sys.exit(2)
