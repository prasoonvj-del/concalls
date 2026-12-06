"""Website self-check, run by every update after the site is built (.github/workflows/daily.yml).

Opens the main pages in a real (headless) browser at tablet size on a slowed-down connection and records:
  - errors: JavaScript errors and "Something went wrong" messages, page by page
  - speed: how long the front page takes to show the brief and Week ahead, and how much it had to download first
    (measured compressed, as GitHub Pages sends it)
  - size: the biggest data files, so growth is visible before it hurts
Results go to data/sitecheck.json (last 60 checks) and appear on More -> System status.
If the front page itself fails to show, it prints "publish=no": the workflow then keeps yesterday's working site
live instead of publishing a broken one. When a speed budget is broken three updates in a row, it opens one GitHub
issue (which emails the owner) describing what grew - a job for whoever maintains the code next.
"""
import gzip
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from functools import partial
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PUB, OUT = BASE / "public", BASE / "data" / "sitecheck.json"
PAGES = ["today", "markets", "sectors", "companies", "concalls", "analysis", "peers", "trackers", "tab/Tech", "settings"]
BUDGET = {"first_kb": 900, "brief_s": 6.0, "wah_s": 9.0, "file_kb": 1500}  # compressed KB, seconds at 3 Mbps
SEARCH_ONLY = {"cctext.js": 5000, "search.js": 2500}  # fetched only when you search: looser limits
NET = {"offline": False, "latency": 150, "downloadThroughput": 375_000, "uploadThroughput": 100_000}  # ~3 Mbps


class Gz(http.server.SimpleHTTPRequestHandler):
    """Serves files gzip-compressed, like GitHub Pages, so sizes and timings are realistic."""
    def log_message(self, *a):
        pass

    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.isfile(path):
            return super().send_head()
        body = gzip.compress(Path(path).read_bytes(), 6)
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        import io
        return io.BytesIO(body)


def serve():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8765), partial(Gz, directory=str(PUB)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def file_sizes():
    out = []
    for f in (PUB / "data").glob("*.js"):
        out.append((f.name, round(len(gzip.compress(f.read_bytes(), 6)) / 1024)))
    return sorted(out, key=lambda x: -x[1])[:10]


def check():
    from playwright.sync_api import sync_playwright
    res = {"at": time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 19800)), "pages": {}, "problems": []}
    with sync_playwright() as p:
        b = p.chromium.launch()
        # 1) the front page on a slow connection: what it downloads before the brief shows, and how long it takes
        ctx = b.new_context(viewport={"width": 1175, "height": 784}, has_touch=True, is_mobile=True)
        ctx.add_init_script("""new MutationObserver(() => {
            if (!window.__bp && document.querySelector('#bigp')) window.__bp = performance.now();
            const w = document.querySelector('#wah'); if (!window.__wa && w && w.children.length) window.__wa = performance.now();
          }).observe(document, {subtree: true, childList: true});""")
        pg = ctx.new_page()
        got = []
        pg.on("response", lambda r: got.append((time.time(), int(r.headers.get("content-length") or 0), r.url.split("/")[-1].split("?")[0])))
        ctx.new_cdp_session(pg).send("Network.emulateNetworkConditions", NET)
        t0 = time.time()
        pg.goto("http://127.0.0.1:8765/#today")
        pg.wait_for_timeout(20000)
        bp, wa = pg.evaluate("[window.__bp || null, window.__wa || null]")
        first = sum(n for t, n, _ in got if bp and (t - t0) * 1000 <= bp + 50)
        res["front"] = {"brief_s": round(bp / 1000, 1) if bp else None, "wah_s": round(wa / 1000, 1) if wa else None,
                        "first_kb": round(first / 1024), "files_before_brief": [u for t, _, u in got if bp and (t - t0) * 1000 <= bp + 50]}
        ctx.close()
        # 2) every main page at normal speed: does it show without errors?
        ctx = b.new_context(viewport={"width": 1175, "height": 784}, has_touch=True, is_mobile=True)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
        pg.goto("http://127.0.0.1:8765/#today")
        pg.wait_for_timeout(3000)
        for name in PAGES:
            errs.clear()
            t = time.time()
            pg.evaluate(f"location.hash = '#{name}'")
            pg.wait_for_timeout(2500)
            for _ in range(20):  # wait up to 10 s more for something to show
                if pg.evaluate("(document.querySelector('#view') || {}).innerText?.length > 200"):
                    break
                pg.wait_for_timeout(500)
            txt = pg.evaluate("(document.querySelector('#view') || {}).innerText || ''")
            bad = "Something went wrong" in txt
            res["pages"][name] = {"ok": not errs and not bad and len(txt) > 200, "secs": round(time.time() - t, 1),
                                  "errors": (errs[:3] + ([txt[:160]] if bad else []))}
        b.close()
    res["files"] = file_sizes()
    f, fr = res["front"], res
    keys = res["keys"] = []  # stable names of the problems, to spot the same one 3 updates running
    if not f["brief_s"]:
        fr["problems"].append("front page didn't show the brief"); keys.append("front-broken")
    if f["brief_s"] and f["brief_s"] > BUDGET["brief_s"]:
        fr["problems"].append(f"front page slow: brief after {f['brief_s']}s (budget {BUDGET['brief_s']}s)"); keys.append("front-slow")
    if f["first_kb"] > BUDGET["first_kb"]:
        fr["problems"].append(f"front page downloads {f['first_kb']} KB before the brief shows (budget {BUDGET['first_kb']} KB): "
                              + ", ".join(f["files_before_brief"][:8])); keys.append("front-heavy")
    if f["wah_s"] and f["wah_s"] > BUDGET["wah_s"]:
        fr["problems"].append(f"Week ahead after {f['wah_s']}s (budget {BUDGET['wah_s']}s)"); keys.append("wah-slow")
    for n, kb in res["files"]:
        if kb > SEARCH_ONLY.get(n, BUDGET["file_kb"]):
            fr["problems"].append(f"data/{n} is {kb} KB compressed (budget {SEARCH_ONLY.get(n, BUDGET['file_kb'])} KB)"); keys.append("file:" + n)
    for n, x in res["pages"].items():
        if not x["ok"]:
            fr["problems"].append(f"page '{n}' " + ("errors: " + "; ".join(x["errors"]) if x["errors"] else "showed nothing")); keys.append("page:" + n)
    return res


def report_issue(hist):
    """One GitHub issue when the same speed / error problem shows in 3 updates in a row (never duplicates)."""
    last = [set(h.get("keys", [])) for h in hist[-3:]]
    if len(last) < 3 or not (last[0] & last[1] & last[2]):
        return
    same = last[0] & last[1] & last[2]
    keep = [p for p, k in zip(hist[-1]["problems"], hist[-1]["keys"]) if k in same]
    title = "Website check: " + keep[0][:80]
    try:
        have = subprocess.run(["gh", "issue", "list", "--state", "open", "--search", "Website check in:title", "--json", "title"],
                              capture_output=True, text=True, timeout=60).stdout
        if "Website check" in have:
            return
        body = ("The automatic website check found the same problem in the last 3 updates:\n\n" + "\n".join(f"- {k}" for k in keep)
                + "\n\nBiggest data files (compressed KB): " + ", ".join(f"{n} {kb}" for n, kb in hist[-1].get("files", []))
                + "\n\nFor whoever maintains the code: see AGENTS.md (Speed). Close this issue once fixed.")
        subprocess.run(["gh", "issue", "create", "--title", title, "--body", body], timeout=60)
    except Exception as e:
        print(f"  (couldn't open an issue: {e})")


def main():
    if not (PUB / "index.html").exists():
        print("site check: no website built - skipped")
        return
    srv = serve()
    try:
        res = check()
    except Exception as e:
        print(f"site check couldn't run: {str(e)[:200]}")
        return
    finally:
        srv.shutdown()
    hist = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else []
    hist = (hist + [res])[-60:]
    OUT.write_text(json.dumps(hist, ensure_ascii=False), encoding="utf-8")
    f = res["front"]
    print(f"site check: brief {f['brief_s']}s, Week ahead {f['wah_s']}s, {f['first_kb']} KB before the brief; "
          f"pages ok {sum(x['ok'] for x in res['pages'].values())}/{len(res['pages'])}")
    for p in res["problems"]:
        print("  !! " + p)
    report_issue(hist)
    broken = not f["brief_s"] or not res["pages"].get("today", {}).get("ok")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as fh:
        fh.write(f"publish={'no' if broken else 'yes'}\n")
    if broken:
        print("!! the front page is broken in this build - keeping the site that's live now")


if __name__ == "__main__":
    sys.exit(main())
