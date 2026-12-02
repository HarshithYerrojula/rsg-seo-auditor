"""Deterministic overall SEO scoring with N/A weight renormalization."""

from typing import Optional

from app.models import (
    CrawlResult,
    MetricScoreBreakdown,
    MetricsResult,
    ScoreQualification,
    ScoreResult,
    ScoreStatus,
)

METRIC_WEIGHTS: tuple[tuple[str, str, float], ...] = (
    ("title_meta", "Title and Meta Description", 0.25),
    ("broken_links", "Broken Internal Links", 0.25),
    ("indexability", "Indexability and Canonical Hygiene", 0.20),
    ("h1_structure", "H1 Structure", 0.15),
    ("structured_data", "Structured Data / JSON-LD", 0.15),
)


def _exclusion_reason_for_metric(
    metric_key: str,
    metrics: MetricsResult,
) -> str:
    """Return a clear explanation for why a metric was N/A and excluded."""
    if metric_key == "broken_links":
        total = metrics.broken_links.total_occurrences
        if total == 0:
            return "No internal links were discovered on evaluated HTML pages."
        return (
            f"No internal links could be HTTP-checked "
            f"(0 of {total} occurrence(s) checked)."
        )
    return "No successfully crawled HTML pages were available to evaluate."


def _determine_score_qualification(
    score_status: ScoreStatus,
    score_coverage_pct: float,
    crawl_result: CrawlResult,
    metrics: MetricsResult,
) -> tuple[ScoreQualification, list[str]]:
    """Classify overall score confidence without altering the numeric score."""
    if score_status == "na":
        return "na", ["No metrics could be evaluated."]

    reasons: list[str] = []

    if crawl_result.pages_failed > 0:
        reasons.append(
            f"{crawl_result.pages_failed} page request(s) failed during crawl."
        )
    if crawl_result.reached_max_pages:
        reasons.append(
            f"Crawl stopped after reaching max_pages={crawl_result.max_pages}."
        )
    if metrics.broken_links.unchecked_occurrences > 0 or crawl_result.unchecked_links_count > 0:
        unchecked = max(
            metrics.broken_links.unchecked_occurrences,
            crawl_result.unchecked_links_count,
        )
        reasons.append(f"{unchecked} internal link occurrence(s) remained unchecked.")
    if (
        metrics.broken_links.disallowed_by_robots_occurrences > 0
        or crawl_result.disallowed_links_count > 0
    ):
        disallowed = max(
            metrics.broken_links.disallowed_by_robots_occurrences,
            crawl_result.disallowed_links_count,
        )
        reasons.append(
            f"{disallowed} internal link occurrence(s) were skipped due to robots.txt."
        )
    if (
        metrics.broken_links.link_check_coverage_pct is not None
        and metrics.broken_links.link_check_coverage_pct < 100.0
    ):
        reasons.append(
            f"Link-check coverage is {metrics.broken_links.link_check_coverage_pct}% (< 100%)."
        )
    if not crawl_result.is_complete and crawl_result.pages_failed == 0 and crawl_result.unchecked_links_count == 0:
        reasons.append("Crawler marked execution as incomplete.")
    if score_coverage_pct < 100.0:
        reasons.append(
            f"Score coverage is {score_coverage_pct}% because one or more metrics are N/A."
        )

    if reasons:
        return "provisional", reasons
    return "complete", []


def calculate_overall_score(
    crawl_result: CrawlResult,
    metrics: MetricsResult,
) -> ScoreResult:
    """Calculate the deterministic weighted SEO score (0–100, 1 decimal place)."""
    metric_scores: dict[str, Optional[float]] = {
        "title_meta": metrics.title_meta.score,
        "broken_links": metrics.broken_links.score,
        "indexability": metrics.indexability.score,
        "h1_structure": metrics.h1_structure.score,
        "structured_data": metrics.structured_data.score,
    }

    available_weight_sum = sum(
        weight
        for key, _, weight in METRIC_WEIGHTS
        if metric_scores[key] is not None
    )

    breakdown: list[MetricScoreBreakdown] = []
    weighted_numerator = 0.0

    for key, name, original_weight in METRIC_WEIGHTS:
        score = metric_scores[key]
        if score is None or available_weight_sum == 0.0:
            breakdown.append(
                MetricScoreBreakdown(
                    metric_key=key,
                    metric_name=name,
                    score=None,
                    original_weight=original_weight,
                    effective_weight=0.0,
                    included=False,
                    exclusion_reason=_exclusion_reason_for_metric(key, metrics),
                    weighted_contribution=None,
                )
            )
            continue

        exact_effective_weight = original_weight / available_weight_sum
        weighted_numerator += score * original_weight
        breakdown.append(
            MetricScoreBreakdown(
                metric_key=key,
                metric_name=name,
                score=score,
                original_weight=original_weight,
                effective_weight=round(exact_effective_weight, 4),
                included=True,
                exclusion_reason=None,
                weighted_contribution=round(score * exact_effective_weight, 2),
            )
        )

    if available_weight_sum == 0.0:
        overall_score: Optional[float] = None
        score_status: ScoreStatus = "na"
        score_coverage_pct = 0.0
    else:
        overall_score = round(weighted_numerator / available_weight_sum, 1)
        score_status = "available"
        score_coverage_pct = round(available_weight_sum * 100.0, 1)

    qualification, provisional_reasons = _determine_score_qualification(
        score_status=score_status,
        score_coverage_pct=score_coverage_pct,
        crawl_result=crawl_result,
        metrics=metrics,
    )

    return ScoreResult(
        overall_score=overall_score,
        score_status=score_status,
        score_qualification=qualification,
        is_provisional=(qualification == "provisional"),
        provisional_reasons=provisional_reasons,
        score_coverage_pct=score_coverage_pct,
        mandatory_broken_link_pass=metrics.broken_links.mandatory_pass,
        mandatory_broken_link_status=metrics.broken_links.mandatory_status,
        http_error_occurrences=metrics.broken_links.http_error_occurrences,
        confirmed_broken_occurrences=metrics.broken_links.confirmed_broken_occurrences,
        restricted_or_rate_limited_occurrences=(
            metrics.broken_links.restricted_or_rate_limited_occurrences
        ),
        breakdown=breakdown,
    )
