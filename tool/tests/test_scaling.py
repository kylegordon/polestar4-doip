"""./p4 scaling: service 24 (how a module says a DID's value is scaled). Parked only, fault codes before and after,
hazards and suspects honoured, answers kept apart from values."""
import json
import os

import pytest

from p4doip import cli, store


@pytest.fixture
def car(sim):
    sim.set(0x1601, 0xE4A9, "00")  # selected gear: P
    sim.scaling[(0x1A01, 0x42F2)] = bytes.fromhex("01a130")
    sim.scaling[(0x1A01, 0x421B)] = bytes.fromhex("0495a0b1c2d3e405")
    return sim


def records(root, tgt="1A01"):
    files = list(root.glob("runs/*/scaling-%s.jsonl" % tgt))
    assert len(files) == 1
    return [json.loads(line) for line in files[0].read_text().splitlines()]


@pytest.fixture
def both(sim, root, capsys):
    """Run a command and give back (stdout, stderr): the shared p4 fixture drops what a finished command wrote to stderr."""
    def run(*argv):
        cli.main(["--host", "127.0.0.1", "--port", str(sim.port), "--retries", "5", "--retry-wait", "0.05", *argv])
        got = capsys.readouterr()
        return got.out, got.err
    return run


def scaling_requests(sim):
    return [(tgt, uds.hex()) for tgt, uds in sim.seen if uds[0] == 0x24]


def test_scaling_fields():
    assert cli.scaling_fields(bytes.fromhex("01a130")) == ["unsigned number, 1 byte", "unit or format 30"]
    assert cli.scaling_fields(bytes.fromhex("62")) == ["ASCII, 2 bytes"]
    assert cli.scaling_fields(bytes.fromhex("0495a0b1c2d3e405")) == ["unsigned number, 4 bytes", "formula a0b1c2d3e4", "unsigned number, 5 bytes"]
    assert cli.scaling_fields(bytes.fromhex("a2")) is None    # says two extension bytes and has none
    assert cli.scaling_fields(bytes.fromhex("f1")) is None    # no such type
    assert cli.scaling_fields(b"") is None


def test_scaling_asks_once_per_did_and_saves_apart_from_values(p4, root, car):
    out = p4("scaling", "1A01", "42F2,421B", "4223")
    assert "1A01 42F2 scaling OK 01a130  unsigned number, 1 byte; unit or format 30" in out
    assert "1A01 4223 scaling: NRC 31 (requestOutOfRange)" in out
    assert "1A01: 3 scaling requests sent, 2 answered" in out
    assert scaling_requests(car) == [(0x1A01, "2442f2"), (0x1A01, "24421b"), (0x1A01, "244223")]
    recs = records(root)
    assert recs[0]["service"] == "24" and recs[0]["dtc_before"]["stored"].startswith("5902")
    assert [(r["did"], r["status"]) for r in recs if "did" in r] == [("42F2", "ok"), ("421B", "ok"), ("4223", "nrc")]
    assert recs[1]["data"] == "01a130" and recs[-1]["event"] == "dtc-after" and recs[-1]["dtc_after"] == recs[0]["dtc_before"]
    # not a value: the scan store and what is built from it know nothing of it
    assert store.load_scans(0x1A01) == {} and store.known_ok(0x1A01) == []
    assert not list(root.glob("runs/*/scan-*.jsonl"))


def test_scaling_order_is_park_then_fault_codes_then_the_requests(p4, car):
    p4("scaling", "1A01", "42F2")
    seen = [(tgt, uds.hex()) for tgt, uds in car.seen]
    assert seen[0] == (0x1601, "22e4a9")
    first = seen.index((0x1A01, "2442f2"))
    assert (0x1A01, "1902ff") in seen[:first] and (0x1A01, "1902ff") in seen[first:]


@pytest.mark.parametrize("gear", ["01", "03", None])
def test_scaling_refuses_unless_the_car_reads_park(p4, car, gear):
    if gear is None:
        del car.modules[0x1601][0xE4A9]
    else:
        car.set(0x1601, 0xE4A9, gear)
    with pytest.raises(SystemExit, match="does not read Park"):
        p4("scaling", "1A01", "42F2")
    assert scaling_requests(car) == []


def test_scaling_stops_at_service_not_supported(p4, root, car):
    """A module without service 24 says so once: the other DIDs are not asked."""
    out = p4("scaling", "1635", "4801", "49EF", "DA19")
    assert "1635 4801 scaling: NRC 11 (serviceNotSupported)" in out and "1 scaling requests sent, 0 answered" in out
    assert scaling_requests(car) == [(0x1635, "244801")]


def test_scaling_skips_hazards_identifiers_and_broadcasts(p4, root, car, capsys):
    # the repo's hazards (the root fixture links its catalogue): 1251 D110 is a caution, 1301 EE13 and EE14 are blocks
    for args, why in ((("1251", "D110"), "nothing to ask"), (("1301", "EE13", "EE14"), "nothing to ask"),
                      (("1A01", "F190", "F18C", "281F"), "nothing to ask"), (("1FFF", "42F2"), "broadcast address")):
        with pytest.raises(SystemExit, match=why):
            p4("scaling", *args)
    err = capsys.readouterr().err
    assert "caution" in err and "block" in err and err.count("an identifier or position DID") == 3
    assert car.seen == [] and not list(root.glob("runs/*/scaling-*")), "nothing asked, nothing written"


def test_scaling_records_a_suspect_when_the_module_goes_silent_and_never_asks_it_again(p4, both, root, car, capsys):
    car.scaling_knockout.add((0x1A01, 0x421B))
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2", "421B", "4223", "--timeout", "0.1")
    assert e.value.code == 1
    assert "1A01 stopped answering at the scaling request for 421B; the gateway still answers" in capsys.readouterr().err
    recs = [r for r in records(root) if "did" in r]
    # the request it went silent at, and the answered one before it: the harm may only show one request later
    assert [(r["did"], r["status"]) for r in recs] == [("42F2", "ok"), ("42F2", "suspect"), ("421B", "suspect")]
    assert scaling_requests(car) == [(0x1A01, "2442f2"), (0x1A01, "24421b")], "nothing more is asked of a silent module"
    car.silent.discard(0x1A01)
    car.seen.clear()
    assert "skipping 421B: recorded as a hazard or suspect on this module" in both("scaling", "1A01", "421B", "4223")[1]
    assert scaling_requests(car) == [(0x1A01, "244223")]


def test_scaling_does_not_ask_a_did_the_scans_recorded_as_a_hazard(p4, root, car, capsys):
    store.append_jsonl(store.scan_path(0x1A01), {"t": store.stamp(), "tgt": "1A01", "did": "42F2", "status": "hazard", "why": "test"})
    with pytest.raises(SystemExit, match="nothing to ask"):
        p4("scaling", "1A01", "42F2")
    assert car.seen == []


def test_scaling_gives_up_after_three_unanswered_with_the_module_alive(p4, root, car, capsys):
    for did in (0x42F2, 0x421B, 0x4223, 0xDD0A):
        car.scaling_ignore.add((0x1A01, did))
    with pytest.raises(SystemExit) as e:  # the list was not finished: not a clean run
        p4("scaling", "1A01", "42F2", "421B", "4223", "DD0A", "--timeout", "0.1")
    assert e.value.code == 1
    got = capsys.readouterr()
    assert "3 scaling requests in a row went unanswered with 1A01 still answering" in got.err
    assert "1A01: 3 scaling requests sent, 0 answered" in got.out
    assert len(scaling_requests(car)) == 3
    assert [r["status"] for r in records(root) if "did" in r] == ["timeout"] * 3


def test_scaling_warns_when_the_fault_codes_differ_afterwards(p4, root, car, capsys):
    real = car._uds

    def uds(addr, req):  # a new stored code appears once the scaling request has been sent
        if req[:1] == b"\x24":
            car.stored[0x1A01] = [bytes.fromhex("d1234508"), bytes.fromhex("c0730009")]
        return real(addr, req)
    car._uds = uds
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2")
    assert e.value.code == 1
    assert "WARNING: 1A01 stored fault codes differ after the scaling requests" in capsys.readouterr().err


def test_scaling_on_a_module_without_fault_code_service_says_not_compared_only_if_it_changed(both, root, car):
    car.no_dtc_service.add(0x1A01)
    assert "WARNING" not in both("scaling", "1A01", "42F2")[1]
    recs = records(root)
    assert recs[0]["dtc_before"] == {"stored": "NRC 11", "supported": "NRC 11"}


def test_scaling_sends_a_request_once_even_when_the_module_says_busy(p4, root, car):
    real = car._uds

    def uds(addr, req):
        return b"\x7f\x24\x21" if req == bytes.fromhex("2442f2") else real(addr, req)
    car._uds = uds
    out = p4("scaling", "1A01", "42F2", "421B")
    assert "1A01 42F2 scaling: NRC 21" in out and "2 scaling requests sent, 1 answered" in out
    assert scaling_requests(car) == [(0x1A01, "2442f2"), (0x1A01, "24421b")], "one request per DID"
    rec = [r for r in records(root) if r.get("did") == "42F2"][0]
    assert rec["status"] == "nrc" and rec["code"] == "21" and rec["retryable"] is True


def test_scaling_never_repeats_a_request_that_dropped_the_connection(p4, both, root, car, capsys):
    car.drop_after = 6  # the connection closes at one of the scaling requests, after the Park and fault code reads
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2", "421B", "4223")
    assert e.value.code == 1
    err = capsys.readouterr().err
    got = [(r["did"], r["status"]) for r in records(root) if "did" in r]
    # the request that dropped it and the one before it (the drop may only be noticed one request later) are suspects
    assert [st for _, st in got] == ["ok"] * (len(got) - 2) + ["suspect", "suspect"], got
    assert got[-2][0] == got[-3][0], "the one before it, answered, is recorded again as suspect"
    did = got[-1][0]
    assert "the connection dropped at %s" % did in err and "will not be sent again" in err
    # the simulator closes the connection before it notes the request, so one seen here would be a second sending
    assert [x for x in scaling_requests(car) if x[1] == "24" + did.lower()] == [], "not sent again after the reconnect"
    car.drop_after = None
    with pytest.raises(SystemExit):   # nothing left to ask: the suspect is skipped
        p4("scaling", "1A01", did)
    assert "skipping %s: recorded as a hazard or suspect" % did in capsys.readouterr().err
    assert [x for x in scaling_requests(car) if x[1] == "24" + did.lower()] == []


def test_scaling_never_asks_a_did_an_extended_scan_recorded_as_suspect(p4, root, car, capsys):
    store.append_jsonl(os.path.join(store.run_dir(), "ext-1A01.jsonl"), {"t": store.stamp(), "tgt": "1A01", "did": "42F2", "status": "suspect"})
    with pytest.raises(SystemExit, match="nothing to ask"):
        p4("scaling", "1A01", "42F2")
    assert "skipping 42F2: recorded as a hazard or suspect on this module" in capsys.readouterr().err
    assert car.seen == []


def test_scaling_fault_codes_read_before_and_not_after_are_a_problem(p4, root, car, capsys):
    real = car._uds

    def uds(addr, req):  # the stored list stops coming once a scaling request has been made
        if req[:1] == b"\x24":
            car.stored_silent.add(0x1A01)
        return real(addr, req)
    car._uds = uds
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2")
    assert e.value.code == 1
    assert "WARNING: 1A01 stored fault codes could not be compared (before: read, after: " in capsys.readouterr().err


def test_scaling_fault_codes_that_differ_after_are_a_problem(p4, root, car, capsys):
    real = car._uds

    def uds(addr, req):
        if req[:1] == b"\x24":
            car.stored[0x1A01] = [bytes.fromhex("d1234508"), bytes.fromhex("c0730009")]
        return real(addr, req)
    car._uds = uds
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2")
    assert e.value.code == 1
    assert "WARNING: 1A01 stored fault codes differ after the scaling requests" in capsys.readouterr().err


def test_scaling_of_the_gateway_itself_records_a_suspect_when_it_goes_silent(p4, root, car, capsys):
    car.scaling[(0x1001, 0xDD0A)] = bytes.fromhex("01")
    car.scaling_knockout.add((0x1001, 0xDD0A))
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1001", "DD0A", "--timeout", "0.1")
    assert e.value.code == 1
    assert "1001 stopped answering at the scaling request for DD0A" in capsys.readouterr().err
    assert [(r["did"], r["status"]) for r in records(root, "1001") if "did" in r] == [("DD0A", "suspect")]


def test_scaling_says_what_it_compared(p4, root, car):
    out = p4("scaling", "1A01", "42F2")
    assert "1A01 fault codes: stored unchanged; supported not compared (1A01 refuses that list: NRC 12" in out
    car.no_dtc_service.add(0x1A01)
    out = p4("scaling", "1A01", "421B")
    assert "1A01 fault codes: stored not compared (1A01 refuses that list: NRC 11" in out


def test_scaling_refuses_when_the_fault_code_list_does_not_come_first(p4, root, car):
    car.stored_silent.add(0x1A01)
    with pytest.raises(SystemExit, match="refusing: the stored fault codes of 1A01 could not be read first"):
        p4("scaling", "1A01", "42F2")
    assert scaling_requests(car) == []


def test_scaling_records_a_suspect_when_the_module_goes_silent_just_after_its_answer(p4, root, car, capsys):
    real = car._uds

    def uds(addr, req):  # the answer comes, and the module is gone after it
        out = real(addr, req)
        if req[:1] == b"\x24":
            car.silent.add(0x1A01)
        return out
    car._uds = uds
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2", "--timeout", "0.1")
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "1A01 stopped answering after the last scaling request; the gateway still answers. The request for 42F2 is recorded" in err
    assert [(r["did"], r["status"]) for r in records(root) if "did" in r] == [("42F2", "ok"), ("42F2", "suspect")]


def test_scaling_stops_when_the_car_leaves_park(p4, root, car, capsys, monkeypatch):
    monkeypatch.setattr(cli, "XSCAN_PARK_S", 0.0)  # Park is read again before every request
    real = car._uds

    def uds(addr, req):
        out = real(addr, req)
        if req[:1] == b"\x24":
            car.set(0x1601, 0xE4A9, "01")  # a gear is chosen once the first request has been answered
        return out
    car._uds = uds
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2", "421B")
    assert e.value.code == 1
    assert "the car no longer reads Park" in capsys.readouterr().err
    assert scaling_requests(car) == [(0x1A01, "2442f2")]


@pytest.mark.parametrize("dids, park_s, said", [
    (("42F2",), 10.0, "the connection dropped after the last request"),        # noticed by the check after the last request
    (("42F2", "421B"), 0.0, "the connection dropped after the last request"),  # noticed by the Park read before the next one
])
def test_scaling_records_the_request_before_a_drop_that_a_reconnect_would_hide(p4, root, car, capsys, monkeypatch, dids, park_s, said):
    monkeypatch.setattr(cli, "XSCAN_PARK_S", park_s)
    real = car._uds

    def uds(addr, req):
        out = real(addr, req)
        if req[:1] == b"\x24":
            car.drop_after = 0  # answered, and the connection is closed at whatever comes next
        return out
    car._uds = uds
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", *dids)
    assert e.value.code == 1
    assert said in capsys.readouterr().err
    assert [(r["did"], r["status"]) for r in records(root) if "did" in r] == [("42F2", "ok"), ("42F2", "suspect")]
    assert scaling_requests(car) == [(0x1A01, "2442f2")]


def test_scaling_blames_the_unanswered_requests_in_between_too(p4, root, car, capsys, monkeypatch):
    """42F2 answers, 421B goes unanswered with the module alive, and the connection is gone at 4223: all three are suspects."""
    car.scaling[(0x1A01, 0x4223)] = bytes.fromhex("01")
    car.scaling_ignore.add((0x1A01, 0x421B))
    from p4doip.client import ConnectionLost, DoIP
    real = DoIP.read_scaling

    def read_scaling(self, target, did, timeout=1.0):
        if did == 0x4223:
            raise ConnectionLost("test")
        return real(self, target, did, timeout)
    monkeypatch.setattr(DoIP, "read_scaling", read_scaling)
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2", "421B", "4223", "--timeout", "0.1")
    assert e.value.code == 1
    assert "the requests for 42F2, 421B, 4223 are recorded as suspect" in capsys.readouterr().err
    assert [r["did"] for r in records(root) if r.get("status") == "suspect"] == ["42F2", "421B", "4223"]


def test_scaling_records_a_gateway_refusal_as_suspect(p4, root, car, capsys, monkeypatch):
    from p4doip.client import DoIP, Result
    monkeypatch.setattr(DoIP, "read_scaling", lambda self, target, did, timeout=1.0: Result("nack", code=0x06))
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2", "421B")
    assert e.value.code == 1
    assert [(r["did"], r["status"]) for r in records(root) if "did" in r] == [("42F2", "suspect")]


def stop_at(monkeypatch, did):
    """SIGTERM (docker stop) arrives while the request for this DID is in flight."""
    import os
    import signal
    from p4doip.client import DoIP
    real = DoIP.read_scaling

    sent = []

    def read_scaling(self, target, d, timeout=1.0):
        if d == did and not sent:
            sent.append(d)
            os.kill(os.getpid(), signal.SIGTERM)
        return real(self, target, d, timeout)
    monkeypatch.setattr(DoIP, "read_scaling", read_scaling)


def test_scaling_finishes_the_request_in_flight_when_it_is_stopped(p4, root, car, capsys, monkeypatch):
    import signal
    was = signal.getsignal(signal.SIGTERM)
    stop_at(monkeypatch, 0x42F2)
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2", "421B", "--timeout", "0.1")
    assert e.value.code == 128 + signal.SIGTERM and signal.getsignal(signal.SIGTERM) is was
    assert "stopped on request before the request for 421B; 1 of 2 DIDs asked" in capsys.readouterr().err
    recs = records(root)
    assert [(r["did"], r["status"]) for r in recs if "did" in r] == [("42F2", "ok")], "the answer in flight is kept"
    assert recs[-1]["dtc_after"]["stored"][:2] == "59", "the fault codes are still read afterwards"
    assert scaling_requests(car) == [(0x1A01, "2442f2")]


def test_scaling_stopped_at_the_request_that_silences_the_module_still_records_it(p4, both, root, car, capsys, monkeypatch):
    """The stop used to end the command between the request and its check: the next run then sent the request again."""
    car.scaling_knockout.add((0x1A01, 0x421B))
    stop_at(monkeypatch, 0x421B)
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1A01", "42F2", "421B", "4223", "--timeout", "0.1")
    assert e.value.code == 1
    assert "1A01 stopped answering at the scaling request for 421B" in capsys.readouterr().err
    assert [(r["did"], r["status"]) for r in records(root) if "did" in r] == [("42F2", "ok"), ("42F2", "suspect"), ("421B", "suspect")]
    car.silent.discard(0x1A01)
    car.seen.clear()
    both("scaling", "1A01", "421B", "4223")
    assert scaling_requests(car) == [(0x1A01, "244223")], "not sent again"


def test_scaling_does_not_take_a_busy_answer_for_a_module_without_the_list(p4, root, car, monkeypatch):
    """NRC 21 (busy) to the fault code request says nothing about the list: no baseline, so nothing is asked."""
    real = car._uds

    def uds(addr, req):
        return b"\x7f\x19\x21" if addr == 0x1A01 and req[:1] == b"\x19" else real(addr, req)
    monkeypatch.setattr(car, "_uds", uds)
    with pytest.raises(SystemExit, match="refusing: the stored fault codes of 1A01 could not be read first .busy, NRC 21"):
        p4("scaling", "1A01", "42F2")
    assert scaling_requests(car) == []
    assert len([1 for tgt, uds in car.seen if tgt == 0x1A01 and uds.hex() == "1902ff"]) > 1, "asked again first"


@pytest.mark.parametrize("word", ["D900-D901", "42F2Z", "142F2", "0x42F2"])
def test_scaling_refuses_a_word_that_is_not_a_did(p4, root, car, word):
    with pytest.raises(SystemExit, match="is not a DID"):
        p4("scaling", "1A01", "42F2", word)
    assert car.seen == [] and not list(root.glob("runs/*/scaling-*"))


def test_scaling_records_a_suspect_when_park_can_no_longer_be_read_because_the_module_went_silent(p4, root, car, capsys, monkeypatch):
    """The module asked is the one that gives the gear: the Park re-read fails, and the request before it may be why."""
    monkeypatch.setattr(cli, "XSCAN_PARK_S", 0)
    car.scaling[(0x1601, 0xE4A1)] = bytes.fromhex("01a130")
    car.scaling[(0x1601, 0xE4A2)] = bytes.fromhex("01a130")
    real = car._uds

    def uds(addr, req):  # the answer comes, and the module is gone after it
        out = real(addr, req)
        if req[:1] == b"\x24":
            car.silent.add(0x1601)
        return out
    car._uds = uds
    with pytest.raises(SystemExit) as e:
        p4("scaling", "1601", "E4A1", "E4A2", "--timeout", "0.1")
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "the car no longer reads Park" in err and "1601 has stopped answering: the request for E4A1 is recorded as suspect" in err
    assert [(r["did"], r["status"]) for r in records(root, "1601") if "did" in r] == [("E4A1", "ok"), ("E4A1", "suspect")]
    assert scaling_requests(car) == [(0x1601, "24e4a1")]
