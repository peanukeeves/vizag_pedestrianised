#!/usr/bin/env python3
"""Freeze the dashboard into a folder of static files that any web host can serve.

    python make_snapshot.py OUT_DIR

It starts the dashboard server briefly, saves what the dashboard asks for (live buses and road speeds as
they are right now, plus the collected data with default filters) as JSON, and writes a copy of the page
that reads those files instead of the server. The snapshot does not update by itself, its filters are
fixed, and it has no base map (remote map tiles are not allowed on some hosts); the road lines carry the map.
"""
import argparse, json, shutil, subprocess, sys, time, urllib.request, urllib.parse
from pathlib import Path

from vizbus import config

HERE = Path(__file__).resolve().parent
GROUPS = {"route": None, "service": None, "bus": 60, "depot": None, "direction": None}   # group -> row cap for day views
PARAM = {"route": "route", "service": "service", "bus": "bus", "depot": "depot", "direction": "direction"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--port", type=int, default=8781)
    a = ap.parse_args()
    out = Path(a.out); (out / "data").mkdir(parents=True, exist_ok=True)

    srv = subprocess.Popen([sys.executable, str(HERE / "server.py"), "--port", str(a.port)], cwd=HERE,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{a.port}"

    def get(path):
        with urllib.request.urlopen(base + path, timeout=90) as r:
            return json.load(r)

    try:
        for _ in range(40):
            try:
                get("/api/corridor"); break
            except Exception:
                time.sleep(0.5)
        files = {}
        for name, path in [("coverage", "/api/coverage"), ("corridor", "/api/corridor"), ("baseline", "/api/baseline"),
                           ("live", "/api/live"), ("live_roads", "/api/live/roads"), ("routes_geo", "/api/routes/geo")]:
            files[name] = get(path)
        b = config.VIZAG_BBOX
        files["grid"] = get("/api/heat/grid?bbox=" + ",".join(str(x) for x in b))
        groups, days = {}, {"all": get("/api/heat/days")}
        for g, cap in GROUPS.items():
            groups[g] = get("/api/heat/groups?group=" + g)
            for r in groups[g]["rows"][:cap]:
                if r["key"] is not None:
                    q = urllib.parse.urlencode({PARAM[g]: r["key"]})
                    days[f"{PARAM[g]}:{r['key']}"] = get("/api/heat/days?" + q)
        files["groups"], files["days"] = groups, days
        for name, doc in files.items():
            (out / "data" / f"{name}.json").write_text(json.dumps(doc, separators=(",", ":")))
        ts = files["live"]["fetched"]
    finally:
        srv.terminate(); srv.wait(timeout=10)

    web = HERE / "web"
    shutil.copy(web / "style.css", out / "style.css")
    shutil.copy(web / "app.js", out / "app.js")
    shutil.copy(HERE / "web" / "snapshot.js", out / "snapshot.js")
    cov = files["coverage"]
    html = (web / "index.html").read_text()
    html = html.replace('href="/web/style.css"', 'href="style.css"')
    html = html.replace('<script src="/web/app.js"></script>',
                        f'<script>window.SNAPSHOT_TS={int(ts)};</script>\n<script src="snapshot.js"></script>\n<script src="app.js"></script>')
    html = html.replace("</title>", "</title>\n<meta name=\"claude:search\" content=\"Interactive dashboard of bus congestion on the Poorna Market to Old Post Office corridor in Visakhapatnam. "
                        "Shows a live-style map of buses coloured by route or speed, a red heat board of which routes are most stressed by hour, day-by-day heat tables, "
                        "typical road speeds and a table of timetabled routes. A frozen snapshot of collected APSRTC data; a transit congestion heat map.\">", 1)
    (out / "index.html").write_text(html)
    print(f"Snapshot written to {out} ({cov.get('fixes', 0):,} fixes, {cov.get('days', 0)} day(s))")


if __name__ == "__main__":
    main()
