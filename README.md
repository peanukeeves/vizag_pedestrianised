# Data branch

Raw observations collected by the **Collect Vizag bus data** GitHub Actions workflow on `main`.
Nothing here is written by hand.

```
raw/<IST date>/<HHMMSS>_<table>.csv.gz    new rows, written every 10 minutes
status.json                               when the collector last pushed, and how its polls went
```

Tables: `bus_obs` (one row per bus per GPS fix), `segment_obs` (road speeds), `city_speed`, `polls`.
Times are Unix seconds; dates in folder names are IST.

Load it into SQLite with `build_db.py` on `main`; see the README there.
