"""Telling a parked bus from one stuck in traffic.

A parked bus keeps reporting 0 km/h, which the stress index would read as a jam. A reading is
left out of every stress figure as parked when either

1. it is inside a known layover place (config.LAYOVER_PLACES), however short the stop: bus yards
   that buses do not drive through, which the 150 m terminus rule misses; or
2. it touches a long stay: the bus stayed within PARKED_RADIUS_M (60 m) of where the stay began for
   at least PARKED_AFTER_S (10 minutes). A bus in even a very bad jam creeps further than that
   (60 m in 10 minutes is 0.4 km/h).

"Touches" matters because a speed is distance / time since the previous fix. The reading on
arrival and the first one after leaving both include some of the time spent standing, so they
are left out with the stay itself. Once a stay reaches 10 minutes all of it is left out, back to
its start. A silence of more than PARKED_MAX_GAP_S (15 minutes) ends a stay: where the bus was
in between is not known.

Nothing is deleted or stored: this is worked out from the stored fixes each time, so changing a
threshold in config.py changes every figure, past days included. web/app.js applies the same
rule to the live feed (the block marked "parked buses"); tests/test_parking.py runs both on the
same tracks and checks that they agree.
"""
from collections import namedtuple

from . import config
from .geo import haversine_m

# track: the fixes of one bus trip in time order; i..j: the fixes of the stay; end: where the
# readings it affects stop (j, or j + 1 when the bus was next heard from within the gap limit)
Stay = namedtuple("Stay", "track i j end")


def seconds(stay):
    return stay.track[stay.j]["fix_ts"] - stay.track[stay.i]["fix_ts"]


def is_parked(stay, after_s=None):
    return seconds(stay) >= (config.PARKED_AFTER_S if after_s is None else after_s)


def stays_of(track, radius_m=None, max_gap_s=None):
    """Split one bus trip's fixes (dicts/rows with fix_ts, lat, lon, in time order) into stays: a fix joins
    the current stay while it is within radius_m of the stay's first fix, else it begins a new one.
    A moving bus gives a run of one-fix stays."""
    radius = config.PARKED_RADIUS_M if radius_m is None else radius_m
    gap = config.PARKED_MAX_GAP_S if max_gap_s is None else max_gap_s
    out, i, n = [], 0, len(track)
    while i < n:
        a, j = track[i], i
        while (j + 1 < n and track[j + 1]["fix_ts"] - track[j]["fix_ts"] <= gap
               and haversine_m(a["lat"], a["lon"], track[j + 1]["lat"], track[j + 1]["lon"]) <= radius):
            j += 1
        heard = j + 1 < n and track[j + 1]["fix_ts"] - track[j]["fix_ts"] <= gap
        out.append(Stay(track, i, j, j + 1 if heard else j))
        i = j + 1
    return out


def at_layover(lat, lon):
    return any(haversine_m(lat, lon, p[1], p[2]) <= p[3] for p in config.LAYOVER_PLACES)


def tracks(conn):
    """The stored fixes of each bus trip, in time order."""
    out = {}
    for r in conn.execute("SELECT vehicle_id, fix_ts, lat, lon, route_code, speed_kmph, in_corridor, "
                          "COALESCE(at_terminus, 0) AS at_terminus FROM bus_obs ORDER BY vehicle_id, fix_ts"):
        out.setdefault(r["vehicle_id"], []).append(r)
    return out


def _mark(all_tracks):
    parked, open_stays, newest = set(), [], max((t[-1]["fix_ts"] for t in all_tracks.values()), default=0)
    for vid, track in all_tracks.items():
        parked.update((vid, r["fix_ts"]) for r in track if at_layover(r["lat"], r["lon"]))
        stays = stays_of(track)
        for s in stays:
            if is_parked(s):
                parked.update((vid, r["fix_ts"]) for r in track[s.i:s.end + 1])
        last = stays[-1]
        if last.j > last.i and track[last.j]["fix_ts"] >= newest - config.PARKED_MAX_GAP_S:
            a = track[last.i]
            open_stays.append({"route": a["route_code"], "lat": round(a["lat"], 5), "lon": round(a["lon"], 5),
                               "since": a["fix_ts"], "last": track[last.j]["fix_ts"]})
    return parked, open_stays


_memo = {}   # one entry: the figures on one page all rest on the same stored fixes


def data_key(conn):
    """Changes whenever the stored fixes or the rule's settings do. Its first part is the database file
    ('' in memory: do not cache on it)."""
    c = conn.execute("SELECT COUNT(*), MAX(fix_ts), MAX(seen_ts) FROM bus_obs").fetchone()
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    return (path, *c, config.PARKED_RADIUS_M, config.PARKED_AFTER_S, config.PARKED_MAX_GAP_S,
            tuple(config.LAYOVER_PLACES))


def _result(conn):
    key = data_key(conn)
    hit = _memo.get("last")
    if hit is None or hit[0] != key or not key[0]:
        hit = _memo["last"] = (key, _mark(tracks(conn)))
    return hit[1]


def parked_keys(conn):
    """{(vehicle_id, fix_ts)} of every stored reading that counts as parked."""
    return _result(conn)[0]


def for_page(conn):
    """The rule's settings, and the stays still going on at the newest stored fix (route, place and time,
    no bus): a page just opened has seen each bus once, and learns from these how long it has stood."""
    return {"radius_m": config.PARKED_RADIUS_M, "after_s": config.PARKED_AFTER_S,
            "max_gap_s": config.PARKED_MAX_GAP_S, "layovers": [list(p) for p in config.LAYOVER_PLACES],
            "open_stays": _result(conn)[1]}
