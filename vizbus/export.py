"""Shards: the collector's rows as small gzipped CSV files.

A month of observations is far too big for one SQLite file in git (every commit
would store a whole new copy), but as append-only text shards it is tens of MB and
diffs cleanly. The GitHub Actions collector writes shards to the `data` branch;
build_db.py loads them back into SQLite on your machine.

Layout:  raw/<IST date>/<HHMMSS>_<table>.csv.gz
"""
import csv
import gzip
import io
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, routenames

IST = timezone(timedelta(seconds=config.IST_OFFSET_S))

# table -> the column that only ever grows, used to pick rows not yet exported
TABLES = {"bus_obs": "seen_ts", "segment_obs": "fetched_ts", "city_speed": "source_ts", "polls": "id"}
SHARD_RE = re.compile(r"^\d{6}(?:_\d+)?_(bus_obs|segment_obs|city_speed|polls)\.csv\.gz$")


def _write_gz_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=9) as gz:
        text = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        w = csv.writer(text, lineterminator="\n")
        w.writerow(header)
        for r in rows:
            w.writerow(["" if v is None else v for v in r])
        text.flush()
        text.detach()


class ShardWriter:
    """Writes the rows added since the last export. Call export() between polls
    (the collector is single-threaded, so the boundary is exact)."""

    def __init__(self, conn, out_dir):
        self.conn, self.out = conn, Path(out_dir)
        self.last = {t: 0 for t in TABLES}
        self.total = {t: 0 for t in TABLES}

    def export(self):
        """Returns {table: rows written}."""
        now = datetime.now(IST)
        day_dir = self.out / "raw" / now.strftime("%Y-%m-%d")
        stamp = now.strftime("%H%M%S")
        written = {}
        for table, col in TABLES.items():
            cur = self.conn.execute(f"SELECT * FROM {table} WHERE {col} > ? ORDER BY {col}", (self.last[table],))
            rows = cur.fetchall()
            if not rows:
                continue
            names = [d[0] for d in cur.description]
            path, n = day_dir / f"{stamp}_{table}.csv.gz", 0
            while path.exists():
                n += 1
                path = day_dir / f"{stamp}_{n}_{table}.csv.gz"
            _write_gz_csv(path, names, [tuple(r) for r in rows])
            self.last[table] = max(r[names.index(col)] for r in rows)
            self.total[table] += len(rows)
            written[table] = len(rows)
        return written


def _columns(conn, table):
    return [(r[1], (r[2] or "").upper()) for r in conn.execute(f"PRAGMA table_info({table})")]


def load_shards(conn, shards_dir, log=print):
    """Load every shard under shards_dir/raw that is not loaded yet. Duplicate
    observations (same bus and GPS time, same road and feed time) are ignored, and so are
    readings from routes other than the Old Head Post Office ones (routenames.KEEP)."""
    root = Path(shards_dir) / "raw"
    if not root.is_dir():
        raise SystemExit(f"{root} not found: point this at a checkout of the data branch")
    done = {r[0] for r in conn.execute("SELECT name FROM loaded_shards")}
    segs = None
    totals, nfiles = {t: 0 for t in TABLES}, 0
    for path in sorted(root.rglob("*.csv.gz")):
        name = path.relative_to(root).as_posix()
        m = SHARD_RE.match(path.name)
        if name in done or not m:
            if not m:
                log(f"  skipping {name}: not a shard file name")
            continue
        table = m.group(1)
        known = {c for c, _ in _columns(conn, table)}
        segs = segs if table != "segment_obs" or segs is not None else \
            {r[0] for r in conn.execute("SELECT segment_id FROM segments")}
        with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
            rd = csv.reader(fh)
            header = next(rd, None)
            if not header:
                continue
            keep = [i for i, c in enumerate(header) if c in known and not (table == "polls" and c == "id")]
            # only the Old Head Post Office routes, and road speeds on their roads (see prune.py)
            wanted = None
            if table == "bus_obs" and "route_id" in header:
                ir = header.index("route_id")
                wanted = lambda row: row[ir] in routenames.KEEP
            elif table == "segment_obs" and segs and "segment_id" in header:
                ig = header.index("segment_id")
                wanted = lambda row: row[ig] in segs
            cols = [header[i] for i in keep]
            sql = f"INSERT OR IGNORE INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
            before = conn.total_changes
            conn.executemany(sql, ([(row[i] if row[i] != "" else None) for i in keep] for row in rd
                                   if wanted is None or wanted(row)))
            added = conn.total_changes - before
        conn.execute("INSERT OR REPLACE INTO loaded_shards VALUES(?,?,?)", (name, added, int(time.time())))
        totals[table] += added
        nfiles += 1
    if nfiles:
        from .prune import prune_db
        routenames.apply_obs(conn)   # fixes collected before a route got its public number
        prune_db(conn)               # buses quiet for 12 hours: forget which bus it was
    conn.commit()
    return nfiles, totals
