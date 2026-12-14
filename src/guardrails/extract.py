"""Build the naive submission extract that the guardrails protect."""

from __future__ import annotations

import logging

from pyspark.sql import DataFrame, SparkSession

from guardrails.sql_runner import run_sql

logger = logging.getLogger(__name__)


def build_submission_extract(spark: SparkSession) -> DataFrame:
    """Run sql/00_build_submission_extract.sql, cache it and register it as submission_extract."""
    extract = run_sql(spark, "00_build_submission_extract.sql").cache()
    extract.createOrReplaceTempView("submission_extract")
    logger.info("Built submission extract: %s rows", f"{extract.count():,}")
    return extract
