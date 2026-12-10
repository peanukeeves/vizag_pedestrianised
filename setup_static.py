#!/usr/bin/env python3
"""One-time setup: load the APSRTC timetable and the road segments, and write
corridor.geojson (the highlighted Poorna Market – Old Post Office area).

    python setup_static.py                      # downloads apsrtc.zip
    python setup_static.py --gtfs India_GTFS/andhra-pradesh/apsrtc.zip
    python setup_static.py --force-corridor     # regenerate corridor.geojson
"""
import argparse

from vizbus import config, db, static


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gtfs", help="path to apsrtc.zip (from a clone of reclaimchennai/India_GTFS)")
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--force-corridor", action="store_true", help="overwrite corridor.geojson")
    a = ap.parse_args()
    conn = db.connect(a.db)
    static.build(conn, a.gtfs, a.force_corridor)
    print("Done. Next: python collector.py")


if __name__ == "__main__":
    main()
