"""Check 3: eligibility mix shift, measured with the Population Stability Index (PSI)."""

from __future__ import annotations

from collections import defaultdict

from guardrails.checks.base import CheckContext, month_name, pct
from guardrails.models import PASS, SKIPPED, WARN, CheckResult
from guardrails.psi import average_mix, biggest_movers, psi
from guardrails.sql_runner import run_sql

CHECK = "eligibility_mix_psi"


def load_mixes(ctx: CheckContext) -> dict[str, dict[str, float]]:
    """{month: {eligibility_category: share}} from sql/03_eligibility_mix.sql."""
    mixes: dict[str, dict[str, float]] = defaultdict(dict)
    for row in run_sql(ctx.spark, "03_eligibility_mix.sql").collect():
        mixes[row["report_month"]][row["eligibility_category"]] = float(row["share"])
    return dict(mixes)


def classify(value: float, warn_threshold: float, block_threshold: float, severity: str) -> str:
    """Two-tier PSI rule: above block_threshold uses the configured severity; above warn_threshold is WARN."""
    if value >= block_threshold:
        return severity
    if value >= warn_threshold:
        return WARN
    return PASS


def eligibility_mix_psi(ctx: CheckContext) -> list[CheckResult]:
    """Compare each month's eligibility mix with the average of recent months that passed.

    Months that fail are left out of later baselines so one bad month
    cannot quietly become the new normal.
    """
    warn_t = float(ctx.settings["warn_threshold"])
    block_t = float(ctx.settings["block_threshold"])
    window = int(ctx.settings["baseline_months"])
    severity = ctx.settings["severity"]
    mixes = load_mixes(ctx)

    accepted: list[str] = []
    results = []
    for month in ctx.months:
        current = mixes.get(month)
        if current is None or not accepted:
            reason = "no data" if current is None else "no earlier month to compare with yet (first month)"
            results.append(CheckResult(CHECK, month, SKIPPED, None, f"{warn_t}/{block_t}",
                                       f"Not evaluated for {month_name(month)}: {reason}."))
            if current is not None:
                accepted.append(month)
            continue

        baseline_months = accepted[-window:]
        baseline = average_mix(mixes[m] for m in baseline_months)
        value = psi(baseline, current)
        status = classify(value, warn_t, block_t, severity)
        movers = biggest_movers(baseline, current)
        mover_text = "; ".join(f"{cat} {pct(before)} -> {pct(after)}" for cat, before, after in movers)
        if status == PASS:
            message = f"Eligibility mix is stable (PSI {value:.3f})."
            accepted.append(month)
        elif status == WARN:
            message = (f"Eligibility mix moved more than usual in {month_name(month)} (PSI {value:.2f}). "
                       f"Biggest changes: {mover_text}. Please review before submitting.")
        else:
            message = (f"Eligibility mix shifted significantly in {month_name(month)} (PSI {value:.2f}). "
                       f"Counts matched, but meaning changed: {mover_text}.")
        results.append(CheckResult(CHECK, month, status, round(value, 4), f"{warn_t}/{block_t}", message,
                                   {"baseline_months": baseline_months,
                                    "baseline_mix": {k: round(v, 4) for k, v in sorted(baseline.items())},
                                    "current_mix": {k: round(v, 4) for k, v in sorted(current.items())}}))
    return results

