"""Fetch recent ADO defects/bugs for the dashboard defects section."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

logger = logging.getLogger(__name__)


async def fetch_defects(ado_cfg: dict) -> list[dict]:
    """Returns list of defect dicts ready for save_defects()."""
    from integrations.ado_client import ADOClient

    lookback = ado_cfg.get("lookback_days", 7)
    since = (datetime.now(timezone.utc) - timedelta(days=lookback)).strftime("%Y-%m-%d")
    project = ado_cfg["project"]

    client = ADOClient(
        organization=ado_cfg["organization"],
        project=project,
        pat_token=ado_cfg["pat_token"],
    )

    areas = ado_cfg.get("area_paths") or ado_cfg.get("area_path")
    if isinstance(areas, str):
        areas = [areas]
    if areas:
        ors = " OR ".join(f"[System.AreaPath] UNDER '{a}'" for a in areas)
        area_clause = f"AND ({ors})"
    else:
        area_clause = ""
    wiql = f"""
        SELECT [System.Id]
        FROM WorkItems
        WHERE [System.WorkItemType] = 'Defect'
          AND [System.CreatedDate] >= '{since}'
          AND [System.TeamProject] = '{project}'
          {area_clause}
        ORDER BY [System.CreatedDate] DESC
    """

    try:
        items = await client.wiql_query(wiql)
    except Exception as exc:
        logger.error("Defect fetch failed: %s", exc)
        return []

    from urllib.parse import quote
    org = quote(ado_cfg["organization"], safe="")
    proj = quote(project, safe="")

    defects = []
    for item in items:
        fields = item.get("fields", {})
        wi_id = item["id"]
        defects.append({
            "work_item_id": wi_id,
            "title": fields.get("System.Title", ""),
            "state": fields.get("System.State"),
            "severity": fields.get("Microsoft.VSTS.Common.Severity"),
            "priority": str(fields.get("Microsoft.VSTS.Common.Priority", "")),
            "assigned_to": _extract_name(fields.get("System.AssignedTo")),
            "created_date": _parse_dt(fields.get("System.CreatedDate")),
            "ado_url": f"https://dev.azure.com/{org}/{proj}/_workitems/edit/{wi_id}",
        })

    logger.info("Fetched %d defects", len(defects))
    return defects


def _extract_name(value) -> Optional[str]:
    if isinstance(value, dict):
        return value.get("displayName")
    return str(value) if value else None


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
