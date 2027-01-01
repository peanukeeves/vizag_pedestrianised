# vizag_pedestrianised

**Route stress on the bus routes serving Old Head Post Office, Jagadamba and R.K. Beach, Visakhapatnam.**

A collector, a database and a dashboard for the city bus routes that start at Old Head Post
Office and use the Poorna Market – Old Post Office corridor: 5, 5S, 5V, 6D, 25E, 25P, 48A, 52D,
52V/G, 60, 60C, 60H, APSRTC and Apsrtc. Since 24 December 2026 it also covers every other timetabled
route that calls at Jagadamba (29 more numbers, 40 timetable routes), and since 27 December the one route that
calls at R.K. Beach but not at Jagadamba (G035, to Waltair Depot). Once a minute it records where each of their buses is,
how fast it moves and how late it is, and pools the readings by route. Leave it running for a
month, and the heat maps show which routes are most stressed in the corridor, by hour and by day.
Everything is by route: individual buses are not shown, and every other route is left out.

![dashboard](docs/dashboard.png)

## The dashboard website

**https://peanukeeves.github.io/vizag_pedestrianised/**: share this link; anyone can open it, nothing to install.

It refreshes on its own. Buses and road speeds update every 30 seconds, read by the browser straight
from the APSRTC GTFS-Realtime feeds and the reclaim.city traffic API (both allow this). The heat tables
use everything the GitHub Actions collector has gathered, rebuilt about every 10 minutes and pushed to the
`site-data` branch. The date, day, hour and direction filters and the CSV downloads need the
local version below, which has a server.

How it is published: `.github/workflows/pages.yml` runs `make_site.py` whenever the page changes and
pushes the result to the `gh-pages` branch. **One-time setup:** in the repository's Settings → Pages,
set *Source* to *Deploy from a branch*, branch `gh-pages`, folder `/ (root)`, and save.

## Quick start (one command)

```bash
git clone https://github.com/peanukeeves/vizag_pedestrianised.git
cd vizag_pedestrianised
python start.py
```

`start.py` installs the dependency, downloads the latest collected data, builds the database,
starts the dashboard and opens your browser. Run it again any time to refresh the data.
Options: `--offline` (skip the download), `--no-browser`, `--port N`.

## What you get

| | |
|---|---|
| **Live map, by route** | The routes as lines along the roads (OpenStreetMap route relations where OSM has them), with their stops, coloured by route or by live stress. The routes are grouped into colour sections: five by the way they leave Old Head Post Office (west to Pendurthi; north-west to Simhachalam, Dabbanda and Madhavadhara; north via RTC Complex; far north via Zoo Park; east via Jagadamba), and three for the other Jagadamba and R.K. Beach routes by where they go: one hue per section, its routes in shades of it, and each section can be hidden on the map. Only lines that start or end at Old Head Post Office, or call at Jagadamba or R.K. Beach, are drawn. Click a line or a route anywhere on the page (or pick one in the **Route** filter) for the route card: the route number with its origin and terminal stops, how many buses are running on it now, its live stress, what has been collected for it, where its line comes from, and its stops. Beside the map, all routes section by section, most stressed first within each, with buses running and live stress for each route and each section. Road speeds over the last hour (off by default) and a red heat-grid layer from your collected data. |
| **Boundaries** | Outlines for reference: GVMC's 120 wards (shown from the start; point at one for its number), and, when ticked, the city limit and the Assembly constituencies. See [Things to know about the data](#things-to-know-about-the-data). |
| **Which routes are most stressed** | Routes (or direction) down the side, the 24 hours across. Coloured by stress index, speed, crawling share, delay or bus trips seen. Choosing a route anywhere on the page highlights it here and shows it day by day below; locally the heat grid also narrows to it. |
| **Routes** | The routes, with buses running now, live stress, stress over everything collected, trips a day, where the map line comes from and readings collected. Each route keeps one colour on the map and in every table; click one to show it. |
| **Area** | The collected tables look at the Poorna Market – Old Post Office corridor, at Jagadamba (readings within 500 m of its stop), or at Pandurangaswamy Temple Road (within 650 m of the R.K. Beach stop), each judged against that area's own free-flow speed. No bus uses that road: the stop is the one for its Beach Road end, though buses stop about 580 m from it, not the 45 m the timetable gives, hence the wider circle (`AREAS` in `vizbus/config.py`). Most of the Jagadamba routes never enter the corridor. Directions there are towards or away from the stop, by the bus's movement since its previous fix; under 25 m counts as neither. |
| **Day by day** | Dates down, hours across, for the whole corridor or the row you clicked. |
| **7-day baseline** | The traffic API's own typical speed for each corridor road at each hour, over the last 7 days. It works from the first minute, before you have collected anything. |
| **Database** | One SQLite file (`data/vizag_bus.sqlite`) that you can open in Python, DB Browser for SQLite, QGIS, Excel (via CSV) and other tools. |

## Collecting the data

Two ways to run the collector. Pick one; the dashboard and analysis work the same on either.

### A. GitHub Actions: no computer of your own needed

`.github/workflows/collect.yml` polls the feeds once a minute from GitHub's servers and
saves the results to the **`data`** branch of this repository. In a public repository
Actions minutes are free.

- **It starts by itself** when the workflow file is pushed to `main`, then a new run is
  queued every 5 hours. A run lasts 5 h 25 min, and a queued run waits for the current
  one to finish, so there is no gap. GitHub keeps one run waiting, so you will see some
  runs marked "cancelled": that is normal.
- **It stops by itself** at 00:00 IST on Mon 11 Jan 2027: a month of data (the evening of Thu 10 Dec 2026, when it began, then every day to Sun 10 Jan).
  To collect for longer, change `COLLECT_UNTIL` in the workflow.
- **Every 10 minutes it commits** a few small gzipped CSV files (about 13 MB a day, so about
  400 MB for the month). A job that is cancelled or crashes loses at most 10 minutes.
- **To start or test it by hand:** Actions tab, "Collect Vizag bus data", Run workflow.
  Enter `5` for a 5-minute test.

**Check that it works.** Open the `data` branch: `status.json` shows when the collector last
pushed and how many polls succeeded, and new files appear under `raw/<date>/` every 10 minutes.
In the Actions tab the run should be green and still going after the first minute. If a run
fails with "maps.reclaim.city is not reachable from this runner", GitHub's servers are being
refused by the feed host; run it on your own machine instead (option B).

**Use the data.** From a clone of this repository (`main`), download the `data` branch (a clone,
or "Download ZIP"), load it into SQLite and start the dashboard:

```bash
pip install -r requirements.txt
git clone --depth 1 --branch data https://github.com/peanukeeves/vizag_pedestrianised.git data/shards
python build_db.py data/shards      # timetable + roads + every shard into data/vizag_bus.sqlite
python server.py                    # open http://127.0.0.1:8765
```

Later, to pick up what was collected since:

```bash
git -C data/shards pull
python build_db.py data/shards      # loads only the new files
```

Notes: scheduled runs can start late when GitHub is busy (the queue covers this). If you make the
repository private, the free allowance on a free GitHub account (2,000 minutes a month) lasts about a day and a
half of collecting. The collector's User-Agent is generic on purpose; set `VIZBUS_USER_AGENT` to
add your own contact details.

### B. On your own machine

Python 3.9 or newer. The machine must stay on and online for the whole week; a laptop that
sleeps leaves gaps, which show as empty cells.

```bash
pip install -r requirements.txt
python setup_static.py          # timetable, road segments, corridor.geojson (once)
python collector.py --hours 744 # collects into data/vizag_bus.sqlite, stops after a month (31 days)
python server.py                # in a second terminal; open http://127.0.0.1:8765
```

`setup_static.py` downloads `apsrtc.zip` from the India_GTFS repository. If you already have a
clone (`gh repo clone reclaimchennai/India_GTFS`), point at it instead:
`python setup_static.py --gtfs India_GTFS/andhra-pradesh/apsrtc.zip`.

Stopping and restarting is safe: rows are keyed by bus and GPS time and never counted twice.
Detached from the terminal on Linux or macOS: `nohup python collector.py --hours 168 > data/collector.log 2>&1 &`.
On Linux a systemd service with `Restart=always` also works; on Windows use Task Scheduler and
set the power plan to never sleep.

**Cost of running.** About 0.7 GB of downloads a day, and the database grows by about 30–40 MB
a day. To save data, raise the `POLL_*` intervals in `vizbus/config.py`.

## What is collected

| Source | How often | What it gives |
|---|---|---|
| `maps.reclaim.city/apsrtc/live/vehicles.json` | 60 s | APSRTC bus positions; only buses on one of the routes covered are kept: position, speed since the previous GPS fix, route, trip |
| `maps.reclaim.city/apsrtc/rt/trip_updates.pb` | 3 min | Delay against the timetable, next stop |
| `maps.reclaim.city/apsrtc/rt/vehicle_positions.pb` | 5 min | GTFS-Realtime positions; stored instead of vehicles.json if that fails for over 3 minutes |
| `api.reclaim.city/traffic/v1/andhra-pradesh/speeds` | 5 min | Median bus speed over the last hour on each stop-to-stop road in the city, its typical speed and free-flow speed |
| `api.reclaim.city/traffic/v1/andhra-pradesh` | 5 min | City-wide median bus speed |
| `India_GTFS/andhra-pradesh/apsrtc.zip` | once | Routes, trips, stops and route shapes, so a live bus maps to its route and its line on the map |

Only buses on the routes covered, inside greater Visakhapatnam, are stored (box in `vizbus/config.py`), and only
road speeds on the roads those routes use. Docs for
every source: <https://api.reclaim.city/docs/>.

### Tables

- `bus_obs`: one row per bus per GPS fix, on the routes covered only. Columns: route, position, speed, delay, `in_corridor`, `corridor_dir` (heading to Old Post Office or Poorna Market), `at_terminus`, and the heat-grid `cell`. A bus's registration and trip are erased once it has been quiet for 12 hours (see below).
- `segment_obs`: road speeds from the traffic API every 5 minutes.
- `city_speed`: city-wide median bus speed.
- `polls`: every request, its result and its size, so gaps in collection are visible.
- Reference tables: `routes`, `trips`, `stops`, `segments` (road geometry and 7-day hourly profile), `route_segments`.

Example: the median speed of each route in the corridor at 6–7 pm IST.

```sql
SELECT route_code, COUNT(*) fixes, AVG(speed_kmph) mean_kmph
FROM bus_obs
WHERE in_corridor = 1 AND at_terminus = 0
  AND CAST(((fix_ts + 19800) % 86400) / 3600 AS INTEGER) = 18
GROUP BY route_code ORDER BY mean_kmph;
```

## The stress index

For each route (or direction) and hour, from the fixes of all its buses inside the corridor:

```
stress = 100 × (0.5 × slowdown + 0.3 × crawling share + 0.2 × lateness)
```

- **slowdown** = 1 − median speed ÷ the corridor's free-flow speed. Free flow is the 90th
  percentile of the corridor's hourly median speeds, the traffic API's own definition. Until
  6 hours are collected, the API's 7-day free-flow speed is used instead.
- **crawling share** = share of fixes slower than 5 km/h: stuck in traffic, or a long dwell.
- **lateness** = median delay against the timetable ÷ 30 minutes, capped at 1.

If no delay is known, the other two weights are scaled up to sum to 1. The weights, the
5 km/h threshold and the 30-minute cap are in `vizbus/config.py`. The dashboard also
shows each part on its own (speed, crawling, delay), so you need not trust the blend.

## Parked buses

A parked bus keeps reporting 0 km/h, which would read as a jam. `vizbus/parking.py` leaves a reading
out of every stress figure when either:

1. it is within 80 m of the centre of the bus bay beside Old Head Post Office (about 225 m from the
   stop, so the 150 m terminus rule misses it) or of Waltair Depot. In both, at least 80% of readings
   are below 5 km/h: buses stand there and do not drive through; or
2. it touches a **stay of 10 minutes or more within 60 m of one spot**. All of the stay is left out,
   with the reading on arrival and the first after leaving, whose speeds include time spent standing.

A bus in traffic is one that moves: 60 m in 10 minutes is 0.4 km/h, slower than a jam creeps. The
live figures in the browser use the same rule and settings; there a stop only becomes parked once
it has lasted 10 minutes, so a bus that has just parked can still raise the live figure until then.
The collector publishes the stays still going on, so a page just opened knows how long a bus has stood.
No reading is deleted. The thresholds are in `vizbus/config.py`. To check the rule yourself:

```bash
python parking_report.py                 # stress of each route with and without parked buses
python parking_report.py --csv stays.csv # every stay left out: route, place, start, minutes, map link
```

## Changing the highlighted area

`corridor.geojson` holds the corridor: the 8 stop-to-stop roads between Poorna Market,
Town Kotha Road and Old Head Post Office, each counting fixes within 45 m. Edit it on
<https://geojson.io>: add or remove lines, change `buffer_m`, or draw a Polygon (anything
inside counts). Then re-tag what you have already collected:

```bash
python collector.py --reclassify
```

The collector picks up the new corridor the next time it starts.

## Analysis from the command line

```bash
python analyze.py                                   # coverage + most stressed routes
python analyze.py --group direction                 # by direction along the corridor
python analyze.py --days weekdays --hour-from 8 --hour-to 11
python analyze.py --direction "Old Post Office"
python analyze.py --csv out/                        # CSVs for Excel / QGIS
```

## Time lost beside the Jagadamba lane

Buses report about 400 m apart, so the speed between two readings blurs a short delay. `lane_delay.py`
counts seconds instead: each reading stands for half the gap before it and half the gap after it, and the
seconds inside a stretch are divided by the buses that drove through it. It measures 200 m of Town Kotha
Road, from 50 m before the lane's mouth to 150 m after it, against the 200 m either side, for each
direction on its own. The 95% ranges come from redrawing whole days.

```bash
python lane_delay.py                     # early morning against the evening
python lane_delay.py --profile --hours   # every 50 m, and hour by hour
python lane_delay.py --check             # the same method on simulated buses whose times are known
```

On the data to 1 January 2027, southbound buses (the side of the road the lane is on) took 53 seconds
over those 200 m at 6-9 AM and 108 seconds at 5-9 PM. About 31 of the 55 extra seconds (17 to 42) are
over and above what the road either side shows. Limits: it is an average over 14 routes, with bus stop
time included; on simulated buses it reads about 7% high; it shows where time is lost, not why.

## Keeping the data to the routes covered

`prune_data.py` applies two rules, to the database and (with `--shards`) to a checkout of the
`data` branch:

1. Readings from buses on any other route, and road speeds on roads none of them use,
   are deleted.
2. A bus that has not reported for more than 12 hours is forgotten: its registration and trip
   id are erased from every reading it sent, and its id is replaced by an anonymous token. The
   readings themselves stay, as route data (route, time, place, speed, delay), so route
   stress history is kept.

```bash
python prune_data.py                       # data/vizag_bus.sqlite
python prune_data.py --shards data/shards  # also rewrite the shard files (then commit and push them)
python prune_data.py --hours 24            # a different cut-off
```

It runs by itself: the GitHub Actions collector prunes the `data` branch every hour before it
pushes, and `build_db.py` prunes the database after loading new shards. Readings in older
commits of the `data` branch's history are not rewritten.

## Things to know about the data

- **Speed includes stops.** A bus reports a GPS fix every 1–4 minutes. Speed is the distance
  since its previous fix divided by the time, so it includes stops and signals: what a rider
  experiences. A fix with no previous fix has no speed.
- **Terminus layovers are left out.** Many corridor routes start and end at Old Head Post
  Office. Fixes within 150 m of a trip's first or last stop are left out of the stress figures.
  For buses not in the timetable, the radius applies around any major terminus.
- **Parked buses are left out.** See "Parked buses" below.
- **Route versus duty code.** The code inside a live bus id (e.g. `M010`) is a duty/schedule
  code. The timetable maps it to the route the bus runs (e.g. `A011`). A bus on a trip the
  timetable doesn't list cannot be put on a route, so it is left out.
- **Public route numbers.** The timetable only has APSRTC's internal codes (`A011`, `A232` …).
  The routes that serve Old Head Post Office go by their public numbers instead, the ones on
  the buses and on Google Maps' "Old Head Post Office" stop: 5, 5S, 5V, 6D, 25E, 25P, 48A,
  52D, 52V/G, 60, 60C, 60H, APSRTC and Apsrtc. Each was matched by departure time (Google's departures from
  the stop leave at the same minutes, to the same places, as the timetable's trips), e.g.
  `A011` is 52D to Ravindranagar and `A232` is 60C to Arilova Colony. Where one number covers
  two timetable routes (60 to Simhachalam and to Simhachalam Depot; 52V/G to Sagarnagar and to
  Gollala Endada), they show as one route with both destinations. The list, with sources, is
  in `vizbus/routenames.py`. The other Jagadamba routes use a published number where a published route
  list gives one for the same way between the same ends, or ends one stop apart (99, 28, 28A, 28A/D, 28H,
  28P, 28Z/H, 68K, 10K, 25M, 25D/V, 1T, 63C, 66V), and otherwise keep the timetable code; they were
  not checked by departure time. Data collected before the rename is relabelled when it is loaded.
  Google lists two routes there with no number, as "APSRTC" and "Apsrtc": `GC21` (to
  Venkojipalem and RTC Complex) and `CH01` (to Waltair Depot), matched the same way.
- **Route lines.** The timetable gives each route only 6–30 timing points, so a line drawn through
  them guesses the roads in between. `fit_route_lines.py` draws each direction from its own buses
  instead. All recorded positions of all buses, on one 15 m grid, show the roads buses use; a
  direction's most complete trips are traced along them; and the line kept is the one that best fits
  every recorded position of that direction ("cover" = share of positions within 60 m, "support" =
  share of the line within 400 m of a position; both are stored in `vizbus/route_lines.json`).
  An OpenStreetMap route relation (`fetch_osm_lines.py`, `vizbus/osm_lines.json`; see the
  [wiki page](https://wiki.openstreetmap.org/wiki/Visakhapatnam_APSRTC_Bus_Routes)) is used where it
  fits the buses as well: one direction each of 25P and 52D. The others were replaced on 24 Dec 2026
  because they missed their buses, e.g. 60H's covered 19–74% of the positions and its traces 90–95%.
  GH04, JN08 and 66V have under 40 recorded positions, so theirs lean on the timetable's points.

  The route card on the dashboard says which. OSM lines and map tiles © OpenStreetMap
  contributors, under the [Open Database License](https://www.openstreetmap.org/copyright).
- **Boundaries.** `make_boundaries.py` builds `web/boundaries.json`. The 120 wards are the lines of GVMC's
  own [map of the proposed wards](https://www.gvmc.gov.in/wss/image_uploads/prop120wrds.pdf) (17 May 2026), a
  vector PDF without coordinates; there is no published map data. It was placed by matching its roads to the
  buses' tracks: half the track points lie within 10 m of a road, 90% within 20 m. The final gazette of
  September 2026 may differ from the proposal in places. The constituencies are the 2008 ones. Published
  outlines (Local Government Directory, DataMeet) are wrong inside the city: they put MVP Colony, Maddilapalem
  and Kancharapalem in Bhimili. So inside the limit each is the previous 98 wards
  ([OpenCity](https://data.opencity.in/dataset/visakhapatnam-wards-map-2024), public domain) of its GVMC zone, by the
  [zones of January 2026](https://www.yovizag.com/visakhapatnam-gvmc-reorganised-zones-go-live-from-january-1/),
  [planned to match one constituency each](https://www.deccanchronicle.com/southern-states/andhra-pradesh/gvmc-to-reorganise-zones-for-better-administration-1905990);
  outside it, the Local Government Directory outline (CC0). A line can be out by part of a ward.
- **Stop position fix.** The timetable puts Old Head Post Office about 2.4 km south of where
  buses actually stop. The collector uses the traffic API's position, which comes from the
  buses themselves.
- **Unofficial feeds.** reclaim.city builds these feeds from APSRTC's public tracking. They are
  unofficial and keep their source's terms. Please keep the polling intervals polite, and credit
  reclaim.city.

## Tests

```bash
python -m pytest tests
```

The tests cover the corridor geometry, the stress index, the heat-map aggregates, the 14
routes and their lines (OpenStreetMap first), the pruning rules, and the shard export/import that carries the GitHub Actions data into SQLite.
