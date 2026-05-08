"""Orchestrates the full pipeline: fetch → extract → cluster → summarize → save."""
import asyncio
import logging
import os
import sys
from datetime import datetime

import yaml
import anthropic

# Ensure project root is on path when run as __main__
if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from connectors.registry import build_connectors
from db.database import SessionLocal, init_db
from db import crud
from pipeline.extractor import extract_requests
from pipeline.clusterer import cluster_requests
from pipeline.summarizer import summarize_theme
from pipeline.theme_assigner import assign_to_existing_themes

logger = logging.getLogger(__name__)


def load_config() -> dict:
    """Build runtime config from the DB-backed settings tables."""
    from app.config_loader import load_config as load_from_db
    db = SessionLocal()
    try:
        return load_from_db(db)
    finally:
        db.close()


async def run_pipeline(config: dict = None) -> dict:
    if config is None:
        config = load_config()

    init_db()
    db = SessionLocal()

    ant_cfg = config.get("anthropic", {})
    ai_client = anthropic.AsyncAnthropic(api_key=ant_cfg["api_key"])
    model = ant_cfg.get("model", "claude-sonnet-4-6")

    run = crud.create_pipeline_run(db)
    run_id = run.id
    logger.info("Pipeline run #%d started", run_id)

    counts = {"raw_fetched": 0, "extracted_count": 0, "themes_count": 0}

    try:
        # ── Step 1: Fetch from all sources ────────────────────────────────────
        connectors = build_connectors(config)
        new_raw: list = []
        for connector in connectors:
            try:
                items = await connector.fetch()
            except Exception as exc:
                logger.error("[%s] fetch error: %s", connector.name, exc)
                continue

            for item in items:
                saved = crud.upsert_raw_request(
                    db,
                    source=item.source,
                    source_id=item.source_id,
                    text=item.text,
                    author=item.author,
                    created_at=item.created_at,
                    votes=item.votes,
                    metadata=item.metadata,
                    pipeline_run_id=run_id,
                )
                if saved:
                    new_raw.append(saved)

        # Pick up any RawRequests already in the DB that were never extracted —
        # e.g. spreadsheet uploads (which write directly to RawRequest, no connector
        # involved) or leftovers from a failed prior run.
        seen_ids = {r.id for r in new_raw}
        orphans = crud.get_unextracted_raw_requests(db)
        added_orphans = 0
        for r in orphans:
            if r.id not in seen_ids:
                new_raw.append(r)
                added_orphans += 1
        if added_orphans:
            logger.info("Picked up %d previously-unextracted raw requests", added_orphans)

        counts["raw_fetched"] = len(new_raw)
        logger.info("Fetched %d new raw requests", len(new_raw))

        # ── Step 2: Extract feature requests ──────────────────────────────────
        # Sources that are dedicated idea/request tools — each item IS a feature
        # request already, so skip Claude extraction and pass through directly.
        PASSTHROUGH_SOURCES = {"aha", "feature_portal"}

        passthrough_raw = [r for r in new_raw if r.source in PASSTHROUGH_SOURCES]
        needs_extraction = [r for r in new_raw if r.source not in PASSTHROUGH_SOURCES]

        all_extracted_ids = []
        extracted_lookup: dict[int, dict] = {}

        # Auto-extract passthrough items (no Claude call needed)
        for r in passthrough_raw:
            # Use first line as the feature request title, rest as pain/context
            lines = r.text.strip().split("\n\n", 1)
            feature_request = lines[0].strip()[:500]
            user_pain = lines[1].strip()[:500] if len(lines) > 1 else None
            saved_exts = crud.save_extracted_requests(
                db, r.id,
                [{"feature_request": feature_request, "user_pain": user_pain, "confidence": 1.0}],
                run_id,
            )
            for ext in saved_exts:
                all_extracted_ids.append(ext.id)
                extracted_lookup[ext.id] = {
                    "feature_request": ext.feature_request,
                    "user_pain": ext.user_pain,
                    "source": r.source,
                    "votes": r.votes,
                }

        # Run Claude extractor on unstructured sources (email, teams, ADO, etc.)
        if needs_extraction:
            raw_texts = [
                {"id": r.id, "source": r.source, "text": r.text[:2000]}
                for r in needs_extraction
            ]
            extraction_results = await extract_requests(ai_client, model, raw_texts)

            for result in extraction_results:
                raw_id = result.get("raw_id")
                raw_obj = next((r for r in needs_extraction if r.id == raw_id), None)
                if not raw_obj:
                    continue
                saved_exts = crud.save_extracted_requests(
                    db, raw_id, result.get("extractions", []), run_id
                )
                for ext in saved_exts:
                    all_extracted_ids.append(ext.id)
                    extracted_lookup[ext.id] = {
                        "feature_request": ext.feature_request,
                        "user_pain": ext.user_pain,
                        "source": raw_obj.source,
                        "votes": 0,
                    }

        counts["extracted_count"] = len(all_extracted_ids)
        logger.info("Extracted %d feature requests", len(all_extracted_ids))

        # ── Step 3: Assign new requests to existing themes (or mark unassigned) ──
        touched_theme_ids: set[int] = set()
        new_themes_created = 0

        if all_extracted_ids:
            new_items = [{"id": eid, **extracted_lookup[eid]} for eid in all_extracted_ids]

            existing_themes = crud.get_active_themes(db)
            existing_brief = [
                {"id": t.id, "title": t.title, "description": t.description}
                for t in existing_themes
            ]
            assignments = await assign_to_existing_themes(
                ai_client, model, existing_brief, new_items
            )

            unassigned_ids: list[int] = []
            for a in assignments:
                tid = a.get("theme_id")
                ext_id = a["ext_id"]
                if tid:
                    crud.link_theme_requests(db, tid, [ext_id])
                    touched_theme_ids.add(tid)
                else:
                    unassigned_ids.append(ext_id)
            logger.info(
                "Assigned %d to existing themes; %d need new clusters",
                len(all_extracted_ids) - len(unassigned_ids),
                len(unassigned_ids),
            )

            # ── Step 4: Cluster the unassigned into new themes ──────────────────
            if unassigned_ids:
                spillover = [{"id": eid, **extracted_lookup[eid]} for eid in unassigned_ids]
                clusters = await cluster_requests(ai_client, model, spillover)
                logger.info("Created %d new themes from spillover", len(clusters))
                for cluster in clusters:
                    reach = cluster.get("rice_reach")
                    impact = cluster.get("rice_impact")
                    confidence = cluster.get("rice_confidence")
                    effort = cluster.get("rice_effort")
                    rice_score = None
                    if all(v is not None for v in [reach, impact, confidence, effort]) and effort > 0:
                        rice_score = round((reach * impact * confidence) / effort, 1)
                    theme = crud.save_theme(
                        db,
                        title=cluster["title"],
                        description=cluster["description"],
                        priority_signal=cluster.get("priority_signal", "medium"),
                        pipeline_run_id=run_id,
                        rice_reach=reach,
                        rice_impact=impact,
                        rice_confidence=confidence,
                        rice_effort=effort,
                        rice_score=rice_score,
                    )
                    req_ids = [
                        eid for eid in cluster.get("request_ids", [])
                        if eid in extracted_lookup
                    ]
                    crud.link_theme_requests(db, theme.id, req_ids)
                    touched_theme_ids.add(theme.id)
                    new_themes_created += 1

        # ── Step 4b: Refresh stats + summary for every touched theme ────────────
        for tid in touched_theme_ids:
            theme = crud.get_theme(db, tid)
            if not theme:
                continue
            stats = crud.recompute_theme_stats(db, tid)
            summary = await summarize_theme(
                ai_client, model,
                theme.title, theme.description, stats["sample_requests"]
            )
            crud.update_theme_summary(
                db, tid, summary, stats["request_count"], stats["source_breakdown"]
            )

        counts["themes_count"] = new_themes_created
        counts["themes_touched"] = len(touched_theme_ids)

        # ── Step 5: Defects ────────────────────────────────────────────────────
        ado_cfg = config.get("azure_devops", {})
        if _is_configured(ado_cfg, ["organization", "project", "pat_token"]):
            from pipeline.defect_fetcher import fetch_defects
            defects = await fetch_defects(ado_cfg)
            if defects:
                crud.save_defects(db, defects, run_id)
            counts["defects_count"] = len(defects)
            logger.info("Fetched %d defects", len(defects))

        # ── Step 6: Email summaries ────────────────────────────────────────────
        graph_cfg = config.get("microsoft_graph", {})
        if _is_configured(graph_cfg, ["tenant_id", "client_id", "client_secret"]):
            from pipeline.email_processor import process_emails
            email_summaries = await process_emails(ai_client, model, graph_cfg)
            if email_summaries:
                crud.save_email_summaries(db, email_summaries, run_id)
            counts["emails_count"] = len(email_summaries)
            logger.info("Processed %d email summaries", len(email_summaries))

            # ── Step 7: Teams summaries ────────────────────────────────────────
            from pipeline.teams_processor import process_teams
            teams_summaries = await process_teams(ai_client, model, graph_cfg)
            if teams_summaries:
                crud.save_teams_summaries(db, teams_summaries, run_id)
            counts["teams_channels"] = len(teams_summaries)
            logger.info("Processed %d Teams channel summaries", len(teams_summaries))

        crud.finish_pipeline_run(db, run_id, "success", counts)
        logger.info("Pipeline run #%d complete: %s", run_id, counts)

    except Exception as exc:
        logger.exception("Pipeline run #%d failed", run_id)
        crud.finish_pipeline_run(db, run_id, "failed", counts, error=str(exc))
        raise
    finally:
        db.close()

    return counts


def _is_configured(cfg: dict, required_keys: list) -> bool:
    return all(
        cfg.get(k) and not str(cfg[k]).startswith("your-")
        for k in required_keys
    )


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(
                os.path.join(os.path.dirname(__file__), "..", "logs",
                             f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
            ),
        ],
    )
    asyncio.run(run_pipeline())


if __name__ == "__main__":
    main()
