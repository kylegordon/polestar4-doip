"""`p4 timein`, `p4 stepsize` and `p4 similar --identity` (offline). Every value here is made up."""
import datetime
import json
import os
import re

import pytest

from conftest import REPO
from p4doip import analysis, crosscheck, identity, privacy, store
from p4doip.cli import main

DAY = "2025-03-10"
A, B, X = "1601:AAAA", "1601:BBBB", "1601:CCCC"


def stamp(sec: int) -> str:
    return "%02d:%02d:%02d" % (10 + sec // 3600, sec // 60 % 60, sec % 60)


def build(root, logs=(), scans=()):
    """Write change-only watch logs and scans into a scratch run root.

    logs: (day, name, events); an event is (second, key, value) for a reading (the first of a key since the watch
    started is written as a first-pass line, later ones as CHANGE lines), (second, "connected") or (second, "error").
    A "connected" with no "error" before it is a new watch appended to the file: it logs every key afresh.
    scans: (day, module, did, hex data) as answered reads."""
    for day, name, events in logs:
        last: dict[str, str] = {}
        lines = []
        per_pass = len({ev[1] for ev in events if len(ev) == 3})  # as a real watch writes it: one read per DID
        stopped = False
        for ev in events:
            if ev[1] == "connected":
                if not stopped:
                    last = {}
                stopped = False
                lines.append("%s connected: %d reads per pass -> x" % (stamp(ev[0]), per_pass))
            elif ev[1] == "error":
                stopped = True
                lines.append("%s ERROR connection lost: x; reconnecting" % stamp(ev[0]))
            elif len(ev) == 2:  # a line the reader does not know
                lines.append("%s %s" % (stamp(ev[0]), ev[1]))
            else:
                sec, key, value = ev
                lines.append("%s %s %s" % (stamp(sec), key, value) if key not in last
                             else "%s %s CHANGE %s -> %s" % (stamp(sec), key, last[key], value))
                last[key] = value
        d = root / "runs" / day
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text("".join(line + "\n" for line in lines))
    for day, module, did, data in scans:
        (root / "runs" / day).mkdir(parents=True, exist_ok=True)
        store.append_jsonl(str(root / "runs" / day / ("scan-%s.jsonl" % module)),
                           {"tgt": module, "did": did, "status": "ok", "data": data})


def timein(capsys, *argv):
    main(["timein", A, "--by", B, "--json", *argv])
    res = json.loads(capsys.readouterr().out)
    return res, {tuple(r["states"]): r["seconds"] for r in res["rows"]}


# -- timein ------------------------------------------------------------------
def test_timein_counts_time_not_lines(root, capsys):
    events = [(0, A, "01"), (0, B, "01")] + [(s, A, "02" if s % 2 else "01") for s in range(1, 100)]
    events.insert(51, (50, B, "02"))  # after A's line of second 49
    build(root, [(DAY, "watch-a.log", events)])
    res, rows = timein(capsys)
    assert sum(s for (_, b), s in rows.items() if b == "01") == 50  # 100 lines of A, but B was 01 for 50 s
    assert sum(s for (_, b), s in rows.items() if b == "02") == 49
    assert res["total_seconds"] == 99 == sum(rows.values()) and res["unknown_seconds"] == 0 and res["logs"] == 1


def test_timein_a_baseline_line_proves_polling_up_to_its_time(root, capsys):
    # a quiet watch: first pass at second 0, nothing changes, the baseline ends at second 20
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (20, "baseline over: 0 noisy values hidden. Go.")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 20} and res["unparsed_lines"] == 0
    # before a new watch in the same file, the old values run to the baseline line, not to their own last line
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (20, "baseline over: 0 noisy values hidden. Go."),
                                       (50, "connected"), (50, A, "02"), (50, B, "02"), (60, X, "00")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 20, ("02", "02"): 10} and res["uncounted_seconds"]["gaps"] == 30


def test_timein_a_new_watch_after_an_error_starts_afresh(root, capsys):
    # ERROR at 10; a new watch connects at 60 and logs first-pass lines at 61 and 65: the old values do not carry over
    lines = ["00:00 %s 01", "00:00 %s 01", "00:10 ERROR connection lost: x; reconnecting", "01:00 connected: 2 reads per pass -> x",
             "01:01 %s 02", "01:05 %s 02", "01:20 %s 00"]
    keys = [A, B, None, None, A, B, X]
    d = root / "runs" / DAY
    d.mkdir(parents=True, exist_ok=True)
    (d / "watch-a.log").write_text("".join("10:%s\n" % (ln % k if k else ln) for ln, k in zip(lines, keys)))
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 10, ("02", "02"): 15} and res["uncounted_seconds"]["after_restart"] == 5
    # the same watch reconnecting logs CHANGE lines only, and keeps its values over the reconnect
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, "error"), (60, "connected"), (65, A, "02"), (80, X, "00")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 15, ("02", "01"): 15} and res["uncounted_seconds"]["gaps"] == 50


def test_timein_a_new_watch_whose_first_line_is_a_new_did_still_starts_afresh(root, capsys):
    lines = ["10:00:00 %s 01" % A, "10:00:00 %s 01" % B, "10:00:10 ERROR connection lost: x; reconnecting",
             "10:01:00 connected: 3 reads per pass -> x", "10:01:00 %s 05" % X, "10:01:05 %s 02" % A, "10:01:05 %s 09" % B,
             "10:01:20 %s CHANGE 05 -> 06" % X]
    d = root / "runs" / DAY
    d.mkdir(parents=True, exist_ok=True)
    (d / "watch-a.log").write_text("".join(ln + "\n" for ln in lines))
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 10, ("02", "09"): 15} and res["uncounted_seconds"]["after_restart"] == 5


def test_clock_follows_the_offset_across_a_clock_change():
    clock = analysis.Clock(datetime.date(2026, 3, 29), utc=True)
    a = clock("2026-03-29T00:59:00+00:00 x")
    b = clock("2026-03-29T02:00:10+01:00 x")  # 70 s later in UTC, after the clocks went forward
    assert (b - a).total_seconds() == 70 and a.tzinfo is None
    assert clock("2026-03-29T01:00:20Z x") - b == datetime.timedelta(seconds=10)
    wall = analysis.Clock(datetime.date(2026, 3, 29))  # the default keeps the wall time as written
    assert wall("2026-03-29T02:00:10+01:00 x") == datetime.datetime(2026, 3, 29, 2, 0, 10)
    assert wall("10:00:00 x") == datetime.datetime(2026, 3, 29, 10, 0, 0)
    assert clock("2026-03-29T10:00:00+99:00 x") is None and wall("25:00:00 x") is None  # not understood, no crash


def write_log(root, lines):
    d = root / "runs" / DAY
    d.mkdir(parents=True, exist_ok=True)
    (d / "watch-a.log").write_text("".join(ln + "\n" for ln in lines))


@pytest.mark.parametrize("lines, want", [
    # clocks go forward at 01:00 UTC: 15 minutes, not 75
    (["2027-03-28T00:50:00+00:00 %s 01" % A, "2027-03-28T00:50:00+00:00 %s 0a" % B,
      "2027-03-28T02:05:00+01:00 %s CHANGE 01 -> 02" % A, "2027-03-28T02:10:00+01:00 %s 00" % X],
     {("01", "0a"): 900, ("02", "0a"): 300}),
    # clocks go back at 01:00 UTC: the repeated hour is not lost
    (["2027-10-31T01:50:00+01:00 %s 01" % A, "2027-10-31T01:50:00+01:00 %s 0a" % B,
      "2027-10-31T01:20:00+00:00 %s CHANGE 01 -> 02" % A, "2027-10-31T01:55:00+00:00 %s 00" % X],
     {("01", "0a"): 1800, ("02", "0a"): 2100}),
])
def test_timein_keeps_true_durations_across_a_clock_change(root, capsys, lines, want):
    write_log(root, lines)
    res, rows = timein(capsys)
    assert rows == want and res["backward_steps"] == 0


def test_timein_a_resume_in_a_second_watch_of_the_same_file_keeps_its_values(root, capsys):
    # a named watch run again into the same file; its link drops during the first pass and it resumes
    write_log(root, ["10:00:00 connected: 2 reads per pass -> x", "10:00:00 %s 01" % A, "10:00:00 %s 0a" % B,
                     "10:00:10 %s CHANGE 01 -> 02" % A, "11:00:00 connected: 2 reads per pass -> x", "11:00:00 %s 03" % A,
                     "11:00:01 ERROR connection lost: x; reconnecting", "11:00:05 connected: 2 reads per pass -> x",
                     "11:00:05 %s 0b" % B, "11:10:05 %s CHANGE 0b -> 0c" % B, "11:20:05 %s CHANGE 0c -> 0d" % B])
    res, rows = timein(capsys)
    assert rows[("03", "0b")] == 600 and rows[("03", "0c")] == 600 and res["uncounted_seconds"]["gaps"] == 3590 + 4


def test_timein_a_new_watch_with_other_dids_after_an_error_does_not_inherit_values(root, capsys):
    write_log(root, ["10:00:00 connected: 2 reads per pass -> x", "10:00:00 %s 01" % A, "10:00:00 %s 0a" % B,
                     "10:00:10 ERROR connection lost: x; reconnecting", "10:01:00 connected: 1 reads per pass -> x",
                     "10:01:00 %s 05" % X, "10:01:30 %s CHANGE 05 -> 06" % X])
    res, rows = timein(capsys)
    assert rows == {("01", "0a"): 10} and res["uncounted_seconds"]["after_restart"] == 30


C2, C3, ERR = "connected: 2 reads per pass -> x", "connected: 3 reads per pass -> x", "ERROR connection lost: x; reconnecting"


@pytest.mark.parametrize("lines, restarts", [
    # a first-pass line of another DID the watch logged (not one of the keys) marks a new watch
    ([C3, "%s 01" % A, "%s 0a" % B, "%s 00" % X, ERR, C3, "%s 00" % X, "%s CHANGE 01 -> 02" % A], 1),
    # a baseline line between connected: and the first-pass lines does not end the look-ahead
    ([C2, "%s 01" % A, "%s 0a" % B, ERR, C2, "baseline: leave the car alone for 5s", "%s 02" % A, "%s 0b" % B], 1),
    # a resume is judged by its own segment, not by a later new watch's first-pass lines
    ([C2, "%s 01" % A, "%s 0a" % B, ERR, C2, "%s CHANGE 01 -> 02" % A, ERR, C2, "%s 03" % A, "%s 0c" % B], 1),
    # after a new watch (another count), its own count decides: the same count again with CHANGE lines is a resume
    ([C2, "%s 01" % A, "%s 0a" % B, ERR, C3, "%s 02" % A, "%s 0b" % B, "%s 00" % X, ERR, C3, "%s CHANGE 02 -> 03" % A], 1),
    # the count of a watch started without an ERROR before it is the one later reconnects are compared with
    ([C2, "%s 01" % A, "%s 0a" % B, C3, "%s 02" % A, "%s 0b" % B, "%s 00" % X, ERR, C3, "%s CHANGE 02 -> 03" % A], 1),
    # a new watch with the same count and none of the old DIDs, after its first pass was complete (sweep slots)
    ([C2, "%s 01" % A, "%s 0a" % B, ERR, C2, "1601:DDDD 77", "1601:EEEE 88"], 1),
    # a resume that finishes the first pass it lost to the error
    ([C3, "%s 01" % A, "%s 0a" % B, ERR, C3, "%s 00" % X], 0),
    # connected: lines without a count: only first-pass lines decide
    (["connected: x", "%s 01" % A, "%s 0a" % B, ERR, "connected: x", "%s CHANGE 01 -> 02" % A], 0),
    (["connected: x", "%s 01" % A, "%s 0a" % B, ERR, "connected: x", "%s 02" % A, "%s 0b" % B], 1),
])
def test_restart_or_resume_after_an_error(lines, restarts):
    stamped = ["10:00:%02d %s" % (i, ln) for i, ln in enumerate(lines)]
    st: dict = {}
    rs = analysis.readings(stamped, datetime.date(2026, 1, 1), st)
    events, _, _ = analysis.clock_events(rs, st["break_info"], {A, B})
    kinds = [k for _, k, _, _ in events if k in ("restart", "start")]
    assert kinds.count("restart") == restarts and len(kinds) == lines.count(ERR) + sum(
        1 for i, ln in enumerate(lines) if ln.startswith("connected") and i and lines[i - 1] != ERR)


def test_timein_lines_of_other_dids_move_the_clock(root, capsys):
    # X logged at 10, then A's line stamped 5: a backward step, and A's old value runs to 10
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, X, "00"), (5, A, "02"), (12, X, "01")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 10, ("02", "01"): 2} and res["backward_steps"] == 1


def test_timein_starts_when_every_did_has_a_value_and_ends_at_the_last_line(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (30, B, "01"), (40, A, "02"), (90, X, "00")])])
    res, rows = timein(capsys)
    # 0-30 s: B has no value yet. 40-90 s: the last line of the log (another DID's) ends the count.
    assert rows == {("01", "01"): 10, ("02", "01"): 50} and res["total_seconds"] == 60
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01")])])
    res, rows = timein(capsys)
    assert rows == {} and res["total_seconds"] == 0  # nothing says how long the watch ran after its last line


def test_timein_break_stops_the_clock_and_the_gap_counts_nowhere(root, capsys):
    body = [(0, A, "01"), (0, B, "01"), (10, "error"), (20, "connected"), (25, A, "02"), (30, B, "02")]
    build(root, [(DAY, "watch-a.log", body)])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 15, ("02", "01"): 5} and res["total_seconds"] == 20
    # the same log with no break: only the 10 s gap is added
    build(root, [(DAY, "watch-a.log", [e for e in body if len(e) == 3])])
    assert timein(capsys)[1] == {("01", "01"): 25, ("02", "01"): 5}
    # split at the break into two logs (the second logs every DID on its first pass): the same totals
    build(root, [(DAY, "watch-a.log", body[:3]),
                 (DAY, "watch-b.log", [(20, "connected"), (20, A, "01"), (20, B, "01"), (25, A, "02"), (30, B, "02")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 15, ("02", "01"): 5} and res["logs"] == 2


def test_timein_a_new_watch_in_the_same_file_ends_the_old_values_at_the_last_line(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, "connected"), (0, A, "01"), (0, B, "01"), (5, X, "00"),
                                       (60, "connected"), (60, A, "01"), (61, B, "02"), (70, A, "02")])])
    res, rows = timein(capsys)
    # 5-60 s: no line says the first watch was still polling. 60-61 s: the new watch has not read B yet.
    assert rows == {("01", "01"): 5, ("01", "02"): 9}
    assert res["uncounted_seconds"] == {"gaps": 55, "before_first": 0, "after_restart": 1}


def test_timein_failed_read_goes_to_unknown_not_the_old_value(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, A, "no response"), (15, A, "01"), (20, B, "02")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 15, ("unknown", "01"): 5}
    assert res["unknown_seconds"] == 5 and res["total_seconds"] == 20
    main(["timein", A, "--by", B])
    out = capsys.readouterr().out
    assert re.search(r"^unknown +01 +5 +1 +1 +0 +0$", out, re.M) and "total 20 s in 1 logs (5 s of it with a DID unknown)" in out
    assert "not a repeat test" in out and out.splitlines()[0].split() == [A, B, "seconds", "intervals", "days", "long", "long_s"]


def test_timein_skips_and_reports_a_log_without_one_of_the_dids(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, A, "02")]),
                 (DAY, "watch-b.log", [(0, A, "01"), (10, A, "02")]),
                 ("2025-03-11", "watch-c.log", [(0, A, "01"), (0, B, "01"), (7, A, "02")])])
    res, rows = timein(capsys)
    assert res["skipped"] == {B: 1} and res["logs"] == 2 and rows == {("01", "01"): 17}
    assert res["rows"][0]["days"] == 2 and res["rows"][0]["intervals"] == 2
    main(["timein", A, "--by", B, "--date", DAY])
    out = capsys.readouterr().out
    assert "1 logs skipped: no %s" % B in out and "total 10 s in 1 logs" in out
    assert timein(capsys, "--since", "2025-03-11")[1] == {("01", "01"): 7}


def test_timein_two_changes_in_one_second_keep_file_order(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (5, A, "02"), (5, A, "03"), (10, B, "02")])])
    assert timein(capsys)[1] == {("01", "01"): 5, ("03", "01"): 5}  # 02 was never current for a whole second


@pytest.mark.parametrize("raw,band", [(9, "<10"), (10, "10 to <80"), (11, "10 to <80"), (79, "10 to <80"),
                                      (80, ">=80"), (81, ">=80"), (0, "<10")])
def test_bands_put_an_edge_value_in_the_range_above(raw, band):
    bands = analysis.Bands([10, 80], crosscheck.transform({}))
    assert bands(bytes([raw])) == band


def test_close_band_edges_keep_distinct_labels():
    bands = analysis.Bands([100000.1, 100000.2, 100000.3], crosscheck.transform({}))
    assert len(set(bands.labels)) == 4 and "100000.1 to <100000.2" in bands.labels
    assert analysis.Bands([0.001, 10, 80], crosscheck.transform({})).labels[1] == "0.001 to <10"
    with pytest.raises(ValueError, match="too close"):
        analysis.Bands([1.0, 1.0 + 3e-16, 2.0], crosscheck.transform({}))


def test_timein_bands_and_scale_from_the_command_line(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "0000"), (10, B, "0013"), (20, B, "0014"), (30, B, "00a0"),
                                       (40, B, "0000"), (45, A, "02")])])
    res, rows = timein(capsys, "--bands", B + "=0.001,10,80", "--scale", B + "=0.5")
    # raw 0x13 = 19 -> 9.5 (under 10); 0x14 = 20 -> exactly 10; 0xa0 = 160 -> exactly 80
    assert rows == {("01", "<0.001"): 15, ("01", "0.001 to <10"): 10, ("01", "10 to <80"): 10, ("01", ">=80"): 10}
    assert [r["states"][1] for r in res["rows"]] == ["<0.001", "0.001 to <10", "10 to <80", ">=80"]  # range order
    assert sum(rows.values()) == res["total_seconds"] == 45
    for bad, why in ((["--bands", B + "=80,10"], "rising"), (["--bands", B + "=x"], "could not convert"),
                     (["--scale", B + "=2"], "needs --bands"), (["--bands", X + "=1"], "not one of the DIDs named"),
                     (["--bands", "nonsense"], "takes MOD:DID=VALUE")):
        with pytest.raises(SystemExit, match=why):
            main(["timein", A, "--by", B, *bad])


def test_timein_refuses_private_keys_and_bad_arguments(root):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, A, "02")])])
    with pytest.raises(SystemExit, match="never printed"):
        main(["timein", A, "--by", "1601:F18C"])
    with pytest.raises(SystemExit, match="never printed"):
        main(["timein", "1011:FD50", "--by", B])
    with pytest.raises(SystemExit, match="not MOD:DID"):
        main(["timein", "speed", "--by", B])
    with pytest.raises(SystemExit, match="named once"):
        main(["timein", A, "--by", A])
    with pytest.raises(SystemExit, match="no runs/"):
        main(["timein", A, "--by", B, "--date", "2025-01-01"])


def test_timein_groups_long_values_by_length(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "00" * 9), (10, B, "11" * 9), (20, A, "02")])])
    assert timein(capsys)[1] == {("01", "(9 bytes)"): 20}


# -- stepsize ----------------------------------------------------------------
def step(values, floor=None, skip=(), signed=False, **spec):
    return analysis.stepsize(values, crosscheck.word(spec), crosscheck.transform({"signed": signed}), floor, set(skip))


def test_stepsize_signed_is_the_callers_claim():
    assert crosscheck.transform({"signed": True})(b"\xff\xff") == -1
    assert crosscheck.transform({})(b"\xff\xff") == 65535
    vals = {"ffff": 2, "0003": 1}
    assert step(vals, signed=True)["step"] == 4 and step(vals, signed=True)["smallest_nonzero"] == [1, 3]
    assert step(vals)["step"] == 65532 and step(vals)["smallest_nonzero"] == [3, 65535]


@pytest.mark.parametrize("width", [1, 2, 4])
def test_stepsize_widths(width):
    res = step({(b"\x00" * (width - 1) + bytes([v])).hex(): 1 for v in (0, 10, 25, 40)})
    assert res["step"] == 5 and res["distinct"] == 4 and res["lines"] == 4 and res["zero_lines"] == 1
    assert res["smallest_nonzero"] == [10, 25, 40]


def test_stepsize_takes_one_word_out_of_a_longer_reply():
    vals = {"aaaa0006bbbbcccc": 1, "aaaa0009bbbbcccc": 3, "aaaa": 2, "aaaa00": 1}
    res = step(vals, byte=2, bytes=2)
    assert res["step"] == 3 and res["lines"] == 4 and res["skipped"]["short"] == 3  # short replies never decoded
    assert step(vals, byte=6, bytes=2)["step_note"] == "one value only"
    assert crosscheck.word({"byte": 2})(b"\x01\x02\x03") == b"\x03" and crosscheck.word({"byte": 3})(b"\x01\x02\x03") is None
    assert crosscheck.transform({"byte": 2, "bytes": 2})(bytes.fromhex("aaaa0006bbbb")) == 6
    with pytest.raises(ValueError):
        crosscheck.transform({"byte": 2, "bytes": 2})(b"\xaa\xaa\x00")


def test_stepsize_floor_at_under_and_over():
    res = step({"001d": 2, "001e": 5, "001f": 1, "0000": 4, "0064": 1}, floor=30)
    assert res["below_floor"] == {"floor": 30, "lines": 2, "values": [29]}  # 30 itself and zero are not below
    assert step({"ffe3": 1, "0064": 1}, floor=30, signed=True)["below_floor"]["values"] == [-29]
    assert step({"0064": 1})["below_floor"] is None


def test_stepsize_skips_sentinels_before_decoding_and_never_counts_failures_as_zero():
    vals = {"ffff": 3, "7fff": 1, "0004": 1, "0008": 1, "no response": 5, "NRC 22": 1}
    res = step(vals, skip={"ffff", "7fff"}, signed=True)
    assert res["skipped"] == {"failed": 6, "short": 0, "sentinel": 4}
    assert res["lines"] == 2 and res["zero_lines"] == 0 and res["step"] == 4 and res["smallest_nonzero"] == [4, 8]
    assert step(vals, signed=True)["smallest_nonzero"][0] == 1  # without --skip, ffff is -1


def test_a_sentinel_of_another_length_does_not_make_the_values_mixed():
    res = step({"05": 2, "0a": 1, "ffff": 4}, skip={"ffff"})
    assert res["mixed"] is False and res["skipped"]["sentinel"] == 4 and res["lines"] == 3 and res["step"] == 5
    assert res["word_lengths"] == {1: 3} and res["sentinels_seen"] == ["ffff"]


def test_stepsize_accepts_a_skip_word_found_only_as_a_sentinel(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "05"), (1, A, "ffff"), (2, A, "0a")])])
    main(["stepsize", A, "--skip", "ffff", "--json"])
    row = json.loads(capsys.readouterr().out)["keys"][0]
    assert row["skipped"]["sentinel"] == 1 and row["step"] == "5" and row["mixed"] is False
    with pytest.raises(SystemExit, match="no word of the DIDs named is that long"):
        main(["stepsize", A, "--skip", "ffffff"])


def test_stepsize_with_fewer_than_two_values():
    assert step({"0005": 7})["step"] is None and step({"0005": 7})["step_note"] == "one value only"
    assert step({"0000": 7})["step_note"] == "zeros only" and step({"0000": 7})["smallest_nonzero"] == []
    assert step({"no response": 2})["step_note"] == "no values" and step({})["lines"] == 0


def test_stepsize_command(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "0000"), (1, A, "0023"), (2, A, "0028"), (3, A, "ffff"), (4, A, "no response"),
                                       (5, A, "0005"), (0, B, "07")]),
                 ("2025-03-11", "watch-b.log", [(0, A, "0023")])])
    main(["stepsize", A.lower(), X, "1601:F18C", "--floor", "30", "--skip", "ffff"])
    out = capsys.readouterr().out
    assert "%s: 5 lines used (skipped: 1 failed, 1 sentinel); 4 distinct values; 1 lines at zero" % A in out
    assert "  smallest non-zero: 5, 35, 40" in out and "  common step: 5" in out
    assert "  non-zero below 30: 1 lines (values 5)" in out
    assert "%s: no readings\n" % X in out and "1601:F18C: private or carries an identifier" in out
    assert "not proof" in out and "caller's claim" in out
    main(["stepsize", A, B, "--bytes", "2", "--date", DAY, "--json"])
    res = json.loads(capsys.readouterr().out)
    a, b = res["keys"]
    assert a["lines"] == 5 and a["smallest_nonzero"] == ["5", "35", "40", "65535"] and a["step"] == "5"
    assert any("change-only" in n for n in res["notes"]) and any("not proof" in n for n in res["notes"])
    assert res["unparsed_lines"] == 0
    assert b["lines"] == 0 and b["skipped"]["short"] == 1 and b["readings"] == 1
    main(["stepsize", B, "--bytes", "2"])
    assert "%s: no readings used (skipped: 1 short)" % B in capsys.readouterr().out
    for bad, why in ((["--skip", "xyz"], "hex words"), (["--byte", "-1"], "counts from 0"), (["--bytes", "0"], "at least 1")):
        with pytest.raises(SystemExit, match=why):
            main(["stepsize", A, *bad])


# -- similar --identity --------------------------------------------------------
SERIAL, OTHER = "a1b2c3d4", "0e1f2a3b"   # made up
D1, D2 = "2025-03-10", "2025-03-11"


def didmap(root, modules: dict[str, list[str]], full=()):
    (root / "docs").mkdir(exist_ok=True)
    rows = ["module,did,status,length_bytes,nrc"] + ["%s,%s,ok,4," % (m, d) for m, dids in sorted(modules.items()) for d in dids]
    (root / "docs" / "did-map.csv").write_text("\n".join(rows) + "\n")
    cov = ["module,dids_tried,dids_answering,refused"] + [
        "%s,%d,%d,0" % (m, 65536 if m in full else 512, len(dids)) for m, dids in sorted(modules.items())]
    (root / "docs" / "coverage.csv").write_text("\n".join(cov) + "\n")


def identity_pairs(capsys, *argv):
    main(["similar", "--identity", "--json", *argv])
    cap = capsys.readouterr()
    res = json.loads(cap.out)
    return res, {(p["a"], p["b"]): p for p in res["pairs"]}, cap.out + cap.err


TWINS = {m: ["F18C", "ED20", "D001", "D002"] for m in ("1A01", "1A02", "1A03", "1A04", "1A05", "1A06", "1A07", "1A08")}


def publish_patterns():
    with open(os.path.join(REPO, "scripts", "patterns.txt")) as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


def verdicts(found):
    return {name: v["verdict"] for name, v in found.items()}


def no_serial(text):
    for s in (SERIAL, OTHER):
        assert s not in text.lower()


def test_identity_serial_verdicts_never_show_the_serial(root, capsys):
    didmap(root, TWINS, full=("1A01", "1A02"))
    build(root, scans=[(D1, "1A01", "F18C", SERIAL), (D1, "1A02", "F18C", SERIAL.upper()),
                       (D1, "1A03", "F18C", OTHER), (D1, "1A04", "F18C", "00000000"), (D1, "1A05", "F18C", "00000000"),
                       (D1, "1A06", "F18C", "99999999"), (D1, "1A07", "F18C", "99999999"), (D1, "1A08", "F18C", "12345678")])
    res, pairs, text = identity_pairs(capsys)
    no_serial(text)
    verdict = {k: p["serial"]["F18C"]["verdict"] for k, p in pairs.items()}
    assert pairs[("1A01", "1A02")]["serial"]["F18C"]["day"] == D1
    assert verdict[("1A01", "1A02")] == "equal" and verdict[("1A01", "1A03")] == "different"
    assert verdict[("1A04", "1A05")] == "masked" and verdict[("1A01", "1A04")] == "masked"  # zeros: never "equal"
    assert verdict[("1A06", "1A07")] == "placeholder"
    assert verdict[("1A07", "1A08")] == "not comparable"  # two different fillers
    assert verdict[("1A01", "1A06")] == "not comparable"  # a filler against a real value
    assert all(p["serial"]["copy in ED20"] == {"verdict": "not read", "day": None} for p in pairs.values())
    assert res["modules"] == 8 and res["full_scans"] == 2 and res["modules_with_scans"] == 8 and res["scan_days"] == 1
    assert any("one source" in n for n in res["notes"]) and any("same machine" in n for n in res["notes"])
    main(["similar", "--identity"])
    cap = capsys.readouterr()
    no_serial(cap.out + cap.err)
    assert "1A01+1A02  overlap 1.00  4 shared, 0 rare" in cap.out
    assert "  serial: F18C equal (%s); copy in ED20 not read; copy in EDA0 not read" % D1 in cap.out
    assert "8 modules with answered DIDs in docs/did-map.csv (0 more left out: none answered), 2 with a full scan" in cap.out
    assert "scan records for 8 of them over 1 run days" in cap.out and "depends on how much" in cap.out
    assert "one source, not a second measurement" in cap.out and "only as good as that day's masking" in cap.out
    for out in (cap.out, text):  # nothing an identifier mask or the publish patterns would touch
        assert privacy.mask(out) == out
        pats = publish_patterns()
        assert len(pats) > 5
        for pat in pats:
            assert not re.search(pat, out, re.I | re.M), pat


@pytest.mark.parametrize("a,b,want", [
    (SERIAL, SERIAL, "equal"), (SERIAL, OTHER, "different"), ("00000000", "00000000", "masked"),
    (SERIAL, "00000000", "masked"), ("99999999", "99999999", "placeholder"), ("12345678", "12345678", "placeholder"),
    ("ffffffff", "ffffffff", "placeholder"), ("99999999", "12345678", "not comparable"),
    (SERIAL, "12345678", "not comparable"), (SERIAL, None, "not comparable"), (SERIAL, "", "not comparable"),
    (SERIAL, "zz", "not comparable"),
])
def test_serial_verdict_words(a, b, want):
    assert identity.serial_verdict(a, b) == want == identity.serial_verdict(b, a)
    assert want in identity.VERDICTS


def test_embedded_copy_is_read_from_its_field_only():
    block = "f1aa" + "ab" * 8 + "f18c%s"
    assert identity.embedded_verdict(block % SERIAL, "f18c%s" % SERIAL + "f12a" + "cd" * 7) == "equal"
    assert identity.embedded_verdict(block % SERIAL, block % OTHER) == "different"
    assert identity.embedded_verdict(block % "00000000", block % "00000000") == "masked"
    assert identity.embedded_verdict(block % "12345678", block % "12345678") == "placeholder"
    # a block that does not parse is never searched for the tag, whatever it holds
    for bad in ("aabbccddeeff0a0b", "0102f18c%s0304" % SERIAL, "aabbccf18c%sdd" % SERIAL, "f1aa" + "ab" * 8 + "f18c" + SERIAL[:6],
                "f1a0" + "f18c" + SERIAL + "0506" + "9999aa"):
        assert identity.embedded_verdict(block % SERIAL, bad) == "unreadable"
        assert identity.embedded_verdict(bad, bad) == "unreadable"


def test_embedded_copy_verdicts_on_values_as_stored(tmp_path, monkeypatch):
    """The copies as privacy.mask_embedded writes them: a stand-in block still parses, stand-ins under one key keep
    equal and different, and the zeros written without a key are masked, never equal."""
    monkeypatch.setenv("P4_ROOT", str(tmp_path))  # no install key in this tree
    def stored(serial, key):
        return privacy.mask_embedded(0xED20, bytes.fromhex("f1aa" + "ab" * 8 + "f18c" + serial), key).hex()
    key = b"k" * 32
    assert stored(SERIAL, key) != stored(SERIAL, None)  # the stand-in path ran
    assert identity.embedded_verdict(stored(SERIAL, key), stored(SERIAL, key)) == "equal"
    assert identity.embedded_verdict(stored(SERIAL, key), stored(OTHER, key)) == "different"
    assert identity.embedded_verdict(stored(SERIAL, None), stored(SERIAL, None)) == "masked"
    assert identity.embedded_verdict(stored(SERIAL, key), stored(SERIAL, None)) == "masked"
    # a filler stored under another key is not recognised: there is no key in this test's tree
    assert identity.embedded_verdict(stored("99999999", key), stored("99999999", key)) == "equal"


def test_a_damaged_key_is_warned_about_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("P4_ROOT", str(tmp_path))
    monkeypatch.setattr(identity, "_key_warned", set())
    (tmp_path / "local").mkdir()
    (tmp_path / "local" / "privacy-key").write_text("not a key\n")
    block = "f1aa" + "ab" * 8 + "f18c" + SERIAL
    for _ in range(2):
        assert identity.embedded_verdict(block, block) == "equal"
    err = capsys.readouterr().err
    assert err.count("warning:") == 1 and "not a 64-digit hex key" in err and SERIAL not in err


def test_filler_stored_as_a_stand_in_is_still_a_filler(tmp_path, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(tmp_path))

    def stored(serial):  # as a scan writes it, under this install's key (made on first use)
        return privacy.stored_value(0xED20, bytes.fromhex("f1aa" + "ab" * 8 + "f18c" + serial))
    assert "99999999" not in stored("99999999")
    assert identity.embedded_verdict(stored("99999999"), stored("99999999")) == "placeholder"
    assert identity.embedded_verdict(stored("12345678"), stored("12345678")) == "placeholder"
    assert identity.embedded_verdict(stored("99999999"), stored("12345678")) == "not comparable"
    assert identity.embedded_verdict(stored("99999999"), stored(SERIAL)) == "not comparable"
    assert identity.embedded_verdict(stored(SERIAL), stored(SERIAL)) == "equal"
    assert identity.embedded_verdict(stored(SERIAL), stored(OTHER)) == "different"
    assert len(identity._fillers(4)) == 25 and all(identity._kind(f) == "placeholder" for f in identity._fillers(4) if any(f))


def test_identity_compares_within_one_day_only(root, capsys):
    mods = {m: ["F18C", "ED20", "EDA0", "D001"] for m in ("1A01", "1A02", "1A03", "1A04")}
    mods["1A09"] = ["F18C", "ED20", "E001", "E002", "E003", "E004", "E005", "E006"]
    didmap(root, mods)
    block = "f1aa" + "ab" * 8 + "f18c%s"
    build(root, scans=[
        # 1A01/1A02: the same value, but never on one day
        (D1, "1A01", "F18C", SERIAL), (D2, "1A02", "F18C", SERIAL),
        # 1A03/1A04: equal on the first day, stored as zeros on the second: the unmasked day decides
        (D1, "1A03", "F18C", OTHER), (D1, "1A04", "F18C", OTHER), (D2, "1A03", "F18C", "00000000"), (D2, "1A04", "F18C", "00000000"),
        # the copy in ED20: 1A01 and 1A09 equal on the second day; a different stand-in on the first day is ignored
        (D1, "1A01", "ED20", block % OTHER), (D2, "1A01", "ED20", block % SERIAL), (D2, "1A09", "ED20", block % SERIAL),
        (D2, "1A03", "EDA0", block % SERIAL), (D2, "1A04", "EDA0", block % OTHER)])
    res, pairs, text = identity_pairs(capsys)
    no_serial(text)
    assert pairs[("1A01", "1A02")]["serial"]["F18C"] == {"verdict": "not comparable", "day": None}
    assert verdicts(pairs[("1A03", "1A04")]["serial"]) == {"F18C": "equal", "copy in ED20": "not read", "copy in EDA0": "different"}
    assert pairs[("1A03", "1A04")]["serial"]["F18C"]["day"] == D1
    # 1A01/1A09 overlap is far below --min-shared, but an equal serial lists the pair anyway
    low = pairs[("1A01", "1A09")]
    assert low["score"] < 0.8 and low["serial"]["copy in ED20"] == {"verdict": "equal", "day": D2}
    assert ("1A02", "1A09") not in pairs
    _, pairs, _ = identity_pairs(capsys, "--min-shared", "0")
    assert len(pairs) == 10
    _, pairs, _ = identity_pairs(capsys, "1A09")
    assert list(pairs) == [("1A01", "1A09")]
    with pytest.raises(SystemExit, match="separate reports"):
        main(["similar", "--identity", "--families"])
    with pytest.raises(SystemExit, match="no answered DIDs"):
        main(["similar", "1B00", "--identity"])


def test_identity_parts_and_rare_dids(root, capsys):
    mods = {m: ["F1AA", "F1AB", "D004", "D005"] for m in ("1A01", "1A02")}
    mods.update({m: ["D004", "D005", "E001"] for m in ("1A03", "1A04")})   # D004: answered by 4 modules
    mods["1A05"] = ["D005", "E002"]                                         # D005: by 5
    didmap(root, mods)
    assert identity.rare_dids({m: set(d) for m, d in mods.items()}) == {"F1AA", "F1AB", "D004", "E001", "E002"}
    build(root, scans=[(D1, "1A01", "F1AA", "3031"), (D1, "1A02", "F1AA", "3031"), (D1, "1A01", "F1AB", "3032"),
                       (D2, "1A01", "F1AB", "3033"), (D1, "1A02", "F1AB", "3032")])
    _, pairs, _ = identity_pairs(capsys)
    p = pairs[("1A01", "1A02")]
    assert p["rare_shared"] == 3 and p["shared"] == 4
    # F1AB: 1A01's newer answer differs, but the two are compared on the latest day both answered
    assert verdicts(p["parts"]) == {"F1AA": "equal", "F1AB": "equal", "F1A0": "not read", "F12A": "not read"}
    assert p["parts"]["F1AB"]["day"] == D1 and p["parts"]["F1A0"]["day"] is None
    assert pairs[("1A03", "1A04")]["rare_shared"] == 2


def test_identity_overlap_is_the_number_similar_prints(root, capsys):
    mods = {"1A01": ["D001", "D002", "D003", "D004", "D005"], "1A02": ["D001", "D002", "D003", "D004", "E001"],
            "1A03": ["D001", "E002"]}
    build(root, scans=[(D1, "1A01", "D001", "00")])
    didmap(root, mods)
    main(["similar", "1A01", "--top", "64"])
    plain = {line.split()[0]: line for line in capsys.readouterr().out.splitlines()}
    main(["similar", "1A01", "--identity", "--min-shared", "0"])
    out = capsys.readouterr().out
    for m in ("1A02", "1A03"):
        _, score, shared = plain[m].split()[:3]
        assert "1A01+%s  overlap %s  %s shared" % (m, score, shared) in out
    assert identity.overlap({1, 2}, {2, 3}) == 1 / 3 and identity.overlap(set(), set()) == 0


def test_identity_keeps_serials_out_of_reach():
    ev = identity.Evidence(lambda m, day: {0xF18C: {"status": "ok", "data": SERIAL}}, [D1])
    assert ev.serial("1A01", "1A02", identity.SERIAL_DID) == ("equal", D1)
    assert SERIAL not in repr(ev) and not [n for n in vars(ev) if not n.startswith("_")]
    public = [n for n in dir(identity) if not n.startswith("_") and callable(getattr(identity, n))]
    assert set(public) <= {"Evidence", "overlap", "rare_dids", "serial_verdict", "embedded_verdict", "Callable", "Iterable"}
    assert ev.coverage(["1A01", "1A02"]) == (1, 2)


def test_load_scans_can_skip_the_cache(root):
    build(root, scans=[(D1, "1A01", "F18C", "00000000")])
    store._SCANS_CACHE.clear()
    assert store.load_scans(0x1A01, D1, cache=False)[0xF18C]["status"] == "ok"
    assert not store._SCANS_CACHE
    store.load_scans(0x1A01, D1)
    assert store._SCANS_CACHE


def test_readings_report_breaks_in_file_order():
    st: dict = {}
    analysis.readings(["10:00:00 connected: 1 reads per pass -> x", "10:00:00 1601:AAAA 01",
                       "10:00:05 ERROR connection lost: x; reconnecting", "10:00:09 connected: 1 reads per pass -> x"],
                      datetime.date(2025, 3, 10), st)
    assert [(kind, n) for _, kind, n, _ in st["break_info"]] == [("connected", 0), ("error", 1), ("connected", 1)]


# -- second round ---------------------------------------------------------------
def test_timein_error_with_no_later_connected_stops_at_the_error(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, "error"), (40, X, "00")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 10} and res["uncounted_seconds"]["gaps"] == 30


def test_timein_failed_read_on_a_by_key_goes_to_unknown(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, B, "NRC 22"), (16, B, "02"), (20, A, "02")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 10, ("01", "unknown"): 6, ("01", "02"): 4} and res["unknown_seconds"] == 6
    main(["timein", A, "--by", B, "--bands", B + "=1,2"])  # a banded key fails the same way
    assert re.search(r"^01 +unknown +6 ", capsys.readouterr().out, re.M)


def test_timein_reports_what_it_did_not_count_and_flags_long_intervals(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, "connected"), (0, A, "01"), (7, B, "01"), (20, "error"), (50, "connected"),
                                       (1000, A, "02"), (1010, B, "02"), (1005, B, "03"), (1015, X, "00"), (1015, "bad line")])])
    res, rows = timein(capsys)
    # 0-7 s before B's first line; 20-50 s stopped; 50-1000 s one stretch of 950 s; B's line at 1005 s is stamped 5 s back
    assert rows == {("01", "01"): 963, ("02", "01"): 10, ("02", "03"): 5}
    assert res["uncounted_seconds"] == {"gaps": 30, "before_first": 7, "after_restart": 0}
    assert res["long"] == {"intervals": 1, "seconds": 950, "max_hold": 600} and res["backward_steps"] == 1
    assert res["rows"][0]["long_intervals"] == 1 and res["rows"][0]["long_seconds"] == 950 and res["rows"][0]["intervals"] == 2
    assert res["unparsed_lines"] == 1
    main(["timein", A, "--by", B, "--max-hold", "2000"])
    out = capsys.readouterr().out
    assert "not counted in those logs: 30 s while polling was stopped, 7 s before every DID had a value, 0 s after" in out
    assert "long intervals (over 2000 s, counted above): 0, holding 0 s" in out
    assert "1 lines or break events stamped earlier than the latest time seen" in out and "1 lines not understood" in out
    with pytest.raises(SystemExit, match="max-hold"):
        main(["timein", A, "--by", B, "--max-hold", "0"])


def test_timein_band_arguments_are_checked(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "ff"), (10, B, "05"), (20, A, "02")])])
    res, rows = timein(capsys, "--bands", B + "=0,3", "--signed", B)
    assert rows == {("01", "<0"): 10, ("01", ">=3"): 10}  # ff is -1 when signed
    for bad, why in ((["--bands", B + "=1,nan"], "finite"), (["--bands", B + "=1,inf"], "finite"),
                     (["--bands", B + "=5,5"], "rising"), (["--bands", B + "=1,2", "--bands", B + "=3,4"], "given twice"),
                     (["--bands", B + "=1", "--scale", B + "=0"], "other than 0"),
                     (["--bands", B + "=1", "--scale", B + "=nan"], "other than 0"),
                     (["--bands", B + "=1", "--scale", B + "=inf"], "other than 0"), (["--signed", B], "needs --bands")):
        with pytest.raises(SystemExit, match=why):
            main(["timein", A, "--by", B, *bad])
    assert timein(capsys, "--bands", B + "=-10,0", "--scale", B + "=-1")[1] == {("01", "<-10"): 10, ("01", "-10 to <0"): 10}
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "00" * 9), (10, A, "02")])])
    with pytest.raises(SystemExit, match="9 bytes cannot be put into bands"):
        main(["timein", A, "--by", B, "--bands", B + "=1"])


def test_timein_keeps_hidden_states_apart(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "1111111111"), (10, B, "2222222222"), (30, A, "02")])])
    res, rows = timein(capsys)
    assert rows == {("01", "[number hidden] #1"): 10, ("01", "[number hidden] #2"): 20} and res["hidden_states"] == 2
    main(["timein", A, "--by", B])
    out = capsys.readouterr().out
    assert "1111111111" not in out and "2 states hidden by the identifier mask" in out


@pytest.mark.parametrize("did", ["ED20", "EDA0", "F13F", "F18C"])
def test_timein_and_stepsize_refuse_dids_that_carry_an_identifier(root, capsys, did):
    key = "1601:" + did
    made_up = "f18c" + SERIAL + "00000000"
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, key, made_up), (10, A, "02")])])
    for argv in ([key, "--by", A], [A, "--by", key], [key, "--by", A, "--json"]):
        with pytest.raises(SystemExit, match="identifier"):
            main(["timein", *argv])
        cap = capsys.readouterr()
        assert cap.out == "" and SERIAL not in cap.err
    with pytest.raises(SystemExit, match="never printed"):  # every key refused: nothing is read
        main(["stepsize", key, "--byte", "2", "--bytes", "4"])
    assert capsys.readouterr().out == ""
    main(["stepsize", key, A, "--byte", "0", "--bytes", "1"])
    text = capsys.readouterr()
    main(["stepsize", key, A, "--byte", "0", "--bytes", "1", "--json"])
    js = capsys.readouterr()
    assert json.loads(js.out)["keys"][0] == {"key": key, "refused": True}
    assert "%s: private or carries an identifier, its values are never printed" % key in text.out
    for out in (text.out + text.err, js.out + js.err):
        assert SERIAL not in out.lower() and str(int(SERIAL, 16)) not in out and "no readings" not in out


def test_stepsize_hides_a_value_the_mask_would_rewrite_in_text_and_json(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "0000000000"), (1, A, "02540be400"), (2, A, "0000000003")])])
    main(["stepsize", A, "--json"])
    js = capsys.readouterr().out
    assert json.loads(js)["keys"][0]["smallest_nonzero"] == ["3", "[number hidden]"] and "10000000000" not in js
    main(["stepsize", A])
    assert "smallest non-zero: 3, [number hidden]" in capsys.readouterr().out


def test_stepsize_mixed_lengths_and_skip_word_size(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "0005"), (1, A, "00000a"), (2, A, "0007"), (0, B, "0005"), (3, B, "ffff"),
                                       (4, "bad line")])])
    assert step({"0005": 2, "00000a": 1})["mixed"] and step({"0005": 2, "00000a": 1})["lines"] == 0
    main(["stepsize", A, B, "--skip", "ffff"])
    out = capsys.readouterr().out
    assert "%s: replies of mixed lengths, not decoded together (2 lines of 2 bytes, 1 lines of 3 bytes)" % A in out
    assert "%s: 1 lines used (skipped: 1 sentinel)" % B in out and "1 lines not understood" in out
    main(["stepsize", A, "--bytes", "2", "--json"])
    res = json.loads(capsys.readouterr().out)
    assert res["keys"][0]["lines"] == 3 and res["unparsed_lines"] == 1  # the first two bytes of each reply
    with pytest.raises(SystemExit, match="is 1 bytes, the word is 2"):
        main(["stepsize", B, "--bytes", "2", "--skip", "ff"])
    with pytest.raises(SystemExit, match="no word of the DIDs named is that long"):
        main(["stepsize", B, "--skip", "ffffff"])


def test_identity_without_scan_records_says_so(root, capsys):
    didmap(root, TWINS)
    (root / "runs" / D1).mkdir(parents=True)
    for argv in ([], ["--json"], ["1A01"]):
        with pytest.raises(SystemExit, match="no scan records in runs/ for the 8 modules"):
            main(["similar", "--identity", *argv])
        assert capsys.readouterr().out == ""


def test_identity_parts_read_on_different_days_are_not_compared(root, capsys):
    didmap(root, {m: ["F1AA", "F1AB", "D001"] for m in ("1A01", "1A02")})
    build(root, scans=[(D1, "1A01", "F1AA", "3031"), (D2, "1A02", "F1AA", "3039"), (D2, "1A01", "F1AB", "3032"),
                       (D2, "1A02", "F1AB", "3033")])
    _, pairs, _ = identity_pairs(capsys)
    parts = pairs[("1A01", "1A02")]["parts"]
    assert parts["F1AA"] == {"verdict": "not comparable", "day": None}
    assert parts["F1AB"] == {"verdict": "different", "day": D2} and parts["F12A"]["verdict"] == "not read"
    main(["similar", "--identity"])
    out = capsys.readouterr().out
    assert "  parts: F1AA not comparable, F1AB different (%s), F1A0 not read, F12A not read" % D2 in out
    assert "  serial: F18C not read; copy in ED20 not read; copy in EDA0 not read" in out


def identity_block(serial, first="a1" * 8):
    """A made-up ED20: f1a0, f1aa, f1ab (8 bytes each), f18c (4), f1ae (count and 8-byte entries)."""
    return "f1a0" + first + "f1aa" + "22" * 8 + "f1ab" + "33" * 8 + "f18c" + serial + "f1ae" + "01" + "44" * 8


def test_embedded_copy_is_read_field_by_field():
    lookalike = "f18c" + OTHER + "0000"   # the tag bytes and four more inside the first field's value
    assert identity.embedded_verdict(identity_block(SERIAL), identity_block(SERIAL, lookalike)) == "equal"
    assert identity.embedded_verdict(identity_block(SERIAL), identity_block(OTHER, "f18c" + SERIAL + "0000")) == "different"
    # another field order, a second counted field and the 7-byte layout
    eda0 = "f12e" + "02" + "55" * 14 + "f18c" + SERIAL + "f120" + "66" * 7 + "f13f" + "01" + "77" * 12
    assert identity.embedded_verdict(identity_block(SERIAL), eda0) == "equal"
    # a block that does not parse, with the tag twice: no guess
    assert identity.embedded_verdict(identity_block(SERIAL), "0102f18c" + SERIAL + "f18c" + SERIAL) == "unreadable"
    assert identity.embedded_verdict(identity_block(SERIAL), identity_block(SERIAL) + "f18c" + OTHER) == "unreadable"
    # a block that parses and has no serial field: tag-like bytes inside other fields are never taken for one
    in_value = "f1a0" + "f18c" + SERIAL + "0000" + "f1aa" + "22" * 8
    in_entry = "f1aa" + "22" * 8 + "f1ae" + "01" + "f18c" + SERIAL + "0000"
    for block in (in_value, in_entry):
        assert identity.embedded_verdict(identity_block(SERIAL), block) == "not read"
        assert identity.embedded_verdict(block, block) == "not read"


def test_identity_counts_what_it_leaves_out(root, capsys):
    mods = {"1A01": ["D001", "D002"], "1A02": ["D001", "D002"], "1A03": ["D001", "E001"], "1A04": ["E002"]}
    didmap(root, mods)
    with open(root / "docs" / "did-map.csv", "a") as f:
        f.write("1A05,D001,nrc,0,31\n")
    build(root, scans=[(D1, "1A01", "D001", "00")])
    res, pairs, _ = identity_pairs(capsys)
    assert list(pairs) == [("1A01", "1A02")] and res["hidden_below_min_shared"] == 5 and res["hidden_by_top"] == 0
    assert res["modules"] == 4 and res["modules_without_answers"] == 1 and res["modules_with_scans"] == 1
    main(["similar", "1A01", "--identity", "--min-shared", "0", "--top", "1"])
    out = capsys.readouterr().out
    assert "1 pairs listed; 2 pairs not listed: 0 below --min-shared 0 with no equal serial, 2 past --top" in out
    assert "4 modules with answered DIDs in docs/did-map.csv (1 more left out: none answered)" in out


def test_plain_similar_output_is_pinned(root, capsys):
    didmap(root, {"1A01": ["D001", "D002", "D003", "D004", "D005"], "1A02": ["D001", "D002", "D003", "D004", "E001"],
                  "1A03": ["D001", "E002"], "1A04": ["D001", "D002", "D003", "D004", "D005"]})
    main(["similar", "1A01"])
    assert capsys.readouterr().out == ("1A04  1.00  5 shared, 0 only-here\n1A02  0.67  4 shared, 1 only-here\n"
                                       "1A03  0.17  1 shared, 4 only-here\n")
    main(["similar", "--families", "--threshold", "0.6"])
    assert capsys.readouterr().out == "family (3): 1A01 1A02 1A04\n1 families of 2+; 1 modules standalone\n"
    main(["similar", "1A03", "--top", "1", "--json"])
    assert json.loads(capsys.readouterr().out) == [{"module": "1A01", "only_here": 1, "score": 0.1667, "shared": 1}]


# -- third round ------------------------------------------------------------------
def test_timein_backward_step_does_not_count_seconds_twice(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, A, "02"), (5, A, "03"), (12, A, "04")])])
    res, rows = timein(capsys)
    assert rows == {("01", "01"): 10, ("03", "01"): 2} and res["total_seconds"] == 12 and res["backward_steps"] == 1


def test_timein_reads_logs_outside_the_option_checks(root):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, A, "02")])])
    with pytest.raises(SystemExit) as exc:
        main(["timein", A, "--by", B, "--bands", B + "=1,2", "--date", "2025-01-01"])
    assert "no runs/2025-01-01" in str(exc.value) and "edges" not in str(exc.value)
    with pytest.raises(SystemExit) as exc:
        main(["timein", A, "--by", B, "--bands", B + "=1,2", "--date", "yesterday"])
    assert "dates are YYYY-MM-DD" in str(exc.value) and "edges" not in str(exc.value)


def test_stepsize_very_long_reply_and_no_readings_with_skip(root, capsys):
    build(root, [(DAY, "watch-a.log", [(0, A, "01" * 200), (1, A, "02" * 200)])])
    main(["stepsize", A])
    out = capsys.readouterr().out
    assert "%s: 2 lines used" % A in out and "smallest non-zero: [number hidden], [number hidden]" in out
    main(["stepsize", A, "--json"])
    assert json.loads(capsys.readouterr().out)["keys"][0]["step"] == "[number hidden]"
    main(["stepsize", X, "--skip", "ffff"])
    assert "%s: no readings\n" % X in capsys.readouterr().out


@pytest.mark.parametrize("key", ["1011:FD50", "1601:F18C"])
def test_stepsize_refuses_private_keys(root, capsys, key):
    build(root, [(DAY, "watch-a.log", [(0, key, SERIAL), (1, key, OTHER), (0, A, "01")])])
    with pytest.raises(SystemExit, match="never printed"):
        main(["stepsize", key])
    main(["stepsize", key, A, "--json"])
    cap = capsys.readouterr()
    assert json.loads(cap.out)["keys"][0] == {"key": key, "refused": True}
    no_serial(cap.out + cap.err)
    assert str(int(SERIAL, 16)) not in cap.out


def test_identity_unreadable_block_and_top(root, capsys):
    mods = {m: ["ED20", "D001", "D002"] for m in ("1A01", "1A02", "1A03", "1A04")}
    didmap(root, mods)
    no_field = "f1aa" + "22" * 8 + "f1ae" + "01" + "f18c" + SERIAL + "0000"
    build(root, scans=[(D1, "1A01", "ED20", identity_block(SERIAL)), (D1, "1A02", "ED20", "0102f18c" + SERIAL + "f18c" + SERIAL),
                       (D1, "1A03", "ED20", no_field), (D1, "1A04", "ED20", identity_block(SERIAL))])
    res, pairs, text = identity_pairs(capsys)
    no_serial(text)
    got = {k: p["serial"]["copy in ED20"]["verdict"] for k, p in pairs.items()}
    assert got[("1A01", "1A02")] == "unreadable" and got[("1A01", "1A03")] == "not read" and got[("1A01", "1A04")] == "equal"
    assert got[("1A02", "1A03")] == "not read" and len(pairs) == 6
    assert any("`unreadable`" in n for n in res["notes"])
    res, pairs, _ = identity_pairs(capsys, "--top", "2")  # --top applies with or without a target
    assert len(pairs) == 2 and res["hidden_by_top"] == 4
    for argv in (["--identity", "--top", "0"], ["1A01", "--top", "-1"]):
        with pytest.raises(SystemExit, match="at least 1"):
            main(["similar", *argv])


# -- fourth round -------------------------------------------------------------------
def test_identity_unreadable_names_the_day_both_answered(root, capsys):
    didmap(root, {m: ["ED20", "D001"] for m in ("1A01", "1A02")})
    # 1A01: unreadable on the first day, good on the second; 1A02: read on the first day only
    build(root, scans=[(D1, "1A01", "ED20", "f1a0" + "f18c" + SERIAL + "0506" + "9999aa"), (D2, "1A01", "ED20", identity_block(SERIAL)),
                       (D1, "1A02", "ED20", identity_block(SERIAL))])
    _, pairs, text = identity_pairs(capsys)
    no_serial(text)
    assert pairs[("1A01", "1A02")]["serial"]["copy in ED20"] == {"verdict": "unreadable", "day": D1}
    main(["similar", "--identity"])
    assert "copy in ED20 unreadable (%s)" % D1 in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["timein", A, "--by", B], ["stepsize", A]])
def test_a_log_that_is_not_text_is_named(root, capsys, argv):
    build(root, [(DAY, "watch-a.log", [(0, A, "01"), (0, B, "01"), (10, A, "02")])])
    (root / "runs" / DAY / "watch-b.log").write_bytes(b"10:00:00 1601:AAAA 01\n\xff\xfe\n")
    with pytest.raises(SystemExit, match="runs/%s/watch-b.log: not UTF-8 text" % DAY):
        main(argv)
    assert capsys.readouterr().out == ""
