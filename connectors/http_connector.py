"""Generic HTTP connector — driven entirely by config.yaml entries."""
import logging
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from connectors.base import BaseConnector, RawRequest

logger = logging.getLogger(__name__)


def _get_nested(obj: Any, path: str) -> Any:
    """Resolve a dot-notation path like 'data.results' into obj['data']['results']."""
    for part in path.split("."):
        if isinstance(obj, dict):
            obj = obj.get(part)
        elif isinstance(obj, list):
            try:
                obj = obj[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
        if obj is None:
            return None
    return obj


def _parse_datetime(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        from dateutil import parser as dtparser
        return dtparser.parse(str(value))
    except Exception:
        return None


class HttpConnector(BaseConnector):
    def __init__(self, cfg: dict):
        self.name = cfg["name"]
        self.display_name = cfg.get("display_name", self.name)
        self._url = cfg["url"]
        self._method = cfg.get("method", "GET").upper()
        self._headers = cfg.get("headers", {})
        self._params = cfg.get("params", {})
        self._items_path = cfg.get("response_items_path", "")
        self._field_map = cfg.get("field_map", {})

    async def fetch(self) -> list[RawRequest]:
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.request(
                    self._method,
                    self._url,
                    headers=self._headers,
                    params=self._params if self._method == "GET" else None,
                    json=self._params if self._method == "POST" else None,
                )
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:
                logger.error("[%s] fetch failed: %s", self.name, exc)
                return []

        # Navigate to items array
        items = _get_nested(data, self._items_path) if self._items_path else data
        if not isinstance(items, list):
            logger.warning("[%s] expected list at '%s', got %s",
                           self.name, self._items_path, type(items))
            return []

        results: list[RawRequest] = []
        fm = self._field_map

        for item in items:
            text = str(item.get(fm.get("text", "text"), "")).strip()
            source_id = str(item.get(fm.get("source_id", "id"), ""))
            if not text or not source_id:
                continue

            results.append(RawRequest(
                source=self.name,
                source_id=source_id,
                text=text,
                author=item.get(fm.get("author", "author")),
                created_at=_parse_datetime(item.get(fm.get("created_at", "created_at"))),
                votes=int(item.get(fm.get("votes", "votes"), 0) or 0),
                metadata={"raw": item},
            ))

        logger.info("[%s] fetched %d items", self.name, len(results))
        return results
