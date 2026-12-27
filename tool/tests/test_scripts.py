"""Shell scripts in scripts/. Kept out of test_prepublish.py, which is skipped where git is missing (the tool image)."""
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def test_sh_scripts_use_no_bash_only_syntax() -> None:
    """bash-only builtins silently skip checks under dash (CI/capture Linux). Scripts that name bash may use them."""
    texts = {p.name: p.read_text() for p in SCRIPTS.rglob("*.sh")}
    sh = {n: t for n, t in texts.items() if t.startswith("#!/bin/sh\n")}
    assert "prepublish-check.sh" in sh and "release.sh" in sh
    assert [n for n, t in sh.items() if "compgen" in t or "[[" in t] == []
    assert [n for n, t in texts.items() if n not in sh and not t.startswith("#!/bin/bash\n")] == []
