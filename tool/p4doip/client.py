"""Read-only DoIP/UDS client.

Only UDS services in ALLOWED_SIDS can be sent. There is no flag to widen that:
anything that writes, runs routines or unlocks security is out of scope for this
tool. Every diagnostic send goes through _send_diag, which calls check_read_only
first (or, for the exception below, check_session_request in its place).

One exception, kept apart from the reads: DoIP.session() may ask a single module
for the extended diagnostic session (10 03) or back to the default one (10 01).
Only those two byte strings pass check_session_request, only to a module listed in
catalogue/sessions.yaml (see sessions.py), never to a broadcast address, and only
`./p4 xscan` calls it. The session unlocks nothing by itself: writes, routines and
security access stay refused in every session.

Service 24 (ReadScalingDataByIdentifier) is a read and is in ALLOWED_SIDS since 2026-12-28: exactly one DID a request,
and every hazard on a DID applies to it as it does to a 22 read of that DID. Only `./p4 scaling` builds it.

DoIP's own status requests (power mode, entity status) are not UDS and do not pass through here: see doipudp.py,
which has its own list of what may be sent.
"""
import socket
import struct
import time
from dataclasses import dataclass
from typing import Callable, NoReturn

from .hazards import BUILTIN_BLOCKED as BLOCKED_READS  # noqa: F401  (re-exported for docs/back-compat)
from .hazards import blocked_reason as _hazard_blocked
from .hazards import caution_reason as _hazard_caution
from .sessions import refusal as _session_refusal

ALLOWED_SIDS = {0x22: "ReadDataByIdentifier", 0x24: "ReadScalingDataByIdentifier", 0x19: "ReadDTCInformation",
                0x3E: "TesterPresent"}

# The only non-read requests the tool can build, and only through DoIP.session(): see check_session_request.
SESSION_REQUESTS = {b"\x10\x01": "default", b"\x10\x03": "extended"}

# UDS negative response codes (ISO 14229-1) by name, for readable output. Stored records keep the raw code.
NRC_NAMES = {0x10: "generalReject", 0x11: "serviceNotSupported", 0x12: "subFunctionNotSupported",
             0x13: "incorrectMessageLengthOrInvalidFormat", 0x14: "responseTooLong",
             0x21: "busyRepeatRequest", 0x22: "conditionsNotCorrect", 0x24: "requestSequenceError",
             0x25: "noResponseFromSubnetComponent", 0x31: "requestOutOfRange", 0x33: "securityAccessDenied",
             0x35: "invalidKey", 0x36: "excessiveNumberOfAttempts", 0x37: "requiredTimeDelayNotExpired",
             0x70: "uploadDownloadNotAccepted", 0x71: "transferDataSuspended", 0x72: "generalProgrammingFailure",
             0x73: "wrongBlockSequenceCounter", 0x78: "requestCorrectlyReceived-ResponsePending",
             0x7E: "subFunctionNotSupportedInActiveSession", 0x7F: "serviceNotSupportedInActiveSession"}


def nrc_name(code: int) -> str:
    return NRC_NAMES.get(code, "unlisted")

# A test module that keeps saying "response pending" must not hold the tool forever: cap the replies
# per request and turn the cap into an ordinary timeout (the DID stays retryable for the next run).
MAX_PENDING = 8
# After a timed-out read, late answers are swallowed until none has come for the first time below, at most for the second
# (_drain for the whole connection, Lanes for one module).
DRAIN_QUIET_S = 0.25
DRAIN_LIMIT_S = 2.0

# NRCs that mean "ask again", not "this DID does not exist": busyRepeatRequest and requestSequenceError
# (the latter after a dropped reply). They must never become a permanent answer in runs/.
TRANSIENT_NRCS = {0x21: "busyRepeatRequest", 0x24: "requestSequenceError"}


def is_transient(code: int | None) -> bool:
    return code is not None and code in TRANSIENT_NRCS


PORT = 13400
NACK_UNKNOWN_TARGET = 0x03

# Reads that are harmless in UDS terms but upset a module on this car live in catalogue/hazards.yaml plus
# one built-in block (see hazards.py). Keyed on (module, DID): the same DID can be a normal signal on
# another module (1635:EE13 is the HV discharge counter). Functional targets reach every module, so a
# blocked or caution DID is refused there too.
FUNCTIONAL_TARGETS = {0x1FFF, 0xE400}  # seen on this car (1FFF works, E400 is rejected)


def is_functional(target: int) -> bool:
    """True for addresses that may reach more than one module: 1FFF here, and the ISO 13400 non-physical
    range E000-EFFF (legislated and manufacturer functional groups)."""
    return target in FUNCTIONAL_TARGETS or 0xE000 <= target <= 0xEFFF


class ReadOnlyViolation(Exception):
    """Raised before anything is sent if a request is not a read."""


class BlockedRead(ReadOnlyViolation):
    """Raised before anything is sent if a read is blocked in catalogue/hazards.yaml."""


class CautionedRead(ReadOnlyViolation):
    """Raised before anything is sent if a read is a caution and --allow-caution was not given."""


class FunctionalTarget(ReadOnlyViolation):
    """Raised before anything is sent if a one-module request names a broadcast address. A broadcast reaches every
    module at once, so the per-module protections (careful pacing, hazard records in runs/) cannot apply to it."""


def blocked_reason(target: int, did: int) -> str | None:
    """Why reading `did` from `target` is refused, or None if it is allowed."""
    return _hazard_blocked(target, did, is_functional(target))


def caution_reason(target: int, did: int) -> str | None:
    """Why reading `did` from `target` is only allowed with --allow-caution, or None."""
    return _hazard_caution(target, did, is_functional(target))


def read_dids(uds: bytes) -> list[int]:
    """The DIDs a request asks about: those of a 0x22 read (one or many) and the one of a 0x24 scaling read, so a
    hazard on a DID covers both. Empty for any other service."""
    if uds[:1] not in (b"\x22", b"\x24"):
        return []
    return [struct.unpack(">H", uds[i:i + 2])[0] for i in range(1, len(uds) - 1, 2)]


def split_reply(data: bytes, lengths: dict[int, int]) -> dict[int, bytes] | None:
    """A positive multi-DID reply (62, then DID and value, repeated) cut into its values by the value lengths the
    caller knows, which is the only way to find the boundaries. `lengths` holds the DIDs of the request and no
    other. The reply may hold them in any order and leave some out. None unless every boundary is one of those
    DIDs, none comes twice and the last value ends exactly where the reply does: a caller must then read the DIDs
    one at a time and never guess."""
    if data[:1] != b"\x62" or len(data) < 3:
        return None
    out: dict[int, bytes] = {}
    pos = 1
    while pos < len(data):
        if pos + 2 > len(data):
            return None
        did = struct.unpack(">H", data[pos:pos + 2])[0]
        n = lengths.get(did)
        if n is None or did in out or pos + 2 + n > len(data):
            return None
        out[did] = data[pos + 2:pos + 2 + n]
        pos += 2 + n
    return out


def check_not_blocked(target: int, uds: bytes) -> None:
    for did in read_dids(uds):
        why = blocked_reason(target, did)
        if why:
            raise BlockedRead("refusing to read %04X:%04X: %s" % (target, did, why))


def check_not_cautioned(target: int, uds: bytes) -> None:
    for did in read_dids(uds):
        why = caution_reason(target, did)
        if why:
            raise CautionedRead("refusing caution read %04X:%04X without --allow-caution: %s"
                                % (target, did, why))


_ASKED_IN: set[int] = set()  # modules this process has sent 10 03 to: 10 01 to them is always allowed


class SessionRefused(ReadOnlyViolation):
    """Raised before anything is sent if a session request is not one of the two allowed, or its module is not listed."""


def check_session_request(target: int, uds: bytes) -> None:
    """The whole rule for the one non-read the tool can send. Exact bytes only, so no other sub-function and no
    suppress-response bit; one listed module only, so never a broadcast. A module already asked in may always be asked
    back out, even if sessions.yaml was edited or broken meanwhile."""
    if uds not in SESSION_REQUESTS:
        raise SessionRefused("only 10 01 and 10 03 can be sent as session requests, got %s" % (uds.hex() or "nothing"))
    if is_functional(target):
        raise SessionRefused("refusing a session request to %04X: a broadcast address reaches every module" % target)
    if uds == b"\x10\x01" and target in _ASKED_IN:
        return
    why = _session_refusal(target)
    if why:
        raise SessionRefused("refusing a session request: %s" % why)


class ConnectionLost(Exception):
    """The gateway closed or reset the connection (another tester connected?). The socket is already closed."""


class ActivationRefused(Exception):
    pass


@dataclass
class Result:
    status: str          # ok | nrc | nack | timeout
    data: bytes = b""    # full positive UDS response (status ok)
    code: int | None = None  # NRC (status nrc) or DoIP NACK code (status nack)
    note: str = ""       # why a timeout happened (e.g. the pending cap), for the log

    @property
    def payload(self) -> bytes:
        """Positive 0x22 or 0x24 response without the 62 or 64 + DID echo."""
        return self.data[3:] if self.data[:1] in (b"\x62", b"\x64") else self.data[1:]

    def text(self) -> str:
        if self.status == "ok":
            return "OK " + self.payload.hex()
        if self.status == "nrc":
            return "NRC %02X" % (self.code or 0)
        if self.status == "nack":
            return "NACK %02X" % (self.code or 0)
        return "no response"


def check_read_only(uds: bytes, allow_multi: bool = False) -> None:
    if not uds or uds[0] not in ALLOWED_SIDS:
        raise ReadOnlyViolation(
            "UDS service 0x%s is not a read; refusing to send" % (uds[:1].hex() or "??"))
    if uds[0] == 0x22:
        if allow_multi and (len(uds) < 3 or (len(uds) - 1) % 2):
            raise ReadOnlyViolation("0x22 needs whole DIDs, got %s" % uds.hex())
        if not allow_multi and len(uds) != 3:
            raise ReadOnlyViolation("0x22 must carry exactly one DID, got %s" % uds.hex())
    if uds[0] == 0x24 and len(uds) != 3:  # never several: the hazard check and the reply match are per DID
        raise ReadOnlyViolation("0x24 must carry exactly one DID, got %s" % uds.hex())
    if uds[0] == 0x19 and len(uds) < 2:
        raise ReadOnlyViolation("0x19 needs a sub-function")


def check_single_read(target: int, uds: bytes, allow_caution: bool) -> None:
    """Every rule for one request to one module, for the callers that must know before anything is sent."""
    if is_functional(target):
        raise FunctionalTarget("refusing %04X: a broadcast address reaches every module at once; name one module" % target)
    check_read_only(uds)
    check_not_blocked(target, uds)
    if not allow_caution:
        check_not_cautioned(target, uds)


def frame(ptype: int, payload: bytes) -> bytes:
    return struct.pack(">BBHI", 0x02, 0xFD, ptype, len(payload)) + payload


class DoIP:
    def __init__(self, host: str, port: int = PORT, tester: int = 0x0E80, connect_timeout: float = 5.0,
                 allow_caution: bool = False):
        self.host, self.port, self.tester, self.connect_timeout = host, port, tester, connect_timeout
        self.allow_caution = allow_caution
        self.sock: socket.socket | None = None
        self.buf = b""
        self.gateway = None
        self.on_send: Callable[[int, bytes], None] | None = None  # told of each request (module, bytes) as it goes out
        self._desync = False  # a request timed out: its answer may still arrive

    # -- connection -------------------------------------------------------
    def connect(self) -> "DoIP":
        self.close()
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
        except OSError as e:
            self.sock = None
            raise ConnectionLost("connect failed: %s" % e) from e
        try:
            self.buf = b""
            self._desync = False
            self._send(frame(0x0005, struct.pack(">HB", self.tester, 0x00) + b"\x00" * 4))
            got = self._recv(time.monotonic() + self.connect_timeout)
            if got is None:
                raise ConnectionLost("no routing activation response")
            ptype, p = got
            if ptype != 0x0006 or len(p) < 5 or p[4] != 0x10:
                raise ActivationRefused("routing activation refused: type %04X payload %s" % (ptype, p.hex()))
            self.gateway = struct.unpack(">H", p[2:4])[0]
        except BaseException:  # Ctrl-C too: a connection left open keeps the gateway's one tester slot
            self.close()
            raise
        return self

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *exc):
        self.close()

    def _lost(self, why: str, cause: Exception | None = None) -> NoReturn:
        self.close()  # never hold the gateway's single tester slot with a dead session
        raise ConnectionLost(why) from cause

    # -- framing ----------------------------------------------------------
    def _send(self, data: bytes) -> None:
        if self.sock is None:
            raise ConnectionLost("not connected")
        try:
            self.sock.sendall(data)
        except OSError as e:
            self._lost("send failed: %s" % e, e)

    def _recv(self, deadline: float):
        """Return (payload_type, payload) or None at the deadline."""
        while True:
            if len(self.buf) >= 8:
                if self.buf[0] ^ self.buf[1] != 0xFF:
                    self._lost("lost DoIP framing: %s" % self.buf[:8].hex())
                ptype, ln = struct.unpack(">HI", self.buf[2:8])
                if len(self.buf) >= 8 + ln:
                    payload, self.buf = self.buf[8:8 + ln], self.buf[8 + ln:]
                    if ptype == 0x0007:  # alive check: answer and carry on
                        self._send(frame(0x0008, struct.pack(">H", self.tester)))
                        continue
                    return ptype, payload
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            if self.sock is None:
                self._lost("not connected")
            try:
                self.sock.settimeout(left)
                chunk = self.sock.recv(65536)
            except socket.timeout:
                return None
            except (OSError, AttributeError) as e:
                self._lost("receive failed: %s" % e, e)
            if not chunk:
                self._lost("gateway closed the connection")
            self.buf += chunk

    def _drain(self, quiet: float = DRAIN_QUIET_S, limit: float = DRAIN_LIMIT_S) -> None:
        """After a timeout, swallow late answers so they are not mistaken for the next request's."""
        end = time.monotonic() + limit
        while time.monotonic() < end and self._recv(min(end, time.monotonic() + quiet)) is not None:
            pass
        self._desync = False

    def _send_diag(self, target: int, uds: bytes, multi: bool = False, session: bool = False) -> None:
        if session:
            check_session_request(target, uds)
        else:
            check_read_only(uds, allow_multi=multi)
            check_not_blocked(target, uds)
            if not self.allow_caution:
                check_not_cautioned(target, uds)
        if self.sock is None:
            raise ConnectionLost("not connected")
        if self._desync:
            self._drain()
        if session and uds == b"\x10\x03":
            _ASKED_IN.add(target)
        if self.on_send is not None:  # just before: a stop that lands during the send must not leave it unnoted
            self.on_send(target, uds)
        self._send(frame(0x8001, struct.pack(">HH", self.tester, target) + uds))

    @staticmethod
    def _matches(uds: bytes, resp: bytes) -> str | None:
        """Classify a UDS response to our request: ok | nrc | pending | None (not ours)."""
        if not resp:
            return None
        if resp[0] == 0x7F:
            if len(resp) >= 3 and resp[1] == uds[0]:
                return "pending" if resp[2] == 0x78 else "nrc"
            return None
        if resp[0] != uds[0] + 0x40:
            return None
        if uds[0] == 0x22 and resp[1:3] not in [uds[i:i + 2] for i in range(1, len(uds) - 1, 2)]:
            # Reply for another DID. A request for several is answered with the ones the module supports, in ISO
            # 14229-1, so its reply may open with any of them: taking only the first made a refused first DID look
            # like a timeout.
            return None
        if uds[0] == 0x24 and resp[1:3] != uds[1:3]:
            return None  # scaling data of another DID
        if uds[0] in (0x19, 0x10) and resp[1:2] != uds[1:2]:
            return None  # reply for another sub-function
        if uds[0] == 0x19 and uds[1:2] in (b"\x04", b"\x06") and resp[2:5] != uds[2:5]:
            return None  # reply about another fault code
        return "ok"

    # -- requests ---------------------------------------------------------
    def request(self, target: int, uds: bytes, timeout: float = 1.0, multi: bool = False, session: bool = False) -> Result:
        """Physical request: one answer expected from `target`. `multi` allows a 0x22 with several DIDs.
        A broadcast address is refused here, so every command built on this is covered; request_all is the only
        broadcast path and no command uses it."""
        if is_functional(target):
            raise FunctionalTarget("refusing %04X: a broadcast address reaches every module at once; name one module" % target)
        self._send_diag(target, uds, multi, session)
        deadline = time.monotonic() + timeout
        pending = 0
        while True:
            got = self._recv(deadline)
            if got is None:
                self._desync = True
                return Result("timeout")
            ptype, p = got
            if len(p) < 5 or struct.unpack(">H", p[:2])[0] != target:
                continue  # ACK/NACK/answer about some other address
            if ptype == 0x8003:
                return Result("nack", code=p[4])
            if ptype == 0x8001:
                kind = self._matches(uds, p[4:])
                if kind == "pending":
                    pending += 1
                    if pending > MAX_PENDING:
                        self._desync = True
                        return Result("timeout", note="%d response-pending replies (limit %d)" % (pending - 1, MAX_PENDING))
                    deadline = time.monotonic() + 5.0
                elif kind == "nrc":
                    return Result("nrc", code=p[6])
                elif kind == "ok":
                    return Result("ok", data=p[4:])
            # 0x8002 positive ACKs and anything else: keep waiting

    def read_each(self, reads: dict[int, int], timeout: float = 1.0) -> dict[int, tuple[Result, float]]:
        """One single-DID read to each of several modules, sent without waiting in between; {module: (result, seconds
        from the first send to its answer)}. No module has more than one request open, and an answer is taken by the
        address it came from, so a refusal (which names no DID) cannot be credited to another module. Every read is
        checked before the first is sent."""
        reqs = {tgt: b"\x22" + struct.pack(">H", did) for tgt, did in reads.items()}
        for tgt, uds in reqs.items():
            check_single_read(tgt, uds, self.allow_caution)
        if self._desync:
            self._drain()  # before the clock starts
        lanes = Lanes(self)
        t0 = time.monotonic()
        for tgt, did in reads.items():
            lanes.read_did(tgt, tgt, did, timeout)
        out: dict[int, tuple[Result, float]] = {}
        while len(out) < len(reads):
            got = lanes.next()
            assert got is not None  # something is open until every module has a result
            out[got[0]] = (got[1], time.monotonic() - t0)
            if got[1].status == "timeout":
                self._desync = True
        return out

    def request_all(self, target: int, uds: bytes, window: float = 3.0) -> dict[int, Result]:
        """Functional request (e.g. target 0x1FFF): collect every module's answer."""
        self._send_diag(target, uds)
        out: dict[int, Result] = {}
        deadline = time.monotonic() + window
        pending = 0
        while True:
            got = self._recv(deadline)
            if got is None:
                self._desync = True  # stragglers may still be on their way
                return out
            ptype, p = got
            if len(p) < 5:
                continue
            src = struct.unpack(">H", p[:2])[0]
            if ptype == 0x8003:
                out[src] = Result("nack", code=p[4])
            elif ptype == 0x8001:
                kind = self._matches(uds, p[4:])
                if kind == "pending":
                    pending += 1
                    if pending > MAX_PENDING:
                        self._desync = True
                        return out
                    deadline = max(deadline, time.monotonic() + 5.0)
                elif kind == "nrc":
                    out.setdefault(src, Result("nrc", code=p[6]))
                elif kind == "ok":
                    out[src] = Result("ok", data=p[4:])

    def read_did(self, target: int, did: int, timeout: float = 1.0) -> Result:
        return self.request(target, b"\x22" + struct.pack(">H", did), timeout)

    def read_dids(self, target: int, dids: list[int], timeout: float = 1.0) -> Result:
        """One 0x22 carrying several DIDs. The answer is a 62 + (DID + value) sequence whose boundaries need each
        value's length (split_reply); it may leave out DIDs the module refuses, and callers must not assume a split."""
        if not dids:
            raise ReadOnlyViolation("read_dids needs at least one DID")
        uds = b"\x22" + b"".join(struct.pack(">H", d) for d in dids)
        return self.request(target, uds, timeout, multi=True)

    def read_scaling(self, target: int, did: int, timeout: float = 1.0) -> Result:
        """Service 24: how the module says one DID's value is scaled (type, length, unit). One DID a request."""
        return self.request(target, b"\x24" + struct.pack(">H", did), timeout)

    def tester_present(self, target: int, timeout: float = 0.5) -> Result:
        return self.request(target, b"\x3e\x00", timeout)

    def session(self, target: int, extended: bool, timeout: float = 2.0) -> Result:
        """Ask one listed module for the extended session (10 03) or back to the default one (10 01)."""
        return self.request(target, b"\x10\x03" if extended else b"\x10\x01", timeout, session=True)


@dataclass
class _Ask:
    who: int            # the caller's own name for this request
    target: int
    uds: bytes
    timeout: float
    deadline: float = 0.0
    pending: int = 0


class Lanes:
    """Reads open to several modules at once over one connection, never more than one to the same address.

    Queue a request with read_did or tester_present, then take results from next(). An answer is taken by the address it
    came from, so a refusal (which names no DID) cannot be credited to another module. After a request that was not
    answered, only that module waits until its late answers have stopped, as DoIP._drain does for a whole connection;
    requests to the others go on. A lost connection ends the object: make a new one and ask again."""

    def __init__(self, conn: "DoIP"):
        self.conn = conn
        self._queue: list[_Ask] = []
        self._open: dict[int, _Ask] = {}
        self._late: set[int] = set()  # modules that may still answer a request nobody waits for any more
        self._quiet: dict[int, list[float]] = {}  # ...and are asked again at the earlier of: quiet for long enough, the limit
        if conn.sock is not None:  # or a second small send waits for the gateway's TCP ACK of the first (Nagle)
            conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def read_did(self, who: int, target: int, did: int, timeout: float = 1.0) -> None:
        self._ask(_Ask(who, target, b"\x22" + struct.pack(">H", did), timeout))

    def tester_present(self, who: int, target: int, timeout: float = 0.5) -> None:
        self._ask(_Ask(who, target, b"\x3e\x00", timeout))

    def _ask(self, ask: _Ask) -> None:
        check_single_read(ask.target, ask.uds, self.conn.allow_caution)  # _send_diag checks again as it is sent
        self._queue.append(ask)

    def drop(self, who: int) -> None:
        """Stop waiting for `who`'s request."""
        self._queue = [a for a in self._queue if a.who != who]
        for tgt in [t for t, a in self._open.items() if a.who == who]:
            del self._open[tgt]
            self._late.add(tgt)
        for tgt in set(self._quiet) - {a.target for a in self._queue}:
            del self._quiet[tgt]  # nobody waits for that module now: its quiet time starts again with the next request

    def _start(self) -> None:
        """Send every queued request whose module is free."""
        for ask in list(self._queue):
            tgt = ask.target
            if tgt in self._open:
                continue
            if tgt in self._late:
                now = time.monotonic()
                if now < min(self._quiet.setdefault(tgt, [now + DRAIN_QUIET_S, now + DRAIN_LIMIT_S])):
                    continue
                self._late.discard(tgt)
                del self._quiet[tgt]
            self._queue.remove(ask)
            self.conn._send_diag(tgt, ask.uds)
            ask.deadline = time.monotonic() + ask.timeout
            self._open[tgt] = ask

    def next(self, until: float | None = None) -> tuple[int, Result] | None:
        """The next result as (who, result), or None at `until` (a time.monotonic() value) or when nothing is asked."""
        while True:
            self._start()
            waits = [a.deadline for a in self._open.values()] + [min(q) for q in self._quiet.values()]
            if until is not None:
                waits.append(until)
            if not waits:
                return None
            # Always a look at the socket first: an answer that came while the caller was busy is not a timeout.
            got = self.conn._recv(max(min(waits), time.monotonic() + 0.002))
            now = time.monotonic()
            if got is None:
                for tgt, a in self._open.items():
                    if a.deadline <= now:
                        return self._end(tgt, Result("timeout"))
                if until is not None and until <= now:
                    return None
                continue
            ptype, p = got
            src = struct.unpack(">H", p[:2])[0] if len(p) >= 5 else -1
            if src in self._quiet:
                self._quiet[src][0] = now + DRAIN_QUIET_S
            ask = self._open.get(src)
            if ask is None:
                continue  # nobody is waiting for this address
            if ptype == 0x8003:
                return self._end(src, Result("nack", code=p[4]))
            if ptype != 0x8001:
                continue
            kind = DoIP._matches(ask.uds, p[4:])
            if kind == "pending":
                ask.pending += 1
                ask.deadline = now + 5.0
                if ask.pending > MAX_PENDING:
                    return self._end(src, Result("timeout", note="%d response-pending replies (limit %d)" % (ask.pending - 1, MAX_PENDING)))
            elif kind == "nrc":
                return self._end(src, Result("nrc", code=p[6]))
            elif kind == "ok":
                return self._end(src, Result("ok", data=p[4:]))

    def _end(self, target: int, r: Result) -> tuple[int, Result]:
        if r.status == "timeout":
            self._late.add(target)
        return self._open.pop(target).who, r
