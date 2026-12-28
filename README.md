# Polestar 4 DoIP

Read-only mapping of a Polestar 4's diagnostic data over DoIP (ISO 13400) through the OBD port: which modules answer, which DIDs they hold, and what the DIDs mean. Mapped on one 2026 UK car; other markets and software versions may differ.

## Public site

[kylegordon.github.io/polestar4-doip](https://kylegordon.github.io/polestar4-doip/) is the plain-English, anonymised view of this repository for other owners: Start here, Modules (answering and decoded-signal counts, and a page per module with its findings, signals, reads to avoid and the DIDs that answered), Hazards, Signals, Findings, Help wanted (what is not decoded yet, unidentified modules, Provisional signals, leads, open questions and what was looked for but not found), Contribute, a Glossary and Use with AI (starter prompts). Every page has a Markdown copy for AI tools (`<page>.md`, with a `Copy page for AI` button), listed in `llms.txt`. The scan counts come from `docs/coverage.csv` (counts only) and the module pages' DID lists from `docs/did-map.csv` (codes and lengths), both regenerated with `./p4 didmap`, so the site is as current as the last commit of those files. It is built by `.github/workflows/pages.yml` on every push to `main` from git-tracked files only (`tool/p4doip/site/`), shows session dates as month and year, and fails the build if any page or Markdown copy matches `scripts/patterns.txt` or would be changed by the identifier masking. Design: [`docs/site-design.md`](docs/site-design.md). Build it locally:

```sh
git ls-files > .site-files && docker run --rm --user "$(id -u):$(id -g)" -v "$PWD":/w -w /w -e PYTHONPATH=tool --entrypoint python p4doip:local -m p4doip.site build --manifest .site-files --out _site
```

The image has no git, so the tracked-file list is passed in (`.site-files` and `_site/` are git-ignored). This reads the working-tree copies of tracked files; CI builds from `git archive HEAD`. After pulling this change, `./p4 build` once so the image has the Markdown package.

## The data

- [`catalogue/signals.yaml`](catalogue/signals.yaml): decoded signals (module, DID, encoding, real examples), each marked C (confirmed) or P (provisional)
- [`catalogue/modules.yaml`](catalogue/modules.yaml): every module address that answers, with a label and status confirmed / unverified / unknown
- [`catalogue/hardware.yaml`](catalogue/hardware.yaml): part numbers for every module and the physical components known so far
- [`catalogue/dids.yaml`](catalogue/dids.yaml): DID names and families (ISO 14229 identity names, common blocks)
- [`catalogue/hazards.yaml`](catalogue/hazards.yaml): reads that upset a module, as `block` or `caution`, with the evidence
- [`catalogue/dtc.yaml`](catalogue/dtc.yaml): named diagnostic trouble codes (generic descriptions per SAE J2012, and codes from Polestar bulletins)
- [`catalogue/checks.yaml`](catalogue/checks.yaml): open questions that new runs can answer (one DID against another, or against an outside measure such as the app), with the bar each must meet; `./p4 crosscheck` evaluates them
- [`docs/did-map.csv`](docs/did-map.csv): every DID that answered on each module (or exists but refused), with status and response length; most are not decoded yet
- [`docs/modules.md`](docs/modules.md): what each module is and the evidence
- [`docs/findings.md`](docs/findings.md): everything learned so far, module by module, including unconfirmed leads and open questions
- [`docs/siblings.md`](docs/siblings.md): other Geely-group cars that share parts with the Polestar 4 (Zeekr, smart, Lotus, Volvo EX30), and the radio filings for this car's parts
- [`docs/did.md`](docs/did.md): DID-decoding work: state, method, candidate index (with the ledger, sessions, entries and leads)
- [`DISCOVERIES.md`](DISCOVERIES.md): what each release (a batch of sessions at the car) found
- [`CHANGELOG.md`](CHANGELOG.md): tool, catalogue and documentation changes

> [!WARNING]
> **Never read DIDs `EE13` or `EE14` on module `1301`** (the Mobileye driver assistance ECU). On this car `EE13` knocked that ECU off the network for about a minute, twice, while parked; `EE14` did the same on 2026-11-14, the passenger airbag lamp blinked, and the gateway refused diagnostic connections until the adaptor was replugged. A broadcast to `1FFF` or a range sweep that includes them also reaches `1301`. The tool refuses these reads from [`catalogue/hazards.yaml`](catalogue/hazards.yaml), on `1301` and on any functional address. `1635:EE13` and `1635:EE14` (HV discharge and charge counters) are a different module and are safe on a physical read; only functional (broadcast) reads of those DIDs are refused.
>
> `1251` (head-up display) `D110`, `D904`, `D905`, `D992`, `D993` and `D995`-`D998` are **caution**: continuous polling while driving made Pilot Assist show unavailable until the reads stopped. Keep them out of drive watches.
>
> Read-only does not mean risk-free. Use this parked, with the car's 12 V battery in good health, and never while driving except for a passive `watch` of known DIDs. You use it at your own risk.

## What's here

| Path | What |
|---|---|
| `catalogue/signals.yaml` | Decoded signals with their encoding and real examples the tests check. Confidence C = the same change seen at least twice in both directions; P = anything less |
| `catalogue/modules.yaml` | The 45 modules that answer, with a label and status confirmed / unverified / unknown |
| `catalogue/hazards.yaml` | Blocked and cautioned reads; the tool loads it before every car-facing command |
| `catalogue/hardware.yaml` | Hardware: core and delivery part numbers per module, which addresses share a unit, physical components with sources |
| `catalogue/dids.yaml` | DID registry: names, families, which values are per-car (masked) |
| `catalogue/dtc.yaml` | DTC code to name mappings (generic descriptions per SAE J2012, and codes from Polestar bulletins) |
| `catalogue/checks.yaml` | Queued pairwise checks (linear, zero-together, or equal to an outside measure) with their bars; read by `./p4 crosscheck` |
| `docs/modules.md` | Module map: what each module is and the evidence |
| `docs/siblings.md` | Sibling cars and shared parts, FCC filings, help wanted from their owners |
| `docs/coverage.csv` | Per module: DIDs tried, answering, refused. Counts only, feeds the public site's Modules page. Written by `./p4 didmap` |
| `docs/did-map.csv` | Every DID that answered, per module, with its response length (no values). Regenerate with `./p4 didmap` (or `scripts/export-did-map.sh`, a wrapper) |
| `docs/did.md` | Entry point for the DID-decoding backlog (ledger, sessions, entry drafts, leads) |
| `tool/` | The `p4` tool, a simulated gateway and the tests |
| `tool/p4doip/loader.py` | The one way for an analysis to read `runs/`: watch logs, snapshots, scans and marks, with failed reads, lost connections, midnight and private DIDs dealt with, and an index on disk. How to use it is at its top |
| `web/` | Optional status site and live DID view (Docker image, http://localhost:8088) |
| `scripts/drive-watch.sh` | Fast watch list for a drive (power, speed, gear, lamps, steering, chassis mode, matrix headlamps) |
| `scripts/outside-export.py` | Saves the app's and charger's values from Home Assistant's history into `runs/<date>/outside.jsonl` for `./p4 crosscheck`. Two ways: `python3 scripts/outside-export.py` asks Home Assistant itself (`HA_URL` and `HA_TOKEN`, in the environment or as two lines in `local/ha-token`; GET requests only), or `./p4 outside FILE...` reads the history results a session's Home Assistant connector saved, with no token (the steps are at the top of the script). Home Assistant keeps 7 days by default, so run one at least weekly; a second run adds only what is new. Times with no value are saved as gaps. Both need `local/outside.yaml`, one line per name (`app.odometer: {entity_id: sensor.example, unit: "km"}`, or for an on/off series `app.locked: {entity_id: lock.example, on: "locked", off: "unlocked"}`, saved as 1 and 0 with the unit `on/off`). These files stay out of git |
| `scripts/announce.sh` | Speaks one recorded line on the in-car laptop, chime first, with no internet: `scripts/announce.sh "Fast watch running."`. Returns at once and never fails its caller; a line that is not in `scripts/announce/phrases.txt` is logged, not spoken |
| `scripts/announce-render.sh` | Makes the recordings in `local/announce/wav/` from `scripts/announce/phrases.txt` (Docker). Voice: Piper `en_GB-alba-medium`, trained on [CC BY 4.0 recordings](https://datashare.ed.ac.uk/handle/10283/3270) |
| `scripts/prompts.sh` | Speaks the steps of a hands-on test one at a time ("Fasten the driver's belt." ... "Now.") and writes the time of each "now" next to the recording. A step can go on as soon as its reading changes in the running watch. Parked only; it never talks to the car. `check` lists the steps and `run` speaks them; the rest of its use is at the top of the file |
| `scripts/prompts-render.sh` | Makes the recordings for `scripts/prompts/*.steps` in `local/prompts/wav/`, with the same voice (Docker) |
| `scripts/suite-choice.sh` | What an unattended runner does each time it reads the gear, speed, pack current and position: scan (in Park only), charge watch, fault code read, tyre snapshot or which drive watch, and for how long. Functions only: the script that sources it holds the watch lists and positions, which stay out of git. `tool/tests/test_suite_choice.py` replays past drives through it |
| `scripts/suite-replay.py` | Replays the drives in `runs/` through `scripts/suite-choice.sh` and lists every decision that differs from `unattended.log`; `--fixtures` writes a drive as a test fixture with no position, date or clock time. Offline, in the image: `docker run --rm --network none -v "$PWD":/w:ro --entrypoint python p4doip:local /w/scripts/suite-replay.py --root /w`. `scripts/suite-replay.sh` is its bash half |
| `scripts/pcap_uds.py` | Offline decoder for DoIP/UDS in pcap files |
| `scripts/patterns.txt` | The identifying-content patterns, shared by the prepublish check and the public site's output scan |
| `scripts/prepublish-check.sh` | Fails if anything identifying (VIN, SIM or modem IDs, phone numbers, raw runs, pcaps) is tracked, if `docs/did-map.csv` or `docs/coverage.csv` is stale where `runs/` exists, or if `scripts/rules-check.py` finds a broken writing rule |
| `scripts/rules-check.py` | The writing rules of `AGENTS.md` that a script can check, on the git index: waiting words, short dates, grade changes without their discovery log bullet, stale grades in `docs/`, the discovery log layout, Pages pins. The list is at its top; standard library only |
| `DISCOVERIES.md` | Discovery log: what each release (session) found |
| `AGENTS.md` | Rules for AI agents working in this repository: contributor rules first, then the shared rules |
| `OWNER.md` | Rules for the maintainer's own agents only; other agents ignore it |
| `CHANGELOG.md` | Tool/catalogue/documentation changes (not car observations) |
| `PLAN.md` | Historical discovery method; current work is in `docs/did.md` and the audit |

What is hidden when a reading is saved to `runs/`: the VIN and serial DIDs (`F190`, `F18C`, `F192`, `F198`) are written as zeros. The identity records `ED20` and `EDA0` (every module) hold a copy of `F18C` and, on six modules, of the `F13F` list between part numbers, so only those bytes are replaced, by a stand-in: an HMAC-SHA256 of the identifier under the key in `local/privacy-key`, cut to the field's length. Equal identifiers give equal stand-ins and different ones differ, so comparisons between modules and days still work; the part numbers, tags and lengths are untouched. `F13F` itself is stored the same way. The key is made on first use; if it cannot be read or created the bytes are zeros (with one warning; `./p4 doctor` shows a "privacy key readable" line). `read`, `identify` and `whois` show no readable text for these DIDs. Each install has its own key: stand-ins from two machines compare only if one key file was copied to both. Never commit, export or publish the key (a 4-byte serial can be found by trying every value once the key is known). `runs/` from before 2026-12-18 still hold the real values in those three DIDs; `export`, `known` and `strings` show those bytes as zeros, but `diff`, `scandiff`, `did`, `crosscheck` and the private status site show older files as stored. `import-legacy` masks as it imports. An unsplit `read --multi` reply (DID lengths not known) that includes one of these DIDs or a masked DID is shown by length only.

Not in the repository (git-ignored): `runs/` (tool output, which can contain the VIN), `captures/` (pcaps), `local/` (working notes, and `local/privacy-key`: this install's secret for the identifier stand-ins above) and `external/` (OBDb signal files, CC BY-SA 4.0; get them from [OBDb](https://github.com/OBDb)).

## Connecting

DoIP gateway logical address `1001`, tester `0E80`, routing activation type `00`, TCP 13400, DoIP protocol version 2, no TLS. Functional address `1FFF` reaches every module (`E400` is rejected). All reads are `22 xxxx` in the default session; no security access is used. The one session change the tool can make is `./p4 xscan` (below). The gateway accepts one tester at a time.

## Tool

`./p4 <command>` runs in Docker (image `p4doip:local`, built on first use; `./p4 build` rebuilds). The gateway address defaults to `169.254.19.1` (`--host` or `P4_HOST` to change).

Car-facing commands need a host where Docker can use the car's network: `--network host` is native on **Linux**. On Docker Desktop for macOS the USB-Ethernet/link-local adaptor is not inside the VM, so use a Linux capture machine for sessions. Offline commands and `./p4 test` work anywhere. `./p4 doctor` checks the catalogue, hazards, did-map and (unless `--offline`) the gateway.

Global options go before the command: `--host`, `--port`, `--retries`, `--retry-wait`, `--allow-caution`, `--json` (on the commands that list it).

### Car-facing

| Command | Does |
|---|---|
| `./p4 test` | Offline tests against a simulated gateway (the whole suite: also run `pytest tool/tests` on the host) |
| `./p4 doctor` | Preflight self-check; `--offline` skips the gateway |
| `./p4 discover` | TesterPresent to every address 1000–1FFE; lists modules, new ones and missing ones |
| `./p4 identify 1316 1317` | Part numbers and serials (`all` = every catalogue module) |
| `./p4 whois 1316` | One-shot profile of an unknown module: usage mode, identity DIDs (masked ones as zeros, no text), stored/supported DTC counts and the closest cousins in `docs/did-map.csv` |
| `./p4 dtc 1316` | Stored and supported fault codes (`all` works too); `--names` labels from `catalogue/dtc.yaml`, `--json`. `--frames` adds the freeze frame of each code that failed and has none saved since its status changed, or is failing in this cycle; a code whose frame was refused twice is left out, and one not answered twice for a day. `--freeze D12345` reads only that code's freeze frame, `--extended D12345` only its extended data records (`--record NN` for one of them; several codes with commas). `--survey`, parked: more fault code requests (counts, narrower lists, first and latest codes, counters, the freeze frames the module names or else one per stored code, extended data of every stored code), with the lists before and after compared; it stops when a module goes silent, the connection drops, the car does not read Park, or the lists afterwards are gone or changed by more than a new cycle, and skips a module that gives no list |
| `./p4 read 1601:E37B,2B15` | Read chosen DIDs once; `--repeat N`, `--interval s`, `--json`. `--multi` sends one `0x22` with several DIDs (experimental: needs known lengths in `docs/did-map.csv`) |
| `./p4 scan 1316` | Which DIDs answer (default ranges ~6 min; `--ranges 0000-FFFF` ~45 min). Skips DIDs already answered in any earlier run, blocked/caution reads, hazards and suspects; `--rescan` overrides answered ones. If the module stops answering mid-scan while the gateway still answers, the reads it did not answer (up to five) are recorded as `suspect`: a re-run skips them, also with `--rescan`, and only `--paced` reads them again (a DID that answered OK before is never marked). A scan stopped with unanswered reads pending settles them the same way before it exits |
| `./p4 xscan 1212` | Not a read: scans one module listed in `catalogue/sessions.yaml` in the extended diagnostic session and lists what answers only there. Parked only (refuses unless the car reads P); saves the fault codes before and after, checks the session after every 100 DIDs and returns the module to the default session at the end or on any stop. Results in `runs/<date>/ext-<module>.jsonl`, kept out of the DID map. `--ranges` (default `0000-FFFF`), `--rescan` |
| `./p4 scan 1316 --dids-file candidates.txt` | Scan an explicit list (hex, spaces/commas, `#` comments, ranges allowed); `--names` labels the OK lines |
| `./p4 scan 1316 --adaptive-timeout` | Speeds up long silent ranges: after 20 DIDs with no answer in a row the per-DID timeout drops to 40% (min 0.2 s); every 50th DID is still probed at the full timeout and any answer restores it. Never applies to `--paced` |
| `./p4 scan 1316 --skip-silent-after 7` | Also skip DIDs that were silent within the last 7 days (resume a full-range scan without re-probing everything) |
| `./p4 scan 1317 --like 1316` | Try a sibling's answering DIDs |
| `./p4 scan 1316 --ranges D900-D9FF --paced 2` | Careful mode: one DID at a time, checks the module and the gateway still answer after each read, waits 2 s; stops at the first refusal, dropped connection or silence, records that DID as a hazard (scan never reads it again, even with `--rescan`, unless `clear-hazard` clears the record; add it to `catalogue/hazards.yaml` to block it everywhere) and reports how long the module took to come back. Stopping the scan (Ctrl-C, `docker stop`) after a read makes it sit out the rest of the pause (up to 1.5 s), check the module and record the real result; if the read itself was cut short, or more of the pause was left, the DID is recorded as `suspect`. `./p4 known 1301 --list` lists recorded hazards and suspects |
| `./p4 sweep --plan plan.yaml` | Run a scan plan unattended: slots in order, a bounded watch after each, progress after every slot in `runs/<date>/sweep.progress.json` and a `sweep.log` for the status site; `--dry-run` validates and prints ETAs, `--max-minutes` stops between slots, SIGTERM stops after the current slot. `--adaptive-timeout`/`--rescan`/`--skip-silent-after` apply to every slot; a slot may override `rescan`, `adaptive_timeout`, `timeout` |
| `./p4 known 1316 --list` | What has been found on a module, including DIDs that exist but refused, transient refusals and hazards (`--names` labels) |
| `./p4 clear-hazard 1301:EF02 --why "scan stopped during its pause"` | Clear a scan's hazard record for a read that did not upset the module (offline). The scan files are left alone: the clear is a line in `runs/<date>/hazard-clears.jsonl` and in the session log, and a hazard recorded later on the same DID still counts. Refused for reads blocked in `catalogue/hazards.yaml`. A clear lives in `runs/`, which is not synced: run it on every machine that keeps its own `runs/` (a machine without the clear keeps skipping the DID) |
| `./p4 watch 1316` | Poll all known DIDs and print changes. Leave the car alone for the first 20 s: whatever changes then is hidden as background noise (`--baseline 0` to skip) |
| `./p4 watch 1601:E37B,2B1A --interval 0.1 --baseline 0` | Poll chosen DIDs fast (`--mute 5` hides a value that blinks; `--keepalive 2` keeps the session alive through long intervals) |
| `runs/<date>/watch-<name>.log` | What a watch writes: a value when it is first read and when it changes, each line stamped to the millisecond (`2026-12-27T10:11:12.345+00:00`), and in the log only (never on the screen) a line after every finished pass, `pass 12: 0.412s, 10 answered, 0 failed`: the pass's number in that watch, how long its reads took, and how many gave a value and how many were refused or not answered. The lines between two pass lines belong to one pass (after a lost connection, only those from the `connected:` line on: the pass that was cut gets no line), and a DID with no line in a pass was read with its last value. Logs from before 2026-12-27 have whole-second stamps and no pass lines; every command reads both and gives the same for the same recording |
| `./p4 snapshot before 1316 1317`, do the action, `./p4 snapshot after 1316 1317`, then `./p4 diff before after` | Compare two moments |
| `./p4 mark "left front door"` | Timestamp an action in `local/session-log.md` and `runs/<date>/marks.jsonl` (works while a watch is running) |

A sweep plan is YAML — a list of slots, or `{slots: [...], parked: true}` to record the car state for the status site:

```yaml
parked: true
slots:
  - {module: "1601", ranges: "E300-E4FF", watch: "E37B,2B1A", watch_secs: 240}
  - {module: "1635"}                        # ranges defaults to the scan defaults; add paced: 0.5 for careful mode
  - {module: "1251", ranges: "", watch: "F18C"}   # empty ranges = watch-only slot
```

Unknown plan keys are an error (a typo cannot silently become a default). `--dry-run` prints what each slot would try, how many DIDs are already settled and a rough ETA without connecting or writing anything.

### Offline

| Command | Does |
|---|---|
| `./p4 hazards` | List blocked/cautioned reads and their evidence |
| `./p4 did E37B` / `./p4 did speed` | Look up a DID: registry name, matching signals, modules that answer |
| `./p4 signals` | List and validate the signal catalogue |
| `./p4 correlate 2026-11-11` | For each `mark` that day, the watch `CHANGE` lines from 2 s before to 15 s after (`--before`, `--after`) |
| `./p4 crosscheck --date DAY` | New runs against every earlier run and `catalogue/checks.yaml`: a table of proposed catalogue changes (bar met, contradicts C, new enum value, new lead), per-check results per day and overall, what is new per DID (values, ranges, failures; GPS, TPMS IDs and masked DIDs left out) and gaps such as "not read together". Pairs count polling passes, not seconds. It uses every source in `runs/` and lists them under Sources with the days and records used, or "absent", also when a source is missing only for a new day, and counts what it could not read or does not use: watch logs, snapshots, scans, marks (`marks.jsonl` and `local/session-log.md`, each mark once, the tools' own left out) and outside measures (`outside.jsonl`). Marked steps: for every Provisional signal on each module, the changes within 60 s after the latest mark before them, over all run days, when the DID was being polled at that mark; a change several logs saw counts once. It proposes a signal when a change and its reverse each followed two or more different marks (the marks' texts are in the row), at least 300 s without marks show that it does not change as often by itself, or, for a number that drifts, when it moved one way at every climate or charge start and back at every stop (two or more each) and windows away from any mark make that unlikely by chance (below 1 %). Time in which the watch was not polling is left out, and signals that could not be tested are named with the reason. A check against an outside measure pairs each outside value with the DID's nearest reading in any log, snapshot or scan and counts separate rises, and falls or holds; a value in another unit than the check names is not compared. One outside value out of line counts as a mismatch; a bar met only by earlier days is proposed too, marked as such. Pairs of DIDs from one snapshot or scan are listed on their own and do not count towards a bar. `--since DAY` takes every day from DAY on as new; `--write` saves `runs/<day>/crosscheck.md` (stays out of git). Never edits `catalogue/` or `docs/`, and never says a signal is C: that stays the owner's call |
| `./p4 strings 1316` | Readable text anywhere in the answered DIDs (plain, UTF-16, hex-wrapped), with VIN, SIM/IMEI, email and phone values masked (`--names` labels) |
| `./p4 flips A B C` | Values equal in snapshots A and C but different in B (`--snap-d D` confirms A==C!=B==D; `--all` keeps clocks/counters; `--short N`) |
| `./p4 changes watch-x.log` | `time key new-value` from a watch log's CHANGE lines (`--since`, `--until`, `--keys MOD:DID,..`, `--width N`, `--significant N` drops changes of N counts or fewer) |
| `./p4 findvalue A B --from X --to Y` | Byte/word positions decoding to X in A and Y in B (u8/u16/u32 BE/LE, x2/x10/x100, /2 /10 /100, offsets ±40, Kelvin*10); `./p4 findvalue A --value X` for one snapshot |
| `./p4 similar 1316` | Modules whose answered DIDs look most like this one's (`--top N`, `--refused`); `--families` clusters look-alike modules. `--identity` lists each close pair (overlap of `--min-shared` 0.8 or more, or an equal serial at any overlap; all modules, or those with the target) with its shared and shared rare DIDs (answered by 4 modules or fewer), whether the part-number DIDs (`F1AA`, `F1AB`, `F1A0`, `F12A`) are equal, and a serial verdict in words for `F18C` and for the copies inside `ED20` and `EDA0`: equal, different, placeholder, masked, not read, unreadable (a block that does not parse or holds more than one serial field) or not comparable. Parts and serials are compared within one run day only (the day is printed), serials are never printed, and `different` is reliable only when both modules were scanned by the same machine in the same session |
| `./p4 timein 1601:E3B5 --by 1601:E37B,1631:D003` | Seconds each value of one DID was current, split by the state of the others, from the change-only watch logs: a value counts from its line to the DID's next line, the next stop of polling or the last line of the log; time after a failed read goes to `unknown` rows. `--bands 1631:D003=0.001,10,80` puts a numeric DID into ranges (`--scale 1631:D003=0.0140625` first multiplies the raw value, `--signed MOD:DID` reads it as two's complement); `--date DAY` or `--since DAY` (default: every run day). It also prints the seconds it did not count (polling stopped, before every DID had a value, after a watch restart) and flags, but still counts, any single stretch longer than `--max-hold` (600 s). DIDs that are private or carry a serial (`ED20`, `EDA0`, `F13F`) are refused. Time in a state, not a repeat test |
| `./p4 stepsize 1601:E3E4 1675:D941 --floor 30` | Per DID, from the watch logs: lines used and skipped, distinct values, lines at zero, the smallest non-zero values, the common step, and the non-zero values below `--floor`. `--signed`; `--byte N --bytes N` takes one word out of a longer reply (bytes from 0); `--skip ffff,7fff` leaves out "not available" words; `--date`, `--since`. Replies of mixed lengths are reported by length unless `--bytes` is given; DIDs that are private or carry a serial (`ED20`, `EDA0`, `F13F`) are refused. The logs are change-only, so nothing below a floor is not proof the unit cannot report lower |
| `./p4 ledger vent`, `./p4 ledger 1A11:D961`, `./p4 ledger --now` | Every marked test, from `marks.jsonl` and `local/session-log.md`: when, its marks, the DIDs polled, each one's changes per direction at the steps, and what it still lacks for the same change at two steps each way (a step at which the value was already there is named, not counted). Without arguments one line per test; words or DIDs pick tests; `--now` is the newest test, for use while it runs; `--until DAY` shows what was known then. Whether marks were written before or after each step is decided per test from the changes and printed (`--marks-written` overrides it). Confirmed signals and values that flip about are only counted (`--all` lists them); private DIDs never show |
| `./p4 pair 1601:E38F 1635:489E` | Two readings paired by polling pass over all watch logs, with the line through them (slope, offset, errors), the share that is equal, the same per day, and the snapshots and scans that hold both. A pair is a pass in which either changed (in logs without pass lines, lines up to about a second apart count as one pass); nothing is paired across a new watch or in a pass that a lost connection cut short. "Moved" repeats the correlation with the second reading taken 60 and 300 s later: when that is as good, the two may only share a slow trend. |
| `./p4 copies displayed_soc_fine` | Other DIDs that hold the same bytes as a reading, at any place in the reply and in either byte order, in snapshots and in watch passes, with the share that would be equal by chance |
| `./p4 findseries 1635:4801`, `./p4 findseries app.odometer`, `./p4 findseries --values FILE` | Every place in every reply of every snapshot (1 to 4 bytes, both orders, signed too) that is a straight line of a reading, of an outside measure (as it stood at the time) or of the values in a file (lines of a time with its offset or a snapshot's name, then a number; the file has to be in this folder). Limits: `--worst` (largest error, 6 % of the range), `--least` (8 snapshots), `--distinct` (6 values). Each hit has its error against the series of later snapshots, and the last line says how many places fit the series turned round: what the search finds when there is nothing to find |
| `./p4 refsweep displayed_soc_fine 1601:E37B` | The reference sweep: for each reading, the DIDs that change with it against the number expected anyway, those that rise and fall with a number, and those whose value tells the states of a state apart, over all watch logs and snapshots. Of a reply of more than 4 bytes each of the first 16 is compared by itself. Each section counts the DIDs with too little data to be judged there. `--state` and `--number` say which it is; without them a reading with at most 10 values is a state |
| `./p4 events DD0A` | One DID's changes on every module from all watch logs (`CHANGE` lines, and `MUTED after` lines, which the watch writes in place of the `CHANGE` line of the change that mutes a key), grouped into car-wide events: a change with the same old -> new within `--gap` seconds (10) of that event's latest change (a change with no exact time counts at the time it was seen) joins it, whatever other changes fall between, unless its module is already in it (a flapping module starts a new one). A change with identical stamps in two logs (a copy such as `pi-watch-*`, or two watches) counts once (with the widest window when the copies disagree on its timing), and so does a counted line; the same line repeated within one log (several changes in one second) counts each time. One line per event (start time in UTC, old -> new, the modules, the logs), and under it the marks (`marks.jsonl` and copies such as `pi-marks.jsonl`, each time and text once) from `--window` seconds (120) before the start (for a change with no exact time, before the start of its window) to `--window` seconds after the event's latest change, with their offsets from the start; at most 10 per event, the nearest, then a count of the rest (`--json` lists them all). Some changes are listed with no exact time ("changed somewhere from" a lower bound on the DID's last good read: the later of the module's own last line of the DID and the gap or `ERROR` line, or the end of the run, less one pass, which is reads per pass × (the 1 s read timeout and up to 2 s spent draining late answers) plus 2 s; a module sending response-pending replies can stretch a pass past this, and a watch's `--interval` and `--keepalive` are not in the log, so with a non-zero interval windows start late; the unattended runner uses 0. A change counts as in the first pass after a reconnect until any key logs its second line since then, or that bound if sooner. A run lasts until the next watch starts, through its reconnects, and ends when the last of its connections that read every key (its first pass ended) stopped; a connection that read nothing, or dropped before its first pass ended, keeps the earlier stop, which can only widen a window; a run that overlaps an earlier one is never the one compared with, so two watches taking turns at the gateway can hide a change between runs, and two windows from them can list one change twice; stamps are whole seconds, so a run of another log that starts in the second an earlier run stopped is taken as overlapping, and runs of two logs that start in one second may be put in the wrong order): a value after a `no response`/`NACK` gap that differs from the one before it, a change in the first pass after a reconnect, and a value that differs between watch runs. For the last, each module's runs from all logs and days are put in time order and each run's first value is compared with the end value of the latest earlier run that had one (a run whose reads all failed is never the base): listed when that run is in the same log, counted and listed only with `--between-logs` when it is in another; a run that starts before an earlier one stops polling (a part copy) is not compared, and is counted (of two with the same start, the shorter). A change with no exact time is dropped, and counted, when the exact changes of the module in its window (from any log and day read), in time and file order, form one unbroken chain from its old value to its new one; two changes of one second that no log holds both of have no known order, so such a window keeps its change. Other lines to or from a gap are counted, not listed; `noisy` and `baseline-noise` lines are counted and their modules named, not listed. A DID that is private on any module, or carries a serial (`ED20`, `EDA0`, `F13F`), shows `[hidden]` values on every module; a value the identifier mask would change, or whose text (ASCII, UTF-8, UTF-16 or hex-wrapped, anywhere in it) holds an identifier, shows as `[number hidden]`. Bare `HH:MM:SS` stamps are taken as UTC (right while the UK is on GMT), and so is a mark time with no offset. With no events it says whether there were no watch logs, the DID was not watched, its lines could not be read, it changed only between separate logs, it changed only in hidden lines, or it never changed. `--date DAY` (repeatable or a comma list; default: every run day; the day is matched in UTC: the folders of the day before and after are read too, and older days' logs (a watch writes into its start day's folder through any number of midnights), and marks of the folders read and of every day each listed change's mark window reaches; a day is allowed when a folder exists on or before the day after it, and only logs with lines on the day are counted), `--module MOD` (repeatable or a comma list; also limits the counts) |
| `./p4 scandiff 1601` | Which DIDs of a module changed status between two run days (`--day-a`, `--day-b`) |
| `./p4 dtcdiff 1601` | Which stored fault codes appeared or cleared between two run days |
| `./p4 dtclog` | Every fault code status in `runs/` over time, for all modules or those named: each real change with the two reads it fell between, and only a count of the changes a new cycle makes (status `40` coming and going at a wake; `--all` lists them). Dates each code from the clock and odometer in its freeze frame, and lists failed codes with none. `--code D12345` gives every status one code had |
| `./p4 ranges --module 1601` | Suggested `--ranges` specs from answered DIDs, per module or an `--all` union; reports how much `DEFAULT_RANGES` already covers |
| `./p4 tree` | DID coverage per module as a 0x1000-block bar |
| `./p4 runs` | Run days with scan/DTC/watch counts and size |
| `./p4 export --format json` | Export recorded DID facts (masked values stay zeros, and so do the identifiers inside `ED20`, `EDA0` and `F13F`); JSON carries `export_schema`, the car `release` and `release_read_on` (month of the latest stored `1001:D0D0` read; rows can be older) and the tool commit. `--format csv --out file`; `--no-data` leaves out every value (for sharing) |
| `./p4 report 2026-11-13` | Markdown summary of a run day: scans, DTCs, watches, marks |
| `./p4 didmap` | Regenerate `docs/did-map.csv` and `docs/coverage.csv` (per module: DIDs tried, answering, refused; counts only) from `runs/`; `--check` exits 1 when either is stale |
| `./p4 import-legacy` | Convert the 2026-11-10 text sweeps and poll logs in `local/reads/` into `runs/` |

`pair`, `copies`, `findseries` and `refsweep` take a signal id (`id@MODULE` when several modules have it), a `MODULE:DID` or some bytes of one (`1650:EE13@1+2`: two bytes from byte 1, counted from 0), and `--date` or `--since`. What they find is a lead: a match in the logs alone is at most Provisional. They read `runs/` through an index in `local/index/`, which is made on first use (about 15 s for 900 MB), follows every change in `runs/` by itself, holds no private DID and can be deleted at any time.

`--json` is available on `hazards`, `did`, `read`, `known`, `strings`, `signals`, `whois`, `dtc`, `dtclog`, `diff`, `similar`, `timein`, `stepsize`, `events`, `ledger`, `ranges`, `scandiff`, `dtcdiff`, `runs`, `tree`, `doctor` and `export`.

The tool can only send UDS reads (0x22, 0x19, 0x3E). Anything else, and any blocked or (without `--allow-caution`) caution read, is refused in `tool/p4doip/client.py` before it reaches the socket, and the tests cover that. One exception, which is not a read: `./p4 xscan` asks a single module for the extended diagnostic session (`10 03`) and back (`10 01`). Only those two requests exist, only for modules listed in `catalogue/sessions.yaml`, never for a broadcast address, and the driver assistance computer (`1301`), which plain reads have knocked off the network, can never be listed. Every other module, brakes and airbags included, is refused until it is approved by name in that file. Writes, routines and security access stay refused in every session. Every command except the offline ones shares the container name `p4-live`, so a second one fails instead of knocking the first off; `docker stop p4-live` frees the gateway. The offline ones listed in `./p4` run with no network at all (`--network none`). Disconnect any other diagnostic tool first.

## Status site

`web/` builds a small read-only page for a second screen during a session:

```sh
docker build -t p4-web web
docker run --rm --name p4-web -p 127.0.0.1:8088:8088 \
  -v "$PWD":/w:ro -v p4-web-srv:/srv -e P4_WEB_HOST=0.0.0.0 p4-web
# http://localhost:8088  (Live: /live.html)
```

**It shows raw car data unfiltered, including the GPS position, records that contain the VIN, and the TPMS sensor IDs. Run it only on a trusted private network; never publish it or forward its port to the internet.** It regenerates every 20 s from `runs/` (`sweep.progress.json`, `sweep.log`, scans, watches, marks) and serves the live DID view from the newest watch log. Inside the container it binds `0.0.0.0` so Docker can publish it; publish it on `127.0.0.1` only unless you intend the LAN to see the pages. The generator and server take `P4_WEB_W`, `P4_WEB_OUT`, `P4_WEB_SCANLOG`, `P4_WEB_HOST` and `P4_WEB_PORT` if you run them directly.

The Now page (`/now.html`) shows what the unattended recorder is doing. Where `local/sup/heartbeat.json` exists it also shows the in-car laptop's own state with its age: job and expected end, recording or not, car awake, last pull, laptop battery and mains, disk, Bluetooth and radio receiver. The file is a small JSON object with `t` (epoch seconds) and those fields; a missing file hides that part, and a field it leaves out shows as `?`.

## Development

```sh
python3 -m pip install -r tool/requirements-dev.txt
pytest tool/tests                 # offline, simulated gateway (pyproject sets PYTHONPATH)
ruff check tool/p4doip web scripts
mypy tool/p4doip
shellcheck p4 scripts/*.sh web/start.sh
scripts/prepublish-check.sh
```

`./p4 test` runs the same suite in the image. Contributors: work on a branch in a fork and open a pull request; run the prepublish check and the tests before every push. CI does all of the above, builds the image, and enforces 87 % line coverage on `tool/p4doip`.

To capture alongside, tcpdump needs capture rights on the adaptor (`CAP_NET_RAW`), e.g. `sudo tcpdump -i <adaptor> -s 0 -U -w captures/doip-%Y%m%d-%H%M%S.pcap -G 1800`. Pcaps contain the VIN.

## Releases

A release is a discovery log entry, not a software build: no assets, just notes. After a session at the car:

1. Add an entry at the top of `DISCOVERIES.md`, headed `## YYYY.MM.DD - <title>`, covering new signals (with C/P), modules identified, hazards, corrections and what was looked for but not found. Update `catalogue/` and `docs/` in the same change; add any new hazard to `catalogue/hazards.yaml` and regenerate the DID list with `./p4 didmap`.
2. Merge it to `main` with CI passing.
3. Run `scripts/release.sh YYYY.MM.DD` on an up-to-date, clean `main`. It runs the pre-publish check, tags the version and creates a GitHub release whose notes are that entry. A second release on the same day uses `YYYY.MM.DD.2`.
4. Check the public site: the Pages workflow for that `main` commit must succeed, and the live site must show the release's new and changed signals and findings. If a new kind of data does not appear, update the site builder (`tool/p4doip/site/`) in the same release.

## Licence

MIT, see `LICENSE`.
