"""Run the week-ahead clean-up on the live tracker data and print the result."""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import trackers as T  # noqa: E402

data = json.loads(T.TRACK_FILE.read_text(encoding="utf-8"))
today = dt.datetime.now(T.IST).strftime("%Y-%m-%d")
T.clean_events(data, {}, today)
for e in data["events_clean"]:
    print(f"{e['when']} {e['kind']:12} {e['what'][:70]:70} | {e['impact'][:45]} (from {e['n']})")
Path("scout.json").write_text(json.dumps(data["events_clean"], ensure_ascii=False, indent=1), encoding="utf-8")
