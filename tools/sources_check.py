"""Trial of the source scout: publishers in today's Tech / Auto / Sports Google News results that we don't follow,
their feeds found and graded (prints, saves nothing)."""
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news as N  # noqa: E402
import sources as S  # noqa: E402

mine = N.read_opml(N.C.BASE / "feeds.opml", [])
have = {S._domain(f["url"]) for f in mine}
for tab in S.TABS:
    arts, _ = N.collect(N.google_feeds(tab), 72)
    cnt = collections.Counter(a["source"] for a in arts)
    cands = [(n, c) for n, c in cnt.most_common() if N.SITES.get(n) and S._domain(N.SITES[n]) not in have][:5]
    print(f"\n== {tab}: {len(arts)} Google News items, {len(cnt)} publishers; top new ones: {cands}")
    for name, c in cands:
        url, body = S.find_feed(N.SITES[name])
        g = S.grade(tab, url, body) if url else None
        print(f"   {name} ({N.SITES[name]}): feed {url or 'none'} -> {g}")
