"""Tavily check: is the key there, does a search work, and what fact sheet does it give for Shivalik Bimetal?"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import backstory as B  # noqa: E402

key = os.environ.get("TAVILY_API_KEY", "")
print("TAVILY_API_KEY present:", bool(key), "length", len(key))
others = [k for k in os.environ if "TAVILY" in k.upper()]
print("env names with TAVILY:", others)
out = {"key": bool(key)}
if key:
    sheet, src = B.tavily_research("Shivalik Bimetal Controls Ltd", "513097", "Electrical Equipment", "Nov 2024",
                                   B.RESEARCH.format(company="Shivalik Bimetal Controls Ltd", code="513097", sym=", SBCL",
                                                     sector="Electrical Equipment", start="Nov 2024"))
    out.update(sheet=sheet, src=src)
    print("sources:", src)
    print((sheet or "")[:6000])
Path("scout.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
