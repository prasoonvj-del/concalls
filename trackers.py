#!/usr/bin/env python3
"""
Trackers built on top of the news brief, kept between runs in data/:
  trackers.json  - quarterly results, order wins, brokerage calls, dated events (from the news, by AI),
                   plus the results calendar (board meetings filed on BSE)
  markets.json   - daily prices for indices, commodities, the rupee and yields (free, from Yahoo Finance)
  weekly.json    - the Sunday "week in review"
AI cost: one extraction request per ~50 NEW market stories (stories already read are remembered),
and one request a week for the review. Prices and the BSE calendar use no AI.
"""
import datetime as dt
import hashlib
import json
import re
import time

import concalls as C

say = C.say
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TRACK_FILE = C.DATA / "trackers.json"
MARKET_FILE = C.DATA / "markets.json"
WEEKLY_FILE = C.DATA / "weekly.json"
KEEP_DAYS = 120

CANDIDATE = re.compile(
    r"result|profit|revenue|net loss|ebitda|\bq[1-4]\b|quarter|order|contract|bags|wins|\bbid\b|tender|target"
    r"|\bbuy\b|\bsell\b|upgrade|downgrade|initiat|overweight|underweight|outperform|brokerage|rating"
    r"|\bipo\b|policy|meeting|\bcpi\b|\bgdp\b|inflation|next week|scheduled|record date|to announce|due on"
    r"|board meet|\bfed\b|budget|auction|listing"
    r"|capacity|plant|expansion|commission|approval|usfda|clearance|acqui|merger|demerger|stake|court|tribunal"
    r"|arbitration|verdict|nclt|settlement|pivot|launch|capex|upgrade|qip|fund rais|debt-free|order book|award|patent"
    r"|cabinet|ccea|gst council|subsid|\bmsp\b|\bfrp\b|ministry|minister|notif|duty|tariff|\bpli\b|scheme|draft|consult"
    r"|likely to approve|to consider|proposal|\brbi\b|\bmpc\b|repo rate|sebi board|trai|cerc|ethanol|incentive|ban|export curb", re.I)

EXTRACT_PROMPT = """You read Indian market news and pull out hard facts into a fixed format. Today is {today}.
Below are news stories, each with an id in brackets, a headline and sometimes a short description.

For each story that contains one of these facts, write one line in exactly one of these formats
(fields separated by " | ", use - when a field isn't stated):

RESULT | id | company | quarter (like Q2 FY27) | revenue Rs crore | revenue YoY % | net profit Rs crore | profit YoY % | read: strong / weak / mixed / in-line
ORDER | id | company | order value Rs crore | client or awarding body | what the order is for (max 8 words)
CALL | id | brokerage | company | rating (Buy / Sell / Hold / Add / Reduce / Neutral) | target price Rs | action (upgrade / downgrade / initiate - ONLY if the story says the broker is starting coverage / maintain / raise target / cut target) | the broker's main reason as the story states it (max 18 words; - if not given)
PIVOT | id | company | type (capacity / order / legal / approval / strategy / M&A / funding / rating / management) | what changed (max 15 words) | why it could re-rate or de-rate the stock (max 12 words) | theme (e.g. EV & two-wheelers, Battery materials & cells, Solar manufacturing, Data centres & AI infrastructure, Defence, Railways, Semiconductors & electronics manufacturing, Specialty chemicals, Pharma CDMO, Power T&D, Nuclear, Green hydrogen, M&A & consolidation, Debt reduction & fund-raising, Legal & regulatory, Capacity expansion (other))
EVENT | id | date YYYY-MM-DD | type (india-policy / india-data / global / company) | what happens (max 10 words) | who in India it affects (sectors or listed companies, max 10 words)
POLICY | id | status (pending / decided) | body (e.g. Cabinet, CCEA, GST Council, RBI, SEBI, Finance Ministry; a STATE's decision always names the state: "West Bengal govt", "Maharashtra govt"; a foreign one the country: "US Govt") | the decision (max 14 words) | expected when, as the story says (e.g. "Wednesday's Cabinet meeting", "this month", - ) | the businesses it directly changes and which way, as narrow as the story allows (e.g. "Urea makers +", "Kolkata real estate +", "Two-wheeler insurers -"; not a whole broad sector when only a part of it is touched) | listed companies the STORY ITSELF names as affected (max 6, comma separated; - if none - never add companies the story doesn't name)

Rules:
- Only facts the story states. Never guess numbers. A company name must be the listed company.
- Convert amounts to Rs crore (1 lakh crore = 100000 crore; USD at Rs {fx}/$, EUR at Rs {eur}/EUR).
- Numbers only in number fields (no "Rs", "cr" or "%"). A loss is a negative profit.
- PIVOT only for company-changing news: a new plant or big capacity addition, an order large for the company's size,
  a court / arbitration / tax-case win or loss, a regulatory approval or ban lifted, a shift in business model or product
  mix, an acquisition / demerger / stake sale, a big fund-raise or debt clean-up, a rating change, a key management change.
  Not routine results. An order can be both ORDER and PIVOT if it is transformational.
  Only companies already LISTED in India: never IPO filings / SEBI approval for an IPO / listings, never unlisted
  or foreign companies (OpenAI, a PSU subsidiary that isn't listed yet).
- EVENT only for things happening on or after today with a clear date, and only if it can move Indian markets:
  government / RBI / SEBI / GST Council / ministry decisions, economic data, central banks abroad, OPEC, big IPOs,
  results or events of LARGE Indian companies, or of foreign companies with a clear Indian link
  (e.g. Bloom Energy -> MTAR Technologies, Walmart -> home-textile exporters). Not small-company results.
- POLICY for Indian government / regulator decisions that move sectors: pending = the story says it is proposed,
  likely, under consideration, on the agenda, or a draft (e.g. "Cabinet likely to approve fertiliser subsidy");
  decided = approved, notified or announced in this story. Subsidies, MSP / FRP, duties, PLI schemes, GST rates,
  bans and export curbs, tariff orders, RBI / SEBI rule changes. Not routine statements or speeches.
- CALL only for a named brokerage or research analyst - never the company itself as the broker, never automated
  stock scores (e.g. "upgraded to Strong Sell / Hold" by a rating website). "initiate" only if the story literally says
  initiates / starts / begins coverage.
- PIVOT must matter for a company of its size: no small lawsuits, consumer-court or minor tax cases, independent
  director changes, stock splits / bonus / record dates, brokerage rating changes (those are CALL) or opinion pieces.
- A story can give several lines (e.g. two brokerages). Stories with none of these facts: write nothing.
- Output only the lines, nothing else.

STORIES:
"""

REVIEW_PROMPT = """You are a senior Indian equity strategist. Below are the "big picture" notes from each morning brief
of the past week ({start} to {end}), oldest first. Write the WEEK IN REVIEW in Markdown, using only these notes.

**The week in one line:** <...>
### What moved markets
(4-6 bullets)
### Stories that developed during the week
(bullets: how each big story evolved from first report to now)
### Sectors: who gained, who lost
(bullets)
### Last week's watch-list, checked
(only if LAST WEEK'S WATCH-LIST is in the notes: for each item, one line on what actually happened)
### Into next week
(bullets: what to watch)

Index, commodity and currency moves must match the MARKET SCORECARD in the notes (closing prices); don't quote other
levels for them.

NOTES:
"""


def num(x):
    if x is None:
        return None
    t = str(x).replace(",", "").replace("Rs", "").replace("₹", "").replace("%", "").replace("cr", "").strip()
    t = t.replace("crore", "").strip()
    m = re.match(r"^[+-]?\d+(?:\.\d+)?$", t)
    return float(t) if m else None


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
    except ValueError:
        return default


# ============================================================================ news extraction

def parse_lines(text, ids):
    out = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.strip().lstrip("-* ").split("|")]
        if len(parts) < 4:
            continue
        kind = parts[0].upper()
        sid = re.sub(r"\D", "", parts[1])
        if kind not in ("RESULT", "ORDER", "CALL", "EVENT", "PIVOT", "POLICY") or not sid or int(sid) not in ids:
            continue
        out.append([kind, int(sid)] + parts[2:])
    return out


def extract(stories, pool, cache):
    """Sends only stories not read before; remembers the lines per story."""
    if cache.get("extract_v") != 2:  # pivots added: read recent stories once more
        cache["extract"] = {}
        cache["extract_v"] = 2
    known = cache.setdefault("extract", {})
    fx = market_fx()
    if not cache.get("policy_v3"):  # stories read before policy decisions were tracked: read the policy ones again
        pol = re.compile(r"cabinet|ccea|gst council|subsid|\bmsp\b|\bfrp\b|ministry|duty|\bpli\b|scheme|export curb|ban", re.I)
        for s0 in stories:
            if pol.search(s0["title"] + " " + s0.get("desc", "")) and not cache["extract"].get(s0["key"]):
                cache["extract"].pop(s0["key"], None)
        cache["policy_v3"] = True
    todo = [s for s in stories if s["key"] not in known and CANDIDATE.search(s["title"] + " " + s.get("desc", ""))]
    for s in stories:
        if s["key"] not in known and s not in todo:
            known[s["key"]] = []
    if todo:
        say(f"\nPulling results, orders, broker calls and dates out of {len(todo)} new stories ...")
    today = dt.datetime.now(IST).strftime("%Y-%m-%d (%A)")
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        rows = "\n".join(f"[{s['id']}] {s['title']}" + (f" - {s['desc'][:220]}" if s.get("desc") else "")
                         for s in batch)
        try:
            text, ai = pool.ask(EXTRACT_PROMPT.format(today=today, fx=fx["usd"], eur=fx["eur"]) + rows,
                               label=f"extracting facts {i + 1}-{i + len(batch)} of {len(todo)}")
        except C.QuotaOver as e:
            say(f"  {e}")
            break
        except C.AIError as e:
            say(f"  extraction failed: {e}")
            continue
        got = parse_lines(text, {s["id"] for s in batch})
        lite = "lite" in (getattr(ai, "model", "") or "")
        for s in batch:
            lines = [g[:1] + g[2:] for g in got if g[1] == s["id"]]
            if lines or not lite:  # a Lite model's "nothing here" isn't trusted: those stories get read again later
                known[s["key"]] = lines
        time.sleep(pool.pause)


LISTED_PROMPT = """Which of these names are companies whose shares are LISTED on India's NSE or BSE?
Answer with one line per name, exactly: <name> | yes   or   <name> | no
(Foreign companies, unlisted Indian companies and subsidiaries that aren't listed themselves are "no".)

"""


def check_listed(pivots, cache):
    """Pivots are only for Indian-listed companies: one small request to the backup AI (Groq) for new names."""
    known = cache.setdefault("listed", {})
    names = sorted({r["company"] for r in pivots.values() if C.norm(r["company"]) not in known})
    if names:
        try:
            ai = C.AI("backup")
        except C.AIError:
            ai = None
        if ai:
            for i in range(0, len(names), 60):
                part = names[i:i + 60]
                try:
                    text = ai.ask(LISTED_PROMPT + "\n".join(part), label="checking which companies are listed")
                except C.AIError as e:
                    say(f"  listed-company check skipped: {str(e)[:80]}")
                    break
                for line in text.splitlines():
                    if "|" in line:
                        n, _, a = line.rpartition("|")
                        known[C.norm(n.strip(" -*"))] = a.strip().lower().startswith("y")
    for uid in list(pivots):
        if known.get(C.norm(pivots[uid]["company"])) is False:
            del pivots[uid]


def sector_for(story, lib_sectors_by_name, company):
    if story["category"] in C.SECTORS:
        return story["category"]
    return lib_sectors_by_name.get(C.norm(company), "")


def update(stories, pool, cache, now_utc):
    extract(stories, pool, cache)
    data = load(TRACK_FILE, {})
    for k in ("results", "orders", "calls", "events", "calendar", "pivots"):
        data.setdefault(k, [])
    lib = C.load_lib()
    by_name = {}
    for c in lib["calls"].values():
        sec = lib["sectors"].get(c["code"])
        if sec:
            by_name[C.norm(c["company"])] = sec
    data.setdefault("policy", [])
    idx = {k: {r["uid"]: r for r in data[k]} for k in ("results", "orders", "calls", "events", "pivots", "policy")}
    KINDS = {"RESULT": "results", "ORDER": "orders", "CALL": "calls", "EVENT": "events", "PIVOT": "pivots", "POLICY": "policy"}
    added = 0
    for s in stories:
        lines = cache["extract"].get(s["key"]) or []
        if not lines:
            continue
        base = {"date": s["when"].astimezone(IST).strftime("%Y-%m-%d"), "title": s["title"][:200],
                "link": s["sources"][0]["link"] if s["sources"] else ""}
        for p in lines:
            p = p + ["-"] * 8
            kind = p[0]
            if kind == "RESULT":
                co = p[1]
                rec = dict(base, company=co, quarter=p[2] if p[2] != "-" else "", revenue=num(p[3]),
                           rev_yoy=num(p[4]), profit=num(p[5]), pat_yoy=num(p[6]),
                           read=p[7].lower().replace("read:", "").strip() if p[7] != "-" else "",
                           sector=sector_for(s, by_name, co))
                uid = f"R|{C.norm(co)}|{rec['quarter'].lower().replace(' ', '')}"
                if all(rec[k] is None for k in ("revenue", "rev_yoy", "profit", "pat_yoy")):
                    continue
                old = idx["results"].get(uid)
                if old:  # fill gaps from a later story
                    for k, v in rec.items():
                        if old.get(k) in (None, "") and v not in (None, ""):
                            old[k] = v
                    continue
            elif kind == "ORDER":
                co = p[1]
                rec = dict(base, company=co, value=num(p[2]), client=p[3] if p[3] != "-" else "",
                           what=p[4] if p[4] != "-" else "", sector=sector_for(s, by_name, co))
                uid = f"O|{C.norm(co)}|{rec['value']}|{base['date']}"
                if any(u.startswith(f"O|{C.norm(co)}|{rec['value']}|") for u in idx["orders"]) and rec["value"]:
                    continue
            elif kind == "CALL":
                co = p[2]
                rec = dict(base, broker=p[1], company=co, rating=p[3].title() if p[3] != "-" else "",
                           target=num(p[4]), action=p[5].lower() if p[5] != "-" else "",
                           why=p[6].strip() if len(p) > 6 and p[6].strip() not in ("-", "") else "",
                           sector=sector_for(s, by_name, co))
                uid = f"C|{C.norm(p[1])}|{C.norm(co)}|{base['date']}"
            elif kind == "PIVOT":
                co = p[1]
                rec = dict(base, company=co, type=p[2].lower() if p[2] != "-" else "", what=p[3] if p[3] != "-" else "",
                           why=p[4] if p[4] != "-" else "", theme=p[5] if p[5] != "-" else "",
                           imp=s.get("imp", 0), sent=s.get("sent", "="),
                           sector=sector_for(s, by_name, co))
                if not rec["what"]:
                    continue
                uid = f"P|{C.norm(co)}|{re.sub(r'[^a-z0-9]', '', rec['what'].lower())[:30]}"
                if any(u.startswith(f"P|{C.norm(co)}|") and idx["pivots"][u]["date"] == base["date"] for u in idx["pivots"]):
                    continue
            elif kind == "POLICY":
                st_ = p[1].lower().strip()
                if st_ not in ("pending", "decided") or p[3] in ("-", ""):
                    continue
                cos = [x.strip() for x in p[6].split(",") if x.strip() and x.strip() != "-"][:6] if len(p) > 6 else []
                rec = dict(base, status=st_, body=p[2] if p[2] != "-" else "", what=p[3], when_txt=p[4] if p[4] != "-" else "",
                           sectors=p[5] if p[5] != "-" else "", cos=cos)
                uid = f"G|{st_}|{re.sub(r'[^a-z0-9]', '', rec['what'].lower())[:40]}"
            else:  # EVENT
                d = p[1]
                if not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
                    continue
                if p[2].lower().strip() in ("india-policy", "india-data", "global", "company"):
                    typ, what, impact = p[2].lower().strip(), p[3], p[4]
                else:  # older 3-field format
                    typ, what, impact = "", p[2], "-"
                rec = dict(base, when=d, what=what if what != "-" else "", kind=typ, impact=impact if impact != "-" else "")
                uid = f"E|{d}|{re.sub(r'[^a-z0-9]', '', rec['what'].lower())[:40]}"
                if not rec["what"]:
                    continue
            if uid in idx[KINDS[kind]] or uid in cache.get("screened_out", {}):
                continue
            rec["uid"] = uid
            idx[KINDS[kind]][uid] = rec
            added += 1
    check_listed(idx["pivots"], cache)
    tidy(idx, cache)
    try:
        screen(idx, cache)
    except Exception as e:
        say(f"  pivot / broker-call screening skipped: {str(e)[:150]}")
    cutoff = (now_utc.astimezone(IST) - dt.timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    today = now_utc.astimezone(IST).strftime("%Y-%m-%d")
    for k in ("results", "orders", "calls", "pivots"):
        data[k] = sorted([r for r in idx[k].values() if r["date"] >= cutoff], key=lambda r: r["date"], reverse=True)
    past = (now_utc.astimezone(IST) - dt.timedelta(days=7)).strftime("%Y-%m-%d")
    data["events"] = sorted([r for r in idx["events"].values() if r["when"] >= past], key=lambda r: r["when"])
    # policy pipeline: pending decisions for 30 days, decisions taken for 10; a decision taken retires its pending twin
    tok = lambda t: set(re.findall(r"[a-z]{4,}", t.lower()))
    done = [r for r in idx["policy"].values() if r["status"] == "decided"]
    for r in idx["policy"].values():
        if r["status"] == "pending" and any(d["date"] >= r["date"] and len(tok(d["what"]) & tok(r["what"])) >= 2 for d in done):
            r["status"] = "done"
    p30 = (now_utc.astimezone(IST) - dt.timedelta(days=30)).strftime("%Y-%m-%d")
    p10 = (now_utc.astimezone(IST) - dt.timedelta(days=10)).strftime("%Y-%m-%d")
    data["policy"] = sorted([r for r in idx["policy"].values() if (r["status"] == "pending" and r["date"] >= p30)
                             or (r["status"] == "decided" and r["date"] >= p10)], key=lambda r: r["date"], reverse=True)
    say(f"  trackers: {added} new facts · {len(data['results'])} results, {len(data['orders'])} orders, "
        f"{len(data['calls'])} broker calls, {len(data['pivots'])} pivots, {len([e for e in data['events'] if e['when'] >= today])} upcoming events")
    try:
        clean_events(data, cache, today)
    except Exception as e:
        say(f"  week-ahead clean-up skipped: {str(e)[:150]}")
    try:
        clean_policy(data, cache)
    except Exception as e:
        say(f"  decisions clean-up skipped: {str(e)[:150]}")
    data["updated"] = now_utc.astimezone(IST).isoformat(timespec="minutes")
    C.DATA.mkdir(parents=True, exist_ok=True)
    TRACK_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


EVENTS_PROMPT = """Below are items that news stories said will happen on a coming date, collected automatically for an
Indian investor's "week ahead" calendar. Today is {today}. Many are repeats, some are wrong or not events at all.
Make the clean calendar:
- MERGE repeats of the same event into one line (e.g. 15 lines about one board meeting -> 1 line). When reports give
  different dates for the same event, use the date from the most recent report.
- DROP anything that is not a scheduled event that can move Indian stocks: market predictions or stock tips, opinions,
  "expected to" forecasts of a number, things that already happened (released, hits, closes, announced), record dates,
  bonus / split dates, F&O ban lists, analyst / investor meets, auctions of flats, unlisted or small companies, consumer
  or local news, and foreign news with no clear Indian link.
- KEEP and label correctly: india-policy (RBI, SEBI, Cabinet, GST Council, ministries, auctions of national
  importance), india-data (GDP, CPI, WPI, IIP, PMI, auto sales, GST collections, trade data, F&O expiry), global
  (Fed, ECB, BoJ, US data, OPEC, China data), company (board meetings, results, launches, listings of LARGE listed
  Indian companies or foreign companies with a clear Indian link). RBI and Fed decisions are never "company".
- what: max 10 words, plain. impact: who in India it affects, max 10 words.
Answer one line per kept event, nothing else:
date YYYY-MM-DD | type | what | impact | ids of the merged items (comma-separated)

ITEMS (id | date | reported on | type | what | who it affects):
{rows}
"""


EV_NOISE = re.compile(r"(?i)predict|to recommend|stocks? to (buy|watch)|trading (idea|strateg)|outlook for|may touch|"
                      r"expected to (reach|be|touch|hit|grow)|\bhits\b|\breleased\b|figures out|\bannounces\b|introduces|"
                      r"record date|bonus|f&o ban|analyst meet|investor (meet|interaction)|e-auction|closes\b|"
                      r"to shape trading|market (mood|sentiment)|nifty (and|&) (nifty )?bank")
EV_GLOBAL = re.compile(r"(?i)\b(fed|fomc|ecb|boj|bank of japan|us (cpi|jobs|gdp|inflation)|opec|nonfarm|treasury)\b")
EV_POLICY = re.compile(r"(?i)\b(rbi|sebi|cabinet|gst council|ministry|government|repo rate|mpc|irdai|trai)\b")


def _pre_clean(cand):
    """No AI: drop obvious non-events, fix labels (RBI / Fed are never 'company'), merge near-identical lines on the
    same day keeping the newest report."""
    tok = lambda t: set(re.findall(r"[a-z0-9]{3,}", t.lower())) - {"the", "and", "for", "data", "release", "meeting", "board"}  # noqa: E731
    out = []
    for e in sorted(cand, key=lambda e: e.get("date", ""), reverse=True):
        if EV_NOISE.search(e["what"]):
            continue
        kind = e.get("kind") or ""
        if EV_GLOBAL.search(e["what"]) and not re.search(r"(?i)\brbi\b", e["what"]):
            kind = "global"
        elif EV_POLICY.search(e["what"]) and kind in ("company", "", "global"):
            kind = "india-policy"
        x = dict(e, kind=kind or "company", n=1)
        same = next((o for o in out if o["when"] == x["when"] and
                     len(tok(o["what"]) & tok(x["what"])) >= max(1, 0.5 * min(len(tok(o["what"])), len(tok(x["what"]))))), None)
        if same:
            same["n"] += 1
            same["date"] = min(same.get("date", ""), x.get("date", ""))
            continue
        out.append(x)
    return out


def clean_events(data, cache, today):
    """The week-ahead items picked out of news are noisy (repeats, predictions, wrong labels). A rule pass always runs;
    then one AI pass per change merges, drops and relabels what's left (Qwen first, Nemotron / Gemini behind)."""
    horizon = (dt.date.fromisoformat(today) + dt.timedelta(days=21)).isoformat()
    raw = [e for e in data.get("events", []) if today <= e["when"] <= horizon and e["when"] > (e.get("date") or "")]
    cand = _pre_clean(raw)
    data["events_clean"] = [{k: e.get(k, "") for k in ("when", "kind", "what", "impact", "link", "date", "n", "uid")} for e in cand]
    key = hashlib.md5("|".join(sorted(e["uid"] for e in cand)).encode()).hexdigest()[:12] if cand else ""
    old = cache.get("events_clean") or {}
    if old.get("k") == key and old.get("today") == today:
        data["events_clean"] = old["out"]
        return
    if not cand:
        return
    rows = "\n".join(f"{i} | {e['when']} | {e.get('date', '')} | {e.get('kind') or '-'} | {e['what']} | {e.get('impact') or '-'}"
                     for i, e in enumerate(cand))
    pool = C.Pool.picked([("backup", "qwen/qwen3.8-27b"), ("mistral", "mistral-medium-latest"),  # small jobs: Mistral's
                          ("ai", "gemini-flash-latest"), ("nvidia", "minimaxai/minimax-m3.1-flash")], wait=150)  # big monthly allowance  # fast models only
    try:
        text, _ = pool.ask(EVENTS_PROMPT.format(today=today, rows=rows), label=f"cleaning {len(cand)} week-ahead items")
    except C.AIError as e:
        say(f"  week ahead: {len(raw)} news items -> {len(cand)} after the rule pass (AI clean-up waits: {str(e)[:60]})")
        return
    out = []
    for ln in text.splitlines():
        p = [x.strip().strip("*") for x in ln.strip().strip("|").split("|")]
        if len(p) < 4 or not re.match(r"^\d{4}-\d{2}-\d{2}$", p[0]) or not (today <= p[0] <= horizon):
            continue
        typ = p[1].lower().strip()
        if typ not in ("india-policy", "india-data", "global", "company"):
            continue
        ids = [int(x) for x in re.findall(r"\d+", p[4])] if len(p) > 4 else []
        src = [cand[i] for i in ids if i < len(cand)]
        link = next((e.get("link") for e in sorted(src, key=lambda e: e.get("date", ""), reverse=True) if e.get("link")), "")
        out.append({"when": p[0], "kind": typ, "what": p[2][:120], "impact": (p[3] if p[3] != "-" else "")[:100],
                    "link": link, "date": min((e.get("date") or "") for e in src) if src else "", "n": sum(e.get("n", 1) for e in src)})
    if not out:
        say(f"  week ahead: AI clean-up came back empty - using the rule pass ({len(cand)} items)")
        return
    data["events_clean"] = sorted(out, key=lambda e: e["when"])
    cache["events_clean"] = {"k": key, "today": today, "out": data["events_clean"]}
    say(f"  week ahead: {len(raw)} news items -> {len(cand)} after the rule pass -> {len(out)} events")


POLICY_PROMPT = """Below are government and regulator decisions (decided) and decisions still awaited (pending), picked
automatically out of Indian news for an investor. The same decision is often reported many times in different words.
Make a clean list:
- MERGE every report of the same decision into one line, even when worded differently (e.g. "RBI eases daily CRR to
  90%", "RBI restores 90% daily CRR requirement" and "Daily CRR requirement eased" are ONE decision). Also merge a
  regulator's package of related changes announced together (e.g. TRAI's interconnection charge changes).
- DROP: items that are not a decision or a formal proposal by a government body or regulator (company news, market
  views, a lobby group's wish-list - unless the regulator is actively considering it), routine or local items, and
  anything with no plausible effect on listed Indian companies.
- what: max 14 words, plain, with the key number. sectors: the Indian sectors it affects, max 4.
Answer one line per kept decision, nothing else:
status (decided/pending) | body (RBI, SEBI, TRAI, Cabinet, ...) | what | sectors | ids of the merged items

ITEMS (id | status | reported on | body | what):
{rows}
"""

_BODY = [(r"(?i)reserve bank|^rbi", "RBI"), (r"(?i)securities and exchange|^sebi", "SEBI"), (r"(?i)^trai|telecom regulatory", "TRAI"),
         (r"(?i)cabinet|ccea", "Cabinet"), (r"(?i)gst council", "GST Council")]


def _pol_body(b):
    return next((v for rx, v in _BODY if re.search(rx, b or "")), (b or "Govt").strip())


_SYN = [(r"cash reserve (ratio|floor|requirement)?|\bcrr\b", " crr "), (r"statutory liquidity (ratio)?|\bslr\b", " slr "),
        (r"interconnect(ion)? usage charges?|\biuc\b|long[- ]distance charges?|interconnection (charges?|rules?|regulations?)|termination charges?", " iuc "),
        (r"goods and services tax|\bgst\b", " gst "), (r"repo rate|policy rate|interest rate decision", " repo "),
        (r"pre-?ipo|unlisted (companies|shares)", " preipo "), (r"(fd|deposit) ratings?", " fdrating ")]
_KEY = {"crr", "slr", "iuc", "repo", "preipo", "fdrating"}
POL_SKIP_BODY = re.compile(r"(?i)high court|cestat|tribunal|nclt|nclat|itat|\bus govt|united states|japan|china|uk govt|"
                           r"\bus\b|european|consumer (forum|commission)|\bpolice\b")
POL_STATE = re.compile(r"(?i)\b(andhra|arunachal|assam|bihar|chhattisgarh|goa|gujarat|haryana|himachal|jharkhand|karnataka|"
                       r"kerala|madhya|maharashtra|manipur|meghalaya|mizoram|nagaland|odisha|punjab|rajasthan|sikkim|tamil|"
                       r"telangana|tripura|uttar|uttarakhand|west bengal|delhi|jaipur|mumbai|bengaluru|rera)\b")
POL_SPEC = re.compile(r"(?i)\b(likely|may|might|could|plans? to|looks? to|weigh|focus on|nudge|talks|seek|seeks|considering|"
                      r"mulls?|expected to|eyes)\b")
POL_STAT = re.compile(r"(?i)\b(grew|grows|rose|fell|declined|data shows|survey|report says)\b")


def _pre_clean_policy(rows):
    """No AI: drop what isn't a national decision that can move listed companies (courts and tribunals, foreign
    governments, state items naming no listed company, speculation, statistics); then one line per decision - same
    body and status, and the same key subject (CRR, IUC ...) or the same key words (newest report kept)."""
    stop = {"the", "and", "for", "with", "from", "amid", "into", "over", "under", "india", "indian", "banks", "rules",
            "norm", "norms", "requirement", "requirements", "daily", "eases", "eased", "cuts", "relaxes", "restores",
            "back", "new", "issue", "issues"}

    def tok(t):
        t = t.lower()
        for rx, v in _SYN:
            t = re.sub(rx, v, t)
        return {w for w in re.findall(r"[a-z]{3,}|\d+(?:\.\d+)?", t) if w not in stop}
    out = []
    for r in sorted(rows, key=lambda r: r["date"], reverse=True):
        body = _pol_body(r.get("body"))
        what = r.get("what") or ""
        if POL_SKIP_BODY.search(body) or (body.lower().startswith("supreme") and not r.get("cos")):
            continue
        if POL_STATE.search(body) and not r.get("cos"):
            continue
        if POL_STAT.search(what) or (r["status"] == "pending" and POL_SPEC.search(what) and not r.get("when_txt")):
            continue
        t = tok(f"{what} {r.get('title', '')}")
        same = next((o for o in out if o["body"] == body and o["status"] == r["status"]
                     and (o["_t"] & t & _KEY or len(o["_t"] & t) >= max(3, 0.4 * min(len(o["_t"]), len(t))))), None)
        if same:
            same["n"] += 1
            same["cos"] = sorted(set(same.get("cos") or []) | set(r.get("cos") or []))[:8]
            same["ids"].append(r["uid"])  # (its words are not added: that snowballed into merging unrelated decisions)
            continue
        out.append(dict(r, body=body, n=1, _t=t, ids=[r["uid"]]))
    return out


def clean_policy(data, cache):
    """Decisions and awaited decisions, one line each: a rule pass always runs, then one AI pass per change merges
    reports worded differently and drops what isn't a decision (fast models only)."""
    rows = _pre_clean_policy(data.get("policy", []))
    keep = ("date", "status", "body", "what", "sectors", "cos", "link", "when_txt", "n")
    data["policy_clean"] = [{k: r.get(k) for k in keep} for r in rows]
    if not rows:
        return
    key = hashlib.md5("|".join(sorted(u for r in rows for u in r["ids"])).encode()).hexdigest()[:12]
    old = cache.get("policy_clean") or {}
    if old.get("k") == key:
        data["policy_clean"] = old["out"]
        return
    pool = C.Pool.picked([("backup", "qwen/qwen3.8-27b"), ("mistral", "mistral-medium-latest"),  # small jobs: Mistral's
                          ("ai", "gemini-flash-latest"), ("nvidia", "minimaxai/minimax-m3.1-flash")], wait=150)  # big monthly allowance
    # one small request per group of bodies (big regulators alone, the rest together), so a slow model still answers
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault(r["body"] if r["body"] in ("RBI", "SEBI", "TRAI", "Cabinet") else "other", []).append(i)
    text = ""
    for g, ids in groups.items():
        lines = "\n".join(f"{i} | {rows[i]['status']} | {rows[i]['date']} | {rows[i]['body']} | {rows[i].get('what', '')}" for i in ids)
        try:
            t, _ = pool.ask(POLICY_PROMPT.format(rows=lines), label=f"cleaning {len(ids)} decisions ({g})")
            text += "\n" + t
        except C.AIError as e:
            say(f"  decisions: AI clean-up waits ({g}): {str(e)[:60]} - rule pass kept for these")
            text += "\n" + "\n".join(f"{rows[i]['status']} | {rows[i]['body']} | {rows[i].get('what', '')} | "
                                      f"{rows[i].get('sectors') or ''} | {i}" for i in ids)
    out = []
    for ln in text.splitlines():
        p = [x.strip().strip("*") for x in ln.strip().strip("|").split("|")]
        if len(p) < 5 or p[0].lower() not in ("decided", "pending"):
            continue
        src = [rows[int(i)] for i in re.findall(r"\d+", p[4]) if int(i) < len(rows)]
        if not src:
            continue
        new = max(src, key=lambda r: r["date"])
        out.append({"date": new["date"], "status": p[0].lower(), "body": _pol_body(p[1]), "what": p[2][:140],
                    "sectors": p[3][:80], "cos": sorted({c for r in src for c in (r.get("cos") or [])})[:8],
                    "link": new.get("link", ""), "when_txt": next((r.get("when_txt") for r in src if r.get("when_txt")), ""),
                    "n": sum(r["n"] for r in src)})
    if not out:
        say(f"  decisions: AI clean-up came back empty - using the rule pass ({len(rows)} items)")
        return
    data["policy_clean"] = sorted(out, key=lambda r: r["date"], reverse=True)
    cache["policy_clean"] = {"k": key, "out": data["policy_clean"]}
    say(f"  decisions: {len(data.get('policy', []))} news items -> {len(rows)} after the rule pass -> {len(out)} decisions")


# ============================================================================ screening: noise out, sizes checked

FIRM = re.compile(r"(?i)securities|capital|broking|brokers|financial|finance|equities|research|investments|advisors|"
                  r"wealth|bank|partners|sachs|stanley|lynch|jefferies|citi|clsa|hsbc|ubs|nomura|macquarie|bernstein|"
                  r"jp ?morgan|bofa|kotak|nuvama|emkay|ambit|elara|geojit|motilal|mofsl|icici|hdfc|axis|anand rathi|"
                  r"choice|pl capital|\bjm\b|incred|ventura|dolat|prabhudas|systematix|antique|iifl|centrum|sharekhan|"
                  r"\bsbi|\bbob\b|investec|mirae|goldman|barclays|deutsche|wedbush|mizuho|stifel|oddo|pareto|riley|"
                  r"seaport|litchfield|lake street|bernstein|morningstar|crisil|asian markets|maybank|daiwa|smc|"
                  r"religare|angel|5paisa|bajaj broking|lkp|arihant|sbicap|monarch|ashika|ventura|yes sec|hem sec|"
                  r"edelweiss|phillip|keynote|bp wealth|reliance sec|ajcon|marwadi|stoxbox|mehta|samco|globe|hensex")
TECH = re.compile(r"(?i)stop[- ]?loss|\bSL\b|intraday|near[- ]term|short[- ]term|technical|breakout|chart|momentum|"
                  r"stocks? to buy (today|tomorrow|this week|now)|top \d+ stocks|futures|trading (idea|call|pick)|"
                  r"buy or sell|\bF&O\b|options? strateg|swing")
QUANT = re.compile(r"(?i)(upgraded|downgraded) to (strong )?(buy|sell|hold)|strong sell|mojo|"
                   r"(technical|fundamental|valuation|financial)s? (improve|deteriorat|weak|trend)")
INIT = re.compile(r"(?i)initiat|start(s|ed|ing)? (coverage|at|with)|begin(s|ning)? coverage|coverage (on|of)|new coverage")
CREDIT = re.compile(r"(?i)crisil|icra|\bcare\b|india ratings|ind-?ra|moody|s&p|fitch|acuit|brickwork|infomerics|credit|bond|ncd|\bAA|\bA\+|\bBBB")
TOP_JOB = re.compile(r"(?i)\b(ceo|md|managing director|cfo|coo|cto|chairman|chairperson|chief|promoter|founder|"
                     r"whole[- ]time|president|head|vice chairman|executive director)\b")
JUNK = re.compile(r"(?i)stock split|\b1:\d+ split|bonus (issue|shares?)|record date|\bdrhp\b|\bipo\b|anchor (book|investors)|"
                  r"value trap|should you|what does .* mean|is it time|worth buying")


def _crore(text):
    """The largest money amount in a text, in Rs crore (None if none). Only amounts with a unit (crore, lakh, million,
    billion) count - a share price or a per-unit figure isn't the size of the event."""
    best = None
    for m in re.finditer(r"(?i)([\d,]+(?:\.\d+)?)\s*(lakh crore|lakh cr|crores?|cr\b|lakhs?|million|mn\b|billion|bn\b)", text or ""):
        try:
            v = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        u = m.group(2).lower()
        before, after = (text or "")[max(0, m.start() - 8):m.start()], (text or "")[m.end():m.end() + 10]
        money = re.search(r"(?i)(rs\.?|inr|₹|\$|usd|us\$)\s*$", before) or re.match(r"(?i)\s*(rupees|dollars|usd)", after)
        if not u.startswith("cr") and not money:
            continue  # "13 lakh units", "1.25 million tonnes" - not money
        usd = bool(re.search(r"(?i)(\$|usd|us\$|dollar)\s*$", (text or "")[max(0, m.start() - 6):m.start()])) or \
            bool(re.match(r"(?i)\s*(usd|dollars?)", (text or "")[m.end():m.end() + 9]))
        fx = 85 if usd else 1
        v = v * 1e5 if u.startswith("lakh c") else v if u.startswith("cr") else v / 100 if u.startswith("lakh") else \
            v * fx / 10 if u in ("million", "mn") else v * fx * 100
        best = v if best is None else max(best, v)
    return best


FOREIGN = re.compile(r"(?i)ad-hoc-news|investing\.com|nasdaq|nyse|\$\d|usd \d|€|\bAG\b|\bInc\b|-- rating set")
_DIRN = None


def _indian(name):
    """Is this name a company in our directory of Indian listed companies?"""
    global _DIRN
    if _DIRN is None:
        try:
            import directory as DIR
            _DIRN = {C.norm(v["n"]) for k, v in DIR.load().items() if k != "_meta" and v.get("n")}
        except Exception:
            _DIRN = set()
    n = C.norm(name)
    return len(n) > 2 and any(d == n or (len(n) > 4 and d.startswith(n)) for d in _DIRN)


THREAT = re.compile(r"(?i)blacklist|debar|\bban|licen[cs]e|shut|suspend|cancel|revok|closure|seal")


REVIEW_PIVOTS = """You check a list of company news items before they are shown to an investor as "pivots" - events that
can change how the market values the company. For each, the company's size is given (annual revenue and market value,
Rs crore). DROP an item only when it is clearly not material; when unsure, KEEP.
DROP:
- court, arbitration, tax or regulatory cases where the money at stake is plainly tiny for the company (a consumer-court
  case, a fine or demand of a few crore against thousands of crore of revenue) and nothing threatens a licence, plant,
  product or key contract.
- orders, acquisitions, capex or fund-raises whose stated amount is tiny for the company (well under 1% of revenue).
- independent / nominee director changes; brokerage buy / sell ratings and automated stock scores; stock splits, bonus,
  dividends; IPO or listing news of other companies; opinion pieces and "should you buy" articles; sector news that
  only mentions the company; launches of a single routine product; credit ratings merely reaffirmed.
KEEP (these are pivots):
- credit rating upgrades / downgrades / watch changes (CRISIL, ICRA, CARE, S&P, Moody's, Fitch...), demergers,
  mergers, buybacks, open offers, promoter or large stake changes, entry into a new business or market, plant
  commissioning, USFDA / regulatory approvals or rejections, CEO / MD / CFO / chairman changes, large guidance changes.
- deals whose size isn't stated, unless obviously trivial.
Answer one line per item, nothing else:  id | KEEP or DROP | reason (max 10 words)

ITEMS:
"""


def screen(idx, cache, review_limit=300, minutes=8):
    """Takes out what isn't a real pivot or a real broker call. Rule checks first, then the company's size, then a
    review by the stronger AI of what is left (each pivot is reviewed once; what is dropped stays dropped)."""
    out = cache.setdefault("screened_out", {})
    if not cache.get("review_v2"):  # the first review was too strict (it dropped credit ratings, demergers): check again
        try:
            from pathlib import Path
            back = json.loads((Path(__file__).parent / "tools" / "restore_pivots.json").read_text(encoding="utf-8"))
        except Exception:
            back = []
        for r in back:
            if out.pop(r["uid"], None) is not None:
                r.pop("rv", None)
                idx["pivots"][r["uid"]] = r
        for u in [u for u, v in out.items() if v.startswith("review")]:
            out.pop(u)
        for r in idx["pivots"].values():
            r.pop("rv", None)
        cache["review_v2"] = True
    try:
        import fundamentals
        F = fundamentals.load()
    except Exception:
        F = {}

    def size(r):
        f = F.get(str(r.get("code") or "")) or {}
        return max(f.get("rev") or 0, f.get("ttm_rev") or 0), f.get("mcap") or 0

    def drop(k, uid, why):
        out[uid] = why
        idx[k].pop(uid, None)

    # broker calls
    for uid, r in list(idx["calls"].items()):
        b, co, title = (r.get("broker") or "").strip(), r.get("company") or "", r.get("title") or ""
        text = f"{title} {r.get('why', '')}"
        if b in ("", "-") and not QUANT.search(text):
            drop("calls", uid, "no broker named"); continue
        if b and (C.norm(b)[:6] == C.norm(co)[:6] or C.norm(b) in C.norm(co)):
            drop("calls", uid, "the company itself, not a broker"); continue
        if not r.get("code") and (co in ("", "-") or FOREIGN.search(title) or not _indian(co)):
            drop("calls", uid, "not an Indian listed company"); continue
        if QUANT.search(text) and not FIRM.search(b):
            r["kind"] = "quant"
        elif TECH.search(text) or (b and not FIRM.search(b) and re.fullmatch(r"[A-Z][a-z]+( [A-Z][a-z]+){1,2}", b)):
            r["kind"] = "technical"
        else:
            r["kind"] = "research"
        if r.get("action") == "initiate" and not INIT.search(text):
            r["action"] = "new call"

    # pivots: rules, then size
    for uid, r in list(idx["pivots"].items()):
        if r.get("src"):  # from a concall or an investor deck: the company's own words, already filtered
            continue
        what, title, typ = r.get("what") or "", r.get("title") or "", (r.get("type") or "").lower()
        both = f"{what} {title}"
        if not r.get("company") or r["company"] == "-":
            drop("pivots", uid, "no company"); continue
        if typ == "rating" and not CREDIT.search(both):
            drop("pivots", uid, "a brokerage rating or stock score - see Broker calls"); continue
        if QUANT.search(both):
            drop("pivots", uid, "automated stock score"); continue
        if typ == "management" and not TOP_JOB.search(what):
            drop("pivots", uid, "not a top-management change"); continue
        if JUNK.search(what) or re.search(r"(?i)value trap|should you|what does .* mean|stock split|bonus issue|record date", title):
            drop("pivots", uid, "routine or opinion, not a pivot"); continue
        amts = [a for a in (_crore(what), _crore(title)) if a is not None]
        amt = max(amts) if amts else None
        rev, cap = size(r)
        if amt is not None and not THREAT.search(both) and (rev or cap) and amt < 0.01 * rev and amt < 0.005 * cap and typ in (
                "legal", "m&a", "funding", "order", "debt reduction & fund-raising"):
            drop("pivots", uid, f"Rs {amt:g} crore is small for a company of this size"); continue

    # what is left: one review by the stronger AI, newest first, a few batches per update
    todo = sorted((r for r in idx["pivots"].values() if not r.get("src") and not r.get("rv")),
                  key=lambda r: r["date"], reverse=True)[:review_limit]
    if not todo:
        return
    try:  # Qwen 3.8 on Groq first (31 of 31 right in the 29 Nov test, in seconds), Nemotron and Gemini after it
        pool = C.Pool.picked([("backup", "qwen/qwen3.8-27b")], then=C.Pool(quality=True), wait=120)
    except C.AIError:
        return
    stop = time.time() + minutes * 60
    kept = dropped = 0
    for i in range(0, len(todo), 50):
        if time.time() > stop:
            break
        batch = todo[i:i + 50]
        lines = []
        for j, r in enumerate(batch):
            rev, cap = size(r)
            sz = f"revenue Rs {rev:,.0f} cr, market value Rs {cap:,.0f} cr" if rev or cap else "size not known"
            lines.append(f"[{j}] {r['company']} ({sz}) | {r.get('type', '')}: {r.get('what', '')} | headline: {r.get('title', '')[:160]}")
        try:
            text, _ = pool.ask(REVIEW_PIVOTS + "\n".join(lines), label=f"checking pivots {i + 1}-{i + len(batch)} of {len(todo)}")
        except C.AIError as e:
            say(f"  pivot review stopped: {str(e)[:100]}")
            break
        for ln in text.splitlines():
            m = re.match(r"\s*\|?\s*\**\[?(\d+)\]?[^|]*\|\s*\**(KEEP|DROP)\**\s*\|?\s*(.*)", ln, re.I)
            if not m or int(m.group(1)) >= len(batch):
                continue
            r = batch[int(m.group(1))]
            if m.group(2).upper() == "DROP":
                drop("pivots", r["uid"], "review: " + m.group(3).strip()[:80]); dropped += 1
            else:
                r["rv"] = 1; kept += 1
    say(f"  pivots checked for size and relevance: {kept} kept, {dropped} dropped")


# ============================================================================ one name, one sector, no repeats

STOP = {"acquired", "acquiring", "acquire", "acquisition", "stake", "crore", "percent", "company", "plans", "plan",
        "launch", "launches", "launched", "order", "orders", "worth", "with", "from", "into", "after", "over", "will",
        "secures", "secured", "wins", "bags", "receives", "received", "announces", "announced", "share", "shares", "india",
        "indian", "limited", "this", "that", "their", "billion", "million", "lakh", "stock", "rs", "for", "the", "and"}


def _tokens(t):
    out = set()
    for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}|\d[\d,.]*", t or ""):
        if w[0].isdigit():
            try:
                v = float(w.replace(",", ""))
                if v >= 10:
                    out.add(f"#{round(v)}")
            except ValueError:
                pass
        elif w.lower() not in STOP:
            out.add(w.lower())
    return out


def norm_quarter(q, date):
    m = re.search(r"Q\s*([1-4])\D{0,6}?FY\s*'?(\d{2,4})", q or "", re.I)
    if m:
        return f"Q{m.group(1)} FY{int(m.group(2)) % 100:02d}"
    d = dt.date.fromisoformat(date)
    m2 = re.search(r"(june|september|sept|december|march)\s+quarter", q or "", re.I)
    if m2:
        end = {"june": 6, "september": 9, "sept": 9, "december": 12, "march": 3}[m2.group(1).lower()]
    else:  # the quarter that just ended before the report
        end = {1: 12, 2: 12, 3: 12, 4: 3, 5: 3, 6: 3, 7: 6, 8: 6, 9: 6, 10: 9, 11: 9, 12: 9}[d.month]
    year = d.year - (1 if end == 12 and d.month < 12 else 0)
    qn = {6: 1, 9: 2, 12: 3, 3: 4}[end]
    fy = year + (1 if end in (6, 9, 12) else 0)
    return f"Q{qn} FY{fy % 100:02d}"


def _days(a, b):
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)


def tidy(idx, cache):
    """Canonical company names + sectors; repeated facts merged (also cleans what was stored before)."""
    from names import Resolver
    R = Resolver(cache)
    every = [r for k in ("results", "orders", "calls", "pivots") for r in idx[k].values()]
    for r in every:  # bare BSE file names from early concall pivots -> full address
        if r.get("link") and not r["link"].startswith("http"):
            r["link"] = C.BSE_PDF[0] + r["link"]
    R.classify_unknown([r["company"] for r in every])
    for r in every:
        name, code = R.resolve(r["company"])
        r["company"], r["code"] = name, code
        r["sector"] = R.sector(name, fallback=r.get("sector", ""))
    key = lambda r: r["code"] or C.norm(r["company"])
    # results: one per company and quarter, gaps filled from the other copies
    best = {}
    for uid, r in sorted(idx["results"].items(), key=lambda kv: kv[1]["date"]):
        r["quarter"] = norm_quarter(r.get("quarter", ""), r["date"])
        k = (key(r), r["quarter"])
        if k in best:
            keep = best[k]
            for f, v in r.items():
                if keep.get(f) in (None, "") and v not in (None, ""):
                    keep[f] = v
            del idx["results"][uid]
        else:
            best[k] = r
    # orders: same company, same value, within 15 days
    seen = []
    for uid, r in sorted(idx["orders"].items(), key=lambda kv: kv[1]["date"]):
        v = round(r["value"]) if r.get("value") else None
        if any(key(o) == key(r) and v and v == ov and _days(o["date"], r["date"]) <= 15 for o, ov in seen) or \
           any(key(o) == key(r) and not v and len(_tokens(o.get("what")) & _tokens(r.get("what"))) >= 2 for o, ov in seen):
            del idx["orders"][uid]
        else:
            seen.append((r, v))
    # broker calls: same broker on the same company within a week - keep the latest
    latest = {}
    for uid, r in sorted(idx["calls"].items(), key=lambda kv: kv[1]["date"], reverse=True):
        k = (C.norm(r.get("broker", "")), key(r))
        if k in latest and _days(latest[k]["date"], r["date"]) <= 7:
            del idx["calls"][uid]
        else:
            latest[k] = r
    # pivots: the same event reported on several days / in different words
    kept = []
    for uid, r in sorted(idx["pivots"].items(), key=lambda kv: (kv[1]["date"], -(kv[1].get("imp") or 0))):
        tr = _tokens(r["what"]) | _tokens(r.get("why"))
        dup = None
        for o in kept:
            if key(o) == key(r) and _days(o["date"], r["date"]) <= 10:
                shared = _tokens(o["what"]) & _tokens(r["what"])
                if len(shared) >= 2 or (len(shared) >= 1 and o.get("type") == r.get("type")) or \
                   len((_tokens(o["what"]) | _tokens(o.get("why"))) & tr) >= 3:
                    dup = o
                    break
        if dup:
            if (r.get("imp") or 0) > (dup.get("imp") or 0):
                dup["imp"] = r["imp"]
            for f in ("theme", "why", "src"):
                if not dup.get(f) and r.get(f):
                    dup[f] = r[f]
            del idx["pivots"][uid]
        else:
            kept.append(r)


# ============================================================================ results calendar (BSE)

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def meeting_date(text):
    t = re.sub(r"\s+", " ", text)
    m = re.search(r"(?:held|scheduled|convened|on|dated)\s*(?:on\s*)?(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t, re.I)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return dt.date(y, mo, d)
        except ValueError:
            return None
    m = re.search(r"(?:held|scheduled|convened|\bon)\s*(?:on\s*)?(?:\w+day,?\s*)?(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9}),?\s+(\d{4})",
                  t, re.I)
    if m and m.group(2)[:3].lower() in MONTHS:
        try:
            return dt.date(int(m.group(3)), MONTHS[m.group(2)[:3].lower()], int(m.group(1)))
        except ValueError:
            return None
    m = re.search(r"(?:held|scheduled|\bon)\s*(?:on\s*)?(?:\w+day,?\s*)?([A-Za-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", t, re.I)
    if m and m.group(1)[:3].lower() in MONTHS:
        try:
            return dt.date(int(m.group(3)), MONTHS[m.group(1)[:3].lower()], int(m.group(2)))
        except ValueError:
            return None
    return None


def update_calendar(days=10):
    """Board meetings called to approve results, from BSE filings. Once every ~6 hours."""
    data = load(TRACK_FILE, {})
    data.setdefault("calendar", [])
    now = dt.datetime.now(IST)
    last = data.get("calendar_fetched", "")
    if last and now.isoformat() < (dt.datetime.fromisoformat(last) + dt.timedelta(hours=6)).isoformat():
        return
    to = now.date()
    if data["calendar"]:
        days = min(days, 3)          # older filings were read on earlier runs
    rows = C.bse_query(to - dt.timedelta(days=days), to, "-1", cat="Board Meeting", budget=240)
    lib = C.load_lib()
    seen = {r["uid"]: r for r in data["calendar"]}
    for row in rows:
        text = " ".join(str(row.get(k) or "") for k in ("NEWSSUB", "HEADLINE", "MORE"))
        if not re.search(r"result", text, re.I):
            continue
        d = meeting_date(text)
        if not d or d < to - dt.timedelta(days=3) or d > to + dt.timedelta(days=60):
            continue
        code = str(row.get("SCRIP_CD"))
        uid = f"{code}|{d}"
        seen[uid] = {"uid": uid, "code": code, "company": (row.get("SLONGNAME") or "").strip() or code,
                     "when": d.isoformat(), "sector": lib["sectors"].get(code, "")}
    keep = (to - dt.timedelta(days=3)).isoformat()
    data["calendar"] = sorted([r for r in seen.values() if r["when"] >= keep], key=lambda r: (r["when"], r["company"]))
    data["calendar_fetched"] = now.isoformat(timespec="minutes")
    TRACK_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    say(f"  results calendar: {len([r for r in data['calendar'] if r['when'] >= to.isoformat()])} upcoming board meetings")


# ============================================================================ prices (no AI)

# symbol, name, group, unit, sectors it matters for (and how)
SERIES = [
    ("^NSEI", "Nifty 50", "India indices", "pts", ""),
    ("^NSEBANK", "Nifty Bank", "India indices", "pts", "Banks"),
    ("^CNXIT", "Nifty IT", "India indices", "pts", "IT & Software"),
    ("^CNXAUTO", "Nifty Auto", "India indices", "pts", "Automobiles"),
    ("^CNXPHARMA", "Nifty Pharma", "India indices", "pts", "Pharma & Healthcare Products"),
    ("^CNXFMCG", "Nifty FMCG", "India indices", "pts", "FMCG & Food"),
    ("^CNXMETAL", "Nifty Metal", "India indices", "pts", "Metals & Mining"),
    ("^CNXREALTY", "Nifty Realty", "India indices", "pts", "Real Estate"),
    ("^CNXENERGY", "Nifty Energy", "India indices", "pts", "Oil & Gas"),
    ("^CNXINFRA", "Nifty Infra", "India indices", "pts", "Construction & Infrastructure"),
    ("^CNXPSUBANK", "Nifty PSU Bank", "India indices", "pts", "Banks"),
    ("NIFTYMIDCAP150.NS", "Nifty Midcap 150", "India indices", "pts", ""),
    ("NIFTYSMLCAP250.NS", "Nifty Smallcap 250", "India indices", "pts", ""),
    ("^CNXPSE", "Nifty PSE", "India indices", "pts", "Government-owned companies: PSU banks, oil, power, defence"),
    ("^CNXCONSUM", "Nifty India Consumption", "India indices", "pts", "FMCG & Food, Automobiles, Consumer Durables, Retail"),
    ("^INDIAVIX", "India VIX (fear gauge)", "India indices", "pts", "Expected Nifty swings over the next month: high = nervous market, costlier options"),
    ("BZ=F", "Brent crude", "Energy", "$/bbl", "Oil & Gas: refiners & OMCs gain when it falls; paints, tyres, aviation, chemicals use it as raw material"),
    ("NG=F", "Natural gas (US)", "Energy", "$/MMBtu", "Fertilisers & Agrochemicals, city gas, Power & Utilities"),
    ("CALC:CRACK", "Refining margin (3-2-1 crack)", "Energy", "$/bbl", "Refiners: Reliance, BPCL, HPCL, IOC, MRPL, CPCL - what turning 3 barrels of crude into 2 of petrol and 1 of diesel earns (US prices; Singapore margins move with it)"),
    ("TTF=F", "Natural gas (Europe TTF)", "Energy", "€/MWh", "Sets imported LNG prices: Petronet LNG, GAIL, city gas (IGL, MGL, Gujarat Gas), fertilisers"),
    ("JKM=F", "LNG (Asia JKM)", "Energy", "$/MMBtu", "Spot LNG India buys: Petronet LNG volumes, city gas margins, gas-based power and fertilisers"),
    ("BWET", "Tanker freight (crude & product)", "Shipping & freight", "$", "Breakwave tanker fund - holds freight futures for VLCC crude tankers (Middle East-China) and product tankers. Rising = higher charter rates for Great Eastern Shipping, SCI"),
    ("BDRY", "Dry bulk freight (Capesize, Panamax)", "Shipping & freight", "$", "Breakwave dry bulk fund - holds freight futures for ships carrying iron ore, coal, grain. Great Eastern Shipping's dry bulk fleet; cost of coal and ore imports"),
    ("DREWRY:WCI", "Container freight (Drewry WCI)", "Shipping & freight", "$ per 40ft", "Drewry World Container Index, weekly. High rates: costlier for exporters (textiles, chemicals, auto parts), better for SCI's liners, container ports and logistics"),
    ("CT=F", "Cotton", "Agri", "US¢/lb", "Textiles & Apparel: cotton is the main raw material for spinners"),
    ("SB=F", "Sugar", "Agri", "US¢/lb", "Agri & Sugar: export realisations of sugar mills"),
    ("ZW=F", "Wheat", "Agri", "US¢/bu", "FMCG & Food: flour-based food makers"),
    ("KC=F", "Coffee", "Agri", "US¢/lb", "FMCG & Food: coffee plantation & beverage companies"),
    ("ZL=F", "Soybean oil", "Agri", "US¢/lb", "Edible oils (AWL Agri, Patanjali Foods, Gokul Agro) and FMCG; moves with palm oil, India's main edible oil import"),
    ("ZM=F", "Soybean meal", "Agri", "$/short ton", "Poultry and cattle feed: Venky's, Godrej Agrovet - feed is most of a broiler's cost"),
    ("ZC=F", "Corn (maize)", "Agri", "US¢/bu", "Starch and grain ethanol (Gulshan Polyols, Sukhjit, distilleries), poultry feed"),
    ("CC=F", "Cocoa", "Agri", "$/t", "Chocolate and confectionery: Nestlé India, Hershey's / Mondelez suppliers"),
    ("HRC=F", "Steel (US hot-rolled coil)", "Metals", "$/t", "Metals & Mining (steel makers); Automobiles, Capital Goods, Consumer Durables use steel"),
    ("TIO=F", "Iron ore", "Metals", "$/t", "Mining (NMDC, Lloyds Metals) gain; steelmakers without captive mines (JSW Steel) pay more"),
    ("HG=F", "Copper", "Metals", "$/lb", "Metals & Mining (Hindustan Copper, Vedanta); Electrical & Electronics, cables, wires"),
    ("ALI=F", "Aluminium", "Metals", "$/t", "Metals & Mining (Hindalco, Nalco, Vedanta); Auto Components, packaging"),
    ("ZNC=F", "Zinc", "Metals", "$/t", "Hindustan Zinc, Vedanta (miners gain); galvanising cost for steel pipes and towers"),
    ("LED=F", "Lead", "Metals", "$/t", "Batteries: Exide, Amara Raja - lead is most of a lead-acid battery's cost; recyclers (Gravita)"),
    ("GC=F", "Gold", "Metals", "$/oz", "Jewellery retailers, gold-loan NBFCs (Muthoot, Manappuram)"),
    ("SI=F", "Silver", "Metals", "$/oz", "Hindustan Zinc; solar & electronics"),
    ("INR=X", "US dollar / rupee", "Currency & rates", "Rs per $", "IT & Software and Pharma export earnings rise with a weaker rupee; importers and Oil & Gas lose"),
    ("EURINR=X", "Euro / rupee", "Currency & rates", "Rs per €", "Exporters to Europe: textiles, auto components, chemicals"),
    ("DX-Y.NYB", "Dollar index", "Currency & rates", "index", "A strong dollar usually means FII outflows from India"),
    ("^TNX", "US 10-year yield", "Currency & rates", "%", "Higher US yields pull money out of emerging markets; IT valuations"),
    ("^GSPC", "S&P 500", "Global", "pts", "IT & Software (US clients), global risk mood"),
    ("^IXIC", "Nasdaq", "Global", "pts", "IT & Software"),
    ("^HSI", "Hang Seng", "Global", "pts", "China demand for metals & chemicals"),
    ("^SOX", "Semiconductor index (US)", "Global", "pts", "Electronics manufacturing (Dixon, Kaynes, Syrma), chip-design services (Tata Elxsi, L&T Tech)"),
    ("LIT", "Lithium & battery stocks", "Global", "$", "EV and battery chain: battery makers, EV two-wheelers, BESS - lithium price mood"),
]


def _session():
    if C.cffi is not None:
        return C.cffi.Session(impersonate="chrome")
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = C.BROWSER_HEADERS.get("User-Agent", "Mozilla/5.0")
    return s


def fetch_one(sess, sym):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
    for host in ("query1", "query2"):
        try:
            r = sess.get(url.replace("query1", host), params={"range": "1y", "interval": "1d"}, timeout=25)
            if r.status_code != 200:
                continue
            res = r.json()["chart"]["result"][0]
            ts = res.get("timestamp") or []
            closes = res["indicators"]["quote"][0].get("close") or []
            pts = [[dt.datetime.fromtimestamp(t, IST).strftime("%Y-%m-%d"), round(c, 4)]
                   for t, c in zip(ts, closes) if c is not None]
            if len(pts) > 5:
                return pts
        except Exception:
            continue
    return None


def _crack(sess):
    """US 3-2-1 crack spread, $/bbl: (2 x petrol + 1 x diesel - 3 x crude) / 3, from NYMEX futures."""
    rb, ho, cl = (dict(fetch_one(sess, s) or []) for s in ("RB=F", "HO=F", "CL=F"))
    days = sorted(set(rb) & set(ho) & set(cl))
    return [[d, round((2 * rb[d] * 42 + ho[d] * 42 - 3 * cl[d]) / 3, 2)] for d in days] or None


def _drewry(sess, prev_pts):
    """Drewry World Container Index ($ per 40ft), published each Thursday; we keep our own weekly history."""
    try:
        r = sess.get("https://www.drewry.co.uk/supply-chain-advisors/supply-chain-expertise/world-container-index-assessed-by-drewry", timeout=30)
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))
        d = re.search(r"assessment for \w+, (\d{1,2} \w{3} \d{4})", t)
        v = re.search(r"World Container Index \(WCI\)[^$]{0,160}?to \$([\d,]+) per 40ft", t)
        if not d or not v:
            return None
        day = dt.datetime.strptime(d.group(1), "%d %b %Y").strftime("%Y-%m-%d")
        val = float(v.group(1).replace(",", ""))
        pts = [p for p in (prev_pts or []) if p[0] != day]
        m = re.search(r"(increased|decreased|rose|fell|dropped|climbed)\s+(\d+(?:\.\d+)?)%\s+to \$", t)
        if not pts and m:  # first reading: the week before, from the stated change
            ch = float(m.group(2)) / 100 * (1 if m.group(1) in ("increased", "rose", "climbed") else -1)
            pts = [[(dt.date.fromisoformat(day) - dt.timedelta(days=7)).isoformat(), round(val / (1 + ch))]]
        return sorted(pts + [[day, val]])[-260:]
    except Exception:
        return None


def update_markets():
    old = load(MARKET_FILE, {"series": []})
    prev = {s["sym"]: s for s in old.get("series", [])}
    sess = _session()
    out, ok = [], 0
    for sym, name, group, unit, note in SERIES:
        if sym == "CALC:CRACK":
            pts = _crack(sess)
        elif sym == "DREWRY:WCI":
            pts = _drewry(sess, (prev.get(sym) or {}).get("pts"))
        else:
            pts = fetch_one(sess, sym)
        if pts:
            ok += 1
        elif sym in prev:
            pts = prev[sym]["pts"]
        else:
            continue
        out.append({"sym": sym, "name": name, "group": group, "unit": unit, "note": note, "pts": pts})
        time.sleep(0.3)
    if ok:
        MARKET_FILE.write_text(json.dumps({"updated": dt.datetime.now(IST).isoformat(timespec="minutes"),
                                           "series": out}, ensure_ascii=False), encoding="utf-8")
    say(f"  prices: {ok} of {len(SERIES)} series refreshed")


def market_fx():
    d = load(MARKET_FILE, {"series": []})
    fx = {"usd": 88, "eur": 102}
    for s in d.get("series", []):
        if s["sym"] == "INR=X" and s["pts"]:
            fx["usd"] = round(s["pts"][-1][1])
        if s["sym"] == "EURINR=X" and s["pts"]:
            fx["eur"] = round(s["pts"][-1][1])
    return fx


# ============================================================================ week in review

def _review_pool(pool):
    """Reviews that join a week's or month's stories: MiniMax M3.1 (most thorough storylines in the 29 Nov test),
    then Nemotron, then Gemini's full models, then whatever the run was using."""
    try:
        return C.Pool.picked([("nvidia", "minimaxai/minimax-m3.1-flash"), ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b")],
                             then=C.Pool(quality=True), wait=360)
    except C.AIError:
        return pool or C.Pool()


def weekly_review(pool=None):
    """Once a week (first run on/after Sunday 18:00 IST): a review of the week's briefs."""
    now = dt.datetime.now(IST)
    data = load(WEEKLY_FILE, {"reviews": []})
    filled = False
    for r in data["reviews"]:  # scorecards for reviews written before scorecards existed
        if "sc" not in r:
            r["sc"] = scorecard(dt.date.fromisoformat(r["start"]), dt.date.fromisoformat(r["end"]))
            filled = True
    if filled:
        WEEKLY_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    week_end = (now - dt.timedelta(days=(now.weekday() - 6) % 7)).date()  # the latest Sunday
    if now.weekday() == 6 and now.hour < 18:
        week_end -= dt.timedelta(days=7)
    if any(r["end"] == week_end.isoformat() for r in data["reviews"]):
        return
    start = week_end - dt.timedelta(days=6)
    notes = []
    for i in range(7):
        d = start + dt.timedelta(days=i)
        f = C.DATA / "news" / f"{d.isoformat()}.json"
        if f.exists():
            b = json.loads(f.read_text(encoding="utf-8"))
            text = re.sub(r"<[^>]+>", " ", b.get("big", ""))
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                notes.append(f"### {b['label']}\n{text[:3500]}")
    if len(notes) < 3:
        return
    sc = scorecard(start, week_end)
    if sc:
        notes.insert(0, "### MARKET SCORECARD (closing prices, change over the week)\n" + _sc_text(sc))
    if data["reviews"]:
        prev = _section(data["reviews"][0]["html"], "Into next week")
        if prev:
            notes.append("### LAST WEEK'S WATCH-LIST\n" + prev)
    pool = _review_pool(pool)
    say("\nWriting the week in review ...")
    import news
    text = news.ask_fitted(pool, REVIEW_PROMPT.format(start=start.strftime("%d %b"), end=week_end.strftime("%d %b")),
                           notes, label="week in review")
    one = ""
    m = re.search(r"\*\*The week in one line:\*\*\s*(.+)", text)
    if m:
        one = m.group(1).strip()
        text = text.replace(m.group(0), "")
    data["reviews"] = ([{"end": week_end.isoformat(), "start": start.isoformat(), "one": one, "sc": sc,
                         "html": C.md(text)}] + data["reviews"])[:104]
    data.pop("mtd_for", None)  # a new week: the month-so-far review is rewritten
    WEEKLY_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


PERIOD_PROMPT = """You are a senior Indian equity strategist writing the {kind} REVIEW for {label}, using only the notes
below (weekly / monthly reviews in time order, then the company pivots recorded in the period).

Markdown, 300-400 words:
**The {unit} in one line:** <...>
### {steps}
(one line per {step}, in order, showing how the story moved from one {step} to the next - connect the dots: what
carried over, what reversed, what was new)
### What moved markets
(4-6 bullets)
### Themes that built up
(bullets: stories that developed over the {unit} - how they started, where they stand now)
### Sectors: who gained, who lost
(bullets)
### Companies that re-rated or de-rated
(bullets from the pivots: company, what changed, why it matters. Skip if none.)
### Into the next {unit}
(bullets: what to watch)

Index, commodity and currency moves must match the MARKET SCORECARD in the notes (closing prices).

NOTES:
"""


def _plain(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def period_reviews(pool=None):
    """After a month ends: a monthly review from that month's weekly reviews + pivots. After a quarter: a quarterly
    one from its monthly reviews. One AI request each, ~12 + 4 a year."""
    data = load(WEEKLY_FILE, {"reviews": []})
    data.setdefault("monthly", [])
    data.setdefault("quarterly", [])
    today = dt.datetime.now(IST).date()
    last_month_end = today.replace(day=1) - dt.timedelta(days=1)
    m_start = last_month_end.replace(day=1)
    m_key = m_start.strftime("%Y-%m")
    T = load(TRACK_FILE, {})
    import news
    if not any(r["key"] == m_key for r in data["monthly"]):
        weeks = [r for r in reversed(data["reviews"]) if m_start.isoformat() <= r["end"] <= last_month_end.isoformat()
                 or m_start.isoformat() <= r["start"] <= last_month_end.isoformat()]
        if len(weeks) >= 2:
            notes = [f"### Week {r['start']} to {r['end']}\n{r.get('one', '')}\n{_plain(r['html'])[:3000]}" for r in weeks]
            piv = [p for p in T.get("pivots", []) if m_key == p["date"][:7]]
            if piv:
                notes.append("### Pivots recorded this month\n" + "\n".join(
                    f"- {p['date']} {p['company']}: {p['what']}" + (f" ({p['why']})" if p.get("why") else "") for p in piv[:60]))
            sc = scorecard(m_start, last_month_end)
            if sc:
                notes.insert(0, "### MARKET SCORECARD (closing prices, change over the month)\n" + _sc_text(sc))
            pool = _review_pool(pool)
            label = m_start.strftime("%B %Y")
            say(f"\nWriting the monthly review for {label} ...")
            text = news.ask_fitted(pool, PERIOD_PROMPT.format(kind="MONTHLY", label=label, unit="month", steps="Week by week", step="week"), notes, label="monthly review")
            one, text = _split_one(text, "month")
            data["monthly"].insert(0, {"key": m_key, "label": label, "one": one, "sc": sc, "html": C.md(text)})
            data.pop("mtd", None)
            WEEKLY_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    # quarter just finished (Indian FY quarters: Apr-Jun = Q1)
    if last_month_end.month in (3, 6, 9, 12) and today.day <= 20:
        y0, m0 = last_month_end.year, last_month_end.month
        q_months = [f"{y0 if m0 - k > 0 else y0 - 1}-{(m0 - k - 1) % 12 + 1:02d}" for k in (2, 1, 0)]
        fy = last_month_end.year + (1 if last_month_end.month > 3 else 0)
        qn = {6: 1, 9: 2, 12: 3, 3: 4}[last_month_end.month]
        q_key = f"Q{qn} FY{fy % 100:02d}"
        if not any(r["key"] == q_key for r in data["quarterly"]):
            months = [r for r in reversed(data["monthly"]) if r["key"] in q_months]
            if len(months) >= 2:
                notes = [f"### {r['label']}\n{r.get('one', '')}\n{_plain(r['html'])[:3500]}" for r in months]
                q0 = dt.date(int(q_months[0][:4]), int(q_months[0][5:]), 1)
                qsc = scorecard(q0, last_month_end)
                if qsc:
                    notes.insert(0, "### MARKET SCORECARD (closing prices, change over the quarter)\n" + _sc_text(qsc))
                pool = _review_pool(pool)
                say(f"\nWriting the quarterly review for {q_key} ...")
                text = news.ask_fitted(pool, PERIOD_PROMPT.format(kind="QUARTERLY", label=q_key, unit="quarter", steps="Month by month", step="month"), notes, label="quarterly review")
                one, text = _split_one(text, "quarter")
                data["quarterly"].insert(0, {"key": q_key, "label": q_key, "one": one, "sc": qsc, "html": C.md(text)})
                WEEKLY_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


SC_PICK = ["Nifty 50", "Nifty Midcap 150", "Nifty Smallcap 250", "Nifty Bank", "Nifty IT", "Nifty Pharma", "Nifty Auto",
           "Nifty FMCG", "Nifty Metal", "Nifty Realty", "Nifty Energy", "Nifty PSU Bank", "Nifty Infra", "Nifty PSE", "Brent crude",
           "Refining margin (3-2-1 crack)", "Tanker freight (crude & product)", "Dry bulk freight (Capesize, Panamax)",
           "Container freight (Drewry WCI)",
           "Gold", "Silver", "Copper", "US dollar / rupee", "Dollar index", "US 10-year yield", "S&P 500", "Nasdaq", "Hang Seng"]


def scorecard(start, end):
    """Closing-price change of the main indices, commodities and currencies from the last close before `start`
    to the last close on or before `end` (no AI - straight from the price history)."""
    d = load(MARKET_FILE, {"series": []})
    by = {x["name"]: x for x in d.get("series", [])}
    out = []
    for name in SC_PICK:
        x = by.get(name)
        if not x or not x.get("pts"):
            continue
        before = [v for t, v in x["pts"] if t < start.isoformat()]
        upto = [(t, v) for t, v in x["pts"] if t <= end.isoformat()]
        if not before or not upto or upto[-1][0] < start.isoformat():
            continue
        a, (t1, b) = before[-1], upto[-1]
        out.append({"n": name, "g": x["group"], "u": x["unit"], "v": round(b, 2), "to": t1,
                    "c": round((b / a - 1) * 100, 1) if a else None, "d": round(b - a, 2)})
    return out


def _sc_text(sc):
    def chg(x):
        if x["u"] == "%":
            return f"{x['d'] * 100:+.0f} basis points"
        t = f"{x['c']:+.1f}%"
        return t + (" - rupee weaker" if x["d"] > 0 else " - rupee stronger") if x["n"] == "US dollar / rupee" else t
    return "\n".join(f"- {x['n']}: {x['v']:,} {x['u']} ({chg(x)})" for x in sc if x["c"] is not None)


def _section(html, title):
    """The bullet text under a heading of an earlier review."""
    m = re.search(rf"<h3>{re.escape(title)}</h3>(.*?)(?=<h3>|$)", html or "", re.S)
    import html as H
    return H.unescape(_plain(m.group(1)))[:1500] if m else ""


def month_so_far(pool=None):
    """During a month: a running 'month so far' review that joins its weeks together, rewritten after each new
    week in review (one AI request a week). Replaced by the full monthly review when the month ends."""
    data = load(WEEKLY_FILE, {"reviews": []})
    today = dt.datetime.now(IST).date()
    m_start = today.replace(day=1)
    weeks = [r for r in reversed(data["reviews"]) if r["end"] >= m_start.isoformat()]
    if not weeks:
        return
    upto = weeks[-1]["end"]
    if data.get("mtd_for") == upto and (data.get("mtd") or {}).get("key") == m_start.strftime("%Y-%m"):
        return
    notes = [f"### Week {r['start']} to {r['end']}\n{r.get('one', '')}\n{_plain(r['html'])[:3000]}" for r in weeks]
    end = dt.date.fromisoformat(upto)
    sc = scorecard(m_start, end)
    if sc:
        notes.insert(0, "### MARKET SCORECARD (closing prices, change so far this month)\n" + _sc_text(sc))
    T = load(TRACK_FILE, {})
    piv = [p for p in T.get("pivots", []) if p["date"] >= m_start.isoformat() and (p.get("rv") or p.get("src"))]
    if piv:
        notes.append("### Pivots recorded this month\n" + "\n".join(
            f"- {p['date']} {p['company']}: {p['what']}" + (f" ({p['why']})" if p.get("why") else "") for p in piv[:60]))
    import news
    pool = _review_pool(pool)
    label = f"{m_start.strftime('%B %Y')} so far (to {end.strftime('%d %b')})"
    say(f"\nWriting the month so far: {label} ...")
    text = news.ask_fitted(pool, PERIOD_PROMPT.format(kind="MONTH-SO-FAR", label=label, unit="month", steps="Week by week",
                                                      step="week"), notes, label="month so far")
    one, text = _split_one(text, "month")
    data["mtd"] = {"key": m_start.strftime("%Y-%m"), "label": label, "one": one, "sc": sc, "html": C.md(text), "live": True}
    data["mtd_for"] = upto
    WEEKLY_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _split_one(text, unit):
    m = re.search(rf"\*\*The {unit} in one line:\*\*\s*(.+)", text)
    if not m:
        return "", text
    return m.group(1).strip(), text.replace(m.group(0), "")


# ============================================================================ agenda: what's coming that can move Indian stocks

# Foreign companies whose results / events move Indian listed companies (link shown on the site)
GLOBAL_LINKS = {
    "BE": "Bloom Energy - MTAR Technologies (makes its fuel-cell units)",
    "NVDA": "Nvidia - AI demand read-through: Netweb Technologies, data-centre and IT services stocks",
    "MSFT": "Microsoft - AI/cloud capex read-through for Indian IT and data-centre plays",
    "GOOGL": "Alphabet - AI/cloud capex read-through for Indian IT and data-centre plays",
    "AMZN": "Amazon - cloud capex and retail demand read-through for Indian IT",
    "META": "Meta - AI capex read-through for data-centre plays",
    "ACN": "Accenture - demand outlook read-through for TCS, Infosys, HCLTech, Wipro",
    "CTSH": "Cognizant - demand read-through for Indian IT services",
    "TSM": "TSMC - semiconductor cycle read-through for Indian electronics and semiconductor plays",
    "WMT": "Walmart - orders for home-textile and apparel exporters (Welspun Living, Indo Count, Gokaldas)",
    "TGT": "Target - orders for home-textile exporters (Welspun Living, Indo Count, Himatsingka)",
    "COST": "Costco - US retail demand read-through for textile exporters",
    "GEV": "GE Vernova - power-equipment cycle: GE Vernova T&D India, Azad Engineering, Triveni Turbine",
    "BA": "Boeing - aerospace supply chain: Azad Engineering, Dynamatic, PTC Industries",
    "LLY": "Eli Lilly - GLP-1 drugs: read-through for Indian generic and CDMO pharma",
    "NVO": "Novo Nordisk - GLP-1 drugs: read-through for Indian generic and CDMO pharma",
    "UL": "Unilever - parent of Hindustan Unilever",
    "DEO": "Diageo - parent of United Spirits",
    "BTI": "British American Tobacco - large shareholder in ITC",
    "GSK": "GSK - parent of GlaxoSmithKline Pharmaceuticals (India)",
    "SNY": "Sanofi - parent of Sanofi India",
    "ABT": "Abbott - parent of Abbott India",
    "HON": "Honeywell - parent of Honeywell Automation India",
    "CMI": "Cummins - parent of Cummins India",
    "WHR": "Whirlpool - parent of Whirlpool of India",
    "LIN": "Linde - parent of Linde India",
    "CL": "Colgate-Palmolive - parent of Colgate-Palmolive (India)",
    "PG": "Procter & Gamble - parent of P&G Hygiene and Gillette India",
    "MMM": "3M - parent of 3M India",
    "TKR": "Timken - parent of Timken India",
    "BP": "BP - parent of Castrol India",
    "XOM": "ExxonMobil - crude and refining margins: Reliance, OMCs",
    "TSLA": "Tesla - EV demand read-through for Indian EV component makers",
}

# usual Indian release days (marked "usual date" on the site - exact days can shift)
INDIA_RULES = [
    (1, "Monthly auto sales (Maruti, M&M, Tata Motors, Bajaj, Hero...)", "india-data", "Automobiles, Auto Components"),
    (1, "HSBC India manufacturing PMI", "india-data", "Capital Goods, Metals, overall market"),
    (12, "India CPI inflation (MoSPI)", "india-data", "RBI rate expectations: Banks, NBFCs, Real Estate, Autos"),
    (14, "India WPI inflation", "india-data", "Input costs: Chemicals, Metals, FMCG margins"),
    (15, "India trade data (exports, imports, trade deficit)", "india-data", "Rupee; exporters (IT, Textiles, Pharma)"),
    (28, "India industrial production (IIP)", "india-data", "Capital Goods, Cement, Power, Metals"),
]

MACRO_NOTES = [
    (r"fomc|federal funds|fed chair|powell|fed ", "FII flows, rupee, IT & banks"),
    (r"cpi|inflation", "US rate expectations -> FII flows, IT stocks"),
    (r"non-farm|employment|unemployment|jobless", "US rate expectations -> FII flows"),
    (r"gdp", "global growth outlook"),
    (r"pmi|ism", "global demand: metals, chemicals, exporters"),
    (r"ecb|lagarde", "euro, exporters to Europe (textiles, auto components)"),
    (r"boj|ueda", "yen carry trade -> global risk appetite"),
    (r"retail sales", "US consumer demand: textile & apparel exporters"),
    (r"pce", "US inflation -> rate expectations"),
]


def _next_days(n):
    t = dt.datetime.now(IST).date()
    return [t + dt.timedelta(days=i) for i in range(n)]


def india_usual(days=14):
    out = []
    for d in _next_days(days):
        for day, what, kind, impact in INDIA_RULES:
            if d.day == day:
                out.append({"when": d.isoformat(), "what": what, "kind": kind, "impact": impact, "usual": True})
        if d.weekday() == 2:  # the Union Cabinet usually meets on Wednesdays; its agenda isn't published in advance
            out.append({"when": d.isoformat(), "what": "Union Cabinet meeting (usual day) - see decisions in the pipeline",
                        "kind": "india-policy", "impact": "sectors in the policy pipeline", "usual": True})
        # F&O monthly expiry: last Tuesday of the month (NSE)
        if d.weekday() == 1 and (d + dt.timedelta(days=7)).month != d.month:
            out.append({"when": d.isoformat(), "what": "NSE monthly F&O expiry", "kind": "india-data",
                        "impact": "volatility in heavily traded stocks", "usual": True})
        if d.month in (2, 5, 8, 11) and (d + dt.timedelta(days=1)).month != d.month:
            out.append({"when": d.isoformat(), "what": "India quarterly GDP data (usual: last working day)",
                        "kind": "india-data", "impact": "whole market; cyclicals", "usual": True})
    return out


def global_macro():
    """High-impact global releases (US, euro area, China, Japan, UK) for this week and next."""
    sess = _session()
    out = []
    for f in ("thisweek", "nextweek"):
        try:
            r = sess.get(f"https://nfs.faireconomy.media/ff_calendar_{f}.json", timeout=25)
            rows = r.json() if r.status_code == 200 else []
        except Exception:
            rows = []
        for e in rows:
            if e.get("impact") != "High" or e.get("country") not in ("USD", "EUR", "CNY", "JPY", "GBP"):
                continue
            try:
                when = dt.datetime.fromisoformat(e["date"]).astimezone(IST)
            except (KeyError, ValueError):
                continue
            title = f"{ {'USD': 'US', 'EUR': 'Euro area', 'CNY': 'China', 'JPY': 'Japan', 'GBP': 'UK'}[e['country']]} {e['title']}"
            note = next((n for pat, n in MACRO_NOTES if re.search(pat, e["title"], re.I)), "global markets")
            out.append({"when": when.strftime("%Y-%m-%d"), "time": when.strftime("%H:%M"), "what": title,
                        "kind": "global", "impact": note})
    return out


def global_companies(days=14):
    """Results dates of foreign companies with an Indian link (Nasdaq earnings calendar)."""
    sess = _session()
    out = []
    for d in _next_days(days):
        if d.weekday() > 4:
            continue
        try:
            r = sess.get("https://api.nasdaq.com/api/calendar/earnings", params={"date": d.isoformat()},
                         headers={"Accept": "application/json"}, timeout=25)
            rows = ((r.json().get("data") or {}).get("rows") or []) if r.status_code == 200 else []
        except Exception:
            rows = []
        for row in rows:
            sym = (row.get("symbol") or "").upper()
            if sym in GLOBAL_LINKS:
                name, _, link = GLOBAL_LINKS[sym].partition(" - ")
                t = row.get("time", "")
                # US after-market results land in the Indian morning of the next day
                land = d + dt.timedelta(days=1) if "after" in t else d
                out.append({"when": land.isoformat(), "what": f"{name} results",
                            "kind": "global-co", "impact": link,
                            "time": "before Indian open" if "after" in t else ("evening IST" if "pre" in t else "")})
        time.sleep(0.4)
    return out


def update_agenda():
    data = load(TRACK_FILE, {})
    agenda, ok = [], []
    for name, fn in (("India usual releases", india_usual), ("global data", global_macro), ("global companies", global_companies)):
        try:
            got = fn()
            agenda += got
            ok.append(f"{name} {len(got)}")
        except Exception as e:
            ok.append(f"{name} failed ({str(e)[:60]})")
    if not any(a["kind"] != "india-data" or not a.get("usual") for a in agenda) and data.get("agenda"):
        agenda = [a for a in data["agenda"] if a["when"] >= dt.date.today().isoformat()] or agenda  # keep last good one
    data["agenda"] = sorted(agenda, key=lambda a: (a["when"], a.get("time", "")))
    TRACK_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    say("  agenda: " + ", ".join(ok))


def step(pool=None):
    """Everything here that doesn't depend on today's stories (called from daily.py)."""
    for name, fn in (("prices", update_markets), ("agenda", update_agenda), ("results calendar", update_calendar)):
        try:
            fn()
        except Exception as e:
            say(f"  {name} skipped: {str(e)[:150]}")
    try:  # market cap, P/E, P/B, ROE from BSE for the company page's peer table (no AI)
        import fundamentals
        fundamentals.step()
    except Exception as e:
        say(f"  ratios skipped: {str(e)[:150]}")
    try:  # global -> India commodity board: LME prices & stocks, flags with the Indian stocks they touch (no AI)
        import commods
        commods.step()
    except Exception as e:
        say(f"  commodity board skipped: {str(e)[:150]}")
    try:
        weekly_review(pool)
    except Exception as e:
        say(f"  week in review skipped: {str(e)[:150]}")
    try:
        period_reviews(pool)
    except Exception as e:
        say(f"  monthly/quarterly review skipped: {str(e)[:150]}")
    try:
        month_so_far(pool)
    except Exception as e:
        say(f"  month-so-far review skipped: {str(e)[:150]}")
