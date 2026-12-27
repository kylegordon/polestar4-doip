"""`./p4 dtc --survey`: the fault code requests (service 19) in REQUESTS and ONE_CODE, freeze frames and extended data, one module at a time.

The module's stored and supported lists are read first and last (two narrower lists where it gives neither; with none of them it is skipped). In
between come the requests of REQUESTS, then the ones that name a code. The survey of a module ends at three requests in a row without an
answer (the lists do not count: some modules are slow with them); the whole run ends (Stop) when a module goes silent, the connection drops, the
car does not read Park, or the lists afterwards are gone or show more than a new cycle. A refusal is an answer: a request the module does not support is asked once."""
import time
from collections.abc import Callable
from typing import Any

from . import faults, store
from .client import ConnectionLost, Result, is_transient

REQUESTS = [
    ("1901FF", "count, any status"), ("190101", "count, failing now"), ("190104", "count, pending"), ("190108", "count, confirmed"),
    ("190201", "list, failing now"), ("190204", "list, pending"), ("190208", "list, confirmed"),
    ("1903", "freeze frames held"),
    ("190B", "first failed code"), ("190C", "first confirmed code"), ("190D", "latest failed code"), ("190E", "latest confirmed code"),
    ("1914", "fault detection counters"), ("1915", "permanent codes"),
    ("1907FFFF", "count by severity"), ("1908FFFF", "list by severity"), ("1917FF01", "list, other memory"),
]
ONE_CODE = [("1909%s", "severity of a code"), ("1918%sFF01", "freeze frame, other memory"), ("1919%sFF01", "extended data, other memory")]
UNSUPPORTED = {0x11, 0x12, 0x7E, 0x7F}  # service or sub-function not supported (in this session): no need to ask it about another code
MISSES = 3
TIMEOUT = 3.0  # seconds for one request, as ./p4 dtc
LIST_TIMEOUT = 10.0  # for the two full lists: some modules often give none within 3 s
BUSY_WAIT = 1.0  # seconds before a busy module is asked again, twice at most
SETTLE = 10.0  # seconds to wait after a missed answer: one that comes late could be taken for the next request's (a 59 02 names no status mask)
PARK_GEAR = (0x1601, 0xE4A9)  # selected gear, 00 = P
PARK_S = 10.0  # longest the survey goes on without reading the gear again
NARROW = [("confirmed", "190208"), ("pending", "190204"), ("failing", "190201")]  # lists to compare on a module that gives neither full one


class Stop(Exception):
    """End the whole run, not only this module."""


def frames_held(data: bytes) -> list[str]:
    """The codes in a 59 03 reply (code and record number, 4 bytes each), once each."""
    return list(dict.fromkeys(data[i:i + 3].hex().upper() for i in range(2, len(data) - 3, 4)))


def whole(r: Result) -> bool:
    """A list reply of the right length: availability byte, then 4 bytes a code."""
    return r.status == "ok" and len(r.data) >= 3 and (len(r.data) - 3) % 4 == 0


class Survey:
    def __init__(self, link: Any, tgt: int, gateway: int, save: Callable[[dict], None], say: Callable[..., None]):
        self.link, self.tgt, self.gateway, self.save, self.say = link, tgt, gateway, save, say
        self.misses = 0
        self.ended = False
        self.parked = float("-inf")

    def direct(self, method: str, *a: Any) -> Result:
        """On the connection itself, not through Link.do: that would send a request that dropped the connection again."""
        r: Result = getattr(self.link.c, method)(*a)
        return r

    def alive(self, addr: int) -> bool:
        return any(self.direct("tester_present", addr).status in ("ok", "nrc") for _ in range(3))

    def need_park(self) -> None:
        try:
            for _ in range(2):  # one lost reply must not end the run
                r = self.direct("read_did", *PARK_GEAR)
                if r.status == "ok":
                    break
        except ConnectionLost as e:
            raise Stop("the connection dropped at the gear read %04X:%04X (%s)" % (*PARK_GEAR, e)) from None
        if r.status != "ok" or r.payload != b"\x00":
            raise Stop("the car does not read Park (%04X:%04X %s)" % (*PARK_GEAR, r.text()))
        self.parked = time.monotonic()

    def ask(self, req: str, timeout: float | None = None, **more: str) -> Result:
        """One request, saved. Three in a row without an answer end this module's survey; a silent module or a dropped connection ends the run."""
        if time.monotonic() - self.parked > PARK_S:
            self.need_park()
        try:
            r = self.direct("request", self.tgt, bytes.fromhex(req), timeout or TIMEOUT)
            for _ in range(2):
                if r.status == "nrc" and is_transient(r.code):
                    time.sleep(BUSY_WAIT)
                    r = self.direct("request", self.tgt, bytes.fromhex(req), timeout or TIMEOUT)
        except ConnectionLost as e:
            self.save({"t": store.stamp(), "kind": "survey", "req": req, **more, "status": "lost"})
            raise Stop("the connection dropped at %s (%s)" % (req, e)) from None
        rec: dict[str, Any] = {"t": store.stamp(), "kind": "survey", "req": req, "status": r.status, **more}
        if r.status == "ok":
            rec["raw"] = r.data.hex()
            if more.get("kind") in ("stored", "supported") and not whole(r):
                rec["kind"] = "survey"  # no list: the other commands must not read it as an empty one
            elif more.get("kind") in ("stored", "supported"):  # as ./p4 dtc saves a list
                rec["dtcs"] = [{"dtc": c, "status": "%02X" % s} for c, s in faults.records(r.data).items()]
        else:
            rec["code"] = None if r.code is None else "%02X" % r.code
        self.save(rec)
        if r.status in ("ok", "nrc"):
            self.misses = 0
            return r
        self.misses += 1
        time.sleep(SETTLE)
        try:
            if not self.alive(self.tgt):
                raise Stop("silent after %s (the gateway %s)" % (req, "answers" if self.alive(self.gateway) else "is silent too"))
        except ConnectionLost as e:
            raise Stop("the connection dropped after %s went unanswered (%s)" % (req, e)) from None
        self.ended = self.misses >= MISSES
        return r

    def lists(self, want: dict[str, dict[str, int]] | None = None) -> dict[str, dict[str, int]]:
        """The module's fault code lists. want: the ones read before the survey, which are asked twice if need be."""
        out: dict[str, dict[str, int]] = {}

        def read(name: str, req: str, timeout: float | None, **more: str) -> Result:
            r = self.ask(req, timeout, **more)
            if whole(r):
                out[name] = faults.records(r.data)
            self.say("%04X %s: %s" % (self.tgt, name, "%d DTCs" % len(out[name]) if name in out else r.text() if r.status != "ok" else "not a list"))
            return r
        full = [("stored", "1902FF"), ("supported", "190A")]
        first = {kind: read(kind, req, LIST_TIMEOUT, kind=kind) for kind, req in full}
        again = [k for k, r in first.items() if k not in out and (r.status != "nrc" or is_transient(r.code)) and (k in want if want else not out)]
        for kind, req in full:
            if kind in again:
                read(kind, req, LIST_TIMEOUT, kind=kind)
        unsupported = all(r.status == "nrc" and r.code in UNSUPPORTED for r in first.values())
        for kind, req in NARROW if not unsupported and not (out.keys() & want.keys() if want else out) else []:
            read(kind, req, None)
        self.misses, self.ended = 0, False  # a list that never comes says nothing about the requests after it
        return out

    def each(self, req: str, what: str, kind: str, codes: list[str], status: dict[str, int]) -> None:
        """One request per code, until the module says it does not support it."""
        got = refused = busy = 0
        for code in codes:
            r = self.ask(req % code, None, kind=kind, dtc=code, **({"dtc_status": "%02X" % status[code]} if code in status else {}),
                         **({"record": "FF"} if kind == "extended" else {}))
            got += r.status == "ok"
            busy += r.status == "nrc" and is_transient(r.code)
            refused += r.status == "nrc" and not is_transient(r.code)
            if self.ended or r.status == "nrc" and r.code in UNSUPPORTED:
                break
        self.say("%04X %s: %d codes, %d answered, %d refused%s%s" % (
            self.tgt, what, len(codes), got, refused, ", %d busy" % busy if busy else "", "; not supported" if r.status == "nrc" and r.code in UNSUPPORTED else "") if codes else
            "%04X %s: no codes" % (self.tgt, what))

    def run(self) -> None:
        before = self.lists()
        if not before:
            self.say("%04X: skipped, no fault code list to compare" % self.tgt)
            return
        status = {c: s for codes in before.values() for c, s in codes.items() if s}
        held: list[str] | None = None
        for req, what in REQUESTS:
            missed = self.misses
            r = self.ask(req)
            self.say("%04X %s %s: %s" % (self.tgt, req, what, "%d bytes" % len(r.data) if r.status == "ok" else r.text()))
            if req.startswith("1902") and r.status not in ("ok", "nrc"):
                self.misses, self.ended = missed, False  # some modules are slow with lists: not counted
            if self.ended:
                break
            if whole(r) and req.startswith("1902"):  # the only codes known on a module whose full list is refused as too long
                status = {c: s for c, s in faults.records(r.data).items() if s} | status
            if r.status == "ok" and req == "1903":
                held = frames_held(r.data)
        codes = sorted(status, key=lambda c: (not status[c] & faults.FAILED, c))  # the ones that failed first
        for form, what in ONE_CODE:
            if not self.ended:
                self.each(form, what, "survey", codes[:1], status)
        if not self.ended:
            self.each("1904%sFF", "freeze frames", "freeze", codes if held is None else held, status)
        if not self.ended:
            self.each("1906%sFF", "extended data", "extended", codes, status)
        if self.ended:
            self.say("%04X: ended early, %d requests in a row not answered" % (self.tgt, MISSES))
        self.judge(before, self.lists(before))

    def judge(self, before: dict[str, dict[str, int]], after: dict[str, dict[str, int]]) -> None:
        both = [k for k in before if k in after]
        if not both:
            raise Stop("none of the lists read before (%s) could be read again" % ", ".join(before))
        if before.get("supported") and after.get("supported") == {}:
            raise Stop("the supported list came back empty, it had %d codes" % len(before["supported"]))
        if before.get("stored") and after.get("stored") == {} and "supported" not in both:
            raise Stop("the stored list came back empty, it had %d codes, and there is no other to compare" % len(before["stored"]))

        def status(lists: dict[str, dict[str, int]], kind: str, code: str) -> int | None:
            """None: not reported. Missing from any list but the supported one means 00, unless the module does not list the code at all."""
            if code in lists[kind]:
                return lists[kind][code]
            return None if kind == "supported" or "supported" in lists and code not in lists["supported"] else 0
        moved = set()
        for k in both:
            for c in before[k].keys() | after[k].keys():
                a, b = status(before, k, c), status(after, k, c)
                if faults.real_change(a or 0, b or 0) if a is not None else (b or 0) & (faults.FAILED | 0x80):  # new to the list: only a failure counts
                    moved.add("%s %s -> %s" % (c, *("not listed" if x is None else "%02X" % x for x in (a, b))))
        if moved:
            raise Stop("fault codes differ afterwards: %s" % ", ".join(sorted(moved)))
        self.say("%04X: fault codes the same before and after (%s%s)" % (
            self.tgt, ", ".join("%s: %d gone, %d new" % (k, len(before[k].keys() - after[k].keys()), len(after[k].keys() - before[k].keys()))
                                if before[k].keys() != after[k].keys() else k for k in both),
            "".join("; %s not read again" % k for k in before if k not in after)))
