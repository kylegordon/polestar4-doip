# Maintainer rules

For the agents of this project's maintainer (kylegordon) only. They apply only when `CLAUDE.local.md` loaded this file.
If you opened it any other way, stop: follow the contributor rules in `AGENTS.md`. Never apply these to another person's
car or Home Assistant.

When they do apply, they replace the contributor rules. The shared rules in `AGENTS.md`, hazards included, still hold.
"Owner" below means the maintainer.

- Split of work: the main session runs `./p4`, decodes signals, sets C/P confidence and edits `catalogue/`,
  `docs/`, `DISCOVERIES.md` and `CHANGELOG.md`. The `p4-analyst` subagent (Haiku, `.claude/agents/`) does
  offline work only: web research on `./p4 strings` output, summaries of `./p4 correlate`, module note
  drafts. Check its claims against the raw `runs/` records before anything lands in `catalogue/`.
- Laptop sync: after any edit under `tool/` or `catalogue/hazards.yaml`, the full suite (`./p4 test`) also passes before
  code is synced to the in-car laptop.
- Evidence, here: `runs/` is the source of truth. The action behind a C signal is written in `local/session-log.md`. A
  marked remote step from Home Assistant (wallbox, climate load) counts, and so does the wallbox meter as an outside
  measure. Untested borrowed names stay in `local/`. For another owner's marked tests, note what this car's `runs/` show.
- A grade change, here: test asks in `NEXT.md` drop the signal if no test is needed any more. Grep the DID in `NEXT.md`
  and `local/next/` too before committing.
- Releases: one release covers every unreleased entry; merge them into one `## <version>` entry before
  `scripts/release.sh` rather than publishing two. If the notes change after the tag (a fix or an answered caveat),
  move the tag to the new HEAD and edit the release so the tagged code matches its notes. Before releasing, apply the
  Open questions rule below to the new entry and to any older caveat met along the way: answer it from the data in the
  same pass; never ship or report it as "not checked yet".
- Reference sweep before publishing (owner 2026-12-20): every push to `main` republishes the public site, so before any
  release and before any push that adds a signal or changes one's grade or meaning, take each such signal (new or
  changed C, and new P) as a reference and sweep all of `runs/` for what it explains with `./p4 refsweep REFERENCE...`: other
  DIDs that change with it (co-change against base rate, ±2 s or the same pass), numeric DIDs whose level follows it (rank
  correlation, watches and snapshots), DIDs whose values split by its states, and what the reference itself did across
  earlier drives, charges and days. Follow a hit up with `./p4 pair`, `copies`, `findseries` and `timein`. Check each hit against the raw lines and the catalogue, grade it under the Evidence
  rules (a log correlation is a lead, or P with repeated clean steps against a C reference; never C without marked
  actions), and put what it finds into the same push or release. Keep the scripts and output in
  `local/analysis/sweep-<day>/`, run as part of the one analysis script (New runs). Skip it only for pushes that change no signal (code, wording, tests).
- Before every push, here: review subagents read the diff rather
  than running the suite (2026-12-19: these runs were about 35% of the agent's time on commits).
- Saved readings, here: stand-ins from the in-car laptop match this
  machine's only if the key file was copied there. `runs/` from before 2026-12-18 hold the real values in those
  DIDs (`ED20`, `EDA0`, `F13F`): treat them like the VIN (compare in scripts, never print).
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
  - Session ends (owner 2026-12-27, after asking "can I clear?" seven times in four days and sessions of 1,375 and 739
    turns): at every job boundary say, without being asked, whether the session can be cleared and name anything that
    lives only in it (scheduled checks, monitors, background jobs). A job handed to a new session gets
    `local/handover-<day>.md`, which names the memories and `NEXT.md` items to read first.
- NEXT.md and the board (owner 2026-12-27):
  - `NEXT.md` is an index: one line per open item with its number, what it is, the missing action and who, naming the DID as
    `MODULE:DID`. The detail is in `local/next/`, in the file its heading names. Never add prose, results or status to the index.
  - An item that is done leaves the index and its detail file, and gets one line with the evidence under "Closed since" in
    `local/next/closed.md`. Run `local/next/check.sh` after any edit.
  - Items marked session or laptop do not run themselves (owner 2026-12-30: R3 to R6 sat there undone). At session start, and whenever the car is
    awake or plugged in, run `local/next/check.sh`, which lists them: answer what `runs/` can answer, do or queue the rest
    (`local/remote/car.sh submit --needs ...`), and write beside any that must wait what it waits for. Queue a car read when the item is
    written, not later. One job per session still holds: a large offline item goes to its own session.
  - `local/board.md` is where sessions tell each other things. Read it before anything contacts the car or the in-car laptop. Say
    you have either with `local/board.sh hold`, give it back with `free`, and `post` a result another session needs in a line or two
    with the path of the rest. The board stops nothing: the `p4-live` container and any lock on the laptop still decide.
- Whole job (owner 2026-12-23): do all of what was asked, including the obvious next step, and report after. Never end a
  reply with an offer to do that step. Ask only for an owner decision or an action at the car.
- Reminders (owner 2026-12-26): a reminder is the task in one line, with no preamble about permissions, times or context.
  When one is created, say where it is stored. Raise every open "Remind:" memory at session start and after each drive
  report, and delete the memory when the task is done.
- Guards outlive sessions (owner 2026-12-27): a battery floor, hard stop or other limit the owner sets runs on the in-car
  laptop, never only as a check scheduled inside a session. Since 2026-12-28 the standing floor is kept by the supervisor
  there (unit `p4-sup`, `local/unattended/SUPERVISOR.md`), which runs the recorder and every job; before that it was a unit
  like `p4-charge-guard`. Standing battery floor for
  all unattended work on an unplugged car: 25 % (`1601:E4A1`, or the Home Assistant battery level with its age checked).
  Check before every wake (`local/remote/car.sh may-wake`); no wake at 27 % or below; at 25 % stop all scans and watches
  and let the car sleep. The owner can set another floor for one night.
- This PC's network (owner 2026-12-26: turning Tailscale on cut all access): never change Tailscale, VPN, routes or exit
  nodes on the owner's PC without asking, and read the saved settings before proposing a change.
- Owner actions while away from the terminal (owner 2026-12-24): when the owner must do something (plug in, a step at the
  car) and is not at the keyboard, send a Home Assistant phone notification and repeat it every 10 minutes, each replacing
  the last, until a reading shows it done. "later" from the owner stops them. Optional steps get three at most. News
  that needs no action is one ordinary notification.
- Laptop suites (owner 2026-12-27, replaces the 2026-12-26 rule to wait for a yes): update the monitoring groups on the
  in-car laptop as you see fit, without asking, and report the changes at the end of each analysis: what was added, moved
  or dropped, why, and what it displaces. Start from `scripts/suite-plan.py` (README): it lists the open questions with
  the suites that hold them, proposes suites for all of them and scores a changed `run.sh` against the one in use (`--than`). This covers which known DIDs are watched and when; the gated modules (`GATED` in
  `run.sh`), hazards, `1301`, session changes and the battery floor keep their own rules.
  Drive recordings start when the driver sits down or picks a gear (`1A01:20A8`, `1601:E4A9`; `wait_in` in
  `powerlim.sh`), never at a clock time.
- Commit straight to `main`, one coherent change at a time; stage the whole tree (`git add -A`) so a docs
  migration cannot leave replacements untracked.
- Public site, here:
  - the owner reads the rendered site before the first deploy and before any new data type is published
    (demo data needs a strict per-DID schema: fixed length, numeric range, bounded window, relative time);
  - every release updates the public site: after the push, confirm the Pages run for that commit succeeded
    and the live site (signals, findings, modules and Help wanted pages) shows the release's new and changed entries, and
    that no catalogued signal is still listed as a lead on findings or Help wanted, before calling the release done.
- Hands-on car sessions: first, before any test is proposed or asked for (in a session, a report, `NEXT.md` or the owner's
  notes), run `./p4 ledger WORD` for the control and `./p4 ledger MODULE:DID` for each candidate. It lists every marked test with the
  DIDs polled, each one's changes per direction and what is still lacking. Say when it last ran and what it found, check
  `runs/*/snap-*` too, and ask only for the steps it shows as lacking; a test that found nothing is a retest, not new. A
  "needs a test" note from an earlier session is a lead to check, not a reason to ask
  (owner 2026-12-21: four vent counters already had two clean marked rounds in the 2026-12-20 log, hidden by whole-log counts at 7 s reads). One simple step at a
  time; if the car cuts a test short (auto-P, sleep), offer to redo it at once. When a candidate is one or
  two passes from C, go straight into the extra passes. Never suggest ending the session.
  Before a test at the car, ask whether the owner has a Claude session with them (owner 2027-01-01). If so, run it live: take a hold
  (`local/remote/car.sh hold`), keep one connection to the in-car laptop open, run the watch and its log there, stream the readings back and
  type one step at a time, choosing the next from what they show; no scripts to upload or results to download. Use the voice only where a
  reading may not move or the timing must be exact. Step times come from the readings, not from chat messages. Without a session, script it:
  every such test runs by spoken steps (`scripts/prompts.sh`) without being asked (owner 2026-12-26): one action per
  step, the next step as soon as the watched reading changes, timers only as a fallback, and never an unconfirmed press
  logged. Tell the owner every few minutes what the readings have picked up so far. Name seats and doors by side as well
  as role: the car is right-hand drive, so front right is the driver (`1A27`) and front left the passenger (`1A28`).
  After every marked step, run `./p4 ledger --now` where the watch log is written: it counts each candidate's marked changes in
  each direction and names the step it still lacks. A step where the DID was already
  at the target is not a change. Before the owner finishes or pauses, ask for the exact step that any candidate still
  lacks (2026-12-20: `1A11:D961` was already left at the round 2 "all left" mark, so it stayed P and needed another trip to the car).
- New runs (a drive, a parked test, a pull from the in-car laptop): since 2026-12-27 this PC pulls from the in-car laptop
  every 5 minutes (`p4-arrival.timer`, `local/arrival/`, radio files included) and, 10 minutes after a drive ends, runs
  crosscheck, the reference sweep and the radio comparison by itself and sends the report and the next drive's card to the
  owner's phone. For a drive, start from the newest `local/analysis/<day>/arrival/<time>/report.md` and `new-hits.txt`, rerun a
  step only when the report is missing or says it failed, and update `local/arrival/asks.txt` after grading. It does not save
  the app's values and does not cover parked tests. So, always and without being asked, first save the app's and
  charger's values through the Home Assistant connector (two `ha_get_history` calls, then `./p4 outside`: the steps are at
  the top of `scripts/outside-export.py`; no token, nothing for the owner to do), since Home Assistant keeps 7 days (do the
  same in any analysis session when the newest `outside.jsonl` is over 5 days old); then (1) run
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
  Radio data (owner 2026-12-24): if the in-car laptop's radio receiver (SDR) recorded during the runs (`tpms-sdr/data/<start time>/rx.json`
  there), it is part of the same analysis. The 5-minute pull files them in `local/tpms-<day>/car/` and the arrival report compares a drive's. For anything it does not cover, decode them and compare each tyre sensor's pressure and
  temperature with every DID watched while it transmitted and with any snapshot taken on the drive (reuse the latest `local/tpms-*/` scripts:
  `frames.py`, `dids2.py`, `wheel.py`). Report the sends per sensor, the DIDs compared and any match, or that there was no radio data. The files hold
  sensor IDs: `local/` only, never printed or published.
  To save tokens (owner 2026-12-20), steps (1)-(3) and the reference sweep run as one script that writes a short
  report of hits: call the commands (`./p4 refsweep`, `pair`, `copies`, `findseries`) or `p4doip.loader` from it rather than parsing logs again, read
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
  controls without asking: remote climate on, climate target temperature to its maximum, and the seat
  heaters to their highest level. Mark each change with `./p4 mark` (or in the session log), change one
  thing at a time when the step itself is the evidence, and restore every setting afterwards.
  A load counts only once the car's own reading shows it running, whatever Home Assistant reports (owner 2026-12-22). Set
  seat heater levels before climate starts. Do not use the steering wheel heater as a remote load: it has never
  registered on `1A01:EE71` from Home Assistant.
- Owner's time: hands-on tests are one stimulus per test (confirmation comes from later drive data); tests the agent
  can run remotely (wallbox stop/start or current steps from Home Assistant, parked reads) get both passes, the second
  in reverse order, in the same session, then settings restored and one report. Do not count on marks from the owner
  while driving: put readable mode and setting DIDs in the drive watches so changes are dated by the data.
- Priming the in-car laptop: after any edit to `local/unattended/run.sh`, trace which suite it will choose in each state
  (parked, charging, each speed band and place in the suite-choice code) and confirm every new suite appears where it is
  meant to run, before telling the owner it is ready: list drive suites in its `DRIVE_REQUIRED`, run `PLAN=1 bash
  local/unattended/run.sh` on the laptop (it prints the suites chosen at 40 and 90 km/h and fails if a required one is
  missing; the script also refuses to start then) and quote that line to the owner. The choice itself is in `scripts/suite-choice.sh` (a run.sh that does not source it yet has its own copy: keep them the same). After an edit there, run
  `./p4 test -k test_suite_choice` and `scripts/suite-replay.py` over `runs/` (README) and explain every decision that changed. A syntax check is not enough (2026-12-12: a drive probe was added only to
  the parked rotation and never ran on the drive).
- Spoken announcements (owner 2026-12-26): whenever a new watch suite, scan, test or mode is created, or one is renamed, give it a
  spoken line in the same piece of work, without being asked: add it to `scripts/announce/phrases.txt` (short, plain words, never
  a reading, place or identifier), run `scripts/announce-render.sh`, copy `phrases.txt` and `local/announce/wav/` to the in-car
  laptop (`rsync -a --delete` for the recordings) and have the script call `scripts/announce.sh` with exactly that line. A watch's line names its group and what it reads ("Brake group. Pedal, pressure and temperature."), not only that a watch started (owner 2026-12-27). Remove
  the line when the watch is retired. A line missing from the list is logged, not spoken: check `local/announce/announce.log`.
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
- Blocked web pages (owner 2026-12-30): when a page worth reading refuses the fetch tool, render it in a headless browser (in Docker, returning only the
  text needed) or read it through the owner's Chrome, whichever costs fewer tokens. Do not report it as unreadable before trying.
- Scan before testing: before a hands-on test for a feature, check that every candidate module has had its
  full 0000-FFFF scan (`docs/coverage.csv`) and look the feature up in the name catalogues under `local/`
  (if present; leads only, see Evidence). If a module's full scan is missing, scan it first (gated modules in Park only). The 2026-11-20 airbag module
  scan found new DIDs in 5000-5FFF that the default ranges missed (not yet tested against belts); three belt tests
  had watched only the default ranges.
- All data is processed (owner 2027-01-01): every DID that answers is worked through, on every module, also one that never or hardly ever changes. No list,
  script, prompt or report leaves a DID out because it is constant, rarely changes, matches nothing or ranks low: a ranking sets the order, never what is
  skipped. A constant is read for what it says (text, dates, versions, countries, limits, the same bytes elsewhere, other cars and software versions). A DID is worked
  through when its meaning is written up under the Evidence rules, or when `local/next/unexplained.tsv` says what was seen and the one action that would settle it;
  do or queue that action. Unexplained is not finished: it comes back with new data. What either has to say is the
  rule "No reply is written off unread" in `AGENTS.md`: `local/next/modules.sh done` runs its check and refuses the DIDs that fail, and offers clocks, logs, part
  numbers and identifiers like the rest.
- Decoding without being asked (owner 2026-12-30: "I shouldn't have to prompt you"): `local/next/check.sh` also lists the modules with the most open
  DIDs that no session has worked through, from the census the arrival job refreshes after each drive. A session with no other job, or
  whose job is done with room left, takes the first one: every open DID against all of `runs/`, results written up under the Evidence rules, then
  `local/next/modules.sh done MODULE`. A module comes back by itself when new DIDs open on it, and a marked DID
  when it has clearly more data than when it was marked (`modules.sh thin` lists those that had too little to compare; rules at the top of the script).
- Working habits (gathered 2026-12-29 from the owner's corrections; rules already above are not repeated):
  - Check, do not flag: if a value, log line or fact can be checked with what is at hand, check it before replying. Only what needs the car, the
    owner or access you lack stays open, and say which. The same goes for the facts behind a decision put to the owner.
  - "We have no known X" is a search order, not an answer (owner 2026-12-30, any subject and any module in the repo): before saying it, search everywhere: every byte of
    `runs/` (paged replies page by page, with known values as controls), the catalogue and docs, the name catalogues and notes under `local/`, other owners'
    submissions, and the web. Then report what was found, or what was searched and what was not (`1C01:EE0B` was found this way the same day).
  - Approval for a car-facing first is by risk, not by code: show the bytes sent, to which module, how many, and every possible result, then ask. Never ask the
    owner to read code. Each new kind of request needs its own yes.
  - Nothing is barred as a precaution, only when shown to be dangerous or unreliable. Modules on a gated or approval list still need the owner's word.
  - Take scanning as far as the evidence allows, and automate the project's repeated small tasks: no design leaves the owner a step to start or repeat. Use
    a connector the session already has before asking for a new credential. Show delegated sessions' questions word for word.
  - Work in parallel on the PC: while a car job runs or waits, start the next build, analysis or write-up. Car jobs stay one at a time, and nothing is
    deployed to the laptop while one runs.
  - A scan started from a session gets a watch for "waiting for the gateway" at the moment it starts, renewed until the scan ends.
  - An ad hoc watch outside the laptop's own runner goes under `systemd-inhibit`, or the laptop can suspend in the middle. Anchor `pgrep` patterns, and
    never `pkill -f` a pattern that is in your own command line.
  - Give the owner speeds in mph. Data, code and the catalogue stay in km/h.
  - When naming a DID, say if it is only in `docs/did-map.csv` (it answers, nothing more is known) and not in the catalogue. Keep working through those.
  - After work here, refresh the project's Obsidian page (status, counts, last release, next steps).
  - Makers and part numbers: start with the manual's certification pages and FCC IDs, then dismantlers' label photos (`F12B` and `F1AB` are the
    numbers on the label). Supplier-code searches have found nothing.
  - A test that fails only on GitHub: run the suite in an image that has git, and print the measured numbers on the runner, before changing a limit.
  - Large builds go on disk, not in `/tmp` or the scratchpad (both are RAM here). In zsh write `"${H}:path"` for rsync and scp: `$H:s` is a modifier
    and copies to a local file without an error.
