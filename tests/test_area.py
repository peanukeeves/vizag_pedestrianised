"""The study areas around a stop (config.AREAS, used by vizbus/stress.py)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import config, db, stress  # noqa: E402

LAT, LON = config.AREAS["jagadamba"]["at"]
M = 1 / 111195                   # a metre, in degrees of latitude
JAG = {"area": "jagadamba"}


@pytest.fixture
def conn(tmp_path):
    """One reading per bus: metres north of the stop before and now, and whether it is in the corridor."""
    c = db.connect(tmp_path / "a.sqlite")
    for i, (was, now, corridor) in enumerate([(700, 400, 0), (100, 400, 0), (-450, 100, 0), (400, 390, 0),
                                              (900, 600, 0), (None, 50, 0), (9000, 9300, 1)]):
        c.execute("INSERT INTO bus_obs(vehicle_id, fix_ts, route_code, lat, lon, prev_lat, prev_lon, speed_kmph, "
                  "in_corridor, at_terminus, cell, seen_ts) VALUES(?,?,'99',?,?,?,?,12,?,0,'1_1',0)",
                  (f"v{i}", 1_797_000_000 + i, LAT + now * M, LON, None if was is None else LAT + was * M,
                   None if was is None else LON, corridor))
    c.commit()
    return c


def test_only_readings_within_500_m(conn):
    assert {r["vehicle_id"] for r in stress.corridor_rows(conn, JAG)} == {"v0", "v1", "v2", "v3", "v5"}
    assert {r["vehicle_id"] for r in stress.corridor_rows(conn)} == {"v6"}      # the corridor is unchanged


def test_direction(conn):
    ways = {r["vehicle_id"]: r["corridor_dir"] for r in stress.corridor_rows(conn, JAG)}
    # v2 passed the stop on the way and is now leaving it; v3 moved 10 m, too little to say; v5 has no earlier fix
    assert ways == {"v0": "Towards Jagadamba", "v1": "Away from Jagadamba", "v2": "Away from Jagadamba", "v3": None, "v5": None}
    only = stress.corridor_rows(conn, {**JAG, "direction": "Towards Jagadamba"})
    assert [r["vehicle_id"] for r in only] == ["v0"]


def test_temple_road_area_takes_in_the_junction_and_not_jagadamba(tmp_path):
    c = db.connect(tmp_path / "b.sqlite")
    places = {"stop": (17.7113, 83.3177), "junction": (17.71397, 83.32245), "past it": (17.7160, 83.3265), "jagadamba": (LAT, LON)}
    for i, (name, (la, lo)) in enumerate(places.items()):
        c.execute("INSERT INTO bus_obs(vehicle_id, fix_ts, route_code, lat, lon, prev_lat, prev_lon, speed_kmph, in_corridor, "
                  "at_terminus, cell, seen_ts) VALUES(?,?,'10K',?,?,?,?,12,0,0,'1_1',0)", (name, 1_797_000_000 + i, la, lo, la - 0.001, lo - 0.002))
    rows = {r["vehicle_id"]: r["corridor_dir"] for r in stress.corridor_rows(c, {"area": "rkbeach"})}
    assert set(rows) == {"stop", "junction"} and rows["junction"] == "Away from R.K. Beach"
