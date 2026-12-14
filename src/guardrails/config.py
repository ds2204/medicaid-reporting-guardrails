"""Load and validate the YAML guardrail configuration."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml

from guardrails.models import VALID_SEVERITIES

REQUIRED_CHECKS = (
    "row_count_reconciliation",
    "paid_amount_reconciliation",
    "eligibility_mix_psi",
    "reference_join_coverage",
    "duplicate_claims",
    "categorical_drift",
)


class ConfigError(ValueError):
    """Raised when the guardrail configuration is missing or invalid."""


def load_config(path: str | Path) -> dict[str, Any]:
    """Read the config file and fail fast on anything that would make results unreliable."""
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    config = yaml.safe_load(path.read_text()) or {}
    _validate(config)
    return config


def config_hash(path: str | Path) -> str:
    """Short SHA-256 of the config file, written to the audit log so every result
    can be traced back to the exact thresholds that produced it."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def _validate(config: dict[str, Any]) -> None:
    months = config.get("reporting", {}).get("months")
    if not months:
        raise ConfigError("reporting.months must list at least one month")
    checks = config.get("checks", {})
    missing = [name for name in REQUIRED_CHECKS if name not in checks]
    if missing:
        raise ConfigError(f"Missing check configuration: {', '.join(missing)}")
    for name, settings in checks.items():
        severity = settings.get("severity")
        if severity not in VALID_SEVERITIES:
            raise ConfigError(f"{name}.severity must be one of {VALID_SEVERITIES}, got {severity!r}")
    psi_cfg = checks["eligibility_mix_psi"]
    if psi_cfg["warn_threshold"] >= psi_cfg["block_threshold"]:
        raise ConfigError("eligibility_mix_psi.warn_threshold must be below block_threshold")
