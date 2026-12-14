"""Score the run honestly against the generator's answer key.

This is the only module that reads the planted-defect answer key. The checks
never see it, so the comparison measures what the checks found on their own.
"""

from __future__ import annotations

from typing import Any

from guardrails.checks import REGISTRY, STANDARD_CHECK
from guardrails.models import CheckResult


def score_run(results: list[CheckResult], manifest: dict[str, Any]) -> dict[str, Any]:
    """Compare check results with planted defects and count false alarms.

    Returns a dict with, per defect, which checks flagged its month; how many
    defects the standard row-count check caught alone; how many the full set
    of guardrails caught; and every WARN/BLOCK raised in a month with no defect.
    """
    flagged = {(r.check, r.month) for r in results if r.failed}
    defects = []
    for defect in manifest.get("planted_defects", []):
        caught_by = [name for name in REGISTRY if (name, defect["month"]) in flagged]
        defects.append({**defect, "caught_by": caught_by})

    defect_months = {d["month"] for d in defects}
    false_alarms = [{"check": r.check, "month": r.month, "status": r.status, "message": r.message}
                    for r in results if r.failed and r.month not in defect_months]

    return {
        "planted_defects": len(defects),
        "row_count_only_caught": sum(STANDARD_CHECK in d["caught_by"] for d in defects),
        "guardrails_caught": sum(bool(d["caught_by"]) for d in defects),
        "defects": defects,
        "false_alarms": false_alarms,
        "months_evaluated": len({r.month for r in results}),
    }


def headline(score: dict[str, Any]) -> str:
    """One honest sentence for the README and the report."""
    n = score["planted_defects"]
    if n == 0:
        return f"Clean run: no planted defects, {len(score['false_alarms'])} false alarms."
    return (f"Row-count checks alone caught {score['row_count_only_caught']} of {n} planted defects. "
            f"Layered guardrails caught {score['guardrails_caught']} of {n}, "
            f"with {len(score['false_alarms'])} false alarms on normal months.")
