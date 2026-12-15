#!/usr/bin/env python3
"""Fetch the OpenStreetMap bus route relations of the Old Head Post Office routes.

Volunteers map Visakhapatnam's APSRTC routes in OpenStreetMap; the list and their progress
are on https://wiki.openstreetmap.org/wiki/Visakhapatnam_APSRTC_Bus_Routes . This script
downloads each relation below from the OSM API, joins its member roads into lines (a gap
in the mapping starts a new piece: incomplete relations are kept as they are) and writes
vizbus/osm_lines.json, which the map uses for those routes (vizbus/routenames.py).

    python fetch_osm_lines.py          # then rebuild: python setup_static.py, or build_db.py

Routes with no relation in OSM yet keep the line traced from their own buses.
Map data © OpenStreetMap contributors, ODbL.
"""
import json
import time
import urllib.request

from vizbus import config, routenames, shapes

API = "https://api.openstreetmap.org/api/0.6/relation/{}/full.json"
OUT = config.OSM_LINES_PATH

# OSM relation -> public route it draws. Found from the wiki page above, and from the OSM API's
# map of the bus stop (every bus relation through Old Head Post Office).
RELATIONS = {
    19176683: "25P",     # 25P: Ratnagiri HB Colony → Old Post Office
    19176682: "48A",     # 48A: Madhavadhara → Old Post Office
    21952955: "48A",     # 48A: Old Post Office → Madhavadhara
    19176746: "52D",     # 52D: Old Post Office → Ravindra Nagar
    19343768: "52D",     # 52D: Ravindra Nagar → Old Post Office
    19176684: "60C",     # 60C: Arilova Colony → Old Head Post Office
    19343886: "60C",     # 60C: Old Head Post Office → Arilova Colony
    19216317: "60H",     # tagged 6H: Simhachalam Hill Top → Old Post Office (Google and APSRTC: 60H)
    9362357: "APSRTC",   # tagged 14: Old Post Office - Venkojipalem (Google: APSRTC to Venkojipalem)
}


def chain(ways):
    """[[(lat, lon), ...] per member way, in relation order] -> runs of joined points."""
    runs, cur = [], []
    for i, w in enumerate(ways):
        if len(w) < 2:
            continue
        nxt = next((x for x in ways[i + 1:] if len(x) >= 2), None)
        if w[0] == w[-1] and cur and cur[-1] in w:          # a roundabout: go round to the exit
            k = w.index(cur[-1])
            ring = w[k:-1] + w[:k + 1]
            exits = [j for j, p in enumerate(ring) if nxt and p in (nxt[0], nxt[-1])]
            cur += ring[1:(exits[0] + 1) if exits else len(ring)]
            continue
        if cur and w[0] == cur[-1]:
            cur += w[1:]
        elif cur and w[-1] == cur[-1]:
            cur += w[::-1][1:]
        else:                                               # first way, or a gap in the mapping
            if len(cur) > 1:
                runs.append(cur)
            if nxt and w[0] in (nxt[0], nxt[-1]) and w[-1] not in (nxt[0], nxt[-1]):
                w = w[::-1]                                 # start so that the end meets the next way
            cur = list(w)
    if len(cur) > 1:
        runs.append(cur)
    return join(runs)


def join(runs):
    """Relations often list their roads out of order: join pieces whose ends meet."""
    runs = [list(r) for r in runs]
    merged = True
    while merged:
        merged = False
        for i in range(len(runs)):
            for j in range(len(runs)):
                if i == j:
                    continue
                a, b = runs[i], runs[j]
                if a[-1] == b[0]:
                    new = a + b[1:]
                elif a[-1] == b[-1]:
                    new = a + b[::-1][1:]
                elif a[0] == b[-1]:
                    new = b + a[1:]
                else:
                    continue
                runs[i] = new
                del runs[j]
                merged = True
                break
            if merged:
                break
    return runs


def fetch(rel_id):
    req = urllib.request.Request(API.format(rel_id), headers={"User-Agent": "vizag-bus-dashboard"})
    doc = json.load(urllib.request.urlopen(req, timeout=90))
    nodes = {e["id"]: (e["lat"], e["lon"]) for e in doc["elements"] if e["type"] == "node"}
    ways = {e["id"]: e["nodes"] for e in doc["elements"] if e["type"] == "way"}
    rel = next(e for e in doc["elements"] if e["type"] == "relation" and e["id"] == rel_id)
    members = [m for m in rel["members"] if m["type"] == "way" and m["role"] in ("", "forward", "backward")]
    pts = [[nodes[n] for n in ways[m["ref"]] if n in nodes] for m in members if m["ref"] in ways]
    return rel, chain(pts)


def main():
    out = {}
    for rid, code in RELATIONS.items():
        rel, runs = fetch(rid)
        t = rel.get("tags", {})
        km = sum(shapes.length_m(r) for r in runs) / 1000
        out[str(rid)] = {"route": code, "osm_ref": t.get("ref"), "name": t.get("name"),
                         "from": t.get("from"), "to": t.get("to"), "version": rel.get("version"),
                         "runs": [shapes.encode(shapes.simplify(r, 3)) for r in runs]}
        print(f"{rid} {code:6} {t.get('name')}: {len(runs)} piece(s), {km:.1f} km, OSM version {rel.get('version')}")
        time.sleep(1)    # a shared public server
    assert set(c for c in RELATIONS.values()) <= {c for c, _ in routenames.PUBLIC.values()}
    OUT.write_text(json.dumps({"source": "OpenStreetMap contributors, ODbL (api.openstreetmap.org)",
                               "fetched": time.strftime("%Y-%m-%d"), "relations": out},
                              indent=1, sort_keys=True), encoding="utf-8")
    print(f"Wrote {len(out)} relations to {OUT}")


if __name__ == "__main__":
    main()
