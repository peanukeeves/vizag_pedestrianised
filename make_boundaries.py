#!/usr/bin/env python3
"""Build web/boundaries.json: the GVMC limit, its wards and the Assembly constituencies over the city.

    python make_boundaries.py WARDS.geojson CONSTITUENCIES.geojsonl      (needs: pip install shapely)

WARDS           the 98 GVMC wards of 2021-2026: OpenCity, "Visakhapatnam Wards Map 2024" (public domain),
                https://data.opencity.in/dataset/visakhapatnam-wards-map-2024, one polygon per ward with a
                "number" property. The copy used is lightly simplified (about 5 m).
CONSTITUENCIES  LGD_Assembly_Constituencies.geojsonl (Local Government Directory outlines, CC0), from
                https://github.com/ramSeraph/indian_admin_boundaries/releases/tag/constituencies

The published constituency outlines are wrong inside the city: that file and DataMeet's both put MVP Colony,
Maddilapalem and Kancharapalem in Bhimili. So inside the GVMC limit each constituency is the wards of its own
GVMC zone (ZONES): the ten zones in use since 1 January 2026 were drawn so that each belongs to one
constituency. Outside the limit, Bhimili, Pendurthi and Anakapalle follow the published outline.
"""
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "web" / "boundaries.json"

# GVMC zone: (constituency number under the 2008 order, its wards). Wards as in GVMC's December 2025 press note.
ZONES = {
    "Bheemunipatnam": (139, [1, 2, 3, 4]),
    "Madhurawada": (139, [5, 6, 7, 8, 98]),
    "East": (140, [9, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 21, 22, 23, 28]),
    "South": (141, [27, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 41]),
    "North": (142, [14, 24, 25, 26, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 53, 54, 55]),
    "West": (143, [40, 52, 56, 57, 58, 59, 60, 61, 62, 63, 89, 90, 91, 92]),
    "Gajuwaka": (144, [64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 86, 87]),
    "Anakapalle": (149, [80, 81, 82, 83, 84]),
    "Pendurthi": (150, [88, 93, 94, 95, 96, 97]),
    "Aganampudi": (150, [77, 78, 79, 85]),
}
SEATS = {139: "Bhimili", 140: "Visakhapatnam East", 141: "Visakhapatnam South", 142: "Visakhapatnam North",
         143: "Visakhapatnam West", 144: "Gajuwaka", 149: "Anakapalle", 150: "Pendurthi"}
BEYOND = (139, 149, 150)          # the constituencies that reach outside the GVMC limit

KX, KY = 111320 * math.cos(math.radians(17.72)), 110710      # degrees to metres, near enough over one city


def main(wards_file, seats_file):
    from shapely import transform
    from shapely.geometry import MultiPolygon, Polygon, mapping, shape
    from shapely.ops import unary_union

    metres = lambda g: transform(g, lambda a: a * [KX, KY])
    degrees = lambda g: transform(g, lambda a: a / [KX, KY])
    parts = lambda g: list(getattr(g, "geoms", [g]))

    def tidy(g):
        """Close the hairline gaps that simplifying each ward on its own left between neighbours."""
        g = g.buffer(15, join_style="mitre").buffer(-15, join_style="mitre")
        ps = [Polygon(p.exterior, [r for r in p.interiors if Polygon(r).area > 20000]) for p in parts(g) if p.area > 20000]
        return (ps[0] if len(ps) == 1 else MultiPolygon(ps)).simplify(3)

    def feature(g, **props):
        geo = mapping(degrees(g))
        fix = lambda c: [fix(x) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], 5), round(c[1], 5)]
        at = degrees(max(parts(g), key=lambda p: p.area).representative_point())
        return {"type": "Feature", "properties": {**props, "km2": round(g.area / 1e6, 2), "at": [round(at.y, 5), round(at.x, 5)]},
                "geometry": {"type": geo["type"], "coordinates": fix(geo["coordinates"])}}

    wards = {f["properties"]["number"]: metres(shape(f["geometry"])) for f in json.loads(Path(wards_file).read_text())["features"]}
    assert sorted(wards) == sorted(n for _, ns in ZONES.values() for n in ns) == list(range(1, 99))
    zone_of = {n: (z, seat) for z, (seat, ns) in ZONES.items() for n in ns}
    city = tidy(unary_union(list(wards.values())))

    outlines = {}
    with open(seats_file) as fh:
        for line in fh:
            if '"ANDHRA PRADESH"' in line:
                f = json.loads(line)
                if f["properties"]["ac_no"] in BEYOND:
                    outlines[f["properties"]["ac_no"]] = metres(shape(f["geometry"]))
    seats = []
    for no, name in SEATS.items():
        g = unary_union([wards[n] for n in sorted(wards) if zone_of[n][1] == no])
        if no in BEYOND:
            rest = outlines[no].difference(city).buffer(-60).buffer(60).simplify(10)      # drops slivers along the limit
            g = unary_union([g, *(p for p in parts(rest) if p.area > 1e6)])
        seats.append(feature(tidy(g), no=no, name=name, wards=sorted(n for n in wards if zone_of[n][1] == no)))

    fc = lambda fs: {"type": "FeatureCollection", "features": fs}
    doc = {"limit": fc([feature(city, name="GVMC limit")]),
           "wards": fc([feature(wards[n], no=n, zone=zone_of[n][0], seat=zone_of[n][1]) for n in sorted(wards)]),
           "seats": fc(seats)}
    OUT.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    print(f"{OUT}: {OUT.stat().st_size // 1024} KB; GVMC {city.area / 1e6:.0f} km2")
    for s in seats:
        print(f"  {s['properties']['name']}: {s['properties']['km2']} km2, {s['geometry']['type']}, {len(s['properties']['wards'])} wards")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
