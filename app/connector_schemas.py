"""Per-connector-type field schemas. Drives the Settings UI form rendering and
the secret-masking logic when sending state to the browser.
"""

# Each schema entry: (key, label, kind, required, default, help_text)
# kind: "text" | "password" | "number" | "textarea" | "list" | "json" | "checkbox" | "select"

CONNECTOR_SCHEMAS = {
    "ado": {
        "label": "Azure DevOps",
        "description": "Pull defects, optionally create stories from themes.",
        "fields": [
            ("organization", "Organization", "text", True, "", "Your ADO org slug (e.g. 'mycompany' from dev.azure.com/mycompany)."),
            ("project", "Project", "text", True, "", "Project name (e.g. 'My Product')."),
            ("pat_token", "Personal Access Token", "password", True, "", "Needs Work Items: Read (and Read/Write to publish stories)."),
            ("area_paths", "Area paths", "list", False, [], "Filter to these area paths (one per line). Leave blank for project-wide."),
            ("work_item_type", "Story type to create", "select", False, "User Story", "Used when publishing stories. Choose the WIT your process uses.", ["User Story", "Product Backlog Item", "Issue"]),
            ("lookback_days", "Lookback (days)", "number", False, 30, "How far back to look for new defects."),
        ],
    },
    "jira": {
        "label": "Jira",
        "description": "Pull issues from a Jira project (Cloud).",
        "fields": [
            ("server_url", "Site URL", "text", True, "", "e.g. https://yourcompany.atlassian.net"),
            ("email", "Account email", "text", True, "", "The email address tied to the API token."),
            ("api_token", "API token", "password", True, "", "Generate at id.atlassian.com → Security → API tokens."),
            ("jql", "JQL filter", "textarea", False, "issuetype = Bug AND created >= -30d", "Default JQL. Tighten or broaden to match your project."),
            ("max_results", "Max results per fetch", "number", False, 100, ""),
        ],
    },
    "aha": {
        "label": "Aha! Ideas",
        "description": "Pull ideas + comments from Aha.",
        "fields": [
            ("api_key", "API key", "password", True, "", "Aha → Settings → Personal → Developer → API Keys."),
            ("subdomain", "Aha subdomain (optional)", "text", False, "", "e.g. 'mycompany' from mycompany.aha.io. Leave blank for the default ope.aha.io endpoint."),
            ("max_ideas", "Max ideas per fetch", "number", False, 100, ""),
            ("fetch_comments", "Include comments", "checkbox", False, True, "Pull comments for richer AI context."),
            ("lookback_days", "Lookback (days)", "number", False, 0, "0 = all-time. Otherwise restricts to ideas created/updated in the window."),
        ],
    },
    "graph": {
        "label": "Microsoft Graph (Outlook + Teams)",
        "description": "Pull recent emails and Teams channel messages.",
        "fields": [
            ("tenant_id", "Tenant ID", "text", True, "", "Azure AD tenant GUID."),
            ("client_id", "Client ID", "text", True, "", "App registration GUID."),
            ("client_secret", "Client secret", "password", True, "", "App registration client secret value."),
            ("outlook_mailbox", "Outlook mailbox", "text", False, "", "User Principal Name to pull mail from."),
            ("outlook_lookback_days", "Outlook lookback (days)", "number", False, 7, ""),
            ("teams_channels", "Teams channels", "json", False, [], 'JSON list: [{"team_id":"…","channel_id":"…","display_name":"…"}].'),
        ],
    },
    "http": {
        "label": "Generic HTTP source",
        "description": "Any REST endpoint that returns a list of feedback items.",
        "fields": [
            ("url", "URL", "text", True, "", ""),
            ("method", "HTTP method", "select", False, "GET", "", ["GET", "POST"]),
            ("headers", "Headers (JSON)", "json", False, {}, 'e.g. {"Authorization":"Bearer XYZ"}.'),
            ("params", "Query params (JSON)", "json", False, {}, 'e.g. {"limit":100}.'),
            ("response_items_path", "Items path", "text", False, "", 'Dot-path to the array in the response, e.g. "data.results". Blank = response is the array.'),
            ("field_map", "Field map (JSON)", "json", True, {"text": "comment", "source_id": "id"}, 'Maps response fields → RawRequest fields: text, source_id, created_at, author, votes.'),
        ],
    },
}


def is_secret_field(connector_type: str, field_key: str) -> bool:
    schema = CONNECTOR_SCHEMAS.get(connector_type)
    if not schema:
        return False
    for f in schema["fields"]:
        if f[0] == field_key:
            return f[2] == "password"
    return False


def mask_secrets(connector_type: str, config: dict) -> dict:
    """Return a copy of config with secret fields replaced by '***' if present."""
    masked = {}
    for k, v in config.items():
        if is_secret_field(connector_type, k) and v:
            masked[k] = "***"
        else:
            masked[k] = v
    return masked


def merge_unmasked(connector_type: str, existing: dict, incoming: dict) -> dict:
    """If the incoming form left a secret field as '***' (UI sentinel), keep the existing value.
    Used so the UI never has to re-display real secret values to the browser."""
    out = dict(existing)
    for k, v in incoming.items():
        if is_secret_field(connector_type, k) and v == "***":
            continue  # keep existing
        out[k] = v
    return out
