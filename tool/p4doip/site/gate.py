"""Privacy gate for the public site: clean text on the way in, scan every written file on the way out.

In: `clean()` reduces exact dates to month and year, drops times of day, then applies `privacy.mask`, so
free text from docs/ and catalogue/ cannot carry a session date or an identifier onto the site.

Out: `scan_dir()` fails the build if any written file
- matches a pattern in scripts/patterns.txt (the list prepublish-check.sh uses),
- holds a line that `privacy.mask` would change (VIN, email, phone, any 10+ digit run
  other than an Android build ID),
- holds an exact date or time of day,
- holds a VIN or other identifier as UTF-16 text or as hex-wrapped text (decoded with the same helpers
  `p4 strings` uses),
- holds a VIN, email, unbroken 10+ digit run, shared pattern, date or time split by markup or by Markdown marks
  (the .md copies and llms.txt), or a VIN split across lines.
One exception: a module page may show that module's own part numbers, each written exactly as in catalogue/hardware.yaml.
Findings name the file, line and kind, never the matched value: the CI log is public.
"""
import html
import os
import re

import yaml

from .. import privacy

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")

# Boundaries are "not a letter or digit" rather than \b, so log_2026-11-14 and snap_16:01 are caught too.
_L = r"(?<![A-Za-z0-9])"
_R = r"(?![A-Za-z0-9])"
# 2026-11-14, 2026.11.14 (a release, maybe .2), 2026/11/14; optionally followed by a time of day.
DATE = re.compile(_L + r"((?:19|20)\d{2})([-./_])(0?[1-9]|1[0-2])\2(0?[1-9]|[12]\d|3[01])(?:\.\d+)?"
                  r"(?:(?:[T_]([01]?\d|2[0-3])[:.]?|\s([01]?\d|2[0-3])[:.])[0-5]\d(?:[:.]?[0-5]\d)?Z?)?(?!\d)")
# 14/11/2026, 14.11.2026, 11-14-2026, 14/11/26: day and month first (either order). A 2-digit year only with
# slashes, so software versions like 4.2.11 are not dates.
DATE_DMY = re.compile(_L + r"(0?[1-9]|[12]\d|3[01])(?:([-./])(0?[1-9]|[12]\d|3[01])\2(?:19|20)\d{2}"
                      r"|/(0?[1-9]|[12]\d|3[01])/\d{2})(?!\d|\.\d)")
# 20261114: compact year-month-day.
DATE_COMPACT = re.compile(_L + r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?:[T_]\d{4,6}Z?)?" + _R)
# 16:01, 16:01:30, 16:01-16:02 standing alone (DID references like 1A01:4209 have a letter or digit before).
TIME = re.compile(r"(?<![A-Za-z0-9:])([01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?"
                  r"(?:\s*-\s*([01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?)?(?![A-Za-z0-9:])")
_MONTH_NAMES = "|".join(MONTHS + tuple(m[:3] for m in MONTHS) + ("Sept",))
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
# A short commit id such as dec5cc7 is not a date: seven or more lowercase hex digits standing alone, with a letter straight
# after the "day" and no year or second month anywhere in them. Anything spaced, capitalised, shorter or ending at the day is still a date.
_COMMIT_ID = r"(?-i:(?=[0-9a-f]{7,40}(?![A-Za-z0-9]))(?![0-9a-f]*20\d\d)(?![0-9a-f]+(?:dec|feb)\d)(?:dec|feb)\d{1,2}[a-f])"
DAY_MONTH = re.compile(r"%s%s(?:\s+of)?[\s-]*(?:%s)\b|\b(?!%s)(?:%s)\.?[\s-]*%s(?!\d)"
                       % (_L, _DAY, _MONTH_NAMES, _COMMIT_ID, _MONTH_NAMES, _DAY), re.I)
# What is left of a date list once its first date is reduced: "November 2026 to 11-25", "November 2026, 11-23 and
# 12-07", "November 2026/13". The short form still carries the day. It is not rewritten (an 11-12 after a date can
# be a range of amps, and a silent rewrite would corrupt it): the build fails, and the source text is to give
# every date in full. Anchored to a reduced date and not followed by a unit, to keep number ranges out.
_REDUCED = r"(?:%s)\.? (?:19|20)\d{2}" % _MONTH_NAMES
# Up to four non-word characters and up to two joining words: wide on purpose (a miss leaks, a false hit only fails the build).
_JOIN = r"[^\w<>]{0,4}(?:(?:and|or|to|through|until|till|then|again|also|plus|the|vs|after|before|on|since|from|with)\b[^\w<>]{0,3}){0,2}"
# Units only, case-sensitive and whole words: nouns that can follow a date ("reads", "passes") are not excluded.
_UNIT = r"\s*(?-i:%|°|(?:[AVsmx]|k[mW]|mm|ms|min|deg|counts?|bytes?)\b)"
_SHORT = r"(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?![0-9A-Za-z_-]|\.\d|%s)" % _UNIT
SHORT_AFTER = re.compile(r"%s(?:%s%s)*%s(?<![0-9A-Za-z.:_-])%s" % (_REDUCED, _JOIN, _REDUCED, _JOIN, _SHORT), re.I)
DAY_AFTER = re.compile(r"%s(?:\s?/\s?|[-–])(?:0?[1-9]|[12]\d|3[01])(?!\d|\.\d)" % _REDUCED, re.I)
# "November 2026 and 13": a day alone, only where nothing that it could be counting follows.
AND_DAY = re.compile(r"%s,? (?:and|&|or) (?:0?[1-9]|[12]\d|3[01])(?![\w%%°]|\.\d| +[A-Za-z]| *-(?:>|&gt;))" % _REDUCED, re.I)
# 14.11.26: dots and a two-digit year only in full two-digit form and for recent years, so versions stay.
DATE_DOTTED = re.compile(r"(?<![\w.])(?:0[1-9]|[12]\d|3[01])\.(?:0[1-9]|1[0-2])\.2[4-9](?![\w]|\.\d)")
# A file named after month and day, as run logs were: ownertest1214.out.
DATE_NAME = re.compile(r"(?<=[A-Za-z_])(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[a-z]?\.(?:log|out)" + _R)
EXACT_DATES = (DATE, DATE_DMY, DATE_COMPACT, DAY_MONTH, SHORT_AFTER, DAY_AFTER, AND_DAY, DATE_DOTTED, DATE_NAME)
TAG = re.compile(r"<[^>]*>")
RUN_10 = re.compile(r"\d{10,}")
HEX_RUN_ANY = re.compile(r"[0-9a-fA-F]{16,}")
HIDDEN = ("[VIN hidden]", "[email hidden]", "[phone hidden]", "[number hidden]")


def reduce_dates(text: str) -> str:
    """Exact dates become 'November 2026'; times of day become 'a recorded time'."""
    text = DATE.sub(lambda m: "%s %s" % (MONTHS[int(m.group(3)) - 1], m.group(1)), text)
    text = DATE_COMPACT.sub(lambda m: "%s %s" % (MONTHS[int(m.group()[4:6]) - 1], m.group()[:4]), text)
    return TIME.sub("a recorded time", text)


def clean(text: str) -> str:
    """Free text as the site may show it: dates reduced, then identifiers masked."""
    return privacy.mask(reduce_dates(text))


def load_patterns(text: str) -> list[re.Pattern]:
    """scripts/patterns.txt: one extended regex per line; # comments and blank lines ignored."""
    if "\r" in text:
        raise ValueError("the shared pattern file has CR line endings; grep would match nothing with it")
    pats = [re.compile(line, re.I | re.M) for line in text.splitlines()
            if line.strip() and not line.startswith("#")]
    if not pats:
        raise ValueError("no patterns in the shared pattern file")
    return pats


PART_NUMBER = re.compile(r"(?:(?:\d{8}|\d{10}) [A-Z]{1,3}|(?:66|88)\d{8})")  # the last: 1675:D901 gives no revision
PART_FIELDS = {"core": "F1AA", "delivery": "F1AB", "core_80": "F12A"}  # catalogue/hardware.yaml, modules
MODULE_FILE = re.compile(r"module-([0-9A-F]{4})\.(?:html|md)")


def load_parts(text: str) -> dict[str, dict[str, list[str]]]:
    """catalogue/hardware.yaml: module address -> DID -> its part numbers. Anything that is not exactly a part number, or
    sits under a DID whose value is private, is an error, so the exception to the scan can hold nothing else."""
    data = yaml.safe_load(text)
    parts: dict[str, dict[str, list[str]]] = {
        str(m["addr"]): {did: [m[k]] for k, did in PART_FIELDS.items() if k in m} for m in data["modules"]}
    for addr, dids in data["part_numbers"].items():
        if addr not in parts:
            raise ValueError("catalogue/hardware.yaml: part_numbers for %s, which is not under modules" % addr)
        for did, value in dids.items():
            if did in parts[addr]:
                raise ValueError("catalogue/hardware.yaml: %s:%s is listed twice" % (addr, did))
            parts[addr][did] = value if isinstance(value, list) else [value]
    for addr, dids in parts.items():
        for did, values in dids.items():
            if privacy.identifier_key("%s:%s" % (addr, did)):
                raise ValueError("catalogue/hardware.yaml: %s:%s is a private reading" % (addr, did))
            if not values or not all(isinstance(v, str) and PART_NUMBER.fullmatch(v) for v in values):
                raise ValueError("catalogue/hardware.yaml: %s:%s holds something that is not a part number" % (addr, did))
    return parts


def without_parts(text: str, parts: dict[str, list[str]]) -> str:
    """Text with the listed part numbers taken out; one that touches another letter or digit stays, and is scanned."""
    known = {v for values in parts.values() for v in values}
    return re.sub(r"(?<![0-9A-Za-z])(?<!\d[ .-])%s(?![0-9A-Za-z])" % PART_NUMBER.pattern,
                  lambda m: "part" if m.group() in known else m.group(), text)


def _decoded_variants(text: str) -> list[str]:
    """Text that may hide inside a line: UTF-16 (NULs between letters) and hex-wrapped text at either
    byte alignment."""
    out = []
    if "\x00" in text:
        out.append(text.replace("\x00", ""))
    for m in HEX_RUN_ANY.finditer(text):
        digits = m.group()
        for start in (0, 1):  # both byte alignments; each candidate trimmed to whole bytes
            cand = digits[start:]
            out.extend(privacy.readable_runs(cand[:len(cand) - len(cand) % 2]))
    return out


def text_views(text: str) -> list[str]:
    """What a reader sees: tags removed, entities decoded; once with whitespace collapsed and once with line
    breaks removed, so an identifier split by markup (YSM<b>..</b>, &#89;SM..) or a line break is whole again."""
    plain = html.unescape(TAG.sub("", text))
    return [re.sub(r"\s+", " ", plain), re.sub(r"\s*\n\s*", "", plain)]  # [1] is checked for VINs only


def without_marks(text: str) -> str:
    """Text with Markdown's quote prefixes, escapes, bold and code marks removed, so an identifier they split is whole again."""
    return re.sub(r"[\\*`]", "", re.sub(r"^[ \t]*(?:>[ \t]?)+", "", text, flags=re.M))


def _view_problems(view: str, patterns: list[re.Pattern]) -> list[str]:
    """Checks for the joined views. privacy.mask is too wide here (it allows separators, so adjacent code
    spans such as '4222 000000' would join into a 'number'); unbroken digit runs, VINs, shared patterns and
    dates are checked instead."""
    kinds = ["matches shared pattern %d" % i for i, p in enumerate(patterns, 1) if p.search(view)]
    if privacy.VIN_LIKE.search(view) or RUN_10.search(view) or privacy.EMAIL.search(view):
        kinds.append("identifier")
    if any(rx.search(view) for rx in EXACT_DATES):
        kinds.append("exact date")
    if TIME.search(view):
        kinds.append("time of day")
    return kinds


def _problems(line: str, patterns: list[re.Pattern]) -> list[str]:
    kinds = ["matches shared pattern %d" % i for i, p in enumerate(patterns, 1) if p.search(line)]
    if privacy.mask(line) != line:
        kinds.append("privacy.mask would change it")
    if any(rx.search(line) for rx in EXACT_DATES):
        kinds.append("exact date")
    if TIME.search(line):
        kinds.append("time of day")
    return kinds


def scan_text(text: str, patterns: list[re.Pattern]) -> list[tuple[int, str]]:
    """(line number, kind) for every problem in one file's text. Line 0 = found only in the joined text view."""
    hits: list[tuple[int, str]] = []
    for n, line in enumerate(text.splitlines(), 1):
        hits.extend((n, k) for k in _problems(line, patterns))
        for v in _decoded_variants(line):
            if any(h in v for h in HIDDEN) or privacy.VIN_LIKE.search(v) or _problems(v, patterns):
                hits.append((n, "identifier, path or date in UTF-16 or hex-wrapped text"))
                break
    if not hits:
        stripped = without_marks(text)
        for source, what in ((text, "markup"), (stripped, "markup and Markdown marks")):
            collapsed, unbroken = text_views(source)
            hits.extend((0, "%s (in the text with %s removed)" % (k, what)) for k in _view_problems(collapsed, patterns))
            # Lines glued together: only a VIN is checked, since numbers in adjacent table cells would join.
            if privacy.VIN_LIKE.search(unbroken):
                hits.append((0, "VIN split across lines"))
        # Tags left in: in Markdown, text between a "<" and a later ">" is not a tag but the views above drop it.
        hits.extend((0, k + " (in the text with Markdown marks removed)")
                    for k in _view_problems(re.sub(r"\s+", " ", stripped), patterns))
        hits = list(dict.fromkeys(hits))
    return hits


def read_output(path: str) -> str:
    """A written file as text; UTF-16 files (BOM or NUL lanes) are decoded so their text is scanned too."""
    with open(path, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8", errors="replace")
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or raw.count(b"\x00") * 4 > len(raw):
        for enc in ("utf-16-le", "utf-16-be"):
            text += "\n" + raw.decode(enc, errors="replace")
    return text


def scan_dir(out_dir: str, patterns: list[re.Pattern], parts: dict[str, dict[str, list[str]]] | None = None) -> list[str]:
    """'path:line: kind' for every problem in every file under out_dir. Empty means the output may ship."""
    problems: list[str] = []
    files = 0
    def walk_error(err: OSError) -> None:
        problems.append("%s: cannot read (%s)" % (err.filename, err.strerror))

    for dirpath, dirs, names in os.walk(out_dir, onerror=walk_error):
        for name in sorted(names + [d for d in dirs if os.path.islink(os.path.join(dirpath, d))]):
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                problems.append("%s: symlink in the output (not scanned through; the build makes none)"
                                % os.path.relpath(path, out_dir))
                continue
            files += 1
            rel = os.path.relpath(path, out_dir)
            text = read_output(path)
            if parts and (page := MODULE_FILE.fullmatch(rel)):
                text = without_parts(text, parts.get(page.group(1), {}))
            problems.extend("%s:%d: %s" % (rel, n, kind) for n, kind in scan_text(text, patterns))
    if files == 0:
        problems.append("%s: no files to scan" % out_dir)
    return problems
