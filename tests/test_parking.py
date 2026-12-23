"""The parked-bus rule (vizbus/parking.py), and that the browser's copy in web/app.js agrees with it."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import config, db, parking, stress  # noqa: E402

LAT, LON = 17.74, 83.32          # nowhere near a terminus or the bay
M = 1 / 111195                   # a metre, in degrees of latitude
T0 = 1_797_000_000


def track(*pts):
    """pts: (minutes, metres north of the start)"""
    return [{"fix_ts": T0 + int(m * 60), "lat": LAT + d * M, "lon": LON} for m, d in pts]


def parked_idx(t):
    out = set()
    for s in parking.stays_of(t):
        if parking.is_parked(s):
            out.update(range(s.i, s.end + 1))
    out |= {i for i, f in enumerate(t) if parking.at_layover(f["lat"], f["lon"])}
    return sorted(out)


BAY = config.LAYOVER_PLACES[0]
CASES = {
    # drives in, stands 12 minutes with GPS drift, drives off: the stay and the first reading after it go
    "parked": (track((0, 0), (3, 900), (6, 930), (9, 880), (12, 910), (15, 905), (18, 1700), (21, 2500)), [1, 2, 3, 4, 5, 6]),
    # a jam: 100 m every 3 minutes (2 km/h) for half an hour is traffic
    "jam": (track(*[(3 * i, 100 * i) for i in range(11)]), []),
    # a 9-minute stop is not long enough, one of exactly 10 is
    "nine minutes": (track((0, 0), (4, 5), (9, 5), (12, 900)), []),
    "ten minutes": (track((0, 0), (5, 5), (10, 5), (13, 900)), [0, 1, 2, 3]),
    # silent for 20 minutes in one place: nobody saw it stand there
    "silence": (track((0, 0), (20, 0), (22, 0)), []),
    # leaves after a silence: the late reading does not belong to the stay
    "left in silence": (track((0, 0), (12, 0), (30, 900)), [0, 1]),
    "bus bay": ([{"fix_ts": T0, "lat": BAY[1], "lon": BAY[2]}, {"fix_ts": T0 + 120, "lat": BAY[1] + 200 * M, "lon": BAY[2]}], [0]),
}


@pytest.mark.parametrize("name", CASES)
def test_rule(name):
    t, want = CASES[name]
    assert parked_idx(t) == want


def _db(tmp_path, tracks):
    c = db.connect(tmp_path / "p.sqlite")
    for vid, (code, speeds, t) in tracks.items():
        c.executemany("INSERT INTO bus_obs(vehicle_id, fix_ts, route_code, lat, lon, speed_kmph, in_corridor, at_terminus, cell, seen_ts) "
                      "VALUES(?,?,?,?,?,?,1,0,'1_1',?)",
                      [(vid, f["fix_ts"], code, f["lat"], f["lon"], v, f["fix_ts"]) for f, v in zip(t, speeds)])
    c.commit()
    return c


def test_stress_leaves_parked_readings_out(tmp_path):
    parked, moving = CASES["parked"][0], track(*[(3 * i, 700 * i) for i in range(8)])
    c = _db(tmp_path, {"a": ("52D", [14, 5, 0, 0, 0, 0, 6, 15], parked), "b": ("52D", [14] * 8, moving)})
    total = stress.group_by_hour(c, {})["rows"][0]["total"]
    assert total["fixes"] == 10 and total["crawl"] == 0 and total["speed"] == 14
    assert sum(x["fixes"] for x in stress.grid(c, {})["cells"]) == 10
    assert c.execute("SELECT COUNT(*) FROM bus_obs").fetchone()[0] == 16      # nothing is deleted


def test_new_fixes_are_noticed(tmp_path):
    t = track((0, 0), (5, 0), (9, 0), (11, 0))
    c = _db(tmp_path, {"a": ("60C", [0, 0, 0], t[:3])})
    assert parking.parked_keys(c) == set()
    assert parking.for_page(c)["open_stays"] == [{"route": "60C", "lat": LAT, "lon": LON, "since": T0, "last": T0 + 540}]
    c.execute("INSERT INTO bus_obs(vehicle_id, fix_ts, route_code, lat, lon, speed_kmph, seen_ts) VALUES('a',?,'60C',?,?,0,?)",
              (t[3]["fix_ts"], LAT, LON, t[3]["fix_ts"]))
    assert len(parking.parked_keys(c)) == 4      # the whole stay, back to its start


NODE = shutil.which("node")


def _js(script):
    js = (Path(__file__).resolve().parent.parent / "web" / "app.js").read_text(encoding="utf-8")
    block = re.search(r"// --- parked buses: begin.*?// --- parked buses: end ---", js, re.S).group(0)
    r = subprocess.run([NODE, "-e", block + "\n" + script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(not NODE, reason="needs Node.js")
def test_browser_defaults_and_rule_match():
    d = _js("console.log(JSON.stringify(PARK))")
    assert (d["radius_m"], d["after_s"], d["max_gap_s"]) == (config.PARKED_RADIUS_M, config.PARKED_AFTER_S, config.PARKED_MAX_GAP_S)
    assert d["layovers"] == [list(p) for p in config.LAYOVER_PLACES]
    tracks = {k: [[f["fix_ts"], f["lat"], f["lon"]] for f in t] for k, (t, _) in CASES.items()}
    got = _js(f"const T = {json.dumps(tracks)}, out = {{}};"
              "for (const [k, t] of Object.entries(T)) { let p = null; const fs = t.map(([t, la, lo]) => (p = placeFix({ t, at: [la, lo] }, p)));"
              "out[k] = fs.map((f, i) => isParked(f) ? i : -1).filter(i => i >= 0); } console.log(JSON.stringify(out))")
    assert got == {k: want for k, (_, want) in CASES.items()}


@pytest.mark.skipif(not NODE, reason="needs Node.js")
def test_page_just_opened_knows_how_long_a_bus_has_stood():
    stay = {"route": "52D", "lat": LAT, "lon": LON, "since": T0, "last": T0 + 540}
    got = _js(f"PARK.open_stays = [{json.dumps(stay)}];"
              f"const see = (code, dt, dlat) => {{ const f = {{ t: {T0} + dt, code, at: [{LAT} + dlat, {LON}] }}; return isParked(placeFix(f, openStay(f))); }};"
              f"console.log(JSON.stringify([see('52D', 660, 0), see('60C', 660, 0), see('52D', 660, {200 * M}), see('52D', 560, 0), see('52D', 2000, 0)]))")
    # seen again there after 11 minutes; another route; 200 m away; under 10 minutes; too long unheard
    assert got == [True, False, False, False, False]
