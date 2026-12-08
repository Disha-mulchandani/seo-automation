"""Heading structure (H1, H2, H3) and heading count analysis."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.seo.models import CheckResult
from app.seo.utils import has_hidden_ancestor, is_element_hidden_or_non_content, normalize_whitespace


def _extract_heading_texts(soup: BeautifulSoup, tag_name: str) -> list[str]:
    texts: list[str] = []
    for tag in soup.find_all(tag_name):
        if is_element_hidden_or_non_content(tag) or has_hidden_ancestor(tag):
            continue
        texts.append(normalize_whitespace(tag.get_text(" ", strip=True)))
    return texts


def analyze_headings(soup: BeautifulSoup) -> CheckResult:
    """Extract H1-H3 headings and compute counts across H1-H6 elements."""
    h1_texts = _extract_heading_texts(soup, "h1")
    h2_texts = _extract_heading_texts(soup, "h2")
    h3_texts = _extract_heading_texts(soup, "h3")

    h1_count = len(h1_texts)
    h2_count = len(h2_texts)
    h3_count = len(h3_texts)
    h4_count = len(_extract_heading_texts(soup, "h4"))
    h5_count = len(_extract_heading_texts(soup, "h5"))
    h6_count = len(_extract_heading_texts(soup, "h6"))
    total_headings = h1_count + h2_count + h3_count + h4_count + h5_count + h6_count

    empty_h1_count = sum(1 for text in h1_texts if not text)
    metrics = {
        "h1_count": h1_count,
        "h2_count": h2_count,
        "h3_count": h3_count,
        "total_headings": total_headings,
        "empty_h1_count": empty_h1_count,
    }
    value = {"h1": h1_texts, "h2": h2_texts, "h3": h3_texts}

    if h1_count == 0:
        return CheckResult(
            check_id="headings",
            title="Headings & Structure",
            exists=total_headings > 0,
            value=value,
            metrics=metrics,
            status="fail",
            severity="high",
            explanation=(
                f"No visible <h1> element found (total headings: {total_headings}, "
                f"H2: {h2_count}, H3: {h3_count})."
            ),
            recommendation="Add a clear primary <h1> heading describing the main topic.",
        )

    if empty_h1_count == h1_count:
        return CheckResult(
            check_id="headings",
            title="Headings & Structure",
            exists=True,
            value=value,
            metrics=metrics,
            status="fail",
            severity="high",
            explanation=f"Found {h1_count} <h1> tag(s), but all have empty text.",
            recommendation="Ensure the <h1> element contains descriptive visible text.",
        )

    if h1_count > 1:
        return CheckResult(
            check_id="headings",
            title="Headings & Structure",
            exists=True,
            value=value,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Found {h1_count} <h1> headings (H2: {h2_count}, H3: {h3_count}, "
                f"total: {total_headings})."
            ),
            recommendation="Prefer a single primary <h1> heading and use <h2>/<h3> for subsections.",
        )

    if h3_count > 0 and h2_count == 0:
        return CheckResult(
            check_id="headings",
            title="Headings & Structure",
            exists=True,
            value=value,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Single <h1> found, but {h3_count} <h3> heading(s) appear without any <h2> "
                f"(total headings: {total_headings})."
            ),
            recommendation="Use <h2> headings before <h3> to maintain logical hierarchy.",
        )

    return CheckResult(
        check_id="headings",
        title="Headings & Structure",
        exists=True,
        value=value,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=(
            f"Found 1 <h1>, {h2_count} <h2>, and {h3_count} <h3> heading(s) "
            f"({total_headings} total headings)."
        ),
        recommendation=None,
    )
