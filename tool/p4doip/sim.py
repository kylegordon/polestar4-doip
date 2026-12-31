"""Fake DoIP gateway for offline tests, built from recorded reads.

Behaviour copied from what the car did on 2026-11-10:
- routing activation answers 0006 with code 0x10 from gateway 0x1001
- unknown target address -> DoIP NACK 0x03
- unknown DID -> NRC 0x31; any non-read service -> NRC 0x11 (and is recorded)
- only one tester connection at a time: a second one is dropped

Knobs (pending, stale, delay, ignore, silent, knockout, knockout_drop, drop_on, nack_dids, script, drop_after, activation_code,
nack_code, alive_check_next, stored_silent, no_dtc_reply, no_dtc_service, scaling, scaling_ignore, scaling_knockout)
let tests reproduce awkward timing a real gateway can show.

A 0x22 with several DIDs: what this car's modules do with one had not been measured when this was written
(2026-12-28), so the simulator offers each answer ISO 14229-1 allows and one it does not. By default the first DID
the module would refuse fails the whole request with that DID's NRC. A module in multi_omit leaves refused DIDs out
of its reply and answers NRC 31 only when none is left (the standard's wording). multi_limit is the most DIDs a
module takes in one request (more: NRC 13), multi_reply_limit the longest reply it sends (longer: NRC 14), and a
module in multi_silent never answers such a request; multi_nrc refuses a DID only when it is asked for with
others, multi_value gives it another value there, and a module in multi_knockout falls silent at its first such
request; multi_drop closes the connection at each one, and multi_mute makes the module ignore it and the next
few requests, then answer again; multi_delay makes its answer late. The per-DID knobs that silence a module or drop the reply
(knockout, knockout_drop, ignore) act on a DID anywhere in the request; stale, pending, delay and nack_dids go by
the first DID.

It also answers DoIP's two status requests on UDP, on the same port number as its TCP port (udp_* knobs).
"""
import socket
import struct
import threading
import time

from .client import frame, read_dids


class SimGateway:
    def __init__(self, modules: dict[str, dict[str, str]], gateway: int = 0x1001):
        # modules: {"1601": {"E37B": "03", ...}}
        self.modules = {int(t, 16): {int(d, 16): bytes.fromhex(v) for d, v in dids.items()}
                        for t, dids in modules.items()}
        self.gateway = gateway
        self.pending: set[tuple[int, int]] = set()   # answer 7F 22 78 first
        self.pending_count: dict[tuple[int, int], int] = {}  # ... this many times (default 1)
        self.nrc_script: dict[tuple[int, int], list[int]] = {}  # negative responses served in order
        self.supported: dict[int, list[bytes]] = {}  # 19 0A: 4-byte DTC records per module (default NRC 12)
        self.stored: dict[int, list[bytes]] = {}  # 19 02: 4-byte DTC records per module (default: one, D12345 status 08)
        self.freeze: dict[tuple[int, int], bytes] = {}  # (module, DTC) -> 19 04 extra bytes
        self.extended_data: dict[tuple[int, int], dict[int, bytes]] = {}  # (module, DTC) -> 19 06 record number -> its bytes
        self.stored_silent: set[int] = set()         # modules that never answer 19 02
        self.no_dtc_service: set[int] = set()        # modules that answer every 19 request "service not supported"
        self.scaling: dict[tuple[int, int], bytes] = {}  # (module, DID) -> its 24 answer after the DID; a module with none: NRC 11
        self.scaling_ignore: set[tuple[int, int]] = set()    # a 24 request for this DID is never answered
        self.scaling_knockout: set[tuple[int, int]] = set()  # a 24 request for this DID silences its module
        self.udp_seen: list[tuple[int, bytes]] = []  # every UDP message received: (payload type, payload)
        self.udp_power: int | None = 0x01            # power mode answered to 4003 (None: no answer)
        self.udp_entity: bytes | None = b"\x00\x01\x01"  # answered to 4001: node type, sockets allowed, sockets open
        self.udp_nack: int | None = None             # answer every UDP message with this header NACK code instead
        self.udp_announce_first = False              # send a vehicle announcement (0004) before the answer
        self.no_dtc_reply: set[tuple[int, int]] = set()  # (module, DTC): a 19 04 or 19 06 about it is never answered
        self.stale: set[tuple[int, int]] = set()     # send an unrelated positive reply first
        self.delay: dict[tuple[int, int], float] = {}  # final answer arrives this many seconds late
        self.ignore: set[tuple[int, int]] = set()    # DIDs a live module never answers
        self.silent: set[int] = set()                # modules that never answer
        self.knockout: set[tuple[int, int]] = set()  # reading this DID silences its module (like 1301:EE13)
        self.knockout_drop: set[tuple[int, int]] = set()  # ...and also closes the tester's connection
        self.nack_dids: set[tuple[int, int]] = set()  # the gateway NACKs a read of this DID
        self.script: dict[tuple[int, int], list[str]] = {}  # values served in order; the last one repeats
        self.multi_omit: set[int] = set()            # modules that leave refused DIDs out of a multi-DID reply
        self.multi_limit: dict[int, int] = {}        # module -> most DIDs in one request (more: NRC 13)
        self.multi_reply_limit: dict[int, int] = {}  # module -> longest reply in bytes, the 62 included (longer: NRC 14)
        self.multi_silent: set[int] = set()          # modules that never answer a multi-DID request
        self.multi_nrc: dict[tuple[int, int], int] = {}  # a DID refused with this NRC only in a request with others
        self.multi_value: dict[tuple[int, int], str] = {}  # a DID's value (hex) in a request with others only
        self.multi_knockout: set[int] = set()        # modules that fall silent at their first multi-DID request
        self.multi_delay: dict[tuple[int, int], float] = {}  # (module, first DID): a multi-DID answer comes this late
        self.multi_drop: set[int] = set()            # a multi-DID request to these modules closes the tester's connection
        self.multi_mute: dict[int, int] = {}         # module -> requests it ignores after (and with) each multi-DID request
        self._muted: dict[int, int] = {}
        self.seen: list[tuple[int, bytes]] = []      # every UDS request received
        self.session: dict[int, int] = {}            # module -> active diagnostic session (default 1)
        self.extended: dict[int, dict[int, bytes]] = {}  # DIDs a module answers only in session 03
        self.session_nrc: dict[int, int] = {}        # module refuses 10 03 with this NRC
        self.session_slow: dict[int, float] = {}     # module accepts 10 03 and 10 01 at once but changes session this many
        self._changing: dict[int, list[tuple[float, int]]] = {}  # seconds later
        self.drop_on: set[bytes] = set()             # requests that close the tester's connection instead of being answered
        self.session_drops: dict[int, int] = {}      # module falls back to session 01 after this many more reads, once
        self.frames: list[int] = []                  # every DoIP payload type received
        self.alive_check_next = False
        self.drop_after: int | None = None           # close the connection after this many more requests
        self.activation_code = 0x10
        self.nack_code = 0x03
        self.nack_source: int | None = None          # report NACKs as coming from this address instead
        self._busy = threading.Lock()
        self._srv = socket.socket()
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(4)
        self.port = self._srv.getsockname()[1]
        self._stop = False
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()
        self._udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp.bind(("127.0.0.1", self.port))     # the car's gateway uses one number, 13400, for both
        self._udp_thread = threading.Thread(target=self._serve_udp, daemon=True)
        self._udp_thread.start()

    def set(self, target: int, did: int, value: str) -> None:
        self.modules[target][did] = bytes.fromhex(value)

    def close(self) -> None:
        self._stop = True
        for sock in (self._srv, self._udp):
            try:
                sock.shutdown(socket.SHUT_RDWR)  # wakes the thread waiting on it; close() alone leaves it there for good
            except OSError:  # an unconnected UDP socket says so, and wakes all the same
                pass
        for t in (self._thread, self._udp_thread):  # the full suite starts over a thousand simulators in one process
            t.join(2)
        for sock in (self._srv, self._udp):
            sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------------
    def _accept(self):
        while not self._stop:
            try:
                conn, _ = self._srv.accept()
            except OSError:
                return
            if not self._busy.acquire(blocking=False):
                conn.close()  # one tester at a time
                continue
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve_udp(self):
        while not self._stop:
            try:
                data, peer = self._udp.recvfrom(4096)
            except OSError:
                return
            if len(data) < 8:
                continue
            ptype, ln = struct.unpack(">HI", data[2:8])
            self.udp_seen.append((ptype, data[8:8 + ln]))
            out = []
            if self.udp_announce_first:  # 17 characters where the VIN would be, then the rest of an announcement
                out.append(frame(0x0004, b"SIMVIN00000000000" + struct.pack(">H", self.gateway) + b"\x00" * 14))
            if self.udp_nack is not None:
                out.append(frame(0x0000, bytes([self.udp_nack])))
            elif ptype == 0x4003 and self.udp_power is not None:
                out.append(frame(0x4004, bytes([self.udp_power])))
            elif ptype == 0x4001 and self.udp_entity is not None:
                out.append(frame(0x4002, self.udp_entity))
            for o in out:
                try:
                    self._udp.sendto(o, peer)
                except OSError:
                    return

    def _serve(self, conn):
        buf = b""
        lock = threading.Lock()

        def send(data):
            try:
                with lock:
                    conn.sendall(data)
            except OSError:
                pass

        try:
            while True:
                while len(buf) < 8 or len(buf) < 8 + struct.unpack(">I", buf[4:8])[0]:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    buf += chunk
                ptype, ln = struct.unpack(">HI", buf[2:8])
                payload, buf = buf[8:8 + ln], buf[8 + ln:]
                self.frames.append(ptype)
                if ptype == 0x8001 and payload[4:5] == b"\x22" and len(payload) >= 7:
                    tgt = struct.unpack(">H", payload[2:4])[0]
                    if any((tgt, did) in self.knockout_drop for did in read_dids(payload[4:])):
                        self.seen.append((tgt, payload[4:]))
                        self.silent.add(tgt)
                        return
                    if len(read_dids(payload[4:])) > 1 and tgt in self.multi_drop:
                        self.seen.append((tgt, payload[4:]))
                        return
                if ptype == 0x8001 and payload[4:] in self.drop_on:
                    self.seen.append((struct.unpack(">H", payload[2:4])[0], payload[4:]))
                    return
                if ptype == 0x8001 and self.drop_after is not None:
                    if self.drop_after == 0:
                        self.drop_after = None
                        return
                    self.drop_after -= 1
                for wait, out in self._handle(ptype, payload):
                    if wait:
                        threading.Timer(wait, send, args=(out,)).start()
                    else:
                        send(out)
        except OSError:
            pass
        finally:
            self._busy.release()  # before the close: a tester that sees it may connect again at once
            conn.close()

    def _handle(self, ptype, p):
        if ptype == 0x0005:
            tester = p[:2]
            return [(0, frame(0x0006, tester + struct.pack(">HB", self.gateway, self.activation_code) + b"\x00" * 4))]
        if ptype != 0x8001:
            return []
        tester, target = struct.unpack(">HH", p[:4])
        uds = p[4:]
        self.seen.append((target, uds))
        out = []
        if self.alive_check_next:
            self.alive_check_next = False
            out.append((0, frame(0x0007, b"")))
        if target == 0x1FFF:
            out.append((0, frame(0x8002, struct.pack(">HHB", target, tester, 0))))
            for addr in sorted(self.modules):
                if addr not in self.silent:
                    r = self._uds(addr, uds)
                    if r[:1] != b"\x7f":  # functional: negative answers are suppressed
                        out.append((0, frame(0x8001, struct.pack(">HH", addr, tester) + r)))
            return out
        if target not in self.modules:
            src = target if self.nack_source is None else self.nack_source
            return out + [(0, frame(0x8003, struct.pack(">HHB", src, tester, self.nack_code)))]
        out.append((0, frame(0x8002, struct.pack(">HHB", target, tester, 0))))
        if target in self.silent:
            return out
        while self._changing.get(target) and time.monotonic() >= self._changing[target][0][0]:
            self.session[target] = self._changing[target].pop(0)[1]
        key = (target, struct.unpack(">H", uds[1:3])[0]) if uds[:1] == b"\x22" and len(uds) >= 3 else None
        keys = {(target, did) for did in read_dids(uds)}  # every DID of a read; one for an ordinary read
        if key in self.nack_dids:
            return out[:-1] + [(0, frame(0x8003, struct.pack(">HHB", target, tester, self.nack_code)))]
        if keys & self.knockout:
            self.silent.add(target)
            return out
        if len(keys) > 1 and target in self.multi_knockout:
            self.silent.add(target)
            return out
        if len(keys) > 1 and target in self.multi_mute:
            self._muted[target] = self.multi_mute[target]
            return out
        if self._muted.get(target):
            self._muted[target] -= 1
            return out
        if keys & self.ignore or (len(keys) > 1 and target in self.multi_silent):
            return out
        if uds[:1] == b"\x24" and len(uds) == 3:
            skey = (target, struct.unpack(">H", uds[1:3])[0])
            if skey in self.scaling_knockout:
                self.silent.add(target)
                return out
            if skey in self.scaling_ignore:
                return out
        if uds[:1] == b"\x19" and (target, int.from_bytes(uds[2:5], "big")) in self.no_dtc_reply:
            return out
        if uds[:2] == b"\x19\x02" and target in self.stored_silent:
            return out
        if key in self.stale:
            out.append((0, frame(0x8001, struct.pack(">HH", target, tester) + b"\x62\xff\xff\xaa")))
        if key in self.pending:
            for _ in range(self.pending_count.get(key, 1)):
                out.append((0, frame(0x8001, struct.pack(">HH", target, tester) + b"\x7f\x22\x78")))
        late = self.multi_delay.get(key, 0) if len(keys) > 1 else self.delay.get(key, 0)
        out.append((late, frame(0x8001, struct.pack(">HH", target, tester) + self._uds(target, uds))))
        return out

    def _did(self, addr: int, did: int, peek: bool = False) -> bytes | int:
        """One DID's value as the module gives it now, or the NRC it refuses with. `peek`: without using up a
        scripted value or refusal, or counting towards a session drop."""
        if did == 0xF186 and did in self.modules[addr]:  # active session, only on modules given the DID
            return bytes([self.session.get(addr, 1)])
        if addr in self.session_drops and not peek:
            self.session_drops[addr] -= 1
            if self.session_drops[addr] <= 0:
                del self.session_drops[addr]
                self.session[addr] = 1
        nrcs = self.nrc_script.get((addr, did))
        if nrcs:
            code = nrcs[0] if peek else nrcs.pop(0)
            if not nrcs:
                del self.nrc_script[(addr, did)]
            return code
        val = self.modules[addr].get(did)
        if val is None and self.session.get(addr, 1) == 3:
            val = self.extended.get(addr, {}).get(did)
        seq = self.script.get((addr, did))
        if seq:
            val = bytes.fromhex(seq[0] if peek or len(seq) == 1 else seq.pop(0))
        return val if val is not None else 0x31

    def _uds(self, addr, uds):
        sid = uds[0]
        if sid == 0x3E:
            return b"\x7e\x00"
        if sid == 0x22 and len(uds) > 3:
            dids = read_dids(uds)
            if len(dids) > self.multi_limit.get(addr, len(dids)):
                return b"\x7f\x22\x13"
            # Looked at first without using anything up: a request that is refused reads no value, so a scripted
            # value must still be there for the single read that follows. A scripted refusal is never used up
            # here, whether it fails the request or is left out of the reply: only a single read uses it.
            now = {did: self.multi_nrc.get((addr, did)) or self._did(addr, did, peek=True) for did in dids}
            refused = [did for did in dids if isinstance(now[did], int)]
            if refused and addr not in self.multi_omit:
                return b"\x7f\x22" + bytes([now[refused[0]]])
            sent = [did for did in dids if did not in refused]
            if not sent:
                return b"\x7f\x22\x31"  # nothing left to answer with
            for did in sent:
                if (addr, did) in self.multi_value:
                    now[did] = bytes.fromhex(self.multi_value[(addr, did)])
            if 1 + sum(2 + len(now[did]) for did in sent) > self.multi_reply_limit.get(addr, 1 << 30):
                return b"\x7f\x22\x14"
            for did in sent:
                if (addr, did) not in self.multi_value:
                    self._did(addr, did)  # the scripted value that was peeked at is now used up
            return b"\x62" + b"".join(struct.pack(">H", did) + now[did] for did in sent)
        if sid == 0x10:
            if uds not in (b"\x10\x01", b"\x10\x03"):
                return b"\x7f\x10\x12"
            if uds[1] == 3 and addr in self.session_nrc:
                return b"\x7f\x10" + bytes([self.session_nrc[addr]])
            if addr in self.session_slow:
                self._changing.setdefault(addr, []).append((time.monotonic() + self.session_slow[addr], uds[1]))
            else:
                self.session[addr] = uds[1]
            return b"\x50" + uds[1:2] + b"\x00\x32\x01\xf4"
        if sid == 0x22 and len(uds) >= 3:
            val = self._did(addr, struct.unpack(">H", uds[1:3])[0])
            return b"\x7f\x22" + bytes([val]) if isinstance(val, int) else b"\x62" + uds[1:3] + val
        if sid == 0x24 and len(uds) == 3 and any(m == addr for m, _ in self.scaling):
            val = self.scaling.get((addr, struct.unpack(">H", uds[1:3])[0]))
            return b"\x64" + uds[1:3] + val if val is not None else b"\x7f\x24\x31"
        if sid == 0x19 and addr in self.no_dtc_service:
            return b"\x7f\x19\x11"
        if sid == 0x19 and uds[1:2] == b"\x02":
            return b"\x59\x02\xff" + b"".join(self.stored.get(addr, [bytes.fromhex("d1234508")]))
        if sid == 0x19 and uds[1:2] == b"\x0a":
            recs = self.supported.get(addr)
            if recs is not None:
                return b"\x59\x0a\xff" + b"".join(recs)
            return b"\x7f\x19\x12"
        if sid == 0x19 and uds[1:2] == b"\x04" and len(uds) >= 5:
            dtc = int.from_bytes(uds[2:5], "big")
            extra = self.freeze.get((addr, dtc))
            if extra is not None:
                return b"\x59\x04" + uds[2:5] + b"\x08\x01\x01" + extra
            return b"\x7f\x19\x31"
        if sid == 0x19 and uds[1:2] == b"\x06":
            if len(uds) != 6:
                return b"\x7f\x19\x13"
            recs = self.extended_data.get((addr, int.from_bytes(uds[2:5], "big")), {})
            recs = recs if uds[5] == 0xFF else {n: v for n, v in recs.items() if n == uds[5]}
            if recs:
                return b"\x59\x06" + uds[2:5] + b"\x08" + b"".join(bytes([n]) + v for n, v in sorted(recs.items()))
            return b"\x7f\x19\x31"
        if sid == 0x19:
            return b"\x7f\x19\x12"
        return bytes([0x7F, sid, 0x11])
