# Module map

All 45 modules that answer on this car, with the answering DIDs listed in `did-map.csv` across them (default-session `22` reads only). "Guess" means a label used on related Volvo/Geely cars, not checked on this car.

| Address | Module | Basis |
|---|---|---|
| `1001` | Gateway (DoIP entity), VGM | addressing; own `FD03` build string starts `GEA2VGMP` |
| `1011` | Telematics | SIM and modem IDs, assistance phone numbers in DIDs |
| `1012` | Driver monitoring | guess |
| `1015` | Park assist / 360 camera (label WAM: Volvo's Wide Angle vision Module) | four surround-view camera entries (`E30D`-`E310`, OmniVision `OX03C10`); parking sensor distances `B112`-`B121`; software `PAS_V2.8.2` |
| `1023` | Key system control module (BNCM), Marquardt | reports `BNCM` and `MARQUARDT`, matching the manual's key system certification (BNCM model GE1; the FCC label drawing is headed Lotus, see [siblings](siblings.md)); the phone charger is a separate Changzhou Tenglong part |
| `1201` | Infotainment | park signal `D938` |
| `1202` | Camera / vision | guess; a second address on the infotainment unit (same core part and serial as `1201`) |
| `1212` | Audio amplifier | guess |
| `1213` | Rear-seat entertainment | guess |
| `1251` | Head-up display | guess; answers physical addressing only, not `1FFF` |
| `1301` | Mobileye SuperVision ECU | firmware string names `P417_EU` and `GAS52`; 7 camera entries (`D921`–`D927`) with 4 type codes |
| `1314` | Dash camera | guess; same supplier code as the part labelled DVR CAMERA ([siblings](siblings.md)) |
| `1316` / `1317` | Perhaps cabin occupant detection (left and right) | same hardware and delivery parts, different software parts, serials 7 apart, same DID set. A used part with the same part numbers shares its housing with an in-cabin radar ([siblings](siblings.md)); `1316:D901` goes through a state of about 30 s after the car locks, when the manual says the car checks for people inside. `D237` is a heartbeat log |
| `1344` | Front radar (Bosch F5CP12) | part numbers: a used unit's label carries this module's core and delivery part numbers and F5CP12, the one radar the manual certifies ([siblings](siblings.md)) |
| `1601` | Vehicle dynamics / parking brake | EPB signals |
| `1614` | Suspension | suspension feel `D90F` (C), yaw rate `D92D` (C) |
| `1615` | Steering column lock | part number: a used lock box ([siblings](siblings.md)) |
| `1631` | Front drive motor controller | `E303` = `0x4000` + motor speed in bursts while driving (scale of `1601:E3E8`; matches `1637:E303` when both motors turn, 0 when the front motor is off); speed `D003`; brake/parking-brake DIDs refuse; a US owner reads F80A `DMC2` (drive motor controller 2) |
| `1633` | Gear stalk | stalk movement only |
| `1635` | HV battery | SOC, pack V/I, cells |
| `1637` | Rear inverter / e-machine | drive engaged `E307`, torque direction `E319`; `EEC4` follows power state |
| `1650` | Charger / inlet | charge signals |
| `1656` | Charging controller (the bulletins put the DC-DC converter in the CDD, see `1650`) | since 4.3.0 `F80A` reads `BCC1-B+ChargerCtrl1`; `EE13` reads the AC charge pilot (duty follows the charger's current limit); `4947` reads the 12 V rail in mV (as on `1635`); hardware `HX1100` |
| `1670` | Power steering, first channel | steering angle `3019` (= `0x3853` - 0.5614 x `1672:3019`: 0.1 °/count, right positive?); `D901` load rises at right lock, falls at left lock (C) |
| `1672` | Steering angle | `3019` (also answers on `1670`/`1676`); a US owner reads F80A `CHCM` (chassis controller): unverified here; one unit with the gear stalk `1633` (same core part and serial) |
| `1675` | Second hydraulic brake unit | part number: a used unit with its own pump and valve block ([siblings](siblings.md)); 45 of its 58 DIDs are also on `1701`; config string `GE60_P03_M10_…`; OBD speed `F40D` tracks `D003`; `D941`-`D944` four wheel speeds; `FE08` follows `1701:FE08` channel 1 (brake pressure), so it looks like a received signal |
| `1676` | Power steering, second channel | same 50 DIDs as `1670`, sibling (not identical) part numbers; `3019` and its mirrored copy `D900` (C) read the same angle as `1670` within 0-2 counts (up to 4 while turning); `D901` load rises at right lock and falls at left lock on both |
| `1691` | Second address for `1601` | answers 701 of `1601`'s 702 DIDs (`F13F` refuses here, response too long), same parts and software; first seen after the 4.3.0 update |
| `1701` | Brake system (BSCM) | `F80A` reads `BSCM-BrakeSystem` (2026-11-12); config `BRP417EA`; brake pressure `FE08` (two pairs of words), pedal sensors `D905`/`D906` and pedal switch `2B00` (all C) |
| `1A01` | Body / central electronics | lamps, doors |
| `1A11` | Climate | flap positions |
| `1A12` / `1A13` | Driver / passenger door | windows, mirrors, locks (`4054`), blind-spot lights |
| `1A15` | Tailgate | position, movement |
| `1A21` / `1A22` | Rear doors | windows, locks (`4056`) |
| `1A27` / `1A28` / `1A29` | Seats: driver / passenger / rear | seat heating on all three (`983E`, `FD03`); slide on `1A28`, backrest recline on `1A29` |
| `1A30` | Interior lighting | guess |
| `1B61` | Perhaps the 12 V battery sensor | its delivery part number is sold as a negative battery cable ([siblings](siblings.md)); no reading here has shown a voltage or current; 29 DIDs, its own part numbers, `F120` holds a part number, `31345452 AA` (published as `14TR AA` until 2026-12-15: the same bytes read as text); first seen after the 4.3.0 update |
| `1BB3` / `1BB4` | Headlamps L/R | matrix segments |
| `1C01` | Airbags | confirmed |

Other notes:
- `D904` on several modules moves 0x96/0x97 with load: probably supply voltage in 0.1 V steps.
- `1635` `49F7` and `49F6` count the charge left and the charge needed to fill the HV battery, about 50 per 1 % (P).
- On this UK car the telematics unit holds a configured GB/T 32960 (Chinese EV remote-monitoring standard) server address pointing at a test host. Whether it ever sends anything isn't known.

## Label sources (manufacturer bulletins)

The short names in the table above are the usual Volvo/Geely labels for these addresses on related cars. These manufacturer technical journals (service bulletins), published by NHTSA, spell out what the labels mean. They describe related cars as well as the Polestar 4; nothing here was tested on this car beyond what the module sections say.

| Label | Meaning (per the bulletin) | Bulletin | Link |
|---|---|---|---|
| VGM | Vehicle Gateway Module (the Polestar 4 gateway; the bulletin gives no address, our `1001` label, from its own `FD03` string) | Polestar TJ 37280, Polestar 4 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2025/MC-11021908-0001.pdf) |
| VCM | Vehicle Connectivity Module (connectivity certificates) | Polestar TJ 36628, Polestar 2/3 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2026/MC-11031084-0001.pdf) |
| WAM | Wide-Angle Vision Module (driver support, parking assistance) (`1015`) | Polestar TJ 37493, Polestar 4 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2026/MC-11029161-0001.pdf) |
| WAM | a WAM fault can make a full software download fail; it gets its own fix first | Polestar TJ 37940, Polestar 4 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2026/MC-11037952-0001.pdf) |
| CDD | Charger and DCDC Module (`1650`) | Polestar TJ 37772, Polestar 4 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2026/MC-11032615-0001.pdf) |
| CDD | Charger and DC-DC Module; charge-inlet faults traced under it | Volvo TJ 37436, EX30 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2026/MC-11037960-0001.pdf) |
| CEM | Central Electronic Module (`1A01`); can stay in "OTA mode" after a failed update (no start) | Polestar TJ 37431, Polestar 4 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2025/MC-11023525-0001.pdf) |
| BECM | Battery Energy Control Module (`1635`) | Polestar TJ 37385, Polestar 2 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2025/MC-11020562-0001.pdf) |
| AUD | Audio Unit Device (`1212`) | Polestar TJ 36569, Polestar 2 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2026/MC-11035014-0001.pdf) |
| IEM | Inverter Electric(al) Rear Axle Drive (Module) (`1637`) | Polestar TJs 37102 and 37523, Polestar 2 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2025/MC-11025983-0001.pdf) |
| HUD | Heads up display (`1251`) | Polestar TJ 37455, Polestar 3 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2025/MC-11022802-0001.pdf) |
| TEM | Telematics Electronic Module (`1011`) | Volvo TJ 31938 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2016/MC-10167812-9999.pdf) |
| SUM | suspension module (`1614`) | Volvo TJ 31236 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2016/MC-10110152-9999.pdf) |
| POT | Power Operated Tailgate (`1A15`) | Volvo TJ 37159, EX90 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2025/MC-11016903-0001.pdf) |
| DDM, PDM | Driver Door Module, Passenger Door Module (`1A12`, `1A13`) | Volvo TJ 37294, EX30 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2025/MC-11016910-0001.pdf) |
| HCML, HCMR | Headlamp Control Module Left/Right (`1BB3`, `1BB4`) | Volvo TJ 37571, EX90 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2026/MC-11028393-0001.pdf) |
| SRS | Supplement Restraint System (`1C01`) | Volvo TJ 36048 | [NHTSA](https://static.nhtsa.gov/odi/tsbs/2025/MC-11016886-0001.pdf) |
