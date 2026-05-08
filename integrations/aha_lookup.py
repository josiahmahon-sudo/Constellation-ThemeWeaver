"""Standalone Aha! lookup helpers for ad-hoc idea enrichment."""
import logging
import re
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

AHA_BASE = "https://ope.aha.io/api/v1"


def _strip_html(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&lt;", "<", text)
    text = re.sub(r"&gt;", ">", text)
    return re.sub(r"\s+", " ", text).strip()


async def fetch_idea_with_context(api_key: str, idea_ref: str) -> Optional[dict]:
    """
    Fetch a single Aha idea by reference number or numeric ID.
    Returns enriched dict with title, description, comments, votes, status, url.
    """
    headers = {"Authorization": f"Bearer {api_key}"}
    async with httpx.AsyncClient(timeout=30, headers=headers) as client:
        idea = await _fetch_detail(client, idea_ref.strip())
        if not idea:
            return None

        # Comments
        comments = await _fetch_comments(client, str(idea.get("id", idea_ref)))

        # Tags for similar search
        tags = [t.get("name", "") for t in (idea.get("tags") or []) if t.get("name")]

        desc_obj = idea.get("description") or {}
        description = _strip_html(
            desc_obj.get("body", "") if isinstance(desc_obj, dict) else ""
        )
        status = (idea.get("workflow_status") or {}).get("name", "")
        votes = int(idea.get("votes") or idea.get("endorsements_count") or 0)

        return {
            "id": str(idea.get("id", "")),
            "reference_num": idea.get("reference_num", idea_ref),
            "title": idea.get("name", "").strip(),
            "description": description,
            "votes": votes,
            "status": status,
            "url": idea.get("url", ""),
            "comments": comments,
            "tags": tags,
            "comments_count": idea.get("comments_count", 0),
        }


async def search_similar_ideas(api_key: str, query: str,
                               exclude_ref: str = "",
                               limit: int = 8) -> list[dict]:
    """
    Search Aha for ideas similar to the given query string.
    Returns simplified list of {reference_num, title, votes, status, url}.
    """
    headers = {"Authorization": f"Bearer {api_key}"}
    # Use first few meaningful words as the search term
    words = [w for w in query.split() if len(w) > 3][:6]
    search_term = " ".join(words)
    if not search_term:
        return []

    async with httpx.AsyncClient(timeout=30, headers=headers) as client:
        try:
            resp = await client.get(
                f"{AHA_BASE}/ideas",
                params={"q": search_term, "per_page": limit + 2, "page": 1},
            )
            resp.raise_for_status()
            ideas = resp.json().get("ideas", [])
        except Exception as exc:
            logger.warning("[aha_lookup] similar search failed: %s", exc)
            return []

    results = []
    for idea in ideas:
        ref = idea.get("reference_num", "")
        if ref == exclude_ref or str(idea.get("id", "")) == exclude_ref:
            continue
        results.append({
            "reference_num": ref,
            "title": idea.get("name", "").strip(),
            "votes": int(idea.get("votes") or idea.get("endorsements_count") or 0),
            "status": (idea.get("workflow_status") or {}).get("name", ""),
            "url": idea.get("url", ""),
        })
        if len(results) >= limit:
            break

    return results


async def _fetch_detail(client: httpx.AsyncClient, idea_ref: str) -> Optional[dict]:
    try:
        resp = await client.get(f"{AHA_BASE}/ideas/{idea_ref}")
        resp.raise_for_status()
        return resp.json().get("idea")
    except Exception as exc:
        logger.debug("[aha_lookup] fetch detail failed for %s: %s", idea_ref, exc)
        return None


async def _fetch_comments(client: httpx.AsyncClient, idea_id: str) -> list[str]:
    try:
        resp = await client.get(f"{AHA_BASE}/ideas/{idea_id}/idea_comments")
        resp.raise_for_status()
        comments = resp.json().get("idea_comments", [])
        return [
            _strip_html(c.get("body", "")).strip()
            for c in comments[:15]
            if _strip_html(c.get("body", "")).strip()
        ]
    except Exception as exc:
        logger.debug("[aha_lookup] fetch comments failed for %s: %s", idea_id, exc)
        return []
