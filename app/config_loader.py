"""Build a runtime config dict (matching the legacy yaml shape) from the DB.

Single source of truth for the pipeline and connector registry.
Connector types recognized: ado, jira, aha, graph, http, spreadsheet.
For singleton-style sources (ado, jira, aha, graph), the first enabled row wins.
HTTP and spreadsheet sources can have multiple rows.
"""
from sqlalchemy.orm import Session

from db import crud


def get_runtime_config() -> dict:
    """Open a session and return the current runtime config. Use from request handlers."""
    from db.database import SessionLocal
    db = SessionLocal()
    try:
        return load_config(db)
    finally:
        db.close()


def load_config(db: Session) -> dict:
    config: dict = {
        "anthropic": {
            "api_key": crud.get_setting(db, "anthropic.api_key") or "",
            "model": crud.get_setting(db, "anthropic.model") or "claude-sonnet-4-6",
        },
        "azure_devops": {},
        "jira": {},
        "aha": {},
        "microsoft_graph": {},
        "http_connectors": [],
        "spreadsheet_sources": [],
    }

    seen_singleton: set[str] = set()
    for c in crud.list_connectors(db, enabled_only=True):
        t = c["type"]
        cfg = c["config"] or {}
        cfg.setdefault("name", c["name"])
        if t == "ado" and "ado" not in seen_singleton:
            config["azure_devops"] = cfg
            seen_singleton.add("ado")
        elif t == "jira" and "jira" not in seen_singleton:
            config["jira"] = cfg
            seen_singleton.add("jira")
        elif t == "aha" and "aha" not in seen_singleton:
            config["aha"] = cfg
            seen_singleton.add("aha")
        elif t == "graph" and "graph" not in seen_singleton:
            config["microsoft_graph"] = cfg
            seen_singleton.add("graph")
        elif t == "http":
            config["http_connectors"].append(cfg)
        elif t == "spreadsheet":
            config["spreadsheet_sources"].append({**cfg, "connector_id": c["id"]})

    return config
