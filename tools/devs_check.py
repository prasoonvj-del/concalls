"""Trial: 3- and 6-month price moves for the Developments log (prints, saves nothing)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import highlights as H  # noqa: E402

d = json.loads((H.FILE).read_text(encoding="utf-8"))
keep = dict(list(d["log"].items())[:8])
d["log"] = keep
H._log_prices(d, H.today_ist())
print("Nifty:", d["nifty_r"])
for e in d["log"].values():
    print(f"{e['name'][:45]:45} 6M {e.get('r6')}  3M {e.get('r3')}  since {e.get('chg')}  |",
          "; ".join(f"{c['name'][:18]} {c.get('r6')}/{c.get('r3')}" for c in e["cos"][:4]))
Path("scout.json").write_text(json.dumps(d["log"], ensure_ascii=False)[:20000], encoding="utf-8")
