"""scripts/suite-plan.py: open questions, what the logs hold for them, and the score of a runner's suites on past drives."""
import importlib.util
import math
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("suite_plan", ROOT / "scripts/suite-plan.py")
assert spec and spec.loader
sp = importlib.util.module_from_spec(spec)
sys.modules["suite_plan"] = sp
spec.loader.exec_module(sp)

KNOWN = {"1316": ["D112", "DD02"]}
RUN = '''
PROBE=(1637:E301 1631:E301,E307 1601:E3E9)
LOOK=(1631:D003 1316
  1012:DD02)  # a comment with X=(1111:2222) in it
HUD=(1251:D110 1601:E450 1301:EE13)
LOOK+=(1201:DA1E)
SUITE_LENS=([doors]=120 [look]=240)
HOME_LL="0 0"; DEST_LL="0 1"
ROT_FAST=(probe look); ROT_MID=(look probe)
ROT_FILE=$ROOT/x; ROT_HEAD=0
run_suite() {
  case $1 in
    probe) do_watch probe "$2" "${PROBE[@]}" ;;
    look) if ((N % 2)); then do_watch look "$2" "${LOOK[@]}"; else do_watch look "$2" "${HUD[@]}"; fi ;;
    fast) do_watch fast "$2" "${HUD[@]}" ;;
    surround) do_watch surround "$2" "${HUD[@]}" ;;
  esac
}
'''


def question(name: str, *keys: str, **more: object) -> "sp.Question":
    return sp.Question(name, "lead", keys, **more)


def test_the_runner_is_read_with_whole_modules_and_without_caution_dids() -> None:
    r = sp.read_runner(RUN, {"1316": ["D112", "DD02"]})
    assert r.suites["probe"] == ["1637:E301", "1631:E301", "1631:E307", "1601:E3E9"]
    assert r.suites["look"] == ["1631:D003", "1316:D112", "1316:DD02", "1012:DD02", "1201:DA1E"]
    assert r.suites["fast"] == ["1601:E450"]  # a caution and a blocked DID: the watch leaves them out
    assert r.lists["ROT_FAST"] == ["probe", "look"] and r.lists["ROT_HOME"] == ["fast"] and r.lists["ROT_HEAD"] == ["0"]
    assert r.goes_on and r.lens == {"doors": 120, "look": 240} and set(r.zone) == {"HOME_LL", "DEST_LL"}
    for off in (RUN.replace("ROT_FILE=", "OTHER="), RUN.replace("ROT_FILE=$ROOT/x", 'ROT_FILE=""')):
        assert not sp.read_runner(off, KNOWN).goes_on
    lens = {n: sp.read_runner(RUN.replace("SUITE_LENS=([doors]=120 [look]=240)", n), KNOWN).lens for n in ("", "SUITE_LENS=([look]=60)", "SUITE_LENS+=([look]=60)")}
    assert list(lens.values()) == [{"doors": 120}, {"look": 60}, {"doors": 120, "look": 60}]


@pytest.mark.parametrize("old,new,says", [
    ("LOOK+=(1201:DA1E)", "LOOK+=(1201:DA1E # odometer (app)\n)", "every assignment of LOOK"),
    ("LOOK+=(1201:DA1E)", "[[ -n $X ]] && LOOK+=(1201:DA1E)", "every assignment of LOOK"),
    ("LOOK+=(1201:DA1E)", 'LOOK+=("${PROBE[@]}")', "cannot read"),
    ("LOOK+=(1201:DA1E)", "LOOK+=(1999)", "whole of 1999"),
    ("ROT_HEAD=0", "ROT_HEAD=0\nSUITE_LENS[look]=60", "SUITE_LENS"),
    ('HOME_LL="0 0"; ', "", "HOME_LL")])
def test_what_cannot_be_read_in_a_runner_stops_the_report(old: str, new: str, says: str) -> None:
    assert old in RUN
    with pytest.raises(SystemExit, match=says):
        sp.read_runner(RUN.replace(old, new), KNOWN)


def test_a_commented_out_list_is_not_the_list() -> None:
    assert sp.read_runner(RUN + "# before; ROT_FAST=(fast)\n", KNOWN).lists["ROT_FAST"] == ["probe", "look"]


def test_the_owners_yes_is_read_from_the_runner() -> None:
    texts = ["GATED=(1635 1701)  # why\n", "X=1; GATED=(1675)\nGATED_OK=(1635:2051,496B 1701:D941)\n"]
    assert sp.gates(texts) == ({"1635", "1701", "1675"}, {"1635:2051", "1635:496B", "1701:D941"})


def test_a_gated_reading_never_read_while_moving_needs_a_yes() -> None:
    def state(seen: dict, moved: set[str], gated: set[str]) -> str:
        q = question("q", "1635:2051", speed=True)
        sp.judge([q], seen, {}, gated, moved)
        return q.state
    assert state({}, set(), {"1635"}) == "needs a yes" and state({}, set(), {"1701"}) == "no look yet"
    assert state({}, {"1635:2051"}, {"1635"}) == state({"1635:2051": sp.Seen(5, 0, 5)}, set(), {"1635"}) == "no look yet"


def test_a_rotation_with_an_unknown_suite_is_refused() -> None:
    with pytest.raises(SystemExit, match="not in run_suite: brake"):
        sp.read_runner(RUN.replace("ROT_FAST=(probe look)", "ROT_FAST=(probe brake)"), KNOWN)


def test_leads_are_the_dids_that_open_a_bullet() -> None:
    text = """## 1614 Chassis
- **Leads**: `D901` and `1601:E320`: behave like `D93A`.
- **Signals**: `D903` (`x`): no.
  - **Leads (2026-12-21)**: `D904` moves. It is beside `D905`.
- **Leads**:
  - Not found: `D906`: nothing.
## Other
- **Leads**: `D907`: no module, so no question.
"""
    assert [k for k, _ in sp.lead_keys(text)] == ["1601:E320", "1614:D901", "1614:D904"]


def test_questions_from_checks_signals_and_leads() -> None:
    checks = [{"id": "c1", "a": {"did": "1601:AAAA"}, "b": {"did": "1631:D003"}, "bar": {"min_pairs": 20}},
              {"id": "c2", "a": {"did": "1601:BBBB"}, "b": {"outside": "app.odometer"}, "bar": {"min_pairs": 6}}]
    sigs = [{"id": "asked", "module": "1601", "did": "AAAA", "confidence": "P"}, {"id": "many", "module": "1614,1301", "did": "DD0A", "confidence": "P"},
            {"id": "known", "module": "1601", "did": "CCCC", "confidence": "C"}, {"id": "other", "module": "1601", "did": "DDDD", "confidence": "P", "other_car": "x"},
            {"id": "gone", "module": "1601", "did": "EEEE", "confidence": "P"}]
    answers = {"1601:AAAA", "1614:DD0A", "1301:DD0A", "1601:CCCC", "1601:DDDD", "1601:FFFF", "1011:FD50"}
    qs = {q.name: q for q in sp.questions(checks, sigs, ["1601:CCCC", "1601:FFFF", "1011:FD50"], answers)}
    assert set(qs) == {"c1", "c2", "1614:DD0A many", "1301:DD0A many", "1601:FFFF"}  # no position, nothing that never answered
    assert qs["c1"].keys == ("1601:AAAA", "1631:D003") and qs["c1"].need == 20 and qs["c1"].rate == sp.SOME
    assert qs["c2"].outside and qs["c2"].need == 1 and (qs["c1"].above, qs["c2"].above) == (5, 0)
    assert qs["1301:DD0A many"].state == "kept out" and qs["1614:DD0A many"].state == "open"
    assert qs["1601:FFFF"].speed and qs["1601:FFFF"].wants == ("1601:FFFF", "1631:D003")


@pytest.mark.parametrize("module", ["1301", "1251", "1615", "1633"])
def test_modules_kept_out_of_drive_suites(module: str) -> None:
    [q] = sp.questions([], [{"id": "x", "module": module, "did": "DD0A", "confidence": "P"}], [], {f"{module}:DD0A"})
    assert q.state == "kept out" and q.why


def test_a_speed_of_any_module_will_do_beside_a_lead() -> None:
    q = question("q", "1601:AAAA", speed=True)
    assert q.held_by(["1601:AAAA", "1601:E3E9"]) and not q.held_by(["1601:AAAA", "1601:E450"]) and not q.held_by(["1631:D003"])


@pytest.mark.parametrize("moving,changes,reads,want", [
    (500, 90, 500, ("no look yet", sp.SLOW, 5)), (3600, 2, 3600, ("still", None, None)), (3600, 900, 1000, ("open", sp.FAST, 30)),
    (3600, 720, 7200, ("open", sp.SOME, 30)), (3600, 150, 7200, ("open", sp.SLOW, 5)), (3600, 20, 7200, ("open", sp.SLOW, 1))])
def test_state_and_rate_from_what_the_logs_hold(moving: float, changes: int, reads: float, want: tuple) -> None:
    q = question("q", "1601:AAAA", speed=True)
    sp.judge([q], {"1601:AAAA": sp.Seen(moving, changes, reads)}, {})
    assert q.state == want[0] and want[1] in (None, q.rate) and want[2] in (None, q.need)
    assert (q.share == math.inf) == (moving < sp.LOOK_S or changes * 2 >= reads)


def test_enough_drives_and_sisters_close_a_question() -> None:
    seen = {"1601:AAAA": sp.Seen(3600, 900, 1000)}
    q = question("q", "1601:AAAA", speed=True)
    sp.judge([q], seen, {"q": {1: 30, 2: 40, 3: 29}})
    assert (q.state, q.drives) == ("open", 2)
    q = question("q", "1601:AAAA", speed=True)
    sp.judge([q], seen, {"q": {1: 30, 2: 40, 3: 30}})
    assert q.state == "has its drives"
    qs = [question(m, f"{m}:DD0A", speed=True, entry="mode") for m in ("1601", "1614", "1631", "1675")]
    sp.judge(qs, {f"{m}:DD0A": sp.Seen(3600, 0, 3600) for m in ("1601", "1614", "1631")}, {})
    assert [q.state for q in qs] == ["still"] * 3 + ["as its sisters"]


def test_an_outside_measure_wants_twice_the_drives() -> None:
    for n, want in ((5, "open"), (6, "has its drives")):
        q = sp.Question("c", "check", ("1601:AAAA",), outside=True, need=1)
        sp.judge([q], {}, {"c": dict.fromkeys(range(n), 1)})
        assert q.state == want


def test_packing_keeps_every_rate_and_puts_each_question_once() -> None:
    qs = [question(f"f{i}", f"1601:{i:04X}", speed=True, rate=sp.FAST) for i in range(15)] + [question(f"s{i}", f"1602:{i:04X}", rate=sp.SLOW) for i in range(60)]
    packed = sp.pack(qs)
    assert sorted(q.name for some, _ in packed for q in some) == sorted(q.name for q in qs)
    for some, keys in packed:
        assert all(q.held_by(keys) for q in some) and len(keys) == len(set(keys))
        assert sp.READS_S / len(keys) >= max(q.rate for q in some) * 0.95
    assert len(packed) == 3


def test_length_is_what_the_slowest_question_needs() -> None:
    keys = [f"1601:{i:04X}" for i in range(12)]
    assert sp.length([question("q", keys[0], rate=2, need=30, share=math.inf)], keys) == 120
    assert sp.length([question("q", keys[0], rate=2, need=30, share=0.2)], keys) == 240
    assert sp.length([question("q", keys[0], rate=2, need=30, share=0.001)], keys) == 300


def test_specs_joins_dids_of_a_module_in_a_row() -> None:
    assert sp.specs(["1601:AAAA", "1601:BBBB", "1631:D003", "1601:CCCC"]) == "1601:AAAA,BBBB 1631:D003 1601:CCCC"


def trace(start: float, minutes: float, kmh: float = 80) -> "sp.Trace":
    raw = f"{-(-int(kmh * 10000000) // 140625):04x}"
    far = (0.5 * 3600000, 0.45 * 3600000)
    return sp.Trace(start, start + minutes * 60, [(start, start + minutes * 60, raw)], [(start, *far), (start + 60, *far)])


def runner(goes_on: bool) -> "sp.Runner":
    suites = {s: [f"1601:{i:04X}", "1631:D003"] for i, s in enumerate(("a", "b", "c", "d", "fast", "surround"))}
    lists = {"ROT_FAST": ["a", "b", "c", "d"], "ROT_MID": ["a", "b", "c", "d"], "ROT_HOME": ["fast"], "ROT_SLOW": ["surround"], "ROT_HEAD": ["0"], "TYRE_MODS": []}
    return sp.Runner(suites, lists, {"doors": 120, "a": 180}, goes_on, {"HOME_LL": "0 0", "DEST_LL": "0 1"}, set())


def test_past_drives_are_driven_again_with_the_runners_lists() -> None:
    drives = [trace(1_000_000_000 + i * 90000, 8) for i in range(3)]
    old = sp.drive_again(runner(False), drives)
    new = sp.drive_again(runner(True), drives)
    assert [[x.suite for x in ran] for ran in old] == [["a", "b"]] * 3
    assert [[x.suite for x in ran] for ran in new] == [["a", "b"], ["c", "d"], ["a", "b"]]
    # the drive ends a minute into b, which runs on to its end while the car is parked: the short stop does not bring it back
    short = [trace(1_000_000_000, 4.1), trace(1_000_000_000 + 700, 4.1)]
    short[1].waited = 450
    assert [[x.suite for x in ran] for ran in sp.drive_again(runner(True), short)] == [["a", "b"], ["c"]]
    assert [x.secs for x in old[0]] == [180, 296] and old[0][0].moving[5] == 180


def test_seconds_without_a_known_speed_count_in_the_share_of_the_known_ones() -> None:
    d = trace(1_000_000_000, 8)
    s, raw = d.start, d.speed[0][2]
    d.speed = [(s, s + 60, raw), (s + 60, s + 120, "0000")]  # then nothing is known: a watch without the speed
    assert sp.moving_share([d])[5] == pytest.approx(0.5, abs=0.02)
    [ran] = sp.drive_again(runner(False), [d])
    assert ran[0].secs == 180 and ran[0].moving[5] == pytest.approx(60 + 60 * 0.5, abs=2)


def test_a_drive_that_starts_at_the_destination_is_a_departure() -> None:
    d = trace(1_000_000_000, 8)
    at = f"{0:08x}{3600000:08x}"  # DEST_LL "0 1", as longitude 1 and latitude 0 below
    r = runner(False)
    r.suites |= {"probe": ["1601:0000"], "arrival": ["1601:0000"]}
    lon, lat = sp.place(at) or (0, 0)
    r.zone["DEST_LL"] = f"{lat / 3600000:g} {lon / 3600000:g}"
    d.place = [(d.start, lon, lat), (d.end, lon, lat)]
    d.parked = at
    d.waited = 8 * 3600
    assert sp.drive_again(r, [d])[0][0].suite == "probe"
    d.waited = 60  # a short stop on the way in: the drive before it ended a minute ago
    assert sp.drive_again(r, [trace(d.start - 540, 8), d])[1][0].suite == "arrival"


def test_score_of_a_question_with_no_look_yet_is_the_time_polled() -> None:
    r, ran = runner(True), [sp.Ran("a", 300, {0: 300.0, 0.5: 250.0, 5: 200.0})]
    q = question("q", "1601:0000", state="no look yet", rate=sp.SLOW)
    assert sp.coverage([q], r, [ran, [], ran, ran])["q"] == (250, 3, 4)


def test_home_and_low_speed_lists_of_the_runner_are_driven() -> None:
    r = runner(True)
    r.lists |= {"ROT_HOME": ["a"], "ROT_SLOW": ["b"]}
    home, slow = trace(1_000_000_000, 1.5), trace(1_000_000_000 + 90000, 3, kmh=15)
    home.place = [(home.start, 0, 0), (home.end, 0, 0)]
    fast = trace(1_000_000_000 + 180000, 3)
    assert [[(x.suite, x.turn) for x in ran] for ran in sp.drive_again(r, [home, slow, fast])] == [[("a", "home.a")], [("b", "slow.b")], [("a", "a")]]
    text = RUN + "ROT_HOME=(probe fast)\nROT_SLOW=(look)\n"
    lists = sp.read_runner(text, KNOWN).lists
    assert (lists["ROT_HOME"], lists["ROT_SLOW"]) == (["probe", "fast"], ["look"])


def test_score_of_a_question_on_a_drive() -> None:
    r, ran = runner(True), [sp.Ran("a", 100, {0: 90.0, 0.5: 80.0, 5: 70.0})]
    q = question("q", "1601:0000", speed=True, share=0.5, need=30)
    assert sp.pairs_on(q, r, ran) == 40
    assert sp.pairs_on(question("other", "1601:0001", speed=True), r, ran) == 0
    r.suites["a"] = ["1601:0000", *(f"1602:{i:04X}" for i in range(40)), "1631:D003"]
    q.rate = sp.FAST
    assert sp.pairs_on(q, r, ran) == 0  # the suite is too wide for its rate
    check = sp.Question("c", "check", ("1601:0000", "1602:0001"), rate=sp.FAST, share=0.5, above=5)
    assert sp.pairs_on(check, r, ran) > 0  # a check takes what a wide suite gives
    r.suites["a"] = ["1601:0000", "1631:D003"]
    assert sp.coverage([q], r, [ran, [], ran, ran])["q"] == (40, 3, 4)
    q.outside, q.need = True, 1
    assert sp.coverage([q], r, [ran] * 5)["q"][2] is None and sp.coverage([q], r, [ran] * 6)["q"][2] == 6
    q.outside, q.need, q.share = False, 1, 0.01  # less than a change a watch: added up over the drives
    assert sp.coverage([q], r, [ran, ran, [], ran, ran])["q"] == (0.8, 3, 5)
    q.share = 0.05  # four changes on one drive are one drive
    assert sp.coverage([q], r, [ran, ran, ran, ran])["q"][1:] == (4, 3)


def test_a_drive_is_followed_between_its_gates() -> None:
    a, b = (round(x * 3600000) for x in (0.1, 0.3))
    t = sp.Trace(0, 100, [(0, 20, "0100"), (50, 100, "0200")], [(0, a, 0), (100, b, 0)])
    assert (t.kmh(-5), t.kmh(49), t.kmh(50)) == ("0100", "0100", "0200")
    assert [t.known(x) for x in (-5, 0, 20, 21, 50)] == [False, True, True, False, True]
    assert sp.place(t.gps(50)) == (round(0.2 * 3600000), 0) and sp.place(t.gps(500)) == (b, 0)
    assert sp.place("no") is None


def test_load_counts_drives_and_changes_while_moving(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Three stretches of 6 min, the first two 10 min apart (one drive) and the third an hour later; the speed is 0 in the first minute of each."""
    day = tmp_path / "runs/2026-12-20"
    day.mkdir(parents=True)
    shutil.copytree(ROOT / "catalogue", tmp_path / "catalogue")
    gates = []
    for hour, minute in ((10, 0), (10, 16), (11, 30)):
        lines = [f"2026-12-20T{hour}:{minute:02d}:00+00:00 connected: 2 reads per pass"]
        for s in range(0, 420, 2):
            t = f"2026-12-20T{hour}:{minute + s // 60:02d}:{s % 60:02d}+00:00"
            lines.append(f"{t} 1631:D003 {0 if s < 60 else 0x1639 + s % 4:04x}")
            if s < 60 or s % 20 == 0:
                lines.append(f"{t} 1601:E320 {s:04x}")
        (day / f"watch-unattended-probe-{hour}{minute:02d}00.log").write_text("\n".join(lines) + "\n")
    (day / "watch-gate.log").write_text("\n".join(gates) + "\n")
    (day / "unattended.log").write_text("2026-12-20 09:59:00 start (pid 1, gateway x, state y)\n")
    (day / "scan-1601.jsonl").write_text('{"tgt": "1601", "did": "E320", "status": "ok", "data": "0001", "t": "2026-12-20T09:00:00+00:00"}\n')
    monkeypatch.setenv("P4_INDEX", str(tmp_path / "index.sqlite"))
    monkeypatch.setenv("P4_ROOT", str(tmp_path))
    q = next(q for q in sp.load(tmp_path)[0] if q.keys == ("1601:E320",))
    # 18 changes in each 6 min of driving (one in 20 s): none of those made while it stood
    assert (q.state, q.rate, q.need, q.drives) == ("open", sp.SLOW, 5, 2)
    assert q.share == pytest.approx(1 / 20, rel=0.1)


def test_report_on_a_made_up_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    day = tmp_path / "runs/2026-12-20"
    day.mkdir(parents=True)
    far = "".join(f"{round(x * 3600000):08x}" for x in (0.5, 0.45))
    gates, watch = [], ["2026-12-20T10:01:00+00:00 connected: 2 reads per pass"]
    for t, gear, speed in (("10:00:00", "00", "0000"), ("10:01:00", "01", "1639"), ("10:06:00", "01", "1639"), ("10:11:00", "00", "0000")):
        gates += [f"2026-12-20T{t}+00:00 {x}" for x in ("connected: 5 reads per pass", f"1201:D938 {gear}", f"1631:D003 {speed}", "1635:4802 4000", f"1011:FD50 {far}")]
    for i in range(240):
        s = f"2026-12-20T10:{1 + i // 60:02d}:{i % 60:02d}+00:00"
        watch += [f"{s} 1631:D003 {0x1639 + i % 2:04x}", f"{s} 1601:E320 {i:04x}"]
    (day / "watch-gate.log").write_text("\n".join(gates) + "\n")
    (day / "watch-unattended-probe-100100.log").write_text("\n".join(watch) + "\n")
    (day / "unattended.log").write_text("drive plan: 40 km/h: probe; 90 km/h: probe; \n2026-12-20 09:59:00 start (pid 1, gateway x, state y)\n")
    (day / "scan-1601.jsonl").write_text('{"tgt": "1601", "did": "E320", "status": "ok", "data": "0001", "t": "2026-12-20T09:00:00+00:00"}\n')
    (day / "scan-1316.jsonl").write_text('{"tgt": "1316", "did": "DD02", "status": "ok", "data": "80", "t": "2026-12-20T09:00:00+00:00"}\n')
    run = tmp_path / "run.sh"
    run.write_text(RUN.replace('HOME_LL="0 0"; DEST_LL="0 1"', 'HOME_LL="12.34 -76.54"; DEST_LL="23.45 -87.65"'))
    shutil.copytree(ROOT / "catalogue", tmp_path / "catalogue")
    monkeypatch.setenv("P4_INDEX", str(tmp_path / "index.sqlite"))
    monkeypatch.setenv("P4_ROOT", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["suite-plan.py", "--root", str(tmp_path), "--runner", str(run), "--than", str(run)])
    assert sp.main() == 0
    out, err = capsys.readouterr()
    assert "\n1 past drives, 10 to 10 min" in out and "names in Leads bullets that no scan" in out and "lead 1601:E320 [no look yet;" in out and "Proposed suites" in out
    for private in (far, "0.45", "1620000", "1800000", "12.34", "76.54", "23.45", "87.65"):
        assert private not in out + err, private
    # a gated reading that was only ever read parked waits for the owner's yes, and is proposed once the runner has it
    (day / "watch-unattended-probe-100100.log").write_text("\n".join(x for x in watch if "E320" not in x) + "\n")
    (day / "snap-parked.json").write_text('{"t": "2026-12-20T10:30:00+00:00", "values": {"1601:E320": "0001"}}')
    for more, waits in (("GATED=(1601)\n", True), ("GATED=(1601)\nGATED_OK=(1601:E320)\n", False)):
        run.write_text(run.read_text().split("GATED=")[0] + more)
        assert sp.main() == 0
        out = capsys.readouterr().out
        proposed = out.split("Proposed suites")[1].split("\n\n")[0] if "Proposed suites" in out else ""
        assert ("1601:E320" in out.split("Needs a yes:")[1].split("\n")[0], "1601:E320" in proposed) == (waits, not waits), more
