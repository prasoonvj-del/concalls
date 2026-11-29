"""Value-chain trial: read the 72 biggest companies (plus the four in the SOIC note) and save the result as scout.json."""
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import concalls as C  # noqa: E402
import valuechain as V  # noqa: E402

os.environ['VC_DEBUG'] = '1'
lib = C.load_lib()
want = ("Shivalik", "Quality Power", "Concord Biotech", "NRB Bearings")
extra = {k: v for k, v in lib["calls"].items() if v.get("company", "").startswith(want)}
V.step(lib, limit=90)
small = {"calls": extra}
V.step(small, limit=10)
shutil.copy(V.FILE, "scout.json")
