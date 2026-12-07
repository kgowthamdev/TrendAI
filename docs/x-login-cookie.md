# X login and private list setup (safe path)

This is the low-risk path for a **new** X account. It avoids storing your X
password in `twscrape` and avoids automating the account before it has any
history.

> **Never paste an X password or cookie into chat, a GitHub issue, or a tracked
> file.** A cookie string (`auth_token`, `ct0`) is a full session credential.

## 1. Rotate the exposed passwords

If a password was ever posted in chat, treat it as compromised.

1. Change the password on **both** X accounts. Use different, long, unique
   passwords; do not reuse the old one.
2. Enable two-factor authentication if X offers it for the account.
3. Review active sessions and log out anything you do not recognise.
4. Do not create more accounts to work around a challenge. That increases the
   risk for every account.

## 2. Warm up one account before automation

Use **one** account for collection and keep the second as a cold backup. Do not
run both at once.

For 3–7 days (minimum 24–48 hours):

- Add a profile photo, banner, bio and location.
- Follow 20–30 accounts from `data/x_list_handles.txt`.
- Read the timeline normally; like or repost 5–10 posts a day.
- Post 1–2 short, original comments or replies a day.
- Use the same home/mobile IP and browser you will use for collection.
- Do not run `twscrape`, schedulers, or bulk actions during warm-up.
- Complete any email/phone verification manually.

## 3. Create the private list

`twscrape` can read lists but cannot create them. X list creation is a UI action
unless you have paid API access.

1. Open X → **Lists** → **Create List**.
2. Name it something like `Tamil Politics & TVK`.
3. Set it to **Private**.
4. Add the 50 handles from `data/x_list_handles.txt` (one per line). Confirm each
   handle in the UI first; the six handles that were not found are listed under
   `excluded_invalid` in `config/x_accounts.json`.
   - Safer phased start: add only the first 20 handles (the high-priority block)
     for the first week, then add the remaining 30 once collection is stable.
5. Open the list and copy the numeric ID from the URL:
   `https://x.com/i/lists/1234567890` → `1234567890`.

The list ID is not a secret. Send it to the agent or put it in
`config/sources.json` yourself.

## 4. Log in manually and import the session cookie

1. In a normal browser, log in to <https://x.com> with the warmed-up account.
2. Open DevTools (`F12`) → **Application** → **Cookies** → `https://x.com`.
3. Copy the values of `auth_token` and `ct0`.
4. Add them to `twscrape` (replace `your_username` with the X username):

   ```powershell
   twscrape --db data/twscrape_accounts.db add_cookie your_username "auth_token=...; ct0=..."
   twscrape --db data/twscrape_accounts.db accounts
   ```

   `accounts` should show one active account. If it shows inactive, the cookie
   is wrong or expired; log in again and repeat.

5. Do not save the cookie string in a text file, shell profile or repository.
   `twscrape` stores it in `data/twscrape_accounts.db`, which is gitignored.

## 5. Wire the list ID

Edit `config/sources.json`:

```json
"x-list": {
  "enabled": true,
  "params": {
    "db_path": "data/twscrape_accounts.db",
    "list_ids": ["1234567890"],
    "per_query_limit": 40,
    "max_items": 80
  }
}
```

Leave `x-search` and `x-trends` disabled for the first week. Add them after the
list source has run without a challenge. `x-trends` is global-only; India trends
come from Google Trends India or TwexAPI.

## 6. Verify with a small read

```powershell
python -m trendai test-source x-list --limit 5
```

Then run a full collection and digest:

```powershell
python -m trendai collect --force
python -m trendai digest
```

Start with the 30-minute list interval that is already configured. Do not lower
it to 15 minutes until the account has survived a week of normal collection.

## Troubleshooting

- **`Could not authenticate` / checkpoint**: stop. Complete the challenge
  manually in the browser, wait 24–48 hours, then re-import a fresh cookie.
- **`401 Unauthorized`**: the cookie expired. Log in again and repeat step 4.
- **`list_ids must be numeric`**: copy only the digits from the list URL.
- **`twscrape account DB not found`**: the `--db` path did not match
  `providers.twscrape_db` in `config/settings.json`.
- **Account locked**: do not create a replacement account. Use TwexAPI or the
  official API while the account is reviewed.

## If you do not want to wait

TwexAPI is the safer short-term option because it needs no X login. Put
`TWEXAPI_API_KEY=...` in `.env`, enable `x-fallback-twexapi`, and use account
timelines/search while the new X account warms up. The free credits are limited,
so treat it as a bridge, not permanent infrastructure.
