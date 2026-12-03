"""Offline unit tests for deterministic SEO metric extraction and evaluation."""

from pathlib import Path

from bs4 import BeautifulSoup

from app.crawler import extract_and_validate_canonical, extract_robots_directives
from app.metrics import (
    H1_GOOD_MIN,
    H1_NEEDS_WORK_MIN,
    INDEXABILITY_GOOD_MIN,
    INDEXABILITY_NEEDS_WORK_MIN,
    STRUCTURED_DATA_GOOD_MIN,
    STRUCTURED_DATA_NEEDS_WORK_MIN,
    evaluate_broken_links_metric,
    evaluate_h1_for_page,
    evaluate_indexability_for_page,
    evaluate_metrics,
    evaluate_structured_data_for_page,
    evaluate_title_meta_for_page,
    rate_metric,
)
from app.models import CanonicalInfo, CrawledPage, CrawlResult, InternalLinkOccurrence

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _read_fixture(name: str) -> str:
    return (FIXTURES_DIR / name).read_text(encoding="utf-8")


def _make_html_page(
    url: str,
    html: str,
    status_code: int = 200,
    x_robots_tag: str | None = None,
) -> CrawledPage:
    soup = BeautifulSoup(html, "html.parser")
    meta_robots, has_noindex = extract_robots_directives(soup, x_robots_tag=x_robots_tag)
    canonical = extract_and_validate_canonical(soup, url)
    return CrawledPage(
        requested_url=url,
        final_url=url,
        status_code=status_code,
        content_type="text/html; charset=utf-8",
        is_html=True,
        html=html,
        x_robots_tag=x_robots_tag,
        meta_robots=meta_robots,
        has_noindex=has_noindex,
        canonical=canonical,
    )


def test_title_and_meta_description_boundaries_and_missing() -> None:
    # Exact boundary lengths: 29 (fail), 30 (pass), 60 (pass), 61 (fail) for title;
    # 69 (fail), 70 (pass), 160 (pass), 161 (fail) for meta description.
    cases = [
        ("a" * 29, "b" * 69, False, False),
        ("a" * 30, "b" * 70, True, True),
        ("a" * 60, "b" * 160, True, True),
        ("a" * 61, "b" * 161, False, False),
    ]
    for title_val, desc_val, exp_title_pass, exp_desc_pass in cases:
        html = (
            f"<html><head><title>  {title_val}  </title>"
            f'<meta name="Description" content=" {desc_val} " /></head></html>'
        )
        finding = evaluate_title_meta_for_page(
            "https://example.test/page", BeautifulSoup(html, "html.parser")
        )
        assert finding.title_present is True
        assert finding.title_length == len(title_val)
        assert finding.title_passes is exp_title_pass
        assert finding.meta_description_present is True
        assert finding.meta_description_length == len(desc_val)
        assert finding.meta_description_passes is exp_desc_pass

    # Missing title and whitespace-only meta description must fail and not be counted present.
    missing_html = '<html><head><meta name="description" content="   " /></head></html>'
    missing = evaluate_title_meta_for_page(
        "https://example.test/missing", BeautifulSoup(missing_html, "html.parser")
    )
    assert missing.title is None
    assert missing.title_present is False
    assert missing.title_length == 0
    assert missing.title_passes is False
    assert missing.meta_description is None
    assert missing.meta_description_present is False
    assert missing.meta_description_length == 0
    assert missing.meta_description_passes is False


def test_broken_links_includes_4xx_5xx_403_429_and_preserves_sources() -> None:
    crawl = CrawlResult(
        target_url="https://example.test/",
        normalized_target_url="https://example.test/",
        allowed_host="example.test",
        max_pages=25,
        internal_link_occurrences=[
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/ok",
                final_url="https://example.test/ok",
                status_code=200,
                classification="ok",
                is_http_error=False,
            ),
            # Same 404 target linked from two distinct source pages -> preserved as 2 occurrences.
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/missing",
                status_code=404,
                classification="broken",
                is_http_error=True,
                error_reason="HTTP 404: observed HTTP error status",
            ),
            InternalLinkOccurrence(
                source_url="https://example.test/pricing",
                destination_url="https://example.test/missing",
                status_code=404,
                classification="broken",
                is_http_error=True,
                error_reason="HTTP 404: observed HTTP error status",
            ),
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/server-err",
                status_code=502,
                classification="broken",
                is_http_error=True,
                error_reason="HTTP 502: observed HTTP error status",
            ),
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/restricted",
                status_code=403,
                classification="restricted_or_rate_limited",
                is_http_error=True,
                error_reason="HTTP 403: potentially access-restricted",
            ),
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/rate-limit",
                status_code=429,
                classification="restricted_or_rate_limited",
                is_http_error=True,
                error_reason="HTTP 429: potentially rate-limited",
            ),
            # Disallowed and unchecked links must not count as checked successes.
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/private",
                status_code=None,
                classification="disallowed_by_robots",
                is_http_error=False,
                error_reason="Skipped due to robots.txt disallow rule",
            ),
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/timeout",
                status_code=None,
                classification="unchecked",
                is_http_error=False,
                error_reason="ReadTimeout",
            ),
        ],
    )

    metric = evaluate_broken_links_metric(crawl)
    assert metric.total_occurrences == 8
    assert metric.checked_occurrences == 6
    assert metric.unique_destinations == 7
    assert metric.unique_checked_destinations == 5
    assert metric.http_error_occurrences == 5  # 2x404 + 502 + 403 + 429
    assert metric.confirmed_broken_occurrences == 3
    assert metric.restricted_or_rate_limited_occurrences == 2
    assert metric.disallowed_by_robots_occurrences == 1
    assert metric.unchecked_occurrences == 1
    assert metric.link_check_coverage_pct == 75.0  # 6 / 8 * 100
    assert metric.mandatory_pass is False
    assert metric.mandatory_status == "fail"
    # L = 100 * (1 - 5/6) = 16.67
    assert metric.score == 16.67
    assert len(metric.broken_links) == 5
    assert [item.source_url for item in metric.broken_links if item.status_code == 404] == [
        "https://example.test/",
        "https://example.test/pricing",
    ]


def test_broken_links_no_checked_links_returns_na_not_100() -> None:
    crawl = CrawlResult(
        target_url="https://example.test/",
        normalized_target_url="https://example.test/",
        allowed_host="example.test",
        max_pages=25,
        internal_link_occurrences=[
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/private",
                classification="disallowed_by_robots",
                is_http_error=False,
            ),
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/slow",
                classification="unchecked",
                is_http_error=False,
            ),
        ],
    )
    metric = evaluate_broken_links_metric(crawl)
    assert metric.checked_occurrences == 0
    assert metric.score is None
    assert metric.mandatory_status == "na"
    assert metric.link_check_coverage_pct == 0.0

    # Robots-disallowed links reduce link-check coverage even when checked links are all 200 OK.
    crawl_partial = CrawlResult(
        target_url="https://example.test/",
        normalized_target_url="https://example.test/",
        allowed_host="example.test",
        max_pages=25,
        internal_link_occurrences=[
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url=f"https://example.test/p{i}",
                status_code=200,
                classification="ok",
                is_http_error=False,
            )
            for i in range(4)
        ]
        + [
            InternalLinkOccurrence(
                source_url="https://example.test/",
                destination_url="https://example.test/admin",
                classification="disallowed_by_robots",
                is_http_error=False,
            )
        ],
    )
    partial_metric = evaluate_broken_links_metric(crawl_partial)
    assert partial_metric.total_occurrences == 5
    assert partial_metric.checked_occurrences == 4
    assert partial_metric.disallowed_by_robots_occurrences == 1
    assert partial_metric.link_check_coverage_pct == 80.0
    assert partial_metric.score == 100.0


def test_indexability_noindex_and_canonical_failures() -> None:
    # Valid page passes
    valid_page = _make_html_page(
        "https://example.test/ok",
        '<html><head><link rel="canonical" href="https://example.test/ok" /></head></html>',
    )
    assert evaluate_indexability_for_page(valid_page).passes is True

    # Meta noindex fails
    meta_noindex = _make_html_page(
        "https://example.test/meta-noindex",
        '<html><head><meta name="robots" content="noindex" />'
        '<link rel="canonical" href="https://example.test/meta-noindex" /></head></html>',
    )
    res_meta = evaluate_indexability_for_page(meta_noindex)
    assert res_meta.passes is False
    assert any("meta robots" in reason for reason in res_meta.failure_reasons)

    # X-Robots-Tag noindex fails
    header_noindex = _make_html_page(
        "https://example.test/header-noindex",
        '<html><head><link rel="canonical" href="https://example.test/header-noindex" /></head></html>',
        x_robots_tag="googlebot: noindex",
    )
    res_header = evaluate_indexability_for_page(header_noindex)
    assert res_header.passes is False
    assert any("X-Robots-Tag" in reason for reason in res_header.failure_reasons)

    # Missing, invalid, and multiple canonicals fail
    for html, expected_substr in [
        ("<html><head></head></html>", "Missing canonical"),
        ('<html><head><link rel="canonical" href="ftp://bad.test/x" /></head></html>', "could not be resolved"),
        (
            '<html><head><link rel="canonical" href="/a" /><link rel="canonical" href="/b" /></head></html>',
            "Multiple canonical",
        ),
    ]:
        page = _make_html_page("https://example.test/bad-can", html)
        res = evaluate_indexability_for_page(page)
        assert res.passes is False
        assert any(expected_substr in reason for reason in res.failure_reasons)

    # Successful 2xx HTML page with no noindex and one valid canonical passes under the agreed rule.
    page_201 = CrawledPage(
        requested_url="https://example.test/created",
        final_url="https://example.test/created",
        status_code=201,
        is_html=True,
        html="<html></html>",
        canonical=CanonicalInfo(count=1, resolved_url="https://example.test/created", is_valid=True),
    )
    res_201 = evaluate_indexability_for_page(page_201)
    assert res_201.passes is True
    assert res_201.failure_reasons == []


def test_h1_missing_empty_single_and_multiple() -> None:
    missing = evaluate_h1_for_page(
        "https://example.test/no-h1",
        BeautifulSoup("<html><body><h2>Subheading</h2></body></html>", "html.parser"),
    )
    assert missing.passes is False
    assert missing.h1_count == 0
    assert missing.non_empty_h1_count == 0

    empty = evaluate_h1_for_page(
        "https://example.test/empty-h1",
        BeautifulSoup("<html><body><h1>   \n  </h1></body></html>", "html.parser"),
    )
    assert empty.passes is False
    assert empty.h1_count == 1
    assert empty.non_empty_h1_count == 0

    multiple = evaluate_h1_for_page(
        "https://example.test/multi-h1",
        BeautifulSoup(_read_fixture("seo_valid_graph.html"), "html.parser"),
    )
    assert multiple.passes is True
    assert multiple.non_empty_h1_count == 2
    assert multiple.h1_texts == ["Main Heading One", "Secondary H1 Heading"]


def test_structured_data_direct_graph_invalid_and_missing_type() -> None:
    # Direct @type
    direct_html = (
        '<html><head><script type="application/ld+json">'
        '{"@context": "https://schema.org", "@type": "Product", "name": "RSG"}'
        "</script></head></html>"
    )
    res_direct = evaluate_structured_data_for_page(
        "https://example.test/direct", BeautifulSoup(direct_html, "html.parser")
    )
    assert res_direct.has_qualifying_schema is True
    assert res_direct.status == "qualifying"
    assert res_direct.detected_types == ["Product"]

    # Nested @graph + list @type from local fixture
    res_graph = evaluate_structured_data_for_page(
        "https://example.test/graph",
        BeautifulSoup(_read_fixture("seo_valid_graph.html"), "html.parser"),
    )
    assert res_graph.has_qualifying_schema is True
    assert res_graph.status == "qualifying"
    assert res_graph.detected_types == ["Organization", "WebSite", "SoftwareApplication"]

    # Invalid JSON-LD + valid JSON-LD missing @type from local fixture
    res_issues = evaluate_structured_data_for_page(
        "https://example.test/issues",
        BeautifulSoup(_read_fixture("seo_issues.html"), "html.parser"),
    )
    assert res_issues.has_qualifying_schema is False
    assert res_issues.invalid_json_count == 1
    assert res_issues.valid_json_count == 1
    assert res_issues.status == "missing_type"
    assert len(res_issues.invalid_errors) == 1

    # Purely invalid JSON-LD
    invalid_only = '<html><head><script type="application/ld+json">{bad</script></head></html>'
    res_invalid = evaluate_structured_data_for_page(
        "https://example.test/invalid", BeautifulSoup(invalid_only, "html.parser")
    )
    assert res_invalid.has_qualifying_schema is False
    assert res_invalid.invalid_json_count == 1
    assert res_invalid.status == "invalid_jsonld"


def test_threshold_band_boundaries() -> None:
    assert rate_metric(None, INDEXABILITY_GOOD_MIN, INDEXABILITY_NEEDS_WORK_MIN) == "na"
    assert rate_metric(90.0, INDEXABILITY_GOOD_MIN, INDEXABILITY_NEEDS_WORK_MIN) == "good"
    assert rate_metric(89.99, INDEXABILITY_GOOD_MIN, INDEXABILITY_NEEDS_WORK_MIN) == "needs_work"
    assert rate_metric(75.0, INDEXABILITY_GOOD_MIN, INDEXABILITY_NEEDS_WORK_MIN) == "needs_work"
    assert rate_metric(74.99, INDEXABILITY_GOOD_MIN, INDEXABILITY_NEEDS_WORK_MIN) == "poor"

    assert rate_metric(90.0, H1_GOOD_MIN, H1_NEEDS_WORK_MIN) == "good"
    assert rate_metric(89.99, H1_GOOD_MIN, H1_NEEDS_WORK_MIN) == "needs_work"
    assert rate_metric(70.0, H1_GOOD_MIN, H1_NEEDS_WORK_MIN) == "needs_work"
    assert rate_metric(69.99, H1_GOOD_MIN, H1_NEEDS_WORK_MIN) == "poor"

    assert rate_metric(70.0, STRUCTURED_DATA_GOOD_MIN, STRUCTURED_DATA_NEEDS_WORK_MIN) == "good"
    assert rate_metric(69.99, STRUCTURED_DATA_GOOD_MIN, STRUCTURED_DATA_NEEDS_WORK_MIN) == "needs_work"
    assert rate_metric(30.0, STRUCTURED_DATA_GOOD_MIN, STRUCTURED_DATA_NEEDS_WORK_MIN) == "needs_work"
    assert rate_metric(29.99, STRUCTURED_DATA_GOOD_MIN, STRUCTURED_DATA_NEEDS_WORK_MIN) == "poor"


def test_evaluate_metrics_end_to_end_with_fixtures() -> None:
    p_valid = _make_html_page(
        "https://example.test/valid-graph", _read_fixture("seo_valid_graph.html")
    )
    p_issues = _make_html_page(
        "https://example.test/issues", _read_fixture("seo_issues.html")
    )
    # Non-HTML and 404 pages in CrawlResult must not distort page-level HTML metrics.
    p_pdf = CrawledPage(
        requested_url="https://example.test/file.pdf",
        final_url="https://example.test/file.pdf",
        status_code=200,
        content_type="application/pdf",
        is_html=False,
    )
    p_404 = _make_html_page("https://example.test/missing", "<h1>Not Found</h1>", status_code=404)

    crawl = CrawlResult(
        target_url="https://example.test/valid-graph",
        normalized_target_url="https://example.test/valid-graph",
        allowed_host="example.test",
        max_pages=25,
        pages=[p_valid, p_issues, p_pdf, p_404],
        internal_link_occurrences=[
            InternalLinkOccurrence(
                source_url="https://example.test/valid-graph",
                destination_url="https://example.test/issues",
                final_url="https://example.test/issues",
                status_code=200,
                classification="ok",
                is_http_error=False,
            )
        ],
    )

    metrics = evaluate_metrics(crawl)
    assert metrics.evaluated_html_pages == 2
    assert metrics.title_meta.title_pass_rate == 50.0
    assert metrics.title_meta.meta_description_pass_rate == 50.0
    assert metrics.title_meta.score == 50.0
    assert metrics.broken_links.score == 100.0
    assert metrics.broken_links.mandatory_pass is True
    assert metrics.indexability.score == 50.0
    assert metrics.indexability.rating == "poor"
    assert metrics.h1_structure.score == 50.0
    assert metrics.h1_structure.rating == "poor"
    assert metrics.structured_data.score == 50.0
    assert metrics.structured_data.rating == "needs_work"
    assert metrics.structured_data.pages_with_qualifying_jsonld == ["https://example.test/valid-graph"]
    assert metrics.structured_data.pages_with_invalid_jsonld == ["https://example.test/issues"]
    assert metrics.structured_data.pages_with_jsonld_without_type == ["https://example.test/issues"]


def test_title_extraction_ignores_svg_and_non_head_titles() -> None:
    svg_only_html = (
        "<html><head></head><body>"
        "<svg><title>Logo Icon That Looks Long Enough For Title</title></svg>"
        "</body></html>"
    )
    svg_only = evaluate_title_meta_for_page(
        "https://example.test/svg-only", BeautifulSoup(svg_only_html, "html.parser")
    )
    assert svg_only.title is None
    assert svg_only.title_present is False
    assert svg_only.title_length == 0
    assert svg_only.title_passes is False

    # SVG title inside <head> is skipped in favor of actual HTML <title>.
    head_svg_html = (
        "<html><head><svg><title>Icon</title></svg>"
        "<title>Valid HTML Document Title Inside Head</title></head></html>"
    )
    head_svg = evaluate_title_meta_for_page(
        "https://example.test/head-svg", BeautifulSoup(head_svg_html, "html.parser")
    )
    assert head_svg.title == "Valid HTML Document Title Inside Head"
    assert head_svg.title_passes is True

    # <title> outside <head> is ignored.
    no_head_html = "<body><title>Body Title That Should Not Count Here</title></body>"
    no_head = evaluate_title_meta_for_page(
        "https://example.test/no-head", BeautifulSoup(no_head_html, "html.parser")
    )
    assert no_head.title is None
    assert no_head.title_present is False
