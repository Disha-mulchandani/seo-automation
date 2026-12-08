"""Unit tests for pure-Python PDF report generation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.services.pdf_exporter import generate_audit_pdf


@dataclass
class _StubAuditForPdf:
    id: str
    final_url: str
    http_status_code: int
    overall_score: float | None
    is_scorable: bool
    category_scores: dict[str, Any]
    checks: dict[str, Any]
    recommendations: list[dict[str, Any]]
    created_at: datetime


def test_generate_audit_pdf_produces_valid_multipage_pdf_structure():
    recs = [
        {
            "check_id": f"check_{i}",
            "severity": "WARNING",
            "title": f"Issue Title {i}",
            "action": "A long actionable recommendation sentence explaining what needs fixing in HTML markup.",
            "points_recoverable": 4.0,
        }
        for i in range(30)
    ]
    audit = _StubAuditForPdf(
        id="pdf-audit-123",
        final_url="https://example.com/landing-(v1)",
        http_status_code=200,
        overall_score=82.0,
        is_scorable=True,
        category_scores={
            "Technical SEO": {"is_scorable": True, "earned_points": 21.0, "max_points": 25.0},
            "On-page SEO": {"is_scorable": True, "earned_points": 25.0, "max_points": 35.0},
        },
        checks={
            "title": {
                "title": "Page Title",
                "severity": "CRITICAL",
                "is_applicable": True,
                "earned_points": 0.0,
                "max_points": 10.0,
                "reason": "Missing <title> tag.",
            }
        },
        recommendations=recs,
        created_at=datetime(2026, 12, 8, 11, 0, tzinfo=timezone.utc),
    )

    pdf_bytes = generate_audit_pdf(audit)
    assert pdf_bytes.startswith(b"%PDF-1.4\n")
    assert pdf_bytes.rstrip().endswith(b"%%EOF")
    assert b"xref" in pdf_bytes
    assert b"/Count 2" in pdf_bytes or b"/Count 3" in pdf_bytes  # Multi-page pagination works
    assert b"pdf-audit-123" in pdf_bytes
    assert b"landing-\\(v1\\)" in pdf_bytes  # Escaped parentheses properly
