from __future__ import annotations

import pytest

from trendai import pipeline
from trendai.config import Settings
from trendai.db import Database
from trendai.models import Item, SourceConfig
from tests.conftest import NOW, make_item


class FakeConnector:
    calls = 0
    items: list[Item] = []

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        FakeConnector.calls += 1
        return [item for item in FakeConnector.items]


@pytest.fixture()
def settings(tmp_path):
    return Settings.from_dict(
        {
            "database_path": str(tmp_path / "trendai.sqlite3"),
            "digest_dir": str(tmp_path / "digests"),
            "max_workers": 2,
            "budgets": {"fake": {"daily_runs": 10, "daily_items": 100}},
        }
    )


def source(min_interval: int = 0) -> SourceConfig:
    return SourceConfig(
        id="fake-source",
        name="Fake Source",
        connector="fake",
        type="outlet",
        tier=2,
        trust=80,
        min_interval_minutes=min_interval,
    )


def install_fake(monkeypatch: pytest.MonkeyPatch, items: list[Item]) -> None:
    FakeConnector.calls = 0
    FakeConnector.items = items
    monkeypatch.setattr(pipeline, "get_connector", lambda name: FakeConnector())


def test_collect_stores_items_and_clusters(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    item = make_item(
        item_id="i1",
        source_id="fake-source",
        title="Senate passes budget bill after late-night vote",
        published_at=NOW,
    )
    install_fake(monkeypatch, [item])
    stats = pipeline.collect(settings, [source()])

    assert stats["new_items"] == 1
    assert stats["clusters"] == 1

    db = Database(settings.database_path)
    stored = db.get_items_since(hours=1)
    clusters = db.get_clusters_with_items(hours=1)
    db.close()
    assert len(stored) == 1
    assert stored[0].title == item.title
    assert len(clusters) == 1


def test_collect_tags_tamil_items(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    item = make_item(
        item_id="ta1",
        source_id="fake-source",
        title="தமிழ்நாடு சட்டமன்றத் தேர்தல் அறிவிப்பு",
        published_at=NOW,
    )
    install_fake(monkeypatch, [item])
    pipeline.collect(settings, [source()])

    db = Database(settings.database_path)
    stored = db.get_items_since(hours=1)
    db.close()
    assert stored[0].language == "ta"


def test_collect_does_not_recount_known_items(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    item = make_item(
        item_id="i1",
        source_id="fake-source",
        title="Senate passes budget bill after late-night vote",
        published_at=NOW,
    )
    install_fake(monkeypatch, [item])
    pipeline.collect(settings, [source()])
    second = pipeline.collect(settings, [source()])

    assert second["new_items"] == 0
    assert second["known_items_seen"] == 1

    db = Database(settings.database_path)
    cluster = db.get_clusters_with_items(hours=1)[0]
    db.close()
    assert cluster.run_count == 1


def test_first_seen_at_is_preserved(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    item = make_item(
        item_id="i1",
        source_id="fake-source",
        title="Senate passes budget bill after late-night vote",
        published_at=NOW,
    )
    install_fake(monkeypatch, [item])
    pipeline.collect(settings, [source()])

    db = Database(settings.database_path)
    before = db.get_items_since(hours=1)[0].first_seen_at
    db.close()

    pipeline.collect(settings, [source()])
    db = Database(settings.database_path)
    after = db.get_items_since(hours=1)[0].first_seen_at
    db.close()

    assert after == before


def test_provider_budget_skips_source(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    settings.budgets["fake"] = {"daily_runs": 1, "daily_items": 100}
    install_fake(
        monkeypatch,
        [make_item(item_id="i1", source_id="fake-source", published_at=NOW)],
    )
    first = pipeline.collect(settings, [source()])
    second = pipeline.collect(settings, [source()])

    assert first["sources_attempted"] == 1
    assert second["sources_attempted"] == 0
    assert second["sources_skipped"][0]["reason"] == "provider daily run budget"
    assert FakeConnector.calls == 1


def test_min_interval_skips_source(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    install_fake(
        monkeypatch,
        [make_item(item_id="i1", source_id="fake-source", published_at=NOW)],
    )
    first = pipeline.collect(settings, [source(min_interval=60)])
    second = pipeline.collect(settings, [source(min_interval=60)])

    assert first["sources_attempted"] == 1
    assert second["sources_attempted"] == 0
    assert second["sources_skipped"][0]["reason"].startswith("interval")
    assert FakeConnector.calls == 1


def test_force_bypasses_min_interval(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    install_fake(
        monkeypatch,
        [make_item(item_id="i1", source_id="fake-source", published_at=NOW)],
    )
    pipeline.collect(settings, [source(min_interval=60)])
    second = pipeline.collect(settings, [source(min_interval=60)], force=True)
    assert second["sources_attempted"] == 1
