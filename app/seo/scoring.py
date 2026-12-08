"""Deterministic, configurable, and traceable SEO scoring engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from app.seo.models import CheckResult, SEOAuditReport


class Severity(str, Enum):
    """Standardized severity and verification status classifications."""

    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    INFO = "INFO"
    PASSED = "PASSED"
    NOT_CHECKED = "NOT_CHECKED"


DEFAULT_CATEGORY_WEIGHTS: dict[str, float] = {
    "Technical SEO": 25.0,
    "On-page SEO": 35.0,
    "Content": 20.0,
    "Links": 20.0,
}


@dataclass(frozen=True)
class CheckRubricEntry:
    """Explicit scoring rule metadata for a single SEO check."""

    check_id: str
    category: str
    max_points: float
    passing_condition: str
    partial_credit_condition: str | None
    failure_condition: str


@dataclass(frozen=True)
class ScoringRubric:
    """Configurable rubric validating that category weights sum to 100."""

    category_weights: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_CATEGORY_WEIGHTS)
    )
    check_allocations: dict[str, tuple[str, float]] = field(
        default_factory=lambda: {
            # Technical SEO (25 pts)
            "https": ("Technical SEO", 8.0),
            "viewport": ("Technical SEO", 7.0),
            "canonical": ("Technical SEO", 6.0),
            "robots_meta": ("Technical SEO", 4.0),
            # On-page SEO (35 pts)
            "title": ("On-page SEO", 10.0),
            "meta_description": ("On-page SEO", 10.0),
            "headings": ("On-page SEO", 15.0),
            # Content (20 pts)
            "word_count": ("Content", 8.0),
            "paragraphs": ("Content", 5.0),
            "images": ("Content", 7.0),
            # Links (20 pts)
            "links": ("Links", 20.0),
        }
    )

    def __post_init__(self) -> None:
        total_weight = round(sum(self.category_weights.values()), 6)
        if abs(total_weight - 100.0) > 1e-6:
            raise ValueError(
                f"Category weights must sum to 100.0, got {total_weight}."
            )
        for category, weight in self.category_weights.items():
            if weight < 0:
                raise ValueError(f"Category '{category}' weight cannot be negative.")
        for check_id, (category, pts) in self.check_allocations.items():
            if category not in self.category_weights:
                raise ValueError(
                    f"Check '{check_id}' references unknown category '{category}'."
                )
            if pts <= 0:
                raise ValueError(
                    f"Check '{check_id}' max_points must be positive, got {pts}."
                )


RUBRIC_DOCUMENTATION: dict[str, CheckRubricEntry] = {
    "https": CheckRubricEntry(
        check_id="https",
        category="Technical SEO",
        max_points=8.0,
        passing_condition="Final URL scheme is https.",
        partial_credit_condition=None,
        failure_condition="Final URL uses unencrypted http or non-HTTPS scheme.",
    ),
    "viewport": CheckRubricEntry(
        check_id="viewport",
        category="Technical SEO",
        max_points=7.0,
        passing_condition="<meta name='viewport'> present and includes width=device-width.",
        partial_credit_condition="Viewport tag exists without width=device-width or empty content (3.0 pts).",
        failure_condition="No <meta name='viewport'> tag present (0.0 pts).",
    ),
    "canonical": CheckRubricEntry(
        check_id="canonical",
        category="Technical SEO",
        max_points=6.0,
        passing_condition="Single valid <link rel='canonical'> resolves cleanly.",
        partial_credit_condition="Canonical tag missing, empty href, or multiple canonical tags (2.0 pts).",
        failure_condition="No full-credit canonical configuration.",
    ),
    "robots_meta": CheckRubricEntry(
        check_id="robots_meta",
        category="Technical SEO",
        max_points=4.0,
        passing_condition="Absent robots meta tag or directives allow indexing and link following.",
        partial_credit_condition="Either noindex or nofollow set, but not both (2.0 pts).",
        failure_condition="Both indexing and link following blocked (noindex + nofollow or none: 0.0 pts).",
    ),
    "title": CheckRubricEntry(
        check_id="title",
        category="On-page SEO",
        max_points=10.0,
        passing_condition="Single non-empty <title> within configurable length heuristic.",
        partial_credit_condition="Non-empty title outside heuristic length bounds or duplicate <title> tags (6.0 pts).",
        failure_condition="Missing or empty <title> element (0.0 pts).",
    ),
    "meta_description": CheckRubricEntry(
        check_id="meta_description",
        category="On-page SEO",
        max_points=10.0,
        passing_condition="Single non-empty <meta name='description'> within heuristic length bounds.",
        partial_credit_condition="Description exists but is outside length heuristic or duplicated (6.0 pts).",
        failure_condition="Meta description tag missing or content empty (0.0 pts).",
    ),
    "headings": CheckRubricEntry(
        check_id="headings",
        category="On-page SEO",
        max_points=15.0,
        passing_condition="Single non-empty <h1> with valid heading hierarchy.",
        partial_credit_condition="Multiple <h1> tags or skipped heading level such as <h3> without <h2> (9.0 pts).",
        failure_condition="Missing or empty <h1> heading (0.0 pts).",
    ),
    "word_count": CheckRubricEntry(
        check_id="word_count",
        category="Content",
        max_points=8.0,
        passing_condition="Visible body text meets configurable min_word_count heuristic.",
        partial_credit_condition="Visible text > 0 words but below min_word_count heuristic (4.0 pts).",
        failure_condition="Zero visible text words extracted (0.0 pts).",
    ),
    "paragraphs": CheckRubricEntry(
        check_id="paragraphs",
        category="Content",
        max_points=5.0,
        passing_condition="Non-empty visible <p> count meets min_paragraph_count heuristic.",
        partial_credit_condition="At least 1 visible <p> element, below min_paragraph_count heuristic (4.0 pts).",
        failure_condition="Zero non-empty <p> elements found (0.0 pts).",
    ),
    "images": CheckRubricEntry(
        check_id="images",
        category="Content",
        max_points=7.0,
        passing_condition="All <img> tags include an alt attribute (descriptive or intentional alt='').",
        partial_credit_condition="Proportional credit based on ratio of images with alt attribute.",
        failure_condition="All <img> tags missing alt attribute (0.0 pts); 0 images marked NOT_CHECKED.",
    ),
    "links": CheckRubricEntry(
        check_id="links",
        category="Links",
        max_points=20.0,
        passing_condition="Both internal (>=1) and external (>=1) HTTP(S) links extracted.",
        partial_credit_condition="Internal links only (16.0 pts) or external links only (8.0 pts).",
        failure_condition="Zero valid HTTP(S) anchor links found (0.0 pts).",
    ),
}


@dataclass(frozen=True)
class CheckScore:
    """Traceable score outcome for a single check."""

    check_id: str
    category: str
    severity: Severity
    max_points: float
    earned_points: float | None
    is_applicable: bool
    reason: str
    raw_status: str
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CategoryScore:
    """Normalized score summary for one of the four SEO categories."""

    category: str
    weight: float
    earned_points: float | None
    max_points: float
    raw_earned_points: float
    raw_applicable_max_points: float
    is_scorable: bool
    checks: tuple[CheckScore, ...]


@dataclass(frozen=True)
class ScoringResult:
    """Complete, traceable SEO score breakdown."""

    overall_score: float | None
    rounded_score: int | None
    max_score: float
    is_scorable: bool
    applicable_weight: float
    categories: dict[str, CategoryScore]
    check_scores: dict[str, CheckScore]
    severity_counts: dict[str, int]


def _score_https(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    if check.metrics.get("is_https"):
        return max_pts, Severity.PASSED, True, "Served over HTTPS."
    return 0.0, Severity.CRITICAL, True, check.explanation


def _score_viewport(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    if not check.exists:
        return 0.0, Severity.CRITICAL, True, check.explanation
    if check.metrics.get("has_device_width"):
        return max_pts, Severity.PASSED, True, check.explanation
    return round(max_pts * (3.0 / 7.0), 2), Severity.WARNING, True, check.explanation


def _score_canonical(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    if check.status == "pass":
        return max_pts, Severity.PASSED, True, check.explanation
    return round(max_pts * (2.0 / 6.0), 2), Severity.WARNING, True, check.explanation


def _score_robots(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    allows_index = check.metrics.get("allows_indexing", True)
    allows_follow = check.metrics.get("allows_following", True)
    if allows_index and allows_follow:
        return max_pts, Severity.PASSED, True, check.explanation
    if not allows_index and not allows_follow:
        return 0.0, Severity.CRITICAL, True, check.explanation
    return round(max_pts * 0.5, 2), Severity.WARNING, True, check.explanation


def _score_title(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    if not check.exists or not check.value:
        return 0.0, Severity.CRITICAL, True, check.explanation
    if check.status == "pass":
        return max_pts, Severity.PASSED, True, check.explanation
    return round(max_pts * 0.6, 2), Severity.WARNING, True, check.explanation


def _score_meta_description(
    check: CheckResult, max_pts: float
) -> tuple[float | None, Severity, bool, str]:
    if not check.exists or not check.value:
        return 0.0, Severity.WARNING, True, check.explanation
    if check.status == "pass":
        return max_pts, Severity.PASSED, True, check.explanation
    return round(max_pts * 0.6, 2), Severity.INFO, True, check.explanation


def _score_headings(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    h1_count = check.metrics.get("h1_count", 0)
    empty_h1_count = check.metrics.get("empty_h1_count", 0)
    if h1_count == 0 or empty_h1_count == h1_count:
        return 0.0, Severity.CRITICAL, True, check.explanation
    if check.status == "pass":
        return max_pts, Severity.PASSED, True, check.explanation
    return round(max_pts * 0.6, 2), Severity.WARNING, True, check.explanation


def _score_word_count(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    word_count = check.metrics.get("word_count", 0)
    if word_count == 0:
        return 0.0, Severity.CRITICAL, True, check.explanation
    if check.status == "pass":
        return max_pts, Severity.PASSED, True, check.explanation
    return round(max_pts * 0.5, 2), Severity.WARNING, True, check.explanation


def _score_paragraphs(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    non_empty = check.metrics.get("non_empty_paragraphs", 0)
    if non_empty == 0:
        return 0.0, Severity.WARNING, True, check.explanation
    if check.status == "pass":
        return max_pts, Severity.PASSED, True, check.explanation
    return round(max_pts * 0.8, 2), Severity.INFO, True, check.explanation


def _score_images(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    total = check.metrics.get("total_images", 0)
    if total == 0:
        return None, Severity.NOT_CHECKED, False, "No <img> elements on page; image alt check not applicable."
    missing_alt = check.metrics.get("images_missing_alt", 0)
    if missing_alt == 0:
        return max_pts, Severity.PASSED, True, check.explanation
    covered_ratio = max(0, total - missing_alt) / total
    earned = round(max_pts * covered_ratio, 2)
    severity = Severity.CRITICAL if missing_alt == total else Severity.WARNING
    return earned, severity, True, check.explanation


def _score_links(check: CheckResult, max_pts: float) -> tuple[float | None, Severity, bool, str]:
    internal = check.metrics.get("internal_links", 0)
    external = check.metrics.get("external_links", 0)
    if internal == 0 and external == 0:
        return 0.0, Severity.WARNING, True, check.explanation
    if internal > 0 and external > 0:
        return max_pts, Severity.PASSED, True, check.explanation
    if internal > 0:
        return round(max_pts * 0.8, 2), Severity.INFO, True, (
            f"Extracted {internal} internal link(s) and 0 external links."
        )
    return round(max_pts * 0.4, 2), Severity.WARNING, True, check.explanation


_SCORERS: dict[str, Callable[[CheckResult, float], tuple[float | None, Severity, bool, str]]] = {
    "https": _score_https,
    "viewport": _score_viewport,
    "canonical": _score_canonical,
    "robots_meta": _score_robots,
    "title": _score_title,
    "meta_description": _score_meta_description,
    "headings": _score_headings,
    "word_count": _score_word_count,
    "paragraphs": _score_paragraphs,
    "images": _score_images,
    "links": _score_links,
}


def _effective_check_max_points(
    rubric: ScoringRubric,
) -> dict[str, tuple[str, float]]:
    """Scale check allocations when category_weights are customized."""
    raw_category_totals: dict[str, float] = {cat: 0.0 for cat in rubric.category_weights}
    for _, (cat, pts) in rubric.check_allocations.items():
        raw_category_totals[cat] += pts

    effective: dict[str, tuple[str, float]] = {}
    for check_id, (cat, pts) in rubric.check_allocations.items():
        cat_weight = rubric.category_weights[cat]
        raw_total = raw_category_totals[cat]
        scaled_pts = (pts / raw_total) * cat_weight if raw_total > 0 else 0.0
        effective[check_id] = (cat, round(scaled_pts, 4))
    return effective


def score_audit_report(
    report: SEOAuditReport | None,
    *,
    rubric: ScoringRubric | None = None,
    unavailable_reason: str = "Check did not run or target website was unavailable.",
) -> ScoringResult:
    """Compute deterministic category and overall scores from an SEOAuditReport."""
    active_rubric = rubric or ScoringRubric()
    effective_allocations = _effective_check_max_points(active_rubric)
    checks_map = report.checks if report is not None else {}

    check_scores: dict[str, CheckScore] = {}
    checks_by_category: dict[str, list[CheckScore]] = {
        cat: [] for cat in active_rubric.category_weights
    }

    for check_id, (category, max_pts) in effective_allocations.items():
        raw_check = checks_map.get(check_id)
        if raw_check is None:
            cs = CheckScore(
                check_id=check_id,
                category=category,
                severity=Severity.NOT_CHECKED,
                max_points=round(max_pts, 2),
                earned_points=None,
                is_applicable=False,
                reason=unavailable_reason,
                raw_status="not_checked",
                metrics={},
            )
        else:
            scorer = _SCORERS[check_id]
            earned, severity, is_applicable, reason = scorer(raw_check, max_pts)
            cs = CheckScore(
                check_id=check_id,
                category=category,
                severity=severity,
                max_points=round(max_pts, 2),
                earned_points=round(earned, 2) if earned is not None else None,
                is_applicable=is_applicable,
                reason=reason,
                raw_status=raw_check.status,
                metrics=dict(raw_check.metrics),
            )
        check_scores[check_id] = cs
        checks_by_category[category].append(cs)

    categories: dict[str, CategoryScore] = {}
    scorable_weight = 0.0
    scorable_earned = 0.0

    for category, weight in active_rubric.category_weights.items():
        cat_checks = tuple(checks_by_category[category])
        applicable_checks = [c for c in cat_checks if c.is_applicable and c.earned_points is not None]
        raw_applicable_max = sum(c.max_points for c in applicable_checks)
        raw_earned = sum(c.earned_points for c in applicable_checks if c.earned_points is not None)

        if raw_applicable_max <= 0:
            categories[category] = CategoryScore(
                category=category,
                weight=round(weight, 2),
                earned_points=None,
                max_points=round(weight, 2),
                raw_earned_points=0.0,
                raw_applicable_max_points=0.0,
                is_scorable=False,
                checks=cat_checks,
            )
        else:
            normalized_cat_score = round((raw_earned / raw_applicable_max) * weight, 2)
            scorable_weight += weight
            scorable_earned += normalized_cat_score
            categories[category] = CategoryScore(
                category=category,
                weight=round(weight, 2),
                earned_points=normalized_cat_score,
                max_points=round(weight, 2),
                raw_earned_points=round(raw_earned, 2),
                raw_applicable_max_points=round(raw_applicable_max, 2),
                is_scorable=True,
                checks=cat_checks,
            )

    if scorable_weight <= 0:
        overall_score: float | None = None
        rounded_score: int | None = None
        is_scorable = False
    else:
        overall_score = round((scorable_earned / scorable_weight) * 100.0, 2)
        rounded_score = int(round(overall_score))
        is_scorable = True

    severity_counts = {sev.value: 0 for sev in Severity}
    for cs in check_scores.values():
        severity_counts[cs.severity.value] += 1

    return ScoringResult(
        overall_score=overall_score,
        rounded_score=rounded_score,
        max_score=100.0,
        is_scorable=is_scorable,
        applicable_weight=round(scorable_weight, 2),
        categories=categories,
        check_scores=check_scores,
        severity_counts=severity_counts,
    )
