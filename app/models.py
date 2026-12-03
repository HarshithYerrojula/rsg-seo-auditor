"""Pydantic data models for crawling, SEO findings, and audit results."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


LinkClassification = Literal[
    "ok",
    "broken",
    "restricted_or_rate_limited",
    "disallowed_by_robots",
    "unchecked",
]


class CanonicalInfo(BaseModel):
    """Canonical tag extraction and validation result for a crawled page."""

    count: int = 0
    raw_hrefs: list[str] = Field(default_factory=list)
    resolved_url: Optional[str] = None
    is_valid: bool = False
    issue: Optional[str] = None


class CrawledPage(BaseModel):
    """Structured representation of a single fetched URL during a crawl."""

    requested_url: str
    final_url: str
    redirect_chain: list[str] = Field(default_factory=list)
    status_code: int
    content_type: str = ""
    is_html: bool = False
    html: Optional[str] = None
    x_robots_tag: Optional[str] = None
    meta_robots: list[str] = Field(default_factory=list)
    has_noindex: bool = False
    canonical: CanonicalInfo = Field(default_factory=CanonicalInfo)
    internal_links: list[str] = Field(default_factory=list)


class InternalLinkOccurrence(BaseModel):
    """A single (source_page -> destination_url) internal link observation."""

    source_url: str
    destination_url: str
    final_url: Optional[str] = None
    status_code: Optional[int] = None
    classification: LinkClassification
    is_http_error: bool = False
    error_reason: Optional[str] = None


class CrawlError(BaseModel):
    """Non-fatal error recorded while crawling or checking a URL."""

    url: str
    scope: Literal["page", "link"] = "page"
    error_type: str
    message: str


class CrawlResult(BaseModel):
    """Complete output of a bounded website crawl and internal link check."""

    target_url: str
    normalized_target_url: str
    allowed_host: str
    max_pages: int
    pages_fetched: int = 0
    pages_succeeded: int = 0
    pages_failed: int = 0
    reached_max_pages: bool = False
    robots_txt_status: str = "not_checked"
    pages: list[CrawledPage] = Field(default_factory=list)
    internal_link_occurrences: list[InternalLinkOccurrence] = Field(default_factory=list)
    unique_destinations_discovered: int = 0
    unique_links_checked: int = 0
    disallowed_links_count: int = 0
    unchecked_links_count: int = 0
    errors: list[CrawlError] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    is_complete: bool = True


MetricRating = Literal["good", "needs_work", "poor", "na"]
MandatoryStatus = Literal["pass", "fail", "na"]
JsonLdPageStatus = Literal[
    "qualifying",
    "missing_jsonld",
    "invalid_jsonld",
    "missing_type",
]


class PageTitleMetaFinding(BaseModel):
    """Per-page title and meta description evaluation."""

    url: str
    title: Optional[str] = None
    title_length: int = 0
    title_present: bool = False
    title_passes: bool = False
    meta_description: Optional[str] = None
    meta_description_length: int = 0
    meta_description_present: bool = False
    meta_description_passes: bool = False


class TitleMetaMetric(BaseModel):
    """Metric 1: Title and Meta Description."""

    evaluated_pages: int = 0
    title_passing_pages: int = 0
    meta_description_passing_pages: int = 0
    title_pass_rate: Optional[float] = None
    meta_description_pass_rate: Optional[float] = None
    score: Optional[float] = None
    pages: list[PageTitleMetaFinding] = Field(default_factory=list)


class BrokenLinkReportItem(BaseModel):
    """Observed internal HTTP 4xx/5xx link occurrence."""

    source_url: str
    target_url: str
    final_url: Optional[str] = None
    status_code: int
    classification: LinkClassification
    note: Optional[str] = None


class BrokenLinksMetric(BaseModel):
    """Metric 2: Broken Internal Links."""

    total_occurrences: int = 0
    checked_occurrences: int = 0
    unique_destinations: int = 0
    unique_checked_destinations: int = 0
    http_error_occurrences: int = 0
    confirmed_broken_occurrences: int = 0
    restricted_or_rate_limited_occurrences: int = 0
    unchecked_occurrences: int = 0
    disallowed_by_robots_occurrences: int = 0
    link_check_coverage_pct: Optional[float] = None
    mandatory_pass: bool = True
    mandatory_status: MandatoryStatus = "na"
    score: Optional[float] = None
    broken_links: list[BrokenLinkReportItem] = Field(default_factory=list)


class PageIndexabilityFinding(BaseModel):
    """Per-page indexability and canonical hygiene evaluation."""

    url: str
    status_code: int
    has_noindex: bool = False
    meta_robots: list[str] = Field(default_factory=list)
    x_robots_tag: Optional[str] = None
    canonical_count: int = 0
    canonical_url: Optional[str] = None
    canonical_valid: bool = False
    passes: bool = False
    failure_reasons: list[str] = Field(default_factory=list)


class IndexabilityMetric(BaseModel):
    """Metric 3: Indexability and Canonical Hygiene."""

    evaluated_pages: int = 0
    passing_pages: int = 0
    score: Optional[float] = None
    rating: MetricRating = "na"
    pages: list[PageIndexabilityFinding] = Field(default_factory=list)
    failing_pages: list[PageIndexabilityFinding] = Field(default_factory=list)


class PageH1Finding(BaseModel):
    """Per-page H1 heading structure evaluation."""

    url: str
    h1_count: int = 0
    non_empty_h1_count: int = 0
    h1_texts: list[str] = Field(default_factory=list)
    passes: bool = False
    issue: Optional[str] = None


class H1Metric(BaseModel):
    """Metric 4: H1 Heading Structure."""

    evaluated_pages: int = 0
    passing_pages: int = 0
    score: Optional[float] = None
    rating: MetricRating = "na"
    pages: list[PageH1Finding] = Field(default_factory=list)
    failing_pages: list[PageH1Finding] = Field(default_factory=list)


class PageStructuredDataFinding(BaseModel):
    """Per-page JSON-LD structured data evaluation."""

    url: str
    script_count: int = 0
    valid_json_count: int = 0
    invalid_json_count: int = 0
    detected_types: list[str] = Field(default_factory=list)
    has_qualifying_schema: bool = False
    status: JsonLdPageStatus = "missing_jsonld"
    invalid_errors: list[str] = Field(default_factory=list)


class StructuredDataMetric(BaseModel):
    """Metric 5: Structured Data Coverage (JSON-LD)."""

    evaluated_pages: int = 0
    passing_pages: int = 0
    score: Optional[float] = None
    rating: MetricRating = "na"
    pages_with_qualifying_jsonld: list[str] = Field(default_factory=list)
    pages_without_jsonld: list[str] = Field(default_factory=list)
    pages_with_invalid_jsonld: list[str] = Field(default_factory=list)
    pages_with_jsonld_without_type: list[str] = Field(default_factory=list)
    pages: list[PageStructuredDataFinding] = Field(default_factory=list)


class MetricsResult(BaseModel):
    """Combined deterministic output for all five approved SEO metrics."""

    evaluated_html_pages: int = 0
    title_meta: TitleMetaMetric
    broken_links: BrokenLinksMetric
    indexability: IndexabilityMetric
    h1_structure: H1Metric
    structured_data: StructuredDataMetric


ScoreStatus = Literal["available", "na"]
ScoreQualification = Literal["complete", "provisional", "na"]


class MetricScoreBreakdown(BaseModel):
    """Transparent contribution of a single SEO metric to the overall score."""

    metric_key: str
    metric_name: str
    score: Optional[float] = None
    original_weight: float
    effective_weight: float = 0.0
    included: bool = False
    exclusion_reason: Optional[str] = None
    weighted_contribution: Optional[float] = None


class ScoreResult(BaseModel):
    """Deterministic overall SEO score, weight breakdown, and qualification."""

    overall_score: Optional[float] = None
    score_status: ScoreStatus = "na"
    score_qualification: ScoreQualification = "na"
    is_provisional: bool = False
    provisional_reasons: list[str] = Field(default_factory=list)
    score_coverage_pct: float = 0.0
    mandatory_broken_link_pass: bool = True
    mandatory_broken_link_status: MandatoryStatus = "na"
    http_error_occurrences: int = 0
    confirmed_broken_occurrences: int = 0
    restricted_or_rate_limited_occurrences: int = 0
    breakdown: list[MetricScoreBreakdown] = Field(default_factory=list)


class CrawledPageSummary(BaseModel):
    """Lightweight per-page crawl metadata without raw HTML payload."""

    requested_url: str
    final_url: str
    redirect_chain: list[str] = Field(default_factory=list)
    status_code: int
    content_type: str = ""
    is_html: bool = False
    x_robots_tag: Optional[str] = None
    meta_robots: list[str] = Field(default_factory=list)
    has_noindex: bool = False
    canonical: CanonicalInfo = Field(default_factory=CanonicalInfo)
    internal_links_count: int = 0


class CrawlSummary(BaseModel):
    """Crawl execution, coverage, and diagnostic summary for API responses."""

    target_url: str
    normalized_target_url: str
    allowed_host: str
    max_pages: int
    pages_fetched: int = 0
    pages_succeeded: int = 0
    pages_failed: int = 0
    reached_max_pages: bool = False
    robots_txt_status: str = "not_checked"
    unique_destinations_discovered: int = 0
    unique_links_checked: int = 0
    disallowed_links_count: int = 0
    unchecked_links_count: int = 0
    is_complete: bool = True
    errors: list[CrawlError] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AuditResponse(BaseModel):
    """Complete structured JSON response returned by POST /audit."""

    target_url: str
    normalized_target_url: str
    allowed_host: str
    crawl_summary: CrawlSummary
    pages: list[CrawledPageSummary] = Field(default_factory=list)
    metrics: MetricsResult
    score: ScoreResult
    recommendations: Optional["RecommendationsResult"] = None


RecommendationPriority = Literal["high", "medium", "low"]
RelatedMetric = Literal[
    "title_meta",
    "broken_links",
    "indexability",
    "h1_structure",
    "structured_data",
]
RecommendationStatus = Literal[
    "available",
    "skipped_missing_api_key",
    "skipped_no_metrics",
    "skipped_no_issues",
    "failed_llm_request",
    "failed_invalid_output",
]


class RecommendationItem(BaseModel):
    """Single actionable SEO recommendation grounded in deterministic audit evidence."""

    issue: str = Field(..., min_length=1)
    why_it_matters: str = Field(..., min_length=1)
    recommended_action: str = Field(..., min_length=1)
    priority: RecommendationPriority
    related_metric: RelatedMetric
    evidence_urls: list[str] = Field(default_factory=list)


class RecommendationsResult(BaseModel):
    """Structured LLM advisory output or explicit fallback status."""

    status: RecommendationStatus
    summary: Optional[str] = None
    recommendations: list[RecommendationItem] = Field(default_factory=list)
    rejected_count: int = 0
    model: Optional[str] = None
    error: Optional[str] = None


AuditResponse.model_rebuild()
