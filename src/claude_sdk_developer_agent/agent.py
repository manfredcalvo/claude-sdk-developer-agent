"""Claude Code SDK agent runner for ETL code generation."""

import asyncio
from pathlib import Path

import mlflow
import mlflow.anthropic
from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions

from utils.models import ETLSpec
from .spec_parser import parse_spec

import os


async def run_agent(spec: ETLSpec, project_dir: str | Path, output_name: str | None = None) -> dict:
    """Run the Claude Code agent to generate ETL pipeline code from a spec.

    Args:
        spec: Parsed and validated ETL specification.
        project_dir: Path to the project root (where .claude/ lives).
        output_name: Custom output folder name. Defaults to spec.pipeline_name.

    Returns:
        Dict with cost_usd and num_turns from the agent run.
    """
    project_dir = Path(project_dir).resolve()
    output_name = output_name or spec.pipeline_name
    output_dir = project_dir / "output" / output_name
    output_dir.mkdir(parents=True, exist_ok=True)

    prompt = f"""Generate a complete ETL pipeline from the following specification.

Write all generated code to: output/{output_name}/

Use the skills available in .claude/skills/ to guide your implementation.
Read the spec carefully and choose the appropriate skills and patterns.

## ETL Specification

```yaml
{spec.to_yaml_str()}
```

Generate:
1. The DAB bundle config (databricks.yml)
2. The pipeline source code (src/)
3. Unit tests (tests/)
4. The job resource definition (resources/)

Make sure all code is production-ready and follows the conventions in CLAUDE.md.
"""

    # Enable MLflow tracing for Claude Agent SDK
    mlflow.set_tracking_uri("databricks")
    mlflow.anthropic.autolog()
    experiment_id = os.getenv("MLFLOW_EXPERIMENT_ID")
    if not experiment_id:
        raise ValueError(
            "MLFLOW_EXPERIMENT_ID environment variable is required. "
            "Pass via job parameters or set before calling run_agent()."
        )
    mlflow.set_experiment(experiment_id=experiment_id)

    # Pass ANTHROPIC_AUTH_TOKEN explicitly so it overrides the placeholder
    # in settings.json when running inside Databricks notebooks
    env_overrides = {}
    auth_token = os.getenv("ANTHROPIC_AUTH_TOKEN")
    if auth_token:
        env_overrides["ANTHROPIC_AUTH_TOKEN"] = auth_token

    options = ClaudeAgentOptions(
        max_turns=50,
        cwd=str(project_dir),
        permission_mode="acceptEdits",
        setting_sources=["project"],
        env=env_overrides,
    )

    result = {"cost_usd": None, "num_turns": None}

    async with ClaudeSDKClient(options=options) as client:
        await client.query(prompt)
        async for message in client.receive_response():
            _print_message(message)
            if hasattr(message, "total_cost_usd"):
                result["cost_usd"] = getattr(message, "total_cost_usd")
                result["num_turns"] = getattr(message, "num_turns")

    return result


def _print_message(message: object) -> None:
    """Print agent messages to stdout for observability."""
    if hasattr(message, "content"):
        for block in message.content:
            if hasattr(block, "text") and block.text:
                print(f"[agent] {block.text}")
            elif hasattr(block, "name"):
                print(f"[tool] {block.name}")
    elif hasattr(message, "result"):
        cost = getattr(message, "total_cost_usd", "N/A")
        turns = getattr(message, "num_turns", "N/A")
        print(f"\n[done] cost=${cost} turns={turns}")
    elif hasattr(message, "subtype"):
        print(f"[system] {message.subtype}")


def run(spec_path: str | Path, project_dir: str | Path | None = None) -> None:
    """Synchronous entry point to run the ETL developer agent.

    Args:
        spec_path: Path to the YAML ETL spec file.
        project_dir: Path to the project root. Defaults to current directory.
    """
    spec = parse_spec(spec_path)
    project_dir = Path(project_dir) if project_dir else Path.cwd()
    asyncio.run(run_agent(spec, project_dir))
