"""Pydantic models for API request validation and structured audit responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

SeverityLevel = Literal["High", "Medium", "Low"]


class AuditRequest(BaseModel):
    """Incoming audit request payload."""

    url: str = Field(..., min_length=1, max_length=2048, description="Public HTTP/HTTPS URL to audit")

    @field_validator("url")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("URL must not be empty or whitespace.")
        return cleaned


class CategoryScoreSchema(BaseModel):
    """Normalized score summary for a single SEO rubric category."""

    weight: float
    earned_points: Optional[float] = None
    max_points: float
    raw_earned_points: float
    raw_applicable_max_points: float
    is_scorable: bool


class SEOMetrics(BaseModel):
    """On-page SEO signals extracted from the fetched HTML."""

    is_https: bool
    title: Optional[str] = None
    title_length: int
    meta_description: Optional[str] = None
    meta_description_length: int
    h1_count: int
    h2_count: int
    h3_count: int
    total_images: int
    images_missing_alt: int
    internal_links: int
    external_links: int
    canonical_url: Optional[str] = None
    has_viewport: bool
    viewport_content: Optional[str] = None
    word_count: int


class SEOIssue(BaseModel):
    """A single detected SEO issue with severity and transparent score deduction."""

    code: str
    title: str
    severity: SeverityLevel
    points_deducted: int
    description: str
    recommendation: str


class AuditResponse(BaseModel):
    """Complete SEO audit result returned by POST /api/audit."""

    audit_id: Optional[str] = None
    status: Literal["complete"] = "complete"
    created_at: Optional[datetime] = None
    requested_url: str
    final_url: str
    status_code: int
    score: int
    max_score: int = 100
    is_scorable: bool = True
    category_scores: dict[str, CategoryScoreSchema] = Field(default_factory=dict)
    metrics: SEOMetrics
    issues: list[SEOIssue]
    recommendations: list[str]


class AuditSummaryResponse(BaseModel):
    """Lightweight audit record returned by GET /api/audits."""

    id: str
    schema_version: str
    requested_url: str
    final_url: str
    http_status_code: int
    overall_score: Optional[float] = None
    is_scorable: bool
    recommendation_count: int
    created_at: datetime


class StoredAuditResponse(BaseModel):
    """Full persisted audit record returned by GET /api/audit/{audit_id}."""

    id: str
    status: Literal["complete"] = "complete"
    schema_version: str
    requested_url: str
    final_url: str
    http_status_code: int
    overall_score: Optional[float] = None
    is_scorable: bool
    category_scores: dict[str, Any]
    checks: dict[str, Any]
    recommendations: list[dict[str, Any]]
    summary_metrics: dict[str, Any]
    created_at: datetime


class CategoryDiffSchema(BaseModel):
    """Category score delta between two audits."""

    category: str
    baseline_points: Optional[float] = None
    target_points: Optional[float] = None
    delta: Optional[float] = None


class CheckDiffSchema(BaseModel):
    """Per-check comparison between baseline and target audits."""

    check_id: str
    baseline_severity: str
    target_severity: str
    baseline_points: Optional[float] = None
    target_points: Optional[float] = None
    points_delta: Optional[float] = None


class AuditComparisonResponse(BaseModel):
    """Response returned by GET /api/audits/compare."""

    baseline_id: str
    target_id: str
    baseline_url: str
    target_url: str
    baseline_score: Optional[float] = None
    target_score: Optional[float] = None
    overall_score_delta: Optional[float] = None
    category_deltas: dict[str, CategoryDiffSchema]
    improved_checks: list[CheckDiffSchema]
    regressed_checks: list[CheckDiffSchema]
    unchanged_checks: list[CheckDiffSchema]
    resolved_check_ids: list[str]
    new_issue_check_ids: list[str]


class LinkCheckRequest(BaseModel):
    """Request payload for bounded internal link status checking."""

    url: str = Field(..., min_length=1, max_length=2048)
    max_links: int = Field(default=10, ge=1, le=25)


class CrawlRequest(BaseModel):
    """Request payload for bounded multi-page website crawling."""

    url: str = Field(..., min_length=1, max_length=2048)
    max_pages: int = Field(default=5, ge=1, le=10)
    max_depth: int = Field(default=1, ge=0, le=2)


class HealthResponse(BaseModel):
    """Health check response returned by GET /api/health."""

    status: Literal["ok", "degraded"]
    database: Literal["connected", "unavailable"]
    version: str


class ErrorResponse(BaseModel):
    """Structured API error payload without internal stack traces."""

    detail: str
    error_code: str
