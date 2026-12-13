import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
from googlenewsdecoder import gnewsdecoder
u = "https://news.google.com/rss/articles/CBMisgFBVV95cUxQNExxbHBZVzRPZUp1S0xUYlBITlhGNUhrM3g3cEJoakJaSTFfZjY3dlY3ZGlpN283YVFXR21WcENFUWRaMzVTVmoza3NmS1ZJWVVvY3ViMEdLRFlBVmdYbXYyb1lqNjhZXzloZXkxaDFPb1QxUXQ5SXlYQWZ1RHNXdV9fcDh4UG1LWWx2aHlBbzlUa2FYUzZrbUJYbHU5WUw4T19CSE15blRYaUgwLW5MNzFn?oc=5"
r = gnewsdecoder(u, interval=0)
print(r)
import freshness as F
print("published:", F.published(u))
if r.get("decoded_url"):
    import requests
    h = requests.get(r["decoded_url"], headers={"User-Agent": F.UA}, timeout=10).text
    import re
    for p in F.DATE_PATTERNS: print(p[:40], re.findall(p, h, re.I)[:3])
    print([m for m in re.findall(r'.{60}20\d\d-\d\d-\d\d.{20}', h)][:8])
json.dump({"r": str(r)}, open("scout.json", "w"))
