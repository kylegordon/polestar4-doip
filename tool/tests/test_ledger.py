"""`p4 ledger`: marked tests, what was polled at their steps and what they still lack (offline)."""
import datetime
import json

import pytest

from p4doip import ledger, sources
from p4doip.cli import main

DAY = "2025-03-16"
PHONE = ("+44" + "7700" + "900123").encode().hex()      # an invented number, in parts for scripts/prepublish-check.sh
VENT = "1A11:D961"          # catalogued; its position is byte 1, a "settled" flag is byte 2


def at(secs, day=DAY):
    return (datetime.datetime.fromisoformat(day + "T20:00:00+00:00") + datetime.timedelta(seconds=secs)).isoformat()


def put(root, name, lines, day=DAY):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("".join(x + "\n" for x in lines))


def marks(root, points, day=DAY):
    put(root, "marks.jsonl", [json.dumps({"t": at(t, day), "mark": x}) for t, x in points], day)


def watch(root, dids, end, name="watch-a.log", day=DAY, reads=2, start=0):
    """A change-only log: {key: [(second, value), ...]}; a clock DID keeps it running to `end`."""
    lines = [(start, -1, "connected: %d reads per pass -> x" % reads), (start, 0, "1612:DD00 00"), (end, 0, "1612:DD00 CHANGE 00 -> 01")]
    for key, points in dids.items():
        last = None
        for t, v in points:
            lines.append((t, 1, "%s %s" % (key, v if last is None else "CHANGE %s -> %s" % (last, v))))
            last = v
    put(root, name, ["%s %s" % (at(t, day), x) for t, _, x in sorted(lines, key=lambda x: x[:2])], day)


def run(capsys, *argv):
    main(["ledger", *argv])
    return capsys.readouterr().out


def block(text, start):
    """The indented lines under the one that starts with `start`, that one included."""
    lines = text.splitlines()
    i = next(k for k, x in enumerate(lines) if x.strip().startswith(start))
    size = len(lines[i]) - len(lines[i].lstrip())
    out = [lines[i].strip()]
    for x in lines[i + 1:]:
        if len(x) - len(x.lstrip()) <= size:
            break
        out.append(x.strip())
    return out


# The passenger door-side vent through rounds 2 and 3 of 2026-12-20 (seconds from 20:31): marked after each round's step,
# and already on the left when round 2 asked for left.
ROUNDS = [(23, "vents round 2: ALL FOUR vents fully UP"), (56, "vents round 2: ALL FOUR vents fully DOWN"),
          (99, "vents round 2: ALL FOUR vents fully LEFT"), (139, "vents round 2: ALL FOUR vents fully RIGHT"),
          (173, "vents: PASSENGER LEFT (door-side) vent only, fully UP"), (210, "vents round 3: ALL FOUR vents fully UP"),
          (240, "vents round 3: ALL FOUR vents fully DOWN"), (268, "vents round 3: ALL FOUR vents fully LEFT"),
          (303, "vents round 3: ALL FOUR vents fully RIGHT"), (375, "vents watch stopped; owner tests done for now")]
POSITION = [(-600, "323221"), (12, "414121"), (127, "043720"), (134, "040421"), (264, "413120"), (271, "414121"), (293, "042a20"),
            (300, "040421"), (342, "323221")]


def vents(root):
    marks(root, ROUNDS)
    watch(root, {VENT: POSITION}, 360, reads=138, start=-600)


def test_the_vent_rounds_show_the_step_still_missing(root, capsys):
    vents(root)
    text = run(capsys, "--now")
    assert "vents: 9 step(s), 1 note(s), 1 DID(s) polled, 1 changed at a step" in text
    assert "marks taken as written after the step" in text and "note: vents watch stopped" in text
    got = block(run(capsys, "vents", VENT), VENT + " byte 1 ")
    assert got[0].endswith('lacks 1 more 04 -> 41, as at "vents round 3: ALL FOUR vents fully LEFT" (already there at 20:01:39, so no change)')
    assert got[1:4] == ["41 -> 04 at 2 step(s): 20:02:19, 20:05:03", "04 -> 41 at 1 step(s): 20:04:28", "32 -> 41 at 1 step(s): 20:00:23"]
    assert got[4] == "no change at 5 step(s); 1 change(s) at no step"


def test_the_missing_step_done_on_a_later_day_is_named_but_not_added(root, capsys):
    vents(root)
    later = "2025-03-20"
    marks(root, [(10, "venttest: vent RIGHT"), (30, "venttest: vent LEFT"), (50, "venttest: vent RIGHT"), (70, "venttest: vent LEFT")], later)
    watch(root, {VENT: [(0, "414121"), (12, "040421"), (32, "414121"), (52, "040421"), (72, "414121")]}, 200, day=later)
    assert "in other tests: 41 -> 04 at 2 step(s) (2025-03-20 venttest); 04 -> 41 at 2 step(s) (2025-03-20 venttest)" in run(capsys, "round 3", VENT)
    text = run(capsys, VENT)
    assert block(text, "2025-03-20 20:00:10")[2].endswith("both directions at 2 or more steps")
    before = run(capsys, VENT, "--until", DAY)
    assert "2025-03-20" not in before and "lacks 1 more 04 -> 41" in before
    listed = run(capsys, "--since", later).splitlines()
    assert len(listed) == 2 and " venttest: 4 step(s), 1 DID(s) polled, 1 changed at a step" in listed[1]


@pytest.mark.parametrize("lag,said", [(4, "before"), (-4, "after")])
def test_marks_before_and_after_the_step_give_the_same_count(root, capsys, lag, said):
    points = [(100, "seat on 1"), (140, "seat off 1"), (180, "seat on 2"), (220, "seat off 2")]
    marks(root, points)
    watch(root, {"1A01:4100": [(0, "00")] + [(t + lag, "01" if "on" in x else "00") for t, x in points]}, 400)
    text = run(capsys, "seat")
    assert "marks taken as written %s the step (%d changes nearer the mark before them, %d nearer the one after)" % ((said,) + ((4, 0) if lag > 0 else (0, 4))) in text
    assert block(text, "1A01:4100")[:3] == ["1A01:4100: both directions at 2 or more steps", "00 -> 01 at 2 step(s): 20:01:40, 20:03:00", "01 -> 00 at 2 step(s): 20:02:20, 20:03:40"]
    other = run(capsys, "seat", "--marks-written", "after" if lag > 0 else "before")
    assert block(other, "1A01:4100") != block(text, "1A01:4100")


def test_spoken_steps_are_written_before_the_step_whatever_the_votes_say(root, capsys):
    marks(root, [(100, "prompt step 1 round 1: Press the button: now"), (110, "prompt step 1 round 1: Press the button: release"),
                 (120, "prompt step 2 round 2: Press the button: now"), (130, "prompt step 2 round 2: Press the button: release")])
    watch(root, {"1A01:4100": [(0, "00"), (108, "01"), (117, "00"), (128, "01"), (137, "00")]}, 400)
    text = run(capsys, "press")
    assert "marks taken as written before the step (1 changes nearer the mark before them, 3 nearer the one after)" in text
    assert block(text, "1A01:4100")[1:3] == ["00 -> 01 at 2 step(s): 20:01:40, 20:02:00", "01 -> 00 at 2 step(s): 20:01:50, 20:02:10"]


def test_a_button_counts_once_each_way_per_press(root, capsys):
    marks(root, [(100, "horn 1"), (200, "horn 2"), (300, "lamp 1")])
    watch(root, {"1A01:4100": [(0, "00"), (102, "04"), (103, "00"), (203, "04"), (204, "00")]}, 500)
    got = block(run(capsys, "horn"), "1A01:4100")
    assert got == ["1A01:4100: both directions at 2 or more steps", "00 -> 04 at 2 step(s): 20:01:40, 20:03:20",
                   "04 -> 00 at 2 step(s): 20:01:40, 20:03:20", "no change at 1 step(s)"]


def test_a_position_reached_from_different_places_counts_by_the_words_of_the_step(root, capsys):
    marks(root, [(100, "flap UP (round 1)"), (200, "flap DOWN (round 1)"), (300, "flap UP (round 2)"), (400, "flap DOWN (round 2)")])
    watch(root, {"1A01:4100": [(0, "20"), (103, "0f"), (203, "5a"), (270, "33"), (303, "0f"), (370, "11"), (403, "5a")]}, 600)
    got = block(run(capsys, "flap"), "1A01:4100")
    assert got[0].endswith("both directions at 2 or more steps") and got[1:3] == ["to 5a at 2 step(s): 20:03:20, 20:06:40", "to 0f at 2 step(s): 20:01:40, 20:05:00"]


def test_a_number_goes_up_and_down_with_the_words_and_a_count_only_up(root, capsys):
    names = ["warmer", "colder"] * 3
    marks(root, [(100 * k + 100, "%s pass %d" % (x, k // 2 + 1)) for k, x in enumerate(names)])
    level = [(0, "40")] + [(100 * k + 105, v) for k, v in enumerate(["52", "31", "57", "2a", "5b", "22"])]
    count = [(0, "0100")] + [(100 * k + 105, "%04x" % (0x101 + k)) for k in range(6)]
    watch(root, {"1A01:4100": level, "1A01:4101": count}, 900)
    text = run(capsys, "warmer")
    assert block(text, "1A01:4100")[:3] == ["1A01:4100: both directions at 2 or more steps", "up at 3 step(s): 20:01:40, 20:05:00, 20:08:20", "down at 3 step(s): 20:03:20, 20:06:40, 20:10:00"]
    assert block(text, "1A01:4101 byte 1")[0] == "1A01:4101 byte 1: only rose, as a count does"


def test_steps_not_polled_not_answered_or_after_the_last_line_are_listed_as_not_read(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut"), (300, "lid open"), (400, "lid shut"), (500, "lid open")])
    lines = ["%s connected: 2 reads per pass -> x" % at(0), "%s 1A01:4100 00" % at(0), "%s 1A01:4100 CHANGE 00 -> 01" % at(103),
             "%s ERROR connection lost: x; reconnecting" % at(150), "%s connected: 2 reads per pass -> x" % at(250),
             "%s 1A01:4100 CHANGE 01 -> no response" % at(302), "%s 1A01:4100 CHANGE no response -> 01" % at(350),
             "%s 1A01:4100 CHANGE 01 -> 00" % at(403)]
    put(root, "watch-a.log", lines)
    got = block(run(capsys, "lid"), "1A01:4100")
    assert got[0].startswith("1A01:4100: lacks 1 more ") and got[-1] == "no change at 0 step(s); not read at 3: 20:03:20, 20:05:00, 20:08:20"


def test_a_field_that_flips_about_and_a_confirmed_one_are_only_counted(root, capsys):
    marks(root, [(100, "dome on"), (150, "dome off"), (200, "dome on"), (250, "dome off")])
    flips = [(t, "%02x" % (k % 2)) for k, t in enumerate(range(0, 400, 11))]
    watch(root, {"1A01:4100": flips, VENT: [(0, "414121"), (103, "040421"), (153, "414121"), (203, "040421"), (253, "414121")]}, 400)
    text = run(capsys, "dome")
    assert "Not listed (--all shows them): 1 already Confirmed, 1 flipping about at most steps" in text
    assert "1A01:4100: " not in text and "1A01:4100: " in run(capsys, "dome", "--all") and "vent_pass_left_lr (C): both" in run(capsys, "dome", "--all")


def test_marks_become_tests_by_time_and_by_the_word_they_open_with():
    marks_, tests = ledger.tests_of([(0, "belt pass 1: on"), (50, "belt pass 1: off"), (60, "owner: phone rang"), (70, "door: open"), (80, "door: shut"),
                                     (90, "belt: on"), (100, "lamp: once only"), (900, "belt: on"), (2000, "wipers fast"), (2010, "door: open")])
    assert [(t.name, t.first, t.last) for t in tests] == [("belt", 0, 6), ("belt", 7, 7), ("door", 8, 9)]
    assert [m.test for m in marks_] == [0] * 7 + [1, 2, 2]


@pytest.mark.parametrize("text,label", [
    ("vents round 2: ALL FOUR vents fully LEFT", "all four vents fully left"),
    ("prompt step 3 round 1: Fasten the driver's belt: now", "fasten the driver s belt"),
    ("prompt step 3 round 1: Press it: release", "press it release"),
    ("lv test: climate ON 2 (HA, 28 C, within the last 10 s); charging stays on", "climate on"),
    ("Owner 20:14:39: front fan manual speed 2", "front fan manual speed 2"),
    ("T-B2 climate OFF, target 16 (pass 2)", "t-b2 climate off target 16"),
])
def test_the_words_of_a_step_leave_out_rounds_times_and_remarks(text, label):
    assert ledger.label_of(ledger.split_mark(text)[1]) == label


@pytest.mark.parametrize("text,note", [
    ("vents watch stopped", True), ("T-B2 result C: start at 28", True), ("owner: no warnings, he says", True), ("srs: is it on?", True),
    ("buttons: step 1 WENT WRONG, do not count", True), ("venttest: vent fully DOWN; test done", False), ("charge STOP 1", False),
    ("prompt step 2: Ask for the baseline: now", False), ("v2l: owner pressed the stop button", False)])
def test_notes_are_not_steps(text, note):
    assert ledger.tests_of([(0.0, text)])[0][0].note is note


def test_private_dids_and_identifiers_in_marks_are_never_shown(root, capsys):
    vin = "LPS" + "ED3KA1RL0" + "12345"
    marks(root, [(100, "door open " + vin), (200, "door shut"), (300, "door open"), (400, "door shut")])
    flip = [(0, "11"), (103, "22"), (203, "11"), (303, "22"), (403, "11")]
    watch(root, {"1A01:F18C": flip, "1601:EFE8": flip, "1A01:ED20": flip, "1A01:4100": flip}, 600)
    for argv in (["door"], ["--all", "door"], [], ["--json"]):
        text = run(capsys, *argv)
        assert vin not in text and "F18C" not in text and "EFE8" not in text and "ED20" not in text and ("4100" in text or argv == [])
    with pytest.raises(SystemExit, match="private, never shown: 1A01:F18C"):
        main(["ledger", "1a01:f18c"])


def test_json_and_what_was_never_polled(root, capsys):
    vents(root)
    got = json.loads(run(capsys, "vents", "--json"))
    got = got["tests"]
    assert [t["name"] for t in got] == ["vents"] and got[0]["polled"] == [VENT] and got[0]["marks_written"] == "after"
    f = next(x for x in got[0]["fields"] if x["signal"] == "vent_pass_left_lr")
    assert {"from": "04", "to": "41", "steps": [7]} in f["changes"] and f["lacks"].startswith("lacks 1 more 04 -> 41")
    assert "polled at no mark: 1601:E37B" in run(capsys, "1601:E37B")
    assert run(capsys, "nothing like it").splitlines()[1:] == ["no test matches"]
    with pytest.raises(SystemExit, match="--until takes YYYY-MM-DD"):
        main(["ledger", "--until", "2025-02-30"])
    with pytest.raises(SystemExit, match="no run days in runs/ up to 2025-01-01"):
        main(["ledger", "--until", "2025-01-01"])


def test_old_logs_with_clock_times_only_and_two_logs_of_one_step(root, capsys):
    marks(root, [(100, "lamp on"), (200, "lamp off")])
    put(root, "watch-a.log", ["20:00:00 connected: 1 reads per pass", "20:00:00 1A01:4100 00", "20:01:43 1A01:4100 CHANGE 00 -> 01",
                              "20:03:22 1A01:4100 CHANGE 01 -> 00", "20:05:00 1A01:4100 noisy 00 -> 01"])
    watch(root, {"1A01:4100": [(0, "00"), (105, "01"), (205, "00")]}, 300, "watch-b.log")
    text = run(capsys, "1A01:4100")
    assert "00 -> 01 at 1 step(s): 20:01:40" in text and "01 -> 00 at 1 step(s): 20:03:20" in text


def test_the_first_evening_is_imported_and_its_undated_marks_find_it(root, capsys):
    reads = root / "local" / "reads"
    reads.mkdir(parents=True)
    (reads / "indicator-poll.log").write_text(
        "21:13:36 connected (0x1A01 DIDs 421B,4300 every 0.1s)\n21:13:36 421B 00000000\n21:13:36 4300 01\n21:13:51 421B CHANGE 00000000 -> ff00ff00\n"
        "21:14:20 421B CHANGE ff00ff00 -> 00000000\n21:14:50 4300 CHANGE 01 -> 00\nrubbish\n")
    (reads / "epb-status.log").write_text("20:48:35 connected (0x1601 DID 2B24 every 1.0s)\n20:48:35 00010000\n20:48:40 CHANGE 00010000 -> 00020000\n")
    (reads / "door-poll2.log").write_text("21:30:00 connected (243 reads per pass every 0.0s)\n21:30:00 1A01:F18C 01020304\n21:30:00 1A01:421E 00\n")
    main(["import-legacy"])
    out = capsys.readouterr().out
    assert "watch-legacy-indicator-poll.log: 6 lines, 1 not understood" in out
    day = root / "runs" / "2026-11-10"
    assert (day / "watch-legacy-epb-status.log").read_text() == "20:48:35 connected: 1 reads per pass\n20:48:35 1601:2B24 00010000\n20:48:40 1601:2B24 CHANGE 00010000 -> 00020000\n"
    assert "F18C" not in (day / "watch-legacy-door-poll2.log").read_text() and "connected: 243 reads" in (day / "watch-legacy-door-poll2.log").read_text()
    main(["import-legacy"])                                       # nothing new: the logs stay as they are
    assert "watch-legacy" not in capsys.readouterr().out
    marks(root, [(0, "drive")], "2026-11-11")
    (root / "local" / "session-log.md").write_text("- 21:14:09 user: LEFT indicator (21:13:51)\n- 21:14:27 user: left indicator stopped\n- 20:00:00 drive\n")
    text = run(capsys, "indicator", "--all")
    assert text.splitlines()[2].startswith("2026-11-10 21:14:09 to 21:14:27")
    assert "1A01:421B" in text and sources.load_marks(str(root), ["2026-11-10", "2026-11-11"]).log["undated"] == 0


# -- wrong counts found in review ---------------------------------------------
def test_the_marks_are_read_the_same_way_whichever_did_is_asked_for(root, capsys):
    """Two DIDs answer 3 s after each mark; a slow one, 13 s after it, must not turn the marks round when it is asked for alone."""
    marks(root, [(100, "belt: on"), (120, "belt: off"), (140, "belt: on"), (160, "belt: off")])
    flips = lambda d: [(0, "00"), (100 + d, "01"), (120 + d, "00"), (140 + d, "01"), (160 + d, "00")]    # noqa: E731
    watch(root, {"1A01:4100": flips(3), "1A01:4101": flips(3), "1A01:4102": flips(13)}, 300)
    for asked in ("belt", "1A01:4102"):
        got = " ".join(block(run(capsys, asked), "1A01:4102"))
        assert "both directions at 2 or more steps" in got and "lacks" not in got, asked


def test_a_value_that_falls_between_steps_is_no_count(root, capsys):
    marks(root, [(100, "heat ON"), (400, "heat ON")])
    watch(root, {"1A01:4100": [(0, "28"), (105, "34"), (250, "29"), (405, "37")]}, 600)
    assert "only rose" not in run(capsys, "1A01:4100")


def test_a_counter_and_a_switch_in_one_reply_stay_apart(root, capsys):
    marks(root, [(100, "lid: open"), (200, "lid: shut"), (300, "lid: open"), (400, "lid: shut")])
    watch(root, {"1A01:4100": [(0, "0000"), (105, "0101"), (205, "0002"), (305, "0103"), (405, "0004")]}, 600)
    text = run(capsys, "1A01:4100")
    assert "bytes 0, 1" not in text
    assert "both directions" in block(text, "1A01:4100 byte 0")[0] and "only rose" in block(text, "1A01:4100 byte 1")[0]


def test_a_value_first_read_after_the_gap_is_not_already_there(root, capsys):
    """Polling stops before the step and a new watch reads the value just before the mark: nobody saw it beforehand."""
    marks(root, [(100, "lid open"), (200, "lid shut"), (400, "lid open")])
    watch(root, {"1A01:4100": [(0, "00"), (97, "01"), (197, "00")]}, 300, name="watch-a.log")
    watch(root, {"1A01:4100": [(395, "01")]}, 600, name="watch-b.log", start=394)
    assert "already there" not in run(capsys, "1A01:4100", "--marks-written", "after")


def test_a_second_of_polling_after_a_step_shows_nothing(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut"), (300, "lid open")])
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in [
        (0, "connected: 2 reads per pass -> x"), (0, "1612:DD00 00"), (1, "1A01:4100 00"), (103, "1A01:4100 CHANGE 00 -> 01"),
        (203, "1A01:4100 CHANGE 01 -> 00"), (300, "1612:DD00 CHANGE 00 -> 01"), (301, "ERROR connection lost: x")]])
    got = " ".join(block(run(capsys, "1A01:4100", "--marks-written", "before"), "1A01:4100"))
    assert "not read at 1" in got


def test_a_signed_signal_rises_from_minus_to_plus():
    f = ledger.Field("1A01:4100", None, {"type": "s"}, "x")
    assert f.number("fe") == -2 and f.number("05") == 5


@pytest.mark.parametrize("text, note", [
    ("climate ON (HA confirmed)", False), ("charge session started", False), ("belt: driver ON, chime heard", False),
    ("wallbox stop requested", False), ("tests done for now", True)])
def test_steps_are_not_taken_for_notes(root, text, note):
    marks(root, [(100, text)])
    led = ledger.gather(str(root), [DAY], set())
    assert [m.note for m in led.marks] == [note]


# -- what is said when nothing can be shown -----------------------------------
def test_a_quiet_watch_is_perhaps_polled_and_not_never(root, capsys):
    marks(root, [(500, "lid open"), (520, "lid shut")])
    watch(root, {"1A01:4100": [(0, "00")]}, 300)
    text = run(capsys, "1A01:4100")
    assert "perhaps polled" in text and "polled at no mark" not in text and "no test matches" not in text


def test_now_names_a_newer_test_that_nothing_was_polled_at(root, capsys):
    vents(root)
    marks(root, [*ROUNDS, (3000, "boot: open"), (3020, "boot: shut")])
    text = run(capsys, "--now")
    assert "newer, with nothing shown to be polled" in text and "boot" in text


def test_a_did_that_never_answered_is_not_called_unchanged(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut")])
    watch(root, {"1A01:4100": [(0, "no response")]}, 300)
    text = run(capsys, "1A01:4100")
    assert "but no change at a step" not in text and "not read at any step" in text


def test_a_still_did_is_named_next_to_one_that_changed(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "01"), (203, "00")], "1A01:4101": [(0, "00")]}, 400)
    assert "no change at a step, in 1 test(s)" in (text := run(capsys, "1A01:4100", "1A01:4101")) and "(1A01:4101)" in text


def test_lines_not_understood_are_counted(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "01")]}, 400)
    with open(root / "runs" / DAY / "watch-a.log", "a") as f:
        f.write(at(401) + " 1A01:4100 CHANGE rubbish\n")
    with open(root / "runs" / DAY / "marks.jsonl", "a") as f:
        f.write("{half a line\n")
    text = run(capsys, "lid")
    assert "watch log lines not understood: 1" in text and "lines in marks.jsonl not understood: 1" in text


def test_identifiers_in_marks_and_values_are_not_shown(root, capsys):
    marks(root, [(100, "sent it to jane.doe@example.com"), (200, "lid open")])
    watch(root, {"1A01:4100": [(0, "00" * 13), (103, PHONE), (203, "00" * 13)]}, 400)
    for argv in (["1A01:4100"], ["lid", "--all"], ["lid", "--json"], ["1A01:4100", "--json"]):
        text = run(capsys, *argv)
        assert "jane" not in text and PHONE[:12] not in text and "1A01:4100 byte" not in text, argv
        assert not argv[-1].startswith("--json") or json.loads(text)["tests"][0]["fields"] == [], argv


def test_until_still_dates_the_log_by_later_marks(root, capsys):
    """The first evening has no marks.jsonl: only the marks of later days date its session log lines."""
    marks(root, [(0, "one")], "2025-03-17")
    watch(root, {"1A01:4100": [(0, "00"), (103, "01")]}, 400)
    (root / "local").mkdir(exist_ok=True)
    (root / "local" / "session-log.md").write_text("- 20:01:40 lid open\n- 20:00:00 one\n")
    text = run(capsys, "lid", "--until", DAY, "--all")
    assert " 0 with no date" in text and "lid open" in text and "1A01:4100" in text


# -- counts no other test holds down ------------------------------------------
def test_another_tests_steps_are_not_added(root, capsys):
    vents(root)
    marks(root, [(100, "vents: LEFT"), (200, "vents: RIGHT"), (300, "vents: LEFT")], "2025-03-20")
    watch(root, {VENT: [(0, "040421"), (103, "414121"), (203, "040421"), (303, "414121")]}, 500, day="2025-03-20")
    text = run(capsys, "round 3", VENT)
    assert "lacks 1 more 04 -> 41" in block(text, VENT + " byte 1")[0] and "in other tests" in text


def test_a_single_rise_still_lacks_its_repeat(root, capsys):
    marks(root, [(100, "lid open")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "01")]}, 300)
    got = block(run(capsys, "1A01:4100"), "1A01:4100")[0]
    assert "only rose" not in got and "lacks 1 more 00 -> 01" in got and "2 more 01 -> 00" in got


def test_words_after_which_it_went_both_ways_are_no_direction(root, capsys):
    marks(root, [(100, "dial: turned"), (200, "dial: turned"), (300, "dial: turned"), (400, "dial: turned")])
    watch(root, {"1A01:4100": [(0, "20"), (103, "31"), (203, "22"), (303, "33"), (403, "24")]}, 600)
    assert "both directions" not in block(run(capsys, "1A01:4100"), "1A01:4100")[0]


def test_what_changed_at_a_note_counts_for_no_step(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut"), (300, "watch started"), (400, "lid open")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "01"), (203, "00"), (303, "01"), (350, "00"), (403, "01")]}, 600)
    got = " ".join(block(run(capsys, "1A01:4100"), "1A01:4100"))
    assert "00 -> 01 at 2 step(s): 20:01:40, 20:06:40" in got and "; 2 change(s) at no step" in got  # at the note, and back again


def test_a_change_long_before_the_mark_is_at_no_step(root, capsys):
    marks(root, [(100, "lid open"), (400, "lid shut")])
    watch(root, {"1A01:4100": [(-100, "00"), (97, "01"), (320, "00")]}, 600, start=-100)
    got = " ".join(block(run(capsys, "1A01:4100", "--marks-written", "after"), "1A01:4100"))
    assert "00 -> 01 at 1 step(s)" in got and "01 -> 00 at" not in got and "1 change(s) at no step" in got


def test_a_restless_did_has_no_vote(root):
    marks(root, [(100, "lid: open"), (130, "lid: shut"), (160, "lid: open")])
    restless = [(0, "00")] + [(98 + n, "%02x" % (n % 2 + 1)) for n in range(0, 62)]
    watch(root, {"1A01:4100": [(0, "00"), (103, "01"), (133, "00"), (163, "01")], "1A01:4101": restless}, 400)
    led = ledger.gather(str(root), [DAY], set())
    assert led.votes == {0: (3, 0)} and led.way[0] == "after"


@pytest.mark.parametrize("full, sparse", [("watch-a.log", "watch-b.log"), ("watch-b.log", "watch-a.log")])
def test_the_log_that_saw_more_of_a_step_is_kept(root, full, sparse):
    marks(root, [(100, "button pressed")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "01"), (105, "00")]}, 400, name=full)
    watch(root, {"1A01:4100": [(0, "00")]}, 400, name=sparse)
    led = ledger.gather(str(root), [DAY], set(), "after")
    assert led.steps["1A01:4100"][0].path == ("00", "01", "00")


def test_a_step_held_at_another_value_is_not_already_there(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut"), (300, "lid open")])
    watch(root, {"1A01:4100": [(0, "20"), (103, "31"), (203, "05")]}, 600)
    got = " ".join(block(run(capsys, "1A01:4100"), "1A01:4100"))
    assert "already there" not in got and "not at 1 other(s) with the same words" in got


def test_a_change_of_one_byte_is_not_counted_for_another(root, capsys):
    marks(root, [(100, "lid: open"), (300, "lid: shut"), (500, "lid: open"), (700, "lid: shut")])
    watch(root, {"1A01:4100": [(0, "0009"), (103, "0109"), (230, "0105"), (303, "0005"), (503, "0105"), (703, "0005")]}, 900)
    text = run(capsys, "1A01:4100")
    assert "at no step" not in " ".join(block(text, "1A01:4100 byte 0"))


def test_bytes_that_moved_at_different_steps_are_two_lines(root, capsys):
    marks(root, [(100, "lid: open"), (200, "lid: shut"), (300, "belt: on"), (400, "belt: off")])
    watch(root, {"1A01:4100": [(0, "0000"), (103, "0100"), (203, "0000"), (303, "0001"), (403, "0000")]}, 600)
    text = run(capsys, "1A01:4100")
    assert block(text, "1A01:4100 byte 0") and block(text, "1A01:4100 byte 1")


# -- second review -------------------------------------------------------------
def test_bytes_with_stray_changes_do_not_hide_behind_a_clean_one(root, capsys):
    marks(root, [(100, "lid: open"), (300, "lid: shut"), (500, "lid: open"), (700, "lid: shut")])
    watch(root, {"1A01:4100": [(0, "0009"), (103, "0105"), (230, "0109"), (240, "0105"), (303, "0009"), (503, "0105"), (703, "0009")]}, 900)
    text = run(capsys, "1A01:4100")
    assert "bytes 0, 1" not in text and "2 change(s) at no step" in " ".join(block(text, "1A01:4100 byte 1"))


def test_marks_closer_than_a_pass_show_no_stillness(root, capsys):
    """700 reads take 35 s; the marks are 20 s apart."""
    marks(root, [(100, "lid: open"), (120, "lid: shut"), (140, "lid: open"), (160, "lid: shut")])
    watch(root, {"1A01:4100": [(0, "00"), (125, "01"), (145, "00"), (165, "01")]}, 600, reads=700)
    text = run(capsys, "1A01:4100", "--marks-written", "before")
    assert "no change at 0 step(s); not read at 1" in text and "one pass about 35 s" in text


def test_a_mark_just_after_the_last_line_is_perhaps_polled(root, capsys):
    marks(root, [(310, "lid open"), (340, "lid watch stopped")])
    watch(root, {"1A01:4100": [(0, "00")]}, 300)
    for argv in (["1A01:4100"], ["lid", "1A01:4100"]):
        text = run(capsys, *argv)
        assert "perhaps polled" in text and "polled at no mark" not in text and "no test matches" not in text, argv
    assert "perhaps polled" not in run(capsys, "1A01:4100", "--since", "2025-03-17")


def test_silent_dids_are_listed_with_the_reason(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut")])
    watch(root, {"1A01:4100": [(0, "no response")], "1A01:4101": [(0, "00")],
                 "1A01:4102": [(0, "00" * 13), (103, PHONE), (203, "00" * 13)]}, 400)
    text = run(capsys, "lid", "--all")
    assert "not read at any step (no answer, polling too short, or notes only): 1 DID(s): 1A01 4100" in text
    assert "no change at a step: 1 DID(s): 1A01 4101" in text and "reads as an identifier: 1 DID(s): 1A01 4102" in text
    assert "no change at a step" not in run(capsys, "1A01:4102")
    got = json.loads(run(capsys, "lid", "--json"))["tests"][0]
    assert (got["not_read"], got["no_change"], got["not_shown"]) == (["1A01:4100"], ["1A01:4101"], ["1A01:4102"])


def test_now_as_json_names_the_newer_test(root, capsys):
    vents(root)
    marks(root, [*ROUNDS, (3000, "boot: open"), (3020, "boot: shut")])
    got = json.loads(run(capsys, "--now", "--json"))
    assert [t["name"] for t in got["tests"]] == ["vents"] and [t["name"] for t in got["newer_with_nothing_polled"]] == ["boot"]


def test_a_fall_far_from_any_mark_is_no_count(root, capsys):
    marks(root, [(100, "heat ON"), (400, "heat ON")])
    watch(root, {"1A01:4100": [(0, "28"), (105, "34"), (200, "29"), (300, "35"), (405, "37")]}, 600)
    text = run(capsys, "1A01:4100")
    assert "only rose" not in text and "2 change(s) at no step" in text


def test_a_change_seen_before_polling_broke_off_still_counts(root, capsys):
    marks(root, [(100, "lid: open"), (200, "lid: shut"), (300, "lid: open"), (400, "lid: shut")])
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in [
        (0, "connected: 2 reads per pass -> x"), (0, "1612:DD00 00"), (1, "1A01:4100 00"), (103, "1A01:4100 CHANGE 00 -> 01"),
        (203, "1A01:4100 CHANGE 01 -> 00"), (303, "1A01:4100 CHANGE 00 -> 01"), (403, "1A01:4100 CHANGE 01 -> 00"),
        (440, "ERROR connection lost: x"), (455, "connected: 2 reads per pass -> x"), (600, "1612:DD00 CHANGE 00 -> 01")]])
    assert "both directions at 2 or more steps" in block(run(capsys, "1A01:4100"), "1A01:4100")[0]


def test_a_value_first_read_just_after_the_mark_is_not_already_there(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut"), (300, "lid open")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "01"), (203, "00")]}, 250)
    watch(root, {"1A01:4100": [(301, "01")]}, 600, name="watch-b.log", start=300)
    assert "already there" not in run(capsys, "1A01:4100")


@pytest.mark.parametrize("text", ["climate ON (HA confirmed; target 28 C)", "climate ON, HA confirmed"])
def test_a_remark_on_who_confirmed_a_step_does_not_make_it_a_note(root, text):
    marks(root, [(100, text)])
    assert [m.note for m in ledger.gather(str(root), [DAY], set()).marks] == [False]


# -- final review ---------------------------------------------------------------
BITS = "1A28:40A8"          # catalogued with one bit of byte 1


def test_a_change_in_bits_no_signal_names_is_shown(root, capsys):
    marks(root, [(100, "seat: back pressed"), (200, "seat: back released"), (300, "seat: back pressed"), (400, "seat: back released")])
    watch(root, {BITS: [(0, "0000"), (103, "0080"), (203, "0000"), (303, "0080"), (403, "0000")]}, 600)
    for argv in ([BITS], ["seat", "--all"]):
        text = run(capsys, *argv)
        assert "no change at a step" not in text, argv
        got = block(text, BITS + " byte 1, bits no signal names")
        assert got[0].endswith("both directions at 2 or more steps") and got[1].startswith("00 -> 80 at 2 step(s)"), argv


def test_a_reply_that_changes_length_is_not_called_unchanged(root, capsys):
    marks(root, [(100, "lid open"), (200, "lid shut")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "0001"), (203, "00")]}, 400)
    for argv in (["1A01:4100"], ["lid"]):
        text = run(capsys, *argv)
        assert "no change at a step" not in text and "in no field that can be compared" in text, argv


def test_now_with_a_did_the_newest_test_did_not_poll(root, capsys):
    vents(root)
    marks(root, [*ROUNDS, (3000, "boot: open"), (3020, "boot: shut")])
    watch(root, {"1A01:4200": [(2900, "00"), (3003, "01"), (3023, "00")]}, 3300, name="watch-b.log", start=2900)
    text = run(capsys, "--now", VENT)
    assert "newer, with none of the DIDs asked for shown to be polled" in text and "nothing shown to be polled" not in text and "0 DID(s) polled" not in text
    with pytest.raises(SystemExit, match="name DIDs with it"):
        main(["ledger", "vents", "--now"])


def test_time_between_two_tests_read_opposite_ways_is_halved(root, capsys):
    """The last spoken step answers 3 s after its mark; the next test is marked after its steps, from 35 s later on."""
    marks(root, [(100, "lid open: now"), (140, "lid open: now"), (175, "boot: open"), (215, "boot: shut"), (255, "boot: open")])
    watch(root, {"1A01:4100": [(0, "00"), (143, "01")], "1A01:4101": [(0, "00"), (172, "01"), (212, "00"), (252, "01")]}, 500)
    led = ledger.gather(str(root), [DAY], set())
    assert led.way == {0: "after", 1: "before"}
    assert [i for i, o in led.steps["1A01:4100"].items() if len(o.path) > 1] == [1]
    assert sorted(i for i, o in led.steps["1A01:4101"].items() if len(o.path) > 1) == [2, 3, 4]


def test_an_earlier_wide_watch_in_the_file_does_not_slow_a_later_one(root):
    marks(root, [(1090, "lid: shut"), (1120, "lid: open"), (1150, "lid: shut"), (1180, "lid: open")])
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in [
        (0, "connected: 700 reads per pass -> x"), (0, "1612:DD00 00"), (60, "1612:DD00 CHANGE 00 -> 01"),
        (900, "connected: 3 reads per pass -> x"), (900, "1612:DD00 01"), (901, "1A01:4100 01"), (1085, "1A01:4100 CHANGE 01 -> 00"),
        (1102, "1A01:4100 CHANGE 00 -> 01"), (1145, "1A01:4100 CHANGE 01 -> 00"), (1172, "1A01:4100 CHANGE 00 -> 01"),
        (1400, "1612:DD00 CHANGE 01 -> 00")]])
    led = ledger.gather(str(root), [DAY], set(), "before")
    assert {i: o.path for i, o in led.steps["1A01:4100"].items()} == {0: ("01", "00"), 1: ("00", "01"), 2: ("01", "00"), 3: ("00", "01")}


def test_a_clean_byte_is_not_hidden_behind_a_flickering_one(root, capsys):
    marks(root, [(100 + 20 * n, "mode: " + x) for n, x in enumerate(["eco", "comfort", "sport"] * 2)])
    states = {100 + 20 * n: v for n, v in enumerate(["01", "02", "03"] * 2)}
    points, mode = [(0, "0003")], "03"
    for t in range(80, 240):
        mode = states.get(t - 3, mode)
        points.append((t, ("01" if t // 2 % 2 else "00") + mode))
    watch(root, {"1A01:4100": [p for k, p in enumerate(points) if not k or p[1] != points[k - 1][1]]}, 400)
    for argv in (["--now"], ["mode", "--all"]):
        text = run(capsys, *argv)
        assert "bytes 0, 1" not in text and block(text, "1A01:4100 byte 1"), argv


@pytest.mark.parametrize("text, note", [
    ("driver door shut, confirmed on the screen", False), ("driver door shut, screen shows closed", False),
    ("owner says all doors are shut", True), ("lid open, no change seen", True), ("is the lid open?", True)])
def test_a_remark_after_the_step_leaves_it_a_step(root, text, note):
    marks(root, [(100, text)])
    assert [m.note for m in ledger.gather(str(root), [DAY], set()).marks] == [note]


def test_what_is_left_out_of_a_view_is_said(root, capsys):
    marks(root, [(100, "car: lid open"), (200, "car: boot open"), (300, "car: lid shut"), (400, "car: boot shut")])
    watch(root, {"1A01:4100": [(0, "00"), (203, "01"), (403, "00")], "1A01:4101": [(0, "00"), (170, "01"), (175, "00")]}, 600)
    text = run(capsys, "lid", "--marks-written", "before")
    assert "1 field(s) that changed only at steps without these words" in text
    assert "changed, but not at a step that was read: 1A01:4101 2 time(s)" in text
    assert "changed, but not at a step that was read: 1A01:4101 2 time(s)" in run(capsys, "1A01:4101", "--marks-written", "before")
    assert "not polled here: 1A01:4102" in run(capsys, "lid", "1A01:4100", "1A01:4102")


def test_every_step_with_a_change_is_accounted_for(root, capsys):
    gears = ["P", "R", "N", "D", "P", "N", "R", "D"]
    marks(root, [(100 + 30 * n, "gear: to " + g) for n, g in enumerate(gears)])
    watch(root, {"1A01:4100": [(0, "04")] + [(103 + 30 * n, "%02x" % "PRND".index(g)) for n, g in enumerate(gears)]}, 600)
    got = block(run(capsys, "1A01:4100"), "1A01:4100")
    told = sum(int(x.split(" step(s)")[0].split()[-1]) for x in got[1:] if "step(s)" in x and "in other tests" not in x)
    assert told >= 8


def test_two_logs_of_one_change_count_it_once_between_steps(root, capsys):
    marks(root, [(100, "lid open"), (300, "lid shut")])
    for name in ("watch-a.log", "watch-b.log"):
        watch(root, {"1A01:4100": [(0, "00"), (103, "01"), (200, "02"), (303, "00")]}, 600, name=name)
    assert "1 change(s) at no step" in run(capsys, "1A01:4100")


def test_until_lists_no_later_test_and_reads_no_later_log(root, capsys):
    vents(root)
    marks(root, [(100, "boot: open")], "2025-03-20")
    listed = run(capsys, "--until", DAY)
    assert "boot" not in listed and " vents: " in listed
    put(root, "watch-late.log", ["%s %s" % (at(t), x) for t, x in [(0, "connected: 2 reads per pass -> x"), (0, "1A01:4100 00"),
                                                                     (24, "1A01:4100 CHANGE 00 -> 01"), (400, "1A01:4100 CHANGE 01 -> 00")]], "2025-03-20")
    assert "polled at no mark: 1A01:4100" in run(capsys, "1A01:4100", "--until", DAY)
    assert "polled at no mark" not in run(capsys, "1A01:4100")


def test_old_logs_leave_out_dids_with_an_identifier_inside():
    from p4doip import store
    lines, bad = store.legacy_watch(["20:00:00 connected (0x1A01 DIDs ED20,440B,4100 every 1s)", "20:00:00 ED20 0102", "20:00:00 440B 0304", "20:00:00 4100 00"])
    assert not bad and any("4100" in x for x in lines) and not any(x in " ".join(lines) for x in ("ED20 ", "440B ", "0102", "0304"))


def test_a_step_taken_back_ends_the_one_before_it_and_counts_for_neither(root, capsys):
    on, off = "prompt step %d: Fasten the driver's belt", "prompt step %d: Unfasten the driver's belt"
    marks(root, [(100, on % 1 + ": now"), (130, off % 2 + ": now"), (150, on % 3 + ": now"), (158, on % 3 + ": WENT WRONG, do not count"), (190, off % 4 + ": now")])
    watch(root, {"1A01:4100": [(0, "00"), (102, "01"), (132, "00"), (152, "01"), (192, "00")]}, 400)
    got = " ".join(block(run(capsys, "1A01:4100"), "1A01:4100"))
    assert "01 -> 00 at 2 step(s): 20:02:10, 20:03:10 00 -> 01 at 1 step(s): 20:01:40" in got and "lacks 1 more 00 -> 01" in got


def test_the_vote_allows_for_the_time_a_pass_takes(root):
    """400 reads: a change is read up to 20 s after it was made, here 4 s before each mark."""
    marks(root, [(104, "vent LEFT"), (164, "vent RIGHT"), (224, "vent LEFT"), (284, "vent RIGHT")])
    watch(root, {"1A01:4100": [(0, "04"), (100, "41"), (167, "04"), (233, "41"), (284, "04")]}, 600, reads=400)
    led = ledger.gather(str(root), [DAY], set())
    assert led.way[0] == "before" and [i for i, o in led.steps["1A01:4100"].items() if len(o.path) > 1] == [0, 1, 2, 3]


@pytest.mark.parametrize("extra, held", [
    ([(103, "1A01:4100 CHANGE 00 -> 01"), (115, "1A01:4100 CHANGE 01 -> no response"), (116, "1A01:4100 CHANGE no response -> 01")], False),
    ([(103, "1A01:4100 CHANGE 00 -> 01"), (120, "connected: 2 reads per pass -> x"), (121, "1A01:4100 01")], False),
    ([(115, "1A01:4100 CHANGE 00 -> no response"), (116, "1A01:4100 CHANGE no response -> 00")], True)])
def test_a_failed_read_or_a_new_watch_after_the_change_keeps_the_step(root, extra, held):
    marks(root, [(100, "lid open")])
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in [(0, "connected: 2 reads per pass -> x"), (0, "1612:DD00 00"), (1, "1A01:4100 00"),
                                                                 *extra, (300, "1612:DD00 CHANGE 00 -> 01")]])
    steps = ledger.gather(str(root), [DAY], set(), "after").steps.get("1A01:4100", {})
    assert ({} if held else {0: ("00", "01")}) == {i: o.path for i, o in steps.items()}


def test_numbered_rounds_are_the_same_words_but_levels_are_not(root, capsys):
    marks(root, [(100, "seat fwd 1"), (200, "seat aft 1"), (300, "seat fwd 2"), (400, "seat aft 2")])
    watch(root, {"1A01:4100": [(0, "20"), (103, "58"), (203, "21"), (303, "5b"), (403, "1f")]}, 600)
    assert "both directions" in block(run(capsys, "1A01:4100"), "1A01:4100")[0]
    assert ledger._repeats(["heat 1", "heat 2", "heat 3"]) == ["heat 1", "heat 2", "heat 3"]
    assert ledger._repeats(["heat 3", "off", "heat 3", "fan 2"]) == ["heat 3", "off", "heat 3", "fan 2"]


@pytest.mark.parametrize("text, note", [
    ("climate ON - will check at 60 s", False), ("wallbox test 2 stop", False), ("climate ON confirmed", False), ("parking brake ON, screen shows P", False),
    ("lid shut, HA says closed", False), ("owner says all doors are shut", True),
    ("owner: confirmed, all doors shut", True), ("owner tests done for now", True), ("watch stopped", True)])
def test_a_step_with_a_plan_or_a_check_added_stays_a_step(root, text, note):
    marks(root, [(100, text)])
    assert [m.note for m in ledger.gather(str(root), [DAY], set()).marks] == [note]


def test_a_close_vote_says_so_and_a_clear_or_given_one_does_not(root, capsys):
    marks(root, [(100, "lid: open"), (200, "lid: shut")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "01"), (203, "00")], "1A01:4101": [(0, "00"), (97, "01"), (197, "00")]}, 400)
    assert "2 nearer the one after); a close vote" in run(capsys, "lid")
    assert "a close vote" not in run(capsys, "lid", "--marks-written", "before")
    watch(root, {"1A01:4102": [(0, "00"), (104, "01"), (204, "00")], "1A01:4103": [(0, "00"), (104, "01"), (204, "00")]}, 400, name="watch-b.log")
    assert "6 changes nearer the mark before them, 2 nearer the one after)\n" in run(capsys, "lid")


def test_levels_of_two_controls_are_not_rounds():
    levels = ["fan speed 1", "fan speed 2", "fan speed 3", "seat heat 1", "seat heat 2"]
    assert ledger._repeats(levels) == levels


def test_millisecond_stamps_and_pass_lines_read_the_same(root):
    """Watch logs since 2026-12-27 carry both."""
    marks(root, [(100, "lid open"), (200, "lid shut")])
    watch(root, {"1A01:4100": [(0, "00"), (103, "01"), (203, "00")]}, 300)
    path = root / "runs" / DAY / "watch-a.log"
    old = ledger.gather(str(root), [DAY], set())
    lines = [x.replace("+00:00 ", ".250+00:00 ", 1) for x in path.read_text().splitlines()]
    path.write_text("".join(x + "\n" for x in [*lines, at(300).replace("+", ".900+") + " pass 1: 0.200s, 2 answered, 0 failed"]))
    new = ledger.gather(str(root), [DAY], set())
    assert ledger._span(str(path))[1] - ledger._span(str(path))[0] == pytest.approx(300, abs=1)
    assert new.steps == old.steps and new.votes == old.votes and not new.unparsed


def paced(root, header, passes, points, end=200):
    """A watch whose pass takes `passes` seconds, with its pass lines, and one DID."""
    lines = [(0, header), (1, "1612:DD00 00"), (end, "1612:DD00 CHANGE 00 -> 01")]   # the clock shows it was polling to the end
    last = None
    for t, v in points:
        lines.append((t, "%s %s" % (VENT, v if last is None else "CHANGE %s -> %s" % (last, v))))
        last = v
    lines += [(t, "pass %d: %d.000s, 20 answered, 0 failed" % (n + 1, passes)) for n, t in enumerate(range(passes, end + 1, passes))]
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in sorted(lines, key=lambda x: x[0])])


STEPS = [(40, "vents: UP"), (100, "vents: LEFT"), (118, "vents: DOWN"), (190, "vents: RIGHT")]


def test_a_slowed_watch_is_judged_by_its_real_pass_length(root, capsys):
    """Moved at LEFT (100 s), read a pass later (119 s): LEFT must not count as a step at which nothing happened."""
    marks(root, STEPS)
    paced(root, "connected: 20 reads per pass, gap 1s, timeout 3s -> x", 20, [(2, "323221"), (119, "040421")], end=240)
    text = run(capsys, "vents", VENT)
    assert "slowest watch: one pass about 20 s" in text
    assert "not read at 1: 20:01:40" in text                # LEFT, and only LEFT


def test_a_step_in_the_one_long_pass_of_a_slowed_watch_is_not_read(root, capsys):
    """Passes of 11 s and one of 21 s (a read missed in it): moved at LEFT in that one, read at its end."""
    marks(root, STEPS)
    lines = [(0, "connected: 20 reads per pass, gap 0.5s, timeout 10s -> x"), (1, "1612:DD00 00"), (10, VENT + " 323221"),
             (119, VENT + " CHANGE 323221 -> 040421"), (240, "1612:DD00 CHANGE 00 -> 01")]
    ends = [(t, 11) for t in range(11, 110, 11)] + [(120, 21)] + [(t, 11) for t in range(131, 240, 11)]
    lines += [(t, "pass %d: %d.000s, 20 answered, 0 failed" % (n, s)) for n, (t, s) in enumerate(ends, 1)]
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in sorted(lines, key=lambda x: x[0])])
    assert "not read at 1: 20:01:40" in run(capsys, "vents", VENT)


def test_one_long_pass_long_after_the_steps_does_not_change_how_they_are_judged(root, capsys):
    """Passes of 1 s, steps read 2 s after their marks, and one pass of 31 s minutes later."""
    marks(root, [(40, "vents: UP"), (72, "vents: LEFT"), (104, "vents: DOWN"), (136, "vents: RIGHT")])
    points = [(2, "323221"), (74, "040421"), (138, "323221")]

    def text(long):
        last, lines = None, [(0, "connected: 20 reads per pass, gap 0.05s, timeout 3s -> x"), (1, "1612:DD00 00"), (650, "1612:DD00 CHANGE 00 -> 01")]
        for t, v in points:
            lines.append((t, "%s %s" % (VENT, v if last is None else "CHANGE %s -> %s" % (last, v))))
            last = v
        ends = [(t, 1) for t in range(1, 600)] + ([(631, 31)] if long else []) + [(t, 1) for t in range(632, 651)]
        lines += [(t, "pass %d: %d.000s, 20 answered, 0 failed" % (n, s)) for n, (t, s) in enumerate(ends, 1)]
        put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in sorted(lines, key=lambda x: x[0])])
        return run(capsys, "vents", VENT)
    assert text(True) == text(False) and "not read at" not in text(True)


def one_long(root, long_from, changes):
    """Passes of 1 s but for one of 31 s that begins at long_from, and one DID."""
    ends = [(t, 1) for t in range(1, long_from + 1)] + [(long_from + 31, 31)] + [(t, 1) for t in range(long_from + 32, 400)]
    lines = [(0, "connected: 20 reads per pass, gap 0.05s, timeout 3s -> x"), (1, "1612:DD00 00"), (1, "1612:D95B 00"), (399, "1612:DD00 CHANGE 00 -> 01")]
    lines += [(t, "1612:D95B CHANGE %s -> %s" % (a, b)) for t, a, b in changes]
    lines += [(t, "pass %d: %d.000s, 20 answered, 0 failed" % (n, s)) for n, (t, s) in enumerate(ends, 1)]
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in sorted(lines, key=lambda x: x[0])])


def paths(root):
    return {i: o.path for i, o in ledger.gather(str(root), [DAY], {"1612:D95B"}).steps.get("1612:D95B", {}).items()}


def test_a_change_read_late_in_a_long_pass_is_not_given_to_two_steps(root):
    marks(root, [(40, "vents: UP"), (100, "vents: LEFT"), (160, "vents: DOWN"), (220, "vents: RIGHT")])
    one_long(root, 30, [(55, "00", "01"), (158, "01", "02")])
    got = paths(root)
    assert got[0] == ("00", "01") and got.get(1) != ("00", "01")


def test_a_step_before_a_long_pass_is_not_called_unchanged(root):
    marks(root, [(40, "vents: UP"), (72, "vents: LEFT"), (104, "vents: DOWN"), (136, "vents: RIGHT")])
    one_long(root, 43, [(71, "00", "01")])
    assert paths(root).get(0) != ("00",)


def test_a_step_in_the_last_finished_pass_waits_for_the_longer_one_after_it(root):
    marks(root, [(150, "vents: UP"), (178, "vents: LEFT")])
    lines = [(0, "connected: 20 reads per pass, gap 0.05s, timeout 3s -> x"), (1, "1612:DD00 00"), (1, "1612:D95B 00")]
    lines += [(6 * n, "pass %d: 6.000s, 20 answered, 0 failed" % n) for n in range(1, 31)]
    lines += [(183, "1612:DD01 no response"), (210, "1612:D95B CHANGE 00 -> 01"), (215, "1612:DD02 no response")]
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in lines])
    led = ledger.gather(str(root), [DAY], {"1612:D95B"}, marks_are="before")
    assert led.steps["1612:D95B"][1].path == ("00", "01")


def test_a_log_that_ended_before_a_mark_does_not_set_its_pass(root):
    """A slow watch ended 5 s before a note; the change after it belongs to the next step, seen by an ordinary watch."""
    marks(root, [(105, "vents: note slow watch stopped"), (130, "vents: UP"), (160, "vents: DOWN")])
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in [
        (0, "connected: 20 reads per pass, gap 0.05s, timeout 3s -> x"), (1, "1612:DD00 00"), (40, "pass 1: 40.000s, 20 answered, 0 failed"),
        (80, "pass 2: 40.000s, 20 answered, 0 failed"), (100, "1612:DD00 CHANGE 00 -> 01")]])
    put(root, "watch-b.log", ["%s %s" % (at(t), x) for t, x in [
        (107, "connected: 20 reads per pass -> x"), (108, "1612:D95B 00"), (115, "1612:D95B CHANGE 00 -> 01"), (200, "1612:DD00 CHANGE 00 -> 01")]])
    led = ledger.gather(str(root), [DAY], {"1612:D95B"}, marks_are="before")
    t = sources.epoch(datetime.datetime.fromisoformat(at(115)))
    assert [ledger._covers(led, i, t) for i in range(3)] == [False, True, False]


def test_a_change_read_after_a_reconnect_belongs_to_the_mark_made_during_it(root):
    marks(root, [(40, "vents: UP"), (100, "vents: LEFT"), (400, "vents: DOWN")])
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in [
        (0, "connected: 600 reads per pass -> x"), (1, "1612:DD00 00"), (2, "1612:D95B 00"), (89, "1612:DD00 CHANGE 00 -> 01"),
        (90, "ERROR connection lost: x; reconnecting"), (115, "connected: 600 reads per pass -> x"), (122, "1612:D95B CHANGE 00 -> 01"),
        (500, "1612:DD00 CHANGE 01 -> 00")]])
    led = ledger.gather(str(root), [DAY], {"1612:D95B"}, marks_are="before")
    t = sources.epoch(datetime.datetime.fromisoformat(at(122)))
    assert led.steps["1612:D95B"][1].path == ("00", "01") and [ledger._covers(led, i, t) for i in range(3)] == [False, True, False]


def test_slow_passes_of_a_watch_that_pauses_between_them_are_no_sleep(root):
    lines, t = [(0, "connected: 60 reads per pass -> x"), (1, "1612:DD00 00")], 0
    for n in range(1, 36):
        secs = 1 if n <= 30 else 90
        t += secs + (5 if n > 1 else 0)
        lines.append((t, "pass %d: %d.000s, 30 answered, 30 failed" % (n, secs)))
    for late, want in ((0, ["connected"]), (200, ["connected", "stall", "resume"])):      # asleep for 200 s before the last pass line
        st = {}
        ledger.analysis.readings(["%s %s" % (at(t + late * (k == len(lines) - 1)), x) for k, (t, x) in enumerate(lines)],
                                 datetime.date.fromisoformat(DAY), st, utc=True)
        assert [b[1] for b in st["break_info"]] == want


def test_a_sleep_late_in_a_long_pass_is_still_a_sleep(root):
    """Asleep from 270 to 340 in a pass of 110 s awake: its seconds are as many as the silence, but the clock ran 70 s more."""
    lines = [(0, "connected: 20 reads per pass, gap 0.05s, timeout 3s -> x"), (1, "1612:DD00 00")]
    lines += [(6 * n, "pass %d: 6.000s, 20 answered, 0 failed" % n) for n in range(1, 31)]
    lines += [(t, "1612:DD%02X no response" % n) for n, t in enumerate((210, 240, 270, 341), 1)] + [(360, "pass 31: 110.000s, 10 answered, 10 failed")]
    st = {}
    ledger.analysis.readings(["%s %s" % (at(t), x) for t, x in lines], datetime.date.fromisoformat(DAY), st, utc=True)
    assert [b[1] for b in st["break_info"]] == ["connected", "stall", "resume"]


def test_a_module_that_stops_answering_does_not_end_a_slowed_watch(root):
    """60 passes of 6 s, then 20 of 101 s with half the reads missed: silent for over a minute each, but reading. A laptop asleep is still seen."""
    ends = [(6 * n, 6) for n in range(1, 61)] + [(360 + 101 * n, 101) for n in range(1, 21)]
    lines = [(0, "connected: 60 reads per pass, gap 0.05s, timeout 3s -> x"), (1, "1612:DD00 00"), (2, "1612:D95B 00"), (370, "1612:DD01 no response")]
    lines += [(t, "pass %d: %d.000s, 30 answered, 30 failed" % (n, s)) for n, (t, s) in enumerate(ends, 1)]

    def breaks(lines):
        st = {}
        ledger.analysis.readings(["%s %s" % (at(t), x) for t, x in sorted(lines, key=lambda x: x[0])], datetime.date.fromisoformat(DAY), st, utc=True)
        return [b[1] for b in st["break_info"]]
    assert breaks(lines) == ["connected"]
    assert breaks(lines + [(700, "1612:DD02 CHANGE 00 -> 01")]) == ["connected"]
    assert breaks([x for x in lines if x[0] < 800] + [(4400, "pass 81: 101.000s, 30 answered, 30 failed")]) == ["connected", "stall", "resume"]


@pytest.mark.parametrize("at_marks,long_end,long,change,step", [
    ((40, 80, 120, 160), 0, 0, 81, 1),            # no long pass: read within a pass of the second mark, so its step
    ((40, 80, 120, 160), 0, 0, 85, 2),
    ((40, 80, 120, 160), 62, 12, 85, 2),          # one long pass before the mark at 80, or after the one at 120
    ((40, 80, 120, 160), 146, 12, 85, 2),
    ((40, 80, 120, 160), 90, 12, 85, 1),          # the long pass the mark fell in: read late
    ((40, 400, 440, 480), 140, 40, 415, 2),       # minutes earlier
])
def test_a_change_belongs_to_one_step_wherever_a_long_pass_falls(root, at_marks, long_end, long, change, step):
    marks(root, list(zip(at_marks, ("vents: UP", "vents: LEFT", "vents: DOWN", "vents: RIGHT"))))
    ends = [(t, 2) for t in range(2, 600, 2) if not long_end - long < t <= long_end] + ([(long_end, long)] if long else [])
    lines = [(0, "connected: 20 reads per pass, gap 0.05s, timeout 3s -> x"), (1, "1612:DD00 00"), (1, "1612:D95B 00"), (change, "1612:D95B CHANGE 00 -> 01"),
             (599, "1612:DD00 CHANGE 00 -> 01")]
    lines += [(t, "pass %d: %d.000s, 20 answered, 0 failed" % (n, s)) for n, (t, s) in enumerate(sorted(ends), 1)]
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in sorted(lines, key=lambda x: x[0])])
    led = ledger.gather(str(root), [DAY], {"1612:D95B"}, marks_are="before")
    got = {i: o.path for i, o in led.steps["1612:D95B"].items()}
    assert [i for i, p in got.items() if len(p) > 1] == [step], got
    assert ledger._covers(led, step, change + sources.epoch(datetime.datetime.fromisoformat(at(0))))


def test_a_step_in_the_pass_a_slowed_watch_was_stopped_in_is_not_called_unchanged(root):
    marks(root, [(40, "vents: UP"), (72, "vents: LEFT")])
    lines = [(0, "connected: 20 reads per pass, gap 0.05s, timeout 3s -> x"), (1, "1612:DD00 00"), (1, "1612:D95B 00")]
    lines += [(t, "pass %d: 1.000s, 20 answered, 0 failed" % t) for t in range(1, 31)]
    lines += [(60, "1612:DD01 no response"), (90, "1612:DD00 CHANGE 00 -> 01")]
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in sorted(lines, key=lambda x: x[0])])
    assert paths(root).get(0) != ("00",)


def test_a_slowed_watch_stopped_in_its_first_pass_tested_nothing(root, capsys):
    marks(root, [(5, "vents: UP"), (20, "vents: LEFT")])
    put(root, "watch-a.log", ["%s %s" % (at(t), x) for t, x in [(0, "connected: 20 reads per pass, gap 0.5s, timeout 10s -> x"), (1, VENT + " 323221"),
                              (2, "1612:DD00 00"), (13, "1612:DD01 no response"), (24, "1612:DD02 no response"), (35, "1612:DD03 no response"), (46, "1612:DD04 no response")]])
    assert "no change at 2 step(s)" not in run(capsys, "vents", VENT)


def test_an_ordinary_watch_is_judged_as_before_whatever_its_pass_lines_say(root, capsys):
    marks(root, STEPS)
    paced(root, "connected: 20 reads per pass -> x", 20, [(2, "323221"), (119, "040421")])
    assert "slowest watch" not in run(capsys, "vents", VENT)


def test_the_pass_length_of_a_slowed_watch():
    from p4doip import analysis
    day = datetime.date.fromisoformat(DAY)
    head = at(0) + " connected: 20 reads per pass, gap 1s, timeout 3s -> x"
    st: dict = {}
    analysis.readings([head, at(1) + " 1612:DD00 00"], day, st, utc=True)
    assert [x for x in st["paced"].values()] == [21.0]                # no pass finished: by the gap
    st = {}
    rs = analysis.readings([head, at(1) + " 1612:DD00 00"] + [at(t) + " pass %d: %d.000s, 20 answered, 0 failed" % (n, s)
                            for n, (t, s) in enumerate([(20, 20), (41, 21), (71, 30)], 1)], day, st, utc=True)
    assert list(st["paced"].values()) == [30.0]
    assert sources._timeline(rs, st["break_info"], {"1612:DD00"}, st["paced"])[0].settle == 30
    assert sources._timeline(rs, st["break_info"], {"1612:DD00"})[0].settle == sources.SETTLED
    st = {}                                                            # stopped 50 s into its second pass, the module silent
    analysis.readings([head, at(1) + " 1612:DD00 00", at(20) + " pass 1: 20.000s, 20 answered, 0 failed", at(30) + " 1612:DD01 no response",
                       at(50) + " 1612:DD02 no response", at(70) + " 1612:DD03 no response"], day, st, utc=True)
    assert list(st["paced"].values()) == [50.0]
    for after in (" ERROR connection lost: x; reconnecting", " 1612:DD00 CHANGE 00 -> 01"):      # the laptop slept for two hours in the third pass
        st = {}
        analysis.readings([head, at(1) + " 1612:DD00 00", at(20) + " pass 1: 20.000s, 20 answered, 0 failed", at(40) + " pass 2: 20.000s, 20 answered, 0 failed",
                           at(45) + " 1612:DD01 00", at(7245) + after], day, st, utc=True)
        assert list(st["paced"].values()) == [20.0]
    st = {}         # and in the second, when one pass line is all there is to go by
    analysis.readings([head, at(1) + " 1612:DD00 00", at(20) + " pass 1: 20.000s, 20 answered, 0 failed", at(25) + " 1612:DD01 00",
                       at(7225) + " ERROR connection lost: x; reconnecting"], day, st, utc=True)
    assert list(st["paced"].values()) == [20.0]
    st = {}
    analysis.readings([at(0) + " connected: 20 reads per pass -> x", at(1) + " 1612:DD00 00"], day, st, utc=True)
    assert st["paced"] == {}
