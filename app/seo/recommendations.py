"""Rule-based SEO recommendation generator derived strictly from actual findings."""

from __future__ import annotations

from dataclasses import dataclass

from app.seo.models import CheckResult, SEOAuditReport
from app.seo.scoring import CheckScore, ScoringResult, Severity

_SEVERITY_PRIORITY = {
    Severity.CRITICAL: 1,
    Severity.WARNING: 2,
    Severity.INFO: 3,
    Severity.PASSED: 4,
    Severity.NOT_CHECKED: 5,
}


@dataclass(frozen=True)
class Recommendation:
    """Actionable, non-fabricated recommendation linked to a scored check."""

    check_id: str
    category: str
    severity: Severity
    priority: int
    title: str
    finding: str
    action: str
    context_note: str
    points_recoverable: float


_STATIC_GUIDANCE: dict[str, tuple[str, str]] = {
    "https": (
        "Serve the website over HTTPS and configure permanent redirects from HTTP to HTTPS.",
        "HTTPS is a baseline security signal and a confirmed lightweight ranking signal.",
    ),
    "viewport": (
        "Add <meta name='viewport' content='width=device-width, initial-scale=1.0'> inside <head>.",
        "Required for responsive mobile rendering, which affects mobile usability.",
    ),
    "canonical": (
        "Add a single self-referencing <link rel='canonical' href='...'> pointing to the preferred URL.",
        "Helps search engines consolidate duplicate URLs; not an independent ranking boost.",
    ),
    "robots_meta": (
        "Review <meta name='robots'> directives and remove noindex/nofollow if the page should rank.",
        "Blocking directives directly prevent indexing or link discovery when present.",
    ),
    "title": (
        "Provide one clear, unique <title> tag inside <head> summarizing the page topic.",
        "Title relevance is important; character length ranges (30-60) are display heuristics, not hard ranking rules.",
    ),
    "meta_description": (
        "Write one concise <meta name='description'> summarizing the page for searchers.",
        "Meta descriptions do not directly boost rankings but strongly influence snippet clarity and click-through rate.",
    ),
    "headings": (
        "Ensure one descriptive <h1> defines the main topic and use <h2>/<h3> tags in logical order.",
        "Clear heading hierarchy aids accessibility and topic structure; heading counts are editorial guidelines.",
    ),
    "word_count": (
        "Expand crawlable body text if the page lacks sufficient context to answer user intent.",
        "Word count is a heuristic for thin-content risk—concise pages can still rank well when intent is simple.",
    ),
    "paragraphs": (
        "Organize visible text into readable <p> paragraphs rather than unformatted blocks.",
        "Improves readability and DOM semantics; paragraph count itself is a usability heuristic.",
    ),
    "images": (
        "Add descriptive alt attributes to informative <img> elements (keep alt='' only for decorative images).",
        "Alt text improves accessibility and helps image search understand visual content.",
    ),
    "links": (
        "Include contextual internal links to related site pages (and authoritative external sources where useful).",
        "Internal links aid crawlability and site architecture; link presence here does not verify HTTP status.",
    ),
}


def _build_dynamic_action(check_score: CheckScore, check_result: CheckResult | None) -> str:
    default_action, _ = _STATIC_GUIDANCE[check_score.check_id]

    if check_score.check_id == "images" and check_result is not None:
        missing = check_score.metrics.get("images_missing_alt", 0)
        if missing > 0:
            return (
                f"Add descriptive alt attributes to the {missing} image(s) missing an alt attribute "
                "(use alt='' only for decorative graphics)."
            )

    if check_score.check_id == "links" and check_result is not None:
        internal = check_score.metrics.get("internal_links", 0)
        external = check_score.metrics.get("external_links", 0)
        if internal > 0 and external == 0:
            return "Optionally add relevant external reference links where citing external sources adds value."

    if check_result is not None and check_result.recommendation:
        return check_result.recommendation
    return default_action


def generate_recommendations(
    scoring_result: ScoringResult,
    report: SEOAuditReport | None = None,
) -> list[Recommendation]:
    """Generate prioritized recommendations strictly from non-passing scored checks."""
    checks_map = report.checks if report is not None else {}
    recommendations: list[Recommendation] = []

    for check_id, cs in scoring_result.check_scores.items():
        if cs.severity in (Severity.PASSED, Severity.NOT_CHECKED):
            continue

        raw_check = checks_map.get(check_id)
        title = raw_check.title if raw_check is not None else check_id.replace("_", " ").title()
        _, context_note = _STATIC_GUIDANCE.get(
            check_id,
            ("Review this SEO signal.", "Treat heuristic thresholds as guidance rather than strict rules."),
        )
        action = _build_dynamic_action(cs, raw_check)
        recoverable = round(max(0.0, cs.max_points - (cs.earned_points or 0.0)), 2)

        recommendations.append(
            Recommendation(
                check_id=check_id,
                category=cs.category,
                severity=cs.severity,
                priority=_SEVERITY_PRIORITY[cs.severity],
                title=title,
                finding=cs.reason,
                action=action,
                context_note=context_note,
                points_recoverable=recoverable,
            )
        )

    recommendations.sort(
        key=lambda rec: (rec.priority, -rec.points_recoverable, rec.check_id)
    )
    return recommendations
