from __future__ import annotations

from trendai.db import Database
from tests.conftest import make_cluster


def test_save_digest_is_idempotent(tmp_path) -> None:
    db = Database(tmp_path / "trendai.sqlite3")
    db.init_schema()

    first = make_cluster(cluster_id="cl_a", priority_score=90)
    second = make_cluster(cluster_id="cl_b", priority_score=80)
    db.save_digest("2026-12-06", [first, second])

    rows = db.conn.execute(
        "SELECT cluster_id, rank FROM digest_items WHERE digest_date = ? ORDER BY rank",
        ("2026-12-06",),
    ).fetchall()
    assert [(row["cluster_id"], row["rank"]) for row in rows] == [("cl_a", 1), ("cl_b", 2)]

    db.save_digest("2026-12-06", [second])
    rows = db.conn.execute(
        "SELECT cluster_id FROM digest_items WHERE digest_date = ?",
        ("2026-12-06",),
    ).fetchall()
    assert [row["cluster_id"] for row in rows] == ["cl_b"]
    db.close()


def test_stats_reports_digest_items(tmp_path) -> None:
    db = Database(tmp_path / "trendai.sqlite3")
    db.init_schema()
    db.save_digest("2026-12-06", [make_cluster(cluster_id="cl_a")])

    assert db.stats()["digest_items"] == 1
    db.close()
