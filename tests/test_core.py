"""Run with:  python -m pytest tests   (or  python tests/test_core.py)"""
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import config, db, feeds, stress  # noqa: E402
from vizbus.geo import Corridor, grid_cell, cell_bounds, haversine_m, point_in_polygon  # noqa: E402

PM = [83.29948, 17.7076]     # Poorna Market
OPO = [83.29302, 17.69553]   # Old Head Post Office

CORRIDOR = {
    "type": "FeatureCollection",
    "axis": {"from": PM, "from_name": "Poorna Market", "to": OPO, "to_name": "Old Post Office"},
    "features": [{"type": "Feature", "properties": {"buffer_m": 45},
                  "geometry": {"type": "LineString", "coordinates": [PM, [83.29476, 17.69786], OPO]}}],
}


def test_haversine():
    d = haversine_m(PM[1], PM[0], OPO[1], OPO[0])
    assert 1400 < d < 1600


def test_corridor_inside_and_direction():
    c = Corridor(CORRIDOR)
    # on the line, moving south: towards Old Post Office
    assert c.classify(17.6979, 83.2948, 17.7010, 83.2962) == (True, "Old Post Office")
    # moving north
    assert c.classify(17.7010, 83.2962, 17.6979, 83.2948) == (True, "Poorna Market")
    # barely moved: direction unknown
    assert c.classify(17.6979, 83.2948, 17.69792, 83.29481) == (True, None)
    # 300 m east of the road: outside
    assert c.classify(17.6979, 83.2978, 17.7010, 83.2992)[0] is False
    # far away
    assert c.classify(17.73, 83.31)[0] is False


def test_polygon_corridor():
    sq = [[83.29, 17.69], [83.30, 17.69], [83.30, 17.70], [83.29, 17.70], [83.29, 17.69]]
    assert point_in_polygon(17.695, 83.295, [sq])
    assert not point_in_polygon(17.705, 83.295, [sq])
    c = Corridor({"features": [{"type": "Feature", "properties": {},
                                "geometry": {"type": "Polygon", "coordinates": [sq]}}]})
    assert c.contains(17.695, 83.295)


def test_grid_cell_roundtrip():
    cell = grid_cell(17.7076, 83.29948, 0.0006)
    s, w, n, e = cell_bounds(cell, 0.0006)
    assert s <= 17.7076 < n and w <= 83.29948 < e


def test_split_vehicle_id():
    assert feeds.split_vehicle_id("10122026_A011_4_WALTAIR") == ("A011_4_WALTAIR", "A011")
    assert feeds.split_vehicle_id("10122026_SSME_1_TUNI") == ("SSME_1_TUNI", "SSME")


def test_stress_index_bounds_and_weights():
    s, parts = stress.stress_index(8.5, 0.5, 15.0, 17.0)
    # slowdown 0.5, crawl 0.5, late 0.5 -> 50
    assert s == 50.0 and parts == {"slowdown": 0.5, "crawl": 0.5, "late": 0.5}
    # no delay known: weights rescale over the other two
    s, _ = stress.stress_index(17.0, 0.0, None, 17.0)
    assert s == 0.0
    s, _ = stress.stress_index(0.0, 1.0, None, 17.0)
    assert s == 100.0
    # faster than free flow and early: clamped at 0
    s, _ = stress.stress_index(30.0, 0.0, -5.0, 17.0)
    assert s == 0.0


def _db_with_rows():
    conn = sqlite3.connect(":memory:")
    conn.executescript(db.SCHEMA)
    conn.row_factory = sqlite3.Row
    base = int(time.mktime((2026, 12, 7, 9, 0, 0, 0, 0, -1)))  # any date
    rows = []
    # route A: slow; route B: quick
    for i in range(10):
        for code, spd, delay in (("A011", 3.0, 1200), ("B011", 16.0, 0)):
            rows.append((f"10122026_{code}_1_X", base + i * 60, f"REG{code}", f"{code}_1_X", None, code,
                         "CITY ORDINARY", "X", 17.70, 83.296, 0, spd, None, None, None, delay, None,
                         1, "Old Post Office", 0, "1_1", base, "test"))
    conn.executemany("INSERT INTO bus_obs VALUES(" + ",".join("?" * 23) + ")", rows)
    return conn


def test_group_by_hour_ranks_slow_route_first():
    conn = _db_with_rows()
    out = stress.group_by_hour(conn, {"group": "route"})
    assert [r["key"] for r in out["rows"]] == ["A011", "B011"]
    a, b = out["rows"][0]["total"], out["rows"][1]["total"]
    assert a["stress"] > b["stress"]
    assert a["crawl"] == 100.0 and b["crawl"] == 0.0
    assert a["delay"] == 20.0


def test_day_by_hour_and_grid():
    conn = _db_with_rows()
    dh = stress.day_by_hour(conn, {})
    assert len(dh["rows"]) == 1 and dh["rows"][0]["total"]["fixes"] == 20
    g = stress.grid(conn, {})
    assert g["cells"][0]["fixes"] == 20


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
