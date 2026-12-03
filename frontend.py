"""Streamlit web interface for the RSG AI Marketing Intelligence Assistant."""

import os
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from dotenv import load_dotenv
import requests

load_dotenv(override=False)

DEFAULT_API_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_MAX_PAGES = 25
MAX_ALLOWED_PAGES = 100
API_REQUEST_TIMEOUT_SECONDS = 300.0


class FrontendAPIError(RuntimeError):
    """User-friendly error raised when the backend API fails or is unreachable."""


def get_api_base_url() -> str:
    """Return the configured FastAPI base URL without a trailing slash."""
    configured = os.getenv("SEO_AUDITOR_API_URL", DEFAULT_API_BASE_URL).strip()
    return (configured or DEFAULT_API_BASE_URL).rstrip("/")


def validate_url_input(raw_url: str) -> tuple[bool, Optional[str]]:
    """Perform basic client-side URL validation before calling the backend API."""
    candidate = (raw_url or "").strip()
    if not candidate:
        return False, "Please enter a website URL (for example, https://plausible.io/)."

    try:
        parts = urlsplit(candidate)
    except ValueError:
        return False, "The entered URL is malformed."

    if parts.scheme.lower() not in {"http", "https"}:
        return False, "URL must start with http:// or https://."

    if not parts.hostname:
        return False, "URL must include a valid domain name."

    return True, None


def extract_api_error_message(response: requests.Response) -> str:
    """Extract a readable, safe error message from a FastAPI error response."""
    try:
        payload = response.json()
    except ValueError:
        return f"Backend returned HTTP {response.status_code}."

    if isinstance(payload, dict):
        detail = payload.get("detail")
        if isinstance(detail, str) and detail.strip():
            return f"HTTP {response.status_code}: {detail.strip()}"
        if isinstance(detail, list) and detail:
            messages: list[str] = []
            for err in detail:
                if isinstance(err, dict):
                    msg = err.get("msg")
                    if isinstance(msg, str) and msg.strip():
                        messages.append(msg.strip())
            if messages:
                return f"HTTP {response.status_code}: {'; '.join(messages)}"

    return f"Backend returned HTTP {response.status_code}."


def request_seo_audit(
    url: str,
    max_pages: int,
    api_base_url: Optional[str] = None,
    timeout_seconds: float = API_REQUEST_TIMEOUT_SECONDS,
    post_fn: Callable[..., requests.Response] = requests.post,
) -> dict[str, Any]:
    """Call FastAPI POST /audit and return the structured JSON audit response."""
    base_url = (api_base_url or get_api_base_url()).rstrip("/")
    endpoint = f"{base_url}/audit"

    try:
        response = post_fn(
            endpoint,
            json={"url": url.strip(), "max_pages": max_pages},
            timeout=timeout_seconds,
        )
    except requests.ConnectionError as exc:
        raise FrontendAPIError(
            f"Could not connect to the FastAPI backend at {base_url}. "
            "Ensure the API server is running."
        ) from exc
    except requests.Timeout as exc:
        raise FrontendAPIError(
            "The audit request timed out waiting for the backend API."
        ) from exc
    except requests.RequestException as exc:
        raise FrontendAPIError(
            f"Request to backend failed: {type(exc).__name__}."
        ) from exc

    if response.status_code >= 400:
        raise FrontendAPIError(extract_api_error_message(response))

    try:
        data = response.json()
    except ValueError as exc:
        raise FrontendAPIError("Backend returned invalid JSON.") from exc

    if not isinstance(data, dict):
        raise FrontendAPIError("Unexpected backend response format.")
    return data


def format_score_display(score: Optional[float], suffix: str = "") -> str:
    """Format a numeric score or return explicit 'N/A' when missing."""
    if score is None:
        return "N/A"
    return f"{score:.1f}{suffix}"


def format_rating_label(rating: Optional[str]) -> str:
    """Format a metric rating band for display."""
    mapping = {
        "good": "Good",
        "needs_work": "Needs Work",
        "poor": "Poor",
        "na": "N/A",
    }
    return mapping.get((rating or "na").lower(), "N/A")


def format_qualification(score_data: dict[str, Any]) -> tuple[str, str]:
    """Return (label, severity) for the overall score qualification."""
    qualification = score_data.get("score_qualification", "na")
    if qualification == "complete":
        return "Complete Audit", "success"
    if qualification == "provisional":
        return "Provisional (Incomplete Coverage)", "warning"
    return "N/A (No Metrics Evaluated)", "info"


def format_mandatory_link_status(score_data: dict[str, Any]) -> tuple[str, str]:
    """Return (label, severity) for the mandatory broken-link requirement."""
    status = score_data.get("mandatory_broken_link_status", "na")
    error_count = score_data.get("http_error_occurrences", 0)
    if status == "pass":
        return "PASS (0 broken internal links)", "success"
    if status == "fail":
        return f"FAIL ({error_count} HTTP 4xx/5xx link occurrence(s))", "error"
    return "N/A (No internal links checked)", "info"


def format_recommendation_status(rec_data: Optional[dict[str, Any]]) -> tuple[str, str]:
    """Return (message, severity) describing the LLM recommendation state."""
    if not rec_data:
        return "AI recommendations were not included in this response.", "info"

    status = rec_data.get("status", "")
    summary = rec_data.get("summary") or ""
    if status == "available":
        return summary or "Prioritized recommendations generated from audit evidence.", "success"
    if status == "skipped_missing_api_key":
        return (
            summary
            or "LLM recommendations skipped because no LLM API key is configured on the backend.",
            "info",
        )
    if status in {"skipped_no_metrics", "skipped_no_issues"}:
        return summary or "No AI recommendations needed.", "info"
    if status in {"failed_llm_request", "failed_invalid_output"}:
        return (
            summary
            or "AI recommendations were unavailable, but the deterministic audit succeeded.",
            "warning",
        )
    return "AI recommendation status unavailable.", "info"


def _render_recommendations(st: Any, rec_data: Optional[dict[str, Any]]) -> None:
    st.subheader("Audit Summary & Prioritized Weekly Action Plan")
    message, severity = format_recommendation_status(rec_data)
    getattr(st, severity)(message)

    if not rec_data:
        return

    if rec_data.get("status") == "available":
        st.caption(
            "Factual audit summary above is generated deterministically in Python; "
            "action items below are AI-advisory and evidence-verified."
        )

    rejected_count = rec_data.get("rejected_count", 0)
    if rejected_count:
        st.caption(
            f"{rejected_count} unsupported recommendation(s) were filtered out by evidence verification."
        )

    items = rec_data.get("recommendations") or []
    if not items:
        return

    for idx, item in enumerate(items, start=1):
        priority = str(item.get("priority", "medium")).upper()
        metric = item.get("related_metric", "")
        issue = item.get("issue", "SEO Issue")
        with st.expander(f"{idx}. [{priority}] {issue} ({metric})", expanded=(idx == 1)):
            st.markdown(f"**Why it matters:** {item.get('why_it_matters', '')}")
            st.markdown(f"**Recommended action (this week):** {item.get('recommended_action', '')}")
            evidence_urls = item.get("evidence_urls") or []
            if evidence_urls:
                st.markdown("**Referenced URLs:**")
                for url in evidence_urls:
                    st.markdown(f"- `{url}`")


def _render_audit_report(st: Any, audit: dict[str, Any]) -> None:
    score_data = audit.get("score") or {}
    crawl = audit.get("crawl_summary") or {}
    metrics = audit.get("metrics") or {}

    st.divider()
    st.subheader(f"Audit Report: {audit.get('normalized_target_url', audit.get('target_url', ''))}")

    # Top-level deterministic score, qualification, and mandatory broken-link status
    col1, col2, col3, col4 = st.columns(4)
    col1.metric(
        "Overall SEO Score",
        format_score_display(score_data.get("overall_score"), " / 100"),
    )
    qual_label, qual_severity = format_qualification(score_data)
    col2.metric("Score Qualification", qual_label)
    link_label, link_severity = format_mandatory_link_status(score_data)
    col3.metric("Mandatory Broken-Link Rule", link_label)
    col4.metric(
        "Score Coverage",
        format_score_display(score_data.get("score_coverage_pct"), "%"),
    )

    if qual_severity == "warning":
        reasons = score_data.get("provisional_reasons") or []
        reason_text = " ".join(f"- {r}" for r in reasons) if reasons else "Incomplete crawl coverage."
        st.warning(f"**Provisional Score Notice:** {reason_text}")
    elif qual_severity == "info":
        st.info("Overall score is N/A because no SEO metrics could be evaluated.")

    if link_severity == "error":
        st.error(
            f"**Mandatory Requirement Failed:** {score_data.get('http_error_occurrences', 0)} "
            "internal HTTP 4xx/5xx occurrence(s) observed "
            f"({score_data.get('confirmed_broken_occurrences', 0)} confirmed broken, "
            f"{score_data.get('restricted_or_rate_limited_occurrences', 0)} access-restricted/rate-limited)."
        )

    # Crawl completeness & coverage
    st.subheader("Crawl Completeness & Coverage")
    broken_metric = metrics.get("broken_links") or {}
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Pages Fetched", crawl.get("pages_fetched", 0))
    c2.metric("Pages Succeeded (2xx)", crawl.get("pages_succeeded", 0))
    c3.metric("Pages Failed", crawl.get("pages_failed", 0))
    c4.metric(
        "Link-Check Coverage",
        format_score_display(broken_metric.get("link_check_coverage_pct"), "%"),
    )
    c5.metric("Robots.txt", crawl.get("robots_txt_status", "unknown"))

    st.caption(
        f"Max pages limit: {crawl.get('max_pages')} (reached: {crawl.get('reached_max_pages')}) | "
        f"Unique destinations discovered: {crawl.get('unique_destinations_discovered', broken_metric.get('unique_destinations', 0))} | "
        f"Unique destinations checked: {crawl.get('unique_links_checked', 0)} | "
        f"Link occurrences (source -> target): {broken_metric.get('total_occurrences', 0)} | "
        f"Checked occurrences: {broken_metric.get('checked_occurrences', 0)} | "
        f"Robots-disallowed occurrences: {crawl.get('disallowed_links_count', 0)} | "
        f"Unchecked occurrences: {crawl.get('unchecked_links_count', 0)}"
    )

    if crawl.get("warnings"):
        with st.expander(f"Crawl Warnings ({len(crawl['warnings'])})"):
            for warning in crawl["warnings"]:
                st.write(f"- {warning}")

    if crawl.get("errors"):
        with st.expander(f"Crawl Errors ({len(crawl['errors'])})"):
            st.dataframe(crawl["errors"], use_container_width=True)

    # Score breakdown across all 5 metrics
    st.subheader("Five SEO Metrics & Deterministic Weight Breakdown")
    breakdown_rows = [
        {
            "Metric": item.get("metric_name"),
            "Score": format_score_display(item.get("score")),
            "Original Weight": f"{item.get('original_weight', 0.0):.2f}",
            "Effective Weight": f"{item.get('effective_weight', 0.0):.4f}",
            "Included": "Yes" if item.get("included") else "No (N/A)",
            "Contribution": format_score_display(item.get("weighted_contribution")),
            "Exclusion Reason": item.get("exclusion_reason") or "—",
        }
        for item in (score_data.get("breakdown") or [])
    ]
    st.dataframe(breakdown_rows, use_container_width=True)

    # Detailed findings per metric
    st.subheader("Detailed Metric Findings")
    tabs = st.tabs(
        [
            "1. Title & Meta",
            "2. Broken Internal Links",
            "3. Indexability & Canonical",
            "4. H1 Structure",
            "5. Structured Data",
            "Crawled Pages",
        ]
    )

    with tabs[0]:
        tm = metrics.get("title_meta") or {}
        st.write(
            f"**Score:** {format_score_display(tm.get('score'))} | "
            f"**Title Pass Rate:** {format_score_display(tm.get('title_pass_rate'), '%')} | "
            f"**Meta Description Pass Rate:** {format_score_display(tm.get('meta_description_pass_rate'), '%')}"
        )
        tm_pages = [
            {
                "URL": p.get("url"),
                "Title Present": p.get("title_present"),
                "Title Length": p.get("title_length"),
                "Title Passes (30-60)": p.get("title_passes"),
                "Meta Desc Present": p.get("meta_description_present"),
                "Meta Desc Length": p.get("meta_description_length"),
                "Meta Desc Passes (70-160)": p.get("meta_description_passes"),
            }
            for p in (tm.get("pages") or [])
        ]
        if tm_pages:
            st.dataframe(tm_pages, use_container_width=True)
        else:
            st.info("No HTML pages were evaluated for Title and Meta Description.")

    with tabs[1]:
        st.write(
            f"**Score:** {format_score_display(broken_metric.get('score'))} | "
            f"**Mandatory Status:** {str(broken_metric.get('mandatory_status', 'na')).upper()} | "
            f"**Checked Link Occurrences:** {broken_metric.get('checked_occurrences', 0)} / {broken_metric.get('total_occurrences', 0)} | "
            f"**Unique Destinations Checked:** {broken_metric.get('unique_checked_destinations', crawl.get('unique_links_checked', 0))} / {broken_metric.get('unique_destinations', crawl.get('unique_destinations_discovered', 0))} | "
            f"**HTTP 4xx/5xx Occurrences:** {broken_metric.get('http_error_occurrences', 0)}"
        )
        broken_list = broken_metric.get("broken_links") or []
        if broken_list:
            st.dataframe(broken_list, use_container_width=True)
        elif broken_metric.get("checked_occurrences", 0) == 0:
            st.info("No internal links were checked.")
        else:
            st.success("Zero internal HTTP 4xx/5xx link errors observed.")

    with tabs[2]:
        idx = metrics.get("indexability") or {}
        st.write(
            f"**Score:** {format_score_display(idx.get('score'), '%')} "
            f"({format_rating_label(idx.get('rating'))}) | "
            f"**Passing:** {idx.get('passing_pages', 0)} / {idx.get('evaluated_pages', 0)}"
        )
        failing_idx = [
            {
                "URL": p.get("url"),
                "Has Noindex": p.get("has_noindex"),
                "Canonical Count": p.get("canonical_count"),
                "Canonical Valid": p.get("canonical_valid"),
                "Failure Reasons": "; ".join(p.get("failure_reasons") or []),
            }
            for p in (idx.get("failing_pages") or [])
        ]
        if failing_idx:
            st.dataframe(failing_idx, use_container_width=True)
        elif idx.get("evaluated_pages", 0) > 0:
            st.success("All evaluated HTML pages passed indexability and canonical hygiene checks.")
        else:
            st.info("No HTML pages were evaluated.")

    with tabs[3]:
        h1 = metrics.get("h1_structure") or {}
        st.write(
            f"**Score:** {format_score_display(h1.get('score'), '%')} "
            f"({format_rating_label(h1.get('rating'))}) | "
            f"**Passing:** {h1.get('passing_pages', 0)} / {h1.get('evaluated_pages', 0)}"
        )
        failing_h1 = [
            {
                "URL": p.get("url"),
                "H1 Elements": p.get("h1_count"),
                "Non-Empty H1s": p.get("non_empty_h1_count"),
                "Issue": p.get("issue"),
            }
            for p in (h1.get("failing_pages") or [])
        ]
        if failing_h1:
            st.dataframe(failing_h1, use_container_width=True)
        elif h1.get("evaluated_pages", 0) > 0:
            st.success("All evaluated HTML pages contain at least one non-empty H1 heading.")
        else:
            st.info("No HTML pages were evaluated.")

    with tabs[4]:
        sd = metrics.get("structured_data") or {}
        st.write(
            f"**Score:** {format_score_display(sd.get('score'), '%')} "
            f"({format_rating_label(sd.get('rating'))}) | "
            f"**Passing:** {sd.get('passing_pages', 0)} / {sd.get('evaluated_pages', 0)}"
        )
        sd_pages = [
            {
                "URL": p.get("url"),
                "Status": p.get("status"),
                "JSON-LD Scripts": p.get("script_count"),
                "Invalid JSON-LD": p.get("invalid_json_count"),
                "Detected @type": ", ".join(p.get("detected_types") or []) or "—",
            }
            for p in (sd.get("pages") or [])
        ]
        if sd_pages:
            st.dataframe(sd_pages, use_container_width=True)
        else:
            st.info("No HTML pages were evaluated.")

    with tabs[5]:
        page_rows = [
            {
                "Final URL": p.get("final_url"),
                "Status": p.get("status_code"),
                "HTML": p.get("is_html"),
                "Noindex": p.get("has_noindex"),
                "Canonical Valid": (p.get("canonical") or {}).get("is_valid"),
                "Internal Links": p.get("internal_links_count"),
            }
            for p in (audit.get("pages") or [])
        ]
        if page_rows:
            st.dataframe(page_rows, use_container_width=True)
        else:
            st.info("No pages were fetched.")

    st.divider()
    _render_recommendations(st, audit.get("recommendations"))


def main() -> None:
    """Render the Streamlit application."""
    import streamlit as st

    st.set_page_config(
        page_title="RSG AI Marketing Intelligence Assistant",
        layout="wide",
    )
    st.title("RSG AI Marketing Intelligence Assistant")
    st.write(
        "Audit a product website across five deterministic SEO metrics and receive "
        "a prioritized weekly action list grounded in crawl evidence."
    )

    api_url = get_api_base_url()
    st.caption(f"Backend API: `{api_url}`")

    with st.form("seo_audit_form"):
        col_url, col_pages = st.columns([3, 1])
        url_input = col_url.text_input(
            "Website URL",
            value="https://plausible.io/",
            placeholder="https://plausible.io/",
        )
        max_pages = col_pages.number_input(
            "Max Pages",
            min_value=1,
            max_value=MAX_ALLOWED_PAGES,
            value=DEFAULT_MAX_PAGES,
            step=1,
        )
        submitted = st.form_submit_button("Run SEO Audit")

    if submitted:
        is_valid, validation_error = validate_url_input(url_input)
        if not is_valid:
            st.error(validation_error)
        else:
            with st.spinner("Crawling website, evaluating SEO metrics, and generating report..."):
                try:
                    audit_data = request_seo_audit(
                        url=url_input,
                        max_pages=int(max_pages),
                        api_base_url=api_url,
                    )
                except FrontendAPIError as exc:
                    st.error(str(exc))
                else:
                    st.session_state["last_audit_result"] = audit_data

    if "last_audit_result" in st.session_state:
        _render_audit_report(st, st.session_state["last_audit_result"])


if __name__ == "__main__":
    main()
