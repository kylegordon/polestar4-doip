"""scripts/suite-choice.sh: what the unattended runner does at each gate, on past drives (data/suite-drives) and at its limits."""
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = sorted((ROOT / "tool/tests/data/suite-drives").glob("*.txt"))
spec = importlib.util.spec_from_file_location("suite_replay", ROOT / "scripts/suite-replay.py")
assert spec and spec.loader
sr = importlib.util.module_from_spec(spec)
sys.modules["suite_replay"] = sr  # dataclasses look their module up here
spec.loader.exec_module(sr)

T0 = 1_000_000_000
SETUP = [f"set {k.upper()}_LL {v}" for k, v in sr.STAND_IN.items()] + ["set ROT_FAST probe brake leads", "set ROT_MID probe doors rain"]
P = "00 0000 4000"  # in Park, stopped, no current


def gate(t: int, state: str = P, where: str = "far", more: str = "") -> str:
    """state: gear, speed and current as read, or a speed in km/h for a moving car."""
    if state.isdigit():
        state = f"01 {-(-int(state) * 10000000 // 140625):04x} 4100"
    return f"gate {T0 + t} {state} {sr.position(where, state.split()[1].replace('-', '0'))} {more}".strip()


def run(*lines: str, tyres: bool = False) -> list[tuple[int, str]]:
    """The replay's decisions as (seconds from the start, text)."""
    done = [] if tyres else ["tyres-parked-done 2001-09-09"]
    return [(t - T0, x) for t, x in sr.replay([*SETUP, *done, f"start {T0}", *lines])]


def watches(got: list[tuple[int, str]]) -> list[str]:
    return [x.removeprefix("watch ") for _, x in got if x.startswith("watch ")]


def steps(got: list[tuple[int, str]]) -> list[str]:
    return [x.split()[0] for _, x in got if re.match(r"(idle|charge|scan|keycard|cem-scan|tyres-drive|tyres-parked|watch)\b", x)]


def bash(code: str) -> subprocess.CompletedProcess[str]:
    head = "set -u; log() { echo \"$*\"; }; HOME_LL='0 0'; DEST_LL='0 1'; . scripts/suite-choice.sh; "
    return subprocess.run(["bash", "-c", head + code], cwd=ROOT, capture_output=True, text=True)


# --- past drives -----------------------------------------------------------------------------------
@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_past_drive_is_reproduced(path: Path) -> None:
    text = path.read_text()
    assert "> suite choice: " in text
    assert sr.check(text) == []


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_fixture_holds_no_position_or_date(path: Path) -> None:
    text = path.read_text()
    words = [ln.split()[5] for ln in text.splitlines() if ln.startswith("gate ")]
    assert all(re.fullmatch(r"-|far|home|dest|(home|dest)-(200|100|30)", w) for w in words)
    assert not {w.split("-")[0] for w in words} >= {"home", "dest"}  # with the clock, both would give the distance between them
    assert all(int(x) <= 110 for x in re.findall(r"speed (\d+) km/h", text))
    assert all(int(x, 16) <= sr.TOP_RAW for x in re.findall(r"^gate \d+ \S+ ([0-9a-f]{4}) ", text, re.M))
    assert set(re.findall(r"\d{4}-\d\d-\d\d", text)) <= {"2001-09-09"}
    assert all(1_000_000_000 <= int(x) < 1_000_086_400 for x in re.findall(r"^gate (\d+)", text, re.M))


def cuts_are_made_up(text: str) -> bool:
    """Seconds of a zone cut, and the gap after it, are never the real ones: with the speed they give the distance to the zone."""
    times = [int(x) for x in re.findall(r"^gate (\d+)", text, re.M)]
    ok = True
    for m in re.finditer(r"^gate (\d+) (?:.*\n)(?:>.*\n)*?> suite choice: \w+ for (\d+)s .*cut: nearing", text, re.M):
        later = [t for t in times if t > int(m[1])]
        ok = ok and int(m[2]) in (60, 100, 200) and (not later or later[0] - int(m[1]) == int(m[2]) + 3)
    return ok


def test_fixtures_hold_no_real_cut() -> None:
    assert all(cuts_are_made_up(p.read_text()) for p in FIXTURES)
    assert sum("cut: nearing" in p.read_text() for p in FIXTURES) >= 3


def test_a_fixture_replaces_the_seconds_of_a_zone_cut(tmp_path: Path) -> None:
    write_logs(tmp_path, [("10:00:01", "00", "0000", "far"), ("10:01:00", "01", "1639", "far"), ("10:06:03", "01", "1639", "home-200"),
                          ("10:08:26", "01", "1639", "home"), ("10:09:59", "00", "0000", "home")],
               """10:01:00 suite choice: probe for 300s (speed 80 km/h)
10:06:03 suite choice: leads for 137s (speed 80 km/h) (cut: nearing home)
10:08:26 suite choice: fast for 90s (speed 80 km/h)""")
    (tmp_path / "out").mkdir()
    r = tool(tmp_path, "--fixtures", str(tmp_path / "out"), "2026-12-20/10:01=cut")
    assert r.returncode == 0, r.stderr
    text = (tmp_path / "out/cut.txt").read_text()
    assert "137" not in text and "leads for 200s" in text and cuts_are_made_up(text)


def test_a_changed_log_line_is_noticed() -> None:
    text = next(p for p in FIXTURES if p.stem == "rotation").read_text()
    assert sr.check(text.replace("suite choice: leads", "suite choice: rain")) != []
    assert sr.check(text.replace("> suite choice: leads", "# ")) != []


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_a_decision_logged_at_the_next_gate_instead_is_noticed(path: Path) -> None:
    lines = path.read_text().splitlines()
    for i, ln in enumerate(lines):
        nxt = next((j for j in range(i, len(lines)) if lines[j].startswith("gate ")), None)
        if ln.startswith("> ") and nxt and not ln.startswith("> suite choice"):  # those hold the speed, so they cannot match elsewhere
            assert sr.check("\n".join([*lines[:i], *lines[i + 1:nxt + 1], ln, *lines[nxt + 1:]])) != [], ln


def test_a_tyre_cut_may_differ_by_two_seconds_and_nothing_else_may() -> None:
    cut = "suite cut to {}s: tyre snapshot due"
    assert sr.same(cut.format(85), cut.format(83)) and not sr.same(cut.format(85), cut.format(82))
    assert not sr.same("suite choice: probe for 85s (speed 1 km/h)", "suite choice: probe for 84s (speed 1 km/h)")


# --- speed bands, zones ----------------------------------------------------------------------------
@pytest.mark.parametrize("kmh,want", [(0, "surround 180"), (24, "surround 180"), (25, "probe 300"), (69, "probe 300"), (70, "probe 300")])
def test_speed_bands(kmh: int, want: str) -> None:
    assert watches(run(gate(0), gate(60, str(kmh)))) == [want]


def test_each_band_has_its_own_rotation_and_they_share_the_place_in_it() -> None:
    got = watches(run(gate(0), gate(60, "69"), gate(400, "70"), gate(700, "69"), gate(1000, "70"), gate(1300, "69")))
    assert got == ["probe 300", "brake 300", "rain 300", "probe 300", "doors 120"]


def test_rotation_starts_again_on_the_next_drive() -> None:
    assert watches(run(gate(0), gate(60, "80"), gate(400, "80"), gate(700), gate(800, "80"))) == ["probe 300", "brake 300", "probe 300"]


GOES_ON = ["set ROT_FILE on", "set ROT_HEAD 0", f"start {T0}"]


def test_a_rotation_that_goes_on_takes_up_where_the_last_drive_ended() -> None:
    drives = [gate(0), gate(60, "80"), gate(400, "80"), gate(700), gate(800, "80"), gate(1200), gate(1300, "80")]
    assert watches(run(*GOES_ON, *drives)) == ["probe 300", "brake 300", "leads 300", "probe 300"]
    # the first slots on every drive, when it is asked to: probe, then the one not run for longest
    assert watches(run("set ROT_FILE on", "set ROT_HEAD 1", *drives[:5], gate(1100, "80"))) == ["probe 300", "brake 300", "probe 300", "leads 300"]


def test_a_rotation_that_goes_on_is_kept_over_a_restart_and_shared_by_the_bands() -> None:
    got = run(*GOES_ON, gate(0), gate(60, "80"), gate(400, "80"), f"start {T0 + 700}", gate(710, "80"), gate(1100, "40"), gate(1500, "40"))
    assert watches(got) == ["probe 300", "brake 300", "leads 300", "doors 120", "rain 300"]


def test_a_watch_that_ended_early_keeps_its_turn() -> None:
    assert watches(run(*GOES_ON, gate(0), gate(60, "80"), gate(100, "80"), gate(500, "80"))) == ["probe 300", "probe 300", "brake 300"]
    # the supervisor stopped the runner 40 s into it
    assert watches(run(*GOES_ON, gate(0), gate(60, "80"), f"start {T0 + 100}", gate(110, "80"))) == ["probe 300", "probe 300"]


def test_a_suite_read_near_home_or_slowly_still_has_its_turn_at_speed() -> None:
    lists = ["set ROT_FAST probe brake leads", "set ROT_HOME probe", "set ROT_SLOW brake"]
    day = [(0, "0", "far"), (60, "10", "home"), (200, "10", "far"), (400, "80", "far"), (800, "0", "far")]
    got = watches(run(*GOES_ON, *lists, *(gate(t + 1000 * d, k if k != "0" else P, w) for d in range(3) for t, k, w in day)))
    assert got[2::3] == ["probe 300", "brake 300", "leads 300"] and got[:2] == ["probe 90", "brake 180"]


def test_a_wrong_clock_does_not_change_whose_turn_it_is() -> None:
    code = ("ROT_FILE=$(mktemp); SUITE_FULL=300; ROT_HEAD=0; ROT_N=0; for t in 900 100 500 50 700; do date() { echo $t; }; pick_suite a b c; echo $SUITE_NAME;"
            " rotation_ran 300 >/dev/null; rotation_load; done")
    assert bash(code).stdout.split() == ["a", "b", "c", "a", "b"]


def test_a_rotation_file_that_cannot_be_used_is_said() -> None:
    r = bash("ROT_FILE=$(mktemp -d); rotation_load; SUITE_KEY=a; SUITE_FULL=300; rotation_ran 300; ls $ROT_FILE")
    assert "rotation: cannot read" in r.stdout and "a had its turn" in r.stdout and "cannot write" in r.stdout and r.stdout.count("\n") == 3, r.stdout
    assert "0 suites remembered, 0 lines" in bash("ROT_FILE=$(mktemp); rotation_load").stdout
    assert bash("ROT_FILE=/nonexistent/x; rotation_load").stdout == ""


def test_home_and_low_speed_take_turns_only_when_told() -> None:
    lists = ["set ROT_HOME fast wheels", "set ROT_SLOW surround look"]
    gates = [gate(0), gate(60, "10", "home"), gate(200, "10", "home"), gate(300, "10"), gate(500, "10")]
    assert watches(run(*GOES_ON, *lists, *gates)) == ["fast 90", "wheels 90", "surround 180", "look 180"]
    assert watches(run(*lists, *gates)) == ["fast 90", "fast 90", "surround 180", "surround 180"]


def test_a_suite_cut_to_less_than_half_and_two_minutes_keeps_its_turn() -> None:
    def after(cut: str) -> list[str]:
        return watches(run(*GOES_ON, gate(0), gate(60, "80"), gate(400, "80", cut), gate(700, "80")))
    assert after("home-100") == ["probe 300", "brake 100", "brake 300"]
    assert after("home-200") == ["probe 300", "brake 200", "leads 300"]


def test_suite_lengths_only_shorten() -> None:
    got = run("set SUITE_LENS probe=120 brake=999", f"start {T0}", gate(0), gate(60, "80"), gate(400, "80"))
    assert watches(got) == ["probe 120", "brake 300"]


def test_a_departure_starts_the_rotation_that_goes_on_whatever_the_speed() -> None:
    got = run(*GOES_ON, gate(0, "80"), gate(400, where="dest"), gate(1700, "5", "dest"), gate(2100, "80"))
    assert watches(got) == ["probe 300", "doors 120", "brake 300"]  # the low speed list's next one, not the probe


def test_a_suite_cut_short_for_the_tyre_snapshot_keeps_its_turn() -> None:
    got = run(*GOES_ON, TYRES, gate(0), gate(60, "80"), gate(180, "80"), gate(300, "80"), gate(400, "80"))
    assert watches(got) == ["probe 180", "brake 60", "brake 300"], got


def test_the_arrival_watch_gives_no_other_suite_a_turn() -> None:
    got = run(*GOES_ON, gate(0), gate(60, "80"), gate(400, "80", "dest-100"), gate(510, "80", "dest"), gate(900), gate(1000, "80"))
    assert watches(got) == ["probe 300", "brake 100", "arrival 300", "brake 300"]


@pytest.mark.parametrize("ran,full,noted", [(119, 300, False), (120, 300, True), (89, 180, False), (90, 180, True)])
def test_when_a_cut_suite_counts_as_run(ran: int, full: int, noted: bool) -> None:
    r = bash(f"ROT_FILE=$(mktemp); SUITE_KEY=probe; SUITE_FULL={full}; rotation_ran {ran} >/dev/null; cut -d' ' -f1 $ROT_FILE")
    assert r.stdout.split() == (["probe"] if noted else []), r.stderr


def test_plan_of_a_rotation_that_goes_on_reaches_every_suite_and_changes_nothing() -> None:
    code = ("ROT_FILE=$(mktemp); rm $ROT_FILE; ROT_HEAD=0; ROT_FAST=(a b c); ROT_MID=(b a); ROT_HOME=(w fast); DRIVE_REQUIRED=(a b); SUITE_LENS+=([a]=60);"
            "SUITE_AT=([a]=5 [z]=7); drive_plan; echo \"${SUITE_AT[a]} ${SUITE_AT[z]} ${#SUITE_AT[@]}\"; [[ -e $ROT_FILE ]] || echo nofile")
    r = bash(code)
    assert r.stdout.splitlines() == ["drive plan: 40 km/h: b a; 90 km/h: a b c; goes on after the first 0; home: w fast; below 25 km/h: surround; "
                                     "seconds: a=60 doors=120; ", "5 7 2", "nofile"], r.stderr
    assert sr.GOES_ON.search(r.stdout).groups() == ("0", "w fast", "surround", " a=60 doors=120")


def test_a_damaged_rotation_file_is_read_as_far_as_it_makes_sense() -> None:
    r = bash("ROT_FILE=$(mktemp); printf 'probe 12\\nleads x\\n\\n../x 4\\nbrake 9\\n' >$ROT_FILE; rotation_load; longest_ago '' probe brake; echo $SUITE_NAME ${#SUITE_AT[@]}")
    assert r.stdout.splitlines() == ["rotation: 2 suites remembered, 3 lines not understood", "brake 2"], r.stderr


@pytest.mark.parametrize("where,want", [("home", "fast 90"), ("dest", "arrival 300"), ("-", "probe 300")])
def test_zones(where: str, want: str) -> None:
    assert watches(run(gate(0), gate(60, "80"), gate(400, "80", where)))[1] == want.replace("probe", "brake")


def test_a_suite_heading_for_a_zone_is_cut_but_not_one_leaving_it() -> None:
    assert watches(run(gate(0), gate(60, "80"), gate(400, "80", "home-200"))) == ["probe 300", "brake 200"]
    assert watches(run(gate(0), gate(60, "80"), gate(400, "80", "dest-200"))) == ["probe 300", "brake 200"]
    assert watches(run(gate(0), gate(60, "80", "home"), gate(200, "80", "home-200"))) == ["fast 90", "probe 300"]
    # a gate without a fix in between is not a move
    assert watches(run(gate(0), gate(60, "80"), gate(400, "80", "-"), gate(700, "80", "home-200")))[-1] == "leads 200"
    assert watches(run(gate(0), gate(60, "80", "home"), gate(200, "80", "-"), gate(400, "80", "home-200")))[-1] == "brake 300"


def test_zone_cap_and_distance() -> None:
    r = bash("zone_cap 11000 1000 100; zone_cap 1100 1000 100; zone_cap 900 1000 100; zone_cap 11000 1000 9; zone_cap 11000 1000 10;"
             "LAST_GPS=" + sr.position("dest", "0000") + "; m_from \"$DEST_LL\"; m_from \"$HOME_LL\"; LAST_GPS=NACK; m_from \"$HOME_LL\";"
             "LAST_GPS=ffc91180ffc91180; m_from '-1 -1'")  # -1 degree each way: signed values
    broken = bash("awk() { :; }; LAST_GPS=" + sr.position("home", "0000") + "; m_from \"$HOME_LL\"")
    assert broken.stdout == "9999000\n"
    assert r.stdout.split() == ["360", "60", "99999", "99999", "3600", "0", "111194", "9999000", "0"], r.stderr


def test_a_closing_step_must_be_more_than_200_m() -> None:
    near = ["set DEST_LL 0 0"]  # both zones in one place: the distances below are to either
    def second(first_m: int, then_m: int) -> str:
        def at(t: int, m: int) -> str:
            return f"gate {T0 + t} 01 1639 4100 {round(m / 111194.9 * 3600000):08x}00000000"
        return watches(run(*near, gate(0), at(60, first_m), at(400, then_m)))[-1]
    assert second(3000, 2790) == "brake 60"  # (2790 - 1500) m takes 58 s at 80 km/h; 60 is the least
    assert second(3000, 2810) == "brake 300"
    assert second(9000, 5500) == "brake 180"


@pytest.mark.parametrize("metres,want", [(1499, "arrival 300"), (1501, "probe 300")])
def test_arrival_radius(metres: int, want: str) -> None:
    near = f"gate {T0 + 400} 01 1639 4100 {round((1 + metres / 111194.9) * 3600000):08x}00000000"
    assert watches(run(gate(0), gate(60, "80", "dest-30"), gate(300), near))[-1] == want


def test_an_arrival_or_driveway_watch_is_never_cut_for_the_other_zone() -> None:
    assert watches(run("set DEST_LL 0 0.02", gate(0), gate(60, "80"), gate(400, "80", "home")))[-1] == "fast 90"
    assert watches(run("set HOME_LL 0 0.98", gate(0), gate(60, "80"), gate(400, "80", "dest")))[-1] == "arrival 300"


def test_a_new_drive_is_not_closing_in_on_anything_yet() -> None:
    assert watches(run(gate(0), gate(60, "80"), gate(400), gate(500, "80", "home-200")))[-1] == "probe 300"


# --- drives that start near the destination --------------------------------------------------------
@pytest.mark.parametrize("stop,first", [(1200, "probe 600"), (1199, "arrival 300")])
def test_only_a_long_stop_makes_a_departure(stop: int, first: str) -> None:
    before = [gate(0, "80"), gate(60), gate(120, "80")]  # an earlier stop does not count towards this one
    got = run(*before, gate(300, where="dest"), gate(300 + stop, "5", "dest"), gate(1000 + stop, "80", "dest"))
    assert watches(got)[2:] == [first, "brake 300" if first == "probe 600" else "arrival 300"]


def test_after_a_departure_home_still_counts_and_the_destination_does_not() -> None:
    start = [gate(0, where="dest"), gate(1300, "20", "dest"), gate(2000, "80")]
    assert watches(run(*start, gate(2400, "30", "home")))[-1] == "fast 90"
    assert watches(run(*start, gate(2400, "80", "dest-200")))[-1] == "leads 300"


def test_a_position_reply_may_be_longer_than_the_position() -> None:
    moving = gate(400, "80", "home").rstrip() + "001a00da"
    assert watches(run(gate(0), gate(60, "80"), moving))[-1] == "fast 90"


def test_a_stop_of_unknown_length_counts_as_long() -> None:
    assert watches(run(gate(0, where="dest"), gate(60, "5", "dest"))) == ["probe 600"]  # the runner started during the stop


def test_an_unreadable_gate_decides_no_departure() -> None:
    got = run(gate(0, where="dest"), gate(1300, "- - -", "-"), gate(1500, "20", "dest"))
    assert watches(got) == ["surround 180", "probe 600"]
    got = run(gate(0, where="dest"), gate(1300, "- - -", "-"), gate(2000, "20", "dest"))  # more than 10 min into the drive: a normal one
    assert watches(got) == ["surround 180", "arrival 300"]


def test_a_gate_that_read_nothing_does_not_end_the_stop() -> None:
    first = [gate(0, "80"), gate(60, where="dest")]
    for glitch in (gate(700, "- - -", "-"), gate(700, "01 0000 4000", "dest"), gate(700, "NACK 0000 4000", "dest")):
        got = run(*first, glitch, gate(800, where="dest"), gate(1300, "20", "dest"))
        assert watches(got)[-1] == "probe 600", glitch


@pytest.mark.parametrize("half", [gate(1300, "20", "-"), gate(1300, "01 - 4000", "dest")])
def test_a_departure_needs_speed_and_position(half: str) -> None:
    assert watches(run(gate(0, where="dest"), half, gate(1500, "20", "dest")))[-1] == "probe 600"


@pytest.mark.parametrize("later,want", [(600, "probe 600"), (601, "arrival 300")])
def test_a_departure_is_decided_within_ten_minutes(later: int, want: str) -> None:
    assert watches(run(gate(0, where="dest"), gate(1300, "- - -", "-"), gate(1300 + later, "20", "dest")))[-1] == want


# --- Park, charging, scans -------------------------------------------------------------------------
@pytest.mark.parametrize("state", ["01 0000 4000", "00 0001 4000", "- 0000 4000", "00 - 4000", "NACK 0000 4000", "00 no 4000", "- - -"])
def test_no_scan_unless_gear_and_speed_both_say_parked(state: str) -> None:
    assert steps(run(gate(0, state, more="slot=1601:X:0000-0FFF"))) == ["watch"]


def test_a_missing_gear_reply_is_not_parked() -> None:
    r = bash("f=$(mktemp); echo 'T 1631:D003 0000' >$f; gate_read $f; echo $?; echo 'T 1201:D938 00' >>$f; gate_read $f; echo $?")
    assert r.stdout.split() == ["1", "0"], r.stderr


def test_scan_in_park_and_idle_when_none_is_left() -> None:
    assert [x for _, x in run(gate(0, more="slot=1601:D900-DAFF"), gate(60))] == ["scan 1601:D900-DAFF", "idle"]


def test_next_scan_takes_gated_modules_first_and_only_in_park() -> None:
    r = bash("GATED=(1601); SCANS=(1656:X 1601:Y 1601:Z); next_scan 0; next_scan 1; DONE[1601:Y]=1; next_scan 1; SUSPECTS[1601:Z]=1; next_scan 1;"
             "FAILS[1656:X]=3; echo \"[$(next_scan 1)]\"")
    assert bash("GATED=(1601); SCANS=(1601:Y); next_scan 0").stdout == ""
    assert r.stdout.split() == ["1656:X", "1601:Y", "1601:Z", "1656:X", "[]"], r.stderr


def test_gated_module_is_scanned_at_a_parked_gate_only() -> None:
    slot = "slot=1601:D900-DAFF"
    assert steps(run("set GATED 1601", gate(0, more=slot), gate(60, "30", more=slot))) == ["scan", "watch"]


def test_charge_watch_and_scan_slots_take_turns() -> None:
    c, s = "00 0000 3f9d", "slot=1601:D900-DAFF"
    assert steps(run(*(gate(t, c, more=s) for t in (0, 120, 240, 360)))) == ["charge", "scan", "charge", "scan"]
    assert steps(run(gate(0, c), gate(120, "30"), gate(500, c))) == ["charge", "watch", "charge"]


@pytest.mark.parametrize("current,charging", [("3fcd", True), ("3fce", False), ("4100", False), ("-", False), ("NACK", False)])
def test_charging_is_current_into_the_pack(current: str, charging: bool) -> None:
    assert steps(run(gate(0, f"00 0000 {current}"))) == ["charge" if charging else "idle"]


def test_moving_with_current_into_the_pack_is_not_charging() -> None:
    assert steps(run(gate(0, "01 1500 3000"))) == ["watch"]


def test_key_card_flag_runs_once_and_only_in_park() -> None:
    assert steps(run("flag keycard on", gate(0, "30"), gate(300), gate(1200))) == ["watch", "keycard", "idle"]


# --- tyre snapshots --------------------------------------------------------------------------------
TYRES = "set TYRE_MODS 1012 1675"


def test_tyre_snapshot_waits_for_speed_and_time_then_runs_once() -> None:
    got = run(TYRES, f"start {T0}", gate(0), gate(60, "34"), gate(360, "35"), gate(539, "80"), gate(600, "34"), gate(800, "80"), gate(900, "80"))
    assert steps(got) == ["idle", "watch", "watch", "watch", "watch", "tyres-drive", "watch"]
    assert watches(got)[:4] == ["probe 300", "doors 120", "leads 60", "probe 60"]


def test_tyre_snapshot_cuts_at_most_two_late_suites() -> None:
    late = [gate(t, "30") for t in (300, 400, 500, 600)]
    assert watches(run(TYRES, f"start {T0}", gate(0), gate(60, "40"), *late)) == ["probe 180", "doors 60", "rain 60", "probe 300", "doors 120"]


def test_tyre_snapshot_does_not_shorten_arrival() -> None:
    assert watches(run(TYRES, f"start {T0}", gate(0), gate(60, "40"), gate(120, "40", "dest"))) == ["probe 180", "arrival 300"]


def test_tyre_snapshot_retries_what_it_missed_three_times() -> None:
    got = run(TYRES, f"start {T0}", gate(0), gate(60, "40"), *(gate(t, "40", more="missed=1675") for t in (240, 330, 420, 510)))
    assert [x for _, x in got if x.startswith("tyres-drive")] == ["tyres-drive 1012 1675", "tyres-drive 1675", "tyres-drive 1675"]


def test_tyre_snapshot_again_only_after_half_an_hour_without_moving() -> None:
    def second(gap: int) -> list[str]:
        t = 240 + gap
        return steps(run(TYRES, f"start {T0}", gate(0), gate(60, "40"), gate(240, "40"), gate(t - 60), gate(t, "40"), gate(t + 180, "40")))
    assert second(1799).count("tyres-drive") == 1
    assert second(1800).count("tyres-drive") == 2


def test_tyre_snapshot_missing_from_a_drive_is_said() -> None:
    slow = run(TYRES, f"start {T0}", gate(0), gate(60, "30"), gate(360))
    assert "missing 1012 1675 (never read 35 km/h or more at a gate)" in " ".join(x for _, x in slow)
    none = run(TYRES, f"start {T0}", gate(0), gate(60, "40"), gate(240, "40"), gate(400))
    assert "not complete" not in " ".join(x for _, x in none)


def test_parked_tyre_snapshot_once_a_day_and_only_cold() -> None:
    lines = [TYRES, f"start {T0}", f"moved {T0}", gate(10799), gate(10800, more="missed=1675"), gate(11000), gate(11400), gate(12100)]
    got = run(*lines, tyres=True)
    assert [(t, x) for t, x in got if x.startswith("tyres")] == [(10800, "tyres-parked 1012 1675"), (11400, "tyres-parked 1675")]
    never = run(TYRES, f"start {T0}", *(gate(t) for t in (0, 10800)), tyres=True)  # no record of a drive: counts from now
    assert [t for t, x in never if x.startswith("tyres")] == [10800]


def test_parked_tyre_snapshot_gives_up_after_three_tries_until_the_next_day() -> None:
    missed = "missed=1675"
    start = [TYRES, f"start {T0}", f"moved {T0 - 20000}"]
    got = run(*start, *(gate(t, more=missed) for t in (0, 599, 600, 1200, 1800, 86400)), tyres=True)
    assert [(t, x) for t, x in got if x.startswith("tyres")] == [
        (0, "tyres-parked 1012 1675"), (600, "tyres-parked 1675"), (1200, "tyres-parked 1675"), (86400, "tyres-parked 1012 1675")]


def test_order_of_what_waits_in_park() -> None:
    start = [TYRES, f"start {T0}", f"moved {T0 - 20000}", "flag keycard on"]
    gates = [gate(t, "00 0000 3f00", more="slot=1656:X") for t in (0, 60, 120, 180, 240)]
    assert steps(run(*start, *gates, tyres=True)) == ["tyres-parked", "charge", "keycard", "charge", "scan"]


def test_a_drive_that_never_read_park_is_reported_when_the_next_begins() -> None:
    got = run(TYRES, f"start {T0}", gate(0), gate(60, "20"), gate(1860, "20"), gate(1900))
    assert [t for t, x in got if "not complete" in x] == [1860, 1900]


def test_scan_of_the_body_controller_while_moving_runs_once() -> None:
    got = steps(run(TYRES, "flag cem off", f"start {T0}", gate(0), gate(60, "40"), gate(240, "40"), gate(400, "40"), gate(500, "40")))
    assert got == ["idle", "watch", "cem-scan", "tyres-drive", "watch"]


# --- fault codes -----------------------------------------------------------------------------------
FAULTS = "faults 1601 1650"


def faults(got: list[tuple[int, str]]) -> list[tuple[int, str]]:
    return [(t, x) for t, x in got if x.startswith("fault")]


def test_fault_codes_at_the_first_parked_gate_after_each_drive_and_once_a_day() -> None:
    got = run(FAULTS, gate(0), gate(60), gate(120, "40"), gate(500), gate(560), gate(600, "40"), gate(900), gate(80000), gate(86400), gate(86460))
    assert faults(got) == [(t, "faults 2") for t in (0, 500, 900, 80000)]  # the day changes at 79,200 s: T0 is 01:46:40


def test_fault_codes_are_not_read_while_moving_or_by_a_runner_without_the_step() -> None:
    assert faults(run(FAULTS, gate(0, "40"), gate(300, "- - -"), gate(400, "01 0000 4100"))) == []
    assert faults(run(gate(0), gate(60, "40"), gate(300))) == []


def test_modules_that_gave_no_fault_codes_are_asked_again_twice_ten_minutes_apart() -> None:
    miss = "nofault=1650"
    got = run(FAULTS, gate(0, more=miss), gate(599, more=miss), gate(600, more=miss), gate(1200, more=miss), gate(1800, more=miss), gate(1900, "40"), gate(2000))
    assert faults(got) == [(0, "faults 2"), (600, "faults 1"), (1200, "faults 1"),
                           (1200, "fault codes: giving up on 1650 until the next drive or day"), (2000, "faults 2")]
    assert faults(run(FAULTS, gate(0, more=miss), gate(600), gate(1200))) == [(0, "faults 2"), (600, "faults 1")]


def test_a_restart_neither_repeats_nor_loses_a_fault_code_read() -> None:
    assert faults(run(FAULTS, gate(0), f"start {T0 + 60}", gate(60))) == [(0, "faults 2")]
    assert faults(run(FAULTS, gate(0, more="nofault=stop"), f"start {T0 + 60}", gate(60), gate(120))) == [(0, "faults 2"), (60, "faults 2")]
    assert faults(run(FAULTS, gate(0), gate(60, "40"), f"start {T0 + 100}", gate(100))) == [(0, "faults 2"), (100, "faults 2")]


def test_no_empty_fault_code_read_when_the_result_cannot_be_saved(tmp_path: Path) -> None:
    script = f"""log() {{ :; }}; TYRE_RETRY=0; MOVED_FILE={tmp_path}/moved; FAULTS_FILE={tmp_path}/none/faults; FAULT_MODS=(1601)
. {ROOT}/scripts/suite-choice.sh; TYRE_RETRY=0
faults_due && echo due; faults_tried 2>/dev/null; faults_due || echo "not due" """
    assert subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout == "due\nnot due\n"


def test_fault_codes_come_before_everything_else_in_park() -> None:
    got = run(TYRES, FAULTS, f"start {T0}", f"moved {T0 - 20000}", *(gate(t, "00 0000 3f00", more="slot=1656:X") for t in (0, 60, 120, 180)), tyres=True)
    assert steps(got) == ["tyres-parked", "charge", "scan"] and faults(got) == [(0, "faults 2")]


def test_replay_of_logged_fault_code_reads(tmp_path: Path) -> None:
    gates = [("10:00:01", "00", "0000", "far"), ("10:05:00", "01", "1639", "far"), ("10:10:03", "00", "0000", "far"), ("10:21:00", "00", "0000", "far")]
    log = """10:00:01 fault codes: start 39 modules
10:00:20 fault codes: exit 0, 39 of 39 modules answered, 12 freeze frames read
10:05:00 suite choice: probe for 300s (speed 80 km/h)
10:05:00 watch probe: start (300s, 1601:E450)
10:10:03 fault codes: start 39 modules
10:10:20 fault codes: exit 0, 38 of 39 modules answered, 0 freeze frames read
10:10:20 fault codes: incomplete, missing 1A30
10:21:00 fault codes: start 1 modules
10:21:04 fault codes: exit 0, 1 of 1 modules answered, 0 freeze frames read"""
    write_logs(tmp_path / "a", gates, log)
    r = tool(tmp_path / "a")
    assert r.returncode == 0 and "1 of 1 suite choices, 4 of 4 other decisions" in r.stdout, r.stdout + r.stderr
    write_logs(tmp_path / "b", gates, log.replace("10:21:00 fault codes: start 1 modules\n", ""))
    r = tool(tmp_path / "b")
    assert r.returncode == 1 and "replayed ['faults 1']" in r.stdout
    stopped = """10:00:01 fault codes: start 39 modules
10:00:05 fault codes: exit 130, 3 of 39 modules answered, 0 freeze frames read
10:05:00 fault codes: start 39 modules
10:05:20 fault codes: exit 0, 37 of 39 modules answered, 0 freeze frames read
10:05:20 fault codes: incomplete, missing 1A30 1012
10:16:00 fault codes: start 2 modules
10:16:04 fault codes: incomplete, missing 1012
10:27:00 fault codes: start 1 modules
10:27:04 fault codes: incomplete, missing 1012
10:27:04 fault codes: giving up on 1012 until the next drive or day"""
    write_logs(tmp_path / "c", [(t, "00", "0000", "far") for t in ("10:00:01", "10:05:00", "10:16:00", "10:27:00")], stopped)
    r = tool(tmp_path / "c")
    assert r.returncode == 0, r.stdout + r.stderr


# --- job queue ---------------------------------------------------------------------------------------
def at(got: list[tuple[int, str]], t: int) -> list[str]:
    return [x for when, x in got if when == t]


def test_a_queue_unit_comes_before_every_other_step_parked_and_moving() -> None:
    got = run(TYRES, FAULTS, f"start {T0}", f"moved {T0 - 20000}", gate(0, more="queue=prep"), gate(5), gate(60, "80"),
              gate(240, "80", more="queue=pass-1635"), gate(250, "80", more="queue=pass-1C01"), gate(260, "80"), gate(900), tyres=True)
    assert at(got, 0) == ["queue prep"] and at(got, 5) == ["faults 2"]  # the fault code read waits one gate, no longer
    assert at(got, 240) == ["queue pass-1635"] and at(got, 250) == ["queue pass-1C01"]  # the tyre snapshot was due at 240
    assert at(got, 260) == ["tyres-drive 1012 1675"]
    assert [x for _, x in got if x.startswith("queue")] == ["queue prep", "queue pass-1635", "queue pass-1C01"]


def test_a_queue_unit_does_not_use_up_a_suite_or_a_scan_slot() -> None:
    plain = run(gate(0), gate(60, "80"), gate(360, "80"), gate(660, "80"))
    queued = run(gate(0), gate(60, "80"), gate(360, "80", more="queue=pass-1635"), gate(365, "80"), gate(665, "80"))
    assert watches(queued) == watches(plain) == ["probe 300", "brake 300", "leads 300"]
    got = run(gate(0, more="queue=prep slot=1656:X"), gate(5, more="slot=1656:X"))
    assert at(got, 0) == ["queue prep"] and at(got, 5) == ["scan 1656:X"]


def test_a_runner_without_a_queue_has_no_queue_step(tmp_path: Path) -> None:
    files = f"TYRE_MODS=(); GATED=(); SCANS=(); MOVED_FILE={tmp_path}/moved; TYRE_PARKED_FILE={tmp_path}/done; KEYCARD_FLAG={tmp_path}/card; CEM_FLAG={tmp_path}/moved; "
    r = bash(files + 'touch "$MOVED_FILE"; date +%F >"$TYRE_PARKED_FILE"; tyre_reset; next_step 1; echo "$STEP"; next_step 0; echo "$STEP"; '
             'queue_due() { [[ $1 == "$WANT" ]]; }; WANT=1; next_step 1; echo "$STEP"; next_step 0; echo "$STEP"; WANT=0; next_step 0; echo "$STEP"')
    assert r.stdout.split() == ["idle", "drive", "queue", "drive", "queue"], r.stdout + r.stderr


def test_replay_of_logged_queue_units(tmp_path: Path) -> None:
    gates = [("10:00:01", "00", "0000", "far"), ("10:00:06", "00", "0000", "far"), ("10:05:00", "01", "1639", "far"), ("10:05:06", "01", "1639", "far")]
    log = """10:00:01 queue: start 20261220-095900-ladder-m/prep (before 1012 1675: fault code lists 1675, snapshot 1012; speed 0 km/h)
10:00:05 queue: end 20261220-095900-ladder-m/prep (exit 0 0)
10:05:00 queue: start 20261220-095900-ladder-m/pass-1012 (one snapshot pass of 1012 while moving; speed 80 km/h)
10:05:04 queue: end 20261220-095900-ladder-m/pass-1012 (exit 0)
10:05:06 suite choice: probe for 300s (speed 80 km/h)
10:05:06 watch probe: start (300s, 1601:E450)"""
    write_logs(tmp_path / "a", gates, log)
    r = tool(tmp_path / "a")
    assert r.returncode == 0 and "1 of 1 suite choices, 3 of 3 other decisions" in r.stdout, r.stdout + r.stderr
    write_logs(tmp_path / "b", gates, "\n".join(ln for ln in log.splitlines() if "pass-1012" not in ln))
    r = tool(tmp_path / "b")  # the runner chose a suite at 10:05:00 without logging it: the replay says so
    assert r.returncode == 1 and "10:05:00" in r.stdout, r.stdout + r.stderr


def test_a_queue_unit_is_replayed_without_the_name_of_its_job() -> None:
    assert sr.decision("queue: start 20261220-095900-ladder-m/pass-1635 (one snapshot pass of 1635 while moving; speed 80 km/h)") == "queue pass-1635"
    g = sr.Gate(sr.datetime(2026, 12, 20, 10, 0, 0), {"1201:D938": "00", "1631:D003": "0000"}, queue="prep")
    assert g.line(5, "far").endswith(" far queue=prep")


# --- 1301 ------------------------------------------------------------------------------------------
def test_slow_1301_reads_need_their_flag_and_30_s_and_end_in_park() -> None:
    moving = [gate(t, "10") for t in (60, 89, 90, 120, 150, 180)]
    got = [(t, x) for t, x in run("flag mob on", gate(0), *moving, gate(400), gate(500, "10")) if x.startswith("1301")]
    assert got == [*((t, "1301 drive read") for t in (60, 90, 120, 150, 180)), (400, "1301 drive reads end")]
    assert not [x for _, x in run(gate(0), *moving) if x.startswith("1301")]
    assert not [x for _, x in run("flag mob on", gate(0), *moving[:5], gate(400)) if x.endswith("end")]


def test_wide_1301_reads_shorten_the_watches_and_end_after_three_passes() -> None:
    assert watches(run("flag mobw on", gate(0), gate(60, "40"), gate(300, "10"))) == ["probe 120", "surround 120"]
    after = run("flag mobw on", "set MOBW_N 3", gate(0, "40"), gate(300), gate(400, "40"))
    assert watches(after) == ["probe 120", "probe 300"] and (300, "1301 slow reads end") in after
    assert not [x for _, x in run("flag mobw on", "set MOBW_N 2", gate(0, "40"), gate(300)) if x.endswith("end")]


def test_wide_1301_reads_end_only_when_the_same_four_miss_twice_running() -> None:
    """Scan ladder rung D: one missed answer asks the same four again; a second miss of the same four ends the reads."""
    def rule(*calls: str) -> list[str]:
        return bash("; ".join(f"{c}; echo $?" if c.startswith("mobw_missed") else c for c in calls)).stdout.split()
    a, b = "mobw_missed 'D05B D365 D91E D940'", "mobw_missed 'D943 D9FD D9FE D230'"
    assert rule(a) == ["0"]                                 # a first miss: ask again
    assert rule(a, a) == ["0", "1"]                         # the same four twice running: end
    assert rule(a, "mobw_answered", a) == ["0", "0"]        # answered in between: a first miss again
    assert rule(a, b, a) == ["0", "0", "0"]                 # another four in between is not "the same four twice running"
    assert rule(a, a, a) == ["0", "1", "0"]                 # after an end the count starts again
    assert rule(b, b) == ["0", "1"]
    none = "mobw_missed ''"
    assert rule(none, none) == ["0", "0"]                   # no DIDs named: never "the same four"
    assert rule(a, none, a) == ["0", "0", "1"]              # and it does not stand between two misses of the same four


def test_1301_is_refused_in_suites_and_its_two_hazards_in_the_slow_reads() -> None:
    assert bash("suites_ok 1601:E450 1012").returncode == 0
    assert bash("suites_ok 1601:E450 1301:EE00").returncode != 0 and bash("suites_ok 1301").returncode != 0
    assert bash("slow_reads_ok EE12 EE15").returncode == 0
    assert bash("slow_reads_ok EE12 EE13").returncode != 0 and bash("slow_reads_ok ee14").returncode != 0
    assert bash("slow_reads_ok 1301:EE13").returncode != 0 and bash("slow_reads_ok EE12,EE14").returncode != 0
    assert bash("slow_reads_ok EE14,EE15").returncode != 0


# --- drive plan ------------------------------------------------------------------------------------
def test_drive_plan_names_a_suite_no_drive_would_reach() -> None:
    rot = "ROT_FAST=(probe brake); ROT_MID=(probe rain brake); "
    ok = bash(rot + "DRIVE_REQUIRED=(probe brake); ROT_N=4; LAST_SPEED=1500; LAST_GPS=ab; drive_plan; echo $? $ROT_N $LAST_SPEED $LAST_GPS")
    assert ok.stdout == "drive plan: 40 km/h: probe rain brake; 90 km/h: probe brake; \n0 4 1500 ab\n", ok.stderr
    for zone in ("unset HOME_LL", "DEST_LL=", "DEST_LL='1,2'", "HOME_LL=1"):
        r = bash(rot + zone + "; DRIVE_REQUIRED=(probe); drive_plan; echo $?")
        assert "BAD POSITION in " in r.stdout and r.stdout.endswith("\n1\n"), zone
    bad = bash(rot + "DRIVE_REQUIRED=(probe rain); drive_plan; echo $?")
    assert bad.stdout == "drive plan: 40 km/h: probe rain brake; 90 km/h: probe brake; MISSING rain at 90 km/h; \n1\n"


# --- reading the logs ------------------------------------------------------------------------------
def write_logs(root: Path, gates: list[tuple[str, str, str, str]], log: str, plan: bool = True) -> None:
    """A made-up day as the gate watch and the runner log it. gates: time, gear, speed, position word."""
    day = root / "runs/2026-12-20"
    day.mkdir(parents=True)
    (root / "local/unattended").mkdir(parents=True)
    (root / "local/unattended/run.sh").write_text('HOME_LL="0 0"; DEST_LL="0 1"   # made up\n')
    lines = []
    for t, gear, speed, where in gates:
        reads = ("connected: 5 reads per pass", f"1201:D938 {gear}  [x]", f"1631:D003 {speed}", "1635:4802 4000", f"1011:FD50 {sr.position(where, speed)}")
        lines += [f"2026-12-20T{t}+00:00 {r}" for r in reads]
    (day / "watch-gate.log").write_text("\n".join(lines) + "\n")
    head = "drive plan: 40 km/h: probe rain; 90 km/h: probe leads; \n" if plan else ""
    body = "".join(f"2026-12-20 {ln}\n".replace("2026-12-20 drive plan", "drive plan") for ln in ("10:00:00 start (pid 1, gateway x, state y)", *log.strip().splitlines()))
    (day / "unattended.log").write_text(head + body)


def write_day(root: Path, choice: str = "probe for 300s (speed 80 km/h)", ran: str = "probe") -> None:
    gates = [("10:00:01", "00", "0000", "home"), ("10:05:00", "01", "0100", "home"), ("10:06:33", "01", "1639", "far"),
             ("10:11:36", "01", "0a00", "dest"), ("10:16:40", "00", "0000", "dest")]
    write_logs(root, gates, f"""10:00:02 scan 1601:X:0000-0FFF: start
10:05:01 suite choice: fast for 90s (speed 3 km/h)
10:05:01 watch fast: start (90s, 1601:E450)
10:06:33 suite choice: {choice}
10:06:33 watch {ran}: start (300s, 1601:E450)
10:11:37 suite choice: arrival for 300s (speed 36 km/h)
10:11:37 watch arrival: start (300s, 1601:E450)""")


def tool(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ROOT / "scripts/suite-replay.py"), "--root", str(root), *args], capture_output=True, text=True)


def test_replay_of_a_day_reports_what_differs(tmp_path: Path) -> None:
    write_day(tmp_path / "a")
    good = tool(tmp_path / "a")
    assert good.returncode == 0 and "2026-12-20: 3 of 3 suite choices, 4 of 4 other decisions reproduced" in good.stdout, good.stdout + good.stderr
    log = tmp_path / "a/runs/2026-12-20/unattended.log"
    log.write_text("".join(ln for ln in log.read_text().splitlines(True) if "10:06:33" not in ln))
    unlogged = tool(tmp_path / "a")
    assert unlogged.returncode == 1 and "2 of 2 suite choices" in unlogged.stdout and "10:06:33 logged [] replayed ['suite choice: probe" in unlogged.stdout
    write_day(tmp_path / "c", ran="leads")
    ran = tool(tmp_path / "c")
    assert ran.returncode == 1 and "logged ['watch leads 300'] replayed ['watch probe 300']" in ran.stdout
    write_day(tmp_path / "b", choice="leads for 300s (speed 80 km/h)")
    bad = tool(tmp_path / "b")
    assert bad.returncode == 1 and "2 of 3 suite choices" in bad.stdout and "10:06:33 logged ['suite choice: leads" in bad.stdout


def test_replay_follows_the_home_and_low_speed_lists(tmp_path: Path) -> None:
    write_logs(tmp_path, [("10:00:01", "00", "0000", "home"), ("10:01:00", "01", "0100", "home"), ("10:03:00", "01", "0100", "home"),
                          ("10:05:00", "01", "0100", "far"), ("10:09:00", "01", "0100", "far")],
               """10:01:00 suite choice: fast for 90s (speed 3 km/h)
10:02:31 rotation: home.fast had its turn
10:03:00 suite choice: wheels for 90s (speed 3 km/h)
10:04:31 rotation: home.wheels had its turn
10:05:00 suite choice: surround for 180s (speed 3 km/h)
10:08:01 rotation: slow.surround had its turn
10:09:00 suite choice: look for 180s (speed 3 km/h)""")
    log = tmp_path / "runs/2026-12-20/unattended.log"
    log.write_text(log.read_text().replace("leads; \n", "leads; goes on after the first 0; home: fast wheels; below 25 km/h: surround look; seconds: doors=120; \n"))
    r = tool(tmp_path)
    assert "4 of 4 suite choices" in r.stdout, r.stdout + r.stderr


def test_replay_runs_a_library_from_before_the_rotation(tmp_path: Path) -> None:
    old = tmp_path / "old.sh"
    text = (ROOT / "scripts/suite-choice.sh").read_text()
    a, b = text.index("declare -gA SUITE_AT"), text.index("longest_ago() {")
    old.write_text(text[:a] + "declare -A SUITE_AT=(); SUITE_KEY=\"\"; ROT_HEAD=1\n" + text[b:])
    r = subprocess.run(["bash", str(ROOT / "scripts/suite-replay.sh")], input="\n".join([*SETUP, f"start {T0}", gate(0), gate(60, "80")]) + "\n",
                       env={**os.environ, "SUITE_CHOICE": str(old)}, capture_output=True, text=True)
    assert "watch probe 300" in r.stdout and not r.stderr, r.stderr


def test_replay_follows_a_rotation_that_goes_on(tmp_path: Path) -> None:
    write_logs(tmp_path, [("10:00:01", "00", "0000", "far"), ("10:01:00", "01", "1639", "far"), ("10:06:03", "00", "0000", "far"), ("10:10:00", "01", "1639", "far")],
               """10:01:00 suite choice: probe for 120s (speed 80 km/h)
10:03:01 rotation: probe had its turn
10:10:00 suite choice: leads for 300s (speed 80 km/h)""")
    log = tmp_path / "runs/2026-12-20/unattended.log"
    log.write_text(log.read_text().replace("leads; \n", "leads; goes on after the first 0; home: fast; below 25 km/h: surround; seconds: doors=120 probe=120; \n"))
    r = tool(tmp_path)
    assert "2 of 2 suite choices" in r.stdout, r.stdout + r.stderr
    whole = log.read_text()
    log.write_text(whole.replace("10:03:01 rotation: probe had its turn", "10:03:01 watch probe: interrupted by stop"))
    r = tool(tmp_path)  # stopped early, though the next gate is minutes later: the replay follows the log and picks probe again
    assert "1 of 2 suite choices" in r.stdout and "replayed ['suite choice: probe" in r.stdout, r.stdout
    log.write_text(whole.replace("goes on after", "went on after"))
    assert "0 of 2 suite choices" in tool(tmp_path).stdout
    (tmp_path / "out").mkdir()
    log.write_text(log.read_text().replace("went on after", "goes on after"))
    assert "a fixture starts with an empty one" in tool(tmp_path, "--fixtures", str(tmp_path / "out"), "2026-12-20/10:01=x").stderr


def test_replay_of_a_wide_1301_pass_and_what_ends_the_slow_reads(tmp_path: Path) -> None:
    # Inside the wide pass the gate is read after every four DIDs; the suite is chosen from the last of those.
    write_logs(tmp_path, [("10:00:01", "00", "0000", "far"), ("10:01:00", "01", "1639", "far"), ("10:01:04", "01", "1639", "far"),
                          ("10:01:08", "01", "0100", "far"), ("10:03:20", "01", "1639", "far"), ("10:03:24", "00", "0000", "far"),
                          ("10:03:25", "00", "0000", "far"), ("10:20:00", "01", "1639", "far"), ("10:25:10", "01", "1639", "far"), ("10:30:20", "01", "1639", "far")],
               """10:01:00 1301 slow reads: from DID 1 of 94, full passes 0
10:01:09 1301 slow reads: full pass 1 done
10:01:09 suite choice: surround for 180s (speed 3 km/h)
10:01:09 watch surround: start (120s, 1601:E450)
10:03:20 1301 slow reads: from DID 1 of 94, full passes 1
10:03:24 1301 slow reads: parked at DID 4, rest later
10:20:01 1301 drive read 1: 4 of 4 answered
10:20:01 suite choice: probe for 300s (speed 80 km/h)
10:20:01 watch probe: start (300s, 1601:E450)
10:25:11 1301 drive reads: ended (exit 1, 3 of 4 answered)
10:25:11 suite choice: leads for 300s (speed 80 km/h)
10:25:11 watch leads: start (300s, 1601:E450)
10:30:21 suite choice: probe for 300s (speed 80 km/h)
10:30:21 watch probe: start (300s, 1601:E450)""")
    r = tool(tmp_path)
    assert r.returncode == 0 and "4 of 4 suite choices, 6 of 6 other decisions" in r.stdout, r.stdout + r.stderr


@pytest.mark.parametrize("end,secs", [("full pass 1 done", 120), ("ended (exit 1, 3 of 4 answered: D365)", 300)])
def test_replay_of_a_wide_1301_pass_at_the_last_gate(tmp_path: Path, end: str, secs: int) -> None:
    write_logs(tmp_path, [("10:00:01", "00", "0000", "far"), ("10:01:00", "01", "1639", "far"), ("10:01:04", "01", "1639", "far")],
               f"""10:01:00 1301 slow reads: from DID 1 of 94, full passes 0
10:01:05 1301 slow reads: {end}
10:01:05 suite choice: probe for 300s (speed 80 km/h)
10:01:05 watch probe: start ({secs}s, 1601:E450)""")
    r = tool(tmp_path)
    assert r.returncode == 0 and "1 of 1 suite choices, 1 of 1 other decisions" in r.stdout, r.stdout + r.stderr


WIDE = [("10:00:01", "00", "0000", "far"), ("10:01:00", "01", "1639", "far"), ("10:01:04", "01", "1639", "far")]


@pytest.mark.parametrize("extra,log", [
    # the tyre cut is reckoned from the end of the pass, not its start
    ([("10:04:01", "01", "1639", "far")], """10:00:01 tyre snapshot (parked): no record of the last drive; waiting 10800s
10:01:00 tyre snapshot: due in 180s
10:01:00 1301 slow reads: from DID 1 of 94, full passes 0
10:02:55 1301 slow reads: full pass 1 done
10:02:55 suite choice: probe for 300s (speed 80 km/h)
10:02:55 suite cut to 65s: tyre snapshot due
10:02:55 watch probe: start (65s, 1601:E450)
10:04:01 tyre snapshot (drive): start 1012 1675 (speed 80 km/h, last seen moving 0 min ago)"""),
    # the gate after four DIDs answered nothing, so it is not in the gate log
    ([], """10:01:00 1301 slow reads: from DID 1 of 94, full passes 0
10:01:30 1301 slow reads: ended (no speed from the gate after D05B D365)
10:01:30 suite choice: surround for 180s (speed 0 km/h)
10:01:30 watch surround: start (180s, 1601:E450)"""),
    # the runner was stopped inside the pass, and started again later
    ([("10:09:02", "01", "1639", "far")], """10:01:00 1301 slow reads: from DID 1 of 94, full passes 0
10:09:00 start (pid 2, gateway x, state y)
10:09:02 suite choice: probe for 300s (speed 80 km/h)
10:09:02 watch probe: start (300s, 1601:E450)"""),
    # the log ends inside the pass
    ([], """10:00:02 scan 1601:X:0000-0FFF: start
10:01:00 1301 slow reads: from DID 1 of 94, full passes 0"""),
    # Park at the last DIDs of a full pass: a suite is still chosen
    ([("10:01:08", "00", "0000", "far")], """10:01:00 1301 slow reads: from DID 93 of 94, full passes 0
10:01:08 1301 slow reads: parked at DID 96, rest later
10:01:08 1301 slow reads: full pass 1 done
10:01:08 suite choice: surround for 180s (speed 0 km/h)
10:01:08 watch surround: start (120s, 1601:E450)"""),
], ids=["tyre-cut", "silent-gate", "restart", "log-ends", "park-at-the-end"])
def test_replay_of_the_ways_a_wide_1301_pass_can_end(tmp_path: Path, extra: list[tuple[str, str, str, str]], log: str) -> None:
    if "pid 2" in log:  # every start writes its plan first
        log = log.replace("10:09:00 start", "10:08:59 stopped\ndrive plan: 40 km/h: probe rain; 90 km/h: probe leads; \n10:09:00 start")
    write_logs(tmp_path, WIDE + extra, log)
    r = tool(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr


def test_replay_of_tyre_snapshots_the_moving_scan_and_a_silent_gate(tmp_path: Path) -> None:
    write_logs(tmp_path, [("10:00:01", "00", "0000", "far"), ("10:03:00", "01", "0c00", "far"), ("10:06:02", "01", "0c00", "far"),
                          ("10:07:00", "01", "0c00", "far"), ("10:09:00", "01", "0c00", "far"), ("10:10:30", "01", "0c00", "far")],
               """10:00:01 tyre snapshot (parked): no record of the last drive; waiting 10800s
10:02:00 suite choice: surround for 180s (speed 0 km/h)
10:02:00 watch surround: start (180s, 1601:E450)
10:03:00 tyre snapshot: due in 180s
10:03:00 suite choice: probe for 300s (speed 43 km/h)
10:03:00 suite cut to 180s: tyre snapshot due
10:03:00 watch probe: start (179s, 1601:E450)
10:06:02 CEM scan while moving: start (once only, speed 43 km/h)
10:07:00 tyre snapshot (drive): start 1012 1675 (speed 43 km/h, last seen moving 0 min ago)
10:08:50 tyre snapshot (drive): incomplete, missing 1675
10:09:00 tyre snapshot (drive): start 1675 (speed 43 km/h, last seen moving 1 min ago)
10:10:00 tyre snapshot (drive): complete
10:10:30 suite choice: rain for 300s (speed 43 km/h)
10:10:30 watch rain: start (300s, 1601:E450)""")
    r = tool(tmp_path)
    assert r.returncode == 0 and "3 of 3 suite choices, 8 of 8 other decisions" in r.stdout, r.stdout + r.stderr


def test_gate_times_with_milliseconds(tmp_path: Path) -> None:
    write_day(tmp_path)
    log = tmp_path / "runs/2026-12-20/watch-gate.log"
    log.write_text(re.sub(r"(T\d\d:\d\d:\d\d)\+", r"\1.904+", log.read_text()))
    r = tool(tmp_path)
    assert r.returncode == 0 and "3 of 3 suite choices" in r.stdout, r.stdout + r.stderr


def test_a_replay_that_compares_nothing_fails(tmp_path: Path) -> None:
    write_day(tmp_path / "a")
    none = tool(tmp_path / "a", "2026-12-21")
    assert none.returncode == 1 and "nothing to compare on 2026-12-21" in none.stdout
    assert tool(tmp_path / "a", "2026-12-20", "2026-12-21").returncode == 1
    assert tool(tmp_path / "a", "--fixtures", str(tmp_path)).returncode == 2
    write_logs(tmp_path / "b", [("10:00:01", "00", "0000", "far")], "10:00:02 scan 1601:X:0000-0FFF: start", plan=False)
    plan = tool(tmp_path / "b")
    assert plan.returncode != 0 and "not compared: no drive plan" in plan.stdout


def test_a_fixture_counts_the_zone_the_car_was_parked_in(tmp_path: Path) -> None:
    gates = [("10:00:01", "00", "0000", "home"), ("10:04:00", "01", "1639", "far"), ("10:09:03", "01", "0a00", "dest"), ("10:14:06", "00", "0000", "dest")]
    write_logs(tmp_path, gates, "10:04:00 suite choice: probe for 300s (speed 80 km/h)\n10:09:03 suite choice: arrival for 300s (speed 36 km/h)")
    (tmp_path / "out").mkdir()
    r = tool(tmp_path, "--fixtures", str(tmp_path / "out"), "2026-12-20/10:04=x")
    assert r.returncode != 0 and "both zones" in r.stderr and not list((tmp_path / "out").iterdir())


def test_fixtures_from_a_day_leave_out_positions_and_refuse_both_zones(tmp_path: Path) -> None:
    write_day(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    both = tool(tmp_path, "--fixtures", str(out), "2026-12-20/10:05=x")
    assert both.returncode != 0 and "both zones" in both.stderr and not list(out.iterdir())
    part = tool(tmp_path, "--fixtures", str(out), "2026-12-20/10:05:1:4=x")  # leaving out the gates in one zone does not help
    assert part.returncode != 0 and "both zones" in part.stderr and not list(out.iterdir())


def test_a_fixture_from_a_day_leaves_out_what_would_identify_it(tmp_path: Path) -> None:
    write_logs(tmp_path, [("10:00:01", "00", "0000", "home"), ("10:05:00", "01", "0100", "home"), ("10:06:33", "01", "2800", "far"),
                          ("10:11:36", "00", "0000", "far")],
               """10:05:01 suite choice: fast for 90s (speed 3 km/h)
10:06:33 suite choice: probe for 300s (speed 144 km/h)""")
    out = tmp_path / "out"
    out.mkdir()
    assert tool(tmp_path, "--fixtures", str(out), "2026-12-20/10:05=all", "2026-12-20/10:05:1:3=part").returncode == 0
    for name, places in (("all", ["home", "home", "far", "far"]), ("part", ["far", "far", "far"])):
        text = (out / f"{name}.txt").read_text()
        assert "2026" not in text and sr.position("home", "0000") not in text and sr.check(text) == []
        assert "144" not in text and " 2800 " not in text and "probe for 300s (speed 110 km/h)" in text
        assert [ln.split()[5] for ln in text.splitlines() if ln.startswith("gate ")] == places
    times = [int(x) for x in re.findall(r"^gate (\d+)", text, re.M)]
    assert times[1] - times[0] == 600  # the part: made up, as the real time since the parked gate would tell how far that was


def test_the_gate_takes_the_position_from_the_log_of_a_real_watch(p4, sim, root, tmp_path):
    """The watch does not show a position; the runner needs it for the home and arrival zones."""
    sim.modules[0x1011] = {0xFD50: bytes.fromhex("0123456789abcdef0000")}
    out = p4("watch", "1011:FD50", "--passes", "1", "--show-first", "--baseline", "0", "--name", "gate-of-a-test")  # not "gate": in a checkout with runs/ mounted at /w that is a real one
    assert "0123456789abcdef" not in out and "[private]" in out
    f = tmp_path / "gate.out"
    f.write_text(out)
    r = bash(f"gate_read {f}; echo gps=$LAST_GPS; have_gps && echo fix")
    assert "gps=0123456789abcdef0000" in r.stdout and "fix" in r.stdout, r.stderr
    f.write_text(out.replace(f"-> {root}/", "-> /w/"))  # as the container prints it; the runner is in the repo on the host
    r = bash(f"cd {root}; gate_read {f}; echo gps=$LAST_GPS")
    assert "gps=0123456789abcdef0000" in r.stdout, r.stderr
    f.write_text(out.replace(" -> ", " -> /none"))
    r = bash(f"gate_read {f}; have_gps || echo nofix")
    assert "nofix" in r.stdout and "not in the watch log" in r.stderr
