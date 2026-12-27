#!/usr/bin/env python3
"""Collect for a fixed time inside a GitHub Actions job, and keep the data in git.

Runs the same collector as collector.py, on a fresh database in the runner's temp
folder. Every few minutes the new rows are written as gzipped CSV shards into a
checkout of the `data` branch and pushed, so a crash or cancelled run loses at most
that many minutes. See .github/workflows/collect.yml.

    python ci_collect.py --minutes 325 --until 2027-01-11T00:00:00+05:30 --out data-branch
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vizbus import config, db, prune, sitedata, static
from vizbus.collector import Collector, ist
from vizbus.export import ShardWriter, load_shards
from vizbus.geo import Corridor

UTC = timezone.utc
FAIL_FAST_AFTER_S = 600  # no successful bus poll after this long: the feeds are unreachable
PRUNE_EVERY_S = 3600     # how often the data branch is pruned (vizbus/prune.py)


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)


def publish(repo, branch, message, log):
    """Commit whatever changed in the data checkout and push it, retrying if
    another push got in first. Unpushed commits are retried at the next export."""
    git(repo, "add", "-A")
    if git(repo, "diff", "--cached", "--quiet").returncode == 0:
        return True
    r = git(repo, "commit", "-q", "-m", message)
    if r.returncode:
        log(f"git commit failed: {r.stderr.strip()[:300]}")
        return False
    for attempt in range(5):
        r = git(repo, "push", "-q", "origin", f"HEAD:{branch}")
        if r.returncode == 0:
            return True
        log(f"git push failed (try {attempt + 1}): {r.stderr.strip()[:300]}")
        git(repo, "pull", "--rebase", "-q", "origin", branch)
        time.sleep(3 * (attempt + 1))
    return False


ROADS_FILE = "roads.json.gz"       # on the data branch: every road the traffic API has listed so far
REBUILD_ROADS_S = 3600             # when it lists new ones, redo the roads and lines at most this often

REFERENCE_TABLES = ("meta", "routes", "trips", "stops", "segments", "route_segments", "route_shapes",
                    "trip_shapes")


class SiteBuilder:
    """Keeps a second database holding every shard collected so far (all runs, not just this
    one), and from it rebuilds the Pages site's JSON files and force-pushes them to the
    site-data branch. Failures are logged and never stop the collection."""

    def __init__(self, run_db, out, branch, push, log):
        self.run_db, self.out, self.branch, self.push, self.log = Path(run_db), Path(out), branch, push, log
        work = Path(tempfile.mkdtemp(prefix="vizbus-site-"))
        self.conn = db.connect(work / "site.sqlite")
        self.files = work / "site"

    def update(self):
        t0 = time.time()
        try:
            c = self.conn
            c.execute("ATTACH DATABASE ? AS src", (str(self.run_db),))
            try:
                for t in REFERENCE_TABLES:   # timetable, roads and their 7-day profiles (refreshed by the collector)
                    c.execute(f"DELETE FROM main.{t}")
                    c.execute(f"INSERT INTO main.{t} SELECT * FROM src.{t}")
                c.commit()
            finally:
                c.execute("DETACH DATABASE src")
            if (self.out / "raw").is_dir():
                load_shards(c, self.out, log=lambda m: None)
            sizes = sitedata.build(c, self.files)
            ok, err = True, ""
            if self.push:
                ok, err = sitedata.push_branch(self.out, self.files, self.branch, f"Site data to {ist(int(time.time()))} IST")
            self.log(f"{ist(int(time.time()))}  site data: {sum(sizes.values()) / 1024:.0f} KB in {time.time() - t0:.1f} s; "
                     f"push {'ok' if ok else 'FAILED: ' + err[:200]}")
            return ok
        except Exception as e:  # never let the site stop the collection
            self.log(f"site data failed: {type(e).__name__}: {e}")
            return False


def poll_counts(conn):
    rows = conn.execute("SELECT source, SUM(ok), COUNT(*) FROM polls GROUP BY source").fetchall()
    return {r[0]: {"ok": r[1] or 0, "tries": r[2]} for r in rows}


def write_status(out, writer, conn, started, deadline, last_push_ok):
    env = os.environ
    run_url = None
    if env.get("GITHUB_RUN_ID") and env.get("GITHUB_REPOSITORY"):
        run_url = f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    now = datetime.now(UTC)
    status = {
        "updated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_ist": ist(int(now.timestamp())),
        "run": {"url": run_url, "started_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "stops_utc": deadline.strftime("%Y-%m-%dT%H:%M:%SZ")},
        "rows_this_run": writer.total,
        "polls_this_run": poll_counts(conn),
        "previous_push_ok": last_push_ok,
    }
    (Path(out) / "status.json").write_text(json.dumps(status, indent=1) + "\n", encoding="utf-8")


def set_up(build, deadline, log, sleep=time.sleep, now=lambda: datetime.now(UTC)):
    """Load the timetable and roads; nothing can be collected without them. When a source is down, keep
    trying for as long as this run lasts (on 26 Dec 2026 three runs gave up after 4 minutes, and with the next
    run hours away most of the day was lost)."""
    attempt = 0
    while True:
        attempt += 1
        try:
            return build()
        except (Exception, SystemExit) as e:  # SystemExit from a failed download
            wait = 20 if attempt < 3 else 300
            log(f"setup failed (try {attempt}): {e}")
            if now() + timedelta(seconds=wait) >= deadline:
                sys.exit(1)
            sleep(wait)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=float, default=325, help="how long to collect")
    ap.add_argument("--until", help="never collect past this moment (ISO 8601 with offset); "
                                    "if it has already passed, exit at once")
    ap.add_argument("--out", required=True, help="checkout of the data branch")
    ap.add_argument("--branch", default="data")
    ap.add_argument("--site-branch", default="site-data", help="branch for the Pages site's JSON files")
    ap.add_argument("--export-every", type=float, default=10, help="minutes between commits")
    ap.add_argument("--db", help="scratch database (default: a temp file)")
    ap.add_argument("--no-push", action="store_true", help="write shards but do not commit or push")
    a = ap.parse_args()
    log = lambda m: print(m, flush=True)

    started = datetime.now(UTC)
    deadline = started + timedelta(minutes=a.minutes)
    if a.until:
        until = datetime.fromisoformat(a.until)
        if until.tzinfo is None:
            sys.exit("--until needs a UTC offset, e.g. 2027-01-11T00:00:00+05:30")
        if started >= until:
            log(f"The collection window ended at {a.until}. Nothing to do.")
            return
        deadline = min(deadline, until.astimezone(UTC))
    out = Path(a.out)
    if not (out / ".git").exists() and not a.no_push:
        sys.exit(f"{out} is not a git checkout of the data branch")

    db_path = Path(a.db) if a.db else Path(tempfile.mkdtemp(prefix="vizbus-")) / "run.sqlite"
    if db_path.exists():
        db_path.unlink()
    conn = db.connect(db_path)
    set_up(lambda: static.build(conn, None, False, log, roads_path=out / ROADS_FILE), deadline, log)
    corridor = Corridor.load(config.CORRIDOR_PATH, config.CORRIDOR_BUFFER_M)
    collector = Collector(conn, corridor, log=log)
    writer = ShardWriter(conn, out)
    site = SiteBuilder(db_path, out, a.site_branch, not a.no_push, log)
    site.update()   # the site's data covers every earlier run from the first minute

    stop = {"now": False}
    for sig in (signal.SIGINT, signal.SIGTERM):  # a cancelled job still saves what it has
        signal.signal(sig, lambda *_: stop.update(now=True))

    log(f"Collecting until {deadline:%Y-%m-%d %H:%M:%S} UTC ({ist(int(deadline.timestamp()))} IST), "
        f"committing every {a.export_every:g} min")
    next_export = time.time() + a.export_every * 60
    last_push_ok, failed_reason = True, None

    last_prune, last_roads = 0.0, time.time()

    def export(final=False):
        nonlocal last_push_ok, last_prune, last_roads
        if collector.new_roads and not final and time.time() - last_roads >= REBUILD_ROADS_S:
            last_roads = time.time()
            try:                        # a run that began at night picks up the day's roads
                static.build(conn, None, False, log, roads_path=out / ROADS_FILE)
                collector.load_reference()
            except BaseException as e:  # SystemExit from a failed download too
                conn.rollback()
                log(f"road refresh failed: {type(e).__name__}: {e}")
        wrote = writer.export()
        if time.time() - last_prune >= PRUNE_EVERY_S or final:
            # Routes covered only; buses quiet for 12 hours forgotten (their readings kept). Road speeds are
            # left alone: only roads of these routes are ever stored, and a night's road list is incomplete.
            try:
                got = prune.prune_shards(out, None, log=lambda m: None)
                last_prune = time.time()
                log(f"{ist(int(time.time()))}  pruned the data branch: {got}")
            except Exception as e:  # never let it stop the collection
                log(f"prune failed: {type(e).__name__}: {e}")
        if a.no_push:
            write_status(out, writer, conn, started, deadline, None)
            return
        write_status(out, writer, conn, started, deadline, last_push_ok)
        msg = f"{'Final d' if final else 'D'}ata to {ist(int(time.time()))} IST: " + \
              (", ".join(f"{n} {t}" for t, n in wrote.items()) or "no new rows")
        last_push_ok = publish(out, a.branch, msg, log)
        site.update()
        log(f"{ist(int(time.time()))}  exported {sum(wrote.values())} rows; push {'ok' if last_push_ok else 'FAILED (will retry)'}")

    while not stop["now"] and time.time() < deadline.timestamp():
        pause = collector.step()
        if time.time() >= next_export:
            export()
            next_export = time.time() + a.export_every * 60
        ok = poll_counts(conn).get("vehicles.json", {}).get("ok", 0)
        if not ok and time.time() - started.timestamp() > FAIL_FAST_AFTER_S:
            failed_reason = ("no successful poll of vehicles.json in the first "
                             f"{FAIL_FAST_AFTER_S / 60:g} minutes: maps.reclaim.city is not reachable from this runner")
            break
        end = min(deadline.timestamp(), time.time() + pause)
        while not stop["now"] and time.time() < end:
            time.sleep(min(1.0, end - time.time()))
    export(final=True)
    if failed_reason:
        log(f"ERROR: {failed_reason}")
        sys.exit(1)
    log("Done." if not stop["now"] else "Stopped early (cancelled); data saved.")


if __name__ == "__main__":
    main()
