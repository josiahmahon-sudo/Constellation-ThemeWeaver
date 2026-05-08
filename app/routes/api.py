"""JSON API endpoints."""
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from db.database import get_db
from db import crud
from models.schemas import ThemeSchema, PipelineRunSchema

router = APIRouter(prefix="/api")


@router.get("/themes")
async def get_themes(db: Session = Depends(get_db)):
    themes = crud.get_latest_run_themes(db)
    return [ThemeSchema.model_validate(t).model_dump(mode="json") for t in themes]


@router.get("/status")
async def get_status(db: Session = Depends(get_db)):
    runs = crud.get_recent_runs(db, limit=1)
    if not runs:
        return JSONResponse({"status": "no_runs", "last_run": None})
    run = runs[0]
    return JSONResponse({
        "status": run.status,
        "last_run": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "raw_fetched": run.raw_fetched,
        "extracted_count": run.extracted_count,
        "themes_count": run.themes_count,
    })


@router.get("/runs")
async def get_runs(db: Session = Depends(get_db)):
    runs = crud.get_recent_runs(db, limit=20)
    return [PipelineRunSchema.model_validate(r).model_dump(mode="json") for r in runs]
