"""Pydantic models for ETL spec validation.

This is the single source of truth for all ETL spec models.
Imported by the agent, app, notebook, and poller.
No heavy dependencies — only pydantic.
"""

from pydantic import BaseModel, field_validator


class Source(BaseModel):
    name: str
    type: str
    path: str
    filter: str | None = None


class Transformation(BaseModel):
    name: str
    type: str
    columns: list[str] | None = None
    right_source: str | None = None
    on: list[str] | None = None
    join_type: str = "inner"
    group_by: list[str] | None = None
    agg: dict[str, str] | None = None
    order_by: str | None = None
    mapping: dict[str, str] | None = None
    expressions: dict[str, str] | None = None
    types: dict[str, str] | None = None

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        allowed = {
            "filter_nulls", "join", "aggregate", "deduplicate",
            "rename_columns", "add_columns", "cast_types",
        }
        if v not in allowed:
            raise ValueError(f"Unknown transformation type '{v}'. Allowed: {allowed}")
        return v


class Target(BaseModel):
    name: str
    type: str = "delta_table"
    path: str
    mode: str = "append"
    merge_keys: list[str] | None = None
    match_update_columns: list[str] | None = None

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, v: str) -> str:
        if v not in {"append", "overwrite", "merge"}:
            raise ValueError(f"Unknown mode '{v}'. Allowed: append, overwrite, merge")
        return v


class DQCheck(BaseModel):
    type: str
    columns: list[str] | None = None
    min: float | None = None
    max: float | None = None
    expression: str | None = None


class DataQuality(BaseModel):
    table: str
    checks: list[DQCheck]


class ETLSpec(BaseModel):
    pipeline_name: str
    catalog: str
    schema_name: str
    schedule: str | None = None
    sources: list[Source]
    transformations: list[Transformation]
    targets: list[Target]
    data_quality: list[DataQuality] | None = None

    def to_yaml_str(self) -> str:
        """Serialize back to YAML for passing to the agent."""
        import yaml
        data = self.model_dump(exclude_none=True)
        return yaml.dump(data, default_flow_style=False, sort_keys=False)
