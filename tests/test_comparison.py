"""Unit tests for historical audit comparison in app.services.comparison."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.services.comparison import compare_audits


@dataclass
class _StubAudit:
    id: str
    final_url: str
    overall_score: float | None
    category_scores: dict[str, Any]
    checks: dict[str, Any]
    recommendations: list[dict[str, Any]]
    created_at: datetime


def test_compare_audits_detects_improvements_regressions_and_deltas():
    now = datetime.now(timezone.utc)
    baseline = _StubAudit(
        id="audit-1",
        final_url="https://example.com/",
        overall_score=70.0,
        category_scores={
            "Technical SEO": {"earned_points": 17.0},
            "On-page SEO": {"earned_points": 25.0},
        },
        checks={
            "https": {"severity": "CRITICAL", "earned_points": 0.0},
            "title": {"severity": "PASSED", "earned_points": 10.0},
            "canonical": {"severity": "PASSED", "earned_points": 6.0},
        },
        recommendations=[{"check_id": "https"}],
        created_at=now,
    )

    target = _StubAudit(
        id="audit-2",
        final_url="https://example.com/",
        overall_score=84.0,
        category_scores={
            "Technical SEO": {"earned_points": 21.0},
            "On-page SEO": {"earned_points": 25.0},
        },
        checks={
            "https": {"severity": "PASSED", "earned_points": 8.0},
            "title": {"severity": "PASSED", "earned_points": 10.0},
            "canonical": {"severity": "WARNING", "earned_points": 2.0},
        },
        recommendations=[{"check_id": "canonical"}],
        created_at=now,
    )

    diff = compare_audits(baseline, target)
    assert diff.overall_score_delta == 14.0
    assert diff.category_deltas["Technical SEO"].delta == 4.0
    assert diff.category_deltas["On-page SEO"].delta == 0.0

    assert [c.check_id for c in diff.improved_checks] == ["https"]
    assert [c.check_id for c in diff.regressed_checks] == ["canonical"]
    assert [c.check_id for c in diff.unchanged_checks] == ["title"]
    assert diff.resolved_check_ids == ["https"]
    assert diff.new_issue_check_ids == ["canonical"]


def test_compare_audits_handles_unscorable_overall_score_safely():
    now = datetime.now(timezone.utc)
    a = _StubAudit("1", "https://a.com", None, {}, {}, [], now)
    b = _StubAudit("2", "https://a.com", 90.0, {}, {}, [], now)

    diff = compare_audits(a, b)
    assert diff.overall_score_delta is None
