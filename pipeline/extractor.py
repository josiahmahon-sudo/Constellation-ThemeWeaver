"""Claude: raw text → structured feature requests."""
import json
import logging
from typing import Any

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a product management assistant. Extract discrete feature requests
from raw customer feedback. Return ONLY a JSON array — no commentary.

Each item: {"feature_request": str, "user_pain": str, "confidence": float 0-1}

Rules:
- One item per distinct feature idea (a single message may yield 0-3 items)
- feature_request: clear, concise description of what the user wants built
- user_pain: the underlying problem or frustration driving the request
- confidence: how certain you are this is a genuine feature request (0=noise, 1=crystal clear)
- Skip greetings, off-topic content, support questions — return [] for those
- Return [] if nothing is actionable"""


async def extract_requests(client: anthropic.AsyncAnthropic, model: str,
                           raw_texts: list[dict]) -> list[dict]:
    """
    raw_texts: list of {"id": int, "source": str, "text": str}
    Returns list of {"raw_id": int, "extractions": [{"feature_request", "user_pain", "confidence"}]}
    """
    if not raw_texts:
        return []

    # Batch up to 20 items per API call
    BATCH_SIZE = 20
    all_results = []

    for i in range(0, len(raw_texts), BATCH_SIZE):
        batch = raw_texts[i:i + BATCH_SIZE]
        numbered = "\n\n".join(
            f"[{item['id']}] ({item['source']})\n{item['text']}"
            for item in batch
        )
        user_msg = f"""Extract feature requests from each numbered feedback item below.
Return a JSON array where each element has:
{{"raw_id": <the number in brackets>, "extractions": [...]}}

Feedback:
{numbered}"""

        try:
            response = await client.messages.create(
                model=model,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_msg}],
            )
            text = response.content[0].text.strip()
            # Strip markdown code fences if present
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            parsed = json.loads(text)
            all_results.extend(parsed)
        except Exception as exc:
            logger.error("Extractor batch %d failed: %s", i // BATCH_SIZE, exc)

    return all_results
