#!/usr/bin/env python3
"""Print what the collected data says about the corridor, or export it as CSV.

    python analyze.py                          # coverage + most stressed routes
    python analyze.py --group service          # by bus type instead
    python analyze.py --group bus --top 30     # individual buses
    python analyze.py --days weekdays --hour-from 8 --hour-to 11
    python analyze.py --csv out/               # route x hour, day x hour, grid CSVs
"""
import argparse
import csv
from datetime import datetime
from pathlib import Path

from vizbus import config, db, stress
from vizbus.collector import IST


def fmt(v, unit=""):
    return "–" if v is None else f"{v}{unit}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--group", default="route", choices=sorted(stress.GROUPS))
    ap.add_argument("--from", dest="from_", help="first IST date, YYYY-MM-DD")
    ap.add_argument("--to", help="last IST date, YYYY-MM-DD")
    ap.add_argument("--days", choices=["all", "weekdays", "weekend"], default="all")
    ap.add_argument("--hour-from", type=int)
    ap.add_argument("--hour-to", type=int)
    ap.add_argument("--direction", help="'Old Post Office' or 'Poorna Market'")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--csv", help="write CSV files into this folder")
    a = ap.parse_args()
    conn = db.connect(a.db, readonly=True)
    f = {"group": a.group, "from": a.from_, "to": a.to, "days": a.days, "hour_from": a.hour_from,
         "hour_to": a.hour_to, "direction": a.direction}

    cov = stress.coverage(conn)
    if not cov["fixes"]:
        print("No fixes yet. Run collector.py for a while first.")
        return
    t = lambda ts: datetime.fromtimestamp(ts, IST).strftime("%a %d %b %H:%M")
    print(f"Data: {cov['fixes']:,} fixes from {cov['buses']} buses, {t(cov['first_fix'])} – {t(cov['last_fix'])} IST "
          f"({cov['days']} day(s)); {cov['corridor_fixes']:,} in the corridor")

    gh = stress.group_by_hour(conn, f)
    print(f"Corridor free-flow speed: {gh['free_flow']} km/h ({gh['free_flow_basis']})\n")
    print(f"Most stressed in {config.CORRIDOR_NAME}, by {a.group} (stress 0–100):")
    print(f"{'':>3} {'stress':>6} {'speed':>7} {'crawl':>6} {'delay':>7} {'fixes':>6} {'buses':>5}  group")
    for i, r in enumerate(gh["rows"][:a.top], 1):
        s = r["total"]
        flag = "" if s["enough"] else "  (few fixes)"
        print(f"{i:>3} {fmt(s['stress']):>6} {fmt(s['speed'], ' km/h'):>7} {fmt(s['crawl'], '%'):>6} "
              f"{fmt(s['delay'], ' min'):>7} {s['fixes']:>6} {s['buses']:>5}  {r['label']}{flag}")

    dh = stress.day_by_hour(conn, f)
    print("\nCorridor stress by day and hour (IST):")
    hours = sorted({h for r in dh["rows"] for h in r["cells"]})
    print(f"{'':16}" + "".join(f"{h:>5}" for h in hours))
    for r in dh["rows"]:
        print(f"{r['label']:16}" + "".join(
            f"{fmt(r['cells'][h]['stress'] if h in r['cells'] and r['cells'][h]['enough'] else None):>5}"
            for h in hours))

    if a.csv:
        out = Path(a.csv)
        out.mkdir(parents=True, exist_ok=True)
        keys = ["stress", "speed", "crawl", "delay", "fixes", "buses"]
        with open(out / f"corridor_{a.group}_by_hour.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow([a.group, "label", "hour"] + keys)
            for r in gh["rows"]:
                for h, s in sorted(r["cells"].items()):
                    w.writerow([r["key"], r["label"], h] + [s[k] for k in keys])
        with open(out / "corridor_day_by_hour.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "hour"] + keys)
            for r in dh["rows"]:
                for h, s in sorted(r["cells"].items()):
                    w.writerow([r["key"], h] + [s[k] for k in keys])
        g = stress.grid(conn, f)
        with open(out / "city_grid.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["cell", "south", "west", "north", "east", "fixes", "buses", "mean_speed_kmph",
                        "crawl_pct", "mean_delay_min"])
            for c in g["cells"]:
                (s_, w_), (n_, e_) = c["bounds"]
                w.writerow([c["cell"], s_, w_, n_, e_, c["fixes"], c["buses"], c["speed"], c["crawl"], c["delay"]])
        print(f"\nWrote CSVs to {out}/")


if __name__ == "__main__":
    main()
