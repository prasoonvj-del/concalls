"""Value chains: which companies supply each big theme (BESS, grid, EVs, data centres, defence ...) and at which layer -
the headline owner of the end product, the systems / equipment makers, or the component and material makers a layer
or two below. The compounders of a theme often sit in the lower layers while the headlines go to the top one.

Read once per company from its business profile ("story so far") or, if none, its latest concall summary, then again
only when that material changes. Qwen 3.8 (fast, free allowance of its own) first, Nemotron / Gemini behind it.
Writes data/valuechain.json: {"cos": {code: {"k", "company", "items": [{"t", "l", "w", "s"}]}}}.
"""
import hashlib
import json
import os
import re
import time

import concalls as C

SAY = C.say
FILE = C.DATA / "valuechain.json"

THEMES = ["Battery storage (BESS)", "Power grid & transmission", "Smart meters", "Solar & wind", "EVs & electric mobility",
          "Data centres & AI", "Defence & aerospace", "Railways", "Electronics manufacturing & semiconductors",
          "Shipbuilding", "Nuclear power", "Green hydrogen", "Water infrastructure", "China+1 chemicals & CDMO"]

PROMPT = """For each Indian listed company below, say which of these investment themes it actually supplies or owns:
{themes}

For each theme it is in, give its LAYER in that theme's value chain:
1 = owns the end product, project or service - the headline names (power producers and developers, carmakers, data-
    centre operators, defence primes, railway operators, battery-pack / cell makers for BESS)
2 = makes the systems, equipment or does the EPC that go into it (transformers, switchgear, inverters, motors,
    battery management systems, locomotives, radars, cooling systems)
3 = makes components, materials or sub-assemblies inside those systems (shunts, busbars, bearings, copper / alloy
    strips, castings, cables' raw materials, specialty chemicals, PCBs, magnets)

Include a theme only when the material shows a real, current business link (products sold, orders, revenue) - not a
plan mentioned once, and not a general sector the company is merely part of. Lenders, insurers, brokers and IT /
software services companies supply no theme (financing EVs or writing AI software does not count). Most companies
are in 0-2 themes.
"what": what it supplies to that theme, in plain words, max 9 words (e.g. "shunt resistors for battery management").
"share": the share of its revenue from that theme only if the material states it (a number), else "?".

Answer one line per theme, nothing else (no line for companies in no theme), in exactly this order:
id | theme (exactly as listed) | layer | what | share
e.g. "[3] | Smart meters | 3 | shunt resistors that measure current | 12"

COMPANIES:
{rows}
"""


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {"cos": {}}
    except ValueError:
        return {"cos": {}}


def _material(c, stories):
    st = stories.get(c["code"]) or {}
    biz = re.sub(r"<[^>]+>", " ", st.get("biz") or "").strip()
    if len(biz) > 300:
        return biz[:2200]
    try:
        t = C.here(c["summary"]).read_text(encoding="utf-8").split("\n---\n")[0]
    except OSError:
        return ""
    return re.sub(r"\s+", " ", t)[:2200]


def _parse(text, batch, mats):
    names = {t.lower(): t for t in THEMES}
    out = {c["code"]: [] for c in batch}
    for ln in text.splitlines():
        p = [x.strip().strip("*").strip() for x in ln.strip().strip("|").split("|")]
        m0 = re.match(r"\[?(\d+)\]?(\s|$)", p[0]) if p else None
        if len(p) < 4 or not m0:
            continue
        i = int(m0.group(1))
        if i >= len(batch):
            continue
        find = lambda x: names.get(x.lower()) or next((v for k, v in names.items() if k.split(" (")[0] in x.lower()), None)  # noqa: E731
        if not find(p[1]) and len(p) >= 5 and find(p[2]):
            p = [p[0]] + p[2:]  # "id | company | theme | layer | what | share"
        t = find(p[1])
        lay = re.search(r"\b[123]\b", p[2])
        if not t or not lay:
            continue
        share = p[4] if len(p) > 4 else "?"
        m = re.search(r"\d+(?:\.\d+)?", share or "")
        s = float(m.group(0)) if m and m.group(0) in mats[i].replace(",", "") and float(m.group(0)) <= 100 else None
        items = out[batch[i]["code"]]
        if t not in {x["t"] for x in items}:
            items.append({"t": t, "l": int(lay.group(0)), "w": p[3][:80], "s": s})
    return out


def step(lib, limit=150, deadline=None):
    """Read the companies whose material is new or changed, biggest first, 6 per AI request."""
    import backstory
    data = load()
    cos = data.setdefault("cos", {})
    stories = backstory.load()
    try:
        import fundamentals
        F = fundamentals.load()
    except Exception:
        F = {}
    latest = [c for c in C.latest_call_each(list(lib["calls"].values())) if c.get("summary") and c.get("code")]
    mats = {c["code"]: _material(c, stories) for c in latest}
    key = lambda c: hashlib.md5(f"v2|{mats[c['code']]}".encode()).hexdigest()[:10]  # noqa: E731
    todo = [c for c in latest if len(mats[c["code"]]) > 200 and (cos.get(c["code"]) or {}).get("k") != key(c)]
    todo.sort(key=lambda c: -((F.get(c["code"]) or {}).get("mcap") or 0))
    todo = todo[:limit]
    if not todo:
        return
    SAY(f"\nValue chains: {len(todo)} companies to read ...")
    try:
        # fast models only: if Qwen's free allowance is used up, stop and carry on next update - a slow model here
        # once pushed a whole update past its time limit
        pool = C.Pool.picked([("backup", "qwen/qwen3.8-27b"), ("ai", "gemini-flash-lite-latest")], wait=90)
    except C.AIError as e:
        SAY(f"  value chains skipped: {e}")
        return
    done = 0
    for i in range(0, len(todo), 6):
        if deadline and time.time() > deadline:
            break
        batch = todo[i:i + 6]
        rows = "\n\n".join(f"[{j}] {c['company']}:\n{mats[c['code']]}" for j, c in enumerate(batch))
        try:
            text, _ = pool.ask(PROMPT.format(themes="\n".join("- " + t for t in THEMES), rows=rows),
                               label=f"value chains {i + 1}-{i + len(batch)} of {len(todo)}")
        except C.QuotaOver as e:
            SAY(f"  {e}")
            break
        except C.AIError as e:
            SAY(f"  value chains paused until the next update: {str(e)[:100]}")
            break
        if os.environ.get("VC_DEBUG"):
            data.setdefault("_raw", []).append({"batch": [c["company"] for c in batch], "text": text[:4000],
                                                "mat0": mats[batch[0]["code"]][:600]})
        got = _parse(text, batch, [mats[c["code"]] for c in batch])
        for c in batch:
            cos[c["code"]] = {"k": key(c), "company": c["company"], "items": got[c["code"]]}
            done += 1
        FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    n = sum(1 for v in cos.values() if v.get("items"))
    SAY(f"  value chains: {done} read this update; {n} companies linked to a theme")


def for_site():
    """{theme: [{c, code, l, w, s}]} for the page."""
    out = {t: [] for t in THEMES}
    for code, v in load().get("cos", {}).items():
        for it in v.get("items", []):
            out.setdefault(it["t"], []).append({"c": v["company"], "code": code, "l": it["l"], "w": it["w"], "s": it.get("s")})
    return {t: r for t, r in out.items() if r}
