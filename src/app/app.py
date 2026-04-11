"""Claude SDK Developer Agent — Streamlit UI for ETL pipeline generation."""

import os
import sys

# Add src/ root to path so utils.* is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
from databricks.sdk import WorkspaceClient
from utils.models import ETLSpec
from utils.db import init_db, insert_job, get_jobs, update_job_status
from utils.spec_helpers import parse_spec_yaml

st.set_page_config(
    page_title="Claude SDK Developer Agent",
    layout="wide",
)

# Initialize database on first run (SP creates and owns tables)
init_db()

# Job ID from the DAB deployment (set in app.yaml)
AGENT_JOB_ID = os.getenv("AGENT_JOB_ID")


def trigger_agent_job(job_id: str) -> tuple[int, str]:
    """Trigger the Databricks Job and return (run_id, run_url)."""
    w = WorkspaceClient()
    params: dict[str, str] = {"job_id": job_id}
    # Forward DB connection values from the app's environment when available
    for env_var, param_key in [
        ("PGHOST", "pg_host"),
        ("PGUSER", "pg_user"),
        ("LAKEBASE_ENDPOINT_NAME", "lakebase_endpoint"),
    ]:
        val = os.getenv(env_var)
        if val:
            params[param_key] = val
    run = w.jobs.run_now(
        job_id=int(AGENT_JOB_ID),
        job_parameters=params,
    )
    run_id = run.run_id
    workspace_url = w.config.host.rstrip("/")
    run_url = f"{workspace_url}/#job/{AGENT_JOB_ID}/run/{run_id}"
    return run_id, run_url


# Sidebar navigation
page = st.sidebar.radio("Navigation", ["Submit Job", "Job Status"])

if page == "Submit Job":
    st.title("Submit ETL Pipeline Job")
    st.markdown("Upload a YAML ETL spec to generate a Databricks pipeline.")

    uploaded_file = st.file_uploader("Upload ETL Spec (YAML)", type=["yaml", "yml"])

    if uploaded_file is not None:
        raw_yaml = uploaded_file.read().decode("utf-8")
        st.subheader("Spec Preview")
        st.code(raw_yaml, language="yaml")

        try:
            spec = parse_spec_yaml(raw_yaml)

            st.success(f"Spec **{spec.pipeline_name}** is valid.")
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Sources", len(spec.sources))
            col2.metric("Transformations", len(spec.transformations))
            col3.metric("Targets", len(spec.targets))
            col4.metric("DQ Checks", len(spec.data_quality) if spec.data_quality else 0)

            if st.button("Submit Job", type="primary"):
                db_job_id = insert_job(spec.pipeline_name, raw_yaml)

                if AGENT_JOB_ID:
                    run_id, run_url = trigger_agent_job(db_job_id)
                    # Store run_url immediately so it's visible in Job Status
                    update_job_status(db_job_id, "running", run_url=run_url)
                    st.success(f"Job submitted and agent triggered!")
                    st.markdown(f"**Job ID:** `{db_job_id}`")
                    st.markdown(f"**Run:** [{run_url}]({run_url})")
                else:
                    st.success(f"Job submitted! ID: `{db_job_id}`")
                    st.warning("AGENT_JOB_ID not configured.")

        except Exception as e:
            st.error(f"Invalid spec: {e}")

elif page == "Job Status":
    st.title("Job Status")

    if st.button("Refresh"):
        st.rerun()

    jobs = get_jobs()

    if not jobs:
        st.info("No jobs submitted yet.")
    else:
        for job in jobs:
            status = job["status"]
            icon = {"pending": "⏳", "running": "🔄", "completed": "✅", "failed": "❌"}.get(status, "❓")

            with st.expander(f"{icon} {job['pipeline_name']} — {status}", expanded=(status == "running")):
                col1, col2, col3 = st.columns(3)
                col1.write(f"**Job ID:** `{job['job_id']}`")
                col2.write(f"**Created:** {job['created_at']}")
                col3.write(f"**Status:** {status}")

                if job.get("started_at"):
                    st.write(f"**Started:** {job['started_at']}")
                if job.get("completed_at"):
                    st.write(f"**Completed:** {job['completed_at']}")
                if job.get("cost_usd"):
                    col_a, col_b = st.columns(2)
                    col_a.metric("Cost (USD)", f"${job['cost_usd']}")
                    col_b.metric("Turns", job.get("num_turns", "N/A"))
                if job.get("run_url"):
                    st.write(f"**Job Run:** [{job['run_url']}]({job['run_url']})")
                if job.get("output_url"):
                    st.write(f"**Output:** [{job['output_url']}]({job['output_url']})")
                if job.get("error"):
                    st.error(f"**Error:**\n```\n{job['error']}\n```")
