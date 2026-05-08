"""Microsoft Graph: Outlook mailbox connector."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from connectors.base import BaseConnector, RawRequest
from integrations.graph_client import GraphClient

logger = logging.getLogger(__name__)


class OutlookConnector(BaseConnector):
    name = "outlook"
    display_name = "Email / Outlook"

    def __init__(self, cfg: dict):
        self._mailbox = cfg["outlook_mailbox"]
        self._lookback_days = cfg.get("outlook_lookback_days", 7)
        self._graph = GraphClient(
            tenant_id=cfg["tenant_id"],
            client_id=cfg["client_id"],
            client_secret=cfg["client_secret"],
        )

    async def fetch(self) -> list[RawRequest]:
        since = datetime.now(timezone.utc) - timedelta(days=self._lookback_days)
        since_str = since.strftime("%Y-%m-%dT%H:%M:%SZ")
        filter_q = f"receivedDateTime ge {since_str}"
        select = "id,subject,bodyPreview,from,receivedDateTime"

        try:
            items = await self._graph.get_all_pages(
                f"/users/{self._mailbox}/messages",
                params={"$filter": filter_q, "$select": select, "$top": "50"},
            )
        except Exception as exc:
            logger.error("[outlook] fetch failed: %s", exc)
            return []

        results = []
        for msg in items:
            text = f"{msg.get('subject', '')}. {msg.get('bodyPreview', '')}".strip()
            if not text:
                continue
            results.append(RawRequest(
                source=self.name,
                source_id=msg["id"],
                text=text,
                author=msg.get("from", {}).get("emailAddress", {}).get("address"),
                created_at=_parse_dt(msg.get("receivedDateTime")),
            ))
        logger.info("[outlook] fetched %d emails", len(results))
        return results


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
