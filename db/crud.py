import json
from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session
from db.models import (
    RawRequest, ExtractedRequest, Theme, ThemeRequest,
    ADOStory, Mockup, PipelineRun,
    DefectSnapshot, EmailSummary, TeamsSummary,
    AppSetting, ConnectorConfig,
)
from app.settings_crypto import encrypt, decrypt


# ── Pipeline Runs ──────────────────────────────────────────────────────────────

def create_pipeline_run(db: Session) -> PipelineRun:
    run = PipelineRun(status="running")
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def finish_pipeline_run(db: Session, run_id: int, status: str, counts: dict, error: str = None):
    run = db.query(PipelineRun).filter(PipelineRun.id == run_id).first()
    if run:
        run.finished_at = datetime.utcnow()
        run.status = status
        run.raw_fetched = counts.get("raw_fetched", 0)
        run.extracted_count = counts.get("extracted_count", 0)
        run.themes_count = counts.get("themes_count", 0)
        run.error = error
        db.commit()


def get_recent_runs(db: Session, limit: int = 10) -> list[PipelineRun]:
    return (
        db.query(PipelineRun)
        .order_by(PipelineRun.started_at.desc())
        .limit(limit)
        .all()
    )


# ── Raw Requests ───────────────────────────────────────────────────────────────

def raw_request_exists(db: Session, source: str, source_id: str) -> bool:
    return (
        db.query(RawRequest)
        .filter(RawRequest.source == source, RawRequest.source_id == source_id)
        .first()
    ) is not None


def upsert_raw_request(db: Session, source: str, source_id: str, text: str,
                       author: str = None, created_at: datetime = None,
                       votes: int = 0, metadata: dict = None,
                       pipeline_run_id: int = None) -> Optional[RawRequest]:
    """Returns new RawRequest if inserted, None if already existed."""
    if raw_request_exists(db, source, source_id):
        return None
    req = RawRequest(
        source=source,
        source_id=source_id,
        text=text,
        author=author,
        created_at=created_at,
        votes=votes,
        metadata_=metadata,
        pipeline_run_id=pipeline_run_id,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


def get_unextracted_raw_requests(db: Session, run_id: int) -> list[RawRequest]:
    """Raw requests from this run that have no extracted children yet."""
    extracted_raw_ids = (
        db.query(ExtractedRequest.raw_request_id)
        .filter(ExtractedRequest.pipeline_run_id == run_id)
        .subquery()
    )
    return (
        db.query(RawRequest)
        .filter(RawRequest.pipeline_run_id == run_id)
        .filter(~RawRequest.id.in_(extracted_raw_ids))
        .all()
    )


def get_raw_requests_for_run(db: Session, run_id: int) -> list[RawRequest]:
    return db.query(RawRequest).filter(RawRequest.pipeline_run_id == run_id).all()


# ── Extracted Requests ─────────────────────────────────────────────────────────

def save_extracted_requests(db: Session, raw_request_id: int, extractions: list[dict],
                            pipeline_run_id: int) -> list[ExtractedRequest]:
    saved = []
    for item in extractions:
        ext = ExtractedRequest(
            raw_request_id=raw_request_id,
            feature_request=item.get("feature_request", ""),
            user_pain=item.get("user_pain"),
            confidence=item.get("confidence", 0.5),
            pipeline_run_id=pipeline_run_id,
        )
        db.add(ext)
        saved.append(ext)
    db.commit()
    for e in saved:
        db.refresh(e)
    return saved


def get_extracted_requests_for_run(db: Session, run_id: int) -> list[ExtractedRequest]:
    return (
        db.query(ExtractedRequest)
        .filter(ExtractedRequest.pipeline_run_id == run_id)
        .all()
    )


# ── Themes ─────────────────────────────────────────────────────────────────────

def save_theme(db: Session, title: str, description: str, priority_signal: str,
               pipeline_run_id: int,
               rice_reach: float = None, rice_impact: float = None,
               rice_confidence: float = None, rice_effort: float = None,
               rice_score: float = None) -> Theme:
    theme = Theme(
        title=title,
        description=description,
        priority_signal=priority_signal,
        pipeline_run_id=pipeline_run_id,
        rice_reach=rice_reach,
        rice_impact=rice_impact,
        rice_confidence=rice_confidence,
        rice_effort=rice_effort,
        rice_score=rice_score,
    )
    db.add(theme)
    db.commit()
    db.refresh(theme)
    return theme


def update_theme_summary(db: Session, theme_id: int, summary: str,
                         request_count: int, source_breakdown: dict):
    theme = db.query(Theme).filter(Theme.id == theme_id).first()
    if theme:
        theme.summary = summary
        theme.request_count = request_count
        theme.source_breakdown = source_breakdown
        db.commit()


def link_theme_requests(db: Session, theme_id: int, extracted_ids: list[int]):
    for eid in extracted_ids:
        link = ThemeRequest(theme_id=theme_id, extracted_request_id=eid)
        db.add(link)
    db.commit()


def get_themes_for_run(db: Session, run_id: int) -> list[Theme]:
    return (
        db.query(Theme)
        .filter(Theme.pipeline_run_id == run_id)
        .order_by(Theme.priority_signal, Theme.request_count.desc())
        .all()
    )


def get_latest_run_themes(db: Session) -> list[Theme]:
    latest_run = (
        db.query(PipelineRun)
        .filter(PipelineRun.status == "success")
        .order_by(PipelineRun.finished_at.desc())
        .first()
    )
    if not latest_run:
        return []
    return get_themes_for_run(db, latest_run.id)


def get_active_themes(db: Session) -> list[Theme]:
    """All themes that currently have at least one linked request, ranked by RICE."""
    return (
        db.query(Theme)
        .filter(Theme.request_count > 0)
        .order_by(Theme.rice_score.desc().nullslast(), Theme.request_count.desc())
        .all()
    )


def recompute_theme_stats(db: Session, theme_id: int) -> dict:
    """Rebuild request_count, source_breakdown, and a sample list from current links."""
    rows = (
        db.query(RawRequest.source, ExtractedRequest.feature_request)
        .join(ExtractedRequest, RawRequest.id == ExtractedRequest.raw_request_id)
        .join(ThemeRequest, ExtractedRequest.id == ThemeRequest.extracted_request_id)
        .filter(ThemeRequest.theme_id == theme_id)
        .all()
    )
    source_breakdown: dict[str, int] = {}
    samples: list[str] = []
    for source, feature in rows:
        source_breakdown[source] = source_breakdown.get(source, 0) + 1
        if len(samples) < 10:
            samples.append(feature)
    return {
        "request_count": len(rows),
        "source_breakdown": source_breakdown,
        "sample_requests": samples,
    }


def get_theme(db: Session, theme_id: int) -> Optional[Theme]:
    return db.query(Theme).filter(Theme.id == theme_id).first()


def get_theme_raw_requests(db: Session, theme_id: int) -> list[RawRequest]:
    return (
        db.query(RawRequest)
        .join(ExtractedRequest, RawRequest.id == ExtractedRequest.raw_request_id)
        .join(ThemeRequest, ExtractedRequest.id == ThemeRequest.extracted_request_id)
        .filter(ThemeRequest.theme_id == theme_id)
        .distinct()
        .all()
    )


# ── Ad-hoc / cross-source search ──────────────────────────────────────────────

def search_related_requests(db: Session, keywords: list[str],
                            limit: int = 10) -> list[RawRequest]:
    """Full-text keyword search across raw requests for ad-hoc enrichment."""
    if not keywords:
        return []
    from sqlalchemy import or_
    filters = [
        RawRequest.text.ilike(f"%{kw}%")
        for kw in keywords[:6]
        if len(kw) > 3
    ]
    if not filters:
        return []
    return (
        db.query(RawRequest)
        .filter(or_(*filters))
        .order_by(RawRequest.votes.desc(), RawRequest.fetched_at.desc())
        .limit(limit)
        .all()
    )


# ── ADO Stories ────────────────────────────────────────────────────────────────

def save_ado_story(db: Session, theme_id: int, title: str, description: str,
                   acceptance_criteria: str, story_points: int) -> ADOStory:
    story = ADOStory(
        theme_id=theme_id,
        title=title,
        description=description,
        acceptance_criteria=acceptance_criteria,
        story_points=story_points,
    )
    db.add(story)
    db.commit()
    db.refresh(story)
    return story


def update_ado_story_with_work_item(db: Session, story_id: int,
                                    work_item_id: int, url: str):
    story = db.query(ADOStory).filter(ADOStory.id == story_id).first()
    if story:
        story.ado_work_item_id = work_item_id
        story.ado_url = url
        db.commit()


def get_ado_story_for_theme(db: Session, theme_id: int) -> Optional[ADOStory]:
    return (
        db.query(ADOStory)
        .filter(ADOStory.theme_id == theme_id)
        .order_by(ADOStory.created_at.desc())
        .first()
    )


def get_ado_stories_for_theme(db: Session, theme_id: int) -> list[ADOStory]:
    return (
        db.query(ADOStory)
        .filter(ADOStory.theme_id == theme_id)
        .order_by(ADOStory.created_at.asc())
        .all()
    )


def save_ado_stories_bulk(db: Session, theme_id: int,
                          stories: list[dict]) -> list[ADOStory]:
    saved = []
    for s in stories:
        story = ADOStory(
            theme_id=theme_id,
            title=s["title"],
            description=s.get("description", ""),
            acceptance_criteria=s.get("acceptance_criteria", ""),
            story_points=s.get("story_points", 5),
        )
        db.add(story)
        saved.append(story)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


# ── Mockups ────────────────────────────────────────────────────────────────────

def save_mockup(db: Session, theme_id: int, html_content: str,
                story_id: int = None) -> Mockup:
    mockup = Mockup(theme_id=theme_id, story_id=story_id, html_content=html_content)
    db.add(mockup)
    db.commit()
    db.refresh(mockup)
    return mockup


def get_mockup(db: Session, mockup_id: int) -> Optional[Mockup]:
    return db.query(Mockup).filter(Mockup.id == mockup_id).first()


def get_mockup_for_theme(db: Session, theme_id: int) -> Optional[Mockup]:
    return (
        db.query(Mockup)
        .filter(Mockup.theme_id == theme_id)
        .order_by(Mockup.created_at.desc())
        .first()
    )


def get_mockup_for_story(db: Session, story_id: int) -> Optional[Mockup]:
    return (
        db.query(Mockup)
        .filter(Mockup.story_id == story_id)
        .order_by(Mockup.created_at.desc())
        .first()
    )


# ── Defect Snapshots ───────────────────────────────────────────────────────────

def save_defects(db: Session, defects: list[dict], pipeline_run_id: int) -> list[DefectSnapshot]:
    saved = []
    for d in defects:
        obj = DefectSnapshot(
            pipeline_run_id=pipeline_run_id,
            work_item_id=d["work_item_id"],
            title=d["title"],
            state=d.get("state"),
            severity=d.get("severity"),
            priority=d.get("priority"),
            assigned_to=d.get("assigned_to"),
            created_date=d.get("created_date"),
            ado_url=d.get("ado_url"),
        )
        db.add(obj)
        saved.append(obj)
    db.commit()
    return saved


def get_defects_for_latest_run(db: Session) -> list[DefectSnapshot]:
    latest = (
        db.query(PipelineRun)
        .filter(PipelineRun.status == "success")
        .order_by(PipelineRun.finished_at.desc())
        .first()
    )
    if not latest:
        return []
    return (
        db.query(DefectSnapshot)
        .filter(DefectSnapshot.pipeline_run_id == latest.id)
        .order_by(DefectSnapshot.created_date.desc())
        .all()
    )


# ── Email Summaries ────────────────────────────────────────────────────────────

def save_email_summaries(db: Session, summaries: list[dict], pipeline_run_id: int):
    for s in summaries:
        obj = EmailSummary(
            pipeline_run_id=pipeline_run_id,
            source_id=s["source_id"],
            subject=s.get("subject"),
            from_address=s.get("from_address"),
            received_at=s.get("received_at"),
            summary=s.get("summary"),
            needs_response=s.get("needs_response", False),
            response_reason=s.get("response_reason"),
        )
        db.add(obj)
    db.commit()


def get_email_summaries_for_latest_run(db: Session) -> list[EmailSummary]:
    latest = (
        db.query(PipelineRun)
        .filter(PipelineRun.status == "success")
        .order_by(PipelineRun.finished_at.desc())
        .first()
    )
    if not latest:
        return []
    return (
        db.query(EmailSummary)
        .filter(EmailSummary.pipeline_run_id == latest.id)
        .order_by(EmailSummary.needs_response.desc(), EmailSummary.received_at.desc())
        .all()
    )


# ── Teams Summaries ────────────────────────────────────────────────────────────

def save_teams_summaries(db: Session, summaries: list[dict], pipeline_run_id: int):
    for s in summaries:
        obj = TeamsSummary(
            pipeline_run_id=pipeline_run_id,
            channel_display_name=s["channel_display_name"],
            summary=s.get("summary"),
            message_count=s.get("message_count", 0),
            period_start=s.get("period_start"),
            period_end=s.get("period_end"),
        )
        db.add(obj)
    db.commit()


def get_teams_summaries_for_latest_run(db: Session) -> list[TeamsSummary]:
    latest = (
        db.query(PipelineRun)
        .filter(PipelineRun.status == "success")
        .order_by(PipelineRun.finished_at.desc())
        .first()
    )
    if not latest:
        return []
    return (
        db.query(TeamsSummary)
        .filter(TeamsSummary.pipeline_run_id == latest.id)
        .all()
    )


# ── App Settings (encrypted key/value) ────────────────────────────────────────

def get_unextracted_raw_requests(db: Session) -> list[RawRequest]:
    """RawRequests that have no ExtractedRequest yet — e.g. spreadsheet uploads
    or leftovers from a partially-failed prior run."""
    return (
        db.query(RawRequest)
        .outerjoin(ExtractedRequest, RawRequest.id == ExtractedRequest.raw_request_id)
        .filter(ExtractedRequest.id.is_(None))
        .all()
    )


def get_setting(db: Session, key: str) -> Optional[str]:
    row = db.query(AppSetting).filter(AppSetting.key == key).first()
    if not row or not row.value_encrypted:
        return None
    return decrypt(row.value_encrypted)


def set_setting(db: Session, key: str, value: Optional[str]) -> None:
    row = db.query(AppSetting).filter(AppSetting.key == key).first()
    enc = encrypt(value) if value else None
    if row:
        row.value_encrypted = enc
    else:
        db.add(AppSetting(key=key, value_encrypted=enc))
    db.commit()


def get_all_settings(db: Session) -> dict[str, str]:
    return {r.key: decrypt(r.value_encrypted) if r.value_encrypted else ""
            for r in db.query(AppSetting).all()}


# ── Connector Configs ─────────────────────────────────────────────────────────

def list_connectors(db: Session, enabled_only: bool = False) -> list[dict]:
    q = db.query(ConnectorConfig)
    if enabled_only:
        q = q.filter(ConnectorConfig.enabled == True)  # noqa: E712
    rows = q.order_by(ConnectorConfig.connector_type, ConnectorConfig.id).all()
    out = []
    for r in rows:
        cfg = {}
        if r.config_json_encrypted:
            try:
                cfg = json.loads(decrypt(r.config_json_encrypted))
            except (ValueError, TypeError):
                cfg = {}
        out.append({
            "id": r.id,
            "type": r.connector_type,
            "name": r.name,
            "enabled": r.enabled,
            "config": cfg,
        })
    return out


def get_connector(db: Session, connector_id: int) -> Optional[dict]:
    matches = [c for c in list_connectors(db) if c["id"] == connector_id]
    return matches[0] if matches else None


def save_connector(db: Session, connector_type: str, name: str, enabled: bool,
                   config: dict, connector_id: Optional[int] = None) -> int:
    encrypted = encrypt(json.dumps(config))
    if connector_id:
        row = db.query(ConnectorConfig).filter(ConnectorConfig.id == connector_id).first()
        if not row:
            raise ValueError(f"connector {connector_id} not found")
        row.connector_type = connector_type
        row.name = name
        row.enabled = enabled
        row.config_json_encrypted = encrypted
    else:
        row = ConnectorConfig(
            connector_type=connector_type,
            name=name,
            enabled=enabled,
            config_json_encrypted=encrypted,
        )
        db.add(row)
    db.commit()
    db.refresh(row)
    return row.id


def delete_connector(db: Session, connector_id: int) -> None:
    db.query(ConnectorConfig).filter(ConnectorConfig.id == connector_id).delete()
    db.commit()
