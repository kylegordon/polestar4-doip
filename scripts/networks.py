#!/usr/bin/env python3
"""catalogue/networks.yaml against the lists of supported fault codes in runs/. Offline, read-only.

    ./p4 networks       the networks with their modules, then each difference from the lists

The newest list of each module decides, so a change in a software update is settled by cataloguing it. Where older lists say otherwise, that is
printed as history, and so is a module whose newest request got no list; neither is a difference. A module that gave no list, or whose list
names no network, has to be in the group of the file that says so.
The lists are those of ./p4 dtc, and those an extended-session scan read of the module it scanned. Only network codes (U...) count.
Exit 0 = the same, 1 = differences, 2 = no answer: no lists to compare with, one that could not be read, or a wrong catalogue file."""
from __future__ import annotations

import collections
import contextlib
import datetime
import io
import os
import sys

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tool"))
from p4doip import decode, faults, store  # noqa: E402


def day(t: float) -> str:
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d")


def named(read: faults.Read) -> set[str]:
    return {c for c in read.codes if int(c, 16) & 0xFF == decode.BUS_OFF and decode.dtc_code(int(c, 16))[0] == "U"}


def compare(nets: decode.Networks, saved: faults.Saved) -> tuple[list[str], list[str]]:
    """The differences, and the history: what older lists or later requests without a list add."""
    out, history = [], []
    lists = {m: [r for r in rs if r.kind == "supported"] for m, rs in saved.reads.items()}
    of = collections.defaultdict(set)
    for c, e in nets.named.items():
        for m in e["modules"]:
            of[m].add(c)
    for m in sorted({m for m, ls in lists.items() if ls} | set(saved.silent) | set(of) | nets.no_network | nets.no_list):
        ls = lists.get(m, [])
        if not ls:
            if m not in nets.no_list:
                out.append("%s: no list in runs/, and it is not under no_list" % m)
            continue
        newest, held = day(ls[-1].t), named(ls[-1])
        if m in nets.no_list:
            out.append("%s: under no_list, but it gave %d list(s)" % (m, len(ls)))
        elif not held | of[m] and m not in nets.no_network:
            out.append("%s: its newest list (%s) names no network, and it is not under no_network" % (m, newest))
        out += ["%s %s: not catalogued, but in its newest list (%s)" % (m, decode.dtc_code(int(c, 16)), newest) for c in sorted(held - of[m])]
        out += ["%s %s: catalogued, but not in its newest list (%s)" % (m, decode.dtc_code(int(c, 16)), newest) for c in sorted(of[m] - held)]
        for c in sorted(set().union(*map(named, ls))):
            having = [r.t for r in ls if c in r.codes]
            if len(having) < len(ls):
                history.append("%s %s: in %d of its %d lists, the first of them %s, the last %s" % (
                    m, decode.dtc_code(int(c, 16)), len(having), len(ls), day(having[0]), day(having[-1])))
        later = [t for t in saved.no_list.get(m, []) if t > ls[-1].t]
        if later:
            history.append("%s: %d later request(s) without a list, so this rests on the list of %s" % (m, len(later), newest))
    return out, history


def main() -> int:
    root = store.root()
    try:
        nets = decode.load_networks(os.path.join(root, "catalogue", "networks.yaml"))
    except (OSError, AttributeError, TypeError, ValueError, yaml.YAMLError) as e:
        print("catalogue/networks.yaml: %s" % e, file=sys.stderr)
        return 2
    for e in nets.named.values():
        print("%s %s%s" % (e["code"], " ".join(e["modules"]), "  (%s)" % e["name"] if e.get("name") else ""))
    said = io.StringIO()
    try:
        with contextlib.redirect_stderr(said):      # the loader warns of a damaged file and goes on without it
            saved = faults.load(root)
    except (OSError, AttributeError, TypeError, ValueError) as e:
        print("runs/ could not be read: %s" % e, file=sys.stderr)
        return 2
    n = sum(r.kind == "supported" for rs in saved.reads.values() for r in rs)
    if not n:
        print("no lists of supported codes in runs/ to compare with", file=sys.stderr)
        return 2
    found, history = compare(nets, saved)
    print("\n%d lists of supported codes read: %s" % (n, "%d difference(s)" % len(found) if found else "no difference from each module's newest"))
    for line in found:
        print("  " + line)
    if history:
        print("History:\n  " + "\n  ".join(history))
    if said.getvalue():
        print("Incomplete, not every list was read:\n%s" % said.getvalue().rstrip(), file=sys.stderr)
        return 2
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
