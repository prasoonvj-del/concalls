"""Which pending government decisions really concern a company - for TradeCharts' breakout alerts (why.json).

Before (to 30 Nov 2026) a decision was attached to every company whose sector shared a word with the decision's
sectors: a West Bengal land-ceiling repeal reached every real-estate developer (Raymond Realty builds in Thane and
Mumbai), Delhi's liquor policy reached apparel retailers ("retail"), and one motor-insurance proposal reached 100+
auto-component makers. Now a decision is linked only with a reason that can be shown:

  direct    - the decision names the company
  regional  - a state / city / foreign government's decision, and the company's own words (concall, filings,
              researched story) mention that place - and its sector or the decision's subject fits
  sector    - a national decision for its sector whose specific subject (words few companies use: "gasification",
              "e-rickshaw", "antimicrobial") also appears in the company's own words

No AI: every link can be traced to the words that made it.
"""
import math
import functools
import re

@functools.lru_cache(maxsize=None)
def _rx(pattern):
    """Compile each pattern once (patterns built in loops overflowed re's own cache and slowed the site build)."""
    return re.compile(pattern)

# Indian states / UTs and the places that stand for them; and foreign governments whose decisions reach exporters
REGIONS = {
    "West Bengal": ["west bengal", "bengal", "kolkata", "howrah", "durgapur", "haldia", "siliguri"],
    "Maharashtra": ["maharashtra", "mumbai", "pune", "thane", "nagpur", "nashik", "navi mumbai", "aurangabad", "mmr"],
    "Delhi": ["delhi", "new delhi"],
    "Karnataka": ["karnataka", "bengaluru", "bangalore", "mysuru", "mysore", "hubli", "mangaluru", "mangalore"],
    "Tamil Nadu": ["tamil nadu", "chennai", "coimbatore", "hosur", "madurai", "tiruppur", "sriperumbudur"],
    "Telangana": ["telangana", "hyderabad"],
    "Andhra Pradesh": ["andhra pradesh", "andhra", "visakhapatnam", "vizag", "amaravati", "sri city", "tirupati"],
    "Gujarat": ["gujarat", "ahmedabad", "surat", "vadodara", "dahej", "jamnagar", "rajkot", "gift city", "sanand", "mundra"],
    "Rajasthan": ["rajasthan", "jaipur", "jodhpur", "udaipur", "bhilwara", "kota", "bhiwadi", "neemrana"],
    "Uttar Pradesh": ["uttar pradesh", "lucknow", "noida", "greater noida", "kanpur", "ghaziabad", "varanasi", "agra"],
    "Haryana": ["haryana", "gurugram", "gurgaon", "faridabad", "panipat", "manesar", "sonipat"],
    "Punjab": ["punjab", "ludhiana", "mohali", "amritsar", "jalandhar"],
    "Madhya Pradesh": ["madhya pradesh", "indore", "bhopal", "pithampur", "gwalior", "jabalpur"],
    "Kerala": ["kerala", "kochi", "cochin", "thiruvananthapuram", "trivandrum", "kozhikode"],
    "Odisha": ["odisha", "orissa", "bhubaneswar", "jajpur", "kalinganagar", "angul", "paradip"],
    "Jharkhand": ["jharkhand", "ranchi", "jamshedpur", "bokaro", "dhanbad"],
    "Chhattisgarh": ["chhattisgarh", "raipur", "bhilai", "korba"],
    "Bihar": ["bihar", "patna"],
    "Assam": ["assam", "guwahati"],
    "Goa": ["goa"],
    "Uttarakhand": ["uttarakhand", "dehradun", "haridwar", "pantnagar", "rudrapur"],
    "Himachal Pradesh": ["himachal", "baddi"],
    "Jammu & Kashmir": ["jammu", "kashmir", "srinagar"],
    "United States": ["united states", "u.s.", "usa", "us market", "us customers", "us exports", "america", "american"],
    "European Union": ["european union", "europe", "european", "eu market", "eu customers"],
    "China": ["china", "chinese"],
    "United Kingdom": ["united kingdom", "uk market", "britain", "british"],
}
# how a decision's maker names a region ("West Bengal govt", "US Govt", "Delhi government")
_BODY = {r: [a for a in al[:2] if len(a) > 3] + ([r.lower()] if r.lower() not in al else []) for r, al in REGIONS.items()}
_BODY["United States"] = ["united states", "us govt", "us government", "us administration", "trump", "washington", "usa"]
_BODY["European Union"] = ["european union", "eu ", "european commission", "brussels"]
_BODY["China"] = ["china", "beijing", "chinese govt"]
_BODY["United Kingdom"] = ["uk govt", "united kingdom", "britain", "uk government"]

STOP = set("""govt government ministry minister centre central union state council board department proposes proposed
propose plans plan planned planning move moves considering consider likely could would will soon expected expect
expects soon draft new rules rule norms policy policies scheme schemes sector sectors industry industries company
companies firms players india indian crore lakh billion million percent rate rates cut cuts hike hikes raise raises
increase increases reduce reduction boost boosts allow allows allowed approval approve approves approved review
reviews revise revised revising change changes changed amend amendment amendments bill act law laws order orders
notification notify notified framework guidelines guideline measure measures step steps announce announced announces
said says report reports year years month months time week weeks first also more less major big key national
nationwide country countries across under with from into over that this these those their there which where what
when while after before about around against among between through towards finance financial tariff tariffs duty
duties import imports export exports goods products items prices price cost costs market markets demand supply sales
growth investment investments capital fund funds tax taxes confirms confirm confirmed directs direct directed seeks
seek sought says urges urged asks asked sets set setting push pushes pushed help helps provide provides relief need
needs needed include includes including issue issues issued exploring explore explores test tests testing
launch launches launched start starts started ready expected unlock unlocks remove removed removes extend extended
bharat study studies link linked links absorb consider considered considering amid rising record surge surges hearing court poor weak early""".split())
_PLACE = {w for al in REGIONS.values() for a in al for w in re.findall(r"[a-z]+", a)}


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z\-]{3,}", (s or "").lower()) if w not in STOP and w not in _PLACE}


def _clean_title(t: str) -> str:
    return re.split(r"\s+[|\-–]\s+[A-Z][\w .&]+$", t or "")[0]


def _count(text: str, alias: str) -> int:
    return len(_rx(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])").findall(text))


def region_of(p: dict) -> str | None:
    """The state / country whose government makes the decision, or None for a national (Indian) one."""
    body = " " + (p.get("body") or "").lower() + " "
    for r, al in _BODY.items():
        if any(a in body for a in al):
            return r
    if body.strip() in ("", "govt", "government", "state govt"):  # maker not named: the headline may say which state
        head = (_clean_title(p.get("title", "")) + " " + (p.get("what") or "")).lower()
        for r, al in REGIONS.items():
            if r in ("United States", "European Union", "China", "United Kingdom"):
                continue  # "imports from China" is a subject, not who decides
            if any(_rx(r"\b" + re.escape(a) + r"(?:'s)? (?:govt|government|cabinet|cm|chief minister)").search(head) for a in al[:2]):
                return r
    return None


def presence(text: str, region: str) -> int:
    """How often the company's own words mention the region (its name or its places)."""
    return sum(_count(text, a) for a in REGIONS.get(region, []))


class Linker:
    """Built once per why.json: the company texts give each word's rarity (how many companies use it)."""

    def __init__(self, texts: dict):
        self.texts = texts
        self.n = max(1, len(texts))
        self.bags = {k: set(re.findall(r"[a-z][a-z\-]{3,}", t)) for k, t in texts.items()}
        self._df = {}

    def df(self, w: str) -> float:
        if w not in self._df:
            self._df[w] = sum(1 for b in self.bags.values() if w in b or w + "s" in b or (w.endswith("s") and w[:-1] in b)) / self.n
        return self._df[w]

    def topic(self, code: str, p: dict, own: set) -> tuple[float, list]:
        """How specifically the company's own words share the decision's subject: the rarer a shared word, the more
        it counts (a word in a fifth of all concalls counts nothing). At least one shared word must be really rare
        (used by 1 company in 16 or fewer), else it is a coincidence of ordinary words."""
        bag = self.bags.get(code) or set()
        text = self.texts.get(code, "")
        hit, score, rare = [], 0.0, False
        for w in _words(_clean_title(p.get("title", "")) + " " + (p.get("what") or "")) - own:
            if not (w in bag or w + "s" in bag or (w.endswith("s") and w[:-1] in bag)):
                continue
            stem = w[:-1] if w.endswith("s") else w
            if len(_rx(r"(?<![a-z])" + re.escape(stem) + r"(?:s|es)?(?![a-z])").findall(text)) < 2:
                continue  # said once in passing is not talking about it
            f = self.df(w)
            if 0 < f <= 0.2:
                score += math.log(0.2 / f) + 0.5
                hit.append((f, w))
                rare = rare or f <= 0.06
        return (score if rare and len(hit) >= 2 else 0.0), [w for _, w in sorted(hit)]

    def link(self, code: str, name: str, sector_words: set, p: dict) -> dict | None:
        """{kind, region, why, score} when the decision concerns the company, else None."""
        text = self.texts.get(code, "")
        nm = [w for w in re.sub(r"\b(ltd|limited|india|industries|the|co|corporation|company|of)\b|[^a-z0-9 ]", " ", name.lower()).split() if len(w) > 1]
        cos = " | ".join(p.get("cos") or []).lower()
        if nm and cos and all(_rx(r"\b" + re.escape(w) + r"\b").search(cos) for w in nm[:2]):
            return {"kind": "direct", "region": None, "why": [], "score": 10}
        sec_ok = bool(sector_words & _words(p.get("sectors") or ""))
        topic, hit = self.topic(code, p, set(nm))
        reg = region_of(p)
        if reg:
            n = presence(text, reg)
            if n >= 2 and sec_ok and (topic > 0 or n >= 4):  # where it works, its kind of business, and its subject (or it is big there)
                return {"kind": "regional", "region": reg, "why": hit[:3], "score": 4 + min(n, 6) / 2 + topic}
            return None
        if sec_ok and topic >= 4:
            return {"kind": "sector", "region": None, "why": hit[:3], "score": topic}
        return None


def label(p: dict, L: dict) -> str:
    what = f"{p.get('body') or 'Govt'}: {p.get('what', '')}"
    if L["kind"] == "direct":
        return ("names it - " + what)[:170]
    if L["kind"] == "regional":
        foreign = L["region"] in ("United States", "European Union", "China", "United Kingdom")
        return ((f"{what} (it sells in {L['region']})" if foreign else f"{what} (it operates in {L['region']})"))[:170]
    return (what + (f" (its concalls talk about {', '.join(L['why'][:2])})" if L["why"] else ""))[:170]


def similar(p: dict, q: dict) -> bool:
    """The same decision reported twice ("US tariff 25%" / "US tariff 25% or 17%")."""
    a, b = _words(p.get("what", "")), _words(q.get("what", ""))
    return bool(a and b) and len(a & b) / len(a | b) >= 0.4 and (p.get("body") or "")[:4].lower() == (q.get("body") or "")[:4].lower()


def direction(p: dict, sector_words: set, why: list) -> str:
    """'+' / '-' / '' for this company, from the decision's "Fertilisers +, Agri inputs -" list: the part that matches
    its sector or the words linking it, else the decision's single direction if it has one."""
    parts = []
    for seg in re.split(r"[,;]", p.get("sectors") or ""):
        m = re.search(r"([+-])\s*$", seg.strip())
        if m:
            parts.append((_words(seg) | set(re.findall(r"[a-z]{4,}", seg.lower())), m.group(1)))
    if not parts:
        return ""
    keys = set(sector_words) | set(why or [])
    hit = [s for ws, s in parts if ws & keys]
    if hit and len(set(hit)) == 1:
        return hit[0]
    signs = {s for _, s in parts}
    return signs.pop() if len(signs) == 1 else ""
