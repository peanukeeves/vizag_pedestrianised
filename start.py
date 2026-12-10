#!/usr/bin/env python3
"""One-command launcher for the dashboard.

    python start.py            # update data, rebuild the database, open the dashboard
    python start.py --offline  # skip the data download, use what is already here
    python start.py --no-browser

Steps: install the dependency, fetch/refresh the `data` branch into data/shards,
build the database from it, start the server and open the browser.
Stop with Ctrl+C.
"""
import argparse, shutil, subprocess, sys, threading, time, webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARDS = HERE / "data" / "shards"
REPO = "https://github.com/peanukeeves/vizag_pedestrianised.git"
PORT = 8765


def run(cmd, **kw):
    return subprocess.run(cmd, cwd=HERE, **kw)


def step(msg):
    print(f"\n==> {msg}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="do not download new data")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()

    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is needed.")

    step("Checking dependencies")
    try:
        import google.protobuf  # noqa: F401
        from google.transit import gtfs_realtime_pb2  # noqa: F401
    except ImportError:
        r = run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        if r.returncode:
            sys.exit("Could not install requirements. Try: pip install -r requirements.txt")

    if not a.offline:
        step("Getting the latest collected data")
        if not shutil.which("git"):
            sys.exit("Git is not installed (git-scm.com). Install it, or use --offline.")
        if (SHARDS / ".git").exists():
            ok = run(["git", "-C", str(SHARDS), "pull", "--ff-only", "-q"]).returncode == 0
            if not ok:
                print("Could not update; carrying on with the data already here.")
        else:
            SHARDS.parent.mkdir(exist_ok=True)
            r = run(["git", "clone", "-q", "--depth", "1", "--branch", "data", REPO, str(SHARDS)])
            if r.returncode:
                sys.exit("Could not download the data. Check your internet connection.")

    if not (SHARDS / "raw").exists():
        sys.exit(f"No data found in {SHARDS}. Run again without --offline.")

    step("Building the database")
    if run([sys.executable, "build_db.py", str(SHARDS)]).returncode:
        sys.exit("Database build failed (see the messages above).")

    url = f"http://127.0.0.1:{a.port}"
    step(f"Starting the dashboard at {url}  (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Timer(2.0, lambda: webbrowser.open(url)).start()
    try:
        run([sys.executable, "server.py", "--port", str(a.port)])
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
