from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timedelta
from typing import Iterable

from .models import Cluster, Item
from .text import (
    normalize_title,
    overlap_count,
    parse_datetime,
    stable_id,
    token_set,
    usable_summary,
)

DEFAULT_SIMILARITY = 0.32
DEFAULT_MIN_OVERLAP = 2
TITLE_WEIGHT = 3.0
CLUSTER_WINDOW_HOURS = 72


def _cluster_from_existing(row: dict) -> Cluster:
    return Cluster(
        id=str(row["id"]),
        label=str(row.get("label") or ""),
        first_seen_at=parse_datetime(row.get("first_seen_at")),
        last_seen_at=parse_datetime(row.get("last_seen_at")),
        run_count=int(row.get("run_count") or 1),
    )


def _stem(token: str) -> str:
    """Crude stemming so execute/executed/execution share a token."""
    return token[:6] if len(token) > 6 else token


def _tokens(value: str) -> set[str]:
    return {_stem(token) for token in token_set(value)}


def _item_tokens(item: Item) -> set[str]:
    return _tokens(f"{item.title} {item.summary[:240]}")


def _item_title_tokens(item: Item) -> set[str]:
    return _tokens(item.title)


def _item_vector(
    item: Item, idf: dict[str, float], title_boost: float = TITLE_WEIGHT
) -> dict[str, float]:
    """TF-IDF vector that weights headline tokens above summary tokens.

    Summaries are useful for corroboration, but they are long and differ a lot
    between outlets. Without a boost, two reports of the same event can look
    unrelated once their summaries are folded in.
    """
    title_tokens = _item_title_tokens(item)
    return {
        token: idf.get(token, 1.0) * (title_boost if token in title_tokens else 1.0)
        for token in _item_tokens(item)
    }


def _idf(documents: list[set[str]]) -> dict[str, float]:
    total = len(documents)
    frequency: Counter[str] = Counter()
    for document in documents:
        frequency.update(document)
    return {
        token: math.log((total + 1) / (count + 1)) + 1.0
        for token, count in frequency.items()
    }


def _vector(tokens: set[str], idf: dict[str, float]) -> dict[str, float]:
    return {token: idf.get(token, 1.0) for token in tokens}


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    shared = left.keys() & right.keys()
    if not shared:
        return 0.0
    dot = sum(left[token] * right[token] for token in shared)
    norm_left = math.sqrt(sum(value * value for value in left.values()))
    norm_right = math.sqrt(sum(value * value for value in right.values()))
    if not norm_left or not norm_right:
        return 0.0
    return dot / (norm_left * norm_right)


def assign_clusters(
    items: Iterable[Item],
    existing_clusters: Iterable[dict],
    now: datetime,
    new_item_ids: set[str] | None = None,
    similarity_threshold: float = DEFAULT_SIMILARITY,
    min_overlap: int = DEFAULT_MIN_OVERLAP,
) -> list[Cluster]:
    """Group items into story clusters.

    Existing items keep their stored cluster_id. New items are matched against
    existing clusters using TF-IDF weighted cosine similarity over title and
    the first part of the summary. Rare shared tokens count more than generic
    ones, which avoids merging unrelated stories that merely mention the same
    institution. This is intentionally lightweight and can be replaced by an
    embedding clusterer later without changing the storage model.
    """
    new_item_ids = new_item_ids or set()
    clusters: dict[str, Cluster] = {}
    for row in existing_clusters:
        cluster = _cluster_from_existing(row)
        clusters[cluster.id] = cluster

    ordered_items = sorted(items, key=lambda item: item.published_at)
    assigned: set[str] = set()

    # First pass: existing items keep their known cluster.
    for item in ordered_items:
        if item.cluster_id and item.cluster_id in clusters:
            clusters[item.cluster_id].items.append(item)
            assigned.add(item.id)

    # Build corpus-wide IDF weights so shared rare tokens dominate. Headline
    # tokens are then boosted so the same story does not split just because
    # outlets wrote different summaries.
    documents = [_item_tokens(item) for item in ordered_items]
    idf = _idf(documents)
    token_by_item = {item.id: document for item, document in zip(ordered_items, documents)}
    vector_by_item = {
        item.id: _item_vector(item, idf)
        for item in ordered_items
    }

    # Keep each member's own vector. Matching against individual members
    # avoids the "chaining" problem where a cluster accumulates tokens from
    # unrelated stories and then attracts everything that shares one of them.
    cluster_members: dict[str, list[tuple[set[str], dict[str, float]]]] = {}
    cluster_labels: dict[str, str] = {}
    for cluster_id, cluster in clusters.items():
        members: list[tuple[set[str], dict[str, float]]] = []
        for item in cluster.items:
            itokens = token_by_item.get(item.id, set())
            if itokens:
                members.append((itokens, vector_by_item.get(item.id, {})))
        cluster_members[cluster_id] = members
        cluster_labels[cluster_id] = normalize_title(cluster.label)

    new_cluster_ids: set[str] = set()

    # Second pass: assign new/unclustered items.
    for item in ordered_items:
        if item.id in assigned:
            continue

        itokens = token_by_item.get(item.id, set())
        ivec = vector_by_item.get(item.id, {})
        normalized = normalize_title(item.title)
        best_id = ""
        best_score = 0.0

        for cluster_id in clusters:
            if not itokens:
                break
            if cluster_labels.get(cluster_id) == normalized:
                best_id = cluster_id
                best_score = 1.0
                break
            for member_tokens, member_vector in cluster_members.get(cluster_id, []):
                if overlap_count(itokens, member_tokens) < min_overlap:
                    continue
                score = _cosine(ivec, member_vector)
                if score >= similarity_threshold and score > best_score:
                    best_id = cluster_id
                    best_score = score

        if best_id:
            clusters[best_id].items.append(item)
            item.cluster_id = best_id
            cluster_members[best_id].append((itokens, ivec))
            assigned.add(item.id)
            continue

        # Create a new cluster. The first item defines its id and label.
        cluster_id = f"cl_{stable_id(item.id, normalized[:80])}"
        cluster = Cluster(
            id=cluster_id,
            label=item.title,
            first_seen_at=item.published_at,
            last_seen_at=item.published_at,
            run_count=1,
            items=[item],
        )
        clusters[cluster_id] = cluster
        cluster_members[cluster_id] = [(itokens, ivec)]
        cluster_labels[cluster_id] = normalized
        new_cluster_ids.add(cluster_id)
        item.cluster_id = cluster_id
        assigned.add(item.id)

    # Update cluster metadata. run_count only increments when the cluster
    # receives at least one genuinely new item in this collection run.
    for cluster in clusters.values():
        if not cluster.items:
            continue
        cluster.items.sort(key=lambda item: item.published_at, reverse=True)
        first_times = [cluster.first_seen_at] + [item.published_at for item in cluster.items]
        last_times = [cluster.last_seen_at] + [item.published_at for item in cluster.items]
        cluster.first_seen_at = min(first_times)
        cluster.last_seen_at = max(last_times)
        if cluster.id in new_cluster_ids:
            cluster.run_count = 1
        elif any(item.id in new_item_ids for item in cluster.items):
            cluster.run_count = max(1, cluster.run_count) + 1
        cluster.item_count = len(cluster.items)
        cluster.source_ids = sorted({item.source_id for item in cluster.items})
        cluster.source_count = len(cluster.source_ids)
        cluster.source_types = sorted({item.source_type for item in cluster.items})
        cluster.label = _best_label(cluster.items)
        cluster.summary = _best_summary(cluster.items)

    return [cluster for cluster in clusters.values() if cluster.items]


def _best_label(items: list[Item]) -> str:
    # Use the most trustworthy and most recent headline. Picking the oldest
    # item lets a stale video or live blog label an otherwise fresh story.
    ordered = sorted(
        items,
        key=lambda item: (item.source_score, item.published_at),
        reverse=True,
    )
    return ordered[0].title if ordered else ""


def _best_summary(items: list[Item]) -> str:
    candidates = [item for item in items if usable_summary(item.summary)]
    if not candidates:
        return ""
    # Prefer trustworthy sources, then the most complete summary within that
    # trust band. This avoids a one-line wire blurb when a nearly-equal source
    # has a fuller account.
    top_score = max(item.source_score for item in candidates)
    trusted = [item for item in candidates if item.source_score >= top_score - 5.0]
    trusted.sort(key=lambda item: (len(item.summary), item.source_score), reverse=True)
    return trusted[0].summary


def prune_old_clusters(
    clusters: Iterable[Cluster], now: datetime, hours: int = CLUSTER_WINDOW_HOURS
) -> list[Cluster]:
    cutoff = now - timedelta(hours=hours)
    return [cluster for cluster in clusters if cluster.last_seen_at >= cutoff]


def near_duplicate_mask(
    texts: list[str],
    *,
    threshold: float = 0.55,
    min_shared: int = 2,
) -> list[bool]:
    """Return a keep-mask for near-duplicate texts, preserving input order.

    Used at digest time to drop clusters that are effectively the same headline
    but were stored separately (for example, identical Google News and outlet
    entries). The threshold is intentionally high: this removes obvious
    repeats without collapsing different angles of the same event.
    """
    documents = [_tokens(text) for text in texts]
    idf = _idf(documents)
    kept_docs: list[set[str]] = []
    kept_vectors: list[dict[str, float]] = []
    keep: list[bool] = []

    for document in documents:
        vector = _vector(document, idf)
        duplicate = any(
            overlap_count(document, chosen_doc) >= min_shared
            and _cosine(vector, chosen_vector) >= threshold
            for chosen_doc, chosen_vector in zip(kept_docs, kept_vectors)
        )
        keep.append(not duplicate)
        if not duplicate:
            kept_docs.append(document)
            kept_vectors.append(vector)
    return keep
