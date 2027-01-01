"""Seconds lost beside the Jagadamba lane (lane_delay.py): the roads, the counting, and a known answer."""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import lane_delay as ld  # noqa: E402
from vizbus import db  # noqa: E402


def test_the_road_passes_the_lane_and_runs_south():
    road = ld.Road(ld.SOUTH)
    zero, off = road.place(*ld.LANE_MOUTH)
    assert off < 3
    junction, stop = road.place(17.71283, 83.30308), road.place(17.71086, 83.30208)   # Jagadamba Junction, the bus stop
    assert junction[0] < zero - 80
    assert stop[1] < ld.OFF_ROAD_M and 60 < stop[0] - zero < 140                      # on the road, past the lane


def test_a_steady_bus_is_counted_exactly():
    # 10 m/s, read every 10 s: five seconds in every 50 m
    moves = [(x, x + 100, 10) for x in range(-500, 500, 100)]
    spent, through = ld.time_and_buses(moves, -400, 400)
    assert through == pytest.approx([1] * 16)
    assert sum(spent) == pytest.approx(80)


def test_a_standing_bus_adds_time_but_no_bus():
    moves = [(-200, 10, 60), (10, 12, 120), (12, 300, 60)]
    spent, through = ld.time_and_buses(moves, 0, 50)
    assert through[0] == pytest.approx(1)
    assert spent[0] == pytest.approx(30 + 60 + 60 + 30)


def test_it_finds_a_known_delay():
    rng, gaps = random.Random(2), [90, 120, 130, 150, 180]
    for slow, stop_s in ((1, 20), (2.2, 35)):
        moves, true = ld.simulate(2500, slow, stop_s, rng, gaps)
        assert sum(ld.seconds(moves, *ld.LANE)) == pytest.approx(true, rel=.15)


def _write(conn, rows):
    conn.executemany("INSERT INTO bus_obs(vehicle_id, fix_ts, route_code, lat, lon, prev_lat, prev_lon, prev_ts, at_terminus, seen_ts) "
                     "VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()


def test_which_readings_count(tmp_path):
    a, b, c = (17.71283, 83.30308), (17.71174, 83.30240), (17.70971, 83.30132)        # junction, lane, 250 m south
    evening = ld.WIDENED + 18 * 3600                                                  # 6 PM on 24 December, IST
    day, gone = evening - 7 * 86400, evening + 4 * 86400                              # and on the 17th and the 28th
    conn = db.connect(tmp_path / "l.sqlite")

    def trip(name, t0, route="60C", terminus=0, pts=(a, b, c)):
        return [(name, t0 + 60 * (i + 1), route, *q, *p, t0 + 60 * i, terminus, t0) for i, (p, q) in enumerate(zip(pts, pts[1:]))]

    _write(conn, trip("south", day) + trip("north", day, pts=(c, b, a)) + trip("blackout", gone)
           + trip("terminus", day, terminus=1) + trip("new route", evening, route="A091"))
    rows = ld.steps(conn, "southbound")
    assert {(r[0], r[1]) for r in rows} == {("2026-12-17", 18)} and len(rows) == 2    # only the first bus
    assert len(ld.steps(conn, "southbound", all_routes=True)) == 4                    # and the route added on 24 December
    assert rows[0][2] < 0 and abs(rows[0][3]) < 3 and rows[1][3] > 200
