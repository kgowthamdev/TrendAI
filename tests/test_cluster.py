from __future__ import annotations

from trendai.cluster import assign_clusters, near_duplicate_mask, prune_old_clusters
from tests.conftest import NOW, cluster_row, hours_ago, make_item


def test_similar_titles_cluster_together() -> None:
    a = make_item(
        item_id="a",
        source_id="a",
        title="Senate passes budget bill after late-night vote",
        published_at=hours_ago(2),
    )
    b = make_item(
        item_id="b",
        source_id="b",
        title="Senate passes budget bill after late night vote",
        published_at=hours_ago(1),
    )
    c = make_item(
        item_id="c",
        source_id="c",
        title="New deep-sea shark species discovered near Hawaii",
        published_at=hours_ago(1),
    )
    clusters = assign_clusters([a, b, c], [], NOW)
    assert len(clusters) == 2
    sizes = sorted(len(cluster.items) for cluster in clusters)
    assert sizes == [1, 2]


def test_similar_headlines_with_different_summaries_cluster_together() -> None:
    a = make_item(
        item_id="a",
        source_id="a",
        title="Schumer to retire in 2028 after a long career",
        summary="The Democratic leader told the New York Times he would pass the torch.",
        published_at=hours_ago(2),
    )
    b = make_item(
        item_id="b",
        source_id="b",
        title="Chuck Schumer will retire in 2028, ending his career",
        summary="His announcement followed pressure from colleagues in the Senate.",
        published_at=hours_ago(1),
    )
    c = make_item(
        item_id="c",
        source_id="c",
        title="New deep-sea shark species discovered near Hawaii",
        summary="Researchers described the find in a marine biology journal.",
        published_at=hours_ago(1),
    )
    clusters = assign_clusters([a, b, c], [], NOW)
    sizes = sorted(len(cluster.items) for cluster in clusters)
    assert sizes == [1, 2]


def test_existing_item_keeps_its_cluster() -> None:
    a = make_item(item_id="a", source_id="a", published_at=hours_ago(2))
    first = assign_clusters([a], [], NOW)
    assert len(first) == 1
    cluster_id = first[0].id

    b = make_item(
        item_id="b",
        source_id="b",
        title="Completely different story about a local election recount",
        published_at=hours_ago(1),
    )
    a_again = make_item(
        item_id="a",
        source_id="a",
        published_at=hours_ago(2),
        cluster_id=cluster_id,
    )
    clusters = assign_clusters(
        [a_again, b],
        [cluster_row(first[0])],
        NOW,
        new_item_ids={"b"},
    )
    by_id = {cluster.id: cluster for cluster in clusters}
    assert cluster_id in by_id
    assert [item.id for item in by_id[cluster_id].items] == ["a"]
    assert any(item.id == "b" for cluster in clusters for item in cluster.items)


def test_run_count_increments_only_for_new_items() -> None:
    a = make_item(item_id="a", source_id="a", published_at=hours_ago(2))
    first = assign_clusters([a], [], NOW)
    cluster = first[0]
    assert cluster.run_count == 1

    b = make_item(
        item_id="b",
        source_id="b",
        title="Senate passes budget bill after late night vote",
        published_at=hours_ago(1),
    )
    a_again = make_item(
        item_id="a",
        source_id="a",
        published_at=hours_ago(2),
        cluster_id=cluster.id,
    )
    second = assign_clusters(
        [a_again, b],
        [cluster_row(cluster)],
        NOW,
        new_item_ids={"b"},
    )
    assert second[0].run_count == 2

    third = assign_clusters(
        [
            make_item(
                item_id="a",
                source_id="a",
                published_at=hours_ago(2),
                cluster_id=cluster.id,
            )
        ],
        [cluster_row(second[0])],
        NOW,
        new_item_ids=set(),
    )
    assert third[0].run_count == 2


def test_prune_old_clusters() -> None:
    fresh = assign_clusters(
        [make_item(item_id="fresh", published_at=hours_ago(1))], [], NOW
    )[0]
    old = assign_clusters(
        [make_item(item_id="old", published_at=hours_ago(100))], [], NOW
    )[0]
    kept = prune_old_clusters([fresh, old], NOW, hours=72)
    assert [cluster.id for cluster in kept] == [fresh.id]


def test_near_duplicate_mask() -> None:
    mask = near_duplicate_mask(
        [
            "Senate passes budget bill after late-night vote",
            "Senate passes budget bill after late night vote",
            "New deep-sea shark species discovered near Hawaii",
        ]
    )
    assert mask == [True, False, True]
