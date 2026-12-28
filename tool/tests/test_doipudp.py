"""DoIP status requests over UDP (doipudp.py, ./p4 powermode): what may be sent, to whom, and what is kept of the answers."""
import json

import pytest

from p4doip import doipudp
from p4doip.doipudp import ENTITY_STATUS, POWER_MODE, UdpRefused, ask, check_udp, one_host


def test_allowed_messages_are_exactly_the_two_status_requests():
    assert set(doipudp.ALLOWED_UDP) == {0x4001, 0x4003}


@pytest.mark.parametrize("ptype", [0x0001, 0x0002, 0x0003, 0x0004, 0x0005, 0x0007, 0x0008, 0x4002, 0x4004, 0x8001, 0x8002, 0x8003, 0x0000, 0xFFFF])
def test_every_other_message_is_refused_before_anything_is_sent(sim, ptype):
    """0001 to 0003 ask for the vehicle announcement, which holds the VIN; 8001 is a diagnostic message, which belongs to client.py."""
    with pytest.raises(UdpRefused):
        ask("127.0.0.1", ptype, sim.port, timeout=0.2)
    assert sim.udp_seen == []


def test_a_status_request_carries_no_payload():
    check_udp(POWER_MODE)
    with pytest.raises(UdpRefused, match="no payload"):
        check_udp(POWER_MODE, b"\x00")


@pytest.mark.parametrize("host", ["255.255.255.255", "169.254.255.255", "192.168.1.255", "224.0.0.1", "239.255.255.250", "0.0.0.0"])
def test_broadcast_and_multicast_addresses_are_refused(sim, host):
    with pytest.raises(UdpRefused, match="broadcast or multicast"):
        ask(host, POWER_MODE, sim.port, timeout=0.2)
    assert sim.udp_seen == []


def test_an_unresolvable_host_is_refused():
    with pytest.raises(UdpRefused):
        one_host("not a host name")


def test_ipv6_is_not_tried():
    with pytest.raises(UdpRefused):
        one_host("ff02::1")


def test_power_mode_and_entity_status(sim):
    r = ask("127.0.0.1", POWER_MODE, sim.port)
    assert (r.status, r.data.hex(), doipudp.power_mode_text(r.data)) == ("ok", "01", "ready")
    r = ask("127.0.0.1", ENTITY_STATUS, sim.port)
    assert (r.status, doipudp.entity_status_text(r.data)) == ("ok", "gateway, 1 of 1 diagnostic connections open")
    sim.udp_entity = bytes.fromhex("00080200001000")
    assert doipudp.entity_status_text(ask("127.0.0.1", ENTITY_STATUS, sim.port).data) == \
        "gateway, 2 of 8 diagnostic connections open, largest request 4096 bytes"
    assert sim.udp_seen == [(0x4003, b""), (0x4001, b""), (0x4001, b"")]


@pytest.mark.parametrize("value, text", [(0, "not ready"), (1, "ready"), (2, "not supported"), (9, "unlisted value 09")])
def test_power_mode_values(sim, value, text):
    sim.udp_power = value
    assert doipudp.power_mode_text(ask("127.0.0.1", POWER_MODE, sim.port).data) == text


def test_odd_lengths_are_said_not_guessed():
    assert doipudp.power_mode_text(b"\x01\x00") == "2 bytes, expected 1"
    assert doipudp.entity_status_text(b"\x00\x01") == "2 bytes, expected 3 or 7"


def test_no_answer_is_a_timeout(sim):
    sim.udp_power = None
    r = ask("127.0.0.1", POWER_MODE, sim.port, timeout=0.2)
    assert (r.status, r.text()) == ("timeout", "no response")


def test_nothing_listening_is_an_error_not_a_crash(sim):
    port = sim.port
    sim.close()
    assert ask("127.0.0.1", POWER_MODE, port, timeout=0.3).status in ("error", "timeout")


def test_a_header_nack_is_reported(sim):
    sim.udp_nack = 0x01
    r = ask("127.0.0.1", POWER_MODE, sim.port)
    assert (r.status, r.code, r.text()) == ("nack", 0x01, "NACK 01 (unknown payload type)")


def test_a_vehicle_announcement_is_dropped_unread(sim):
    """It holds the VIN. If one arrives it is not the answer, and nothing of it but its type is kept."""
    sim.udp_announce_first = True
    r = ask("127.0.0.1", POWER_MODE, sim.port)
    assert (r.status, r.data.hex()) == ("ok", "01")
    sim.udp_power = None
    r = ask("127.0.0.1", POWER_MODE, sim.port, timeout=0.3)
    assert r.status == "timeout" and r.note == "a message of type 0004, not kept"
    assert "SIMVIN" not in repr(r)


def test_powermode_command_asks_both_and_saves_them(p4, sim, root):
    sim.udp_announce_first = True
    out = p4("powermode")
    assert out.splitlines() == ["power mode: ready (01)", "entity status: gateway, 1 of 1 diagnostic connections open (000101)"]
    assert sim.udp_seen == [(0x4003, b""), (0x4001, b"")]
    assert sim.seen == [] and sim.frames == [], "no diagnostic connection is made"
    files = list(root.glob("runs/*/powermode.jsonl"))
    assert len(files) == 1
    text = files[0].read_text()
    recs = [json.loads(line) for line in text.splitlines()]
    assert [(r["kind"], r["status"], r["data"]) for r in recs] == [("power", "ok", "01"), ("entity", "ok", "000101")]
    assert "SIMVIN" not in text and "SIMVIN" not in out


def test_powermode_only_one_request(p4, sim):
    assert p4("powermode", "--only", "power").splitlines() == ["power mode: ready (01)"]
    assert sim.udp_seen == [(0x4003, b"")]
    rec = json.loads(p4("powermode", "--only", "entity", "--json"))
    assert [(r["kind"], r["text"]) for r in rec] == [("entity", "gateway, 1 of 1 diagnostic connections open")]


def test_powermode_exits_1_when_nothing_answers(p4, sim, root, capsys):
    sim.udp_power = sim.udp_entity = None
    with pytest.raises(SystemExit) as e:
        p4("powermode", "--timeout", "0.2")
    assert e.value.code == 1
    assert capsys.readouterr().out.splitlines() == ["power mode: no response", "entity status: no response"]
    recs = [json.loads(line) for line in next(root.glob("runs/*/powermode.jsonl")).read_text().splitlines()]
    assert [r["status"] for r in recs] == ["timeout", "timeout"]


def test_powermode_refuses_a_broadcast_host(sim, root, capsys):
    from p4doip.cli import main
    with pytest.raises(SystemExit, match="broadcast or multicast"):
        main(["--host", "255.255.255.255", "--port", str(sim.port), "powermode"])
    assert sim.udp_seen == []


@pytest.mark.parametrize("answers, why", [
    (["192.168.7.255"], "broadcast"),
    (["192.168.7.10", "192.168.7.11"], "more than one address"),
    (["224.0.0.1"], "multicast"),
])
def test_a_name_that_resolves_to_a_broadcast_or_several_addresses_is_refused(sim, monkeypatch, answers, why):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_DGRAM, 17, "", (x, 0)) for x in answers])
    with pytest.raises(UdpRefused):
        one_host("gateway.example")
    with pytest.raises(UdpRefused):
        ask("gateway.example", POWER_MODE, sim.port, 0.2)
    assert sim.udp_seen == []


def test_an_answer_of_the_wrong_size_is_an_error_and_not_an_answer(p4, sim, root, capsys):
    sim.udp_entity = b"\x00\x01"  # two bytes where three or seven belong
    r = ask("127.0.0.1", ENTITY_STATUS, sim.port, 0.5)
    assert r.status == "error" and r.data == b"" and "a 4002 answer of 2 bytes, expected 3 or 7" in r.note
    with pytest.raises(SystemExit) as e:  # one of the two not answered: not a clean run
        p4("powermode", "--timeout", "0.3")
    assert e.value.code == 1
    out = capsys.readouterr().out.splitlines()
    assert out == ["power mode: ready (01)", "entity status: failed (a 4002 answer of 2 bytes, expected 3 or 7)"]
    recs = [json.loads(line) for line in next(root.glob("runs/*/powermode.jsonl")).read_text().splitlines()]
    assert [(r["kind"], r["status"], "data" in r) for r in recs] == [("power", "ok", True), ("entity", "error", False)]


def test_a_header_nack_of_the_wrong_size_is_not_taken_as_one(sim, monkeypatch):
    import socket
    import struct
    real = socket.socket.recv

    def recv(self, n):  # a 0000 message with three payload bytes where a NACK has one
        real(self, n)
        return bytes([0x02, 0xFD]) + struct.pack(">HI", 0x0000, 3) + b"\x01\x02\x03"
    monkeypatch.setattr(socket.socket, "recv", recv)
    r = ask("127.0.0.1", POWER_MODE, sim.port, 0.3)
    assert r.status == "timeout" and r.code is None and "0000" in r.note and "010203" not in r.note
