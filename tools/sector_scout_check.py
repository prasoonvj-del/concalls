"""Trial: grade the hand-found sector feeds with the learned sector words (nothing saved)."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import news as N  # noqa: E402
import sources as S  # noqa: E402
W = S.sector_words()
out = {"sectors_with_words": len(W), "sample_words": {k: sorted(v)[:15] for k, v in list(W.items())[:3]}, "feeds": {}}
for sec, lst in S.SEEDS.items():
    if sec in S.TABS:
        continue
    for name, url in lst:
        body, err = N.fetch(url)
        g = S.grade(sec, url, body) if body else {"err": str(err)[:80]}
        out["feeds"][f"{sec} | {name}"] = g
        print(sec, name, g)
json.dump(out, open("scout.json", "w"), indent=1)
