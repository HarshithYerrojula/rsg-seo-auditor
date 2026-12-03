# RESULTS.md

# SEO Audit Results

**Audit date:** December 3, 2026  
**Website audited:** [https://plausible.io/](https://plausible.io/)  
**Product:** Plausible Analytics  
**Primary demo audit:** 20-page crawl  
**Audit status:** Provisional

## 1. Website Chosen and Why

I chose [Plausible Analytics](https://plausible.io/), a web analytics product, because it is relevant to the marketing technology domain. Its public product, feature, and customer-focused pages provide a practical example of auditing the SEO signals that a marketing team may review when evaluating its website.

I wanted to test the application on a real product website rather than only on a small sample site. This allowed me to evaluate how the crawler, SEO metrics, link checker, scoring system, and AI-generated recommendations work together on a practical example.

The audit was performed using the AI Marketing Intelligence Assistant developed for this assessment.

## 2. Overall SEO Report — Final Demo Run

The following results correspond to the 20-page audit captured in the final demo recording.

**Overall SEO score: 83.1 / 100**

The application calculates the overall score using deterministic metric results and configured weights.

| SEO Metric | Score | Rating / Status |
|---|---:|---|
| Title and Meta Description | 32.5 / 100 | Main improvement area |
| Broken Internal Links | 100.0 / 100 | Mandatory rule passed |
| Indexability and Canonical | 100.0 / 100 | All evaluated pages passed |
| H1 Structure | 100.0 / 100 | All evaluated pages passed |
| Structured Data / JSON-LD | 100.0 / 100 | All evaluated pages passed |

The mandatory broken-link rule passed because zero internal HTTP 4xx/5xx link occurrences were observed among the checked links.

The weakest metric was Title and Meta Description, indicating that title and meta description lengths were the main areas requiring review in this run.

## 3. Metric Findings — Final Demo Run

### 3.1 Title and Meta Description

**Score: 32.5 / 100**

- Title tag pass rate: 15.0%
- Meta description pass rate: 50.0%
- Title length target: 30–60 characters
- Meta description length target: 70–160 characters

The results indicate that many evaluated pages had title tags or meta descriptions outside the application's configured character-length ranges.

The application identified the following pages for title-length review:

- https://plausible.io/
- https://plausible.io/enterprise-web-analytics
- https://plausible.io/eu-hosted-web-analytics
- https://plausible.io/for-bloggers-creators
- https://plausible.io/for-ecommerce
- https://plausible.io/for-freelancers-agencies
- https://plausible.io/for-public-sector
- https://plausible.io/for-saas
- https://plausible.io/lightweight-web-analytics
- https://plausible.io/migrate-from-google-analytics

The application identified the following pages for meta-description review:

- https://plausible.io/docs
- https://plausible.io/enterprise-web-analytics
- https://plausible.io/for-ecommerce
- https://plausible.io/for-public-sector
- https://plausible.io/lightweight-web-analytics
- https://plausible.io/open-source-website-analytics
- https://plausible.io/privacy-focused-web-analytics
- https://plausible.io/simple-web-analytics
- https://plausible.io/vs-cloudflare-web-analytics
- https://plausible.io/white-label-web-analytics

These URLs are examples identified by the application for review. The character-length thresholds are project-defined audit heuristics.

### 3.2 Broken Internal Links

**Score: 100.0 / 100 — Mandatory rule passed**

| Link Check | Result |
|---|---:|
| Link occurrences checked | 1,308 / 1,308 |
| Unique destinations checked | 254 / 254 |
| HTTP 4xx/5xx link occurrences | 0 |
| Link-check coverage | 100.0% |

The application observed zero internal HTTP 4xx/5xx link occurrences among the checked links.

The mandatory broken-link rule therefore passed for the links discovered on the evaluated pages.

### 3.3 Indexability and Canonical

**Score: 100.0 / 100**

All 20 evaluated HTML pages passed the application's indexability and canonical hygiene checks.

A page passes this metric when it is not marked `noindex` and has exactly one valid canonical URL, according to the application's configured checks.

### 3.4 H1 Structure

**Score: 100.0 / 100**

All 20 evaluated HTML pages contained at least one non-empty H1 heading.

### 3.5 Structured Data / JSON-LD

**Score: 100.0 / 100**

All 20 evaluated HTML pages passed the application's structured-data qualification checks.

The application detected qualifying JSON-LD structured data, including supported `@type` values and nested `@graph` structures.

## 4. Crawl Coverage and Limitations — Final Demo Run

| Crawl Detail | Result |
|---|---:|
| Pages fetched | 20 |
| Pages successfully evaluated | 20 |
| Pages failed | 0 |
| Configured maximum pages | 20 |
| Unique destinations discovered | 254 |
| Unique destinations checked | 254 |
| Link occurrences discovered | 1,308 |
| Link occurrences checked | 1,308 |
| Link-check coverage | 100.0% |
| Robots.txt | Found |
| Robots-disallowed occurrences | 0 |
| Unchecked link occurrences | 0 |
| URLs remaining in crawl queue | 234 |

The crawler stopped after reaching the configured maximum of 20 pages while 234 discovered URLs remained in the queue.

Therefore, the overall score is provisional and should not be interpreted as a complete website-wide audit.

The 100% link-check coverage refers to the link occurrences discovered on the pages that were crawled. It does not mean that every page on the website was evaluated.

## 5. Additional Audit Findings — 25-Page Run

I also performed an earlier audit using a configured maximum of 25 pages. This run produced an overall score of **78.8 / 100** and provides additional examples of metric failures that were not present in the final 20-page demo run.

This is a separate audit run. Its metric scores and crawl counts are not combined with the 20-page demo results.

### 5.1 Overall Results

| SEO Metric | Score | Rating / Status |
|---|---:|---|
| Title and Meta Description | 40.0 / 100 | Poor |
| Broken Internal Links | 100.0 / 100 | Mandatory rule passed |
| Indexability and Canonical | 84.0 / 100 | Needs Work |
| H1 Structure | 96.0 / 100 | Good |
| Structured Data / JSON-LD | 84.0 / 100 | Good |
| **Overall SEO Score** | **78.8 / 100** | **Provisional** |

The main difference in this run was that the application identified failures in Indexability and Canonical, H1 Structure, and Structured Data / JSON-LD.

### 5.2 Title and Meta Description

**Score: 40.0 / 100**

- Title tag pass rate: 20%
- Meta description pass rate: 60%
- Title length target: 30–60 characters
- Meta description length target: 70–160 characters

Sample page-level findings from this run:

| Page | Title Length | Title Result | Meta Description Length | Meta Result |
|---|---:|---|---:|---|
| `/` | 75 | Fail | 151 | Pass |
| `/simple-web-analytics` | 79 | Fail | 169 | Fail |
| `/lightweight-web-analytics` | 79 | Fail | 162 | Fail |
| `/blog` | 40 | Pass | 126 | Pass |
| `/tools` | 48 | Pass | 135 | Pass |

Pass/fail is based on the application's configured character-length ranges. These examples are a sample of the crawled pages, not the complete metric dataset.

### 5.3 Broken Internal Links

**Score: 100.0 / 100 — Mandatory rule passed**

| Link Check | Result |
|---|---:|
| Link occurrences checked | 1,456 / 1,456 |
| Unique destinations checked | 264 / 264 |
| HTTP 4xx/5xx link occurrences | 0 |
| Link-check coverage | 100.0% |

The application observed zero internal HTTP 4xx/5xx link occurrences among the checked links in this run.

### 5.4 Indexability and Canonical

**Score: 84.0 / 100 — Needs Work**

- Passing pages: 21 / 25
- Flagged pages: 4

The application flagged four pages for indexability or canonical hygiene issues.

These findings indicate that some evaluated pages did not satisfy the application's configured checks. The flagged pages should be reviewed against the website's intended indexing policy before making changes.

### 5.5 H1 Structure

**Score: 96.0 / 100 — Good**

- Passing pages: 24 / 25
- Flagged pages: 1

The application flagged the following URL for having no H1 heading:

https://plausible.io/plausible.io

This URL was an outlier in the audit and should be investigated to determine whether it represents an intended page or an unintended URL.

### 5.6 Structured Data / JSON-LD

**Score: 84.0 / 100 — Good**

- Passing pages: 21 / 25
- Flagged pages: 4

The application identified four pages without qualifying JSON-LD structured data.

Missing structured data is not automatically a defect for every page type. The flagged pages should be reviewed to determine whether structured data is appropriate for their purpose.

### 5.7 Crawl Coverage — 25-Page Run

| Crawl Detail | Result |
|---|---:|
| Pages fetched | 25 |
| Pages successfully evaluated | 25 |
| Pages failed | 0 |
| Configured maximum pages | 25 |
| Unique destinations discovered | 264 |
| Unique destinations checked | 264 |
| Link occurrences discovered | 1,456 |
| Link occurrences checked | 1,456 |
| Link-check coverage | 100.0% |
| Robots.txt | Found |
| Robots-disallowed occurrences | 0 |
| Unchecked link occurrences | 0 |
| URLs remaining in crawl queue | 238 |

The crawler reached the configured 25-page limit with 238 discovered URLs remaining in the queue. This run was also provisional.

The application recorded that:

`https://plausible.io/status`

redirected to:

`https://status.plausible.io/`

Because the destination was outside the exact `plausible.io` hostname boundary, the application reported it as a crawl warning.

## 6. Custom Metric Definitions

The following three metrics were selected in addition to the mandatory title/meta and broken-link metrics.

| Custom Metric | Business Value | Measurement | Good / Needs Work / Poor |
|---|---|---|---|
| Indexability and Canonical Hygiene | Helps identify pages that may be unintentionally excluded from search indexing or have unclear canonical signals. | A page passes when it is not marked `noindex` and has exactly one valid canonical URL. The metric score is the percentage of passing evaluated pages. | Good: ≥90%; Needs Work: 75% to <90%; Poor: <75%. |
| H1 Structure | Helps identify pages with a missing or empty primary heading, which can weaken content hierarchy and clarity. | A page passes when it contains at least one non-empty H1 heading. The metric score is the percentage of passing evaluated pages. | Good: ≥90%; Needs Work: 70% to <90%; Poor: <70%. |
| Structured Data / JSON-LD | Helps identify pages that may be missing structured information useful to search engines and other content consumers. | A page passes when qualifying JSON-LD is detected with an `@type`, including supported nested `@graph` structures. The metric score is the percentage of passing evaluated pages. | Good: ≥70%; Needs Work: 30% to <70%; Poor: <30%. |

These thresholds and metric definitions are project-selected audit heuristics. They are not presented as official Google ranking factors or ranking thresholds.

## 7. Overall Score Calculation

The application uses the following configured weights:

| Metric | Score | Weight | Weighted Contribution |
|---|---:|---:|---:|
| Title and Meta Description | 32.5 | 25% | 8.1 |
| Broken Internal Links | 100.0 | 25% | 25.0 |
| Indexability and Canonical | 100.0 | 20% | 20.0 |
| H1 Structure | 100.0 | 15% | 15.0 |
| Structured Data / JSON-LD | 100.0 | 15% | 15.0 |
| **Overall** | | **100%** | **83.1 / 100** |

Calculation:

`8.1 + 25.0 + 20.0 + 15.0 + 15.0 = 83.1`

The metric weights are project-defined choices for producing a combined audit score. They are not official Google ranking weights.

For comparison, the separate 25-page audit used the same configured weights and produced an overall score of 78.8 / 100.

## 8. Prioritized Actions Suggested by the App

The application generated the following advisory recommendations based on the audit findings:

1. **Review title tags** on important product and landing pages whose lengths fall outside the configured range.
2. **Review meta descriptions** that are missing or fall outside the configured range.
3. **Review indexability and canonical findings** from the 25-page run to confirm that flagged pages follow the website's intended indexing policy.
4. **Investigate the outlier URL** `https://plausible.io/plausible.io` for its missing H1 and related SEO findings.
5. **Review structured data findings** from the 25-page run and determine whether JSON-LD should be present on the flagged pages.

These recommendations are AI-generated and advisory. The metric values, pass rates, and overall scores are calculated by the application's deterministic crawler and scoring logic, not generated by the LLM.

## 9. Conclusion

The final demo audit achieved an overall score of **83.1 / 100** and passed the mandatory broken internal link rule for the links checked.

In the final 20-page run, Title and Meta Description was the main area requiring improvement, while the other four evaluated metrics received full scores.

The additional 25-page audit provided further examples of indexability, H1, and structured-data findings. These separate results help illustrate how the application identifies and reports metric failures.

Both audits were provisional because the crawler reached its configured page limit before completing the crawl. The results should therefore be interpreted as audits of the evaluated pages rather than complete website-wide assessments.
