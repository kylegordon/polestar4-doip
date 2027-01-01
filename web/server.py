"""Static pages from /srv plus /live.json: values and history from the newest watch log."""
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

W = os.environ.get("P4_WEB_W", "/w")
SRV = os.environ.get("P4_WEB_OUT", "/srv")
HOST = os.environ.get("P4_WEB_HOST", "127.0.0.1")  # localhost by default: the pages hold car data
PORT = int(os.environ.get("P4_WEB_PORT", "8088"))
for _p in (os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tool"), os.path.join(W, "tool")):  # as in gen.py
    if os.path.isdir(os.path.join(_p, "p4doip")):
        sys.path.insert(0, _p)
        break
from p4doip.privacy import screen_line  # noqa: E402
HIST = 600  # points kept per DID
# The drive and charge table (./p4 trips) reads all of runs/: it is made by its own process, at most this often.
TRIPS_EVERY = 600
TRIPS_INDEX = os.environ.get("P4_INDEX", "/tmp/p4-web-runs.sqlite")   # the project is mounted read-only, and /srv is served
# Watch lines carry milliseconds since 2026-12-27 ("10:00:00.123"): read to the whole second, like the older logs.
LINE = re.compile(r"(?:(\d{4}-\d\d-\d\d)T)?(\d\d:\d\d:\d\d)(?:\.\d+)?([+-]\d\d:\d\d)? ([0-9A-F]{4}:[0-9A-F]{4}) (.*)")
FRACTION = re.compile(r"^((?:\d{4}-\d\d-\d\dT)?\d\d:\d\d:\d\d)\.\d+")
EXTRA = re.compile(r"\[([^\]=]+)=([^\]]*)\]")
NUM = re.compile(r"-?\d+(?:\.\d+)?")

lock = threading.Lock()
state = {"file": None, "pos": 0, "keys": {}, "events": []}
MATRIX = re.compile(r"^(?:\d{4}-\d\d-\d\dT)?(\d\d:\d\d:\d\d)(?:\.\d+)?(?:[+-]\d\d:\d\d)? (1BB[34]):7022 (.*)$")
MATRIX_HEX = re.compile(r"[0-9a-f]{64}")
NO_DATA = "ff" * 32  # drawn grey: the lamp did not answer (NRC, timeout) on that read
SPEED = re.compile(r"^(?:\d{4}-\d\d-\d\dT)?(\d\d:\d\d:\d\d)(?:\.\d+)?(?:[+-]\d\d:\d\d)? (1631:D003|1601:E36E) (.*)$")
SPEED_SCALE = {"1631:D003": 0.0140625, "1601:E36E": 1 / 256}  # km/h per count (catalogue vehicle_speed, vddm_speed)


def speed_value(key, rest):
    """km/h from a watch line's new value, or None if the read failed."""
    new = rest.rsplit("-> ", 1)[1] if "-> " in rest else rest
    m = re.match(r"[0-9a-f]{4}\b", new)
    return round(int(m.group(), 16) * SPEED_SCALE[key], 1) if m else None
matrix_lock = threading.Lock()
matrix_cache = {}  # path -> ((mtime, size), frames)


def matrix_value(rest):
    """New value of a watch line (plain, CHANGE, noisy, baseline-noise, MUTED after ... -> new); NO_DATA if not hex."""
    new = rest.rsplit("-> ", 1)[1] if "-> " in rest else rest
    m = MATRIX_HEX.match(new)
    return m.group() if m else NO_DATA


def matrix_logs():
    """Every watch log with headlamp matrix readings: [{name, frames: [[HH:MM:SS, lamp, 32-byte hex]], speed: [[HH:MM:SS, km/h]]}].

    Speed comes from 1631:D003, or 1601:E36E in logs that do not have D003. Oldest log first."""
    out = []
    for p in sorted(glob.glob(W + "/runs/*/watch-*.log")):
        try:
            st = os.stat(p)
            mt = (st.st_mtime, st.st_size)
            if p not in matrix_cache or matrix_cache[p][0] != mt:
                frames, speeds = [], {"1631:D003": [], "1601:E36E": []}
                with open(p, errors="replace") as f:
                    for ln in f:
                        ln = ln.rstrip("\n")
                        m = MATRIX.match(ln)
                        if m:
                            frames.append([m.group(1), m.group(2), matrix_value(m.group(3))])
                            continue
                        m = SPEED.match(ln)
                        if m:
                            speeds[m.group(2)].append([m.group(1), speed_value(m.group(2), m.group(3))])
                matrix_cache[p] = (mt, frames, speeds["1631:D003"] or speeds["1601:E36E"])
        except OSError:
            continue
        if matrix_cache[p][1]:
            out.append({"name": "%s/%s" % (p.split("/")[-2], os.path.basename(p)), "frames": matrix_cache[p][1], "speed": matrix_cache[p][2]})
    return out


CHARGE_LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?([+-]\d\d:\d\d)? 1635:(4801|4802|497C|489C|EE83|DA31) (.*)$")
CHARGE_GAP = 900  # s between readings that starts a new charge session
CHARGE_LOG = re.compile(r"watch-(?:.*-)?charge(?:-.*)?\.log$")  # charge watches, not chargelid/discharge
CHARGE_HEX = {"4801": 4, "4802": 4, "497C": 4, "489C": 8, "EE83": 112, "DA31": 440}  # full-length values only
charge_cache = {}  # path -> ((mtime, size), [[epoch, did, hex]])


def u16s(h, count):
    """Big-endian u16 words from hex, dropping 0xFFFF padding."""
    return [w for w in (int(h[i:i + 4], 16) for i in range(0, min(len(h), count * 4) - 3, 4)) if w != 0xFFFF]


def charge_point(cur):
    """One sample from the latest value of each DID (catalogue decodes: hv_soc, pack_current, pack_voltage,
    charge_power_limit_kw, pack_temperatures, cell_group_voltages)."""
    p = {}
    if "4801" in cur:
        p["soc"] = round(int(cur["4801"][:4], 16) * 0.002, 2)
    if "4802" in cur:
        p["amps"] = round(int(cur["4802"][:4], 16) * 0.1 - 1638.4, 1)
    if "497C" in cur:
        p["volts"] = round(int(cur["497C"][:4], 16) * 0.01, 1)
    if "amps" in p and "volts" in p:
        p["kw"] = round(-p["amps"] * p["volts"] / 1000, 1)  # + = into the pack
    if "489C" in cur:
        p["limit"] = round(int(cur["489C"][:8], 16) * 0.000001, 1)
    t = u16s(cur.get("EE83", ""), 28)
    if t:
        p["tmin"], p["tmax"] = round(min(t) * 0.01 - 50, 1), round(max(t) * 0.01 - 50, 1)
    c = u16s(cur.get("DA31", ""), 110)
    if c:
        p["cmin"], p["cmax"] = min(c) / 1000, max(c) / 1000
    return p


def charge_sessions():
    """Charge sessions from every charge watch log, newest first: [{start, end, points: [{t, soc, kw, ...}]}].

    Watch logs record changes only, so a point is emitted at every charge-DID line once a current (4802) has been seen,
    from the latest value of each DID; lines in the same second share one point."""
    reads = []
    for p in sorted(glob.glob(W + "/runs/*/watch-*charge*.log")):
        if not CHARGE_LOG.search(os.path.basename(p)):
            continue
        try:
            st = os.stat(p)
            mt = (st.st_mtime, st.st_size)
            if p not in charge_cache or charge_cache[p][0] != mt:
                rows = []
                with open(p, errors="replace") as f:
                    for ln in f:
                        m = CHARGE_LINE.match(ln.rstrip("\n"))
                        if not m:
                            continue
                        rest = m.group(4)
                        new = rest.rsplit("-> ", 1)[1] if "-> " in rest else rest
                        try:  # honours the logged offset; whole seconds
                            ep = datetime.datetime.fromisoformat(m.group(1) + (m.group(2) or "")).timestamp()
                        except ValueError:
                            continue
                        h = re.match(r"[0-9a-f]+", new)
                        ok = h is not None and len(h.group()) >= CHARGE_HEX[m.group(3)]
                        rows.append([ep, m.group(3), h.group() if ok else None])  # None: failed or short read
                charge_cache[p] = (mt, rows)
        except OSError:
            continue
        reads += charge_cache[p][1]
    reads.sort(key=lambda r: r[0])
    sessions, cur, last = [], {}, None
    for ep, did, h in reads:
        if last is None or ep - last > CHARGE_GAP:
            sessions.append([])
            cur = {}
        last = ep
        if h is None:
            cur.pop(did, None)  # a failed read must not leave the old value in use; the next point shows the gap
        else:
            cur[did] = h
        if "4802" in cur:
            pt = charge_point(cur)
            pt["t"] = time.strftime("%H:%M:%S", time.localtime(ep))
            pt["e"] = ep
            if sessions[-1] and sessions[-1][-1]["e"] == ep:
                sessions[-1][-1] = pt
            else:
                sessions[-1].append(pt)
    out = []
    for s in sessions:
        if s:
            out.append({"start": time.strftime("%Y-%m-%d %H:%M", time.localtime(s[0]["e"])),
                        "end": time.strftime("%H:%M:%S", time.localtime(s[-1]["e"])), "points": s})
    return out[::-1]


trips_lock = threading.Lock()
trips_state = {"table": None, "error": None, "at": 0.0, "made": None, "building": False}


def trips_build():
    """Run `p4 trips --json` over the mounted project and keep what it says; a failure keeps the last table and says why."""
    env = dict(os.environ, PYTHONPATH=os.path.join(W, "tool"), P4_ROOT=W, P4_INDEX=TRIPS_INDEX)
    table, error = None, None
    try:
        r = subprocess.run([sys.executable, "-m", "p4doip", "trips", "--json"], env=env, capture_output=True, text=True, timeout=1800)
        if r.stderr:
            print(r.stderr, end="", file=sys.stderr)    # a traceback, or the loader saying it had no index on disk
        if r.returncode:     # negative: killed by that signal
            error = "exit %d: %s" % (r.returncode, (r.stderr.strip().splitlines() or ["no message"])[-1])
        else:
            table = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as ex:
        error = repr(ex)
    if error:
        print("drive and charge table: %s" % error, file=sys.stderr)
    with trips_lock:
        trips_state.update(building=False, error=error, at=time.time())
        if table is not None:
            trips_state.update(table=table, made=time.time())


def trips_status():
    """The last table made, starting a new one in the background when it is old. The first answer has none yet."""
    with trips_lock:
        if not trips_state["building"] and time.time() - trips_state["at"] > TRIPS_EVERY:
            trips_state["building"] = True
            threading.Thread(target=trips_build, daemon=True).start()
        t = trips_state["table"]
        return {"sections": t["sections"] if t else None, "error": trips_state["error"], "building": trips_state["building"],
                "made": trips_state["made"]}


def numeric(val, extra):
    if extra:
        first = extra.split(";", 1)[0].strip()  # the first signal's value only, not the next signal's id
        if first.startswith("not available"):
            return None
        m = NUM.search(first)
        if m:
            return float(m.group())
    if re.fullmatch(r"[0-9a-f]{1,8}", val or ""):
        return float(int(val, 16))
    return None


# Glance page (now.html): what the unattended scanner is doing, plus a few headline values.
NOW_SIGNALS = (("Speed", ("1631:D003", "1601:E36E")), ("Park", ("1201:D938",)), ("Power mode", (":DD0A",)),
               ("Battery", ("1635:4801",)), ("Pack current", ("1635:4802",)), ("12 V", ("1635:4947", "1656:4947")),
               ("AC charge", ("1650:EE1C",)))
NOW_LOG_LINES = 8
# How long each run.sh state may go without a fresh progress or log write before the page calls the scanner overdue
# (run.sh may have been killed without logging "stopped"). Only run.sh's unattended.* files are read, not p4 sweep's.
NOW_GRACE = 120
NOW_SCAN_MAX = 5400  # run.sh SCAN_MAX_SECS
NOW_IDLE_MAX = 300  # idle rewrites progress every ~60 s
NOW_ASLEEP_MAX = 660  # "still waiting for the gateway" every 300 s
STOPPED = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d stopped$")
WATCH_SECS = re.compile(r"\((\d+)s\)$")


def mtime(path):
    """File mtime, or None if the file vanished between the glob and the stat."""
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def newest_run_file(pattern):
    """(path, mtime) of the newest runs/<day>/<pattern> file, or (None, None)."""
    found = [(m, f) for f in glob.glob(W + "/runs/*/" + pattern) for m in [mtime(f)] if m is not None]
    if not found:
        return None, None
    m, f = max(found)
    return f, m


def tail(path, n):
    """Last n lines of a text file (reads at most the last 64 KiB)."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - 65536))
        return f.read().decode(errors="replace").splitlines()[-n:]


def overdue(secs, limit):
    return secs is not None and secs > limit


def scanner_state(lines, current, since_age=None, log_age=None):
    """(state, label) from the scanner log's last gateway event and the progress file's current task.

    since_age: seconds since run.sh wrote the current task; log_age: seconds since its log changed. A task that has
    run past its own time limit means run.sh probably died without logging "stopped"."""
    gw = None
    for ln in lines:
        if "waiting for the gateway" in ln:
            gw = "down"
        elif "gateway answers" in ln:
            gw = "up"
        elif " start (pid" in ln:
            gw = None
        elif STOPPED.match(ln):
            gw = "stopped"
    if gw == "stopped":
        return "stopped", "Scanner stopped"
    def mins(x):
        return "%d min" % (x // 60) if x is not None else "?"

    if gw == "down" or (gw is None and current.startswith("waiting for the car")):
        if overdue(log_age, NOW_ASLEEP_MAX):
            return "silent", "Scanner silent for %s" % mins(log_age)
        return "asleep", "Car asleep or not connected"
    m = WATCH_SECS.search(current)
    if current.startswith("watch "):
        if m and overdue(since_age, int(m.group(1)) + NOW_GRACE):
            return "silent", "Scanner overdue: %s started %s ago" % (current, mins(since_age))
        if current.startswith("watch charge"):
            return "charging", "Charging: charge watch"
        return "watching", "Watching: " + current[6:]
    if current.startswith("scan "):
        slot = current[5:]
        if slot.endswith(" finished"):
            if overdue(since_age, NOW_IDLE_MAX):
                return "silent", "Scanner silent for %s" % mins(since_age)
            return "scanning", "Finished scan " + slot[:-len(" finished")]
        if overdue(since_age, NOW_SCAN_MAX + NOW_GRACE):
            return "silent", "Scanner overdue: %s started %s ago" % (current, mins(since_age))
        return "scanning", "Scanning " + slot
    if current.startswith("idle"):
        if overdue(since_age, NOW_IDLE_MAX):
            return "silent", "Scanner silent for %s" % mins(since_age)
        return "idle", "Connected, parked: idle"
    if gw == "up":  # gateway answered, progress not rewritten yet (seconds normally)
        if overdue(log_age, NOW_IDLE_MAX + NOW_GRACE):
            return "silent", "Scanner silent for %s" % mins(log_age)
        return "idle", "Connected"
    return "unknown", current or "No scanner status yet"


def read_age(day, t, off, now):
    """Seconds since a watch read: the line's own date and UTC offset when it has them, else local time."""
    try:
        if off:
            return now - datetime.datetime.fromisoformat("%sT%s%s" % (day, t, off)).timestamp()
        return now - time.mktime(time.strptime("%s %s" % (day, t), "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return None


def now_signals(keys, now):
    """Headline values from the newest watch log: the newest-read candidate key for each label."""
    out = []
    for label, cands in NOW_SIGNALS:
        hit = None
        for c in cands:
            for k in (sorted(x for x in keys if x.endswith(c)) if c.startswith(":") else [c]):
                v = keys.get(k)
                age = read_age(v.get("day", ""), v.get("t", ""), v.get("off", ""), now) if v else None
                if v and (hit is None or (age is not None and (hit[2] is None or age < hit[2]))):
                    hit = (k, v, age)
        if hit:
            k, v, age = hit
            out.append({"label": label, "key": k, "value": v.get("value", ""), "decoded": v.get("decoded", ""), "age": age})
    return out


HEARTBEAT_KEYS = ("t", "job", "job_ends", "recording", "recorder", "car_awake", "last_pull", "battery", "mains", "disk_gb",
                  "bluetooth", "radio", "sent", "not_sent", "test")


def laptop_status(now):
    """The in-car laptop's own heartbeat (local/sup/heartbeat.json) with its age, or None where nothing writes one."""
    try:
        with open(W + "/local/sup/heartbeat.json") as f:
            j = json.load(f)
    except FileNotFoundError:
        return None
    if not isinstance(j, dict) or not isinstance(j.get("t"), (int, float)) or not 0 < j["t"] < 1e11:  # NaN and Infinity too
        raise ValueError("no usable time in it")
    out = {k: j.get(k) for k in HEARTBEAT_KEYS}
    out["age"] = now - j["t"]
    return out


QUEUE_JOB_KEYS = ("id", "lane", "type", "label", "who", "state", "waits", "needs", "priority", "tries", "done", "of", "aside", "next", "until")
QUEUE_MAX = 40


def _short(v):
    """A value of the queue file as the page gets it: numbers and flags as they are, text cut, lists of short text, nothing else."""
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v if v == v and abs(v) < 1e11 else None
    if isinstance(v, str):
        return v[:300]
    if isinstance(v, list):
        return [str(x)[:60] for x in v[:12]]
    return None


def queue_status(now):
    """The idle-car job queue as the in-car laptop last wrote it (local/sup/queue.json), with its age, or None where there is
    none. Jobs running, waiting (and for what) and held, the recorder's own scan slots left, and the last jobs that ended."""
    try:
        with open(W + "/local/sup/queue.json") as f:
            j = json.load(f)
    except FileNotFoundError:
        return None
    if not isinstance(j, dict) or not isinstance(j.get("t"), (int, float)) or not 0 < j["t"] < 1e11:  # NaN and Infinity too
        raise ValueError("no usable time in it")
    jobs = j.get("jobs")
    if not isinstance(jobs, list) or not all(isinstance(x, dict) for x in jobs):
        raise ValueError("no list of jobs in it")
    rec, ended, sup = j.get("recorder"), j.get("ended"), j.get("supervisor_t")
    return {"age": now - j["t"], "floor": bool(j.get("floor")),
            # how old the supervisor's own status was when this was written: old means it is not running, and its jobs' rows are stale
            "supervisor_age": j["t"] - sup if isinstance(sup, (int, float)) and 0 < sup < 1e11 else None, "holder": _short(j.get("holder")) if isinstance(j.get("holder"), str) else None,
            "more": max(0, len(jobs) - QUEUE_MAX),
            "jobs": [{k: _short(x.get(k)) for k in QUEUE_JOB_KEYS} for x in jobs[:QUEUE_MAX]],
            "recorder": {k: _short(rec.get(k)) for k in ("left", "total", "next")} if isinstance(rec, dict) else None,
            "ended": [{"id": _short(e.get("id")), "how": _short(e.get("how")),
                       "age": now - e["ended"] if isinstance(e.get("ended"), (int, float)) and 0 < e["ended"] < 1e11 else None}
                      for e in (ended if isinstance(ended, list) else [])[:5] if isinstance(e, dict)]}


def now_status():
    """Everything the glance page shows. Each part fails on its own and says why in errors."""
    now = time.time()
    out = {"now": now, "state": "unknown", "label": "No scanner status yet", "current": "", "since_age": None,
           "scans_done": None, "scans_total": None, "log": [], "log_age": None,
           "watch": None, "watch_age": None, "signals": [], "disk_free_gb": None, "laptop": None, "queue": None, "errors": []}
    p, pm = newest_run_file("unattended.progress.json")
    if p:
        try:
            with open(p) as f:
                j = json.load(f)
            out["current"] = str(j.get("current", ""))
            since = j.get("since")
            out["since_age"] = now - since if isinstance(since, (int, float)) else now - pm
            if j.get("total"):
                out.update(scans_total=j["total"], scans_done=j["total"] - len(j.get("remaining", [])))
        except Exception as ex:  # noqa: BLE001 - shown on the page, never swallowed
            out["errors"].append("progress file unreadable: %s" % ex)
    lines = []
    lg, lm = newest_run_file("unattended.log")
    if lg:
        try:
            lines = tail(lg, 400)
            out["log_age"] = now - lm
        except Exception as ex:  # noqa: BLE001
            out["errors"].append("scanner log unreadable: %s" % ex)
    out["state"], out["label"] = scanner_state(lines, out["current"], out["since_age"], out["log_age"])
    out["log"] = lines[-NOW_LOG_LINES:]
    with lock:
        try:
            update()
        except Exception as ex:  # noqa: BLE001
            out["errors"].append("watch log unreadable: %s" % ex)
        f = state["file"]
        if f:
            m = mtime(f)
            out.update(watch="%s/%s" % (f.split("/")[-2], os.path.basename(f)), watch_age=now - m if m else None)
        out["signals"] = now_signals(state["keys"], now)
    try:
        out["laptop"] = laptop_status(now)
    except Exception as ex:  # noqa: BLE001 - shown on the page
        out["errors"].append("laptop heartbeat unreadable: %s" % ex)
    try:
        out["queue"] = queue_status(now)
    except Exception as ex:  # noqa: BLE001 - shown on the page
        out["errors"].append("job queue unreadable: %s" % ex)
    try:
        st = os.statvfs(W + "/runs")
        out["disk_free_gb"] = round(st.f_bavail * st.f_frsize / 1e9, 1)
    except OSError as ex:
        out["errors"].append("disk: %s" % ex)
    return out


def update():
    logs = glob.glob(W + "/runs/*/watch-*.log")
    if not logs:
        return
    newest = max(logs, key=os.path.getmtime)
    if newest != state["file"]:
        state.update(file=newest, pos=0, keys={}, events=[])
    with open(newest) as f:
        f.seek(state["pos"])
        chunk = f.read()
        state["pos"] = f.tell()
    day = newest.split("/")[-2]
    for ln in map(screen_line, chunk.splitlines()):
        m = LINE.match(ln)
        if not m:
            if " connected" in ln or "ERROR" in ln or "baseline" in ln:
                state["events"] = (state["events"] + [FRACTION.sub(r"\1", ln)])[-20:]
            continue
        lday, t, off, key, rest = m.groups()  # older logs: time only (date from the runs/<day> folder, local time)
        parts = rest.split()
        kind = parts[0]
        if kind in ("CHANGE", "noisy", "baseline-noise", "MUTED") and "->" in parts:
            val = parts[parts.index("->") + 1]
        else:
            val = parts[0]
        ex = EXTRA.search(rest)
        name, dec = (ex.group(1), ex.group(2)) if ex else ("", "")
        k = state["keys"].setdefault(key, {"name": "", "hist": [], "changes": 0})
        if name:
            k["name"] = name
        k.update(value=val, decoded=dec, t=t, day=lday or day, off=off or "")
        if kind in ("CHANGE", "noisy", "baseline-noise", "MUTED"):
            k["changes"] += 1
        n = numeric(val, dec)
        if n is not None:
            k["hist"] = (k["hist"] + [[t, n]])[-HIST:]


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=SRV, **kw)

    def log_message(self, *a):
        pass

    def send_body(self, body, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/matrix.json"):
            with matrix_lock:  # its own lock: a cold parse of every log must not stall /live.json
                body = json.dumps({"logs": matrix_logs()}).encode()
            return self.send_body(body, "application/json")
        if self.path.split("?")[0] == "/charge.json":
            with matrix_lock:
                body = json.dumps({"sessions": charge_sessions()}).encode()
            return self.send_body(body, "application/json")
        if self.path.split("?")[0] == "/trips.json":
            return self.send_body(json.dumps(trips_status()).encode(), "application/json")
        if self.path.split("?")[0] == "/now.json":
            try:
                body = json.dumps(now_status()).encode()
            except Exception as ex:  # noqa: BLE001 - the page shows it rather than "unreachable"
                traceback.print_exc()
                body = json.dumps({"fatal": repr(ex)}).encode()
            return self.send_body(body, "application/json")
        if self.path.split("?")[0] in ("/matrix.html", "/charge.html", "/now.html"):
            try:
                with open(W + "/web" + self.path.split("?")[0], "rb") as f:
                    return self.send_body(f.read(), "text/html; charset=utf-8")
            except OSError:
                self.send_error(404)
                return
        if self.path.startswith("/live.json"):
            with lock:
                try:
                    update()
                except OSError:
                    pass
                f = state["file"]
                age = time.time() - os.path.getmtime(f) if f else None
                body = json.dumps({"file": os.path.basename(f) if f else None, "age": age,
                                   "events": state["events"], "keys": state["keys"]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


def serve(host: str = HOST, port: int = PORT) -> None:
    ThreadingHTTPServer((host, port), H).serve_forever()


if __name__ == "__main__":  # p4-web runs python /w/web/server.py; set P4_WEB_HOST=0.0.0.0 to reach it from other devices
    serve()
