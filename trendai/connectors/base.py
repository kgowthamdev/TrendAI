from __future__ import annotations

from ..config import Settings
from ..models import Item, SourceConfig


class ConnectorError(RuntimeError):
    pass


class BaseConnector:
    name = "base"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        raise NotImplementedError
