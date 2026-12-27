"""Data for the GitHub Pages dashboard.

The Pages site has no server. Its live layers (buses, road speeds, delays) are read
by the browser straight from the reclaim.city feeds, which allow it. Everything
built from the collected data is written here as JSON files: the answers the local
server's /api/ calls give with the default filters, a lookup the browser needs to
label live buses with their route (route codes and each trip's route line) and the
route lines with their stops. Nothing in them names an individual bus.

The collector (ci_collect.py) rebuilds these files at every export and force-pushes
them to the `site-data` branch, one commit with no history, so the files stay small
in git. The page reads them from raw.githubusercontent.com.
"""
import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path

from . import config, routenames, stress
from .geo import Corridor

GROUPS = ("route", "direction")
GRID_PAD_DEG = 0.012                # heat grid: the corridor and about 1.3 km around it


def corridor_doc():
    doc = json.loads(Path(config.CORRIDOR_PATH).read_text(encoding="utf-8"))
    doc["buffer_m"] = config.CORRIDOR_BUFFER_M
    return doc


def lookup(conn):
    """route_id -> [code, name] for the routes covered (a live bus on any other route is left out)."""
    routes = {r[0]: [r[1], r[2]] for r in conn.execute("SELECT route_id, short_name, long_name FROM routes")}
    segments = [r[0] for r in conn.execute("SELECT segment_id FROM segments")]
    return {"routes": routes, "segments": segments, "trip_shapes": trip_shapes(conn), "vizag_bbox": config.VIZAG_BBOX,
            "terminus_radius_m": config.TERMINUS_RADIUS_M}


def trip_shapes(conn):
    """GTFS trip_id -> shape_id, so a live bus can be matched to its route line."""
    try:
        return {r[0]: r[1] for r in conn.execute("SELECT trip_id, shape_id FROM trip_shapes")}
    except sqlite3.OperationalError:     # database built before route lines existed
        return {}


def routes_geo(conn):
    """Every route line in Visakhapatnam with its stops in order.

    shapes: {shape_id: {route_id, line: [encoded polyline, ...], stops: [stop_id, ...],
    trips_per_day, corridor, source}}; stops: {stop_id: [name, lat, lon]};
    routes: {route_id: [code, name]}; codes: the route numbers covered, in order.
    source says where a line comes from (OpenStreetMap relation, bus GPS or timetable)."""
    try:
        rows = conn.execute("SELECT shape_id, route_id, line, stop_ids, trips_per_day, corridor "
                            "FROM route_shapes").fetchall()
    except sqlite3.OperationalError:
        rows = []
    try:
        sources = json.loads(conn.execute("SELECT value FROM meta WHERE key='line_sources'").fetchone()[0])
    except (TypeError, sqlite3.OperationalError, ValueError):
        sources = {}
    shapes, used = {}, set()
    for sid, rid, line, stop_ids, tpd, corr in rows:
        ids = (stop_ids or "").split()
        used.update(ids)
        shapes[sid] = {"route_id": rid, "line": (line or "").split(), "stops": ids,
                       "trips_per_day": tpd, "corridor": corr, "source": sources.get(sid)}
    stops = {}
    for sid, name, lat, lon in conn.execute("SELECT stop_id, name, lat, lon FROM stops"):
        if sid in used:
            stops[sid] = [name, round(lat, 5), round(lon, 5)]
    routes = {r[0]: [r[1], r[2]] for r in conn.execute("SELECT route_id, short_name, long_name FROM routes")}
    return {"shapes": shapes, "stops": stops, "routes": routes, "codes": routenames.CODES}


def build(conn, out_dir):
    """Write every file into out_dir. Returns {file name: bytes}."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "coverage": stress.coverage(conn),
        "corridor": corridor_doc(),
        "baseline": stress.baseline(conn),
        "lookup": lookup(conn),
        "routes_geo": routes_geo(conn),
    }
    groups, days = {}, {"all": stress.day_by_hour(conn, {})}
    for g in GROUPS:
        groups[g] = stress.group_by_hour(conn, {"group": g})
        for r in groups[g]["rows"]:
            if r["key"] is not None:
                days[f"{g}:{r['key']}"] = stress.day_by_hour(conn, {g: str(r["key"])})
    for name in config.AREAS:       # the same tables for the areas around a stop
        area = {"area": name}
        days[f"{name}|all"] = stress.day_by_hour(conn, area)
        for g in GROUPS:
            d = groups[f"{name}|{g}"] = stress.group_by_hour(conn, {**area, "group": g})
            for r in d["rows"]:
                if r["key"] is not None:
                    days[f"{name}|{g}:{r['key']}"] = stress.day_by_hour(conn, {**area, g: str(r["key"])})
    files["groups"], files["days"] = groups, days
    cor = Corridor.load(config.CORRIDOR_PATH, config.CORRIDOR_BUFFER_M)
    if cor.bbox:
        b = (cor.bbox[0] - GRID_PAD_DEG, cor.bbox[1] - GRID_PAD_DEG, cor.bbox[2] + GRID_PAD_DEG, cor.bbox[3] + GRID_PAD_DEG)
        files["grid"] = stress.grid(conn, {"bbox": ",".join(f"{x:.5f}" for x in b)})
    files["meta"] = {"built": int(time.time())}
    sizes = {}
    for name, doc in files.items():
        p = out / f"{name}.json"
        p.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        sizes[p.name] = p.stat().st_size
    return sizes


def push_branch(repo, files_dir, branch, message):
    """Commit files_dir as the whole content of `branch` (a single commit with no
    parent) and force-push it, using repo's remote and credentials. The working
    tree and current branch of repo are not touched."""
    repo, files_dir = Path(repo).resolve(), Path(files_dir).resolve()
    index = files_dir.parent / f".{files_dir.name}.index"
    env = {**os.environ, "GIT_INDEX_FILE": str(index), "GIT_DIR": str(repo / ".git"), "GIT_WORK_TREE": str(files_dir)}
    index.unlink(missing_ok=True)

    def run(*args):
        return subprocess.run(["git", *args], cwd=files_dir, env=env, capture_output=True, text=True)

    r = run("add", "-A", ".")
    if r.returncode:
        return False, r.stderr.strip()
    tree = run("write-tree")
    if tree.returncode:
        return False, tree.stderr.strip()
    commit = run("commit-tree", tree.stdout.strip(), "-m", message)
    if commit.returncode:
        return False, commit.stderr.strip()
    r = run("push", "-q", "--force", "origin", f"{commit.stdout.strip()}:refs/heads/{branch}")
    index.unlink(missing_ok=True)
    return r.returncode == 0, r.stderr.strip()
