# Findings so far: Polestar 4 Coupe (UK)

What has been learned about one car, module by module, including leads that are not yet confirmed. Shared so other owners can check them on their own cars.

- **Car**: Polestar 4 Coupe (no rear window; camera rear-view mirror), UK, right-hand drive, customer software release 4.3.0 (EMEA) since 2026-11-22, 4.2.11 before (timeline in [`catalogue/software.yaml`](../catalogue/software.yaml)).
- **Method**: read-only UDS `0x22` ReadDataByIdentifier over DoIP in the default session, through the OBD port, with the `./p4` tool. No session change, no security access, no writes. Meanings come from watching values change while doing something to the car (opening a door, pressing the brake, driving), not from names on other cars.
- **Confidence**: as in [`catalogue/signals.yaml`](../catalogue/signals.yaml). **C** = the same change seen at least twice in both directions; **P** = anything less. Signals are referred to by their catalogue `id`.
- **Lead** = an observation that is not in the catalogue: something moved once, or moved at a plausible time, or fits a plausible encoding. Each lead says how strong it is.
- Every answering DID, per module, is in [`docs/did-map.csv`](did-map.csv); module evidence in [`docs/modules.md`](modules.md); the dated history in [`DISCOVERIES.md`](../DISCOVERIES.md). Counts below are answering DIDs as of 2026-11-13: the default scan ranges on every module, and the full `0000`-`FFFF` range on `1A01`, `1015`, `1011`, `1201`, `1601`, `1701`, `1316`, `1317`, `1344` and `1650`.
- Most modules have never been watched while something happens to them. "Nothing seen" usually means "not looked at in the right moment", not "absent".

**Update to 4.3.0 (2026-11-22)**: every module was read across its whole `0000`-`FFFF` range again after the over-the-air update (2026-11-22 to 11-25; `1012` does not answer while parked and is still to do). The answering DID sets are unchanged except on `1202` (gains `FD55`), `1656` (37 → 52), `1A01` (gains `7022`, `C0A3`, `C0A5`; `42ED` also answered) and `1C01` (gains `F18A`; `EE11`, `EE21`, `EE31` now refuse; its record DIDs change size). Software part numbers changed on 23 modules. Two addresses answered for the first time, `1691` (a second address for `1601`) and `1B61` (unknown); neither answers the `1FFF` broadcast, so they may have been there before and missed by the earlier address sweeps. Readings of `1001:D0D0` give the release.

**Common to every module**: `DD01` odometer in km (`odometer`, P), `DD0A` power mode (`power_mode`, P: `01` parked, `02` awake, `0d` on, which includes sitting in P, so it does not mean driving), `DD00` a clock in 0.1 s steps, the same on every module to within a few counts. Against the laptop clock its reads from 2026-11-11 to 2026-11-15 (1,165 on `1316`) lie on one straight line (0.4 s scatter) across the overnight sleeps, so it keeps counting while the car sleeps; extrapolated back, zero falls in 2025. Module event logs stamp their entries with it (2026-11-16). `D904` on several modules moves `0x96`/`0x97` with load: probably supply voltage in 0.1 V (lead, weak).

**OBD-on-UDS info blocks** (`F400`-`F4FF`, `F800`-`F8FF`, VIN skipped) were read on 42 modules. Unlike a US car (issue #2), almost nothing answers here: only `1701`, `1675`, `1601` (`F800` only) and `1670`/`1676` (`F804`, all zero). So `F80A` module names are not available for most modules on this car. Since 4.3.0 `1656` answers them too, with an `F80A` name.

## 1001 Gateway

- **What it is**: the DoIP entity (logical address `1001`); tester `0E80`, functional address `1FFF`. 88 DIDs. Gateway firmware build string dated December 2025.
- **Leads**: `D0D0` holds the customer software release ("4.2.11", "4.3.0" since 2026-11-22), stored as ASCII hex digits written in ASCII (P; the decoder supports `encoding: ascii-hex`, but no full-payload raw is quoted here yet, so it is not catalogued). The same release appears as text in a telematics update record (`1011`).
- **Not found**: no range or distance-to-empty value; values that happened to match the displayed range were configuration or hash bytes.
- **Name (2026-11-22)**: Polestar's own bulletins call the Polestar 4 gateway VGM, Vehicle Gateway Module (TJ 37280, replaced for key-fob and NFC unlock faults), and on the Polestar 2/3 use VCM for a Vehicle Connectivity Module (TJ 36628). No bulletin gives the VGM's address. Links in [modules](modules.md#label-sources-manufacturer-bulletins). This address's own `FD03` build string starts `GEA2VGMP` (version 25.66 on 4.2.11, 25.67 on 4.3.0), so the label is now VGM (2026-12-07; was VCM).

## 1011 Telematics

- **What it is**: the car's mobile connection (TEM label, unverified). 119 DIDs. Holds SIM and modem identifiers, two assistance phone numbers, a current date-time, a release string (`P417_4.2.11_…`) and server names. Identifiers are masked by `./p4 strings` and not published.
- **Leads (2026-11-22)**: `FD4A` names a downloaded, not yet installed update package (`P417_4.3.0_Market_EMEA_Customer_…`). `D9AE`-`D9B7` read like the update campaign log (`ASSIGNMENT-WITHDRAWN`, `DOWNLOAD-STARTED`, `DOWNLOAD-COMPLETED`, `CONFIGURATION-OK`, each with a time); `FD4D`-`FD4F` hold three download attempts that ended with a reason containing `TIMEOUT`.
- **Leads**: `FD50` (10 bytes) holds the car's position: two signed 32-bit big-endian values in milliarcseconds (degrees x 3,600,000), longitude then latitude. One parked read matched where the car stood within about 100 m (P; values never published). A configured GB/T 32960 (Chinese national EV remote-monitoring standard) server entry, on a UK car. Whether it ever sends anything is not known. The phone app shows tyre pressures; none found here after a full-range scan.

## 1012 Driver monitoring

- **What it is**: label guess (DMM) from related cars; not checked. 53 DIDs; a full `0000`-`FFFF` scan on 2026-11-15 found no more.
- **Not found**: driver attention. A 10-minute watch of its 34 non-identity DIDs while driving (2026-11-15) saw no change at a yawn, hands off the wheel (the car warned), mirror checks, a head turn or an eye rub; only `D963`-`D966` and `DD02` flicker by one step all the time (temperatures or supplies, guess). The hands-off warning probably comes from steering torque, not this module.

## 1015 Park assist / 360 camera

- **What it is**: the park assist module (the parking sensor distances are here, below) and, from its own strings, the surround-view (360) cameras (not yet tested with the camera view). Its label, WAM (the short name related cars use for this address), is Volvo's abbreviation for Wide Angle vision Module, the unit behind the 360 side cameras in a Volvo technical bulletin ([NHTSA copy](https://static.nhtsa.gov/odi/tsbs/2019/MC-10170176-9999.pdf)). On this car: `E30D`-`E310` hold four camera entries (`CAM000061`, `194OF`, then an OmniVision `OX03C10` sensor string; the [OX03C10](https://www.ovt.com/sensors/OX03C10) is a 2.5 MP sensor for surround-view and rear-view cameras; 194 is probably the fisheye field of view in degrees), the parking sensor distances are here (below), and its software is `PAS_V2.8.2` (`F199`) and `PAS_VE_V1.00` (`D104`): park assist. 162 DIDs. **Correction**: earlier versions called this module wireless access / digital key, reading PAS_VE as passive entry and the `…CCA…`/`…CCR…` names as digital-key parts. Nothing on 1015 has ever followed the key; the key system is `1023`.

- **Signals (2026-11-14)**: the parking sensor distances live here, `B112`-`B121`, in cm (511 = nothing seen), matching the screen to within about 3 cm. Even DIDs are left, odd are right: rear corners `B112`/`B113`, rear inner `B114`/`B115`, front corners `B116`/`B117`, front inner `B118`/`B119`; `B120`/`B121` are the two extra rear sensors (the car has 4 front, 6 rear) and have not triggered yet. Active only in R or D (P; `B117`, the front-right corner, C: on and off at a marked obstacle on 2026-11-14 (five times) and twice more on 2026-11-20 passing a canister, noted at the time).
- **Bulletins (2026-11-22)**: Polestar 4 TJ 37493 (WAM software download) and TJ 37940 ("Software Download Fails due to WAM") file the WAM under driver support / parking assistance and say a WAM fault can make a full software update fail until the WAM gets its own fix. Whether that explains the download timeouts this car logged on `1011` (`FD4D`-`FD4F`) is not known.

## 1023 Key system control module (BNCM)

- **What it is**: the key system's BNCM, made by Marquardt. It reports `F197` = `BNCM` and `F18A` = `MARQUARDT`, and the owner's manual's [key system certification](https://www.polestar.com/uk/manual/polestar-4/2026/article/0a500a085a173960c0a8b09771bff25e-f19ebb76fc2e9629ac1b7acc5528389d-8664b2fa77a7e089c0a8296870d1a409/) lists a Marquardt BNCM (model GE1, FCC ID IYZGE1) with a UWB anchor (GU1), NFC reader (GR3) and key fob (GK2). 181 DIDs. The phone charger is a separate part: the manual's [wireless charger and NFC approval](https://www.polestar.com/uk/manual/polestar-4/2026/article/d8eb41f1d4b91c11c0a8cc3748b783e2-dfdd3d233eb7acaec0a8b0c176da1984-8664b2fa77a7e089c0a8296870d1a409/) names Changzhou Tenglong Auto Parts as its maker. `F1BB` lists part `6608017285`, which a parts shop sells as "control unit for wireless charging", perhaps the charger pad as a sub-unit (inference). This replaces the earlier "wireless phone charger" reading (2026-11-15). The FCC filings add detail ([siblings](siblings.md)): GE1 is a Bluetooth LE module whose label drawing is headed Lotus ("communication module - BLE and NFC key"), the GR3 reader is filed as "Lotus NFC Reader", and the car has six GU1 UWB anchors on CAN, daisy-chained to the body controller.
- **Leads**: none yet. Not yet watched: a key fob or phone key approaching, and a phone on/off the charging pad (in case the pad is its sub-unit).

## 1201 Infotainment

- **What it is**: IHU. 133 DIDs.
- **Signals**: `park_selected` (`D938`: `00` P, `01` not P, `02` changing; C). `01` is "not in P" even when stopped in D, R or N.
- **Not found**: the displayed SoC and range (no value matching 59 % or 161 mi when shown); three distance-to-empty-like DIDs read `00`. `D931` reads `02` at each new connection then `00` (connection artefact).

## 1202 Camera / vision

- **What it is**: label guess; not checked. 26 DIDs (25 before 4.3.0). A second diagnostic address on the infotainment unit (`1201`): same core and delivery part numbers and the same ECU serial, with its own seven-entry software list (2026-11-15, from the 2026-11-10/11 scans).
- **4.3.0 (2026-11-22)**: gains `FD55`, a JSON record whose `build_fingerprint` names an Android 15 build (`Polestar/chameleon_gas/jalapeno:15/AAG5.251031.001/…`). The infotainment's Android recovery screen showed Android 12 (`SAG3.230621.002`) before the update. The rest of the record holds device identifiers and is not published.

## 1212 Audio amplifier

- **What it is**: label guess; not checked. 21 DIDs.
- **Signals** (2026-11-19): `supply_v_1212` (`DD02`, 12 V in 0.25 V steps; follows the 12 V rail `1635:4947` over 1,180 paired readings; P).
- **Not found**: none of the 21 DIDs changed for audio on, volume up and down, play/pause or an EQ change (2026-11-19, parked, noted). The amplifier label is still unchecked.

## 1213 Rear-seat entertainment

- **What it is**: label guess; not checked. 29 DIDs.

## 1251 Head-up display

- **What it is**: label guess. 23 DIDs. Answers physical addressing only, not the `1FFF` broadcast.
- **Hazards**: continuous polling of `D110`, `D904`, `D905`, `D992`, `D993`, `D995`-`D998` while driving makes the car show Pilot Assist as unavailable, again and again until the reads stop (2026-11-15, three passes; the owner judged it not unsafe). Single reads, five quick reads of `D110` and one pass of all nine did nothing; a 10-second continuous loop was enough. Not yet tried parked. The nine are **caution** in `catalogue/hazards.yaml`.
- **Not found**: the speed limit shown in the car (40 and 50 mph called out during a watch): none of the nine follows it.

## 1301 Mobileye SuperVision ECU

- **What it is**: driver-assistance computer. Firmware string names `P417_EU` (P417 = Polestar 4 model code, per [Wikipedia](https://en.wikipedia.org/wiki/Polestar_4)) and `GAS52`, built January 2026. `D921`-`D927` hold seven camera entries, but only four distinct type codes (`CAM000022`-`25`), so they are variant codes rather than per-camera IDs. 132 DIDs (full range, 2026-11-22).
- **Hazards**: **never read `EE13` on `1301`.** Twice (once parked and unattended) it knocked this ECU off the network (gateway NACK), the second time for about a minute, with no dash warning. A `1FFF` broadcast or a range sweep through `EE13` reaches it too. The tool refuses the read. `1635:EE13` is a different module and is safe. `1301` is kept out of watches while driving.
- **Leads (2026-11-14)**: `EE04` = uptime in ms (catalogued, P); the unit is unreachable for about 30 s after the car wakes while it boots. `EE00` (and `D018`, same values big-endian) looks like 45 supply rails in mV (14.0, 12.1, 5.0, 3.3, 1.8, 1.5, 1.1, 0.9, 0.85, 0.75 V); `EE01`/`D017` like 10 temperatures; `EE10` lists 11 slots, the same as SuperVision's 11 cameras; `EE11` names the release `SV52_P417_25.11.RC1`. `DB00`-`DBD2` answer "not supported".
- **Hazards (2026-11-14)**: `EE14` does the same. A paced read of it (parked, the first DID after `EE13`) stopped `1301` answering; the passenger airbag lamp blinked off and on, and the gateway refused new diagnostic connections until the adaptor was unplugged and replugged. No dash warning; afterwards `1301` held two confirmed fault codes (there is no earlier fault read to compare with). `EE14` is blocked like `EE13`.
- **Full scan (2026-11-22)**: the whole `0000`-`FFFF` range read paced while parked, with no drop-outs: 132 answer; 5 DIDs were skipped (below). `EF11` is a boot-image build record naming `GAS52EVO_BOOT_P417` (release 25.08, "FOTA1"), a TriCore compiler and `tc39x`: the unit carries an Infineon AURIX TC39x microcontroller with its own boot software. `EF02` holds a build date (August 2025). `D386`-`D391` are twelve 27-byte slots, all but two empty. Skipped: `EE13`/`EE14` (blocked hazards), and `DBD3`, `5368`, `53EE`, recorded as possible hazards when the module or the scan stopped right after them (likely false: the car was going to sleep, or the scan was stopped by hand); due for a supervised retest.
- **Version strings (2026-11-22)**: `D910` is the Mobileye software package name (`evo-s+P417_EU_V3.15R6.6_TC1_secured_GAS52_EVO_P417_EU…`, packaged January 2026); between 2026-11-20 and 11-22 it gained a `GAS52_231231_v25h` suffix while the car stayed on 4.2.11 (read daily from now on, to see whether it keeps changing, e.g. with map data). `D949`/`EE11` hold the main software build record `SV52_P417_25.11.RC1` (built November 2025); SV52 is Mobileye's name for its SuperVision system, deployed on Polestar ([Driving Vision News, CES 2025](https://www.drivingvisionnews.com/?p=153366)). `D912` reads `25.02.UDS.578g_releases_24.07_v15`, perhaps the release of its diagnostic layer.

## 1314 Dash camera

- **What it is**: label guess (DVR); not checked. 52 DIDs.

## 1316 Unknown (left of a pair)

- **What it is**: unknown. Same hardware and delivery part numbers as `1317` but different software parts (`F1AE` part numbers ending `39` rev D vs `37` rev C), serials 7 apart (a few other part-number DIDs differ), same 36 DIDs. Sits next to the front radar in the driver-assistance address range. Guesses: a left/right sensor pair (the manual certifies only one radar). A used part with the same hardware and delivery part numbers is a Polestar-branded box with a wire antenna and CE, RCM and FCC marks but no FCC ID; a dismantler lists it as an electric tailgate control unit, perhaps only where it was fitted, since the tailgate controller here is `1A15` ([siblings](siblings.md)). It does not match the key system's UWB anchors in their FCC filing (white Marquardt box, antenna on the board).
- **Leads**: very few live values (fewer than `1317`). `2000`-`2D2B` is empty. `D112` is module supply voltage (x 0.08 V), as on `1C01`.

## 1317 Unknown (right of a pair)

- **What it is**: pair of `1316` (see above). 36 DIDs.
- **Leads**: `D237` (on both `1316` and `1317`) is a 10-entry log of 5-byte records: a type byte, then the `DD00` clock little-endian. Types `05` and `06` come every 305 s, 5 s apart, all day: a heartbeat, not sensor events (2026-11-16, 366 and 333 entries decoded). Types `07`, `02`, `04` cluster at stops and wake-ups: power-state changes. So its changes on drives say nothing about traffic. `D005` and `E103` also change. `D112` is module supply voltage. A move-closer-to-a-wall test on 2026-11-13 showed no distance values on either side.

## 1344 Front radar

- **What it is**: label guess (FLR); not checked. 45 DIDs. The manual's [radar type approvals](https://www.polestar.com/uk/manual/polestar-4/2026/article/d8eb41f1d4b91c11c0a8cc3748b783e2-9bc02397d4b9ca5fc0a8cc37097af9c5-8664b2fa77a7e089c0a8296870d1a409/) list one radar, the front-centre unit F5CP12 (FCC ID NF3-F5CP12; NF3 is Bosch's FCC grantee code), 76-77 GHz. That this address is that radar rests on the label.
- **Leads**: being watched with `1316`/`1317` while the cluster draws surrounding cars; nothing correlated yet. `D923` byte 0 rises one step every 30-60 s after the car wakes and falls after use: behaves like a temperature, not traffic. `D112` is module supply voltage (x 0.08 V), as on `1C01`, and reads within 1-2 counts of `1C01`, `1316`, `1317` and `1672` in every snapshot that has them.

## 1601 Vehicle dynamics / parking brake

- **What it is**: brake and stability controller with the electric parking brake (VDDM label; our label rests on the parking-brake behaviour). 702 DIDs, the largest map on the car. A US owner's `F80A` reads a hybrid-powertrain-controller name for `1601` (issue #2); here `1601` answers `F800` only, so the name cannot be read.
- **Signals**: `epb_state` (`E37B`), `epb_position` (`2B1A`), `epb_lamp` (`2B15`), `epb_operations` (`2B20`, counts on each release) (all C; also the automatic release/apply on shifting out of and into P, five cycles). `vddm_speed` (`E36E`, km/h x 1/256, C: median ratio to `1631:D003` 0.994-1.002 over 943 paired reads on five drives). `wheel_speed_1`-`_4` (`E3E4`-`E3E7`, same scale as `D003`; all four within about 1 km/h of each other and 0 at rest; corners from 2026-11-15 turns in both directions: `E3E4` left front, `E3E5` right front, `E3E6` left rear, `E3E7` right rear; outer front fastest and inner rear slowest, e.g. right lock 1.17/0.94/1.08/0.81 of the mean; C). `motor_speed_front`/`_rear` (`E3E8`/`E3E9`, raw `0x4E20` at rest (decoded as 0), about 83 counts per km/h; `E3E8` drops to `0x4E20` when cruising and matches `E3E9` when pulling away, and on 2026-11-15 (two switches each way while cruising) the front motor turned on every read in Performance and stopped about 9 s after switching to Range, staying stopped while cruising: Range drives on the rear motor alone; `motor_speed_front` C, both motors about 82.8 counts per km/h). The counts look like motor rpm (P): at the published 200 km/h top speed they would reach about 16,570, within 0.5 % of the 16,500 rpm maximum that the [Smart #1 manual](https://my.smart.com/wp-content/uploads/2024/06/HX11-Digital-User-Manual-Malaysia-20240607.pdf) (Technical data) gives for motors TZ220XSA01/02 (200 kW peak, 343 Nm); the [Polestar 4 UK manual](https://www.polestar.com/uk/manual/polestar-4/2025/article/0ed816eed33d98cac0a8cc377bc12bc7-241d345d2bf41f36c0a8b0973d024aff-8664b2fa77a7e089c0a8296870d1a409) names the rear motor TZ220XSA02. With 255/50 R20 tyres that makes the overall reduction about 11.6-11.9:1 (inference; no published ratio). Polestar's own pages describe a clutch that disconnects the front motor, matching the spin-down. `long_accel_vddm` (`2B11`, signed, about 1/128 m/s² per count, + = speeding up (sign corrected 2026-11-15: it was published as + = slowing; the correlation with the change in speed is positive on three days); parked it reads an offset that changes with the slope: P). `brake_pressure_vddm` (`E3C7`, C; `0x4000` with the brake released; = 7.2 x `1701:FE08` ch1 + 40, r 0.998 on one drive; over all drives 7.06 x ch1 + 95, r 0.964).
- **Signals (2026-11-14)**: `drive_mode` (`E450`: `01` Range, `04` Performance; C, switched twice each way in P; mirrored in `E425` byte 0, and `E42D` sets a byte in Performance). Setting ESC to Sport also selects Performance, and the front motor then reads engaged (`1631:E307`) even when stationary. `creep` (`E3B5`: `02` off, `01` on in P, `03` seen in D; P).
- **Leads**:
  - The parked pedal pass (off / light / hard, 2026-11-12) is confounded with time: it ran in one order over about 2 minutes. `E4AF` "rising" was a free-running 10 Hz counter, and `E391`/`E392` (published as falling with pedal force) also drift by themselves near wake-up and ramp while driving, so they are withdrawn. `E39D`, `E362`, `D925`, `EE2B`/`EE2C`, `D922`/`D939`, `E340`, `E455`/`E457` are unproven for the same reason.
  - `E46A` (`0x4000` = none) rises on lift-off regen with the pedal released as well as under the pedal: a total deceleration demand? The stop lamps were on whenever it was at or above about `0x4380` on one drive (P).
  - `E406` reads speed in whole km/h; `E467`/`E468` are a pair at `0x7F80` at rest moving with speed (about 128 counts per km/h; axle speeds?). More speed copies (2026-11-16, r above 0.99 against `1631:D003`): `EF10` and the four bytes of `EF11` in whole m/s (per wheel?), `E47C` (about 1/256 km/h), `E4CA`-`E4CE` (8-byte records, two words at about 1/128 km/h). `E3CF`/`E3D1`-`E3D3` (also in `E496`-`E49D`) form mirrored pairs under the pedal: per-wheel brake torque? (one pass).
  - `D9AC` (toggles `5280`/`51e0`), `D921`/`D935` (step together), `D989` (four monotonic steps) and `D901` (ramp then reset) changed while driving: wheel-speed or yaw candidates (weak; ~12-20 s sampling).
  - A byte at `E3A7` changes at each automatic parking-brake apply and `E3A6` at each release (seen over several cycles; meaning unknown).
  - `D905`/`D907`/`D914`/`D91A` changed together 45 s after the cluster showed two cars to the left (timing only).
  - The long `EExx`/`EFxx` blocks change on almost every read while parked: rolling logs or history buffers (guess).
- **Not found**: tyre pressures (`D282` holds several unequal words, about 455-560, when the app showed 2.3 bar on all four: ruled out; `D911`-`D913`: three values in steps of 5 around 2,600 that sometimes shift along and sometimes flicker: ruled out). The Polestar 2 wheel-speed DIDs `2B06`-`2B09` and other `2Bxx`/`20xx` dynamics DIDs return NRC 31 (not supported). `2B34` flips on its own when parked. Gear does not show here.
- **Hazards**: possible, not repeated: one silence of about 10 s while reading `D928`-`D92C` (earlier releases said `D927`-`D92B`; `D927` answered normally), 3 s after the car had woken. Silences mid-scan have also happened on other modules with no special DID, so start-up is a likely cause. The tool records `D928`-`D92C` as **caution** in `catalogue/hazards.yaml`: ordinary scans skip them, and `--allow-caution` or a paced scan is needed to test one. `D92C` has since been read without trouble. On 2026-11-14 a paced read (one DID at a time, module checked after each, car awake in P) got NRC 31 (not supported) on `D928`-`D92B` with `1601` answering after every read: no repeat. They stay caution for now.
- **Signals (2026-11-22)**: `displayed_soc` (`E4A1` / 10) matches the Polestar app's battery level (as logged by Home Assistant; 45 readings, 34 values over ten days, r 0.9994); `displayed_soc_fine` (`E37A`) follows it in finer steps, moving while `E4A1` holds (P, from the app history).

## 1614 Suspension

- **What it is**: suspension/chassis control (SUM label). 52 DIDs.
- **Signals**: `chassis_mode` (`D90F`: `00` Standard, `40` Firm, `30` Nimble; C). `damper_cmd_c1`-`c4` (`D93A`, four per-corner bytes in equal pairs, ~`0x28` in Standard, `0x30`-`0x57` in one Firm interval, spikes on road inputs, Standard also spiking to `0x55`; P). `corner_motion_c1`-`c4` (`D902`, four signed per-corner values, move constantly while driving; ride height or body motion, + = corner extends; P). Both run front left, front right, rear left, rear right, as found on a US car (issue #2) and checked here on the 2026-11-11 drives (94 reads): `D902` front minus rear follows `2B11` at r 0.87 and left minus right follows yaw x speed at r 0.59, with left turns extending channels 1 and 3; `D93A` reads in front and rear pairs. `speed_ms_sum` (`D92D` byte 0, whole m/s, r 0.99 with `D003`; P) and `yaw_rate_sum` (`D92D` byte 2, signed deg/s, + = turning left; slope 1.05 against the yaw from the rear wheel speeds and the 1,713 mm rear track above 8 m/s; C: five marked turns on 2026-11-15, both directions). Rechecked 2026-11-16 over all drives: heading change summed over 10 s and 20 s windows gives a median ratio of 1.02 and 0.97 to the rear-wheel figure (24 and 15 windows), so about 1 deg/s per count holds; single reads scatter widely (slope 0.6-1.6 by speed band) because the two DIDs are read at different moments. The other yaw leads (`1601:EF06`, `EFA5`, `EFA6`) are not rates.
- **Leads**: `D901` behaves like `D93A`; `D903` moves constantly like `D902`.
- **Not found here**: drive mode is on `1601` (`E450`, see `1601`); one-pedal level not found anywhere yet.

## 1615 Steering column lock

- **What it is**: label guess (SCL); not checked. 28 DIDs. No wiper or washer DIDs answer here.

## 1631 Front drive motor controller

- **What it is**: the front drive motor controller. `E303` reads `0x4000` + motor speed in bursts while driving (about 83 counts per km/h against `D003` on the 2026-11-11 drives, the scale of the front motor speed `1601:E3E8`), and on the 2026-11-23 and 2026-12-07 drives it tracks the rear inverter's `1637:E303` at a ratio of about 1.0 (medians 1.000 and 1.002 on the two longer logs, 0.94 on a short one). `E319` reads `00` in those bursts like `1637:E319`. Brake pedal and parking-brake DIDs return NRC 31 and no steering DIDs answer. The label BCM (brake control) is the related-car guess and is kept with this note; a US owner's `F80A` reads "drive motor controller 2" (issue #2), not readable here. 104 DIDs. Traceability string with a production date and the model code P417. Shares 29 DIDs with `1701`.
- **`E307`** (P): `02` on pull-aways and with Performance selected in D (2026-11-14, back to `01` with Range), but also `02` at a standstill in Range with `E303` at `0x4000` (2026-11-11 drive 3, about 110 s stopped; 2026-11-14 in R) while a 2026-11-11 snapshot in R read `01`. So it is not simply "front motor turning"; what sets it at a standstill is not known.
- **Signals**: `vehicle_speed` (`D003`, km/h x 0.0140625; C). The dash reads about 5 % above it.
- **Leads**: `E312` is speed with a `0x4000` offset (r 0.97-0.99 over two drives; P, not catalogued), about 70 counts per km/h: not the 83 counts per km/h of the motor speeds, so not simply the front motor speed. `E335`-`E338` are four near-equal values (~`0x332c` parked), per-wheel guess; weak correlation with braking.

## 1633 Gear selector stalk

- **What it is**: the column gear stalk (EGSM label). 51 DIDs. One physical unit with `1672` (see there). Reports stalk movement only, not the selected gear.
- **Leads**: `D914`, `D915`, `D919`, `D920` go `01` -> `04` while the stalk is pushed (back within ~2 s); `DA02`/`DA03` go `01` -> `03` while held down (the N gesture); `DA00`/`DA01` jitter by a count or two (raw positions?). P, one test. The push and hold channels are in the catalogue as `stalk_push_*` / `stalk_hold_*`.
- **Not found**: the wiper button on the stalk (single wipe, washer) moved nothing here.

## 1635 HV battery (BECM)

- **What it is**: the battery management module. 209 DIDs.
- **Signals**: `hv_soc` (`4801`, C), `cell_soc_avg`/`max`/`min` (`DA19`/`DA17`/`DA18`, C), `charge_counter` (`EE14`, C; counts plug charging, not regen; mAh: a 54 % DC charge on 2026-11-15 added 130,836 while the integrated `4802` current gave 130.8 Ah), `discharge_counter` (`EE13`, C; mAh per issue #2 and our parked current; on 19 drive segments it rose 0.94-1.02 x the integral of the positive (discharge) current, so regen is not netted off), `charging_flag` (`49EF`), `charge_request_flag` (`49E5`), `charge_power_limit` (`49DD`, unit unknown), `pack_current` (`4802`, 0.1 A, `0x4000` = 0, + = discharge; regen to about -95 A seen; C: rises at each of six remote climate starts and falls at each stop on 2026-11-22, and goes negative when an AC charge starts), `pack_voltage` (`497C`), `cell_v_mean` (`DA1D`), `cell_max_index`/`cell_max_v` and `cell_min_index`/`cell_min_v` (`4907`/`4908`), `low_volt_rail_bms` (`EE02`), `low_volt_rail` (`4947`), `charge_power_limit_kw`/`discharge_power_limit_kw` (`489C`/`489E`), `outside_temp_becm` (`EE07`, 0.01 °C with a -50 offset) (all P).
- **Leads**:
  - `DA31`: 130 x u16 cell-group voltages in mV, 110 valid (`EE19` = 110); their sum matches `497C` within 0.05 V in nine snapshots. `EE83`: 30 pack temperatures, 28 valid (`EE20` = 28), 0.01 °C with -50 (gives 6.5-7 °C on a November night). `EE06` ambient, same encoding. Agree with issue #2; catalogued as `cell_group_voltages` and `pack_temperatures` (P, 2026-11-14) now that the decoder reads arrays.
  - Displayed SoC sits below `4801`: 59 % shown at 61.3 % raw; 65 % at 66.6 %; the dash ticked 68 -> 67 % at 68.9 % raw. Issue #2's formula `(raw - 9.5) / (97.1 - 9.5) x 100` fits the 66.6 % point. On 2026-11-14 the dash showed 86 % at 87.2 % raw, where that formula gives 88.7 %: it does not hold near full; the gap shrinks as the pack fills (2.3, 1.6, about 1.4, 1.2 points).
  - Capacity (2026-11-15 DC charge, 26.8 -> 81.0 %): 241.4 Ah per 100 % of `4801`, against 242.73 Ah rated (`DA06`). This is the BMS's own view of capacity (its SoC may be counted against the same figure), not an independent health test.
  - Pack resistance from current steps (dV/dI, same read pass): about 52 mΩ below 10 °C, 35 mΩ at 10-20 °C and 31 mΩ at 20-30 °C mean pack temperature (2026-11-15); 65-68 mΩ on the colder 2026-11-12/13 drives. Compare only at matched temperature.
  - Preconditioning before a DC stop (2026-11-15): the pack's warmest sensor rose from about 21 to 31 °C over the last 45 minutes (from 41 % SoC); 25-31 °C at plug-in, 36.5-42 °C after 28 minutes at up to 394 A (`489C` 215 kW limit). Cell-group spread (`4907`-`4908`) stayed within about 40 mV all day.
  - Dash vs `4801` across the range: 100 % shown at 96.1 %, 52 % at 51.4 %, 15 % at about 17.4 %; the dash runs above `4801` near full and below it near empty, so it is a rescaled figure, not `4801` itself.
  - `49F6` + `49F7` always add up to about 4460: an energy used/remaining pair.
  - `49EC` rose from 0 to 46-54 during a 7 kW AC charge (scale unknown).
  - `489C` charge limit here is 55-65 % below the US car's at the same SoC; `489E` within about 5 %.
  - `496D` and `496B` read a constant 10000 (100.00 % with the Polestar 2 SOH scaling); nothing shows they track anything. `4898` = 100000 and `DA06` = 242,730,000 (nominal Wh and µAh per issue #2).
  - `4805` reads close to pack voltage (421 V at /100).
- **Not found**: `F45B` is a constant `FF` here (SoC on the US car); `F4B2` (battery health), `F49A` and `F80A` are not supported.

## 1637 Inverter / e-machine

- **What it is**: rear drive inverter/motor control (IEM label; issue #2's `F80A` reads "drive motor controller 1"). 93 DIDs. Traceability string with a production date and P417.
- **Signals**: `drive_engaged` (`E307`, `02` in R or D; C), `torque_direction` (`E319`, `00` traction, `01` regen or no forward drive; C). `E319` was published as "forward gear" from parked tests; on the 2026-11-13 drive it was `00` under traction for 146 of 146 s and flipped 25 times, 22 of them with the sign of the pack current, as issue #2 said.
- **Leads**: `EEC4` rose `0x3a` -> `0x3e` over the first drive (temperature guess, one drive).
- An earlier release gave a gear decode from `D938`/`E319`/`E307`. It only holds parked: while regenerating in D it would give R. Use `1201:D938` for P and the reversing lamp `1A01:4224` for R.

## 1650 Charger / charge inlet

- **What it is**: on-board charger and inlet (CDD label; issue #2 reads a charger-controller name). 103 DIDs.
- **Signals**: `inlet_leds` (`EE32`, C: `01010100` lid open, `00010000` pulses every ~3 s while charging, off after a timeout), `ac_plug_status` (`EE24`, P; it does not change when the cable goes in; `201` is read while charging but also plugged in without charging and through a DC charge, so it is not a plain charging flag), `charge_state` (`EE31`, see 2026-12-05 below; published until then as "charge cable present"), `charge_energy_counter` (`EE71`, lifetime AC energy in 0.1 kWh, 4.5 MWh; P), `last_charge_avg_power` (`EE72`), `last_charge_energy` (`EE74`) (P).
- **Leads**: `EE71` rose one count every ~55 s on a 7 kW AC charge (about 6.5 kW). `EE72`/`EE74` do not form a consistent pair across two reads, so their meaning is weak. `EEE1` went up by one during a charge (a counter). DC charging not yet observed. `EE12` reads 235-238 while a cable is in (`ffff` without): mains voltage or the plug's proximity resistance (220 ohm = 32 A cable), not settled on 2026-11-14; the 2026-11-22 charge points to supply voltage (see below).
- **Leads (2026-11-22)**: `EE12` read 232-237 through an overnight 7 kW AC charge while the app reported 225-233 V (r 0.74, about 6 V higher): the AC supply voltage in volts (`ac_supply_voltage`, P). `ffff` with no cable.
- **Name (2026-11-22)**: CDD = Charger and DCDC Module (Polestar 4 TJ 37772; EX30 TJ 37436, which also traces charge-inlet faults under it): per TJ 37772 the Polestar 4 CDD includes the DC-DC converter; `1650` carries the CDD label (a guess from related cars, though its charge signals fit).
- **AC charge controlled from the charger (2026-12-05, parked, nobody at the car)**: the wallbox was stopped and resumed twice and its current limit was stepped to 32, 12, 6 and 20 A, then 6, 12, 32 and 20 A, while the car charged single-phase.
  - `charge_state` (`EE31`, C): `03` while charging; `03` -> `01` within 3 s of each stop, `01` -> `02` -> `03` over 3 s at each resume, in step with the pack current (`1635:4802`, about -9 A to +0.9 A and back). The cable stayed in throughout, so the earlier "cable present" reading (`01` = yes) was the stopped state. `00` was read with no cable on 2026-11-20 (one reading, not repeated here).
  - Unlocking the car pauses the AC charge: at each of two remote unlocks `EE1C` dropped to 0 W, the pack current went to about +0.9 A and `EE31` went `03` -> `02`, holding `02` until the car was locked again (its own relock after about 47 s once, a remote lock after about 26 s once); charging then resumed (`02` -> `03`) without any charger command. So `02` is held while the car pauses the charge, as well as briefly on a resume.
  - `ac_charge_power` (`EE1C`, watts, C): 6850 / 4388 / 2649 / 1373 at 32 / 20 / 12 / 6 A in the first round and 6860 / 4382 / 2648 / 1375 in the second, against the wallbox's own 6933 / about 4600 / 2423 / 1429 W.
  - `charger_dc_voltage` (`EE00`, 0.1 V, P): 438-440 V while the pack read about 435 V; `EE1A` (two words) and `FD42` read the same scale (leads).
  - `EE24` did not change through any stop or step.

## 1656 Unknown, charging-related

- **What it is**: unknown. Hardware string `HX1100` (`HX11` is the Smart #1 project code, so this part is probably shared with it). 37 DIDs. `4947` and `D110` read 14.0-14.2 V with the car awake: the 12 V rail in mV (another owner reports the same pair). Also answers `EE13`, `4AF5` and `EE30`, DIDs from the battery module's ranges. Guess: DC-DC converter. Issue #2's `F80A` reads a charger-controller name for this address; not readable here on 4.2.11.
- **4.3.0 (2026-11-22)**: 52 DIDs (37 before). The `F4xx`/`F8xx` DIDs that refused before the update now answer, and `F80A` reads `BCC1-B+ChargerCtrl1`: the module's own name for itself includes charger control. Which part of charging it handles is not tested.
- **Leads**: `1635` also answers `4947`, so the 12 V reading alone does not single out this module.

## 1670 Power steering

- **What it is**: PSCM label. 50 DIDs, the same set as `1676`. Answers `F804` (all zero).
- **Leads**: `3019` tracks the steering angle while driving: `1670:3019` = `0x3853` - 0.5614 x `1672:3019` (r -0.997 on 0.5 s resampled reads; about 230 changes of `1670:3019` and 480 of `1672:3019` on the 2026-11-11 drives). The opposite sign and that ratio fit 0.1 ° per count with right positive (inference), which would make `1672`'s scale 0.0561 °/count, within 1.3 % of the 0.0554 estimated by eye. `D900` = `0x707F` - `3019` on both `1670` and `1676`.
- **Leads (2026-11-20)**: `D901` peaks at every full-lock hold, on this module and on `1676` (see there).

## 1672 Steering angle

- **What it is**: SAS label; a US owner's `F80A` reads "chassis controller" (issue #2). 42 DIDs. Same physical unit as the gear stalk module `1633`: same core and delivery part numbers and the same ECU serial, different software (2026-11-15, from the 2026-11-11 scans). So the steering angle sensor and the stalk probably share one column unit (inference: the SAS role rests on the label). The steering test does not single it out, since `1670` and `1676` also answer `3019`.
- **Signals**: `steering_angle` (`3019`, signed, left positive, ~0.0554 °/unit by eye, locks about ±430 °, ~2.4 turns; C: five marked turns on 2026-11-15, each away from centre and back, both directions; the scale is still approximate). `1670:3019` suggests 0.0561 °/unit (see `1670`). Against yaw on the 2026-11-15 turns watch: r 0.77, peak at zero lag.
- **Leads**: `301A` moves while steering (meaning not established). `D112` is module supply voltage (x 0.08 V), as on `1C01`.

## 1675 Unknown chassis module (Bosch sensor?)

- **What it is**: unknown, between the steering units. Configuration string `GE60_P03_M10_…`. 58 DIDs. Perhaps a second brake unit (inference, weak, 2026-11-16): like `1701` it answers OBD speed `F40D`, and its `FE08` is a pair of close words like `1701:FE08` channels 1-2. Whether it is a redundant brake unit or a booster is not known; the platform's brake layout is not published. Later (November 2026): the part number in `D901` is sold used, from a Polestar 4 and a Zeekr 001, as a Bosch sensor (the Bosch number on its label is in [siblings](siblings.md); Bosch uses that number range for chassis sensors such as yaw-rate and acceleration sensors), so `1675` is more likely Bosch's inertial sensor than a brake unit (inference; [siblings](siblings.md)). Its `FE08` follows brake pressure (r 0.988 with `1701:FE08` channel 1 on a drive) and not deceleration (r -0.26 with `1601:2B11`), and stays high while the car is held on the brake, so `FE08` and `D941` look like signals it receives rather than its own measurements; the "not available" values would then mean a missing input (inference). Not yet seen: any reading of its own that moves with yaw or acceleration.
- **Signals**: `obd_speed_1675` (`F40D`, km/h): it does move; r 0.999 with `1631:D003`, ratio 0.998 (1,178 changes, 2026-11-12 to 2026-11-15), the same as `1701:F40D` (P).
- **Leads**: `FE08` holds two signed words 5-8 counts apart: about zero (`fff5`/`fffc`) parked with the brake off (2026-11-11), `0x113`-`0x1a9` while the car stood in R or D on 2026-11-14 (four snapshots; no brake reading in them), of similar size and spacing to `1701:FE08` channels 1-2 with the pedal held in other snapshots (`0x1c1`-`0x208`, 6-8 apart). The two modules were not read at the same moment before 2026-11-19. The 2026-11-14 session notes took them for parking distances; the distances did not follow (the parking sensors are on `1015`). At times `1675` switches to a second state: `FE08` `7fff`/`7fff`, `D941`-`D944` `ffff` (else `0000`), `D952` and `DD0C` change too; it stayed there from about 15:45 that day even in R on the brake. What sets it is not known. On a 2026-11-19 drive both `FE08` words tracked `1701:FE08` channel 1 while braking (r 0.988, ratio 0.97; P); first read as support for the brake-unit idea, now taken as a received brake-pressure signal (see What it is).
- **Signals** (2026-11-19): `vehicle_speed_1675` (`D941`, 256 counts per m/s, the scale of `1631:D003`; r 0.9995 with `1601:E36E` on one drive, 0.966 on another; P), `brake_pressure_1675_a`/`_b` (`FE08`; C: in step with `1701:FE08` through three marked press/release rounds on 2026-11-20). In the second state they read `ffff` and `7fff`, shown as not available.
- **Leads (2026-11-21 drive)**: both `FE08` words follow `1701:FE08` channels 1 and 2 under braking (r 0.95, 908 pairs, 0-79 km/h); with the stop lamps on both `1675` words and `1701` channel 1 averaged about 99 counts. Never `7fff` on that drive, including stops in D.

## 1676 Power steering, second channel

- **What it is**: the second channel of a dual-channel power steering: same DID set (50) as `1670`, and part numbers one step apart from `1670`'s (e.g. software part numbers ending `05`-`07` vs `08`-`10`), so related but not identical.
- **Leads**: in 11 snapshots (2026-11-11 and 2026-11-14) `3019` and `D900` read within 1 count of `1670`'s across the wheel travel seen (0-2, up to 4 while turning, on the 2026-11-21 drive); on both modules `D900` + `3019` = `0x707F`, a second, mirrored angle track. Lock-to-lock holds and a drive followed on 2026-11-20/21 (below).
- **Leads (2026-11-20)**: `D901` peaks on both `1670` and `1676` at every full-lock hold (two rounds each way, parked): both channels carry the assist load. On the 2026-11-21 drive `3019` stayed within 0-2 counts of `1670`'s (up to 4 while turning), through wheel travel of about 400°.

## 1701 Brake system (BSCM)

- **What it is**: the brake system; `F80A` reads `BSCM-BrakeSystem` (the only module name readable on this car). Configuration string `BRP417EA`. 132 DIDs.
- **Signals**: `brake_pressure_ch1`-`ch4` (`FE08`, four signed channels; off ~0, light 118/128/-10/-3, hard 462/469/252/259: per-wheel or per-circuit pressure? the first two channels read higher, perhaps the front axle. 2026-11-16 over all drives: while braking channels 3-4 read only 3-6 % of channel 1 and go slightly negative while moving, so they are not a plain rear-axle pressure; perhaps regen on the rear motor does the rear braking, not settled), `brake_pedal_sensor_a`/`_b` (`D905`/`D906`, two sensors in step, ~0 -> 300 -> 1030: pedal travel or master-cylinder pressure) (channels 1-4 and both pedal sensors C: three marked press/release rounds parked on 2026-11-20 and the 2026-11-12 pass; what channels 3-4 measure is still open), `obd_speed_bscm` (`F40D`), `bscm_supply_v` (`F442`, 14.26 V) (P, one parked pass).
- **Signals** (added 2026-11-13): `brake_pedal_switch` (`2B00`, `00` released, `42` pressed; C since 2026-11-19), `long_accel_bscm` (`2B11`, signed 16-bit, about 1/128 m/s² per count with an offset of about -32 parked, + = speeding up; P).
- **Leads**: `D945`, `D946`, `D948` rise with pedal force and step with `2B00` on drives. `F449` (OBD PID 49, accelerator pedal position): `00` at rest, during regen and with the brake pressed, `06`-`6A` while pulling away. `2B33` changes several times a second (a live value, not a flag). `F400` = `00080011` and `F440` = `40800001`, identical to the US car; PIDs `1C`, `30`, `31`, `49` also answer.
- **Not found**: one-pedal level (`2B33` looked like it at first; it is noise).

## 1A01 Central electronics (CEM)

- **What it is**: body control. 336 DIDs on 4.3.0 (332 on 4.2.11; 40 before 2026-11-12): `7022`, `C0A3` and `C0A5`, which refused before the update, now answer; `42ED` answered too (it refused with "conditions not correct" before, so it may depend on the car's state rather than the release).
- **Signals**: `ajar` (`42F2`: `01` tailgate, `04` left rear, `08` right rear, `10` left front, `20` right front; C), `bonnet_ajar` (`42F2` bit `80`; P), `charge_lid` (`EFF5`, C since 2026-11-14), `turn_lamps` (`421B`, C), `hazard_button` (`4300`, momentary, active low; C), `stop_lamps` (`4223`, on with the pedal and also on regen deceleration from about 0.6 m/s², with the pedal released; stays on about 2 s after the pedal is released while slowing; C), `reverse_lamp` (`4224`, C), `brake_pedal_cem` (`42F6`, `01` with the pedal pressed; unlike the stop lamps it stays off on regen; C, 2026-11-19), `beam` (`42E7`, `00` off, `40` dipped, `50` main or flash, also auto main beam; C). `power_mode`, `odometer` (P). Added 2026-11-13 (P): `driver_occupied` (`20A8`, `00` seated, `80` empty; 11 snapshots, standby and car on; the last byte of `42F9` follows it), wipers `420A`/`41E9` (toggle out of phase once per wipe). `4218` reads `00`/`20`/`40` and changed with the wiper button: a wiper switch or mode state, not a momentary button.
- **Leads**: 2026-11-14: `421C` = rear fog lamps (`0000ffff` on; C); one byte of `4222` follows the rear fog too, so `4222` carries more than the welcome lamp. `EE71` byte 1 = steering wheel heating (`02` on; C); other bytes of `EE71` set for a few seconds when the wheel is bumped. On lock, all four door modules also flip `D921` (`80`/`40`), `FE11` (`48`/`0a`) and the handles (`D90C`/`D90D`).
  - `42F2` bits `40` and `02` are set with everything shut (unknown). A door not fully latched keeps its bit and its frameless window dropped. `4443` and `45A3` gain the same door/tailgate bits.
  - `4222` `000000` -> `ffff01` on walking up with the key, off a minute later: approach/welcome lamp (once). `411D` `90` -> `00` and `4222` changes after locking: home-safe lighting (weak).
  - `281F` holds the four TPMS sensor IDs (one per wheel), so TPMS lives here; no pressure found yet. Values are per-car identifiers and are not published.
  - `410B` looks like an ambient light sensor: byte 0 `02` with a 16-bit level (about 2,800-10,000) in daylight, `01 0000` in the evening (one day).
  - `42ED`, `42EE` answer only while driving (NRC 22 parked, sometimes moving) and sit at about 4985 ± 30 all day with no rise as the tyres warm (2026-11-15, 09:00-18:00): not tyre pressure. `45B2`, `45C9` refused all day.
- **Not found here**: lock state is on the door modules (`4054`/`4056`, 2026-11-14), not the CEM; brake pedal position (`42D9`, `42FC` do not move); the wiper in the 40 DIDs known before the full scan; tyre pressures in any of the 332 DIDs (searched for 2.3 bar in common encodings).
- **Signals (2026-11-22)**: `welcome_lamp` (`4222`) drives the welcome lights: on two walk-ups on 2026-11-20 the owner saw the front badge light the first time and the rear lights the second, each in step with `4222` for ~30 s (C). `wiper_420a`/`wiper_41e9` renamed to washer request: one ~1 s pulse per washer press, none on plain wipes, one pulse even when the pump sprayed twice (C). `key_card_log` (`D214`, same list in `D218`): one `04`+`05` pair per key card placement on the pad and per removal, newest first, stamped with the `DD00` clock (C; on or off is not encoded).
- **Remote commands (2026-12-05, through the app, nobody at the car)**: `horn_sounding` (`41F2`, `00` -> `80` -> `00` within a second at each of two remote honks; C). Two remote light flashes each blinked `turn_lamps` (`421B`, hazards) and `headlamp_status` (`4368` byte 0 `05`/`01`) twice and set `welcome_lamp` (`4222`) to `ffff00` for about 25 s; after a remote unlock it reads `ffff01` instead. `4222` is 6 bytes long and the welcome state is in bytes 3-5 (the decode before this release compared the whole payload, so it never matched). `ffff00` was also read while the tailgate was opened by hand. Each remote tailgate unlock blinked the hazards twice, with `4368` byte 0 `04` and `4222` bytes 0-2 `0000ff` for under a second per blink.
- **Bulletins (2026-11-22)**: CEM = Central Electronic Module (Polestar 4 TJ 37431): after a failed over-the-air update it can stay in "OTA mode" and the car will not start.

## 1A11 Climate

- **What it is**: climate control (CCM). 138 DIDs.
- **Signals**: `temp_flap_fl` (`D927`, passenger) and `temp_flap_fr` (`D929`, driver) (C since 2026-11-14: four setpoint changes each side). `980E`, earlier called the front-left flap target, did not move in eight front setpoint changes on 2026-11-14 and is no longer catalogued. Earlier note: a 2 °C setpoint drop stepped the target at once, then the flap positions crept cooler over ~15 s.
- **Leads**: `D910` stepped down with the setpoint at the same moment. `9800`/`9801` and `9802`/`9803` drift at rest (`9804` byte 3 is the climate-running flag, 2026-11-22). The 29 DIDs added on 2026-11-12 are mostly zero-filled; `FDE1` is a 100-byte structured block.
- **Not found**: the setpoint itself (e.g. 20.0 °C); probably held elsewhere.
- **Remote climate (2026-11-22, through the app, nobody in the car)**: `climate_running` (`9804` byte 3) follows climate on/off (two rounds, C; `980E` byte 3 does the same). `980E` byte 0 is 0 when off and 0x17-0x56 while on: perhaps the blower level (`blower_level`, P). `D214` is a log that gains a type-`05` entry at each climate start (P). The app's target temperature is applied only when climate starts: started at 28 °C both temperature flaps (`temp_flap_fl`/`_fr`) read 97 at once and hold; started at 16 °C they read about 2-17 at first and then climb as the cabin warms (two starts each, C). Changing the target while climate runs moved nothing. The setpoint itself was not found in a DID.
- **Seat heat from the app (2026-11-22)**: also applied at climate start and dropped at climate stop. App front-left = `1A28` (passenger on this right-hand-drive car), front-right = `1A27` (driver), rear-left = `1A29` bits 5-6, rear-right = `1A29` bits 2-3 (two starts each, `983E`, `F1F4`, `FD03`). Once (first pass) the driver seat dropped back to off 12 s after the start by itself.
- **Not found**: steering wheel heat requested from the app (two starts): `1A01:EE71` never changed for it; either the car does not apply it remotely or `EE71` is not it. 2026-12-05: three more remote starts (one with wheel heat at level 3, then a start with it off against one with it at level 3): `EE71` did not differ in the before/after snapshots (it does change at unlocks and light flashes).
- **Not possible remotely (2026-12-05)**: window control; the app service answers that remote window control is not supported by this car.

## 1A12 Driver door (right front)

- **What it is**: driver door module (DDM); right front on this right-hand-drive car. 203 DIDs.
- **Signals**: `front_window` (`4047`), `front_window_stops` (`42C5`, end-stop counter), `door_handle` (`D90C`, P: one lock/unlock cycle; `ff` after locking and `03` on later days on this door, unexplained), `mirror_fold_right` (`4053`), `mirror_fold_motor_right` (`4052`), `mirror_heat_right` (`4051`) (C); `mirror_fold_current_right` (`FE0D`, C: a burst at each of two folds and two unfolds, 2026-11-12).
- **Leads**: `D938` is a rolling log of window runs, newest first, 10-byte entries: a byte, start position, end position, a byte, then the `DD00` clock big-endian in bytes 6-9 (positions ~1000 closed, ~5900 open). Decoded, the latest entries fall within six seconds of each other on 2026-11-14, inside the logged window-switch test, so each run can be dated. `D008` = window motor request (`00` stopped, `01` manual up, `02` manual down, `03` auto up, `04` auto down; `window_direction`, C since 2026-11-14). `4054` = lock (`02` unlocked, `01` locked; C since 2026-12-05, see `1A21`). `4035` carries the driver-door window switches as bits (raw, P); the passenger-window switch on that panel does not show in it. Rear window down codes (2026-12-05): rear left `010000` step 1, `020000` step 2; rear right `002000` / `004000`. `4035` also read `000030` for 2-3 s at a key unlock and at a key lock (once each). Blind-spot lights: `1A13:4003` left and `1A12:4003` right (`00` off, `32` lit after dark, `64` in daylight; C, 2026-11-15, matched to cars alongside on each side). `1316`/`1317` (identity unknown; the manual certifies only one radar) show no target data in their known DIDs while cars pass (only clocks, counters and a history record change). `4096` changes with the window drive command, not position. `D909` moves with every door event. `480C` read 33 when the car was at about 33 km/h (speed copy, once).

## 1A13 Passenger door (left front)

- **What it is**: passenger door module (PDM). 187 DIDs. Issue #2's `F80A` gives a gateway name for this address on the US car; the door behaviour here does not fit that.
- **Signals**: `front_window`, `front_window_stops`, `door_handle` (P), `mirror_fold_left`, `mirror_fold_motor_left` (directions mirrored from the right side), `mirror_heat_left` (C).
- **Leads**: as `1A12` (`D008`, `4096`, `D909`). `400E` `07` -> `08` while the window switch is held.

## 1A15 Tailgate

- **What it is**: powered tailgate (POT). 47 DIDs.
- **Signals**: `tailgate_position` (`D906`, 0 closed, ~3198 open; C since 2026-12-05: a second open and close, about 5 s each way). A remote tailgate unlock from the app only unlocks it: `D906` stays 0 until the tailgate is opened by hand, and the first unlock lapsed before the owner reached it (a single hazard blink 45 s after that unlock may mark the lapse; one pass).
- **Leads**: `D907` reads about `0x0877` while moving and near 0 at rest: it moves only while the tailgate moves.
- **Leads (2026-11-21)**: `2000` and `2100` (20 bytes) each hold a small list of DID/value pairs: `DD00` (clock, still ticking between reads), `DD01` (odometer, km), `DD02`, `DD0A` (power mode), `DD0C`. The layout of a fault-snapshot header; no other module's recorded reads start this way.

## 1A21 Left rear door

- **What it is**: rear door module (RLDM). 155 DIDs; the same set as `1A22` apart from `4240`/`4241`.
- **Signals**: `rear_window` (`4048`; C since 2026-11-14: full cycles on both rear doors, `1f00` fully open), `rear_window_stops` (`42C6`, closed-stop counter; C since 2026-12-05), `door_handle` (`D90C`, P). `4056` = lock (`02` unlocked, `01` locked; C since 2026-12-05). `403B` = own-door window switch (`01` first step up, `03` second step up, `02`/`04` steps down; C).
- **2026-12-05**: two more full cycles on each rear window (own-door switch with that door open, then the driver-door switches with the rear doors shut). The windows are frameless and drop a little when their door opens: `4048` goes `2e00` -> `0f00` before the switch is touched. `rear_window_stops` (`42C6`) rose by one each time a window reached fully closed (four times, door open or shut) and not at fully open: a closed-stop counter (C). `403B` down codes: `02` step 1, `04` step 2 (once on each rear door). Locks (`4054` on the front doors, `4056` here, C): all four went `01` -> `02` within a second at each of two remote unlocks and back at a remote lock, at the car's own relock about 47 s after an unlock with no door opened, and at a key unlock and lock.
- **Leads**: 51 DIDs answer on both rear doors and return NRC 31 on both front doors (rear-only functions). None watched yet.

## 1A22 Right rear door

- **What it is**: rear door module (RRDM). 155 DIDs.
- **Signals**: as `1A21`: `rear_window`, `rear_window_stops` and the lock `4056` (C), `door_handle` (P).

## 1A27 Driver seat

- **What it is**: driver seat module (confirmed 2026-11-14: its heating DIDs follow the driver seat switch). 81 DIDs.
- **Signals**: `seat_heat_level` (`983E`: `00`/`20`/`40`/`60` = off/1/2/3), `seat_heating_on` (`FD03`, C), `seat_heater_output` (`F1F4`) (the others P; same DIDs on `1A28`).
- **Leads**: none. `9007` (a clock), `FD02`, `FD32` change all the time in all three seat modules.

## 1A28 Passenger seat

- **What it is**: passenger seat module (SMP; confirmed by one move). 81 DIDs.
- **Signals**: `pass_seat_slide` (`40A3`, rises moving forward), `pass_seat_switches` (`40A8` bit `40` = forward switch) (P, one move).
- **Leads**: `FD00`-`FD04` and `FD32` dip during motor runs. `41F4` stepped `82` -> `83` once, unexplained (weak occupancy guess).

## 1A29 Rear seat

- **What it is**: rear seat module (confirmed 2026-11-14: rear seat heating and recline). 66 DIDs.
- **Signals**: `rear_seat_heat_levels` (`983E`: bits 5-6 left level, bits 2-3 right level), `seat_heating_on` (`FD03`, C), `rear_recline_left`/`rear_recline_right` (`40A3` bytes 2-3 and 8-9: `0x0013` upright, about `0x0213` fully back) (P).
- **Leads**: `41F4` flipped by one count three times, unexplained.

## 1A30 Interior lighting

- **What it is**: label guess (ILCM); not checked. 30 DIDs.

## 1BB3 Left headlamp

- **What it is**: left matrix headlamp module (HCML). 63 DIDs.
- **Signals**: `headlamp_status` (`4368` byte 0, a bitfield: `01` lamp active, `04` indicating, `10` dipped, `40` main or flash), `main_beam_ch3_duty`, `main_beam_ch4_duty` (`435C`/`435D`), `indicator_ch11_duty`, `indicator_ch12_duty` (`4364`/`4367`) (C). Flash and main beam look the same.
- **Leads**:
  - `7022`: 32 bytes of matrix main-beam segment brightness (2 rows of 16?): dipped beam lights only the nearside (low-numbered) end of the bottom row and main beam both rows, peaking toward the car centre (confirmed parked 2026-11-14, C), `0x0f`-`0x50` per segment on main beam, with runs of `00` where a car ahead or oncoming was shaded (P, one drive). 2026-11-15 (10-minute watch, owner calling cars): main beam stayed on 90 % of the time through streams of oncoming traffic, with one shaded block per lamp that moved with the traffic; the full dips were at roundabouts. Polestar quotes 32 pixel LEDs per lamp, matching the 32 bytes. No published limit on how many vehicles it shades. Segment order (2026-11-14): left to right on both lamps, no flips; main beam peaks at segments 9-10 on the left lamp and 7-8 on the right (numbered from 1), toward the car centre.
  - `4368` = `11000000` for ~90 s after locking (home-safe), `00000020` on approach with the key.
  - Channels 6-9 (`435F`-`4362`) sit at 15 % and drop to 0 on the indicating side (DRL/position dimming, guess).
  - `43D7` on this side toggles `0800`/`0000` every few seconds at rest; the right lamp stays `0000` (meaning unknown).
  - `43CE`-`43D2` moved with the lamps on a drive.

## 1BB4 Right headlamp

- **What it is**: right matrix headlamp module (HCMR). 63 DIDs.
- **Signals**: as `1BB3` (C); the indicator channels mirror the left side.
- **Leads**: as `1BB3` (`7022`, `4368` home-safe/approach).

## 1C01 Airbags

- **What it is**: label guess (SRS). 114 DIDs. Issue #2's `F80A` gives a gateway name for this address on the US car; nothing here settles it.
- **Signals**: `srs_supply_v` (`D112`, x 0.08 V; tracks `1701:F442` at r 0.98-1.00 when the 12 V rail swings; P). **Correction**: 2026.11.12.2 published `D112` bit `02` as the driver belt. It is not: the low bits move with supply voltage several times a second with nothing touched.
- **Not found**: belt buckle or seat occupancy, watched on 2026-11-13 with the car in standby and on (only `D910`, a counter, changed).
- **Full scan (2026-11-21)**: whole `0000`-`FFFF` range read while parked: 114 DIDs (57 before). Not yet tested against belts or seat occupancy.
- **4.3.0 (2026-11-23)**: gains `F18A` = `512013` (the same value as on the front radar `1344`); `EE11`, `EE21` and `EE31` (all `FF` before) now refuse. The three record sets change size: `EE15`/`EE25`/`EE35` 1188 → 1009 bytes and `EE17`/`EE27`/`EE37` 726 → 991 bytes; `5B27` 4 → 1 byte. The did-map keeps every DID that ever answered, so it still lists the three that now refuse.

## Open questions

- **Tyre pressure**: no DID found among those searched. The TPMS sensor IDs are on the CEM (`1A01:281F`); `2800`-`28FF` holds nothing else, and none of the 332 CEM values matches. `1A01` `42ED`/`42EE` answer while driving but stay flat at about 4985 all day (not pressure); `45B2`/`45C9` refuse even while driving (2026-11-15). Earlier: the app showed 2.3 bar on all four; the 2,856 DIDs read by 2026-11-11 and the first 269 of the 273 new CEM DIDs were searched for that value in common encodings (bar x10, x100, kPa gauge and absolute, kPa/2.5, kPa/4, psi, psi x10, mbar; four values in one DID or four nearby DIDs): no real match. `1601:D282` and `D911`-`D913` ruled out. The full-range scans of `1A01`, `1601`, `1011` and `1015` found nothing either. A deflate test (let 0.3 bar out of one tyre, diff) is planned but not done.
- **Wheel speeds**: found and placed (`1601:E3E4`-`E3E7`: left front, right front, left rear, right rear; C, 2026-11-15).
- **Yaw rate / lateral acceleration**: yaw rate found (`1614:D92D` byte 2, P, one drive). Lateral acceleration not found (`D92D` byte 1 did not follow anything). Longitudinal acceleration is `2B11` on `1601` and `1701` (P). `1601:EF06`, `EFA5`, `EFA6` are not rates; `EFA7`-`EFAA` untested.
- **Wipers / rain sensor**: washer request found on the CEM (`420A`/`41E9`, C); `4218` blips on a plain wipe. Rain sensor not found: one natural-rain snapshot was confounded (standby, seat occupancy changed); candidates `40E2`, `4104` unproven, and `402A` copies the module temperature.
- **Seat occupancy and belts**: driver occupancy found (`1A01:20A8`, P). No passenger occupancy and no belt buckle found, with the car in standby or on. Rear occupancy and the rear left buckle were not found either (2026-11-14). The car does know: the dash shows which seats are unbuckled. The airbag module `1C01` is the likely home: its full range is now read (114 DIDs, 2026-11-21); a belt and seat test against the new DIDs is still to do. The driver belt published earlier (`1C01:D112`) was wrong (see `1C01`).
- **Surround-view objects**: the cluster draws cars around the car, so the data exists somewhere (radar or sensor fusion). Watching `1316`, `1317` and `1344` alongside marks has not shown anything yet; `1301` is kept out of driving watches.
- **Charge port cover**: the lid state (`1A01:EFF5`) and inlet LEDs (`1650:EE32`) are known; both seen at least twice (C, 2026-11-14), from the screen and the door button. Cable insertion shows in `1650:EE31` (`01` cable in; P), not in `EE24`.
- **Also not found**: one-pedal level, Steering Feel and Hill Descent (the test in D was cut short); the climate setpoint (front and rear); the displayed range. Drive mode (`1601:E450`) and door locks (`4054`/`4056`) were found on 2026-11-14.
