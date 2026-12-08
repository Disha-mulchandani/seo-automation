"""SQLAlchemy ORM models for persistent SEO audit storage."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

AUDIT_SCHEMA_VERSION = "1.0.0"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AuditRecord(Base):
    """Persistent, versioned record of a completed SEO audit."""

    __tablename__ = "seo_audits"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    schema_version: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=AUDIT_SCHEMA_VERSION,
    )
    requested_url: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
        index=True,
    )
    final_url: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
        index=True,
    )
    http_status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_scorable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    category_scores_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    checks_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    recommendations_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    summary_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )
