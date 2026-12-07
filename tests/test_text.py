from __future__ import annotations

from datetime import datetime, timezone

from trendai.text import (
    canonical_url,
    clean_text,
    detect_language,
    jaccard,
    parse_datetime,
    stable_id,
    strip_html,
    token_set,
    truncate,
    usable_summary,
)


def test_canonical_url_strips_tracking_and_normalizes() -> None:
    url = "HTTPS://www.Example.com/Story/?utm_source=x&b=2&a=1#frag"
    assert canonical_url(url) == "https://example.com/Story?a=1&b=2"


def test_canonical_url_keeps_meaningful_query() -> None:
    url = "https://example.com/search?q=supreme+court&page=2"
    assert canonical_url(url) == "https://example.com/search?page=2&q=supreme+court"


def test_parse_datetime_handles_common_formats() -> None:
    iso_value = parse_datetime("2026-12-06T10:30:00Z")
    assert iso_value == datetime(2026, 12, 6, 10, 30, tzinfo=timezone.utc)

    rfc_value = parse_datetime("Sat, 06 Dec 2026 10:30:00 GMT")
    assert rfc_value == datetime(2026, 12, 6, 10, 30, tzinfo=timezone.utc)

    epoch_value = parse_datetime(1765017000)
    assert epoch_value.tzinfo is not None


def test_token_set_removes_stopwords_and_punctuation() -> None:
    tokens = token_set("The Senate passed a bill — and the vote was close!")
    assert "senate" in tokens
    assert "bill" in tokens
    assert "the" not in tokens
    assert "and" not in tokens


def test_token_set_supports_tamil_and_drops_numeric_filler() -> None:
    tokens = token_set("தமிழ்நாடு சட்டமன்றத் தேர்தல் 2026")
    assert "தமிழ்நாடு" in tokens
    assert "தேர்தல்" in tokens
    assert "2026" not in tokens


def test_token_set_drops_live_blog_filler() -> None:
    tokens = token_set("LIVE UPDATES 2026: Senate passes bill")
    assert tokens == {"senate", "passes", "bill"}


def test_detect_language_identifies_tamil_script() -> None:
    assert detect_language("தமிழ்நாடு சட்டமன்றத் தேர்தல்") == "ta"
    assert detect_language("Tamil Nadu assembly election") == "en"
    assert detect_language("", default="en") == "en"


def test_usable_summary_rejects_images_and_bare_urls() -> None:
    assert not usable_summary("Chandrababu-Naidu-2_20250515064901.jpg")
    assert not usable_summary("https://example.com/story")
    assert not usable_summary("irctc")
    assert usable_summary("The Assembly backed one-third reservation for women.")


def test_jaccard_bounds() -> None:
    assert jaccard({"a", "b"}, {"a", "b"}) == 1.0
    assert jaccard({"a"}, {"b"}) == 0.0
    assert jaccard(set(), {"a"}) == 0.0


def test_strip_html_and_clean_text() -> None:
    assert strip_html("<p>Hello <b>world</b> &amp; friends</p>") == "Hello world & friends"
    assert clean_text("  a\n\t b  ") == "a b"


def test_truncate() -> None:
    assert truncate("abcdef", 4) == "abc\u2026"
    assert truncate("abc", 10) == "abc"


def test_stable_id_is_deterministic() -> None:
    assert stable_id("a", "b") == stable_id("a", "b")
    assert stable_id("a", "b") != stable_id("a", "c")
