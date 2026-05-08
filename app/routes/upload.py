"""Spreadsheet upload + column-mapping flow. Browser-side state, stateless server."""
import hashlib
import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

from db.database import get_db
from db import crud
from app import spreadsheet

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_PREVIEW_ROWS = 10
MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB


@router.get("/upload", response_class=HTMLResponse)
async def upload_page(request: Request):
    return request.app.state.templates.TemplateResponse(
        "upload.html", {"request": request}
    )


@router.post("/api/spreadsheet/preview")
async def preview_spreadsheet(file: UploadFile = File(...)):
    content = await file.read()
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=f"File too large (>{MAX_FILE_BYTES // 1024 // 1024} MB).")
    try:
        headers, rows = spreadsheet.parse(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not headers:
        raise HTTPException(status_code=400, detail="File appears to be empty.")
    return {
        "filename": file.filename,
        "headers": headers,
        "preview_rows": rows[:MAX_PREVIEW_ROWS],
        "total_rows": len(rows),
    }


@router.post("/api/spreadsheet/import")
async def import_spreadsheet(
    file: UploadFile = File(...),
    mapping_json: str = Form(...),
    source_label: str = Form("spreadsheet"),
    db: Session = Depends(get_db),
):
    try:
        mapping: dict = json.loads(mapping_json)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid mapping JSON.")
    text_col = mapping.get("text")
    if not text_col:
        raise HTTPException(status_code=400, detail="A text column mapping is required.")

    content = await file.read()
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=f"File too large (>{MAX_FILE_BYTES // 1024 // 1024} MB).")
    try:
        headers, rows = spreadsheet.parse(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    file_hash = hashlib.sha1(content).hexdigest()[:10]
    safe_label = (source_label or "spreadsheet").strip().lower().replace(" ", "_") or "spreadsheet"
    source_name = f"spreadsheet:{safe_label}"

    src_id_col = mapping.get("source_id")
    created_col = mapping.get("created_at")
    author_col = mapping.get("author")
    votes_col = mapping.get("votes")

    imported = 0
    skipped_empty = 0
    skipped_dup = 0
    for idx, row in enumerate(rows):
        text_val = (row.get(text_col) or "").strip()
        if not text_val:
            skipped_empty += 1
            continue
        if src_id_col and (row.get(src_id_col) or "").strip():
            source_id = str(row[src_id_col]).strip()
        else:
            source_id = f"{file_hash}:{idx}"
        author = (row.get(author_col) or "").strip() if author_col else None
        votes = spreadsheet.coerce_int(row.get(votes_col)) if votes_col else 0
        created_at = spreadsheet.coerce_datetime(row.get(created_col)) if created_col else None

        saved = crud.upsert_raw_request(
            db,
            source=source_name,
            source_id=source_id,
            text=text_val,
            author=author or None,
            created_at=created_at,
            votes=votes or 0,
            metadata={"filename": file.filename, "row_index": idx},
        )
        if saved is None:
            skipped_dup += 1
        else:
            imported += 1

    return JSONResponse({
        "imported": imported,
        "skipped_duplicates": skipped_dup,
        "skipped_empty_text": skipped_empty,
        "total_rows": len(rows),
        "source": source_name,
    })
