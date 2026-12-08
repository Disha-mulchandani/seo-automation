"""Shared data structures and configurable heuristic thresholds for SEO checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

FindingStatus = Literal["pass", "warning", "fail", "info"]
FindingSeverity = Literal["none", "low", "medium", "high"]


@dataclass(frozen=True)
class SEOThresholds:
    """Configurable heuristic thresholds (not rigid search-engine rules)."""

    title_min_length: int = 30
    title_max_length: int = 60
    meta_description_min_length: int = 70
    meta_description_max_length: int = 160
    min_word_count: int = 300
    min_paragraph_count: int = 2


@dataclass(frozen=True)
class CheckResult:
    """Standardized output returned by every independent SEO check module."""

    check_id: str
    title: str
    exists: bool
    value: Any
    metrics: dict[str, Any]
    status: FindingStatus
    severity: FindingSeverity
    explanation: str
    recommendation: str | None = None


@dataclass(frozen=True)
class SEOAuditReport:
    """Aggregated SEO audit output produced by the central runner."""

    final_url: str
    checks: dict[str, CheckResult] = field(default_factory=dict)
    summary_metrics: dict[str, Any] = field(default_factory=dict)
    findings_by_severity: dict[str, int] = field(default_factory=dict)
