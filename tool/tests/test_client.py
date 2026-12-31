import time

import pytest

from p4doip import client
from p4doip.client import ConnectionLost, DoIP, ReadOnlyViolation, check_read_only
from p4doip.sim import SimGateway


@pytest.fixture
def c(sim):
    with DoIP("127.0.0.1", sim.port) as conn:
        yield conn


def test_activation_reports_gateway(c):
    assert c.gateway == 0x1001


def test_read_ok(c):
    r = c.read_did(0x1601, 0xE37B)
    assert (r.status, r.payload.hex()) == ("ok", "03")
    assert r.text() == "OK 03"


def test_unknown_did_is_nrc_31(c):
    r = c.read_did(0x1601, 0x1234)
    assert (r.status, r.code) == ("nrc", 0x31)


def test_unknown_address_is_nack_03(c):
    r = c.read_did(0x16A1, 0x2B24)
    assert (r.status, r.code) == ("nack", 0x03)


def test_nack_about_another_address_is_not_ours(sim, c):
    sim.nack_source = 0x1999
    assert c.read_did(0x16A1, 0x2B24, timeout=0.2).status == "timeout"


def test_silent_module_times_out(sim, c):
    sim.silent.add(0x1601)
    assert c.read_did(0x1601, 0xE37B, timeout=0.2).status == "timeout"


def test_response_pending_extends_the_deadline(sim, c):
    sim.pending.add((0x1601, 0xE37B))
    sim.delay[(0x1601, 0xE37B)] = 0.4  # the real answer comes after the 0.2 s timeout
    assert c.read_did(0x1601, 0xE37B, timeout=0.2).payload.hex() == "03"


def test_stale_positive_reply_for_another_did_is_skipped(sim, c):
    sim.stale.add((0x1601, 0xE37B))
    assert c.read_did(0x1601, 0xE37B).payload.hex() == "03"


def test_late_negative_reply_is_not_blamed_on_the_next_did(sim, c):
    sim.delay[(0x1601, 0x1234)] = 0.3  # its NRC 31 arrives after we gave up
    assert c.read_did(0x1601, 0x1234, timeout=0.1).status == "timeout"
    r = c.read_did(0x1601, 0xE37B)     # without resync this would be recorded as NRC 31
    assert (r.status, r.payload.hex()) == ("ok", "03")


def test_late_dtc_reply_is_not_taken_for_another_sub_function(c):
    assert DoIP._matches(bytes.fromhex("190a"), bytes.fromhex("5902ff")) is None
    assert DoIP._matches(bytes.fromhex("1902ff"), bytes.fromhex("5902ff")) == "ok"


def test_alive_check_is_answered(sim, c):
    sim.alive_check_next = True
    assert c.read_did(0x1601, 0xE37B).payload.hex() == "03"
    c.read_did(0x1601, 0xE37B)  # gives the simulator time to have received the reply
    assert 0x0008 in sim.frames


def test_functional_read_collects_every_module(c):
    got = c.request_all(0x1FFF, bytes.fromhex("22dd0a"), window=0.5)
    assert sorted(got) == [0x1001, 0x1316, 0x1A01]
    assert all(r.payload.hex() == "0d" for r in got.values())


def test_tester_present(c):
    assert c.tester_present(0x1316).status == "ok"
    assert c.tester_present(0x1999).status == "nack"


# -- read-only guarantee ----------------------------------------------------
def test_allowed_services_are_exactly_the_four_reads():
    assert set(client.ALLOWED_SIDS) == {0x22, 0x24, 0x19, 0x3E}


@pytest.mark.parametrize("sid", range(256))
def test_every_other_service_is_refused(sid):
    uds = bytes([sid, 0x00, 0x00])
    if sid in (0x22, 0x24, 0x19, 0x3E):
        check_read_only(uds)
    else:
        with pytest.raises(ReadOnlyViolation):
            check_read_only(uds)


@pytest.mark.parametrize("uds", [
    "1003",        # session control
    "1101",        # ECU reset
    "14ffffff",    # clear DTCs
    "2705",        # security access seed
    "2706aabbcc",  # security access key
    "2e2b2400",    # write DID
    "2f2b240301",  # IO control
    "31013000",    # routine control
    "3101302d",
    "2800",        # communication control
    "8502",        # control DTC setting
    "",            # nothing
    "22",          # malformed read
    "22e3",
    "22e37b2b1a",  # multi-DID read: not handled, so not sent
    "24",          # malformed scaling read
    "24e3",
    "24e37b2b1a",  # scaling of two DIDs: never, the hazard check and the reply match are per DID
    "24e37b00",
    "19",          # DTC read without sub-function
])
def test_refused_requests_never_reach_the_gateway(sim, c, uds):
    with pytest.raises(ReadOnlyViolation):
        c.request(0x1601, bytes.fromhex(uds))
    with pytest.raises(ReadOnlyViolation):
        c.request_all(0x1FFF, bytes.fromhex(uds), window=0.1)
    assert sim.seen == []


def test_reads_are_allowed():
    for uds in ("22e37b", "24e37b", "1902ff", "190a", "3e00"):
        check_read_only(bytes.fromhex(uds))


def test_a_scaling_read_never_carries_several_dids_even_where_a_read_may():
    with pytest.raises(ReadOnlyViolation, match="exactly one DID"):
        check_read_only(bytes.fromhex("24e37b2b1a"), allow_multi=True)


def test_scaling_read_answers_and_refusals(sim, c):
    assert (c.read_scaling(0x1601, 0xE37B).status, c.read_scaling(0x1601, 0xE37B).code) == ("nrc", 0x11)  # no service 24 here
    sim.scaling[(0x1601, 0xE37B)] = bytes.fromhex("01a130")
    r = c.read_scaling(0x1601, 0xE37B)
    assert (r.status, r.data.hex(), r.payload.hex()) == ("ok", "64e37b01a130", "01a130")
    assert (c.read_scaling(0x1601, 0x2B15).status, c.read_scaling(0x1601, 0x2B15).code) == ("nrc", 0x31)
    assert [u.hex() for _, u in sim.seen] == ["24e37b"] * 3 + ["242b15"] * 2


def test_scaling_reply_about_another_did_is_not_ours():
    assert DoIP._matches(bytes.fromhex("24e37b"), bytes.fromhex("64e37b01")) == "ok"
    assert DoIP._matches(bytes.fromhex("24e37b"), bytes.fromhex("642b1501")) is None
    assert DoIP._matches(bytes.fromhex("24e37b"), bytes.fromhex("62e37b03")) is None  # the value, from a read still on its way
    assert DoIP._matches(bytes.fromhex("24e37b"), bytes.fromhex("7f2431")) == "nrc"
    assert DoIP._matches(bytes.fromhex("22e37b"), bytes.fromhex("64e37b01")) is None


@pytest.mark.parametrize("target", [0x1301, 0x1FFF, 0xE400])
@pytest.mark.parametrize("did", ["ee13", "ee14"])
def test_a_blocked_did_is_blocked_for_scaling_too(sim, c, target, did):
    uds = bytes.fromhex("24" + did)
    assert client.read_dids(uds) == [int(did, 16)]
    with pytest.raises(ReadOnlyViolation):  # BlockedRead on the module; a broadcast address is refused either way
        c.request(target, uds)
    with pytest.raises(client.BlockedRead):
        c.request_all(target, uds, window=0.1)
    assert sim.seen == []


def test_scaling_read_of_a_broadcast_address_is_refused(sim, c):
    with pytest.raises(client.FunctionalTarget):
        c.read_scaling(0x1FFF, 0xE37B)
    assert sim.seen == []


def test_only_the_client_module_sends_on_sockets():
    import os
    import p4doip
    pkg = os.path.dirname(p4doip.__file__)
    # doipudp.py sends DoIP's two status requests over UDP under its own list (test_doipudp.py); nothing else may open a socket
    offenders = [f for f in os.listdir(pkg) if f.endswith(".py") and f not in ("client.py", "sim.py", "doipudp.py")
                 and ("sendall" in open(os.path.join(pkg, f)).read() or "import socket" in open(os.path.join(pkg, f)).read())]
    assert offenders == []
    udp = open(os.path.join(pkg, "doipudp.py")).read()
    assert "sendall" not in udp and "sendto" not in udp and "setsockopt" not in udp and "SOCK_STREAM" not in udp
    assert udp.count(".send(") == 1  # one place sends, and check_udp comes before it


# -- connection handling ------------------------------------------------------
def test_second_tester_is_dropped(sim, c):
    with pytest.raises(ConnectionLost):
        DoIP("127.0.0.1", sim.port, connect_timeout=1).connect()
    assert c.read_did(0x1601, 0xE37B).status == "ok"  # the first one is unaffected


def test_gateway_dropping_us_raises_and_frees_the_socket(sim, c):
    sim.drop_after = 0
    with pytest.raises(ConnectionLost):
        c.read_did(0x1601, 0xE37B)
    assert c.sock is None  # nothing left holding the gateway's single tester slot


def test_reconnect_after_drop_works(sim, c):
    sim.drop_after = 0
    with pytest.raises(ConnectionLost):
        c.read_did(0x1601, 0xE37B)
    for _ in range(50):  # the simulator frees its slot a moment after dropping us
        try:
            c.connect()
            break
        except ConnectionLost:
            time.sleep(0.02)
    assert c.read_did(0x1601, 0xE37B).payload.hex() == "03"


def test_activation_refusal_is_reported(sim):
    sim.activation_code = 0x00
    with pytest.raises(client.ActivationRefused):
        DoIP("127.0.0.1", sim.port).connect()


def test_garbage_framing_is_connection_lost(sim, c):
    c.buf = b"\x00\x00\x80\x01\x00\x00\x00\x00"
    with pytest.raises(ConnectionLost, match="framing"):
        c.read_did(0x1601, 0xE37B)
    assert c.sock is None


# -- blocklist (module, DID) -------------------------------------------------
def test_blocked_read_is_refused_on_its_module_and_on_functional_targets(sim, c):
    with pytest.raises(client.BlockedRead, match="1301:EE13"):
        c.read_did(0x1301, 0xEE13)
    for functional in (0x1FFF, 0xE400):
        with pytest.raises(client.BlockedRead):
            c.request_all(functional, b"\x22\xee\x13", window=0.1)
    assert sim.seen == []


def test_blocked_read_is_a_read_only_violation():
    assert issubclass(client.BlockedRead, ReadOnlyViolation)


def test_same_did_on_another_module_is_allowed(sim, c):
    sim.set(0x1635, 0xEE13, "00d46d97")
    assert c.read_did(0x1635, 0xEE13).status == "ok"
    assert client.blocked_reason(0x1635, 0xEE13) is None
    assert client.blocked_reason(0x1301, 0xEE12) is None


def test_multi_did_read_including_a_blocked_did_is_refused(sim, c):
    # multi=True, so the length check passes and the block check itself must refuse it, before the socket
    with pytest.raises(client.BlockedRead, match="1301:EE13"):
        c.read_dids(0x1301, [0xEE12, 0xEE13])
    with pytest.raises(client.BlockedRead):
        c.request(0x1301, bytes.fromhex("22ee12ee13"), multi=True)
    assert sim.seen == []


def test_multi_did_read_including_a_caution_did_needs_allow_caution(sim, c):
    assert client.caution_reason(0x1251, 0xD110), "test assumes 1251:D110 is a caution read in catalogue/hazards.yaml"
    with pytest.raises(client.CautionedRead, match="1251:D110"):
        c.read_dids(0x1251, [0xF18C, 0xD110])
    assert sim.seen == []


def test_read_dids_lists_every_did_of_a_read():
    assert client.read_dids(bytes.fromhex("22ee12ee13")) == [0xEE12, 0xEE13]
    assert client.read_dids(bytes.fromhex("22e37b")) == [0xE37B]
    assert client.read_dids(bytes.fromhex("3e00")) == []


@pytest.mark.parametrize("target", [0x1FFF, 0xE400, 0xE401, 0xE000, 0xEFFF])
def test_blocked_did_is_refused_on_any_functional_address(target):
    assert client.blocked_reason(target, 0xEE13)
    assert client.blocked_reason(0xF000, 0xEE13) is None


def test_pending_cap_turns_a_stuck_ecu_into_a_timeout(sim, c):
    sim.pending.add((0x1601, 0xE37B))
    sim.pending_count[(0x1601, 0xE37B)] = 50
    start = time.monotonic()
    r = c.read_did(0x1601, 0xE37B, timeout=0.2)
    assert r.status == "timeout" and "response-pending" in r.note
    assert time.monotonic() - start < 2.0


def test_multi_did_read_is_one_request_and_needs_the_flag(sim, c):
    r = c.read_dids(0x1601, [0xE37B, 0x2B15])
    assert r.status == "ok" and r.data[1:3] == b"\xe3\x7b"
    sent = [uds for tgt, uds in sim.seen if tgt == 0x1601 and uds[:1] == b"\x22"]
    assert sent == [b"\x22\xe3\x7b\x2b\x15"]
    with pytest.raises(ReadOnlyViolation):
        c.request(0x1601, b"\x22\xe3\x7b\x2b\x15")  # multi is opt-in, not implicit


@pytest.mark.parametrize("target", [0x1FFF, 0xE400, 0xE000, 0xEFFF])
def test_one_module_requests_refuse_a_broadcast_address(sim, c, target):
    for call in (lambda: c.read_did(target, 0xE37B), lambda: c.read_dids(target, [0xE37B, 0xE37A]),
                 lambda: c.tester_present(target), lambda: c.request(target, b"\x19\x02\x08")):
        with pytest.raises(client.FunctionalTarget):
            call()
    assert sim.seen == []


# -- multi-DID reads: what a module may answer, and which replies are ours ------------------------------------
def test_a_multi_reply_that_leaves_out_the_first_did_is_ours(sim, c):
    sim.multi_omit.add(0x1601)  # ISO 14229: a module answers with the DIDs it supports and leaves the others out
    r = c.read_dids(0x1601, [0x9999, 0xE37B, 0x2B15], timeout=0.3)
    assert (r.status, r.data.hex()) == ("ok", "62e37b032b1500")


def test_a_multi_reply_that_starts_with_a_did_not_asked_for_is_not_ours(sim, c):
    sim.stale.add((0x1601, 0xE37B))  # 62 FFFF AA arrives before the real answer
    r = c.read_dids(0x1601, [0xE37B, 0x2B15], timeout=0.3)
    assert (r.status, r.data.hex()) == ("ok", "62e37b032b1500")


def test_a_single_read_still_takes_only_its_own_did(sim, c):
    sim.stale.add((0x1601, 0xE37B))
    assert c.read_did(0x1601, 0xE37B, timeout=0.3).payload.hex() == "03"
    assert client.DoIP._matches(b"\x22\xe3\x7b", bytes.fromhex("622b1500")) is None
    assert client.DoIP._matches(b"\x22\xe3\x7b\x2b\x15", bytes.fromhex("622b1500")) == "ok"
    assert client.DoIP._matches(b"\x22\xe3\x7b\x2b\x15", bytes.fromhex("62")) is None
    assert client.DoIP._matches(b"\x22\xe3\x7b\x2b\x15", bytes.fromhex("627b2b00")) is None  # not on a DID boundary of the request


def test_sim_a_module_that_omits_answers_nrc_31_when_no_did_is_left(sim, c):
    sim.multi_omit.add(0x1601)
    r = c.read_dids(0x1601, [0x9999, 0x9998])
    assert (r.status, r.code) == ("nrc", 0x31)


def test_sim_by_default_one_refused_did_fails_the_whole_multi_request(sim, c):
    sim.nrc_script[(0x1601, 0x2B15)] = [0x22]
    r = c.read_dids(0x1601, [0xE37B, 0x2B15])
    assert (r.status, r.code) == ("nrc", 0x22)
    assert c.read_did(0x1601, 0x2B15).code == 0x22  # a scripted refusal is used up by a single read only
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).status == "ok"
    assert c.read_dids(0x1601, [0xE37B, 0x9999]).code == 0x31


def test_sim_a_left_out_refusal_is_still_there_for_the_single_read(sim, c):
    sim.multi_omit.add(0x1601)
    sim.nrc_script[(0x1601, 0x2B15)] = [0x22]
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).data.hex() == "62e37b03"
    assert c.read_did(0x1601, 0x2B15).code == 0x22 and c.read_did(0x1601, 0x2B15).status == "ok"


def test_sim_an_answer_to_a_multi_request_can_be_slow(sim, c):
    sim.multi_delay[(0x1601, 0xE37B)] = 1.5  # long after the single read below, so a slow runner cannot mix the two up
    assert c.read_dids(0x1601, [0xE37B, 0x2B15], timeout=0.1).status == "timeout"
    start = time.monotonic()
    assert c.read_did(0x1601, 0xE37B).payload.hex() == "03" and time.monotonic() - start < 1.0  # single reads are not slowed


def test_sim_a_module_can_limit_the_dids_per_request(sim, c):
    sim.multi_limit[0x1601] = 2
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).status == "ok"
    r = c.read_dids(0x1601, [0xE37B, 0x2B15, 0x2B1A])
    assert (r.status, r.code) == ("nrc", 0x13)
    assert c.read_dids(0x1635, [0x4801, 0x49EF, 0xDA19]).status == "ok"  # the limit is per module


def test_sim_a_module_can_limit_the_reply_length(sim, c):
    sim.multi_reply_limit[0x1601] = 10  # bytes of UDS reply, the 62 included
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).status == "ok"  # 7 bytes
    r = c.read_dids(0x1601, [0xE37B, 0x2B1A, 0x2B20])            # 1 + 3 + 6 + 6
    assert (r.status, r.code) == ("nrc", 0x14)


def test_sim_a_module_can_ignore_multi_requests(sim, c):
    sim.multi_silent.add(0x1601)
    assert c.read_dids(0x1601, [0xE37B, 0x2B15], timeout=0.2).status == "timeout"
    assert c.read_did(0x1601, 0xE37B).status == "ok"


def test_sim_a_did_can_be_refused_only_next_to_others(sim, c):
    sim.multi_nrc[(0x1601, 0x2B15)] = 0x31
    assert c.read_did(0x1601, 0x2B15).status == "ok"
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).code == 0x31
    sim.multi_omit.add(0x1601)
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).data.hex() == "62e37b03"


def test_sim_a_did_can_read_differently_next_to_others(sim, c):
    sim.multi_value[(0x1601, 0x2B15)] = "7f"
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).data.hex() == "62e37b032b157f"
    assert c.read_did(0x1601, 0x2B15).payload.hex() == "00"


def test_sim_a_module_can_go_silent_at_its_first_multi_request(sim, c):
    sim.multi_knockout.add(0x1601)
    assert c.read_did(0x1601, 0xE37B).status == "ok"
    assert c.read_dids(0x1601, [0xE37B, 0x2B15], timeout=0.2).status == "timeout"
    assert c.read_did(0x1601, 0xE37B, timeout=0.2).status == "timeout"
    assert c.read_did(0x1635, 0x4801).status == "ok"


def test_sim_a_module_can_drop_the_connection_at_every_multi_request(sim, c):
    sim.multi_drop.add(0x1601)
    assert c.read_did(0x1601, 0xE37B).status == "ok"
    with pytest.raises(ConnectionLost):
        c.read_dids(0x1601, [0xE37B, 0x2B15])
    c.connect()
    assert c.read_did(0x1601, 0xE37B).status == "ok"


def test_sim_takes_the_next_tester_as_soon_as_the_last_one_sees_its_connection_closed(sim, c):
    class SlowRelease:  # the slot is freed late: a tester that connects again at once must still get it
        def __init__(self, lock):
            self.acquire, self._free = lock.acquire, lock.release

        def release(self):
            time.sleep(0.3)
            self._free()
    sim._busy = SlowRelease(sim._busy)
    sim.multi_drop.add(0x1601)
    with pytest.raises(ConnectionLost):
        c.read_dids(0x1601, [0xE37B, 0x2B15])
    c.connect()
    assert c.read_did(0x1601, 0xE37B).status == "ok"


def test_sim_a_module_can_ignore_a_multi_request_and_the_next_few_then_answer_again(sim, c):
    sim.multi_mute[0x1601] = 1
    assert c.read_dids(0x1601, [0xE37B, 0x2B15], timeout=0.2).status == "timeout"
    assert c.read_did(0x1601, 0xE37B, timeout=0.2).status == "timeout"
    assert c.read_did(0x1601, 0xE37B).status == "ok"


def test_sim_multi_values_follow_the_script_and_the_session(sim, c):
    sim.script[(0x1601, 0xE37B)] = ["03", "05"]
    sim.extended[0x1601] = {0xAB01: b"\x07"}
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).data.hex() == "62e37b032b1500"
    assert c.read_dids(0x1601, [0xE37B, 0x2B15]).data.hex() == "62e37b052b1500"
    assert c.read_dids(0x1601, [0xE37B, 0xAB01]).code == 0x31
    sim.session[0x1601] = 3
    assert c.read_dids(0x1601, [0xE37B, 0xAB01]).data.hex() == "62e37b05ab0107"


def test_sim_a_knockout_did_anywhere_in_a_multi_request_silences_the_module(sim, c):
    sim.knockout.add((0x1601, 0x2B15))
    assert c.read_dids(0x1601, [0xE37B, 0x2B15], timeout=0.2).status == "timeout"
    assert c.read_did(0x1601, 0xE37B, timeout=0.2).status == "timeout"


def test_split_reply_walks_the_reply_by_the_known_lengths():
    split = client.split_reply
    lengths = {0xE37B: 1, 0x2B1A: 4, 0x2B15: 1}
    assert split(bytes.fromhex("62e37b032b1a000001002b1500"), lengths) == {0xE37B: b"\x03", 0x2B1A: bytes.fromhex("00000100"), 0x2B15: b"\x00"}
    assert split(bytes.fromhex("622b1500e37b03"), lengths) == {0x2B15: b"\x00", 0xE37B: b"\x03"}  # any order, any subset
    assert split(bytes.fromhex("62e37b03"), {0xE37B: 1, 0xF100: 0}) == {0xE37B: b"\x03"}
    assert split(bytes.fromhex("62e37b03f100"), {0xE37B: 1, 0xF100: 0}) == {0xE37B: b"\x03", 0xF100: b""}


@pytest.mark.parametrize("reply", [
    "62e37b032b1a0000012b1500",   # 2B1A one byte short: the next boundary is not a DID
    "62e37b032b1a00000100",       # fine so far...
    "62e37b032b1500ff",           # a byte left over
    "62e37b03e37b03",             # the same DID twice
    "62e37b032b20000005",         # a DID whose length is not known
    "62e37b",                     # value missing
    "62",                         # nothing
    "7f2231",                     # not a positive reply
    "",
])
def test_split_reply_refuses_whatever_does_not_fit(reply):
    lengths = {0xE37B: 1, 0x2B1A: 4, 0x2B15: 1}
    got = client.split_reply(bytes.fromhex(reply), lengths)
    assert got == ({0xE37B: b"\x03", 0x2B1A: bytes.fromhex("00000100")} if reply == "62e37b032b1a00000100" else None)


# -- read_each: one read to each of several modules, sent together ------------------------------------------------
def test_read_each_credits_every_answer_to_its_own_module(sim, c):
    sim.delay[(0x1601, 0x1234)] = 0.4  # asked first, refused last: the refusal names no DID, only its address tells whose it is
    got = c.read_each({0x1601: 0x1234, 0x1635: 0x4801})
    assert (got[0x1601][0].status, got[0x1601][0].code) == ("nrc", 0x31) and got[0x1635][0].payload.hex() == "77a7"
    assert got[0x1635][1] < 0.4 <= got[0x1601][1] + 0.01
    assert sim.seen == [(0x1601, bytes.fromhex("221234")), (0x1635, bytes.fromhex("224801"))]


def test_read_each_credits_a_refusal_while_the_other_module_is_still_to_answer(sim, c):
    sim.delay[(0x1601, 0xE37B)] = 0.3
    got = c.read_each({0x1601: 0xE37B, 0x1635: 0x1234})
    assert got[0x1601][0].payload.hex() == "03" and (got[0x1635][0].status, got[0x1635][0].code) == ("nrc", 0x31)


def test_read_each_passes_over_an_answer_about_another_did(sim, c):
    sim.stale.add((0x1635, 0x4801))
    assert c.read_each({0x1601: 0xE37B, 0x1635: 0x4801})[0x1635][0].payload.hex() == "77a7"


def test_read_each_keeps_the_answer_of_one_module_when_the_other_is_silent(sim, c):
    sim.silent.add(0x1601)
    got = c.read_each({0x1601: 0xE37B, 0x1635: 0x4801}, timeout=0.2)
    assert got[0x1601][0].status == "timeout" and got[0x1635][0].payload.hex() == "77a7"
    assert c._desync


def test_read_each_does_not_take_a_late_answer_for_the_next_one(sim, c):
    sim.delay[(0x1601, 0x1234)] = 0.3
    assert c.read_each({0x1601: 0x1234, 0x1635: 0x4801}, timeout=0.2)[0x1601][0].status == "timeout"
    got = c.read_each({0x1601: 0xE37B, 0x1635: 0x4801}, timeout=0.2)
    assert got[0x1601][0].payload.hex() == "03" and got[0x1635][0].payload.hex() == "77a7"


def test_read_each_waits_for_a_pending_module_and_reports_a_nack(sim, c):
    sim.pending.add((0x1601, 0xE37B))
    sim.delay[(0x1601, 0xE37B)] = 0.3
    got = c.read_each({0x1601: 0xE37B, 0x4444: 0x4801}, timeout=0.2)
    assert got[0x1601][0].payload.hex() == "03" and (got[0x4444][0].status, got[0x4444][0].code) == ("nack", 3)


def test_read_each_gives_up_on_a_module_that_only_says_pending(sim, c):
    sim.pending.add((0x1601, 0xE37B))
    sim.pending_count[(0x1601, 0xE37B)] = 50
    got = c.read_each({0x1601: 0xE37B, 0x1635: 0x4801}, timeout=0.2)
    assert got[0x1601][0].status == "timeout" and "pending" in got[0x1601][0].note and got[0x1635][0].status == "ok"


@pytest.mark.parametrize("reads", [{0x1601: 0xE37B, 0x1301: 0xEE13}, {0x1601: 0xE37B, 0x1FFF: 0xE37B}, {0x1601: 0xE37B, 0x1251: 0xD110}])
def test_read_each_sends_nothing_when_any_of_its_reads_is_not_allowed(sim, c, reads):
    with pytest.raises(ReadOnlyViolation):
        c.read_each(reads)
    c.read_did(0x1635, 0x4801)  # on the same connection: anything sent before it would have arrived first
    assert sim.seen == [(0x1635, bytes.fromhex("224801"))]


def test_a_stop_while_connecting_gives_the_tester_slot_back(sim, monkeypatch):
    c = DoIP("127.0.0.1", sim.port)
    socks = []

    def stop(self, deadline):
        socks.append(self.sock)
        raise KeyboardInterrupt
    monkeypatch.setattr(DoIP, "_recv", stop)
    with pytest.raises(KeyboardInterrupt):
        c.connect()
    assert c.sock is None and socks[0].fileno() == -1


def test_sim_leaves_no_thread_waiting_once_closed():
    with SimGateway({"1601": {"DD0A": "0d"}}) as s:
        with DoIP("127.0.0.1", s.port) as c:
            c.read_did(0x1601, 0xDD0A)
        waiting = (s._thread, s._udp_thread)
        assert all(t.is_alive() for t in waiting)
    assert not any(t.is_alive() for t in waiting)
