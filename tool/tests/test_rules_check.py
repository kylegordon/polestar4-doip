"""scripts/rules-check.py: each rule has a text that breaks it and one that keeps it."""
import importlib.util
import os
import shutil
import subprocess
import sys

import pytest
import yaml

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load():
    spec = importlib.util.spec_from_file_location("rules_check", os.path.join(REPO, "scripts", "rules-check.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = load()
DOC = "docs/findings.md"


def read(path):
    with open(os.path.join(REPO, path), encoding="utf-8") as f:
        return f.read()


def signal(did="4801", grade="C", module="1635", extra=""):
    return '- {id: a_signal, module: "%s", did: "%s", name: "A: name, with {marks}", %sconfidence: %s,\n   examples: [{raw: "00", value: 0}]}\n' % (
        module, did, extra, grade)


def log(body, title="## Unreleased - Something found"):
    return "# Discovery log\n\n<!-- layout:\n## not an entry\n-->\n\n%s\n\nIntro.\n\n%s\n\n## 2026.12.27 - Before\n\n**Now Confirmed**\n\n- `1635:4801`: old\n" % (title, body)


CONFIRMED = "**Now Confirmed**\n\n#### 1635 HV battery (BECM)\n- `1635:4801`: charge\n  - 2 of 2 each way.\n"
LABELS = {"1601": "VDDM", "1635": "BECM", "1656": ""}
SIZES = {("1635", "4801"): 2, ("1635", "4907"): 6}


def opened(body):
    return R.open_entries(log(body), "2026.12.27")


# -- wording and dates --

@pytest.mark.parametrize("text", ["the offset is not checked yet", "Not yet compared with the dash", "it has not been compared yet",
                                  "never yet counted", "held for a second day", "needs another day", "waits for one more day",
                                  "still to do: yet to be checked", "Not checked against the app yet", "Not checked so far", "still to be checked",
                                  "P until seen on another day", "waits for a second drive day",
                                  "P: to be repeated on a second day", "one drive so far; to confirm on a second day"])
def test_waiting_words_fail(text):
    assert ":2: wording" in R.check_wording({DOC: "fine\n" + text + "\n"})[0]


@pytest.mark.parametrize("text", ["C needs the dash figure noted beside a reading", "label guess, not checked on this car", "on the second drive day", "it held until a day later", "Same again on a second day, 12 of 12", "the battery needs a day to cool",
                                  "The level before the drive equals the one on another day",
                                  "seen on another day too", "not compared: this car shows no figure"])
def test_plain_words_pass(text):
    assert R.check_wording({DOC: text}) == []


@pytest.mark.parametrize("text", ["the 11-20 log", "seen on 12-07.", "since 01-05, twice", "on 12-07 and later", "On 12-07 it rose",
                                  "until 12-07", "after 12-07.", "before 12-07", "from 12-07.", "of 12-07.", "on 12-07 a second drive", "On 12-07 to 12-09", "since 12-07 to 2026-12-09"])
def test_short_date_alone_fails(text):
    assert R.check_dates({DOC: text})


@pytest.mark.parametrize("text", ["on 2026-12-07", "bytes 10-15 not decoded", "from 10-20 °C", "of 10-12 V", "from 12-14 bytes", "10-20 times",
                                  "at 12:00:02-12:03:02", "the 11-20 minutes after", "since 2026.12.07",
                                  "of 10-12 kWh", "from 10-20 cm", "from 10-20 mph", "from 11-12 mA", "the 10-15 reads", "of 10-12 K", "from 10-12 to 14 V", "Fell from 10-12 to 8."])
def test_ranges_and_full_dates_pass(text):
    assert R.check_dates({DOC: text}) == []


# -- grade changes --

def grades(new, old, body):
    return R.check_grades(R.signals(new), R.signals(old), opened(body))


def test_a_regraded_signal_needs_its_bullet():
    assert grades(signal(), signal(grade="P"), CONFIRMED) == []
    assert "needs its own bullet" in grades(signal(), signal(grade="P"), "**Leads**\n\n- `1601:4801`: another module\n")[0]
    assert "needs its own bullet" in grades(signal(), "", CONFIRMED.replace("1635:4801", "1635:4802"))[0]


def test_only_a_bullet_about_this_reading_on_its_own_module_counts():
    p = signal(grade="P")
    for body in (CONFIRMED.replace("1635:4801", "1601:4801"), CONFIRMED.replace("#### 1635", "#### 1601").replace("1635:4801", "4801"),
                 CONFIRMED.replace("`1635:4801`: charge", "`1635:4802`: follows `1635:4801`")):
        assert "needs its own bullet" in grades(signal(), p, body)[0], body
    assert grades(signal(), p, CONFIRMED.replace("1635:4801", "4801")) == []
    several = signal(module="1601, 1635")
    assert grades(several, signal(module="1601, 1635", grade="P"), CONFIRMED) == []


def test_a_signal_moved_to_another_reading_needs_its_bullet():
    assert "on 1635:4800" in grades(signal(), signal(did="4800"), "**Not found**\n\n- nothing\n")[0]
    assert "on 1601:4801" in grades(signal(), signal(module="1601"), "**Not found**\n\n- nothing\n")[0]


def test_a_module_taken_off_a_signal_is_said_unless_another_signal_has_it():
    nothing, both = "**Not found**\n\n- nothing\n", signal(module="1601,1635")
    assert "no longer on 1601:4801" in grades(signal(), both, nothing)[0]
    assert grades(signal(), both, "**Corrections**\n\n#### 1601 X (VDDM)\n- `1601:4801`: withdrawn\n") == []
    split = signal() + signal(module="1601").replace("a_signal", "b_signal")
    assert [p for p in grades(split, both, nothing) if "no longer" in p] == []


def test_a_signal_widened_to_another_module_needs_that_module_named():
    wider = signal(module="1635,1691")
    assert "1691:4801" in grades(wider, signal(), CONFIRMED)[0]
    assert grades(wider, signal(), CONFIRMED.replace("#### 1635 HV battery (BECM)", "#### 1635, 1691 Both (BECM, X)").replace("`: ", "`, `1691:4801`: ")) == []


def test_a_provisional_signal_under_unconfirmed_is_a_lead():
    assert "needs its own bullet under a Provisional" in grades(signal(grade="P"), "", CONFIRMED.replace("Now Confirmed", "Unconfirmed"))[0]


def test_a_renamed_id_is_no_change():
    assert grades(signal().replace("a_signal", "b_signal"), signal(), "**Not found**\n\n- nothing\n") == []


def test_a_new_id_with_a_new_meaning_is_a_change():
    other = signal().replace("a_signal", "b_signal").replace("A: name", "Another meaning")
    assert len(grades(other, signal(), "**Not found**\n\n- nothing\n")) == 2


def test_a_lead_about_another_side_of_the_reading_may_stay():
    more = CONFIRMED + "\n**Leads**\n\n#### 1635 HV battery (BECM)\n- `1635:4801` while driving: perhaps more\n"
    assert grades(signal(), signal(grade="P"), more) == []
    assert "still has it under Leads" in grades(signal(), signal(grade="P"), more.replace(" while driving", " charge level"))[0]


def test_a_provisional_signal_under_confirmed_fails_even_unchanged():
    assert "is P in the catalogue" in grades(signal(grade="P"), signal(grade="P"), CONFIRMED)[0]
    assert grades(signal(), signal(), CONFIRMED) == []


def test_signals_sharing_a_reply_each_need_their_bytes_named():
    two = signal(extra="offset: 0, len: 1, ") + signal(extra="offset: 1, len: 2, ").replace("a_signal", "b_signal")
    assert len(grades(two, "", CONFIRMED)) == 2
    both = CONFIRMED.replace("`: charge", "` byte 0: charge") + "- `1635:4801` bytes 1-3: more\n"
    assert grades(two, "", both) == []


def test_one_bullet_may_cover_several_bytes_or_modules_in_words():
    two = signal(extra="offset: 0, len: 1, ") + signal(extra="offset: 1, len: 1, ").replace("a_signal", "b_signal")
    assert grades(two, "", CONFIRMED.replace("charge", "which door, one byte each")) == []
    also = CONFIRMED.replace("`1635:4801`: charge", "`1631:4801`: high voltage on, and the same on `1635`")
    assert grades(signal(), signal(grade="P"), also) == []


def test_a_section_with_words_after_the_bold_is_a_section():
    left = CONFIRMED + "\n**Leads** (not in the catalogue)\n\n- `1635:4801`: perhaps the charge\n"
    assert any("still has it under Leads" in p for p in grades(signal(), signal(grade="P"), left))


def test_every_entry_above_the_last_release_counts():
    text = "## 2026.12.28.2 - B\n\nx\n\n## 2026.12.28 - A\n\n%s\n\n## 2026.12.27 - Before\n" % CONFIRMED
    assert R.check_grades(R.signals(signal()), {}, R.open_entries(text, "2026.12.27")) == []


def test_the_bullet_must_be_under_the_right_heading():
    provisional = CONFIRMED.replace("Now Confirmed", "New Provisional")
    assert grades(signal(grade="P"), "", provisional) == []
    assert "needs its own bullet under a Provisional" in grades(signal(grade="P"), "", CONFIRMED)[0]
    assert any("still has it under New Provisional" in p for p in grades(signal(), signal(grade="P"), CONFIRMED + "\n" + provisional))
    assert grades(signal(grade="P"), signal(), CONFIRMED.replace("Now Confirmed", "Corrections")) == []


def test_a_graded_signal_left_as_a_lead_fails():
    left = CONFIRMED + "\n**Leads**\n\n- `1635:4801`: perhaps the charge\n"
    assert ["still has it under Leads" in p for p in grades(signal(), signal(grade="P"), left)] == [True]


def test_only_the_same_part_of_the_reply_counts():
    part = signal(extra="offset: 1, len: 2, ")
    assert grades(part, "", CONFIRMED.replace("`: charge", "` bytes 1-2: charge")) == []
    assert grades(part, "", CONFIRMED.replace("`: charge", "` bytes 4-5: charge"))
    other_part_is_a_lead = CONFIRMED.replace("`: charge", "` bytes 1-2: charge") + "\n**Leads**\n\n- `1635:4801` byte 7: perhaps more\n"
    assert grades(part, "", other_part_is_a_lead) == []


def test_unchanged_signals_and_released_entries_are_not_asked_for():
    assert grades(signal(), signal(), "**Not found**\n\n- nothing\n") == []
    assert grades(signal(), signal(grade="P"), "**Not found**\n\n- nothing\n"), "the released entry's bullet must not count"


def test_a_removed_signal_is_said():
    assert "has left the catalogue" in grades("", signal(), CONFIRMED.replace("4801", "4802"))[0]
    assert grades("", signal(), "**Corrections**\n\n- `1635:4801`: withdrawn\n") == []
    assert grades("", signal(), "**Corrections**\n\n- Withdrawn: `1635:4801`, a charge\n") == []


def test_a_grade_in_docs_follows_the_catalogue():
    sigs = R.signals(signal())
    for stale in ("`a_signal` (`4801`, 0.1 V; P)", "`a_signal` (`4801`, P; C needs one more stop)", "`a_signal` (C 2026-12-01, P since 2026-12-07)",
                  "`4801` (`a_signal`, P since 2026-12-01)", "`a_signal` and `other_id` (`4801`, `4802`, P)", "`a_signal` (C 2026-12-01, now P)"):
        assert R.check_findings({DOC: stale}, sigs), stale
    for good in ("`a_signal` (`4801`, C)", "`a_signal` (P 2026-12-07, C 2026-12-11)", "`a_signal` (`4801`)", "`other_id` (`4802`, P)",
                 "`a_signal` (`4801`, C since 2026-12-11: published until then as state, P)", "`a_signal` (P, 2026-12-22; C, 2026-12-25)",
                 "`a_signal` (P until 2026-12-25, then C)", "`a_signal` (P 2026-12-22, C from 2026-12-25)", "`a_signal`/`max` (`4801`, C)", "`4801` (`a_signal`, C)", "`4801` (`a_signal`)", "`a_signal`/`_rear` (`4801`; `a_signal` C, the other is P; P)"):
        assert R.check_findings({DOC: good}, sigs) == []


@pytest.mark.parametrize("item", [
    "**Wheel speeds**: found and placed (`1601:E3E4`)", "**Also not found**: the range. Door locks (`4054`) were found on 2026-11-14.",
    "**Also not found**: Steering Feel (not found on 2026-11-20, is `330A`, Confirmed 2026-12-22)", "**Lid**: known (C, 2026-11-14)",
    "**Rain**: washer request (`420A`/`41E9`, C); rain sensor not found", "**Rain**: not on the CEM but found on `1C01`",
    "**Rain**: graded C on 2026-12-28", "**Rain**: is C since 2026-12-28", "**Rain**: C, 2026-12-28"])
def test_an_answered_open_question_fails(item):
    assert ":3: answered" in R.check_answered("## Open questions\n\n- %s\n" % item)[0]


@pytest.mark.parametrize("item", [
    "**Also not found**: one-pedal level; the displayed range.", "**Tyre pressure**: no DID found among those searched. The scans found nothing either.",
    "**Rain sensor**: not found: one snapshot at 9 °C, C-rate unknown", "**Lateral acceleration**: not found. `2B11` follows another axis (P).",
    "**Tyre**: none of the 2,856 DIDs read by 2026-11-11 was found to hold it", "**Tyre**: no match for `1A01:281F` was found",
    "**Tyre**: it cannot be found on the CEM", "**Tyre**: still to be found, to be confirmed on a wet drive"])
def test_an_open_question_passes(item):
    assert R.check_answered("## Open questions\n\n- %s\n" % item) == []


def test_answers_outside_open_questions_are_not_its_business():
    assert R.check_answered("## 1601 VDDM\n\n- found (C)\n\n## Open questions\n\n- **A**: open\n\n## After\n\n- found (C)\n") == []


def test_a_hazard_change_is_said_for_its_own_module():
    one = '- {module: "1251", did: "D110", action: caution,\n   why: "see issue #2, did: AAAA"}\n'
    old, both = R.hazards(one), R.hazards(one + '- {module: "1301", did: "D110", action: block}\n')
    assert old == {("1251", "D110"): "caution"}
    assert R.check_hazards(both, old, opened("**Hazards**\n\n- `1301` (Mobileye): `D904`, `D110` keep off\n")) == []
    assert R.check_hazards(both, old, opened("**Hazards**\n\n#### 1301 Driver assistance (X)\n- `D110` read rate: keep off\n")) == []
    assert R.check_hazards(both, old, opened("**Hazards**\n\n#### 1251 HUD (HUD)\n- `D110`: keep off\n"))
    assert R.check_hazards(both, old, opened("**Hazards**\n\n- `1301:D10E`-`D111`: keep off\n")) == []
    said = "**Hazards**\n\n- `%s:D110`: keep off\n"
    assert R.check_hazards(both, old, opened(said % "1301")) == []
    assert "1301:D110 is block" in R.check_hazards(both, old, opened(said % "1251"))[0]
    assert "1301:D110 is gone" in R.check_hazards(old, both, opened(CONFIRMED))[0]
    assert "is caution in hazards.yaml, block" in R.check_hazards(old, {("1251", "D110"): "block"}, opened(CONFIRMED))[0]
    assert R.check_hazards(old, old, opened(CONFIRMED)) == []
    with pytest.raises(R.CannotRun):
        R.hazards('- {module: "1251", action: block}\n')


# -- layout --

def layout(body, **kw):
    text = log(body, **kw)
    return R.check_layout(text, R.open_entries(text, "2026.12.27"), LABELS, SIZES)


def test_the_layout_as_written_passes():
    assert layout("**Now Confirmed**\n\n#### 38 modules Odometer\n- `DD01` on every module: odometer\n\n#### 1601, 1635 Copies (VDDM, BECM)\n"
                  "- `1601:EE13` byte 1, `1635:EE13` byte 1: level\n  - 9 V.\n  - Rest of `1601:EE13`: not decoded\n\n#### 1656 Charging (?)\n"
                  "- Key card (no DID): a chip\n\n**Leads**\n\n#### 1601 Dynamics (right side) (VDDM)\n- `220A` byte 1: perhaps\n- The horn: perhaps\n") == []
    assert layout("Four on the battery (`1635`).\n\n" + CONFIRMED) == []
    whole = CONFIRMED.replace("`: charge", "` bytes 0-1: charge")
    assert layout(whole) == [], "the bullet covers the two bytes there are"
    assert layout("**Leads**\n\n#### 1601, 1656 Two (VDDM, ?)\n- `1601:D901`: x\n- `1601:2B38`: y\n\n#### 1656, 1656 Same (?)\n- `1656:EE13`: z\n") == []
    wrapped = whole.replace("bytes 0-1: charge", "byte 0: charge") + "  - Rest of the reply: byte 1 is\n    `1635:4802` again\n"
    assert layout(wrapped) == []


@pytest.mark.parametrize("body, says", [
    (CONFIRMED.replace("(BECM)", "(VDDM)"), "labels in modules.yaml are (BECM)"),
    (CONFIRMED.replace("#### 1635", "#### 1635, 1999").replace("(BECM)", "(BECM, X)"), "1999 is not in modules.yaml"),
    (CONFIRMED.replace(" (BECM)", ""), "a module heading is"),
    (CONFIRMED.replace("#### 1635 HV battery (BECM)\n", ""), "heading above it"),
    (CONFIRMED.replace("#### 1635 HV battery (BECM)", "#### 1601 Dynamics (VDDM)"), "heading of another module"),
    (CONFIRMED + "\n#### 1601 Dynamics (VDDM)\n- `1601:4A31`: x\n", "address order"),
    (CONFIRMED.replace("#### 1635 HV battery (BECM)", "#### 1635, 1601 Both (BECM, VDDM)"), "address order"),
    (CONFIRMED + "- `1635:4800`: x\n", "DID order"),
    (CONFIRMED.replace("`: charge", "` bits 0-3: charge"), "Rest of the reply"),
    (CONFIRMED.replace("each way.", "each way after a voice prompt."), "data only"),
    (CONFIRMED.replace("- `1635:4801`: charge", "- Charge, `1635:4801`"), "opens with"),
    (CONFIRMED.replace("`: charge", "` byte 1: charge"), "Rest of the reply"),
    (CONFIRMED.replace("each way.", "each way with `1601:E4A1`."), "in words, not codes"),
    (CONFIRMED.replace("each way.", "each way, by spoken steps."), "data only"),
    ("The reading `1635:4801` is new.\n\n" + CONFIRMED, "opening paragraph"),
])
def test_layout_slips_fail(body, says):
    found = layout(body)
    assert len(found) == 1 and says in found[0]


def test_entry_headings():
    assert "heading must be" in layout(CONFIRMED, title="## Next one: things")[0]
    later = "## 2026.12.28 - A\n\n## Unreleased - B\n\n## 2026.12.27 - C\n"
    assert any("Unreleased entry below" in p for p in R.check_layout(later, [], LABELS, SIZES))
    twice = "## 2026.12.28 - A\n\n## 2026.12.28 - B\n\n## 2026.12.27 - C\n"
    assert any("more than one entry for 2026.12.28" in p for p in R.check_layout(twice, [], LABELS, SIZES))


def test_a_released_version_without_an_entry_is_an_error():
    with pytest.raises(R.CannotRun):
        R.open_entries(log(CONFIRMED), "2026.12.26")


# -- leads, asks, pages --

def test_a_lead_check_on_a_catalogued_reading_fails():
    sigs = R.signals(signal())
    for form in ("- id: x\n  signal: lead:1635:4801\n", "- signal: 'lead:1635:4801'\n", '- {signal: "lead:1635:4801"}\n'):
        assert R.check_leads(form, sigs), form
    assert R.check_leads("  signal: lead:1635:4801\n", R.signals(signal(module="1601, 1635")))
    assert R.check_leads("- id: x\n  signal: lead:1601:4801\n- id: y\n  signal: a_signal\n#   signal  lead:<MOD:DID>\n", sigs) == []


def test_an_ask_left_behind_by_a_grade_change():
    new, old = R.signals(signal()), R.signals(signal(grade="P"))
    for ask in ("4801 needs one more clean stop.", "1601 4801/4802 stay P (not a test).", "Read 1635:4801 lacks a fall", "4801: 2 more stops",
                "a_signal Needs a fall", "retest 4801", "4801: two passes from C", "ask the owner about 4801", "4801 to make it C", "test 4801 again",
                "1635:4801 still needs charging", "4801 needs the 15 % round", "4801 not C yet"):
        assert R.check_asks(new, old, "x\n" + ask)[0].startswith("NEXT.md:2: ask"), ask
    for fine in ("1635:4801 graded C. 4802 needs a stop", "the scan needs the gateway awake and 1635:4801 above 27", "1601:4801 lacks a fall"):
        assert R.check_asks(new, old, fine) == [], fine
    assert R.check_asks(new, new, "4801 lacks a fall") == [], "only this push's grade changes"
    assert R.check_asks(new, {}, "4801 lacks a fall"), "a signal new in this push"


def test_the_pages_workflow_rules():
    good, pins = read(R.PAGES), {"tool/requirements.txt": "PyYAML==6.0  # x\n"}
    assert R.check_pages(good, pins) == []
    assert "not pinned to a commit" in R.check_pages(good + "\n      - uses: actions/checkout@v7\n", pins)[0]
    top = "permissions:\n  contents: read\n"
    build = "    permissions:\n      contents: read\n"
    assert top in good and build in good
    assert R.check_pages(good.replace(top, top.replace("read", "read  # x"), 1), pins) == []
    for bad in (good.replace("      pages: write\n", "      pages: write\n      contents: write\n"), good.replace("      id-token: write\n", ""), good.replace(top, "", 1), good.replace(top, top + "  id-token: write\n", 1), good.replace(build, "    permissions: write-all\n", 1),
                good.replace(build, build.replace("read", '"write"'), 1), good + "  extra:  # new\n    permissions:\n      contents: write\n"):
        assert len(R.check_pages(bad, pins)) == 1
    assert "not pinned with ==" in R.check_pages(good, {"r.txt": "pytest>=8\n"})[0]


# -- the parsers read the real files as PyYAML does --

def test_the_parsers_agree_with_yaml():
    want = {s["id"]: (str(s["module"]).split(","), s["did"], s["confidence"], "offset" in s or "len" in s) for s in yaml.safe_load(read(R.SIGNALS))}
    got = {k: (v["modules"], v["did"], v["grade"], v["bytes"] is not None) for k, v in R.signals(read(R.SIGNALS)).items()}
    assert got == want
    first_last = {s["id"]: (int(s.get("offset", 0)), int(s.get("offset", 0)) + int(s["len"]) - 1 if "len" in s else 9999)
                  for s in yaml.safe_load(read(R.SIGNALS)) if "offset" in s or "len" in s}
    assert {k: v["bytes"] for k, v in R.signals(read(R.SIGNALS)).items() if v["bytes"]} == first_last
    assert R.lengths("module,did,status,length_bytes,nrc\n1635,4801,ok,2,\n1635,4802,nrc,,31\n") == {("1635", "4801"): 2}
    assert len(R.lengths(read(R.DID_MAP))) > 4000
    assert R.labels(read(R.MODULES)) == {m["addr"]: m.get("label") or "" for m in yaml.safe_load(read(R.MODULES))}
    assert R.hazards(read(R.HAZARDS)) == {(h["module"], h["did"]): h["action"] for h in yaml.safe_load(read(R.HAZARDS))}


def test_an_entry_it_cannot_read_is_an_error():
    with pytest.raises(R.CannotRun):
        R.signals('- {id: x, module: "1635"}\n')


# -- the whole script, on a small repository --

@pytest.fixture
def repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    for path in R.NEEDED:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(read(path) if path.startswith((".github", "tool")) else "")
    (tmp_path / R.HAZARDS).write_text('- {module: "1301", did: "EE13", action: block}\n')
    (tmp_path / "catalogue/modules.yaml").write_text('- {addr: "1635", label: BECM, role: battery}\n')
    (tmp_path / "catalogue/signals.yaml").write_text(signal(grade="P"))
    (tmp_path / "DISCOVERIES.md").write_text("## 2026.12.27 - Before\n\n- x\n")
    for cmd in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"], ["add", "-A"],
                ["commit", "-qm", "a"], ["tag", "2026.12.27"], ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run(["git"] + cmd, cwd=tmp_path, check=True)
    return tmp_path


def run(repo, cwd=None):
    p = subprocess.run([sys.executable, "-B", os.path.join(REPO, "scripts", "rules-check.py")], cwd=cwd or repo, capture_output=True, text=True)
    return p.returncode, p.stdout


def test_a_grade_change_from_start_to_end(repo):
    assert run(repo) == (0, "")
    (repo / "catalogue/signals.yaml").write_text(signal())
    assert run(repo) == (0, ""), "the index is what counts"
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    rc, out = run(repo)
    assert rc == 1 and "a_signal (1635:4801) is C, P at the last release" in out
    (repo / "DISCOVERIES.md").write_text(log(CONFIRMED))
    (repo / "NEXT.md").write_text("4801 needs one more stop\n")
    subprocess.run(["git", "add", "DISCOVERIES.md"], cwd=repo, check=True)
    rc, out = run(repo)
    assert rc == 1 and "NEXT.md:1: ask" in out and out.count("FAIL") == 1
    (repo / "NEXT.md").unlink()
    assert run(repo) == (0, "")


def add(repo, *more):
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    for cmd in more:
        subprocess.run(["git"] + cmd, cwd=repo, check=True, capture_output=True)


def test_every_rule_is_wired_in(repo):
    (repo / "docs/a.md").write_text("not checked " + "yet, seen on " + "12-07\n`a_signal` (C)\n")
    (repo / "docs/findings.md").write_text("## Open questions\n\n- **A**: found\n")
    (repo / "catalogue/hazards.yaml").write_text('- {module: "1301", did: "EE14", action: block}\n')
    (repo / "catalogue/checks.yaml").write_text("- id: x\n  signal: lead:1635:4801\n")
    (repo / R.NETWORKS).write_text(NET % "1A01,1A12")
    (repo / "DISCOVERIES.md").write_text(log("**Leads**\n\n#### 1999 X (Y)\n- `1635:4802`: x\n"))
    (repo / ".github/workflows/pages.yml").write_text("on: push\n\njobs:\n  build:\n    x: 1\n")
    add(repo)
    rc, out = run(repo)
    assert rc == 1
    for rule in ("wording", "dates", "findings", "answered", "hazard", "network", "layout", "lead", "pages"):
        assert ": %s: " % rule in out, rule


def test_the_newest_merged_release_tag_is_the_base(repo):
    add(repo, ["tag", "test-tag"], ["tag", "2026.12.27.2"])
    (repo / "catalogue/signals.yaml").write_text(signal())
    (repo / "DISCOVERIES.md").write_text("## 2026.12.27.10 - C\n\n- x\n\n## 2026.12.27.2 - B\n\n## 2026.12.27 - A\n")
    add(repo, ["commit", "-qm", "c"], ["tag", "2026.12.27.10"], ["checkout", "-q", "-b", "side"], ["commit", "-q", "--allow-empty", "-m", "d"],
        ["tag", "2027.01.01"], ["checkout", "-q", "main"])
    assert run(repo) == (0, "")


def test_asks_are_counted_from_where_this_push_left_main(repo):
    (repo / "catalogue/signals.yaml").write_text(signal())
    (repo / "DISCOVERIES.md").write_text(log(CONFIRMED))
    add(repo, ["commit", "-qm", "graded"], ["checkout", "-q", "-b", "side"])
    (repo / "catalogue/signals.yaml").write_text(signal(grade="P"))
    add(repo, ["commit", "-qm", "back"], ["update-ref", "refs/remotes/origin/main", "HEAD"], ["checkout", "-q", "main"])
    (repo / "NEXT.md").write_text("4801 lacks a fall\n")
    assert run(repo) == (0, "")
    subprocess.run(["git", "update-ref", "-d", "refs/remotes/origin/main"], cwd=repo, check=True)
    rc, out = run(repo)
    assert rc == 0 and "NEXT.md was not checked" in out


def test_a_shallow_clone_cannot_run(repo, tmp_path_factory):
    add(repo, ["commit", "-q", "--allow-empty", "-m", "b"])
    clone = tmp_path_factory.mktemp("c") / "c"
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--no-tags", "file://%s" % repo, str(clone)], check=True)
    rc, out = run(repo, cwd=clone)
    assert rc == 2 and "shallow clone" in out


def test_next_md_of_the_main_checkout_is_read_from_a_worktree(repo, tmp_path_factory):
    tree = tmp_path_factory.mktemp("w") / "t"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "b", str(tree)], cwd=repo, check=True)
    (repo / "NEXT.md").write_text("4801 needs one more stop\n")
    (tree / "catalogue/signals.yaml").write_text(signal())
    (tree / "DISCOVERIES.md").write_text(log(CONFIRMED))
    subprocess.run(["git", "add", "-A"], cwd=tree, check=True)
    rc, out = run(repo, cwd=tree)
    assert rc == 1 and "NEXT.md:1: ask" in out


def test_no_tag_is_said_and_a_missing_file_is_an_error(repo):
    subprocess.run(["git", "tag", "-d", "2026.12.27"], cwd=repo, check=True, capture_output=True)
    rc, out = run(repo)
    assert rc == 0 and "no release tag" in out
    subprocess.run(["git", "rm", "-q", "--cached", "catalogue/checks.yaml"], cwd=repo, check=True)
    rc, out = run(repo)
    assert rc == 2 and "catalogue/checks.yaml" in out


# -- networks --

NET = '- {code: U0037, dtc: "C03788", name: "Bus B", modules: "%s"}\n'
SAID = "- Body: U0037 (`1A01` and `1A12`)\n"


def test_a_network_change_is_said_with_its_modules():
    old, new = R.networks(NET % "1A01"), R.networks(NET % "1A01,1A12")
    assert R.check_networks(new, old, opened("**Leads**\n\n- Networks\n  - U0037 (`1A01`, `1A12`): a door.\n"), SAID) == []
    for body in (CONFIRMED, "**Leads**\n\n- Networks\n  - U0037: a door.\n"):                                # the code alone is not enough
        assert "U0037 is 1A01,1A12 in networks.yaml, 1A01 at" in R.check_networks(new, old, opened(body), SAID)[0]
    assert "U0037 is gone" in R.check_networks({}, old, opened(CONFIRMED), "")[0]
    assert R.check_networks({}, old, opened("**Leads**\n\n- U0037 is no longer listed\n"), "") == []
    assert R.check_networks(new, new, opened(CONFIRMED), SAID) == R.check_networks(new, None, opened(CONFIRMED), SAID) == []


@pytest.mark.parametrize("mods", ["1A01", "1A01,1A12,1A13", None])
def test_an_out_of_date_network_fails_in_both_files(mods):
    """A module gone, a module more, and the whole network gone, though the entry already names the code."""
    new = R.networks(NET % mods) if mods else {}
    got = R.check_networks(new, {}, opened("**Leads**\n\n- U0037 (`1A01`, `1A12`)\n"), SAID)
    assert [p.split(":")[0] for p in got] == [R.LOG, R.FINDINGS] and all("it gives U0037 as 1A01,1A12" in p for p in got)


def test_findings_name_shared_networks_and_the_groups():
    new = R.networks(NET % "1A01,1A12")
    assert "does not give U0037" in R.check_networks(new, new, [], "- `1A01`, `1A12` (U0037)\n")[0]
    assert R.check_networks(R.networks(NET % "1A01"), R.networks(NET % "1A01"), [], "") == []      # one module alone is only in the catalogue
    a, b = R.networks('no_network: "1650"\nno_list: "1A27,1B61"\n'), R.networks('no_network: "1650,1A27"\nno_list: "1B61"\n')
    wrote = "- No network (`1650`)\n- No list (`1A27`, `1B61`)\n"
    assert R.check_networks(a, a, opened(CONFIRMED), wrote) == []
    assert len(R.check_networks(b, a, opened(CONFIRMED), wrote)) == 4                                # a seat gave its first list: both files, both groups


def test_the_networks_parser_reads_the_file_as_yaml_does():
    doc = yaml.safe_load(read(R.NETWORKS))
    assert R.networks(read(R.NETWORKS)) == {**{n["code"]: n["modules"] for n in doc["networks"]}, "No network": doc["no_network"], "No list": doc["no_list"]}


def test_networks_are_compared_with_a_release_from_before_the_file_and_without_a_tag(repo):
    (repo / R.NETWORKS).unlink()
    add(repo, ["commit", "-qm", "no file"], ["tag", "-f", "2026.12.27"])
    (repo / R.NETWORKS).write_text(NET % "1A01,1A12")
    add(repo)
    rc, out = run(repo)
    assert rc == 1 and "U0037 is 1A01,1A12 in networks.yaml, not there at the last release" in out and "does not give U0037" in out
    subprocess.run(["git", "tag", "-d", "2026.12.27"], cwd=repo, check=True, capture_output=True)
    rc, out = run(repo)
    assert rc == 1 and "does not give U0037" in out and "at the last release" not in out
