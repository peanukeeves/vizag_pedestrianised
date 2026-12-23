#!/usr/bin/env python3
"""Check the parked-bus rule (vizbus/parking.py) against the collected data.

    python parking_report.py                     # each route's stress with and without parked buses
    python parking_report.py --csv stays.csv     # also list every stay that was left out, to check on a map
    python parking_report.py --after 5 --radius 40   # what another threshold would do

The list names the route, place and time of each stay, never the bus.
"""
import argparse
import csv

from vizbus import config, db, parking, stress
from vizbus.collector import ist


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--csv", help="write every stay left out to this file")
    ap.add_argument("--after", type=float, help="minutes standing before a bus counts as parked")
    ap.add_argument("--radius", type=float, help="metres a standing bus may drift")
    a = ap.parse_args()
    if a.after is not None:
        config.PARKED_AFTER_S = a.after * 60
    if a.radius is not None:
        config.PARKED_RADIUS_M = a.radius
    conn = db.connect(a.db, readonly=True)

    after = {r["key"]: r["total"] for r in stress.group_by_hour(conn, {})["rows"]}
    keep, parking.parked_keys = parking.parked_keys, lambda c: set()
    try:
        before = {r["key"]: r["total"] for r in stress.group_by_hour(conn, {})["rows"]}
    finally:
        parking.parked_keys = keep
    print(f"Parked = within {config.PARKED_RADIUS_M:g} m of one spot for {config.PARKED_AFTER_S / 60:g} min, or in a known bus yard")
    print(f"\nCollected stress in the corridor\n{'route':<8}{'before':>8}{'after':>8}{'readings left out':>20}")
    for code in sorted(before):
        b, n = before[code], after.get(code)
        print(f"{code:<8}{b['stress']:>8}{n['stress'] if n else '–':>8}{b['fixes'] - (n['fixes'] if n else 0):>13} of {b['fixes']}")

    rows = []
    for track in parking.tracks(conn).values():
        for s in parking.stays_of(track):
            f = track[s.i]
            bay = parking.at_layover(f["lat"], f["lon"])
            if s.j > s.i and (bay or parking.is_parked(s)):
                rows.append([f["route_code"], ist(f["fix_ts"]), ist(track[s.j]["fix_ts"]), round(parking.seconds(s) / 60, 1),
                             s.j - s.i + 1, "bus yard" if bay else f"stood {config.PARKED_AFTER_S / 60:g}+ min",
                             "yes" if f["in_corridor"] else "no", "yes" if f["at_terminus"] else "no",
                             round(f["lat"], 5), round(f["lon"], 5),
                             f"https://www.google.com/maps/search/?api=1&query={f['lat']:.5f},{f['lon']:.5f}"])
    rows.sort(key=lambda r: r[1])
    print(f"\n{len(rows)} stays left out, {len(parking.parked_keys(conn)):,} readings in all, city-wide")
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["route", "from_ist", "to_ist", "minutes", "readings", "why", "in_corridor", "already_left_out_as_terminus",
                        "lat", "lon", "map"])
            w.writerows(rows)
        print(f"Listed in {a.csv}")


if __name__ == "__main__":
    main()
