"""Unit tests for all independent SEO modules and the central runner."""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.seo import SEOThresholds, analyze_html, run_seo_audit
from app.seo.canonical import analyze_canonical
from app.seo.content import analyze_word_count
from app.seo.headings import analyze_headings
from app.seo.https import analyze_https
from app.seo.images import analyze_images
from app.seo.links import analyze_links
from app.seo.meta_description import analyze_meta_description
from app.seo.open_graph import analyze_open_graph
from app.seo.paragraphs import analyze_paragraphs
from app.seo.robots import analyze_robots_meta
from app.seo.structured_data import analyze_structured_data
from app.seo.title import analyze_title
from app.seo.viewport import analyze_viewport


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def test_title_missing_empty_and_configurable_thresholds():
    missing = analyze_title(_soup("<html><head></head></html>"))
    assert missing.exists is False
    assert missing.value is None
    assert missing.status == "fail"
    assert missing.severity == "high"

    empty = analyze_title(_soup("<title>   </title>"))
    assert empty.exists is True
    assert empty.value == ""
    assert empty.status == "fail"

    short_default = analyze_title(_soup("<title>Short Title</title>"))
    assert short_default.status == "warning"

    custom = SEOThresholds(title_min_length=5, title_max_length=20)
    short_custom = analyze_title(_soup("<title>Short Title</title>"), custom)
    assert short_custom.status == "pass"


def test_meta_description_missing_empty_and_valid():
    assert analyze_meta_description(_soup("<html></html>")).exists is False
    empty = analyze_meta_description(_soup('<meta name="DESCRIPTION" content="   ">'))
    assert empty.exists is True
    assert empty.value == ""
    assert empty.status == "warning"

    good_desc = "A" * 100
    ok = analyze_meta_description(_soup(f'<meta name="description" content="{good_desc}">'))
    assert ok.status == "pass"
    assert ok.value == good_desc


def test_headings_extracts_h1_h2_h3_and_counts_all_headings():
    html = """
    <html><body>
      <h1>Main Topic</h1>
      <h2>Sub A</h2><h2>Sub B</h2><h2>Sub C</h2>
      <h3>Detail 1</h3>
      <h4>Deep</h4>
      <h2 style="display: none;">Hidden Heading</h2>
    </body></html>
    """
    res = analyze_headings(_soup(html))
    assert res.status == "pass"
    assert res.value == {
        "h1": ["Main Topic"],
        "h2": ["Sub A", "Sub B", "Sub C"],
        "h3": ["Detail 1"],
    }
    assert res.metrics["h1_count"] == 1
    assert res.metrics["h2_count"] == 3
    assert res.metrics["h3_count"] == 1
    assert res.metrics["total_headings"] == 6


def test_images_distinguishes_missing_alt_from_empty_alt():
    html = """
    <img src="/a.png" alt="Product photo">
    <img src="/b.png" alt="Other photo">
    <img src="/decor.png" alt="">
    <img src="/broken.png">
    """
    res = analyze_images(_soup(html))
    assert res.metrics == {
        "total_images": 4,
        "images_with_alt": 2,
        "images_empty_alt": 1,
        "images_missing_alt": 1,
    }
    assert res.status == "warning"
    assert res.value["missing_alt_srcs"] == ["/broken.png"]
    assert res.value["empty_alt_srcs"] == ["/decor.png"]

    decorative_only = analyze_images(_soup('<img src="/d.png" alt="">'))
    assert decorative_only.status == "pass"
    assert decorative_only.metrics["images_empty_alt"] == 1
    assert decorative_only.metrics["images_missing_alt"] == 0


def test_links_relative_absolute_and_ignored_schemes():
    html = """
    <a href="/about">About</a>
    <a href="https://www.example.com/blog">Blog</a>
    <a href="https://docs.python.org/">Python</a>
    <a href="#top">Top</a>
    <a href="mailto:hi@example.com">Mail</a>
    <a href="javascript:void(0)">JS</a>
    <a>No href</a>
    """
    res = analyze_links(_soup(html), "https://example.com/home")
    assert res.metrics["internal_links"] == 2
    assert res.metrics["external_links"] == 1
    assert res.metrics["ignored_anchors"] == 4
    assert "https://example.com/about" in res.value["internal"]
    assert "does not confirm HTTP status" in res.explanation


def test_canonical_relative_resolution_and_missing():
    missing = analyze_canonical(_soup("<html></html>"), "https://example.com/a")
    assert missing.exists is False

    rel = analyze_canonical(
        _soup('<link rel="canonical" href="/a">'),
        "https://example.com/a",
    )
    assert rel.value == "https://example.com/a"
    assert rel.metrics["is_self_referencing"] is True
    assert rel.status == "pass"


def test_robots_absent_is_not_failure_and_noindex_warns():
    absent = analyze_robots_meta(_soup("<html><head></head></html>"))
    assert absent.exists is False
    assert absent.status == "pass"
    assert absent.severity == "none"

    noindex = analyze_robots_meta(_soup('<meta name="robots" content="noindex, follow">'))
    assert noindex.exists is True
    assert noindex.status == "warning"
    assert noindex.metrics["allows_indexing"] is False
    assert noindex.metrics["allows_following"] is True


def test_https_and_viewport_checks():
    assert analyze_https("https://example.com").status == "pass"
    assert analyze_https("http://example.com").status == "fail"

    vp_ok = analyze_viewport(_soup('<meta name="viewport" content="width=device-width, initial-scale=1">'))
    assert vp_ok.status == "pass"
    assert vp_ok.metrics["has_device_width"] is True

    vp_missing = analyze_viewport(_soup("<html></html>"))
    assert vp_missing.status == "fail"


def test_word_count_and_paragraphs_ignore_scripts_styles_and_hidden_elements():
    html = """
    <html>
      <head>
        <title>Test Page</title>
        <style>.hidden { color: red; }</style>
        <script>const secret = "should never be counted";</script>
      </head>
      <body>
        <!-- HTML comment words should not count -->
        <p>First visible paragraph with five words.</p>
        <p>Second visible paragraph here.</p>
        <p>   </p>
        <p hidden>Hidden attribute paragraph should be ignored.</p>
        <div aria-hidden="true"><p>Aria hidden words ignored.</p></div>
        <div style="display: none;">Inline display none ignored.</div>
        <noscript>Noscript fallback ignored.</noscript>
        <svg><text>SVG text ignored</text></svg>
      </body>
    </html>
    """
    soup = _soup(html)
    wc = analyze_word_count(soup, SEOThresholds(min_word_count=5))
    pc = analyze_paragraphs(soup, SEOThresholds(min_paragraph_count=2))

    assert wc.metrics["word_count"] == 10
    assert wc.status == "pass"
    assert pc.metrics["non_empty_paragraphs"] == 2
    assert pc.metrics["empty_paragraphs"] == 1
    assert pc.status == "pass"
    assert soup.find("title").get_text() == "Test Page"


def test_malformed_html_and_full_orchestrator_end_to_end():
    malformed_html = """
    <html><head><title>Audit Demo Page For Testing SEO</title>
    <meta name="description" content="A concise and accurate description for validating malformed HTML handling in our SEO engine.">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <body>
      <h1>Welcome to Audit Demo
      <p>Paragraph one without closing tag.
      <p>Paragraph two with <a href="/contact">Contact Us</a> and <img src="hero.jpg">
    """
    report = run_seo_audit(malformed_html, "https://example.com/")
    assert report.summary_metrics["h1_count"] == 1
    assert report.summary_metrics["paragraph_count"] == 2
    assert report.summary_metrics["images_missing_alt"] == 1
    assert report.summary_metrics["internal_links"] == 1

    response = analyze_html(malformed_html, "https://example.com/", "https://example.com/", 200)
    assert response.score < 100
    assert response.metrics.h1_count == 1
    assert response.metrics.images_missing_alt == 1


def test_doctype_and_display_none_important_excluded_from_visible_words():
    html = """<!DOCTYPE html>
    <head><title>Bodyless Test</title></head>
    <p>Visible one two.</p>
    <div style="color: red; display: none !important; font-size: 14px;">Hidden secret words</div>
    """
    wc = analyze_word_count(_soup(html), SEOThresholds(min_word_count=2))
    assert wc.metrics["word_count"] == 3
    assert wc.value == "Visible one two."


def test_structured_data_detects_valid_malformed_and_absent():
    absent = analyze_structured_data(_soup("<html><body><p>Plain page</p></body></html>"))
    assert absent.exists is False
    assert absent.status == "info"

    valid_html = """
    <html><head>
      <script type="application/ld+json">
        {"@context": "https://schema.org", "@type": "Article", "headline": "SEO Guide"}
      </script>
    </head><body></body></html>
    """
    valid = analyze_structured_data(_soup(valid_html))
    assert valid.exists is True
    assert valid.status == "pass"
    assert valid.value["jsonld_types"] == ["Article"]

    malformed = analyze_structured_data(
        _soup('<script type="application/ld+json">{bad json</script>')
    )
    assert malformed.status == "warning"
    assert malformed.metrics["malformed_jsonld_count"] == 1


def test_open_graph_extracts_resolves_relative_image_and_detects_missing_core():
    absent = analyze_open_graph(_soup("<html></html>"), "https://example.com/")
    assert absent.exists is False
    assert absent.status == "info"

    partial = analyze_open_graph(
        _soup('<meta property="og:title" content="Social Title">'),
        "https://example.com/",
    )
    assert partial.status == "warning"
    assert "og:image" in partial.metrics["missing_core_tags"]

    full_html = """
    <meta property="og:title" content="Full Social Title">
    <meta property="og:description" content="Social summary">
    <meta property="og:image" content="/assets/share.png">
    """
    full = analyze_open_graph(_soup(full_html), "https://example.com/post")
    assert full.status == "pass"
    assert full.value["og:image"] == "https://example.com/assets/share.png"
