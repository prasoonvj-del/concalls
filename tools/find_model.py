"""Which of our free providers offer a model? usage: find_model.py <word> (prints, saves nothing)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import models as M  # noqa: E402

import os
word = (os.environ.get("SCOUT_ONLY") or "ergo").lower()
found = M.offered()
print("providers answering:", {s: len(v) for s, v in found.items()})
for s, ids in found.items():
    hits = [i for i in ids if word in i.lower()]
    print(f"{s}: {hits or 'not offered'}")
