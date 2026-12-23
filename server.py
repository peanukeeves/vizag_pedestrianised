#!/usr/bin/env python3
"""Local dashboard: live map + heat maps over the collected database.

    python server.py            # then open http://127.0.0.1:8765
    python server.py --port 9000 --host 0.0.0.0   # reachable from your network

Reads the database read-only, so it can run while collector.py is writing.
The live layers are fetched by this server (the maps' live files do not allow
browser requests from other sites).
"""
import argparse
import csv
import hashlib
import io
import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from vizbus import config, db, feeds, sitedata, stress
from vizbus.geo import Corridor, in_bbox

WEB = config.ROOT / "web"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml"}

_cache, _lock = {}, threading.Lock()


def cached(key, ttl, fn):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _lock:
        _cache[key] = (time.time(), val)
    return val


def conn():
    if not config.DB_PATH.exists():
        raise FileNotFoundError("No database yet: run setup_static.py and collector.py first")
    return db.connect(config.DB_PATH, readonly=True)


def corridor():
    return cached("corridor", 30, lambda: Corridor.load(config.CORRIDOR_PATH, config.CORRIDOR_BUFFER_M))


def lookups():
    def load():
        c = conn()
        trips = {r[0]: r[1] for r in c.execute("SELECT trip_id, route_id FROM trips")}
        routes = {r[0]: (r[1], r[2]) for r in c.execute("SELECT route_id, short_name, long_name FROM routes")}
        return trips, routes, sitedata.trip_shapes(c)
    return cached("lookups", 600, load)


def live():
    """Every bus in Visakhapatnam now, from live/vehicles.json."""
    def load():
        _, _, doc = feeds.fetch_json(config.LIVE_VEHICLES_URL)
        feed_ts, buses = feeds.parse_live_vehicles(doc)
        trips, routes, shapes = lookups()
        cor = corridor()
        delays = {}
        try:
            c = conn()
            for r in c.execute("SELECT vehicle_id, delay_s FROM bus_obs WHERE fix_ts > ? AND delay_s IS NOT NULL",
                               (int(time.time()) - 900,)):
                delays[r[0]] = r[1]   # keyed by the feed's trip id; not sent to the page
        except (FileNotFoundError, sqlite3.Error):
            pass
        newest = {}
        for b in buses:
            if in_bbox(b["lat"], b["lon"], config.VIZAG_BBOX):
                k = b.get("veh") or b["id"]
                if k not in newest or b["t"] > newest[k]["t"]:
                    newest[k] = b
        out = []
        for b in newest.values():
            trip_id, duty = feeds.split_vehicle_id(b["id"])
            rid = trips.get(trip_id)
            if rid not in routes:          # not on an Old Head Post Office route
                continue
            code, name = routes[rid]
            has_prev = b.get("pt") and 20 <= b["t"] - int(b["pt"]) <= 900
            inside, towards = cor.classify(b["lat"], b["lon"], b.get("plat") if has_prev else None,
                                           b.get("plon") if has_prev else None)
            # No registration, depot or trip id: the page works by route. 'k' only tells this
            # bus's readings apart from the others' for the live stress (it changes every trip).
            out.append({"k": hashlib.sha1(b["id"].encode()).hexdigest()[:12], "route": code, "route_name": name,
                        "route_id": rid, "shape": shapes.get(trip_id), "lat": b["lat"], "lon": b["lon"],
                        "speed": b.get("spd") if has_prev else None, "fix": b["t"],
                        "delay_min": round(delays[b["id"]] / 60, 1) if b["id"] in delays else None,
                        "in_corridor": inside, "towards": towards})
        return {"feed_ts": feed_ts, "fetched": int(time.time()), "buses": out}
    return cached("live", 20, load)


def live_roads():
    def load():
        _, _, doc = feeds.traffic_speeds(config.VIZAG_BBOX, when="now")
        try:
            mine = {r[0] for r in conn().execute("SELECT segment_id FROM segments")}
        except (FileNotFoundError, sqlite3.Error):
            mine = set()
        feats = []
        for f in doc.get("features", []):
            p = f["properties"]
            if p.get("speed_kmph_now") is None or (mine and p["id"] not in mine):
                continue     # roads used by the Old Head Post Office routes only
            feats.append({"type": "Feature", "geometry": f["geometry"],
                          "properties": {k: p.get(k) for k in ("id", "from_stop", "to_stop", "speed_kmph_now",
                                                                "buses_last_hour", "speed_kmph_typical",
                                                                "free_flow_kmph", "congestion", "length_m")}})
        return {"type": "FeatureCollection", "freshness": doc.get("freshness"), "features": feats}
    return cached("roads", 60, load)


def corridor_doc():
    doc = json.loads(Path(config.CORRIDOR_PATH).read_text(encoding="utf-8"))
    doc["buffer_m"] = config.CORRIDOR_BUFFER_M
    return doc


def to_csv(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


METRIC_KEYS = ["stress", "speed", "crawl", "delay", "fixes", "buses"]


class Handler(BaseHTTPRequestHandler):
    server_version = "VizagBusHeatmap/1.0"

    def log_message(self, fmt, *args):  # quieter console
        pass

    def send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else (
            body.encode() if isinstance(body, str) else json.dumps(body, separators=(",", ":")).encode())
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        q = {k: v for k, v in q.items() if v not in ("", "all") or k == "group"}
        path = u.path
        try:
            if path in ("/", "/index.html"):
                return self.send(200, (WEB / "index.html").read_bytes(), TYPES[".html"])
            if path.startswith("/web/"):
                f = (WEB / path[5:]).resolve()
                if WEB.resolve() in f.parents and f.is_file():
                    return self.send(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"))
                return self.send(404, {"error": "not found"})
            if path == "/api/coverage":
                return self.send(200, stress.coverage(conn()))
            if path == "/api/corridor":
                return self.send(200, corridor_doc())
            if path == "/api/live":
                return self.send(200, live())
            if path == "/api/routes/geo":
                return self.send(200, cached("routes_geo", 3600, lambda: sitedata.routes_geo(conn())))
            if path == "/api/live/roads":
                return self.send(200, live_roads())
            if path == "/api/baseline":
                return self.send(200, stress.baseline(conn()))
            if path == "/api/heat/groups":
                return self.send(200, stress.group_by_hour(conn(), q))
            if path == "/api/heat/days":
                return self.send(200, stress.day_by_hour(conn(), q))
            if path == "/api/heat/grid":
                return self.send(200, stress.grid(conn(), q))
            if path == "/api/export/groups.csv":
                d = stress.group_by_hour(conn(), q)
                rows = [[r["key"], r["label"], h] + [s[k] for k in METRIC_KEYS] + ["" if s["enough"] else "yes"]
                        for r in d["rows"] for h, s in sorted(r["cells"].items())]
                return self.send(200, to_csv([d["group"], "label", "hour_ist"] + METRIC_KEYS + ["fewer_than_3_readings"], rows),
                                 "text/csv; charset=utf-8",
                                 {"Content-Disposition": "attachment; filename=corridor_by_hour.csv"})
            if path == "/api/export/days.csv":
                d = stress.day_by_hour(conn(), q)
                rows = [[r["key"], h] + [s[k] for k in METRIC_KEYS] + ["" if s["enough"] else "yes"]
                        for r in d["rows"] for h, s in sorted(r["cells"].items())]
                return self.send(200, to_csv(["date_ist", "hour_ist"] + METRIC_KEYS + ["fewer_than_3_readings"], rows),
                                 "text/csv; charset=utf-8",
                                 {"Content-Disposition": "attachment; filename=corridor_by_day.csv"})
            return self.send(404, {"error": "not found"})
        except FileNotFoundError as e:
            return self.send(503, {"error": str(e)})
        except feeds.FetchError as e:
            return self.send(502, {"error": f"live feed unavailable: {e}"})
        except Exception as e:  # keep the dashboard up; show the problem
            return self.send(500, {"error": f"{type(e).__name__}: {e}"})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=config.SERVER_HOST)
    ap.add_argument("--port", type=int, default=config.SERVER_PORT)
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"Dashboard on http://{a.host}:{a.port}  (Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
