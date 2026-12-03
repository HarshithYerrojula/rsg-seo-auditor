# RSG AI Marketing Intelligence Assistant

A Python-based SEO auditing application that crawls a website within safe limits, evaluates five deterministic SEO metrics, and calculates an overall SEO score. An optional LLM layer converts verified audit findings into a prioritized action plan.

The application separates **deterministic analysis from AI-generated recommendations**: Python calculates the metrics and score; the LLM does not calculate or modify them.

## Features

### Bounded Website Crawler
- Crawls internal pages up to a configurable page limit.
- Validates URLs and blocks localhost and private IP addresses, including redirect targets.
- Respects `robots.txt`.
- Avoids revisiting duplicate destinations.
- Checks internal links and records their source-page occurrences.

### Five Deterministic SEO Metrics

1. **Title and Meta Description**
   Checks title and meta description presence and length.

2. **Broken Internal Links**
   Detects HTTP `4xx` and `5xx` responses. `403` and `429` responses are identified separately as access-restricted or rate-limited. The mandatory pass condition requires zero broken-link errors.

3. **Indexability and Canonical Hygiene**
   Checks `noindex` directives and canonical URL validity.

4. **H1 Structure**
   Checks for at least one non-empty H1 heading.

5. **Structured Data / JSON-LD**
   Checks JSON-LD structured data for valid JSON and required type information, including support for `@graph`.

### Deterministic SEO Score

The overall score is calculated in Python using the following weighted formula:

\[
S = 0.25T + 0.25L + 0.20I + 0.15H + 0.15D
\]

Where:

- `T` = Title and Meta Description
- `L` = Broken Internal Links
- `I` = Indexability and Canonical Hygiene
- `H` = H1 Structure
- `D` = Structured Data

When a metric is not applicable, the score renormalizes the remaining weights. Audit results are classified as `complete`, `provisional`, or `na` depending on available coverage and scoring eligibility.

### AI-Powered Recommendations
- Uses an LLM to generate prioritized weekly SEO actions.
- Recommendations are grounded in the deterministic audit findings.
- Uses schema validation and evidence checks.
- Includes prompt-injection defenses for untrusted webpage content.
- Does not allow the LLM to calculate or change SEO metrics or scores.
- Supports deterministic auditing when LLM configuration is unavailable.

## Architecture

```text
                 User
                  |
                  v
          Streamlit Frontend
             frontend.py
                  |
                  v
           FastAPI Backend
             app/api.py
                  |
                  v
          Audit Service Layer
            app/service.py
                  |
          +-------+--------+
          |                |
          v                v
    Website Crawler   SEO Metrics
    app/crawler.py    app/metrics.py
          |                |
          +-------+--------+
                  |
                  v
         Deterministic Scoring
           app/scoring.py
                  |
                  v
          Verified Audit Results
                  |
                  v
         Optional LLM Advisory
             app/llm.py
                  |
                  v
       Prioritized Recommendations
```

## Technology Stack

- **Language:** Python
- **Backend:** FastAPI
- **Frontend:** Streamlit
- **HTML Parsing:** BeautifulSoup
- **Data Validation:** Pydantic
- **LLM Integration:** OpenAI-compatible API
- **Testing:** Pytest

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/HarshithYerrojula/rsg-seo-auditor.git
cd rsg-seo-auditor
```

### 2. Create and activate a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

4. Configure environment variables

Create a local environment file:

cp .env.example .env

LLM recommendations are optional. The application uses an OpenAI-compatible Chat Completions API. Configure the following values in .env to enable recommendations.

Default configuration (OpenAI):

LLM_API_KEY=your_api_key_here
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
SEO_AUDITOR_API_URL=http://127.0.0.1:8000

Google Gemini configuration:

To use Gemini through its OpenAI-compatible endpoint, configure:

LLM_API_KEY=your_gemini_api_key_here
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-3.5-flash-lite
SEO_AUDITOR_API_URL=http://127.0.0.1:8000

Use the API key and model corresponding to your configured provider. The application also supports OPENAI_API_KEY as a fallback for OpenAI configurations.

Do not commit .env or expose API keys.

If the LLM API key is missing or the recommendation request fails, the deterministic SEO audit still returns its metrics, overall score, and factual audit summary.

## Running the Application

Run the backend and frontend in separate terminals.

### Terminal 1: FastAPI Backend

Activate the virtual environment, then run:

```bash
uvicorn app.api:app --reload
```

The backend runs at:

```text
http://127.0.0.1:8000
```

Check the health endpoint:

```bash
curl http://127.0.0.1:8000/health
```

Interactive API documentation is available at:

```text
http://127.0.0.1:8000/docs
```

### Terminal 2: Streamlit Frontend

Activate the same virtual environment, then run:

```bash
streamlit run frontend.py
```

Open the local URL shown in the terminal, usually:

```text
http://localhost:8501
```

Enter a website URL, choose the maximum number of pages to crawl, and run the SEO audit.

## Running Tests

Activate the virtual environment and run:

```bash
python -m pytest -v
```

The test suite covers crawler behavior, SEO metrics, frontend behavior, API/service logic, and LLM recommendation safeguards.

## Example Audit

The project audit report and selected website are documented in [`RESULTS.md`](RESULTS.md).

## Project Documentation

- [`RESULTS.md`](RESULTS.md) — selected website and audit results
- [`DECISIONS.md`](DECISIONS.md) — assumptions, design decisions, and items to revisit
- [`AI_USAGE.md`](AI_USAGE.md) — AI tools used, mistakes identified, and independent verification

## Important Design Principle

The system uses AI as an advisory layer, not as the source of truth for SEO measurements.

The crawler gathers website evidence, Python computes the metrics and score, and the LLM helps prioritize actions based on those results. This separation makes the audit more reproducible, testable, and resistant to unsupported AI-generated claims.

## Demo

Duration: 3 minutes 40 seconds

[▶ Watch the project demonstration](./demo.webm)

The demonstration shows the website audit workflow, deterministic SEO metrics, overall score, and AI-generated recommendations.

Demo timeline:

0:00–2:08 — Starting the audit and waiting for the bounded website crawl and analysis to complete.

2:08–3:40 — Audit results appear and are explored, including the SEO metrics, score, and recommendations.

The audit runs against a live website, so execution time depends on the target website's response time, crawl size, and network conditions.
