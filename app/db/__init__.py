"""Database package exports."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.db.database import (
        Base,
        DatabaseError,
        SerializationError,
        dispose_engines,
        get_db,
        get_engine,
        get_session_factory,
        init_db,
        session_scope,
    )
    from app.db.models import AUDIT_SCHEMA_VERSION, AuditRecord
    from app.db.repository import (
        AuditSummaryDTO,
        SavedAuditDTO,
        get_audit_by_id,
        list_recent_audits,
        save_audit,
    )

__all__ = [
    "AUDIT_SCHEMA_VERSION",
    "AuditRecord",
    "AuditSummaryDTO",
    "Base",
    "DatabaseError",
    "SavedAuditDTO",
    "SerializationError",
    "dispose_engines",
    "get_audit_by_id",
    "get_db",
    "get_engine",
    "get_session_factory",
    "init_db",
    "list_recent_audits",
    "save_audit",
    "session_scope",
]


def __getattr__(name: str) -> Any:
    if name in {
        "Base",
        "DatabaseError",
        "SerializationError",
        "dispose_engines",
        "get_db",
        "get_engine",
        "get_session_factory",
        "init_db",
        "session_scope",
    }:
        from app.db import database

        return getattr(database, name)
    if name in {"AUDIT_SCHEMA_VERSION", "AuditRecord"}:
        from app.db import models

        return getattr(models, name)
    if name in {
        "AuditSummaryDTO",
        "SavedAuditDTO",
        "get_audit_by_id",
        "list_recent_audits",
        "save_audit",
    }:
        from app.db import repository

        return getattr(repository, name)
    raise AttributeError(f"module 'app.db' has no attribute {name!r}")
