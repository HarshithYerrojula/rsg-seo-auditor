"""Offline unit and integration tests for the FastAPI SEO audit backend."""

from pathlib import Path

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import pytest
import requests

from app.api import app, get_crawler, get_recommender
from app.crawler import DNSResolutionError, extract_and_validate_canonical, extract_robots_directives
from app.models import (
    CrawledPage,
    CrawlResult,
    InternalLinkOccurrence,
    RecommendationItem,
    RecommendationsResult,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _build_fixture_crawl_result(target_url: str, max_pages: int) -> CrawlResult:
    html_valid = (FIXTURES_DIR / "seo_valid_graph.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html_valid, "html.parser")
    meta_robots, has_noindex = extract_robots_directives(soup)
    canonical = extract_and_validate_canonical(soup, "https://example.test/valid-graph")

    page = CrawledPage(
        requested_url=target_url,
        final_url="https://example.test/valid-graph",
        status_code=200,
        content_type="text/html; charset=utf-8",
        is_html=True,
        html=html_valid,
        meta_robots=meta_robots,
        has_noindex=has_noindex,
        canonical=canonical,
        internal_links=["https://example.test/missing"],
    )
    return CrawlResult(
        target_url=target_url,
        normalized_target_url=target_url,
        allowed_host="example.test",
        max_pages=max_pages,
        pages_fetched=1,
        pages_succeeded=1,
        pages_failed=0,
        reached_max_pages=False,
        robots_txt_status="found",
        pages=[page],
        internal_link_occurrences=[
            InternalLinkOccurrence(
                source_url="https://example.test/valid-graph",
                destination_url="https://example.test/missing",
                status_code=404,
                classification="broken",
                is_http_error=True,
                error_reason="HTTP 404: observed HTTP error status",
            )
        ],
        unique_links_checked=1,
        disallowed_links_count=0,
        unchecked_links_count=0,
        is_complete=True,
    )


def test_health_endpoint() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_audit_endpoint_success_with_mocked_crawler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    captured_args: dict[str, object] = {}

    def fake_crawler(*, target_url: str, max_pages: int) -> CrawlResult:
        captured_args["target_url"] = target_url
        captured_args["max_pages"] = max_pages
        return _build_fixture_crawl_result(target_url, max_pages)

    app.dependency_overrides[get_crawler] = lambda: fake_crawler
    try:
        client = TestClient(app)
        response = client.post(
            "/audit",
            json={"url": "HTTPS://Example.TEST/valid-graph#top", "max_pages": 10},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert captured_args == {
        "target_url": "https://example.test/valid-graph",
        "max_pages": 10,
    }

    body = response.json()
    assert body["allowed_host"] == "example.test"
    assert body["crawl_summary"]["max_pages"] == 10
    assert body["crawl_summary"]["pages_fetched"] == 1
    assert body["crawl_summary"]["is_complete"] is True

    # Raw HTML must not be leaked in API page summaries.
    assert len(body["pages"]) == 1
    assert "html" not in body["pages"][0]
    assert body["pages"][0]["internal_links_count"] == 1

    # Metrics and deterministic score breakdown:
    # T=100, L=0 (1 broken out of 1 checked), I=100, H=100, D=100 -> overall = 75.0
    assert body["metrics"]["title_meta"]["score"] == 100.0
    assert body["metrics"]["broken_links"]["score"] == 0.0
    assert body["metrics"]["broken_links"]["http_error_occurrences"] == 1
    assert body["score"]["overall_score"] == 75.0
    assert body["score"]["score_status"] == "available"
    assert body["score"]["score_qualification"] == "complete"
    assert body["score"]["mandatory_broken_link_pass"] is False
    assert body["score"]["mandatory_broken_link_status"] == "fail"
    assert len(body["score"]["breakdown"]) == 5
    assert body["recommendations"]["status"] == "skipped_missing_api_key"
    assert body["recommendations"]["recommendations"] == []


def test_audit_endpoint_includes_recommendations_and_survives_llm_failure() -> None:
    def fake_crawler(*, target_url: str, max_pages: int) -> CrawlResult:
        return _build_fixture_crawl_result(target_url, max_pages)

    def fake_recommender(*_: object) -> RecommendationsResult:
        return RecommendationsResult(
            status="available",
            summary="Resolve the 404 link on the homepage.",
            recommendations=[
                RecommendationItem(
                    issue="Broken internal link to /missing",
                    why_it_matters="Broken links hurt user trust and crawl efficiency.",
                    recommended_action="Update or remove the broken link on the homepage.",
                    priority="high",
                    related_metric="broken_links",
                    evidence_urls=["https://example.test/valid-graph", "https://example.test/missing"],
                )
            ],
            model="gpt-4o-mini",
        )

    app.dependency_overrides[get_crawler] = lambda: fake_crawler
    app.dependency_overrides[get_recommender] = lambda: fake_recommender
    try:
        client = TestClient(app)
        resp = client.post("/audit", json={"url": "https://example.test/valid-graph"})
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    data = resp.json()
    assert data["score"]["overall_score"] == 75.0
    assert data["recommendations"]["status"] == "available"
    assert len(data["recommendations"]["recommendations"]) == 1

    def crashing_recommender(*_: object) -> RecommendationsResult:
        raise RuntimeError("Simulated LLM outage")

    app.dependency_overrides[get_crawler] = lambda: fake_crawler
    app.dependency_overrides[get_recommender] = lambda: crashing_recommender
    try:
        client = TestClient(app)
        resp_fail = client.post("/audit", json={"url": "https://example.test/valid-graph"})
    finally:
        app.dependency_overrides.clear()

    assert resp_fail.status_code == 200
    fail_data = resp_fail.json()
    assert fail_data["score"]["overall_score"] == 75.0
    assert fail_data["recommendations"]["status"] == "failed_llm_request"
    assert fail_data["recommendations"]["recommendations"] == []


def test_audit_endpoint_rejects_invalid_inputs_with_422() -> None:
    client = TestClient(app)

    invalid_payloads = [
        {},
        {"url": ""},
        {"url": "not-a-url"},
        {"url": "ftp://example.com/file"},
        {"url": "file:///etc/passwd"},
        {"url": "https://user:pass@example.com/"},
        {"url": "https://example.com/", "max_pages": 0},
        {"url": "https://example.com/", "max_pages": 101},
        {"url": "https://example.com/", "max_pages": "abc"},
    ]
    for payload in invalid_payloads:
        resp = client.post("/audit", json=payload)
        assert resp.status_code == 422, f"Expected 422 for payload {payload}, got {resp.status_code}"

    # Malformed JSON body must also return 422, never 500.
    malformed = client.post(
        "/audit",
        content="{not valid json",
        headers={"Content-Type": "application/json"},
    )
    assert malformed.status_code == 422


def test_audit_endpoint_preserves_ssrf_protection() -> None:
    # Uses the real crawler dependency (no override) to prove localhost/private IPs are blocked.
    client = TestClient(app)

    for ssrf_url in ["http://127.0.0.1/", "http://localhost/admin", "http://169.254.169.254/"]:
        resp = client.post("/audit", json={"url": ssrf_url, "max_pages": 5})
        assert resp.status_code == 400
        data = resp.json()
        assert data["error"] == "blocked_url"
        assert "Traceback" not in resp.text


def test_audit_endpoint_handles_crawler_failures_without_stack_traces() -> None:
    def failing_dns(*, target_url: str, max_pages: int) -> CrawlResult:
        raise DNSResolutionError(f"Could not resolve '{target_url}'")

    app.dependency_overrides[get_crawler] = lambda: failing_dns
    try:
        client = TestClient(app)
        resp_dns = client.post("/audit", json={"url": "https://example.test/"})
    finally:
        app.dependency_overrides.clear()

    assert resp_dns.status_code == 502
    assert resp_dns.json()["error"] == "dns_resolution_failed"
    assert "Traceback" not in resp_dns.text

    def failing_network(*, target_url: str, max_pages: int) -> CrawlResult:
        raise requests.ReadTimeout("timed out")

    app.dependency_overrides[get_crawler] = lambda: failing_network
    try:
        client = TestClient(app)
        resp_net = client.post("/audit", json={"url": "https://example.test/"})
    finally:
        app.dependency_overrides.clear()

    assert resp_net.status_code == 502
    assert resp_net.json()["error"] == "crawl_network_error"
    assert "Traceback" not in resp_net.text

    def unexpected_crash(*, target_url: str, max_pages: int) -> CrawlResult:
        raise RuntimeError("secret internal path /var/private")

    app.dependency_overrides[get_crawler] = lambda: unexpected_crash
    try:
        client = TestClient(app, raise_server_exceptions=False)
        resp_500 = client.post("/audit", json={"url": "https://example.test/"})
    finally:
        app.dependency_overrides.clear()

    assert resp_500.status_code == 500
    assert resp_500.json() == {
        "error": "internal_server_error",
        "detail": "An unexpected error occurred while processing the request.",
    }
    assert "secret internal path" not in resp_500.text
    assert "Traceback" not in resp_500.text
