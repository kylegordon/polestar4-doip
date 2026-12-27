#!/usr/bin/env python3
"""Save the app's and charger's values from Home Assistant into runs/<date>/outside.jsonl for `./p4 crosscheck`.

    python3 scripts/outside-export.py [--days 7]          # asks Home Assistant itself, with a token
    ./p4 outside local/ha-history/asc.json local/ha-history/desc.json    # from a session's connector results

Python standard library only; sends GET requests only. Home Assistant keeps about 7 days of history by default, so run
it at least once a week. Running it again adds only what is new.

Without a token, a session with a Home Assistant connector fetches the history itself, before `./p4 crosscheck`:
1. ha_get_history with every entity_id in local/outside.yaml, start_time "9d", limit 1000, order "asc".
2. The same call with order "desc". Together they hold up to 2,000 rows of each entity.
Results this long are not shown: the client saves each to a file. Copy the two files over
local/ha-history/asc.json and desc.json (git-ignored: they hold entity ids) and run `./p4 outside` as above, within the
hour. A result short enough to be shown goes into its file as shown. It refuses, writing nothing, when a name is missing,
when the files are not from one fetch (their time windows differ by over 15 minutes), or when rows are missing between
them. For missing rows, fetch the next page of that entity alone from the newest-first call (order "desc", only its
entity_id, offset as next_offset says) and pass that file too: the nightly purge cannot shift newest-first offsets. Do
not shorten start_time: the older days would be left out.

local/outside.yaml (git-ignored: entity ids can hold part of the VIN) maps our names to entities, one per line:

    app.odometer: {entity_id: sensor.example_odometer, unit: "km"}
    app.locked: {entity_id: lock.example, on: "locked", off: "unlocked"}

The second form is a state series: the word given as on is saved as 1, the one given as off as 0, with the unit
"on/off". Name both words as Home Assistant records them (a lock-class binary_sensor is "off" when locked, so prefer
the lock entity).

Names start with app., screen., charger. or gauge. and are lower-case letters and underscores after that. The address
and a long-lived access token come from HA_URL and HA_TOKEN in the environment, or from the same two lines
(HA_URL=http://..., HA_TOKEN=...) in local/ha-token. The token and the entity ids are never printed.

A time from which Home Assistant had no number ("unavailable", "unknown"), or a state series had neither of its two
words, is saved as a row with a null value, which ends the value before it.

Everything is fetched before anything is written, so a failed request changes no file. Each file is replaced whole; if
writing a later day fails, the earlier days are already saved, and running it again completes the rest. Exit 1 with one
line on stderr when something is missing, a request fails, or a name has no usable history (the other names are saved
then).
"""
import argparse
import datetime
import http.client
import json
import math
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

ROOT = os.environ.get("P4_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = r"(?:app|screen|charger|gauge)\.[a-z]+(?:_[a-z]+)*"  # as OUTSIDE_NAME in tool/p4doip/sources.py
HEAD = r"""(%s):\s*\{\s*entity_id:\s*["']?([a-z_]+\.[a-z0-9_]+)["']?\s*,\s*""" % NAME
TAIL = r"""\s*\}\s*(?:\#.*)?"""
ENTRY = re.compile(HEAD + r"""unit:\s*["']?([^"',{}]+?)["']?""" + TAIL)
STATE_ENTRY = re.compile(HEAD + r"""on:\s*["']?([^"',{}]+?)["']?\s*,\s*off:\s*["']?([^"',{}]+?)["']?""" + TAIL)
STATE_UNIT = "on/off"
NO_VALUE = ("unavailable", "unknown", "")  # what Home Assistant records when it has nothing to say
SAME_FETCH = datetime.timedelta(minutes=15)  # saved connector results this close together belong to one fetch
FRESH = datetime.timedelta(hours=1)          # older ones are saved, but lack what has happened since
UTC = datetime.timezone.utc


class Entry(NamedTuple):
    entity: str
    unit: str
    words: tuple[str, str] | None = None  # (off, on) for a state series


class Failure(Exception):
    """A message that is safe to print."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send the token to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


def read_mapping(path: str) -> dict[str, Entry]:
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        raise Failure("local/outside.yaml is missing or cannot be read (see the top of this script)") from None
    out: dict[str, Entry] = {}
    for i, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m, state = ENTRY.fullmatch(line.strip()), STATE_ENTRY.fullmatch(line.strip())
        if state and state[3] != state[4] and not {state[3], state[4]} & set(NO_VALUE):
            name, entry = state[1], Entry(state[2], STATE_UNIT, (state[4], state[3]))
        elif m:
            name, entry = m[1], Entry(m[2], m[3].strip())
        else:
            name, entry = "", None
        if entry is None or name in out:
            raise Failure("local/outside.yaml line %d: expected one `name: {entity_id: ..., unit: ...}` or "
                          "`name: {entity_id: ..., on: ..., off: ...}` (two different states) per name" % i)
        out[name] = entry
    if not out:
        raise Failure("local/outside.yaml names nothing to export")
    return out


def credentials(root: str) -> tuple[str, str]:
    saved = {}
    try:
        with open(os.path.join(root, "local", "ha-token"), encoding="utf-8") as f:
            for line in f:
                key, _, value = line.strip().partition("=")
                saved[key] = value.strip()
    except FileNotFoundError:
        pass
    except (OSError, UnicodeDecodeError):
        raise Failure("local/ha-token cannot be read") from None
    url, token = (os.environ.get(k) or saved.get(k, "") for k in ("HA_URL", "HA_TOKEN"))
    if not url or not token:
        raise Failure("no %s: set it in the environment or in local/ha-token" % " or ".join(
            k for k, v in (("HA_URL", url), ("HA_TOKEN", token)) if not v))
    if not re.fullmatch(r"https?://[^\s/]+/?", url):
        raise Failure("HA_URL must look like http://host:8123")
    if not re.fullmatch(r"[\x21-\x7e]+", token):
        raise Failure("HA_TOKEN holds a space or another character no token has")
    return url.rstrip("/"), token


def fetch(url: str, token: str, name: str, entry: Entry, start: datetime.datetime, end: datetime.datetime) -> "Series":
    """One entity's history from Home Assistant."""
    query = urllib.parse.urlencode({"filter_entity_id": entry.entity, "end_time": end.isoformat(), "minimal_response": ""})
    req = urllib.request.Request("%s/api/history/period/%s?%s" % (url, urllib.parse.quote(start.isoformat()), query),
                                 headers={"Authorization": "Bearer " + token, "Accept": "application/json"}, method="GET")
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=60) as r:
            got = json.load(r)
    except urllib.error.HTTPError as e:
        raise Failure("Home Assistant answered HTTP %d for %s; nothing was written" % (e.code, name)) from None
    except (OSError, ValueError, http.client.HTTPException) as e:  # their text can hold the address or entity id
        raise Failure("Home Assistant request failed for %s (%s); nothing was written" % (name, type(e).__name__)) from None
    if not isinstance(got, list) or not all(isinstance(x, list) and all(isinstance(s, dict) for s in x) for x in got):
        raise Failure("Home Assistant sent something other than history for %s; nothing was written" % name)
    return to_series(name, entry, [s for states in got for s in states])


class Series(NamedTuple):
    rows: list[dict]     # outside.jsonl rows; value None where there is none
    has_unit: bool       # Home Assistant gave the unit
    other: set[str]      # a state series' states that are neither of its words nor "no value"


def number(state: object) -> float | None:
    try:
        value = float(state)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None  # "unavailable" and the like
    if not math.isfinite(value):
        return None
    return int(value) if value.is_integer() else value


def to_series(name: str, entry: Entry, states: list[dict]) -> Series:
    """The states of one entity, as Home Assistant's history gives them, as rows."""
    rows = []
    has_unit = False
    other: set[str] = set()
    for s in states:
        attributes = s.get("attributes")
        theirs = attributes.get("unit_of_measurement") if isinstance(attributes, dict) else None
        has_unit = has_unit or theirs is not None
        if theirs is not None and theirs != entry.unit:
            raise Failure("%s is in %s in Home Assistant, not the unit in local/outside.yaml; nothing was written" % (name, theirs))
        try:
            t = datetime.datetime.fromisoformat(s["last_changed"])
        except (KeyError, TypeError, ValueError):
            raise Failure("Home Assistant sent a state with no time for %s; nothing was written" % name) from None
        if t.tzinfo is None:
            raise Failure("Home Assistant sent a time with no offset for %s; nothing was written" % name)
        state = s.get("state", "")
        if entry.words is None:
            value = number(state)
        else:
            value = entry.words.index(state) if state in entry.words else None
            if value is None and state not in NO_VALUE:
                # words only: a mistaken entity could hold a VIN, a position or a long place name
                other.add(state if isinstance(state, str) and re.fullmatch(r"[A-Za-z_][A-Za-z_ ]{0,19}", state) else "(not a word)")
        rows.append({"name": name, "t": t.astimezone(UTC).isoformat(timespec="seconds"), "unit": entry.unit, "value": value})
    return Series(rows, has_unit, other)


def local_day(row: dict) -> str:
    return datetime.datetime.fromisoformat(row["t"]).astimezone().date().isoformat()


def describe(name: str, entry: Entry, series: Series, days: list[str]) -> None:
    """What the caller should know about one name: gaps, an assumed unit and days with nothing."""
    rows, has_unit = series.rows, series.has_unit
    gaps = sum(r["value"] is None for r in rows)
    if gaps:
        print("%s: %d state(s) without a %s, saved as gaps" % (name, gaps, "value" if entry.words else "number"))
    if series.other:
        print("%s: states that are neither of its two words: %s" % (name, ", ".join(sorted(series.other))))
    if not rows:
        return
    if not has_unit and not entry.words:
        print("%s: Home Assistant gives no unit; %s from local/outside.yaml assumed" % (name, rows[0]["unit"]))
    by_day: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda r: r["t"]):
        by_day.setdefault(local_day(r), []).append(r)
    none: list[str] = []
    no_number: list[str] = []
    same: list[str] = []
    last: dict | None = None  # the newest row so far
    for d in sorted({*days, *by_day}):
        got = by_day.get(d, [])
        last = got[-1] if got else last
        if d in days and all(r["value"] is None for r in got):
            (none if last is None else no_number if last["value"] is None else same).append(d)
    for found, text in ((none, "no data on %s (Home Assistant keeps about 7 days)"), (no_number, "no value on %s"),
                        (same, "no new value on %s")):
        if found:
            print("%s: %s" % (name, text % ", ".join(found)))


def add_rows(path: str, rows: list[dict]) -> int:
    """Append the rows the file does not hold yet, replacing it in one step; returns how many. Of several states of one
    name in one second the last counts, as it does when crosscheck reads the file."""
    try:
        with open(path, "rb") as f:
            old = f.read()
    except FileNotFoundError:
        old = b""
    have = {}
    for line in old.splitlines():
        try:
            r = json.loads(line)
            have[r["name"], r["t"]] = r["value"]
        except (ValueError, KeyError, TypeError):
            continue  # kept as it is; crosscheck counts it
    want = {(r["name"], r["t"]): r for r in sorted(rows, key=lambda r: (r["t"], r["name"]))}  # a stable sort
    new = [json.dumps(r, sort_keys=True).encode() + b"\n" for k, r in want.items() if k not in have or have[k] != r["value"]]
    if not new:
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".outside-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(old + (b"\n" if old and not old.endswith(b"\n") else b"") + b"".join(new))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return len(new)


def save(root: str, mapping: dict[str, Entry], got: dict[str, Series], asked: list[str]) -> list[str]:
    """Write every series to its run days; returns the names with no usable history."""
    by_day: dict[str, list[dict]] = {}
    for name, series in got.items():
        describe(name, mapping[name], series, asked)
        for r in series.rows:
            by_day.setdefault(local_day(r), []).append(r)
    for day, rows in sorted(by_day.items()):
        n = add_rows(os.path.join(root, "runs", day, "outside.jsonl"), rows)
        print("runs/%s/outside.jsonl: %d new of %d" % (day, n, len(rows)))
    return sorted(name for name, series in got.items() if all(r["value"] is None for r in series.rows))


def moment(text: str) -> datetime.datetime:
    t = datetime.datetime.fromisoformat(text)
    if t.tzinfo is None:
        raise ValueError("no offset")
    return t.astimezone(UTC)


def pages(paths: list[str]) -> tuple[dict[str, list[tuple[str, dict]]], list[tuple[datetime.datetime, datetime.datetime]]]:
    """entity id -> (order, its part of one ha_get_history response) from each file that has it, and every file's time
    window."""
    out: dict[str, list[tuple[str, dict]]] = {}
    windows = []
    for i, path in enumerate(paths, 1):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)["data"]
            order = data["query_params"]["order"]
            windows.append((moment(data["period"]["start"]), moment(data["period"]["end"])))
            for e in data["entities"]:
                if order not in ("asc", "desc"):
                    raise ValueError("order")
                for s in e["states"]:
                    moment(s["last_changed"])
                out.setdefault(e["entity_id"], []).append((order, {"states": e["states"], "offset": int(e["offset"]),
                                                                   "has_more": bool(e["has_more"])}))
        except (OSError, ValueError, KeyError, TypeError):
            raise Failure("file %d is missing or is not a saved ha_get_history result; nothing was written" % i) from None
    return out, windows


def whole(name: str, got: list[tuple[str, dict]]) -> list[dict]:
    """One entity's states in time order from its pages of one fetch, which must hold all of them."""
    states = {(s["last_changed"], str(s.get("state"))): s for _, page in got for s in page["states"]}
    chains = []  # per order: the rows from the first page on without a break, and whether they reach the end
    for order in ("asc", "desc"):
        rows: list[dict] = []
        done = False
        for page in sorted((p for o, p in got if o == order), key=lambda p: p["offset"]):
            if page["offset"] > len(rows):
                break
            rows[page["offset"]:] = page["states"]
            done = not page["has_more"]
        chains.append((rows, done))
    if not any(done for _, done in chains):
        # Cut short: the oldest rows of the newest-first result must reach into the oldest-first one.
        first, last = ([moment(s["last_changed"]) for s in rows] for rows, _ in chains)
        if not first or not last or min(last) > max(first):
            raise Failure("%s: rows are missing between the oldest-first and the newest-first result; nothing was written" % name)
    return sorted(states.values(), key=lambda s: moment(s["last_changed"]))


def from_history(root: str, paths: list[str]) -> list[str]:
    """export() from saved connector results instead of requests."""
    mapping = read_mapping(os.path.join(root, "local", "outside.yaml"))
    found, windows = pages(paths)
    starts, ends = zip(*windows)
    if max(starts) - min(starts) > SAME_FETCH or max(ends) - min(ends) > SAME_FETCH:
        raise Failure("these files are not from one fetch (their time windows differ): fetch again; nothing was written")
    missing = sorted(n for n, e in mapping.items() if e.entity not in found)
    if missing:
        raise Failure("no history for %s in these files; nothing was written" % ", ".join(missing))
    got = {name: to_series(name, e, whole(name, found[e.entity])) for name, e in mapping.items()}
    end = max(ends)
    print("history up to %s" % end.astimezone().isoformat(timespec="minutes"))
    days = sorted({local_day(r) for series in got.values() for r in series.rows})
    asked = []
    if days:
        first = max(datetime.date.fromisoformat(days[0]), min(starts).astimezone().date())
        asked = [(first + datetime.timedelta(days=k)).isoformat() for k in range((end.astimezone().date() - first).days + 1)]
    empty = save(root, mapping, got, asked)
    if datetime.datetime.now(UTC) - end > FRESH:
        raise Failure("saved, but these results are over an hour old and lack what happened since: fetch the history again")
    return empty


def export(root: str, days: int) -> list[str]:
    """Fetch, then write; returns the names with no usable history."""
    mapping = read_mapping(os.path.join(root, "local", "outside.yaml"))
    url, token = credentials(root)
    now = datetime.datetime.now(UTC).replace(microsecond=0)
    # From midnight: Home Assistant repeats the state at the start time as a row, so runs on one day give the same one.
    start = (now - datetime.timedelta(days=days)).replace(hour=0, minute=0, second=0)
    got = {name: fetch(url, token, name, entry, start, now) for name, entry in mapping.items()}
    first, today = start.astimezone().date(), now.astimezone().date()
    asked = [(first + datetime.timedelta(days=k)).isoformat() for k in range((today - first).days + 1)]
    return save(root, mapping, got, asked)


def main() -> int:
    p = argparse.ArgumentParser(description="Save app and charger values from Home Assistant for ./p4 crosscheck.")
    p.add_argument("--days", type=int, default=7, help="days of history to ask for (default 7)")
    p.add_argument("--history", nargs="+", metavar="FILE", help="saved ha_get_history results to read instead")
    args = p.parse_args()
    if not 1 <= args.days <= 366:
        p.error("--days takes 1 to 366")
    try:
        empty = from_history(ROOT, args.history) if args.history else export(ROOT, args.days)
    except Failure as e:
        print("outside-export: %s" % e, file=sys.stderr)
        return 1
    except OSError as e:
        print("outside-export: could not write (%s)" % (e.strerror or type(e).__name__), file=sys.stderr)
        return 1
    if empty:
        print("outside-export: no usable history for %s: check local/outside.yaml" % ", ".join(empty), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
