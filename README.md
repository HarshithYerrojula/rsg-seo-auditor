# RSG AI Marketing Intelligence Assistant

A Python SEO auditing application that crawls a product website within safe bounds, computes five deterministic SEO metrics and an overall score (0–100), and optionally uses an LLM to translate verified findings into a prioritized weekly action plan.

## Current Features
- **Bounded, SSRF-safe crawler** (`app/crawler.py`): validates URLs, blocks localhost/private IPs (including redirect targets), respects `robots.txt`, enforces `max_pages` (default `25`), deduplicates visited destinations, and verifies internal links while preserving every source-page occurrence.
- **Five deterministic SEO metrics** (`app/metrics.py`):
  1. Title (30–60 chars) and Meta Description (70–160 chars)
  2. Broken Internal Links (all `4xx`/`5xx`, labeling `403`/`429` separately as access-restricted/rate-limited; mandatory pass requires `0` errors)
  3. Indexability and Canonical Hygiene (no `noindex` and exactly one valid canonical URL)
  4. H1 Structure (at least one non-empty `<h1>`)
  5. Structured Data / JSON-LD (valid JSON-LD with `@type`, supporting `@graph`)
- **Deterministic weighted score** (`app/scoring.py`): computes `0.25T + 0.25L + 0.20I + 0.15H + 0.15D`, renormalizes weights when any metric is `N/A`, and qualifies audits as `complete`, `provisional`, or `na`.
- **FastAPI REST backend** (`app/api.py`): exposes `GET /health` and `POST /audit`.
- **Optional LLM advisory layer** (`app/llm.py`): generates schema-validated, evidence-grounded weekly actions with prompt-injection defenses and graceful fallback when no API key is configured.
- **Streamlit frontend** (`frontend.py`): submits audit requests to FastAPI and displays scores, coverage, detailed findings, broken links, and recommendations.

## Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Configure `.env` if you want LLM recommendations enabled (optional — deterministic audits work without an API key):
```env
LLM_API_KEY=your_api_key_here
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
SEO_AUDITOR_API_URL=http://127.0.0.1:8000
```

## Running the Application (Separate Terminals)

**Terminal 1 — FastAPI Backend:**
```bash
uvicorn app.api:app --reload
```
Verify the backend is running at `http://127.0.0.1:8000/health`.

**Terminal 2 — Streamlit Frontend:**
```bash
streamlit run frontend.py
```
Open the local URL printed by Streamlit (typically `http://localhost:8501`), enter a website URL (e.g., `https://plausible.io/`), select `Max Pages`, and click **Run SEO Audit**.

## Running Tests
```bash
python3 -m pytest -v
```
*(If using a system environment with `pytest < 7` and a global `anyio` plugin conflict, run `python3 -m pytest -p no:anyio -v`.)*
