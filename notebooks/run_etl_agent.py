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
dbutils.widgets.text("github_repo", "databricks-field-eng/bcp-developer-agent", "GitHub Repo")
dbutils.widgets.text("github_secret_key", "github-token", "GitHub Token Secret Key")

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
import traceback

import nest_asyncio

# Add src/ to Python path
bundle_files_root = os.path.dirname(os.getcwd())
src_path = os.path.join(bundle_files_root, "src")
if src_path not in sys.path:
    sys.path.insert(0, src_path)

explicit_src = "/Workspace/Users/manffred.calvosanchez@databricks.com/.bundle/bcp-developer-agent/dev/files/src"
if explicit_src not in sys.path:
    sys.path.insert(0, explicit_src)

from databricks.sdk import WorkspaceClient
from utils.db import get_connection, update_job_status
from utils.github import create_github_pr
from utils.spec_helpers import parse_spec_yaml
from bcp_developer_agent.agent import run_agent

nest_asyncio.apply()

print(f"Python path includes: {src_path}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Environment Setup

# COMMAND ----------

w = WorkspaceClient()

# Auth token from secret scope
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

# project_dir = bundle files root (where .claude/ with skills lives)
# output goes to the volume
project_dir = bundle_files_root
output_dir = os.path.join(volume_path, "output", output_folder_name)
os.makedirs(output_dir, exist_ok=True)

# Symlink output/ in project_dir to the volume so agent writes there
project_output = os.path.join(project_dir, "output")
if not os.path.exists(project_output):
    os.symlink(os.path.join(volume_path, "output"), project_output)

print(f"Project dir (skills): {project_dir}")
print(f"Output: {output_dir}")
if run_url:
    print(f"Run URL: {run_url}")

try:
    loop = asyncio.get_event_loop()
except RuntimeError:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

try:
    result = loop.run_until_complete(run_agent(spec, project_dir, output_name=output_folder_name))

    # Push to GitHub and open PR
    github_repo = dbutils.widgets.get("github_repo")
    github_token = dbutils.secrets.get(scope=secret_scope, key=dbutils.widgets.get("github_secret_key"))
    pr_url = create_github_pr(
        pipeline_name=pipeline_name,
        output_dir=output_dir,
        job_id=job_id,
        agent_result=result,
        repo=github_repo,
        github_token=github_token,
    )

    update_job_status(
        job_id, "completed",
        cost_usd=result.get("cost_usd"),
        num_turns=result.get("num_turns"),
        output_path=output_dir,
        pr_url=pr_url,
        workspace_client=w,
    )
    print(f"Job {job_id} completed. Cost: ${result.get('cost_usd', 'N/A')}")

except Exception:
    error = traceback.format_exc()
    update_job_status(job_id, "failed", error=error, workspace_client=w)
    print(f"Job {job_id} failed:\n{error}")
    raise
