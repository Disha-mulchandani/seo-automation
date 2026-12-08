"""Meta description extraction and heuristic length analysis."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.seo.models import CheckResult, SEOThresholds
from app.seo.utils import extract_meta_tag_contents


def analyze_meta_description(
    soup: BeautifulSoup,
    thresholds: SEOThresholds = SEOThresholds(),
) -> CheckResult:
    """Extract <meta name='description'> and evaluate presence and heuristic length."""
    descriptions = extract_meta_tag_contents(soup, "description")
    tag_count = len(descriptions)

    if tag_count == 0:
        return CheckResult(
            check_id="meta_description",
            title="Meta Description",
            exists=False,
            value=None,
            metrics={"tag_count": 0, "length": 0},
            status="warning",
            severity="medium",
            explanation="No <meta name='description'> tag was found in the HTML.",
            recommendation="Add a <meta name='description'> summarizing the page for search snippets.",
        )

    first_value = descriptions[0]
    if first_value is None or first_value == "":
        return CheckResult(
            check_id="meta_description",
            title="Meta Description",
            exists=True,
            value="" if first_value == "" else None,
            metrics={"tag_count": tag_count, "length": 0},
            status="warning",
            severity="medium",
            explanation="A <meta name='description'> tag exists, but its content attribute is missing or empty.",
            recommendation="Provide a meaningful summary in the meta description content attribute.",
        )

    length = len(first_value)
    metrics = {"tag_count": tag_count, "length": length}

    if tag_count > 1:
        return CheckResult(
            check_id="meta_description",
            title="Meta Description",
            exists=True,
            value=first_value,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=f"Found {tag_count} meta description tags; first value is {length} characters.",
            recommendation="Keep only one <meta name='description'> tag per page.",
        )

    if length < thresholds.meta_description_min_length:
        return CheckResult(
            check_id="meta_description",
            title="Meta Description",
            exists=True,
            value=first_value,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Meta description is {length} characters, below the configurable "
                f"{thresholds.meta_description_min_length}-character heuristic."
            ),
            recommendation="Consider writing a fuller summary if it improves snippet clarity.",
        )

    if length > thresholds.meta_description_max_length:
        return CheckResult(
            check_id="meta_description",
            title="Meta Description",
            exists=True,
            value=first_value,
            metrics=metrics,
            status="warning",
            severity="low",
            explanation=(
                f"Meta description is {length} characters, exceeding the configurable "
                f"{thresholds.meta_description_max_length}-character heuristic."
            ),
            recommendation="Consider trimming to avoid mid-sentence snippet truncation.",
        )

    return CheckResult(
        check_id="meta_description",
        title="Meta Description",
        exists=True,
        value=first_value,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=f"Single meta description found ({length} characters).",
        recommendation=None,
    )
