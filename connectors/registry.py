"""Builds the list of enabled connectors from config.yaml."""
import logging
from typing import Any

from connectors.base import BaseConnector
from connectors.http_connector import HttpConnector

logger = logging.getLogger(__name__)


def build_connectors(config: dict) -> list[BaseConnector]:
    connectors: list[BaseConnector] = []

    # HTTP connectors (NPS, portal, etc.)
    for cfg in config.get("http_connectors", []):
        if cfg.get("enabled", True):
            connectors.append(HttpConnector(cfg))
            logger.debug("Registered HTTP connector: %s", cfg["name"])

    # Microsoft Graph connectors — only if credentials are configured
    graph_cfg = config.get("microsoft_graph", {})
    if _is_configured(graph_cfg, ["tenant_id", "client_id", "client_secret"]):
        try:
            from connectors.outlook import OutlookConnector
            connectors.append(OutlookConnector(graph_cfg))
        except ImportError as e:
            logger.warning("Outlook connector unavailable: %s", e)

        try:
            from connectors.teams import TeamsConnector
            connectors.append(TeamsConnector(graph_cfg))
        except ImportError as e:
            logger.warning("Teams connector unavailable: %s", e)

    # Aha! Ideas connector — only if api_key is configured
    aha_cfg = config.get("aha", {})
    if _is_configured(aha_cfg, ["api_key"]):
        try:
            from connectors.aha import AhaConnector
            connectors.append(AhaConnector(aha_cfg))
        except ImportError as e:
            logger.warning("Aha connector unavailable: %s", e)


    logger.info("Active connectors: %s", [c.name for c in connectors])
    return connectors


def _is_configured(cfg: dict, required_keys: list[str]) -> bool:
    return all(
        cfg.get(k) and not str(cfg[k]).startswith("your-")
        for k in required_keys
    )
