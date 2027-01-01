#!/usr/bin/env python3
"""How long buses take to pass the Jagadamba bazaar lane, against the same road either side of it.

    python lane_delay.py                    # early morning against the evening, with 95% ranges
    python lane_delay.py --profile          # seconds for each 50 m, 400 m either side of the lane
    python lane_delay.py --hours            # hour by hour
    python lane_delay.py --check            # try the method on simulated buses whose times are known
    python lane_delay.py --json out.json    # every figure above, for charts

A bus reports about every two minutes, some 400 m apart, so the speed between two readings blurs a
short delay. This counts time instead. Each reading stands for half the gap before it and half the
gap after it. Add up those seconds for the readings inside a stretch, divide by the number of buses
that drove through it, and the answer is the average seconds a bus spends there, stops included.

Used: buses on the road past the lane, in one direction, on the 14 routes tracked since 10 December.
Left out: parked buses (vizbus/parking.py), readings near a trip's first or last stop, gaps over
15 minutes, and 28 to 30 December, when the source showed no buses in the city centre. The 95%
ranges come from redrawing whole days, so a few odd days widen them.
"""
import argparse
import json
import math
import random
import statistics
from collections import defaultdict

from vizbus import config, db, parking

IST = config.IST_OFFSET_S
LANE_MOUTH = (17.71174, 83.30240)        # where the lane meets Town Kotha Road
# The roads buses follow, from OpenStreetMap by way of Overture Maps, in driving order.
SOUTH = [(17.72424, 83.30842), (17.72465, 83.30854), (17.72464, 83.30874), (17.72205, 83.30772), (17.72088, 83.30707),
         (17.7202, 83.30659), (17.72003, 83.3065), (17.71991, 83.30651), (17.71983, 83.30642), (17.71983, 83.30632),
         (17.71908, 83.30604), (17.71829, 83.30565), (17.71804, 83.3055), (17.71731, 83.30497), (17.71691, 83.30474),
         (17.71628, 83.30444), (17.7157, 83.3042), (17.71436, 83.30383), (17.71283, 83.30308), (17.71257, 83.30306),
         (17.71233, 83.30316), (17.71195, 83.30262), (17.71174, 83.3024), (17.71037, 83.30161), (17.70971, 83.30132),
         (17.7091, 83.3009), (17.70883, 83.30069), (17.70877, 83.30059), (17.70652, 83.2985), (17.7062, 83.29826),
         (17.70574, 83.29803), (17.70104, 83.29612), (17.7008, 83.29598), (17.70044, 83.29586), (17.69938, 83.29538),
         (17.69786, 83.29476), (17.69688, 83.29421)]
NORTH = [(17.70322, 83.29497), (17.70395, 83.29523), (17.70518, 83.29575), (17.70639, 83.29632), (17.70777, 83.29715),
         (17.7089, 83.29824), (17.70928, 83.29849), (17.71078, 83.29922), (17.71268, 83.30009), (17.71189, 83.30235),
         (17.71216, 83.30268), (17.71244, 83.30292), (17.71294, 83.30313), (17.71436, 83.30383), (17.7157, 83.3042),
         (17.71691, 83.30474), (17.71731, 83.30497), (17.71804, 83.3055), (17.71893, 83.30597), (17.71983, 83.30632),
         (17.71993, 83.30622), (17.72004, 83.30624), (17.7201, 83.30633), (17.7201, 83.3064), (17.72096, 83.30701),
         (17.72207, 83.30762), (17.72235, 83.30771), (17.72246, 83.3078), (17.72401, 83.30837)]
# direction: (road, the point distances are counted from)
ROADS = {"southbound": (SOUTH, LANE_MOUTH), "northbound": (NORTH, (17.71189, 83.30235))}
OFF_ROAD_M = 35                 # a reading further than this from the road's line is on another road
MAX_GAP_S = 900
BLACKOUT = {"2026-12-28", "2026-12-29", "2026-12-30"}
WIDENED = 1_798_050_600         # 24 December 2026, 00:00 IST: 29 more routes from here on
LANE, BEFORE, AFTER = (-50, 150), (-400, -200), (200, 400)      # metres past the lane's mouth
HOURS = {"6-9 AM": (6, 9), "9 AM-5 PM": (9, 17), "5-9 PM": (17, 21), "5-10 PM": (17, 22)}
KY = 110574
KX = 111320 * math.cos(math.radians(LANE_MOUTH[0]))


class Road:
    def __init__(self, points):
        self.p = [((lo - LANE_MOUTH[1]) * KX, (la - LANE_MOUTH[0]) * KY) for la, lo in points]
        self.at = [0.0]
        for a, b in zip(self.p, self.p[1:]):
            self.at.append(self.at[-1] + math.dist(a, b))
        self.length = self.at[-1]

    def place(self, lat, lon):
        """(metres along the road, metres off it)"""
        x, y = (lon - LANE_MOUTH[1]) * KX, (lat - LANE_MOUTH[0]) * KY
        best = (1e9, 0.0)
        for i, (a, b) in enumerate(zip(self.p, self.p[1:])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = dx * dx + dy * dy
            t = min(1, max(0, ((x - a[0]) * dx + (y - a[1]) * dy) / n)) if n else 0
            d = math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)
            if d < best[0]:
                best = (d, self.at[i] + t * math.sqrt(n))
        return best[1], best[0]


def steps(conn, direction, all_routes=False):
    """Every step between two readings of one bus along the road: (day, hour, from, to, seconds), with
    distances in metres past the reference point."""
    road, origin = Road(ROADS[direction][0]), ROADS[direction][1]
    zero = road.place(*origin)[0]
    parked = parking.parked_keys(conn)
    first14 = {r[0] for r in conn.execute("SELECT DISTINCT route_code FROM bus_obs WHERE fix_ts < ?", (WIDENED,))}
    lats, lons = [p[0] for p in ROADS[direction][0]], [p[1] for p in ROADS[direction][0]]
    box = (min(lats) - .001, max(lats) + .001, min(lons) - .001, max(lons) + .001)
    buses, seen = defaultdict(list), {}

    def place(la, lo):
        k = (la, lo)
        if k not in seen:
            inside = box[0] <= la <= box[1] and box[2] <= lo <= box[3]
            seen[k] = road.place(la, lo) if inside else (0, 1e9)
        return seen[k]

    for r in conn.execute("SELECT vehicle_id, fix_ts, route_code, lat, lon, prev_lat, prev_lon, prev_ts FROM bus_obs "
                          "WHERE prev_ts IS NOT NULL AND COALESCE(at_terminus, 0) = 0 ORDER BY vehicle_id, fix_ts"):
        dt = r["fix_ts"] - r["prev_ts"]
        if not 0 < dt <= MAX_GAP_S or (r["vehicle_id"], r["fix_ts"]) in parked:
            continue
        if not all_routes and r["route_code"] not in first14:
            continue
        (a, oa), (b, ob) = place(r["prev_lat"], r["prev_lon"]), place(r["lat"], r["lon"])
        if max(oa, ob) > OFF_ROAD_M or min(a, b) <= 2 or max(a, b) >= road.length - 2:
            continue
        straight = math.hypot((r["lon"] - r["prev_lon"]) * KX, (r["lat"] - r["prev_lat"]) * KY)
        buses[r["vehicle_id"]].append((r["fix_ts"], a, b, dt, straight))
    out = []
    for own in buses.values():
        for i, (ts, a, b, dt, straight) in enumerate(own):
            # which way is it going? its own move if it made one, else its nearest clear move after or before
            near = [own[i]] + own[i + 1:i + 7] + own[max(0, i - 6):i][::-1]
            way = next((m[2] - m[1] for m in near if abs(m[2] - m[1]) >= 40), 0)
            if way <= 0 or b - a <= -25 or b - a > 1.6 * straight + 60:
                continue
            s = ts + IST
            day = _date(s)
            if day not in BLACKOUT:
                out.append((day, s % 86400 // 3600, a - zero, b - zero, dt))
    return out


def _date(ist_s):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ist_s, timezone.utc).date().isoformat()


def time_and_buses(moves, start, stop, width=50):
    """For each `width` metres from start to stop: (seconds spent there by all buses, buses that drove through)."""
    n = round((stop - start) / width)
    spent, through = [0.0] * n, [0.0] * n
    for a, b, dt in moves:
        for c in (a, b):
            k = int((c - start) // width)
            if 0 <= k < n:
                spent[k] += dt / 2
        lo, hi = min(a, b), max(a, b)
        for k in range(max(0, int((lo - start) // width)), min(n, int((hi - start) // width) + 1)):
            x = start + k * width
            through[k] += max(0.0, min(hi, x + width) - max(lo, x)) / width
    return spent, through


def seconds(moves, start, stop, width=50):
    spent, through = time_and_buses(moves, start, stop, width)
    return [s / t if t else 0.0 for s, t in zip(spent, through)]


def _tables(rows, zones, hours):
    """{day: {(zone, hours): (spent, through)}}"""
    by = defaultdict(list)
    for day, h, a, b, dt in rows:
        for p, (h1, h2) in hours.items():
            if h1 <= h < h2:
                by[day, p].append((a, b, dt))
    days = sorted({r[0] for r in rows})
    return {d: {(z, p): time_and_buses(by[d, p], *zones[z]) for z in zones for p in hours} for d in days}


def _total(tables, days):
    out = {}
    for key in tables[days[0]]:
        spent = [sum(v) for v in zip(*(tables[d][key][0] for d in days))]
        thru = [sum(v) for v in zip(*(tables[d][key][1] for d in days))]
        out[key] = sum(s / t for s, t in zip(spent, thru) if t)
    return out


def with_range(tables, figure, draws=1000, seed=1):
    """(figure, low, high): the figure over all days, and its 95% range when whole days are redrawn."""
    days, rng = list(tables), random.Random(seed)
    sample = sorted(figure(_total(tables, [rng.choice(days) for _ in days])) for _ in range(draws))
    return figure(_total(tables, days)), sample[int(.025 * draws)], sample[int(.975 * draws)]


def extra(evening, quiet="6-9 AM"):
    return lambda t: t["lane", evening] - t["lane", quiet]


def local_extra(evening, quiet="6-9 AM"):
    """The evening's extra seconds at the lane, less the average extra on the 200 m either side."""
    def f(t):
        either = [t[z, evening] - t[z, quiet] for z in ("before", "after")]
        return extra(evening, quiet)(t) - sum(either) / 2
    return f


def summary(rows):
    t = _tables(rows, {"lane": LANE, "before": BEFORE, "after": AFTER}, HOURS)
    d = {"days": len(t), "first": min(t), "last": max(t)}
    for z in ("lane", "before", "after"):
        d[z] = {p: with_range(t, lambda x, z=z, p=p: x[z, p]) for p in HOURS}
    for p in ("5-9 PM", "5-10 PM"):
        d[f"extra {p}"] = with_range(t, extra(p))
        d[f"local extra {p}"] = with_range(t, local_extra(p))
    return d


def simulate(buses, slow, stop_s, rng, gaps, turn_off=.45):
    """Buses whose true times are known, read the way the feed reads them. slow: how many times slower the
    150 m from 50 m before the lane is; stop_s: mean seconds at the bus stop 75 m past it."""
    moves, truth, n = [], 0.0, 0
    for _ in range(buses):
        last = 36 if rng.random() < turn_off else 1800          # RK Beach buses turn off just after the lane
        x, t, track = -1700, 0.0, [(-1700, 0.0)]
        mood = rng.gammavariate(6, 1 / 6)
        while x < last:
            sec = 10 * 3.6 / 16.5 * mood * rng.gammavariate(3, 1 / 3) * (slow if -50 <= x < 100 else 1)
            if x == 70 and rng.random() < .9:
                sec += rng.expovariate(1 / stop_s)
            t += sec
            x += 10
            track.append((x, t))
            if LANE[0] < x <= LANE[1]:
                truth += sec * (1 if last > 36 else 0)
        n += last > 36
        now, i, seen = rng.uniform(0, 130), 0, []
        while now < track[-1][1]:
            while track[i + 1][1] < now:
                i += 1
            (xa, ta), (xb, tb) = track[i], track[i + 1]
            seen.append((now, xa + (xb - xa) * (now - ta) / (tb - ta) + rng.gauss(0, 9)))
            now += rng.choice(gaps)
        moves += [(a[1], b[1], b[0] - a[0]) for a, b in zip(seen, seen[1:]) if b[1] - a[1] > -25]
    return moves, truth / n


def check(gaps, buses=550, runs=30, seed=5):
    """[(case, true seconds over the lane stretch, seconds this method finds, their spread)]"""
    rng, out = random.Random(seed), []
    for name, slow, stop_s in (("quiet road", 1, 20), ("slow beside the lane", 2.2, 35)):
        true, found = [], []
        for _ in range(runs):
            m, t = simulate(buses, slow, stop_s, rng, gaps)
            true.append(t)
            found.append(sum(seconds(m, *LANE)))
        out.append((name, statistics.mean(true), statistics.mean(found), statistics.stdev(found)))
    return out


def show(v):
    return f"{v[0]:5.0f} ({v[1]:.0f} to {v[2]:.0f})"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--profile", action="store_true", help="seconds for each 50 m")
    ap.add_argument("--hours", action="store_true", help="hour by hour")
    ap.add_argument("--check", action="store_true", help="test on simulated buses")
    ap.add_argument("--json", help="write every figure to this file")
    a = ap.parse_args()
    conn = db.connect(a.db, readonly=True)
    res = {}
    for way in ROADS:
        rows = steps(conn, way)
        d = res[way] = {"summary": summary(rows)}
        s = d["summary"]
        d["profile"] = {p: [round(v, 1) for v in seconds([r[2:] for r in rows if h1 <= r[1] < h2], -400, 400)]
                        for p, (h1, h2) in HOURS.items()}
        d["hours"] = {h: [round(sum(seconds(m, *LANE)), 1),
                          round((sum(seconds(m, *BEFORE)) + sum(seconds(m, *AFTER))) / 2, 1), len(m)]
                      for h in range(5, 23) for m in [[r[2:] for r in rows if r[1] == h]]}
        week = {"Mon-Thu": lambda w: w < 4, "Fri-Sun": lambda w: w >= 4}
        from datetime import date
        d["week"] = {k: summary([r for r in rows if f(date.fromisoformat(r[0]).weekday())]) for k, f in week.items()}
        d["gaps"] = sorted(r[4] for r in rows)
        what = "the lane's mouth" if way == "southbound" else "where the road joins Town Kotha Road, across from the lane"
        print(f"\n{way}: seconds per bus over 200 m, {s['days']} days, {s['first']} to {s['last']}, {len(rows):,} steps"
              f"\n  counted from {what}\n{'':34}" + "".join(f"{p:>22}" for p in HOURS))
        for z, name in (("lane", "50 m before to 150 m after"), ("before", "400 m to 200 m before"), ("after", "200 m to 400 m after")):
            print(f"  {name:32}" + "".join(f"{show(s[z][p]):>22}" for p in HOURS))
        for p in ("5-9 PM", "5-10 PM"):
            print(f"  {p}: {show(s[f'extra {p}'])} more than early morning, {show(s[f'local extra {p}'])} of it only here")
        if a.profile:
            print("  from   to" + "".join(f"{p:>12}" for p in HOURS))
            for i in range(16):
                print(f"{-400 + 50 * i:6}{-350 + 50 * i:5}" + "".join(f"{d['profile'][p][i]:12.0f}" for p in HOURS))
        if a.hours:
            print("  hour   lane  either side")
            for h, (x, y, n) in d["hours"].items():
                print(f"{h:6}{x:7.0f}{y:13.0f}" + ("   fewer than 60 steps" if n < 60 else ""))
    if a.check or a.json:
        res["check"] = check(res["southbound"]["gaps"])
        print("\nSimulated buses: true seconds over the same 200 m, and what this method finds")
        for name, t, f, sd in res["check"]:
            print(f"  {name:22} true {t:5.0f}   found {f:5.0f} (give or take {sd:.0f})")
    if a.json:
        for way in ROADS:
            del res[way]["gaps"]
        with open(a.json, "w") as fh:
            json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main()
