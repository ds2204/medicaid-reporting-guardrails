"""Eligibility mix shift (PSI) as a Snowflake Snowpark Python function.

DESIGNED TO PORT TO, NOT RUN IN THIS REPO. No Snowflake account is used here and
snowflake-snowpark-python is not in requirements.txt. This mirrors
src/guardrails/checks/mix_shift.py: the heavy aggregation runs inside Snowflake,
and only a few dozen summary rows come back to compute PSI.

Example (inside a Snowflake session):
    result = eligibility_mix_shift(session, "REPORTING.SUBMISSION_EXTRACT", "2025-03")

Or register it as a stored procedure:
    session.sproc.register(func=eligibility_mix_shift, name="GUARDRAIL_ELIGIBILITY_MIX",
                           packages=["snowflake-snowpark-python"], replace=True)
"""

from __future__ import annotations

import math

from snowflake.snowpark import Session, Window
from snowflake.snowpark import functions as F

SHARE_FLOOR = 1e-4


def _psi(expected: dict[str, float], actual: dict[str, float]) -> float:
    total = 0.0
    for category in set(expected) | set(actual):
        e = max(expected.get(category, 0.0), SHARE_FLOOR)
        a = max(actual.get(category, 0.0), SHARE_FLOOR)
        total += (a - e) * math.log(a / e)
    return total


def eligibility_mix_shift(session: Session, table_name: str, report_month: str, baseline_months: int = 3,
                          warn_threshold: float = 0.10, block_threshold: float = 0.25) -> dict:
    """Compare one month's eligibility mix with the average of the previous months.

    Note: unlike the Spark version, this simple port uses the immediately preceding
    months as the baseline. In production the baseline would come from a table of
    months that previously passed, so a bad month never becomes the new normal.
    """
    shares = (
        session.table(table_name)
        .filter(F.col("REPORT_MONTH") <= F.lit(report_month))
        .group_by("REPORT_MONTH", "ELIGIBILITY_CATEGORY")
        .agg(F.count(F.lit(1)).alias("N"))
        .with_column("SHARE", F.col("N") / F.sum("N").over(Window.partition_by("REPORT_MONTH")))
        .collect()
    )
    by_month: dict[str, dict[str, float]] = {}
    for row in shares:
        by_month.setdefault(row["REPORT_MONTH"], {})[row["ELIGIBILITY_CATEGORY"]] = float(row["SHARE"])

    history = sorted(m for m in by_month if m < report_month)[-baseline_months:]
    if report_month not in by_month or not history:
        return {"month": report_month, "status": "SKIPPED", "psi": None}

    baseline = {c: sum(by_month[m].get(c, 0.0) for m in history) / len(history)
                for c in set().union(*(by_month[m] for m in history))}
    value = _psi(baseline, by_month[report_month])
    status = "BLOCK" if value >= block_threshold else "WARN" if value >= warn_threshold else "PASS"
    return {"month": report_month, "status": status, "psi": round(value, 4), "baseline_months": history}
