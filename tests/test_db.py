"""Unit tests for app.db.database, app.db.models, and app.db.repository."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.db.database import (
    DatabaseError,
    SerializationError,
    dispose_engines,
    get_engine,
    get_session_factory,
    init_db,
    session_scope,
)
from app.db.models import AUDIT_SCHEMA_VERSION, AuditRecord
from app.db.repository import (
    deserialize_audit_record,
    get_audit_by_id,
    list_recent_audits,
    save_audit,
)
from app.seo.models import CheckResult, SEOAuditReport
from app.seo.recommendations import generate_recommendations
from app.seo.scoring import score_audit_report


def _sample_audit_objects(final_url: str = "https://example.com/") -> tuple:
    report = SEOAuditReport(
        final_url=final_url,
        checks={
            "https": CheckResult(
                check_id="https",
                title="HTTPS Security",
                exists=True,
                value="https",
                metrics={"is_https": True},
                status="pass",
                severity="none",
                explanation="Served over HTTPS.",
            ),
            "title": CheckResult(
                check_id="title",
                title="Page Title",
                exists=False,
                value=None,
                metrics={"title_count": 0, "length": 0},
                status="fail",
                severity="high",
                explanation="No <title> element was found.",
                recommendation="Add a unique <title> tag inside <head>.",
            ),
        },
        summary_metrics={"is_https": True, "title_length": 0},
        findings_by_severity={"high": 1, "medium": 0, "low": 0, "none": 1},
    )
    scoring = score_audit_report(report)
    recommendations = generate_recommendations(scoring, report)
    return report, scoring, recommendations


@pytest.fixture()
def db_session():
    url = "sqlite:///:memory:"
    engine = get_engine(url)
    init_db(engine)
    factory = get_session_factory(url)
    with session_scope(factory) as session:
        yield session
    dispose_engines()


def test_engine_is_cached_avoiding_duplicate_connections():
    url = "sqlite:///:memory:"
    e1 = get_engine(url)
    e2 = get_engine(url)
    assert e1 is e2
    dispose_engines()


def test_save_and_retrieve_audit_by_id(db_session):
    report, scoring, recs = _sample_audit_objects("https://example.com/page")

    saved = save_audit(
        db_session,
        requested_url="https://user:secret@example.com/page",
        final_url="https://example.com/page",
        http_status_code=200,
        report=report,
        scoring=scoring,
        recommendations=recs,
    )

    assert saved.id
    assert saved.schema_version == AUDIT_SCHEMA_VERSION
    assert saved.requested_url == "https://example.com/page"  # Credentials scrubbed
    assert saved.created_at.tzinfo is not None

    fetched = get_audit_by_id(db_session, saved.id)
    assert fetched is not None
    assert fetched.id == saved.id
    assert fetched.overall_score == scoring.overall_score
    assert fetched.checks["title"]["severity"] == "CRITICAL"
    assert len(fetched.recommendations) == len(recs)


def test_get_audit_by_id_returns_none_when_missing_or_empty(db_session):
    assert get_audit_by_id(db_session, "nonexistent-uuid") is None
    assert get_audit_by_id(db_session, "   ") is None


def test_list_recent_audits_returns_newest_first_and_paginates(db_session):
    report, scoring, recs = _sample_audit_objects()
    base_time = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)

    for idx in range(3):
        dto = save_audit(
            db_session,
            requested_url=f"https://example.com/{idx}",
            final_url=f"https://example.com/{idx}",
            http_status_code=200,
            report=report,
            scoring=scoring,
            recommendations=recs,
        )
        record = db_session.get(AuditRecord, dto.id)
        record.created_at = base_time + timedelta(minutes=idx)
    db_session.commit()

    page1 = list_recent_audits(db_session, limit=2, offset=0)
    page2 = list_recent_audits(db_session, limit=2, offset=2)

    assert [item.final_url for item in page1] == [
        "https://example.com/2",
        "https://example.com/1",
    ]
    assert [item.final_url for item in page2] == ["https://example.com/0"]

    with pytest.raises(ValueError):
        list_recent_audits(db_session, limit=0)


def test_database_error_rolls_back_and_wraps_sqlalchemy_error():
    mock_session = MagicMock()
    mock_session.commit.side_effect = SQLAlchemyError("disk I/O error")
    report, scoring, recs = _sample_audit_objects()

    with pytest.raises(DatabaseError):
        save_audit(
            mock_session,
            requested_url="https://example.com/",
            final_url="https://example.com/",
            http_status_code=200,
            report=report,
            scoring=scoring,
            recommendations=recs,
        )
    mock_session.rollback.assert_called_once()


def test_corrupted_json_raises_serialization_error():
    bad_record = AuditRecord(
        id="bad-id",
        schema_version=AUDIT_SCHEMA_VERSION,
        requested_url="https://example.com/",
        final_url="https://example.com/",
        http_status_code=200,
        overall_score=50.0,
        is_scorable=True,
        category_scores_json="not-a-dict",  # type: ignore[arg-type]
        checks_json={},
        recommendations_json=[],
        summary_metrics_json={},
        created_at=datetime.now(timezone.utc),
    )
    with pytest.raises(SerializationError):
        deserialize_audit_record(bad_record)
