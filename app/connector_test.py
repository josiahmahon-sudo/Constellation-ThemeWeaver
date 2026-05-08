"""Per-connector lightweight 'does this work' probes. Used by the Settings UI."""
import base64
import logging
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

TIMEOUT = 15.0


async def test_connector(connector_type: str, config: dict) -> dict:
    """Returns {ok: bool, message: str, detail: str|None}."""
    try:
        if connector_type == "ado":
            return await _test_ado(config)
        if connector_type == "jira":
            return await _test_jira(config)
        if connector_type == "aha":
            return await _test_aha(config)
        if connector_type == "graph":
            return await _test_graph(config)
        if connector_type == "http":
            return await _test_http(config)
        return {"ok": False, "message": f"Unknown connector type '{connector_type}'", "detail": None}
    except httpx.HTTPStatusError as exc:
        return {"ok": False, "message": f"HTTP {exc.response.status_code}", "detail": exc.response.text[:300]}
    except httpx.HTTPError as exc:
        return {"ok": False, "message": "Network error", "detail": str(exc)}
    except Exception as exc:
        logger.exception("Connector test crashed")
        return {"ok": False, "message": "Unexpected error", "detail": str(exc)}


async def _test_ado(cfg: dict) -> dict:
    org = quote(cfg["organization"], safe="")
    proj = quote(cfg["project"], safe="")
    token = base64.b64encode(f":{cfg['pat_token']}".encode()).decode()
    headers = {"Authorization": f"Basic {token}"}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        r = await client.get(f"https://dev.azure.com/{org}/_apis/projects/{proj}?api-version=7.1", headers=headers)
        if r.status_code == 200:
            return {"ok": True, "message": f"Connected to project '{cfg['project']}'", "detail": None}
        return {"ok": False, "message": f"HTTP {r.status_code}", "detail": r.text[:300]}


async def _test_jira(cfg: dict) -> dict:
    server = cfg["server_url"].rstrip("/")
    auth = base64.b64encode(f"{cfg['email']}:{cfg['api_token']}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}", "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        r = await client.get(f"{server}/rest/api/3/myself", headers=headers)
        if r.status_code == 200:
            data = r.json()
            return {"ok": True, "message": f"Authenticated as {data.get('displayName', cfg['email'])}", "detail": None}
        return {"ok": False, "message": f"HTTP {r.status_code}", "detail": r.text[:300]}


async def _test_aha(cfg: dict) -> dict:
    sub = cfg.get("subdomain", "").strip()
    base = f"https://{sub}.aha.io" if sub else "https://ope.aha.io"
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        r = await client.get(f"{base}/api/v1/me", headers=headers)
        if r.status_code == 200:
            data = r.json()
            user = data.get("user", {})
            return {"ok": True, "message": f"Authenticated as {user.get('email') or user.get('name') or 'OK'}", "detail": None}
        return {"ok": False, "message": f"HTTP {r.status_code}", "detail": r.text[:300]}


async def _test_graph(cfg: dict) -> dict:
    try:
        import msal
    except ImportError:
        return {"ok": False, "message": "msal package not installed", "detail": None}
    authority = f"https://login.microsoftonline.com/{cfg['tenant_id']}"
    app = msal.ConfidentialClientApplication(
        client_id=cfg["client_id"],
        client_credential=cfg["client_secret"],
        authority=authority,
    )
    result = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" in result:
        return {"ok": True, "message": "Tenant token acquired", "detail": None}
    return {"ok": False, "message": result.get("error", "Token error"), "detail": result.get("error_description", "")[:300]}


async def _test_http(cfg: dict) -> dict:
    method = (cfg.get("method") or "GET").upper()
    headers = cfg.get("headers") or {}
    params = cfg.get("params") or {}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        r = await client.request(method, cfg["url"], headers=headers, params=params)
        if r.status_code < 400:
            return {"ok": True, "message": f"HTTP {r.status_code}", "detail": f"~{len(r.content)} bytes"}
        return {"ok": False, "message": f"HTTP {r.status_code}", "detail": r.text[:300]}
