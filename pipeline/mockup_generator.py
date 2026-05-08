"""Claude: theme → self-contained HTML/CSS wireframe."""
import logging
from typing import Optional

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_BASE = """You are a UX designer creating wireframe mockups in HTML/CSS.
Generate a COMPLETE, self-contained HTML file (no external dependencies) that:
1. Clearly labels each UI section with annotation callouts
2. Includes a header bar, main content area, and relevant UI elements for the feature
3. Uses inline CSS only — no <link> tags, no external fonts
4. Has a comment at the top: <!-- ThemeWeaver Mockup: [theme title] -->
5. Is realistic enough to communicate the UX concept to stakeholders

Return ONLY the HTML — no explanation, no markdown fences."""

SYSTEM_PROMPT_GENERIC = SYSTEM_PROMPT_BASE + """

Use a standard wireframe visual style: light gray boxes, placeholder text, simple borders."""

SYSTEM_PROMPT_STYLED = SYSTEM_PROMPT_BASE + """

IMPORTANT: Style reference screenshots of the existing legacy Windows software have been
provided. Study them carefully and match:
- Color palette (title bars, button colors, background shades)
- Typography style (font weight, sizes, spacing)
- Control styles (buttons, dropdowns, input fields, toolbars, menu bars)
- Layout patterns (panel arrangements, grid density, dialog conventions)
- Any Windows-era UI conventions visible (e.g. raised/sunken borders, icon styles)

The output should look like a natural extension of the existing software, not a modern web app."""


async def generate_mockup(client: anthropic.AsyncAnthropic, model: str,
                          theme_title: str, theme_summary: str,
                          acceptance_criteria: str,
                          style_images: Optional[list[dict]] = None) -> str:
    """
    style_images: list of {"media_type": str, "data": base64_str, "filename": str}
    """
    has_style = bool(style_images)
    system_prompt = SYSTEM_PROMPT_STYLED if has_style else SYSTEM_PROMPT_GENERIC

    text_block = {
        "type": "text",
        "text": f"""Create a wireframe mockup for this feature:

Theme: {theme_title}
Summary: {theme_summary}
Acceptance Criteria:
{acceptance_criteria}

Generate the complete HTML wireframe."""
    }

    # Build user message content — prepend style images if provided
    content: list[dict] = []
    if has_style:
        content.append({
            "type": "text",
            "text": f"Here are {len(style_images)} screenshot(s) of the existing software. Match this visual style in the mockup:"
        })
        for img in style_images:
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": img["media_type"],
                    "data": img["data"],
                },
            })

    content.append(text_block)

    try:
        response = await client.messages.create(
            model=model,
            max_tokens=8192,
            system=system_prompt,
            messages=[{"role": "user", "content": content}],
        )
        html = response.content[0].text.strip()
        if html.startswith("```"):
            parts = html.split("```")
            html = parts[1] if len(parts) > 1 else html
            if html.lower().startswith("html"):
                html = html[4:]
        return html
    except Exception as exc:
        logger.error("Mockup generator failed for '%s': %s", theme_title, exc)
        return f"<html><body><h1>Error generating mockup: {exc}</h1></body></html>"
