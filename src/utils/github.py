"""GitHub integration — clone, push, and open PRs for generated pipelines."""

import os
import shutil
import subprocess

import requests


def create_github_pr(
    pipeline_name: str,
    output_dir: str,
    job_id: str,
    agent_result: dict,
    repo: str,
    github_token: str,
) -> str | None:
    """Clone the repo, create a branch, push generated code, and open a PR.

    Args:
        pipeline_name: Name of the generated pipeline (used for branch name).
        output_dir: Local path to the generated pipeline files.
        job_id: Lakebase job UUID.
        agent_result: Dict with cost_usd and num_turns.
        repo: GitHub repo in owner/name format.
        github_token: GitHub PAT with repo scope.

    Returns:
        PR URL if successful, None otherwise.
    """
    output_folder = os.path.basename(output_dir)
    branch_name = f"pipeline/{output_folder}"
    clone_dir = f"/tmp/{output_folder}-repo"
    git_url = f"https://x-access-token:{github_token}@github.com/{repo}.git"

    def _git(*args, cwd=clone_dir):
        result = subprocess.run(
            ["git"] + list(args), cwd=cwd,
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            print(f"  git {' '.join(args)}: {result.stderr.strip()}")
        return result

    print(f"Pushing generated code to {repo}...")

    # Clean up any previous clone
    if os.path.exists(clone_dir):
        shutil.rmtree(clone_dir)

    # Shallow clone
    clone_result = _git("clone", "--depth", "1", git_url, clone_dir, cwd="/tmp")
    if clone_result.returncode != 0:
        print(f"  Clone failed: {clone_result.stderr.strip()}")
        return None

    # Configure git identity
    _git("config", "user.email", "claude-sdk-developer-agent@databricks.com")
    _git("config", "user.name", "Claude SDK Developer Agent")

    # Create branch
    _git("checkout", "-b", branch_name)

    # Copy generated files into the repo
    dest = os.path.join(clone_dir, "output", output_folder)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(output_dir, dest)

    # Commit and push
    _git("add", "output/")
    commit_result = _git("commit", "-m", f"Add generated pipeline: {pipeline_name}")
    if commit_result.returncode != 0:
        print("  No changes to commit")
        return None

    push_result = _git("push", "-u", "origin", branch_name)
    if push_result.returncode != 0:
        print(f"  Push failed: {push_result.stderr.strip()}")
        return None

    # Open PR via GitHub REST API
    cost = agent_result.get("cost_usd", "N/A")
    turns = agent_result.get("num_turns", "N/A")
    resp = requests.post(
        f"https://api.github.com/repos/{repo}/pulls",
        headers={
            "Authorization": f"Bearer {github_token}",
            "Accept": "application/vnd.github+json",
        },
        json={
            "title": f"Add pipeline: {pipeline_name}",
            "head": branch_name,
            "base": "main",
            "body": (
                f"Auto-generated ETL pipeline from spec.\n\n"
                f"- **Pipeline**: `{pipeline_name}`\n"
                f"- **Job ID**: `{job_id}`\n"
                f"- **Cost**: ${cost}\n"
                f"- **Turns**: {turns}\n"
            ),
        },
    )

    if resp.status_code == 201:
        pr_url = resp.json()["html_url"]
        print(f"  PR created: {pr_url}")
        return pr_url
    else:
        print(f"  PR creation failed ({resp.status_code}): {resp.text[:300]}")
        return None
