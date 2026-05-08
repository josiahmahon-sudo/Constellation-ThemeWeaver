"""Claude: theme → list of individual, releasable user stories."""
import json
import logging

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior product manager decomposing a feature theme into individual,
releasable user stories. Each story must be a single, self-contained unit of work that can be
shipped independently. Return ONLY a JSON array — no commentary.

Each story: {
  "title": str,               # ≤120 chars, "As a [user], I want [feature] so that [benefit]"
  "description": str,         # HTML: <p> paragraphs, <ul>/<li> for details
  "acceptance_criteria": str, # HTML: <ul><li>Given/When/Then or checkbox items</li></ul>
  "story_points": int         # Fibonacci: 1, 2, 3, 5, 8, 13
}

Rules:
- Decompose into 3-7 stories that together fully address the theme
- Each story must be independently deployable — no circular dependencies
- Order stories from smallest/most foundational to largest/most advanced
- Avoid stories so small they have no user-visible value
- Acceptance criteria must be concrete and testable"""


async def decompose_theme(client: anthropic.AsyncAnthropic, model: str,
                          theme_title: str, theme_summary: str,
                          sample_requests: list[str]) -> list[dict]:
    """
    Returns a list of individual story dicts:
    [{"title", "description", "acceptance_criteria", "story_points"}, ...]
    """
    samples = "\n".join(f"- {r}" for r in sample_requests[:20])
    user_msg = f"""Theme: {theme_title}
Summary: {theme_summary}
Sample user requests:
{samples}

Decompose this theme into individual, releasable user stories."""

    try:
        response = await client.messages.create(
            model=model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        text = response.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        stories = json.loads(text)
        if not isinstance(stories, list):
            raise ValueError("Expected JSON array")
        return stories
    except Exception as exc:
        logger.error("Story decomposer failed for '%s': %s", theme_title, exc)
        return []
