"""Azure DevOps: connector that pulls existing feedback work items."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from connectors.base import BaseConnector, RawRequest
from integrations.ado_client import ADOClient

logger = logging.getLogger(__name__)


class ADOConnector(BaseConnector):
    name = "ado"
    display_name = "Azure DevOps"

    def __init__(self, cfg: dict):
        self._lookback_days = cfg.get("lookback_days", 7)
        self._project = cfg["project"]
        areas = cfg.get("area_paths") or cfg.get("area_path")
        if isinstance(areas, str):
            areas = [areas]
        self._area_paths = areas or []
        self._client = ADOClient(
            organization=cfg["organization"],
            project=cfg["project"],
            pat_token=cfg["pat_token"],
        )

    async def fetch(self) -> list[RawRequest]:
        since = datetime.now(timezone.utc) - timedelta(days=self._lookback_days)
        since_str = since.strftime("%Y-%m-%d")
        if self._area_paths:
            ors = " OR ".join(f"[System.AreaPath] UNDER '{a}'" for a in self._area_paths)
            area_clause = f"AND ({ors})"
        else:
            area_clause = ""
        wiql = f"""
            SELECT [System.Id], [System.Title], [System.Description]
            FROM WorkItems
            WHERE [System.CreatedDate] >= '{since_str}'
              AND [System.TeamProject] = '{self._project}'
              {area_clause}
            ORDER BY [System.CreatedDate] DESC
        """
        try:
            items = await self._client.wiql_query(wiql)
        except Exception as exc:
            logger.error("[ado] fetch failed: %s", exc)
            return []

        results = []
        for item in items:
            fields = item.get("fields", {})
            title = fields.get("System.Title", "")
            desc = fields.get("System.Description", "") or ""
            text = f"{title}. {desc}".strip()
            if not text:
                continue
            results.append(RawRequest(
                source=self.name,
                source_id=str(item["id"]),
                text=text,
                created_at=_parse_dt(fields.get("System.CreatedDate")),
                metadata={"work_item_type": fields.get("System.WorkItemType")},
            ))
        logger.info("[ado] fetched %d items", len(results))
        return results


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
