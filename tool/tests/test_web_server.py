"""Headlamp matrix frames for the status page (web/server.py matrix_logs), from watch logs in the recorded format."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web"))
import server  # noqa: E402

A = "11" * 32 + "ff" * 52
B = "22" * 32 + "ff" * 52


def test_matrix_logs_reads_new_values_and_skips_other_dids(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.matrix_cache.clear()
    day = tmp_path / "runs" / "2026-11-14"
    day.mkdir(parents=True)
    log = day / "watch-x.log"
    log.write_text("\n".join([
        "10:00:00 1BB3:7022 %s" % A,
        "10:00:01 1BB4:7022 CHANGE %s -> %s" % (A, B),
        "10:00:02 1BB5:7022 %s" % A,
        "10:00:03 1BB3:7023 %s" % A,
        "10:00:05 1BB3:7022 noisy %s -> %s" % (A, B),
        "10:00:06 1BB4:7022 CHANGE %s -> NRC 22" % B,
        "10:00:07 1BB4:7022 MUTED after %s -> %s (6 changes in 10s)" % (B, A),
        "10:00:02 1631:D003 0d44  [vehicle_speed=47.75625 km/h]",
        "10:00:09 1631:D003 CHANGE 0d44 -> no response",
        "2026-11-14T10:00:10+00:00 1BB3:7022 %s" % A,  # watch logs now carry an ISO date and offset
    ]) + "\n")
    (day / "watch-empty.log").write_text("10:00:00 1601:E36E 0000\n")
    got = server.matrix_logs()
    assert [g["name"] for g in got] == ["2026-11-14/watch-x.log"]
    assert got[0]["frames"] == [["10:00:00", "1BB3", "11" * 32], ["10:00:01", "1BB4", "22" * 32],
                                ["10:00:05", "1BB3", "22" * 32], ["10:00:06", "1BB4", "ff" * 32], ["10:00:07", "1BB4", "11" * 32],
                                ["10:00:10", "1BB3", "11" * 32]]
    assert got[0]["speed"] == [["10:00:02", 47.8], ["10:00:09", None]]
    with open(log, "a") as f:
        f.write("10:00:11 1BB3:7022 %s\n" % B)
    assert server.matrix_logs()[0]["frames"][-1] == ["10:00:11", "1BB3", "22" * 32]


def test_charge_sessions_decodes_points_and_splits_on_gaps(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.charge_cache.clear()
    day = tmp_path / "runs" / "2026-11-15"
    day.mkdir(parents=True)
    temps = "1d4c" + "1f40" * 27 + "ffff" * 2  # 25.0 C then 30.0 C x27, padding dropped
    cells = "0eb3" + "0ea6" * 109 + "ffff" * 20
    (day / "watch-unattended-charge-131200.log").write_text("\n".join([
        "2026-11-15T13:12:01+00:00 1635:4801 3455  [hv_soc=26.794%]",
        "2026-11-15T13:12:01+00:00 1635:497C 99ca  [pack_voltage=393.7 V]",
        "2026-11-15T13:12:01+00:00 1635:489C 0cd0a3c0  [charge_power_limit_kw=215.0 kW]",
        "2026-11-15T13:12:01+00:00 1635:EE83 %s" % temps,
        "2026-11-15T13:12:02+00:00 1635:4802 309b  [pack_current=-394.1 A]",
        "2026-11-15T13:12:02+00:00 1635:DA31 %s" % cells,  # same second: replaces the 4802 point
        "2026-11-15T13:12:03+00:00 1601:E36E 0000",  # other modules ignored
        "2026-11-15T13:40:08+00:00 1635:4802 CHANGE 397e -> 405f  [pack_current=9.5 A]",  # > 15 min later: new session
        "2026-11-15T13:40:09+00:00 1635:4802 CHANGE 405f -> no response",
    ]) + "\n")
    got = server.charge_sessions()
    assert len(got) == 2 and len(got[0]["points"]) == 1  # newest first
    assert len(got[1]["points"]) == 1  # 4802 and DA31 in the same second share one point
    p = got[1]["points"][0]
    assert p["soc"] == 26.79 and p["amps"] == -394.1 and p["volts"] == 393.7 and p["limit"] == 215.0
    assert p["kw"] == round(394.1 * 393.7 / 1000, 1)
    assert (p["tmin"], p["tmax"]) == (25.0, 30.0) and (p["cmin"], p["cmax"]) == (3.75, 3.763)
    assert got[1]["points"][0]["e"] == 1794748322.0  # 13:12:02 UTC, whatever the local zone
    assert got[0]["points"][0]["amps"] == 9.5


def test_charge_sessions_honours_offsets_and_reloads_appended_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.charge_cache.clear()
    day = tmp_path / "runs" / "2026-11-15"
    day.mkdir(parents=True)
    log = day / "watch-unattended-charge-1.log"
    log.write_text("2026-11-15T13:12:02+00:00 1635:4802 309b\n"
                   "13:12:03 1635:4802 309c\n")  # old undated format: skipped
    got = server.charge_sessions()
    assert [pt["e"] for pt in got[0]["points"]] == [1794748322.0]
    with open(log, "a") as f:
        f.write("2026-11-15T14:13:02+01:00 1635:4801 3455\n")  # = 13:13:02 UTC; steady current, new point anyway
    pts = server.charge_sessions()[0]["points"]
    assert [pt["e"] for pt in pts] == [1794748322.0, 1794748382.0]
    assert pts[1]["amps"] == -394.1 and pts[1]["soc"] == 26.79


def test_charge_sessions_drops_failed_reads_and_other_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.charge_cache.clear()
    day = tmp_path / "runs" / "2026-11-15"
    day.mkdir(parents=True)
    (day / "watch-unattended-charge-1.log").write_text("\n".join([
        "2026-11-15T13:12:01+00:00 1635:497C 99ca",
        "2026-11-15T13:12:02+00:00 1635:4802 309b",
        "2026-11-15T13:12:03+00:00 1635:497C CHANGE 99ca -> no response",  # failed: voltage must not linger
        "2026-11-15T13:12:04+00:00 1635:489C 0cd0",  # short: dropped
        "2026-11-15T13:12:05+00:00 1635:4802 CHANGE 309b -> 309c",
        "2026-13-15T13:12:06+00:00 1635:4802 309d",  # impossible date: skipped, endpoint still works
    ]) + "\n")
    (day / "watch-discharge-1.log").write_text("2026-11-15T13:12:10+00:00 1635:4802 4100\n")
    (day / "watch-chargelid-1.log").write_text("2026-11-15T13:12:10+00:00 1635:4802 4100\n")
    pts = server.charge_sessions()[0]["points"]
    assert [p["t"][-2:] for p in pts] == ["02", "03", "04", "05"]  # nothing from the discharge/chargelid logs at :10
    assert [p.get("volts") for p in pts] == [393.7, None, None, None]  # a failed read clears its DID at once
    assert all("limit" not in p for p in pts) and pts[-1]["amps"] == -394.0


def test_numeric_skips_not_available_and_reads_only_the_first_signal():
    assert server.numeric("ffff", "not available") is None
    assert server.numeric("7fff7fff", "not available; brake_pressure_1675_b=not available") is None
    assert server.numeric("7fff0165", "not available; brake_pressure_1675_b=357") is None
    assert server.numeric("015d7fff", "349; brake_pressure_1675_b=not available") == 349.0
    assert server.numeric("0f7a", "55.715625 km/h") == 55.715625
    assert server.numeric("42", "pressed") == 66.0


def test_scanner_state_follows_the_last_gateway_event_and_current_task():
    asleep = ["2026-12-07 12:00:00 gateway answers", "2026-12-07 12:05:00 waiting for the gateway at 169.254.19.1"]
    assert server.scanner_state(asleep, "idle: all scans done")[0] == "asleep"
    up = asleep + ["2026-12-07 12:10:00 gateway answers"]
    assert server.scanner_state(up, "watch charge (120s)") == ("charging", "Charging: charge watch")
    assert server.scanner_state(up, "watch drive (300s)") == ("watching", "Watching: drive (300s)")
    assert server.scanner_state(up, "scan 1601:2800-28FF") == ("scanning", "Scanning 1601:2800-28FF")
    assert server.scanner_state(up, "idle: all scans done, parked")[0] == "idle"
    assert server.scanner_state(up + ["2026-12-07 12:20:00 stopped"], "idle")[0] == "stopped"
    # A new run.sh start clears an old stop; the waiting progress line alone also means asleep.
    restarted = ["2026-12-07 12:20:00 stopped", "2026-12-07 12:21:00 start (pid 1, gateway x, state y)"]
    assert server.scanner_state(restarted, "waiting for the car (adaptor unplugged or car asleep)")[0] == "asleep"
    assert server.scanner_state([], "") == ("unknown", "No scanner status yet")


def test_now_signals_picks_the_newest_candidate_and_suffix_matches():
    z = "+00:00"
    keys = {"1631:D003": {"value": "0d44", "decoded": "47.8 km/h", "t": "23:59:50", "day": "2026-12-06", "off": z},
            "1601:E36E": {"value": "3000", "decoded": "", "t": "00:00:05", "day": "2026-12-07", "off": z},  # after midnight
            "1201:DD0A": {"value": "02", "decoded": "awake", "t": "09:00:00", "day": "2026-12-06", "off": z},
            "1A01:DD0A": {"value": "0d", "decoded": "on", "t": "09:30:00", "day": "2026-12-06", "off": z}}
    now = server.datetime.datetime.fromisoformat("2026-12-07T00:01:05+00:00").timestamp()
    got = {s["label"]: s for s in server.now_signals(keys, now)}
    assert got["Speed"]["key"] == "1601:E36E" and got["Speed"]["age"] == 60  # read later than D003, across midnight
    assert got["Power mode"]["key"] == "1A01:DD0A" and got["Power mode"]["decoded"] == "on"
    assert "Battery" not in got  # never read: no tile


def test_update_takes_the_date_and_offset_from_each_line(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.state.update(file=None, pos=0, keys={}, events=[])
    day = tmp_path / "runs" / "2026-12-06"  # the watch started before midnight
    day.mkdir(parents=True)
    (day / "watch-x.log").write_text("2026-12-07T00:30:00+00:00 1635:4801 3455  [hv_soc=26.794%]\n10:00:00 1635:4802 405f\n")
    server.update()
    assert server.state["keys"]["1635:4801"]["day"] == "2026-12-07" and server.state["keys"]["1635:4801"]["off"] == "+00:00"
    assert server.state["keys"]["1635:4802"]["day"] == "2026-12-06" and server.state["keys"]["1635:4802"]["off"] == ""


def test_scanner_state_flags_a_scanner_past_its_own_time_limit():
    up = ["2026-12-07 12:10:00 gateway answers"]
    assert server.scanner_state(up, "watch drive (300s)", 300 + server.NOW_GRACE - 1)[0] == "watching"
    st, label = server.scanner_state(up, "watch drive (300s)", 300 + server.NOW_GRACE + 1)
    assert st == "silent" and label.startswith("Scanner overdue: watch drive (300s)")
    assert server.scanner_state(up, "scan 1601:2800-28FF", 3600)[0] == "scanning"
    assert server.scanner_state(up, "scan 1601:2800-28FF", server.NOW_SCAN_MAX + server.NOW_GRACE + 1)[0] == "silent"
    assert server.scanner_state(up, "idle: all scans done", server.NOW_IDLE_MAX + 1)[0] == "silent"
    down = ["2026-12-07 12:10:00 waiting for the gateway at 169.254.19.1"]
    assert server.scanner_state(down, "waiting for the car", 9999, 299)[0] == "asleep"  # "still waiting" keeps the log fresh
    assert server.scanner_state(down, "waiting for the car", 9999, server.NOW_ASLEEP_MAX + 1)[0] == "silent"
    assert server.scanner_state(up + ["2026-12-07 12:20:00 stopped"], "idle", 99999)[0] == "stopped"
    # Only run.sh's own "stopped" line counts, not tool output ending in the word.
    assert server.scanner_state(up + ["  module 1601 stopped"], "idle: x", 10)[0] == "idle"
    # The gateway answering overrides a progress line still saying it is waiting; a finished slot is labelled as such.
    assert server.scanner_state(up, "waiting for the car (adaptor unplugged or car asleep)", 9999, 30) == ("idle", "Connected")
    assert server.scanner_state(up, "waiting for the car (adaptor unplugged or car asleep)", 9999,
                                server.NOW_IDLE_MAX + server.NOW_GRACE + 1)[0] == "silent"
    assert server.scanner_state(up, "scan 1601:2800-28FF finished")[1] == "Finished scan 1601:2800-28FF"


def test_now_status_survives_a_watch_log_vanishing(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    day = tmp_path / "runs" / "2026-12-07"
    day.mkdir(parents=True)
    gone = str(day / "watch-gone.log")
    server.state.update(file=gone, pos=0, keys={}, events=[])  # the server still points at a deleted log
    (day / "unattended.log").write_text("2026-12-07 10:00:00 gateway answers\n")
    j = server.now_status()
    assert j["watch"] == "2026-12-07/watch-gone.log" and j["watch_age"] is None


def test_now_status_reads_progress_log_and_watch(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.state.update(file=None, pos=0, keys={}, events=[])
    day = tmp_path / "runs" / "2026-12-07"
    day.mkdir(parents=True)
    (day / "unattended.progress.json").write_text('{"current": "watch drive (300s)", "since": %d, "total": 10, "remaining": ["a", "b"]}'
                                                  % server.time.time())
    (day / "unattended.log").write_text("".join("2026-12-07 10:%02d:00 line %d\n" % (i, i) for i in range(12))
                                        + "2026-12-07 10:13:00 gateway answers\n")
    (day / "watch-unattended-drive-101300.log").write_text("2026-12-07T10:13:05+00:00 1635:4801 3455  [hv_soc=26.794%]\n")
    j = server.now_status()
    assert j["state"] == "watching" and j["scans_done"] == 8 and j["scans_total"] == 10
    assert len(j["log"]) == server.NOW_LOG_LINES and j["log"][-1].endswith("gateway answers")
    assert j["watch"] == "2026-12-07/watch-unattended-drive-101300.log"
    assert [s["label"] for s in j["signals"]] == ["Battery"] and j["signals"][0]["decoded"] == "26.794%"
    assert j["disk_free_gb"] is not None


def test_now_status_with_nothing_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.state.update(file=None, pos=0, keys={}, events=[])
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "2026-12-07").mkdir()
    (tmp_path / "runs" / "2026-12-07" / "unattended.progress.json").write_text("not json")
    j = server.now_status()
    assert j["state"] == "unknown" and j["log"] == [] and j["signals"] == [] and j["watch"] is None
    assert j["errors"] and j["errors"][0].startswith("progress file unreadable")


def test_now_status_reports_an_undecodable_watch_log(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.state.update(file=None, pos=0, keys={}, events=[])
    day = tmp_path / "runs" / "2026-12-07"
    day.mkdir(parents=True)
    (day / "watch-bad.log").write_bytes(b"\xff\xfe\x00 not text\n")
    monkeypatch.setattr(server, "update", lambda: (_ for _ in ()).throw(UnicodeDecodeError("utf-8", b"", 0, 1, "bad")))
    j = server.now_status()
    assert any(e.startswith("watch log unreadable") for e in j["errors"])


def test_now_status_shows_the_laptops_heartbeat(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.state.update(file=None, pos=0, keys={}, events=[])
    (tmp_path / "runs").mkdir()
    j = server.now_status()
    assert j["laptop"] is None and j["errors"] == []  # an install with no in-car laptop
    sup = tmp_path / "local" / "sup"
    sup.mkdir(parents=True)
    beat = {"t": server.time.time() - 30, "job": "Recorder: watch", "recording": "watch", "battery": 81, "mains": False, "rec": [[1, 2]],
            "event": {"id": "x"}}
    (sup / "heartbeat.json").write_text(server.json.dumps(beat))
    lap = server.now_status()["laptop"]
    assert lap["job"] == "Recorder: watch" and lap["battery"] == 81 and lap["mains"] is False and 29 < lap["age"] < 60
    assert lap["radio"] is None and "rec" not in lap and "event" not in lap  # absent is unknown; only what the page shows is sent


def test_now_status_reports_a_damaged_heartbeat(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.state.update(file=None, pos=0, keys={}, events=[])
    (tmp_path / "runs").mkdir()
    sup = tmp_path / "local" / "sup"
    sup.mkdir(parents=True)
    for text in ("{", "[]", '{"job": "x"}', '{"t": "soon"}', '{"t": NaN}', '{"t": 1e999}'):
        (sup / "heartbeat.json").write_text(text)
        j = server.now_status()
        assert j["laptop"] is None and [e for e in j["errors"] if e.startswith("laptop heartbeat unreadable")]


def test_now_status_shows_the_job_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.state.update(file=None, pos=0, keys={}, events=[])
    (tmp_path / "runs").mkdir()
    assert server.now_status()["queue"] is None  # an install with no queue
    sup = tmp_path / "local" / "sup"
    sup.mkdir(parents=True)
    t = server.time.time()
    view = {"t": t - 20, "supervisor_t": t - 26, "holder": "recorder", "floor": False, "recorder": {"left": 3, "total": 40, "next": "1656:X", "current": "x"},
            "jobs": [{"id": "20261228-0100-scan-1A15", "lane": "exclusive", "type": "scan", "label": "1A15 full", "who": "session a", "state": "queued",
                      "needs": ["parked", "empty"], "waits": "somebody in the car (driver seated)", "tries": 1, "cmd": ["bash", "x"]},
                     {"id": "20261228-0101-ladder-m", "lane": "in-line", "type": "moving", "label": "ladder-m", "state": "held", "waits": "w" * 900,
                      "done": 4, "of": 20, "aside": 1, "next": "1635 1C01", "items": [{"key": "1012", "result": {"file": "runs/x"}}], "last": [1, "text"]}],
            "ended": [{"id": "a", "name": "n", "how": "finished", "exit": 0, "ended": t - 600}, "junk", {"id": "b", "how": "gave way", "ended": "soon"}]}
    (sup / "queue.json").write_text(server.json.dumps(view))
    j = server.now_status()
    q = j["queue"]
    assert j["errors"] == [] and 19 < q["age"] < 60 and q["holder"] == "recorder" and q["floor"] is False and q["more"] == 0
    assert q["recorder"] == {"left": 3, "total": 40, "next": "1656:X"} and 5.9 < q["supervisor_age"] < 6.1
    one, two = q["jobs"]
    assert one["waits"] == "somebody in the car (driver seated)" and one["needs"] == ["parked", "empty"] and one["tries"] == 1
    assert "cmd" not in one and "items" not in two and "last" not in two  # only what the page shows is sent
    assert two["state"] == "held" and len(two["waits"]) == 300 and (two["done"], two["of"], two["aside"], two["next"]) == (4, 20, 1, "1635 1C01")
    assert [e["id"] for e in q["ended"]] == ["a", "b"] and 599 < q["ended"][0]["age"] < 640 and q["ended"][1]["age"] is None
    view["jobs"] = [dict(view["jobs"][0], id="j%d" % i) for i in range(45)]
    (sup / "queue.json").write_text(server.json.dumps(view))
    q = server.now_status()["queue"]
    assert len(q["jobs"]) == 40 and q["more"] == 5


def test_now_status_reports_a_damaged_job_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "W", str(tmp_path))
    server.state.update(file=None, pos=0, keys={}, events=[])
    (tmp_path / "runs").mkdir()
    sup = tmp_path / "local" / "sup"
    sup.mkdir(parents=True)
    for text in ("{", "[]", '{"jobs": []}', '{"t": NaN, "jobs": []}', '{"t": 5}', '{"t": 5, "jobs": {"a": 1}}', '{"t": 5, "jobs": ["x"]}'):
        (sup / "queue.json").write_text(text)
        j = server.now_status()
        assert j["queue"] is None and [e for e in j["errors"] if e.startswith("job queue unreadable")], text
    (sup / "queue.json").write_text('{"t": 5, "jobs": [{"id": 7, "waits": {"a": 1}, "tries": 1e999}], "recorder": "x", "ended": 3}')
    q = server.now_status()["queue"]  # odd values inside a job are dropped, not passed on
    assert q["jobs"][0]["waits"] is None and q["jobs"][0]["tries"] is None and q["recorder"] is None and q["ended"] == []
    assert q["supervisor_age"] is None  # the file does not say: the page shows the supervisor as not running


def test_the_live_page_gives_zeros_for_partly_private_bytes(tmp_path, monkeypatch):
    ident = b"0a1b2c3d-1111-4222-8333-44445555aaaa"  # made up
    day = tmp_path / "runs" / "2026-11-12"
    day.mkdir(parents=True)
    (day / "watch-x.log").write_text("2026-11-12T10:00:00+00:00 1001:D904 CHANGE %s -> %s\n" % ((ident + b"a").hex(), (ident + b"b").hex()))
    monkeypatch.setattr(server, "W", str(tmp_path))
    monkeypatch.setattr(server, "state", {"file": None, "pos": 0, "keys": {}, "events": []})
    server.update()
    assert server.state["keys"]["1001:D904"]["value"] == "00" * 36 + "62"
