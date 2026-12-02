"""Orchestration service connecting crawler, deterministic metrics, and scoring."""

from typing import Callable

from app.crawler import DEFAULT_MAX_PAGES, crawl_website
from app.metrics import evaluate_metrics
from app.models import (
    AuditResponse,
    CrawlResult,
    CrawlSummary,
    CrawledPageSummary,
)
from app.scoring import calculate_overall_score

CrawlerFn = Callable[..., CrawlResult]


def build_audit_response(crawl_result: CrawlResult) -> AuditResponse:
    """Compute metrics and overall score from a CrawlResult and build AuditResponse."""
    metrics = evaluate_metrics(crawl_result)
    score = calculate_overall_score(crawl_result, metrics)

    crawl_summary = CrawlSummary(
        target_url=crawl_result.target_url,
        normalized_target_url=crawl_result.normalized_target_url,
        allowed_host=crawl_result.allowed_host,
        max_pages=crawl_result.max_pages,
        pages_fetched=crawl_result.pages_fetched,
        pages_succeeded=crawl_result.pages_succeeded,
        pages_failed=crawl_result.pages_failed,
        reached_max_pages=crawl_result.reached_max_pages,
        robots_txt_status=crawl_result.robots_txt_status,
        unique_links_checked=crawl_result.unique_links_checked,
        disallowed_links_count=crawl_result.disallowed_links_count,
        unchecked_links_count=crawl_result.unchecked_links_count,
        is_complete=crawl_result.is_complete,
        errors=crawl_result.errors,
        warnings=crawl_result.warnings,
    )

    page_summaries = [
        CrawledPageSummary(
            requested_url=page.requested_url,
            final_url=page.final_url,
            redirect_chain=page.redirect_chain,
            status_code=page.status_code,
            content_type=page.content_type,
            is_html=page.is_html,
            x_robots_tag=page.x_robots_tag,
            meta_robots=page.meta_robots,
            has_noindex=page.has_noindex,
            canonical=page.canonical,
            internal_links_count=len(page.internal_links),
        )
        for page in crawl_result.pages
    ]

    return AuditResponse(
        target_url=crawl_result.target_url,
        normalized_target_url=crawl_result.normalized_target_url,
        allowed_host=crawl_result.allowed_host,
        crawl_summary=crawl_summary,
        pages=page_summaries,
        metrics=metrics,
        score=score,
    )


def run_seo_audit(
    url: str,
    max_pages: int = DEFAULT_MAX_PAGES,
    crawler_fn: CrawlerFn = crawl_website,
) -> AuditResponse:
    """Run the full deterministic crawler -> metrics -> scoring pipeline."""
    crawl_result = crawler_fn(target_url=url, max_pages=max_pages)
    return build_audit_response(crawl_result)
