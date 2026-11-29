"""Model scout: which free models can our keys reach, and how good is each at Market Desk's own jobs?

Run by .github/workflows/scout.yml (by hand). Writes scout.json (uploaded as an artifact) and prints a score table.
Jobs, all on real Market Desk data:
  pivots    - keep / drop 31 real pivots; answers checked by hand -> accuracy
  classify  - 30 real news stories: market-relevant?, sector, listed companies (read by a person afterwards)
  link      - a week's headlines grouped into storylines with cause -> effect links (read afterwards)
  change    - what changed between a company's last two concall summaries; share of its numbers that are in
              the source (made-up numbers lower it)
"""
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import concalls as C  # noqa: E402
import requests  # noqa: E402

# hand-checked answers for tools/restore_pivots.json (index -> True = a real pivot)
GOLD = {8: True, 9: True, 10: True, 23: True, 40: True, 43: True, 49: True, 54: True, 64: True, 91: True, 82: True,
        105: False, 63: False, 27: False, 21: False, 22: False, 41: False, 61: False, 37: False, 70: False, 99: False,
        88: False, 94: False, 50: False, 47: False, 69: False, 18: False, 95: False, 28: False, 16: False, 6: False}

WANT = re.compile(r"(?i)deepseek|qwen|glm|kimi|gpt-oss|llama-4|llama-3\.3-70b|mistral-(large|medium)|nemotron.*(ultra|super)|"
                  r"gemini-[\d.]+-(flash|pro)|minimax|grok")
SKIP = re.compile(r"(?i)vision|vl\b|-vl-|embed|guard|reward|coder|math|audio|tts|image|ocr|instruct-1m|distill|"
                  r"\b(1|3|4|7|8|9|12|14)b\b|mini\b|nano|preview-.*(image|tts)|lite-preview|-exp|safety|parse")


def providers():
    out = []
    for sec in ("ai", "nvidia", "openrouter", "backup", "mistral", "sambanova"):
        try:
            a = C.AI(sec)
        except C.AIError:
            continue
        try:
            r = requests.get(f"{a.url}/models", headers=a._headers(), timeout=40)
            data = r.json().get("data", []) if r.status_code == 200 else []
        except Exception as e:
            print(f"{a.provider}: can't list models ({e})")
            continue
        ids = []
        for m in data:
            i = m.get("id", "").replace("models/", "")
            if a.provider == "OpenRouter":
                p = m.get("pricing") or {}
                if not (i.endswith(":free") or (str(p.get("prompt")) in ("0", "0.0") and str(p.get("completion")) in ("0", "0.0"))):
                    continue
            ids.append(i)
        print(f"\n{a.provider}: {len(ids)} models -> {', '.join(sorted(ids))}")
        out.append((sec, a.provider, sorted(ids)))
    return out


def candidates(found, per=6):
    pick = []
    for sec, prov, ids in found:
        if sec == "ai":
            continue  # Gemini is known, and its free allowance is kept for the daily summaries
        good = [i for i in ids if WANT.search(i) and not SKIP.search(i)]
        # newest-looking first, one per family
        good.sort(key=lambda i: [-float(x) for x in re.findall(r"\d+(?:\.\d+)?", i)[:2]] or [0])
        seen, mine = set(), []
        for i in good:
            fam = re.sub(r"[-_.:]?(\d|free|instruct|it|chat|latest|fp8|turbo|a\d+b).*$", "", i.split("/")[-1].lower())
            if fam in seen:
                continue
            seen.add(fam)
            mine.append(i)
        pick += [(sec, prov, i) for i in mine[:per]]
    return pick


def ask(sec, model, prompt, wait=420):
    a = C.AI(sec)
    a.model, a.backups, a.patient, a.max_wait = model, [], False, wait
    t = time.time()
    try:
        text = a.ask(prompt, label=f"{model[:40]}")
        return text, round(time.time() - t, 1), ""
    except Exception as e:
        return "", round(time.time() - t, 1), str(e)[:200]


# ---------------------------------------------------------------- the jobs, from real data

def job_pivots():
    R = json.loads((ROOT / "tools" / "restore_pivots.json").read_text(encoding="utf-8"))
    import trackers as T
    import fundamentals
    F = fundamentals.load()
    items, gold = [], []
    for j, (i, g) in enumerate(sorted(GOLD.items())):
        r = R[i]
        f = F.get(str(r.get("code") or "")) or {}
        rev, cap = max(f.get("rev") or 0, f.get("ttm_rev") or 0), f.get("mcap") or 0
        sz = f"revenue Rs {rev:,.0f} cr, market value Rs {cap:,.0f} cr" if rev or cap else "size not known"
        items.append(f"[{j}] {r['company']} ({sz}) | {r.get('type', '')}: {r.get('what', '')} | headline: {r.get('title', '')[:160]}")
        gold.append(g)
    return T.REVIEW_PIVOTS + "\n".join(items), gold


def score_pivots(text, gold):
    got = {}
    for ln in text.splitlines():
        m = re.match(r"\s*\|?\s*\**\[?(\d+)\]?\**\s*\|\s*\**(KEEP|DROP)", ln, re.I)
        if m:
            got[int(m.group(1))] = m.group(2).upper() == "KEEP"
    right = sum(1 for j, g in enumerate(gold) if got.get(j) == g)
    missed = [j for j, g in enumerate(gold) if g and got.get(j) is False]
    wrongly = [j for j, g in enumerate(gold) if not g and got.get(j) is True]
    return {"right": right, "of": len(gold), "answered": len(got), "dropped_real": len(missed), "kept_noise": len(wrongly)}


def _stories(days=1, n=30):
    out = []
    for f in sorted(glob.glob(str(C.DATA / "news" / "*.json")))[-days:]:
        out += json.loads(Path(f).read_text(encoding="utf-8")).get("stories", [])
    return out[:n] if n else out


def job_classify():
    st = _stories(1, 30)
    lines = "\n".join(f"[{i}] {s['title']}" + (f" - {s['desc'][:160]}" if s.get("desc") else "") for i, s in enumerate(st))
    return ("Classify each news item for an Indian equity investor. One line per item, nothing else:\n"
            "id | RELEVANT or NOT | sector | Indian listed companies named (comma-separated, or -) | one-line why it matters\n\n"
            + lines)


def job_link():
    st = _stories(7, 0)
    st = sorted(st, key=lambda s: -int(s.get("imp") or 0))[:70]
    lines = "\n".join(f"- {s['when'][:10]} [{s.get('cat', '')}] {s['title']}" for s in st)
    return ("Below are a week's most important Indian market headlines. Group them into 5-8 storylines. For each "
            "storyline: a title, how it developed through the week (dates), and the cause -> effect links between "
            "stories (including links across sectors, e.g. crude -> OMCs -> paints). Then 3 lines on non-obvious "
            "connections an investor might miss. Use only these headlines.\n\n" + lines)


def job_change():
    lib = C.load_lib()
    by = {}
    for c in lib["calls"].values():
        if c.get("summary"):
            by.setdefault(c["company"], []).append(c)
    pick = None
    for name in ("Sun Pharmaceutical", "Bajaj Auto", "HCL Tech", "Divi", "Titan"):
        cs = next((v for k, v in by.items() if k.startswith(name) and len(v) >= 2), None)
        if cs:
            pick = sorted(cs, key=lambda c: c["date"])[-2:]
            break
    if not pick:
        pick = sorted(next(v for v in by.values() if len(v) >= 2), key=lambda c: c["date"])[-2:]
    src = "\n\n".join(f"### {c['company']} concall {c.get('quarter', '')} ({c['date']})\n" + C.here(c["summary"]).read_text(encoding="utf-8")[:9000]
                      for c in pick)
    return ("Compare these two concall summaries of the same company. In 8-12 bullets: what changed between the two "
            "quarters (numbers, guidance, tone, new risks, what management stopped talking about) and what it means "
            "for the stock. Quote numbers only from the summaries.\n\n" + src), src


def score_numbers(text, src):
    nums = re.findall(r"\d[\d,]*\.?\d*", text)
    nums = [n.rstrip(".").replace(",", "") for n in nums if len(n.replace(",", "").rstrip(".")) >= 2]
    plain = src.replace(",", "")
    found = sum(1 for n in nums if n in plain)
    return {"numbers": len(nums), "in_source": found, "share": round(found / len(nums), 2) if nums else None}


def main():
    found = providers()
    pick = candidates(found)
    only = os.environ.get("SCOUT_ONLY", "").strip()
    if only:
        pick = [p for p in pick if re.search(only, p[2], re.I)]
    print("\nTesting:", ", ".join(f"{p} {m}" for _, p, m in pick))
    piv_prompt, gold = job_pivots()
    cls_prompt, link_prompt = job_classify(), job_link()
    ch_prompt, ch_src = job_change()
    res = {"found": {p: ids for _, p, ids in found}, "runs": []}
    stop = time.time() + 100 * 60
    for sec, prov, model in pick:
        if time.time() > stop:
            print("time up")
            break
        row = {"provider": prov, "model": model}
        if prov == "Groq" and "gpt-oss" in model:
            continue  # Groq's daily allowance is for web search
        for name, prompt in (("pivots", piv_prompt), ("classify", cls_prompt), ("link", link_prompt), ("change", ch_prompt)):
            text, secs, err = ask(sec, model, prompt)
            row[name] = {"secs": secs, "err": err, "text": text}
            if name == "pivots" and text:
                row[name]["score"] = score_pivots(text, gold)
            if name == "change" and text:
                row[name]["score"] = score_numbers(text, ch_src)
            if err and name == "pivots":
                break  # doesn't work for us: skip its other jobs
        res["runs"].append(row)
        p = row["pivots"].get("score", {})
        c = row.get("change", {}).get("score", {})
        print(f"\n== {prov} {model}: pivots {p.get('right', '-')}/{p.get('of', '-')} (real dropped {p.get('dropped_real', '-')}, "
              f"noise kept {p.get('kept_noise', '-')}), numbers in source {c.get('share', '-')}, "
              f"secs {[row[k]['secs'] for k in ('pivots', 'classify', 'link', 'change') if k in row]} "
              f"{row['pivots'].get('err', '')[:80]}")
        Path("scout.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
