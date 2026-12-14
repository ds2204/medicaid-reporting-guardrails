"""Shared data structures for check results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PASS = "PASS"
WARN = "WARN"
BLOCK = "BLOCK"
SKIPPED = "SKIPPED"

VALID_SEVERITIES = (WARN, BLOCK)


@dataclass(frozen=True)
class CheckResult:
    """The outcome of one check for one reporting month.

    Attributes:
        check: Check name, matching its key in the YAML config.
        month: Reporting month, formatted YYYY-MM.
        status: PASS, WARN, BLOCK or SKIPPED.
        metric: The measured value the threshold was compared against.
        threshold: The configured limit (as text when there is more than one).
        message: A plain-English explanation a non-engineer can act on.
        details: Extra numbers kept for the audit log and the runbook.
    """

    check: str
    month: str
    status: str
    metric: float | None
    threshold: float | str | None
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def failed(self) -> bool:
        """True when the check raised a WARN or BLOCK."""
        return self.status in (WARN, BLOCK)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def status_for(breached: bool, severity: str) -> str:
    """Map a breached/not-breached outcome to a status using the configured severity."""
    return severity if breached else PASS
