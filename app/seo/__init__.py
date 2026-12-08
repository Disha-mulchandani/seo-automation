"""SEO extraction, scoring, and recommendation package."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.seo.models import CheckResult, SEOAuditReport, SEOThresholds
from app.seo.recommendations import Recommendation, generate_recommendations
from app.seo.scoring import (
    RUBRIC_DOCUMENTATION,
    CategoryScore,
    CheckRubricEntry,
    CheckScore,
    ScoringResult,
    ScoringRubric,
    Severity,
    score_audit_report,
)

if TYPE_CHECKING:
    from app.seo.runner import analyze_html, run_seo_audit

__all__ = [
    "CategoryScore",
    "CheckResult",
    "CheckRubricEntry",
    "CheckScore",
    "RUBRIC_DOCUMENTATION",
    "Recommendation",
    "SEOAuditReport",
    "SEOThresholds",
    "ScoringResult",
    "ScoringRubric",
    "Severity",
    "analyze_html",
    "generate_recommendations",
    "run_seo_audit",
    "score_audit_report",
]


def __getattr__(name: str) -> Any:
    if name in {"analyze_html", "run_seo_audit"}:
        from app.seo import runner

        return getattr(runner, name)
    raise AttributeError(f"module 'app.seo' has no attribute {name!r}")
