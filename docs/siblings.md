# Sibling cars and shared parts

The Polestar 4 is built on Geely's SEA platform (Sustainable Experience Architecture), and several other
Geely-group cars use the same parts. Their parts listings, manuals, radio filings and owners' findings can
help name or check modules on this car, and our findings may help their owners in turn. This page lists the
sibling cars and every shared part found so far, with how strong each link is.

**Same part** means a matching part number. **Hint** means a weaker link, such as a matching part family or a
supplier filing for another brand; it is a lead to check, not a finding. Hints change no module's
status in [`catalogue/modules.yaml`](../catalogue/modules.yaml); a matching part number on a photographed unit can.

## Sibling cars

All on SEA. Sources disagree on the variant names (SEA1, SEA2, and SEA-P/SEA-S/EPA/EMA for the Lotus cars),
so treat those labels as unchecked.

| Car | Notes |
|---|---|
| Zeekr 001 | the first SEA car; same rear motor and the same `1675` part as this car |
| Zeekr 007, Zeekr X | SEA |
| smart #1, smart #3 | SEA, the compact variant; same motor family (TZ220XSA01/02) |
| Lotus Eletre, Lotus Emeya | SEA, the high-performance variant; phone key with Bluetooth, UWB and NFC, NFC card key |
| Volvo EX30 | SEA |

## Shared parts

| Part on this car | Shared with | Link | Evidence |
|---|---|---|---|
| Rear motor TZ220XSA02 | Zeekr 001 (same part), smart #1 (same family) | same part / hint | Polestar 4 UK manual; a Zeekr 001 RWD dismantler listing gives the same motor code; the smart #1 manual lists TZ220XSA01/02 |
| `1675` (`D901` part 8889074832) | Zeekr 001 | same part | sold used from a Polestar 4 AWD ([autoparts-24](https://www.autoparts-24.com/item/N_0917_198542/)) and a Zeekr 001 ([japoto.nl](https://www.japoto.nl/nl/onderdeel/zeekr/001/snelheid-sensor/25935506/)); see below |
| Key system control module `1023`, Marquardt GE1 | Lotus | hint | the GE1 FCC label drawing is headed "Lotus" and names it "communication module - BLE and NFC key" ([FCC ID IYZGE1](https://fccid.io/IYZGE1)) |
| NFC reader, Marquardt GR3 | Lotus | hint | filed with the FCC as "Lotus NFC Reader" ([IYZGR3](https://fccid.io/IYZGR3)) |
| UWB anchors, Marquardt GU1 | Geely | hint | filed as "Geely UWB module" ([IYZGU1](https://fccid.io/IYZGU1)) |

### Part numbers matched to used parts

Checked 2026-12-27 against dismantlers' photos and listings. `F12B` is the 8-digit service number printed on most unit
labels and used by sellers; `F1AB` is the 10-digit number beside it.

| Module | `F1AB` / `F12B` | The used part | Settles |
|---|---|---|---|
| `1011` | 6608226966 / 80029407 | [label](https://www.partan.eu/en/catalogue/polestar-6608226967-80029406-111003-240701-4-2025-interface-box-control-unit-bluetooth_279971/) 6608226967 / 80029406, supplier 111003, Neusoft, "Telematics Module" | telematics (next number, same supplier code) |
| `1012` | 6608030450 / 80009201 | [finned box](https://www.partan.eu/en/catalogue/polestar-6608030450-4-2025-control-unit_262724/) with one camera socket; label P417, supplier 777007 | not enough to confirm driver monitoring |
| `1212` | 6608194830 / 80020453 | [amplifier](https://www.partan.eu/en/catalogue/polestar-p6608194830-4-2025-audio-amplifier_280085/) by Harman, marked harman/kardon | audio amplifier |
| `1251` | 6608130135 / 80016877 | [head-up display](https://www.partan.eu/en/catalogue/polestar-80011345-2305050050-p66080900936-4-2025-control-unit-for-front-windshield-projection-heads-up-display_260370/) with another number (left-hand drive), same supplier code 512035 | not confirmed |
| `1314` | 6608153219 / 80016634 | [control box](https://www.partan.eu/en/catalogue/polestar-6608153219-80016634-4-2025-control-unit_280095/), supplier 210518, the code on the [camera](https://www.partan.eu/en/catalogue/polestar-8889021213-4-2025-camera_262350/) labelled DVR CAMERA | supports the dash camera recorder |
| `1615` | 8893949919 / 80003588 | [lock box](https://www.partan.eu/en/catalogue/polestar-p8893949919-80003588-4-2025-steering-lock_262750/) with a locking bolt | steering column lock |
| `1656` | 6608177203 / 80019641 | [control box](https://www.partan.eu/en/catalogue/polestar-6608177203-80019641-4-2025-control-unit_280102/), supplier 755027; sold as an EVCC by two dismantlers ([one](https://finndel.no/delinfo.aspx?f=760&dnr=357373), [two](https://finndel.no/delinfo.aspx?f=750&dnr=77371)) | charging controller, with its own readings |
| `1675` | 6608138048 / 80016109 | [hydraulic unit](https://www.partan.eu/en/catalogue/polestar-6608138048-80016109-4-2025-control-unit-abs-hydraulic_280124/) with pump motor, valve block and electronics | second brake unit |
| `1701` | 6608201462 / 80020942 | [master cylinder](https://www.partan.eu/en/catalogue/polestar-80020942-p6608201462-4-2025-brake-master-cylinder_280541/) with motor and electronics, label ending IBC | main brake unit |
| `1A30` | 6608160771 / 80018947 | [label](https://www.partan.eu/en/catalogue/polestar-80018947-p6608160771-4-2025-control-unit_280270/) reads ILCM | interior lighting |

No listing was found for `1213` or `1301`. The one for `1B61` is below.

### `1675`: a second brake unit, and a Bosch sensor part

The unit itself is the hydraulic brake unit in the table above. The part number in `1675:D901` is another part: a
Bosch sensor, label `0 265 011 171`, with a two-hole mount, an orientation arrow and a four-pin plug. Dismantlers call
it an acceleration sensor or a speed sensor. This exact number was not found in a Bosch catalogue.

`1675:FE08` follows the brake pressure on `1701` (r 0.988 on a drive), not the car's deceleration (r -0.26 against
`1601:2B11`), and stays high while the car is held on the brake. See [`findings.md`](findings.md#1675-second-brake-unit).

### `1316`/`1317`: a Polestar-branded unit, perhaps an in-cabin radar

A Norwegian dismantler sells [a part](https://finndel.no/delinfo.aspx?f=805&dnr=637808) from a Polestar 4 whose label carries the same hardware and delivery
part numbers as `1316`/`1317` (6608445312, 6608445525) and their service number 80048582. The label says Polestar, supplier
571142, with CE, RCM and FCC marks but no FCC ID. It is listed as an electric tailgate control unit, but this car's
tailgate controller is `1A15` with different parts.

Its housing (size, plug, mounting tab and clips) looks the same as [another Polestar unit](https://www.partan.eu/en/catalogue/polestar-80017593-4-2025-control-unit_280349/), 80017593, made by WHST,
model STA60-4. WHST sells that model as a [60 GHz in-cabin radar](https://en.whst.com/products_details/1330098408903036928.html) that detects people left in the car. The part numbers
and supplier codes differ, so this is a hint, not an identification.

Two more things fit a cabin sensor. Per the Polestar 4 manual ([Occupant detection](https://www.polestar.com/au/manual/polestar-4/2025/article/47d2c97fd33effd3c0a8cc3718c999b7-4985cb57281c21b6c0a8b09509d313fe-8664b2fa77a7e089c0a8296870d1a409/)), "If it detects that passengers or pets
are still in the car after you've locked it, the car alarm will sound." And `1316:D901` goes into a state of its own for about 30 s after the car locks.
The interior motion sensor that Polestar replaces for false alarms is part 80040481 (per bulletin [TJ 37485](https://static.nhtsa.gov/odi/tsbs/2026/MC-11031082-0001.pdf)); neither module reports that number.

**Correction (2026-12-27)**: this page said the unit has a wire antenna. The wire in the photo is the dismantler's tag.

### `1B61`: perhaps the 12 V battery sensor

A dismantler's [list of used Volvo EX30 parts](https://rrr.lt/en/cars-list/volvo/ex30-2024/devices-switches-electronic-system/installation-wiring-harness) has a negative earth cable for the battery, from a 2024 car, under
6608100879: the delivery part number of `1B61`. Read through a search engine only, as the site refuses automated visits; no photo or label seen.
A cable that answers diagnostics must carry electronics, and a battery sensor is the usual kind there. The service number 80011944 was not found.

On this car nothing confirms it: of the 16 `D9xx` readings in 39 snapshots only `D90F` ever changed, between `00`, `01` and `02`. None holds a voltage or a current.

### `1344`: the Bosch front radar

A dismantler sells a radar sensor from a 2025 Polestar 4 ([partan.eu](https://www.partan.eu/en/catalogue/polestar-80013787-6608116989-4-2025-radarsensor_261400/)). The label in the listing photo
carries the core and delivery part numbers of `1344` (6608116989, 6608116992), its `F18A` value (512013), "FLR" and
the model number F5CP12: the Bosch radar in the filing below and the only radar the manual certifies.

The same radar model is also in Mercedes-Benz's radio approval lists for its [cars](https://moba.i.mercedes-benz.com/baix/cars/regulatory_radio_identification/assets/pdf/specific_notes/regulatory%20radio%20identifications_V10_en_US.pdf)
and [vans](https://moba.i.mercedes-benz.com/baix/vans/regulatory_radio_identification/assets/pdf/specific_notes/VAN_regulatory_radio_identifications_V10_en_GB.pdf);
the lists cover the whole range and do not say which models carry it. No other car was found with this module's part
numbers.

## Radio filings

The FCC and ISED filings named in the Polestar 4 manual, with what each filing adds. None of the diagnostic
reads recorded from this car holds an FCC ID.

| FCC ID | Part | From the filing |
|---|---|---|
| [IYZGE1](https://fccid.io/IYZGE1) | Marquardt GE1, the BNCM (`1023`) | Bluetooth LE 2402-2480 MHz; label "communication module - BLE and NFC key", drawing headed Lotus |
| [IYZGU1](https://fccid.io/IYZGU1) | Marquardt GU1, UWB anchor | "Geely UWB module", 6489.6 and 7987.2 MHz. The technical description says six per car, on CAN with a daisy chain to the body controller; the key measures its distance to each by time of flight. 72.8 x 39.5 x 18.7 mm, white cover, antenna on the board |
| [IYZGR3](https://fccid.io/IYZGR3) | Marquardt GR3, NFC reader | "Lotus NFC Reader", 13.56 MHz |
| [IYZGK2](https://fccid.io/IYZGK2) | Marquardt GK2, key fob | "V216 keyfob", UWB and Bluetooth LE |
| [NF3-F5CP12](https://fccid.io/NF3-F5CP12) | Bosch front radar F5CP12 | "Front Radar Gen5 Car Plus", 76.06-76.955 GHz; the label reads "BOSCH ACC" |

Other Marquardt filings of the same family, not yet linked to a car: [GR4](https://fccid.io/IYZGR4) (NFC
reader), [GC1](https://fccid.io/IYZGC1) (Bluetooth key fob), [GK2A](https://fccid.io/IYZGK2A) (key with UWB
and Bluetooth).

## Help wanted

- Owners of the cars above: a module list, part numbers (`F1AA`, `F1AB`) or a DID scan from your car would
  show which of our modules you share. Open an issue; leave out your VIN and serials.
- Dismantler listings or labels for any part number in [`catalogue/hardware.yaml`](../catalogue/hardware.yaml),
  from any of these cars.
- The key-system certification pages of the sibling cars (the parts and suppliers they list). Manual article IDs are no guide: Volvo and Polestar reuse one ID for this page across their cars (Polestar 3 and 4, EX30, EC40, ES90, XC60, XC90, V60 among those found), and the [Polestar 3 page](https://www.polestar.com/us/manual/polestar-3/2025/article/0a500a085a173960c0a8b09771bff25e-f19ebb76fc2e9629ac1b7acc5528389d-8664b2fa77a7e089c0a8296870d1a409) under the same ID lists a DENSO key system.

Sources: the links above; [Lotus Connect](https://www.lotuscars.com/en-GB/lotus-connect) (Eletre phone key);
[Electrek on the Emeya car key](https://electrek.co/2024/02/05/lotus-confirms-2024-emeya-car-key-support-control-from-iphone-apple-watch/);
[Wikipedia: Sustainable Experience Architecture](https://en.wikipedia.org/wiki/Sustainable_Experience_Architecture_platform);
[just-auto: Geely group, the future models](https://www.just-auto.com/features/geely-group-the-future-models).
