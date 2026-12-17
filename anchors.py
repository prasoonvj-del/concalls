"""Settled facts that a news story must not contradict (RBI's repo rate for now).

Why: on 13 Dec 2026 a single DD News item, "RBI keeps repo rate unchanged at 5.25%; retains neutral stance" - a year-old
story that Google News served with a fresh date - made it into the big picture, nine days after the RBI had raised
the repo rate to 6% (4 Dec 2026). The writer reported its story faithfully; the story itself was stale.

How: the current repo rate is kept in data/anchors.json. It moves only when several outlets report a new decision at
least 20 days after the last one (MPC meetings are ~2 months apart), so recycled old stories can't move it. A story
whose headline states a different repo rate as the decision is left out of every write-up (logged).
"""
from __future__ import annotations

import json
import re

import concalls as C

FILE = C.DATA / "anchors.json"
START = {"repo": {"rate": 6.0, "date": "2026-12-04", "move": "up",
                  "how": "RBI MPC 2-4 Dec 2026: +50 bps to 6.00% (rbi.org.in)"}}
UP = re.compile(r"(?i)\b(hike[sd]?|rais(e|es|ed)|increas(e|es|ed))\b")
DOWN = re.compile(r"(?i)\b(cut[s]?|reduc(e|es|ed)|lower(s|ed)?|slash(es|ed)?)\b")
REPO = re.compile(r"(?i)\brepo\b")
RATE = re.compile(r"(\d{1,2}(?:\.\d{1,2})?)\s?(?:%|per ?cent|pc\b)")
DECIDE = re.compile(r"(?i)\b(hike[sd]?|rais(e|es|ed)|cut[s]?|reduc(e|es|ed)|lower(s|ed)?|unchanged|keeps?|kept|holds?|"
                    r"held|steady|pause[sd]?|retain(s|ed)?)\b")


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return json.loads(json.dumps(START))


FUTURE = re.compile(r"(?i)\b(may|might|could|likely|expect\w*|seen|poll|economists?|forecast\w*|bets?|predict\w*|"
                    r"will|ahead of|preview|what to expect|by (march|june|february|april)|next)\b|\?")


def _repo_claim(title):
    """The repo rate a headline states as RBI's decision (not a forecast), or None."""
    if not REPO.search(title or "") or not DECIDE.search(title) or FUTURE.search(title):
        return None
    nums = [float(x) for x in RATE.findall(title)]
    nums = [x for x in nums if 2 <= x <= 12]
    return nums


def update(stories, now):
    """Move the anchor when several outlets report a new decision well after the last one."""
    a = load()
    cur = a["repo"]
    for s in sorted(stories, key=lambda s: -s.get("outlets", 1)):
        nums = _repo_claim(s.get("title", ""))
        if not nums or s.get("outlets", 1) < 3 or cur["rate"] in nums:
            continue
        when = s["when"].strftime("%Y-%m-%d") if hasattr(s.get("when"), "strftime") else str(s.get("when"))[:10]
        if when < cur["date"] or (now.date() - __import__("datetime").date.fromisoformat(cur["date"])).days < 20:
            continue
        new = nums[-1]  # "to 6%" / "from 5.5% to 6%": the last figure is the new rate
        move = "up" if new > cur["rate"] else "down" if new < cur["rate"] else "same"
        a["repo"] = {"rate": new, "date": when, "move": move, "how": f"{s.get('outlets')} outlets: {s['title'][:120]}"}
        C.say(f"  settled facts: repo rate now {new}% ({s['title'][:90]})")
        break
    FILE.write_text(json.dumps(a, ensure_ascii=False, indent=1), encoding="utf-8")
    return a


def stale(stories, now):
    """Stories whose headline contradicts a settled fact: left out (and named in the log)."""
    a = update(stories, now)
    rate, move = a["repo"]["rate"], a["repo"].get("move", "")
    recent = (now.date() - __import__("datetime").date.fromisoformat(a["repo"]["date"])).days <= 55
    out = []
    for s in stories:
        t = s.get("title", "")
        nums = _repo_claim(t)
        # the wrong direction: "after RBI cuts repo rate by 25 bps" within two months of a hike (17 Dec: a recycled one)
        wrong_way = recent and REPO.search(t) and not FUTURE.search(t) and re.search(r"(?i)\brbi\b", t) and (
            (move == "up" and DOWN.search(t) and not UP.search(t)) or (move == "down" and UP.search(t) and not DOWN.search(t)))
        if (nums and rate not in nums) or wrong_way:
            out.append(s)
            C.say(f"  left out (contradicts RBI's repo rate of {rate:g}% set {a['repo']['date']} - old story?): "
                  f"{s['title'][:100]}")
    return {id(s) for s in out}
