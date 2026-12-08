# Same-DID transfer entries: ready-to-apply drafts

Entry drafts for every transfer candidate in [`docs/did-ledger.md`](did-ledger.md) not ruled out by answer
length. Built 2026-11-13. Integration after a confirming session: paste the entry text over the existing
`catalogue/signals.yaml` entry (or append the new one), fill the TODO examples from the run records, then
`./p4 test`. Only T02 (as `front_drive_engaged`) and T34 (`mirror_fold_current_left`) have landed; rows ruled out
or superseded on 2026-12-07 keep a short note in place of their draft. No raw is invented.

Markers:

- **READY-NOW** — entry text complete, examples already quoted in the docs. Nothing left to collect.
  The hard rule below (own test before it lands) still applies.
- **AFTER-SESSION** — entry text complete except the example raws; the named session fills the TODO slots.

Module lists in amended entries assume every listed candidate's test has passed; if applying one candidate
at a time, paste with only the modules whose tests have passed. Order is known module first, then
candidates in `did-ledger.md` order (the `srs_supply_v` precedent).

## Hard rules any integration must satisfy

Checked by `tool/tests/test_catalogue.py`; run `./p4 test` after every paste.

1. Never invent a raw. Every `examples:` raw comes from a run record or is already quoted in the docs.
   A TODO slot stays TODO until the session fills it (`test_example_decodes_to_recorded_value` decodes
   every example; a wrong one fails the suite).
2. Every signal has at least one example (`test_every_signal_has_an_example`).
3. Signal ids are unique (`test_signal_ids_are_unique`). The two new ids below
   (`epb_position_bscm`, `mirror_fold_current_left`) were checked against all existing ids: no collision.
4. `module` and `did` are quoted hex; every module must exist in `catalogue/modules.yaml`
   (`test_signal_modules_exist_in_module_catalogue`).
5. A C signal's module list may only contain `status: confirmed` modules
   (`test_modules_with_confirmed_signals_are_marked_confirmed`). Blocked today: `discharge_counter` +
   `1656` (unknown). `1670`/`1676` have their own raw-count angle entry (C) since 2026-12-07.
6. A transfer lands only after its own test passes on that module; one pass is not confirmation; C needs
   the same change twice, both directions, action noted (the transfer method rules in `docs/did.md`,
   `catalogue/signals.yaml` header, `docs/findings.md § 1601`).
7. Amended entries must keep every existing example decoding: the `len:` additions below were checked —
   `36ab`, `1644`, `00b083`, `196a`, `00d3cf44` all re-decode unchanged.
8. Hazards: never read `EE13` or `EE14` on `1301` (`README.md WARNING block`, `findings.md § 1301`) — no watch, sweep or snapshot
   may reach it (the default scan already stops before it, `findings.md § 1301`); while driving, only passive
   watches of known DIDs (`README.md WARNING block`).

## Already applied — no draft needed

The old transfers doc said "nothing here is in the catalogue yet"; these have since landed (ledger status
integrated/done):

- `D112` on `1316,1317,1344,1672` — inside `srs_supply_v` (`signals.yaml`, 2026-11-13; `DISCOVERIES.md entry 2026.11.13`).
  [T08-T11]
- `DD0A` `power_mode` and `DD01` `odometer` — module lists already cover all 40 scanned modules
  (`DISCOVERIES.md entry 2026.11.12`). The zero-risk widening is done. [T35/T36]

Only `D112` on `1301` is still open (T12, below).

## Drive unit (`1631`/`1637`/`1601`)

### T01 — vehicle_speed gains 1637 — AFTER-SESSION

Comment for `signals.yaml`:

    # D003 is the reference speed of the drive-unit set (findings.md § 1631); 1637 answers it, 2 B, same span
    # (did-map.csv 1637,D003) — transfer within the drive-unit set, confirmed on one drive both directions (docs/did-ledger.md T01).

Replace the existing `vehicle_speed` entry with:

```yaml
- {id: vehicle_speed, module: "1631,1637", did: "D003", name: Vehicle speed, type: u, scale: 0.0140625, unit: " km/h", confidence: C,
   examples: [{raw: "1544", value: 76.55625}, {raw: "0000", value: 0}]}
```

Examples the confirming session must supply (`./p4 watch 1631:D003 1637:D003 --interval 0.2 --baseline 0`):

- TODO raw from the drive-unit drive watch: `1637:D003` at a steady cruise, expected = the `1631:D003`
  raw at the same instant (same count, x 0.0140625 km/h), at more than one speed up and back.
- TODO raw from the same watch at rest, expected `0000`.

### T02/T03 — drive_engaged gains 1631 and 1601 — closed

Closed (2026-12-07). T02 landed 2026-11-13 as its own entry, `front_drive_engaged` (P; renamed "Front drive
unit active", values inactive/active); the `drive_engaged` "1637,1631,1601" extension once drafted here is
withdrawn, and any C needs its own test of the new meaning. T03 is ruled out by the recorded data: `1601:E307`
reads a constant `80` through 53 drive watches (ledger T03).

### T04/T05 — torque_direction gains 1631 (AFTER-SESSION) and 1601 (ruled out)

T05 is ruled out by the recorded data (`1601:E319` constant `00` through 53 drive watches, including 36
regen readings; ledger T05). T04 stays AFTER-SESSION: `1631:E319` flips both ways on the 2026-11-11 drives, but
always with `1631:E307`, so it may mean "front unit inactive" rather than regen (ledger T04). The confirming
watch (Session A): `./p4 watch 1631:E319,E307 1637:E319 1635:4802 --interval 0.2 --baseline 0`. Draft, if the
flips follow the current sign twice each way independently of `E307`:

```yaml
- {id: torque_direction, module: "1637,1631", did: "E319", name: Drive torque direction, values: {"00": traction, "01": "regen, or no forward drive (P/N/R)"}, confidence: C,
   examples: [{raw: "00", value: traction}, {raw: "01", value: "regen, or no forward drive (P/N/R)"}]}
```

## Steering set (`1670`/`1672`/`1676`)

### T06/T07 — steering_angle gains 1670 and 1676 — superseded

Superseded (2026-12-07). The lock-to-lock sweep ran on 2026-11-20 (T2) on `1670`/`1676`; they got their own
raw-count entry `steering_angle_raw_psc` (C, centre `0x3853`) instead of `1672`'s decode. The old paste block here
(which would have set `steering_angle` to P) is removed. What remains is a sweep with `1672` in the same watch to
fix the scale: `./p4 watch 1670:3019 1672:3019 1676:3019 --interval 0.2 --baseline 0`.

## Module supply voltage (`D112`)

### T12 — srs_supply_v gains 1301 — AFTER-SESSION

Comment for `signals.yaml`:

    # D112 behaves as supply x 0.08 V on 1316, 1317, 1344 and 1672 (findings.md § 1316, 1317, 1344, 1672;
    # DISCOVERIES.md entry 2026.11.13); 1301 answers, 1 B (did-map.csv 1301,D112), behaviour not yet noted — safe there,
    # only EE13 is refused (findings.md § 1301). Confirmed on the parked rail-swing pass.

Replace the existing `srs_supply_v` entry with:

```yaml
- {id: srs_supply_v, module: "1C01,1316,1317,1344,1672,1301", did: "D112", name: "Module supply voltage", type: u, scale: 0.08, unit: " V", confidence: P,
   examples: [{raw: "b2", value: 14.24}]}
```

Examples the confirming session must supply (`./p4 watch 1701:F442 1C01:D112 1301:D112 --baseline 0`
with loads (headlamps, rear demister, blower) toggled on then off, twice, `./p4 mark` at each toggle):

- TODO raw from the rail-swing pass: `1301:D112` with the loads on, expected = the `1C01:D112` raw
  (same x 0.08 V scale) within a count or two at that mark.
- TODO raw from the same pass with the loads off, same expectation — twice each way.

## Seats (`1A27`/`1A28`/`1A29`)

### T13/T14 — pass_seat_slide gains 1A27 — AFTER-SESSION (T14 superseded)

T14 is superseded (2026-12-07): `1A29:40A3` carries the rear backrest recline (`rear_recline_left`/`_right`), so
`1A29` is not in the draft below.

Comment for `signals.yaml`:

    # 40A3 answers 14 B on 1A27 (did-map.csv 1A27,40A3); no behaviour seen yet (findings.md § 1A27).
    # Same offset 6 len 2 as on 1A28, confirmed by moving the seat.

Replace the existing `pass_seat_slide` entry with (name generalised; the id stays):

```yaml
- {id: pass_seat_slide, module: "1A28,1A27", did: "40A3", name: Seat slide position (rises moving forward), offset: 6, len: 2, type: u, confidence: P,
   examples: [{raw: "00110151ffff025e04caffffffff", value: 606}]}
```

Examples the confirming session must supply (`./p4 watch 1A27:40A3 1A28:40A3 --baseline 0`,
`./p4 mark` at each end of the driver-seat travel):

- TODO raw from the seat session: `1A27:40A3` with the driver seat fully aft, expected a lower count at
  offset 6 len 2.
- TODO raw from the same session with the seat fully forward, expected a higher count (rising moving
  forward, as on `1A28`).
- 1A29 (weaker; 16 B): TODO raw from a snapshot diff while someone shifts on the rear bench
  (`./p4 snapshot s1 1A29`, action, `./p4 snapshot s2 1A29`, `./p4 diff s1 s2`), expected to step with
  the movement; if offset 6 len 2 does not hold, relocate the offset before labelling. If nothing moves
  it, leave `1A29` out.

### T15/T16 — pass_seat_switches gains 1A27 and 1A29 — AFTER-SESSION

Comment for `signals.yaml`:

    # 40A8 answers 3 B on 1A27 and 1A29 (did-map.csv 1A27,40A8, 1A29,40A8); on 1A28 bit 40 of byte 1 sets only
    # while the forward switch is held (signals.yaml pass_seat_switches). Same session as 40A3.

Replace the existing `pass_seat_switches` entry with:

```yaml
- {id: pass_seat_switches, module: "1A28,1A27,1A29", did: "40A8", name: Seat switches (bit 40 = forward), offset: 1, len: 1, bits: {"40": forward}, confidence: P,
   examples: [{raw: "c003fc", value: []}]}
```

Examples the confirming session must supply (same session as `40A3`):

- TODO raw from the seat session: `1A27:40A8` while the driver forward switch is held, expected byte 1
  with bit `40` set (decodes `[forward]`).
- TODO raw from the same session with the switch released, expected `[]`.
- 1A29: TODO raw while a rear switch (if any) is held, expected the same bit; if no rear switch sets it,
  leave `1A29` unlabelled.

## Parking brake (`1601` -> `1701`)

One parked session confirms all three: `./p4 watch 1601:2B1A,2B15,2B20 1701:2B1A,2B15,2B20 --interval 0.2 --baseline 0` (one module per spec; the tool refuses a second module after a comma)
through five P<->D shifts (the automatic EPB release/apply, `findings.md § 1601`).

### T18 — epb_lamp gains 1701 — AFTER-SESSION

Comment for `signals.yaml`:

    # 2B15 answers 1 B on 1701 like 1601 (did-map.csv 1701,2B15); shared DIDs between 1601/1701 are proven to
    # diverge (docs/modules.md row 1701), so this was a real test, confirmed in step with 1601 (docs/did-ledger.md T18).

Replace the existing `epb_lamp` entry with:

```yaml
- {id: epb_lamp, module: "1601,1701", did: "2B15", name: Parking brake lamp, values: {"00": applied, "03": moving, "01": released}, confidence: C,
   examples: [{raw: "03", value: moving}]}
```

Examples the confirming session must supply:

- TODO raw from the EPB session: `1701:2B15` with the EPB applied, expected `00`, in step with
  `1601:2B15` (the `1601` value for that state).
- TODO raw while releasing/applying, expected `03`.
- TODO raw released, expected `01`.

### T19 — epb_operations gains 1701 — AFTER-SESSION

Comment for `signals.yaml`:

    # 2B20 answers 4 B on 1701 like 1601 (did-map.csv 1701,2B20); the counter gains one on each EPB release
    # (signals.yaml epb_operations), confirmed in step with 1601 (docs/did-ledger.md T19).

Replace the existing `epb_operations` entry with:

```yaml
- {id: epb_operations, module: "1601,1701", did: "2B20", name: Parking brake operation counter, type: u, confidence: C,
   examples: [{raw: "0000056b", value: 1387}]}
```

Examples the confirming session must supply:

- TODO raw from the EPB session: `1701:2B20` before the first release, expected = its own value minus
  the number of releases by the end.
- TODO raw after the fifth release, expected +1 per release, in step with `1601:2B20`.

### T17 — epb_position -> 1701 — AFTER-SESSION, new id `epb_position_bscm`

`1701:2B1A` answers 2 B vs `1601`'s 4 B value map (`did-map.csv 1701,2B1A` vs `1601,2B1A`) — plausibility weak,
not length-ruled-out. A 2 B payload cannot share the `len`-less 4-byte map, so it gets its own id
(`epb_position` on `1601` stays untouched).

Comment for `signals.yaml`:

    # 2B1A answers 2 B on 1701 vs 1601's 4 B map (did-map.csv 1701,2B1A vs 1601,2B1A) — plausibility weak; kept as
    # its own entry so the 1601 decode is untouched. Keys below are the expected 2-byte truncation of the
    # 1601 map; replace with whatever the confirming watch shows (docs/did-ledger.md T17).

Append to `signals.yaml` (chassis section):

```yaml
- {id: epb_position_bscm, module: "1701", did: "2B1A", name: Parking brake position (BSCM),
   values: {"0100": applied, "0800": releasing, "0200": applying, "0400": released}, confidence: C,
   examples: []}
```

The value keys are a hypothesis, not a confirmed decode — the session must confirm or replace them
together with the examples. Hard rule 2 (every signal has an example) means the entry cannot be pasted
before the session fills them. Examples it must supply:

- TODO raw from the EPB session: `1701:2B1A` applied, expected the 2-byte analogue of `1601`'s
  `00000100`.
- TODO raw releasing, applying and released, expected `0800`/`0200`/`0400` on the same assumption —
  `1701` must step through the same four states as `1601:2B1A` through all five P<->D shifts; any other
  behaviour means a different signal: do not paste.

## Battery / charger range DIDs (`EE02`, `EE07`, `EE71`, `EE72`, `EE13`)

Family membership is weak; every test is a diff against the known module, and a diverging candidate is
just another trap (the battery-family preamble in `docs/did-ledger.md`). Length-ruled-out, no drafts: `EE02`->`1601` (1 B, T23),
`EE07`->`1601` (1 B, T25), `EE07`->`1650` (1 B, T26), `EE72`->`1635` (1 B, T29), `EE13`->`1601` (2 B,
T33) — none can hold the u16/u24/u32 decode.

### T20/T21/T22 — low_volt_rail_bms gains 1650, 1C01, 1301 — ruled out

Ruled out by the recorded data (2026-12-07, Session D §5): `1650:EE02`, `1C01:EE02` and `1301:EE02` differ from
`1635:EE02` at every one of 12 paired snapshots (ledger T20-T22). Draft removed.

### T24 — outside_temp_becm gains 1301 — ruled out

Ruled out by the recorded data (2026-12-07, Session D §6): `1301:EE07` bytes 0-1 read `0200` in all 8 readable
paired snapshots while `1635:EE07` ranged 1.5-9.0 °C (ledger T24). Draft removed.

### T27/T28 — charge_energy_counter gains 1635 and 1A01 — ruled out

Ruled out (2026-12-07): `1635:EE71` reads `ffffff` in every paired snapshot, and `1A01:EE71` is
`steering_wheel_heat` (ledger T27/T28). Draft removed.

### T30 — last_charge_avg_power gains 1A01 — ruled out

Ruled out by the recorded data (2026-12-07, Session D §7): `1A01:EE72` bytes 0-1 read `0000`/`0001`, never
equal to `1650:EE72` (ledger T30). Draft removed.

### T31/T32 — discharge_counter gains 1650 and 1656 — ruled out

Ruled out (2026-12-07, Session D §3): `1650:EE13` and `1656:EE13` are the AC charge pilot, not a counter
(`pilot_duty`, `pilot_duty_1656`, `pilot_level`, `pilot_frequency`; ledger T31/T32). Draft removed.

## Mirrors (the remaining per-side gap)

### T34 — mirror_fold_current_left, new id on 1A13 — integrated

Integrated (2026-12-07) as `mirror_fold_current_left` (C) from the 2026-11-12 watch, which also logged
`1A13:FE0D` (ledger T34). Draft removed.

## Session index: what unlocks what

| Session | Entries unlocked |
|---|---|
| Drive-unit drive watch (`1631`/`1637`, `D003`+`E307`+`E319`) — Session A | 2 — T01 vehicle_speed+1637; T04 torque_direction+1631 |
| Seat parked session (move driver seat, hold switches) — Session B2 | 3 — T13 pass_seat_slide+1A27; T15 pass_seat_switches+1A27, T16 +1A29 |
| Parked rail-swing pass (`1301:D112`) — Session B3 | 1 — T12 srs_supply_v+1301 (snapshots point to ruled-out) |
| EPB parked session (five P<->D shifts) — Session B1 | 3 — T17 epb_position_bscm; T18 epb_lamp+1701; T19 epb_operations+1701 |

Total (2026-12-07): 9 rows still need a session; 16 ruled out (5 by length, 11 by the recorded data), 3
superseded (T06, T07, T14), 8 integrated (T02, T08-T11, T34, T35/T36).
