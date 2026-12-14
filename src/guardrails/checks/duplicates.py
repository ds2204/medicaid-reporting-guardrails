"""Check 5: duplicate claim transactions in the submission."""

from __future__ import annotations

from guardrails.checks.base import CheckContext, money, month_name
from guardrails.models import CheckResult, status_for
from guardrails.sql_runner import rows_by_month, run_sql

CHECK = "duplicate_claims"
EXPECTED_KEY = ["claim_id", "claim_version"]


def duplicate_claims(ctx: CheckContext) -> list[CheckResult]:
    """No claim version may appear more than once in a month's submission."""
    if list(ctx.settings["key_columns"]) != EXPECTED_KEY:
        # The SQL file encodes the key; keep config and SQL from silently disagreeing.
        raise ValueError(f"duplicate_claims.key_columns must be {EXPECTED_KEY} to match sql/05_duplicate_claims.sql")
    limit = int(ctx.settings["max_duplicate_rows"])
    severity = ctx.settings["severity"]
    by_month = rows_by_month(run_sql(ctx.spark, "05_duplicate_claims.sql"))

    results = []
    for month in ctx.months:
        row = by_month.get(month, {"duplicate_rows": 0, "duplicate_paid": 0, "total_rows": 0,
                                   "batches_with_duplicates": 0, "example_batch": None})
        dupes = int(row["duplicate_rows"] or 0)
        breached = dupes > limit
        if dupes:
            message = (f"{month_name(month)} contains {dupes:,} duplicate claim rows "
                       f"({money(float(row['duplicate_paid'] or 0))} paid), the same claim version appearing twice. "
                       f"This looks like a load that ran twice (batch {row['example_batch']}).")
        else:
            message = "No duplicate claim versions."
        results.append(CheckResult(CHECK, month, status_for(breached, severity), dupes, limit,
                                   message, {"duplicate_paid": round(float(row["duplicate_paid"] or 0), 2),
                                             "batches_with_duplicates": int(row["batches_with_duplicates"] or 0)}))
    return results
