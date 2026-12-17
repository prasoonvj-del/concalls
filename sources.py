"""Source scout for the Tech, Auto and Sports pages - keeps the feed list improving by itself, no AI.

Every update (record): for each source, how many of its stories made the page's top list ("seen") and how many the
write-up actually used ("cited"), per day, last 45 days. That is the quality signal: a source whose stories the
write-up keeps using is worth reading; one that never gets used is noise.

Once a week (scout, from daily.py): publishers that keep appearing in this page's Google News searches - and get
cited - but whose own feed we don't read are candidates. For each, find its RSS feed (the page's <link> tag or the
usual /feed addresses) and grade it on its recent items: about this page's subject, about India, fresh. Good ones
are added (at most 2 per page a week). Feeds the scout added are retired again when, after 3 weeks, the write-up
never used them, or they stopped working. The owner's own feeds (feeds.opml) are never removed - only reported.
Everything is in data/sources.json and on Settings -> System status -> Sources.
"""
import datetime as dt
import json
import re
from urllib.parse import urljoin, urlparse

import concalls as C

say = C.say
FILE = C.DATA / "sources.json"
TABS = ("Tech", "Auto", "Sports", "Personal Finance")
# every sector of the morning brief is scouted too (17 Dec 2026), held to a quality bar: a publisher must already be
# feeding the sector stories its write-up keeps using (3+ a month, 15%+ of its stories) and its own feed must be mostly
# on that sector and about India. At most one new feed per sector a week, six in all.
SECTOR_BAR = {"topic": 0.4, "india": 0.5, "cited": 3, "rate": 0.15}
SECTOR_WEEKLY = 6
# Personal Finance is held to a higher bar: quality over quantity
BAR = {"Personal Finance": {"topic": 0.6, "india": 0.5, "cited": 2, "rate": 0.15}}
DEFAULT_BAR = {"topic": 0.5, "india": 0.3, "cited": 1, "rate": 0.0}
TOPIC = {
    "Tech": r"phone|smartphone|laptop|tablet|earbuds?|tws|headphone|speaker|soundbar|watch|tv\b|monitor|camera|"
            r"processor|chip|snapdragon|dimensity|android|ios|iphone|galaxy|pixel|oneplus|redmi|realme|vivo|oppo|iqoo|"
            r"poco|motorola|nothing|review|launch|specs|gadget|app\b|software|open.?source|pc\b|gaming|ai\b",
    "Auto": r"car|suv|sedan|hatchback|mpv|bike|motorcycle|scooter|\bev\b|electric|ex-showroom|bhp|mileage|range|"
            r"maruti|tata|mahindra|hyundai|kia|toyota|honda|skoda|volkswagen|mg\b|renault|nissan|bmw|mercedes|audi|"
            r"royal enfield|bajaj|tvs|hero|ather|ola|yamaha|suzuki|ktm|launch|review|drive",
    "Personal Finance": r"credit card|debit card|reward points?|air ?miles|lounge|cashback|fixed deposit|\bfds?\b|"
                        r"savings account|interest rate|small savings|ppf|epf|epfo|nps|sukanya|scss|senior citizen|"
                        r"ncd|debenture|bond|t-bill|treasury bill|retail direct|mutual fund|\bnfo\b|sip\b|insurance|"
                        r"term plan|health cover|premium|policy|income tax|\btds\b|itr|tax saving|80c|home loan|"
                        r"personal loan|emi|upi|kyc|gold|sgb|reit|invit|pension|retire|budget|saving|invest|"
                        r"travel offer|discount|sale\b",
    "Sports": r"cricket|ipl|bcci|test\b|odi|t20|wicket|innings|football|isl|fifa|hockey|badminton|tennis|chess|"
              r"kabaddi|olympic|athlet|match|tournament|league|cup\b|final|squad|score",
}
INDIA = r"india|indian|₹|\brs\.?\s?\d|lakh|crore|delhi|mumbai|bengaluru|bangalore|chennai|kolkata|hyderabad|pune|" \
        r"flipkart|amazon\.in|jio|airtel|bcci|ipl|isl|team india|ex-showroom|" \
        r"\b(rbi|sebi|irdai|pfrda|epfo?|ppf|nps|scss|sukanya|lic|sbi|hdfc|icici|axis|kotak|indusind|idfc|yes bank|" \
        r"bajaj finance|muthoot|shriram|post office|itr|gst|upi|aadhaar|pan card|nse|bse|nifty|sensex|sgb)\b"


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"tabs": {}, "events": []}


def save(d):
    d["events"] = d.get("events", [])[-60:]
    FILE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def _tab(d, tab):
    return d.setdefault("tabs", {}).setdefault(tab, {"added": [], "stats": {}, "tried": {}})


# trial feeds found by hand (6 Dec 2026, graded with grade()): they go through the same 3-week test as scout finds
SEEDS = {
    "Sports": [("Sportstar", "https://sportstar.thehindu.com/feeder/default.rss"),
               ("ESPNcricinfo", "https://www.espncricinfo.com/rss/content/story/feeds/0.xml"),
               ("HT Cricket", "https://www.hindustantimes.com/feeds/rss/cricket/rssfeed.xml"),
               ("TOI Sports", "https://timesofindia.indiatimes.com/rssfeeds/4719148.cms"),
               ("Firstpost Sports", "https://www.firstpost.com/commonfeeds/v1/mfp/rss/sports.xml"),
               ("News18 Cricket", "https://www.news18.com/commonfeeds/v1/eng/rss/cricket.xml")],
    "Tech": [("Geekman", "https://www.geekman.in/feed/")],
    # sector trade publications (Indian, free RSS): on trial like any scout find - kept only if the write-up uses them
    "Oil & Gas": [("ET EnergyWorld", "https://energy.economictimes.indiatimes.com/rss/topstories")],
    "Power & Utilities": [("Mercom India", "https://www.mercomindia.com/feed")],
    "Pharma & Healthcare Products": [("ET HealthWorld", "https://health.economictimes.indiatimes.com/rss/topstories")],
    "Banks": [("ET BFSI", "https://bfsi.economictimes.indiatimes.com/rss/topstories")],
    "Construction & Infrastructure": [("ET Infra", "https://infra.economictimes.indiatimes.com/rss/topstories")],
    "Textiles & Apparel": [("Fibre2Fashion", "https://www.fibre2fashion.com/news/rss/latest-news.xml")],
    "Personal Finance": [("CardInsider", "https://www.cardinsider.com/blog/feed/"),
                         ("Livemint Money", "https://www.livemint.com/rss/money"),
                         ("ET Wealth", "https://economictimes.indiatimes.com/wealth/rssfeeds/837555174.cms")],
}


def _seed(d):
    changed = False
    today = dt.date.today().isoformat()
    for tab, lst in SEEDS.items():
        T = _tab(d, tab)
        known = {a["url"] for a in T["added"]} | set(T.setdefault("gone", []))
        for name, url in lst:
            if url not in known:
                T["added"].append({"name": name, "url": url, "site": url, "since": today, "why": "trial feed, found by hand"})
                changed = True
    return changed


def added_feeds(tab):
    d = load()
    if _seed(d):
        save(d)
    return [{"url": a["url"], "name": a["name"], "folder": tab} for a in _tab(d, tab)["added"]]


def sector_feeds():
    """Feeds the scout added (or has on trial) for the brief's sectors - read with the morning brief."""
    d = load()
    if _seed(d):
        save(d)
    out = []
    for tab, T in d.get("tabs", {}).items():
        if tab not in TABS:
            out += [{"url": a["url"], "name": a["name"], "folder": "Scout"} for a in T.get("added", [])]
    return out


def record(tab, top, cited_ids, sites):
    """After a page's write-up: count each source's stories on the list and in the write-up (today's numbers)."""
    d = load()
    st = _tab(d, tab)["stats"]
    today = dt.date.today().isoformat()
    for s in top:
        cited = str(s["id"]) in cited_ids
        for name in {x.get("name", "") for x in s.get("sources", []) if x.get("name")}:
            x = st.setdefault(name, {"d": {}})
            if sites.get(name):
                x["site"] = sites[name]
            day = x["d"].setdefault(today, [0, 0])
            day[0] += 1
            day[1] += 1 if cited else 0
    cut = (dt.date.today() - dt.timedelta(days=45)).isoformat()
    for name in list(st):
        st[name]["d"] = {k: v for k, v in st[name]["d"].items() if k >= cut}
        if not st[name]["d"]:
            del st[name]
    save(d)


def totals(x, days=30):
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    seen = sum(v[0] for k, v in x["d"].items() if k >= cut)
    cited = sum(v[1] for k, v in x["d"].items() if k >= cut)
    return seen, cited


def _domain(u):
    h = urlparse(u if "//" in u else "https://" + u).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def find_feed(site):
    """The site's RSS / Atom feed: its own <link rel=alternate> first, then the usual addresses."""
    import news as N
    base = site if site.startswith("http") else "https://" + site
    tries = []
    body, err = N.fetch(base)
    if body:
        html = body.decode("utf-8", "ignore")[:200000]
        for m in re.finditer(r"<link[^>]+>", html, re.I):
            tag = m.group(0)
            if re.search(r"application/(rss|atom)\+xml", tag, re.I):
                h = re.search(r'href=["\']([^"\']+)', tag)
                if h:
                    tries.append(urljoin(base, h.group(1)))
    tries += [urljoin(base, p) for p in ("/feed", "/feed/", "/rss", "/rss.xml", "/feeds/posts/default", "/index.xml")]
    for u in dict.fromkeys(tries):
        if re.search(r"comments", u, re.I):
            continue
        b, _ = N.fetch(u)
        if b and re.search(rb"<(rss|feed)\b", b[:3000]):
            return u, b
    return None, None


def grade(tab, url, body):
    """Share of the last 2 weeks' items that are on this page's subject and about India; how many there were."""
    import news as N
    items = N.parse(body, {"url": url, "name": "trial", "folder": tab})
    cut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=14)
    recent = [a for a in items if a.get("when") and a["when"] >= cut]
    dated = [a for a in items if a.get("when")]
    if not dated and items:  # a feed without dates: judge its latest 15 items
        recent = items[:15]
    if not recent:
        last = max((a["when"] for a in items if a.get("when")), default=None)
        return {"n": 0, "topic": 0, "india": 0, "items": len(items), "latest": last.strftime("%Y-%m-%d") if last else None}
    t = [f"{a['title']} {a.get('desc', '')}" for a in recent]
    if tab in TOPIC:
        topic = sum(1 for x in t if re.search(TOPIC[tab], x, re.I)) / len(t)
    else:  # a brief sector: words that mark its stories (learned from the latest brief), 2+ in an item
        words = sector_words().get(tab, set())
        topic = sum(1 for x in t if len(words & set(re.findall(r"[a-z]{4,}", x.lower()))) >= 2) / len(t) if words else 0
    india = sum(1 for x in t if re.search(INDIA, x, re.I)) / len(t)
    last = max((a["when"] for a in dated), default=None)
    return {"n": len(recent), "topic": round(topic, 2), "india": round(india, 2), "items": len(items),
            "latest": last.strftime("%Y-%m-%d") if last else None}


_WORDS = {}


def sector_words():
    """Per sector, the 80 words most typical of its stories in the latest brief (vs all stories): no AI, no list."""
    if _WORDS:
        return _WORDS
    try:
        f = sorted((C.DATA / "news").glob("20*.json"))[-1]
        st = json.loads(f.read_text(encoding="utf-8"))["stories"]
        st = st if isinstance(st, list) else list(st.values())
    except Exception:
        return {}
    from collections import Counter
    allw, per = Counter(), {}
    for x in st:
        w = set(re.findall(r"[a-z]{4,}", f"{x.get('title', '')} {x.get('desc', '')}".lower()))
        allw.update(w)
        per.setdefault(x.get("cat", ""), Counter()).update(w)
    n = len(st) or 1
    for cat, c in per.items():
        k = sum(1 for x in st if x.get("cat") == cat) or 1
        lift = {w: (v / k) / (allw[w] / n) for w, v in c.items() if v >= 3}
        _WORDS[cat] = {w for w, _ in sorted(lift.items(), key=lambda kv: -kv[1])[:80]}
    return _WORDS


def scout(opml, minutes=6):
    """Weekly: find, grade and add good new sources; retire the scout's own feeds that the write-up never uses."""
    import time

    import news as N
    stop = time.time() + minutes * 60
    d = load()
    today = dt.date.today().isoformat()
    if d.get("scouted", "") > (dt.date.today() - dt.timedelta(days=7)).isoformat():
        return
    mine = N.read_opml(opml, [])
    sectors = [t for t in d.get("tabs", {}) if t not in TABS]
    sector_added = 0
    for tab in list(TABS) + sorted(sectors, key=lambda t: -sum(totals(x)[1] for x in _tab(d, t)["stats"].values())):
        if time.time() > stop:
            break
        is_sector = tab not in TABS
        T = _tab(d, tab)
        have = {_domain(f["url"]) for f in mine} | {_domain(a["url"]) for a in T["added"]}
        # 1) retire: feeds the scout added that the write-up hasn't used in 3 weeks (after 3 weeks on the list)
        for a in list(T["added"]):
            if a["since"] > (dt.date.today() - dt.timedelta(days=21)).isoformat():
                continue
            seen, cited = totals(T["stats"].get(a["name"], {"d": {}}), 21)
            if cited == 0:
                T["added"].remove(a)
                T.setdefault("gone", []).append(a["url"])
                d["events"].append({"at": today, "tab": tab, "act": "retired", "name": a["name"],
                                    "why": f"not used by the write-up in 3 weeks ({seen} stories listed)"})
                say(f"  sources: retired {a['name']} from {tab} (never used)")
        # 2) candidates: publishers in this page's Google News results, used by the write-up, not followed yet
        cands = []
        for name, x in T["stats"].items():
            site = x.get("site")
            if not site or _domain(site) in have or _domain(site) in ("news.google.com", "youtube.com", "x.com"):
                continue
            tried = T["tried"].get(_domain(site), "")
            if tried > (dt.date.today() - dt.timedelta(days=60)).isoformat():
                continue  # graded in the last 2 months
            seen, cited = totals(x)
            bar = SECTOR_BAR if is_sector else BAR.get(tab, DEFAULT_BAR)
            if seen >= 3 and cited >= bar["cited"] and cited / seen >= bar["rate"]:
                cands.append((cited, seen, name, site))
        cands.sort(reverse=True)
        added = 0
        for cited, seen, name, site in cands[:6]:
            if added >= (1 if is_sector else 2) or time.time() > stop or (is_sector and sector_added >= SECTOR_WEEKLY):
                break
            T["tried"][_domain(site)] = today
            url, body = find_feed(site)
            if not url:
                d["events"].append({"at": today, "tab": tab, "act": "skipped", "name": name, "why": "no RSS feed found"})
                continue
            g = grade(tab, url, body)
            bar = SECTOR_BAR if is_sector else BAR.get(tab, DEFAULT_BAR)
            ok = g["n"] >= 5 and g["topic"] >= bar["topic"] and g["india"] >= (bar["india"] if tab != "Sports" else 0.2)
            why = (f"{g['n']} items in 2 weeks, {int(100 * g['topic'])}% on {tab.lower()}, {int(100 * g['india'])}% about India; "
                   f"the write-up used {cited} of its {seen} stories this month")
            if ok:
                T["added"].append({"name": name, "url": url, "site": site, "since": today, "why": why})
                added += 1
                sector_added += is_sector
                say(f"  sources: added {name} to {tab} ({why})")
            d["events"].append({"at": today, "tab": tab, "act": "added" if ok else "skipped", "name": name, "url": url,
                                "why": why if ok else "not good enough: " + why})
    if sum(len(_tab(d, t)["stats"]) for t in TABS) >= 30:  # only counts as done once there was data to judge
        d["scouted"] = today
    save(d)


def for_site():
    """Per page: sources ranked by how much the write-up used them (30 days), plus the scout's changes."""
    d = load()
    out = {"tabs": {}, "events": d.get("events", [])[-20:], "scouted": d.get("scouted", "")}
    for tab, T in d.get("tabs", {}).items():
        auto = {a["name"] for a in T.get("added", [])}
        rows = []
        for name, x in T.get("stats", {}).items():
            seen, cited = totals(x)
            if seen:
                rows.append([name, seen, cited, name in auto])
        rows.sort(key=lambda r: (-r[2], -r[1]))
        out["tabs"][tab] = {"top": rows[:12], "unused": [r[0] for r in rows if r[2] == 0 and r[1] >= 10][:10],
                            "added": T.get("added", [])}
    return out
