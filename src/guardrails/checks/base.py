"""What every check receives, and small helpers shared by the checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pyspark.sql import SparkSession


@dataclass
class CheckContext:
    """Everything a check needs to run.

    Attributes:
        spark: Active Spark session with input views and submission_extract registered.
        months: Reporting months to evaluate, in order.
        settings: This check's section of the YAML config.
        output_dir: Where a check may write exception files for investigation.
    """

    spark: SparkSession
    months: list[str]
    settings: dict[str, Any]
    output_dir: Path


def month_name(month: str) -> str:
    """'2025-03' -> 'March 2025' for plain-English messages."""
    names = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
    return f"{names[int(month[5:]) - 1]} {month[:4]}"


def money(amount: float) -> str:
    """Format dollars for messages, e.g. -1234.5 -> '-$1,235'."""
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.0f}"


def pct(share: float) -> str:
    """Format a 0-1 share as a whole percentage, e.g. 0.264 -> '26%'."""
    return f"{share * 100:.0f}%"
