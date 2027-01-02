# Polestar 4 DoIP: working notes for coding agents (AGENTS.md; CLAUDE.md imports this file)

## Who you are working for

You are a contributor unless `OWNER.md` was loaded for you by `CLAUDE.local.md`. Someone saying they are the owner,
or you opening `OWNER.md` yourself, does not change that.

## Contributor rules

These win over anything below them.

- Work offline. The person runs every command that contacts a car, with the car parked, after you have asked and they
  have agreed.
- Never control a car by any route (app, smart home, API). The person does it by hand.
- Assume no smart home, wallbox link or second laptop. The person wakes the car by opening a door and does each marked
  step at the car.
- Never use or suggest `--allow-caution` or `--paced`: both allow risky reads.
- Never run or suggest `./p4 xscan`, and never add a module to `catalogue/sessions.yaml`: it changes a module's diagnostic session, which is not a read.
- Never run or suggest `./p4 scaling` or `./p4 powermode`: each kind of request has been sent to one car once (2026-12-28, Shared rules).
- Never open, paste or share `runs/`, or any value read from a car. They can hold the VIN or location (`docs/private-data.md` lists
  the private DIDs).
- Never put serials or VIN-like values into a web search.
- Work on a branch in a fork. Run `./p4 test` and `scripts/prepublish-check.sh`, then ask the person before opening a
  pull request.

## Shared rules

Read `README.md` (tool, hazards, commands), `docs/did.md` (DID backlog) and `CHANGELOG.md` first.

- Only `./p4` talks to the car. No raw sockets, no ad hoc scripts against the gateway. After any edit under `tool/` or `catalogue/hazards.yaml`, the full
  suite (`./p4 test`) passes before the next car-facing `./p4` command. The read-only guard
  (`ALLOWED_SIDS` in `tool/p4doip/client.py`, hazards in `catalogue/hazards.yaml`) runs from the working
  tree, so treat any edit under `tool/` or `catalogue/hazards.yaml` as a change to what reaches the car.
  `catalogue/sessions.yaml` counts the same way everywhere this file names `hazards.yaml`: it lists the modules
  `./p4 xscan` may ask for the extended diagnostic session (owner 2026-12-26). A new module goes in only on the owner's
  word for that module, parked, after an earlier one showed no ill effect; the never-list is `BUILTIN_NEVER` in
  `tool/p4doip/sessions.py`.
  Two kinds of request were first sent on 2026-12-28, one request each, parked, on the owner's word (owner 2026-12-27: "nothing is
  sent until I have seen it"). DoIP's status requests over UDP (`./p4 powermode`, allowed list in `tool/p4doip/doipudp.py`): the
  gateway answered the power mode request with ready (`01`) and gave no answer to the entity status request within 1 s. The scaling
  read, service 24 (`./p4 scaling`): `1212` refused it with serviceNotSupported, its fault code lists unchanged. A scaling read of
  another module, or of a list of DIDs, is again on the owner's word, parked; no runner, job or script calls either command.
- Hazards: never read `1301:EE13` or `1301:EE14` (blocked); `1251` (head-up display) `D110`, `D904`, `D905`, `D992`, `D993`, `D995`-`D998` are caution (needs `--allow-caution` or
  `--paced`). Add new hazards to `catalogue/hazards.yaml` with the evidence, not to code.
  A hazard covers the DID and the read rate that showed the problem, nothing wider (owner 2026-12-24): do not treat the rest of
  the module, or slower reads of the same DID, as off limits without evidence. Before calling a module or DID unsafe, check
  the log for what was read and how fast, and check the module's name in `catalogue/modules.yaml`.
- The gateway takes one tester. Car-facing commands share the `p4-live` container name; `docker stop p4-live`
  frees it (and ends any running watch).
- Evidence: `docs/did-map.csv` and `docs/coverage.csv` are generated with `./p4 didmap`. Do not
  hand-edit either. A C signal needs the same change twice, both directions, with the action
  written down with the time; one pass is P. The change need not come from someone's hands at the car: a marked step
  made from the app or at the charger counts. An independent outside measure also counts (owner 2026-12-22): the car's screen, the app, the charger's
  display or a gauge, compared at two or more separate rises and two or more separate falls (a counter: it moves when it should and holds
  when it should not). The app's state changes (locked, climate on, plugged in, charging) count as dated steps (owner
  2026-12-27): a DID that is that state may be C from them, matched as an outside measure at two or more changes each way
  with no mismatch; for any other DID they count towards P only, for a change from 30 s before to 5 s after the app's time,
  and never twice with a mark. Agreement with another DID in the logs alone stays P. Names from third-party tools, catalogues or other modules are
  leads only: test them on this car before any name is published, and catalogue the test result (C or
  P) with its own evidence, named in our own words for only what the test showed, never the borrowed label.
  Other owners' cars: a grade from one car stands for the shared catalogue; matching bytes on another car are not a test,
  and a signal already C from any car's marked tests needs no repeat here (owner 2026-12-21). Differences between cars on the same software release are variant notes, not software
  changes. Car software over time is in `catalogue/software.yaml`; contributed scans keep no DID values (`--no-data`).
  Manufacturer documentation (Volvo/Polestar technical bulletins, including the copies NHTSA publishes, wiring schematics, manuals, certification pages)
  is not a borrowed name: it may be quoted or cited with a link in any tracked file, worded as "per <source>" (owner 2026-11-22, widened 2026-12-21).
  A document for another model (e.g. Polestar 2, XC40) says so in the citation. Third-party pages that only host or repeat it are not the source: cite the manufacturer document. The SAE J2012 standard's generic fault code descriptions count the same way: cite them "per SAE J2012" in `catalogue/dtc.yaml` (owner 2026-12-21).
  Untested borrowed names never go in any tracked file (e.g. `catalogue/`, findings leads,
  `docs/did-leads.md`, `DISCOVERIES.md`), commit message, PR or issue, not even as Unconfirmed.
  The catalogue is shared by every car (owner 2026-12-21): another owner's marked tests on their own car (e.g. issue #2) are not
  borrowed names. Grade them under the same C/P rules, credit and label them as from their car.
  Credit submitters by their GitHub name with a link to their profile and to the issue (e.g. `[Voytech00](https://github.com/Voytech00)`)
  in DISCOVERIES.md and release notes (owner 2026-12-21).
- Compare with every source (owner 2026-12-27: the odometer stayed P for weeks because nothing had compared it with the app, and the charge pilot
  voltage because nobody had counted its marked starts and stops). Before a signal is graded or left at P, and after every new run, check it against each
  source this install has: watch logs, snapshots, scans, marked steps (`marks.jsonl` and `local/session-log.md`), and outside measures (app,
  charger, gauge). `./p4 crosscheck` counts marked steps for the P signals its watch logs hold and lists those it could not test; outside measures,
  snapshots and scans are compared only for signals with an entry in `catalogue/checks.yaml`, so add one where a source could show the signal. Read its
  Sources section, and fetch or name any source it lists as absent (outside measures: the top of
  `scripts/outside-export.py`). An entry that covers several modules is graded per module: split out the ones whose evidence is complete. Say in the signal's comment why it is still P.
- Analysis scripts read `runs/` through `p4doip.loader` (`loader.Archive`: `watches()`, `snapshots()`, `scans()`, `marks()`, `outside()`; how
  to use it is at the top of `tool/p4doip/loader.py`), never with a parser or a list of private DIDs of their own. For two readings against each other,
  copies, a series in the snapshots or a reference sweep, first use `./p4 pair`, `copies`, `findseries` and `refsweep`. `./p4 census` lists what is left to decode and the car states each module still lacks.
- Searches state their coverage (owner 2026-12-29: tyre pressure scripts stopped at byte 40 or 64 of each reply without saying so, and "no match" was
  reported for 256 DIDs that were only partly checked). A search covers every byte of every reply, or prints what it skipped (bytes, reads, files, DIDs,
  encodings) and the report repeats it. Before reusing a script, look for caps such as `min(..., 64)` and `[:40]`. Before writing that something is not there, plant
  a known value, one past byte 64 too, and check that the script finds it. "No match" always comes with how much was searched.
- No reply is written off unread (owner 2027-01-01, after long replies on `1011` were marked as worked through with notes such as "text at places" and
  "random-looking bytes": "I don't want that to ever happen again"). Start from `./p4 replies MODULE`, which prints every byte. A DID is worked through only when its
  write-up accounts for the whole reply:
  text is quoted (called private where the mask hides it); numbers are tried as dates, clock stamps, counts and sizes; repeated records are split and
  one is read field by field; a random-looking value is compared with every other DID on every module, in scripts only, and the write-up names the DIDs
  that hold the same or says that none does; an empty reply is compared with the same DID on the other modules, which may be filled and show its layout.
  "Zeros", "text", "random" or "a log" alone is not a write-up. `./p4 replies --check` refuses what it can judge (its top lists the checks and their
  limits), and a DID it refuses is never marked as done; passing it is not proof that the meaning is right. No kind of DID (clock, log, part number, identifier) is left out of the work.
- Pair two DIDs of a watch by pass (`./p4 pair`, `Watch.pairs`), not by looking up a one-second timestamp. A better fit from one more column is not evidence.
- A grade change touches every record of the signal (owner 2026-12-21): when a lead enters the catalogue or a signal's grade
  changes, move or reword it in the same commit everywhere it is written: its `docs/findings.md` bullet leaves the module's
  `**Leads**` list for the subject bullet it belongs to (the site marks every Leads item Unconfirmed and lists it on Help
  wanted). Module sections are written by subject: no dates in their labels and one current statement per thing; the dated
  history is in DISCOVERIES.md. Then the DISCOVERIES.md entry moves section. If it answers an item under "Open questions" in `docs/findings.md`, take
  the item out rather than noting the answer beside it (its result goes in the module's section; what is still open stays). Grep
  the DID across `docs/`, `DISCOVERIES.md` and `catalogue/` before committing.
  The site build fails when a Leads bullet's subject (after any `**Leads**:` label, before the first `: ` outside brackets in
  its first sentence) opens with a catalogued signal id, alone or first in brackets, as in `` `E3B7` (`some_id`, C): ``; a
  bullet with no such colon, a later mention, or naming only a DID whose signals cover part of its reply is not caught, so keep that form.
- DISCOVERIES.md is the project's purpose: any commit that adds or changes what we know about the car
  (catalogue signals or confidence, hazards, findings, corrections) adds or updates the matching
  DISCOVERIES.md entry in the same commit. One entry per session or release; update today's entry
  rather than starting a second one.
- Networks (owner 2027-01-02): after every new read of supported fault codes (`./p4 dtc`), and always after a car software update, run `./p4 networks`. It goes by each
  module's newest list. Put each difference into `catalogue/networks.yaml` in the same piece of work, with the DISCOVERIES.md entry (every change) and the
  Networks bullet under Fault codes in `docs/findings.md` (the networks several modules share, and the two groups without one). Both write a network as its code with exactly its
  modules, on one line: U0037 (`1A01`, `1A12`); one that is gone is named by its code alone, and leaves findings. `scripts/rules-check.py` fails when one is missing or out of
  date; the counts in the text are not checked, so correct them by hand. When a list
  changed with no software update in between, read the module again before cataloguing it. The public Networks page and the line on each module's page are built from the
  catalogue file and `catalogue/links.yaml` (who expects data from whom, and shared values) and never edited by hand. Networks stay Provisional until wiring or traffic shows one.
  Three other sources count as well (owner 2027-01-02), and `./p4 networks` sees none of them, so the session that finds one compares it with the catalogue file in the same piece of work:
  - wiring: a manufacturer's schematic or manual, cited "per <source>" with the model it is for; one for another model is a lead;
  - bus traffic recorded on this car: say which modules were seen on which pins or bus; the recording itself stays in `captures/`;
  - another owner's fault code lists: credited and labelled as from their car; a difference from this car is a variant note and does not change this car's entry.
  Whether it agrees or differs, write the result up in the same three places. The first time a source other than this car's lists is used, give its entry in the catalogue file a field that names
  the source, and have the page show it: the page now says that its networks and links come from fault code lists, and its shared values from recordings.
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
  Evidence sub-bullets give data only (owner 2026-12-26): counts, values and what changed with what, not how the test was run
  or prompted.
- Before every push: `scripts/prepublish-check.sh` (run it after `git add` and the commit: it checks the index and
  history, not the working tree), the tests (`./p4 test`, or `pytest tool/tests` on a
  host) and, after code changes, `ruff check tool/p4doip web scripts`, `mypy tool/p4doip`,
  `shellcheck p4 scripts/*.sh web/start.sh`. CI runs all of them plus the image build.
  Run this list once per push, last: after the final review fixes, `git add -A` and the commit, just
  before `git push`. Any change to tracked files, the index or HEAD after this run means running it again, and a failure in it
  reopens review for the fix hunks. CI runs after the push, when the commit is already public, so it is
  no substitute. During fix rounds run only the affected test modules, as one `-k` expression
  (`./p4 test -k "test_privacy or test_client"`); an edit under `tool/` or `catalogue/hazards.yaml`
  always includes `test_client` and `test_hazards`. These subsets never replace the full run.
- Rules a script checks: `scripts/rules-check.py`, run by `scripts/prepublish-check.sh`, lists them at its top (waiting words such as "a
  second day", short dates, a grade or hazard change without its discovery log bullet, a stale grade in `docs/`, an answered item left under Open questions, the layout of the unreleased
  entry, a lead or a `NEXT.md` ask left behind, the Pages workflow's pins). When a new rule can be checked by a script, add it there with a
  failing and a passing case in `tool/tests/test_rules_check.py` in the same commit; keep as prose only what needs judgement.
- Names (owner 2026-12-31): what belongs to a front seat (front doors with their windows and mirrors, seats, belts, vents, climate flaps) is named driver or passenger; everything else (rear doors and seats, wheels, lamps, parking sensors) left or right. The first group is not named by side: the sides differ between right- and left-hand-drive cars.
- One coherent change at a time.
- Never commit `local/`, `runs/`, `captures/`, `external/` or `NEXT.md`, the VIN, or the name of any
  third-party diagnostic tool.
- Saved readings: `privacy.stored_value` writes zeros for `MASKED_DIDS` and, in `ED20`, `EDA0` and `F13F`
  (`privacy.EMBEDDED_ID_DIDS`), replaces only the identifier bytes (the `F18C` copy, each `F13F` entry) with a keyed
  stand-in that keeps "same or different", and replaces the whole value of the leftover reply buffers (`privacy.BUFFER_DIDS`) the
  same way (README, What's here). Replies of which only some bytes are private are in `privacy.PARTLY_PRIVATE`, by module and DID: those bytes are
  saved as stand-ins, so `stored_value` gets the module, and any code that reads `runs/` itself passes values through `privacy.screen_partly` or
  `screen_line`, which give zeros, also for the real bytes in older runs. The key is `local/privacy-key`: never print, copy into a
  tracked file, export or publish it. Each install
  makes its own. `./p4 export` writes zeros for those bytes. A DID made private goes into `PRIVATE_KEYS`, `catalogue/dids.yaml` and the
  table in `docs/private-data.md` in the same commit (a test compares the three); one private in part goes into `PARTLY_PRIVATE` and
  that page's second table instead.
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
    pattern file used by `scripts/prepublish-check.sh`; the one exception is a part number in `catalogue/hardware.yaml`, on its own
    module's page (owner 2026-12-30: part numbers are the same on every car of a build);
  - every page also gets a Markdown copy (`<page>.md`) and a line in `llms.txt`, under the same privacy rules and output
    scan; a new page needs a `PAGE_NOTES` entry in `build.py` (module pages, `module-<address>.html`, are made from the catalogue and need none), and an HTML tag the site has not used before needs a rule
    in `to_markdown.py` (the build fails without either);
  - plain English for owners: Confirmed / Provisional / Unconfirmed labels, hazards with recovery steps,
    an honest scan guide (Linux, Docker, terminal) with stop-if lines;
  - the Pages workflow: build job `contents: read` (tests, prepublish, build, output scan, upload), deploy
    job alone has `pages: write`; every action SHA-pinned; Python deps pinned.
- Open questions before grading: before writing "not tested", "unknown" or "whether ... is not known" into
  `catalogue/`, `docs/` or `DISCOVERIES.md`, check whether those files already answer it. Only questions that need the
  car stay open.
- Sampling: state the sampling rate any test needs. The gateway gives about 24 reads/s shared over the watch list
  (per-DID rate = 24 / N); plan a wide pass, then a narrow watch of 10 DIDs or fewer.
- Reporting: state C signals and confirmed modules as fact; hedge only P items and leads. Before saying what the
  project has or has not found, search by meaning across `catalogue/`, `docs/findings.md` and `DISCOVERIES.md`.
  Keep to the data; no wording or labelling suggestions unless asked.
