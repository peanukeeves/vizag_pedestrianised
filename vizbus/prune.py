"""Keep the dataset to the Old Head Post Office routes, by route, not by bus.

Two rules, applied to a database (prune_db) and to the data branch's shard files (prune_shards):

1. Readings from buses on any other route (or on trips the timetable does not list) are
   deleted, and so are road speeds on roads none of the routes use.
2. A bus that has not reported for more than 12 hours is forgotten: its registration and
   trip id are erased from every reading it sent. The readings stay, as route data (route,
   time, place, speed, delay), so route stress history is not lost; each trip run keeps an
   anonymous token ('anon-' + hash) so readings of one trip still count as one bus trip.

The GitHub Actions collector runs this every hour (ci_collect.py); prune_data.py runs it by hand.
"""
import csv
import gzip
import hashlib
import time
from pathlib import Path

from . import routenames
from .export import SHARD_RE, _write_gz_csv

STALE_S = 12 * 3600
ANON = "anon-"


def anon_id(vehicle_id):
    if vehicle_id is None or str(vehicle_id).startswith(ANON):
        return vehicle_id
    return ANON + hashlib.sha1(str(vehicle_id).encode("utf-8")).hexdigest()[:16]


def prune_db(conn, now=None, stale_s=STALE_S):
    """Apply both rules to a database. Returns counts. Does not commit."""
    now = int(now or time.time())
    keep = sorted(routenames.KEEP)
    marks = ",".join("?" * len(keep))
    out = {"other_routes": conn.execute(
        f"DELETE FROM bus_obs WHERE route_id IS NULL OR route_id NOT IN ({marks})", keep).rowcount}
    if conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0]:
        out["other_roads"] = conn.execute(
            "DELETE FROM segment_obs WHERE segment_id NOT IN (SELECT segment_id FROM segments)").rowcount
    conn.create_function("anon_id", 1, anon_id, deterministic=True)
    stale = [r[0] for r in conn.execute(
        f"SELECT COALESCE(reg, vehicle_id) k FROM bus_obs WHERE vehicle_id NOT LIKE '{ANON}%' "
        "GROUP BY k HAVING MAX(fix_ts) < ?", (now - stale_s,))]
    n = 0
    for i in range(0, len(stale), 500):
        chunk = stale[i:i + 500]
        m = ",".join("?" * len(chunk))
        who = f"vehicle_id NOT LIKE '{ANON}%' AND COALESCE(reg, vehicle_id) IN ({m})"
        n += conn.execute(f"UPDATE OR IGNORE bus_obs SET vehicle_id = anon_id(vehicle_id), reg = NULL, "
                          f"trip_id = NULL WHERE {who}", chunk).rowcount
        conn.execute(f"DELETE FROM bus_obs WHERE {who}", chunk)   # already stored anonymously
    out["buses_forgotten"], out["readings_anonymised"] = len(stale), n
    return out


def _read(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        header = next(rd, None)
        return header, list(rd)


def prune_shards(shards_dir, keep_segments=None, now=None, stale_s=STALE_S, log=print):
    """Apply both rules to every shard under shards_dir/raw, rewriting (or deleting) only the
    files that change. keep_segments: the road segments to keep road speeds for (None or empty =
    keep all: an empty set means the road list failed to load, not that no road is wanted).
    Returns counts."""
    now = int(now or time.time())
    keep_segments = keep_segments or None
    root = Path(shards_dir) / "raw"
    files = sorted(p for p in root.rglob("*.csv.gz") if SHARD_RE.match(p.name)) if root.is_dir() else []
    bus = [p for p in files if p.name.endswith("_bus_obs.csv.gz")]
    seg = [p for p in files if p.name.endswith("_segment_obs.csv.gz")] if keep_segments is not None else []
    keep = routenames.KEEP

    # when each bus last reported on one of the kept routes, over every shard (other routes'
    # readings are deleted below, so they must not count, or a second run would find more)
    last = {}
    for p in bus:
        header, rows = _read(p)
        if not header:
            continue
        i_vid, i_reg, i_ts, i_rid = (header.index(c) for c in ("vehicle_id", "reg", "fix_ts", "route_id"))
        for r in rows:
            if r[i_vid].startswith(ANON) or r[i_rid] not in keep:
                continue
            k = r[i_reg] or r[i_vid]
            last[k] = max(last.get(k, 0), int(r[i_ts]))
    stale = {k for k, t in last.items() if t < now - stale_s}

    out = {"files_rewritten": 0, "files_deleted": 0, "other_routes": 0, "readings_anonymised": 0,
           "buses_forgotten": len(stale), "other_roads": 0}
    for p in bus:
        header, rows = _read(p)
        if not header:
            continue
        i_vid, i_reg, i_trip, i_rid = (header.index(c) for c in ("vehicle_id", "reg", "trip_id", "route_id"))
        new, changed = [], False
        for r in rows:
            if r[i_rid] not in keep:
                out["other_routes"] += 1
                changed = True
                continue
            if not r[i_vid].startswith(ANON) and (r[i_reg] or r[i_vid]) in stale:
                r = list(r)
                r[i_vid], r[i_reg], r[i_trip] = anon_id(r[i_vid]), "", ""
                out["readings_anonymised"] += 1
                changed = True
            new.append(r)
        out["files_rewritten" if new else "files_deleted"] += changed
        if changed:
            _write_gz_csv(p, header, new) if new else p.unlink()
    for p in seg:
        header, rows = _read(p)
        if not header:
            continue
        i_seg = header.index("segment_id")
        new = [r for r in rows if r[i_seg] in keep_segments]
        if len(new) != len(rows):
            out["other_roads"] += len(rows) - len(new)
            out["files_rewritten" if new else "files_deleted"] += 1
            _write_gz_csv(p, header, new) if new else p.unlink()
    log(f"pruned shards: {out}")
    return out
