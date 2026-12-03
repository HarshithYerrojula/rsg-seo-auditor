# Decisions

## Assumptions and Design Decisions — Why

- **Target website (`https://plausible.io/`):** Chosen because Plausible Analytics is a real MarTech/SaaS product with public product, pricing, docs, and blog pages—directly matching the marketing-manager use case.
- **Crawl boundary & static HTML assumption:** Used breadth-first traversal of same-host internal links to explore pages systematically without drifting onto external sites. Respected `robots.txt`, limited redirects to 5 validated hops, and skipped non-HTML assets. The audit evaluates the raw HTML returned by HTTP requests rather than rendering JavaScript.
- **Three custom metrics:** Chosen for marketing value and objective HTML measurement (Good / Needs Work / Poor bands are practical reporting heuristics for this project, not official Google ranking thresholds):
  - **Indexability & Canonical Hygiene:** No `noindex` (meta or `X-Robots-Tag`) and 1 `<link rel="canonical">` with a valid normalized HTTP(S) `href` (Good ≥ 90%, Needs Work 75–<90%, Poor < 75%). Hygiene check, not full Google canonical analysis.
  - **H1 Structure:** ≥ 1 non-empty `<h1>` (Good ≥ 90%, Needs Work 70–<90%, Poor < 70%).
  - **JSON-LD Structure:** Parseable JSON-LD with `@type`, including `@graph` (Good ≥ 70%, Needs Work 30–<70%, Poor < 30%). Checks presence, not rich-result eligibility.
- **Deterministic vs. LLM boundary:** Python (`app/metrics.py`, `app/scoring.py`, `build_factual_audit_summary()`) computes every metric, score, and factual summary. The LLM only prioritizes weekly actions, and Python validates cited URLs against actual failing sets per metric.
- **Lean architecture and no database:** Used FastAPI + Streamlit with plain Python and no agent framework. I skipped a database because this is a bounded request-response audit with no user accounts, scheduled jobs, or audit history; avoiding persistence eliminates unnecessary schema and migration overhead.

## Ambiguities in the Brief and How I Resolved Them

- **No crawl budget specified:** Defaulted BFS to `max_pages=25` (20 used in the final demo) and capped additional unvisited link checks at `max_link_checks=250` (254 total unique destinations checked in the 20-page demo; 264 in the 25-page run). Because queued URLs remained unvisited, both scores (`83.1` and `78.8`) are labeled **Provisional**.
- - **Overall SEO scoring:** I used a weighted score to combine the five deterministic metrics into one interpretable audit result. Title/Meta and Broken Internal Links receive 25% each because they represent direct page-level and navigation issues. Indexability/Canonical Hygiene receives 20% because it concerns whether pages can be indexed and how their preferred URLs are identified. H1 Structure and Structured Data receive 15% each as supporting content-structure and machine-readable signals. The score is `0.25T + 0.25L + 0.20I + 0.15H + 0.15D`, rounded to one decimal place. Each metric is normalized to 0–100 using evaluated HTML pages, or checked link occurrences for `L`. If a metric is N/A, it is excluded and the remaining weights are renormalized rather than treating missing data as a perfect score. This is a project-defined heuristic for summarizing audit findings, not an official Google ranking score.
- **Ambiguous link outcomes (`403`/`429`, timeouts, `robots.txt`):** Kept `403`/`429` inside `4xx` errors for the mandatory broken-link rule while labeling them `restricted_or_rate_limited`. Timeouts are `unchecked` and `robots.txt`-disallowed links are skipped as `disallowed_by_robots`; both trigger `Provisional` without faking `404` or `200`.
- **Link occurrences vs. unique destinations:** Cached HTTP checks per unique destination to avoid duplicate requests, then expanded results into all `(source, destination)` occurrences. The mandatory zero-broken-links pass/fail flag is shown separately so a high rate never hides a broken link.
- **SSRF protection:** Validated resolved IPs and each redirect hop manually (`allow_redirects=False`) to block private/loopback networks, including handling the `/96` NAT64 prefix observed on my network so public targets remained reachable.

## Three Choices I Would Most Want to Revisit

1. **Occurrence-based broken-link scoring:** Across 1,300+ occurrences, one broken link still scores `99.9%`. Keeping the mandatory pass/fail flag separate mitigates this, but a penalty on unique broken URLs would make broken links hit the numeric score more clearly.
2. **Static HTML crawling (`requests`) vs. JS rendering:** Fast and simple for server-rendered pages, but cannot render client-side SPAs. I would consider optional headless browser rendering for JavaScript-heavy sites.
3. **Crawl coverage and provisional scoring:** Moving from 20 pages (`83.1`) to 25 pages (`78.8`) uncovered additional issues. I would revisit configurable crawl budgets and sitemap-guided sampling so marketers can better judge how representative the score is.
