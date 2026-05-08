# Constellation ThemeWeaver

A FastAPI application that collects customer and internal feedback from multiple sources, clusters it into themes, and automatically generates user stories in Azure DevOps.

## What it does

1. **Ingests feedback** from Outlook email, Microsoft Teams channels, Azure DevOps, Aha!, and any HTTP endpoint you configure.
2. **Clusters and summarizes** that feedback using Claude to surface recurring themes.
3. **Generates user stories** — complete with acceptance criteria and mockup suggestions — and pushes them directly to your ADO board.
4. **Web dashboard** lets the team review themes, preview stories, tweak settings, and trigger runs on demand.

## Prerequisites

- Python 3.10+
- Access to an Anthropic API key (`claude-sonnet-4-6` or later)
- An Azure DevOps project (for story creation)
- Optionally: Microsoft 365 credentials for Outlook/Teams ingestion, Aha! credentials

## Setup

### 1. Clone and install dependencies

```bash
git clone <repo-url>
cd Constellation-ThemeWeaver
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Create your config file

```bash
cp config.example.yaml config.yaml
```

Edit `config.yaml` and fill in your credentials:

| Section | What to fill in |
|---|---|
| `anthropic` | Your Anthropic API key and preferred model |
| `azure_devops` | Organization, project, PAT token, area path, work item type |
| `microsoft_graph` | Tenant ID, client ID/secret, mailbox address, Teams channel IDs |
| `http_connectors` | Any additional HTTP sources (NPS tools, feature portals, etc.) |
| `server` | Host and port for the web UI (defaults to `127.0.0.1:8080`) |

`config.yaml` is gitignored — it will never be committed.

### 3. (Optional) Seed demo data

```bash
python seed_demo.py
```

This populates the database with sample feedback so you can explore the UI without live connectors.

### 4. Start the server

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
```

Open [http://localhost:8080](http://localhost:8080) in your browser.

## Running the daily pipeline

The pipeline fetches fresh feedback, re-clusters themes, and can push new stories to ADO. Run it manually:

```bash
python -m pipeline.runner
```

Or schedule it via the included Windows batch file:

```
run_daily.bat
```

You can also trigger a run from the web UI dashboard.

## Project structure

```
app/                  FastAPI routes, templates, and static assets
connectors/           Pluggable source connectors (ADO, Aha, Outlook, Teams, HTTP)
db/                   SQLAlchemy models, CRUD helpers, and DB init
integrations/         Thin clients for external APIs (ADO, Graph, Aha)
models/               Shared Pydantic schemas
pipeline/             Core processing steps (fetch → cluster → summarize → generate)
samples/              Sample feedback CSV for demo/testing
scripts/              One-off diagnostic and utility scripts
config.example.yaml   Template config — copy to config.yaml and fill in secrets
requirements.txt      Python dependencies
run_daily.bat         Windows scheduler entry point
seed_demo.py          Populates DB with demo data
```

## Adding a new feedback source

For any HTTP-based source, add a block to the `http_connectors` list in `config.yaml` — no code changes needed. See the commented examples in `config.example.yaml`.

For a custom connector, create a new file in `connectors/` that subclasses `connectors.base.BaseConnector` and register it in `connectors/registry.py`.

## Security notes

- `config.yaml` and `.master_key` are gitignored and must **never** be committed.
- The `.master_key` file is used to encrypt sensitive settings stored in the database. Back it up separately — losing it means reconfiguring all credentials.
- PAT tokens and API keys should be rotated regularly.
