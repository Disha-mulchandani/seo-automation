"""Visible paragraph (<p>) extraction and count analysis."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.seo.models import CheckResult, SEOThresholds
from app.seo.utils import has_hidden_ancestor, is_element_hidden_or_non_content, normalize_whitespace


def analyze_paragraphs(
    soup: BeautifulSoup,
    thresholds: SEOThresholds = SEOThresholds(),
) -> CheckResult:
    """Count visible <p> elements and distinguish non-empty paragraphs from empty ones."""
    root = soup.body if soup.body is not None else soup
    total_paragraphs = 0
    non_empty_paragraphs = 0
    sample_paragraphs: list[str] = []

    for tag in root.find_all("p"):
        if is_element_hidden_or_non_content(tag) or has_hidden_ancestor(tag):
            continue
        total_paragraphs += 1
        text = normalize_whitespace(tag.get_text(" ", strip=True))
        if text:
            non_empty_paragraphs += 1
            if len(sample_paragraphs) < 3:
                sample_paragraphs.append(text[:120])

    metrics = {
        "total_paragraphs": total_paragraphs,
        "non_empty_paragraphs": non_empty_paragraphs,
        "empty_paragraphs": total_paragraphs - non_empty_paragraphs,
    }

    if non_empty_paragraphs == 0:
        return CheckResult(
            check_id="paragraphs",
            title="Paragraph Structure",
            exists=total_paragraphs > 0,
            value=sample_paragraphs,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Found {total_paragraphs} <p> element(s), with 0 containing visible text."
            ),
            recommendation="Structure body copy using semantic <p> paragraph elements.",
        )

    if non_empty_paragraphs < thresholds.min_paragraph_count:
        return CheckResult(
            check_id="paragraphs",
            title="Paragraph Structure",
            exists=True,
            value=sample_paragraphs,
            metrics=metrics,
            status="info",
            severity="none",
            explanation=(
                f"Found {non_empty_paragraphs} non-empty visible <p> element(s) "
                f"(below configurable {thresholds.min_paragraph_count}-paragraph heuristic)."
            ),
            recommendation="Break longer blocks of text into multiple readable paragraphs if applicable.",
        )

    return CheckResult(
        check_id="paragraphs",
        title="Paragraph Structure",
        exists=True,
        value=sample_paragraphs,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=f"Found {non_empty_paragraphs} non-empty visible <p> element(s).",
        recommendation=None,
    )
