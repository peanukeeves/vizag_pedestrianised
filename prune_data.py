#!/usr/bin/env python3
"""Clean the stored data: keep only the Old Head Post Office routes, and forget buses that
have been quiet for more than 12 hours (their readings stay, as anonymous route data).

    python prune_data.py                              # the local database
    python prune_data.py --shards data/shards         # and a checkout of the data branch

The GitHub Actions collector does this by itself every hour, on the data branch and on the
site's data (ci_collect.py); build_db.py does it whenever it loads shards. See vizbus/prune.py.
"""
import argparse

from vizbus import config, db, prune, routenames


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--shards", help="also rewrite the shard files in this checkout of the data branch")
    ap.add_argument("--hours", type=float, default=prune.STALE_S / 3600,
                    help="forget a bus after this many hours without a report (default 12)")
    a = ap.parse_args()
    conn = db.connect(a.db)
    routenames.restrict(conn)
    got = prune.prune_db(conn, stale_s=a.hours * 3600)
    conn.commit()
    print(f"Database {a.db}: {got}")
    if a.shards:
        segs = {r[0] for r in conn.execute("SELECT segment_id FROM segments")} or None
        prune.prune_shards(a.shards, segs, stale_s=a.hours * 3600)
        print("Commit and push the data branch to keep the change: git -C", a.shards, "commit -am 'Prune' && git push")
    conn.execute("VACUUM")


if __name__ == "__main__":
    main()
