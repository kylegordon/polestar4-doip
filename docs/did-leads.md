# DID leads: interpretation done, publication pending

**Status 2026-12-07:** every §1 row and amendment has landed in `catalogue/signals.yaml` except the
`torque_direction`/`1631` note (ledger T04). In §2, `DA31` and `EE83` are catalogued; `1001:D0D0` now has a
raw but waits on padding handling; `1011:FD4A` is removed (not an ascii-hex scalar). §3 rows that have since
landed are marked.

Decodes already established in `docs/findings.md`, `DISCOVERIES.md` or `docs/modules.md` but missing from `catalogue/signals.yaml`, with what each still needs. Built 2026-11-13. Raws are copied exactly from the docs and never invented: a row without a quoted raw cannot get a `signals.yaml` `examples:` entry yet (the tests verify every example decodes). Identity DIDs (`IDENTITY_DIDS` in `tool/p4doip/cli.py`) and every entry already in `signals.yaml` are excluded. Decoder: `values`/`bits`/`type u|s` with `scale`/`add` and `offset`/`len` (`tool/p4doip/decode.py`), plus `encoding: ascii`, `utf-16le/be`, `utf-8`, `ascii-hex`, `raw`, `endian` and array support (`repeat`, including `count_from`). Leads with no decode at all (e.g. `1601 E3CF`-`E3D3`, `1701 D945`-`D948`, `1344 D923`) stay in `findings.md`. `1637:EEC4` follows the power state (`3a` parked awake, `3d` car on, `3e` driving; findings.md § 1637).

Citations: `findings.md:N` = `docs/findings.md`; otherwise the file is named.

## 1. Catalogue-ready now

All landed: `window_direction`, `ambient_light_state`, `ambient_light_level`, `headlamp_scene`,
`welcome_lamp`, `obd_speed_1675`, the four `stalk_push_*` and two `stalk_hold_*` entries; `low_volt_rail`
lists `1635,1656` and `srs_supply_v` lists `1C01,1316,1317,1344,1672`. `1631:E307` is its own entry,
`front_drive_engaged` (P), rather than a widening of `drive_engaged`. See the ids in `catalogue/signals.yaml`.

Still open:

- `torque_direction` (1637, signals.yaml id torque_direction): `1631:E319` reads `00` in the bursts, like
  `1637:E319` (findings.md § 1631). Not added; settled by ledger T04 (needs a drive).

## 2. Blocked on decoder features

| Module | DID | Established decode | Feature | Entry shape | Source |
|---|---|---|---|---|---|
| `1001` | `D0D0` | customer software release ("4.2.11", now "4.3.0"), ASCII digits stored as ASCII (P) | `encoding: ascii-hex` plus trimming the trailing `20` padding | `{id: software_release, module: "1001", did: "D0D0", encoding: ascii-hex}`; snapshots hold the raw (`333432453333324533303230…` for 4.3.0, runs/2026-11-22 snap-post430), but the decoder keeps the padding spaces, so the example would not equal "4.3.0" | findings.md § 1001; DISCOVERIES.md entry 2026.11.19 |
| `1635` | `EE06` | ambient temperature, same encoding as `EE83`; not yet seen to change | array (or scalar) | if scalar: type u, scale 0.01, add -50, as `outside_temp_becm` (signals.yaml id outside_temp_becm) | findings.md § 1635 |
| `1A12` | `D938` | window-run log, newest first: 10-byte entries = start, end, a byte, timestamp; positions ~1000 closed, ~5900 open | array of fixed records | 10-byte structs, u16 positions; same DID as `1201` `park_selected` (section 4) | findings.md § 1A12 |
| `1601` | `EExx`/`EFxx` blocks | rolling logs or history buffers (change on almost every read parked; guess) | array / log | per-DID records; structures not yet established | findings.md § 1601 |

Also needing the same support once their structure is known: `1316`/`1317` `D237` heartbeat log (type byte + `DD00` clock little-endian; findings.md `1317` section), `1A11` `FDE1` 100-byte structured block (findings.md § 1A01).

Landed since: `1635:DA31` (`cell_group_voltages`), `1635:EE83` (`pack_temperatures`), `1BB3,1BB4:7022`
(`matrix_segments`, C). Removed: `1011:FD4A` is a 1434-byte update record with plain-text fields
(findings.md § 1011), not an ascii-hex scalar.

## 3. Interpreted but needs a capture-machine read

Decode rests on values seen on the car; no full payload hex in the docs (or labels/scale still missing), so nothing here may become an `examples:` entry yet.

| Module | DID | Proposed decode | Evidence |
|---|---|---|---|
| `1011` | `FD50` | position: two s32 BE, longitude then latitude, deg = raw / 3,600,000; one parked read matched within ~100 m. Decoder-ready as two scalar entries; blocked only on a raw ("values never published") | findings.md § 1011; DISCOVERIES.md entry 2026.11.13 |
| `1001` + several | `D904` byte 0 | supply voltage x 0.1 V (moves `0x96`/`0x97` with load; weak) | findings.md § intro; modules.md § Module map |
| `1631` | `E312` | speed, offset-binary: raw - `0x4000`, about 70 counts per km/h (2026-11-16; not the `D003` scale, not the motor-speed scale) | findings.md § 1615; DISCOVERIES.md entry 2026.11.13 |
| `1631` | `E303` | landed as `front_motor_speed_1631` (P): raw - `0x4000`, ~83 counts/km/h, in bursts while driving; tracks `1637:E303` at about 1.0 (2026-11-23, 12-07); 0 whenever the front motor `1601:E3E8` is stopped (2026-12-08, one spell) | findings.md § 1631 |
| `1631` | `E335`-`E338` | four near-equal per-wheel values (~`0x332c` parked); weak braking link | findings.md § 1631 |
| `1601` | `E406` | vehicle speed in whole km/h | findings.md § 1601 |
| `1601` | `E467`,`E468` | axle speeds?: pair at `0x7F80` at rest, ~128 counts/km/h | findings.md § 1601 |
| `1601` | `E46A` | total deceleration demand?: `0x4000` = none; stop lamps on at/above ~`0x4380` | findings.md § 1601; DISCOVERIES.md entry 2026.11.13 |
| `1635` | `4801` (second entry) | refuted: the display-SoC formula does not hold near full (DISCOVERIES.md entries 2026.11.14, 2026.11.15); displayed SoC is `1601:E4A1` (`displayed_soc`) | findings.md § 1635 |
| `1635` | `49F6`,`49F7` | energy used/remaining pair; sum always ~4460; unit unknown | findings.md § 1635; modules.md § Module map |
| `1635` | `496D`,`496B` | SOH? constant 10000 = 100.00 % (Polestar 2 scaling); tracking unproven | findings.md § 1635 |
| `1635` | `4898` | nominal pack energy, 100000 Wh | findings.md § 1635 |
| `1635` | `DA06` | nominal capacity, 242,730,000 uAh | findings.md § 1635 |
| `1635` | `4805` | ~pack voltage x 0.01 (421 V); role not settled | findings.md § 1635 |
| `1635` | `49EC` | charge counter: 0 -> 46-54 in a 7 kW AC charge; scale unknown | findings.md § 1635 |
| `1701` | `F449` | accelerator pedal (OBD PID 49): `00` at rest/regen/brake, `06`-`6A` pulling away; scale not established | findings.md § 1701; DISCOVERIES.md entry 2026.11.13 |
| `1656` | `D110` | reads 14.0-14.3 thousand (mV-like) and moves with HV current: about +30 counts while AC charging (2026-12-05), r -0.7 to -0.8 with pack current (2026-11-20); not a plain copy of the 12 V rail (`4947`) | findings.md § 1656; modules.md row 1656 |
| `1670`,`1676` | `3019` | landed as `steering_angle_raw_psc` (C): `1670:3019` = `0x3853` - 0.5614 x `1672:3019` (unsigned, opposite sign, 2026-11-16); `1676` reads within 0-2 counts of `1670`, up to 4 while turning | findings.md `1670`, `1676` sections |
| `1BB3,1BB4` | `435F`-`4362` | four duty channels (same shape as `435C`/`435D`): sit at 15 %, drop to 0 on the indicating side — DRL/position dimming (guess) | findings.md § 1BB3 |
| `1A01` | `4218` | wiper switch/mode state: `00`/`20`/`40`, changed with the button, reads `40` through the day; labels unknown | findings.md § 1A01; DISCOVERIES.md entry 2026.11.13 |
| `1A01` | `4443`,`45A3` | gain the same door/tailgate ajar bits as `42F2` | findings.md § 1A01 |
| `1A01` | `42F9` last byte | follows `driver_occupied` (`20A8`) | findings.md § 1A01 |
| `1A01` | `411D` | `90` -> `00` after locking, alongside `4222`: home-safe lighting (weak) | findings.md § 1A01 |
| `1A12,1A13` | `4096` | changes with the window drive command, not position | findings.md § 1A12, 214 |
| `1A12` | `480C` | speed copy: read 33 at ~33 km/h (once) | findings.md § 1A12 |
| `1A13` | `400E` | `07` -> `08` while the window switch is held | findings.md § 1A13 |
| `1A15` | `D907` | tailgate motion: ~`0x0877` while moving, near 0 at rest | findings.md § 1A15 |
| `1650` | `EEE1` | counter, +1 during a charge | findings.md § 1650 |

## 4. Divergence warnings

Same DID, different meaning — proven on this car; never carry a decode across modules:

- `D906`: brake pedal sensor B on `1701` (findings.md § 1701; signals.yaml id brake_pedal_sensor_b) vs tailgate position 0..~3198 on `1A15` (findings.md § 1A15; signals.yaml id tailgate_position).
- `D938`: park_selected `00`/`01`/`02` on `1201` (findings.md § 1201; signals.yaml id park_selected) vs a rolling window-run log of 10-byte records on `1A12` (findings.md § 1A12).
- `D927`: front-left flap position on `1A11` (findings.md § 1A11; signals.yaml id temp_flap_fl) vs a camera variant entry on `1301` (`D921`-`D927`; findings.md § 1301).
- `EE13`: discharge counter (mAh) on `1635` (findings.md § 1635; signals.yaml id discharge_counter) vs the charge pilot on `1650` and `1656` (byte 1 follows the cable, `5a` plugged / `01` unplugged; `pilot_duty`) and hazardous on `1301`, where a read can knock the ECU off the network (findings.md § 1301). Never broadcast-read it.
- `E307`: drive engaged `01`/`02` on `1637` (signals.yaml id drive_engaged) vs front unit active on `1631` (`front_drive_engaged`) vs a constant `80` on `1601`.
- `EE71`: lifetime AC energy on `1650` vs steering-wheel-heat flags on `1A01` vs `ffffff` on `1635`.
- `40A3`: seat slide at offset 6 on `1A28` (`pass_seat_slide`) vs rear backrest recline at offsets 2 and 8 on `1A29` (`rear_recline_left`/`rear_recline_right`).
- `EE02`/`EE07`: different lengths and values across `1601`, `1635` and `1650` (ledger T23, T25, T26).

Withdrawn or non-portable decodes — do not republish:

- `1637:E319` was published as "forward gear"; it is torque direction, and the parked gear decode from `D938`/`E319`/`E307` would read R while regenerating in D (findings.md § 1637; DISCOVERIES.md entry 2026.11.13).
- `1C01:D112` bit `02` was published as the driver belt; the low bits track supply voltage (findings.md § 1C01; DISCOVERIES.md entry 2026.11.13).
- Single-pass decodes withdrawn as time-confounded: `1601 E391`/`E392`/`E4AF` (findings.md § 1601; DISCOVERIES.md entry 2026.11.13); `1701 2B33` is noise, not one-pedal (findings.md § 1701; DISCOVERIES.md entry 2026.11.12).
- US-car meanings that do not hold here: `DD0A 0d` = "on", not driving (findings.md § intro); `1201 D938 01` = "not in P", not moving (findings.md § 1201; DISCOVERIES.md entry 2026.11.12.2).
