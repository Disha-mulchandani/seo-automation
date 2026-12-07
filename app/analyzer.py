"""Pure SEO analysis, scoring, issue detection, and recommendation logic."""

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Comment

from app.schemas import AuditResponse, SEOIssue, SEOMetrics

NON_VISIBLE_TAGS = {"script", "style", "noscript", "svg", "template", "head"}
IGNORED_LINK_PREFIXES = ("#", "mailto:", "tel:", "javascript:", "data:")
SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.split())


def _normalize_host(hostname: str | None) -> str:
    if not hostname:
        return ""
    host = hostname.lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def _extract_meta_content(soup: BeautifulSoup, meta_name: str) -> str | None:
    """Find the first <meta name='...'> tag (case-insensitive) and return cleaned content."""
    target = meta_name.lower()
    for tag in soup.find_all("meta"):
        name_attr = tag.get("name")
        if isinstance(name_attr, str) and name_attr.strip().lower() == target:
            content = tag.get("content")
            if isinstance(content, str):
                cleaned = _normalize_whitespace(content)
                return cleaned if cleaned else None
    return None


def _extract_canonical_url(soup: BeautifulSoup, final_url: str) -> str | None:
    """Extract and resolve <link rel='canonical' href='...'> if present."""
    for tag in soup.find_all("link"):
        rel = tag.get("rel")
        if isinstance(rel, list):
            rel_values = [item.lower() for item in rel if isinstance(item, str)]
        elif isinstance(rel, str):
            rel_values = [rel.lower()]
        else:
            rel_values = []

        if "canonical" in rel_values:
            href = tag.get("href")
            if isinstance(href, str) and href.strip():
                return urljoin(final_url, href.strip())
    return None


def _count_links(soup: BeautifulSoup, final_url: str) -> tuple[int, int]:
    """Count internal and external HTTP(S) links on the page."""
    base_host = _normalize_host(urlsplit(final_url).hostname)
    internal_links = 0
    external_links = 0

    for anchor in soup.find_all("a"):
        href = anchor.get("href")
        if not isinstance(href, str):
            continue

        cleaned_href = href.strip()
        if not cleaned_href or cleaned_href.lower().startswith(IGNORED_LINK_PREFIXES):
            continue

        resolved_url = urljoin(final_url, cleaned_href)
        parsed = urlsplit(resolved_url)
        if parsed.scheme.lower() not in {"http", "https"}:
            continue

        link_host = _normalize_host(parsed.hostname)
        if link_host and link_host == base_host:
            internal_links += 1
        elif link_host:
            external_links += 1

    return internal_links, external_links


def _count_visible_words(soup: BeautifulSoup) -> int:
    """Count visible words on the page, excluding scripts, styles, and HTML comments."""
    root = soup.body if soup.body else soup
    visible_chunks: list[str] = []

    for node in root.find_all(string=True):
        if isinstance(node, Comment):
            continue
        parent = node.parent
        if parent and any(
            ancestor.name and ancestor.name.lower() in NON_VISIBLE_TAGS
            for ancestor in [parent, *parent.parents]
        ):
            continue
        text = node.strip()
        if text:
            visible_chunks.append(text)

    visible_text = " ".join(visible_chunks)
    return len(re.findall(r"\b\w+\b", visible_text))


def _extract_metrics(soup: BeautifulSoup, final_url: str) -> SEOMetrics:
    """Extract all 10 required SEO metrics from parsed HTML."""
    is_https = urlsplit(final_url).scheme.lower() == "https"

    title_tag = soup.find("title")
    title = _normalize_whitespace(title_tag.get_text()) if title_tag else None
    if title == "":
        title = None
    title_length = len(title) if title else 0

    meta_description = _extract_meta_content(soup, "description")
    meta_description_length = len(meta_description) if meta_description else 0

    h1_count = len(soup.find_all("h1"))
    h2_count = len(soup.find_all("h2"))
    h3_count = len(soup.find_all("h3"))

    images = soup.find_all("img")
    total_images = len(images)
    images_missing_alt = sum(
        1
        for img in images
        if not isinstance(img.get("alt"), str) or not img.get("alt", "").strip()
    )

    internal_links, external_links = _count_links(soup, final_url)
    canonical_url = _extract_canonical_url(soup, final_url)

    viewport_content = _extract_meta_content(soup, "viewport")
    has_viewport = viewport_content is not None

    word_count = _count_visible_words(soup)

    return SEOMetrics(
        is_https=is_https,
        title=title,
        title_length=title_length,
        meta_description=meta_description,
        meta_description_length=meta_description_length,
        h1_count=h1_count,
        h2_count=h2_count,
        h3_count=h3_count,
        total_images=total_images,
        images_missing_alt=images_missing_alt,
        internal_links=internal_links,
        external_links=external_links,
        canonical_url=canonical_url,
        has_viewport=has_viewport,
        viewport_content=viewport_content,
        word_count=word_count,
    )


def _detect_issues(metrics: SEOMetrics) -> list[SEOIssue]:
    """Identify concrete SEO issues and build issue-specific recommendations."""
    issues: list[SEOIssue] = []

    if not metrics.is_https:
        issues.append(
            SEOIssue(
                code="NO_HTTPS",
                title="Site is not served over HTTPS",
                severity="High",
                points_deducted=15,
                description="The fetched page URL uses HTTP instead of HTTPS.",
                recommendation="Install an SSL/TLS certificate and redirect all HTTP traffic to HTTPS.",
            )
        )

    if not metrics.title:
        issues.append(
            SEOIssue(
                code="MISSING_TITLE",
                title="Missing page title",
                severity="High",
                points_deducted=15,
                description="No non-empty <title> tag was found in the page HTML.",
                recommendation="Add a unique, descriptive <title> tag (30–60 characters) inside <head>.",
            )
        )
    elif metrics.title_length < 30:
        issues.append(
            SEOIssue(
                code="TITLE_TOO_SHORT",
                title="Page title is too short",
                severity="Low",
                points_deducted=5,
                description=f"The <title> tag is {metrics.title_length} characters (recommended: 30–60).",
                recommendation="Expand the page title to 30–60 characters so it clearly describes the page topic.",
            )
        )
    elif metrics.title_length > 60:
        issues.append(
            SEOIssue(
                code="TITLE_TOO_LONG",
                title="Page title is too long",
                severity="Low",
                points_deducted=5,
                description=f"The <title> tag is {metrics.title_length} characters and may be truncated in search results (recommended: 30–60).",
                recommendation="Shorten the page title to 60 characters or fewer while keeping primary keywords near the front.",
            )
        )

    if not metrics.meta_description:
        issues.append(
            SEOIssue(
                code="MISSING_META_DESCRIPTION",
                title="Missing meta description",
                severity="Medium",
                points_deducted=10,
                description="No <meta name='description'> tag with content was found.",
                recommendation="Add a compelling meta description (70–160 characters) summarizing what users will find on the page.",
            )
        )
    elif metrics.meta_description_length < 70:
        issues.append(
            SEOIssue(
                code="META_DESCRIPTION_TOO_SHORT",
                title="Meta description is too short",
                severity="Low",
                points_deducted=5,
                description=f"The meta description is {metrics.meta_description_length} characters (recommended: 70–160).",
                recommendation="Expand the meta description to 70–160 characters to better summarize the page for search snippets.",
            )
        )
    elif metrics.meta_description_length > 160:
        issues.append(
            SEOIssue(
                code="META_DESCRIPTION_TOO_LONG",
                title="Meta description is too long",
                severity="Low",
                points_deducted=5,
                description=f"The meta description is {metrics.meta_description_length} characters and may be cut off in search results (recommended: 70–160).",
                recommendation="Trim the meta description to 160 characters or fewer so the full summary remains visible.",
            )
        )

    if metrics.h1_count == 0:
        issues.append(
            SEOIssue(
                code="MISSING_H1",
                title="Missing H1 heading",
                severity="High",
                points_deducted=15,
                description="No <h1> tag was found on the page.",
                recommendation="Add one clear <h1> heading that states the primary topic of the page.",
            )
        )
    elif metrics.h1_count > 1:
        issues.append(
            SEOIssue(
                code="MULTIPLE_H1",
                title="Multiple H1 headings found",
                severity="Medium",
                points_deducted=8,
                description=f"Found {metrics.h1_count} <h1> tags on the page; a single primary H1 is preferred.",
                recommendation="Keep one main <h1> heading for the page title and change extra <h1> tags to <h2> or <h3>.",
            )
        )

    if metrics.h2_count + metrics.h3_count == 0:
        issues.append(
            SEOIssue(
                code="MISSING_SUBHEADINGS",
                title="No H2 or H3 subheadings found",
                severity="Low",
                points_deducted=5,
                description="The page has 0 <h2> and 0 <h3> headings.",
                recommendation="Break sections up using descriptive <h2> and <h3> subheadings to improve readability and structure.",
            )
        )

    if metrics.images_missing_alt > 0:
        issues.append(
            SEOIssue(
                code="IMAGES_MISSING_ALT",
                title="Images missing alt text",
                severity="Medium",
                points_deducted=10,
                description=f"{metrics.images_missing_alt} out of {metrics.total_images} image(s) lack non-empty alt attributes.",
                recommendation=f"Add descriptive alt text to the {metrics.images_missing_alt} image(s) missing alt attributes for accessibility and image SEO.",
            )
        )

    if not metrics.canonical_url:
        issues.append(
            SEOIssue(
                code="MISSING_CANONICAL",
                title="Missing canonical URL",
                severity="Medium",
                points_deducted=8,
                description="No <link rel='canonical'> tag was found in the page HTML.",
                recommendation="Add a <link rel='canonical' href='...'> tag in <head> pointing to the preferred URL of this page.",
            )
        )

    if not metrics.has_viewport:
        issues.append(
            SEOIssue(
                code="MISSING_VIEWPORT",
                title="Missing mobile viewport meta tag",
                severity="High",
                points_deducted=15,
                description="No <meta name='viewport'> tag was found.",
                recommendation="Add <meta name='viewport' content='width=device-width, initial-scale=1.0'> inside <head> for mobile compatibility.",
            )
        )

    if metrics.word_count < 300:
        issues.append(
            SEOIssue(
                code="LOW_WORD_COUNT",
                title="Low visible word count",
                severity="Medium",
                points_deducted=10,
                description=f"Only {metrics.word_count} visible words were detected (recommended minimum: 300 words).",
                recommendation="Add more substantive, relevant text content (aim for at least 300 visible words where appropriate).",
            )
        )

    if metrics.internal_links == 0:
        issues.append(
            SEOIssue(
                code="NO_INTERNAL_LINKS",
                title="No internal links found",
                severity="Low",
                points_deducted=5,
                description="No internal <a href> links pointing to the same domain were detected.",
                recommendation="Add internal links to related pages on your website to aid navigation and search engine crawling.",
            )
        )

    issues.sort(key=lambda issue: (SEVERITY_ORDER[issue.severity], -issue.points_deducted))
    return issues


def analyze_html(html: str, requested_url: str, final_url: str, status_code: int) -> AuditResponse:
    """Analyze fetched HTML and return metrics, issues, score, and recommendations."""
    soup = BeautifulSoup(html, "html.parser")
    metrics = _extract_metrics(soup, final_url)
    issues = _detect_issues(metrics)

    total_deductions = sum(issue.points_deducted for issue in issues)
    score = max(0, 100 - total_deductions)
    recommendations = [issue.recommendation for issue in issues]

    return AuditResponse(
        requested_url=requested_url,
        final_url=final_url,
        status_code=status_code,
        score=score,
        max_score=100,
        metrics=metrics,
        issues=issues,
        recommendations=recommendations,
    )
