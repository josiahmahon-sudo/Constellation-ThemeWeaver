"""Shared MSAL token acquisition for Microsoft Graph API."""
import logging
from typing import Optional

import msal
import httpx

logger = logging.getLogger(__name__)

GRAPH_BASE = "https://graph.microsoft.com/v1.0"
SCOPES = ["https://graph.microsoft.com/.default"]


class GraphClient:
    def __init__(self, tenant_id: str, client_id: str, client_secret: str):
        self._app = msal.ConfidentialClientApplication(
            client_id=client_id,
            client_credential=client_secret,
            authority=f"https://login.microsoftonline.com/{tenant_id}",
        )
        self._token: Optional[str] = None

    def _get_token(self) -> str:
        result = self._app.acquire_token_for_client(scopes=SCOPES)
        if "access_token" not in result:
            raise RuntimeError(f"MSAL token error: {result.get('error_description')}")
        return result["access_token"]

    async def get(self, path: str, params: dict = None) -> dict:
        token = self._get_token()
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{GRAPH_BASE}{path}",
                headers={"Authorization": f"Bearer {token}"},
                params=params or {},
            )
            resp.raise_for_status()
            return resp.json()

    async def get_all_pages(self, path: str, params: dict = None) -> list[dict]:
        """Follow @odata.nextLink pagination and return all items."""
        items = []
        data = await self.get(path, params)
        items.extend(data.get("value", []))
        while next_link := data.get("@odata.nextLink"):
            token = self._get_token()
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    next_link,
                    headers={"Authorization": f"Bearer {token}"},
                )
                resp.raise_for_status()
                data = resp.json()
            items.extend(data.get("value", []))
        return items
