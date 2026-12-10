"""Trial: show the transcript lines behind unit corrections (ZEN, Sagility) - read-only."""
import io, json, re, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import concalls as C
from pypdf import PdfReader
lib = C.load_lib()
out = {}
for name, pats in [("ZEN Technologies", r"150|billion|capex|capital expenditure"), ("Sagility", r"6,343|1,962|million|net cash|net debt")]:
    c = next(v for v in lib["calls"].values() if v["company"].startswith(name) and v.get("quarter") == "Q2 FY27")
    p = C.TXT_DIR / f"{c['id']}.txt"
    if p.exists():
        t = p.read_text(encoding="utf-8")
    else:
        r = C.SESSION.get(c["pdf_url"], timeout=60) if hasattr(C, "SESSION") else __import__("requests").get(c["pdf_url"], timeout=60, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.bseindia.com/"})
        t = "\n".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(r.content)).pages)
    lines = [l.strip() for l in re.split(r"(?<=[.!?])\s+", t.replace("\n", " ")) if re.search(pats, l, re.I)]
    out[name] = lines[:40]
    print("==", name); print("\n".join(lines[:40]))
json.dump(out, open("scout.json", "w"), indent=1)
