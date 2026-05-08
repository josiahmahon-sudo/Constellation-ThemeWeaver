"""Microsoft Graph: Teams channel messages connector."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from connectors.base import BaseConnector, RawRequest
from integrations.graph_client import GraphClient

logger = logging.getLogger(__name__)


class TeamsConnector(BaseConnector):
    name = "teams"
    display_name = "Microsoft Teams"

    def __init__(self, cfg: dict):
        self._channels = cfg.get("teams_channels", [])
        self._graph = GraphClient(
            tenant_id=cfg["tenant_id"],
            client_id=cfg["client_id"],
            client_secret=cfg["client_secret"],
        )

    async def fetch(self) -> list[RawRequest]:
        results: list[RawRequest] = []
        for ch in self._channels:
            team_id = ch["team_id"]
            channel_id = ch["channel_id"]
            display = ch.get("display_name", channel_id)
            try:
                messages = await self._graph.get_all_pages(
                    f"/teams/{team_id}/channels/{channel_id}/messages",
                    params={"$top": "50"},
                )
            except Exception as exc:
                logger.error("[teams:%s] fetch failed: %s", display, exc)
                continue

            for msg in messages:
                body = msg.get("body", {}).get("content", "").strip()
                if not body or msg.get("messageType") != "message":
                    continue
                results.append(RawRequest(
                    source=self.name,
                    source_id=msg["id"],
                    text=body,
                    author=msg.get("from", {}).get("user", {}).get("displayName"),
                    created_at=_parse_dt(msg.get("createdDateTime")),
                    metadata={"channel": display},
                ))

        logger.info("[teams] fetched %d messages", len(results))
        return results


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
