"""Parameterized database operations and serialization for SEO audit records."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.database import DatabaseError, SerializationError
from app.db.models import AUDIT_SCHEMA_VERSION, AuditRecord
from app.seo.models import SEOAuditReport
from app.seo.recommendations import Recommendation
from app.seo.scoring import ScoringResult


@dataclass(frozen=True)
class SavedAuditDTO:
    """Deserialized full audit record returned from persistence."""

    id: str
    schema_version: str
    requested_url: str
    final_url: str
    http_status_code: int
    overall_score: float | None
    is_scorable: bool
    category_scores: dict[str, Any]
    checks: dict[str, Any]
    recommendations: list[dict[str, Any]]
    summary_metrics: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class AuditSummaryDTO:
    """Lightweight summary record for recent audit history listings."""

    id: str
    schema_version: str
    requested_url: str
    final_url: str
    http_status_code: int
    overall_score: float | None
    is_scorable: bool
    recommendation_count: int
    created_at: datetime


def _sanitize_url_for_storage(raw_url: str) -> str:
    """Strip any embedded username/password from a URL before persistence."""
    parsed = urlsplit(raw_url)
    if parsed.username is None and parsed.password is None:
        return raw_url

    hostname = parsed.hostname or ""
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    netloc = f"{hostname}:{parsed.port}" if parsed.port else hostname
    return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))


def _to_json_safe(value: Any) -> Any:
    """Recursively convert dataclasses, Enums, and tuples into JSON-safe primitives."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json_safe(item) for item in value]
    return value


def serialize_audit_payload(
    *,
    report: SEOAuditReport,
    scoring: ScoringResult,
    recommendations: list[Recommendation],
) -> dict[str, Any]:
    """Serialize domain SEO objects into versioned, JSON-compatible payloads."""
    try:
        category_scores = {
            name: {
                "weight": cat.weight,
                "earned_points": cat.earned_points,
                "max_points": cat.max_points,
                "raw_earned_points": cat.raw_earned_points,
                "raw_applicable_max_points": cat.raw_applicable_max_points,
                "is_scorable": cat.is_scorable,
            }
            for name, cat in scoring.categories.items()
        }

        checks_payload: dict[str, Any] = {}
        for check_id, check_score in scoring.check_scores.items():
            raw_check = report.checks.get(check_id)
            checks_payload[check_id] = {
                "title": raw_check.title if raw_check is not None else check_id.replace("_", " ").title(),
                "category": check_score.category,
                "severity": check_score.severity.value,
                "max_points": check_score.max_points,
                "earned_points": check_score.earned_points,
                "is_applicable": check_score.is_applicable,
                "reason": check_score.reason,
                "exists": raw_check.exists if raw_check is not None else False,
                "value": _to_json_safe(raw_check.value) if raw_check is not None else None,
                "metrics": _to_json_safe(check_score.metrics),
                "explanation": raw_check.explanation if raw_check is not None else check_score.reason,
                "recommendation": raw_check.recommendation if raw_check is not None else None,
            }

        recs_payload = [_to_json_safe(asdict(rec)) for rec in recommendations]
        summary_metrics = _to_json_safe(report.summary_metrics)

        return {
            "schema_version": AUDIT_SCHEMA_VERSION,
            "category_scores": category_scores,
            "checks": checks_payload,
            "recommendations": recs_payload,
            "summary_metrics": summary_metrics,
        }
    except (TypeError, ValueError, AttributeError) as exc:
        raise SerializationError(f"Failed to serialize audit payload: {exc}") from exc


def deserialize_audit_record(record: AuditRecord) -> SavedAuditDTO:
    """Validate and convert an AuditRecord ORM row into a SavedAuditDTO."""
    if not isinstance(record.category_scores_json, dict) or not isinstance(record.checks_json, dict):
        raise SerializationError(f"Corrupted structured JSON payload in audit '{record.id}'.")
    if not isinstance(record.recommendations_json, list) or not isinstance(
        record.summary_metrics_json, dict
    ):
        raise SerializationError(f"Corrupted recommendations or metrics payload in audit '{record.id}'.")

    created_at = record.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    return SavedAuditDTO(
        id=record.id,
        schema_version=record.schema_version,
        requested_url=record.requested_url,
        final_url=record.final_url,
        http_status_code=record.http_status_code,
        overall_score=record.overall_score,
        is_scorable=record.is_scorable,
        category_scores=dict(record.category_scores_json),
        checks=dict(record.checks_json),
        recommendations=list(record.recommendations_json),
        summary_metrics=dict(record.summary_metrics_json),
        created_at=created_at,
    )


def save_audit(
    session: Session,
    *,
    requested_url: str,
    final_url: str,
    http_status_code: int,
    report: SEOAuditReport,
    scoring: ScoringResult,
    recommendations: list[Recommendation],
) -> SavedAuditDTO:
    """Persist a completed SEO audit record using parameterized ORM operations."""
    payload = serialize_audit_payload(
        report=report,
        scoring=scoring,
        recommendations=recommendations,
    )

    record = AuditRecord(
        schema_version=payload["schema_version"],
        requested_url=_sanitize_url_for_storage(requested_url),
        final_url=_sanitize_url_for_storage(final_url),
        http_status_code=http_status_code,
        overall_score=scoring.overall_score,
        is_scorable=scoring.is_scorable,
        category_scores_json=payload["category_scores"],
        checks_json=payload["checks"],
        recommendations_json=payload["recommendations"],
        summary_metrics_json=payload["summary_metrics"],
    )

    try:
        session.add(record)
        session.commit()
        session.refresh(record)
    except SQLAlchemyError as exc:
        session.rollback()
        raise DatabaseError(f"Failed to save audit record: {exc}") from exc

    return deserialize_audit_record(record)


def get_audit_by_id(session: Session, audit_id: str) -> SavedAuditDTO | None:
    """Retrieve a saved audit by its unique ID, returning None if not found."""
    cleaned_id = audit_id.strip() if isinstance(audit_id, str) else ""
    if not cleaned_id:
        return None

    try:
        stmt = select(AuditRecord).where(AuditRecord.id == cleaned_id)
        record = session.execute(stmt).scalar_one_or_none()
    except SQLAlchemyError as exc:
        raise DatabaseError(f"Failed to fetch audit '{cleaned_id}': {exc}") from exc

    if record is None:
        return None
    return deserialize_audit_record(record)


def list_recent_audits(
    session: Session,
    *,
    limit: int = 20,
    offset: int = 0,
) -> list[AuditSummaryDTO]:
    """Return recent audit summaries ordered newest-first."""
    if not (1 <= limit <= 100):
        raise ValueError("limit must be between 1 and 100.")
    if offset < 0:
        raise ValueError("offset must be non-negative.")

    try:
        stmt = (
            select(AuditRecord)
            .order_by(AuditRecord.created_at.desc(), AuditRecord.id.desc())
            .limit(limit)
            .offset(offset)
        )
        records = session.execute(stmt).scalars().all()
    except SQLAlchemyError as exc:
        raise DatabaseError(f"Failed to list recent audits: {exc}") from exc

    summaries: list[AuditSummaryDTO] = []
    for record in records:
        created_at = record.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        rec_count = len(record.recommendations_json) if isinstance(record.recommendations_json, list) else 0
        summaries.append(
            AuditSummaryDTO(
                id=record.id,
                schema_version=record.schema_version,
                requested_url=record.requested_url,
                final_url=record.final_url,
                http_status_code=record.http_status_code,
                overall_score=record.overall_score,
                is_scorable=record.is_scorable,
                recommendation_count=rec_count,
                created_at=created_at,
            )
        )
    return summaries
