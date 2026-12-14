"""Check 4: provider reference join coverage. Unmatched claims are labeled, never dropped."""

from __future__ import annotations

import logging
from collections import defaultdict

from guardrails.checks.base import CheckContext, money, month_name
from guardrails.models import SKIPPED, CheckResult, status_for
from guardrails.sql_runner import rows_by_month, run_sql

logger = logging.getLogger(__name__)

CHECK = "reference_join_coverage"
EXCEPTIONS_SUBDIR = "exceptions/unmatched_providers"


def _root_cause_hints(ctx: CheckContext) -> dict[str, list[tuple[str, int]]]:
    """{month: [(county in the prior snapshot, provider count), ...]} for unmatched providers."""
    hints: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for row in run_sql(ctx.spark, "04c_unmatched_root_cause.sql").collect():
        hints[row["report_month"]].append((row["prior_county_code"], int(row["providers"])))
    return dict(hints)


def _write_exceptions(ctx: CheckContext) -> str:
    """Keep every unmatched claim, labeled UNAVAILABLE, in a file the team can work from."""
    path = ctx.output_dir / EXCEPTIONS_SUBDIR
    (ctx.spark.table("labeled_claims").where("is_unmatched = 1")
        .coalesce(1).write.mode("overwrite").option("header", True).csv(str(path)))
    return str(path)


def reference_join_coverage(ctx: CheckContext) -> list[CheckResult]:
    """Check 4: the share of claims with no matching provider must stay under the limit."""
    limit = float(ctx.settings["max_unavailable_pct"])
    severity = ctx.settings["severity"]
    run_sql(ctx.spark, "04a_label_unmatched_providers.sql").createOrReplaceTempView("labeled_claims")
    by_month = rows_by_month(run_sql(ctx.spark, "04b_reference_join_coverage.sql"))
    hints = _root_cause_hints(ctx)

    results = []
    any_unmatched = False
    for month in ctx.months:
        row = by_month.get(month)
        if row is None:
            results.append(CheckResult(CHECK, month, SKIPPED, None, limit, f"No source data for {month_name(month)}."))
            continue
        unmatched_pct = float(row["unmatched_pct"])
        unmatched_rows = int(row["unmatched_rows"])
        any_unmatched = any_unmatched or unmatched_rows > 0
        breached = unmatched_pct > limit
        if unmatched_rows == 0:
            message = "Every claim matched a provider in the reference data."
        else:
            counties = ", ".join(f"{c} ({n} providers)" for c, n in hints.get(month, []))
            message = (f"{unmatched_rows:,} claims ({unmatched_pct:.1f}%, {money(float(row['unmatched_paid']))} paid) "
                       f"in {month_name(month)} have no matching provider in the reference data. "
                       f"They were kept and labeled UNAVAILABLE, not dropped. "
                       f"Last known county of the missing providers: {counties or 'unknown'}.")
        results.append(CheckResult(CHECK, month, status_for(breached, severity), round(unmatched_pct, 4), limit,
                                   message, {"unmatched_rows": unmatched_rows,
                                             "unmatched_providers": int(row["unmatched_providers"]),
                                             "unmatched_paid": round(float(row["unmatched_paid"]), 2),
                                             "prior_counties": hints.get(month, [])}))
    if any_unmatched:
        logger.info("Unmatched claims written to %s", _write_exceptions(ctx))
    return results
