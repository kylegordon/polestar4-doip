# DID-transfer ledger (T01-T36): verdicts, evidence, procedures

The single source of truth for same-DID transfer work. One section per candidate; ids are stable. T01-T34
are the candidate rows of the old `did-transfers.md` in its table order, family by family; T35-T36 are the
`DD0A`/`DD01` widenings proposed in the same document. Method rules and the divergence traps live in
[did.md](did.md); runbooks and offline procedures in [did-sessions.md](did-sessions.md); paste-ready entry
drafts in [did-entries.md](did-entries.md), keyed by the same T-ids.

Verdicts follow the 2026-11-13 audit of every candidate row against repo evidence only (`findings.md`,
`DISCOVERIES.md`, `modules.md`, `did-leads.md`, `catalogue/signals.yaml` (comments included) and
`did-map.csv`). `runs/` is present in this checkout: Session D was run against it on 2026-12-07 and each row
carries its result ("Result (2026-12-07)"). Verdict vocabulary (audit term in parentheses):

- **integrated** — CONFIRMABLE-NOW (integrated): already in `catalogue/signals.yaml` on documented
  per-module behaviour; nothing to do.
- **confirmable-now** — CONFIRMABLE-NOW: per-module behaviour in the repo in both directions of the decode
  (or counter movement) and raws quotable for examples. Can be labelled in `catalogue/signals.yaml` today.
- **settle-from-data** — CONFIRMABLE-FROM-EXISTING-DATA: no car time needed; confirmation is the stated
  diff over already-recorded sessions in `runs/`; every such row names its comparison and pass criteria.
- **needs-session** — NEEDS-SESSION: the confirming watch/snapshot needs new car actions; the session named
  in [did-sessions.md](did-sessions.md) is still the test.
- **ruled-out** — RULED-OUT: the answer length in `did-map.csv` cannot hold the decode span, or (since
  2026-12-07) the recorded data shows the value does not match the source module's.
- **superseded** — the module got its own signal, or the DID is already catalogued with another meaning.

Bar applied: "the DID answers and the family matches" is not evidence; a documented per-module observation
is (the `1631:E307` pull-away bursts count). Catalogue rules hold throughout: C needs the same change twice
in both directions (`catalogue/signals.yaml header`), a C module must be status confirmed in
`catalogue/modules.yaml` (`tool/tests/test_catalogue.py test_modules_with_confirmed_signals_are_marked_confirmed`), and every example must be a real quoted raw
that decodes to the stated value (`tool/tests/test_catalogue.py test_every_signal_has_an_example to test_example_decodes_to_recorded_value`).

Note the tension with the method rules in [did.md](did.md) (a transfer must not enter `signals.yaml` until
its own test passes on that module): the confirmable-now verdicts override that where the recorded
per-module evidence already shows what the test would check — the main session decides with eyes open.

Where things stand (2026-12-07, after Session D against `runs/`): **8 integrated** (T02, T08-T11, T34,
T35/T36), **16 ruled-out** (T23, T25, T26, T29, T33 by length; T03, T05, T20, T21, T22, T24, T27, T28, T30,
T31, T32 by the recorded data), **3 superseded** (T06, T07, T14), **9 needs-session** (T01, T04, T12, T13,
T15, T16, T17, T18, T19), 0 settle-from-data.

Car sessions still required (9 rows): the drive dual-watch (`D003` -> `1637`, T01; `E319` -> `1631` with
`1637:E319` and `1635:4802` in the same watch, T04), the rail-swing pass with `1301` added (`D112`, T12), the
seat sessions (`40A3`/`40A8` -> `1A27`/`1A29`, T13, T15, T16) and the EPB shift session (`2B1A`/`2B15`/`2B20`
-> `1701`, T17-T19).

## Drive unit (`1631`/`1637`/`1601`) — T01-T05

`1631` is the front drive motor controller, `1637` the rear (`docs/findings.md § 1631`). `E307`/`E303`
on `1631` are active only when the front motor drives (`docs/modules.md row 1631`), so the transferred label there
is per-motor engagement, not gear engagement. (Superseded 2026-12-07: `1631` is the front drive motor
controller, and `E307` also reads `02` at a standstill with no motor speed, so it is not simply "front motor
drives"; see `docs/findings.md` `1631`.)

### T01 — `D003` -> `1637` (vehicle_speed, C on `1631`)

Family: drive unit. Verdict: **needs-session**.
Evidence: decode `signals.yaml id vehicle_speed`; answers, 2 B, holds the u16 (`did-map.csv 1637,D003`); no `1637:D003`
behaviour anywhere (`findings.md § 1637` covers only `E307`/`E319`/`EEC4`).
Procedure: Session A (the drive-transfer watch, step 2; pass criteria there) — the dual watch; pass =
`1637` raw equals `1631` raw (x 0.0140625) at all speeds, up and back. Offline pre-check: Session D §10
(a whole drive both ways = the C bar; a mismatch = ruled out).
Entry: [did-entries.md](did-entries.md) T01 (AFTER-SESSION).

### T02 — `E307` -> `1631` (front_drive_engaged, P)

Family: drive unit. Verdict: **integrated** 2026-11-13 as `front_drive_engaged` (P, separate entry — on
1631 the meaning is per-motor engagement, dropping out in Range cruising, not 1637's gear engagement;
the C-extension draft in did-entries.md is superseded). 2026-12-07: renamed "Front drive unit active"
(inactive/active) after `02` was found at a standstill; the per-motor reading below is superseded.
Evidence: decode `signals.yaml id drive_engaged`; `findings.md § 1631`: goes `01` -> `02` on the 2026-11-11
drives (and reads `02` in the 2026-11-14 Performance and R snapshots) — `01` is the rest state, so both directions are on
record; 1 B (`did-map.csv 1631,E307`). Raws: `01` inactive, `02` active (`front_drive_engaged`) — complete 1-byte
payloads quoted at `findings.md § 1631`. Integrated final: any C needs its own test of the new meaning.
Procedure: label at **P** (not enumerated twice each way; the Range-cruise watch makes C — `1631` must
return to `01` while cruising in Range (front motor disconnect, `DISCOVERIES.md entry 2026.11.13`) and go `02` on each
pull-away, while `1637` stays `02` through R/D: Session A). Per the family preamble, the `1631` meaning is
front-motor engagement, not R/D: a `1631`-specific entry is the honest form; the `did-leads.md § 1. Catalogue-ready now` extension
would carry the entry's C on `1637`'s evidence. `1631` is confirmed (`modules.yaml addr 1631`), so either form
passes the module test.
Entry: [did-entries.md](did-entries.md) T02/T03 (closed).

### T03 — `E307` -> `1601`

Family: drive unit. Verdict: **ruled-out (data)**.
Result (2026-12-07): `1601:E307` reads `80` throughout, with no change in any of 53 drive watches
(`runs/2026-11-12` to `2026-11-21`, `watch-unattended-drive-*.log`; e.g. 2026-11-15 10:56:33 `80` at 107.5 km/h).
`80` is not in the `01`/`02` map: not the drive-engaged flag. Added to the divergence traps in [did.md](did.md).
Evidence: answers, 1 B (`did-map.csv 1601,E307`); no behaviour in `findings.md § 1601`.
Procedure: Session A (parked P<->R<->D cycles, step 3, plus the drive watch) — the T03 watch; must hold a
consistent value through parked P<->R<->D and track one meaning twice each way; anything else is not the
same signal.
Entry: [did-entries.md](did-entries.md) T02/T03 (closed).

### T04 — `E319` -> `1631` (torque_direction, C on `1637`)

Family: drive unit. Verdict: **needs-session** (was settle-from-data).
Result (2026-12-07): `01` is on record — `1631:E319` went `01` -> `00` at 19:29:53, 19:30:58, 19:36:50 and
19:41:37 and back at 19:30:06, 19:31:50, 19:38:40 and 19:43:41 (`runs/2026-11-11/watch-drive2.log`,
`watch-drive3.log`), each at the same second as a `1631:E307` change (`00` only while `E307` = `02`). So it may
mean "front unit inactive" rather than regen; neither log holds `1637:E319` or `1635:4802`. UNCLEAR: needs a
watch of `1631:E319` with `1637:E319` and `1635:4802` (Session A).
Evidence: decode `signals.yaml id torque_direction`; `findings.md § 1631`: reads `00` in the bursts — the traction side
only; the regen `01` is not on record for `1631`; 1 B (`did-map.csv 1631,E319`); amendment pending
`did-leads.md § 1. Catalogue-ready now`.
Procedure: Session D §10 — the 2026-11-13 drive watch that sampled `1631:E319` (source of the bursts,
`runs/` on the capture machine) against `1637:E319` / pack-current sign in the same log; pass =
`1631:E319` flips `00`<->`01` with the current sign at least twice each way, the `findings.md § 1637` standard
for `1637` (22 of 25). If the log lacks regen windows: the T04 drive watch (Session A). Landing
`did-leads.md § 1. Catalogue-ready now` today would rest on one direction only.
Entry: [did-entries.md](did-entries.md) T04/T05 (AFTER-SESSION).

### T05 — `E319` -> `1601`

Family: drive unit. Verdict: **ruled-out (data)**.
Result (2026-12-07): `1601:E319` reads `00` with no change in the same 53 drive watches, which hold 36
negative (regen) and 364 positive `1635:4802` reads: it does not follow `1637:E319`.
Evidence: answers, 1 B (`did-map.csv 1601,E319`); no behaviour in `findings.md § 1601`.
Procedure: Session A (pass criteria there) — must match `1637:E319` flips twice each way. Offline:
Session D §10 (only parked-cycle consistency can come from logs; expect no hit).
Entry: [did-entries.md](did-entries.md) T04/T05 (ruled out).

## Steering set (`1670`/`1672`/`1676`) — T06-T07

### T06 — `3019` -> `1670` (steering_angle, C on `1672`)

**2026-11-16:** not the same decode: `1670:3019` = `0x3853` - 0.5614 x `1672:3019` (findings.md `1670` section); see did-entries.md T06/T07.

Family: steering set. Verdict: **superseded** (2026-12-07).
Result (2026-12-07): the lock-to-lock sweep ran on 2026-11-20 (T2, `local/session-log.md` 18:24:32-18:25:49, full
lock left and right twice each; `runs/2026-11-20/watch-steer-t2.log`: `1670:3019` about `0x273d` at left lock,
`0x4937` at right lock, `0x3832` centred; `1676` within 0-2 counts) but without `1672` in the watch. The transfer
is superseded by an own `1670`/`1676` signal (`steering_angle_raw_psc`, raw counts, centre `0x3853`, C). What
remains is a sweep with `1672` in the same watch to fix the scale.
Evidence: `findings.md`, `1670` section: `0x3853` - 0.5614 x `1672:3019` (opposite sign), so the `1670` scale
is not established; no raw quoted anywhere; 2 B, holds the s16 (`did-map.csv 1670,3019`); source decode P, scale
approximate (`signals.yaml id steering_angle`).
Procedure: Session A — the lock-to-lock watch (full lock-to-lock sweep both ways). Cheaper pre-check on the
capture machine: the paired `1670`/`1672` drive log behind `findings.md § 1670`; a constant offset through
left and right steering would pre-verify, full-lock extremes still need the session. Offline: Session D §10
(grep plus the steering snapshot fallback).
Entry: [did-entries.md](did-entries.md) T06/T07 (superseded).

### T07 — `3019` -> `1676`

Family: steering set. Verdict: **superseded** (2026-12-07; see T06).
Evidence: `findings.md`, `1676` section: within 1 count of `1670:3019` across 11 snapshots; 2 B (`did-map.csv 1676,3019`);
`did-leads.md § 3. Interpreted but needs a capture-machine read`.
Procedure: Session A — the same sweep watch; must track the full sweep alongside `1670`/`1672`, both
directions. Offline: Session D §10.
Entry: [did-entries.md](did-entries.md) T06/T07 (superseded).

## Module supply voltage (`D112`) — T08-T12

The one cross-family class: each module's own 12 V reading. Known decode is `x 0.08 V` on `1C01`, tracking
`1701:F442` at r 0.98-1.00 when the rail swings (`catalogue/signals.yaml id srs_supply_v`).

T08-T11 are integrated into `srs_supply_v` (`catalogue/signals.yaml id srs_supply_v`) on the
`findings.md` §§ 1316, 1317, 1344, 1672 + `DISCOVERIES.md entry 2026.11.13` notes (`did-leads.md § 1. Catalogue-ready now`) — the project precedent
for integrating a transfer on documented per-module behaviour without a dedicated session. Nothing to do;
the entry's example raw `b2` -> 14.24 V is the `1C01` reading (`signals.yaml id srs_supply_v`); examples are per-entry —
no per-module raw for the four is quoted anywhere in the repo.

### T08 — `D112` -> `1316` (srs_supply_v)

Family: module supply voltage. Verdict: **integrated**.
Evidence: answers, 1 B (`did-map.csv 1316,D112`); `findings.md § 1316` (supply x 0.08 V, as on `1C01`);
`DISCOVERIES.md entry 2026.11.13`; `signals.yaml id srs_supply_v`; `did-leads.md § 1. Catalogue-ready now`.

### T09 — `D112` -> `1317`

Family: module supply voltage. Verdict: **integrated**.
Evidence: answers, 1 B (`did-map.csv 1317,D112`); `findings.md § 1317`; `DISCOVERIES.md entry 2026.11.13`; `signals.yaml id srs_supply_v`;
`did-leads.md § 1. Catalogue-ready now`.

### T10 — `D112` -> `1344`

Family: module supply voltage. Verdict: **integrated**.
Evidence: answers, 1 B (`did-map.csv 1344,D112`); `findings.md § 1344`; `DISCOVERIES.md entry 2026.11.13`; `signals.yaml id srs_supply_v`;
`did-leads.md § 1. Catalogue-ready now`.

### T11 — `D112` -> `1672`

Family: module supply voltage. Verdict: **integrated**.
Evidence: answers, 1 B (`did-map.csv 1672,D112`); `findings.md § 1672`; `DISCOVERIES.md entry 2026.11.13`; `signals.yaml id srs_supply_v`;
`did-leads.md § 1. Catalogue-ready now`.

### T12 — `D112` -> `1301`

Family: module supply voltage. Verdict: **in the catalogue (P)** since 2026-12-31, inside `srs_supply_v`.
Evidence: within 0.25 V of the unit's own `DD02` in 27 snapshots on 11 days, 11.8 to 14.9 V, r 0.997. The result below compared modules read minutes apart.
Result (2026-12-07): snapshots show `1301:D112` not following the rail (2026-11-22 post-update: `1C01` `9c`,
`1301` `ae`); in all 9 paired snapshots `1301` reads only `ae`/`af` while `1C01` spans `9c`-`b3`. Superseded
by the line above; the Session B3 rail swing is the route to C.
Procedure: Session B3 — the rail-swing pass with `1301` added (safe: `EE13` and `EE14` are refused there and this pass reads neither,
`findings.md § 1301`); pass = tracks `1701:F442` x 0.08 twice each way, loads on then off. Offline pre-check:
Session D §8 (BOTH*).
Entry: [did-entries.md](did-entries.md) T12 (AFTER-SESSION).

## Seats (`1A27`/`1A28`/`1A29`) — T13-T16

### T13 — `40A3` -> `1A27` (pass_seat_slide, P on `1A28`)

Family: seats. Verdict: **needs-session**.
Evidence: answers, 14 B like `1A28` (`did-map.csv 1A27,40A3` vs `1A28,40A3`) — offset 6 len 2 fits
(`signals.yaml id pass_seat_slide`); `findings.md § 1A27`: "Leads: none".
Procedure: Session B2 — parked fore/aft move with marks; pass = steps and rises moving forward. Recorded
data: Session D §11 (no recorded stimulus).
Entry: [did-entries.md](did-entries.md) T13/T14 (AFTER-SESSION).

### T14 — `40A3` -> `1A29`

Family: seats. Verdict: **superseded** (2026-12-07).
Result: `1A29:40A3` carries rear backrest recline (bytes 2-3 and 8-9; `rear_recline_left`/`_right`, P,
DISCOVERIES 2026.11.14), not seat slide. Added to the divergence traps.
Evidence: answers, 16 B vs `1A28`'s 14 B (`did-map.csv 1A29,40A3`) — the offset may sit elsewhere;
`findings.md § 1A29`: only `41F4` noted.
Procedure: Session B2 — whatever rear-seat adjustment exists; if none moves it, the bench shift + snapshot
diff is the only mover. Recorded data: Session D §11.
Entry: [did-entries.md](did-entries.md) T13/T14 (T14 superseded).

### T15 — `40A8` -> `1A27` (pass_seat_switches, P on `1A28`)

Family: seats. Verdict: **needs-session**.
Evidence: answers, 3 B (`did-map.csv 1A27,40A8`); `findings.md § 1A27`.
Procedure: same session as `40A3` (Session B2); pass = bit `40` of byte 1 sets only while the forward
switch is held (`signals.yaml id pass_seat_switches`). Recorded data: Session D §11.
Entry: [did-entries.md](did-entries.md) T15/T16 (AFTER-SESSION).

### T16 — `40A8` -> `1A29`

Family: seats. Verdict: **needs-session**.
Evidence: answers, 3 B (`did-map.csv 1A29,40A8`); `findings.md § 1A29`.
Procedure: Session B2; a rear switch press (if any) must set the same bit, else leave unlabelled. Recorded
data: Session D §11.
Entry: [did-entries.md](did-entries.md) T15/T16 (AFTER-SESSION).

## Parking brake (`1601` -> `1701`) — T17-T19

They share 60 DIDs (8 of them rare; `docs/did-map.csv`), but the divergence traps
([did.md](did.md)) show a shared DID can still differ, so these are real tests, not formalities.

### T17 — `2B1A` -> `1701` (epb_position, C on `1601`)

Family: parking brake. Verdict: **needs-session** (plausibility weak).
Result (2026-12-07): one partial pass is recorded (`runs/2026-11-20/watch-settings.log`): `1701:2B15` `01` ->
`03` at 18:22:39 and back at 18:23:20; `1701:2B1A` `0108` -> `0210` -> `0108` (2 bytes, not a truncation of
`1601`'s map); `1701:2B20` `000005cf` -> `000005d0` at 18:23:20 while `1601:2B20` stepped `5c9` -> `5ca`
(18:12:36) and `5ca` -> `5cb` (18:22:43): 6 above it for the first 4 s that both were read, then 5, then 4 for 37 s, then 5 again. At that second step `1701`
counted 37 s after `1601`. 58 snapshots show it 5 or 6 above (T19). The value-key hypothesis does not
match. Session B1 still needed.
Evidence: answers, 2 B (`did-map.csv 1701,2B1A`) vs `1601`'s 4 B (`did-map.csv 1601,2B1A`) — the 4-byte value map
(`signals.yaml id epb_position`) cannot be read off a 2-byte answer as written; an offset/len variant would be needed.
Procedure: Session B1 — the five P<->D shift watch (the automatic EPB release/apply, `findings.md § 1601`);
pass = `1701` steps through the same applied/releasing/applying/released values in step with `1601`.
Logs to 2026-12-28 (looked at 2026-12-31): `0042`, `0084` and `0108` match applied, applying and released on `1601` in four logs; catalogued as
`epb_position_bscm`, P. `0210` is still unknown.
Recorded data: Session D §11.
Entry: [did-entries.md](did-entries.md) T17 (AFTER-SESSION; new signal id `epb_position_bscm`).

### T18 — `2B15` -> `1701` (epb_lamp, C on `1601`)

Family: parking brake. Verdict: **needs-session**.
Evidence: answers, 1 B like `1601` (`did-map.csv 1701,2B15` vs `1601,2B15`); decode `signals.yaml id epb_lamp`.
Procedure: same session (Session B1); pass = `00`/`03`/`01` in step with `1601`. Recorded data: Session D §11.
Entry: [did-entries.md](did-entries.md) T18 (AFTER-SESSION).

### T19 — `2B20` -> `1701` (epb_operations, C on `1601`)

Family: parking brake. Verdict: **needs-session**.
Evidence: answers, 4 B like `1601` (`did-map.csv 1701,2B20` vs `1601,2B20`); decode `signals.yaml id epb_operations`.
Procedure: same session (Session B1); pass = the counter gains one on each release, in step with `1601`.
Offline pre-check: Session D §9 (BOTH*). Since 2026-12-28 in the catalogue as `epb_operations_bscm` (P): it reads 5 or 6 above `1601`'s.
Entry: [did-entries.md](did-entries.md) T19 (AFTER-SESSION).

## Battery/charger-range DIDs (`EE02`, `EE07`, `EE71`, `EE72`, `EE13`) — T20-T33

Decoded on `1635` (`EE02`, `EE07`, `EE13`) and `1650` (`EE71`, `EE72`). These answer on unrelated modules
too, so family membership is weak; the tests are snapshot diffs against the known module, and a candidate
that diverges is just another trap. `1656` is noted to answer battery-range DIDs (`docs/findings.md § 1656`).

### T20 — `EE02` -> `1650` (low_volt_rail_bms, P on `1635`)

Family: battery/charger-range. Verdict: **ruled-out (data)**.
Result (2026-12-07, Session D §5): 12 paired snapshots (2026-11-11 to 2026-12-05): `1635:EE02` read `3675`-`3a06`
(13.6-14.8 V); `1650:EE02` read `100b`-`1014`, never equal.
Evidence: decode `signals.yaml id low_volt_rail_bms`; answers, 2 B, holds the u16 x 0.001 (`did-map.csv 1650,EE02`); no
`1650:EE02` behaviour in `findings.md § 1650`.
Procedure: audit session: the parked rail-swing pair, twice each way (car commands in the T20 draft);
cheaper pre-check on the capture machine: paired `1635`/`1650` `EE02` in the 2026-11-12 charge-window
captures (`findings.md § 1635`, `1650`), if sampled — the full offline procedure is Session D §5 (the recorded
snapshots span standby and car-on states, so the rail-swing pair may come free).
Entry: [did-entries.md](did-entries.md) T20/T21/T22 (ruled out).

### T21 — `EE02` -> `1C01`

Family: battery/charger-range. Verdict: **ruled-out (data)**.
Result (2026-12-07): `1C01:EE02` bytes 0-1 read `e1ab`/`b3c1` (constant) in the same snapshots.
Evidence: answers, 35 B block — bytes 0-1 only (`did-map.csv 1C01,EE02`).
Procedure: same pair with `1C01` added (Session D §5; car commands in the T20 draft).
Entry: [did-entries.md](did-entries.md) T20/T21/T22 (ruled out).

### T22 — `EE02` -> `1301`

Family: battery/charger-range. Verdict: **ruled-out (data)**.
Result (2026-12-07): `1301:EE02` bytes 0-1 read `3861`/`3836`; they do not track `1635:EE02`.
Evidence: answers, 64 B block — bytes 0-1 only (`did-map.csv 1301,EE02`).
Procedure: same pair with `1301` added (Session D §5); safe, `findings.md § 1301`.
Entry: [did-entries.md](did-entries.md) T20/T21/T22 (ruled out).

### T23 — `EE02` -> `1601`

Family: battery/charger-range. Verdict: **ruled-out**.
Evidence: answers, 1 B (`did-map.csv 1601,EE02`) — cannot hold the u16 x 0.001 V decode (needs 2 B).
Note: expected: different content — at best a 0.1 V-step supply like the `D904` lead (`findings.md § intro`), not
the decode. Length-settled (Session D §2): the single byte could still be a coarser encoding — a different
hypothesis, not this transfer.
Entry: no draft (length-ruled-out).

### T24 — `EE07` -> `1301` (outside_temp_becm, P on `1635`)

Family: battery/charger-range. Verdict: **ruled-out (data)**.
Result (2026-12-07, Session D §6): 8 readable paired snapshots: `1301:EE07` bytes 0-1 = `0200` every time while
`1635:EE07` ranged `141e`-`170c` (1.5-9.0 °C): the row's own fail criterion.
Evidence: answers, 33 B block — bytes 0-1 can hold the u16 x 0.01 - 50 (`did-map.csv 1301,EE07`); decode
`signals.yaml id outside_temp_becm`; `1301` was swept to just below `EE13` on 2026-11-10/2026-11-11 and read again since
(`DISCOVERIES.md entry 2026.11.12.1`, `entry 2026.11.12`).
Procedure: Session D §6 — every recorded `1301:EE07` payload in `runs/` against `1635:EE07` from the same
sessions; pass = bytes 0-1 within a few counts of `1635:EE07` at every compared moment, warm and
cold-soaked; fail = drifts away from the `1635` value (module-local temperature, the trap pattern). If
`runs/` holds only one `1301:EE07` moment, needs the two-snapshot session (Session C2).
Entry: [did-entries.md](did-entries.md) T24 (ruled out).

### T25 — `EE07` -> `1601`

Family: battery/charger-range. Verdict: **ruled-out**.
Evidence: answers, 1 B (`did-map.csv 1601,EE07`) — cannot hold the u16.
Note: expected: ruled out. Length-settled (Session D §2); Session C2 expects the same.
Entry: no draft (length-ruled-out).

### T26 — `EE07` -> `1650`

Family: battery/charger-range. Verdict: **ruled-out**.
Evidence: answers, 1 B (`did-map.csv 1650,EE07`) — cannot hold the u16.
Note: expected: ruled out. Length-settled (Session D §2); Session C2 expects the same.
Entry: no draft (length-ruled-out).

### T27 — `EE71` -> `1635` (charge_energy_counter, P on `1650`)

Family: battery/charger-range. Verdict: **ruled-out (data)**.
Result (2026-12-07, Session D §4): 12 paired snapshots: `1635:EE71` bytes 0-2 = `ffffff` every time while
`1650:EE71` rose `00b166` -> `00bfdb`.
Evidence: decode `signals.yaml id charge_energy_counter`; answers, 24 B block — bytes 0-2 could hold the u24 x 0.1 kWh counter
(`did-map.csv 1635,EE71`); both modules read on 2026-11-12 and 2026-11-13 (`findings.md § 1635`, `1650`; full
`1650` sweep `DISCOVERIES.md entry 2026.11.13`).
Procedure: Session D §4 — paired `1635:EE71` (bytes 0-2) and `1650:EE71` across the recorded sessions in
`runs/`; pass = equal counts at each paired moment and equal rise across the 2026-11-12 charge (one count
per ~55 s at 7 kW, `findings.md § 1650`); fail = any divergence. Car fallback: Session C1 (one AC charge
watch).
Entry: [did-entries.md](did-entries.md) T27/T28 (ruled out).

### T28 — `EE71` -> `1A01`

Family: battery/charger-range. Verdict: **ruled-out**.
Result (2026-12-07): `1A01:EE71` is `steering_wheel_heat` (C, byte 1 `02` on; DISCOVERIES 2026.11.14). Its
200-byte payload holds flag bytes (`000200`, `040000`, `000000` at 0-2), never the `1650` counter (10 paired
snapshots, none equal). Added to the divergence traps.
Evidence: answers, 200 B block — bytes 0-2 only (`did-map.csv 1A01,EE71`); `1A01` scanned 2026-11-12 and 2026-11-13
(`DISCOVERIES.md entry 2026.11.12.2`, `entry 2026.11.13`).
Procedure: same comparison and pass criteria (Session D §4). Car fallback: Session C1.
Entry: [did-entries.md](did-entries.md) T27/T28 (ruled out).

### T29 — `EE72` -> `1635` (last_charge_avg_power, P on `1650`)

Family: battery/charger-range. Verdict: **ruled-out**.
Evidence: decode `signals.yaml id last_charge_avg_power`; answers, 1 B (`did-map.csv 1635,EE72`) — cannot hold the u16 W decode.
Note: expected: ruled out; the source decode is itself weak (`findings.md § 1650`). Length-settled
(Session D §2).
Entry: no draft (length-ruled-out).

### T30 — `EE72` -> `1A01`

Family: battery/charger-range. Verdict: **ruled-out (data)**.
Result (2026-12-07, Session D §7): 10 paired snapshots: `1A01:EE72` bytes 0-1 = `0000`/`0001`; `1650:EE72` =
`0e30`, `1a31`, `5130`, `ad20`, `ddb0`, `e310`. Never equal.
Evidence: answers, 50 B block — bytes 0-1 only (`did-map.csv 1A01,EE72`).
Procedure: Session D §7 — paired recorded reads of `1650:EE72` and `1A01:EE72` bytes 0-1; pass = equal at
every paired moment (the post-charge read). Equality alone labels at most P: the source decode is weak
(`findings.md § 1650`). Car fallback: Session C1 post-charge read.
Entry: [did-entries.md](did-entries.md) T30 (ruled out).

### T31 — `EE13` -> `1650` (discharge_counter, C mAh on `1635`)

Family: battery/charger-range. Verdict: **ruled-out (data)**.
Result (2026-12-07, Session D §3): 12 paired snapshots: `1635:EE13` counted `00d46a43` -> `00e56c3d`;
`1650:EE13` read `00010000` / `005a0000` / `343c03e7` / `203b03e7`. `1650:EE13` is the AC charge pilot (byte 0
duty follows the wallbox current limit, byte 1 the pilot level; `pilot_duty` C, `pilot_level`/`pilot_frequency`
P then, C since 2026-12-27), not a counter.
Evidence: decode `signals.yaml id discharge_counter`; answers, 4 B, holds the u32 (`did-map.csv 1650,EE13`); `1650` read 2026-11-12
(charge) and 2026-11-13 (sweep).
Procedure: Session D §3 — paired `1650:EE13` vs `1635:EE13` across the recorded days in `runs/`; pass =
equal u32 mAh at each paired moment and equal rise across the drives between them (the counter only moves
with discharge); fail = divergence (another trap).
Entry: [did-entries.md](did-entries.md) T31/T32 (ruled out).

### T32 — `EE13` -> `1656`

Family: battery/charger-range. Verdict: **ruled-out (data)**.
Result (2026-12-07, Session D §3): `1656:EE13` read `000a0000` / `645a0000` / `353c03ee`, not a counter: the
same charge pilot as `1650` (`pilot_duty_1656`, C since 2026-12-18).
Evidence: answers, 5 B — first 4 bytes only (`did-map.csv 1656,EE13`); noted among the battery-range DIDs `1656`
answers (`findings.md § 1656`); content on `1656` otherwise unknown (`did-leads.md § 4. Divergence warnings` warns `EE13` diverges
per module).
Procedure: same comparison and pass criteria (Session D §3); divergence = another trap, not a transfer.
Landing note: `1656` is `status: confirmed` in `catalogue/modules.yaml` since 2026-12-18 (its 12 V readings confirmed).
Entry: [did-entries.md](did-entries.md) T31/T32 (ruled out).

### T33 — `EE13` -> `1601`

Family: battery/charger-range. Verdict: **ruled-out**.
Evidence: answers, 2 B (`did-map.csv 1601,EE13`) — cannot hold the u32 mAh.
Note: expected: ruled out. Length-settled (Session D §2). Hard rule stands: never `EE13` on `1301`
(`findings.md § 1301`).
Entry: no draft (length-ruled-out).

## Mirrors (the remaining per-side gap) — T34

### T34 — `FE0D` -> `1A13` (mirror_fold_current_right, P on `1A12`)

Family: mirrors. Verdict: **integrated** (2026-12-07, as `mirror_fold_current_left`, C).
Result (2026-12-07): `runs/2026-11-12/watch-mirrors.log` also logged `1A13:FE0D`: 1-2 at rest, bursts
`0001` -> `0036` -> `0041` -> `0048` (19:44:42-44), `0045` -> `004d` -> `004a` (19:45:08-09), `0040` -> `0043`
(19:45:23-24) and `0043` -> `004e` (19:45:37-38), each with `1A13:4052` moving; actions in `local/session-log.md`
(fold/unfold twice each). The same evidence that made the right side C.
Evidence: answers, 2 B, holds the u16 (`did-map.csv 1A13,FE0D`).
Procedure: Session B2 — repeat the 2026-11-12 fold/unfold test on the left; pass = raw sits at 1-2 at rest
and about `0x40`-`0x4b` while moving (`signals.yaml id mirror_fold_current_right`). Offline: Session D §10 (grep the mirror watch
log; no hit = NOTHING).
Entry: [did-entries.md](did-entries.md) T34 (integrated; new signal id `mirror_fold_current_left`).

## Widening with essentially zero risk (`DD0A`, `DD01`) — T35/T36, done

Two catalogue signals state "same DID on every module" in their own names
(`catalogue/signals.yaml id power_mode to odometer`) and are recorded as common to every module (`docs/findings.md § intro`,
`DISCOVERIES.md entry 2026.11.12`). Both answer on all 40 scanned modules (`docs/did-map.csv`, 40 rows each, `1001` through `1C01`):

- `DD0A` `power_mode` — catalogued on `1A01` only; could list all 40.
- `DD01` `odometer` — catalogued on `1A01` only; could list all 40.

Widening their `module` field from `1A01` to the full list is zero-risk: both are car-wide quantities
already read in every default scan, and no per-module test is needed beyond the trivial check — any
snapshot in which each module's `DD01` equals the odometer and `DD0A` equals the power mode read on `1A01`.
(`DD00`, a free-running clock, sits in the same common block, `docs/findings.md § intro`, but has no catalogue
decode, so there is nothing to widen.) Widening these two would add 39 module labels each — more than all
the tested candidates above combined — without a single new car session.

The widening is already in place: `signals.yaml ids power_mode and odometer` list all 40 addresses (evidence
`DISCOVERIES.md entry 2026.11.12`, `findings.md § intro`). Nothing left to do there. Same batch, not a transfer row:
`4947` -> `1656` (`low_volt_rail`, `signals.yaml id low_volt_rail`) (`did-leads.md § 1. Catalogue-ready now`).

### T35 — `DD0A` `power_mode` -> all 40 scanned modules

Verdict: **integrated** (done). Evidence: `signals.yaml ids power_mode and odometer` list all 40 addresses
(`DISCOVERIES.md entry 2026.11.12`, `findings.md § intro`); answers on all 40 scanned modules (`docs/did-map.csv`).
2026-12-07: `1691` (answers `DD0A`) added; all multi-module snapshots agree on `DD0A` except one taken mid-transition.
Procedure: none left — the settling check is kept for the record as Session D §1.
Entry: not an entries draft — the `module` field edit in `catalogue/signals.yaml` (already applied).

### T36 — `DD01` `odometer` -> all 40 scanned modules

Verdict: **integrated with three exclusions** (2026-12-07). Evidence: `signals.yaml id odometer`
(`DISCOVERIES.md entry 2026.11.12`, `findings.md § intro`); answers on all 40 scanned modules (`docs/did-map.csv`).
Result (2026-12-07): the D1 check fails on three modules: `1213:DD01` reads `000000` and `1615:DD01` `ffffff` in
every snapshot, and `1635:DD01` is a different counter that runs ahead of the others and rises while parked.
Those three are removed from the list; `1691` (answers `DD01`) is added.
Procedure: none left — the settling check is kept for the record as Session D §1.
Entry: not an entries draft — the `module` field edit in `catalogue/signals.yaml` (already applied).
