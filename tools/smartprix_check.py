"""What does Smartprix publish? (prints, saves nothing)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news as N  # noqa: E402

tries = [("reviews feed", "https://www.smartprix.com/bytes/category/reviews/feed"),
         ("main feed", "https://www.smartprix.com/bytes/feed"),
         ("auto feed", "https://www.smartprix.com/bytes/category/auto/feed"),
         ("cars feed", "https://www.smartprix.com/bytes/category/cars/feed")]
for name, url in tries:
    try:
        arts, failed = N.collect([{"url": url, "name": "Smartprix " + name, "folder": "test"}], 24 * 21)
        print(f"\n== {name}: {len(arts)} items in 3 weeks {'(failed)' if failed else ''}")
        for a in arts[:12]:
            print("  ", a["when"].strftime("%d %b") if a.get("when") else "", a["title"][:110])
    except Exception as e:
        print(f"\n== {name}: error {str(e)[:100]}")
