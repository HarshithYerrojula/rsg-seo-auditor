"""FastAPI backend exposing health and deterministic SEO audit endpoints."""

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
import requests

from app.crawler import (
    DEFAULT_MAX_PAGES,
    BlockedURLError,
    DNSResolutionError,
    URLValidationError,
    crawl_website,
    validate_seed_url,
)
from app.llm import generate_recommendations
from app.models import AuditResponse
from app.service import CrawlerFn, RecommenderFn, run_seo_audit

MAX_ALLOWED_PAGES = 100


class AuditRequest(BaseModel):
    """Request payload for running a bounded SEO audit."""

    url: str = Field(..., description="Public HTTP or HTTPS starting URL to audit.")
    max_pages: int = Field(
        default=DEFAULT_MAX_PAGES,
        ge=1,
        le=MAX_ALLOWED_PAGES,
        description="Maximum number of pages to crawl (1 to 100).",
    )

    @field_validator("url")
    @classmethod
    def validate_url_format(cls, value: str) -> str:
        """Validate URL syntax and HTTP(S) scheme without bypassing SSRF checks."""
        return validate_seed_url(value)


def get_crawler() -> CrawlerFn:
    """Dependency returning the bounded website crawler function."""
    return crawl_website


def get_recommender() -> RecommenderFn:
    """Dependency returning the LLM recommendation generator."""
    return generate_recommendations


app = FastAPI(
    title="RSG AI Marketing Intelligence Assistant",
    version="0.1.0",
    description="Deterministic SEO auditing API.",
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, __: Exception) -> JSONResponse:
    """Return a clean JSON error without exposing internal stack traces."""
    return JSONResponse(
        status_code=500,
        content={
            "error": "internal_server_error",
            "detail": "An unexpected error occurred while processing the request.",
        },
    )


@app.get("/health")
def health_check() -> dict[str, str]:
    """Basic service health check."""
    return {"status": "ok"}


@app.post("/audit", response_model=AuditResponse)
def audit_website(
    payload: AuditRequest,
    crawler_fn: CrawlerFn = Depends(get_crawler),
    recommender_fn: RecommenderFn = Depends(get_recommender),
) -> AuditResponse | JSONResponse:
    """Crawl a target URL and return deterministic SEO metrics, score, and optional advice."""
    try:
        return run_seo_audit(
            url=payload.url,
            max_pages=payload.max_pages,
            crawler_fn=crawler_fn,
            recommender_fn=recommender_fn,
        )
    except URLValidationError as exc:
        return JSONResponse(
            status_code=422,
            content={"error": "invalid_url", "detail": str(exc)},
        )
    except BlockedURLError as exc:
        return JSONResponse(
            status_code=400,
            content={"error": "blocked_url", "detail": str(exc)},
        )
    except DNSResolutionError as exc:
        return JSONResponse(
            status_code=502,
            content={"error": "dns_resolution_failed", "detail": str(exc)},
        )
    except requests.RequestException as exc:
        return JSONResponse(
            status_code=502,
            content={
                "error": "crawl_network_error",
                "detail": f"Network error while auditing target website: {type(exc).__name__}",
            },
        )
