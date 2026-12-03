"""Bounded, SSRF-safe website crawler and internal link checker."""

from collections import deque
import ipaddress
import posixpath
import re
import socket
import time
from typing import Callable, Optional
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
import requests

from app.models import (
    CanonicalInfo,
    CrawlError,
    CrawledPage,
    CrawlResult,
    InternalLinkOccurrence,
)

DEFAULT_USER_AGENT = "RSG-SEO-Auditor/1.0 (+https://example.invalid/seo-auditor)"
DEFAULT_MAX_PAGES = 25
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_DELAY_SECONDS = 0.2
DEFAULT_MAX_REDIRECTS = 5
DEFAULT_MAX_LINK_CHECKS = 250

REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}
RESTRICTED_OR_RATE_LIMITED_STATUSES = {403, 429}
HTML_MEDIA_TYPES = {"text/html", "application/xhtml+xml"}
BLOCKED_HOSTNAMES = {"localhost", "ip6-localhost", "ip6-loopback"}
ROBOTS_META_NAMES = {
    "robots",
    "googlebot",
    "googlebot-news",
    "bingbot",
    "slurp",
    "duckduckbot",
}
NAT64_NETWORK = ipaddress.IPv6Network("64:ff9b::/96")


class URLValidationError(ValueError):
    """Raised when a user-supplied URL is malformed or uses an unsupported scheme."""


class BlockedURLError(ValueError):
    """Raised when a URL points to localhost, private IPs, or internal resources."""


class DNSResolutionError(ValueError):
    """Raised when a hostname cannot be resolved via DNS."""


DnsResolver = Callable[[str], list[str]]


def _default_dns_resolver(hostname: str) -> list[str]:
    """Resolve a hostname to unique IP address strings."""
    try:
        addr_info = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise DNSResolutionError(f"Could not resolve hostname '{hostname}': {exc}") from exc

    ips: list[str] = []
    for entry in addr_info:
        ip_str = entry[4][0]
        # Strip IPv6 zone index if present (e.g., fe80::1%eth0)
        ip_str = ip_str.split("%", 1)[0]
        if ip_str not in ips:
            ips.append(ip_str)
    if not ips:
        raise DNSResolutionError(f"No IP addresses resolved for hostname '{hostname}'.")
    return ips


def _is_public_ip(ip_str: str) -> bool:
    """Return True only if the IP address is globally routable and non-special."""
    ip_obj = ipaddress.ip_address(ip_str)
    if isinstance(ip_obj, ipaddress.IPv6Address):
        if ip_obj.ipv4_mapped is not None:
            ip_obj = ip_obj.ipv4_mapped
        elif ip_obj in NAT64_NETWORK:
            # Extract the embedded 32-bit IPv4 destination from RFC 6052 NAT64 64:ff9b::/96.
            ip_obj = ipaddress.IPv4Address(ip_obj.packed[-4:])

    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def validate_public_url(
    url: str,
    dns_resolver: Optional[DnsResolver] = None,
) -> None:
    """Ensure a URL uses HTTP(S) and resolves strictly to public IP addresses."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise BlockedURLError(f"Unsupported URL scheme '{parts.scheme}'.")

    hostname = parts.hostname
    if not hostname:
        raise URLValidationError("URL must include a valid hostname.")

    lowered_host = hostname.lower().rstrip(".")
    if (
        lowered_host in BLOCKED_HOSTNAMES
        or lowered_host.endswith(".localhost")
        or lowered_host.endswith(".local")
        or lowered_host.endswith(".internal")
    ):
        raise BlockedURLError(f"Access to internal hostname '{hostname}' is blocked.")

    # Validate literal IP addresses directly without DNS lookup.
    try:
        ipaddress.ip_address(lowered_host)
    except ValueError:
        pass
    else:
        if not _is_public_ip(lowered_host):
            raise BlockedURLError(f"Access to non-public IP '{hostname}' is blocked.")
        return

    resolver = dns_resolver or _default_dns_resolver
    for resolved_ip in resolver(lowered_host):
        if not _is_public_ip(resolved_ip):
            raise BlockedURLError(
                f"Hostname '{hostname}' resolves to non-public IP '{resolved_ip}'."
            )


def normalize_url(raw_url: str, base_url: Optional[str] = None) -> Optional[str]:
    """Normalize a URL by resolving relative paths, dropping fragments, and cleaning host/port.

    Returns None for non-HTTP(S) schemes (e.g., mailto:, tel:, javascript:) or invalid URLs.
    """
    if not raw_url or not isinstance(raw_url, str):
        return None

    candidate = raw_url.strip()
    if not candidate:
        return None

    # Reject explicit non-HTTP schemes before urljoin can misinterpret them.
    lowered = candidate.lower()
    if lowered.startswith(("mailto:", "tel:", "javascript:", "data:", "ftp:", "file:")):
        return None

    joined = urljoin(base_url, candidate) if base_url else candidate
    try:
        parts = urlsplit(joined)
    except ValueError:
        return None

    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        return None

    if not parts.hostname:
        return None

    try:
        port = parts.port
    except ValueError:
        return None

    hostname = parts.hostname.lower()
    if ":" in hostname:
        netloc = f"[{hostname}]"
    else:
        netloc = hostname

    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        netloc = f"{netloc}:{port}"

    raw_path = parts.path or "/"
    collapsed_path = re.sub(r"/+", "/", raw_path)
    had_trailing_slash = collapsed_path.endswith("/")
    norm_path = posixpath.normpath(collapsed_path)
    if not norm_path.startswith("/"):
        norm_path = f"/{norm_path}"
    if had_trailing_slash and norm_path != "/" and not norm_path.endswith("/"):
        norm_path = f"{norm_path}/"

    return urlunsplit((scheme, netloc, norm_path, parts.query, ""))


def validate_seed_url(raw_url: str) -> str:
    """Validate and normalize a user-supplied starting URL."""
    if not raw_url or not isinstance(raw_url, str) or not raw_url.strip():
        raise URLValidationError("URL cannot be empty.")

    stripped = raw_url.strip()
    try:
        parts = urlsplit(stripped)
    except ValueError as exc:
        raise URLValidationError(f"Malformed URL: {exc}") from exc

    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise URLValidationError(
            f"Unsupported URL scheme '{parts.scheme or 'missing'}'. Use http or https."
        )

    if parts.username or parts.password:
        raise URLValidationError("URLs with embedded credentials are not supported.")

    if not parts.hostname:
        raise URLValidationError("URL must include a valid hostname.")

    normalized = normalize_url(stripped)
    if not normalized:
        raise URLValidationError("Could not normalize the provided URL.")
    return normalized


def is_html_content_type(content_type: str) -> bool:
    """Return True if the Content-Type header represents an HTML document."""
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type in HTML_MEDIA_TYPES


def extract_robots_directives(
    soup: BeautifulSoup, x_robots_tag: Optional[str] = None
) -> tuple[list[str], bool]:
    """Extract normalized robots directives from meta tags and X-Robots-Tag headers."""
    directives: list[str] = []

    for meta in soup.find_all("meta"):
        name_attr = (meta.get("name") or "").strip().lower()
        if name_attr in ROBOTS_META_NAMES:
            content = meta.get("content") or ""
            for token in content.split(","):
                cleaned = token.strip().lower()
                if cleaned and cleaned not in directives:
                    directives.append(cleaned)

    if x_robots_tag:
        for part in x_robots_tag.split(","):
            cleaned = part.strip().lower()
            if not cleaned:
                continue
            # Support optional bot-prefixed header directives like "googlebot: noindex".
            if ":" in cleaned:
                _, directive_part = cleaned.split(":", 1)
                cleaned = directive_part.strip()
            if cleaned and cleaned not in directives:
                directives.append(cleaned)

    has_noindex = "noindex" in directives
    return directives, has_noindex


def extract_and_validate_canonical(soup: BeautifulSoup, page_url: str) -> CanonicalInfo:
    """Extract rel='canonical' links and verify that exactly one valid canonical exists."""
    raw_hrefs: list[str] = []
    for link in soup.find_all("link"):
        rel_val = link.get("rel")
        if isinstance(rel_val, list):
            rel_tokens = [token.strip().lower() for token in rel_val]
        elif isinstance(rel_val, str):
            rel_tokens = [token.strip().lower() for token in rel_val.split()]
        else:
            rel_tokens = []

        if "canonical" in rel_tokens:
            href = link.get("href")
            raw_hrefs.append(href.strip() if isinstance(href, str) else "")

    count = len(raw_hrefs)
    if count == 0:
        return CanonicalInfo(count=0, raw_hrefs=[], is_valid=False, issue="Missing canonical link")

    if count > 1:
        return CanonicalInfo(
            count=count,
            raw_hrefs=raw_hrefs,
            is_valid=False,
            issue=f"Multiple canonical links found ({count})",
        )

    href = raw_hrefs[0]
    if not href:
        return CanonicalInfo(
            count=1,
            raw_hrefs=raw_hrefs,
            is_valid=False,
            issue="Canonical link has an empty href",
        )

    resolved = normalize_url(href, base_url=page_url)
    if not resolved:
        return CanonicalInfo(
            count=1,
            raw_hrefs=raw_hrefs,
            is_valid=False,
            issue=f"Canonical href '{href}' could not be resolved to a valid HTTP(S) URL",
        )

    return CanonicalInfo(
        count=1,
        raw_hrefs=raw_hrefs,
        resolved_url=resolved,
        is_valid=True,
        issue=None,
    )


def extract_internal_links(
    soup: BeautifulSoup, page_url: str, allowed_host: str
) -> list[str]:
    """Extract unique normalized internal links from anchor elements on a page."""
    discovered: list[str] = []
    seen: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href")
        if not isinstance(href, str):
            continue
        normalized = normalize_url(href, base_url=page_url)
        if not normalized:
            continue
        host = (urlsplit(normalized).hostname or "").lower()
        if host != allowed_host:
            continue
        if normalized not in seen:
            seen.add(normalized)
            discovered.append(normalized)

    return discovered


def _origin_from_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _host_from_url(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _safe_request(
    session: requests.Session,
    url: str,
    timeout: float,
    max_redirects: int,
    dns_resolver: Optional[DnsResolver],
    stream: bool = False,
) -> tuple[requests.Response, list[str], str]:
    """Execute a GET request while validating the initial URL and every redirect target."""
    current_url = url
    redirect_chain: list[str] = []
    visited_in_chain: set[str] = {current_url}

    for _ in range(max_redirects + 1):
        validate_public_url(current_url, dns_resolver=dns_resolver)
        response = session.get(
            current_url,
            timeout=timeout,
            allow_redirects=False,
            stream=stream,
        )

        if response.status_code in REDIRECT_STATUS_CODES:
            location = response.headers.get("Location")
            response.close()
            if not location:
                return response, redirect_chain, current_url

            next_url = normalize_url(location, base_url=current_url)
            if not next_url:
                raise BlockedURLError(
                    f"Redirect target '{location}' from '{current_url}' is invalid or unsupported."
                )

            if next_url in visited_in_chain:
                raise requests.TooManyRedirects(
                    f"Redirect loop detected while following '{current_url}'."
                )

            redirect_chain.append(current_url)
            visited_in_chain.add(next_url)
            current_url = next_url
            continue

        return response, redirect_chain, current_url

    raise requests.TooManyRedirects(
        f"Exceeded maximum redirects ({max_redirects}) starting from '{url}'."
    )


def _load_robots_parser(
    session: requests.Session,
    origin: str,
    timeout: float,
    max_redirects: int,
    dns_resolver: Optional[DnsResolver],
) -> tuple[Optional[RobotFileParser], str, Optional[str]]:
    """Fetch and parse robots.txt for an origin without failing the crawl on 404/network issues."""
    robots_url = f"{origin}/robots.txt"
    try:
        resp, _, _ = _safe_request(
            session=session,
            url=robots_url,
            timeout=timeout,
            max_redirects=max_redirects,
            dns_resolver=dns_resolver,
        )
    except (BlockedURLError, DNSResolutionError, URLValidationError) as exc:
        return None, "blocked_or_unresolvable", f"Could not fetch robots.txt: {exc}"
    except requests.RequestException as exc:
        return None, "unavailable", f"Could not fetch robots.txt ({exc}); proceeding without rules."

    try:
        if resp.status_code == 200:
            parser = RobotFileParser()
            parser.set_url(robots_url)
            parser.parse(resp.text.splitlines())
            return parser, "found", None
        if resp.status_code in {404, 410}:
            return None, "not_found", None
        return (
            None,
            f"http_{resp.status_code}",
            f"robots.txt returned HTTP {resp.status_code}; no disallow rules applied.",
        )
    finally:
        resp.close()


def _classify_http_status(
    status_code: int,
) -> tuple[str, bool, Optional[str]]:
    """Classify an HTTP status code for internal link reporting."""
    if status_code in RESTRICTED_OR_RATE_LIMITED_STATUSES:
        label = (
            "potentially access-restricted"
            if status_code == 403
            else "potentially rate-limited"
        )
        return (
            "restricted_or_rate_limited",
            True,
            f"HTTP {status_code}: {label} (reported as 4xx/5xx error, not confirmed broken)",
        )
    if 400 <= status_code < 600:
        return (
            "broken",
            True,
            f"HTTP {status_code}: observed HTTP error status",
        )
    return "ok", False, None


def crawl_website(
    target_url: str,
    max_pages: int = DEFAULT_MAX_PAGES,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    delay_seconds: float = DEFAULT_DELAY_SECONDS,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    max_link_checks: int = DEFAULT_MAX_LINK_CHECKS,
    user_agent: str = DEFAULT_USER_AGENT,
    session: Optional[requests.Session] = None,
    dns_resolver: Optional[DnsResolver] = None,
) -> CrawlResult:
    """Perform a bounded, robots-aware crawl and internal-link verification."""
    if max_pages < 1:
        raise ValueError("max_pages must be at least 1.")

    normalized_seed = validate_seed_url(target_url)

    # Cache DNS lookups per hostname within this crawl while always validating every resolved IP.
    base_resolver = dns_resolver or _default_dns_resolver
    dns_cache: dict[str, list[str]] = {}

    def cached_dns_resolver(hostname: str) -> list[str]:
        if hostname not in dns_cache:
            dns_cache[hostname] = base_resolver(hostname)
        return dns_cache[hostname]

    validate_public_url(normalized_seed, dns_resolver=cached_dns_resolver)

    owns_session = session is None
    active_session = session or requests.Session()
    active_session.headers.setdefault("User-Agent", user_agent)

    try:
        seed_origin = _origin_from_url(normalized_seed)
        seed_host = _host_from_url(normalized_seed)

        warnings: list[str] = []
        errors: list[CrawlError] = []

        robots_parser, robots_status, robots_warning = _load_robots_parser(
            session=active_session,
            origin=seed_origin,
            timeout=timeout_seconds,
            max_redirects=max_redirects,
            dns_resolver=cached_dns_resolver,
        )
        if robots_warning:
            warnings.append(robots_warning)

        allowed_host = seed_host
        queue: deque[str] = deque([normalized_seed])
        queued_or_visited: set[str] = {normalized_seed}
        visited_final_urls: set[str] = set()
        pages: list[CrawledPage] = []

        # Cache destination status checks keyed by normalized URL.
        link_check_cache: dict[str, tuple[Optional[str], Optional[int], str, bool, Optional[str]]] = {}

        is_seed_request = True
        request_count = 0

        while queue and len(pages) < max_pages:
            current_url = queue.popleft()

            if current_url in visited_final_urls:
                continue

            if robots_parser is not None and not robots_parser.can_fetch(user_agent, current_url):
                warnings.append(f"Skipped '{current_url}' due to robots.txt disallow rule.")
                link_check_cache[current_url] = (
                    None,
                    None,
                    "disallowed_by_robots",
                    False,
                    "Skipped due to robots.txt disallow rule",
                )
                is_seed_request = False
                continue

            if request_count > 0 and delay_seconds > 0:
                time.sleep(delay_seconds)
            request_count += 1

            try:
                resp, redirect_chain, final_url = _safe_request(
                    session=active_session,
                    url=current_url,
                    timeout=timeout_seconds,
                    max_redirects=max_redirects,
                    dns_resolver=cached_dns_resolver,
                )
            except (BlockedURLError, DNSResolutionError, URLValidationError) as exc:
                errors.append(
                    CrawlError(
                        url=current_url,
                        scope="page",
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                )
                link_check_cache[current_url] = (None, None, "unchecked", False, str(exc))
                is_seed_request = False
                continue
            except requests.RequestException as exc:
                errors.append(
                    CrawlError(
                        url=current_url,
                        scope="page",
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                )
                link_check_cache[current_url] = (None, None, "unchecked", False, str(exc))
                is_seed_request = False
                continue

            try:
                final_host = _host_from_url(final_url)

                # Allow apex/http -> www/https redirect on the initial seed URL and refresh robots.txt.
                if is_seed_request and final_host != allowed_host:
                    if final_host == f"www.{allowed_host}" or allowed_host == f"www.{final_host}":
                        allowed_host = final_host
                        new_origin = _origin_from_url(final_url)
                        robots_parser, robots_status, new_warning = _load_robots_parser(
                            session=active_session,
                            origin=new_origin,
                            timeout=timeout_seconds,
                            max_redirects=max_redirects,
                            dns_resolver=cached_dns_resolver,
                        )
                        if new_warning:
                            warnings.append(new_warning)
                    else:
                        warnings.append(
                            f"Seed URL redirected to external host '{final_host}'; "
                            f"crawl boundary remains '{allowed_host}'."
                        )

                is_seed_request = False

                classification, is_http_error, reason = _classify_http_status(resp.status_code)
                link_check_cache[current_url] = (
                    final_url,
                    resp.status_code,
                    classification,
                    is_http_error,
                    reason,
                )
                link_check_cache[final_url] = (
                    final_url,
                    resp.status_code,
                    classification,
                    is_http_error,
                    reason,
                )

                # Skip recording duplicate pages if a different URL redirected to an already crawled final URL.
                if final_url in visited_final_urls:
                    continue

                if final_host != allowed_host:
                    warnings.append(
                        f"'{current_url}' redirected outside '{allowed_host}' to '{final_url}'."
                    )
                    continue

                visited_final_urls.add(final_url)
                queued_or_visited.add(final_url)

                content_type = resp.headers.get("Content-Type", "")
                x_robots_tag = resp.headers.get("X-Robots-Tag")
                is_html = is_html_content_type(content_type)

                html_text: Optional[str] = None
                meta_robots: list[str] = []
                has_noindex = False
                canonical = CanonicalInfo()
                internal_links: list[str] = []

                if is_html:
                    html_text = resp.text
                    soup = BeautifulSoup(html_text, "html.parser")
                    meta_robots, has_noindex = extract_robots_directives(soup, x_robots_tag)
                    canonical = extract_and_validate_canonical(soup, final_url)
                    internal_links = extract_internal_links(soup, final_url, allowed_host)

                    # Only enqueue links from successful 2xx HTML pages.
                    if 200 <= resp.status_code < 300:
                        for link in internal_links:
                            if link not in queued_or_visited:
                                queued_or_visited.add(link)
                                queue.append(link)
                else:
                    if x_robots_tag:
                        _, has_noindex = extract_robots_directives(
                            BeautifulSoup("", "html.parser"), x_robots_tag
                        )

                pages.append(
                    CrawledPage(
                        requested_url=current_url,
                        final_url=final_url,
                        redirect_chain=redirect_chain,
                        status_code=resp.status_code,
                        content_type=content_type,
                        is_html=is_html,
                        html=html_text,
                        x_robots_tag=x_robots_tag,
                        meta_robots=meta_robots,
                        has_noindex=has_noindex,
                        canonical=canonical,
                        internal_links=internal_links,
                    )
                )
            finally:
                resp.close()

        reached_max_pages = len(pages) >= max_pages and len(queue) > 0
        if reached_max_pages:
            warnings.append(
                f"Crawl stopped after reaching max_pages={max_pages}; "
                f"{len(queue)} discovered URL(s) remained in queue."
            )

        # Verify internal links discovered on successfully crawled HTML pages.
        occurrences_raw: list[tuple[str, str]] = []
        unique_destinations: list[str] = []
        seen_destinations: set[str] = set()

        for page in pages:
            if 200 <= page.status_code < 300 and page.is_html:
                for dest in page.internal_links:
                    occurrences_raw.append((page.final_url, dest))
                    if dest not in seen_destinations:
                        seen_destinations.add(dest)
                        unique_destinations.append(dest)

        extra_checks_done = 0
        for dest in unique_destinations:
            if dest in link_check_cache:
                continue

            if robots_parser is not None and not robots_parser.can_fetch(user_agent, dest):
                link_check_cache[dest] = (
                    None,
                    None,
                    "disallowed_by_robots",
                    False,
                    "Skipped due to robots.txt disallow rule",
                )
                continue

            if extra_checks_done >= max_link_checks:
                link_check_cache[dest] = (
                    None,
                    None,
                    "unchecked",
                    False,
                    f"Link check limit ({max_link_checks}) reached",
                )
                continue

            if delay_seconds > 0:
                time.sleep(delay_seconds)
            extra_checks_done += 1

            try:
                resp, _, dest_final = _safe_request(
                    session=active_session,
                    url=dest,
                    timeout=timeout_seconds,
                    max_redirects=max_redirects,
                    dns_resolver=cached_dns_resolver,
                    stream=True,
                )
            except (BlockedURLError, DNSResolutionError, URLValidationError) as exc:
                link_check_cache[dest] = (None, None, "unchecked", False, str(exc))
                errors.append(
                    CrawlError(
                        url=dest,
                        scope="link",
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                )
                continue
            except requests.RequestException as exc:
                link_check_cache[dest] = (None, None, "unchecked", False, str(exc))
                errors.append(
                    CrawlError(
                        url=dest,
                        scope="link",
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                )
                continue

            try:
                classification, is_http_error, reason = _classify_http_status(resp.status_code)
                link_check_cache[dest] = (
                    dest_final,
                    resp.status_code,
                    classification,
                    is_http_error,
                    reason,
                )
            finally:
                resp.close()

        link_occurrences: list[InternalLinkOccurrence] = []
        disallowed_count = 0
        unchecked_count = 0
        checked_unique_destinations: set[str] = set()

        for source_url, dest_url in occurrences_raw:
            final_u, status_c, classification, is_http_err, reason = link_check_cache[dest_url]
            if classification == "disallowed_by_robots":
                disallowed_count += 1
            elif classification == "unchecked":
                unchecked_count += 1
            else:
                checked_unique_destinations.add(dest_url)

            link_occurrences.append(
                InternalLinkOccurrence(
                    source_url=source_url,
                    destination_url=dest_url,
                    final_url=final_u,
                    status_code=status_c,
                    classification=classification,  # type: ignore[arg-type]
                    is_http_error=is_http_err,
                    error_reason=reason,
                )
            )

        pages_succeeded = sum(1 for p in pages if 200 <= p.status_code < 300)
        pages_failed = sum(1 for e in errors if e.scope == "page")
        is_complete = pages_failed == 0 and unchecked_count == 0

        return CrawlResult(
            target_url=target_url,
            normalized_target_url=normalized_seed,
            allowed_host=allowed_host,
            max_pages=max_pages,
            pages_fetched=len(pages),
            pages_succeeded=pages_succeeded,
            pages_failed=pages_failed,
            reached_max_pages=reached_max_pages,
            robots_txt_status=robots_status,
            pages=pages,
            internal_link_occurrences=link_occurrences,
            unique_destinations_discovered=len(unique_destinations),
            unique_links_checked=len(checked_unique_destinations),
            disallowed_links_count=disallowed_count,
            unchecked_links_count=unchecked_count,
            errors=errors,
            warnings=warnings,
            is_complete=is_complete,
        )
    finally:
        if owns_session:
            active_session.close()
