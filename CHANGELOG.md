# Changelog

Owned by the project; newest first. This file records tool, catalogue and documentation changes —
observations about the car belong in docs/findings.md and DISCOVERIES.md, not here.

## 2027-01-02 - Networks page: drawing, expected data and shared values

- `catalogue/links.yaml`: which modules expect data from which, by their fault codes, and which give the same value. The Networks page draws both over the networks (`tool/p4doip/site/diagram.py`), with a list to highlight modules.

## 2027-01-02 - Release 2027.01.02.2

- `DISCOVERIES.md`: one entry for everything since 2027.01.02.
- New Provisional from the drives of 2027-01-02 and earlier logs: brake pedal on `1601:E422`, `E423` and `E430`, front drive unit on `E423`, `E42C` and `E42D` (`catalogue/signals.yaml`, `docs/findings.md`).
- `1301:EE14`: the fault code it sets was still failing 7 hours later.

## 2027-01-02 - What the blocked read 1301:EE14 does

- `catalogue/hazards.yaml`, `tool/p4doip/hazards.py`, the public Hazards page: it restarts the unit at once. The airbag lamp and the refused connections are no longer given as its effects. The block is unchanged.

## 2027-01-02 - Networks

- `catalogue/networks.yaml`: which modules name the same network in their fault codes. `./p4 networks` (`scripts/networks.py`) compares it with the lists in `runs/`.
- Public site: a Networks page and a Networks line on each module's page, built from that file.
- `AGENTS.md`, `scripts/rules-check.py`: a changed network is written up in the same push.

## 2027-01-02 - Release 2027.01.02

- `DISCOVERIES.md`: one entry for everything since 2026.12.28.
- `1A01:40F0` is probably a log of unlockings, and a third of the times in `1314:D960` fall on its records (`docs/findings.md`, `catalogue/signals.yaml`).
- New Provisional: `1251:D110`, the head-up display's 12 V supply. `1701:FD31` has its unit corrected: that module's clock counts whole seconds since the 4.3.0 update.
- `tool/p4doip/` (`loader.py`, `relate.py`, `census.py`, `trips.py`, `analysis.py`, `ledger.py`, `sources.py`): a watch slowed with `--gap` or `--timeout` is taken at the length its passes had, step by step, and a laptop's sleep is not part of a pass. A reading in a stretch cut before its first pass ended is as old as that stretch ran. A pass made long by a module that stopped answering no longer counts as a break in the watch.

## 2027-01-01 - Readings from the day's drives graded

- Same files: the morning job's readings of 2027-01-01 checked against the raw replies and taken over: 23 new Provisional entries, and its leads.
- Same files: the open readings of the brake system and the front motor controller worked through: one new Provisional entry, and what the lists, logs and state bytes hold.
- Same files: every Provisional entry compared with the app's and the wallbox's values. Confirmed: charger power on `1601`, car on from `1212`, from the power mode on 13 modules and from three doors, and one charging and one climate bit on `1601`. New Provisional: `1201:D939`, `1650:EE0F`, `1691:E4A3`, `1A21:DD0B`.
- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: 18 new Provisional entries from five watches on the drives of 2027-01-01 (`1012`, `1201`, `1601`, `1614`, `1631`, `1637`, `1701`), and a second look at the corner movements on `1614`.

## 2027-01-01 - Gear direction, two stalk readings and a phase current Confirmed

- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: `1601:E30F`, `1633:D920`, `1633:DA02` and `1637:EE9C` are Confirmed from two marked rounds of R, N, D, P. The two stalk readings have a value for a push towards R.
- The same files: the park button on the gear stalk, `1633:D917`, `D921` and its raw level `D910`, Confirmed from three marked presses.

## 2027-01-01 - Which bytes are hidden, said in more places

- `./p4`: the note on a reply that is private in part also comes when the command ends in an error, when the DID is given apart from its module (`events FD4A`), and for the DIDs `ledger WORD` finds by itself.
- `./p4 flips` names the DIDs that flip only in hidden bytes.
- `./p4 events D913` shows the short readings on six modules where the code is not private.

## 2027-01-01 - `./p4 crosscheck` against the app: how old a reading is

- `tool/p4doip/sources.py`: a value of a slow watch counts as read up to one pass earlier, and a value of a snapshot as read at any time while the snapshot was taken, so an old reading is no longer paired as fresh. The report says how many outside values were left out for it.
- An app or charger value equal to the one before it makes no pair: Home Assistant gives the old value again after a gap and at midnight.
- A reply too short for the word a check reads is left out and counted; before, one such reply stopped the whole report.
- `./p4 snapshot` saves when it began (`started`).
- On the days with app values (2026-12-20 to 2027-01-01) 10 pairs drop out: 1 of 32 and 1 of 37 in two odometer checks, 8 of 837 for the battery level. Every check keeps its verdict, rises and falls.

## 2027-01-01 - The census compares what the signals leave out

- `./p4 census`: of a DID with a catalogued signal the bytes that no signal names are compared and ranked like a DID of their own (group `part`, 123 DIDs), and so are clocks, rolling logs, part numbers and identifiers, which were only counted. An identifier's values are not shown. The rows of `local/census.tsv` have a `tier` in all four groups.
- `./p4 replies --check` (`scripts/replies.py`): a DID with a signal no longer passes as it is. The write-up has to place every byte its signals leave out, but for padding.
- `tool/p4doip/decode.py`: `covered` and `Rest` say which bits of a reply the signals name.

## 2027-01-01 - The census compares over all logs together

- `./p4 census`: numbers that no single watch log holds often enough are compared with the Confirmed numbers over the same-pass pairs of all logs together (claim `pooled`, `tool/p4doip/pooled.py`). A match has to hold in both halves of the days, in most single logs, step by step, and against 200 random turns of the signal inside each log. The report gives how many match, how many do with the signal turned by half of each log, and how many had too little data.
- `loader.Archive.map` has `long`, for a few jobs that each read every file.

## 2027-01-01 - The reference sweep reads both byte orders

- `./p4 refsweep`: numbers of 2 to 4 bytes are tried low byte first too, and listed so where that goes better. The times a reading gave no value are counted. Bytes that are only missing in some replies give one line for the DID. Seven packed digits with a filler count as a possible identifier. A long reply of random bytes takes about a quarter of the time it did.

## 2027-01-01 - Slower watches for a module that misses reads

- `./p4 watch --gap SECS`: a pause before every read. `--timeout SECS`: how long to wait for each answer. Neither goes with `--multi`; without them a watch sends and writes what it did before.
- With `--timeout` over 1, a watch notes an answer slower than 1 s in its log (`slow: 1301:EE12: answer after 1.402s`). Every reader of logs leaves the line out, as it does a `multi:` note.
- The `connected:` line of such a watch names the two settings, and `./p4 events` allows for them when it works out how long a pass can take. `./p4 ledger` and `./p4 crosscheck` take the length of such a watch's passes from its pass lines.
- `./p4 refsweep`, `census`, `pair` and the trip report take such a watch at the length its passes had; before, changes made together in one slow pass were missed. A pass it was stopped in counts for as long as it ran.

## 2027-01-01 - 12 V supply readings Confirmed

- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: 41 entries for the 12 V supply, on 39 modules, are Confirmed from two starts and two stops of the 12 V converter. `DD02` on `1676` did not answer and stays Provisional, as an entry of its own.
- The same files: four more 12 V readings Provisional (`1213:D137`, `1631:EEC3`, `1631:EEC4`, `1701:D111`), found by comparing every reading with the Confirmed ones; what starts the low-power state of `1301` and that it outlasts the charge; what writes the event log of `1A30`.
- `docs/findings.md`: `1012` read over its whole range on 4.3.0; the update changed none of its 53 DIDs.
- `tool/tests/test_catalogue.py`: a Confirmed 12 V supply reading, like the odometer, does not count as proof of what a module is.

## 2027-01-01 - Replies that are private in part

- `tool/p4doip/privacy.py`: new `PARTLY_PRIVATE`, by module and DID. The ID of a software update (`1011:FD47`, `FD48`, `FD4A`, `FD4D` to `FD4F`, `D9AE` to `D9B7`, and the copies in `1001:D901` and `D904`) and everything but the text in the camera replies `1015:E30D` to `E310` are saved as stand-ins. Every command and the private status site give zeros for those bytes, also from runs saved before; those files are not rewritten. The rest of each reply stays readable. An export made before today holds them.
- `1001:D90B`, another 36-character ID, is private.
- `./p4 diff` names the DIDs that differ only in hidden bytes. `read --json` marks such replies `partly_private`.
- `docs/private-data.md`: a second table for them, kept in step with the code by a test.

## 2027-01-01 - No reply is written off unread

- `AGENTS.md`: what a write-up of a DID has to say before the DID counts as worked through.
- `./p4 replies` (`scripts/replies.py`, new): every byte of every reply of a module; `--check` judges the write-ups against the replies.

## 2027-01-01 - Readings from the every-byte sweep

- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: climate running (`1A11:DD0B`) and further 12 V supply readings on the gateway, doors, seats and airbag module Confirmed; Provisional: a packed clock on ten modules, more 12 V supply readings, drive unit and battery loop temperatures, the 12 V load, a charge limit follower, car-on states, mirror position, brake, parking brake and Pilot Assist copies, four speeds, and thirteen readings of `1601` at its second address `1691`. The event log on the seat modules is laid out.

## 2027-01-01 - Cabin temperature and charger power

- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: cabin temperature (`1A11:9800`) Confirmed and charger power (`1601:E4A3`) Provisional, from the app's values that had not been compared before.
- `catalogue/checks.yaml`: a check of the cabin temperature against the app.

## 2027-01-01 - Telematics module: the long replies read

- `docs/findings.md`, `DISCOVERIES.md`: the update logs of `1011` dated, a network log, values shared with two other modules, and better leads for `D07E` and `D0B5`.

## 2027-01-01 - Constant values that may identify a unit are private

- `tool/p4doip/privacy.py`, `catalogue/dids.yaml`: `./p4 export`, `known`, `strings`, `read` and the analysis commands no longer give the values of `D03A` (41 modules), `1001:C006`, five readings on `1011`, seven on `1023`, two on `1301`, four on `1A01` and `437C` on `1BB3` and `1BB4`: random-looking, serial-like, a long number or a table that may list keys, and never changed (`1023:7204` but for its first byte, a copy of the 12 V reading in `7001`). The module pages say they are withheld. An export made before today with values of these modules holds them.
- New `docs/private-data.md`: every private DID, why it is private and how it is saved, what is not hidden yet, and what to check before sharing. A test keeps it in step with the code; the README, the contributor rules, the scan results form and the public site's Contribute page link to it.
- `./p4 xscan` printed private values on screen as it read them; it now gives their length, as `scan` does.
- `./p4 events`: `D907`, `D957`, `D970`, `D973`, `D995` and `D999` are hidden only on the module they are private on, because other modules use the same codes for other readings.

## 2027-01-01 - Mobileye unit: every reading worked through

- `catalogue/signals.yaml`, `DISCOVERIES.md`, `docs/findings.md`: `1301`: the unit's current (`D018` bytes 8-11, until now listed as a voltage) and its low-power state (`D365`, `D9FE`) Provisional; cameras, chip generation and road map (not found) written up; corrections to `D910`, `D91E`, `D928` and two fault codes.
- `catalogue/signals.yaml`, `DISCOVERIES.md`, `docs/findings.md`: eight new Provisional signals on `1301` (packed clock, ten temperatures, 45 voltages, use since the last read, software build time), and new or reworded leads.

## 2027-01-01 - Telematics module worked through

- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: three Provisional readings on `1011` (`D901`, `D949`, `D9A0`), its constant settings, and four new leads.

## 2027-01-01 - The reference sweep and the census compare every byte

- `./p4 refsweep` compared the first 16 bytes of a long reply, and a state only with whole replies; it now compares every byte that moves, each 2-byte word for a number, and counts the parts it could not judge (`tool/p4doip/relate.py`).
- `./p4 census` compared 24 numbers of a DID, its words only at every second byte; the limit is gone, and the report says how many numbers had too little data (`tool/p4doip/census.py`).
- `./p4 refsweep` shows no values of a DID that may hold an identifier, digits packed two to a byte included.

## 2027-01-01 - Torque and force readings on the vehicle dynamics module

- `catalogue/signals.yaml`, `DISCOVERIES.md`, `docs/findings.md`: twelve Provisional readings on `1601`: the motors' torque limits (`E3CF`, `E3D1`, `E49C`), the axle limit (`E496`), the drive force limit (`E471`), the regeneration force and torque (`E470`, `E480`, `E482`, `E49F`) and the drive torque with one axle's share (`E3C9`, `E3C8`, `E3D6`). Found by pooling same-pass pairs over all logs; the per-log comparison had too few pairs in any one log.

## 2026-12-31 - GitHub runs the tests in four processes

- Both workflows run the suite with `pytest-xdist` (`-n 4`); most of its time is waiting on the simulated gateway.
- `tool/tests/conftest.py`: a run in which any collected test did not finish fails, because `pytest-xdist` can report success then.
- The simulated gateway frees its one tester slot before it closes a connection; a tester that connected again at once could be refused.

## 2026-12-31 - Tailgate movement, direction and state

- `catalogue/signals.yaml`, `DISCOVERIES.md`, `docs/findings.md`, `docs/did-leads.md`, `docs/modules.md`: `1A15`: `D907` bytes 0-1 tailgate movement Confirmed; `D905` position counter, speed and direction and `D902` shut or open Provisional; the foot sensor not found with no key in range.
- `scripts/prompts/footsensor.steps`, `footsensor-key.steps`, `tailgatebuttons.steps`, `tailgateheight.steps`: spoken tests for the foot sensor, the two tailgate buttons and the saved opening height.

## 2026-12-31 - Lock log, charging time and 18 more readings

- `catalogue/signals.yaml`, `DISCOVERIES.md`, `docs/findings.md`: the lock log of `1A01` (`40EF`) and the lifetime charging time (`1650:EEE1`) Confirmed; how the car was locked and the minutes switched on (`1201:D927`) Provisional.
- The same files: new Provisional readings on `1023`, `1201`, `1601`, `1631`, `1635`, `1637`, `1650`, `1A01`, `1A11` and `1A12`, and new leads on ten modules, from the first full run of the daily decoding.
- `docs/did.md`, `docs/did-leads.md`: signal count and the entries now graded.
- `tool/tests/test_site_build.py`: `1A11:D924` is no longer an example of a lead.

## 2026-12-31 - Scans keep clear of what the extended session found

- `./p4 scan` skips DIDs that `./p4 xscan` recorded as suspect until a later scan has an answer for them, and a late refusal is no longer taken as the next DID's answer.
- `./p4 xscan`: unanswered DIDs are read again, a run that never left the session is reported at the next one, and the return to the default session is asked for a second time if it did not take.
- `scan` and `xscan` of the gateway (`1001`): when it goes quiet, or drops the connection on every try of a read, those reads are recorded as suspect with `"test": "alone"`, because the car going to sleep or a failing link looks the same. The message gives the command that tests them one at a time. In that test the gateway has to go quiet twice before the read becomes a hazard; an answer clears it for `xscan` too.
- A snapshot taken again under the same name keeps the earlier one as `snap-<name>.1.json`.
- The simulated gateway ends its threads when it closes: they added up over the test run until GitHub refused to start another process.
- `docs/did-map.csv`: a `session` column, with rows for the DIDs that answer, or are refused for access rights, only in the extended session.

## 2026-12-31 - Git in the test image, parking sensors without a value

- `tool/Dockerfile`: git, so 36 tests (publishing check, rules check, the site's file list) are no longer skipped. Run `./p4 build` once.
- `catalogue/signals.yaml`: 511 on the parking sensors (`1015:B112`-`B121`) reads "not available".
- `tool/p4doip/__init__.py`: the version follows the newest release, and a test checks it: a release commit has to change it.
- `docs/did.md`, `docs/did-ledger.md`, `docs/did-entries.md`: signal count and the refused DIDs of `1301` brought up to date.

## 2026-12-31 - Public site: every lead is listed

- Help wanted lists numbered, `+` and `__` lead bullets, and the build fails when its count differs from the badges on Findings.
- The build catches more graded signals left under Leads, among them a bullet that names only a DID whose signal covers the whole reply.
- Markdown copies link to Markdown pages; a short commit id such as `dec5cc7` no longer fails the output scan as a date.
- `docs/findings.md`: supply voltage of `1672` moved out of its leads.

## 2026-12-31 - Crosscheck counts only time that was polled

- `./p4 crosscheck`, `timein`, `ledger`: a silent stall in a watch with pass lines no longer counts as polled time.
- `./p4 crosscheck`: each watch in one log is paired by itself, and two lines with a pass line between them are not one pass.
- `./p4 crosscheck`: a Confirmed signal whose days fail only together is flagged; no "ready for C" against a reference that is not Confirmed.
- `catalogue/checks.yaml`: a check's signal must fit its DID, bytes and sign; optional `since` month.

## 2026-12-31 - Spoken steps count only what was seen

- `scripts/prompts.sh`: an `expect` value counts only when the reading changes into it, and a failed read never counts, on a noisy reading either. A lost watch also stops steps without `expect` and spoils the settle time. "Release." is said when a hold is cut.
- `scripts/prompts/car-player.sh`: a sound cut off by its time limit is not played again on the laptop speaker.

## 2026-12-31 - Tailgate module: whole-volt supply and copied readings

- `catalogue/signals.yaml`, `DISCOVERIES.md`, `docs/findings.md`: `1A15`: `D904` byte 0 12 V supply at the tailgate module, whole volts; `D005` five copies of the clock in `DD00`; `2000` a list of `DD00` (clock), `DD01` (odometer), `DD02` (12 V supply), `DD0A` (power mode) and `DD0C`, each followed by its value; 1 lead.

## 2026-12-31 - 1701: a brake value and the parking brake position

- `catalogue/signals.yaml`, `DISCOVERIES.md`, `docs/findings.md`: `1701`: `2B1A` parking brake position; `D948` Brake pressure or brake request? (raw, 10000 at rest); 2 leads.

## 2026-12-31 - Gear stalk 1633: five readings, no new meanings

- `docs/findings.md`: `1633`: 2 leads.

## 2026-12-31 - 1672: steering list and clock copy identified

- `DISCOVERIES.md`, `docs/findings.md`: `1672`: `EDF0` all 17 bytes a list of `3019`, `301A`, `301B`, `301C` and `301D`, each followed by its value; bytes 2-3 are the steering wheel angle from `3019`; `D005` bytes 0-3 a copy of the clock in `DD00`; 1 lead.

## 2026-12-31 - Key card reads, and older data looked at again

- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: `key_card_result_d964` (`1023:D964` byte 0, P). `1650:EE50` counted over all charge ends to 2026-12-30. The mirror defrost copies on `1A01` stay Provisional. `1A01:440B` is no reading, so its lead is withdrawn.

## 2026-12-31 - Identifiers that could still get out

- `tool/p4doip/privacy.py`: the leftover reply buffers `1201:FEFF`, `1023:FD86`, `1A01:440B` and `1A01:4123` are now saved as keyed stand-ins of the same length (runs from before hold them as read). `440B` and `4123` are private, and so are three copies of serials found by checking every stored reply: `1001:F1F1`, `1011:D912` and `1301:EE05`. An export made before today with values of `1001`, `1011`, `1301` or `1A01` may hold them. `./p4 events` hides a private code on every module, so it now also hides `F1F1`, `D912`, `EE05`, `440B` and `4123` elsewhere.
- `./p4 read`, `scan`, `watch`, `flips`, `changes`, `correlate` and `findvalue` no longer print private readings; `runs/` keeps them. `read --json` marks them `private`.
- `scripts/suite-choice.sh`: the runner's gate takes the position from the watch's log, since the watch no longer shows it. Deploy it together with the tool.
- The VIN pattern takes more maker prefixes and a VIN written with separators.
- `scripts/patterns.txt` and the site scan: separated hex VINs, degree-form positions, and more short date forms.

## 2026-12-30 - Three readings on the driver monitoring module

- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: `1012` 12 V supply (`D963`), module temperature (`D966`) and car on (`DA13`), all Provisional.
- `scripts/prompts/drivercam.steps`: spoken steps for covering the driver camera while `1012` is watched. `docs/siblings.md`: the supplier code on its label.
- `OWNER.md`: undecoded DIDs are taken module by module from a list made after each drive.

## 2026-12-30 - A reading that follows each lock on 1316

- `catalogue/signals.yaml`, `catalogue/modules.yaml`, `docs/findings.md`, `docs/siblings.md`, `DISCOVERIES.md`: `after_lock_state` (`1316:D901`, P), with the manual's occupant detection cited. `1316`/`1317` `D005` and `E103` do not change; the note that they do is removed.
- `catalogue/modules.yaml`, `catalogue/hardware.yaml`, `docs/modules.md`: likely roles, not confirmed, for `1316`/`1317` (cabin occupant detection) and `1B61` (12 V battery sensor, from a used-part listing).
- `scripts/prompts/cabincheck.steps`: spoken steps for locking with animal mode, camping mode and reduced alarm.

## 2026-12-30 - The charge inlet reading is not a voltage

- `catalogue/signals.yaml`, `docs/findings.md`, `DISCOVERIES.md`: `1650:EE12` compared with the inlet voltage over all AC charges; still Provisional. `1A01:4123` is no reading: it repeats bytes of other replies, so its odometer lead is withdrawn.

## 2026-12-30 - Findings by subject instead of by date

- `docs/findings.md`: each module section now says once what is known, by subject, instead of adding a dated bullet per session. It opens with "What it is", then one bullet per subject with each DID's meaning, grade, scale and the evidence for the grade, then Leads, Not found, Hazards, Bulletins and Extended diagnostic session where they exist. Where two statements disagreed, the newer one with better evidence stays, and the grades are those of `catalogue/signals.yaml`. Run-by-run detail that `DISCOVERIES.md` or a catalogue comment already holds was left out; the dated history is in `DISCOVERIES.md`. No grade changed and nothing new is claimed. The sections that are not about one module (fault codes, tyre pressure sensors by radio, Open questions) are unchanged.
- `AGENTS.md`: a lead that is graded moves to the subject bullet it belongs to.

## 2026-12-30 - Module pages say what we know about each DID

- `tool/p4doip/site/build.py`: each module page has one "Data items" table instead of two. The old list of DIDs that answered called leads and withheld readings "not decoded". Each row gives the DID, its length, what it is, a value where one may be shown, the unit and the status: Confirmed or Provisional for a signal, Known for a DID `catalogue/dids.yaml` names, Unconfirmed for a lead (or a note whose own words call it a lead), Not graded for a DID the project's notes mention. A row taken from a labelled Findings item keeps the label, and one that only says "as" another module gives that module's words with a link. The sentence above the table says that values which identify the car or show where it is are withheld. A lead or note that covers several DIDs in the same words has one row. "Read the lead" and "Read more" link to the Findings item about the DID; other rows link to the notes that name it. The DIDs nothing is known about follow in a folded list, with their lengths. The build fails if a DID that `privacy.py` keeps private has no text.
- `catalogue/dids.yaml`: new optional fields `module`, `private`, `basis` and `known: false`, described in the file's header and checked on load. New names for the part number DIDs, for 12 DIDs on `1011` and for some on other modules. `decode.load_dids` leaves out entries kept to some modules, so `./p4` output changes only in the names it prints.
- The table names the DIDs we know, such as the VIN and part numbers, and says why a value is withheld. Part numbers are shown in full: `catalogue/hardware.yaml` now lists those of every module, also the ones inside longer records, and the output scan accepts only those, each on its own module's page.
- `tool/p4doip/privacy.py`: `./p4 export`, `known` and `strings` now also leave out the values of 22 more readings: the SIM, modem and phone numbers of `1011`, texts with a serial or shaped like one, two buffers that hold unit entries, and part of the VIN on `1C01`. An export made before today with values of `1011`, `1015`, `1023`, `1201`, `1301`, `1344`, `1601`, `1631`, `1637`, `1650`, `1656`, `1691` or `1C01` may hold them. `diff` and the `xscan` summary show such a reading as private. `./p4 events` hides a private code on every module, so it now also hides `D913`, `D917`, `D930` and `D945` on modules where they mean something else. A test keeps this list and `catalogue/dids.yaml` in step.
- `docs/did-identity.md`: the part number formats.

## 2026-12-30 - Position and an odometer copy confirmed from the phone and the app

- `docs/findings.md`, `DISCOVERIES.md`: `1011:FD50` holds the car's position and height (both Confirmed). Values are never published.
- `catalogue/signals.yaml`: `1201:D91B` odometer now Confirmed.
- `catalogue/checks.yaml`: a standing check of `1201:D91B` against the app's odometer.

## 2026-12-30 - Telematics page lists its DIDs

- `tool/p4doip/site/build.py`: the public page for `1011` now lists the DIDs that answered (code and length, never a value), like every other module page. Before, it gave the count only.

## 2026-12-30 - Charger read in the extended session

- `docs/findings.md`, `DISCOVERIES.md`: the result for `1650`, read in full with the scan change below.

## 2026-12-29 - Extended session scan waits for a slow module

- `./p4 xscan` waits up to 5 s for a module that has accepted a change of session but still reads the old one, on the way in and out. Before, it gave up at the first look, as on `1650` on 2026-12-28. What it sends is otherwise the same: `10 03` and `10 01` once each, with more reads of `F186` in between.
- `catalogue/sessions.yaml`: the result of each module's scan next to its entry. The list of modules is unchanged.

## 2026-12-29 - Extended session results written up

- `docs/findings.md`, `DISCOVERIES.md`: what each module answered in the extended diagnostic session, 36 modules read in full since 2026-12-26.

## 2026-12-29 - What the last byte of a fault code means

- `catalogue/dtc-failure-types.yaml` (new): the meaning of a fault code's last byte, per SAE J2012, for 103 of the 105 endings this car uses, with the sources listed in the file.
- `./p4 dtc --names` shows the five-character code, its description (or that none is known, and whether the code is the standard's or the maker's own) and the failure type. With `--json` it adds `sae_code`, `range`, `name` and `failure_type` to each code; plain `--json` and the saved files are unchanged.
- `./p4 doctor` checks the new file, and now fails if it or `catalogue/dtc.yaml` is missing or empty.

## 2026-12-29 - Scan two modules at the same time

- New `./p4 scan A --beside B`: two modules scanned over one connection, each with one read open at a time. Its files are the ones two single scans would have written, plus the other module's name in the run header (`beside`) and its reads in the text of a suspect record. First run on the car the same day, on the two front seats (`docs/findings.md`); follow it with each module's own scan, which reads again the timeouts no earlier scan has settled.
- The scan is now written as steps that the single and the two-module scan both run. `./p4 pairtest` uses the same new code to read two modules (`Lanes` in `tool/p4doip/client.py`); what it sends is unchanged.
- A single scan stopped with Ctrl-C while it checks a module after a fault now finishes the check, and says how many reads it could not record.
- A scan stopped before its next read went out no longer records that DID as `suspect`; only reads that were sent are.
- Ctrl-C while connecting closes the connection, so the gateway takes the next one.

## 2026-12-29 - Test of reading two modules at the same time

- New `./p4 pairtest MODULE:ANSWERS,REFUSED MODULE:ANSWERS,REFUSED` (car-facing, parked): a single-DID read to each of two modules without waiting in between, checked and timed against the same reads one at a time. No scan or watch uses it.
- `docs/findings.md`, `DISCOVERIES.md`: its first result, on the two front seats.

## 2026-12-29 - The second brake unit is off the extended session list

- `catalogue/sessions.yaml`: `1675` removed. It left the extended session by itself and stored two confirmed fault codes; the evidence is in the file, `docs/findings.md` and `DISCOVERIES.md`.

## 2026-12-28 - Speed readings from two drives

- `catalogue/signals.yaml`: six new Provisional signals (`speed_d960`, `speed_da2b`, `wheel_speed_1701_1` to `_4`). `lock_state_d960` lists the values the byte takes on a drive.
- `catalogue/checks.yaml`: the checks for `1701:D941` and `1201:DA2B` name their new signals.

## 2026-12-28 - Tyre sensor radio message, bytes 6 to 8

- `docs/findings.md`: what bytes 6 to 8 of the tyre sensors' radio message hold. The tyre pressure open question now says that four modules were read in full while driving on 2026-12-24.

## 2026-12-28 - Two chimes when the driver has something to do

- `scripts/announce/phrases.txt`: a leading `!` marks a line that asks for an action. It gets two chimes, then the group, then the task. First two: the cooling group (climate off) and the power limit group (pulls and firm stops).
- `scripts/announce.sh`: such a line waits up to 20 s for one already playing; other lines are still dropped. Its log says when the car player fell back to the laptop speaker. Recordings may now last 12 s.
- `scripts/prompts.sh`: waits up to 35 s for another voice (was 15 s), and sets its own limit on the shared car player.

## 2026-12-28 - Wiper button is on the lighting stalk

- `docs/findings.md`: the `1633` note no longer puts the wiper button on the gear stalk.

## 2026-12-28 - Open questions holds only what is open

- `docs/findings.md`: answered items are out of Open questions (wheel speeds, yaw rate, wiper setting and washer, charge port cover, Steering Feel, drive mode, door locks); each is under its module.
- `scripts/rules-check.py`: fails when an item there says it was found, Confirmed or C. It runs before every push and in `scripts/release.sh`.

## 2026-12-28 - Release 2026.12.28

- Public site: the Help wanted page no longer lists a queued check whose signal is already Confirmed.
- Catalogue: three new Provisional signals (`1635:EF63`, `D110` on the four doors, `1C01:D128`) from the reference sweep of the signals Confirmed on 2026-12-27.
- `README.md`: the examples for several DIDs in one request name no module, and say not to use such requests on `1344`.

## 2026-12-28 - First scaling and DoIP status requests: results written down

- `AGENTS.md`, `README.md`: `./p4 powermode` and `./p4 scaling` have each been sent to a car once; the results replace "never yet sent". No runner, job or script calls either.
- `docs/findings.md`, `DISCOVERIES.md`: the gateway's answers to the two DoIP status requests, and `1212`'s refusal of the scaling read.

## 2026-12-28 - Extended-session list: the other 30 modules

- `catalogue/sessions.yaml`: 30 more modules may be asked for the extended diagnostic session by `./p4 xscan`, on the owner's word of 2026-12-27: `1A01`, `1201`, `1202` and the 13 others that remained, then the 14 safety-related ones by name (brakes, steering, airbags, the high-voltage battery, the motors, the gateway). `1A30` is listed again, this time for the full range. Only the driver assistance computer (`1301`) is not listed, and it never can be.
- The in-car laptop used this list on the night of 2026-12-27; the result of each first try is still to be written next to its entry.
- `tool/tests/test_sessions.py`: the "not listed" cases use an address no module has, since `1301` is now the only module left off the list.

## 2026-12-28 - Watch suites from the open questions

- New `scripts/suite-plan.py`: lists the queued checks, Provisional signals and leads with what the logs hold for each (no look yet, open, has its drives, still on drives, needs the owner's yes), packs the open ones into suites at 24 reads a second, and scores a runner's suites by the pairs each question would get on past drives.
- `scripts/suite-choice.sh`: a runner can let its rotation go on from one drive to the next (`ROT_FILE`; the suite not run for the longest time is next, counted in turns and not by the clock; a watch stopped before two minutes and before half its length keeps its turn), give the home zone and low speed their own lists (`ROT_HOME`, `ROT_SLOW`) and set suite lengths (`SUITE_LENS`). Without them it chooses as before. Past drives reached a median of two places of the rotation, and each started it again.
- `scripts/suite-replay.py`, `scripts/suite-replay.sh`: the replay follows such a rotation, from the drive plan in the log.
- `scripts/announce/phrases.txt`: lines for three new watch groups.
- Not yet deployed to the car.

## 2026-12-28 - Spoken lines for rare states

- `scripts/announce/phrases.txt`: seven lines for recordings of states the car is seldom in (low battery, cold and hot weather, motorway speed, a fast charge, a key card unlock, new software).
- Nothing uses them yet: the recorder's table of rare states is not switched on or deployed.

## 2026-12-28 - A job queue step for the runner, and the queue on the Now page

- `scripts/suite-choice.sh`: `next_step` asks a runner's `queue_due` first at every gate, parked and moving, and answers `queue` when it says yes; a runner without that function chooses as before. The queue itself (which job, its conditions, its stop rule) is the runner's and not part of this repository.
- `scripts/suite-replay.py`, `scripts/suite-replay.sh`: the replay follows the step (`queue: start` lines in `unattended.log`, a `queue=` field on a gate line).
- `web/server.py`, `web/now.html`: `/now.json` has a `queue` part, read from `local/sup/queue.json`, and the page a list for it: jobs running, waiting and for what, held, the recorder's own scan slots left and the last jobs ended. Older than 10 minutes is marked; without the file the page is as before; a damaged file is named on the page.
- `scripts/announce/phrases.txt`: three lines for queued jobs (a snapshot of one module while moving, one pass of refused readings, a snapshot set).
- Not yet deployed to the car.

## 2026-12-28 - Drive and charge tables

- New offline command `./p4 trips` (`tool/p4doip/trips.py`): a row per drive and per charge over all run days, and the capacity from current summed between two charge levels, fitted on some charges and checked on the others. Figures come from Confirmed signals only; the power limit and the pack temperatures have none and are marked.
- The status site's Charge page shows the same tables (rebuild the `p4-web` image, and mount `/etc/localtime` as the README shows for local times). Its line saying that the pack current and voltage were not confirmed was out of date.
- `P4_INDEX` puts the loader's index somewhere else than `local/index/`, for a read-only project, where the tool runs directly (the status site); `./p4` does not pass it on. A file there that is not an index is left alone.

## 2026-12-28 - Census of the uncatalogued DIDs

- New offline command `./p4 census` (`tool/p4doip/census.py`): for every answering DID that is not in the catalogue, the reads, the values, the bytes that move, its class, the car states it has and has not been read in, and the Confirmed signal it follows. It writes a ranked list to `local/census.md` and a table to `local/census.tsv`.
- A number has to fit a signal better than the same signal shifted by 1 and 5 minutes, compared over the same moments, so two readings that only drift the same way are listed as a trend. A switch has to share far more changes with it than chance gives.
- Catalogue: 14 new signals (2 Confirmed, 12 Provisional) and a check of the second odometer against the app.

## 2026-12-28 - Scan ladder: scaling read, DoIP status requests, snapshot check for the extended-session scan

Nothing here has been sent to a car yet.

- `tool/p4doip/client.py`: service `24` (ReadScalingDataByIdentifier) joins the reads the guard allows, with exactly one DID a request. A hazard on a DID (block, caution, broadcast address) now covers a scaling read of it as it covers a `22` read; a reply about another DID is not taken as the answer.
- New `./p4 scaling MODULE DID...`: parked only, the module's fault codes before and after, hazards, suspects and identifier DIDs left out, one request per DID, a suspect record if the module goes silent. Answers in `runs/<date>/scaling-<module>.jsonl`.
- New `tool/p4doip/doipudp.py` and `./p4 powermode`: DoIP's power mode and entity status requests over UDP, with their own allowed list (those two, no payload, one address, never a broadcast). A vehicle announcement, which holds the VIN, is never asked for and is dropped unread if one arrives.
- `./p4 xscan`: `--snapshot-check` reads the module's known DIDs before and after (identifier DIDs left out), and that comparison is the check where the stored fault code list did not come before the scan, so a module without a readable list can be scanned; a line `checks on leaving:` says what was compared, also when the scan was stopped; `--twin MODULE` reads the fault codes of the same unit's other address before and after. Without the options the checks are as before, except that a stored list missing after the scan is asked for twice more before it counts, and the `checks on leaving:` line is always printed.
- `scripts/suite-choice.sh`: the stop rule of the slow driver assistance reads as `mobw_missed` and `mobw_answered` (the same four unanswered twice running ends them; one miss no longer does). Not yet deployed to the car.
- `tool/p4doip/sim.py`: scaling answers, modules without fault code service, and the two UDP status requests.
- `AGENTS.md`: neither new kind of request is run or suggested until the owner has seen it and its first result is written down.

## 2026-12-28 - Several DIDs in one request: reply matching, a test command and a watch flag

- `tool/p4doip/client.py`: a reply to a request for several DIDs is taken when it opens with any DID of the request. Only the first was accepted, so a module that left a refused first DID out of its reply (as ISO 14229-1 has it) looked like a timeout. A single read still takes only its own DID. New `split_reply` cuts such a reply by known value lengths and gives nothing unless it fits exactly.
- New `./p4 multitest MODULE[:DID,DID]` (car-facing, parked, one module): requests of 2, 4, 8 and 16 DIDs, each with single reads of the same DIDs before and after it; reports DIDs per second against single reads and stops at the first refusal, missing answer, misfit, left-out DID, differing value or failed single read. Not yet run on the car.
- `./p4 watch --multi N`: up to N DIDs of a module in one request, with a fall back to single reads for any reply that is refused, missing, does not fit or leaves a DID out, and for caution, identifier and private DIDs always. A request that got no answer or cost the connection, or that the module refused or answered unusably and then followed with any silence, is not sent to that module again in the watch. Off by default. Its pass lines end `, N requests` (`analysis.Pass.requests`), and every request that was not used is a `multi:` line in the log, which every reader leaves out (`analysis.NOTE`).
- `tool/p4doip/sim.py`: requests for several DIDs follow scripted values, refusals and the session, and a module can be given a limit of DIDs per request (NRC 13) or of reply length (NRC 14), leave refused DIDs out, not answer such requests (for good, or for the next few requests), fall silent or drop the connection at one, answer late, refuse a DID or give it another value only next to others. A knockout or ignored DID acts anywhere in a request.

## 2026-12-28 - The repeated analyses as commands

- New offline commands `./p4 pair`, `./p4 copies`, `./p4 findseries` and `./p4 refsweep` (`tool/p4doip/relate.py`), in place of scripts written anew for each analysis. They say how much of their input could not be judged or used.
- Compared with the past scripts on the same frozen runs:
  - `pair`: the same 31, 47 and 40 snapshot pairs and ratios, plus 203 and 38 watch passes the old script could not read.
  - `copies`: the same three copies of the cell charge readings, equal in the same 35 of 47 snapshots.
  - `findseries`: 187 of 192 old hits; the other five lie just over the limit now that the error is taken against the range of the series.
  - `refsweep`, changes in common: the counts are the same, but 180 of 245 old hits are dropped. They lay just over the limit of five times the expected number, which is now about 1.3 times larger because the other DID's place later in the same pass counts too. 21 are new, read in the same pass more than 2 s apart, such as the odometer copies on `1675` and `1676`.
  - `refsweep`, rank correlations: passes and snapshots are judged apart, and in snapshots a DID needs six different values (764 dropped).

## 2026-12-28 - One loader for watch logs, snapshots, scans and marks

- `tool/p4doip/loader.py`: `loader.Archive` gives every analysis the same readings: failed reads end a value, nothing is carried over a new watch or through time without polling, bare stamps roll over at midnight, noisy lines count, private DIDs are dropped, a copy of a log counts once. In logs with pass lines a resumed watch is known again at its first pass line, and two readings are paired pass by pass. Built on `analysis.readings` and `sources.Runs`. One fixture per case in `tool/tests/data/loader/`. On all watch logs (1,599) it gives the same readings and polling times as the readers of `crosscheck`, and the same values as the files for all snapshots.
- What it read is kept in `local/index/runs.sqlite`; a file is read again when it changes or could not be opened, everything when the reading code changes.
- `privacy.identifier_key` is the one test for a DID whose values are never read out (it was in `cli.py`, and a second time in `ledger.py`).
- `AGENTS.md`: analysis scripts read `runs/` through the loader.

## 2026-12-28 - Writing rules checked by a script

- New `scripts/rules-check.py`, run by `scripts/prepublish-check.sh` (so also in CI): the rules of `AGENTS.md` that a script can check, on the git index. Waiting words ("not checked yet", "a second day") and short dates in `catalogue/`, `docs/` and `DISCOVERIES.md`; a signal or hazard changed since the last release without its bullet in the unreleased entry, or still a lead there; a grade in brackets in `docs/` that is not the catalogue's; the layout of the unreleased entry; a catalogued reading called a lead in `catalogue/checks.yaml`; an ask left in `NEXT.md` for a signal the push grades C, where that file exists; the Pages workflow's permissions and pins.
- `scripts/prepublish-check.sh` also refuses a tracked `CLAUDE.local.md` or `.claude/settings.local.json`.
- Found by it and corrected: `docs/findings.md` still had three Confirmed signals as Provisional (`1635:0343`, `1650:EE00`, `1675:D941`); four "not checked yet" caveats now give the data or the step that is missing.
- `OWNER.md`: new runs start from the arrival report this PC makes by itself.

## 2026-12-28 - Survey of the fault code requests not used so far

- `./p4 dtc --survey` (`tool/p4doip/survey.py`), parked only: asks a module for counts, narrower lists, first and latest codes, counters, freeze frames and extended data (service `19`). It compares the fault codes before and after, and skips a module that gives no list to compare. Three requests in a row without an answer end that module; a silent module, a dropped connection (the request is not repeated), a gear other than P, or lists that are gone or changed by more than a new cycle ends the run. `--frames` leaves out a freeze frame whose request dropped the connection. Not yet run on the car.

## 2026-12-27 - The Now page shows the in-car laptop's state

- `web/server.py`, `web/now.html`: `/now.json` has a `laptop` part, read from `local/sup/heartbeat.json`, and the page a row of tiles for it: job and expected end, recording or not, car awake, last pull, laptop battery and mains, disk, Bluetooth, radio receiver, and whether its reports reach Home Assistant. Older than 10 minutes is marked. Without the file the page is as before; a damaged file is named on the page. The program that writes the file is not part of this repository.

## 2026-12-27 - Ledger of marked tests

- New `./p4 ledger [WORD|MODULE:DID ...]` (offline): every marked test with its marks, the DIDs polled, each one's changes per direction at the steps, and the step a candidate still lacks. `--now` does this for the test under way.
- `./p4 crosscheck` and the ledger: session log lines before the first mark that is in `marks.jsonl` get the first run day's date when only that fits, and a line whose text opens with a date between its neighbours' gets that date.
- `./p4 import-legacy`: also converts the poll logs of 2026-11-10 into watch logs.
- `OWNER.md`: the ledger is the first step before a hands-on test is proposed, and `--now` the count after each step.

## 2026-12-27 - Watch logs: millisecond stamps and a line per pass

- `./p4 watch` and the watch after a sweep slot stamp every log line to the millisecond and write a line after each finished pass, in the log only: `pass 12: 0.412s, 10 answered, 0 failed` (number in that watch, seconds its reads took, reads that gave a value, reads refused or not answered). A pass cut short by a lost connection gets none. Which lines belong to one pass, and whether a DID was read at all at a given time, no longer have to be worked out from whole-second stamps. The screen output has the new stamps and no pass lines. Marks, scan and hazard records keep whole-second stamps.
- Every reader takes both forms and gives the same result for the same recording: `changes`, `correlate`, `events`, `timein`, `stepsize`, `crosscheck`, `report`, the private status site (`web/gen.py`, `web/server.py`) and `scripts/prompts.sh`. They read stamps to the whole second and leave pass lines out; `analysis.readings` gives the pass lines (`stats["passes"]`) and, with `exact=True`, the millisecond times to a reader that asks. Proved by `tool/tests/test_watch_format.py` on one made-up recording kept in both forms (`tool/tests/data/watch-format/`) and on the drive log of the crosscheck tests, and by running every `expect` case of `tool/tests/prompts_cases.sh` in both forms.
- `./p4 watch` with every DID taken out by `--hide` stops with "nothing left to watch"; it used to read nothing in a loop.
- One difference that is meant: what goes by the age of the log file now moves with every pass. In `scripts/prompts.sh` a list with `expect` pauses when the watch log has not been written for a minute; a watch that is reading quiet values no longer looks stopped. A minute of passes with no read answered counts as that silence (timed from the lines, so it also counts when it ended before the step did), such a pass does not end one, and a list is refused when the log's last line is a pass with no answer. On the private status site the watch's age and the "no active watch" text follow the last pass, not the last change.

## 2026-12-27 - Fault codes over time

- `./p4 dtclog` (`tool/p4doip/faults.py`): a timeline per module and code from every fault code list in `runs/`, `./p4 xscan`'s lists before and after a scan included. Changes that only a new cycle makes (bits 40, 10 and 02) are counted apart from real ones. Codes are dated from their freeze frames; the car's clock is matched to real time from the `DD00` values in watches and scans, and a date that falls where that clock stopped is given as a range.
- `./p4 dtc`: `--frames` reads the freeze frames still missing, `--extended DTC` the extended data records (`19 06`), and `--freeze` takes several codes. A freeze frame record now names its code when there is no answer.
- `tool/p4doip/client.py`: a late reply about one fault code is no longer taken as the answer about the next.
- `tool/p4doip/sim.py`: chosen stored lists, extended data records, and modules or codes that do not answer.
- `scripts/suite-choice.sh`: a fault code read at the first gate in Park after each drive and once a day, for a runner that sets `FAULTS_FILE`; the replay follows it. Not yet deployed to the car.

## 2026-12-27 - The unattended runner's suite choice is tested

- `scripts/suite-choice.sh`: the runner's decisions at each gate (Park, charging, zones, speed bands, tyre snapshot and slow `1301` reads), taken out of the untracked runner with no change in what they decide, for it to source. No positions or watch lists in it. The runner in the car still has its own copy until the version that sources this is deployed.
- `scripts/suite-replay.py`, `scripts/suite-replay.sh`: replay `runs/` through it. All 150 suite choices and 705 other decisions (scans, charge watches, tyre snapshots, slow `1301` reads and the length of each watch run) logged from 2026-12-14 19:24, when the present rules began, to the end of 2026-12-26 are reproduced, and so is every one on 2026-12-27 so far; 218 earlier choices followed older rules and are not compared. Which scan slot comes next is not replayed, only that a scan was due.
- The drive plan check also fails when one of the two zone positions is missing or malformed.
- `tool/tests/test_suite_choice.py`: eight past drives as fixtures, plus the limits of each rule. In the fixtures the positions, clock, zone cut lengths and speeds over 110 km/h are made up, and no drive touches both zones.

## 2026-12-27 - App and charger values without a token, and on/off states

- `./p4 outside FILE...` (`scripts/outside-export.py --history`): saves app and charger values from the history results a session's Home Assistant connector returned, so no access token is needed.
- `scripts/outside-export.py`: also saves on/off series (for example locked, climate on, plugged in, charging) from a `{entity_id, on, off}` line in `local/outside.yaml`, as 1 and 0 with the unit `on/off`. Before, they were saved as gaps. Of several states in one second the last now counts. Its last message now says "no usable history".
- `AGENTS.md`: the app's state changes count as dated steps (owner 2026-12-27). `./p4 crosscheck` refuses a check against an on/off series that allows a mismatch.

## 2026-12-27 - Grade changes from marked steps and the app

- `catalogue/signals.yaml`: P to C: `odometer` (all 38 modules), `displayed_soc_fine`, `cell_max_v`, `cell_min_v`, `cell_v_mean`, `pilot_level` and `pilot_frequency` (`1650` and `1656`), `climate_rise_4a31` and `climate_rise_4a33` (for following climate; the degree scale stays P). `supply_v_dd02_1001` and `supply_v_dd02_1a01` split out of the shared `DD02` entries as C. `ac_supply_voltage` stays P, with the reason.
- `docs/findings.md`: the same, and the four `1637` leads of release 2026.12.27 (`E358`, `EE9C`, `EE9D`, `EE9E`), which were missing. New leads from the reference sweep: `1A01:4123` and `220A` on the three seat modules.
- `tool/tests/test_catalogue.py`: a Confirmed odometer no longer requires its module to be marked confirmed: it reads the same on all 38 modules and does not identify any.

## 2026-12-27 - Mark times on Ubuntu 26.04

- `scripts/prompts.sh`: marks made in the first tenth of a second were written up to 0.9 s late where `date` is the version shipped with Ubuntu 26.04. Systems with GNU `date` were not affected.

## 2026-12-27 - A page per module on the public site

- `tool/p4doip/site/build.py`: `module-<address>.html` for every catalogued module, linked from Modules: name and role, reads to avoid, signals, its Findings section and the DIDs that answered (code and length, never a value; `1011` gives the count only). Each has a Markdown copy and a line in `llms.txt`. The build now reads `docs/did-map.csv` and fails if its counts differ from `docs/coverage.csv`, or if a Findings heading names a module in any form but `1A01 Name`.
- `catalogue/modules.yaml`: the roles of `1637` and `1A29` were cut short at a comma; now quoted.

## 2026-12-27 - Crosscheck uses every source

- `./p4 crosscheck`: new Marked steps section. It counts each Provisional signal's changes after marked actions over all run days and proposes those that followed two or more marks in both directions, and names those it could not test; a change counts only when the DID was being polled at the mark, once however many logs saw it, and a signal watched for less than 300 s without marks is listed as not judged; numbers that drift are judged against windows away from any mark.
- `./p4 crosscheck`: a check can compare a DID with an outside measure (`b: {outside: "app.odometer", unit: "km"}`, kinds `linear` and the new `equal`), read from `runs/<date>/outside.jsonl`. Pairs from snapshots and scans are listed apart from the watch pairs. A value in another unit is listed under Gaps, not compared. A Sources section shows what was used, what could not be read, what is absent on the new days and which files are not used.
- `scripts/outside-export.py`: saves the app's and charger's values from Home Assistant into `outside.jsonl`, with a gap where it had none. Run it at least weekly.
- `catalogue/checks.yaml`: new checks of the odometer, displayed state of charge and outside temperature against the app.
- `tool/p4doip/sources.py` holds the new readers; logs, scans and snapshots are read in up to 8 processes.

## 2026-12-27 - Drives, key and part numbers

- `catalogue/signals.yaml`: `rear_door_lock_4019` removed (not the lock); `lock_state_d960` P to C; new P `vehicle_speed_doors`.
- `catalogue/modules.yaml`, `catalogue/hardware.yaml`, `docs/siblings.md`: module roles and parts checked against used-part listings.

## 2026-12-27 - Key card

- `catalogue/hardware.yaml`, `docs/findings.md`: the key card's chip and application.

## 2026-12-26 - Extended diagnostic session scan

- `./p4 xscan MODULE`: scans one module in the extended diagnostic session and lists the DIDs that answer only there. This is the tool's one request that is not a read (`10 03`, and `10 01` to return). Parked only; fault codes saved before and after; the session is checked after every 100 DIDs; results in `runs/<date>/ext-<module>.jsonl`, outside the DID map.
- `catalogue/sessions.yaml`: the modules it may be used on (listed in the file with the result of each first try; `1A30` was tried and taken off). `tool/p4doip/sessions.py` holds the never-list, for modules that proved dangerous or unreliable: only the driver assistance computer (`1301`).
- `tool/p4doip/client.py`: session requests have their own check and cannot pass the ordinary read path or reach a broadcast address.

## 2026-12-26 - Belts, seats and bonnet graded

- `catalogue/signals.yaml`: new C on `1C01` (five belts with their second copies and the raw driver's buckle, four seats with a combined copy, which door is open, which side) and on `1A01` (`4105` doors, bonnet and tailgate, `any_door_open_43d6`, which also shows shut and locked); new P `driver_away_42f9`, and `key_in_range_d965`, `key_in_range_d976` and `lock_state_d960` on `1023`. `bonnet_ajar` P to C.
- `catalogue/modules.yaml`, `docs/modules.md`: `1C01` (airbags) confirmed.

## 2026-12-26 - Spoken test steps

- `scripts/prompts.sh`: speaks a list of test steps and marks the time of each "now". `expect` moves on as soon as a named reading changes in the watch log; the hold is then only the fallback, and a missed change is said and marked. Tests in `tool/tests/test_prompts.py`. A change first seen after the watch lost the car is marked "do not count".
- `scripts/prompts/`: step lists for the belt and seat test and the steering wheel buttons, and a player for the car's speakers over Bluetooth with the laptop speaker as fallback.
- `scripts/prompts-render.sh`: makes the recordings, louder than the announcements, with the same voice.

## 2026-12-26 - Spoken announcements

- `scripts/announce.sh`: plays a recorded line after a chime, offline. It returns at once and always exits 0, so a recording never waits for it. Nothing calls it yet.
- `scripts/announce-render.sh`, `scripts/announce/`: make the recordings from `phrases.txt` with Piper. Sound files and the voice stay in `local/`, never in git.

## 2026-12-26 - Day test on the wallbox graded

- `catalogue/signals.yaml`: 69 new entries, 65 of them C: charging and climate values on `1601`, `displayed_soc_2050`, `cell_soc_avg_2049`, `pack_current_e3a2`, `lv_load_current`, `lv_spare_power`, seat heater temperatures and rear door lock copies.
- P to C: `pack_voltage_e3a1`, `energy_left`, `energy_left_e4a2`, `energy_charged`, `charge_left_49f7`, `charge_to_full_49f6`, the five cell level copies, `charger_loop_temp`, `heat_pump_pressure_low_d281` and `heat_pump_pressure_high_d281`.

## 2026-12-25 - Speed, pressure and voltage copies

- `catalogue/signals.yaml`: new P `speed_e406`, `speed_e467`, `speed_e468`, `speed_e47c`, `speed_ef10`, `speeds_ef11`, `wheel_speeds_d3a3`, `heat_pump_pressure_low_d281`, `heat_pump_pressure_high_d281`, `charger_dc_voltage_d39f`, `drive_loop_temp_ee22` and `traction_follow_e304`.
- `catalogue/dtc.yaml`: generic descriptions per SAE J2012 for 832 fault codes the modules support, so `./p4 dtc --names` labels them.

## 2026-12-24 - Cooling loop and heat pump readings

- `catalogue/signals.yaml`: new P `heat_pump_temp_4a28`, `heat_pump_temp_4a30`, `heat_pump_temp_4a32`, `drive_loop_temp`, `drive_loop_temp_ee20`, `drive_unit_loop_temp`, `charger_loop_temp` and `battery_loop_temp`. `climate_rise_4a31` and `climate_rise_4a33` gain a °C scale and `climate_follow_4a29` a kPa unit; names corrected, ids and grades kept.
- `catalogue/signals.yaml`, after the 2026-12-24 drives: new P `motor_loop_level_413a`, `loop_valve_988d` and `drive_unit_inner_temp`; more evidence for `steering_feel` value `07`.
- `catalogue/checks.yaml`: queued `da2b-1201-road-speed`.

## 2026-12-23 - Service day counter

- `catalogue/signals.yaml`: `service_day_counter` (`1201:DA1F`, C).

## 2026-12-23 - Public site: Markdown copy of every page, llms.txt and Use with AI

- Every page has a Markdown copy (`<page>.md`) with a `Copy page for AI` button and a `View as Markdown` link; each module on Findings has its own copy button. The converter is `tool/p4doip/site/to_markdown.py`.
- `llms.txt` lists every page and the raw data files. `ai.html` (Use with AI) has three starter prompts.
- Findings and Help wanted: sub-bullets stay under their bullet. They were flattened, so leads written as sub-bullets stood beside the facts without their Unconfirmed mark. Three leads with other labels are now marked too, and the build fails if a bullet in `docs/findings.md` would be flattened.
- The output scan also looks for identifiers and dates split by Markdown marks.
- `./p4 crosscheck`: the report's note on the Confirmed rule no longer names `local/session-log.md`.

## 2026-12-23 - Agent instructions: contributor rules by default

- `AGENTS.md` opens with rules for a contributor's agent (work offline, the person runs every car command, nothing from `runs/`), then the shared rules, which no longer assume Home Assistant, a wallbox link or an in-car laptop.
- `OWNER.md` (new) holds the maintainer's working rules. Only a git-ignored `CLAUDE.local.md` loads it.
- `docs/site-ai-design.md`, `docs/site-ai-plan.md`: the design and plan for this and for the site's Markdown copies.

## 2026-12-23 - Public site: scan bars removed

- Start here, Modules and Help wanted: the "tried" bars, all at 100%, are replaced by one sentence built from `docs/coverage.csv`. It names any module not fully scanned; blocked reads do not count as missing.

## 2026-12-23 - Signals from the unplugged night test and climate cycles

- `catalogue/signals.yaml`: new and regraded signals listed in the 2026.12.23 entry of `DISCOVERIES.md`. `cdd_level_fd40` keeps its id and now reads in amps (x 0.1); the four seat heater output names no longer say 100 at every level.
- `catalogue/dtc.yaml`: first two entries, the battery module codes from Polestar bulletin TJ 37772.
- `catalogue/hardware.yaml` and `docs/findings.md`: the tyre pressure sensors, their radio format and likely part numbers.

## 2026-12-22 - Signals from the driver's seat tests and the reference sweep

- `catalogue/signals.yaml`: new and regraded signals listed in the 2026.12.22 entry of `DISCOVERIES.md`. `stalk_push_d920` and `stalk_hold_da02` keep their ids; their names and values now say push towards N or D.

## 2026-12-21 - Checks no longer wait for days

- `./p4 crosscheck`: `min_days` is gone from every bar in `catalogue/checks.yaml`. A bar is met when at least one day meets it, no day with enough pairs fails and the overall fit passes.
- `./p4 crosscheck`: a DID that stays constant gives no verdict at any scale (rounding could score it as a failure), and a new day too thin to judge no longer proposes a catalogue change.
- `catalogue/checks.yaml`: `eeb8-pack-voltage`, `front-motor-1631-zero` and `supply-1a01-402a-rail` closed: their signals are Confirmed and each bar is met.

## 2026-12-21 - Leads check

- Public site build: fails when a `docs/findings.md` Leads bullet's subject opens with a catalogued signal id, alone or first in brackets (a graded signal left as a lead shows as Unconfirmed and on Help wanted); limits in `AGENTS.md`.
- `docs/findings.md`: `matrix_segments` (`1BB3:7022`, C since 2026-12-07), `cell_group_voltages`/`pack_temperatures` (`1635`, P) and `ac_supply_voltage` (`1650:EE12`, P) moved out of the Leads lists.
- `AGENTS.md`: a grade change updates every record; the release check includes Help wanted.

## 2026-12-21 - A second owner's results (issue #2)

- Correction after the release: `right_door_temp_raw` (`4196`) removed from the catalogue; both cars' evidence is a correlation with a Provisional reference, so it is a lead.
- `catalogue/signals.yaml`: new C `pilot_assist_state`, `pilot_assist_active_e451`, `pilot_assist_request` (`1601`) and `pilot_assist_psc` (`1670`/`1676` `D906`); new P `steering_feel` (`330A`), `accelerator_pedal` (`1601:D3A5` byte 2), `battery_health_2051`, `battery_health_da03`, `battery_health_obd` (`1635:F4B2`, US-spec only), `displayed_soc_obd` (`1635:F45B`). Graded from the US-spec owner's tests with this car's data noted; the header says grades can rest on another owner's report.
- Signals may carry `other_car: "<car>, <source>"` for a DID that answers only on another owner's car; the did-map tests skip those and check they really do not answer here.
- Signals may carry `tested_on: "<car>, <source>"` when the grade rests on another owner's tests. The public site labels both in the signal's name (signals page, Provisional list), and Help wanted and the Modules page leave `other_car` signals out of this car's counts. A signal takes one of the two keys, not both.
- Public site: the start page no longer says everything comes from one car, and Help wanted says another owner's marked test counts towards the grade.
- `catalogue/checks.yaml`: queue `1A12:4196` against outside temperature.
- `AGENTS.md`: the catalogue is shared by every car; other owners' marked tests are graded under the same rules.
- `docs/findings.md`: the checks against this car and the US car's `EE24` values.

## 2026-12-20 - Help wanted page, reference sweep

- Public site: new Help wanted page (undecoded data items per module, unidentified modules, Provisional signals, leads and not-found items from `docs/findings.md`, its open questions and the `catalogue/checks.yaml` checks). The builder now refuses a duplicate module or an unknown module status in `catalogue/modules.yaml`, and validates `checks.yaml` through `crosscheck.load_checks`.
- `README.md`: the Public site section moved to the top; "The data" is a heading.
- `AGENTS.md`: reference sweep before any release or signal push.
- `catalogue/signals.yaml`: new P `pack_voltage_2` (`1635:4803`) and `ac_charging_ee28`, `_ee2a`, `_ee2f`, `_ee30` (`1650`), from the reference sweep.
- `docs/findings.md`: the sweep's entries and leads (`1601:4A28`, `1650:D211`) and the `EE32` per-byte reading.

## 2026-12-20 - Climate air routing, vents, mirror defrost, V2L

- `catalogue/signals.yaml`: from the 2026-12-20 owner-in-car tests, new C entries for the front air distribution flaps (`front_distribution_driver`, `front_distribution_passenger` and their `980A` second readings), the recirculation flap (`recirc_flap`, `recirc_flap_2`), `front_climate_mode` and `rear_climate_on` (`D922`), seven face vent positions (`vent_*`, `D961` P) and eight P vent movement counts; `mirror_defrost_4219`/`_421a` (C) and `_421e`/`_4443`/`_4446` (P); `ac_inlet_voltage` (`1650:EE18`, C). `ac_supply_voltage` (`EE12`) renamed (id kept, unit dropped). `charge_state` gains `07` (seen once), `inlet_leds` relabels `00000100`, and `ac_charge_power`, `charge_cable_lock`, `charge_current_ee19`, `climate_running` and the front temperature flaps gain evidence.
- `catalogue/signals.yaml`: new P `drive_unit_pack_voltage` (`1631`/`1637` `EEB8`) from a reanalysis of the logs.
- `catalogue/checks.yaml`: new check `eeb8-pack-voltage`.
- `docs/findings.md`: V2L, mirror defrost, air routing and modes, face vents, the `EEB8` signal and new leads (`1A01` counters, `42EF`/`EFAD` flicker).

## 2026-12-19 - Power modes

- New `./p4 events DID` (offline): one DID's changes on every module from all watch logs (`CHANGE` lines, and `MUTED after` lines, which stand in for the change that muted a key), grouped into car-wide events (a change with the same old -> new within `--gap` seconds, default 10, of that event's latest change joins it unless its module is already in it; a change with identical stamps in two logs counts once, with the widest window when the copies disagree, as does every counted line; repeats within one log each count), each with the marks (`marks.jsonl` and `*-marks.jsonl`, each once) from `--window` seconds (120) before its start, or the start of its window, to `--window` seconds after its latest change, and their offsets; at most 10 marks per event in the text, all in `--json`. Changes with no exact time are listed from a lower bound on the DID's last good read (the later of its own last line and the gap, `ERROR` or run end less one pass, reads per pass × (1 s timeout + 2 s drain) plus 2 s; response-pending replies can stretch a pass past this): a value after a `no response`/`NACK` gap that differs from the one before, a change in the first pass after a reconnect (until any key logs its second line, or the bound if sooner; `--interval` is not in the log, so a non-zero interval starts windows late), and a value that differs between watch runs (each run against the module's latest earlier run with a value, across all logs and days: listed within one log, counted and listed with `--between-logs` across logs). Such a change is dropped when the exact changes of the module in its window form one unbroken chain from its old value to its new one. Other gap lines are counted; `noisy` and `baseline-noise` lines are counted and their modules named. A DID private on any module, or carrying a serial (`ED20`, `EDA0`, `F13F`), shows `[hidden]` values on every module; a value the identifier mask would change, or whose text (ASCII, UTF-16 or hex-wrapped) holds an identifier, shows as `[number hidden]`, counted. Bare `HH:MM:SS` stamps are taken as UTC (right while the UK is on GMT), with a note. With no events it says why. `--date` (repeatable or a comma list; matched in UTC, reading the folders either side and older ones too, as a watch writes into its start day's folder through any number of midnights), `--module`, `--json`. Replaces a local analysis script used for the power mode work. `crosscheck.watch_log_paths` now lists a day's watch logs for both readers.
- `catalogue/signals.yaml`: `power_mode` values relabelled from parked/awake to what locking and unlocking showed, with the evidence from a reanalysis of every watch (stays P: what moves 01 to 02 and the switch-off are untested). New P entries `minutes_mode_01`, `minutes_mode_02`, `minutes_mode_0d` (`1A01:430F`).
- `catalogue/signals.yaml`: from two parked climate watches, new `climate_rise_4a33` (P, renamed after the second watch) and `twelve_v_follow_413a` (P, then C once the second watch held power mode steady for one fall and one rise); `climate_follow_4a29` renamed (stays C).
- `docs/findings.md`: the 2026-12-19 climate signals and leads.
- `catalogue/signals.yaml`, `docs/findings.md`: a third parked climate watch. `twelve_v_follow_413a` evidence now has two falls and two rises with power mode watched. New P `climate_rise_4a31` (moved up from a lead). `climate_rise_4a33` and `power_mode` gain evidence; the `4A28` and `42EF` leads are updated; new lead `EEB8` on both drive units.
- `docs/findings.md`: power mode wording, the `430F` counters, an `E500` lead and `D134`/`41F8`/`4231`/`4232` not found.

## 2026-12-18 - Offline analysis: `timein`, `stepsize`, `similar --identity`

- New `./p4 timein MOD:DID --by MOD:DID[,MOD:DID]` (offline): seconds each value of one DID was current, split by the state of the others, from the change-only watch logs. A value counts from its line to the DID's next line, the next stop of polling (an `ERROR` line, or the last line before a new watch was appended to the file; a new watch after an `ERROR` is told from a reconnect by its reads per pass and its first-pass lines, and starts with no values), any line of the log moving the clock, and times with a UTC offset counted in UTC so a clock change neither adds nor drops an hour or the last line of the log; a failed read moves the time to `unknown` rows; logs lacking one of the DIDs are skipped and counted. `--bands MOD:DID=EDGES` with `--scale MOD:DID=FACTOR` and `--signed MOD:DID` puts a numeric DID into ranges; `--date`, `--since` (default: every run day); `--json`. It reports the seconds not counted (polling stopped, before every DID had a value, after a watch restart), lines stamped earlier than the one before, lines not understood, and any single stretch longer than `--max-hold` (600 s; flagged, still counted).
- New `./p4 stepsize MOD:DID...` (offline): per DID the lines used and skipped (failed reads, short replies, `--skip` sentinels), distinct values, lines at zero, smallest non-zero values, common step and the non-zero values below `--floor`. `--signed`, `--byte N --bytes N`, `--date`, `--since`, `--json`. Replies of mixed lengths are reported by length, not decoded together. `timein` and `stepsize` refuse private DIDs and, on every module, `ED20`, `EDA0` and `F13F`, which carry a serial inside a longer value (`identity.EMBEDDED_ID_DIDS`); a decoded value the identifier mask would rewrite is hidden in text and JSON.
- `./p4 similar --identity` (offline): for each module pair with an overlap of `--min-shared` (0.8) or more, or an equal serial at any overlap, the shared and shared rare DIDs, whether `F1AA`/`F1AB`/`F1A0`/`F12A` are equal, and a serial verdict in words (equal, different, placeholder, masked, not read, unreadable, not comparable) for `F18C` and for the copies inside `ED20` and `EDA0`, read field by field from the identity block and never searched for by tag: a block that does not parse, or holds more than one serial field, is `unreadable`. A filler serial (99999999, 12345678) stored as a stand-in is still read as a filler when it was written under this install's key. Part and serial verdicts compare values of one run day only (the latest day both modules have the value, unmasked for a serial) and name that day. It exits with a message when `runs/` holds no scan records, and counts the pairs and modules it leaves out. The new `tool/p4doip/identity.py` holds the comparison and never returns, prints or logs a serial. The overlap score of `similar`, `--families` and `whois` now comes from one helper.
- `analysis.readings` also reports each `connected:`, `ERROR` and `baseline` line's place among the readings and a `connected:` line's reads per pass (`break_info`); `analysis.readings`, `analysis.Clock` and `crosscheck.watch_logs` take `utc=` (timein and stepsize only; crosscheck and the timeline keep wall time); a stamp that is no real time is a line not understood; `crosscheck.transform` takes an optional `byte`/`bytes` word; `store.load_scans(..., cache=False)` reads without filling the cache. The `./p4` wrapper runs `timein` and `stepsize` offline (no network, no tester lock).
- `README.md`, `AGENTS.md` and `docs/did.md` name the three commands.

## 2026-12-18 — the remaining outputs that skipped the identifier masking

- `read --multi`: a reply that cannot be split (DID lengths unknown or not matching) and includes a masked or identifier DID is no longer printed or returned as raw hex; only its length is given.
- `known --list`/`--json` and `strings`: values from older `runs/` pass through `privacy.export_value`, so the identifiers inside `ED20`, `EDA0` and `F13F` show as zeros.
- `import-legacy`: masked and identifier DIDs are stored through `privacy.stored_value`, as a live read would be.

## 2026-12-18 — serial copies inside `ED20`, `EDA0` and `F13F` no longer stored

- `tool/p4doip/privacy.py`: `F18C` was stored as zeros, but every module's `ED20` and `EDA0` records hold a copy of it between part numbers, and six modules' records also hold their `F13F` list (12-byte unit-specific entries); both were saved as read. `stored_value` now replaces just those bytes with a stand-in (HMAC-SHA256 under a per-install key in `local/privacy-key`, cut to the field length), so equal identifiers still compare equal and the tags, lengths and part numbers are unchanged; `F13F` read on its own is stored the same way. No key (unreadable, damaged, cannot be created): zeros and one warning, never the value. A record that is not a plain run of known fields has the two tags found by their bytes instead, at every place they occur (more than the identifier may be replaced, never less). The key file is written whole and linked into place; a damaged one is reported, never regenerated. The four masked DIDs are stored as before. Checked across all stored `ED20`/`EDA0` values (45 modules, 24 days): no VIN in any encoding, no `F190`/`F192`/`F198` field.
- `read`, `identify` and `whois` print and store no readable text for `ED20`, `EDA0` and `F13F` (`privacy.hides_text`), as for the masked DIDs: the text was a second copy of the value. `./p4 doctor` has a "privacy key readable" line, so stored zeros in place of stand-ins have a visible cause.
- `./p4 export`: those identifier bytes are zeros, for stand-ins and for the real values still in `runs/` from before this change (existing files are not rewritten).
- `README.md`, `AGENTS.md`, `docs/did-identity.md`, `docs/site-design.md`, `catalogue/dids.yaml` (comment): what is hidden on save, and the key file. Tests in `tool/tests/test_privacy.py` and `tool/tests/test_cli.py`.

## 2026-12-18 - Rear fog, suspension feel, recline and the 12 V readings

- `catalogue/signals.yaml`: `rear_fog`, `chassis_mode` (named "Suspension feel setting", the screen's label), `rear_recline_left`/`_right`, `low_volt_rail`, `low_volt_rail_bms`, `supply_v_d110_1656` and `pilot_duty_1656` to C. New `supply_v_402a` (`1A01:402A`, C).
- `catalogue/modules.yaml`: `1656` status confirmed. `catalogue/hardware.yaml`: 12 V supply to C.
- `catalogue/checks.yaml`: new `supply-1a01-402a-rail` check.
- `catalogue/checks.yaml`: three checks queued from the module identity reanalysis: `e312-1631-road-speed`, `speed-1691-same-as-1601` and `wheel-1701-vs-1601`.
- Module identity reanalysis: `1601` role wording (no brake-controller claim) and `vddm_speed` name; `1601`+`1691` box evidence now the identity-block serial copy; `1675` role from the part-listing guess to brake-family, role unknown; `1701:FE08` names as two pairs; `1631` label note; `docs/did.md` notes that agreement between modules is one source; `docs/did-ledger.md` drops the 29-shared-DIDs citation.

## 2026-12-16 - Charge inlet, climate, seats, creep and driver window

- Archive review: added Provisional decoders for both drive units' `E308` readings and `1656:D110`. Added the front `E308` comparison to `catalogue/checks.yaml`. Reconciled the module and hardware summaries with the signal grades and updated the current fit using measured voltage.
- `climate_event_log` to C for remote starts. Added mixed rear heat examples and recorded the unplugged supply test.
- `catalogue/signals.yaml`: `inlet_leds` now decodes solid teal/blue and green on rather than inferring a pulse from one reading. `charge_cable_lock` now distinguishes two intermediate readings in each direction.
- `blower_level` and `rear_air_distribution_target` to C. Both rear flap readings with `_target` IDs now describe position; the IDs are unchanged for existing users.
- `creep` (Park only), `seat_heater_output_driver` and `window_direction_driver` to C. Confirmed levels 1 and 2 on all four seats. Added separate rear heater outputs and a decoder for the driver's own window switch, keeping the other panel readings Provisional.

## 2026-12-15 — 1601/1691 cautions removed; `clear-hazard`

- `catalogue/hazards.yaml`: the ten caution entries for `1601` and `1691` `D928`-`D92C` removed (owner decision; every retest was a clean NRC 31 with the module answering). `README.md`, `AGENTS.md`, `docs/did-sessions.md`, `docs/findings.md` (`1601`), `DISCOVERIES.md` 2026.12.13: matching text. Tests that used `1601:D928` as the catalogue's caution example now use `1251:D110`; `test_repo_hazards_file_is_valid` fails if a `1601`/`1691` entry returns.
- Catalogue corrections from the 2026-12-14 audit, each rechecked against `runs/` (details in `DISCOVERIES.md`): wording of `wiper_420a`/`wiper_41e9`; `rear_fog` C to P; `window_direction` split (`1A13` C; new `window_direction_driver` on `1A12`, P); `inlet_leds` labels; `last_charge_avg_power` name; `park_dist_b120`/`park_dist_b121` names; the `1B61` module note; findings text for `1301`, `1656:D110` and `1701:D946`; check `e308-1637-pack-current` replaced by `e308-1637-e301`.
- Scans no longer invent hazards or repeat a read that silenced a module. Stopping a `--paced` scan during its pause used to record the last DID as a hazard unchecked (three false records on `1301`); it now sits out the rest of the pause (up to 1.5 s; with more left the DID becomes a suspect), checks the module and the gateway and records the real answer, or a real hazard. When a module stops answering during a normal scan while the gateway still answers, the unanswered reads (up to five: the module is checked after five timeouts) are recorded with the new status `suspect`, so the re-run sends none of them again (`1301:EE13` was read twice that way on 2026-11-11); a module that was silent from the start, or a car that went to sleep, still records nothing. Suspects are skipped by normal scans (also with `--rescan`), read again only by `--paced`, replaced by any later record, and listed by `./p4 known`. A suspect replaces an earlier timeout or transient refusal but not an earlier OK or definite refusal, so a stall while re-reading known DIDs does not empty the known-OK lists. A normal scan stopped (Ctrl-C, `docker stop`, a gateway refusal) with unanswered reads pending now settles them first, as timeouts if the module still answers and as suspects if it does not (the read in flight at the stop is a suspect in the second case and unrecorded in the first); the module and gateway checks make three tries. A copy of the tool older than this one stops on a scan file holding a `suspect` record: update both machines together.
- VIN tail after the mask: `./p4 strings` (and the private status site's text page) showed the last seven characters of the VIN on `1601`/`1691` `EFE8`, where the VIN follows a copy of its own first seven characters, and its last six digits in a separate field of `1A01:F114`. `privacy.VIN_LIKE` now hides the whole run of VIN characters, and those three readings, with `1601`/`1691` `F802` (the VIN alone, which `export` wrote in clear hex and `read` printed as text), join `PRIVATE_KEYS`, which `strings`, `export` (zeros, as for masked DIDs), `known --list`, the text of `read` and the text column of the private site now honour (`strings` and `export` checked `MASKED_DIDS` only; the private site's check compared text with numbers and never matched). No tracked file or public page held any of it. `runs/` still records these values as read.
- Broadcast addresses refused: `scan`, `watch`, `read`, `identify`, `dtc` and `whois` accepted `1FFF` (and `E000`-`EFFF`) as a module, which sends each read to every module at once, past careful pacing and the hazard records in `runs/`. `DoIP.request` now raises `FunctionalTarget` before anything is sent and the command exits with a plain message; module lists, watch specs and sweep plans are checked before the first read; `discover` skips those addresses. Never done on the car (no such record in `runs/`).
- Public site showed exact session days: the builder reduces full dates to month and year but left short forms that follow one ("November 2026 to 11-25", "November 2026/13"). 61 such dates in `docs/findings.md`, `catalogue/signals.yaml`, `DISCOVERIES.md`, `docs/did-ledger.md`, `docs/did.md` and `docs/did-leads.md` are now written in full; `tool/p4doip/site/gate.py` fails the build on a short form after a reduced date (not followed by a unit); `AGENTS.md` has the rule. A short date with no full date before it is not detected.
- `catalogue/signals.yaml`, from rereading the logs (no new car data): `driver_occupied` (`1A01:20A8`), `rear_seat_heat_levels` (`1A29:983E`, off / level 3) and `seat_heater_output` (`F1F4`, now `1A28` only, off / full) to C; new P `seat_heater_output_driver` (`1A27:F1F4`) and `drive_unit_hv_voltage` (`1631`/`1637` `E300`, 0.25 V); `displayed_soc_fine` (`1601:E37A`) scale corrected to 0.05155 with no offset. `docs/findings.md` and `DISCOVERIES.md` 2026.12.13 updated. `creep` (`1601:E3B5`) stays P: only one round of the in-P setting is in `runs/`.
- New `./p4 clear-hazard MODULE:DID --why ...` (offline): clears a scan's hazard record by its timestamp, in `runs/<date>/hazard-clears.jsonl`; the scan files are untouched and a later hazard on the same DID still counts. `store.load_scans` ignores cleared records. Used to clear four false records on `1301` (`5368`, `53EE`, `DBD3`, `EF02`); `docs/findings.md` and `DISCOVERIES.md` 2026.12.13 updated.

## 2026-12-13 — front drive unit's pack-current value

- `catalogue/signals.yaml`: new `pack_current_follow_1631` (`1631:E301`, P); 2026-12-13 notes on `pack_current_follow_1637` (current or power still not told apart) and `front_drive_engaged` (Range stops); `docs/findings.md` (`1631`, `1637`), `DISCOVERIES.md` 2026.12.13.

## 2026-12-12 — displayed SoC and charge energy confirmed

- `catalogue/signals.yaml`: `EE06`/`EE09` -> C as 12 V output current and power (seat/wheel-heater load test); open caveats on `49DD`, `EE12`, `E312` (1631, 1637), `E3B5`, `1A01:D214`, `1A11:D214`, `4368`, `D90C`, `1637:E301` (a current or power, not a torque, from the 2026-12-12 drive) answered or narrowed from the logs; 1650 leads `EE1A`, `FD42`, `EE18`; new `long_accel_d92d` (P); `docs/findings.md`, `DISCOVERIES.md` 2026.12.12
- `catalogue/signals.yaml`: `charge_current_ee17` named as the AC charge current, `charge_current_ee19` as the charger DC output current, P -> C after a climate load test while charging, from offline sums over the charge watch logs; `docs/findings.md`, `DISCOVERIES.md` 2026.12.12
- `catalogue/signals.yaml`: `charge_energy_counter` (`EE71`), `last_charge_energy` (`EE74`), `last_charge_avg_power` (`EE72`) P -> C against the wallbox meter, then placed between the AC input (`EE1C`) and the pack (`EE14`) by offline sums over the charge watch logs; `docs/findings.md` (`1650`), `DISCOVERIES.md` 2026.12.12.
- `catalogue/signals.yaml`: `displayed_soc` P -> C (falls on the 2026-12-11 drive, rises on the overnight charge); `docs/findings.md` (`1601`), `DISCOVERIES.md` 2026.12.12: matching text.

## 2026-12-11 — charge cable lock, charger levels, EE17, front motor speed

- `catalogue/signals.yaml`, `catalogue/checks.yaml`, `docs/findings.md`, `docs/did-leads.md`, `DISCOVERIES.md`: `front_motor_speed_1631` P -> C (two Range-to-Performance switches on 2026-12-11); `tool/tests/test_crosscheck.py`: the end-to-end test pins the P proposal row on `rear_motor_speed_1637` and checks the C check still meets the bar. `DISCOVERIES.md`: the unreleased 2026.12.10 entry folded into 2026.12.11.

- `catalogue/signals.yaml`: new `cdd_level_ee06`, `cdd_level_fd40`, `cdd_level_ee09` (`1650`, P); `charge_current_ee17` P -> C; `displayed_soc` name and notes (tenths while charging), `discharge_power_limit_kw` notes (138.6 kW); `docs/findings.md` (`1601`, `1635`, `1650`), `DISCOVERIES.md`: matching text.
- `catalogue/signals.yaml`: `1650:EE24` renamed `ac_plug_status` -> `charge_cable_lock`, values relabelled, P -> C with the 2026-12-11 evidence; `docs/findings.md` (`1650`, charge port cover; self-closing lid lead `1A01:EFF5`), `DISCOVERIES.md`: matching text.

## 2026-12-10 — E312, E307 change-over

- `catalogue/signals.yaml`: low-SoC snapshot evidence notes for `displayed_soc`, `displayed_soc_fine`, `discharge_power_limit_kw` (no grade change); `docs/findings.md` (`1601`, `1635`), `DISCOVERIES.md`: matching text.
- `catalogue/signals.yaml`, `catalogue/checks.yaml`, `docs/findings.md`, `docs/did-leads.md`, `DISCOVERIES.md`: 2026-12-10 evening evidence for `front_motor_speed_1631` (two Performance-to-Range switches, still P) and full-day figures for the E312 and `1637:E303` checks.
- `catalogue/signals.yaml`: new `rear_speed_scaled_1631` and `rear_speed_scaled_1637` (`E312`, P); `front_drive_engaged` value `09` = changing over. `catalogue/checks.yaml`: the E312 checks point at the new signals; new check for `1701:D946` against pedal travel (presses only). `docs/findings.md` (`1631`, `1637`), `docs/did-leads.md` (`1631:E312` row removed, now catalogued), `DISCOVERIES.md`: matching text.

## 2026-12-08 — crosscheck

- `./p4 crosscheck [--date DAY | --since DAY] [--write]` (offline, `tool/p4doip/crosscheck.py`): new runs against every earlier run and the queued checks; proposed catalogue changes, per-check results per day and overall, per-DID novelties, gaps. Paired reads are polling passes, never forward-filled seconds, and never cross a log file. Output is masked; GPS, TPMS IDs and masked DIDs are left out (`privacy.PRIVATE_KEYS`, `private_key`).
- `catalogue/checks.yaml`: new; the six open pairwise questions from the latest drive (`1631:E303` zero with `1601:E3E8`, `1637:E303` against `1601:E3E9`, `E312` on `1631`/`1637`, `1637:E301`/`E308` against `1635:4802`).
- `tool/p4doip/analysis.py`: one watch-log reader (`readings`, `Clock`) for first-pass, CHANGE, noisy, baseline-noise and MUTED lines and failures; `cli.watch_changes` uses its clock.
- `./p4`: `crosscheck` is offline (no gateway lock); offline commands run with `--network none`.
- `README.md`, `AGENTS.md`: the command, `catalogue/checks.yaml`, and the new-runs routine starts with `./p4 crosscheck --date <day> --write`.

## 2026-12-08 — wheel corners, rear motor speed

- `catalogue/signals.yaml`: new `pack_current_follow_1637` (`1637:E301`, P); `front_drive_engaged` lists value `09`. `catalogue/checks.yaml`: the E301 check points at the new signal and its bar rises to r 0.9 (the C-level fit). `AGENTS.md`: new-runs step 4, the agent decides and applies catalogue grades and reports after. `docs/findings.md`, `DISCOVERIES.md`: matching text.

- `catalogue/signals.yaml`: `1675:D941`-`D944` P -> C, named left front / right front / left rear / right rear; new `rear_motor_speed_1637` (`1637:E303`, P); `front_motor_speed_1631` evidence note extended (still P).
- `catalogue/modules.yaml` (`1631`, `1637`, `1675` roles), `catalogue/hardware.yaml` (front motor controller), `docs/findings.md` (`1631`, `1637`, `1675`), `docs/modules.md` and `docs/did-leads.md` (`1631:E303`): matching text; `DISCOVERIES.md` entry 2026.12.08.

## 2026-12-07 — module role audit

- `catalogue/modules.yaml`: `1001` label VCM -> VGM (own `FD03` string, Polestar TJ 37280), status confirmed; `1015` and `1631` roles rewritten to match the evidence; header notes the `1001` label exception.
- `catalogue/hardware.yaml`: `1001` label VGM (mirrors modules.yaml).
- `catalogue/signals.yaml`: `front_drive_engaged` (`1631:E307`, P) renamed "Front drive unit active", values inactive/active.
- `docs/findings.md`, `docs/modules.md`: `1001`, `1015`, `1631` (and `1672` in the module map) to match.
- `catalogue/signals.yaml` (audit against recorded runs): 17 new entries (`pilot_duty`, `pilot_duty_1656`, `pilot_level`, `pilot_frequency`, `charge_current_ee17`, `charge_current_ee19`, `front_motor_speed_1631`, `steering_angle_raw_psc`, `steer_load_psc`, `climate_follow_4a29`, `matrix_segments`, `supply_v_dd02`, `supply_v_dd02_tenths`, `mirror_fold_current_left`, `wheel_speed_1675_2`-`_4`); P -> C for the charging flags, `49DD`, `pack_voltage`, OBD speeds, `window_switch_own`, `seat_heat_level`, `rear_temp_flap_target`, `park_dist_b113`, `headlamp_scene`; `chassis_mode` and `key_card_log` -> P; renamed ids `charging_flag_copy` (was `charge_request_flag`), `ac_charging_nonzero_49dd` (was `charge_power_limit`), `headlamp_mode_bits`, `main_beam_a_level`, `main_beam_b_level`, `indicator_a_level`, `indicator_b_level` (borrowed names reworded); `power_mode`/`odometer` module lists corrected (`1691` added; `1213`, `1615`, `1635` off `odometer`); names containing commas quoted; label and example fixes (`charge_state`, `key_card_log`, `vehicle_speed_1675`, locks `03`).
- `catalogue/modules.yaml`, `catalogue/hardware.yaml`: roles for `1656`, `1670`, `1675`, `1676`; new hardware components (on-board charger, suspension, power steering, brake system); front motor controller P.
- `catalogue/dids.yaml`, `docs/did-identity.md`: module counts refreshed (45 modules, `1691`, `1B61`); `DD02` described as a supply voltage.
- `catalogue/hazards.yaml`: wording and evidence citations only (`1301:EE13`/`EE14`); `catalogue/software.yaml`: 4.3.0 evidence.
- `docs/did*.md`: `file:N` line citations replaced with stable anchors (module sections, signal ids, `MOD,DID` keys); ledger verdicts from Session D over `runs/`; watch commands use one module per spec; `EE14` added to the `1301` rule; divergence lists extended (`EE13`, `E307`, `EE71`, `40A3`).
- `README.md`: `1251` head-up display caution DIDs in the warning block; `AGENTS.md`: the `1C01` 5000-5FFF scan note no longer claims belt readings.
- `docs/findings.md`, `docs/modules.md`: matching role, signal and correction text across the modules above.
- `web/`: Now page (`/now.html`, `/now.json`) for an in-car screen: scanner state, headline values with ages, log tail; watch lines keep their own date (backfill: committed in dbb370e).

## 2026-12-05 — charger, remote commands, horn

- `catalogue/signals.yaml`: new `ac_charge_power` (`1650:EE1C`, C), `horn_sounding` (`1A01:41F2`, C), `charger_dc_voltage` (`1650:EE00`, P); `charge_cable_present` replaced by `charge_state` (`1650:EE31`, values `00`-`03`, C); `front_door_lock`, `rear_door_lock`, `tailgate_position`, `rear_window_stops` P -> C (`rear_window_stops` renamed closed-stop counter); `welcome_lamp` decodes bytes 3-5 of its 6-byte payload and gains `ffff00`; rear window switch down codes on `403B` and `4035`.
- `docs/findings.md`: `1650` charger stop/start and current steps, `1A01` remote commands, `1A15`, `1A12`, `1A21`, `1A11` (wheel heat from the app still not found; windows not possible remotely).

## 2026-11-25 (3) — evidence audit

- `catalogue/signals.yaml`: 15 signals P -> C after checking recorded sessions against the C rule; `ac_plug_status` labels no longer claim `201` = charging.
- `catalogue/modules.yaml`: `1015` and `1675` status confirmed (they now hold C signals).
- `docs/findings.md`: matching confidence notes.

## 2026-11-25 (2) — Android build IDs are public

- `privacy.mask`: Android build IDs (e.g. `AAG5.251031.001`) are no longer hidden as long numbers (owner: public information); numbers around them still are. Tests added.

## 2026-11-25 — car release 4.3.0

- `catalogue/software.yaml`: 4.2.11 closed on 2026-11-22; 4.3.0 open from 2026-11-22.
- `catalogue/modules.yaml`: new `1691` (second address for `1601`) and `1B61` (unknown); `1656` role from its own 4.3.0 `F80A` name; `1001` note on its `FD03` string.
- `docs/did-map.csv`, `docs/coverage.csv`: regenerated with the post-update full scans (`1691`, `1B61`, `1656`, `1A01`, `1C01`, `1202`).
- `catalogue/hazards.yaml`: `1601` cautions `D928`-`D92C` mirrored to `1691`.
- `catalogue/hardware.yaml`: `1691` (one unit with `1601`, box `1601+1691`) and `1B61` part numbers; `1015` delivery part updated to its 4.3.0 value.
- `docs/findings.md`, `docs/modules.md`, `README.md`, `docs/did.md`: 4.3.0 changes; module count 45; `1656` heading now "charging-related".
- Tests: `catalogue/software.yaml` timeline checked (ISO dates, order, no gaps, one open entry).

## 2026-11-22 (6) — manufacturer bulletin sources

- `docs/modules.md`: new "Label sources" table: what the module labels mean per Polestar/Volvo technical journals published by NHTSA (17 bulletins, links checked).
- `docs/findings.md`: `1001` (Polestar calls the gateway VGM; VCM label probably wrong), `1015` (WAM bulletins, update failures), `1650` (includes DC-DC), `1A01` (OTA mode).
- `catalogue/modules.yaml`: `1001` and `1650` roles with the bulletin references.
- `DISCOVERIES.md` 2026.11.22.2 entry: bulletin notes added (release notes updated to match).
- `AGENTS.md`: NHTSA-published manufacturer bulletins count as manufacturer documentation.

## 2026-11-22 (5) — export header, site banner from the timeline

- `p4 export`: JSON is now an object (`export_schema` 1, `release` from a stored `1001:D0D0` read or null, `tool`, `commit`, `rows`); new `--no-data` leaves out every DID value. CSV columns unchanged.
- Site: the banner takes the car's current release from `catalogue/software.yaml` (was hard-coded 4.2.11); the contribute page and the scan-results issue template use `--no-data`, and the template asks for the exact software version.
- `AGENTS.md`: rules for other owners' cars (same test to confirm; same-release differences are variant notes) and the timeline file.

## 2026-11-22 (4) — software timeline

- `catalogue/software.yaml`: new; the car's release over time (4.2.11 from 2026-11-10), for versioning data before the 4.3.0 update. Tag `car-4.2.11` marks the last catalogue state on 4.2.11.

## 2026-11-22 (3) — WAM label source

- `docs/findings.md`, `docs/modules.md`, `catalogue/modules.yaml`, `DISCOVERIES.md` (2026.11.22.2 entry): the `1015` label WAM expanded as Wide Angle vision Module, per a Volvo technical bulletin (linked).
- `AGENTS.md`: cited manufacturer documentation may be quoted for what a label or part is; untested names from tools and catalogues stay leads.

## 2026-11-22 (2) — 1015 role, remote climate, steering channels

- `catalogue/modules.yaml`: `1015` role 360 camera / park assist (probable); `1670`/`1676` power-steering channels (confirmed); `1656` role 12 V power path?.
- `catalogue/signals.yaml`: new `climate_running`, `climate_event_log` (C) and `blower_level` (P) on `1A11`.
- `catalogue/hardware.yaml`: surround-view cameras on `1015` replace the keyless-entry component.
- `docs/findings.md`, `docs/modules.md`: `1015` rewritten with a correction; `1011` update package and campaign log; `1301` version strings; `1A11` remote climate and seat heat.

## 2026-11-22 — washer, key card, displayed SoC, release steps

- `catalogue/signals.yaml`: `wiper_420a`/`wiper_41e9` renamed to washer request (C, ids kept); `welcome_lamp` to C (welcome lights: front badge and rear lamps); new `key_card_log` (C), `displayed_soc`, `displayed_soc_fine`, `ac_supply_voltage` (P).
- `docs/findings.md`: `1301` (full paced scan, boot build record), `1601`, `1650`, `1675`, `1676`, `1A01`, `1A15`, `1C01` (full scan); DID counts updated from the regenerated coverage; P417 source.
- `docs/did-map.csv`, `docs/coverage.csv`: regenerated from all runs (full ranges done on every answering module; `1301` less the blocked `EE13`).
- `README.md`, `AGENTS.md`: a release also checks that the Pages workflow deployed and the public site shows the new signals and findings.

## 2026-11-19 — sibling cars and radio filings

- `docs/siblings.md`: new page, sibling cars on the SEA platform, shared parts with the strength of each link, the FCC filings for this car's radio parts, help wanted from owners of those cars. Linked from `README.md`.
- `catalogue/modules.yaml`: `1675` role now "Bosch chassis sensor?"; `1317` note on the sold part.
- `catalogue/hardware.yaml`: new component "Chassis sensor 1675"; rear motor, front radar, corner units and key-system details from the listings and FCC filings.
- `docs/findings.md` (`1023`, `1316`, `1675`; the `1675` heading changes) and `docs/modules.md` to match.

## 2026-11-19 — brake pedal and 1675 signals

- `catalogue/signals.yaml`: `brake_pedal_switch` to C; new `brake_pedal_cem` (C) and `supply_v_1212` (P). `vehicle_speed_1675` (`D941`) and `brake_pressure_1675_a`/`_b` (`FE08`) (P).
- `tool/p4doip/decode.py`: per-signal `unavailable` patterns decode to "not available" (no unit), validated on load (needs `len`; not inside `repeat`); tests in `test_catalogue.py`.
- `web/server.py`: the live chart skips "not available" and reads only the first signal of a decoded line (it could pick up digits from the next signal's id).
- `docs/findings.md`: `1212`, `1675`, `1701`, `1A01` sections to match.
- `docs/did-map.csv`, `docs/coverage.csv`: regenerated from all runs (`1202` sweep, `1202:20D0`, updated `1202` and `1BB3` tried counts).

## 2026-11-16 — reanalysis corrections

- `catalogue/modules.yaml`: roles/notes for `1316` (software differs, `D237` heartbeat), `1670` (`3019` mapping), `1675` (second brake unit?), `1676` (placeholder-serial point dropped).
- `catalogue/signals.yaml`: `brake_pressure_ch3`/`_ch4` names no longer say rear; `1614` `D902`/`D93A` names give the corner (issue #2), ids unchanged.
- `docs/findings.md`, `docs/modules.md`, `PLAN.md`: the 2026.11.16 reanalysis. `docs/did-entries.md` T06/T07 draft marked superseded (`1670` needs its own decode); `docs/did-leads.md`, `docs/did-sessions.md`, `docs/did-ledger.md` stale rows and citations fixed. `catalogue/dids.yaml`: `DD00` named as the shared 0.1 s clock; `docs/did-identity.md` to match.

## 2026-11-15 — hardware catalogue

- `catalogue/hardware.yaml`: part numbers per module, makers from the manual's certification pages (`F1AA`, `F1AB`, `F12A`, printable `F18A`), shared units, physical components. No serials.
- `catalogue/modules.yaml`, `docs/modules.md`, `docs/findings.md`: `1202` shares a unit with `1201`, `1672` with `1633`. README lists the new file.
- `tool/tests/test_catalogue.py`: the hardware file covers every module once, every address is a known module, and no serial-type field appears.

## 2026-11-15 — motor speed unit

- `catalogue/signals.yaml`: `motor_speed_front`/`_rear` (`1601:E3E8`/`E3E9`) carry a provisional rpm unit (evidence in the comment).

## 2026-11-15 — private status site: charge sessions

- `web/charge.html` and `/charge.json` (`web/server.py`): charge sessions from the charge watch logs (SoC, pack power, charge
  limit, pack temperatures, cell-group spread), split on 15-minute gaps; failed or short reads clear the value instead of
  repeating the last one. Nav link on every page. Tests in `tool/tests/test_web_server.py`.

## 2026-11-15 — catalogue and hazards from the long drive

- `catalogue/hazards.yaml`: nine `1251` (head-up display) DIDs as caution (continuous polling while driving knocks out Pilot Assist).
- `catalogue/signals.yaml`: wheel corners named (C); `motor_speed_front` renamed and C; `2B11` sign corrected (both modules);
  blind-spot lights: `1A13:4003` gains `64` (daylight) and goes to C, new `blind_spot_light_right` (`1A12:4003`, C);
  `charge_counter` (`EE14`) unit mAh; new `speed_ms_sum` and `yaw_rate_sum` on `1614:D92D` (P).
- `docs/coverage.csv` regenerated: full scans of `1012` and part of `1A11` while driving.
- `docs/did-leads.md`: `1614:D92D` moved to the catalogue.

## 2026-11-14 — public site: discovery coverage

- `./p4 didmap` also writes `docs/coverage.csv` (module, dids_tried, dids_answering, refused: counts only);
  `--check` and `prepublish-check.sh` cover both files.
- Public site: new Modules page (bar of DIDs tried per module, answering count, Confirmed and Provisional
  signal counts) and a whole-car bar on Start here, reusing `render.coverage_bar`. Addresses missing from
  `catalogue/modules.yaml` are left out of the site.

## 2026-11-14 — offline analysis subcommands

- `./p4 flips`, `./p4 changes`, `./p4 findvalue` (module `tool/p4doip/analysis.py`): the snapshot and watch-log
  one-liners from hands-on sessions, offline, with tests.

## 2026-11-14 — public site, phase 1

- `tool/p4doip/site/`: builder for the public GitHub Pages site (Start here, Hazards, Signals, Findings,
  Contribute, Glossary). Inputs only through `Inputs.read_input` (git-tracked, never `runs/`, `local/`,
  `captures/`, `external/` or `NEXT.md`); free text has exact dates reduced to month and year and
  identifiers masked; every output file is scanned (`python -m p4doip.site scan`) and the build fails on a hit.
- `scripts/patterns.txt`: the prepublish patterns, now shared by `prepublish-check.sh` and the site scan.
- `tool/p4doip/render.py`: `CSS`, `TOKENS`, `coverage_bar` and `e`, shared by `web/gen.py` and the site.
- `.github/workflows/pages.yml` (SHA-pinned; build job read-only, deploy job alone writes Pages),
  `.github/dependabot.yml`, issue forms under `.github/ISSUE_TEMPLATE/`; `ci.yml` also builds the site.
- `tool/requirements.txt`: `markdown==3.7` (rebuild the image with `./p4 build`).
- `docs/site-design.md`: the design and the owner's decisions.

## 2026-11-14 — parked session: new signals, EE14 block, discovery bars

- `catalogue/hazards.yaml` + built-in `BUILTIN_BLOCKED`: `1301:EE14` blocked alongside `EE13` (it knocked the
  Mobileye ECU off and the gateway refused DoIP until the adaptor was replugged).
- `catalogue/signals.yaml`: about 35 signals added or upgraded from a parked hands-on session (drive mode,
  creep, door locks, seat heating and recline, steering wheel heat, rear fog, window motor and switch codes,
  rear climate flaps, cable present, 10 parking sensor distances, Mobileye uptime); `980E` removed.
- `catalogue/modules.yaml`: 1A27 and 1A29 confirmed; 1015 role notes the parking distances.
- `web/gen.py`: discovery progress bars (share of the 65,536 DIDs tried, per module and whole car);
  `web/live.html` nav matches the other pages; `web/matrix.html` layout wording.

## 2026-11-14 — audit backlog: safety, robustness, CLI, packaging

Implements a full review of the tool, tests, docs and data pipeline: safety, robustness, CLI, decoder,
privacy, web, packaging and CI. Suite: 691 tests, 90 % line coverage on tool/p4doip; ruff, mypy and
shellcheck clean; prepublish OK.

### Safety

- `catalogue/hazards.yaml` + `tool/p4doip/hazards.py`: blocked and cautioned reads with evidence. The
  built-in block on 1301:EE13 cannot be downgraded; 1601:D928-D92C are caution (start-up race). Loaded by
  the client on every read, applied to physical and functional targets. `p4 hazards` lists them.
- `--allow-caution` (global) is required for caution reads; a `--paced` scan allows them implicitly because
  it checks the module and gateway after every single read. Ordinary scans/watch/plans skip caution rows.
- `DoIP.request` caps ResponsePending replies at 8 (`MAX_PENDING`) and reports the cap as a timeout note:
  a broken ECU can no longer hold an unattended sweep forever.
- Transient NRCs (`0x21`, `0x24`) are retried in-process (3 attempts) and, if still refusing, stored with
  `retryable: true`; they never settle a DID and never enter docs/did-map.csv.
- A truncated JSONL record no longer breaks every reader: `read_jsonl` tolerates the last broken line and
  append_jsonl writes a repair marker so a new record cannot be swallowed by a half-written one.

### Tool

- `p4 read MODULE:DID[,DID]`: guarded one-off reads, `--repeat`, `--interval`, `--json`, and an
  experimental `--multi` (one 0x22 with several DIDs; splits only with known lengths from did-map.csv).
- `p4 did` looks up a DID by hex or name across the registry, signals and did-map; `known`/`strings`/`scan`
  gain `--names`; `scan --dids-file` scans a candidate list.
- `p4 hazards`, `p4 runs`, `p4 tree` (coverage bars), `p4 doctor` (preflight/self-check, `--offline`),
  `p4 export` (JSON/CSV, masked values stay zero), `p4 report DAY` (markdown summary).
- `--json` on hazards, did, read, known, strings, signals, whois, dtc, diff, similar, ranges, scandiff,
  dtcdiff, runs, tree, doctor, export.
- `scan --skip-silent-after DAYS` resumes a full-range scan without re-probing every silent DID; the
  policy is recorded in the run header. Run headers now carry `v: 2`, tool version, git commit, timeout,
  paced/rescan/adaptive flags and the skip policy.
- Sweep: `--rescan`, `--adaptive-timeout`, `--skip-silent-after`, `--dry-run` (validated plan + ETAs, no
  connection or writes), per-slot `rescan`/`adaptive_timeout`/`timeout`, strict unknown-key errors, a
  `sweep.log`, and progress written as `failed:`/`stopped` on errors and interrupts instead of leaving a
  stale slot. SIGTERM now ends a sweep watch promptly.
- Scan/sweep/watch input errors (bad hex, two modules in one watch spec) are clear `SystemExit` messages,
  not tracebacks. `--paced` hazards print a ready-to-paste hazards.yaml proposal.
- `p4 dtc`: status-bit legend, `--names` from catalogue/dtc.yaml, `--freeze DTC` (19 04), `--json`; the
  simulator can serve supported DTCs and freeze frames.
- Watch logs now start with a full ISO timestamp (old logs still parse), so `correlate`/web need no
  midnight heuristic; `watch --keepalive SECS` keeps the session alive through long intervals.
- `p4 strings` finds printable runs anywhere in a payload (after a binary header, UTF-16LE/BE, hex-wrapped),
  not only whole-payload text.

### Decoder and catalogue

- decode.py: `encoding: ascii`, `utf-16le`, `utf-16be`, `utf-8` (in addition to ascii-hex/raw), `endian:
  little` for integers/bits, and array counts from a sibling DID (`repeat.count_from`). `describe()` takes
  a sibling payload context; watch/sweep pass it in.
- signals.yaml: 105 -> 113. The eight docs/did-leads.md §1 rows landed as P with their full 1-byte
  payloads: `window_direction` (1A12/1A13 D008), `stalk_push_d914`/`_d915`/`_d919`/`_d920`,
  `stalk_hold_da02`/`_da03`, `obd_speed_1675` (1675 F40D).
- catalogue/dids.yaml now includes F196/F198; `IDENTITY_DIDS` probes both (F198 masked). F190 (VIN) is
  deliberately not probed (`IDENTITY_SKIP`) and documented.
- catalogue/dtc.yaml (new): optional DTC names; empty until a code is established.

### Privacy

- `tool/p4doip/privacy.py`: one masking/text implementation for the CLI, web and tests. `stored_value`,
  `MASKED_DIDS`, VIN/email/phone/long-number masking and printable-run extraction live there. `p4 read`
  now stores/prints masked DIDs as zeros (it briefly printed the raw VIN; a test caught it).
- The status site uses the same function, skips every `MASKED_DIDS` value and no longer prints emails or
  phone numbers. `web/server.py` binds 127.0.0.1 by default.

### Web

- `web/gen.py` reads `runs/*/sweep.progress.json` (and the older `unattended.progress.json`), and
  `latest_scan_results` reads the new `sweep.log`. Paths are configurable (`P4_WEB_W`, `P4_WEB_OUT`,
  `P4_WEB_SCANLOG`); the server takes `P4_WEB_HOST`/`P4_WEB_PORT`.
- `web/Dockerfile` + `web/start.sh` build the advertised container; README has the run recipe and publishes
  it on 127.0.0.1 only. `web/tests` (tool/tests/test_web.py) cover progress, scans, watch_last, masking and
  the server defaults.

### Packaging, CI, scripts

- `pyproject.toml` (package metadata, console script, pytest pythonpath, ruff/mypy config) and
  `tool/requirements{,-dev}.txt`; the Dockerfile installs from the requirements file.
- CI: prepublish, ruff, mypy, shellcheck, image build and pytest with 87 % coverage floor (actual 90).
- `scripts/export-did-map.sh` is now a wrapper around `p4 didmap` (one implementation, no jq/awk copy).
- `scripts/prepublish-check.sh`: the did-map freshness gate used bash-only `compgen` in a `#!/bin/sh`
  script and silently skipped under dash; it is POSIX now, with a test and shellcheck in CI.
- `scripts/pcap_uds.py` import style fixed for ruff.

### Documentation

- README: hazards section, car-facing/offline command tables, new commands and flags, status-site recipe,
  Linux/Docker networking note, development commands, doc links.
- CLAUDE.md, PLAN.md (now a method note pointing to did.md/audit), docs/did.md (T02 and counts corrected,
  113 signals), docs/did-sessions.md (hazard and watch-syntax notes), docs/did-leads.md (landed rows),
  docs/findings.md (catalogue/hazard status).
- Remaining work, deliberately not in this change: the web UI rewrite, native (non-Docker) transport, the
  voice channel, analyst note generation, and the did-leads §2 catalogue rows that still need a full-payload
  raw.

### Verification

- 691 tests, 98.9 s; coverage 90 % (all modules 87–100 % except `__main__`).
- `ruff check tool/p4doip web scripts`, `mypy tool/p4doip`, `shellcheck p4 scripts/*.sh web/start.sh`,
  `scripts/prepublish-check.sh`: clean.
- No car-facing command was run; every behaviour above is exercised against the simulated gateway.

## 2026-11-13/14 — DID deep dive, offline decoding push, sweep/identify tooling

### Tool (tool/)

- decode.py: new signal value modes — `encoding: ascii-hex` (ASCII hex digits stored as ASCII text,
  e.g. the release string in 1001 D0D0), `encoding: raw`, and arrays via `repeat: {count, len, ...}`
  (per-element spec reuses the existing keys; returns a list). Needed for the documented-but-uncatalogued
  cell/temperature/segment/log arrays. 8 new tests; catalogue/signals.yaml format block documents them.
- cli.py: `IDENTITY_DIDS` extended with the DIDs docs/did-identity.md proved answer on this car
  (F180, F181, F184, F196, F198, E103, D0B5) plus probes F182/F183/F18E/F18F — `identify` was
  incomplete before this.
- cli.py: `MASKED_DIDS` = {F190, F18C, F192, F198} — per-car identifiers (VIN, ECU serial per the ISO
  reading, supplier HW number, tester serial) are stored as zeros by `stored_value` and never printed;
  `identify` now stores/prints through it too (it wrote raw values before). Two tests updated to the
  new masked expectations.
- client.py: `NRC_NAMES` + `nrc_name()` (ISO 14229-1 negative response codes) for readable output;
  `p4 known --list` now prints "NRC 33 (securityAccessDenied)" style lines. Stored records keep the
  raw codes (wire/log format unchanged).
- cli.py: new offline command `p4 didmap` — regenerates docs/did-map.csv from runs/ (parity with
  scripts/export-did-map.sh: ok rows + NRC 22/33 rows, values never exported); `--check` exits 1 when
  the file on disk is stale. Added to the p4 wrapper's offline list.
- scripts/prepublish-check.sh: did-map freshness check — where runs/ exists, a stale docs/did-map.csv
  fails prepublish; elsewhere (CI, fresh clones) it is skipped or a note.

### Catalogue

- signals.yaml: 100 -> 105 signals. New (all P, raws quoted in docs/findings.md): `headlamp_scene`
  (1BB3/1BB4 4368 home-safe/approach), `welcome_lamp` (1A01 4222), `ambient_light_state` +
  `ambient_light_level` (1A01 410B), `front_drive_engaged` (1631 E307 — per-motor engagement, drops
  out in Range cruising; deliberately separate from 1637's C-grade `drive_engaged`).
- signals.yaml: module-list widenings from docs evidence — `power_mode`/`odometer` to all 40 answering
  modules (78 labels), `low_volt_rail` +1656, `srs_supply_v` +1316/1317/1344/1672 (the sanctioned
  per-module-housekeeping exception in docs/did.md / docs/did-ledger.md).
- catalogue/dids.yaml (new): DID registry — names/families for the identity and common blocks
  (sources: docs/did-identity.md, docs/findings.md); masked entries are the machine-readable twin of
  MASKED_DIDS (test-enforced). Loader: decode.load_dids().

### Documentation (docs/)

- DID analysis set, restructured from seven process-shaped files into six purpose-shaped ones:
  - did.md — index: state summary, reading order, transfer method + divergence traps, T01–T36 table.
  - did-ledger.md — single source of truth: one section per candidate (T-ids) with verdict, verbatim
    evidence, procedure pointer, entry pointer. Verdicts: 1 confirmable-now (landed as
    `front_drive_engaged`), 7 settle-from-recorded-data, 17 need a session, 5 ruled out on length,
    4 D112 transfers integrated, DD0A/DD01 widening done.
  - did-entries.md — paste-ready signals.yaml drafts per candidate with TODO example slots.
  - did-sessions.md — four confirming-session runbooks (~84 min car time), ordered candidates-per-minute
    (D no-car, B parked, A drive, C charge), with the capture-machine snapshot-diff procedures folded in.
  - did-leads.md: inventory of decodes established in findings/DISCOVERIES but missing from the
    catalogue — catalogue-ready rows, decoder-blocked rows (now unblocked), needs-a-capture rows,
    and the divergence warnings.
  - did-identity.md: ISO 14229-1:2020 names + length verdicts for the 39 identity DIDs; finds F12E/F1AE
    are one structure (lengths coupled on every module) and flags F18C/F192/F198 as per-car identifiers.
  - Watch-syntax note: two-colon watch specs (e.g. `1631:D003,1637:D003`) crash parse_watch_specs —
    the runbooks use one-module-per-spec form throughout.

### Tool — sweep & identification push (all read-only services; the guard is untouched)

- cli.py: `p4 scan --adaptive-timeout` (opt-in) — after 20 consecutive timeouts the per-DID timeout
  drops to max(0.2, 0.4 x normal), the 50th DID probes at full timeout, any answer restores it; paced
  scans never adapt. Cuts silent-range sweeps ~2.5x.
- cli.py: `p4 whois <addr>` — one-shot unknown-module identification: TesterPresent, usage mode, the
  full (extended) identity set with dids.yaml names and masked values, DTC counts, top-3 similar
  matches, and a scan-fingerprint hint. Car-facing (takes the p4-live lock).
- cli.py: `p4 sweep --plan <file>` — unattended scan plans: slots (module, optional ranges/paced/watch),
  reuses the extracted `scan_core` (cmd_scan delegates), bounded watch passes, progress file in the
  shape web/gen.py already reads, --max-minutes budget and SIGTERM stop between slots.
- cli.py: `p4 similar` — DID-set + length fingerprint matching (Jaccard over did-map.csv);
  `--families` prints look-alike module clusters (union-find over a score threshold), `--refused`
  scores the exists-but-refused NRC 31 sets too (they are family fingerprints). Verified on the real
  map: 1316's best match is 1317 at 1.00, and 1316/1317 + 1670/1676 cluster.
- cli.py: `p4 scandiff` — per-day DID status transitions for a module (newly OK, was-OK-now-refused
  with NRC names, was-OK-now-silent); store.load_scans gained an optional day filter (default
  behaviour unchanged).
- cli.py: `p4 dtcdiff` — stored-DTC sets between run days per module (new/gone/unchanged).
- cli.py: `p4 ranges` — suggested --ranges specs from answered DIDs, with DEFAULT_RANGES coverage per
  module and a --all union with a --min-modules threshold; lossless (singletons included).
- cli.py: `strings` upgrades — identity DIDs included under masking (only masked DIDs skipped),
  UTF-16LE detection (lanes tested on raw and stripped payloads so padding cannot shift them), and
  ASCII-hex-wrapped text unwrapping. Existing thresholds and masking unchanged.
- store.py: load_scans results cached against scan-file mtimes (root/target/day-scoped; appends
  invalidate) — strings/known/similar/scandiff no longer re-read every run file per call.
- p4 wrapper: offline list gained didmap, similar, scandiff, dtcdiff, ranges (whois/sweep take the
  lock); README command table updated.

### Verification

- Test suite grew 541 -> 587 through the session; every catalogue example decodes (the tests caught
  a YAML no/yes-as-boolean bug in the first front_drive_engaged draft, and an over-eager UTF-16
  lane strip during the review round); prepublish-check OK; sim-asserted read-only invariant holds
  for every new car-facing command.
