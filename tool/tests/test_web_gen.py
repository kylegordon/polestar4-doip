"""The battery page decodes (web/gen.py): pure arithmetic on recorded hex, checked against hand-made readings."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web"))
import gen  # noqa: E402


def wl(**vals):
    return {k.replace("_", ":"): (v, "2026-11-13 10:00:00", "watch-x.log") for k, v in vals.items()}


def test_u16s_is_big_endian_and_drops_a_trailing_byte():
    assert gen.u16s("0e100e11") == [3600, 3601]
    assert gen.u16s("0e10ff") == [3600]


def test_battery_skips_unused_slots_and_keeps_cell_numbers(tmp_path, monkeypatch):
    monkeypatch.setattr(gen, "W", str(tmp_path))
    out = gen.battery(wl(**{"1635_DA31": "0f480f4c" + "ffff" + "0f50", "1635_4801": "77a7"}))
    assert "3 cell groups" in out and "min 3.912 V" in out and "max 3.920 V" in out and "spread <b>8 mV</b>" in out
    assert 'title="cell 4: 3920 mV"' in out and "cell 3:" not in out
    assert "SoC 61.3 %" in out


def test_battery_without_cells_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(gen, "W", str(tmp_path))
    assert "No cell reading" in gen.battery({})
    assert "no valid cells" in gen.battery(wl(**{"1635_DA31": "ffffffff"}))
    assert "No cell reading" in gen.battery(wl(**{"1635_DA31": "nrc"}))  # not hex: ignored


def test_temperatures_and_extremes(tmp_path, monkeypatch):
    monkeypatch.setattr(gen, "W", str(tmp_path))
    out = gen.battery(wl(**{"1635_DA31": "0f480f50", "1635_EE83": "1644ffff", "1635_4907": "010f50"}))
    assert "1 sensors" in out and "7.0" in out
    assert "Highest cell: group 2, 3.920 V" in out


def test_a_newer_snapshot_wins_over_an_older_watch_value(tmp_path, monkeypatch):
    monkeypatch.setattr(gen, "W", str(tmp_path))
    d = tmp_path / "runs" / "2026-11-13"
    d.mkdir(parents=True)
    (d / "snap-a.json").write_text(json.dumps({"t": "2026-11-13T11:00:00+00:00", "values": {"1635:4801": "0001"}}))
    (d / "snap-b.json").write_text(json.dumps(["not", "a", "snapshot"]))
    got = gen.latest_values(["1635:4801"], wl(**{"1635_4801": "77a7"}))
    assert got["1635:4801"][0] == "0001"
    (d / "snap-a.json").write_text(json.dumps({"t": "2026-11-13T09:00:00+00:00", "values": {"1635:4801": "0001"}}))
    assert gen.latest_values(["1635:4801"], wl(**{"1635_4801": "77a7"}))["1635:4801"][0] == "77a7"


def test_old_cells_are_flagged(tmp_path, monkeypatch):
    monkeypatch.setattr(gen, "W", str(tmp_path))
    assert "Old reading" in gen.battery(wl(**{"1635_DA31": "0f480f50"}))  # 2026-11-13 10:00 is not live
    import time
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    assert "Old reading" not in gen.battery({"1635:DA31": ("0f480f50", now, "watch-x.log")})


def test_coverage_bar_shows_share_of_did_space():
    assert "width:50.0%" in gen.coverage_bar(0x8000)
    assert ">50%<" in gen.coverage_bar(0x8000)
    assert "width:100.0%" in gen.coverage_bar(0x10000)
    assert "width:0.0%" in gen.coverage_bar(0)


def test_coverage_bar_clamps_odd_counts():
    assert "width:100.0%" in gen.coverage_bar(70000)
    assert "width:0.0%" in gen.coverage_bar(-5)
    assert "width:0.0%" in gen.coverage_bar(3, total=0)


def test_private_readings_keep_their_row_but_show_no_text(tmp_path, monkeypatch):
    """1601:EFE8 holds the VIN after a copy of its start: the module page keeps the row, no page shows it as text."""
    monkeypatch.setattr(gen, "W", str(tmp_path))
    monkeypatch.setattr(gen, "OUT", str(tmp_path / "out"), raising=False)
    (tmp_path / "catalogue").mkdir()
    (tmp_path / "catalogue" / "modules.yaml").write_text('- {addr: "1601", label: X, role: r, status: confirmed}\n')
    (tmp_path / "catalogue" / "signals.yaml").write_text("[]\n")
    day = tmp_path / "runs" / "2026-11-12"
    day.mkdir(parents=True)
    with open(day / "scan-1601.jsonl", "w") as f:
        for did, text in (("EFE8", "SECRETTAIL7"), ("E001", "BOOT v1.2.3")):
            f.write(json.dumps({"t": "2026-11-12T10:00:00+00:00", "tgt": "1601", "did": did, "status": "ok", "data": text.encode().hex()}) + "\n")
    gen.main()
    pages = {p.name: p.read_text() for p in (tmp_path / "out").glob("*.html")}
    assert "BOOT v1.2.3" in pages["text.html"] and "BOOT v1.2.3" in pages["m-1601.html"]
    assert "EFE8" in pages["m-1601.html"]
    assert not [n for n, body in pages.items() if "SECRETTAIL7" in body]


def test_partly_private_bytes_are_on_no_page(tmp_path, monkeypatch):
    """Older runs hold the update's ID; the rest of the reply stays on the pages."""
    monkeypatch.setattr(gen, "W", str(tmp_path))
    monkeypatch.setattr(gen, "OUT", str(tmp_path / "out"), raising=False)
    (tmp_path / "catalogue").mkdir()
    (tmp_path / "catalogue" / "modules.yaml").write_text('- {addr: "1011", label: X, role: r, status: confirmed}\n')
    (tmp_path / "catalogue" / "signals.yaml").write_text("[]\n")
    ident, rest = b"0a1b2c3d-1111-4222-8333-44445555aaaa", b"PACKAGE_A"
    day = tmp_path / "runs" / "2026-11-12"
    day.mkdir(parents=True)
    (day / "scan-1011.jsonl").write_text(json.dumps({"t": "2026-11-12T10:00:00+00:00", "tgt": "1011", "did": "FD4A", "status": "ok", "data": (ident + rest).hex()}) + "\n")
    (day / "watch-x.log").write_text("2026-11-12T10:00:00+00:00 1011:FD4A CHANGE %s -> %s\n" % ((ident + b"old").hex(), (ident + rest).hex()))
    gen.main()
    pages = {p.name: p.read_text() for p in (tmp_path / "out").glob("*.html")}
    assert not [n for n, body in pages.items() if "0a1b2c3d" in body or b"0a1b2c3d".hex() in body]
    assert "PACKAGE_A" in pages["text.html"] and rest.hex() in pages["m-1011.html"] and rest.hex() in pages["log-2026-11-12-watch-x.html"]
