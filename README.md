# TrendAI — source layer

A low-cost niche intelligence pipeline for politics/world news. It collects
public signals from X, Reddit, wires, official sources, YouTube, Bluesky,
Google News/Trends and GDELT, then normalizes, clusters, scores and ranks them
into a daily digest of roughly 30–80 updates.

This repository implements **only the source collection and reliability
layer**. Drafting, approval and publishing are deliberately out of scope for
now; the digest is designed to be the input for those later layers.

## What it does

1. Fetches each configured source through a connector.
2. Normalizes every update into one schema (title, URL, timestamps, engagement,
   source trust, etc.).
3. Deduplicates items and groups related stories into clusters using TF-IDF
   cosine similarity over titles and short summaries, with headline tokens
   weighted above summary text and a final near-duplicate pass at digest time.
4. Scores sources, updates and trends out of 100.
5. Writes a daily JSON + Markdown digest capped at 80 updates, with a target
   minimum of 30 on normal days.
6. Tracks source health, provider usage and per-source run intervals so the
   system degrades predictably when a source or account breaks.

The design rule is simple: **X and Reddit are signal/sentiment sources; official
sources and credible outlets carry the factual weight.** Scores enforce that.

## Quick start

Requires Python 3.10+ (`python --version`). The core has no third-party runtime
dependencies.

```powershell
cd C:\TrendAI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt          # optional adapters: twscrape + praw
python -m trendai init
python -m trendai doctor
python -m trendai collect --force
python -m trendai digest
```

Outputs:

- `data/trendai.sqlite3` — items, clusters, health, usage, runs
- `data/digests/YYYY-MM-DD.json` — machine-readable digest
- `data/digests/YYYY-MM-DD.md` — human-readable digest

A first run works without X or Reddit credentials: BBC, NPR, Al Jazeera, DW,
France 24, Guardian, PBS, Politico, The Hill, UN News, UK Government, Federal
Register, Congress, EU Commission, State Department, Google News/Trends,
YouTube, Bluesky and Arctic Shift Reddit are enabled out of the box.

Useful commands:

```powershell
python -m trendai sources                 # list sources, scores, intervals
python -m trendai test-source bbc-world   # fetch one source without writing
python -m trendai collect --only bbc-world,npr-news --force
python -m trendai health                  # failures, latency, provider usage
python -m trendai stats                   # database counts
python -m trendai run                     # collect + digest in one command
python -m pytest -q                       # test suite
```

## Project layout

```text
config/
  settings.json       niche keywords, scoring weights, limits, budgets
  sources.json        source registry (the main file you edit)
  x_accounts.json     50-account checklist for the private X List
trendai/
  connectors/         rss, youtube, bluesky, reddit_arctic, reddit_praw,
                      x_twscrape, x_twexapi, gdelt, manual_json
  cluster.py          TF-IDF story clustering
  scoring.py          source/update/trend/reliability scores and caps
  pipeline.py         collection, interval + budget enforcement, persistence
  digest.py           selection, JSON/Markdown rendering
  db.py               SQLite schema and queries
  cli.py              command line interface
tests/                offline tests with mocked connectors
data/                 generated database, digests, logs (gitignored)
```

## X setup (primary social source)

X is optional for the first run but is the intended primary signal source.

1. Install and log in a **real, established** X account with `twscrape`:

   ```powershell
   pip install twscrape
   twscrape add_accounts accounts.txt username:password:email:email_password
   twscrape login_accounts
   twscrape accounts
   ```

   Keep the account DB path aligned with
   `providers.twscrape_db` in `config/settings.json`
   (default `data/twscrape_accounts.db`).

2. Create a **private X List** containing the 50 accounts in
   `config/x_accounts.json` (20 high priority + 30 normal priority).
   The list URL looks like `https://x.com/i/lists/1234567890`; the numeric part
   is the list ID.

3. Edit `config/sources.json`:

   - `x-list`: set `"enabled": true` and replace
     `"REPLACE_WITH_PRIVATE_LIST_ID"` with the numeric list ID.
   - `x-search`: set `"enabled": true` if you want keyword monitoring.
   - `x-trends`: set `"enabled": true` if you want X trends 4–6×/day
     (`min_interval_minutes` is already 240).

4. Verify:

   ```powershell
   python -m trendai test-source x-list --limit 5
   ```

Why a list: it keeps the account set stable, makes the timeline cheaper to
poll, and avoids the noise of the global timeline. `twscrape` is account-based
and can break or get an account locked. Do not use temp-email account farming,
Nitter or `snscrape`. Treat the X account as disposable infrastructure and keep
the rest of the pipeline independent of it.

### TwexAPI fallback

`x-fallback-twexapi` is a disabled-by-default emergency adapter for the paid
TwexAPI service. Put the key in `.env` as `TWEXAPI_API_KEY`, then enable the
source manually. The free credits expire; do not treat this as permanent
50-account monitoring.

## Reddit setup

Default: `reddit-signal` uses the free **Arctic Shift** archive API. It needs no
credentials, is best-effort, and can transiently return HTTP 422 under load; the
connector retries those.

Official API (preferred once approved):

1. Apply for Reddit API access for a non-commercial project.
2. `pip install praw`
3. Set `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` and `REDDIT_USER_AGENT` in
   `.env` (see `.env.example`).
4. Disable `reddit-signal`, enable `reddit-praw`, and run
   `python -m trendai test-source reddit-praw`.

Do not scrape `reddit.com/.../.json` or RSS. Those paths are blocked or being
throttled and are not a reliable foundation.

## Scoring model (0–100)

Every source has five dimensions, weighted into a source score:

| Dimension   | Weight | Meaning |
|-------------|--------|---------|
| Trust       | 45%    | Track record and editorial standards |
| Freshness   | 20%    | Typical publishing speed |
| Operational | 15%    | Feed/API reliability |
| Coverage    | 10%    | Breadth of the niche |
| Independence| 10%    | Distance from the subject it covers |

An update/cluster is scored on:

- **Confidence** — highest source score, plus corroboration across distinct
  sources, plus an evidence bonus for official/wire material.
- **Freshness** — exponential decay with a 12-hour half-life.
- **Trend** — 30% volume, 30% source diversity, 20% engagement, 10% novelty,
  10% persistence across collection runs.
- **Post opportunity / priority** — 40% confidence, 30% trend, 20% latest
  freshness, 10% niche relevance.
- **Latest** — 60% freshness, 40% confidence.

Reliability caps are enforced in `trendai/scoring.py`:

- **X-only trend ≤ 60** — social activity alone is not a strong trend.
- **Social-only claim confidence ≤ 55** — Reddit/Bluesky/X chatter cannot
  become a high-confidence fact on its own.
- **Official source + credible outlet ≥ 90** — when a tier-1 official source
  and a tier-1/2 outlet report the same cluster, confidence is floored at 90.

Source scores and the digest's "why it is here" lines make these adjustments
visible instead of hiding them.

## Daily output and budgets

- `daily_min_updates`: 30
- `daily_max_updates`: 80
- Digest window: last 30 hours by default (`--hours`)
- If fewer than 30 clusters exist, the digest returns everything available;
  it never invents coverage.
- On a cold start the first digest is mostly "latest"; trend scores rise as
  clusters persist across collection runs and pick up corroborating sources.

Each source has `min_interval_minutes`, so a 30-minute collector can run cheap
sources every cycle while checking X trends only every 4 hours. Provider budgets
(`budgets` in `config/settings.json`) cap daily runs and item volume per
connector. A skipped source is recorded with a reason, not counted as a failure.

`collect --force` bypasses intervals; `collect --ignore-budget` bypasses budgets.
Use both only when you know why.

## Health and failure behavior

- HTTP retries with backoff on 429/5xx and network errors.
- `source_health` records last success, consecutive failures, item count and
  latency.
- Items are deduplicated by stable source/external ID; clusters persist across
  runs and keep their original `first_seen_at`.
- If a source fails, the rest of the run continues. If all X adapters fail, the
  digest still works from outlets, official feeds and other social signals.
- `python -m trendai health` shows what is broken and why.

## Scheduling (Windows)

Recommended: collect every 30 minutes, build the digest once in the morning.

```powershell
# from an elevated PowerShell if your policy requires it
.\scripts\register-tasks.ps1 -CollectEveryMinutes 30 -DigestTime 07:00
```

Or manually:

```powershell
schtasks /Create /TN "TrendAI-Collect" /SC MINUTE /MO 30 /TR "python -m trendai collect" /ST 00:00
schtasks /Create /TN "TrendAI-Digest" /SC DAILY /ST 07:00 /TR "python -m trendai digest"
```

The scripts log to `data/logs/`. Adjust the Python path in the scheduled task if
you use a virtual environment.

## Configuration notes

- `config/sources.json` is the source registry. Every source has an `id`, a
  `connector`, quality dimensions, `min_interval_minutes`, tags and connector
  `params`.
- `config/settings.json` holds the niche keywords, scoring weights, digest
  limits and provider budgets.
- `.env` holds credentials only and must never be committed.
- `data/manual_items.json` is a manual fallback queue (`manual-queue` source).
  Add `[{"title": "...", "url": "...", "published_at": "..."}]` entries when a
  live source is down.

## Known limitations

- Clustering is TF-IDF over titles and short summaries. It merges many
  reworded stories but not every angle of a big event; replacing it with
  embeddings is the natural next step.
- `twscrape` depends on real X accounts and can break without warning.
- GDELT is disabled by default because its public endpoint rate-limits
  aggressively; enable it when your IP/usage allows.
- Wikipedia Current Events, prediction markets and the YouTube Data API are
  natural additions but are not part of this build.
- No drafting, approval or posting yet. The digest JSON is the hand-off point.
