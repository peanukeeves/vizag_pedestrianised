"""Pages site data. Run with:  python -m pytest tests"""
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import db, sitedata  # noqa: E402
from test_shards import RID, T0, bus_row, put  # noqa: E402


def test_build_writes_every_file(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db.SCHEMA)
    conn.execute("INSERT INTO routes(route_id, short_name, long_name) VALUES(?, 'Apsrtc', 'Old Head Post Office – Waltair Depot')", (RID,))
    for i in range(6):
        put(conn, "bus_obs", bus_row(i, T0 + 60 * i))
    conn.execute("INSERT INTO stops VALUES('s1', 'Old Head Post Office', 17.6955, 83.293, 'gtfs')")
    conn.execute("INSERT INTO stops VALUES('s2', 'Jagadamba', 17.7109, 83.3021, 'gtfs')")
    conn.execute("INSERT INTO route_shapes VALUES('sh1', ?, '_p~iF~ps|U_ulLnnqC', 's1 s2', 80, 1)", (RID,))
    conn.execute("INSERT INTO trip_shapes VALUES('CH01_4_WALTAIR', 'sh1')")
    sizes = sitedata.build(conn, tmp_path)
    assert set(sizes) == {f"{n}.json" for n in ("coverage", "corridor", "baseline", "lookup", "routes_geo", "groups", "days", "grid", "meta")}
    look = json.loads((tmp_path / "lookup.json").read_text())
    assert look["routes"][RID] == ["Apsrtc", "Old Head Post Office – Waltair Depot"]
    assert "fleet" not in look                       # no bus registrations, depots or types on the site
    assert look["trip_shapes"] == {"CH01_4_WALTAIR": "sh1"}
    geo = json.loads((tmp_path / "routes_geo.json").read_text())
    assert geo["shapes"]["sh1"] == {"route_id": RID, "line": ["_p~iF~ps|U_ulLnnqC"], "stops": ["s1", "s2"],
                                    "trips_per_day": 80, "corridor": 1, "source": None}
    assert len(geo["codes"]) == 44
    assert geo["stops"] == {"s1": ["Old Head Post Office", 17.6955, 83.293], "s2": ["Jagadamba", 17.7109, 83.3021]}
    groups = json.loads((tmp_path / "groups.json").read_text())
    assert set(groups) == {a + g for a in ("", "jagadamba|", "rkbeach|") for g in sitedata.GROUPS} and groups["route"]["rows"][0]["key"] == "Apsrtc"
    days = json.loads((tmp_path / "days.json").read_text())
    assert {"all", "route:Apsrtc", "jagadamba|all", "rkbeach|all"} <= set(days)


def test_push_branch_replaces_the_whole_branch(tmp_path):
    run = lambda *a, cwd=tmp_path: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True)
    run("init", "-q", "--bare", "remote.git")
    run("init", "-q", "work")
    work = tmp_path / "work"
    for k, v in (("user.name", "t"), ("user.email", "t@example.com")):
        run("config", k, v, cwd=work)
    run("remote", "add", "origin", str(tmp_path / "remote.git"), cwd=work)
    files = tmp_path / "site"
    for content, name in (("one", "a.json"), ("two", "b.json")):
        files.mkdir(exist_ok=True)
        for f in files.iterdir():
            f.unlink()
        (files / name).write_text(content)
        ok, err = sitedata.push_branch(work, files, "site-data", "test")
        assert ok, err
    listing = run("ls-tree", "--name-only", "site-data", cwd=tmp_path / "remote.git").stdout.split()
    assert listing == ["b.json"]                      # the old file is gone: each push is the whole branch
    assert run("rev-list", "--count", "site-data", cwd=tmp_path / "remote.git").stdout.strip() == "1"   # no history


def test_page_draws_the_areas_the_tables_use():
    import re
    from vizbus import config
    web = Path(__file__).resolve().parent.parent / "web"
    js = re.search(r"const AREAS = \{(.*?)\n\};", (web / "app.js").read_text(encoding="utf-8"), re.S).group(1)
    got = {k: {"name": n, "at": (float(la), float(lo)), "radius_m": int(m)} for k, n, la, lo, m in
           re.findall(r"(\w+): \{ name: '([^']+)', at: \[([\d.]+), ([\d.]+)\], m: (\d+) \}", js)}
    assert got == config.AREAS
    options = re.search(r'id="f-area">(.*?)</select>', (web / "index.html").read_text(encoding="utf-8")).group(1)
    assert re.findall(r'value="(\w+)"', options) == ["corridor", *config.AREAS]


def test_page_shows_exactly_the_routes_covered():
    """web/app.js keeps its own list of the routes it may show (so stale published data cannot add others):
    it must match vizbus/routenames.py, and its colour sections must cover the numbers once each."""
    import re
    from vizbus import routenames
    js = (Path(__file__).resolve().parent.parent / "web" / "app.js").read_text(encoding="utf-8")
    ids = json.loads(re.search(r"const ROUTE_IDS = (\{.*?\});", js).group(1))
    assert ids == {rid: code for rid, (code, _) in routenames.PUBLIC.items()}
    sections = re.search(r"const SECTIONS = \[(.*?)\n\];", js, re.S).group(1)
    codes = re.findall(r"\['([^']+)', '#[0-9a-f]{6}'\]", sections)
    assert sorted(codes) == sorted(routenames.CODES)
