"""Pydantic models for API request validation and structured audit responses."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


SeverityLevel = Literal["High", "Medium", "Low"]


class AuditRequest(BaseModel):
    """Incoming audit request payload."""

    url: str = Field(..., min_length=1, max_length=2048, description="Website URL to audit")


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
    """Complete SEO audit result returned by /api/audit."""

    requested_url: str
    final_url: str
    status_code: int
    score: int
    max_score: int = 100
    metrics: SEOMetrics
    issues: list[SEOIssue]
    recommendations: list[str]
