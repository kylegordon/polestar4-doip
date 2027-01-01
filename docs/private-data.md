# Private data: what is hidden, and what is not

Some replies identify the car, its owner or where it is. This page lists every DID the tool treats as private, for owners who scan their own car and for anyone who works on the code. It gives names only, never values.

## Before you share anything

- **Never share `runs/`.** Most private readings are saved there as the car sent them, the position and the SIM number among them, because the analysis commands need them on your own machine.
- **Share `./p4 export --format csv --no-data`.** It gives which DIDs answered and how long the replies are, with no values. `export` without `--no-data` writes zeros for the DIDs below but gives every other value as read, so it is only as safe as this list is complete.
- **An export is as old as the list it was made with.** Delete exports made before the newest change to this page, or make them again.
- **Never share `local/privacy-key`.** With it a short serial number can be worked out from its stand-in.
- Do not paste what any other command prints, apart from `./p4 discover`, without checking every value in it. `scan`, `read`, `watch`, `known --list`, `diff`, `dtc --freeze` and others print values. They hide the DIDs below, but not the ones under "Not hidden yet", and another car may hold an identifier somewhere this one does not.

## How each kind is kept

| Saved in `runs/` as | What that means |
|---|---|
| zeros | The value is never written down. |
| stand-in | The identifier is replaced by a scrambled value of the same length, made with the key in `local/privacy-key`. Equal identifiers stay equal, so modules and days can still be compared. Part numbers next to an identifier are kept. Without a usable key the bytes are zeros. Runs from before 2026-12-18 (`ED20`, `EDA0`, `F13F`) and 2026-12-31 (the four whole-value ones) still hold the real values. |
| **as read** | The real value is in the file. |

Whatever the file holds, `export` and `known --json` give zeros for the private bytes, `known --list` gives only the length, `strings` leaves the private value out, and the other commands show `[private]` or `[hidden]`, give only the length, or refuse the DID. The public site gives the name and says that the value is withheld. Two things can still show a saved value: `diff` and `crosscheck` on runs from before 2026-12-18 (`ED20`, `EDA0`, `F13F`), and the private status site in `web/`, which is for a trusted home network only.

## The list

The same code can be private on one module and an ordinary reading on another: `D907` is a number on `1011` and the tailgate's movement on `1A15`.

| DID | Modules | What it is | Why it is private | Saved in `runs/` |
|---|---|---|---|---|
| `F18C` | every module that answers it | ECU serial number (ISO reading) | identifies the car | zeros |
| `F190` | every module that answers it | vehicle VIN | identifies the car | zeros |
| `F192` | every module that answers it | system supplier ECU hardware number | may identify the car | zeros |
| `F198` | every module that answers it | repair shop code / tester serial number | may identify the car | zeros |
| `ED20` | every module that answers it | identity record: part numbers and a serial | identifies the car | stand-in, identifier bytes only |
| `EDA0` | every module that answers it | identity record: part numbers and a serial | identifies the car | stand-in, identifier bytes only |
| `F13F` | every module that answers it | identity record: a count and 12-byte unit entries, treated as serials | may identify the car | stand-in, identifier bytes only |
| `FD50` | `1011` | the car's position | shows where the car is | **as read** |
| `281F` | `1A01` | the four tyre pressure sensor IDs | identifies the car | **as read** |
| `EFE8` | `1601`, `1691` | a record holding the VIN and a copy of its first seven characters | identifies the car | **as read** |
| `F802` | `1601`, `1691` | the VIN | identifies the car | **as read** |
| `F114` | `1A01` | a record holding the VIN and its last six digits as a separate field | identifies the car | **as read** |
| `41AE` | `1011` | SIM card number (ICCID) | identifies the car | **as read** |
| `CF05` | `1011` | modem ID (IMEI) | identifies the car | **as read** |
| `D917` | `1011` | SIM subscriber number (IMSI) | identifies the car | **as read** |
| `D913` | `1011` | a number that starts like a SIM card number | may identify the car | **as read** |
| `D080` | `1011` | phone number (international format) | a phone number | **as read** |
| `D930` | `1011` | phone number (international format) | a phone number | **as read** |
| `E331` | `1631`, `1637` | traceability text: production date, model code and a serial | identifies the car | **as read** |
| `E331` | `1601`, `1691` | a record with the model code and text shaped like a serial number | may identify the car | **as read** |
| `E331` | `1650` | text shaped like a serial number | may identify the car | **as read** |
| `D0B4` | `1015`, `1301`, `1344` | text shaped like a serial number | may identify the car | **as read** |
| `D945` | `1301` | a record holding text shaped like a serial number | may identify the car | **as read** |
| `CF46` | `1656` | text treated as private (meaning not known) | may identify the car | **as read** |
| `FA11` | `1C01` | a record holding part of the VIN | identifies the car | **as read** |
| `FD86` | `1023` | a record holding unit entries as in F13F, treated as serials | may identify the car | stand-in, whole value |
| `FEFF` | `1201` | a leftover buffer holding unit entries as in F13F, treated as serials | may identify the car | stand-in, whole value |
| `F1F1` | `1001` | holds the unit's serial number as text | identifies the car | **as read** |
| `D912` | `1011` | a copy of the unit's serial number | identifies the car | **as read** |
| `EE05` | `1301` | a record holding texts shaped like serial numbers | may identify the car | **as read** |
| `440B` | `1A01` | a leftover reply buffer, which can hold pieces of identifiers | may identify the car | stand-in, whole value |
| `4123` | `1A01` | a leftover reply buffer, which can hold pieces of identifiers | may identify the car | stand-in, whole value |
| `FD80` | `1201` | text shaped like a serial number (extended session only) | may identify the car | **as read** |
| `FD81` | `1201` | text shaped like a serial number (extended session only) | may identify the car | **as read** |
| `FD82` | `1201` | text shaped like a serial number (extended session only) | may identify the car | **as read** |
| `D03A` | 41 modules | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `C006` | `1001` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `C02B` | `1011`, `1A01` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D9C1` | `1011` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D9BA` | `1011` | 10 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D907` | `1011` | a 9-digit number as text (meaning not known) | may identify the car | **as read** |
| `FEA0` | `1011` | text shaped like a lot or serial number (meaning not known) | may identify the car | **as read** |
| `D913` | `1023` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D957` | `1023` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D973` | `1023` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D995` | `1023` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D999` | `1023` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `C01F` | `1A01` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `C021` | `1A01` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `C024` | `1A01` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D01C` | `1301` | 32 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |
| `D970` | `1301` | four records with 16 random-looking bytes each (meaning not known) | may identify the car | **as read** |
| `52AC` | `1023` | a table of 16 slots, six filled, that may list keys (meaning not known) | may identify the car | **as read** |
| `7204` | `1023` | the 12 V supply reading, then the start of the table in 52AC (meaning not known) | may identify the car | **as read** |
| `437C` | `1BB3`, `1BB4` | 24 random-looking bytes that never change (meaning not known) | may identify the car | **as read** |

"May identify the car" means the value looks like a serial number, a key or a random number that never changes, or can hold pieces of one. What it is has not been shown, so it is hidden to be safe.

## Not hidden yet

These are in an `export` made without `--no-data`, so do not take one as clean:

- `1011`: `FD47`, `FD48`, `FD4A`, `FD4D` to `FD4F` and `D9AE` to `D9B7` start with a 36-character ID of a software update. Whether it is unique to the car is not known. The rest of each reply is useful, and the tool cannot yet hide part of these replies.
- `1015`: `E30D` to `E310` hold what look like the lens calibration numbers of the four cameras, which could be particular to the cameras fitted.
- `1011`: `D94C` bytes 4-7 might follow the mobile cell or band the car is using, which would hint at where it was. Not proven.
- Anything on your car that this car does not have. The list comes from one 2026 UK car.

A search of every saved reply of this car on 2027-01-01 looked for constant, random-looking stretches of 16 bytes or more. A shorter identifier, or one split into small records, could have been missed.

## Found another one?

Open an issue with the module, the DID and the length, and say why you think it is an identifier. **Do not include the value.** In the code, a private DID needs:

1. its `MODULE:DID` in `PRIVATE_KEYS` in `tool/p4doip/privacy.py`;
2. an entry with `private:` in `catalogue/dids.yaml` (the fields are explained at the top of that file);
3. its row in the table above.

The tests fail when the three do not match.
