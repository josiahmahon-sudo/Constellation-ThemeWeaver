"""FastAPI app factory."""
import os
import sys

# Ensure project root is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from db.database import SessionLocal, init_db

# ── App factory ───────────────────────────────────────────────────────────────

def create_app() -> FastAPI:
    app = FastAPI(title="Constellation ThemeWeaver", docs_url=None, redoc_url=None)

    # Static files
    static_dir = os.path.join(os.path.dirname(__file__), "static")
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    # Templates (available via request.state)
    templates_dir = os.path.join(os.path.dirname(__file__), "templates")
    app.state.templates = Jinja2Templates(directory=templates_dir)

    # Config is loaded from the DB on each request that needs it (so edits in the
    # Settings UI take effect immediately). We still seed a snapshot at startup
    # for read-only callers like dashboard helpers.
    @app.on_event("startup")
    async def startup():
        init_db()
        from app.config_loader import load_config
        db = SessionLocal()
        try:
            app.state.config = load_config(db)
        finally:
            db.close()

    # Register routes
    from app.routes.dashboard import router as dashboard_router
    from app.routes.actions import router as actions_router
    from app.routes.api import router as api_router
    from app.routes.settings_api import router as settings_api_router
    from app.routes.upload import router as upload_router
    from app.routes.onboarding import router as onboarding_router

    app.include_router(dashboard_router)
    app.include_router(actions_router)
    app.include_router(api_router)
    app.include_router(settings_api_router)
    app.include_router(upload_router)
    app.include_router(onboarding_router)

    return app


app = create_app()
