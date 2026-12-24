#!/usr/bin/env python3
"""Build web/boundaries.json: GVMC's 120 wards, the city limit and the Assembly constituencies.

    python make_boundaries.py WARDS120.pdf WARDS98.geojson CONSTITUENCIES.geojsonl
    (needs: pip install shapely pymupdf)

WARDS120        "Map showing the proposed wards in GVMC", 17 May 2026,
                https://www.gvmc.gov.in/wss/image_uploads/prop120wrds.pdf. A vector PDF from ArcMap: each ward
                is one closed red line, its number a piece of text. GVMC publishes no map data for these wards.
WARDS98         the previous 98 wards: OpenCity, "Visakhapatnam Wards Map 2024" (public domain),
                https://data.opencity.in/dataset/visakhapatnam-wards-map-2024, one polygon per ward with a
                "number" property. Used only to draw the constituencies. The copy used is simplified to about 5 m.
CONSTITUENCIES  LGD_Assembly_Constituencies.geojsonl (Local Government Directory outlines, CC0), from
                https://github.com/ramSeraph/indian_admin_boundaries/releases/tag/constituencies

The PDF carries no coordinates. PDF_LON and PDF_LAT were fitted by matching its 26,032 road lines to the bus
tracks in vizbus/route_lines.json: half of the track points inside the city lie within 10 m of a road, 90%
within 20 m. A separate fit, of the PDF's city limit to the 98 wards' outer edge, lands a median 7 m (at most
15 m) from it, and both come out unrotated, as a map drawn in plain longitude and latitude should.

The published constituency outlines are wrong inside the city: that file and DataMeet's both put MVP Colony,
Maddilapalem and Kancharapalem in Bhimili. So inside the GVMC limit each constituency is the old wards of its
own GVMC zone (ZONES): the ten zones of 1 January 2026 were drawn so that each belongs to one constituency.
Outside the limit, Bhimili, Pendurthi and Anakapalle follow the published outline.
"""
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "web" / "boundaries.json"

# PDF page point (x, y) to longitude and latitude: a*x + b*y + c.
PDF_LON = (0.00019037876668207365, 2.1806473975497348e-08, 82.97628624887138)
PDF_LAT = (-6.6592834693005734e-09, -0.00019034851768237303, 17.97202985420218)

# GVMC zone in January 2026: (constituency number under the 2008 order, its wards of the 98). Wards as in GVMC's December 2025 press note.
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


def read_pdf(path):
    """{ward number: polygon in degrees}"""
    import pymupdf
    from shapely import transform
    from shapely.geometry import Point, Polygon

    page = pymupdf.open(path)[0]
    polys = []
    for d in page.get_drawings():
        if d.get("color") and [round(v) for v in d["color"]] == [1, 0, 0] and round(d["width"], 2) == 1.92:     # not the legend's red box
            lines = [i for i in d["items"] if i[0] == "l"]
            pts = [lines[0][1], *(i[2] for i in lines)]
            polys.append(Polygon([(p.x, p.y) for p in pts]).buffer(0))
    words = [(int(w[4]), Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)) for w in page.get_text("words")
             if w[4].isdigit() and 1 <= int(w[4]) <= 120 and w[0] < 2480]         # the table sits right of 2480
    assert len(polys) == 120 and sorted(n for n, _ in words) == list(range(1, 121))
    # Each number sits inside its ward, but for a small one or two whose number is just outside: the nearest one left over.
    out, left = {}, dict(words)
    empty = []
    for g in sorted(polys, key=lambda g: g.area):
        inside = [n for n, at in left.items() if g.contains(at)]
        if inside:
            n = max(inside, key=lambda n: left[n].distance(g.exterior))
            out[n] = g
            del left[n]
        else:
            empty.append(g)
    for g in empty:
        n = min(left, key=lambda n: left[n].distance(g))
        assert left[n].distance(g) < 10, n
        out[n] = g
        del left[n]
    place = lambda a: [[PDF_LON[0] * x + PDF_LON[1] * y + PDF_LON[2], PDF_LAT[0] * x + PDF_LAT[1] * y + PDF_LAT[2]] for x, y in a]
    return {n: transform(g, place) for n, g in out.items()}


def main(pdf_file, wards_file, seats_file):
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
        return {"type": "Feature", "properties": {**props, "at": [round(at.y, 5), round(at.x, 5)]},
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
    now = {n: metres(g) for n, g in read_pdf(pdf_file).items()}
    limit = tidy(unary_union(list(now.values())))
    seats = []
    for no, name in SEATS.items():
        g = unary_union([wards[n] for n in sorted(wards) if zone_of[n][1] == no])
        if no in BEYOND:
            rest = outlines[no].difference(city).buffer(-60).buffer(60).simplify(10)      # drops slivers along the limit
            g = unary_union([g, *(p for p in parts(rest) if p.area > 1e6)])
        seats.append(feature(tidy(g), no=no, name=name))

    fc = lambda fs: {"type": "FeatureCollection", "features": fs}
    doc = {"limit": fc([feature(limit, name="GVMC limit")]),
           "wards": fc([feature(now[n].simplify(2), no=n) for n in sorted(now)]),
           "seats": fc(seats)}
    OUT.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    print(f"{OUT}: {OUT.stat().st_size // 1024} KB; {len(now)} wards, {limit.area / 1e6:.0f} km2")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
