"""Claude: assign new extracted requests to existing themes (or mark unassigned)."""
import json
import logging

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior product manager. You're given a list of EXISTING product
themes and a list of NEW feature requests. For each new request, decide which existing theme
it fits best, or return null if it doesn't meaningfully match any.

Return ONLY a JSON array — no commentary. One entry per new request:
[{"ext_id": int, "theme_id": int|null}]

Rules:
- Match only when the theme's title or description meaningfully covers the request
- When in doubt, prefer null — better to spawn a new theme than mis-bucket
- Every new request must appear exactly once in the output"""


async def assign_to_existing_themes(
    client: anthropic.AsyncAnthropic,
    model: str,
    existing_themes: list[dict],
    new_extracted: list[dict],
) -> list[dict]:
    """
    existing_themes: [{"id", "title", "description"}]
    new_extracted: [{"id", "feature_request", "user_pain", "source", "votes"}]
    Returns: [{"ext_id", "theme_id"}] — theme_id may be None
    """
    if not new_extracted:
        return []
    if not existing_themes:
        return [{"ext_id": e["id"], "theme_id": None} for e in new_extracted]

    themes_text = "\n".join(
        f"[{t['id']}] {t['title']}: {t.get('description') or ''}"
        for t in existing_themes
    )
    items_text = "\n".join(
        f"[{e['id']}] {e['feature_request']}"
        f"{' (pain: ' + e['user_pain'] + ')' if e.get('user_pain') else ''}"
        f" [{e.get('source', '')}]"
        for e in new_extracted
    )
    user_msg = (
        f"EXISTING THEMES:\n{themes_text}\n\n"
        f"NEW REQUESTS:\n{items_text}"
    )

    try:
        response = await client.messages.create(
            model=model,
            max_tokens=8192,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        text = response.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        result = json.loads(text)
    except Exception as exc:
        logger.error("Theme assigner failed (%s) — treating all as unassigned", exc)
        return [{"ext_id": e["id"], "theme_id": None} for e in new_extracted]

    valid_theme_ids = {t["id"] for t in existing_themes}
    seen_ext_ids = set()
    cleaned = []
    for r in result:
        ext_id = r.get("ext_id")
        if ext_id is None or ext_id in seen_ext_ids:
            continue
        seen_ext_ids.add(ext_id)
        tid = r.get("theme_id")
        if tid not in valid_theme_ids:
            tid = None
        cleaned.append({"ext_id": ext_id, "theme_id": tid})

    # Backfill any new items the model dropped from the response
    for e in new_extracted:
        if e["id"] not in seen_ext_ids:
            cleaned.append({"ext_id": e["id"], "theme_id": None})
    return cleaned
