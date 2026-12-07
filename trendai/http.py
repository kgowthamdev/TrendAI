from __future__ import annotations

import gzip
import json
import time
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MAX_BYTES = 8_000_000


class HttpClient:
    def __init__(
        self,
        user_agent: str,
        timeout: int = 25,
        retries: int = 2,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self.retries = max(0, retries)

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        json_body: Any = None,
    ) -> str:
        request_headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json, application/rss+xml, application/atom+xml, text/xml, */*",
            "Accept-Encoding": "identity",
        }
        if headers:
            request_headers.update({str(k): str(v) for k, v in headers.items()})

        data: bytes | None = None
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")

        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            request = Request(url, data=data, headers=request_headers, method=method.upper())
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    payload = response.read(MAX_BYTES)
                    encoding = (response.headers.get("Content-Encoding") or "").lower()
                    if "gzip" in encoding:
                        payload = gzip.decompress(payload)
                    charset = response.headers.get_content_charset() or "utf-8"
                    return payload.decode(charset, errors="replace")
            except HTTPError as exc:
                last_error = exc
                if exc.code in {429, 500, 502, 503, 504} and attempt < self.retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise
            except (URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt < self.retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise

        if last_error is not None:
            raise last_error
        raise RuntimeError(f"Request failed without an error: {url}")

    def get_text(self, url: str, headers: Mapping[str, str] | None = None) -> str:
        return self._request("GET", url, headers=headers)

    def get_json(self, url: str, headers: Mapping[str, str] | None = None) -> Any:
        text = self.get_text(url, headers=headers)
        return json.loads(text.lstrip("\ufeff"))

    def post_json(
        self,
        url: str,
        body: Any,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        text = self._request("POST", url, headers=headers, json_body=body)
        return json.loads(text.lstrip("\ufeff"))
