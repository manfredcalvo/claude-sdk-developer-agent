# Databricks notebook source
# MAGIC %md
# MAGIC # Claude SDK Developer Agent — ETL Pipeline Generator
# MAGIC
# MAGIC Runs the ETL developer agent to generate pipeline code from a YAML spec.
# MAGIC Triggered by the Streamlit app when a user submits a job.

# COMMAND ----------

# Widget Parameters
dbutils.widgets.text("job_id", "", "Job ID (UUID)")
dbutils.widgets.text("secret_scope", "claude-sdk-agent", "Secret Scope")
dbutils.widgets.text("secret_key", "databricks-token", "Secret Key")
dbutils.widgets.text("lakebase_endpoint", "", "Lakebase Endpoint Name")
dbutils.widgets.text("pg_host", "", "Lakebase PGHOST")
dbutils.widgets.text("pg_user", "", "Lakebase PGUSER")
dbutils.widgets.text("volume_path", "/Volumes/workshop_andrea/yape/claude-sdk-agent", "Volume Path for output")
dbutils.widgets.text("mlflow_experiment_id", "", "MLflow Experiment ID")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Install Agent Dependencies

# COMMAND ----------

%pip install -r ../notebooks/requirements.txt -q

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %md
# MAGIC ## Setup: Python Path and Imports
# MAGIC
# MAGIC Must come AFTER restartPython() since the restart clears sys.path changes.

# COMMAND ----------

import sys
import os
import asyncio
import shutil
import traceback

import nest_asyncio

# Add src/ to Python path
bundle_files_root = os.path.dirname(os.getcwd())
src_path = os.path.join(bundle_files_root, "src")
if src_path not in sys.path:
    sys.path.insert(0, src_path)

explicit_src = "/Workspace/Users/manffred.calvosanchez@databricks.com/.bundle/claude-sdk-developer-agent/dev/files/src"
if explicit_src not in sys.path:
    sys.path.insert(0, explicit_src)

from databricks.sdk import WorkspaceClient
from utils.db import get_connection, update_job_status
from utils.spec_helpers import parse_spec_yaml
from claude_sdk_developer_agent.agent import run_agent

nest_asyncio.apply()


def copy_output_to_volume(local_dir: str, volume_dir: str):
    """Copy generated output from local directory to the UC volume."""
    if os.path.exists(volume_dir):
        shutil.rmtree(volume_dir)
    shutil.copytree(local_dir, volume_dir)
    print(f"Copied output to volume: {volume_dir}")


def create_volume_url(workspace_client: WorkspaceClient, volume_path: str, output_dir: str) -> str:
    """Build a workspace UI URL for a volume directory.

    Args:
        workspace_client: Authenticated WorkspaceClient.
        volume_path: Base volume path (e.g. /Volumes/catalog/schema/volume).
        output_dir: Full path to the output directory in the volume.

    Returns:
        Clickable URL to the volume directory in the Databricks UI.
    """
    from urllib.parse import quote
    workspace_url = workspace_client.config.host.rstrip("/")
    workspace_id = workspace_client.get_workspace_id()
    volume_parts = volume_path.replace("/Volumes/", "").split("/")
    volume_base = "/".join(volume_parts[:3])
    encoded_path = quote(f"{output_dir}/", safe="")
    return f"{workspace_url}/explore/data/volumes/{volume_base}?o={workspace_id}&volumePath={encoded_path}"


print(f"Python path includes: {src_path}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Environment Setup

# COMMAND ----------

w = WorkspaceClient()

# Auth token from secret scope (all other Anthropic config comes from .claude/settings.json)
secret_scope = dbutils.widgets.get("secret_scope")
secret_key = dbutils.widgets.get("secret_key")
os.environ["ANTHROPIC_AUTH_TOKEN"] = dbutils.secrets.get(scope=secret_scope, key=secret_key)

# Lakebase env vars (used by utils.db)
os.environ["PGHOST"] = dbutils.widgets.get("pg_host")
os.environ["PGUSER"] = w.current_user.me().user_name
os.environ["PGDATABASE"] = "databricks_postgres"
os.environ["PGPORT"] = "5432"
os.environ["PGSSLMODE"] = "require"
os.environ["LAKEBASE_ENDPOINT_NAME"] = dbutils.widgets.get("lakebase_endpoint")

# MLflow experiment
mlflow_exp_id = dbutils.widgets.get("mlflow_experiment_id")
if mlflow_exp_id:
    os.environ["MLFLOW_EXPERIMENT_ID"] = mlflow_exp_id

print(f"Lakebase: {os.environ['PGHOST']}")
print(f"MLflow experiment ID: {os.environ.get('MLFLOW_EXPERIMENT_ID', 'not set')}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Fetch Job and Run Agent

# COMMAND ----------

job_id = dbutils.widgets.get("job_id")
volume_path = dbutils.widgets.get("volume_path")

# Fetch the spec from Lakebase
conn = get_connection(workspace_client=w)
with conn.cursor() as cur:
    cur.execute(
        "SELECT pipeline_name, spec_yaml FROM agent_jobs WHERE job_id = %s",
        (job_id,)
    )
    row = cur.fetchone()
    if not row:
        raise ValueError(f"Job {job_id} not found")
conn.close()

pipeline_name, spec_yaml = row
print(f"Processing job {job_id}: {pipeline_name}")

# Get the Databricks run_id from notebook context
run_id = None
try:
    context = dbutils.notebook.entry_point.getDbutils().notebook().getContext()
    run_id = context.currentRunId().toString()
except Exception:
    pass

# Parse and run
spec = parse_spec_yaml(spec_yaml)

# Output folder: <pipeline_name>_<first 4 chars of run_id>
run_id_short = run_id[:4] if run_id else job_id[:4]
output_folder_name = f"{spec.pipeline_name}_{run_id_short}"

# Agent writes to local bundle dir (where .claude/ with skills lives)
# After completion, output is copied to the volume
project_dir = bundle_files_root
local_output_dir = os.path.join(project_dir, "output", output_folder_name)
volume_output_dir = os.path.join(volume_path, "output", output_folder_name)

print(f"Project dir (skills): {project_dir}")
print(f"Local output: {local_output_dir}")
print(f"Volume output: {volume_output_dir}")
if run_id:
    print(f"Run ID: {run_id}")

try:
    loop = asyncio.get_event_loop()
except RuntimeError:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

try:
    result = loop.run_until_complete(run_agent(spec, project_dir, output_name=output_folder_name))

    # Copy output from local dir to the volume
    copy_output_to_volume(local_output_dir, volume_output_dir)

    # Build the volume URL for the workspace UI
    output_url = create_volume_url(w, volume_path, volume_output_dir)

    update_job_status(
        job_id, "completed",
        cost_usd=result.get("cost_usd"),
        num_turns=result.get("num_turns"),
        output_url=output_url,
        workspace_client=w,
    )
    print(f"Job {job_id} completed. Cost: ${result.get('cost_usd', 'N/A')}")
    print(f"Output: {output_url}")

except Exception:
    error = traceback.format_exc()
    update_job_status(job_id, "failed", error=error, workspace_client=w)
    print(f"Job {job_id} failed:\n{error}")
    raise
