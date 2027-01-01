# Private data: what is hidden, and what is not

Some replies identify the car, its owner or where it is. This page lists every DID the tool treats as private, for owners who scan their own car and for anyone who works on the code. It gives names only, never values. A second table lists the replies of which only some bytes are private.

## Before you share anything

- **Never share `runs/`.** Most private readings are saved there as the car sent them, the position and the SIM number among them, because the analysis commands need them on your own machine.
- **Share `./p4 export --format csv --no-data`.** It gives which DIDs answered and how long the replies are, with no values. `export` without `--no-data` writes zeros for the DIDs below but gives every other value as read, so it is only as safe as this list is complete.
- **An export is as old as the list it was made with.** Delete exports made before the newest change to this page, or make them again.
- **Never share `local/privacy-key`.** With it a short serial number can be worked out from its stand-in.
- Do not paste what any other command prints, apart from `./p4 discover`, without checking every value in it. `scan`, `read`, `watch`, `known --list`, `diff`, `dtc --freeze` and others print values. They hide the DIDs and bytes below, but not the ones under "Not hidden yet", and another car may hold an identifier somewhere this one does not.

## How each kind is kept

| Saved in `runs/` as | What that means |
|---|---|
| zeros | The value is never written down. |
| stand-in | The identifier is replaced by a scrambled value of the same length, made with the key in `local/privacy-key`. Equal identifiers stay equal, so modules and days can still be compared. Part numbers next to an identifier are kept. Without a usable key the bytes are zeros. Runs from before 2026-12-18 (`ED20`, `EDA0`, `F13F`) and 2026-12-31 (the four whole-value ones) still hold the real values. |
| **as read** | The real value is in the file. |

Whatever the file holds, `export` and `known --json` give zeros for the private bytes, `known --list` gives only the length, `strings` leaves the private value out, and the other commands show `[private]` or `[hidden]`, give only the length, or refuse the DID. For the partly private replies the commands and the private status site give zeros in place of the hidden bytes and the rest as read, or hide the whole reply (`events`, for one). The public site gives the name and says that the value is withheld. Two things can still show a saved value of the DIDs in the first table: `diff` and `crosscheck` on runs from before 2026-12-18 (`ED20`, `EDA0`, `F13F`), and the private status site in `web/`, which is for a trusted home network only.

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
| `D90B` | `1001` | a 36-character ID (meaning not known) | may identify the car | **as read** |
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

## Partly private

The rest of these replies is useful and not private: dates, states, package names, the type of camera. Only the bytes named here are hidden, counted from 0. A field that is all zeros is empty and stays as it is.

| DID | What is hidden | Bytes | Why it is private |
|---|---|---|---|
| `1011:FD47`, `1011:FD48`, `1011:FD4A`, `1011:FD4D` to `1011:FD4F`, `1011:D9AE` to `1011:D9B7` | the ID of a software update assigned to the car | 0-35 | may identify the car |
| `1001:D904` | the same ID | 0-35 | may identify the car |
| `1001:D901` | the same ID, twice | 0-35, 60-95 | may identify the car |
| `1015:E30D` to `1015:E310` | numbers that look like the lens calibration of the four cameras, and everything else that is not text | all but 4-19, 24-28, 36-67 | may identify the cameras fitted |

- Any other text in the form of such an ID (`xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`) in the first three rows' replies is hidden too, wherever it is.
- A camera reply of another length, or without text where this car has it, is hidden whole.
- Saved in `runs/` as a stand-in for the hidden bytes. An ID at another place than the bytes above is saved as zeros. Runs saved before this was added on 2027-01-01, or on a machine not updated since, hold them **as read**; they are not rewritten, and the commands give zeros for them as well.
- A change in the hidden bytes alone is not seen by the commands that compare or search (`diff` and `flips` name the DID; the ones asked about such a DID, and `ledger WORD` for those it finds, say that bytes were left out). `changes`, `correlate`, `events` and the private status site list it, with the same value on both sides.

## Not hidden yet

These are in an `export` made without `--no-data`, so do not take one as clean:

- `1011`: `D94C` bytes 4-7 might follow the mobile cell or band the car is using, which would hint at where it was. Not proven.
- Anything on your car that this car does not have. The list comes from one 2026 UK car.

A search of every saved reply of this car on 2027-01-01 looked for constant, random-looking stretches of 16 bytes or more. A shorter identifier, or one split into small records, could have been missed.

## Found another one?

Open an issue with the module, the DID and the length, and say why you think it is an identifier. **Do not include the value.** In the code, a private DID needs:

1. its `MODULE:DID` in `PRIVATE_KEYS` in `tool/p4doip/privacy.py`;
2. an entry with `private:` in `catalogue/dids.yaml` (the fields are explained at the top of that file);
3. its row in the first table above.

If only some bytes of the reply are private, it needs its `MODULE:DID` and those bytes in `PARTLY_PRIVATE` in `tool/p4doip/privacy.py`, and a row in the second table, instead.

The tests fail when the code and this page do not match.
