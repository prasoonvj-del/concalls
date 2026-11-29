"""News-sorting trial: the site's own tagging step (news.tag: same prompt, same answer reader) run by different
models on the same real stories, compared with what the site currently shows. Writes scout.json.
Run by .github/workflows/scout.yml with script = tools/tag_trial.py."""
import copy
import glob
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import concalls as C  # noqa: E402
import news  # noqa: E402

MODELS = [("backup", "qwen/qwen3.8-27b"), ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b")]


def stories(n=200):
    out = []
    for f in sorted(glob.glob(str(C.DATA / "news" / "*.json")))[-2:]:
        b = json.loads(Path(f).read_text(encoding="utf-8"))
        for s in b.get("stories", []):
            out.append({"id": int(s["id"]), "title": s["title"], "desc": s.get("desc", ""), "folder": "",
                        "was": {"category": s.get("cat", ""), "companies": s.get("companies", []),
                                "importance": s.get("imp"), "sentiment": s.get("sent")}})
    seen, uniq = set(), []
    for s in out:
        if s["id"] not in seen:
            seen.add(s["id"])
            uniq.append(s)
    return uniq[:n]


def main():
    base = stories()
    res = {"n": len(base), "runs": []}
    for sec, model in MODELS:
        for size in (100, 50):
            try:
                pool = C.Pool.picked([(sec, model)], wait=300)
            except C.AIError as e:
                print(model, "unavailable:", e)
                break
            pool.chain = pool.chain[:1]  # this model only, no fallback
            batch = copy.deepcopy(base)
            t = time.time()
            err = ""
            try:
                for i in range(0, len(batch), size):
                    news.tag(batch[i:i + size], pool)
            except Exception as e:
                err = str(e)[:200]
            secs = round(time.time() - t, 1)
            done = [s for s in batch if "category" in s and not s.get("untagged")]
            same = sum(1 for s in done if s["category"] == s["was"]["category"])
            notrel = sum(1 for s in done if s["category"] == "Not market-relevant")
            row = {"model": model, "batch": size, "secs": secs, "err": err, "tagged": len(done), "same_category": same,
                   "not_relevant": notrel,
                   "stories": [{"t": s["title"][:120], "was": s["was"]["category"], "now": s.get("category"),
                                "co": s.get("companies"), "imp": s.get("importance"), "was_imp": s["was"]["importance"],
                                "india": s.get("india", "")} for s in batch]}
            res["runs"].append(row)
            print(f"== {model} batch {size}: {len(done)}/{len(batch)} sorted in {secs}s, same sector as now {same}, "
                  f"not relevant {notrel} {err[:100]}")
            Path("scout.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
            if not err:
                break  # this batch size works; no need to try smaller


if __name__ == "__main__":
    main()
