"""Trial: read rising businesses for a few known cases and others, print what comes out (no data saved)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import concalls as C  # noqa: E402
import rising  # noqa: E402

rising.FILE = C.DATA / "rising_trial.json"
lib = C.load_lib()
want = (os.environ.get("SCOUT_ONLY") or "500288,532725,543654,500493,541154,532978,540376").split(",")
latest = [c for c in C.latest_call_each(list(lib["calls"].values())) if c.get("summary") and str(c.get("code")) in want]
lib2 = {"calls": {str(i): c for i, c in enumerate(latest)}}
rising.step(lib2, limit=len(latest))
out = rising.for_site()
print(json.dumps(out, indent=1, ensure_ascii=False))
json.dump(out, open("scout.json", "w"), indent=1, ensure_ascii=False)
