"""Recycled stories: an old article served with today's date must not pass as news - on any page.

Some outlets (DD News most of all) and Google News re-date old pages. Three layers:
  1. A page seen before keeps its first date (news.keep, 10 days of memory) - catches re-dating of recent pages.
  2. Here, for the stories the writers are likely to use (one outlet only - a story carried by several outlets today
     is today's news): open the article itself and read the date the publisher put on it (article:published_time,
     datePublished, or a date in the address). Older than 3 days -> left out of every write-up, logged.
  3. Outlets caught re-dating 3 times in 30 days are left out of every page automatically (data/redaters.json), and
     their own pages are then never read - no one has to maintain a list.

Checked pages are remembered (data/fresh_checked.json) so a story is opened once. Time-boxed: it never holds an
update up for more than ~2 minutes; an article that can't be opened or has no date is kept (benefit of the doubt).
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import json
import re
import time

import requests

import concalls as C

CHECKED = C.DATA / "fresh_checked.json"
REDATERS = C.DATA / "redaters.json"
MAX_AGE_DAYS = 3
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
START_BLOCK = {"dd news": ["2026-12-03", "2026-12-13", "2026-12-13"]}  # caught on Sports (3 Dec) and the big picture (13 Dec)

DATE_PATTERNS = [
    r'(?:article:published_time|og:published_time|datePublished|publish(?:ed)?[_-]?date|pubdate|date\.published)'
    r'["\']?\s*(?:content|:|=)\s*["\']?\s*"?(\d{4}-\d{2}-\d{2})',
    r'"datePublished"\s*:\s*"(\d{4}-\d{2}-\d{2})',
    r'<time[^>]+datetime="(\d{4}-\d{2}-\d{2})',
]
TEXT_DATE = re.compile(r"(?i)(?:published|posted|updated|last updated)\s*(?:on|at)?\s*:?\s*(?:<[^>]+>\s*)*"
                       r"(\d{1,2}\s+[A-Z][a-z]+\.?,?\s+20\d\d|[A-Z][a-z]+\.?\s+\d{1,2},?\s+20\d\d)")
URL_DATE = re.compile(r"/(20\d{2})[/-](0[1-9]|1[0-2])[/-](0[1-9]|[12]\d|3[01])(?:/|-|$)")


def _load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def blocked_outlets(now=None):
    """Outlets caught re-dating old pages 3+ times in the last 30 days."""
    now = now or dt.datetime.now(dt.timezone.utc)
    cut = (now - dt.timedelta(days=30)).strftime("%Y-%m-%d")
    r = _load(REDATERS, START_BLOCK)
    return {o for o, days in r.items() if sum(1 for d in days if d >= cut) >= 3}


def _real_url(link):
    if "news.google." not in link:
        return link
    try:
        from googlenewsdecoder import gnewsdecoder
        r = gnewsdecoder(link, interval=0)
        return r.get("decoded_url") if (r.get("status") or r.get("success")) else None
    except Exception:
        return None


def published(link):
    """The date the publisher put on the article (YYYY-MM-DD), or None."""
    url = _real_url(link)
    if not url:
        return None
    m = URL_DATE.search(url)
    if m:
        return "-".join(m.groups())
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=8, stream=True)
        head = r.raw.read(250_000, decode_content=True).decode("utf-8", "ignore")
        r.close()
    except Exception:
        return None
    for p in DATE_PATTERNS:
        m = re.search(p, head, re.I)
        if m:
            return m.group(1)
    m = TEXT_DATE.search(head)  # "Posted on: 5 December 2025" / "Updated: Dec 5, 2025"
    if m:
        for fmt in ("%d %B %Y", "%B %d %Y", "%d %b %Y", "%b %d %Y"):
            try:
                return dt.datetime.strptime(re.sub(r"[,.]", "", m.group(1)), fmt).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return None


def check(stories, now, budget=120, limit=80):
    """Ids (python id()) of stories whose article is older than MAX_AGE_DAYS. Records re-dating outlets."""
    checked = _load(CHECKED, {})
    red = _load(REDATERS, START_BLOCK)
    cut = (now - dt.timedelta(days=MAX_AGE_DAYS)).strftime("%Y-%m-%d")
    cand = [s for s in stories if s.get("outlets", 1) == 1 and (s.get("sources") or [{}])[0].get("link")]
    cand.sort(key=lambda s: -s.get("importance", 0))
    todo = [s for s in cand if s["sources"][0]["link"] not in checked][:limit]
    t0 = time.time()
    if todo:
        with cf.ThreadPoolExecutor(8) as ex:
            futs = {ex.submit(published, s["sources"][0]["link"]): s for s in todo}
            try:
                for f in cf.as_completed(futs, timeout=budget):
                    try:
                        checked[futs[f]["sources"][0]["link"]] = f.result() or ""
                    except Exception:
                        pass
            except cf.TimeoutError:
                pass
            for f in futs:
                f.cancel()
    old = set()
    for s in cand:
        d = checked.get(s["sources"][0]["link"])
        if d and d < cut:
            old.add(id(s))
            src = (s["sources"][0].get("name") or "").lower()
            day = now.strftime("%Y-%m-%d")
            if src and day not in red.setdefault(src, [])[-1:]:
                red[src].append(day)
            C.say(f"  left out (published {d}, re-dated as today's news by {s['sources'][0].get('name')}): "
                  f"{s['title'][:90]}")
    keep_after = (now - dt.timedelta(days=30)).strftime("%Y-%m-%d")
    red = {o: [d for d in days if d >= keep_after] for o, days in red.items()}
    CHECKED.write_text(json.dumps(dict(list(checked.items())[-6000:])), encoding="utf-8")
    REDATERS.write_text(json.dumps({o: d for o, d in red.items() if d}, indent=1), encoding="utf-8")
    C.say(f"  freshness: {len(todo)} single-outlet articles opened in {time.time() - t0:.0f}s, "
          f"{len(old)} were old pages re-dated as new")
    return old
