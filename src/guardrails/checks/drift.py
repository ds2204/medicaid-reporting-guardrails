"""Check 6: general month-over-month drift across every categorical column.

This check was not written for any specific defect. It looks at every
low-cardinality text column of the submission and asks two questions:
    1. Did the distribution move much more than usual (PSI)?
    2. Did a category that used to be common disappear?
"""

from __future__ import annotations

from collections import defaultdict

from pyspark.sql import DataFrame

from guardrails.checks.base import CheckContext, month_name, pct
from guardrails.models import SKIPPED, CheckResult, status_for
from guardrails.psi import average_mix, psi
from guardrails.sql_runner import run_sql

CHECK = "categorical_drift"


def categorical_columns(extract: DataFrame, settings: dict) -> list[str]:
    """Text columns that are not identifiers or time columns and have few distinct values."""
    excluded = set(settings["exclude_columns"])
    suffixes = tuple(settings["exclude_suffixes"])
    candidates = [name for name, dtype in extract.dtypes
                  if dtype == "string" and name not in excluded and not name.endswith(suffixes)]
    max_card = int(settings["max_cardinality"])
    return [c for c in candidates if extract.select(c).distinct().count() <= max_card]


def _column_mixes(ctx: CheckContext, column: str) -> dict[str, dict[str, float]]:
    mixes: dict[str, dict[str, float]] = defaultdict(dict)
    for row in run_sql(ctx.spark, "06_category_distribution.sql", identifiers={"column": column}).collect():
        mixes[row["report_month"]][row["category_value"]] = float(row["share"])
    return dict(mixes)


def _column_findings(month_mix: dict[str, float], baseline: dict[str, float], settings: dict) -> tuple[float, list[str]]:
    """PSI against the baseline plus any common category that vanished."""
    value = psi(baseline, month_mix)
    min_share = float(settings["missing_category_min_share"])
    missing = sorted(cat for cat, share in baseline.items() if share >= min_share and cat not in month_mix)
    return value, missing


def categorical_drift(ctx: CheckContext) -> list[CheckResult]:
    """One result per month, summarizing every categorical column."""
    extract = ctx.spark.table("submission_extract")
    columns = categorical_columns(extract, ctx.settings)
    threshold = float(ctx.settings["psi_threshold"])
    window = int(ctx.settings["baseline_months"])
    severity = ctx.settings["severity"]
    mixes = {col: _column_mixes(ctx, col) for col in columns}
    accepted: dict[str, list[str]] = {col: [] for col in columns}  # per-column clean history

    results = []
    for month in ctx.months:
        findings: list[str] = []
        worst_psi = 0.0
        evaluated = False
        for col in columns:
            current = mixes[col].get(month)
            if current is None:
                continue
            history = accepted[col][-window:]
            if not history:
                accepted[col].append(month)
                continue
            evaluated = True
            baseline = average_mix(mixes[col][m] for m in history)
            value, missing = _column_findings(current, baseline, ctx.settings)
            worst_psi = max(worst_psi, value)
            if missing:
                gone = ", ".join(f"'{c}' (was {pct(baseline[c])} of rows)" for c in missing)
                findings.append(f"{col}: {gone} is missing this month")
            elif value >= threshold:
                findings.append(f"{col}: distribution shifted (PSI {value:.2f})")
            else:
                accepted[col].append(month)

        if not evaluated:
            results.append(CheckResult(CHECK, month, SKIPPED, None, threshold,
                                       f"Not evaluated for {month_name(month)}: no earlier month to compare with yet."))
            continue
        breached = bool(findings)
        message = (f"Unusual change in {month_name(month)}: " + "; ".join(findings) + "."
                   if breached else f"No unusual change across {len(columns)} categorical columns.")
        results.append(CheckResult(CHECK, month, status_for(breached, severity),
                                   round(worst_psi, 4), threshold, message,
                                   {"columns_checked": columns, "findings": findings}))
    return results
