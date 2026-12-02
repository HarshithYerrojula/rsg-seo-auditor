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
    unique_links_checked: int = 0
    disallowed_links_count: int = 0
    unchecked_links_count: int = 0
    errors: list[CrawlError] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    is_complete: bool = True
