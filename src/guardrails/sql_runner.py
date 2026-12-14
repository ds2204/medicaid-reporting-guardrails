"""Load SQL files from the sql/ folder and run them on Spark.

The SQL files are the reusable, stored-procedure-style logic. Python only
decides which file to run and what to do with the numbers it returns.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pyspark.sql import DataFrame, SparkSession

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def load_sql(name: str, sql_dir: Path = SQL_DIR) -> str:
    """Return the text of sql/<name>."""
    path = sql_dir / name
    if not path.exists():
        raise FileNotFoundError(f"SQL file not found: {path}")
    return path.read_text()


def run_sql(spark: SparkSession, name: str, identifiers: dict[str, str] | None = None) -> DataFrame:
    """Run a SQL file.

    Args:
        name: File name inside sql/.
        identifiers: Column names substituted into {placeholders}. Callers must
            validate these against the table's real columns first.
    """
    text = load_sql(name)
    if identifiers:
        text = text.format(**identifiers)
    return spark.sql(text)


def rows_by_month(df: DataFrame) -> dict[str, dict[str, Any]]:
    """Collect a small per-month result into {report_month: row_as_dict}."""
    return {row["report_month"]: row.asDict() for row in df.collect()}
