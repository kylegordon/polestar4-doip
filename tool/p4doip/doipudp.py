"""DoIP status requests over UDP: is the gateway there, and is it ready for diagnostics, without a diagnostic connection.

Apart from the diagnostic path (client.py): these are DoIP's own messages (ISO 13400-2), not UDS, and they never reach
a module. This file has its own list of what may be sent, and there is no way round it:

- only the two requests in ALLOWED_UDP, each with an empty payload;
- only to one address: a broadcast or multicast address is refused, and the socket is never given the right to
  broadcast, because every DoIP entity on the network would answer;
- an answer counts only if it comes from the address asked.

The vehicle identification requests of the same family (0001 to 0003) are left out on purpose: their answer, the
vehicle announcement (0004), holds the VIN. An announcement that arrives anyway is dropped unread, and of any other
message nothing is kept but its type.
"""
import ipaddress
import socket
import struct
import time
from dataclasses import dataclass

from .client import PORT, frame

ENTITY_STATUS, POWER_MODE = 0x4001, 0x4003
# request type -> (what it asks, the type of its answer)
ALLOWED_UDP = {ENTITY_STATUS: ("entity status", 0x4002), POWER_MODE: ("power mode", 0x4004)}
HEADER_NACK = 0x0000
POWER_MODES = {0x00: "not ready", 0x01: "ready", 0x02: "not supported"}
NODE_TYPES = {0x00: "gateway", 0x01: "node"}
NACK_CODES = {0x00: "incorrect pattern format", 0x01: "unknown payload type", 0x02: "message too large",
              0x03: "out of memory", 0x04: "invalid payload length"}


class UdpRefused(Exception):
    """Raised before anything is sent if a UDP message is not one of the two allowed, or its address is not one host."""


@dataclass
class UdpResult:
    status: str        # ok | nack | timeout | error
    data: bytes = b""  # the answer's payload (status ok)
    code: int | None = None  # the header NACK code (status nack)
    note: str = ""     # why, for error; what else arrived, for timeout

    def text(self) -> str:
        if self.status == "ok":
            return "OK " + self.data.hex()
        if self.status == "nack":
            return "NACK %02X (%s)" % (self.code or 0, NACK_CODES.get(self.code or 0, "unlisted"))
        if self.status == "error":
            return "failed (%s)" % self.note
        return "no response" + (" (%s)" % self.note if self.note else "")


REPLY_SIZES = {0x4002: (3, 7), 0x4004: (1,)}  # payload bytes of each answer (ISO 13400-2)


def check_udp(ptype: int, payload: bytes = b"") -> None:
    """The whole rule for what may be sent over UDP."""
    if ptype not in ALLOWED_UDP:
        raise UdpRefused("DoIP message type %04X is not one of the status requests; refusing to send" % ptype)
    if payload:
        raise UdpRefused("a DoIP status request carries no payload; refusing to send %s" % payload.hex())


def one_host(host: str) -> str:
    """The single IPv4 address `host` stands for. Refused: a broadcast, multicast or unspecified address, which
    would ask every DoIP entity on the network at once."""
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_DGRAM)
    except OSError as e:
        raise UdpRefused("cannot resolve %s: %s" % (host, e)) from e
    addrs = sorted({str(i[4][0]) for i in infos})
    if len(addrs) != 1:
        raise UdpRefused("%s stands for %d addresses; name one" % (host, len(addrs)))
    ip = ipaddress.IPv4Address(addrs[0])
    if ip.is_multicast or ip.is_unspecified or ip == ipaddress.IPv4Address("255.255.255.255") or ip.packed[3] == 0xFF:
        raise UdpRefused("refusing %s: a broadcast or multicast address reaches every DoIP entity at once" % ip)
    return str(ip)


def ask(host: str, ptype: int, port: int = PORT, timeout: float = 1.0) -> UdpResult:
    """Send one status request to one host and wait for its answer."""
    check_udp(ptype)
    addr = one_host(host)
    want = ALLOWED_UDP[ptype][1]
    other: list[str] = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:  # no SO_BROADCAST: the system refuses a broadcast too
        try:
            s.connect((addr, port))  # only datagrams from this address and port are delivered
            s.send(frame(ptype, b""))
        except OSError as e:
            return UdpResult("error", note="not sent: %s" % e)
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return UdpResult("timeout", note="; ".join(other))
            s.settimeout(left)
            try:
                data = s.recv(4096)
            except socket.timeout:
                return UdpResult("timeout", note="; ".join(other))
            except OSError as e:  # e.g. port unreachable: nothing listens there
                return UdpResult("error", note=str(e))
            if len(data) < 8 or data[0] ^ data[1] != 0xFF:
                other.append("%d bytes that are not DoIP" % len(data))
                continue
            got, ln = struct.unpack(">HI", data[2:8])
            body = data[8:8 + ln]
            if got == HEADER_NACK and ln == 1 and len(data) == 9:  # a NACK is one code byte, nothing else
                return UdpResult("nack", code=body[0])
            if got == want:
                # An answer of the wrong size is not an answer: said as an error, and its bytes are not kept.
                if len(data) != 8 + ln:
                    return UdpResult("error", note="a %04X answer of %d bytes whose header says %d" % (got, len(data) - 8, ln))
                if ln not in REPLY_SIZES[want]:
                    return UdpResult("error", note="a %04X answer of %d bytes, expected %s"
                                     % (got, ln, " or ".join(str(n) for n in REPLY_SIZES[want])))
                return UdpResult("ok", data=body)
            other.append("a message of type %04X, not kept" % got)  # never its payload: 0004 holds the VIN


def power_mode_text(data: bytes) -> str:
    if len(data) != 1:
        return "%d bytes, expected 1" % len(data)
    return POWER_MODES.get(data[0], "unlisted value %02X" % data[0])


def entity_status_text(data: bytes) -> str:
    """Node type, sockets allowed and open, and the largest request if the entity says it."""
    if len(data) not in (3, 7):
        return "%d bytes, expected 3 or 7" % len(data)
    out = "%s, %d of %d diagnostic connections open" % (NODE_TYPES.get(data[0], "node type %02X" % data[0]), data[2], data[1])
    if len(data) == 7:
        out += ", largest request %d bytes" % struct.unpack(">I", data[3:7])[0]
    return out
