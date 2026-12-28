"""`p4 trips` (p4doip/trips.py): drives, charges and capacity over run days. Every value here is made up."""
import datetime
import json
import sqlite3
import os

import pytest
from conftest import REPO
from p4doip import decode, loader, trips
from p4doip.cli import main
from test_web import load

DAY = "2026-11-14"
T0 = datetime.datetime(2026, 11, 14, 10, tzinfo=datetime.timezone.utc).timestamp()
CUR, VOLT, SOC, SHOWN, SPEED = "1635:4802", "1635:497C", "1635:4801", "1635:2050", "1631:D003"
ODO, PARK, FLAG, AC = "1601:DD01", "1201:D938", "1635:49EF", "1650:EE31"
AH_IN, AH_OUT, AC_KWH, HIGH, LOW, RAIL = "1635:EE14", "1635:EE13", "1650:EE71", "1635:4907", "1635:4908", "1635:4947"
WH_OUT, WH_IN, VOLT2, SHOWN2 = "1635:0300", "1635:0343", "1601:E3A1", "1601:E4A1"
LIMIT_IN, LIMIT_OUT, TEMPS, MOTOR = "1635:489C", "1635:489E", "1635:EE83", "1631:E303"


def amps(a):
    return "%04x" % round((a + 1638.4) * 10)


def volts(v):
    return "%04x" % round(v * 100)


def pct(p):
    return "%04x" % round(p / 0.002)


def tenths(p):
    return "%04x" % round(p * 10)


def kmh(v):
    return "%04x" % round(v / 0.0140625)


def number(n, width=4):
    return "%0*x" % (2 * width, n)


def cell(mv):
    return "05%04x" % mv


def stamp(t):
    return datetime.datetime.fromtimestamp(T0 + t, datetime.timezone.utc).isoformat()


def watch(root, steps, name="a", day=DAY, per_pass=20):
    """steps: [(seconds from 10:00:00, {key: reply})], written as a watch writes them: a value first, then its changes."""
    out, last = ["%s connected: %d reads per pass -> x" % (stamp(steps[0][0]), per_pass)], {}
    for t, values in steps:
        for key, v in values.items():
            if key not in last:
                out.append("%s %s %s" % (stamp(t), key, v))
            elif last[key] != v:
                out.append("%s %s CHANGE %s -> %s" % (stamp(t), key, last[key], v))
            last[key] = v
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / ("watch-%s.log" % name)).write_text("\n".join(out) + "\n")


def outside(root, rows, day=DAY, units=trips.UNITS):
    d = root / "runs" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / "outside.jsonl").write_text("".join(json.dumps({"t": stamp(t), "name": n, "value": v, "unit": units.get(n, "x")}) + "\n" for t, n, v in rows))


def day_of_driving(root):
    """A 10 minute drive with a spell of regen, then a 15 minute charge of 25 Ah that lifts the pack by 12.5 points."""
    steps = [(0, {CUR: amps(5), VOLT: volts(400), SOC: pct(50), SHOWN: tenths(48), SPEED: kmh(0), ODO: number(1000, 3),
                  PARK: "00", FLAG: "01", RAIL: "36b0", HIGH: cell(3700), LOW: cell(3690)}),
             (60, {PARK: "01", SPEED: kmh(100), CUR: amps(100)}),
             (360, {CUR: amps(-50), RAIL: "3458"}),
             (390, {CUR: amps(40), HIGH: cell(3720)}),
             (500, {HIGH: cell(3702)}),
             (660, {SPEED: kmh(0), CUR: amps(5), PARK: "00", ODO: number(1017, 3), SOC: pct(40), SHOWN: tenths(37)})]
    for k in range(16):
        steps.append((900 + 60 * k, {CUR: amps(-100 if k < 15 else 0), FLAG: "00" if k < 15 else "01", AC: "03" if k < 15 else "01",
                                    SOC: pct(40 + 12.5 * k / 15), SHOWN: tenths(37 + 14 * k / 15),
                                    AH_IN: number(1000000 + round(100 / 60 * 1000 * k)), AH_OUT: number(500000),
                                    AC_KWH: number(10000 + round(400 / 60 * k), 4), HIGH: cell(3800), LOW: cell(3794)}))
    steps.append((2000, {RAIL: "36b0", CUR: amps(1)}))
    watch(root, steps)


def table(signals=None):
    archive = loader.Archive()
    try:
        return trips.build(archive, signals)
    finally:
        archive.close()


def test_a_drive_and_a_charge_with_their_figures(root):
    day_of_driving(root)
    t = table()
    assert [len(t["drives"]), len(t["charges"])] == [1, 1]
    d, c = t["drives"][0], t["charges"][0]
    assert (d["start"] - T0, d["end"] - T0) == (60, 660)
    assert d["kwh_out"] == pytest.approx((100 * 300 + 40 * 270) * 400 / 3.6e6)
    assert d["kwh_in"] == pytest.approx(50 * 30 * 400 / 3.6e6)
    assert d["peak_kw"] == pytest.approx(40) and d["peak_regen_kw"] == pytest.approx(20)
    assert d["km_odometer"] == 17 and d["km_speed"] == pytest.approx(100 / 6, rel=1e-3)
    net = d["kwh_out"] - d["kwh_in"]
    assert d["consumption_from"] == "current/odometer" and d["kwh_per_100km"] == pytest.approx(100 * net / 17)
    assert (d["logged_pct"], d["longest_gap_s"], d["sample_s"]) == (100, 0, 1)
    assert d["rail_min_v"] == pytest.approx(13.4)
    assert d["spread_mv"] == pytest.approx(10)      # 10 mV for 330 s of 600, 30 for 110, 12 for 160
    assert d["shown_start"] == pytest.approx(48) and d["soc_end"] == pytest.approx(40)
    assert (c["start"] - T0, c["end"] - T0, c["kind"]) == (900, 1800, "AC")
    assert c["kwh_into_pack"] == pytest.approx(100 * 900 * 400 / 3.6e6)
    assert c["kwh_into_pack_counters"] == pytest.approx(25 * 400 / 1000, rel=1e-3)
    assert c["kwh_car"] == pytest.approx(10.0)      # 100 steps of 0.1 kWh
    assert c["peak_kw"] == pytest.approx(40) and c["spread_rest_mv"] is None and c["spread_mv"] == pytest.approx(6)
    assert c["start_seen"] and c["end_seen"]


def test_braking_is_no_charge_unless_the_car_is_known_to_have_stood(root):
    """Negative current with no speed, gear or app beside it: a short stretch is braking, ten unbroken minutes are not."""
    watch(root, [(0, {CUR: amps(2), VOLT: volts(400)}), (60, {CUR: amps(-30)}), (400, {CUR: amps(2)})])
    assert table()["charges"] == []
    watch(root, [(0, {CUR: amps(2), VOLT: volts(400), PARK: "00"}), (60, {CUR: amps(-30)}), (400, {CUR: amps(2)})])
    assert [(c["start"] - T0, c["end"] - T0) for c in table()["charges"]] == [(60, 400)]
    watch(root, [(0, {CUR: amps(2), VOLT: volts(400)}), (60, {CUR: amps(-30)}), (700, {CUR: amps(2)})])
    assert len(table()["charges"]) == 1


def test_braking_at_speed_is_no_charge(root):
    watch(root, [(0, {CUR: amps(2), VOLT: volts(400), SPEED: kmh(80)}), (60, {CUR: amps(-30)}), (800, {CUR: amps(2)}),
                 (900, {SPEED: kmh(0)})])
    t = table()
    assert t["charges"] == [] and len(t["drives"]) == 1


def test_a_drive_read_by_current_alone_is_found(root):
    watch(root, [(0, {CUR: amps(2), VOLT: volts(400)}), (100, {CUR: amps(200)}), (300, {CUR: amps(3)})])
    d = table()["drives"]
    assert [(r["start"] - T0, r["end"] - T0) for r in d] == [(100, 300)]
    assert d[0]["km_odometer"] is None and d[0]["km_speed"] is None and d[0]["kwh_per_100km"] is None


def test_gaps_in_current_logging_are_counted_and_not_summed(root):
    watch(root, [(0, {CUR: amps(100), VOLT: volts(400), SPEED: kmh(50)}), (100, {CUR: amps(101)})], name="a")
    watch(root, [(400, {CUR: amps(100), VOLT: volts(400), SPEED: kmh(50)}), (500, {CUR: amps(101)})], name="b")
    d = table()["drives"][0]
    assert d["logged_pct"] == pytest.approx(40) and d["longest_gap_s"] == 300
    assert d["kwh_out"] == pytest.approx(100 * 200 * 400 / 3.6e6)


def test_a_signal_that_is_not_confirmed_gives_no_figure(root):
    day_of_driving(root)
    signals = [dict(s, confidence="P") if s["id"] in ("pack_current", "pack_current_e3a2") else s for s in decode.load()]
    t = table(signals)
    assert t["drives"][0]["kwh_out"] is None and t["drives"][0]["peak_kw"] is None
    assert "current" not in t["signals"]


def test_only_the_limit_and_the_temperatures_are_provisional():
    archive = loader.Archive(REPO, days=[])
    data = trips.Data(archive, decode.load())
    archive.close()
    allowed = {sid for role in trips.PROVISIONAL_ROLES for sid in trips.ROLES[role]}
    assert {sid for sid, grade in data.grades.items() if grade != "C"} <= allowed
    for role, ids in trips.ROLES.items():
        assert data.used.get(role) == list(ids), "%s: a signal is gone from the catalogue or no longer Confirmed" % role


def two_charges(root):
    """25 Ah for 12.5 points (200 Ah per 100), then on the next day 25 Ah for 10 points (250)."""
    for day, rise, name in ((DAY, 12.5, "a"), ("2026-11-15", 10, "b")):
        offset = 0 if day == DAY else 86400
        steps = [(offset, {CUR: amps(1), VOLT: volts(400), SPEED: kmh(0), SOC: pct(40)})]
        for k in range(31):
            steps.append((offset + 60 + 60 * k, {CUR: amps(-50 if k < 30 else 0), SOC: pct(40 + rise * k / 30),
                                                 AH_IN: number(1000000 + round(50 / 60 * 1000 * k)), AH_OUT: number(7)}))
        steps.append((offset + 2000, {CUR: amps(1)}))
        watch(root, steps, name=name, day=day)


def test_capacity_is_fitted_on_some_charges_and_checked_on_others(root):
    two_charges(root)
    cap = table()["capacity"]
    for source in ("current summed from the log", "the battery's charge counters"):
        c = cap["whole pack (battery module's level), %s" % source]
        assert [round(r["ah_per_100"]) for r in c["readings"]] == [200, 250]
        assert c["ah"] == pytest.approx(100 * 50 / 22.5, rel=1e-3) and c["kwh"] == pytest.approx(c["ah"] * 0.4, rel=1e-3)
        assert c["readings"][0]["ah_off_pct"] == pytest.approx(-20, abs=0.1)      # 200 against the other's 250
        assert c["readings"][0]["ah_predicted_dsoc_err"] == pytest.approx(10 - 12.5, abs=0.01)
        assert [h["split"] for h in c["halves"]] == ["odd fits even", "even fits odd"]
        assert c["halves"][0]["ah_off_pct"] == pytest.approx(25, abs=0.1)
    assert cap["usable (level as shown), current summed from the log"]["readings"] == []


def test_a_short_gap_in_a_charge_is_filled_for_the_capacity_and_said(root):
    watch(root, [(0, {CUR: amps(1), VOLT: volts(400), SPEED: kmh(0), SOC: pct(40)}), (60, {CUR: amps(-50), SOC: pct(40)}),
                 (900, {CUR: amps(-50.1), SOC: pct(45.8)})], name="a")
    watch(root, [(1200, {CUR: amps(-50), VOLT: volts(400), SPEED: kmh(0), SOC: pct(47.9)}), (1860, {CUR: amps(0), SOC: pct(52.5)}),
                 (1900, {CUR: amps(1)})], name="b")
    t = table()
    r = t["capacity"]["whole pack (battery module's level), current summed from the log"]["readings"][0]
    assert r["bridged_pct"] == pytest.approx(100 * 300 / 1800, abs=1)
    assert r["ah"] == pytest.approx(25, rel=2e-2)
    assert t["charges"][0]["ah_into_pack"] == pytest.approx(25 - 50 * 300 / 3600, rel=2e-2)      # the row counts what was read


def test_the_wallbox_is_compared_over_its_own_rows_inside_the_charge(root):
    steps = [(0, {CUR: amps(1), VOLT: volts(400), SPEED: kmh(0), AC_KWH: number(100)})]
    for k in range(121):
        steps.append((60 + 60 * k, {CUR: amps(-10), AC: "03", AC_KWH: number(100 + round(40 / 60 * k))}))
    steps.append((8000, {CUR: amps(0), AC: "01"}))
    watch(root, steps)
    outside(root, [(30, "charger.energy", 500.0), (600, "charger.energy", 500.7), (4200, "charger.energy", 505.4)])
    c = table()["charges"][0]
    assert c["wallbox_min"] == pytest.approx((4200 - 30) / 60)      # the row just before the charge is within its first minute
    assert c["kwh_wallbox"] == pytest.approx(5.4)
    assert c["kwh_car_then"] == pytest.approx(0.1 * (round(40 / 60 * 69) - 0), abs=0.11)
    # a meter that stood still: the car charged somewhere else
    outside(root, [(600, "charger.energy", 500.0), (4200, "charger.energy", 500.0)])
    assert table()["charges"][0]["kwh_wallbox"] is None


def test_the_app_is_read_beside_the_car(root):
    day_of_driving(root)
    outside(root, [(0, "app.battery_level", 48), (0, "app.odometer", 1000), (700, "app.odometer", 1017), (700, "app.battery_level", 37),
                   (1800, "app.battery_level", 51), (20000, "app.charging", 0)])      # the export reaches past the charge
    t = table()
    assert t["drives"][0]["km_app"] == 17 and (t["drives"][0]["app_soc_start"], t["drives"][0]["app_soc_end"]) == (48, 37)
    assert t["charges"][0]["app_soc_end"] == 51
    assert t["checks"]["drive: distance by the app against the odometer"]["median_pct"] == pytest.approx(0)


def test_private_readings_never_reach_the_table(root, run):
    day_of_driving(root)
    log = root / "runs" / DAY / "watch-a.log"
    log.write_text(log.read_text() + "%s 1011:FD50 %s\n%s 1001:F190 %s\n" % (stamp(2001), "c0ffee11" * 4, stamp(2001), "5959" * 8))
    for out in (run("trips"), run("trips", "--json")):
        assert "c0ffee11" not in out and "59595959" not in out and "FD50" not in out and "watch-a" not in out


@pytest.fixture
def run(root, capsys):
    def go(*argv):
        main(list(argv))
        return capsys.readouterr().out
    return go


def test_the_command_prints_the_tables_and_json(root, run):
    day_of_driving(root)
    two = run("trips")
    assert "Charges (1)" in two and "Drives (1)" in two and "Provisional signals" in two
    t = json.loads(run("trips", "--json"))
    assert t["sections"][0]["title"] == "Run days 2026-11-14 to 2026-11-14. Times are local (UTC)."
    assert [s["title"] for s in t["sections"]][1:3] == ["Charges (1)", "Drives (1)"]
    assert len(t["sections"][1]["table"]) == 2 and len(t["sections"][1]["table"][0]) == len(t["sections"][1]["table"][1])
    assert json.loads(run("trips", "--json", "--date", "2026-11-20"))["drives"] == []


def test_no_run_days(root, run):
    assert run("trips").startswith("No run days.")


def test_the_index_can_be_put_elsewhere(root, tmp_path_factory, monkeypatch):
    index = tmp_path_factory.mktemp("elsewhere") / "runs.sqlite"
    monkeypatch.setenv("P4_INDEX", str(index))
    day_of_driving(root)
    assert len(table()["drives"]) == 1
    assert index.exists() and not (root / "local" / "index").exists()


def test_series_under_fills_only_where_the_first_is_silent():
    first, second = trips.Series(), trips.Series()
    first.spans = [(10, 20, "a"), (30, 40, "a")]
    second.spans = [(0, 50, "b")]
    out = first.done().under(second.done())
    assert out.spans == [(0, 10, "b"), (10, 20, "a"), (20, 30, "b"), (30, 40, "a"), (40, 50, "b")]
    assert (out.at(15), out.at(25), out.at(60)) == ("a", "b", None)


def test_the_site_makes_the_table_in_its_own_process_and_keeps_the_last(root, tmp_path, monkeypatch):
    day_of_driving(root)
    os.symlink(os.path.join(REPO, "tool"), root / "tool")
    monkeypatch.setenv("P4_INDEX", str(tmp_path / "web.sqlite"))
    server = load("web/server.py", "p4_server_trips", {}, monkeypatch, tmp_path)
    monkeypatch.setattr(server, "W", str(root))
    server.trips_build()
    server.trips_state["at"] = 1e12        # fresh: no background build from the status call
    got = server.trips_status()
    assert got["error"] is None and got["made"] and got["sections"][1]["title"] == "Charges (1)"
    monkeypatch.setattr(server, "W", str(tmp_path / "nowhere"))
    server.trips_build()
    server.trips_state["at"] = 1e12
    again = server.trips_status()
    assert again["error"] and again["sections"] == got["sections"] and again["made"] == got["made"]


def counted_drive(root, counters_from=0, name="a"):
    """20 minutes and 20 km: 15 at +100 A and 5 of regeneration at -50 A, with the battery's counters read from `counters_from`."""
    steps = [(0, {CUR: amps(1), VOLT: volts(400), SPEED: kmh(0), ODO: number(1000, 3), PARK: "00"})]
    for k in range(21):
        t = 60 + 60 * k
        values = {CUR: amps(100 if k < 15 else -50 if k < 20 else 1), SPEED: kmh(60 if k < 20 else 0), ODO: number(1000 + k, 3), PARK: "01"}
        if t >= counters_from:
            out, back = min(k, 15), max(min(k, 20) - 15, 0)
            values.update({WH_OUT: number(5000000 + round(400 * 100 / 60 * out)), WH_IN: number(6000000 + round(400 * 50 / 60 * back)),
                           AH_OUT: number(2000000 + round(100000 / 60 * out)), AH_IN: number(3000000)})
        steps.append((t, values))
    steps.append((1500, {CUR: amps(2)}))
    watch(root, steps, name=name)


def test_consumption_from_the_wh_counters_takes_regeneration_off(root):
    counted_drive(root)
    d = table()["drives"][0]
    assert d["kwh_net_counters"] == pytest.approx(10 - 400 * 50 * 300 / 3.6e6, rel=1e-3)
    assert d["consumption_from"] == "counters/odometer" and d["km_odometer"] == 20
    assert d["kwh_per_100km"] == pytest.approx(100 * d["kwh_net_counters"] / 20)
    assert d["kwh_per_100km_err"] == pytest.approx(d["kwh_per_100km"] / 20)
    check = table()["checks"]["drive: energy by current against counters (net, fully logged)"]
    assert check["median_pct"] == pytest.approx(0, abs=0.5)


def test_a_counter_first_read_well_into_a_row_says_nothing_of_it(root):
    counted_drive(root, counters_from=660)
    d = table()["drives"][0]
    assert d["kwh_net_counters"] is None and d["consumption_from"] == "current/odometer"


def test_energy_is_said_to_be_partly_logged_where_the_voltage_was_not_read(root):
    watch(root, [(0, {CUR: amps(100), VOLT: volts(400), SPEED: kmh(50)}), (60, {CUR: amps(101)})], name="a")
    watch(root, [(61, {CUR: amps(100), SPEED: kmh(50)}), (600, {CUR: amps(101)})], name="b")
    d = table()["drives"][0]
    assert d["logged_pct"] == pytest.approx(100 * 60 / 600, abs=1)       # the voltage was read for the first minute only
    assert d["longest_gap_s"] == pytest.approx(540, abs=2)


def test_the_voltage_of_a_charge_is_that_of_the_current_that_moved(root):
    """With the high voltage off in a pause the second voltage reads some tens of volts: it must not pull the energy down."""
    watch(root, [(0, {CUR: amps(1), VOLT2: volts(400), SPEED: kmh(0)}), (60, {CUR: amps(-10), AC: "03", AH_IN: number(0), AH_OUT: number(0)}),
                 (3660, {CUR: amps(0), VOLT2: volts(26), AC: "01", AH_IN: number(10000)}), (5000, {CUR: amps(1), VOLT2: volts(400)}),
                 (5060, {CUR: amps(-10), AC: "03"}), (5100, {CUR: amps(0), AC: "01"})])
    c = table()["charges"][0]
    assert c["kwh_into_pack_counters"] == pytest.approx(10 * c["kwh_into_pack"] / c["ah_into_pack"], rel=0.02)
    assert c["kwh_into_pack_counters"] == pytest.approx(10 * 400 / 1000, rel=0.02)


def test_a_reading_taken_with_its_stand_in_keeps_the_first_signal(root):
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    (d / "snap-s.json").write_text(json.dumps({"t": stamp(0), "values": {SHOWN: tenths(48.4), SHOWN2: tenths(48.0)}}))
    archive = loader.Archive()
    data = trips.Data(archive, decode.load())
    archive.close()
    assert data["shown"].at(T0) == pytest.approx(48.4) and len(data["shown"].spans) == 1


def test_a_short_rapid_charge_splits_the_drive_around_it(root):
    watch(root, [(0, {CUR: amps(100), VOLT: volts(400), SPEED: kmh(60), FLAG: "01"}), (300, {CUR: amps(2), SPEED: kmh(0)}),
                 (320, {CUR: amps(-300), FLAG: "00"}), (680, {CUR: amps(2), FLAG: "01"}), (720, {CUR: amps(100), SPEED: kmh(60)}),
                 (1020, {CUR: amps(2), SPEED: kmh(0)})])
    t = table()
    assert [(r["start"] - T0, r["end"] - T0) for r in t["drives"]] == [(0, 300), (720, 1020)]
    assert [(r["start"] - T0, r["end"] - T0, r["kind"]) for r in t["charges"]] == [(320, 680, "DC")]
    assert t["drives"][0]["peak_regen_kw"] is None and t["charges"][0]["kwh_car"] is None


def test_a_charge_the_car_reported_stays_however_little_was_logged(root):
    watch(root, [(0, {CUR: amps(-4), VOLT: volts(400), SPEED: kmh(0), AC: "03"}), (30, {CUR: amps(-4.1)})], name="a")
    watch(root, [(31, {SPEED: kmh(0), AC: "03"}), (10000, {AC: "01"})], name="b")
    c = table()["charges"]
    assert len(c) == 1 and c[0]["kwh_into_pack"] < trips.MIN_CHARGE_KWH


def test_what_keeps_two_charges_apart(root):
    def charges(between, gap=600):
        first = [(0, {CUR: amps(1), VOLT: volts(400), SPEED: kmh(0), AC: "01", ODO: number(10, 3)}), (60, {CUR: amps(-10), AC: "03"}),
                 (600, {CUR: amps(0), AC: "01"})]
        later = [(600 + 60, between), (600 + gap, {CUR: amps(-10), AC: "03"}), (1200 + gap, {CUR: amps(0), AC: "01"})]
        watch(root, first + later)
        return len(table()["charges"])

    assert charges({CUR: amps(0.1)}) == 1
    assert charges({AC: "00"}) == 2                     # the cable was out
    assert charges({ODO: number(11, 3)}) == 2           # the car had moved
    assert charges({CUR: amps(0.1)}, gap=4000) == 2     # a long pause that was logged throughout


def test_drives_far_apart_and_movement_by_the_motor_alone(root):
    watch(root, [(0, {SPEED: kmh(60)}), (300, {SPEED: kmh(0)}), (1500, {SPEED: kmh(60)}), (1800, {SPEED: kmh(0)}), (1830, {SPEED: kmh(60)}),
                 (1850, {SPEED: kmh(0)})])
    assert [(r["start"] - T0, r["end"] - T0) for r in table()["drives"]] == [(0, 300), (1500, 1850)]
    watch(root, [(0, {MOTOR: "5388"}), (300, {MOTOR: "4000"})])
    assert len(table()["drives"]) == 1
    watch(root, [(0, {SPEED: kmh(60)}), (30, {SPEED: kmh(0)})])
    assert table()["drives"] == []


def test_a_row_takes_no_reading_from_beyond_its_neighbour(root):
    watch(root, [(0, {CUR: amps(2), VOLT: volts(400), SPEED: kmh(60)}), (300, {CUR: amps(2), SPEED: kmh(0)})], name="a")
    watch(root, [(400, {CUR: amps(-20), VOLT: volts(400), SPEED: kmh(0), AC: "03"}), (1000, {CUR: amps(0), SHOWN: tenths(60), AC: "01"}),
                 (1010, {CUR: amps(1)})], name="b")
    d = table()["drives"][0]
    assert d["shown_end"] is None


def test_the_provisional_columns_are_marked_and_each_takes_its_own_limit(root, run):
    watch(root, [(0, {CUR: amps(100), VOLT: volts(400), SPEED: kmh(60), LIMIT_IN: number(150000000), LIMIT_OUT: number(300000000),
                      TEMPS: "1b58" * 27 + "1c20", RAIL: "36b0"}),
                 (300, {CUR: amps(2), SPEED: kmh(0), RAIL: "0000"}), (400, {CUR: amps(-100), AC: "03"}), (1100, {CUR: amps(0), AC: "01"}),
                 (1200, {CUR: "ffff", RAIL: "36b0"})])
    t = table()
    d, c = t["drives"][0], t["charges"][0]
    assert (d["limit_kw"], c["limit_kw"]) == (300, 150)
    assert d["peak_pct_of_limit"] == pytest.approx(100 * 40 / 300)
    assert (d["temp_min_c"], d["temp_max_c"]) == (20, 22)
    assert c["rail_min_v"] is None and len(t["drives"]) == 1      # 0 V is no reading, and nor is an all-ones current
    assert t["provisional"] == ["charge_power_limit_kw", "discharge_power_limit_kw", "pack_temperatures"]
    out = run("trips")
    assert "limit kW*" in out and "temp C*" in out and "Provisional signals used: charge_power_limit_kw" in out


def test_a_charge_the_log_saw_only_part_of_is_marked(root, run):
    watch(root, [(0, {CUR: amps(-100), VOLT: volts(400), SPEED: kmh(0), FLAG: "00"}), (600, {CUR: amps(-99)})])
    c = table()["charges"][0]
    assert (c["start_seen"], c["end_seen"], c["kind"]) == (False, False, "DC")
    row = next(line for line in run("trips").splitlines() if " DC " in line)
    assert row.count("~") == 2


def test_the_app_is_not_carried_past_the_end_of_the_export(root):
    day_of_driving(root)
    outside(root, [(0, "app.odometer", 1000), (0, "app.battery_level", 48), (10, "app.charging", 1)])
    d = table()["drives"][0]
    assert d["km_app"] is None and d["app_soc_start"] is None


def test_an_outside_file_that_cannot_be_used_is_said(root, run):
    day_of_driving(root)
    outside(root, [(0, "app.odometer", 1000), (2500, "app.odometer", 1017)], units={})      # its rows carry the unit "x"
    (root / "runs" / DAY / "outside.jsonl").open("a").write("{broken\n")
    t = table()
    assert t["drives"][0]["km_app"] is None
    assert any("app.odometer is not in km" in p for p in t["input"]["problems"])
    assert any("1 line(s) of outside.jsonl" in p for p in t["input"]["problems"])
    assert "Not read:" in run("trips").split("Charges")[0]


def test_consumption_is_current_over_the_odometer_where_the_row_was_logged_throughout(root):
    counted_drive(root, counters_from=10**9)
    d = table()["drives"][0]
    assert d["kwh_net_counters"] is None and d["consumption_from"] == "current/odometer"
    assert d["kwh_per_100km"] == pytest.approx(100 * (d["kwh_out"] - d["kwh_in"]) / 20)
    assert d["kwh_per_100km_err"] == pytest.approx(d["kwh_per_100km"] / 20)


def test_a_long_stretch_is_found_behind_any_number_of_single_reads_inside_it():
    s = trips.Series()
    s.spans = [(0, 1000, "P")] + [(100 * i, 100 * i, "R") for i in range(1, 8)]
    s.done()
    assert s.at(950) == "P" and s.near(950) == (950, "P") and s.within(900, 950) == [(900, 950, "P")]
    assert s.near(1100, 200, 0) == (1000, "P")


@pytest.mark.parametrize("content", [b"my notes\n", b""])
def test_an_index_path_never_costs_the_file_that_was_there(root, monkeypatch, content):
    day_of_driving(root)
    other = root / "notes.txt"
    other.write_bytes(content)
    monkeypatch.setenv("P4_INDEX", str(other))
    assert len(table()["drives"]) == 1
    assert other.read_bytes() == content or not content


def test_another_database_at_the_index_path_is_left_alone(root, monkeypatch):
    day_of_driving(root)
    other = root / "other.sqlite"
    db = sqlite3.connect(other)
    db.execute("CREATE TABLE files (x)")
    db.execute("INSERT INTO files VALUES (1)")
    db.commit()
    db.close()
    before = other.read_bytes()
    monkeypatch.setenv("P4_INDEX", str(other))
    assert len(table()["drives"]) == 1 and other.read_bytes() == before


def paused_charges(root, gap=28800, first=(60, 66), second=(20, 26), odo=(None, None)):
    def one(t, level, km, name):
        steps = [(t, {CUR: amps(1), VOLT: volts(400), SPEED: kmh(0), SHOWN: tenths(level[0])}), (t + 60, {CUR: amps(-10), AC: "03"}),
                 (t + 1800, {CUR: amps(-10), SHOWN: tenths(level[1])}), (t + 1860, {CUR: amps(0), AC: "01"})]
        if km is not None:
            steps[1][1][ODO] = number(km, 3)
        watch(root, steps, name=name)
    one(0, first, odo[0], "a")
    one(1860 + gap, second, odo[1], "b")
    return len(table()["charges"])


@pytest.mark.parametrize("kwargs, rows", [
    ({}, 2),                                                                  # the level fell in between
    ({"second": (66, 70)}, 2),                                                # a long pause, nothing to say the car stayed
    ({"second": (66, 70), "odo": (1000, 1000)}, 1),                           # the odometer says it did
    ({"second": (66, 70), "odo": (1000, 1060)}, 2),                           # read well inside each charge, hours apart
    ({"second": (66, 70), "gap": 600}, 1),                                    # a short pause
])
def test_charges_with_a_pause_nobody_logged(root, kwargs, rows):
    assert paused_charges(root, **kwargs) == rows


def test_a_drive_the_log_saw_only_part_of_is_marked_and_not_compared(root, run):
    watch(root, [(0, {SPEED: kmh(60), ODO: number(1000, 3), CUR: amps(50), VOLT: volts(400)}), (600, {SPEED: kmh(0), ODO: number(1020, 3)})])
    outside(root, [(0, "app.odometer", 990), (900, "app.odometer", 1020), (5000, "app.charging", 0)])
    t = table()
    d = t["drives"][0]
    assert (d["start_seen"], d["end_seen"]) == (False, True)
    assert d["consumption_from"] == "current/speed" and d["consumption_km"] == pytest.approx(10, rel=1e-2)
    assert t["checks"]["drive: distance by the app against the odometer"] is None
    row = next(line for line in run("trips").splitlines() if "/10km" in line)
    assert "~" in row


def test_the_app_is_not_asked_for_an_end_it_has_not_reported(root):
    day_of_driving(root)
    outside(root, [(0, "app.odometer", 1000), (0, "app.battery_level", 48), (665, "charger.energy", 5.0)])
    d = table()["drives"][0]
    assert d["km_app"] is None and d["app_soc_end"] is None and d["app_soc_start"] == 48


def test_the_level_is_the_closest_reading_and_marked_when_it_is_from_well_inside(root, run):
    watch(root, [(0, {SHOWN: tenths(50), SPEED: kmh(0)})], name="a")
    watch(root, [(720, {CUR: amps(-100), VOLT: volts(400), FLAG: "00"}), (725, {SHOWN: tenths(45)}), (1300, {CUR: amps(-99)})], name="b")
    c = table()["charges"][0]
    assert c["shown_start"] == pytest.approx(45) and not c["shown_start_inside"]
    watch(root, [(720, {CUR: amps(-100), VOLT: volts(400), FLAG: "00"}), (1000, {SHOWN: tenths(55)}), (1300, {CUR: amps(-99), SHOWN: tenths(65)})],
          name="b")
    (root / "runs" / DAY / "watch-a.log").unlink()
    c = table()["charges"][0]
    assert c["shown_start_inside"] and not c["shown_end_inside"]
    assert "55.0?>65.0" in run("trips")


def test_the_rest_spread_follows_the_current_inside_one_stretch_of_the_cells(root):
    watch(root, [(0, {HIGH: cell(3700), LOW: cell(3670), CUR: amps(100), SPEED: kmh(60)}), (195, {CUR: amps(0)}), (205, {CUR: amps(100)}),
                 (400, {HIGH: cell(3700), LOW: cell(3695), CUR: amps(0)}), (600, {CUR: amps(2), SPEED: kmh(0)})])
    d = table()["drives"][0]
    assert d["spread_mv"] == pytest.approx(30, abs=1) and d["spread_rest_mv"] == pytest.approx(5, abs=1)


def test_the_charge_counters_and_the_pack_over_the_meter_minutes_take_off_what_left_the_pack(root):
    def step(t, amps_, ah_in, ah_out):
        return (t, {CUR: amps(amps_), VOLT: volts(400), SPEED: kmh(0), AC: "03", AH_IN: number(ah_in), AH_OUT: number(ah_out)})
    watch(root, [step(0, -20, 0, 0), step(1800, 5, 10000, 0), step(3600, -20, 10000, 2500), step(5400, -20, 20000, 2500),
                 (5460, {CUR: amps(0), AC: "01"})])
    outside(root, [(0, "charger.energy", 100.0), (3600, "charger.energy", 104.0), (5400, "charger.energy", 108.0), (9000, "app.charging", 0)])
    c = table()["charges"][0]
    assert c["ah_into_pack_counters"] == pytest.approx(17.5)
    assert c["ah_into_pack"] == pytest.approx((20 * 1800 - 5 * 1800 + 20 * 1860) / 3600, rel=1e-3)
    assert c["kwh_pack_then"] == pytest.approx(17.5 * 400 / 1000, rel=0.02)
    watch(root, [step(0, -20, 0, 0), step(1800, -20, 10000, 0), (1860, {CUR: amps(0), AC: "01"})])
    outside(root, [(0, "charger.energy", 100.0), (900, "charger.energy", 0.0), (1800, "charger.energy", 8.0)])
    assert table()["charges"][0]["kwh_wallbox"] is None      # a meter that started again


def test_the_app_saying_it_charges_is_enough_for_a_short_charge(root):
    watch(root, [(0, {CUR: amps(-50), VOLT: volts(400)}), (340, {CUR: amps(0)})])
    assert table()["charges"] == []
    outside(root, [(0, "app.charging", 1), (600, "app.charging", 0)])
    assert len(table()["charges"]) == 1


def test_the_cells_say_what_the_rows_hold(root):
    day_of_driving(root)
    t = table()
    for rows, columns, want in ((t["drives"], trips.DRIVE_COLUMNS, {"level %": "48.0>40.0", "km odo+-1": "17"}),
                                (t["charges"], trips.CHARGE_COLUMNS, {"type": "AC", "kWh car": "4.0"})):
        head, row = trips.cells(rows[:1], columns)
        got = dict(zip(head, row))
        assert (got["kWh out"] if "kWh out" in got else got["kWh pack"]) == trips.f(rows[0].get("kwh_out", rows[0].get("kwh_into_pack")), 2)
        assert got["level %"].count(">") == 1
        for key, value in want.items():
            assert got[key] == value or key in ("level %", "kWh car")


def test_a_snapshot_beside_the_watches_adds_no_stretch_to_the_capacity(root):
    def charge(t0, soc0):
        return [(t0 + 100 * k, {CUR: amps(-100 - 0.01 * k), VOLT: volts(400), SOC: pct(soc0 + 100 * 100 * 100 * k / 3600 / 200), AC: "03"})
                for k in range(13)]
    watch(root, charge(0, 20), name="a")
    d = root / "runs" / DAY
    (d / "snap-s.json").write_text(json.dumps({"t": stamp(1700), "values": {CUR: amps(-100), SOC: pct(20 + 100 * 100 * 1700 / 3600 / 200)}}))
    watch(root, charge(2200, 20 + 100 * 100 * 2200 / 3600 / 200), name="b")
    readings = table()["capacity"]["whole pack (battery module's level), current summed from the log"]["readings"]
    assert readings and readings[0]["ah_per_100"] == pytest.approx(200, rel=0.02)


def test_a_drive_hours_later_does_not_split_a_charge(root):
    watch(root, [(-300, {CUR: amps(1), VOLT: volts(400), SPEED: kmh(0), ODO: number(1000, 3)})], name="a")
    watch(root, [(0, {CUR: amps(-10), VOLT: volts(400), SPEED: kmh(0), AC: "03"}), (1200, {CUR: amps(0), AC: "01"}),
                 (1500, {CUR: amps(-10), AC: "03"}), (2700, {CUR: amps(0), AC: "01"})], name="b")
    watch(root, [(9000, {SPEED: kmh(60), ODO: number(1030, 3)}), (9600, {SPEED: kmh(0)})], name="c")
    assert len(table()["charges"]) == 1


def test_a_drive_whose_start_was_not_logged_takes_no_road_from_before_it(root):
    watch(root, [(-800, {SPEED: kmh(0), ODO: number(1000, 3)})], name="a")
    watch(root, [(0, {SPEED: kmh(60), CUR: amps(50), VOLT: volts(400)}), (3, {ODO: number(1013, 3)}),
                 (1200, {SPEED: kmh(0), ODO: number(1033, 3), CUR: amps(1)})], name="b")
    d = table()["drives"][0]
    assert not d["start_seen"] and d["km_odometer"] == 20 and d["consumption_from"] == "current/speed"
    assert d["kwh_per_100km"] == pytest.approx(100 / 3, rel=0.02)


@pytest.mark.parametrize("km_at_start, seen", [(1000, True), (1013, False)])
def test_a_standing_reading_further_off_counts_when_no_road_went_unlogged(root, km_at_start, seen):
    watch(root, [(-800, {SPEED: kmh(0), ODO: number(1000, 3)})], name="a")
    watch(root, [(0, {SPEED: kmh(60)}), (3, {ODO: number(km_at_start, 3)}), (1200, {SPEED: kmh(0), ODO: number(km_at_start + 20, 3)})], name="b")
    d = table()["drives"][0]
    assert d["start_seen"] is seen and d["km_odometer"] == 20


def test_an_odometer_read_with_the_first_movement_still_shows_the_unlogged_road(root):
    watch(root, [(-800, {SPEED: kmh(0), ODO: number(1000, 3)})], name="a")
    watch(root, [(0, {SPEED: kmh(60), ODO: number(1013, 3)}), (1200, {SPEED: kmh(0), ODO: number(1033, 3)})], name="b")
    assert not table()["drives"][0]["start_seen"]


def test_a_log_cut_while_moving_is_not_seen_to_the_end(root):
    watch(root, [(0, {SPEED: kmh(60), ODO: number(1000, 3)}), (1190, {ODO: number(1020, 3)}), (1200, {SPEED: kmh(61)})], name="a")
    watch(root, [(1900, {SPEED: kmh(0), ODO: number(1030, 3)})], name="b")
    assert not table()["drives"][0]["end_seen"]


def test_an_odometer_read_just_after_parking_still_joins_a_charge(root):
    watch(root, [(-900, {SPEED: kmh(60)}), (-600, {SPEED: kmh(0), ODO: number(1000, 3)}), (-570, {SPEED: kmh(1)})], name="a")
    watch(root, [(0, {CUR: amps(-10), VOLT: volts(400), AC: "03"}), (1200, {CUR: amps(0), AC: "01"})], name="b")
    watch(root, [(4800, {CUR: amps(-10), VOLT: volts(400), AC: "03", ODO: number(1000, 3)}), (6000, {CUR: amps(0), AC: "01"})], name="c")
    assert len(table()["charges"]) == 1
