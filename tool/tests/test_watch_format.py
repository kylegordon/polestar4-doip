"""The watch log format: millisecond stamps and a line after every pass since 2026-12-27.

The same recording must read the same in the old form (whole-second stamps, changes only) and the new one, for
every reader. data/watch-format/ holds one made-up recording in both forms; the logs other tests use are tried too,
rewritten into the new form by upgrade(). Every value here is made up (the leads drive log is test_crosscheck's)."""
import datetime
import json
import os
import re
import shutil
import sys

import pytest

from conftest import REPO
from p4doip import analysis, crosscheck, sources, store
from p4doip.cli import WatchLog, main, watch_changes

sys.path.insert(0, os.path.join(REPO, "web"))
import gen  # noqa: E402
import server  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
PAIR = os.path.join(DATA, "watch-format")
LEADS = os.path.join(DATA, "watch-leads-drive.log")
DAY = "2026-11-14"
LOGS = ("watch-drive.log", "watch-unattended-charge-1.log")
FRACTION = re.compile(r"^((?:\d{4}-\d\d-\d\dT)?\d\d:\d\d:\d\d)\.\d+")
STAMP = re.compile(r"^((?:\d{4}-\d\d-\d\dT)?\d\d:\d\d:\d\d)((?:Z|[+-]\d\d:\d\d)?) (.*)$")
KEY = re.compile(r"^[0-9A-F]{4}:[0-9A-F]{4} ")


def downgrade(lines):
    """A new log as the watch wrote it before 2026-12-27: no pass lines, stamps cut to the whole second."""
    return [FRACTION.sub(r"\1", ln) for ln in lines if not analysis.is_pass(ln)]


def upgrade(lines):
    """An old log as the watch writes it now: milliseconds on every stamp, and a pass line wherever a pass must
    have ended (before a line of a DID read no later in the pass than the line before it, the order being that of
    the first lines; after the last line; and every 30 s of a quiet
    stretch: a watch writes one per pass, and long without one is a stall)."""
    order: dict[str, int] = {}
    out, seen, n, second, ms, last, beat = [], set(), 0, None, 0, None, None

    def stamp(m):
        nonlocal second, ms
        ms = min(ms + 37, 999) if m.group(1) == second else 5
        second = m.group(1)
        return "%s.%03d%s" % (m.group(1), ms, m.group(2))

    def done():
        nonlocal n, seen
        n += 1
        out.append("%s pass %d: 0.%03ds, %d answered, 0 failed" % (stamp(last), n, 40 * len(seen) % 1000, len(seen)))
        seen = set()

    for ln in lines:
        m = STAMP.match(ln)
        if not m:
            out.append(ln)
            continue
        key = KEY.match(m.group(3))
        place = order.setdefault(key.group(), len(order)) if key else None
        if key and seen and place <= max(order[k] for k in seen):
            done()
        now = datetime.datetime.combine(datetime.date.min, datetime.time.fromisoformat(m.group(1)[-8:]))
        while beat and now - beat > datetime.timedelta(seconds=30):
            beat += datetime.timedelta(seconds=30)
            n += 1
            out.append("%s%s.000%s pass %d: 0.001s, 0 answered, 0 failed" % (m.group(1)[:-8], beat.time().isoformat(), m.group(2), n))
        beat = None if m.group(3).startswith("ERROR") else now
        if key:
            seen.add(key.group())
            last = m
        elif m.group(3).startswith(("connected", "ERROR")):
            seen = set()  # a pass cut short gets no line
        out.append("%s %s" % (stamp(m), m.group(3)))
    if seen:
        done()
    return out


def read(path):
    with open(path) as f:
        return f.read().splitlines()


def make_root(base, form, files, marks=None):
    """A scratch project root holding one run day; files: (day, name, lines)."""
    root = base / form
    root.mkdir()
    os.symlink(os.path.join(REPO, "catalogue"), root / "catalogue")
    for day, name, lines in files:
        d = root / "runs" / day
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text("".join(ln + "\n" for ln in lines))
        if marks:
            shutil.copy(marks, d / "marks.jsonl")
    return root


@pytest.fixture
def roots(tmp_path):
    """The made-up recording as two roots: old form and new form."""
    return {form: make_root(tmp_path, form, [(DAY, n, read(os.path.join(PAIR, form, n))) for n in LOGS],
                            os.path.join(PAIR, "marks.jsonl")) for form in ("old", "new")}


def p4_out(monkeypatch, capsys, root, *argv):
    """A command's output and exit, with the root's own path taken out."""
    monkeypatch.setenv("P4_ROOT", str(root))
    store._SCANS_CACHE.clear()
    code = 0
    try:
        main(list(argv))
    except SystemExit as e:
        code = e.code
    got = capsys.readouterr()
    return (got.out + "\n--\n" + got.err + "\n--\n%s" % (code,)).replace(str(root), "ROOT")


# -- the pair itself -------------------------------------------------------------
@pytest.mark.parametrize("name", LOGS)
def test_the_two_forms_are_one_recording(name):
    new, old = read(os.path.join(PAIR, "new", name)), read(os.path.join(PAIR, "old", name))
    assert downgrade(new) == old and new != old
    assert any(analysis.is_pass(ln) for ln in new) and not any(analysis.is_pass(ln) for ln in old)
    assert all(re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00 ", ln) for ln in new)
    kinds = "\n".join(new)
    for part in ("connected: ", "baseline: ", "baseline over", " CHANGE ", " noisy ", " baseline-noise ", " MUTED after ",
                 "ERROR connection lost", "no response", "NRC 22", "  [") if name == LOGS[0] else (" CHANGE ", "no response"):
        assert part in kinds, part


def test_upgrade_writes_the_new_form_and_loses_nothing():
    old = read(LEADS)
    new = upgrade(old)
    assert downgrade(new) == old
    assert sum(analysis.is_pass(ln) for ln in new) > 50 and all(FRACTION.match(ln) for ln in new)
    bare = ["10:00:00 connected: 2 reads per pass -> x", "10:00:00 1601:AAAA 01", "10:00:00 1601:BBBB 02",
            "10:00:01 1601:AAAA CHANGE 01 -> 03", "10:00:01 ERROR connection lost: x; reconnecting"]
    assert upgrade(bare) == ["10:00:00.005 connected: 2 reads per pass -> x", "10:00:00.042 1601:AAAA 01",
                             "10:00:00.079 1601:BBBB 02", "10:00:00.116 pass 1: 0.080s, 2 answered, 0 failed",
                             "10:00:01.005 1601:AAAA CHANGE 01 -> 03", "10:00:01.042 ERROR connection lost: x; reconnecting"]


# -- the one reader ---------------------------------------------------------------
def both_readings(old, new, day, utc=False):
    so, sn = {}, {}
    ro, rn = analysis.readings(old, day, so, utc), analysis.readings(new, day, sn, utc)
    return ro, rn, so, sn


@pytest.mark.parametrize("utc", [False, True])
@pytest.mark.parametrize("source", [*LOGS, "leads"])
def test_readings_are_the_same_in_both_forms(source, utc):
    if source == "leads":
        old = read(LEADS)
        new = upgrade(old)
    else:
        old, new = read(os.path.join(PAIR, "old", source)), read(os.path.join(PAIR, "new", source))
    ro, rn, so, sn = both_readings(old, new, datetime.date.fromisoformat(DAY), utc)
    assert ro == rn and len(ro) > 20
    passes = sn.pop("passes")
    assert so.pop("passes") == [] and len(passes) == sum(analysis.is_pass(ln) for ln in new)
    assert so == sn and so["unparsed"] == 0
    assert all(r.t.microsecond == 0 for r in rn) and all(p.t.microsecond == 0 for p in passes)


def test_pass_lines_and_exact_times_are_there_for_a_reader_that_asks():
    new = read(os.path.join(PAIR, "new", LOGS[0]))
    st: dict = {}
    rs = analysis.readings(new, datetime.date.fromisoformat(DAY), st, exact=True)
    assert rs[0] == analysis.Reading(datetime.datetime(2026, 11, 14, 10, 0, 0, 149000), "1601:E37B", "03", "first")
    first = st["passes"][0]
    assert first == analysis.Pass(datetime.datetime(2026, 11, 14, 10, 0, 1, 509000), 1, 1.405, 9, 1, 10)
    # the lines of one pass are those since the pass line before it: here the second pass logged one change
    second = st["passes"][1]
    assert (second.number, second.before - first.before) == (2, 1) and rs[first.before].kind == "baseline-noise"
    # a pass cut short by a lost connection has no line, and a new watch in the same file counts from 1 again
    assert [p.number for p in st["passes"]] == [*range(1, 21), *range(1, 6)]
    # the cut pass's line sits before the `connected:` line: pass 14's own lines start after it
    cut = next(b for b in st["break_info"] if b[1] == "connected" and b[2] > 0)
    p13, p14 = st["passes"][12], st["passes"][13]
    assert p13.before < cut[2] < p14.before and [r.key for r in rs[p13.before:cut[2]]] == ["1631:D003"]
    assert sum(p.answered + p.failed for p in st["passes"][:20]) == 200
    # old stamps have nothing to add
    old = analysis.readings(downgrade(new), datetime.date.fromisoformat(DAY), exact=True)
    assert all(r.t.microsecond == 0 for r in old) and len(old) == len(rs)


@pytest.mark.parametrize("line,ok", [
    ("2026-11-14T10:00:01.509+00:00 pass 1: 1.405s, 9 answered, 1 failed", True),
    ("10:00:01 pass 12: 0s, 0 answered, 3 failed", True),
    ("2026-11-14T10:00:01.509+00:00 pass 1: 1.405s, 9 answered", False),
    ("2026-11-14T10:00:01.509+00:00 pass one: 1.405s, 9 answered, 1 failed", False),
    ("2026-11-14T10:00:01.509+00:00 1601:E37B pass 1: 1.405s, 9 answered, 1 failed", False),
    ("pass 1: 1.405s, 9 answered, 1 failed", False),
])
def test_only_a_whole_pass_line_is_one(line, ok):
    assert analysis.is_pass(line) is ok
    st: dict = {}
    assert analysis.readings([line], datetime.date(2026, 11, 14), st) == []
    assert (len(st["passes"]), st["unparsed"]) == ((1, 0) if ok else (0, 1))


@pytest.mark.parametrize("stamp,t", [
    ("2026-11-14T10:00:01.5+00:00", (1, 500000)), ("2026-11-14T10:00:01.123456789+00:00", (1, 123456)),
    ("2026-11-14T10:00:01.000+00:00", (1, 0)), ("10:00:01.999", (1, 999000)), ("2026-11-14T10:00:01.25Z", (1, 250000))])
def test_clock_reads_any_fraction_and_drops_it_unless_asked(stamp, t):
    day = datetime.date(2026, 11, 14)
    whole = datetime.datetime(2026, 11, 14, 10, 0, t[0])
    assert analysis.Clock(day)(stamp + " x") == whole
    assert analysis.Clock(day, exact=True)(stamp + " x") == whole.replace(microsecond=t[1])
    assert analysis.Clock(day, utc=True, exact=True)(stamp + " x") == whole.replace(microsecond=t[1])
    assert analysis.Clock(day)(stamp.replace(".", ".x") + " x") is None


def test_an_offset_other_than_utc_is_kept_with_a_fraction(tmp_path, monkeypatch):
    day = datetime.date(2026, 11, 14)
    line = "2026-11-14T10:00:01.250+01:00 1635:4802 3f38"
    assert analysis.Clock(day, utc=True, exact=True)(line) == datetime.datetime(2026, 11, 14, 9, 0, 1, 250000)
    assert analysis.Clock(day, utc=True)(line) == datetime.datetime(2026, 11, 14, 9, 0, 1)
    assert analysis.Clock(day)(line) == datetime.datetime(2026, 11, 14, 10, 0, 1)
    # the charge table of the status site takes its times from the line: the same instant with or without the fraction
    new = ["2026-11-14T13:12:00.870+02:00 1635:4802 3f38", "2026-11-14T13:12:00.915+02:00 1635:4801 3455",
           "2026-11-14T13:12:01.000+02:00 pass 1: 0.090s, 2 answered, 0 failed", "2026-11-14T13:12:02.400+02:00 1635:4802 CHANGE 3f38 -> 3f36"]
    got = {}
    for form, lines in (("old", downgrade(new)), ("new", new)):
        root = make_root(tmp_path, form, [(DAY, "watch-unattended-charge-2.log", lines)])
        monkeypatch.setattr(server, "W", str(root))
        server.charge_cache.clear()
        got[form] = server.charge_sessions()
    assert got["old"] == got["new"] and got["new"]
    assert got["new"][0]["points"][0]["e"] == datetime.datetime.fromisoformat("2026-11-14T13:12:00+02:00").timestamp()


# -- every command that reads watch logs -------------------------------------------
# (command, something its output must hold: it read the logs and did not just say "nothing found")
COMMANDS = [
    (("changes", "watch-drive.log"), "10:00:07 1601:E37B 05"),
    (("changes", "watch-drive.log", "--since", "10:00:07", "--until", "10:00:12", "--significant", "1"), "13 changes"),
    (("changes", "watch-unattended-charge-1.log", "--keys", "1635:4802,1635:DA31", "--width", "12"), "13:12:15 1635:DA31 no response"),
    (("correlate", DAY), "  -1s 1601:E37B 03 -> 05"),
    (("correlate", DAY, "--before", "5", "--after", "40"), "handbrake off (50 changes)"),
    (("correlate", DAY, "watch-drive.log"), "nothing happens (0 changes; no watch log covers this time)"),
    (("events", "DD0A"), "3 modules: 1001 1316 1A01"), (("events", "DD0A", "--json"), '"changes": 6'),
    (("events", "D003"), "0240 -> 0d44"), (("events", "D237"), "01 -> 02  1 module: 1317"), (("events", "E37B"), "09 -> 05"),
    (("events", "E3E8"), "4 events from 4 changes"), (("events", "2B20"), "18 noisy lines"),
    (("events", "42ED", "--date", DAY), "1380 -> NRC 22"),
    (("timein", "1601:E37B", "--by", "1631:D003", "--json"), '"logs": 1'),
    (("timein", "1001:DD0A", "--by", "1601:E37B,1317:D237"), "total 14 s in 1 logs (7 s of it with a DID unknown)"),
    (("timein", "1635:4801", "--by", "1635:497C", "--date", DAY), "total 17 s in 1 logs"),
    (("stepsize", "1631:D003", "1601:E3E8", "1635:4802", "--json"), '"distinct": 6'),
    (("stepsize", "1601:2B20", "--bytes", "4"), "20 lines used; 20 distinct values"),
    (("crosscheck", "--date", DAY), "94 readings in 2 file(s)"),
    (("report", DAY), "watch-drive.log: 55 changes"),
]


@pytest.mark.parametrize("argv,holds", COMMANDS, ids=lambda a: " ".join(a) if isinstance(a, tuple) else None)
def test_a_command_prints_the_same_for_both_forms(roots, argv, holds, monkeypatch, capsys):
    old, new = (p4_out(monkeypatch, capsys, roots[form], *argv) for form in ("old", "new"))
    assert old == new
    assert old.endswith("\n--\n0") and holds in old, old  # it ran, and read the logs


def test_the_marked_steps_are_counted_the_same(roots):
    """sources.read_watch, behind crosscheck's count of marked steps: spans, marked and unmarked changes, moves."""
    state = {"id": "stub_epb", "module": "1601", "did": "E37B", "name": "x", "confidence": "P", "len": 1,
             "values": {"03": "applied", "05": "moving", "09": "released"}}
    level = {"id": "stub_speed", "module": "1631", "did": "D003", "name": "x", "confidence": "P", "len": 2, "type": "u"}
    got = {}
    for form, root in roots.items():
        marks = sources.load_marks(str(root), [DAY])
        want = sources.Wanted({"1601:E37B": [state], "1631:D003": [level]}, frozenset(["1601:E37B", "1631:D003", "1635:4801"]),
                              marks.steps, [])
        got[form] = [sources.read_watch(want, (DAY, str(root / "runs" / DAY / name))) for name in LOGS]
        for log in got[form]:   # how old a value can be comes from the pass lines, which the old form has not
            log["spans"] = {k: [x._replace(gap=0.0) for x in spans] for k, spans in log["spans"].items()}
    assert got["old"] == got["new"]
    drive, charge = got["new"]
    assert drive["n"] == 71 and len(drive["spans"]["1601:E37B"]) >= 6 and len(charge["spans"]["1635:4801"]) == 3
    assert drive["changes"][("stub_epb", "1601:E37B")]["events"] and ("stub_speed", "1631:D003") in drive["moves"]


def test_crosscheck_grades_the_same_from_both_forms(tmp_path, monkeypatch, capsys):
    """The real drive log of test_regression_leads_drive: pairing by polling pass, held seconds and the report."""
    old = read(LEADS)
    roots = {form: make_root(tmp_path, form, [(d, "watch-leads.log", lines) for d in ("2025-03-15", "2025-03-16")])
             for form, lines in (("old", old), ("new", upgrade(old)))}
    got = {}
    for form, root in roots.items():
        logs = crosscheck.watch_logs(str(root), "2025-03-16")
        checks = {c["id"]: c for c in crosscheck.load_checks()}
        got[form] = (crosscheck.evaluate(checks["rear-motor-1637-speed"], logs, {"2025-03-16"}),
                     [(log.name, log.readings, log.unparsed) for log in logs],
                     p4_out(monkeypatch, capsys, root, "crosscheck", "--date", "2025-03-16"),
                     p4_out(monkeypatch, capsys, root, "crosscheck", "--since", "2025-03-15"),
                     p4_out(monkeypatch, capsys, root, "timein", "1631:E307", "--by", "1601:E3E8", "--json"),
                     p4_out(monkeypatch, capsys, root, "stepsize", "1601:E3E9", "1637:E303"))
    assert got["old"] == got["new"]
    assert got["old"][0]["days"]["2025-03-16"]["n"] == 98  # the number test_regression_leads_drive pins


def test_crosscheck_writes_the_same_report(roots, monkeypatch, capsys):
    out = {}
    for form, root in roots.items():
        p4_out(monkeypatch, capsys, root, "crosscheck", "--date", DAY, "--write")
        out[form] = (root / "runs" / DAY / "crosscheck.md").read_text().replace(str(root), "ROOT")
    assert out["old"] == out["new"] and "94 readings in 2 file(s)" in out["old"]


def test_a_log_spans_the_same_time_in_both_forms(roots):
    for name in LOGS:
        old, new = (watch_changes(str(roots[form] / "runs" / DAY / name), datetime.date.fromisoformat(DAY)) for form in ("old", "new"))
        assert old == new and old[1] < old[2]
    # the last line of the new form is a pass line, later than the last reading: it does not stretch the span
    last = read(os.path.join(PAIR, "new", LOGS[0]))[-1]
    assert analysis.is_pass(last)


# -- the private status site ---------------------------------------------------------
def test_the_status_pages_read_the_same_from_both_forms(roots, monkeypatch):
    got = {}
    for form, root in roots.items():
        monkeypatch.setattr(gen, "W", str(root))
        logs = sorted((root / "runs" / DAY).glob("watch-*.log"))
        got[form] = (gen.watch_last(), [gen.log_lines(str(p)) for p in logs])
    assert got["old"] == got["new"]
    last, pages = got["new"]
    assert last["1601:E37B"] == ("03", "%s 10:01:05" % DAY, "watch-drive.log") and len(last) == 16
    assert len(pages[0]) > 20 and not any("." in ln.split(" ")[0] for page in pages for ln in page)


def test_the_live_pages_read_the_same_from_both_forms(roots, monkeypatch):
    got = {}
    for form, root in roots.items():
        monkeypatch.setattr(server, "W", str(root))
        server.matrix_cache.clear()
        server.charge_cache.clear()
        matrix, charge = server.matrix_logs(), server.charge_sessions()
        keys = {}
        for i, name in enumerate(LOGS):  # update() follows the newest log: each in turn
            os.utime(root / "runs" / DAY / name, (2000000000 + i, 2000000000 + i))
            monkeypatch.setattr(server, "state", {"file": None, "pos": 0, "keys": {}, "events": []})
            server.update()
            assert server.state["file"].endswith(name)
            keys[name] = (server.state["keys"], server.state["events"])
        got[form] = json.loads(json.dumps([matrix, charge, keys]).replace(str(root), "ROOT"))
    assert got["old"] == got["new"]
    matrix, charge, keys = got["new"]
    assert len(matrix[0]["frames"]) == 4 and len(matrix[0]["speed"]) > 5
    assert charge and sum(len(s["points"]) for s in charge) > 5
    drive, events = keys[LOGS[0]]
    assert drive["1601:E37B"]["value"] == "03" and drive["1601:E37B"]["t"] == "10:01:05" and len(events) == 6
    assert not any("." in ln.split(" ")[0] for ln in events)


# -- the writer -----------------------------------------------------------------------
PASS_TEXT = re.compile(r" pass (\d+): (\d+\.\d{3})s, (\d+) answered, (\d+) failed$", re.M)


def test_watch_stamps_milliseconds_and_writes_a_line_per_pass(p4, sim, root):
    sim.script[(0x1601, 0xE37B)] = ["03", "05", "05", "09"]
    out = p4("watch", "1601:E37B,2B15", "1601:EEEE", "--passes", "4", "--name", "f", "--baseline", "0", "--show-first")
    lines = read(next(root.glob("runs/*/watch-f.log")))
    assert all(re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d ", ln) for ln in lines)
    passes = [PASS_TEXT.search(ln) for ln in lines if analysis.is_pass(ln)]
    assert [(int(m.group(1)), int(m.group(3)), int(m.group(4))) for m in passes] == [(n, 2, 1) for n in (1, 2, 3, 4)]
    assert all(0 <= float(m.group(2)) < 5 for m in passes)
    # each pass line closes its pass: the three first values, then one change each in passes 2 and 4, none in 3
    body = [ln.split(" ", 1)[1].split("  [")[0] for ln in lines]
    assert body[1:5] == ["1601:E37B 03", "1601:2B15 00", "1601:EEEE NRC 31", passes[0].group().strip()]
    assert body[5:] == ["1601:E37B CHANGE 03 -> 05", passes[1].group().strip(), passes[2].group().strip(),
                        "1601:E37B CHANGE 05 -> 09", passes[3].group().strip()]
    # the screen shows every other line and no pass line: the scripts that read it see what they always did
    assert not PASS_TEXT.search(out) and out.splitlines() == [ln for ln in lines if not analysis.is_pass(ln)]
    # and what was written reads back whole, the same as its old form
    st: dict = {}
    rs = analysis.readings(lines, datetime.date.today(), st)
    assert st["unparsed"] == 0 and len(st["passes"]) == 4 and [p.before for p in st["passes"]] == [3, 4, 4, 5]
    assert rs == analysis.readings(downgrade(lines), datetime.date.today())


def test_a_pass_cut_short_by_a_lost_connection_gets_no_line(p4, sim, root):
    sim.script[(0x1601, 0xE37B)] = ["03", "03", "09"]
    sim.drop_after = 3
    p4("watch", "1601:E37B,2B15", "--passes", "3", "--baseline", "0", "--name", "d")
    body = [ln.split(" ", 1)[1].split(": ")[0] for ln in read(next(root.glob("runs/*/watch-d.log")))]
    kinds = [b if b.startswith(("pass", "ERROR", "connected")) else "reading" for b in body]
    assert kinds.count("ERROR connection lost") == 1 and [k for k in kinds if k.startswith("pass")] == ["pass 1", "pass 2", "pass 3"]
    # more reads were sent than three passes hold: the pass that was cut is the one without a line
    assert kinds.count("connected") == 2 and sum(1 for _, uds in sim.seen if uds[0] == 0x22) > 6


def test_the_sweep_watch_writes_pass_lines_too(p4, sim, root):
    sim.script[(0x1601, 0xE37B)] = ["03", "05", "09"]
    plan = root / "plan.yaml"
    plan.write_text("slots:\n  - {module: '1601', ranges: 'E37B', watch: 'E37B,2B15', watch_secs: 0.4}\n")
    p4("sweep", "--plan", str(plan), "--timeout", "0.05")
    lines = read(next(root.glob("runs/*/watch-sweep-1601.log")))
    st: dict = {}
    analysis.readings(lines, datetime.date.today(), st)
    numbers = [p.number for p in st["passes"]]
    assert st["unparsed"] == 0 and numbers == list(range(1, len(numbers) + 1)) and len(numbers) >= 2
    assert all((p.answered, p.failed) == (2, 0) for p in st["passes"])
    assert all(FRACTION.match(ln) for ln in lines)


def test_a_sweep_watch_pass_cut_by_the_stop_gets_no_line(sim, root, monkeypatch):
    import argparse

    from p4doip import cli
    reads = []
    real = cli.connect

    def counting(a, forever=False):
        c = real(a, forever=forever)
        read_did = c.read_did
        c.read_did = lambda *key: (reads.append(key), read_did(*key))[1]
        return c
    monkeypatch.setattr(cli, "connect", counting)
    args = argparse.Namespace(host="127.0.0.1", port=sim.port, retries=5, retry_wait=0.05)
    cli.sweep_watch(args, 0x1601, [0xE37B, 0x2B15], 30, should_stop=lambda: len(reads) >= 3)  # stops inside pass 2
    lines = read(next(root.glob("runs/*/watch-sweep-1601.log")))
    assert len(reads) == 3 and [ln.split(" ", 2)[2].split(":")[0] for ln in lines if analysis.is_pass(ln)] == ["1"]


def test_the_pause_between_passes_is_not_in_a_pass(p4, sim, root):
    p4("watch", "1601:E37B", "--passes", "3", "--baseline", "0", "--interval", "0.4", "--name", "i")
    st: dict = {}
    analysis.readings(read(next(root.glob("runs/*/watch-i.log"))), datetime.date.today(), st, exact=True)
    assert len(st["passes"]) == 3 and all(p.seconds < 0.3 for p in st["passes"])
    assert all((b.t - a.t).total_seconds() >= 0.4 for a, b in zip(st["passes"], st["passes"][1:]))


def test_a_watch_with_every_did_hidden_is_refused(p4, sim, root):
    with pytest.raises(SystemExit, match="nothing left to watch"):
        p4("watch", "1601:E37B", "--hide", "E37B", "--passes", "2", "--baseline", "0", "--name", "h")
    assert not list(root.glob("runs/*/watch-h.log")) and sim.seen == []


def test_marks_and_scan_records_keep_whole_second_stamps(p4, root):
    p4("mark", "door")
    p4("scan", "1601", "--ranges", "E37B")
    mark = json.loads(next(root.glob("runs/*/marks.jsonl")).read_text())
    scan = [json.loads(ln) for ln in next(root.glob("runs/*/scan-1601.jsonl")).read_text().splitlines()]
    for t in [mark["t"], *(r["t"] for r in scan if "t" in r), *(r["run"] for r in scan if "run" in r)]:
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d", t), t
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d", store.stamp_ms())


def test_watchlog_keeps_pass_lines_off_the_screen(tmp_path, capsys):
    log = WatchLog(str(tmp_path / "w.log"))
    log("1601:E37B 03")
    log.done(7, 0.0412, 1, 0)
    assert "pass" not in capsys.readouterr().out and "1601:E37B 03" in read(tmp_path / "w.log")[0]
    assert read(tmp_path / "w.log")[1].endswith(" pass 7: 0.041s, 1 answered, 0 failed")


def test_a_pass_line_of_a_multi_watch_carries_its_requests():
    lines = ["2026-12-28T10:00:00.100+00:00 connected: 3 reads per pass -> x",
             "2026-12-28T10:00:00.200+00:00 1601:E37B 03",
             "2026-12-28T10:00:00.300+00:00 pass 1: 0.200s, 3 answered, 0 failed, 3 requests",
             "2026-12-28T10:00:00.400+00:00 pass 2: 0.100s, 3 answered, 0 failed",
             "2026-12-28T10:00:00.500+00:00 pass 3: 0.050s, 2 answered, 1 failed, 1 requests"]
    stats: dict = {}
    got = analysis.readings(lines, datetime.date(2026, 12, 28), stats)
    assert [r.key for r in got] == ["1601:E37B"] and stats["unparsed"] == 0
    assert [(p.number, p.answered, p.failed, p.requests) for p in stats["passes"]] == [(1, 3, 0, 3), (2, 3, 0, None), (3, 2, 1, 1)]
    assert all(analysis.is_pass(ln) for ln in lines[2:]) and not analysis.is_pass(lines[1])


def test_a_note_of_a_multi_watch_is_no_reading_no_break_and_not_unparsed():
    lines = ["2026-12-28T10:00:00.100+00:00 connected: 3 reads per pass -> x",
             "2026-12-28T10:00:00.200+00:00 1601:E37B 03",
             "2026-12-28T10:00:01.300+00:00 multi: 1601: no answer to 2 DIDs in one request (E37B,2B15); one at a time from now on",
             "2026-12-28T10:00:02.300+00:00 1601:E37B CHANGE 03 -> 05",
             "2026-12-28T10:00:02.400+00:00 pass 1: 2.200s, 3 answered, 0 failed, 4 requests"]
    with_note, without = {}, {}
    got = analysis.readings(lines, datetime.date(2026, 12, 28), with_note)
    assert got == analysis.readings(lines[:2] + lines[3:], datetime.date(2026, 12, 28), without)
    assert with_note == without and with_note["unparsed"] == 0 and len(with_note["breaks"]) == 1
    assert analysis.is_note(lines[2]) and not analysis.is_note(lines[1]) and not analysis.is_note(lines[4]) and not analysis.is_pass(lines[2])
