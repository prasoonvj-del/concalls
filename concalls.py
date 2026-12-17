#!/usr/bin/env python3
"""
Concall Summaries - simple and transparent.

  1. Test AI          - 10-second check that your AI key works
  2. Download list    - finds earnings-call transcripts filed on BSE
  3. Summarise        - by sector or by company; writes one Markdown file per concall
  4. Open summaries   - one HTML page to browse everything

Run with no arguments (or double-click "Concall Summaries.bat") for the menu.
"""
import configparser
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

try:
    import requests
    from pypdf import PdfReader
    import markdown as mdlib
except ImportError:
    print("Missing libraries. Double-click setup.bat first.")
    input("Press Enter to close")
    sys.exit(1)
try:  # connects like Chrome; BSE blocks plain Python
    from curl_cffi import requests as cffi
except ImportError:
    cffi = None
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE = Path(__file__).resolve().parent
IS_TABLET = "com.termux" in os.environ.get("PREFIX", "")  # running in Termux on Android
DATA = BASE / "data"
PDF_DIR = DATA / "pdf"
TXT_DIR = DATA / "text"
OUT_DIR = BASE / "summaries"
LIB_FILE = DATA / "library.json"
CONFIG_FILE = BASE / "config.ini"
PAGE_FILE = BASE / "summaries.html"

BSE_API = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_PDF = ["https://www.bseindia.com/xml-data/corpfiling/AttachLive/",
           "https://www.bseindia.com/xml-data/corpfiling/AttachHis/"]

SECTORS = [
    "Textiles & Apparel", "Pharma & Healthcare Products", "Hospitals & Diagnostics", "Banks",
    "NBFC & Financial Services", "Capital Markets & Wealth", "Insurance", "IT & Software", "Telecom", "Automobiles",
    "Auto Components", "Chemicals", "Paints & Coatings", "Fertilisers & Agrochemicals", "Metals & Mining", "Oil & Gas",
    "Power & Utilities", "Capital Goods & Engineering", "Defence & Aerospace", "Electrical & Electronics",
    "Construction & Infrastructure", "Cement & Building Materials", "Real Estate", "FMCG & Food",
    "Consumer Durables", "Retail & E-commerce", "Media & Entertainment", "Hotels & Travel",
    "Logistics & Shipping", "Paper & Packaging", "Plastics & Pipes", "Agri & Sugar",
    "Services & Others",
]

SUMMARY_PROMPT = """You are an experienced Indian equity research analyst. Below is the transcript of the earnings conference call of {company} (filed on BSE on {date}).

Write a concise, factual summary in Markdown for a fundamental investor.
Rules:
- Use ONLY what is in the transcript. Never guess or add outside knowledge.
- Keep numbers exactly as stated, with units (Rs crore, %, bps, tonnes, YoY/QoQ).
- Skip any section the call did not discuss.
- Attribute forward-looking statements to management.
- Crisp bullets, no filler.

Use exactly this structure:

**Quarter:** <as stated in the call, e.g. Q2 FY27>
**Tone:** <Positive / Mixed / Cautious / Negative> - <one-line reason>

### Key numbers
### Revenue mix
(only if the call gives it: each segment / product / customer type / geography as a share of revenue or its revenue,
this quarter, and a year or quarter earlier if said - e.g. "Radiology 37% of revenue (vs 32% in FY24)". Skip if none.)
### Highlights
### Guidance & outlook
### Demand & industry commentary
### Costs, margins & raw materials
### Capex, capacity & expansion
### Balance sheet, debt & working capital
### Risks & concerns flagged
### Notable analyst Q&A
(3-6 most revealing questions and how management answered; note if they dodged)
### One-line takeaway

Finally, add this block at the very end for a peer-comparison table. Numbers only (no units, no % sign,
no commas); write na when the call doesn't state it or it doesn't apply. Use figures for the quarter
discussed; growth is year-on-year. Net debt: negative means net cash.
```metrics
revenue_cr:\nrevenue_growth_yoy_pct:\nebitda_margin_pct:\nebitda_margin_change_bps_yoy:\npat_cr:\npat_growth_yoy_pct:\ncapacity_utilisation_pct:\nnet_debt_cr:\ncapex_guidance_cr:\nloan_book_or_aum_growth_yoy_pct:\nnim_pct:\ngross_npa_pct:\ncredit_cost_pct:
guidance: <raised / cut / maintained / initiated / none>
```
"""

OVERVIEW_PROMPT = """You are a senior Indian equity analyst covering {sector}. Below are summaries of the {quarter} earnings calls of {n} companies in this sector.

Write a sector overview in Markdown: what are managements across the sector saying? Use only the summaries; name companies when attributing views; show where they agree AND disagree; keep numbers as given; skip sections with nothing to say.

# {sector}: what managements are saying ({quarter})
## Big picture
## Demand outlook - consensus and divergence
## Costs, raw materials & margins
## Capex & capacity
## What changed since last quarter
(only if the summaries include last-quarter comparisons: guidance raised/cut, tone shifts, delivery on promises)
## What to watch next quarter
## Bullish vs cautious
(table: Company | Tone | Key reason)
## Company one-liners

Formatting (it is shown on a web page and phone): plain Markdown only - headings, short paragraphs, bullets with a
**bold lead-in**, and Markdown tables (| a | b |) where a table helps. Never use code blocks (```), ASCII-art boxes or
+----+ borders, emojis or horizontal rules. Keep each bullet to one or two sentences. In "What we were watching", one
short bullet per watched item, grouped: items that showed up first, then partly, not yet, went the other way.

SUMMARIES:
{body}
"""

CLASSIFY_PROMPT = """Put each Indian listed company below into exactly ONE of these sectors:
{sectors}

Use what you know about each company's main business. If you don't know it and the name doesn't make it obvious, answer Services & Others.
Reply with one line per company in exactly this form, nothing else:
<code>|<sector>

{rows}
"""


# ============================================================================ basics

def here(rel):
    """A saved path inside this folder (works for paths saved on Windows or Android)."""
    return BASE / str(rel).replace("\\", "/")


def ascii_tables(text):
    """AI writers sometimes draw a table in a code block with +---+ borders. Turn it into a real (markdown) table;
    any other code block loses its fence so it reads as text."""
    def conv(block):
        rows, cur = [], None
        for ln in block.splitlines():
            t = ln.strip()
            if not t:
                continue
            if re.fullmatch(r"[+\-=|: ]+", t) and "-" in t:  # a border line: ends the row being built
                if cur:
                    rows.append(cur)
                cur = None
                continue
            if t.startswith("|"):
                cells = [c.strip() for c in t.strip("|").split("|")]
                if cur is None:
                    cur = cells
                else:
                    cur = [((a + " " + b).strip()) for a, b in zip(cur + [""] * (len(cells) - len(cur)), cells + [""] * (len(cur) - len(cells)))]
            else:
                return None
        if cur:
            rows.append(cur)
        if not rows:
            return None
        n = max(len(r) for r in rows)
        rows = [r + [""] * (n - len(r)) for r in rows]
        if n == 1:  # a one-column box is just a heading / note
            return "\n".join(f"**{r[0]}**" for r in rows)
        head, body, cap = rows[0], rows[1:], ""
        if sum(1 for c in head if c) == 1 and body:  # a title row spanning the box
            cap, head, body = next(c for c in head if c), body[0], body[1:]
        if not body:
            return (f"**{cap}**\n\n" if cap else "") + " · ".join(c for c in head if c)
        cell = lambda c: re.sub(r"(?<!^)\s*(?:^|\s)[*•]\s", "<br>• ", c).replace("* ", "• ", 1) if c.startswith(("* ", "• ")) else c  # noqa: E731
        tc = lambda x: " ".join(w if any(ch.isdigit() for ch in w) else w.capitalize() for w in x.split()) if x.isupper() else x  # noqa: E731
        out = ([f"**{tc(cap)}**", ""] if cap else []) + ["| " + " | ".join(tc(h) for h in head) + " |", "|" + "---|" * n]
        out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in body]
        return "\n".join(out)

    def rep(m):
        body = m.group(1)
        if re.search(r"^\s*\+[-=+]{6,}", body, re.M):
            parts = re.split(r"\n\s*\n", body.strip())
            got = [conv(p) for p in parts]
            if all(got):
                return "\n\n" + "\n\n".join(got) + "\n\n"
        return "\n" + body + "\n"
    return re.sub(r"```[a-zA-Z]*\s*\n?(.*?)```", rep, text or "", flags=re.S)


def md(text):
    """Markdown -> HTML, tolerant of AI formatting (headings/lists stuck to the end of a table)."""
    text = re.sub(r"&amp;(?=[\s\w])", "&", text or "")  # the writer's own "&amp;" would show as text
    lines, out = ascii_tables(text).splitlines(), []
    for i, ln in enumerate(lines):
        prev = out[-1] if out else ""
        if prev.strip().startswith("|") and not ln.strip().startswith("|"):
            out.append("")  # end the table before the next block
        elif re.match(r"\s*#{1,6} ", ln) and prev.strip():
            out.append("")  # headings need a blank line before them
        elif re.match(r"\s*\|", ln) and prev.strip() and not prev.strip().startswith("|"):
            out.append("")  # tables too
        elif re.match(r"(?:[-*+]|\d+\.) \S", ln) and prev.strip() and not re.match(r"\s*(?:[-*+]|\d+\.) ", prev) \
                and not prev.startswith(" "):
            out.append("")  # a list straight after a paragraph line (no blank line) is still a list
        elif re.match(r"\*\*[^*]{2,60}:?\*\*", ln) and prev.strip() and not re.match(r"\s*(?:[-*+]|\d+\.) ", prev):
            out.append("")  # "**Divergence:**" on its own line starts a new paragraph
        out.append(ln)
    return mdlib.markdown("\n".join(out), extensions=["tables", "sane_lists"])


HEALTH = {"errors": [], "kept": 0, "ok": {}, "fail": {}, "quota": {}}  # this run's record (written by daily.py)
# A free allowance that's used up stays used up until its provider resets it: don't keep asking (each ask is a wasted
# wait and used to show as a "failure"). Reset times in UTC: Groq / OpenRouter at midnight, Google at 08:00 (midnight
# Pacific = 1:30 pm IST). Kept in data/spent.json so later updates the same day skip it straight away.
SPENT_FILE = DATA / "spent.json"
RESET_UTC = {"Groq": 0, "OpenRouter": 0, "Gemini": 8, "Mistral": 0}


def _next_reset(provider):
    now = dt.datetime.now(dt.timezone.utc)
    h = RESET_UTC.get(provider, 0)
    t = now.replace(hour=h, minute=5, second=0, microsecond=0)
    return (t if t > now else t + dt.timedelta(days=1)).timestamp()


def spent():
    try:
        d = json.loads(SPENT_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}
    now = time.time()
    return {k: v for k, v in d.items() if v > now}


def mark_spent(name, provider):
    d = spent()
    d[name] = _next_reset(provider)
    try:
        SPENT_FILE.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass


def say(msg=""):
    print(msg, flush=True)
    m = str(msg)
    if m.lstrip().startswith("!!") and "out of time this run" not in m:  # paused work resumes next run: not a failure
        ls = [x.strip() for x in m.strip().splitlines() if x.strip()]
        HEALTH["errors"].append((ls[0] + (" " + ls[-1] if len(ls) > 1 else ""))[:200])
    if "keeping the earlier" in m or "keeping the last good" in m:
        HEALTH["kept"] += 1


def heavy_ok(kind="groq"):
    """Bulk background reading runs right after its AI's free daily allowance resets, and stops early enough that
    the evening news updates keep some: Groq (Qwen) resets 5:30 am IST -> 5:30 am-3 pm; Gemini resets 1:30 pm IST
    (midnight US Pacific) -> 1:30-7 pm."""
    t = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5, minutes=30)
    m = t.hour * 60 + t.minute
    return 330 <= m < 900 if kind == "groq" else 810 <= m < 1140


def load_lib():
    if LIB_FILE.exists():
        lib = json.loads(LIB_FILE.read_text(encoding="utf-8"))
    else:
        lib = {}
    lib.setdefault("calls", {})
    lib.setdefault("sectors", {})
    lib.setdefault("overviews", {})
    apply_sector_fixes(lib)
    return lib


def apply_sector_fixes(lib):
    """sector_fixes.txt: hand corrections, applied every time the library loads."""
    f = BASE / "sector_fixes.txt"
    if not f.exists():
        return
    for ln in f.read_text(encoding="utf-8").splitlines():
        p = [x.strip() for x in ln.split("|")]
        if ln.strip().startswith("#") or len(p) < 2 or not p[0] or p[1] not in SECTORS:
            continue
        lib["sectors"][p[0]] = p[1]
        if len(p) > 2 and p[2]:
            lib.setdefault("industries", {})[p[0]] = p[2]


def save_lib(lib):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = LIB_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(lib, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(LIB_FILE)


def norm(name):
    s = name.lower().replace("&", " and ").replace("'", "").replace(".", "")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(limited|ltd|the)\b", " ", s)
    return re.sub(r"\s+", "", s)


def safe_name(s):
    return re.sub(r'[<>:"/\\|?*]+', "", s).strip()[:90] or "x"


def quarter_from_date(d):
    m, y = d.month, d.year
    q, fy = ((1, y + 1) if m in (7, 8, 9) else (2, y + 1) if m in (10, 11, 12)
             else (3, y) if m in (1, 2, 3) else (4, y))
    return f"Q{q} FY{fy % 100:02d}"


def quarter_key(q):
    m = re.match(r"Q(\d) FY(\d\d)", q or "")
    return (int(m.group(2)), int(m.group(1))) if m else (0, 0)


def latest_per_company(calls):
    """One call per company per quarter (companies sometimes re-file)."""
    best = {}
    for c in calls:
        k = (norm(c["company"]), c["quarter"])
        if k not in best or c["date"] > best[k]["date"]:
            best[k] = c
    return sorted(best.values(), key=lambda c: c["company"])


def ask(prompt, default=""):
    v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    return v or default


# ============================================================================ AI

class AIError(Exception):
    pass


class QuotaOver(AIError):
    pass


class AI:
    """Any OpenAI-compatible endpoint: Gemini (default), Groq, OpenRouter, Ollama..."""

    def __init__(self, section="ai"):
        cp = configparser.ConfigParser()
        cp.read(CONFIG_FILE, encoding="utf-8")
        c = cp[section] if cp.has_section(section) else {}
        self.section = section
        self.patient = True  # set False when a backup provider can take over
        # Most free tiers other than Gemini accept only a few thousand tokens per request;
        # longer transcripts are then summarised in parts (0 = no limit).
        self.max_input_tokens = int(c.get("max_input_tokens", "0" if section in ("ai", "mistral", "sambanova", "openrouter", "nvidia") else "5000") or 0)
        if os.environ.get("XAI_API_KEY") or os.environ.get("GROK_API_KEY", "").startswith("xai-") or \
                c.get("api_key", "").strip().startswith("xai-"):
            self.max_input_tokens = 0 if section != "ai" else self.max_input_tokens  # Grok takes whole transcripts
        # In the cloud (GitHub Actions) keys come from encrypted secrets, not config.ini
        names = {"ai": ("GEMINI_API_KEY",), "mistral": ("MISTRAL_API_KEY",),
                 "sambanova": ("SAMBANOVA_API_KEY",), "openrouter": ("OPENROUTER_API_KEY",),
                 "nvidia": ("NVIDIA_API_KEY",)}.get(
            section, ("GROQ_API_KEY", "GROK_API_KEY", "XAI_API_KEY"))
        env_key = next((os.environ[n].strip() for n in names if os.environ.get(n, "").strip()), "")
        self.key = env_key or c.get("api_key", "").strip()
        default_url = {"ai": "https://generativelanguage.googleapis.com/v1beta/openai",
                       "mistral": "https://api.mistral.ai/v1",
                       "sambanova": "https://api.sambanova.ai/v1", "openrouter": "https://openrouter.ai/api/v1",
                       "nvidia": "https://integrate.api.nvidia.com/v1"}.get(section, "https://api.groq.com/openai/v1")
        self.url = c.get("base_url", default_url).strip().rstrip("/")
        self.model = c.get("model", "mistral-large-latest" if section == "mistral" else "auto").strip()
        if section == "mistral":  # free "Experiment" plan: large model first, smaller ones if its limit is used
            self.backups = [m for m in ("mistral-medium-latest", "mistral-small-latest") if m != self.model]
        # the key tells us the provider, whatever config.ini says (Groq: gsk_..., xAI Grok: xai-...)
        if self.key.startswith("xai-"):
            self.url, self.provider = "https://api.x.ai/v1", "xAI Grok"
            if "x.ai" not in c.get("base_url", ""):
                self.model = "auto"
        elif self.key.startswith("gsk_"):
            self.url, self.provider = "https://api.groq.com/openai/v1", "Groq"
        elif "mistral.ai" in self.url:
            self.provider = "Mistral"
        elif "sambanova" in self.url:
            self.provider = "SambaNova"
        elif "openrouter.ai" in self.url:
            self.provider = "OpenRouter"
        elif "nvidia.com" in self.url:
            self.provider = "NVIDIA"
        else:
            self.provider = "Gemini" if "generativelanguage" in self.url else self.url.split("/")[2]
        self.max_wait = int(c.get("max_wait_seconds", "180") or 180)
        self.pause = float(c.get("seconds_between_calls", "5") or 5)
        self.max_chars = int(c.get("max_transcript_chars", "250000") or 250000)
        self.reasoning = "generativelanguage" in self.url or self.model.startswith("gemini")
        if section != "ai" and (not self.key or "PASTE" in self.key.upper()):
            raise AIError("no backup configured")
        if not self.key or "PASTE" in self.key.upper():
            raise AIError("No API key yet. Open config.ini in Notepad and paste your key after api_key = "
                          "(free Gemini key: https://aistudio.google.com/apikey)")

    def _headers(self):
        return {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}

    def _pick_model(self):
        if self.model.lower() != "auto":
            return
        say("  Finding the best free model for your key ...")
        try:
            r = requests.get(f"{self.url}/models", headers=self._headers(), timeout=30)
        except requests.RequestException as e:
            raise AIError(f"Can't reach the AI server: {e}")
        if r.status_code in (400, 401, 403):
            raise AIError(f"The AI server rejected your key ({r.status_code}): {self._msg(r)}")
        if r.status_code != 200:
            raise AIError(f"Couldn't list models ({r.status_code}): {self._msg(r)}")
        ids = [m.get("id", "").replace("models/", "") for m in r.json().get("data", [])]
        if not any("gemini" in i for i in ids):
            # Groq / xAI / others: take the best general chat model on offer
            prefs = ["openai/gpt-oss-120b", "gpt-oss-120b", "deepseek-v3", "llama-3.3-70b", "moonshotai/kimi-k2",
                     "kimi-k2", "qwen3-235b", "llama-4-maverick", "qwen/qwen3-32b", "qwen3-32b", "llama-4-scout",
                     "openai/gpt-oss-20b", "gpt-oss-20b"]
            skip = ("whisper", "tts", "guard", "embed", "image", "vision", "audio", "playai", "compound", "imagine",
                    "8b", "1b", "3b", "7b", "instant", "distill", "e5-", "ocr", "speech", "rerank", "orpheus", "allam",
                    "safeguard", "prompt-guard")
            chat = [i for i in ids if not any(x in i.lower() for x in skip)]

            def pref(i):  # free limits are per model: order every usable model, best first
                lo = i.lower()
                return next((n for n, p in enumerate(prefs) if p in lo), len(prefs))
            chat.sort(key=pref)
            pick = next((i for i in chat if pref(i) < len(prefs)), None)
            if not pick and any("grok" in i for i in chat):
                grok = [i for i in chat if "grok" in i]
                pick = next((i for i in grok if "fast" in i), None) or next((i for i in grok if "mini" in i), None) or grok[0]
            if not pick and chat:
                pick = chat[0]
            if not pick:
                raise AIError(f"No usable model found for {self.url}")
            self.model, self.backups = pick, [i for i in chat if i != pick]
            say(f"  Using {pick}" + (f" (then {', '.join(self.backups[:4])})" if self.backups else ""))
            return
        self.reasoning = True  # ask Gemini to think briefly - much faster
        bad = ("image", "tts", "audio", "live", "embed", "robotics", "computer", "preview", "exp", "native")
        flash = [i for i in ids if "flash" in i and not any(b in i for b in bad)]

        def rank(i):
            v = re.search(r"(\d+(?:\.\d+)?)", i)
            return ("lite" in i, -(float(v.group(1)) if v else 99), i)

        flash.sort(key=rank)
        if not flash:
            raise AIError(f"No suitable model found. Models available: {', '.join(ids[:15])}")
        last = DATA / "working_model.txt"  # start with whichever model worked last time
        # (never start on a Lite model just because it was the fallback last time - quality first)
        if last.exists() and last.read_text(encoding="utf-8").strip() in flash and "lite" not in last.read_text(encoding="utf-8"):
            m = last.read_text(encoding="utf-8").strip()
            flash.remove(m)
            flash.insert(0, m)
        if getattr(self, "lite_first", False):  # routine jobs: Flash-Lite models (bigger free limits) first
            flash.sort(key=lambda i: "lite" not in i)
        if getattr(self, "no_lite", False):  # quality work: full models only - wait for tomorrow rather than use Lite
            flash = [i for i in flash if "lite" not in i]
            if not flash:
                raise QuotaOver("No full-quality model available")
        self.model = flash[0]
        self.backups = flash[1:]
        say(f"  Models to try, in order: {', '.join(flash[:5])}")

    @staticmethod
    def _msg(r):
        try:
            js = r.json()
            js = js[0] if isinstance(js, list) and js else js
            return (js.get("error") or {}).get("message") or str(js)[:300]
        except Exception:
            return r.text[:300]

    def ask(self, prompt, label="AI", max_wait=None):
        """Send one prompt. Shows a live counter. If a model is busy or silent, switches to
        another free model straight away instead of waiting on it."""
        max_wait = max_wait or self.max_wait
        if self.model.lower() == "auto":
            self._pick_model()
        busy_waits = 0
        for _ in range(12):
            body = {"model": self.model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2}
            if self.reasoning:
                body["reasoning_effort"] = "low"
            box = {}

            def work():
                try:
                    box["r"] = requests.post(f"{self.url}/chat/completions", headers=self._headers(),
                                             json=body, timeout=(15, max_wait))
                except Exception as e:
                    box["e"] = e

            t = threading.Thread(target=work, daemon=True)
            start = time.time()
            t.start()
            while t.is_alive() and time.time() - start < max_wait + 5:
                t.join(1)
                print(f"\r    {label}: waiting for {self.model} ... {int(time.time() - start)}s ",
                      end="", flush=True)
            waited = int(time.time() - start)
            ok = "r" in box and box["r"].status_code == 200
            print(f"\r    {label}: {self.model} replied in {waited}s{' ' * 20}" if ok else "\r" + " " * 70 + "\r",
                  end="\n" if ok else "", flush=True)

            r = box.get("r")
            silent = r is None
            busy = silent or r.status_code >= 500
            if busy:
                why = f"no reply in {waited}s" if silent else f"overloaded ({r.status_code})"
                switches = getattr(self, "_switches", 0)
                if switches < len(getattr(self, "backups", [])) and self._switch(f"{self.model} {why}"):
                    self._switches = switches + 1
                    continue
                self._switches = 0
                busy_waits += 1
                if busy_waits > (2 if self.patient else 0):
                    raise AIError(f"The AI service is overloaded right now ({why}). Try again in a while, "
                                  "or switch to Groq (see README).")
                say(f"    {self.model} {why} - retrying in 20s")
                time.sleep(20)
                continue

            if r.status_code == 200:
                self._switches = 0
                try:
                    text = r.json()["choices"][0]["message"]["content"] or ""
                except Exception:
                    raise AIError(f"Unexpected reply: {r.text[:300]}")
                if not text.strip():
                    raise AIError("The AI returned an empty answer (possibly a safety block).")
                try:
                    DATA.mkdir(parents=True, exist_ok=True)
                    if not getattr(self, "lite_first", False):
                        (DATA / "working_model.txt").write_text(self.model, encoding="utf-8")
                except Exception:
                    pass
                return text.strip()
            msg = self._msg(r)
            if r.status_code == 400 and self.reasoning and "reason" in msg.lower():
                self.reasoning = False  # this model doesn't take that setting
                continue
            if r.status_code in (401, 403):
                raise AIError(f"Key rejected ({r.status_code}): {msg}")
            if r.status_code == 404 or "no longer available" in msg:
                rec = re.search(r"use (?:models/)?(gemini-[\w.-]+)", msg)
                sug = rec.group(1).rstrip(".") if rec else ""
                if sug and sug != self.model and sug not in getattr(self, "backups", []):
                    self.backups = [sug] + getattr(self, "backups", [])
                if self._switch(f"{self.model} no longer offered by Google", drop=True):
                    continue
                raise AIError(f"Model '{self.model}' isn't available: {msg[:200]}")
            if r.status_code == 429:
                if re.search(r"per ?day|daily|PerDay", msg, re.I):
                    if self._switch(f"daily free limit used on {self.model}", drop=True):
                        continue
                    raise QuotaOver("Today's free AI limit is used up. Everything done so far is saved - "
                                    "run again tomorrow and it continues where it stopped.")
                m = re.search(r"(?:retry|try again) in (?:(\d+)m)?([\d.]+)s|retryDelay\D+(\d+)", msg + r.text)
                if m:
                    wait = int(m.group(1) or 0) * 60 + int(float(m.group(2) or m.group(3))) + 3
                else:
                    wait = 60
                for left in range(wait, 0, -1):
                    print(f"\r    per-minute limit hit - resuming in {left}s ", end="", flush=True)
                    time.sleep(1)
                print("\r" + " " * 50 + "\r", end="")
                continue
            if r.status_code == 413:
                raise AIError(f"Request too large for {self.model} ({msg[:120]}). "
                              f"Lower max_input_tokens in the [{self.section}] part of config.ini.")
            raise AIError(f"AI error {r.status_code}: {msg}")
        raise AIError("The AI kept failing - try again later.")

    def _switch(self, reason, drop=False):
        """Move to the next model. A busy model goes to the back of the queue (it may recover);
        drop=True removes it for this run (retired by Google, or daily limit used)."""
        if getattr(self, "no_lite", False):  # quality work never drops to a Lite model, even when the full one is busy
            self.backups = [b for b in getattr(self, "backups", None) or [] if "lite" not in b]
        if not getattr(self, "backups", None):
            return False
        nxt = self.backups.pop(0)
        if not drop:
            self.backups.append(self.model)
        say(f"    {reason} - switching to {nxt}")
        self.model = nxt
        return True


BUILD = False  # build season (season.py): the allowance goes to completing the site, not to keeping up
# Free models that matched or beat Gemini's full model on the same concalls (tools/compare_models.py, 27 Nov 2026).
# Full-quality work (Pool(quality=True)): NVIDIA direct first (the more exact route, no daily cap), Gemini's full models
# next, the same model through OpenRouter last (50 a day). Kimi, GLM and Mistral Large timed out: not listed.
QUALITY_BACKUPS = [("nvidia", "nvidia/nemotron-3-ultra-550b-a55b"),
                   ("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free")]

# Which free model does which job. These are the starting choices (29 Nov 2026 test); the monthly model check
# (models.py, .github/workflows/models.yml) tests newer free models and writes its choices to data/models.json,
# which wins over these. Every job falls back to the rest of its chain if its model refuses or disappears.
DEFAULT_ROLES = {
    "fast": [("backup", "qwen/qwen3.8-27b")],                   # sorting news, checking pivots, clean-ups
    "writer": QUALITY_BACKUPS,                                   # business sections, concall comparisons, stories
    "storyteller": [("nvidia", "minimaxai/minimax-m3.1-flash")],  # week / month reviews that join stories
}
_ROLES = None


def role(name):
    """[(config section, model), ...] for a job - the monthly check's choice if there is one."""
    global _ROLES
    if _ROLES is None:
        try:
            _ROLES = json.loads((DATA / "models.json").read_text(encoding="utf-8")).get("roles", {})
        except Exception:
            _ROLES = {}
    r = _ROLES.get(name) or {}
    if "didn't answer" in r.get("why", ""):  # chosen only because today's model was busy (2 Dec 2026): ignore
        r = {}
    use = r.get("use")
    return [tuple(x) for x in use] if use else list(DEFAULT_ROLES[name])


class Pool:
    dead = set()  # providers that asked for payment this run, or failed twice (NVIDIA / OpenRouter)
    fails = {}
    """Gemini, Mistral and Groq (whichever have keys). Normal work goes Gemini -> Mistral -> Groq;
    bulk side jobs (pivots, decks, tab write-ups, sorting) go Mistral first to keep Gemini free for
    summaries and the big picture. A provider that fails is skipped for 15 minutes."""

    def __init__(self, bulk=False, quality=False):
        self.primary = AI("ai")
        if quality:  # full Gemini models only, no Lite and no small-context backups: better to wait a day
            self.primary.no_lite = True
            self.chain, self.down, self.pause = [self.primary], {}, self.primary.pause
            self.mistral = self.backup = self.sambanova = None
            self.primary.patient = True
            # Nemotron 3 Ultra first (fuller, as exact in the 27 Nov test), Gemini's full models next, then Ultra
            # through OpenRouter. A slow or refusing NVIDIA just hands over to Gemini; quality never drops below today's.
            first, last = [], []
            for i, (sec, model) in enumerate(role("writer")):
                if sec in {d.lower() for d in Pool.dead}:
                    continue
                try:
                    m = AI(sec)
                except AIError:
                    continue  # no key for it
                m.model, m.backups, m.patient, m.max_wait = model, [], False, 420
                (first if i == 0 else last).append(m)
            self.chain = first + [self.primary] + last
            if len(self.chain) > 1:
                self.primary.patient = False
            return
        if bulk:  # Google's free Flash allowance is only a few dozen requests a day: keep it for concall summaries,
            self.primary.lite_first = True  # the big picture and overviews; routine jobs start on Flash-Lite
        extra = {}
        for sec in ("mistral", "backup"):  # SambaNova now wants a card (Dec 2026): left out
            try:
                extra[sec] = AI(sec)
            except AIError:
                extra[sec] = None
        self.sambanova, self.mistral, self.backup = None, extra["mistral"], extra["backup"]
        helpers = [self.sambanova, self.mistral]
        order = helpers + [self.primary, self.backup] if bulk else [self.primary] + helpers + [self.backup]
        self.chain = [a for a in order if a and a.provider not in Pool.dead] or [self.primary]
        for a in self.chain:
            a.patient = a is self.chain[-1]
        self.down = {}
        self.pause = self.primary.pause

    @classmethod
    def picked(cls, specs, then=None, wait=300):
        """A chain of specific models first - e.g. [("backup", "qwen/qwen3.8-27b")] - then `then`'s own chain.
        Each model uses its provider's own free allowance; a missing key or a refusal just moves down the chain."""
        p = cls.__new__(cls)
        chain = []
        for sec, model in specs:
            try:
                a = AI(sec)
            except AIError:
                continue
            if a.provider in cls.dead or a.provider.lower() in cls.dead:
                continue
            a.model, a.backups, a.patient, a.max_wait = model, [], False, wait
            chain.append(a)
        rest = list(then.chain) if then is not None else []
        p.chain = chain + rest or rest
        if not p.chain:
            raise AIError("no AI available")
        p.down = {}
        p.pause = (then.pause if then is not None else chain[0].pause)
        p.primary = (then.primary if then is not None else chain[0])
        p.mistral = p.backup = p.sambanova = None
        return p

    def providers(self):
        """Who to try, in order, right now."""
        now = time.time()
        up = [a for a in self.chain if Pool.DOWN.get(Pool._dk(a), 0) <= now]
        # OpenRouter's free allowance (50 a day) resets at 00:05 UTC; the monthly model check runs at 20:00 UTC on
        # the 1st. Updates on the 1st leave it alone so the check can try OpenRouter's new models (17 Dec: Flint and
        # Super VL could not be examined - the day's updates had used it up).
        u = dt.datetime.now(dt.timezone.utc)
        if u.day == 1 and not os.environ.get("MD_MODEL_CHECK"):
            up = [a for a in up if a.provider != "OpenRouter"] or up
        return up or self.chain[-1:]

    DOWN = {}  # provider (+ Flash / Lite) -> resting until; shared, so a new pool doesn't retry a busy Google at once

    @staticmethod
    def _dk(a):
        return f"{a.provider} {a.model if a.provider in ('NVIDIA', 'OpenRouter') else ''}".strip() + (
            "/lite" if getattr(a, "lite_first", False) else "") + ("/full" if getattr(a, "no_lite", False) else "")

    def ask(self, prompt, label="AI", max_wait=None):
        """Returns (text, ai_used), moving down the chain when a provider fails."""
        return self.run(lambda ai: ai.ask(prompt, label=label, max_wait=max_wait))

    def run(self, job):
        last = None
        used_up = spent()
        key = lambda a: f"{a.provider} {a.model}".strip() + (" /lite" if getattr(a, "lite_first", False) else "") + (
            " /full" if getattr(a, "no_lite", False) else "")  # Google's Flash and Flash-Lite allowances are separate
        tried = [a for a in self.providers() if key(a) not in used_up] or self.providers()
        for i, ai in enumerate(tried):
            name = f"{ai.provider} {ai.model}".strip()
            try:
                out = job(ai), ai
                HEALTH["ok"][name] = HEALTH["ok"].get(name, 0) + 1
                return out
            except AIError as e:
                last = e
                if isinstance(e, QuotaOver) or re.search(r"(?i)daily|limit is used up|quota|free-models-per-day", str(e)):
                    HEALTH["quota"].setdefault(name, (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5, minutes=30)).strftime("%H:%M"))
                    mark_spent(key(ai), ai.provider)  # not a failure: the day's free allowance is simply gone
                else:
                    HEALTH["fail"][name] = HEALTH["fail"].get(name, 0) + 1
                if re.search(r"\b402\b|payment method", str(e), re.I):  # wants a card: leave it out for the whole run
                    Pool.dead.add(ai.provider)
                    self.chain = [a for a in self.chain if a is not ai] or self.chain
                Pool.fails[ai.provider] = Pool.fails.get(ai.provider, 0) + 1
                if Pool.fails[ai.provider] >= 2 and ai.provider in ("NVIDIA", "OpenRouter"):
                    Pool.dead.add(ai.provider.lower())  # slow or refusing twice: not again this run
                    self.chain = [a for a in self.chain if a is not ai] or self.chain
                if i + 1 < len(tried):
                    nxt = tried[i + 1]
                    say(f"    {ai.provider} unavailable ({str(e)[:90]})\n"
                        f"    -> using {nxt.provider} {nxt.model} for the next 15 minutes")
                    Pool.DOWN[Pool._dk(ai)] = time.time() + 900  # shared by every pool this run (one per sector)
                    continue
                raise
        raise last


def test_ai():
    ok = False
    for section, name in (("ai", "Main AI (Gemini)"), ("sambanova", "SambaNova"), ("mistral", "Mistral"),
                          ("backup", "Backup AI (Groq)")):
        say(f"\nTesting {name} ...")
        try:
            ai = AI(section)
        except AIError as e:
            say("  not set up (optional - see README)" if section != "ai" else f"  PROBLEM: {e}")
            continue
        try:
            t = time.time()
            out = ai.ask("Reply with exactly: OK", label="test", max_wait=45)
            say(f"  SUCCESS - {ai.model} answered '{out[:40]}' in {time.time() - t:.0f}s.")
            ok = True
        except AIError as e:
            say(f"  PROBLEM: {e}")
    return ok


# ============================================================================ BSE

_sess = None
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com",
    "Accept": "application/json, text/plain, */*", "Accept-Language": "en-IN,en;q=0.9",
}


class CurlResponse:
    def __init__(self, status, content):
        self.status_code, self.content = status, content
        self.text = content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class CurlSession:
    """Uses the curl program (HTTP/2, browser-like) - for Android/Termux, where curl_cffi won't install."""
    headers = {}

    def get(self, url, params=None, timeout=40):
        if params:
            url += ("&" if "?" in url else "?") + requests.compat.urlencode(params)
        fd, tmp = tempfile.mkstemp()
        os.close(fd)
        cmd = ["curl", "-sS", "-L", "--compressed", "--http2", "-m", str(int(timeout)), "-o", tmp, "-w", "%{http_code}"]
        for k, v in BROWSER_HEADERS.items():
            cmd += ["-H", f"{k}: {v}"]
        try:
            out = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=timeout + 10)
            if out.returncode != 0:
                raise ConnectionError(out.stderr.strip()[:150] or f"curl exit {out.returncode}")
            return CurlResponse(int(out.stdout.strip() or 0), Path(tmp).read_bytes())
        finally:
            os.remove(tmp)


def bse():
    global _sess
    if _sess is None:
        if cffi is not None:  # laptop: connect exactly like Chrome
            _sess = cffi.Session(impersonate="chrome")
            _sess.headers.update({k: v for k, v in BROWSER_HEADERS.items() if k != "User-Agent"})
        elif shutil.which("curl"):  # tablet (Termux)
            _sess = CurlSession()
        else:
            _sess = requests.Session()
            _sess.headers.update(BROWSER_HEADERS)
    return _sess


def bse_query(frm, to, subcategory, cat=None, scrip="", budget=None):
    rows, page = [], 1
    stop = time.time() + budget if budget else None
    while page <= 300:
        if stop and time.time() > stop:
            say(f"  BSE list: stopped after {page - 1} pages (time budget) - rest next run")
            break
        params = {"pageno": page, "strCat": cat or ("Company Update" if subcategory != "-1" else "-1"),
                  "strPrevDate": frm.strftime("%Y%m%d"), "strToDate": to.strftime("%Y%m%d"),
                  "strScrip": scrip, "strSearch": "P", "strType": "C", "subcategory": subcategory}
        for attempt in range(4):
            try:
                r = bse().get(BSE_API, params=params, timeout=40)
                if r.status_code == 403:
                    raise RuntimeError("BSE refused the connection (403). Run setup.bat to install curl_cffi.")
                r.raise_for_status()
                try:
                    js = r.json()
                except ValueError:
                    raise ValueError(f"not JSON (HTTP {r.status_code}): {r.text[:80]!r}")
                break
            except RuntimeError:
                raise
            except Exception as e:
                if attempt == 3:
                    raise RuntimeError(f"BSE not responding: {str(e)[:150]}")
                time.sleep(3 * (attempt + 1))
        table = js.get("Table") or []
        if not table:
            break
        rows += table
        total = (js.get("Table1") or [{}])[0].get("ROWCNT")
        if total and len(rows) >= int(total):
            break
        page += 1
        time.sleep(0.4)
    return rows


def is_transcript(row):
    text = " ".join(str(row.get(k) or "") for k in ("NEWSSUB", "HEADLINE", "SUBCATNAME")).lower()
    return "transcript" in text and str(row.get("ATTACHMENTNAME") or "").lower().endswith(".pdf")


def download_list(days):
    lib = load_lib()
    to = dt.date.today()
    frm = to - dt.timedelta(days=days)
    say(f"\nLooking for concall transcripts filed on BSE, {frm:%d %b} - {to:%d %b %Y}")
    day = frm
    while day <= to:
        end = min(day + dt.timedelta(days=6), to)
        print(f"  {day:%d %b} - {end:%d %b} ... ", end="", flush=True)
        rows = [r for r in bse_query(day, end, "Earnings Call Transcript") if is_transcript(r)]
        # many companies (e.g. Zen Technologies) file their transcript as "Analyst / Investor Meet"
        try:
            rows += [r for r in bse_query(day, end, "Analyst / Investor Meet") if is_transcript(r)]
        except Exception as e:
            say(f"(investor-meet filings skipped: {str(e)[:60]}) ", )
        if not rows:
            rows = [r for r in bse_query(day, end, "-1") if is_transcript(r)]
        say(f"{len(rows)} transcripts")
        add_transcripts(lib, rows)
        day = end + dt.timedelta(days=1)
    save_lib(lib)
    companies = {c["code"] for c in lib["calls"].values()}
    say(f"\nDone. Library: {len(lib['calls'])} transcripts from {len(companies)} companies.")


def pdf_url(call):
    """Full address of a call's transcript on BSE."""
    p = call.get("pdf_url") or call.get("pdf") or ""
    return p if not p or p.startswith("http") else BSE_PDF[0] + p


def add_transcripts(lib, rows):
    new = 0
    for row in rows:
        if True:
            try:
                d = dt.datetime.fromisoformat(str(row.get("NEWS_DT") or row.get("DT_TM"))[:19])
            except ValueError:
                continue
            att = row["ATTACHMENTNAME"]
            cid = f"{row.get('SCRIP_CD')}_{Path(att).stem}"[:120]
            if cid not in lib["calls"]:
                lib["calls"][cid] = {
                    "id": cid, "code": str(row.get("SCRIP_CD")),
                    "company": (row.get("SLONGNAME") or "").strip() or str(row.get("SCRIP_CD")),
                    "date": d.strftime("%Y-%m-%d"), "quarter": quarter_from_date(d), "pdf": att}
                new += 1
    return new


def transcripts_for(code, days=200):
    """All transcripts one company filed recently (for a request from the website)."""
    lib = load_lib()
    to = dt.date.today()
    rows = []
    for sub in ("Earnings Call Transcript", "Analyst / Investor Meet"):
        try:
            rows += [r for r in bse_query(to - dt.timedelta(days=days), to, sub, scrip=str(code)) if is_transcript(r)]
        except Exception:
            pass
    n = add_transcripts(lib, rows)
    save_lib(lib)
    return n


PRES_FILE = DATA / "presentations.json"


def is_presentation(row):
    text = " ".join(str(row.get(k) or "") for k in ("NEWSSUB", "HEADLINE", "SUBCATNAME")).lower()
    return "presentation" in text and str(row.get("ATTACHMENTNAME") or "").lower().endswith(".pdf")


def fetch_presentations(days=2, keep_days=45):
    """Investor presentations filed on BSE (what blogs like Alpha Ideas repost), kept for ~6 weeks."""
    old = json.loads(PRES_FILE.read_text(encoding="utf-8")) if PRES_FILE.exists() else []
    have = {p["id"] for p in old}
    to = dt.date.today()
    frm = to - dt.timedelta(days=days)
    try:
        rows = [r for r in bse_query(frm, to, "Investor Presentation") if is_presentation(r)]
    except RuntimeError as e:  # fall back to all of today's announcements, filtered
        say(f"  presentation filter not answering ({str(e)[:80]}) - scanning today's announcements instead")
        rows = [r for r in bse_query(to - dt.timedelta(days=1), to, "-1") if is_presentation(r)]
    lib = load_lib()
    new = 0
    for row in rows:
        att = row["ATTACHMENTNAME"]
        pid = f"{row.get('SCRIP_CD')}_{Path(att).stem}"[:120]
        if pid in have:
            continue
        try:
            d = dt.datetime.fromisoformat(str(row.get("NEWS_DT") or row.get("DT_TM"))[:19])
        except ValueError:
            continue
        code = str(row.get("SCRIP_CD"))
        old.append({"id": pid, "code": code, "company": (row.get("SLONGNAME") or "").strip() or code,
                    "when": d.strftime("%Y-%m-%dT%H:%M"), "title": clean_head(row),
                    "sector": lib["sectors"].get(code, ""), "pdf": BSE_PDF[0] + att})
        have.add(pid)
        new += 1
    cutoff = (to - dt.timedelta(days=keep_days)).isoformat()
    old = sorted([p for p in old if p["when"] >= cutoff], key=lambda p: p["when"], reverse=True)
    for p in old:  # fill in sectors learnt since
        if not p.get("sector"):
            p["sector"] = lib["sectors"].get(p["code"], "")
    DATA.mkdir(parents=True, exist_ok=True)
    PRES_FILE.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    say(f"  investor presentations: {new} new, {len(old)} kept")
    return old


def clean_head(row):
    t = str(row.get("HEADLINE") or row.get("NEWSSUB") or "").strip()
    t = re.sub(r"\s+", " ", t)
    return t[:220]


def get_text(call):
    """Downloads the PDF and extracts the text. Returns (text, problem)."""
    txt = TXT_DIR / f"{call['id']}.txt"
    if txt.exists():
        return txt.read_text(encoding="utf-8"), None
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    TXT_DIR.mkdir(parents=True, exist_ok=True)
    pdf = PDF_DIR / f"{call['id']}.pdf"
    if not pdf.exists():
        for base in BSE_PDF:
            try:
                r = bse().get(base + call["pdf"], timeout=90)
            except Exception:
                continue
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                pdf.write_bytes(r.content)
                call["pdf_url"] = base + call["pdf"]
                break
        else:
            return None, "couldn't download the PDF from BSE"
    try:
        text = pdf_text(pdf.read_bytes())
    except Exception as e:
        return None, f"couldn't read the PDF ({str(e)[:80]})"
    if len(text) < 3000:
        # Big companies often file a one-page letter that only links to the transcript on their website: follow it.
        linked = linked_transcript(pdf.read_bytes(), text)
        if linked:
            text = linked
        else:  # a real scan: read it with OCR (free, on the runner)
            ocr = ocr_text(pdf)
            if len(ocr) >= 3000:
                text = ocr
            elif ocr:  # a scanned covering letter: the link to the transcript is in the picture
                text = linked_transcript(b"", re.sub(r"(https?://\S+)\s*\n\s*(\S+)", r"\1\2", ocr)) or text
    if len(text) < 3000:
        return None, "PDF is a scanned image (no text) - open it on BSE"
    txt.write_text(text, encoding="utf-8")
    return text, None


def pdf_text(data):
    import io
    text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


TRANSCRIPT_WORDS = re.compile(r"moderator|ladies and gentlemen|question[- ]and[- ]answer|conference call|participants", re.I)


def linked_transcript(data, text):
    """Links in a short filing (in its text or as clickable links) that lead to the call transcript."""
    import io
    urls = re.findall(r"https?://[^\s<>\"')\]]+", text.replace("\n", " "))
    try:
        for page in PdfReader(io.BytesIO(data)).pages:
            for a in page.get("/Annots") or []:
                o = a.get_object()
                uri = (o.get("/A") or {}).get("/URI") if hasattr(o.get("/A") or {}, "get") else None
                if uri:
                    urls.append(str(uri))
    except Exception:
        pass
    seen, tried = set(), 0
    # OCR glues the next word onto a link ("...Archives.aspxWe", "...company-updatesKindly"): cut it off
    urls = [re.sub(r"(\.(?:aspx|html?|pdf|php|jsp))[A-Z]\w*$", r"\1", u) for u in urls]
    urls = [re.sub(r"(?<=[a-z0-9])[A-Z][a-z]{2,}$", "", u) for u in urls]
    for u in sorted(dict.fromkeys(u.rstrip(".,;") for u in urls),
                    key=lambda u: (not re.search(r"transcript|concall|earnings.?call|conference", u, re.I), not u.lower().endswith(".pdf"))):
        if u in seen or re.search(r"bseindia|nseindia|youtube|zoom\.|webex|teams\.|mailto|linkedin|twitter", u, re.I):
            continue
        seen.add(u)
        tried += 1
        if tried > 4:
            break
        try:
            r = requests.get(u, timeout=45, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=True)
        except Exception as e:
            if os.getenv("DIAG"):
                say(f"      link {u[:90]}: {str(e)[:80]}")
            continue
        if os.getenv("DIAG"):
            say(f"      link {u[:90]}: {r.status_code} {r.headers.get('content-type', '')[:30]} {len(r.content)} bytes")
        if r.status_code != 200:
            continue
        body = ""
        if r.content[:4] == b"%PDF":
            try:
                body = pdf_text(r.content)
            except Exception:
                body = ""
        elif "html" in r.headers.get("content-type", ""):
            # a page listing documents: the transcript PDF linked from it, this quarter's first
            cands = []
            for m in re.finditer(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', r.text, re.I | re.S):
                href, label = m.group(1), re.sub(r"<[^>]+>|\s+", " ", m.group(2))
                both = href + " " + label
                if not re.search(r"\.pdf|download|getfile|document", href, re.I):
                    continue
                score = 2 * bool(re.search(r"transcript|concall|earnings.?call|conference.?call", both, re.I)) + \
                    bool(re.search(r"Q2|FY.?27|2026|Sep|Oct|Nov|H1", both, re.I))
                if score >= 2:
                    cands.append((-score, requests.compat.urljoin(r.url, href)))
            for _, link in sorted(cands)[:3]:
                try:
                    r2 = requests.get(link, timeout=45, headers={"User-Agent": "Mozilla/5.0"})
                    if r2.content[:4] == b"%PDF":
                        body = pdf_text(r2.content)
                        if len(body) >= 3000 and TRANSCRIPT_WORDS.search(body[:20000]):
                            break
                except Exception:
                    continue
        if len(body) >= 3000 and TRANSCRIPT_WORDS.search(body[:20000]):
            say(f"    (the filing only linked to the transcript - read it from {u[:70]})")
            return body
    return ""


def ocr_text(pdf, max_pages=40):
    """Text from a scanned PDF with Tesseract OCR (installed on the GitHub runner); '' if unavailable."""
    import shutil
    import subprocess
    import tempfile
    if not shutil.which("tesseract") or not shutil.which("pdftoppm"):
        return ""
    out = []
    with tempfile.TemporaryDirectory() as d:
        try:
            subprocess.run(["pdftoppm", "-r", "200", "-gray", "-l", str(max_pages), "-png", str(pdf), f"{d}/p"],
                           check=True, timeout=300, capture_output=True)
            for img in sorted(Path(d).glob("p*.png")):
                r = subprocess.run(["tesseract", str(img), "-", "--psm", "6"], capture_output=True, text=True, timeout=120)
                out.append(r.stdout)
        except Exception as e:
            say(f"    (OCR failed: {str(e)[:80]})")
            return ""
    text = re.sub(r"[ \t]+", " ", "\n".join(out))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if text:
        say(f"    (scanned PDF - read with OCR, {len(text):,} characters)")
    return text


# ============================================================================ sectors

def classify(lib, pool):
    """Asks the AI once for every company that has no sector yet (saved, so it's one-off)."""
    comp = {c["code"]: c["company"] for c in lib["calls"].values()}
    todo = [(code, name) for code, name in comp.items() if code not in lib["sectors"]]
    if not todo:
        return
    say(f"\nSorting {len(todo)} companies into sectors (one-off, takes a minute) ...")
    for i in range(0, len(todo), 100):
        batch = todo[i:i + 100]
        got = {}
        for attempt in range(2):
            text, _ = pool.ask(CLASSIFY_PROMPT.format(sectors="\n".join(SECTORS),
                                                      rows="\n".join(f"{c}|{n}" for c, n in batch)),
                               label=f"sectors {i + 1}-{i + len(batch)}")
            got = parse_sectors(text, {c for c, _ in batch})
            if len(got) >= 0.6 * len(batch):
                break
            say(f"    couldn't read the AI's answer for this batch ({len(got)}/{len(batch)}) - asking again")
        if len(got) < 0.6 * len(batch):
            say("    still unreadable - these companies will be sorted on the next run")
            continue  # left unsorted, so they're retried - never filed under a default sector
        for code, _ in batch:
            lib["sectors"][code] = got.get(code, "Services & Others")
        save_lib(lib)


def parse_sectors(text, codes):
    """Reads '<code>|<sector>' lines, tolerating markdown, tables, colons and near-miss sector names."""
    lookup = {s.lower(): s for s in SECTORS}
    got = {}
    for line in text.splitlines():
        line = line.replace("`", "").replace("*", "").strip(" -|")
        m = re.match(r"^(\d{5,6})\s*(?:\|[^|]*?\|)?\s*[|:–-]\s*(.+?)\s*\|?\s*$", line)
        if not m or m.group(1) not in codes:
            continue
        name = m.group(2).strip(" .|").lower()
        sec = lookup.get(name) or next((v for k, v in lookup.items() if k in name or name in k), None)
        if sec:
            got[m.group(1)] = sec
    return got


def sector_of(lib, call):
    return lib["sectors"].get(call["code"], "Unsorted")


# ============================================================================ number check

NUM_RE = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(\d+))?(?![\w])")


def _num_key(intpart, dec):
    k = intpart.replace(",", "").lstrip("0") or "0"
    d = (dec or "").rstrip("0")
    return f"{k}.{d}" if d else k


def transcript_numbers(text):
    """Every number in a transcript, however it's written: 'Rs.9,197', 'INR9,197', '9, 197' (PDF spacing)."""
    text = re.sub(r"(?<=\d),\s+(?=\d{2,3}\b)", ",", text)
    text = re.sub(r"(?<=\d)\.\s+(?=\d)", ".", text)
    out = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        whole, _, dec = m.group(0).rstrip(",").partition(".")
        out.add(_num_key(whole, dec))
    return out


def unverified_numbers(summary, transcript):
    """Numbers in the summary that don't appear anywhere in the transcript.
    These are either calculated by the AI (e.g. a growth % it worked out) or misread - worth a check."""
    have = transcript_numbers(transcript)
    body = re.sub(r"\*\*Quarter:\*\*.*", "", summary)  # quarter labels aren't figures
    out = []
    for m in NUM_RE.finditer(body):
        raw = m.group(0)
        key = _num_key(m.group(1), m.group(2))
        whole = int(m.group(1).replace(",", ""))
        if not m.group(2) and (whole < 10 or 1990 <= whole <= 2040):
            continue  # small counts and years: too ambiguous to check
        if key not in have and raw not in out:
            out.append(raw)
    return out


# ============================================================================ summarising

COMPARE_INSTRUCTIONS = """
The summary of this company's PREVIOUS quarter call ({pq}) is given below the transcript.
Add this section right after the Tone line:
### What changed vs last quarter
- Guidance: raised / cut / maintained (with the old and new numbers)
- Tone and demand view: how it shifted
- New topics or risks that weren't there last quarter, and old ones that disappeared
- Last quarter's promises (targets, launches, capex, timelines) and whether they were delivered
"""

NOTES_PROMPT = """This is part {i} of {n} of the earnings call transcript of {company}.
Write dense factual notes from THIS PART ONLY, as bullets: every number with its units and what it refers to,
guidance and outlook statements, demand and industry comments, costs and margins, capex, debt and working
capital, risks, and the most revealing analyst questions with management's answers. No outside knowledge.

TEXT:
"""


def strip_boilerplate(text):
    """Removes disclaimers, operator lines and page furniture: fewer tokens, less noise."""
    drop = re.compile(r"^(page \d+( of \d+)?|\d+ ?/ ?\d+|\d+)$|press \* (and|then) 1|press star|"
                      r"please press|this conference call may contain forward[- ]looking|"
                      r"all participant lines are in the listen[- ]only|"
                      r"^(moderator|operator): (thank you|ladies and gentlemen)", re.I)
    rows = [ln.strip() for ln in text.splitlines()]
    count = {}
    for t in rows:
        count[t] = count.get(t, 0) + 1
    # short lines repeated on many pages are headers/footers
    return "\n".join(t for t in rows if t and not drop.search(t) and not (len(t) < 80 and count[t] > 3))


def est_tokens(s):
    return len(s) // 4


def build_summary(ai, call, text, prev, watch_items=None):
    """One call if the provider can take the whole transcript; otherwise notes per part, then a summary."""
    head = SUMMARY_PROMPT.format(company=call["company"], date=call["date"])
    tail = ""
    if prev:
        head += COMPARE_INSTRUCTIONS.format(pq=prev["quarter"])
        tail = f"\n\nPREVIOUS QUARTER SUMMARY ({prev['quarter']}):\n{prev['text']}"
    try:  # our permanent record of the company: lets the summary spot patterns across quarters
        import timeline
        rec = timeline.context(code=call.get("code"), name=call["company"], before=call["date"], limit=12)
    except Exception:
        rec = ""
    if rec:
        head += ("\nBelow the transcript is OUR RECORD of earlier events for this company (orders, pivots, results, "
                 "past calls). Where the call continues or breaks a pattern in that record (e.g. a third capacity "
                 "addition, a legal case still pending, guidance missed again), say so in one line under Highlights "
                 "or Risks. Do not repeat the record otherwise.\n")
        tail += f"\n\nOUR RECORD (oldest first):\n{rec}"
    if watch_items:  # follow-through: did earlier events show up in this call?
        import watch
        h2, t2 = watch.prompt_parts(watch_items)
        head += h2
        tail += t2
    text = text[:ai.max_chars]
    budget = ai.max_input_tokens
    if not budget or est_tokens(head + text + tail) <= budget:
        return ai.ask(head + "TRANSCRIPT:\n" + text + tail, label="summary")
    size = max(6000, (budget - 1500) * 4)
    parts = [text[i:i + size] for i in range(0, len(text), size)]
    say(f"    {ai.model} takes ~{budget} tokens at a time - reading the transcript in {len(parts)} parts")
    notes = []
    for i, part in enumerate(parts, 1):
        notes.append(ai.ask(NOTES_PROMPT.format(i=i, n=len(parts), company=call["company"]) + part,
                            label=f"part {i}/{len(parts)}"))
    joined = "\n\n".join(notes)
    if est_tokens(head + joined + tail) > budget:
        tail = tail[:max(0, (budget - est_tokens(head + joined)) * 4 - 200)]
    return ai.ask(head + "TRANSCRIPT NOTES (taken from the full transcript, in order):\n" + joined + tail,
                  label="summary")


def prev_quarter(q):
    y, n = quarter_key(q)
    return f"Q4 FY{y - 1:02d}" if n == 1 else f"Q{n - 1} FY{y:02d}"


def filing_quarter(call):
    return quarter_from_date(dt.date.fromisoformat(call["date"]))


def find_prev(lib, call):
    """The same company's call from the previous quarter, if it's in the library."""
    pq = prev_quarter(filing_quarter(call))
    cands = [c for c in lib["calls"].values()
             if c["code"] == call["code"] and filing_quarter(c) == pq]
    return max(cands, key=lambda c: c["date"]) if cands else None


METRIC_KEYS = ["revenue_cr", "revenue_growth_yoy_pct", "ebitda_margin_pct", "ebitda_margin_change_bps_yoy",
               "pat_cr", "pat_growth_yoy_pct", "capacity_utilisation_pct", "net_debt_cr", "capex_guidance_cr",
               "loan_book_or_aum_growth_yoy_pct", "nim_pct", "gross_npa_pct", "credit_cost_pct"]
GUIDANCE = ("raised", "cut", "maintained", "initiated", "none")


def parse_metrics(text):
    """Reads the ```metrics block. Returns (metrics dict, text without the block)."""
    m = re.search(r"```\s*metrics\s*\n(.*?)```", text, re.S | re.I)
    if not m:
        return None, text
    out = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        k, v = k.strip().lower(), v.strip().lower()
        if k == "guidance":
            out[k] = next((g for g in GUIDANCE if g in v), "none")
        elif k in METRIC_KEYS:
            num = re.search(r"-?\d[\d,]*(?:\.\d+)?", v.replace("(", "-"))
            out[k] = float(num.group(0).replace(",", "")) if num and "na" != v else None
    clean = (text[:m.start()] + text[m.end():]).rstrip()
    clean = re.sub(r"\n+(Finally|Metrics)[^\n]*$", "", clean).rstrip()
    return out, clean


def metrics_unchecked(metrics, source):
    """Metric values that don't appear in the transcript (usually calculated by the AI)."""
    have = transcript_numbers(source)
    bad = []
    for k, v in (metrics or {}).items():
        if isinstance(v, float):
            whole, _, dec = ("%f" % abs(v)).rstrip("0").rstrip(".").partition(".")
            if _num_key(whole, dec) not in have:
                bad.append(k)
    return bad


def summarise_one(call, lib, pool, prev=None):
    """Summarise one call and save it. Returns True if saved."""
    text, problem = get_text(call)
    if problem:
        say(f"    skipped: {problem}")
        if call.get("skip"):
            call["retried"] = True  # tried again with link-following and OCR: don't keep retrying
        call["skip"] = problem
        save_lib(lib)
        return False
    text = strip_boilerplate(text)
    prev_info = None
    if prev and prev.get("summary") and (here(prev["summary"])).exists():
        prev_text = re.sub(r"^# .*\n(\*Filed.*\*\n)?", "", (here(prev["summary"])).read_text(encoding="utf-8"))
        prev_text = prev_text.split("\n---\n")[0]  # without the number-check note
        prev_info = {"quarter": prev["quarter"], "text": prev_text}
    try:
        import watch
        items = watch.company_items(call, lib)
    except Exception as e:
        say(f"    (follow-through items skipped: {str(e)[:80]})")
        items = []
    out, ai = pool.run(lambda a: build_summary(a, call, text, prev_info, items))
    metrics, out = parse_metrics(out)
    verdicts = {}
    if items:
        verdicts, out = watch.parse(out, items)
    q = re.search(r"\*\*Quarter:\*\*\s*Q\s*([1-4])\s*[-' ]*FY\s*'?(\d{2,4})", out, re.I)
    call["quarter"] = f"Q{q.group(1)} FY{int(q.group(2)) % 100:02d}" if q else filing_quarter(call)
    import checks
    call["quarter"] = checks.sane_quarter(call, call["quarter"])
    tone = re.search(r"\*\*Tone:\*\*\s*\**\s*([A-Za-z]+)", out)
    call["tone"] = tone.group(1).capitalize() if tone else ""
    source = text
    if prev_info:  # the comparison section quotes last quarter's figures
        old = TXT_DIR / f"{prev['id']}.txt"
        if old.exists():  # check against the real transcript only - never against AI-written text
            source += "\n" + old.read_text(encoding="utf-8")
    import checks  # "INR 2,238 million" written as "Rs 2,238 crore": fixed here, against the transcript's own unit
    out, ufix = checks.unit_fix(out, text)
    bad = unverified_numbers(out, source)
    if ufix:
        fixed_nums = {checks._digits(checks.CR_RE.search(n).group(2)) for _, n in ufix}
        bad = [x for x in bad if checks._digits(x) not in fixed_nums]
        say("    units fixed: " + "; ".join(f"{o} -> {n}" for o, n in ufix))
        call["unit_checked"] = True
    call["unverified"] = bad
    if metrics:
        checks.fix_metrics(metrics, ufix)
        call["metrics"] = metrics
        call["metrics_unchecked"] = metrics_unchecked(metrics, source)
    call["compared"] = bool(prev_info)
    note = ""
    if items:  # added after the figure check: the events quote news figures, not the transcript's
        out = out.rstrip() + "\n" + watch.section(items, verdicts)
        watch.record(call, items, verdicts)
        tally = {}
        for v, _ in verdicts.values():
            if v != "silent":
                tally[v] = tally.get(v, 0) + 1
        call["ft"] = tally
    else:
        call.pop("ft", None)
        if verdicts:
            said = sum(1 for v, _ in verdicts.values() if v != "silent")
            say(f"    follow-through: {len(items)} earlier event(s) checked, {said} addressed on the call")
    if bad:
        note = ("\n---\n**Check these figures** - not found word-for-word in the transcript "
                f"(may be calculated by the AI, or misread): {', '.join(bad)}\n")
    folder = OUT_DIR / safe_name(sector_of(lib, call))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{safe_name(call['company'])} - {call['quarter']}.md"
    path.write_text(f"# {call['company']} - {call['quarter']} concall\n"
                    f"*Filed on BSE {call['date']} · {sector_of(lib, call)}*\n\n{out}\n{note}", encoding="utf-8")
    call["summary"] = path.relative_to(BASE).as_posix()
    call["model"] = ai.model
    save_lib(lib)
    checks = f"  ({len(bad)} figure(s) to check)" if bad else "  (all figures found in transcript)"
    say(f"    saved: {path.relative_to(BASE)}{checks}")
    return True


def summarise(calls, lib, pool, compare=True, limit=None, stats=None):
    """Summarise the latest call of each company; with compare=True, also last quarter's call
    (if needed) so each summary says what changed."""
    calls = latest_per_company(calls)
    target = max((filing_quarter(c) for c in calls), key=quarter_key)
    calls = [c for c in calls if filing_quarter(c) == target]
    plan = []
    for c in calls:
        prev = find_prev(lib, c) if compare else None
        if c.get("summary") and (c.get("compared") or not prev or not compare):
            continue
        plan.append((c, prev))
    if limit is not None:
        plan = plan[:max(0, limit)]
    need_prev = [p for _, p in plan if p and not p.get("summary") and not p.get("skip")]
    redo = [c for c, _ in plan if c.get("summary")]
    say(f"\n{len(calls)} concalls for {target}: {len(plan)} to do now"
        + (f" (incl. {len(redo)} re-done to add the last-quarter comparison)" if redo else "") + ".")
    if need_prev:
        say(f"Plus {len(need_prev)} previous-quarter calls to summarise first, for the comparison.")
    if not plan:
        return True
    say("Each takes about 20-90 seconds. Stop any time with Ctrl+C - finished ones are kept.\n")
    fails = 0
    for i, (call, prev) in enumerate(plan, 1):
        say(f"[{i}/{len(plan)}] {call['company']}  (filed {call['date']})")
        try:
            if prev and not prev.get("summary") and not prev.get("skip"):
                say(f"    first, last quarter's call (filed {prev['date']}) ...")
                summarise_one(prev, lib, pool)
                time.sleep(pool.pause)
            summarise_one(call, lib, pool, prev)
            fails = 0
            if stats is not None:
                stats["done"] = stats.get("done", 0) + 1
        except QuotaOver as e:
            say(f"\n{e}")
            return False
        except AIError as e:
            say(f"    failed: {e}")
            fails += 1
            if fails >= 3:
                say("\nStopping: the AI failed 3 times in a row. Everything finished so far is saved -\n"
                    "run Summarise again later and it continues with the companies not done yet.")
                return False
        if i < len(plan):
            time.sleep(pool.pause)
    return True


def overview(sector, lib, pool, industry=None):
    """Sector overview, or (with `industry`) an overview of one industry inside the sector. True if written."""
    inds = lib.get("industries") or {}
    calls = [c for c in lib["calls"].values() if sector_of(lib, c) == sector and c.get("summary")
             and (not industry or inds.get(c["code"]) == industry)]
    if len(calls) < (3 if industry else 2):
        return False
    q = max((c["quarter"] for c in calls), key=quarter_key)
    calls = latest_per_company([c for c in calls if c["quarter"] == q])
    if len(calls) < (3 if industry else 2):
        return False
    key = f"{sector}|{industry}|{q}" if industry else f"{sector}|{q}"
    label = f"{sector} - {industry}" if industry else sector
    names = sorted(c["company"] for c in calls)
    # a summary rewritten by a full model (draft -> final) also counts as a change
    stamp = [[c.get("compared", False), "lite" in (c.get("model") or "lite")] for c in sorted(calls, key=lambda c: c["company"])]
    old = lib["overviews"].get(key, {})
    import direction
    if old.get("companies") == names and old.get("compared") == stamp and "lite" not in (old.get("model") or "lite") \
            and old.get("dir_v", 0) >= direction.DIR_V:
        return False  # already up to date (including "where the industry is heading")
    # results season: a sector changes on every run. A full-model overview is redone only every few days, or
    # when the sector has grown a lot - the full model's small daily allowance goes to the summaries first
    if old and "lite" not in (old.get("model") or "lite"):
        today = dt.date.today().isoformat()
        if not old.get("at"):
            old["at"] = today  # written before dates were kept: count from now
            save_lib(lib)
        n_old = len(old.get("companies") or [])
        grown = len(names) >= max(n_old + 6, n_old * 1.25)
        if not grown and not BUILD and (dt.date.fromisoformat(today) - dt.date.fromisoformat(old["at"])).days < 4:
            return None  # due, but later
    say(f"\nWriting the {label} overview for {q} from {len(calls)} companies ...")
    texts = [(c["company"], (here(c["summary"])).read_text(encoding="utf-8").split("\n---\n")[0]) for c in calls]
    try:  # what we were watching: last overview's watch list + government decisions for the sector
        import watch
        extra = watch.overview_parts(sector, q, lib, industry)
    except Exception as e:
        say(f"    (watch list skipped: {str(e)[:80]})")
        extra = ""
    try:  # where the industry is heading: turning points + government decisions, sourced
        extra += direction.prompt_add(lib, sector, industry, calls)
    except Exception as e:
        say(f"    (industry direction skipped: {str(e)[:80]})")

    def job(ai):
        per = None
        if ai.max_input_tokens:  # small-limit provider: give each company an equal share
            per = max(800, (ai.max_input_tokens - 1500) * 4 // len(texts))
        body = "\n\n".join(f"=== {n} ===\n" + (t[:per] if per else t) for n, t in texts)
        return ai.ask(OVERVIEW_PROMPT.format(sector=label, quarter=q, n=len(calls), body=body) + extra, label="overview")

    try:
        out, ai_used = pool.run(job)
    except QuotaOver:
        raise  # no model left today: the caller stops asking
    except AIError as e:
        say(f"    overview failed: {e}")
        return False
    shifts, out = direction.parse(out)
    folder = OUT_DIR / safe_name(sector)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"_INDUSTRY OVERVIEW - {safe_name(industry)} - {q}.md" if industry else f"_SECTOR OVERVIEW - {q}.md")
    path.write_text(out + f"\n\n*Based on: {', '.join(names)}*\n", encoding="utf-8")
    lib["overviews"][key] = {"sector": sector, "industry": industry or "", "quarter": q, "companies": names,
                             "compared": stamp, "file": path.relative_to(BASE).as_posix(), "model": ai_used.model,
                             "at": dt.date.today().isoformat(), "shifts": shifts, "dir_v": direction.DIR_V}
    save_lib(lib)
    say(f"    saved: {path.relative_to(BASE)}")
    return True


# ============================================================================ page

PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Concall Summaries</title>
<style>
body{margin:0;background:#f6f5f1;color:#1d1f24;font:15px/1.55 -apple-system,"Segoe UI",Roboto,sans-serif}
header{background:#13201f;color:#fff;padding:16px 24px}header h1{margin:0;font-size:19px}
.bar{position:sticky;top:0;background:#f6f5f1;border-bottom:1px solid #e4e2dc;padding:10px 24px;display:flex;gap:8px;flex-wrap:wrap}
select,input{font:inherit;padding:7px 10px;border:1px solid #d9d6cf;border-radius:8px;background:#fff}input{flex:1;min-width:200px}
main{max-width:960px;margin:0 auto;padding:16px 24px 60px}
details{background:#fff;border:1px solid #e4e2dc;border-radius:10px;margin:0 0 10px}
summary{padding:12px 16px;cursor:pointer;display:flex;gap:10px;align-items:center;list-style:none}
summary::-webkit-details-marker{display:none}.n{font-weight:600}.m{color:#6b6f78;font-size:13px}
.t{font-size:12px;font-weight:600;padding:2px 9px;border-radius:99px;background:#eee}
.Positive{background:#e3f3e9;color:#1e7b46}.Mixed{background:#fbf3d6;color:#8a6a00}
.Cautious{background:#fdebd8;color:#b35a00}.Negative{background:#fbe1de;color:#b42318}
.ov{border-color:#0f5e57}.ov summary .n{color:#0f5e57}
.b{padding:0 20px 16px;border-top:1px solid #eee}.b h1{font-size:19px}.b h2,.b h3{color:#0f5e57;font-size:15px;margin:16px 0 6px}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #e4e2dc;padding:5px 8px;text-align:left;vertical-align:top}
a{color:#0f5e57}.empty{text-align:center;color:#6b6f78;padding:40px}
mark{background:#ffe8a3;border-bottom:2px solid #d99a00;cursor:help}.warn{background:#fff6dc;border-left:3px solid #d99a00;padding:8px 12px;font-size:13px}
.c{font-size:12px;padding:2px 8px;border-radius:99px;background:#fff6dc;color:#8a5a00}.q{font-size:12px;padding:2px 8px;border-radius:99px;background:#e6efee;color:#0f5e57}
</style></head><body><header><h1>Concall Summaries</h1></header>
<div class="bar"><select id="s"><option value="">All sectors</option></select>
<select id="q"><option value="">All quarters</option></select>
<input id="f" placeholder="Search company or any word (e.g. cotton, capex, tariff)"></div>
<main id="list"></main>
<script>
const D=__DATA__,$=id=>document.getElementById(id);
[...new Set(D.map(x=>x.sector))].sort().forEach(s=>$("s").add(new Option(s,s)));
[...new Set(D.map(x=>x.quarter))].sort().reverse().forEach(q=>$("q").add(new Option(q,q)));
function draw(){const s=$("s").value,q=$("q").value,f=$("f").value.toLowerCase();
 const rows=D.filter(x=>(!s||x.sector===s)&&(!q||x.quarter===q)&&(!f||x.text.includes(f)));
 $("list").innerHTML=rows.map(x=>`<details class="${x.ov?"ov":""}"${x.ov&&s?" open":""}><summary>
  <div><div class="n">${x.title}</div><div class="m">${x.meta}</div></div><span style="margin-left:auto;display:flex;gap:6px;align-items:center">${x.cmp?'<span class="q" title="Includes what changed vs last quarter">vs last qtr</span>':""}${x.chk?`<span class="c" title="Figures not found word-for-word in the transcript">⚠ ${x.chk} to check</span>`:""}${x.tone?`<span class="t ${x.tone}">${x.tone}</span>`:""}</span></summary>
  <div class="b">${x.html}</div></details>`).join("")||'<div class="empty">Nothing matches.</div>'}
["s","q"].forEach(i=>$(i).onchange=draw);$("f").oninput=draw;draw();
</script></body></html>"""


def build_page(open_it=True):
    lib = load_lib()
    items = []
    for o in lib["overviews"].values():
        f = here(o["file"])
        if f.exists():
            t = f.read_text(encoding="utf-8")
            items.append({"ov": 1, "sector": o["sector"], "quarter": o["quarter"], "tone": "",
                          "title": f"{o['sector']} - sector overview", "date": "9999",
                          "meta": f"{o['quarter']} · {len(o['companies'])} companies",
                          "html": mdlib.markdown(t, extensions=["tables"]), "text": t.lower()})
    for c in latest_per_company([c for c in lib["calls"].values() if c.get("summary")]):
        f = here(c["summary"])
        if not f.exists():
            continue
        t = f.read_text(encoding="utf-8")
        t = re.sub(r"^# .*\n(\*Filed.*\*\n)?", "", t)
        t = re.sub(r"\*\*Quarter:\*\*.*\n", "", t)
        t = t.split("\n---\n")[0]  # the figure-check note is shown as a badge instead
        link = c.get("pdf_url", BSE_PDF[0] + c["pdf"])
        bad = c.get("unverified")
        if bad is None:  # summaries made before the check existed
            src = TXT_DIR / f"{c['id']}.txt"
            bad = unverified_numbers(t, src.read_text(encoding="utf-8")) if src.exists() else []
        html = mdlib.markdown(t, extensions=["tables"])
        if bad:
            pat = re.compile(r"(?<![\w.,])(" + "|".join(re.escape(b) for b in bad) + r")(?![\w])")
            html = re.sub(r">([^<]+)<", lambda m: ">" + pat.sub(
                r'<mark title="Not found word-for-word in the transcript - check it">\1</mark>', m.group(1)) + "<",
                html)
            html = (f'<p class="warn">⚠ {len(bad)} figure(s) highlighted below were not found word-for-word in '
                    f'the transcript. They may be calculated by the AI, or misread - check them in the PDF.</p>' + html)
        html += f'<p><a href="{link}" target="_blank">Original transcript (PDF)</a></p>'
        items.append({"ov": 0, "sector": sector_of(lib, c), "quarter": c["quarter"], "tone": c.get("tone", ""),
                      "chk": len(bad), "cmp": bool(c.get("compared")),
                      "title": c["company"], "date": c["date"],
                      "meta": f"{c['quarter']} · {sector_of(lib, c)} · filed {c['date']}",
                      "html": html, "text": (c["company"] + " " + t).lower()})
    items.sort(key=lambda x: (-x["ov"], x["date"]), reverse=False)
    items.sort(key=lambda x: x["ov"], reverse=True)
    data = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")
    PAGE_FILE.write_text(PAGE.replace("__DATA__", data), encoding="utf-8")
    say(f"\nSummaries page: {PAGE_FILE}  ({sum(1 for i in items if not i['ov'])} concalls)")
    if open_it:
        if IS_TABLET:
            open_on_tablet()
        else:
            webbrowser.open(PAGE_FILE.as_uri())


_server = None


def open_on_tablet(page="summaries.html"):
    """Android can't open the page straight from Termux's folder, so serve it locally to Chrome."""
    global _server
    import functools
    import http.server
    port = 8765
    if _server is None:
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

        handler = functools.partial(Quiet, directory=str(BASE))
        try:
            _server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
            threading.Thread(target=_server.serve_forever, daemon=True).start()
        except OSError:
            pass  # already running from an earlier session
    url = f"http://127.0.0.1:{port}/{page}"
    say(f"Opening {url} in your browser (works while this menu is open).")
    try:
        subprocess.run(["termux-open-url", url], timeout=10)
    except Exception:
        say(f"Open this address in Chrome: {url}")


# ============================================================================ menu

def latest_call_each(calls):
    best = {}
    for c in calls:
        k = norm(c["company"])
        if k not in best or c["date"] > best[k]["date"]:
            best[k] = c
    return sorted(best.values(), key=lambda c: c["company"])


def choose_and_summarise():
    lib = load_lib()
    if not lib["calls"]:
        say("\nNo transcripts yet - choose 2 first.")
        return
    try:
        pool = Pool()
    except AIError as e:
        say(f"\n{e}")
        return
    say("\nChecking the AI connection first ...")
    try:
        _, ai = pool.ask("Reply with exactly: OK", label="check", max_wait=45)
    except AIError as e:
        say(f"  PROBLEM: {e}\n  Fix this first (option 1 tests it).")
        return
    say(f"  AI connection OK ({ai.model})." + ("" if pool.backup else "  Tip: add a backup AI (README) so runs don't stop when Gemini is busy."))
    say("\nSummarise:\n  1. A whole sector\n  2. Specific companies (search by name)")
    how = ask("Choose", "1")
    compare = ask("Compare each call with the company's previous quarter? "
                  "(first time costs ~1 extra AI call per company) y/n", "y").lower().startswith("y")
    if how == "2":
        q = norm(ask("Part of the company name (e.g. trident)"))
        calls = [c for c in lib["calls"].values() if q and q in norm(c["company"])]
        names = sorted({c["company"] for c in calls})
        if not names:
            say("No company with that name has a transcript in the library.")
            return
        say("Found: " + ", ".join(names))
        if ask("Summarise these? (y/n)", "y").lower() != "y":
            return
        for name in names:
            if not summarise([c for c in calls if c["company"] == name], lib, pool, compare):
                break
    else:
        try:
            classify(lib, pool)
        except AIError as e:
            say(f"  Couldn't sort companies into sectors: {e}")
            return
        groups = {}
        for c in latest_call_each(list(lib["calls"].values())):
            groups.setdefault(sector_of(lib, c), []).append(c)
        names = sorted(groups)
        say("")
        for i, s in enumerate(names, 1):
            done = sum(1 for c in groups[s] if c.get("summary"))
            say(f"  {i:>2}. {s}  ({len(groups[s])} companies, {done} summarised)")
        v = ask("Sector number")
        if not v.isdigit() or not 0 < int(v) <= len(names):
            return
        sector = names[int(v) - 1]
        say("Companies: " + ", ".join(c["company"] for c in groups[sector]))
        calls = [c for c in lib["calls"].values() if sector_of(lib, c) == sector]
        if summarise(calls, lib, pool, compare):
            overview(sector, lib, pool)
    import site_builder
    site_builder.build()
    site_builder.open_site("#concalls")


def menu():
    while True:
        lib = load_lib()
        n = len(lib["calls"])
        s = sum(1 for c in lib["calls"].values() if c.get("summary"))
        say(f"\n=== Concall Summaries ===   library: {n} transcripts, {s} summarised\n"
            " 1. Test the AI connection (10 seconds)\n"
            " 2. Download the latest transcript list from BSE\n"
            " 3. Summarise (a sector or companies)\n"
            " 4. Open the website (news brief + concalls)\n"
            " 5. Build today's news brief (takes 10-20 min)\n"
            " 0. Exit")
        c = ask("Choose", "1" if n == 0 else "3")
        try:
            if c == "1":
                test_ai()
            elif c == "2":
                v = ask("Look back how many days (150 includes last quarter, for comparisons)", "150")
                download_list(int(v) if v.isdigit() else 150)
            elif c == "3":
                choose_and_summarise()
            elif c == "4":
                import site_builder
                site_builder.build()
                site_builder.open_site()
            elif c == "5":
                import news
                news.run()
            elif c == "0":
                return
        except KeyboardInterrupt:
            say("\nStopped. Everything finished so far is saved.")
        except Exception as e:
            say(f"\nError: {e}")


def disable_quickedit():  # a click in the window would otherwise pause the program
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x40) | 0x80)
    except Exception:
        pass


def wake_lock(on):  # stops Android pausing Termux during a long run with the screen off
    if IS_TABLET:
        try:
            subprocess.run(["termux-wake-lock" if on else "termux-wake-unlock"], timeout=10)
        except Exception:
            pass


if __name__ == "__main__":
    disable_quickedit()
    wake_lock(True)
    import atexit
    atexit.register(wake_lock, False)
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        test_ai()
    else:
        menu()
