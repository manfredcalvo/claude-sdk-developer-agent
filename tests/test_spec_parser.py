"""Tests for the ETL spec parser."""

from pathlib import Path

import pytest

from claude_sdk_developer_agent.spec_parser import parse_spec, ETLSpec


FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_parse_valid_spec():
    spec = parse_spec(FIXTURES_DIR / "sample_spec.yaml")
    assert isinstance(spec, ETLSpec)
    assert spec.pipeline_name == "test_pipeline"
    assert spec.catalog == "test_catalog"
    assert spec.schema_name == "test_schema"
    assert len(spec.sources) == 1
    assert len(spec.transformations) == 1
    assert len(spec.targets) == 1


def test_parse_spec_with_data_quality():
    spec = parse_spec(FIXTURES_DIR / "sample_spec.yaml")
    assert spec.data_quality is not None
    assert len(spec.data_quality) == 1
    assert spec.data_quality[0].checks[0].type == "not_null"


def test_parse_spec_file_not_found():
    with pytest.raises(FileNotFoundError):
        parse_spec("nonexistent.yaml")


def test_to_yaml_str():
    spec = parse_spec(FIXTURES_DIR / "sample_spec.yaml")
    yaml_str = spec.to_yaml_str()
    assert "test_pipeline" in yaml_str
    assert "test_catalog" in yaml_str
