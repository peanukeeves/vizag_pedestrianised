"""SQLite schema. One file, no server: copy it anywhere to analyse it."""
import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS meta(
  key TEXT PRIMARY KEY,
  value TEXT
);

-- Static reference data (setup_static.py) --------------------------------
CREATE TABLE IF NOT EXISTS routes(
  route_id TEXT PRIMARY KEY,      -- GTFS route_id
  short_name TEXT,                -- public route number (e.g. 52D, see routenames.py), else the APSRTC code
  long_name TEXT,                 -- e.g. Old Head Post Office – Ravindranagar
  scope TEXT,                     -- City / Intercity
  category TEXT,                  -- City Ordinary, Metro Express, ...
  trips_per_day INTEGER,
  corridor_trips_per_day INTEGER DEFAULT 0  -- timetabled trips using the corridor
);

CREATE TABLE IF NOT EXISTS trips(
  trip_id TEXT PRIMARY KEY,       -- GTFS trip_id; live id is <ddmmyyyy>_<trip_id>
  route_id TEXT,
  headsign TEXT,
  service TEXT,
  first_stop_id TEXT,
  last_stop_id TEXT
);

CREATE TABLE IF NOT EXISTS stops(
  stop_id TEXT PRIMARY KEY,
  name TEXT,
  lat REAL,
  lon REAL,
  source TEXT                     -- gtfs, or traffic (position where buses stop)
);

CREATE TABLE IF NOT EXISTS segments(
  segment_id TEXT PRIMARY KEY,    -- traffic API id: andhra-pradesh:<stop>|<stop>
  from_stop_id TEXT,
  to_stop_id TEXT,
  from_name TEXT,
  to_name TEXT,
  length_m REAL,
  geometry TEXT,                  -- GeoJSON LineString coordinates
  free_flow_kmph REAL,
  typical_by_hour TEXT,           -- JSON list of 24 (7-day medians, IST hours)
  in_corridor INTEGER DEFAULT 0,
  updated INTEGER
);

CREATE TABLE IF NOT EXISTS route_segments(
  route_id TEXT,
  segment_id TEXT,
  trips_per_day INTEGER,
  PRIMARY KEY(route_id, segment_id)
) WITHOUT ROWID;

-- Route lines for the map: one row per GTFS shape (a route in one direction).
CREATE TABLE IF NOT EXISTS route_shapes(
  shape_id TEXT PRIMARY KEY,      -- GTFS shape_id, or ~<route_id>~<first>~<last> when it has none
  route_id TEXT,
  line TEXT,                      -- encoded polylines (precision 5), space-separated, clipped to the city
  stop_ids TEXT,                  -- the stops in order, space-separated (those in Visakhapatnam)
  trips_per_day INTEGER,
  corridor INTEGER                -- 1 if it runs through the corridor
);

CREATE TABLE IF NOT EXISTS trip_shapes(
  trip_id TEXT PRIMARY KEY,
  shape_id TEXT
) WITHOUT ROWID;

-- Collected observations (collector.py) ------------------------------------
CREATE TABLE IF NOT EXISTS polls(
  id INTEGER PRIMARY KEY,
  ts INTEGER,                     -- when we asked (Unix s)
  source TEXT,
  ok INTEGER,
  http INTEGER,
  bytes INTEGER,
  feed_ts INTEGER,                -- the feed's own timestamp
  rows INTEGER,                   -- new rows stored
  error TEXT
);
CREATE INDEX IF NOT EXISTS polls_ts ON polls(ts);

CREATE TABLE IF NOT EXISTS bus_obs(
  vehicle_id TEXT,                -- trip instance: <ddmmyyyy>_<trip_id>
  fix_ts INTEGER,                 -- the bus's own GPS time (Unix s)
  reg TEXT,                       -- registration, e.g. AP31Z0104
  trip_id TEXT,
  route_id TEXT,
  route_code TEXT,
  service TEXT,                   -- CITY ORDINARY, METRO EXPRESS, ...
  depot TEXT,
  lat REAL, lon REAL, bearing REAL,
  speed_kmph REAL,                -- distance since previous fix / time (stops included)
  prev_lat REAL, prev_lon REAL, prev_ts INTEGER,
  delay_s INTEGER,                -- vs timetable, from trip updates (NULL if unknown)
  next_stop_id TEXT,
  in_corridor INTEGER,
  corridor_dir TEXT,              -- which way along the corridor
  at_terminus INTEGER,            -- within TERMINUS_RADIUS_M of the trip's first/last stop
  cell TEXT,                      -- spatial grid cell
  seen_ts INTEGER,                -- when the collector stored it
  source TEXT,                    -- vehicles.json or vehicle_positions.pb
  PRIMARY KEY(vehicle_id, fix_ts)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS bus_obs_fix ON bus_obs(fix_ts);
CREATE INDEX IF NOT EXISTS bus_obs_corr ON bus_obs(in_corridor, fix_ts);
CREATE INDEX IF NOT EXISTS bus_obs_cell ON bus_obs(cell, fix_ts);

CREATE TABLE IF NOT EXISTS segment_obs(
  segment_id TEXT,
  source_ts INTEGER,              -- traffic API freshness.source_updated
  fetched_ts INTEGER,
  speed_now REAL,                 -- median of buses over the last 60 min
  buses_last_hour INTEGER,
  speed_typical REAL,
  free_flow REAL,
  congestion REAL,                -- 1 - speed / free_flow
  PRIMARY KEY(segment_id, source_ts)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS segment_obs_ts ON segment_obs(source_ts);

-- Which shard files build_db.py has already loaded (so a rebuild only reads new ones).
CREATE TABLE IF NOT EXISTS loaded_shards(
  name TEXT PRIMARY KEY,
  rows INTEGER,
  loaded_ts INTEGER
);

CREATE TABLE IF NOT EXISTS city_speed(
  source_ts INTEGER PRIMARY KEY,
  median_now REAL
);
"""


def connect(path, readonly=False):
    path = Path(path)
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30, check_same_thread=False)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=30)
        conn.executescript(SCHEMA)
        conn.execute("PRAGMA synchronous=NORMAL")
    conn.row_factory = sqlite3.Row
    return conn


def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def set_meta(conn, key, value):
    conn.execute("INSERT INTO meta(key, value) VALUES(?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
