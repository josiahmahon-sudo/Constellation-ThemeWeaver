"""Fetch Teams channel messages and summarize per channel with Claude."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an executive assistant helping a product manager stay on top of team conversations.
Write a concise digest (3-5 sentences) of the key discussions, decisions, and action items from the messages below.
Lead with what matters most to the PM. If there are open questions or things that need the PM's attention, call them out explicitly at the end.
Plain prose only — no bullet points, no headers."""


async def process_teams(
    ai_client: anthropic.AsyncAnthropic,
    model: str,
    graph_cfg: dict,
) -> list[dict]:
    """Fetch Teams messages and return list of summary dicts for save_teams_summaries()."""
    from integrations.graph_client import GraphClient

    channels = graph_cfg.get("teams_channels", [])
    if not channels:
        return []

    graph = GraphClient(
        tenant_id=graph_cfg["tenant_id"],
        client_id=graph_cfg["client_id"],
        client_secret=graph_cfg["client_secret"],
    )

    lookback_days = graph_cfg.get("teams_lookback_days", 7)
    since = datetime.now(timezone.utc) - timedelta(days=lookback_days)

    results = []
    for ch in channels:
        team_id = ch["team_id"]
        channel_id = ch["channel_id"]
        display_name = ch.get("display_name", channel_id)

        try:
            messages = await graph.get_all_pages(
                f"/teams/{team_id}/channels/{channel_id}/messages",
                params={"$top": "50"},
            )
        except Exception as exc:
            logger.error("[teams:%s] fetch failed: %s", display_name, exc)
            continue

        # Filter to lookback window and skip system messages
        recent = [
            m for m in messages
            if m.get("messageType") == "message"
            and _parse_dt(m.get("createdDateTime", "")) is not None
            and _parse_dt(m.get("createdDateTime", "")) >= since
        ]

        if not recent:
            results.append({
                "channel_display_name": display_name,
                "summary": "No messages in this period.",
                "message_count": 0,
                "period_start": since,
                "period_end": datetime.now(timezone.utc),
            })
            continue

        summary = await _summarize_channel(ai_client, model, display_name, recent)
        dates = [_parse_dt(m.get("createdDateTime", "")) for m in recent if _parse_dt(m.get("createdDateTime", ""))]

        results.append({
            "channel_display_name": display_name,
            "summary": summary,
            "message_count": len(recent),
            "period_start": min(dates) if dates else since,
            "period_end": max(dates) if dates else datetime.now(timezone.utc),
        })

    logger.info("Processed %d Teams channel summaries", len(results))
    return results


async def _summarize_channel(
    client: anthropic.AsyncAnthropic,
    model: str,
    channel_name: str,
    messages: list[dict],
) -> str:
    text_lines = []
    for m in messages[:100]:
        author = m.get("from", {}).get("user", {}).get("displayName", "Unknown")
        body = m.get("body", {}).get("content", "").strip()
        # Strip HTML tags
        import re
        body = re.sub(r"<[^>]+>", " ", body)
        body = re.sub(r"\s+", " ", body).strip()
        if body:
            ts = m.get("createdDateTime", "")[:10]
            text_lines.append(f"[{ts}] {author}: {body[:200]}")

    if not text_lines:
        return "No readable messages in this period."

    user_msg = f"Channel: {channel_name}\n\nMessages:\n" + "\n".join(text_lines)

    try:
        response = await client.messages.create(
            model=model,
            max_tokens=512,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        return response.content[0].text.strip()
    except Exception as exc:
        logger.error("Teams summarization failed for %s: %s", channel_name, exc)
        return f"Could not summarize ({len(messages)} messages)."


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    except Exception:
        return None
