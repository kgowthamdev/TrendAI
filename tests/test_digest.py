from __future__ import annotations

from trendai.digest import render_markdown, select_clusters
from tests.conftest import make_cluster, make_item


def test_select_clusters_respects_maximum() -> None:
    clusters = [
        make_cluster(
            cluster_id=f"cl_{i}",
            label=f"topic{i} subject{i} event{i}",
            priority_score=100 - i,
        )
        for i in range(100)
    ]
    selected = select_clusters(clusters, min_items=30, max_items=80, dedupe=False)
    assert len(selected) == 80
    assert selected == sorted(selected, key=lambda cluster: cluster.priority_score, reverse=True)


def test_select_clusters_returns_all_when_content_is_low() -> None:
    clusters = [
        make_cluster(
            cluster_id=f"cl_{i}",
            label=f"topic{i} subject{i} event{i} angle{i}",
        )
        for i in range(12)
    ]
    selected = select_clusters(clusters, min_items=30, max_items=80, dedupe=False)
    assert len(selected) == 12


def test_select_clusters_drops_near_duplicate_headlines() -> None:
    first = make_cluster(
        cluster_id="dup_1",
        label="Senate passes budget bill after late-night vote",
        priority_score=90,
    )
    second = make_cluster(
        cluster_id="dup_2",
        label="Senate passes budget bill after late night vote",
        priority_score=80,
    )
    unique = make_cluster(
        cluster_id="unique",
        label="Shark attack closes a beach in eastern Australia",
        priority_score=70,
    )
    selected = select_clusters([first, second, unique], min_items=30, max_items=80)
    assert {cluster.id for cluster in selected} == {"dup_1", "unique"}


def test_select_clusters_reserves_space_for_trending() -> None:
    latest_only = [
        make_cluster(
            cluster_id=f"latest_{i}",
            label=f"alpha{i} beta{i} gamma{i}",
            priority_score=100 - i,
            latest_score=80,
            trend_score=20,
        )
        for i in range(80)
    ]
    trending = [
        make_cluster(
            cluster_id=f"trend_{i}",
            priority_score=10 - i,
            latest_score=20,
            trend_score=80,
            items=[
                make_item(
                    item_id=f"t{i}",
                    source_id=f"src{i}",
                    title=f"delta{i} epsilon{i} zeta{i}",
                )
            ],
        )
        for i in range(30)
    ]
    selected = select_clusters(latest_only + trending, min_items=30, max_items=80, dedupe=False)
    assert len(selected) == 80
    assert sum(1 for cluster in selected if cluster.is_trending) >= 24


def test_select_clusters_reserves_tamil_focus() -> None:
    national = [
        make_cluster(
            cluster_id=f"national_{i}",
            label=f"National story {i} about parliament",
            priority_score=95 - i * 0.1,
        )
        for i in range(60)
    ]
    tamil = [
        make_cluster(
            cluster_id=f"tamil_{i}",
            label=f"Tamil Nadu DMK story {i}",
            priority_score=70 - i * 0.1,
        )
        for i in range(40)
    ]
    selected = select_clusters(
        national + tamil,
        min_items=30,
        max_items=80,
        dedupe=False,
        focus_keywords=["tamil nadu", "dmk"],
        focus_min_share=0.50,
        focus_max_share=0.75,
    )
    assert len(selected) == 80
    assert sum(1 for cluster in selected if "tamil" in cluster.label.lower()) >= 40


def test_render_markdown_contains_scores_and_sources() -> None:
    cluster = make_cluster(
        cluster_id="cl_render",
        items=[
            make_item(item_id="i1", source_id="bbc", source_score=88),
        ],
        label="Senate passes budget bill",
        priority_score=77.5,
        confidence_score=83.0,
        latest_score=90.0,
        trend_score=40.0,
        relevance_score=70.0,
    )
    cluster.category = "latest"
    payload = {
        "date": "2026-12-06",
        "generated_at": "2026-12-06T12:00:00Z",
        "niche": "politics",
        "counts": {"total": 1, "latest": 1, "trending": 0, "both": 0},
        "limits": {"min": 30, "max": 80},
        "updates": [
            {
                "rank": 1,
                "title": cluster.label,
                "summary": "Summary text.",
                "category": "latest",
                "priority": 77.5,
                "confidence": 83.0,
                "freshness": 90.0,
                "trend": 40.0,
                "relevance": 70.0,
                "sources": [
                    {"id": "bbc", "name": "BBC", "type": "outlet", "tier": 2, "score": 88.0, "url": "https://example.com"}
                ],
                "url": "https://example.com",
                "published_at": "2026-12-06T10:00:00Z",
                "item_count": 1,
                "source_count": 1,
                "why": ["high source confidence"],
            }
        ],
    }
    markdown = render_markdown(payload)
    assert "# TrendAI Source Digest" in markdown
    assert "Senate passes budget bill" in markdown
    assert "**Priority:** 77.5" in markdown
    assert "BBC (88)" in markdown
