#!/usr/bin/env python3
"""Build the GitHub Pages version of the dashboard (no server needed).

    python make_site.py OUT_DIR [--repo OWNER/NAME] [--push gh-pages]

The page is the same dashboard as server.py's, plus web/pages.js, which answers its data calls in the
browser: live buses and road speeds straight from the reclaim.city feeds, and the collected data from
the JSON files that the GitHub Actions collector pushes to the site-data branch. The site refreshes on
its own. .github/workflows/pages.yml runs this on every change to the page and pushes to gh-pages.
"""
import argparse, os, re, shutil, subprocess
from pathlib import Path

from vizbus.sitedata import push_branch

HERE = Path(__file__).resolve().parent


def repo_slug():
    if os.environ.get("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=HERE, capture_output=True, text=True).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$", url) or re.search(r"/([^/]+/[^/.]+?)(?:\.git)?$", url)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--repo", help="OWNER/NAME whose site-data branch holds the collected data (default: this repo)")
    ap.add_argument("--data-branch", default="site-data")
    ap.add_argument("--data-url", help="read the collected data from here instead (for testing)")
    ap.add_argument("--push", metavar="BRANCH", help="commit the site as the whole of BRANCH and force-push it")
    a = ap.parse_args()
    repo = a.repo or repo_slug()
    data_url = a.data_url or f"https://raw.githubusercontent.com/{repo}/{a.data_branch}/"
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    web = HERE / "web"
    for f in ("style.css", "app.js", "pages.js", "boundaries.json"):
        shutil.copy(web / f, out / f)
    html = (web / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/web/style.css"', 'href="style.css"')
    html = html.replace('<script src="/web/app.js"></script>',
                        f'<script>window.PAGES = {{ data: "{data_url}" }};</script>\n'
                        '<script src="pages.js"></script>\n<script src="app.js"></script>')
    assert "pages.js" in html and 'href="style.css"' in html, "web/index.html changed: update make_site.py"
    (out / "index.html").write_text(html, encoding="utf-8")
    (out / ".nojekyll").write_text("")
    print(f"Site written to {out}; collected data from {data_url}")
    if a.push:
        ok, err = push_branch(HERE, out, a.push, "Dashboard site")
        print(f"pushed to {a.push}" if ok else f"push failed: {err}")
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
