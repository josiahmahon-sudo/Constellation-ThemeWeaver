"""Azure DevOps REST client: WIQL queries and work item creation."""
import base64
import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)


class ADOClient:
    def __init__(self, organization: str, project: str, pat_token: str,
                 area_path: str = None, work_item_type: str = "User Story"):
        self._org = organization
        self._project = project
        self._area_path = area_path
        self._work_item_type = work_item_type
        token = base64.b64encode(f":{pat_token}".encode()).decode()
        self._headers = {
            "Authorization": f"Basic {token}",
            "Content-Type": "application/json",
        }
        from urllib.parse import quote
        org_enc = quote(organization, safe="")
        proj_enc = quote(project, safe="")
        self._base = f"https://dev.azure.com/{org_enc}/{proj_enc}/_apis"

    async def wiql_query(self, wiql: str) -> list[dict]:
        """Run a WIQL query and return the full work items."""
        url = f"{self._base}/wit/wiql?api-version=7.1"
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                url,
                headers=self._headers,
                json={"query": wiql},
            )
            resp.raise_for_status()
            data = resp.json()

        work_item_refs = data.get("workItems", [])
        if not work_item_refs:
            return []

        ids = ",".join(str(wi["id"]) for wi in work_item_refs[:200])
        fields = ",".join([
            "System.Id",
            "System.Title",
            "System.Description",
            "System.WorkItemType",
            "System.State",
            "System.CreatedDate",
            "System.AssignedTo",
            "System.AreaPath",
            "Microsoft.VSTS.Common.Priority",
            "Microsoft.VSTS.Common.Severity",
        ])
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self._base}/wit/workitems?ids={ids}&fields={fields}&api-version=7.1",
                headers=self._headers,
            )
            resp.raise_for_status()
        return resp.json().get("value", [])

    async def create_user_story(self, title: str, description: str,
                                acceptance_criteria: str,
                                story_points: Optional[int] = None) -> dict:
        """Create a work item on the configured board and return the created item dict."""
        patch_doc = [
            {"op": "add", "path": "/fields/System.Title", "value": title},
            {"op": "add", "path": "/fields/System.Description", "value": description},
            {"op": "add", "path": "/fields/Microsoft.VSTS.Common.AcceptanceCriteria",
             "value": acceptance_criteria},
        ]
        if story_points:
            patch_doc.append({
                "op": "add",
                "path": "/fields/Microsoft.VSTS.Scheduling.StoryPoints",
                "value": story_points,
            })
        if self._area_path:
            patch_doc.append({
                "op": "add",
                "path": "/fields/System.AreaPath",
                "value": self._area_path,
            })

        wit = self._work_item_type.replace(" ", "%20")
        url = f"{self._base}/wit/workitems/${wit}?api-version=7.1"
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                url,
                headers={**self._headers, "Content-Type": "application/json-patch+json"},
                json=patch_doc,
            )
            resp.raise_for_status()
        return resp.json()
