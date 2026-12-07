"""Trial: today's Economy & Policy brief written with the current SECTION_PROMPT (prints, saves nothing)."""
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import concalls as C  # noqa: E402
import news as N  # noqa: E402

f = sorted(glob.glob(str(C.DATA / "news" / "*.json")))[-1]
d = json.loads(Path(f).read_text(encoding="utf-8"))
import os
cat = os.environ.get("SCOUT_ONLY") or "Economy & Policy"
st = [s for s in d["stories"] if s.get("cat") == cat][:120]
for s in st:
    s.setdefault("desc", ""); s.setdefault("outlets", 1)
head = N.SECTION_PROMPT.format(cat=cat, n=len(st), hours=24)
text = N.ask_fitted(C.Pool(bulk=True), head, [N.story_line(s) for s in st], label=cat)
text = text[0] if isinstance(text, tuple) else text
body = N.drop_empty(N.clean_ai(text))
print("measured:", N.weak_brief(text, len(st)) or "fine", f"({len(st)} stories in)")
print("=====\n" + body + "\n=====")
