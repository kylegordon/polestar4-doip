"""catalogue/hazards.yaml and its enforcement in the client."""
import os

import pytest

from p4doip import hazards
from p4doip.client import BlockedRead, CautionedRead, DoIP, caution_reason

from conftest import REPO


@pytest.fixture(autouse=True)
def _fresh_cache():
    hazards.clear_cache()
    yield
    hazards.clear_cache()


def write_hazards(root, text):
    """Write into a real directory: the root fixture's catalogue is a symlink to the repo, and writing
    through it would overwrite catalogue/hazards.yaml in the working tree."""
    d = os.path.join(str(root), "catalogue")
    if os.path.islink(d):
        os.unlink(d)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "hazards.yaml"), "w") as f:
        f.write(text)


def test_repo_hazards_file_is_valid():
    hs = hazards.load(os.path.join(REPO, "catalogue", "hazards.yaml"))
    assert {(h.module, h.did, h.action) for h in hs} >= {(0x1301, 0xEE13, "block"), (0x1301, 0xEE14, "block"), (0x1251, 0xD110, "caution")}
    assert all(h.why for h in hs)
    # removed 2026-12-15 after clean retests: must not come back without a new observation
    assert not [h for h in hs if h.module in (0x1601, 0x1691) and 0xD928 <= h.did <= 0xD92C]


def test_repo_hazards_keep_the_hud_polling_cautions():
    # Continuous polling of these 1251 DIDs while driving knocked out Pilot Assist (2026-11-15); keep them out of ordinary watches.
    hs = hazards.load(os.path.join(REPO, "catalogue", "hazards.yaml"))
    hud = {0xD110, 0xD904, 0xD905, 0xD992, 0xD993, 0xD995, 0xD996, 0xD997, 0xD998}
    assert {(0x1251, d, "caution") for d in hud} <= {(h.module, h.did, h.action) for h in hs}


def test_missing_file_still_blocks_the_builtin(root, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(root))
    hs = hazards.load()
    assert (0x1301, 0xEE13, "block") in {(h.module, h.did, h.action) for h in hs}


def test_bad_action_is_an_error(root, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(root))
    write_hazards(root, '- {module: "1601", did: "D928", action: "maybe", why: "x"}\n')
    with pytest.raises(ValueError, match="action"):
        hazards.load()


def test_builtin_block_cannot_be_downgraded(root, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(root))
    write_hazards(root, '- {module: "1301", did: "EE13", action: caution, why: "x"}\n')
    with pytest.raises(ValueError, match="downgrade"):
        hazards.load()


def test_duplicate_entries_are_an_error(root, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(root))
    write_hazards(root, '- {module: "1601", did: "D928", action: caution, why: "a"}\n'
                        '- {module: "1601", did: "D928", action: caution, why: "b"}\n')
    with pytest.raises(ValueError, match="duplicates"):
        hazards.load()


def test_caution_applies_to_the_module_and_functional_targets(root, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(root))
    write_hazards(root, '- {module: "1601", did: "D928", action: caution, why: "wake race"}\n')
    assert caution_reason(0x1601, 0xD928) and caution_reason(0x1FFF, 0xD928)
    assert caution_reason(0x1601, 0xD929) is None and caution_reason(0x1635, 0xD928) is None


def test_client_refuses_a_caution_read_unless_allowed(sim, monkeypatch):
    monkeypatch.setenv("P4_ROOT", REPO)
    hazards.clear_cache()
    # one connection: the simulator, like the car, takes one tester, and a quick reconnect can race its release
    with DoIP("127.0.0.1", sim.port) as c:
        with pytest.raises(CautionedRead):
            c.read_did(0x1251, 0xD110)
        assert not [u for _, u in sim.seen if u == b"\x22\xd1\x10"]
        c.allow_caution = True
        assert c.read_did(0x1251, 0xD110).status in ("ok", "nrc")


def test_client_refuses_a_caution_scaling_read_unless_allowed(sim, monkeypatch):
    """A hazard is on the DID, whichever read service asks about it: service 24 as service 22."""
    monkeypatch.setenv("P4_ROOT", REPO)
    hazards.clear_cache()
    with DoIP("127.0.0.1", sim.port) as c:
        with pytest.raises(CautionedRead):
            c.read_scaling(0x1251, 0xD110)
        assert sim.seen == []
        c.allow_caution = True
        assert c.read_scaling(0x1251, 0xD110).status == "nrc"
        assert [u.hex() for _, u in sim.seen] == ["24d110"]


def test_hazards_from_the_file_cover_scaling_reads(sim, root, monkeypatch):
    monkeypatch.setenv("P4_ROOT", str(root))
    write_hazards(root, '- {module: "1601", did: "E37B", action: block, why: "test"}\n'
                        '- {module: "1601", did: "2B15", action: caution, why: "test"}\n')
    with DoIP("127.0.0.1", sim.port) as c:
        with pytest.raises(BlockedRead):
            c.read_scaling(0x1601, 0xE37B)
        with pytest.raises(BlockedRead):
            c.request_all(0x1FFF, bytes.fromhex("24e37b"), window=0.1)  # a broadcast would reach the module
        with pytest.raises(CautionedRead):
            c.read_scaling(0x1601, 0x2B15)
        with pytest.raises(CautionedRead):
            c.request_all(0x1FFF, bytes.fromhex("242b15"), window=0.1)
        assert sim.seen == []
        assert c.read_scaling(0x1635, 0xE37B).status == "nrc"  # the same DID on another module is not covered
        c.allow_caution = True
        with pytest.raises(BlockedRead):  # --allow-caution never lifts a block
            c.read_scaling(0x1601, 0xE37B)


def test_ee14_is_built_in_so_a_missing_file_still_blocks_it(tmp_path):
    hs = hazards.load(str(tmp_path / "missing.yaml"))
    assert {(h.module, h.did, h.action) for h in hs} >= {(0x1301, 0xEE13, "block"), (0x1301, 0xEE14, "block")}
