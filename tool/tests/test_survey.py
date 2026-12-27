"""./p4 dtc --survey: the fault code requests beyond the two lists."""
import json

import pytest

from p4doip import survey

CODES = [bytes.fromhex(c) for c in ("aaaaaa28", "bbbbbb50")]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    for name in ("SETTLE", "BUSY_WAIT"):
        monkeypatch.setattr(survey, name, 0.0)
    for name in ("TIMEOUT", "LIST_TIMEOUT"):
        monkeypatch.setattr(survey, name, 0.3)


@pytest.fixture
def module(sim):
    sim.set(0x1601, 0xE4A9, "00")  # in P
    sim.stored[0x1601], sim.supported[0x1601] = CODES, [*CODES, bytes.fromhex("cccccc00")]
    sim.freeze[(0x1601, 0xAAAAAA)] = b"\xdd\x00\x00\x10\x00\x00"
    sim.extended_data[(0x1601, 0xAAAAAA)] = {1: b"\x03"}
    return sim


def sent(sim, sub):
    return [u.hex() for t, u in sim.seen if u[:1] == b"\x19" and u[1] == sub]


def saved(root):
    return [json.loads(ln) for p in root.glob("runs/*/dtc-1601.jsonl") for ln in p.read_text().splitlines()]


def answer(monkeypatch, module, fn):
    """fn(target, request) -> a reply, or None for the simulator's own."""
    real = module._uds
    monkeypatch.setattr(module, "_uds", lambda t, u: fn(t, u) or real(t, u))


def no_answer(monkeypatch, module, fn):
    """fn(request) -> True for one the module never answers."""
    real = module._handle

    def handle(ptype, payload):
        if ptype == 0x8001 and fn(payload[4:]):
            module.seen.append((int.from_bytes(payload[2:4], "big"), payload[4:]))
            return []
        return real(ptype, payload)
    monkeypatch.setattr(module, "_handle", handle)


def test_survey_asks_everything_once_and_compares_the_lists(p4, module, root):
    out = p4("dtc", "1601", "--survey")
    assert sent(module, 0x02) == ["1902ff", "190201", "190204", "190208", "1902ff"] and len(sent(module, 0x0A)) == 2
    assert sent(module, 0x04) == ["1904aaaaaaff", "1904bbbbbbff"] and sent(module, 0x06) == ["1906aaaaaaff", "1906bbbbbbff"]
    assert sent(module, 0x09) == ["1909aaaaaa"]  # one code only, one that failed
    assert {u.hex() for _, u in module.seen if u[0] not in (0x19, 0x3E)} == {"22e4a9"}
    assert "1601 freeze frames: 2 codes, 1 answered, 1 refused" in out and "1601: fault codes the same before and after (stored, supported)" in out
    recs = saved(root)
    assert [r["dtcs"][0] for r in recs if r["kind"] == "stored"] == [{"dtc": "AAAAAA", "status": "28"}] * 2  # the narrower lists are not lists of every code
    assert next(r for r in recs if r["kind"] == "freeze")["dtc_status"] == "28" and any(r["req"] == "1914" and r["code"] == "12" for r in recs)


def test_survey_asks_frames_only_for_the_codes_that_hold_one_and_stops_a_kind_that_is_not_supported(p4, module, monkeypatch):
    real = module._uds

    def uds(target, req):
        if req[:2] == b"\x19\x03":
            return bytes.fromhex("5903bbbbbb20bbbbbb21")
        return b"\x7f\x19\x12" if req[:2] == b"\x19\x06" else real(target, req)
    monkeypatch.setattr(module, "_uds", uds)
    out = p4("dtc", "1601", "--survey")
    assert sent(module, 0x04) == ["1904bbbbbbff"] and sent(module, 0x06) == ["1906aaaaaaff"]
    assert "extended data: 2 codes, 0 answered, 1 refused; not supported" in out


def test_three_requests_without_an_answer_end_the_module_and_the_lists_are_still_read(p4, module):
    module.stored[0x1601] = module.supported[0x1601] = [*CODES, *(bytes([0xD0, 0, n, 0x28]) for n in range(5))]
    module.no_dtc_reply |= {(0x1601, 0xD00000 + n) for n in range(5)}
    out = p4("dtc", "1601", "--survey")
    assert len(sent(module, 0x04)) == 4 and not sent(module, 0x06)  # AAAAAA answers, then three do not
    assert "1601: ended early, 3 requests in a row not answered" in out and "the same before and after" in out


@pytest.mark.parametrize("after,stops", [("28", False), ("68", False), ("2f", True), ("50", True)])
def test_a_real_change_of_the_fault_codes_stops_the_run(p4, module, monkeypatch, after, stops):
    real = module._uds

    def uds(target, req):
        if req[:2] == b"\x19\x06":
            module.stored[0x1601] = [bytes.fromhex("aaaaaa" + after), CODES[1]]
        return real(target, req)
    monkeypatch.setattr(module, "_uds", uds)
    if stops:
        with pytest.raises(SystemExit, match="1601: STOPPED: fault codes differ afterwards: AAAAAA 28 -> " + after.upper()):
            p4("dtc", "1601", "1316", "--survey")
        assert not [t for t, _ in module.seen if t == 0x1316]
    else:
        p4("dtc", "1601", "--survey")


def test_a_silent_module_stops_the_run(p4, module, monkeypatch):
    answer(monkeypatch, module, lambda t, u: module.silent.add(0x1601) if u == b"\x19\x0b" else None)
    with pytest.raises(SystemExit, match=r"1601: STOPPED: silent after 190C \(the gateway answers\)"):
        p4("dtc", "1601", "1316", "--survey")
    assert not [t for t, _ in module.seen if t == 0x1316]


def test_scattered_misses_do_not_end_a_module_and_a_refused_code_does_not_end_its_kind(p4, module, monkeypatch):
    codes = [bytes([0xD0, 0, n, 0x28]) for n in range(6)]  # miss, miss, answer, miss, miss, refusal
    module.stored[0x1601] = module.supported[0x1601] = codes
    module.freeze.clear()
    module.freeze[(0x1601, 0xD00002)] = module.freeze[(0x1601, 0xD00005)] = b"\x00"
    answer(monkeypatch, module, lambda t, u: b"\x7f\x19\x31" if u[:5] == b"\x19\x04\xd0\x00\x00" else None)
    module.no_dtc_reply |= {(0x1601, 0xD00000 + n) for n in (1, 3, 4)}
    out = p4("dtc", "1601", "--survey")
    assert "freeze frames: 6 codes, 2 answered, 1 refused" in out and len(sent(module, 0x04)) == 6


@pytest.mark.parametrize("kind,change", [("stored", "dddddd2f"), ("supported", "dddddd2f"), ("supported", "aaaaaa2f")])
def test_a_new_code_or_a_change_in_either_list_stops_the_run(p4, module, monkeypatch, kind, change):
    def uds(t, u):
        if u[:2] == b"\x19\x06":
            getattr(module, kind)[0x1601] = [*[c for c in CODES if c.hex()[:6] != change[:6]], bytes.fromhex(change)]
        return None
    answer(monkeypatch, module, uds)
    with pytest.raises(SystemExit, match="fault codes differ afterwards: %s" % change[:6].upper()):
        p4("dtc", "1601", "--survey")


def test_lists_that_cannot_be_read_again_stop_the_run(p4, module, monkeypatch):
    done = []

    def uds(t, u):
        done.extend([1] if u[:2] == b"\x19\x06" else [])
        return b"\x7f\x19\x22" if done and u[:2] in (b"\x19\x02", b"\x19\x0a") else None
    answer(monkeypatch, module, uds)
    with pytest.raises(SystemExit, match="none of the lists read before \\(stored, supported\\) could be read again"):
        p4("dtc", "1601", "--survey")


def test_a_missed_answer_is_waited_for_before_the_next_request(p4, module, monkeypatch):
    waits = []
    monkeypatch.setattr(survey, "SETTLE", 7.5)
    monkeypatch.setattr(survey.time, "sleep", waits.append)
    module.no_dtc_reply.add((0x1601, 0xAAAAAA))
    p4("dtc", "1601", "--survey")
    assert waits.count(7.5) == 3  # 1909, 1918 and 1919 about that code


def test_survey_goes_alone(p4, sim):
    for more in (["--frames"], ["--json"], ["--freeze", "D12345"]):
        with pytest.raises(SystemExit):
            p4("dtc", "1601", "--survey", *more)
    assert not sim.seen


def test_a_request_that_drops_the_connection_is_named_and_never_sent_again(p4, module, root):
    module.drop_on.add(b"\x19\x03")
    with pytest.raises(SystemExit, match="1601: STOPPED: the connection dropped at 1903"):
        p4("dtc", "1601", "1316", "--survey")
    assert sent(module, 0x03) == ["1903"] and not sent(module, 0x0B) and not [t for t, _ in module.seen if t == 0x1316]
    assert saved(root)[-1]["req"] == "1903" and saved(root)[-1]["status"] == "lost"


@pytest.mark.parametrize("gear", ["01", None])
def test_nothing_is_asked_unless_the_car_reads_park(p4, module, gear):
    if gear is None:
        del module.modules[0x1601][0xE4A9]
    else:
        module.set(0x1601, 0xE4A9, gear)
    with pytest.raises(SystemExit, match="STOPPED: the car does not read Park"):
        p4("dtc", "1601", "--survey")
    assert not [u for _, u in module.seen if u[0] == 0x19]


def test_leaving_park_part_way_stops_the_run(p4, module, monkeypatch):
    monkeypatch.setattr(survey, "PARK_S", -1.0)  # read the gear before every request
    answer(monkeypatch, module, lambda t, u: module.set(0x1601, 0xE4A9, "02") if u == b"\x19\x0c" else None)
    with pytest.raises(SystemExit, match="does not read Park"):
        p4("dtc", "1601", "--survey")
    assert sent(module, 0x0C) and not sent(module, 0x0D)


def test_a_module_that_refuses_the_full_lists_is_compared_by_the_narrow_ones_or_skipped(p4, module, monkeypatch):
    changed = []

    def uds(t, u):
        if u[:2] == b"\x19\x06":
            changed.append(1)
        if u in (b"\x19\x02\xff", b"\x19\x0a"):
            return b"\x7f\x19\x14"  # too long
        return bytes.fromhex("5902ffaaaaaa" + ("2f" if changed else "28")) if u[:2] == b"\x19\x02" else None
    answer(monkeypatch, module, uds)
    with pytest.raises(SystemExit, match="fault codes differ afterwards: AAAAAA 28 -> 2F"):
        p4("dtc", "1601", "--survey")
    assert sent(module, 0x04) == ["1904aaaaaaff"]  # a code known only from the narrow lists
    module.seen.clear()
    monkeypatch.setattr(module, "_uds", lambda t, u: b"\x62\xe4\xa9\x00" if u[0] == 0x22 else bytes([0x7F, u[0], 0x11]))
    assert "1601: skipped, no fault code list to compare" in p4("dtc", "1601", "--survey")
    assert [u.hex() for _, u in module.seen if u[0] == 0x19] == ["1902ff", "190a"]


def test_an_emptied_list_stops_the_run_and_a_missing_one_is_named(p4, module, monkeypatch):
    done = []

    def uds(t, u):
        done.extend([1] if u[:2] == b"\x19\x06" else [])
        return {b"\x19\x02\xff": bytes.fromhex("5902"), b"\x19\x0a": bytes.fromhex("590affbbbbbb50")}.get(u) if done else None
    assert not done
    answer(monkeypatch, module, uds)
    module.stored[0x1601] = module.supported[0x1601] = [bytes.fromhex("bbbbbb50"), bytes.fromhex("cccccc00")]
    out = p4("dtc", "1601", "--survey")  # 5902 alone is no list
    assert "the same before and after (supported: 1 gone, 0 new; stored not read again)" in out
    done.clear()
    answer(monkeypatch, module, lambda t, u: b"\x59\x0a\xff" if done and u == b"\x19\x0a" else None)
    with pytest.raises(SystemExit, match="the supported list came back empty, it had 2 codes"):
        p4("dtc", "1601", "--survey")


@pytest.mark.parametrize("before,after,stops", [
    ((["bbbbbb50"], ["bbbbbb50"]), ([], ["bbbbbb00"]), ""),  # 1A30: its one code passed for the first time
    ((["bbbbbb50"], ["bbbbbb50"]), (["bbbbbb50", "eeeeee50"], ["bbbbbb50", "eeeeee50"]), ""),  # 1C01: its lists grow and shrink by themselves
    ((["bbbbbb50"], ["bbbbbb50"]), (["bbbbbb50", "eeeeee28"], ["bbbbbb50", "eeeeee28"]), "EEEEEE not listed -> 28"),
    ((["bbbbbb50"], ["bbbbbb50"]), (["bbbbbb50", "eeeeee80"], ["bbbbbb50", "eeeeee80"]), "EEEEEE not listed -> 80"),
    ((["bbbbbb28"], ["bbbbbb28", "cccccc00"]), ([], ["cccccc00"]), "BBBBBB 28 -> not listed"),
    ((["bbbbbb50"], None), ([], None), "the stored list came back empty"),
    ((["bbbbbb50"], None), (["bbbbbb50", "eeeeee50"], None), "EEEEEE 00 -> 50"),
])
def test_what_counts_as_changed(before, after, stops):
    said = []
    s = survey.Survey(None, 0x1601, 0x1001, said.append, said.append)

    def read(pair):
        return {k: {c[:6].upper(): int(c[6:], 16) for c in codes} for k, codes in zip(("stored", "supported"), pair, strict=True) if codes is not None}
    if stops:
        with pytest.raises(survey.Stop, match=stops):
            s.judge(read(before), read(after))
    else:
        s.judge(read(before), read(after))
        assert "the same before and after" in said[0]


def test_a_module_that_gives_no_stored_list_is_still_asked_the_rest(p4, module, monkeypatch):
    no_answer(monkeypatch, module, lambda u: u[:2] == b"\x19\x02")
    out = p4("dtc", "1601", "--survey")
    assert sent(module, 0x03) and sent(module, 0x04) == ["1904aaaaaaff", "1904bbbbbbff"] and "ended early" not in out
    assert "the same before and after (supported)" in out


def test_missed_lists_neither_count_nor_wipe_the_misses_before_them(p4, module, monkeypatch):
    silent = ("190104", "190108", "190201", "190204", "190208", "1903")
    no_answer(monkeypatch, module, lambda u: u.hex() in silent)
    assert "1601: ended early, 3 requests in a row not answered" in p4("dtc", "1601", "--survey")
    assert sent(module, 0x03) and not sent(module, 0x0B) and not sent(module, 0x09)


def test_a_connection_lost_while_checking_a_quiet_module_stops_the_run(p4, module, monkeypatch):
    no_answer(monkeypatch, module, lambda u: u == b"\x19\x03")
    module.drop_on.add(b"\x3e\x00")
    with pytest.raises(SystemExit, match="1601: STOPPED: the connection dropped after 1903 went unanswered"):
        p4("dtc", "1601", "1316", "--survey")
    assert not sent(module, 0x0B) and not [t for t, _ in module.seen if t == 0x1316]


def test_the_gear_is_read_again_within_ten_seconds():
    assert survey.PARK_S <= 10


def test_narrow_lists_are_read_again_when_only_they_were_read_before(p4, module, monkeypatch):
    no_answer(monkeypatch, module, lambda u: u in (b"\x19\x02\xff", b"\x19\x0a") and not sent(module, 0x06))
    out = p4("dtc", "1601", "--survey")  # the full lists come only afterwards
    assert "the same before and after (confirmed, pending, failing)" in out
    assert sent(module, 0x04) and "ended early" not in out


@pytest.mark.parametrize("busy", [False, True])
@pytest.mark.parametrize("supported", [False, True])
def test_a_full_list_missed_once_is_asked_again(p4, module, monkeypatch, supported, busy):
    lost = []

    def once(u):
        if u != b"\x19\x02\xff" or not sent(module, 0x06) or len(lost) == (3 if busy else 1):  # a busy one is asked three times
            return False
        lost.append(1)
        return True
    if busy:
        answer(monkeypatch, module, lambda t, u: b"\x7f\x19\x21" if once(u) else None)
    else:
        no_answer(monkeypatch, module, once)
    if not supported:
        module.supported.clear()  # refused: the stored list is all there is
    assert "the same before and after (stored%s)" % (", supported" if supported else "") in p4("dtc", "1601", "--survey") and lost


def test_a_connection_lost_at_the_gear_read_is_not_blamed_on_a_request(p4, module, root):
    module.drop_on.add(b"\x22\xe4\xa9")
    with pytest.raises(SystemExit, match="1601: STOPPED: the connection dropped at the gear read 1601:E4A9"):
        p4("dtc", "1601", "--survey")
    assert saved(root) == []


def test_a_freeze_frame_that_dropped_the_connection_is_not_asked_by_frames(p4, module, root):
    module.drop_on.add(bytes.fromhex("1904aaaaaaff"))
    with pytest.raises(SystemExit, match="dropped at 1904AAAAAAFF"):
        p4("dtc", "1601", "--survey")
    p4("dtc", "1601", "--frames")
    assert sent(module, 0x04) == ["1904aaaaaaff"]


def test_a_reply_that_is_no_list_is_not_saved_as_one(p4, module, root, monkeypatch):
    answer(monkeypatch, module, lambda t, u: b"\x59\x02" if u == b"\x19\x02\xff" else None)
    p4("dtc", "1601", "--survey")
    assert {r["kind"] for r in saved(root) if r["req"] == "1902FF"} == {"survey"}


def test_a_busy_module_is_asked_again_and_not_counted_as_refusing(p4, module, monkeypatch):
    answer(monkeypatch, module, lambda t, u: b"\x7f\x19\x21" if u[:2] == b"\x19\x04" else None)
    out = p4("dtc", "1601", "--survey")
    assert "freeze frames: 2 codes, 0 answered, 0 refused, 2 busy" in out and len(sent(module, 0x04)) == 6
