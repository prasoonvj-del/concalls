"""Which candidate market series can we fetch for free? Prints points and last value for each."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import trackers as T  # noqa: E402

CANDS = ["BDRY", "BWET", "^BDI", "BDI", "TTF=F", "JKM=F", "RB=F", "HO=F", "CL=F", "ZNC=F", "LED=F", "NI=F", "MTF=F",
         "KPO=F", "FCPO=F", "ZL=F", "ZM=F", "ZC=F", "ZS=F", "CC=F", "JRU=F", "RUBBER=F", "UME=F", "^SOX", "LIT",
         "^NSEMDCP50", "NIFTY_MIDCAP_100.NS", "^CNXSC", "^CRSMID", "^CNXMIDCAP", "NIFTYMIDCAP150.NS", "^CNXSMALLCAP",
         "NIFTYSMLCAP250.NS", "^NSMIDCP", "BSE-SMLCAP.BO", "BSE-MIDCAP.BO", "^CNXPSE", "^CNXCMDT", "^CNXMEDIA",
         "TAN", "URA", "CPER", "SEA", "BOAT", "ZIM", "FRO", "STNG", "MATX", "DAC", "^CNXCONSUM", "^CNXDEFENCE",
         "NIFTY_INDIA_DEFENCE.NS", "^NIFTYCAPITALMARKETS", "NIFTY_CAPITAL_MKT.NS", "NIFTY_OIL_AND_GAS.NS",
         "NIFTY_HEALTHCARE.NS", "NIFTY_CONSR_DURBL.NS", "NIFTY_CHEMICALS.NS", "NIFTY_IND_DIGITAL.NS", "^INDIAVIX"]
sess = T._session()
for s in CANDS:
    p = T.fetch_one(sess, s)
    print(f"{s:28} {len(p) if p else 0:4} {p[-1] if p else ''}")

# container freight: Drewry World Container Index page (free, weekly)
try:
    r = sess.get("https://www.drewry.co.uk/supply-chain-advisors/supply-chain-expertise/world-container-index-assessed-by-drewry", timeout=30)
    t = re.sub(r"<[^>]+>", " ", r.text)
    m = re.search(r"(World Container Index[^.]{0,300}\$[\d,]+[^.]{0,200})", t)
    print("Drewry", r.status_code, (m.group(1) if m else t[:300]).strip()[:400])
except Exception as e:
    print("Drewry failed", e)
for u in ("https://fbx.freightos.com/", "https://en.sse.net.cn/indices/scfinew.jsp", "https://www.iexindia.com/market-data/day-ahead-market/market-snapshot"):
    try:
        r = sess.get(u, timeout=30)
        print(u, r.status_code, len(r.text), re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))[:300])
    except Exception as e:
        print(u, "failed", e)
