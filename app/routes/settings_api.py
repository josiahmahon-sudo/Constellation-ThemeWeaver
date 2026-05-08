"""REST endpoints for the Settings UI: Anthropic key + connector CRUD + test."""
import logging
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from db.database import get_db
from db import crud
from app.connector_schemas import CONNECTOR_SCHEMAS, mask_secrets, merge_unmasked
from app.connector_test import test_connector

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/settings")


# ── Anthropic ────────────────────────────────────────────────────────────────

@router.get("/anthropic")
async def get_anthropic(db: Session = Depends(get_db)):
    api_key = crud.get_setting(db, "anthropic.api_key") or ""
    return {
        "api_key_set": bool(api_key),
        "api_key_preview": (api_key[:7] + "…" + api_key[-4:]) if len(api_key) > 12 else "",
        "model": crud.get_setting(db, "anthropic.model") or "claude-sonnet-4-6",
    }


@router.post("/anthropic")
async def save_anthropic(
    payload: dict = Body(...),
    db: Session = Depends(get_db),
):
    api_key = (payload.get("api_key") or "").strip()
    model = (payload.get("model") or "claude-sonnet-4-6").strip()
    if api_key and api_key != "***":
        crud.set_setting(db, "anthropic.api_key", api_key)
    crud.set_setting(db, "anthropic.model", model)
    return {"status": "ok"}


# ── Schema metadata ───────────────────────────────────────────────────────────

@router.get("/schemas")
async def get_schemas():
    """Return per-type field schemas so the UI can render forms generically."""
    return JSONResponse({
        t: {
            "label": s["label"],
            "description": s["description"],
            "fields": [
                {
                    "key": f[0], "label": f[1], "kind": f[2],
                    "required": f[3], "default": f[4],
                    "help": f[5] if len(f) > 5 else "",
                    "options": f[6] if len(f) > 6 else None,
                }
                for f in s["fields"]
            ],
        }
        for t, s in CONNECTOR_SCHEMAS.items()
    })


# ── Connectors ────────────────────────────────────────────────────────────────

@router.get("/connectors")
async def list_connectors_endpoint(db: Session = Depends(get_db)):
    rows = crud.list_connectors(db)
    return [
        {
            "id": r["id"], "type": r["type"], "name": r["name"], "enabled": r["enabled"],
            "config": mask_secrets(r["type"], r["config"]),
        }
        for r in rows
    ]


@router.post("/connectors")
async def create_connector(
    payload: dict = Body(...),
    db: Session = Depends(get_db),
):
    ctype = payload.get("type")
    if ctype not in CONNECTOR_SCHEMAS:
        raise HTTPException(status_code=400, detail=f"Unknown connector type '{ctype}'")
    name = (payload.get("name") or CONNECTOR_SCHEMAS[ctype]["label"]).strip()
    enabled = bool(payload.get("enabled", True))
    config = payload.get("config") or {}
    cid = crud.save_connector(db, ctype, name, enabled, config)
    return {"id": cid, "status": "created"}


@router.put("/connectors/{connector_id}")
async def update_connector(
    connector_id: int,
    payload: dict = Body(...),
    db: Session = Depends(get_db),
):
    existing = crud.get_connector(db, connector_id)
    if not existing:
        raise HTTPException(status_code=404, detail="connector not found")
    ctype = payload.get("type", existing["type"])
    name = (payload.get("name") or existing["name"]).strip()
    enabled = bool(payload.get("enabled", existing["enabled"]))
    incoming_cfg = payload.get("config") or {}
    merged = merge_unmasked(ctype, existing["config"], incoming_cfg)
    crud.save_connector(db, ctype, name, enabled, merged, connector_id=connector_id)
    return {"id": connector_id, "status": "updated"}


@router.delete("/connectors/{connector_id}")
async def delete_connector_endpoint(
    connector_id: int,
    db: Session = Depends(get_db),
):
    if not crud.get_connector(db, connector_id):
        raise HTTPException(status_code=404, detail="connector not found")
    crud.delete_connector(db, connector_id)
    return {"status": "deleted"}


@router.post("/connectors/{connector_id}/test")
async def test_existing_connector(
    connector_id: int,
    db: Session = Depends(get_db),
):
    existing = crud.get_connector(db, connector_id)
    if not existing:
        raise HTTPException(status_code=404, detail="connector not found")
    return await test_connector(existing["type"], existing["config"])


@router.post("/connectors/test")
async def test_draft_connector(
    payload: dict = Body(...),
    db: Session = Depends(get_db),
):
    """Test a draft config without saving. If a connector_id is provided, merges
    masked secrets ('***') with the saved values so users can test edits without
    re-typing existing keys."""
    ctype = payload.get("type")
    if ctype not in CONNECTOR_SCHEMAS:
        raise HTTPException(status_code=400, detail=f"Unknown connector type '{ctype}'")
    incoming = payload.get("config") or {}
    cid = payload.get("connector_id")
    if cid:
        existing = crud.get_connector(db, int(cid))
        if existing:
            incoming = merge_unmasked(ctype, existing["config"], incoming)
    return await test_connector(ctype, incoming)
