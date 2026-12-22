# Polestar 4 DoIP: working notes for coding agents (AGENTS.md; CLAUDE.md imports this file)

Read `README.md` (tool, hazards, commands), `docs/did.md` (DID backlog) and `CHANGELOG.md` first.

- Only `./p4` talks to the car. No raw sockets, no ad hoc scripts against the gateway. After any edit under `tool/` or `catalogue/hazards.yaml`, the full
  suite (`./p4 test`) passes before the next car-facing `./p4` command and before code is synced to the in-car laptop. The read-only guard
  (`ALLOWED_SIDS` in `tool/p4doip/client.py`, hazards in `catalogue/hazards.yaml`) runs from the working
  tree, so treat any edit under `tool/` or `catalogue/hazards.yaml` as a change to what reaches the car.
- Hazards: never read `1301:EE13` or `1301:EE14` (blocked); `1251` (head-up display) `D110`, `D904`, `D905`, `D992`, `D993`, `D995`-`D998` are caution (needs `--allow-caution` or
  `--paced`). Add new hazards to `catalogue/hazards.yaml` with the evidence, not to code.
- The gateway takes one tester. Car-facing commands share the `p4-live` container name; `docker stop p4-live`
  frees it (and ends any running watch).
- Split of work: the main session runs `./p4`, decodes signals, sets C/P confidence and edits `catalogue/`,
  `docs/`, `DISCOVERIES.md` and `CHANGELOG.md`. The `p4-analyst` subagent (Haiku, `.claude/agents/`) does
  offline work only: web research on `./p4 strings` output, summaries of `./p4 correlate`, module note
  drafts. Check its claims against the raw `runs/` records before anything lands in `catalogue/`.
- Evidence: `runs/` is the source of truth; `docs/did-map.csv` and `docs/coverage.csv` are generated with `./p4 didmap`. Do not
  hand-edit either. A C signal needs the same change twice, both directions, with the action in
  `local/session-log.md`; one pass is P. The change need not come from the owner's hands: a marked remote step
  (wallbox, climate load) counts. An independent outside measure also counts (owner 2026-12-22): the car's screen, the app, the wallbox
  meter or a gauge, compared at two or more separate rises and two or more separate falls (a counter: it moves when it should and holds
  when it should not). Agreement with another DID in the logs alone stays P. Names from third-party tools, catalogues or other modules are
  leads only: test them on this car before any name is published, and catalogue the test result (C or
  P) with its own evidence, named in our own words for only what the test showed, never the borrowed label.
  Other owners' cars: a grade from one car stands for the shared catalogue; matching bytes on another car are not a test,
  and a signal already C from any car's marked tests needs no repeat here (owner 2026-12-21). Differences between cars on the same software release are variant notes, not software
  changes. Car software over time is in `catalogue/software.yaml`; contributed scans keep no DID values (`--no-data`).
  Manufacturer documentation (Volvo/Polestar technical bulletins, including the copies NHTSA publishes, wiring schematics, manuals, certification pages)
  is not a borrowed name: it may be quoted or cited with a link in any tracked file, worded as "per <source>" (owner 2026-11-22, widened 2026-12-21).
  A document for another model (e.g. Polestar 2, XC40) says so in the citation. Third-party pages that only host or repeat it are not the source: cite the manufacturer document. The SAE J2012 standard's generic fault code descriptions count the same way: cite them "per SAE J2012" in `catalogue/dtc.yaml` (owner 2026-12-21).
  Untested borrowed names stay in `local/`: never in any tracked file (e.g. `catalogue/`, findings leads,
  `docs/did-leads.md`, `DISCOVERIES.md`), commit message, PR or issue, not even as Unconfirmed.
  The catalogue is shared by every car (owner 2026-12-21): another owner's marked tests on their own car (e.g. issue #2) are not
  borrowed names. Grade them under the same C/P rules, credit and label them as from their car, and note what this car's runs/ show.
  Credit submitters by their GitHub name with a link to their profile and to the issue (e.g. `[Voytech00](https://github.com/Voytech00)`)
  in DISCOVERIES.md and release notes (owner 2026-12-21).
- A grade change touches every record of the signal (owner 2026-12-21): when a lead enters the catalogue or a signal's grade
  changes, move or reword it in the same commit everywhere it is written: its `docs/findings.md` bullet leaves the module's
  `**Leads**` list for a `**Signals (<date>)**` line (the site marks every Leads item Unconfirmed and lists it on Help
  wanted), the DISCOVERIES.md entry moves section, and test asks in NEXT.md drop it if no test is needed any more. Grep
  the DID across `docs/`, `DISCOVERIES.md`, `catalogue/` and `NEXT.md` before committing.
  The site build fails when a Leads bullet's subject (after any `**Leads**:` label, before the first `: ` outside brackets in
  its first sentence) opens with a catalogued signal id, alone or first in brackets, as in `` `E3B7` (`some_id`, C): ``; a
  bullet with no such colon, a later mention, or naming only the DID is not caught, so keep that form.
- DISCOVERIES.md is the project's purpose: any commit that adds or changes what we know about the car
  (catalogue signals or confidence, hazards, findings, corrections) adds or updates the matching
  DISCOVERIES.md entry in the same commit. One entry per session or release; update today's entry
  rather than starting a second one.
- DISCOVERIES.md layout (also the release notes): one bullet per signal, opening with `` `MODULE:DID` `` and its plain
  name, the evidence as plain sub-bullets, grouped under Now Confirmed / New Confirmed / New Provisional / Stronger,
  still Provisional / Corrections / Leads / Not found, and within each section under a `#### <address> <name> (<label>)`
  heading per module (names and labels from `catalogue/modules.yaml`; modules in address order, signals in DID order;
  one combined heading with a short group name and all the labels when a signal spans several modules, e.g. the
  four doors). When the signal covers only part of the DID's reply (the DID carries other signals or undecoded bytes),
  the bullet names its bytes after the code, counted from 0 (`` `1656:EE13` byte 0: charge pilot duty cycle ``), and ends
  with a `Rest of the reply:` sub-bullet giving the other bytes' signals with their grades at that release, or "not
  decoded" (a bullet covering several DIDs writes `Rest of <code>:` for each); leave it out when the bullet already
  covers every byte. No signal codes inside paragraphs; sub-bullets name other signals in words. Every confirmed or changed signal in the release gets its own bullet.
- Releases: one release covers every unreleased entry; merge them into one `## <version>` entry before
  `scripts/release.sh` rather than publishing two. If the notes change after the tag (a fix or an answered caveat),
  move the tag to the new HEAD and edit the release so the tagged code matches its notes. Before releasing, apply the
  Open questions rule below to the new entry and to any older caveat met along the way: answer it from the data in the
  same pass; never ship or report it as "not checked yet".
- Reference sweep before publishing (owner 2026-12-20): every push to `main` republishes the public site, so before any
  release and before any push that adds a signal or changes one's grade or meaning, take each such signal (new or
  changed C, and new P) as a reference and sweep all of `runs/` for what it explains: other DIDs that change with it
  (co-change against base rate, ±2 s or the same pass), numeric DIDs whose level follows it (rank correlation, watches
  and snapshots), DIDs whose values split by its states (`./p4 timein`), and what the reference itself did across
  earlier drives, charges and days. Check each hit against the raw lines and the catalogue, grade it under the Evidence
  rules (a log correlation is a lead, or P with repeated clean steps against a C reference; never C without marked
  actions), and put what it finds into the same push or release. Keep the scripts and output in
  `local/analysis/sweep-<day>/`, run as part of the one analysis script (New runs). Skip it only for pushes that change no signal (code, wording, tests).
- Before every push: `scripts/prepublish-check.sh` (run it after `git add` and the commit: it checks the index and
  history, not the working tree), the tests (`./p4 test`, or `pytest tool/tests` on a
  host) and, after code changes, `ruff check tool/p4doip web scripts`, `mypy tool/p4doip`,
  `shellcheck p4 scripts/*.sh web/start.sh`. CI runs all of them plus the image build.
  Run this list once per push, last: after the final review fixes, `git add -A` and the commit, just
  before `git push`. Any change to tracked files, the index or HEAD after this run means running it again, and a failure in it
  reopens review for the fix hunks. CI runs after the push, when the commit is already public, so it is
  no substitute. During fix rounds run only the affected test modules, as one `-k` expression
  (`./p4 test -k "test_privacy or test_client"`); an edit under `tool/` or `catalogue/hazards.yaml`
  always includes `test_client` and `test_hazards`. These subsets never replace the full run. Review subagents read the diff rather
  than running the suite (2026-12-19: these runs were about 35% of the agent's time on commits).
- Never commit `local/`, `runs/`, `captures/`, `external/` or `NEXT.md`, the VIN, or the name of any
  third-party diagnostic tool.
- Saved readings: `privacy.stored_value` writes zeros for `MASKED_DIDS` and, in `ED20`, `EDA0` and `F13F`
  (`privacy.EMBEDDED_ID_DIDS`), replaces only the identifier bytes (the `F18C` copy, each `F13F` entry) with a keyed
  stand-in that keeps "same or different" (README, What's here). The key is `local/privacy-key`: never print, copy into a
  tracked file, export or publish it. Each install makes its own, so stand-ins from the in-car laptop match this
  machine's only if the key file was copied there. `runs/` from before 2026-12-18 hold the real values in those
  DIDs: treat them like the VIN (compare in scripts, never print). `./p4 export` writes zeros for those bytes.
- Review loops (owner 2026-12-19, after PR #13 took four Copilot review rounds): after the first local review round, fix only
  findings that show a privacy leak, data loss, a lost or wrong result, or a gap in the read-only guard or hazards; any of
  these is fixed whenever found, even after the caps below. Anything else (an edge case no real watch, scan, copy, export or
  site build would produce, or a change that alters no output) goes on a follow-up list for the owner, not into the change.
  The Before every push checks are never deferred. At most two Copilot reviews of a PR on GitHub, and one adversarial
  concrete-input agent per PR (not per push). Any commit or PR gets at most three local review rounds: the first
  full round, one round scoped to the fix hunks, and the final full round before the push. For this repo these caps replace any per-push rule in other instructions.
  A fix made after the caps still gets a review scoped to its hunks and the Before every push checks; out-of-scope
  findings are then reported, not fixed.
- Token budget (owner 2026-12-20: sessions of 400-1,100 turns cost 70-250M input tokens; tool output was small):
  - One session per job: a live car session, one analysis day, a code change or a release. Start a fresh session
    between jobs rather than carrying a car session's context into catalogue or release work.
  - Commits that change no code (only `catalogue/` other than `hazards.yaml`, `docs/`, `DISCOVERIES.md`,
    `CHANGELOG.md`, `README.md`) skip the review subagents, the concrete-input agent and Copilot; the Before every
    push checks still run. Code changes and any edit to `catalogue/hazards.yaml` keep the full review.
  - Tests: the full `./p4 test` runs once before a car-facing command, a laptop sync or a push, not after each edit.
  - Batch shell work: combine searches and reads into one call rather than many single `grep`/`sed` calls.
- Commit straight to `main`, one coherent change at a time; stage the whole tree (`git add -A`) so a docs
  migration cannot leave replacements untracked.
- Two sites. `web/` is the PRIVATE status site (raw `runs/`/`local/` data, GPS, VIN-bearing records): trusted
  local network only, never published or port-forwarded. The PUBLIC GitHub Pages site (builder under
  `tool/p4doip/site/`, design in `docs/site-design.md`) is anonymised:
  - it reads only git-tracked files, through one gated reader; never `runs/`, `local/`, `captures/`,
    `external/` or `NEXT.md`, and no live data;
  - never publish GPS (`1011:FD50` or anything position-like), VIN or serials (`MASKED_DIDS` or embedded
    in other DIDs, plain, UTF-16 or hex-wrapped), ICCID/IMEI, TPMS sensor IDs (`1A01:281F`), home or
    destination, number plates, names, or exact session dates (month and year only on the site);
  - write every date in tracked text in full (`2026-11-23, 2026-12-07 and 2026-12-08`, never `2026-11-23, 12-07 and 12-08`,
    `2026-11-12/13` or "the 11-20 log"): the builder reduces only full dates. The build fails on a short form straight after a full date, but a short date standing alone is not detected;
  - the build fails if any rendered string would be changed by `privacy.mask`, or matches the shared
    pattern file used by `scripts/prepublish-check.sh`;
  - plain English for owners: Confirmed / Provisional / Unconfirmed labels, hazards with recovery steps,
    an honest scan guide (Linux, Docker, terminal) with stop-if lines;
  - the owner reads the rendered site before the first deploy and before any new data type is published
    (demo data needs a strict per-DID schema: fixed length, numeric range, bounded window, relative time);
  - the Pages workflow: build job `contents: read` (tests, prepublish, build, output scan, upload), deploy
    job alone has `pages: write`; every action SHA-pinned; Python deps pinned.
  - every release updates the public site: after the push, confirm the Pages run for that commit succeeded
    and the live site (signals, findings, modules and Help wanted pages) shows the release's new and changed entries, and
    that no catalogued signal is still listed as a lead on findings or Help wanted, before calling the release done.
- Hands-on car sessions: before proposing a test, check `local/session-log.md` and `runs/*/snap-*` and say
  when it last ran and what it found; a test that found nothing is a retest, not new. Before any ask for a test at the car
  (in a report, `NEXT.md` or the owner's notes), grep `local/session-log.md` for that part and recount the candidate inside
  every marked window in `runs/`; a "needs a test" note from an earlier session is a lead to check, not a reason to ask
  (owner 2026-12-21: four vent counters already had two clean marked rounds in the 2026-12-20 log, hidden by whole-log counts at 7 s reads). One simple step at a
  time; if the car cuts a test short (auto-P, sleep), offer to redo it at once. When a candidate is one or
  two passes from C, go straight into the extra passes. Never suggest ending the session.
  After every marked step, count each candidate DID's marked changes in each direction. A step where the DID was already
  at the target is not a change. Before the owner finishes or pauses, ask for the exact step that any candidate still
  lacks (2026-12-20: `1A11:D961` was already left at the round 2 "all left" mark, so it stayed P and needed another trip to the car).
- New runs (a drive, a parked test, a pull from the in-car laptop): without being asked, (1) run
  `./p4 crosscheck --date <day> --write` (it evaluates the checks queued in `catalogue/checks.yaml`, the home of
  pairwise open questions, and writes `runs/<day>/crosscheck.md`); (2) compare every DID they touch with all earlier
  `runs/` that read it (the report's per-DID section; go further by hand where it stops: `./p4 timein` gives the seconds a value
  was current in each state of other DIDs and `./p4 stepsize` a DID's value resolution, both from the change-only logs); (3) re-check
  every P signal and lead those DIDs bear on, plus any C signal the new data contradicts; (4) decide and apply the
  catalogue changes yourself (new P entries, upgrades, downgrades, corrections) under the Evidence rules, then tell
  the owner what changed with counts and logs. Do not ask the owner to make grading calls; ask only for actions at
  the car or a C test that needs the owner. Then (5) prime the in-car laptop for the next drive (suites in
  its `local/unattended/run.sh` for the open checks and leads; diff both copies first, sync code with runs/ and local/
  excluded, restart `p4-run`), and (6) tell the owner, after each run or at the end of the day, the findings,
  what to do on the next drive, what the in-car laptop will scan and watch next (and why), and whether the unreleased changes are worth a release now (with the reason). Queue a new pairwise question in `catalogue/checks.yaml`
  (our own wording, no confidence field; never a minimum number of days: evidence is steps and paired reads, not time passing, owner 2026-12-21) rather than in notes; keep extra scripts in `local/analysis/<run>/`.
  To save tokens (owner 2026-12-20), steps (1)-(3) and the reference sweep run as one script that writes a short
  report of hits: reuse and extend the latest `local/analysis/` script rather than writing a new one each time, read
  the report once, and open raw `runs/` lines only for the hits being graded.
- Open questions before grading or release: before writing "not tested", "unknown" or "whether ... is not known" into
  `catalogue/`, `docs/` or `DISCOVERIES.md`, and again before `scripts/release.sh`, check whether DIDs already in `runs/` (or
  the owner's Home Assistant history) can answer it, and run that analysis first. Only questions that need the car stay open.
- Waking the car: if the gateway does not answer and a read is needed, wake it from Home Assistant (owner 2026-12-22).
  Try in order, checking the gateway after each and going on only if it does not answer: (1) flash the lights; (2) unlock,
  then lock again, always finishing locked and checking that the state reads locked (tell the owner at once if not);
  (3) remote climate on, then off once the gateway answers. Mark each step, and tell the owner which methods worked or
  failed. Do not ask the owner to open a door, unlock or press the key.
- Load tests: to put a known load on the car (for example while charging), the agent may use Home Assistant's car
  controls without asking: remote climate on, climate target temperature to its maximum, and the seat and
  steering-wheel heaters to their highest level. Mark each change with `./p4 mark` (or in the session log), change one
  thing at a time when the step itself is the evidence, and restore every setting afterwards.
- Owner's time: hands-on tests are one stimulus per test (confirmation comes from later drive data); tests the agent
  can run remotely (wallbox stop/start or current steps from Home Assistant, parked reads) get both passes, the second
  in reverse order, in the same session, then settings restored and one report. Do not count on marks from the owner
  while driving: put readable mode and setting DIDs in the drive watches so changes are dated by the data.
- Sampling: state the sampling rate any test needs. The gateway gives about 24 reads/s shared over the watch list
  (per-DID rate = 24 / N); plan a wide pass, then a narrow watch of 10 DIDs or fewer.
- Priming the in-car laptop: after any edit to `local/unattended/run.sh`, trace which suite it will choose in each state
  (parked, charging, each speed band and place in the suite-choice code) and confirm every new suite appears where it is
  meant to run, before telling the owner it is ready: list drive suites in its `DRIVE_REQUIRED`, run `PLAN=1 bash
  local/unattended/run.sh` on the laptop (it prints the suites chosen at 40 and 90 km/h and fails if a required one is
  missing; the script also refuses to start then) and quote that line to the owner. A syntax check is not enough (2026-12-12: a drive probe was added only to
  the parked rotation and never ran on the drive).
- Before every unattended drive, pick the scan and watch candidates yourself: open checks and leads, P signals one
  or two passes from C, and every open module-identity guess (poll the candidate's known DIDs next to the module it
  should match). `./p4 similar --identity` lists what the scans already say about such a pair (DID overlap, shared
  rare DIDs, part numbers, a same-day serial verdict in words); it is one source, not a test. Keep the car awake during any scan (watch for "waiting for the gateway", wake as below).
- New DIDs: research them when the scan reports them (past readings, neighbours, the same DID on other modules,
  the session log), not in a later batch. Sweep readable strings across all modules after each scan batch and
  research the non-identifier ones. Never put serials or VIN-like values into web searches.
- Searches in many languages (owner 2026-12-14: Polestar has left the US market, so English sources may dry up): every web
  search for a module, part, string or signal is also run in Swedish, Chinese (Simplified and Traditional), German, Norwegian, Dutch and Korean, plus the
  language of any market a first-round result points to. Translate descriptive words only (part codes stay as given); the
  serial and VIN rule above applies to every translated query, and foreign-language results are leads like any other (Evidence).
- Reporting: state C signals and confirmed modules as fact; hedge only P items and leads. Before saying what the
  project has or has not found, search by meaning across `catalogue/`, `docs/findings.md`, `DISCOVERIES.md`, `NEXT.md`
  and `local/analysis/`. Keep to the data; no wording or labelling suggestions unless asked.
- Scan before testing: before a hands-on test for a feature, check that every candidate module has had its
  full 0000-FFFF scan (`docs/coverage.csv`) and look the feature up in the name catalogues under `local/`
  (if present; leads only, see Evidence). If a module's full scan is missing, scan it first (gated modules in Park only). The 2026-11-20 airbag module
  scan found new DIDs in 5000-5FFF that the default ranges missed (not yet tested against belts); three belt tests
  had watched only the default ranges.
