# Discovery log

One entry per release. A release marks the end of a session at the car (or a batch of sessions) and records what was learned: new signals, modules identified, corrections, and what was looked for but not found. Releases are notes only; there are no assets. See "Releases" in `README.md` for the process.

Confidence follows `catalogue/signals.yaml`: **C** = the same change seen at least twice in both directions; **P** = anything less.

<!-- New entries go directly below this line, newest first. The heading must be "## <version> - <title>".
Layout (from 2026.12.12): an intro paragraph with no signal codes, then sections (Now Confirmed, New Confirmed,
New Provisional, Stronger, still Provisional, Corrections, Leads, Not found). Within each section, a "#### <address> <name> (<label>)"
heading per module from catalogue/modules.yaml (a short group name when one heading covers several modules), in address order. Each signal is one bullet, "`MODULE:DID` plain name", in DID order,
with the evidence as plain sub-bullets that name other signals in words, not codes. -->

## Unreleased - Which modules expect data from which, and which give the same value

Fault codes for lost communication and invalid data name the module that data is expected from. The public Networks page draws these links over the networks.

**New Provisional**

- Data expected from another module (no DID), from the standard codes for lost communication and invalid data: both drive motor controllers expect data from the high-voltage battery and the airbags. In `catalogue/links.yaml`.
  - U0111 and U0151 are in the lists of both controllers, and their names say which module is meant.
- The same value on several modules (no DID): fifteen quantities, each given by two to twelve modules. In `catalogue/links.yaml`.
  - Road speed on twelve modules, outside temperature on eleven, the locked state on five, battery voltage on four, the other eleven on two or three.
  - The readings follow each other in the watch logs and snapshots. Which module is the source is not shown by that.

**Leads**

- Data expected from another module (no DID): 15 more links, from standard codes with a general name, each matched to a module of this car by what that module does.
  - Central electronics as the body control module, vehicle dynamics as the powertrain controller, the brakes as the ABS and park brake, the rear and front motors as drive motors A and B, the charger as the converters, infotainment as the instrument cluster.

## 2027.01.02.2 - Torque at each axle, fine vent positions, and which modules share a network

The lists of supported fault codes show which networks each module checks. Modules that name the same one are probably connected to it. The public site has a page for them.

The rest comes from working through 572 undecoded readings that change, using recordings already made: torque and force at each axle, battery temperatures, more copies of known states, and the time since the last software installation. Two drives on 2027-01-02 added the brake pedal and the front drive unit in the state words of the vehicle dynamics module, and showed the torque and force limits level at constant power. The fine positions of five face vents and a second creep setting are Confirmed, from steps marked earlier.

**New Confirmed**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:D3A0` byte 4: creep setting, second copy (confirmed in Park only)
  - Creep switched on and off in Park on 2026-11-14 and on 2026-12-16: 02, 01, 02 both times.
  - Equal to the first reading in 54 of 54 snapshots.
  - Rest of the reply: bytes 0-3 and 6 are 0 and byte 5 is 40 in every read.

#### 1A11 Climate (CCM)
- `1A11:FDE1` bytes 45-46: driver left (centre) face vent, left/right position, fine second reading (motor counts, runs the opposite way)
  - Moved at marked steps on 2026-11-22 and 2026-12-20: 18 rises and 11 falls, with the first position reading moving the other way.
  - 478 same-pass rows, rank r -0.931, moves under way included.
  - Rest of the reply: the three vent positions in coarse steps (bytes 52, 64 and 70, Provisional) and the travel of each motor two bytes before its position; the other bytes are not decoded.
- `1A11:FDE1` bytes 57-58: driver right (door-side) face vent, left/right position, fine second reading (motor counts, runs the opposite way)
  - Moved at marked steps on 2026-11-22 and 2026-12-20: 17 rises and 14 falls, with the first position reading moving the other way.
  - 479 same-pass rows, rank r -0.944, moves under way included.
  - Rest of the reply: the three vent positions in coarse steps (bytes 52, 64 and 70, Provisional) and the travel of each motor two bytes before its position; the other bytes are not decoded.
- `1A11:FDE1` bytes 75-76: passenger left (door-side) face vent, up/down position, fine second reading (motor counts, runs the opposite way)
  - Moved at marked steps on 2026-11-22 and 2026-12-20: 9 rises and 11 falls, with the first position reading moving the other way.
  - 476 same-pass rows, rank r -0.975, moves under way included.
  - Rest of the reply: the three vent positions in coarse steps (bytes 52, 64 and 70, Provisional) and the travel of each motor two bytes before its position; the other bytes are not decoded.
- `1A11:FDE1` bytes 81-82: passenger right (centre) face vent, left/right position, fine second reading (motor counts, runs the opposite way)
  - Moved at marked steps on 2026-11-22 and 2026-12-20: 16 rises and 12 falls, with the first position reading moving the other way.
  - 477 same-pass rows, rank r -0.821, moves under way included.
  - Rest of the reply: the three vent positions in coarse steps (bytes 52, 64 and 70, Provisional) and the travel of each motor two bytes before its position; the other bytes are not decoded.
- `1A11:FDE1` bytes 87-88: passenger right (centre) face vent, up/down position, fine second reading (motor counts, runs the opposite way)
  - Moved at marked steps on 2026-11-22 and 2026-12-20: 9 rises and 11 falls, with the first position reading moving the other way.
  - 475 same-pass rows, rank r -0.991, moves under way included.
  - Rest of the reply: the three vent positions in coarse steps (bytes 52, 64 and 70, Provisional) and the travel of each motor two bytes before its position; the other bytes are not decoded.

**New Provisional**

- Networks (no DID), from the "bus off" codes (failure type 88) in the lists of supported codes of 32 modules: 21 are named, nine of them by more than one module. In `catalogue/networks.yaml`.
  - U0037 (`1A01`, `1A12`, `1A13`, `1A21`, `1A22`, `1BB3`, `1BB4`): central electronics, the four doors and both headlamps.
  - U1C60 (`1A11`, `1A15`, `1A30`): climate, tailgate and interior lighting.
  - U1C40 (`1301`, `1670`, `1675`, `1676`, `1701`): both brake units and both steering channels, with the Mobileye unit.
  - U1C50 (`1015`, `1670`, `1675`, `1676`, `1701`): both brake units and both steering channels, with park assist.
  - U1C45 (`1631`, `1637`, `1675`, `1701`): both brake units and the two drive motor controllers.
  - U0064 (`1001`, `1601`, `1633`, `1635`, `1C01`): gateway, vehicle dynamics, gear stalk, high-voltage battery and airbags.
  - U0028 (`1601`, `1656`, `1672`): vehicle dynamics, the charging-related module at `1656` and the steering angle sensor.
  - U102A (`1001`, `1011`, `1023`): gateway, telematics and key system.
  - U1C00 (`1201`, `1212`, `1213`): infotainment, audio amplifier and rear-seat screen.
  - Named by one module only: U0080 (`1601`), U1029 (`1001`), U10B9 (`1A30`), U1440 (`1023`), U1C20 (`1201`), U1C55 (`1614`),
    U1C78 (`1344`), U1C7A (`1015`), U1CC1 (`1301`), U1CC2 (`1301`), U1CC3 (`1301`), U2E50 (`1A01`).
  - No network (`1314`, `1316`, `1317`, `1650`): the dash camera, the pair at `1316` and `1317`, and the charger name none.
  - No list (`1012`, `1202`, `1251`, `1615`, `1691`, `1A27`, `1A28`, `1A29`, `1B61`): these gave no list.
  - Each code was in every list its modules gave, read on 8 to 11 days.
  - No wiring or traffic was looked at. It is an assumption that the maker's own codes mean the same on every module.

#### 1001 Gateway (VGM)
- `1001:D091` bytes 0-22: time the car was last switched on (UTC, text)
  - Within 2.7 s of the change of power mode at 6 of 6 switch-ons recorded live, tow mode included.
  - 21 different times over 53 snapshots; unchanged between switch-ons.
  - Rest of the reply: bytes 23-24 are not decoded.
- `1001:FD40` byte 8: car on or in tow mode, as seen by the gateway (second byte)
  - Equal to byte 0 in every read; 01 in 13 of 13 snapshots with the car on or in tow mode, 00 in the other 40.
  - Rest of the reply: byte 0 is the same state (Provisional); the other bytes never changed.

#### 1015 Park assist / 360 camera (WAM)
- `1015:FD20` bytes 10-11: 12 V supply at the park assist module (raw, scale fitted)
  - 26 of 26 steps of 0.5 V or more went the same way.
  - Looser inside one voltage band: r 0.80 from 13.5 to 14.5 V.
  - Rest of the reply: the other words are not decoded.
- `1015:FD20` bytes 12-13: 12 V supply at the park assist module (raw, second word, scale fitted)
  - Moves as the word before it; 25 of 25 steps of 0.5 V or more the same way.
  - Looser inside one voltage band: r 0.80 from 13.5 to 14.5 V.
  - Rest of the reply: the other words are not decoded.

#### 1201 Infotainment (IHU)
- `1201:FEFC` byte 2: power mode, a code of its own
  - One code per power mode in 65 of 66 snapshots; 0a once, in the mode that otherwise gives 09.
  - Rest of the reply: byte 0 is the power mode itself (Provisional); the other bytes are not decoded.

#### 1202 Camera / vision (TVM)
- `1202:DB51` bytes 2-5: time of the newest entry in an event log (4 s a count)
  - 200 entries of six bytes, newest first: a code, then the time.
  - Entries that two snapshots close in time both bound fit 4.00 s a count, none outside; 27,462 neighbouring entries of the two logs, none out of order.
  - Rest of the reply: bytes 0-1 are the code of the newest entry and the rest 199 older entries; what the codes mean is not known.
- `1202:DB52` bytes 2-5: time of the newest entry in an event log (4 s a count)
  - 200 entries of six bytes, newest first: a code, then the time.
  - Entries that two snapshots close in time both bound fit 4.00 s a count, none outside; 27,462 neighbouring entries of the two logs, none out of order.
  - Rest of the reply: bytes 0-1 are the code of the newest entry and the rest 199 older entries; what the codes mean is not known.

#### 1314 Dash camera (DVR 12V)
- `1314:D960` bytes 4-7: time of the last switch-off at the end of a drive (car clock, newest of ten)
  - 12 of 13 recorded switch-offs have an entry 0.7 to 5.7 s before the change; none of 7 switch-ons has.
  - Never later than the clock in 42 snapshots, 15 different times.
  - Rest of the reply: byte 3 is a number from 0 to 4 that is not decoded; nine older entries of the same layout follow.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:D911`: highest battery temperature, as the vehicle dynamics module has it
  - Equal to the highest of the 28 pack sensors in 31 of 31 snapshots; 7 rises and 5 falls.
- `1601:D912`: mean battery temperature, as the vehicle dynamics module has it
  - Within 0.32 C of the mean of the 28 pack sensors in 31 of 31 snapshots; 7 rises and 4 falls.
- `1601:D913`: lowest battery temperature, as the vehicle dynamics module has it
  - Within 0.5 C of the lowest of the 28 pack sensors in 31 of 31 snapshots, equal in most; 8 rises and 6 falls.
- `1601:E300`: accelerator pedal, first sensor (counts, 20 released)
  - Lies on the curve of the matching byte of the Confirmed pedal reading (within 0.55 % in the middle).
  - Rank r 0.53 over 165 close rows, 0.13 with one side moved a pass.
- `1601:E301`: accelerator pedal, second sensor (counts, 7 released)
  - Lies on the curve of the matching byte of the Confirmed pedal reading (within 0.64 % in the middle).
  - Rank r 0.53 over 165 close rows, 0.13 with one side moved a pass.
- `1601:E302`: accelerator pedal, third reading
  - Pressed or released as the Confirmed pedal reading in 435 of 459 rows read up to 4 s apart in 21 logs.
  - Rank r 0.53 over 165 close rows, 0.13 with one side moved a pass.
- `1601:E31E`: front motor turning
  - Agrees with the front motor speed in 130 of 136 rows of 56 logs; 21 changes together, 5 alone, read 4 s apart.
  - 2 in four snapshots with that speed at 0; 0 once.
- `1601:E323` bytes 2-3: front motor torque, finer reading (counts; scale not proven)
  - Four times the coarse reading: 47 changes the same way, none opposite.
  - Rest of the reply: bytes 0-1 are 0.
- `1601:E324`: drive torque in coarse steps (counts, + = drive; scale not proven)
  - With the catalogued drive torque: 251 changes the same way and 60 opposite, r 0.625 over 363 rows.
  - The same sign as the pack current in 233 of 242 rows.
- `1601:E325`: drive torque in coarse steps, second reading (counts, + = drive; scale not proven)
  - With the catalogued drive torque: 251 changes the same way and 61 opposite, r 0.631 over 362 rows.
  - The same sign as the pack current in 235 of 242 rows.
- `1601:E326`: front motor torque in coarse steps (counts; scale not proven)
  - Not 0 in 36 of 46 rows with the front motor turning, in 2 of 90 with it stopped; 17 changes together.
- `1601:E3D5`: front axle torque at the wheels (+ = drive, - = regeneration; unit not proven)
  - Not 0 in 34 of 45 rows with the front motor turning and in none of 91 with it stopped; 19 changes together.
- `1601:E3F3`: front motor torque (unit not proven)
  - A fixed part of the front axle torque: 41 changes the same way, none opposite. Within 12 of 0 in all rows with the front motor stopped.
- `1601:E3F5`: rear axle torque at the wheels (+ = drive, - = regeneration; unit not proven)
  - With the catalogued drive torque: 288 changes the same way and 25 opposite, r 0.921 over 352 rows; 0.06 with one side moved a pass.
  - With the front torque added it gives the drive torque (-610 and -330 against -940).
- `1601:E3F6`: rear motor torque (+ = drive, - = regeneration; unit not proven)
  - 11.63 to 11.69 times smaller than the rear axle torque, the ratio of motor to wheel speed (11.58).
  - With the catalogued drive torque: 285 changes the same way and 22 opposite, r 0.926.
- `1601:E412` bytes 2-3: rear axle torque, the regenerating part plus about 862 (what the offset is for is not known)
  - With the regenerating part: 75 changes the same way and 5 opposite, r 0.929.
  - Rest of the reply: bytes 0-1 are 0.
- `1601:E413` bytes 2-3: rear axle torque, the driving part (0 under regeneration; unit not proven)
  - With the driving part of the rear axle torque: 278 changes the same way and 13 opposite, r 0.975 over 377 rows; 0.07 with one side moved a pass.
  - Rest of the reply: bytes 0-1 are 0 in every read.
- `1601:E414`: rear axle torque, the regenerating part as a positive number (unit not proven)
  - With the regenerating part of the rear axle torque: 79 changes the same way and 1 opposite, r 0.939 over 373 rows.
- `1601:E416`: rear axle torque, the driving part plus about 857 (what the offset is for is not known)
  - With the driving part: 267 changes the same way and 24 opposite, r 0.971.
- `1601:E417`: front axle torque, the driving part (unit not proven)
  - Follows the driving part of the front axle torque: 28 changes the same way, 1 opposite, 7 logs.
- `1601:E418`: front axle torque, the regenerating part as a positive number (unit not proven)
  - Follows the regenerating part of the front axle torque: 15 changes the same way, 2 opposite, 5 logs.
- `1601:E421` byte 0: front motor turning, second reading
  - Agrees with the front motor speed in 131 of 136 rows of 57 logs; 22 changes together, 3 alone.
  - Rest of the reply: bytes 1-3 read 38 1e 02 in every read, not decoded.
- `1601:E422` byte 0 bit 20: brake pedal pressed, second reading
  - 9 of 9 steps of the Confirmed brake pedal switch in two drive logs (4 presses, 5 releases), and 49 of 49 snapshots, 14 of them pressed.
  - Rest of the reply: the other bits of byte 0 are the Pilot Assist state (Provisional); bytes 1-3 are not decoded.
- `1601:E423` byte 1 bit 10: front motor wanted
  - Set within 1.3 s of the front drive unit becoming active in 5 of 5 starts, and cleared 1 to 6 s before it drops out in 4 of 4 ends.
  - Set for 824 of 981 s with the front motor turning and 79 of 13,115 s with it still.
  - Rest of the reply: byte 3 bit 80 is the brake pedal (Provisional); byte 0 and the other bits are not decoded.
- `1601:E423` byte 3 bit 80: brake pedal pressed, third reading
  - The same steps and snapshots as the second reading; byte 2 bit 01 is the opposite.
  - Rest of the reply: byte 0 and the other bits of bytes 1 to 3 are not decoded.
- `1601:E42C` byte 0 bit 08: front drive unit active, as the vehicle dynamics module has it
  - 9 of 9 steps of the front unit's own state in two drive logs (5 on, 4 off), within 1.1 s.
  - Set for 936 of 979 s with the front motor turning and 83 of 13,101 s with it still, in 57 logs.
  - Rest of the reply: bit 20 was set for about a second at some of the changes; the rest is not decoded.
- `1601:E42D` byte 3 bit 01: front drive unit active, as the vehicle dynamics module has it, second reading
  - Changed with the first reading at 25 of 25 steps (12 on, 13 off).
  - The same as the first reading in 57 of 57 snapshots, 4 of them active, and in 135 of 136 same-pass rows.
  - Rest of the reply: byte 2 is 01 in Performance; the rest is not decoded.
- `1601:E430` byte 0 bit 40: brake pedal held in D or R
  - Set in 9 of 9 snapshots with the pedal pressed in D or R and in none of 5 pressed in P or N.
  - 5 of 9 pedal steps in two drive logs; the 4 missed belong to two presses of under 2 s.
  - Rest of the reply: byte 1 bits 04, 08 and 10 change with the front motor; the rest is not decoded.
- `1601:E454`: rear axle torque at the wheels, second reading (unit not proven)
  - r 0.91 and 0.77 against the change of speed in two fast logs.
  - With the catalogued drive torque: 241 changes the same way and 68 opposite, r 0.698, read seconds apart.
- `1601:E456`: front axle torque at the wheels, second reading (unit not proven)
  - Not 0 in 34 of 45 rows with the front motor turning and within 8 of 0 in all with it stopped; 18 changes together.
- `1601:E465`: car moving
  - Agrees with the road speed in 351 of 358 rows of 55 logs and in 41 of 41 snapshots, all standing.
- `1601:E46E`: rear motor torque, second reading (unit not proven)
  - A fixed 11.73 times smaller than the third axle torque reading: 294 changes the same way and 8 opposite.
- `1601:E473`: front axle torque at the wheels, third reading (unit not proven)
  - Not 0 in 34 of 45 rows with the front motor turning and within 8 of 0 in all with it stopped; 17 changes together.
- `1601:E474`: rear axle torque at the wheels, third reading (unit not proven)
  - r 0.91 and 0.78 against the change of speed in two fast logs.
  - With the catalogued drive torque: 226 changes the same way and 85 opposite, r 0.609, read seconds apart.
- `1601:E47F`: standing still in a driving gear
  - Set in 30 of 31 rows standing in D or R and in none of 622 others; five changes each way together with that state, 5 logs.
- `1601:E493`: rear drive force (- = regeneration; unit not proven)
  - The same sign as the pack current in 221 of 254 rows.
  - 0.37 of it, with the front force added, is the sum of the two axle torques, the wheel radius in m (152 rows).
- `1601:E494`: front drive force (- = regeneration; unit not proven)
  - 0 in all 91 rows with the front motor stopped and not in 36 of 45 with it turning; 18 changes together.
- `1601:E4C0` byte 1: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 or 266 changes the same way and 16 or 17 opposite, r 0.92 to 0.93 over 369 rows; 0.09 with one side moved a pass.
  - Rest of the reply: byte 5 is the same reading; byte 3, and byte 7 as its copy, is the front force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C0` byte 3: front drive force in coarse steps (counts, scale not proven)
  - At its zero in 302 or 303 of 305 rows with the front motor stopped, off it in 34 of 45 with it turning; 15 changes together.
  - Rest of the reply: byte 7 is the same reading; byte 1, and byte 5 as its copy, is the rear force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C1` byte 1: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 or 266 changes the same way and 16 or 17 opposite, r 0.92 to 0.93 over 369 rows; 0.09 with one side moved a pass.
  - Rest of the reply: byte 5 is the same reading; byte 3, and byte 7 as its copy, is the front force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C1` byte 3: front drive force in coarse steps (counts, scale not proven)
  - At its zero in 302 or 303 of 305 rows with the front motor stopped, off it in 34 of 45 with it turning; 15 changes together.
  - Rest of the reply: byte 7 is the same reading; byte 1, and byte 5 as its copy, is the rear force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C2` byte 1: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 or 266 changes the same way and 16 or 17 opposite, r 0.92 to 0.93 over 369 rows; 0.09 with one side moved a pass.
  - Rest of the reply: byte 5 is the same reading; byte 3, and byte 7 as its copy, is the front force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C2` byte 3: front drive force in coarse steps (counts, scale not proven)
  - At its zero in 302 or 303 of 305 rows with the front motor stopped, off it in 34 of 45 with it turning; 15 changes together.
  - Rest of the reply: byte 7 is the same reading; byte 1, and byte 5 as its copy, is the rear force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C3` byte 1: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 or 266 changes the same way and 16 or 17 opposite, r 0.92 to 0.93 over 369 rows; 0.09 with one side moved a pass.
  - Rest of the reply: byte 5 is the same reading; byte 3, and byte 7 as its copy, is the front force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C3` byte 3: front drive force in coarse steps (counts, scale not proven)
  - At its zero in 302 or 303 of 305 rows with the front motor stopped, off it in 34 of 45 with it turning; 15 changes together.
  - Rest of the reply: byte 7 is the same reading; byte 1, and byte 5 as its copy, is the rear force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C4` byte 1: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 or 266 changes the same way and 16 or 17 opposite, r 0.92 to 0.93 over 369 rows; 0.09 with one side moved a pass.
  - Rest of the reply: byte 5 is the same reading; byte 3, and byte 7 as its copy, is the front force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C4` byte 3: front drive force in coarse steps (counts, scale not proven)
  - At its zero in 302 or 303 of 305 rows with the front motor stopped, off it in 34 of 45 with it turning; 15 changes together.
  - Rest of the reply: byte 7 is the same reading; byte 1, and byte 5 as its copy, is the rear force (Provisional); bytes 0, 2, 4 and 6 stay at the zero of the same scale.
- `1601:E4C5` byte 2: front drive force in coarse steps (counts, scale not proven)
  - With the front drive force: 31 or 32 changes the same way and 4 or 5 opposite, r 0.75 to 0.79 over about 360 rows.
  - Rest of the reply: byte 3, and byte 7 as its copy, is the rear force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C5` byte 3: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 to 268 changes the same way and 16 to 20 opposite, r 0.91 to 0.92 over about 370 rows.
  - Rest of the reply: byte 7 is the same reading; byte 2 is the front force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C6` byte 2: front drive force in coarse steps (counts, scale not proven)
  - With the front drive force: 31 or 32 changes the same way and 4 or 5 opposite, r 0.75 to 0.79 over about 360 rows.
  - Rest of the reply: byte 3, and byte 7 as its copy, is the rear force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C6` byte 3: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 to 268 changes the same way and 16 to 20 opposite, r 0.91 to 0.92 over about 370 rows.
  - Rest of the reply: byte 7 is the same reading; byte 2 is the front force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C7` byte 2: front drive force in coarse steps (counts, scale not proven)
  - With the front drive force: 31 or 32 changes the same way and 4 or 5 opposite, r 0.75 to 0.79 over about 360 rows.
  - Rest of the reply: byte 3, and byte 7 as its copy, is the rear force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C7` byte 3: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 to 268 changes the same way and 16 to 20 opposite, r 0.91 to 0.92 over about 370 rows.
  - Rest of the reply: byte 7 is the same reading; byte 2 is the front force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C8` byte 2: front drive force in coarse steps (counts, scale not proven)
  - With the front drive force: 31 or 32 changes the same way and 4 or 5 opposite, r 0.75 to 0.79 over about 360 rows.
  - Rest of the reply: byte 3, and byte 7 as its copy, is the rear force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C8` byte 3: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 to 268 changes the same way and 16 to 20 opposite, r 0.91 to 0.92 over about 370 rows.
  - Rest of the reply: byte 7 is the same reading; byte 2 is the front force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C9` byte 2: front drive force in coarse steps (counts, scale not proven)
  - With the front drive force: 31 or 32 changes the same way and 4 or 5 opposite, r 0.75 to 0.79 over about 360 rows.
  - Rest of the reply: byte 3, and byte 7 as its copy, is the rear force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4C9` byte 3: rear drive force in coarse steps (counts, scale not proven)
  - With the rear drive force: 265 to 268 changes the same way and 16 to 20 opposite, r 0.91 to 0.92 over about 370 rows.
  - Rest of the reply: byte 7 is the same reading; byte 2 is the front force (Provisional); bytes 1, 5 and 6 go with the front force and bytes 0 and 4 loosely with the rear.
- `1601:E4D0` byte 2 bit 08: car moving
  - Agrees with the road speed in 355 of 363 rows of 55 logs and in 41 of 41 snapshots, all standing.
  - Rest of the reply: byte 0 bit 08 is set whenever the charging state is not 0, charging or not; the other bits are not decoded.
- `1601:EEB2` byte 9: 12 V supply in whole volts (rounded down)
  - Equal to the supply reading rounded down in 57 of 57 snapshots and 560 of 565 same-pass rows; the other five at a change.
  - Rest of the reply: byte 10 is the same voltage; bytes 1-2 follow it loosely; the other bytes are not decoded.
- `1601:EEB3` byte 1: 12 V supply in whole volts (rounded down)
  - Equal to the supply reading rounded down in 57 of 57 snapshots and 59 of 63 same-pass rows; the other four at a change.
  - Rest of the reply: the other bytes never changed.
- `1601:EF07` byte 2 bits 40 and 80: gear in use
  - Fits the gear reading in 71 of 71 rows and in 57 of 57 snapshots, N counted with P (neither bit).
  - R rests on two snapshots of one session.
  - Rest of the reply: byte 4 is the next entry; bit 10 of byte 2 goes with the brake, loosely; the other bytes are not decoded.
- `1601:EF07` byte 4: car moving
  - Agrees with the road speed in 356 of 359 rows and in 41 of 41 snapshots, all standing; five changes together.
  - It missed half of the short stops.
  - Rest of the reply: byte 2 bits 40 and 80 are the gear in use (Provisional); the other bytes are not decoded.
- `1601:EF16` byte 4: 12 V supply in whole volts (rounded down)
  - Equal to the supply reading rounded down in 57 of 57 snapshots and 200 of 203 same-pass rows; the other three at a change.
  - Rest of the reply: not decoded.
- `1601:EFAA` byte 6 bit 02: AC charging, as in the state words
  - Equal to the Confirmed charging bit in 57 of 57 snapshots, 11 set, and in all rows of 56 logs, none set.
  - Rest of the reply: the other state words are not decoded.
- `1601:EFAB` byte 2 bit 02: AC charging, as in the state words
  - Equal to the Confirmed charging bit in 57 of 57 snapshots, 11 set, and in all rows of 56 logs, none set.
  - Rest of the reply: the other state words are not decoded.
- `1601:EFD0` byte 3: 12 V supply in whole volts (rounded down)
  - Equal to the supply reading rounded down in 57 of 57 snapshots and 263 of 267 same-pass rows; the other four at a change.
  - Rest of the reply: byte 36 equals the power mode in the same snapshots; the state words in bytes 4-35 are not decoded.

#### 1635 HV battery (BECM)
- `1635:491B`: mean battery temperature (0.5 C steps)
  - Within 0.32 C of the mean of the 28 pack sensors in 46 of 46 snapshots, r 0.992.
- `1635:4945` bytes 1-2: highest battery sensor temperature
  - Equal to the highest of the 28 pack sensors in 46 of 46 snapshots and 9 of 9 log rows; 11 rises and 11 falls.
  - Rest of the reply: byte 0 is the number of that sensor, in 45 of 46.
- `1635:49A1` bytes 1-2: lowest battery sensor temperature
  - Equal to the lowest of the 28 pack sensors in 46 of 46 snapshots and 9 of 9 log rows.
  - Rest of the reply: byte 0 is the number of that sensor, in 45 of 46.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:E314`: leaves 0 when the high voltage is on (counts, first of a pair; what it stands for is not known)
  - At its zero (8188) in 4 of 4 reads with the high voltage off and at 12147 in 49 of 50 with it on.
- `1637:E315`: leaves 0 when the high voltage is on (counts, second of a pair; what it stands for is not known)
  - At its zero (8188) in 4 of 4 reads with the high voltage off and at 4228 in 49 of 50 with it on.
- `1637:E346`: car on, as seen by the rear drive motor controller
  - On in 15 of 15 snapshots with the car on and in none of 37 others, as on the front unit.
- `1637:EEC5`: car on, as seen by the rear drive motor controller (second reading)
  - On in 15 of 15 snapshots with the car on and in none of 37 others, as on the front unit.
- `1637:EED1` byte 2: high voltage off, as seen by the rear drive motor controller
  - 10 in 4 of 4 reads with the high voltage off and 00 in 48 of 48 with it on; changed 1 s after the switch-off in the one log that holds one.
  - Rest of the reply: bytes 0, 1 and 3 are 0.

#### 1650 Charger / charge inlet (CDD)
- `1650:EE04`: output of the 12 V converter (0.1 V a count, scale not proven)
  - 143 to 146 at 14.2 V, 153 to 155 at 15.1 to 15.2 V asked for, 0 to 46 with the converter off, in 7,827 rows and 55 snapshots.
  - Two switches inside logs, one each way.

#### 1656 Charging controller (?)
- `1656:D90B`: high with an AC cable in (raw; unit not known)
  - No mismatch with the charge pilot level in 19,155 same-pass rows; three rises and three falls in 4 logs.

#### 1670 Power steering (PSCM)
- `1670:3017`: car on, as seen by the power steering
  - On in 16 of 16 snapshots with the car on and in none of 37 others.

#### 1676 Power steering, second channel (?)
- `1676:3017`: car on, as seen by the power steering, second channel
  - On in 5 of 5 snapshots with the car on and in none of 33 others.

#### 1A01 Central electronics (CEM)
- `1A01:40AF`: time since the last software installation (65535 = 18.2 hours or more)
  - Counts one a second: five reads on 2026-12-16 all lead back to one start within 2 s.
  - Both starts, on 2026-11-22 and 2026-12-16, lie within about 2 minutes of a new entry in the software history.
  - 65535 in the other 116 snapshots.
- `1A01:41ED`: car standing still
  - Ten changes each way in 3 logs, each within one pass of a stop or a start.
  - f0 in 52 of 52 snapshots taken at a standstill.
- `1A01:7000` byte 0 bit 01: headlights on, second reading
  - Equal to the headlight state in 122 of 122 snapshots, 22 on, and in 11 of 11 log rows.
  - Rest of the reply: byte 11 bit 10 goes with the welcome lamp in the snapshots but not in the logs; the other bytes are not decoded.
- `1A01:EE61` byte 5: number of entries in the software history
  - 6, 7 and 8, each step at the same time as a new entry in the history (2026-11-22 and 2026-12-16).
  - Rest of the reply: bytes 0-4 and 6-7 are 0.
- `1A01:F011` byte 3 bit 02: steering wheel heating on, second reading
  - Equal to the steering wheel heating state in 122 of 122 snapshots, 22 on, and in 42 of 42 log rows; once on and once off inside a log.
  - Rest of the reply: not decoded.

#### 1A12 Driver door (DDM)
- `1A12:42C9` byte 0: number of the stored position set in use (1 or 2)
  - 2 in 37 snapshots and 1 in 28; eight switches, four each way, in the same gaps on both front doors.
  - The driver's stored mirror position splits with it, with no overlap.
  - Rest of the reply: byte 1 bit 01 switches with how the last window run ended; the stored records in bytes 2-157 are not decoded.
- `1A12:D921`: lock of the driver door
  - Equal to the lock state of the same module in 65 of 65 snapshots, 47 locked and 18 unlocked; the same codes are Confirmed on the rear doors.
- `1A12:FE11`: lock of the driver door, second code
  - Equal to the lock state of the same module in 65 of 65 snapshots, 47 locked and 18 unlocked; the same codes are Confirmed on the rear doors.

#### 1A12, 1A13, 1A21 Three doors (DDM, PDM, RLDM)
- `D90A` bytes 2-3: window position stored during the last closing by the switch (0 = none since the module woke; what point of the run it is, is not known)
  - Not 0 in 45 of 45 reads with such a closing in the stored window records, 0 in 217 of 228 without one.
  - Inside the travel of that closing each time, short runs included.
  - Rest of the reply: bytes 0 and 1 are not decoded.

#### 1A13 Passenger door (PDM)
- `1A13:42C9` byte 0: number of the stored position set in use (1 or 2)
  - 2 in 32 snapshots and 1 in 26; eight switches, four each way, in the same gaps on both front doors.
  - The driver's stored mirror position splits with it, with no overlap.
  - Rest of the reply: byte 1 bit 01 switches with how the last window run ended; the stored records in bytes 2-157 are not decoded.
- `1A13:D921`: lock of the passenger door
  - Equal to the lock state of the same module in 58 of 58 snapshots, 39 locked and 19 unlocked; the same codes are Confirmed on the rear doors.
- `1A13:FE11`: lock of the passenger door, second code
  - Equal to the lock state of the same module in 58 of 58 snapshots, 39 locked and 19 unlocked; the same codes are Confirmed on the rear doors.

#### 1A29 Rear seat (SMB)
- `1A29:FD02`: supply voltage at an output that switches on and off (0 = off)
  - A twelfth of a volt a count: within 0.25 V of the supply in 36 of 36 snapshots with it on, at four supply levels.

#### 1BB4 Right headlamp (HCMR)
- `1BB4:4359` byte 0: dipped beam level, channel 4359, right headlamp
  - 100 with the dipped beam on and 0 with it off in 232 passes of the 2026-11-10 and 2026-11-11 logs, and in 36 of 36 snapshots.
  - Rest of the reply: three 12-bit numbers, the first probably a set current, and a last byte that is probably a temperature; not graded.
- `1BB4:435B` byte 0: dipped beam level, channel 435B, right headlamp
  - 100 with the dipped beam on and 0 with it off in 272 passes of the 2026-11-10 and 2026-11-11 logs, one miss at a switch, and in 36 of 36 snapshots.
  - Rest of the reply: three 12-bit numbers, the first probably a set current, and a last byte that is probably a temperature; not graded.
- `1BB4:435E` byte 0: dipped beam level, channel 435E, right headlamp
  - 100 with the dipped beam on and 0 with it off in 256 passes of the 2026-11-10 and 2026-11-11 logs, and in 36 of 36 snapshots.
  - Rest of the reply: three 12-bit numbers, the first probably a set current, and a last byte that is probably a temperature; not graded.
- `1BB4:4360` byte 0: position light level, channel 4360, right headlamp
  - Equal to the second position light channel (Provisional) in 256 of 256 passes and 35 of 35 snapshots; 3 rises and 3 falls.
  - Rest of the reply: three 12-bit numbers, the first probably a set current, and a last byte that is probably a temperature; not graded.
- `1BB4:4361` byte 0: position light level, channel 4361, right headlamp
  - Equal to the second position light channel (Provisional) in 204 of 204 passes and 35 of 35 snapshots; 3 rises and 3 falls.
  - Rest of the reply: three 12-bit numbers, the first probably a set current, and a last byte that is probably a temperature; not graded.
- `1BB4:4363` byte 0: position light level, channel 4363, right headlamp (stays on while indicating)
  - Equal to the second position light channel (Provisional) in 35 of 35 snapshots and 243 of 253 passes; in the other ten it stays at 15 while that one is at 0.
  - Rest of the reply: three 12-bit numbers, the first probably a set current, and a last byte that is probably a temperature; not graded.

**Stronger, still Provisional**

#### 1344 Front radar (FLR4)
- `1344:FD05`: vehicle speed, front radar copy
  - 0.990 of the speed worked out from the car's own position: r 0.997 over 46 stretches of 8 s, middle difference 0.4 km/h above 20 km/h. Three other speed readings are at 0.990 to 0.994 of it in the same stretches.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3C9`: drive torque at the wheels
  - Against the change in speed it gives a car of 2,510 kg (1,077 rows, -3.3 to 2.7 m/s2; 2,494 and 2,677 in the two halves), so the numbers fit Nm.
- `1601:E3CF`: most drive torque one motor can give
  - Times the rear motor speed it is level at 205 kW from 6,000 to 9,000 rpm: 139 pairs, nine in ten within 203.4 to 205.7.
- `1601:E471`: most drive force the car can give
  - Times the speed it is level at 332 to 334 kW from 65 to 107 km/h (156 pairs), 0.89 of the battery's power limit at the time.

**Corrections**

#### 1301 Mobileye SuperVision driver assistance (ADCU3)

- `1301:EE14` blocked read: restarts the unit at once
  - One read on 2027-01-02, parked: no answer in 3 minutes, and the unit's uptime counts from 0.06 s after the read was sent.
  - The gateway and the vehicle dynamics module answered every time meanwhile, so the refused connections after the read of 2026-11-14 are not shown to come from it. Nor is the blink of the passenger airbag lamp, which also follows the laptop connecting and disconnecting.
  - One fault code of the unit, D04549, went from not tested to failing and confirmed. It was also failing after the read of 2026-11-14, and not in the 40 reads of the list from 2026-12-23 to 2027-01-02.
  - It was still failing in 12 lists 7 hours later, with the car on and after the day's drives. The screens showed no message.
  - The block stays.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:D911` highest, `D912` mean and `D913` lowest: battery temperatures
  - They were only described as values around 2,600 that are not tyre pressures.
- `1601:EFAA` byte 6 bit 02: AC charging
  - The one snapshot of 2026-12-16 listed as an exception is none: the Confirmed charging bit is set in it too.
  - Rest of the reply: the other state words are not decoded.

#### 1A01 Central electronics (CEM)
- `1A01:41ED`: car standing still
  - It was described as not a clean standstill flag, from a comparison of levels at 18 s a pass. Ten changes each way all lie within one pass of a stop or a start.

**Leads**

#### 1314 Dash camera (DVR 12V)
- `1314:D230`: a log of ten numbers and times, mostly the same events as the switch-off log
  - 116 of 124 different times are in both logs.
- `1314:D237`: a log of ten states and times on the car's clock
  - 281 different times; the states are 2, 4, 5, 6 and 7 and mostly run 4, 5, 6.
  - Of 290 entries in snapshots that also hold the gateway's two logs, 4 are within 0.1 s of an entry in one of them and none in the other.

**Not found**

#### 1314 Dash camera (DVR 12V)
- The emergency recording after hard braking
  - 12 stops of 4 m/s2 or more in 27 h of recordings; the two logs of numbers and times reach back over 8 of them and have no entry within 10 s of any.
  - None of the module's readings was taken within a minute after such a stop, so a state that lasts only as long as the recording is not ruled out.

## 2027.01.02 - 12 V supply on 39 modules, gear stalk, park button, rear motor currents, cabin temperature and the lock log confirmed

The 12 V supply readings of 39 modules are now Confirmed, from two starts and two stops of the 12 V converter. So are the gear direction, two more channels of the gear stalk, the park button, the rear motor's three phase currents, the tailgate's movement, the cabin temperature, the power from the charger, the charging hours and a flag for the car being on in thirteen modules. The car keeps a log of its last ten lockings: the time and odometer of each are Confirmed, how it was locked is Provisional, and a second log is probably one of unlockings. The telematics module holds the car's position and height above sea level; the values are kept private. Provisional readings include vehicle speed on four more modules, torque and force at the wheels, front motor currents, body movement at each corner, a date and time in one packed form on ten modules, and how long each headlamp light has been lit. The Mobileye unit gives its clock, temperatures, voltages and hours of use. More of the tyre sensors' own radio message is decoded, 37 modules were read in the extended diagnostic session, and some notes are corrected.

**Now Confirmed**

#### 1011, 1023, 1A11 Supply readings in 0.1 V steps (TEM, BNCM, CCM)
- `DD02`: 12 V supply, 0.1 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.1, 14.2, 12.4, 14.2, 12.4 V on `1011`, within 0.1 V of the reference on all three.

#### 1012, 1015, 1201, 1212, 1301, 1314, 1316, 1317, 1344, 1601, 1614, 1631, 1633, 1635, 1637, 1650, 1670, 1672, 1675, 1691, 1701, 1A12, 1A13, 1A15, 1A21, 1A22, 1A27, 1A28, 1A29, 1A30, 1BB3, 1BB4, 1C01 Supply readings of 33 modules (DMM, WAM, IHU, AUD, ADCU3, DVR 12V, ?, ?, FLR4, VDDM, SUM, BCM, EGSM, BECM, IEM, CDD, PSCM, SAS, ?, ?, BSCM, DDM, PDM, POT, RLDM, RRDM, SMD, SMP, SMB, ILCM, HCML, HCMR, SRS)
- `DD02`: 12 V supply, 0.25 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.0 to 12.5 V with it off and 14.0 to 14.25 V with it on, on all 33.
  - The reference read 12.09, 14.18, 12.35, 14.20 and 12.34 V, all within 0.35 V.

#### 1201 Infotainment (IHU)
- `1201:D91B`: odometer in steps of 4 km on drives
  - Within 4 km of the app's odometer in 36 of 37 pairs on seven days, 5 km in the other.
  - Seven rises, and it held while parked.

#### 1316, 1317, 1344, 1672, 1C01 Module supply voltage (?, ?, FLR4, SAS, SRS)
- `D112`: 12 V supply at the module, 0.08 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.0 to 12.4 V with it off, 13.9 to 14.1 V with it on, on all five.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E30F`: gear direction (01 forward, 02 reverse, 03 neither)
  - Marked R, N, D, P twice on 2027-01-01: 02, 03, 01, 03 both times, within 0.4 s of the gear reading.
  - 01 in all 7 snapshots in D, 02 in both in R, and 03 in all 36 in P and the one in N.

#### 1633 Gear stalk (EGSM)
- `1633:D920`: gear stalk push, fourth channel (01 idle, 02 towards R, 04 towards N or D)
  - Marked R, N, D, P twice on 2027-01-01: 02 at both pushes towards R, 04 at all four towards N or D, 01 between.
- `1633:DA02`: gear stalk push, sixth channel (01 idle, 02 towards R, 03 towards N or D)
  - The same rounds: 03 at all four pushes towards N or D; 02 at the second push towards R and at one extra push, not at the first, a short one.

#### 1701 Brake system (BSCM)
- `1701:F442`: module supply voltage
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.19, 14.27, 12.44, 14.29, 12.43 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.

#### 1A01 Central electronics (CEM)
- `1A01:421E`: set by mirror defrost and by some remote climate starts
  - Two marked remote climate starts and stops on 2026-12-31 at 3 C outside: set at both starts, clear at both stops, with the mirror heaters off.
  - Set and cleared with the marked mirror defrost presses of 2026-12-20.
  - Clear in four snapshots with remote climate on at 9 C or more, set in two at 5.0 and 8.5 C.
- `1A01:4443` bit `0x40`: second copy of it
  - The same in all 138 snapshots and at every marked change.
  - Rest of the reply: the other bits are door bits, see the leads.
- `1A01:4446` bit `0x40`: third copy of it
  - The same in all 138 snapshots and at every marked change. Also set on a charge on 2026-11-10.
  - Rest of the reply: the other bits are door bits, see the leads.

#### 1A12, 1A13, 1A21, 1A22 Doors (DDM, PDM, RLDM, RRDM)
- `D110`: 12 V supply at the door modules, 0.01 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.11, 14.22, 12.45, 14.24, 12.43 V on the driver door, within 0.1 V of the reference on all four.

#### 1A15 Tailgate (POT)
- `1A15:D110`: 12 V supply at the tailgate module, 0.01 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.25, 14.37, 12.58, 14.40, 12.55 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.

#### 1C01 Airbags (SRS)
- `1C01:D128`: 12 V supply at the airbag module, 0.01 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.09, 14.15, 12.32, 14.15, 12.32 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.

**New Confirmed**

#### 1001 Gateway (VGM)
- `1001:D111`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.10, 12.30, 14.10, 12.30 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: within 0.15 V in 53 snapshots on 15 days.
- `1001:FD00` bytes 3 and 19: 12 V supply at the gateway, two readings
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 120, 141, 123, 141, 123 and 58, 68, 60, 69, 60.
  - r 0.9986 and 0.990 with the gateway's 0.1 V reading over 53 snapshots on 15 days. 0.1 and about 0.2 V a count.
  - Rest of the reply: not decoded.
- `1001:FE03` bytes 2-3 and 18-19: 12 V supply at the gateway, two finer readings
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 1,721, 2,020, 1,763, 2,023, 1,763 and 1,282, 1,502, 1,313, 1,505, 1,312.
  - r 0.9988 with the gateway's 0.1 V reading over 53 snapshots on 15 days. About 0.007 and 0.0095 V a count.
  - Rest of the reply: not decoded.

#### 1011 Telematics (TEM)
- `1011:D110`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.10, 12.30, 14.20, 12.30 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: within 0.1 V in 41 snapshots on 15 days.
- `1011:FD50` bytes 0-7: the car's position, longitude then latitude
  - Two signed 32-bit values, degrees x 3,600,000. Values are not published.
  - Left the same area as the owner's phone on three drives and came back into it on three, within four minutes each time.
  - The same at a second area about 12 km away, once in and once out, within ten minutes.
  - Rest of the reply: bytes 8-9 are the height (Confirmed).
- `1011:FD50` bytes 8-9: height above sea level, whole metres
  - Against the ground height in the Copernicus 30 m height model at the same position: 677 places on 39 days, median difference 0.4 m, within 5 m at 78 % and within 10 m at 98 %, r 0.998.
  - 18 climbs and 27 descents of 20 m or more on 14 days: the reading moved the same way in all 45, by the same amount to a median of 2 m and 9 m at worst.
  - Against a 1 m laser survey of the ground, which covers part of the area: 250 places, median difference 2 m, within 10 m at 98 %.
  - 30 places passed on two or more days: median difference 2 m.
  - Rest of the reply: bytes 0-7 are the position (Confirmed).

#### 1012 Driver monitoring (DMM)
- `1012:D963`: 12 V supply at the module, 0.1 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.20, 12.35, 14.20, 12.40 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - 4,039 readings in 38 logs against a confirmed 12 V reading: r 0.962, median 0.05 V below it, 98.8 % within 0.15 V of that.
  - Fell from 13.4 to 12.4 V with the gateway's supply reading on 2026-12-25, within 0.2 V at 12 points.

#### 1015 Park assist / 360 camera (WAM)
- `1015:D111`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 11.75, 14.00, 12.25, 14.25, 12.25 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: 0 to 0.5 V below it in 54 snapshots on 15 days.

#### 1015, 1212, 1650, 1A11, 1A12, 1A13, 1A15, 1A21, 1A22, 1A27, 1A28, 1A29, 1A30 Car on, from the power mode (WAM, AUD, CDD, CCM, DDM, PDM, POT, RLDM, RRDM, SMD, SMP, SMB, ILCM)
- `DD0A`: `0d` means the car is on
  - Three switch-ons and three switch-offs read on each module, four of each on the interior lighting module, from 2026-12-25 to 2027-01-01; no mismatch with the app.
  - The app had no value during the drive of 2026-12-30, which is not counted.
  - What `01` and `02` stand for stays Provisional.

#### 1023 Key system control module (BNCM)
- `1023:7001`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 11.90, 14.10, 12.30, 14.10, 12.30 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: within 0.2 V in 33 snapshots on 12 days.
- `1023:D91B`: 12 V supply at the key system module, second reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 11.90, 14.10, 12.30, 14.10, 12.20 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's supply reading: slope 0.984, r 0.9971 over 65 watch passes, 0.9002 when shifted 60 s
  - Snapshots: slope 1.018, r 0.9990 over 33, equal in 28, both from 12.0 to 15.1 V
  - 2026-12-07: r 0.9987 over 30 passes; 2026-12-26: r 0.4127 over 35 passes, largest error about 0.1 V
  - 12 values from 11.8 to 15.1 V in all

#### 1201 Infotainment (IHU)
- `1201:D110`: 12 V supply, second reading (0.25 V steps)
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.25, 12.38, 14.25, 12.25 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.2 V of the confirmed 12 V reading on another module in 47 of 48 snapshots
  - Raw 49 (12.25 V) beside 12.2 and 12.4 V; raw 56 (14.0 V) beside 14.1 and 14.2 V; raw 60 (15.0 V) beside 15.0 and 15.1 V
  - One outlier: 14.25 V beside 12.6 V
  - 7 different values in 77 snapshots, 12.0 to 15.0 V

#### 1212 Audio amplifier (AUD)
- `1212:D900`: car on, `3c` or `3d`
  - 732 reads against the app, three switch-ons and three switch-offs, no mismatch.
  - In all 11 snapshots with the car on and in none of the other 40.
  - `35` was read for 20 s with the car parked, so one of the two bits alone does not show it.

#### 1301 Mobileye SuperVision ECU (ADCU3)
- `1301:D018` bytes 0-3: 12 V supply at the unit, mV
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 11.93, 14.04, 12.18, 14.06, 12.19 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.2 V of the unit's other supply reading in 27 snapshots on 11 days, 12.0 to 15.0 V, r 0.996.
  - Rest of the reply: bytes 8-11 the unit's current, bytes 12-179 42 voltages (Provisional); bytes 4-7 follow the 12 V supply too.
- `1301:D112`: 12 V supply at the unit, 0.08 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 11.84, 13.92, 12.08, 13.92, 12.08 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.25 V of the unit's other supply reading in 27 snapshots on 11 days, 11.8 to 14.9 V, r 0.997.

#### 1314 Dash camera recorder (DVR 12V)
- `1314:D992`: 12 V supply, mV
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.14, 12.30, 14.17, 12.35 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.22 V of the module's other supply reading in 42 snapshots on 15 days, 12.0 to 15.1 V, r 0.997.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3A7` byte 2 bit `02`: set while charging from AC
  - 106 reads against the app, four starts and four stops, no mismatch.
  - Set in 10 of 10 snapshots taken while charging and in none of 59 others.
  - Rest of the reply: not decoded.
- `1601:E420` byte 2 bit `02`: set while climate runs with the car off
  - 83 reads against the app, three starts and three stops, no mismatch.
  - Set in 3 of 3 snapshots with climate running and the car off, and in none of 54 others.
  - Rest of the reply: byte 3 bit `80` is its inverse; byte 0 carries the gear (a lead); the others are not decoded.
- `1601:E4A3`: high-voltage power from the charger
  - 582 reads against the wallbox's own power reading: four rises and four falls, no mismatch.
  - 6.14 kW at 7.13 kW from the wall, 6.42 at 7.08, 6.60 at 6.89 and 4.06 at 4.52; -0.6 to 0 kW with the wallbox at 0.

#### 1614 Suspension (SUM)
- `1614:D905`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.10, 14.20, 12.35, 14.20, 12.40 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: three equal readings, 0 to 0.2 V above it in 36 snapshots on 12 days.

#### 1615 Steering column lock (SCL)
- `1615:2008`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.00, 12.25, 14.00, 12.25 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - 0.25 V a count, the same as the gear stalk's own supply reading in 21 of 21 snapshots on eight days, 12.0 to 15.0 V.
  - Rose from 14 to 15 V within 2 s of leaving park and went back after it; rose from 12.25 to 14 V as the car woke.

#### 1633 Gear stalk (EGSM)
- `1633:D904`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.10, 14.20, 12.35, 14.20, 12.40 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: 0 to 0.2 V above it in 40 snapshots on 13 days.
- `1633:D910`: park button, raw level
  - Three marked presses in P on 2027-01-01: 59585 or 59586 released, 41603 pressed, each time.
  - 59585 or 59586 in all 41 snapshots.
- `1633:D917`: park button on the gear stalk (00 released, 01 pressed)
  - Three marked presses in P on 2027-01-01: 01 while held, 00 after each.
  - 00 in all 41 snapshots.
- `1633:D921`: park button, second reading
  - The same as the first at all three presses and in all 41 snapshots.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:EE9C`: rear motor phase current, first of three
  - Marked P, R, N, D, P twice on 2027-01-01, counts from rest: 3, 49, -4, 41, 4 and 4, 41, -4, 49, 4.
  - 26 in D, 3 in P, 26 in D again at marked gear changes on 2026-11-20.
  - It balances the other two: the three add up to between -12 and 22 counts at eight stops.
- `1637:EE9D`: rear motor phase current, second of three
  - Marked gear changes on 2026-11-11, in counts from rest: 5 in P, 50 in D, -4 in P, 41 in R, -4 in N.
  - It stayed within -10 to 10 in 39 snapshots with the drive not engaged.
  - The three currents add up to between -12 and 22 counts at eight stops in D or R, at a size of 35 to 58.
  - As three windings 120 degrees apart, their direction averaged 48 to 62 degrees behind the rotor angle at five stops in D (the gear not read at one), 48 to 52 ahead at three in R.
  - On two drives their size follows the unit's current reading divided by motor speed: r 0.996 and 0.998 over 12 groups.
- `1637:EE9E`: rear motor phase current, third of three
  - The same gear changes: -8 in P, -24 in D, 5 in P, -25 in R, -3 in N.
  - It stayed within -8 to 18 in 39 snapshots with the drive not engaged.
  - The sum, the direction and the size are those given for the second current.
- `1637:EEC4`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.25, 14.50, 12.62, 14.50, 12.50 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: 0.25 to 0.5 V above it in 52 snapshots on 13 days.

#### 1650 Charger and charge inlet (CDD)
- `1650:EEE1`: lifetime charging time
  - Rose by 12.4, 9.6, 3.8, 1.0 and 0.9 h where the wallbox gave power for 12.51, 9.58, 3.61, 0.94 and 0.85 h.
  - No rise in 15 stretches without charging, from 2026-12-23 to 2026-12-31.
  - One count (0.1 h) every 6 minutes while charging; 1,924.9 h by 2026-12-31.

#### 1675 Second brake unit (?)
- `1675:FD02`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.10, 12.25, 14.10, 12.30 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: five readings, within 0.2 V in 41 snapshots on 12 days.
- `1675:FD11`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.10, 12.25, 14.10, 12.30 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: within 0.2 V in 41 snapshots on 12 days.
- `1675:FD19`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.10, 12.25, 14.10, 12.30 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: within 0.2 V in 41 snapshots on 12 days.

#### 1A01 Central electronics (CEM)
- `1A01:40EF` bytes 15-18: time of the last locking (car clock)
  - The reply is ten records of 28 bytes, newest first, one for each time the car was locked.
  - 55 of 58 records within 5.1 s of the app showing the car locked; 0.3 of 58 with the records moved by 10 minutes to 2 hours.
  - A record for every marked remote lock, none for a marked unlock.
  - Rest of the reply: byte 1 is how the car was locked (Provisional), bytes 24-26 the odometer (Confirmed). The other bytes are not decoded. The nine older records have the same layout.
- `1A01:40EF` bytes 24-26: odometer at the last locking
  - Equal to the app's odometer at that time in 57 of 58 records, 1 km more in the other, at 21 different distances.
  - Rest of the reply: byte 1 is how the car was locked (Provisional), bytes 15-18 the time (Confirmed). The other bytes are not decoded. The nine older records have the same layout.
- `1A01:4304` bytes 0-1 and 2-3: 12 V supply, mV
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.08, 14.22, 12.38, 14.25, 12.43 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.15 V of the module's Confirmed supply reading in 122 snapshots on 16 days, 12.1 to 15.2 V.
- `1A01:4305` bytes 0-1: 12 V supply, mV
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.14, 12.38, 14.16, 12.32 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.15 V of the module's Confirmed supply reading in 122 snapshots on 16 days, 12.1 to 15.2 V.
  - Rest of the reply: byte 2 read `01` every time, meaning not known.
- `1A01:432D` bytes 1-2: 12 V supply, mV
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.06, 14.22, 12.41, 14.24, 12.44 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.15 V of the module's Confirmed supply reading in 122 snapshots on 16 days, 12.1 to 15.2 V.
  - Rest of the reply: byte 0 read `01` or `04`, byte 4 mostly `00`, meaning not known.
- `1A01:EE93` bytes 1-2: 12 V supply, mV
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.10, 14.21, 12.44, 14.23, 12.43 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.15 V of the module's Confirmed supply reading in 122 snapshots on 16 days, 12.1 to 15.2 V.
  - Rest of the reply: byte 0 read `03`, meaning not known.
- `1A01:EE94` bytes 1-2: 12 V supply, mV
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.12, 14.20, 12.39, 14.22, 12.39 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.15 V of the module's Confirmed supply reading in 122 snapshots on 16 days, 12.1 to 15.2 V.
  - Rest of the reply: byte 0 read `04`, byte 4 mostly `00`, meaning not known.
- `1A01:EE95` bytes 1-2: 12 V supply, mV
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.14, 14.21, 12.45, 14.22, 12.40 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Within 0.15 V of the module's Confirmed supply reading in 122 snapshots on 16 days, 12.1 to 15.2 V.
  - Rest of the reply: byte 0 read `03`, meaning not known.

#### 1A11 Climate (CCM)
- `1A11:9800` bytes 2-3: cabin temperature
  - Against the cabin temperature the app shows: 29 pairs on 2026-12-25 from 24.3 to 34.8 °C, median difference 0.1 °C, through three falls and two rises.
  - 6.2 to 9.5 °C in parked snapshots on cold days.
  - Rest of the reply: bytes 0-1 and 4-7 not decoded.
- `1A11:D949`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.10, 14.20, 12.40, 14.20, 12.40 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: 0 to 0.1 V above it in 84 snapshots on 17 days.
- `1A11:DD0B` byte 1 bit `04`: climate running, second reading
  - Switched at five marked climate starts and five marked stops on 2026-11-22.
  - The same as the Confirmed climate running reading in 88 of 88 snapshots.
  - Rest of the reply: bytes 0 and 2 and the other bits of byte 1 were 0 in all of them.

#### 1A12 Driver door (DDM)
- `1A12:FE04`: 12 V supply at the module, further reading
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 2,243, 2,657, 2,299, 2,661, 2,298.
  - r 0.9995 or better with the module's own supply reading over 64 snapshots on 16 days. About 0.005 V a count.

#### 1A12, 1A13, 1A22 Three doors (DDM, PDM, RRDM)
- `1A12:DD0B`, `1A13:DD0B`, `1A22:DD0B` byte 0 bit `04`: set while the car is on
  - Three switch-ons and three switch-offs against the app on each, no mismatch.
  - Set in all 12, 11 and 12 snapshots with the car on and in none of the other 52, 46 and 48.
  - Rest of `1A12:DD0B`, `1A13:DD0B` and `1A22:DD0B`: not decoded.

#### 1A13 Passenger door (PDM)
- `1A13:FE04`: 12 V supply at the module, further reading
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 2,216, 2,633, 2,277, 2,637, 2,276.
  - r 0.9995 or better with the module's own supply reading over 57 snapshots on 16 days. About 0.005 V a count.

#### 1A15 Tailgate (POT)
- `1A15:D904` byte 0: 12 V supply at the tailgate module, whole volts
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.00, 12.00, 14.00, 12.00 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Four values seen, 12 to 15, while the finer supply reading at this module ran from 1229 to 1535 counts
  - r 0.998 over 59 snapshots, largest error 0.21
  - r 0.996 over 20 pairs in one log on 2026-12-25, falling to 0.895 when one side is read 60 s later
  - Always 15 in the 11 snapshots in power mode 0d, and 12 or 14 in power mode 01
  - Rest of the reply: byte 1 held the same value as byte 0 in every read
- `1A15:D907` bytes 0-1: tailgate movement, positive opening and negative shutting
  - Two marked openings (2,167 on 2026-11-10, 1,745 to 6,334 on 2026-12-31) and two shuttings (-2,750, and -1,061 to -3,272).
  - 0 or -4 at rest. Single reads of -32,768 at rest are taken as no value.
  - Rest of the reply: bytes 2-3 are not decoded; see Leads.

#### 1A21 Left rear door (RLDM)
- `1A21:FE04`: 12 V supply at the module, further reading
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 2,224, 2,639, 2,287, 2,644, 2,282.
  - r 0.9995 or better with the module's own supply reading over 60 snapshots on 16 days. About 0.005 V a count.

#### 1A22 Right rear door (RRDM)
- `1A22:FE04`: 12 V supply at the module, further reading
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 2,237, 2,651, 2,295, 2,654, 2,291.
  - r 0.9995 or better with the module's own supply reading over 60 snapshots on 16 days. About 0.005 V a count.

#### 1A27 Driver seat (SMD)
- `1A27:220A`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.20, 14.20, 12.50, 14.30, 12.50 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: within 0.35 V in 57 snapshots on 17 days.
- `1A27:F1F1`: 12 V supply, further reading
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 565, 671, 581, 673, 580.
  - r 0.999 with the module's other supply reading over 61 snapshots on 19 days. About 0.02 V a count.
- `1A27:FD00`: 12 V supply, further reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.15, 14.20, 12.47, 14.27, 12.47 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - r 0.999 with the module's other supply reading over 60 snapshots, 12.2 to 15.2 V.
- `1A27:FD01`: 12 V supply, further reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.17, 14.21, 12.48, 14.28, 12.48 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - r 0.999 with the module's other supply reading over 60 snapshots, 12.2 to 15.2 V.
- `1A27:FD04`: 12 V supply, further reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.18, 14.28, 12.49, 14.28, 12.49 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - r 0.998 with the module's other supply reading over 60 snapshots, 12.2 to 15.2 V.

#### 1A28 Passenger seat (SMP)
- `1A28:220A`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.10, 14.20, 12.50, 14.30, 12.50 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: within 0.35 V in 62 snapshots on 17 days.
- `1A28:F1F1`: 12 V supply, further reading
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 566, 673, 582, 674, 581.
  - r 0.999 with the module's other supply reading over 66 snapshots on 19 days. About 0.02 V a count.
- `1A28:FD00`: 12 V supply, further reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.15, 14.20, 12.47, 14.27, 12.47 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - r 0.999 with the module's other supply reading over 65 snapshots, 12.2 to 15.2 V.
- `1A28:FD01`: 12 V supply, further reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.17, 14.28, 12.48, 14.28, 12.48 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - r 0.999 with the module's other supply reading over 65 snapshots, 12.2 to 15.2 V.
- `1A28:FD04`: 12 V supply, further reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.18, 14.28, 12.49, 14.28, 12.49 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - r 0.997 with the module's other supply reading over 65 snapshots, 12.2 to 15.2 V.

#### 1A29 Rear seat (SMB)
- `1A29:220A`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.00, 14.10, 12.30, 14.10, 12.30 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: within 0.2 V in 70 snapshots on 16 days.
- `1A29:F1F1`: 12 V supply, further reading
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 572, 678, 587, 679, 586.
  - r 0.999 with the module's other supply reading over 74 snapshots on 18 days. About 0.02 V a count.
- `1A29:FD01`: 12 V supply, further reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.07, 14.08, 12.38, 14.08, 12.31 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - r 0.998 with the module's other supply reading over 73 snapshots.
- `1A29:FD04`: 12 V supply, further reading
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.01, 14.09, 12.32, 14.09, 12.32 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - r 0.997 with the module's other supply reading over 73 snapshots.

#### 1A30 Interior lighting (ILCM)
- `1A30:D111`: 12 V supply at the module, 0.1 V steps
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.10, 14.20, 12.40, 14.30, 12.40 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the driver door's supply reading: r 0.997, within 0.17 V in 34 snapshots.
  - Against the tailgate's in one log: 200 pairs from 12.5 to 14.4 V, median 0.07 V below it.

#### 1BB3 Left headlamp (HCML)
- `1BB3:4357`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.20, 14.30, 12.50, 14.30, 12.50 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: two readings, within 0.35 V in 35 snapshots on 13 days.

#### 1BB4 Right headlamp (HCMR)
- `1BB4:4357`: 12 V supply at the module
  - Two starts and two stops of the 12 V converter by marked remote climate on 2027-01-01: 12.10, 14.30, 12.50, 14.30, 12.50 V; the reference 12.09, 14.18, 12.35, 14.20, 12.34 V.
  - Against the module's other supply reading: two readings, within 0.3 V in 35 snapshots on 13 days.

#### 1C01 Airbags (SRS)
- `1C01:D127`: 12 V supply, second reading, 0.01 V steps
  - Rose at two starts of the 12 V converter and fell at two stops on 2027-01-01: 1,206, 1,415, 1,237, 1,415, 1,232.
  - Within 0.1 V of the first in 45 snapshots on 15 days, r 0.9987.

**New Provisional**

#### 1001 Gateway (VGM)
- `1001:FD40` byte 0: car on or in tow mode
  - `01` in 12 of 12 snapshots in those two modes, `00` in 40 of 40 others.
  - Rest of the reply: not decoded.

#### 1011, 1023, 1317, 1601, 1675, 1691, 1701, 1A27, 1A28, 1A29 Ten modules with a packed clock (TEM, BNCM, ?, VDDM, ?, ?, BSCM, SMD, SMP, SMB)
- `9007`: date and time, packed in bits
  - Year, month, day, hour, minute, second and a fraction, in 40 bits. UTC.
  - A valid time in all 491 snapshot reads, 4 to 332 s before the snapshot's stamp.
  - The left one of the two modules that may detect cabin occupants has the same layout with its clock never set: 2000-01-01 00:00:00 in 39 snapshots and 183 logs.

#### 1011 Telematics (TEM)
- `1011:D901`: car on, as seen by the telematics module
  - 01 in all 9 snapshots with the power mode at on, 00 in the other 32.
- `1011:D949`: temperature inside the telematics module
  - Follows the rear seat heater temperature at r 0.90 over 29 snapshots; 10 to 34 in 41 snapshots, 34 to 39 in two hours awake and parked.
  - The offset is not proven.
- `1011:D9A0`: second temperature inside the telematics module
  - r 0.961 with the first over 41 snapshots, 2 to 8 degrees lower; whole degrees in steps of 10 counts.
  - The offset is not proven.

#### 1012 Driver monitoring (DMM)
- `1012:D966`: temperature inside the module
  - Rose in 37 of 40 logs, always one degree at a time (595 changes). 10 to 50 C, with an offset of -40 that is not proven.
  - 5.5 C or more above the outside temperature in 17 snapshots.
- `1012:DA13`: car on
  - On in all 6 snapshots with the module's power mode at on, off in the 14 others.
- `1012:F1F2`: driving state, as the driver monitoring module sees it
  - 04 from 2.3 s after D to 0.3 s after P, standing, on 2027-01-01; 02 in P and R.
  - 03 through the drive of 2026-11-15; 01 in three snapshots with the car off and the driver's seat empty.

#### 1015 Park assist / 360 camera (WAM)
- `1015:FE13`: car awake or on
  - Clear when parked and set otherwise, by the module's own power mode, in 58 snapshots on 17 days and 41 log passes.

#### 1023 Key system control module (BNCM)
- `1023:7004` byte 0: a copy of the module's 12 V supply reading in `7001`
  - equal in 33 of 33 snapshots, over 9 different values
  - r 1.000 in each of 2 logs, 70 pairs; 0.43 when shifted 60 s
  - Rest of the reply: bytes 1-2 are not decoded; they take 3 values, mostly `3104`
- `1023:7204` byte 0: a copy of the module's 12 V supply reading in `7001`
  - equal in 33 of 33 snapshots, over 9 different values
  - r 1.000 in 1 log, 30 pairs; 0.14 when shifted 60 s
  - Rest of the reply: bytes 1-30 never changed and are not decoded
- `1023:D952` bytes 3-6: time of the newest entry in the key system log
  - Never later than the car clock in 41 snapshots, and never fell.
  - Rest of the reply: bytes 0-2 are the type of the entry, not decoded; the others are four older entries.
- `1023:D959` bytes 4-7: time of the newest entry in the second key system log
  - 0.1 or 0.2 s before that of the first log in 35 of 41 snapshots.
  - Rest of the reply: bytes 0-3 are the type of the entry, not decoded; the others are four older entries.
- `1023:D960` byte 1 (low half) to byte 3: vehicle speed, 20 bits, 9/20480 km/h per count
  - 411 readings from 20 to 117 km/h against the confirmed vehicle speed: r 1.0000, median difference 0.01 km/h, largest 1.14.
  - Followed two rises and three falls of 5 km/h or more. 0 in 38 parked snapshots.
  - Rest of the reply: the high half of byte 1 is the lock state (Confirmed); byte 0 not decoded.
- `1023:D964` byte 0: last key card read at the door, 04 accepted, 03 or 05 not accepted
  - 00 to 04 at the card unlock of 2026-12-07 and 03 to 04 at the card unlock of 2026-12-27; it stays at 04.
  - 03, 05 and 03 in the 10 s before the second one, while the card was held wrongly.
  - 00 in 40 of 41 snapshots and in every watch of other days. No change at a card lock, an app lock or a walk-away lock. Its return to 00 was not read.
  - Rest of the reply: byte 1 not decoded; byte 2 always 00.

#### 1201 Infotainment (IHU)
- `1201:D927`: minutes switched on this outing
  - Rose by the minutes that had passed in 11 of 12 pairs of snapshots with the car on, and by 3 in 5.3 minutes in the other.
  - Held in 32 of 33 pairs with the car off; in the other the car had been on for 2 minutes in between.
  - Two rises 60 s apart on the drive of 2026-12-31. Held 35 through a 40-minute stop; 0 again on later outings.
- `1201:D939`: charging, `03`
  - 84 reads against the app, four starts and four stops, no mismatch.
  - `01` in one snapshot taken while charging at 4 kW, on 2026-12-05.
- `1201:D93A`: car on
  - 03 in all 20 snapshots with the car on, never in the other 57.
- `1201:D93F`: minutes switched on this outing, second reading
  - Equal to the first at 10 rises on two drives, each within 0.1 s on 2027-01-01.
  - 0 in all 77 snapshots, 12 of them with the car on and out of P.
- `1201:DA2B`: vehicle speed, whole km/h
  - 1,132 changes in seven logs, 0 to 117 km/h, r 0.9996 against the confirmed vehicle speed.
  - Reads 1 km/h above it below 20 km/h, and 4 above it at 100 km/h.
  - 24 rises and 28 falls of 5 km/h or more. 0 in 74 parked snapshots.
- `1201:FEFC` byte 0: power mode, second reading
  - Equal to the module's power mode in 66 of 66 snapshots, four values.
  - Rest of the reply: not decoded.

#### 1213 Rear seat entertainment (RSEM)
- `1213:D137`: 12 V supply at the module, mV
  - Within 0.09 V of the confirmed supply reading of module `1656` in 29 snapshots on 11 days, 12.1 to 15.2 V, r 0.997.
  - The code that holds this supply on most modules reads 0 here.

#### 1251 Head-up display (HUD)
- `1251:D110`: 12 V supply at the module, 0.01 V steps
  - Within 0.03 V of the battery module's supply reading in 7 snapshots on two days: 13.98 to 13.99 V and 14.82 to 14.85 V, r 0.999.

#### 1301 Mobileye SuperVision ECU (ADCU3)
- `1301:9007`: date and time, UTC, packed in bits
  - A valid time in all 23 reads on nine days, 0 to 218 s behind the time the reading was filed.
- `1301:D017`: ten temperatures inside the unit, about 0.1 C a count
  - Their mean follows the battery cooling loop: r 0.985 over 26 snapshots, 3.9 to 5.7 C above it.
  - 7.4 to 22.4 C. A second reading holds the same ten.
- `1301:D018` bytes 8-11: current drawn by the unit, mA (scale not proven)
  - 1.89 to 2.00 A in 16 readings with the low-power state set, 2.54 to 4.46 A in 25 of 26 without it: 27 to 28 W and 35 to 55 W.
  - In the other it fell from 3.22 to 1.93 A within one snapshot, early in a charge.
  - A 0.88 V supply inside the unit sags as it rises: r -0.78 over 39 readings.
  - Rest of the reply: bytes 0-3 the 12 V supply (Confirmed), bytes 12-179 42 voltages (Provisional); bytes 4-7 follow the 12 V supply too.
- `1301:D018` bytes 12-179: 42 voltages inside the unit, mV
  - One follows the 12 V supply. Most of the others stay within 1 % in 585 reads on 12 days.
  - A second reading holds the same numbers.
  - Rest of the reply: bytes 0-3 the 12 V supply (Confirmed), bytes 8-11 the unit's current (Provisional); bytes 4-7 follow the 12 V supply too.
- `1301:D365`: the unit is in its low-power state
  - Set in 11 of 12 snapshot reads while charging, clear in all 15 without. In the one miss the unit's current fell within that snapshot.
  - One charge start on 2027-01-01: clear to set within 6 s, the unit's current 3.3 to 2.1 A.
  - Still set 57 minutes after that charge was stopped, the car awake.
- `1301:D911`: build time of the unit's software package
  - Both values, one for each car software release, are within 36 s of the packaging time in the package name.
- `1301:D92B` bytes 0-7: seconds awake with the car not on, since the last read
  - Equal to the time since the last read within 11 s in 13 parked intervals of 4 to 38 minutes.
  - Rest of the reply: bytes 8-15 time with the car on (Provisional), bytes 32-39 number of periods and bytes 40-47 their mean length (Provisional); bytes 16-31 not decoded.
- `1301:D92B` bytes 8-15: seconds with the car on, since the last read
  - Equal to the time since the last read to the second in two intervals of a drive, 378 and 275 s, and 0 in the 13 parked ones.
  - Rest of the reply: bytes 0-7 time with the car not on (Provisional), bytes 32-39 number of periods and bytes 40-47 their mean length (Provisional); bytes 16-31 not decoded.
- `1301:D92B` bytes 32-39: number of periods awake, since the last read
  - The two times together, divided by it, give the last number of the reply in all 213 reads.
  - Rest of the reply: bytes 0-7 and 8-15 the two times and bytes 40-47 the mean length (Provisional); bytes 16-31 not decoded.
- `1301:D92B` bytes 40-47: mean length of those periods, s
  - Equal to the two times together divided by the number of periods in all 213 reads.
  - Rest of the reply: bytes 0-7 and 8-15 the two times and bytes 32-39 the number of periods (Provisional); bytes 16-31 not decoded.
- `1301:D9FE`: the unit is in its low-power state, second reading
  - Set in all 9 snapshot reads while charging, clear in all 16 without.
  - Followed the first reading at the charge start of 2027-01-01, within 9 s, and stayed set with it after the charge.
- `1301:EE08`: number of times the unit has started
  - Went up over all 10 steps between snapshots in which the unit had restarted, and over none of the other 11.
  - It read 2,342 on 2026-12-25, up from 2,003 on 2026-11-11.

#### 1316 Perhaps cabin occupant detection, left (?)
- `1316:D901`: state after locking
  - Car on to a state of its own 18 times on 13 days, each within 1 s of the module's power mode reading locked; at rest 27 to 39 s later, median 31 (13 seen).
  - The five inside the app's history: within 2 s of the app's lock.
  - Once the power mode went to locked and this reading did not change; no lock was recorded then.
  - Per the Polestar 4 manual, the car sounds the alarm if it detects people or pets inside after locking.
  - The same reading on its pair stays at rest throughout.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:D287` bytes 0 and 2: second reading of a climate state
  - Equal to the Confirmed one in 57 snapshots and 79 log passes.
  - Rest of the reply: byte 1 is not decoded.
- `1601:D908`: position asked for, of something the climate system moves, 0 to 100 %
  - 100, 60, 50 and back to 100 within 4 s on 2027-01-01.
- `1601:D951`: 12 V supply, second reading
  - r 0.990 with the first over 57 snapshots on 15 days.
- `1601:D995` byte 0: position reached
  - From 100 to 50 in 3.5 s and back in 3.2 s after the position asked for; equal to it in 57 of 57 snapshots.
  - Rest of the reply: byte 2 read 80 on the way and 40 at rest; bytes 1 and 3 always 0.
- `1601:DD05`: outside temperature, 0.1 C a count
  - 2 to 11 C in 69 snapshots on 16 days. The offset is not proven.
  - Seven other modules give the same temperature within 1 C in every snapshot: 58 on the brake system, 43 on the central electronics, 44 on the steering angle sensor, 25 on each door.
  - r -0.990 with the raw reading of the right-hand door mirror over 25 snapshots.
  - Against the battery's outside temperature: 1.5 C below it to 3.5 C above it, r 0.81.
- `1601:E304` byte 0: 12 V supply in whole volts, rounded down
  - Right in 57 of 57 snapshots at 12, 14 and 15 V; 11 to 15 V in 57 logs, r 0.946 over 334 values.
  - Rest of the reply: not decoded.
- `1601:E38F`: battery discharge power limit, whole kW
  - Equal to the battery's discharge power limit rounded down to whole kW in 30 of 31 snapshots on 10 days, from 172 to 429 kW
  - r 0.999 against that limit over 194 passes on 3 days, the same way in 14 of 14 logs
  - Displayed charge and energy left fit less well: r 0.847 and 0.853 in logs
  - 122 values seen, from 172 to 461
- `1601:E39F` byte 1: load on the 12 V output of the DC-DC converter
  - r 0.991 with the charger module's 12 V output power over 25 snapshots on 10 days, 0 to 783 W. About 43 W a count.
  - r 0.991 with its 12 V output current, 0 to 53 A.
  - Rest of the reply: byte 0 was 16 in all 57 snapshots.
- `1601:E3C5`, `1601:E3C6`: a level that follows Pilot Assist
  - 17,384 in 57 snapshots and 49 log passes with it off; 20,824 to 21,456 in 111 passes with it requested or active.
  - The two are equal in 148 of 148 passes.
- `1601:E3C8`: drive torque at the wheels, second reading
  - Equal to the first reading within 2 counts in 1,411 of 3,159 same-pass rows; middle ratio 1.000 in drive and 1.001 in regeneration.
  - It stopped at -965 where the first went to -1885.
- `1601:E3C9`: drive torque at the wheels, plus for drive and minus for regeneration
  - r 0.960 against longitudinal acceleration over 3,363 same-pass rows in four logs on 2026-12-27, 2026-12-28 and 2026-12-30; 1,036 to 1,245 counts per m/s2 in each log.
  - r 0.894 against pack current over 3,727 passes on 8 days, the same way in 30 of 34 logs.
  - Sign the same as the pack current's in 264 of 277 rows over 20 A either way; 0 standing; seen from -2194 to 6612.
  - The unit is not proven: as Nm, with the acceleration reading at 1/128 m/s2 a count and a wheel radius of 0.371 m, the car would weigh 3,240 kg; at 0.001 g a count, 2,580 kg.
- `1601:E3CF`: most drive torque one motor can give
  - 342 from 1 to about 55 km/h; middle 316 at 60 to 80 km/h, 255 at 80 to 100, 210 at 100 to 120, 193 above. 279 same-pass rows in 56 logs on 8 days.
  - Rank r -0.977 against speed over 187 pairs; -0.716 with the speed taken five pairs later.
  - Times the rear motor speed: middle 193, 203 and 198 kW in the three bands above 60 km/h, 227 rows, while the battery's power limit ran from 299 to 461 kW.
  - 0 parked. The Nm unit rests on the motor speed being in rpm, which is not proven.
- `1601:E3D1`: most regeneration torque one motor can give
  - The negative of the upper limit: -343 where that reads 342, r -1.000 over 260 same-pass rows in 59 logs.
- `1601:E3D6`: drive torque at the wheels, perhaps one axle's share
  - Equal to the total between 50 and 1,000 (middle ratio 0.998, 1,612 rows); 0.56 to 0.62 of it above 1,000 (251 rows); 0.35 to 0.41 of it under -300 (658 rows).
  - Highest value 3960, the top value of the axle limit, with the total at 4332.
- `1601:E44F`: second reading of a level that is probably a coolant pump speed
  - Equal to the first in 53 of 54 snapshots, four levels.
- `1601:E470`: regeneration force, probably the limit
  - 0 standing; middle -2554 at 20 to 40 km/h, -2375 at 60 to 80, -2208 at 80 to 100, -2088 at 100 to 120, -1946 above. 163 same-pass rows in 56 logs on 8 days.
  - At 80 to 100 km/h it stayed between -2359 and -2115 in 46 rows.
  - Times the speed: middle 29 kW at 20 to 60 km/h, 46 at 60 to 80, 57 at 80 to 100, 63 above 100.
  - Rank r 0.878 against speed over 191 pairs; 0.701 with the speed taken five pairs later.
- `1601:E471`: most drive force the car can give
  - 21357 from 1 to about 55 km/h; middle 15484 at 60 to 80 km/h, 13412 at 80 to 100, 11509 at 100 to 120. 164 same-pass rows in 56 logs on 8 days.
  - Times the speed: 0.870, 0.893 and 0.890 of this module's battery power limit (middles) in the three bands above 60 km/h, 0.77 to 1.02 over 123 rows.
  - At low speed 5.39 times the axle torque limit: two axles and a wheel radius of 0.371 m give that.
  - Rank r -0.857 against speed over 186 pairs; -0.624 with the speed taken five pairs later.
- `1601:E480`: regeneration force, second reading
  - r 0.996 against the first over 353 same-pass rows in 57 logs, slope 1.001, 5 counts apart.
- `1601:E482`: regeneration force, third reading
  - r 0.996 against the first over 355 same-pass rows in 57 logs, slope 1.001, 5 counts apart.
- `1601:E496`: most drive torque one axle can give at the wheels
  - 3960 from 1 to about 55 km/h; middle 3522 at 60 to 80 km/h, 2864 at 80 to 100, 2419 at 100 to 120. 161 same-pass rows in 56 logs on 8 days.
  - 11.57 times the second motor torque limit in 304 same-pass rows, r 1.000.
  - Rank r -0.960 against speed over 184 pairs; -0.675 with the speed taken five pairs later.
- `1601:E49C`: most drive torque one motor can give, second reading
  - 342 from 1 to about 55 km/h; middle 248 at 80 to 100 km/h, 209 at 100 to 120. 161 same-pass rows in 56 logs.
  - r 0.960 against the first reading over 278 rows: the same at low speed, up to a third lower in single rows above 60 km/h.
- `1601:E49F`: regeneration torque at the wheels, probably the limit
  - 0.367 of the regeneration force reading in 346 same-pass rows of 57 logs, r 0.985.
  - 0 standing; middle -948 at 20 to 40 km/h, -819 at 80 to 100, -775 at 100 to 120.
- `1601:E4CA`, `1601:E4CB`, `1601:E4CC`, `1601:E4CD` bytes 1-2: vehicle speed
  - r 0.9999 or better with the reading after them over 358 to 1,023 log passes, 0 to 123 km/h.
  - Rest of `1601:E4CA`, `1601:E4CB`, `1601:E4CC` and `1601:E4CD`: bytes 5-6 hold the speed again; the others are not decoded.
- `1601:E4CE` bytes 1-2: vehicle speed, inside a longer record
  - r 0.999 against the confirmed vehicle speed in each of 2 logs, 737 pairs; -0.30 when shifted 60 s
  - r 0.99 against this module's own confirmed speed in earlier steady reads on 5 days
  - Slope against the whole m/s speed is 0.002176 m/s per count, about 0.0078 km/h
  - Highest value 15744, which is 123 km/h at this scale
  - Rest of the reply: Bytes 5-6 hold the speed again. Bytes 0 and 4 are flags (0 or 8). Bytes 3 and 7 move with `E3C9`, meaning not known
- `1601:EE1F`: battery cooling loop temperature, 0.1 C steps
  - r 0.992 with the whole-degree reading over 31 snapshots on 10 days, 4 to 15 C. The offset is fitted.
- `1601:EFFD` bytes 0-1 and 2-3: 12 V supply, two readings in 0.01 V steps
  - r 0.997 with the module's supply reading over 57 snapshots and over 310 values in 55 logs, 11.93 to 15.28 V.

#### 1614 Suspension (SUM)
- `1614:D901` bytes 1-4: damper command, second reading
  - Equal to the first in the same or the next pass in 82 % of 4,537 passes, r 0.96 to 0.98.
  - Rest of the reply: byte 0 was always 0.
- `1614:D903` bytes 0-1, 2-3, 4-5 and 6-7: body movement at each corner, second reading
  - r 0.90, -0.82, 0.84 and -0.87 with the first over 4,537 passes on two drives, 12 to 14 counts to one.
- `1614:D92F` byte 1: outside temperature, whole degrees
  - 1 below the steering angle sensor's outside temperature in 33 of 33 snapshots, 7 different values.
  - r 0.90 with the battery's outside temperature over the averages of 36 logs on 13 days; 0.60 at most with the logs shuffled.
  - Rest of the reply: bytes 0 and 2 were always 0.

#### 1631 Front drive motor controller (BCM)
- `1631:E306`: temperature in the drive unit, close to the cooling loop
  - Within 2 C of the temperature inside the drive unit in 54 of 54 snapshots, equal in 33.
  - r 0.995 with the drive cooling loop.
- `1631:E309`: front drive unit active (second reading)
  - Equal to the front drive unit active reading in 13 of 13 watch passes
  - Equal in 55 of 56 snapshots and scans; the odd one had 00 there and 01 here
  - The match goes away when one side is moved 60 s (r 0.16)
  - `02` seen 9 times from 2026-11-11 to 2026-11-14, `01` seen 59 times
- `1631:E346`, `1631:EEC5`: car on
  - Right in 14 of 14 snapshots with the car on and 38 of 38 others.
- `1631:E347`: temperature inside the drive unit, second reading
  - Equal to the first in 54 of 54 snapshots on 12 days, 6 to 29 C.
- `1631:E358`: front motor rotor angle
  - 0 to 360.00 electrical degrees: the phase currents turn once for each 360 of it.
  - Their direction averaged 53 to 59 degrees behind it at three stops (one read as D, the gear not read at the others), 46 to 47 ahead at two in R.
- `1631:EE9C`, `1631:EE9D`, `1631:EE9E`: front motor phase currents
  - They add up to between 1 and 25 counts at five stops with the front unit active, at a size of 31 to 41.
  - At rest through the marked gear changes of 2026-11-11, when the front unit was inactive.
- `1631:EEC3`: 12 V supply at the module, second reading, 0.25 V steps
  - Within 0.13 V of the confirmed supply reading of module `1656` in 29 snapshots on 11 days, 12.0 to 15.2 V, r 0.997.
- `1631:EEC4`: 12 V supply at the module, third reading, 0.25 V steps
  - 0.02 to 0.29 V above the same confirmed reading in 29 snapshots on 11 days, r 0.993.

#### 1631, 1637 Drive motor controllers, front and rear (BCM, IEM)
- `E335`, `E336`: the part of the motor current that sets the field, two readings
  - Negative when driving and when regenerating, in 99 to 100 % of 1,103 passes under load.
- `E337`, `E338`: the part of the motor current that makes torque, two readings
  - Positive when driving, negative when regenerating: r 0.81 to 0.90 with the module's drive current in four logs.
  - The size of the two parts together follows the size of the three phase currents, in the same counts: r 0.951 and 0.918 front, 0.926 and 0.959 rear; -0.09 to -0.01 when shifted.
  - The two readings of each part: r 0.996 to 0.999 on two drives, front motor.

#### 1633 Gear stalk (EGSM)
- `1633:D909`: 12 V supply, second reading
  - r 0.998 with the first over 41 snapshots on 14 days.

#### 1635 HV battery (BECM)
- `1635:49DE`: discharge power limit, in whole kW
  - equal to the discharge power limit rounded down to whole kW in 47 of 47 snapshots on 13 days, 139 to 429 kW
  - 12 changes together with the discharge power limit in 4 logs on 2 days, 0.9 expected by chance
  - r 0.993 with the discharge power limit over 52 passes on 2 days, the same direction in 4 of 4 single logs
  - in one log of 22 pairs, r 0.986 with the discharge power limit, 0.87 when shifted 60 s
- `1635:4AF3` bytes 0-5: raw counts behind two of the high-voltage levels
  - r 1.0000 with them over 46 snapshots on 15 days, 0 to 585. Each level is 0.415 x (counts - 245).
  - Rest of the reply: not decoded.
- `1635:D110`: 12 V supply, 1 mV a count
  - r 0.998 with the module's supply reading over 46 snapshots, 12.10 to 14.95 V.
- `1635:D962`, `1635:D963`: 2 C above and 2 C below the battery cooling loop temperature
  - Exact in 42 of 46 snapshots on 15 days, 1 C off in the other four. Always 4.00 C apart.
- `1635:EE06`: outside temperature, second reading
  - Equal to the first in 43 of 49 snapshots, 1.5 to 10 C, 0.5 C apart at most.
- `1635:EE96`: battery temperature, whole degrees
  - Within 2 C of the battery cooling loop in 46 of 46 snapshots, equal in 27, 14 to 25 C.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:E306`: temperature in the drive unit, close to the cooling loop
  - Within 2 C of the temperature inside the drive unit in 50 of 52 snapshots; 4 and 10 C above it in the others.
  - r 0.988 with the drive cooling loop.
- `1637:E309`: inverter drive engaged (second reading)
  - Equal to the drive engaged reading in 51 of 52 snapshots
  - In the one shared log, both read 01 for 41 s and both read 02 for 635 s, with no mismatch
  - 02 was seen only in power mode 0d (12 of 15 snapshots); all 37 snapshots in modes 01 and 02 read 01
  - Only 2 changes in the logs
- `1637:E347`: temperature inside the drive unit, second reading
  - Equal to the first in 51 of 52 snapshots on 13 days, 1 C off in the other.
- `1637:E358`: rear motor rotor angle
  - 0 to 360.00 electrical degrees: the phase currents turn once for each 360 of it.
  - Their direction averaged 48 to 62 degrees behind it at five stops in D (the gear not read at one), 48 to 52 ahead at three in R.
- `1637:EEB7`: follows the battery's charge power limit
  - 1026 less 1.85 counts per kW: r -0.9999 over 40 snapshots on 11 days, 61 to 171 kW.
- `1637:EEC3`: 12 V supply, second reading
  - r 0.997 with the first over 52 snapshots on 13 days, about 0.4 V below it.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE0F`: 12 V output voltage asked of the converter
  - Equal to the supply at the charger in 47 of 47 snapshots with the converter running: 14.2 V parked, 15.1 and 15.2 V with the car on.
  - 13.6 V in 7 of 7 snapshots with the converter off, while the supply was at 12.1 to 12.4 V.
- `1650:EEE7` bytes 6-8: charging time, third class
  - r 1.00 with the lifetime AC charge energy over 56 snapshots, 1.00 on the steps, 0.23 to 0.24 shifted by one
  - Moves one for one with the charging time: slope 0.99998, r 0.9999 over 489 passes on 2026-12-12
  - The six counters add up to 17613, 18306 and 19129, against a charging time of 17685, 18380 and 19206
  - Rest of the reply: Bytes 0-2, 3-5 and 9-17 are the other five class counters in the same form; what the classes stand for is not decoded
- `1650:EEE9` bytes 3-5: module running time, second class
  - 28843 to 28847 in five steps from 11:50 to 12:19 on 2026-12-11, one about every 6 minutes
  - Never fell in 643 rises, 26453 to 30909
  - All its counters add up to 30478 near 12:02 on 2026-12-11; two other class replies add up to 30480 within minutes of that
  - Rest of the reply: Bytes 0-2 and 6-32 are the other ten class counters in the same form; what the classes stand for is not decoded
- `1650:EEEA` bytes 0-2: module running time, first class
  - 21097, 21098 and 21099 in turn from 11:49 to 12:05 on 2026-12-11, about 6 minutes each
  - Never fell in 625 rises, 18762 to 23067
  - All its counters add up to 29228 on 2026-11-22 and 30480 on 2026-12-11; another class reply gives 29226 and 30480 within minutes
  - Rest of the reply: Bytes 3-20 are the other six class counters in the same form; what the classes stand for is not decoded
- `1650:FD41` byte 1: 12 V supply at the charger
  - Within 0.07 V of a Confirmed reading in 33 snapshots on 13 days, 12.1 to 15.1 V.
  - Rest of the reply: byte 0 was 0 in all of them.

#### 1670, 1676 Power steering (PSCM, ?)
- `1670:D111`, `1676:D111`: 12 V supply at the module
  - 0.1 V a count from 4.65 V, within 0.15 V of each module's other reading in 53 and 38 snapshots. The offset is fitted.

#### 1672 Steering angle (SAS)
- `1672:D005` bytes 0-3: a copy of the clock in `DD00`
  - Within 20 counts (2 s) of the clock in 57 of 57 snapshots, with 57 different values
  - Typically about 3 counts (0.3 s) behind the clock, with a slope of 1
  - Rest of the reply: bytes 4-7 look like an earlier reading of the same clock; bytes 8-22 are not decoded
- `1672:DD05`: outside temperature, whole degrees
  - Within 1 C of the vehicle dynamics module's in 44 of 44 snapshots on 11 days.
- `1672:EDF0` all 17 bytes: a list of `3019`, `301A`, `301B`, `301C` and `301D`, each followed by its value; bytes 2-3 are the steering wheel angle from `3019`
  - The five DID numbers sit at fixed places in every reply shown
  - Bytes 2-3 equal the steering wheel angle in 53 of 60 snapshots, and the largest error of the fit is about 1 count
  - In 3 logs with 278 pairs, r in each log is 0.997 or more with a slope of 1.001, and falls to 0.18 when shifted 60 s

#### 1675 Second brake unit (?)
- `1675:D111`: 12 V supply, another reading
  - r 0.998 with one of the others over 41 snapshots on 12 days.

#### 1676 Power steering, second channel (?)
- `1676:DD02`: 12 V supply at the module, 0.25 V steps
  - 0.03 to 0.29 V below the confirmed supply reading of module `1656` in 28 of 29 snapshots on 11 days, 1.46 V below in the other.

#### 1691 Second address of the vehicle dynamics module (?)
- `1691:2059`, `1691:4A31`, `1691:4A33`, `1691:4A34`, `1691:E37A`, `1691:E38F`, `1691:E39F`, `1691:E3E9`, `1691:E4A1`, `1691:E4AF`, `1691:EE22`: readings of the vehicle dynamics module, read at its second address
  - Heat pump pressure and temperatures, drive loop temperature, battery level in two forms, discharge limit, 12 V load, rear motor speed and uptime.
  - r 0.9967 or better with the first address over 18 snapshots on 7 days; the motor speed r 1.0000 with the speed over 661 log passes.
- `1691:D281` bytes 0-3 and 4-7: heat pump pressure, low side and high side, at the second address
  - r 0.9967 and 0.9992 with the first address over 18 snapshots on 7 days.
- `1691:E36E`: vehicle speed
  - r 1.0000 with the vehicle dynamics module's Confirmed speed over 656 log passes on 5 days, 0 to 122 km/h.
- `1691:E4A3`: high-voltage power from the charger, at the second address
  - 4.0 to 6.6 kW while charging and -0.8 to 0 kW otherwise; one rise and one fall read against the wallbox.

#### 1701 Brake system (BSCM)
- `1701:207F`: car on
  - Right in 14 of 14 snapshots with the car on and 36 of 36 others.
- `1701:2B1A`: parking brake position, the brake system's copy
  - Applied for 126 s only while the vehicle dynamics module's confirmed reading said applied, applying for 2 s only while it said applying.
  - Released for 1,036 s with it at released, and for 4 s with it at applied, at a change.
  - Four changes together in two logs; 0.2 expected by chance.
  - A fourth value was read once, for 41 s on 2026-11-20; its meaning is not known.
- `1701:2B39`: odometer, 0 with the parking brake applied
  - Equal to the car's odometer in 9 of 9 snapshots with the brake released; 0 with it applied.
  - Two rises of 1 km on 2027-01-01, 1,005 m apart by the wheel speed.
- `1701:D111`: 12 V supply at the module, second reading, 0.01 V steps
  - Within 0.10 V of the module's confirmed supply reading in 53 snapshots on 13 days, 12.2 to 15.3 V, r 1.000.
- `1701:D904` bits `0x20` and `0x40`: car on, and moving
  - Moving set at 2.9 to 6.4 km/h four times and cleared at 0.8 to 1.9 km/h three times.
  - Car on set in every snapshot in that power mode and in no other.
  - Rest of the reply: bit `0x08` was always set.
- `1701:D90F`, `1701:D911`: parking brake applied or released
  - Agree with the brake system's parking brake position in 62 of 62 snapshots on 14 days, 11 changes.
- `1701:D916` byte 0: brake applied
  - Set with brake pressure and clear without in 60 of 62 snapshots.
  - Rest of the reply: bytes 1-2 are a coarse brake pressure, Provisional.
- `1701:D916` bytes 1-2: brake pressure, coarse
  - Follows a finer pressure reading, r 0.997 over 62 snapshots, about 210 of its counts to one; 500 with the brake off.
  - Rest of the reply: byte 0 is the brake applied flag, Provisional.
- `1701:D941`, `D942`, `D943`, `D944`: four wheel speeds
  - 614 to 620 readings each, 0 to 69 km/h: r 0.9990 to 0.9997 and slope 0.997 to 1.001 against the mean of the four confirmed wheel speeds.
  - Which wheel each one is, is not settled: 121 readings in turns did not separate them.
- `1701:D948`: brake pressure or brake request? (raw, 10000 at rest)
  - Lowest and most common value is 10000; highest seen is 19100
  - Rises and falls with brake pressure pair 1, word a: r 0.931 over 6557 passes on 13 days, the same way in 35 of 35 logs
  - The match goes away when one side is shifted by 60 s (r -0.05)
  - In 49 snapshots it also follows the brake pressure read on another module (r 0.954)
- `1701:D949`: brake pressure, second reading of one channel
  - r 0.9998 with the Confirmed channel over 62 snapshots and 0.9990 over 17 log passes. 10,000 with the brakes off.
- `1701:DD05`: outside temperature, 0.1 C a count
  - Within 1 C of the vehicle dynamics module's in 58 of 58 snapshots on 13 days.
- `1701:FD31` bytes 0-2: newest of five stored times
  - The count of the module's own clock divided by 600, never later than that clock in 62 snapshots.
  - That clock counted tenths of a second until the update to 4.3.0 on 2026-11-22 and counts whole seconds since, in all 20 snapshots, so one step was a minute and is now 10 minutes.
  - Each new moment moves the older ones down by two codes: the five pairs are `FD31` to `FD3A`.
  - 66 different moments. A new one lies between the snapshots on either side of three P stops; none came with the marked R and N, a switch-off or three pull-aways, and one does not fit P.
  - Rest of the reply: bytes 3-6 were always `00 00 03 04`, not decoded.

#### 1A01 Central electronics (CEM)
- `1A01:40EF` byte 1: how the car was last locked
  - 07 at every marked lock from the app, 05 at both marked times the car locked itself again after a remote unlock and within a minute of two other remote unlocks, 03 at one press of the inside button.
  - 04 in 51 records and 09 in 70: locks at the car, not told apart.
  - Rest of the reply: bytes 15-18 are the time and bytes 24-26 the odometer at the last locking (Confirmed). The other bytes are not decoded.
- `1A01:40F0` bytes 15-18 and 24-26: time and odometer of the newest of ten records
  - The time was never later than the car clock in 122 snapshots.
  - The odometer equals the car's in 119 of 122 snapshots and is 3 to 7 km behind in three.
  - Probably a log of unlockings: 7 of 10 unlockings seen in the watches have a record within 5 s (1 of 10 lockings do). Its 163 records take turns with the 159 of the log of lockings, in 279 runs of one kind.
  - Rest of the reply: the nine older records; the other bytes of each are not decoded.
- `1A01:41A1`, `1A01:45A1`: car on
  - One value with the car on and another otherwise in 122 of 122 snapshots on 16 days.
- `1A01:4262` bytes 5-8: time of the newest event in a five-event log (car clock)
  - 50 bytes split into five equal records of 10 bytes, with a time at the same place in each
  - On 2026-11-14 it changed between the 13:31 and 13:33 snapshots; the new time works out at about 13:32
  - It changed again between the 14:09 and 14:16 snapshots; the new time works out at about 14:15
  - Rose 43 times and never fell in 122 snapshots
  - 23 of 24 entries of one kind come with a lock: within 4 s of it, or about 30 or 53 s after it
  - Rest of the reply: bytes 0-1 look like the kind of event, meaning not known; the same layout repeats every 10 bytes for four older events; the other bytes are not decoded
- `1A01:DD05`: outside temperature, 0.2 C steps
  - Within 1 C of the vehicle dynamics module's in 43 of 43 snapshots on 11 days, r 0.998.
- `1A01:EDC0` byte 51: a copy of the 12 V supply in `DD02`
  - equal in 114 of 122 snapshots, over 9 different values
  - other DID codes stand in front of their values in the same reply
  - Rest of the reply: a list of other DIDs with their values: the codes `41CE`, `40D7`, `40CD` and `417D` can be seen in it; the values are not decoded
- `1A01:EDC2`: a list of other DIDs with their values, including `4094`, `40CE`, `40D0`, `40CF`, `417E`, `40D4`, `42E3` and `42E4`
  - bytes 16-17, 20-21, 58-59 and 62-63 equal the listed DIDs `40CE`, `40D0`, `42E3` and `42E4` in 122 of 122 snapshots
  - those four had 28, 18, 19 and 40 different values
- `1A01:EDC3`: a list of other DIDs with their values, including `417C`, `4028` and `4026`, with a copy of the clock in `DD00` in bytes 7-10
  - bytes 7-10 within 20 counts (2 s) of the clock in 122 of 122 snapshots
  - bytes 13-14 and 24-25 equal the listed DIDs `417C` and `4026` in 122 of 122 snapshots
  - bytes 20-21 equal the listed DID `4028` in 113 of 122 snapshots, over 26 different values

#### 1A11 Climate (CCM)
- `1A11:D924` bytes 0-3: recirculation (front air) flap movement count
  - 30 of 32 changes came with a change of the recirculation flap position, 4.2 expected by chance, in 6 logs
  - Rose 80 times, never fell, from 7647 to 9235
  - Same 8-byte layout as the counters of the other flaps
  - Rest of the reply: bytes 4-5 did not change and bytes 6-7 took two values, not decoded
- `1A11:D926` bytes 0-3: front-left (passenger) temperature flap movement count
  - 285 of 294 changes came with a change of the front-left temperature flap position, 110 expected by chance, in 7 logs
  - Rose 377 times, never fell, from 77348 to 99958
  - Same 8-byte layout as the counters of the other flaps
  - Rest of the reply: bytes 4-5 and 6-7 took two values each, not decoded
- `1A11:D928` bytes 0-3: front-right (driver) temperature flap movement count
  - 161 of 166 changes came with a change of the front-right temperature flap position, 49 expected by chance, in 7 logs
  - Rose 233 times, never fell, from 75609 to 94731
  - Same 8-byte layout as the counters of the other flaps
  - Rest of the reply: bytes 4-5 and 6-7 took two values each, not decoded
- `1A11:D92A` bytes 0-3: driver-side front air distribution flap movement count
  - 40 of 40 changes came with a change of the driver-side front air distribution flap position, 4.8 expected by chance, in 5 logs
  - Rose 91 times, never fell, from 6146 to 8144
  - The passenger-side distribution flap also changed with it, but matched less well
  - Rest of the reply: bytes 4-5 and 6-7 took two values each, not decoded
- `1A11:D92C` bytes 0-3: rear temperature flap movement count
  - 172 of 174 changes came with a change of the rear temperature flap position, 51 expected by chance, in 6 logs
  - Rose 253 times, never fell, from 59657 to 75974
  - Same 8-byte layout as the counters of the other flaps
  - Rest of the reply: bytes 4-5 took two values and bytes 6-7 did not change, not decoded
- `1A11:FDE1` bytes 52, 64 and 70: coarse second readings of three face vent positions
  - Driver left up/down, driver right up/down and passenger left left/right: r -0.93, -0.99 and -1.00 with the Confirmed positions over 81 snapshots.
  - 50 changes between snapshots, all the opposite way.
  - Rest of the reply: not decoded.

#### 1A12 Driver door (DDM)
- `1A12:4096` byte 0: output level set by the supply
  - 345 divided by the supply voltage in all 64 snapshots, from 23 at 15.1 V to 28 or 29 near 12.1 V.
  - Rest of the reply: bytes 1-2 were 1000 in all of them.
- `1A12:A4A3`: mirror fold position
  - 1927 to 1941 unfolded and 3182 to 3225 folded, in 53 snapshots.
- `1A12:D90D` byte 1: door handle, second reading
  - Equal to the first in 64 snapshots on 16 days.
  - Rest of the reply: byte 0 was 0 in all of them.
- `1A12:D938` bytes 3-4: driver window: end position of the newest logged run
  - All 7 changes came with a change of the front window status, in 2 logs on 2026-11-10 and 2026-11-14 (0.4 expected)
  - One stored run goes from 1000 to 5873, and the next newer one from 5891 back to 1000
  - Short openings end at 1277 to 1285, and the next newer run starts at 1303 to 1311 and ends at 1000
  - The newest entries first seen on 2026-12-18 and 2026-12-28 are 10.2 days apart by their stored clock, counted in 0.1 s
  - Rest of the reply: Bytes 1-2 are the start position and bytes 6-9 the clock of the same run, in 0.1 s. Bytes 0 and 5 are not decoded. Older runs follow in the same 10-byte layout. The whole list is zero in some reads
- `1A12:D955`: 12 V supply, fine reading
  - r 0.9998 with the module's supply reading over 64 snapshots and 0.9997 over 366 log passes.
- `1A12:DD05`: outside temperature, whole degrees
  - Within 1 C of the vehicle dynamics module's in 25 of 25 snapshots on 10 days.
- `1A12:FE13` bytes 4-9: 12 V supply at the module, further readings
  - r 0.9995 or better with the module's own supply reading over 64 snapshots on 16 days, 12.2 to 15.2 V. About 0.005 V a count.
  - Rest of `1A12:FE13`: bytes 0-3 have always been 0.

#### 1A12, 1A13, 1A21, 1A22 Doors, window records and a finer output level (DDM, PDM, RLDM, RRDM)
- `1A12:D938`, `1A13:D938`, `1A21:D938`, `1A22:D938` bytes 6-9: time of the newest stored window record
  - Never later than the car clock in the 117 snapshots with a record, and never fell.
  - Rest of `1A12:D938`: bytes 3-4 are where that run of the window ended, Provisional; the older records have the same layout.
  - Rest of `1A13:D938`, `1A21:D938` and `1A22:D938`: not decoded; the older records have the same layout.
- `1A12:FE16`, `1A13:FE16`, `1A21:FE16`, `1A22:FE16`: output level set by the supply, finer second reading
  - 0.55 % at most from the first in 241 snapshots, r 0.987 to 0.992 on each door.

#### 1A13 Passenger door (PDM)
- `1A13:4096` byte 0: output level set by the supply
  - 345 divided by the supply voltage in all 57 snapshots, from 23 at 15.1 V to 28 or 29 near 12.1 V.
  - Rest of the reply: bytes 1-2 were 1000 in all of them.
- `1A13:A4A3`: mirror fold position
  - 2485 to 2525 unfolded and 3213 to 3242 folded, in 47 snapshots.
- `1A13:D90D` byte 1: door handle, second reading
  - Equal to the first in 57 snapshots on 16 days.
  - Rest of the reply: byte 0 was 0 in all of them.
- `1A13:DD05`: outside temperature, whole degrees
  - Within 1 C of the vehicle dynamics module's in 25 of 25 snapshots on 10 days.
- `1A13:FE13` bytes 0-1 and 8-9: 12 V supply at the module, further readings
  - r 0.9995 or better with the module's own supply reading over 57 snapshots on 16 days, 12.1 to 15.1 V. About 0.005 V a count.
  - Rest of `1A13:FE13`: bytes 2-7 have always been 0.

#### 1A15 Tailgate (POT)
- `1A15:2000`: a list of `DD00` (clock), `DD01` (odometer), `DD02` (12 V supply), `DD0A` (power mode) and `DD0C`, each followed by its value
  - clock part within 20 counts (2 s) in 46 of 46 snapshots
  - 12 V supply part equal in 46 of 46 snapshots, 3 different values
  - power mode part equal in 46 of 46 snapshots, 3 different values
- `1A15:D005`: five copies of the clock in `DD00`
  - all five within 20 counts (2 s) of the clock in 59 of 59 snapshots
  - 59 different values, never falling
- `1A15:D902` byte 0: tailgate shut or open
  - 02 shut and 03 open at one marked opening and one marked shutting, and at one more unmarked shutting. 04 for one read as it began to open, 01 for two as it finished shutting.
  - 02 in 65 of 65 snapshots, all with the tailgate shut.
  - Rest of the reply: byte 1 is not decoded. It was 54 shut and 04 open, with other values in between.
- `1A15:D905` bytes 0-1: tailgate position counter
  - 32,768 shut, about 28,770 open. r 0.9996 in size with the Confirmed position over 26 pairs.
  - Rest of the reply: bytes 2-3 are a second counter, never more than 14 away, bytes 4-7 the speed and bytes 8-9 the direction (Provisional). Byte 10 was always 0.
- `1A15:D905` bytes 4-5: tailgate speed, without a sign
  - r 0.98 with the rate of the position counter over 18 steps. 0 at rest.
  - Rest of the reply: bytes 6-7 were equal to it in all 28 changes. The others are the position counters and the direction (Provisional).
- `1A15:D905` byte 8: tailgate direction
  - 01 opening, 02 shutting, 03 at rest, at one marked opening and shutting and one unmarked of each.
  - Rest of the reply: byte 9 was always equal to it. The others are the position counters and the speed (Provisional).

#### 1A21 Left rear door (RLDM)
- `1A21:409D` byte 0: output level set by the supply
  - 345 divided by the supply voltage in all 60 snapshots, from 23 at 15.1 V to 28 or 29 near 12.1 V.
  - Rest of the reply: bytes 1-2 were 1000 in all of them.
- `1A21:DD05`: outside temperature, whole degrees
  - Within 1 C of the vehicle dynamics module's in 25 of 25 snapshots on 10 days.
- `1A21:DD0B` byte 0 bit `04`: set while the car is on
  - Three switch-ons and three switch-offs against the app, no mismatch.
  - Set in one snapshot with the car not on, on 2026-12-18.
  - Rest of the reply: not decoded.
- `1A21:FE13`: 12 V supply at the module, further readings
  - r 0.9995 or better with the module's own supply reading over 60 snapshots on 16 days, 12.1 to 15.1 V. About 0.005 V a count.

#### 1A22 Right rear door (RRDM)
- `1A22:409D` byte 0: output level set by the supply
  - 345 divided by the supply voltage in all 60 snapshots, from 23 at 15.1 V to 28 or 29 near 12.1 V.
  - Rest of the reply: bytes 1-2 were 1000 in all of them.
- `1A22:DD05`: outside temperature, whole degrees
  - Within 1 C of the vehicle dynamics module's in 25 of 25 snapshots on 10 days.
- `1A22:FE13`: 12 V supply at the module, further readings
  - r 0.9995 or better with the module's own supply reading over 60 snapshots on 16 days, 12.1 to 15.2 V. About 0.005 V a count.

#### 1A27 Driver seat (SMD)
- `1A27:F1F0` bytes 2-13 and 18-21: 12 V supply, further readings
  - r 0.999 with the module's other supply reading over 61 snapshots on 19 days, 12.1 to 15.2 V.
  - Rest of `1A27:F1F0`: bytes 0-1 and 14-15 are a coarser copy; bytes 16-17 not decoded.

#### 1A28 Passenger seat (SMP)
- `1A28:F1F0` bytes 2-13 and 18-21: 12 V supply, further readings
  - r 0.999 with the module's other supply reading over 66 snapshots on 19 days, 12.1 to 15.2 V.
  - Rest of `1A28:F1F0`: bytes 0-1 and 14-15 are a coarser copy; bytes 16-17 not decoded.

#### 1A29 Rear seat (SMB)
- `1A29:F1F0` bytes 0-3 and 6-9: 12 V supply, further readings
  - r 0.999 with the module's other supply reading over 74 snapshots on 18 days, 12.1 to 15.2 V.
  - Rest of `1A29:F1F0`: not decoded.

#### 1BB3 Left headlamp (HCML)
- `1BB3:435F`, `1BB3:4362` byte 0: level of the daytime running and position light
  - 15 after dark, 100 in four logs in daylight on 2026-12-28 and 2026-12-30.
  - 0 with the car locked in 17 snapshots, and while that side indicates.
  - Rest of `435F` and `4362`: bytes 1-6 hold the set current and two measured numbers, byte 10 is probably a temperature; not graded.
- `1BB3:43A8` bytes 7-10: seconds the dipped beam has been lit, in total
  - 543 s counted in 557 s lit on the drive of 2026-11-11. 134.4 h by 2026-12-28.
  - No fall in 34 steps between snapshots, and never more than the time passed.
  - Rest of the reply: bytes 0-43 are eight channels, each a set current and a running time; three of them are listed here (Provisional). Bytes 44-99 are not decoded.
- `1BB3:43A8` bytes 18-21: seconds the main beam has been lit, in total
  - 159 s counted in 160 s lit on the drive of 2026-11-11. 18.1 h by 2026-12-28.
  - No fall in 34 steps between snapshots, and never more than the time passed.
  - Rest of the reply: bytes 0-43 are eight channels, each a set current and a running time; three of them are listed here (Provisional). Bytes 44-99 are not decoded.
- `1BB3:43A8` bytes 29-32: seconds the daytime running and position light has been lit, in total
  - 859 s counted in 869 s lit on the drive of 2026-11-11. 423.7 h by 2026-12-28.
  - No fall in 34 steps between snapshots, and never more than the time passed.
  - Rest of the reply: bytes 0-43 are eight channels, each a set current and a running time; three of them are listed here (Provisional). Bytes 44-99 are not decoded.

#### 1BB4 Right headlamp (HCMR)
- `1BB4:435F`, `1BB4:4362` byte 0: level of the daytime running and position light
  - 15 after dark on 2026-11-10 and 2026-11-11. Not read by day.
  - 0 with the car locked in 17 snapshots, and while that side indicates.
  - Rest of `435F` and `4362`: bytes 1-6 hold the set current and two measured numbers, byte 10 is probably a temperature; not graded.
- `1BB4:43A8` bytes 7-10: seconds the dipped beam has been lit, in total
  - 539 s counted in 539 s lit on the drive of 2026-11-11. 133.9 h by 2026-12-28.
  - No fall in 34 steps between snapshots, and never more than the time passed.
  - Rest of the reply: bytes 0-43 are eight channels, each a set current and a running time; three of them are listed here (Provisional). Bytes 44-99 are not decoded.
- `1BB4:43A8` bytes 18-21: seconds the main beam has been lit, in total
  - 159 s counted in 159 s lit on the drive of 2026-11-11. 18.0 h by 2026-12-28.
  - No fall in 34 steps between snapshots, and never more than the time passed.
  - Rest of the reply: bytes 0-43 are eight channels, each a set current and a running time; three of them are listed here (Provisional). Bytes 44-99 are not decoded.
- `1BB4:43A8` bytes 29-32: seconds the daytime running and position light has been lit, in total
  - 820 s counted in 850 s lit on the drive of 2026-11-11. 422.6 h by 2026-12-28.
  - No fall in 34 steps between snapshots, and never more than the time passed.
  - Rest of the reply: bytes 0-43 are eight channels, each a set current and a running time; three of them are listed here (Provisional). Bytes 44-99 are not decoded.

#### 1C01 Airbags (SRS)
- `1C01:D114`: outside temperature, 0.5 C steps
  - Within 1 C of the vehicle dynamics module's in 29 snapshots on 11 days, 2 to 10 C.
- `1C01:EE0B`: seconds the module has been awake, in total
  - 7,021 counts in 7,021 s in a watch log.
  - No fall in 45 snapshots, and less gained than the time passed over every gap longer than 2 h.

**Stronger, still Provisional**

#### 1301 Mobileye SuperVision ECU (ADCU3)
- `1301:EE04`: time since the unit started
  - 1 h 57 min on 2026-11-11 before the drop-out caused by the blocked read `EE13`. The four readings after it (17 to 30 min) all count from the drop-out, within the accuracy of the snapshot times: the unit restarted, it did not only lose its connection.

#### 1344 Front radar (FLR4)
- `1344:FD05`: vehicle speed, front radar copy
  - 1,947 more pairs above 5 km/h with the confirmed vehicle speed: slope 0.9999.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:413A`: motor loop level, 700 with the battery loop joined to the motor loop
  - One more join on a drive, 61 s long, with the heat pump off: battery loop 7 to 17 °C, drive unit loop 18 to 12 °C.
- `1601:988A`: probably a coolant pump speed (tenths of a percent)
  - Fell from 710 to 310 within 1.3 s of climate going off on a drive, one marked change.
  - Rose to 550 while the two loops were joined, and went back to 310 after.
- `1601:988D`: motor and battery cooling loops, 100 separate and 0 joined
  - 100 to 0 and back to 100 with that join, within 2 s of the motor loop level each time.

#### 1614 Suspension (SUM)
- `1614:D902`: body movement at each corner
  - Front minus rear follows the acceleration at r 0.935, left minus right the yaw rate at 0.931: 2,061 readings while moving on two drives, 0.12 at most when shifted.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE12`: not a voltage, probably the resistance that codes the plug
  - 6,143 one-minute readings while AC charging: the inlet voltage ran from about 224 to 244 V, this kept a mean of 231.8 to 232.9 in every 2 V band (r -0.19).
  - About 232 with a 32 A cable and 1530 on a DC plug; the standard resistances are 220 and 1500 ohm.
  - No cable of another rating has been read.

**Tyre pressure sensors, by radio**

- Radio message byte 6: moving or stopped (Provisional)
  - One value at 174 sends with a recorded speed of 16 to 126 km/h, the other at 29 sends at 0 to 38 km/h.
- Radio message byte 8: sending phase, and a number from 0 to 7 (Provisional)
  - A send every 16 to 17 seconds for the first 10 minutes or so of driving, then about every 60 seconds, and once an hour when parked. The byte has its own values for each.
  - The number is the same in every copy of a send and has no link to the next. It also changes while parked, so it is not the wheel's angle.
  - From 394 sends, nearly all from two of the four sensors. The table is in the findings.

**Reading the car**

#### 1001 Gateway (VGM)
- Two modules can be read at the same time
  - 100 pairs of single reads to the two front seats: every answer was the one the same read gave alone.
  - Both answers came in 30.9 ms against 64.5 ms one after the other when both were refused, and 54.6 against 98.9 ms when both answered (medians of 25).
  - Two full scans of both seats at once: 36 minutes each time, against 71 minutes one after the other. The same 80 readings answered on each seat.
  - The driver's seat left 10 refused codes unanswered in the first run and 4 others in the second. The 10, read again alone, were refused as before. The passenger's seat missed none.
  - Fault code lists of both seats the same before and after.
  - Tried on these two modules only.
- Extended diagnostic session, 37 modules read across 0000-FFFF, parked
  - 11 codes on five modules answer only there, listed below. Asked again in the default session, all 11 were refused as before.
  - 155 more codes on 12 modules change from "out of range" to "security access denied": they exist, but the module wants security access before it will answer.
  - On the gateway, five codes that answer in the default session are refused there: `1001:D08B`, `1001:D08C`, `1001:D08F`, `1001:D091`, `1001:D092`.

#### 1011 Telematics (TEM)
- `1011:D922`, `1011:D925`: answer only in the extended diagnostic session
  - 1 byte reading 00, and 2 bytes reading 80 c0, in one read each.

#### 1023 Key system control module (BNCM)
- `1023:EF01`, `1023:FDB0`: answer only in the extended diagnostic session
  - 1 byte reading 80, and 24 bytes that end in text shaped like a version, in one read each.

#### 1201 Infotainment (IHU)
- `1201:FD05`, `1201:FD80`, `1201:FD81`, `1201:FD82`: answer only in the extended diagnostic session
  - 20, 16, 24 and 24 bytes of text, in one read each. The first is shaped like a version; the other three are treated as private.
  - Two codes that answer in the default session are refused there: `1201:FEF9` and `1201:FEFC`.

#### 1650 Charger and charge inlet (CDD)
- Extra readings in the extended diagnostic session: none.
  - All of 0000-FFFF read there: the same 102 codes answer as in the default session.
  - It reports the change of session late, both ways. Fault code list the same before and after.

#### 1675 Second brake unit (?)
- Extended diagnostic session: the module left it by itself after about 5 seconds and stored two faults
  - Fault codes `505553` and `F00104` went to failed and confirmed; neither had failed in any earlier read.
  - After a sleep both were still confirmed and neither was failing.
  - No other module of 40 had a new failed or confirmed code.

#### 1691 Second address of the vehicle dynamics module (?)
- Extended diagnostic session: stopped after 100 of 65,535 codes
  - While it was in that session, the vehicle dynamics module (`1601`, the same unit) did not answer one read. Both answered normally afterwards.

#### 1A01 Central electronics (CEM)
- `1A01:428C`, `1A01:42E9`: answer only in the extended diagnostic session
  - 4 bytes reading 00 00 46 50, and 1 byte reading 00, in one read each.

#### 1A11 Climate (CCM)
- `1A11:D94F`: answers only in the extended diagnostic session
  - 1 byte reading 00, in one read. The driver door answers the same code in the default session.

#### 1C01 Airbags (SRS)
- Passenger airbag sign on the overhead console: lights when the diagnostic laptop connects to a parked car that is not switched on
  - Three connections and three disconnections on 2027-01-01, airbag switch at ON, power mode `02` throughout. The sign was dark before each connection.
  - After connecting it showed OFF within 3 to 7 s, then ON within 7 to 9 s. After disconnecting it was dark within 4 to 5 s. The same all three times.
  - OFF has not been seen with the car switched on. What the airbag itself does while the sign shows OFF is not known.

**Corrections**

#### 1023 Key system control module (BNCM)
- `1023:D960` byte 1 (high half): car locked, key system copy
  - Only the first half of the byte is the lock state. The second half belongs to a speed, so the byte also reads `b1` to `b4` on a drive with the car locked.
  - Rest of the reply: the low half of byte 1 to byte 3 is the vehicle speed (Provisional); byte 0 not decoded.

#### 1301 Mobileye SuperVision ECU (ADCU3)
- `1301:D018` bytes 8-11: not a voltage but the current the unit draws
  - Rest of the reply: bytes 0-3 the 12 V supply (Confirmed), bytes 12-179 42 voltages (Provisional); bytes 4-7 follow the 12 V supply too.
- `1301:D910`: the ending `GAS52_231231_v25h` is missing in 3 of 52 reads, not in one
- `1301:D921` to `1301:D927`: the seven camera entries fit the seven long-range cameras Mobileye lists for SuperVision, in its order
  - The four surround cameras are listed on the surround-view module.

#### 1633 Gear stalk (EGSM)
- The wiper button is on the lighting stalk, not the gear stalk as the notes implied.
  - Single wipe and washer presses changed nothing on the gear stalk module. The wiper setting and washer request are on the central electronic module.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE50`: count of AC charge starts and ends
  - Over all watches to 2026-12-30 it rose at 16 of 24 charge ends (14 of 18 before). It did not at eight: six with the cable left in, two with the cable taken out.

#### 1A01 Central electronics (CEM)
- `1A01:4123` is not the odometer when last parked
  - It answers with bytes left over from other replies: in 65 values from watches the first two bytes were the reply just before it in 60, and the rest was the last long reply in 54.
- `1A01:440B` is not a copy of the minutes in power mode 0d
  - All of it is left over from earlier replies: 9,638 of 9,638 bytes in 122 snapshots and 2,185 of 2,185 bytes with an earlier reply to compare in 32 watch values. The same comparison fails on all 130 values of the odometer lead in that module.

**Leads**

#### 1001 Gateway (VGM)
- `1001:D901` bytes 0-35 and 60-95, `1001:D904` bytes 0-35: the ID of the software update assigned to the car, as on the telematics module
  - The same ID as the telematics module's latest package in every snapshot of both, before and after the update of 2026-11-22.
  - The first holds it twice, each time with a date and time. Values are not published.
  - Rest of `D901`: the dates and times, the other bytes not decoded. Rest of `D904`: not decoded.

#### 1011 Telematics (TEM)
- `1011:D94C` bytes 4-7: might follow the mobile cell or band in use
  - Three fixed values in 41 snapshots, all three seen with the car parked in one place.
  - Rest of the reply: not decoded; the same in every read.
- `1011:C02B`, `1011:D9C1`: might be values that pair the module with two others
  - 32 bytes each, never changed in any snapshot, the software update included.
  - The first is also held by the key system module and the second by the central electronics, and those two modules share a third one. Values are not published.
- `1011:D07E`: the time of something that happens about once an hour when parked
  - 6 to 18 s old in three snapshots on drives, up to 75 minutes old parked.
  - Three pairs of parked times 60.3, 60.6 and 60.7 minutes apart.
- `1011:D0B5`: might be a version number
  - `023400` before the software update of 2026-11-22, `023409` since; 26 other modules have one in the same form.
- `1011:D235`: a log that looks like the module's network connection waking and resting
  - Ten entries of a state and the car's clock; 279 different entries read.
  - State 4 lasted 1.0 s in 49 of 73 cases, state 5 lasted 2.0 s in 53 of 80, then 6 until the next 4.
  - 21 of 65 entries are also in a log of the gateway and 18 of 42 in one of the Mobileye unit, to 0.1 s.
- `1011:D9AE`-`D9B7`: the update log, ten entries with date and time
  - For 4.3.0: assigned 2026-11-18, download started 2026-11-18 and 2026-11-19, completed 2026-11-20.
  - Empty since the install on 2026-11-22, except for a broken first entry.
- `1011:D99F`: might be the mobile signal level
  - 2 or 3 in 38 snapshots parked in one place; 4, 4 and 3 in three snapshots on drives.
  - 3 to 2 and back four times in two hours parked on 2026-12-25, about 20 s each time.
  - Missing: a phone's signal level read beside it on a drive through strong and weak coverage.
- `1011:FD4A` bytes 76-79: might be the size of the update package
  - 3,897,520,130 for 4.2.11 and 4,092,714,502 for 4.3.0: about 3.9 and 4.1 GB.
  - Rest of the reply: assignment and time, package name; the other bytes are not decoded.
- `1011:FD4D`-`FD4F`: the last three failed steps of an update
  - 2026-11-19: signature check failed for one file, the software part the Mobileye unit has reported since the install.
  - 2026-11-20 to 2026-11-22: seven timeouts after the download, the last during the install.

#### 1023 Key system control module (BNCM)
- `1023:D953`: perhaps a log of accepted key cards
  - Ten time-stamped entries. A new one at each of three card unlocks; none at card, app or walk-away locks or at failed card reads.
  - It also has entries at times with no card use on record, some just before a drive.
- `1023:D962` bytes 0-1: 0000 to 0101 at the first card unlock of 2026-12-07 and of 2026-12-27, in no other reading

#### 1201 Infotainment (IHU)
- `1201:D91C`, `1201:D91D`, `1201:D91E`, `1201:D91F`: perhaps the odometer at the start of the last finished drive
  - Equal to the odometer at the stop before the last one in 12 of 14 cases at different distances; on two drives still under way they kept the start of the drive before.
  - In the other two they held the odometer of the last stop, with the car switched on again there.
- `1201:D909`: 01 in the same 77 snapshots, 02 on the drive of 2026-12-31.

#### 1301 Mobileye SuperVision ECU (ADCU3)
- `1301:D05B`: ten states of three bits each
  - All ten in one state (2) in 28 of 30 reads with the car not driving. On one drive six, then nine, then all ten were at 6 and the rest at 0, over 11 minutes. Perhaps camera calibration; not tested.
- `1301:D92B` bytes 16-23: part of the time with the car on, 0 to 47 % of it
  - Not the time moving, nor the time over one speed. Driver assistance was not recorded beside it.

#### 1314 Dash camera recorder (DVR 12V)
- `1314:D960`: a log of ten times on the car's clock
  - 420 times read in 42 snapshots, none later than the clock.
  - 33 of the 86 times that could be compared are within 5 s of a record in the central electronics' log that is probably one of unlockings; less than one by chance. The other 53 are not explained.

#### 1316, 1317 Perhaps cabin occupant detection (?)
- What the pair is: perhaps in-cabin radars that detect people left in the car
  - A used part with the same part numbers has the housing of a unit whose maker sells it as an in-cabin radar.
  - One of the two changes state for about 30 s after the car locks.

#### 1344 Front radar (FLR4)
- Missed answers to single reads
  - 1,450 in 109 of 116 logs; the next module has 129. Its watched readings were never all without an answer at once.
  - After 12 requests of two DIDs it answered nothing for at least 2 min 53 s, and was answering again 11 minutes after the test.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E322`: about -2.9 times the motor's upper torque limit
  - -990 where that limit reads 342, -739 at 255, -607 at 210, -559 at 193; 305 same-pass rows in 56 logs.
  - The reading two before it mirrors it: r -1.000 over 424 rows.
- `1601:E46B`, `1601:E46C`: perhaps one force and the same as a torque at the wheel
  - The second is 0.371 of the first, both counted from their middle value: 140 same-pass rows, r 0.9996. The drive force and torque readings give the same wheel radius, 0.371 m.
- `1601:E47E`, `1601:E484`, `1601:E486`: change with the regeneration force
  - 265 of 307, 91 of 92 and 91 of 92 of their changes come with one of its changes, on five days; 50, 16 and 16 expected by chance.
  - Their size follows no catalogued reading closely, r 0.90 at best.
- `1601:E324`, `1601:E325`: perhaps the drive torque as the motors see it
  - 0 standing; -329 to 708 and -321 to 689 on drives; within a few counts of each other, r 0.997 over 387 rows.
  - Sign the same as the pack current's in 260 of 276 and 264 of 278 rows over 20 A either way.
- `1601:E454`, `1601:E474`, `1601:E3F5`, `1601:E3F6`: perhaps one torque at the motor and at the wheels
  - r 0.986, 0.970 and 0.959 between the first and the others over about 1,160 log passes; the last is about 11.3 times smaller.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:EEB6`: falls as the rear motor speeds up
  - About 716 at 3,000 rpm, 628 at 7,000 and 561 at 10,000: r -0.97 over 338 readings on four days. 750 standing; it also falls with the drive current.

#### 1675 Second brake unit (?)
- `1675:D952`: a list of numbered entries, each with a state
  - Two entries at state 3 in all seven snapshots in which the four wheel speeds read not available, all on 2026-11-14.
  - No entry at state 3 in the other 34 snapshots.

#### 1A15 Tailgate (POT)
- `1A15:D907` bytes 2-3 and `1A15:D908`: perhaps the lock motor
  - Large values only as the tailgate leaves the lock and as it reaches it again, at one marked opening and shutting.
  - The earlier note that the second one takes only four values held for a tailgate at rest.

#### 1A27, 1A28, 1A29 Seats (SMD, SMP, SMB)
- `1A27:F1F5`, `1A28:F1F5`, `1A29:F1F5`: a log of the last five events
  - Each entry holds a running number, a type, a value, a count, the clock and the odometer.
  - 69 entries on the driver seat from 2026-11-09 to 2026-12-31, one on the passenger seat since 2026-11-10, none on the rear seat since 2025-08-25.
  - 13 driver seat entries fell inside 12 logs; no reading in them changed within 6 s of an entry time after time.
- `1A27:FD02`, `1A28:FD02`, `1A29:FD02`: switches between the supply level and about 0 all the time
  - High in 26 of 60, 36 of 65 and 35 of 73 snapshots, with the seat heater on or off.

#### 1B61 Perhaps the 12 V battery sensor (?)
- What the module is: perhaps the sensor on the 12 V battery's negative cable
  - Its delivery part number is sold as that cable from a Volvo EX30.
  - One of its 16 readings changed in 39 snapshots, between three states. None holds a voltage or a current.

**Not found**

#### 1012 Driver monitoring (DMM)
- Codes gained or lost with the 4.3.0 software: none.
  - All 65,536 read on 2027-01-01, parked: 53 answer, the same 53 as before the update.
  - Parked, it answers only 7 to 9 s after requests to it begin (six times).

#### 1015, 1202, 1251, 1316, 1317, 1601, 1614, 1615, 1631, 1633, 1635, 1637, 1656, 1672, 1A13, 1A15, 1A21, 1A22, 1B61, 1BB4, 1C01 Twenty-one modules (WAM, TVM, HUD, ?, ?, VDDM, SUM, SCL, BCM, EGSM, BECM, IEM, ?, SAS, PDM, POT, RLDM, RRDM, ?, HCMR, SRS)
- Extra readings in the extended diagnostic session: none.
  - All of 0000-FFFF read there on each, apart from nine codes on the head-up display and three on the charging controller.
  - No new failed or confirmed fault code on the 18 that give a fault code list. On the right headlamp and the airbags, 44 and 114 stored codes at status 40 (test not completed) went off the list.

#### 1301 Mobileye SuperVision ECU (ADCU3)
- Mobileye's road map (Road Experience Management): nothing in the 132 codes the unit answers.
  - 41 of the 126 codes that are not private have ever changed. None holds a map tile, a position, an upload or distance counter, or a changing identifier.
  - No text in 10 MB of replies from all modules names a road map.

#### 1701 Brake system (BSCM)
- A raw wheel pulse counter: nine readings followed over 2.2 km on 2027-01-01 at 2.5 a second; none counts up with distance.

#### 1A15 Tailgate (POT)
- The foot sensor under the rear bumper, with no key in range: nothing in 16 codes.
  - Two kicks and two holds of 6 s, read every 0.73 s on 2026-12-31. The tailgate stayed shut.
  - Not tried yet with the key in range.

#### 1A30 Interior lighting (ILCM)
- Extra readings in the extended diagnostic session: none, now across all of 0000-FFFF.
  - The same 29 codes answer as in the default session.
  - 27 of its 28 fault codes went from status 40 to 00, as in the first try on 2026-12-26. None failed or confirmed.
- A lock state, lamp state or light level: none in its 30 codes.
  - 73 snapshots parked, locked, unlocked and on drives: only the power mode, clock, odometer, two supply readings and the event log change.
  - The newest event log record stayed the same across a lock and an unlock, D and R, and switching on.
  - It was written at our first read after a silence, four times on 2026-12-31 and 2027-01-01, twice of them with the car already awake.

**Fault codes**

- The last byte of each code says what kind of failure the check looks for, per SAE J2012. 4,738 of the 4,741 codes listed on 2026-12-25 now have that in plain text (`catalogue/dtc-failure-types.yaml`). The most common are short to ground (352), short to battery (297), missing message (261), a message protection value that does not add up (259) and open circuit (213); 396 give no failure type.
- Two endings (`0A`, 1 code on `1601`; `8C`, 2 codes on `1656`) are left without a meaning.
- About four in five of the codes are the maker's own, so their failure type is known but not the part they check.
- Three more codes were found confirmed in the read of 2026-12-25 that were not confirmed in the first full read, none of them failing when read. All three are the maker's own codes, and what set them is not known.
  - `1301` E72083 (value of signal protection calculation incorrect): set on 2026-12-24, no longer confirmed on 2026-12-28.
  - `1344` 97FB29 (signal invalid): set again on 2026-12-27, cleared by 2026-12-29.
  - `1675` E65587 (missing message): set on 2026-12-24, cleared by 2026-12-29.
- Driver assistance computer codes, and the dash:
  - `1301` 948500, 939600, 92BE00, 92BD00 and 92BF00: failing in all 54 lists read from 2026-12-23 to 2026-12-31, and so were 50C000 and 500101 (status 2F in 8 lists, on 2026-12-25 and 2026-12-26 while charging, 6D in the others). The owner saw no driver assistance warning on the dash on 2026-12-31.
  - `1301` 50C000 and 500101: from not tested to failed in a charge start on 2027-01-01, their four stored records filled within 3 s of it.

**Identification codes**

What these codes hold is now named on each module's page. Values that identify the car are never published.

#### 1011 Telematics (TEM)
- `1011:41AE`: SIM card number (ICCID)
  - 20 digits with a valid check digit.
- `1011:CF05`: modem ID (IMEI)
  - 15 digits with a valid check digit.
- `1011:D080`: phone number
  - International format.
- `1011:D910`: brand name as text
  - One value in every read.
- `1011:D913`: a number that starts like a SIM card number
  - A letter and 23 digits.
- `1011:D917`: SIM subscriber number (IMSI)
  - 15 digits, in the form such numbers have.
- `1011:D930`: phone number
  - International format.
- `1011:D931`: emergency phone number
  - A three-digit public emergency number.
- `1011:D9A7`: current date and time
  - Within 1 s of the clock in two reads.
- `1011:D9B8`: a date and time, not the current one
  - One value in every read.
- `1011:D9BB`, `1011:D9BD`: server names
  - Text in the form of a host name.

#### 1015 Park assist and surround-view cameras (WAM)
- `1015:D0B4`: text shaped like a serial number
  - 9 digits.

#### 1023 Key system control module (BNCM)
- `1023:FD86`: a record holding unit entries, treated as serials
  - The same entries as in the module's own list of them.
- `1023:FDB1`: part number of 10 digits and a revision letter
  - Every reply fits the format.

#### 1201 Infotainment (IHU)
- `1201:FEFF`: a leftover buffer holding unit entries, treated as serials
  - The entries are in 20 of its 21 stored values.

#### 1202 Second infotainment address (TVM)
- `1202:F12C`: part number of 8 digits and revision letters
  - Every reply fits the format.
- `1202:F1AC`: part number of 10 digits and a revision letter
  - Every reply fits the format.

#### 1301 Mobileye SuperVision ECU (ADCU3)
- `1301:D0B4`, `1301:D945`: text shaped like a serial number
  - 13 digits in the first; one part of a longer record in the second.

#### 1344 Front radar (FLR4)
- `1344:D0B4`: text shaped like a serial number
  - Letters and 8 digits.

#### 1601, 1691 Vehicle dynamics (VDDM, ?)
- `1601:E331`, `1691:E331`: a record with the model code and text shaped like a serial number
  - 55 bytes.
- `1601:EFEB`, `1691:EFEB`: part number of 10 digits and a revision letter
  - Every reply fits the format.

#### 1631, 1637 Drive units (BCM, IEM)
- `1631:E331`, `1637:E331`: traceability text
  - A production date, the model code and a serial.

#### 1650 Charger and charge inlet (CDD)
- `1650:E331`: text shaped like a serial number
  - 48 bytes.

#### 1656 Charging-related (?)
- `1656:CF46`: text treated as private
  - Its meaning is not known.
- `1656:D993`, `1656:D995`: hardware and software version text
  - The texts begin HW and SW.

#### 1701 Brake system (BSCM)
- `1701:FDE0`: configuration text with the Polestar 4 model code
  - 8 characters.

#### 1A15, 1A30 Tailgate and interior lighting (POT, ILCM)
- `1A30:F122`: part number of 8 digits and revision letters
  - Every reply fits the format.
- `1A15:F1A2`, `1A30:F1A2`: part number of 10 digits and a revision letter
  - Every reply fits the format.

#### 1C01 Airbags (SRS)
- `1C01:FA11`: a record holding part of the VIN
  - Never published.

#### All 45 modules
- Part numbers: 12 codes shared by the modules
  - `F120`, `F121`, `F125`, `F12A` and `F12B` each hold a part number of 8 digits and revision letters, and `F12E` a list of them.
  - `F1A0`, `F1A1`, `F1A5`, `F1AA` and `F1AB` each hold a part number of 10 digits and a revision letter, and `F1AE` a list of them.
  - Every reply fits its format: 45 of 45 modules for eight of the codes, 33 of 33 for `F121`, `F125`, `F1A1` and `F1A5`.
  - The numbers for every module are in `catalogue/hardware.yaml` and on the module pages: 492 readings.
- Records holding part numbers: 24 on 12 modules
  - `1015:FE84`, `1023:D958`, `1023:F1BB`, `1023:FD62`, `1631:F1AF`, `1637:F1AF`, `1691:ED30`, `1A12:ED30`, and `F1BB` on `1601`, `1691`, `1A01`, `1A11` and `1A12`.
  - The seats: `F1FA` on `1A27`, `1A28` and `1A29`, and `FD21` to `FD24` on `1A27` and `1A28`.
  - The same in every read. Their other bytes are not decoded.

## 2026.12.28 - Odometer, battery level, cell voltages and charge pilot confirmed

13 readings Confirmed from data already recorded: the app's own figures, noted charging and climate starts and stops, and steering to full lock. 12 new Provisional ones come from a census of every reading that is not in the catalogue, and three more from comparing the newly Confirmed readings with everything recorded. The battery's usable and whole capacity are worked out from the charges recorded so far.

**Now Confirmed**

#### 38 modules Odometer
- `DD01` on every module that carries the odometer: odometer, km
  - Equal to the app at every parked reading: 19 different distances, four to 13 on each module, no mismatch.
  - Holds while parked. On drives up to 2 km ahead of the app, which updates about once a minute.

#### 1001 Gateway (VGM)
- `1001:DD02`: 12 V supply (0.25 V steps)
  - 12.0 to 12.75 V with the 12 V converter off, 14.0 to 14.25 V with it on: up at 2 of 2 starts, down at 2 of 2 stops.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:4A31`: heat pump temperature, near the outside temperature when settled; follows climate
  - Rose at 8 of 8 climate starts, by 2.5 to 8.3 °C, and fell at 8 of 8 stops, by 1.3 to 4.1 °C, all within a minute.
  - The degree scale stays Provisional.
- `1601:4A33`: heat pump temperature, hot side, first of two; follows climate
  - Rose at 8 of 8 climate starts, by 4 to 25 °C within 3 minutes. Lower a minute after 8 of 8 stops, by 0.9 to 2.5 °C.
  - Level before four of the stops and falling within 20 s of them; already falling before the other four. It cools over minutes, with no step.
  - The degree scale stays Provisional.
- `1601:E37A`: displayed state of charge, fine steps
  - Within 0.16 % of the app in 222 readings on four days, 64 to 80 % and 23 to 26 %, nearly all while charging.
  - After drives: 76.09 against 76.0 % in the app, and 23.20 against 23.2 %.
  - During drives, where the app shows whole percent, up to 0.52 % above it.

#### 1635 HV battery (BECM)
- `1635:4907` bytes 1-2: highest cell voltage
  - Up 9 to 15 mV within a minute of 5 of 5 charge starts, down 5 to 10 mV within 6 s of 6 of 6 stops.
  - Rest of the reply: number of the highest cell (Provisional)
- `1635:4908` bytes 1-2: lowest cell voltage
  - Up 9 to 13 mV within a minute of 5 of 5 charge starts, down 5 to 10 mV within 6 s of 6 of 6 stops.
  - Rest of the reply: number of the lowest cell (Provisional)
- `1635:DA1D`: mean cell voltage
  - Up about 10 mV within a minute of 2 of 2 charge starts, down 5 to 6 mV at 3 of 3 stops.

#### 1650, 1656 Charging (CDD, ?)
- `1650:EE13` byte 1, `1656:EE13` byte 1: charge pilot level
  - 9.0 V plugged in and idle, 5.9 to 6.0 V charging, near 0 with no cable.
  - 3 of 3 charge starts and 5 of 5 stops on the first, 5 of 5 and 7 of 7 on the second.
  - Rest of `1650:EE13`: byte 0 the pilot duty cycle and bytes 2-3 the pilot frequency (both Confirmed)
  - Rest of `1656:EE13`: the same, and byte 4 not decoded
- `1650:EE13` bytes 2-3, `1656:EE13` bytes 2-3: charge pilot frequency
  - 999 and 1006 while the charger offers current, 0 when it does not.
  - The same starts and stops as the pilot level.
  - Rest of `1650:EE13`: byte 0 the pilot duty cycle and byte 1 the pilot level (both Confirmed)
  - Rest of `1656:EE13`: the same, and byte 4 not decoded

#### 1A01 Central electronics (CEM)
- `1A01:DD02`: 12 V supply (0.1 V steps)
  - 12.0 to 12.7 V with the 12 V converter off, 14.1 to 14.2 V with it on: up at the same 2 starts, down at the same 2 stops.

**New Confirmed**

#### 1201 Infotainment (IHU)
- `1201:DA1E`: odometer, second copy, km
  - Equal to the app at 12 of 12 paired readings on five days: six rises, two distances held.
  - Equal to the Confirmed odometer in all 76 snapshots.

#### 1670, 1676 Power steering (PSCM, ?)
- `1670:D900`, `1676:D900`: steering angle, mirrored copy
  - 18765 and 18736 at left lock, 10055 and 10064 at right lock on the first channel; 18755 and 18736, 10048 and 10064 on the second.
  - It and the Confirmed angle add up to 28799 within 1 count in all 88 snapshots and in most of 16,859 paired drive readings.

**New Provisional**

#### 1023 Key system control module (BNCM)
- `1023:D974`: date and time, seconds since 1970 (UTC)
  - Within 2 s of our clock in 7 of 8 logs. It can stand still: 33 hours old at the start of the other.

#### 1201 Infotainment (IHU)
- `1201:D91B`: odometer in steps of 4 km on drives
  - Equal to the Confirmed odometer in 73 of 76 snapshots, 3 or 4 km behind in the others.
  - 34 of its 42 steps in the logs were 4 km.

#### 1301 Mobileye SuperVision ECU (ADCU3)
- `1301:D006`: date and time, seconds since 1970 (UTC)
  - 1 s from our clock in both scans.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E422` byte 0: Pilot Assist state, second copy
  - Changed at 16 of 16 engagements and 16 of 17 ends, on four drive days.
  - Rest of the reply: not decoded
- `1601:E425` byte 0: drive mode, or Pilot Assist active
  - 51 with Pilot Assist active, at the same engagements and ends; otherwise 01 in Range and 04 in Performance.
  - Rest of the reply: not decoded
- `1601:E427` byte 2: Pilot Assist state, third copy
  - The same engagements and ends.
  - Rest of the reply: not decoded
- `1601:E4AF`: time since the module started, tenths of a second
  - 10,581 readings fall on 30 starts, most within 1 to 6 s.

#### 1635 HV battery (BECM)
- `1635:EF63`: voltages of 14 blocks of cells
  - Add up to the Confirmed pack voltage within 0.35 V in all 45 snapshots, 386.8 to 457.0 V.
  - The outer four blocks read 7.5 times the mean cell voltage and the middle ten 8 times: 110 cells in series.

#### 1650 Charger / charge inlet (CDD)
- `1650:EE1A` bytes 0-1: high voltage at the charger, second reading
  - Follows the pack voltage in 11,380 paired readings, middle difference 0.1 V; about 26 V with the high-voltage system off.
  - Rest of the reply: bytes 2-3 repeat it within 2 counts, bytes 4-7 not decoded

#### 1672 Steering angle (SAS)
- `1672:301F`: seconds the module has been awake, in total
  - One a second in 5 of 5 logs, and less than the time passed when the car slept in between.

#### 1701 Brake system (BSCM)
- `1701:2B20`: parking brake operation counter, second count
  - 5 above the Confirmed counter in 35 snapshots, and 6 above it in 23 from the software update of 2026-11-22 on.
  - In the one watch in which both moved it counted 37 s after the Confirmed one.

#### 1A01 Central electronics (CEM)
- `1A01:41CF`: seconds since the car left power mode 0d
  - 0 in all 28 readings in that mode. Counting in 154 of 169 readings in modes 01 and 02, and at its end, 65535, in the other 15.

#### 1A12, 1A13, 1A21, 1A22 Doors (DDM, PDM, RLDM, RRDM)
- `1A12:D110`, `1A13:D110`, `1A21:D110`, `1A22:D110`: 12 V supply (0.01 V steps)
  - Within 0.19 V of the Confirmed supply reading in 42, 37, 40 and 40 snapshots, 12.1 to 15.2 V.

#### 1A15 Tailgate (POT)
- `1A15:D110`: 12 V supply (0.01 V steps)
  - 0.04 to 0.27 V above the Confirmed supply reading in 35 readings, 12.1 to 15.1 V.

#### 1C01 Airbags (SRS)
- `1C01:D128`: 12 V supply (0.01 V steps)
  - Within 0.19 V of the Confirmed supply reading in 37 snapshots, 12.1 to 15.2 V.

**Still Provisional**

#### 1635 HV battery (BECM)
- `1635:EE07`: outside air temperature
  - Against the app's outside temperature: 15 pairs on four days, 60 % of them more than 1.5 °C apart.
  - The app's figure also moves while the car sleeps, so it may be a weather figure.

**Battery capacity, worked out from charges**

- Worked out from readings that are all Confirmed: pack current and voltage, the battery module's level of the whole pack, the level the car shows, and the battery's charge and discharge counters.
- Usable: 218.3 Ah, 91.7 kWh, per 100 % of the level the car shows.
  - Pack current summed over 7 charges: 209.5 to 226.8 Ah from one charge to another. Each charge predicted from the others: 3.3 % off for Ah and 2.9 % for kWh (rms), 4.4 % and 6.1 % at worst.
  - The battery's own counters over 7 charges: 217.8 Ah, 91.1 kWh, 3.4 % and 3.3 % off.
- Whole pack: 242.1 Ah, 103.2 kWh, per 100 % of the battery module's level.
  - Pack current summed over 10 charges: 235.1 to 245.3 Ah. Each predicted from the others: 1.2 % off for Ah and 3.6 % for kWh (rms), 3.0 % and 6.9 % at worst.
  - The battery's own counters over 10 charges: 237.8 Ah, 100.8 kWh, 3.5 % off for both.
  - The counters are low because in five breaks in the logs, 1 to 7 hours long and in four of the charges, the module's level rose 0.3 to 2.2 points more than the charge counted. Without the breaks where the two disagree or the car drew charge, they give 241.2 Ah over 277 points of level.
- The charges ran between 7 and 79 % shown, 14 and 81 % of the whole pack. Nothing nearer empty or full is measured, so the figure for 100 % assumes the same rate there.
- In the summed current, 26 to 54 % of the time was between two logs and was filled from the readings on either side. The one DC charge was logged throughout.
- The level is the battery module's own reckoning, so this is not an independent test of the battery's health.

**Leads**

#### 1201 Infotainment (IHU)
- `1201:D91C`, `1201:D91D`, `1201:D91E`, `1201:D91F`: follow the odometer, up to 20 km behind
  - All four the same in the snapshots compared, 0 to 20 km behind in 76.

#### 1301 Mobileye SuperVision ECU (ADCU3)
- `1301:D9FE`: perhaps a not-charging flag
  - 00 in all 7 snapshots taken while the charger offered current, 01 in all 11 without, three of them with the cable in.

#### 1635 HV battery (BECM)
- `1635:4975`, `1635:497B`: perhaps copies of the two Confirmed readings next to them
  - Equal to them in all 44 snapshots. In watches on 2026-12-25 without the other two they read about 2,010 and 2,030, and later a steady 9.

#### 1A01 Central electronics (CEM)
- `1A01:4123` bytes 22-23: perhaps the odometer when the car was last parked
  - Equal to the odometer in 116 of 116 parked snapshots, at 13 distances.
  - In three snapshots taken on drives it read the distance at the start of that drive, 3, 6 and 7 km behind.
  - Rest of the reply: not decoded
- `1A01:40F0` bytes 25-26: perhaps the odometer at some event
  - Equal to the odometer in 118 of 121 snapshots at 17 distances, 3 to 7 km behind in the others.
  - Rest of the reply: not decoded
- `1A01:440B` bytes 23-26: copy of the minutes in power mode 0d
  - Equal to that Provisional counter in all 121 snapshots, 26 different values.
  - Rest of the reply: not decoded

#### 1A27, 1A28, 1A29 Seats (SMD, SMP, SMB)
- `220A` on all three: perhaps the 12 V supply (0.1 V steps)
  - Within 0.2 V of the Confirmed supply reading in all 118 readings, from 50 snapshots.

#### 1BB3, 1BB4 Headlamps (HCML, HCMR)
- `4357` on both: follows the 12 V supply, about 2,590 counts per volt
  - 27 readings with the Confirmed supply reading, 12.1 to 15.1 V.

**Not found**

- The speed limit shown in the car
  - 1,752 readings logged over 24.6 h of driving: none behaves as a limit.
  - 779 of them were compared under a 40 mph limit and at a 70 mph cruise.
  - Of the 132 readings on the driver assistance computer (Mobileye), four were read while moving; none is the limit.

#### 1001 Gateway (VGM)
- DoIP entity status: no answer
  - One request over UDP, car parked and awake: no answer within 1 s.
  - The DoIP power mode request, sent the same way four seconds earlier, was answered: ready (`01`).

#### 1212 Audio amplifier (AUD)
- How a reading is scaled (service `24`): not offered
  - One request, for the 12 V supply reading: refused with serviceNotSupported.
  - Fault code lists identical before and after.

**Fault codes**

- Ten more fault codes dated from the clock and odometer in their freeze frames, on eight modules, from 2026-11-23 to 2026-12-24.
  - The key receiver's (`1015`) 503448 was set in the second the car pulled away. Its 9B4835 was set on two drives, 11 days apart.
  - The five on the doors (`1A12`, `1A13`, `1A21`, `1A22`) are from 2026-11-24 to 2026-12-17.
  - One on the front radar (`1344`) and one on `1675` were set with the car parked and unlocked, and one on the body controller (`1A01`) with it parked at night.
- The car's clock lost 20 min 38 s during the software update of 2026-11-22. Before and after it, it stays within 10 s of the laptop's clock for weeks.
- 1,856 of 1,953 fault code status changes from one list to the next only moved the bits that say whether a check has run yet, which start again at a wake. The airbag module, headlamps, driver's door and interior lighting do this most, with no code failing.
- 64 codes on `1614` had their stored results reset between 2026-12-22 and 2026-12-25.

## 2026.12.27 - Every seat belt, every seat, the doors, the bonnet, the tailgate and the key in range

27 signals Confirmed, 3 Provisional, 16 leads. No other airbag module reading followed the belts or seats, and its fault codes did not change.

**Now Confirmed**

#### 1A01 Central electronics (CEM)
- `1A01:42F2` bit `80`: bonnet open
  - 2 of 2 each way.
  - Rest of the reply: the doors and the tailgate, one bit each (Confirmed)

**New Confirmed**

#### 1023 Key system control module (BNCM)
- `1023:D960` byte 1: car locked, key system copy
  - Locked 3 of 3 and unlocked 2 of 2 from the app: `b0` and `90` within 1 s of the front door lock. Six of each in earlier logs fit.
  - Rest of the reply: not decoded
- `1023:D965`: key in range of the car
  - Walked away with the key 3 of 3: `fc00` 17 to 43 s after locking. Walked back 3 of 3: `2000` 3 to 30 s before the unlock.
  - 11 of 11 arrivals and 11 of 11 departures with the second copy, over all logs.
  - 38 of 38 snapshots fit: 18 in use, 20 left parked.
  - `2000` and `2400` both mean in range. `2400` to `2000` within 2 s of the gear leaving P (4 of 4), back to `2400` within 1 s of the first door opening after the drive (4 of 4); that split is Provisional.
  - Key left inside, car locked from the app: still in range 3 of 3, once for 5 min 45 s. `2400` for 8 or 9 s, 31 s after each lock.
- `1023:D976`: key in range of the car, second copy
  - `2080`... with the key, zeros without; changed with the first copy every time.
- Key card (read with a phone, no DID): an NXP MIFARE DESFire EV3 chip, 2 kB.
  - One application, `FB0202`. Its name ends in the text `CCCDKAv1`, which a public code sample uses for the Car Connectivity Consortium's Digital Key, the phone key standard.
  - Its key settings and files need authentication; none could be read.

#### 1A01 Central electronics (CEM)
- `1A01:4105`: which door, the bonnet or the tailgate is open, one byte each (0 right front, 1 left front, 2 left rear, 3 right rear, 4 bonnet, 5 tailgate)
  - 2 of 2 each way for all six, each change together with the first copy.
  - `01` open, `02` shut.
- `1A01:43D6`: any door open, or all shut and locked
  - `01` a door open (8 of 8), `02` all shut (8 of 8), `03` shut and locked (2 of 2 each way).
  - `03` in 24 of 24 locked snapshots and 0 of 17 unlocked.
  - `01` with only the tailgate open (1 of 1).

#### 1C01 Airbags (SRS)
- `1C01:5820`: rear middle seat belt
  - 2 of 2 each way, within 4 s.
- `1C01:5821`: rear right seat belt
  - 2 of 2 each way, within 4 s.
- `1C01:5822`: front passenger seat belt
  - 2 of 2 each way, within 4 s.
  - Reads the belt with the seat empty.
- `1C01:5823`: driver's seat belt
  - 2 of 2 each way, within 4 s.
  - Replaces the reading withdrawn in 2026.11.13.
- `1C01:582F`: which door is open
  - 2 of 2 each way for each door; each door has its own value.
- `1C01:5832` byte 0: which seats are occupied, one bit each (`40` front passenger, `01` rear left, `04` rear middle, `10` rear right)
  - Matches the four single seat readings at every change, within 2 s.
  - Rest of the reply: `fffc` throughout, not decoded
- `1C01:5857`: front passenger seat occupied
  - 2 of 2 each way. A fastened belt on the empty seat does not set it.
- `1C01:5858`: rear left seat occupied
  - 2 of 2 each way.
- `1C01:5859`: rear middle seat occupied
  - 2 of 2 each way.
- `1C01:585A`: rear right seat occupied
  - 2 of 2 each way.
- `1C01:5B2A`: door open, by side of the car (right or left)
  - 2 of 2 each way for each door; both doors on a side give the same value.
- `1C01:5B2F` byte 0: driver's belt buckle sensor, raw
  - 28 to 33 undone, 72 to 75 fastened, 2 of 2 each way. Unit not known.
  - Rest of the reply: `ff` throughout, not decoded
- `1C01:5B30`: front passenger seat belt, second copy
  - 2 of 2 each way, with the first copy.
- `1C01:5B31`: rear left seat belt
  - 2 of 2 each way, within 4 s.
  - The only copy found for this belt.
- `1C01:5B32`: rear middle seat belt, second copy
  - 2 of 2 each way, with the first copy.
- `1C01:5B33`: rear right seat belt, second copy
  - 2 of 2 each way, with the first copy.

**New Provisional**

#### 1A01 Central electronics (CEM)
- `1A01:42F9` byte 4: driver's seat empty, second copy
  - 2 of 2 each way with the first copy; the two agree in 119 of 119 snapshots.
  - Rest of the reply: not decoded

#### 1344 Front radar (FLR4)
- `1344:FD05`: vehicle speed, front radar copy
  - 0.0141 km/h per count against the odometer over 79 km in 41 logs, the scale of the Confirmed vehicle speed.
  - Within 0.63 km/h of the Confirmed vehicle speed in 49 of 49 pairs, up to 121 km/h.
  - 0 in 33 of 33 parked snapshots.

#### 1A12, 1A13, 1A21, 1A22 Doors (DDM, PDM, RLDM, RRDM)
- `480C` on all four: vehicle speed, whole km/h
  - 19 to 61 and 102 to 108 in two drive snapshots, the second inside the 84 to 129 km/h the odometer allows. 33 at 33.7 km/h once before.
  - 0 in 167 of 167 parked readings.

**Stronger, still Provisional**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:988D`: motor and battery cooling loops separate (100) or joined (0), probably a valve
  - The change to 0 caught for the first time, 3 of 3: the battery cooling loop warmed by 5 to 8 °C within 30 s.
  - Back to 100, 4 of 4: the battery cooling loop cooled by 2 to 4 °C within 30 s.
  - Once more each way on a later drive, joined for 3 s: the battery cooling loop warmed by 2 °C.

#### 1635 HV battery (BECM)
- `1635:489E`: discharge power limit
  - 75 to 72 % charge: limit 409.5 to 413 kW, six pulls peaked at 391 to 407 kW.
  - 49 to 45 % charge: limit 346 to 358 kW, six pulls peaked at 331 to 354 kW.
  - 26 to 23 % charge: limit 303 to 317 kW, six pulls peaked at 287 to 298 kW.
  - No sample above the limit on any of the three drives.
  - The limit ended all three drives higher than it began, while the charge fell.
  - 407 kW is the highest battery power logged so far.

**Corrections**

#### 1011 Telematics (TEM)
- Module role: Confirmed (was a guess from its label).
  - A used Neusoft unit labelled Telematics Module carries its supplier code and the next part number.

#### 1023 Key system control module (BNCM)
- Module role: Confirmed (was unverified): two of its readings follow the key.

#### 1212 Audio amplifier (AUD)
- Module role: Confirmed (was a guess from its label).
  - A used Harman Kardon amplifier is sold under its part number.

#### 1316, 1317 Unknown pair (?)
- No wire antenna, as published before: the wire in the photo of the used part is the dismantler's tag.

#### 1344 Front radar (FLR4)
- Module role: Confirmed (was a guess from its label): the Bosch F5CP12.
  - The label on a used Polestar 4 radar ([partan.eu](https://www.partan.eu/en/catalogue/polestar-80013787-6608116989-4-2025-radarsensor_261400/)) carries this module's core and delivery part numbers and the model number F5CP12, the one radar the manual certifies.

#### 1615 Steering column lock (SCL)
- Module role: Confirmed (was a guess from its label).
  - A used lock box with a locking bolt is sold under its part number.

#### 1656 Charging controller (?)
- Module role: a charging controller (was "charging-related").
  - Its Confirmed charge pilot reading and its own name for itself fit, and two dismantlers sell the part as a charging communication controller.

#### 1675 Second brake unit (?)
- Module role: a second hydraulic brake unit (was unknown).
  - A used unit with its part number has its own pump motor, valve block and electronics.
  - The main brake unit is a separate part: master cylinder, motor and electronics in one.

#### 1A21, 1A22 Rear doors (RLDM, RRDM)
- `4019` on both is not the door lock, as published before (Confirmed, withdrawn).
  - `07` and `22` on two drives with the doors locked; `00` in seven snapshots with them unlocked.
  - The other three lock readings hold. `D90D` byte 1 can also read `ff` when locked (8 of 36).

#### 1A30 Interior lighting (ILCM)
- Module role: Confirmed (was a guess from its label).
  - The label on a used unit carries its part number and the name ILCM.

#### 1C01 Airbags (SRS)
- Module role: Confirmed (was a guess from its label).

**Leads**

#### 1316, 1317 Unknown pair (?)
- Perhaps in-cabin radars.
  - The used part with their numbers has the same housing as another Polestar unit that its maker sells as a 60 GHz in-cabin radar. The part numbers and supplier codes differ.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3A6` last byte: a flag that is on for about 6 s after One Pedal Drive or the speed limit warnings are changed from the steering wheel
  - 2 of 2 and 3 of 3 presses.
- `1601:413A`: rises to 810 only with 751 to 981 A drawn from the battery, 3 of 3
- `1601:D284` bytes 9 and 10: copies of a cooling level and of the cooling loop valve reading
  - Equal in 50 of 50 snapshots. Byte 10 takes 2 s to follow a valve change, so perhaps the valve's position.
- `1601:D288` byte 6, `1601:E34E`, `1601:E34F`: possible copies of the cooling loop valve reading
  - The first changed with it 4 of 4 times; the other two agree with it 99.6 % of the time.
- `1601:D28C`: possible copy of the coolant pump reading
  - Changed with it 46 of 47 times.
- `1601:E3C9`: perhaps signed drive and regeneration torque, unit unknown
  - Follows acceleration at a correlation of 0.975 and 0.933 on two drives. Positive with the battery discharging 602 of 603 times, negative with it charging 553 of 559.
- `1601:E38F`: possible copy of the discharge power limit, in whole kW
  - Equal to it rounded down in 30 of 31 snapshots on 10 days, 172 to 429 kW; the other read 423 against 422.3.
- `1601:2B38` and `1701:2B37`: perhaps brake temperature, 2B37 in °C and 2B38 in °C plus 50
  - After a drive 2B37 read 61 and fell to 38 in 32 minutes parked, one step at a time. 2B38 stood exactly 50 higher in 31 of 32 readings, 49 once.
  - On colder brakes the gap was 43 to 54, so the two are not plain copies.

#### 1635 HV battery (BECM)
- `1635:49DE`: possible copy of the discharge power limit, in whole kW
  - Equal to it rounded down in 47 of 47 snapshots on 13 days, 139 to 429 kW.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:E358`: perhaps the rear motor's rotor angle, 0 to 360.00 degrees
  - Spread evenly over the range while driving, steady when parked.
- `1637:EE9C`, `1637:EE9D`, `1637:EE9E`: perhaps the rear motor's three phase currents
  - Swing both ways about one middle value. Their size follows two other readings of the module at a correlation of 0.993 on two drives.

#### 1A12, 1A13, 1A21, 1A22 Doors (DDM, PDM, RLDM, RRDM)
- `400E` on the front doors, `4019` on the rear: one level shared by all four, perhaps the brightness of the door switches
  - The same on every door in every snapshot. `00` to `08` after dark; `07`, `13` or `22` by day.

#### 1A13 Passenger door (PDM)
- `1A13:4054` value `03`: a second locked state
  - 2 of 6 locks, 13 s after the first locked value; seen on all four doors once before. What sets it apart is not known.
- `1A13:D90C` value `04`: another locked reading of the door handle
  - Two snapshots 15 minutes apart, both with the door locked.

#### 1B61 Unknown (?)
- `1B61:D904` holds the number A2C7705430700, in the form Continental uses, so perhaps a Continental unit.

**Not found**

- Steering wheel buttons, apart from Range/Performance. The unused button: nothing on 8 modules.
  - Outside the diagnostic port, next track, previous track and play/pause reach a laptop that is the car's Bluetooth audio source: 4 of 4 presses. Volume up and down: 0 of 2.

#### 1212 Audio amplifier (AUD)
- Extra readings in the extended diagnostic session: none.
  - All of 0000-FFFF read there: the same 20 DIDs answer as in the default session.
  - No stored fault codes, and its 60 supported codes at status 00, before and after.

#### 1213 Rear seat entertainment (RSEM)
- Extra readings in the extended diagnostic session: none.
  - All of 0000-FFFF read there: the same 28 DIDs answer as in the default session.
  - Fault code list identical before and after.

#### 1314 Dash camera recorder (DVR 12V)
- Extra readings in the extended diagnostic session: none.
  - All of 0000-FFFF read there: the same 51 DIDs answer as in the default session.
  - Fault code list identical before and after.

#### 1A12 Driver door (DDM)
- Extra readings in the extended diagnostic session: none.
  - All of 0000-FFFF read there: 202 DIDs answer, all of them also in the default session.
  - Stored fault codes 94 before, 38 after: the 56 that went all read status 40. None new.

#### 1A27, 1A28, 1A29 Seats (SMD, SMP, SMB)
- Extra readings in the extended diagnostic session: none.
  - All of 0000-FFFF read there on each: the same 79, 79 and 64 DIDs answer as in the default session.
  - The DIDs refused in the default session are refused there too: three on each front seat, two on the rear seats.
  - Fault code lists identical before and after.

#### 1A30 Interior lighting (ILCM)
- Extra readings in the extended diagnostic session: none in the default ranges (8,191 DIDs).
  - The same 29 DIDs answer as in the default session.
  - 27 of its 28 supported fault codes read status 40 before, 00 on leaving the session and 40 again 6 seconds later, with one read unanswered in between. In 81 reads over 24 minutes later the same day, with no session change, they stayed at 40. After three drives that evening, again with no session change, all 28 read 00. No code failed or confirmed. The module is no longer on the list for that session.

#### 1BB3 Left headlamp (HCML)
- Extra readings in the extended diagnostic session: none.
  - All of 0000-FFFF read there: the same 62 DIDs answer as in the default session.
  - Its stored fault code list read 77 codes before and 97 two seconds after leaving the session; 20 of those read status 00 one second later. No code failed, pending or confirmed.
  - At the next wake, with no session request, the left headlamp listed 77 stored codes and the right headlamp, which has never been sent one, 51; both listed 31 sixteen seconds later, the count in every read from 2026-12-22 to 2026-12-26. The codes at status 40 come and go by themselves as the lamps wake.

## 2026.12.26 - Battery level, charging, climate, 12 V load and high voltage confirmed from three remote tests; first full fault-code read

Three marked tests on this car, run remotely with the car parked and locked. The third, a day and a night on the wallbox, has its own sections below. The first two were done unplugged. In the first, at night, climate and all four seat heaters were switched on and off twice from Home Assistant while the battery, charger and drive unit values were watched. The high-voltage system came on within seconds of each start and went off about five and a quarter minutes after each stop. Four full snapshots, two with it on and two with it off, were compared with every earlier snapshot to separate values that follow the high-voltage system from values that follow climate. The second, on the morning of 2026-12-23, switched climate alone on and off twice while those values were watched, and confirmed them.

**Now Confirmed**

#### 1601, 1691 Vehicle dynamics / parking brake (VDDM)
- `1601:E3A0`, `1691:E3A0`: charger DC voltage, second copy (x 0.1 V)
  - 26 to about 416 V and back twice, with the charger's own reading; the two agree within 0.3 % in nine readings out of ten.
  - Both addresses stepped together each time, so `1691` is now marked confirmed as a second address of the same module.

#### 1631 Front drive motor controller (BCM)
- `1631:E300`: high voltage at the front drive unit (x 0.25 V)
  - 27 to 414 V and back at the first start and stop, 27 to 412 V and back at the second. A marked round on 2026-11-11 did the same.

#### 1635 HV battery (BECM)
- `1635:0300`: accumulated energy out of the HV battery (Wh)
  - Rose 788 and 842 Wh over the two loads. Pack current times pack voltage over the same minutes gives 789 and 841 Wh.
  - Did not move in either spell with the high-voltage system off.
- `1635:4805`: high voltage outside the battery, second reading (x 0.01 V)
  - 27.5 V with the high-voltage system off, about 413 V with it on, both ways twice, while the pack itself stayed at 410 to 413 V.
- `1635:EE80`: high voltage outside the battery (x 0.01 V)
  - 0 with the high-voltage system off, about 413 V with it on, both ways twice.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:E300`: high voltage at the rear drive unit (x 0.25 V)
  - 42 to 412 V and back at the first start and stop, 39 to 410 V and back at the second.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE00`: charger DC voltage (x 0.1 V)
  - 25.5 to about 416 V and back twice.
- `1650:FD40`: 12 V output current, second reading (x 0.1 A)
  - Rose from 0 at both starts and returned to 0 at both stops with the confirmed 12 V output current; the middle ratio between the two is 1.002 over 1,158 readings.
  - Published before as a level that follows the output current, unit not known.

**New Confirmed**

#### 1201 Infotainment (IHU)
- `1201:DA1F`: days counted towards the next service
  - 720 minus this is the days to service in the app: 480 and 240, 482 and 238, 486 and 234, 487 and 233 on four days from 2026-12-16 to 2026-12-23.
  - It does not step at midnight: at 00:16 on 2026-12-23 both still had the day before's value, and both had moved by 09:40.
  - Not yet seen: whether it goes back to 0 at a service.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E395`: 0 with climate off, about 0.025 times the next value with it on
  - Both marked starts and stops on 2026-12-23. What it measures is not known.
- `1601:E39E`: 0 with climate off, 2,000 to 7,300 in steps of 10 in a heating run
  - Both marked starts and stops. It began at 2,000, reached 7,300 within 30 seconds and eased to about 5,000. What it measures is not known.
- `1601:EE18`: 250 with climate off, 96 in both heating runs
  - Both marked starts and stops.
- `1601:EE1C`, `1601:EE1D`: 0 with climate off; the second climbs to just below the first with it on
  - Both marked starts and stops. The first read 137 to 599.
  - All five went back within 7 seconds of climate stopping, while the high-voltage system stayed on for five more minutes. None follows the power drawn from the battery well.

#### 1601, 1691 Vehicle dynamics / parking brake (VDDM)
- `1601:E317`, `1601:E318`, `1601:E31B`, `1601:E31C`, `1601:E433` and the same on `1691`: follow the high-voltage system on and off
  - Changed at all four switches on 2026-12-23 on both addresses. The first and fourth change 2 to 3 seconds before the voltage falls.
- `1601:EE13`, `1691:EE13`: high voltage outside the battery (x 2 V)
  - 26 to about 411 V and back twice. From 0.3 V above to 3.8 V below the charger's DC voltage in 22 snapshots on the first and 15 on the second.

#### 1631, 1637 Drive units (BCM, IEM)
- `1631:E310`, `1631:E324`, `1631:EEBF` and the same on `1637`: follow the high-voltage system on and off
  - Off and on: 01 and 00, 02 and 00, 00 and 01.
  - Front: both ways on 2026-11-11 (the owner walked away with the key and came back, marked) and again in the night test. Rear: in the night test and both ways twice on 2026-12-23.

#### 1635 HV battery (BECM)
- `1635:2060`, `1635:491A`, `1635:49E9`, `1635:49FA`, `1635:EE24`: follow the high-voltage system on and off
  - Off and on: 01 and 03, 3b80 and 1380, 00 and 40, 00 and 01, 0000 and f000. Changed at all four switches on 2026-12-23. The first and fourth pass through another value for 1 to 3 seconds.
- `1635:4974`, `1635:4977`, `1635:4978`, `1635:497A`: 0 to 4 with the high-voltage system off, about 490 to 645 with it on
  - The first and last at all four switches on 2026-12-23; the middle two in marked rounds on 2026-11-11 and in the night test. What they measure is not known.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE0A`, `1650:EE0B`, `1650:EE0C`, `1650:EE0D`, `1650:FD43`: follow the high-voltage system on and off
  - Off and on: 00 and 01, 07 and 03, 02 and 04, 00 and 01, 0001 and 0004. Changed at all four switches on 2026-12-23. All but the third change about 3 seconds before the voltage falls.
  - The second also read 02 once, with the car just awake and high voltage not yet switched on.
- `1650:FD42`: charger DC voltage, another copy (x 0.1 V)
  - Up and down twice with the confirmed reading; within 0.8 V of it in all 33 snapshots with both, 25.5 to 458 V.

**Now Confirmed: day test, plugged in**

A marked day test on 2026-12-25 and 2026-12-26, run from Home Assistant with the car parked, locked and plugged in: charging, climate, target temperature, seat heat, wallbox current and door locks were each switched on and off at least twice.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3A1`: HV pack voltage (x 0.01 V, in 0.25 V steps)
  - Fell 1.6 and 2.7 V at two charge stops and rose 2.3 and 2.2 V at the starts after them, with the confirmed pack voltage.
- `1601:E4A2`: energy left in the HV battery (x 5 Wh)
  - Rose 1,200 and 1,080 Wh over two 10-minute charges and fell 760 and 800 Wh over two heating runs.

#### 1635 HV battery (BECM)
- `1635:0343`: accumulated energy into the HV battery (Wh)
  - Rose 1,032 and 1,029 Wh in the two charges and did not move in the two heating runs.
- `1635:2047` bytes 0-1, `1635:2048`: highest and lowest cell charge level, in tenths of a percent
  - Followed the confirmed readings up and down twice.
  - Rest of `2047`: bytes 2-3 repeat the low half of the energy counter above; bytes 4-5 not decoded.
- `1635:495E`, `1635:495F`, `1635:4960`: highest, lowest and average cell charge level, second copies
  - Followed the confirmed readings up and down twice.
- `1635:49F6`: charge needed to fill the HV battery (raw count)
  - Fell 55 in each charge and rose 39 and 40 in the heating runs.
- `1635:49F7`: charge left in the HV battery (raw count)
  - Rose 60 and 54, fell 38 and 40.
- `1635:4A23`: energy left in the HV battery (Wh)
  - Rose 1,196 and 1,086 Wh, fell 766 and 797. It moves 5 to 16 % more than the energy counters do, so it is the car's estimate.

**New Confirmed: day test, plugged in**

#### 1601 Vehicle dynamics / parking brake (VDDM): charging and battery current
- `1601:E319`, `1601:E329`, `1601:E36F`, `1601:E39A`, `1601:E3A9`, `1601:E4A0`, `1601:EE25`: change while the car charges from AC
  - Changed at every marked charge start and stop and not with climate. All 8 snapshots taken while charging differ from all 23 others.
- `1601:E3A2` bytes 0-1: pack current, second reading (x 0.1 A)
  - Changed sides with charging and with climate, twice each way. Half-minute means are within 1.5 A of the confirmed reading.
  - Rest of the reply: none.
- `1601:E41F` byte 0, `1601:E424` byte 0, `1601:E426` byte 1, `1601:E42F` byte 1, `1601:E4D1` byte 1, `1601:EF1D` byte 1: one bit set while the car charges from AC
  - The same steps and snapshots as above.
  - Rest of `E41F`, `E424`, `E426`, `E42F`, `E4D1` and `EF1D`: not decoded.
- `1601:EF09` byte 0: 03 while the car charges from AC
  - The same steps and snapshots as above.
  - Rest of the reply: not decoded.

#### 1601 Vehicle dynamics / parking brake (VDDM): climate and heat pump
- `1601:2059`, `1601:D281` bytes 0-3: heat pump pressure, low side (kPa)
  - Fell from 425 or more to between 318 and 352 at both climate starts and rose again after both stops. The kPa scale is Provisional: with the high side at 700 or more, most reads sit where the refrigerant R1234yf boils at -5 to 3 °C.
  - Rest of `D281`: bytes 4-7, the high side (Confirmed, next).
- `1601:D281` bytes 4-7: heat pump pressure, high side, second copy (kPa)
  - Rose to between 750 and 951 at both starts and came back level with the low side after both stops. It follows the known high-side reading at a correlation of 1.000. The kPa scale is Provisional.
  - Rest of the reply: bytes 0-3, the low side (Confirmed, above).
- `1601:4327` byte 2, `1601:E35D`, `1601:E389`, `1601:EE06`, `1601:EE07`: climate running
  - Changed at both starts and both stops, and one resting value in all 14 snapshots with climate off.
  - Rest of `4327`: not decoded.
- `1601:9889`, `1601:D901`, `1601:D286` bytes 0-3: 90 with climate off, 370 to 810 with it running
  - 90 to 810 and back twice while charging and twice with charging stopped. It looks like a pump speed in tenths of a percent.
  - Rest of `D286`: bytes 4-7, 0 with climate off (Confirmed, below).
- `1601:D902`, `1601:D904`, `1601:E394`, `1601:E39C`: change in a heating run
  - At both marked starts and stops; some earlier climate runs left them at rest.
- `1601:D285`, `1601:D286` bytes 4-7, `1601:E362`, `1601:E391`, `1601:E392`, `1601:E39D`, `1601:EE14`: 0 with climate off, and 0 again in short pauses while it runs
  - They pause together, as a machine that cycles would. The sixth reads 500 to 1,100 and is probably the compressor speed.
- `1601:D921`, `1601:D922`, `1601:D923`, `1601:D935`, `1601:D939`, `1601:D943`, `1601:D949`, `1601:D989` byte 0, `1601:EE29`, `1601:EE2B`, `1601:EE32`: one fixed value with climate off, others with it running
  - Both marked starts and stops. The third and sixth are the same number, probably a valve position or speed. What the others measure is not known.
  - Rest of `D989`: not decoded.
- `1601:E396`, `1601:EE1A`: follow the climate target
  - The target went 28, 18, 28, 18 °C. The first read 95 to 103 at 28 and 61 to 62 at 18; the second 226 to 249 and 163. At rest 40 and 130.
- `1601:EE15`, `1601:EE16`, `1601:EE17`, `1601:EE2A`, `1601:EE2E`: heating output
  - The first four ran at 28 °C and were 0 within 10 seconds of each change to 18 °C, twice. The fifth reads the same as the second and followed climate on and off twice. The unit is not known.

#### 1635 HV battery (BECM)
- `1635:2049` bytes 0-1: average cell charge level, in tenths of a percent
  - Up in two charges, down after both stops, and within 0.31 % of the confirmed average in every snapshot.
  - Rest of the reply: bytes 2-3 repeat the low half of the energy-in counter; the others are not decoded.
- `1635:2050`: battery level as the Polestar app shows it, in tenths of a percent
  - Took the same steps as the app through two charges and two stops: 21.7 and 22.3 % at the tops in both. Unlike the app it keeps the tenth when charging stops.
- `1635:49EC`: 37 to 64 while the car charges from AC, 0 otherwise
  - The same steps as the charging values above, and all 44 snapshots agree. What it measures is not known.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE1F` byte 0: charger cooling temperature (°C, minus 40)
  - Rose from 19 to 33 and 21 to 35 °C in two charges and fell to 19 and 21 °C after them. That it follows charging is Confirmed; the scale and that it is coolant are Provisional.
  - Rest of the reply: not decoded.

#### 1A01 Central electronics (CEM)
- `1A01:40E2`: falls by about 14.5 for each amp of 12 V load
  - Climate on and off twice, seat and wheel heat on and off twice. It is probably the converter power still to spare in watts (Provisional).
- `1A01:460B`: 12 V load of the car (A)
  - Followed the same steps, 1.6 A below the converter's own output. With the converter off it still read 22, so it counts what the car draws.

#### 1A21, 1A22 Rear doors (RLDM, RRDM)
- `1A21:4019`, `1A21:D90D` byte 1, `1A21:D921`, `1A21:FE11` and the same on `1A22`: rear door lock
  - All four changed on both doors at each of three remote unlocks and three locks. The last two also show the lock moving.
  - Rest of `D90D`: byte 0 is set for about a second while the lock moves.

#### 1A27, 1A28, 1A29 Seats (SMD, SMP, SMB)
- `1A27:41F4`, `1A28:41F4`, `1A29:41F4` bytes 0 and 1: seat heater temperature (raw; driver, passenger, rear left, rear right)
  - Each climbed when its own seat heated at level 3 and fell after it stopped, twice. The scale is not known.

**New Provisional: day test, plugged in**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:988A`: probably a coolant pump speed (tenths of a percent)
  - Ran from 310 to 870 for 30 seconds three times, 30.5 minutes apart, while charging with nothing switched. The 12 V converter output rose by about 5 A each time. No marked step moves it.

#### 1A27, 1A28, 1A29 Seats (SMD, SMP, SMB)
- `1A27:F1F2`, `1A28:F1F2`, `1A29:F1F2` bytes 0-1 and 2-3: seat heater temperature sensor, raw
  - Falls as the seat heater temperature rises (correlation -0.998 over 43 and 49 snapshots at the front).

**New Provisional: cooling loops and heat pump**

Found by going back over every saved reading, then read together on four drive logs on 2026-12-24; no marked test yet.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:413A` while driving: 700 with the battery loop joined to the motor loop, 390 with them separate
  - At 700 the battery loop runs within 1.5 °C of the motor loop in all 199 samples of 28 drive logs. At 390 it is that close in 7 % of 285, and typically 7 °C colder.
  - The battery loop rose at all 18 changes to 700 and fell at all 13 back to 390 (changes that lasted 20 s or more).
  - It looks like the car warming the battery with motor heat at speed. Its several levels suit a pump speed (tenths of a percent) better than a valve. 530, 670 and 810 also occur. What it reads when parked is already Confirmed.
- `1601:988D`: motor and battery cooling loops separate (100) or joined (0), probably a valve
  - Matches the reading above in all 413 steady samples from 34 drive logs, and went from 0 to 100 within about 1 s of it at all four changes caught. The change to 0 has not been caught.
- `1601:4A28`: heat pump temperature, hot side, second of two (x 0.1 °C, minus 40)
  - Up to 48 °C with climate on, just below the first hot-side reading.
- `1601:4A30`, `1601:4A32`: heat pump temperatures, cold side (x 0.1 °C, minus 40)
  - Fall to about 3 °C with climate on; within 5 °C of the outside reading in 11 snapshots with it off.
- `1601:4A34`: motor cooling loop temperature (x 0.1 °C, minus 40)
  - Follows the whole-degree copy on the same module (correlation 0.99 over 86 pairs) and both drive units.

#### 1601, 1691 Vehicle dynamics / parking brake (VDDM)
- `1601:EE20`, `1691:EE20`: motor cooling loop temperature (°C, minus 40)
  - 13 to 36 °C on the long drive of 2026-11-15, and within 1 °C of both drive units in every snapshot.

#### 1631, 1637 Drive units (BCM, IEM)
- `1631:EE9A`, `1637:EE9A`: cooling loop temperature at the drive unit (°C, minus 40)
  - Front and rear agree (correlation 0.95 over 207 pairs).
- `1631:E305`, `1637:E305`: temperature inside the drive unit (°C, minus 50)
  - Within 2 °C of the coolant at light load; climbs up to 11 °C above it within seconds under load (four drive logs).

#### 1635 HV battery (BECM)
- `1635:4804`: battery cooling loop temperature (°C, minus 50)
  - Within 2.5 °C of the pack when parked; swings between 4 and 27 °C on drives while the pack hardly moves.

**New Provisional: speeds, pressures and copies found in earlier recordings**

Found on 2026-12-25 by comparing uncatalogued values with known ones across every drive log and snapshot. No marked test yet.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:D39F` bytes 16-17: charger DC voltage, another copy (x 0.1 V)
  - Within 1.2 V of the confirmed copy in 47 snapshots. It read 26 V in the three with the high-voltage system off, while the pack stayed above 390 V.
  - Rest of the reply: not decoded.
- `1601:D3A3` bytes 8-15: four speeds, probably one per wheel (x 0.0140625 km/h)
  - Each is within 0.12 km/h of the car's speed in the median (124 steady reads on 5 days). The first two differ by the same amount as the last two (correlation 0.96 over 351 reads), as left and right wheels would. The order is not known.
  - Rest of the reply: not decoded.
- `1601:E406`: vehicle speed, whole km/h
  - 0.4 km/h below the confirmed speed in the median, as rounding down gives (185 steady reads on 10 days).
- `1601:E467`, `1601:E468`: vehicle speed, a pair (x 1/128 km/h, 32640 at rest)
  - Medians 0.0 and 0.2 km/h above the confirmed speed (318 and 319 steady reads on 10 days). Why there are two is not known.
- `1601:E47C`: vehicle speed, another copy (x 1/256 km/h)
  - Median difference 0.0 km/h (316 steady reads on 10 days).
- `1601:EE22`: motor cooling loop temperature, another copy (°C, minus 40)
  - The same as the whole-degree reading or 1 above it in all 50 snapshots.
- `1601:EF10`: vehicle speed, whole m/s
  - 0.276 per km/h over 194 reads on 5 days.
- `1601:EF11`: four speeds, whole m/s
  - Equal in 212 of 257 reads and never more than 1 apart.

#### 1631, 1637 Drive units (BCM, IEM)
- `1631:E304`, `1637:E304`: rises with the drive unit's current under power
  - Stays at its rest value on regen. At the rear the middle rise is 20, 51 and 111 counts from light to heavy load, at the front 19, 51 and 87 (3,779 and 988 reads). What it measures is not known.

**Stronger, still Provisional**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:4A31`: heat pump temperature (x 0.1 °C, minus 40)
  - Published as a climate-related value of unknown meaning. Settles near the outside temperature with climate off.
- `1601:4A33`: heat pump temperature, hot side, first of two (x 0.1 °C, minus 40)
  - Published as a climate-related value of unknown meaning. Up to 58 °C with climate on, and it matches the boiling point at the measured refrigerant pressure within about 2 °C between 41 and 55 °C.

**Corrections**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:4A29`: heat pump pressure, high side (kPa)
  - Published with its meaning unknown. That it follows climate stays Confirmed; the pressure reading is Provisional.
  - It fits the boiling curve of the refrigerant R1234yf: within 7 % at rest in 11 snapshots, and with climate running from 1,000 to 1,400 kPa.
- `1601:D901`, `1601:D921`, `1601:D935`, `1601:D989`: follow climate
  - Published as weak wheel speed or yaw candidates.

#### 1635 HV battery (BECM)
- `1635:4946`: not a live temperature
  - It holds one value for hours. Published as a lead that toggles while climate runs.

- `1635:489E`: the discharge power limit falls with cold as well as with charge
  - Published with the cause of its lowest reading open. Over 13,094 readings it falls gradually with both: near 14.5 % charge, 145 kW with the pack at about 4.5 °C and 173.5 kW at about 8.5 °C.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE1C`: AC charge power can go stale
  - When the car ended a charge itself, it held 6,810 W for over three minutes while the wallbox measured 0.2 A. It stays Confirmed.

#### 1A01 Central electronics (CEM)
- `1A01:4026`, `1A01:40CE`: counters that can fall
  - The findings said they only ever rose. Both fell once, by 1 and 2, across the software update on 2026-11-22. They do not count distance: the first rose 84 over 37 km and 5 over the 790 km before.

#### 1A27, 1A28, 1A29 Seats (SMD, SMP, SMB)
- `1A28:41F4`: a temperature, not a sign of someone in the seat
  - The findings listed a single step of it as a weak occupancy guess.
- `1A27:F1F4`, `1A28:F1F4`, `1A29:F1F4`: seat heater output
  - Published as 100 at all three levels. It is not fixed: at level 3 for 10 minutes twice, both front seats held 100 for 5.5 and 2.5 minutes and then ran mostly between about 40 and 75. The rear seats held 100 through the first load and dropped twice in the second, once to 0, before returning to 100.

**Tyre pressure sensors, by radio**

- The four wheel sensors were received and decoded with a USB radio receiver in the car on two drives on 2026-12-23. This is the sensors' own radio signal, not a diagnostic reading.
  - `1A01:281F` is confirmed as the four sensor IDs: all four were received from this car's wheels. The values are not published.
  - Pressure is one byte x 1.373 kPa, the same step the app uses. The checksum was right on all 141 complete frames.
  - The two sensors heard best sent every 16 to 17 seconds while driving. Which ID belongs to which wheel is not established.
  - Sellers list Schrader 8889081697 (also 80002489 or 6600145881, replacement type 3162) for the Polestar 4. It has not been read off a sensor here, and the radio format is closer to a published VDO one, so the maker is not confirmed.
  - The frame layout is in the findings.
- Tyre pressure on the diagnostic side is still not found: none of the 249 DIDs watched on the two drives matched the radio pressures. On 2026-12-24 four modules (`1011`, `1023`, `1201`, `1A01`, 746 DIDs) were read in full on three drives, and no value there fits the pressures either. `1A01:45B2`, `45C9`, `45CE` and `460C` refuse to answer even at speed.

**Fault codes**

- First full read of the car: 40 modules list 4,741 codes, and nearly all of them read "check not run". `1012`, `1202`, `1251`, `1691` and `1B61` do not answer the request.
- The driver assistance camera computer (`1301`) had seven codes confirmed and failing at the time. The car was locked and empty, and one of the seven was already failing and two more already confirmed on 2026-11-14, so this is not evidence of a real fault.
- The battery module supports the two codes per Polestar bulletin TJ 37772 (replacement of the combined charger unit). Neither is set. The full list is in the findings.
- A code's freeze frame holds the car's clock and the odometer, so the moment it was set can be worked out. Three codes were set by steps of the day test itself: 0D9000 and 0E9800 on `1650` and E81593 on `1601`.
- 836 of the supported codes fall in the ranges the SAE J2012 standard defines. `catalogue/dtc.yaml` now gives the generic description of 832 of them.

**Battery heating and cooling, estimated**

- The pack weighs 581 kg per [Polestar's life cycle report](https://www.polestar.com/dato-assets/11286/1752758962-polestar-4_lca_report_my26_20250611.pdf). With an assumed heat capacity that is 0.41 to 0.60 MJ per °C.
- On 2026-11-15 the car put about 1.5 to 2.3 kW of heat into the pack before a DC stop and took about the same out after it. Its coldest and warmest sensors were 6 to 7.5 °C apart in both.

**Leads**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3CF`, `1601:E3D1`: a mirrored pair that follows speed
  - They add up to 32767. One falls and the other rises by 150 from 14 to 122 km/h.
- `1601:E4CA` to `1601:E4CE` bytes 1-2 and 5-6: speed (x 1/128 km/h)
  - Correlation 0.99 with the confirmed speed on 5 days.
  - Rest of `E4CA` to `E4CE`: not decoded.
- `1601:EE24`: follows the motor cooling loop, 1 to 5 °C colder
  - 50 snapshots on 10 days.

#### 1635 HV battery (BECM)
- `1635:4975`, `1635:497B`: read the same as the confirmed `1635:4974` and `1635:497A` in all 41 snapshots

#### 1A01 Central electronics (CEM)
- `1A01:40CD`: follows the 12 V supply, about 40 counts per volt
  - Correlation 0.997 over 116 snapshots on 12 days, 12.1 to 15.1 V.

**Not found**

- The distance to the next service. The app's figure and the odometer added up to 29,000 km at every reading from 2026-12-16 to 2026-12-23, but no saved reading holds the distance or the 29,000 km.
- A service date. No reading holds the due date as a date.

## 2026.12.22 - Selected gear, gear stalk, wiper setting, accelerator pedal and steering feel confirmed; tow mode; battery energy counters and energy left

Marked tests from the driver's seat confirmed the selected gear, the gear stalk, the wiper setting and two signals first found by [Voytech00](https://github.com/Voytech00) on a US-spec car ([issue #2](https://github.com/kylegordon/polestar4-doip/issues/2)). The Provisional battery, voltage and gear direction values were found by comparing earlier snapshots and logs (2026-11-11 to 2026-12-20) with confirmed ones and have had no marked test yet.

**Now Confirmed**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:D3A5` byte 2: accelerator pedal, %
  - Two marked slow presses to the floor in P: 0 to 100 and back to 0 each time, through every step between.
  - Rest of the reply: bytes 0 and 1 each rise with the pedal (20 to 225 and 7 to 90, not catalogued); byte 3 is a finer step of byte 2; byte 4 not decoded.
- `1601:E4A9`: selected gear (0 P, 1 R, 2 N, 3 D)
  - Followed every shift over two marked rounds of R, N, D and P with the brake held, and read N both times the car was in tow mode.
  - Earlier recordings agree: R in both snapshots taken while reversing on 2026-11-14, and D for almost two and a half hours of logged driving.
- `1601:D94E` byte 0, `1601:6310` byte 0: selected gear, two more copies
  - The same values at the same steps.
  - Rest of the reply: byte 1 of each read 00 throughout, not decoded.

#### 1633 Gear stalk (EGSM)
- `1633:D914`, `1633:D915`, `1633:D919`: gear stalk push (01 idle, 02 towards R, 04 towards N or D)
  - The matching value at each push over two marked rounds of R, N, D and P.
- `1633:DA03`: gear stalk push, another channel (01 idle, 02 towards R, 03 towards N or D)
  - The same pushes. Earlier notes took it for a hold gesture; it also answers short pushes.

#### 1670, 1676 Power steering (PSCM, ?)
- `1670:330A`, `1676:330A`: steering feel setting (04 Firm, 05 Standard, 06 Light)
  - Set to Light, Firm and Standard twice, in D and stationary: both modules changed to the matching value within a second of each other every time.
  - 07 (Pilot Assist active on the US car) appeared four times on drives here on 2026-12-22, a day the owner used Pilot Assist; the times were not marked.
  - Corrects the 2026-11-20 result that no value changed for this setting in the modules then watched.

#### 1A01 Central electronics (CEM)
- `1A01:4218`: wiper setting (00 Off, 40 Auto, 60 1x, 80 3x; 20 while the wiper button is pressed)
  - Two marked rounds from Off up to 3x and back gave the same value at every step, and two short button presses each read 20 and went back.
  - Four earlier spells of 20 (2026-11-13, 2026-11-15 and twice on 2026-11-20) lasted 3 s or less.
  - Replaces the 2026-11-13 note that took it for an unnamed switch or mode.

**Stronger, still Provisional**

#### All modules Power mode
- `DD0A` on most modules: a new state, 0b, is tow mode
  - Went to 0b when tow mode was switched on and back to 02 when it was ended with the hazard button, in both of two marked passes; five modules were read during the first and all showed it. The signal as a whole stays Provisional because the step from 01 to 02 is still not explained.
  - The car offers one mode, flatbed only. The parking brake stayed on until N was selected, then released. When tow mode was ended in N, the brake stayed off until P was pressed.

**New Provisional**

#### 1601, 1691 Vehicle dynamics / parking brake (VDDM)
- `1601:E30F`: gear direction (01 forward, 02 reverse, 03 neither)
  - 01 in all 7 snapshots in D, 02 in both in R, and 03 in all 36 in P and the one in N. The two in R are from one reversing session.
  - In the drive logs it changed six times, each at a shift between P and D.
- `1601:E3A0`, `1691:E3A0`: charger DC voltage, second copy (x 0.1 V)
  - Within 0.9 V of the charger's own reading in all 18 snapshots with both on the first and 11 on the second, including the one with the high-voltage system off (26 V).
- `1601:E3A1`, `1691:E3A1`: HV pack voltage (x 0.01 V, in 0.25 V steps)
  - Within 0.9 V of the confirmed second pack voltage reading in 23 snapshots on the first and 10 on the second.
- `1601:E4A2`, `1691:E4A2`: energy left in the HV battery (x 5 Wh)
  - Equal to the battery module's own figure within 45 Wh in the 8 snapshots that can be compared, and not capped: 79.2 kWh at 85 % displayed, 10.0 kWh at 11 %.
  - Fell 2,500 Wh over a 2026-11-14 drive on which the battery's energy counters show 2,479 Wh used.

#### 1635 HV battery (BECM)
- `1635:0300`: accumulated energy out of the HV battery (Wh)
  - Never falls. Between snapshots it rises with the confirmed discharge counter by 384 to 464 Wh per Ah, which is the pack voltage (387 to 457 V over the same snapshots).
  - Read 6,589 kWh on 2026-12-20. Energy recovered by braking is not subtracted.
- `1635:0343`: accumulated energy into the HV battery (Wh)
  - Stood still while the car only discharged. Over four charging steps on 2026-12-16 it rose by 401 to 409 Wh per Ah of the confirmed charge counter, with the pack at 406 to 409 V.
  - It also rose 879 Wh over a drive on 2026-11-22 while the confirmed charge counter, which counts plug charging only, did not move: energy recovered by braking is included.
  - Read 6,740 kWh on 2026-12-20.
- `1635:2047` bytes 0-1: highest cell charge level (x 0.1 %)
  - The confirmed highest cell value rounded to a tenth, in all 28 snapshots that read both, 14.2 to 86.5 %.
  - Rest of the reply: bytes 2-3 repeat the low half of the energy-in counter (28 of 28); bytes 4-5 not decoded.
- `1635:2048`: lowest cell charge level (x 0.1 %)
  - The confirmed lowest cell value rounded to a tenth, in all 28 snapshots.
- `1635:495E`: highest cell charge level, second copy
  - Equal to the confirmed value to the last digit in 32 of 40 snapshots on 10 days, and within 0.008 % in the others.
- `1635:495F`: lowest cell charge level, second copy
  - Equal in 32 of 40 snapshots, and within 0.008 % in the others.
- `1635:4960`: average cell charge level, second copy
  - Equal in 32 of 40 snapshots, and within 0.006 % in the others.
- `1635:49F6`: charge needed to fill the HV battery (raw count)
  - Fell by 20, 25, 24 and 58 over four charging steps on 2026-12-16 while the confirmed state of charge rose 0.40, 0.50, 0.49 and 1.17 %: about 50 counts per 1 %.
- `1635:49F7`: charge left in the HV battery (raw count)
  - Rose by 20, 25, 23 and 59 over the same steps.
  - Corrects the earlier note that the two always add up to about 4460: the sum ranges from 4401 to 4566.
- `1635:4805`: high voltage outside the battery, second reading (x 0.01 V)
  - Within 0.9 V of the confirmed second pack voltage reading in 36 snapshots, 388 to 457 V.
  - Measured outside the battery: in the one snapshot taken with the high-voltage system off (2026-12-10) it read 27.5 V, like the drive units (27 and 39 V) and the charger (26 V), while the pack read 391.8 V.
- `1635:4A23`: energy left in the HV battery (Wh)
  - Rose 399, 500, 476 and 1,172 Wh over the four charging steps, where the energy-in counter rose 394, 493, 479 and 1,157.
  - The reading stops at 65,535 Wh. It is an estimate: parked on 2026-11-11 it fell 726 Wh while about 400 Wh was drawn.
- `1635:EE80`: high voltage outside the battery (x 0.01 V)
  - Within 0.6 V of the confirmed second pack voltage reading in 36 snapshots. Read 0 in the 2026-12-10 snapshot with the high-voltage system off.

**Corrections**

#### 1633 Gear stalk (EGSM)
- `1633:D920`, `1633:DA02`: gear stalk push towards N or D, two more channels (still Provisional)
  - Published as "pushed" and as a hold gesture. In the one test that read them (2026-11-11) the first changed with the now confirmed channels at both pushes caught and the second at one of them, the push from R to N. No push towards R was caught.

**Leads**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E314`, `1601:E316`, `1601:E31D`, `1601:E3C1`, `1601:E3CE`, `1601:E3F7`: one value in P and N, another in D and R
- `1601:EE13` (x 2 V): a high voltage outside the battery, 0.3 to 3.8 V below the charger's DC voltage in 18 snapshots, and 26 V with the high-voltage system off
- `1601:E420` byte 0, `1601:EF07` byte 2: the gear in the upper four bits
  - Rest of the reply: not decoded.

#### 1635 HV battery (BECM)
- `1635:2049` bytes 0-1: a charge level (x 0.1 %) within 0.31 % of the average cell
  - Rest of the reply: bytes 2-3 repeat the low half of the energy-in counter; bytes 4-5 not decoded.
- `1635:2050`: a charge level (x 0.1 %) that reads 1 % low when nearly full and 6 to 7 % low when nearly empty

## 2026.12.21.2 - Wallbox stop and start: pack voltage readings and AC charging values confirmed; face vent tests

Three marked tests on this car. With the car charging at home, the wallbox was stopped three times and started twice from Home Assistant (it also restarted once by itself) while the drive units' and battery module's pack voltage readings and the charger's AC charging values were watched. Every watched value moved at every marked step, which confirms three pack voltage readings and four charger values and shows the order the charger steps through as a charge stops and starts. Earlier the same day the owner moved the passenger door-side vent and the driver door-side vent through marked rounds and switched vent swing on and off twice: that confirms the last face vent position, and with the earlier vent test's records all eight vent motor movement counts, and corrects what the earlier swing observation was. A sweep of all recorded runs with these signals as references found two more charger values: a counter that steps at charge starts and ends, and the length of the last charge. A second wallbox test that evening, three stops and three starts with charges of different lengths between them, confirmed both.

**Now Confirmed**

#### 1631, 1637 Drive units (BCM, IEM)
- `1631:EEB8`, `1637:EEB8`: HV battery voltage at the drive unit (x 0.25 V)
  - Both fell 0.9 to 1.1 V at each of three marked wallbox stops and rose 1.0 to 1.05 V at each of two marked starts, in step with the confirmed pack voltage, against 0.1 to 0.2 V of spread in the 40 s either side.
  - 1095 paired reads with the confirmed pack voltage on the day: r 0.980, slope 0.994.

#### 1635 HV battery (BECM)
- `1635:4803`: HV pack voltage, second reading (x 0.01 V)
  - Fell 0.9 to 1.0 V at each of the three marked stops and rose about 1.0 V at each of the two marked starts, with the confirmed pack voltage.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE28` byte 0: 01 while charging from AC, 00 with no AC at the inlet
  - Left 01 within 1 s of each of the three marked stops and came back 7 to 8 s after each of the two marked starts; passed through 02 for about a second at two of the stops.
  - With the charger stopped and the cable in, the inlet voltage reads under 10 V in all runs, so the stopped value also means no AC at the inlet.
  - Rest of the reply: bytes 1-2 not decoded.
- `1650:EE2A`: 010101 while charging from AC, 000000 with no AC at the inlet
  - Settled at 000000 within 3 s of each marked stop (flicking back to 010101 once on the way) and back to 010101 about 6 s after each marked start.
- `1650:EE2F` byte 0: 01 while charging from AC, 00 with no AC at the inlet
  - 00 within 3 to 4 s of each marked stop, 01 about 6 to 7 s after each marked start.
  - Rest of the reply: byte 1 not decoded.
- `1650:EE30`: the AC charging step (02 charging, 0a stopped)
  - At each marked stop it went 02, 07, 02, 0a within 3 s; at each start 0a, 00, 01 (about 4 s later), 02 (3 to 4 s after that). The same at the restart the wallbox made by itself.
  - 0a was published as "after the cable unlock"; it is the stopped value whether the wallbox or the unlock ends the charge.

#### 1A11 Climate (CCM)
- `1A11:D958` bytes 4-5: movement count of the driver centre vent's left/right motor
  - Read about once a second, it rose by one at 26 of the vent's 27 target changes. Two marked rounds of vent swing: it counted each sweep while swing ran and held once swing was off, until the vents were next moved.
  - Rest of the reply: bytes 0-3 not decoded.
- `1A11:D95A`, `1A11:D962`, `1A11:D964`, `1A11:D966` bytes 4-5: movement counts of the driver centre vent's up/down, the passenger door-side vent's up/down, the passenger centre vent's left/right and its up/down motors
  - In the 2026-12-20 vent test (all four vents fully up, down, left and right, two marked rounds), each rose at every target change seen on its vent: 7 of 7, 7 of 7, 9 of 9 and 7 of 7 (the last one as the vents parked after the rounds).
  - Each rise was by one, except at the first move of the first round, where the last three rose by 3, 4 and 3: the reads were about 7 s apart, so moves in between were not seen.
  - Rest of the reply: bytes 0-3 not decoded.
- `1A11:D95C` bytes 4-5: movement count of the driver door-side vent's left/right motor
  - Rose by one at each of the vent's 25 target changes, most of them the sweeps of the same two rounds of vent swing; it held while swing was off, until the vents were next moved.
  - Rest of the reply: bytes 0-3 not decoded.
- `1A11:D95E` bytes 4-5: movement count of the driver door-side vent's up/down motor
  - Rose by one at each of the vent's 10 target changes, including two marked rounds of fully up and fully down.
  - Rest of the reply: bytes 0-3 not decoded.
- `1A11:D960` bytes 4-5: movement count of the passenger door-side vent's left/right motor
  - Rose by one at each of the vent's 6 target changes, including two marked rounds of fully right and fully left.
  - Rest of the reply: bytes 0-3 not decoded.
- `1A11:D961` byte 1: passenger door-side vent, left/right position (high = left)
  - 4 at fully right and 65 at fully left, at two marked rounds each way (the 2026-12-20 test had only one marked move to the left).
  - Rest of the reply: byte 0 the target position and byte 2 settled or moving, as for the other vents (not catalogued).

**New, Confirmed**

#### 1650 Charger and charge inlet (CDD)
- `1650:EE50`: a count that steps at AC charge starts and ends
  - Rose by one at each of three marked wallbox stops (1 s after) and three marked starts (8 s after, 2 to 3 s after charging began), and at nothing else in the 39-minute test.
  - In all recorded watches it rose by one at all 6 charge starts and 14 of the 18 charge ends read, 2026-11-21 to 2026-12-21, so it is not an exact count of charges.
  - The four ends that did not move it: two with the cable left in (2026-11-21 and 2026-12-19) and two where the cable came out (2026-12-11 and 2026-12-20). No other charger value read at the ends separates them from the rest.
- `1650:EE73`: length of the last charge (x 0.1 h, rounded down)
  - Set at the charge end, in the same second as the last charge's energy and average power. Three marked stops after charges of 119.7, 13.8 and 20.4 minutes gave 19, 2 and 3: whole 6-minute steps.
  - At all 15 charge ends that set it, 2026-12-11 to 2026-12-21, it equals that energy divided by that power in 6-minute steps, up to 64 (6.5 hours). Two charges of under 2 minutes left it at 0.
  - It holds its value through the next charge while the car is being read, and reads 0 after a longer time with no reads.

**Corrections**

#### 1A11 Climate (CCM)
- `1A11:D959`, `1A11:D95D`: it is vent swing, not a side-window preset, that sweeps the driver vents
  - 2026.12.20 put the sweep down to a side-window preset; the setting used then was also vent swing (a fan symbol with left and right arrows).
  - With swing on, the targets switch between two ends about every 9 s (37 and 83 on the centre vent, 22 and 81 on the door-side vent) and the vents follow, so a full sweep there and back takes about 18 s. At 7 s reads the period could not be told.
  - Switched off, each vent goes to one fixed position and settles within about 4 s. Two marked rounds on and off.

**Leads**

#### 1A11 Climate (CCM)
- `1A11:D922` byte 0 read 04, a front climate mode value not seen before
  - Once, in a snapshot straight after the vent swing test; it was not watched, so what set it is not known.

## 2026.12.21 - Pilot Assist, steering feel and more from a second owner's car

[Voytech00](https://github.com/Voytech00), who owns a US-spec car, sent more results from tests on that car in [issue #2](https://github.com/kylegordon/polestar4-doip/issues/2) (software 4.3.0, drives into mid-December 2026). The catalogue is shared by every car, so their tested results are graded here under the same rules as this car's: Pilot Assist is Confirmed from their two marked engagements, and the steering feel setting, the accelerator pedal, three battery health values, and the displayed charge on US-spec cars are Provisional; a right-hand door temperature reading is a lead. Each was also checked against this car's recorded data, which agrees wherever it reaches. A sweep of all recorded data with the new signals as references found more leads.

**New, Confirmed**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3B7`: Pilot Assist state (00 off, 09 requested but not active, 0f active)
  - US car: two engagements and disengagements, and 09 at a request refused for obscured sensors in heavy rain.
  - Here: the same three states on drives on 2026-11-15, 2026-11-19, 2026-12-10 and 2026-12-13, together with the two values below. Pilot Assist was marked back on at 16:44 on 2026-11-15, and the next read (16:46) was 0f.
- `1601:E451`: Pilot Assist active (05 while active)
  - US car: the same two engagements. Here 05 with the state at 0f and 00 with it at 09 or 00 on the same four drive days.
- `1601:E47D`: Pilot Assist requested (01 while the request is on)
  - US car: the same two engagements. Here 01 through each 0f and 09 spell on the same four drive days.

#### 1670, 1676 Power steering (PSCM, ?)
- `1670:D906`, `1676:D906`: Pilot Assist steering (00 while active, ff otherwise)
  - US car: ff to 00 on both modules while active, at the same two engagements.
  - Here: ff to 00 at 16:57:13 on 2026-11-11, 9 s before Pilot Assist was marked on, and back at 17:01:13, 5 s before it was marked off. ff in every snapshot.

**New, Provisional**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:D3A5` byte 2: accelerator pedal, %
  - US car: parked and driving on 2026-12-11; bytes 0-1 little-endian are the raw sensor, about 1812 at rest plus about 215 per %.
  - Here: bytes 0-1 read 1812 in all 52 reads with byte 2 at 0, and byte 2 fits that scale within 2 in 90 % of 162 drive reads. A press and release in Park, twice, would confirm it on this car.
  - Rest of the reply: bytes 0-1 the raw sensor (as above, not catalogued); bytes 3-4 not decoded.

#### 1635 HV battery (BECM)
- `1635:2051`: battery health as a whole percent
  - US car: 97 in every log, with 97 % shown. Here 96 in every snapshot from 2026-11-11 to 2026-12-20.
- `1635:DA03`: battery health as a whole percent, second copy
  - US car: 97, as above. Here 97 in every snapshot over the same dates; this car shows no figure to compare (its Battery Health page was gone from Car Status on 2026-12-22).
- `1635:F4B2`: battery health on US-spec cars (x 100/255)
  - US car: 247 or 248 (96.9 or 97.3 %), flipping by one count between reads, with 97 % shown; two public OBD-on-UDS documents name it as the battery state of health. Not answered on this car.
- `1635:F45B`: displayed state of charge on US-spec cars (x 100/255)
  - US car: matched the shown charge at four readings (for example 67.8 % with 68 % shown). A constant FF on this car, which the catalogue shows as not available.

#### 1670, 1676 Power steering (PSCM, ?)
- `1670:330A`, `1676:330A`: steering feel setting (04 Firm, 05 Standard, 06 Light, 07 while Pilot Assist is active)
  - US car: Standard, Light, Firm and Standard again on 2026-12-15, about 2 minutes each, both modules following every change. The setting can only be changed out of Park.
  - Here: 05 in all 18 snapshots from 2026-11-22 to 2026-12-18; no watch has read it while the setting changed.

**Leads**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:D3A0`, `1601:D94B`, `1601:D94C`, `1601:EFA4`: move with the accelerator pedal
  - The first three change with it far more often than by chance on four or five drive days; four bytes of the last follow its level (rank correlation 0.85, 8 days).
- `1601:E3A6` byte 3: bit 0x02 set 1 to 2 s after a full stop, cleared about 3 s after pulling away (US car)
  - Here 30 of the 31 reads with that bit set were taken stopped.
- `1601:E396`, `1601:E430`, `1601:EE18`, `1601:EE1C`, `1601:EE1D`, `1601:EE1E`, `1601:EE28`, `1601:EE31`, `1601:EE32`, `1601:988A`, `1601:D28C`, `1601:E44F`: switch with climate on and off, parked (US car, one run)
- `1601:E422`, `1601:E425`-`1601:E428`: change with the Pilot Assist values far more often than by chance, on all four drive days.
- `1601:E42D`: 0185 in Performance and 0002 in Range, plus 0800 while accelerating and 2000 while regenerating (US car)
  - Here 0002, 0802 and 2002 fit, but values ending 0085 and 0885 were also read in Range.
- `1601:E4CA`-`1601:E4CE`, `1601:EF17`: a resting value with Pilot Assist not requested and others while it is requested (set speed or gap candidates).

#### 1614 Suspension (SUM)
- `1614:D93A`: level by setting and speed, and raised steps in the cold (US car)
  - Front left, warm: Standard 40 to 50, Nimble 46 to 58, Firm 51 to 101 as speed rises; the rear a few counts lower. All four read 190 for 0.3 to 1.0 s at each pull-away.
  - At about 5 to 35 km/h in the cold, steps of about 52, 63, 74, 85 and 95 that follow the right-hand door temperature reading, the same in every setting. Too few drive reads here hold both to test it.

#### 1631 Front drive motor controller (BCM)
- `1631:E303`: front motor share in Range rises with pedal (US car)
  - Always turning in Performance; in Range on 9 to 26 % of a drive, more with more pedal, and on for 6 to 29 s after leaving Performance.

#### 1635 HV battery (BECM)
- `1635:EE16`, `1635:EE53`: 96, and 97 twice, in every snapshot here (96 and 98 twice on the US car).
- About 88 kWh per 100 % of the displayed charge on one US drive.

#### 1656 Charging-related (?)
- `1656:EE30` bytes 0-1: a steady reading near 2490
  - 2457 to 2505 in 9460 watch reads over 10 days, the same with no cable, at plug-in and while charging at each charge current; the US car reads 2485 to 2502. Not an AC voltage.
  - Rest of the reply: byte 2 read 00.

#### 1701 Brake system (BSCM)
- `1701:FE08` pair 2: comes in only above about 170 on pair 1 in a parked hard press (US car)
  - Rest at about -4 until then, rising to within 1 % of pair 1 at the top of a hard press.

#### 1A01, 1A12 Central electronics and driver door (CEM, DDM)
- `1A01:DD05`, `1A12:DD05`: rise as the right-hand door temperature reading falls
  - Rank correlation -0.98 and -0.95 over 7 days: an outside temperature candidate.

#### 1A12, 1A13 Front doors (DDM, PDM)
- `1A12:4196`, `1A13:4196`: right-hand door temperature reading, raw counts (lower is warmer)
  - US car (left-hand drive, so the passenger door): counts fall as it warms, change while the battery module's outside temperature holds flat, and rise at motorway speed; the left door reads a fixed 4048.
  - Here (right-hand drive, so the driver's door): 1297 to 1646 across 18 snapshots on 8 days, falling as the battery module's outside temperature rose (rank correlation -0.92); the left door read a fixed 4048 to 4053.
  - Both cars' evidence is a correlation with a Provisional reference; the right mirror heater on and off, twice, would test it.

**Not found**

#### Whole car
- One-pedal level and tyre pressures: not found on the US car either, in the known DIDs of 11 and 19 modules.

## 2026.12.20.2 - Reference sweep: second pack voltage and AC charging values

A sweep of every recorded watch and snapshot, taking each signal confirmed or changed in release 2026.12.20 as a reference, found a second high-voltage pack voltage reading on the battery module and four charger values that are set while charging from AC. It also turned up two leads, and a look at the charge inlet light readings suggests one on/off light per byte. Nothing found contradicts a Confirmed signal. The public site gains a Help wanted page listing what is still open.

**New, Provisional**

#### 1635 HV battery (BECM)
- `1635:4803`: HV pack voltage, second reading (x 0.01 V)
  - Read 0.2 to 0.6 V above the confirmed pack voltage in all 37 snapshots that read both (9 days, 388 to 457 V).
  - Matched the drive units' pack voltage reading in 3618 watch reads over 10 days.
  - A level match only; a watch through a charger stop and start would confirm it.

#### 1650 Charger / charge inlet (CDD)
- `1650:EE28` byte 0: 01 while charging from AC
  - 01 in 632 of 635 reads with AC at the inlet and 00 in all 49 without, over 11 days.
  - Changed in the same second as the cable unlock at each of five charge ends; read 02 once while charging.
  - Rest of the reply: bytes 1-2 not decoded.
- `1650:EE2A`: 010101 while charging from AC
  - 010101 in 631 of 633 reads with AC at the inlet and 000000 in 49 of 50 without; the same five charge ends.
- `1650:EE2F` byte 0: 01 while charging from AC
  - 01 in all 630 reads with AC at the inlet and 00 in 49 of 51 without; the same five charge ends.
  - Rest of the reply: byte 1 not decoded.
- `1650:EE30`: 02 while charging from AC
  - 02 in 631 of 633 reads with AC at the inlet; 0a after the cable unlock (48 of 56 without AC); other values a few times.
  - The vehicle-to-load snapshot read other values in three of these four, so they are not a plain "AC present" flag.

**Leads**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:4A28` moves with the climate-rise value
  - Rank correlation 0.92 over 22 days; five more undecoded values on this module follow it less closely (0.84 to 0.89, 11 days). All are slow levels, so a shared drift may explain them.

#### 1650 Charger / charge inlet (CDD)
- `1650:D211` changes 1 to 2 s before the charge cable lock moves
  - At 8 of 9 lock changes over 4 days, and at other times. It looks like an event log.
- `1650:EE32` the charge inlet light, one on/off light per byte
  - Byte 1 is green and byte 2 blue in every reading; teal is both plus byte 0, which is lit only while the charge lid is open. Byte 3 has never been set. No byte has read anything but 00 or 01, so flashing shows only as the value switching about once a second.
  - Whether byte 0 is a third colour, a separate light or a lid flag needs a test at the car.

## 2026.12.20 - Power modes, climate air routing, face vents, mirror defrost and vehicle-to-load

Every module reports one of three power modes. A reanalysis of every recorded watch and snapshot from 2026-11-11 to 2026-12-18, checked against the session marks and Home Assistant's lock history, ties two of the three modes to locking and unlocking. The central module also counts the minutes spent in each mode. Three parked watches through remote climate starts and stops found a dynamics-module reading that steps with the 12 V output, and two more that rise after climate starts. A dynamics-module reading already confirmed to follow climate was renamed to match how it moves.

A vehicle-to-load (V2L) session came first, with a lamp on the inlet adaptor and the owner outside the car. The owner then sat in the parked car and worked through the climate screen while the climate module was watched: front air distribution, max defrost, recirculation, the temperature ends, front and rear modes, and all four electronic face vents, each step at least twice each way where the screen allowed. A mirror defrost test with the body module watched followed. A reanalysis of the logs found that the drive units carry the pack voltage in a second reading that holds with high voltage off.

**New Confirmed**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:413A` parked: 90 within about 1 s of the 12 V output current reading 0, 390 within about 1 s of it coming back
  - Parked on 2026-12-19, with climate switched on and off three times from Home Assistant (a wake and two passes, marked), it fell to 90 within about 1 s of each of the three times the 12 V output current reached 0 (about 5 minutes after each climate stop) and went back to 390 within about 1 s of the two restarts at the climate starts.
  - Power mode was not in that first watch, so a second parked watch later on 2026-12-19 added it. Power mode stayed `01` throughout. The 12 V output current reached 0 about 5 minutes after the climate stop and it fell to 90 1 s later; at the next climate start the current came back and it returned to 390 1 s later.
  - A third parked watch that evening, with the charge cable in but not charging, repeated both with power mode `01`. The 12 V output current reached 0 about 7.5 minutes after a short climate run stopped by itself, and it read 90 in the same second. When the current came back with the next climate start, it was 390 1 s later. The owner took the car before the next fall.
  - Five falls and four rises over the three watches, two of each with power mode watched.
  - Snapshots agree: of the 18 that read it, the 12 V output current and power mode (2026-11-14 to 2026-12-18), 17 read 390 with the current above 0, in all three power modes, and the one at 90 (2026-12-10) had the current at 0.
  - It also reads 530, 670, 700 and 810 with the car on (see Leads).

#### 1650 Charger and charge inlet (CDD)
- `1650:EE18` bytes 0-1: AC voltage at the inlet (0.1 V), charging and vehicle-to-load
  - In the V2L test on 2026-12-20 (adaptor in the inlet powering a lamp, stopped and started from the adaptor's button, marked) it read about 230 V while V2L ran. It went to 0 at both stops, within a second of the AC charge power reading 0, and came back to about 230 V within 6 s of both starts.
  - On AC charges it reads about 223 to 246 V. In the 2026-12-05 current steps it fell as the current rose, in both rounds (about 243 V at 6 A, 232 V at 30 A), while the power moved fivefold: a voltage, not a power.
  - It reads 0 through a DC charge.
  - Rest of the reply: bytes 2-3 not decoded (non-zero for single reads at both V2L stops and on two charge days); bytes 4-5 always zero.

#### 1A01 Central electronics / body (CEM)
- `1A01:4219` mirror defrost on (`80` on, `00` off)
  - On 2026-12-20 it went from `00` to `80` each of the three times the owner turned mirror defrost on from the climate screen, and back to `00` at both clean offs, within a second of both door mirror heaters in the fast watch.
  - It read `00` on every other read from 2026-11-12 to 2026-12-18.
- `1A01:421A` mirror defrost on, second copy (`80` on, `00` off)
  - The same three ons and two offs, in the same second as the reading above; `00` on every other read since 2026-11-12.

#### 1A11 Climate (CCM)
- `1A11:980A` byte 0: passenger-side front air distribution flap position, second reading
  - It followed the passenger flap's actual position at every air distribution change on 2026-12-20, intermediate positions included: face to feet and back, feet to feet and windscreen and back, and max defrost on and off, each twice.
  - Rest of the reply: byte 1 is the driver-side flap, second reading (Confirmed); byte 2 not decoded; byte 3 is the rear air distribution flap, second reading (Confirmed).
- `1A11:980A` byte 1: driver-side front air distribution flap position, second reading
  - It followed the driver flap's actual position at the same steps, twice each way.
  - Rest of the reply: byte 0 is the passenger-side flap, second reading (Confirmed); byte 2 not decoded; byte 3 is the rear air distribution flap, second reading (Confirmed).
- `1A11:980B` byte 1: front air flap moved by recirculation, second reading
  - It read 50 to 51 with recirculation on and 0 with it off (twice each way), and 99 with max defrost and with the front switched off, at the same moments as the actual position.
  - Rest of the reply: bytes 0 and 2-10 not decoded.
- `1A11:D922` byte 0: front climate mode set in the car
  - `01` manual and `0a` auto, switched twice each way; `00` with the front switched off in the car (twice each way, once from auto and once from manual); `09` for max defrost and for max AC (on and off twice each).
  - `00` was also read all through the remote climate starts of 2026-11-21 and 2026-11-22, with climate running, so it means no mode set from the car.
  - Rest of the reply: byte 1 is rear climate on (Confirmed).
- `1A11:D922` byte 1: rear climate on
  - `0c` with the rear on and `00` with it off, twice each way; switching the front off also set it to `00`. Rear auto and manual read the same.
  - Rest of the reply: byte 0 is the front climate mode (Confirmed).
- `1A11:D925` byte 1: front air flap moved by recirculation, actual position
  - It went to 50 to 51 when recirculation was switched on and back to 0 when it was switched off, twice each way. It went to 99 with max defrost (on and off twice) and with the front switched off (twice), and to 50 with max AC.
  - Remote climate starts on 2026-11-22 held it at 25 to 28; the 2026-11-21 start had it at 99 for its last 12 minutes. It also read 99 in 24 of 26 snapshots on 2026-11-14 with the front in auto or manual, and in all seven on 2026-11-11, so 99 does not by itself mean max defrost or front off. Which end lets in outside air is not established.
  - Rest of the reply: byte 0 leads byte 1 while it moves; byte 2 reads `21` settled and `20` moving (not decoded as signals).
- `1A11:D92B` byte 1: driver-side front air distribution flap position, actual
  - Positions held on 2026-12-20: face 69, feet 28, windscreen only 0, max defrost 99. Face to feet and back, feet to windscreen and back, and max defrost on and off, each twice, at the owner's marked steps. It also held 54 once with face and feet, and 14 for a moment with feet and windscreen before the driver's feet outlet went off; auto put it at 14 four times and at 28 once.
  - Switching the driver's feet outlet off moved this flap and not the passenger one, which fixes the side on this right-hand-drive car.
  - Rest of the reply: byte 0 leads byte 1 while it moves; byte 2 reads `21` settled and `20` moving.
- `1A11:D931` byte 1: passenger-side front air distribution flap position, actual
  - Positions held: face 29, feet 73, feet and windscreen 83 (also where auto put it four times), max defrost 0 to 1, the scale running the other way from the driver flap's. The same marked steps, twice each way.
  - Rest of the reply: byte 0 leads byte 1 while it moves; byte 2 reads `21` settled and `20` moving.
- `1A11:D959` byte 1: driver left (centre) face vent, left/right position
  - Set from the touch screen on 2026-12-20 it went to 26 for fully left and 95 for fully right, twice each way.
  - With windscreen air or max defrost on, all four vents went to a fixed parked position (twice each) and came back when face air was chosen again. Auto parked them four times, each time with the flaps at feet and windscreen; at other auto steps they did not move. Max AC moved them to a different set.
  - Placed on the driver centre vent by elimination: the driver presets moved only this and the door-side vent, which was also moved on its own.
  - Rest of the reply: byte 0 is the target, which byte 1 follows within one read; byte 2 reads `21` still and `20` moving.
- `1A11:D95B` byte 1: driver left (centre) face vent, up/down position
  - 15 for fully up and 93 for fully down, twice each way; placed by elimination like the reading above.
  - Rest of the reply: byte 0 target, byte 2 moving flag.
- `1A11:D95D` byte 1: driver right (door-side) face vent, left/right position
  - 4 for fully left and 63 for fully right, three times each way: once moving that vent alone, twice with all four.
  - Rest of the reply: byte 0 target, byte 2 moving flag.
- `1A11:D95F` byte 1: driver right (door-side) face vent, up/down position
  - 15 for fully up and 90 for fully down, three times each way, once moving that vent alone.
  - Rest of the reply: byte 0 target, byte 2 moving flag.
- `1A11:D963` byte 1: passenger left (door-side) face vent, up/down position
  - Here up is high: 93 for fully up and 12 for fully down, twice each way, once moving the door-side vent alone.
  - Rest of the reply: byte 0 target, byte 2 moving flag.
- `1A11:D965` byte 1: passenger right (centre) face vent, left/right position
  - 4 for fully left and 70 for fully right, twice each way. It was only moved with all four vents, so it is placed on the passenger centre vent by elimination.
  - Rest of the reply: byte 0 target, byte 2 moving flag.
- `1A11:D967` byte 1: passenger right (centre) face vent, up/down position
  - Up is high: 97 for fully up and 15 for fully down, twice each way; placed by elimination like the reading above.
  - Rest of the reply: byte 0 target, byte 2 moving flag.

**New, Provisional**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:4A31` rises within about 30 s of a climate start with the car already awake, and in some surges while it runs; falls by 15 to 41 counts from about 10 to 15 s after the stop
  - At the six climate starts with the car already awake (two from the app on 2026-11-22 and four from Home Assistant in three parked watches on 2026-12-19) it rose by 27 to 83 counts. At 1 s reads on 2026-12-19 the rise began 6 to 22 s after the start and peaked 10 to 50 s after it; two of those four fell back by 12 and 22 counts within 15 s.
  - At the four starts on 2026-12-19 the 12 V output current came back 5 to 9 s before climate showed as running, and it has not been seen coming back without a climate start, so the rise could follow either.
  - The two starts that woke the car did not show it: one rose by 35 counts about a minute after the start, the other crept up by 10 counts over 3 minutes with no surge.
  - It also rose mid-run with no start, each time after a short dip: by 78 counts four minutes into the second pass of the first watch on 2026-12-19, a minute before a surge in the confirmed climate-following reading peaked, and by 60 counts in the second watch.
  - After each rise it eased back over minutes with climate still on (589 to 539 over 14 minutes in the third watch).
  - At all six stops with reads after them it fell by 15 to 41 counts within about 30 s, starting 11 to 14 s after the stop where it was read every second, then partly recovered. On 2026-12-19 these falls came minutes before the 12 V output current stopped, so they follow the climate stop.
  - It stays Provisional because dips of that size also come while climate runs (three in the first watch's climate runs on 2026-12-19), only the timing marks the stop, it returns to no set level, and the starts do not separate climate from the 12 V output. Meaning and unit unknown.

#### 1631, 1637 Drive units (BCM, IEM)
- `1631:EEB8`, `1637:EEB8` high-voltage battery voltage at the drive unit, in quarter volts
  - In all 33 snapshots that read it with the confirmed pack voltage (eight days from 2026-11-11 to 2026-12-18, 391.8 to 457.0 V), each count was 0.2494 to 0.2500 V, at the front and the rear.
  - Unlike the drive unit's other high-voltage reading, it holds with the high-voltage system off: at 23:37 on 2026-12-10 both units read 392.0 V with the pack at 391.8 V, while the other reading had fallen to about 27 and 39 V.
  - While driving it moved with that other reading on every watch day from 2026-12-08 to 2026-12-20, and the front and rear units read alike (a median difference of 0 counts on all 11 days; 15 of the 33 snapshots differ by 1 to 3 counts).
  - The fall of about 15 counts during a parked climate run on 2026-12-19, a lead until now, is the pack voltage dropping by about 3.75 V.
  - Provisional: no marked step yet.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE31` charge state: a new value `07`, read once, in a snapshot taken with V2L running
  - Not yet seen at a V2L start or stop.

#### 1A01 Central electronics / body (CEM)
- `1A01:421E` set with mirror defrost (`80` on, `00` off)
  - It followed the same three ons and two offs as the door mirror heaters on 2026-12-20.
  - Provisional: in a snapshot taken with remote climate on, on 2026-11-22 before the 4.3.0 update, it read `80` while both door mirror heaters were off.
- `1A01:430F` bytes 3-5, 12-14 and 24-26: minutes in each power mode
  - Each of these three counters went up by one a minute while the car stayed in one power mode, and held in the other two: bytes 3-5 in `01` (232 to 272 in 39 minutes on 2026-12-16), bytes 12-14 in `02` (5 to 59 in 54 minutes on 2026-11-14; 3 to 35 in 32 minutes on 2026-12-18), bytes 24-26 in `0d` (13 to 41 in 28 minutes on 2026-11-14).
  - They do not count every minute: over 162 minutes on 2026-11-22, with a software update in between, they rose by only 11 in `01` and 10 in `02`.
  - The counters dropped back to low values across some gaps between snapshot days (2026-11-14 to 2026-11-20, 2026-12-05 to 2026-12-10, 2026-12-16 to 2026-12-18) but kept rising across others. What resets them is not established.
  - Rest of the reply: bytes 0-2, 6-11 and 15-23 (six more 3-byte counters) not decoded.
- `1A01:4443` bit `0x40`: set with mirror defrost
  - The same three ons and two offs on 2026-12-20, and the same 2026-11-22 reading as above.
  - Rest of the reply: not decoded (the door bits stay a lead).
- `1A01:4446` bit `0x40`: set with mirror defrost, second copy
  - The same passes and the same 2026-11-22 reading; it also read with this bit set in the 2026-11-10 scan.
  - Rest of the reply: not decoded.

#### 1A11 Climate (CCM)
- `1A11:D958`, `D95A`, `D95C`, `D95E`, `D960`, `D962`, `D964`, `D966` bytes 4-5: face vent movement count
  - Each rises with the moves of the vent reading that follows it: on 2026-12-20 it went up at every target change, with more steps than the changes seen at reads about 7 s apart.
  - The counts rose steadily between 2026-11-10 and 2026-12-20. One session.
  - Rest of `D958` to `D966`: bytes 0-1 not decoded (they differ from day to day); bytes 2-3 always zero.
- `1A11:D961` byte 1: passenger left (door-side) face vent, left/right position
  - Here left is high: 65 for fully left and 4 for fully right. It moved right twice but left only once as a change, because the second "fully left" found it already there.
  - Rest of the reply: byte 0 target, byte 2 moving flag.

**Stronger, still Provisional**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:4A33` rises within a few minutes of a climate start, sometimes again later while it runs; falls slowly after, with no step at the stop
  - It rose at both climate starts on 2026-11-22 and at five in three watches on 2026-12-19, by 45 to 241 counts to a first peak 1.5 to 3.5 minutes after the start. It also rose from 624 to 685 from about 20 s after a sixth start on 2026-12-19, when the second watch was cut short.
  - In three of the six climate runs watched to their stop it rose again later by 28 counts or more while climate ran, and by 10 counts in a fourth (the second pass on 2026-11-22): in the second watch's 20-minute pass it fell to 588, then rose to 726 by the stop, together with a later surge in the confirmed climate-following reading. In the other two (the start that woke the car in the first watch on 2026-12-19, and the first pass on 2026-11-22) it fell steadily after its peak, but both stopped within about 1.5 minutes of the peak, so a later rise could have been missed.
  - In the third watch's run, not watched to its stop, it rose from 517 to 741 within 2 minutes, eased to 685, then rose again by 14 counts within about 3 minutes and held at 695 to 699 until the owner came to the car with climate still on.
  - At 1 s reads on 2026-12-19 there is no step at the stop. At the three stops in the first watch on 2026-12-19 it was already falling and went on falling. At the stop in the second watch it was flat and turned down within about 3 s. On 2026-11-22, read only every 9 s, the faster fall at the first stop and the turn-down at the second both came in the read that spans the stop. The stop can end a rise but returns it to no set level, so it stays Provisional. Meaning and unit unknown.

#### Every module except 1202, 1251, 1656 and 1B61
- `DD0A` power mode
  - It went from `02` to `01` at each marked lock from outside: walking away on 2026-11-11, two walk-aways on 2026-11-20 and a remote lock on 2026-12-11. It did the same within 0 to 6 s of each of the five locks Home Assistant recorded at the end of drives on 2026-12-12, 2026-12-13 and 2026-12-14.
  - A lock from the inside button on 2026-11-14, with the owner in the car, left it at `02`.
  - It went from `01` to `02` at a passive-entry unlock on 2026-11-20, when the owner came back to the car on 2026-11-11 and 2026-11-20, and when the owner sat in on 2026-12-07.
  - Other unlocks left it at `01`: the key card unlock with no door opened on 2026-12-07 and remote unlocks on 2026-12-11 and 2026-12-16. It also read `01` at 19:36 and 19:40 on 2026-12-16, while the car was unlocked with the owner at the charge inlet.
  - Seven watched remote climate starts on 2026-11-22 and overnight charging with the car locked stayed `01`. The four Home Assistant locks recorded while the car was on left it on (`0d`).
  - Many unattended changes have no recorded cause, for example a change to `02` on 2026-12-16 at 20:42, after an unlock that Home Assistant recorded at 20:41 and the session log does not mention.
  - On 2026-12-19, read on the dynamics module only and with no mark at the time, Home Assistant recorded an unlock as the owner came to the car and it stayed `01`. It went to `02` 10 s later, in the same second as our remote climate-off command and with a door open by Home Assistant's next update, so the cause is not separated. It went to `0d` when the car was switched on, 39 s after it went to `02`.
  - Still Provisional: what moves it from `01` to `02` (a door opening or someone sitting in) has not been tested, and on (`0d`) has two marked switch-ons (the drive start on 2026-11-11 and the reverse test on 2026-11-14, with a third on 2026-11-13 between two snapshots) and no marked switch-off.

**Stronger, already Confirmed**

#### 1650 Charger and charge inlet (CDD)
- `1650:EE19` bytes 0-1: charger DC output current: about 0.6 to 2 A while V2L ran, 0 at both stops
  - The lamp's own load was too small to see.
  - Rest of the reply: bytes 2-7 not decoded.
- `1650:EE1C` AC charge power: a fixed 3215 the whole time V2L runs
  - It did not move with the lamp off or on. It read 0 at both V2L stops and 3215 at both starts.
- `1650:EE24` charge cable lock: V2L locks the adaptor 2 to 3 s after power starts (both starts) and unlocks it within a second of the stop button with the car unlocked
  - With the car locked (it had locked itself, with the owner outside), the adaptor stayed locked after the stop until the car was unlocked. It also locked once with no V2L start, between that unlock and the adaptor being pulled out.
- `1650:EE32` charge inlet LEDs: `00000100` is blue; it alternates with off about once a second all the time V2L runs, so the LED flashes
  - The toggling stopped within a second of both V2L stops and resumed within 6 s of both starts. The owner saw the inlet flashing deep blue.

#### 1A11 Climate (CCM)
- `1A11:D927` byte 1, `1A11:D929` byte 1: front temperature flaps reach their ends at LO and HI
  - LO took both to 2 and HI to 97 (the target byte to 0 and 100), twice each way on 2026-12-20.
  - Rest of `D927` and `D929`: byte 0 the moving command, byte 2 `21` settled and `20` moving (not decoded as signals).

**Corrections**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:4A29` rises within about a minute of a climate start, in surges while it runs; falls back within about 20 s of the stop (still Confirmed)
  - Published as rising within about a minute of a climate start and falling back within about 20 s of a stop, from two passes on 2026-11-22.
  - On 2026-12-19 the start and stop timing held at all three starts and stops: at each stop it fell from 460-630 to its resting value (about 360-400) within about 20 s.
  - The correction is to what happens while climate runs: its peaks come in surges (799 two minutes into the first pass, 758 five minutes into the second), and in the first pass it dropped back to rest for about a minute 2.5 minutes before the stop, with climate still on.
  - A second watch later on 2026-12-19 showed the same: 399 to 803 within 2 minutes of the start that also woke the car, back to rest for under a minute six minutes in, then about 500 for nearly 5 minutes, another surge from about twelve minutes in peaking at 767, and 739 to 427 within 16 s of the stop.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE12` is not the AC supply voltage
  - With the V2L adaptor in it read 356 to 368 whether V2L ran or not, apart from short spikes, while the inlet voltage read 230 V. It reads about 232 on AC charges and about 1530 on DC, and is unavailable with nothing plugged in. Renamed for what it shows, a reading that depends on what is plugged in, unit not known. Still Provisional.
- `1650:EE18`: the earlier lead "moves with AC charge power (about 0.54 x it)" was a coincidence at 20 A; it is the inlet voltage (above).

#### 1A11 Climate (CCM)
- `1A11:9804` byte 3: climate running follows climate starting, not the in-car off button
  - Switching the front and rear off in the car (twice on 2026-12-20) left it on, and the blower reading's on flag stayed on too.
  - Rest of the reply: bytes 0-2 and 4-5 not decoded.

**Leads**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:413A` with the car on
  - In watches that also read the rear motor (2026-11-23 to 2026-12-16), every change came with the rear motor turning. It went from 390 to 700 at speed (15 times) and back to 390 as the car slowed.
  - It went from 390 to 670 (once by way of 810) with the rear motor turning, mostly speeding up, and in 15 of those 17 cases came down through 530 to 390 within about 17 s. Rarer steps (530 to 700, 530 to 670) occurred once each.
- `1601:4A28` rises at most climate starts
  - In the first parked watch on 2026-12-19 it rose from 460 to 608 at the climate start that woke the car and from 547 to 590 at the first pass start, with no step at the second.
  - In the third watch it rose from 582 to 690 about 90 s after the start, dipped to 542 four minutes later and settled at 613 to 628 with climate still on.
- `1601:4A30` dips while climate runs
  - It dipped by 35 to 65 counts at all three climate starts on 2026-12-19, and again mid-run in the first pass with no start to explain it. It recovered within a few minutes, after the stop in the wake pass. One session only.
- `1601:4A32` dips while climate runs
  - It dipped by 21 to 43 counts at the same three starts and again, deeper, mid-run in the first pass, recovering the same way. One session only.

#### 1601, 1691 Vehicle dynamics / parking brake (VDDM, ?)
- `1691:E3E9` moved with the rear motor speed for the first time
  - On earlier days it only read its resting value. In a minute of driving on 2026-12-20 it tracked the provisional rear motor speed reading over 25 paired reads, lagging a little while the car slowed hard. One minute on one day.

#### 1635 HV battery (BECM)
- `1635:4027` only rises, about one a day
  - It rose by 39 from 2026-11-11 to 2026-12-20, about one a day on average, at no fixed time (on 2026-12-18 between 17:31 and 17:45).
- `1635:4946` toggles while climate runs
  - On 2026-12-19 it toggled by one count 61 times during the three climate-on periods and only twice outside them, within 3 minutes of the stop that ended the first pass. Its level did not change.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE12` plateau follows what is plugged in
  - About 232 with an AC cable, 1530 on DC, 362 with the V2L adaptor and unavailable with nothing plugged in, with short spikes at V2L starts and stops and at other times. One V2L session.
- Ten more charger values read differently in the one snapshot taken with V2L running than in every earlier snapshot. A watch through a V2L start and stop, with a bigger load, is needed to see which follow it.

#### 1A01 Central electronics / body (CEM)
- `1A01:4027` only rises, about one a day
  - It rose from 459 on 2026-11-20 to 489 on 2026-12-20, about one a day, at no fixed time (on 2026-12-16 between 19:40 and 22:43).
- `1A01:42EF` flicker does not follow rain or speed
  - Parked on 2026-12-19, on a dry evening by the owner's report, it flickered from `000082` to `000282` 124 times in the 55 minutes before the owner came to the car, each time for a second or less, with climate off and then on. Earlier it flickered the same way in rain with the car on, so the flicker does not show a wet screen.
  - Driving with no wiper movement it flickered the same way, 15 to 19 times in each of three 5-minute slots (2026-12-19, and twice on 2026-12-20 under a dry forecast), from a standstill to 113 km/h with no link to speed.
- `1A01:460B` rose by 2 to 3 counts with mirror defrost on and fell at the off
  - Earlier snapshots read it higher with the steering wheel heat on and with the fog lamps on, so it may be a 12 V load reading. One session.
- `1A01:E500` bytes 0-6: odometer and clock stamp of a record
  - Bytes 0-2 matched the car's odometer in km and bytes 3-6 are a stamp in the clock all modules share. Seven different stamps were read, dated 2026-11-12 to 2026-12-18, all while the car was parked and with no tool of ours connected.
  - The two stamps inside Home Assistant's history, on 2026-12-13 and 2026-12-18, both fell about three hours after an overnight charge finished, with the cable still in.
  - Rest of the reply: not decoded.
- `1A01:EFAD` pulses from `0000` to `0004` for about a second
  - 12 to 18 times in each of the same three 5-minute drive slots, at times no closer to the flicker above than chance would give.

#### 1A11 Climate (CCM)
- `1A11:D910` follows the front blower
  - On 2026-12-20 it moved with the blower level at most blower changes, sometimes a read ahead of it, which on 2026-11-22 kept the two from lining up read for read.
- `1A11:D959`, `1A11:D95D`: the side-window preset makes the driver vents swing
  - The driver's "all to side windows" preset made both driver left/right targets alternate between two values (37 and 83, 22 and 81) at every read, in step. The reads were about 7 s apart, so the real swing period is not known. One pass.

**Not found**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:4A34` did not follow climate on 2026-12-19: it crept up by 18 counts over about 40 minutes regardless.
- `1601:4A35` did not follow climate on 2026-12-19: it never changed.

#### 1635 HV battery (BECM)
- `1635:4804` did not follow climate on 2026-12-19: over a wake and two climate passes it moved only between 55 and 59.

#### 1A01 Central electronics / body (CEM)
- `1A01:41F8` read `00` in all 104 snapshots, in every power mode.
- `1A01:4231` read `ff` in all 104 snapshots, in every power mode.
- `1A01:4232` read `00` in all 104 snapshots, in every power mode.

#### 1A11 Climate (CCM)
- Rear climate auto against manual: both read the same in the rear climate byte, and nothing else on the climate module changed at the two rear auto steps.
- Sync and Eco (one press each): no change on the climate module beyond the blower easing down, which it was already doing.
- Mirror defrost: no change on the climate module at any on or off.

#### The 41 modules that answer D134
- `D134` one-byte reading that never changed on the 41 modules that answer it.
  - It read `00` in all 1,461 snapshot and 1,053 watch readings from 2026-11-11 to 2026-12-18: in all three power modes, while charging and during remote climate.

## 2026.12.13 - Charge inlet lights, climate, seat heating, windows and drive units

The parked tests on 2026-12-16 and 2026-12-18 add to the drive and charging records. The review covers 26 recorded days from 2026-11-10 to 2026-12-16, including two days when the laptop recorded pack voltage alongside both drive units' current readings.

**Now Confirmed**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3B5` creep setting in Park
  - Off, on, off gave `02`, `01`, `02` on both 2026-11-14 and 2026-12-16. The confirmation does not extend to Drive.

#### 1614 Suspension (SUM)
- `1614:D90F` suspension feel setting
  - Parked on 2026-12-18, the owner set "Suspension feel" on the screen to Standard, Firm, Standard, Nimble and Standard, twice. It read `00` for Standard, `40` for Firm and `30` for Nimble, each logged 3-7 s before the change was marked.

#### 1635 HV battery (BECM)
- `1635:EE02` 12 V rail, second reading
  - On 2026-12-18, with the car unplugged, remote climate was switched on and off twice from Home Assistant. Both times the 12 V converter in the charger module started at climate-on and stopped about 5 minutes after climate-off. Each time this reading stepped by about 1.3-2.2 V between its level at rest and its level with the converter running, together with the other 12 V readings. It started to move within one polling pass of the converter starting or stopping (about 1 s; the first step was sampled about every 7 s); the rises settled within about 2 s and the falls over about 15-20 s.

#### 1635, 1656 12 V rail (BECM, ?)
- `1635:4947` and `1656:4947` 12 V rail
  - On 2026-12-18, with the car unplugged, remote climate was switched on and off twice from Home Assistant. Both times the 12 V converter in the charger module started at climate-on and stopped about 5 minutes after climate-off. Each time this reading stepped by about 1.3-2.2 V between its level at rest and its level with the converter running, together with the other 12 V readings. It started to move within one polling pass of the converter starting or stopping (about 1 s; the first step was sampled about every 7 s); the rises settled within about 2 s and the falls over about 15-20 s.
  - On the battery module: the owner's meter at the boot socket (not calibrated) read 12.11 V and 14.20 V. This reading was 12.09 V and 13.94 V at those times, so about 0.25 V low with the converter running.
  - On the charging module: against the owner's meter it read 11.98 V at 12.11 V and 14.11 V at 14.20 V.

#### 1656 Charging-related (?)
- `1656:EE13` byte 0: charge pilot duty cycle
  - On 2026-12-05 the wallbox current was stepped 32, 12, 6 and 20 A, then 6, 12, 32 and 20 A. This reading went 53, 19, 9 and 33 %, then 9, 19, 53 and 33 %, the same steps as the charger module's pilot reading, and read 100 % at both charger stops. It had been held at Provisional only while the module's status was unknown; with its 12 V readings confirmed on 2026-12-18, the module is now marked confirmed (what it is remains unknown).
  - Rest of the reply: bytes 1-3 (pilot level, pilot frequency) Provisional; byte 4 not decoded.

#### 1A01 Central electronics / body (CEM)
- `1A01:20A8` driver seat occupied
  - Three changes each way with the owner's position logged, from snapshots on 2026-11-13 and 2026-11-14 (found on 2026-12-15 by rereading the logs).
  - It read empty with the owner in the passenger seat, in the rear left seat and indoors; occupied in the driver seat (2026-11-13) and each time the log has the owner back in the car (2026-11-14).
  - Most of the changes came with a change of the car's power mode, but both values were read in the same power mode, so the mode does not explain it.

#### 1A11 Climate (CCM)
- `1A11:980A` byte 3: rear air distribution flap position, second reading
  - With the front at 18 °C and rear on Auto on 2026-12-16, it went from 96 to 57-58 and back three times. It followed the moving flap rather than jumping to the target.
  - The owner saw the airflow animation appear twice at 21 °C and disappear twice at 20 °C. The front blower stayed at the same level.
  - Rest of the reply: bytes 0-2 not decoded.
- `1A11:980E` byte 0: front blower level
  - It reached 100 twice at speed 9 and settled back at 32 twice at speed 1. Settings 2 to 8 rose in order on one pass only.
  - Rest of the reply: bytes 1-4 not decoded.
- `1A11:D214` remote climate start in the event log
  - With the cable out on 2026-12-16, each of four remote starts put `05` first, 4-8 seconds before the running flag came on. After each stop the newest two entries were `04` and `06` with the same timestamp.
  - That pair also appeared during slow polling with climate off on 2026-11-22. It cannot identify a stop on its own.

#### 1A12 Driver door (right front) (DDM)
- `1A12:4035` byte 0: driver's own window switch
  - Two manual cycles on 2026-12-16 gave `48` down and `24` up in the first byte. Two automatic cycles gave `90` down and `6c` up.
  - The first byte also read `01` and `02` during rear-left switch use. Neither means a driver window request.
  - Rest of the reply: the rear window switches and lock indications on this panel, read across all three bytes, Provisional.
- `1A12:42C5` window closure counter
  - It advanced from 3232 to 3236, once at each closure and not at either of the two full openings.
- `1A12:D008` window motor request
  - The earlier log had only one of each request. On 2026-12-16 manual down and up gave `02` and `01` twice each, automatic down and up `04` and `03` twice each. The automatic request continued after the switch returned to rest.

#### 1A27 Driver seat (SMD)
- `1A27:F1F4` driver seat heater output
  - On 2026-12-16 it rose from 0 to 100 and returned to 0 twice with level 3. It also held at 100 through the short changes between levels 1 and 2.
  - Two remote starts with driver heat at 3 also produced 100, with brief dips through 68 or 72 to zero. It stayed at zero for two starts with driver heat off.

#### 1A27, 1A28 Front seats (SMD, SMP)
- `1A27:983E` and `1A28:983E` front seat heating levels
  - Driver seat: on 2026-12-16 two changes each way between levels 1 and 2 gave `20` and `40`. Two separate level 3 cycles gave `60` and `00` at switch-off.
  - Passenger seat: on 2026-12-16 two changes each way between levels 1 and 2 gave `20` and `40`.

#### 1A28 Passenger seat (SMP)
- `1A28:F1F4` passenger seat heater output, for off and full only
  - On 2026-11-22 it went to full twice and back to zero twice, each at a marked climate start or stop with that seat set to level 3.
  - It held at 100 through the short changes between levels 1 and 2 on 2026-12-16.

#### 1A29 Rear seats (heating, recline) (SMB)
- `1A29:40A3` bytes 2-3 and 8-9: rear backrest recline, left and right
  - On 2026-12-18 each rear backrest went fully back and fully upright twice: left alone, right alone, then both, one after the other. Fully back read 530-531 and upright 18-19, and the seat that was not moved kept its reading.
  - Rest of the reply: bytes 0-1, 4-7 and 10-15 not decoded.
- `1A29:983E` rear seat heating levels, all four settings on each side
  - On 2026-11-22 the left level went to 3 twice and back twice, and the right level the same, each at a marked climate start or stop with that seat set to level 3.
  - On 2026-12-16 each side went from 1 to 2 and back twice, with the other side off. Left gave `20` and `40`, right `04` and `08`.
  - Remote starts with left 1 and right 2 gave `28` twice. Left 2 and right 1 gave `44` twice. At two stops the reading briefly passed through `6c` before zero without a level 3 request.

**New Confirmed**

#### 1656 Charging-related (?)
- `1656:D110` second 12 V reading
  - On 2026-12-18, with the car unplugged, remote climate was switched on and off twice from Home Assistant. Both times the 12 V converter in the charger module started at climate-on and stopped about 5 minutes after climate-off. Each time this reading stepped by about 1.3-2.2 V between its level at rest and its level with the converter running, together with the other 12 V readings. It started to move within one polling pass of the converter starting or stopping (about 1 s; the first step was sampled about every 7 s); the rises settled within about 2 s and the falls over about 15-20 s.
  - It follows the module's rail reading (correlation 0.983 over 13,657 pairs), typically about 0.1 V higher. The correlation with pack current was only 0.37.
  - Against the owner's meter it read 12.08 V at 12.11 V and 14.15 V at 14.20 V.

#### 1A01 Central electronics / body (CEM)
- `1A01:402A` 12 V supply, in 0.1 V steps
  - On 2026-12-18, with the car unplugged, remote climate was switched on and off twice from Home Assistant. Both times the 12 V converter in the charger module started at climate-on and stopped about 5 minutes after climate-off. Each time this reading stepped by about 1.3-2.2 V between its level at rest and its level with the converter running, together with the other 12 V readings. It started to move within one polling pass of the converter starting or stopping (about 1 s; the first step was sampled about every 7 s); the rises settled within about 2 s and the falls over about 15-20 s.
  - It read 12.0-12.1 V when the owner's meter at the boot socket read 12.11 V, and 14.1-14.2 V when the meter read 14.20 V. In 22 of the 23 earlier snapshots that also read the battery module's 12 V rail, it read between 0.01 V below and 0.26 V above it; the other, just after the 2026-11-22 software update, read 12.6 V against 14.0 V.
  - The same module's general supply reading stayed within one 0.1 V step of it in every pass. That general reading also followed the steps on the gateway module, but the other modules that carry it were not watched, so it stays Provisional.
  - Correction: an earlier note took it for a copy of the module temperature.

#### 1A29 Rear seats (heating, recline) (SMB)
- `1A29:F1F4` bytes 0 and 1: rear seat heater outputs
  - Two level 3 cycles per side on 2026-11-22 showed 100 in the first byte for left and the second for right, back to zero at switch-off. There were brief drops to zero during heating.
  - On 2026-12-16 the active side held at 100 through levels 1 and 2 while the other stayed at zero.
  - With both sides selected remotely, both reached 100 on all four starts. One side could drop to zero while the selected levels held.

**New, Provisional**

#### 1631, 1637 Drive units (BCM, IEM)
- `1631:E300` and `1637:E300` high voltage at the drive unit
  - At 0.25 V per count it matches the pack voltage in all 23 snapshots taken with the high-voltage system on, over five days and 416-457 V; the rear value reads about 1 % lower than the front.
  - With high voltage off it collapses while the pack voltage stays up: 27 V front and 39 V rear against 392 V at the pack in one snapshot.
  - One marked round on 2026-11-11, front value only: it fell 8 minutes after the owner walked away with the key and came back 45 s after the owner returned.

#### 1631 Front drive motor controller (BCM)
- `1631:E301` value that moves with the pack current while the front motor turns
  - About `0x2000` at rest; away from it in about 13 % of drive reads, and on the fast watches only while the front motor turned (434 of 437 such reads, the rest during change-over).
  - Pack current fits about 0.1 A per count of this value plus about 0.1 A per count of the rear inverter's matching value: 99 % of the variation explained over 3818 reads on the fast watches, against 90 % with the rear alone.
  - On five earlier drive days its share per count was near the rear one's, 0.08-0.12 A.
- `1631:E308` follows the front unit's current reading
  - On nine days with at least 30 pairs, the correlation was 0.72-0.86. Dividing by motor speed improved the fit on eight days but weakened it on 2026-11-23.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:E308` follows the rear current reading divided by rear motor speed
  - Across 4,082 passes above 500 forward speed counts, the correlation was 0.985-0.993 on each of ten days, against 0.82-0.92 for current alone. This does not establish a unit.

**Stronger, still Provisional**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3E9` rear motor speed
  - It followed the mean of the rear wheel speeds over 10,776 paired readings (correlation 0.9999). This does not establish the motor speed unit independently.

#### 1614 Suspension (SUM)
- `1614:D92D` bytes 0-1: road speed and longitudinal acceleration
  - Byte 0 followed speed in metres per second over 8,319 pairs on 14 days (slope 0.996, correlation 0.9994). Signed byte 1 followed longitudinal acceleration over 6,832 pairs (correlation 0.824).
  - Rest of the reply: byte 2 (yaw rate) Confirmed.

#### 1631 Front drive motor controller (BCM)
- `1631:E307` front drive unit active
  - At two stops in D in Range (48 s and 35 s, brake held), it went inactive 4-6 s after stopping and active again within 2 s of brake release, at both pull-aways.
  - It went inactive again 19 s after the first pull-away and about 75 s after the second.
  - Over all logged stops of 15 s or more, it went inactive during the stop at all three where it was active on stopping. At one 2026-11-11 stop it went active after stopping and stayed (109 s), with reads about 19 s apart and no brake or drive-mode reads, so the logs cannot say why.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:E301` value that moves with the pack current
  - The first comparison on 2026-12-13 used modelled pack voltage. With measured voltage on 2026-12-15 and 2026-12-16, pack current rose by 0.098 and 0.099 A per combined front and rear count (4,249 and 2,202 passes).
  - Above 200 A, median absolute errors were 5.5 and 4.9 A for current versus 8.1 and 6.0 A for power (174 and 41 passes). Current fits better on both days.

#### 1701 Brake system (BSCM)
- `1701:F442` module supply voltage
  - It follows the battery module's 12 V rail (9,304 pairs, correlation 0.9988). During two unplugged climate cycles with driver heat, the median fell by 17 and 29 mV and recovered. The dip did not repeat in the two cycles without driver heat.

**Corrections**

#### 1015 Park assist and surround-view cameras (WAM)
- `1015:B113` rear-right corner parking distance
  - The module summary missed this Confirmed channel. The marked obstacle passes on 2026-11-14 and 2026-11-20 established it alongside the front-right corner.
- `1015:B120` parking sensor channel: no longer called an extra rear sensor
  - It has read 511 (nothing seen) in every log and snapshot that holds it, so which sensor it is has not been shown.
- `1015:B121` parking sensor channel: no longer called an extra rear sensor
  - The same: 511 in every log and snapshot that holds it.

#### 1301 Mobileye SuperVision driver assistance (ADCU3)
- `1301:5368`, `1301:53EE`, `1301:DBD3` and `1301:EF02` are not hazards: their scan hazard records were false and are cleared
  - Three of the records were written when a careful scan was stopped during its pause, before it had checked the module; no silence was seen. One of those is the build-date value, which had answered normally on earlier scans; that earlier answer counts again.
  - The fourth was written on 2026-11-14 when the whole car went to sleep (nothing on the car answered 28 s later); every read before it in that range was refused cleanly.
  - Cleared by the owner on 2026-12-15 with the new `./p4 clear-hazard` command. The three that have never answered are read on the next scan of their ranges. The two blocked reads on this module are unchanged.
- `1301:EE14` hazard note: the fault-code count after it was wrong
  - The read taken afterwards holds 67 stored fault codes, seven with the confirmed bit set: four not failing at the time and three failing. The text said two confirmed codes.

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E36E` vehicle speed: no longer said to come from a brake controller
  - The module reports parking-brake, wheel-speed, motor-speed and drive-mode values, but nothing read here shows that it measures or drives any of them. It does not give its own name on this car, and its label traces back to this project's first note, not to an outside source.
  - The speed decode is unchanged. Its agreement with the speeds on the front motor controller, the brake system module and the unknown module at 1675 confirms the decodes, but they cannot be shown to be independent (several share one scale and the same low-speed floor), so they count as one source, not as separate witnesses.
- `1601:E37A` displayed state of charge in fine steps: scale corrected to 0.05155 % per count, no offset
  - Against the displayed value in tenths over the 2026-12-11 to 2026-12-13 charge (6.2 to 77.9 %, 1,212 paired readings) the corrected decode is level in every 10 % band; the earlier one (0.0513 per count plus 0.48) read 0.43 high near empty, falling to 0.12 high at 70-80 %.
  - The low-charge figures published in 2026.12.12 become 11.2 % (was 11.6) with the app at 11 %, and 6.1 % (was 6.5) with the app at 6 %.
  - The same scale holds across all five days with fractional display readings (6,013 paired passes).
  - Above 78 % only whole-percent readings exist. Still Provisional.

#### 1601, 1691 Vehicle dynamics / parking brake (VDDM, ?)
- `1601:D928`-`D92C` and `1691:D928`-`D92C` are no longer caution reads
  - The cautions dated from one silence of the module 3 s after the car woke (2026.11.13).
  - Every later read was refused cleanly as not supported, with the module still answering: the last of the five on 2026-11-12, the other four in a paced read on 2026-11-14, and all five at the second address in an ordinary scan on 2026-11-22.
  - Removed by the owner on 2026-12-15; ordinary scans and watches no longer skip them.
- `1601:ED20` and `1691:ED20` identity block: the evidence that both addresses are one unit
  - The earlier text rested this on the stored serial reads, which are masked to zeros on this car. The serial copy inside both identity blocks (this one and its second copy) is the same on both addresses on 2026-11-22 and on no other module.
  - With that: the same DID set (701 of 702), the same part and software numbers, and the same slow-changing state inside each snapshot, including the parking-brake release counter in all eleven snapshots that hold both (to 2026-12-18). Whether one controller or two partitions of one, the reads cannot tell.

#### 1631 Front drive motor controller (BCM)
- `1631:E303` front motor speed
  - The hardware summary now matches the Confirmed signal. The front motor stopped and restarted with drive-mode changes while the rear motor kept turning.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE24` charge cable lock: two intermediate readings in each direction
  - The owner heard a click at both wallbox stops and both resumes on 2026-12-16. The lock passed through `00000001` then `00000002` when unlocking and `00000102` then `00000101` when locking, in that order both times.
- `1650:EE32` charge inlet LEDs: green and solid teal/blue confirmed
  - On 2026-12-16 the owner saw steady green at both wallbox stops and flashing green on both resumes. `00010000` means green on, not a charging pulse: it held steady when stopped and alternated with zero about once a second when flashing.
  - With the cable out on 2026-12-16, the owner saw solid teal/blue at both openings. `01010100` appeared as the lid opened and went back to zero as it closed, twice.
  - The old "lid open" label described the light, not the lid. Twice on 2026-12-11 the light went out after about 3 minutes with the lid still open, once for another 32 minutes.
  - A fourth value was seen once, at a charge pause on 2026-12-13.
- `1650:EE72` average power of the last charge: true only as read at the charge end
  - The average held through every gap of 9 minutes or less between reads (332 gaps).
  - After 11 minutes or more with no reads (15 of 15 times, from 11 minutes to 10 days, eight with a drive in between, seven without) it showed a different value, always a multiple of 16 and not an average, which then stayed, also through the next charge, until that charge ended.
  - What that other value is is not known. Still Confirmed for the value at the charge end.

#### 1675 Unknown (?)
- `1675:D901` part number: no longer taken to mean an inertial sensor
  - The part in it is not the unit's own core or delivery part. 45 of the module's 58 DIDs are also on the brake system module, including five rare ones, the brake pressure words and the wheel-speed block, and none of its DIDs looked like an inertial reading in about 30 reads at a standstill, which is weak evidence: most drives watched only the wheel speeds, the pressure words and the speed.
  - Brake-family software; what the unit is, is not known. The used-part listing stays a lead.

#### 1701 Brake system (BSCM)
- `1701:FE08` brake pressure words: two pairs, not four wheels
  - The second word reads the first + about 8 (mostly 7 to 9), and the fourth the third + about 9 (mostly 7 to 11), across the pressure range.
  - The second pair stays near its released level in most braking and rises far less than the first while moving (up to about 70 counts with the first pair at 400). Its large rises are all in presses at a standstill or with no speed logged. What that pair measures is not known.
  - The names no longer say per-wheel or front; the grades are unchanged.

#### 1A01 Central electronics / body (CEM)
- `1A01:41E9` washer request B: pulses during washer use, not one per press
  - It pulses in the same second as washer request A each time; the same counts apply.
- `1A01:420A` washer request A: pulses during washer use, not one per press
  - Three pulses for two presses on 2026-11-20 (the extra one on the press where the pump sprayed twice) and five within 7 s for one held press on 2026-11-13. None on plain wipes, which is what the Confirmed rating covers.
- `1A01:421C` rear fog lamps: back to Confirmed, now with its own records
  - The earlier records held one on and one off (2026-11-14), so it was set to Provisional on 2026-12-15.
  - On 2026-12-18, with dipped beams on, the owner switched the rear fog on, off, on and off. It read `0000ffff` on and `00000000` off each time, a few seconds before each change was marked.

#### 1A11 Climate (CCM)
- `1A11:9809` byte 2: rear temperature blend flap position, second reading
  - Previously called the target. During movement on 2026-11-14 and 2026-12-16 it was closer to the position than the first byte of the flap reading in 204 of 212 same-second comparisons where those bytes differed.
  - Rest of the reply: bytes 0-1 and 3 not decoded.

#### 1B61 Unknown (?)
- `1B61:F120` holds a part number, not the text published
  - Its bytes are digits in the same layout as every other module's part number; its first four bytes shown as text had been published as a four-character code.

**Leads**

#### 1701 Brake system (BSCM)
- `1701:D946` is not shown to rise with pedal force
  - Against pedal travel it agrees on two days and weakly on a third (148 readings); six more days have too few readings to judge (4 to 25 each).

#### 1A01 Central electronics / body (CEM)
- `1A01:4222` byte 2 follows the rear fog lamps
  - It went from `00` to `ff` with each rear fog switch-on on 2026-12-18 and back with each switch-off (two rounds). The welcome light bytes did not change.
  - Rest of the reply: bytes 3-5 (welcome lights) Confirmed; bytes 0-1 not decoded.
- `1A01:42EF` may report rain on the windscreen
  - It read `000082` in all 103 earlier snapshots. On 2026-12-18, with rain on the windscreen and the car on, it flickered to `000282` seven times in about 30 s, with the wipers off and no swipe. One evening only.
  - A snapshot of the wet screen just before a single wiper swipe read `000082`, and one straight after the swipe read `000282`, so the flicker is not yet tied to the screen being wet.

**Not found**
- Ambient lighting brightness and theme: no reading found that follows either.
  - On 2026-12-18 the owner changed the theme and back. Every known DID on nine modules (infotainment, central, climate, the four doors, tailgate and interior lighting) was read at each step. Twelve read the same at both readings of the first theme and differently at the other: ten are small drift, and two flags changed once each way (a central module byte at a moment the owner got out of the car, and a passenger door flag), which one round cannot tie to the theme.
  - Brightness went from about 40 % to maximum and minimum on the same modules, then minimum, maximum and minimum again with every known DID on every module read. Forty-five DIDs read the same at both minimums and differently at maximum: counters, small analogue drift, brake-system values that change all the time, a rear door flag that flipped several times a second in an earlier watch, door values that did not step with the slider in the first round, and headlamp and airbag-module values that were read only in the full reads.
- Charge target: none of the 5,303 known DIDs on any module follows it (every answering DID except nine head-up display reads, which full reads skip as caution reads).
  - On 2026-12-16 the target was set from Home Assistant to 90, 80, 90 and 80 %, with the car confirming each step through the app, and every known DID was read after each step. No DID matched in both 90 % reads and both 80 % reads while differing between the two levels.
  - A scheduled AC charge started between the first two steps. Among the three reads taken while charging, the few values that differed are the charge inlet lights timing out, or values that also change often during drives and on other days.
  - A fifth full read at 100 % (set in the app later that evening) found 374 values that differed from all four earlier reads. Each one either varies on other days at the same target, read the same value before, or counts up over time. The climate byte that read 100 is one of these: it read 100 during the 2026-12-05 climate tests too, and has ranged from 59 to 100.
  - The 33 DIDs that had refused because conditions were wrong were tried again while charging at 100 %; 32 still refused and the one that answered is a counter. Every answering module has had its full range read.
  - The vehicle dynamics module byte that has read 80 in every record since 2026-11-12 stayed at 80 with the target at 90, and again with it at 100 (set in the app later that evening), so it is not the target.

## 2026.12.12 - Displayed state of charge and charge energy confirmed

From the 2026-12-11 evening drive, the overnight AC charge, load tests while charging on 2026-12-12 and a sweep of every open caveat against all earlier logs, logged by the in-car laptop and checked against the app's battery level and the wallbox's meter, both as logged by Home Assistant.

**Now Confirmed**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E4A1` displayed state of charge
  - On the drive it fell to 12 and 9 % within a second of the app's battery level, and to 15 % within 12 s.
  - On the charge it rose through nine whole percents between 8 and 22 %, each within 7 s of the app.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE06` 12 V output current (0.1 A)
  - Load tests while charging, marked: climate alone on and off twice moved it about 20 -> 25 -> 20 A, twice.
  - Climate with both front seat heaters and the wheel heater at maximum, twice: 20 -> 44 -> 22 -> 44 -> 21 A. Seat and wheel heaters are 12 V loads.
- `1650:EE09` 12 V output power (W)
  - Moved with the 12 V output current in every step above (279 -> 633 -> 312 -> 628 -> 294 W with the heaters).
  - Within 3 % of the 12 V output current x the 12 V rail voltage with the heaters on, 4-6 % below it with climate alone.
  - Climate alone added only about 75 W here, against 620-1220 W on the high-voltage side.
- `1650:EE17` bytes 0-1: AC charge current
  - The current the car draws, not the wallbox limit.
  - At the 32, 12, 6 and 20 A limits the wallbox measured 30.1-30.9, 10.2-11.3, 6.0-6.1 and 18.1-19.8 A; this signal's ranges overlapped those at every level.
  - Rest of the reply: bytes 2-5 not decoded.
- `1650:EE19` bytes 0-1: charger DC output current
  - Multiplied by pack voltage and summed over the two longest charges, it came within 1 % of the last charge energy.
  - It reads 0.4-0.9 A above the pack's own current reading while charging with climate off.
  - Load test while charging, remote climate on and off twice: it stayed at 9.55-9.72 A while the pack current fell; the difference went 0.79, 2.19, 0.78, 3.54 and 0.67 A. So the difference rises with the car's own DC load: it is mostly load, not a fixed offset.
  - Rest of the reply: bytes 2-7 not decoded (bytes 2-3 usually read within 1-3 counts of bytes 0-1).
- `1650:EE71` lifetime AC charge energy
  - Rose at 0.93 x the wallbox meter, hour by hour through a 14-hour charge.
  - Read the same either side of each pause.
- `1650:EE72` average power of the last charge
  - Updates when a charge ends.
  - Equal to the last charge energy divided by the charge's length, within 1 %, over six charges.
- `1650:EE74` energy of the last charge
  - Updates when a charge ends; 0.93 x the energy the wallbox metered, over six charges.
  - On the two longest charges: about 3 % below the car's own AC input power summed, and about 9 % above the energy that reached the pack, by the pack's charge counter x pack voltage and by pack voltage x current (a gap of about 350 W in both).
  - It matches the charger's DC output current x pack voltage within 1 %: the charger's output energy, before the car's own loads, not the energy stored.

**New, Provisional**

#### 1614 Suspension (SUM)
- `1614:D92D` byte 1, longitudinal acceleration
  - Signed, + = speeding up; about 0.14 m/s² per count, scale approximate.
  - Against acceleration worked out from vehicle speed: r 0.80 at zero lag, over 3517 reads from 26 drive logs on 7 days.
  - Rest of the reply: byte 0 (road speed) Provisional; byte 2 (yaw rate) Confirmed.

**Stronger, still Provisional**

#### 1601 Vehicle dynamics / parking brake (VDDM)
- `1601:E3B5` creep byte
  - In D at a standstill it follows the parking brake within 1 s: 03 released, 02 applied.
  - While driving, mostly 03 below 60 km/h and 02 above 80 km/h; meaning while driving not known.

#### 1631 Front drive motor controller (BCM)
- `1631:E312` rear axle speed on another scale
  - A fixed 0.863 x the rear motor speed at every speed, in Range and Performance, with the front drive on or off.
  - Not the front motor speed. The unit is not known.

#### 1635 HV battery (BECM)
- `1635:49DD` value set at each AC charge start
  - Set within one pass of each charge start, 0 when not charging; it changed mid-charge twice, both at gaps in the reads.
  - Set values fall as the state of charge at the start rises (79-88 at 14-22 %, 36 at 60-68 %, 23 at 81 %): it fits about 100 minus the state of charge. A charge-limit change would test it.

#### 1637 Rear inverter / e-machine (IEM)
- `1637:E301` value that moves with the pack current
  - Fits a current or power (not told apart: pack voltage barely moves), not a torque: on the 2026-12-12 drive, with the front motor stopped, pack current rose about 0.09 A per count, the same in every speed band from 30 to 110 km/h (1052 reads).
  - A torque would need that ratio to grow about 3x over that range.
- `1637:E312` rear axle speed on another scale
  - A fixed 0.887 x the rear motor speed at every speed, in Range and Performance, with the front drive on or off.
  - Not the front motor speed. The unit is not known.

#### 1650 Charger and charge inlet (CDD)
- `1650:EE12` AC supply voltage
  - Reads 232-238 V plugged in, including while the wallbox pauses.
  - Flat at about 1530 through a DC charge while pack voltage rose 415 to 460 V, so not a DC voltage.
- `1650:FD40` follows the 12 V output current
  - Moved with it through both load tests; unit not known.

#### 1A01 Central electronics / body (CEM)
- `1A01:D214` event log
  - Each new diagnostic connection by our own tools adds a 04+05 pair, as do remote locks and key card use.
  - Polling inside one connection adds none. A few other pairs stay unexplained.

#### 1A11 Climate (CCM)
- `1A11:D214` climate module event log
  - The 04/06 entries seen while climate is off are our own reads waking the module: one per watch pass, none while climate is on.

#### 1A12, 1A13, 1A21, 1A22 Doors (DDM, PDM, RLDM, RRDM)
- `1A12`/`1A13`/`1A21`/`1A22:D90C` byte 0: door handle
  - ff is a second locked reading, seen only with a door locked.
  - 02 on the left front door is an unlocked state seen on two days; trigger not known.
  - Rest of the reply: bytes 1-2 not decoded.

#### 1BB3, 1BB4 Headlamps (HCML, HCMR)
- `1BB3`/`1BB4:4368` approach lights, byte 3 = 30
  - Set 1-3 s after each of three logged unlocks, never at three locks.
  - Rest of the reply: byte 0 (headlamp mode bits) Confirmed; bytes 1-2 not decoded.

**Leads (not in the catalogue)**

#### 1650 Charger and charge inlet (CDD)
- `1650:EE18` bytes 0-1 move with AC charge power (about 0.54 x it; 0 on a DC charge).
- `1650:EE1A` reads 10 x the pack voltage (r 1.00).
- `1650:FD42` reads the same as `1650:EE00`.

## 2026.12.11 - The charge cable lock, front motor speed confirmed, and a third drive-unit speed value

From unattended drives on 2026-12-08 to 2026-12-11 logged by the in-car laptop (including Range/Performance switches by hand), checked against every earlier drive log with `./p4 crosscheck`; a session at home with the cable in and out (remote locks and unlocks, wallbox starts and stops, and remote climate, from Home Assistant); and parked snapshots at low charge, compared by hand with earlier reads.

**New, Confirmed**
- `1650:EE24` is the charge cable lock: `00000201` with the cable locked in the inlet, `00000202` when it is not locked or there is no cable. With the cable in it changed at all three locks (one remote lock and two automatic relocks) and all three unlocks, each within 6 s of the door lock; two more lock and unlock cycles with no cable left it unchanged. It was published before as "AC charge state" (Provisional); the `201` read through earlier charges fits the cable being locked in.

**Now Confirmed**
- Front motor speed on `1631` (`E303`): switching from Performance to Range while cruising, twice, took it and the front motor speed `1601:E3E8` to 0 together within 8 s; switching from Range to Performance while moving, twice, took both from 0 to turning within a second of each other. Over the drives it read 0 exactly when `E3E8` did in 1,372 of 1,376 paired reads.
- `1650:EE17` bytes 0-1 step with the wallbox current limit and read 0 when the wallbox stops (three stops and three starts on top of the earlier current-step rounds). What it measures is still not tested.
  - Rest of the reply: bytes 2-5 not decoded.

**New, Provisional**
- `1631:E312` and `1637:E312` (`0x4000` + value) move in proportion to the rear motor speed `1601:E3E9`: about 0.86 x on `1631` and 0.89 x on `1637`, the same fit on two drive days (r 0.996-1.000). What the quantity is is not known.
- `1631:E307` (front drive unit active) reads `09` for about 2 s each time it changes between inactive and active, in both directions (nine times on one day, once before).
- `1650:EE06`, `FD40` and `EE09` rose each time remote climate started and fell each time it stopped, twice, while charging, but their highest values came with no climate, so they follow some wider load. `EE06` times the 12 V rail tracks `EE09`, a lead for the DC-DC converter's 12 V current and power (the converter is in this module per Polestar's documentation).

**Stronger, still Provisional**
- Displayed state of charge (`1601:E4A1`, and the finer `1601:E37A`) was within 1 % of the app at 11 % (11.0 and 11.6 %, battery's own figure `1635:4801` 17.35 %) and read 6.0 with the app at 6 % (battery's own figure 13.58 %). While charging it moves in tenths and drops back to the whole percent after a charge stop (three stops).
- The discharge power limit (`1635:489E`) read 196 kW at 11 % with the pack at 8.5-11 °C, and 138.6 kW at 6 % with the pack at 4-5.5 °C, the lowest yet (earlier lowest 300 kW). Charge and temperature fell together, so which of the two lowers it is not known.
- Rear motor speed on the rear inverter (`1637:E303`) equals `1601:E3E9` on a second drive day (slope 1.000, r 0.999, 733 pairs).

**Leads (not in the catalogue)**
- After an unplug the charge lid (`1A01:EFF5`) closed by itself (seen once; the car relocked around the same time, so it may close with the lock); the button at the lid opens and closes it.

## 2026.12.08 - Wheel corners on the chassis sensor, rear motor speed on the rear inverter

From an unattended commute (December 2026) logged by the in-car laptop, checked against every earlier drive log.

**Now Confirmed**
- `1675:D941`-`D944` are the four wheel speeds left front, right front, left rear, right rear (the order of `1601:E3E4`-`E3E7`). In tight turns on four drive days, with left and right turns on each day, the slowest wheel is the inner rear and the fastest the outer front (110 of 141 one-second samples match both, 17 one of the two); the read order does not explain it.

**New, Provisional**
- Rear motor speed on the rear inverter (`1637:E303`, `0x4000` + speed): the same value as `1601:E3E9` on one drive.
- `1637:E301` moves with the HV pack current on three drive days (about `0x2000` at zero, 5-8 counts per A; what it measures is not known).
- `1631:E307` (front drive unit active) read a third value, `09`, once for about 2 s between active and inactive.

**Stronger, still Provisional**
- Front motor speed on `1631` (`E303`): on the first log with both while moving, it matched the rear inverter's `1637:E303` only while both motors turned and read 0 whenever the front motor speed `1601:E3E8` did and turned only in the one spell when `E3E8` turned. One spell; a Range/Performance switch with both watched would make it Confirmed.

## 2026.12.07 - Module roles brought up to date with the evidence

An audit of every module's role, label and status against all recorded runs (2026-11-10 to today's drive logs), after some role text had fallen behind what the drives and tests showed. The 1631/1637 `E303` ratios come from the leads watches on 2026-11-23 and 2026-12-07 (`1631:E303` and `1637:E303` read in the same pass). A second pass checked every catalogue entry and doc against the recorded runs and the session log; the 2026-12-05 actions were backfilled into the session log from that session's own record (the remote actions and the owner's window test at the car), so its Confirmed entries stand. The DID-transfer ledger was settled from recorded data (`docs/did-ledger.md`) with no car session: it now stands at 8 integrated, 16 ruled out, 3 superseded and 9 needing a session.

**Modules identified**
- `1631` is the front drive motor controller. `E303` carries motor speed (`0x4000` + about 83 counts per km/h, the scale of the front motor speed `1601:E3E8`) in bursts while driving, and on the 2026-11-23 and 2026-12-07 drives it tracks the rear inverter's `1637:E303` at a ratio of about 1.0 (medians 0.998 and 1.000 on the two longer logs, 0.99 on a short one). Catalogued as `front_motor_speed_1631` (P). Brake and parking-brake DIDs refuse here. The BCM label stays as the related-car guess, with a note.
- `1001` is now labelled VGM, Vehicle Gateway Module: its own `FD03` build string starts `GEA2VGMP`, and Polestar TJ 37280 uses VGM for the Polestar 4 gateway. Status confirmed (it is the DoIP entity).
- `1015` is the park assist module (parking sensor distances, `B117` C); the surround-view cameras rest on its own strings and are still untested.

**New, Confirmed**
- Charge pilot duty cycle (`1650:EE13` byte 0): follows the wallbox current limit (about limit / 0.6) through both 2026-12-05 current-step rounds.
  - Rest of the reply: bytes 1-3 (pilot level, pilot frequency) Provisional.
- Steering angle on the power-steering units (`1670`/`1676:3019`, raw counts, about `0x3853` centred, lower = left) and a steering-load byte (`D901`, about `0x60` centred, higher at right lock, lower at left lock): two lock-to-lock rounds each way on 2026-11-20, parked.
- `1601:4A29` rises within about a minute of each remote climate start and falls back within about 20 s of each stop (meaning unknown).
- Matrix headlamp segment brightness (`1BB3`/`1BB4:7022` bytes 0-31, 2 rows of 16 bytes): main beam on and off twice and dipped twice on 2026-11-14.
  - Rest of the reply: bytes 32-83 not decoded.
- Left mirror fold motor current (`1A13:FE0D`), like the right mirror's.

**New, Provisional**
- Front motor speed on `1631` (`E303`), above.
- Charge pilot level and frequency (`EE13` bytes 1-3, on `1650` and `1656`); `1656`'s pilot duty (byte 0).
  - Rest of `1650:EE13`: byte 0 (pilot duty) Confirmed.
  - Rest of `1656:EE13`: byte 4 not decoded.
- Two charge currents on `1650`, both 0.1 A in bytes 0-1: `EE17` steps with the wallbox limit; `EE19` reads 0.4-0.9 A above the pack charge current (what each measures is not tested).
  - Rest of `1650:EE17`: bytes 2-5 not decoded.
  - Rest of `1650:EE19`: bytes 2-7 not decoded.
- `1675:D942`-`D944`: wheel speeds, with `D941`.
- `DD02` is a 12 V supply reading on most modules (0.25 V steps; 0.1 V on `1011`, `1023`, `1A01`, `1A11`).
- `1023` leads: log DIDs that changed in the watch pass after each lock and unlock (`docs/findings.md` 1023).

**Now Confirmed**
- Charging flag `1635:49EF` and its second copy `49E5` (ids now `charging_flag`, `charging_flag_copy`), and `49DD` (nonzero while AC charging; id now `ac_charging_nonzero_49dd`); HV pack voltage `1635:497C`.
- Own-door window switch (`1A13:4036`), front seat heating level (`983E`), rear temperature flap target (`1A11:9809` byte 2).
  - Rest of `1A11:9809`: bytes 0-1 and 3 not decoded.
- OBD speed `F40D` on `1701` and `1675`.
- Rear-right corner parking sensor distance (`1015:B113`), 2026-11-14 and 2026-11-20.
- Approach lights (`1BB3`/`1BB4:4368` byte 3, `20` approach).
  - Rest of the reply: byte 0 (headlamp mode bits) Confirmed; bytes 1-2 not decoded.

**Corrections**
- `1A01:D214`, published as a key card log, is a `1A01` event log: entry pairs are added at key card use and remote locks but also with nobody at the car. Provisional, cause unknown.
- `1670`/`1676:D901` does not peak at every full-lock hold: it rises at right lock and falls at left lock (the 2026-11-20 notes took the right-lock value for both).
- `1675:D941`-`D944` are per-wheel speeds, not a single vehicle speed.
- `1614:D90F` chassis mode is Provisional, not Confirmed.
- `1650:EE31` `01` means cable in but not AC charging (charger stopped, not yet started, charge finished, or a DC charge); `00` no cable is now Confirmed.
- `1301:D910` (Mobileye package name) ends `GAS52_231231_v25h` in every read but one; it changed only with the 4.3.0 install.
- Headlamp output names were reworded in our own words and their ids renamed (`headlamp_mode_bits`, `main_beam_a_level`, `main_beam_b_level`, `indicator_a_level`, `indicator_b_level`); `headlamp_scene` now decodes byte 3 only.
- Odometer `DD01` is not the same on every module: `1213` reads `000000`, `1615` `ffffff`, and `1635` carries a different counter. `1691` answers `DD01` and `DD0A`.
- `1637:EEC4` follows the power state (`3a` parked awake, `3d` car on, `3e` driving), not temperature.
- `1656:D110` is not a plain copy of the 12 V rail: it moves with HV current. The bulletins put the DC-DC converter in the CDD (`1650`).
- `EE13` on `1650` and `1656` is the charge pilot, not a discharge counter like `1635:EE13`.
- 2026.11.14 entry: the driver-door window switch bits in `1A12:4035` are Provisional.
- The `1C01` full scan was on 2026-11-20, not 2026-11-21.
- `1631:E307` (P) is not simply "front motor turning": it also reads `02` at a standstill in Range with no motor speed (2026-11-11, about 110 s stopped; 2026-11-14 in R), while a 2026-11-11 snapshot in R read `01`. Renamed to "front drive unit active" with values inactive/active; what sets it at a standstill is not known.

**Checked, unchanged**
- `1633` (gear stalk) stays unverified: its stalk channels changed in one test only (P).
- `1011`, `1023` and `1301` roles come from their own strings; their status stays unverified until a behaviour test.

## 2026.12.05 - Charger stop/start and current steps, remote commands, horn

A parked session on car release 4.3.0 (checked first; a whole-car snapshot against the 4.3.0 one showed no software changes). Most of it was run remotely: the wallbox stopped, resumed and changed its current limit, and the app sent unlock, lock, light flash, honk, tailgate unlock and climate commands while the car was watched. The owner then opened and closed the tailgate and cycled the rear windows.

**New, Confirmed**
- AC charge power in watts (`1650:EE1C`): followed the wallbox's current limit at 6, 12, 20 and 32 A in two rounds (the second in a different order); the two rounds agree within 0.3 % and each step is within 1-10 % of the wallbox's own power reading.
- Horn sounding (`1A01:41F2`): `00` -> `80` -> `00` at each of two remote honks.

**Now Confirmed**
- Door locks (`4054` front, `4056` rear): two remote unlocks, a remote lock, the car's own relock about 47 s after an unlock with no door opened, and a key unlock and lock.
- Tailgate position (`1A15:D906` bytes 1-2): a second open and close.
  - Rest of the reply: bytes 0 and 3-4 not decoded.
- Rear window closed-stop counter (`42C6`): +1 each time a rear window reached fully closed (four times), never at fully open; renamed from "end-stop counter".

**Corrections**
- `1650:EE31` is the AC charge state (`01` stopped by the charger, `02` paused, `03` charging), not "charge cable present": with the cable in throughout it went `03` -> `01` at each charger stop and back through `02` at each resume. Confirmed (`00`, read with no cable on an earlier day, stays from that one reading).
- Welcome lights (`1A01:4222`) are 6 bytes with the state in bytes 3-5; the old decode compared the whole payload and never matched. A remote light flash (and the tailgate being opened) reads `ffff00`, an unlock or key approach `ffff01`.
  - Rest of the reply: bytes 0-2 not decoded.

**New behaviour**
- Unlocking the car pauses an AC charge: at each of two remote unlocks the charge power (`1650:EE1C`) dropped to 0 W and `EE31` held `02` until the car was locked again (its own relock after about 47 s once, a remote lock once), when charging resumed on its own.

**New detail**
- Rear window switches: `403B` down codes (`02` step 1, `04` step 2; once on each rear door); driver-door panel `4035` rear-window down codes. The rear windows are frameless and drop a little when their door opens (`4048` `2e00` -> `0f00`).
- Charger DC voltage (`1650:EE00`, 0.1 V): reads about 1 % above the pack voltage (P).

**Looked for, not found**
- Remote window control: the app service says it is not supported on this car.
- Steering wheel heat set from the app: three more remote climate starts; `1A01:EE71` did not differ between them in the before/after snapshots.
- A remote tailgate unlock only unlocks it; nothing moves until it is opened by hand.

## 2026.11.25.2 - Evidence audit: 15 signals now Confirmed

Every Provisional signal was checked against the recorded sessions for evidence that already meets the Confirmed rule (the same change at least twice, in both directions, with the action written down). No new car sessions.

**Now Confirmed**
- Brakes: the four `1701:FE08` channels and both pedal sensors (`D905`/`D906`), `1601:E3C7` and the two `1675:FE08` words all rise and fall with three marked presses on 2026-11-20 (what `FE08` channels 3-4 measure is still open).
- Steering angle (`1672:3019`) and yaw rate (`1614:D92D` byte 2): five marked turns on 2026-11-15, left and right.
  - Rest of `1614:D92D`: byte 0 (road speed) Provisional; byte 1 not decoded.
- HV pack current (`1635:4802`): up at each of six remote climate starts, down at each stop (2026-11-22).
- Front-right parking sensor distance (`1015:B117`): on and off five times at a marked obstacle on 2026-11-14, and again twice passing a canister on 2026-11-20. `1015` is now a confirmed module.
- Right mirror fold motor current (`1A12:FE0D`): a burst at each of two folds and two unfolds.
- Seat heating on/off (`FD03` on `1A27`, `1A28`, `1A29`): every seat several times from the app on 2026-11-22, and from the buttons on 2026-11-14.
- `1675` is now a confirmed module (its role is still unknown).

**Corrections**
- `1650:EE24` (`ac_plug_status`): `201` is not "charging". It is also read plugged in without charging and through a DC charge; the labels now just give the raw states.

**Nearly there (one more logged round each)**
- Charging flags and limits on `1635` and `1650`: one owner-logged AC charge with them watched would settle most of them.
- Parking sensors other than `B117`, the gear-stalk pushes, damper commands, creep, tailgate position, rear door locks, rear recline.

## 2026.11.25 - Software update 4.3.0: what changed in the modules

The car installed customer release 4.3.0 over the air on 2026-11-22. Before and after the install every module was snapshotted, and afterwards every module was read again across its whole `0000`-`FFFF` range (parked, 2026-11-22 to 2026-11-25), so the two releases can be compared DID by DID.

**New**
- `1656` now names itself: `F80A` reads `BCC1-B+ChargerCtrl1`, and the module answers 52 DIDs (37 on 4.2.11; the `F4xx`/`F8xx` DIDs that refused before now answer). Its role is still untested, but its own name includes charger control.
- The infotainment's second address `1202` gains `FD55`, whose build fingerprint names Android 15 (`AAG5.251031.001`); the recovery screen showed Android 12 before the update.
- `1001`'s own `FD03` build string starts `GEA2VGMP` (25.66 → 25.67 with the update), which fits Polestar's VGM name for the gateway.
- Two addresses answered for the first time: `1691`, a second address for `1601` (701 of its 702 DIDs, the same parts and software), and `1B61` (29 DIDs, its own part numbers, role unknown). Neither answers the `1FFF` broadcast, so they may have been there on 4.2.11 and missed.
- `1A01` gains `7022`, `C0A3` and `C0A5` (`42ED` also answered, but it may depend on the car's state). `1C01` gains `F18A` (`512013`, as on the front radar), stops answering `EE11`, `EE21` and `EE31`, and its record DIDs `EE15`/`EE17` (and the `EE2x`/`EE3x` copies) change size.
- Software part numbers changed on 23 modules; the only hardware-list part number that changed is `1015`'s delivery assembly (`6608262501 A` → `6608253939 A`). Every other module that answered parked answers the same set of DIDs as before, including the full slow read of the driver-assistance computer `1301` (132 DIDs).

**Hazards**
- The five caution reads on `1601` (`D928`-`D92C`) now also apply to `1691`, its second address. On 4.3.0 `1691` refused all five with no upset, so this is a precaution.

**Looked for, not found**
- New tyre-pressure DIDs: none appeared on any module. The app's tyre pressures still have no match on the diagnostic side.
- `1012` (driver monitoring) did not answer while parked; it will be read on a drive.

## 2026.11.22.2 - 360 cameras on 1015, remote climate and seat heat, Mobileye versions

Unattended in park: climate and seat heat driven from the Polestar app (through Home Assistant) with nobody in the car, a sweep of every readable string the modules return, and a comparison of two whole-car snapshots taken two days apart on the same software (4.2.11).

**New**
- `1015` is most likely the 360 camera and park assist module (from its own strings; not yet tested with the camera view): it lists four surround-view cameras (OmniVision `OX03C10` sensors), holds the parking sensor distances, and runs park-assist software (`PAS_V2.8.2`). Its label WAM is Volvo's abbreviation for Wide Angle vision Module, the 360 side-camera unit in a Volvo technical bulletin ([NHTSA copy](https://static.nhtsa.gov/odi/tsbs/2019/MC-10170176-9999.pdf)).
- Remote climate: `1A11:9804` byte 3 shows climate running (C); `1A11:D214` is a log that gains an entry at each climate start (P); `980E` byte 0 may be the blower level (P).
  - Rest of `1A11:9804`: bytes 0-2 and 4-5 not decoded.
  - Rest of `1A11:980E`: bytes 1-4 not decoded.
- The app's target temperature is applied only when climate starts (C): started at 28 °C both temperature flaps go straight to full hot, at 16 °C they start near cold. Changing it while climate runs does nothing.
- Seat heat from the app is also applied at climate start and dropped when it stops. The app's front-left seat is `1A28` (the passenger seat on this right-hand-drive car), front-right `1A27` (driver), rear-left and rear-right the two halves of `1A29` (twice each).
- Reclassified from earlier sessions (2026-11-20 and 2026-11-21): both steering controllers (`1670`, `1676`) are now catalogued as the two channels of the power steering (same steering angle, same assist load at full lock).
- `1301` (Mobileye SuperVision) version strings: the software package name, the main build `SV52_P417` (SV52 = Mobileye SuperVision) and the boot build. The package name gained a suffix between two days with no car update; it is now read daily.
- `1011` names the downloaded 4.3.0 update package and keeps an update campaign log.

**Corrections**
- `1015` was described as wireless access / digital key (2026.11.11 onwards). Its own strings point to the 360 camera / park assist module; "PAS" most likely means park assist, not passive entry.

**Also from manufacturer bulletins (published by NHTSA, linked in [modules](docs/modules.md#label-sources-manufacturer-bulletins))**
- Polestar's own bulletins call the Polestar 4 gateway VGM, so the VCM label on `1001` may be wrong (correction to the label, not to any signal).
- The CDD label on `1650` means Charger and DCDC Module: per the bulletin it also holds the DC-DC converter.
- A WAM (`1015`) fault can make a full software update fail until the WAM gets its own fix (Polestar 4 TJ 37940).

**Looked for, not found**
- The climate setpoint itself in any `1A11` DID (only its effect on the flaps).
- Steering wheel heat requested from the app: no change on `1A01:EE71` in two attempts.

## 2026.11.22 - Full scans finished, washer and key card, and the app's battery level

Parked sessions on 2026-11-20 and 2026-11-21, one short drive, an unattended overnight scan with an AC charge, and a comparison against ten days of the Polestar app's own readings (battery level, charging, tyres).

**New**
- Every answering module has now been read across its whole `0000`-`FFFF` range (`16A1` never answers), including the driver-assistance computer `1301`, read slowly while parked with no drop-outs (132 DIDs; 5 skipped as possible hazards). Its `EF11` names the boot software for an Infineon AURIX TC39x chip in that unit (`GAS52EVO_BOOT_P417`, August 2025).
- `1A01:420A`/`41E9` are the washer request, not a wiper state (C): one ~1 s pulse per washer press, none on plain wipes.
- `1A01:4222` drives the welcome lights (C): the front badge on one walk-up with the key, the rear lights on the other, about 30 s each, in step with it.
- `1A01:D214` (and `D218`) is a key card reader log (C): one entry pair each time the card is put on the phone pad or taken off.
- `1601:E4A1` / 10 is the battery level the app shows (P, 45 readings, r 0.9994); `1601:E37A` shows the same in finer steps (P).
- `1650:EE12` is the AC supply voltage while charging, in volts (P).
- Over the overnight charge (62-80% shown) the app's battery level was a straight line of the battery pack's own state of charge (`1635:4801`), about 1.16 shown points per pack point (lead; one charge, so the ends of the scale are not known).
- Both steering controllers (`1670`, `1676`) show the assist load (`D901`) peak at full lock: both share the work. `1675:FE08` again followed brake pressure on a drive (r 0.95).
- `1A15:2000`/`2100` hold a small fault-snapshot-style header (clock, odometer, power mode).

**Corrections**
- `1A01:420A`/`41E9`: "wiper state" (2026.11.13) was the washer request.

**Looked for, not found**
- Belts and seat occupancy on `1C01`: its full range is now read (114 DIDs, twice as many), but not yet tested against buckling up.
- Tyre pressures: nothing read so far follows the app's four pressures (229-261 kPa over ten days). Candidates go into the next drive.
- Steering Feel Firm (two rounds each way, 2026-11-20), Hill Descent Control (2026-11-14, partly repeated 2026-11-20) and One Pedal levels (2026-11-14): no DID changed for them in the modules watched.
- Brake pedal position on the CEM (`42D9`, `42FC`): no change with light or firm presses.
- A key distance or UWB range reading: none found on a walk round the car.

**Also seen**
- The car shifted itself to P after about 10 minutes standing in D, in the 2026-11-14 and 2026-11-20 parked sessions.

## 2026.11.19.2 - Sibling cars, radio filings and two module leads

Offline: dismantler listings, FCC filings and Geely-group sources, checked against the recorded runs. A new page, [`docs/siblings.md`](docs/siblings.md), lists the cars that share parts with the Polestar 4 and asks their owners to compare notes.

**New**
- Sibling cars on the same SEA platform: Zeekr 001/007/X, smart #1/#3, Lotus Eletre/Emeya, Volvo EX30. Same part so far: the rear motor (Zeekr 001; the same motor family on the smart #1) and the `1675` part (Zeekr 001).
- `1675` is probably a Bosch chassis sensor, not a brake unit (inference): the part number it reports in `D901` is sold used from a Polestar 4 and a Zeekr 001 as a Bosch sensor, called an acceleration or speed sensor. Its `FE08` follows brake pressure (r 0.988), not deceleration (r -0.26), so `FE08` and `D941` look like signals it receives.
- `1316`/`1317`: a used part with the same part numbers is a Polestar-branded box with a wire antenna and CE, RCM and FCC marks but no FCC ID. A dismantler calls it a tailgate control unit; what it does is still open.
- Key system (FCC filings): the GE1 module in `1023` is Bluetooth LE and its label drawing is headed Lotus; the NFC reader is filed as "Lotus NFC Reader"; the car has six UWB anchors on CAN. The front radar is Bosch's "Front Radar Gen5 Car Plus".

**Corrections**
- `1675` is no longer described as a second brake unit (2026.11.16 and 2026.11.19 entries); the `FE08` brake-pressure match stands, but as a received signal.

**Looked for, not found**
- FCC or other radio IDs in the car's own diagnostic data: none in any recorded read.

## 2026.11.19 - Brake pedal on the CEM, and 1675 reads like a brake unit

Parked: three noted brake press/release rounds and an audio test. Then a 10-minute drive, not narrated. Checked against all earlier watch logs and the 108 snapshots.

**New**
- `1A01:42F6` is the brake pedal (C): `01` while pressed, in step with `1701:2B00` in all three rounds and six presses on the drive. The stop lamps `4223` lit 21 more times on regen with the pedal released; `42F6` stayed `00` every time.
- `1701:2B00` brake pedal switch: now C.
- `1675:D941` is vehicle speed (P), 256 counts per m/s like `1631:D003`. Both `1675:FE08` words track `1701:FE08` channel 1 while braking (r 0.988, P): more support for `1675` being a second brake unit.
- `1212:DD02` is a 12 V supply reading in 0.25 V steps (P).
- The stop lamps stay on about 2 s after the pedal is released while the car is slowing.

**Looked for, not found**
- `1212` (labelled audio amplifier): none of its 21 DIDs changed for audio on, volume, play/pause or an EQ change. The label is still unchecked.

## 2026.11.16 - Reanalysis of every run

Offline: all watch logs (212 files, 2026-11-11 to 2026-11-15) and 108 snapshots re-read together, each published claim checked against the other modules' readings.

**Held up**
- Speed sources agree within 0.3 % (`1631:D003`, `1601:E36E`, the four wheel speeds, `1701`/`1675` `F40D`). Both motors run at 82.8 counts (rpm, P) per km/h of their own axle's wheel speed. Wheel corners hold in both turn directions. `2B11` (+ = speeding up), `E319` (traction never draws negative current), the stop lamps on regen from about 0.6 m/s², `EE13`/`EE14` against the integrated current (`EE13` gross discharge, `EE14` charging only, not regen), `D112` at about 0.08 V on five modules, and the yaw rate in `1614:D92D` (median ratio 1.02 and 0.97 against the rear wheels over 24 10-s and 15 20-s windows; single reads scatter 0.6-1.6).
- The one-unit pairs `1201`/`1202` and `1633`/`1672` share a real serial. `1631`/`1637` and `1670`/`1676` share only a placeholder, which says nothing.

**New**
- `DD00` is a clock in 0.1 s steps, shared by every module; its reads over five days fall on one line against the laptop clock, overnight sleeps included. Module logs stamp entries with it: the door window logs (`1A12`/`1A13:D938` bytes 6-9) and `1316`/`1317:D237`, so their entries can be dated.
- `1670:3019` = `0x3853` - 0.5614 x `1672:3019` (r -0.997, about 230 changes): opposite sign; if `1670` counts 0.1 ° (inference), `1672` is 0.0561 °/count (by eye: 0.0554).
- `1675` may be a second brake unit (weak): its `F40D` speed moves with the car (published as never seen moving), and its `FE08` is a pair of close words like `1701:FE08` channels 1-2, about zero parked with the brake off and `0x113`-`0x1a9` in R or D on one day (four snapshots).

**From issue #2** (thanks to the US owner who worked these out on their own car and shared them)
- Suspension corners, `1614:D902` and `D93A` (P): front left, front right, rear left, rear right. Checked on this car's 2026-11-11 drives: `D902` front minus rear follows the longitudinal acceleration (`2B11`, r 0.87) and left minus right follows yaw x speed (r 0.59), left turns extending the left pair; `D93A` reads in front and rear pairs, the front a count above the rear in Firm.

**Corrections**
- `1316`/`1317:D237` is a heartbeat log (types `05`/`06` every 305 s, `07`/`02`/`04` at power changes), not traffic events. `1316`/`1317` have different software parts (the 2026.11.13 wording said shared). `1A12` no longer calls them side radars.
- `1701:FE08` channels 3-4 read only 3-6 % of channel 1 while braking on drives (the one parked hard press read about 55 %): not a plain rear-axle pressure.
- `1631:E312` runs at about 70 counts per km/h, not the motors' 83, so it is not simply the front motor speed.
- `1676`: the serial it shares with `1670` is a placeholder, so it no longer counts as evidence.

## 2026.11.15.3 - Hardware catalogue

Offline, from the identification reads in the 2026-11-10 to 2026-11-12 full scans.

- New `catalogue/hardware.yaml`: hardware and delivery part numbers for all 43 modules, and the physical components known so far with sources.
- Two pairs of addresses are each one physical unit (same part numbers and the same ECU serial, different software): `1201` infotainment with `1202` camera/vision, and `1633` gear stalk with `1672` steering angle.
- Shared parts: the two seats (`1A27`/`1A28`), the two headlamps, and the `1316`/`1317` pair. Seven door and seat units carry the same F18A code (`100057`), probably one supplier.
- Makers from the owner's manual's radio certification pages: `1023` is the key system's BNCM by Marquardt (model GE1), not the phone charger as we had it; the phone charger is by Changzhou Tenglong; the one certified radar is the F5CP12 front-centre unit, FCC ID NF3-F5CP12 (NF3 is Bosch's FCC grantee code). With only one radar certified, the corner-radar guess for `1316`/`1317` looks weaker.

## 2026.11.15.2 - Motor speed in rpm and the gear ratio

Offline, from the 2026-11-15 drive data and two owner's manuals.

**Signals**
- `1601:E3E8`/`E3E9` read motor speed in rpm (P for the unit). Both motors run at about 82.8 rpm per km/h, so at the published 200 km/h top speed they would reach about 16,570 rpm. The [Polestar 4 UK manual](https://www.polestar.com/uk/manual/polestar-4/2025/article/0ed816eed33d98cac0a8cc377bc12bc7-241d345d2bf41f36c0a8b0973d024aff-8664b2fa77a7e089c0a8296870d1a409) names the rear motor TZ220XSA02; the [Smart #1 manual](https://my.smart.com/wp-content/uploads/2024/06/HX11-Digital-User-Manual-Malaysia-20240607.pdf) (Technical data) gives TZ220XSA01/02 a 16,500 rpm maximum, 200 kW peak and 343 Nm. The two agree within 0.5 %, which fits a top speed set by the motor's limit (inference).

**Leads**
- Overall reduction about 11.6-11.9:1 on 255/50 R20 tyres (no published figure; depends on the loaded tyre radius).
- Polestar describes a clutch that disconnects the front motor for efficiency, which matches the front motor winding down in Range.
- Module `1656` reports `HX1100`; `HX11` is the Smart #1 project code (a shared part, probably).

## 2026.11.15 - Long drive: wheel corners, yaw, drive modes, blind spot, battery capacity, a HUD hazard

A day-long drive (about 600 km, one DC charge) on 2026-11-15 with the scanner running throughout, a passenger calling out events, and short targeted watches.

**New signals**
- Wheel corners, `1601:E3E4`-`E3E7` (C): left front, right front, left rear, right rear. In tight turns both ways the outer front wheel was fastest and the inner rear slowest.
- Range vs Performance (C): in Performance the front motor (`1601:E3E8`) turns all the time; about 9 s after switching to Range it stops and stays stopped while cruising. Two switches each way while driving.
- Blind-spot lights (C): `1A13:4003` left and `1A12:4003` right, matched to cars alongside on each side; `32` lit after dark, `64` in daylight.
- Yaw rate, `1614:D92D` byte 2 (P): signed degrees per second, + = turning left; it matches the yaw worked out from the rear wheel speeds and the 1,713 mm rear track to within about 5 % above 30 km/h. Byte 0 of the same DID is road speed in whole m/s (P).
  - Rest of the reply: byte 1 not decoded.
- `1635:EE14` counts mAh: over a 54 % DC charge it rose by as much as the integrated pack current (130.8 Ah).

**Battery**
- Capacity: 241.4 Ah per 100 % of `4801`, against 242.73 Ah rated: the BMS's own view, not an independent health test.
- DC charge: up to 394 A at 27 %, about 300 A at 50 %, 166 A at 80 % when stopped by hand; the pack warmed from about 21 to 31 °C over the last 45 minutes before the charger (preconditioning), and reached 42 °C.
- Pack resistance falls as it warms: about 52 mΩ below 10 °C, 35 mΩ at 10-20 °C, 31 mΩ at 20-30 °C.
- Dash charge vs `4801`: 100 % shown at 96.1 %, 52 % at 51.4 %, 15 % at about 17.4 %. The dash is a rescaled figure.

**Leads (not in the catalogue)**
- Matrix headlamps in traffic: main beam stays on with one moving shaded block per lamp; full dips came at roundabouts, not with streams of oncoming cars. Polestar quotes 32 pixels per lamp, matching the 32 bytes of `7022`.
- Phantom braking: three moments of brake pressure (`1701:FE08`) with the pedal at rest at motorway speed, each followed by a return to cruising speed; candidates for the system braking by itself, which the owner felt once or twice.
- Pilot Assist on/off was not found; it needs a dedicated test.

**Hazards**
- **Continuous polling of the head-up display (`1251`) while driving makes Pilot Assist show as unavailable** until the reads stop. Three passes; the first also polled `1601:EE27`, the third polled only the HUD and still did it, and `EE27` is read in every drive watch without trouble. Single reads and one pass of all nine DIDs were harmless, a 10-second loop was enough. The nine DIDs are now caution in `catalogue/hazards.yaml`. Not yet tried parked.

**Looked for, not found**
- Tyre pressure: `1A01:42ED`/`42EE` answer while driving but stay flat all day as the tyres warm; `45B2`/`45C9` refuse even while driving.
- Driver attention on `1012` (full scan, no new DIDs; nothing reacted to a yawn, hands off, mirror checks or a head turn). The speed limit shown in the car (not on the HUD DIDs). Live target data on the side radars `1316`/`1317`.

**Corrections**
- `2B11` on `1601` and `1701` is + = speeding up, not + = slowing (positive correlation with the change in speed on three drive days).

## 2026.11.14 - Parking sensors, drive mode, locks, seats, a second Mobileye hazard

A long parked session on 2026-11-14 (P and stationary D, owner at the car), plus offline analysis of earlier Mobileye reads.

**New signals**
- Parking sensor distances, `1015:B112`-`B121` (P): centimetres, matching the screen to within about 3 cm; 511 = nothing seen. Even DIDs are left, odd right: rear corners `B112`/`B113`, rear inner `B114`/`B115`, front corners `B116`/`B117`, front inner `B118`/`B119`; `B120`/`B121` are probably the two extra rear sensors (4 front, 6 rear on this car); they did not trigger, so their side is not yet known. They only report in R or D. They sit on `1015`, probably the keyless module, not a separate parking module.
- Drive mode, `1601:E450` (C): `01` Range, `04` Performance, switched twice each way in P. Setting ESC to Sport also selects Performance, and the front motor then reads engaged (`1631:E307`) even when stationary.
- Creep, `1601:E3B5` (P): `02` off, `01` on in P; `03` seen in D.
- Door locks (P): `4054` on the front doors, `4056` on the rear doors, `02` unlocked, `01` locked; door handles and `D921`/`FE11` follow the lock too.
- Window motor request, `D008` on the front doors (C): `00` stopped, `01` manual up, `02` manual down, `03` auto up, `04` auto down. Own-door window switches: `1A13:4036` (passenger door) and `1A21`/`1A22:403B` (rear doors): `01` first step up, `03` second step up; `02` first step down seen on `4036`. The driver-door panel switches are bits in `1A12:4035`; the passenger-window switch there does not show in it.
- Rear window position `4048` upgraded to C (both rear doors, full cycles).
- Seat heating (P): level `983E` (`00`/`20`/`40`/`60` = off/1/2/3 on the front seats; the rear module packs left and right levels into one byte), on/off `FD03`, heater output `F1F4` (cycles while heating). Module identities: `1A27` is the driver seat and `1A29` the rear seats (both modules now marked confirmed).
- Rear backrest recline, `1A29:40A3` bytes 2-3 (left) and 8-9 (right): `0x0013` upright, about `0x0213` fully back (P).
  - Rest of the reply: bytes 0-1, 4-7 and 10-15 not decoded.
- Steering wheel heating, `1A01:EE71` byte 1 (C): `02` on.
  - Rest of the reply: byte 0 and bytes 2-199 not decoded; some of them set for a few seconds when the wheel is bumped.
- Climate flaps (byte 1 of each): front left (passenger) `1A11:D927` and front right (driver) `D929` upgraded to C; rear temperature blend `D92D` and rear air distribution `D92F` (floor vs B-pillar vents) are C, with their targets in `9809` byte 2 and `980A` byte 3 (P).
  - Rest of `1A11:D927`, `D929`, `D92D` and `D92F`: bytes 0 and 2 not decoded.
  - Rest of `1A11:9809`: bytes 0-1 and 3 not decoded.
  - Rest of `1A11:980A`: bytes 0-2 not decoded.
- Rear fog lamps, `1A01:421C` (C): `0000ffff` on (the two short segments low in the rear light bar).
- Left blind-spot light, `1A13:4003` (P): `00` off, `32` lit, matched to what the driver saw.
- Charge cable present, `1650:EE31` (P): `01` with the cable in. `EE24` only follows charging, not the cable.
- Mobileye uptime, `1301:EE04` (P): milliseconds since boot. The unit takes about 30 s to boot after the car wakes and is unreachable until then.

**Leads (not in the catalogue)**
- Matrix headlamps confirmed parked: dipped beam lights only the nearside (low-numbered) end of the bottom row; main beam lights both rows, brightest toward the car's centre (left lamp segments 9-10, right lamp 7-8); left to right on both lamps, no flips.
- `1301:EE00` (and `D018`, the same values big-endian) looks like 45 internal supply rails in millivolts (14.0, 12.1, 5.0, 3.3, 1.8, 1.5, 1.1, 0.9, 0.85, 0.75 V). `EE01`/`D017` look like 10 temperatures. `EE10` lists 11 slots, the same number as SuperVision's 11 cameras. `EE11` names the release `SV52_P417_25.11.RC1`.
- `1650:EE12` reads 235-238 while a cable is in (`ffff` without). Mains voltage or the plug's proximity resistance (220 ohm = 32 A cable); not settled.
- Dash charge reading: 86 % on the dash at 87.2 % in the pack (`1635:4801`). The formula from issue #2 predicts 88.7 % here, so it does not hold near full; the gap shrinks as the pack fills.

**Hazards**
- **`1301:EE14` is blocked**, like `EE13`. A slow, one-at-a-time read of it (parked) stopped the Mobileye ECU answering; the passenger airbag lamp blinked off and on, and the gateway refused new diagnostic connections until the adaptor was unplugged and replugged. No dash warning; afterwards the ECU held two confirmed fault codes (no earlier fault read to compare). The tool now refuses `EE14` even if `catalogue/hazards.yaml` is missing.
- **`1601:D928`-`D92C`: no repeat of the silence.** Read one at a time with the module checked after each, `D928`-`D92B` answered "not supported" (NRC 31) and the module kept answering; `D92C` had already answered. The earlier silence was probably the car still waking. They stay recorded as caution for now.

**Looked for, not found**
- The climate temperature setpoint (front and rear), the steering wheel heating level, the glovebox, the rear reading light, rear seat occupancy and rear belts (the airbag module has only been read in its default ranges), key fob presence or UWB range, the vehicles drawn on the dash. One-pedal level, Steering Feel and Hill Descent could not be tested (greyed out in P; the test in D was cut short).

**Corrections**
- `1A11:980E` is not the front-left flap target (it did not move in eight setpoint changes); removed from the catalogue.
- `1A01:4222` carries more than the welcome lamp: one byte follows the rear fog lamps.
- The earlier reading of the matrix bottom row as a "matrix base pattern" while driving was the dipped beam.

## 2026.11.13 - Wheel speeds, motor speeds, corrections from an audit

Two drives and parked tests on 2026-11-13, unattended full-range scans, then a re-check of every catalogue signal and published claim against all recorded data. Several earlier claims were wrong; they are corrected here.

**Coverage**
- 4,401 DIDs now answer (`docs/did-map.csv`), up from 4,297. The full `0000`-`FFFF` range was read on `1A01`, `1015`, `1011`, `1201`, `1601`, `1701`, `1316`, `1317`, `1344` and `1650` (`1015` +25, `1A01` +19, `1201` +13, `1601` +13, `1635` +11, `1701` +8, `1001` +6, `1011` +3, `1316`/`1317`/`1344` +2 each).

**New signals**
- `1601:E36E` vehicle speed upgraded to C: median ratio 0.994-1.002 against `1631:D003` over 943 paired reads on five drives.
- Wheel speeds, `1601:E3E4`-`E3E7` (P): the same scale as `D003` (x 0.0140625 km/h), all four within about 1 km/h of each other, 0 at rest. Corner order unknown; `E3E4`/`E3E6` move together against `E3E5`/`E3E7` in turns.
- Motor speeds, `1601:E3E8`/`E3E9` (P): `0x4E20` (20000) at rest, about 83 counts per km/h. `E3E8` drops back to `0x4E20` when cruising and matches `E3E9` when pulling away, which fits the front motor disconnect Polestar describes for Range power delivery. A drive in each mode is needed to confirm.
- Longitudinal acceleration, `2B11` on `1601` and `1701` (P): about 128 counts per m/s², + = slowing; parked it reads an offset that changes with the slope.
- Brake: `1601:E3C7` (`0x4000` = none) tracks `1701:FE08` channel 1 (r 0.998, one drive); `1701:2B00` is the pedal switch (`00`/`42`) (P).
- Wipers on the CEM: `1A01:420A`/`41E9` toggle out of phase once per wipe (P). `4218` (`00`/`20`/`40`) changed with the wiper button but reads `40` through the day: a switch or mode state.
- Driver seat occupancy, `1A01:20A8`: `00` seated, `80` empty (P, 11 snapshots, standby and car on).
- `1C01:D112` is module supply voltage, x 0.08 V (P; tracks `1701:F442` at r 0.98-1.00). The same DID behaves the same way on `1316`, `1317`, `1344` and `1672`.

**Leads (not in the catalogue)**
- `1631` is probably the front drive motor controller (issue #2's name for it): `E307` goes to `02` and `E303` carries a motor speed only in short bursts when pulling away. `1637` is then the rear.
- `1011:FD50` holds the car's position: longitude and latitude as signed 32-bit big-endian milliarcseconds. One parked read matched where the car stood within about 100 m. Values are not published.
- `1A01:281F` holds the four TPMS sensor IDs, so TPMS lives on the CEM; no pressure found yet (values not published).
- `1701:F449` accelerator pedal position (OBD PID 49): 0 at rest, in regen and with the brake pressed.
- `1601:E46A` rises on lift-off regen as well as under the pedal (a deceleration demand?); the stop lamps were on whenever it was at or above about `0x4380` on one drive.
- `1A01:410B` looks like an ambient light sensor (a 16-bit level in daylight, `01 0000` in the evening; one day).
- `1344:D923` byte 0 behaves like a temperature, not traffic.
- Matrix headlamps `1BB3`/`1BB4:7022`: 84 bytes, 32 data bytes as two rows of 16 plus `ff` padding.
- Stop lamps light on regen with the pedal released: 10 of 11 lamp episodes on one drive were regen-only, at 0.6-1.0 m/s² (UNECE R13-H allows this below 1.3 m/s² and requires it above).

**Corrections**
- **Driver belt retracted.** 2026.11.12.2 gave `1C01:D112` bit `0x02` as the driver belt from one parked pass. The value moves with supply voltage several times a second with nothing touched; no belt DID has been found, with the car in standby or on.
- **`1637:E319` is torque direction, not forward gear** (as issue #2 said): `00` traction, `01` regen or no forward drive. It flipped 25 times in 3 minutes of driving in D, 22 times with the sign of the pack current. The gear decode in 2026.11.12 and `docs/findings.md` only works parked; while regenerating in D it would give R.
- **`1601:E391`/`E392` withdrawn** (published P as falling with pedal force). They drift by themselves near wake-up and ramp while driving; the parked pedal pass ran in one order over two minutes, so time and force can't be separated. `E4AF` ("rises with force") is a free-running 10 Hz counter. The other `1601` steppers from that pass are unproven.
- **`1601` hazard DIDs**: the silent reads were `D928`-`D92C`, not `D927`-`D92B` (`D927` answered normally). It happened 3 s after the car woke; silences mid-scan have also happened elsewhere with no special DID, so start-up is a likely cause.
- **Stop lamps `1A01:4223`** mean pedal or regen deceleration, not the pedal alone.
- **Down from C to P** (seen fewer than twice each way): charge lid `EFF5` (closing seen once), tailgate `D906`, rear windows `4048`, rear window end-stops `42C6`, door handles `D90C`.
- **Catalogue decodes**: headlamp status `4368` is now byte 0 as a bitfield (many values were unmapped); beam `42E7` adds `00` = off; door handle adds `03` (unknown); two example values replaced with real readings.
- **Wording**: `1301` `D921`-`D927` are seven camera entries with four type codes, not seven camera IDs; 51 DIDs (not 24) are rear-door only; `1670`/`1676` have 44 DIDs; `1316`/`1317` share software part numbers; `1614:D93A` Firm range is `0x30`-`0x57` and `D902` only weakly follows deceleration; `1635:EE07`'s -50 offset has not been checked against the dash; `1015`, `1656` and `1676` are candidate identities.

**Not found**
- Belt buckle (driver or passenger) and passenger occupancy, with the car in standby and on.
- Rain sensor (one confounded snapshot in rain).
- Tyre pressure, after full-range scans of `1A01`, `1601`, `1011` and `1015`.
- Distance or object values on `1316`/`1317` in a move-closer-to-a-wall test.

## 2026.11.12.3 - Findings write-up and suspension signals

No new car session: this publishes what was already known but only in working notes.

**New document**
- [`docs/findings.md`](docs/findings.md): every module with what it is, its signals, leads (unconfirmed observations, with how strong each is), what was looked for and not found, hazards, and the open questions (tyre pressure, wheel speeds, yaw, wipers, seat occupancy, surround view, charge port cover).

**New signals (P)**
- Suspension `1614` (drives on 2026-11-11): `D93A` four per-corner bytes, about `0x28` in Standard and `0x3c`-`0x55` in Firm with spikes on road inputs (damper command?); `D902` four signed per-corner values moving constantly and dipping under braking (ride height or body motion?). Corner order unknown.
- Outside air temperature `1635 EE07`, u16 x 0.01 - 50 C (offset from issue #2's follow-up; 7.0 C on a November night here, where -40 would give 17 C).

## 2026.11.12.2 - Brakes, mirrors, CEM and module names (first pass)

Evening of 2026-11-12, parked, plus an unattended session rotating scans and watches. Car: Polestar 4 **Coupe** (no rear window), customer software release 4.2.11 (EMEA). Much of this is single-pass and speculative, marked P: shared so others can test it on their cars.

**Coverage**
- 4,297 DIDs now answer (`docs/did-map.csv`), up from 3,270. Full default-range scans finished on the brake controller `1601` (689), CEM `1A01` (313, from 40), climate `1A11` (138), rear doors `1A21`/`1A22` (155 each, mirror images apart from `4240`/`4241`), all three seat modules and most of the left headlamp.
- Standard OBD-on-UDS info blocks (`F400`-`F4FF`, `F800`-`F8FF`) read on 42 modules (`F802`, the VIN, skipped). Unlike the US car in issue #2, almost nothing answers here: only `1701` (`F80A` = `BSCM-BrakeSystem`, plus PIDs `0D`, `1C`, `30`, `31`, `42`, `49`; `F400` = `00080011` and `F440` = `40800001`, identical to the US car), `1675` (`F40D` speed), `1601` (`F800` info-type mask only) and `1670`/`1676` (`F804`, an all-zero calibration ID). So there are no `F80A` module names on this car for most modules, and no `F4B2` battery-health PID.

**New signals (C)**
- Door mirrors, both sides (`1A12` right, `1A13` left): fold state `4053` (02 unfolded, 00 moving, 01 folded), fold motor `4052` (03/04 = direction, mirrored between sides, 00 stopped), heating `4051` (01 off, 02 on). Folded/unfolded and heating on/off twice each.

**New signals (P, single pass)**
- Bonnet: bit `0x80` of the ajar byte `1A01 42F2` (seen once each way; catalogued as its own P signal).
- Brake system `1701`: `FE08` = four signed channels that rise with pedal force, two higher than the other two (off ~0; light 118/128/-10/-3; hard 462/469/252/259): looks like per-wheel or per-circuit brake pressure, front-biased. `D905`/`D906` = two sensors in step (about 0 -> 300 -> 1030): pedal travel or force. `D945`, `D946`, `D948` also step with force. `2B00` 00 -> 42 with the pedal pressed.
- Brake controller `1601`: `E391`/`E392` fall together with pedal force; `E39D`, `E4AF`, `E362`, `EE2B`/`EE2C` also step; `E340`, `E455`/`E457` switch-like.
- Driver seat belt buckled: bit `0x02` of `1C01 D112`.
- `1701 F40D` speed (OBD PID 0D) and `F442` supply voltage (PID 42, 14.26 V).
- Customer software release: `1001 D0D0` holds "4.2.11" as ASCII hex digits written in ASCII (also as text in a telematics update record, `1011 FD4A`). Not in the catalogue (the decoder has no encoding for it).

**From issue #2 (a US owner's findings), checked against this car's recorded values**
- Agree: `1635 DA31` cell-group voltages (sum = `497C` within 0.05 V), `4907`/`4908` highest/lowest cell index + mV, `EE83` pack temperatures, `EE02` 12 V in mV, `489C`/`489E` charge/discharge power limits (u32 x 0.001 W; this car's charge limit is lower than theirs at the same SoC), `EE13` in mAh (unit provisional: one parked window), `1650 EE71` = lifetime AC energy. In the catalogue at P: `4907`/`4908`, `EE02`, `489C`/`489E`; `EE13` stays C with the unit noted, and `EE71` has corrected text (the array DIDs `DA31` and `EE83` are not, as the decoder handles scalars only).
- Differ: `DD0A` `0d` is "on" (also in P, R and N), not "driving"; `1201 D938` `01` = not in P (also when stopped), not "moving"; `1635 F45B` reads a constant `FF` here.
- Module labels: `1631` and `1672` may be the drive motor controller 2 and chassis controller (their `F80A` names); not readable here, so ours stay with a note.

**Leads (not in the catalogue)**
- Displayed SoC is about 1.9 points below `1635 4801` (dash ticked 68% -> 67% at a raw 68.9%). One point so far.
- CEM `4000`-`45FF`: 177 DIDs answered for the first time; the wiper, washer and rain/light-sensor state may be among them. None of the CEM DIDs known before moved in a first wiper/washer test, and that test ran before the CEM scan. To retest.
- `1601 D9AC`, `D921`/`D935`, `D989` and `D901` moved while driving (wheel speed / yaw candidates); `E3C7`/`E46A` sit at `4000` at rest (offset-binary). The Polestar 2 wheel-speed DIDs `2B06`-`2B09` are not supported here.
- `1601 D282` and `D911`-`D913` are not tyre pressures; no DID read so far matches the 2.3 bar the app shows. `2800`-`28FF` on `1A01`/`1601` still to read.

**Hazards**
- Still possible, not repeated: `1601` `D927`-`D92B` (see 2026.11.12.1). Scans here keep skipping them.

**Corrections**
- `1701` is the brake system (BSCM), not "brake control 2".
- The bonnet bit, `EE13` units and `EE71` meaning above replace earlier catalogue text.

## 2026.11.12.1 - Doors and brake controller, first pass

One drive on 2026-11-12 with an unattended session rotating default-range scans and drive watches.

**Coverage**
- 3,270 DIDs now answer (`docs/did-map.csv`), up from 2,856: driver door `1A12` +143, passenger door `1A13` +126, brake controller `1601` +133 (126 in D9xx, 1 in EDxx, 6 in F1xx; the rest of `1601` is still to scan), passenger seat `1A28` +12 (`1A28:FD11`-`FD1C`, 42 bytes each; scan cut short when the adaptor was unplugged).
- `1A27` (driver seat, unverified label): nothing beyond the DIDs already known in the default ranges.

**New signals**
- Vehicle speed per the brake controller, `1601 E36E`, km/h x 1/256 (P).

**Leads (not in the catalogue)**
- `1601`: `D9AC`, `D921`/`D935`, `D989` and `D901` change while driving; candidates for wheel speeds, yaw or braking, to be tested with a fast watch.
- `1601 D911`-`D913` move together, each taking its neighbour's old value: looks like a rolling history rather than tyre pressures.
- Door modules: new DIDs that look like mirror fold, heat and position state; to be tested with a parked fold/unfold.

**Hazards**
- Possible: after reading `1601` `D927`-`D92B` (parked), the brake controller failed to answer a TesterPresent (the scan stopped) and answered normally to the next connection a second later. Not repeated yet. Scans here skip those DIDs until it is tested one DID at a time.

**Corrections**
- The 2026.11.12 entry's "full default-range sweep of every module" covered 28 of the 43 modules. Not yet swept: `1001`, `1201`, `1601` (part), `1A01`, `1A11`, `1A21`, `1A22`, `1A28` (part), `1A29`, `1BB3`, `1BB4`; `1301` is left at `EE13` on purpose.

**Not found**
- Tyre pressure: none of the 2,856 DIDs read before this session matches the 2.3 bar the app showed. Later searches found none either (see 2026.12.26).

## 2026.11.12 - First full map

Sessions on 2026-11-10 and 2026-11-11: parked mapping, two drives, a full default-range sweep of every module, and parked tests of gear, chassis mode, drive mode and one-pedal settings.

**Coverage**
- 43 modules answer on this car; 2,856 DIDs answer in the default sweep ranges (`docs/did-map.csv`).
- Module map with evidence for each module: `docs/modules.md`.

**New signals**
- Vehicle speed, `1631 D003` (C); speed with a `4000` offset, `1631 E312` (P, not yet in the catalogue).
- Gear, decoded from four values (C): `1201 D938` P, `1637 E319` D, `1637 E307` drive engaged (R or D), reversing lamp `1A01 4224`.
- Gear stalk `1633` reports only stalk movement, not the selected gear (P).
- Chassis mode, `1614 D90F`: Standard, Firm, Nimble (C). Per-corner damper level `1614 D93A` (P, not yet in the catalogue).
- Power mode `DD0A` and odometer `DD01`, the same on every module (P).
- HV pack current `1635 4802`, pack voltage `497C`, mean cell voltage `DA1D`, 12 V rail `4947` (P; agree with another owner's US car).
- Matrix headlamp segment brightness, `1BB3`/`1BB4` `7022` (P); headlamp status values for home-safe and approach lighting (P). Neither is in the catalogue yet.
- Earlier parked mapping (2026-11-10): SOC, charge state, doors, lamps, windows, door handles, tailgate, parking brake, steering angle, climate flaps, seat position.

**Modules identified**
- `1301` Mobileye SuperVision ECU (firmware names the Polestar 4 code `P417`; seven driver-assistance camera IDs).
- `1023` wireless phone charger (from its part number), `1015` digital key, `1676` redundant steering controller, `1701` second brake controller, `1656` probably on the 12 V / DC-DC path.
- `1316`/`1317` remain an unidentified left/right pair.

**Hazards**
- Reading `1301 EE13` knocks the Mobileye ECU off the network for about a minute. The tool refuses it on `1301` and on any functional address.

**Not found**
- One-pedal level and drive mode (Range/Performance): no DID changes with them, parked.

**Corrections**
- `1701 2B33` is a fast-changing live value, not a gear or one-pedal flag.
