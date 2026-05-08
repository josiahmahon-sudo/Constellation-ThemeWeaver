"""Aha! Ideas portal connector — fetches ideas with votes and comments."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from connectors.base import BaseConnector, RawRequest

logger = logging.getLogger(__name__)

AHA_BASE = "https://ope.aha.io/api/v1"


class AhaConnector(BaseConnector):
    name = "aha"
    display_name = "Aha! Ideas Portal"

    def __init__(self, cfg: dict):
        self._api_key = cfg["api_key"]
        self._lookback_days = cfg.get("lookback_days", 30)
        self._max_ideas = cfg.get("max_ideas", 200)
        self._include_comments = cfg.get("fetch_comments", True)
        self._headers = {"Authorization": f"Bearer {self._api_key}"}

    async def fetch(self) -> list[RawRequest]:
        # lookback_days=0 means fetch all ideas regardless of age
        if self._lookback_days and self._lookback_days > 0:
            since = datetime.now(timezone.utc) - timedelta(days=self._lookback_days)
            since_str = since.strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            since_str = None

        ideas = await self._fetch_all_ideas(since_str)
        if not ideas:
            logger.info("[aha] no ideas found in last %d days", self._lookback_days)
            return []

        results: list[RawRequest] = []
        async with httpx.AsyncClient(timeout=30, headers=self._headers) as client:
            for idea in ideas:
                # Fetch detail to get votes and comments_count (not in list response)
                detail = await self._fetch_detail(client, idea.get("reference_num") or str(idea["id"]))
                rr = await self._to_raw_request(client, detail or idea)
                if rr:
                    results.append(rr)

        logger.info("[aha] fetched %d ideas", len(results))
        return results

    async def _fetch_all_ideas(self, updated_since: Optional[str]) -> list[dict]:
        ideas = []
        page = 1
        async with httpx.AsyncClient(timeout=30, headers=self._headers) as client:
            while len(ideas) < self._max_ideas:
                params = {"per_page": 200, "page": page, "sort": "popular"}
                if updated_since:
                    params["updated_since"] = updated_since
                try:
                    resp = await client.get(
                        f"{AHA_BASE}/ideas",
                        params=params,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                except Exception as exc:
                    logger.error("[aha] fetch ideas page %d failed: %s", page, exc)
                    break

                batch = data.get("ideas", [])
                ideas.extend(batch)

                pagination = data.get("pagination", {})
                if page >= pagination.get("total_pages", 1):
                    break
                page += 1

        return ideas[:self._max_ideas]

    async def _fetch_detail(self, client: httpx.AsyncClient, idea_ref: str) -> Optional[dict]:
        try:
            resp = await client.get(f"{AHA_BASE}/ideas/{idea_ref}")
            resp.raise_for_status()
            return resp.json().get("idea")
        except Exception as exc:
            logger.debug("[aha] could not fetch detail for %s: %s", idea_ref, exc)
            return None

    async def _fetch_comments(self, client: httpx.AsyncClient, idea_id: str) -> list[str]:
        try:
            resp = await client.get(f"{AHA_BASE}/ideas/{idea_id}/idea_comments")
            resp.raise_for_status()
            comments = resp.json().get("idea_comments", [])
            texts = []
            for c in comments[:10]:  # cap at 10 comments per idea
                body = _strip_html(c.get("body", "")).strip()
                if body:
                    texts.append(body)
            return texts
        except Exception as exc:
            logger.debug("[aha] could not fetch comments for %s: %s", idea_id, exc)
            return []

    async def _to_raw_request(self, client: httpx.AsyncClient, idea: dict) -> Optional[RawRequest]:
        idea_id = str(idea.get("id") or idea.get("reference_num", ""))
        title = idea.get("name", "").strip()
        if not title or not idea_id:
            return None

        # Description
        desc_obj = idea.get("description") or {}
        description = _strip_html(desc_obj.get("body", "") if isinstance(desc_obj, dict) else "").strip()

        # Build rich text: title + description + comments
        parts = [title]
        if description and description != title:
            parts.append(description)

        if self._include_comments and idea.get("comments_count", 0) > 0:
            comment_texts = await self._fetch_comments(client, idea_id)
            if comment_texts:
                parts.append("User comments: " + " | ".join(comment_texts))

        full_text = "\n\n".join(parts)

        votes = idea.get("votes") or idea.get("endorsements_count") or 0
        created_at = _parse_dt(idea.get("created_at"))
        status = (idea.get("workflow_status") or {}).get("name", "")

        return RawRequest(
            source=self.name,
            source_id=idea_id,
            text=full_text,
            created_at=created_at,
            votes=int(votes),
            metadata={
                "reference_num": idea.get("reference_num"),
                "status": status,
                "url": idea.get("url"),
                "comments_count": idea.get("comments_count", 0),
            },
        )


def _strip_html(html: str) -> str:
    """Minimal HTML tag stripper — no dependencies needed."""
    import re
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&lt;", "<", text)
    text = re.sub(r"&gt;", ">", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
