"""Trial: delete flagged figure claims from 4 business sections (prints before/after, saves nothing)."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import backstory as B  # noqa: E402

store = B.load()
n = 0
for code, x in store.items():
    if n >= 4 or not isinstance(x, dict) or not any(re.search(r"\d", f) for f in x.get("check") or []):
        continue
    for part in ("biz", "html"):
        hits = [f for f in x["check"] if re.search(r"\d", f) and B._claim_in(f, x.get(part, ""))]
        if not hits:
            continue
        new, ok = B.remove_claims(x[part], hits)
        print(f"\n=== {x['company']} ({part}) removed={ok} len {len(x[part])} -> {len(new)}")
        for h in hits:
            print("  FLAG:", h[:160], "| still there:", B._claim_in(h, new))
        if ok:
            old_t = re.sub(r"<[^>]+>", " ", x[part]).split(". ")
            new_t = set(re.sub(r"<[^>]+>", " ", new).split(". "))
            for sent in old_t:
                if sent not in new_t:
                    print("  - before:", sent.strip()[:200])
    n += 1
