"""The six guardrail checks, in the order they run and appear in the report."""

from __future__ import annotations

from collections.abc import Callable

from guardrails.checks.base import CheckContext
from guardrails.checks.drift import categorical_drift
from guardrails.checks.duplicates import duplicate_claims
from guardrails.checks.join_coverage import reference_join_coverage
from guardrails.checks.mix_shift import eligibility_mix_psi
from guardrails.checks.reconciliation import paid_amount_reconciliation, row_count_reconciliation
from guardrails.models import CheckResult

CheckFn = Callable[[CheckContext], list[CheckResult]]

# name -> (function, short label for the report)
REGISTRY: dict[str, tuple[CheckFn, str]] = {
    "row_count_reconciliation": (row_count_reconciliation, "Row count vs source"),
    "paid_amount_reconciliation": (paid_amount_reconciliation, "Paid amount vs source"),
    "eligibility_mix_psi": (eligibility_mix_psi, "Eligibility mix (PSI)"),
    "reference_join_coverage": (reference_join_coverage, "Provider join coverage"),
    "duplicate_claims": (duplicate_claims, "Duplicate claims"),
    "categorical_drift": (categorical_drift, "General drift (all categories)"),
}

STANDARD_CHECK = "row_count_reconciliation"

__all__ = ["REGISTRY", "STANDARD_CHECK", "CheckContext"]
