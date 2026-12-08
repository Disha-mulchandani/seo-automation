"""Unit tests for app.seo.scoring and app.seo.recommendations."""

from __future__ import annotations

import pytest

from app.seo.models import CheckResult, SEOAuditReport
from app.seo.recommendations import generate_recommendations
from app.seo.scoring import (
    ScoringRubric,
    Severity,
    score_audit_report,
)


def _check(
    check_id: str,
    *,
    status: str = "pass",
    severity: str = "none",
    exists: bool = True,
    value: object = "ok",
    metrics: dict | None = None,
    explanation: str = "Checked.",
    recommendation: str | None = None,
) -> CheckResult:
    return CheckResult(
        check_id=check_id,
        title=check_id.replace("_", " ").title(),
        exists=exists,
        value=value,
        metrics=metrics or {},
        status=status,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        explanation=explanation,
        recommendation=recommendation,
    )


def _perfect_report() -> SEOAuditReport:
    return SEOAuditReport(
        final_url="https://example.com/",
        checks={
            "https": _check("https", metrics={"is_https": True}),
            "viewport": _check("viewport", metrics={"has_device_width": True}),
            "canonical": _check("canonical", value="https://example.com/"),
            "robots_meta": _check(
                "robots_meta",
                exists=False,
                value=None,
                metrics={"allows_indexing": True, "allows_following": True},
            ),
            "title": _check("title", value="Example SEO Audit Page Title", metrics={"length": 28}),
            "meta_description": _check(
                "meta_description",
                value="Concise page description within bounds.",
                metrics={"length": 110},
            ),
            "headings": _check(
                "headings",
                metrics={"h1_count": 1, "empty_h1_count": 0, "h2_count": 2, "h3_count": 1},
            ),
            "word_count": _check("word_count", metrics={"word_count": 450}),
            "paragraphs": _check("paragraphs", metrics={"non_empty_paragraphs": 4}),
            "images": _check(
                "images",
                metrics={"total_images": 3, "images_missing_alt": 0, "images_empty_alt": 1},
            ),
            "links": _check("links", metrics={"internal_links": 5, "external_links": 2}),
        },
    )


def test_rubric_requires_weights_to_sum_to_100():
    with pytest.raises(ValueError):
        ScoringRubric(
            category_weights={
                "Technical SEO": 30.0,
                "On-page SEO": 35.0,
                "Content": 20.0,
                "Links": 20.0,
            }
        )


def test_perfect_audit_scores_100_and_generates_no_recommendations():
    report = _perfect_report()
    result = score_audit_report(report)

    assert result.is_scorable is True
    assert result.overall_score == 100.0
    assert result.rounded_score == 100
    assert result.categories["Technical SEO"].earned_points == 25.0
    assert result.categories["On-page SEO"].earned_points == 35.0
    assert result.categories["Content"].earned_points == 20.0
    assert result.categories["Links"].earned_points == 20.0
    assert generate_recommendations(result, report) == []


def test_missing_title_awards_zero_out_of_10_and_creates_critical_recommendation():
    report = _perfect_report()
    report.checks["title"] = _check(
        "title",
        status="fail",
        severity="high",
        exists=False,
        value=None,
        metrics={"title_count": 0, "length": 0},
        explanation="No <title> element was found in the HTML document.",
        recommendation="Add a unique, descriptive <title> tag inside <head>.",
    )

    result = score_audit_report(report)
    title_score = result.check_scores["title"]
    assert title_score.max_points == 10.0
    assert title_score.earned_points == 0.0
    assert title_score.severity == Severity.CRITICAL
    assert result.categories["On-page SEO"].earned_points == 25.0
    assert result.overall_score == 90.0

    recs = generate_recommendations(result, report)
    assert len(recs) == 1
    assert recs[0].check_id == "title"
    assert recs[0].severity == Severity.CRITICAL
    assert recs[0].points_recoverable == 10.0


def test_unavailable_website_marks_all_not_checked_without_zero_penalty():
    result = score_audit_report(None, unavailable_reason="Target website returned HTTP 503.")

    assert result.is_scorable is False
    assert result.overall_score is None
    assert result.rounded_score is None
    assert result.applicable_weight == 0.0
    assert result.severity_counts["NOT_CHECKED"] == 11
    for cat in result.categories.values():
        assert cat.is_scorable is False
        assert cat.earned_points is None
    assert generate_recommendations(result, None) == []


def test_zero_images_normalizes_content_category_without_penalizing():
    report = _perfect_report()
    report.checks["images"] = _check(
        "images",
        status="info",
        severity="none",
        exists=False,
        metrics={"total_images": 0, "images_missing_alt": 0, "images_empty_alt": 0},
    )

    result = score_audit_report(report)
    assert result.check_scores["images"].severity == Severity.NOT_CHECKED
    assert result.check_scores["images"].earned_points is None
    # Remaining Content checks: word_count (8/8) + paragraphs (5/5) = 13/13 -> normalized to 20.0
    content_cat = result.categories["Content"]
    assert content_cat.raw_applicable_max_points == 13.0
    assert content_cat.earned_points == 20.0
    assert result.overall_score == 100.0


def test_partial_credit_and_deterministic_recommendation_ordering():
    report = _perfect_report()
    # Technical: https fails (-8 -> CRITICAL), viewport missing width (-4 -> WARNING)
    report.checks["https"] = _check("https", status="fail", severity="high", metrics={"is_https": False})
    report.checks["viewport"] = _check(
        "viewport", status="warning", severity="low", exists=True, value="initial-scale=1",
        metrics={"has_device_width": False}
    )
    # Content: 2 of 4 images missing alt -> half of 7 = 3.5
    report.checks["images"] = _check(
        "images", status="warning", severity="medium",
        metrics={"total_images": 4, "images_missing_alt": 2, "images_empty_alt": 0}
    )
    # Links: internal only -> 16/20 (INFO)
    report.checks["links"] = _check(
        "links", status="pass", severity="none",
        metrics={"internal_links": 4, "external_links": 0}
    )

    r1 = score_audit_report(report)
    r2 = score_audit_report(report)
    assert r1 == r2  # Strictly deterministic

    recs = generate_recommendations(r1, report)
    assert [rec.check_id for rec in recs] == ["https", "viewport", "images", "links"]
    assert recs[0].severity == Severity.CRITICAL
    assert recs[1].severity == Severity.WARNING
    assert recs[3].severity == Severity.INFO


def test_custom_category_weights_scale_check_allocations():
    rubric = ScoringRubric(
        category_weights={
            "Technical SEO": 40.0,
            "On-page SEO": 30.0,
            "Content": 20.0,
            "Links": 10.0,
        }
    )
    report = _perfect_report()
    result = score_audit_report(report, rubric=rubric)
    assert result.overall_score == 100.0
    assert result.categories["Technical SEO"].max_points == 40.0
    assert result.categories["Links"].max_points == 10.0
