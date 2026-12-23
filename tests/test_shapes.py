"""Route lines. Run with:  python -m pytest tests"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import shapes  # noqa: E402

BBOX = (83.10, 17.60, 83.42, 17.86)


def test_polyline_round_trip():
    pts = [(17.69553, 83.29302), (17.70797, 83.29733), (17.71086, 83.30208), (17.0, 82.5)]
    assert shapes.encode([(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    assert shapes.decode(shapes.encode(pts)) == pts


def test_simplify_drops_points_on_a_straight_road_and_keeps_corners():
    straight = [(17.70 + i * 0.0001, 83.30) for i in range(50)]
    assert shapes.simplify(straight) == [straight[0], straight[-1]]
    corner = straight + [(17.7049, 83.30 + i * 0.0001) for i in range(1, 30)]
    out = shapes.simplify(corner)
    assert len(out) == 3 and out[1] == straight[-1]


def test_clip_keeps_the_runs_inside_the_city():
    line = [(17.70, 83.30), (17.71, 83.31), (16.0, 82.0), (17.72, 83.32), (17.73, 83.33), (15.0, 80.0)]
    assert shapes.clip(line, BBOX) == [[(17.70, 83.30), (17.71, 83.31)], [(17.72, 83.32), (17.73, 83.33)]]


def test_build_rows_groups_trips_by_shape():
    trips = {"T1": {"route_id": "r1", "shape_id": "s9"}, "T2": {"route_id": "r1", "shape_id": "s9"},
             "T3": {"route_id": "r1", "shape_id": ""}}
    trip_stops = {"T1": ["a", "b", "c"], "T2": ["a", "b", "c", "far"], "T3": ["c", "b", "a"]}
    pts = {"s9": [(17.70, 83.30), (17.71, 83.30), (17.72, 83.31)]}
    rows, trip_rows = shapes.build_rows(trips, trip_stops, pts, {"a", "b", "c"}, {("b", "c")}, BBOX)
    by = {r[0]: r for r in rows}
    assert by["s9"][1:] == ("r1", shapes.encode(pts["s9"]), "a b c", 2, 1)
    # No shape in the timetable: drawn stop to stop, keyed by route and end points.
    assert by["~r1~c~a"][1:] == ("r1", "", "c b a", 1, 0)
    assert dict(trip_rows) == {"T1": "s9", "T2": "s9", "T3": "~r1~c~a"}


def test_route_line_follows_road_segments_and_bridges_gaps():
    stop_xy = {"a": (17.70, 83.30), "b": (17.71, 83.30), "c": (17.72, 83.31)}      # "x" is outside the city
    geoms = {("a", "b"): [[83.30, 17.70], [83.301, 17.705], [83.30, 17.71]]}      # lon, lat: a bend the shape misses
    runs, found, total = shapes.road_line(["a", "b", "c", "x"], stop_xy, geoms)
    assert found == 1 and total == 3      # three pairs touch the city; one has road geometry
    assert runs == [[(17.70, 83.30), (17.705, 83.301), (17.71, 83.30), (17.72, 83.31)]]   # b->c bridged straight
    rows, _ = shapes.build_rows({"T": {"route_id": "r", "shape_id": "s"}}, {"T": ["a", "b", "c", "x"]},
                                {"s": [(17.70, 83.30), (17.72, 83.31)]}, {"a", "b", "c"}, set(), BBOX, stop_xy, geoms)
    assert len(shapes.decode(rows[0][2])) == 4          # the road bend is kept, not the sparse timetable shape


def test_road_line_fills_a_missing_road_from_the_timetable_shape():
    xy = {"a": (17.70, 83.30), "b": (17.71, 83.31), "c": (17.80, 83.31)}
    bend = [(17.70, 83.30), (17.70, 83.305), (17.705, 83.31), (17.71, 83.31)]
    runs, found, _ = shapes.road_line(["a", "b"], xy, {}, bend)
    assert runs == [bend] and found == 0
    # c is nowhere near the shape: straight line, as before
    assert shapes.road_line(["a", "b", "c"], xy, {}, bend)[0] == [bend + [xy["c"]]]


def test_roads_seen_before_are_remembered(tmp_path):
    from vizbus import static
    f = lambda i: {"properties": {"id": i}, "geometry": {"type": "LineString", "coordinates": [[83.3, 17.7], [83.31, 17.71]]}}
    p = tmp_path / "roads.json.gz"
    static._merge_roads({"features": [f("day1"), f("both")]}, p, lambda m: None)
    doc = static._merge_roads({"features": [f("both")]}, p, lambda m: None)      # a night list
    assert {x["properties"]["id"] for x in doc["features"]} == {"day1", "both"}
