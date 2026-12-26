"""scripts/prompts.sh: the cases in prompts_cases.sh, with a pretend player and a pretend watch log."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("flock") is None, reason="needs flock")
def test_prompts_cases(tmp_path: Path) -> None:
    cases = Path(__file__).with_name("prompts_cases.sh")
    r = subprocess.run(
        ["bash", str(cases), str(ROOT / "scripts/prompts.sh")], cwd=tmp_path, capture_output=True, text=True, timeout=100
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
