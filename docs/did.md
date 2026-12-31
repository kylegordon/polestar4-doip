# DID analysis: state, method, candidate index

Start here for the DID-decoding work. The transfer workflow is three files keyed by stable candidate ids
(T01-T36): this index (state, method, traps, candidate table), [did-ledger.md](did-ledger.md) (one section
per candidate: verdict, evidence, procedure pointer, entry pointer), [did-sessions.md](did-sessions.md)
(runbooks A-D and the offline settling procedures), [did-entries.md](did-entries.md) (paste-ready
`signals.yaml` drafts). Siblings: [did-leads.md](did-leads.md), [did-identity.md](did-identity.md).

## State

- `docs/did-map.csv`: 5,312 answering module:DID pairs (status ok) across 45 modules — 1,947 distinct DIDs (2026-11-25, after the 4.3.0 rescans; `1691` alone adds 701).
- `catalogue/signals.yaml`: 503 decoded signals (345 Confirmed, 158 Provisional, 2026-12-31).
- Transfer candidates ([did-ledger.md](did-ledger.md) T01-T36): 36 — 0 settle-from-data, 9 needs-session
  (T01, T04, T12, T13, T15-T19), 16 ruled-out (T23, T25, T26, T29, T33 by length; T03, T05, T20-T22, T24, T27,
  T28, T30-T32 by the recorded data, 2026-12-07), 3 superseded (T06, T07 by the own `1670`/`1676` angle signal;
  T14: `1A29:40A3` is rear recline), 8 integrated (T02, T08-T11, T34, T35/T36).
- `runs/` is present in this checkout; Session D was run against it on 2026-12-07 and each row's result is in
  the ledger. The remaining needs-session rows have paste-ready drafts in [did-entries.md](did-entries.md).
- Next action: the parked Session B (B1 parking brake on `1701`, B2 seats), then Session A.

## Reading order — what do I do next

1. **Ledger**: pick a candidate from [did-ledger.md](did-ledger.md) by verdict — settle-from-data rows need
   no car time; needs-session rows go into the session run order.
2. **Sessions**: [did-sessions.md](did-sessions.md) — run Session D first (0 min car time, highest rate),
   then the car sessions in its run order (D → B → A → C, cheapest candidates per car-minute first).
3. **Entries**: after a candidate's test passes, take its paste-ready draft from
   [did-entries.md](did-entries.md), fill the TODO example raws from the run records, `./p4 test`, and log
   the outcome in `DISCOVERIES.md` / `docs/findings.md` per the session's Follow-up.
4. Outside the transfer workflow: [did-leads.md](did-leads.md) (decodes awaiting publication),
   [did-identity.md](did-identity.md) (identification DIDs).

## Transfer method

Several DIDs answer on more than one module. Where one of those modules already has a decoded signal
([`catalogue/signals.yaml`](../catalogue/signals.yaml)), the same decode can plausibly be transferred to the
others — but only within the same module family, and only ever as a hypothesis until it is confirmed on that
module by its own test. No raw values are invented — every claim cites a line in `findings.md`,
`signals.yaml`, `did-map.csv`, `DISCOVERIES.md`, `modules.md` or `README.md`.

A transfer is presumed valid **within a module family** and presumed invalid across unrelated modules:

- door ↔ door (`1A12`/`1A13`/`1A21`/`1A22`), seat ↔ seat (`1A27`/`1A28`/`1A29`), lamp ↔ lamp (`1BB3`/`1BB4`);
- the steering set `1670`/`1672`/`1676` (same 50-DID set on `1670`/`1676`, `docs/modules.md row 1676`);
- the drive-unit set `1631`/`1637`/`1601` (every one of `1637`'s 93 DIDs is also on `1631`);
- `1601`/`1701` (share 60 DIDs, 8 of them rare) and `1675`/`1701` (45 of `1675`'s 58) — but see the traps: shared DIDs between
  these are not automatically the same signal.

One exception is sanctioned: **per-module housekeeping quantities** transfer across unrelated modules,
because every module reports them about itself — own supply voltage (`D112`, and the `D904` lead,
`docs/findings.md § intro`) and the car-wide block (`DD01` odometer, `DD0A` power mode, `docs/findings.md § intro`).

Rules for every candidate (each T-section in [did-ledger.md](did-ledger.md)):

- A transfer entry is a **hypothesis**. Until its own test passes on that module, its confidence is at most
  **P**, and it must not be added to `catalogue/signals.yaml` for that module. C still requires the same
  change seen twice in both directions with the action noted (`catalogue/signals.yaml header`); one pass is not
  confirmation (`docs/findings.md § 1601`, the confounded parked pedal pass).
- The candidate's answer length in `docs/did-map.csv` must be able to hold the decoded span. A 1-byte answer
  cannot hold a u16/u32 decode: those candidates are listed but marked implausible, and their test is a cheap
  diff expected to rule them out. Where the answer is a longer block, only the first bytes may be compared.
- Worked example of a completed transfer: the mirror DIDs `4051`/`4052`/`4053` were decoded on `1A12` and
  transferred to `1A13`, confirmed by the 2026-11-12 parked fold/unfold test on both sides
  (`catalogue/signals.yaml ids mirror_fold_right to mirror_heat_left`). Every candidate in the ledger needs the equivalent of that one session.
- Hazards apply as everywhere: never read `EE13` or `EE14` on `1301` (`README.md WARNING block`, `docs/findings.md § 1301`); while
  driving, only passive watches of known DIDs (`README.md WARNING block`).

## Agreement is not a second witness

Speed, wheel-speed and brake-pressure readings that agree across modules (`1601`, `1631`, `1675`, `1701`) confirm the
decodes, but they cannot be shown to be independent measurements, so they are counted as one source when grading.
`1601:E3E4`-`E3E7` and `1631:D003` share one scale and the same low-speed floor (`1601:E36E` has the same floor on its
own scale), and the `1675` and `1701` pressure words differ by a near-constant offset.
The offline commands for these comparisons are `./p4 stepsize` (a DID's value resolution and floor), `./p4 timein`
(seconds in a state) and `./p4 similar --identity` (overlap, part numbers and a serial verdict per module pair); see `README.md`.

## Divergence traps: never transfer across these

These are proven cases of the same DID meaning something else per module. They are why the family rule
exists; cite them when rejecting a cross-family transfer.

- `D906` = brake pedal sensor b on `1701` (`catalogue/signals.yaml id brake_pedal_sensor_b`, `docs/findings.md § 1701`) vs
  tailgate position on `1A15` (`catalogue/signals.yaml id tailgate_position`, `docs/findings.md § 1A15`). It also answers,
  undecoded, on `1601`, `1633`, `1316`/`1317`, `1001`, `1011` and the doors (`docs/did-map.csv 1601,D906`, `1633,D906`,
  `1316,D906`/`1317,D906`, `1001,D906`, `1011,D906`, `1A12,D906`/`1A13,D906`/`1A21,D906`/`1A22,D906`).
- `D938` = park-selected flag on `1201` (`catalogue/signals.yaml id park_selected`, `docs/findings.md § 1201`) vs a rolling
  log of window runs on `1A12` (`docs/findings.md § 1A12`; also answers on `1A13`/`1A21`/`1A22`/`1A11`/`1301`/`1601`,
  `docs/did-map.csv 1A13,D938`, `1A21,D938`, `1A22,D938`, `1A11,D938`, `1301,D938`, `1601,D938`).
- `FE08` = four brake-pressure channels on `1701` (`catalogue/signals.yaml id brake_pressure_ch1 to brake_pressure_ch4`, `docs/findings.md § 1701`) vs
  unrelated content on `1023` and `1675` and all four door modules (`docs/did-map.csv 1023,FE08`, `1675,FE08`, `1A12,FE08`,
  `1A13,FE08`, `1A21,FE08`, `1A22,FE08`).
- `D93A` = per-corner damper commands on `1614` (`catalogue/signals.yaml id damper_cmd_c1 to damper_cmd_c4`, `docs/findings.md § 1614`) vs
  unrelated content on `1201`, `1675`, `1701`, `1A11` and the doors (`docs/did-map.csv 1201,D93A`, `1675,D93A`, `1701,D93A`,
  `1A11,D93A`, `1A12,D93A`).
- `D902` = per-corner ride-height/motion on `1614` (`catalogue/signals.yaml id corner_motion_c1 to corner_motion_c4`, `docs/findings.md § 1614`)
  vs unrelated content on `1001`, `1011`, `1201`, `1316`/`1317`, `1633` (`docs/did-map.csv 1001,D902`, `1011,D902`, `1201,D902`,
  `1316,D902`/`1317,D902`, `1633,D902`).
- `D905` = brake pedal sensor a on `1701` (`catalogue/signals.yaml id brake_pedal_sensor_a`, `docs/findings.md § 1701`) vs
  unrelated content on the doors, `1A15`, `1011`, `1251`, `1670`/`1676`, `1614` (`docs/did-map.csv 1A12,D905`,
  `1A15,D905`, `1011,D905`, `1251,D905`, `1670,D905`, `1614,D905`).
- `D927`/`D929` = temperature-flap positions on `1A11` (`catalogue/signals.yaml id temp_flap_fl to temp_flap_fr`,
  `docs/findings.md § 1A11`) vs unrelated content on `1201` and the doors (`docs/did-map.csv 1201,D927`, `1201,D929`,
  door modules); `D927` is additionally a camera entry on `1301` (`docs/findings.md § 1301`,
  `docs/did-map.csv 1301,D927`).
- `E307` = drive engaged on `1637` (`01`/`02`) vs front drive unit active on `1631` vs a constant `80` on `1601`
  (53 drive watches, 2026-11-12 to 2026-11-21).
- `EE71` = lifetime AC charge energy on `1650` vs a steering-wheel-heat flag block on `1A01` vs a constant `ffffff`
  on `1635`.
- `40A3` = passenger seat slide on `1A28` (offset 6) vs rear backrest recline on `1A29` (offsets 2 and 8).
- `EE02`, `EE07`, `EE13`: the `1635` battery values do not appear on `1650`, `1C01`, `1301` or `1656` in any paired
  snapshot (2026-11-11 to 2026-12-05); `EE13` is the charge pilot on `1650`/`1656`.
- Hard rule, not a divergence: `EE13` (and `EE14`) on `1301` knocks the Mobileye ECU off the network — never read it there,
  and no watch or sweep may reach it (`docs/findings.md § 1301`, `README.md WARNING block`).

## Candidate table

Verdicts are the audit's ([did-ledger.md](did-ledger.md)); status is the next action. Procedures: Session
D §0-§11 and Sessions A/B/C are in [did-sessions.md](did-sessions.md); drafts in
[did-entries.md](did-entries.md).

| T-id | Candidate | Verdict | Status | Ledger |
|---|---|---|---|---|
| T01 | `D003` -> `1637` rear drive speed | needs-session | Session A (pre-check D10) | [T01](did-ledger.md) |
| T02 | `E307` -> `1631` front drive | integrated | done (P, renamed "front drive unit active" 2026-12-07; what sets it at a standstill is open) | [T02](did-ledger.md) |
| T03 | `E307` -> `1601` brake-side drive flag | ruled-out | closed (constant `80` in 53 drive watches) | [T03](did-ledger.md) |
| T04 | `E319` -> `1631` front drive torque direction | needs-session | Session A (flips in step with `1631:E307`) | [T04](did-ledger.md) |
| T05 | `E319` -> `1601` brake-side torque direction | ruled-out | closed (constant `00` in 53 drive watches) | [T05](did-ledger.md) |
| T06 | `3019` -> `1670` steering angle | superseded | own signal `steering_angle_raw_psc` (C); scale needs a sweep with `1672` | [T06](did-ledger.md) |
| T07 | `3019` -> `1676` steering angle | superseded | as T06 | [T07](did-ledger.md) |
| T08 | `D112` -> `1316` supply | integrated | done | [T08](did-ledger.md) |
| T09 | `D112` -> `1317` supply | integrated | done | [T09](did-ledger.md) |
| T10 | `D112` -> `1344` supply | integrated | done | [T10](did-ledger.md) |
| T11 | `D112` -> `1672` supply | integrated | done | [T11](did-ledger.md) |
| T12 | `D112` -> `1301` supply | needs-session | Session B3 (snapshots point to ruled-out) | [T12](did-ledger.md) |
| T13 | `40A3` -> `1A27` seat slide | needs-session | Session B2 (nothing recorded) | [T13](did-ledger.md) |
| T14 | `40A3` -> `1A29` seat slide | superseded | `1A29:40A3` is rear recline | [T14](did-ledger.md) |
| T15 | `40A8` -> `1A27` seat switches | needs-session | Session B2 (nothing recorded) | [T15](did-ledger.md) |
| T16 | `40A8` -> `1A29` seat switches | needs-session | Session B2 (nothing recorded) | [T16](did-ledger.md) |
| T17 | `2B1A` -> `1701` EPB position | needs-session | Session B1 (one partial pass recorded) | [T17](did-ledger.md) |
| T18 | `2B15` -> `1701` EPB lamp | needs-session | Session B1 (one partial pass recorded) | [T18](did-ledger.md) |
| T19 | `2B20` -> `1701` EPB counter | needs-session | P since 2026-12-28 as `epb_operations_bscm`; Session B1 for C | [T19](did-ledger.md) |
| T20 | `EE02` -> `1650` 12 V rail | ruled-out | closed (D5: differs at every paired snapshot) | [T20](did-ledger.md) |
| T21 | `EE02` -> `1C01` 12 V rail | ruled-out | closed (D5) | [T21](did-ledger.md) |
| T22 | `EE02` -> `1301` 12 V rail | ruled-out | closed (D5) | [T22](did-ledger.md) |
| T23 | `EE02` -> `1601` 12 V rail | ruled-out | closed | [T23](did-ledger.md) |
| T24 | `EE07` -> `1301` outside temp | ruled-out | closed (D6: constant `0200`) | [T24](did-ledger.md) |
| T25 | `EE07` -> `1601` outside temp | ruled-out | closed | [T25](did-ledger.md) |
| T26 | `EE07` -> `1650` outside temp | ruled-out | closed | [T26](did-ledger.md) |
| T27 | `EE71` -> `1635` charge energy | ruled-out | closed (D4: constant `ffffff`) | [T27](did-ledger.md) |
| T28 | `EE71` -> `1A01` charge energy | ruled-out | closed (steering-wheel-heat flags) | [T28](did-ledger.md) |
| T29 | `EE72` -> `1635` last-charge power | ruled-out | closed | [T29](did-ledger.md) |
| T30 | `EE72` -> `1A01` last-charge power | ruled-out | closed (D7: never equal) | [T30](did-ledger.md) |
| T31 | `EE13` -> `1650` discharge counter | ruled-out | closed (D3: the charge pilot, `pilot_duty`) | [T31](did-ledger.md) |
| T32 | `EE13` -> `1656` discharge counter | ruled-out | closed (D3: the charge pilot) | [T32](did-ledger.md) |
| T33 | `EE13` -> `1601` discharge counter | ruled-out | closed | [T33](did-ledger.md) |
| T34 | `FE0D` -> `1A13` passenger mirror fold current | integrated | done (`mirror_fold_current_left`, C, from the 2026-11-12 watch) | [T34](did-ledger.md) |
| T35 | `DD0A` power mode -> all 40 modules | integrated | done (widening; `1691` added 2026-12-07) | [T35](did-ledger.md) |
| T36 | `DD01` odometer -> all 40 modules | integrated | done with three exclusions (`1213`, `1615`, `1635`; `1691` added) | [T36](did-ledger.md) |
