"""POST endpoints: story draft, publish, mockup, pipeline, style uploads."""
import base64
import logging
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from db.database import get_db
from db import crud
from app.config_loader import get_runtime_config
import anthropic

logger = logging.getLogger(__name__)
router = APIRouter()

STYLE_REFS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "style_refs")
ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def _get_ai_client(request: Request):
    cfg = get_runtime_config().get("anthropic", {})
    if not cfg.get("api_key"):
        raise HTTPException(status_code=400, detail="Anthropic API key not configured. Set it in /settings.")
    return anthropic.AsyncAnthropic(api_key=cfg["api_key"]), cfg.get("model", "claude-sonnet-4-6")


# ── Story: Generate draft (no ADO push) ───────────────────────────────────────

@router.post("/generate-story/{theme_id}")
async def generate_story_draft(theme_id: int, request: Request, db: Session = Depends(get_db)):
    """Generate a story and save as draft. Returns story_id for the preview page."""
    theme = crud.get_theme(db, theme_id)
    if not theme:
        raise HTTPException(status_code=404, detail="Theme not found")

    # If a draft (no work item yet) already exists, return it for re-editing
    existing = crud.get_ado_story_for_theme(db, theme_id)
    if existing and not existing.ado_work_item_id:
        return JSONResponse({"story_id": existing.id, "preview_url": f"/story/{existing.id}/preview"})

    ai_client, model = _get_ai_client(request)
    raw_requests = crud.get_theme_raw_requests(db, theme_id)
    sample_requests = [r.text[:300] for r in raw_requests[:15]]

    from pipeline.story_generator import generate_story
    story_data = await generate_story(
        ai_client, model,
        theme.title,
        theme.summary or theme.description or "",
        sample_requests,
    )

    story = crud.save_ado_story(
        db,
        theme_id=theme_id,
        title=story_data["title"],
        description=story_data.get("description", ""),
        acceptance_criteria=story_data.get("acceptance_criteria", ""),
        story_points=story_data.get("story_points", 5),
    )
    return JSONResponse({"story_id": story.id, "preview_url": f"/story/{story.id}/preview"})


# ── Story: Publish edited draft to ADO ────────────────────────────────────────

@router.post("/story/{story_id}/publish")
async def publish_story(
    story_id: int,
    request: Request,
    db: Session = Depends(get_db),
    title: str = Form(...),
    description: str = Form(...),
    acceptance_criteria: str = Form(...),
    story_points: int = Form(...),
):
    story = db.query(__import__("db.models", fromlist=["ADOStory"]).ADOStory).filter_by(id=story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")
    if story.ado_work_item_id:
        raise HTTPException(status_code=400, detail="Already published to ADO")

    # Persist edits
    story.title = title
    story.description = description
    story.acceptance_criteria = acceptance_criteria
    story.story_points = story_points
    db.commit()

    ado_cfg = get_runtime_config().get("azure_devops", {})
    if not _is_ado_configured(ado_cfg):
        return JSONResponse({"status": "saved", "ado_url": None,
                             "message": "Story saved. ADO not configured — fill in config.yaml to publish."})

    from integrations.ado_client import ADOClient
    ado = ADOClient(
        organization=ado_cfg["organization"],
        project=ado_cfg["project"],
        pat_token=ado_cfg["pat_token"],
        area_path=ado_cfg.get("area_path"),
        work_item_type=ado_cfg.get("work_item_type", "User Story"),
    )
    try:
        work_item = await ado.create_user_story(
            title=title,
            description=description,
            acceptance_criteria=acceptance_criteria,
            story_points=story_points,
        )
    except Exception as exc:
        logger.error("ADO publish failed for story %d: %s", story_id, exc)
        raise HTTPException(status_code=502, detail=f"ADO API error: {exc}")

    wi_id = work_item["id"]
    from urllib.parse import quote
    org = quote(ado_cfg["organization"], safe="")
    proj = quote(ado_cfg["project"], safe="")
    ado_url = f"https://dev.azure.com/{org}/{proj}/_workitems/edit/{wi_id}"
    crud.update_ado_story_with_work_item(db, story_id, wi_id, ado_url)
    return JSONResponse({"status": "published", "ado_url": ado_url, "work_item_id": wi_id})


# ── Story: Decompose theme into individual stories ────────────────────────────

@router.post("/decompose-theme/{theme_id}")
async def decompose_theme(theme_id: int, request: Request, db: Session = Depends(get_db)):
    """Decompose a theme into individual releasable user stories."""
    theme = crud.get_theme(db, theme_id)
    if not theme:
        raise HTTPException(status_code=404, detail="Theme not found")

    # Delete any existing draft stories for this theme before regenerating
    from db.models import ADOStory
    existing = crud.get_ado_stories_for_theme(db, theme_id)
    unpublished = [s for s in existing if not s.ado_work_item_id]
    for s in unpublished:
        db.delete(s)
    db.commit()

    ai_client, model = _get_ai_client(request)
    raw_requests = crud.get_theme_raw_requests(db, theme_id)
    sample_requests = [r.text[:300] for r in raw_requests[:20]]

    from pipeline.story_decomposer import decompose_theme as do_decompose
    stories_data = await do_decompose(
        ai_client, model,
        theme.title,
        theme.summary or theme.description or "",
        sample_requests,
    )

    if not stories_data:
        raise HTTPException(status_code=500, detail="AI decomposition returned no stories")

    stories = crud.save_ado_stories_bulk(db, theme_id=theme_id, stories=stories_data)
    return JSONResponse({
        "story_ids": [s.id for s in stories],
        "count": len(stories),
        "redirect": f"/theme/{theme_id}",
    })


# ── Mockup: Generate ──────────────────────────────────────────────────────────

@router.post("/generate-mockup/{theme_id}")
async def generate_mockup(theme_id: int, request: Request, db: Session = Depends(get_db)):
    theme = crud.get_theme(db, theme_id)
    if not theme:
        raise HTTPException(status_code=404, detail="Theme not found")

    ai_client, model = _get_ai_client(request)
    story = crud.get_ado_story_for_theme(db, theme_id)
    acceptance_criteria = story.acceptance_criteria if story else ""

    # Load style reference images if any exist
    style_images = _load_style_refs()

    from pipeline.mockup_generator import generate_mockup as gen_mockup
    html = await gen_mockup(
        ai_client, model,
        theme.title,
        theme.summary or theme.description or "",
        acceptance_criteria or "",
        style_images=style_images,
    )

    mockup = crud.save_mockup(db, theme_id=theme_id, html_content=html)
    return JSONResponse({"mockup_id": mockup.id})


@router.post("/generate-mockup/story/{story_id}")
async def generate_story_mockup(story_id: int, request: Request, db: Session = Depends(get_db)):
    """Generate a mockup for a specific individual story."""
    from db.models import ADOStory
    story = db.query(ADOStory).filter(ADOStory.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    theme = crud.get_theme(db, story.theme_id)
    ai_client, model = _get_ai_client(request)
    style_images = _load_style_refs()

    from pipeline.mockup_generator import generate_mockup as gen_mockup
    html = await gen_mockup(
        ai_client, model,
        story.title,
        story.description or "",
        story.acceptance_criteria or "",
        style_images=style_images,
    )

    mockup = crud.save_mockup(db, theme_id=story.theme_id, story_id=story_id, html_content=html)
    return JSONResponse({"mockup_id": mockup.id})


# ── Ad-hoc: Lookup Aha idea + enrich with similar content ─────────────────────

@router.post("/adhoc/lookup")
async def adhoc_lookup(
    idea_ref: str = Form(...),
    request: Request = None,
    db: Session = Depends(get_db),
):
    """Fetch an Aha idea by reference/ID and gather similar context."""
    aha_cfg = get_runtime_config().get("aha", {})
    api_key = aha_cfg.get("api_key", "")
    if not api_key or api_key.startswith("your-"):
        raise HTTPException(status_code=400, detail="Aha API key not configured. Set it in /settings.")

    from integrations.aha_lookup import fetch_idea_with_context, search_similar_ideas

    idea = await fetch_idea_with_context(api_key, idea_ref.strip())
    if not idea:
        raise HTTPException(status_code=404,
                            detail=f"Idea '{idea_ref}' not found in Aha workspace")

    # Find similar ideas in Aha by searching on the title keywords
    similar_aha = await search_similar_ideas(
        api_key, idea["title"],
        exclude_ref=idea["reference_num"],
        limit=6,
    )

    # Find related requests in local DB (from NPS, Teams, Outlook, etc.)
    keywords = [w for w in idea["title"].split() if len(w) > 3]
    related_local = crud.search_related_requests(db, keywords, limit=8)
    related_local_data = [
        {
            "source": r.source,
            "text": r.text[:300],
            "votes": r.votes,
            "author": r.author,
        }
        for r in related_local
        # exclude aha source since those are already in similar_aha
        if r.source != "aha"
    ]

    return JSONResponse({
        "idea": idea,
        "similar_aha": similar_aha,
        "related_local": related_local_data,
    })


@router.post("/adhoc/create-story")
async def adhoc_create_story(
    idea_ref: str = Form(...),
    request: Request = None,
    db: Session = Depends(get_db),
):
    """
    Fetch an Aha idea with full context, create a Theme + ADO story draft,
    and return the story preview URL.
    """
    aha_cfg = get_runtime_config().get("aha", {})
    api_key = aha_cfg.get("api_key", "")
    if not api_key or api_key.startswith("your-"):
        raise HTTPException(status_code=400, detail="Aha API key not configured")

    from integrations.aha_lookup import fetch_idea_with_context, search_similar_ideas

    idea = await fetch_idea_with_context(api_key, idea_ref.strip())
    if not idea:
        raise HTTPException(status_code=404,
                            detail=f"Idea '{idea_ref}' not found in Aha workspace")

    similar_aha = await search_similar_ideas(
        api_key, idea["title"],
        exclude_ref=idea["reference_num"],
        limit=6,
    )

    keywords = [w for w in idea["title"].split() if len(w) > 3]
    related_local = crud.search_related_requests(db, keywords, limit=8)

    # Build enriched context for story generation
    context_parts = []
    if idea["description"]:
        context_parts.append(f"Description: {idea['description']}")
    if idea["votes"]:
        context_parts.append(f"Votes: {idea['votes']}")
    if idea["comments"]:
        context_parts.append("User comments:\n" + "\n".join(f"- {c}" for c in idea["comments"]))
    if similar_aha:
        titles = [f"- {s['title']} ({s['votes']} votes)" for s in similar_aha]
        context_parts.append("Similar Aha ideas:\n" + "\n".join(titles))
    if related_local:
        snippets = [
            f"- [{r.source}] {r.text[:200]}"
            for r in related_local if r.source != "aha"
        ]
        if snippets:
            context_parts.append("Related feedback from other sources:\n" + "\n".join(snippets))

    full_context = "\n\n".join(context_parts)

    # Create a lightweight Theme to host this story
    theme = crud.save_theme(
        db,
        title=idea["title"],
        description=f"Ad-hoc story from Aha idea {idea['reference_num']}",
        priority_signal="medium",
        pipeline_run_id=None,
    )
    crud.update_theme_summary(
        db, theme.id,
        summary=idea["description"] or idea["title"],
        request_count=1 + len(similar_aha),
        source_breakdown={"aha": 1 + len(similar_aha),
                          **{r.source: 1 for r in related_local if r.source != "aha"}},
    )

    # Generate the ADO story with full enriched context
    ai_client, model = _get_ai_client(request)
    from pipeline.story_generator import generate_story
    story_data = await generate_story(
        ai_client, model,
        theme_title=idea["title"],
        theme_summary=full_context,
        sample_requests=[idea["title"]] + [s["title"] for s in similar_aha[:5]],
    )

    story = crud.save_ado_story(
        db,
        theme_id=theme.id,
        title=story_data["title"],
        description=story_data.get("description", ""),
        acceptance_criteria=story_data.get("acceptance_criteria", ""),
        story_points=story_data.get("story_points", 5),
    )

    return JSONResponse({
        "story_id": story.id,
        "preview_url": f"/story/{story.id}/preview",
    })


# ── Style reference screenshots ───────────────────────────────────────────────

@router.post("/upload-style-ref")
async def upload_style_ref(file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type. Allowed: {ALLOWED_EXTS}")

    content = await file.read()
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="File too large (max 5 MB)")

    os.makedirs(STYLE_REFS_DIR, exist_ok=True)
    # Sanitise filename
    safe_name = "".join(c for c in (file.filename or "upload") if c.isalnum() or c in "._-")
    dest = os.path.join(STYLE_REFS_DIR, safe_name)
    with open(dest, "wb") as f:
        f.write(content)

    return JSONResponse({"filename": safe_name, "size": len(content)})


@router.delete("/delete-style-ref/{filename}")
async def delete_style_ref(filename: str):
    safe_name = "".join(c for c in filename if c.isalnum() or c in "._-")
    path = os.path.join(STYLE_REFS_DIR, safe_name)
    if os.path.exists(path):
        os.remove(path)
    return JSONResponse({"deleted": safe_name})


# ── Pipeline trigger ──────────────────────────────────────────────────────────

@router.post("/run-pipeline")
async def run_pipeline_endpoint(request: Request):
    from pipeline.runner import run_pipeline
    config = get_runtime_config()
    if not config.get("anthropic", {}).get("api_key"):
        raise HTTPException(status_code=400, detail="Anthropic API key not configured. Set it in /settings.")
    try:
        counts = await run_pipeline(config)
        return JSONResponse({"status": "success", "counts": counts})
    except Exception as exc:
        logger.exception("Pipeline run failed")
        raise HTTPException(status_code=500, detail=str(exc))


# ── Helpers ───────────────────────────────────────────────────────────────────

def _is_ado_configured(cfg: dict) -> bool:
    return all(
        cfg.get(k) and not str(cfg[k]).startswith("your-")
        for k in ["organization", "project", "pat_token"]
    )


def _load_style_refs() -> list[dict]:
    """Return list of {media_type, data} dicts for all uploaded style screenshots."""
    if not os.path.isdir(STYLE_REFS_DIR):
        return []
    ext_to_media = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp",
    }
    images = []
    for fname in sorted(os.listdir(STYLE_REFS_DIR)):
        ext = os.path.splitext(fname)[1].lower()
        if ext not in ext_to_media:
            continue
        fpath = os.path.join(STYLE_REFS_DIR, fname)
        try:
            with open(fpath, "rb") as f:
                data = base64.standard_b64encode(f.read()).decode()
            images.append({"media_type": ext_to_media[ext], "data": data, "filename": fname})
        except Exception as exc:
            logger.warning("Could not load style ref %s: %s", fname, exc)
    return images
