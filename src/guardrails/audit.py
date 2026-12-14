"""Append-only JSONL audit log: one line per check, per month, per run."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from guardrails.models import CheckResult


def write_audit_log(results: list[CheckResult], run_id: str, run_context: dict[str, Any], audit_dir: Path) -> Path:
    """Write the run's audit trail.

    The first line records the run itself (config hash, input row counts) so any
    result can be traced back to the exact inputs and thresholds that produced it.
    Every following line is one check result.
    """
    audit_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path = audit_dir / f"run_{run_id}.jsonl"
    with path.open("w") as fh:
        fh.write(json.dumps({"run_id": run_id, "timestamp": timestamp, "event": "run_context", **run_context}) + "\n")
        for r in results:
            record = {
                "run_id": run_id,
                "timestamp": timestamp,
                "check": r.check,
                "month": r.month,
                "status": r.status,
                "metric": r.metric,
                "threshold": r.threshold,
                "message": r.message,
                "details": r.details,
            }
            fh.write(json.dumps(record, default=str) + "\n")
    return path
