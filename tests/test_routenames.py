"""The routes covered, their lines (vizbus/routenames.py) and pruning (vizbus/prune.py)."""
import csv
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import config, db, prune, routenames, shapes  # noqa: E402
from vizbus.export import _write_gz_csv  # noqa: E402

RID = "a232-arilova-colony-old-head-post-office"       # public 60C, mapped in OSM
CH01 = "ch01-old-head-post-office-waltair-depot"        # public Apsrtc, not in OSM
CODES = {"5", "5S", "5V", "6D", "25E", "25P", "48A", "52D", "52V/G", "60", "60C", "60H", "APSRTC", "Apsrtc"}
GROUPS = (routenames.OHPO_ROUTES, routenames.JAGADAMBA_ROUTES, routenames.RK_BEACH_ROUTES)
PTS = [(17.6955, 83.2930), (17.7000, 83.2990), (17.7100, 83.3050)]


def _db(tmp_path):
    c = db.connect(tmp_path / "t.sqlite")
    c.executemany("INSERT INTO routes(route_id, short_name, long_name) VALUES(?,?,?)", [
        (RID, "A232", "Arilova Colony – Old Head Post Office"),
        (CH01, "CH01", "Old Head Post Office – Waltair Depot"),
        ("zz9-elsewhere", "ZZ9", "Somewhere – Elsewhere")])
    c.executemany("INSERT INTO stops(stop_id, name, lat, lon) VALUES(?,?,?,?)", [
        ("1", "Old Head Post Office", 17.6955, 83.2930), ("2", "Middle", 17.70, 83.299), ("3", "Arilova", 17.71, 83.305),
        ("9", "Detour", 17.705, 83.30)])
    c.executemany("INSERT INTO route_shapes VALUES(?,?,?,?,?,?)", [
        ("s1", RID, "old", "1 2 3", 10, 1),       # outbound: starts at Old Head Post Office
        ("s2", RID, "old", "3 2 1", 10, 1),       # inbound
        ("c1", CH01, "old", "1 2 3", 5, 1),       # bus-traced line
        ("c2", CH01, "old", "1 9 3", 1, 1),       # neither: timetable line kept
        ("z1", "zz9-elsewhere", "old", "1 2", 3, 0),
    ])
    c.executemany("INSERT INTO bus_obs(vehicle_id, fix_ts, route_id, route_code) VALUES(?,?,?,?)", [
        ("v1", 1, RID, "A232"), ("v2", 2, RID, "60C"), ("v3", 3, CH01, "CH01")])
    return c


def _osm(tmp_path, **extra):
    """An osm_lines.json with one inbound 60C relation."""
    rel = {"route": "60C", "osm_ref": "60C", "name": "60C Arilova → Old Post Office", "from": "Arilova",
           "to": "Old Post Office", "runs": [shapes.encode(PTS[::-1])], **extra}
    f = tmp_path / "osm.json"
    f.write_text(json.dumps({"source": "test", "relations": {"111": rel}}))
    return f


def test_the_routes_covered():
    assert {c for c, _ in routenames.OHPO_ROUTES.values()} == CODES and set(routenames.CODES[:14]) == CODES
    assert len(routenames.PUBLIC) == sum(map(len, GROUPS))   # no route twice
    assert len(routenames.JAGADAMBA_ROUTES) == 40 and len(routenames.CODES) == 44
    assert not CODES & {c for g in GROUPS[1:] for c, _ in g.values()}   # a new route never joins an old one's figures
    assert routenames.KEEP == frozenset(routenames.PUBLIC)
    assert routenames.PUBLIC[CH01][0] == "Apsrtc"


def test_public_numbers(tmp_path):
    c = _db(tmp_path)
    routenames.apply_routes(c)
    assert c.execute("SELECT short_name, long_name FROM routes WHERE route_id=?", (RID,)).fetchone()[:] == \
        ("60C", "Old Head Post Office – Arilova Colony")
    assert c.execute("SELECT short_name FROM routes WHERE route_id=?", (CH01,)).fetchone()[0] == "Apsrtc"
    assert routenames.apply_obs(c) == 2
    assert routenames.apply_obs(c) == 0
    assert [r[0] for r in c.execute("SELECT route_code FROM bus_obs ORDER BY vehicle_id")] == ["60C", "60C", "Apsrtc"]


def test_lines_osm_first_then_bus_then_timetable(tmp_path):
    c = _db(tmp_path)
    traced = tmp_path / "traced.json"
    traced.write_text(json.dumps({
        routenames.line_key(CH01, ["1", "2", "3"]): {"line": shapes.encode(PTS)},
        routenames.line_key(RID, ["1", "2", "3"]): {"line": "should-not-win"}}))
    assert routenames.apply_lines(c, _osm(tmp_path), traced) == {"osm": 2, "bus": 1, "timetable": 2}
    lines = dict(c.execute("SELECT shape_id, line FROM route_shapes").fetchall())
    assert shapes.decode(lines["s2"]) == PTS[::-1]          # the inbound relation, as mapped
    assert shapes.decode(lines["s1"]) == PTS                # outbound: the inbound relation reversed
    assert shapes.decode(lines["c1"]) == PTS                # no OSM relation: bus-traced
    assert lines["c2"] == lines["z1"] == "old"
    src = json.loads(c.execute("SELECT value FROM meta WHERE key='line_sources'").fetchone()[0])
    assert src["s2"] == {"source": "osm", "relation": 111, "name": "60C Arilova → Old Post Office", "reversed": False, "pieces": 1}
    assert src["s1"]["reversed"] is True
    assert src["c1"]["source"] == "bus" and src["c2"] == {"source": "timetable"}


def test_lines_without_files_keep_timetable(tmp_path):
    c = _db(tmp_path)
    assert routenames.apply_lines(c, tmp_path / "none.json", tmp_path / "none2.json") == {"timetable": 5}
    assert {r[0] for r in c.execute("SELECT line FROM route_shapes")} == {"old"}


def test_restrict_drops_other_routes(tmp_path):
    c = _db(tmp_path)
    c.execute("INSERT INTO trips(trip_id, route_id) VALUES('t1', 'zz9-elsewhere'), ('t2', ?)", (RID,))
    assert routenames.restrict(c) == 1
    assert {r[0] for r in c.execute("SELECT route_id FROM routes")} == {RID, CH01}
    assert {r[0] for r in c.execute("SELECT trip_id FROM trips")} == {"t2"}
    assert "z1" not in {r[0] for r in c.execute("SELECT shape_id FROM route_shapes")}


def test_shipped_osm_lines():
    doc = json.loads(config.OSM_LINES_PATH.read_text(encoding="utf-8"))
    assert "OpenStreetMap" in doc["source"]
    got = {r["route"] for r in doc["relations"].values()}
    assert {"25P", "48A", "52D", "60C", "60H", "APSRTC"} <= got <= CODES
    for r in doc["relations"].values():
        for run in r["runs"]:
            pts = shapes.decode(run)
            assert len(pts) >= 2 and all(17.6 < la < 17.95 and 83.1 < lo < 83.45 for la, lo in pts)


def test_shipped_traced_lines_are_for_routes_covered():
    fitted = json.loads(config.ROUTE_LINES_PATH.read_text(encoding="utf-8"))
    assert fitted
    for key, v in fitted.items():
        assert key.split("|")[0] in routenames.KEEP
        pts = shapes.decode(v["line"])
        assert len(pts) > 20
        assert all(17.6 < la < 17.9 and 83.1 < lo < 83.45 for la, lo in pts)


# ---------- pruning ----------
NOW = 1_800_000_000
OLD = NOW - 13 * 3600


def _obs(c):
    c.executemany("INSERT INTO bus_obs(vehicle_id, fix_ts, reg, trip_id, route_id, route_code, speed_kmph) "
                  "VALUES(?,?,?,?,?,?,?)", [
                      ("d1_t1", OLD, "AP1", "t1", RID, "60C", 12.0),          # stale bus
                      ("d1_t1", OLD + 60, "AP1", "t1", RID, "60C", 8.0),
                      ("d1_t2", NOW - 600, "AP2", "t2", RID, "60C", 20.0),    # reported 10 min ago
                      ("d1_t3", NOW - 60, "AP3", "t3", "zz9-elsewhere", "ZZ9", 30.0)])  # other route


def test_prune_db(tmp_path):
    c = db.connect(tmp_path / "p.sqlite")
    _obs(c)
    out = prune.prune_db(c, now=NOW)
    assert out["other_routes"] == 1 and out["buses_forgotten"] == 1 and out["readings_anonymised"] == 2
    rows = {r[0]: r[1:] for r in c.execute("SELECT vehicle_id || '@' || fix_ts, reg, trip_id, route_code, speed_kmph FROM bus_obs")}
    anon = prune.anon_id("d1_t1")
    assert rows[f"{anon}@{OLD}"] == (None, None, "60C", 12.0)   # registration and trip gone, route reading kept
    assert rows[f"d1_t2@{NOW - 600}"] == ("AP2", "t2", "60C", 20.0)
    assert len(rows) == 3
    assert prune.prune_db(c, now=NOW) == {"other_routes": 0, "buses_forgotten": 0, "readings_anonymised": 0}


HEADER = ["vehicle_id", "fix_ts", "reg", "trip_id", "route_id", "route_code", "speed_kmph"]


def _read(p):
    with gzip.open(p, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))[1:]


def test_prune_shards(tmp_path):
    raw = tmp_path / "raw" / "2027-01-15"
    _write_gz_csv(raw / "100000_bus_obs.csv.gz", HEADER, [
        ["d1_t1", OLD, "AP1", "t1", RID, "60C", 12],
        ["d1_t3", OLD, "AP3", "t3", "zz9-elsewhere", "ZZ9", 30]])
    # AP4 was last seen on another route recently: that must not keep its old 60C readings named.
    _write_gz_csv(raw / "110000_bus_obs.csv.gz", HEADER, [
        ["d1_t2", NOW - 600, "AP2", "t2", RID, "60C", 20],
        ["d2_t4", OLD, "AP4", "t4", RID, "60C", 9],
        ["d2_t5", NOW - 60, "AP4", "t5", "zz9-elsewhere", "ZZ9", 25]])
    _write_gz_csv(raw / "120000_bus_obs.csv.gz", HEADER, [["d1_t9", NOW - 30, "AP9", "t9", "zz9-elsewhere", "ZZ9", 5]])
    _write_gz_csv(raw / "100000_segment_obs.csv.gz", ["segment_id", "source_ts"], [["keep", 1], ["drop", 1]])
    out = prune.prune_shards(tmp_path, {"keep"}, now=NOW, log=lambda m: None)
    assert out["other_routes"] == 3 and out["readings_anonymised"] == 2 and out["other_roads"] == 1
    assert out["files_deleted"] == 1 and not (raw / "120000_bus_obs.csv.gz").exists()
    assert _read(raw / "100000_bus_obs.csv.gz") == [[prune.anon_id("d1_t1"), str(OLD), "", "", RID, "60C", "12"]]
    assert [r[0] for r in _read(raw / "110000_bus_obs.csv.gz")] == ["d1_t2", prune.anon_id("d2_t4")]
    assert _read(raw / "100000_segment_obs.csv.gz") == [["keep", "1"]]
    again = prune.prune_shards(tmp_path, {"keep"}, now=NOW, log=lambda m: None)
    assert again["files_rewritten"] == again["files_deleted"] == again["readings_anonymised"] == 0


def test_prune_shards_keeps_roads_when_the_road_list_is_empty(tmp_path):
    raw = tmp_path / "raw" / "2027-01-15"
    _write_gz_csv(raw / "100000_segment_obs.csv.gz", ["segment_id", "source_ts"], [["a", 1]])
    assert prune.prune_shards(tmp_path, set(), now=NOW, log=lambda m: None)["other_roads"] == 0
    assert _read(raw / "100000_segment_obs.csv.gz") == [["a", "1"]]


def test_a_trace_that_fits_its_buses_better_beats_osm(tmp_path):
    c = _db(tmp_path)
    trace = [(17.6955, 83.2930), (17.7100, 83.3050)]
    t = tmp_path / "traced.json"
    # one stop fewer than stored: still this direction
    key = routenames.line_key(RID, ["1", "2", "2b", "2c", "2d", "3"])
    c.execute("UPDATE route_shapes SET stop_ids='1 2 2b 2c 3' WHERE shape_id='s1'")
    t.write_text(json.dumps({key: {"line": shapes.encode(trace), "over_osm": True}}))
    routenames.apply_lines(c, _osm(tmp_path), t)
    lines = dict(c.execute("SELECT shape_id, line FROM route_shapes WHERE route_id=?", (RID,)).fetchall())
    assert shapes.decode(lines["s1"]) == trace
    assert shapes.decode(lines["s2"]) == PTS[::-1]          # the other direction keeps OSM's
