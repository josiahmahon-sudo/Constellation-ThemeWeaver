"""Claude: all extracted requests → themed clusters."""
import json
import logging

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior product manager. Group the provided feature requests into
meaningful product themes. Return ONLY a JSON array — no commentary.

Each theme: {
  "title": str,           # concise theme name (≤8 words)
  "description": str,     # 1-2 sentences describing what users want
  "priority_signal": str, # "high" | "medium" | "low" — based on frequency, votes, and pain intensity
  "request_ids": [int],   # IDs of extracted requests belonging to this theme
  "rice_reach": float,    # estimated users reached (1-100 relative scale across your product)
  "rice_impact": float,   # impact per user: 0.25=minimal, 0.5=low, 1=medium, 2=high, 3=massive
  "rice_confidence": float, # confidence in estimates: 0.1 to 1.0
  "rice_effort": float    # estimated dev effort in person-weeks (e.g. 1, 2, 4, 8, 13)
}

Rules:
- Create enough themes to represent the real diversity of requests — do NOT over-consolidate
- Each request must appear in exactly one theme
- Priority: high = many requests or high vote counts or severe pain; low = niche or weak signal
- Requests marked with votes=[N] carry more weight; factor vote counts into reach and priority
- RICE score = (reach × impact × confidence) / effort — higher is better
- Estimate reach from frequency of similar requests; impact from pain language; effort from complexity"""


async def cluster_requests(client: anthropic.AsyncAnthropic, model: str,
                           extracted: list[dict]) -> list[dict]:
    """
    extracted: list of {"id": int, "feature_request": str, "user_pain": str,
                         "source": str, "votes": int}
    Returns list of {"title", "description", "priority_signal", "request_ids": [int]}
    """
    if not extracted:
        return []

    if len(extracted) > 150:
        return await _cluster_two_pass(client, model, extracted)

    return await _cluster_batch(client, model, extracted)


async def _cluster_batch(client: anthropic.AsyncAnthropic, model: str,
                         extracted: list[dict]) -> list[dict]:
    items_text = "\n".join(
        f"[{e['id']}] {e['feature_request']}"
        f"{' (pain: ' + e['user_pain'] + ')' if e.get('user_pain') else ''}"
        f"{' votes=' + str(e['votes']) if e.get('votes') else ''}"
        f" [{e.get('source', '')}]"
        for e in extracted
    )
    user_msg = f"Group these {len(extracted)} feature requests into themes:\n\n{items_text}"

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
        return json.loads(text)
    except Exception as exc:
        logger.error("Clusterer failed: %s", exc)
        return []


async def _cluster_two_pass(client: anthropic.AsyncAnthropic, model: str,
                             extracted: list[dict]) -> list[dict]:
    """For large sets: cluster each half, then merge the theme lists."""
    logger.info("Large set (%d items) — using two-pass clustering", len(extracted))
    mid = len(extracted) // 2

    clusters_a = await _cluster_batch(client, model, extracted[:mid])
    clusters_b = await _cluster_batch(client, model, extracted[mid:])

    if not clusters_a:
        return clusters_b
    if not clusters_b:
        return clusters_a

    # Merge pass: consolidate duplicate themes across the two halves
    all_ids = [e["id"] for e in extracted]
    themes_text = "\n".join(
        f"- {t['title']}: {t['description']} "
        f"(priority: {t['priority_signal']}, {len(t.get('request_ids', []))} requests)"
        for t in clusters_a + clusters_b
    )
    merge_prompt = (
        f"These themes came from splitting a large request set in two. "
        f"Merge duplicates and consolidate into a clean final list. "
        f"Assign ALL {len(all_ids)} request IDs (listed here) to exactly one theme each.\n\n"
        f"All request IDs: {all_ids}\n\n"
        f"Candidate themes:\n{themes_text}"
    )

    try:
        response = await client.messages.create(
            model=model,
            max_tokens=8192,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": merge_prompt}],
        )
        text = response.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        merged = json.loads(text)
        logger.info("Two-pass clustering produced %d themes", len(merged))
        return merged
    except Exception as exc:
        logger.error("Merge pass failed (%s) — returning concatenated results", exc)
        return clusters_a + clusters_b
