"""The synthetic data must be reproducible, realistic and carry its noise."""

import hashlib
import json

import pandas as pd

from guardrails.generate import GeneratorSettings, generate


def _fingerprint(path):
    claims = pd.read_parquet(path / "source_claims")
    return hashlib.sha256(pd.util.hash_pandas_object(claims, index=False).values.tobytes()).hexdigest()


def test_same_seed_gives_identical_data(defect_data, tmp_path):
    generate(GeneratorSettings(seed=42, plant_defects=True), tmp_path)
    assert _fingerprint(tmp_path) == _fingerprint(defect_data)


def test_monthly_volume_is_realistic(defect_data):
    counts = pd.read_parquet(defect_data / "source_claims").groupby("report_month").size()
    assert len(counts) == 12
    assert counts.between(10_000, 12_000).all()


def test_noise_is_present(defect_data):
    claims = pd.read_parquet(defect_data / "source_claims")
    assert {"ORIGINAL", "VOID", "REPLACEMENT"} <= set(claims["claim_type"])
    assert (claims.loc[claims["claim_type"] == "VOID", "paid_amount"] < 0).all()
    late = (claims["service_month"] != claims["report_month"]).mean()
    assert 0.10 < late < 0.30  # late-arriving claims are a normal share, not an edge case


def test_manifest_labels_data_as_synthetic(defect_data, clean_data):
    defects = json.loads((defect_data / "manifest.json").read_text())
    clean = json.loads((clean_data / "manifest.json").read_text())
    assert defects["synthetic"] is True
    assert [d["month"] for d in defects["planted_defects"]] == ["2025-03", "2025-07", "2025-10"]
    assert clean["planted_defects"] == []
