# Working on Market Desk – guide for AI coding agents (and future helpers)

Read this before changing anything. `README.md` is for the user; this is for whoever edits the code.
The owner is a chartered accountant who trades Indian stocks. He is not a programmer: don't ask him to run code;
when you finish, tell him in a few plain lines what changed and when it shows on the site.

## What it is
A free, automatic research site: https://prasoonvj-del.github.io/concalls/
- GitHub repo `prasoonvj-del/concalls`. Code on `main`; all saved data on the `data` branch (never edit it by hand
  while an update is running).
- `.github/workflows/daily.yml` runs 7 times a day (IST 5:10, 7:10, 10:10, 14:10, 16:10, 19:10, 22:10; the 5:10 and
  14:10 runs also do concall summaries). Each run: read news and filings -> AI write-ups -> build the site -> save data
  -> publish to GitHub Pages. The build step is stopped by GitHub at **75 minutes**: everything must finish well before.
- Everything is free: GitHub Actions on a public repo, free AI allowances, free data. Never add a paid service.

## Files
| File | What |
|---|---|
| `daily.py` | One update from start to end; the order of steps; time budget (`RUN_START`); writes `data/health.json` |
| `concalls.py` | AI providers and the fallback chain (`AI`, `Pool`, `Pool.picked`), BSE filings, concall summaries, `say`, `HEALTH` |
| `news.py` | Feeds, story grouping, sorting stories (Qwen), sector briefs, big picture, Tech / Auto / Sports pages |
| `trackers.py` | Facts pulled from news (results, orders, broker calls, events, pivots, policy) and their checks; market prices (`SERIES`); week / month / quarter reviews |
| `backstory.py` | "Story so far" and the business section: web research (Groq search -> Tavily -> Wikipedia/Google News) then Nemotron writes |
| `segments.py`, `valuechain.py`, `decks.py`, `highlights.py`, `watch.py`, `timeline.py` | Business mix, theme value chains, investor decks, top-10, follow-through, company timelines |
| `anchors.py` | Settled facts a story must not contradict (RBI repo rate): a recycled old headline stating a different rate is left out of every write-up; the anchor moves only on a new decision reported by 3+ outlets, 20+ days after the last |
| `rising.py` | Rising businesses: a newer line growing fast inside a company (CDMO arm, defence unit) from the latest call / deck / profile; only companies whose material hints at one are read (no-AI filter, cached by summary); figures must be in the material, growth and share worked out in code |
| `site_builder.py` | Turns `data/*.json` into `public/` (fingerprinted files) |
| `web/app.js`, `web/app.css`, `web/index.html` | The site (plain JS, no build step) |
| `models.py` | Which free model does which job; the monthly model check and the daily "still offered?" check |
| `sources.py` | Source scout for Tech / Auto / Sports / Personal Finance (stricter bar): scores sources by use, finds and grades new feeds weekly, retires unused ones |
| `tools/site_check.py` | After every update: the site in a real browser - errors, speed, file sizes; blocks a broken front page |
| `tools/` | One-off tests and trials, run on GitHub by `.github/workflows/scout.yml` (by hand) |

## Which AI does what (all free allowances; tested 29 Nov 2026)
| Job | First | Then |
|---|---|---|
| Sorting news stories, checking pivots, value chains, week-ahead clean-up | Qwen 3.8 on Groq (fast) | Gemini Flash / Lite |
| Concall summaries, sector briefs, big picture, Tech/Auto/Sports pages, business sections | Nemotron on NVIDIA | Gemini full models, OpenRouter |
| Week / month / quarter reviews | MiniMax M3.1 on NVIDIA | Nemotron, Gemini |
| Bulk side jobs (business mix, deck summaries) | Gemini Lite | others |
| Web research for stories | Groq search (gpt-oss) | Tavily (capped 45/day, 950/month), then open sources |
**These choices update themselves.** Every job asks `C.role("fast" | "writer" | "storyteller")` for its model. The
starting choices are `C.DEFAULT_ROLES`; `models.py` (run by `.github/workflows/models.yml`, 1:30 am IST on the 2nd of
each month) lists the free models each provider offers, examines newcomers on Market Desk's own data (31 hand-checked
pivots, numbers true to a concall, a week's storylines judged blind against today's model in both orders) and writes
`data/models.json` only when a newcomer does at least as well. Each full update also checks that every job's model is
still offered and moves to the next-best one the same day if not. Results: More -> System status -> AI models.
Never hard-code a model name in a job - add a role instead. Gemini uses "-latest" names and upgrades itself.
Keys are GitHub secrets: GEMINI, GROQ, NVIDIA, OPENROUTER, MISTRAL, TAVILY (`*_API_KEY`). SambaNova now wants a card.

## Rules that matter
1. **Time.** A step that can be slow must have a deadline and stop cleanly. Background jobs run right after their
   AI's free allowance resets (`C.heavy_ok()`: Groq/Qwen resets 5:30 am IST, Gemini 1:30 pm IST) and only on fast
   models - a slow fallback once pushed an update past 75 minutes (30 Nov 2026). The 5:10 am update waits for the
   5:30 reset. Never build regex patterns inside loops over companies (the site build once took 10 minutes).
2. **Never blank.** If an AI fails, keep the last good write-up and say so in the log; never publish an empty section.
3. **Noise.** Anything the AI pulls out of news is checked before it's shown: rules first (cheap, always run), then
   one AI review, and what is dropped stays dropped (`cache["screened_out"]`). Pivots: size vs the company's revenue.
   Broker calls: research / trading picks / automated scores. Week ahead: `clean_events`.
4. **Quotas.** Do not add a job that calls an AI for every story or company on every run. Cache by a key of the
   input and redo only when the input changes. Prefer one request per batch.
5. **Check before claiming.** Test on GitHub (scout workflow) with real data, read the output, and only then tell
   the owner it works. Look at the page on desktop and tablet sizes.
6. **Commits.** Small, with a plain-English first line. Don't commit secrets. Don't add GitHub Actions minutes-hungry
   workflows beyond what exists.

8. **Facts over fluency.** Every AI text must be traceable to its material, and the checks are code, not trust:
   concall summaries - every figure must be in the transcript, units and results checked against BSE (`checks.py`);
   news brief, sector briefs, Tech / Auto pages - every figure must be in the stories the point cites, else it is
   marked on the page (`factcheck.py`, at site build; ~3% of figures on 5 Dec 2026); business sections - a second
   model lists claims not in the research, figure claims are deleted (delete-only, rejected if any new number appears
   or an unflagged sentence changes), the rest are shown as a warning (`backstory.remove_claims`). Prompts say: no
   figures from memory. A new AI text needs the same: cite its material, check figures against it.
7. **Speed.** The front page must load only what it shows first (today's brief, small index files); anything bigger
   loads after the page is on screen. Each page needs its own small file rather than a big shared one (Week ahead:
   `weekahead.js`, not the 3 MB `trackers.js`). Data files grow every day, so every update runs
   `tools/site_check.py`: a real browser at tablet size on a slow connection checks the 10 main pages for errors and
   times the front page against budgets (brief <= 6 s, <= 900 KB before it shows, files <= 1.5 MB compressed). If the
   front page is broken the build is not published (yesterday's site stays). A budget broken 3 updates running opens
   one GitHub issue. Results: More -> System status -> Website check. Page loads run one at a time (`route()`), so a
   slow page can never draw over the one you moved to.

## When something breaks
- GitHub emails the owner when an update fails. The site's **More → System status** page shows each update's time,
  which AIs answered / failed / ran out, and what step failed.
- Read the run log: `gh run list -w daily.yml`, `gh run view <id> --log`. Search for `!!` (failed steps), `out of
  time`, `unavailable`, `daily free limit`.
- Undo a bad change: `git revert <commit>` and push; the next update uses it.
