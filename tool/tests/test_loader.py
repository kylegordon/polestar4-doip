"""The loader (p4doip/loader.py): one golden fixture per case in data/loader/, and its index. Every value here is made up."""
import datetime
import json
import os
import shutil
import sqlite3

import pytest

from p4doip import analysis, crosscheck, loader, sources

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
HERE = os.path.join(DATA, "loader")
DAY = "2026-11-14"
DAYS = {"watch-clockchange.log": "2026-10-25", "watch-passes.log": "2026-12-28"}
A, B, C = "1601:AAAA", "1601:BBBB", "1601:CCCC"


def lay_out(root):
    for name in os.listdir(HERE):
        if name != "golden.json":
            d = root / "runs" / DAYS.get(name, DAY)
            d.mkdir(parents=True, exist_ok=True)
            shutil.copy(os.path.join(HERE, name), d / name)


def clock(t):
    text = datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%d %H:%M:%S.%f")
    return text[:-7] if text.endswith("000000") else text[:-3]


def dump(runs):
    """What the loader makes of every file, as golden.json keeps it."""
    out = {"problems": runs.problems, "unparsed": runs.unparsed, "watches": {}, "snapshots": {}, "scans": {}}
    for w in runs.watches():
        out["watches"][w.name] = {
            "polling": ["%s to %s%s" % (clock(s.start), clock(s.end), " new watch" if s.new else "") for s in w.segments],
            "spans": {k: ["%s to %s: %s" % (clock(s.start), clock(s.end), s.value) for s in w.spans(k)] for k in sorted(w.reads)},
            "changes": {k: ["%s %s -> %s" % (clock(c.t), c.old, c.new) for c in w.changes(k)] for k in sorted(w.reads)},
            "passes": [[clock(p.t), *p[1:]] for p in w.passes], "lines": w.lines, "unparsed": w.unparsed, "private": w.private}
    for s in runs.snapshots():
        out["snapshots"][s.name] = {"t": s.t and clock(s.t), "values": dict(sorted(s.values.items())), "failed": s.failed, "private": s.private}
    for s in runs.scans():
        out["scans"][s.name] = {"reads": {k: [[t and clock(t), v] for t, v in rs] for k, rs in s.reads.items()},
                                "status": s.status, "broken": s.broken, "private": s.private}
    return out


@pytest.fixture
def runs(root):
    lay_out(root)
    return loader.Archive()


def test_every_case_reads_as_its_golden_copy(runs):
    with open(os.path.join(HERE, "golden.json")) as f:
        want = json.load(f)
    assert dump(runs) == want


def test_no_value_is_made_up_across_a_failure_a_break_or_a_restart(runs):
    t = datetime.datetime(2026, 11, 14, tzinfo=datetime.timezone.utc).timestamp()
    failed, resume, restart = (runs.watch(DAY, "watch-%s.log" % n) for n in ("failed", "resume", "restart"))
    assert failed.at(A, t + 36005) == "0001" and failed.at(A, t + 36015) is None and failed.at(A, t + 36035) is None
    assert failed.at(B, t + 36005) is None
    ends = [x for x in failed.spans(A) if x.value == "0003"][0]
    assert failed.at(A, ends.start) == "0003"                   # where one value ends and the next begins
    base = t + 11 * 3600
    assert resume.at(C, base + 30) == "20"
    assert resume.at(C, base + 300) is None                     # nothing was polled
    assert resume.at(C, base + 605) is None                     # its first pass after the break may not be over
    assert resume.at(C, base + 620) == "20"                     # read again, unchanged: the log says nothing
    base = t + 12 * 3600
    assert restart.at(A, base + 150) is None
    assert restart.at(A, base + 300) == "01"


def test_private_dids_reach_neither_the_caller_nor_the_index(runs, root):
    for part in (*runs.watches(), *runs.scans()):
        assert not [k for k in part.reads if k[5:] in ("F190", "ED20", "F13F", "FD50", "281F", "F18C")]
    assert not [k for s in runs.snapshots() for k in s.values if k[5:] in ("F18C", "EDA0")]
    db = sqlite3.connect(root / "local" / "index" / "runs.sqlite")
    keys = {k for k, in db.execute("SELECT key FROM reads")}
    assert keys == {A, B, C}
    assert "a1a2a3" not in "".join(i for i, in db.execute("SELECT info FROM files"))


def test_only_what_changed_is_read_again(runs, root, monkeypatch):
    seen = []
    parse = loader._parse
    monkeypatch.setattr(loader, "_parse", lambda item: seen.append(os.path.basename(item[2])) or parse(item))
    loader.Archive()
    assert seen == []
    d = root / "runs" / DAY
    with open(d / "watch-failed.log", "a") as f:
        f.write("2026-11-14T10:02:00+00:00 1601:BBBB CHANGE 06 -> 07\n")
    os.unlink(d / "watch-noisy.log")
    again = loader.Archive()
    assert seen == ["watch-failed.log"]
    assert [c.new for c in again.watch(DAY, "watch-failed.log").changes(B)] == ["06", "07"]
    assert (DAY, "watch-noisy.log") not in again.files("watch")
    size = os.stat(d / "watch-resume.log")
    text = (d / "watch-resume.log").read_text()
    (d / "watch-resume.log").write_text(text.replace("20 -> 21", "20 -> 22"))   # same length
    os.utime(d / "watch-resume.log", ns=(size.st_atime_ns, size.st_mtime_ns + 1))
    assert loader.Archive().watch(DAY, "watch-resume.log").changes(C)[-1].new == "22"
    del seen[:]
    monkeypatch.setattr(loader, "_fingerprint", lambda: "the reading code changed")
    loader.Archive()
    assert len(seen) == len(os.listdir(HERE)) - 2


def test_a_choice_of_days_leaves_the_other_days_in_the_index(runs, monkeypatch):
    one = loader.Archive(days=[DAY])
    assert {d for d, _ in one.files("watch")} == {DAY}
    assert runs.problems and runs.unparsed
    other = loader.Archive(days=["2026-10-25"])
    assert other.files("watch") and other.problems == [] and other.unparsed == 0
    monkeypatch.setattr(loader, "_parse", lambda item: pytest.fail("read again: %s" % item[2]))
    assert len(loader.Archive().files("watch")) == len(runs.files("watch"))
    assert loader.Archive(days=["2025-01-01"]).files("watch") == []


def test_a_deleted_day_leaves_the_index(runs, root):
    shutil.rmtree(root / "runs" / "2026-10-25")
    again = loader.Archive(days=[DAY])
    assert again._select("SELECT day FROM files WHERE day='2026-10-25'") == []


def test_a_damaged_index_is_built_again_and_one_that_cannot_be_written_is_not_needed(runs, root, capsys):
    want = dump(runs)
    path = root / "local" / "index" / "runs.sqlite"
    runs.close()
    path.write_bytes(b"not a database" * 100)
    assert dump(loader.Archive()) == want
    assert "building it again" in capsys.readouterr().err
    shutil.rmtree(root / "local" / "index")
    (root / "local" / "index").write_text("a file where the folder should be")
    assert dump(loader.Archive()) == want
    assert "into memory" in capsys.readouterr().err


def test_a_file_that_could_not_be_opened_is_tried_again(runs, monkeypatch):
    real = loader._watch

    def fails(day, path):
        raise PermissionError(path)
    monkeypatch.setattr(loader, "_watch", fails)
    monkeypatch.setattr(loader, "_fingerprint", lambda: "built anew")
    broken = loader.Archive()
    assert broken.files("watch") == [] and any("watch-failed.log: not read (PermissionError)" in p for p in broken.problems)
    monkeypatch.setattr(loader, "_watch", real)
    again = loader.Archive()
    assert len(again.files("watch")) == len([n for n in os.listdir(HERE) if n.startswith("watch-")]) and not any("Permission" in p for p in again.problems)


def test_a_day_that_is_not_there_is_named(runs):
    assert loader.Archive(days=[DAY, "2025-01-01"]).problems[-1] == "no run day 2025-01-01"


def test_damage_found_while_reading_names_the_file_to_delete(runs, root):
    path = root / "local" / "index" / "runs.sqlite"
    page = runs._select("PRAGMA page_size")[0][0]
    pages = runs._select("SELECT rootpage FROM sqlite_master WHERE name='reads'")[0][0]
    runs.close()
    again = loader.Archive()
    with open(path, "r+b") as f:
        f.seek((pages - 1) * page)
        f.write(b"\xff" * page)
    with pytest.raises(SystemExit, match="delete local/index/runs.sqlite"):
        list(again.watches())


def made(root, *lines, end="\n"):
    d = root / "runs" / DAY
    d.mkdir(parents=True, exist_ok=True)
    (d / "watch-made.log").write_text("\n".join(lines) + end)
    return next(loader.Archive().watches())


def test_with_pass_lines_a_pair_is_one_pass(root):
    """B follows A two passes later, within one second: the times alone would pair the new A with the new B."""
    lines = ["10:00:00.000 connected: 2 reads per pass -> x", "10:00:00.010 %s 01" % A, "10:00:00.020 %s 01" % B, "10:00:00.030 pass 1: 0.020s, 2 answered, 0 failed",
             "10:00:05.100 %s CHANGE 01 -> 02" % A, "10:00:05.130 pass 60: 0.020s, 2 answered, 0 failed", "10:00:05.200 pass 61: 0.020s, 2 answered, 0 failed",
             "10:00:05.300 %s CHANGE 01 -> 02" % B, "10:00:05.310 pass 62: 0.020s, 2 answered, 0 failed",
             "10:00:09.000 %s CHANGE 02 -> 03" % A, "10:00:09.010 ERROR connection lost: x; reconnecting",
             "10:00:20.000 connected: 2 reads per pass -> x", "10:00:20.050 %s CHANGE 02 -> 04" % B, "10:00:20.060 pass 63: 0.020s, 2 answered, 0 failed"]
    w = made(root, *lines)
    assert [(p.a, p.b) for p in w.pairs(A, B, bytes.hex, bytes.hex)] == [("01", "01"), ("02", "01"), ("02", "02"), ("03", "04")]


def test_a_watch_cut_before_its_first_pass_line_is_still_paired(root):
    w = made(root, "10:00:00.000 connected: 2 reads per pass -> x", "10:00:00.010 %s 01" % A, "10:00:00.020 %s 10" % B, "10:00:00.030 pass 1: 0.020s, 2 answered, 0 failed",
             "10:05:00.000 connected: 2 reads per pass -> x", "10:05:00.010 %s 05" % A, "10:05:00.020 %s 50" % B, "10:05:00.030 ERROR connection lost: x; reconnecting")
    assert [(p.a, p.b) for p in w.pairs(A, B, bytes.hex, bytes.hex)] == [("01", "10"), ("05", "50")]


def test_the_mark_of_a_copy_holds_nothing_private(root):
    marks = []
    for private in ("a1a2", "b1b2"):
        w = made(root, "10:00:00 1601:F18C %s" % private, "10:00:00 %s 01" % A, "10:00:01 %s 01" % B)
        assert w.lines == 3
        marks.append(json.loads(loader._parse(("watch", DAY, str(root / "runs" / DAY / "watch-made.log")))[0])["heads"])
    assert marks[0] == marks[1] and len(marks[0]) == 2


def test_the_longest_of_a_log_and_its_copies_counts(root):
    head = ["10:00:00.000 connected: 2 reads per pass -> x", "10:00:00.010 %s 01" % A, "10:00:00.020 %s 01" % B, "10:00:00.030 pass 1: 0.020s, 2 answered, 0 failed"]
    made(root, *head, "18:00:00.000 pass 9999: 0.020s, 2 answered, 0 failed")
    d = root / "runs" / DAY
    (d / "pi-watch-made.log").write_text("\n".join([*head, "10:05:00.000 pass 99: 0.020s, 2 answered, 0 failed"]) + "\n")   # the same lines, shorter
    (d / "a-watch-made.log").write_text("\n".join(head[:2]) + "\n")                                                        # one line of them
    (d / "watch-other.log").write_text("\n".join([*head[:2], "10:00:00.020 %s 02" % B]) + "\n")                            # another recording
    a = loader.Archive()
    assert a.files("watch") == [(DAY, "watch-made.log"), (DAY, "watch-other.log")]
    assert sorted(a.copies) == [(DAY, "a-watch-made.log"), (DAY, "pi-watch-made.log")]


def test_without_pass_lines_a_pass_cut_by_a_lost_connection_gives_no_pair(root):
    """A changed, and the connection was lost before B, which had changed too, was read."""
    w = made(root, "10:00:00 connected: 2 reads per pass -> x", "10:00:00 %s 01" % A, "10:00:00 %s 01" % B,
             "10:01:00 %s CHANGE 01 -> 02" % A, "10:01:00 %s CHANGE 01 -> 02" % B, "10:01:01 ERROR connection lost: x; reconnecting",
             "10:05:00 connected: 2 reads per pass -> x", "10:06:00 %s CHANGE 02 -> 03" % A, "10:06:01 ERROR connection lost: x; reconnecting",
             "10:09:00 connected: 2 reads per pass -> x", "10:09:00 %s CHANGE 02 -> 03" % B, "10:10:00 %s CHANGE 03 -> 04" % B)
    assert [(p.a, p.b) for p in w.pairs(A, B, bytes.hex, bytes.hex)] == [("01", "01"), ("02", "02"), ("03", "04")]
    assert [(p.a, p.b) for p in w.pairs(B, A, bytes.hex, bytes.hex)] == [("01", "01"), ("02", "02"), ("04", "03")]

def test_with_pass_lines_a_failed_read_and_a_wide_gap_give_no_pair(root):
    def log(gap):
        lines = ["10:00:00.000 connected: 2 reads per pass -> x"]
        for i, (a, b) in enumerate((("01", "01"), ("NRC 22", "02"), ("NRC 22", "03"), ("04", "04")), 1):
            old = ("01", "01") if i == 2 else ("NRC 22", "%02d" % (i - 1))
            for key, sec, new, was in ((B, 0, b, old[1]), (A, gap, a, old[0])):
                if i == 1 or new != was:
                    lines.append("10:%02d:%02d.000 %s %s" % (i, sec, key, new if i == 1 else "CHANGE %s -> %s" % (was, new)))
            lines.append("10:%02d:30.000 pass %d: 0.020s, 2 answered, 0 failed" % (i, i))
        return made(root, *lines)
    assert [(p.a, p.b) for p in log(1).pairs(A, B, bytes.hex, bytes.hex)] == [("01", "01"), ("04", "04")]
    assert log(10).pairs(A, B, bytes.hex, bytes.hex, 3) == []      # B is read 10 s before A
    assert len(log(10).pairs(A, B, bytes.hex, bytes.hex)) == 2     # but in the same pass


def test_pass_lines_show_how_long_a_quiet_watch_went_on(root):
    head = ["10:00:00.000 connected: 2 reads per pass -> x", "10:00:00.010 %s 01" % A, "10:00:00.020 %s 01" % B, "10:00:00.030 pass 1: 0.020s, 2 answered, 0 failed"]
    w = made(root, *head, "10:00:20.000 ERROR connection lost: x; reconnecting", "10:10:00.100 connected: 2 reads per pass -> x",
             "10:10:00.181 pass 2: 0.081s, 2 answered, 0 failed", "10:10:30.300 %s CHANGE 01 -> 02" % A, "10:10:30.381 pass 3: 0.081s, 2 answered, 0 failed",
             *("%02d:%02d:00.000 pass %d: 0.081s, 2 answered, 0 failed" % (10 + m // 60, m % 60, m) for m in range(11, 121)))
    at = w.segments[1].start
    assert [c.new for c in w.changes(A)] == ["02"]              # its first pass ended within the second it began
    assert w.at(A, at + 10) == "01" and w.at(A, at + 6000) == "02" and w.at(B, at + 6000) == "01"
    assert w.seconds() == 20 + 6600


def test_a_pair_of_a_cut_pass_counts_in_the_next_finished_one(root):
    w = made(root, "10:00:00.000 connected: 3 reads per pass -> x", "10:00:00.010 %s 01" % A, "10:00:00.020 %s 01" % B, "10:00:00.030 ERROR connection lost: x; reconnecting",
             "10:05:00.000 connected: 3 reads per pass -> x", "10:05:01.000 %s 07" % C, "10:05:01.100 pass 1: 0.100s, 3 answered, 0 failed",
             "10:06:00.000 %s CHANGE 01 -> 09" % A, "10:06:00.010 ERROR connection lost: x; reconnecting",
             "10:07:00.000 connected: 3 reads per pass -> x", "10:07:03.000 pass 2: 3.000s, 3 answered, 0 failed")
    t = w.segments[0].start
    assert [(p.t - t, p.a, p.b) for p in w.pairs(A, B, bytes.hex, bytes.hex)] == [(301, "01", "01"), (423, "09", "01")]


def test_a_resumed_watch_whose_first_pass_never_ends_is_not_known(root):
    w = made(root, "10:00:00.000 connected: 2 reads per pass -> x", "10:00:00.010 %s 01" % A, "10:00:00.020 %s 01" % B, "10:00:00.030 pass 1: 0.020s, 2 answered, 0 failed",
             "10:03:00.000 ERROR connection lost: x; reconnecting", "10:06:00.000 connected: 2 reads per pass -> x",
             "10:06:40.000 %s CHANGE 01 -> 02" % A, "10:06:50.000 ERROR connection lost: x; reconnecting")
    assert w.changes(A) == [] and w.at(B, w.segments[1].start + 45) is None


def test_a_resumed_watch_is_known_again_at_its_pass_line(root):
    """Its first pass took 30 s, longer than sources.Runs.settle."""
    w = made(root, "10:00:00.000 connected: 2 reads per pass -> x", "10:00:00.010 %s 01" % A, "10:00:00.020 %s 01" % B, "10:00:00.030 pass 1: 0.020s, 2 answered, 0 failed",
             "10:03:00.000 ERROR connection lost: x; reconnecting", "10:06:00.000 connected: 2 reads per pass -> x",
             "10:06:29.000 %s CHANGE 01 -> 02" % A, "10:06:30.000 pass 2: 30.000s, 2 answered, 0 failed",
             "10:06:40.000 %s CHANGE 02 -> 03" % A, "10:06:41.000 pass 3: 0.020s, 2 answered, 0 failed")
    at = w.segments[1].start
    assert [c.new for c in w.changes(A)] == ["03"]
    assert w.at(B, at + 25) is None and w.at(B, at + 31) == "01" and w.at(A, at + 20) is None


def test_an_old_watch_before_one_with_pass_lines_keeps_its_own_rule(root):
    w = made(root, "10:00:00 connected: 2 reads per pass -> x", "10:00:00 %s 01" % A, "10:00:01 %s 01" % B, "10:03:00 ERROR connection lost: x; reconnecting",
             "10:06:00 connected: 2 reads per pass -> x", "10:06:20 %s CHANGE 01 -> 02" % A, "12:00:00.000 connected: 2 reads per pass -> x",
             "12:00:00.010 %s 07" % A, "12:00:00.020 %s 07" % B, "12:00:00.030 pass 1: 0.020s, 2 answered, 0 failed")
    assert [c.new for c in w.changes(A)] == ["02"] and w.at(B, w.segments[1].start + 15) == "01"


def test_a_line_cut_while_it_was_written_is_not_read(root):
    w = made(root, "10:00:00 %s 0109" % A, "10:00:05 %s CHANGE 0109 -> 01" % A, end="")
    assert [r.value for r in w.reads[A]] == ["0109"] and w.unparsed == 1


def test_an_index_another_process_holds_is_left_alone(runs, root, monkeypatch, capsys):
    want = dump(runs)
    path = root / "local" / "index" / "runs.sqlite"
    runs.close()
    monkeypatch.setattr(loader, "WAIT_S", 0.1)
    inode = os.stat(path).st_ino
    held = sqlite3.connect(path, isolation_level=None)
    held.execute("BEGIN EXCLUSIVE")
    other = loader.Archive()
    held.close()
    assert other.in_memory and dump(other) == want
    assert "building it again" not in capsys.readouterr().err
    assert os.stat(path).st_ino == inode


@pytest.mark.parametrize("module", ["analysis", "crosscheck", "privacy", "sources", "loader"])
def test_a_change_in_the_reading_code_or_the_private_list_is_noticed(monkeypatch, tmp_path, module):
    before = loader._fingerprint()
    changed = tmp_path / "changed.py"
    changed.write_text("# another version")
    monkeypatch.setattr(loader if module == "loader" else getattr(loader, module), "__file__", str(changed))
    assert loader._fingerprint() != before


def test_many_files_are_read_by_several_processes(root):
    d = root / "runs" / DAY
    d.mkdir(parents=True)
    for i in range(loader.POOL_FROM + 3):
        (d / ("watch-%02d.log" % i)).write_text("%s 1601:AAAA %02x\n" % ("10:00:%02d" % i, i))
    assert [w.reads[A][0].value for w in loader.Archive().watches()] == ["%02x" % i for i in range(loader.POOL_FROM + 3)]


def test_files_are_chosen_by_the_dids_they_hold(runs):
    assert [n for _, n in runs.files("watch", [A.lower(), C])] == ["watch-resume.log"]
    w = next(runs.watches([C], [C]))
    assert list(w.reads) == [C] and w.lines == 7 and len(w.segments) == 2      # the polling is that of the whole log


def test_milliseconds_only_when_asked_for(runs):
    w, x = (r.watch("2026-12-28", "watch-passes.log") for r in (runs, loader.Archive(exact=True)))
    assert [r.t % 1 for r in w.reads[A]] == [0, 0] and [round(r.t % 1, 3) for r in x.reads[A]] == [0.99, 0.5]
    assert [round(p.t % 1, 3) for p in x.passes] == [0.021, 0.101, 0.56]


def test_an_old_and_a_new_log_of_one_recording_read_the_same(root):
    """The fixture pair of test_watch_format: whole-second stamps against milliseconds and pass lines. Pass lines can only
    add: changes after a break whose first pass is seen to be over, and the time a quiet watch went on."""
    got: list = []
    changes: list = []
    ends: list = []
    for form in ("old", "new"):
        d = root / form / "runs" / DAY
        shutil.copytree(os.path.join(DATA, "watch-format", form), d)
        a = loader.Archive(str(root / form))
        got.append([(w.name, [(s.start, s.new, s.first) for s in w.segments], w.reads) for w in a.watches()])
        ends.append([s.end for w in a.watches() for s in w.segments])
        changes.append({(w.name, k, c) for w in a.watches() for k in w.reads for c in w.changes(k)})
        assert got[-1]
    assert got[0] == got[1]
    assert changes[0] <= changes[1]
    assert all(a <= b for a, b in zip(*ends))


def test_a_watch_with_requests_for_several_dids_reads_the_same(root):
    """`watch --multi` adds the requests to each pass line and writes `multi:` notes: neither is a reading or a break."""
    with open(os.path.join(HERE, "watch-passes.log")) as f:
        plain = f.read().splitlines()
    multi = [ln + ", 2 requests" if " pass " in ln else ln for ln in plain]
    multi[2:2] = ["2026-12-28T10:00:01.000+00:00 multi: 1601: a request for 2 DIDs (AAAA,BBBB) failed (NRC 31); each DID is read alone"]
    multi.append("2026-12-28T10:00:06.000+00:00 multi: 1601:AAAA changed length (1 to 2 bytes); reading it alone from now on")
    got = []
    for name, lines in (("plain", plain), ("multi", multi)):
        d = root / name / "runs" / "2026-12-28"
        d.mkdir(parents=True)
        (d / "watch-passes.log").write_text("\n".join(lines) + "\n")
        w = loader.Archive(str(root / name), exact=True).watch("2026-12-28", "watch-passes.log")
        got.append(([(s.start, s.end, s.new) for s in w.segments], w.reads, {k: w.changes(k) for k in w.reads}, w.lines, w.unparsed,
                    [p[:6] for p in w.passes]))
        assert [p.requests for p in w.passes] == ([2, 2, 2] if name == "multi" else [None] * 3)
    assert got[0] == got[1]


@pytest.mark.parametrize("path", [os.path.join(HERE, n) for n in sorted(os.listdir(HERE)) if n.startswith("watch-")]
                         + [os.path.join(DATA, "watch-leads-drive.log")])
def test_it_agrees_with_the_readers_the_other_commands_use(root, path):
    """The same readings and polling times as analysis.readings and sources give crosscheck and timein."""
    day = DAYS.get(os.path.basename(path), DAY)
    d = root / "runs" / day
    d.mkdir(parents=True)
    shutil.copy(path, d)
    w = next(loader.Archive().watches())
    st: dict = {}
    with open(path) as f:
        rs = analysis.readings(f, datetime.date.fromisoformat(day), st, utc=True)
    mine = [r for r in rs if not loader.privacy.identifier_key(r.key)]
    assert w.readings() == mine and w.lines == len(rs) and w.unparsed == st["unparsed"]
    runs, _ = sources._timeline(rs, st["break_info"], {r.key for r in rs})
    assert w.runs.runs == runs.runs and w.runs.settle == runs.settle

