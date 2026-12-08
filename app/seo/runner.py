"""Central SEO audit orchestrator combining extraction, scoring, and recommendations."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.schemas import AuditResponse, CategoryScoreSchema, SEOIssue, SEOMetrics
from app.seo.canonical import analyze_canonical
from app.seo.content import analyze_word_count
from app.seo.headings import analyze_headings
from app.seo.https import analyze_https
from app.seo.images import analyze_images
from app.seo.links import analyze_links
from app.seo.meta_description import analyze_meta_description
from app.seo.models import CheckResult, SEOAuditReport, SEOThresholds
from app.seo.open_graph import analyze_open_graph
from app.seo.paragraphs import analyze_paragraphs
from app.seo.recommendations import Recommendation, generate_recommendations
from app.seo.robots import analyze_robots_meta
from app.seo.scoring import ScoringResult, ScoringRubric, Severity, score_audit_report
from app.seo.structured_data import analyze_structured_data
from app.seo.title import analyze_title
from app.seo.viewport import analyze_viewport

_SEVERITY_TO_UI = {
    Severity.CRITICAL: "High",
    Severity.WARNING: "Medium",
    Severity.INFO: "Low",
}


def run_seo_audit(
    html: str,
    final_url: str,
    *,
    thresholds: SEOThresholds | None = None,
) -> SEOAuditReport:
    """Parse HTML once and run all independent SEO checks into a unified SEOAuditReport."""
    active_thresholds = thresholds or SEOThresholds()
    soup = BeautifulSoup(html or "", "html.parser")

    ordered_checks: list[CheckResult] = [
        analyze_https(final_url),
        analyze_title(soup, active_thresholds),
        analyze_meta_description(soup, active_thresholds),
        analyze_headings(soup),
        analyze_images(soup),
        analyze_links(soup, final_url),
        analyze_canonical(soup, final_url),
        analyze_robots_meta(soup),
        analyze_viewport(soup),
        analyze_word_count(soup, active_thresholds),
        analyze_paragraphs(soup, active_thresholds),
        analyze_structured_data(soup),
        analyze_open_graph(soup, final_url),
    ]

    checks = {item.check_id: item for item in ordered_checks}

    findings_by_severity = {"high": 0, "medium": 0, "low": 0, "none": 0}
    for item in ordered_checks:
        findings_by_severity[item.severity] += 1

    summary_metrics = {
        "is_https": checks["https"].metrics["is_https"],
        "title_length": checks["title"].metrics["length"],
        "meta_description_length": checks["meta_description"].metrics["length"],
        "h1_count": checks["headings"].metrics["h1_count"],
        "h2_count": checks["headings"].metrics["h2_count"],
        "h3_count": checks["headings"].metrics["h3_count"],
        "total_headings": checks["headings"].metrics["total_headings"],
        "total_images": checks["images"].metrics["total_images"],
        "images_missing_alt": checks["images"].metrics["images_missing_alt"],
        "images_empty_alt": checks["images"].metrics["images_empty_alt"],
        "internal_links": checks["links"].metrics["internal_links"],
        "external_links": checks["links"].metrics["external_links"],
        "word_count": checks["word_count"].metrics["word_count"],
        "paragraph_count": checks["paragraphs"].metrics["non_empty_paragraphs"],
        "structured_data_jsonld_count": checks["structured_data"].metrics["valid_jsonld_count"],
        "open_graph_present_count": checks["open_graph"].metrics["present_count"],
    }

    return SEOAuditReport(
        final_url=final_url,
        checks=checks,
        summary_metrics=summary_metrics,
        findings_by_severity=findings_by_severity,
    )


def build_audit_response(
    *,
    requested_url: str,
    final_url: str,
    status_code: int,
    report: SEOAuditReport,
    scoring: ScoringResult,
    recommendations: list[Recommendation],
    audit_id: str | None = None,
    created_at=None,
) -> AuditResponse:
    """Adapt extraction, scoring, and recommendation results into AuditResponse."""
    checks = report.checks
    title_val = checks["title"].value
    desc_val = checks["meta_description"].value
    viewport_val = checks["viewport"].value
    canonical_val = checks["canonical"].value

    metrics = SEOMetrics(
        is_https=checks["https"].metrics["is_https"],
        title=title_val if title_val else None,
        title_length=checks["title"].metrics["length"],
        meta_description=desc_val if desc_val else None,
        meta_description_length=checks["meta_description"].metrics["length"],
        h1_count=checks["headings"].metrics["h1_count"],
        h2_count=checks["headings"].metrics["h2_count"],
        h3_count=checks["headings"].metrics["h3_count"],
        total_images=checks["images"].metrics["total_images"],
        images_missing_alt=checks["images"].metrics["images_missing_alt"],
        internal_links=checks["links"].metrics["internal_links"],
        external_links=checks["links"].metrics["external_links"],
        canonical_url=canonical_val if canonical_val else None,
        has_viewport=bool(checks["viewport"].exists and viewport_val),
        viewport_content=viewport_val if viewport_val else None,
        word_count=checks["word_count"].metrics["word_count"],
    )

    issues: list[SEOIssue] = [
        SEOIssue(
            code=rec.check_id.upper(),
            title=rec.title,
            severity=_SEVERITY_TO_UI[rec.severity],
            points_deducted=int(round(rec.points_recoverable)),
            description=rec.finding,
            recommendation=rec.action,
        )
        for rec in recommendations
    ]

    category_scores = {
        name: CategoryScoreSchema(
            weight=cat.weight,
            earned_points=cat.earned_points,
            max_points=cat.max_points,
            raw_earned_points=cat.raw_earned_points,
            raw_applicable_max_points=cat.raw_applicable_max_points,
            is_scorable=cat.is_scorable,
        )
        for name, cat in scoring.categories.items()
    }

    score = scoring.rounded_score if scoring.rounded_score is not None else 0

    return AuditResponse(
        audit_id=audit_id,
        status="complete",
        created_at=created_at,
        requested_url=requested_url,
        final_url=final_url,
        status_code=status_code,
        score=score,
        max_score=100,
        is_scorable=scoring.is_scorable,
        category_scores=category_scores,
        metrics=metrics,
        issues=issues,
        recommendations=[rec.action for rec in recommendations],
    )


def analyze_html(
    html: str,
    requested_url: str,
    final_url: str,
    status_code: int,
    *,
    thresholds: SEOThresholds | None = None,
    rubric: ScoringRubric | None = None,
) -> AuditResponse:
    """Run extraction, scoring, and recommendation engines and adapt to AuditResponse."""
    report = run_seo_audit(html, final_url, thresholds=thresholds)
    scoring = score_audit_report(report, rubric=rubric)
    recs = generate_recommendations(scoring, report)
    return build_audit_response(
        requested_url=requested_url,
        final_url=final_url,
        status_code=status_code,
        report=report,
        scoring=scoring,
        recommendations=recs,
    )
