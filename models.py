"""Monthly model check: keeps Market Desk on the best FREE AI models without anyone looking after it.

Once a month (.github/workflows/models.yml, 1:30 am IST on the 2nd, when no update is running):
  1. Ask every free provider we have a key for which models it offers today.
  2. Pick the newcomers worth trying (big general models, newest version of each family, not tried in 90 days).
  3. Give each the same exam the current models take, on Market Desk's own data:
       pivots  - 31 real pivots with hand-checked keep / drop answers         -> accuracy, speed
       change  - compare two concall summaries; numbers must come from them   -> share of numbers in the source
       link    - join a week's headlines into storylines                      -> judged against the current model
     The judge sees the two answers as "A" and "B", twice with the order swapped; a newcomer wins only if it is
     preferred both times.
  4. Switch a job to a newcomer only if it clearly does at least as well (rules in decide()). Otherwise nothing changes.
Every day (check_listed(), from daily.py): if a job's model is no longer offered, the next-best model from the last
check takes over the same day. Results and changes are in data/models.json and on More -> System status.
Gemini is not examined: Market Desk asks Google for "the latest Flash", which upgrades by itself.
"""
import datetime as dt
import glob
import json
import re
import sys
import time
from pathlib import Path

import requests

import os

os.environ["MD_MODEL_CHECK"] = "1"  # the reserved OpenRouter allowance on the 1st is for this check
import concalls as C  # noqa: E402

say = C.say
FILE = C.DATA / "models.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SECTIONS = ("nvidia", "backup", "openrouter", "mistral")  # SambaNova now wants a card  # Gemini ("ai") upgrades itself

# hand-checked answers for tools/restore_pivots.json (index -> True = a real pivot)
GOLD = {8: True, 9: True, 10: True, 23: True, 40: True, 43: True, 49: True, 54: True, 64: True, 91: True, 82: True,
        105: False, 63: False, 27: False, 21: False, 22: False, 41: False, 61: False, 37: False, 70: False, 99: False,
        88: False, 94: False, 50: False, 47: False, 69: False, 18: False, 95: False, 28: False, 16: False, 6: False}
WANT = re.compile(r"(?i)deepseek|qwen|glm|kimi|gpt-oss|llama-?[4-9]|mistral-(large|medium)|magistral|nemotron|"
                  r"minimax|grok|gemma-?[4-9]|phi-?[5-9]|command-[a-z]|ergo|amazon/|ernie|hunyuan|step-?\d|"
                  r"\b\d{3,4}b\b")  # + any model of 100B+ parameters, whatever its name
SKIP = re.compile(r"(?i)toolcall|lyria|music|veo|imagen|sora|kling|flux|embed|guard|reward|coder|math|audio|tts|image|ocr|instruct-1m|distill|"
                  r"\b(0\.\d|1|2|3|4|7|8|9|12|14)b\b|\bnano\b|preview-.*(image|tts)|-exp\b|safety|parse|rerank|"
                  r"retriev|translat|whisper|speech|-base\b")
VISION = re.compile(r"(?i)vision|\bvl\b|-vl-")
BIG = re.compile(r"(?i)super|ultra|large|\b\d{3,4}b\b")  # a vision model this size writes text too (Nemotron 3.5 Super VL)
FRESH_DAYS, FRESH_CTX = 45, 128_000  # any free model this new with this much context gets an exam, whatever its family
META = {}  # (section, id) -> {"created": date, "ctx": tokens} where the provider says (OpenRouter does)
LIMITS = {"fast_secs": 60, "writer_secs": 240, "story_secs": 360}


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"roles": {}, "tested": {}, "events": [], "checks": []}


def save(m):
    m["events"] = m.get("events", [])[-40:]
    m["checks"] = m.get("checks", [])[-12:]
    FILE.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")


def now_ist():
    return dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M")


def current(m, role):
    r = m.get("roles", {}).get(role) or {}
    use = None if "didn't answer" in r.get("why", "") else r.get("use")
    return [tuple(x) for x in use] if use else list(C.DEFAULT_ROLES[role])


# ---------------------------------------------------------------- what is on offer

def offered():
    """{section: [model ids]} for every provider we have a key for (free models only on OpenRouter)."""
    out = {}
    for sec in SECTIONS:
        try:
            a = C.AI(sec)
        except C.AIError:
            continue
        try:
            r = requests.get(f"{a.url}/models", headers=a._headers(), timeout=40)
            if r.status_code != 200:
                continue
            data = r.json().get("data", [])
        except Exception:
            continue
        ids = []
        for x in data:
            i = x.get("id", "")
            if sec == "openrouter":
                p = x.get("pricing") or {}
                if not (i.endswith(":free") or (str(p.get("prompt")) in ("0", "0.0") and str(p.get("completion")) in ("0", "0.0"))):
                    continue
            ids.append(i)
            if x.get("created") or x.get("context_length"):
                try:
                    made = dt.datetime.fromtimestamp(int(x.get("created") or 0), dt.timezone.utc).date().isoformat()
                except Exception:
                    made = ""
                META[(sec, i)] = {"created": made, "ctx": int(x.get("context_length") or 0)}
        if ids:
            out[sec] = ids
    return out


def _family(i):
    return re.sub(r"[-_.:]?(v?\d|free|instruct|it\b|chat|latest|fp8|turbo|a\d+b|thinking|reasoning).*$", "",
                  i.split("/")[-1].lower())


def _newness(i):
    return [-float(x) for x in re.findall(r"\d+(?:\.\d+)?", i.split("/")[-1])[:3]] or [0]


def newcomers(m, found, per=5, total=10):
    """Models worth an exam: wanted families, newest of each, not examined in the last 90 days, not in use."""
    in_use = {tuple(x) for r in C.DEFAULT_ROLES for x in current(m, r)}
    cutoff = (dt.date.today() - dt.timedelta(days=90)).isoformat()
    pick = []
    for sec, ids in found.items():
        fresh = (dt.date.today() - dt.timedelta(days=FRESH_DAYS)).isoformat()

        def wanted(i):
            meta = META.get((sec, i)) or {}
            new_lab = meta.get("created", "") >= fresh and meta.get("ctx", 0) >= FRESH_CTX  # e.g. Flint v1.1 (Dec 2026)
            return (WANT.search(i) or new_lab) and not SKIP.search(i) and (not VISION.search(i) or BIG.search(i))
        good = [i for i in ids if wanted(i) and not (sec == "backup" and "gpt-oss" in i)]  # Groq's gpt-oss allowance is kept for web search
        good.sort(key=_newness)
        seen, mine = set(), []
        for i in good:
            fam = _family(i)
            if fam in seen:
                continue
            seen.add(fam)
            t = m.get("tested", {}).get(f"{sec}|{i}")
            if (sec, i) in in_use or (t and t.get("date", "") >= cutoff and not t.get("pivots", {}).get("err") and t.get("pivots", {}).get("answered")):
                continue
            mine.append((sec, i))
        pick += mine[:per]
    # new labs and big models first: the exam often runs out of time after 4-5 newcomers
    pick.sort(key=lambda x: (not (META.get(x) or {}).get("created", "") >= (dt.date.today() - dt.timedelta(days=FRESH_DAYS)).isoformat(),
                             not BIG.search(x[1]), _newness(x[1])))
    return pick[:total]


# ---------------------------------------------------------------- the exam (Market Desk's own data)

def exam_pivots():
    R = json.loads((C.BASE / "tools" / "restore_pivots.json").read_text(encoding="utf-8"))
    import fundamentals
    import trackers as T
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
    for ln in (text or "").splitlines():
        mm = re.match(r"\s*\|?\s*\**\[?(\d+)\]?\**\s*\|(?:[^|\n]*\|)?\s*\**(KEEP|DROP)", ln, re.I)
        if mm:
            got[int(mm.group(1))] = mm.group(2).upper() == "KEEP"
    return {"right": sum(1 for j, g in enumerate(gold) if got.get(j) == g), "of": len(gold), "answered": len(got)}


def exam_change():
    lib = C.load_lib()
    by = {}
    for c in lib["calls"].values():
        if c.get("summary") and C.here(c["summary"]).exists():
            by.setdefault(c["company"], []).append(c)
    pick = None
    for name in ("Sun Pharmaceutical", "Bajaj Auto", "HCL Tech", "Divi", "Titan"):
        cs = next((v for k, v in by.items() if k.startswith(name) and len(v) >= 2), None)
        if cs:
            pick = sorted(cs, key=lambda c: c["date"])[-2:]
            break
    if not pick:
        pick = sorted(next(v for v in by.values() if len(v) >= 2), key=lambda c: c["date"])[-2:]
    src = "\n\n".join(f"### {c['company']} concall {c.get('quarter', '')} ({c['date']})\n"
                      + C.here(c["summary"]).read_text(encoding="utf-8")[:9000] for c in pick)
    return ("Compare these two concall summaries of the same company. In 8-12 bullets: what changed between the two "
            "quarters (numbers, guidance, tone, new risks, what management stopped talking about) and what it means "
            "for the stock. Quote numbers only from the summaries.\n\n" + src), src


def score_numbers(text, src):
    nums = [n.rstrip(".").replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", text or "")]
    nums = [n for n in nums if len(n) >= 2]
    plain = src.replace(",", "")
    found = sum(1 for n in nums if n in plain)
    return {"numbers": len(nums), "share": round(found / len(nums), 3) if nums else 0.0}


def exam_link():
    st = []
    for f in sorted(glob.glob(str(C.DATA / "news" / "*.json")))[-7:]:
        st += json.loads(Path(f).read_text(encoding="utf-8")).get("stories", [])
    st = sorted(st, key=lambda s: -int(s.get("imp") or 0))[:70]
    lines = "\n".join(f"- {s.get('when', '')[:10]} [{s.get('cat', '')}] {s['title']}" for s in st)
    return ("Below are a week's most important Indian market headlines. Group them into 5-8 storylines. For each "
            "storyline: a title, how it developed through the week (dates), and the cause -> effect links between "
            "stories (including links across sectors, e.g. crude -> OMCs -> paints). Then 3 lines on non-obvious "
            "connections an investor might miss. Use only these headlines.\n\n" + lines)


JUDGE = """You are checking two AI answers to the same task for an Indian equity investor. Judge only: accuracy to
the material given (no invented facts or numbers), useful insight, clear connections, and completeness. Length
alone is not quality.

TASK:
{task}

ANSWER A:
{a}

ANSWER B:
{b}

Reply with one line only: "A" or "B" (the better answer), then " - " and a reason in under 15 words."""


def ask(sec, model, prompt, wait):
    try:
        a = C.AI(sec)
    except C.AIError as e:
        return "", 0.0, str(e)[:120]
    a.model, a.backups, a.patient, a.max_wait = model, [], False, wait
    t = time.time()
    try:
        return a.ask(prompt, label=model[:40]) or "", round(time.time() - t, 1), ""
    except Exception as e:
        return "", round(time.time() - t, 1), str(e)[:160]


def judge(task, mine, theirs, avoid):
    """True if the newcomer's answer (mine) beats theirs in both orders; None if no judge could answer."""
    judges = [("ai", "gemini-pro-latest"), ("ai", "gemini-flash-latest"), ("mistral", "mistral-large-latest")]
    judges += [j for r in ("writer", "storyteller") for j in C.DEFAULT_ROLES[r][:1]]
    task = task[:6000]
    for sec, model in judges:
        if model in avoid:
            continue
        votes = []
        for a, b, newcomer in ((mine, theirs, "A"), (theirs, mine, "B")):
            text, _, err = ask(sec, model, JUDGE.format(task=task, a=a[:7000], b=b[:7000]), 240)
            v = re.match(r"\W*([AB])\b", text or "")
            if err or not v:
                break
            votes.append(v.group(1) == newcomer)
        if len(votes) == 2:
            return all(votes)
    return None


# ---------------------------------------------------------------- the monthly check

def run_exam(sec, model, P, deadline, full=False):
    """One model's results. A newcomer stops early when it can't do the basic job; today's models (full) sit
    every part, since each is judged only on its own job."""
    r = {"date": dt.date.today().isoformat(), "sec": sec, "model": model}
    text, secs, err = ask(sec, model, P["pivots"][0], 300)
    r["pivots"] = {**score_pivots(text, P["pivots"][1]), "secs": secs, "err": err}
    if not full and (err or r["pivots"]["right"] < 26 or time.time() > deadline):
        return r, {}
    out = {}
    text, secs, err = ask(sec, model, P["change"][0], LIMITS["writer_secs"] + 60)
    r["change"] = {**score_numbers(text, P["change"][1]), "secs": secs, "err": err}
    out["change"] = text
    if full or time.time() < deadline:
        text, secs, err = ask(sec, model, P["link"], LIMITS["story_secs"] + 60)
        r["link"] = {"secs": secs, "err": err, "chars": len(text)}
        out["link"] = text
    return r, out


def decide(role, new, cur, ans_new, ans_cur, P):
    """(switch?, reason). A newcomer must do at least as well as today's model on everything that is measured."""
    p, cp = new.get("pivots", {}), (cur or {}).get("pivots", {})
    cur_ok = bool(cur) and not cp.get("err") and cp.get("answered", 0) >= 25
    if role == "fast":
        if p.get("err") or p.get("answered", 0) < 31 or p.get("right", 0) < 28 or p.get("secs", 999) > LIMITS["fast_secs"]:
            return False, "below the bar"
        if not cur_ok:
            return False, "today's model was busy - compare next month"
        if p["right"] > cp["right"] or (p["right"] == cp["right"] and p["secs"] < 0.6 * cp.get("secs", 999)):
            return True, f"{p['right']}/31 in {p['secs']}s vs {cp['right']}/31 in {cp.get('secs')}s"
        return False, f"{p['right']}/31 in {p['secs']}s - not better than {cp['right']}/31 in {cp.get('secs')}s"
    key, lim = ("change", LIMITS["writer_secs"]) if role == "writer" else ("link", LIMITS["story_secs"])
    x, cx = new.get(key, {}), (cur or {}).get(key, {})
    if p.get("err") or p.get("right", 0) < 27 or not x or x.get("err") or x.get("secs", 999) > lim:
        return False, "below the bar"
    cur_job = bool(cx) and not cx.get("err") and bool(ans_cur.get(key))
    if role == "writer" and (x.get("share", 0) < 0.9 or (cur_job and x["share"] < cx.get("share", 0) - 0.02)):
        return False, f"numbers in the source {x.get('share')} vs {cx.get('share')}"
    if role == "writer" and cur_ok and p["right"] < cp["right"] - 1:
        return False, f"pivots {p['right']}/31 vs {cp['right']}/31"
    if not cur_job:  # busy or overloaded today is not a reason to replace it (withdrawn models: check_listed)
        return False, "today's model was busy - compare next month"
    task = P["change"][0] if key == "change" else P["link"]
    win = judge(task, ans_new.get(key, ""), ans_cur[key], {new["model"], (cur or {}).get("model", "")})
    if win is None:
        return False, "no judge available - try next month"
    return (True, "preferred by the judge in both orders") if win else (False, "the judge preferred today's model")


def monthly(minutes=50):
    deadline = time.time() + minutes * 60
    m = load()
    for role, x in list(m.get("roles", {}).items()):  # demoted for being unreliable: back in first place for the exam
        if x.get("demoted"):
            use = [tuple(u) for u in x["use"]]
            back = [u for u in use if u[1] == x["demoted"]]
            m["roles"][role] = {"use": back + [u for u in use if u[1] != x["demoted"]], "since": now_ist(),
                                "why": "back first for this month's check"}
    found = offered()
    if not found:
        say("Model check: no provider answered - nothing changed")
        return
    say("Model check: providers offer " + ", ".join(f"{s} {len(v)}" for s, v in found.items()))
    say("  free on OpenRouter: " + ", ".join(found.get("openrouter", [])))
    P = {"pivots": exam_pivots(), "change": exam_change(), "link": exam_link()}
    check = {"at": now_ist(), "offered": {s: len(v) for s, v in found.items()}, "results": [], "changes": []}
    # today's models first, on the same day and the same material, so the comparison is fair
    base, base_ans = {}, {}
    for role in C.DEFAULT_ROLES:
        sec, model = current(m, role)[0]
        if (sec, model) in base:
            base[role], base_ans[role] = base[(sec, model)], base_ans[(sec, model)]
            continue
        say(f"  today's {role}: {model}")
        r, a = run_exam(sec, model, P, deadline, full=True)
        if any((r.get(k) or {}).get("err") for k in ("pivots", "change", "link")):
            say("    busy - one more try in 2 minutes")
            time.sleep(120)
            r, a = run_exam(sec, model, P, deadline, full=True)
        r["listed"] = model in found.get(sec, [model])
        base[role] = base[(sec, model)] = r
        base_ans[role] = base_ans[(sec, model)] = a
        check["results"].append({**r, "role": role, "current": True})
    for sec, model in newcomers(m, found):
        if time.time() > deadline:
            say("  out of time - the rest next month")
            break
        say(f"  newcomer: {sec} {model}")
        r, a = run_exam(sec, model, P, deadline)
        m.setdefault("tested", {})[f"{sec}|{model}"] = r
        check["results"].append(r)
        for role in C.DEFAULT_ROLES:
            ok, why = decide(role, r, base.get(role), a, base_ans.get(role, {}), P)
            r.setdefault("verdict", {})[role] = why
            if ok:
                old = current(m, role)
                use = [(sec, model)] + [x for x in old if x[1] != model][:2]
                m.setdefault("roles", {})[role] = {"use": use, "since": now_ist(), "why": why}
                ev = {"at": now_ist(), "role": role, "from": old[0][1], "to": model, "why": why}
                m.setdefault("events", []).append(ev)
                check["changes"].append(ev)
                r.setdefault("switched", []).append(role)
                base[role], base_ans[role] = r, a  # later newcomers must beat the new choice
                say(f"    -> now does the {role} job ({why})")
    # rank the passers per role, for a same-day swap if a model disappears (check_listed)
    for role in C.DEFAULT_ROLES:
        ok = [x for x in check["results"] if not x.get("pivots", {}).get("err") and x.get("pivots", {}).get("right", 0) >= 27]
        ok.sort(key=lambda x: (-x["pivots"]["right"], -(x.get("change", {}).get("share") or 0), x["pivots"].get("secs", 999)))
        m.setdefault("ranked", {})[role] = [[x["sec"], x["model"]] for x in ok][:5]
    for x in check["results"]:
        x.pop("text", None)
    m.setdefault("checks", []).append(check)
    save(m)
    say(f"Model check done: {len(check['results'])} models examined, {len(check['changes'])} change(s)")


def check_listed():
    """Daily and cheap (one list call per provider): a job whose model has been withdrawn moves to the next-best
    model from the last monthly check that is still offered. Never raises."""
    try:
        m = load()
        found = offered()
        changed = False
        for role in C.DEFAULT_ROLES:
            use = current(m, role)
            sec, model = use[0]
            if sec not in found or model in found[sec]:
                continue  # provider didn't answer (say nothing) or the model is still there
            nxt = next(((s, i) for s, i in [tuple(x) for x in m.get("ranked", {}).get(role, [])] + use[1:]
                        if i != model and i in found.get(s, [])), None)
            ev = {"at": now_ist(), "role": role, "from": model, "to": nxt[1] if nxt else "(next in its chain)",
                  "why": "no longer offered by the provider"}
            m.setdefault("events", []).append(ev)
            if nxt:
                m.setdefault("roles", {})[role] = {"use": [nxt] + [x for x in use[1:] if x != nxt], "since": now_ist(),
                                                   "why": "previous model withdrawn"}
            say(f"  {role}: {model} is no longer offered -> {ev['to']}")
            changed = True
        if changed:
            save(m)
            C._ROLES = None
    except Exception as e:
        say(f"  model list check skipped: {str(e)[:100]}")


def check_reliability(days=2, min_calls=10, floor=0.2):
    """Daily, no AI: a job whose first-choice model answered under 20% of its requests in the last 2 days (allowance
    run-outs not counted) moves that model behind its backup. The monthly check puts it back first and tests it again."""
    try:
        H = json.loads((C.DATA / "health.json").read_text(encoding="utf-8"))
        cut = (dt.datetime.now(IST) - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
        runs = [x for x in H.get("runs", []) if x.get("at", "") >= cut]
        m = load()
        changed = False
        for role in C.DEFAULT_ROLES:
            use = current(m, role)
            if len(use) < 2:  # a one-model job falls back to the writer's model (as trackers.py does)
                use = use + [u for u in current(m, "writer")[:1] if u not in use]
            if len(use) < 2:
                continue
            sec, model = use[0]
            ok = sum(v for x in runs for k, v in (x.get("ok") or {}).items() if k.endswith(" " + model))
            bad = sum(v for x in runs for k, v in (x.get("fail") or {}).items() if k.endswith(" " + model))
            if ok + bad >= min_calls and ok / (ok + bad) < floor:
                new = use[1:] + [use[0]]
                why = f"answered {ok} of {ok + bad} requests in the last {days} days"
                m.setdefault("roles", {})[role] = {"use": new, "since": now_ist(), "why": "unreliable: " + why,
                                                   "demoted": model}
                m.setdefault("events", []).append({"at": now_ist(), "role": role, "from": model, "to": new[0][1],
                                                   "why": f"{model.split('/')[-1]} {why} - moved behind its backup"})
                say(f"  {role}: {model} {why} -> {new[0][1]} first")
                changed = True
        if changed:
            save(m)
            C._ROLES = None
    except Exception as e:
        say(f"  model reliability check skipped: {str(e)[:100]}")


if __name__ == "__main__":
    monthly(int(sys.argv[1]) if len(sys.argv) > 1 else 50)
