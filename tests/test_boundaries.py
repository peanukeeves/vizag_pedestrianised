"""The boundary layers (web/boundaries.json). Run with:  python -m pytest tests"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
D = json.loads((HERE / "web" / "boundaries.json").read_text())


def inside(feature, lat, lon):
    g = feature["geometry"]
    hit = False
    for poly in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]:
        for ring in poly:
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                    hit = not hit
    return hit


def at(kind, lat, lon):
    return [f["properties"] for f in D[kind]["features"] if inside(f, lat, lon)]


def test_all_120_wards_once_and_no_overlap():
    assert [f["properties"]["no"] for f in D["wards"]["features"]] == list(range(1, 121))
    for f in D["wards"]["features"]:
        lat, lon = f["properties"]["at"]
        assert [w["no"] for w in at("wards", lat, lon)] == [f["properties"]["no"]]


# From GVMC's map itself: these landmarks are drawn inside these wards.
@pytest.mark.parametrize("place, lat, lon, ward", [
    ("Jagadamba stop", 17.71086, 83.30208, 31), ("MVP Colony", 17.7420, 83.3360, 22),
    ("Simhachalam temple", 17.7665, 83.2505, 120), ("Gajuwaka", 17.6866, 83.2115, 83),
])
def test_landmarks_fall_in_their_ward(place, lat, lon, ward):
    assert [w["no"] for w in at("wards", lat, lon)] == [ward], place


def test_labels_sit_inside_their_areas():
    for kind in ("limit", "wards", "seats"):
        for f in D[kind]["features"]:
            assert inside(f, *f["properties"]["at"]), (kind, f["properties"])


# Places whose constituency is common knowledge. The published outlines get several of these wrong.
@pytest.mark.parametrize("place, lat, lon, seat", [
    ("Jagadamba", 17.71086, 83.30208, "Visakhapatnam South"),
    ("Old Head Post Office", 17.6955, 83.2930, "Visakhapatnam South"),
    ("MVP Colony", 17.7420, 83.3360, "Visakhapatnam East"),
    ("Maddilapalem", 17.7365, 83.3215, "Visakhapatnam East"),
    ("Akkayyapalem", 17.7350, 83.2980, "Visakhapatnam North"),
    ("Kancharapalem", 17.7340, 83.2780, "Visakhapatnam North"),
    ("Malkapuram", 17.6880, 83.2430, "Visakhapatnam West"),
    ("Gopalapatnam", 17.7470, 83.2180, "Visakhapatnam West"),
    ("Gajuwaka", 17.6866, 83.2115, "Gajuwaka"),
    ("Simhachalam", 17.7665, 83.2505, "Bhimili"),
    ("Pendurthi", 17.8296, 83.2010, "Pendurthi"),
    ("Anakapalle", 17.6890, 83.0030, "Anakapalle"),
])
def test_known_places(place, lat, lon, seat):
    assert [s["name"] for s in at("seats", lat, lon)] == [seat], place
    assert len(at("wards", lat, lon)) == 1 and at("limit", lat, lon), place


def test_the_site_ships_the_file(tmp_path):
    subprocess.run([sys.executable, str(HERE / "make_site.py"), str(tmp_path / "s"), "--repo", "a/b"], check=True, capture_output=True)
    assert json.loads((tmp_path / "s" / "boundaries.json").read_text()) == D
