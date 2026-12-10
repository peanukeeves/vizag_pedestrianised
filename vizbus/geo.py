"""Small geometry helpers. Coordinates follow GeoJSON: (lon, lat)."""
import json
import math
from pathlib import Path

EARTH_R = 6371008.8


def haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def angle_diff(a, b):
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def _xy(lat, lon, lat0):
    """Equirectangular metres around lat0: plenty for distances under a few km."""
    return (math.radians(lon) * EARTH_R * math.cos(math.radians(lat0)),
            math.radians(lat) * EARTH_R)


def point_line_distance(lat, lon, coords):
    """Distance in metres from a point to a LineString, plus the bearing of the
    piece of line nearest the point. coords is [[lon, lat], ...]."""
    px, py = _xy(lat, lon, lat)
    best, best_brg = float("inf"), None
    for (lon1, lat1), (lon2, lat2) in zip(coords, coords[1:]):
        ax, ay = _xy(lat1, lon1, lat)
        bx, by = _xy(lat2, lon2, lat)
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
        cx, cy = ax + t * dx, ay + t * dy
        d = math.hypot(px - cx, py - cy)
        if d < best:
            best = d
            best_brg = bearing_deg(lat1, lon1, lat2, lon2) if seg2 else None
    return best, best_brg


def point_in_polygon(lat, lon, rings):
    """Even-odd test; rings is a GeoJSON Polygon's coordinates (outer + holes)."""
    inside = False
    for ring in rings:
        n = len(ring)
        j = n - 1
        for i in range(n):
            xi, yi = ring[i]
            xj, yj = ring[j]
            if (yi > lat) != (yj > lat):
                x_cross = (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
                if lon < x_cross:
                    inside = not inside
            j = i
    return inside


def in_bbox(lat, lon, bbox):
    min_lon, min_lat, max_lon, max_lat = bbox
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def grid_cell(lat, lon, deg):
    return f"{math.floor(lat / deg)}_{math.floor(lon / deg)}"


def cell_bounds(cell, deg):
    i, j = (int(x) for x in cell.split("_"))
    return (i * deg, j * deg, (i + 1) * deg, (j + 1) * deg)  # south, west, north, east


class Corridor:
    """The highlighted study area, read from corridor.geojson.

    LineString features count a point as inside when it is within the
    feature's ``buffer_m`` (default from config) of the line. Polygon features
    count a point as inside when it falls in the polygon.

    Direction comes from the collection's ``axis`` ({"from": [lon, lat],
    "from_name", "to": [lon, lat], "to_name"}): a bus that moved closer to the
    "to" end since its previous fix is heading towards ``to_name``. Movement is
    used rather than the reported bearing, which is sometimes 0 for a moving bus,
    and rather than which road it is on, as buses use both roads both ways.
    """

    MIN_MOVE_M = 25.0  # less movement than this along the axis: direction unknown

    def __init__(self, geojson, default_buffer_m=45.0):
        self.name = geojson.get("name") or "Corridor"
        self.lines, self.polygons = [], []
        for f in geojson.get("features", []):
            g, p = f.get("geometry") or {}, f.get("properties") or {}
            buf = float(p.get("buffer_m", default_buffer_m))
            if g.get("type") == "LineString":
                self.lines.append((g["coordinates"], buf))
            elif g.get("type") == "MultiLineString":
                self.lines.extend((c, buf) for c in g["coordinates"])
            elif g.get("type") == "Polygon":
                self.polygons.append(g["coordinates"])
            elif g.get("type") == "MultiPolygon":
                self.polygons.extend(g["coordinates"])
        lons = [c[0] for coords, _ in self.lines for c in coords] + \
               [c[0] for rings in self.polygons for ring in rings for c in ring]
        lats = [c[1] for coords, _ in self.lines for c in coords] + \
               [c[1] for rings in self.polygons for ring in rings for c in ring]
        pad = 0.002
        self.bbox = (min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad) if lons else None
        self.axis = geojson.get("axis")

    @classmethod
    def load(cls, path, default_buffer_m=45.0):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")), default_buffer_m)

    def contains(self, lat, lon):
        if self.bbox is None or not in_bbox(lat, lon, self.bbox):
            return False
        if any(point_in_polygon(lat, lon, rings) for rings in self.polygons):
            return True
        return any(point_line_distance(lat, lon, coords)[0] <= buf for coords, buf in self.lines)

    def axis_position(self, lat, lon):
        """Metres along the axis from its 'from' end (projection)."""
        (lon1, lat1), (lon2, lat2) = self.axis["from"], self.axis["to"]
        ax, ay = _xy(lat1, lon1, lat1)
        bx, by = _xy(lat2, lon2, lat1)
        px, py = _xy(lat, lon, lat1)
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy) or 1.0
        return ((px - ax) * dx + (py - ay) * dy) / length

    def direction(self, lat, lon, prev_lat=None, prev_lon=None):
        if not self.axis or prev_lat is None or prev_lon is None:
            return None
        moved = self.axis_position(lat, lon) - self.axis_position(prev_lat, prev_lon)
        if abs(moved) < self.MIN_MOVE_M:
            return None
        return self.axis.get("to_name") if moved > 0 else self.axis.get("from_name")

    def classify(self, lat, lon, prev_lat=None, prev_lon=None):
        """Return (inside: bool, towards: str|None)."""
        if not self.contains(lat, lon):
            return False, None
        return True, self.direction(lat, lon, prev_lat, prev_lon)
