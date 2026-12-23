"""Static reference data: APSRTC timetable (GTFS) + road segments + corridor."""
import csv
import gzip
import io
import json
import time
import zipfile
from collections import defaultdict
from pathlib import Path

from . import config, feeds, routenames, shapes
from .geo import in_bbox


def get_gtfs_zip(path=None, log=print):
    """Use a local apsrtc.zip (e.g. from a clone of reclaimchennai/India_GTFS)
    or download it into data/."""
    if path:
        return Path(path)
    dest = config.DATA_DIR / "apsrtc.zip"
    if dest.exists() and time.time() - dest.stat().st_mtime < 7 * 86400:
        return dest
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    for url in (config.GTFS_ZIP_URL, config.GTFS_ZIP_MIRROR):
        try:
            log(f"Downloading APSRTC GTFS from {url} ...")
            _, _, body = feeds.fetch(url, timeout=180)
            dest.write_bytes(body)
            return dest
        except feeds.FetchError as e:
            log(f"  failed: {e}")
    raise SystemExit("Could not download the APSRTC GTFS. Pass --gtfs path/to/apsrtc.zip")


def _rows(zf, name):
    with zf.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))


def _route_desc(desc):
    """'City · City Ordinary · 232 trips/day' -> ('City', 'City Ordinary', 232)."""
    parts = [p.strip() for p in (desc or "").split("·")]
    scope = parts[0] if parts else ""
    category = parts[1] if len(parts) > 1 else ""
    tpd = None
    if len(parts) > 2 and parts[2].split(" ")[0].isdigit():
        tpd = int(parts[2].split(" ")[0])
    if scope not in ("City", "Intercity"):
        scope, category = "Other", ""
    return scope, category, tpd


def _towards(name):
    n = name.upper()
    if "POST OFFICE" in n:
        return "Old Post Office"
    if "POORNA" in n or "PURNA" in n:
        return "Poorna Market"
    if "KOTH" in n:
        return "Town Kotha Road"
    return name.title()


def _merge_roads(doc, path, log):
    """The traffic API lists only roads that buses used lately, so at night it leaves most out. Add
    the ones an earlier build saw (kept in path, a .json.gz), and remember any new one there."""
    path = Path(path)
    known = {}
    if path.exists():
        try:
            known = json.loads(gzip.decompress(path.read_bytes()))
        except (OSError, ValueError, EOFError) as e:
            log(f"  could not read {path}: {e}")
    fresh = {f["properties"]["id"]: f for f in doc.get("features", [])
             if (f.get("geometry") or {}).get("type") == "LineString"}
    if set(fresh) - set(known):
        body = json.dumps({**known, **fresh}, separators=(",", ":"), sort_keys=True).encode()
        path.write_bytes(gzip.compress(body, mtime=0))
    log(f"  {len(fresh)} roads now, {len(set(known) - set(fresh))} more remembered")
    return {**doc, "features": list({**known, **fresh}.values())}


def build(conn, gtfs_path=None, force_corridor=False, log=print, roads_path=None):
    bbox = config.VIZAG_BBOX
    zpath = get_gtfs_zip(gtfs_path, log)
    log(f"Reading {zpath}")
    zf = zipfile.ZipFile(zpath)

    stops = {}
    for r in _rows(zf, "stops.txt"):
        lat, lon = float(r["stop_lat"]), float(r["stop_lon"])
        stops[r["stop_id"]] = (r["stop_name"], lat, lon)
    vizag_stops = {sid for sid, (_, lat, lon) in stops.items() if in_bbox(lat, lon, bbox)}

    seq = defaultdict(list)
    for r in _rows(zf, "stop_times.txt"):
        seq[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"]))
    trip_stops = {}
    for tid, lst in seq.items():
        lst.sort()
        ids = [s for _, s in lst]
        if any(s in vizag_stops for s in ids):
            trip_stops[tid] = ids
    del seq

    routes = {r["route_id"]: r for r in _rows(zf, "routes.txt")}
    trips = {}
    for r in _rows(zf, "trips.txt"):
        if r["trip_id"] in trip_stops and r["route_id"] in routenames.KEEP:   # only the routes covered
            trips[r["trip_id"]] = r
    kept = {t["route_id"] for t in trips.values()}
    log(f"  {len(trips)} trips on {len(kept)} of the {len(routenames.KEEP)} routes covered")
    if len(kept) < len(routenames.KEEP):
        log(f"  WARNING: not in this timetable: {', '.join(sorted(routenames.KEEP - kept))} "
            "(renamed? update vizbus/routenames.py)")

    # Road segments + 7-day typical speed by hour, from the traffic API.
    log("Fetching road segments and 7-day hourly profiles from the traffic API ...")
    _, _, seg_doc = feeds.traffic_speeds(bbox, when="typical", profile=True)
    if roads_path:
        seg_doc = _merge_roads(seg_doc, roads_path, log)
    now = int(time.time())
    corridor_names = {n.upper() for n in config.CORRIDOR_STOP_NAMES}
    seg_rows, corridor_feats, stop_fix = [], [], {}
    for f in seg_doc.get("features", []):
        p, g = f["properties"], f.get("geometry") or {}
        if g.get("type") != "LineString":
            continue
        sid = p["id"]
        pair = sid.split(":", 1)[-1].split("|")
        a, b = (pair + [None, None])[:2]
        coords = g["coordinates"]
        stop_fix[a] = (p.get("from_stop"), coords[0][1], coords[0][0])
        stop_fix[b] = (p.get("to_stop"), coords[-1][1], coords[-1][0])
        in_corr = int((p.get("from_stop") or "").upper() in corridor_names and
                      (p.get("to_stop") or "").upper() in corridor_names)
        seg_rows.append((sid, a, b, p.get("from_stop"), p.get("to_stop"), p.get("length_m"),
                         json.dumps(coords), p.get("free_flow_kmph"),
                         json.dumps(p.get("typical_kmph_by_hour")), in_corr, now))
        if in_corr:
            corridor_feats.append({
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coords},
                "properties": {"segment_id": sid, "from": p.get("from_stop"), "to": p.get("to_stop"),
                               "buffer_m": config.CORRIDOR_BUFFER_M},
            })
    log(f"  {len(seg_rows)} road segments, {len(corridor_feats)} in the corridor")

    with conn:
        conn.execute("DELETE FROM stops")
        for sid in vizag_stops | set(stop_fix):
            if sid in stop_fix and stop_fix[sid][1] is not None:
                name = stops.get(sid, (stop_fix[sid][0],))[0]
                conn.execute("INSERT OR REPLACE INTO stops VALUES(?,?,?,?,?)",
                             (sid, name, stop_fix[sid][1], stop_fix[sid][2], "traffic"))
            elif sid in stops:
                n, lat, lon = stops[sid]
                conn.execute("INSERT OR REPLACE INTO stops VALUES(?,?,?,?,?)", (sid, n, lat, lon, "gtfs"))

        conn.execute("DELETE FROM trips")
        conn.executemany("INSERT INTO trips VALUES(?,?,?,?,?,?)", [
            (tid, t["route_id"], t.get("trip_headsign"), t.get("trip_type"),
             trip_stops[tid][0], trip_stops[tid][-1]) for tid, t in trips.items()])

        conn.execute("DELETE FROM segments")
        conn.executemany("INSERT INTO segments VALUES(?,?,?,?,?,?,?,?,?,?,?)", seg_rows)

        seg_ids = {r[0] for r in seg_rows}
        corr_ids = {r[0] for r in seg_rows if r[9]}
        rs = defaultdict(int)
        corridor_trips = defaultdict(int)
        for tid, t in trips.items():
            ids = trip_stops[tid]
            used_corr = False
            for a, b in zip(ids, ids[1:]):
                sid = f"andhra-pradesh:{a}|{b}"
                if sid in seg_ids:
                    rs[(t["route_id"], sid)] += 1
                    used_corr |= sid in corr_ids
            if used_corr:
                corridor_trips[t["route_id"]] += 1
        conn.execute("DELETE FROM route_segments")
        conn.executemany("INSERT INTO route_segments VALUES(?,?,?)",
                         [(r, s, n) for (r, s), n in rs.items()])

        stored_stops = {r[0] for r in conn.execute("SELECT stop_id FROM stops")}
        corr_pairs = {tuple(s.split(":", 1)[-1].split("|")[:2]) for s in corr_ids}
        wanted = {t.get("shape_id") for t in trips.values() if t.get("shape_id")}
        log(f"Reading {len(wanted)} route shapes ...")
        shape_pts = shapes.read_shapes(_rows(zf, "shapes.txt"), wanted)
        seg_geoms = {}
        for r in seg_rows:
            seg_geoms[(r[1], r[2])] = json.loads(r[6])
        stop_xy = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT stop_id, lat, lon FROM stops")}
        shape_rows, trip_rows = shapes.build_rows(trips, trip_stops, shape_pts, stored_stops,
                                                  corr_pairs, bbox, stop_xy, seg_geoms)
        del shape_pts
        conn.execute("DELETE FROM route_shapes")
        conn.executemany("INSERT INTO route_shapes VALUES(?,?,?,?,?,?)", shape_rows)
        conn.execute("DELETE FROM trip_shapes")
        conn.executemany("INSERT INTO trip_shapes VALUES(?,?)", trip_rows)
        n_src = routenames.apply_lines(conn)
        log(f"  {len(shape_rows)} route lines: " + ", ".join(f"{n} from {k}" for k, n in sorted(n_src.items())))

        conn.execute("DELETE FROM routes")
        used_routes = {t["route_id"] for t in trips.values()}
        for rid in used_routes:
            r = routes.get(rid, {})
            scope, category, tpd = _route_desc(r.get("route_desc"))
            conn.execute("INSERT INTO routes VALUES(?,?,?,?,?,?,?)",
                         (rid, r.get("route_short_name"), r.get("route_long_name"), scope, category,
                          tpd, corridor_trips.get(rid, 0)))
        routenames.apply_routes(conn)        # the numbers on the buses and on Google Maps
        routenames.restrict(conn)            # and the roads only other routes use
        from .db import set_meta
        set_meta(conn, "static_built", now)
        set_meta(conn, "segment_profiles_updated", now)
        set_meta(conn, "gtfs_source", str(zpath))

    n_corr_routes = sum(1 for v in corridor_trips.values() if v)
    log(f"  {n_corr_routes} timetabled routes use the corridor")

    if corridor_feats and (force_corridor or not config.CORRIDOR_PATH.exists()):
        ends = {}
        for f in corridor_feats:
            c, pr = f["geometry"]["coordinates"], f["properties"]
            ends.setdefault(_towards(pr["from"]), c[0])
            ends.setdefault(_towards(pr["to"]), c[-1])
        names = list(config.CORRIDOR_AXIS_NAMES)
        axis = None
        if all(n in ends for n in names):
            axis = {"from": ends[names[0]], "from_name": names[0], "to": ends[names[1]], "to_name": names[1]}
        config.CORRIDOR_PATH.write_text(json.dumps({
            "type": "FeatureCollection",
            "name": config.CORRIDOR_NAME,
            "note": ("Edit freely: LineStrings count points within buffer_m metres; Polygons count "
                     "points inside them. 'axis' sets the two ends used to tell direction of travel."),
            "axis": axis,
            "features": corridor_feats,
        }, indent=1), encoding="utf-8")
        log(f"Wrote {config.CORRIDOR_PATH}")
    elif not corridor_feats:
        log("WARNING: no corridor segments matched CORRIDOR_STOP_NAMES; corridor.geojson not written")


def refresh_segment_profiles(conn):
    """Update typical-by-hour profiles and free-flow speeds (they roll over 7 days)."""
    _, _, doc = feeds.traffic_speeds(config.VIZAG_BBOX, when="typical", profile=True)
    now = int(time.time())
    n = 0
    with conn:
        for f in doc.get("features", []):
            p = f["properties"]
            cur = conn.execute("UPDATE segments SET free_flow_kmph=?, typical_by_hour=?, updated=? "
                               "WHERE segment_id=?",
                               (p.get("free_flow_kmph"), json.dumps(p.get("typical_kmph_by_hour")), now, p["id"]))
            n += cur.rowcount
        from .db import set_meta
        set_meta(conn, "segment_profiles_updated", now)
    return n
