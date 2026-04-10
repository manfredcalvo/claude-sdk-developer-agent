# Claude SDK Developer Agent

An AI-powered ETL pipeline generator for Databricks. Upload a YAML spec describing your data sources, transformations, and targets — the agent generates production-ready PySpark pipeline code, unit tests, and Databricks Asset Bundle configuration.

## Architecture

```
[Streamlit App]  →  [Lakebase DB]  →  [Databricks Job]  →  [Claude Agent SDK]  →  [UC Volume]
   (upload spec)     (job queue)      (runs notebook)       (generates code)       (output)
```

- **Streamlit App**: Web UI for uploading specs and tracking job status. Deployed as a Databricks App.
- **Lakebase**: PostgreSQL database storing the job queue (`agent_jobs` table).
- **Databricks Job**: Serverless notebook that runs the Claude agent to generate pipeline code.
- **Claude Agent SDK**: Uses Databricks AI Gateway to call Claude, guided by skills in `.claude/skills/`.
- **UC Volume**: Generated pipeline code is written to a Unity Catalog volume, accessible via the workspace UI.

## Project Structure

```
├── .claude/
│   ├── CLAUDE.md                    # Agent instructions and conventions
│   ├── settings.json                # Model, API gateway, and permissions config (no secrets)
│   └── skills/                      # Databricks skills (downloaded from ai-dev-kit)
│       ├── databricks-bundles/
│       ├── databricks-jobs/
│       ├── databricks-spark-declarative-pipelines/
│       ├── etl-developer/           # Custom ETL-specific skill
│       └── ...
├── src/
│   ├── app.yaml                     # Databricks App runtime config
│   ├── app/                         # Streamlit app (deployed to Databricks)
│   │   ├── app.py
│   │   └── requirements.txt         # Auto-generated from pyproject.toml
│   ├── claude_sdk_developer_agent/         # Agent package (CLI)
│   │   ├── agent.py                 # Claude Agent SDK runner
│   │   ├── cli.py                   # CLI entrypoint
│   │   └── spec_parser.py
│   └── utils/                       # Shared code
│       ├── models.py                # Pydantic ETL spec models
│       ├── db.py                    # Lakebase connection + CRUD
│       ├── github.py                # GitHub integration (clone, push, open PRs)
│       └── spec_helpers.py          # YAML parsing helpers
├── notebooks/
│   ├── run_etl_agent.py             # Databricks notebook for agent execution
│   └── requirements.txt             # Auto-generated from pyproject.toml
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
- [Databricks CLI](https://docs.databricks.com/dev-tools/cli/install.html) (v0.295.0+) configured with a workspace profile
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
git clone git@github.com:databricks-field-eng/claude-sdk-developer-agent.git
cd claude-sdk-developer-agent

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

All Claude/Anthropic settings are in `.claude/settings.json` under the `env` key. Update these to match your Databricks workspace:

```json
{
  "env": {
    "ANTHROPIC_BASE_URL": "https://<workspace-id>.ai-gateway.cloud.databricks.com/anthropic",
    "ANTHROPIC_MODEL": "databricks-claude-opus-4-6",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "databricks-claude-opus-4-6",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "databricks-claude-sonnet-4-6",
    "CLAUDE_CODE_SUBAGENT_MODEL": "databricks-claude-sonnet-4-6",
    "ANTHROPIC_CUSTOM_HEADERS": "x-databricks-use-coding-agent-mode: true",
    "ANTHROPIC_AUTH_TOKEN": "<your-databricks-pat>",
    "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1"
  }
}
```

| Variable | Description |
|----------|-------------|
| `ANTHROPIC_BASE_URL` | Your workspace's AI Gateway URL. Find it in the Databricks UI under **AI Gateway**. |
| `ANTHROPIC_MODEL` | Primary model used by the agent. Use a Databricks-hosted Claude model (e.g., `databricks-claude-opus-4-6`). |
| `ANTHROPIC_DEFAULT_OPUS_MODEL` | Model resolved when code requests the Opus family. Set to a Databricks-hosted Opus endpoint. |
| `ANTHROPIC_DEFAULT_SONNET_MODEL` | Model resolved when code requests the Sonnet family. Set to a Databricks-hosted Sonnet endpoint. |
| `CLAUDE_CODE_SUBAGENT_MODEL` | Model used for Claude Code subagents (background tasks, parallel tool calls). A faster/cheaper model is recommended. |
| `ANTHROPIC_CUSTOM_HEADERS` | Extra HTTP headers sent with every request. `x-databricks-use-coding-agent-mode: true` enables extended tool-use limits on the AI Gateway. |
| `ANTHROPIC_AUTH_TOKEN` | Databricks PAT used to authenticate with the AI Gateway. **For production**, this is managed via a Databricks secret scope (see step 3) and should not be committed to source control. For local CLI usage, set it here or export it as an environment variable. |
| `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS` | Set to `"1"` to disable Claude Code beta features that may not be supported by the Databricks AI Gateway. |

### 3. Create Databricks secret scope

Store the Databricks auth token so the notebook can authenticate with the AI Gateway:

```bash
databricks secrets create-scope claude-sdk-agent -p <profile>
echo -n "<your-databricks-pat>" | databricks secrets put-secret claude-sdk-agent databricks-token -p <profile>
```

### 4. Update `databricks.yml` variables

Edit the default values in `databricks.yml` to match your environment. Key variables:

| Variable | Description |
|----------|-------------|
| `secret_scope` | Secret scope name (default: `claude-sdk-agent`) |
| `secret_key` | Secret key for the Databricks token (default: `databricks-token`) |
| `pg_host` | Lakebase endpoint host (set after first deploy) |
| `pg_user` | App service principal client ID (set after first deploy) |
| `lakebase_endpoint` | Full Lakebase endpoint name (set after first deploy) |
| `volume_path` | Unity Catalog volume for output (default: `/Volumes/<catalog>/<schema>/claude-sdk-agent`) |
| `lakebase_database_id` | Lakebase database ID (find in UI after first deploy) |

### 5. Create the Unity Catalog volume

```bash
databricks volumes create <catalog> <schema> claude-sdk-agent MANAGED -p <profile>
```

### 6. Deploy

```bash
# Validate
databricks bundle validate -p <profile>

# Deploy (creates Lakebase DB, MLflow experiment, App, and Job)
databricks bundle deploy -p <profile>

# Start the app
databricks bundle run claude_sdk_agent_app -p <profile>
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

# Get Lakebase database ID (needed for lakebase_database_id in databricks.yml)
databricks postgres list-databases projects/<project-id>/branches/production -p <profile>
# Output: name field ends with /databases/db-xxxx-xxxxxxxxxx — use that ID
```

Then run the role setup:

```bash
python scripts/lakebase-role-setup.py \
  --profile <profile> \
  --project-id <lakebase-project-id> \
  --sp-client-id <service-principal-client-id>
```

### 8. Configure Lakebase as app resource

The Lakebase resource is configured in `databricks.yml` under the app's `resources` section. Get the database ID from the CLI output in step 7, then update the default value in `databricks.yml`:

```yaml
lakebase_database_id:
  default: "db-xxxx-xxxxxxxxxx"   # from list-databases output
```

Alternatively, add Lakebase as a postgres resource via the Databricks UI:
1. Go to the app settings page
2. Add a postgres resource with `CAN_CONNECT_AND_CREATE` permission
3. Note the database ID (format: `db-xxxx-xxxxxxxxxx`)
4. Update `lakebase_database_id` in `databricks.yml`

### 9. Update `databricks.yml` and `src/app.yaml`

Update `pg_host`, `pg_user`, `lakebase_endpoint` in `databricks.yml` and `src/app.yaml` with the values from steps 7-8. Then redeploy:

```bash
databricks bundle deploy -p <profile>
databricks bundle run claude_sdk_agent_app -p <profile>
```

## Usage

### Web UI

Open the app URL (shown after `databricks bundle run`) to:

1. **Submit Job**: Upload a YAML ETL spec. The app validates it, inserts it into Lakebase, and triggers the agent job. A link to the Databricks job run is shown immediately.
2. **Job Status**: View all jobs with status, cost, turns, job run link, and a clickable link to the output in the Unity Catalog volume.

### CLI (local development)

```bash
# Validate a spec
claude-sdk-agent --validate-only specs/customer_transactions.yaml

# Generate a pipeline locally (requires Claude Code CLI)
claude-sdk-agent specs/customer_transactions.yaml
```

### What happens when you submit a spec

1. The Streamlit app validates the YAML and inserts a row into Lakebase
2. The app triggers a Databricks Job and stores the run URL immediately
3. The serverless notebook installs dependencies, loads skills from `.claude/`
4. The Claude agent generates pipeline code (DAB config, PySpark source, tests, job resources)
5. Generated code is written to a Unity Catalog volume
6. Job status, cost, and output volume URL are updated in Lakebase
7. The Streamlit Job Status page shows everything with clickable links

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

## GitHub Integration (optional)

The `utils/github.py` module provides a `create_github_pr()` function that can push generated code to a GitHub repo and open a pull request. To use it:

1. Store a GitHub PAT in the secret scope:
   ```bash
   echo -n "<your-github-pat>" | databricks secrets put-secret claude-sdk-agent github-token -p <profile>
   ```

2. Call `create_github_pr()` from the notebook or a post-processing step. See `src/utils/github.py` for the function signature.

This is not enabled by default in the notebook due to potential network restrictions in serverless environments.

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
