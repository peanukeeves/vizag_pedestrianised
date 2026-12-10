"""Fetching and parsing the public feeds."""
import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config


class FetchError(Exception):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


def fetch(url, params=None, timeout=45, retries=2):
    """GET a URL with gzip; returns (status, raw_bytes_received, body_bytes)."""
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={
            "User-Agent": config.USER_AGENT,
            "Accept-Encoding": "gzip",
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                body = gzip.decompress(raw) if r.headers.get("Content-Encoding") == "gzip" else raw
                return r.status, len(raw), body
        except urllib.error.HTTPError as e:
            last = FetchError(f"HTTP {e.code} for {url}", e.code)
            if e.code in (400, 403, 404):
                break
            if e.code == 429:
                time.sleep(30)
        except Exception as e:  # network errors, timeouts
            last = FetchError(f"{type(e).__name__}: {e}")
        time.sleep(2 * (attempt + 1))
    raise last


def fetch_json(url, params=None, timeout=45):
    status, nbytes, body = fetch(url, params, timeout)
    return status, nbytes, json.loads(body)


# --- live/vehicles.json --------------------------------------------------------

def parse_live_vehicles(doc):
    """APSRTC map file: {"t", "poll", "cols": [...], "buses": [[...], ...]}.

    Columns seen: id, veh, lat, lon, brg, spd, t, type, depot, oprs, plat, plon, pt.
    id is <ddmmyyyy>_<trip_id>; spd is km/h from the previous fix (plat, plon, pt).
    """
    cols = doc.get("cols") or []
    out = []
    for row in doc.get("buses") or []:
        b = dict(zip(cols, row))
        try:
            b["lat"], b["lon"] = float(b["lat"]), float(b["lon"])
            b["t"] = int(b["t"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append(b)
    return int(doc.get("t") or 0), out


def split_vehicle_id(vid):
    """'10122026_A011_4_WALTAIR' -> ('A011_4_WALTAIR', 'A011')."""
    parts = vid.split("_", 1)
    trip_id = parts[1] if len(parts) == 2 and parts[0].isdigit() else vid
    return trip_id, trip_id.split("_", 1)[0]


# --- GTFS-Realtime -------------------------------------------------------------

def _rt():
    try:
        from google.transit import gtfs_realtime_pb2
    except ImportError as e:  # pragma: no cover
        raise ImportError("Install the GTFS-Realtime bindings: pip install gtfs-realtime-bindings") from e
    return gtfs_realtime_pb2


def parse_vehicle_positions(body):
    rt = _rt()
    m = rt.FeedMessage()
    m.ParseFromString(body)
    out = {}
    for e in m.entity:
        if not e.HasField("vehicle"):
            continue
        v = e.vehicle
        vid = v.vehicle.id or e.id
        out[vid] = {
            "id": vid,
            "veh": v.vehicle.label or v.vehicle.license_plate,
            "lat": v.position.latitude,
            "lon": v.position.longitude,
            "brg": v.position.bearing if v.position.HasField("bearing") else None,
            # GTFS-RT speed is m/s
            "spd": round(v.position.speed * 3.6, 1) if v.position.HasField("speed") else None,
            "t": int(v.timestamp),
            "trip_id": v.trip.trip_id if v.HasField("trip") else None,
            "route_id": v.trip.route_id if v.HasField("trip") else None,
            "stop_id": v.stop_id or None,
        }
    return int(m.header.timestamp), out


def parse_trip_updates(body):
    rt = _rt()
    m = rt.FeedMessage()
    m.ParseFromString(body)
    out = {}
    for e in m.entity:
        if not e.HasField("trip_update"):
            continue
        tu = e.trip_update
        vid = tu.vehicle.id or e.id
        delay, next_stop = None, None
        if tu.stop_time_update:
            s = tu.stop_time_update[0]
            next_stop = s.stop_id or None
            if s.HasField("arrival") and s.arrival.HasField("delay"):
                delay = int(s.arrival.delay)
            elif s.HasField("departure") and s.departure.HasField("delay"):
                delay = int(s.departure.delay)
        out[vid] = {"delay_s": delay, "next_stop_id": next_stop,
                    "trip_id": tu.trip.trip_id, "route_id": tu.trip.route_id,
                    "ts": int(tu.timestamp) if tu.HasField("timestamp") else int(m.header.timestamp)}
    return int(m.header.timestamp), out


# --- Traffic API -----------------------------------------------------------------

def bbox_param(bbox):
    return ",".join(f"{x:.5f}" for x in bbox)


def traffic_speeds(bbox, when="now", profile=False, hour=None, timeout=60):
    params = {"bbox": bbox_param(bbox), "when": when}
    if profile:
        params["profile"] = 1
    if hour is not None:
        params["hour"] = hour
    return fetch_json(config.TRAFFIC_SPEEDS_URL, params, timeout)


def traffic_city(timeout=30):
    return fetch_json(config.TRAFFIC_CITY_URL, None, timeout)
