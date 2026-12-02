"""Offline unit tests for deterministic overall SEO scoring and qualification."""

from pathlib import Path

from bs4 import BeautifulSoup
import pytest

from app.crawler import extract_and_validate_canonical, extract_robots_directives
from app.metrics import evaluate_metrics
from app.models import (
    BrokenLinksMetric,
    CrawledPage,
    CrawlResult,
    H1Metric,
    IndexabilityMetric,
    InternalLinkOccurrence,
    MetricsResult,
    StructuredDataMetric,
    TitleMetaMetric,
)
from app.scoring import calculate_overall_score

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _make_crawl_result(
    *,
    pages_failed: int = 0,
    reached_max_pages: bool = False,
    unchecked_links_count: int = 0,
    disallowed_links_count: int = 0,
    is_complete: bool = True,
) -> CrawlResult:
    return CrawlResult(
        target_url="https://example.test/",
        normalized_target_url="https://example.test/",
        allowed_host="example.test",
        max_pages=25,
        pages_fetched=2,
        pages_succeeded=2,
        pages_failed=pages_failed,
        reached_max_pages=reached_max_pages,
        unchecked_links_count=unchecked_links_count,
        disallowed_links_count=disallowed_links_count,
        is_complete=is_complete,
    )


def _make_metrics(
    *,
    t: float | None = 80.0,
    l: float | None = 90.0,
    i: float | None = 95.0,
    h: float | None = 100.0,
    d: float | None = 70.0,
    http_error_occurrences: int = 1,
    checked_occurrences: int = 10,
    unchecked_occurrences: int = 0,
    disallowed_occurrences: int = 0,
) -> MetricsResult:
    if l is None:
        checked_occurrences = 0
        http_error_occurrences = 0
        mandatory_status = "na"
        mandatory_pass = True
        coverage = 0.0 if (unchecked_occurrences + disallowed_occurrences) > 0 else None
    else:
        mandatory_pass = http_error_occurrences == 0
        mandatory_status = "pass" if mandatory_pass else "fail"
        total = checked_occurrences + unchecked_occurrences + disallowed_occurrences
        coverage = round(100.0 * checked_occurrences / total, 2) if total > 0 else None

    return MetricsResult(
        evaluated_html_pages=0 if t is None else 2,
        title_meta=TitleMetaMetric(
            evaluated_pages=0 if t is None else 2,
            score=t,
        ),
        broken_links=BrokenLinksMetric(
            total_occurrences=checked_occurrences + unchecked_occurrences + disallowed_occurrences,
            checked_occurrences=checked_occurrences,
            http_error_occurrences=http_error_occurrences,
            confirmed_broken_occurrences=http_error_occurrences,
            unchecked_occurrences=unchecked_occurrences,
            disallowed_by_robots_occurrences=disallowed_occurrences,
            link_check_coverage_pct=coverage,
            mandatory_pass=mandatory_pass,
            mandatory_status=mandatory_status,  # type: ignore[arg-type]
            score=l,
        ),
        indexability=IndexabilityMetric(
            evaluated_pages=0 if i is None else 2,
            score=i,
        ),
        h1_structure=H1Metric(
            evaluated_pages=0 if h is None else 2,
            score=h,
        ),
        structured_data=StructuredDataMetric(
            evaluated_pages=0 if d is None else 2,
            score=d,
        ),
    )


def test_all_five_metrics_available_and_exact_score() -> None:
    crawl = _make_crawl_result()
    metrics = _make_metrics(
        t=80.0,
        l=90.0,
        i=95.0,
        h=100.0,
        d=70.0,
        http_error_occurrences=1,
        checked_occurrences=10,
    )
    result = calculate_overall_score(crawl, metrics)

    # 0.25*80 + 0.25*90 + 0.20*95 + 0.15*100 + 0.15*70 = 87.0
    assert result.score_status == "available"
    assert result.overall_score == 87.0
    assert result.score_coverage_pct == 100.0
    assert result.score_qualification == "complete"
    assert result.is_provisional is False
    assert len(result.breakdown) == 5
    assert all(item.included for item in result.breakdown)
    assert sum(item.effective_weight for item in result.breakdown) == pytest.approx(1.0)


def test_one_metric_na_renormalizes_weights_and_rounds_to_one_decimal() -> None:
    crawl = _make_crawl_result()
    # Broken links is N/A (weight 0.25 excluded -> remaining weight 0.75)
    # (0.25*80 + 0.20*100 + 0.15*80 + 0.15*60) / 0.75 = (20 + 20 + 12 + 9) / 0.75 = 61 / 0.75 = 81.333... -> 81.3
    metrics = _make_metrics(t=80.0, l=None, i=100.0, h=80.0, d=60.0)
    result = calculate_overall_score(crawl, metrics)

    assert result.score_status == "available"
    assert result.overall_score == 81.3
    assert result.score_coverage_pct == 75.0
    assert result.mandatory_broken_link_status == "na"
    assert result.score_qualification == "provisional"
    assert result.is_provisional is True

    by_key = {item.metric_key: item for item in result.breakdown}
    assert by_key["broken_links"].included is False
    assert by_key["broken_links"].effective_weight == 0.0
    assert by_key["broken_links"].exclusion_reason is not None
    assert by_key["title_meta"].effective_weight == pytest.approx(0.25 / 0.75, abs=1e-4)
    assert by_key["indexability"].effective_weight == pytest.approx(0.20 / 0.75, abs=1e-4)
    assert by_key["h1_structure"].effective_weight == pytest.approx(0.15 / 0.75, abs=1e-4)
    assert by_key["structured_data"].effective_weight == pytest.approx(0.15 / 0.75, abs=1e-4)


def test_multiple_metrics_na_renormalizes_weights() -> None:
    crawl = _make_crawl_result()
    # Only Broken Links (0.25) and Structured Data (0.15) available -> weight sum = 0.40
    # (0.25*100 + 0.15*50) / 0.40 = 32.5 / 0.40 = 81.25 -> round(81.25, 1) == 81.2
    # Wait: test a non-halfway value too: (0.25*88 + 0.15*63) / 0.40 = (22 + 9.45) / 0.40 = 31.45 / 0.40 = 78.625 -> 78.6
    metrics = _make_metrics(
        t=None,
        l=88.0,
        i=None,
        h=None,
        d=63.0,
        http_error_occurrences=3,
        checked_occurrences=25,
    )
    result = calculate_overall_score(crawl, metrics)

    assert result.score_status == "available"
    assert result.overall_score == 78.6
    assert result.score_coverage_pct == 40.0
    by_key = {item.metric_key: item for item in result.breakdown}
    assert by_key["broken_links"].effective_weight == pytest.approx(0.625)
    assert by_key["structured_data"].effective_weight == pytest.approx(0.375)
    assert all(not by_key[k].included for k in ("title_meta", "indexability", "h1_structure"))


def test_all_metrics_na_returns_na_score() -> None:
    crawl = _make_crawl_result(pages_failed=1, is_complete=False)
    metrics = _make_metrics(t=None, l=None, i=None, h=None, d=None)
    result = calculate_overall_score(crawl, metrics)

    assert result.score_status == "na"
    assert result.overall_score is None
    assert result.score_qualification == "na"
    assert result.is_provisional is False
    assert result.score_coverage_pct == 0.0
    assert result.mandatory_broken_link_status == "na"
    assert all(not item.included for item in result.breakdown)


def test_mandatory_broken_link_failure_not_hidden_by_high_overall_score() -> None:
    crawl = _make_crawl_result()
    # 0.25*100 + 0.25*90 + 0.20*100 + 0.15*100 + 0.15*100 = 97.5
    metrics = _make_metrics(
        t=100.0,
        l=90.0,
        i=100.0,
        h=100.0,
        d=100.0,
        http_error_occurrences=1,
        checked_occurrences=10,
    )
    result = calculate_overall_score(crawl, metrics)

    assert result.overall_score == 97.5
    assert result.score_qualification == "complete"
    assert result.mandatory_broken_link_pass is False
    assert result.mandatory_broken_link_status == "fail"
    assert result.http_error_occurrences == 1


def test_qualification_provisional_conditions_without_numeric_penalty() -> None:
    base_metrics = _make_metrics(
        t=80.0,
        l=100.0,
        i=95.0,
        h=100.0,
        d=70.0,
        http_error_occurrences=0,
        checked_occurrences=10,
    )
    # Baseline complete crawl: 0.25*80 + 0.25*100 + 0.20*95 + 0.15*100 + 0.15*70 = 89.5
    complete_res = calculate_overall_score(_make_crawl_result(), base_metrics)
    assert complete_res.overall_score == 89.5
    assert complete_res.score_qualification == "complete"
    assert complete_res.is_provisional is False
    assert complete_res.mandatory_broken_link_pass is True
    assert complete_res.mandatory_broken_link_status == "pass"

    # Incomplete crawl (failed page) -> provisional, same numeric score
    incomplete_res = calculate_overall_score(
        _make_crawl_result(pages_failed=1, is_complete=False),
        base_metrics,
    )
    assert incomplete_res.overall_score == 89.5
    assert incomplete_res.score_qualification == "provisional"
    assert incomplete_res.is_provisional is True

    # Reached page limit -> provisional, same numeric score
    max_pages_res = calculate_overall_score(
        _make_crawl_result(reached_max_pages=True),
        base_metrics,
    )
    assert max_pages_res.overall_score == 89.5
    assert max_pages_res.score_qualification == "provisional"
    assert any("max_pages=25" in r for r in max_pages_res.provisional_reasons)

    # Link coverage < 100% due to unchecked links -> provisional, same numeric score
    unchecked_metrics = _make_metrics(
        t=80.0,
        l=100.0,
        i=95.0,
        h=100.0,
        d=70.0,
        http_error_occurrences=0,
        checked_occurrences=8,
        unchecked_occurrences=2,
    )
    unchecked_res = calculate_overall_score(
        _make_crawl_result(unchecked_links_count=2, is_complete=False),
        unchecked_metrics,
    )
    assert unchecked_res.overall_score == 89.5
    assert unchecked_res.score_qualification == "provisional"
    assert any("80.0%" in r for r in unchecked_res.provisional_reasons)

    # Link coverage < 100% due to robots.txt disallow -> provisional, same numeric score
    robots_metrics = _make_metrics(
        t=80.0,
        l=100.0,
        i=95.0,
        h=100.0,
        d=70.0,
        http_error_occurrences=0,
        checked_occurrences=9,
        disallowed_occurrences=1,
    )
    robots_res = calculate_overall_score(
        _make_crawl_result(disallowed_links_count=1, is_complete=True),
        robots_metrics,
    )
    assert robots_res.overall_score == 89.5
    assert robots_res.score_qualification == "provisional"
    assert any("robots.txt" in r for r in robots_res.provisional_reasons)


def test_scoring_end_to_end_from_local_fixtures() -> None:
    html = (FIXTURES_DIR / "seo_valid_graph.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    meta_robots, has_noindex = extract_robots_directives(soup)
    canonical = extract_and_validate_canonical(soup, "https://example.test/valid-graph")

    page = CrawledPage(
        requested_url="https://example.test/valid-graph",
        final_url="https://example.test/valid-graph",
        status_code=200,
        content_type="text/html; charset=utf-8",
        is_html=True,
        html=html,
        meta_robots=meta_robots,
        has_noindex=has_noindex,
        canonical=canonical,
    )
    crawl = CrawlResult(
        target_url="https://example.test/valid-graph",
        normalized_target_url="https://example.test/valid-graph",
        allowed_host="example.test",
        max_pages=25,
        pages_fetched=1,
        pages_succeeded=1,
        pages=[page],
        internal_link_occurrences=[
            InternalLinkOccurrence(
                source_url="https://example.test/valid-graph",
                destination_url="https://example.test/pricing",
                status_code=200,
                classification="ok",
                is_http_error=False,
            )
        ],
        unique_links_checked=1,
        is_complete=True,
    )

    metrics = evaluate_metrics(crawl)
    score = calculate_overall_score(crawl, metrics)
    assert score.overall_score == 100.0
    assert score.score_qualification == "complete"
    assert score.mandatory_broken_link_pass is True
    assert score.mandatory_broken_link_status == "pass"
