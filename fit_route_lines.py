#!/usr/bin/env python3
"""Draw route lines from where the buses actually drive.

The timetable gives each route only a handful of timing points, so a line drawn through them
guesses the roads in between. This script needs no map server:

1. every GPS fix of every bus, laid on one 15 m grid, draws the city's bus roads as ridges; the
   OpenStreetMap lines already in vizbus/osm_lines.json are added as known roads;
2. for each direction of each route, its most complete trips are traced over that road map: the
   cheapest way through the trip's own fixes, in order, keeping to the ridges
   (the timetable's own points are tried too);
3. each traced line is scored against all the fixes of that direction, over every day there is:
   the share of fixes within 60 m of the line ("cover"), and the share of the line that passes
   within 400 m of a fix ("support"). A line that wanders off, doubles back or misses a stretch
   scores low. The best one is kept, and led through any place it still misses if that
   raises its score.

The result goes to vizbus/route_lines.json, keyed by route and stop sequence. A direction whose
present line (an OpenStreetMap relation, or an earlier trace) fits its buses is left alone; one whose
OSM relation does not fit gets "over_osm", which makes routenames.apply_lines draw the trace instead.

    pip install numpy scipy scikit-image
    python fit_route_lines.py data/shards            # one or more checkouts of the data branch

`--ends STOP_ID` traces nothing: it makes the lines already in the file that start or end at that stop do so
(run for 12361, R.K. Beach, on 27 Dec 2026). Look at the lines after either.

Fixes older than 12 hours have no trip id any more, and only a trip id says which direction a bus
was going, so give it a checkout from a day whose trips are wanted (git history keeps them).
"""
import argparse
import csv
import gzip
import json
import math
import multiprocessing
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import ndimage
from skimage.graph import route_through_array

from vizbus import config, db, routenames, shapes
from vizbus.export import SHARD_RE
from vizbus.routenames import line_key

RUNS_TRIED = 8
GOOD, NEAR_M, SUPPORT_M = 0.97, 60, 400
SOUTH, WEST, NORTH, EAST, CELL = 17.58, 83.02, 17.97, 83.42, 15.0     # the road map, in 15 m cells
OFF_ROAD = 25                            # so a gap in the fixes is not closed straight over the harbour
KY, KX = 110540, 106050                  # metres in a degree, at Visakhapatnam's latitude


def metres(a, b):
    k = math.cos(math.radians(a[0]))
    return math.hypot((a[1] - b[1]) * 111320 * k, (a[0] - b[0]) * 110540)


def _xy(points):
    q = np.asarray(points, float)
    return np.column_stack([q[:, 1] * KX, q[:, 0] * KY])


def off_line(points, runs):
    """Metres from each point to the nearest of a line's runs."""
    p, best = _xy(points), np.full(len(points), 1e9)
    for run in runs:
        q = _xy(run)
        a, d = q[:-1], np.diff(q, axis=0)
        d2 = np.maximum((d ** 2).sum(1), 1e-9)
        for k in range(0, len(p), 200):
            v = p[k:k + 200, None] - a
            t = np.clip((v * d).sum(2) / d2, 0, 1)
            best[k:k + 200] = np.minimum(best[k:k + 200], np.hypot(*np.moveaxis(v - t[..., None] * d, 2, 0)).min(1))
    return best


def length(runs):
    return sum(metres(a, b) for run in runs for a, b in zip(run, run[1:]))


def every(run, step):
    """Points every `step` metres along a run."""
    out, left = [run[0]], step
    for a, b in zip(run, run[1:]):
        d, at = metres(a, b), 0
        while d - at >= left:
            at += left
            out.append((a[0] + (b[0] - a[0]) * at / d, a[1] + (b[1] - a[1]) * at / d))
            left = step
        left -= d - at
    return out


def score(runs, fixes):
    """(cover, support): the share of the fixes near the line, and of the line near a fix."""
    if not runs or not fixes:
        return 0, 0
    cover = float((off_line(fixes, runs) <= NEAR_M).mean())
    along, f = _xy([p for run in runs for p in every(run, 150)]), _xy(fixes)
    support = float(np.mean([np.hypot(*(f - q).T).min() <= SUPPORT_M for q in along]))
    return round(cover, 3), round(support, 3)


def off_road(line, cost):
    """Metres of a line in stretches of over 200 m where no bus was ever seen."""
    total = run = 0
    for p in [*every(line, CELL), None]:
        if p is not None and inside(cell(p), cost) and cost[on_road(p, cost, 2)] > 0.8 * OFF_ROAD:
            run += CELL
        else:
            total += run if run > 200 else 0
            run = 0
    return total


def load_runs(conn, folders):
    """{shape_id: [one bus's run of one trip on one day, as [(t, lat, lon), ...]]}, longest first."""
    shape_of = dict(conn.execute("SELECT trip_id, shape_id FROM trip_shapes").fetchall())
    runs = defaultdict(lambda: defaultdict(dict))
    for folder in folders:
        for p in sorted(Path(folder).rglob("*_bus_obs.csv.gz")):
            if not SHARD_RE.match(p.name):
                continue
            with gzip.open(p, "rt", encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    if r["trip_id"] in shape_of:
                        t = int(r["fix_ts"])
                        runs[shape_of[r["trip_id"]]][(r["vehicle_id"], t // 43200)][t] = (float(r["lat"]), float(r["lon"]))
    return {s: sorted(([(t, *q) for t, q in sorted(v.items())] for v in d.values()), key=len, reverse=True)
            for s, d in runs.items()}


def clean(run):
    """Drop fixes that repeat a place (waiting) or jump faster than any bus."""
    out = [run[0]]
    for f in run[1:]:
        d, dt = metres(out[-1][1:], f[1:]), f[0] - out[-1][0]
        if d >= 60 and d / max(dt, 1) <= 28:
            out.append(f)
    return [f[1:] for f in out]


def fill(fixes, term, edge):
    """Other runs' fixes between a terminal and where this run starts, terminal first."""
    d0 = metres(term, edge)
    if d0 < 300:
        return []
    out, last = [], None
    for q in sorted((q for q in fixes if metres(q, term) < d0 - 150 and metres(q, edge) < d0 + 200),
                    key=lambda q: metres(q, term)):
        if last is None or metres(q, last) > 300:
            out.append(q)
            last = q
    return out


def road_map(folders, known):
    """What it costs to cross each 15 m cell of the city: 1 on a road, up to OFF_ROAD where no bus was ever
    seen. Roads are the ridges that every fix of every bus draws when they are all laid on one grid,
    and the lines already known from OpenStreetMap."""
    grid = np.zeros((int((NORTH - SOUTH) * KY / CELL), int((EAST - WEST) * KX / CELL)), np.float32)
    osm = np.ones_like(grid, bool)
    seen = set()
    for folder in folders:
        for p in Path(folder).rglob("*_bus_obs.csv.gz"):
            with gzip.open(p, "rt", encoding="utf-8", newline="") as fh:
                seen.update((r["vehicle_id"], r["fix_ts"], r["lat"], r["lon"]) for r in csv.DictReader(fh))
    for *_, la, lo in seen:
        c = cell((float(la), float(lo)))
        if inside(c, grid):
            grid[c] += 1
    for run in known:
        for p in every(run, 7):
            if inside(cell(p), grid):
                osm[cell(p)] = False
    dens = ndimage.gaussian_filter(np.minimum(grid, 8), 1.1)     # capped: a stop is not a wider road
    top = ndimage.maximum_filter(dens, size=9)
    good = np.where(top > 0, dens / np.maximum(top, 1e-6), 0) ** 1.5 * (1 - np.exp(-dens / 0.12))
    off = ndimage.distance_transform_edt(osm)
    good = np.where(off < 0.5, 1, np.where(off <= 2, good * 0.55, good))   # beside a known line: its own scatter
    return (1 + (OFF_ROAD - 1) * (1 - good)).astype(np.float32)


def cell(p):
    return round((p[0] - SOUTH) * KY / CELL), round((p[1] - WEST) * KX / CELL)


def inside(c, grid):
    return 0 <= c[0] < grid.shape[0] and 0 <= c[1] < grid.shape[1]


def on_road(p, cost, reach=3):
    """The most road-like cell within `reach` cells of a fix (GPS is off by 10 to 40 m)."""
    r, c = cell(p)
    r0, c0 = max(r - reach, 0), max(c - reach, 0)
    win = cost[r0:r + reach + 1, c0:c + reach + 1]
    rr, cc = np.indices(win.shape)
    k = np.argmin(win + 0.04 * OFF_ROAD * np.hypot(rr + r0 - r, cc + c0 - c))
    return r0 + int(rr.flat[k]), c0 + int(cc.flat[k])


def trace(points, cost):
    """The cheapest way along the road map through each point in turn. Returns [(lat, lon), ...]."""
    way = []
    pts = [on_road(p, cost) for p in points if inside(cell(p), cost)]
    for a, b in zip(pts, pts[1:]):
        if a == b:
            continue
        pad = 60 + int(0.5 * math.hypot(a[0] - b[0], a[1] - b[1]))
        r0, c0 = max(min(a[0], b[0]) - pad, 0), max(min(a[1], b[1]) - pad, 0)
        win = cost[r0:max(a[0], b[0]) + pad, c0:max(a[1], b[1]) + pad]
        leg, _ = route_through_array(win, (a[0] - r0, a[1] - c0), (b[0] - r0, b[1] - c0), geometric=True)
        way += [(r + r0, c + c0) for r, c in leg[1 if way else 0:]]
    way = cut_spurs(way)
    if len(way) < 2:
        return []
    k = np.array(way, float)
    pad = np.pad(k, ((2, 2), (0, 0)), mode="edge")
    k[1:-1] = sum(pad[i:len(k) + i] * w for i, w in enumerate((1, 2, 3, 2, 1)))[1:-1] / 9     # 15 m steps to a curve
    return [(SOUTH + r * CELL / KY, WEST + c * CELL / KX) for r, c in k]


def cut_spurs(way, longest=60):
    """Drop there-and-back stubs (a stray fix pulls the way up a side road): where it comes back to
    within a cell of where it was no more than `longest` cells earlier, having gone out and back."""
    out, at = [], {}
    for c in way:
        back = min((at[n] for n in ((c[0] + i, c[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1)) if n in at), default=None)
        if back is not None and 3 < len(out) - back <= longest:
            for q in out[back + 1:]:
                at.pop(q, None)
            del out[back + 1:]
        if not out or out[-1] != c:
            at[c] = len(out)
            out.append(c)
    return out


def candidates(runs, a, z):
    """The points of a direction's most complete trips, ends filled in: [(how, points)]."""
    fixes = [f[1:] for run in runs for f in run]
    a = a if min((metres(a, f) for f in fixes), default=1e9) < 300 else None     # some stops are misplaced
    z = z if min((metres(z, f) for f in fixes), default=1e9) < 300 else None

    def gaps(run):          # how much of the way a run leaves unseen
        pts = ([a] if a else []) + [f[1:] for f in run] + ([z] if z else [])
        return max((metres(p, q) for p, q in zip(pts, pts[1:])), default=1e9)
    out = []
    for run in sorted((r for r in runs if len(r) >= 4), key=gaps)[:RUNS_TRIED]:
        pts = clean(run)
        if len(pts) < 3:
            continue
        head = [a] + fill(fixes, a, pts[0]) if a else []
        tail = fill(fixes, z, pts[-1])[::-1] + [z] if z else []
        how = ", ends from other trips" if len(head) > 1 or len(tail) > 1 else ""
        out.append((f"a trip's {len(run)} fixes{how}", head + pts + tail))
    return out


def rank(scored, stops):
    """Best first: cover, support and the stops it serves, less a penalty for being longer than the shortest line that does as well,
    and for crossing ground where no bus was ever seen."""
    reach = {id(c): float((off_line(stops, [c[3]]) <= 400).mean()) for c in scored}      # stops it serves (some are misplaced)
    top = max(c[0] + reach[id(c)] for c in scored)
    short = min(length([c[3]]) for c in scored if c[0] + reach[id(c)] >= top - 0.05)
    return sorted(scored, key=lambda c: c[0] + c[1] + reach[id(c)] - 0.5 * max(0, length([c[3]]) / short - 1)
                  - 0.1 * off_road(c[3], _COST[0]) / 1000, reverse=True)


def improve(best, fixes, stops):
    """Lead the line through the places it misses, one at a time, for as long as that raises its score."""
    tried = set()
    for _ in range(12):
        cover, support, how, line, via, _ = best
        off = off_line(fixes, [line])
        missed = [f for f, d in zip(fixes, off) if d > NEAR_M and f not in tried]
        if cover >= 0.97 or not missed:
            break
        near = lambda f: sum(metres(f, g) < 250 for g in missed)
        f = max(missed, key=near)               # the busiest missed place first
        tried |= {g for g in missed if metres(f, g) < 100}
        k = min(range(1, len(via)), key=lambda i: metres(via[i - 1], f) + metres(f, via[i]) - metres(via[i - 1], via[i]))
        new = via[:k] + [f] + via[k:]
        line = trace(new, _COST[best[5]])
        if line:
            got = (*score([line], fixes), how, line, new, best[5])
            if rank([best, got], stops)[0] is got and sum(got[:2]) > sum(best[:2]):
                best = got
    return best


def fit(job):
    """One direction: (sid, score now, best or None)."""
    sid, runs, fixes, stops, now, timetable = job
    ways = candidates(runs, stops[0], stops[-1])
    if timetable:
        ways.append(("the timetable's points", [p for run in timetable for p in every(run, 400)] + [timetable[-1][-1]]))
    scored = []
    for how, via in ways:
        # a side street no bus was seen on costs a lot (no short cut over the harbour) or less (no long
        # way round for want of a cross street): the score decides
        for grid in _COST:
            line = trace(via, grid)
            if line:
                scored.append((*score([line], fixes), how, line, via, grid is _COST[1]))
    if not scored or not fixes:
        return sid, score(now, fixes), None
    tops = [improve(c, fixes, stops) for c in rank(scored, stops)[:2]]
    return sid, score(now, fixes), rank(tops, stops)[0]


def end_at(line, stop, refs, reach=40):
    """A line whose first point should be `stop`: cut back to it where it runs past, or led to it along the
    first of refs ([(name, line)], lines the same way) that passes both the stop and where this line starts.
    Returns (line, what was done or None). An end 100 m or less from the stop is left alone."""
    near = lambda pts, p: min(range(len(pts)), key=lambda i: metres(pts[i], p))
    pts = every(line, 10)
    if metres(pts[0], stop) <= 100:
        return line, None
    i = near(pts, stop)
    if metres(pts[i], stop) <= 100:
        return pts[i:], "end cut back to the stop"
    for name, ref in refs:
        r = every(ref, 10)
        i, j = near(r, stop), near(r, pts[0])
        if metres(r[i], stop) <= 100 and metres(r[j], pts[0]) <= reach and i < j:
            return r[i:j] + pts, f"end from {name}'s line"
    return line, None


def fix_ends(out, stop_id, at):
    """Make every traced line that starts or ends at stop_id do so where the buses stop."""
    ways = {}
    for key, v in out.items():
        rid, _, ids = key.partition("|")
        line = shapes.decode(v["line"])
        ways[key] = rid, ids.split(), line
    for key, (rid, ids, line) in ways.items():
        if stop_id not in (ids[0], ids[-1]):
            continue
        out_way = ids[0] == stop_id
        refs = []
        for k, (r, i, ln) in ways.items():
            if k != key and stop_id in i and i.index(stop_id) < len(i) - 1 if out_way else k != key and stop_id in i[1:]:
                refs.append((r != rid, routenames.PUBLIC[r][0], ln if out_way else ln[::-1]))
        refs = [(n, ln) for _, n, ln in sorted(refs, key=lambda x: x[0])]
        new, how = end_at(line if out_way else line[::-1], at, refs)
        d = metres((line if out_way else line[::-1])[0], at)
        print(f"{routenames.PUBLIC[rid][0]:7}{'from' if out_way else 'to':5}{stop_id}: ended {d:.0f} m off; {how or 'left'}")
        if how:
            out[key]["line"] = shapes.encode(shapes.simplify(new if out_way else new[::-1], 4))
            out[key]["from"] += f", {how}"


_COST = []


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("shards", nargs="*", help="checkouts of the data branch")
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--route", action="append", help="only these public route numbers")
    ap.add_argument("--out", default=str(config.ROUTE_LINES_PATH))
    ap.add_argument("--ends", metavar="STOP_ID", help="trace nothing: make the lines that start or end at this stop do so")
    a = ap.parse_args()
    conn = db.connect(a.db, readonly=True)
    if a.ends:
        out = json.loads(Path(a.out).read_text(encoding="utf-8"))
        fix_ends(out, a.ends, tuple(conn.execute("SELECT lat, lon FROM stops WHERE stop_id=?", (a.ends,)).fetchone()))
        Path(a.out).write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
        return
    stops = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT stop_id, lat, lon FROM stops")}
    sources = json.loads(db.get_meta(conn, "line_sources", "{}"))
    out_path = Path(a.out)
    out = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    osm = [run for rel in routenames.osm_lines().values() for r in rel for run in r[2]]
    cost = road_map(a.shards, osm)
    _COST.extend([cost, 1 + (cost - 1) * 9 / (OFF_ROAD - 1)])
    by_shape = load_runs(conn, a.shards)
    rows = conn.execute("SELECT shape_id, route_id, stop_ids, line FROM route_shapes ORDER BY route_id").fetchall()
    places = {r[0]: sorted({(round(f[1], 4), round(f[2], 4)) for run in by_shape.get(r[0], []) for f in run}) for r in rows}
    of_route = {}
    for sid, rid, *_ in rows:
        of_route.setdefault(rid, set()).update(places[sid])
    jobs, info = [], {}
    for sid, rid, stop_ids, line in rows:
        if a.route and routenames.PUBLIC[rid][0] not in a.route:
            continue
        ids, src = stop_ids.split(), sources.get(sid, {}).get("source")
        fixes = places[sid] if len(places[sid]) >= 40 else sorted(of_route[rid])       # too few: both directions'
        now = [shapes.decode(x) for x in (line or "").split()]
        if src in ("osm", "bus") and (not fixes or min(score(now, fixes)) >= GOOD):
            continue
        info[sid] = rid, ids, src, len(fixes)
        jobs.append((sid, by_shape.get(sid, []), fixes, [stops[i] for i in ids if i in stops], now, now if src == "timetable" else None))
    best = {}
    with ProcessPoolExecutor(mp_context=multiprocessing.get_context("fork")) as pool:
        for sid, now, pick in pool.map(fit, jobs):
            rid, ids, src, n = info[sid]
            code = routenames.PUBLIC[rid][0]
            if not pick:
                print(f"{code:7}{sid}: {n} places, nothing to trace (now {src} {now})")
                continue
            keep = src in ("osm", "bus") and sum(pick[:2]) <= sum(now) + 0.02
            print(f"{code:7}{sid}: {n} places; {src} {now} -> {pick[:2]} {length([pick[3]]) / 1000:.1f} km, off road {off_road(pick[3], _COST[0]) / 1000:.1f}, {pick[2]}"
                  f"{' (kept as it was)' if keep else ''}")
            if not keep:
                best[sid] = {"ids": ids, "rid": rid, "cover": pick[0], "support": pick[1], "how": pick[2], "line": pick[3], "src": src}
    for sid, rid, stop_ids, _ in rows:      # directions with no trace of their own
        ids = stop_ids.split()
        opp = [b for b in best.values() if b["rid"] == rid and b["ids"] == ids[::-1]]
        if sid not in best and sources.get(sid, {}).get("source") == "timetable" and opp:
            best[sid] = {**opp[0], "ids": ids, "line": opp[0]["line"][::-1], "how": opp[0]["how"] + ", the other direction reversed"}
    for b in best.values():
        out[line_key(b["rid"], b["ids"])] = {
            "line": shapes.encode(shapes.simplify(b["line"], 4)), "from": b["how"], "cover": b["cover"], "support": b["support"],
            "source": "collected GPS (fit_route_lines.py)", **({"over_osm": True} if b["src"] == "osm" else {})}
    out_path.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    print(f"Wrote {len(best)} new route lines ({len(out)} in all) to {out_path}")


if __name__ == "__main__":
    main()
