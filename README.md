# TrendAI — Tamil Nadu and India source layer

A low-cost source-intelligence pipeline for a **Tamil politics, India politics
and Tamil creator** niche. It collects public signals from X, Reddit, Tamil and
national outlets, official sources, YouTube, Bluesky, Google News/Trends and a
manual queue, then normalizes, clusters, scores and ranks them into a daily
digest of roughly 30–80 updates.

This repository implements **only the source collection and reliability layer**.
Drafting, approval and publishing are deliberately out of scope for now; the
digest is the hand-off point for those later layers.

The design rule is simple: **X and Reddit are signal/sentiment sources; official
sources and credible outlets carry the factual weight.** Scores enforce that.

## What it does

1. Fetches each configured source through a connector.
2. Normalizes every update into one schema (title, URL, timestamps, engagement,
   source trust, etc.).
3. Deduplicates items and groups related stories into clusters using TF-IDF
   cosine similarity over titles and short summaries, with headline tokens
   weighted above summary text and a final near-duplicate pass at digest time.
4. Scores sources, updates and trends out of 100.
5. Writes a daily JSON + Markdown digest capped at 80 updates, with a target
   minimum of 30 on normal days, and keeps at least half of the digest on
   Tamil Nadu stories when enough coverage exists.
6. Tracks source health, provider usage and per-source run intervals so the
   system degrades predictably when a source or account breaks.

## Source mix

`config/sources.json` contains 39 sources; 32 are enabled out of the box:

- **Tamil outlets and TV:** BBC Tamil, The Hindu Tamil Nadu, Indian Express
  Chennai, The News Minute, The Federal, The South First, Polimer News,
  News7 Tamil, Asianet Tamil.
- **National India outlets:** The Hindu National, Indian Express India, Deccan
  Herald, Hindustan Times, Times of India, Economic Times Politics, LiveMint
  Politics.
- **Official and discovery feeds:** Google News queries for PIB, ECI, Tamil Nadu
  Government, Parliament, Supreme Court, Tamil/TN/India politics, Kollywood and
  Tamil creators, plus Google Trends India.
- **Video and social:** two Tamil YouTube channel feeds, Bluesky India outlets,
  and Arctic Shift Reddit (`TamilNadu`, `Chennai`, `india`, `IndianPolitics`,
  `kollywood`, `Tamil`).
- **Fallbacks:** manual JSON queue.

Disabled until configured or deliberately re-enabled: `x-list`, `x-search`,
`x-trends` (twscrape), `x-fallback-twexapi`, `reddit-praw`, `gdelt-india`, and
`india-today` (TLS certificate problem at the source). Each carries a tag such
as `setup-required`, `rate-limited` or `tls-issue`.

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

A first run works without X or Reddit credentials. The RSS, YouTube, Bluesky,
Google News/Trends, Arctic Shift and manual sources are enabled by default.

Useful commands:

```powershell
python -m trendai sources                 # list sources, scores, intervals
python -m trendai test-source bbc-tamil   # fetch one source without writing
python -m trendai collect --only bbc-tamil,thehindu-tamil-nadu --force
python -m trendai health                  # failures, latency, provider usage
python -m trendai stats                   # database counts
python -m trendai run                     # collect + digest in one command
python scripts/check_x_handles.py         # revalidate the 50 X handles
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

## X strategy and research findings

The primary X source is a **private X List of 50 validated Tamil politics and
TVK accounts** (20 high priority, 30 normal priority) polled with `twscrape`.
The list mixes official government/party accounts, Tamil news, independent
analysts and TVK fan/update accounts, so it is not only fan signal. X search and
X trends are separate sources. The `twscrape` trends endpoint is **global**, not
India-specific; use Google Trends India (enabled) or the TwexAPI fallback for
India trends.

Research into alternatives to account-based scraping found:

| Option | Cost | Trade-off |
|--------|------|-----------|
| `twscrape` + real accounts | Free | Needs established accounts, cookies and a private list; accounts can be locked |
| Official X API | ~$0.005 per post read, no free tier | Reliable and compliant, but expensive for continuous list polling |
| twitterapi.io / Xquik | ~$0.15 per 1k tweets | Simple API, but a third-party dependency and paid at volume |
| TwittrAPI | ~$0.065–0.10 per 1k calls | Cheap, less proven |
| TwexAPI | 20k free credits, then ~$0.05 per 1k reads | Good emergency fallback; free credits expire |

**Recommendation:** keep `twscrape` as the primary adapter because it is the only
zero-marginal-cost option for 50-account list monitoring, and keep TwexAPI as a
disabled-by-default emergency fallback. Do not use temp-email account farming,
Nitter or `snscrape`; those paths are unreliable or violate the platform. Treat
the X account as disposable infrastructure and keep the rest of the pipeline
independent of it.

Full comparison, operational rules and references:
[`docs/x-source-options.md`](docs/x-source-options.md).

### New X accounts: read this first

Step-by-step safe path: [`docs/x-login-cookie.md`](docs/x-login-cookie.md).

X treats brand-new accounts plus automation as a high-risk pattern. There is no
setup that guarantees an account will not be locked. The lower-risk path is:

1. Log in manually in a normal browser and use the account like a human for a
   few days (follow the list accounts, read, like a few posts). Do not start
   `twscrape` on a fresh account the same day it was created.
2. Use one account for collection and keep the second as a cold backup. Do not
   run both at once.
3. Start with list checks every 30–60 minutes, not 15. Increase only after a
   week without challenges.
4. Do not share passwords in chat or commit them. Prefer manual browser login
   plus cookie import over password login.
5. If X asks for email/phone verification, complete it manually. Do not automate
   verification loops.
6. If an account is challenged or locked, stop. Do not create replacement
   accounts to evade the restriction; use TwexAPI or the official API instead.

### X setup

**Option A (recommended): manual login + cookie import.** Log in to x.com in a
normal browser, export the `auth_token` and `ct0` cookies, then add them to
`twscrape`:

```powershell
twscrape --db data/twscrape_accounts.db add_cookie your_username "auth_token=...; ct0=..."
twscrape --db data/twscrape_accounts.db accounts
```

The cookie string is a session credential. Keep it private; the account DB is
under `data/` and is gitignored.

**Option B: password login** (only for an established account you own):

```powershell
twscrape --db data/twscrape_accounts.db add_accounts accounts.txt username:password:email:email_password
twscrape --db data/twscrape_accounts.db login_accounts
twscrape --db data/twscrape_accounts.db accounts
```

The `--db` path must match `providers.twscrape_db` in `config/settings.json`
(default `data/twscrape_accounts.db`). Without it, `twscrape` writes
`accounts.db` in the current directory and the collector will not find the
login. `accounts.txt` is gitignored; delete it after login.

**Create the private list.** In the X UI: Lists → Create List → Private, then
add the 50 handles from `data/x_list_handles.txt` (one per line). Validate each
handle first; six supplied handles were not found and are listed under
`excluded_invalid` in `config/x_accounts.json`. The list URL looks like
`https://x.com/i/lists/1234567890`; the numeric part is the list ID.

**Enable the sources.** Edit `config/sources.json`:

- `x-list`: set `"enabled": true` and replace
  `"REPLACE_WITH_PRIVATE_LIST_ID"` with the numeric list ID.
- `x-search`: set `"enabled": true` if you want keyword monitoring.
- `x-trends`: set `"enabled": true` only if global X trends are useful; India
  trends come from Google Trends or TwexAPI.

Verify:

```powershell
python -m trendai test-source x-list --limit 5
```

### TwexAPI fallback

`x-fallback-twexapi` is a disabled-by-default emergency adapter for the paid
TwexAPI service. Put the key in `.env` as `TWEXAPI_API_KEY`, then enable the
source manually. It supports list timelines, account timelines, paginated
search and country trends. The free credits expire; do not treat this as
permanent 50-account monitoring.

## Reddit setup

Default: `reddit-tamil` uses the free **Arctic Shift** archive API. It needs no
credentials, is best-effort, and can transiently return HTTP 422 under load; the
connector retries those.

Official API (preferred once approved):

1. Apply for Reddit API access for a non-commercial project.
2. `pip install praw`
3. Set `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` and `REDDIT_USER_AGENT` in
   `.env` (see `.env.example`).
4. Disable `reddit-tamil`, enable `reddit-praw`, and run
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
- Tamil focus: the digest keeps at least 50% Tamil-focused clusters when enough
  exist, and caps them at 75% so national India coverage still appears.
- Items older than `max_item_age_hours` (72) are dropped during collection.
- If fewer than 30 clusters exist, the digest returns everything available;
  it never invents coverage.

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
- `.env` holds credentials only and must never be committed. `.gitignore`
  excludes `.env`, `.env.*`, `*.db`, `accounts.txt` and `*accounts*.txt`.
- `data/manual_items.json` is a manual fallback queue (`manual-queue` source).
  Add `[{"title": "...", "url": "...", "published_at": "..."}]` entries when a
  live source is down.

## Repository

Remote: `https://github.com/kgowthamdev/TrendAI`. Commit and push only source
code and config; the SQLite database, digests, logs and credentials stay local.
If `git push` asks for credentials, use a personal access token for the
`kgowthamdev` account (or Git Credential Manager), never a token pasted into a
tracked file.

## Known limitations

- Clustering is TF-IDF over titles and short summaries. It merges many
  reworded stories but not every angle of a big event; replacing it with
  embeddings is the natural next step.
- `twscrape` depends on real X accounts and can break without warning.
- GDELT is disabled by default because its public endpoint rate-limits
  aggressively; enable it when your IP/usage allows.
- India Today is disabled because its RSS endpoint fails TLS certificate
  validation from this machine.
- Wikipedia Current Events, prediction markets and the YouTube Data API are
  natural additions but are not part of this build.
- No drafting, approval or posting yet. The digest JSON is the hand-off point.
