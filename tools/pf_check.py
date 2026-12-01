"""Fetch the Personal Finance searches, write the page with PF_PROMPT and print it (a trial; changes nothing)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import concalls as C  # noqa: E402
import news as N  # noqa: E402

feeds = [f for f in N.google_feeds() if f["folder"] == "Google: Personal Finance"]
feeds.append({"url": "https://tradebrains.in/rss/categories/money/credit-card", "name": "Credit Card", "folder": "Trade Brains"})
res = N.collect(feeds, 48)
arts = res[0] if isinstance(res, tuple) else res
stories = N.group(arts)
print(f"\n{len(feeds)} searches, {len(arts)} articles, {len(stories)} stories")
for i, s in enumerate(stories):
    s["id"] = i
head = N.PF_PROMPT.format(n=len(stories), hours=48)
text = N.ask_fitted(C.Pool(quality=True), head, [N.story_line(s) for s in stories[:200]], label="Personal Finance")
text = text[0] if isinstance(text, tuple) else text
print(text)
Path("scout.json").write_text(text, encoding="utf-8")
