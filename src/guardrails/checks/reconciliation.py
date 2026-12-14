"""Checks 1 and 2: row count and paid amount reconciliation against the source system."""

from __future__ import annotations

from guardrails.checks.base import CheckContext, money, month_name
from guardrails.models import SKIPPED, CheckResult, status_for
from guardrails.sql_runner import rows_by_month, run_sql

ROW_COUNT = "row_count_reconciliation"
PAID_AMOUNT = "paid_amount_reconciliation"


def _missing_month(check: str, month: str) -> CheckResult:
    return CheckResult(check, month, SKIPPED, None, None,
                       f"No source data for {month_name(month)}, so nothing to reconcile.")


def row_count_reconciliation(ctx: CheckContext) -> list[CheckResult]:
    """Check 1: submitted row count must equal the source row count (within tolerance)."""
    tolerance = float(ctx.settings["tolerance_pct"])
    severity = ctx.settings["severity"]
    by_month = rows_by_month(run_sql(ctx.spark, "01_row_count_reconciliation.sql"))

    results = []
    for month in ctx.months:
        row = by_month.get(month)
        if row is None:
            results.append(_missing_month(ROW_COUNT, month))
            continue
        diff_pct = float(row["diff_pct"])
        breached = diff_pct > tolerance
        if breached:
            direction = "more" if row["row_diff"] > 0 else "fewer"
            message = (f"{month_name(month)} submission has {abs(row['row_diff']):,} {direction} rows "
                       f"than the source system ({diff_pct:.1f}% off).")
        else:
            message = f"Row counts match the source system ({row['source_rows']:,} rows)."
        results.append(CheckResult(ROW_COUNT, month, status_for(breached, severity), round(diff_pct, 4),
                                   tolerance, message,
                                   {"source_rows": row["source_rows"], "submitted_rows": row["submitted_rows"]}))
    return results


def paid_amount_reconciliation(ctx: CheckContext) -> list[CheckResult]:
    """Check 2: net AND gross paid must match the source (adjustment-aware)."""
    tolerance = float(ctx.settings["tolerance_pct"])
    severity = ctx.settings["severity"]
    by_month = rows_by_month(run_sql(ctx.spark, "02_paid_amount_reconciliation.sql"))

    results = []
    for month in ctx.months:
        row = by_month.get(month)
        if row is None:
            results.append(_missing_month(PAID_AMOUNT, month))
            continue
        net_diff, gross_diff = float(row["net_diff_pct"]), float(row["gross_diff_pct"])
        worst = max(net_diff, gross_diff)
        breached = worst > tolerance
        net_gap = float(row["submitted_net_paid"]) - float(row["source_net_paid"])
        if breached:
            message = (f"{month_name(month)} paid amounts do not match the source: net paid is off by "
                       f"{money(net_gap)} ({net_diff:.2f}%), gross activity by {gross_diff:.2f}%.")
        else:
            message = f"Net and gross paid match the source ({money(float(row['source_net_paid']))} net)."
        results.append(CheckResult(PAID_AMOUNT, month, status_for(breached, severity), round(worst, 4),
                                   tolerance, message,
                                   {"source_net_paid": round(float(row["source_net_paid"]), 2),
                                    "submitted_net_paid": round(float(row["submitted_net_paid"]), 2),
                                    "net_diff_pct": round(net_diff, 4), "gross_diff_pct": round(gross_diff, 4)}))
    return results
