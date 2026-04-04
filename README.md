# BCP Developer Agent

An AI-powered ETL pipeline generator for Databricks. Upload a YAML spec describing your data sources, transformations, and targets — the agent generates production-ready PySpark pipeline code, unit tests, and Databricks Asset Bundle configuration.

## Architecture

```
[Streamlit App]  →  [Lakebase DB]  →  [Databricks Job]  →  [Claude Agent SDK]
   (upload spec)     (job queue)      (runs notebook)       (generates code)
```

- **Streamlit App**: Web UI for uploading specs and tracking job status. Deployed as a Databricks App.
- **Lakebase**: PostgreSQL database storing the job queue (`agent_jobs` table).
- **Databricks Job**: Serverless notebook that runs the Claude agent to generate pipeline code.
- **Claude Agent SDK**: Uses Databricks AI Gateway to call Claude, guided by skills in `.claude/skills/`.

## Project Structure

```
├── .claude/
│   ├── CLAUDE.md                    # Agent instructions and conventions
│   ├── settings.json                # Model, API gateway, and permissions config
│   └── skills/                      # Databricks skills (downloaded from ai-dev-kit)
│       ├── databricks-bundles/
│       ├── databricks-jobs/
│       ├── databricks-spark-declarative-pipelines/
│       ├── etl-developer/           # Custom ETL-specific skill
│       └── ...
├── src/
│   ├── app/                         # Streamlit app (deployed to Databricks)
│   │   ├── app.py
│   │   └── requirements.txt         # Auto-generated from pyproject.toml
│   ├── bcp_developer_agent/         # Agent package (CLI + poller)
│   │   ├── agent.py                 # Claude Agent SDK runner
│   │   ├── cli.py                   # CLI entrypoint
│   │   └── spec_parser.py
│   └── utils/                       # Shared code (models, DB, spec parsing)
│       ├── models.py                # Pydantic ETL spec models
│       ├── db.py                    # Lakebase connection + CRUD
│       └── spec_helpers.py          # YAML parsing helpers
├── notebooks/
│   └── run_etl_agent.py             # Databricks notebook for agent execution
├── specs/                           # Example ETL spec files
├── scripts/
│   ├── setup.sh                     # Full project setup
│   ├── setup-skills.sh              # Download skills from ai-dev-kit
│   ├── generate-app-requirements.py # Sync requirements from pyproject.toml
│   └── lakebase-role-setup.py       # Create Lakebase DB role for app SP
├── databricks.yml                   # Databricks Asset Bundle config
└── pyproject.toml                   # Python dependencies (single source of truth)
```

## Prerequisites

- Python 3.11+
- [Databricks CLI](https://docs.databricks.com/dev-tools/cli/install.html) configured with a workspace profile
- [uv](https://github.com/astral-sh/uv) (recommended) or pip
- Git
- Access to a Databricks workspace with:
  - AI Gateway with Claude models enabled
  - Lakebase (PostgreSQL) capability
  - Databricks Apps enabled
  - Unity Catalog

## Setup

### 1. Clone and install

```bash
git clone git@github.com:databricks-field-eng/bcp-developer-agent.git bcp_developer_agent
cd bcp_developer_agent

# Full setup (installs skills, creates venv, installs deps)
./scripts/setup.sh
```

Or step by step:

```bash
# Download Databricks skills from ai-dev-kit
./scripts/setup-skills.sh

# Create venv and install
uv venv .venv
source .venv/bin/activate
uv pip install -e ".[agent]"

# Generate requirements files for app and notebook
python scripts/generate-app-requirements.py
```

### 2. Configure `.claude/settings.json`

Copy the template and fill in your credentials:

```bash
cp .claude/settings.json.template .claude/settings.json
```

Update with your Databricks AI Gateway credentials:

```json
{
    "env": {
        "ANTHROPIC_MODEL": "databricks-claude-sonnet-4-6",
        "ANTHROPIC_BASE_URL": "https://<workspace-id>.ai-gateway.cloud.databricks.com/anthropic",
        "ANTHROPIC_AUTH_TOKEN": "<your-databricks-pat>",
        "ANTHROPIC_CUSTOM_HEADERS": "x-databricks-use-coding-agent-mode: true",
        "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1",
        "ANTHROPIC_DEFAULT_OPUS_MODEL": "databricks-claude-opus-4-6",
        "ANTHROPIC_DEFAULT_SONNET_MODEL": "databricks-claude-sonnet-4-6",
        "CLAUDE_CODE_SUBAGENT_MODEL": "databricks-claude-sonnet-4-6"
    },
    "permissions": {
        "allow": ["Read", "Write", "Edit", "Glob", "Grep",
                  "Bash(mkdir *)", "Bash(ls *)", "Bash(cat *)", "Bash(python *)"]
    }
}
```

### 3. Create Databricks secret scope

Store the auth token in a secret scope so the notebook can access it:

```bash
databricks secrets create-scope bcp-agent -p <profile>
echo -n "<your-databricks-pat>" | databricks secrets put-secret bcp-agent databricks-token -p <profile>
```

### 4. Update `databricks.yml` variables

Edit the default values in `databricks.yml` to match your environment, or pass them at deploy time. Key variables:

| Variable | Description |
|----------|-------------|
| `secret_scope` | Secret scope name (default: `bcp-agent`) |
| `secret_key` | Secret key for the auth token (default: `databricks-token`) |
| `pg_host` | Lakebase endpoint host (set after first deploy) |
| `pg_user` | App service principal client ID (set after first deploy) |
| `lakebase_endpoint` | Full Lakebase endpoint name (set after first deploy) |
| `volume_path` | Unity Catalog volume for output (default: `/Volumes/<catalog>/<schema>/bcp-agent`) |

### 5. Create the Unity Catalog volume

```bash
databricks volumes create <catalog> <schema> bcp-agent MANAGED -p <profile>
```

### 6. Deploy

```bash
# Validate
databricks bundle validate -p <profile>

# Deploy (creates Lakebase DB, App, and Job)
databricks bundle deploy -p <profile>

# Start the app
databricks bundle run bcp_agent_app -p <profile>
```

### 7. Set up Lakebase permissions

After the first deploy, get the app's service principal ID and Lakebase details:

```bash
# Get SP client ID
databricks apps get <app-name> -p <profile> --output json | jq '.service_principal_client_id'

# Get Lakebase project ID
databricks postgres list-projects -p <profile>

# Get Lakebase endpoint host
databricks postgres list-endpoints projects/<project-id>/branches/production -p <profile>
```

Then run the role setup:

```bash
python scripts/lakebase-role-setup.py \
  --profile <profile> \
  --project-id <lakebase-project-id> \
  --sp-client-id <service-principal-client-id>
```

### 8. Update `databricks.yml` and `src/app.yaml`

Update the default values for `pg_host`, `pg_user`, `lakebase_endpoint` in `databricks.yml` and `src/app.yaml` with the values from step 7. Then redeploy:

```bash
databricks bundle deploy -p <profile>
databricks bundle run bcp_agent_app -p <profile>
```

## Usage

### Web UI

Open the app URL (shown after `databricks bundle run`) to:

1. **Submit Job**: Upload a YAML ETL spec. The app validates it, inserts it into Lakebase, and triggers the agent job.
2. **Job Status**: View all jobs with status, cost, turns, and output path.

### CLI (local development)

```bash
# Validate a spec
bcp-dev-agent --validate-only specs/customer_transactions.yaml

# Generate a pipeline locally (requires Claude Code CLI)
bcp-dev-agent specs/customer_transactions.yaml
```

### ETL Spec Format

```yaml
pipeline_name: customer_orders_daily
catalog: my_catalog
schema: my_schema

sources:
  - name: raw_orders
    type: delta_table
    path: my_catalog.bronze.raw_orders

transformations:
  - name: clean_orders
    type: filter_nulls
    columns: [order_id, customer_id]
  - name: enrich_orders
    type: join
    right_source: my_catalog.silver.customers
    on: [customer_id]
    join_type: left
  - name: aggregate
    type: aggregate
    group_by: [customer_id]
    agg:
      amount: "sum"
      order_id: "count"

targets:
  - name: customer_summary
    type: delta_table
    path: my_catalog.gold.customer_summary
    mode: overwrite

data_quality:
  - table: customer_summary
    checks:
      - type: not_null
        columns: [customer_id]
      - type: unique
        columns: [customer_id]
```

Supported transformation types: `filter_nulls`, `join`, `aggregate`, `deduplicate`, `rename_columns`, `add_columns`, `cast_types`.

## Updating Skills

To update the Databricks skills to the latest version from [ai-dev-kit](https://github.com/databricks-solutions/ai-dev-kit):

```bash
./scripts/setup-skills.sh
```

This preserves the custom `etl-developer` skill while updating all others.

## Dependencies

All dependencies are managed in `pyproject.toml` (single source of truth):

- **Base**: pyyaml, pydantic, psycopg2-binary, databricks-sdk, requests
- **Agent** (`pip install -e ".[agent]"`): claude-agent-sdk, anthropic, mlflow, nest_asyncio
- **App** (`pip install -e ".[app]"`): streamlit

Requirements files for the app and notebook are auto-generated:

```bash
python scripts/generate-app-requirements.py
```
