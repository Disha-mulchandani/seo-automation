"""FastAPI HTTP route handlers delegating to AuditService and repository."""

from __future__ import annotations

from dataclasses import asdict
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import APP_VERSION
from app.core.security import DNSResolutionError, SSRFProtectionError, URLValidationError
from app.db.database import DatabaseError, get_db
from app.db.repository import get_audit_by_id, list_recent_audits
from app.schemas import (
    AuditComparisonResponse,
    AuditRequest,
    AuditResponse,
    AuditSummaryResponse,
    CrawlRequest,
    HealthResponse,
    LinkCheckRequest,
    StoredAuditResponse,
)
from app.seo import run_seo_audit
from app.services.audit_service import (
    AuditConcurrencyLimitError,
    AuditExecutionTimeoutError,
    AuditService,
    IncompleteAuditError,
    get_audit_service,
)
from app.services.comparison import compare_audits
from app.services.crawler import crawl_website
from app.services.fetcher import (
    FetchError,
    FetchSSLError,
    FetchTimeoutError,
    ResponseTooLargeError,
    UnsupportedContentTypeError,
    fetch_webpage,
)
from app.services.link_checker import check_internal_links
from app.services.pdf_exporter import generate_audit_pdf
from app.services.robots_service import fetch_and_parse_robots
from app.services.sitemap_service import fetch_and_analyze_sitemap

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["audit"])


def _raise_mapped_http_error(exc: Exception) -> None:
    """Translate domain/service exceptions into safe HTTP responses without leaking internals."""
    if isinstance(exc, (URLValidationError, SSRFProtectionError)):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(exc, UnsupportedContentTypeError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    if isinstance(exc, ResponseTooLargeError):
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)
        ) from exc
    if isinstance(exc, AuditConcurrencyLimitError):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": "2"},
        ) from exc
    if isinstance(exc, (FetchTimeoutError, AuditExecutionTimeoutError)):
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    if isinstance(exc, (DNSResolutionError, FetchSSLError, FetchError, IncompleteAuditError)):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    if isinstance(exc, DatabaseError):
        logger.exception("Database error during audit endpoint execution")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="A database error occurred while processing the audit.",
        ) from exc
    raise exc


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse | JSONResponse:
    """Report API and database readiness without leaking internal error details."""
    try:
        db.execute(text("SELECT 1"))
        return HealthResponse(status="ok", database="connected", version=APP_VERSION)
    except SQLAlchemyError:
        logger.exception("Database health check failed")
        payload = HealthResponse(
            status="degraded",
            database="unavailable",
            version=APP_VERSION,
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )


@router.post("/audit", response_model=AuditResponse, status_code=status.HTTP_200_OK)
async def audit_website(
    payload: AuditRequest,
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> AuditResponse:
    """Validate URL, fetch HTML safely, run SEO/scoring engines, persist, and return JSON."""
    try:
        executed = await audit_service.execute_and_save(payload.url, db)
        return executed.response
    except Exception as exc:
        _raise_mapped_http_error(exc)
        raise


@router.post("/audit/detailed", status_code=status.HTTP_200_OK)
async def audit_website_detailed(
    payload: AuditRequest,
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> dict[str, Any]:
    """Run full audit pipeline and return granular checks, scoring, and recommendations."""
    try:
        executed = await audit_service.execute_and_save(payload.url, db)
    except Exception as exc:
        _raise_mapped_http_error(exc)
        raise

    return {
        "audit_id": executed.saved_record.id,
        "status": "complete",
        "created_at": executed.saved_record.created_at.isoformat(),
        "requested_url": executed.fetch_result.requested_url,
        "final_url": executed.fetch_result.final_url,
        "status_code": executed.fetch_result.status_code,
        "redirect_chain": list(executed.fetch_result.redirect_chain),
        "content_type": executed.fetch_result.content_type,
        "content_length_bytes": executed.fetch_result.content_length_bytes,
        "scoring": asdict(executed.scoring),
        "recommendations": [asdict(rec) for rec in executed.recommendations],
        "report": asdict(executed.report),
    }


@router.get("/audit/{audit_id}", response_model=StoredAuditResponse)
def get_audit(audit_id: str, db: Session = Depends(get_db)) -> StoredAuditResponse:
    """Retrieve a single persisted SEO audit report by its unique ID."""
    try:
        saved = get_audit_by_id(db, audit_id)
    except DatabaseError as exc:
        _raise_mapped_http_error(exc)
        raise

    if saved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit '{audit_id}' was not found.",
        )
    return StoredAuditResponse(**asdict(saved))


@router.get("/audits", response_model=list[AuditSummaryResponse])
def get_recent_audits(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[AuditSummaryResponse]:
    """Return recent persisted SEO audit summaries ordered newest-first."""
    try:
        summaries = list_recent_audits(db, limit=limit, offset=offset)
    except DatabaseError as exc:
        _raise_mapped_http_error(exc)
        raise
    return [AuditSummaryResponse(**asdict(item)) for item in summaries]


@router.get("/audits/compare", response_model=AuditComparisonResponse)
def compare_saved_audits(
    baseline_id: str = Query(..., min_length=1),
    target_id: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
) -> AuditComparisonResponse:
    """Compare two stored SEO audits by ID and return score and check deltas."""
    try:
        baseline = get_audit_by_id(db, baseline_id)
        target = get_audit_by_id(db, target_id)
    except DatabaseError as exc:
        _raise_mapped_http_error(exc)
        raise

    if baseline is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Baseline audit '{baseline_id}' was not found.",
        )
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Target audit '{target_id}' was not found.",
        )

    diff = compare_audits(baseline, target)
    return AuditComparisonResponse(**asdict(diff))


@router.get("/audit/{audit_id}/pdf")
def export_audit_pdf(audit_id: str, db: Session = Depends(get_db)) -> Response:
    """Export a persisted SEO audit report as a downloadable PDF."""
    try:
        saved = get_audit_by_id(db, audit_id)
    except DatabaseError as exc:
        _raise_mapped_http_error(exc)
        raise

    if saved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit '{audit_id}' was not found.",
        )

    pdf_bytes = generate_audit_pdf(saved)
    safe_id = "".join(ch for ch in saved.id if ch.isalnum() or ch in "-_") or "report"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="seo-audit-{safe_id}.pdf"'},
    )


@router.post("/audit/robots-sitemap")
async def analyze_robots_and_sitemap(payload: AuditRequest) -> dict[str, Any]:
    """Fetch and analyze /robots.txt and discovered XML sitemaps safely."""
    try:
        robots = await fetch_and_parse_robots(payload.url)
        sitemap = await fetch_and_analyze_sitemap(payload.url, robots_report=robots)
    except Exception as exc:
        _raise_mapped_http_error(exc)
        raise
    return {"robots": asdict(robots), "sitemap": asdict(sitemap)}


@router.post("/audit/links")
async def audit_internal_link_statuses(payload: LinkCheckRequest) -> dict[str, Any]:
    """Fetch a page, extract internal links, and run bounded robots-aware status checks."""
    try:
        fetched = await fetch_webpage(payload.url)
        report = run_seo_audit(html=fetched.html, final_url=fetched.final_url)
        internal_urls = report.checks["links"].value.get("internal", [])
        robots = await fetch_and_parse_robots(fetched.final_url)
        summary = await check_internal_links(
            internal_urls,
            robots_report=robots,
            max_links=payload.max_links,
        )
    except Exception as exc:
        _raise_mapped_http_error(exc)
        raise
    return {"final_url": fetched.final_url, "link_checks": asdict(summary)}


@router.post("/crawl")
async def crawl_site(payload: CrawlRequest) -> dict[str, Any]:
    """Execute a bounded same-domain multi-page crawl respecting robots.txt."""
    try:
        summary = await crawl_website(
            payload.url,
            max_pages=payload.max_pages,
            max_depth=payload.max_depth,
        )
    except Exception as exc:
        _raise_mapped_http_error(exc)
        raise
    return asdict(summary)
