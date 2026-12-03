"""Deterministic SEO metric extraction and evaluation for Metrics 1–5."""

import json
from typing import Any, Optional

from bs4 import BeautifulSoup

from app.models import (
    BrokenLinkReportItem,
    BrokenLinksMetric,
    CrawledPage,
    CrawlResult,
    H1Metric,
    IndexabilityMetric,
    JsonLdPageStatus,
    MandatoryStatus,
    MetricRating,
    MetricsResult,
    PageH1Finding,
    PageIndexabilityFinding,
    PageStructuredDataFinding,
    PageTitleMetaFinding,
    StructuredDataMetric,
    TitleMetaMetric,
)

TITLE_MIN_LEN = 30
TITLE_MAX_LEN = 60
META_DESC_MIN_LEN = 70
META_DESC_MAX_LEN = 160

INDEXABILITY_GOOD_MIN = 90.0
INDEXABILITY_NEEDS_WORK_MIN = 75.0
H1_GOOD_MIN = 90.0
H1_NEEDS_WORK_MIN = 70.0
STRUCTURED_DATA_GOOD_MIN = 70.0
STRUCTURED_DATA_NEEDS_WORK_MIN = 30.0


def rate_metric(
    score: Optional[float],
    good_min: float,
    needs_work_min: float,
) -> MetricRating:
    """Map a percentage score to good, needs_work, poor, or na."""
    if score is None:
        return "na"
    if score >= good_min:
        return "good"
    if score >= needs_work_min:
        return "needs_work"
    return "poor"


def _round_pct(numerator: int, denominator: int) -> Optional[float]:
    if denominator == 0:
        return None
    return round(100.0 * numerator / denominator, 2)


def _get_successfully_crawled_html_pages(
    crawl_result: CrawlResult,
) -> list[CrawledPage]:
    """Return HTML pages that returned HTTP 2xx and carry parsed HTML text."""
    return [
        page
        for page in crawl_result.pages
        if page.is_html and page.html is not None and 200 <= page.status_code < 300
    ]


def evaluate_title_meta_for_page(url: str, soup: BeautifulSoup) -> PageTitleMetaFinding:
    """Extract and evaluate title and meta description for a single HTML page."""
    head_tag = soup.find("head")
    title_tag = None
    if head_tag is not None:
        title_tag = next(
            (t for t in head_tag.find_all("title") if t.find_parent("svg") is None),
            None,
        )
    raw_title = title_tag.get_text().strip() if title_tag is not None else ""
    title_present = bool(raw_title)
    title_length = len(raw_title)
    title_passes = title_present and TITLE_MIN_LEN <= title_length <= TITLE_MAX_LEN

    raw_desc = ""
    for meta in soup.find_all("meta"):
        name_attr = (meta.get("name") or "").strip().lower()
        if name_attr == "description":
            content = meta.get("content")
            if isinstance(content, str):
                raw_desc = content.strip()
            break

    desc_present = bool(raw_desc)
    desc_length = len(raw_desc)
    desc_passes = desc_present and META_DESC_MIN_LEN <= desc_length <= META_DESC_MAX_LEN

    return PageTitleMetaFinding(
        url=url,
        title=raw_title if title_present else None,
        title_length=title_length,
        title_present=title_present,
        title_passes=title_passes,
        meta_description=raw_desc if desc_present else None,
        meta_description_length=desc_length,
        meta_description_present=desc_present,
        meta_description_passes=desc_passes,
    )


def evaluate_title_meta_metric(
    pages_with_soups: list[tuple[CrawledPage, BeautifulSoup]],
) -> TitleMetaMetric:
    """Metric 1: Title and Meta Description across evaluated HTML pages."""
    findings = [
        evaluate_title_meta_for_page(page.final_url, soup)
        for page, soup in pages_with_soups
    ]
    evaluated = len(findings)
    title_passing = sum(1 for item in findings if item.title_passes)
    desc_passing = sum(1 for item in findings if item.meta_description_passes)

    title_rate = _round_pct(title_passing, evaluated)
    desc_rate = _round_pct(desc_passing, evaluated)
    score = (
        round(0.5 * title_rate + 0.5 * desc_rate, 2)
        if title_rate is not None and desc_rate is not None
        else None
    )

    return TitleMetaMetric(
        evaluated_pages=evaluated,
        title_passing_pages=title_passing,
        meta_description_passing_pages=desc_passing,
        title_pass_rate=title_rate,
        meta_description_pass_rate=desc_rate,
        score=score,
        pages=findings,
    )


def evaluate_broken_links_metric(crawl_result: CrawlResult) -> BrokenLinksMetric:
    """Metric 2: Broken Internal Links using all observed 4xx/5xx occurrences."""
    occurrences = crawl_result.internal_link_occurrences
    total_occurrences = len(occurrences)
    unique_destinations_count = len({occ.destination_url for occ in occurrences})

    checked_occurrences = [
        occ
        for occ in occurrences
        if occ.classification in {"ok", "broken", "restricted_or_rate_limited"}
    ]
    checked_count = len(checked_occurrences)
    unique_checked_count = len({occ.destination_url for occ in checked_occurrences})
    unchecked_count = sum(1 for occ in occurrences if occ.classification == "unchecked")
    disallowed_count = sum(
        1 for occ in occurrences if occ.classification == "disallowed_by_robots"
    )

    http_errors = [occ for occ in checked_occurrences if occ.is_http_error]
    http_error_count = len(http_errors)
    confirmed_broken_count = sum(
        1 for occ in http_errors if occ.classification == "broken"
    )
    restricted_count = sum(
        1 for occ in http_errors if occ.classification == "restricted_or_rate_limited"
    )

    coverage_pct = _round_pct(checked_count, total_occurrences)

    if checked_count == 0:
        score: Optional[float] = None
        mandatory_status: MandatoryStatus = "na"
    else:
        raw_score = 100.0 * (1.0 - http_error_count / checked_count)
        score = max(0.0, min(100.0, round(raw_score, 2)))
        mandatory_status = "pass" if http_error_count == 0 else "fail"

    broken_items = [
        BrokenLinkReportItem(
            source_url=occ.source_url,
            target_url=occ.destination_url,
            final_url=occ.final_url,
            status_code=occ.status_code,  # type: ignore[arg-type]
            classification=occ.classification,
            note=occ.error_reason,
        )
        for occ in http_errors
        if occ.status_code is not None
    ]

    return BrokenLinksMetric(
        total_occurrences=total_occurrences,
        checked_occurrences=checked_count,
        unique_destinations=unique_destinations_count,
        unique_checked_destinations=unique_checked_count,
        http_error_occurrences=http_error_count,
        confirmed_broken_occurrences=confirmed_broken_count,
        restricted_or_rate_limited_occurrences=restricted_count,
        unchecked_occurrences=unchecked_count,
        disallowed_by_robots_occurrences=disallowed_count,
        link_check_coverage_pct=coverage_pct,
        mandatory_pass=(http_error_count == 0),
        mandatory_status=mandatory_status,
        score=score,
        broken_links=broken_items,
    )


def evaluate_indexability_for_page(page: CrawledPage) -> PageIndexabilityFinding:
    """Evaluate indexability and canonical hygiene for a single crawled HTML page."""
    reasons: list[str] = []

    if page.has_noindex:
        sources: list[str] = []
        if "noindex" in page.meta_robots:
            sources.append("meta robots")
        if page.x_robots_tag and "noindex" in page.x_robots_tag.lower():
            sources.append("X-Robots-Tag")
        source_label = " and ".join(sources) if sources else "robots directive"
        reasons.append(f"Page is marked noindex ({source_label})")

    if not page.canonical.is_valid:
        reasons.append(page.canonical.issue or "Invalid canonical link")

    passes = len(reasons) == 0
    return PageIndexabilityFinding(
        url=page.final_url,
        status_code=page.status_code,
        has_noindex=page.has_noindex,
        meta_robots=page.meta_robots,
        x_robots_tag=page.x_robots_tag,
        canonical_count=page.canonical.count,
        canonical_url=page.canonical.resolved_url,
        canonical_valid=page.canonical.is_valid,
        passes=passes,
        failure_reasons=reasons,
    )


def evaluate_indexability_metric(pages: list[CrawledPage]) -> IndexabilityMetric:
    """Metric 3: Indexability and Canonical Hygiene across evaluated HTML pages."""
    findings = [evaluate_indexability_for_page(page) for page in pages]
    evaluated = len(findings)
    passing = sum(1 for item in findings if item.passes)
    score = _round_pct(passing, evaluated)
    rating = rate_metric(score, INDEXABILITY_GOOD_MIN, INDEXABILITY_NEEDS_WORK_MIN)

    return IndexabilityMetric(
        evaluated_pages=evaluated,
        passing_pages=passing,
        score=score,
        rating=rating,
        pages=findings,
        failing_pages=[item for item in findings if not item.passes],
    )


def evaluate_h1_for_page(url: str, soup: BeautifulSoup) -> PageH1Finding:
    """Evaluate H1 heading presence and non-empty text for a single HTML page."""
    h1_tags = soup.find_all("h1")
    non_empty_texts = [
        " ".join(tag.get_text().split())
        for tag in h1_tags
        if " ".join(tag.get_text().split())
    ]

    h1_count = len(h1_tags)
    non_empty_count = len(non_empty_texts)
    passes = non_empty_count >= 1

    issue: Optional[str] = None
    if h1_count == 0:
        issue = "No H1 heading found"
    elif non_empty_count == 0:
        issue = "H1 heading element(s) found but all are empty"

    return PageH1Finding(
        url=url,
        h1_count=h1_count,
        non_empty_h1_count=non_empty_count,
        h1_texts=non_empty_texts,
        passes=passes,
        issue=issue,
    )


def evaluate_h1_metric(
    pages_with_soups: list[tuple[CrawledPage, BeautifulSoup]],
) -> H1Metric:
    """Metric 4: H1 Heading Structure across evaluated HTML pages."""
    findings = [
        evaluate_h1_for_page(page.final_url, soup) for page, soup in pages_with_soups
    ]
    evaluated = len(findings)
    passing = sum(1 for item in findings if item.passes)
    score = _round_pct(passing, evaluated)
    rating = rate_metric(score, H1_GOOD_MIN, H1_NEEDS_WORK_MIN)

    return H1Metric(
        evaluated_pages=evaluated,
        passing_pages=passing,
        score=score,
        rating=rating,
        pages=findings,
        failing_pages=[item for item in findings if not item.passes],
    )


def _extract_types_from_jsonld_node(node: Any) -> list[str]:
    """Recursively extract @type values from JSON-LD objects, lists, and @graph arrays."""
    found: list[str] = []

    if isinstance(node, list):
        for item in node:
            for schema_type in _extract_types_from_jsonld_node(item):
                if schema_type not in found:
                    found.append(schema_type)
        return found

    if isinstance(node, dict):
        raw_type = node.get("@type")
        if isinstance(raw_type, str) and raw_type.strip():
            cleaned = raw_type.strip()
            if cleaned not in found:
                found.append(cleaned)
        elif isinstance(raw_type, list):
            for entry in raw_type:
                if isinstance(entry, str) and entry.strip():
                    cleaned = entry.strip()
                    if cleaned not in found:
                        found.append(cleaned)

        if "@graph" in node:
            for schema_type in _extract_types_from_jsonld_node(node["@graph"]):
                if schema_type not in found:
                    found.append(schema_type)

    return found


def evaluate_structured_data_for_page(
    url: str, soup: BeautifulSoup
) -> PageStructuredDataFinding:
    """Parse JSON-LD script blocks on a page and check for qualifying @type entries."""
    ld_scripts = []
    for script in soup.find_all("script"):
        script_type = (script.get("type") or "").split(";", 1)[0].strip().lower()
        if script_type == "application/ld+json":
            ld_scripts.append(script)

    script_count = len(ld_scripts)
    if script_count == 0:
        return PageStructuredDataFinding(
            url=url,
            script_count=0,
            status="missing_jsonld",
        )

    valid_json_count = 0
    invalid_json_count = 0
    detected_types: list[str] = []
    invalid_errors: list[str] = []

    for idx, script in enumerate(ld_scripts, start=1):
        raw_text = (script.string or script.get_text() or "").strip()
        if not raw_text:
            invalid_json_count += 1
            invalid_errors.append(f"Script #{idx}: empty JSON-LD content")
            continue

        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            invalid_json_count += 1
            invalid_errors.append(f"Script #{idx}: invalid JSON ({exc.msg})")
            continue

        if not isinstance(parsed, (dict, list)):
            invalid_json_count += 1
            invalid_errors.append(
                f"Script #{idx}: JSON-LD root must be a JSON object or array"
            )
            continue

        valid_json_count += 1
        for schema_type in _extract_types_from_jsonld_node(parsed):
            if schema_type not in detected_types:
                detected_types.append(schema_type)

    has_qualifying = len(detected_types) > 0
    if has_qualifying:
        status: JsonLdPageStatus = "qualifying"
    elif valid_json_count > 0:
        status = "missing_type"
    else:
        status = "invalid_jsonld"

    return PageStructuredDataFinding(
        url=url,
        script_count=script_count,
        valid_json_count=valid_json_count,
        invalid_json_count=invalid_json_count,
        detected_types=detected_types,
        has_qualifying_schema=has_qualifying,
        status=status,
        invalid_errors=invalid_errors,
    )


def evaluate_structured_data_metric(
    pages_with_soups: list[tuple[CrawledPage, BeautifulSoup]],
) -> StructuredDataMetric:
    """Metric 5: Structured Data Coverage across evaluated HTML pages."""
    findings = [
        evaluate_structured_data_for_page(page.final_url, soup)
        for page, soup in pages_with_soups
    ]
    evaluated = len(findings)
    passing = sum(1 for item in findings if item.has_qualifying_schema)
    score = _round_pct(passing, evaluated)
    rating = rate_metric(
        score, STRUCTURED_DATA_GOOD_MIN, STRUCTURED_DATA_NEEDS_WORK_MIN
    )

    return StructuredDataMetric(
        evaluated_pages=evaluated,
        passing_pages=passing,
        score=score,
        rating=rating,
        pages_with_qualifying_jsonld=[
            item.url for item in findings if item.has_qualifying_schema
        ],
        pages_without_jsonld=[
            item.url for item in findings if item.script_count == 0
        ],
        pages_with_invalid_jsonld=[
            item.url for item in findings if item.invalid_json_count > 0
        ],
        pages_with_jsonld_without_type=[
            item.url
            for item in findings
            if item.valid_json_count > 0 and not item.has_qualifying_schema
        ],
        pages=findings,
    )


def evaluate_metrics(crawl_result: CrawlResult) -> MetricsResult:
    """Compute all five deterministic SEO metrics from a completed CrawlResult."""
    html_pages = _get_successfully_crawled_html_pages(crawl_result)
    pages_with_soups = [
        (page, BeautifulSoup(page.html or "", "html.parser")) for page in html_pages
    ]

    return MetricsResult(
        evaluated_html_pages=len(html_pages),
        title_meta=evaluate_title_meta_metric(pages_with_soups),
        broken_links=evaluate_broken_links_metric(crawl_result),
        indexability=evaluate_indexability_metric(html_pages),
        h1_structure=evaluate_h1_metric(pages_with_soups),
        structured_data=evaluate_structured_data_metric(pages_with_soups),
    )
