"""Service orchestrator connecting fetcher, SEO engine, scoring, and persistence."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Awaitable, Callable

from sqlalchemy.orm import Session

from app.config import (
    AUDIT_EXECUTION_TIMEOUT_SECONDS,
    AUDIT_QUEUE_TIMEOUT_SECONDS,
    MAX_CONCURRENT_AUDITS,
)
from app.db.repository import SavedAuditDTO, save_audit
from app.schemas import AuditResponse
from app.seo import (
    SEOAuditReport,
    ScoringResult,
    Recommendation,
    generate_recommendations,
    run_seo_audit,
    score_audit_report,
)
from app.seo.runner import build_audit_response
from app.services.fetcher import FetchResult, fetch_webpage


class AuditConcurrencyLimitError(Exception):
    """Raised when too many audits are executing concurrently."""


class AuditExecutionTimeoutError(Exception):
    """Raised when an audit exceeds the maximum allowed execution time."""


class IncompleteAuditError(Exception):
    """Raised when an audit fails to produce a scorable result."""


@dataclass(frozen=True)
class ExecutedAudit:
    """Complete execution bundle produced by AuditService."""

    fetch_result: FetchResult
    report: SEOAuditReport
    scoring: ScoringResult
    recommendations: list[Recommendation]
    saved_record: SavedAuditDTO
    response: AuditResponse


class AuditService:
    """Coordinates bounded concurrent SEO audit execution without duplicating SEO logic."""

    def __init__(
        self,
        *,
        fetcher: Callable[[str], Awaitable[FetchResult]] = fetch_webpage,
        max_concurrent: int = MAX_CONCURRENT_AUDITS,
        queue_timeout: float = AUDIT_QUEUE_TIMEOUT_SECONDS,
        execution_timeout: float = AUDIT_EXECUTION_TIMEOUT_SECONDS,
    ) -> None:
        self._fetcher = fetcher
        self._semaphore = asyncio.Semaphore(max(1, max_concurrent))
        self._queue_timeout = queue_timeout
        self._execution_timeout = execution_timeout

    async def execute_and_save(self, url: str, db: Session) -> ExecutedAudit:
        """Fetch, analyze, score, generate recommendations, and persist an audit."""
        try:
            await asyncio.wait_for(self._semaphore.acquire(), timeout=self._queue_timeout)
        except TimeoutError as exc:
            raise AuditConcurrencyLimitError(
                "Too many audits are currently running. Please retry shortly."
            ) from exc

        try:
            async def _run_pipeline() -> ExecutedAudit:
                fetch_result = await self._fetcher(url)
                report = run_seo_audit(
                    html=fetch_result.html,
                    final_url=fetch_result.final_url,
                )
                scoring = score_audit_report(report)
                if not scoring.is_scorable:
                    raise IncompleteAuditError(
                        "Audit could not produce any scorable SEO checks."
                    )

                recommendations = generate_recommendations(scoring, report)
                saved = save_audit(
                    db,
                    requested_url=fetch_result.requested_url,
                    final_url=fetch_result.final_url,
                    http_status_code=fetch_result.status_code,
                    report=report,
                    scoring=scoring,
                    recommendations=recommendations,
                )
                response = build_audit_response(
                    requested_url=fetch_result.requested_url,
                    final_url=fetch_result.final_url,
                    status_code=fetch_result.status_code,
                    report=report,
                    scoring=scoring,
                    recommendations=recommendations,
                    audit_id=saved.id,
                    created_at=saved.created_at,
                )
                return ExecutedAudit(
                    fetch_result=fetch_result,
                    report=report,
                    scoring=scoring,
                    recommendations=recommendations,
                    saved_record=saved,
                    response=response,
                )

            try:
                return await asyncio.wait_for(_run_pipeline(), timeout=self._execution_timeout)
            except TimeoutError as exc:
                raise AuditExecutionTimeoutError(
                    "Audit exceeded the maximum execution time limit."
                ) from exc
        finally:
            self._semaphore.release()


_DEFAULT_AUDIT_SERVICE = AuditService()


def get_audit_service() -> AuditService:
    """FastAPI dependency provider for the shared AuditService instance."""
    return _DEFAULT_AUDIT_SERVICE
