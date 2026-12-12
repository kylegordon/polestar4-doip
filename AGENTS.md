# Polestar 4 DoIP: working notes for coding agents (AGENTS.md; CLAUDE.md imports this file)

Read `README.md` (tool, hazards, commands), `docs/did.md` (DID backlog) and `CHANGELOG.md` first.

- Only `./p4` talks to the car. No raw sockets, no ad hoc scripts against the gateway. The read-only guard
  (`ALLOWED_SIDS` in `tool/p4doip/client.py`, hazards in `catalogue/hazards.yaml`) runs from the working
  tree, so treat any edit under `tool/` or `catalogue/hazards.yaml` as a change to what reaches the car.
- Hazards: never read `1301:EE13` or `1301:EE14` (blocked); `1601:D928`-`D92C` are caution (needs `--allow-caution` or
  `--paced`). Add new hazards to `catalogue/hazards.yaml` with the evidence, not to code.
- The gateway takes one tester. Car-facing commands share the `p4-live` container name; `docker stop p4-live`
  frees it (and ends any running watch).
- Split of work: the main session runs `./p4`, decodes signals, sets C/P confidence and edits `catalogue/`,
  `docs/`, `DISCOVERIES.md` and `CHANGELOG.md`. The `p4-analyst` subagent (Haiku, `.claude/agents/`) does
  offline work only: web research on `./p4 strings` output, summaries of `./p4 correlate`, module note
  drafts. Check its claims against the raw `runs/` records before anything lands in `catalogue/`.
- Evidence: `runs/` is the source of truth; `docs/did-map.csv` and `docs/coverage.csv` are generated with `./p4 didmap`. Do not
  hand-edit either. A C signal needs the same change twice, both directions, with the action in
  `local/session-log.md`; one pass is P. Names from third-party tools, catalogues or other modules are
  leads only: test them on this car before any name is published, and catalogue the test result (C or
  P) with its own evidence, named in our own words for only what the test showed, never the borrowed label.
  Other owners' cars: a signal counts as confirmed on another car only when the same test is repeated there (matching
  bytes are not enough); differences between cars on the same software release are variant notes, not software
  changes. Car software over time is in `catalogue/software.yaml`; contributed scans keep no DID values (`--no-data`).
  Manufacturer documentation (Volvo/Polestar technical bulletins, including the copies NHTSA publishes, manuals, certification pages) is not a borrowed
  name: it may be quoted with a link to say what a module label or part is, worded as "per <source>" (owner 2026-11-22).
  Untested borrowed names stay in `local/`: never in any tracked file (e.g. `catalogue/`, findings leads,
  `docs/did-leads.md`, `DISCOVERIES.md`), commit message, PR or issue, not even as Unconfirmed.
- DISCOVERIES.md is the project's purpose: any commit that adds or changes what we know about the car
  (catalogue signals or confidence, hazards, findings, corrections) adds or updates the matching
  DISCOVERIES.md entry in the same commit. One entry per session or release; update today's entry
  rather than starting a second one.
- Before every push: `scripts/prepublish-check.sh` (run it after `git add`: it checks the index and
  history, not the working tree), the tests (`./p4 test`, or `pytest tool/tests` on a
  host) and, after code changes, `ruff check tool/p4doip web scripts`, `mypy tool/p4doip`,
  `shellcheck p4 scripts/*.sh web/start.sh`. CI runs all of them plus the image build.
- Never commit `local/`, `runs/`, `captures/`, `external/` or `NEXT.md`, the VIN, or the name of any
  third-party diagnostic tool.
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
  - the build fails if any rendered string would be changed by `privacy.mask`, or matches the shared
    pattern file used by `scripts/prepublish-check.sh`;
  - plain English for owners: Confirmed / Provisional / Unconfirmed labels, hazards with recovery steps,
    an honest scan guide (Linux, Docker, terminal) with stop-if lines;
  - the owner reads the rendered site before the first deploy and before any new data type is published
    (demo data needs a strict per-DID schema: fixed length, numeric range, bounded window, relative time);
  - the Pages workflow: build job `contents: read` (tests, prepublish, build, output scan, upload), deploy
    job alone has `pages: write`; every action SHA-pinned; Python deps pinned.
  - every release updates the public site: after the push, confirm the Pages run for that commit succeeded
    and the live site (signals, findings, modules pages) shows the release's new and changed entries before
    calling the release done.
- Hands-on car sessions: before proposing a test, check `local/session-log.md` and `runs/*/snap-*` and say
  when it last ran and what it found; a test that found nothing is a retest, not new. One simple step at a
  time; if the car cuts a test short (auto-P, sleep), offer to redo it at once. When a candidate is one or
  two passes from C, go straight into the extra passes. Never suggest ending the session.
- New runs (a drive, a parked test, a pull from the in-car laptop): without being asked, (1) run
  `./p4 crosscheck --date <day> --write` (it evaluates the checks queued in `catalogue/checks.yaml`, the home of
  pairwise open questions, and writes `runs/<day>/crosscheck.md`); (2) compare every DID they touch with all earlier
  `runs/` that read it (the report's per-DID section; go further by hand where it stops); (3) re-check
  every P signal and lead those DIDs bear on, plus any C signal the new data contradicts; (4) decide and apply the
  catalogue changes yourself (new P entries, upgrades, downgrades, corrections) under the Evidence rules, then tell
  the owner what changed with counts and logs. Do not ask the owner to make grading calls; ask only for actions at
  the car or a C test that needs the owner. Then (5) prime the in-car laptop for the next drive (suites in
  its `local/unattended/run.sh` for the open checks and leads; diff both copies first, sync code with runs/ and local/
  excluded, restart `p4-run`), and (6) tell the owner, after each run or at the end of the day, the findings,
  what to do on the next drive, what the in-car laptop will scan and watch next (and why), and whether the unreleased changes are worth a release now (with the reason). Queue a new pairwise question in `catalogue/checks.yaml`
  (our own wording, no confidence field) rather than in notes; keep extra scripts in `local/analysis/<run>/`.
- Open questions before grading or release: before writing "not tested", "unknown" or "whether ... is not known" into
  `catalogue/`, `docs/` or `DISCOVERIES.md`, and again before `scripts/release.sh`, check whether DIDs already in `runs/` (or
  the owner's Home Assistant history) can answer it, and run that analysis first. Only questions that need the car stay open.
- Waking the car: if the gateway does not answer and a read is needed, turn remote climate on from Home Assistant, turn it
  off once the gateway answers, and mark both. Do not ask the owner to open a door, unlock or press the key.
- Scan before testing: before a hands-on test for a feature, check that every candidate module has had its
  full 0000-FFFF scan (`docs/coverage.csv`) and look the feature up in the name catalogues under `local/`
  (if present; leads only, see Evidence). If a module's full scan is missing, scan it first (gated modules in Park only). The 2026-11-20 airbag module
  scan found new DIDs in 5000-5FFF that the default ranges missed (not yet tested against belts); three belt tests
  had watched only the default ranges.
