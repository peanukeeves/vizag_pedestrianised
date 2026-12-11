"""Public route numbers and bus-traced lines (vizbus/routenames.py)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import config, db, routenames, shapes  # noqa: E402

RID = "a232-arilova-colony-old-head-post-office"


def _db(tmp_path):
    c = db.connect(tmp_path / "t.sqlite")
    c.execute("INSERT INTO routes(route_id, short_name, long_name) VALUES(?,?,?)",
              (RID, "A232", "Arilova Colony – Old Head Post Office"))
    c.execute("INSERT INTO routes(route_id, short_name, long_name) VALUES('ch01-x','CH01','Old Head Post Office – Waltair Depot')")
    c.executemany("INSERT INTO route_shapes VALUES(?,?,?,?,?,?)", [
        ("s1", RID, "old", "1 2 3", 10, 1),
        ("s2", RID, "old", "3 2 1", 10, 1),
        ("s3", RID, "old", "1 9 3", 2, 1),       # a variant on other roads: no traced line
    ])
    c.executemany("INSERT INTO bus_obs(vehicle_id, fix_ts, route_id, route_code) VALUES(?,?,?,?)", [
        ("v1", 1, RID, "A232"), ("v2", 2, RID, "60C"), ("v3", 3, "ch01-x", "CH01")])
    return c


def test_public_numbers(tmp_path):
    c = _db(tmp_path)
    routenames.apply_routes(c)
    assert c.execute("SELECT short_name, long_name FROM routes WHERE route_id=?", (RID,)).fetchone()[:] == \
        ("60C", "Old Head Post Office – Arilova Colony")
    assert c.execute("SELECT short_name FROM routes WHERE route_id='ch01-x'").fetchone()[0] == "CH01"
    assert routenames.apply_obs(c) == 1
    assert routenames.apply_obs(c) == 0
    assert [r[0] for r in c.execute("SELECT route_code FROM bus_obs ORDER BY vehicle_id")] == ["60C", "60C", "CH01"]


def test_lines_replace_only_matching_stops(tmp_path):
    c = _db(tmp_path)
    pts = [(17.6955, 83.2930), (17.7000, 83.2990), (17.7100, 83.3050)]
    f = tmp_path / "lines.json"
    f.write_text(json.dumps({routenames.line_key(RID, ["1", "2", "3"]): {"line": shapes.encode(pts)}}))
    assert routenames.apply_lines(c, f) == 1
    lines = dict(c.execute("SELECT shape_id, line FROM route_shapes").fetchall())
    assert shapes.decode(lines["s1"]) == pts
    assert lines["s2"] == lines["s3"] == "old"
    assert routenames.apply_lines(c, tmp_path / "missing.json") == 0


def test_shipped_lines_are_for_named_routes():
    fitted = json.loads(config.ROUTE_LINES_PATH.read_text(encoding="utf-8"))
    assert fitted
    for key, v in fitted.items():
        assert key.split("|")[0] in routenames.PUBLIC
        pts = shapes.decode(v["line"])
        assert len(pts) > 20
        assert all(17.6 < la < 17.9 and 83.1 < lo < 83.45 for la, lo in pts)
