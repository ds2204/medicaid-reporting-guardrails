"""Create a local Spark session and register input tables as views."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession

logger = logging.getLogger(__name__)

INPUT_TABLES = ("members", "aid_code_crosswalk", "provider_reference", "source_claims", "load_events")


def get_spark(app_name: str = "medicaid-reporting-guardrails") -> SparkSession:
    """Local-mode Spark session. On Databricks, the existing session is returned instead."""
    # Make Spark's Python workers use the same interpreter (and virtualenv) as the driver.
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    spark = (
        SparkSession.builder.appName(app_name)
        .master("local[*]")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.driver.memory", "2g")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def register_inputs(spark: SparkSession, data_dir: str | Path) -> dict[str, DataFrame]:
    """Read every input Parquet table and register it as a temporary view."""
    data_dir = Path(data_dir)
    frames: dict[str, DataFrame] = {}
    for name in INPUT_TABLES:
        path = data_dir / name
        if not path.exists():
            raise FileNotFoundError(f"Missing input table {name!r} at {path}. Run the generator first.")
        df = spark.read.parquet(str(path))
        df.createOrReplaceTempView(name)
        frames[name] = df
    logger.info("Registered input views: %s", ", ".join(INPUT_TABLES))
    return frames
