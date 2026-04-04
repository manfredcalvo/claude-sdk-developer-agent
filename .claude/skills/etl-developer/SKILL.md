---
name: etl-developer
description: "Generate PySpark ETL pipelines from YAML specs — handles source reading, transformations, Delta writes, merge/upsert, and data quality checks."
---

# ETL Developer

## Overview

This skill guides generation of PySpark ETL pipeline code from a YAML specification. Use it when given an ETL spec with sources, transformations, targets, and optional data quality rules.

## Spec Format

The input YAML spec follows this structure:

```yaml
pipeline_name: string
catalog: string
schema: string
schedule: cron_expression (optional)

sources:
  - name: string
    type: delta_table | csv | json | parquet
    path: catalog.schema.table or file path
    filter: SQL expression (optional)

transformations:
  - name: string
    type: filter_nulls | join | aggregate | deduplicate | rename_columns | add_columns | cast_types
    # type-specific parameters below
    columns: [list]           # for filter_nulls, deduplicate, rename, cast
    right_source: string      # for join
    on: [columns]             # for join
    join_type: inner|left|right|full  # for join, default inner
    group_by: [columns]       # for aggregate
    agg: {col: func}          # for aggregate
    order_by: string          # for deduplicate
    mapping: {old: new}       # for rename_columns
    expressions: {name: expr} # for add_columns
    types: {col: type}        # for cast_types

targets:
  - name: string
    type: delta_table
    path: catalog.schema.table
    mode: append | overwrite | merge
    merge_keys: [columns]     # required if mode is merge
    match_update_columns: [columns]  # optional for merge

data_quality:
  - table: string
    checks:
      - type: not_null | unique | range | custom
        columns: [columns]
        min: number            # for range
        max: number            # for range
        expression: string     # for custom
```

## Transformation Patterns

### filter_nulls
```python
def filter_nulls(df: DataFrame, columns: list[str]) -> DataFrame:
    """Drop rows where any of the specified columns are null."""
    return df.dropna(subset=columns)
```

### join
```python
def join_sources(left: DataFrame, right: DataFrame, on: list[str], how: str = "inner") -> DataFrame:
    """Join two DataFrames on specified columns."""
    return left.join(right, on=on, how=how)
```

### aggregate
```python
def aggregate(df: DataFrame, group_by: list[str], agg: dict[str, str]) -> DataFrame:
    """Group by columns and apply aggregation functions."""
    import pyspark.sql.functions as F
    agg_exprs = [getattr(F, func)(col).alias(f"{col}_{func}") for col, func in agg.items()]
    return df.groupBy(group_by).agg(*agg_exprs)
```

### deduplicate
```python
def deduplicate(df: DataFrame, columns: list[str], order_by: str) -> DataFrame:
    """Remove duplicates keeping the latest row by order_by column."""
    from pyspark.sql.window import Window
    import pyspark.sql.functions as F
    w = Window.partitionBy(columns).orderBy(F.col(order_by).desc())
    return df.withColumn("_rank", F.row_number().over(w)).filter("_rank = 1").drop("_rank")
```

### Delta Merge (upsert)
```python
from delta.tables import DeltaTable

def merge_to_target(spark, df: DataFrame, target_path: str, merge_keys: list[str]):
    """Merge DataFrame into Delta table using specified keys."""
    target = DeltaTable.forName(spark, target_path)
    condition = " AND ".join([f"target.{k} = source.{k}" for k in merge_keys])
    target.alias("target").merge(
        df.alias("source"), condition
    ).whenMatchedUpdateAll().whenNotMatchedInsertAll().execute()
```

## Data Quality Pattern

```python
def check_not_null(df: DataFrame, columns: list[str]) -> dict:
    """Check that columns have no null values. Returns {column: null_count}."""
    import pyspark.sql.functions as F
    results = {}
    for col in columns:
        null_count = df.filter(F.col(col).isNull()).count()
        results[col] = null_count
    return results
```

## Pipeline Entry Point Pattern

```python
from pyspark.sql import SparkSession

def run_pipeline(spark: SparkSession):
    # 1. Read sources
    # 2. Apply transformations in order
    # 3. Run data quality checks
    # 4. Write to targets

if __name__ == "__main__":
    spark = SparkSession.builder.getOrCreate()
    run_pipeline(spark)
```
