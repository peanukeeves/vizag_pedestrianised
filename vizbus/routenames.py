"""Public route numbers and names for the routes that serve Old Head Post Office.

The timetable (India_GTFS apsrtc.zip) and the live feed only carry APSRTC's internal duty
codes (A011, A232, CH03 ...). Riders, APSRTC's boards and Google Maps use the public route
numbers (52D, 60C, 48A ...). Google Maps' "Old Head Post Office" bus stop lists twelve:
5, 5S, 5V, 6D, 25E, 25P, 48A, 52D, 52V/G, 60, 60C and 60H.

Each internal route was matched to its public number on 11 Dec 2026 by departure time:
Google's departures from Old Head Post Office (its departure board, and transit directions
asked for an exact departure time) leave at the same minutes, to the same destinations, as
the timetable's trips; e.g. 60C to Arilova Colony at 16:10, 16:20, 16:30 ... is A232.
Names follow Google's destinations, which are APSRTC's own stop names.

Not renamed: CH01 (Waltair Depot) and GC21 (Venkojipalem / RTC Complex), which Google lists
at this stop only as "APSRTC", with no route number; and every route that does not serve
Old Head Post Office.

Their lines on the map come from route_lines.json (fit_route_lines.py): the roads their own
buses were seen driving, map-matched to OpenStreetMap, checked against Google's lines.
"""
import json
from pathlib import Path

from . import config, shapes

OHPO = "Old Head Post Office"

# timetable route_id -> (public route number, name as Google Maps and APSRTC give it)
PUBLIC = {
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
}


def line_key(route_id, stop_ids):
    """How route_lines.json names one direction of a route: the route and its stops in order
    (stable across timetable versions, unlike GTFS shape ids)."""
    return f"{route_id}|{' '.join(stop_ids)}"


def apply_lines(conn, path=None):
    """Draw each route direction in route_lines.json (fit_route_lines.py: the roads its buses were
    seen driving) in place of the line built from the timetable. Returns the number of lines replaced."""
    path = Path(path or config.ROUTE_LINES_PATH)
    if not path.exists():
        return 0
    fitted = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for sid, rid, stop_ids in conn.execute("SELECT shape_id, route_id, stop_ids FROM route_shapes").fetchall():
        f = fitted.get(line_key(rid, (stop_ids or "").split()))
        if f:
            runs = shapes.clip(shapes.decode(f["line"]), config.VIZAG_BBOX)
            rows.append((" ".join(shapes.encode(r) for r in runs), sid))
    conn.executemany("UPDATE route_shapes SET line=? WHERE shape_id=?", rows)
    return len(rows)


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
