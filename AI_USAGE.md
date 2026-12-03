# AI Usage

## Which AI Tools I Used

- **ChatGPT, Claude, and Gemini:** Used before coding to analyze the brief, research SEO metric options, compare architectural trade-offs, and draft milestone instructions for the coding agent. I made the final choice of metrics, thresholds, and scoring weights myself.
- **Antigravity:** Used as a milestone-based coding agent to implement modules and draft `pytest` tests.
- **Kilo Code:** Used for folder-level codebase summarization and reviewing module structure.
- **Google NotebookLM:** Used to review reference AI agent courses (Andrew Ng and Krish Naik) to decide whether an agent framework was needed (I chose plain Python instead).
- **LLM API (`app/llm.py`):** Used inside the app strictly to turn crawler findings into a short, prioritized weekly action list.

## How I Directed the Work

I did not start by asking the agent to build the whole app. I locked one core rule first: **the AI never produces a number—Python calculates every metric, score, and factual summary in a separate layer.** I wrote a detailed brief for Antigravity, required a plan before any code, rejected weak suggestions, built one milestone at a time, reviewed every diff, ran `pytest` locally, and made all Git commits myself.

## Specific Cases Where AI Was Wrong (and How I Caught Them)

1. **Poor SEO metric and HTTP error handling:** Gemini proposed using `Google-Extended` as an AI Overviews signal, penalizing missing `/llms.txt`, and excluding `403`/`429` from broken links. I checked Google's documentation and the assignment's `4xx`/`5xx` rule, removed the unsupported AI-search signals, and counted `403`/`429` as `4xx` with a `restricted_or_rate_limited` label.
2. **SSRF validation rejected a public NAT64 address:** During a live test against `https://plausible.io/`, the crawler blocked a public destination. I inspected the resolved address and identified the `/96` NAT64 prefix (`64:ff9b::/96`), which the generated validation logic did not handle. I updated `app/crawler.py` to unwrap the embedded IPv4 address while continuing to block private and loopback destinations, and added regression tests.
3. **HTML title parsing bug:** While reviewing `app/metrics.py`, I noticed that generic `<title>` extraction could capture an inline `<svg><title>` icon label instead of the document title. I restricted extraction to `<head>`, excluded `<svg>` title elements, and added a regression test.
4. **System prompt and unvalidated LLM summary:** While reviewing `app/llm.py`, I tightened `SYSTEM_PROMPT` against prompt injection and metric-field mixing, and replaced the LLM's free-text summary with deterministic `build_factual_audit_summary()` in Python so the model cannot misstate page counts, scores, or the `Provisional` status.

## One Part I Chose to Check Without AI (and Why)

I manually inspected the raw HTML (via `curl`) of three crawled `plausible.io` pages (`/`, `/blog`, and `/tools`) and cross-checked their actual `<title>` and `<meta name="description">` lengths (`75/151`, `40/126`, `48/135`), canonical tags, and JSON-LD script blocks directly against my app's audit output.

I did this without AI because the coding agent wrote both the parsing logic and the unit tests—so passing tests alone could not rule out a shared assumption bug between the code and fixtures. Comparing the app's report against live page source confirmed the extractor was reading real HTML accurately.

## What I Would Improve With One More Day

- **Sitemap-guided crawl prioritization:** Parse `sitemap.xml` before BFS crawling so the 25-page budget prioritizes key product and landing pages instead of arbitrary link order, and report clearer site-wide coverage.
- **Optional Playwright rendering for SPAs:** Keep `requests` + BeautifulSoup as the fast default, but add an opt-in headless browser mode for JavaScript-rendered pages that return incomplete static HTML.
- **Clean up `_LLMRawPayload.summary`:** Remove the now-unused `summary` field from `SYSTEM_PROMPT` and `_LLMRawPayload` in `app/llm.py` since `build_factual_audit_summary()` handles it deterministically, saving output tokens.
- **GitHub Actions CI:** Add a workflow to run the 50 offline `pytest` tests automatically on every push.
