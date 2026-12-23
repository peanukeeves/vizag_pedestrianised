"""The polling loop: live feeds in, rows in SQLite out."""
import time
from datetime import datetime, timedelta, timezone

from . import config, feeds, static
from .db import get_meta, set_meta
from .geo import grid_cell, haversine_m, in_bbox

IST = timezone(timedelta(seconds=config.IST_OFFSET_S))


def ist(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%Y-%m-%d %H:%M:%S")


class Collector:
    def __init__(self, conn, corridor, log=print):
        self.conn, self.corridor, self.log = conn, corridor, log
        self.load_reference()
        self.delays = {}          # vehicle_id -> (delay_s, next_stop_id, fetched_ts)
        self.last_fix = {}        # vehicle_id -> (lat, lon, fix_ts)
        self.due = {"vehicles": 0, "trip_updates": 0, "vehicle_positions": 0, "traffic": 0, "upstream": 0}
        self.vehicles_ok_ts = 0
        self.last_feed_ts = {}
        self.upstream_ok = True

    def load_reference(self):
        """Read the timetable and roads from the database (again, after static.build has run)."""
        conn = self.conn
        self.trips = {r["trip_id"]: (r["route_id"], r["first_stop_id"], r["last_stop_id"], r["service"])
                      for r in conn.execute("SELECT * FROM trips")}
        self.stops = {r["stop_id"]: (r["lat"], r["lon"]) for r in conn.execute("SELECT stop_id, lat, lon FROM stops")}
        self.route_short = {r[0]: r[1] for r in conn.execute("SELECT route_id, short_name FROM routes")}
        self.known_segments = {r[0] for r in conn.execute("SELECT segment_id FROM segments")}
        # Stops where many trips start or end (Old Head Post Office, RTC Complex ...):
        # used for the layover check when a bus's trip is not in the timetable.
        self.termini = [self.stops[r[0]] for r in conn.execute(
            "SELECT s FROM (SELECT first_stop_id s FROM trips UNION ALL SELECT last_stop_id FROM trips) "
            "GROUP BY s HAVING COUNT(*) >= 20") if r[0] in self.stops]
        if not self.trips:
            self.log("WARNING: no timetable loaded; run setup_static.py first (no bus can be matched to a route)")
        # roads between consecutive stops of the routes covered that the traffic API had not listed yet
        self.missing_roads = {f"andhra-pradesh:{a}|{b}" for r in conn.execute("SELECT stop_ids FROM route_shapes")
                              for ids in [r[0].split()] for a, b in zip(ids, ids[1:])} - self.known_segments
        self.new_roads = set()    # ... and has since: worth another static.build

    # -- helpers -------------------------------------------------------------
    def _poll_log(self, source, ok, http=None, nbytes=None, feed_ts=None, rows=None, error=None):
        self.conn.execute("INSERT INTO polls(ts, source, ok, http, bytes, feed_ts, rows, error) "
                          "VALUES(?,?,?,?,?,?,?,?)",
                          (int(time.time()), source, int(ok), http, nbytes, feed_ts, rows, error))

    def _at_terminus(self, trip_id, lat, lon):
        """1 if the fix is within TERMINUS_RADIUS_M of the trip's first or last
        stop (or, for a trip not in the timetable, of any major terminus)."""
        t = self.trips.get(trip_id)
        points = [self.stops.get(t[1]), self.stops.get(t[2])] if t else self.termini
        r = config.TERMINUS_RADIUS_M
        return int(any(p and haversine_m(lat, lon, p[0], p[1]) <= r for p in points))

    @staticmethod
    def _speed(lat, lon, fix, plat, plon, pt, reported=None):
        """km/h between the previous fix and this one, stops included. None when
        there is no usable previous fix (the feed then reports 0, which is not
        a measurement) or the gap is too short or too long to mean anything."""
        if pt is None or plat is None:
            return None
        dt = fix - int(pt)
        if not 20 <= dt <= 900:
            return None
        if reported is not None:
            return reported
        return round(haversine_m(plat, plon, lat, lon) / dt * 3.6, 1)

    def _row(self, b, source, now):
        vid = b["id"]
        trip_id, duty_code = feeds.split_vehicle_id(vid)
        trip = self.trips.get(trip_id)
        # The code in a live id is a duty/schedule code (M010); the timetable
        # gives the route it is running (A011). Fall back to the duty code.
        route_code = (self.route_short.get(trip[0]) if trip else None) or duty_code
        lat, lon, fix = b["lat"], b["lon"], int(b["t"])
        plat, plon, pt = b.get("plat"), b.get("plon"), b.get("pt")
        reported = b.get("spd") if source == "vehicles.json" else None
        if pt is None or int(pt) >= fix:  # no previous fix in the feed: use ours
            plat, plon, pt, reported = (*self.last_fix[vid], None) if vid in self.last_fix and \
                self.last_fix[vid][2] < fix else (None, None, None, None)
        speed = self._speed(lat, lon, fix, plat, plon, pt, reported)
        inside, towards = self.corridor.classify(lat, lon, plat, plon) if self.corridor else (False, None)
        d = self.delays.get(vid)
        delay, next_stop = (d[0], d[1]) if d and now - d[2] <= 400 else (None, None)
        service = b.get("type") or (trip[3].upper() if trip and trip[3] else None)
        depot = b.get("depot") or (trip_id.rsplit("_", 1)[-1] if "_" in trip_id else None)
        return (vid, fix, b.get("veh"), trip_id, trip[0] if trip else None, route_code, service, depot,
                lat, lon, b.get("brg"), speed, plat, plon, int(pt) if pt else None,
                delay, next_stop, int(inside), towards, self._at_terminus(trip_id, lat, lon),
                grid_cell(lat, lon, config.GRID_DEG), now, source)

    def _store_buses(self, buses, source, now):
        # Keep Visakhapatnam only, and one entry per bus registration: the
        # feed can list a bus under its previous trip too, with an older fix.
        newest = {}
        for b in buses:
            if not in_bbox(b["lat"], b["lon"], config.VIZAG_BBOX):
                continue
            if feeds.split_vehicle_id(b["id"])[0] not in self.trips:   # not on an Old Head Post Office route
                continue
            key = b.get("veh") or b["id"]
            if key not in newest or b["t"] > newest[key]["t"]:
                newest[key] = b
        rows = [self._row(b, source, now) for b in newest.values()]
        before = self.conn.total_changes
        self.conn.executemany("INSERT OR IGNORE INTO bus_obs VALUES(" + ",".join("?" * 23) + ")", rows)
        new = self.conn.total_changes - before
        for r in rows:
            self.last_fix[r[0]] = (r[8], r[9], r[1])
        return len(rows), new, sum(r[17] for r in rows)

    # -- sources -------------------------------------------------------------
    def poll_vehicles(self):
        now = int(time.time())
        try:
            status, nbytes, doc = feeds.fetch_json(config.LIVE_VEHICLES_URL)
            feed_ts, buses = feeds.parse_live_vehicles(doc)
        except Exception as e:
            self._poll_log("vehicles.json", False, getattr(e, "status", None), error=str(e)[:300])
            self.log(f"{ist(now)}  vehicles.json failed: {e}")
            return
        if feed_ts and feed_ts == self.last_feed_ts.get("vehicles"):
            self._poll_log("vehicles.json", True, status, nbytes, feed_ts, 0, "feed unchanged")
            return
        self.last_feed_ts["vehicles"] = feed_ts
        n, new, corr = self._store_buses(buses, "vehicles.json", now)
        self.vehicles_ok_ts = now
        self._poll_log("vehicles.json", True, status, nbytes, feed_ts, new)
        self.conn.commit()
        age = now - feed_ts if feed_ts else None
        self.log(f"{ist(now)}  buses in Vizag {n:4d}  new fixes {new:4d}  in corridor now {corr:3d}"
                 f"  (feed age {age}s)")

    def poll_upstream(self):
        """Is the source feed itself updating? reclaim.city publishes how old its input from APSRTC is.
        Logged as a poll (source 'upstream.status'): ok=0 means stalled, feed_ts is when the source last
        updated. A quiet collector with ok=0 here is the feed's fault, not the collector's."""
        now = int(time.time())
        try:
            status, nbytes, doc = feeds.fetch_json(config.UPSTREAM_STATUS_URL)
        except Exception as e:
            self._poll_log("upstream.status", True, getattr(e, "status", None), error=f"health page unavailable: {str(e)[:200]}")
            return
        input_ts, age = doc.get("input_time"), doc.get("input_age_s")
        stalled = (not doc.get("ok", True)) or (age is not None and age > config.STALL_AFTER_S)
        note = None
        if stalled:
            note = f"stalled: source {age} s old, newest GPS fix {doc.get('newest_fix_age_s')} s old"
            if self.upstream_ok:
                self.log(f"{ist(now)}  UPSTREAM STALLED: reclaim.city has had no new APSRTC data for {age} s")
        elif not self.upstream_ok:
            self.log(f"{ist(now)}  upstream feed is updating again")
        self.upstream_ok = not stalled
        self._poll_log("upstream.status", not stalled, status, nbytes, input_ts, doc.get("vehicles"), note)
        self.conn.commit()

    def poll_trip_updates(self):
        now = int(time.time())
        try:
            status, nbytes, body = feeds.fetch(config.TRIP_UPDATES_URL)
            feed_ts, tus = feeds.parse_trip_updates(body)
        except Exception as e:
            self._poll_log("trip_updates.pb", False, getattr(e, "status", None), error=str(e)[:300])
            self.log(f"{ist(now)}  trip_updates.pb failed: {e}")
            return
        for vid, t in tus.items():
            self.delays[vid] = (t["delay_s"], t["next_stop_id"], now)
        for vid in [v for v, d in self.delays.items() if now - d[2] > 1800]:
            del self.delays[vid]
        self._poll_log("trip_updates.pb", True, status, nbytes, feed_ts, len(tus))
        self.conn.commit()

    def poll_vehicle_positions(self):
        """GTFS-Realtime positions. Normally a cross-check (its buses are the
        same as vehicles.json's); if vehicles.json has failed for over 3 minutes
        the positions are stored from here instead."""
        now = int(time.time())
        try:
            status, nbytes, body = feeds.fetch(config.VEHICLE_POSITIONS_URL)
            feed_ts, vps = feeds.parse_vehicle_positions(body)
        except Exception as e:
            self._poll_log("vehicle_positions.pb", False, getattr(e, "status", None), error=str(e)[:300])
            self.log(f"{ist(now)}  vehicle_positions.pb failed: {e}")
            return
        new = 0
        if now - self.vehicles_ok_ts > 180:
            _, new, _ = self._store_buses(list(vps.values()), "vehicle_positions.pb", now)
            self.log(f"{ist(now)}  vehicles.json stale: stored {new} fixes from vehicle_positions.pb")
        self._poll_log("vehicle_positions.pb", True, status, nbytes, feed_ts, new)
        self.conn.commit()

    def poll_traffic(self):
        now = int(time.time())
        try:
            status, nbytes, doc = feeds.traffic_speeds(config.VIZAG_BBOX, when="now")
        except Exception as e:
            self._poll_log("traffic.speeds", False, getattr(e, "status", None), error=str(e)[:300])
            self.log(f"{ist(now)}  traffic speeds failed: {e}")
            return
        src_ts = int((doc.get("freshness") or {}).get("source_updated") or now)
        rows = []
        for f in doc.get("features", []):
            p = f["properties"]
            sid = p["id"]
            if sid in self.missing_roads:
                self.new_roads.add(sid)
            if sid not in self.known_segments or p.get("speed_kmph_now") is None:
                continue     # only the roads of the Old Head Post Office routes (and the corridor)
            rows.append((sid, src_ts, now, p.get("speed_kmph_now"), p.get("buses_last_hour"),
                         p.get("speed_kmph_typical"), p.get("free_flow_kmph"), p.get("congestion")))
        before = self.conn.total_changes
        self.conn.executemany("INSERT OR IGNORE INTO segment_obs VALUES(?,?,?,?,?,?,?,?)", rows)
        stored = self.conn.total_changes - before
        try:
            _, _, city = feeds.traffic_city()
            sp = (city.get("datasets") or {}).get("speeds") or {}
            fts = int((sp.get("freshness") or {}).get("source_updated") or src_ts)
            if sp.get("city_median_kmph_now") is not None:
                self.conn.execute("INSERT OR IGNORE INTO city_speed VALUES(?, ?)", (fts, sp["city_median_kmph_now"]))
        except Exception as e:
            self.log(f"{ist(now)}  traffic city summary failed: {e}")
        self._poll_log("traffic.speeds", True, status, nbytes, src_ts, stored)
        if now - int(get_meta(self.conn, "segment_profiles_updated", 0) or 0) > config.REFRESH_SEGMENT_PROFILES_S:
            try:
                n = static.refresh_segment_profiles(self.conn)
                self.log(f"{ist(now)}  refreshed 7-day hourly profiles for {n} road segments")
            except Exception as e:
                self.log(f"{ist(now)}  profile refresh failed: {e}")
        self.conn.commit()

    def reclassify(self, batch=20000):
        """Re-tag every stored fix with the current corridor.geojson, terminus
        rule and speed rule. Run after editing the corridor."""
        n, last = 0, ("", -1)
        while True:  # keyset pages, so updates never disturb an open cursor
            rows = self.conn.execute(
                "SELECT vehicle_id, fix_ts, trip_id, lat, lon, prev_lat, prev_lon, prev_ts, speed_kmph, source "
                "FROM bus_obs WHERE (vehicle_id, fix_ts) > (?, ?) ORDER BY vehicle_id, fix_ts LIMIT ?",
                (*last, batch)).fetchall()
            if not rows:
                break
            last = (rows[-1]["vehicle_id"], rows[-1]["fix_ts"])
            upd = []
            for r in rows:
                inside, towards = self.corridor.classify(r["lat"], r["lon"], r["prev_lat"], r["prev_lon"])
                speed = self._speed(r["lat"], r["lon"], r["fix_ts"], r["prev_lat"], r["prev_lon"], r["prev_ts"],
                                    r["speed_kmph"] if r["source"] == "vehicles.json" else None)
                upd.append((int(inside), towards, self._at_terminus(r["trip_id"], r["lat"], r["lon"]), speed,
                            r["vehicle_id"], r["fix_ts"]))
            self.conn.executemany("UPDATE bus_obs SET in_corridor=?, corridor_dir=?, at_terminus=?, speed_kmph=? "
                                  "WHERE vehicle_id=? AND fix_ts=?", upd)
            n += len(upd)
        self.conn.commit()
        return n

    # -- loop ------------------------------------------------------------------
    def step(self):
        now = time.time()
        plan = [("vehicles", config.POLL_VEHICLES_S, self.poll_vehicles),
                ("trip_updates", config.POLL_TRIP_UPDATES_S, self.poll_trip_updates),
                ("vehicle_positions", config.POLL_VEHICLE_POSITIONS_S, self.poll_vehicle_positions),
                ("traffic", config.POLL_TRAFFIC_S, self.poll_traffic),
                ("upstream", config.POLL_UPSTREAM_S, self.poll_upstream)]
        # Trip updates first so the delays are fresh when positions are stored.
        plan.sort(key=lambda p: p[0] != "trip_updates")
        for name, every, fn in plan:
            if now >= self.due[name]:
                self.due[name] = now + every
                try:
                    fn()
                except Exception as e:  # never let one bad response stop a month-long run
                    self.log(f"{ist(int(time.time()))}  {name} error: {type(e).__name__}: {e}")
                    self.conn.rollback()
        return max(1.0, min(self.due.values()) - time.time())

    def run(self, hours=None):
        stop_at = time.time() + hours * 3600 if hours else None
        if get_meta(self.conn, "collection_started") is None:
            set_meta(self.conn, "collection_started", int(time.time()))
            self.conn.commit()
        self.log(f"Collecting into {config.DB_PATH}  (Ctrl+C to stop)")
        while stop_at is None or time.time() < stop_at:
            time.sleep(self.step())
        self.log("Reached the requested duration; stopping.")
