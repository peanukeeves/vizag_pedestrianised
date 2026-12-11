#!/usr/bin/env python3
"""Rebuild route lines from where the buses actually drive.

The timetable gives each route only a handful of timing points, so a line drawn through
them guesses the roads in between. This script takes the collected GPS fixes of each
route's own buses, picks the most complete trip in each direction, and snaps it to the
OpenStreetMap road network with Valhalla's bus map-matching (the public server run by
FOSSGIS, valhalla1.openstreetmap.de). A direction whose trace is incomplete borrows its
missing ends from the route's other trips, or uses the complete opposite direction
reversed (only one with the same stops). The result goes to vizbus/route_lines.json, keyed
by route and stop sequence, which static.py uses in place of its own line for those routes.

    python fit_route_lines.py                 # the routes in vizbus/routenames.py
    python fit_route_lines.py --db other.sqlite --route a232-arilova-colony-old-head-post-office

It needs a database with collected fixes (build_db.py loads them from the data branch).
Each line was checked by eye against Google Maps' transit line for the same route.
"""
import argparse
import json
import math
import time
import urllib.error
import urllib.request
from pathlib import Path

from vizbus import config, db, routenames, shapes
from vizbus.routenames import line_key

VALHALLA = "https://valhalla1.openstreetmap.de/trace_route"
OUT = config.ROUTE_LINES_PATH
END_OK_M, GAP_OK_S = 700, 700         # a trace counts as complete within these


def metres(a, b):
    k = math.cos(math.radians(a[0]))
    return math.hypot((a[1] - b[1]) * 111320 * k, (a[0] - b[0]) * 110540)


def best_trip(conn, shape_id, a, z):
    """The most complete trace of one timetable shape: [(t, lat, lon)], end gaps (m), largest gap (s)."""
    best = None
    for (tid,) in conn.execute("SELECT trip_id FROM trip_shapes WHERE shape_id=?", (shape_id,)):
        pts, seen = [], set()
        for t, la, lo in conn.execute("SELECT fix_ts, lat, lon FROM bus_obs WHERE trip_id=? ORDER BY fix_ts", (tid,)):
            if t not in seen:
                seen.add(t)
                pts.append((t, la, lo))
        if len(pts) < 5:
            continue
        da = min(metres(p[1:], a) for p in pts)
        dz = min(metres(p[1:], z) for p in pts)
        gap = max(q[0] - p[0] for p, q in zip(pts, pts[1:]))
        score = (da < 600) + (dz < 600) - gap / 1800 + len(pts) / 200
        if not best or score > best[0]:
            best = (score, tid, pts, round(da), round(dz), gap)
    return best


def fill(others, term, edge, reverse):
    """Fixes from the route's other trips that lie between a terminal and where this trace starts."""
    d0 = metres(term, edge)
    if d0 < 400:
        return []
    cand = sorted({(round(la, 4), round(lo, 4)) for la, lo in others
                   if metres((la, lo), term) < d0 - 150 and metres((la, lo), edge) < d0 + 300},
                  key=lambda q: metres(q, term))
    out, last = [], None
    for q in cand:
        if last is None or metres(q, last) > 250:
            out.append(q)
            last = q
    return out[::-1] if reverse else out


def match(points):
    """Snap [(lat, lon), ...] to the road network for a bus. Returns [(lat, lon), ...] and km."""
    body = json.dumps({"shape": [{"lat": la, "lon": lo, "type": "break" if i in (0, len(points) - 1) else "via"}
                                 for i, (la, lo) in enumerate(points)],
                       "costing": "bus", "shape_match": "map_snap",
                       "trace_options": {"search_radius": 60, "gps_accuracy": 25}}).encode()
    req = urllib.request.Request(VALHALLA, data=body, headers={"Content-Type": "application/json",
                                                               "User-Agent": "vizag-bus-dashboard"})
    d = json.load(urllib.request.urlopen(req, timeout=90))
    line = [p for leg in d["trip"]["legs"] for p in shapes.decode(leg["shape"], precision=6)]
    return line, round(d["trip"]["summary"]["length"], 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--route", action="append", help="timetable route_id (default: every route in routenames.py)")
    ap.add_argument("--out", default=str(OUT), help=f"lines file to update (default {OUT.relative_to(config.ROOT)})")
    a = ap.parse_args()
    out_path = Path(a.out)
    conn = db.connect(a.db, readonly=True)
    stops = {r[0]: (r[1], r[2], r[3]) for r in conn.execute("SELECT stop_id, name, lat, lon FROM stops")}
    out = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    for rid in a.route or list(routenames.PUBLIC):
        fitted = {}
        rows = conn.execute("SELECT shape_id, stop_ids FROM route_shapes WHERE route_id=?", (rid,)).fetchall()
        for sid, stop_ids in rows:
            ids = stop_ids.split()
            if len(ids) < 2:
                continue
            A, Z = stops[ids[0]][1:], stops[ids[-1]][1:]
            b = best_trip(conn, sid, A, Z)
            if not b:
                print(f"{rid} {sid}: no bus trace")
                continue
            _, tid, pts, da, dz, gap = b
            others = conn.execute("SELECT lat, lon FROM bus_obs WHERE route_id=? AND trip_id<>?", (rid, tid)).fetchall()
            head = fill(others, A, pts[0][1:], False)
            tail = fill(others, Z, pts[-1][1:], True)
            try:
                line, km = match([A] + head + [p[1:] for p in pts] + tail + [Z])
            except (urllib.error.URLError, OSError, KeyError, ValueError) as e:
                print(f"{rid} {sid}: map matching failed: {e}")
                continue
            fitted[sid] = {"ids": ids, "line": line, "km": km, "trip": tid,
                           "complete": max(da, dz) <= END_OK_M and gap <= GAP_OK_S, "filled": bool(head or tail)}
            print(f"{rid} {sid} {stops[ids[0]][0]} -> {stops[ids[-1]][0]}: trip {tid}, {len(pts)} fixes, "
                  f"ends {da}/{dz} m, {km} km{' (ends filled from other trips)' if head or tail else ''}")
            time.sleep(1)    # a shared public server
        # One line per direction: its own complete trace; else the complete opposite direction reversed;
        # else its own trace with filled ends, unless that is far longer than the other way.
        for sid, stop_ids in rows:
            ids = stop_ids.split()
            if len(ids) < 2:
                continue
            v = fitted.get(sid)
            opp = [o for o in fitted.values() if o["ids"] == ids[::-1]]     # same stops, the other way
            if v and v["complete"]:
                line, how = v["line"], f"bus trip {v['trip']}"
            elif any(o["complete"] for o in opp):
                o = next(o for o in opp if o["complete"])
                line, how = o["line"][::-1], f"bus trip {o['trip']}, reversed"
            elif v and (not opp or v["km"] <= 1.3 * min(o["km"] for o in opp)):
                line, how = v["line"], f"bus trip {v['trip']}, ends from other trips"
            else:
                print(f"{rid} {sid}: no line good enough; the timetable's line stays")
                continue
            out[line_key(rid, ids)] = {"line": shapes.encode(shapes.simplify(line, 3)), "from": how,
                                                 "source": "collected GPS, map-matched to OpenStreetMap by Valhalla"}
    out_path.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    print(f"Wrote {len(out)} route lines to {out_path}")


if __name__ == "__main__":
    main()
