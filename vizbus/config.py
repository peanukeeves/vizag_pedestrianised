"""Settings for the Visakhapatnam bus collector and heat map.

Everything you might want to tune lives here. Paths are relative to the
project folder unless absolute.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "vizag_bus.sqlite"
ROUTE_LINES_PATH = ROOT / "vizbus" / "route_lines.json"   # written by fit_route_lines.py
OSM_LINES_PATH = ROOT / "vizbus" / "osm_lines.json"       # written by fetch_osm_lines.py
CORRIDOR_PATH = ROOT / "corridor.geojson"

# --- Sources (all public, no key) -------------------------------------------
# Docs: https://api.reclaim.city/docs/
LIVE_VEHICLES_URL = "https://maps.reclaim.city/apsrtc/live/vehicles.json"
VEHICLE_POSITIONS_URL = "https://maps.reclaim.city/apsrtc/rt/vehicle_positions.pb"
TRIP_UPDATES_URL = "https://maps.reclaim.city/apsrtc/rt/trip_updates.pb"
UPSTREAM_STATUS_URL = "https://maps.reclaim.city/apsrtc/rt/status.json"   # reclaim.city's own feed health
TRAFFIC_CITY_URL = "https://api.reclaim.city/traffic/v1/andhra-pradesh"
TRAFFIC_SPEEDS_URL = "https://api.reclaim.city/traffic/v1/andhra-pradesh/speeds"
# Same file as India_GTFS/andhra-pradesh/apsrtc.zip in reclaimchennai/India_GTFS
GTFS_ZIP_URL = "https://raw.githubusercontent.com/reclaimchennai/India_GTFS/main/andhra-pradesh/apsrtc.zip"
GTFS_ZIP_MIRROR = "https://maps.reclaim.city/gtfs/apsrtc.zip"

# The API owner asks clients to name themselves in the User-Agent.
# Set VIZBUS_USER_AGENT to add your own contact details if you wish.
USER_AGENT = os.environ.get("VIZBUS_USER_AGENT", "VizagBusHeatmap/1.0 (open-data research collector)")

# --- Polling cadence (seconds) ----------------------------------------------
# APSRTC buses report about once a minute; the files are cached 10 s upstream.
# These intervals keep the load on a volunteer-run server modest.
POLL_VEHICLES_S = 60          # live/vehicles.json: positions, speed, bus type
POLL_TRIP_UPDATES_S = 180     # rt/trip_updates.pb: delay vs timetable
POLL_VEHICLE_POSITIONS_S = 300  # rt/vehicle_positions.pb: GTFS trip match; fallback positions
POLL_UPSTREAM_S = 60           # rt/status.json: is reclaim.city's source feed itself still updating?
STALL_AFTER_S = 300           # no new data from APSRTC for this long counts as a stall
POLL_TRAFFIC_S = 300          # traffic API: stop-to-stop road speeds (last hour)
REFRESH_SEGMENT_PROFILES_S = 6 * 3600  # 7-day typical-by-hour profiles

# --- Area -------------------------------------------------------------------
# Greater Visakhapatnam (min_lon, min_lat, max_lon, max_lat). Only buses inside
# this box are stored.
VIZAG_BBOX = (83.10, 17.60, 83.42, 17.86)

# The study corridor: stop-to-stop roads between these stops (names as the
# traffic API spells them). setup_static.py turns them into corridor.geojson,
# which you can edit by hand (e.g. on geojson.io) to change the highlighted area.
CORRIDOR_NAME = "Poorna Market – Old Post Office"
CORRIDOR_STOP_NAMES = {
    "POORNA MARKET", "PURNAMARKET-VSP", "TOWN KOTHAROAD", "TOWN KOTH RAOD",
    "OLD HEAD POST OFFICE",
}
CORRIDOR_AXIS_NAMES = ("Poorna Market", "Old Post Office")  # direction is told along this
CORRIDOR_BUFFER_M = 45       # how far from the road centre line counts as "on it"
TERMINUS_RADIUS_M = 150       # fixes this close to a trip's first/last stop are layovers

# Study areas beside the corridor: readings within radius_m of a bus stop. Direction there is towards or
# away from the stop. Positions are where the buses stop (the traffic API's), not always the timetable's.
# "rkbeach" is for Pandurangaswamy Temple Road, which no bus uses: R.K. Beach is the stop for its Beach Road
# end. The timetable puts that stop 45 m from the road, but buses stop about 580 m south-west of it, so the
# circle is 650 m, to take in the junction as well.
AREAS = {
    "jagadamba": {"name": "Jagadamba", "at": (17.71086, 83.30208), "radius_m": 500},
    "rkbeach": {"name": "R.K. Beach", "at": (17.71128, 83.31771), "radius_m": 650},
}

# Parked buses (vizbus/parking.py): a bus that stays within PARKED_RADIUS_M of one spot for
# PARKED_AFTER_S is parked, not in traffic, and its readings there are left out of the stress figures.
PARKED_RADIUS_M = 60          # GPS drift of a standing bus stays inside this
PARKED_AFTER_S = 600          # 60 m in 10 minutes is 0.4 km/h: slower than any jam creeps
PARKED_MAX_GAP_S = 900        # a longer silence ends the stay (nobody knows where the bus was)
# Bus yards where any reading counts as parked: (name, lat, lon, radius in metres). Chosen because at least
# 80% of the readings inside are below 5 km/h: buses stand there and do not drive through. The bay is where buses
# wait at Old Head Post Office, about 225 m from the stop, so beyond TERMINUS_RADIUS_M and off the corridor road.
# (Simhachalam bus station fails the test, 44%: buses pass through it, so only the 10-minute rule applies there.)
LAYOVER_PLACES = [("Old Head Post Office bus bay", 17.69369, 83.29216, 80),
                  ("Waltair Depot", 17.73057, 83.34235, 80)]

# Spatial heat grid cell size in degrees (~66 m north-south at this latitude).
GRID_DEG = 0.0006

# --- Stress index -----------------------------------------------------------
# stress = 100 * (w_slow * slowdown + w_crawl * crawl_share + w_late * lateness)
#   slowdown    = 1 - median speed / corridor free-flow speed   (0..1)
#   crawl_share = share of fixes slower than CRAWL_KMPH         (0..1)
#   lateness    = median delay / LATE_CAP_MIN, capped at 1      (0..1)
STRESS_WEIGHTS = {"slowdown": 0.5, "crawl": 0.3, "late": 0.2}
CRAWL_KMPH = 5.0
LATE_CAP_MIN = 30.0
MIN_OBS_PER_CELL = 3          # buckets with fewer fixes are shown as "too few"

# India Standard Time offset (no DST).
IST_OFFSET_S = 5 * 3600 + 30 * 60

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8765
