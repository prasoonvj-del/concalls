"""Try candidate feed addresses and grade them for a page (prints, saves nothing). SCOUT_ONLY = page name."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news as N  # noqa: E402
import sources as S  # noqa: E402

tab = os.environ.get("SCOUT_ONLY") or "Sports"
CANDS = {
    "Personal Finance": ["https://www.cardexpert.in/feed/", "https://www.cardinsider.com/blog/feed/", "https://www.technofino.in/feed/",
                         "https://www.wintwealth.com/blog/feed/", "https://www.livemint.com/rss/money",
                         "https://www.business-standard.com/rss/finance/personal-finance-10303.rss",
                         "https://economictimes.indiatimes.com/wealth/rssfeeds/837555174.cms", "https://freefincal.com/feed/",
                         "https://www.basunivesh.com/feed/", "https://www.paisabazaar.com/blog/feed/",
                         "https://www.bankbazaar.com/blog/feed/", "https://www.moneycontrol.com/rss/personalfinance.xml",
                         "https://www.financialexpress.com/money/feed/", "https://www.thehindubusinessline.com/portfolio/personal-finance/feeder/default.rss",
                         "https://www.goldenpi.com/blog/feed/", "https://www.gripinvest.in/blog/feed/"],
    "Sports": ["https://feeds.feedburner.com/ndtvsports-latest", "https://sportstar.thehindu.com/feeder/default.rss",
               "https://indianexpress.com/section/sports/feed/", "https://www.hindustantimes.com/feeds/rss/cricket/rssfeed.xml",
               "https://timesofindia.indiatimes.com/rssfeeds/4719148.cms", "https://www.espncricinfo.com/rss/content/story/feeds/0.xml",
               "https://www.indiatoday.in/rss/1206550", "https://www.firstpost.com/commonfeeds/v1/mfp/rss/sports.xml",
               "https://www.news18.com/commonfeeds/v1/eng/rss/cricket.xml"],
}
for u in CANDS.get(tab, []):
    b, err = N.fetch(u)
    if not b or b"<rss" not in b[:3000] and b"<feed" not in b[:3000]:
        print(f"  x {u}: {str(err)[:60] or 'not a feed'}")
        continue
    print(f"  {S.grade(tab, u, b)}  {u}")
