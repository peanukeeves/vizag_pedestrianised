#!/usr/bin/env python3
"""Collect live APSRTC bus positions and road speeds for Visakhapatnam into SQLite.

    python collector.py                 # run until stopped (Ctrl+C)
    python collector.py --hours 168     # one week, then stop
    python collector.py --once          # one round of every source, for testing
    python collector.py --reclassify    # after editing corridor.geojson

Leave it running on a machine that stays on (a desktop, a Raspberry Pi, a small
VPS). It is safe to stop and restart: rows are keyed by bus and GPS time, so
nothing is double-counted.
"""
import argparse
import sys

from vizbus import config, db
from vizbus.collector import Collector
from vizbus.geo import Corridor


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--hours", type=float, help="stop after this many hours (168 = one week)")
    ap.add_argument("--once", action="store_true", help="poll every source once and exit")
    ap.add_argument("--reclassify", action="store_true",
                    help="re-tag stored fixes after editing corridor.geojson, then exit")
    a = ap.parse_args()

    conn = db.connect(a.db)
    if not config.CORRIDOR_PATH.exists():
        sys.exit("corridor.geojson is missing: run  python setup_static.py  first")
    corridor = Corridor.load(config.CORRIDOR_PATH, config.CORRIDOR_BUFFER_M)
    c = Collector(conn, corridor, log=lambda m: print(m, flush=True))
    if a.reclassify:
        print(f"Re-tagged {c.reclassify():,} fixes with the current corridor.")
        return
    if a.once:
        c.step()
        return
    try:
        c.run(a.hours)
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
