"""Trial: today's Personal Finance section as the next update will write it (prints, saves nothing)."""
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import concalls as C  # noqa: E402
import news as N  # noqa: E402

d = json.loads(Path(sorted(glob.glob(str(C.DATA / "news" / "*.json")))[-1]).read_text(encoding="utf-8"))
st = [s for s in d["stories"] if s.get("cat") not in (None, "Not market-relevant")]
for s in st:
    s.setdefault("desc", ""); s.setdefault("outlets", 1)
pf = [s for s in st if s.get("cat") == "Personal Finance"]
have = {id(x) for x in pf}
extra = [x for x in st if id(x) not in have and N.PF_PRODUCT.search(x["title"] + " " + x["desc"][:300])]
pf += extra
kept = [x for x in pf if N.pf_indian(x)]
print(f"Personal Finance: {len(pf) - len(extra)} sorted here + {len(extra)} cross-listed -> {len(kept)} after the India filter")
print("cross-listed:", [x["title"][:70] for x in extra][:10])
print("dropped:", [x["title"][:60] for x in pf if x not in kept][:12])
head = N.PF_PROMPT.format(n=len(kept), hours=24)
text = N.ask_fitted(C.Pool(quality=True), head, [N.story_line(s) for s in kept[:250]], label="Personal Finance")
text = text[0] if isinstance(text, tuple) else text
print("=====\n" + N.clean_ai(N.drop_empty(text)) + "\n=====")
