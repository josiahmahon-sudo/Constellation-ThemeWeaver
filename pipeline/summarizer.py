"""Claude: cluster → PM-ready summary."""
import logging

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a product manager writing theme summaries for a weekly review deck.
Write a 2-3 sentence executive summary of the theme given the title, description, and
sample requests. Be concrete: mention what users are asking for, why it matters, and any
urgency signals. No bullet points — flowing prose only."""


async def summarize_theme(client: anthropic.AsyncAnthropic, model: str,
                          title: str, description: str,
                          sample_requests: list[str]) -> str:
    samples = "\n".join(f"- {r}" for r in sample_requests[:10])
    user_msg = f"""Theme: {title}
Description: {description}
Sample requests:
{samples}

Write the PM summary."""

    try:
        response = await client.messages.create(
            model=model,
            max_tokens=512,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        return response.content[0].text.strip()
    except Exception as exc:
        logger.error("Summarizer failed for '%s': %s", title, exc)
        return description or ""
