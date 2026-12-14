"""Each check passes on clean data and catches the defect it was designed for."""

from __future__ import annotations

import pytest

from conftest import load_dataset
from guardrails.checks import REGISTRY, CheckContext
from guardrails.models import PASS, SKIPPED


def _run(spark, config, name, tmp_path):
    check_fn, _ = REGISTRY[name]
    ctx = CheckContext(spark=spark, months=config["reporting"]["months"],
                       settings=config["checks"][name], output_dir=tmp_path)
    return {r.month: r for r in check_fn(ctx)}


@pytest.mark.parametrize("name", list(REGISTRY))
def test_every_check_passes_on_clean_data(spark, config, clean_data, tmp_path, name):
    load_dataset(spark, clean_data)
    results = _run(spark, config, name, tmp_path)
    assert all(r.status in (PASS, SKIPPED) for r in results.values()), \
        [r.message for r in results.values() if r.failed]


class TestDefects:
    """Run against the data with all three planted defects."""

    @pytest.fixture(autouse=True)
    def _load(self, spark, defect_data):
        load_dataset(spark, defect_data)

    def test_row_count_misses_the_relabeling_but_catches_drop_and_duplicate(self, spark, config, tmp_path):
        results = _run(spark, config, "row_count_reconciliation", tmp_path)
        assert results["2025-03"].status == PASS  # the point of the project
        assert results["2025-07"].status == "BLOCK"
        assert results["2025-10"].status == "BLOCK"

    def test_paid_amount_still_matches_in_march(self, spark, config, tmp_path):
        results = _run(spark, config, "paid_amount_reconciliation", tmp_path)
        assert results["2025-03"].status == PASS

    def test_psi_catches_eligibility_relabeling(self, spark, config, tmp_path):
        results = _run(spark, config, "eligibility_mix_psi", tmp_path)
        assert results["2025-03"].status == "BLOCK"
        assert "meaning changed" in results["2025-03"].message
        assert results["2025-04"].status == PASS  # the bad month did not poison the baseline

    def test_join_coverage_catches_missing_county_and_keeps_rows(self, spark, config, tmp_path):
        results = _run(spark, config, "reference_join_coverage", tmp_path)
        july = results["2025-07"]
        assert july.status == "BLOCK"
        assert "C017" in july.message
        labeled = spark.table("labeled_claims")
        # Nothing dropped: every source claim is still there, unmatched ones labeled UNAVAILABLE.
        assert labeled.count() == spark.table("source_claims").count()
        unavailable = labeled.where("county_code = 'UNAVAILABLE'").count()
        assert unavailable == july.details["unmatched_rows"] > 0
        assert (tmp_path / "exceptions" / "unmatched_providers").exists()

    def test_duplicates_catch_retried_load_only(self, spark, config, tmp_path):
        results = _run(spark, config, "duplicate_claims", tmp_path)
        flagged = [m for m, r in results.items() if r.failed]
        assert flagged == ["2025-10"]
        assert "2025-10-B07" in results["2025-10"].message

    def test_general_drift_flags_defects_it_was_not_written_for(self, spark, config, tmp_path):
        results = _run(spark, config, "categorical_drift", tmp_path)
        flagged = sorted(m for m, r in results.items() if r.failed)
        assert "2025-03" in flagged and "2025-07" in flagged
        assert all(m in {"2025-03", "2025-07", "2025-10"} for m in flagged)  # no false alarms


def test_voids_and_replacements_are_not_duplicates(spark, config, clean_data, tmp_path):
    load_dataset(spark, clean_data)
    versions = spark.sql("SELECT COUNT(DISTINCT claim_id) AS adjusted FROM submission_extract WHERE claim_version > 1")
    assert versions.first()["adjusted"] > 0  # adjustments exist...
    results = _run(spark, config, "duplicate_claims", tmp_path)
    assert not any(r.failed for r in results.values())  # ...and none are flagged


def test_gross_paid_catches_offsetting_errors(spark, config, tmp_path):
    """Drop a $100 claim AND an unrelated -$100 void: net still matches, gross does not."""
    cols = ["report_month", "claim_id", "claim_type", "paid_amount"]
    source = [("2025-05", "A", "ORIGINAL", 100.0), ("2025-05", "B", "VOID", -100.0),
              ("2025-05", "C", "ORIGINAL", 50.0)]
    submitted = [("2025-05", "C", "ORIGINAL", 50.0)]
    spark.createDataFrame(source, cols).createOrReplaceTempView("source_claims")
    spark.createDataFrame(submitted, cols).createOrReplaceTempView("submission_extract")

    check_fn, _ = REGISTRY["paid_amount_reconciliation"]
    ctx = CheckContext(spark=spark, months=["2025-05"],
                       settings=config["checks"]["paid_amount_reconciliation"], output_dir=tmp_path)
    result = check_fn(ctx)[0]
    assert result.details["net_diff_pct"] == 0  # net alone would have passed
    assert result.status == "BLOCK"             # gross catches it
