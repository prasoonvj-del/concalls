#!/usr/bin/env python3
"""
Morning news brief - reads your RSS feeds (feeds.opml), groups the same story across papers,
tags each story (sector, companies, importance, sentiment), explains the top stories, writes a digest
per sector and the big picture, and saves it for the website (site_builder.py).

Run:  python news.py           (builds the brief and opens it)
      python news.py --quiet   (for scheduled runs: no browser)
Uses the same AI settings as concalls.py (config.ini).
"""
import concurrent.futures as cf
import configparser
import datetime as dt
import html
import json
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

import concalls as C

try:
    import feedparser
except ImportError:
    print("Missing library 'feedparser'. Laptop: run setup.bat. Tablet: pip install feedparser")
    sys.exit(1)
import requests

say = C.say
NEWS_DIR = C.BASE / "news"
SEEN_FILE = C.DATA / "news_seen.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
UA = ("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/130.0 Mobile Safari/537.36")

EXTRA = ["Economy & Policy", "Markets & Flows", "Global Markets & Macro", "Commodities",
         "IPOs, Deals & Funding", "Personal Finance", "Not market-relevant"]
CATEGORIES = [s for s in C.SECTORS if s != "Services & Others"] + ["Services & Others"] + EXTRA

SECTION_PROMPT = """You are a senior Indian equity research analyst writing one section of an investor's morning brief.
Topic: {cat}. Below are {n} news stories from the last {hours} hours. Each has an id in brackets, the headline,
a short description (often missing - feeds carry little text), and how many outlets covered it.

NUMBERS: write a figure (amount, %, price, date, count) only if it is in the cited story's title or summary. Never add numbers, dates or events from your own memory - if a story gives no figure, give none.
STYLE: one bullet point per news item, so items stand apart - but each bullet is explained in 1-3 full sentences (what happened, the key figures, why it matters), never a 5-6 word fragment. Put the ids once, at the end of the bullet's last sentence.
Write in Markdown, using ONLY these stories - don't invent details or numbers. After each point put the ids
it comes from, like [12] or [12, 40] - plain square brackets, nothing else. Merge stories about the same event. Skip trivia. Skip any section
with nothing worth saying.

**In one line:** <the single most important takeaway for an investor>
### What's happening
(3-6 bullets: each opens with a short **bold lead-in**, then 2-3 full sentences on what happened and why it
matters for investors)
### Company news
(one bullet per company with meaningful news NOT already covered above, at most 8: **Company** - one or two full
sentences on what happened and why it matters [ids])
### Signals
(two bullets in full sentences: **Positive:** ... and **Risks:** ...)

STORIES:
"""

PF_PROMPT = """You are writing the "Personal Finance" page of an Indian money brief. Below are {n} stories from the last
{hours} hours, each with an id in brackets. Cover what an Indian household can USE: new credit cards and card offers,
fixed-income options for retired senior citizens, reward-point and air-mile changes (devaluations, transfer partners,
sweet spots), travel and festive deals, better savings / fixed deposit rates, small savings schemes, new insurance
products, useful money apps, new and attractive investment avenues, and rule changes (tax, EPF, KYC, card or UPI rules)
that touch an individual's money.

VOICE: neutral news writing, like a newspaper money page. Never address or describe the reader - no "you", "the CA",
"the reader", "his father", "for the family" or similar. Say what the product or change is and who it suits in general
terms (e.g. "suits retirees who want monthly interest").

NUMBERS: write a figure (amount, %, price, date, count) only if it is in the cited story's title or summary. Never add numbers, dates or events from your own memory - if a story gives no figure, give none.
Write in Markdown, using ONLY these stories - don't invent products, rates or numbers. After each point put the ids
it comes from, like [12]. Merge stories about the same product. Skip market commentary, survey statistics,
"how to" explainers with no news, and anything about a company's own business. Each story goes under ONE heading only -
never repeat an item under a second heading. Leave out any heading with nothing under it (never write "no news"). Name the bank / insurer / app and the actual numbers (fee, rate, reward rate, cover, deadline).

**In one line:** <the single most useful money development in this list>
### Cards, rewards & travel
(launches, offer and fee changes, point devaluations, transfer partners, travel and lounge rule changes)
### Savings & deposits
(bank FD / savings rates, small savings schemes, special deposit schemes - with the rate and tenure)
### Fixed income for seniors
(for a retired senior citizen who wants regular interest: company FDs (Bajaj Finance, Shriram Finance, Mahindra
Finance ...), NCD / bond public issues (Muthoot, IIFL ...) and bond platform offers, RBI Floating Rate Savings
Bonds, treasury bills and G-secs via RBI Retail Direct, SCSS. For each: issuer, rate / yield, tenure, payout,
credit rating, issue dates, and the catch - unsecured, low rating, early exit. Senior-citizen extra rate if given.
Only issues that are open or coming - not allotments of closed issues or private placements to institutions; tax
rules go under Rule changes.)
### Insurance
(new plans and rule changes worth knowing)
### Investing avenues
(new fund offers, bonds, REITs/InvITs, gold, NPS and other new or attractive options, with the catch if any)
### Apps & tools
(new or updated apps an individual can use for budgeting, tracking, investing, payments or travel - not tools for
businesses, distributors or lenders, and not company usage numbers)
### Rule changes & deadlines
(changes to an individual's own money: income tax, TDS on an individual's payments, EPF, NPS, KYC, card, UPI, loan or bank
charges - what changes, from when, what to do. Not GST or company filings, not RBI rules for banks or companies,
not payment volume statistics. At most 8 items, the most useful first.)

STYLE: one bullet point per news item, so items stand apart - but each bullet is explained in 1-3 full sentences (what happened, the key figures, why it matters), never a 5-6 word fragment. Put the ids once, at the end of the bullet's last sentence.

STORIES:
"""

PF_V = "pf-v7"
# retail money products: always belong on the Personal Finance page too
PF_PRODUCT = re.compile(r"(?i)\bncds?\b|non-convertible debenture|debenture issue|bond issue|public issue of (bonds|ncd)|"
                        r"tranche [ivx\d]+ (of )?(ncd|bond)|corporate fd|company fd|fixed deposit|\bfd rates?\b|"
                        r"special fd|senior citizen.{0,30}(rate|scheme|fd)|small savings|\bppf\b|sukanya|\bscss\b|"
                        r"post office (scheme|deposit|rates?)|sovereign gold bond|\bsgb\b|t-bills?|treasury bills?|"
                        r"rbi retail direct|floating rate savings bond|new fund offer|\bnfo\b|credit card (launch|"
                        r"devaluation|reward|rules?|charges?|fee)|reward points|lounge access|\bepfo?\b|\bnps\b|"
                        r"advance tax|itr filing|income tax (return|deadline|slab)")
_PF_FOREIGN = re.compile(r"(?i)\b(u\.s\.|united states|uk|new zealand|australia|canada|kiwibank|ecb|federal reserve|fed\b|"
                         r"dollar|bilt|chase|amex platinum|sapphire reserve|reddit)\b|\$\s?\d")


def pf_indian(s):
    """Keep a money story only if something in it is Indian; foreign-only items (Kiwibank, ECB, US card points) go."""
    import sources
    t = s["title"] + " " + (s.get("desc") or "")[:400]
    if re.search(sources.INDIA, t, re.I) or PF_PRODUCT.search(t):
        return True
    return not _PF_FOREIGN.search(t)
SEC_V = "bullets-v2"  # sector briefs: one bullet per item, each in full sentences (6 Dec 2026)

BIG_PROMPT = """You are a senior Indian equity strategist. Below are today's section briefs ({date}), built from {n}
news stories across Indian and global financial media over the last {hours} hours.

Write the top of the morning brief in Markdown, using only these briefs. Keep the [ids] after each point.

How to write it - this is read by an investor over morning tea, not skimmed as a ticker:
- Full, plain-English sentences that connect the facts: what happened, why, and what it means for Indian stocks.
  Not telegraphic notes - no strings of fragments joined by semicolons, no "X +7%; Y -2%; but Z" lists.
- Spell out abbreviations the first time (Supreme Court, not SC; passenger vehicles, not PV; cash reserve ratio
  (CRR)). Numbers stay exactly as given.
- One bullet per theme: a short **bold headline**, then 2-3 full sentences. Better 5 bullets that explain than 8
  that list. Keep the ids as plain [12] at the end of a sentence.
- Plain Markdown only: no code blocks, emojis or horizontal rules.

## The big picture
(5-7 bullets: the themes that matter most today for an Indian equity investor - **headline**, then 2-3 sentences)
## Market mood
(2-3 sentences)
## Stocks in focus
(table: Company | What happened (one full sentence) | Read - Positive / Negative / Mixed)
## Sectors to watch
(bullets: **sector** - 1-2 full sentences on why, naming the companies involved)
## What to watch next
(bullets: **the event and its date** - one or two full sentences on what to look for and why it matters)

NUMBERS: use only figures that are in the section briefs below. Never add numbers, dates or events from your own memory.

SECTION BRIEFS:
"""


# ============================================================================ settings & feeds

def settings():
    cp = configparser.ConfigParser()
    cp.read(C.CONFIG_FILE, encoding="utf-8")
    n = cp["news"] if cp.has_section("news") else {}

    def lst(key, default):
        return [x.strip() for x in n.get(key, default).split(",") if x.strip()]

    # separate tabs: "Tab name = folder, folder; Tab name = folder"
    tabs = {}
    for part in n.get("tabs", "Tech = Tech; Auto = Auto; Sports = Sports").split(";"):
        name, _, folders = part.partition("=")
        if name.strip() and folders.strip():
            tabs[name.strip()] = [f.strip().lower() for f in folders.split(",") if f.strip()]
    return {"opml": n.get("opml", "feeds.opml").strip(),
            "skip": [x.lower() for x in lst("skip_folders", "Financial History")],
            "tabs": tabs,
            "google": n.get("google_news", "yes").strip().lower() in ("yes", "true", "1", "on"),
            "hours": int(n.get("hours", "24") or 24),
            "watch": lst("watchlist", ""),
            "min_stories": int(n.get("min_stories_for_digest", "3") or 3),
            # outlets kept out of a tab ("Tab: outlet, outlet; Tab: outlet") - e.g. ones that re-date old pages
            "block": {t.strip().lower(): [x.strip().lower() for x in srcs.split(",") if x.strip()]
                      for t, _, srcs in (part.partition(":") for part in n.get("block_sources", "Sports: DD News, DD India").split(";"))
                      if t.strip() and srcs.strip()}}


def google_feeds(tab=None):
    """Google News searches from google_news.txt (+ watchlist companies) as extra feeds.
    Lines starting "Tab: <name> |" feed that tab instead of the main brief."""
    from urllib.parse import quote_plus
    out, path = [], C.BASE / "google_news.txt"
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "|" in line:
                folder, _, q = line.partition("|")
                folder = folder.strip()
                is_tab = folder.lower().startswith("tab:")
                if tab is None and not is_tab:
                    rows.append((folder, q.strip()))
                elif tab is not None and is_tab and folder[4:].strip().lower() == tab.lower():
                    rows.append((tab, q.strip()))
    if tab is None:
        import daily  # watchlist companies get their own search
        rows += [("Google: Watchlist", f'"{w}"') for w in daily.watchlist()]
    for folder, q in rows:
        url = f"https://news.google.com/rss/search?q={quote_plus(q + ' when:1d')}&hl=en-IN&gl=IN&ceid=IN:en"
        out.append({"url": url, "name": f"Google News: {q}", "folder": folder})
    return out


SITES = {}  # publisher name -> its website, from Google News items (sources.py looks for their own feeds)


def read_opml(path, skip):
    feeds, seen = [], set()

    def walk(node, folder):
        for o in node.findall("outline"):
            url = (o.get("xmlUrl") or "").strip()
            name = (o.get("title") or o.get("text") or "").strip()
            if url:
                if folder.lower() in skip or url in seen:
                    continue
                seen.add(url)
                feeds.append({"url": url, "name": name or url, "folder": folder})
            else:
                walk(o, name)

    walk(ET.parse(path).getroot().find("body"), "")
    return feeds


def fetch(url):
    """Returns (bytes, error). Plain request first; if a site blocks it, retry like a browser."""
    headers = {"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"}
    err = ""
    try:
        r = requests.get(url, headers=headers, timeout=25)
        if r.status_code == 200 and r.content.strip():
            return r.content, None
        err = f"HTTP {r.status_code}"
    except Exception as e:
        err = type(e).__name__
    try:
        if C.cffi is not None:
            r = C.cffi.get(url, impersonate="chrome", timeout=25)
            if r.status_code == 200 and r.content.strip():
                return r.content, None
            err = f"HTTP {r.status_code}"
        elif shutil.which("curl"):
            out = subprocess.run(["curl", "-sSL", "--compressed", "-m", "25", "-A", UA, url],
                                 capture_output=True, timeout=40)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout, None
    except Exception as e:
        err = err or type(e).__name__
    return None, err or "no content"


def via_jina(url):
    """Second relay: the Jina reader returns the feed's original XML."""
    try:
        r = requests.get("https://r.jina.ai/" + url, headers={"X-Return-Format": "text"}, timeout=45)
        if r.status_code == 200 and "<item" in r.text:
            return r.content
    except Exception:
        pass
    return None


def via_relay(url):
    """Fetches a feed through the free rss2json service and turns it back into RSS."""
    try:
        r = requests.get("https://api.rss2json.com/v1/api.json", params={"rss_url": url}, timeout=30)
        js = r.json()
        if js.get("status") != "ok" or not js.get("items"):
            return None
    except Exception:
        return None
    from xml.sax.saxutils import escape
    from email.utils import format_datetime
    items = []
    for it in js["items"]:
        when = ""
        try:
            d = dt.datetime.strptime(it.get("pubDate", ""), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
            when = f"<pubDate>{format_datetime(d)}</pubDate>"
        except ValueError:
            pass
        items.append(f"<item><title>{escape(it.get('title', ''))}</title><link>{escape(it.get('link', ''))}</link>"
                     f"<description>{escape(clean(it.get('description', ''), 400))}</description>{when}</item>")
    return ("<?xml version='1.0'?><rss version='2.0'><channel><title>relay</title>" + "".join(items) +
            "</channel></rss>").encode()


def clean(text, limit=None):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].rsplit(" ", 1)[0] + "…" if limit and len(text) > limit else text


def parse(content, feed):
    d = feedparser.parse(content)
    out = []
    for e in d.entries:
        title = clean(e.get("title", ""))
        if not title:
            continue
        source = feed["name"]
        desc = clean(e.get("summary") or e.get("description") or "", 280)
        if "news.google." in feed["url"]:  # "Headline - Publisher"; the description is only links
            m = re.match(r"^(.*\S)\s+[-–]\s+([^-–]{2,60})$", title)
            if m:
                title, source = m.group(1), m.group(2)
            desc = ""
            site = (e.get("source") or {}).get("href") or ""
            if site:
                SITES[source] = site
        if desc[:60].lower() == title[:60].lower():
            desc = ""
        ts = e.get("published_parsed") or e.get("updated_parsed")
        when = dt.datetime(*ts[:6], tzinfo=dt.timezone.utc) if ts else None
        out.append({"title": title, "desc": desc, "link": e.get("link", ""), "source": source,
                    "folder": feed["folder"], "when": when})
    return out


def keep(a, seen, now, since):
    """Is this article new? Undated ones count from when first seen. A page seen before keeps its first date even if
    the feed now shows a newer one - some sites (and Google News) re-date old articles, which then pass as today's."""
    keys = [a["link"] or a["title"]]  # the link: a headline alone can repeat for genuinely new pieces ("Stocks to watch today")
    firsts = [dt.datetime.fromisoformat(seen[k]) for k in keys if k in seen]
    if a["when"] is None:
        a["when"] = min(firsts) if firsts else now
    elif firsts and min(firsts) < a["when"]:
        a["when"] = min(firsts)
    for k in keys:
        seen.setdefault(k, a["when"].isoformat())
    return since <= a["when"] <= now + dt.timedelta(hours=2)


def collect(feeds, hours):
    """Fetch all feeds in parallel; keep articles from the last `hours`."""
    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(hours=hours)
    seen = json.loads(SEEN_FILE.read_text(encoding="utf-8")) if SEEN_FILE.exists() else {}
    articles, failed, done = [], [], 0
    with cf.ThreadPoolExecutor(max_workers=16) as pool:
        jobs = {pool.submit(fetch, f["url"]): f for f in feeds}
        for fut in cf.as_completed(jobs):
            f = jobs[fut]
            done += 1
            print(f"\r  feeds read: {done}/{len(feeds)} ", end="", flush=True)
            content, err = fut.result()
            if err:
                failed.append({"name": f["name"], "folder": f["folder"], "error": err})
                continue
            try:
                items = parse(content, f)
            except Exception as e:
                failed.append({"name": f["name"], "folder": f["folder"], "error": f"unreadable ({type(e).__name__})"})
                continue
            if not items:
                failed.append({"name": f["name"], "folder": f["folder"], "error": "empty feed"})
            for a in items:
                if keep(a, seen, now, since):
                    articles.append(a)
    say("")
    blocked = [f for f in failed if f["error"].startswith(("HTTP 403", "HTTP 429", "HTTP 503"))]
    if blocked:
        say(f"  {len(blocked)} feeds block cloud servers - retrying them one at a time through relays ...")
        by_name = {(f["name"], f["folder"]): f for f in feeds}
        rescued = 0
        for fb in blocked:
            feed = by_name.get((fb["name"], fb["folder"]))
            if not feed:
                continue
            content = via_relay(feed["url"]) or via_jina(feed["url"])
            time.sleep(1.5)  # free relays refuse bursts
            if not content:
                continue
            try:
                items = parse(content, feed)
            except Exception:
                continue
            if not items:
                continue
            failed.remove(fb)
            rescued += 1
            for a in items:
                if keep(a, seen, now, since):
                    articles.append(a)
        say(f"  rescued {rescued} of {len(blocked)}")
    cutoff = (now - dt.timedelta(days=10)).isoformat()
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    C.DATA.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(json.dumps(seen), encoding="utf-8")
    try:  # outlets caught re-dating old pages as today's news (3 times in 30 days) are left out of every page
        import freshness
        bad = freshness.blocked_outlets(now)
        # a big source (15+ articles this run, e.g. ScanX ~100) is not shut out for a few old pages: those are still
        # caught one by one when opened; whole-outlet blocking is for small outlets that mostly recycle (DD News)
        n_by = {}
        for a in articles:
            n_by[(a.get("source") or "").lower()] = n_by.get((a.get("source") or "").lower(), 0) + 1
        bad = {b for b in bad if b in freshness.START_BLOCK or sum(v for k, v in n_by.items() if b in k) < 15}
        if bad:
            before = len(articles)
            articles = [a for a in articles if not any(b in (a.get("source") or "").lower() or
                                                       b.replace(" ", "") in (a.get("link") or "").lower() for b in bad)]
            if before != len(articles):
                say(f"  left out {before - len(articles)} articles from outlets that re-date old pages: {', '.join(sorted(bad))}")
    except Exception as e:
        say(f"  (re-dating outlets not checked: {e})")
    return articles, failed


# ============================================================================ grouping

STOP = set("""a an the and or of to in on for with at by from as is are was were be been its it this that
after over under into amid about up down new says said say will may can could would than more most less
news today live update updates latest india indian stock stocks share shares market markets ltd limited
check here why how what who when top key amp via report reports sees seen""".split())


def tokens(title):
    return {w for w in re.findall(r"[a-z0-9]+(?:\.\d+)?", title.lower())
            if w not in STOP and (len(w) > 2 or w.isdigit())}


def group(articles):
    """The same event in several papers becomes one story."""
    # exact duplicates first (same link or same headline)
    uniq, keys = [], set()
    for a in sorted(articles, key=lambda a: a["when"], reverse=True):
        k1, k2 = a["link"], re.sub(r"\W+", "", a["title"].lower())
        if (k1 and k1 in keys) or k2 in keys:
            continue
        keys.update({k1, k2})
        uniq.append(a)
    # names: capitalised words that are rare today ("RCF", "HAL", "Mukand") - two headlines about different
    # companies in the same template ("X Q2 results: net profit rises ...") must never become one story
    df = {}
    for a in uniq:
        for w in tokens(a["title"]):
            df[w] = df.get(w, 0) + 1
    lim = max(3, len(uniq) // 400)

    def names(title):  # headlines lead with their subject: look at the first few words only
        head = " ".join(re.split(r"[:|;,]", title)[0].split()[:4])
        caps = {w.lower() for w in re.findall(r"\b[A-Z][A-Za-z&]+", head)}
        return {w for w in tokens(title) if w in caps and not w.isdigit() and df.get(w, 0) <= lim}

    stories, index = [], {}
    for a in uniq:
        t = tokens(a["title"])
        nm = names(a["title"])
        best, best_score = None, 0
        counts = {}
        for w in t:
            for sid in index.get(w, ()):
                counts[sid] = counts.get(sid, 0) + 1
        for sid, inter in counts.items():
            score = inter / max(1, min(len(t), len(stories[sid]["tokens"])))
            same = (inter >= 3 and score >= 0.6) or (inter >= 4 and score >= 0.5)
            other = stories[sid]["names"]
            if same and nm and other and not (nm & other):
                same = False  # different companies, same headline template
            if same and score > best_score:
                best, best_score = sid, score
        if best is None:
            sid = len(stories)
            stories.append({"tokens": t, "items": [a], "names": nm})
            for w in t:
                index.setdefault(w, []).append(sid)
        else:
            stories[best]["items"].append(a)
    out = []
    for i, s in enumerate(stories, 1):
        items = s["items"]
        lead = items[0]
        out.append({"id": i, "key": re.sub(r"\W+", "", items[-1]["title"].lower())[:120], "title": lead["title"],
                    "desc": max((x["desc"] for x in items), key=len),
                    "when": max(x["when"] for x in items),
                    "folder": lead["folder"],
                    "sources": [{"name": x["source"], "link": x["link"]} for x in items],
                    "outlets": len({x["source"] for x in items})})
    return out


# ============================================================================ AI steps

TAG_PROMPT = """Tag each news story for an Indian stock-market investor.
For every story reply with ONE line, exactly:  <id>|<category>|<companies>|<importance>|<sentiment>|<india>
- category: exactly one of:
{cats}
- companies: listed companies the story is mainly about, by common name (e.g. Tata Motors, HUL, Infosys),
  comma-separated; "-" if none.
- importance 1-5 for an Indian equity investor: 5 = market-moving (policy rates, big results surprises,
  major regulation, large M&A); 3 = useful sector/company news; 1 = minor or routine.
- sentiment for the companies/sector involved: + (positive), - (negative) or = (neutral/mixed).
- india: ONLY for a story about something happening OUTSIDE India (China, US, commodities, global markets, other
  countries' policies): the Indian listed companies or sectors it affects and which way, max 12 words, e.g.
  "Hindalco+, Nalco+; aluminium users-" or "steelmakers- (cheap Chinese imports)". "-" if the story is about India
  or there is no clear, direct effect on Indian stocks - most general world news has none.
Use "Not market-relevant" for gadget reviews, sports, lifestyle and anything an equity investor wouldn't care about.
"Personal Finance" is money news for an individual in India: company FDs, NCD and bond issues for retail
investors, treasury bills and RBI Retail Direct, new credit cards and card offers, reward points and
airline / hotel loyalty changes, travel deals, savings account and fixed deposit rates, small savings schemes (PPF,
SCSS, Sukanya), new insurance plans, money and UPI apps, new fund offers and retail investment avenues (bonds, REITs,
gold, NPS), loan and EMI rates, income tax and EPF rules for individuals, discounts and festive offers. NOT survey
statistics, industry data or company results (those go to the company's industry).
A story about one company (results, dividend, buyback, split, order, plant, management change) goes in THAT
company's own industry - e.g. a chemicals maker's dividend is Chemicals. "Capital Markets & Wealth" is only for
brokers, AMCs, wealth managers, exchanges, depositories, registrars, rating agencies and SEBI market rules -
NOT for brokerages' stock picks, target prices or index targets (those are Markets & Flows).
No other text.

STORIES (id | headline -- start of description | feed folder):
{rows}
"""

EXPLAIN_PROMPT = """You are a senior Indian equity research analyst. For each of today's most important stories below,
explain it for a smart investor who hasn't followed the topic. Use the headline and description, plus
well-established background knowledge (how the business, sector or policy works) - but do NOT invent new
facts, figures or events about today's story.

For EACH story write exactly this block:
### [<id>]
Context: <one sentence, max 30 words, of background needed to understand it - skip textbook definitions>
Why it matters: <one or two sentences, max 40 words: the concrete impact - which companies or sector, which way, how much>
What to watch: <one sentence, max 20 words: the next signal or date to track>

Be precise and specific; name companies and numbers where the story gives them. No filler.

STORIES:
"""


def _tag_rows(batch):
    # the description too: "Rs 18 dividend per share ..." only names the company in its first line
    return "\n".join(f"{s['id']} | {s['title']}" + (f" -- {s['desc'][:150]}" if s.get("desc") else "") +
                     f" | {s['folder']}" for s in batch)


def _tag_ask(pool, batch, label):
    """An empty reply (often a safety block on one headline) shouldn't stop the news: try the halves,
    and leave a batch that still fails untagged (it lands in Services & Others) rather than failing the run."""
    try:
        return pool.ask(TAG_PROMPT.format(cats="\n".join(CATEGORIES), rows=_tag_rows(batch)), label=label)[0]
    except C.AIError as e:
        if len(batch) <= 12 or "empty answer" not in str(e):
            if "empty answer" in str(e):
                say(f"  {len(batch)} stories left unsorted (the AI declined them)")
                return ""
            raise
    half = len(batch) // 2
    return _tag_ask(pool, batch[:half], label + " (a)") + "\n" + _tag_ask(pool, batch[half:], label + " (b)")


def tag(stories, pool):
    lookup = {c.lower(): c for c in CATEGORIES}
    out_of_ai = False
    for i in range(0, len(stories), 100):
        batch = stories[i:i + 100]
        text = ""
        if not out_of_ai:
            try:
                text = _tag_ask(pool, batch, f"sorting stories {i + 1}-{i + len(batch)} of {len(stories)}")
            except C.QuotaOver:  # the day's allowance ran out: sort the rest next run, don't fail the news
                out_of_ai = True
                say(f"  AI allowance used up - {len(stories) - i} stories wait for the next run to be sorted")
        if out_of_ai:
            for s in batch:
                s["untagged"] = True
        got = {}
        for line in text.splitlines():
            parts = [p.strip() for p in line.strip().lstrip("-* ").split("|")]  # a trailing "-" is a sentiment
            if len(parts) >= 2 and parts[0].isdigit():
                got[int(parts[0])] = parts + [""] * 5
        for s in batch:
            p = got.get(s["id"])
            cat = lookup.get(p[1].lower()) if p else None
            if p and not cat:
                cat = next((c for c in CATEGORIES if p[1].lower() in c.lower() or c.lower() in p[1].lower()),
                           "Services & Others")
            s["category"] = cat or "Services & Others"
            comps = p[2] if p else "-"
            s["companies"] = [c.strip() for c in comps.split(",") if c.strip() and c.strip() != "-"]
            imp = re.search(r"[1-5]", p[3]) if p else None
            s["importance"] = int(imp.group(0)) if imp else 2
            sent = (p[4] if p else "").strip()[:1]
            s["sentiment"] = sent if sent in "+-=" and sent else "="
            ind = (p[5] if p else "").strip().strip('"')
            s["india"] = "" if ind in ("", "-", "none", "None", "n/a", "N/A") or len(ind) < 4 else ind[:120]


def own_sector(stories, cache=None):
    """A story about one company belongs in that company's own sector (the AI sometimes files a chemicals
    maker's dividend under Capital Markets). Uses the sectors we already hold for listed companies."""
    try:
        from names import Resolver
        R = Resolver(cache)
    except Exception as e:
        say(f"  (sector check skipped: {e})")
        return
    single = [s for s in stories if len(s.get("companies") or []) == 1]
    R.classify_unknown([s["companies"][0] for s in single if not R.sector(s["companies"][0])][:80])
    moved = 0
    for s in stories:
        if not s.get("companies") or s["category"] not in C.SECTORS + ["Markets & Flows", "IPOs, Deals & Funding"]:
            continue
        secs = {R.sector(c) for c in s["companies"]} - {""}
        # the headline's subject: "Tata Chemicals jumps as Tata Sons ..." is a Tata Chemicals story
        title = (s.get("title") or "").lower()
        first = min(s["companies"], key=lambda c: (title.find(c.lower()) if c.lower() in title else 999))
        listy = re.search(r"\b(\d+|top|other)\b[\w\s-]{0,25}\b(stocks?|shares|picks|calls|ideas)\b|stocks? to (watch|buy)|"
                          r"brokerage calls|\bto\s+[A-Z]?\w+\s*:|52-week|gainers|losers|buzzing", title, re.I)
        if not listy and title.find(first.lower()) in range(0, 25) and R.sector(first) and len(s["companies"]) <= 3:
            secs = {R.sector(first)}
        # a "stocks to watch" list across sectors isn't news for any one sector's page
        if len(secs) >= 2 and (len(s["companies"]) >= 3 or listy) and s["category"] in C.SECTORS and s["category"] not in secs:
            s["category"] = "Markets & Flows"
            moved += 1
            continue
        if len(secs) != 1:
            continue
        sec = secs.pop()
        if listy and len(s["companies"]) > 1:
            continue  # a list with one known sector: the AI's reading of the list's theme stands
        if sec in CATEGORIES and sec != s["category"] and sec != "Services & Others" and \
                (s["category"] in C.SECTORS or len(s["companies"]) == 1):
            s["category"] = sec
            moved += 1
    if moved:
        say(f"  {moved} stories moved to their company's own sector")


def explain_top(stories, pool, n=12, cache=None):
    """Context / why it matters / what to watch for the day's most important stories.
    The same event told by different outlets in different words (three inflation headlines) is shown once:
    the AI marks repeats. Explanations are remembered, so a later run only explains new stories."""
    cand = sorted(stories, key=lambda s: (-s["importance"], -s["outlets"], -s["when"].timestamp()))[:n + 8]
    if cache is not None and not cache.get("explain_v2"):  # explained before repeats were marked: once more
        cache["explain"], cache["explain_v2"] = {}, True
    known = cache.setdefault("explain", {}) if cache is not None else {}
    fresh = [s for s in cand if s["key"] not in known]
    if fresh:
        covered = [s for s in cand if s["key"] in known and not known[s["key"]].get("dup")][:n]
        for e in _explain(fresh, covered, pool):
            s = next(x for x in fresh if x["id"] == e["id"])
            known[s["key"]] = {"dup": True} if e.get("dup") else {k: e[k] for k in ("context", "why", "watch")}
    return [dict(known[s["key"]], id=s["id"]) for s in cand if s["key"] in known and not known[s["key"]].get("dup")][:n]


DUP_RULE = """
Some stories may report the SAME event or data release as another one (e.g. the same inflation print from different
outlets, or a preview of a print that is already out). For such a repeat write only:
### [<id>]
Same as: [<id of the earlier story or of an ALREADY COVERED one>]
Keep the first-listed story as the explained one. Different companies' results are NOT repeats.
"""


def _explain(top, covered, pool):
    if not top:
        return []
    lines = [story_line(s) for s in top]
    head = EXPLAIN_PROMPT.replace("\nSTORIES:", DUP_RULE + (
        "\nALREADY COVERED (do not explain these again):\n" + "\n".join(f"[{s['id']}] {s['title']}" for s in covered) + "\n"
        if covered else "") + "\nSTORIES:")
    text = ask_fitted(pool, head, lines, label="explaining top stories")
    out = []
    for block in re.split(r"^###\s*", text, flags=re.M):
        m = re.match(r"\[?(\d+)\]?", block.strip())
        if not m:
            continue
        if re.search(r"(?im)^\s*Same as:", block):
            out.append({"id": int(m.group(1)), "dup": True})
            continue

        def field(name):
            f = re.search(rf"{name}:\s*(.+?)(?=\n\s*(?:Context|Why it matters|What to watch):|\Z)", block, re.S | re.I)
            return re.sub(r"\s+", " ", f.group(1)).strip() if f else ""

        out.append({"id": int(m.group(1)), "context": field("Context"), "why": field("Why it matters"),
                    "watch": field("What to watch")})
    ids = {s["id"] for s in top}
    return [o for o in out if o["id"] in ids]


def story_line(s):
    d = f" - {s['desc']}" if s["desc"] else ""
    return f"[{s['id']}] {s['title']}{d} ({s['outlets']} outlet{'s' if s['outlets'] > 1 else ''})"


MAX_RESCUES = 30  # full-quality writes per update (Nemotron on NVIDIA: no daily cap, ~40 s each)


def brief_story(s):
    return {"id": s["id"], "title": s["title"], "desc": s["desc"],
            "when": s["when"].astimezone(IST).isoformat(timespec="minutes"),
            "cat": s["category"], "companies": s["companies"], "imp": s["importance"],
            "sent": s["sentiment"], "outlets": s["outlets"], "sources": s["sources"],
            **({"india": s["india"]} if s.get("india") else {})}


def cited_ids(text):
    return {int(n) for blk in re.findall(r"\[([\d,\s]+)\]", clean_ai(text or "")) for n in re.findall(r"\d+", blk)}


def usable_brief(text):
    """A section brief the page can show: has its one-line takeaway and some substance."""
    return bool(text) and re.search(r"\*\*In one line:\*\*\s*\S", text) is not None and len(text) > 250


def ask_fitted(pool, head, lines, label):
    """One request if the provider can take it all; otherwise in parts, then merged."""
    def job(ai):
        body = "\n".join(lines)
        budget = ai.max_input_tokens
        if not budget or C.est_tokens(head + body) <= budget:
            return ai.ask(head + body, label=label)
        room = max(2000, (budget - 1500) * 4 - len(head))
        parts, cur = [], ""
        for ln in lines:
            if cur and len(cur) + len(ln) > room:
                parts.append(cur)
                cur = ""
            cur += ln + "\n"
        parts.append(cur)
        notes = [ai.ask(head + f"(Part {i} of {len(parts)} - cover just these.)\n" + p,
                        label=f"{label} {i}/{len(parts)}") for i, p in enumerate(parts, 1)]
        merged = "\n\n".join(notes)[:max(2000, (budget - 800) * 4)]
        if len(parts) > 1 and head is EXPLAIN_PROMPT:
            return merged  # explainer blocks are independent - no merge needed
        return ai.ask("Merge these partial briefs into ONE brief with the same headings. Remove repetition, "
                      "keep the [ids], don't add anything new:\n\n" + merged, label=f"{label} (merging)")
    return pool.run(job)[0]


# ============================================================================ output

BRIEF_DIR = C.DATA / "news"


def esc_html(t):
    import html
    return html.escape(t or "", quote=False)


_ODD_SPACE = re.compile(r"[\u00a0\u2007\u2009\u200a\u202f]")
_REF_STYLES = [  # other models' ways of citing, all turned into our plain [12, 40]
    (re.compile(r"【\s*(\d+(?:\s*[,、;]\s*\d+)*)\s*(?:†[^】]*)?】"), r"[\1]"),
    (re.compile(r"\[\^(\d+)\]"), r"[\1]"),
    (re.compile(r"\[\s*(?:ids?|story)\s*:?\s*(\d+(?:\s*,\s*\d+)*)\s*\]", re.I), r"[\1]"),
]


def clean_ai(text):
    """Every model writes a little differently: one citation style, ordinary spaces and hyphens, no doubled ids."""
    if not text:
        return text
    t = re.sub(r"(\d)[\u00a0\u2007\u2009\u200a\u202f](%|bps\b)", lambda m: m.group(1) + ("%" if m.group(2) == "%" else " bps"), text)
    t = _ODD_SPACE.sub(" ", t).replace("\u2011", "-").replace("\u2010", "-")
    for rx, rep in _REF_STYLES:
        t = rx.sub(rep, t)
    t = re.sub(r"\]\s*\[(?=\d)", ", ", t)  # [1] [2] -> [1, 2]

    def dedupe(line):  # "... [1, 2]. ... [3]. [1, 2, 3]" - the last list only repeats: drop it
        blocks = list(re.finditer(r"\[(\d+(?:\s*,\s*\d+)*)\]", line))
        if len(blocks) < 2:
            return line
        last = blocks[-1]
        earlier = {n for b in blocks[:-1] for n in re.findall(r"\d+", b.group(1))}
        if set(re.findall(r"\d+", last.group(1))) <= earlier and not line[last.end():].strip(" .;"):
            return line[:last.start()].rstrip()
        return line
    t = "\n".join(dedupe(ln) for ln in t.split("\n"))
    t = re.sub(r"\s+(\[\d+(?:,\s*\d+)*\])", r" \1", t)
    return t


def drop_empty(text):
    """Models sometimes write "No relevant news found" under a heading instead of leaving it out: remove those
    bullets, then any heading left with nothing under it."""
    lines = [ln for ln in (text or "").split("\n")
             if not re.match(r"(?i)^\s*[-*•]?\s*\(?(no|none|nothing)\b[^.\n]{0,60}\b(news|stories|updates|items|"
                             r"developments|announcements|reported|found|available)\b", ln)]
    seen, kept, recap = set(), [], False
    for ln in lines:  # a bullet whose stories were all used by an earlier bullet is a repeat: drop it
        if re.match(r"^\s*#{2,4}\s", ln):  # Signals / what to watch / sectors to watch refer back on purpose
            recap = bool(re.search(r"(?i)signal|watch|outlook|takeaway|stocks? in focus", ln))
        ids = set(re.findall(r"\d+", " ".join(re.findall(r"[\[【]([\d,\s、]+)[\]】]", ln))))
        bullet = re.match(r"^\s*[-*•]\s", ln)
        if bullet and ids and ids <= seen and not recap and not re.match(r"(?i)^\s*[-*•]\s*\**(positive|negative|risks?)\b", ln):
            continue
        if bullet:  # (the one-line summary at the top doesn't count as a use)
            seen |= ids
        kept.append(ln)
    lines = kept
    out = []
    for i, ln in enumerate(lines):
        if re.match(r"^\s*#{2,4}\s", ln):
            nxt = next((x for x in lines[i + 1:] if x.strip()), "")
            if not nxt or re.match(r"^\s*#{2,4}\s", nxt):
                continue
        out.append(ln)
    return "\n".join(out)


# lessons: when a section comes out weak, its next prompt names the problem (kept until it comes out right twice)
LESSONS_FILE = C.DATA / "lessons.json"
FIX = {"no bullets": "LAST TIME THIS PAGE CAME OUT WRONG: items were run together in paragraphs. Write EVERY news "
                     "item as its own bullet line starting with '- ', one story per bullet, 1-3 sentences each.",
       "fragments": "LAST TIME THIS PAGE CAME OUT WRONG: bullets were 5-6 word fragments. Explain each item in 1-3 "
                    "full sentences: what happened, the figures, why it matters.",
       "uses": "LAST TIME THIS PAGE CAME OUT WRONG: most stories were left out. Cover every story that is not an "
               "exact duplicate; group small ones under the right heading.",
       "speaks to the reader": "LAST TIME THIS PAGE CAME OUT WRONG: it addressed the reader. Write neutral news: no "
                               "'you', 'the CA', 'his father'."}


def lessons():
    try:
        return json.loads(LESSONS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def lesson_for(section):
    L = lessons().get(section) or {}
    return "\n\n" + "\n".join(FIX[k] for k in L.get("fix", []) if k in FIX) + "\n" if L.get("fix") else ""


def learn(section, weak):
    """Record how a section came out: a weak reason adds its fix to the next prompt; two good runs retire it."""
    L = lessons()
    e = L.setdefault(section, {"fix": [], "good": 0, "seen": []})
    key = next((k for k in FIX if weak.startswith(k) or k in weak), None) if weak else None
    if key:
        if key not in e["fix"]:
            e["fix"].append(key)
        e["good"] = 0
        e["seen"] = (e.get("seen", []) + [f"{dt.datetime.now(dt.timezone.utc):%m-%d %H:%M} {weak}"])[-10:]
    elif e["fix"]:
        e["good"] += 1
        if e["good"] >= 2:
            e["fix"], e["good"] = [], 0
    if not e["fix"] and not e.get("seen"):
        L.pop(section, None)
    LESSONS_FILE.write_text(json.dumps(L, indent=1), encoding="utf-8")


# a write-up must read like a news page, not a note to one person
PERSONAL = re.compile(r"\bthe CA\b|\b(his|your) (retired |senior[- ]citizen )?(father|dad|family)\b|\bfor (you|him)\b|"
                      r"\byou (should|can|could|may|might|need)\b")


FILLER_TITLE = re.compile(
    r"(?i)\blive\b|stocks? to (buy|watch|sell)|stocks in news|trade setup|trading (guide|setup)|day trading|"
    r"prediction|outlook (for|today)|buy,? sell,? or hold|pre-opening|opening bell|news archive|results? - |"
    r"quarterly results of|nine months results|yearly results|top (gainers|losers)|gainers and losers|ahead of market|"
    r"market pulse|recommendations? for|two trades|trades for today|to buy (tomorrow|today|for)|target price|"
    r"stock market today:|sensex today|nifty today|closing bell|market wrap|what weighed")


def useful_count(stories):
    """Stories worth a line in a write-up (not tip lists, live blogs, setups, listings), near-repeats counted once."""
    seen, n = set(), 0
    for x in stories:
        t = x.get("title", "")
        if FILLER_TITLE.search(t):
            continue
        k = " ".join(sorted(set(re.findall(r"[a-z]{4,}", t.lower())))[:60])
        if k in seen:
            continue
        seen.add(k)
        n += 1
    return n


def weak_brief(text, n_in, n_useful=None):
    """Measured quality of a section write-up (no AI). Returns the reason it's weak, or "" if it's fine:
    uses too few of its stories, bullets that are fragments, or no bullets at all."""
    if not text:
        return ""
    body = drop_empty(clean_ai(tidy_brief(text)))  # measured after the code repairs: only what they can't fix counts
    if PERSONAL.search(body):
        return "speaks to the reader"
    bullets = [b for b in re.findall(r"(?m)^\s*[-*•]\s+(.+)$", body)]
    if n_in >= 5 and not bullets:
        return "no bullets"
    used = cited_ids(body)
    # the bar counts only stories worth a line: live blogs, tip lists, trade setups, predictions, result listings and
    # archive pages are not (Markets & Flows on 17 Dec: 121 stories, most of them those - 8 used was right)
    n_in = n_useful if n_useful is not None else n_in
    if n_in >= 30 and len(used) < max(6, 0.08 * n_in):
        return f"uses {len(used)} of {n_in} stories"
    words = [len(re.sub(r"\[[\d,\s]+\]|\*\*", "", b).split()) for b in bullets]
    short = sum(1 for w in words if w < 12)
    if len(bullets) >= 4 and short / len(bullets) > 0.4:
        return f"{short} of {len(bullets)} bullets are fragments"
    return ""


def as_bullets(text):
    """The big picture: a theme written as a paragraph starting with **Headline** becomes a bullet."""
    lines, out, i = (text or "").split("\n"), [], 0
    while i < len(lines):
        ln = lines[i]
        if re.match(r"^\s*\*\*[^*]{4,160}\*\*", ln) and not re.match(r"(?i)^\s*\*\*in one line", ln):
            ln = "- " + ln.strip()
            # "**Headline**" alone on its line: its text follows on the next line(s) - join them into the bullet
            while re.fullmatch(r"- \*\*[^*]+\*\*[.:]?", ln.strip()) and i + 1 < len(lines) and lines[i + 1].strip() \
                    and not re.match(r"^\s*([-*•#]|\*\*)", lines[i + 1]):
                i += 1
                ln = ln.rstrip() + ("" if re.search(r"[.:]\**\s*$", ln) else ":") + " " + lines[i].strip()
        out.append(ln)
        i += 1
    return "\n".join(out)


def force_bullets(text):
    """Every news item is a bullet, whatever the model did: under a heading, a plain line of text (not a heading,
    table, list item or the one-line summary) becomes a bullet. Bullets make the page quick to read."""
    # first re-join lines the model wrapped mid-sentence (a line that doesn't end a sentence continues on the next)
    raw, lines = (text or "").split("\n"), []
    for ln in raw:
        st = ln.strip()
        prev = lines[-1].rstrip() if lines else ""
        if (st and prev and not re.match(r"^([-*•+]\s|\d+[.)]\s|#|\||>|```|\*\*in one line)", st, re.I)
                and not re.search(r"[.!?:\]\)”\"']\**$", prev) and not re.match(r"^\s*(#|\||```)", prev)):
            lines[-1] = prev + " " + st
            continue
        lines.append(ln)
    out, started = [], False
    for ln in lines:
        st = ln.strip()
        if re.match(r"^#{2,4}\s", st):
            started = True
        elif (started and st and not re.match(r"^([-*•+]\s|\d+[.)]\s|\||>|```)", st)
              and not re.match(r"(?i)^\**in one line", st) and len(st.split()) >= 5):
            ln = "- " + st
        out.append(ln)
    return "\n".join(out)


def split_items(text):
    """One bullet per news item: a bullet (or paragraph) that runs several stories together - each sentence closed by
    its own citation, different stories - is split into one bullet per story. (14 Dec: Personal Finance came as one
    long paragraph per heading; the measure said "no bullets" and the rewrite did the same.)"""
    out = []
    for ln in (text or "").split("\n"):
        m = re.match(r"^(\s*[-*•+]\s+)(.*)$", ln)
        if not m:
            out.append(ln)
            continue
        body = m.group(2)
        parts = re.split(r"(?<=\])\s*\.\s+(?=[A-Z₹\d])", body)
        ids = [set(re.findall(r"\d+", " ".join(re.findall(r"\[([\d,\s]+)\]", p)))) for p in parts]
        if len(parts) < 2 or any(not i for i in ids[:-1]):
            out.append(ln)  # no citations to go by: keep as is
            continue
        groups = [[parts[0]]]  # sentences about the same story (shared ids) stay together
        for prev, cur, p in zip(ids, ids[1:], parts[1:]):
            if prev & cur or not cur:
                groups[-1].append(p)
            else:
                groups.append([p])
        if len(groups) < 2:
            out.append(ln)
            continue
        out += [m.group(1) + ". ".join(x.strip().rstrip(".") for x in g) + "." for g in groups]
    return "\n".join(out)


def tidy_brief(text):
    """Every code repair a write-up gets before it's measured and shown."""
    return split_items(force_bullets(as_bullets(text)))


def md_html(text):
    """Markdown -> HTML; [12, 40] become story chips the website makes clickable."""
    h = C.md(clean_ai(drop_empty(tidy_brief(text))))
    return re.sub(r"\[(\d+(?:\s*,\s*\d+)*)\]",
                  lambda m: "".join(f'<a class="r" data-id="{n}">{int(n) % 100000}</a>' for n in re.findall(r"\d+", m.group(1))), h)


def newer_export(opml):
    """On the tablet: if you exported a fresher OPML from FeedFlow into Download, use it."""
    from pathlib import Path
    dl = Path.home() / "storage" / "shared" / "Download"
    if not C.IS_TABLET or not dl.exists():
        return
    exports = sorted(dl.glob("feedflow-export*.opml"), key=lambda p: p.stat().st_mtime)
    if exports and (not opml.exists() or exports[-1].stat().st_mtime > opml.stat().st_mtime):
        shutil.copy(exports[-1], opml)
        say(f"Using your latest FeedFlow export: {exports[-1].name}")


CACHE_FILE = C.DATA / "news_cache.json"


def load_cache():
    c = json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}
    if c.get("version") != 2:  # v1 recorded negative stories as neutral - start fresh
        c = {"next_id": c.get("next_id", 1), "ids": c.get("ids", {}), "version": 2}
    for k in ("ids", "tags", "explain", "sections", "seen", "extract", "listed"):
        c.setdefault(k, {})
    c.setdefault("next_id", 1)
    return c


def save_cache(c, now):
    cutoff = (now - dt.timedelta(days=3)).isoformat()
    old = {k for k, v in c["seen"].items() if v < cutoff}
    for part in ("ids", "tags", "explain", "seen", "extract"):
        c[part] = {k: v for k, v in c[part].items() if k not in old}
    CACHE_FILE.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")


def build(conf=None, log_failed=True):
    """Builds today's brief. Returns the saved brief dict, or None."""
    conf = conf or settings()
    opml = C.here(conf["opml"])
    newer_export(opml)
    if not opml.exists():
        say(f"\nFeed list not found: {opml}\nExport your feeds from FeedFlow (Settings > Export OPML), "
            f"save the file in this folder as feeds.opml, and try again.")
        return None
    tab_folders = {f for fs in conf["tabs"].values() for f in fs}
    feeds = read_opml(opml, conf["skip"] + list(tab_folders))
    try:  # newsletters and deep dives have their own lane (analysis.py), kept for months instead of a day
        import analysis
        deep = analysis.urls()
        feeds = [f for f in feeds if f["url"] not in deep]
    except Exception:
        pass
    if conf["google"]:
        feeds += google_feeds()
    try:  # money feeds the source scout added (Personal Finance section)
        import sources
        have = {f["url"] for f in feeds}
        feeds += [f for f in sources.added_feeds("Personal Finance") if f["url"] not in have]
        have = {f["url"] for f in feeds}
        feeds += [f for f in sources.sector_feeds() if f["url"] not in have]  # sector feeds the scout added
    except Exception as e:
        say(f"  (scout feeds not added: {str(e)[:80]})")
    say(f"\nMorning brief: reading {len(feeds)} feeds (skipping folders: {', '.join(conf['skip']) or 'none'})")
    articles, failed = collect(feeds, conf["hours"])
    stories = group(articles)
    say(f"  {len(articles)} articles in the last {conf['hours']}h -> {len(stories)} distinct stories "
        f"after merging duplicates. {len(failed)} feed(s) not readable.")
    if not stories:
        say("Nothing new to summarise.")
        return None
    try:
        pool = C.Pool()
        bulk = C.Pool(bulk=True)  # all news work on Lite; the full model's small free allowance goes to concalls (big picture excepted)
        say("Checking the AI connection ...")
        bulk.ask("Reply with exactly: OK", label="check", max_wait=45)
    except C.AIError as e:
        say(f"  PROBLEM: {e}")
        return None

    cache = load_cache()
    now_utc = dt.datetime.now(dt.timezone.utc)
    used = set()
    for s in stories:  # stable ids, so links and remembered write-ups stay valid between runs
        sid = cache["ids"].get(s["key"])
        if sid is None or sid in used:
            sid = cache["next_id"]
            cache["next_id"] += 1
            cache["ids"][s["key"]] = sid
        s["id"] = sid
        used.add(sid)
        cache["seen"][s["key"]] = now_utc.isoformat()
    if not cache.get("retag_cm"):
        for k, t in list(cache["tags"].items()):
            if t.get("category") == "Capital Markets & Wealth" or (t.get("category") in C.SECTORS and not t.get("companies")):
                del cache["tags"][k]
        cache["retag_cm"] = True
    if not cache.get("retag_cm2"):  # brokerage stock picks were landing in Capital Markets
        for k, t in list(cache["tags"].items()):
            if t.get("category") == "Capital Markets & Wealth":
                del cache["tags"][k]
        cache["retag_cm2"] = True
    fresh = [s for s in stories if s["key"] not in cache["tags"]]
    for s in stories:
        if s["key"] in cache["tags"]:
            s.update(cache["tags"][s["key"]])
    say(f"\nSorting stories by sector, company, importance and sentiment ({len(fresh)} new, "
        f"{len(stories) - len(fresh)} remembered from earlier runs) ...")
    if fresh:
        try:  # Qwen 3.8 on Groq sorts the news (29 Nov trial: as good as Nemotron, 7x faster, best at weeding out
            # irrelevant stories); the usual models take over if its free allowance runs out
            sorter = C.Pool.picked(C.role("fast"), then=bulk, wait=150)
        except C.AIError:
            sorter = bulk
        tag(fresh, sorter)
        for s in fresh:
            if not s.pop("untagged", False):  # unsorted ones are tried again next run
                cache["tags"][s["key"]] = {k: s.get(k, "") for k in ("category", "companies", "importance", "sentiment", "india")}
    own_sector(stories, cache)  # a story about one company sits in that company's sector
    save_cache(cache, now_utc)
    relevant = [s for s in stories if s["category"] != "Not market-relevant"]
    stale_ids = set()
    try:  # a recycled old story must not contradict a settled fact (13 Dec: "RBI keeps repo at 5.25%" after the hike to 6%)
        import anchors
        bad = anchors.stale(relevant, now_utc)
        stale_ids = {s["title"] for s in relevant if id(s) in bad}  # titles: story numbers change every run
        relevant = [s for s in relevant if id(s) not in bad]
    except Exception as e:
        say(f"  (settled-facts check skipped: {e})")
    try:  # one-outlet stories: open the article, read the publisher's own date; old pages re-dated as new are left out
        import freshness
        old = freshness.check(relevant, now_utc)
        stale_ids |= {s["title"] for s in relevant if id(s) in old}
        relevant = [s for s in relevant if id(s) not in old]
    except Exception as e:
        say(f"  (freshness check skipped: {e})")
    by_cat = {}
    for s in relevant:
        by_cat.setdefault(s["category"], []).append(s)
    # Personal Finance: retail money products are listed here too, whatever section the sorter filed them under
    # (an NCD issue usually lands in "NBFC & Financial Services"); foreign / general reading is left out
    pf = by_cat.setdefault("Personal Finance", [])
    have = {id(x) for x in pf}
    for x in relevant:
        if id(x) not in have and PF_PRODUCT.search(x["title"] + " " + (x.get("desc") or "")[:300]):
            pf.append(x)
    by_cat["Personal Finance"] = [x for x in pf if pf_indian(x)] or pf
    for v in by_cat.values():
        v.sort(key=lambda s: (-s["importance"], -s["outlets"], -s["when"].timestamp()))
    if not by_cat["Personal Finance"]:
        del by_cat["Personal Finance"]
    cats = sorted(by_cat, key=lambda c: -len(by_cat[c]))
    say(f"  {len(relevant)} market-relevant stories in {len(cats)} sectors/topics "
        f"({len(stories) - len(relevant)} set aside as not market-relevant).")

    new_ic = []
    try:  # brokerages initiating coverage: read the articles, keep a note per initiation
        import ic
        new_ic = ic.step(relevant, bulk)
        ic.backfill(bulk)
    except Exception as e:
        say(f"  initiating coverage skipped: {str(e)[:120]}")

    say("\nExplaining the most important stories ...")
    try:
        top = explain_top(relevant, pool, cache=cache)  # the front page: full model while it lasts
    except C.AIError as e:
        say(f"    failed: {e}")
        top = []
    time.sleep(pool.pause)

    try:  # results, order wins, broker calls and dated events -> data/trackers.json
        import trackers
        trackers.update(relevant, bulk, cache, now_utc)
        save_cache(cache, now_utc)
    except Exception as e:
        say(f"  trackers skipped: {str(e)[:150]}")

    sections = {}
    rescues, rescue_until = 0, time.time() + 25 * 60  # full-quality rescues: not past ~25 min
    bulk_spent = False  # once the everyday writers' free allowances are used up, the rest go straight to the full writer
    # hard limit for all sector briefs: on 10 Dec Google's models were overloaded all afternoon, the slow backups took
    # 39 minutes for 37 sectors and the update ran past GitHub's limit (nothing published). Past this, a sector with
    # an earlier write-up keeps it; one without gets the quick writer only.
    sectors_until = time.time() + 22 * 60
    todo = [c for c in cats if len(by_cat[c]) >= conf["min_stories"]]
    say(f"\nWriting {len(todo)} sector briefs ...")
    for i, c in enumerate(todo, 1):
        keys = [s["key"] for s in by_cat[c]]
        prev = cache["sections"].get(c)
        new = len(set(keys) - set(prev["keys"])) if prev else len(keys)
        if prev and stale_ids and any(x.get("title") in stale_ids for x in prev.get("stories") or []):
            prev = None  # the earlier write-up used a story now known to be stale: write it again
        if prev and not usable_brief(prev.get("text")):
            prev = None  # an earlier poor answer (no takeaway / too thin) is never kept
        if prev and prev.get("v") != (PF_V if c == "Personal Finance" else SEC_V):
            prev = None  # written in an older style: rewrite once
        late = time.time() > sectors_until
        if prev and late:
            sections[c] = prev["text"]
            say(f"[{i}/{len(todo)}] {c}: out of time for sector briefs this update - keeping the earlier write-up")
            continue
        if prev and new < max(2, 0.2 * len(keys)):
            sections[c] = prev["text"]  # little has changed - keep the earlier write-up
            say(f"[{i}/{len(todo)}] {c}: {new} new stor{'y' if new == 1 else 'ies'} - keeping the earlier write-up")
            continue
        say(f"[{i}/{len(todo)}] {c} ({len(by_cat[c])} stories, {new} new)")
        head = (PF_PROMPT if c == "Personal Finance" else SECTION_PROMPT).format(cat=c, n=len(by_cat[c][:250]),
                                                                                  hours=conf["hours"])
        head = head.replace("\n\nSTORIES:\n", lesson_for(c) + "\nSTORIES:\n", 1) if lesson_for(c) else head
        lines_c = [story_line(s) for s in by_cat[c][:250]]
        text, why = "", ""
        full = not late and (c == "Personal Finance" or (bulk_spent and rescues < MAX_RESCUES and time.time() < rescue_until))
        try:  # Personal Finance is read closely: full-quality writer first (one request per update)
            if full:
                text = ask_fitted(C.Pool(quality=True), head, lines_c, label=c + (" (full)" if bulk_spent else ""))
                if bulk_spent and c != "Personal Finance":
                    rescues += 1
            else:
                text = ask_fitted(bulk, head, lines_c, label=c)
        except C.AIError as e:  # (QuotaOver included: the other writers below may still be free)
            why = str(e)
            if not full and (isinstance(e, C.QuotaOver) or "limit is used up" in why):
                bulk_spent = True
        if full and not usable_brief(text) and not bulk_spent:
            try:  # the full writer failed (busy / slow): the quick writer rather than nothing
                text = ask_fitted(bulk, head, lines_c, label=c)
            except C.AIError as e:
                why = str(e)
        weak = weak_brief(text, len(by_cat[c]), useful_count(by_cat[c])) if usable_brief(text) else ""
        if (not usable_brief(text) or weak) and not full and not late and rescues < MAX_RESCUES \
                and time.time() < min(rescue_until, sectors_until):
            # the everyday writers are used up, or the answer measured weak: a full-quality writer does this one
            rescues += 1
            try:
                say(f"    {weak or ('empty or incomplete answer' if not why else why[:80])} - a full-quality writer takes it")
                again = ask_fitted(C.Pool(quality=True), head, lines_c, label=c + " (full)")
                if usable_brief(again) and (not weak or not weak_brief(again, len(by_cat[c])) or not usable_brief(text)):
                    text = again
            except C.AIError as e:
                why = str(e)
        weak = weak_brief(text, len(by_cat[c]), useful_count(by_cat[c])) if usable_brief(text) else ""
        if weak:
            C.HEALTH.setdefault("weak", []).append(f"{c}: {weak}")
        if usable_brief(text):
            learn(c, weak)
            if c != "Personal Finance":  # source scout: which publishers this sector's write-up actually uses
                try:
                    import sources
                    sources.record(c, by_cat[c][:250], {str(i) for i in cited_ids(text)}, SITES)
                except Exception as e:
                    say(f"  (sources not recorded for {c}: {str(e)[:60]})")
        if usable_brief(text):
            sections[c] = text
            ci = cited_ids(text)
            cache["sections"][c] = {"keys": keys, "text": text, "v": PF_V if c == "Personal Finance" else SEC_V,
                                    "stories": [brief_story(x) for x in by_cat[c] if x["id"] in ci]}
            save_cache(cache, now_utc)
        elif prev:  # never leave a sector blank: show the last good write-up until a writer is free
            sections[c] = prev["text"]
            say(f"    no usable answer ({why[:80] or 'incomplete'}) - keeping the earlier write-up")
        else:
            say(f"    failed: {why or 'incomplete answer'}")
        time.sleep(pool.pause)

    try:  # source scout: which sources' money stories the Personal Finance write-up used
        import sources
        pf = by_cat.get("Personal Finance") or []
        if pf and sections.get("Personal Finance"):
            sources.record("Personal Finance", pf[:250], {str(i) for i in cited_ids(sections["Personal Finance"])}, SITES)
    except Exception as e:
        say(f"  (source scores not recorded: {str(e)[:80]})")
    big = ""
    now = dt.datetime.now(IST)
    label = now.strftime("%a %d %b %Y")
    if sections:
        say("\nWriting the big picture ...")
        lines = [f"### {c}\n{sections[c]}\n" for c in cats if c in sections]
        try:
            import ic
            lines += ic.big_lines(new_ic)
        except Exception:
            pass
        try:
            head = BIG_PROMPT.format(date=label, n=len(relevant), hours=conf["hours"])
            try:  # the most-read section: the best writer first (Nemotron 3 Ultra, then Gemini full)
                big = ask_fitted(C.Pool(quality=True), head, lines, label="big picture")
            except C.AIError as e1:
                say(f"  full-quality writers busy ({str(e1)[:80]}) - the usual model writes it")
                big = ask_fitted(pool, head, lines, label="big picture")
            big = re.sub(r"^\s*#+\s*(Morning brief.*|The big picture)\s*$", "", big, count=2,
                         flags=re.M | re.I).strip()
        except C.AIError as e:
            say(f"    failed: {e}")
    big_html, big_from = md_html(big) if big else "", ""
    if not big_html:  # AI out of quota: keep the latest big picture on show, saying which day it is from
        for f in sorted(BRIEF_DIR.glob("*.json"), reverse=True):
            try:
                ob = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if ob.get("big"):
                big_html = ob["big"]
                if ob.get("date") != now.strftime("%Y-%m-%d"):  # its [ids] point at that day's stories - drop them
                    big_html = re.sub(r'<a class="r" data-id="\d+">\d+</a>', "", big_html)
                big_from = ob.get("bigFrom") or ("" if ob.get("date") == now.strftime("%Y-%m-%d") else ob.get("label", ob.get("date", "")))
                say(f"  showing the big picture from {big_from or 'earlier today'} until the AI is free again")
                break

    out_sections = []
    for c in cats:
        items = by_cat[c]
        text = sections.get(c, "")
        one = ""
        m = re.search(r"\*\*In one line:\*\*\s*(.+)", text)
        if m:
            one = md_html(m.group(1)).replace("<p>", "").replace("</p>", "")
            text = text.replace(m.group(0), "")
        if not one and items:  # too few stories for a write-up: its main headline instead of a blank
            top_s = max(items, key=lambda x: (x.get("importance", 0), x.get("outlets", 0)))
            one = esc_html(top_s["title"]) + f' <a class="r" data-id="{top_s["id"]}">1</a>'
        out_sections.append({"cat": c, "one": one, "html": md_html(text) if text else "",
                             "ids": [s["id"] for s in items],
                             "pos": sum(s["sentiment"] == "+" for s in items),
                             "neg": sum(s["sentiment"] == "-" for s in items),
                             "neu": sum(s["sentiment"] == "=" for s in items)})
    brief = {
        "date": now.strftime("%Y-%m-%d"), "label": label, "built": now.isoformat(timespec="minutes"),
        "hours": conf["hours"],
        "stats": {"feeds": len(feeds), "articles": len(articles), "stories": len(stories),
                  "relevant": len(relevant), "failed": len(failed),
                  "sources": len({x["name"] for s in relevant for x in s["sources"]})},
        "big": big_html, "bigFrom": big_from, "top": top, "sections": out_sections,
        "stories": [brief_story(s) for s in relevant],
        "failed": failed if log_failed else [],
        "tabs": [],
    }
    # a write-up kept from an earlier run can cite stories that have since left the last-24-hours window:
    # bring those stories along from the earlier editions, so every citation number opens its story
    have = {x["id"] for x in brief["stories"]}
    cited = cited_ids((big or "") + " " + " ".join(sections.values())) - have
    for v in cache.get("sections", {}).values():  # stories saved with the write-ups they back
        for st in v.get("stories", []):
            if st["id"] in cited:
                brief["stories"].append(dict(st, old=True))
                cited.discard(st["id"])
    if cited:
        for f in sorted(BRIEF_DIR.glob("*.json"), reverse=True)[:4]:
            try:
                for st in json.loads(f.read_text(encoding="utf-8")).get("stories", []):
                    if st["id"] in cited:
                        brief["stories"].append(dict(st, old=True))
                        cited.discard(st["id"])
            except Exception:
                continue
            if not cited:
                break
    try:  # tab write-ups: Nemotron first (no daily cap), Gemini's full models next - never a small backup model
        tab_pool = C.Pool(quality=True)
    except C.AIError:
        tab_pool = bulk
    for t_i, (tab, folders) in enumerate(conf["tabs"].items(), 1):
        try:
            brief["tabs"].append(build_tab(tab, folders, opml, conf, tab_pool, cache, t_i * 100000, backup=bulk))
        except Exception as e:
            say(f"  {tab} tab failed: {e}")
    save_cache(cache, now_utc)
    BRIEF_DIR.mkdir(parents=True, exist_ok=True)
    path = BRIEF_DIR / f"{brief['date']}.json"
    path.write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")
    for old in sorted(BRIEF_DIR.glob("*.json"))[:-90]:  # full briefs: ~3 months; their big picture is kept for good
        try:
            ob = json.loads(old.read_text(encoding="utf-8"))
            arch_path = C.DATA / "news_archive.json"
            arch = json.loads(arch_path.read_text(encoding="utf-8")) if arch_path.exists() else []
            if not any(a["date"] == ob["date"] for a in arch):
                arch.append({"date": ob["date"], "label": ob.get("label", ob["date"]), "big": ob.get("big", ""),
                             "stories": ob.get("stats", {}).get("relevant", 0),
                             "top": [s["title"] for s in sorted(ob.get("stories", []), key=lambda x: -(x.get("imp") or 0))[:8]]})
                arch_path.write_text(json.dumps(sorted(arch, key=lambda a: a["date"]), ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        old.unlink()
    say(f"\nSaved the brief: data/news/{path.name}")
    return brief


TAB_PROMPT = """You are writing the "{tab}" page of an Indian investor's daily briefing, from {n} stories in
enthusiast and industry media over the last {hours} hours. Each story has an id in brackets, the headline,
a short description (often missing) and how many outlets covered it.

NUMBERS: write a figure (amount, %, price, date, count) only if it is in the cited story's title or summary. Never add numbers, dates or events from your own memory - if a story gives no figure, give none.
Write in Markdown, using ONLY these stories. Put the ids after each point, like [12] or [12, 40].
Merge duplicates and skip trivia. Stories marked (Smartprix) are the reader's favourite reviews: always cover them.

**In one line:** <the most important thing today>
### The big stories
(4-6 bullets, full sentences)
### Launches & products
(one bullet per item, 1-3 full sentences each: what launched, by whom, price/positioning if given)
### Reviews & comparisons
(Smartprix reviews, first impressions and comparisons first: the vehicle or product, price if given, and the
reviewer's verdict in one line. Skip on a sports page or if there are none.)
### The market angle
(one bullet per item, 1-3 full sentences each: what this means for LISTED companies - name them - e.g. a launch, price cut, sales data,
supply-chain or policy news. Skip if nothing relevant.)
### Worth reading
(2-4 stories with substance, one line on why)

STYLE: one bullet point per news item, so items stand apart - but each bullet is explained in 1-3 full sentences (what happened, the key figures, why it matters), never a 5-6 word fragment. Put the ids once, at the end of the bullet's last sentence.

STORIES:
"""


SPORTS_PROMPT = """You are writing the "{tab}" page of a cricket fan's daily briefing, from {n} stories in
sports media over the last {hours} hours. Each story has an id in brackets, the headline, a short
description (often missing) and how many outlets covered it. The reader follows CRICKET ONLY:
ignore every story about other sports.

NUMBERS: write a figure (amount, %, price, date, count) only if it is in the cited story's title or summary. Never add numbers, dates or events from your own memory - if a story gives no figure, give none.
Write in Markdown, using ONLY these stories. Put the ids after each point, like [12] or [12, 40].
Merge duplicates (live-score updates of the same match are one item). India first.
Old news is the main risk: some outlets re-publish months-old match reports with a new date. Report a result only if
the story reads as a match that has just finished. When stories about the same series or team disagree (a different
opponent, an earlier match, a series already decided), keep the latest one and drop the other. A result that only one
outlet reports and that no other story supports is probably old - leave it out. When in doubt, leave it out.

**In one line:** <the biggest cricket story today>
### Results & scores
(one bullet per item, 1-3 full sentences each: match, result, standout performance - only what the stories state, only matches just played)
### The big stories
(3-6 bullets, full sentences: selection, injuries, records, controversies, IPL/WPL auctions and transfers)
### Coming up
(one bullet per item, 1-3 full sentences each: matches or series in the next few days mentioned in the stories. Skip if none.)

Leave out any section that has nothing - never write a line saying nothing was found.

STORIES:
"""


TECH_PROMPT = """You are writing the "Tech" page for an Indian reader who buys gadgets in India, from {n} stories in
tech media over the last {hours} hours. He wants: gadgets launched or launching IN INDIA (phones, earbuds, speakers,
wearables, laptops, TVs, mini PCs) with Indian prices; detailed reviews and phone-vs-phone comparisons; and open-source / free
software that replaces paid tools or improves daily productivity. Each story has an id in brackets, its kind, the
headline, a short description (often missing) and how many outlets covered it.

NUMBERS: write a figure (amount, %, price, date, count) only if it is in the cited story's title or summary. Never add numbers, dates or events from your own memory - if a story gives no figure, give none.
Write in Markdown, using ONLY these stories. Put the ids after each point, like [12] or [12, 40]. Merge duplicates.
Prices in rupees as given; leave out US-only prices and US-only deals. No stock-market, IT-services or corporate
finance news - another page covers that.
VOICE: neutral news writing; never address or describe the reader ("you", "he", "the reader").

**In one line:** <the most useful development today>
### Launched in India
(one bullet per item, 1-3 full sentences each: product - price in Rs - 2-3 specs that matter - sale date / where. Most important first.)
### Coming to India
(one bullet per item, 1-3 full sentences each: confirmed India launch dates and India-specific leaks. Skip global rumours.)
### Reviews & comparisons
(one bullet per item, 1-3 full sentences each: the product reviewed or compared - the verdict in one line - who it suits. Stories marked (Smartprix) are
the reader's favourite reviews: list every one of them first.)
### Open source & free tools
(one bullet per item, 1-3 full sentences each: what the tool does, what paid software it can replace, platform. Skip if none.)
### Mini PCs
(cover EVERY mini PC story here - launches, reviews, comparisons, "best mini PCs" lists,
deals - worldwide, not only India: model, processor, RAM / storage, ports, the review verdict, and the price as stated:
rupees and where to buy in India when given, otherwise the dollar / euro price marked "(India price not announced)".
For a "best of" list, name its top picks. This is the one section where non-Indian prices are wanted.)
### Deals & price cuts in India
(one bullet per item, full sentences, rupee prices only. Skip if none.)
### Also worth knowing
(2-3 bullets, full sentences: the biggest global tech stories)

Leave out any section that has nothing - never write a line saying nothing was found.

STYLE: one bullet point per news item, so items stand apart - but each bullet is explained in 1-3 full sentences (what happened, the key figures, why it matters), never a 5-6 word fragment. Put the ids once, at the end of the bullet's last sentence.

STORIES:
"""

TECH_V = "tech-v8"
TAB_V = "tab-v4"  # the same for the Auto / Sports pages  # bump when the Tech prompt changes: the cached write-up is redone
MINIPC = (r"(?i)mini[- ]?pcs?\b|\bnuc\b|beelink|minisforum|geekom|gmktec|acemagic|asus nuc|mac mini|chuwi|trigkey|"
          r"\bnipogi|blackview mp|lenovo thinkcentre (tiny|neo 50q)|hp (elite|pro) ?mini|dell optiplex micro|"
          r"raspberry pi \d|orange pi|\bn100\b|\bn150\b|\bn305\b")
_TK = [
    ("Mini PC", MINIPC),
    ("Open source", r"open[- ]source|\bfoss\b|linux|self[- ]host|free (alternative|app|software|tool)|alternative to|"
                    r"github|libreoffice|ubuntu|fedora|firefox|obsidian|immich|nextcloud|productivity (app|tool)|"
                    r"replace (?:\w+ ){0,3}(paid|subscription)"),
    ("Review", r"\breview\b|hands[- ]on|\bvs\.?\b|versus|compar|which (one|should)|best (phones?|earbuds|speakers?|"
               r"smartphones?|laptops?|tws|smartwatch\w*) (under|in india|to buy)|buying guide|long[- ]term"),
    ("Launch", r"launch|launched|unveil|debut|now available|goes on sale|sale (date|starts)|arrives in india|"
               r"price in india|introduced"),
    ("Deal", r"price (cut|drop)|drops? (to|by)|discount|\boffers?\b|\bdeals? (on|of the)|best deals|\bsale\b|cheapest|lowest price|bank offer"),
    ("Leak", r"leak|tipped|rumou?r|render|surfaces|expected|teased|tease|could|might|reportedly|spotted|certification|"
             r"geekbench|everything we know"),
]


CORP = r"stock|shares|\bipo\b|quarter|revenue|profit|layoff|funding|valuation|crore deal|deal worth|bags|nasscom|tcs|infosys|wipro|hcl"


def tech_kind(s):
    t = f"{s['title']} {s.get('desc', '')}"
    if re.search(CORP, t, re.I):
        return "News"
    return next((k for k, rx in _TK if re.search(rx, t, re.I)), "News")


SPX = re.compile(r"(?i)smartprix")
CAR = re.compile(r"(?i)\b(car|suv|sedan|hatchback|mpv|bike|motorcycle|scooter|ev\b|electric suv|lakh|ex-showroom|bhp|"
                 r"skoda|tata motors|mahindra|maruti|hyundai|kia|toyota|honda (alpha|city|amaze|elevate)|mg |nissan|jsw|"
                 r"royal enfield|bajaj|tvs|hero|ather|ola electric|harley|ktm|yamaha|suzuki)")


def from_smartprix(s):
    """The reader's favourite reviews: Smartprix (his own feed list)."""
    return any(SPX.search(x.get("name", "")) for x in s.get("sources", [])) or bool(SPX.search(s.get("link", "") or ""))


def tech_score(s):
    """What this reader wants first: India launches with Indian prices, reviews / comparisons and open-source tools;
    then the rest. US-only prices and global leaks sink."""
    t = f"{s['title']} {s.get('desc', '')}"
    k = tech_kind(s)
    india = bool(re.search(r"india|₹|\brs\.? ?\d|inr|flipkart|amazon\.in|jio|airtel|\bvi\b|bsnl|croma", t, re.I))
    usd = bool(re.search(r"\$\d|\busd\b|€|£", t)) and not india
    gadget = bool(re.search(r"(?i)phone|galaxy|iphone|pixel|oneplus|redmi|realme|poco|vivo|oppo|iqoo|nothing|motorola|"
                            r"\bmoto\b|tecno|infinix|lava|hmd|nokia|earbud|tws|speaker|soundbar|headphone|watch|band|"
                            r"tablet|\bpad\b|laptop|notebook|tv\b|monitor|charger|power ?bank", t))
    sc = {"Mini PC": 6, "Launch": 5, "Review": 5, "Open source": 5, "Deal": 3, "Leak": 1, "News": 1}[k]
    sc += 3 if india else 0
    sc += 1 if gadget else 0
    sc -= 3 if usd else 0
    if re.search(CORP, t, re.I):
        sc -= 4
    if from_smartprix(s):
        sc += 6  # his favourite reviews come first
    return sc + min(s["outlets"], 4) * 0.5


def build_tab(tab, folders, opml, conf, pool, cache, offset, backup=None):
    """A separate tab (e.g. Tech, Auto): no per-story AI tagging - stories are merged and ranked by
    coverage, then ONE AI digest. Reused while little has changed, so it costs ~1 request a run."""
    feeds = [f for f in read_opml(opml, []) if f["folder"].lower() in folders]
    import sources
    have = {f["url"] for f in feeds}
    feeds += [f for f in sources.added_feeds(tab) if f["url"] not in have]  # found by the source scout
    if conf["google"]:
        feeds += google_feeds(tab)
    if not feeds:
        return {"name": tab, "html": "", "one": "", "stories": [], "stats": {"feeds": 0}}
    say(f"\n{tab} tab: reading {len(feeds)} feeds ...")
    articles, failed = collect(feeds, conf["hours"])
    block = conf.get("block", {}).get(tab.lower(), [])
    if block:
        before = len(articles)
        articles = [a for a in articles if not any(b in (a.get("source") or "").lower() or b.replace(" ", "") in (a.get("link") or "").lower()
                                                   for b in block)]
        if before != len(articles):
            say(f"  left out {before - len(articles)} articles from {', '.join(block)}")
    stories = group(articles)
    try:  # old pages re-dated as new (checked for one-outlet stories)
        import freshness
        old = freshness.check(stories, dt.datetime.now(dt.timezone.utc), budget=60, limit=40)
        stories = [s for s in stories if id(s) not in old]
    except Exception as e:
        say(f"  (freshness check skipped: {e})")
    for i, s in enumerate(stories, 1):
        s["id"] = offset + i
    is_tech = "tech" in tab.lower()
    if is_tech:  # Smartprix's review feed also carries car reviews: those belong to Auto
        stories = [s for s in stories if not (from_smartprix(s) and CAR.search(s["title"]) and not re.search(
            r"(?i)phone|laptop|watch|tablet|speaker|earbud|tv\b|camera|pc\b", s["title"]))]
        for s in stories:
            s["kind"] = tech_kind(s)
        stories.sort(key=lambda s: (-tech_score(s), -s["when"].timestamp()))
    else:
        stories.sort(key=lambda s: (-from_smartprix(s), -s["outlets"], -s["when"].timestamp()))
    top = stories[:150]
    keys = [s["key"] for s in top]
    prev = cache["sections"].get("tab:" + tab)
    text = ""

    def earlier():
        # the earlier write-up, with its [ids] pointed at today's numbering (stories gone since lose their link)
        remap = {old: next((s["id"] for s in top if s["key"] == k), None) for old, k in prev.get("idmap", {}).items()}
        out = []
        for line in prev["text"].splitlines():  # a point whose stories have all left the last 24 hours is dropped
            had = bool(re.search(r"\[\d", line))
            new = re.sub(r"\[(\d+(?:\s*,\s*\d+)*)\]", lambda m: "[" + ", ".join(
                str(remap[n]) for n in re.findall(r"\d+", m.group(1)) if remap.get(n)) + "]", line).replace("[]", "")
            if had and not re.search(r"\[\d", new) and new.lstrip().startswith(("- ", "* ")):
                continue
            out.append(new)
        return "\n".join(out)

    if prev and prev.get("v") == (TECH_V if is_tech else TAB_V) and len(set(keys) - set(prev["keys"])) < max(8, 0.25 * len(keys)):
        text = earlier()
        say(f"  little new - keeping the earlier {tab} digest")
    elif top:
        try:
            prompt = SPORTS_PROMPT if "sport" in tab.lower() else TECH_PROMPT if is_tech else TAB_PROMPT
            lines = [story_line(s) if not is_tech else story_line(s).replace("] ", f"] ({s['kind']}) ", 1) for s in top]
            lines = [ln.replace("] ", "] (Smartprix) ", 1) if from_smartprix(s) else ln for ln, s in zip(lines, top)]
            head = prompt.format(tab=tab, n=len(top), hours=conf["hours"])
            try:
                text = ask_fitted(pool, head, lines, label=f"{tab} digest")
            except C.AIError:
                if backup is None or backup is pool:
                    raise
                text = ask_fitted(backup, head, lines, label=f"{tab} digest (backup)")
            if len(text.strip()) < 200:
                raise C.AIError("the write-up came back empty")
            cache["sections"]["tab:" + tab] = {"keys": keys, "text": text, "v": TECH_V if is_tech else TAB_V,
                                               "idmap": {str(s["id"]): s["key"] for s in top}}
        except C.AIError as e:
            say(f"  {tab} digest failed: {e}")
            if prev and prev.get("text"):   # AI out of quota: show the last write-up rather than a bare list
                text = earlier()
                say(f"  showing the earlier {tab} digest until the AI is free again")
    one = ""
    m = re.search(r"\*\*In one line:\*\*\s*(.+)", text)
    if m:
        one = md_html(m.group(1)).replace("<p>", "").replace("</p>", "")
        text = text.replace(m.group(0), "")
    try:  # which sources' stories made the list, and which the write-up actually used
        sources.record(tab, top, set(re.findall(r"\d+", " ".join(re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", text)))), SITES)
    except Exception as e:
        say(f"  (source scores not recorded: {str(e)[:80]})")
    return {"name": tab, "one": one, "html": md_html(text) if text else "",
            "stats": {"feeds": len(feeds), "articles": len(articles), "stories": len(stories), "failed": len(failed)},
            "failed": failed,
            "stories": [{"id": s["id"], "title": s["title"], "desc": s["desc"],
                         "when": s["when"].astimezone(IST).isoformat(timespec="minutes"),
                         "outlets": s["outlets"], "sources": s["sources"], "cat": tab, "companies": [],
                         "imp": 0, "sent": "=", **({"kind": s["kind"]} if is_tech else {})} for s in top]}


def run(open_page=True):
    """Menu / command line: build today's brief and refresh the website."""
    brief = build()
    if brief is None:
        return
    import site_builder
    site_builder.build()
    if open_page:
        site_builder.open_site("#today")
    notify(f"Morning brief ready: {brief['stats']['relevant']} stories")


def notify(text):
    if C.IS_TABLET and shutil.which("termux-notification"):
        try:
            subprocess.run(["termux-notification", "--title", "Morning brief", "--content", text], timeout=10)
        except Exception:
            pass


if __name__ == "__main__":
    C.disable_quickedit()
    C.wake_lock(True)
    try:
        run(open_page="--quiet" not in sys.argv)
    finally:
        C.wake_lock(False)
