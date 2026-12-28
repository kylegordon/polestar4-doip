import importlib.util
import os
import pathlib
import re
import shutil
import subprocess
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "announce.sh"
PHRASES = ROOT / "scripts" / "announce" / "phrases.txt"
spec = importlib.util.spec_from_file_location("announce_render", ROOT / "scripts" / "announce" / "render.py")
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)
LINE = "Fast watch running."


class Box:
    """A copy of the script in its real layout, with two listed lines of which the first is recorded."""

    def __init__(self, root):
        self.root = root
        (root / "scripts" / "announce").mkdir(parents=True)
        self.script = root / "scripts" / "announce.sh"
        shutil.copy(SCRIPT, self.script)
        self.phrases = root / "scripts" / "announce" / "phrases.txt"
        self.phrases.write_text("# Old line.\n%s\nNot recorded." % LINE)
        self.dir = root / "local" / "announce"
        (self.dir / "wav").mkdir(parents=True)
        self.wav = self.dir / "wav" / "fast-watch-running.wav"
        self.wav.write_bytes(b"x")
        self.log = self.dir / "announce.log"
        self.played = root / "played"

    def program(self, name, body):
        path = self.root / name
        path.write_text("#!/bin/bash\n" + body)
        path.chmod(0o755)
        return str(path)

    def player(self, body=""):
        return self.program("player", 'echo "$*" >>"%s"\n%s' % (self.played, body))

    def say(self, *args, play="", **env):
        """Run it the way a script would, output captured; returns how long the caller waited."""
        start = time.monotonic()
        done = subprocess.run(["bash", str(self.script), *args], capture_output=True, timeout=8,
                              env=dict(os.environ, P4_ANNOUNCE_PLAYER=play or self.player(), **env))
        assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
        return time.monotonic() - start


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def wait_for(path, text):
    for _ in range(100):
        if path.exists() and text in path.read_text():
            return path.read_text()
        time.sleep(0.05)
    raise AssertionError("%s never held %r" % (path, text))


def test_plays_the_recording_of_the_line(box):
    box.say(LINE, play=box.player() + " -q -D x")
    log = wait_for(box.log, "done: fast-watch-running")
    assert "playing: fast-watch-running" in log
    *options, path = box.played.read_text().split()
    assert options == ["-q", "-D", "x"] and pathlib.Path(path).resolve() == box.wav.resolve()


def test_the_default_player_is_the_built_in_sound_card(box):
    box.program("aplay", 'echo "$*" >>"%s"\n' % box.played)
    box.say(LINE, play=" ", PATH="%s:%s" % (box.root, os.environ["PATH"]))
    wait_for(box.log, "done: ")
    assert box.played.read_text().startswith("-q -D plughw:CARD=PCH ")


@pytest.mark.parametrize("line", ["Battery at 42 percent.", "Fast watch running 42.", "Old line.", "../../etc/passwd",
                                  "$(touch pwned)", "x" * 5000])
def test_a_line_not_in_the_list_is_logged_not_played(box, line):
    # Even when a recording of it is still there.
    (box.dir / "wav" / (render.slug(line) + ".wav")).write_bytes(b"x")
    box.say(line)
    log = wait_for(box.log, "\n")
    assert log.endswith("not in phrases.txt: %s\n" % render.slug(line)) and len(log) < 300
    assert not box.played.exists()


def test_no_argument_and_a_missing_recording_are_logged(box):
    box.say()
    wait_for(box.log, "(empty)")
    box.say("Not recorded.")
    wait_for(box.log, "no recording: not-recorded")
    assert not box.played.exists()


def test_a_slow_player_does_not_hold_the_caller_and_a_second_line_is_dropped(box):
    play = box.player("sleep 3\n")
    assert box.say(LINE, play=play) < 1.5
    wait_for(box.played, "wav")
    assert box.say(LINE, play=play) < 1.5
    wait_for(box.log, "another is playing")
    assert box.played.read_text().count("\n") == 1


def test_a_task_gets_two_chimes_and_the_mark_is_not_spoken():
    assert render.chimes_and_words("! Turn climate off.") == (2, "Turn climate off.")
    assert render.chimes_and_words("Scan done.") == (1, "Scan done.")
    assert not re.search(r"^\s+!", PHRASES.read_text(), re.M)  # announce.sh looks for the mark at the start of the line


def test_a_task_for_the_driver_waits_for_the_line_before(box):
    box.phrases.write_text("%s\n! Turn climate off.\n" % LINE)
    (box.dir / "wav" / "turn-climate-off.wav").write_bytes(b"x")
    play = box.player("sleep 1\n")
    box.say(LINE, play=play)
    wait_for(box.played, "wav")
    assert box.say("Turn climate off.", play=play) < 0.9
    log = wait_for(box.log, "done: turn-climate-off")
    assert log.index("done: fast-watch-running") < log.index("playing: turn-climate-off")


def test_a_task_gives_up_on_a_line_that_never_ends(box):
    box.phrases.write_text("%s\n! Turn climate off.\n" % LINE)
    (box.dir / "wav" / "turn-climate-off.wav").write_bytes(b"x")
    box.script.write_text(box.script.read_text().replace("\nTASK_WAIT=20\n", "\nTASK_WAIT=1\n"))
    box.say(LINE, play=box.player("sleep 4\n"))
    wait_for(box.played, "wav")
    box.say("Turn climate off.")
    wait_for(box.log, "another is playing: turn-climate-off")


def test_a_hung_player_is_stopped_and_the_next_line_plays(box):
    text = box.script.read_text()
    assert "\nMAX_SECS=15\n" in text and "\nTASK_WAIT=20\n" in text
    player = int(re.search(r"P4_PLAYER_SECS:-(\d+)", (ROOT / "scripts" / "prompts" / "car-player.sh").read_text()).group(1))
    assert render.MAX_SECS < player < 15
    box.script.write_text(text.replace("\nMAX_SECS=15\n", "\nMAX_SECS=1\n"))
    box.say(LINE, play=box.player("exec sleep 30\n"))
    wait_for(box.log, "player exit 124")
    time.sleep(0.2)  # the lock goes when the first call exits, just after it logs
    box.say(LINE)
    wait_for(box.log, "done: ")


def test_the_callers_lock_and_pipe_are_not_kept_open(box):
    play = box.player("sleep 4\n")
    caller = 'exec 8>"$1"; flock 8; exec 12>&1; bash "$2" "$3"'
    start = time.monotonic()
    # Returns only when every holder of the output pipe (here also fd 12) has closed it.
    subprocess.run(["bash", "-c", caller, "x", str(box.root / "lock"), str(box.script), LINE], check=True,
                   stdout=subprocess.PIPE, env=dict(os.environ, P4_ANNOUNCE_PLAYER=play))
    assert time.monotonic() - start < 2
    wait_for(box.played, "wav")
    subprocess.run(["flock", "-n", str(box.root / "lock"), "true"], check=True)


@pytest.mark.parametrize("play, message", [("fail", "player exit 1: fast-watch-running: device busy"),
                                           ("/no/such/player", "player exit 127")])
def test_a_failing_or_missing_player_is_logged(box, play, message):
    fail = box.player("printf 'device\\nbusy\\n' >&2\nexit 1\n")
    box.say(LINE, play=fail if play == "fail" else play)
    assert wait_for(box.log, message).count("\n") == 2


def test_what_a_player_says_is_logged_when_it_works_too(box):
    box.say(LINE, play=box.player("echo laptop speaker >&2\n"))
    wait_for(box.log, "done: fast-watch-running (player: laptop speaker)")


def test_a_lock_that_cannot_be_opened_is_logged(box):
    (box.dir / "announce.lock").mkdir()
    box.say(LINE)
    wait_for(box.log, "cannot open the lock: fast-watch-running")
    assert not box.played.exists()


def test_a_missing_folder_is_made_and_the_line_logged(box):
    shutil.rmtree(box.root / "local")
    box.say(LINE)
    wait_for(box.log, "no recording: fast-watch-running")


def test_the_system_log_is_used_when_the_log_cannot_be_written(box):
    box.log.mkdir()
    box.program("logger", 'echo "$*" >"%s/syslog"\n' % box.root)
    box.say("Serial number 1234.", PATH="%s:%s" % (box.root, os.environ["PATH"]))
    log = wait_for(box.root / "syslog", "\n")
    assert log == "-t p4-announce -- announce.log cannot be written; not spoken, not in phrases.txt\n"


def test_a_missing_phrase_list_is_logged(box):
    box.phrases.unlink()
    box.say(LINE)
    wait_for(box.log, "cannot read phrases.txt")
    assert not box.played.exists()


@pytest.mark.parametrize("line", ["Suite 42: it's half-done", "  --Odd  start", "a" * 199 + " tail", "CAPS & 1,5"])
def test_both_scripts_name_a_line_the_same(box, line):
    box.say(line)
    assert wait_for(box.log, "\n").endswith("phrases.txt: %s\n" % render.slug(line))


def test_every_phrase_is_short_and_reaches_its_own_recording(box):
    shutil.copy(PHRASES, box.phrases)
    for name, line in render.read_phrases(PHRASES).items():
        assert len(line) <= (115 if line.startswith("!") else 60), line
        line = line.lstrip("! ")
        if name != "fast-watch-running":
            box.say(line)
            wait_for(box.log, "no recording: %s\n" % name)


@pytest.mark.parametrize("text, message", [("# note\nScan done.\nScan, done!\n", "same file name"), ("...\n", "cannot name"),
                                           ("Caf\u00e9.\n", "cannot name"), ("a" * 201, "cannot name"), ("# note\n", "no phrases")])
def test_phrases_that_cannot_work_are_refused(tmp_path, text, message):
    path = tmp_path / "p.txt"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit, match=message):
        render.read_phrases(path)
