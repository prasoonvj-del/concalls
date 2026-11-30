"""Run the market price update and print each series' points and latest value."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import trackers as T  # noqa: E402

T.update_markets()
d = json.loads(T.MARKET_FILE.read_text(encoding="utf-8"))
for s in d["series"]:
    print(f"{s['group'][:18]:18} {s['name'][:38]:38} {len(s['pts']):4} {s['pts'][-1]}")
