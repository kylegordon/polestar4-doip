"""scripts/outside-export.py against a local stand-in for Home Assistant."""
import datetime
import http.server
import importlib.util
import json
import os
import threading
import urllib.parse

import pytest

from p4doip import sources

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
spec = importlib.util.spec_from_file_location("outside_export", os.path.join(REPO, "scripts", "outside-export.py"))
export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export)

ENTITY, TOKEN = "sensor.car_abc123_odometer", "secret-token-value"
STATES = [[{"entity_id": ENTITY, "state": "19306", "last_changed": "2025-03-15T09:00:00.123456+00:00",
            "attributes": {"unit_of_measurement": "km"}},
           {"state": "unavailable", "last_changed": "2025-03-15T10:00:00+00:00"},
           {"state": "19310.5", "last_changed": "2025-03-16T11:00:00+00:00"}]]


@pytest.fixture
def ha(tmp_path, monkeypatch):
    """A server that answers with .body and .status and keeps every request it got."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            srv.seen.append((self.command, self.path, self.headers.get("Authorization")))
            if srv.location and len(srv.seen) == 1:
                self.send_response(302)
                self.send_header("Location", srv.location)
                self.end_headers()
                return
            answer = srv.bodies.pop(0) if srv.bodies else srv.body
            body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
            self.send_response(srv.status)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    srv.body, srv.bodies, srv.status, srv.seen, srv.location = STATES, [], 200, [], None
    srv.url = "http://127.0.0.1:%d" % srv.server_port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    (tmp_path / "local").mkdir()
    (tmp_path / "local" / "outside.yaml").write_text('# names\napp.odometer: {entity_id: %s, unit: "km"}\n' % ENTITY)
    monkeypatch.setattr(export, "ROOT", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["outside-export.py"])
    monkeypatch.setenv("HA_URL", srv.url)
    monkeypatch.setenv("HA_TOKEN", TOKEN)
    yield srv
    srv.shutdown()
    srv.server_close()


def run(capsys):
    code = export.main()
    got = capsys.readouterr()
    for secret in (TOKEN, ENTITY, "abc123"):
        assert secret not in got.out + got.err
    return code, got.out, got.err


def test_rows_are_saved_per_day_once_and_read_back_by_crosscheck(ha, tmp_path, capsys):
    kept = tmp_path / "runs" / "2025-03-16" / "outside.jsonl"
    kept.parent.mkdir(parents=True)
    kept.write_text('{"half a line')  # an earlier broken line stays, and stays one line
    code, out, err = run(capsys)
    assert code == 0 and err == "" and "runs/2025-03-15/outside.jsonl: 2 new of 2" in out
    assert "app.odometer: 1 state(s) without a number, saved as gaps" in out and "assumed" not in out
    assert json.loads((tmp_path / "runs" / "2025-03-15" / "outside.jsonl").read_text().splitlines()[0]) == {
        "name": "app.odometer", "t": "2025-03-15T09:00:00+00:00", "unit": "km", "value": 19306}
    assert kept.read_text().startswith('{"half a line\n{')
    before = kept.read_bytes()
    assert run(capsys)[0] == 0 and kept.read_bytes() == before
    got = sources.load_outside(str(tmp_path), "2025-03-16")
    assert [v for _, v in got.values["app.odometer"]] == [19306, None, 19310.5] and got.bad == 1
    assert {m for m, _, _ in ha.seen} == {"GET"} and ha.seen[0][2] == "Bearer " + TOKEN
    query = urllib.parse.parse_qs(urllib.parse.urlparse(ha.seen[0][1]).query)
    assert query["filter_entity_id"] == [ENTITY]
    assert ENTITY not in "".join(p.read_text() for p in tmp_path.glob("runs/*/*"))
    assert sorted(p.name for p in tmp_path.glob("runs/*/.*")) == []


@pytest.mark.parametrize("status,body,match", [
    (401, [], "HTTP 401 for app.odometer"), (500, [], "HTTP 500"), (200, b"<html>", "request failed for app.odometer"),
    (200, {"message": "no"}, "something other than history"),
    (200, [[{"state": "1", "last_changed": "2025-03-15T09:00:00+00:00", "attributes": {"unit_of_measurement": "mi"}}]], "is in mi"),
])
def test_a_failed_request_writes_nothing(ha, tmp_path, capsys, status, body, match):
    ha.status, ha.body = status, body
    kept = tmp_path / "runs" / "2025-03-15" / "outside.jsonl"
    kept.parent.mkdir(parents=True)
    kept.write_text("old\n")
    code, out, err = run(capsys)
    assert code == 1 and match in err and err.count("\n") == 1 and out == ""
    assert kept.read_text() == "old\n" and list((tmp_path / "runs").iterdir()) == [kept.parent]


def test_a_redirect_never_gets_the_token(ha, capsys):
    ha.location = ha.url + "/elsewhere"
    code, _, err = run(capsys)
    assert code == 1 and "HTTP 302" in err and len(ha.seen) == 1


def test_no_answer_and_no_history(ha, monkeypatch, capsys):
    ha.body = []
    assert "no numeric history for app.odometer" in run(capsys)[2]
    ha.body = [[{"state": "unknown", "last_changed": "2025-03-15T09:00:00+00:00"}]]
    code, _, err = run(capsys)
    assert code == 1 and "no numeric history for app.odometer" in err
    monkeypatch.setenv("HA_URL", "http://127.0.0.1:1")
    code, _, err = run(capsys)
    assert code == 1 and "request failed for app.odometer (URLError)" in err


def test_missing_settings_and_the_token_file(ha, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("HA_TOKEN")
    monkeypatch.delenv("HA_URL")
    code, _, err = run(capsys)
    assert code == 1 and "no HA_URL or HA_TOKEN" in err and not ha.seen
    (tmp_path / "local" / "ha-token").write_text("HA_URL=%s\nHA_TOKEN=%s\n" % (ha.url, TOKEN))
    assert run(capsys)[0] == 0
    monkeypatch.setenv("HA_URL", "ftp://x")
    assert "must look like" in run(capsys)[2]


@pytest.mark.parametrize("text", [
    "sensor.car_abc123: {entity_id: %s, unit: km}", "app.odometer: %s", "app.odometer: {entity_id: %s}",
    "app.odometer: {entity_id: %s, unit: km}\napp.odometer: {entity_id: %s, unit: km}", "# nothing",
])
def test_a_bad_mapping_is_named_by_line_only(ha, tmp_path, capsys, text):
    (tmp_path / "local" / "outside.yaml").write_text(text.replace("%s", ENTITY) + "\n")
    code, _, err = run(capsys)
    assert code == 1 and "local/outside.yaml" in err and not ha.seen
    (tmp_path / "local" / "outside.yaml").unlink()
    assert "missing" in run(capsys)[2]


def test_the_script_and_crosscheck_accept_the_same_names():
    assert export.NAME == sources.OUTSIDE_NAME.pattern


def test_a_second_name_that_fails_writes_nothing_for_the_first(ha, tmp_path, capsys):
    with open(tmp_path / "local" / "outside.yaml", "a") as f:
        f.write('app.battery_level: {entity_id: sensor.car_abc123_soc, unit: "%"}\n')
    ha.bodies = [STATES, b"<html>"]
    code, out, err = run(capsys)
    assert code == 1 and "request failed for app.battery_level" in err and out == "" and len(ha.seen) == 2
    assert not (tmp_path / "runs").exists()


def test_a_failed_write_keeps_the_old_file_and_a_rerun_completes_it(ha, tmp_path, monkeypatch, capsys):
    kept = tmp_path / "runs" / "2025-03-16" / "outside.jsonl"
    kept.parent.mkdir(parents=True)
    kept.write_text("old\n")
    replace = os.replace

    def fail(src, dst):
        if "2025-03-16" in str(dst):
            raise OSError(28, "No space left on device", str(dst))
        replace(src, dst)
    monkeypatch.setattr(export.os, "replace", fail)
    code, _, err = run(capsys)
    assert code == 1 and err == "outside-export: could not write (No space left on device)\n"
    assert kept.read_text() == "old\n" and [p.name for p in kept.parent.iterdir()] == ["outside.jsonl"]
    assert (tmp_path / "runs" / "2025-03-15" / "outside.jsonl").exists()  # the earlier day is already saved
    monkeypatch.setattr(export.os, "replace", replace)
    assert run(capsys)[0] == 0 and "19310.5" in kept.read_text()


def test_an_assumed_unit_and_days_without_data_are_said(ha, capsys):
    now = datetime.datetime.now(datetime.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    day = [(now - datetime.timedelta(days=k)) for k in range(8)]
    ha.body = [[{"state": "5", "last_changed": day[k].isoformat()} for k in (4, 2, 1, 0)]]
    code, out, _ = run(capsys)
    dates = [d.astimezone().date().isoformat() for d in day]
    assert code == 0 and "app.odometer: Home Assistant gives no unit; km from local/outside.yaml assumed" in out
    assert "app.odometer: no data on %s, %s, %s (Home Assistant keeps about 7 days)" % (dates[7], dates[6], dates[5]) in out
    assert "app.odometer: no new value on %s\n" % dates[3] in out


@pytest.mark.parametrize("state", [{"state": "1"}, {"state": "1", "last_changed": "2025-03-15T09:00:00"}])
def test_a_state_with_no_usable_time_writes_nothing(ha, tmp_path, capsys, state):
    ha.body = [[state]]
    code, _, err = run(capsys)
    assert code == 1 and "for app.odometer; nothing was written" in err and not (tmp_path / "runs").exists()


def test_days_with_only_gaps_have_no_number(ha, capsys):
    now = datetime.datetime.now(datetime.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    day = [(now - datetime.timedelta(days=k)) for k in range(8)]
    ha.body = [[{"state": "unavailable", "last_changed": day[6].isoformat()}, {"state": "5", "last_changed": day[4].isoformat()},
                {"state": "unknown", "last_changed": day[2].isoformat()}, {"state": "6", "last_changed": day[0].isoformat()}]]
    code, out, _ = run(capsys)
    dates = [d.astimezone().date().isoformat() for d in day]
    assert code == 0 and "app.odometer: no data on %s (Home" % dates[7] in out
    assert "app.odometer: no number on %s\n" % ", ".join(dates[k] for k in (6, 5, 2, 1)) in out
    assert "app.odometer: no new value on %s\n" % dates[3] in out
