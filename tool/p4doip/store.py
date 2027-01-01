"""Where results live: runs/<YYYY-MM-DD>/ under the project root, one JSON object per line."""
import datetime
import glob
import json
import os
import re
import sys

from .client import blocked_reason, caution_reason, is_transient
from .privacy import hides_text, partly_private, screen_partly, stored_value


def root() -> str:
    return os.environ.get("P4_ROOT", os.getcwd())


def run_dir(date: str | None = None) -> str:
    d = os.path.join(root(), "runs", date or datetime.date.today().isoformat())
    os.makedirs(d, exist_ok=True)
    return d


def now() -> str:
    """Wall-clock time for screen and log lines."""
    return datetime.datetime.now().strftime("%H:%M:%S")


def stamp() -> str:
    """Full local timestamp with UTC offset, for records."""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def stamp_ms() -> str:
    """The same with milliseconds, for watch log lines only: marks, scan and hazard records keep stamp()."""
    return datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")


REPAIR_MARKER = b'{"_p4_repaired": true}'


def append_jsonl(path: str, obj: dict) -> None:
    """Append one record. If a crash left the file without a trailing newline, close the line and write a
    repair marker first: the half-written record stays a broken (tolerated) line instead of swallowing the
    next record, and read_jsonl knows the break was produced by this function, not by random corruption."""
    line = json.dumps(obj, sort_keys=True).encode() + b"\n"
    with open(path, "a+b") as f:
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n" + REPAIR_MARKER + b"\n")
        f.write(line)


def read_jsonl(path: str) -> list[dict]:
    """Every JSON object in a JSONL file, in order.

    A crash can leave one truncated line. It is tolerated (with a warning) when it is the last line or when
    it is immediately followed by append_jsonl's repair marker; any other malformed line is still an error,
    so real damage is not hidden."""
    with open(path) as f:
        lines = f.readlines()
    out = []
    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            following = lines[i + 1].strip() if i + 1 < len(lines) else ""
            tail_empty = all(not rest.strip() for rest in lines[i + 1:])
            if tail_empty or following == REPAIR_MARKER.decode():
                print("warning: %s line %d: ignoring a truncated record (%s)" % (path, i + 1, e),
                      file=sys.stderr, flush=True)
                continue
            raise ValueError("%s line %d is not JSON: %s" % (path, i + 1, e)) from e
        if obj.get("_p4_repaired"):
            continue
        out.append(obj)
    return out


def scan_path(target: int, date: str | None = None) -> str:
    return os.path.join(run_dir(date), "scan-%04X.jsonl" % target)


# "hazard": the module (or gateway) stopped answering right after this DID in a paced scan; it outranks
# everything so that no later answer makes a scan read it again.
# "suspect": the DID was read and the module could not be checked afterwards (it stopped answering in a normal
# scan, or a careful scan was interrupted before its check). Not evidence against the DID, and outside the ranking:
# a suspect replaces an earlier timeout or transient refusal (which would otherwise have the DID sent again), any
# later record replaces the suspect, and only a careful (paced) scan reads the DID again. It does not replace an
# earlier OK or definite refusal: a DID that has answered before stays known (every stall on record up to
# 2026-12-15 except 1301:EE13 was the car or the link, and marking known-OK DIDs would empty the drive watches).
# A suspect with "test": "alone" (TEST_ALONE) comes from a scan of the gateway itself that went quiet: with nothing else
# to ask, a read that silenced it looks the same as the car going to sleep or the link failing (owner 2026-12-31).
# With "paced" as well, it comes from that test itself: it does replace an earlier answer, and a second one is a hazard.
RANK = {"hazard": 3, "ok": 2, "nrc": 1, "nack": 1, "timeout": 0, "suspect": 0}


def retryable(rec: dict) -> bool:
    """True when the record is a transient refusal (or was marked so) and must be asked again next run."""
    if rec.get("retryable"):
        return True
    code = rec.get("code")
    if rec.get("status") != "nrc" or code is None:
        return False
    try:
        return is_transient(int(code, 16) if isinstance(code, str) else int(code))
    except (TypeError, ValueError):
        return False


def _timestamp(rec: dict):
    t = rec.get("t")
    if not isinstance(t, str):
        return None
    try:
        return datetime.datetime.fromisoformat(t)
    except ValueError:
        return None


def _recent(rec: dict, days: float, now: datetime.datetime) -> bool:
    t = _timestamp(rec)
    if t is None:
        return False
    if t.tzinfo is None:
        t = t.astimezone()  # legacy records without an offset: interpret as local time
    return (now - t).total_seconds() <= days * 86400


def done_dids(scans: dict[int, dict], rescan: bool = False, skip_silent_after: float | None = None,
              now: datetime.datetime | None = None, paced: bool = False) -> set[int]:
    """DIDs a scan may skip: hazards forever; suspects unless the scan is careful (paced); OK and definitive NRCs
    unless --rescan; and, with --skip-silent-after, timeouts recorded within that many days. Transient NRCs are
    never settled."""
    done = {d for d, r in scans.items() if r["status"] == "hazard" or (r["status"] == "suspect" and not paced)}
    if rescan:
        return done
    now = now or datetime.datetime.now().astimezone()
    for d, r in scans.items():
        if r["status"] in ("ok", "nrc") and not retryable(r):
            done.add(d)
        elif r["status"] == "timeout" and skip_silent_after and _recent(r, skip_silent_after, now):
            done.add(d)
    return done


_SCANS_CACHE: dict[tuple[str, int, str | None], tuple[list[tuple[str, int, int]], dict[int, dict]]] = {}


TEST_ALONE = {"test": "alone", "why": "the gateway went quiet at or just after this read: the read, the car going to sleep or the "
                                      "connection; to be read on its own with the car kept awake"}


def alone_command(target: int, dids: list[str]) -> str:
    """The command that reads TEST_ALONE suspects again, one at a time with the gateway checked after each."""
    return "./p4 scan %04X --ranges %s --paced 2 --rescan" % (target, ",".join(dids))


def went_quiet_alone(target: int, did: int) -> bool:
    """Whether the last test of this DID on its own also ended with the gateway quiet (no answer recorded since)."""
    quiet = False
    for path, *_ in _stamped(os.path.join(root(), "runs", "*", "scan-%04X.jsonl" % target)):
        for rec in read_jsonl(path):
            if rec.get("did") == "%04X" % did:
                if rec["status"] == "suspect" and rec.get("test") == "alone":
                    quiet = quiet or bool(rec.get("paced"))
                elif rec["status"] in ("ok", "nrc", "hazard"):  # a hazard is only read again once the owner cleared it
                    quiet = False
    return quiet


def xscan_suspects(target: int) -> set[int]:
    """DIDs `p4 xscan` recorded as suspect (ext-<TGT>.jsonl, any day) that no scan has had an answer for since: a
    normal scan must not read them, only a careful (paced) one."""
    never: dict[int, datetime.datetime | None] = {}
    for path in glob.glob(os.path.join(root(), "runs", "*", "ext-%04X.jsonl" % target)):
        for rec in read_jsonl(path):
            if rec.get("status") == "suspect":
                did, t = int(rec["did"], 16), _timestamp(rec)
                if did not in never or t is None or (never[did] is not None and t > never[did]):
                    never[did] = t
    if not never:
        return set()
    for path in glob.glob(os.path.join(root(), "runs", "*", "scan-%04X.jsonl" % target)):
        for rec in read_jsonl(path):
            if rec.get("status") in ("ok", "nrc") and not retryable(rec):
                did, t = int(rec["did"], 16), _timestamp(rec)
                since = never.get(did)
                if since is not None and t is not None and t.astimezone() > since.astimezone():
                    del never[did]
    return set(never)


def clears_path(date: str | None = None) -> str:
    return os.path.join(run_dir(date), "hazard-clears.jsonl")


def _stamped(pattern: str) -> list[tuple[str, int, int]]:
    """(path, mtime, size) of the files matching: an append on a coarse clock can leave the mtime, never the size."""
    return [(p, st.st_mtime_ns, st.st_size) for p in sorted(glob.glob(pattern)) for st in [os.stat(p)]]


def _clear_files() -> list[tuple[str, int, int]]:
    return _stamped(os.path.join(root(), "runs", "*", "hazard-clears.jsonl"))


def hazard_clears(files: list[tuple[str, int, int]] | None = None) -> set[tuple[str, str, str]]:
    """(module, DID, hazard timestamp) of every hazard record cleared with `p4 clear-hazard`. A clear names one
    record by its own timestamp, so a hazard recorded later on the same DID still counts. Kept in their own
    files (not as a new scan status) so an older copy of the tool reading the same runs/ is not broken by them."""
    out = set()
    for path, *_ in (_clear_files() if files is None else files):
        for rec in read_jsonl(path):
            tgt, did, t = rec.get("tgt"), rec.get("did"), rec.get("hazard_t")
            if isinstance(tgt, str) and isinstance(did, str) and isinstance(t, str):
                out.add((tgt.upper(), did.upper(), t))
    return out


def load_scans(target: int, day: str | None = None, cache: bool = True) -> dict[int, dict]:
    """Best recorded result per DID for a module, across every run day (or just one day with `day`).

    A DID that has ever answered OK stays OK (later refusals or timeouts are the car's state, not
    the DID going away); a timeout never replaces a definite answer. Among equals the latest wins.
    A hazard record outranks everything unless `p4 clear-hazard` cleared that record (see hazard_clears).
    Cached against the scan files' mtimes and sizes (new appends invalidate): do not mutate the returned dict. `cache=False`
    keeps the result out of the cache, for a reader that walks every module and day once and keeps little of it.
    """
    files = _stamped(os.path.join(root(), "runs", day or "*", "scan-%04X.jsonl" % target))
    clear_files = _clear_files()  # from every day: a clear written today applies to an older day's record
    key = (root(), target, day)
    hit = _SCANS_CACHE.get(key)
    if cache and hit is not None and files + clear_files == hit[0]:
        return hit[1]
    cleared = hazard_clears(clear_files)
    out: dict[int, dict] = {}
    for path, *_ in files:
        for rec in read_jsonl(path):
            if "did" not in rec:
                continue  # run header
            if rec["status"] == "hazard" and (str(rec.get("tgt", "")).upper(), rec["did"].upper(), rec.get("t")) in cleared:
                continue  # cleared by the owner: as if it had never been recorded
            did = int(rec["did"], 16)
            if did in out and out[did]["status"] == "suspect":
                out[did] = rec  # any later record settles a suspect
            elif did in out and rec["status"] == "suspect":
                # "paced": the gateway went quiet in this DID's own test, which an earlier answer does not outweigh
                if rec.get("paced") and out[did]["status"] != "hazard" or out[did]["status"] not in ("ok", "hazard") and not (out[did]["status"] == "nrc" and not retryable(out[did])):
                    out[did] = rec
            elif did not in out or RANK.get(rec["status"], 0) >= RANK.get(out[did]["status"], 0):  # unknown status: as a timeout
                out[did] = rec
            elif retryable(out[did]) and rec["status"] == "nrc" and not retryable(rec):
                out[did] = rec  # a definitive refusal replaces an older transient one
    for did, rec in out.items():  # no reader sees the private bytes that older runs hold
        name = "%04X:%04X" % (target, did)
        if partly_private(name) and isinstance(rec.get("data"), str):
            out[did] = {**rec, "data": screen_partly(name, rec["data"])}
    if cache:
        _SCANS_CACHE[key] = (files + clear_files, out)
    return out


def known_ok(target: int, allow_caution: bool = False) -> list[int]:
    """DIDs that answered OK on this module, minus blocked reads (an old or hand-made record must not revive
    one) and, unless allowed, caution reads."""
    return sorted(d for d, r in load_scans(target).items()
                  if r["status"] == "ok" and not blocked_reason(target, d)
                  and (allow_caution or not caution_reason(target, d)))


LEGACY = re.compile(r"^([0-9A-F]{4}) ([0-9A-F]{4}) (OK ([0-9a-f]*)|NRC ([0-9A-F]{2})|NACK ([0-9A-F]{2})|no response)\s*$")


def parse_legacy_line(line: str) -> dict | None:
    """'1601 2B24 OK 00010000' / '... NRC 31' / '... NACK 03' / '... no response' from 2026-11-10 reads."""
    m = LEGACY.match(line.strip())
    if not m:
        return None
    rec = {"tgt": m.group(1), "did": m.group(2)}
    if m.group(3).startswith("OK"):
        rec.update(status="ok", data=m.group(4))
    elif m.group(5):
        rec.update(status="nrc", code=m.group(5))
    elif m.group(6):
        rec.update(status="nack", code=m.group(6))
    else:
        rec.update(status="timeout")
    return rec


def import_legacy(paths: list[str], date: str) -> dict[str, int]:
    """Convert legacy sweep text files into runs/<date>/scan-<TGT>.jsonl. Returns counts per module."""
    counts: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()
    for path in paths:
        with open(path) as f:
            for line in f:
                rec = parse_legacy_line(line)
                if rec is None or (rec["tgt"], rec["did"]) in seen:
                    continue
                seen.add((rec["tgt"], rec["did"]))
                did = int(rec["did"], 16)
                if rec.get("data") and (hides_text(did) or partly_private("%s:%s" % (rec["tgt"], rec["did"]))):
                    try:
                        rec["data"] = stored_value(did, bytes.fromhex(rec["data"]), int(rec["tgt"], 16))
                    except ValueError:  # odd-length hex: nothing of it is kept, and what is stored still reads as hex
                        rec["data"] = "00" * ((len(rec["data"]) + 1) // 2)
                rec.update(t=date, src=os.path.basename(path))
                append_jsonl(scan_path(int(rec["tgt"], 16), date), rec)
                counts[rec["tgt"]] = counts.get(rec["tgt"], 0) + 1
    return counts


_LEGACY_HEADER = re.compile(r"^(\d\d:\d\d:\d\d) connected \((?:(\d+) reads per pass|(\S+) DIDs? (\S+)) every ")
_LEGACY_READING = re.compile(r"^(\d\d:\d\d:\d\d) (?:(?:([0-9A-F]{4}):)?([0-9A-F]{4}) )?((?:CHANGE )?\S.*)$")


def legacy_watch(lines) -> tuple[list[str], int]:
    """A poll log of 2026-11-10 (made before the tool) as `p4 watch` writes one, and how many of its lines were not understood. Those logs name the
    module and, with one DID, the DID in the header only. Lines of identifier DIDs are left out."""
    out: list[str] = []
    bad = 0
    module = only = None
    for line in lines:
        line = line.rstrip()
        if not line:
            continue
        if m := _LEGACY_HEADER.match(line):
            modules = (m[3] or "").replace("0x", "").split(",")
            dids = (m[4] or "").split(",")
            module = modules[0] if len(modules) == 1 and modules[0] else None
            only = dids[0] if len(dids) == 1 and dids[0] else None
            out.append("%s connected: %d reads per pass" % (m[1], int(m[2]) if m[2] else len(modules) * len(dids)))
            continue
        if line.endswith("MUTED (changes on its own; still logged)"):  # a remark without a value; its changes follow as "noisy"
            continue
        if m := re.match(r"(\d\d:\d\d:\d\d) (ERROR .*)", line):
            out.append("%s %s" % (m[1], m[2]))
            continue
        m = _LEGACY_READING.match(line)
        mod, did = (m[2] or module, m[3] or only) if m else (None, None)
        if m is None or not mod or not did:
            bad += 1
        elif not hides_text(int(did, 16)) and not partly_private("%s:%s" % (mod, did)):
            out.append("%s %s:%s %s" % (m[1], mod, did, m[4]))
    return out, bad


def import_legacy_logs(paths: list[str], date: str) -> dict[str, tuple[int, int]]:
    """Convert poll logs into runs/<date>/watch-legacy-<name>.log, leaving any that is already there. Returns lines written and lines not
    understood per new file."""
    done: dict[str, tuple[int, int]] = {}
    for path in paths:
        target = os.path.join(run_dir(date), "watch-legacy-%s" % os.path.basename(path))
        if os.path.exists(target):
            continue
        with open(path) as f:
            lines, bad = legacy_watch(f)
        with open(target, "w") as f:
            f.writelines(x + "\n" for x in lines)
        done[os.path.basename(target)] = (len(lines), bad)
    return done
