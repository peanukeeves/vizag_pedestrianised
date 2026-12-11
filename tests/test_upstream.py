"""Upstream stall detection. Run with:  python -m pytest tests"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vizbus import config, db, feeds, stress  # noqa: E402
from vizbus.collector import Collector  # noqa: E402
from vizbus.geo import Corridor  # noqa: E402


def mem_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db.SCHEMA)
    return conn


def test_stall_periods_from_polls():
    conn = mem_db()
    rows = [(1000, 1, 990), (1060, 1, 1050),            # fresh
            (1120, 0, 1050), (1180, 0, 1050),           # the source stopped updating at 1050
            (1240, 1, 1230),                            # recovered
            (1300, 0, 1230)]                            # stalled again, still stalled
    for ts, ok, feed in rows:
        conn.execute("INSERT INTO polls(ts, source, ok, feed_ts) VALUES(?, 'upstream.status', ?, ?)", (ts, ok, feed))
    conn.execute("INSERT INTO polls(ts, source, ok, feed_ts) VALUES(1100, 'vehicles.json', 1, 1)")   # other sources ignored
    assert stress.upstream_stalls(conn) == [{"since": 1050, "until": 1240}, {"since": 1230, "until": None}]
    assert stress.coverage(conn)["stalls"] == stress.upstream_stalls(conn)


def test_collector_logs_a_stall_and_recovery(monkeypatch):
    conn = mem_db()
    c = Collector(conn, Corridor({"type": "FeatureCollection", "features": []}, 45), log=lambda m: None)
    docs = iter([{"ok": True, "input_time": 5000, "input_age_s": 12, "vehicles": 900},
                 {"ok": True, "input_time": 5000, "input_age_s": 2787, "newest_fix_age_s": 2602, "vehicles": 1},
                 {"ok": True, "input_time": 8000, "input_age_s": 9, "vehicles": 1200}])
    monkeypatch.setattr(feeds, "fetch_json", lambda url: (200, 100, next(docs)))
    for _ in range(3):
        c.poll_upstream()
    got = [(r["ok"], r["feed_ts"], r["error"]) for r in conn.execute("SELECT * FROM polls WHERE source='upstream.status' ORDER BY id")]
    assert got == [(1, 5000, None), (0, 5000, "stalled: source 2787 s old, newest GPS fix 2602 s old"), (1, 8000, None)]
    assert stress.upstream_stalls(conn)[0]["since"] == 5000 and config.STALL_AFTER_S < 2787


def test_unreachable_health_page_is_not_a_stall(monkeypatch):
    conn = mem_db()
    c = Collector(conn, Corridor({"type": "FeatureCollection", "features": []}, 45), log=lambda m: None)

    def boom(url):
        raise feeds.FetchError("timeout")
    monkeypatch.setattr(feeds, "fetch_json", boom)
    c.poll_upstream()
    assert stress.upstream_stalls(conn) == []
