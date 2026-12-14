"""End to end: exit codes gate the submission, and every run leaves an audit trail."""

import json

from conftest import CONFIG_PATH
from guardrails.pipeline import EXIT_BLOCKED, EXIT_OK, run_pipeline

AUDIT_FIELDS = {"run_id", "timestamp", "check", "month", "status", "metric", "threshold", "message"}


def test_defect_run_blocks_and_scores_honestly(defect_data, tmp_path):
    exit_code, summary = run_pipeline(defect_data, CONFIG_PATH, tmp_path)
    assert exit_code == EXIT_BLOCKED
    assert summary["blocked_months"] == ["2025-03", "2025-07", "2025-10"]
    score = summary["score"]
    assert score["row_count_only_caught"] == 2
    assert score["guardrails_caught"] == 3
    assert score["false_alarms"] == []

    assert (tmp_path / "guardrail_report.html").exists()
    assert (tmp_path / "guardrail_summary.png").exists()

    audit_files = list((tmp_path / "audit").glob("run_*.jsonl"))
    assert len(audit_files) == 1
    lines = [json.loads(line) for line in audit_files[0].read_text().splitlines()]
    assert lines[0]["event"] == "run_context" and lines[0]["synthetic_data"] is True
    assert all(AUDIT_FIELDS <= set(line) for line in lines[1:])
    assert len(lines) - 1 == 6 * 12  # six checks x twelve months


def test_clean_run_passes(clean_data, tmp_path):
    exit_code, summary = run_pipeline(clean_data, CONFIG_PATH, tmp_path)
    assert exit_code == EXIT_OK
    assert summary["overall_status"] == "PASS"
