"""Title tag extraction and heuristic length analysis."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.seo.models import CheckResult, SEOThresholds
from app.seo.utils import normalize_whitespace


def analyze_title(
    soup: BeautifulSoup,
    thresholds: SEOThresholds = SEOThresholds(),
) -> CheckResult:
    """Extract <title> elements and evaluate presence and heuristic character length."""
    title_tags = soup.find_all("title")
    title_count = len(title_tags)

    if title_count == 0:
        return CheckResult(
            check_id="title",
            title="Page Title",
            exists=False,
            value=None,
            metrics={"title_count": 0, "length": 0},
            status="fail",
            severity="high",
            explanation="No <title> element was found in the HTML document.",
            recommendation="Add a unique, descriptive <title> tag inside <head>.",
        )

    extracted = normalize_whitespace(title_tags[0].get_text(" ", strip=True))
    length = len(extracted)
    metrics = {"title_count": title_count, "length": length}

    if not extracted:
        return CheckResult(
            check_id="title",
            title="Page Title",
            exists=True,
            value="",
            metrics=metrics,
            status="fail",
            severity="high",
            explanation="A <title> tag exists, but its text content is empty.",
            recommendation="Populate the <title> tag with concise, descriptive page text.",
        )

    if title_count > 1:
        return CheckResult(
            check_id="title",
            title="Page Title",
            exists=True,
            value=extracted,
            metrics=metrics,
            status="warning",
            severity="medium",
            explanation=(
                f"Found {title_count} <title> elements; search engines may pick unpredictably. "
                f"First title is {length} characters."
            ),
            recommendation="Keep a single authoritative <title> element per page.",
        )

    if length < thresholds.title_min_length:
        return CheckResult(
            check_id="title",
            title="Page Title",
            exists=True,
            value=extracted,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Title is {length} characters, which is below the configurable "
                f"{thresholds.title_min_length}-character heuristic."
            ),
            recommendation="Consider expanding the title to include more relevant context if helpful.",
        )

    if length > thresholds.title_max_length:
        return CheckResult(
            check_id="title",
            title="Page Title",
            exists=True,
            value=extracted,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Title is {length} characters, exceeding the configurable "
                f"{thresholds.title_max_length}-character heuristic and may truncate in SERPs."
            ),
            recommendation="Consider placing primary keywords earlier or tightening phrasing.",
        )

    return CheckResult(
        check_id="title",
        title="Page Title",
        exists=True,
        value=extracted,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=(
            f"Single <title> found ({length} characters, within the "
            f"{thresholds.title_min_length}-{thresholds.title_max_length} heuristic range)."
        ),
        recommendation=None,
    )
