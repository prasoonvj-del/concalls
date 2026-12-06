"""Trial: Tech and Auto story order with Smartprix first (prints the top of each; no AI, saves nothing)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news as N  # noqa: E402

opml = N.C.BASE / "feeds.opml"
for tab in ("Tech", "Auto"):
    feeds = [f for f in N.read_opml(opml, []) if f["folder"].lower() == tab.lower()]
    arts, _ = N.collect(feeds, 48)
    st = N.group(arts)
    if tab == "Tech":
        st = [s for s in st if not (N.from_smartprix(s) and N.CAR.search(s["title"]))]
        st.sort(key=lambda s: (-N.tech_score(s), -s["when"].timestamp()))
    else:
        st.sort(key=lambda s: (-N.from_smartprix(s), -s["outlets"], -s["when"].timestamp()))
    print(f"\n== {tab}: {len(st)} stories, {sum(N.from_smartprix(s) for s in st)} from Smartprix")
    for s in st[:10]:
        print("  ", "SPX" if N.from_smartprix(s) else "   ", s["title"][:100])
