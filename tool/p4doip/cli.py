"""p4 — read-only DoIP discovery tools for the Polestar 4. See README.md."""
import argparse
import collections
import contextlib
import csv
import dataclasses
import datetime
import functools
import glob
import itertools
import json
import math
import os
import re
import signal
import statistics
import struct
import sys
import time
from typing import Any, Callable, Generator, NoReturn

import yaml

from . import __version__, analysis, census, decode, doipudp, faults, hazards, identity, relate, sessions, store, survey
from .client import (NACK_UNKNOWN_TARGET, ActivationRefused, BlockedRead, CautionedRead, ConnectionLost, DoIP, FunctionalTarget,
                     Lanes, Result, blocked_reason, caution_reason, is_functional, is_transient, nrc_name, split_reply)
from .privacy import MASKED_DIDS  # noqa: F401 - re-exported (see below)
from .privacy import FAILURE_TEXT, KEY_FILE, PARTLY_PRIVATE, PRIVATE_KEYS, UNRELATED_ELSEWHERE, decodes_to_identifier, export_value, hidden_note, hides_text, identifier_key, mask, partly_private, private_key, readable_runs, readable_text, screen_change, screen_partly, screen_value, stand_in_key, stored_value, withheld_key

IDENTITY_DIDS = [0xF180, 0xF181, 0xF182, 0xF183, 0xF184, 0xF186, 0xF187, 0xF188, 0xF189, 0xF18A, 0xF18B,
                 0xF18C, 0xF18E, 0xF18F, 0xF191, 0xF192, 0xF193, 0xF194, 0xF195, 0xF196, 0xF197, 0xF198,
                 0xF199, 0xF19D,
                 0xF120, 0xF121, 0xF125, 0xF12A, 0xF12B, 0xF12E,
                 0xF1A0, 0xF1A1, 0xF1A5, 0xF1AA, 0xF1AB, 0xF1AE,
                 0xE103, 0xD0B5, 0xDD00, 0xDD01, 0xDD02, 0xDD0A, 0xD134]
# F182/F183/F18E/F18F are probes: defined by ISO 14229-1:2020 but not yet seen answering on this car
# (docs/did-identity.md). E103 (traceability) and D0B5 are identification-adjacent; see catalogue/dids.yaml.
# F190 (VIN) is deliberately not probed: it is masked and carries no identification value. It can still be
# read with `./p4 read MODULE:F190` (recorded as zeros). IDENTITY_SKIP documents the exclusion for the tests.
IDENTITY_SKIP = {0xF190}
# Ordered by where answers clustered on 2026-11-10 (8,192 DIDs, ~6 min at ~24/s). Those reads were
# not exhaustive, so an empty result here does not mean an empty module.
DEFAULT_RANGES = ("D900-DAFF,DD00-DDFF,ED00-EDFF,F100-F1FF,FD00-FEFF,D000-D2FF,E100-E5FF,EE00-EFFF,"
                  "4000-4AFF,2B00-2BFF,3000-30FF,9000-90FF,9800-98FF")
GATEWAY = 0x1001
USAGE_MODE_DID = 0xDD0A  # answers on every module seen so far; recorded so results from different car states can be told apart


# Masked DIDs and stored_value live in privacy.py; re-exported above so callers keep one import.


def hexint(s: str) -> int:
    return int(s, 16)


def add_json(parser) -> None:
    parser.add_argument("--json", action="store_true", help="machine-readable JSON output")


def parse_ranges(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        if not part.strip():
            continue  # empty spec (a watch-only sweep slot) means no DIDs; stray commas are tolerated
        a, _, b = part.partition("-")
        try:
            lo, hi = int(a, 16), int(b or a, 16)
        except ValueError:
            raise SystemExit("bad range %r: expected a hex DID or LO-HI, e.g. E37B or E300-E4FF" % part)
        if lo > hi or hi > 0xFFFF:
            raise SystemExit("bad range %r: LO must be <= HI and both <= FFFF" % part)
        out += range(lo, hi + 1)
    return out


def parse_dids_file(path: str) -> list[int]:
    """DIDs from a text file: one or more per line, spaces or commas, `#` comments, ranges allowed."""
    try:
        with open(path) as f:
            text = f.read()
    except OSError as e:
        raise SystemExit("cannot read %s: %s" % (path, e))
    tokens = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].replace(",", " ")
        tokens += line.split()
    if not tokens:
        raise SystemExit("%s: no DIDs found" % path)
    out: list[int] = []
    for tok in tokens:
        if "-" in tok:
            out += parse_ranges(tok)
        else:
            try:
                out.append(int(tok, 16))
            except ValueError:
                raise SystemExit("%s: bad DID %r" % (path, tok))
    seen: set[int] = set()
    uniq: list[int] = []
    for d in out:
        if d not in seen:
            seen.add(d)
            uniq.append(d)
    return uniq


def catalogue_modules() -> dict[int, str]:
    path = os.path.join(store.root(), "catalogue", "modules.yaml")
    if not os.path.exists(path):
        return {}
    import yaml
    with open(path) as f:
        return {int(m["addr"], 16): "%s (%s)" % (m.get("label", "?"), m.get("status", "?")) for m in yaml.safe_load(f)}


def targets(args) -> list[int]:
    """Module addresses from the command line; 'all' means every module in catalogue/modules.yaml."""
    out: list[int] = []
    for t in args.targets:
        out += sorted(catalogue_modules()) if t.lower() == "all" else [int(t, 16)]
    if not out:
        raise SystemExit("no modules given (and catalogue/modules.yaml is empty)")
    refuse_broadcast(out)
    return out


def refuse_broadcast(addrs) -> None:
    """Stop at the command line if any address is a broadcast one, before an earlier module in the list is read.
    The client refuses it too (FunctionalTarget); this only makes the refusal come first."""
    bad = [a for a in addrs if is_functional(a)]
    if bad:
        raise SystemExit("refusing %04X: a broadcast address reaches every module at once; name one module" % bad[0])


def connect(args, forever: bool = False, once: Callable[[], bool] = lambda: False) -> DoIP:
    """Connect, retrying while the gateway refuses us (it allows one tester at a time). `once` is asked
    after every failed try: true means no more."""
    c = DoIP(args.host, args.port, allow_caution=getattr(args, "allow_caution", False))
    attempt = 0
    while True:
        try:
            return c.connect()
        except (ConnectionLost, ActivationRefused) as e:
            attempt += 1
            if once() or (not forever and attempt > args.retries):
                raise SystemExit("cannot connect to %s: %s (is another diagnostic tool or another p4 still connected?)" % (args.host, e))
            print("%s connect failed (%s); retrying in %gs" % (store.now(), e, args.retry_wait), file=sys.stderr, flush=True)
            time.sleep(args.retry_wait)


class Link:
    """A connection that reconnects and repeats the request if the gateway drops it."""

    def __init__(self, args, on_send: Callable[[int, bytes], None] | None = None):
        self.args = args
        self.on_send = on_send  # DoIP.on_send, on every connection
        self.hurry = False  # being stopped: one try to reconnect, so the caller can finish within the stop time
        self.c = connect(args)
        self.c.on_send = on_send

    def do(self, method: str, *a, **kw):
        for _ in range(3):
            try:
                return getattr(self.c, method)(*a, **kw)
            except ConnectionLost as e:
                print("%s connection lost (%s); reconnecting" % (store.now(), e), file=sys.stderr, flush=True)
                self.c = connect(self.args, once=lambda: self.hurry)
                self.c.on_send = self.on_send
        raise SystemExit("the connection keeps dropping; giving up. Results so far are saved.")

    def close(self):
        self.c.close()


def printable(b: bytes) -> str:
    t = b.rstrip(b"\x00 ")
    return t.decode("ascii") if t and all(32 <= c < 127 for c in t) else ""


def on_screen(target: int, did: int, data: str) -> str:
    """A value just read, as it may be printed: a private reading shows only its length, one of which some bytes are private has zeros
    there. Masked DIDs are zeros already."""
    key = "%04X:%04X" % (target, did)
    return "[private, %d bytes]" % (len(data) // 2) if key in PRIVATE_KEYS else screen_partly(key, data)


def explain_nack(code: int, target: int) -> str:
    if code == NACK_UNKNOWN_TARGET:
        return "gateway NACK 03 for %04X: module address does not exist" % target
    return "gateway NACK %02X for %04X: not 'unknown address' — routing lost or module unreachable/asleep" % (code, target)


# -- commands -------------------------------------------------------------
def cmd_discover(args):
    """Physical TesterPresent to every address (broadcast addresses are skipped): finds modules a 1FFF broadcast would miss."""
    out = os.path.join(store.run_dir(), "discover.jsonl")
    link = Link(args)
    store.append_jsonl(out, {"run": store.stamp(), "start": "%04X" % args.start, "end": "%04X" % args.end})
    present, silent = [], []
    skipped = 0
    odd_nacks: dict[int, int] = {}
    for addr in range(args.start, args.end + 1):
        if is_functional(addr):
            skipped += 1  # a broadcast address is not a module; the client refuses it
            continue
        r = link.do("tester_present", addr, args.timeout)
        if r.status in ("ok", "nrc"):
            present.append(addr)
        elif r.status == "timeout":
            silent.append(addr)
        elif r.code != NACK_UNKNOWN_TARGET:
            odd_nacks[r.code] = odd_nacks.get(r.code, 0) + 1
        if not (r.status == "nack" and r.code == NACK_UNKNOWN_TARGET):
            store.append_jsonl(out, {"t": store.stamp(), "tgt": "%04X" % addr, "status": r.status,
                                     "code": None if r.code is None else "%02X" % r.code})
    link.close()
    known = catalogue_modules()
    print("answering: %d  silent (no NACK, no answer): %d" % (len(present), len(silent)))
    if skipped:
        print("skipped %d broadcast address(es) in the range (not modules; never sent to)" % skipped)
        store.append_jsonl(out, {"t": store.stamp(), "skipped_broadcast": skipped})
    for addr in present:
        print("  %04X %s" % (addr, known.get(addr, "** not in catalogue/modules.yaml **")))
    for addr in silent:
        print("  %04X silent %s" % (addr, known.get(addr, "")))
    for code, n in sorted(odd_nacks.items()):
        print("WARNING: %d addresses got gateway NACK %02X (not 'unknown address'); this census is not reliable" % (n, code))
    missing = sorted(a for a in known if args.start <= a <= args.end and a not in present)
    if missing:
        print("in catalogue but not answering: " + " ".join("%04X" % a for a in missing))


def cmd_identify(args):
    link = Link(args)
    for tgt in targets(args):
        res = {}
        for did in IDENTITY_DIDS:
            r = link.do("read_did", tgt, did)
            if r.status == "ok":
                res["%04X" % did] = stored_value(did, r.payload, tgt)
                print("%04X %04X %s %s" % (tgt, did, res["%04X" % did],
                                           "" if hides_text(did) else printable(r.payload)))
        if not res:
            print("%04X: no identity DIDs answered (nothing written)" % tgt)
            continue
        with open(os.path.join(store.run_dir(), "identify-%04X.json" % tgt), "w") as f:
            json.dump(res, f, indent=1, sort_keys=True)
    link.close()


def cmd_whois(args):
    """One-shot profile of a module: usage mode, every identity DID that answers, DTC counts and the closest
    cousins in docs/did-map.csv. Masked DIDs (VIN, serials) are shown as zeros with no text."""
    tgt = args.target
    link = Link(args)
    tp = link.do("tester_present", tgt)
    if tp.status == "nack":
        raise SystemExit(explain_nack(tp.code, tgt))
    mode = link.do("read_did", tgt, USAGE_MODE_DID)
    names = decode.load_dids()
    doc = {"module": "%04X" % tgt,
           "usage_mode": mode.payload.hex() if mode.status == "ok" else mode.text(), "identity": [], "dtc": {},
           "similar": []}
    say = (lambda *a, **k: None) if getattr(args, "json", False) else print
    say("%04X: usage mode %s" % (tgt, doc["usage_mode"]))
    for did in IDENTITY_DIDS:
        r = link.do("read_did", tgt, did)
        if r.status != "ok":
            continue
        text = "" if hides_text(did) else printable(r.payload)
        doc["identity"].append({"did": "%04X" % did, "name": names.get(did, {}).get("name", "?"),
                                "data": stored_value(did, r.payload, tgt), "text": text})
        say("  %04X %-40s %s%s" % (did, doc["identity"][-1]["name"], doc["identity"][-1]["data"],
                                   "  " + text if text else ""))
    for kind, req in (("stored", b"\x19\x02\xff"), ("supported", b"\x19\x0a")):
        r = link.do("request", tgt, req, 3.0)
        if r.status == "ok":
            n = len(dtc_records(r.data))
            doc["dtc"][kind] = {"count": n}
            say("  %s DTCs: %d" % (kind, n))
        else:
            doc["dtc"][kind] = {"error": r.text()}
            say("  %s DTCs: %s" % (kind, r.text()))
    map_path = os.path.join(store.root(), "docs", "did-map.csv")
    rows = load_didmap().get("%04X" % tgt, []) if os.path.exists(map_path) else []
    if any(status == "ok" for _, status, _ in rows):
        for score, m, shared, only in similar_scores(tgt)[:3]:
            doc["similar"].append({"module": m, "score": round(score, 4), "shared": shared, "only_here": only})
            say("  similar: %s  %.2f  %d shared, %d only-here" % (m, score, shared, only))
    else:
        say("  not in did-map yet: run ./p4 scan %04X to fingerprint it" % tgt)
    link.close()
    if getattr(args, "json", False):
        print(json.dumps(doc, indent=1, sort_keys=True))


ADAPT_AFTER = 20        # consecutive silent DIDs before --adaptive-timeout shortens the read timeout
ADAPT_PROBE_EVERY = 50  # while shortened, every Nth DID still gets the full timeout as a probe


class AdaptiveTimeout:
    """Opt-in scan speed-up for long silent ranges (--adaptive-timeout).

    After ADAPT_AFTER consecutive timeouts the per-DID timeout drops to 40% of --timeout (at least 0.2 s);
    every ADAPT_PROBE_EVERYth DID scanned in that state still gets the full timeout, so a slow-but-alive
    module is not misrecorded as silent. Any non-timeout answer restores the full timeout. Nothing is
    recorded differently: timeouts are held and settled exactly as before."""

    def __init__(self, full: float):
        self.full = full
        self.short = max(0.2, full * 0.4)
        self.silent = 0    # consecutive timeouts so far
        self.probed = 0    # DIDs attempted at the short timeout since that state began

    def next(self) -> float:
        """Timeout for the next read."""
        if self.silent < ADAPT_AFTER:
            return self.full
        self.probed += 1
        return self.full if self.probed % ADAPT_PROBE_EVERY == 0 else self.short

    def seen(self, status: str) -> None:
        if status == "timeout":
            self.silent += 1
        else:  # ok, NRC, NACK: the module answered, so start over at the full timeout
            self.silent = self.probed = 0


RETRY_ATTEMPTS = 3


# A scan is written as a generator that yields what it needs and is sent the answer, so that one scan (drive) and two at
# the same time (drive_pair) run the same code. It yields ("read_did", module, DID[, timeout]) or ("tester_present", module),
# sent back a Result; ("sleep", seconds), sent back nothing; ("gateway",), sent back the gateway's address.
Steps = Generator[tuple, Any, Any]


def drive(link: "Link", steps: Steps) -> Any:
    """Run one scan on its own connection. What the link raises, and a stop, is raised inside the scan at that step."""
    value: Any = None
    error: BaseException | None = None
    while True:
        try:
            if error is not None:
                e, error = error, None
                ask = steps.throw(e)
            else:
                ask = steps.send(value)
            value = None
            if ask[0] == "sleep":
                time.sleep(ask[1])
            elif ask[0] == "gateway":
                value = link.c.gateway or GATEWAY
            else:
                value = link.do(*ask)
        except StopIteration as e:
            return e.value
        except BaseException as e:
            if steps.gi_frame is None:  # the scan itself ended with this
                raise
            error = e


def read_with_retry(target: int, did: int, timeout: float) -> Steps:
    """Read one DID, retrying a transient NRC (busy / sequence error) a couple of times before recording it."""
    r = yield "read_did", target, did, timeout
    tries = 1
    while r.status == "nrc" and is_transient(r.code) and tries < RETRY_ATTEMPTS:
        yield "sleep", 0.2 * tries
        r = yield "read_did", target, did, timeout
        tries += 1
    return r


def not_late(target: int, did: int, timeout: float, r: Result) -> Steps:
    """A refusal names no DID, so one that follows an unanswered read may be that read's, come late. A TesterPresent
    answer is waited for, which throws away whatever was still on its way, and the DID is asked again."""
    if r.status == "nrc":
        yield "tester_present", target
        r = yield from read_with_retry(target, did, timeout)
    return r


def scan_todo(args, target: int, dids: list[int], paced: float | None) -> tuple[list[int], str]:
    """Which of `dids` a scan reads, and the file it writes: skips DIDs already answered in any earlier run, blocked and
    caution ones, recorded hazards and suspects and, with --skip-silent-after, recently silent ones."""
    scans = store.load_scans(target)
    hazards = {d for d, r in scans.items() if r["status"] == "hazard"}  # never read again, even with --rescan
    done = store.done_dids(scans, rescan=getattr(args, "rescan", False),
                           skip_silent_after=getattr(args, "skip_silent_after", None), paced=paced is not None)
    if paced is None:
        extended = store.xscan_suspects(target) - hazards
        for d in sorted(extended & set(dids)):
            print("skipping %04X: suspect (recorded by xscan); only a scan with --paced and --rescan reads it again" % d, file=sys.stderr, flush=True)
        done |= extended
    for d in sorted(hazards & set(dids)):
        print("skipping %04X: recorded as a hazard (%s)" % (d, scans[d].get("why", "")), file=sys.stderr, flush=True)
    if paced is None:
        for d in sorted(d for d in dids if d in scans and scans[d]["status"] == "suspect" and d not in extended):
            print("skipping %04X: suspect (%s); only a --paced scan reads it again" % (d, scans[d].get("why", "")),
                  file=sys.stderr, flush=True)
    todo = [d for d in dids if d not in done]
    for d in [d for d in todo if blocked_reason(target, d)]:
        print("skipping %s" % blocked_reason(target, d), file=sys.stderr, flush=True)
        todo.remove(d)
    path = store.scan_path(target)
    print("%04X: %d DIDs to try (%d already answered in earlier runs) -> %s" % (target, len(todo), len(dids) - len(todo), path),
          file=sys.stderr, flush=True)
    if not todo:
        return todo, path
    if paced is not None:
        args.allow_caution = True  # careful mode is the designed way to test a caution DID one at a time
    elif not getattr(args, "allow_caution", False):
        for d in [d for d in todo if caution_reason(target, d)]:
            print("skipping %s (use --allow-caution or a paced scan to try it)" % caution_reason(target, d),
                  file=sys.stderr, flush=True)
            todo.remove(d)
    return todo, path


def scan_core(args, target: int, dids: list[int], paced: float | None, timeout: float) -> int:
    """The scan proper, shared by cmd_scan and cmd_sweep: read what scan_todo leaves into runs/<date>/scan-<TGT>.jsonl.
    Transient NRCs are retried in-process and never settle a DID."""
    todo, path = scan_todo(args, target, dids, paced)
    if not todo:
        return 0
    if paced is not None:
        link = Link(args)
        drive(link, scan_open(args, target, path, paced, timeout))
        return paced_scan(args, target, link, todo, path, paced, timeout)
    return scan_alone(args, target, todo, path, timeout)


def scan_alone(args, target: int, todo: list[int], path: str, timeout: float) -> int:
    """The normal scan of one module on a connection of its own."""
    sent: set[int] = set()

    def on_send(tgt: int, uds: bytes) -> None:
        if tgt == target and uds[0] == 0x22:
            sent.add(int.from_bytes(uds[1:3], "big"))
    link = Link(args, on_send)
    ok = drive(link, scan_steps(args, target, todo, path, timeout, sent))
    link.close()
    return ok


@dataclasses.dataclass
class Beside:
    """The module scanned at the same time: when this one goes silent, one of the other's reads may be the cause."""
    target: int
    dids: list[int] = dataclasses.field(default_factory=list)  # sent to it since this module's last answer, and the one before

    def note(self) -> str:
        if not self.dids:
            return ""
        names = ["%04X" % d for d in self.dids]
        said = " ".join(names) if len(names) <= 8 else "%s to %s, %d reads" % (names[0], names[-1], len(names))
        return "; %04X was read at the same time (%s), which may be the cause" % (self.target, said)


def scan_open(args, target: int, path: str, paced: float | None, timeout: float, beside: Beside | None = None) -> Steps:
    """The start of every scan: the usage mode, and the run's header line."""
    mode = yield "read_did", target, USAGE_MODE_DID
    if mode.status == "nack":
        raise SystemExit(explain_nack(mode.code, target))
    store.append_jsonl(path, {"v": 2, "tool": __version__, "commit": os.environ.get("P4_COMMIT", ""),
                              "run": store.stamp(), "usage_mode": mode.payload.hex() if mode.status == "ok" else mode.text(),
                              **({"beside": "%04X" % beside.target} if beside else {}),
                              "timeout": timeout, "skip_silent_after": getattr(args, "skip_silent_after", None),
                              "paced": paced, "rescan": bool(getattr(args, "rescan", False)),
                              "adaptive_timeout": bool(getattr(args, "adaptive_timeout", False))})
    return mode


def scan_steps(args, target: int, todo: list[int], path: str, timeout: float, sent: set[int],
               beside: Beside | None = None) -> Steps:
    """The normal (not paced) scan of one module, as steps for drive or drive_pair. Returns how many DIDs answered OK.
    Whoever runs it adds each DID to `sent` as its read goes out."""
    names = decode.load_dids() if getattr(args, "names", False) else {}
    mode = yield from scan_open(args, target, path, None, timeout, beside)
    adapt = AdaptiveTimeout(timeout) if getattr(args, "adaptive_timeout", False) else None
    ok = 0
    held: list[dict] = []  # timeouts not yet proven to come from a live module
    answered = mode.status in ("ok", "nrc")  # the module has answered something in this run

    def alive(addr: int) -> Steps:  # three tries, as in the careful scan: one lost reply must not decide it
        for _ in range(3):
            if (yield "tester_present", addr).status in ("ok", "nrc"):
                return True
        return False

    def gateway_alive() -> Steps:
        try:
            return (yield from alive((yield ("gateway",))))
        except SystemExit:  # no reconnecting any more: the car is gone, not just the module
            return False

    def settle_held(at_did: int, inflight: dict | None = None, dropped: bool = False) -> Steps:
        """inflight: the held read that was cut short by a stop. Never a timeout (it had no time to answer), but a
        suspect with the rest if the module is found silent. A read leaves `held` once it is written, so a settling
        that was interrupted can be done again. dropped: the connection went on every try of that read, which for the
        gateway itself counts against the read even when it answers again."""
        if not held:
            return
        own = answered and target == (yield ("gateway",))
        try:
            up = yield from alive(target)
        except SystemExit:  # the link gave up: for the gateway, one more way of going quiet
            if not own:
                raise
            up = False
        if up:
            while held:
                if held[0] is not inflight:
                    store.append_jsonl(path, held[0])
                elif own and dropped:
                    store.append_jsonl(path, {**held[0], "status": "suspect", **store.TEST_ALONE})
                    print("%04X is the gateway and dropped the connection each time DID %s was read. It is recorded as suspect. Test it on "
                          "its own with the car kept awake: %s" % (target, held[0]["did"], store.alone_command(target, [held[0]["did"]])),
                          file=sys.stderr, flush=True)
                del held[0]
            return
        other = beside.note() if beside else ""
        if own:
            # The gateway itself, which answered earlier in this run: nothing is left to ask whether the car is there.
            n, asked = len(held), [h["did"] for h in held]
            while held:
                rec = held[0]
                store.append_jsonl(path, {"t": rec["t"], "tgt": rec["tgt"], "did": rec["did"], "status": "suspect", **store.TEST_ALONE})
                del held[0]
            raise SystemExit("%04X is the gateway and stopped answering near DID %04X: one of the last %d reads, or the car asleep or the "
                             "connection%s. They are recorded as suspect. Test them one at a time with the car kept awake: %s"
                             % (target, at_did, n, other, store.alone_command(target, asked)))
        if answered and (yield from gateway_alive()):
            # The module answered earlier in this run and the gateway is still there, so the car did not just go to
            # sleep: one of the reads it failed to answer may be what silenced it (the first, or a later one if the
            # first was merely ignored). Mark them all, so a re-run sends none of them again (1301:EE13 was read
            # twice this way on 2026-11-11); a careful scan sorts the innocent ones out.
            n, dids_ = len(held), " ".join(h["did"] for h in held)
            while held:
                rec = held[0]
                store.append_jsonl(path, {"t": rec["t"], "tgt": rec["tgt"], "did": rec["did"], "status": "suspect",
                                          "why": "%04X stopped answering at or just after this read; the gateway still answered%s"
                                                 % (target, other)})
                del held[0]
            raise SystemExit("%04X stopped answering near DID %04X. The last %d reads (%s) are recorded as suspect: a re-run "
                             "skips them and only --paced reads them again%s." % (target, at_did, n, dids_, other))
        n = len(held)
        held.clear()
        raise SystemExit("%04X stopped answering near DID %04X; the last %d timeouts were not recorded%s. Re-run to resume."
                         % (target, at_did, n, other))

    start = time.monotonic()
    cut: dict | None = None
    silent = False  # the read before this one went unanswered
    try:
        for i, did in enumerate(todo, 1):
            tmo = adapt.next() if adapt else timeout
            sent.clear()
            cut = {"t": store.stamp(), "tgt": "%04X" % target, "did": "%04X" % did, "status": "timeout"}  # if stopped mid-read
            r = yield from read_with_retry(target, did, tmo)
            if silent:
                r = yield from not_late(target, did, tmo, r)
            silent = r.status == "timeout"
            cut = None
            rec: dict = {"t": store.stamp(), "tgt": "%04X" % target, "did": "%04X" % did, "status": r.status}
            if adapt:
                adapt.seen(r.status)
            if r.status == "nack":
                raise SystemExit(explain_nack(r.code or 0, target))
            if r.status == "timeout":
                held.append(rec)
                if len(held) >= 5:
                    yield from settle_held(did)
            else:
                answered = True
                for h in held:  # an answer proves the module was alive, so the timeouts before it are real
                    store.append_jsonl(path, h)
                held.clear()
                if r.status == "ok":
                    # F190 is the VIN: record that it answers, not its value (runs/ may be shared).
                    rec["data"] = stored_value(did, r.payload, target)
                    ok += 1
                    print("%04X %04X OK %s%s" % (target, did, on_screen(target, did, rec["data"]),
                                                 "  " + names[did].get("name", "") if did in names else ""), flush=True)
                else:
                    rec["code"] = "%02X" % (r.code or 0)
                    if is_transient(r.code):
                        rec["retryable"] = True
                store.append_jsonl(path, rec)
            if i % 500 == 0:
                rate = i / (time.monotonic() - start)
                print("  %d/%d, %d OK, %.0f/s, ~%.0f min left%s" % (i, len(todo), ok, rate, (len(todo) - i) / rate / 60, " (%04X)" % target if beside else ""),
                      file=sys.stderr, flush=True)
        yield from settle_held(todo[-1])
    except (KeyboardInterrupt, SystemExit) as why:
        # Stopped (Ctrl-C, docker stop, a gateway refusal, the link giving up) with unanswered reads still held: settle
        # them now, as real timeouts or as suspects, rather than drop them and send the same reads again next run.
        if cut is not None and int(cut["did"], 16) in sent:  # a read still waiting its turn cannot have silenced the module
            held.append(cut)
        if held:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            at_did = int(held[-1]["did"], 16)
            again = not isinstance(why, KeyboardInterrupt)  # the first Ctrl-C does not end the settling, a second does
            while True:
                try:
                    yield from settle_held(at_did, cut, isinstance(why, SystemExit) and not isinstance(why, OtherFailed))
                except KeyboardInterrupt:
                    if again:
                        again = False
                        continue
                except SystemExit as e:
                    if e.code:
                        print(e.code, file=sys.stderr, flush=True)
                break
            if held:
                print("%04X: %d unanswered reads were not recorded; re-run to resume" % (target, len(held)), file=sys.stderr, flush=True)
        raise
    print("%04X: %d new OK; %d known OK in total" % (target, ok, len(store.known_ok(target))))
    return ok


class OtherFailed(SystemExit):
    """Raised in a scan that has to stop because the scan beside it failed."""


@dataclasses.dataclass
class Lane:
    """One module's scan in drive_pair."""
    target: int
    steps: Steps
    sent: set[int]               # what scan_steps reads as `sent`
    beside: Beside
    ask: tuple | None = None     # the request it is waiting for (None: it sleeps, or has ended)
    losses: int = 0              # times the connection went while waiting for that request
    wake: float | None = None    # when its sleep ends
    stop: BaseException | None = None  # it has to stop, for this reason...
    told: bool = False           # ...and that has been raised in it
    ended: bool = False


def drive_pair(args, scans: list[tuple[int, Steps, set[int], Beside]]) -> None:
    """Run the scans of several modules at the same time over one connection, each with one request open at most and
    going on as soon as its own answer is there.

    When one scan ends on a fault (its module or the connection gave up) or the run is stopped, every scan stops and
    settles the reads it had open as a scan on its own does; one that is checking its module at that moment finishes the
    check first. The first fault is raised, any other is printed. A dropped connection is made again and the open requests
    are repeated, as Link does: at the third drop of one request the run gives up."""
    lanes_ = [Lane(*scan) for scan in scans]
    fault: BaseException | None = None
    failed = 0  # the module whose scan ended with it
    conn = connect(args)
    wire: Lanes

    def say(text: str) -> None:
        print(text, file=sys.stderr, flush=True)

    def on_send(tgt: int, uds: bytes) -> None:
        if uds[0] != 0x22:
            return
        did = int.from_bytes(uds[1:3], "big")
        for lane in lanes_:
            if lane.target == tgt:
                lane.sent.add(did)
            elif lane.beside.target == tgt:
                if did in lane.beside.dids:  # sent again: a retry, or after a dropped connection
                    lane.beside.dids.remove(did)
                lane.beside.dids.append(did)

    def answered(lane: Lane) -> None:
        """The module works, so of the other's reads only the last one sent can still silence it, and none once that scan ended."""
        other = [x for x in lanes_ if x.target == lane.beside.target and not x.ended]
        del lane.beside.dids[:-1 if other else None]

    def ended(lane: Lane, e: BaseException | None) -> None:
        nonlocal fault, failed
        lane.ended = True
        if e is None or e is fault:
            return
        if fault is None:
            fault, failed = e, lane.target
        elif isinstance(e, OtherFailed):
            say("%04X: stopped because %04X failed; re-run to resume" % (lane.target, failed))
        elif isinstance(e, KeyboardInterrupt):
            say("%04X: stopped; re-run to resume" % lane.target)
        else:
            say("%04X: %s" % (lane.target, e if str(e) else repr(e)))

    def step(lane: Lane, value: Any = None, error: BaseException | None = None) -> None:
        """Give a scan its answer (or raise `error` in it) and take its next request."""
        lane.ask = lane.wake = None
        lane.losses = 0
        while True:
            try:
                if error is not None:
                    e, error = error, None
                    ask = lane.steps.throw(e)
                else:
                    ask = lane.steps.send(value)
                value = None
                if lane.stop is not None and not lane.told and ask[0] in ("read_did", "sleep"):
                    lane.told, error = True, lane.stop  # its check is done
                elif ask[0] == "sleep":
                    lane.wake = time.monotonic() + ask[1]
                    return
                elif ask[0] == "gateway":
                    value = conn.gateway or GATEWAY
                else:
                    lane.ask = ask
                    getattr(wire, ask[0])(lane.target, *ask[1:])  # the guard may refuse it: nothing is sent then
                    return
            except StopIteration:
                ended(lane, None)
                return
            except BaseException as e:
                if lane.steps.gi_frame is None:  # the scan itself ended with this
                    ended(lane, e)
                    return
                wire.drop(lane.target)
                lane.ask = lane.wake = None
                error = e

    def stop(why: BaseException) -> None:
        """Raise `why` in every scan still running."""
        for lane in lanes_:
            if not lane.ended:
                lane.stop, lane.told = why, True
                wire.drop(lane.target)
                step(lane, error=why)

    def stop_others() -> None:
        """One scan has failed: the rest stop, but a module that is being checked (TesterPresent) is left to finish that."""
        for lane in lanes_:
            if not lane.ended and lane.stop is None:
                lane.stop = fault if isinstance(fault, KeyboardInterrupt) else OtherFailed()
                if lane.ask is None or lane.ask[0] != "tester_present":
                    lane.told = True
                    wire.drop(lane.target)
                    step(lane, error=lane.stop)

    def reconnect(lost: ConnectionLost) -> None:
        nonlocal conn, wire
        say("%s connection lost (%s); reconnecting" % (store.now(), lost))
        waiting = [x for x in lanes_ if x.ask is not None]
        for lane in waiting:
            lane.losses += 1
        conn.close()  # an interrupt may have cut an earlier try short; the gateway takes one tester
        conn = connect(args)
        conn.on_send = on_send
        wire = Lanes(conn)
        if any(x.losses >= 3 for x in waiting):
            raise SystemExit("the connection keeps dropping; giving up. Results so far are saved.")
        for lane in waiting:
            assert lane.ask is not None
            getattr(wire, lane.ask[0])(lane.target, *lane.ask[1:])

    conn.on_send = on_send
    wire = Lanes(conn)
    begun = 0
    lost: ConnectionLost | None = None
    interrupt: KeyboardInterrupt | None = None
    try:
        while begun < len(lanes_) or not all(lane.ended for lane in lanes_):
            try:  # an interrupt may land on any of these lines: each can be run again
                if interrupt is not None:
                    why, interrupt = interrupt, None
                    stop(why)
                    continue
                if fault is not None:
                    stop_others()
                if lost is not None:
                    try:
                        reconnect(lost)
                    except SystemExit as gone:  # every scan hears of it, also one that is settling: it can no longer ask
                        lost = None
                        stop(gone)
                        continue
                    lost = None
                if begun < len(lanes_):
                    begun += 1
                    step(lanes_[begun - 1])
                    continue
                if all(lane.ended for lane in lanes_):
                    break
                got = wire.next(min((x.wake for x in lanes_ if x.wake is not None), default=None))
                if got is not None:
                    lane = next(x for x in lanes_ if x.target == got[0])
                    if got[1].status in ("ok", "nrc") and lane.ask is not None and lane.ask[1] == lane.target:
                        answered(lane)
                    step(lane, got[1])
                for lane in lanes_:
                    if lane.wake is not None and lane.wake <= time.monotonic():
                        step(lane)
            except KeyboardInterrupt as e:
                interrupt = e
            except ConnectionLost as e:
                lost = e
    finally:
        conn.close()
    if fault is not None:
        raise fault


PAIR_SCAN_NEVER = {0x1301: "a read can knock it off the network", 0x1344: "it drops reads and went silent after a request test",
                   0x1251: "it has caution DIDs"}  # not scanned beside another module


def cmd_scan(args):
    """Try a list of DIDs on one module, or on two at the same time with --beside. DIDs with a definite answer (OK or
    NRC) in any earlier run are skipped."""
    if args.beside is not None:
        for on, flag in ((args.paced is not None, "--paced"), (args.adaptive_timeout, "--adaptive-timeout"),
                         (getattr(args, "allow_caution", False), "--allow-caution")):
            if on:
                raise SystemExit("--beside is for the normal scan only: not with %s" % flag)
        refuse_broadcast([args.target, args.beside])
        if args.beside == args.target:
            raise SystemExit("--beside needs a second module, not %04X again" % args.target)
        for tgt in (args.target, args.beside):
            if tgt in PAIR_SCAN_NEVER:
                raise SystemExit("%04X is not scanned beside another module: %s" % (tgt, PAIR_SCAN_NEVER[tgt]))
    if args.adaptive_timeout and args.paced is not None:
        raise SystemExit("--adaptive-timeout only applies to the normal scan; paced scans never adapt")
    if args.dids_file and args.like is not None:
        raise SystemExit("give --dids-file or --like, not both")
    if args.dids_file:
        dids = parse_dids_file(args.dids_file)
    elif args.like is not None:
        dids = store.known_ok(args.like, getattr(args, "allow_caution", False))
        if not dids:
            raise SystemExit("no recorded OK DIDs for %04X to copy" % args.like)
    else:
        dids = parse_ranges(args.ranges)

    def stop_on_term(*_):
        raise KeyboardInterrupt  # docker stop: let the scan settle the reads it has not yet accounted for
    signal.signal(signal.SIGTERM, stop_on_term)
    if args.beside is None:
        scan_core(args, args.target, dids, args.paced, args.timeout)
        return
    left = [(tgt, *scan_todo(args, tgt, dids, None)) for tgt in (args.target, args.beside)]
    left = [x for x in left if x[1]]
    if len(left) == 1:  # nothing to read on the other: an ordinary scan
        tgt, todo, path = left[0]
        scan_alone(args, tgt, todo, path, args.timeout)
    elif left:
        scans = []
        for (tgt, todo, path), other in zip(left, (left[1][0], left[0][0]), strict=True):
            sent: set[int] = set()
            beside = Beside(other)
            scans.append((tgt, scan_steps(args, tgt, todo, path, args.timeout, sent, beside), sent, beside))
        drive_pair(args, scans)


INTERRUPT_WAIT = 1.5  # s of a careful scan's pause still sat out after an interrupt, before the module check


SESSION_DID = 0xF186        # active diagnostic session: 01 default, 03 extended (docs/did-identity.md)
PARK_GEAR = (0x1601, 0xE4A9)  # selected gear, 00 = P (catalogue: selected_gear, C)
XSCAN_BLOCK = 100           # DIDs read between checks that the module is still in the extended session
XSCAN_MAX_LOSSES = 3        # times the session may be found lost and entered again before the scan gives up
XSCAN_SILENT = 5            # unanswered reads in a row before the module is checked
XSCAN_PARK_S = 10.0         # longest the scan reads on without checking that the car is still in Park
XSCAN_LATE_S = 5.0          # longest wait for F186 to show a change of session the module accepted (1650 shows it late, 2026-12-28)
XSCAN_STOPS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)  # docker stop, Ctrl-C, a closed terminal
XSCAN_SNAP_MIN = 3          # --snapshot-check: fewer answered DIDs than this cannot stand in for the fault code list
XSCAN_SNAP_HURRY = 100      # --snapshot-check: DIDs read after a scan that was stopped (the container has 30 s to end)


def xscan_path(target: int) -> str:
    """Not scan-<TGT>.jsonl on purpose: exports and reports do not pick this file up, and the DID map marks its rows `extended`."""
    return os.path.join(store.run_dir(), "ext-%04X.jsonl" % target)


def warn_never_left(target: int) -> None:
    """A run that was killed or lost power records an `enter` and no `leave`: said at the module's next extended scan."""
    files = sorted(glob.glob(os.path.join(store.root(), "runs", "*", "ext-%04X.jsonl" % target)))
    if not files:
        return
    events = [r.get("event") for r in store.read_jsonl(files[-1]) if r.get("event") in ("enter", "leave")]
    if events and events[-1] == "enter":
        print("NOTE: an earlier extended scan of %04X (%s) entered the session and never recorded leaving it: it was "
              "killed or lost power. The block it was reading was not recorded; check the fault codes with ./p4 dtc %04X."
              % (target, os.path.relpath(files[-1], store.root()), target), file=sys.stderr, flush=True)


def cmd_xscan(args):
    """Scan one listed module in the extended diagnostic session and compare with its default-session scan.

    Order: the car must read Park and the module must report the default session; its fault codes are saved;
    10 03 is sent and the session DID must then read 03; DIDs are read in blocks, and a block is kept only if
    the session DID still reads 03 after it; at the end, and on any stop, 10 01 is sent and the fault codes are
    read again and compared. Results go to runs/<date>/ext-<TGT>.jsonl.

    --snapshot-check: also read every DID the module is known to answer, before and after. Where its stored fault
    code list did not come before the scan (no service 19, a list too long, no answer), that comparison stands in as
    the check. A list that came before and not after is a problem either way.
    --twin MODULE: the same unit's other address; its fault code lists are read before and after as well."""
    target = args.target
    twin = getattr(args, "twin", None)
    snap_check = getattr(args, "snapshot_check", False)
    refuse_broadcast([target] + ([twin] if twin is not None else []))
    if twin == target:
        raise SystemExit("--twin names the other address of the same unit, not %04X again" % target)
    why = sessions.refusal(target)
    if why:
        raise SystemExit("refusing: %s" % why)
    path = xscan_path(target)
    warn_never_left(target)
    old = store.read_jsonl(path) if os.path.exists(path) else []
    done = set() if args.rescan else {int(r["did"], 16) for r in old if "did" in r and r.get("status") != "timeout" and r.get("test") != "alone"}
    # Never read again, on any day and even with --rescan: DIDs after which this module went silent in an earlier
    # extended scan, and hazards or suspects recorded by the ordinary scans.
    # The exception: one marked to be tested on its own is read again once that test has had an answer.
    never = {d for d, r in store.load_scans(target).items() if r["status"] in ("hazard", "suspect")}
    waiting = store.xscan_suspects(target)
    for p in glob.glob(os.path.join(store.root(), "runs", "*", "ext-%04X.jsonl" % target)):
        for r in store.read_jsonl(p):
            if r.get("status") == "suspect" and (r.get("test") != "alone" or int(r["did"], 16) in waiting):
                never.add(int(r["did"], 16))
    todo = []
    for d in parse_ranges(args.ranges):
        if d in done or d == SESSION_DID:
            continue
        if d in never:
            print("skipping %04X: recorded as a hazard or suspect on this module" % d, file=sys.stderr)
            continue
        hazard = blocked_reason(target, d) or caution_reason(target, d)
        if hazard:
            print("skipping %s" % hazard, file=sys.stderr)
            continue
        todo.append(d)
    if not todo:
        print("%04X: nothing left to read in that range (use --rescan to read it again)" % target)
        xscan_summary(target, path)
        return
    # Not in the snapshot: hazards and suspects, and identifier or position DIDs (their values are not for saving).
    check_dids = [d for d in store.known_ok(target) if d not in never and d != SESSION_DID and not hides_text(d)
                  and not private_key("%04X:%04X" % (target, d))] if snap_check else []
    if snap_check and not check_dids:
        raise SystemExit("refusing: --snapshot-check needs DIDs %04X is known to answer, and none is on file (scan it first)" % target)

    def hurry(signum, frame) -> None:
        link.hurry = True

    def ignore_stops() -> None:
        """From here a stop only shortens the reconnecting: it must not cut the leaving short."""
        for sig in XSCAN_STOPS:
            signal.signal(sig, hurry)

    def on_stop(signum, frame):
        ignore_stops()
        link.hurry = True
        raise KeyboardInterrupt  # leave through the finally below, which sends 10 01

    link = Link(args)
    unseen = False  # 10 03 was not refused, and 03 has not been read since

    def read_twice(addr: int, did: int, direct: bool):
        """One more try after a lost or busy reply. `direct`: a dropped connection is raised, not hidden by a reconnect."""
        def read():
            return link.c.read_did(addr, did) if direct else link.do("read_did", addr, did)
        r = read()
        return r if r.status == "ok" else read()

    def session_byte(direct: bool = False) -> str:
        """The active session as hex, or the failure text."""
        nonlocal unseen
        r = read_twice(target, SESSION_DID, direct)
        if r.status == "ok" and r.payload == b"\x03":
            unseen = False
        return r.payload.hex() if r.status == "ok" else r.text()

    def settled_session(old: str) -> str:
        """The active session after an accepted request to leave session `old`. Asked again while the module still
        reads `old`; any other answer, or none, is returned as it is."""
        until = time.monotonic() + XSCAN_LATE_S
        now = session_byte()
        busy = Result("nrc", code=0x21).text()
        while now in (old, busy) and time.monotonic() < until:
            time.sleep(0.2)
            now = session_byte()
        return now

    def dtcs(addr: int = target) -> dict[str, str]:
        out = {}
        for kind, req in (("stored", b"\x19\x02\xff"), ("supported", b"\x19\x0a")):
            r = link.do("request", addr, req, 3.0)
            out[kind] = r.data.hex() if r.status == "ok" else r.text()
        return out

    snap_cut = False  # the last snapshot was cut short by a stop: only the DIDs it holds were asked
    snap_silent = False  # the last snapshot ended on three unanswered in a row

    def snapshot(dids: list[int]) -> dict[str, str]:
        """One read of each of these DIDs the module is known to answer (two tries each), default session. Ends early
        after three unanswered in a row: the module is not answering, and the rest then counts as not read. Once a stop
        has been asked for it reads no more than XSCAN_SNAP_HURRY of them."""
        nonlocal snap_cut, snap_silent
        out: dict[str, str] = {}
        silent = 0
        snap_cut = snap_silent = False
        for did in dids:
            if link.hurry and len(out) >= XSCAN_SNAP_HURRY:
                snap_cut = True
                break
            r = read_twice(target, did, False)
            out["%04X" % did] = stored_value(did, r.payload, target) if r.status == "ok" else r.text()
            silent = silent + 1 if r.status == "timeout" else 0
            if silent >= 3:
                snap_silent = True
                break
        return out

    def event(what: str, **more) -> None:
        store.append_jsonl(path, {"t": store.stamp(), "tgt": "%04X" % target, "event": what, **more})

    parked = 0.0  # when the car last read Park

    def need_park(direct: bool = False) -> None:
        nonlocal parked
        gear = read_twice(*PARK_GEAR, direct)  # twice: one lost reply must not end a long scan
        if gear.status != "ok" or gear.payload != b"\x00":
            raise SystemExit("refusing: the car does not read Park (%04X:%04X %s). Extended-session scans are parked only."
                             % (PARK_GEAR[0], PARK_GEAR[1], gear.text()))
        parked = time.monotonic()

    need_park()
    was = session_byte()
    if was != "01":
        raise SystemExit("refusing: %04X:%04X reads %s, not 01; the session cannot be checked on this module"
                         % (target, SESSION_DID, was))
    mode = link.do("read_did", target, USAGE_MODE_DID)
    before = dtcs()
    snap_before = snapshot(check_dids) if snap_check else {}
    snap_read = sum(1 for v in snap_before.values() if xscan_value(v))
    if before["stored"][:2] != "59":
        if not snap_check:
            raise SystemExit("refusing: the stored fault codes of %04X could not be read first (%s), so a change could not be seen"
                             % (target, before["stored"]))
        if snap_read < XSCAN_SNAP_MIN or snap_read * 4 < len(check_dids) * 3:
            raise SystemExit("refusing: the stored fault codes of %04X could not be read first (%s) and only %d of its %d known "
                             "DIDs answered, too few to stand in as the check"
                             % (target, before["stored"], snap_read, len(check_dids)))
    if snap_silent:
        raise SystemExit("refusing: %04X left three of its known DIDs in a row unanswered in the snapshot before the scan; "
                         "no session request was sent. Check that the module still answers before any further read." % target)
    twin_before = dtcs(twin) if twin is not None else {}
    if twin is not None and twin_before["stored"][:2] != "59":
        raise SystemExit("refusing: the stored fault codes of %04X (the other address of %04X) could not be read first (%s), "
                         "so a change could not be seen" % (twin, target, twin_before["stored"]))
    head = {"v": 1, "tool": __version__, "commit": os.environ.get("P4_COMMIT", ""), "run": store.stamp(),
            "session": "extended", "usage_mode": mode.payload.hex() if mode.status == "ok" else mode.text(),
            "timeout": args.timeout, "dtc_before": before}
    if snap_check:
        head["snapshot_before"] = snap_before
    if twin is not None:
        head.update(twin="%04X" % twin, twin_dtc_before=twin_before)
    store.append_jsonl(path, head)
    entered = False
    pending = 0.0  # until then a 10 03 whose effect has not been seen may still take the module into the session
    ok = losses = busy = i = 0
    lost_at = -1
    problems: list[str] = []
    not_given: list[str] = []
    checked: list[str] = []  # what the closing line may say was compared
    start = time.monotonic()

    def enter() -> None:
        nonlocal entered, pending, unseen
        need_park()  # again before every re-entry: a lost session can mean the car is in use
        entered = unseen = True  # from here the request may have reached the module, whatever happens to the answer
        pending = time.monotonic() + XSCAN_LATE_S
        try:
            r = link.c.session(target, True)  # sent once: a reconnect would send it again without a new Park check
        except ConnectionLost as e:
            pending = time.monotonic() + XSCAN_LATE_S
            raise SystemExit("the connection dropped while asking %04X for the extended session (%s)" % (target, e))
        pending = time.monotonic() + XSCAN_LATE_S  # again: the answer can take seconds itself ("response pending")
        if r.status == "nrc":
            pending, unseen = 0.0, False
        detail = {"data": r.data.hex()} if r.status == "ok" else {"code": "%02X" % r.code} if r.code is not None else {}
        event("enter", status=r.status, **detail)
        if r.status != "ok":
            name = " (%s)" % nrc_name(r.code) if r.status == "nrc" and r.code is not None else ""
            raise SystemExit("%04X did not enter the extended session: %s%s" % (target, r.text(), name))
        now = settled_session("01")
        if now == "03":
            pending = 0.0
        else:
            event("not-extended", session=now)
            raise SystemExit("%04X accepted 10 03 but %04X reads %s, not 03" % (target, SESSION_DID, now))

    def alive(addr: int, direct: bool = False) -> bool:
        """Three tries. `direct`: a dropped connection is raised, not hidden by a reconnect."""
        try:
            return any((link.c.tester_present(addr) if direct else link.do("tester_present", addr)).status in ("ok", "nrc")
                       for _ in range(3))
        except SystemExit:  # Link.do gave up reconnecting
            return False

    marked: list[str] = []  # DIDs recorded as to be tested on their own

    def once() -> str:
        return "xscan will not read them again" + (" until their own test has had an answer" if marked else "")

    def suspect(recs: list[dict], sure: bool = False) -> None:
        """`sure`: another module still answered. Without that, a silent gateway may be the car asleep or the link."""
        mark = store.TEST_ALONE if target == (link.c.gateway or GATEWAY) and not sure else {}
        if mark:
            marked.extend(q["did"] for q in recs if q["did"] not in marked)
        for q in recs:
            store.append_jsonl(path, {"t": q["t"], "tgt": q["tgt"], "did": q["did"], "status": "suspect", **mark})

    def latest(recs: list[dict]) -> list[dict]:
        """What may have caused a drop noticed now: the last answered read and every unanswered one after it."""
        n = len(recs)
        while n and recs[n - 1]["status"] == "timeout":
            n -= 1
        return recs[max(n - 1, 0):]

    def settle(recs: list[dict]) -> int:
        """blame(), and say so, where the message that ends the scan is about something else."""
        n = blame(recs)
        if n > 0:
            print("%04X stopped answering or left the session: %d reads of this block are recorded as suspect and %s"
                  % (target, n, once()), file=sys.stderr, flush=True)
        return n

    alone = False  # blame() could not tell a silenced gateway from a sleeping car

    def blame(recs: list[dict], extra: dict | None = None) -> int:
        """Record as suspect, never to be read again: the block's unanswered reads, every read answered just before one
        of them (a knockout can land a moment after the answer), the last read of the block, and `extra`. Only if the
        gateway still answers: otherwise the car went to sleep and no read is to blame. When the gateway itself is
        scanned nothing can tell the two apart, so its reads are recorded to be tested on their own. Other answers in
        the block were never checked against the session, so a later run reads them again."""
        nonlocal alone
        gateway = link.c.gateway or GATEWAY
        if not alive(PARK_GEAR[0] if target == gateway else gateway):  # scanning the gateway itself: ask another module
            if target != gateway:
                return -1
            alone = True
        suspects = [q for n, q in enumerate(recs) if q["status"] == "timeout" or n + 1 == len(recs)
                    or recs[n + 1]["status"] == "timeout"] + ([extra] if extra else [])
        suspect(suspects, sure=not alone and not marked)  # marked: its connection dropped, which may be the link
        return len(suspects)

    def gone_silent(recs: list[dict], did: int, extra: dict | None = None, what: str = "stopped answering") -> NoReturn:
        n = blame(recs, extra)
        if n < 0:
            raise SystemExit("the car stopped answering near DID %04X (the gateway too); the block in progress was not "
                             "recorded. Wake the car and run again to resume." % did)
        raise SystemExit("%04X %s near DID %04X in the extended session; %s. %d reads of this block "
                         "are recorded as suspect and %s; the rest of the block was not recorded. "
                         "Check the car before any further read."
                         % (target, what, did, "no other module answers either" if alone else "the gateway still answers", n, once()))

    old_stops = {sig: signal.getsignal(sig) for sig in XSCAN_STOPS}
    try:
        for sig, was_set in old_stops.items():
            if not (sig == signal.SIGHUP and was_set == signal.SIG_IGN):  # started with nohup: keep ignoring it
                signal.signal(sig, on_stop)
        enter()
        print("%04X: in the extended session; reading %d DIDs" % (target, len(todo)), file=sys.stderr, flush=True)
        while i < len(todo):
            block, recs, silent = todo[i:i + XSCAN_BLOCK], [], 0
            cur: dict | None = None  # the read in flight
            try:
                for did in block:
                    if time.monotonic() - parked > XSCAN_PARK_S:
                        try:
                            need_park(direct=True)
                        except SystemExit:
                            if recs and not alive(target):
                                settle(recs)
                            raise
                    rec: dict = {"t": store.stamp(), "tgt": "%04X" % target, "did": "%04X" % did, "status": "timeout"}
                    cur = rec
                    try:
                        r = link.c.read_did(target, did, args.timeout)  # sent once: never repeated after a dropped connection
                        if r.status == "nrc" and recs and recs[-1]["status"] == "timeout":  # may be that read's: see not_late
                            link.c.tester_present(target)
                            r = link.c.read_did(target, did, args.timeout)
                    except ConnectionLost as e:
                        # Recorded whatever the gateway does next: a read that drops the connection is never sent again.
                        # The drop may only be noticed one read later, so the read before it is recorded too.
                        suspect(latest(recs) + [rec])
                        cur = None
                        gone_silent(recs, did, None, "dropped the connection (%s; that read is recorded as suspect)" % e)
                    rec["status"] = r.status
                    if r.status == "nack":
                        store.append_jsonl(path, {**rec, "status": "suspect"})
                        cur = None
                        gone_silent(recs, did, None, "was refused by the gateway (%s; that read is recorded as suspect)"
                                    % explain_nack(r.code or 0, target))
                    if r.status == "ok":
                        rec["data"] = stored_value(did, r.payload, target)
                    elif r.status == "nrc":
                        rec["code"] = "%02X" % (r.code or 0)
                        if is_transient(r.code):
                            rec["busy"] = True  # not an answer, so not kept: a later run reads it again
                    recs.append(rec)
                    cur = None
                    silent = silent + 1 if r.status == "timeout" else 0
                    if silent >= XSCAN_SILENT:
                        if not alive(target, direct=True):
                            gone_silent(recs, did)
                        silent = 0
                now = session_byte(direct=True)
                unanswered = [q for q in recs if q["status"] == "timeout"]
                if now not in ("01", "03") and not alive(target):  # the session read itself went unanswered: silent, not "lost"
                    gone_silent(recs, block[-1])
            except ConnectionLost as e:  # during a check between reads: the last read may be the cause
                ignore_stops()
                suspect(latest(recs))  # recorded before anything else, whatever the gateway does next
                gone_silent(recs, int(recs[-1]["did"], 16) if recs else block[0], None, "dropped the connection (%s)" % e)
            except KeyboardInterrupt:
                # Stopped before the block was settled: if the module has gone silent, its reads must not be sent again.
                ignore_stops()
                if cur is not None:
                    recs.append({**cur, "status": "timeout"})  # cut short: it had no time to answer
                cut_short = any(q["status"] == "timeout" for q in recs)  # the read in flight too: it may be the cause
                try:
                    gone = bool(recs) and (not alive(target, direct=True)
                                           # It restarted. Only 01 as read says so: a lost or busy reply does not.
                                           or (cut_short and session_byte(direct=True) == "01"))
                    unsettled = gone and settle(recs) < 0 and cur is not None
                except ConnectionLost:  # the read in flight, or one just before it, may have dropped the connection
                    unsettled = True
                if unsettled:  # also when the gateway is gone, though the car may only be asleep
                    suspect(latest(recs))
                    print("%04X: stopped at DID %s with the connection or the gateway gone; the last reads are recorded as "
                          "suspect and %s" % (target, recs[-1]["did"], once()), file=sys.stderr, flush=True)
                raise
            if now == "03":
                for q in recs:
                    if q.get("busy"):
                        busy += 1
                        continue
                    store.append_jsonl(path, q)
                    if q["status"] == "ok":
                        ok += 1
                        print("%04X %s OK %s" % (target, q["did"], on_screen(target, int(q["did"], 16), q["data"])), flush=True)
                i += len(block)
                need_park()
                if (i // XSCAN_BLOCK) % 10 == 0 and i < len(todo):
                    rate = i / (time.monotonic() - start)
                    print("  %d/%d, %d OK, %.0f/s, ~%.0f min left" % (i, len(todo), ok, rate, (len(todo) - i) / rate / 60),
                          file=sys.stderr, flush=True)
                continue
            losses += 1
            event("session-lost", session=now, near="%04X" % block[0])
            span = "%04X-%04X" % (block[0], block[-1])
            if unanswered:
                # It answers again but is out of the session, and some reads in the block went unanswered: one of them
                # may have restarted it. Record them and stop; never repeat them.
                gone_silent(recs, block[-1], None, "left the extended session in block %s with %d reads unanswered (%04X reads %s)"
                            % (span, len(unanswered), SESSION_DID, now))
            if lost_at == i or losses > XSCAN_MAX_LOSSES:
                raise SystemExit("%04X left the extended session %s (%04X reads %s); giving up. The block was not recorded: "
                                 "one of its reads may be the cause, so scan it in smaller ranges."
                                 % (target, "twice in block " + span if lost_at == i else "%d times" % losses, SESSION_DID, now))
            lost_at = i
            print("%s %04X left the extended session in block %s (%s); entering again and repeating the block once"
                  % (store.now(), target, span, now), file=sys.stderr, flush=True)
            enter()
    finally:
        if marked:
            ignore_stops()  # a stop here must not keep the module in the session
            print("%04X is the gateway: its silence may also be the car asleep or the connection. Test the suspects one at a time with the "
                  "car kept awake: %s" % (target, store.alone_command(target, marked)), file=sys.stderr, flush=True)
        try:
            if entered:
                ignore_stops()  # finish leaving: the container is given 30 s to stop
                back = "not read"
                try:
                    # A module that has not yet acted on 10 03 would read 01 now and enter the session after the check.
                    if (wait := pending - time.monotonic()) > 0:
                        time.sleep(wait)
                    r = link.do("session", target, False)
                    back = settled_session("03") if r.status == "ok" else session_byte()
                    if back != "01":  # the request or its effect was lost: asked once more
                        print("%04X reads session %s after 10 01 (%s); asking once more" % (target, back, r.text()), file=sys.stderr, flush=True)
                        r = link.do("session", target, False)
                        back = settled_session("03") if r.status == "ok" else session_byte()
                    event("leave", status=r.status, session=back)
                    if unseen and back == "01":
                        problems.append("%04X never read session 03 after 10 03, so 01 now does not show that it cannot still "
                                        "enter; read %04X:%04X again" % (target, target, SESSION_DID))
                    if back != "01":
                        problems.append("%04X reads session %s after 10 01 (%s)" % (target, back, r.text()))
                        print("WARNING: %04X is not confirmed back in the default session (%04X reads %s after 10 01: %s). "
                              "It returns by itself within seconds of the tester going quiet; read %04X:%04X to check."
                              % (target, SESSION_DID, back, r.text(), target, SESSION_DID), file=sys.stderr, flush=True)
                    if back in ("01", "03"):
                        after = dtcs()
                        for _ in range(2):  # a list that came before the scan gets two more tries to come after it
                            if after["stored"][:2] == "59" or before["stored"][:2] != "59" or link.hurry:
                                break
                            time.sleep(1.0)
                            after = dtcs()
                        event("dtc-after", dtc_after=after)
                    else:  # the module is not answering: do not spend the stop time on two more unanswered requests
                        after = {"stored": "not read", "supported": "not read"}
                    uncompared: list[str] = []
                    for kind in ("stored", "supported"):
                        if after[kind][:3] == "NRC" and before[kind] == after[kind]:
                            not_given.append(kind)  # refused the same way both times: this module does not give that list
                            continue
                        if after[kind][:2] != "59" or before[kind][:2] != "59":
                            uncompared.append("%04X %s fault codes could not be compared (before: %s, after: %s)"
                                              % (target, kind, "read" if before[kind][:2] == "59" else before[kind],
                                                 "read" if after[kind][:2] == "59" else after[kind]))
                        elif after[kind] != before[kind]:
                            problems.append("%04X %s fault codes differ after the scan: run ./p4 dtc %04X and compare"
                                            % (target, kind, target))
                    lists_compared = before["stored"][:2] == "59" and after["stored"][:2] == "59"
                    own = [m for m in problems if "%04X stored fault codes" % target in m or "%04X supported fault codes" % target in m]
                    if snap_check:
                        # The stand-in: only where the stored list did not come before the scan does a snapshot difference
                        # count as a problem, and an uncomparable list not. A list that came before and not after is a
                        # problem with or without the option.
                        stand_in = before["stored"][:2] != "59"
                        snap_after = snapshot(check_dids) if back in ("01", "03") else {}
                        # stopped: only what there was time for was asked, and only that is compared
                        keys = set(snap_after) if snap_cut else set(snap_before)
                        event("snapshot-after", values=snap_after, **({"of": len(check_dids)} if snap_cut else {}))
                        bad, note, same = xscan_snapshot_verdict(target, {k: v for k, v in snap_before.items() if k in keys}, snap_after)
                        if snap_cut:
                            note += " (the first %d of %d: the scan was stopped)" % (len(keys), len(check_dids))
                        if not stand_in:
                            # the lists are the check; of the snapshot, DIDs that no longer answer are still a problem,
                            # and a changed value is a note
                            gone = [m for m in bad if "answered before the scan and not after" in m]
                            problems += uncompared + ["%04X snapshot check: %s" % (target, m) for m in gone]
                            if lists_compared and not own and not uncompared:
                                checked.append("fault codes unchanged")
                            if not gone:
                                checked.append("snapshot: " + note + ("; " + "; ".join(bad) if bad else ""))
                        else:
                            wrong = ["%04X snapshot check: %s" % (target, m) for m in bad]
                            wrong += [m for m in uncompared if "(before: read," in m]  # a list that came before and not after
                            if snap_read < XSCAN_SNAP_MIN or snap_read * 4 < len(check_dids) * 3:
                                wrong += uncompared + ["%04X snapshot check: only %d of %d known DIDs answered before the "
                                                       "scan, too few to stand in" % (target, snap_read, len(check_dids))]
                            elif same < XSCAN_SNAP_MIN:
                                wrong += uncompared + ["%04X snapshot check: only %d DIDs read the same before and after, too few "
                                                       "to stand in" % (target, same)]
                            wrong = list(dict.fromkeys(wrong))
                            problems += wrong
                            if not wrong:
                                checked.append("snapshot check in place of the fault code lists: " + note)
                    else:
                        problems += uncompared
                        if lists_compared and not own and not uncompared:
                            checked.append("fault codes unchanged")
                    if twin is not None:
                        twin_after = dtcs(twin)
                        # twin_dtc_after, not dtc_after: ./p4 dtclog files every dtc_after of this file under the scanned module
                        event("twin-dtc-after", twin="%04X" % twin, twin_dtc_after=twin_after)
                        for kind in ("stored", "supported"):
                            if twin_after[kind][:3] == "NRC" and twin_before[kind] == twin_after[kind]:
                                continue
                            if twin_after[kind][:2] != "59" or twin_before[kind][:2] != "59":
                                problems.append("%04X (the other address of %04X) %s fault codes could not be compared "
                                                "(before: %s, after: %s)"
                                                % (twin, target, kind, "read" if twin_before[kind][:2] == "59" else twin_before[kind],
                                                   "read" if twin_after[kind][:2] == "59" else twin_after[kind]))
                            elif twin_after[kind] != twin_before[kind]:
                                problems.append("%04X (the other address of %04X) %s fault codes differ after the scan: "
                                                "run ./p4 dtc %04X and compare" % (twin, target, kind, twin))
                        if not any("%04X (the other address" % twin in m for m in problems):
                            checked.append("%04X fault codes unchanged" % twin)
                except BaseException as e:  # whatever went wrong, the warning below must still be printed
                    with contextlib.suppress(OSError):
                        event("leave", status="failed", session=back)
                    problems.append("could not finish leaving the extended session on %04X (%s: %s); session reads %s"
                                    % (target, type(e).__name__, e, back))
                    if back != "01":
                        print("WARNING: %04X is not confirmed back in the default session. It returns by itself within "
                              "seconds of the tester going quiet; read %04X:%04X to check." % (target, target, SESSION_DID),
                              file=sys.stderr, flush=True)
                for msg in problems:
                    print("WARNING: " + msg, file=sys.stderr, flush=True)
                # Said here as well as in the closing line: a scan that was stopped, or ends on a problem, has no closing line.
                print("%04X: checks on leaving: %s" % (target, "; ".join(checked) or "none passed"), flush=True)
        finally:
            link.close()
            for sig, was_set in old_stops.items():
                signal.signal(sig, was_set)
    xscan_summary(target, path)
    if busy:
        print("%d reads stayed busy and were not recorded; run again to read them" % busy)
    if problems:
        raise SystemExit("%04X: the scan finished, but: %s" % (target, "; ".join(problems)))
    print("%04X: back in the default session (%04X reads 01); %s%s"
          % (target, SESSION_DID, "; ".join(checked) or "nothing could be compared",
             "".join(" (%s list refused before and after: not compared)" % k for k in not_given)))


def xscan_value(text: str) -> bool:
    """True for a value as a snapshot stores it (hex), false for the text of a refusal or a missing answer."""
    return bool(re.fullmatch(r"(?:[0-9a-f]{2})+", text))


def default_values(target: int) -> dict[int, set[str]]:
    """Every value each DID of a module has shown in saved snapshots and default-session scans, all days."""
    seen: dict[int, set[str]] = collections.defaultdict(set)
    prefix = "%04X:" % target
    for p in glob.glob(os.path.join(store.root(), "runs", "*", "snap-*.json")):
        try:
            with open(p) as f:
                values = json.load(f).get("values", {})
        except (OSError, ValueError, AttributeError):
            continue
        for key, v in values.items():
            if key.startswith(prefix) and isinstance(v, str) and xscan_value(v):
                with contextlib.suppress(ValueError):
                    seen[int(key[5:], 16)].add(v)
    for p in glob.glob(os.path.join(store.root(), "runs", "*", "scan-%04X.jsonl" % target)):
        for r in store.read_jsonl(p):
            if r.get("status") == "ok" and isinstance(r.get("data"), str) and xscan_value(r["data"]) and "did" in r:
                with contextlib.suppress(ValueError):
                    seen[int(r["did"], 16)].add(r["data"])
    return seen


def xscan_snapshot_verdict(target: int, before: dict[str, str], after: dict[str, str]) -> tuple[list[str], str, int]:
    """Compare two snapshots of one module taken around an extended-session scan: (what is wrong, a one-line count,
    how many DIDs read the same).
    Wrong: a DID that answered before and does not after, and a changed value on a DID that has only ever shown one
    value in the default session (saved snapshots and scans). A DID that has shown several values changes by itself,
    so its difference is counted and not held against the scan.
    A value saved before some of its bytes were hidden is the same as the one that now holds stand-ins for them."""
    history = default_values(target)

    def is_value(did_s: str, v: str, b: str) -> bool:
        """True when a saved value is the one read before the scan: as read, as its stand-in, or saved as zeros without a key."""
        key = "%04X:%s" % (target, did_s)
        return b in (v, stored_value(int(did_s, 16), bytes.fromhex(v), target)) or screen_partly(key, v) == v == screen_partly(key, b)

    same, varies, gone, changed = 0, [], [], []
    for did_s, b in sorted(before.items()):
        if not xscan_value(b):
            continue  # not answered before: nothing to compare
        a = after.get(did_s)
        if a is None or not xscan_value(a):
            gone.append("%s (%s)" % (did_s, a or "not read"))
        elif a == b:
            same += 1
        elif any(not is_value(did_s, v, b) for v in history.get(int(did_s, 16), ())):
            varies.append(did_s)
        else:
            changed.append(did_s)
    bad = []
    if gone:
        bad.append("%d DIDs answered before the scan and not after: %s" % (len(gone), " ".join(gone)))
    if changed:
        bad.append("%d DIDs that had only ever shown one value changed: %s" % (len(changed), " ".join(changed)))
    note = "%d DIDs the same" % same + (", %d that change by themselves differ" % len(varies) if varies else "")
    return bad, note, same


def xscan_summary(target: int, path: str) -> int:
    """What the extended session answered that the default session did not, and the other way round."""
    if not os.path.exists(path):
        return 0
    ext: dict[int, dict] = {}
    for r in store.read_jsonl(path):
        if "did" in r and ext.get(int(r["did"], 16), {}).get("status") != "ok" \
                and (r.get("status") != "timeout" or int(r["did"], 16) not in ext):  # an answer stays, as in load_scans; a silence undoes no refusal
            ext[int(r["did"], 16)] = r
    default = store.load_scans(target)
    ok_ext = {d for d, r in ext.items() if r["status"] == "ok"}
    ok_def = {d for d, r in default.items() if r["status"] == "ok"}
    new = sorted(ok_ext - ok_def)
    lost = sorted(d for d in ok_def & set(ext) if ext[d]["status"] == "nrc")  # a refusal, not a missed reply
    unanswered = sum(1 for r in ext.values() if r["status"] == "timeout")
    print("%04X extended session: %d DIDs read, %d answer; %d answer only there, %d answer only in the default session%s"
          % (target, len(ext), len(ok_ext), len(new), len(lost), "; %d unanswered" % unanswered if unanswered else ""))
    for d in new:
        was = default.get(d)
        print("  new %04X %s (default: %s)" % (d, on_screen(target, d, ext[d]["data"]), "not read" if was is None else
                                               "NRC " + was["code"] if was.get("code") else was["status"]))
    for d in lost:
        print("  gone %04X: %s%s" % (d, ext[d]["status"], " " + ext[d]["code"] if ext[d].get("code") else ""))
    return len(new)


def paced_scan(args, target: int, link: "Link", todo: list[int], path: str, paced: float, timeout: float) -> int:
    """Careful scan for modules that may fall over (1301:EE13 knocked the Mobileye ECU off for a minute).

    Per DID: read it once (never repeated, even if the connection drops), wait `paced` seconds, then check that the
    module and the gateway both answer TesterPresent. Only then is the result recorded and the next DID read. At the
    first refusal, drop or silence the DID is recorded as a hazard (scan never reads it again), the module's recovery
    is timed, and the scan stops.
    """
    if paced < 0:
        raise SystemExit("--paced must be 0 or more seconds")
    names = decode.load_dids() if getattr(args, "names", False) else {}
    c = link.c
    gateway = c.gateway or GATEWAY

    def answers(t: int) -> bool:
        for _ in range(3):  # a single lost reply must not mark an innocent DID
            try:
                if c.tester_present(t).status in ("ok", "nrc"):
                    return True
            except ConnectionLost:
                return False
        return False

    def fresh_answers(t: int) -> bool:
        """TesterPresent on a new connection (the old one may be gone); any failure counts as no answer."""
        try:
            with DoIP(args.host, args.port).connect() as d:
                return d.tester_present(t).status in ("ok", "nrc")
        except (ConnectionLost, ActivationRefused, OSError):
            return False

    def hazard(did: int, why: str, wait: bool = True, quiet: bool = True):
        rec = {"t": store.stamp(), "tgt": "%04X" % target, "did": "%04X" % did}
        advice = "add it to catalogue/hazards.yaml"
        if target == gateway and quiet and not store.went_quiet_alone(target, did):
            # The car falling asleep or the link failing during this one read looks the same: a hazard takes two tests.
            store.append_jsonl(path, {**rec, "status": "suspect", **store.TEST_ALONE, "paced": True,
                                      "why": why + "; it may also be the car asleep or the connection"})
            print("%s %04X %04X SUSPECT: %s; it may also be the car asleep or the connection" % (store.now(), target, did, why), flush=True)
            advice = "test it once more with the car awake (%s): if the gateway goes quiet again it is recorded as a hazard" \
                     % store.alone_command(target, ["%04X" % did])
        else:
            store.append_jsonl(path, {**rec, "status": "hazard", "why": why})
            print("%s %04X %04X HAZARD: %s; recorded, scan will never read it again" % (store.now(), target, did, why), flush=True)
            print('  propose a catalogue entry: - {module: "%04X", did: "%04X", action: caution, why: "%s"}'
                  % (target, did, why.replace('"', "'")), file=sys.stderr, flush=True)
        c.close()
        if not wait:
            raise SystemExit("%04X did not answer after DID %04X. Stopped (interrupted, recovery not timed); %s."
                             % (target, did, advice))
        t0 = time.monotonic()
        while time.monotonic() - t0 < args.recover:
            time.sleep(args.recover_poll)
            if fresh_answers(target) and fresh_answers(gateway):
                raise SystemExit("%04X answered again %.0f s after DID %04X. Stopped; %s before going on."
                                 % (target, time.monotonic() - t0, did, advice))
        raise SystemExit("%04X still silent %.0f s after DID %04X. Stopped; %s."
                         % (target, args.recover, did, advice))

    if not (answers(target) and answers(gateway)):
        raise SystemExit("%04X or the gateway does not answer TesterPresent before the first read; nothing read" % target)
    def stop_on_term(*_):
        raise KeyboardInterrupt  # docker stop sends SIGTERM: the handler below checks the module at once
    signal.signal(signal.SIGTERM, stop_on_term)

    def suspect(did: int, why: str):
        store.append_jsonl(path, {"t": store.stamp(), "tgt": "%04X" % target, "did": "%04X" % did, "status": "suspect", "why": why})

    def stop_suspect(did: int, why: str):
        raise SystemExit("interrupted after reading %04X %04X; recorded as suspect (%s). Only --paced reads it again." % (target, did, why))

    ok = 0
    for i, did in enumerate(todo, 1):
        sent = interrupted = False
        read_at = 0.0
        problem: str | None = None
        r: Result | None = None
        try:
            try:
                sent = True
                r = c.read_did(target, did, timeout)
                read_at = time.monotonic()
            except ConnectionLost as e:
                problem = "the connection dropped on the read (%s)" % e
            if r is not None and r.status == "nack":
                problem = "gateway refused the read (NACK %02X)" % (r.code or 0)
            if problem is None:
                time.sleep(paced)  # a knockout may land a moment after the answer: check after the pause
                module_ok = answers(target)
                gateway_ok = module_ok and answers(gateway)
        except KeyboardInterrupt:
            if not sent:
                raise SystemExit("interrupted before reading %04X %04X; nothing recorded for it" % (target, did))
            interrupted = True
            signal.signal(signal.SIGTERM, signal.SIG_IGN)  # finish the check: docker stop allows 5 s
            if problem is None:
                # Recorded at once, in case the process is killed before the check ends; the checked result, appended
                # after it, replaces it. (An unchecked hazard used to be written here: three false ones on 1301.)
                why = "scan interrupted during the read; the module was not checked" if r is None else \
                    "scan interrupted between the read and the module check"
                suspect(did, why)
                left = paced - (time.monotonic() - read_at) if r is not None else 0.0
                if r is None or left > INTERRUPT_WAIT:
                    stop_suspect(did, why)  # no answer to judge, or too long a pause left to sit out before a kill
                try:
                    time.sleep(max(0.0, left))  # a knockout may land a moment after the answer: keep the pause
                    module_ok = answers(target)
                    gateway_ok = module_ok and answers(gateway)
                except KeyboardInterrupt:
                    stop_suspect(did, why)
        if problem is not None or r is None:
            hazard(did, problem or "no answer to the read", wait=not interrupted, quiet=r is None)  # a NACK is an answer
            raise AssertionError("hazard() always exits")
        if not module_ok:
            hazard(did, "no TesterPresent answer from %04X after the read" % target, wait=not interrupted)
        if not gateway_ok:
            hazard(did, "no TesterPresent answer from the gateway after the read", wait=not interrupted)
        rec: dict = {"t": store.stamp(), "tgt": "%04X" % target, "did": "%04X" % did, "status": r.status}
        if r.status == "ok":
            rec["data"] = stored_value(did, r.payload, target)
            ok += 1
            print("%04X %04X OK %s%s" % (target, did, on_screen(target, did, rec["data"]),
                                         "  " + names[did].get("name", "") if did in names else ""), flush=True)
        elif r.status == "nrc":
            rec["code"] = "%02X" % (r.code or 0)
            if is_transient(r.code):
                rec["retryable"] = True
        store.append_jsonl(path, rec)
        if interrupted:
            link.close()
            raise SystemExit("interrupted after reading %04X %04X; the module and the gateway answered, result recorded" % (target, did))
        if i % 25 == 0:
            print("  %d/%d paced, %d OK" % (i, len(todo), ok), file=sys.stderr, flush=True)
    link.close()
    print("%04X: %d new OK; %d known OK in total" % (target, ok, len(store.known_ok(target))))
    return ok


# -- unattended sweep -----------------------------------------------------
def write_progress(path: str, current: str, total: int, remaining: list[str], watch_secs: float, parked: bool) -> None:
    """sweep.progress.json for the status site (web/gen.py reads it). Written atomically after every slot."""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"current": current, "since": time.time(), "total": total, "remaining": remaining,
                   "gated": [], "parked": parked, "watch_secs": watch_secs, "tool": __version__},
                  f, indent=1, sort_keys=True)
    os.replace(tmp, path)


SLOT_KEYS = {"module", "ranges", "paced", "watch", "watch_secs", "rescan", "adaptive_timeout", "timeout"}


def plan_slots(path: str, allow_caution: bool = False) -> tuple[list[dict], bool]:
    """(slots, parked) from a sweep plan file: a YAML list of slots, or a mapping {slots: [...], parked: bool}.

    Slot keys: module (hex address), ranges (default DEFAULT_RANGES; empty = no scan, watch-only),
    paced (careful-mode seconds), watch (comma-separated DIDs), watch_secs (watch length, default 240),
    rescan / adaptive_timeout / timeout (per-slot overrides of the command-line flags).
    All slots are validated before the first one runs, so a bad plan costs no car time."""
    import yaml
    try:
        with open(path) as f:
            doc = yaml.safe_load(f)
    except OSError as e:
        raise SystemExit("cannot read plan %s: %s" % (path, e))
    if isinstance(doc, dict):
        allowed = {"slots", "parked", "gated"}
        unknown = set(doc) - allowed
        if unknown:
            raise SystemExit("plan %s: unknown top-level key(s): %s" % (path, ", ".join(sorted(unknown))))
        raw, parked = doc.get("slots"), bool(doc.get("parked", False))
    else:
        raw, parked = doc, False
    if not isinstance(raw, list) or not raw:
        raise SystemExit("plan %s: no slots found (expected a list of slots or {slots: [...], parked: bool})" % path)
    slots = []
    for n, s in enumerate(raw, 1):
        if not isinstance(s, dict) or "module" not in s:
            raise SystemExit("plan slot %d: needs at least a module" % n)
        unknown = set(s) - SLOT_KEYS
        if unknown:
            raise SystemExit("plan slot %d: unknown key(s): %s (allowed: %s)"
                             % (n, ", ".join(sorted(unknown)), ", ".join(sorted(SLOT_KEYS))))
        try:
            tgt = int(str(s["module"]), 16)
        except ValueError:
            raise SystemExit("plan slot %d: module %r is not a hex address" % (n, s["module"]))
        if is_functional(tgt):
            raise SystemExit("plan slot %d: %04X is a broadcast address, not a module" % (n, tgt))
        spec = s.get("ranges")
        if spec is None:
            spec = DEFAULT_RANGES
        if isinstance(spec, list):
            spec = ",".join(str(x) for x in spec)
        try:
            dids = parse_ranges(str(spec))
        except SystemExit as e:
            raise SystemExit("plan slot %d: bad ranges %r (%s)" % (n, spec, e))
        watch = s.get("watch")
        if isinstance(watch, list):
            watch = ",".join(str(x) for x in watch)
        watch_dids: list[int] = []
        if watch:
            try:
                watch_dids = [int(d, 16) for d in str(watch).split(",")]
            except ValueError:
                raise SystemExit("plan slot %d: bad watch DIDs %r" % (n, watch))
            for d in list(watch_dids):
                why = blocked_reason(tgt, d)
                if why:
                    print("skipping %s" % why, file=sys.stderr, flush=True)
                    watch_dids.remove(d)
                elif caution_reason(tgt, d) and not allow_caution:
                    print("skipping %s (use --allow-caution)" % caution_reason(tgt, d), file=sys.stderr, flush=True)
                    watch_dids.remove(d)
        try:
            watch_secs = float(s.get("watch_secs", 240))
            paced = None if s.get("paced") is None else float(s["paced"])
            slot_timeout = float(s["timeout"]) if s.get("timeout") is not None else None
        except (TypeError, ValueError):
            raise SystemExit("plan slot %d: paced, watch_secs and timeout must be numbers" % n)
        slots.append({"tgt": tgt, "dids": dids, "paced": paced, "watch_dids": watch_dids, "watch_secs": watch_secs,
                      "rescan": bool(s.get("rescan", False)), "adaptive_timeout": bool(s.get("adaptive_timeout", False)),
                      "timeout": slot_timeout,
                      "str": "%04X:%s" % (tgt, spec) if spec not in ("", DEFAULT_RANGES) else "%04X" % tgt})
    return slots, parked


SCAN_RATE = 24.0  # DIDs/s measured on this car (README); ETAs are labelled estimates


def plan_eta(slot: dict, skip_silent_after: float | None) -> tuple[int, int, float]:
    """(to_try, skipped, rough minutes) for a slot, without touching the car."""
    scans = store.load_scans(slot["tgt"])
    done = store.done_dids(scans, rescan=slot["rescan"], skip_silent_after=skip_silent_after, paced=slot.get("paced") is not None)
    todo = [d for d in slot["dids"] if d not in done]
    todo = [d for d in todo if not blocked_reason(slot["tgt"], d)]
    if slot["paced"] is None:
        todo = [d for d in todo if not caution_reason(slot["tgt"], d)]
    secs = len(todo) / SCAN_RATE
    if slot["watch_dids"]:
        secs += slot["watch_secs"]
    return len(todo), len(slot["dids"]) - len(todo), secs / 60.0


def sweep_watch(args, target: int, dids: list[int], secs: float, should_stop=None) -> None:
    """Bounded watch after a sweep slot: poll the slot's DIDs for `secs` seconds, logging changes to
    runs/<date>/watch-sweep-<TGT>.log in cmd_watch's format (baseline 0, nothing muted)."""
    log = os.path.join(store.run_dir(), "watch-sweep-%04X.log" % target)
    pairs = [(target, d) for d in dids]
    sigs = decode.index(decode.load())
    emit = WatchLog(log)
    last: dict[tuple[int, int], str] = {}
    raw: dict[tuple[int, int], bytes] = {}
    c = None
    passes = 0
    end = time.monotonic() + secs
    while time.monotonic() < end and not (should_stop and should_stop()):
        try:
            if c is None:
                c = connect(args, forever=True)
                emit("connected: %d reads per pass -> %s" % (len(pairs), log))
            began, answered = time.monotonic(), 0
            for key in pairs:
                if time.monotonic() >= end or (should_stop and should_stop()):
                    break
                r = c.read_did(*key)
                if r.status == "ok":
                    raw[key] = r.payload
                    answered += 1
                val = stored_value(key[1], r.payload, key[0]) if r.status == "ok" else r.text()
                if val == last.get(key):
                    continue
                name = "%04X:%04X" % key
                extra = ("  [%s]" % decode.describe(sigs[key], r.payload, sibling_context(raw, key[0]))
                         if not partly_private(name) and r.status == "ok" and key in sigs else "")
                if key in last:
                    emit("%s CHANGE %s -> %s%s" % (name, last[key], val, extra))
                else:
                    emit("%s %s%s" % (name, val, extra), show=False)  # first values stay off the screen, like cmd_watch
                last[key] = val
            else:  # every DID was read: a pass that ran out of time gets no line
                passes += 1
                emit.done(passes, time.monotonic() - began, answered, len(pairs) - answered)
        except ConnectionLost as e:
            emit("ERROR connection lost: %s; reconnecting" % e)
            c = None
    if c:
        c.close()


def cmd_sweep(args):
    """Run a scan plan unattended: scan slots in order, watch the slot's DIDs afterwards when the plan lists
    any, write runs/<date>/sweep.progress.json after every slot for the status site. --max-minutes and SIGTERM
    stop between slots; a hazard or gateway refusal (any SystemExit from a scan) stops everything and is
    written to the progress file so the status site does not show a stale slot as running."""
    slots, parked = plan_slots(args.plan, getattr(args, "allow_caution", False))
    if args.dry_run:
        total = 0.0
        print("plan %s: %d slots (dry run; nothing is connected or written)" % (args.plan, len(slots)))
        for slot in slots:
            todo, skipped, minutes = plan_eta(slot, args.skip_silent_after)
            total += minutes
            print("  %-14s %5d to try, %5d already settled, ~%5.1f min%s"
                  % (slot["str"], todo, skipped, minutes, " + watch" if slot["watch_dids"] else ""))
        print("  estimated total: ~%.1f min (%.0f DIDs/s)" % (total, SCAN_RATE))
        return
    prog = os.path.join(store.run_dir(), "sweep.progress.json")
    log = os.path.join(store.run_dir(), "sweep.log")

    def note(text):
        with open(log, "a") as f:
            f.write("%s %s\n" % (store.now(), text))

    print("plan %s: %d slots; progress -> %s" % (args.plan, len(slots), prog), file=sys.stderr, flush=True)
    stop = {"now": False}

    def stop_after_slot(*_):
        stop["now"] = True  # only checked between slots (and inside a sweep watch)
        print("%s SIGTERM: will stop after the current slot" % store.now(), file=sys.stderr, flush=True)

    start = time.monotonic()
    i = 0
    try:
        for i, slot in enumerate(slots):
            signal.signal(signal.SIGTERM, stop_after_slot)  # a paced slot replaces this with its own, on purpose
            write_progress(prog, slot["str"], len(slots), [s["str"] for s in slots[i:]],
                           slot["watch_secs"] if slot["watch_dids"] else 0, parked)
            if stop["now"]:
                print("SIGTERM: stopping before %s; %d slots left" % (slot["str"], len(slots) - i), flush=True)
                write_progress(prog, "stopped (SIGTERM)", len(slots), [s["str"] for s in slots[i:]], 0, parked)
                return
            if args.max_minutes is not None and time.monotonic() - start >= args.max_minutes * 60:
                print("--max-minutes %g reached; stopping before %s; %d slots left"
                      % (args.max_minutes, slot["str"], len(slots) - i), flush=True)
                write_progress(prog, "stopped (--max-minutes)", len(slots), [s["str"] for s in slots[i:]], 0, parked)
                return
            slot_args = argparse.Namespace(**vars(args))
            slot_args.rescan = slot["rescan"]
            slot_args.adaptive_timeout = slot["adaptive_timeout"]
            if slot["paced"] is not None and slot["adaptive_timeout"]:
                raise SystemExit("plan slot %r: paced and adaptive_timeout cannot be combined" % slot["str"])
            if slot["timeout"] is not None:
                slot_args.timeout = slot["timeout"]
            note("scan %s: start" % slot["str"])
            ok = scan_core(slot_args, slot["tgt"], slot["dids"], slot["paced"], slot_args.timeout)
            note("scan %s: %d new OK" % (slot["str"], ok))
            if slot["watch_dids"]:
                sweep_watch(slot_args, slot["tgt"], slot["watch_dids"], slot["watch_secs"],
                            should_stop=lambda: stop["now"])
    except KeyboardInterrupt:
        write_progress(prog, "stopped (interrupted)", len(slots), [s["str"] for s in slots[i:]], 0, parked)
        note("stopped (interrupted) at %s" % slots[i]["str"])
        raise SystemExit("sweep interrupted; progress saved")
    except SystemExit as e:
        write_progress(prog, "failed: %s" % e, len(slots), [s["str"] for s in slots[i:]], 0, parked)
        note("failed: %s" % e)
        raise
    write_progress(prog, "done", len(slots), [], 0, parked)
    note("done: %d slots" % len(slots))
    print("sweep: %d slots done" % len(slots))


DTC_STATUS_BITS = [(0x01, "testFailed"), (0x02, "testFailedThisOperationCycle"), (0x04, "pendingDTC"),
                   (0x08, "confirmedDTC"), (0x10, "testNotCompletedSinceLastClear"),
                   (0x20, "testFailedSinceLastClear"), (0x40, "testNotCompletedThisOperationCycle"),
                   (0x80, "warningIndicatorRequested")]


def dtc_status(byte: int) -> str:
    return ", ".join(name for mask, name in DTC_STATUS_BITS if byte & mask) or "none"


def dtc_records(data: bytes) -> list[bytes]:
    """4-byte records (3-byte DTC + status) from a 59 xx response, past the service/sub-function/availability byte."""
    body = data[3:]
    return [body[i:i + 4] for i in range(0, len(body) - 3, 4)]


def dtc_codes(text: str, option: str) -> list[bytes]:
    """The 3-byte codes of a comma-separated option value."""
    out = []
    for word in text.split(","):
        try:
            code = bytes.fromhex(word)
        except ValueError:
            raise SystemExit("%s needs a 3-byte hex DTC, e.g. D12345" % option)
        if len(code) != 3:
            raise SystemExit("%s needs exactly 3 bytes (6 hex digits), e.g. D12345" % option)
        out.append(code)
    return out


def cmd_dtc(args):
    """Stored (19 02 FF) and supported (19 0A) DTCs; or one code's freeze frame (19 04) or extended data records (19 06).
    --names adds the five-character code, the name from catalogue/dtc.yaml and the failure type from catalogue/dtc-failure-types.yaml.
    What a module monitors hints at what it is."""
    label = getattr(args, "names", False)
    names, failure_types = (decode.load_dtcs(), decode.load_failure_types()) if label else ({}, {})
    for table, fname in ((names, "dtc.yaml"), (failure_types, "dtc-failure-types.yaml")):
        if label and not table:  # otherwise every code would just read "not known"
            print("warning: catalogue/%s is missing or empty, so its meanings are left out" % fname, file=sys.stderr)
    if sum(bool(x) for x in (args.freeze, args.extended, args.frames, args.survey)) > 1:
        raise SystemExit("--freeze, --extended, --frames and --survey are separate reads: give one of them")
    if args.record is not None and not args.extended:
        raise SystemExit("--record goes with --extended")
    record = 0xFF if args.record is None else args.record
    if not 1 <= record <= 0xFF:
        raise SystemExit("--record needs a number from 01 to FF (FF = every record)")
    single = [("freeze", b"\x19\x04" + c + b"\xff", None) for c in dtc_codes(args.freeze, "--freeze")] if args.freeze else []
    single += [("extended", b"\x19\x06" + c + bytes([record]), None) for c in dtc_codes(args.extended, "--extended")] if args.extended else []
    tgts = targets(args)
    if args.survey:
        return dtc_survey(args, tgts)
    earlier = faults.load(store.root(), {"%04X" % t for t in tgts}) if args.frames else None
    link = Link(args)
    out = []
    say = (lambda *a: None) if getattr(args, "json", False) else print

    def ask(tgt: int, kind: str, req: bytes, bits: int | None) -> dict[str, int] | None:
        """One request, printed and saved; the codes of an answered list."""
        r = link.do("request", tgt, req, 3.0)
        rec = {"t": store.stamp(), "kind": kind, "status": r.status}
        codes = None
        if kind in ("freeze", "extended"):
            what = "%s %s" % (kind, req[2:5].hex().upper())
            rec["dtc"] = req[2:5].hex().upper()  # a refusal does not name the code
            if bits is not None:
                rec["dtc_status"] = "%02X" % bits
            if kind == "extended":
                rec["record"] = "%02X" % req[5]
        else:
            what = kind
        if r.status == "ok":
            rec["raw"] = r.data.hex()
            if kind == "freeze":
                say("%04X %s: %s" % (tgt, what, r.data.hex() if bits is None else "%d bytes" % len(r.data)))
            elif kind == "extended":
                say("%04X %s: %s" % (tgt, what, "status %02X, records %s" % (r.data[5], r.data[6:].hex() or "none")
                                     if len(r.data) > 5 else r.data.hex()))
            else:
                recs = dtc_records(r.data)
                codes = faults.records(r.data)
                rec["dtcs"] = [{"dtc": d[:3].hex().upper(), "status": "%02X" % d[3]} for d in recs]
                say("%04X %s: %d DTCs" % (tgt, what, len(recs)))
                for d in recs:
                    text = "  " + decode.dtc_label(int.from_bytes(d[:3], "big"), names, failure_types) if label else ""
                    say("  %s status %02X (%s)%s" % (d[:3].hex().upper(), d[3], dtc_status(d[3]), text))
        else:
            say("%04X %s: %s" % (tgt, what, r.text()))
            rec["code"] = None if r.code is None else "%02X" % r.code
        store.append_jsonl(os.path.join(store.run_dir(), "dtc-%04X.jsonl" % tgt), rec)
        if label and "dtcs" in rec:  # printed only: runs/ keeps what the car sent
            rec = {**rec, "dtcs": [{**d, **decode.describe_dtc(int(d["dtc"], 16), names, failure_types)} for d in rec["dtcs"]]}
        out.append(rec)
        return codes

    for tgt in tgts:
        if single:
            for job in single:
                ask(tgt, *job)
            continue
        lists = [ask(tgt, kind, req, None) for kind, req in (("stored", b"\x19\x02\xff"), ("supported", b"\x19\x0a"))]
        if earlier:  # some modules answer only one of the two
            codes = next((c for c in lists if c is not None), {})
            mod = "%04X" % tgt
            for code in faults.frames_due(codes, earlier.frames.get(mod, []), earlier.reads.get(mod, []), time.time()):
                ask(tgt, "freeze", b"\x19\x04" + bytes.fromhex(code) + b"\xff", codes[code])
    link.close()
    if getattr(args, "json", False):
        print(json.dumps(out, indent=1, sort_keys=True))


def dtc_survey(args, tgts: list[int]) -> None:
    """The other fault code requests (survey.py), module by module; exit 1 when the run had to stop."""
    if args.json:
        raise SystemExit("--survey has no --json: its answers are saved in runs/<date>/dtc-<module>.jsonl")
    link = Link(args)
    try:
        for tgt in tgts:
            path = os.path.join(store.run_dir(), "dtc-%04X.jsonl" % tgt)
            try:
                survey.Survey(link, tgt, link.c.gateway or GATEWAY, functools.partial(store.append_jsonl, path), print).run()
            except survey.Stop as e:
                raise SystemExit("%04X: STOPPED: %s" % (tgt, e)) from None
    finally:
        link.close()


def cmd_snapshot(args):
    """Read every known-OK DID of the given modules once and save it under a name."""
    link = Link(args)
    snap = {}
    started = store.stamp()
    for tgt in targets(args):
        dids = store.known_ok(tgt, getattr(args, "allow_caution", False))
        if not dids:
            print("%04X: no known OK DIDs (run scan first)" % tgt, file=sys.stderr)
        for did in dids:
            r = link.do("read_did", tgt, did)
            snap["%04X:%04X" % (tgt, did)] = stored_value(did, r.payload, tgt) if r.status == "ok" else r.text()
    link.close()
    if not snap:
        raise SystemExit("nothing to snapshot")
    path = os.path.join(store.run_dir(), "snap-%s.json" % args.name)
    if os.path.exists(path):  # the earlier one is moved aside, so the name still means the newest
        n = 1
        while os.path.exists(kept := "%s.%d.json" % (path[:-5], n)):
            n += 1
        os.replace(path, kept)
        print("kept the earlier snapshot of that name as %s" % kept, file=sys.stderr)
    with open(path, "w") as f:
        json.dump({"t": store.stamp(), "started": started, "values": snap}, f, indent=1, sort_keys=True)
    print("%d values -> %s" % (len(snap), path))


def diff_snapshots(a: dict, b: dict) -> list[tuple[str, str | None, str | None]]:
    keys = sorted(set(a) | set(b))
    return [(k, a.get(k), b.get(k)) for k in keys if a.get(k) != b.get(k)]


def find_snapshot(name: str) -> str:
    if os.path.exists(name):
        return name
    found = sorted(glob.glob(os.path.join(store.root(), "runs", "*", "snap-%s.json" % name)))
    if not found:
        raise SystemExit("no snapshot named %r in runs/*/" % name)
    return found[-1]  # the most recent day


def cmd_diff(args):
    def load(name):
        with open(find_snapshot(name)) as f:
            return json.load(f)["values"]
    sigs = decode.index(decode.load()) if args.labels else {}
    a, b = load(args.a), load(args.b)
    changes = [(k, *("[private]" if v is not None and private_key(k) and not FAILURE_TEXT.fullmatch(v) else v for v in (old, new)))
               for k, old, new in diff_snapshots(screen_snapshot(a), screen_snapshot(b))]  # that it changed, never the value
    if unseen := sorted({k for k, _, _ in diff_snapshots(a, b)} - {c[0] for c in changes}):
        print("%d differ only in bytes that are hidden, and are not listed: %s. A run from before "
              "these bytes were hidden (2027-01-01) and a later one differ there even when nothing changed, and so do runs saved with "
              "another privacy key or without one." % (len(unseen), " ".join(unseen)), file=sys.stderr)
    if getattr(args, "json", False):
        out = []
        for key, old, new in changes:
            tgt, did = (int(x, 16) for x in key.split(":"))
            out.append({"key": key, "old": old, "new": new,
                        "signals": [s["name"] for s in sigs[(tgt, did)]] if (tgt, did) in sigs else []})
        print(json.dumps(out, indent=1, sort_keys=True))
        return
    for key, old, new in changes:
        tgt, did = (int(x, 16) for x in key.split(":"))
        label = "  [%s]" % ", ".join(s["name"] for s in sigs[(tgt, did)]) if (tgt, did) in sigs else ""
        print("%s %s -> %s%s" % (key, old, new, label))
    print("%d changed" % len(changes))


def screen_snapshot(values: dict) -> dict:
    """A snapshot's values with the private bytes of partly private replies as zeros."""
    return {k: screen_partly(k, v) if isinstance(v, str) else v for k, v in values.items()}


def asked_partly_private(argv: list[str]) -> list[str]:
    """The partly private DIDs a command line names: as MOD:DID[,DID], or as a DID of its own ("events FD4A", "--module 1011"), then on the
    modules the line names, or on every module when it names none."""
    asked = {"%s:%s" % (m.upper(), d.upper()) for a in argv
             for m, ds in re.findall(r"\b([0-9a-fA-F]{4}):([0-9a-fA-F]{4}(?:,[0-9a-fA-F]{4}(?!:))*)", a) for d in ds.split(",")}
    alone = {m[1].upper() for a in argv if ":" not in a for x in re.split(r"[=,]", a) if (m := re.fullmatch(r"(?:0[xX])?([0-9a-fA-F]{4})", x))}
    if bare := {k for k in PARTLY_PRIVATE if k[5:] in alone}:
        modules = alone & {"%04X" % m for m in catalogue_modules()}   # not any number: "--window 1800"
        asked |= {k for k in bare if not modules or k[:4] in modules}
    return sorted(k for k in asked if partly_private(k))


def load_snapshot_values(name: str) -> dict:
    with open(find_snapshot(name)) as f:
        return screen_snapshot(json.load(f)["values"])


def label_for(key: str, sigs: dict, dids: dict) -> str:
    tgt, did = (int(x, 16) for x in key.split(":"))
    names = [s["name"] for s in sigs.get((tgt, did), [])]
    if not names and did in dids and dids[did].get("name"):
        names = [dids[did]["name"]]
    return "  [%s]" % ", ".join(names) if names else ""


def cmd_flips(args):
    """Values equal in A and C but different in B: changed with an action and changed back."""
    names = [args.a, args.b, args.c] + (args.snap_d or [])
    stats: dict = {}
    out = analysis.flips([load_snapshot_values(n) for n in names], include_noise=args.all, stats=stats)
    sigs, dids = decode.index(decode.load()), decode.load_dids()
    for key, vals in out:
        print("%s %s%s" % (key, " ".join(analysis.shorten(screen_value(key, v), args.short) for v in vals[:2]),
                            label_for(key, sigs, dids)))
    print("%d flipped over %d snapshots" % (len(out), len(names)))
    unscreened = []
    for n in names:
        with open(find_snapshot(n)) as f:
            unscreened.append({k: v for k, v in json.load(f)["values"].items() if partly_private(k)})
    if unseen := sorted({k for k, _ in analysis.flips(unscreened, include_noise=args.all)} - {k for k, _ in out}):
        print("%d flipped only in bytes that are hidden, and are not listed: %s. Snapshots from before these bytes were hidden (2027-01-01) "
              "and later ones differ there even when nothing changed, and so do ones saved with another privacy key or without one."
              % (len(unseen), " ".join(unseen)), file=sys.stderr)
    if stats["skipped"]:
        print("%d keys skipped (not in every snapshot)" % stats["skipped"], file=sys.stderr)


def find_watch_log(name: str) -> str:
    if os.path.exists(name):
        return name
    found = sorted(glob.glob(os.path.join(store.root(), "runs", "*", name)))
    if not found:
        raise SystemExit("no watch log %r (a path, or a file name inside runs/*/)" % name)
    return found[-1]


def cmd_changes(args):
    """Compact 'time key new-value' list from a watch log's CHANGE lines."""
    keys = {k.strip().upper() for k in args.keys.split(",") if k.strip()} if args.keys else None
    since, until = analysis.check_hms(args.since, "--since"), analysis.check_hms(args.until, "--until")
    if since and until and since > until:
        raise SystemExit("--since is after --until (times are clock times; ranges across midnight are not supported)")
    stats: dict = {}
    with open(find_watch_log(args.log)) as f:
        rows = analysis.changes(f, since, until, keys, args.significant, stats)
    for t, key, _old, new, _dec in rows:
        print("%s %s %s" % (t, key, analysis.shorten(screen_value(key, new), args.width)))
    print("%d changes" % len(rows))
    for n, text in ((stats["hidden"], "muted/noisy lines in the log are not shown"),
                    (stats["unparsed"], "CHANGE lines not understood"),
                    (stats["jitter"], "dropped by --significant (this includes 1-step flag/enum changes)")):
        if n:
            print("%d %s" % (n, text), file=sys.stderr)


def watch_key(text: str) -> str:
    """MOD:DID as written in watch logs (upper case), or exit with a plain message."""
    from . import crosscheck
    try:
        return crosscheck._key(text.strip())
    except ValueError as e:
        raise SystemExit(str(e))


def analysis_days(args) -> list[str]:
    """Run days for timein and stepsize: every day, or --date / --since as in crosscheck."""
    from . import crosscheck
    if args.date or args.since:
        return crosscheck.pick_days(store.root(), args.date, args.since)
    days = crosscheck.run_days(store.root())
    if not days:
        raise SystemExit("no run days in runs/")
    return days


def day_logs(args, unparsed: list[int]):
    """Every watch log of the chosen days, one day in memory at a time; adds each log's unparsed lines to unparsed[0].
    A log that is not UTF-8 text ends the command with the file named (timein and stepsize only: crosscheck's own
    reading is unchanged)."""
    from . import crosscheck
    root = store.root()
    for day in analysis_days(args):
        try:
            logs = crosscheck.watch_logs(root, day, utc=True)  # durations only: true across a clock change
        except UnicodeDecodeError as e:
            raise SystemExit("%s: not UTF-8 text (%s); nothing was counted" % (undecodable_log(root, day), e.reason))
        for log in logs:
            unparsed[0] += log.unparsed
            yield log


def undecodable_log(root: str, day: str) -> str:
    """The first watch log of a run day that does not read as UTF-8 text, as runs/<day>/<file>."""
    d = os.path.join(root, "runs", day)
    for name in sorted(os.listdir(d)):
        if name.endswith(".log") and "watch-" in name:
            try:
                with open(os.path.join(d, name)) as f:
                    f.read()
            except UnicodeDecodeError:
                return "runs/%s/%s" % (day, name)
    return "runs/%s: a watch log" % day


def key_options(items: list[str] | None, option: str, keys: list[str]) -> dict[str, str]:
    """Repeated KEY=VALUE options, each for one of the keys named on the command line and given once."""
    out: dict[str, str] = {}
    for item in items or []:
        key, sep, value = item.partition("=")
        if not sep or not value:
            raise SystemExit("%s takes MOD:DID=VALUE, got %r" % (option, item))
        key = watch_key(key)
        if key not in keys:
            raise SystemExit("%s %s: not one of the DIDs named (%s)" % (option, key, ", ".join(keys)))
        if key in out:
            raise SystemExit("%s %s: given twice" % (option, key))
        out[key] = value
    return out


def shown_number(v) -> str:
    """A decoded value as printed, in text and in JSON: in full, unless the identifier mask would rewrite it (a
    run of ten digits or more), then hidden. With identifier_key refused first, that is the only way a value
    from a watch log could look like an identifier."""
    text = "%d" % v if isinstance(v, int) or float(v).is_integer() else "%g" % v
    return text if mask(text) == text else "[number hidden]"


TIMEIN_NOTES = [
    "Time is taken from change-only logs, read to the whole second: a value counts from its line to the DID's next "
    "line, the next stop of polling or the last line of the log.",
    "Time while polling was stopped, and after the last line of a log, is not counted. Time after a failed read is "
    "in the unknown rows, never under the old value.",
    "A long interval is one stretch in one state longer than --max-hold: it is counted, but a laptop that slept "
    "with no ERROR line in the log would look the same.",
    "This is time in a state, not a repeat test: it does not confirm a signal.",
]


def cmd_trips(args):
    """A table of every drive and every charge, with each figure's gaps and the capacity between charge levels (offline)."""
    from . import trips
    trips.run(args.date, args.json)


def cmd_timein(args):
    """Seconds each value of one DID was current, split by the state of others (offline, from watch logs)."""
    from . import crosscheck
    keys = [watch_key(args.key)] + [watch_key(k) for k in args.by.split(",") if k.strip()]
    if len(keys) < 2 or len(set(keys)) != len(keys):
        raise SystemExit("--by takes one or more other DIDs, each named once")
    for k in keys:
        if identifier_key(k):
            raise SystemExit("%s is private or carries an identifier: its values are never printed" % k)
    bands, scales = key_options(args.bands, "--bands", keys), key_options(args.scale, "--scale", keys)
    signed = {watch_key(k) for k in args.signed or []}
    labellers: dict = {k: analysis.raw_label for k in keys}
    try:
        for k in list(scales) + sorted(signed):
            if k not in bands:
                raise ValueError("--scale and --signed apply to a banded DID: %s needs --bands %s=..." % (k, k))
        for k, edges in bands.items():
            scale = float(scales.get(k, 1))
            if not math.isfinite(scale) or scale == 0:
                raise ValueError("--scale %s: the factor must be a finite number other than 0" % k)
            labellers[k] = analysis.Bands([float(e) for e in edges.split(",")],
                                          crosscheck.transform({"scale": scale, "signed": k in signed}), k)
    except ValueError as e:
        raise SystemExit("%s (edges and scales are numbers, edges rising: --bands 1631:D003=0.001,10,80)" % e)
    if args.max_hold <= 0 or not math.isfinite(args.max_hold):
        raise SystemExit("--max-hold is a number of seconds above 0")
    unparsed = [0]
    try:  # the logs are read here, outside the option checks: only a reply that cannot be banded is caught
        res = analysis.timein(((log.day, log.readings, log.break_info) for log in day_logs(args, unparsed)),
                              keys, labellers, args.max_hold)
    except analysis.BandError as e:
        raise SystemExit(str(e))
    rows = sorted(res["buckets"].items(),
                  key=lambda kv: [analysis.label_order(labellers[k], s) for k, s in zip(keys, kv[0])])
    # Rows are keyed by the raw state; a state the identifier mask would rewrite is shown as a numbered stand-in,
    # so two hidden states stay two rows.
    hidden = sorted({s for states, _ in rows for s in states if mask(s) != s})
    shown = {s: "[number hidden] #%d" % (i + 1) for i, s in enumerate(hidden)}
    total = sum(b["seconds"] for _, b in rows)
    unknown = sum(b["seconds"] for states, b in rows if analysis.UNKNOWN in states)
    un, long = res["uncounted"], res["long"]
    if getattr(args, "json", False):
        print(json.dumps({"keys": keys, "rows": [{"states": [shown.get(s, s) for s in states], "seconds": b["seconds"],
                                                  "intervals": b["intervals"], "days": len(b["days"]),
                                                  "long_intervals": b["long_intervals"], "long_seconds": b["long_seconds"]}
                                                 for states, b in rows],
                          "total_seconds": total, "unknown_seconds": unknown, "logs": res["logs"],
                          "skipped": res["skipped"], "uncounted_seconds": un, "long": long,
                          "backward_steps": res["backward_steps"], "unparsed_lines": unparsed[0],
                          "hidden_states": len(hidden), "notes": TIMEIN_NOTES}, indent=1, sort_keys=True))
        return
    table = [keys + ["seconds", "intervals", "days", "long", "long_s"]] + [
        [shown.get(s, s) for s in states] + ["%d" % b["seconds"], "%d" % b["intervals"], "%d" % len(b["days"]),
                                             "%d" % b["long_intervals"], "%d" % b["long_seconds"]]
        for states, b in rows]
    widths = [max(len(r[i]) for r in table) for i in range(len(table[0]))]
    for r in table:
        print("  ".join(c.ljust(w) if i < len(keys) else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths))).rstrip())
    print("total %d s in %d logs (%d s of it with a DID unknown)" % (total, res["logs"], unknown))
    print("not counted in those logs: %d s while polling was stopped, %d s before every DID had a value, %d s after "
          "a watch restarted until every DID had a value again" % (un["gaps"], un["before_first"], un["after_restart"]))
    print("long intervals (over %g s, counted above): %d, holding %d s" % (long["max_hold"], long["intervals"], long["seconds"]))
    extra = [(res["backward_steps"], "lines or break events stamped earlier than the latest time seen (counted as 0 s)"),
             (unparsed[0], "lines not understood in the logs read"),
             (len(hidden), "states hidden by the identifier mask (numbered so distinct states stay apart)")]
    for line in (["%d %s" % (n, what) for n, what in extra if n]
                 + ["%d logs skipped: no %s" % (n, k) for k, n in res["skipped"].items()] + TIMEIN_NOTES):
        print(line)


STEPSIZE_NOTES = [
    "Values come from change-only logs, so a slow signal shows fewer of its small steps.",
    "No value below a floor is not proof that the unit cannot report lower.",
    "Signed or unsigned, and the word taken, are the caller's claim: nothing here checks them.",
]


def cmd_stepsize(args):
    """Per DID: distinct values, common step, smallest non-zero value, count below a floor (offline, from watch logs).
    Values are printed through shown_number in text and JSON; DIDs that carry an identifier are refused unread."""
    from collections import Counter

    from . import crosscheck
    keys = list(dict.fromkeys(watch_key(k) for k in args.keys))
    if args.byte < 0 or (args.bytes is not None and args.bytes < 1):
        raise SystemExit("--byte counts from 0 and --bytes is at least 1")
    skip = {h.strip().lower() for h in (args.skip or "").split(",") if h.strip()}
    if any(not re.fullmatch(r"(?:[0-9a-f]{2})+", h) for h in skip):
        raise SystemExit("--skip takes hex words, e.g. ffff,7fff")
    for h in sorted(skip):
        if args.bytes is not None and len(h) != 2 * args.bytes:
            raise SystemExit("--skip %s is %d bytes, the word is %d" % (h, len(h) // 2, args.bytes))
    spec = {"byte": args.byte} if args.bytes is None else {"byte": args.byte, "bytes": args.bytes}
    word, number = crosscheck.word(spec), crosscheck.transform({"signed": args.signed})
    if all(identifier_key(k) for k in keys):
        raise SystemExit("%s: private or carries an identifier, its values are never printed" % ", ".join(keys))
    counts: dict[str, Counter] = {k: Counter() for k in keys if not identifier_key(k)}
    unparsed = [0]
    for log in day_logs(args, unparsed):  # only value counts are kept
        for r in log.readings:
            if r.key in counts:
                counts[r.key][r.value] += 1
    rows = []
    for k in keys:
        if identifier_key(k):
            rows.append({"key": k, "refused": True})
            continue
        row = {"key": k, "readings": sum(counts[k].values()), **analysis.stepsize(counts[k], word, number, args.floor, skip)}
        row["smallest_nonzero"] = [shown_number(v) for v in row["smallest_nonzero"]]
        if row["step"] is not None:
            row["step"] = shown_number(row["step"])
        if row["below_floor"] is not None:
            row["below_floor"]["values"] = [shown_number(v) for v in row["below_floor"]["values"]]
        rows.append(row)
    sizes = {n for row in rows for n in row.get("word_lengths", {})}
    seen = {h for row in rows for h in row.get("sentinels_seen", [])}
    for h in sorted(skip):  # with no readings at all there is no word size to check against: the rows say so
        if sizes and h not in seen and len(h) // 2 not in sizes:
            raise SystemExit("--skip %s is %d bytes: no word of the DIDs named is that long" % (h, len(h) // 2))
    if getattr(args, "json", False):
        print(json.dumps({"keys": rows, "signed": args.signed, "byte": args.byte, "bytes": args.bytes,
                          "skip": sorted(skip), "unparsed_lines": unparsed[0], "notes": STEPSIZE_NOTES},
                         indent=1, sort_keys=True))
        return
    for row in rows:
        k = row["key"]
        if row.get("refused"):
            print("%s: private or carries an identifier, its values are never printed" % k)
            continue
        skipped = ", ".join("%d %s" % (n, why) for why, n in row["skipped"].items() if n)
        if row["mixed"]:
            print("%s: replies of mixed lengths, not decoded together (%s); give --byte and --bytes" % (
                k, ", ".join("%d lines of %d bytes" % (n, size) for size, n in row["word_lengths"].items())))
            continue
        if not row["lines"]:
            print("%s: no readings%s" % (k, " used (skipped: %s)" % skipped if skipped else ""))
            continue
        print("%s: %d lines used%s; %d distinct values; %d lines at zero" % (
            k, row["lines"], " (skipped: %s)" % skipped if skipped else "", row["distinct"], row["zero_lines"]))
        print("  smallest non-zero: %s" % (", ".join(row["smallest_nonzero"]) or "none"))
        print("  common step: %s" % (row["step_note"] if row["step"] is None else row["step"]))
        low = row["below_floor"]
        if low is not None:
            vals = low["values"]
            print("  non-zero below %g: %d lines%s" % (
                low["floor"], low["lines"],
                " (values %s%s)" % (", ".join(vals[:20]), ", ..." if len(vals) > 20 else "") if vals else ""))
    if unparsed[0]:
        print("%d lines not understood in the logs read" % unparsed[0])
    for line in STEPSIZE_NOTES:
        print(line)


def cmd_findvalue(args):
    """Positions in a snapshot (or two) that decode to a value under the usual encodings."""
    pair = args.b is not None
    if pair and (args.from_ is None or args.to is None):
        raise SystemExit("two snapshots need --from X --to Y")
    if not pair and args.value is None:
        raise SystemExit("one snapshot needs --value X (or give a second snapshot with --from/--to)")
    if pair and args.value is not None:
        raise SystemExit("--value is for a single snapshot; use --from/--to with two")
    skipped: set[str] = set()

    def searchable(name: str) -> dict:
        """A snapshot without the readings that are or hold an identifier: a hit would say what they hold."""
        values = load_snapshot_values(name)
        skipped.update(k for k in values if identifier_key(k))
        return {k: v for k, v in values.items() if k not in skipped}

    a = searchable(args.a)
    if pair:
        hits = analysis.findvalue(a, args.from_, searchable(args.b), args.to, args.tol)
    else:
        hits = analysis.findvalue(a, args.value, tol=args.tol)
    sigs, dids = decode.index(decode.load()), decode.load_dids()
    for hit in hits:
        print(analysis.fmt_hit(hit) + label_for(hit[0], sigs, dids))
    print("%d hits" % len(hits))
    if skipped:
        print("%d private readings not searched" % len(skipped), file=sys.stderr)


def parse_watch_specs(specs: list[str], allow_caution: bool = False,
                      hint: str = "use --allow-caution to watch it") -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    for spec in specs:
        tgt_s, _, dids_s = spec.partition(":")
        if ":" in dids_s:
            raise SystemExit("one module per watch spec: %r. Use e.g. 1631:D003 1637:D003" % spec)
        try:
            tgt = int(tgt_s, 16)
            dids = [int(d, 16) for d in dids_s.split(",")] if dids_s else store.known_ok(tgt, allow_caution)
        except ValueError:
            raise SystemExit("bad watch spec %r: expected MODULE[:DID,DID] in hex (e.g. 1631:D003)" % spec)
        refuse_broadcast([tgt])
        if not dids:
            raise SystemExit("%04X: no known OK DIDs; give %04X:DID,DID or run scan first" % (tgt, tgt))
        for d in list(dids):
            why = blocked_reason(tgt, d)
            if why:
                print("skipping %s" % why, file=sys.stderr, flush=True)
                dids.remove(d)
            elif caution_reason(tgt, d) and not allow_caution:
                print("skipping %s (%s)" % (caution_reason(tgt, d), hint), file=sys.stderr, flush=True)
                dids.remove(d)
        pairs += [(tgt, d) for d in dids]
    if not pairs:
        raise SystemExit("nothing left to watch")
    return pairs


def sibling_context(raw: dict[tuple[int, int], bytes], tgt: int) -> dict[int, bytes]:
    """DID -> payload for one module, for decodes whose count lives in a sibling DID."""
    return {did: payload for (t, did), payload in raw.items() if t == tgt}


WATCH_KEY = re.compile(r"([0-9A-F]{4}:[0-9A-F]{4}) (CHANGE |MUTED after |noisy |baseline-noise )?(.*)")


class WatchLog:
    """cmd_watch's emit: timestamped lines appended to a watch log and shown on screen unless quiet.
    Stamps are ISO date, time to the millisecond and UTC offset (no midnight guesswork in correlate/web; whole seconds
    until 2026-12-27, and every reader takes both). `done` writes the pass line."""

    def __init__(self, path: str):
        self.path = path

    def __call__(self, line: str, show: bool = True) -> None:
        stamp = store.stamp_ms()
        with open(self.path, "a") as f:
            f.write("%s %s\n" % (stamp, line))
        if show:  # the log keeps the values; the screen does not show a private reading
            m = WATCH_KEY.match(line)
            if m and (private_key(m[1]) or partly_private(m[1])):
                line = "%s %s%s" % (m[1], m[2] or "", screen_change(m[1], m[3]))
            print("%s %s" % (stamp, line), flush=True)

    def done(self, number: int, seconds: float, answered: int, failed: int, requests: int | None = None) -> None:
        """One line per finished pass, in the log only (scripts read the screen lines, and a person could not): its
        number in this watch, how long its reads took, and how many gave a value and how many did not (refused or
        no response). A watch logs a value only when it changes, so this line is what shows that every DID of the
        `connected:` line was read again, and which lines belong to one pass: those since the pass line before it,
        or since a `connected:` line if one came later. A pass cut short by a lost connection gets no line, so the
        lines before that `connected:` line are of no finished pass. analysis.PASS reads it. A watch with --multi
        adds the requests the pass took (`, 9 requests`): one per shared request, one per DID read alone and one
        per read that was asked again. Why a module fell back to single reads is in the `multi:` notes."""
        self("pass %d: %.3fs, %d answered, %d failed%s" % (number, seconds, answered, failed,
                                                           "" if requests is None else ", %d requests" % requests), show=False)

    def note(self, text: str) -> None:
        """A change in how a watch with --multi reads a module: in the log only (analysis.NOTE; scripts read the
        screen), and on stderr for whoever is watching."""
        self("multi: " + text, show=False)
        print("%s multi: %s" % (store.now(), text), file=sys.stderr, flush=True)


SLOW_S = 1.0         # a watch told to wait longer than this for an answer notes each answer that took longer


def single_reads(c: DoIP, pairs: list[tuple[int, int]], gap: float, timeout: float, emit: WatchLog):
    """One pass of a watch without --multi: (key, Result) for every DID, `gap` seconds of quiet before each read.
    With a `timeout` over SLOW_S, an answer slower than that is noted in the log only, so that late can be told from never."""
    sent = 0.0

    def note_sent(_tgt: int, _uds: bytes) -> None:
        """The request goes out now. After an unanswered read the client first waits for its late answer: not this one's time."""
        nonlocal sent
        sent = time.monotonic()

    c.on_send = note_sent
    for key in pairs:
        if gap:
            time.sleep(gap)
        r = c.read_did(*key, timeout=timeout)
        took = time.monotonic() - sent
        if timeout > SLOW_S and took > SLOW_S and r.status != "timeout":
            emit("slow: %04X:%04X: answer after %.3fs" % (*key, took), show=False)
        yield key, r


MULTI_STRIKES = 2    # failed requests for several DIDs in a row, single reads answering, before a module gets no more
MULTI_LATE_S = 10.0  # after such a request went unanswered, its answer may still come for this long (the client waits 5 s more per "pending")


class MultiReads:
    """The reads of a watch with --multi N: up to N DIDs of one module in one 0x22, where that has been seen to work.

    Every DID still comes out as its own Result, so the watch logs what single reads would log. What a module does
    with such a request is not assumed:
    - A DID goes into a request with others only with the value length of its own last good single read, which is
      what client.split_reply cuts the reply by. So the first pass reads every DID alone, and a DID that is refused or
      not answered is read alone until it answers again.
    - A reply that cannot be cut exactly is used for nothing: its DIDs are read one at a time in the same pass. So is
      a request that is refused or not answered. A reply is used only when it holds every DID of the request at
      its known length: one that fits but leaves DIDs out is not, because a value that got shorter can make a reply
      fit with its neighbour swallowed. Then every DID of the request is read alone.
    - A request that got no answer, or at which the connection was lost, is the last one its module gets in this
      watch, whether single reads answer after it or not: if the request upset the module, it must not be sent again
      when the module is back. The same goes for a request the module refused or answered with a reply that was not
      used, when any single read after it got no answer or the connection was lost at them. Otherwise a module
      that refuses gets smaller requests (NRC 13 or 14: half as many DIDs) or, after MULTI_STRIKES failures in a
      row of the same request with single reads answering, none. A DID that replies left out twice though it
      answers alone, or whose length changed, is read alone from then on.
    - Late answers. The answer to a request that timed out may still come, and it opens like the answer to a single
      read of its first DID, with the other DIDs' bytes behind the value. So on a module that has had a request for
      several, a single read whose length is not the DID's last good one is asked again, and once more if that gives
      a third length (then the last is logged). A late refusal names no DID: for MULTI_LATE_S after an unanswered
      request, a refused single read is asked once more.
    - Never in a request with others: caution DIDs (their hazard is about how they are read; they are also never
      asked again within a pass) and DIDs that hold an identifier or are private (a wrong cut could put their bytes
      in a neighbour's value, which is stored unmasked).
    Blocked DIDs never reach this class (parse_watch_specs), and the client checks every DID of every request again.
    Every request that was not used, and each change in how a module is read, goes to `note` (cmd_watch: a `multi:`
    line in the watch log and on stderr), the request itself before the single reads that follow it, so the log
    shows what was sent just before a module fell silent. The pass line counts the requests."""

    def __init__(self, pairs: list[tuple[int, int]], size: int, note: Callable[[str], None]):
        self.pairs = pairs
        self.note = note
        self.size = {tgt: size for tgt, _ in pairs}           # most DIDs in one request, per module; 1 = single reads only
        self.length: dict[tuple[int, int], int] = {}          # value length at the DID's last single read, if that was good
        self.known: dict[tuple[int, int], int] = {}           # ...and at its last good single read, however long ago
        self.alone = {(tgt, did) for tgt, did in pairs
                      if caution_reason(tgt, did) or withheld_key("%04X:%04X" % (tgt, did))}
        self.once = {key for key in self.alone if caution_reason(*key)}
        self.left_out: dict[tuple[int, int], int] = {}        # replies that left the DID out though it answered alone
        self.strikes: dict[tuple, int] = {}                   # request (its DIDs) -> failures in a row with single reads answering
        self.shared: set[int] = set()                         # modules that have been sent a request for several DIDs
        self.late: dict[int, float] = {}                      # module -> until when a late answer to one may still come
        self.requests = 0                                     # in the current pass; cmd_watch sets it to 0

    def plan(self) -> list[list[tuple[int, int]]]:
        """The pass as requests, each a list of DIDs of one module. A request stands where its first DID is in the
        watch list and takes the module's later DIDs until it is full."""
        units: list[list[tuple[int, int]]] = []
        filling: dict[int, list[tuple[int, int]]] = {}
        for key in self.pairs:
            tgt = key[0]
            if key in self.alone or key not in self.length or self.size[tgt] < 2:
                units.append([key])
                continue
            unit = filling.get(tgt)
            if unit is None or len(unit) >= self.size[tgt] or key in unit:
                unit = filling[tgt] = []
                units.append(unit)
            unit.append(key)
        return units

    def ask(self, c: DoIP, key: tuple[int, int]) -> Result:
        self.requests += 1
        r = c.read_did(*key)
        if r.status == "nrc" and time.monotonic() < self.late.get(key[0], 0.0):
            self.note("%04X:%04X: %s within %gs of an unanswered request for several DIDs; asked again" % (*key, r.text(), MULTI_LATE_S))
            self.requests += 1
            r = c.read_did(*key)
        return r

    def single(self, c: DoIP, key: tuple[int, int]) -> Result:
        if key in self.once:  # a caution DID is read once a pass, as without --multi: its hazard is about how often
            self.requests += 1
            return c.read_did(*key)
        r = first = self.ask(c, key)
        if r.status == "ok" and key[0] in self.shared and len(r.payload) != self.known.get(key, len(r.payload)):
            self.note("%04X:%04X: an answer of %d bytes where %d was expected was not used; asked again" % (*key, len(r.payload), self.known[key]))
            again = self.ask(c, key)
            if again.status == "ok" and len(again.payload) not in (self.known[key], len(r.payload)):
                # A third length. At most one of the three is a late answer, and it came first: the last is the DID's own.
                r, again = again, self.ask(c, key)
                if again.status == "ok":
                    self.note("%04X:%04X: three reads gave %d, %d and %d bytes (%d before); the last is logged"
                              % (*key, len(first.payload), len(r.payload), len(again.payload), self.known[key]))
            r = again
        if r.status == "ok":
            self.length[key] = self.known[key] = len(r.payload)
        else:
            self.length.pop(key, None)
        return r

    def read(self, c: DoIP):
        """One pass: (key, Result) for every DID of the watch list, in the order of plan()."""
        for unit in self.plan():
            tgt = unit[0][0]
            # The second and third: earlier in this pass the module's limit fell, or a DID listed twice lost its length.
            if len(unit) == 1 or len(unit) > self.size[tgt] or any(key not in self.length for key in unit):
                for key in unit:
                    yield key, self.single(c, key)
                continue
            dids = [did for _, did in unit]
            was = {key: self.length[key] for key in unit}
            sent = "%d DIDs (%s)" % (len(unit), ",".join("%04X" % d for d in dids))
            self.requests += 1
            self.shared.add(tgt)
            try:
                r = c.read_dids(tgt, dids)
            except ConnectionLost as e:
                self.size[tgt] = 1
                self.note("%04X: the link was lost at a request for %s; one at a time from now on (%s)" % (tgt, sent, e))
                raise
            cut = split_reply(r.data, {did: was[(tgt, did)] for did in dids}) if r.status == "ok" else None
            if cut is not None and len(cut) == len(unit):
                self.strikes[tuple(unit)] = 0
                for key in unit:
                    yield key, Result("ok", data=b"\x62" + struct.pack(">H", key[1]) + cut[key[1]])
                continue
            # Said before the single reads, so the log shows what was sent just before a module fell silent.
            if r.status == "timeout":
                self.size[tgt] = 1
                self.late[tgt] = time.monotonic() + MULTI_LATE_S
                self.note("%04X: no answer to %d DIDs in one request (%s); one at a time from now on"
                          % (tgt, len(unit), ",".join("%04X" % d for d in dids)))
            elif cut is not None:
                # A value that got shorter can make a reply fit with a neighbour swallowed, so such a reply is not used.
                self.note("%04X: the reply to %s left out %s; it is not used, each DID is read alone"
                          % (tgt, sent, ",".join("%04X" % d for d in dids if d not in cut)))
            else:
                self.note("%04X: a request for %s failed (%s); each DID is read alone" % (tgt, sent, self.what(r)))
            alone: dict[tuple[int, int], Result] = {}
            try:
                for key in unit:
                    alone[key] = self.single(c, key)
                    yield key, alone[key]
            except ConnectionLost as e:
                if r.status not in ("timeout", "nack"):  # the module answered the request oddly, then the link: as silence after it
                    self.size[tgt] = 1
                    self.note("%04X: the link was lost at the single reads after it (%s); one at a time from now on" % (tgt, e))
                raise
            self.judge(tgt, unit, r, None if cut is None else {(tgt, d) for d in dids if d not in cut}, alone, was)

    @staticmethod
    def what(r: Result) -> str:
        return r.text() if r.status != "ok" else "a reply that does not fit the known lengths"

    def judge(self, tgt: int, unit: list, r: Result, left: set | None, alone: dict, was: dict) -> None:
        """What a request for several DIDs that could not be used showed about the module, after the single reads of
        its DIDs. `left`: the DIDs a fitting reply left out; None when there was no fitting reply."""
        answered = [key for key, s in alone.items() if s.status == "ok"]
        quiet = [s for s in alone.values() if s.status in ("timeout", "nack")]
        if r.status == "timeout":  # read() has already put the module on single reads, and said so
            self.note("%04X: %s" % (tgt, "%d of the %d single reads after it answered" % (len(answered), len(alone)) if answered
                                    else "no single read answered after it either"))
            return
        if quiet and r.status != "nack":
            # The module answered the request, though not as hoped, and then not every single read: if the request
            # upset it, it must not get another. (A request the gateway refused never reached the module.)
            self.size[tgt] = 1
            self.note("%04X: %d of the %d single reads after it got no answer; one at a time from now on" % (tgt, len(quiet), len(alone)))
            return
        if not answered:  # refused alone too, or unreachable: no verdict on such requests
            self.note("%04X: alone they gave %s" % (tgt, ", ".join(sorted({s.text() for s in alone.values()}))))
            return
        if r.status == "ok":
            changed = [key for key in answered if self.length[key] != was[key]]
            for key in changed:
                self.alone.add(key)
                self.note("%04X:%04X changed length (%d to %d bytes); reading it alone from now on" % (*key, was[key], self.length[key]))
            if changed:
                return
        if left is not None:  # a DID that replies keep leaving out though it answers alone stays out of such requests
            for key in answered:
                if key in left:
                    self.left_out[key] = self.left_out.get(key, 0) + 1
                    if self.left_out[key] == 2:
                        self.alone.add(key)
                        self.note("%04X:%04X is left out of replies to several DIDs, though it answers alone; reading it alone "
                                  "from now on" % key)
            return
        if r.status == "nrc" and r.code in (0x13, 0x14):  # too many DIDs, or too long a reply
            self.size[tgt] = len(unit) // 2
            self.note("%04X: %s to %d DIDs in one request; %s from now on"
                      % (tgt, self.what(r), len(unit), "%d at most" % self.size[tgt] if self.size[tgt] > 1 else "one at a time"))
            return
        if r.status == "nrc" and len(answered) < len(unit):
            return  # a DID that is refused alone too explains it: it is out of the next request
        self.strikes[tuple(unit)] = self.strikes.get(tuple(unit), 0) + 1
        if self.strikes[tuple(unit)] >= MULTI_STRIKES:  # in a row for these DIDs: a reply that is used sets it back to 0
            self.size[tgt] = 1
            self.note("%04X: %d requests for these DIDs failed in a row, though single reads answer; one at a time from now on"
                      % (tgt, self.strikes[tuple(unit)]))


def cmd_watch(args):
    """Poll DIDs and print only changes.

    For the first --baseline seconds leave the car alone: anything that changes then is background
    noise and is hidden from the screen for the rest of the run (still logged). After the baseline
    nothing is hidden automatically, unless --mute N is given (N changes within 10 s).
    """
    pairs = [p for p in parse_watch_specs(args.specs, getattr(args, "allow_caution", False)) if "%04X:%04X" % p not in args.hide and "%04X" % p[1] not in args.hide]
    if not pairs:  # --hide took them all: passes with no read would follow each other at full speed, a log line each
        raise SystemExit("nothing left to watch")
    size = getattr(args, "multi", None)
    if size is not None and size < 2:
        raise SystemExit("--multi needs 2 or more (DIDs in one request)")
    gap, timeout = getattr(args, "gap", 0.0), getattr(args, "timeout", 1.0)
    if not 0 <= gap <= 1:  # a minute without a line, and scripts/prompts.sh takes the watch for lost: keep gap x DIDs well under that
        raise SystemExit("--gap is 0 to 1 second")
    if not 1 <= timeout <= 10:  # under 1 s, a refusal that comes late could pass for the next DID's (it names no DID)
        raise SystemExit("--timeout is 1 to 10 seconds")
    if size and (gap or timeout != 1.0):
        raise SystemExit("--gap and --timeout are for single reads: not with --multi")
    sigs = decode.index(decode.load())
    log = os.path.join(store.run_dir(), "watch-%s.log" % (args.name or time.strftime("%H%M%S")))
    last: dict[tuple[int, int], str] = {}
    raw: dict[tuple[int, int], bytes] = {}
    hist: dict[tuple[int, int], list[float]] = {}
    noisy: set[tuple[int, int]] = set()
    emit = WatchLog(log)
    multi = MultiReads(pairs, size, emit.note) if size else None
    c = None
    passes = 0
    started = None
    baseline_done = args.baseline <= 0
    while args.passes is None or passes < args.passes:
        try:
            if c is None:
                c = connect(args, forever=True)
                emit("connected: %d reads per pass%s -> %s" % (
                    len(pairs), ", gap %gs, timeout %gs" % (gap, timeout) if gap or timeout != 1.0 else "", log))
                if started is None:
                    started = time.monotonic()
                    if not baseline_done:
                        emit("baseline: leave the car alone for %gs" % args.baseline)
            began, answered = time.monotonic(), 0
            if multi:
                multi.requests = 0
            for key, r in (multi.read(c) if multi else single_reads(c, pairs, gap, timeout, emit)):
                if r.status == "ok":
                    raw[key] = r.payload
                    answered += 1
                val = stored_value(key[1], r.payload, key[0]) if r.status == "ok" else r.text()
                if not baseline_done and time.monotonic() - started >= args.baseline:
                    baseline_done = True
                    emit("baseline over: %d noisy values hidden. Go." % len(noisy))
                if val == last.get(key):
                    continue
                name = "%04X:%04X" % key
                extra = ("  [%s]" % decode.describe(sigs[key], r.payload, sibling_context(raw, key[0]))
                         if not partly_private(name) and r.status == "ok" and key in sigs else "")
                if key not in last:
                    emit("%s %s%s" % (name, val, extra), show=args.show_first)
                elif key in noisy:
                    emit("%s noisy %s -> %s" % (name, last[key], val), show=False)
                elif not baseline_done:
                    if r.status == "ok":
                        noisy.add(key)
                    emit("%s baseline-noise %s -> %s" % (name, last[key], val), show=False)
                else:
                    now = time.monotonic()
                    if r.status == "ok":
                        hist[key] = [t for t in hist.get(key, []) if now - t < 10] + [now]
                    if args.mute and len(hist.get(key, [])) > args.mute:
                        noisy.add(key)
                        emit("%s MUTED after %s -> %s (changing more than %d times in 10s; still logged)" % (name, last[key], val, args.mute))
                    else:
                        emit("%s CHANGE %s -> %s%s" % (name, last[key], val, extra))
                last[key] = val
            passes += 1
            emit.done(passes, time.monotonic() - began, answered, len(pairs) - answered, multi.requests if multi else None)
            if args.keepalive and args.interval > args.keepalive:
                end = time.monotonic() + args.interval
                while time.monotonic() < end and c is not None:
                    time.sleep(min(args.keepalive, end - time.monotonic()))
                    if time.monotonic() < end:
                        try:
                            c.tester_present(pairs[0][0])
                        except ConnectionLost as e:
                            emit("ERROR connection lost during keepalive: %s; reconnecting" % e)
                            c = None
            else:
                time.sleep(args.interval)
        except ConnectionLost as e:
            emit("ERROR connection lost: %s; reconnecting" % e)
            c = None
    if c:
        c.close()


def cmd_mark(args):
    text = " ".join(args.text)
    os.makedirs(os.path.join(store.root(), "local"), exist_ok=True)
    with open(os.path.join(store.root(), "local", "session-log.md"), "a") as f:
        f.write("- %s %s\n" % (store.now(), text))
    store.append_jsonl(os.path.join(store.run_dir(), "marks.jsonl"), {"t": store.stamp(), "mark": text})
    print("- %s %s" % (store.now(), text))


def cmd_clear_hazard(args):
    """Clear hazard records a scan wrote for reads that did not upset the module (a scan stopped during its pause,
    the car falling asleep). Offline. The scan records are left as they are: each clear is a line in
    runs/<date>/hazard-clears.jsonl naming the record by its timestamp, so a hazard recorded later still counts."""
    pairs = []
    for spec in args.specs:
        tgt_s, _, dids_s = spec.partition(":")
        try:
            tgt = int(tgt_s, 16)
            dids = [int(d, 16) for d in dids_s.split(",")]
        except ValueError:
            raise SystemExit("bad spec %r: expected MODULE:DID[,DID] in hex (e.g. 1301:EF02)" % spec)
        pairs += [(tgt, d) for d in dids]
    todo = []
    for tgt, did in pairs:  # check everything before writing anything
        rec = store.load_scans(tgt).get(did)
        if rec is None or rec["status"] != "hazard":
            raise SystemExit("%04X:%04X has no hazard record to clear (see `p4 known %04X`)" % (tgt, did, tgt))
        if blocked_reason(tgt, did):
            raise SystemExit("%04X:%04X is blocked in the hazard catalogue; its record stays" % (tgt, did))
        if not isinstance(rec.get("t"), str) or "T" not in rec["t"] or store._timestamp(rec) is None:
            # a date-only or made-up stamp could match several records at once
            raise SystemExit("%04X:%04X: the hazard record has no timestamp to name it by; edit it by hand" % (tgt, did))
        todo.append((tgt, did, rec))
    text = " ".join(args.why)
    os.makedirs(os.path.join(store.root(), "local"), exist_ok=True)
    still: list[str] = []
    for tgt, did, rec in todo:
        store.append_jsonl(store.clears_path(), {"t": store.stamp(), "tgt": "%04X" % tgt, "did": "%04X" % did,
                                                 "hazard_t": rec["t"], "hazard_why": rec.get("why", ""), "why": text})
        line = "cleared hazard record %04X:%04X of %s (%s): %s" % (tgt, did, rec["t"], rec.get("why", ""), text)
        with open(os.path.join(store.root(), "local", "session-log.md"), "a") as f:
            f.write("- %s %s\n" % (store.now(), line))
        store._SCANS_CACHE.clear()  # two appends can share one mtime tick; never report from a stale view
        now_rec = store.load_scans(tgt).get(did)
        print("%s; now %s" % (line, now_rec["status"] if now_rec else "untried (the next scan of that range reads it)"))
        if now_rec and now_rec["status"] == "hazard":
            still.append("%04X:%04X (record of %s)" % (tgt, did, now_rec.get("t")))
    if still:
        raise SystemExit("still a hazard, from another record: %s. Run clear-hazard again if that one is false too." % ", ".join(still))


def cmd_known(args):
    names = decode.load_dids() if getattr(args, "names", False) else {}
    doc = {}
    for tgt in targets(args):
        scans = store.load_scans(tgt)
        ok = [d for d, r in sorted(scans.items()) if r["status"] == "ok"]
        refused = sorted(d for d, r in scans.items()
                         if r["status"] == "nrc" and r.get("code") != "31" and not store.retryable(r))
        retry = sorted(d for d, r in scans.items() if store.retryable(r))
        hazards_ = sorted(d for d, r in scans.items() if r["status"] == "hazard")
        suspects = sorted(d for d, r in scans.items() if r["status"] == "suspect")
        if getattr(args, "json", False):
            doc["%04X" % tgt] = {
                "tried": len(scans),
                "ok": [{"did": "%04X" % d, "data": "00" * (len(scans[d].get("data") or "") // 2)
                        if private_key("%04X:%04X" % (tgt, d)) else export_value(d, scans[d].get("data") or ""),
                        "name": names.get(d, {}).get("name", "")} for d in ok],
                "refused": [{"did": "%04X" % d, "code": scans[d]["code"],
                             "nrc": nrc_name(int(scans[d]["code"], 16))} for d in refused],
                "retryable": [{"did": "%04X" % d, "code": scans[d]["code"]} for d in retry],
                "hazards": [{"did": "%04X" % d, "why": scans[d].get("why", "")} for d in hazards_],
                "suspects": [{"did": "%04X" % d, "why": scans[d].get("why", "")} for d in suspects],
            }
            continue
        print("%04X: %d tried, %d OK, %d refused (exist, but not readable in this state)" % (tgt, len(scans), len(ok), len(refused)))
        if args.list:
            for d in ok:
                print("  %04X %s%s" % (d, "(private, %d bytes)" % (len(scans[d].get("data") or "") // 2)
                                       if private_key("%04X:%04X" % (tgt, d)) else export_value(d, scans[d].get("data") or ""),
                                       "  " + names[d].get("name", "") if d in names else ""))
            for d in refused:
                print("  %04X NRC %s (%s)%s" % (d, scans[d]["code"], nrc_name(int(scans[d]["code"], 16)),
                                                "  " + names[d].get("name", "") if d in names else ""))
        for d in retry:
            print("  %04X NRC %s (%s) transient; the next scan asks again" % (d, scans[d]["code"], nrc_name(int(scans[d]["code"], 16))))
        for d in hazards_:
            print("  %04X HAZARD (scan never reads it): %s" % (d, scans[d].get("why", "")))
        for d in suspects:
            print("  %04X SUSPECT (only a --paced scan reads it again): %s" % (d, scans[d].get("why", "")))
    if getattr(args, "json", False):
        print(json.dumps(doc, indent=1, sort_keys=True))


def cmd_hazards(args):
    """Reads that are blocked or cautioned, and why. Offline; reads catalogue/hazards.yaml."""
    hs = hazards.entries()
    if getattr(args, "json", False):
        print(json.dumps([{"module": "%04X" % h.module, "did": "%04X" % h.did, "action": h.action,
                           "why": h.why, "evidence": h.evidence, "severity": h.severity, "source": h.source}
                          for h in hs], indent=1, sort_keys=True))
        return
    for h in hs:
        print("%-7s %04X:%04X %-8s %s" % (h.action, h.module, h.did, h.severity, h.why))
        if h.evidence:
            print("        evidence: %s" % h.evidence)
    nblock = sum(1 for h in hs if h.action == "block")
    print("%d hazards: %d block, %d caution" % (len(hs), nblock, len(hs) - nblock))
    if not os.path.exists(hazards.catalogue_path()):
        print("note: %s is missing; only the built-in block applies" % hazards.catalogue_path(), file=sys.stderr)


def cmd_did(args):
    """Look up a DID by hex value or text: the registry name, matching signals, and the modules that answer."""
    reg = decode.load_dids()
    sigs = decode.load()
    q = args.name.strip()
    hex_q = bool(re.fullmatch(r"[0-9a-fA-F]{1,4}", q))
    reg_rows = []
    sig_rows = []
    modules: list[str] = []
    if hex_q:
        d = int(q, 16)
        if d in reg:
            reg_rows = [(d, reg[d])]
        sig_rows = [s for s in sigs if int(s["did"], 16) == d]
        if os.path.exists(os.path.join(store.root(), "docs", "did-map.csv")):
            modules = sorted({m for m, rows in load_didmap().items()
                              for did, status, _ in rows if int(did, 16) == d and status == "ok"})
    else:
        reg_rows = sorted((d, e) for d, e in reg.items() if q.lower() in str(e.get("name", "")).lower())
        sig_rows = [s for s in sigs if q.lower() in s["id"].lower() or q.lower() in s["name"].lower()]
    if not (reg_rows or sig_rows or modules):
        raise SystemExit("no DID or signal matches %r (searched catalogue/dids.yaml, catalogue/signals.yaml%s)"
                         % (q, " and docs/did-map.csv" if hex_q else ""))
    if getattr(args, "json", False):
        print(json.dumps({"registry": [{"did": "%04X" % d, **e} for d, e in reg_rows],
                          "signals": sig_rows, "modules": modules}, indent=1, sort_keys=True))
        return
    for d, e in reg_rows:
        print("%04X  %-44s %s%s" % (d, e.get("name", "?"), e.get("family", ""), " masked" if e.get("masked") else ""))
        if e.get("note"):
            print("      %s" % e["note"])
    for sig in sig_rows:
        print("%s:%s  %-26s %s [%s]" % (sig["module"], sig["did"], sig["id"], sig["name"], sig["confidence"]))
    if modules:
        print("answers on: %s" % " ".join(modules))


def cmd_read(args):
    """Read one ID (MODULE:DID[,DID]) with the same guard as every other command; masked values print as zeros."""
    tgt_s, sep, dids_s = args.spec.partition(":")
    if not sep:
        raise SystemExit("read needs MODULE:DID[,DID], e.g. 1601:E37B")
    try:
        tgt = int(tgt_s, 16)
        dids = [int(d, 16) for d in dids_s.split(",") if d.strip()]
    except ValueError:
        raise SystemExit("bad read spec %r: expected hex MODULE:DID[,DID]" % args.spec)
    if not dids:
        raise SystemExit("read needs at least one DID")
    if args.repeat < 1:
        raise SystemExit("--repeat must be 1 or more")
    if args.multi and len(dids) == 1:
        raise SystemExit("--multi needs at least two DIDs")
    lengths: dict[int, int] = {}
    if args.multi:
        path = os.path.join(store.root(), "docs", "did-map.csv")
        if os.path.exists(path):
            for did_s, status, n in load_didmap().get("%04X" % tgt, []):
                if status == "ok" and n:
                    lengths[int(did_s, 16)] = n
    link = Link(args)
    out = []
    try:
        for n in range(args.repeat):
            if args.multi:
                try:
                    r = link.do("read_dids", tgt, dids, 1.0)
                except (BlockedRead, CautionedRead) as e:
                    raise SystemExit(str(e))
                if r.status != "ok":
                    out.append({"module": "%04X" % tgt, "dids": ["%04X" % d for d in dids],
                                "status": r.status, "code": None if r.code is None else "%02X" % r.code})
                    if not getattr(args, "json", False):
                        print("%04X multi %s: %s" % (tgt, ",".join("%04X" % d for d in dids), r.text()))
                else:
                    body = r.data[1:]  # after 62
                    split, pos = [], 0
                    for did in dids:
                        ln = lengths.get(did)
                        if ln is None or body[pos:pos + 2] != struct.pack(">H", did) or len(body) < pos + 2 + ln:
                            split = None
                            break
                        split.append((did, body[pos + 2:pos + 2 + ln]))
                        pos += 2 + ln
                    withheld = any(withheld_key("%04X:%04X" % (tgt, d)) for d in dids)
                    if split is not None and withheld and pos != len(body):
                        split = None  # lengths that do not fit the reply could put identifier bytes in a neighbour
                    if split is None:
                        # Unsplit, the reply cannot be masked DID by DID: if it holds an identifier DID, give
                        # only its length.
                        rec = {"module": "%04X" % tgt, "dids": ["%04X" % d for d in dids], "status": "ok",
                               "split": False}
                        if withheld:
                            rec["raw_len"] = len(r.data)
                        else:
                            rec["raw"] = r.data.hex()
                        out.append(rec)
                        if not getattr(args, "json", False):
                            print("%04X multi: %s (no split: lengths unknown in docs/did-map.csv or the reply did "
                                  "not match them)" % (tgt, "raw not shown, %d bytes: it holds an identifier DID; "
                                                       "read those DIDs on their own" % len(r.data)
                                                       if withheld else "raw " + r.data.hex()))
                    else:
                        for did, payload in split:
                            rec = {"module": "%04X" % tgt, "did": "%04X" % did, "status": "ok",
                                   "data": stored_value(did, payload, tgt), "multi": True}
                            rec["text"] = "" if withheld_key("%04X:%04X" % (tgt, did)) else printable(payload)
                            shown = on_screen(tgt, did, rec["data"])
                            if "%04X:%04X" % (tgt, did) in PRIVATE_KEYS:
                                rec["data"], rec["private"] = "00" * len(payload), True
                            elif partly_private("%04X:%04X" % (tgt, did)):
                                rec["data"], rec["partly_private"] = shown, True
                            out.append(rec)
                            if not getattr(args, "json", False):
                                print("%04X %04X OK %s%s" % (tgt, did, shown,
                                                              "  " + rec["text"] if rec["text"] else ""))
            else:
                for did in dids:
                    try:
                        r = link.do("read_did", tgt, did)
                    except (BlockedRead, CautionedRead) as e:
                        raise SystemExit(str(e))
                    rec = {"module": "%04X" % tgt, "did": "%04X" % did, "status": r.status}
                    if r.status == "ok":
                        rec["data"] = stored_value(did, r.payload, tgt)
                        rec["text"] = "" if withheld_key("%04X:%04X" % (tgt, did)) else printable(r.payload)
                    elif r.code is not None:
                        rec["code"] = "%02X" % r.code
                        rec["nrc"] = nrc_name(r.code) if r.status == "nrc" else ""
                    shown = "OK " + on_screen(tgt, did, rec["data"]) if r.status == "ok" else r.text()
                    if r.status == "ok" and "%04X:%04X" % (tgt, did) in PRIVATE_KEYS:
                        rec["data"], rec["private"] = "00" * len(r.payload), True  # zeros, as export and known give it
                    elif r.status == "ok" and partly_private("%04X:%04X" % (tgt, did)):
                        rec["data"], rec["partly_private"] = on_screen(tgt, did, rec["data"]), True
                    out.append(rec)
                    if not getattr(args, "json", False):
                        print("%04X %04X %s%s" % (tgt, did, shown, "  " + rec["text"] if rec.get("text") else ""))
            if args.interval and n + 1 < args.repeat:
                time.sleep(args.interval)
    finally:
        link.close()
    if getattr(args, "json", False):
        print(json.dumps(out, indent=1, sort_keys=True))


# Service 24 scalingByte, high nibble: the type of the value (ISO 14229-1, annex C). The low nibble is the number
# of bytes: of the value itself, or, for the four types in SCALING_EXT, of the extension bytes that follow.
SCALING_TYPES = {0x0: "unsigned number", 0x1: "signed number", 0x2: "bit map without mask", 0x3: "bit map with mask",
                 0x4: "binary coded decimal", 0x5: "state encoded", 0x6: "ASCII", 0x7: "signed floating point",
                 0x8: "packet", 0x9: "formula", 0xA: "unit or format", 0xB: "state and connection type"}
SCALING_EXT = {0x2, 0x9, 0xA, 0xB}
SCALING_SILENT = 3  # unanswered scaling requests in a row, the module still answering, before the command gives up on it


def scaling_fields(data: bytes) -> list[str] | None:
    """A scaling answer (after 64 and the DID) as readable fields, or None if it does not parse. A reading aid only:
    the raw bytes are what is stored."""
    out, pos = [], 0
    while pos < len(data):
        kind, n = data[pos] >> 4, data[pos] & 0x0F
        if kind not in SCALING_TYPES:
            return None
        pos += 1
        if kind in SCALING_EXT:
            if pos + n > len(data):
                return None
            out.append("%s %s" % (SCALING_TYPES[kind], data[pos:pos + n].hex() or "(no bytes)"))
            pos += n
        else:
            out.append("%s, %d byte%s" % (SCALING_TYPES[kind], n, "" if n == 1 else "s"))
    return out or None


def scaling_path(target: int) -> str:
    """Apart from scan-<TGT>.jsonl: a scaling answer is not a value, and nothing that builds the DID map reads this file."""
    return os.path.join(store.run_dir(), "scaling-%04X.jsonl" % target)


def cmd_scaling(args):
    """Ask one module how it scales some DIDs (service 24, a read). Never yet sent to a car as of 2026-12-28.

    Parked only: the car must read Park first. The module's fault code lists are read before and after. Each DID is
    asked once; a hazard on a DID covers its scaling read too, and a DID recorded as hazard or suspect on this module
    is not asked. If the module goes silent while the gateway still answers, the request is recorded as suspect and
    never sent again. Answers go to runs/<date>/scaling-<TGT>.jsonl."""
    target = args.target
    refuse_broadcast([target])
    dids: list[int] = []
    for word in args.dids:
        for part in word.split(","):
            if part.strip():
                if not re.fullmatch(r"[0-9A-Fa-f]{1,4}", part.strip()):
                    raise SystemExit("scaling: %r is not a DID (0000-FFFF, one at a time or a comma list); nothing sent" % part.strip())
                dids.append(hexint(part))
    if not dids:
        raise SystemExit("scaling needs at least one DID")
    never = {d for d, r in store.load_scans(target).items() if r["status"] in ("hazard", "suspect")}
    # and the suspects of earlier scaling requests and of extended-session scans: a hazard on a DID covers its scaling read
    for name in ("scaling-%04X.jsonl" % target, "ext-%04X.jsonl" % target):
        for p in glob.glob(os.path.join(store.root(), "runs", "*", name)):
            never |= {int(r["did"], 16) for r in store.read_jsonl(p) if r.get("status") == "suspect" and "did" in r}
    todo = []
    for d in dict.fromkeys(dids):
        hazard = blocked_reason(target, d) or (None if args.allow_caution else caution_reason(target, d))
        if hides_text(d) or private_key("%04X:%04X" % (target, d)):
            print("skipping %04X: an identifier or position DID; its scaling is not asked" % d, file=sys.stderr)
        elif d in never:
            print("skipping %04X: recorded as a hazard or suspect on this module" % d, file=sys.stderr)
        elif hazard:
            print("skipping %s" % hazard, file=sys.stderr)
        else:
            todo.append(d)
    if not todo:
        raise SystemExit("nothing to ask")
    path = scaling_path(target)
    link = Link(args)

    def alive(addr: int, direct: bool = False) -> bool:
        """Three tries. `direct`: a dropped connection is raised, not hidden by a reconnect."""
        try:
            return any((link.c.tester_present(addr) if direct else link.do("tester_present", addr)).status in ("ok", "nrc")
                       for _ in range(3))
        except SystemExit:  # Link.do gave up reconnecting
            return False

    def suspect(recs: list[dict], why: str) -> None:
        for q in recs:
            store.append_jsonl(path, {"t": q["t"], "tgt": q["tgt"], "did": q["did"], "status": "suspect", "why": why})

    def named(recs: list[dict], first: bool = False) -> str:
        dids = list(dict.fromkeys(q["did"] for q in recs))
        return ("The" if first else "the") + (" request for %s is" % dids[0] if len(dids) == 1 else " requests for %s are" % ", ".join(dids))

    def dtcs() -> dict[str, str]:
        """A list, "NRC xx" where the module refuses it for good, or other words where it was not read (busy counts as
        not read: it says nothing about whether the module offers the list)."""
        out = {}
        for kind, req in (("stored", b"\x19\x02\xff"), ("supported", b"\x19\x0a")):
            r = link.do("request", target, req, 3.0)
            tries = 1
            while r.status == "nrc" and is_transient(r.code) and tries < RETRY_ATTEMPTS and not link.hurry:
                time.sleep(0.2 * tries)
                r = link.do("request", target, req, 3.0)
                tries += 1
            if r.status == "ok":
                out[kind] = r.data.hex()
            else:
                out[kind] = ("busy, " if r.status == "nrc" and is_transient(r.code) else "") + r.text()
        return out

    asked = answered = silent = 0
    stopped = ""
    failed = False  # the requests ended on something that needs a look at the car
    stop_asked = 0  # the signal that asked for a stop

    def on_stop(signum, frame) -> None:
        # Nothing is raised: the request in flight is answered or times out within seconds, and what it did to the
        # module is then checked and recorded as usual. The loop ends before the next request.
        nonlocal stop_asked
        stop_asked = signum
        link.hurry = True

    old_stops = {sig: signal.getsignal(sig) for sig in XSCAN_STOPS}
    try:
        for sig, was_set in old_stops.items():
            if not (sig == signal.SIGHUP and was_set == signal.SIG_IGN):  # started with nohup: keep ignoring it
                signal.signal(sig, on_stop)
        gear = link.do("read_did", *PARK_GEAR)
        if gear.status != "ok":
            gear = link.do("read_did", *PARK_GEAR)
        if gear.status != "ok" or gear.payload != b"\x00":
            raise SystemExit("refusing: the car does not read Park (%04X:%04X %s). Scaling reads are parked only."
                             % (PARK_GEAR[0], PARK_GEAR[1], gear.text()))
        parked = time.monotonic()
        mode = link.do("read_did", target, USAGE_MODE_DID)
        if mode.status == "nack":
            raise SystemExit(explain_nack(mode.code or 0, target))
        before = dtcs()
        if before["stored"][:2] != "59" and before["stored"][:3] != "NRC":
            raise SystemExit("refusing: the stored fault codes of %04X could not be read first (%s), so a change could not be seen"
                             % (target, before["stored"]))
        store.append_jsonl(path, {"v": 1, "tool": __version__, "commit": os.environ.get("P4_COMMIT", ""), "run": store.stamp(),
                                  "service": "24", "usage_mode": mode.payload.hex() if mode.status == "ok" else mode.text(),
                                  "timeout": args.timeout, "dtc_before": before})
        # What may be the cause of a drop or a silence noticed now: the last answered request and every unanswered one
        # after it (as xscan's latest()). The harm may only show one request later.
        open_recs: list[dict] = []
        for did in todo:
            if stop_asked:
                stopped = "stopped on request before the request for %04X; %d of %d DIDs asked" % (did, asked, len(todo))
                break
            if time.monotonic() - parked > XSCAN_PARK_S:
                try:  # direct: a connection the last request dropped must be seen here, not hidden by a reconnect
                    gear = link.c.read_did(*PARK_GEAR)
                    if gear.status != "ok":
                        gear = link.c.read_did(*PARK_GEAR)
                except ConnectionLost as e:
                    suspect(open_recs, "the connection dropped just after this request (%s)" % e)
                    stopped = "the connection dropped after the last request (%s)%s" % (
                        e, "; %s recorded as suspect and will not be sent again" % named(open_recs) if open_recs else "")
                    failed = True
                    break
                if gear.status != "ok" or gear.payload != b"\x00":
                    stopped = "the car no longer reads Park (%04X:%04X %s); not asking further" % (PARK_GEAR[0], PARK_GEAR[1], gear.text())
                    # Park not read at all: the last requests may be why. Direct, so that a dropped connection is seen.
                    if gear.status != "ok" and open_recs:
                        gateway = link.c.gateway or GATEWAY
                        try:
                            gone = not alive(target, direct=True)
                        except ConnectionLost as e:
                            gone = False
                            suspect(open_recs, "the connection dropped just after this request (%s)" % e)
                            stopped += ". The connection dropped (%s): %s recorded as suspect and will not be sent again" % (e, named(open_recs))
                        if gone and alive(PARK_GEAR[0] if target == gateway else gateway):
                            suspect(open_recs, "%04X stopped answering after this request; the gateway still answered" % target)
                            stopped += ". %04X has stopped answering: %s recorded as suspect and will not be sent again" % (target, named(open_recs))
                    failed = True
                    break
                parked = time.monotonic()
            rec: dict = {"t": store.stamp(), "tgt": "%04X" % target, "did": "%04X" % did, "status": "timeout"}
            asked += 1
            try:
                # link.c, not link.do: a request that drops the connection is never sent again by a reconnect
                # Sent once, also when the module says busy: that answer is recorded as retryable for a later run.
                r = link.c.read_scaling(target, did, args.timeout)
            except ConnectionLost as e:
                suspect(open_recs + [rec], "the connection dropped at or just after this request (%s)" % e)
                stopped = ("the connection dropped at %04X (%s); %s recorded as suspect and will not be sent again"
                           % (did, e, named(open_recs + [rec])))
                failed = True
                break
            rec["status"] = r.status
            if r.status == "nack":
                suspect(open_recs + [rec], "refused by the gateway at or just after this request: %s" % explain_nack(r.code or 0, target))
                stopped = "%s (%s recorded as suspect and will not be sent again)" % (explain_nack(r.code or 0, target), named(open_recs + [rec]))
                failed = True
                break
            if r.status == "timeout":
                try:
                    answering = alive(target, direct=True)
                except ConnectionLost as e:
                    suspect(open_recs + [rec], "the connection dropped just after this request (%s)" % e)
                    stopped = ("the connection dropped just after the request for %04X (%s); %s recorded as suspect and will "
                               "not be sent again" % (did, e, named(open_recs + [rec])))
                    failed = True
                    break
                if not answering:
                    gateway = link.c.gateway or GATEWAY
                    if alive(PARK_GEAR[0] if target == gateway else gateway):
                        suspect(open_recs + [rec], "%04X stopped answering at or just after this request; the gateway still answered" % target)
                        stopped = ("%04X stopped answering at the scaling request for %04X; the gateway still answers. %s recorded "
                                   "as suspect and will not be sent again. Check the car before any further read."
                                   % (target, did, named(open_recs + [rec], True)))
                    else:
                        stopped = "the car stopped answering at %04X (the gateway too); that request was not recorded" % did
                    failed = True
                    break
                store.append_jsonl(path, rec)
                open_recs.append(rec)
                print("%04X %04X scaling: no response" % (target, did), flush=True)
                silent += 1
                if silent >= SCALING_SILENT:
                    stopped = "%d scaling requests in a row went unanswered with %04X still answering; not asking further" % (silent, target)
                    failed = True  # the list was not finished
                    break
                continue
            silent = 0
            open_recs = [rec]
            if r.status == "ok":
                answered += 1
                rec["data"] = r.payload.hex()
                fields = scaling_fields(r.payload)
                print("%04X %04X scaling OK %s%s" % (target, did, rec["data"], "  " + "; ".join(fields) if fields else ""), flush=True)
            else:
                rec["code"] = "%02X" % (r.code or 0)
                if is_transient(r.code):
                    rec["retryable"] = True
                print("%04X %04X scaling: %s (%s)" % (target, did, r.text(), nrc_name(r.code or 0)), flush=True)
            store.append_jsonl(path, rec)
            if r.status == "nrc" and r.code in (0x11, 0x7F):
                stopped = "%04X does not offer service 24 in this session (%s); not asking further" % (target, nrc_name(r.code or 0))
                break
        if not failed and open_recs:
            # Is the module still there, on the same connection? A drop or a silence the last requests caused would
            # otherwise be hidden by the reconnect of the fault code read below.
            try:
                still = alive(target, direct=True)
            except ConnectionLost as e:
                still = None
                suspect(open_recs, "the connection dropped just after this request (%s)" % e)
                stopped = "the connection dropped after the last request (%s); %s recorded as suspect and will not be sent again" % (
                    e, named(open_recs))
                failed = True
            if still is False:
                gateway = link.c.gateway or GATEWAY
                if alive(PARK_GEAR[0] if target == gateway else gateway):
                    suspect(open_recs, "%04X stopped answering after this request; the gateway still answered" % target)
                    stopped = ("%04X stopped answering after the last scaling request; the gateway still answers. %s recorded as "
                               "suspect and will not be sent again. Check the car before any further read."
                               % (target, named(open_recs, True)))
                else:
                    stopped = "the car stopped answering after %s (the gateway too); nothing was recorded as suspect" % open_recs[-1]["did"]
                failed = True
        try:
            after = dtcs()
        except SystemExit:
            after = {"stored": "not read", "supported": "not read"}
        store.append_jsonl(path, {"t": store.stamp(), "tgt": "%04X" % target, "event": "dtc-after", "dtc_after": after})
    finally:
        link.close()
        for sig, was_set in old_stops.items():
            signal.signal(sig, was_set)
    print("%04X: %d scaling requests sent, %d answered" % (target, asked, answered))
    if stopped:
        print(stopped, file=sys.stderr)
    problems = []
    said = []
    for kind in ("stored", "supported"):
        if before[kind][:2] == "59" and after[kind][:2] == "59":
            if before[kind] != after[kind]:
                problems.append("%s fault codes differ after the scaling requests: run ./p4 dtc %04X and compare" % (kind, target))
            else:
                said.append("%s unchanged" % kind)
        elif before[kind] == after[kind] and before[kind][:3] == "NRC":
            said.append("%s not compared (%04X refuses that list: %s)" % (kind, target, before[kind]))
        else:
            problems.append("%s fault codes could not be compared (before: %s, after: %s)"
                            % (kind, "read" if before[kind][:2] == "59" else before[kind],
                               "read" if after[kind][:2] == "59" else after[kind]))
    for msg in problems:
        print("WARNING: %04X %s" % (target, msg), file=sys.stderr)
    print("%04X fault codes: %s" % (target, "; ".join(said) or "nothing compared"))
    if problems or failed:
        raise SystemExit(1)
    if stop_asked:
        raise SystemExit(128 + stop_asked)


def cmd_powermode(args):
    """Ask the gateway DoIP's two status questions over UDP: its diagnostic power mode and its entity status. No
    diagnostic connection is made and no module is asked. Never yet sent to a car as of 2026-12-28."""
    kinds = {"power": doipudp.POWER_MODE, "entity": doipudp.ENTITY_STATUS}
    wanted = [args.only] if args.only else ["power", "entity"]
    out = []
    path = os.path.join(store.run_dir(), "powermode.jsonl")
    for name in wanted:
        try:
            r = doipudp.ask(args.host, kinds[name], args.port, args.timeout)
        except doipudp.UdpRefused as e:
            raise SystemExit(str(e))
        rec = {"t": store.stamp(), "kind": name, "status": r.status}
        if r.status == "ok":
            rec["data"] = r.data.hex()
            rec["text"] = doipudp.power_mode_text(r.data) if name == "power" else doipudp.entity_status_text(r.data)
        elif r.status == "nack":
            rec["code"] = "%02X" % (r.code or 0)
        elif r.note:
            rec["note"] = r.note
        store.append_jsonl(path, rec)
        out.append(rec)
        if not getattr(args, "json", False):
            what = "power mode" if name == "power" else "entity status"
            print("%s: %s" % (what, rec["text"] + " (" + rec["data"] + ")" if r.status == "ok" else r.text()))
    if getattr(args, "json", False):
        print(json.dumps(out, indent=1, sort_keys=True))
    if not all(r["status"] == "ok" for r in out):
        raise SystemExit(1)


def cmd_import_legacy(args):
    reads = os.path.join(store.root(), "local", "reads")
    logs = store.import_legacy_logs(sorted(glob.glob(os.path.join(reads, "*poll*.log")) + glob.glob(os.path.join(reads, "epb-status.log"))), args.date)
    for name, (n, bad) in logs.items():
        print("%s: %d lines%s" % (name, n, ", %d not understood" % bad if bad else ""))
    paths = sorted(glob.glob(os.path.join(store.root(), "local", "reads", "*sweep*.txt"))
                   + glob.glob(os.path.join(store.root(), "local", "reads", "unknown-*.txt"))
                   + glob.glob(os.path.join(store.root(), "local", "reads", "*-probe.txt")))
    existing = glob.glob(os.path.join(store.root(), "runs", args.date, "scan-*.jsonl"))
    if existing and logs:
        print("runs/%s already has scan files: left as they are" % args.date)
        return
    if existing:
        raise SystemExit("runs/%s already has scan files; delete them to re-import" % args.date)
    for tgt, n in sorted(store.import_legacy(paths, args.date).items()):
        print("%s: %d DIDs" % (tgt, n))


MULTITEST_SIZES = "2,4,8,16"
MULTITEST_TIMEOUT = 3.0  # for a request of several DIDs: a slow answer is a result to record, not a missing one


def cmd_multitest(args):
    """What one module does with several DIDs in one request (0x22), and whether that reads faster.

    First every DID is read alone: the ones that answer are the test's DIDs, and their value lengths are what a
    reply is cut by. Then, for each request size in turn, the DIDs are asked for in requests of that size, each
    request with single reads of the same DIDs straight before and straight after it. A value from the request must
    equal one of the two beside it; when it equals neither it counts as "moved" if the two single reads differ
    (the value was changing, so it could not be checked) and as "differs" if they agree. The test stops at the first
    request that is refused, not answered, cannot be cut, leaves a DID out or holds a value that differs, and at the
    first single read beside a request that fails: it tries no larger size and does not repeat the request. A size
    passes when none of that happened and at least one value was equal. If the module then answers nothing (no
    single read, no TesterPresent), the command ends at once with an error. Caution DIDs and DIDs that hold an
    identifier or are private are never part of it.
    One line per run goes to runs/<date>/multitest-<MODULE>.jsonl."""
    try:
        sizes = sorted({int(x) for x in args.sizes.split(",")})
    except ValueError:
        raise SystemExit("--sizes needs whole numbers, e.g. %s" % MULTITEST_SIZES)
    if not sizes or sizes[0] < 2:
        raise SystemExit("--sizes: every size is 2 or more (DIDs in one request)")
    if args.rounds < 1:
        raise SystemExit("--rounds must be 1 or more")
    if args.max_dids < 2:
        raise SystemExit("--max-dids must be 2 or more")
    # Never a caution DID here, whatever --allow-caution says.
    pairs = list(dict.fromkeys(parse_watch_specs([args.spec], hint="a caution DID is never part of a multitest")))
    tgt = pairs[0][0]
    private = [did for _, did in pairs if withheld_key("%04X:%04X" % (tgt, did))]
    dids = [did for _, did in pairs if did not in private][:None if args.spec.partition(":")[2].strip() else args.max_dids]
    say = (lambda *a, **k: None) if getattr(args, "json", False) else print
    c = connect(args)
    took: list[float] = []  # seconds of every single read that answered

    def alone(did: int) -> Result:
        t0 = time.monotonic()
        r = c.read_did(tgt, did)
        if r.status == "ok":
            took.append(time.monotonic() - t0)
        return r

    doc: dict = {"t": store.stamp(), "module": "%04X" % tgt, "rounds": args.rounds, "sizes": [], "best": None, "never_same": [], "fatal": None}
    fatal = None
    tried: set[int] = set()   # DIDs that came back in a request that was checked
    equal: set[int] = set()   # ...and were equal to a single read beside it at least once
    differed: set[int] = set()  # ...or differed from two single reads that agreed

    def beside(chunk: list[int], when: str, z: dict) -> dict[int, Result] | None:
        """Single reads of a request's DIDs. The first that fails ends the test (None): a request is only judged
        against two good single reads of every DID, and a module that has stopped answering is not asked again."""
        nonlocal fatal
        out: dict[int, Result] = {}
        for did in chunk:
            out[did] = alone(did)
            if out[did].status != "ok":
                z["stopped"] = "%04X:%04X alone %s: %s" % (tgt, did, when, out[did].text())
                if c.tester_present(tgt).status not in ("ok", "nrc"):  # a refusal is an answer
                    z["stopped"] += "; no answer to TesterPresent either"
                    fatal = ("%04X stopped answering after a request for %d DIDs (%s). Leave it alone; try `./p4 read %04X:%04X` in a "
                             "few minutes" % (tgt, len(chunk), ",".join("%04X" % d for d in chunk), tgt, chunk[0])
                             if when == "after the request" else
                             "%04X stopped answering single reads between requests: is the car asleep?" % tgt)
                return None
        return out

    def stop_on_signal(*_):
        raise KeyboardInterrupt  # docker stop (SIGTERM) or a closed terminal: the record below is still written
    handlers = {sig: signal.signal(sig, stop_on_signal) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        first = {did: alone(did) for did in dids}
        gone = ["%04X (%s)" % (did, r.text()) for did, r in first.items() if r.status != "ok"]
        dids = [did for did in dids if first[did].status == "ok"]
        length = {did: len(first[did].payload) for did in dids}
        names = ["%04X" % d for d in private]
        left = ([(", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]) + " (identifier or private)"]
                if private else []) + gone
        doc["left_out"] = ["%04X (identifier or private)" % d for d in private] + gone
        say("%04X: %d DIDs answer alone%s" % (tgt, len(dids), "; left out: " + ", ".join(left) if left else ""))
        if len(dids) < 2:
            raise SystemExit("%04X: fewer than two DIDs to test with (%d answered alone)" % (tgt, len(dids)))
        doc["dids"] = ["%04X" % d for d in dids]
        for size in [n for n in sizes if n <= len(dids)]:
            z: dict = {"size": size, "requests": 0, "ok": 0, "same": 0, "moved": 0, "differs": 0, "left_out": 0, "stopped": None}
            doc["sizes"].append(z)
            ms: list[float] = []
            in_ok = 0
            chunks = [dids[i:i + size] for i in range(0, len(dids), size)]
            for chunk in [ch for _ in range(args.rounds) for ch in chunks if len(ch) == size]:  # a shorter rest is not a request of this size
                before = beside(chunk, "before the next request", z)
                if before is None:
                    break
                t0 = time.monotonic()
                z["requests"] += 1
                try:
                    r = c.read_dids(tgt, chunk, MULTITEST_TIMEOUT)
                except ConnectionLost:
                    z["stopped"] = "connection lost at a request for %d DIDs (%s)" % (len(chunk), ",".join("%04X" % d for d in chunk))
                    raise
                dt = time.monotonic() - t0
                got = split_reply(r.data, {did: length[did] for did in chunk}) if r.status == "ok" else None
                if got is None:  # the test ends here; first, does the module still answer?
                    z["stopped"] = ("a reply that does not fit the lengths of the single reads (%d bytes for %s)" % (
                        len(r.data), ",".join("%04X" % d for d in chunk)) if r.status == "ok" else
                        "%s%s" % (r.text(), " (%s)" % nrc_name(r.code) if r.status == "nrc" and r.code is not None
                                  else " (%s)" % r.note if r.note else ""))
                    check = alone(chunk[0])
                    if check.status == "ok" and r.status == "timeout" and len(check.payload) != length[chunk[0]]:
                        z["stopped"] += ("; an answer of %d bytes where %d was expected came at the next single read (the request "
                                         "answered late?)" % (len(check.payload), length[chunk[0]]))
                    elif check.status == "ok":
                        z["stopped"] += " (single reads still answered)" if r.status == "timeout" else ""
                    elif c.tester_present(tgt).status in ("ok", "nrc"):
                        z["stopped"] += "; then %04X:%04X alone: %s" % (tgt, chunk[0], check.text())
                    else:
                        z["stopped"] += ", and no single read answered after it"
                        fatal = "%04X stopped answering after a request for %d DIDs (%s). Leave it alone; try `./p4 read %04X:%04X` in a few minutes" % (
                            tgt, len(chunk), ",".join("%04X" % d for d in chunk), tgt, chunk[0])
                    break
                after = beside(chunk, "after the request", z)
                if after is None:
                    break  # the request is not counted: its values were not checked on both sides
                z["ok"] += 1
                in_ok += len(got)
                ms.append(dt * 1000)
                for did in chunk:
                    b, a = before[did].payload, after[did].payload
                    if did not in got:
                        z["left_out"] += 1
                        z["stopped"] = z["stopped"] or "%04X:%04X left out of the reply, though it answers alone" % (tgt, did)
                        continue
                    tried.add(did)
                    if got[did] in (b, a):
                        z["same"] += 1
                        equal.add(did)
                    elif b == a:
                        differed.add(did)
                        z["differs"] += 1
                        z["stopped"] = z["stopped"] or "%04X:%04X read %s with others, %s alone before and after" % (
                            tgt, did, stored_value(did, got[did], tgt), stored_value(did, b, tgt))
                    else:
                        z["moved"] += 1  # the two single reads differ: the value was changing, so it could not be checked
                if z["stopped"]:
                    break
            z["ms_median"] = round(sorted(ms)[len(ms) // 2], 1) if ms else None
            z["dids_per_s"] = round(in_ok / (sum(ms) / 1000), 1) if ms and sum(ms) > 0 else None
            if not z["stopped"] and z["ok"] and not z["same"]:
                z["stopped"] = "no value could be checked: every one was changing between its two single reads"
            if z["stopped"]:
                break
            if z["ok"]:
                doc["best"] = size
    except ConnectionLost as e:
        fatal = "the gateway dropped the connection (%s)" % e
        if doc["sizes"]:
            was = doc["sizes"][-1]["stopped"]
            doc["sizes"][-1]["stopped"] = "%s; then the connection was lost" % was if was and not was.startswith("connection lost") else was or "connection lost"
    except BaseException:  # Ctrl-C or a fault of the tool: the record must not read as a size that ended clean
        if doc["sizes"]:
            doc["sizes"][-1]["stopped"] = doc["sizes"][-1]["stopped"] or "interrupted"
        raise
    finally:
        c.close()
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
        doc["single"] = {"reads": len(took), "ms_median": round(sorted(took)[len(took) // 2] * 1000, 1) if took else None,
                         "per_s": round(len(took) / sum(took), 1) if took and sum(took) > 0 else None}
        doc["never_same"] = ["%04X" % d for d in dids if d in tried - equal - differed]
        doc["fatal"] = fatal
        doc["untested"] = ["%04X" % d for d in dids if d not in tried] if "dids" in doc else []
        if "dids" in doc:
            store.append_jsonl(os.path.join(store.run_dir(), "multitest-%04X.jsonl" % tgt), doc)
    one = doc["single"]
    say("single reads: %s reads/s (median %s ms, %d reads)" % (one["per_s"], one["ms_median"], one["reads"]))
    say("%13s %9s %5s %10s %8s %6s %6s %6s %8s %9s" % ("DIDs/request", "requests", "ok", "median ms", "DIDs/s", "gain", "same", "moved", "differs", "left out"))
    for z in doc["sizes"]:
        gain = "%.1fx" % (z["dids_per_s"] / one["per_s"]) if z.get("dids_per_s") and one["per_s"] else "-"
        say("%13d %9d %5d %10s %8s %6s %6d %6d %8d %9d" % (z["size"], z["requests"], z["ok"], z["ms_median"] if z.get("ms_median") is not None else "-",
                                                         z["dids_per_s"] if z.get("dids_per_s") is not None else "-", gain, z["same"], z["moved"], z["differs"], z["left_out"]))
        if z["stopped"]:
            say("stopped at %d DIDs per request: %s" % (z["size"], z["stopped"]))
    skipped = [n for n in sizes if n > len(doc.get("dids", []))]
    if skipped and not (doc["sizes"] and doc["sizes"][-1]["stopped"]):
        say("not tried: %s DIDs per request (only %d DIDs in the test)" % (", ".join(map(str, skipped)), len(doc.get("dids", []))))
    best = next((z for z in doc["sizes"] if z["size"] == doc["best"]), None)
    if best:
        say("largest request that passed: %d DIDs, %s DIDs/s against %s single reads/s" % (best["size"], best["dids_per_s"], one["per_s"]))
    else:
        say("no request size passed")
    if doc["untested"] and doc["sizes"] and not doc["sizes"][-1]["stopped"]:
        say("in no request (the DIDs did not fill another one): %s" % ", ".join(doc["untested"]))
    if doc["never_same"]:
        say("never equal to a single read beside it (changing at every read, so not checked): %s" % ", ".join(doc["never_same"]))
    if getattr(args, "json", False):
        print(json.dumps(doc, indent=1, sort_keys=True))
    if fatal:
        raise SystemExit(fatal)


def cmd_pairtest(args):
    """Can two modules be read at the same time? Each gets its own single-DID read, both sent without waiting in between.

    Each module has two DIDs in the test: one that answers and one it refuses. A round holds four pairs (both
    answer, both refused, one of each, both ways round), the module asked first changing every round, and each pair
    has the same two reads one at a time straight before it, which give the comparison. A pair is ok when both
    modules answer as they did alone; a value that differs is read alone once more, and is right when it equals that.
    When all three differ the value was changing and could not be checked: the pair counts as "moved", not as ok. The
    test stops at the first answer that is missing, refused otherwise or of another length, or a value that differs
    from two single reads that agree. It passes only if each module's value was right in a pair at least once.
    One line per run goes to runs/<date>/pairtest-<MODULE>-<MODULE>.jsonl."""
    if args.rounds < 1:
        raise SystemExit("--rounds must be 1 or more")
    specs = args.modules
    want: dict[int, tuple[int, int]] = {}  # module -> the DID that answers, the DID it refuses
    for spec in specs:
        if spec.partition(":")[2].count(",") != 1:
            raise SystemExit("%s: give MODULE:ANSWERS,REFUSED, e.g. 1A27:40A3,40A0" % spec)
        pairs = parse_watch_specs([spec], hint="a caution DID is never part of a pairtest")  # never one here, whatever --allow-caution says
        if len(set(pairs)) != 2:
            raise SystemExit("%s: two different DIDs that may be read are needed" % spec)
        tgt = pairs[0][0]
        private = [did for _, did in pairs if withheld_key("%04X:%04X" % (tgt, did))]
        if private:
            raise SystemExit("%04X:%04X holds an identifier or is private: choose another DID" % (tgt, private[0]))
        want[tgt] = (pairs[0][1], pairs[1][1])
    if len(want) != 2:
        raise SystemExit("two different modules are needed")
    a, b = want
    say = (lambda *x, **k: None) if getattr(args, "json", False) else print
    kinds = {"both answer": (0, 0), "both refused": (1, 1), "%04X answers" % a: (0, 1), "%04X answers" % b: (1, 0)}
    doc: dict = {"t": store.stamp(), "modules": ["%04X" % a, "%04X" % b], "dids": {"%04X" % t: ["%04X" % d for d in want[t]] for t in want},
                 "rounds": args.rounds, "kinds": [], "stopped": None, "fatal": None}
    rows: dict[str, dict] = {k: {"kind": k, "pairs": 0, "ok": 0, "moved": 0} for k in kinds}
    ms: dict[str, dict[str, list[float]]] = {k: {"alone": [], "pair": []} for k in kinds}
    doc["kinds"] = list(rows.values())
    right = dict.fromkeys(want, 0)  # pairs in which the module's value was checked and right
    at = "the start"  # what was being asked when the connection went
    c = connect(args)

    def stop(why: str) -> None:
        """Into the record at once, so that nothing seen is lost if the connection goes next."""
        doc["stopped"] = "%s; %s" % (doc["stopped"], why) if doc["stopped"] else why

    def is_fatal(why: str) -> None:
        doc["fatal"] = "%s. %s" % (doc["fatal"], why) if doc["fatal"] else why

    def show(r: Result, tgt: int, did: int) -> str:
        return "%04X:%04X %s" % (tgt, did, "OK " + stored_value(did, r.payload, tgt) if r.status == "ok" else r.text())

    def alone(tgt: int, did: int) -> tuple[Result, float]:
        t0 = time.monotonic()
        return c.read_did(tgt, did), time.monotonic() - t0

    def one_pair(kind: str, order: list[int]) -> None:
        """One pair and its single reads. What ends the test goes to stop()."""
        nonlocal at
        row, dids = rows[kind], {t: want[t][kinds[kind][[a, b].index(t)]] for t in order}
        name = "a pair (%s, %04X asked first)" % (kind, order[0])
        before: dict[int, Result] = {}
        spent = 0.0
        at = "the single reads before " + name
        for t in order:
            before[t], dt = alone(t, dids[t])
            spent += dt
            if before[t].status != ("ok" if dids[t] == want[t][0] else "nrc") or is_transient(before[t].code):  # busy is no refusal
                return stop("alone before a pair: %s" % show(before[t], t, dids[t]))
        row["pairs"] += 1
        at = name
        got = c.read_each({t: dids[t] for t in order})
        differs = []
        for t in order:
            r, was = got[t][0], before[t]
            if r == was:
                right[t] += r.status == "ok"
            elif r.status == was.status == "ok" and len(r.payload) == len(was.payload):
                differs.append(t)
            else:
                stop("in a pair: %s; alone just before: %s" % (show(r, t, dids[t]), show(was, t, dids[t])))
        at = "a single read after " + name
        moved = False
        for t in differs:
            said = "in a pair: %s; alone just before: %s" % (show(got[t][0], t, dids[t]), show(before[t], t, dids[t]))
            try:
                again, _ = alone(t, dids[t])
            except BaseException:
                stop(said)
                for u in differs[differs.index(t) + 1:]:
                    stop("in a pair: %s; alone just before: %s" % (show(got[u][0], u, dids[u]), show(before[u], u, dids[u])))
                raise
            if again == got[t][0]:
                right[t] += 1
            elif again.status == "ok" and again.payload != before[t].payload and len(again.payload) == len(before[t].payload):
                moved = True
            else:
                stop("%s; alone just after: %s" % (said, show(again, t, dids[t])))
        if doc["stopped"]:
            return None
        row["moved" if moved else "ok"] += 1
        ms[kind]["alone"].append(spent * 1000)
        ms[kind]["pair"].append(max(dt for _, dt in got.values()) * 1000)
        return None

    def stop_on_signal(*_):
        raise KeyboardInterrupt  # docker stop (SIGTERM) or a closed terminal: the record below is still written
    handlers = {sig: signal.signal(sig, stop_on_signal) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        for n in range(args.rounds):
            for kind in kinds:
                one_pair(kind, [a, b] if n % 2 == 0 else [b, a])
                if doc["stopped"]:
                    break
            if doc["stopped"]:
                break
        for t in (a, b):  # does each still answer?
            at = "the closing read of %04X" % t
            r, _ = alone(t, want[t][0])
            if r.status != "ok":
                stop("alone at the end: " + show(r, t, want[t][0]))
                if c.tester_present(t).status not in ("ok", "nrc"):  # a refusal is an answer
                    is_fatal("%04X answers neither a read nor TesterPresent. Leave it alone; try `./p4 read %04X:%04X` in a few minutes" % (t, t, want[t][0]))
        if not doc["stopped"]:
            for t in (a, b):
                if not right[t]:
                    stop("%04X:%04X was changing in every pair, so its value could not be checked" % (t, want[t][0]))
    except ConnectionLost as e:
        is_fatal("the gateway dropped the connection at %s (%s)" % (at, e))
        stop("connection lost at " + at)
    except BaseException:  # Ctrl-C or a fault of the tool: the record must not read as a test that ended clean
        stop("interrupted at " + at)
        raise
    finally:
        c.close()
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
        for k, row in rows.items():
            for name, v in ms[k].items():
                row[name + "_ms"] = round(statistics.median(v), 1) if v else None
                row[name + "_max_ms"] = round(max(v), 1) if v else None  # one stall in many pairs would not show in the median
            row["gain"] = round(row["alone_ms"] / row["pair_ms"], 2) if row["alone_ms"] and row["pair_ms"] else None
        store.append_jsonl(os.path.join(store.run_dir(), "pairtest-%04X-%04X.jsonl" % (a, b)), doc)
    say("%-14s %6s %5s %6s %18s %15s %6s   %s" % ("pair", "pairs", "ok", "moved", "one at a time, ms", "together, ms", "gain", "slowest, ms: one at a time, together"))
    for row in rows.values():
        say("%-14s %6d %5d %6d %18s %15s %6s   %s, %s" % (row["kind"], row["pairs"], row["ok"], row["moved"], row["alone_ms"] or "-", row["pair_ms"] or "-",
                                             "%.2fx" % row["gain"] if row["gain"] else "-", row["alone_max_ms"] or "-", row["pair_max_ms"] or "-"))
    moved = sum(row["moved"] for row in rows.values())
    say("stopped: %s" % doc["stopped"] if doc["stopped"] else "every pair answered as the single reads did" if not moved else
        "every pair that could be checked answered as the single reads did; in %d a value was changing" % moved)
    if getattr(args, "json", False):
        print(json.dumps(doc, indent=1, sort_keys=True))
    if doc["fatal"] or doc["stopped"]:
        raise SystemExit(doc["fatal"] or 1)


def cmd_didmap(args):
    """Regenerate docs/did-map.csv and docs/coverage.csv from runs/. did-map: every DID that answered OK plus
    DIDs that exist but refuse with NRC 22/33. coverage: per module, counts only (DIDs tried, answering, refused),
    for the public site's scan counts. Values are never exported.
    The extended-session scans add rows marked `extended` in the session column: DIDs that answer only there, and
    DIDs refused there with NRC 33 that are refused with NRC 31 in the default session. coverage is default only.
    --check exits 1 when either file on disk is stale (used by scripts/prepublish-check.sh)."""
    files = sorted(glob.glob(os.path.join(store.root(), "runs", "*", "scan-*.jsonl")))
    if not files:
        raise SystemExit("no runs/*/scan-*.jsonl here; nothing to export")
    best: dict[tuple[str, str], tuple[int, dict]] = {}
    tried: dict[str, set[str]] = {}  # same definition as the private status site: any record counts as tried
    for path in files:
        for rec in store.read_jsonl(path):
            if "did" not in rec:
                continue  # run header
            tried.setdefault(rec["tgt"].upper(), set()).add(rec["did"].upper())
            rank = {"ok": 2, "nrc": 1}.get(rec["status"], 0)
            if store.retryable(rec):
                rank = 0  # a transient refusal is not a map fact
            key = (rec["tgt"].upper(), rec["did"].upper())
            if key not in best or rank >= best[key][0]:
                best[key] = (rank, rec)
    extended: dict[tuple[str, str], dict] = {}
    for path in sorted(glob.glob(os.path.join(store.root(), "runs", "*", "ext-*.jsonl"))):
        for rec in store.read_jsonl(path):
            if "did" not in rec or rec["status"] not in ("ok", "nrc") or store.retryable(rec):
                continue  # header, event, unanswered or suspect: nothing about the DID
            key = (rec["tgt"].upper(), rec["did"].upper())
            if extended.get(key, {}).get("status") != "ok":  # an answer once seen stays
                extended[key] = rec
    added = {}
    for key, rec in extended.items():
        default = best.get(key, (0, {}))[1]
        if default.get("status") != "nrc" or store.retryable(default):
            continue  # answers there too, or was never refused there: no claim
        if rec["status"] == "ok":
            added[key] = "%s,%s,ok,%d,,extended" % (*key, len(rec.get("data", "")) // 2)
        elif rec.get("code") == "33" and default.get("code") == "31":
            added[key] = "%s,%s,nrc,,33,extended" % key
    rows = ["module,did,status,length_bytes,nrc,session"]
    answering: dict[str, int] = {}
    refused: dict[str, int] = {}
    for (tgt, did), (_, rec) in sorted(best.items()):
        if store.retryable(rec):
            continue  # a transient refusal is not a DID fact
        if rec["status"] == "ok":
            rows.append("%s,%s,ok,%d,,default" % (tgt, did, len(rec.get("data", "")) // 2))
            answering[tgt.upper()] = answering.get(tgt.upper(), 0) + 1
        elif rec["status"] == "nrc" and rec.get("code") in ("22", "33"):
            rows.append("%s,%s,nrc,,%s,default" % (tgt, did, rec["code"]))
            refused[tgt.upper()] = refused.get(tgt.upper(), 0) + 1
    rows[1:] = sorted(rows[1:] + list(added.values()), key=lambda r: r.split(",")[:2] + [r.split(",")[-1]])
    cov = ["module,dids_tried,dids_answering,refused"]
    for m in sorted(tried):
        cov.append("%s,%d,%d,%d" % (m, len(tried[m]), answering.get(m, 0), refused.get(m, 0)))
    outputs = {"did-map.csv": "\n".join(rows) + "\n", "coverage.csv": "\n".join(cov) + "\n"}
    docs = os.path.join(store.root(), "docs")
    if args.check:
        stale = []
        for name, text in outputs.items():
            path = os.path.join(docs, name)
            if not os.path.exists(path):
                stale.append(name)
                continue
            with open(path) as f:
                if f.read() != text:
                    stale.append(name)
        if stale:
            print("stale: %s" % ", ".join("docs/" + n for n in stale), file=sys.stderr)
            raise SystemExit(1)
        print("docs/did-map.csv (%d DIDs) and docs/coverage.csv (%d modules) are up to date" % (len(rows) - 1, len(cov) - 1))
        return
    os.makedirs(docs, exist_ok=True)
    for name, text in outputs.items():
        out = os.path.join(docs, name)
        tmp = out + ".tmp"
        with open(tmp, "w") as f:
            f.write(text)
        os.replace(tmp, out)
    print("%s: %d DIDs; docs/coverage.csv: %d modules" % (os.path.join(docs, "did-map.csv"), len(rows) - 1, len(cov) - 1))


# -- offline analysis ----------------------------------------------------------
# Text extraction and masking live in privacy.py (shared with web/); readable_text is imported above.
def cmd_strings(args):
    """Readable text in every answered DID of the given modules, identifiers masked.

    Masked DIDs (VIN, serials: recorded as zeros) and the private readings (privacy.PRIVATE_KEYS) are left out;
    other identity DIDs (part numbers etc.) are searched like any DID, relying on the masking."""
    names = decode.load_dids() if getattr(args, "names", False) else {}
    rows = []
    for tgt in targets(args):
        for did, rec in sorted(store.load_scans(tgt).items()):
            if rec["status"] != "ok" or private_key("%04X:%04X" % (tgt, did)):
                continue
            raw = export_value(did, rec.get("data") or "")  # older runs hold the real identifiers in ED20/EDA0/F13F
            text = readable_text(raw) or " | ".join(readable_runs(raw))
            if text:
                rows.append({"module": "%04X" % tgt, "did": "%04X" % did, "text": text,
                             "name": names.get(did, {}).get("name", "")})
                if not getattr(args, "json", False):
                    print("%04X:%04X %s%s" % (tgt, did, text,
                                              "  [" + names[did]["name"] + "]" if did in names else ""))
    if getattr(args, "json", False):
        print(json.dumps(rows, indent=1, sort_keys=True))


# Watch lines that record a value change: CHANGE, and the hidden kinds (MUTED, noisy, baseline-noise).
# New logs start with a full ISO timestamp (with milliseconds since 2026-12-27); old ones (and hand-written test
# logs) with HH:MM:SS. All parse, to the whole second.
WATCH_LINE = re.compile(r"^(?:\d{4}-\d\d-\d\dT)?\d\d:\d\d:\d\d(?:\.\d+)?(?:[+-]\d\d:\d\d)? (\S+) "
                        r"(CHANGE|MUTED after|noisy|baseline-noise) (.*)$")


def watch_changes(path: str, day: datetime.date):
    """(changes, first, last) of a watch log: changes are (local time, text) for every line that records a
    value change; first/last are the log's time span. Dates as analysis.Clock (run directory plus midnight
    rollover for old HH:MM:SS lines). Pass lines are left out of the span, so a log gives the same span whether or
    not it has them."""
    out = []
    first = prev = None
    clock = analysis.Clock(day)
    with open(path) as f:
        for line in f:
            t = clock(line)
            if t is None or analysis.is_pass(line) or analysis.is_note(line):
                continue
            first = first or t
            prev = t
            c = WATCH_LINE.match(line.rstrip("\n"))
            if c:
                kind = "" if c.group(2) == "CHANGE" else c.group(2).split()[0] + " "
                out.append((t, "%s %s%s" % (c.group(1), kind, screen_change(c.group(1), c.group(3)))))
    return out, first, prev


def cmd_correlate(args):
    """For each mark of a run day, the watch changes from --before s before it to --after s after it.
    Reads watch logs from that day and the day before (a watch started before midnight logs there)."""
    try:
        day = datetime.date.fromisoformat(args.date)
    except ValueError:
        raise SystemExit("date must be YYYY-MM-DD, got %r" % args.date)
    if any(os.path.basename(n) != n for n in args.logs):
        raise SystemExit("log names are file names inside runs/<date>/, not paths")
    d = os.path.join(store.root(), "runs", day.isoformat())
    marks_path = os.path.join(d, "marks.jsonl")
    if not os.path.exists(marks_path):
        raise SystemExit("no marks for %s (%s)" % (args.date, marks_path))
    if args.logs:
        logs = [(day, os.path.join(d, n)) for n in args.logs]
    else:
        prev_day = day - datetime.timedelta(days=1)
        logs = [(dd, p) for dd in (prev_day, day)
                for p in sorted(glob.glob(os.path.join(store.root(), "runs", dd.isoformat(), "watch-*.log")))]
    if not logs:
        raise SystemExit("no watch logs in %s" % d)
    changes, spans = [], []
    for dd, p in logs:
        ch, first, last = watch_changes(p, dd)
        changes += [(t, os.path.basename(p), text) for t, text in ch]
        if first:
            spans.append((first, last))
    changes.sort()
    lo, hi = datetime.timedelta(seconds=args.before), datetime.timedelta(seconds=args.after)
    for mark in store.read_jsonl(marks_path):
        mt = datetime.datetime.fromisoformat(mark["t"]).astimezone().replace(tzinfo=None)
        near = [(t, log, text) for t, log, text in changes if mt - lo <= t <= mt + hi]
        covered = any(a <= mt <= b for a, b in spans)
        print("== %s %s (%d changes%s)" % (mt.strftime("%H:%M:%S"), mark["mark"], len(near),
                                          "" if covered else "; no watch log covers this time"))
        for t, log, text in near:
            print("  %+4ds %s  (%s)" % ((t - mt).total_seconds(), text, log))


def hex_list(items: list[str] | None, what: str) -> list[str]:
    """Repeated or comma-separated four-digit hex codes (module addresses or DIDs), upper case, in order given."""
    out: list[str] = []
    for item in items or []:
        for code in (c.strip().upper() for c in item.split(",")):
            if not re.fullmatch(r"[0-9A-F]{4}", code):
                raise SystemExit("%s takes four hex digits, got %r" % (what, code))
            if code not in out:
                out.append(code)
    return out


def event_days(dates: list[str] | None) -> list[str]:
    """Run days for `events`: each --date (repeatable or a comma list), or every run day. A chosen day needs a
    runs/<day> folder on or before the day after it (a watch keeps writing into its start day's folder, through
    any number of midnights; a folder named by local time can hold lines of the UTC day before)."""
    from . import crosscheck
    root = store.root()
    run = set(crosscheck.run_days(root))
    picked = sorted({d for item in dates or [] for d in (x.strip() for x in item.split(",")) if d})
    if dates and not picked:
        raise SystemExit("--date takes YYYY-MM-DD")
    for d in picked:
        try:
            if not re.fullmatch(r"\d{4}-\d\d-\d\d", d):
                raise ValueError(d)
            day = datetime.date.fromisoformat(d)
        except ValueError:
            raise SystemExit("dates are YYYY-MM-DD, got %r" % d)
        if not any(r <= (day + datetime.timedelta(days=1)).isoformat() for r in run):
            raise SystemExit("no runs/%s, nor any folder before it or the day after" % d)
    days = picked or sorted(run)
    if not days:
        raise SystemExit("no run days in runs/")
    return days


def _mark_records(path: str) -> tuple[list, int]:
    """The records of one marks.jsonl, and how many lines were JSON but not an object. A file with no such line is
    read by store.read_jsonl; otherwise line by line here with read_jsonl's rule for a line that is not JSON (kept
    out with a warning when it is the last line or followed by the repair marker, otherwise an error)."""
    with open(path) as f:
        lines = f.readlines()

    def parsed(line: str):
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            return {}
    if all(isinstance(parsed(line), dict) for line in lines if line.strip()):
        return store.read_jsonl(path), 0
    out, bad = [], 0
    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as e:
            following = lines[i + 1].strip() if i + 1 < len(lines) else ""
            if all(not rest.strip() for rest in lines[i + 1:]) or following == store.REPAIR_MARKER.decode():
                print("warning: %s line %d: ignoring a truncated record (%s)" % (path, i + 1, e), file=sys.stderr)
                continue
            raise ValueError("%s line %d is not JSON: %s" % (path, i + 1, e)) from e
        if not isinstance(rec, dict):
            bad += 1
        elif not rec.get("_p4_repaired"):
            out.append(rec)
    return out, bad


def all_marks(days: list[str]) -> tuple[list[tuple[datetime.datetime, str]], int]:
    """Every mark of the given run days (marks.jsonl and copies such as pi-marks.jsonl) as (naive UTC time, text),
    each (time, text) once, and how many records were left out (not an object, no non-empty text, or a time that is
    not a full ISO date and time)."""
    root = store.root()
    marks: set[tuple[datetime.datetime, str]] = set()
    bad = 0
    for day in days:
        d = os.path.join(root, "runs", day)
        for path in sorted(set(glob.glob(os.path.join(d, "marks.jsonl")) + glob.glob(os.path.join(d, "*-marks.jsonl")))):
            name = "runs/%s/%s" % (day, os.path.basename(path))
            try:
                records, n = _mark_records(path)
            except UnicodeDecodeError as e:
                raise SystemExit("%s: not UTF-8 text (%s); nothing was listed" % (name, e.reason))
            except (OSError, ValueError) as e:
                raise SystemExit("%s: cannot be read (%s); nothing was listed" % (name, e))
            bad += n
            for rec in records:
                t, text = (rec.get("t"), rec.get("mark")) if isinstance(rec, dict) else (None, None)
                if not (isinstance(t, str) and "T" in t and isinstance(text, str) and text.strip()):
                    bad += 1
                    continue
                try:
                    marks.add((analysis.utc_naive(t), text))
                except ValueError:
                    bad += 1
    return sorted(marks), bad


MARKS_SHOWN = 10  # marks printed per event (the nearest to its time); --json keeps them all


def private_did(did: str, modules: set[str]) -> bool:
    """True when `events` hides the values of a change these modules share: the DID is private on some module or
    masked, or carries a serial inside a longer value. It is then hidden on every module, so no module shows what
    another hides. A code that is an unrelated reading elsewhere (UNRELATED_ELSEWHERE) is hidden only when one of
    `modules` keeps it private."""
    n = int(did, 16)
    if n in UNRELATED_ELSEWHERE:
        return any(private_key("%s:%s" % (m, did)) for m in modules)
    return n in MASKED_DIDS or n in identity.EMBEDDED_ID_DIDS or any(k.split(":")[1] == did for k in PRIVATE_KEYS)


def plural(n: int, word: str, many: str | None = None) -> str:
    return "%d %s" % (n, word if n == 1 else many or word + "s")


def cmd_events(args):
    """One DID's CHANGE lines on every module, grouped into car-wide events, each with the marks near its start."""
    from . import crosscheck
    dids = hex_list([args.did], "DID")
    if len(dids) != 1:
        raise SystemExit("events takes one DID, e.g. DD0A")
    did = dids[0]
    modules = set(hex_list(args.module, "--module"))
    if not all(math.isfinite(v) and 0 <= v <= 30 * 86400 for v in (args.gap, args.window)):
        raise SystemExit("--gap and --window take a number of seconds, 0 to 30 days")
    root = store.root()
    days = event_days(args.date)
    keep_days = {datetime.date.fromisoformat(d) for d in days} if args.date else None
    run = crosscheck.run_days(root)
    read_days = days
    older: list[str] = []
    if args.date:  # a watch started before midnight writes the first hours of a day into the day before's folder;
        # a folder named by local time can hold lines of the UTC day before
        near = {(datetime.date.fromisoformat(d) + datetime.timedelta(days=k)).isoformat() for d in days for k in (-1, 0, 1)}
        read_days = sorted(near & set(run))
        # A module's latest earlier run may be on any earlier day, and a watch writes into its start day's folder
        # through any number of midnights: older logs are read too, their lines filtered by UTC day like the rest.
        after = (datetime.date.fromisoformat(days[-1]) + datetime.timedelta(days=1)).isoformat()
        older = [d for d in run if d < after and d not in read_days]
    found: list[analysis.Change] = []
    stats = analysis.event_stats()
    for day in older + read_days:
        for path in crosscheck.watch_log_paths(root, day):
            name = "%s/%s" % (day, os.path.basename(path))
            try:
                with open(path) as f:
                    found += analysis.did_changes(f, datetime.date.fromisoformat(day), did, name, stats, modules,
                                                  keep_days)
            except UnicodeDecodeError as e:
                raise SystemExit("runs/%s: not UTF-8 text (%s); nothing was listed" % (mask(name), e.reason))
            except OSError as e:
                raise SystemExit("runs/%s: cannot be read (%s); nothing was listed" % (mask(name), e.strerror or e))
    span_stats: dict = {}
    found += analysis.between_logs(stats["spans"], keep_days, span_stats)
    masked_values: set[str] = set()

    def shown(v: str, on: set[str]) -> str:
        if private_did(did, on):
            return "[hidden]"
        # A fragment of a masked value could still be read, or two values look alike; and a value whose decoded
        # text (ASCII, UTF-16 or hex-wrapped) holds an identifier is hidden whole, whatever its DID.
        if mask(v) != v or decodes_to_identifier(v):
            masked_values.add(v)
            return "[number hidden]"
        return v

    # The same change with identical stamps in two logs (copies, two watches) is one change; its logs are all listed.
    unique = analysis.dedupe(found)
    logs_of = {(c.module, c.t, c.old, c.new, c.n): logs for c, logs in unique}
    changes, covered = analysis.drop_covered([c for c, _ in unique], stats["cover"], logs_of)
    across_logs = [c for c in changes if c.why == "logs"]
    if not args.between_logs:
        changes = [c for c in changes if c.why != "logs"]
    counts = {w: sum(c.why == w for c in changes) for w in ("gap", "break", "runs", "logs")}
    groups = analysis.cluster(changes, args.gap)
    # Marks of exactly the days read, and of every day each listed change's mark window reaches.
    mark_day_set = set(read_days)
    for c in changes:
        d = ((c.since if c.since is not None and c.since < c.t else c.t) - datetime.timedelta(seconds=args.window)).date()
        # +1 day: mark folders go by local date, which in summer is a day ahead of UTC late in the evening
        while d <= (c.t + datetime.timedelta(seconds=args.window)).date() + datetime.timedelta(days=1):
            mark_day_set.add(d.isoformat())
            d += datetime.timedelta(days=1)
    marks, bad_marks = all_marks(sorted(mark_day_set & set(run)))
    events = []
    for group in groups:
        first = group[0]
        froms = [c.since for c in group if c.since is not None]
        since = min(froms) if froms else None
        on = {c.module for c in group}
        events.append({
            "t": first.t.isoformat() + "Z", "old": shown(first.old, on), "new": shown(first.new, on),
            "modules": sorted(on),
            "logs": sorted({mask(log) for c in group for log in logs_of[(c.module, c.t, c.old, c.new, c.n)]}),
            "uncertain": len(froms),
            "uncertain_from": since.isoformat() + "Z" if since else None,
            "bare_stamps": any(c.bare for c in group),
            "marks": [{"offset_s": off, "mark": mask(text)}
                      for off, text in analysis.marks_near(marks, first.t, args.window, since,
                                                                    max(c.t for c in group))],
        })
    seen = sorted(stats["modules_seen"])
    where_hidden = {k: sorted((m, mask(log)) for m, log in stats["hidden_where"][k]) for k in analysis.HIDDEN_KINDS}
    muted = sorted((m, mask(log)) for m, log in stats["muted_where"])
    hidden = {k: len(v) for k, v in stats["hidden"].items()}
    n_hidden, n_gap, n_unparsed = sum(hidden.values()), len(stats["gap_lines"]), len(stats["unparsed"])
    bare = sum(e["bare_stamps"] for e in events)
    masked = len(masked_values)
    baseline_ok = sorted((m, mask(log)) for m, log in stats["baseline_ok"])
    where = "%s on %s" % (did, ", ".join(sorted(modules)) if modules else "any module")
    if getattr(args, "json", False):
        print(json.dumps({"did": did, "modules": sorted(modules), "days": days, "gap_s": args.gap,
                          "window_s": args.window, "logs_read": stats["logs_read"], "modules_seen": seen,
                          "changes": len(changes), "gap_lines": n_gap, "across_gap": counts["gap"],
                          "after_break": counts["break"], "between_runs": counts["runs"],
                          "between_logs": len(across_logs), "between_logs_listed": bool(args.between_logs),
                          "unparsed": n_unparsed, "values_masked": masked, "hidden_lines": hidden,
                          "hidden_where": {k: [{"module": m, "log": log} for m, log in v] for k, v in where_hidden.items()},
                          "muted_where": [{"module": m, "log": log} for m, log in muted],
                          "baseline_ok": [{"module": m, "log": log} for m, log in baseline_ok],
                          "bare_stamp_events": bare, "covered_dropped": len(covered),
                          "overlapping_runs": span_stats["overlapping"],
                          "marks_skipped": bad_marks, "events": events}, indent=1, sort_keys=True))
        return
    span = "%s (%s to %s)" % (plural(len(days), "run day"), days[0], days[-1])
    if not events:
        if not stats["logs_read"]:
            print("no watch-log lines on %s (UTC)" % ", ".join(days) if args.date else "no watch logs on %s" % span)
        elif not stats["read"] and n_unparsed:
            print("lines of %s were found in %s but none could be read" % (where, span))
        elif not seen:
            print("%s was in none of the %s of %s" % (where, plural(stats["logs_read"], "watch log"), span))
        elif across_logs:
            print("%s was watched on %s in %s; it changed only between separate watch logs (%d), which "
                  "--between-logs lists" % (where, " ".join(seen), span, len(across_logs)))
        elif n_hidden:
            print("%s was watched on %s in %s; its changes were logged only as noisy or baseline-noise lines "
                  "(%d), which are not listed" % (where, " ".join(seen), span, n_hidden))
        else:
            print("%s was watched on %s in %s but never changed%s" % (
                where, " ".join(seen), span, " (gap lines are counted on stderr)" if n_gap else ""))
    for ev in events:
        print("%s %s -> %s  %s: %s  (%s)%s" % (
            ev["t"], ev["old"], ev["new"], plural(len(ev["modules"]), "module"), " ".join(ev["modules"]),
            ", ".join(ev["logs"]),
            "  [%d with no exact time: changed somewhere from %s]" % (ev["uncertain"], ev["uncertain_from"])
            if ev["uncertain"] else ""))
        near = sorted(sorted(ev["marks"], key=lambda m: abs(m["offset_s"]))[:MARKS_SHOWN], key=lambda m: m["offset_s"])
        for m in near:
            print("    mark %+ds %s" % (m["offset_s"], m["mark"]))
        if len(ev["marks"]) > len(near):
            print("    ... %s in the window" % plural(len(ev["marks"]) - len(near), "more mark"))
    if events:
        print("%s from %s of %s; times UTC" % (plural(len(events), "event"), plural(len(changes), "change"), where))
    notes = [
        (n_gap, "%s to or from no response or NACK (gateway gaps; %s across them listed)" % (
            plural(n_gap, "line"), plural(counts["gap"], "change"))),
        (counts["break"], "%s in the first pass after polling stopped and restarted: listed with no exact time"
         % plural(counts["break"], "change")),
        (counts["runs"], "%s between watch runs appended to one log (a run's first value differs from the run "
         "before): listed with no exact time" % plural(counts["runs"], "change")),
        (counts["logs"], "%s between separate watch logs: listed with no exact time" % plural(counts["logs"], "change")),
        (0 if args.between_logs else len(across_logs), "%s between separate watch logs not listed (--between-logs "
         "lists them)" % plural(len(across_logs), "change")),
        (n_unparsed, "%s of the DID not understood" % plural(n_unparsed, "line")),
        (len(covered), "%s with no exact time dropped: the exact changes of the module in %s window, on any day "
         "read, form one unbroken chain from its old value to its new one" % (plural(len(covered), "change"), "its" if len(covered) == 1 else "their")),
        (span_stats["overlapping"], "%s not compared with the run before: %s before it ended (a part copy of a log)"
         % (plural(span_stats["overlapping"], "watch run"), "it starts" if span_stats["overlapping"] == 1
            else "they start")),
        (masked, "%s shown as [number hidden]: the identifier mask would change %s or the text %s decode%s to" % (
            plural(masked, "value"), *(("it", "it", "s") if masked == 1 else ("them", "they", "")))),
        *((hidden[k], "%s of the DID not listed" % plural(hidden[k], k + " line")) for k in analysis.HIDDEN_KINDS),
        (bad_marks, "%s without a readable time or text skipped" % plural(bad_marks, "mark record")),
    ]
    for n, text in notes:
        if n:
            print(text, file=sys.stderr)
    for m, log in muted:
        print("%s:%s was muted in %s (the MUTED line is listed as a change): later changes were logged as noisy "
              "lines and are not listed" % (m, did, log), file=sys.stderr)
    for m, log in baseline_ok:
        print("%s:%s changed during the baseline in %s: later changes of that key were logged as noisy lines and are "
              "not listed" % (m, did, log), file=sys.stderr)
    named = set(muted) | set(baseline_ok)
    for k in analysis.HIDDEN_KINDS:
        for m, log in where_hidden[k]:
            if (m, log) not in named:
                print("%s:%s has %s lines in %s, not listed" % (m, did, k, log), file=sys.stderr)
    if bare:
        print("%s from logs with bare HH:MM:SS stamps: wall-clock time taken as UTC, right while the UK is on GMT "
              "(2026-10-25 to 2027-03-28)" % plural(bare, "event"), file=sys.stderr)


def load_didmap() -> dict[str, list[tuple[str, str, int]]]:
    """docs/did-map.csv rows per module: (did, status, length_bytes). Default session only: what a module answers
    there is what similar, whois, did and the multi-DID split compare."""
    path = os.path.join(store.root(), "docs", "did-map.csv")
    if not os.path.exists(path):
        raise SystemExit("no docs/did-map.csv here; run ./p4 didmap (or scripts/export-did-map.sh) first")
    out: dict[str, list[tuple[str, str, int]]] = {}
    with open(path) as f:
        for row in csv.DictReader(f):
            if row.get("session") == "extended":
                continue
            out.setdefault(row["module"], []).append((row["did"], row["status"], int(row["length_bytes"] or 0)))
    return out


def did_pairs(rows: list[tuple[str, str, int]], refused: bool) -> set[tuple]:
    """A module's fingerprint: (did, length) for answered rows, plus (did, "refused") for exists-but-refused
    rows when refused is set (an NRC 31 set is a family fingerprint too: rear-only DIDs refuse on front doors)."""
    return {(d, n if s == "ok" else "r") for d, s, n in rows if s == "ok" or (refused and s == "nrc")}


def similar_scores(target: int, refused: bool = False) -> list[tuple[float, str, int, int]]:
    """(score, module, shared, only-here) for every other module whose fingerprint pairs in
    docs/did-map.csv overlap the target's, best first: Jaccard over the pairs. Shared by cmd_similar and whois."""
    ok = {m: did_pairs(rows, refused) for m, rows in load_didmap().items()}
    tgt = "%04X" % target
    here = ok.get(tgt, set())
    if not here:
        raise SystemExit("%04X: no answered DIDs in docs/did-map.csv" % target)
    scored = []
    for m, pairs in sorted(ok.items()):
        if m == tgt:
            continue
        if not pairs:
            print("%s: no answered DIDs in docs/did-map.csv; skipped" % m, file=sys.stderr)
            continue
        scored.append((identity.overlap(here, pairs), m, len(here & pairs), len(here - pairs)))
    return sorted(scored, key=lambda s: (-s[0], s[1]))


def full_scan_modules() -> int | None:
    """How many modules docs/coverage.csv lists with every DID (0000-FFFF) tried, or None without the file."""
    path = os.path.join(store.root(), "docs", "coverage.csv")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return sum(1 for row in csv.DictReader(f) if row["dids_tried"] == "65536")


IDENTITY_NOTES = [
    "Shared DIDs and matching values between two modules are one source, not a second measurement.",
    "A verdict compares values stored on one run day (named after it) and is only as good as that day's masking: "
    "masked DIDs are stored as zeros, and a stand-in written in place of a serial compares only within its own day.",
    "`different` is reliable only when both modules were scanned by the same machine in the same session: a "
    "stand-in against a real value, or two stand-ins written under different keys, also read as different. "
    "`equal` cannot arise that way.",
    "`not read`: no answered record of that DID for one of the modules, or an identity block with no serial field. "
    "`unreadable`: an identity block that does not parse, or holds more than one serial field. "
    "`not comparable`: never read on the same "
    "day, or values of different kinds (a filler against a real value). A filler stored as a stand-in is "
    "recognised only under this install's key (local/privacy-key); under another key it reads as a real value.",
    "No serial is printed. Part numbers are the same on every car of a build; catalogue/hardware.yaml lists them.",
]


def similar_identity(args) -> None:
    """`similar --identity`: per module pair, the fingerprint overlap beside the part-number and serial evidence."""
    from . import crosscheck
    didmap = load_didmap()
    pairs = {m: did_pairs(rows, args.refused) for m, rows in didmap.items()}
    answered = {m: {d for d, s, _ in rows if s == "ok"} for m, rows in didmap.items()}
    rare = identity.rare_dids(answered)
    mods = sorted(m for m in pairs if pairs[m])
    dropped = len(pairs) - len(mods)
    tgt = None if args.target is None else "%04X" % args.target
    if tgt is not None and tgt not in mods:
        raise SystemExit("%s: no answered DIDs in docs/did-map.csv" % tgt)
    # cache=False: every module's scan file of every day is read once and only a few records are kept.
    ev = identity.Evidence(lambda m, day: store.load_scans(m, day, cache=False), crosscheck.run_days(store.root()))
    scan_days, scanned = ev.coverage(mods)
    if not scanned:
        raise SystemExit("no scan records in runs/ for the %d modules of docs/did-map.csv: no part or serial to "
                         "compare (the overlap alone: ./p4 similar MODULE)" % len(mods))
    sources = [("F18C", identity.SERIAL_DID)] + [("copy in %04X" % d, d) for d in identity.EMBEDDED_DIDS]

    def said(verdict_day: tuple[str, str | None]) -> dict:
        return {"verdict": verdict_day[0], "day": verdict_day[1]}

    rows: list[dict] = []
    below = 0
    for i, a in enumerate(mods):
        for b in mods[i + 1:]:
            if tgt is not None and tgt not in (a, b):
                continue
            score = identity.overlap(pairs[a], pairs[b])
            serial = {name: said(ev.serial(a, b, did)) for name, did in sources}
            if score < args.min_shared and not any(s["verdict"] == identity.EQUAL for s in serial.values()):
                below += 1
                continue
            rows.append({"a": a, "b": b, "score": round(score, 4), "shared": len(pairs[a] & pairs[b]),
                         "rare_shared": len(answered[a] & answered[b] & rare),
                         "parts": {"%04X" % d: said(ev.part(a, b, d)) for d in identity.PART_DIDS}, "serial": serial})
    rows.sort(key=lambda r: (-r["score"], r["a"], r["b"]))
    cut = 0 if args.top is None else max(0, len(rows) - args.top)
    if cut:
        rows = rows[:args.top]
    full = full_scan_modules()
    head = [
        "%d modules with answered DIDs in docs/did-map.csv (%d more left out: none answered), %s with a full scan "
        "(docs/coverage.csv); scan records for %d of them over %d run days" % (
            len(mods), dropped, "an unknown number" if full is None else "%d" % full, scanned, scan_days),
        "rare = answered by %d modules or fewer; the count depends on how much of each module has been scanned" % identity.RARE_MAX,
    ]
    hid = "%d pairs not listed: %d below --min-shared %g with no equal serial, %d past --top" % (
        below + cut, below, args.min_shared, cut)
    if getattr(args, "json", False):
        print(json.dumps({"modules": len(mods), "modules_without_answers": dropped, "full_scans": full,
                          "modules_with_scans": scanned, "scan_days": scan_days, "rare_max": identity.RARE_MAX,
                          "min_shared": args.min_shared, "hidden_below_min_shared": below, "hidden_by_top": cut,
                          "pairs": rows, "notes": IDENTITY_NOTES}, indent=1, sort_keys=True))
        return

    def words(found: dict) -> list[str]:
        return ["%s %s%s" % (name, v["verdict"], " (%s)" % v["day"] if v["day"] else "") for name, v in found.items()]

    for line in head:
        print(line)
    for r in rows:
        print("%s+%s  overlap %.2f  %d shared, %d rare" % (r["a"], r["b"], r["score"], r["shared"], r["rare_shared"]))
        print("  parts: %s" % ", ".join(words(r["parts"])))
        print("  serial: %s" % "; ".join(words(r["serial"])))
    print("%d pairs listed; %s" % (len(rows), hid))
    for line in IDENTITY_NOTES:
        print(line)


def cmd_similar(args):
    """Rank modules by fingerprint overlap with the target (Jaccard over docs/did-map.csv), or with
    --families print the clusters of modules that pair above --threshold: which modules belong together. With
    --identity, the overlap of each close pair beside its part-number and serial evidence (similar_identity)."""
    if args.top is not None and args.top < 1:
        raise SystemExit("--top is at least 1")
    if args.identity:
        if args.families:
            raise SystemExit("--identity and --families are separate reports: give one")
        return similar_identity(args)
    if args.families:
        mods = sorted(load_didmap())
        pairs = {m: did_pairs(rows, args.refused) for m, rows in load_didmap().items()}
        root_of = {m: m for m in mods}

        def find(m):
            while root_of[m] != m:
                root_of[m] = root_of[root_of[m]]
                m = root_of[m]
            return m

        for i, a in enumerate(mods):
            for b in mods[i + 1:]:
                if pairs[a] and pairs[b] and identity.overlap(pairs[a], pairs[b]) >= args.threshold:
                    root_of[find(b)] = find(a)
        groups: dict[str, list[str]] = {}
        for m in mods:
            groups.setdefault(find(m), []).append(m)
        families = sorted((sorted(g) for g in groups.values() if len(g) > 1), key=lambda g: (-len(g), g[0]))
        standalone = len(mods) - sum(len(g) for g in families)
        if getattr(args, "json", False):
            print(json.dumps({"families": families, "standalone": standalone}, indent=1, sort_keys=True))
            return
        for g in families:
            print("family (%d): %s" % (len(g), " ".join(g)))
        print("%d families of 2+; %d modules standalone" % (len(families), standalone))
        return
    if args.target is None:
        raise SystemExit("give a module address, or --families")
    rows = similar_scores(args.target, args.refused)[:8 if args.top is None else args.top]
    if getattr(args, "json", False):
        print(json.dumps([{"module": m, "score": round(score, 4), "shared": shared, "only_here": only}
                          for score, m, shared, only in rows], indent=1, sort_keys=True))
        return
    for score, m, shared, only in rows:
        print("%s  %.2f  %d shared, %d only-here" % (m, score, shared, only))


def merge_did_ranges(dids: list[int], gap: int) -> list[tuple[int, int]]:
    """[lo, hi] runs of DIDs, merged while the space between neighbours is <= gap skipped DIDs."""
    runs: list[list[int]] = []
    for d in sorted(dids):
        if runs and d - runs[-1][1] <= gap + 1:
            runs[-1][1] = d
        else:
            runs.append([d, d])
    return [(a, b) for a, b in runs]


def ranges_spec(runs: list[tuple[int, int]]) -> str:
    return ",".join("%04X" % a if a == b else "%04X-%04X" % (a, b) for a, b in runs)


def cmd_ranges(args):
    """Suggested --ranges specs from docs/did-map.csv: where a module's answered DIDs cluster, or (with --all)
    the union of DIDs answered by 3+ modules. A hint for planning faster sweeps, not a replacement for
    DEFAULT_RANGES."""
    if args.gap < 0:
        raise SystemExit("--gap must be 0 or more")
    if args.all and args.module is not None:
        raise SystemExit("give --module or --all, not both")
    ok = {m: sorted(int(d, 16) for d, s, _ in rows if s == "ok") for m, rows in load_didmap().items()}
    if args.all:
        counts: dict[int, int] = {}
        for dids in ok.values():
            for d in dids:
                counts[d] = counts.get(d, 0) + 1
        union = {d for d, n in counts.items() if n >= args.min_modules}
        covered = sum(len(set(dids) & union) for dids in ok.values())
        runs = merge_did_ranges(union, args.gap)
        if getattr(args, "json", False):
            print(json.dumps({"min_modules": args.min_modules, "ranges": ranges_spec(runs),
                              "covered": covered, "answered": sum(map(len, ok.values()))}, indent=1, sort_keys=True))
            return
        print("all: %d ranges cover %d of %d answered (DIDs on >= %d modules)"
              % (len(runs), covered, sum(map(len, ok.values())), args.min_modules))
        print("  " + ranges_spec(runs))
        return
    doc = []
    for m in (["%04X" % args.module] if args.module is not None else sorted(ok)):
        dids = ok.get(m, [])
        if not dids:
            print("%s: no answered DIDs in docs/did-map.csv" % m, file=sys.stderr)
            continue
        runs = merge_did_ranges(dids, args.gap)
        default_covered = len(set(dids) & set(parse_ranges(DEFAULT_RANGES)))
        doc.append({"module": m, "ranges": ranges_spec(runs), "count": len(runs),
                    "answered": len(dids), "default_covered": default_covered})
        if not getattr(args, "json", False):
            print("%s: %d ranges cover %d of %d answered; DEFAULT_RANGES cover %d of them"
                  % (m, len(runs), len(dids), len(dids), default_covered))
            print("  " + ranges_spec(runs))
    if getattr(args, "json", False):
        print(json.dumps(doc, indent=1, sort_keys=True))


def run_days(pattern: str) -> list[str]:
    """Run days that hold a file matching pattern (e.g. 'scan-1601.jsonl'), earliest first."""
    return sorted({os.path.basename(os.path.dirname(p))
                   for p in glob.glob(os.path.join(store.root(), "runs", "*", pattern))})


def two_days(days: list[str], what: str, hint: str, a: str | None, b: str | None) -> tuple[str, str]:
    """The two days to diff: the given ones, or the earliest and latest recorded."""
    for d in (a, b):
        if d and d not in days:
            raise SystemExit("no runs/%s/%s (days that have one: %s)" % (d, what, ", ".join(days) or "none"))
    if not days:
        raise SystemExit("no runs/*/%s here; %s" % (what, hint))
    if len(days) < 2:
        raise SystemExit("only one run day has %s (%s); nothing to diff" % (what, days[0]))
    return a or days[0], b or days[-1]


def cmd_scandiff(args):
    """Which DIDs of one module changed status between two run days (default: earliest vs latest). Needs runs/."""
    what = "scan-%04X.jsonl" % args.target
    day_a, day_b = two_days(run_days(what), what, "run ./p4 scan first", args.day_a, args.day_b)
    was, now = store.load_scans(args.target, day_a), store.load_scans(args.target, day_b)

    def nrc_desc(rec: dict) -> str:
        return "NRC %s (%s)" % (rec.get("code") or "??", nrc_name(int(str(rec.get("code") or "0"), 16)))

    groups: dict[str, list[str]] = {k: [] for k in ("newly answered OK", "refused -> OK", "was OK now refused",
                                                    "was OK now silent", "newly refused")}
    for d in sorted(set(was) | set(now)):
        s0 = was[d]["status"] if d in was else None
        s1 = now[d]["status"] if d in now else None
        if s1 == "ok" and s0 != "ok":  # a first sight, a refusal or a silence turning into an answer
            groups["refused -> OK" if s0 == "nrc" else "newly answered OK"].append("%04X" % d)
        elif s0 == "ok" and s1 == "nrc":
            groups["was OK now refused"].append("%04X %s" % (d, nrc_desc(now[d])))
        elif s0 == "ok" and s1 == "timeout":
            groups["was OK now silent"].append("%04X" % d)
        elif s1 == "nrc" and s0 not in ("nrc", "ok"):
            groups["newly refused"].append("%04X %s" % (d, nrc_desc(now[d])))
        # anything else (same status both days, or absent on one day = not recorded then) stays quiet
    if getattr(args, "json", False):
        print(json.dumps({"day_a": day_a, "day_b": day_b, "groups": groups}, indent=1, sort_keys=True))
        return
    for name, lines in groups.items():
        if lines:
            print("%s:" % name)
            for line in lines:
                print("  " + line)
    parts = ["%d %s" % (len(v), k) for k, v in groups.items() if v]
    print("%s -> %s: %d changed%s" % (day_a, day_b, sum(len(v) for v in groups.values()),
                                      " (%s)" % ", ".join(parts) if parts else ""))


def stored_dtcs(target: int, day: str) -> list[bytes] | None:
    """The day's last stored-DTC answer as 4-byte records (3-byte DTC + status), or None if none was recorded."""
    path = os.path.join(store.root(), "runs", day, "dtc-%04X.jsonl" % target)
    raw = None
    if os.path.exists(path):
        for rec in store.read_jsonl(path):
            if rec.get("kind") == "stored" and rec.get("status") == "ok" and rec.get("raw"):
                raw = rec["raw"]  # the day's last answer wins
    if raw is None:
        return None
    body = bytes.fromhex(raw)[3:]  # like cmd_dtc: drop 59 02 FF, split into 4-byte records
    return [body[i:i + 4] for i in range(0, len(body) - 3, 4)]


def cmd_dtcdiff(args):
    """Which stored DTCs appeared or cleared per module between two run days (default: earliest vs latest). Needs runs/."""
    day_a, day_b = two_days(run_days("dtc-*.jsonl"), "dtc-*.jsonl", "run ./p4 dtc first", args.day_a, args.day_b)
    tgts = targets(args) if args.targets else sorted({int(os.path.basename(p)[4:8], 16)
                                                      for p in glob.glob(os.path.join(store.root(), "runs", "*", "dtc-*.jsonl"))})
    doc = []
    for tgt in tgts:
        a, b = stored_dtcs(tgt, day_a), stored_dtcs(tgt, day_b)
        if a is None or b is None:
            print("%04X: no stored-DTC answer recorded on %s; skipped" % (tgt, day_a if a is None else day_b), file=sys.stderr)
            continue
        new, gone = sorted(set(b) - set(a)), sorted(set(a) - set(b))
        doc.append({"module": "%04X" % tgt,
                    "new": [{"dtc": d[:3].hex().upper(), "status": "%02X" % d[3]} for d in new],
                    "gone": [{"dtc": d[:3].hex().upper(), "status": "%02X" % d[3]} for d in gone],
                    "unchanged": len(set(a) & set(b))})
        if getattr(args, "json", False):
            continue
        print("%04X %s -> %s: %d new, %d gone, %d unchanged" % (tgt, day_a, day_b, len(new), len(gone), len(set(a) & set(b))))
        for label, dtcs in (("new   ", new), ("gone  ", gone)):
            for d in dtcs:
                print("  %sDTC %s status %02X" % (label, d[:3].hex().upper(), d[3]))
    if getattr(args, "json", False):
        print(json.dumps({"day_a": day_a, "day_b": day_b, "modules": doc}, indent=1, sort_keys=True))


def cmd_dtclog(args):
    """Every fault code status seen in runs/, over time: real changes apart from those a new cycle makes (status 40 on a wake), and when
    each code was set, from its freeze frame's clock and odometer (offline)."""
    want = {"%04X" % t for t in targets(args)} if args.targets else None
    code = args.code.upper() if args.code else None
    if code and not re.fullmatch(r"[0-9A-F]{6}", code):
        raise SystemExit("--code needs 6 hex digits, e.g. D12345")
    saved = faults.load(store.root(), want)
    mods = sorted(set(saved.reads) | set(saved.silent) | set(saved.frames))
    if not mods:
        raise SystemExit("no fault code reads in runs/ for that; run ./p4 dtc first")
    names = decode.load_dtcs()
    clock = faults.CarClock(faults.clock_points(store.root()) if any(f.status == "ok" for fs in saved.frames.values() for f in fs) else [])
    didmap = load_didmap() if os.path.exists(os.path.join(store.root(), "docs", "did-map.csv")) else {}
    titles = {"%04X" % a: name for a, name in catalogue_modules().items()}

    def at(t: float, form: str = "%Y-%m-%d %H:%M") -> str:
        return datetime.datetime.fromtimestamp(t).strftime(form)

    def named(c: str) -> str:
        name = names.get(int(c, 16), {}).get("name", "")
        return "%s (%s)" % (c, name) if name else c

    doc = []
    for mod in mods:
        reads = saved.reads.get(mod, [])
        changes = [s for s in faults.steps(reads) if code in (None, s.code)]
        history = {c: seen for c, seen in faults.history(reads).items() if code in (None, c)}
        failed = {c: seen[-1][1] for c, seen in history.items() if seen[-1][1] & faults.FAILED}
        frames = [f for f in saved.frames.get(mod, []) if code in (None, f.code)]
        if code and not history and not frames:
            continue
        lengths = faults.lengths_for(didmap, mod)
        dated: dict[tuple, dict] = {}
        for f in frames:
            for snap in faults.snapshots(f.data, lengths) if f.status == "ok" else []:
                if (f.code, snap.record, snap.values.get(faults.CLOCK_DID)) in dated:
                    continue  # the same frame read again: the first read sets the tighter limit on its time
                raw, km = snap.values.get(faults.CLOCK_DID), snap.values.get(faults.ODOMETER_DID)
                km = None if km and set(km) == {0xFF} else km
                c = faults.clock_seconds(raw) if raw else None
                when = clock.when(c) if c is not None else None
                if when and when[0] > f.t + faults.CarClock.GAP:
                    when = None  # later than the read itself: not a time on this clock
                elif when and when[1] > f.t + faults.CarClock.GAP:
                    when = when[0], when[0]  # the clock stopped only after this read
                dated[(f.code, snap.record, raw)] = {
                    "code": f.code, "record": "%02X" % snap.record, "from": when and when[0], "to": when and when[1],
                    "km": int.from_bytes(km, "big") if km else None, "whole": snap.whole,
                    "before_clock": bool(c is not None and clock.first is not None and c < clock.first)}
        sets = sorted(dated.values(), key=lambda d: (d["from"] or 0, d["code"], d["record"]))
        undated = sorted(set(failed) - {d["code"] for d in sets if d["from"]})
        again = sorted(faults.failed_again(reads, frames) & set(failed))
        got = {f.code for f in frames if f.status == "ok"}
        asked = collections.Counter(f.code for f in frames if f.code not in got)
        doc.append({"module": mod, "reads": len(reads), "refused_or_unanswered": saved.silent.get(mod, 0), "set": sets, "failed_not_dated": undated, "failed_again": again,
                    "codes": {c: [{**s, "status": "%02X" % s["status"]} for s in faults.spans(seen)] for c, seen in history.items()
                              if any(v for _, v in seen)},
                    "changes": [{"code": s.code, "from": "%02X" % s.old, "to": "%02X" % s.new, "after": s.after, "by": s.by, "real": s.real, "same_read": s.lists,
                                 "what": faults.words(s.old, s.new) if s.real else "new cycle"} for s in changes]})
        if args.json:
            continue
        span = ", %s to %s" % (at(reads[0].t), at(reads[-1].t)) if reads else ""
        print("%s %s: %d lists read%s%s" % (mod, titles.get(mod, ""), len(reads), span,
                                            "; %d refused or not answered" % saved.silent[mod] if saved.silent.get(mod) else ""))
        for (after, by, old, new), group in itertools.groupby((s for s in changes if s.real or args.all), key=lambda s: (s.after, s.by, s.old, s.new)):
            codes = [s.code for s in group]
            label = faults.words(old, new) if faults.real_change(old, new) else "new cycle"
            if by - after < 5:
                label += " (or the two lists of one read disagree)"
            print("  %s -> %s  %02X -> %02X %s: %s" % (at(after), at(by), old, new, label, ", ".join(named(c) for c in codes)))
        quiet = {s.code for s in changes if not s.real}
        if quiet and not args.all:
            print("  new cycle only (bits 40, 10 and 02): %d codes, %d changes" % (len(quiet), sum(not s.real for s in changes)))
        if code:
            for c, seen in history.items():
                print("  %s: %s" % (named(c), "; ".join("%02X %s to %s (%d reads)" % (s["status"], at(s["first"]), at(s["last"]), s["reads"])
                                                        for s in faults.spans(seen))))
        for d in sets:
            if d["from"] is None:
                when = "no usable clock in the freeze frame"
            elif d["to"] - d["from"] > 1:
                when = "between %s and %s (the car's clock stopped in between)" % (at(d["from"]), at(d["to"]))
            else:
                when = at(d["from"], "%Y-%m-%d %H:%M:%S") + (" or earlier (before the first saved clock reading)" if d["before_clock"] else "")
            print("  set %s: %s, record %s%s" % (when, named(d["code"]), d["record"], ("" if d["km"] is None else ", %d km" % d["km"]) + ("" if d["whole"] else "; rest of the frame not read (unknown lengths)")))
        if undated:
            print("  failed, not dated: %s" % ", ".join("%s %02X%s" % (c, failed[c], " (asked %d times, no frame)" % asked[c] if asked[c] else "") for c in undated))
        if again:
            print("  failed again since the last freeze frame read: %s" % ", ".join("%s %02X" % (c, failed[c]) for c in again))
    if args.json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    elif not doc:
        print("%s: in no saved list" % code)


def cmd_signals(args):
    sigs = decode.load()
    if getattr(args, "json", False):
        print(json.dumps(sigs, indent=1, sort_keys=True))
        return
    for s in sigs:
        print("%-9s %s %-28s %s %s" % (s["module"], s["did"], s["id"], s["confidence"], s["name"]))
    print("%d signals" % len(sigs))


# -- coverage, self-check, export, report ------------------------------------
def cmd_runs(args):
    """List run days with counts and size (offline)."""
    base = os.path.join(store.root(), "runs")
    days = sorted(d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d))) if os.path.isdir(base) else []
    rows = []
    for day in days:
        d = os.path.join(base, day)
        files = os.listdir(d)
        row = {"day": day,
               "scans": len([f for f in files if f.startswith("scan-")]),
               "dtc": len([f for f in files if f.startswith("dtc-")]),
               "watches": len([f for f in files if f.startswith("watch-")]),
               "snapshots": len([f for f in files if f.startswith("snap-")]),
               "marks": os.path.exists(os.path.join(d, "marks.jsonl")),
               "bytes": sum(os.path.getsize(os.path.join(d, f)) for f in files),
               "last": max((os.path.getmtime(os.path.join(d, f)) for f in files), default=None)}
        rows.append(row)
    if getattr(args, "json", False):
        print(json.dumps(rows, indent=1, sort_keys=True))
        return
    for r in rows:
        print("%s  scan %2d  dtc %2d  watch %2d  snap %2d  marks %s  %5.1f MB"
              % (r["day"], r["scans"], r["dtc"], r["watches"], r["snapshots"], "yes" if r["marks"] else "no",
                 (r["bytes"] or 0) / 1e6))
    print("%d run days" % len(rows))


def cmd_tree(args):
    """DID coverage per module: one character per 0x1000 block (0x0000-0xFFFF) of answered DIDs (offline)."""
    bars = " .:-=+*#%@"
    mods = [args.module] if args.module is not None else sorted(catalogue_modules())
    rows = []
    for tgt in mods:
        scans = store.load_scans(tgt)
        ok = [d for d, r in scans.items() if r["status"] == "ok"]
        blocks = [0] * 16
        for d in ok:
            blocks[d >> 12] += 1
        bar = "".join(bars[min(9, n)] for n in blocks)
        rows.append({"module": "%04X" % tgt, "ok": len(ok), "tried": len(scans), "bar": bar})
        if not getattr(args, "json", False):
            print("%04X %s  %4d ok / %4d tried" % (tgt, bar, len(ok), len(scans)))
    if getattr(args, "json", False):
        print(json.dumps(rows, indent=1, sort_keys=True))
        return
    print("blocks 0x0000..0xFFFF, one char per 0x1000; legend '%s' (0..9+)" % bars)


def cmd_doctor(args):
    """Self-check: catalogue files, hazards, did-map, run directories and (unless --offline) the gateway."""
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    root = store.root()
    add("P4_ROOT writable", os.access(root, os.W_OK), root)
    # Without the key, identifiers inside ED20, EDA0 and F13F and the leftover buffers are stored as zeros (stand_in_key warns once).
    add("privacy key readable", stand_in_key() is not None, os.path.join(root, *KEY_FILE))
    cat = os.path.join(root, "catalogue")
    for fname in ("modules.yaml", "signals.yaml", "dids.yaml"):
        path = os.path.join(cat, fname)
        try:
            if not os.path.exists(path):
                raise OSError("missing")
            with open(path) as f:
                yaml.safe_load(f)
            add("catalogue/%s" % fname, True)
        except Exception as e:  # noqa: BLE001 - a self-check reports, it does not crash
            add("catalogue/%s" % fname, False, str(e))
    try:
        n = len(decode.load())
        add("signals decode", True, "%d loaded" % n)
    except Exception as e:  # noqa: BLE001
        add("signals decode", False, str(e))
    try:
        add("hazards", True, "%d entries" % len(hazards.entries()))
    except Exception as e:  # noqa: BLE001
        add("hazards", False, str(e))
    try:
        n = len(decode.load_dtcs())
        add("dtc registry", n > 0, "%d named" % n if n else "catalogue/dtc.yaml is missing or empty")
    except Exception as e:  # noqa: BLE001
        add("dtc registry", False, str(e))
    try:
        n = len(decode.load_failure_types())
        add("dtc failure types", n > 0, "%d described" % n if n else "catalogue/dtc-failure-types.yaml is missing or empty")
    except Exception as e:  # noqa: BLE001
        add("dtc failure types", False, str(e))
    didmap = os.path.join(root, "docs", "did-map.csv")
    add("docs/did-map.csv", os.path.exists(didmap),
        "present" if os.path.exists(didmap) else "missing; run ./p4 didmap")
    runs = os.path.join(root, "runs")
    add("runs/", True, runs if os.path.isdir(runs) else "none yet (created at the first scan)")
    if not args.offline:
        c = DoIP(args.host, args.port, allow_caution=getattr(args, "allow_caution", False))
        try:
            c.connect()
            add("gateway routing activation", True, "%s:%d" % (args.host, args.port))
            gw = c.tester_present(GATEWAY, 1.0)
            add("gateway TesterPresent", gw.status in ("ok", "nrc"), gw.text())
            mods = sorted(a for a in catalogue_modules() if a != GATEWAY)
            if mods:
                m = c.tester_present(mods[0], 1.0)
                # informational: a catalogue module can be asleep or absent at this moment
                add("%04X TesterPresent (informational)" % mods[0], True, m.text())
        except (ConnectionLost, ActivationRefused) as e:
            add("gateway reachable", False, str(e))
        finally:
            c.close()
    if getattr(args, "json", False):
        print(json.dumps(checks, indent=1, sort_keys=True))
    else:
        for c in checks:
            print("%-4s %-34s %s" % ("OK" if c["ok"] else "FAIL", c["check"], c["detail"]))
    failed = [c for c in checks if not c["ok"]]
    if failed:
        raise SystemExit("%d check(s) failed" % len(failed))


EXPORT_SCHEMA = 1


def stored_release() -> tuple[str | None, str | None]:
    """(release, month read YYYY-MM) from the latest stored OK 1001:D0D0 read (ASCII-hex text); (None, None) if none is stored.

    Offline: never reads the car. A stored read that does not decode to a version is reported on stderr and gives None,
    so a contributor can tell "never read" (no warning) from "read but not understood" (warning)."""
    rec = store.load_scans(0x1001).get(0xD0D0)
    if not rec or rec.get("status") != "ok":
        return None, None
    raw = rec.get("data") or ""
    day = str(rec.get("t", ""))[:7] or None  # month only: exports may be shared
    try:
        text = bytes.fromhex(bytes.fromhex(raw).decode("ascii").strip()).decode("ascii").strip()
    except (ValueError, UnicodeDecodeError):
        text = ""
    if re.fullmatch(r"\d+(\.\d+){1,3}", text):
        return text, day
    print("warning: stored 1001:D0D0 read (%s) is not a release string: %r" % (day, raw[:80]), file=sys.stderr)
    return None, day


def cmd_export(args):
    """Export recorded DID facts as JSON or CSV (offline). Values for masked DIDs and the private readings
    (privacy.PRIVATE_KEYS: position, tyre sensor IDs, values holding parts of the VIN) are always zeros.
    The identifiers inside ED20, EDA0 and F13F (privacy.EMBEDDED_ID_DIDS) and the private bytes of privacy.PARTLY_PRIVATE replies are
    zeros too; the rest of those values is kept.

    JSON is {"export_schema", "release", "release_read_on", "tool", "commit", "rows"}: release is the latest stored
    1001:D0D0 read (null when none is stored) and applies to the car at that day, not to every row (rows can span days). --no-data leaves out every DID value (module, DID, status and length only)."""
    names = decode.load_dids()
    sigs = decode.load()
    sig_by: dict[tuple[int, int], list[dict]] = {}
    for sig in sigs:
        for mod in sig["module"].split(","):
            sig_by.setdefault((int(mod, 16), int(sig["did"], 16)), []).append(sig)
    mods = [args.module] if args.module is not None else sorted(catalogue_modules())
    rows = []
    for tgt in mods:
        for did, rec in sorted(store.load_scans(tgt).items()):
            if rec["status"] in ("timeout", "suspect") and not args.all:
                continue
            if store.retryable(rec):
                continue
            row = {"module": "%04X" % tgt, "did": "%04X" % did, "status": rec["status"],
                   "name": names.get(did, {}).get("name", ""),
                   "signals": [s["id"] for s in sig_by.get((tgt, did), [])]}
            if rec["status"] == "ok":
                data = rec.get("data") or ""
                if not args.no_data:
                    row["data"] = ("00" * (len(data) // 2) if private_key("%04X:%04X" % (tgt, did))
                                   else export_value(did, data))
                row["length_bytes"] = len(data) // 2
            elif rec["status"] == "nrc":
                row["code"] = rec.get("code", "")
            elif rec["status"] in ("hazard", "suspect"):
                row["why"] = rec.get("why", "")
            rows.append(row)
    if args.format == "json":
        release, read_on = stored_release()
        doc = {"export_schema": EXPORT_SCHEMA, "release": release, "release_read_on": read_on, "tool": __version__,
               "commit": os.environ.get("P4_COMMIT", ""), "rows": rows}
        text = json.dumps(doc, indent=1, sort_keys=True) + "\n"
    else:
        import csv as _csv
        import io
        buf = io.StringIO()
        w = _csv.writer(buf)
        w.writerow(["module", "did", "status", "length_bytes", "data", "nrc", "name", "signals", "why"])
        for r in rows:
            w.writerow([r["module"], r["did"], r["status"], r.get("length_bytes", ""), r.get("data", ""),
                        r.get("code", ""), r["name"], " ".join(r["signals"]), r.get("why", "")])
        text = buf.getvalue()
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
        print("%d rows -> %s" % (len(rows), args.out))
    else:
        print(text, end="")


def cmd_report(args):
    """Markdown summary of one run day: scans, DTCs, watches and marks (offline)."""
    day = args.date or datetime.date.today().isoformat()
    d = os.path.join(store.root(), "runs", day)
    if not os.path.isdir(d):
        raise SystemExit("no runs/%s" % day)
    scans: dict[str, dict] = {}
    for path in sorted(glob.glob(os.path.join(d, "scan-*.jsonl"))):
        tgt = os.path.basename(path)[5:9]
        recs = [r for r in store.read_jsonl(path) if "did" in r]
        counts = {}
        for r in recs:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        scans[tgt] = counts
    dtcs = {}
    for path in sorted(glob.glob(os.path.join(d, "dtc-*.jsonl"))):
        tgt = os.path.basename(path)[4:8]
        stored = None
        for r in store.read_jsonl(path):
            if r.get("kind") == "stored" and r.get("status") == "ok":
                stored = len(dtc_records(bytes.fromhex(r["raw"])))
        if stored is not None:
            dtcs[tgt] = stored
    watches = {}
    for path in sorted(glob.glob(os.path.join(d, "watch-*.log"))):
        changes, first, last = watch_changes(path, datetime.date.fromisoformat(day))
        watches[os.path.basename(path)] = len(changes)
    marks = store.read_jsonl(os.path.join(d, "marks.jsonl")) if os.path.exists(os.path.join(d, "marks.jsonl")) else []
    lines = ["# Run %s" % day, "", "## Scans", ""]
    if scans:
        lines += ["| Module | OK | refused | silent | hazards |", "|---|---|---|---|---|"]
        for tgt, c in sorted(scans.items()):
            lines.append("| %s | %d | %d | %d | %d |" % (tgt, c.get("ok", 0), c.get("nrc", 0),
                                                         c.get("timeout", 0), c.get("hazard", 0)))
    else:
        lines.append("_none_")
    lines += ["", "## Stored DTCs", ""]
    lines += ["- %s: %d" % (t, n) for t, n in sorted(dtcs.items())] or ["_none_"]
    lines += ["", "## Watches", ""]
    lines += ["- %s: %d changes" % (n, c) for n, c in sorted(watches.items())] or ["_none_"]
    lines += ["", "## Marks", ""]
    lines += ["- %s %s" % (m.get("t", ""), m.get("mark", "")) for m in marks] or ["_none_"]
    text = "\n".join(lines) + "\n"
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
        print("%s -> %s" % (day, args.out))
    else:
        print(text, end="")


def cmd_crosscheck(args):
    """New runs against all earlier runs and catalogue/checks.yaml (offline; never edits catalogue/ or docs/)."""
    from . import crosscheck
    root = store.root()
    days = crosscheck.pick_days(root, args.date, args.since)
    text = crosscheck.report(root, days, crosscheck.load_checks(), decode.load())
    if args.write:
        path = os.path.join(root, "runs", days[-1], "crosscheck.md")
        with open(path, "w") as f:
            f.write(text)
        print("crosscheck -> %s" % os.path.relpath(path, root))
    else:
        print(text, end="")


def cmd_ledger(args):
    """Marked tests: when, the marks, the DIDs polled and what each did at the steps, with what a test still lacks."""
    from . import crosscheck, ledger
    for option, v in (("--since", args.since), ("--until", args.until)):
        if v is not None:
            try:
                if not re.fullmatch(r"\d{4}-\d\d-\d\d", v):
                    raise ValueError(v)
                datetime.date.fromisoformat(v)
            except ValueError:
                raise SystemExit("%s takes YYYY-MM-DD, got %r" % (option, v))
    words, keys = ledger.split_args(args.what)
    if args.now and words:
        raise SystemExit("--now is the newest test: name DIDs with it, or leave --now out to search by word")
    days = crosscheck.run_days(store.root())
    if not days or args.until and args.until < days[0]:
        raise SystemExit("no run days in runs/" + (" up to %s" % args.until if args.until else ""))
    way = {"before": "after", "after": "before", None: None}[args.marks_written]  # a change comes after a mark written before the step
    sigs = ledger.signals_by_key(decode.load())
    led = ledger.gather(store.root(), days, keys, way, args.until or "9999", frozenset(sigs))
    picked = ledger.newest(led) if args.now else ledger.pick_tests(led, words, keys, args.since or "")
    if args.json:
        print(ledger.as_json(led, sigs, picked, keys, args.now))
    else:
        print("\n".join(ledger.report(led, sigs, picked, words, keys, args.now, args.all)))
    if words or args.now:  # found by the marks, not named on the command line (those get hidden_note)
        seen = {k for n in picked for k in [*led.polled.get(n, set()), *led.quiet.get(n, {})]} if not keys else set()
        if part := sorted(k for k in seen if partly_private(k)):
            print("private in part, given as zeros, so a change in those bytes alone is not shown: %s (docs/private-data.md)" % " ".join(part), file=sys.stderr)


def main(argv=None):
    # allow_abbrev=False: `--ho X` must not stand in for `--host X` (the ./p4 wrapper only knows the full names).
    p = argparse.ArgumentParser(prog="p4", description=__doc__, allow_abbrev=False)
    p.add_argument("--host", default=os.environ.get("P4_HOST", "169.254.19.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("P4_PORT", "13400")))
    p.add_argument("--retries", type=int, default=3, help="connection attempts before giving up")
    p.add_argument("--retry-wait", type=float, default=5.0, help="seconds between connection attempts")
    p.add_argument("--allow-caution", action="store_true",
                   help="allow reads marked caution in catalogue/hazards.yaml (refused by default; a paced scan allows them)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("discover", help="find module addresses")
    s.add_argument("--start", type=hexint, default=0x1000)
    s.add_argument("--end", type=hexint, default=0x1FFE)
    s.add_argument("--timeout", type=float, default=0.3)
    s.set_defaults(fn=cmd_discover)

    s = sub.add_parser("identify", help="read part numbers / serials")
    s.add_argument("targets", nargs="+", help="module addresses, or 'all'")
    s.set_defaults(fn=cmd_identify)

    s = sub.add_parser("whois", help="one-shot profile of a module: usage mode, identity DIDs, DTCs, closest cousins")
    s.add_argument("target", type=hexint)
    add_json(s)
    s.set_defaults(fn=cmd_whois)

    s = sub.add_parser("scan", help="find which DIDs a module answers")
    s.add_argument("target", type=hexint)
    s.add_argument("--beside", type=hexint, metavar="MODULE", help="scan this module too, at the same time (normal scan only); then scan each module alone to read again what timed out")
    s.add_argument("--ranges", default=DEFAULT_RANGES)
    s.add_argument("--like", type=hexint, help="try the DIDs that answered on this other module")
    s.add_argument("--dids-file", metavar="FILE", help="read DIDs from a file (hex, spaces/commas, # comments, ranges)")
    s.add_argument("--names", action="store_true", help="append catalogue/dids.yaml names to OK lines")
    s.add_argument("--timeout", type=float, default=0.5)
    s.add_argument("--rescan", action="store_true", help="try DIDs again even if an earlier run answered them")
    s.add_argument("--skip-silent-after", type=float, default=None, metavar="DAYS",
                   help="also skip DIDs that were silent within this many days (default: retry every timeout)")
    s.add_argument("--paced", type=float, default=None, metavar="SECONDS",
                   help="careful mode: read one DID, wait this long, check the module and gateway still answer; "
                        "stop at the first refusal, drop or silence and record that DID as a hazard")
    s.add_argument("--adaptive-timeout", action="store_true",
                   help="after 20 DIDs with no answer in a row, drop the per-DID timeout to 40%% (min 0.2 s); "
                        "every 50th DID still gets the full timeout as a probe, and any answer restores it. "
                        "Only for the normal scan, never --paced")
    s.add_argument("--recover", type=float, default=300.0, help="paced mode: seconds to wait for a silent module to come back")
    s.add_argument("--recover-poll", type=float, default=5.0, help="paced mode: seconds between checks while waiting")
    s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("xscan", help="scan one listed module in the extended diagnostic session (parked only; not a read)")
    s.add_argument("target", type=hexint)
    s.add_argument("--ranges", default="0000-FFFF")
    s.add_argument("--timeout", type=float, default=0.5)
    s.add_argument("--rescan", action="store_true", help="read DIDs again even if an earlier extended scan today recorded them")
    s.add_argument("--snapshot-check", action="store_true",
                   help="also read the module's known DIDs before and after; where its stored fault code list did not come "
                        "before the scan (no service 19, list too long, no answer) that comparison is the check")
    s.add_argument("--twin", type=hexint, metavar="MODULE",
                   help="the same unit's other address: its fault code lists are read before and after as well")
    s.set_defaults(fn=cmd_xscan)

    s = sub.add_parser("sweep", help="run a scan plan unattended: slots from a YAML file, watch after each, progress for the web")
    s.add_argument("--plan", required=True,
                   help="YAML file: a list of slots {module, ranges?, paced?, watch?, watch_secs?} "
                        "(or {slots: [...], parked: bool}); ranges defaults to the scan defaults, empty = no scan")
    s.add_argument("--timeout", type=float, default=0.5)
    s.add_argument("--rescan", action="store_true", help="try DIDs again even if an earlier run answered them")
    s.add_argument("--adaptive-timeout", action="store_true",
                   help="speed up long silent ranges (as ./p4 scan --adaptive-timeout)")
    s.add_argument("--skip-silent-after", type=float, default=None, metavar="DAYS",
                   help="also skip DIDs silent within this many days (default: retry every timeout)")
    s.add_argument("--dry-run", action="store_true", help="validate the plan and print ETAs; do not connect or write")
    s.add_argument("--max-minutes", type=float, default=None, help="stop between slots after this many minutes (default: no budget)")
    s.add_argument("--recover", type=float, default=300.0, help="paced slots: seconds to wait for a silent module to come back")
    s.add_argument("--recover-poll", type=float, default=5.0, help="paced slots: seconds between checks while waiting")
    s.set_defaults(fn=cmd_sweep)

    s = sub.add_parser("dtc", help="read stored and supported DTCs")
    s.add_argument("targets", nargs="+", help="module addresses, or 'all'")
    s.add_argument("--names", action="store_true", help="add the five-character code, its description and the failure type")
    s.add_argument("--freeze", metavar="DTC[,DTC]", help="read only the freeze frame of these 3-byte DTCs (19 04)")
    s.add_argument("--extended", metavar="DTC[,DTC]", help="read only the extended data records of these 3-byte DTCs (19 06)")
    s.add_argument("--record", type=hexint, metavar="NN", help="with --extended: one record number, hex (default FF, every record)")
    s.add_argument("--frames", action="store_true",
                   help="after the lists, read the freeze frame of each code that failed and has no saved one since its status changed, or is failing in this cycle")
    s.add_argument("--survey", action="store_true",
                   help="more fault code requests, parked: counts, narrower lists, first and latest codes, counters, freeze frames, extended data of every "
                        "stored code; the lists before and after are compared. Stops at a silent module, a dropped connection or a change")
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.set_defaults(fn=cmd_dtc)

    s = sub.add_parser("snapshot", help="save all known DIDs of some modules")
    s.add_argument("name")
    s.add_argument("targets", nargs="+", help="module addresses, or 'all'")
    s.set_defaults(fn=cmd_snapshot)

    s = sub.add_parser("diff", help="compare two snapshots (names or file paths)")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("--no-labels", dest="labels", action="store_false")
    add_json(s)
    s.set_defaults(fn=cmd_diff)

    s = sub.add_parser("watch", help="poll and print changes")
    s.add_argument("specs", nargs="+", help="1601 (all known DIDs) or 1601:E37B,2B1A")
    s.add_argument("--interval", type=float, default=0.0, help="pause between passes, seconds")
    s.add_argument("--gap", type=float, default=0.0, metavar="SECS", help="pause before each read, 0 to 1 second, for a module that misses reads sent back to back")
    s.add_argument("--timeout", type=float, default=1.0, metavar="SECS",
                   help="wait this long for each answer (1 to 10, default 1); if over 1, answers slower than 1 s are noted in the log")
    s.add_argument("--keepalive", type=float, default=0.0, metavar="SECS",
                   help="during a long --interval, send TesterPresent this often so the gateway keeps the session (0 = never)")
    s.add_argument("--baseline", type=float, default=20.0, help="seconds of 'car left alone' used to hide background noise (0 = none)")
    s.add_argument("--mute", type=int, default=0, help="also hide a value after this many changes in 10s (0 = never)")
    s.add_argument("--hide", default="", type=lambda v: set(v.upper().split(",")) if v else set())
    s.add_argument("--show-first", action="store_true", help="print initial values too")
    s.add_argument("--name", help="log file suffix")
    s.add_argument("--passes", type=int, help="stop after N passes (default: run until stopped)")
    s.add_argument("--multi", type=int, metavar="N",
                   help="ask a module for up to N DIDs in one request (not measured on the car yet: off by default); "
                        "falls back to single reads whenever a reply is refused, missing or does not fit")
    s.set_defaults(fn=cmd_watch)

    s = sub.add_parser("multitest", help="what one module does with several DIDs in one request, each value checked against single reads")
    s.add_argument("spec", help="1344 (its known DIDs, the first --max-dids) or 1344:D036,D039,D03A")
    s.add_argument("--sizes", default=MULTITEST_SIZES, help="DIDs per request to try, smallest first (default %(default)s)")
    s.add_argument("--rounds", type=int, default=5, help="times each size goes through the DIDs (default %(default)s)")
    s.add_argument("--max-dids", type=int, default=32, help="most DIDs taken from a module given without DIDs (default %(default)s)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_multitest)

    s = sub.add_parser("pairtest", help="can two modules be read at the same time: a single read to each, sent together, checked against the same reads alone")
    s.add_argument("modules", nargs=2, metavar="MODULE:ANSWERS,REFUSED", help="a DID that answers and one the module refuses, e.g. 1A27:40A3,40A0")
    s.add_argument("--rounds", type=int, default=25, help="rounds of four pairs (default %(default)s)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_pairtest)

    s = sub.add_parser("mark", help="add a timestamped line to local/session-log.md and runs/<date>/marks.jsonl")
    s.add_argument("text", nargs="+")
    s.set_defaults(fn=cmd_mark)

    s = sub.add_parser("clear-hazard", help="clear a scan's hazard record for a read that did not upset the module (offline)")
    s.add_argument("specs", nargs="+", metavar="MODULE:DID[,DID]")
    s.add_argument("--why", nargs="+", required=True, help="the evidence that the record is false (goes in the clear and the session log)")
    s.set_defaults(fn=cmd_clear_hazard)

    s = sub.add_parser("known", help="what has been scanned on a module")
    s.add_argument("targets", nargs="+", help="module addresses, or 'all'")
    s.add_argument("--list", action="store_true")
    s.add_argument("--names", action="store_true", help="append catalogue/dids.yaml names")
    add_json(s)
    s.set_defaults(fn=cmd_known)

    s = sub.add_parser("didmap", help="regenerate docs/did-map.csv from runs/ (offline)")
    s.add_argument("--check", action="store_true", help="exit 1 if docs/did-map.csv is stale instead of writing it")
    s.set_defaults(fn=cmd_didmap)

    s = sub.add_parser("hazards", help="reads that are blocked or cautioned, and why (offline)")
    add_json(s)
    s.set_defaults(fn=cmd_hazards)

    s = sub.add_parser("runs", help="run days: scans, DTCs, watches, size (offline)")
    add_json(s)
    s.set_defaults(fn=cmd_runs)

    s = sub.add_parser("tree", help="DID coverage per module as a 0x1000-block bar (offline)")
    s.add_argument("--module", type=hexint, help="one module (default: every catalogue module)")
    add_json(s)
    s.set_defaults(fn=cmd_tree)

    s = sub.add_parser("doctor", help="self-check catalogue, hazards, did-map and (unless --offline) the gateway")
    s.add_argument("--offline", action="store_true", help="skip the car/gateway checks")
    add_json(s)
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("export", help="export recorded DID facts as JSON or CSV (offline)")
    s.add_argument("--format", choices=("json", "csv"), default="json")
    s.add_argument("--module", type=hexint, help="one module (default: every catalogue module)")
    s.add_argument("--out", metavar="FILE", help="write here instead of stdout")
    s.add_argument("--all", action="store_true", help="include timeout rows too")
    s.add_argument("--no-data", action="store_true", help="leave out DID values: module, DID, status and length only (for sharing)")
    s.set_defaults(fn=cmd_export)

    s = sub.add_parser("report", help="markdown summary of one run day (offline)")
    s.add_argument("date", nargs="?", metavar="YYYY-MM-DD", help="run day (default: today)")
    s.add_argument("--out", metavar="FILE", help="write here instead of stdout")
    s.set_defaults(fn=cmd_report)

    s = sub.add_parser("did", help="look up a DID by hex value or catalogue name (offline)")
    s.add_argument("name", help="hex DID (e.g. E37B) or part of a name (e.g. speed)")
    add_json(s)
    s.set_defaults(fn=cmd_did)

    s = sub.add_parser("read", help="read MODULE:DID[,DID] once (or --repeat) with the usual guard")
    s.add_argument("spec", help="MODULE:DID[,DID], e.g. 1601:E37B or 1601:E37B,2B15")
    s.add_argument("--repeat", type=int, default=1, metavar="N", help="read the set N times (default 1)")
    s.add_argument("--interval", type=float, default=0.0, help="seconds between repeats")
    s.add_argument("--multi", action="store_true",
                   help="experimental: one 0x22 with several DIDs (split needs docs/did-map.csv lengths)")
    add_json(s)
    s.set_defaults(fn=cmd_read)

    s = sub.add_parser("scaling", help="ask one module how it scales some DIDs (service 24; parked only; never yet sent to a car)")
    s.add_argument("target", type=hexint)
    s.add_argument("dids", nargs="+", metavar="DID", help="DIDs, separate or comma-joined, e.g. D900 D901 or D900,D901")
    s.add_argument("--timeout", type=float, default=1.0)
    s.set_defaults(fn=cmd_scaling)

    s = sub.add_parser("powermode", help="ask the gateway its DoIP power mode and entity status over UDP, with no diagnostic "
                                         "connection (never yet sent to a car)")
    s.add_argument("--only", choices=("power", "entity"), help="send one of the two requests")
    s.add_argument("--timeout", type=float, default=1.0)
    add_json(s)
    s.set_defaults(fn=cmd_powermode)

    s = sub.add_parser("import-legacy", help="convert the sweeps and poll logs of 2026-11-10 in local/reads/ into runs/")
    s.add_argument("--date", default="2026-11-10")
    s.set_defaults(fn=cmd_import_legacy)

    s = sub.add_parser("strings", help="readable text in answered DIDs, identifiers masked (offline)")
    s.add_argument("targets", nargs="+", help="module addresses, or 'all'")
    s.add_argument("--names", action="store_true", help="append catalogue/dids.yaml names")
    add_json(s)
    s.set_defaults(fn=cmd_strings)

    s = sub.add_parser("correlate", help="watch CHANGE lines near each mark of a run day (offline)")
    s.add_argument("date", help="run day, YYYY-MM-DD")
    s.add_argument("logs", nargs="*", help="watch log file names in that day (default: all watch-*.log)")
    s.add_argument("--before", type=float, default=2.0, help="seconds before a mark to include")
    s.add_argument("--after", type=float, default=15.0, help="seconds after a mark to include")
    s.set_defaults(fn=cmd_correlate)

    s = sub.add_parser("crosscheck", help="new runs against earlier runs and catalogue/checks.yaml: proposed changes (offline)")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--date", metavar="YYYY-MM-DD", help="the new run day (default: the latest)")
    g.add_argument("--since", metavar="YYYY-MM-DD", help="every run day from this one on is new")
    s.add_argument("--write", action="store_true", help="save the report as runs/<latest new day>/crosscheck.md")
    s.set_defaults(fn=cmd_crosscheck)

    s = sub.add_parser("ledger", help="every marked test: when, its marks, the DIDs polled, their changes per direction and what they still lack (offline)")
    s.add_argument("what", nargs="*", metavar="WORD|MOD:DID",
                   help="only tests with all these words in one mark, or in which one of these DIDs was polled (default: one line per test)")
    s.add_argument("--now", action="store_true", help="the newest test: what each candidate still lacks (while it runs, or after)")
    s.add_argument("--since", metavar="YYYY-MM-DD", help="list tests from this day on")
    s.add_argument("--until", metavar="YYYY-MM-DD", help="use nothing recorded after this day: what was known then")
    s.add_argument("--all", action="store_true", help="also Confirmed signals and fields that flip about")
    s.add_argument("--marks-written", choices=("before", "after"),
                   help="whether the marks were written before or after each step (default: decided per test from the changes)")
    add_json(s)
    s.set_defaults(fn=cmd_ledger)

    s = sub.add_parser("similar", help="modules whose answered DIDs look most like a target's (offline)")
    s.add_argument("target", type=hexint, nargs="?", help="module to match (not needed with --families or --identity)")
    s.add_argument("--top", type=int, metavar="N", help="how many matches to list (default 8; with --identity: every pair found)")
    s.add_argument("--families", action="store_true", help="print the clusters of look-alike modules instead")
    s.add_argument("--identity", action="store_true",
                   help="per close pair (all modules, or those with the target): overlap, shared rare DIDs, part-number "
                        "DIDs equal or not, and a serial verdict in words (equal, different, placeholder, masked, not read, unreadable, "
                        "not comparable); no serial is printed")
    s.add_argument("--min-shared", type=float, default=0.8, metavar="SCORE",
                   help="--identity: minimum overlap score to list a pair (default 0.8); a pair with an equal "
                        "serial is listed whatever its score")
    s.add_argument("--threshold", type=float, default=0.8, metavar="SCORE",
                   help="--families: minimum Jaccard score to put two modules in one family (default 0.8)")
    s.add_argument("--refused", action="store_true",
                   help="also score the exists-but-refused DID sets (NRC 31 sets are family fingerprints too)")
    add_json(s)
    s.set_defaults(fn=cmd_similar)

    s = sub.add_parser("scandiff", help="which DIDs changed status between two run days (offline)")
    s.add_argument("target", type=hexint)
    s.add_argument("--day-a", metavar="YYYY-MM-DD", help="first day (default: earliest with a scan file)")
    s.add_argument("--day-b", metavar="YYYY-MM-DD", help="second day (default: latest with a scan file)")
    add_json(s)
    s.set_defaults(fn=cmd_scandiff)

    s = sub.add_parser("dtcdiff", help="which stored DTCs appeared or cleared between two run days (offline)")
    s.add_argument("targets", nargs="*", help="module addresses, or 'all' (default: every module with dtc files)")
    s.add_argument("--day-a", metavar="YYYY-MM-DD", help="first day (default: earliest with a dtc file)")
    s.add_argument("--day-b", metavar="YYYY-MM-DD", help="second day (default: latest with a dtc file)")
    add_json(s)
    s.set_defaults(fn=cmd_dtcdiff)

    s = sub.add_parser("dtclog", help="fault code statuses over time, and when each code was set (offline)")
    s.add_argument("targets", nargs="*", help="module addresses, or 'all' (default: every module with fault code reads)")
    s.add_argument("--code", metavar="DTC", help="one 3-byte code: every status it had")
    s.add_argument("--all", action="store_true", help="also list the changes a new cycle makes (bits 40, 10 and 02)")
    add_json(s)
    s.set_defaults(fn=cmd_dtclog)

    s = sub.add_parser("ranges", help="suggested --ranges specs from answered DIDs (offline)")
    s.add_argument("--module", type=hexint, help="one module (default: every module in docs/did-map.csv)")
    s.add_argument("--all", action="store_true", help="one union spec: DIDs answered by --min-modules modules or more")
    s.add_argument("--min-modules", type=int, default=3, metavar="N", help="--all: how many modules must answer a DID (default 3)")
    s.add_argument("--gap", type=lambda v: int(v, 0), default=0x40, metavar="N",
                   help="max space between consecutive DIDs in one range, e.g. 0x40")
    add_json(s)
    s.set_defaults(fn=cmd_ranges)

    s = sub.add_parser("flips", help="values equal in snapshots A and C but different in B: changed and changed back (offline)")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("c")
    s.add_argument("--snap-d", action="append", metavar="SNAP", help="further snapshot(s) to confirm A==C!=B==D (repeatable)")
    s.add_argument("--all", action="store_true", help="include clocks and counters (DD00-DD02, D200-D2FF, 9007)")
    s.add_argument("--short", type=int, metavar="N", help="truncate values to N characters")
    s.set_defaults(fn=cmd_flips)

    s = sub.add_parser("changes", help="compact 'time key new-value' list from a watch log's CHANGE lines (offline)")
    s.add_argument("log", help="watch log path, or file name inside runs/*/")
    s.add_argument("--since", metavar="HH:MM:SS")
    s.add_argument("--until", metavar="HH:MM:SS")
    s.add_argument("--keys", metavar="MOD:DID,...", help="only these keys")
    s.add_argument("--width", type=int, metavar="N", help="truncate values to N characters")
    s.add_argument("--significant", type=int, metavar="N",
                   help="drop same-length hex changes of N counts or fewer (per byte or as a whole number)")
    s.set_defaults(fn=cmd_changes)

    s = sub.add_parser("timein", help="seconds each value of one DID was current, split by the state of others; "
                                      "from change-only logs (offline)")
    s.add_argument("key", metavar="MOD:DID", help="the DID whose values are timed")
    s.add_argument("--by", required=True, metavar="MOD:DID[,MOD:DID]", help="the DIDs whose state splits the time")
    s.add_argument("--bands", action="append", metavar="MOD:DID=EDGES",
                   help="put a numeric DID into ranges instead of raw values (repeatable): "
                        "--bands 1631:D003=0.001,10,80 gives <0.001, 0.001 to <10, 10 to <80 and >=80")
    s.add_argument("--scale", action="append", metavar="MOD:DID=FACTOR",
                   help="multiply a banded DID's raw value before banding (repeatable): --scale 1631:D003=0.0140625")
    s.add_argument("--signed", action="append", metavar="MOD:DID",
                   help="read a banded DID's reply as two's complement (repeatable)")
    s.add_argument("--max-hold", type=float, default=analysis.MAX_HOLD, metavar="SECONDS",
                   help="flag (and still count) a single stretch in one state longer than this (default 600)")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--date", metavar="YYYY-MM-DD", help="one run day (default: every run day)")
    g.add_argument("--since", metavar="YYYY-MM-DD", help="every run day from this one on")
    add_json(s)
    s.set_defaults(fn=cmd_timein)

    s = sub.add_parser("stepsize", help="per DID: distinct values, common step, smallest non-zero value, count below "
                                        "a floor (offline)")
    s.add_argument("keys", nargs="+", metavar="MOD:DID")
    s.add_argument("--signed", action="store_true", help="read the word as two's complement")
    s.add_argument("--byte", type=int, default=0, metavar="N", help="first byte of the word, counted from 0 (default 0)")
    s.add_argument("--bytes", type=int, metavar="N", help="length of the word (default: the rest of the reply)")
    s.add_argument("--floor", type=float, metavar="N", help="count the non-zero values with a magnitude below N")
    s.add_argument("--skip", metavar="HEX[,HEX]",
                   help="'not available' words to leave out, tested on the raw word before decoding, e.g. ffff,7fff")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--date", metavar="YYYY-MM-DD", help="one run day (default: every run day)")
    g.add_argument("--since", metavar="YYYY-MM-DD", help="every run day from this one on")
    add_json(s)
    s.set_defaults(fn=cmd_stepsize)

    s = sub.add_parser("events", help="one DID's changes on every module grouped into car-wide events, with the "
                                      "marks near each (offline)")
    s.add_argument("did", metavar="DID", help="four hex digits, e.g. DD0A")
    s.add_argument("--date", action="append", metavar="YYYY-MM-DD[,YYYY-MM-DD]",
                   help="days to list, matched in UTC (repeatable or a comma list; default: every run day); the "
                        "folders of the day before and after are read too, and older ones (a watch writes into its start "
                        "day's folder through any number of midnights)")
    s.add_argument("--module", action="append", metavar="MOD[,MOD]", help="only these modules (repeatable or a comma list)")
    s.add_argument("--gap", type=float, default=10, metavar="SECONDS",
                   help="a change with the same old -> new at most this long after the event's latest change joins it, "
                        "unless its module is already in it: a flapping module starts a new event (default 10)")
    s.add_argument("--between-logs", action="store_true",
                   help="also list changes between separate watch logs (a run's first value differs from the end value "
                        "of the module's latest earlier run, in another log; no exact time). Counted, not listed, by default")
    s.add_argument("--window", type=float, default=120, metavar="SECONDS",
                   help="list the marks from this long before an event's start (for an event with no exact time, the "
                        "start of its window) to this long after its latest change (default 120; the text shows the "
                        "nearest 10)")
    add_json(s)
    s.set_defaults(fn=cmd_events)

    s = sub.add_parser("findvalue", help="positions that decode to X in snapshot A and Y in B, or X in one snapshot (offline)")
    s.add_argument("a")
    s.add_argument("b", nargs="?")
    s.add_argument("--from", dest="from_", type=float, metavar="X", help="decoded value in A")
    s.add_argument("--to", type=float, metavar="Y", help="decoded value in B")
    s.add_argument("--value", type=float, metavar="X", help="single-snapshot mode: positions equal to X")
    s.add_argument("--tol", type=float, default=0.5, help="largest decoded error accepted (default 0.5, capped at half a step)")
    s.set_defaults(fn=cmd_findvalue)

    s = sub.add_parser("signals", help="list and validate catalogue/signals.yaml")
    add_json(s)
    s.set_defaults(fn=cmd_signals)

    relate.add_commands(sub)
    census.add_commands(sub)

    s = sub.add_parser("trips", help="drives and charges over all run days from Confirmed signals, and the capacity summed over charges (offline)")
    s.add_argument("--date", action="append", metavar="YYYY-MM-DD", help="only this run day (repeatable; default: all)")
    add_json(s)
    s.set_defaults(fn=cmd_trips)

    args = p.parse_args(argv)
    try:
        args.fn(args)
    except FunctionalTarget as e:
        raise SystemExit(str(e))
    finally:  # also when the command ends in an error, which can come after it has shown such a reply
        for key in asked_partly_private(sys.argv[1:] if argv is None else argv):
            print(hidden_note(key), file=sys.stderr)


if __name__ == "__main__":
    main()
