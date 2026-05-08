"""Claude: theme → ADO user story JSON."""
import json
import logging

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a product manager writing Azure DevOps User Stories.
Return ONLY valid JSON with these exact keys:
{
  "title": str,               # ≤120 chars, "As a [user], I want [feature] so that [benefit]"
  "description": str,         # HTML: <p> paragraphs, <ul>/<li> for details
  "acceptance_criteria": str, # HTML: <ul><li>Given/When/Then or checkbox items</li></ul>
  "story_points": int         # Fibonacci: 1, 2, 3, 5, 8, 13
}"""


async def generate_story(client: anthropic.AsyncAnthropic, model: str,
                         theme_title: str, theme_summary: str,
                         sample_requests: list[str]) -> dict:
    samples = "\n".join(f"- {r}" for r in sample_requests[:15])
    user_msg = f"""Theme: {theme_title}
Summary: {theme_summary}
Sample user requests:
{samples}

Generate the User Story."""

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
        return json.loads(text)
    except Exception as exc:
        logger.error("Story generator failed for '%s': %s", theme_title, exc)
        return {
            "title": theme_title,
            "description": theme_summary,
            "acceptance_criteria": "",
            "story_points": 5,
        }
