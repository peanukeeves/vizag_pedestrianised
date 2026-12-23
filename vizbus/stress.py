"""Turning stored fixes into the numbers behind the heat maps.

Stress index (0-100), per group of buses and time bucket, in the corridor:

    stress = 100 * (0.5 * slowdown + 0.3 * crawl_share + 0.2 * lateness)

    slowdown    = 1 - median speed / corridor free-flow speed, clamped 0..1
                  (free flow = 90th percentile of the corridor's hourly median
                  speeds over everything collected, as the traffic API defines it;
                  until 6 hours are collected, the API's own free-flow speed)
    crawl_share = share of fixes below 5 km/h (stuck, or a long dwell)
    lateness    = median delay against the timetable / 30 min, clamped 0..1

If no delay is known for a bucket, the other two weights are scaled up to
sum to 1. Fixes within 150 m of the trip's first or last stop are left out
(layovers at a terminus are not congestion), and so are readings from parked buses
(parking.py says how those are told from buses in traffic). Weights live in config.py.
"""
import datetime as _dt
import json
import math
import statistics
from collections import defaultdict

from . import config, parking
from .geo import cell_bounds, haversine_m

IST = config.IST_OFFSET_S
SQL_DATE = f"date(fix_ts + {IST}, 'unixepoch')"
SQL_HOUR = f"CAST(((fix_ts + {IST}) % 86400) / 3600 AS INTEGER)"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Route-level only: no grouping by individual bus, depot or bus type.
GROUPS = {"route": "route_code", "direction": "corridor_dir"}
METRICS = ("stress", "speed", "crawl", "delay", "buses", "fixes")


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def stress_index(median_speed, crawl_share, median_delay_min, free_flow):
    comps, weights = {}, config.STRESS_WEIGHTS
    if median_speed is not None and free_flow:
        comps["slowdown"] = _clamp(1 - median_speed / free_flow)
    if crawl_share is not None:
        comps["crawl"] = _clamp(crawl_share)
    if median_delay_min is not None:
        comps["late"] = _clamp(max(0.0, median_delay_min) / config.LATE_CAP_MIN)
    wsum = sum(weights[k] for k in comps)
    if not wsum:
        return None, comps
    return round(100 * sum(weights[k] * v for k, v in comps.items()) / wsum, 1), comps


def summarize(rows, free_flow):
    """rows: dicts with speed_kmph, delay_s, vehicle_id. 'buses' counts bus trips (a trip run on
    the route), not individual buses."""
    speeds = [r["speed_kmph"] for r in rows if r["speed_kmph"] is not None]
    delays = [r["delay_s"] / 60 for r in rows if r["delay_s"] is not None]
    n = len(speeds)
    med = statistics.median(speeds) if speeds else None
    crawl = sum(1 for s in speeds if s < config.CRAWL_KMPH) / n if n else None
    dmed = statistics.median(delays) if delays else None
    stress, comps = stress_index(med, crawl, dmed, free_flow)
    return {
        "fixes": n,
        "buses": len({r["vehicle_id"] for r in rows}),
        "speed": round(med, 1) if med is not None else None,
        "crawl": round(100 * crawl, 1) if crawl is not None else None,
        "delay": round(dmed, 1) if dmed is not None else None,
        "stress": stress,
        "parts": {k: round(v, 3) for k, v in comps.items()},
        "enough": n >= config.MIN_OBS_PER_CELL,
    }


# --- filters --------------------------------------------------------------------

def _where(f):
    """SQL WHERE pieces for the common filters. f is a dict of query params."""
    w, a = ["speed_kmph IS NOT NULL"], []
    if f.get("from"):
        w.append(f"{SQL_DATE} >= ?"); a.append(f["from"])
    if f.get("to"):
        w.append(f"{SQL_DATE} <= ?"); a.append(f["to"])
    days = f.get("days")
    if days == "weekdays":
        w.append(f"CAST(strftime('%w', fix_ts + {IST}, 'unixepoch') AS INTEGER) BETWEEN 1 AND 5")
    elif days == "weekend":
        w.append(f"CAST(strftime('%w', fix_ts + {IST}, 'unixepoch') AS INTEGER) IN (0, 6)")
    if f.get("hour_from") not in (None, ""):
        w.append(f"{SQL_HOUR} >= ?"); a.append(int(f["hour_from"]))
    if f.get("hour_to") not in (None, ""):
        w.append(f"{SQL_HOUR} <= ?"); a.append(int(f["hour_to"]))
    if f.get("route"):
        w.append("route_code = ?"); a.append(f["route"])
    if f.get("direction") and f.get("area") != "jagadamba":
        w.append("corridor_dir = ?"); a.append(f["direction"])
    return w, a


def corridor_rows(conn, f=None, include_terminus=False):
    f = f or {}
    w, a = _where(f)
    jag = f.get("area") == "jagadamba"
    if jag:                      # a box first (cheap in SQL), the exact circle below
        la, lo = config.JAGADAMBA
        d = config.JAGADAMBA_RADIUS_M / 105000
        w.append("lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?")
        a += [la - d, la + d, lo - d, lo + d]
    else:
        w.append("in_corridor = 1")
    if not include_terminus:
        w.append("COALESCE(at_terminus, 0) = 0")
    sql = (f"SELECT fix_ts, vehicle_id, route_code, route_id, corridor_dir, speed_kmph, delay_s, "
           f"lat, lon, prev_lat, prev_lon, {SQL_DATE} AS d, {SQL_HOUR} AS h FROM bus_obs WHERE {' AND '.join(w)}")
    parked = parking.parked_keys(conn)
    rows = [dict(r) for r in conn.execute(sql, a) if (r["vehicle_id"], r["fix_ts"]) not in parked]
    if jag:
        rows = [r for r in rows if haversine_m(r["lat"], r["lon"], *config.JAGADAMBA) <= config.JAGADAMBA_RADIUS_M]
        for r in rows:
            r["corridor_dir"] = _jagadamba_dir(r)
        if f.get("direction"):
            rows = [r for r in rows if r["corridor_dir"] == f["direction"]]
    return rows


def _jagadamba_dir(r):
    """Whether a bus was heading to or from the Jagadamba stop: its movement since the previous fix,
    projected on the line from the stop to where it is now. (Comparing distances would call a bus that
    passed the stop in between "towards".) None when it barely moved along that line."""
    if r["prev_lat"] is None:
        return None
    k = math.cos(math.radians(config.JAGADAMBA[0]))
    x, y = (r["lon"] - config.JAGADAMBA[1]) * k, r["lat"] - config.JAGADAMBA[0]
    dx, dy = (r["lon"] - r["prev_lon"]) * k, r["lat"] - r["prev_lat"]
    out = (x * dx + y * dy) / (math.hypot(x, y) or 1) * 111195      # metres outward
    return None if abs(out) < 25 else "Away from Jagadamba" if out > 0 else "Towards Jagadamba"


_ff_memo = {}   # area -> (key, result): every table on a page is measured against the same free flow


def _area_free_flow(conn, f):
    area = "jagadamba" if f.get("area") == "jagadamba" else "corridor"
    key = parking.data_key(conn)
    hit = _ff_memo.get(area)
    if hit is None or hit[0] != key or not key[0]:
        hit = _ff_memo[area] = (key, free_flow(conn, corridor_rows(conn, {"area": area})))
    return hit[1]


def free_flow(conn, rows=None):
    """Corridor free-flow speed and where it came from."""
    rows = rows if rows is not None else corridor_rows(conn)
    by_hour = defaultdict(list)
    for r in rows:
        by_hour[(r["d"], r["h"])].append(r["speed_kmph"])
    medians = sorted(statistics.median(v) for v in by_hour.values() if len(v) >= 5)
    if len(medians) >= 6:
        return round(medians[int(0.9 * (len(medians) - 1))], 1), "collected"
    vals = [r[0] for r in conn.execute(
        "SELECT free_flow_kmph FROM segments WHERE in_corridor=1 AND free_flow_kmph IS NOT NULL")]
    if vals:
        return round(statistics.median(vals), 1), "traffic API (7-day)"
    return 17.0, "default"


# --- route labels -----------------------------------------------------------------

def route_labels(conn):
    lab = {}
    for r in conn.execute("SELECT short_name, long_name, category, corridor_trips_per_day, trips_per_day "
                          "FROM routes ORDER BY corridor_trips_per_day ASC, trips_per_day ASC"):
        lab[r[0]] = {"name": r[1], "category": r[2], "corridor_trips": r[3], "trips": r[4]}
    return lab


def _label(group, key, labels):
    if key is None:
        return "unknown"
    if group == "route":
        info = labels.get(key)
        return f"{key} · {info['name']}" if info else f"{key} · duty code, not in timetable"
    return str(key)


# --- heat maps -----------------------------------------------------------------------

def group_by_hour(conn, f):
    """Rows = routes (or directions), columns = IST hour of day. The 'which routes are most
    stressed' map."""
    group = f.get("group", "route")
    col = GROUPS.get(group, "route_code")
    rows = corridor_rows(conn, f)
    ff, basis = _area_free_flow(conn, f)
    buckets = defaultdict(lambda: defaultdict(list))
    for r in rows:
        buckets[r[col]][r["h"]].append(r)
    labels = route_labels(conn)
    out = []
    for key, hours in buckets.items():
        all_rows = [x for v in hours.values() for x in v]
        total = summarize(all_rows, ff)
        out.append({
            "key": key, "label": _label(group, key, labels),
            "service": labels.get(key, {}).get("category") if group == "route" else None,
            "total": total,
            "cells": {h: summarize(v, ff) for h, v in hours.items()},
        })
    out.sort(key=lambda x: (not x["total"]["enough"], -(x["total"]["stress"] or 0)))
    hours = sorted({r["h"] for r in rows})
    return {"group": group, "columns": list(range(24)), "hours_with_data": hours,
            "free_flow": ff, "free_flow_basis": basis, "rows": out, "fixes": len(rows)}


def day_by_hour(conn, f):
    """Rows = IST dates, columns = hours, for the whole corridor (or the
    filtered route / direction). The 'day by day' map."""
    rows = corridor_rows(conn, f)
    ff, basis = _area_free_flow(conn, f)
    buckets = defaultdict(lambda: defaultdict(list))
    for r in rows:
        buckets[r["d"]][r["h"]].append(r)
    out = []
    for d in sorted(buckets):
        wd = WEEKDAYS[_dt.date.fromisoformat(d).weekday()]
        all_rows = [x for v in buckets[d].values() for x in v]
        out.append({"key": d, "label": f"{wd} {d}", "total": summarize(all_rows, ff),
                    "cells": {h: summarize(v, ff) for h, v in buckets[d].items()}})
    return {"columns": list(range(24)), "free_flow": ff, "free_flow_basis": basis,
            "rows": out, "fixes": len(rows)}


def grid(conn, f):
    """Spatial heat map over the whole city (or a bbox): mean speed and crawl
    share per grid cell, from every stored fix (terminus layovers and parked buses excluded)."""
    w, a = _where(f)
    w.append("COALESCE(at_terminus, 0) = 0")
    parked = parking.parked_keys(conn)
    conn.create_function("is_parked", 2, lambda vid, ts: (vid, ts) in parked)
    w.append("NOT is_parked(vehicle_id, fix_ts)")
    if f.get("bbox"):
        min_lon, min_lat, max_lon, max_lat = (float(x) for x in f["bbox"].split(","))
        w.append("lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?")
        a += [min_lat, max_lat, min_lon, max_lon]
    min_n = int(f.get("min_n") or config.MIN_OBS_PER_CELL)
    sql = (f"SELECT cell, COUNT(*) n, COUNT(DISTINCT vehicle_id) buses, AVG(speed_kmph) v, "
           f"AVG(CASE WHEN speed_kmph < {config.CRAWL_KMPH} THEN 1.0 ELSE 0 END) crawl, "
           f"AVG(delay_s) / 60.0 delay FROM bus_obs WHERE {' AND '.join(w)} GROUP BY cell HAVING n >= ?")
    ff, basis = free_flow(conn)
    cells = []
    for r in conn.execute(sql, a + [min_n]):
        s, wl, n_, e = cell_bounds(r["cell"], config.GRID_DEG)
        st, _ = stress_index(r["v"], r["crawl"], r["delay"], ff)
        cells.append({"cell": r["cell"], "bounds": [[s, wl], [n_, e]], "fixes": r["n"], "buses": r["buses"],
                      "speed": round(r["v"], 1), "crawl": round(100 * r["crawl"], 1),
                      "delay": round(r["delay"], 1) if r["delay"] is not None else None,
                      "stress": st, "enough": True})
    # Stress here uses each cell's mean speed and delay against the corridor's
    # free-flow speed: a common yardstick across the city, not a road's own.
    return {"cells": cells, "grid_deg": config.GRID_DEG, "free_flow": ff, "free_flow_basis": basis}


def baseline(conn):
    """Before any collection: the traffic API's own 7-day typical speed by hour
    for each corridor road, and the timetabled routes that use them."""
    segs = []
    for r in conn.execute("SELECT * FROM segments WHERE in_corridor=1 ORDER BY from_name, to_name"):
        prof = json.loads(r["typical_by_hour"] or "null") or [None] * 24
        ff = r["free_flow_kmph"]
        segs.append({"id": r["segment_id"], "label": f"{r['from_name'].title()} → {r['to_name'].title()}",
                     "length_m": r["length_m"], "free_flow": ff, "typical_by_hour": prof,
                     "congestion_by_hour": [round(1 - v / ff, 2) if v is not None and ff else None for v in prof],
                     "geometry": json.loads(r["geometry"])})
    latest = {}
    for r in conn.execute("SELECT o.* FROM segment_obs o JOIN segments s USING(segment_id) "
                          "WHERE s.in_corridor=1 AND o.source_ts = (SELECT MAX(source_ts) FROM segment_obs "
                          "WHERE segment_id = o.segment_id)"):
        latest[r["segment_id"]] = {"speed_now": r["speed_now"], "buses_last_hour": r["buses_last_hour"],
                                   "congestion": r["congestion"], "source_ts": r["source_ts"]}
    for s in segs:
        s["latest"] = latest.get(s["id"])
    routes = [dict(r) for r in conn.execute(
        "SELECT short_name AS code, long_name AS name, category, "
        "CASE WHEN corridor_trips_per_day > 0 THEN corridor_trips_per_day ELSE trips_per_day END AS trips "
        "FROM routes ORDER BY trips DESC")]
    return {"segments": segs, "routes": routes}


def coverage(conn):
    one = conn.execute(
        f"SELECT MIN(fix_ts) a, MAX(fix_ts) b, COUNT(*) n, SUM(in_corridor) c, COUNT(DISTINCT vehicle_id) buses, "
        f"COUNT(DISTINCT {SQL_DATE}) days FROM bus_obs").fetchone()
    dates = [r[0] for r in conn.execute(f"SELECT DISTINCT {SQL_DATE} FROM bus_obs ORDER BY 1")]
    polls = {}
    for r in conn.execute("SELECT source, SUM(ok) ok, COUNT(*) n, MAX(ts) last FROM polls "
                          "WHERE ts > (SELECT MAX(ts) FROM polls) - 3600 GROUP BY source"):
        polls[r["source"]] = {"ok": r["ok"], "tries": r["n"], "last": r["last"]}
    started = conn.execute("SELECT value FROM meta WHERE key='collection_started'").fetchone()
    stalls = upstream_stalls(conn)
    return {"first_fix": one["a"], "last_fix": one["b"], "fixes": one["n"], "corridor_fixes": one["c"] or 0,
            "buses": one["buses"], "days": one["days"], "dates": dates,
            "polls_last_hour": polls, "collection_started": int(started[0]) if started else None, "stalls": stalls,
            "parking": parking.for_page(conn)}


def upstream_stalls(conn, keep=20):
    """Periods when reclaim.city's source feed stopped updating, newest last, from the collector's
    'upstream.status' polls. since = when the source last had new data; until = the first check after
    it recovered (None while it is still stalled)."""
    out, cur = [], None
    for r in conn.execute("SELECT ts, ok, feed_ts FROM polls WHERE source='upstream.status' ORDER BY ts"):
        if not r["ok"]:
            if cur is None:
                cur = {"since": r["feed_ts"] or r["ts"], "until": None}
        elif cur is not None:
            cur["until"] = r["ts"]
            out.append(cur)
            cur = None
    if cur is not None:
        out.append(cur)
    return out[-keep:]
