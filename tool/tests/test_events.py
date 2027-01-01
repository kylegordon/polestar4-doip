import datetime
import json

import pytest

from p4doip import analysis
from p4doip.cli import main


def log(root, day, name, lines):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("".join(line + "\n" for line in lines))


def marks(root, day, recs):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / "marks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))


def run(capsys, *argv):
    main(["events", *argv])
    return capsys.readouterr()


def test_clusters_across_modules_and_lists_modules_and_log(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T20:42:08+00:00 connected: 3 reads per pass -> x",
        "2026-12-16T20:42:08+00:00 1650:DD0A CHANGE 01 -> 02  [power_mode=awake]",
        "2026-12-16T20:42:10+00:00 1A01:DD0A CHANGE 01 -> 02",
        "2026-12-16T20:42:15+00:00 1001:DD0A CHANGE 01 -> 02",
        "2026-12-16T20:42:16+00:00 1001:E3E8 CHANGE 01 -> 02",  # another DID: ignored
    ])
    out = run(capsys, "DD0A").out
    assert "2026-12-16T20:42:08Z 01 -> 02  3 modules: 1001 1650 1A01  (2026-12-16/watch-a.log)" in out
    assert "1 event from 3 changes of DD0A on any module; times UTC" in out


def test_gap_boundary(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02",
        "2026-12-16T10:00:10+00:00 1A01:DD0A CHANGE 01 -> 02",  # exactly --gap after: joins
        "2026-12-16T10:00:21+00:00 1001:DD0A CHANGE 01 -> 02",  # 11 s after the previous: new event
        "2026-12-16T10:00:22+00:00 1001:DD0A CHANGE 02 -> 0d",  # different change: its own event
        "2026-12-16T10:00:23+00:00 1650:DD0A CHANGE 01 -> 02",  # joins the 10:00:21 event across the 02 -> 0d
    ])
    out = run(capsys, "DD0A").out.splitlines()
    assert out[0].startswith("2026-12-16T10:00:00Z 01 -> 02  2 modules: 1650 1A01")
    assert out[1].startswith("2026-12-16T10:00:21Z 01 -> 02  2 modules: 1001 1650")
    assert out[2].startswith("2026-12-16T10:00:22Z 02 -> 0d  1 module: 1001")
    assert out[3] == "3 events from 5 changes of DD0A on any module; times UTC"
    out = run(capsys, "DD0A", "--gap", "9.5").out
    assert "4 events from 5 changes" in out


def test_interleaved_transitions_do_not_split_an_event(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1316:DD0A CHANGE 0d -> 02",
        "2026-12-16T10:00:02+00:00 1650:DD0A CHANGE 0b -> 02",
        "2026-12-16T10:00:04+00:00 1317:DD0A CHANGE 0d -> 02",
    ])
    out = run(capsys, "DD0A").out.splitlines()
    assert out[:2] == ["2026-12-16T10:00:00Z 0d -> 02  2 modules: 1316 1317  (2026-12-16/watch-a.log)",
                       "2026-12-16T10:00:02Z 0b -> 02  1 module: 1650  (2026-12-16/watch-a.log)"]


@pytest.mark.parametrize("value", ["nan", "inf", "-1", "1e15"])
def test_gap_and_window_must_be_finite(root, capsys, value):
    log(root, "2026-12-16", "watch-a.log", [])
    for opt in ("--gap", "--window"):
        with pytest.raises(SystemExit, match="0 to 30 days"):
            run(capsys, "DD0A", opt, value)


def test_duplicate_changes_in_two_logs_count_once(root, capsys):
    line = "2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02"
    log(root, "2026-12-16", "watch-a.log", [line])
    log(root, "2026-12-16", "pi-watch-b.log", [line])
    out = run(capsys, "DD0A").out
    assert "1 module: 1650  (2026-12-16/pi-watch-b.log, 2026-12-16/watch-a.log)" in out
    assert "1 event from 1 change of DD0A" in out
    assert json.loads(run(capsys, "DD0A", "--json").out)["changes"] == 1


def test_no_response_and_nack_are_skipped_and_counted(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T16:45:39+00:00 1344:DD0A CHANGE no response -> 0d",
        "2026-12-16T17:26:38+00:00 1344:DD0A CHANGE 0d -> NACK 06",
        "2026-12-16T17:27:00+00:00 1344:DD0A CHANGE 0d -> NRC 22",  # a refusal is an answer: kept
    ])
    res = run(capsys, "DD0A")
    assert "no response" not in res.out and "NACK" not in res.out
    assert "0d -> NRC 22  1 module: 1344" in res.out
    assert "2 lines to or from no response or NACK (gateway gaps; 0 changes across them listed)" in res.err


def test_bare_times_are_utc_on_the_run_day_and_roll_over_midnight(root, capsys):
    log(root, "2026-11-14", "watch-old.log", [
        "23:59:58 1650:DD0A CHANGE 01 -> 02",
        "00:00:01 1316:4801 CHANGE 9051 -> 9050",
        "00:00:03 1A01:DD0A CHANGE 01 -> 02",
        "00:00:30 1A01:DD0A CHANGE 02 -> 0d",
    ])
    log(root, "2026-12-16", "watch-new.log", ["2026-12-16T09:00:00+01:00 1650:DD0A CHANGE 02 -> 01"])
    out = run(capsys, "DD0A").out
    assert "2026-11-14T23:59:58Z 01 -> 02  2 modules: 1650 1A01  (2026-11-14/watch-old.log)" in out
    assert "2026-11-15T00:00:30Z 02 -> 0d" in out  # rolled over past an unrelated line
    assert "2026-12-16T08:00:00Z 02 -> 01" in out  # the offset is taken out
    assert ("2 events from logs with bare HH:MM:SS stamps: wall-clock time taken as UTC, right while the UK is on GMT "
            "(2026-10-25 to 2027-03-28)\n") in run(capsys, "DD0A").err


def test_an_offset_stamp_crossing_the_date(root, capsys):
    log(root, "2026-12-17", "watch-a.log", ["2026-12-17T00:30:00+01:00 1650:DD0A CHANGE 01 -> 02"])
    assert run(capsys, "DD0A").out.startswith("2026-12-16T23:30:00Z 01 -> 02")


def test_a_mark_on_the_next_day_is_found(root, capsys):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T23:59:30+00:00 1650:DD0A CHANGE 01 -> 02"])
    marks(root, "2026-12-17", [{"t": "2026-12-17T00:00:40+00:00", "mark": "after midnight"}])
    assert "    mark +70s after midnight" in run(capsys, "DD0A", "--date", "2026-12-16").out


def test_marks_inside_the_window_with_signed_offsets(root, capsys):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    marks(root, "2026-12-16", [
        {"t": "2026-12-16T09:58:00+00:00", "mark": "edge before"},      # -120 s: inside
        {"t": "2026-12-16T09:57:59+00:00", "mark": "too early"},        # -121 s
        {"t": "2026-12-16T11:01:30+01:00", "mark": "after, other zone"},  # +90 s
        {"t": "2026-12-16T10:02:01+00:00", "mark": "too late"},
        {"mark": "no time"},
        {"t": "2026-12-16T10:00:01+00:00", "mark": None},
        {"t": "2026-12-16T10:00:01+00:00", "mark": "  "},
        {"t": "2026-12-16", "mark": "date only"},
    ])
    res = run(capsys, "DD0A")
    assert "    mark -120s edge before\n    mark +90s after, other zone\n" in res.out
    assert "too early" not in res.out and "too late" not in res.out
    assert "4 mark records without a readable time or text skipped" in res.err
    out = run(capsys, "DD0A", "--window", "60").out
    assert "mark" not in out


def test_date_and_module_filters(root, capsys):
    log(root, "2026-12-15", "watch-a.log", ["2026-12-15T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    log(root, "2026-12-16", "watch-b.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 02 -> 0d",
                                            "2026-12-16T10:00:01+00:00 1A01:DD0A CHANGE 02 -> 0d"])
    log(root, "2026-12-18", "pi-watch-c.log", ["2026-12-18T10:00:00+00:00 1650:DD0A CHANGE 0d -> 01"])
    out = run(capsys, "DD0A", "--date", "2026-12-16").out
    assert "2026-12-16T10:00:00Z" in out and "2026-12-15" not in out and "2026-12-18" not in out
    out = run(capsys, "DD0A", "--date", "2026-12-15,2026-12-18").out
    assert "2026-12-15T10:00:00Z" in out and "2026-12-18T10:00:00Z" in out and "2026-12-16" not in out
    lines = run(capsys, "DD0A", "--date", "2026-12-15", "--date", "2026-12-16", "--module", "1a01").out.splitlines()
    assert lines == ["2026-12-16T10:00:01Z 02 -> 0d  1 module: 1A01  (2026-12-16/watch-b.log)",
                     "1 event from 1 change of DD0A on 1A01; times UTC"]
    with pytest.raises(SystemExit, match="no runs/2026-12-13, nor any folder before it or the day after"):
        run(capsys, "DD0A", "--date", "2026-12-13")
    run(capsys, "DD0A", "--date", "2026-12-14")  # the day after has a folder: allowed
    with pytest.raises(SystemExit, match="four hex digits"):
        run(capsys, "DD0A", "--module", "16")
    with pytest.raises(SystemExit, match="one DID"):
        run(capsys, "DD0A,DD0B")
    with pytest.raises(SystemExit, match="0 to 30 days"):
        run(capsys, "DD0A", "--gap", "-1")


@pytest.mark.parametrize("key", ["1316:F18C", "1316:F190", "1316:ED20", "1316:EDA0", "1316:F13F", "1011:FD50"])
def test_private_and_serial_dids_never_print_values(root, capsys, key):
    mod, did = key.split(":")
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 %s:%s 5a5a1a2b3c4d" % (mod, did),
        "2026-12-16T10:00:05+00:00 %s:%s CHANGE 5a5a1a2b3c4d -> no response" % (mod, did),
        "2026-12-16T10:00:09+00:00 %s:%s CHANGE no response -> 5a5a9e8f7a6b" % (mod, did),
        "2026-12-16T11:00:00+00:00 %s:%s CHANGE 5a5a9e8f7a6b -> 5a5a0f0e0d0c" % (mod, did),
    ])
    for argv in ([did], [did, "--json"]):
        res = run(capsys, *argv)
        for raw in ("1a2b3c4d", "9e8f7a6b", "0f0e0d0c"):
            assert raw not in res.out and raw not in res.err
    assert "[hidden] -> [hidden]  1 module: %s" % mod in run(capsys, did).out


def test_one_private_module_hides_the_whole_event(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1316:EFE8 CHANGE 4142434445 -> 4142434446",
        "2026-12-16T10:00:01+00:00 1601:EFE8 CHANGE 4142434445 -> 4142434446",
    ])
    out = run(capsys, "EFE8").out
    assert "[hidden] -> [hidden]  2 modules: 1316 1601" in out and "41424344" not in out


def test_a_code_that_is_another_reading_elsewhere_is_hidden_on_its_private_module_only(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1A15:D907 CHANGE 00000000 -> 08770000",  # the tailgate's movement
        "2026-12-16T11:00:00+00:00 1011:D907 CHANGE 4142434445 -> 4142434446",
        "2026-12-16T12:00:00+00:00 1011:D907 CHANGE 5152535455 -> 5152535456",
        "2026-12-16T12:00:01+00:00 1A15:D907 CHANGE 5152535455 -> 5152535456",  # one event with the private module
        "2026-12-16T13:00:00+00:00 1A15:D907 CHANGE 6162636465 -> 6162636466",  # and with the other module first
        "2026-12-16T13:00:01+00:00 1011:D907 CHANGE 6162636465 -> 6162636466",
    ])
    for argv in (["D907"], ["D907", "--json"]):
        res = run(capsys, *argv)
        assert "08770000" in res.out and not any(x in res.out + res.err for x in ("41424344", "51525354", "61626364"))
    out = run(capsys, "D907").out
    assert "00000000 -> 08770000  1 module: 1A15" in out
    assert "[hidden] -> [hidden]  1 module: 1011" in out and "[hidden] -> [hidden]  2 modules: 1011 1A15" in out

def test_a_did_private_on_one_module_is_hidden_on_every_module(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1601:EFE8 CHANGE 4142434445 -> 4142434446",
        "2026-12-16T11:00:00+00:00 1A01:EFE8 CHANGE 4142434445 -> 4142434446",
    ])
    out = run(capsys, "EFE8", "--module", "1A01").out
    assert "[hidden] -> [hidden]  1 module: 1A01" in out and "4142" not in out
    out = run(capsys, "EFE8").out
    assert "11:00:00Z [hidden] -> [hidden]  1 module: 1A01" in out and "4142" not in out


def test_a_value_the_mask_would_change_is_hidden_whole_and_counted(root, capsys):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 0123456789ab -> 0123456789cd"])
    res = run(capsys, "DD0A")
    assert "[number hidden] -> [number hidden]  1 module" in res.out and "0123" not in res.out
    assert "2 values shown as [number hidden]" in res.err
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["values_masked"] == 2 and data["events"][0]["new"] == "[number hidden]"


@pytest.mark.parametrize("text_hex", [
    b"\x01\x02me@example.com".hex(),                       # ASCII after a binary header
    "me@example.com".encode("utf-16-le").hex(),               # UTF-16LE
    b"me@example.com".hex().encode().hex(),                   # hex-wrapped
    (b"\x07LPS" + b"Z" * 15 + b"\x00").hex(),               # VIN-like text, made up and split
    b"SN 01234\x0156789 rev AB".hex(),                            # digits split by binary bytes
    # No run of 10 digits in these hex strings, so only the decoded text gives them away:
    b"jo@ko.no".hex(),
    (b"\xaa" * 40 + "jo@ko.no".encode("utf-16-le")).hex(),
    (b"\xaa" * 40 + "jo@ko.no".encode("utf-16-be")).hex(),
])
def test_a_value_whose_text_holds_an_identifier_is_hidden_whole(root, capsys, text_hex):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> " + text_hex])
    res = run(capsys, "DD0A")
    assert "01 -> [number hidden]  1 module" in res.out and text_hex not in res.out
    assert "1 value shown as [number hidden]: the identifier mask would change it or the text it decodes to" in res.err
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["events"][0]["new"] == "[number hidden]" and text_hex not in json.dumps(data)


def test_identifier_text_on_both_sides_is_hidden_and_ordinary_text_is_kept(root, capsys):
    ident = b"me@example.com".hex()
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1650:DD0A CHANGE " + ident + " -> " + "me@example.org".encode("utf-16-le").hex(),
        "2026-12-16T11:00:00+00:00 1650:DD0B CHANGE 01 -> " + b"BOOT v1.2".hex(),
    ])
    res = run(capsys, "DD0A")
    assert "[number hidden] -> [number hidden]  1 module" in res.out and ident not in res.out
    assert "2 values shown as [number hidden]: the identifier mask would change them or the text they decode to" in res.err
    res = run(capsys, "DD0B")
    assert "01 -> " + b"BOOT v1.2".hex() in res.out and "[number hidden]" not in res.out + res.err
    assert json.loads(run(capsys, "DD0B", "--json").out)["values_masked"] == 0


def test_long_numbers_in_values_and_marks_are_masked(root, capsys):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    marks(root, "2026-12-16", [{"t": "2026-12-16T10:00:05+00:00", "mark": "phone 0123456789012"}])
    out = run(capsys, "DD0A").out
    assert "[number hidden]" in out and "0123456789012" not in out


def test_empty_results_say_why(root, capsys):
    (root / "runs" / "2026-12-15").mkdir(parents=True)
    assert run(capsys, "DD0A").out == "no watch logs on 1 run day (2026-12-15 to 2026-12-15)\n"
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:E3E8 CHANGE 01 -> 02",
                                            "2026-12-16T10:00:00+00:00 1A01:DD0A 0d"])
    out = run(capsys, "DD0A", "--module", "1650").out
    assert out == "DD0A on 1650 was in none of the 1 watch log of 2 run days (2026-12-15 to 2026-12-16)\n"
    out = run(capsys, "DD0A").out
    assert out == "DD0A on any module was watched on 1A01 in 2 run days (2026-12-15 to 2026-12-16) but never changed\n"
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["events"] == [] and data["changes"] == 0 and data["logs_read"] == 1 and data["modules_seen"] == ["1A01"]


def test_json_shape(root, capsys):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02",
                                            "2026-12-16T10:00:02+00:00 1A01:DD0A CHANGE 01 -> 02"])
    marks(root, "2026-12-16", [{"t": "2026-12-16T10:00:05+00:00", "mark": "lock"}])
    data = json.loads(run(capsys, "DD0A", "--module", "1a01,1650", "--json").out)
    assert set(data) == {"did", "modules", "days", "gap_s", "window_s", "logs_read", "modules_seen", "changes",
                         "gap_lines", "across_gap", "after_break", "between_runs", "between_logs", "between_logs_listed",
                         "unparsed", "values_masked", "hidden_lines",
                         "hidden_where", "muted_where", "baseline_ok", "bare_stamp_events", "covered_dropped",
                         "overlapping_runs", "marks_skipped", "events"}
    assert data["modules"] == ["1650", "1A01"] and data["modules_seen"] == ["1650", "1A01"]
    (ev,) = data["events"]
    assert set(ev) == {"t", "old", "new", "modules", "logs", "uncertain", "uncertain_from", "bare_stamps", "marks"}
    assert ev["t"] == "2026-12-16T10:00:00Z" and ev["modules"] == ["1650", "1A01"]
    assert ev["logs"] == ["2026-12-16/watch-a.log"] and ev["marks"] == [{"offset_s": 5, "mark": "lock"}]
    assert ev["uncertain"] == 0 and ev["uncertain_from"] is None and ev["bare_stamps"] is False


def test_hidden_kinds_are_counted_and_muting_is_named(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1650:DD0A noisy 01 -> 02",
        "2026-12-16T10:00:01+00:00 1650:DD0A baseline-noise 02 -> 01",
        "2026-12-16T10:00:02+00:00 1A01:DD0A MUTED after 01 -> 02 (changing more than 5 times in 10s; still logged)",
        "2026-12-16T10:00:03+00:00 1A01:DD0A CHANGE 01 -> zz",
        "1A01:DD0A CHANGE 01 -> 02",
        "2026-12-16T10:00:04+00:00 1A01:DD0A CHANGE 01 ->",
    ])
    res = run(capsys, "DD0A")
    # cmd_watch writes a MUTED line in place of the CHANGE line of the change that mutes the key: it is listed
    assert res.out.splitlines()[0] == "2026-12-16T10:00:02Z 01 -> 02  1 module: 1A01  (2026-12-16/watch-a.log)"
    assert "1 noisy line of the DID" in res.err and "1 baseline-noise line of" in res.err
    assert "MUTED after line" not in res.err
    assert ("1A01:DD0A was muted in 2026-12-16/watch-a.log (the MUTED line is listed as a change): later changes were "
            "logged as noisy lines and are not listed") in res.err
    assert ("1650:DD0A changed during the baseline in 2026-12-16/watch-a.log: later changes of that key were logged "
            "as noisy lines and are not listed") in res.err
    assert "3 lines of the DID not understood" in res.err
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["hidden_lines"] == {"noisy": 1, "baseline-noise": 1} and data["unparsed"] == 3
    assert data["muted_where"] == [{"module": "1A01", "log": "2026-12-16/watch-a.log"}]
    assert data["changes"] == 1


def test_only_noisy_lines_give_the_hidden_reason(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1650:DD0A noisy 01 -> 02",
        "2026-12-16T10:00:01+00:00 1650:DD0A baseline-noise 02 -> 01",
    ])
    assert run(capsys, "DD0A").out == (
        "DD0A on any module was watched on 1650 in 1 run day (2026-12-16 to 2026-12-16); its changes were logged only "
        "as noisy or baseline-noise lines (2), which are not listed\n")


def test_only_unreadable_lines(root, capsys):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> zz"])
    out = run(capsys, "DD0A").out
    assert out == "lines of DD0A on any module were found in 1 run day (2026-12-16 to 2026-12-16) but none could be read\n"


def test_a_change_inside_a_gap_is_reported_across_the_gap(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1650:DD0A 01",
        "2026-12-16T10:00:05+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-16T10:00:09+00:00 1650:DD0A CHANGE no response -> NACK 06",
        "2026-12-16T10:00:20+00:00 1650:DD0A CHANGE NACK 06 -> 0d",
        "2026-12-16T10:01:00+00:00 1650:DD0A CHANGE 0d -> no response",
        "2026-12-16T10:01:05+00:00 1650:DD0A CHANGE no response -> 0d",  # same value: no change
        "2026-12-16T10:02:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T10:02:01+00:00 1650:DD0A no response",
        "2026-12-16T10:02:05+00:00 1650:DD0A CHANGE no response -> 02",  # the value before the gap is kept: 0d -> 02
    ])
    res = run(capsys, "DD0A")
    assert res.out.splitlines()[0] == ("2026-12-16T10:00:20Z 01 -> 0d  1 module: 1650  (2026-12-16/watch-a.log)"
                                       "  [1 with no exact time: changed somewhere from 2026-12-16T10:00:03Z]")
    # a first-pass line after `connected:` starts a new watch run: compared with the run before ("runs")
    assert res.out.splitlines()[1] == ("2026-12-16T10:02:05Z 0d -> 02  1 module: 1650  (2026-12-16/watch-a.log)  "
                                       "[1 with no exact time: changed somewhere from 2026-12-16T10:01:05Z]")
    assert "2 events from 2 changes" in res.out
    assert "6 lines to or from no response or NACK (gateway gaps; 1 change across them listed)" in res.err
    assert "1 change between watch runs appended to one log" in res.err


def test_a_gap_through_a_reconnect_keeps_the_value_before_it(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T10:00:00+00:00 1650:DD0A 01",
        "2026-12-16T10:00:05+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-16T10:00:06+00:00 ERROR connection lost; reconnecting",
        "2026-12-16T10:00:10+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T10:00:11+00:00 1650:DD0A CHANGE no response -> 02",
    ])
    out = run(capsys, "DD0A").out
    # the gap line less one pass (1 read x (1 s timeout + 2 s drain) + 2 s) reaches back to the DID's last line
    assert "2026-12-16T10:00:11Z 01 -> 02  1 module: 1650  (2026-12-16/watch-a.log)  [1 with no exact time: " \
           "changed somewhere from 2026-12-16T10:00:00Z]" in out


def test_a_change_in_the_first_pass_after_a_reconnect_has_no_exact_time(root, capsys):
    log(root, "2026-12-12", "watch-a.log", [  # the shape of a real reconnect on 2026-12-12
        "2026-12-12T12:45:50+00:00 connected: 2 reads per pass -> x",
        "2026-12-12T12:45:52+00:00 1316:DD0A 0d",
        "2026-12-12T12:45:54+00:00 1317:DD0A 0d",
        "2026-12-12T12:48:09+00:00 1317:DD0A CHANGE 0d -> 02",
        "2026-12-12T12:48:19+00:00 ERROR connection lost: receive failed; reconnecting",
        "2026-12-12T12:48:26+00:00 connected: 2 reads per pass -> x",
        "2026-12-12T12:48:27+00:00 1316:DD0A CHANGE 0d -> 02",  # in the first pass (2/24*2 + 2 s): no exact time
        "2026-12-12T12:48:40+00:00 1317:DD0A CHANGE 02 -> 01",  # 14 s after the reconnect: exact
    ])
    res = run(capsys, "DD0A", "--gap", "30")
    assert res.out.splitlines() == [
        "2026-12-12T12:48:09Z 0d -> 02  2 modules: 1316 1317  (2026-12-12/watch-a.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-12T12:48:11Z]",  # the ERROR line less one pass (2 x 3 s + 2 s)
        "2026-12-12T12:48:40Z 02 -> 01  1 module: 1317  (2026-12-12/watch-a.log)",
        "2 events from 3 changes of DD0A on any module; times UTC"]
    assert "1 change in the first pass after polling stopped and restarted" in res.err


def test_a_change_long_after_a_reconnect_is_exact(root, capsys):
    log(root, "2026-12-19", "watch-r.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 0d",
        "2026-12-19T10:00:00+00:00 1601:DD0A 0d",
        "2026-12-19T10:10:00+00:00 ERROR connection lost: receive failed; reconnecting",
        "2026-12-19T10:10:05+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:10:05+00:00 1A01:DD0A CHANGE 0d -> 02",
        "2026-12-19T11:30:00+00:00 1601:DD0A CHANGE 0d -> 02",
    ])
    out = run(capsys, "DD0A").out.splitlines()
    assert out[0].endswith("[1 with no exact time: changed somewhere from 2026-12-19T10:09:52Z]")
    assert out[1] == "2026-12-19T11:30:00Z 0d -> 02  1 module: 1601  (2026-12-19/watch-r.log)"


def test_a_gap_opened_in_a_hidden_line(root, capsys):
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 0d",
        "2026-12-19T10:00:10+00:00 1A01:DD0A baseline-noise 0d -> no response",
        "2026-12-19T10:05:00+00:00 1A01:DD0A CHANGE no response -> 02",
    ])
    assert run(capsys, "DD0A").out.startswith(
        "2026-12-19T10:05:00Z 0d -> 02  1 module: 1A01  (2026-12-19/watch-b.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-19T10:00:05Z]")


def test_a_hidden_change_before_a_gap_keeps_the_value(root, capsys):
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:00:10+00:00 1A01:DD0A noisy 01 -> 02",
        "2026-12-19T10:01:00+00:00 1A01:DD0A CHANGE 02 -> no response",
        "2026-12-19T10:02:00+00:00 1A01:DD0A CHANGE no response -> 03",
    ])
    assert run(capsys, "DD0A").out.startswith("2026-12-19T10:02:00Z 02 -> 03  1 module: 1A01")


def test_a_gap_opening_in_the_first_pass_starts_one_pass_before_the_stop(root, capsys):
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:05:00+00:00 ERROR connection lost; reconnecting",
        "2026-12-19T10:06:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:06:01+00:00 1A01:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:07:00+00:00 1A01:DD0A CHANGE no response -> 02",
    ])
    assert run(capsys, "DD0A").out.splitlines()[0].endswith("changed somewhere from 2026-12-19T10:04:55Z]")


def test_a_value_changed_between_watch_runs_appended_to_one_log(root, capsys):
    log(root, "2026-12-12", "watch-gate.log", [  # the shape of watch-gate.log: one-pass runs, no CHANGE lines
        "2026-12-12T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-12T10:00:00+00:00 1201:D938 00",
        "2026-12-12T10:00:00+00:00 1201:D939 05",
        "2026-12-12T10:00:30+00:00 connected: 2 reads per pass -> x",
        "2026-12-12T10:00:30+00:00 1201:D938 00",
        "2026-12-12T10:00:31+00:00 1201:D939 05",
        "2026-12-12T10:01:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-12T10:01:00+00:00 1201:D938 01",
        "2026-12-12T10:01:00+00:00 1201:D939 05",
    ])
    res = run(capsys, "D938")
    assert res.out.splitlines() == [
        "2026-12-12T10:01:00Z 00 -> 01  1 module: 1201  (2026-12-12/watch-gate.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-12T10:00:30Z]",  # the run's last D938 line, later than its end less one pass
        "1 event from 1 change of D938 on any module; times UTC"]
    assert "1 change between watch runs appended to one log (a run's first value differs" in res.err
    assert json.loads(run(capsys, "D938", "--json").out)["between_runs"] == 1
    assert "never changed" in run(capsys, "D939").out

def test_marks_that_are_not_objects_are_skipped_and_far_days_are_not_read(root, capsys):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    (root / "runs" / "2026-12-16" / "marks.jsonl").write_text(
        '["a list"]\n{"t": "2026-12-16T10:00:05+00:00", "mark": "kept"}\n7\n')
    log(root, "2026-12-10", "watch-z.log", [])
    (root / "runs" / "2026-12-10" / "marks.jsonl").write_text('{"t": broken\n{"t": "x", "mark": "y"}\n')
    res = run(capsys, "DD0A", "--date", "2026-12-16")
    assert "    mark +5s kept" in res.out
    assert "2 mark records without a readable time or text skipped" in res.err
    with pytest.raises(SystemExit, match="2026-12-10/marks.jsonl: cannot be read"):
        run(capsys, "DD0A")


def test_bad_marks_file_and_unreadable_log_exit(root, capsys):
    log(root, "2026-12-16", "watch-a.log", ["2026-12-16T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    (root / "runs" / "2026-12-16" / "marks.jsonl").write_text('{"t": broken\n{"t": "x", "mark": "y"}\n')
    with pytest.raises(SystemExit, match="marks.jsonl: cannot be read"):
        run(capsys, "DD0A")
    (root / "runs" / "2026-12-16" / "marks.jsonl").unlink()
    (root / "runs" / "2026-12-16" / "watch-b.log").write_bytes(b"\xff\xfe 1650:DD0A\n")
    with pytest.raises(SystemExit, match="watch-b.log: not UTF-8 text"):
        run(capsys, "DD0A")
    (root / "runs" / "2026-12-16" / "watch-b.log").unlink()
    (root / "runs" / "2026-12-16" / "watch-c.log").mkdir()  # open() fails with an OSError
    with pytest.raises(SystemExit, match="watch-c.log: cannot be read"):
        run(capsys, "DD0A")


def test_no_run_days(root):
    with pytest.raises(SystemExit, match="no run days"):
        main(["events", "DD0A"])


def test_cluster_and_marks_near_directly():
    t = analysis.utc_naive("2026-12-16T10:00:00+01:00")
    assert t.isoformat() == "2026-12-16T09:00:00"
    a = analysis.Change(t, "1650", "01", "02", "d/x")
    assert analysis.cluster([a], 10) == [[a]]
    assert analysis.marks_near([(t, "m")], t, 0) == [(0, "m")]


def test_counts_come_from_the_deduplicated_changes(root, capsys):
    lines = [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 0d",
        "2026-12-19T10:00:00+00:00 1601:DD0A 0d",
        "2026-12-19T10:00:01+00:00 1A01:DD0A noisy 0d -> 0b",
        "2026-12-19T10:00:05+00:00 1601:DD0A CHANGE 0d -> no response",
        "2026-12-19T10:00:06+00:00 ERROR connection lost: x; reconnecting",
        "2026-12-19T10:00:07+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:07+00:00 1A01:DD0A CHANGE 0b -> 02",
        "2026-12-19T10:00:08+00:00 1601:DD0A CHANGE no response -> 02",
        "2026-12-19T10:00:09+00:00 1601:DD0A CHANGE 02 -> zz",
    ]
    log(root, "2026-12-19", "watch-d.log", lines)
    log(root, "2026-12-19", "pi-watch-d.log", lines)
    res = run(capsys, "DD0A")
    assert res.out.splitlines()[-1] == "2 events from 2 changes of DD0A on any module; times UTC"
    assert "(2026-12-19/pi-watch-d.log, 2026-12-19/watch-d.log)  [1 with no exact time" in res.out
    for text in ("2 lines to or from no response or NACK (gateway gaps; 1 change across them listed)",
                 "1 change in the first pass after", "1 line of the DID not understood", "1 noisy line of the DID"):
        assert text in res.err
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert (data["changes"], data["gap_lines"], data["across_gap"], data["after_break"], data["unparsed"]) == (2, 2, 1, 1, 1)
    assert data["hidden_lines"]["noisy"] == 1 and [e["uncertain"] for e in data["events"]] == [1, 1]


def test_marks_inside_an_uncertain_change_window(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:00:05+00:00 1A01:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:30:00+00:00 1A01:DD0A CHANGE no response -> 02",
    ])
    marks(root, "2026-12-19", [{"t": "2026-12-19T10:10:00+00:00", "mark": "unlocked"},   # in the gap, far from t
                               {"t": "2026-12-19T09:57:00+00:00", "mark": "too early"},  # > window before since
                               {"t": "2026-12-19T10:31:00", "mark": "no offset"}])       # taken as UTC: +60 s
    out = run(capsys, "DD0A").out
    assert "    mark -1200s unlocked\n    mark +60s no offset\n" in out and "too early" not in out


def test_date_reads_the_day_before_for_changes_after_midnight(root, capsys):
    log(root, "2026-12-15", "watch-late.log", [
        "2026-12-15T23:59:00+00:00 1650:DD0A CHANGE 01 -> 02",
        "2026-12-16T00:01:00+00:00 1650:DD0A CHANGE 02 -> 0d",
    ])
    log(root, "2026-11-13", "watch-old.log", ["23:59:00 1650:DD0A CHANGE 01 -> 02", "00:02:00 1650:DD0A CHANGE 02 -> 01"])
    log(root, "2026-11-14", "watch-x.log", [])
    log(root, "2026-12-16", "watch-x.log", [])
    lines = run(capsys, "DD0A", "--date", "2026-12-16").out.splitlines()
    assert lines == ["2026-12-16T00:01:00Z 02 -> 0d  1 module: 1650  (2026-12-15/watch-late.log)",
                     "1 event from 1 change of DD0A on any module; times UTC"]
    lines = run(capsys, "DD0A", "--date", "2026-11-14").out.splitlines()
    assert lines[0] == "2026-11-14T00:02:00Z 02 -> 01  1 module: 1650  (2026-11-13/watch-old.log)"
    assert len(lines) == 2


def test_module_filter_applies_before_unparsed_counts(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:00:01+00:00 1A01:DD0A CHANGE 01 -> zz",
        "1A01:DD0A CHANGE 01 -> 02",
        "garbage :DD0A line",
    ])
    assert "3 lines of the DID not understood" in run(capsys, "DD0A").err
    assert "not understood" not in run(capsys, "DD0A", "--module", "1650").err
    assert "2 lines of the DID not understood" in run(capsys, "DD0A", "--module", "1A01").err


def test_marks_fallback_keeps_the_truncated_record_rule(root, capsys):
    log(root, "2026-12-19", "watch-a.log", ["2026-12-19T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    path = root / "runs" / "2026-12-19" / "marks.jsonl"
    path.write_text('["a list"]\n{"t": broken\n{"t": "2026-12-19T10:00:05+00:00", "mark": "kept"}\n')
    with pytest.raises(SystemExit, match="line 2 is not JSON"):
        run(capsys, "DD0A")
    path.write_text('["a list"]\n{"t": "2026-12-19T10:00:05+00:00", "mark": "kept"}\n{"t": trunc\n')
    res = run(capsys, "DD0A")
    assert "    mark +5s kept" in res.out and "ignoring a truncated record" in res.err
    assert "1 mark record without a readable time or text skipped" in res.err


def test_a_first_pass_gap_keeps_the_value_before_it(root, capsys):
    log(root, "2026-12-19", "watch-gate.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1201:D938 00  [park_selected=P]",
        "2026-12-19T10:00:00+00:00 1631:D003 0000",
        "2026-12-19T10:01:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:01:01+00:00 1201:D938 no response",
        "2026-12-19T10:01:02+00:00 1631:D003 no response",
        "2026-12-19T10:02:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:02:00+00:00 1201:D938 01  [park_selected=not P]",
        "2026-12-19T10:02:00+00:00 1631:D003 0000",
    ])
    assert run(capsys, "D938").out.splitlines()[0] == (
        "2026-12-19T10:02:00Z 00 -> 01  1 module: 1201  (2026-12-19/watch-gate.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-19T10:00:00Z]")


def test_a_runs_change_after_a_gap_opens_before_the_gap(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:00:00+00:00 1601:DD0A 01",
        "2026-12-19T10:00:05+00:00 1A01:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:30:00+00:00 1601:DD0A CHANGE 01 -> 0d",
        "2026-12-19T10:31:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:31:00+00:00 1A01:DD0A 02",
    ])
    marks(root, "2026-12-19", [{"t": "2026-12-19T10:01:00+00:00", "mark": "locked the car"}])
    out = run(capsys, "DD0A").out
    assert ("2026-12-19T10:31:00Z 01 -> 02  1 module: 1A01  (2026-12-19/watch-a.log)  [1 with no exact time: "
            "changed somewhere from 2026-12-19T10:00:00Z]\n    mark -1800s locked the car\n") in out


def test_the_first_pass_allows_every_read_to_time_out(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 20 reads per pass -> x",
        "2026-12-19T10:00:01+00:00 1A01:DD0A 01",
        "2026-12-19T10:10:00+00:00 ERROR connection lost: x; reconnecting",
        "2026-12-19T10:20:00+00:00 connected: 20 reads per pass -> x",
        "2026-12-19T10:20:07+00:00 1A01:DD0A CHANGE 01 -> 02",  # 7 s in: within 20 x 1 s + 2 s
        "2026-12-19T10:20:30+00:00 1A01:DD0A CHANGE 02 -> 01",  # 30 s in: exact
    ])
    out = run(capsys, "DD0A").out.splitlines()
    assert out[0].endswith("[1 with no exact time: changed somewhere from 2026-12-19T10:08:58Z]")
    assert out[1] == "2026-12-19T10:20:30Z 02 -> 01  1 module: 1A01  (2026-12-19/watch-a.log)"
    assert analysis.first_pass_secs(20) == 62  # 20 x (1 s timeout + 2 s drain) + 2 s


def test_a_change_between_separate_watch_files(root, capsys):
    first = ["2026-12-19T10:15:00+00:00 connected: 1 reads per pass -> x", "2026-12-19T10:15:01+00:00 1A01:DD0A 00"]
    log(root, "2026-12-19", "watch-unattended-fast-101500.log", first)
    log(root, "2026-12-19", "watch-unattended-fast-103000.log",
        ["2026-12-19T10:30:00+00:00 connected: 1 reads per pass -> x", "2026-12-19T10:30:01+00:00 1A01:DD0A 01"])
    expected = ["2026-12-19T10:30:01Z 00 -> 01  1 module: 1A01  (2026-12-19/watch-unattended-fast-103000.log)  "
                "[1 with no exact time: changed somewhere from 2026-12-19T10:15:01Z]",
                "1 event from 1 change of DD0A on any module; times UTC"]
    assert run(capsys, "DD0A", "--between-logs").out.splitlines() == expected
    log(root, "2026-12-19", "pi-watch-unattended-fast-101500.log", first)  # a copy adds nothing
    log(root, "2026-12-19", "pi-watch-unattended-fast-103000.log", first[:1])  # nor does a part of one
    res = run(capsys, "DD0A", "--between-logs")
    assert res.out.splitlines() == expected
    assert "1 change between separate watch logs: listed with no exact time" in res.err
    res = run(capsys, "DD0A")  # by default they are counted, not listed
    assert res.out == ("DD0A on any module was watched on 1A01 in 1 run day (2026-12-19 to 2026-12-19); it changed only "
                       "between separate watch logs (1), which --between-logs lists\n")
    assert "1 change between separate watch logs not listed (--between-logs lists them)" in res.err
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["between_logs"] == 1 and data["between_logs_listed"] is False and data["events"] == []
    data = json.loads(run(capsys, "DD0A", "--json", "--between-logs").out)
    assert data["between_logs"] == 1 and data["between_logs_listed"] is True and len(data["events"]) == 1


def test_date_reads_the_day_after_and_counts_only_logs_with_lines_on_the_day(root, capsys):
    log(root, "2026-07-01", "watch-a.log", [  # local summer time: the change is on 2026-06-30 in UTC
        "2026-07-01T00:20:00+01:00 connected: 1 reads per pass -> x",
        "2026-07-01T00:20:00+01:00 1A01:DD0A 01",
        "2026-07-01T00:30:00+01:00 1A01:DD0A CHANGE 01 -> 02",
    ])
    lines = run(capsys, "DD0A", "--date", "2026-06-30").out.splitlines()
    assert lines[0] == "2026-06-30T23:30:00Z 01 -> 02  1 module: 1A01  (2026-07-01/watch-a.log)"
    assert run(capsys, "DD0A", "--date", "2026-07-01").out == "no watch-log lines on 2026-07-01 (UTC)\n"
    log(root, "2026-07-02", "watch-b.log", ["2026-07-02T10:00:00+00:00 1A01:E3E8 01"])
    out = run(capsys, "DD0A", "--date", "2026-07-02").out
    assert out == "DD0A on any module was in none of the 1 watch log of 1 run day (2026-07-02 to 2026-07-02)\n"


def test_stampless_lines_in_copies_count_once(root, capsys):
    lines = ["2026-12-19T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02", "1A01:DD0A CHANGE 01 -> 02",
             "garbage :DD0A line"]
    log(root, "2026-12-19", "watch-x.log", lines)
    log(root, "2026-12-19", "pi-watch-x.log", lines)
    assert "2 lines of the DID not understood" in run(capsys, "DD0A").err
    assert "1 line of the DID not understood" in run(capsys, "DD0A", "--module", "1A01").err


def test_the_baseline_note_needs_a_value_on_both_sides(root, capsys):
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:00:00+00:00 1A01:DD0A 0d",
        "2026-12-19T10:00:00+00:00 1601:DD0A 0d",
        "2026-12-19T10:00:10+00:00 1A01:DD0A baseline-noise 0d -> no response",
        "2026-12-19T10:00:11+00:00 1601:DD0A baseline-noise 0d -> 02",
    ])
    err = run(capsys, "DD0A").err
    assert "1601:DD0A changed during the baseline" in err and "1A01:DD0A changed during the baseline" not in err
    assert "2 baseline-noise lines of the DID not listed" in err


def test_a_module_that_flaps_starts_a_new_event(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1A01:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:00:01+00:00 1A01:DD0A CHANGE 02 -> 01",
        "2026-12-19T10:00:02+00:00 1A01:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:00:03+00:00 1601:DD0A CHANGE 01 -> 02",
    ])
    out = run(capsys, "DD0A").out.splitlines()
    assert out[0].startswith("2026-12-19T10:00:00Z 01 -> 02  1 module: 1A01")
    assert out[2].startswith("2026-12-19T10:00:02Z 01 -> 02  2 modules: 1601 1A01")


def test_the_truncated_mark_warning_is_printed_once(root, capsys):
    log(root, "2026-12-19", "watch-a.log", ["2026-12-19T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    (root / "runs" / "2026-12-19" / "marks.jsonl").write_text(
        '{"t": trunc\n{"_p4_repaired": true}\n["a list"]\n{"t": "2026-12-19T10:00:05+00:00", "mark": "kept"}\n')
    res = run(capsys, "DD0A")
    assert res.err.count("ignoring a truncated record") == 1 and "    mark +5s kept" in res.out


def test_other_dids_of_the_module_do_not_start_the_window(root, capsys):
    log(root, "2026-12-12", "watch-a.log", [  # 2026-12-12 surround: 1316's 4801 line at 12:48:07 says nothing of DD0A
        "2026-12-12T12:45:50+00:00 connected: 3 reads per pass -> x",
        "2026-12-12T12:45:52+00:00 1316:DD0A 0d",
        "2026-12-12T12:45:54+00:00 1317:DD0A 0d",
        "2026-12-12T12:45:55+00:00 1316:4801 9051",
        "2026-12-12T12:48:07+00:00 1316:4801 CHANGE 9051 -> 9050",
        "2026-12-12T12:48:09+00:00 1317:DD0A CHANGE 0d -> 02",
        "2026-12-12T12:48:19+00:00 ERROR connection lost: receive failed; reconnecting",
        "2026-12-12T12:48:26+00:00 connected: 3 reads per pass -> x",
        "2026-12-12T12:48:27+00:00 1316:4801 CHANGE 9050 -> 9049",  # same pass, before the DD0A line
        "2026-12-12T12:48:27+00:00 1316:DD0A CHANGE 0d -> 02",
    ])
    # clustered by the time it was seen (12:48:27, 18 s after 1317's change), not by the start of its window
    assert run(capsys, "DD0A").out.splitlines()[:2] == [
        "2026-12-12T12:48:09Z 0d -> 02  1 module: 1317  (2026-12-12/watch-a.log)",
        "2026-12-12T12:48:27Z 0d -> 02  1 module: 1316  (2026-12-12/watch-a.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-12T12:48:08Z]"]  # the ERROR line less one pass (3 x 3 s + 2 s)


def test_a_second_reconnect_before_any_reading_keeps_the_first_stop(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:09:00+00:00 1601:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:10:00+00:00 ERROR connection lost: x; reconnecting",
        "2026-12-19T10:20:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:20:01+00:00 ERROR connection lost: x; reconnecting",
        "2026-12-19T10:30:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:30:01+00:00 1A01:DD0A CHANGE 01 -> 02",
    ])
    marks(root, "2026-12-19", [{"t": "2026-12-19T10:12:00+00:00", "mark": "unlocked in first outage"}])
    out = run(capsys, "DD0A", "--module", "1A01").out
    assert "changed somewhere from 2026-12-19T10:09:52Z]\n    mark -1081s unlocked in first outage\n" in out


def test_runs_watching_other_dids_still_bound_the_window(root, capsys):
    log(root, "2026-12-19", "watch-gate.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1201:D938 00",
        "2026-12-19T10:00:01+00:00 1201:D939 05",
        "2026-12-19T10:01:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:01:00+00:00 1201:D939 05",   # a run without D938
        "2026-12-19T10:02:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:02:00+00:00 1201:D938 01",
    ])
    # from the run that read D938 (its D938 line, later than its end less one pass), not the D939-only run in between
    assert run(capsys, "D938").out.splitlines()[0].endswith("changed somewhere from 2026-12-19T10:00:00Z]")


def test_appended_runs_sort_among_other_logs(root, capsys):
    log(root, "2026-12-19", "watch-gate.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1201:D938 00",
        "2026-12-19T10:02:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:02:00+00:00 1201:D938 00",
    ])
    log(root, "2026-12-19", "watch-unattended-x-100100.log", [
        "2026-12-19T10:01:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:01:00+00:00 1201:D938 01",
    ])
    log(root, "2026-12-19", "pi-watch-part.log", [  # a part copy that starts inside the run before: not compared
        "2026-12-19T10:01:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:01:00+00:00 1201:D938 01",
        "2026-12-19T10:01:30+00:00 1201:D938 CHANGE 01 -> 05",
    ])
    res = run(capsys, "D938", "--between-logs")
    lines = res.out.splitlines()
    assert lines[0].startswith("2026-12-19T10:01:00Z 00 -> 01  1 module: 1201")
    assert any(line.startswith("2026-12-19T10:02:00Z 05 -> 00  1 module: 1201  (2026-12-19/watch-gate.log)")
               for line in lines)
    assert "1 watch run not compared with the run before" in res.err
    assert json.loads(run(capsys, "D938", "--json").out)["overlapping_runs"] == 1


def test_an_uncertain_change_holding_an_exact_one_is_dropped(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:00:10+00:00 1A01:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:10:00+00:00 1A01:DD0A CHANGE no response -> 02",
    ])
    log(root, "2026-12-19", "pi-watch-b.log", ["2026-12-19T10:05:00+00:00 1A01:DD0A CHANGE 01 -> 02"])
    res = run(capsys, "DD0A")
    assert res.out.splitlines() == ["2026-12-19T10:05:00Z 01 -> 02  1 module: 1A01  (2026-12-19/pi-watch-b.log)",
                                    "1 event from 1 change of DD0A on any module; times UTC"]
    assert "1 change with no exact time dropped: the exact changes of the module in its window, on any day " \
           "read, form one unbroken chain from its old value to its new one" in res.err
    assert json.loads(run(capsys, "DD0A", "--json").out)["covered_dropped"] == 1


def test_between_logs_with_date_compares_with_any_earlier_day(root, capsys):
    log(root, "2026-12-17", "watch-old.log", ["2026-12-17T10:00:00+00:00 connected: 1 reads per pass -> x",
                                              "2026-12-17T10:00:00+00:00 1A01:DD0A 01"])
    log(root, "2026-12-19", "watch-day.log", ["2026-12-19T09:00:00+00:00 connected: 1 reads per pass -> x",
                                              "2026-12-19T09:00:00+00:00 1A01:DD0A 02"])
    lines = run(capsys, "DD0A", "--date", "2026-12-19", "--between-logs").out.splitlines()
    assert lines == ["2026-12-19T09:00:00Z 01 -> 02  1 module: 1A01  (2026-12-19/watch-day.log)  [1 with no exact "
                     "time: changed somewhere from 2026-12-17T10:00:00Z]",
                     "1 event from 1 change of DD0A on any module; times UTC"]
    assert run(capsys, "DD0A", "--date", "2026-12-17", "--between-logs").out.startswith(
        "DD0A on any module was watched on 1A01")


def test_the_baseline_note_keys_on_the_new_value(root, capsys):
    log(root, "2026-12-19", "watch-b.log", ["2026-12-19T10:00:00+00:00 1A01:DD0A no response",
                                            "2026-12-19T10:00:10+00:00 1A01:DD0A baseline-noise no response -> 02"])
    assert "1A01:DD0A changed during the baseline" in run(capsys, "DD0A").err
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["baseline_ok"] == [{"module": "1A01", "log": "2026-12-19/watch-b.log"}]


def test_masked_values_are_counted_once_each_and_bare_events_in_json(root, capsys):
    log(root, "2026-11-14", "watch-a.log", ["10:00:00 1650:DD0A CHANGE 0123456789ab -> 0123456789cd",
                                            "10:05:00 1650:DD0A CHANGE 0123456789cd -> 0123456789ab"])
    assert "2 values shown as [number hidden]" in run(capsys, "DD0A").err
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["values_masked"] == 2 and data["bare_stamp_events"] == 2


def test_never_changed_names_gap_lines_only_when_there_are_some(root, capsys):
    log(root, "2026-12-19", "watch-a.log", ["2026-12-19T10:00:00+00:00 1A01:DD0A 01",
                                            "2026-12-19T10:00:05+00:00 1A01:DD0A CHANGE 01 -> no response",
                                            "2026-12-19T10:00:09+00:00 1A01:DD0A CHANGE no response -> 01"])
    assert run(capsys, "DD0A").out.endswith("but never changed (gap lines are counted on stderr)\n")


GATE = [  # watch-gate.log: one-pass runs before and after a drive logged in its own file
    "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
    "2026-12-19T10:00:00+00:00 1201:D938 00",
    "2026-12-19T14:00:00+00:00 connected: 1 reads per pass -> x",
    "2026-12-19T14:00:00+00:00 1201:D938 02",
]


def test_runs_are_compared_across_logs_in_time_order(root, capsys):
    log(root, "2026-12-19", "watch-gate.log", GATE)
    log(root, "2026-12-19", "watch-drive1.log", [
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:00+00:00 1201:D938 01",
        "2026-12-19T11:30:00+00:00 1201:D938 CHANGE 01 -> 03",
    ])
    res = run(capsys, "D938", "--between-logs")
    # the gate's second run is compared with the drive (the latest earlier run), never with the gate's first run
    assert res.out.splitlines()[:3] == [
        "2026-12-19T11:00:00Z 00 -> 01  1 module: 1201  (2026-12-19/watch-drive1.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-19T10:00:00Z]",
        "2026-12-19T11:30:00Z 01 -> 03  1 module: 1201  (2026-12-19/watch-drive1.log)",
        "2026-12-19T14:00:00Z 03 -> 02  1 module: 1201  (2026-12-19/watch-gate.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-19T11:30:00Z]"]
    assert "between watch runs appended" not in res.err
    res = run(capsys, "D938")
    assert res.out.splitlines()[0] == "2026-12-19T11:30:00Z 01 -> 03  1 module: 1201  (2026-12-19/watch-drive1.log)"
    assert "2 changes between separate watch logs not listed" in res.err


def test_a_change_back_between_logs_is_not_dropped(root, capsys):
    log(root, "2026-12-19", "watch-gate.log", GATE)
    log(root, "2026-12-19", "watch-drive1.log", [
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:00+00:00 1201:D938 00",
        "2026-12-19T11:30:00+00:00 1201:D938 CHANGE 00 -> 02",
        "2026-12-19T12:00:00+00:00 1201:D938 CHANGE 02 -> 00",
    ])
    data = json.loads(run(capsys, "D938", "--json").out)
    assert data["between_logs"] == 1 and data["covered_dropped"] == 0
    out = run(capsys, "D938", "--between-logs").out
    assert ("2026-12-19T14:00:00Z 00 -> 02  1 module: 1201  (2026-12-19/watch-gate.log)  [1 with no exact time: "
            "changed somewhere from 2026-12-19T12:00:00Z]") in out


def test_the_same_value_in_the_run_between_gives_no_change(root, capsys):
    log(root, "2026-12-19", "watch-gate.log", GATE)
    log(root, "2026-12-19", "watch-drive1.log", [
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:00+00:00 1201:D938 02",
    ])
    res = run(capsys, "D938", "--between-logs")
    assert res.out.splitlines() == [
        "2026-12-19T11:00:00Z 00 -> 02  1 module: 1201  (2026-12-19/watch-drive1.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-19T10:00:00Z]",
        "1 event from 1 change of D938 on any module; times UTC"]


def test_a_run_whose_reads_all_failed_is_never_the_base(root, capsys):
    log(root, "2026-12-19", "watch-gate.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1201:D938 00",
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:00+00:00 1201:D938 no response",
        "2026-12-19T12:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T12:00:00+00:00 1201:D938 02",
    ])
    assert run(capsys, "D938").out.splitlines()[0] == (
        "2026-12-19T12:00:00Z 00 -> 02  1 module: 1201  (2026-12-19/watch-gate.log)  [1 with no exact time: "
        "changed somewhere from 2026-12-19T10:00:00Z]")


def test_a_gap_window_ignores_other_dids_read_after_the_last_good_read(root, capsys):
    lines = ["2026-12-19T10:00:00+00:00 connected: 10 reads per pass -> x"]
    lines += ["2026-12-19T10:00:00+00:00 1A01:43%02d 01" % i for i in range(9)] + ["2026-12-19T10:00:00+00:00 1A01:DD0A 01"]
    lines += ["2026-12-19T10:05:%02d+00:00 1A01:43%02d CHANGE 01 -> no response" % (i + 1, i) for i in range(9)]
    lines += ["2026-12-19T10:05:10+00:00 1A01:DD0A CHANGE 01 -> no response",
              "2026-12-19T10:10:00+00:00 1A01:DD0A CHANGE no response -> 02"]
    log(root, "2026-12-19", "watch-a.log", lines)
    # the gap line less one pass (10 x 3 s + 2 s), not the module's 4308 line at 10:05:09
    assert run(capsys, "DD0A").out.splitlines()[0].endswith("changed somewhere from 2026-12-19T10:04:38Z]")


def test_copies_of_marks_count_once(root, capsys):
    log(root, "2026-12-19", "watch-a.log", ["2026-12-19T10:00:00+00:00 1A01:DD0A CHANGE 01 -> 02"])
    marks(root, "2026-12-19", [{"t": "2026-12-19T10:00:05+00:00", "mark": "locked"}])
    (root / "runs" / "2026-12-19" / "pi-marks.jsonl").write_text(
        json.dumps({"t": "2026-12-19T10:00:05+00:00", "mark": "locked"}) + "\n"
        + json.dumps({"t": "2026-12-19T10:00:06+00:00", "mark": "from the laptop"}) + "\n")
    assert run(capsys, "DD0A").out.splitlines()[1:3] == ["    mark +5s locked", "    mark +6s from the laptop"]


def test_date_reads_marks_of_the_days_read_and_of_each_window(root, capsys):
    log(root, "2026-12-18", "watch-a.log", [
        "2026-12-18T00:00:30+00:00 connected: 1 reads per pass -> x",
        "2026-12-18T00:00:30+00:00 1A01:DD0A 05"])
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T23:59:30+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T23:59:30+00:00 1A01:DD0A 0d"])
    marks(root, "2026-12-17", [{"t": "2026-12-17T23:59:50+00:00", "mark": "before the window's day"}])
    marks(root, "2026-12-22", [{"t": "2026-12-19T23:59:55+00:00", "mark": "misfiled two days later"}])
    out = run(capsys, "DD0A", "--date", "2026-12-19", "--between-logs").out
    assert "before the window's day" in out and "misfiled" not in out
    assert "before the window's day" not in run(capsys, "DD0A", "--date", "2026-12-19").out


def test_date_counts_changes_from_older_logs_as_between_logs_lists_them(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-16T10:05:00+00:00 1A01:DD0A CHANGE 01 -> 03"])
    log(root, "2026-12-16", "pi-watch-a.log", [  # a part copy: overlaps, on a day not chosen
        "2026-12-16T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T10:00:00+00:00 1A01:DD0A 01"])
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 02"])
    data = json.loads(run(capsys, "DD0A", "--date", "2026-12-19", "--json").out)
    assert data["between_logs"] == 1 and data["overlapping_runs"] == 0
    assert json.loads(run(capsys, "DD0A", "--json").out)["overlapping_runs"] == 1
    out = run(capsys, "DD0A", "--date", "2026-12-19", "--between-logs").out
    assert out.startswith("2026-12-19T10:00:00Z 03 -> 02  1 module: 1A01  (2026-12-19/watch-b.log)")


def test_at_most_ten_marks_per_event_nearest_first(root, capsys):
    log(root, "2026-12-19", "watch-a.log", ["2026-12-19T10:00:00+00:00 1A01:DD0A CHANGE 01 -> 02"])
    marks(root, "2026-12-19", [{"t": "2026-12-19T10:00:%02d+00:00" % s, "mark": "m%d" % s} for s in range(13)]
          + [{"t": "2026-12-19T09:59:58+00:00", "mark": "before"}])
    out = run(capsys, "DD0A").out.splitlines()
    assert out[1:12] == ["    mark -2s before"] + ["    mark +%ds m%d" % (s, s) for s in range(9)] + [
        "    ... 4 more marks in the window"]
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert len(data["events"][0]["marks"]) == 14


def test_repeats_within_one_log_are_kept_and_copies_collapse(root, capsys):
    lines = [  # the shape of a 2026-12-08 watch: the same change three times in one second
        "2026-12-08T09:37:50+00:00 connected: 2 reads per pass -> x",
        "2026-12-08T09:37:50+00:00 1012:D963 95",
        "2026-12-08T09:37:56+00:00 1012:D963 CHANGE 95 -> 96",
        "2026-12-08T09:37:57+00:00 1012:D963 CHANGE 96 -> 95",
        "2026-12-08T09:37:57+00:00 1012:D963 CHANGE 95 -> 96",
        "2026-12-08T09:37:57+00:00 1012:D963 CHANGE 96 -> 95",
        "2026-12-08T09:37:58+00:00 1012:D963 CHANGE 95 -> 96",
    ]
    log(root, "2026-12-08", "watch-a.log", lines)
    log(root, "2026-12-08", "pi-watch-a.log", lines)
    data = json.loads(run(capsys, "D963", "--json", "--gap", "0").out)
    assert data["changes"] == 5
    assert [(e["t"][11:19], e["old"], e["new"]) for e in data["events"]] == [
        ("09:37:56", "95", "96"), ("09:37:57", "96", "95"), ("09:37:57", "95", "96"), ("09:37:57", "96", "95"),
        ("09:37:58", "95", "96")]
    assert all(e["logs"] == ["2026-12-08/pi-watch-a.log", "2026-12-08/watch-a.log"] for e in data["events"])


def test_repeated_gap_lines_in_one_log_count_each(root, capsys):
    lines = ["2026-12-08T09:00:00+00:00 1012:D963 95",
             "2026-12-08T09:00:01+00:00 1012:D963 CHANGE 95 -> no response",
             "2026-12-08T09:00:01+00:00 1012:D963 CHANGE no response -> 95",
             "2026-12-08T09:00:01+00:00 1012:D963 CHANGE 95 -> no response"]
    log(root, "2026-12-08", "watch-a.log", lines)
    log(root, "2026-12-08", "pi-watch-a.log", lines)
    assert json.loads(run(capsys, "D963", "--json").out)["gap_lines"] == 3


def test_date_on_days_apart_reads_the_days_between_for_runs_only(root, capsys):
    for day, value in (("2026-12-10", "01"), ("2026-12-13", "03"), ("2026-12-17", "02")):
        log(root, day, "watch-%s.log" % day[-2:], [
            "%sT10:00:00+00:00 connected: 1 reads per pass -> x" % day,
            "%sT10:00:00+00:00 1A01:DD0A %s" % (day, value)])
    data = json.loads(run(capsys, "DD0A", "--date", "2026-12-10,2026-12-17", "--between-logs", "--json").out)
    # the 2026-12-17 run is compared with the 2026-12-13 run between the dates, which is not itself listed
    assert [(e["t"][:10], e["old"], e["new"]) for e in data["events"]] == [("2026-12-17", "03", "02")]


def test_a_run_ends_at_its_last_connection_that_read(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:00:00+00:00 1601:DD0A 01",
        "2026-12-19T10:10:00+00:00 ERROR connection lost: x; reconnecting",
        "2026-12-19T10:10:05+00:00 connected: 2 reads per pass -> x",  # same run: 1A01 is still read, unchanged
        "2026-12-19T10:20:00+00:00 1601:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:30:00+00:00 connected: 2 reads per pass -> x",  # a new run
        "2026-12-19T10:30:00+00:00 1A01:DD0A 05",
        "2026-12-19T10:30:00+00:00 1601:DD0A 02",
    ])
    # from the end of the run's last connection (10:20:00) less one pass (2 x 3 s + 2 s), not from 10:10:00
    assert ("2026-12-19T10:30:00Z 01 -> 05  1 module: 1A01  (2026-12-19/watch-a.log)  [1 with no exact time: "
            "changed somewhere from 2026-12-19T10:19:52Z]") in run(capsys, "DD0A").out


def test_a_change_after_another_keys_second_line_is_exact(root, capsys):
    lines = ["2026-12-19T12:45:48+00:00 connected: 137 reads per pass -> x",  # bound: 137 x 3 s + 2 s = 413 s
             "2026-12-19T12:45:48+00:00 1344:DD0A 01",
             "2026-12-19T12:45:48+00:00 1A01:DD0A 01",
             "2026-12-19T12:45:48+00:00 1001:DD02 00000001"]
    lines += ["2026-12-19T12:47:00+00:00 ERROR connection lost: x; reconnecting",
              "2026-12-19T12:48:26+00:00 connected: 137 reads per pass -> x",
              "2026-12-19T12:48:27+00:00 1001:DD02 CHANGE 00000001 -> 00000002",  # first pass
              "2026-12-19T12:48:28+00:00 1A01:DD0A CHANGE 01 -> 02",              # first pass: no exact time
              "2026-12-19T12:48:30+00:00 1001:DD02 CHANGE 00000002 -> 00000003",  # second line: first pass over
              "2026-12-19T12:50:00+00:00 1344:DD0A CHANGE 01 -> 02"]              # +94 s after it: exact
    log(root, "2026-12-19", "watch-unattended-surround-124548.log", lines)
    out = run(capsys, "DD0A", "--module", "1344").out.splitlines()
    assert out[0] == "2026-12-19T12:50:00Z 01 -> 02  1 module: 1344  (2026-12-19/watch-unattended-surround-124548.log)"
    data = json.loads(run(capsys, "DD0A", "--module", "1A01", "--json").out)
    assert data["after_break"] == 1


def test_a_connection_that_drops_before_reading_every_key_keeps_the_earlier_stop(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:00:01+00:00 1650:DD0B 05",
        "2026-12-19T10:05:00+00:00 ERROR connection lost; reconnecting",
        "2026-12-19T10:05:10+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:05:11+00:00 1650:DD0B CHANGE 05 -> 06",  # read one key, then dropped before DD0A
        "2026-12-19T10:05:12+00:00 ERROR connection lost; reconnecting",
        "2026-12-19T10:06:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:06:01+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    # DD0A was last surely read before the first ERROR: that line less one pass (2 x 3 s + 2 s)
    assert data["events"][0]["uncertain_from"] == "2026-12-19T10:04:52Z"


def test_a_run_still_polling_when_another_log_starts_overlaps_it(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:00:00+00:00 1650:DD0B 05",
        "2026-12-19T10:10:00+00:00 1650:DD0B CHANGE 05 -> 06",
        "2026-12-19T10:20:00+00:00 1650:DD0B CHANGE 06 -> 07",
    ])
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:10:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:10:00+00:00 1650:DD0A 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json", "--between-logs").out)
    assert data["events"] == [] and data["overlapping_runs"] == 1


def test_copies_that_disagree_on_timing_keep_the_window(root, capsys):
    full = [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1650:DD0A 0d",
        "2026-12-19T10:10:00+00:00 ERROR connection lost; reconnecting",
        "2026-12-19T10:10:05+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:10:05+00:00 1650:DD0A CHANGE 0d -> 02",
    ]
    log(root, "2026-12-19", "watch-a.log", full)
    for name in ("pi-watch-a.log", "zz-watch-a.log"):  # a part copy from the reconnect on, read first or last
        log(root, "2026-12-19", name, full[3:])
        data = json.loads(run(capsys, "DD0A", "--json").out)
        assert data["events"][0]["uncertain"] == 1 and data["events"][0]["uncertain_from"] == "2026-12-19T10:09:55Z"
        (root / "runs" / "2026-12-19" / name).unlink()


def test_a_gap_change_is_kept_when_the_value_flapped_back_inside_its_window(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:01:00+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:10:00+00:00 1650:DD0A CHANGE no response -> 02",
    ])
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:02:00+00:00 1650:DD0A 01",
        "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:05:00+00:00 1650:DD0A CHANGE 02 -> 01",
    ])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["covered_dropped"] == 0
    assert [(e["t"], e["old"], e["new"]) for e in data["events"]][-1] == ("2026-12-19T10:10:00Z", "01", "02")


def test_date_drops_a_gap_change_covered_by_an_exact_change_the_day_before(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T23:58:00+00:00 1650:DD0A 01",
        "2026-12-16T23:59:00+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-17T00:01:00+00:00 1650:DD0A CHANGE no response -> 02",
    ])
    log(root, "2026-12-16", "watch-b.log", [
        "2026-12-16T23:59:10+00:00 1650:DD0A 01",
        "2026-12-16T23:59:30+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    full = json.loads(run(capsys, "DD0A", "--json").out)
    day = json.loads(run(capsys, "DD0A", "--json", "--date", "2026-12-17").out)
    assert full["covered_dropped"] == day["covered_dropped"] == 1 and day["events"] == []


def test_marks_are_read_from_every_day_the_window_reaches(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T23:00:00+00:00 1650:DD0A 01",
        "2026-12-16T23:00:05+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    marks(root, "2026-12-18", [{"t": "2026-12-18T01:00:00+00:00", "mark": "two days on"}])
    data = json.loads(run(capsys, "DD0A", "--json", "--date", "2026-12-16", "--window", "172800").out)
    assert [m["mark"] for m in data["events"][0]["marks"]] == ["two days on"]


def test_a_new_run_on_a_module_left_out_still_ends_the_run_before():
    lines = [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:05:00+00:00 1A01:DD0A CHANGE 01 -> 02",
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:00+00:00 1A01:DD0A 02",  # a new watch run of 1A01 only
        "2026-12-19T11:30:00+00:00 1A01:DD0A CHANGE 02 -> 0d",
    ]
    for modules in (None, {"1650"}):
        stats = analysis.event_stats()
        analysis.did_changes(lines, datetime.date(2026, 12, 19), "DD0A", "d/watch-a.log", stats, modules)
        (span,) = [s for s in stats["spans"] if s.module == "1650"]
        assert span.run_end == datetime.datetime(2026, 12, 19, 10, 5), modules


def test_date_lists_lines_of_a_watch_that_ran_through_two_midnights(root, capsys):
    log(root, "2026-12-15", "watch-a.log", [
        "2026-12-15T23:00:00+00:00 1650:DD0A 01",
        "2026-12-17T10:00:00+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    out = run(capsys, "DD0A", "--date", "2026-12-17").out
    assert out.splitlines()[0] == "2026-12-17T10:00:00Z 01 -> 02  1 module: 1650  (2026-12-15/watch-a.log)"


def test_a_part_copy_with_the_same_start_does_not_hide_a_change_between_runs(root, capsys):
    full = [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:00+00:00 1650:DD0A 02",
        "2026-12-19T11:30:00+00:00 1650:DD0A CHANGE 02 -> 0d",
    ]
    log(root, "2026-12-19", "watch-a.log", full)
    log(root, "2026-12-19", "pi-watch-a.log", full[2:4])  # the second run only, cut short
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["between_runs"] == 1 and data["between_logs"] == 0
    assert ("2026-12-19T11:00:00Z", "01", "02") in [(e["t"], e["old"], e["new"]) for e in data["events"]]


def test_marks_are_read_from_every_day_a_window_with_no_exact_time_reaches(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [
        "2026-12-16T10:00:00+00:00 1650:DD0A 01",
        "2026-12-16T10:01:00+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-16T12:00:00+00:00 1650:DD0A CHANGE no response -> 02",
    ])
    marks(root, "2026-12-14", [{"t": "2026-12-14T12:00:00+00:00", "mark": "before"}])
    marks(root, "2026-12-18", [{"t": "2026-12-18T11:00:00+00:00", "mark": "after"}])
    data = json.loads(run(capsys, "DD0A", "--json", "--date", "2026-12-16", "--window", "172800").out)
    assert [m["mark"] for m in data["events"][0]["marks"]] == ["before", "after"]


def test_date_uses_exact_changes_in_older_folders_as_evidence(root, capsys):
    log(root, "2026-12-16", "watch-a.log", [  # a watch that ran through two midnights
        "2026-12-16T23:00:00+00:00 1650:DD0A 01",
        "2026-12-16T23:30:00+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-18T01:00:00+00:00 1650:DD0A CHANGE no response -> 02",
    ])
    log(root, "2026-12-16", "watch-b.log", [
        "2026-12-16T23:40:00+00:00 1650:DD0A 01",
        "2026-12-16T23:50:00+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json", "--date", "2026-12-18").out)
    assert data["covered_dropped"] == 1 and data["events"] == []


def test_a_change_after_a_short_connection_keeps_the_modules_own_read_as_its_window_start(root, capsys):
    log(root, "2026-12-16", "watch-w.log", [
        "2026-12-16T09:59:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T09:59:00+00:00 1A01:DD0A 01",
        "2026-12-16T10:00:00+00:00 1A01:DD0A CHANGE 01 -> 02",
        "2026-12-16T10:00:05+00:00 ERROR connection lost: x; reconnecting",
        "2026-12-16T10:00:10+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T10:00:11+00:00 1A01:DD0A CHANGE 02 -> 01",
        "2026-12-16T10:00:12+00:00 ERROR connection lost: x; reconnecting",
        "2026-12-16T10:00:20+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T10:00:21+00:00 1A01:DD0A CHANGE 01 -> 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["covered_dropped"] == 0
    assert data["events"][-1]["new"] == "02" and data["events"][-1]["uncertain_from"] == "2026-12-16T10:00:11Z"


def test_a_part_copy_is_never_the_run_compared_with(root, capsys):
    orig = [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:01+00:00 1A01:DD0A 01",
        "2026-12-19T10:00:01+00:00 1A01:F100 05",
        "2026-12-19T10:05:00+00:00 ERROR connection lost; reconnecting",
        "2026-12-19T10:10:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:10:01+00:00 1A01:DD0A CHANGE 01 -> no response",
    ]
    log(root, "2026-12-19", "watch-orig.log", orig)
    log(root, "2026-12-19", "watch-part.log", orig[4:])
    log(root, "2026-12-19", "watch-later.log", [
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:01+00:00 1A01:DD0A 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json", "--between-logs").out)
    assert data["events"][0]["uncertain_from"] == "2026-12-19T10:04:52Z"


def test_a_run_ends_at_its_last_connection_that_read_every_key(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:01+00:00 1A01:F100 05",
        "2026-12-19T10:00:01+00:00 1A01:DD0A 01",
        "2026-12-19T10:29:59+00:00 1A01:F100 CHANGE 05 -> 06",
        "2026-12-19T10:30:00+00:00 ERROR connection lost; reconnecting",
        "2026-12-19T10:31:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:31:01+00:00 1A01:F100 CHANGE 06 -> 07",  # then dropped before reaching DD0A
        "2026-12-19T10:31:05+00:00 ERROR connection lost; reconnecting",
    ])
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:01+00:00 1A01:DD0A 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json", "--between-logs").out)
    assert data["events"][0]["uncertain_from"] == "2026-12-19T10:29:52Z"


def test_a_change_is_not_dropped_by_exact_changes_that_do_not_start_from_its_old_value(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1001:DD0A 01",
        "2026-12-19T10:05:00+00:00 1001:DD0A CHANGE 01 -> no response",
        "2026-12-19T12:00:00+00:00 1001:DD0A CHANGE no response -> 04",
    ])
    log(root, "2026-12-19", "watch-b.log", [  # another watch that held the gateway in between
        "2026-12-19T11:00:01+00:00 1001:DD0A 02",
        "2026-12-19T11:10:00+00:00 1001:DD0A CHANGE 02 -> 03",
        "2026-12-19T11:20:00+00:00 1001:DD0A CHANGE 03 -> 04",
    ])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["covered_dropped"] == 0
    assert ("2026-12-19T12:00:00Z", "01", "04") in [(e["t"], e["old"], e["new"]) for e in data["events"]]


def test_a_change_into_the_old_value_at_the_window_start_does_not_block_a_drop(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1650:DD0A 05",
        "2026-12-19T10:00:30+00:00 1650:DD0A CHANGE 05 -> 01",
        "2026-12-19T10:00:31+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:10:00+00:00 1650:DD0A CHANGE no response -> 02",
    ])
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:02:00+00:00 1650:DD0A 01",
        "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["covered_dropped"] == 1
    assert [(e["t"], e["new"]) for e in data["events"] if e["old"] == "01"] == [("2026-12-19T10:03:00Z", "02")]


def test_a_connection_that_logged_nothing_but_outlasted_its_first_pass_sets_the_stop(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T13:00:00+00:00 ERROR connection lost; reconnecting",
        "2026-12-19T13:01:00+00:00 connected: 1 reads per pass -> x",  # polled for two hours, nothing changed
        "2026-12-19T15:00:00+00:00 ERROR connection lost; reconnecting",
        "2026-12-19T15:01:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T15:01:01+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["events"][0]["uncertain_from"] == "2026-12-19T14:59:55Z"


def test_exact_changes_in_one_second_cover_a_change_with_no_exact_time(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:01:00+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:10:00+00:00 1650:DD0A CHANGE no response -> 0d",
    ])
    log(root, "2026-12-19", "watch-b.log", [
        "2026-12-19T10:02:00+00:00 1650:DD0A 01",
        "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 02 -> 0d",
    ])
    assert json.loads(run(capsys, "DD0A", "--json").out)["covered_dropped"] == 1


def test_a_new_watch_stalling_in_its_first_read_does_not_end_the_run_before(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",  # a new watch; its first read stalls
        "2026-12-19T11:00:10+00:00 ERROR connection lost: x; reconnecting",
        "2026-12-19T11:00:11+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T11:00:11+00:00 1650:DD0A 02",
    ])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["events"][0]["uncertain_from"] == "2026-12-19T10:00:00Z"


def test_a_run_appended_in_the_second_the_one_before_ended_is_compared(root, capsys):
    log(root, "2026-12-19", "watch-gate.log", [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1201:D938 01",
        "2026-12-19T10:00:01+00:00 1631:D003 05",  # the run's last read, in the second the next run starts
        "2026-12-19T10:00:01+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:01+00:00 1201:D938 02",
    ])
    data = json.loads(run(capsys, "D938", "--json").out)
    assert data["between_runs"] == 1 and data["overlapping_runs"] == 0


def test_exact_changes_must_chain_in_order_to_cover(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:01:00+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:10:00+00:00 1650:DD0A CHANGE no response -> 02",
    ])
    log(root, "2026-12-19", "watch-b.log", [  # 01 -> 02 -> 01 in one second: ends at 01, so a later 02 is new
        "2026-12-19T10:02:00+00:00 1650:DD0A 01",
        "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 02 -> 01",
    ])
    assert json.loads(run(capsys, "DD0A", "--json").out)["covered_dropped"] == 0


def test_marks_reach_past_the_events_latest_change(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:00:00+00:00 1A01:DD0A 01",
        "2026-12-19T10:05:00+00:00 1650:DD0A CHANGE 01 -> 02",
        "2026-12-19T10:05:08+00:00 1A01:DD0A CHANGE 01 -> 02",
    ])
    marks(root, "2026-12-19", [{"t": "2026-12-19T10:05:05+00:00", "mark": "between"}])
    data = json.loads(run(capsys, "DD0A", "--json", "--window", "0").out)
    assert [m["mark"] for m in data["events"][0]["marks"]] == ["between"]


def test_marks_filed_by_local_date_a_day_after_the_window_are_read(root, capsys):
    log(root, "2026-06-19", "watch-a.log", [
        "2026-06-19T23:09:00+00:00 1650:DD0A 01",
        "2026-06-19T23:10:00+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    marks(root, "2026-06-21", [{"t": "2026-06-20T23:05:00+00:00", "mark": "local 00:05"}])  # BST: next local day
    data = json.loads(run(capsys, "DD0A", "--json", "--date", "2026-06-19", "--window", "86400").out)
    assert [m["mark"] for m in data["events"][0]["marks"]] == ["local 00:05"]


def test_exact_changes_from_two_logs_in_one_second_do_not_cover(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [  # a gap window 01 -> 03 from 10:00 to 10:10
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:01:00+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:10:00+00:00 1650:DD0A CHANGE no response -> 03",
    ])
    log(root, "2026-12-19", "watch-b.log", ["2026-12-19T10:02:00+00:00 1650:DD0A 01",
                                            "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    log(root, "2026-12-19", "watch-c.log", ["2026-12-19T10:02:30+00:00 1650:DD0A 02",
                                            "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 02 -> 03"])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert data["covered_dropped"] == 0
    assert ("2026-12-19T10:10:00Z", "01", "03") in [(e["t"], e["old"], e["new"]) for e in data["events"]]


def test_a_part_copy_starting_in_the_second_the_run_ended_lists_nothing(root, capsys):
    run_lines = [
        "2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-19T10:00:00+00:00 1201:D938 01",
        "2026-12-19T10:00:01+00:00 1631:D003 05",
    ]
    log(root, "2026-12-19", "watch-gate.log", run_lines)
    log(root, "2026-12-19", "pi-watch-part.log", ["2026-12-19T10:00:01+00:00 1201:D938 01"])  # same value: a copy
    data = json.loads(run(capsys, "D938", "--json", "--between-logs").out)
    assert data["between_logs"] == 0 and data["between_runs"] == 0 and data["events"] == []


def test_marks_are_bounded_by_the_events_latest_change(root, capsys):
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T23:59:00+00:00 1650:DD0A 01",
        "2026-12-19T23:59:50+00:00 1650:DD0A CHANGE 01 -> 02",
    ])
    marks(root, "2026-12-19", [{"t": "2026-12-19T23:59:51+00:00", "mark": "a second late"},
                               {"t": "2026-12-20T00:01:30+00:00", "mark": "past the window"}])
    assert json.loads(run(capsys, "DD0A", "--json", "--window", "0").out)["events"][0]["marks"] == []
    data = json.loads(run(capsys, "DD0A", "--json", "--window", "60").out)
    assert [m["mark"] for m in data["events"][0]["marks"]] == ["a second late"]


def test_a_marks_copy_filed_under_another_day_is_read(root, capsys):
    log(root, "2026-12-17", "watch-a.log", ["2026-12-17T10:05:00+00:00 1650:DD0A CHANGE 01 -> 02"])
    marks(root, "2026-12-18", [{"t": "2026-12-17T10:05:05+00:00", "mark": "pulled a day later"}])
    data = json.loads(run(capsys, "DD0A", "--json").out)
    assert [m["mark"] for m in data["events"][0]["marks"]] == ["pulled a day later"]


def test_a_part_copy_ending_mid_second_does_not_break_a_chain(root, capsys):
    full = ["2026-12-19T10:02:00+00:00 1650:DD0A 01",
            "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 01 -> 02",
            "2026-12-19T10:03:00+00:00 1650:DD0A CHANGE 02 -> 03"]
    log(root, "2026-12-19", "watch-x.log", full)
    log(root, "2026-12-19", "pi-watch-x.log", full[:2])  # pulled while the watch was still writing
    log(root, "2026-12-19", "watch-a.log", [
        "2026-12-19T10:00:00+00:00 1650:DD0A 01",
        "2026-12-19T10:01:00+00:00 1650:DD0A CHANGE 01 -> no response",
        "2026-12-19T10:10:00+00:00 1650:DD0A CHANGE no response -> 03",
    ])
    assert json.loads(run(capsys, "DD0A", "--json").out)["covered_dropped"] == 1


def test_runs_of_one_log_meeting_in_one_second_are_compared_in_file_order(root, capsys):
    log(root, "2026-12-16", "watch-gate.log", [  # back-to-back runs of one log, both reading DD0A in one second
        "2026-12-16T10:00:00+00:00 connected: 2 reads per pass -> x",
        "2026-12-16T10:00:00+00:00 1201:D938 00",
        "2026-12-16T10:00:01+00:00 1650:DD0B 01",
        "2026-12-16T10:00:01+00:00 connected: 2 reads per pass -> x",
        "2026-12-16T10:00:01+00:00 1650:DD0B 02",
        "2026-12-16T10:00:02+00:00 1201:D938 00",
    ])
    data = json.loads(run(capsys, "DD0B", "--json").out)
    assert [(e["t"], e["old"], e["new"]) for e in data["events"]] == [("2026-12-16T10:00:01Z", "01", "02")]


def test_a_part_copy_cut_inside_the_runs_last_second_is_not_the_base(root, capsys):
    full = [
        "2026-12-16T10:00:00+00:00 connected: 1 reads per pass -> x",
        "2026-12-16T10:00:00+00:00 1650:DD0A 0d",
        "2026-12-16T10:00:05+00:00 1650:DD0A CHANGE 0d -> 02",
        "2026-12-16T10:00:05+00:00 1650:DD0A CHANGE 02 -> 01",
    ]
    log(root, "2026-12-16", "watch-drive.log", full)
    log(root, "2026-12-16", "pi-watch-drive.log", full[:3])
    log(root, "2026-12-16", "watch-b.log", ["2026-12-16T11:00:00+00:00 connected: 1 reads per pass -> x",
                                            "2026-12-16T11:00:00+00:00 1650:DD0A 02"])
    data = json.loads(run(capsys, "DD0A", "--json", "--between-logs").out)
    assert ("2026-12-16T11:00:00Z", "01", "02") in [(e["t"], e["old"], e["new"]) for e in data["events"]]


def test_a_steady_watch_starting_in_the_second_another_stopped_lists_one_change(root, capsys):
    log(root, "2026-12-19", "watch-a.log", ["2026-12-19T10:00:00+00:00 connected: 1 reads per pass -> x",
                                            "2026-12-19T10:00:00+00:00 1201:D938 00",
                                            "2026-12-19T10:00:10+00:00 1201:D938 CHANGE 00 -> 01"])
    log(root, "2026-12-19", "watch-b.log", ["2026-12-19T10:00:10+00:00 connected: 2 reads per pass -> x",
                                            "2026-12-19T10:00:10+00:00 1201:D938 02",
                                            "2026-12-19T10:00:10+00:00 1631:D003 05",
                                            "2026-12-19T10:40:00+00:00 1631:D003 CHANGE 05 -> 06"])
    log(root, "2026-12-19", "watch-c.log", ["2026-12-19T11:00:00+00:00 connected: 1 reads per pass -> x",
                                            "2026-12-19T11:00:00+00:00 1201:D938 02"])
    data = json.loads(run(capsys, "D938", "--json", "--between-logs").out)
    assert [(e["old"], e["new"]) for e in data["events"] if e["uncertain"]].count(("01", "02")) <= 1
