from __future__ import annotations

from datetime import timedelta

from trendai.config import Settings
from trendai.models import Cluster
from trendai.scoring import (
    freshness_score,
    score_cluster,
    source_overall,
)
from tests.conftest import NOW, hours_ago, make_item


def scoring_settings():
    return Settings.from_dict({}).scoring


def cluster_of(items):
    return Cluster(
        id="cl_score",
        label=items[0].title,
        first_seen_at=min(item.published_at for item in items),
        last_seen_at=max(item.published_at for item in items),
        items=items,
    )


def test_freshness_decays() -> None:
    fresh = freshness_score(NOW, NOW, half_life_hours=12)
    half = freshness_score(NOW - timedelta(hours=12), NOW, half_life_hours=12)
    day = freshness_score(NOW - timedelta(hours=24), NOW, half_life_hours=12)
    assert fresh == 100.0
    assert 36.0 < half < 37.0
    assert 13.0 < day < 14.0


def test_source_overall_weighting() -> None:
    from trendai.models import SourceConfig

    source = SourceConfig(
        id="s",
        name="S",
        connector="rss",
        trust=90,
        freshness=90,
        operational=90,
        coverage=90,
        independence=90,
    )
    assert source_overall(source) == 90.0


def test_social_only_confidence_is_capped() -> None:
    items = [
        make_item(
            item_id="r1",
            source_id="reddit",
            source_type="social_reddit",
            source_tier=3,
            source_score=95,
            kind="reddit_post",
        ),
        make_item(
            item_id="r2",
            source_id="reddit2",
            source_type="social_reddit",
            source_tier=3,
            source_score=95,
            kind="reddit_post",
            title="Senate budget bill clears late-night vote",
        ),
    ]
    cluster = score_cluster(cluster_of(items), NOW, scoring_settings())
    assert cluster.confidence_score <= 55.0


def test_x_only_trend_is_capped() -> None:
    items = [
        make_item(
            item_id=f"x{i}",
            source_id=f"x{i}",
            source_type="social_x",
            source_tier=3,
            source_score=70,
            kind="x_post",
            title=f"Senate budget bill clears late-night vote angle {i}",
            engagement={"likes": 50_000, "reposts": 20_000, "views": 2_000_000},
        )
        for i in range(4)
    ]
    cluster = score_cluster(cluster_of(items), NOW, scoring_settings())
    assert cluster.trend_score == 60.0


def test_official_plus_credible_outlet_reaches_90_confidence() -> None:
    items = [
        make_item(
            item_id="o1",
            source_id="gov",
            source_type="official",
            source_tier=1,
            source_score=60,
            title="Government announces ceasefire agreement",
            published_at=hours_ago(1),
        ),
        make_item(
            item_id="w1",
            source_id="wire",
            source_type="wire",
            source_tier=1,
            source_score=60,
            title="Ceasefire agreement announced by government",
            published_at=hours_ago(1),
        ),
    ]
    cluster = score_cluster(cluster_of(items), NOW, scoring_settings())
    assert cluster.confidence_score >= 90.0


def test_multi_source_corroboration_beats_single_source() -> None:
    single = score_cluster(
        cluster_of([make_item(item_id="a", source_id="a", source_score=80)]),
        NOW,
        scoring_settings(),
    )
    multi = score_cluster(
        cluster_of(
            [
                make_item(item_id="b", source_id="b", source_score=80),
                make_item(
                    item_id="c",
                    source_id="c",
                    source_score=80,
                    title="Senate passes budget bill after late night vote",
                ),
            ]
        ),
        NOW,
        scoring_settings(),
    )
    assert multi.confidence_score > single.confidence_score
