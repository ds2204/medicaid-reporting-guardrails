"""Shared fixtures: one Spark session and two generated datasets (with and without defects)."""

from __future__ import annotations

from pathlib import Path

import pytest

from guardrails.config import load_config
from guardrails.extract import build_submission_extract
from guardrails.generate import GeneratorSettings, generate
from guardrails.spark_session import get_spark, register_inputs

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "config" / "guardrails.yaml"


@pytest.fixture(scope="session")
def spark():
    session = get_spark("guardrails-tests")
    yield session
    session.stop()


@pytest.fixture(scope="session")
def config():
    return load_config(CONFIG_PATH)


@pytest.fixture(scope="session")
def defect_data(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("defects")
    generate(GeneratorSettings(seed=42, plant_defects=True), path)
    return path


@pytest.fixture(scope="session")
def clean_data(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("clean")
    generate(GeneratorSettings(seed=42, plant_defects=False), path)
    return path


def load_dataset(spark, data_dir: Path) -> None:
    """Point the shared Spark views at one dataset and rebuild the submission extract."""
    register_inputs(spark, data_dir)
    build_submission_extract(spark)
