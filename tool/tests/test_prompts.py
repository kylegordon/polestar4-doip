"""scripts/prompts.sh: the cases in prompts_cases.sh, with a pretend player and a pretend watch log."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("flock") is None, reason="needs flock")
def test_prompts_cases(tmp_path: Path) -> None:
    cases = Path(__file__).with_name("prompts_cases.sh")
    r = subprocess.run(
        ["bash", str(cases), str(ROOT / "scripts/prompts.sh")], cwd=tmp_path, capture_output=True, text=True, timeout=240
    )
    assert "FAIL" not in r.stdout and r.returncode == 0, r.stdout + r.stderr
    cases_text = cases.read_text()
    assert r.stdout.count("ok   ") >= cases_text.count("\nc_"), r.stdout


@pytest.mark.parametrize("steps", sorted((ROOT / "scripts/prompts").glob("*.steps")), ids=lambda p: p.stem)
def test_step_lists_load(steps: Path, tmp_path: Path) -> None:
    """Every list parses, so a typing slip shows here and not at the car. The recordings are not in git: stand-ins."""
    text = (ROOT / "scripts/prompts.sh").read_text()
    script = tmp_path / "prompts.sh"
    script.write_text(text.replace("die \"no recording for: $l\"", ":").replace("wav_ms() {", "wav_ms() { echo 0; return;"))
    r = subprocess.run(["bash", str(script), "check", str(steps)], capture_output=True, text=True)
    assert r.returncode == 0 and "total at most" in r.stdout, r.stdout + r.stderr


@pytest.mark.parametrize("played, code, laptop", [(0, 0, False), (1, 0, True), (124, 124, False)])
def test_car_player_fallback(played: int, code: int, laptop: bool, tmp_path: Path) -> None:
    """The laptop speaker stands in when Bluetooth fails, not when a sound was cut off part way: that one was partly heard."""
    stubs = {
        "id": "echo 1000",
        "sudo": f'case "$*" in *pw-cli*) echo "bluez_output.x" ;; *) exit {played} ;; esac',
        "amixer": 'echo "Mono: Playback 8 [60%] [on]"',
        "aplay": 'touch "$MARK"',
    }
    for name, body in stubs.items():
        (tmp_path / name).write_text(f"#!/bin/bash\n{body}\n")
        (tmp_path / name).chmod(0o755)
    wav, mark = tmp_path / "car-player-test.wav", tmp_path / "laptop"
    wav.write_bytes(b"x")
    env = dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}", MARK=str(mark))
    r = subprocess.run(["bash", str(ROOT / "scripts/prompts/car-player.sh"), str(wav)], env=env, capture_output=True, text=True)
    assert (r.returncode, mark.exists()) == (code, laptop), r.stderr
