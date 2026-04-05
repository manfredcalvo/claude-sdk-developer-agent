"""Lakebase connection helper using REST API for OAuth token generation.

Works in both Databricks Apps (auto-injected SP credentials) and
Databricks notebooks (WorkspaceClient auth). Uses the REST API
`POST /api/2.0/postgres/credentials` to avoid SDK version issues.
"""

import os

import psycopg2
import requests
from databricks.sdk import WorkspaceClient

INIT_SQL = """
CREATE TABLE IF NOT EXISTS agent_jobs (
    job_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_name   TEXT NOT NULL,
    spec_yaml       TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    cost_usd        NUMERIC(10, 4),
    num_turns       INTEGER,
    output_path     TEXT,
    pr_url          TEXT,
    run_url         TEXT,
    error           TEXT
);
CREATE INDEX IF NOT EXISTS idx_agent_jobs_status ON agent_jobs (status);
CREATE INDEX IF NOT EXISTS idx_agent_jobs_created ON agent_jobs (created_at DESC);
"""


def get_lakebase_token(
    workspace_client: WorkspaceClient | None = None,
    endpoint_name: str | None = None,
) -> str:
    """Generate a fresh Lakebase OAuth token via the REST API.

    Args:
        workspace_client: Optional pre-configured WorkspaceClient.
        endpoint_name: Lakebase endpoint name. Defaults to LAKEBASE_ENDPOINT_NAME env var.
    """
    w = workspace_client or WorkspaceClient()
    endpoint = endpoint_name or os.getenv("LAKEBASE_ENDPOINT_NAME")
    if not endpoint:
        raise ValueError("LAKEBASE_ENDPOINT_NAME env var or endpoint_name argument required")

    host = w.config.host.rstrip("/")
    headers = dict(w.config.authenticate())
    resp = requests.post(
        f"{host}/api/2.0/postgres/credentials",
        headers=headers,
        json={"endpoint": endpoint},
    )
    resp.raise_for_status()
    return resp.json()["token"]


def get_connection(
    workspace_client: WorkspaceClient | None = None,
    endpoint_name: str | None = None,
) -> psycopg2.extensions.connection:
    """Get a psycopg2 connection with a fresh OAuth token."""
    token = get_lakebase_token(workspace_client, endpoint_name)
    conn = psycopg2.connect(
        host=os.getenv("PGHOST"),
        database=os.getenv("PGDATABASE", "databricks_postgres"),
        user=os.getenv("PGUSER"),
        password=token,
        port=os.getenv("PGPORT", "5432"),
        sslmode=os.getenv("PGSSLMODE", "require"),
    )
    conn.autocommit = True
    return conn


def init_db(workspace_client: WorkspaceClient | None = None):
    """Create the agent_jobs table if it doesn't exist."""
    conn = get_connection(workspace_client)
    with conn.cursor() as cur:
        cur.execute(INIT_SQL)
    conn.close()


def insert_job(pipeline_name: str, spec_yaml: str, workspace_client: WorkspaceClient | None = None) -> str:
    """Insert a new pending job and return its UUID."""
    conn = get_connection(workspace_client)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agent_jobs (pipeline_name, spec_yaml) VALUES (%s, %s) RETURNING job_id",
            (pipeline_name, spec_yaml),
        )
        job_id = str(cur.fetchone()[0])
    conn.close()
    return job_id


def get_jobs(workspace_client: WorkspaceClient | None = None) -> list[dict]:
    """Get all jobs ordered by creation time."""
    conn = get_connection(workspace_client)
    with conn.cursor() as cur:
        cur.execute(
            """SELECT job_id, pipeline_name, status, created_at, started_at,
                      completed_at, cost_usd, num_turns, output_path, pr_url, run_url, error
               FROM agent_jobs ORDER BY created_at DESC"""
        )
        columns = [desc[0] for desc in cur.description]
        rows = [dict(zip(columns, row)) for row in cur.fetchall()]
    conn.close()
    return rows


def update_job_status(
    job_id: str,
    status: str,
    cost_usd: float | None = None,
    num_turns: int | None = None,
    output_path: str | None = None,
    pr_url: str | None = None,
    run_url: str | None = None,
    error: str | None = None,
    workspace_client: WorkspaceClient | None = None,
):
    """Update a job's status in Lakebase."""
    conn = get_connection(workspace_client)
    with conn.cursor() as cur:
        if status == "running":
            cur.execute(
                "UPDATE agent_jobs SET status = 'running', started_at = now(), run_url = %s WHERE job_id = %s",
                (run_url, job_id),
            )
        elif status == "completed":
            cur.execute(
                """UPDATE agent_jobs
                   SET status = 'completed', completed_at = now(),
                       cost_usd = %s, num_turns = %s, output_path = %s, pr_url = %s
                   WHERE job_id = %s""",
                (cost_usd, num_turns, output_path, pr_url, job_id),
            )
        elif status == "failed":
            cur.execute(
                "UPDATE agent_jobs SET status = 'failed', completed_at = now(), error = %s WHERE job_id = %s",
                (error, job_id),
            )
    conn.close()
