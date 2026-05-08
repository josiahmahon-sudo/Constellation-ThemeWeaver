import os
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from db.database import get_db
from db import crud

router = APIRouter()

STYLE_REFS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "style_refs")


def templates(request: Request):
    return request.app.state.templates


@router.get("/")
async def dashboard(request: Request, db: Session = Depends(get_db)):
    # First-run gate: no Anthropic key → show landing page
    if not crud.get_setting(db, "anthropic.api_key"):
        return request.app.state.templates.TemplateResponse(
            "landing.html", {"request": request}
        )
    themes = crud.get_active_themes(db)
    recent_runs = crud.get_recent_runs(db, limit=5)

    # Attach story/mockup status to each theme
    theme_data = []
    for theme in themes:
        story = crud.get_ado_story_for_theme(db, theme.id)
        mockup = crud.get_mockup_for_theme(db, theme.id)
        theme_data.append({
            "theme": theme,
            "story": story,
            "mockup": mockup,
        })

    defects = crud.get_defects_for_latest_run(db)
    email_summaries = crud.get_email_summaries_for_latest_run(db)
    teams_summaries = crud.get_teams_summaries_for_latest_run(db)

    from app.config_loader import get_runtime_config
    graph_configured = _is_graph_configured(get_runtime_config())

    return request.app.state.templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "theme_data": theme_data,
            "recent_runs": recent_runs,
            "defects": defects,
            "email_summaries": email_summaries,
            "teams_summaries": teams_summaries,
            "graph_configured": graph_configured,
        },
    )


def _is_graph_configured(config: dict) -> bool:
    cfg = config.get("microsoft_graph", {})
    return all(
        cfg.get(k) and not str(cfg[k]).startswith("your-")
        for k in ["tenant_id", "client_id", "client_secret"]
    )


@router.get("/theme/{theme_id}")
async def theme_detail(request: Request, theme_id: int, db: Session = Depends(get_db)):
    theme = crud.get_theme(db, theme_id)
    if not theme:
        from fastapi.responses import HTMLResponse
        return HTMLResponse("<h1>Theme not found</h1>", status_code=404)

    raw_requests = crud.get_theme_raw_requests(db, theme_id)
    stories = crud.get_ado_stories_for_theme(db, theme_id)

    # Attach mockup to each story
    story_data = []
    for s in stories:
        mockup = crud.get_mockup_for_story(db, s.id)
        story_data.append({"story": s, "mockup": mockup})

    return request.app.state.templates.TemplateResponse(
        "theme_detail.html",
        {
            "request": request,
            "theme": theme,
            "raw_requests": raw_requests,
            "story_data": story_data,
        },
    )


@router.get("/story/{story_id}/preview")
async def story_preview(request: Request, story_id: int, db: Session = Depends(get_db)):
    from db.models import ADOStory
    story = db.query(ADOStory).filter(ADOStory.id == story_id).first()
    if not story:
        return HTMLResponse("<h1>Story not found</h1>", status_code=404)
    theme = crud.get_theme(db, story.theme_id)
    return request.app.state.templates.TemplateResponse(
        "story_preview.html",
        {"request": request, "story": story, "theme": theme},
    )


@router.get("/adhoc")
async def adhoc_page(request: Request):
    return request.app.state.templates.TemplateResponse(
        "adhoc.html", {"request": request}
    )


@router.get("/settings")
async def settings_page(request: Request):
    style_refs = []
    if os.path.isdir(STYLE_REFS_DIR):
        style_refs = [
            f for f in sorted(os.listdir(STYLE_REFS_DIR))
            if os.path.splitext(f)[1].lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}
        ]
    return request.app.state.templates.TemplateResponse(
        "settings.html",
        {"request": request, "style_refs": style_refs},
    )


@router.get("/mockup/{mockup_id}/view")
async def mockup_viewer(request: Request, mockup_id: int, db: Session = Depends(get_db)):
    mockup = crud.get_mockup(db, mockup_id)
    if not mockup:
        from fastapi.responses import HTMLResponse
        return HTMLResponse("<h1>Mockup not found</h1>", status_code=404)

    return request.app.state.templates.TemplateResponse(
        "mockup_viewer.html",
        {"request": request, "mockup": mockup},
    )


@router.get("/style-ref-image/{filename}")
async def serve_style_ref(filename: str):
    from fastapi.responses import FileResponse
    safe_name = "".join(c for c in filename if c.isalnum() or c in "._-")
    path = os.path.join(STYLE_REFS_DIR, safe_name)
    if not os.path.exists(path):
        return HTMLResponse("Not found", status_code=404)
    return FileResponse(path)


@router.get("/mockup/{mockup_id}/raw")
async def mockup_raw(mockup_id: int, db: Session = Depends(get_db)):
    from fastapi.responses import HTMLResponse
    mockup = crud.get_mockup(db, mockup_id)
    if not mockup:
        return HTMLResponse("<h1>Mockup not found</h1>", status_code=404)
    return HTMLResponse(content=mockup.html_content)
