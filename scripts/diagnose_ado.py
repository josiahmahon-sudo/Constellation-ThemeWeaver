"""One-off diagnostic: what work item types live under our area path?

Lists distinct work item types with counts (last 30 days) so we can confirm
whether 'Defect' is actually the right type filter for the Ideal board.
"""
import asyncio
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from integrations.ado_client import ADOClient


async def main():
    cfg_path = os.path.join(os.path.dirname(__file__), "..", "config.yaml")
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)["azure_devops"]

    client = ADOClient(
        organization=cfg["organization"],
        project=cfg["project"],
        pat_token=cfg["pat_token"],
    )

    since = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
    area = cfg.get("area_path")
    area_clause = f"AND [System.AreaPath] UNDER '{area}'" if area else ""

    wiql = f"""
        SELECT [System.Id]
        FROM WorkItems
        WHERE [System.CreatedDate] >= '{since}'
          AND [System.TeamProject] = '{cfg["project"]}'
          {area_clause}
        ORDER BY [System.CreatedDate] DESC
    """
    print(f"Querying last 30 days under area: {area or '(no filter)'}")
    items = await client.wiql_query(wiql)
    print(f"Total items returned: {len(items)}\n")

    types = Counter()
    bug_like = []
    for it in items:
        f = it.get("fields", {})
        t = f.get("System.WorkItemType", "?")
        types[t] += 1
        if t.lower() in {"bug", "defect", "issue"} and len(bug_like) < 5:
            bug_like.append((it["id"], t, f.get("System.Title", "")[:80]))

    print("Work item type counts:")
    for t, n in types.most_common():
        print(f"  {n:>4}  {t}")

    if bug_like:
        print("\nSample bug/defect-like items:")
        for wid, t, title in bug_like:
            print(f"  [{t}] #{wid}  {title}")


if __name__ == "__main__":
    asyncio.run(main())
