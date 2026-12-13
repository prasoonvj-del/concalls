"""Trial: open today's one-outlet stories and read the publisher's date (nothing saved to the data branch)."""
import datetime as dt
import json
import os
import sys
import tempfile
import pathlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import concalls as C  # noqa: E402
import freshness as F  # noqa: E402

tmp = pathlib.Path(tempfile.mkdtemp())
F.CHECKED, F.REDATERS = tmp / "c.json", tmp / "r.json"
day = sorted(p.name for p in (C.DATA / "news").glob("2026-*.json"))[-1]
b = json.loads((C.DATA / "news" / day).read_text())
st = b["stories"] if isinstance(b["stories"], list) else list(b["stories"].values())
st = [dict(s, importance=s.get("imp", 0)) for s in st]
now = dt.datetime.now(dt.timezone.utc)
old = F.check(st, now, budget=150, limit=120)
chk = json.loads(F.CHECKED.read_text())
dated = sum(1 for v in chk.values() if v)
print(f"opened {len(chk)}, date found for {dated}, old {len(old)}")
out = {"day": day, "opened": len(chk), "dated": dated,
       "old": [s["title"] + " | " + s["sources"][0]["name"] + " | " + chk.get(s["sources"][0]["link"], "") for s in st if id(s) in old],
       "sample": list(chk.items())[:15]}
json.dump(out, open("scout.json", "w"), indent=1)
print(json.dumps(out, indent=1)[:4000])
