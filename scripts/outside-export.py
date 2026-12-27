#!/usr/bin/env python3
"""Save the app's and charger's values from Home Assistant into runs/<date>/outside.jsonl for `./p4 crosscheck`.

    python3 scripts/outside-export.py [--days 7]

Python standard library only; sends GET requests only. Home Assistant keeps about 7 days of history by default, so run
it at least once a week. Running it again adds only what is new.

local/outside.yaml (git-ignored: entity ids can hold part of the VIN) maps our names to entities, one per line:

    app.odometer: {entity_id: sensor.example_odometer, unit: "km"}

Names start with app., screen., charger. or gauge. and are lower-case letters and underscores after that. The address
and a long-lived access token come from HA_URL and HA_TOKEN in the environment, or from the same two lines
(HA_URL=http://..., HA_TOKEN=...) in local/ha-token. The token and the entity ids are never printed.

A time from which Home Assistant had no number ("unavailable", "unknown") is saved as a row with a null value, which
ends the value before it.

Everything is fetched before anything is written, so a failed request changes no file. Each file is replaced whole; if
writing a later day fails, the earlier days are already saved, and running it again completes the rest. Exit 1 with one
line on stderr when something is missing, a request fails, or a name has no numeric history (the other names are saved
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

ROOT = os.environ.get("P4_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = r"(?:app|screen|charger|gauge)\.[a-z]+(?:_[a-z]+)*"  # as OUTSIDE_NAME in tool/p4doip/sources.py
ENTRY = re.compile(r"""(%s):\s*\{\s*entity_id:\s*["']?([a-z_]+\.[a-z0-9_]+)["']?\s*,\s*unit:\s*["']?([^"',{}]+?)["']?\s*\}\s*(?:\#.*)?""" % NAME)
UTC = datetime.timezone.utc


class Failure(Exception):
    """A message that is safe to print."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send the token to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


def read_mapping(path: str) -> dict[str, tuple[str, str]]:
    """name -> (entity id, unit)."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        raise Failure("local/outside.yaml is missing or cannot be read (see the top of this script)") from None
    out: dict[str, tuple[str, str]] = {}
    for i, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = ENTRY.fullmatch(line.strip())
        if not m or m[1] in out:
            raise Failure("local/outside.yaml line %d: expected one `name: {entity_id: ..., unit: ...}` per name" % i)
        out[m[1]] = (m[2], m[3].strip())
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


def fetch(url: str, token: str, name: str, entity: str, unit: str, start: datetime.datetime, end: datetime.datetime) -> tuple[list[dict], bool]:
    """The states of one entity as outside.jsonl rows (null where it had no number), and whether it came with a unit."""
    query = urllib.parse.urlencode({"filter_entity_id": entity, "end_time": end.isoformat(), "minimal_response": ""})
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
    rows = []
    has_unit = False
    for s in (s for states in got for s in states):
        attributes = s.get("attributes")
        theirs = attributes.get("unit_of_measurement") if isinstance(attributes, dict) else None
        has_unit = has_unit or theirs is not None
        if theirs is not None and theirs != unit:
            raise Failure("%s is in %s in Home Assistant, not the unit in local/outside.yaml; nothing was written" % (name, theirs))
        try:
            t = datetime.datetime.fromisoformat(s["last_changed"])
        except (KeyError, TypeError, ValueError):
            raise Failure("Home Assistant sent a state with no time for %s; nothing was written" % name) from None
        if t.tzinfo is None:
            raise Failure("Home Assistant sent a time with no offset for %s; nothing was written" % name)
        try:
            value = float(s.get("state", ""))
        except (TypeError, ValueError):
            value = math.nan  # "unavailable" and the like
        rows.append({"name": name, "t": t.astimezone(UTC).isoformat(timespec="seconds"), "unit": unit,
                     "value": None if not math.isfinite(value) else int(value) if value.is_integer() else value})
    return rows, has_unit


def local_day(row: dict) -> str:
    return datetime.datetime.fromisoformat(row["t"]).astimezone().date().isoformat()


def describe(name: str, rows: list[dict], has_unit: bool, days: list[str]) -> None:
    """What the caller should know about one name: gaps, an assumed unit and days with nothing."""
    gaps = sum(r["value"] is None for r in rows)
    if gaps:
        print("%s: %d state(s) without a number, saved as gaps" % (name, gaps))
    if not rows:
        return
    if not has_unit:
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
    for found, text in ((none, "no data on %s (Home Assistant keeps about 7 days)"), (no_number, "no number on %s"),
                        (same, "no new value on %s")):
        if found:
            print("%s: %s" % (name, text % ", ".join(found)))


def add_rows(path: str, rows: list[dict]) -> int:
    """Append the rows the file does not hold yet, replacing it in one step; returns how many."""
    try:
        with open(path, "rb") as f:
            old = f.read()
    except FileNotFoundError:
        old = b""
    have = set()
    for line in old.splitlines():
        try:
            r = json.loads(line)
            have.add((r["name"], r["t"], r["value"]))
        except (ValueError, KeyError, TypeError):
            continue  # kept as it is; crosscheck counts it
    new = []
    for r in sorted(rows, key=lambda r: (r["t"], r["name"])):
        if (r["name"], r["t"], r["value"]) not in have:
            have.add((r["name"], r["t"], r["value"]))
            new.append(json.dumps(r, sort_keys=True).encode() + b"\n")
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


def export(root: str, days: int) -> list[str]:
    """Fetch, then write; returns the names with no numeric history."""
    mapping = read_mapping(os.path.join(root, "local", "outside.yaml"))
    url, token = credentials(root)
    now = datetime.datetime.now(UTC).replace(microsecond=0)
    # From midnight: Home Assistant repeats the state at the start time as a row, so runs on one day give the same one.
    start = (now - datetime.timedelta(days=days)).replace(hour=0, minute=0, second=0)
    got = {name: fetch(url, token, name, entity, unit, start, now) for name, (entity, unit) in mapping.items()}
    first, today = start.astimezone().date(), now.astimezone().date()
    asked = [(first + datetime.timedelta(days=k)).isoformat() for k in range((today - first).days + 1)]
    by_day: dict[str, list[dict]] = {}
    for name, (rows, has_unit) in got.items():
        describe(name, rows, has_unit, asked)
        for r in rows:
            by_day.setdefault(local_day(r), []).append(r)
    for day, rows in sorted(by_day.items()):
        n = add_rows(os.path.join(root, "runs", day, "outside.jsonl"), rows)
        print("runs/%s/outside.jsonl: %d new of %d" % (day, n, len(rows)))
    return sorted(name for name, (rows, _) in got.items() if all(r["value"] is None for r in rows))


def main() -> int:
    p = argparse.ArgumentParser(description="Save app and charger values from Home Assistant for ./p4 crosscheck.")
    p.add_argument("--days", type=int, default=7, help="days of history to ask for (default 7)")
    args = p.parse_args()
    if not 1 <= args.days <= 366:
        p.error("--days takes 1 to 366")
    try:
        empty = export(ROOT, args.days)
    except Failure as e:
        print("outside-export: %s" % e, file=sys.stderr)
        return 1
    except OSError as e:
        print("outside-export: could not write (%s)" % (e.strerror or type(e).__name__), file=sys.stderr)
        return 1
    if empty:
        print("outside-export: no numeric history for %s: check local/outside.yaml" % ", ".join(empty), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
