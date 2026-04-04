# Databricks notebook source
# MAGIC %md
# MAGIC # BCP Developer Agent — ETL Pipeline Generator
# MAGIC
# MAGIC Runs the ETL developer agent to generate pipeline code from a YAML spec.
# MAGIC Triggered by the Streamlit app when a user submits a job.

# COMMAND ----------

# Widget Parameters
dbutils.widgets.text("job_id", "", "Job ID (UUID)")
dbutils.widgets.text("secret_scope", "bcp-agent", "Secret Scope")
dbutils.widgets.text("secret_key", "databricks-token", "Secret Key")
dbutils.widgets.text("lakebase_endpoint", "", "Lakebase Endpoint Name")
dbutils.widgets.text("pg_host", "", "Lakebase PGHOST")
dbutils.widgets.text("pg_user", "", "Lakebase PGUSER")
dbutils.widgets.text("volume_path", "/Volumes/workshop_andrea/yape/bcp-agent", "Volume Path for output")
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
# MAGIC ## Add src/ to Python Path
# MAGIC
# MAGIC Must come AFTER restartPython() since the restart clears sys.path changes.

# COMMAND ----------

import sys
import os

# When deployed via DABs, the notebook runs from the files/ directory.
# src/ is a sibling to notebooks/ under that root.
bundle_files_root = os.path.dirname(os.getcwd())
src_path = os.path.join(bundle_files_root, "src")
if src_path not in sys.path:
    sys.path.insert(0, src_path)

# Also support the explicit bundle path as fallback
explicit_src = "/Workspace/Users/manffred.calvosanchez@databricks.com/.bundle/bcp-developer-agent/dev/files/src"
if explicit_src not in sys.path:
    sys.path.insert(0, explicit_src)

print(f"Python path includes: {src_path}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Environment Setup

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()

# Anthropic env vars are loaded from .claude/settings.json via setting_sources=["project"]
# Only set the auth token from the secret scope (not stored in settings.json for security)
secret_scope = dbutils.widgets.get("secret_scope")
secret_key = dbutils.widgets.get("secret_key")
os.environ["ANTHROPIC_AUTH_TOKEN"] = dbutils.secrets.get(scope=secret_scope, key=secret_key)

# Lakebase env vars (used by utils.db)
# Use current user's identity — the OAuth token is generated for them
os.environ["PGHOST"] = dbutils.widgets.get("pg_host")
os.environ["PGUSER"] = w.current_user.me().user_name
os.environ["PGDATABASE"] = "databricks_postgres"
os.environ["PGPORT"] = "5432"
os.environ["PGSSLMODE"] = "require"
os.environ["LAKEBASE_ENDPOINT_NAME"] = dbutils.widgets.get("lakebase_endpoint")

# MLflow experiment for agent traces
mlflow_exp_id = dbutils.widgets.get("mlflow_experiment_id")
if mlflow_exp_id:
    os.environ["MLFLOW_EXPERIMENT_ID"] = mlflow_exp_id

print(f"Lakebase: {os.environ['PGHOST']}")
print(f"MLflow experiment ID: {os.environ.get('MLFLOW_EXPERIMENT_ID', 'not set')}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Fetch Job and Run Agent

# COMMAND ----------

import asyncio
import traceback
import nest_asyncio

nest_asyncio.apply()

from utils.db import get_connection, update_job_status
from utils.spec_helpers import parse_spec_yaml
from bcp_developer_agent.agent import run_agent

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

# Mark as running
update_job_status(job_id, "running", workspace_client=w)

# Parse and run
spec = parse_spec_yaml(spec_yaml)

# project_dir = bundle files root (where .claude/ with skills lives)
# output goes to the volume
project_dir = bundle_files_root
output_dir = os.path.join(volume_path, "output", spec.pipeline_name)
os.makedirs(output_dir, exist_ok=True)

# Symlink output/ in project_dir to the volume so agent writes there
project_output = os.path.join(project_dir, "output")
if not os.path.exists(project_output):
    os.symlink(os.path.join(volume_path, "output"), project_output)

print(f"Project dir (skills): {project_dir}")
print(f"Output: {output_dir}")

try:
    loop = asyncio.get_event_loop()
except RuntimeError:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

try:
    result = loop.run_until_complete(run_agent(spec, project_dir))
    update_job_status(job_id, "completed", cost_usd=result.get("cost_usd"), num_turns=result.get("num_turns"), output_path=output_dir, workspace_client=w)
    print(f"Job {job_id} completed. Cost: ${result.get('cost_usd', 'N/A')}")
except Exception:
    error = traceback.format_exc()
    update_job_status(job_id, "failed", error=error, workspace_client=w)
    print(f"Job {job_id} failed:\n{error}")
    raise
