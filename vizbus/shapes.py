"""Route lines for the map: each GTFS shape clipped to Visakhapatnam,
simplified and stored as encoded polylines, with the ordered stops of the
trips that follow it."""
import math

from .geo import in_bbox

SIMPLIFY_M = 6          # Douglas-Peucker tolerance, metres
CLIP_PAD_DEG = 0.01     # keep a little of the road outside the city box


def encode(points, precision=5):
    """[(lat, lon), ...] -> Google encoded polyline (what Leaflet plugins and
    most map tools read; about a fifth the size of JSON coordinates)."""
    f = 10 ** precision
    out, plat, plon = [], 0, 0
    for lat, lon in points:
        ilat, ilon = round(lat * f), round(lon * f)
        for d in (ilat - plat, ilon - plon):
            v = ~(d << 1) if d < 0 else d << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        plat, plon = ilat, ilon
    return "".join(out)


def decode(s, precision=5):
    f = 10 ** precision
    pts, i, lat, lon = [], 0, 0, 0
    while i < len(s):
        vals = []
        for _ in range(2):
            shift = res = 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                res |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            vals.append(~(res >> 1) if res & 1 else res >> 1)
        lat += vals[0]
        lon += vals[1]
        pts.append((lat / f, lon / f))
    return pts


def simplify(points, tol_m=SIMPLIFY_M):
    """Douglas-Peucker on a local flat projection (fine at city scale)."""
    if len(points) < 3:
        return list(points)
    lat0 = math.radians(points[0][0])
    kx, ky = 111320 * math.cos(lat0), 110540
    xy = [(lon * kx, lat * ky) for lat, lon in points]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = xy[a], xy[b]
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = xy[i]
            if seg2 == 0:
                d2 = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
                d2 = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2
            if d2 > best:
                best, idx = d2, i
        if idx >= 0 and best > tol_m * tol_m:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(points, keep) if k]


def clip(points, bbox, pad=CLIP_PAD_DEG):
    """Split a line into the runs that lie inside bbox (padded)."""
    box = (bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad)
    runs, cur = [], []
    for lat, lon in points:
        if in_bbox(lat, lon, box):
            cur.append((lat, lon))
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return [r for r in runs if len(r) > 1]


def read_shapes(zf_rows, wanted):
    """{shape_id: [(lat, lon), ...]} for the shape ids in `wanted`."""
    pts = {}
    for r in zf_rows:
        sid = r["shape_id"]
        if sid in wanted:
            pts.setdefault(sid, []).append(
                (int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"])))
    return {sid: [(la, lo) for _, la, lo in sorted(v)] for sid, v in pts.items()}


def build_rows(trips, trip_stops, shape_pts, stop_ids, corridor_pairs, bbox):
    """Rows for route_shapes and trip_shapes.

    trips: {trip_id: GTFS trips.txt row}; trip_stops: {trip_id: [stop_id, ...]};
    stop_ids: stops stored in the database; corridor_pairs: {(a, b)} stop pairs
    on the corridor. A trip with no shape gets a straight-line pattern through
    its stops, keyed '~<route_id>~<first>~<last>'."""
    groups = {}
    for tid, t in trips.items():
        sid = t.get("shape_id") or ""
        if sid not in shape_pts:
            ids = trip_stops[tid]
            sid = f"~{t['route_id']}~{ids[0]}~{ids[-1]}"
        g = groups.setdefault(sid, {"route_id": t["route_id"], "trips": [], "stops": []})
        g["trips"].append(tid)
        if len(trip_stops[tid]) > len(g["stops"]):
            g["stops"] = trip_stops[tid]
    shape_rows, trip_rows = [], []
    for sid, g in groups.items():
        stops = [s for s in g["stops"] if s in stop_ids]
        if sid in shape_pts:
            runs = [simplify(r) for r in clip(shape_pts[sid], bbox)]
        else:
            runs = []
        if not runs and len(stops) < 2:
            continue
        ids = g["stops"]
        corr = int(any((a, b) in corridor_pairs for a, b in zip(ids, ids[1:])))
        shape_rows.append((sid, g["route_id"], " ".join(encode(r) for r in runs),
                           " ".join(stops), len(g["trips"]), corr))
        trip_rows += [(tid, sid) for tid in g["trips"]]
    return shape_rows, trip_rows
