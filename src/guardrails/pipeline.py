"""Run the guardrails end to end.

    python -m guardrails.pipeline --data data/demo --output reports

Exit codes (so a scheduler or CI job can gate the submission):
    0  every check passed or only raised WARNs  -> submission may proceed (WARNs need sign-off)
    1  at least one BLOCK                        -> do not submit
    2  the pipeline itself failed                -> results are not trustworthy, investigate
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from guardrails.audit import write_audit_log
from guardrails.checks import REGISTRY, CheckContext
from guardrails.config import config_hash, load_config
from guardrails.extract import build_submission_extract
from guardrails.models import BLOCK, CheckResult
from guardrails.report import overall_status, write_reports
from guardrails.scoring import headline, score_run
from guardrails.spark_session import get_spark, register_inputs

logger = logging.getLogger("guardrails")

EXIT_OK, EXIT_BLOCKED, EXIT_ERROR = 0, 1, 2


def run_checks(ctx_base: dict[str, Any], config: dict[str, Any]) -> list[CheckResult]:
    """Run every enabled check in registry order and collect the results."""
    results: list[CheckResult] = []
    for name, (check_fn, _) in REGISTRY.items():
        settings = config["checks"][name]
        if not settings.get("enabled", True):
            logger.info("Skipping disabled check: %s", name)
            continue
        started = time.perf_counter()
        check_results = check_fn(CheckContext(settings=settings, **ctx_base))
        failed = [r for r in check_results if r.failed]
        logger.info("%-28s %d months, %d flagged (%.1fs)", name, len(check_results), len(failed),
                    time.perf_counter() - started)
        results.extend(check_results)
    return results


def run_pipeline(data_dir: Path, config_path: Path, output_dir: Path) -> tuple[int, dict[str, Any]]:
    """Build the extract, run all checks, write audit log and reports. Returns (exit_code, summary)."""
    started = time.perf_counter()
    config = load_config(config_path)
    months = config["reporting"]["months"]
    manifest = json.loads((data_dir / "manifest.json").read_text())
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Run %s: data=%s config=%s", run_id, data_dir, config_path)

    spark = get_spark()
    register_inputs(spark, data_dir)
    extract = build_submission_extract(spark)
    results = run_checks({"spark": spark, "months": months, "output_dir": output_dir}, config)

    score = score_run(results, manifest)
    run_context = {
        "data_dir": str(data_dir),
        "synthetic_data": manifest.get("synthetic", True),
        "seed": manifest.get("seed"),
        "config_path": str(config_path),
        "config_hash": config_hash(config_path),
        "input_row_counts": manifest.get("row_counts", {}),
        "submission_rows": extract.count(),
    }
    audit_path = write_audit_log(results, run_id, run_context, output_dir / "audit")
    run_meta = {"run_id": run_id, "config_hash": run_context["config_hash"], "audit_log": audit_path.name,
                "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    html_path, png_path = write_reports(results, months, score, run_meta, output_dir)

    status = overall_status(results)
    exit_code = EXIT_BLOCKED if status == BLOCK else EXIT_OK
    summary = {
        "run_id": run_id,
        "overall_status": status,
        "exit_code": exit_code,
        "headline": headline(score),
        "blocked_months": sorted({r.month for r in results if r.status == BLOCK}),
        "warned_months": sorted({r.month for r in results if r.status == "WARN"}),
        "score": score,
        "runtime_seconds": round(time.perf_counter() - started, 1),
        "submission_rows": run_context["submission_rows"],
    }
    (output_dir / "run_summary.json").write_text(json.dumps(summary, indent=2))
    logger.info("Report: %s | Summary image: %s | Audit log: %s", html_path, png_path, audit_path)
    logger.info(summary["headline"])
    logger.info("Overall status: %s -> exit code %d (%.1fs)", status, exit_code, summary["runtime_seconds"])
    return exit_code, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Medicaid reporting guardrails on synthetic data.")
    parser.add_argument("--data", type=Path, default=Path("data/demo"), help="Folder written by the generator")
    parser.add_argument("--config", type=Path, default=Path("config/guardrails.yaml"))
    parser.add_argument("--output", type=Path, default=Path("reports"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-5s %(name)s: %(message)s")
    logging.getLogger("py4j").setLevel(logging.ERROR)
    try:
        exit_code, _ = run_pipeline(args.data, args.config, args.output)
    except Exception:  # noqa: BLE001 - any failure must surface as "results not trustworthy"
        logger.exception("Pipeline failed before results could be trusted")
        return EXIT_ERROR
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
