# vizag_pedestrianised

**Bus stress on the Poorna Market – Old Post Office corridor, Visakhapatnam.**

A collector, a database and a dashboard for the city buses on the Poorna Market –
Old Post Office corridor in Visakhapatnam. It records every APSRTC bus in the city
once a minute: where it is, how fast it moves, what kind of bus it is, which route
it runs and how late it is. Leave it running for a month, and the heat maps show
which buses are most stressed in the corridor, by hour and by day.

![dashboard](docs/dashboard.png)

## The dashboard website

**https://peanukeeves.github.io/vizag_pedestrianised/**: share this link; anyone can open it, nothing to install.

It refreshes on its own. Buses and road speeds update every 30 seconds, read by the browser straight
from the APSRTC GTFS-Realtime feeds and the reclaim.city traffic API (both allow this). The heat tables
use everything the GitHub Actions collector has gathered, rebuilt about every 10 minutes and pushed to the
`site-data` branch. The date, day, hour, direction and bus-type filters and the CSV downloads need the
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
| **Live map, by route** | The routes through the corridor as solid lines along the roads in each route's colour, with their stops, and the buses on them as dots (or coloured by speed: darker = slower). Click a line, a bus, or a route anywhere on the page (or pick one in the **Route** filter) for the route card: the route number with its origin and terminal stops, the buses running on it now, and its live stress, then its bus IDs and stops. Beside the map, **Routes running now** lists every route with buses out, with bus count and live stress (corridor routes, or all routes in the city). Road speeds over the last hour (off by default) and a red heat-grid layer from your collected data. |
| **Every bus, sorted into routes** | Every bus running now, grouped under its route: bus ID (registration), type, depot, speed, delay, where it is heading and whether it is in the corridor. |
| **Which routes are most stressed** | Routes (or bus type, depot, direction) down the side, the 24 hours across. Coloured by stress index, speed, crawling share, delay or buses seen. Choosing a route anywhere on the page highlights it here and shows it day by day below; locally the heat grid also narrows to it. |
| **Routes** | The timetabled routes that use the corridor, with buses running now, live stress, stress over everything collected, trips a day and fixes collected. Each route keeps one colour on the map and in every table; click one to show it. |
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
| `maps.reclaim.city/apsrtc/live/vehicles.json` | 60 s | Every APSRTC bus: position, speed since the previous GPS fix, bus type (City Ordinary, Metro Express, Green Metro AC …), depot, registration |
| `maps.reclaim.city/apsrtc/rt/trip_updates.pb` | 3 min | Delay against the timetable, next stop |
| `maps.reclaim.city/apsrtc/rt/vehicle_positions.pb` | 5 min | GTFS-Realtime positions; stored instead of vehicles.json if that fails for over 3 minutes |
| `api.reclaim.city/traffic/v1/andhra-pradesh/speeds` | 5 min | Median bus speed over the last hour on each stop-to-stop road in the city, its typical speed and free-flow speed |
| `api.reclaim.city/traffic/v1/andhra-pradesh` | 5 min | City-wide median bus speed |
| `India_GTFS/andhra-pradesh/apsrtc.zip` | once | Routes, trips, stops and route shapes, so a live bus maps to its route and its line on the map |

Only buses inside greater Visakhapatnam are stored (box in `vizbus/config.py`). Docs for
every source: <https://api.reclaim.city/docs/>.

### Tables

- `bus_obs`: one row per bus per GPS fix. Columns: route, bus type, depot, position, speed, delay, `in_corridor`, `corridor_dir` (heading to Old Post Office or Poorna Market), `at_terminus`, and the heat-grid `cell`.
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

For each group of buses and hour, from fixes inside the corridor:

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
python analyze.py --group service                   # by bus type
python analyze.py --group bus --top 30              # single buses (registration)
python analyze.py --days weekdays --hour-from 8 --hour-to 11
python analyze.py --direction "Old Post Office"
python analyze.py --csv out/                        # CSVs for Excel / QGIS
```

## Things to know about the data

- **Speed includes stops.** A bus reports a GPS fix every 1–4 minutes. Speed is the distance
  since its previous fix divided by the time, so it includes stops and signals: what a rider
  experiences. A fix with no previous fix has no speed.
- **Terminus layovers are left out.** Many corridor routes start and end at Old Head Post
  Office. Fixes within 150 m of a trip's first or last stop are left out of the stress figures.
  For buses not in the timetable, the radius applies around any major terminus.
- **Route versus duty code.** The code inside a live bus id (e.g. `M010`) is a duty/schedule
  code. The timetable maps it to the route the bus runs (e.g. `A011`). About 30% of Vizag buses,
  including most Green Metro AC electric buses, run trips the timetable doesn't list. They
  appear under their duty code, marked "not in timetable".
- **Public route numbers.** The timetable only has APSRTC's internal codes (`A011`, `A232` …).
  The routes that serve Old Head Post Office go by their public numbers instead, the ones on
  the buses and on Google Maps' "Old Head Post Office" stop: 5, 5S, 5V, 6D, 25E, 25P, 48A,
  52D, 52V/G, 60, 60C and 60H. Each was matched by departure time (Google's departures from
  the stop leave at the same minutes, to the same places, as the timetable's trips), e.g.
  `A011` is 52D to Ravindranagar and `A232` is 60C to Arilova Colony. Where one number covers
  two timetable routes (60 to Simhachalam and to Simhachalam Depot; 52V/G to Sagarnagar and to
  Gollala Endada), they show as one route with both destinations. The list, with sources, is
  in `vizbus/routenames.py`; data collected before the rename is relabelled when it is loaded.
  `CH01` (Waltair Depot) and `GC21` (Venkojipalem), which Google shows with no number, and
  routes that do not serve the stop keep their APSRTC code.
- **Route lines from the buses.** The timetable gives each route only 6–15 timing points, so a
  line drawn through them guesses the roads in between. The Old Head Post Office routes are
  drawn instead along the roads their own buses were seen driving: a well-covered trip in each
  direction, map-matched to OpenStreetMap with Valhalla (`fit_route_lines.py`, saved in
  `vizbus/route_lines.json`) and checked by eye against Google Maps' line for the same route.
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

The tests cover the corridor geometry, the stress index, the heat-map aggregates, the public
route numbers and traced lines, and the shard export/import that carries the GitHub Actions data into SQLite.
