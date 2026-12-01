"""Run the decisions clean-up on the live tracker data and print the result."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import trackers as T  # noqa: E402

data = json.loads(T.TRACK_FILE.read_text(encoding="utf-8"))
T.clean_policy(data, {})
for r in data["policy_clean"]:
    print(f"{r['date']} {r['status']:8} {r['body'][:12]:12} {r['what'][:80]:80} (from {r['n']})")
Path("scout.json").write_text(json.dumps(data["policy_clean"], ensure_ascii=False, indent=1), encoding="utf-8")
