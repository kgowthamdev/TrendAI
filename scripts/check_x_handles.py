"""Validate the X handles in config/x_accounts.json against public profiles.

Uses the public FxTwitter profile endpoint, which needs no X login. It is a
best-effort check: suspended, withheld or renamed accounts can look missing,
and the API rate-limits under load, so a failed handle should be confirmed in
the X UI before it is removed.

Usage:
    python scripts/check_x_handles.py
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "x_accounts.json"
TIMEOUT_SECONDS = 25
RETRY_DELAY_SECONDS = 3
REQUEST_DELAY_SECONDS = 1.2


def _fetch(handle: str) -> dict:
    request = urllib.request.Request(
        f"https://api.fxtwitter.com/{handle}",
        headers={"User-Agent": "TrendAI/0.1 handle-check"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            payload = json.load(response)
        user = payload.get("user") or {}
        return {
            "code": payload.get("code", response.status),
            "screen_name": user.get("screen_name", ""),
            "name": user.get("name", ""),
            "followers": user.get("followers", 0),
            "tweets": user.get("tweets", 0),
        }
    except urllib.error.HTTPError as exc:
        return {"code": exc.code}
    except Exception as exc:  # noqa: BLE001 - best-effort public check
        return {"code": "ERR", "error": str(exc)[:100]}


def main() -> int:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    handles = [
        entry["handle"]
        for group in ("high_priority", "normal_priority")
        for entry in config.get(group, [])
    ]
    if not handles:
        print("No handles found in config/x_accounts.json")
        return 1

    failures = 0
    for index, handle in enumerate(handles, 1):
        result = _fetch(handle)
        if result.get("code") != 200:
            time.sleep(RETRY_DELAY_SECONDS)
            retry = _fetch(handle)
            if retry.get("code") == 200:
                result = retry

        if result.get("code") == 200:
            print(
                f"{index:>2}/{len(handles)} OK  {handle:<22} "
                f"followers={result.get('followers', 0):>9} "
                f"tweets={result.get('tweets', 0):>8} {str(result.get('name', ''))[:50]}"
            )
        else:
            failures += 1
            print(
                f"{index:>2}/{len(handles)} BAD {handle:<22} "
                f"code={result.get('code')} {result.get('error', '')}"
            )
        time.sleep(REQUEST_DELAY_SECONDS)

    print(f"\n{len(handles) - failures}/{len(handles)} reachable")
    if failures:
        print("Confirm BAD handles in the X UI; public checks can be rate-limited.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
