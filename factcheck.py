"""Figure check for AI-written news text - no AI.

Every point in the brief cites its stories by id ([12] -> <a class="r" data-id="12">). Each figure in a point must
appear in the title or summary of the stories it cites (allowing rounding: "over Rs 16,600 crore" for 16,659; "6%"
for "6.00%"). A figure that is in none of them is marked on the page - dotted underline, "not found in the cited
news" - because it most likely came from the AI's memory, not the news. Points whose stories can't be looked up
(older than the stories kept) are left alone: unchecked, not accused.
"""
import re

NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
DATEISH = re.compile(rf"(?i)^\s*{MONTH}\b|^(?:st|nd|rd|th)\b")
DATE_BEFORE = re.compile(rf"(?i)\b{MONTH}\.?\s*$")
TOK = re.compile(r"(<a\b[^>]*>.*?</a>|<[^>]+>|[^<]+)", re.S)


def _val(s):
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _nums(text):
    return [v for v in (_val(n) for n in NUM.findall(text.replace(" ", " "))) if v is not None]


def _ok(v, src):
    """A figure is supported if a source figure equals it, allowing ~2% rounding (and 0.5 for small numbers)."""
    for s in src:
        if s == v or (v >= 10 and abs(s - v) <= 0.02 * max(abs(s), abs(v))) or (v < 10 and abs(s - v) <= 0.05):
            return True
    return False


def _skip(text, m):
    """Dates, years and day numbers are not figures to check."""
    raw = m.group(0).replace(",", "")
    v = _val(raw)
    if v is None or (len(raw) < 2 and "." not in raw):
        return True  # single digits: counts, ranks, "5-1 vote"
    if re.fullmatch(r"(19|20)\d\d", raw):
        return True
    after, before = text[m.end():m.end() + 12], text[max(0, m.start() - 12):m.start()]
    if re.search(r"(?i)\b(fy|q[1-4]|h[12]|cy)\s*-?\s*$", before):
        return True  # FY-27, Q2, H1: periods, not figures
    if v <= 31 and (DATEISH.match(after) or DATE_BEFORE.search(before)):
        return True
    if re.match(r"(?i)\s*-?\s*(hours?|hrs?|days?|weeks?|months?|years?|yrs?|quarters?)\b", after):
        return True  # "last 24 hours", "a 5-year plan": time spans, not figures to check
    return False


def mark(html, lookup):
    """(html with unsupported figures marked, figures checked, figures not found)."""
    if not html:
        return html, 0, 0
    out, total, bad = [], 0, 0
    for blk in re.split(r"(</li>|</p>)", html):
        ids = re.findall(r'data-id="([^"]+)"', blk)
        srcs = [lookup.get(i) for i in ids]
        if not ids or any(s is None for s in srcs):
            out.append(blk)  # no citation, or a cited story we can't see: unchecked
            continue
        src = _nums(" ".join(srcs))
        pieces = []
        for tok in TOK.findall(blk):
            if tok.startswith("<"):
                pieces.append(tok)
                continue

            def rep(m, tok=tok):
                nonlocal total, bad
                if _skip(tok, m):
                    return m.group(0)
                total += 1
                if _ok(_val(m.group(0).replace(",", "")), src):
                    return m.group(0)
                bad += 1
                return f'<span class="unv" title="Not found in the news it cites - check before relying on it">{m.group(0)}</span>'
            pieces.append(NUM.sub(rep, tok))
        out.append("".join(pieces))
    return "".join(out), total, bad


def story_text(s):
    return f"{s.get('title', '')} {s.get('desc', '')}"


def tidy(html):
    """Saved HTML written by a model with its own habits: 【12】 citations become story chips, odd spaces normal."""
    if not html:
        return html
    import news
    h = html
    if "【" in h or "[^" in h or "\u202f" in h or "\u00a0" in h:
        h = news.clean_ai(h)
        h = re.sub(r"\[(\d+(?:\s*,\s*\d+)*)\]",
                   lambda m: "".join(f'<a class="r" data-id="{n}">{int(n) % 100000}</a>' for n in re.findall(r"\d+", m.group(1))), h)
    return h


def tidy_text(text):
    """A plain line (a section's one-line takeaway): ordinary spaces, no stray citation brackets."""
    import news
    t = news.clean_ai(text or "")
    return re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", t).strip()
