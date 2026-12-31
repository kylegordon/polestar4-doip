import os

import pytest

from p4doip.client import blocked_reason, read_dids
from p4doip.sim import SimGateway

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Values recorded from the car on 2026-11-10 (identity fields left out).
CAR = {
    "1001": {"DD0A": "0d"},
    "1601": {"E37B": "03", "2B1A": "00000100", "2B15": "00", "2B20": "0000056b", "2B24": "00010000"},
    "1635": {"4801": "77a7", "49EF": "01", "DA19": "ff03a6cf37"},
    "1A01": {"42F2": "42", "421B": "00000000", "4223": "000000", "DD0A": "0d"},
    "1316": {"F18C": "02160038", "DD0A": "0d"},
    "1317": {"F18C": "02160045"},
    "1251": {"F18C": "00000001"},
}


@pytest.fixture
def sim():
    with SimGateway({t: dict(d) for t, d in CAR.items()}) as s:
        yield s
        # Suite-wide invariant: whatever a test did, only reads ever reached the gateway.
        assert {uds[0] for _, uds in s.seen} <= {0x22, 0x24, 0x19, 0x3E}, "a non-read UDS request was sent"
        # ...over UDP nothing but DoIP's two status requests, each with no payload...
        assert set(s.udp_seen) <= {(0x4001, b""), (0x4003, b"")}, "a UDP message other than a status request was sent"
        # ...and no blocked read reached the gateway, alone, inside a multi-DID 0x22 or as a 0x24 scaling read.
        sent = [(tgt, did) for tgt, uds in s.seen for did in read_dids(uds)]
        assert not [x for x in sent if blocked_reason(*x)], "a blocked read was sent"


@pytest.fixture
def root(tmp_path, monkeypatch):
    """A scratch project root so commands can write runs/ and session-log.md."""
    monkeypatch.setenv("P4_ROOT", str(tmp_path))
    os.symlink(os.path.join(REPO, "catalogue"), tmp_path / "catalogue")
    return tmp_path


@pytest.fixture
def p4(sim, root, capsys):
    """Run a p4 command against the simulator; returns its stdout."""
    from p4doip.cli import main

    def run(*argv):
        main(["--host", "127.0.0.1", "--port", str(sim.port), "--retries", "5", "--retry-wait", "0.05", *argv])
        got = capsys.readouterr()
        run.err = got.err  # what the command said on stderr, for the tests that check it
        return got.out
    yield run
    # Suite-wide invariant: no command ever sends to a broadcast address (the client offers request_all; the CLI must not use it).
    from p4doip.client import is_functional
    assert not [t for t, _ in sim.seen if is_functional(t)], "a command sent to a broadcast address"


@pytest.fixture(autouse=True)
def privacy_key_state():
    """Each test starts with no cached stand-in key or warning, and none may make a key in the real tree
    (tests that need a key point P4_ROOT at a tmp dir)."""
    from p4doip import privacy
    privacy._keys.clear()
    privacy._warned.clear()
    real = os.path.join(REPO, *privacy.KEY_FILE)
    before = os.path.exists(real)
    yield
    privacy._keys.clear()
    privacy._warned.clear()
    assert os.path.exists(real) == before, "a test created %s" % real


# -- every collected test has to finish ------------------------------------------
_finished: set[str] = set()


def pytest_runtest_logreport(report):
    if report.when == "teardown":
        _finished.add(report.nodeid)


def pytest_sessionfinish(session, exitstatus):
    """pytest-xdist can exit 0 with tests not run (workers that die while collecting, an internal error in a worker), and the
    Pages workflow deploys on exit 0. Workers are left out: only the main process sees every report."""
    if hasattr(session.config, "workerinput") or session.config.option.collectonly:
        return
    if exitstatus == 0 and len(_finished) != session.testscollected:
        print("\nFAILED: %d of %d collected tests finished" % (len(_finished), session.testscollected))
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
