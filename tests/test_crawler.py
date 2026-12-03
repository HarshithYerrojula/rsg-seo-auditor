"""Offline tests for URL validation, SSRF checks, normalization, crawling, and link checking."""

from pathlib import Path
from typing import Any, Callable, Optional

from bs4 import BeautifulSoup
import pytest
import requests

from app.crawler import (
    BlockedURLError,
    URLValidationError,
    crawl_website,
    extract_and_validate_canonical,
    extract_robots_directives,
    normalize_url,
    validate_public_url,
    validate_seed_url,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _read_fixture(name: str) -> str:
    return (FIXTURES_DIR / name).read_text(encoding="utf-8")


def _public_dns(_: str) -> list[str]:
    return ["93.184.216.34"]


class _MockResponse:
    def __init__(
        self,
        status_code: int = 200,
        text: str = "",
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        self.status_code = status_code
        self.text = text
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _MockSession:
    def __init__(self, handler: Callable[[str], Any]) -> None:
        self.handler = handler
        self.headers: dict[str, str] = {}
        self.requested_urls: list[str] = []
        self.request_calls: list[tuple[str, bool]] = []
        self.responses: list[_MockResponse] = []

    def get(self, url: str, **kwargs: Any) -> Any:
        self.requested_urls.append(url)
        self.request_calls.append((url, bool(kwargs.get("stream", False))))
        result = self.handler(url)
        if isinstance(result, Exception):
            raise result
        if isinstance(result, _MockResponse):
            self.responses.append(result)
        return result

    def close(self) -> None:
        return None


def test_validate_seed_url_accepts_valid_and_rejects_invalid() -> None:
    assert validate_seed_url("  HTTPS://Example.COM:443/a/../b#top  ") == "https://example.com/b"
    assert validate_seed_url("http://example.com:80") == "http://example.com/"

    for bad in ["", "   ", "example.com", "ftp://example.com", "file:///etc/passwd", "https://u:p@example.com"]:
        with pytest.raises(URLValidationError):
            validate_seed_url(bad)


def test_normalize_url_handles_relative_fragments_and_non_http() -> None:
    base = "https://example.com/docs/intro/"
    assert normalize_url("../pricing#tier", base_url=base) == "https://example.com/docs/pricing"
    assert normalize_url("/about/", base_url=base) == "https://example.com/about/"
    assert normalize_url("mailto:hi@example.com", base_url=base) is None
    assert normalize_url("javascript:void(0)", base_url=base) is None


def test_ssrf_blocks_private_ips_and_private_dns_and_unsafe_redirects() -> None:
    for blocked in [
        "http://localhost/admin",
        "http://127.0.0.1:8000/",
        "http://10.0.0.5/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
    ]:
        with pytest.raises(BlockedURLError):
            validate_public_url(blocked, dns_resolver=_public_dns)

    with pytest.raises(BlockedURLError):
        validate_public_url("https://internal.example.test/", dns_resolver=lambda _: ["192.168.1.10"])

    # Redirect from public host to 127.0.0.1 must be blocked before following.
    def handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=404)
        if url == "https://example.test/":
            return _MockResponse(
                status_code=302,
                headers={"Location": "http://127.0.0.1/secret", "Content-Type": "text/html"},
            )
        raise AssertionError(f"Should never request blocked redirect target: {url}")

    session = _MockSession(handler)
    result = crawl_website(
        "https://example.test/",
        max_pages=5,
        delay_seconds=0.0,
        session=session,  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )
    assert result.pages_fetched == 0
    assert result.pages_failed == 1
    assert result.errors[0].error_type == "BlockedURLError"
    assert "http://127.0.0.1/secret" not in session.requested_urls


def test_ssrf_nat64_validates_embedded_ipv4_and_blocks_non_public_ips() -> None:
    # NAT64 embedding public IPv4 103.180.115.10 (64:ff9b::67b4:730a) should be allowed.
    validate_public_url(
        "https://nat64-public.example.test/",
        dns_resolver=lambda _: ["64:ff9b::67b4:730a"],
    )
    validate_public_url("https://[64:ff9b::67b4:730a]/", dns_resolver=_public_dns)

    # NAT64 embedding private, loopback, link-local, unspecified, or multicast IPv4 must be blocked.
    blocked_nat64 = [
        "64:ff9b::10.0.0.1",
        "64:ff9b::192.168.1.10",
        "64:ff9b::172.16.0.5",
        "64:ff9b::127.0.0.1",
        "64:ff9b::169.254.169.254",
        "64:ff9b::0.0.0.0",
        "64:ff9b::224.0.0.1",
    ]
    for addr in blocked_nat64:
        with pytest.raises(BlockedURLError):
            validate_public_url(
                "https://nat64-private.example.test/",
                dns_resolver=lambda _, ip=addr: [ip],
            )
        with pytest.raises(BlockedURLError):
            validate_public_url(f"https://[{addr}]/", dns_resolver=_public_dns)

    # Existing non-public IPv4 and IPv6 addresses must remain blocked.
    for non_public in [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "192.168.0.1",
        "::1",
        "fe80::1",
        "fd00::1",
        "::ffff:127.0.0.1",
    ]:
        with pytest.raises(BlockedURLError):
            validate_public_url(
                "https://blocked.example.test/",
                dns_resolver=lambda _, ip=non_public: [ip],
            )


def test_canonical_and_robots_directive_extraction() -> None:
    html_noindex = _read_fixture("noindex_multi_canonical.html")
    soup = BeautifulSoup(html_noindex, "html.parser")

    directives, has_noindex = extract_robots_directives(soup, x_robots_tag="googlebot: noindex")
    assert has_noindex is True
    assert "noindex" in directives
    assert "nofollow" in directives

    canonical_multi = extract_and_validate_canonical(soup, "https://example.test/draft")
    assert canonical_multi.count == 2
    assert canonical_multi.is_valid is False

    # Cross-domain canonical is valid when exactly one valid HTTP(S) canonical exists.
    cross_soup = BeautifulSoup(
        '<link rel="canonical" href="https://partner.example.org/original" />',
        "html.parser",
    )
    canonical_cross = extract_and_validate_canonical(cross_soup, "https://example.test/syndicated")
    assert canonical_cross.is_valid is True
    assert canonical_cross.resolved_url == "https://partner.example.org/original"

    # Relative canonical resolves against page URL.
    pricing_soup = BeautifulSoup(_read_fixture("pricing.html"), "html.parser")
    canonical_rel = extract_and_validate_canonical(pricing_soup, "https://example.test/pricing")
    assert canonical_rel.is_valid is True
    assert canonical_rel.resolved_url == "https://example.test/pricing"


def test_crawler_respects_robots_redirects_non_html_and_link_classifications() -> None:
    home_html = _read_fixture("home.html")
    pricing_html = _read_fixture("pricing.html")

    def handler(url: str) -> Any:
        if url == "https://example.test/robots.txt":
            return _MockResponse(
                status_code=200,
                text="User-agent: *\nDisallow: /private/\n",
                headers={"Content-Type": "text/plain"},
            )
        if url == "https://example.test/":
            return _MockResponse(status_code=200, text=home_html)
        if url == "https://example.test/pricing":
            return _MockResponse(
                status_code=301,
                headers={"Location": "https://example.test/pricing-v2", "Content-Type": "text/html"},
            )
        if url == "https://example.test/pricing-v2":
            return _MockResponse(status_code=200, text=pricing_html)
        if url == "https://example.test/missing-page":
            return _MockResponse(status_code=404, text="Not Found")
        if url == "https://example.test/restricted":
            return _MockResponse(status_code=403, text="Forbidden")
        if url == "https://example.test/rate-limited":
            return _MockResponse(status_code=429, text="Too Many Requests")
        if url == "https://example.test/brochure.pdf":
            return _MockResponse(
                status_code=200,
                text="%PDF-1.4 binary",
                headers={"Content-Type": "application/pdf"},
            )
        if url == "https://example.test/timeout-page":
            raise requests.ReadTimeout("Simulated read timeout")
        if url == "https://example.test/private/secret":
            raise AssertionError("robots.txt disallowed path should not be fetched")
        raise AssertionError(f"Unexpected URL requested: {url}")

    session = _MockSession(handler)
    result = crawl_website(
        "https://example.test/",
        max_pages=25,
        delay_seconds=0.0,
        session=session,  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )

    assert result.robots_txt_status == "found"
    # Fetched pages: /, /pricing -> /pricing-v2, /missing-page (404), /restricted (403),
    # /rate-limited (429), /brochure.pdf (non-HTML). /private/secret skipped by robots, /timeout-page failed.
    assert result.pages_fetched == 6
    assert result.pages_succeeded == 3  # /, /pricing-v2, /brochure.pdf
    assert result.pages_failed == 1  # /timeout-page timed out

    # Redirect recorded on pricing page.
    pricing_page = next(p for p in result.pages if p.requested_url == "https://example.test/pricing")
    assert pricing_page.final_url == "https://example.test/pricing-v2"
    assert pricing_page.redirect_chain == ["https://example.test/pricing"]

    # Non-HTML PDF handled without crashing and has no extracted HTML.
    pdf_page = next(p for p in result.pages if p.final_url == "https://example.test/brochure.pdf")
    assert pdf_page.is_html is False
    assert pdf_page.html is None

    # External link excluded from crawl and internal link occurrences.
    assert not any("external-site.test" in u for u in session.requested_urls)

    # /missing-page is linked from BOTH / and /pricing-v2: cached once, reported twice!
    missing_occurrences = [
        occ
        for occ in result.internal_link_occurrences
        if occ.destination_url == "https://example.test/missing-page"
    ]
    assert len(missing_occurrences) == 2
    assert {occ.source_url for occ in missing_occurrences} == {
        "https://example.test/",
        "https://example.test/pricing-v2",
    }
    assert all(occ.status_code == 404 and occ.classification == "broken" for occ in missing_occurrences)
    assert session.requested_urls.count("https://example.test/missing-page") == 1

    # 403 and 429 are included as HTTP errors but labeled as restricted/rate-limited.
    occ_403 = next(
        occ for occ in result.internal_link_occurrences if occ.destination_url.endswith("/restricted")
    )
    assert occ_403.status_code == 403
    assert occ_403.is_http_error is True
    assert occ_403.classification == "restricted_or_rate_limited"

    occ_429 = next(
        occ for occ in result.internal_link_occurrences if occ.destination_url.endswith("/rate-limited")
    )
    assert occ_429.status_code == 429
    assert occ_429.is_http_error is True
    assert occ_429.classification == "restricted_or_rate_limited"

    # Robots-disallowed link is tracked separately from unchecked errors/limits.
    occ_robots = next(
        occ for occ in result.internal_link_occurrences if occ.destination_url.endswith("/private/secret")
    )
    assert occ_robots.status_code is None
    assert occ_robots.classification == "disallowed_by_robots"
    assert occ_robots.is_http_error is False
    assert result.disallowed_links_count == 1

    # Timeout link is unchecked (status_code=None), never treated as HTTP status.
    occ_timeout = next(
        occ for occ in result.internal_link_occurrences if occ.destination_url.endswith("/timeout-page")
    )
    assert occ_timeout.status_code is None
    assert occ_timeout.classification == "unchecked"
    assert occ_timeout.is_http_error is False
    assert result.unchecked_links_count == 1
    assert result.is_complete is False


def test_crawler_enforces_max_pages_bound() -> None:
    def handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=404)
        if url == "https://example.test/":
            return _MockResponse(
                status_code=200,
                text='<a href="/p1">1</a><a href="/p2">2</a><a href="/p3">3</a>',
            )
        return _MockResponse(status_code=200, text="<h1>Subpage</h1>")

    session = _MockSession(handler)
    result = crawl_website(
        "https://example.test/",
        max_pages=2,
        delay_seconds=0.0,
        session=session,  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )

    assert result.pages_fetched == 2
    assert result.reached_max_pages is True
    # Remaining discovered links (/p2, /p3) are still checked in the link-verification pass.
    assert result.unique_links_checked == 3
    assert result.unchecked_links_count == 0


def test_internal_links_report_5xx_errors_and_close_streamed_responses() -> None:
    def handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=404)
        if url == "https://example.test/":
            return _MockResponse(
                status_code=200,
                text='<a href="/err500">500</a><a href="/err502">502</a>',
            )
        if url == "https://example.test/err500":
            return _MockResponse(status_code=500, text="Server Error")
        if url == "https://example.test/err502":
            return _MockResponse(status_code=502, text="Bad Gateway")
        raise AssertionError(f"Unexpected URL: {url}")

    session = _MockSession(handler)
    # max_pages=1 forces /err500 and /err502 to be verified via the streamed link-check pass.
    result = crawl_website(
        "https://example.test/",
        max_pages=1,
        delay_seconds=0.0,
        session=session,  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )

    assert len(result.internal_link_occurrences) == 2
    by_dest = {occ.destination_url: occ for occ in result.internal_link_occurrences}
    assert by_dest["https://example.test/err500"].status_code == 500
    assert by_dest["https://example.test/err500"].classification == "broken"
    assert by_dest["https://example.test/err500"].is_http_error is True
    assert by_dest["https://example.test/err502"].status_code == 502
    assert by_dest["https://example.test/err502"].classification == "broken"
    assert by_dest["https://example.test/err502"].is_http_error is True

    # Verify streamed link checks were used and every response was closed.
    assert ("https://example.test/err500", True) in session.request_calls
    assert ("https://example.test/err502", True) in session.request_calls
    assert len(session.responses) == 4
    assert all(resp.closed for resp in session.responses)


def test_redirects_block_unsafe_schemes_and_detect_loops() -> None:
    def unsafe_scheme_handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=404)
        if url == "https://example.test/":
            return _MockResponse(
                status_code=302,
                headers={"Location": "file:///etc/passwd", "Content-Type": "text/html"},
            )
        raise AssertionError(f"Unexpected URL: {url}")

    session_unsafe = _MockSession(unsafe_scheme_handler)
    res_unsafe = crawl_website(
        "https://example.test/",
        max_pages=5,
        delay_seconds=0.0,
        session=session_unsafe,  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )
    assert res_unsafe.pages_failed == 1
    assert res_unsafe.errors[0].error_type == "BlockedURLError"
    assert res_unsafe.is_complete is False

    def loop_handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=404)
        if url == "https://example.test/":
            return _MockResponse(status_code=200, text='<a href="/loop-a">Loop</a>')
        if url == "https://example.test/loop-a":
            return _MockResponse(status_code=302, headers={"Location": "/loop-b"})
        if url == "https://example.test/loop-b":
            return _MockResponse(status_code=302, headers={"Location": "/loop-a"})
        raise AssertionError(f"Unexpected URL: {url}")

    session_loop = _MockSession(loop_handler)
    res_loop = crawl_website(
        "https://example.test/",
        max_pages=5,
        delay_seconds=0.0,
        session=session_loop,  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )
    assert res_loop.pages_failed == 1
    assert res_loop.errors[0].error_type == "TooManyRedirects"
    assert res_loop.internal_link_occurrences[0].classification == "unchecked"
    assert res_loop.internal_link_occurrences[0].status_code is None
    assert res_loop.is_complete is False


def test_canonical_missing_empty_and_invalid_schemes() -> None:
    missing = extract_and_validate_canonical(
        BeautifulSoup("<html><head></head></html>", "html.parser"),
        "https://example.test/",
    )
    assert missing.count == 0
    assert missing.is_valid is False

    empty = extract_and_validate_canonical(
        BeautifulSoup('<link rel="canonical" href="   " />', "html.parser"),
        "https://example.test/",
    )
    assert empty.count == 1
    assert empty.is_valid is False

    for bad_href in ["ftp://example.test/page", "javascript:void(0)"]:
        invalid_scheme = extract_and_validate_canonical(
            BeautifulSoup(f'<link rel="canonical" href="{bad_href}" />', "html.parser"),
            "https://example.test/",
        )
        assert invalid_scheme.count == 1
        assert invalid_scheme.is_valid is False
        assert invalid_scheme.resolved_url is None


def test_max_link_checks_limit_and_robots_disallowed_completion_semantics() -> None:
    # Part A: robots-disallowed link with zero failures leaves crawl complete,
    # while explicitly showing incomplete link-check coverage via disallowed_links_count.
    def robots_only_handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=200, text="User-agent: *\nDisallow: /blocked\n")
        if url == "https://example.test/":
            return _MockResponse(
                status_code=200,
                text='<a href="/ok">OK</a><a href="/blocked">Blocked</a>',
            )
        if url == "https://example.test/ok":
            return _MockResponse(status_code=200, text="<h1>OK</h1>")
        raise AssertionError(f"Disallowed URL fetched: {url}")

    res_robots = crawl_website(
        "https://example.test/",
        max_pages=5,
        delay_seconds=0.0,
        session=_MockSession(robots_only_handler),  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )
    assert res_robots.is_complete is True
    assert res_robots.disallowed_links_count == 1
    assert res_robots.unchecked_links_count == 0
    assert res_robots.unique_links_checked == 1
    assert len(res_robots.internal_link_occurrences) == 2

    # Part B: max_link_checks cap marks remaining links as unchecked and crawl incomplete.
    def limit_handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=404)
        if url == "https://example.test/":
            return _MockResponse(
                status_code=200,
                text='<a href="/a">A</a><a href="/b">B</a><a href="/c">C</a>',
            )
        return _MockResponse(status_code=200, text="<h1>Link</h1>")

    res_limit = crawl_website(
        "https://example.test/",
        max_pages=1,
        max_link_checks=1,
        delay_seconds=0.0,
        session=_MockSession(limit_handler),  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )
    assert res_limit.unique_links_checked == 1
    assert res_limit.unchecked_links_count == 2
    assert res_limit.is_complete is False


def test_avoids_redundant_get_when_queued_url_already_visited_via_redirect() -> None:
    def handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=404)
        if url == "https://example.test/":
            return _MockResponse(
                status_code=200,
                text='<a href="/old">Old</a><a href="/target">Target</a>',
            )
        if url == "https://example.test/old":
            return _MockResponse(status_code=301, headers={"Location": "/target"})
        if url == "https://example.test/target":
            return _MockResponse(status_code=200, text="<h1>Target</h1>")
        raise AssertionError(f"Unexpected URL: {url}")

    session = _MockSession(handler)
    result = crawl_website(
        "https://example.test/",
        max_pages=10,
        delay_seconds=0.0,
        session=session,  # type: ignore[arg-type]
        dns_resolver=_public_dns,
    )

    # /target was fetched once (via the /old -> /target redirect), not re-fetched from the queue.
    assert session.requested_urls.count("https://example.test/target") == 1
    assert result.pages_fetched == 2
    assert len(result.internal_link_occurrences) == 2
    assert all(occ.status_code == 200 and occ.classification == "ok" for occ in result.internal_link_occurrences)


def test_bot_specific_meta_robots_and_per_crawl_dns_cache_with_unique_counts() -> None:
    soup_googlebot = BeautifulSoup(
        '<html><head><meta name="googlebot" content="noindex, nofollow" />'
        '<meta name="description" content="indexable product page" /></head></html>',
        "html.parser",
    )
    directives, has_noindex = extract_robots_directives(soup_googlebot)
    assert has_noindex is True
    assert "noindex" in directives

    # Non-robots meta tags with "noindex" text must not trigger has_noindex.
    soup_desc_only = BeautifulSoup(
        '<html><head><meta name="description" content="noindex guide" /></head></html>',
        "html.parser",
    )
    _, desc_noindex = extract_robots_directives(soup_desc_only)
    assert desc_noindex is False

    # Verify per-crawl DNS resolver is called once per host while tracking unique destinations vs occurrences.
    dns_calls: list[str] = []

    def counting_dns(hostname: str) -> list[str]:
        dns_calls.append(hostname)
        return ["93.184.216.34"]

    def handler(url: str) -> _MockResponse:
        if url == "https://example.test/robots.txt":
            return _MockResponse(status_code=404)
        if url == "https://example.test/":
            return _MockResponse(
                status_code=200,
                text='<a href="/p1">P1</a><a href="/shared">Shared</a>',
            )
        if url == "https://example.test/p1":
            return _MockResponse(
                status_code=200,
                text='<a href="/shared">Shared Again</a>',
            )
        if url == "https://example.test/shared":
            return _MockResponse(status_code=200, text="<h1>Shared</h1>")
        raise AssertionError(f"Unexpected URL: {url}")

    result = crawl_website(
        "https://example.test/",
        max_pages=2,
        delay_seconds=0.0,
        session=_MockSession(handler),  # type: ignore[arg-type]
        dns_resolver=counting_dns,
    )
    assert dns_calls == ["example.test"]
    assert result.unique_destinations_discovered == 2
    assert result.unique_links_checked == 2
    assert len(result.internal_link_occurrences) == 3  # (/ -> /p1), (/ -> /shared), (/p1 -> /shared)
