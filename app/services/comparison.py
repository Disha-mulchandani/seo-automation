"""Historical SEO audit comparison service operating on persisted audit DTOs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

_SEVERITY_RANK = {
    "CRITICAL": 4,
    "WARNING": 3,
    "INFO": 2,
    "NOT_CHECKED": 1,
    "PASSED": 0,
}


class ComparableAudit(Protocol):
    """Minimal structural interface satisfied by SavedAuditDTO."""

    id: str
    final_url: str
    overall_score: float | None
    category_scores: dict[str, Any]
    checks: dict[str, Any]
    recommendations: list[dict[str, Any]]
    created_at: Any


@dataclass(frozen=True)
class CheckDiff:
    """Change summary for a single check between baseline and target audits."""

    check_id: str
    baseline_severity: str
    target_severity: str
    baseline_points: float | None
    target_points: float | None
    points_delta: float | None


@dataclass(frozen=True)
class CategoryDiff:
    """Score change summary for one rubric category."""

    category: str
    baseline_points: float | None
    target_points: float | None
    delta: float | None


@dataclass(frozen=True)
class AuditComparisonResult:
    """Complete deterministic diff between two historical audits."""

    baseline_id: str
    target_id: str
    baseline_url: str
    target_url: str
    baseline_score: float | None
    target_score: float | None
    overall_score_delta: float | None
    category_deltas: dict[str, CategoryDiff]
    improved_checks: list[CheckDiff]
    regressed_checks: list[CheckDiff]
    unchanged_checks: list[CheckDiff]
    resolved_check_ids: list[str]
    new_issue_check_ids: list[str]


def compare_audits(
    baseline: ComparableAudit,
    target: ComparableAudit,
) -> AuditComparisonResult:
    """Compare two stored audits and classify improvements, regressions, and score deltas."""
    if baseline.overall_score is not None and target.overall_score is not None:
        overall_delta: float | None = round(target.overall_score - baseline.overall_score, 2)
    else:
        overall_delta = None

    all_categories = sorted(
        set(baseline.category_scores.keys()) | set(target.category_scores.keys())
    )
    category_deltas: dict[str, CategoryDiff] = {}
    for category in all_categories:
        b_pts = baseline.category_scores.get(category, {}).get("earned_points")
        t_pts = target.category_scores.get(category, {}).get("earned_points")
        delta = (
            round(float(t_pts) - float(b_pts), 2)
            if b_pts is not None and t_pts is not None
            else None
        )
        category_deltas[category] = CategoryDiff(
            category=category,
            baseline_points=b_pts,
            target_points=t_pts,
            delta=delta,
        )

    improved: list[CheckDiff] = []
    regressed: list[CheckDiff] = []
    unchanged: list[CheckDiff] = []

    all_checks = sorted(set(baseline.checks.keys()) | set(target.checks.keys()))
    for check_id in all_checks:
        b_info = baseline.checks.get(check_id, {})
        t_info = target.checks.get(check_id, {})

        b_sev = str(b_info.get("severity", "NOT_CHECKED"))
        t_sev = str(t_info.get("severity", "NOT_CHECKED"))
        b_pts = b_info.get("earned_points")
        t_pts = t_info.get("earned_points")
        pts_delta = (
            round(float(t_pts) - float(b_pts), 2)
            if b_pts is not None and t_pts is not None
            else None
        )

        diff = CheckDiff(
            check_id=check_id,
            baseline_severity=b_sev,
            target_severity=t_sev,
            baseline_points=b_pts,
            target_points=t_pts,
            points_delta=pts_delta,
        )

        b_rank = _SEVERITY_RANK.get(b_sev, 1)
        t_rank = _SEVERITY_RANK.get(t_sev, 1)

        if (pts_delta is not None and pts_delta > 0) or t_rank < b_rank:
            improved.append(diff)
        elif (pts_delta is not None and pts_delta < 0) or t_rank > b_rank:
            regressed.append(diff)
        else:
            unchanged.append(diff)

    baseline_rec_ids = {
        str(rec.get("check_id")) for rec in baseline.recommendations if rec.get("check_id")
    }
    target_rec_ids = {
        str(rec.get("check_id")) for rec in target.recommendations if rec.get("check_id")
    }

    return AuditComparisonResult(
        baseline_id=baseline.id,
        target_id=target.id,
        baseline_url=baseline.final_url,
        target_url=target.final_url,
        baseline_score=baseline.overall_score,
        target_score=target.overall_score,
        overall_score_delta=overall_delta,
        category_deltas=category_deltas,
        improved_checks=improved,
        regressed_checks=regressed,
        unchanged_checks=unchanged,
        resolved_check_ids=sorted(baseline_rec_ids - target_rec_ids),
        new_issue_check_ids=sorted(target_rec_ids - baseline_rec_ids),
    )
