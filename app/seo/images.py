"""Image and alt-attribute extraction and accessibility/SEO analysis."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.seo.models import CheckResult
from app.seo.utils import normalize_whitespace


def analyze_images(soup: BeautifulSoup) -> CheckResult:
    """Inspect <img> tags and distinguish missing alt attributes from empty alt=''."""
    img_tags = soup.find_all("img")
    total_images = len(img_tags)

    if total_images == 0:
        return CheckResult(
            check_id="images",
            title="Images & Alt Text",
            exists=False,
            value=[],
            metrics={
                "total_images": 0,
                "images_with_alt": 0,
                "images_empty_alt": 0,
                "images_missing_alt": 0,
            },
            status="info",
            severity="none",
            explanation="No <img> elements were found on the page.",
            recommendation=None,
        )

    with_alt = 0
    empty_alt = 0
    missing_alt = 0
    missing_alt_srcs: list[str] = []
    empty_alt_srcs: list[str] = []

    for img in img_tags:
        raw_src = img.get("src")
        src_label = raw_src.strip() if isinstance(raw_src, str) and raw_src.strip() else "<no-src>"

        if "alt" not in img.attrs:
            missing_alt += 1
            if len(missing_alt_srcs) < 10:
                missing_alt_srcs.append(src_label)
            continue

        alt_attr = img.get("alt")
        alt_text = normalize_whitespace(alt_attr) if isinstance(alt_attr, str) else ""
        if alt_text == "":
            empty_alt += 1
            if len(empty_alt_srcs) < 10:
                empty_alt_srcs.append(src_label)
        else:
            with_alt += 1

    metrics = {
        "total_images": total_images,
        "images_with_alt": with_alt,
        "images_empty_alt": empty_alt,
        "images_missing_alt": missing_alt,
    }
    value = {
        "missing_alt_srcs": missing_alt_srcs,
        "empty_alt_srcs": empty_alt_srcs,
    }

    if missing_alt > 0:
        return CheckResult(
            check_id="images",
            title="Images & Alt Text",
            exists=True,
            value=value,
            metrics=metrics,
            status="warning",
            severity="medium",
            explanation=(
                f"Inspected {total_images} image(s): {with_alt} have descriptive alt text, "
                f"{empty_alt} have an explicit empty alt='' attribute, and {missing_alt} "
                f"are missing the alt attribute entirely."
            ),
            recommendation=(
                "Add descriptive alt attributes to informative images missing alt; "
                "use alt='' only for purely decorative images."
            ),
        )

    if empty_alt > 0:
        return CheckResult(
            check_id="images",
            title="Images & Alt Text",
            exists=True,
            value=value,
            metrics=metrics,
            status="pass",
            severity="none",
            explanation=(
                f"All {total_images} image(s) include an alt attribute ({with_alt} descriptive, "
                f"{empty_alt} explicitly empty alt='' for decorative use)."
            ),
            recommendation="Verify that images with empty alt='' are genuinely decorative.",
        )

    return CheckResult(
        check_id="images",
        title="Images & Alt Text",
        exists=True,
        value=value,
        metrics=metrics,
        status="pass",
        severity="none",
        explanation=f"All {total_images} image(s) have non-empty alt text.",
        recommendation=None,
    )
