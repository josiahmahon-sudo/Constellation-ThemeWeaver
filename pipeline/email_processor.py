"""Fetch Outlook emails and use Claude to summarize + flag response-needed."""
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an executive assistant helping a product manager triage their inbox.
For each email, return a JSON object with:
{
  "summary": str,          # 1-2 sentence summary of what the email is about
  "needs_response": bool,  # true if the PM likely needs to reply or take action
  "response_reason": str   # brief reason why (e.g. "Direct question asked", "Approval requested") — null if needs_response is false
}

Rules:
- needs_response = true if: someone asked a question, requested approval/input, needs a decision, or is waiting on the PM
- needs_response = false if: FYI/newsletter, automated notification, CC'd without action needed, completed confirmation
Return ONLY the JSON object — no commentary."""


async def process_emails(
    ai_client: anthropic.AsyncAnthropic,
    model: str,
    graph_cfg: dict,
) -> list[dict]:
    """Fetch emails and return list of summary dicts for save_email_summaries()."""
    from integrations.graph_client import GraphClient

    lookback = graph_cfg.get("outlook_lookback_days", 7)
    mailbox = graph_cfg.get("outlook_mailbox", "")
    since = (datetime.now(timezone.utc) - timedelta(days=lookback)).strftime("%Y-%m-%dT%H:%M:%SZ")

    graph = GraphClient(
        tenant_id=graph_cfg["tenant_id"],
        client_id=graph_cfg["client_id"],
        client_secret=graph_cfg["client_secret"],
    )

    try:
        messages = await graph.get_all_pages(
            f"/users/{mailbox}/messages",
            params={
                "$filter": f"receivedDateTime ge {since}",
                "$select": "id,subject,bodyPreview,from,receivedDateTime",
                "$top": "50",
                "$orderby": "receivedDateTime desc",
            },
        )
    except Exception as exc:
        logger.error("Email fetch failed: %s", exc)
        return []

    if not messages:
        return []

    results = []
    # Process in batches of 10
    BATCH = 10
    for i in range(0, len(messages), BATCH):
        batch = messages[i:i + BATCH]
        batch_results = await _summarize_batch(ai_client, model, batch)
        results.extend(batch_results)

    logger.info("Processed %d email summaries", len(results))
    return results


async def _summarize_batch(
    client: anthropic.AsyncAnthropic,
    model: str,
    messages: list[dict],
) -> list[dict]:
    numbered = "\n\n".join(
        f"[{i}]\nFrom: {msg.get('from', {}).get('emailAddress', {}).get('address', 'unknown')}\n"
        f"Subject: {msg.get('subject', '(no subject)')}\n"
        f"Preview: {msg.get('bodyPreview', '')[:300]}"
        for i, msg in enumerate(messages)
    )

    user_msg = f"Triage these {len(messages)} emails. Return a JSON array with one object per email (in order):\n\n{numbered}"

    try:
        response = await client.messages.create(
            model=model,
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        text = response.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        parsed = json.loads(text)
    except Exception as exc:
        logger.error("Email summarization batch failed: %s", exc)
        parsed = [{"summary": "Could not summarize", "needs_response": False, "response_reason": None}] * len(messages)

    results = []
    for i, msg in enumerate(messages):
        ai = parsed[i] if i < len(parsed) else {}
        results.append({
            "source_id": msg["id"],
            "subject": msg.get("subject", "(no subject)"),
            "from_address": msg.get("from", {}).get("emailAddress", {}).get("address"),
            "received_at": _parse_dt(msg.get("receivedDateTime")),
            "summary": ai.get("summary", ""),
            "needs_response": bool(ai.get("needs_response", False)),
            "response_reason": ai.get("response_reason"),
        })
    return results


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
