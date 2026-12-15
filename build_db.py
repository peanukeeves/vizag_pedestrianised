#!/usr/bin/env python3
"""Build the SQLite database from the collector's shard files.

The GitHub Actions collector keeps its data on the `data` branch as gzipped CSV
shards. Get a copy, then load it:

    git clone --depth 1 --branch data https://github.com/peanukeeves/vizag_pedestrianised.git data/shards
    python build_db.py data/shards
    python server.py

To update later:

    git -C data/shards pull
    python build_db.py data/shards          # loads only the new shards

Rows are de-duplicated, so it is safe to run as often as you like.
"""
import argparse
import time

from vizbus import config, db, prune, routenames, static
from vizbus.export import load_shards


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("shards", help="folder holding raw/ (a checkout of the data branch)")
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--gtfs", help="path to apsrtc.zip, if you have it (else it is downloaded)")
    ap.add_argument("--skip-static", action="store_true", help="do not (re)load the timetable and roads")
    a = ap.parse_args()

    conn = db.connect(a.db)
    have_static = (conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0] > 0 and
                   conn.execute("SELECT COUNT(*) FROM route_shapes").fetchone()[0] > 0)
    if not a.skip_static and not have_static:
        static.build(conn, a.gtfs)
    elif have_static:                   # an older database: bring routes, names and lines up to date
        routenames.restrict(conn)
        routenames.apply_routes(conn)
        routenames.apply_lines(conn)
        conn.commit()
    t0 = time.time()
    nfiles, totals = load_shards(conn, a.shards)
    if not nfiles:                      # nothing new: still apply names and the 12-hour rule
        routenames.apply_obs(conn)
        prune.prune_db(conn)
        conn.commit()
    if db.get_meta(conn, "collection_started") is None:
        first = conn.execute("SELECT MIN(seen_ts) FROM bus_obs").fetchone()[0]
        if first:
            db.set_meta(conn, "collection_started", first)
            conn.commit()
    print(f"Loaded {nfiles} new shard file(s) in {time.time() - t0:.1f}s: "
          + ", ".join(f"{n:,} {t}" for t, n in totals.items()))
    row = conn.execute("SELECT COUNT(*), MIN(fix_ts), MAX(fix_ts), SUM(in_corridor) FROM bus_obs").fetchone()
    if row[0]:
        from vizbus.collector import ist
        print(f"Database now holds {row[0]:,} bus fixes ({row[3]:,} in the corridor), "
              f"{ist(row[1])} to {ist(row[2])} IST.")
    print(f"Database: {a.db}\nNext: python analyze.py   or   python server.py")


if __name__ == "__main__":
    main()
