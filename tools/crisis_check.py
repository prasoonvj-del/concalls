"""Trial: the open-sources fact sheet's 'past troubles' section for a few companies (no AI, saves nothing)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import backstory as B  # noqa: E402

for name, code in (("Tilaknagar Industries Ltd", "507205"), ("Dilip Buildcon Ltd", "540047")):
    facts, src = B.open_research(name, code, "", "Dec 2024")
    part = facts.split("### Past tough phases")[1][:2500] if facts and "### Past troubles" in facts else "(none found)"
    print(f"\n== {name}\n### Past tough phases{part}")
