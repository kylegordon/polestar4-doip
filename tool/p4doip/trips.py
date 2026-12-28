"""Drives and charges over all run days: one table of each, and the usable battery capacity from current summed over charges.
Offline, read-only: `./p4 trips`, and the Charge page of the private status site (web/server.py runs that command).

Every figure comes from signals the catalogue grades C. Two columns have none and use Provisional ones: the power limit and the
pack temperatures (PROVISIONAL_ROLES); the output names them. A signal graded below C drops out of every other figure.
No position, place or file name is read into a row.
"""
import bisect
import datetime
import json
import math
import statistics
from typing import Any, Iterable

from . import analysis, decode, loader, sources, store

# What each figure is read from, the first signal that has a value wins. Catalogue ids.
ROLES: dict[str, tuple[str, ...]] = {
    "speed": ("vehicle_speed", "vddm_speed", "wheel_speed_1", "vehicle_speed_1675", "obd_speed_bscm"),
    "motor": ("front_motor_speed_1631",),                      # movement only: no figure
    "gear": ("park_selected", "selected_gear", "selected_gear_d94e", "selected_gear_6310"),    # standing only: no figure
    "current": ("pack_current", "pack_current_e3a2"),
    "voltage": ("pack_voltage", "pack_voltage_e3a1"),
    "soc": ("hv_soc",),                                        # of the whole pack, as the battery module counts it
    "shown": ("displayed_soc_2050", "displayed_soc_fine", "displayed_soc"),    # as the screen and the app show it
    "odometer": ("odometer",),
    "ah_in": ("charge_counter",),
    "ah_out": ("discharge_counter",),
    "wh_out": ("energy_discharged",),
    "wh_in": ("energy_charged",),                              # counts regeneration too, which charge_counter does not
    "charging": ("charging_flag",),
    "ac_state": ("charge_state",),
    "car_lifetime_kwh": ("charge_energy_counter",),
    "cell_max": ("cell_max_v",),
    "cell_min": ("cell_min_v",),
    "rail": ("low_volt_rail",),
    "limit_charge": ("charge_power_limit_kw",),
    "limit_drive": ("discharge_power_limit_kw",),
    "temps": ("pack_temperatures",),
}
PROVISIONAL_ROLES = ("limit_charge", "limit_drive", "temps")
MOVING_KMH = 5.0          # as local drive reports have it: a drive is movement above this
SAME_DRIVE_S = 600        # movement less than this apart is one drive
MIN_DRIVE_S = 60
MOTOR_MOVING = 415        # counts: about MOVING_KMH at 83 counts per km/h
DRIVE_A = 60.0            # more out of the pack than this is driving: heating and climate stay far below it
CHARGE_A = -2.0           # pack current below this while known to be standing is charging
UNBROKEN_S = 600          # or for this long without a break: no braking lasts that long
SAME_CHARGE_S = 1800      # charging less than this apart is one charge
LONG_PAUSE_S = 12 * 3600  # or this far apart, with nothing recorded but a little in between
MIN_CHARGE_S = 120
MIN_CHARGE_KWH = 0.1
NEAR_S = 900              # a reading this close to a start or an end stands for it
COUNTER_OUT_S = 300       # a counter read this far outside a row stands for its end; further inside than FIT_PAIR_S it does not
LEVEL_DROP = 1.0          # points of level lost between two stretches of charging that make them two charges
UNITS = {"app.odometer": "km", "app.battery_level": "%", "app.charging": "on/off", "charger.energy": "kWh"}   # outside names used
FIT_MIN_DSOC = 5.0        # percentage points between the two charge levels of a capacity reading
FIT_BRIDGE_S = 600        # a gap this short inside a charge is filled from the reads either side, for the capacity alone
FIT_PAIR_S = 60           # a counter and a charge level read this far apart at most stand for one moment
WINDOW_PAIR_S = 300       # the car's reading this far from a wallbox row at most: under 0.4 kWh at 4 kW
REST_A = 10.0             # cell spread is also given for the reads with less current than this, either way
MIN_KM = 5.0              # consumption over less road than this says nothing: the odometer alone is 1 km either way
RAIL_FLOOR_V = 5.0        # below this the reply is not a 12 V reading
READS_PER_S = sources.READS_PER_S


class Series:
    """The values of one role over all days, as (start, end, value): each stands from start to end, never between."""

    def __init__(self) -> None:
        self.spans: list[tuple[float, float, Any]] = []
        self.starts: list[float] = []
        self.latest: list[tuple[float, Any]] = []     # of the spans up to each one: (end, value) of the one that ends last

    def done(self) -> "Series":
        self.spans.sort(key=lambda s: (s[0], s[1]))
        self.starts = [s[0] for s in self.spans]
        self.latest = []
        for _, b, v in self.spans:
            self.latest.append((b, v) if not self.latest or b >= self.latest[-1][0] else self.latest[-1])
        return self

    def under(self, other: "Series") -> "Series":
        """self, with other's values where self has none."""
        out = Series()
        out.spans = list(self.spans)
        cover = merged([(a, b) for a, b, _ in self.spans])
        ends = [b for _, b in cover]
        for a, b, v in other.spans:
            i = bisect.bisect_left(ends, a)
            lo, touched = a, False
            while i < len(cover) and cover[i][0] <= b:
                if cover[i][0] > lo:
                    out.spans.append((lo, cover[i][0], v))
                lo, touched = max(lo, cover[i][1]), True
                i += 1
            if lo < b or a == b and not touched:
                out.spans.append((lo, b, v))
        return out.done()

    def at(self, t: float) -> Any:
        i = bisect.bisect_right(self.starts, t) - 1
        while i >= 0 and self.latest[i][0] >= t:    # a single read can lie inside a longer stretch
            a, b, v = self.spans[i]
            if a <= t <= b:
                return v
            i -= 1
        return None

    def near(self, t: float, before: float = NEAR_S, after: float = NEAR_S, prefer: str = "before") -> tuple[float, Any] | None:
        """(time, value) at t, else the closest reading no further than `before` before it or `after` after it."""
        v = self.at(t)
        if v is not None:
            return t, v
        i = bisect.bisect_right(self.starts, t)
        old = self.latest[i - 1] if i else None
        new = (self.spans[i][0], self.spans[i][2]) if i < len(self.spans) else None
        old = old if old and t - old[0] <= before else None
        new = new if new and new[0] - t <= after else None
        return (old or new) if prefer == "before" else (new or old)

    def within(self, a: float, b: float) -> list[tuple[float, float, Any]]:
        """The stretches that touch a to b, cut to it."""
        i = bisect.bisect_left(self.latest, a, key=lambda x: x[0])
        j = bisect.bisect_right(self.starts, b)
        return [(max(x, a), min(y, b), v) for x, y, v in self.spans[i:j] if y >= a]


def merged(intervals: Iterable[tuple[float, float]], gap: float = 0) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(intervals):
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def pieces(a: float, b: float, *series: Series):
    """(start, end, value of each series) of every stretch of a to b in which the first series has a value. The others are None
    where they have none."""
    for x, y, v in series[0].within(a, b):
        if y <= x:
            continue
        cuts = {x, y}
        for s in series[1:]:
            for p, q, _ in s.within(x, y):
                cuts.update((p, q))
        ordered = sorted(c for c in cuts if x <= c <= y)
        for p, q in zip(ordered, ordered[1:]):
            yield (p, q, v, *(s.at((p + q) / 2) for s in series[1:]))


class Data:
    """The roles' series, the outside values and how often the car was sampled."""

    def __init__(self, archive: loader.Archive, signals: list[dict]):
        by_id = {s["id"]: s for s in signals}
        self.grades: dict[str, str] = {}
        sources_of: dict[str, list[tuple[int, str, dict]]] = {}    # DID key -> (rank, role, signal)
        self.used: dict[str, list[str]] = {}
        for role, ids in ROLES.items():
            for rank, sid in enumerate(ids):
                s = by_id.get(sid)
                if s is None or s["confidence"] != "C" and not (role in PROVISIONAL_ROLES and s["confidence"] == "P"):
                    continue
                self.grades[sid] = s["confidence"]
                self.used.setdefault(role, []).append(sid)
                for module in s["module"].split(","):
                    sources_of.setdefault("%s:%s" % (module.upper(), s["did"].upper()), []).append((rank, role, s))
        ranks: dict[tuple[str, int], Series] = {}
        seen: dict[tuple[str, str], Any] = {}

        def add(key: str, a: float, b: float, hexed: str) -> None:
            for rank, role, sig in sources_of[key]:
                if (sig["id"], hexed) not in seen:
                    seen[(sig["id"], hexed)] = value_of(role, sig, hexed)
                v = seen[(sig["id"], hexed)]
                if v is not None:
                    ranks.setdefault((role, rank), Series()).spans.append((a, b, v))

        keys = sorted(sources_of)
        samples: list[tuple[float, float, float]] = []    # polling of the current: (start, end, seconds between reads)
        for w in archive.watches(keys=keys):
            step = max(w.per_pass / READS_PER_S, 1 / READS_PER_S)
            if w.passes:
                step = statistics.median(p.seconds for p in w.passes) or step
            if any(k in w.reads for k in keys if any(r == "current" for _, r, _ in sources_of[k])):
                samples += [(s.start, s.end, step) for s in w.segments]
            for key in w.reads:
                for span in w.spans(key):
                    add(key, span.start, span.end, span.value)
        for snap in archive.snapshots(keys=keys):
            if snap.t is not None:
                for key, hexed in snap.values.items():
                    add(key, snap.t, snap.t, hexed)
        for scan in archive.scans(keys=keys):
            for key, reads in scan.reads.items():
                for t, hexed in reads:
                    if t is not None:
                        add(key, t, t, hexed)
        self.series: dict[str, Series] = {}
        for role in ROLES:
            out = Series()
            for rank in range(len(ROLES[role])):
                if (role, rank) in ranks:
                    out = out.under(ranks[(role, rank)].done())
            self.series[role] = out.done()
        self.sample_series = Series()
        self.sample_series.spans = samples
        self.sample_series.done()
        got = archive.outside()
        self.outside: dict[str, list[tuple[float, float | None]]] = dict(got.values)
        self.outside_end = max((rows[-1][0] for rows in got.values.values() if rows), default=0.0)
        self.problems: list[str] = ["%d line(s) of outside.jsonl not understood" % got.bad] if got.bad else []
        for name in got.mixed:
            self.outside.pop(name, None)
            self.problems.append("outside %s is given in more than one unit: not used" % name)
        for name, unit in UNITS.items():
            if name in self.outside and got.units.get(name) != unit:
                del self.outside[name]
                self.problems.append("outside %s is not in %s: not used" % (name, unit))

    def __getitem__(self, role: str) -> Series:
        return self.series[role]

    def app(self, name: str, t: float, stands: float = sources.STANDS) -> float | None:
        """The outside value at t: the last row at or before it (Home Assistant records changes). Nothing is known of a time
        after the newest row of the whole export."""
        if t > self.outside_end:
            return None
        rows = self.outside.get(name, [])
        i = bisect.bisect_right(rows, t, key=lambda r: r[0]) - 1
        if i < 0 or t - rows[i][0] > stands:
            return None
        return rows[i][1]

    def app_after(self, name: str, b: float, hi: float) -> float | None:
        """The value at a row's end once the app has caught up, NEAR_S after it. Where the next row or the end of the export comes
        sooner, only a value the app itself gave after `b` counts: an older one may be from before the row."""
        full = b + NEAR_S
        t = min(full, hi, self.outside_end)
        if t < b or t < full and not any(b <= x <= t for x, _ in self.outside.get(name, [])):
            return None
        return self.app(name, t)


def value_of(role: str, sig: dict, hexed: str) -> Any:
    """A decoded value, or None when the reply holds none."""
    p = analysis.payload(hexed)
    if not p or not p.strip(b"\xff"):
        return None
    try:
        v = decode.decode(sig, p)
    except ValueError:
        return None
    if v == decode.NOT_AVAILABLE:
        return None
    if role == "rail" and v < RAIL_FLOOR_V:
        return None
    return v


# -- segmentation ----------------------------------------------------------------
def movement(d: Data) -> list[tuple[float, float]]:
    """Stretches in which the car was seen to move: by speed, by motor speed, or by the pack giving what only driving takes."""
    out = [(a, b) for a, b, v in d["speed"].spans if v > MOVING_KMH]
    out += [(a, b) for a, b, v in d["motor"].spans if v > MOTOR_MOVING]
    out += [(a, b) for a, b, v in d["current"].spans if v > DRIVE_A]
    return merged(out)


def drive_times(moving: list[tuple[float, float]], charges: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Movement less than SAME_DRIVE_S apart is one drive, unless the car charged in between."""
    out: list[tuple[float, float]] = []
    for a, b in merged(moving):
        if out and a - out[-1][1] <= SAME_DRIVE_S and not any(x < a and y > out[-1][1] for x, y in charges):
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return [(a, b) for a, b in out if b - a >= MIN_DRIVE_S]


def charge_times(d: Data, moving: list[tuple[float, float]]) -> list[tuple[float, float]]:
    near_moving = merged((a - 60, b + 60) for a, b in moving)
    starts = [a for a, _ in near_moving]

    def stands(a: float, b: float) -> bool:
        i = bisect.bisect_right(starts, b) - 1
        return not (i >= 0 and near_moving[i][1] >= a)

    def driven(a: float, b: float) -> bool:      # driving itself, without the minute either side that `stands` keeps clear
        return any(x <= b and y > a for x, y in moving)

    def known_standing(a: float, b: float) -> bool:
        """Current into the pack is also regenerative braking. It counts where the car is known to have stood: speed, gear, the
        app saying it charges, or a length no braking has."""
        return (b - a >= UNBROKEN_S or d.app("app.charging", (a + b) / 2) == 1
                or any(v <= MOVING_KMH for _, _, v in d["speed"].within(a - 120, b + 120))
                or any(v == "P" for _, _, v in d["gear"].within(a - 120, b + 120)))

    seen = [(a, b) for a, b, v in d["charging"].spans if v == "charging"]
    seen += [(a, b) for a, b, v in d["ac_state"].spans if v == "charging"]
    seen += [(a, b) for a, b in merged([(a, b) for a, b, v in d["current"].spans if v < CHARGE_A], 60)
             if stands(a, b) and known_standing(a, b)]
    out: list[tuple[float, float]] = []
    for a, b in merged(seen, 60):
        if out and one_charge(d, out[-1][1], a, stands, driven):
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return [(a, b) for a, b in out if b - a >= MIN_CHARGE_S]


def one_charge(d: Data, end: float, start: float, stands, driven) -> bool:
    """Whether charging that stopped at `end` and was seen again at `start` is one charge: no drive, the cable not out, the level
    not fallen, and either a short pause, or one in which little was recorded and the odometer says the car did not move."""
    gap = start - end
    if gap > LONG_PAUSE_S or not stands(end, start):
        return False
    if any(v == "no cable" for _, _, v in d["ac_state"].within(end, start)):
        return False
    # The car stands while it charges, so the last reading up to the stop and the first from the restart on say what came between.
    # One with driving seen between it and its charge says nothing of the pause.
    before, after = d["odometer"].near(end, LONG_PAUSE_S, 0), d["odometer"].near(start, 0, LONG_PAUSE_S)
    before = before if before and not driven(before[0], end) else None
    after = after if after and not driven(start, after[0]) else None
    if before and after and after[1] != before[1]:
        return False
    for role in ("soc", "shown"):
        x, y = d[role].near(end, SAME_CHARGE_S, 0), d[role].near(start, 0, SAME_CHARGE_S)
        if x and y and y[1] < x[1] - LEVEL_DROP:
            return False
    return gap <= SAME_CHARGE_S or bool(before and after) and sum(y - x for x, y, _ in d["current"].within(end, start)) < SAME_CHARGE_S


# -- figures ----------------------------------------------------------------------
def integrate(d: Data, a: float, b: float, bridge: float = 0) -> dict:
    """Current and power summed over a to b. Charge and energy out of the pack are positive. A gap no longer than `bridge` is
    filled with the mean of the reads either side of it, and counted in `bridged`, not in `covered`."""
    r: dict[str, Any] = {"covered": 0.0, "bridged": 0.0, "ah_out": 0.0, "ah_in": 0.0, "kwh_out": 0.0, "kwh_in": 0.0, "powered": 0.0,
                         "peak_out": None, "peak_in": None, "longest_gap": 0.0}
    last, before, last_powered = a, None, a
    volt_s = amp_s = volt_amp_s = 0.0
    for p, q, amps, volts in pieces(a, b, d["current"], d["voltage"]):
        dt = q - p
        hole = p - last
        if before is not None and 0 < hole <= bridge:
            mean, at = (before[0] + amps) / 2, d["voltage"].near(p, 120, 120)
            r["bridged"] += hole
            r["ah_out" if mean > 0 else "ah_in"] += abs(mean) * hole / 3600
            if at:
                r["kwh_out" if mean > 0 else "kwh_in"] += abs(mean * at[1]) / 1000 * hole / 3600
        before = (amps,)
        last = max(last, q)
        r["covered"] += dt
        r["ah_out" if amps > 0 else "ah_in"] += abs(amps) * dt / 3600
        if volts is None:     # voltage moves slowly: the nearest within two minutes does
            found = d["voltage"].near((p + q) / 2, 120, 120)
            volts = found[1] if found else None
        if volts is None:
            continue
        r["powered"] += dt
        r["longest_gap"] = max(r["longest_gap"], p - last_powered)
        last_powered = max(last_powered, q)
        volt_s += volts * dt
        amp_s += abs(amps) * dt
        volt_amp_s += volts * abs(amps) * dt
        kw = amps * volts / 1000
        r["kwh_out" if kw > 0 else "kwh_in"] += abs(kw) * dt / 3600
        for name, better in (("peak_out", kw > 0), ("peak_in", kw < 0)):
            if better and (r[name] is None or abs(kw) > abs(r[name][0])):
                r[name] = (kw, (p + q) / 2)
    r["longest_gap"] = max(r["longest_gap"], b - last_powered)
    # The voltage that goes with the charge moved: weighted by current, so a pause with the high voltage off does not count.
    r["volts"] = volt_amp_s / amp_s if amp_s else volt_s / r["powered"] if r["powered"] else None
    return r


def counted(d: Data, names: tuple[str, str], a: float, b: float, lo: float, hi: float) -> tuple[float, float] | None:
    """How far a pair of the battery's own counters rose over a to b, in thousands of their unit: no gap matters to them. None
    unless both were read at both ends, no further inside than FIT_PAIR_S: a counter first read later has missed part of the row."""
    out = []
    for name in names:
        x = d[name].near(a, min(COUNTER_OUT_S, a - lo), min(FIT_PAIR_S, b - a))
        y = d[name].near(b, min(FIT_PAIR_S, b - a), min(COUNTER_OUT_S, hi - b), prefer="after")
        if not x or not y or y[0] <= x[0] or y[1] < x[1]:
            return None
        out.append((y[1] - x[1]) / 1000)
    return out[0], out[1]


def net_ah(d: Data, a: float, b: float, lo: float, hi: float) -> float | None:
    """Charge put into the pack by the counters. They miss regeneration: for a car standing still."""
    c = counted(d, ("ah_in", "ah_out"), a, b, lo, hi)
    return c[0] - c[1] if c else None


def ends(d: Data, role: str, a: float, b: float, lo: float, hi: float) -> list[tuple[float, float, bool] | None]:
    """(age in seconds, value, whether it is from well inside the row) of a role at the start and at the end: the reading closest
    in time. One further out than lo or hi belongs to something else."""
    out: list = []
    for t, before, after, inward in ((a, min(NEAR_S, a - lo), min(300, b - a), 1), (b, min(300, b - a), min(NEAR_S, hi - b), -1)):
        found = [x for x in (d[role].near(t, before, 0), d[role].near(t, 0, after, prefer="after")) if x]
        x = min(found, key=lambda x: abs(x[0] - t)) if found else None
        out.append((abs(x[0] - t), x[1], (x[0] - t) * inward > FIT_PAIR_S) if x else None)
    return out


def middle(timed: list[tuple[float, float]]) -> float | None:
    """The median of (value, seconds it stood)."""
    total, run = sum(s for _, s in timed), 0.0
    for v, s in sorted(timed):
        run += s
        if run >= total / 2 and total:
            return v
    return None


def common_figures(d: Data, a: float, b: float, lo: float, hi: float) -> dict:
    """What a drive row and a charge row both have."""
    r: dict = {"start": a, "end": b, "minutes": (b - a) / 60}
    for role, name in (("soc", "soc"), ("shown", "shown")):
        got = ends(d, role, a, b, lo, hi)
        for which, x in zip(("start", "end"), got):
            r["%s_%s" % (name, which)] = x[1] if x else None
            r["%s_%s_age_s" % (name, which)] = x[0] if x else None
            r["%s_%s_inside" % (name, which)] = bool(x and x[2])
    # The two cells are read one after the other: under a changing load their difference holds the change too.
    spreads, rest = [], []
    for p, q, high, low, amps in pieces(a, b, d["cell_max"], d["cell_min"], d["current"]):
        if low is None:
            continue
        mv = (high - low) * 1000
        spreads.append((mv, q - p))
        if amps is not None and abs(amps) < REST_A:
            rest.append((mv, q - p))
    r["spread_mv"], r["spread_rest_mv"] = middle(spreads), middle(rest)
    temps = [t for _, _, v in d["temps"].within(a, b) for t in v if -40 < t < 90]
    r["temp_min_c"], r["temp_max_c"] = (min(temps), max(temps)) if temps else (None, None)
    rails = [v for _, _, v in d["rail"].within(a, b)]
    r["rail_min_v"] = min(rails) if rails else None
    return r


def current_figures(d: Data, i: dict, a: float, b: float, limit_role: str, peak: str) -> dict:
    """The current-logging columns: coverage, sampling, peak and the limit at the peak."""
    r: dict = {"logged_pct": 100 * i["powered"] / (b - a), "longest_gap_s": i["longest_gap"], "sample_s": None,
               "peak_kw": None, "limit_kw": None, "peak_pct_of_limit": None}
    steps = [v for _, _, v in d.sample_series.within(a, b)]
    if steps:
        r["sample_s"] = statistics.median(steps)
    if i[peak] is not None:
        kw, t = i[peak]
        r["peak_kw"] = abs(kw)
        limit = d[limit_role].at(t)
        if limit:
            r["limit_kw"], r["peak_pct_of_limit"] = limit, 100 * abs(kw) / limit
    return r


def stood(d: Data, a: float, b: float) -> bool:
    """Whether the car was read standing somewhere in a to b."""
    return any(v <= MOVING_KMH for _, _, v in d["speed"].within(a, b)) or any(v == "P" for _, _, v in d["gear"].within(a, b))


def seen_standing(d: Data, t: float, side: int, reach: float) -> bool:
    """Whether the log saw the car standing just before a drive's start (side -1) or just after its end (side 1). A standing
    reading further off, up to `reach`, does when the odometer there and at the drive's edge says no road went unlogged."""
    if stood(d, *sorted((t, t + side * FIT_PAIR_S))):
        return True
    lo, hi = sorted((t, t + side * reach))
    standing = [(p, q) for p, q, v in d["speed"].within(lo, hi) if v <= MOVING_KMH]
    standing += [(p, q) for p, q, v in d["gear"].within(lo, hi) if v == "P"]
    if not standing:
        return False
    at = max(q for _, q in standing) if side < 0 else min(p for p, _ in standing)     # the closest moment to the drive
    there = d["odometer"].near(at, NEAR_S if side < 0 else FIT_PAIR_S, FIT_PAIR_S if side < 0 else NEAR_S,
                               prefer="before" if side < 0 else "after")
    edge = d["odometer"].near(t, 0, reach, prefer="after") if side < 0 else d["odometer"].near(t, reach, 0)
    return bool(there and edge and there[1] == edge[1])


def distance_km(d: Data, a: float, b: float, lo: float, hi: float) -> dict:
    """By the odometer (whole km, so 1 km either way) and by speed over the time it was read."""
    covered = total = 0.0
    for p, q, v in pieces(a, b, d["speed"]):
        covered += q - p
        total += v * (q - p) / 3600
    ends_read = []
    for t, before, after, prefer in ((a, min(NEAR_S, a - lo), min(60, b - a), "before"), (b, min(60, b - a), min(NEAR_S, hi - b), "after")):
        found = [z for z in (d["odometer"].near(t, before, 0), d["odometer"].near(t, 0, after, prefer="after")) if z]
        if prefer == "after":
            found.reverse()
        ends_read.append(min(found, key=lambda z: abs(z[0] - t)) if found else None)
    x, y = ends_read
    return {"km_odometer": y[1] - x[1] if x and y and y[1] >= x[1] and y[0] > x[0] else None,
            "km_speed": total if covered else None, "speed_logged_pct": 100 * covered / (b - a)}


def together(d: Data, a: float, b: float) -> tuple[float, float]:
    """(kWh out less in, km) over the time current, voltage and speed were all read: what consumption is from, gaps or not."""
    kwh = km = 0.0
    for p, q, amps, volts, speed in pieces(a, b, d["current"], d["voltage"], d["speed"]):
        if volts is None:
            found = d["voltage"].near((p + q) / 2, 120, 120)
            volts = found[1] if found else None
        if volts is not None and speed is not None:
            kwh += amps * volts * (q - p) / 3.6e6
            km += speed * (q - p) / 3600
    return kwh, km


def drive_row(d: Data, a: float, b: float, lo: float, hi: float) -> dict:
    r = common_figures(d, a, b, lo, hi)
    i = integrate(d, a, b)
    r.update(current_figures(d, i, a, b, "limit_drive", "peak_out"))
    r["peak_regen_kw"] = abs(i["peak_in"][0]) if i["peak_in"] else None
    r.update(distance_km(d, a, b, lo, hi))
    # began/ended: whether the car was seen standing just before and just after
    r["start_seen"] = seen_standing(d, a, -1, min(NEAR_S, a - lo))
    r["end_seen"] = seen_standing(d, b, 1, min(NEAR_S, hi - b))
    # The app is told at the end of a drive, so its value a while after is the one for the end.
    r["app_soc_start"], r["app_soc_end"] = d.app("app.battery_level", a), d.app_after("app.battery_level", b, hi)
    before, after = d.app("app.odometer", a), d.app_after("app.odometer", b, hi)
    r["km_app"] = after - before if before is not None and after is not None and after >= before else None
    r["kwh_out"], r["kwh_in"] = (i["kwh_out"], i["kwh_in"]) if i["powered"] else (None, None)
    c = counted(d, ("wh_out", "wh_in"), a, b, lo, hi)     # the Wh counters: the Ah one of charge does not count regeneration
    r["kwh_net_counters"] = c[0] - c[1] if c else None
    # Consumption, over the odometer where it can be (its whole kilometres are the error shown): the counters, which no gap
    # matters to, else the current if nearly all of the row was logged. Else current and speed over what both were read.
    r["kwh_per_100km"] = r["kwh_per_100km_err"] = r["consumption_from"] = None
    kwh, km = together(d, a, b)
    energy, source = r["kwh_net_counters"], "counters/odometer"
    if energy is None and r["logged_pct"] >= 98:
        energy, source = i["kwh_out"] - i["kwh_in"], "current/odometer"
    r["consumption_km"] = None
    if energy is not None and (r["km_odometer"] or 0) >= MIN_KM and r["start_seen"] and r["end_seen"]:
        r["kwh_per_100km"], r["consumption_from"] = 100 * energy / r["km_odometer"], source
        r["kwh_per_100km_err"] = abs(r["kwh_per_100km"]) / r["km_odometer"]
    elif km >= MIN_KM:
        r["kwh_per_100km"], r["consumption_from"], r["consumption_km"] = 100 * kwh / km, "current/speed", km
    return r


def wallbox(d: Data, a: float, b: float) -> dict:
    """The wallbox meter against the car over one window: from the meter's first row inside the charge to its last, so that
    nothing is assumed about the meter between rows. The car's figures are over the same minutes."""
    r = dict.fromkeys(("kwh_wallbox", "wallbox_min", "kwh_car_then", "kwh_pack_then"))
    rows = [(t, v) for t, v in d.outside.get("charger.energy", []) if a - 60 <= t <= b + 60 and v is not None]
    if len(rows) < 2:
        return r
    (t1, v1), (t2, v2) = rows[0], rows[-1]
    if t2 - t1 < 1800 or any(y < x for (_, x), (_, y) in zip(rows, rows[1:])):     # a meter that started again
        return r
    r["wallbox_min"] = (t2 - t1) / 60

    def rise(role: str) -> float | None:
        x, y = d[role].near(t1, FIT_PAIR_S, FIT_PAIR_S), d[role].near(t2, FIT_PAIR_S, FIT_PAIR_S)
        return y[1] - x[1] if x and y and y[0] > x[0] and y[1] >= x[1] else None

    r["kwh_car_then"] = rise("car_lifetime_kwh")
    ah_in, ah_out, volts = rise("ah_in"), rise("ah_out"), integrate(d, t1, t2)["volts"]
    if ah_in is not None and ah_out is not None and volts:
        r["kwh_pack_then"] = (ah_in - ah_out) / 1000 * volts / 1000
    # A meter that stood still while the car took charge: the car was charging somewhere else.
    car = r["kwh_car_then"] if r["kwh_car_then"] is not None else r["kwh_pack_then"]
    if car is None or v2 - v1 >= 0.5 * car:
        r["kwh_wallbox"] = v2 - v1
    return r


def charge_row(d: Data, a: float, b: float, lo: float, hi: float) -> dict:
    r = common_figures(d, a, b, lo, hi)
    i = integrate(d, a, b)
    r.update(current_figures(d, i, a, b, "limit_charge", "peak_in"))
    r["kwh_into_pack"] = i["kwh_in"] - i["kwh_out"] if i["powered"] else None
    r["ah_into_pack"] = i["ah_in"] - i["ah_out"] if i["covered"] else None
    r["ah_into_pack_counters"] = net_ah(d, a, b, lo, hi)
    r["kwh_into_pack_counters"] = r["ah_into_pack_counters"] * i["volts"] / 1000 if r["ah_into_pack_counters"] is not None and i["volts"] else None
    # began/ended: whether the log saw the car not charging just before and just after
    said = [role for role in ("charging", "ac_state") if any(v == "charging" for _, _, v in d[role].within(a, b))]

    def off(x: float, y: float) -> bool:
        return any(v != "charging" for role in said for _, _, v in d[role].within(x, y))

    r["start_seen"] = off(a - 300, a) or any(v > CHARGE_A for _, _, v in d["current"].within(a - 300, a - 1))
    r["end_seen"] = off(b, b + 300) or any(v > CHARGE_A for _, _, v in d["current"].within(b + 1, b + 300))
    states = {v for _, _, v in d["ac_state"].within(a, b)}
    r["kind"] = "AC" if "charging" in states else "DC" if r["peak_kw"] and r["peak_kw"] > 25 else "?"
    life = d["car_lifetime_kwh"]      # read at both ends, as closely as the battery's counters
    x = life.near(a, min(COUNTER_OUT_S, a - lo), min(FIT_PAIR_S, b - a))
    y = life.near(b, min(FIT_PAIR_S, b - a), min(COUNTER_OUT_S, hi - b), prefer="after")
    r["kwh_car"] = y[1] - x[1] if r["kind"] == "AC" and x and y and y[1] >= x[1] and y[0] > x[0] else None
    r.update(wallbox(d, a, b))
    r["app_soc_start"], r["app_soc_end"] = d.app("app.battery_level", a), d.app_after("app.battery_level", b, hi)
    return r


# -- capacity ---------------------------------------------------------------------
def fit_reading(d: Data, a: float, b: float, role: str) -> dict | None:
    """Current summed from the log between two charge levels of `role`: the longest stretch of a charge with no gap over
    FIT_BRIDGE_S. The counters over the same minutes are kept beside it."""
    best = None
    stretches = [(p, q) for p, q, _ in d["current"].within(a, b) if q > p]    # a single read (a snapshot's) adds no current
    for x, y in merged(stretches, FIT_BRIDGE_S):
        read = merged([(p, q) for p, q in stretches if x <= p and q <= y])
        inside = [(max(p, m), min(q, n)) for p, q, _ in d[role].within(x, y) for m, n in read if max(p, m) <= min(q, n)]
        if not inside:
            continue
        t1, t2 = min(p for p, _ in inside), max(q for _, q in inside)
        s1, s2 = d[role].near(t1, 0, 1), d[role].near(t2, 1, 0)
        if not s1 or not s2 or s2[1] - s1[1] < FIT_MIN_DSOC or best and s2[1] - s1[1] <= best["dsoc"]:
            continue
        i = integrate(d, t1, t2, FIT_BRIDGE_S)
        if not i["volts"]:
            continue
        ah = i["ah_in"] - i["ah_out"]
        if ah <= 0:
            continue
        best = {"start": t1, "end": t2, "soc_from": s1[1], "soc_to": s2[1], "dsoc": s2[1] - s1[1], "ah": ah, "kwh": ah * i["volts"] / 1000,
                "bridged_pct": 100 * i["bridged"] / (t2 - t1), "ah_counters": net_ah(d, t1, t2, t1 - FIT_PAIR_S, t2 + FIT_PAIR_S)}
    return best


def counter_reading(d: Data, a: float, b: float, role: str) -> dict | None:
    """The same from the battery's own counters, which miss nothing: between the first and the last moment of a charge at which
    both counters and the charge level were read."""
    found = []
    for t, _, ah_in in d["ah_in"].within(a, b):
        out, level = d["ah_out"].near(t, FIT_PAIR_S, FIT_PAIR_S), d[role].near(t, FIT_PAIR_S, FIT_PAIR_S)
        if out and level:
            found.append((t, ah_in / 1000, out[1] / 1000, level[1]))
    if len(found) < 2:
        return None
    (t1, in1, out1, s1), (t2, in2, out2, s2) = found[0], found[-1]
    volts = integrate(d, t1, t2)["volts"]
    if s2 - s1 < FIT_MIN_DSOC or not volts:
        return None
    ah = (in2 - in1) - (out2 - out1)
    if ah <= 0:
        return None
    return {"start": t1, "end": t2, "soc_from": s1, "soc_to": s2, "dsoc": s2 - s1, "ah": ah, "kwh": ah * volts / 1000,
            "bridged_pct": None, "ah_counters": ah}


def pooled(rows: list[dict], unit: str) -> float:
    return 100 * sum(r[unit] for r in rows) / sum(r["dsoc"] for r in rows)


def fit(readings: list[dict]) -> dict:
    """Capacity per 100 % of charge level: fitted on all charges but one and checked on that one, in turn; and fitted on every
    other charge and checked on the rest."""
    out: dict = {"readings": readings, "ah": None, "kwh": None}
    if not readings:
        return out
    out["ah"], out["kwh"] = pooled(readings, "ah"), pooled(readings, "kwh")
    for r in readings:
        rest = [x for x in readings if x is not r]
        for unit in ("ah", "kwh"):
            cap = pooled(rest, unit) if rest else None
            r["%s_per_100" % unit] = 100 * r[unit] / r["dsoc"]
            r["%s_predicted_dsoc_err" % unit] = 100 * r[unit] / cap - r["dsoc"] if cap else None
            r["%s_off_pct" % unit] = 100 * (r["%s_per_100" % unit] / cap - 1) if cap else None
    out["halves"] = []
    for name, train, test in (("odd fits even", readings[0::2], readings[1::2]), ("even fits odd", readings[1::2], readings[0::2])):
        if train and test:
            out["halves"].append({"split": name, "fitted_on": len(train), "checked_on": len(test),
                                  "ah": pooled(train, "ah"), "ah_off_pct": 100 * (pooled(test, "ah") / pooled(train, "ah") - 1),
                                  "kwh": pooled(train, "kwh"), "kwh_off_pct": 100 * (pooled(test, "kwh") / pooled(train, "kwh") - 1)})
    for unit in ("ah", "kwh"):
        off = [abs(r["%s_off_pct" % unit]) for r in readings if r["%s_off_pct" % unit] is not None]
        out["%s_rms_off_pct" % unit] = math.sqrt(sum(x * x for x in off) / len(off)) if off else None
        out["%s_worst_off_pct" % unit] = max(off, default=None)
    return out


# -- the errors of the methods ------------------------------------------------------
def spread_of(pairs: list[tuple[float, float]]) -> dict | None:
    """How a method compares with a reference, over the rows that have both: median and worst difference in per cent."""
    off = [100 * (x / y - 1) for x, y in pairs if y]
    return {"rows": len(off), "median_pct": statistics.median(off), "worst_pct": max(off, key=abs)} if off else None


def method_checks(charges: list[dict], drives: list[dict]) -> dict:
    def both(rows, x, y, ok=lambda r: True, floor=2.0):
        return spread_of([(r[x], r[y]) for r in rows if r.get(x) is not None and r.get(y) is not None and abs(r[y]) >= floor and ok(r)])

    def seen(r: dict) -> bool:
        return r["start_seen"] and r["end_seen"]

    def whole(r: dict) -> bool:
        return r["logged_pct"] >= 98

    return {
        "charge: current summed against the battery's counters (Ah, fully logged)": both(charges, "ah_into_pack", "ah_into_pack_counters", whole, 5),
        "charge: car's AC energy counter against the wallbox meter, same minutes": both(charges, "kwh_car_then", "kwh_wallbox"),
        "charge: energy into the pack (counters) against the wallbox meter, same minutes": both(charges, "kwh_pack_then", "kwh_wallbox"),
        "charge: battery level, car against app (end)": both(charges, "shown_end", "app_soc_end", floor=1),
        "drive: distance by the app against the odometer": both(drives, "km_app", "km_odometer", seen, 10),
        "drive: distance by speed against the odometer (speed fully logged)": both(drives, "km_speed", "km_odometer",
                                                                                   lambda r: seen(r) and r["speed_logged_pct"] >= 98, 10),
        "drive: energy by current against counters (net, fully logged)": spread_of(
            [(r["kwh_out"] - r["kwh_in"], r["kwh_net_counters"]) for r in drives
             if whole(r) and r["kwh_net_counters"] is not None and r["kwh_out"] is not None and abs(r["kwh_net_counters"]) >= 1]),
    }


def build(archive: loader.Archive, signals: list[dict] | None = None) -> dict:
    d = Data(archive, decode.load() if signals is None else signals)
    moving = movement(d)
    charges_at = charge_times(d, moving)
    drives_at = drive_times(moving, charges_at)
    everything = sorted(drives_at + charges_at)
    starts = [a for a, _ in everything]

    def bounds(a: float, b: float) -> tuple[float, float]:
        k = bisect.bisect_left(starts, a)
        lo = max((y for x, y in everything[:k] if y <= a), default=a - 43200)
        hi = min((x for x, y in everything[k:] if x >= b), default=b + 43200)
        return lo, hi

    drives = [drive_row(d, a, b, *bounds(a, b)) for a, b in drives_at]
    charges = [charge_row(d, a, b, *bounds(a, b)) for a, b in charges_at]
    # A stretch of current alone that put next to nothing in is no charge. One the car itself called charging stays, whatever
    # was logged of it.
    said = merged([(a, b) for role in ("charging", "ac_state") for a, b, v in d[role].spans if v == "charging"])
    charges = [r for r in charges if r["kwh_into_pack"] is None or r["kwh_into_pack"] >= MIN_CHARGE_KWH
               or any(a <= r["end"] and b >= r["start"] for a, b in said)]
    capacity = {}
    for name, role in (("whole pack (battery module's level)", "soc"), ("usable (level as shown)", "shown")):
        for source, reading in (("current summed from the log", fit_reading), ("the battery's charge counters", counter_reading)):
            readings = [x for x in (reading(d, r["start"], r["end"], role) for r in charges) if x]
            capacity["%s, %s" % (name, source)] = fit(readings)
    odo = [v for _, _, v in d["odometer"].spans]
    in_drives = sum(r["km_odometer"] if r["km_odometer"] is not None else r["km_speed"] or 0 for r in drives)
    return {
        "days": [archive.days[0], archive.days[-1]] if archive.days else [],
        "drives": drives, "charges": charges, "capacity": capacity,
        "checks": method_checks(charges, drives),
        "km": {"odometer": max(odo) - min(odo) if odo else None, "in_the_drive_rows": in_drives,
               "drives_without": sum(r["km_odometer"] is None and r["km_speed"] is None for r in drives),
               "drives_partial": sum(r["km_odometer"] is None and r["km_speed"] is not None and r["speed_logged_pct"] < 98 for r in drives)},
        "signals": {role: ids for role, ids in d.used.items()},
        "provisional": sorted(sid for sid, g in d.grades.items() if g != "C"),
        "input": {"problems": archive.problems + d.problems, "unparsed": archive.unparsed, "copies": len(archive.copies)},
    }


def rounded(x: Any) -> Any:
    """For JSON: three decimals are more than any figure here has."""
    if isinstance(x, float):
        return round(x, 3) if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [rounded(v) for v in x]
    return x


# -- text ---------------------------------------------------------------------------
def when(t: float) -> str:
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def f(v: float | None, digits: int = 1) -> str:
    return "-" if v is None else "%.*f" % (digits, v)


def span(r: dict, a: str, b: str, digits: int = 1) -> str:
    return ">".join(f(r[k], digits) + ("?" if r.get(k + "_inside") else "") for k in (a, b))


CHARGE_COLUMNS = (
    ("start", lambda r: when(r["start"]) + ("" if r["start_seen"] else "~")),
    ("min", lambda r: f(r["minutes"], 0) + ("" if r["end_seen"] else "~")),
    ("type", lambda r: r["kind"]),
    ("level %", lambda r: span(r, "shown_start", "shown_end")),
    ("pack %", lambda r: span(r, "soc_start", "soc_end")),
    ("app %", lambda r: span(r, "app_soc_start", "app_soc_end")),
    ("kWh pack", lambda r: f(r["kwh_into_pack"], 2)),
    ("kWh ctr", lambda r: f(r["kwh_into_pack_counters"], 2)),
    ("kWh car", lambda r: f(r["kwh_car"], 1)),
    ("box kWh", lambda r: f(r["kwh_wallbox"], 1)),
    ("car then", lambda r: f(r["kwh_car_then"], 1)),
    ("pack then", lambda r: f(r["kwh_pack_then"], 1)),
    ("over min", lambda r: f(r["wallbox_min"], 0)),
    ("peak kW", lambda r: f(r["peak_kw"])),
    ("limit kW*", lambda r: f(r["limit_kw"], 0)),
    ("spread mV", lambda r: "%s/%s" % (f(r["spread_mv"], 0), f(r["spread_rest_mv"], 0))),
    ("temp C*", lambda r: span(r, "temp_min_c", "temp_max_c")),
    ("12V min", lambda r: f(r["rail_min_v"], 2)),
    ("logged %", lambda r: f(r["logged_pct"], 0)),
    ("gap s", lambda r: f(r["longest_gap_s"], 0)),
    ("every s", lambda r: f(r["sample_s"])),
)
DRIVE_COLUMNS = (
    ("start", lambda r: when(r["start"]) + ("" if r["start_seen"] else "~")),
    ("min", lambda r: f(r["minutes"], 0) + ("" if r["end_seen"] else "~")),
    ("level %", lambda r: span(r, "shown_start", "shown_end")),
    ("pack %", lambda r: span(r, "soc_start", "soc_end")),
    ("app %", lambda r: span(r, "app_soc_start", "app_soc_end")),
    ("km odo+-1", lambda r: f(r["km_odometer"], 0)),
    ("km app", lambda r: f(r["km_app"], 0)),
    ("km speed", lambda r: f(r["km_speed"])),
    ("speed logged %", lambda r: f(r["speed_logged_pct"], 0)),
    ("kWh out", lambda r: f(r["kwh_out"], 2)),
    ("kWh in", lambda r: f(r["kwh_in"], 2)),
    ("kWh net ctr", lambda r: f(r["kwh_net_counters"], 2)),
    ("kWh/100km", lambda r: f(r["kwh_per_100km"]) + ("" if r["kwh_per_100km_err"] is None else "+-%.1f" % r["kwh_per_100km_err"])
                  + ("" if r["consumption_km"] is None else " /%.0fkm" % r["consumption_km"])),
    ("peak kW", lambda r: f(r["peak_kw"], 0)),
    ("regen kW", lambda r: f(r["peak_regen_kw"], 0)),
    ("limit kW*", lambda r: f(r["limit_kw"], 0)),
    ("spread mV", lambda r: "%s/%s" % (f(r["spread_mv"], 0), f(r["spread_rest_mv"], 0))),
    ("temp C*", lambda r: span(r, "temp_min_c", "temp_max_c")),
    ("12V min", lambda r: f(r["rail_min_v"], 2)),
    ("logged %", lambda r: f(r["logged_pct"], 0)),
    ("gap s", lambda r: f(r["longest_gap_s"], 0)),
    ("every s", lambda r: f(r["sample_s"])),
)
NOTES = (
    "* Provisional signals (no Confirmed one exists): power limit and pack temperatures.",
    "~ after a start: the log did not see the car before it charged or stood before it drove. ~ after the minutes: the same for after.",
    "? after a level: read more than a minute inside the row, so the change shown is short. A figure with /N km is from current and speed over those km only.",
    "level: as shown in the car. pack: the battery module's level of the whole pack. app: the app's battery level.",
    "kWh pack: current x voltage summed; only the logged time counts. kWh ctr: the battery's charge counters x the voltage of the current logged.",
    "kWh car: the rise of the car's lifetime AC charge counter (0.1 kWh), a counter column.",
    "box kWh, car then, pack then: wallbox meter, car's AC counter and battery counters over the same minutes, those between two meter rows.",
    "spread mV: median difference of the highest and lowest cell over the row / over its reads with little current.",
    "logged %: share of the row's time pack current and voltage were both read; kWh sums only that. gap s: longest stretch without.",
    "kWh net ctr (drives): the battery's Wh counters, which count regeneration. km speed: only the time speed was read. every s: seconds between reads;",
    "A counter column is empty unless its counter was read at both ends of the row: up to 5 minutes outside, 1 minute inside.",
    "a peak between two reads is missed, and current and voltage are read at different moments, so a peak can be a few percent out.",
    "The 12 V minimum is the lowest read, not the lowest there was.",
)


def cells(rows: list[dict], columns) -> list[list[str]]:
    return [[name for name, _ in columns]] + [[fn(r) for _, fn in columns] for r in rows]


def aligned(table: list[list[str]]) -> list[str]:
    widths = [max(len(line[i]) for line in table) for i in range(len(table[0]))]
    return ["  ".join(c.rjust(w) for c, w in zip(line, widths)) for line in table]


CAPACITY_COLUMNS = (
    ("charge", lambda r: when(r["start"])),
    ("level %", lambda r: span(r, "soc_from", "soc_to")),
    ("Ah", lambda r: f(r["ah"])),
    ("kWh", lambda r: f(r["kwh"], 2)),
    ("Ah per 100", lambda r: f(r["ah_per_100"])),
    ("kWh per 100", lambda r: f(r["kwh_per_100"])),
    ("off the others % (Ah)", lambda r: f(r["ah_off_pct"], 2)),
    ("off the others % (kWh)", lambda r: f(r["kwh_off_pct"], 2)),
    ("counters Ah", lambda r: f(r["ah_counters"])),
    ("gaps filled %", lambda r: f(r["bridged_pct"], 0)),
)


def sections(t: dict) -> list[dict]:
    """What the command prints and the status site shows: [{title, lines, table}], a table being rows of text, names first."""
    head = "Run days %s to %s. Times are local (%s)." % (*t["days"], datetime.datetime.now().astimezone().tzname()) if t["days"] else "No run days."
    unread = []
    if t["input"]["problems"] or t["input"]["unparsed"]:
        unread = ["Not read: %s%d lines of logs not understood." % ("".join(p + "; " for p in t["input"]["problems"]), t["input"]["unparsed"])]
    out: list[dict[str, Any]] = [{"title": head, "lines": unread, "table": None},
           {"title": "Charges (%d)" % len(t["charges"]), "lines": [], "table": cells(t["charges"], CHARGE_COLUMNS)},
           {"title": "Drives (%d)" % len(t["drives"]), "lines": list(NOTES), "table": cells(t["drives"], DRIVE_COLUMNS)}]
    for name, c in t["capacity"].items():
        title = "Capacity, %s" % name
        if not c["readings"]:
            out.append({"title": title, "lines": ["No charge with %g points or more to read it from." % FIT_MIN_DSOC], "table": None})
            continue
        lines = ["%.1f Ah = %.1f kWh per 100 %%, from %d charges (charge put in). Each left out and predicted from the others: rms %s %% Ah, "
                 "%s %% kWh; worst %s %% Ah." % (c["ah"], c["kwh"], len(c["readings"]), f(c["ah_rms_off_pct"], 2),
                                                f(c["kwh_rms_off_pct"], 2), f(c["ah_worst_off_pct"], 1))]
        lines += ["%s: %.1f Ah fitted on %d charges, off by %+.2f %% on the other %d; %.1f kWh, off by %+.2f %%." % (
            h["split"], h["ah"], h["fitted_on"], h["ah_off_pct"], h["checked_on"], h["kwh"], h["kwh_off_pct"]) for h in c.get("halves", [])]
        out.append({"title": title, "lines": lines, "table": cells(c["readings"], CAPACITY_COLUMNS)})
    lines = ["%s: %s" % (name, "%d rows, median %+.1f %%, worst %+.1f %%" % (c["rows"], c["median_pct"], c["worst_pct"]) if c else "no row has both")
             for name, c in t["checks"].items()]
    if t["km"]["odometer"] is not None:
        lines.append("Odometer over the run days: %d km, of which %.0f km are in the drive rows (%d drives have no distance, %d only part of one)." % (
            t["km"]["odometer"], t["km"]["in_the_drive_rows"], t["km"]["drives_without"], t["km"]["drives_partial"]))
    if t["provisional"]:
        lines.append("Provisional signals used: %s." % ", ".join(t["provisional"]))
    out.append({"title": "How the methods compare (the first against the second)", "lines": lines, "table": None})
    return out


def render(t: dict) -> str:
    out: list[str] = []
    for s in sections(t):
        out += ["", s["title"]] if out else [s["title"]]
        if s["table"]:
            out += aligned(s["table"])
        out += s["lines"]
    return "\n".join(out)


def run(days: list[str] | None, as_json: bool) -> None:
    """`p4 trips`."""
    archive = loader.Archive(store.root(), days)
    t = build(archive)
    archive.close()
    print(json.dumps(rounded(dict(t, sections=sections(t))), allow_nan=False) if as_json else render(t))
