"""The check in conftest.py that a run which left tests out does not pass."""
import os
import subprocess
import sys
from types import SimpleNamespace

import conftest
import pytest


def finish(monkeypatch, finished, collected, exitstatus=0, collectonly=False, worker=False):
    monkeypatch.setattr(conftest, "_finished", set())
    for name in finished:
        for when in ("setup", "call", "teardown"):
            conftest.pytest_runtest_logreport(SimpleNamespace(when=when, nodeid=name))
    config = SimpleNamespace(option=SimpleNamespace(collectonly=collectonly))
    if worker:
        config.workerinput = {}
    session = SimpleNamespace(config=config, testscollected=collected, exitstatus=exitstatus)
    conftest.pytest_sessionfinish(session, exitstatus)
    return session.exitstatus


@pytest.mark.parametrize("finished", [[], ["a"]])
def test_a_run_that_left_tests_out_fails(monkeypatch, capsys, finished):
    assert finish(monkeypatch, finished, 2) == pytest.ExitCode.TESTS_FAILED
    assert "%d of 2 collected tests finished" % len(finished) in capsys.readouterr().out


def test_a_test_without_its_teardown_has_not_finished(monkeypatch):
    monkeypatch.setattr(conftest, "_finished", set())
    for when in ("setup", "call"):
        conftest.pytest_runtest_logreport(SimpleNamespace(when=when, nodeid="a"))
    assert not conftest._finished


def test_a_whole_run_passes_and_other_results_stand(monkeypatch):
    assert finish(monkeypatch, ["a", "b"], 2) == 0
    assert finish(monkeypatch, [], 2, collectonly=True) == 0
    assert finish(monkeypatch, ["a"], 2, worker=True) == 0
    assert finish(monkeypatch, ["a"], 2, exitstatus=2) == 2


DYING = """

def pytest_collection_modifyitems(config):
    if int(getattr(config, "workerinput", {}).get("workerid", "gw0")[2:]) >= 1:
        os._exit(1)  # every worker but the first, and each one started in its place
"""


def test_pytest_xdist_cannot_pass_with_no_tests_run(tmp_path):
    pytest.importorskip("xdist", reason="pytest-xdist not installed: rebuild the image (./p4 build)")
    with open(conftest.__file__, encoding="utf-8") as f:
        (tmp_path / "conftest.py").write_text(f.read() + DYING, encoding="utf-8")
    (tmp_path / "test_x.py").write_text(
        "import pytest\n\n\n@pytest.mark.parametrize('i', range(16))\ndef test_x(i):\n    pass\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "COV_"))}
    env["PYTHONPATH"] = os.path.join(conftest.REPO, "tool")
    r = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-n", "2", "--dist", "worksteal", str(tmp_path)],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == pytest.ExitCode.TESTS_FAILED, r.stdout + r.stderr
    assert "0 of 16 collected tests finished" in r.stdout
