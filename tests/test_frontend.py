"""Offline unit tests for frontend formatting, validation, and API error handling."""

import json
from typing import Any

import pytest
import requests

from frontend import (
    API_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_API_BASE_URL,
    FrontendAPIError,
    extract_api_error_message,
    format_mandatory_link_status,
    format_qualification,
    format_recommendation_status,
    format_score_display,
    get_api_base_url,
    request_seo_audit,
    validate_url_input,
)


class _StubResponse:
    def __init__(self, status_code: int, body: Any = None, raw_text: str = "") -> None:
        self.status_code = status_code
        self._body = body
        self.text = raw_text

    def json(self) -> Any:
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def test_validate_url_input_checks_basic_scheme_and_host() -> None:
    assert validate_url_input("https://plausible.io/") == (True, None)
    assert validate_url_input("http://example.com/pricing") == (True, None)

    for bad in ["", "   ", "plausible.io", "ftp://example.com", "https://"]:
        valid, err = validate_url_input(bad)
        assert valid is False
        assert err is not None


def test_get_api_base_url_uses_env_or_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SEO_AUDITOR_API_URL", raising=False)
    assert get_api_base_url() == DEFAULT_API_BASE_URL

    monkeypatch.setenv("SEO_AUDITOR_API_URL", "http://localhost:9000/")
    assert get_api_base_url() == "http://localhost:9000"


def test_formatting_helpers_never_convert_na_to_zero() -> None:
    assert format_score_display(None) == "N/A"
    assert format_score_display(None, " / 100") == "N/A"
    assert format_score_display(87.0, " / 100") == "87.0 / 100"

    assert format_qualification({"score_qualification": "complete"}) == ("Complete Audit", "success")
    assert format_qualification({"score_qualification": "provisional"}) == (
        "Provisional (Incomplete Coverage)",
        "warning",
    )
    assert format_qualification({"score_qualification": "na"}) == (
        "N/A (No Metrics Evaluated)",
        "info",
    )

    assert format_mandatory_link_status({"mandatory_broken_link_status": "pass"})[0].startswith("PASS")
    assert format_mandatory_link_status(
        {"mandatory_broken_link_status": "fail", "http_error_occurrences": 3}
    ) == ("FAIL (3 HTTP 4xx/5xx link occurrence(s))", "error")
    assert format_mandatory_link_status({"mandatory_broken_link_status": "na"})[0].startswith("N/A")

    assert format_recommendation_status({"status": "skipped_missing_api_key"})[1] == "info"
    assert format_recommendation_status({"status": "failed_llm_request"})[1] == "warning"
    assert format_recommendation_status({"status": "available", "summary": "Fix 404s."}) == (
        "Fix 404s.",
        "success",
    )


def test_extract_api_error_message_handles_json_and_non_json() -> None:
    resp_422 = _StubResponse(
        422,
        body={"detail": [{"msg": "Value error, Unsupported URL scheme"}]},
    )
    assert "Unsupported URL scheme" in extract_api_error_message(resp_422)  # type: ignore[arg-type]

    resp_400 = _StubResponse(400, body={"error": "blocked_url", "detail": "Blocked localhost"})
    assert extract_api_error_message(resp_400) == "HTTP 400: Blocked localhost"  # type: ignore[arg-type]

    resp_plain = _StubResponse(502, body=ValueError("not json"))
    assert extract_api_error_message(resp_plain) == "Backend returned HTTP 502."  # type: ignore[arg-type]


def test_request_seo_audit_success_and_error_handling() -> None:
    captured: dict[str, Any] = {}

    def fake_post(url: str, json: dict[str, Any], timeout: float) -> _StubResponse:
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return _StubResponse(200, body={"score": {"overall_score": 87.0}})

    result = request_seo_audit(
        "  https://example.test/  ",
        25,
        api_base_url="http://127.0.0.1:8000/",
        post_fn=fake_post,  # type: ignore[arg-type]
    )
    assert result["score"]["overall_score"] == 87.0
    assert captured["url"] == "http://127.0.0.1:8000/audit"
    assert captured["json"] == {"url": "https://example.test/", "max_pages": 25}

    def conn_error(*_: Any, **__: Any) -> _StubResponse:
        raise requests.ConnectionError("refused")

    with pytest.raises(FrontendAPIError, match="Could not connect"):
        request_seo_audit("https://example.test/", 10, post_fn=conn_error)  # type: ignore[arg-type]

    def timeout_error(*_: Any, **__: Any) -> _StubResponse:
        raise requests.Timeout("slow")

    with pytest.raises(FrontendAPIError, match="timed out"):
        request_seo_audit("https://example.test/", 10, post_fn=timeout_error)  # type: ignore[arg-type]

    def bad_status(*_: Any, **__: Any) -> _StubResponse:
        return _StubResponse(400, body={"detail": "Access to non-public IP is blocked."})

    with pytest.raises(FrontendAPIError, match="Access to non-public IP is blocked"):
        request_seo_audit("http://127.0.0.1/", 10, post_fn=bad_status)  # type: ignore[arg-type]

    def invalid_json(*_: Any, **__: Any) -> _StubResponse:
        return _StubResponse(200, body=json.JSONDecodeError("bad", "", 0))

    with pytest.raises(FrontendAPIError, match="invalid JSON"):
        request_seo_audit("https://example.test/", 10, post_fn=invalid_json)  # type: ignore[arg-type]


def test_frontend_timeout_margin_for_bounded_crawls() -> None:
    assert API_REQUEST_TIMEOUT_SECONDS >= 300.0
