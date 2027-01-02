"""Decode raw DID payloads using catalogue/signals.yaml.

A signal picks bytes [offset : offset+len] of the payload, then either
- maps them through `values` (hex string -> label),
- tests `bits` (hex mask -> label) and returns the labels that are set,
- reads them as an unsigned (`type: u`) or signed (`type: s`) integer * scale + add, or
- decodes text: `ascii`, `utf-16le`, `utf-16be`, `utf-8`, `ascii-hex` (ASCII hex digits,
  hex-decoded then read as text) or `raw` (hex string).

Integers/bits read big-endian unless `endian: little` is set. A signal with
`repeat: {count: N | count_from: {did: "EE19", offset: 0, len: 2, max: N}, len: bytes per element, ...}`
reads N back-to-back fixed-size elements by the rules above and returns a list; `count_from` reads the
valid-element count from a sibling DID in the same module, so `decode()` gets a context of sibling payloads.

`unavailable: ["ffff", ...]` lists raw byte patterns (hex of the selected bytes) that the module sends when it
has no value; those decode to NOT_AVAILABLE instead of a number. It is per signal: no pattern is assumed globally.
"""
import functools
import os
import re
from typing import Iterable, Literal, NamedTuple

import yaml

from . import store

REQUIRED = {"id", "module", "did", "name", "confidence"}
NOT_AVAILABLE = "not available"
_HEX = re.compile(r"^(?:[0-9a-f]{2})+$")


def load(path: str | None = None) -> list[dict]:
    path = path or os.path.join(store.root(), "catalogue", "signals.yaml")
    with open(path) as f:
        sigs = yaml.safe_load(f) or []
    for s in sigs:
        missing = REQUIRED - set(s)
        if missing:
            raise ValueError("signal %r is missing %s" % (s.get("id"), sorted(missing)))
        for key in ("module", "did"):
            if not isinstance(s[key], str):
                raise ValueError("signal %s: %s must be a quoted hex string" % (s["id"], key))
        if s["confidence"] not in ("C", "P"):
            raise ValueError("signal %s: confidence must be C or P" % s["id"])
        for key in ("other_car", "tested_on"):
            if key in s and not (isinstance(s[key], str) and s[key].strip()):
                raise ValueError("signal %s: %s must name the car and source, e.g. \"US-spec, issue #2\"" % (s["id"], key))
        if "other_car" in s and "tested_on" in s:
            raise ValueError("signal %s: use other_car or tested_on, not both (other_car already says where it was read)" % s["id"])
        if "unavailable" in s.get("repeat", {}):
            raise ValueError("signal %s: unavailable is not supported inside repeat" % s["id"])
        if "unavailable" in s:
            if "len" not in s:
                raise ValueError("signal %s: unavailable needs len, so the pattern length can be checked" % s["id"])
            u = s["unavailable"]
            if not isinstance(u, list) or not u or not all(isinstance(x, str) and _HEX.match(x) for x in u):
                raise ValueError("signal %s: unavailable must be a list of quoted lowercase hex strings" % s["id"])
            if any(len(x) != 2 * s["len"] for x in u):
                raise ValueError("signal %s: each unavailable pattern must be %d bytes" % (s["id"], s["len"]))
    return sigs


DID_FIELDS = {"did", "name", "family", "masked", "note", "module", "private", "basis", "known"}
DID_PRIVATE = {"identity", "possible", "position", "contact"}
DID_BASIS = {"known", "standard"}


def load_did_entries(path: str | None = None) -> list[dict]:
    """Every entry of catalogue/dids.yaml, checked: module-only entries too (see the file's header)."""
    path = path or os.path.join(store.root(), "catalogue", "dids.yaml")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        entries = yaml.safe_load(f) or []
    if not isinstance(entries, list):
        raise ValueError("dids.yaml: must be a list of entries")
    seen: set[tuple[str, str]] = set()
    for e in entries:
        if not isinstance(e, dict):
            raise ValueError("dids.yaml: each entry must be a mapping, got %r" % (e,))
        did = e.get("did")
        if not isinstance(did, str) or not re.fullmatch(r"[0-9A-F]{4}", did):
            raise ValueError("dids.yaml: did must be a quoted four-digit hex string in capitals, got %r" % (did,))
        extra = set(e) - DID_FIELDS
        if extra:
            raise ValueError("dids.yaml %s: unknown field(s) %s" % (did, ", ".join(sorted(extra))))
        if not isinstance(e.get("name"), str) or not e["name"].strip():
            raise ValueError("dids.yaml %s: name must be text" % did)
        mods = e.get("module")
        if "module" in e and (not isinstance(mods, str) or not re.fullmatch(r"[0-9A-F]{4}(,[0-9A-F]{4})*", mods)):
            raise ValueError("dids.yaml %s: module must be comma-separated four-digit addresses in capitals, got %r" % (did, mods))
        if "private" in e and e["private"] not in DID_PRIVATE:
            raise ValueError("dids.yaml %s: private must be one of %s, got %r" % (did, ", ".join(sorted(DID_PRIVATE)), e["private"]))
        if "basis" in e and e["basis"] not in DID_BASIS:
            raise ValueError("dids.yaml %s: basis must be one of %s, got %r" % (did, ", ".join(sorted(DID_BASIS)), e["basis"]))
        if e.get("basis") == "known" and not (isinstance(e.get("note"), str) and e["note"].strip()):
            raise ValueError("dids.yaml %s: basis: known needs a note giving its evidence" % did)
        if "known" in e and e["known"] is not False:
            raise ValueError("dids.yaml %s: known may only be false, got %r" % (did, e["known"]))
        if "known" in e and "basis" in e:
            raise ValueError("dids.yaml %s: known: false and basis contradict each other" % did)
        if "masked" in e and not isinstance(e["masked"], bool):
            raise ValueError("dids.yaml %s: masked must be true or false" % did)
        for key in (mods.split(",") if mods else [""]):
            if (did, key) in seen:
                raise ValueError("dids.yaml %s: appears twice%s" % (did, " for module " + key if key else ""))
            seen.add((did, key))
    return entries


def load_dids(path: str | None = None) -> dict[int, dict]:
    """catalogue/dids.yaml: DID -> {name, family, ...} annotations. Names only; values never live here.
    Entries limited to some modules (`module`) are left out: this map is keyed on the DID alone."""
    return {int(e["did"], 16): e for e in load_did_entries(path) if "module" not in e}


def did_entry(entries: list[dict], module: str, did: str) -> dict | None:
    """The entry for DID on one module: one naming that module wins over the DID-only entry."""
    general = None
    for e in entries:
        if e["did"] != did:
            continue
        if "module" not in e:
            general = e
        elif module in e["module"].split(","):
            return e
    return general


def load_dtcs(path: str | None = None) -> dict[int, dict]:
    """catalogue/dtc.yaml: DTC (3-byte int) -> {name, module, source}. Missing or empty is fine."""
    path = path or os.path.join(store.root(), "catalogue", "dtc.yaml")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        entries = yaml.safe_load(f) or []
    out: dict[int, dict] = {}
    for e in entries:
        if not isinstance(e.get("dtc"), str) or not re.fullmatch(r"[0-9a-fA-F]{6}", e["dtc"]):
            raise ValueError("dtc.yaml: dtc must be a quoted 6-hex-digit string, got %r" % e.get("dtc"))
        if not isinstance(e.get("name"), str) or not e["name"].strip():
            raise ValueError("dtc.yaml: %s has no name" % e["dtc"])
        if int(e["dtc"], 16) in out:
            raise ValueError("dtc.yaml: %s appears twice" % e["dtc"])
        out[int(e["dtc"], 16)] = e
    return out


def load_failure_types(path: str | None = None) -> dict[int, str]:
    """catalogue/dtc-failure-types.yaml: failure type byte (a DTC's last byte) -> its meaning. Missing or empty is fine."""
    path = path or os.path.join(store.root(), "catalogue", "dtc-failure-types.yaml")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        entries = yaml.safe_load(f) or []
    out: dict[int, str] = {}
    for e in entries:
        # Unquoted, YAML reads 11 as a number, so only text is accepted.
        if not isinstance(e.get("ftb"), str) or not re.fullmatch(r"[0-9a-fA-F]{2}", e["ftb"]):
            raise ValueError("dtc-failure-types.yaml: ftb must be a quoted 2-hex-digit string, got %r" % e.get("ftb"))
        if not isinstance(e.get("name"), str) or not e["name"].strip():
            raise ValueError("dtc-failure-types.yaml: %s has no name" % e["ftb"])
        if int(e["ftb"], 16) in out:
            raise ValueError("dtc-failure-types.yaml: %s appears twice" % e["ftb"])
        out[int(e["ftb"], 16)] = e["name"]
    return out


BUS_OFF = 0x88


class Networks(NamedTuple):
    named: dict[str, dict]   # bus-off code as the car sends it -> its entry, with "modules" as a list
    no_network: set[str]     # modules whose lists hold no bus-off code
    no_list: set[str]        # modules that never gave a list


def load_networks(path: str | None = None) -> Networks:
    """catalogue/networks.yaml. ValueError says what is wrong with it."""
    with open(path or os.path.join(store.root(), "catalogue", "networks.yaml")) as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict) or set(doc) != {"networks", "no_network", "no_list"}:
        raise ValueError("networks.yaml: it holds networks, no_network and no_list, nothing else")

    def modules(text: object) -> list[str]:
        mods = text.split(",") if isinstance(text, str) else []
        if not mods or mods != sorted(set(mods)) or not all(re.fullmatch("[0-9A-F]{4}", m) for m in mods):
            raise ValueError("networks.yaml: modules are quoted addresses, each once and in order, got %r" % (text,))
        return mods

    named: dict[str, dict] = {}
    for e in doc["networks"]:
        dtc = e.get("dtc")
        if not isinstance(dtc, str) or not re.fullmatch("[0-9A-F]{6}", dtc) or int(dtc, 16) & 0xFF != BUS_OFF:
            raise ValueError("networks.yaml: dtc must be a quoted bus-off code, got %r" % (dtc,))
        if dtc_code(int(dtc, 16)) != "%s-%02X" % (e.get("code"), BUS_OFF):
            raise ValueError("networks.yaml: %s is %s, not %s" % (dtc, dtc_code(int(dtc, 16)), e.get("code")))
        if dtc in named:
            raise ValueError("networks.yaml: %s appears twice" % dtc)
        named[dtc] = {**e, "modules": modules(e.get("modules"))}
    none, silent = set(modules(doc["no_network"])), set(modules(doc["no_list"]))
    both = none & silent | (none | silent) & {m for e in named.values() for m in e["modules"]}
    if both:
        raise ValueError("networks.yaml: in more than one group: %s" % ", ".join(sorted(both)))
    return Networks(named, none, silent)


class Links(NamedTuple):
    expects: list[dict]           # code, from, match, and "module" as a list
    values: dict[str, list[str]]  # quantity -> the modules that give it


def load_links(path: str | None = None, dtcs: dict[int, dict] | None = None) -> Links:
    """catalogue/links.yaml, checked against the fault code catalogue. ValueError says what is wrong with it."""
    with open(path or os.path.join(store.root(), "catalogue", "links.yaml")) as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict) or set(doc) != {"expects", "values"}:
        raise ValueError("links.yaml: it holds expects and values, nothing else")

    def modules(text: object) -> list[str]:
        mods = text.split(",") if isinstance(text, str) else []
        if not mods or mods != sorted(set(mods)) or not all(re.fullmatch("[0-9A-F]{4}", m) for m in mods):
            raise ValueError("links.yaml: modules are quoted addresses, each once and in order, got %r" % (text,))
        return mods

    supported = link_codes(load_dtcs() if dtcs is None else dtcs)
    expects, seen = [], set()
    for e in doc["expects"]:
        if set(e) != {"code", "module", "from", "match"} or e["match"] not in ("plain", "guess"):
            raise ValueError("links.yaml: an entry has code, module, from and match (plain or guess), got %r" % (e,))
        mods, source = modules(e["module"]), modules(e["from"])
        for m in mods:
            if m not in supported.get(e["code"], ("", set()))[1]:
                raise ValueError("links.yaml: dtc.yaml has no such code as %s on %s" % (e["code"], m))
            if (e["code"], m) in seen or [m] == source or len(source) != 1:
                raise ValueError("links.yaml: %s on %s: one other module, once" % (e["code"], m))
            seen.add((e["code"], m))
        expects.append({**e, "module": mods})
    values = {str(v["name"]): modules(v["modules"]) for v in doc["values"]}
    if len(values) != len(doc["values"]) or any(len(m) < 2 for m in values.values()):
        raise ValueError("links.yaml: each value once, with two modules or more")
    return Links(expects, values)


def link_codes(dtcs: dict[int, dict]) -> dict[str, tuple[str, set[str]]]:
    """The codes about another module's data: five-character code -> (its name, the modules that support it)."""
    out: dict[str, tuple[str, set[str]]] = {}
    for c, d in dtcs.items():
        said = re.search(r"(?i)\b(?:lost communication with|invalid data received from) .*", d["name"])
        if said:
            mods = str(d.get("module") or "").split(",")
            if not all(re.fullmatch("[0-9A-F]{4}", m) for m in mods):
                raise ValueError("dtc.yaml: %s: a code about another module's data needs the modules that list it, got %r" % (dtc_code(c), d.get("module")))
            out.setdefault(dtc_code(c)[:5], (said[0], set()))[1].update(mods)
    return out


def dtc_code(dtc: int) -> str:
    """The standard five-character code and the failure type byte: 0x9B4835 -> "B1B48-35"."""
    if not 0 <= dtc <= 0xFFFFFF:
        raise ValueError("a DTC is 3 bytes, got %#x" % dtc)
    return "%s%d%03X-%02X" % ("PCBU"[dtc >> 22], dtc >> 20 & 3, dtc >> 8 & 0xFFF, dtc & 0xFF)


def dtc_range(dtc: int) -> str:
    """Who defines the code, from its first two characters (ISO 15031-6): "standard", "maker", or "mixed" where those do
    not settle it: P3 and U3 can hold standard codes (U3000 is one) as well as the maker's own, B3 and C3 are reserved."""
    code = dtc_code(dtc)
    system, digit = code[0], code[1]
    if digit == "3":
        return "mixed"
    return "maker" if digit == "1" or (digit == "2" and system != "P") else "standard"


NO_NAME = {"standard": "standard code, no description found", "maker": "maker's own code, meaning not known",
           "mixed": "standard or maker's own not settled, meaning not known"}
SAE_SOURCE = "per SAE J2012"


def _dtc_name(dtc: int, names: dict[int, dict]) -> str | None:
    """The catalogue name. A generic SAE description covers the code whatever its ending, so it also serves an ending the
    catalogue does not list; a bulletin's text belongs to its one ending."""
    if dtc in names:
        return names[dtc]["name"]
    if dtc_range(dtc) != "maker":
        for other, e in names.items():
            if other >> 8 == dtc >> 8 and e.get("source") == SAE_SOURCE:
                return "%s %s" % (dtc_code(dtc), _without_code(other, e["name"]))
    return None


def _without_code(dtc: int, name: str) -> str:
    """Catalogue names open with the code; drop it."""
    return re.sub("^%s-?%s[ ,]+" % tuple(dtc_code(dtc).split("-")), "", name)


def describe_dtc(dtc: int, names: dict[int, dict], failure_types: dict[int, str]) -> dict:
    """Extra fields for one DTC; name and failure_type are None when the catalogue does not have them."""
    return {"sae_code": dtc_code(dtc), "range": dtc_range(dtc), "name": _dtc_name(dtc, names),
            "failure_type": failure_types.get(dtc & 0xFF)}


def dtc_label(dtc: int, names: dict[int, dict], failure_types: dict[int, str]) -> str:
    """One line for `p4 dtc --names`: five-character code, description if known, failure type."""
    d = describe_dtc(dtc, names, failure_types)
    code = d["sae_code"]
    name = _without_code(dtc, d["name"]) if d["name"] else NO_NAME[d["range"]]
    return "%s %s; failure type %s: %s" % (code, name, code[-2:], d["failure_type"] or "meaning not known")


def index(sigs: list[dict]) -> dict[tuple[int, int], list[dict]]:
    out: dict[tuple[int, int], list[dict]] = {}
    for s in sigs:
        for mod in s["module"].split(","):
            out.setdefault((int(mod, 16), int(s["did"], 16)), []).append(s)
    return out


def covered(sigs: list[dict], size: int) -> bytes:
    """The bits of a reply of `size` bytes that these signals name, set to 1: every bit of a signal's bytes, but of a `bits` signal
    only the bits it lists. An array whose length another DID gives (count_from) is taken to fill its bytes."""
    out = bytearray(size)
    for s in sigs:
        first = s.get("offset", 0)
        end = first + s["len"] if "len" in s else size
        if "count" in s.get("repeat", {}):
            end = min(end, first + s["repeat"]["count"] * s["repeat"]["len"])
        if end > size and "len" in s or first >= size:      # the reply is too short for it
            continue
        named = b"\xff" * (end - first)
        if "bits" in s:
            named = functools.reduce(int.__or__, (int(x, 16) for x in s["bits"])).to_bytes(max(0, end - first), "little" if s.get("endian") == "little" else "big")
        for i, x in enumerate(named, first):
            out[i] |= x
    return bytes(out)


class Rest:
    """Replies without what the catalogued signals of their DID name: those bits are set to 0, so every other byte keeps its place."""

    def __init__(self, sigs: list[dict]):
        self.sigs = {"%04X:%04X" % k: ss for k, ss in index(sigs).items()}
        self._keep: dict[tuple[str, int], int] = {}

    def of(self, key: str, value: str) -> str:
        """`value` (hex) as it is when the DID has no signal."""
        if key not in self.sigs or not value:
            return value
        size = len(value) // 2
        if (key, size) not in self._keep:
            self._keep[key, size] = int.from_bytes(covered(self.sigs[key], size), "big") ^ (1 << 8 * size) - 1
        return "%0*x" % (2 * size, int(value, 16) & self._keep[key, size])

    def left(self, key: str, values: Iterable[str]) -> list[int]:
        """The bytes of a DID that its signals do not name, in full or in part. Not counted: one that is padding, the same 00, ff or space in
        every reply; one that is named in part only when its other bits are always 0."""
        seen: dict[int, set[int]] = {}
        shared: set[int] = set()
        for v in values:
            named = covered(self.sigs.get(key, []), len(v) // 2)
            for i, (x, y) in enumerate(zip(bytes.fromhex(self.of(key, v)), named)):
                if y != 0xFF:
                    seen.setdefault(i, set()).add(x)
                    shared |= {i} if y else set()
        return sorted(i for i, xs in seen.items() if len(xs) > 1 or not xs <= ({0} if i in shared else {0, 0xFF, 0x20}))


ENCODINGS = {"ascii", "ascii-hex", "utf-16le", "utf-16be", "utf-8", "raw"}


def _count_from(spec: dict, context: dict | None) -> int:
    """The repeat count held in a sibling DID (e.g. EE19 says how many of DA31's 130 slots are valid)."""
    if not isinstance(spec, dict) or "did" not in spec:
        raise ValueError("count_from needs {did, offset?, len?, max?}")
    if context is None:
        raise ValueError("count_from needs sibling payloads (context) but none were supplied")
    try:
        key = int(spec["did"], 16) if isinstance(spec["did"], str) else int(spec["did"])
    except (TypeError, ValueError):
        raise ValueError("count_from did %r is not hex" % spec.get("did"))
    raw = context.get(key)
    if raw is None:
        raise ValueError("count_from did %04X is missing from the context" % key)
    off = int(spec.get("offset", 0))
    ln = int(spec.get("len", 2))
    if len(raw) < off + ln:
        raise ValueError("count_from did %04X is shorter than %d bytes" % (key, off + ln))
    n = int.from_bytes(raw[off:off + ln], "big")
    hi = int(spec.get("max", 10000))
    return max(0, min(n, hi))


def decode(sig: dict, data: bytes, context: dict | None = None):
    """Decode one signal from a DID payload. `context` maps a sibling DID (int) to its payload, for count_from."""
    off = sig.get("offset", 0)
    part = data[off:off + sig["len"]] if "len" in sig else data[off:]
    if "len" in sig and len(part) < sig["len"]:
        raise ValueError("signal %s needs %d bytes at offset %d, got %s" % (sig["id"], sig["len"], off, data.hex()))
    if part.hex() in sig.get("unavailable", ()):
        return NOT_AVAILABLE
    if "repeat" in sig:
        r = sig["repeat"]
        count = r.get("count")
        if count is None and "count_from" in r:
            count = _count_from(r["count_from"], context)
        if count is None:
            raise ValueError("signal %s: repeat needs count or count_from" % sig["id"])
        if len(part) < count * r["len"]:
            raise ValueError("signal %s needs %d bytes at offset %d, got %s" % (sig["id"], count * r["len"], off, data.hex()))
        # r doubles as the per-element spec; the element slice is exactly r["len"] bytes.
        return [decode(r, part[i * r["len"]:(i + 1) * r["len"]]) for i in range(count)]
    if "encoding" in sig:
        enc = sig["encoding"]
        if enc == "ascii-hex":
            return bytes.fromhex(part.decode("ascii")).decode("ascii")
        if enc == "raw":
            return part.hex()
        if enc == "ascii":
            return part.decode("ascii", errors="replace").rstrip("\x00 ")
        if enc == "utf-8":
            return part.decode("utf-8", errors="replace").rstrip("\x00 ")
        if enc in ("utf-16le", "utf-16be"):
            return part.decode(enc, errors="replace").rstrip("\x00 ")
        raise ValueError("signal %s: unknown encoding %s (known: %s)" % (sig["id"], enc, ", ".join(sorted(ENCODINGS))))
    if "values" in sig:
        return sig["values"].get(part.hex(), "unknown(%s)" % part.hex())
    order: Literal["little", "big"] = "little" if sig.get("endian") == "little" else "big"
    n = int.from_bytes(part, order, signed=sig.get("type") == "s")
    if "bits" in sig:
        return sorted(label for mask, label in sig["bits"].items() if n & int(mask, 16))
    if "scale" in sig or "add" in sig:
        return round(n * sig.get("scale", 1) + sig.get("add", 0), 6)
    return n


def describe(sigs_for_did: list[dict], data: bytes, context: dict | None = None) -> str:
    parts = []
    for s in sigs_for_did:
        try:
            v = decode(s, data, context)
        except ValueError as e:
            v = "decode error: %s" % e
        parts.append("%s=%s%s" % (s["id"], v, "" if v == NOT_AVAILABLE else s.get("unit", "")))
    return "; ".join(parts)
