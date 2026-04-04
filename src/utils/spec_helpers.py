"""Shared helpers for parsing ETL spec YAML."""

from pathlib import Path
from typing import Any

import yaml

from utils.models import ETLSpec


def normalize_spec_dict(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a raw YAML dict for ETLSpec validation.

    Handles the 'schema' → 'schema_name' mapping required because
    'schema' is a reserved Pydantic attribute.
    """
    if "schema" in raw:
        raw["schema_name"] = raw.pop("schema")
    return raw


def parse_spec_yaml(raw_yaml: str) -> ETLSpec:
    """Parse a YAML string into a validated ETLSpec."""
    raw = yaml.safe_load(raw_yaml)
    return ETLSpec(**normalize_spec_dict(raw))


def parse_spec_file(spec_path: str | Path) -> ETLSpec:
    """Parse a YAML file into a validated ETLSpec."""
    path = Path(spec_path)
    if not path.exists():
        raise FileNotFoundError(f"Spec file not found: {path}")
    return parse_spec_yaml(path.read_text())
