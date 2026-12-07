# X source options — research note

**Date:** 2026-12-07
**Question:** is there a better way than account-based scraping to collect X
sources for 50 Tamil/India accounts, keyword search and trends?

## Short answer

No free option is both stable and compliant at this volume. The practical
choice is a **two-tier setup**:

1. **`twscrape` + one or two established X accounts** as the primary adapter.
   It is the only zero-marginal-cost option that covers list timelines, search
   and trends, and it is what `config/sources.json` is built around.
2. **TwexAPI** as a disabled-by-default emergency fallback. Its free credits
   cover roughly 4,000 tweet reads, which is enough for short outages, not for
   permanent 50-account monitoring.

The official X API is the most reliable option, but continuous list polling is
expensive at its pay-per-read pricing. Third-party APIs sit between those two:
simpler than `twscrape`, cheaper than the official API, but still a paid
dependency.

## Options compared

| Option | Approx. cost | Coverage | Strengths | Weaknesses |
|--------|--------------|----------|-----------|------------|
| `twscrape` | Free | Lists, user timelines, search, trends | No per-read cost; list polling is cheap; active project | Needs real logged-in accounts; cookies expire; accounts can be locked |
| Official X API v2 | ~$0.005 per post read; no free tier | Full, compliant | Stable, documented, supported | Expensive for continuous 50-account polling; plan changes are frequent |
| TwexAPI | 20k free credits, then ~$0.05 per 1k reads | List tweets, user timeline, advanced search, country trends | Cheap, simple Bearer auth, already implemented | Third-party; free credits expire; less proven |
| twitterapi.io | ~$0.15 per 1k tweets | Timelines, search, lists | Simple REST, good docs | ~3× TwexAPI at volume |
| Xquik | ~$0.15 per 1k tweets | Timelines, search | Similar to twitterapi.io | Same cost profile |
| TwittrAPI | ~$0.065–0.10 per 1k calls | Timelines, search | Cheapest paid option found | Less proven; verify reliability before relying on it |
| Nitter / RSS bridges | Free | Limited | No account needed | Most public instances are dead or rate-limited; no reliable list/search coverage |
| Apify / managed scrapers | Subscription + compute | Broad | Managed retries | Overkill and more expensive than TwexAPI for this volume |
| Manual browsing | Free | Everything | No setup | Not automatable at 50 accounts |

Prices move; re-check before buying credits.

## Why `twscrape` stays primary

- A private list of 50 accounts is a small, stable target. One list timeline
  request returns many posts, so the request volume is far below 50 separate
  timeline calls.
- The account set is curated for Tamil/India politics and Tamil creators, which
  keeps noise down and makes the list cheaper to poll.
- It has no per-read bill, so a 15–30 minute collection cadence is affordable.
- The pipeline already isolates it behind the `x_twscrape` connector and a
  provider budget, so a broken account does not take down the rest of the run.

## Operational rules

- Use **real, established accounts you own**. Do not buy accounts, use
  temp-email signups or farm identities; that is both unreliable and against
  platform rules.
- **Fresh accounts are the highest-risk case.** There is no way to guarantee a
  new account will not be locked once automation starts. Warm up manually for a
  few days, use one collection account, keep the second as a cold backup, start
  at 30–60 minute list checks, and stop at the first challenge. Never automate
  email/phone verification.
- Prefer **manual browser login + `twscrape add_cookie`** over storing an X
  password. A cookie string is still a session credential, so keep it out of
  git and chat. Never paste passwords or cookies into a tracked file.
- Keep the X List **private** and validate every handle in `config/x_accounts.json`
  before creating it. Handles change, especially after elections.
- Run list checks every 15–30 minutes, keyword search every 30–60 minutes and
  trends every 4 hours. The intervals are already set in `config/sources.json`.
- Treat auth failures as a health signal, not something to retry in a tight
  loop. Disable the source, inspect `python -m trendai health`, and log in again
  manually.
- Keep X as a **signal/sentiment layer**. Official sources and credible outlets
  carry the factual confidence; the scoring caps enforce this.
- Reserve TwexAPI credits for outages. Do not enable the fallback permanently
  unless you are willing to pay for the volume.

## Implementation status

- `x-list`, `x-search` and `x-trends` use `trendai/connectors/x_twscrape.py`.
  They are disabled and tagged `setup-required` until an account DB and a
  numeric private list ID exist.
- `x-fallback-twexapi` uses `trendai/connectors/x_twexapi.py`. It supports list
  timelines, account timelines, paginated advanced search and country trends,
  and reads `TWEXAPI_API_KEY` from `.env`.
- `python -m trendai doctor` reports which of these prerequisites are still
  missing.

## References

- twscrape: <https://github.com/vladkens/twscrape>
- X API docs: <https://docs.x.com/x-api>
- TwexAPI: <https://twexapi.io/>
- twitterapi.io: <https://twitterapi.io/>
- Xquik: <https://xquik.com/>
- TwittrAPI: <https://twittrapi.com/>
