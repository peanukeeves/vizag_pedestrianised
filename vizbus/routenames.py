"""The routes this dashboard covers, by their public names: the buses that serve Old Head Post
Office, and every other route that calls at Jagadamba (added 24 Dec 2026) or R.K. Beach (27 Dec 2026),
in either direction.

Google Maps' "Old Head Post Office" bus stop lists fourteen: 5, 5S, 5V, 6D, 25E, 25P, 48A, 52D,
52V/G, 60, 60C, 60H, APSRTC and Apsrtc. The last two are buses Google shows with no number:
"APSRTC" to Venkojipalem and RTC Complex, and "Apsrtc" to Waltair Depot. Everything on neither list
(other routes, and buses on trips the timetable does not list) is left out of the collection,
the analysis and the map (prune.py removes it from data collected earlier).

The timetable (India_GTFS apsrtc.zip) and the live feed only carry APSRTC's internal codes
(A011, A232, CH03 ...). Each was matched to its public name on 11 and 15 Dec 2026 by departure
time: Google's departures from Old Head Post Office (its departure board, and transit
directions asked for an exact departure time) leave at the same minutes, to the same places,
as the timetable's trips; e.g. 60C to Arilova Colony at 16:10, 16:20, 16:30 ... is A232, and
"Apsrtc" to Waltair Depot at 19:25, 19:45, 20:10 ... is CH01.

The Jagadamba routes are every timetable route in Visakhapatnam with a trip that calls at the stop
"Jagadamba" (JAGADAMBA_STOP). Their public numbers come from published route lists (APSRTC depot
list, Wikipedia's RK Beach page, the OpenStreetMap wiki, sachivalayam.in), given only where
the published route runs the same way between the same ends, or ends one stop away: 99, 28, 28A,
28A/D, 28H, 28P, 28Z/H, 68K, 10K, 25M, 25D/V, 1T, 63C and 66V. The rest have no published number that
fits, so they keep APSRTC's own timetable code (A024, PP18, MK03 ...). Unlike the first fourteen,
none of these was checked against Google Maps' departure times.

The R.K. Beach stop (RK_BEACH_STOP) was added for Pandurangaswamy Temple Road. All but one of the 30
timetable routes that call there also call at Jagadamba; RK_BEACH_ROUTES is the one that does not.

Lines on the map, best first: the route's OpenStreetMap relation (osm_lines.json, from
fetch_osm_lines.py; reversed when OSM maps only the other direction), else the roads its own
buses were seen driving, map-matched to OpenStreetMap (route_lines.json, fit_route_lines.py),
else a line through the timetable's stops.
"""
import json
from difflib import SequenceMatcher
from pathlib import Path

from . import config, shapes
from .db import set_meta

OHPO = "Old Head Post Office"

JAGADAMBA_STOP = "240929"
RK_BEACH_STOP = "12361"

# timetable route_id -> (public route number, name as Google Maps and APSRTC give it)
OHPO_ROUTES = {
    "ao12-old-head-post-office-pendurthi": ("5", f"{OHPO} – Pendurthi"),
    "ao11-old-head-post-office-srama-shakti-nagar": ("5S", f"{OHPO} – Srama Shakti Nagar"),
    "ao41-old-head-post-office-vuda-colony": ("5V", f"{OHPO} – Vuda Colony"),
    "ao31-dabbanda-old-head-post-office": ("6D", f"{OHPO} – Dabbanda"),
    "km02-amaravathi-colony-old-head-post-office": ("25E", f"{OHPO} – Amaravathi Colony"),
    "pp20-old-head-post-office-pothinamallayyapalem": ("25P", f"{OHPO} – Pothinamallayyapalem"),
    "pp04-old-head-post-office-pothinamallayyapalem": ("25P", f"{OHPO} – Pothinamallayyapalem"),
    "ch03-madhavadhara-vuda-colony-old-head-post-office": ("48A", f"{OHPO} – Madhavadhara Vuda Colony"),
    "a011-old-head-post-office-ravindranagar": ("52D", f"{OHPO} – Ravindranagar"),
    "a024-old-head-post-office-sagarnagar": ("52V/G", f"{OHPO} – Sagarnagar"),
    "h012-gollala-endada-old-head-post-office": ("52V/G", f"{OHPO} – Gollala Endada"),
    "ao21-old-head-post-office-simhachalam": ("60", f"{OHPO} – Simhachalam"),
    "ds41-old-head-post-office-simhachalam-depot": ("60", f"{OHPO} – Simhachalam Depot"),
    "a232-arilova-colony-old-head-post-office": ("60C", f"{OHPO} – Arilova Colony"),
    "a221-arilova-colony-old-head-post-office": ("60C", f"{OHPO} – Arilova Colony"),
    "ao22-old-head-post-office-simhachalam-hill": ("60H", f"{OHPO} – Simhachalam Hill"),
    "gc21-old-head-post-office-venkojipalem": ("APSRTC", f"{OHPO} – Venkojipalem"),
    "gc21-old-head-post-office-rtc-complex-vsp": ("APSRTC", f"{OHPO} – RTC Complex VSP"),
    "ch01-old-head-post-office-waltair-depot": ("Apsrtc", f"{OHPO} – Waltair Depot"),
}
# the other routes that call at Jagadamba, busiest first
JAGADAMBA_ROUTES = {
    "or92-old-gajuwaka-r-k-beach": ("99", "RK Beach – Old Gajuwaka"),
    "f017-r-k-beach-simhachalam-hill": ("28H", "RK Beach – Simhachalam Hill"),
    "f091-r-k-beach-simhachalam": ("28", "RK Beach – Simhachalam"),
    "g035-kottavalasa-r-k-beach": ("68K", "RK Beach – Kottavalasa"),
    "kg01-kailasagiri-railway-station-vsp": ("10K", "Railway Station – Kailasagiri"),
    "mk05-boravanipalem-r-k-beach": ("25M", "RK Beach – Boravanipalem"),
    "a024-gollala-endada-town-kotharoad": ("A024", "Town Kotha Road – Gollala Endada"),
    "pp18-pothinamallayyapalem-r-k-beach": ("PP18", "RK Beach – Pothinamallayyapalem"),
    "gh04-r-k-beach-vudacol-ph2": ("GH04", "RK Beach – VUDA Colony Phase 2"),
    "kv03-pendurthi-r-k-beach": ("28A", "RK Beach – Pendurthi"),
    "ng02-town-koth-raod-vambay-colony": ("25D/V", "Town Kotha Road – Vambay Colony"),
    "bk03-amaravathi-colony-town-koth-raod": ("BK03", "Town Kotha Road – Amaravathi Colony"),
    "mk03-anandapuram-r-k-beach": ("MK03", "RK Beach – Anandapuram"),
    "jn02-r-k-beach-tungalam": ("1T", "RK Beach – Tungalam"),
    "f016-r-k-beach-sabbavaram": ("28P", "RK Beach – Sabbavaram"),
    "a091-collector-office-devarapalle": ("A091", "Collector Office – Devarapalle"),
    "f017-gulivindada-r-k-beach": ("28A/D", "RK Beach – Gulivindada"),
    "k092-devarapalle-r-k-beach": ("K092", "RK Beach – Devarapalle"),
    "a022-hill-no-2-r-k-beach": ("A022", "RK Beach – Hill No 2"),
    "a091-k-kotapadu-vsp-waltair-depot": ("A091", "Waltair Depot – K Kotapadu"),
    "jn08-gangavaram-colony-r-k-beach": ("JN08", "RK Beach – Gangavaram Colony"),
    "ng01-town-koth-raod-ysr-nagar": ("NG01", "Town Kotha Road – YSR Nagar"),
    "sk31-devarapalle-r-k-beach": ("SK31", "RK Beach – Devarapalle"),
    "a091-collector-office-k-kotapadu-vsp": ("A091", "Collector Office – K Kotapadu"),
    "a091-devarapalle-waltair-depot": ("A091", "Waltair Depot – Devarapalle"),
    "gh13-appikonda-part-r-k-beach": ("63C", "RK Beach – Appikonda"),
    "p031-vyachalam-waltair-depot": ("P031", "Waltair Depot – Vyachalam"),
    "jn15-old-gajuwaka-r-k-beach": ("99", "RK Beach – Old Gajuwaka"),
    "a022-maddilapalem-r-k-beach": ("A022", "RK Beach – Maddilapalem"),
    "gv99-kailasagiri-rtc-complex-vsp": ("10K", "RTC Complex – Kailasagiri"),
    "mk03-boravanipalem-collector-office": ("25M", "Collector Office – Boravanipalem"),
    "mk03-anandapuram-collector-office": ("MK03", "Collector Office – Anandapuram"),
    "mk04-r-k-beach-vambay-colony": ("MK04", "RK Beach – Vambay Colony"),
    "or92-r-k-beach-vangali": ("66V", "RK Beach – Vangali"),
    "p031-mvp-rythu-bajar-oldbusstand-vsp": ("P031", "Old Bus Stand – MVP Rythu Bazaar"),
    "p041-ramayogi-agraharam-waltair-depot": ("P041", "Waltair Depot – Ramayogi Agraharam"),
    "pp18-old-head-post-office-shambuvanipalem": ("PP18", "Old Head Post Office – Shambuvanipalem"),
    "sk31-r-k-beach-simhachalam-depot": ("SK31", "RK Beach – Simhachalam Depot"),
    "zh11-simhachalam-zp-by-coffice": ("28Z/H", "Zilla Parishad – Simhachalam"),
    "v027-gavaravaram-waltair-depot": ("V027", "Waltair Depot – Gavaravaram"),
}
# the routes that call at R.K. Beach but not at Jagadamba or Old Head Post Office
RK_BEACH_ROUTES = {
    "g035-r-k-beach-waltair-depot": ("G035", "RK Beach – Waltair Depot"),
}
PUBLIC = {**OHPO_ROUTES, **JAGADAMBA_ROUTES, **RK_BEACH_ROUTES}
KEEP = frozenset(PUBLIC)            # every other route is left out
CODES = list(dict.fromkeys(code for code, _ in PUBLIC.values()))   # the 14 in Google's order, then Jagadamba's and R.K. Beach's


def line_key(route_id, stop_ids):
    """How route_lines.json names one direction of a route: the route and its stops in order
    (stable across timetable versions, unlike GTFS shape ids)."""
    return f"{route_id}|{' '.join(stop_ids)}"


def _outbound(text):
    return "post office" in (text or "").lower().replace("postoffice", "post office").split("→")[0].split(" - ")[0]


def osm_lines(path=None):
    """{public route: [(relation id, tags, runs [[(lat, lon), ...]], outbound?)]} from osm_lines.json.
    outbound = the relation runs from Old Head Post Office (its from tag, else its name)."""
    path = Path(path or config.OSM_LINES_PATH)
    if not path.exists():
        return {}
    out = {}
    for rid, r in sorted(json.loads(path.read_text(encoding="utf-8"))["relations"].items()):
        runs = [shapes.decode(x) for x in r["runs"]]
        if runs:
            out.setdefault(r["route"], []).append((rid, r, runs, _outbound(r.get("from") or r.get("name"))))
    return out


def _osm_for(cands, outbound):
    """The relation mapped in this direction; else the other direction, reversed. Either may be
    incomplete in OSM: it is drawn as mapped."""
    same = [c for c in cands if c[3] == outbound]
    if same:
        return same[0], False
    return cands[0], True


def _traced_for(traced, route_id, ids):
    """The traced line of a direction: the one with the same stops, else (which stops are stored varies a
    little from build to build) the one sharing at least 80% of them in the same order."""
    if line_key(route_id, ids) in traced:
        return traced[line_key(route_id, ids)]
    best = (0.8, None)
    for key, v in traced.items():
        rid, _, other = key.partition("|")
        if rid == route_id:
            best = max(best, (SequenceMatcher(None, ids, other.split(), False).ratio(), v), key=lambda b: b[0])
    return best[1]


def apply_lines(conn, osm_path=None, traced_path=None):
    """Draw each route direction from OpenStreetMap where OSM has the route, else from the roads
    its buses were seen driving (first, where OSM's line does not fit them), else keep the timetable line. Records each line's source in
    meta 'line_sources'. Returns {source: number of lines}."""
    osm = osm_lines(osm_path)
    tp = Path(traced_path or config.ROUTE_LINES_PATH)
    traced = json.loads(tp.read_text(encoding="utf-8")) if tp.exists() else {}
    names = {r[0]: r[1] for r in conn.execute("SELECT stop_id, name FROM stops")}
    rows, sources, n = [], {}, {}
    for sid, rid, stop_ids in conn.execute("SELECT shape_id, route_id, stop_ids FROM route_shapes").fetchall():
        ids = (stop_ids or "").split()
        code = PUBLIC.get(rid, (None,))[0]
        runs = src = None
        mine = _traced_for(traced, rid, ids)
        if code in osm and ids and not (mine and mine.get("over_osm")):   # over_osm: OSM's line misses its buses
            (rel, r, oruns, _), rev = _osm_for(osm[code], OHPO.lower() in (names.get(ids[0]) or "").lower())
            if rev:
                oruns = [run[::-1] for run in oruns[::-1]]
            runs = oruns
            src = {"source": "osm", "relation": int(rel), "name": r.get("name"), "reversed": rev,
                   "pieces": len(oruns)}
        elif mine:
            runs = [shapes.decode(mine["line"])]
            src = {"source": "bus", "detail": mine.get("from")}
        if runs:
            runs = [c for run in runs for c in shapes.clip(run, config.VIZAG_BBOX)]
            rows.append((" ".join(shapes.encode(r) for r in runs), sid))
        sources[sid] = src or {"source": "timetable"}
        n[sources[sid]["source"]] = n.get(sources[sid]["source"], 0) + 1
    conn.executemany("UPDATE route_shapes SET line=? WHERE shape_id=?", rows)
    set_meta(conn, "line_sources", json.dumps(sources))
    return n


def restrict(conn):
    """Remove every route not in KEEP from the timetable tables, and the roads only they use
    (the corridor's own roads stay). Returns the number of routes removed."""
    keep = list(KEEP)
    marks = ",".join("?" * len(keep))
    n = conn.execute(f"DELETE FROM routes WHERE route_id NOT IN ({marks})", keep).rowcount
    conn.execute(f"DELETE FROM trips WHERE route_id NOT IN ({marks})", keep)
    conn.execute(f"DELETE FROM route_shapes WHERE route_id NOT IN ({marks})", keep)
    conn.execute("DELETE FROM trip_shapes WHERE shape_id NOT IN (SELECT shape_id FROM route_shapes)")
    conn.execute(f"DELETE FROM route_segments WHERE route_id NOT IN ({marks})", keep)
    conn.execute("DELETE FROM segments WHERE in_corridor = 0 AND segment_id NOT IN "
                 "(SELECT segment_id FROM route_segments)")
    return n


def apply_routes(conn):
    """Give the mapped routes their public number and name in the routes table."""
    conn.executemany("UPDATE routes SET short_name=?, long_name=? WHERE route_id=?",
                     [(code, name, rid) for rid, (code, name) in PUBLIC.items()])


def apply_obs(conn):
    """Re-label collected fixes on the mapped routes (shards stored before the rename carry the
    internal code). One pass over the table. Returns the number of fixes changed."""
    case = " ".join("WHEN ? THEN ?" for _ in PUBLIC)
    args = [x for rid, (code, _) in PUBLIC.items() for x in (rid, code)]
    marks = ",".join("?" * len(PUBLIC))
    cur = conn.execute(f"UPDATE bus_obs SET route_code = CASE route_id {case} END "
                       f"WHERE route_id IN ({marks}) AND route_code IS NOT CASE route_id {case} END",
                       args + list(PUBLIC) + args)
    return cur.rowcount
