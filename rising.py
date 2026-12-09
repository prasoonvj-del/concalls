"""Rising businesses: a newer line inside a company that is growing fast and may soon move its numbers.

Why: much of a stock's re-rating comes when a small, faster-growing (often better-margin) business gets big enough to
lift the whole company's growth and return ratios - Solar Industries' defence arm next to its explosives, Zudio inside
Trent, the CDMO arm at Morepen. These usually show up first in what management says on the call ("CDMO revenue Rs 253
crore vs Rs 58 crore last quarter"), often before the company reports them as a separate segment.

How (fact first):
  * only companies whose concall summary / deck / business profile talks about a new, scaling or fast-growing line
    (a no-AI filter) are read; one AI request each, on the free writer chain
  * the AI copies what the material says; every figure it returns must appear in that material, else it is dropped,
    and each item must quote a short phrase from the material
  * the code, not the AI, works out the growth (from the two stated revenues), the share of the company's quarterly
    revenue (from its reported results) and the labels; each quarter's reading is kept so the trend shows over time

data/rising.json: {"cos": {code: {"k", "company", "q", "items": [...], "hist": {quarter: [...]}}}}
"""
from __future__ import annotations

import hashlib
import json
import re
import time

import concalls as C

FILE = C.DATA / "rising.json"
SAY = C.say
V = "r1"

# no-AI filter: the material talks about a line that is new, scaling or growing much faster than the rest
HINT = re.compile(r"(?i)\bnew (business|segment|vertical|format|division|platform|line of business)|\bemerging\b|"
                  r"\bnascent\b|scal(e|ing) up|ramp(ing|ed)?[- ]up|\bcdmo\b|\bcrams\b|\bdefen[cs]e (business|segment|revenue|orders?)|"
                  r"strategic (focus|pivot|shift)|\bpivot\b|diversif|growth (driver|engine)|fastest[- ]growing|"
                  r"\b(doubled|tripled)\b|grew \d{2,3}(\.\d+)?%|\d{2,3}(\.\d+)?% (yoy|y-o-y|growth)|\b2\.0\b|next leg of growth|"
                  r"share of revenue (rose|increased|went up)|contribution (rose|increased|went up)")

PROMPT = """From the material below about {company} ({sector}), find its RISING BUSINESSES: a business line, product
group, store format, brand, geography or customer segment that the company describes as new, emerging, scaling up, its
strategic growth focus, or growing much faster than the rest - and that is still a minority of the company's revenue or
was started in roughly the last three years. Examples of the idea: a defence unit inside an explosives maker, a value
fashion chain inside a retailer, a CDMO arm inside an API maker.
NOT a rising business: the company's main, long-established business; a single order on its own; capex or a plant with
no business line attached; a whole-company growth figure.

Return JSON only (at most 3 items, the most significant first; {{"rising": []}} if there is none):
{{"rising": [{{"n": "<short name, e.g. 'CDMO' or 'Zudio stores'>",
  "what": "<one plain sentence: what it is and who it sells to>",
  "period": "<the latest period the figures below are for, e.g. 'Q2 FY27' or 'H1 FY27' or 'FY26', or null>",
  "rev": <its revenue in that period, Rs crore, if stated, else null>,
  "was_rev": <its revenue in an EARLIER period if stated, Rs crore, else null>,
  "was_period": "<that earlier period, e.g. 'Q1 FY27' or 'Q2 FY26', or null>",
  "pct": <its share of company revenue %, if stated, else null>,
  "growth": <its growth % if stated, else null>,
  "margin": "<what the material says about its margin or return vs the rest of the company, with any figure, else null>",
  "target": "<management's stated target for it, with the date or year, else null>",
  "quote": "<a short phrase copied word for word from the material that shows this (max 20 words)>"}}]}}

Rules: copy figures exactly as the material states them (crore amounts as numbers in Rs crore); never calculate,
estimate or add anything from memory. If a figure is not in the material, use null.

MATERIAL:
{material}"""


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"cos": {}}


def _num(x):
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str) and re.fullmatch(r"\s*[\d,]+(\.\d+)?\s*", x):
        return float(x.replace(",", ""))
    return None


def _in(material, x):
    """Is this figure stated in the material (as written, rounded, or as a whole number)?"""
    have = set(re.findall(r"\d+(?:\.\d+)?", material.replace(",", "")))
    cands = {f"{x:g}", str(round(x, 1)).rstrip("0").rstrip("."), str(int(x)) if x == int(x) else ""}
    return any(c and c in have for c in cands)


def _words(s):
    return re.findall(r"[a-z0-9]+", s.lower())


def _quoted(material, quote):
    """The quote is (nearly) in the material: most of its words appear there in a run."""
    q = _words(quote or "")
    if len(q) < 3:
        return False
    m = " ".join(_words(material))
    if " ".join(q) in m:
        return True
    # allow small differences: 3-word runs, at least 70% of them found
    grams = [" ".join(q[i:i + 3]) for i in range(len(q) - 2)]
    return sum(1 for g in grams if g in m) >= 0.7 * len(grams)


def _figs_ok(text, material):
    """Every number in a free-text field is in the material (years and FY / Q labels aside)."""
    t = re.sub(r"(?i)\b(fy|q[1-4]|h[12])\s?'?\d{2,4}\b|\b(19|20)\d{2}\b", " ", text or "")
    return all(_in(material, float(n)) for n in re.findall(r"\d+(?:\.\d+)?", t.replace(",", "")))


def _qcol(q):
    """'Q2 FY27' -> 'Sep-26' (the column name in the reported quarterly results)."""
    m = re.fullmatch(r"Q([1-4]) FY(\d{2})", (q or "").strip())
    if not m:
        return ""
    n, fy = int(m.group(1)), int(m.group(2))
    mon, yr = {1: ("Jun", fy - 1), 2: ("Sep", fy - 1), 3: ("Dec", fy - 1), 4: ("Mar", fy)}[n]
    return f"{mon}-{yr:02d}"


def clean(js, material, fund=None):
    out = []
    for it in (js or {}).get("rising") or []:
        if not isinstance(it, dict) or not str(it.get("n", "")).strip():
            continue
        if not _quoted(material, str(it.get("quote", ""))):
            continue  # not backed by the material's own words
        x = {"n": str(it["n"]).strip()[:40], "what": str(it.get("what") or "").strip()[:220],
             "quote": str(it.get("quote") or "").strip()[:200]}
        if not _figs_ok(x["what"], material):
            x["what"] = ""
        for f in ("rev", "was_rev", "pct", "growth"):
            v = _num(it.get(f))
            if v is not None and v > 0 and _in(material, v) and (f != "pct" or v <= 100):
                x[f] = v
        for f in ("period", "was_period"):
            if it.get(f) and isinstance(it.get(f), str):
                x[f] = it[f].strip()[:20]
        for f in ("margin", "target"):
            t = str(it.get(f) or "").strip()
            if t and t.lower() != "null" and _figs_ok(t, material):
                x[f] = t[:200]
        kind = lambda p: (re.match(r"(?i)\s*(q[1-4]|h[12]|9m|fy)", p or "") or [""])[0][:1].lower()  # noqa: E731
        if "rev" in x and "was_rev" in x and x.get("period") and x.get("was_period") \
                and kind(x["period"]) and kind(x["period"]) == kind(x["was_period"]):  # like for like: quarter vs quarter
            x["g_calc"] = round((x["rev"] / x["was_rev"] - 1) * 100)  # worked out here from the two stated revenues
        qt = (fund or {}).get("qt") or {}
        col = _qcol(x.get("period", ""))
        if "rev" in x and "pct" not in x and col and col in (qt.get("q") or []):
            tot = (qt.get("rev") or [])[qt["q"].index(col)]
            if tot and 0 < x["rev"] < tot:
                x["share_calc"] = round(x["rev"] / tot * 100, 1)  # of the quarter's reported revenue
        x["tags"] = tags(x)
        out.append(x)
    return out[:3]


def tags(x):
    t = []
    g = x.get("g_calc", x.get("growth"))
    if g is not None and g >= 40:
        t.append("fast growth")
    if x.get("margin") and re.search(r"(?i)higher|better|accretive|above|superior|premium|richer", x["margin"]):
        t.append("better margin")
    if x.get("target"):
        t.append("target set")
    sh = x.get("pct", x.get("share_calc"))
    if sh is not None and sh >= 20:
        t.append("now sizeable")
    return t


def score(x):
    return len(x.get("tags") or []) * 10 + min(100, x.get("g_calc", x.get("growth")) or 0) / 10


def _material(c, lib, stories, decks):
    import segments
    return segments._material(c, lib, stories, decks)


def step(lib, pool=None, limit=15, deadline=None):
    """Read companies whose latest call is new and whose material mentions a rising line (biggest first)."""
    import backstory
    import decks as D
    data = load()
    cos, stories = data.setdefault("cos", {}), backstory.load()
    decks = {k: v for k, v in D.load().items() if isinstance(v, dict)}
    try:
        import fundamentals
        F = fundamentals.load()
    except Exception:
        F = {}
    latest = [c for c in C.latest_call_each(list(lib["calls"].values())) if c.get("summary") and c.get("code")]

    def key(c):
        dk = sorted(k for k in decks if k.split("_")[0] == str(c["code"]))[-1:]
        return hashlib.md5(f"{V}|{c['summary']}|{dk}".encode()).hexdigest()[:10]
    todo = [c for c in latest if (cos.get(c["code"]) or {}).get("k") != key(c)]
    try:
        import daily
        watch = daily.watchlist()
    except Exception:
        watch = []
    todo.sort(key=lambda c: (not any(w in c["company"].lower() for w in watch), -((F.get(c["code"]) or {}).get("mcap") or 0)))
    if pool is None:
        pool = C.Pool.picked(C.role("writer"), then=C.Pool(bulk=True), wait=150)
    SAY(f"\nRising businesses: {len(todo)} companies to check, up to {limit} read this update ...")
    read = skipped = 0
    for c in todo:
        if read >= limit or (deadline and time.time() > deadline):
            break
        mat = _material(c, lib, stories, decks)
        old = cos.get(c["code"]) or {}
        if not mat or not HINT.search(mat):
            cos[c["code"]] = dict(old, k=key(c), company=c["company"], q=c.get("quarter", ""),
                                  items=old.get("items", []) if old.get("q") == c.get("quarter") else [])
            skipped += 1
            continue
        try:
            raw, _ = pool.ask(PROMPT.format(company=c["company"], sector=c.get("sector") or c["summary"].split("/")[1], material=mat[:14000]),
                              label=f"rising: {c['company'][:30]}")
            m = re.search(r"\{.*\}", raw or "", re.S)
            js = json.loads(m.group(0)) if m else {}
        except C.QuotaOver as e:
            SAY(f"  {e}")
            break
        except Exception as e:
            SAY(f"  {c['company']}: {str(e)[:100]}")
            continue
        read += 1
        items = clean(js, mat, F.get(c["code"]))
        hist = old.get("hist") or {}
        hist[c.get("quarter", "")] = items
        sec = c.get("sector") or (c["summary"].split("/")[1] if c["summary"].count("/") >= 2 else "")
        cos[c["code"]] = {"k": key(c), "company": c["company"], "q": c.get("quarter", ""), "sector": sec,
                          "items": items, "hist": dict(sorted(hist.items(), key=lambda kv: _qkey(kv[0]))[-8:])}
        if read % 5 == 0:
            FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    n = sum(1 for v in cos.values() if v.get("items"))
    SAY(f"  rising businesses: {read} read, {skipped} with nothing to read, {n} companies with one")


def _qkey(q):
    m = re.search(r"Q([1-4]) FY(\d{2})", q or "")
    return (int(m.group(2)), int(m.group(1))) if m else (0, 0)


def for_site():
    """What the website shows: per company the latest items, the quarter-by-quarter trend, and the strongest first."""
    out = {}
    for code, v in load().get("cos", {}).items():
        if not v.get("items"):
            continue
        trend = {}
        for q, its in sorted((v.get("hist") or {}).items(), key=lambda kv: _qkey(kv[0])):
            for x in its or []:
                if "rev" in x or "pct" in x or "share_calc" in x:
                    trend.setdefault(x["n"].lower(), []).append(
                        {"q": q, **{k: x[k] for k in ("rev", "pct", "share_calc", "period") if k in x}})
        items = []
        for x in v["items"]:
            y = dict(x)
            tr = trend.get(x["n"].lower()) or []
            if len(tr) > 1:
                y["trend"] = tr
            y["score"] = round(score(x), 1)
            items.append(y)
        out[code] = {"company": v["company"], "q": v.get("q", ""), "sector": v.get("sector", ""), "items": items}
    return out
