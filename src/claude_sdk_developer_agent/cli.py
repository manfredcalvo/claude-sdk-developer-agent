"""CLI entrypoint for the Claude SDK Developer Agent."""

import argparse
import sys
from pathlib import Path

from .agent import run
from .spec_parser import parse_spec


def main():
    parser = argparse.ArgumentParser(
        description="Generate Databricks ETL pipelines from YAML specs using Claude Code."
    )
    parser.add_argument("spec", type=str, help="Path to the YAML ETL spec file.")
    parser.add_argument("--project-dir", type=str, default=str(Path.cwd()),
                        help="Path to the project root. Defaults to cwd.")
    parser.add_argument("--validate-only", action="store_true",
                        help="Only validate the spec without running the agent.")

    args = parser.parse_args()

    try:
        if args.validate_only:
            spec = parse_spec(args.spec)
            print(f"Spec '{spec.pipeline_name}' is valid.")
            print(f"  Sources: {len(spec.sources)}")
            print(f"  Transformations: {len(spec.transformations)}")
            print(f"  Targets: {len(spec.targets)}")
            print(f"  DQ checks: {len(spec.data_quality) if spec.data_quality else 0}")
            return
        run(args.spec, args.project_dir)

    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
