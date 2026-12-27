"""Shard export / import. Run with:  python -m pytest tests"""
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import db  # noqa: E402
from vizbus.export import SHARD_RE, ShardWriter, load_shards  # noqa: E402


# Recent times: loading shards forgets buses quiet for more than 12 hours (vizbus/prune.py).
T0 = int(time.time()) // 60 * 60 - 7200
RID = "ch01-old-head-post-office-waltair-depot"     # one of the 14 kept routes (public "Apsrtc")


def fresh():
    conn = sqlite3.connect(":memory:")
    conn.executescript(db.SCHEMA)
    return conn


def bus_row(i, fix, **kw):
    r = dict(vehicle_id=f"10122026_CH01_{i}_WALTAIR", fix_ts=fix, reg=f"AP31Z{i:04d}", trip_id=f"CH01_{i}_WALTAIR",
             route_id=RID, route_code="Apsrtc", service="CITY ORDINARY", depot="WALTAIR", lat=17.7 + i / 1e4,
             lon=83.29, bearing=0.0, speed_kmph=11.3, prev_lat=17.7, prev_lon=83.29, prev_ts=fix - 60, delay_s=None,
             next_stop_id=None, in_corridor=1, corridor_dir="Old Post Office", at_terminus=0, cell="29512_138820",
             seen_ts=fix + 5, source="vehicles.json")
    r.update(kw)
    return r


def put(conn, table, row):
    conn.execute(f"INSERT OR IGNORE INTO {table} ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))


def dump(conn, table, order):
    return conn.execute(f"SELECT * FROM {table} ORDER BY {order}").fetchall()


def test_shard_names_match_pattern(tmp_path):
    conn = fresh()
    put(conn, "bus_obs", bus_row(1, T0))
    w = ShardWriter(conn, tmp_path)
    w.export()
    put(conn, "bus_obs", bus_row(2, T0 + 60))
    w.export()  # same second: gets a numbered name
    names = sorted(p.name for p in tmp_path.rglob("*.csv.gz"))
    assert len(names) == 2 and all(SHARD_RE.match(n) for n in names), names


def test_roundtrip_is_exact_and_incremental(tmp_path):
    src = fresh()
    for i in range(1, 6):
        put(src, "bus_obs", bus_row(i, T0 + i * 60, delay_s=None if i % 2 else 1200,
                                     speed_kmph=None if i == 3 else 4.5 + i))
    put(src, "segment_obs", dict(segment_id="andhra-pradesh:1|2", source_ts=T0 + 300, fetched_ts=T0 + 310,
                                  speed_now=11.0, buses_last_hour=7, speed_typical=13.0, free_flow=17.0, congestion=0.35))
    put(src, "city_speed", dict(source_ts=T0 + 300, median_now=29.0))
    src.execute(f"INSERT INTO polls(ts, source, ok, http, bytes, feed_ts, rows, error) VALUES({T0 + 310},'vehicles.json',1,200,2500,{T0 + 300},5,NULL)")
    src.commit()

    w = ShardWriter(src, tmp_path)
    first = w.export()
    assert first == {"bus_obs": 5, "segment_obs": 1, "city_speed": 1, "polls": 1}
    assert w.export() == {}  # nothing new

    put(src, "bus_obs", bus_row(6, T0 + 500))
    assert w.export() == {"bus_obs": 1}  # only the new row

    dst = fresh()
    nfiles, totals = load_shards(dst, tmp_path, log=lambda m: None)
    assert nfiles == 5 and totals["bus_obs"] == 6
    for table, order in (("bus_obs", "vehicle_id, fix_ts"), ("segment_obs", "segment_id, source_ts"),
                         ("city_speed", "source_ts")):
        assert dump(dst, table, order) == dump(src, table, order), table
    assert dst.execute("SELECT ts, source, ok, rows, error FROM polls").fetchall() == \
        src.execute("SELECT ts, source, ok, rows, error FROM polls").fetchall()
    # NULLs stayed NULL, numbers stayed numbers
    assert dst.execute("SELECT typeof(speed_kmph), typeof(fix_ts), typeof(delay_s) FROM bus_obs WHERE vehicle_id LIKE '%_3_%'"
                       ).fetchone() == ("null", "integer", "null")          # speed and delay unknown
    assert dst.execute("SELECT typeof(speed_kmph), typeof(delay_s), delay_s FROM bus_obs WHERE vehicle_id LIKE '%_4_%'"
                       ).fetchone() == ("real", "integer", 1200)


def test_reload_adds_nothing_and_duplicates_are_ignored(tmp_path):
    src = fresh()
    put(src, "bus_obs", bus_row(1, T0))
    src.execute(f"INSERT INTO polls(ts, source, ok) VALUES({T0}, 'traffic.speeds', 1)")
    w = ShardWriter(src, tmp_path)
    w.export()
    dst = fresh()
    assert load_shards(dst, tmp_path, log=lambda m: None)[0] == 2
    assert load_shards(dst, tmp_path, log=lambda m: None)[0] == 0  # already loaded
    # an overlapping run produces the same observation again: loaded once only
    dup = fresh()
    put(dup, "bus_obs", bus_row(1, T0))
    (tmp_path / "raw" / "2099-01-01").mkdir(parents=True, exist_ok=True)
    ShardWriter(dup, tmp_path).export()
    load_shards(dst, tmp_path, log=lambda m: None)
    assert dst.execute("SELECT COUNT(*) FROM bus_obs").fetchone()[0] == 1
    assert dst.execute("SELECT COUNT(*) FROM polls").fetchone()[0] == 1


def test_unknown_columns_in_a_newer_shard_are_skipped(tmp_path):
    import csv, gzip
    d = tmp_path / "raw" / "2026-12-10"
    d.mkdir(parents=True)
    with gzip.open(d / "120000_city_speed.csv.gz", "wt", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["source_ts", "median_now", "column_from_the_future"])
        w.writerow([1796901300, 29.0, "x"])
    dst = fresh()
    load_shards(dst, tmp_path, log=lambda m: None)
    assert dst.execute("SELECT source_ts, median_now FROM city_speed").fetchall() == [(1796901300, 29.0)]


def test_setup_waits_out_an_outage_until_the_run_ends():
    import datetime as dt
    import pytest
    import ci_collect
    clock = [dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)]
    sleep = lambda s: clock.__setitem__(0, clock[0] + dt.timedelta(seconds=s))
    tries = []

    def build(recovers_at):
        tries.append(clock[0])
        if len(tries) < recovers_at:
            raise SystemExit("HTTP 522")
        return "ready"
    end = clock[0] + dt.timedelta(hours=5)
    assert ci_collect.set_up(lambda: build(12), end, lambda m: None, sleep, lambda: clock[0]) == "ready"
    assert clock[0] < end
    with pytest.raises(SystemExit):
        ci_collect.set_up(lambda: build(10_000), end, lambda m: None, sleep, lambda: clock[0])
    assert clock[0] < end
