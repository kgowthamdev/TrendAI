from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import SourceConfig

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS_PATH = ROOT / "config" / "settings.json"
DEFAULT_SOURCES_PATH = ROOT / "config" / "sources.json"


DEFAULT_SETTINGS: dict[str, Any] = {
    "database_path": "data/trendai.sqlite3",
    "digest_dir": "data/digests",
    "request_timeout_seconds": 25,
    "max_workers": 8,
    "user_agent": "Mozilla/5.0 (compatible; TrendAI/0.1; +https://example.local)",
    "daily_min_updates": 30,
    "daily_max_updates": 80,
    "max_item_age_hours": 72,
    "niche": {
        "name": "politics",
        "keywords": [
            "election",
            "parliament",
            "congress",
            "senate",
            "court",
            "supreme court",
            "president",
            "prime minister",
            "minister",
            "bill",
            "vote",
            "campaign",
            "policy",
            "government",
            "opposition",
            "sanction",
            "war",
            "ceasefire",
            "diplomacy",
        ],
        "primary_keywords": [],
        "creator_keywords": [],
        "focus_min_share": 0.50,
        "focus_max_share": 0.75,
    },
    "scoring": {
        "freshness_half_life_hours": 12.0,
        "source_weights": {
            "trust": 0.45,
            "freshness": 0.20,
            "operational": 0.15,
            "coverage": 0.10,
            "independence": 0.10,
        },
        "cluster": {
            "confidence_source_weight": 1.0,
            "confidence_corroboration_step": 6.0,
            "evidence_bonus_official": 10.0,
            "evidence_bonus_wire": 6.0,
            "volume_base": 20.0,
            "volume_step": 15.0,
            "diversity_base": 20.0,
            "diversity_step": 20.0,
            "novelty_fresh_hours": 6.0,
            "persistence_step": 20.0,
        },
    },
    "providers": {
        "twscrape_db": "data/twscrape_accounts.db",
        "twexapi_key_env": "TWEXAPI_API_KEY",
    },
    "budgets": {
        "x_twscrape": {"daily_runs": 200, "daily_items": 3000},
        "x_twexapi": {"daily_runs": 20, "daily_items": 400},
        "reddit_arctic": {"daily_runs": 200, "daily_items": 3000},
        "reddit_praw": {"daily_runs": 200, "daily_items": 3000},
        "bluesky": {"daily_runs": 200, "daily_items": 3000},
        "rss": {"daily_runs": 800, "daily_items": 8000},
        "youtube": {"daily_runs": 200, "daily_items": 1000},
        "gdelt": {"daily_runs": 30, "daily_items": 300},
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_dotenv(path: Path | None = None) -> None:
    env_path = path or (ROOT / ".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass
class Settings:
    raw: dict[str, Any]
    database_path: Path
    digest_dir: Path
    request_timeout_seconds: int
    max_workers: int
    user_agent: str
    daily_min_updates: int
    daily_max_updates: int
    max_item_age_hours: int
    niche_name: str
    niche_keywords: list[str]
    niche_primary_keywords: list[str]
    niche_creator_keywords: list[str]
    niche_focus_min_share: float
    niche_focus_max_share: float
    scoring: dict[str, Any]
    providers: dict[str, Any]
    budgets: dict[str, dict[str, int]]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        merged = _deep_merge(DEFAULT_SETTINGS, data)
        niche = merged.get("niche", {})
        return cls(
            raw=merged,
            database_path=resolve_path(merged["database_path"]),
            digest_dir=resolve_path(merged["digest_dir"]),
            request_timeout_seconds=int(merged.get("request_timeout_seconds", 25)),
            max_workers=int(merged.get("max_workers", 8)),
            user_agent=str(merged.get("user_agent", DEFAULT_SETTINGS["user_agent"])),
            daily_min_updates=int(merged.get("daily_min_updates", 30)),
            daily_max_updates=int(merged.get("daily_max_updates", 80)),
            max_item_age_hours=int(merged.get("max_item_age_hours", 72)),
            niche_name=str(niche.get("name", "general")),
            niche_keywords=list(niche.get("keywords", [])),
            niche_primary_keywords=list(niche.get("primary_keywords", [])),
            niche_creator_keywords=list(niche.get("creator_keywords", [])),
            niche_focus_min_share=float(niche.get("focus_min_share", 0.50)),
            niche_focus_max_share=float(niche.get("focus_max_share", 0.75)),
            scoring=dict(merged.get("scoring", {})),
            providers=dict(merged.get("providers", {})),
            budgets={
                str(provider): {
                    "daily_runs": int(limits.get("daily_runs", 10**9)),
                    "daily_items": int(limits.get("daily_items", 10**9)),
                }
                for provider, limits in dict(merged.get("budgets", {})).items()
                if isinstance(limits, dict)
            },
        )


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = ROOT / path
    return path


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_settings(path: Path | None = None) -> Settings:
    load_dotenv()
    config_path = path or DEFAULT_SETTINGS_PATH
    data: dict[str, Any] = {}
    if config_path.exists():
        data = load_json(config_path)
    return Settings.from_dict(data)


def load_sources(path: Path | None = None) -> list[SourceConfig]:
    config_path = path or DEFAULT_SOURCES_PATH
    if not config_path.exists():
        raise FileNotFoundError(
            f"Sources config not found: {config_path}. Create config/sources.json first."
        )
    data = load_json(config_path)
    if isinstance(data, dict):
        raw_sources = data.get("sources", [])
    elif isinstance(data, list):
        raw_sources = data
    else:
        raise ValueError("config/sources.json must be a list or an object with a 'sources' list")

    sources: list[SourceConfig] = []
    seen: set[str] = set()
    for raw in raw_sources:
        source = SourceConfig(
            id=str(raw["id"]),
            name=str(raw.get("name", raw["id"])),
            connector=str(raw["connector"]),
            enabled=bool(raw.get("enabled", True)),
            type=str(raw.get("type", "outlet")),
            tier=int(raw.get("tier", 3)),
            trust=float(raw.get("trust", 50)),
            freshness=float(raw.get("freshness", 50)),
            operational=float(raw.get("operational", 50)),
            coverage=float(raw.get("coverage", 50)),
            independence=float(raw.get("independence", 50)),
            min_interval_minutes=int(raw.get("min_interval_minutes", 0)),
            tags=[str(tag) for tag in raw.get("tags", [])],
            params=dict(raw.get("params", {})),
        )
        if source.id in seen:
            raise ValueError(f"Duplicate source id: {source.id}")
        seen.add(source.id)
        sources.append(source)
    return sources


def ensure_dirs(settings: Settings) -> None:
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    settings.digest_dir.mkdir(parents=True, exist_ok=True)
    (ROOT / "data").mkdir(parents=True, exist_ok=True)
