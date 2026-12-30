# IndexRadar 14-Point SEO & GEO Scoring Rubric

This rubric mirrors the exact scoring logic implemented in `backend/auditor.py` and `backend/config.py` of [IndexRadar](https://github.com/nghqqa/indexradar). Total score is **`SEO (50) + GEO (50) = 100`**.

If the homepage returns a non-`200` HTTP status (or fails to connect), **both scores are `0`** and a single `P0` `availability` issue is raised.

---

## Part 1: Technical SEO (50 Points)

| # | Check | Max | Pass Criteria | Warn / Partial Criteria | Fail Criteria (`0` pts) |
| :- | :--- | :-: | :--- | :--- | :--- |
| 1 | **Title & Meta Description** | **10** | `<title>` 8–80 chars (`+5`) AND `<meta name="description">` ≥35 chars (`+5`) | `<title>` present but <8 or >80 chars (`+3`, P2) | Missing `<title>` (`+0`, P0) or missing/short description <35 chars (`+0`, P0) |
| 2 | **Canonical Link** | **5** | `<link rel="canonical" href="...">` present (`+5`) | — | Missing canonical (`+0`, P1) |
| 3 | **H1 Structure** | **3** | Exactly 1 non-empty `<h1>` (`+3`) | More than 1 `<h1>` (`+1`, P2) | 0 `<h1>` tags (`+0`, P1) |
| 4 | **Open Graph & Twitter Card** | **7** | ≥4 `og:*` meta tags AND `og:image` present (`+7`) | ≥2 `og:*` meta tags (`+4`, P2) | <2 `og:*` meta tags (`+0`, P1) |
| 5 | **Sitemap Coverage** | **10** | Valid XML (`<urlset` or `<sitemapindex`) with ≥10 `<loc>` URLs (`+10`) | Valid XML with 1–9 `<loc>` URLs (`+6`, P1) | Missing `/sitemap.xml` (and `/sitemap-index.xml`) or 0 URLs (`+0`, P0) |
| 6 | **Internationalization (`hreflang`)** | **8** | ≥2 `<link rel="alternate" hreflang="...">` tags (`+8`) | `region_focus="cn"` with <2 alternates (`+4`) | <2 alternates for global sites (`+0`, P1) |
| 7 | **TTFB Latency** | **4** | Homepage response time ≤800 ms (`+4`) | 801–1800 ms (`+2`, P2) | >1800 ms (`+0`, P1) |
| 8 | **HTTPS / SSL Certificate** | **3** | Valid TLS cert with >14 days remaining (`+3`) | — | TLS cert expiring ≤14 days (`+0`, P0) or TLS unavailable/invalid (`+0`) |

**Notes:**
- **Sitemap fallback**: If `/sitemap.xml` is missing or non-200, IndexRadar checks `/sitemap-index.xml` (common on Astro/WordPress). Using `/sitemap-index.xml` still awards coverage points, plus emits a `P2` suggestion to redirect or map `/sitemap.xml`.
- **HTML parsing cap**: Visible text length is computed after removing `<script>`, `<style>`, `<noscript>`, and `<svg>` tags and collapsing whitespace.

---

## Part 2: GEO / AI Search Readiness (50 Points)

| # | Check | Max | Pass Criteria | Warn / Partial Criteria | Fail Criteria (`0` pts) |
| :- | :--- | :-: | :--- | :--- | :--- |
| 9 | **`robots.txt` AI Crawler Policy** | **12** | `/robots.txt` present (HTTP 200, non-empty), 0 `KEY_AI_BOTS` blocked, AND ≥3 `KEY_AI_BOTS` explicitly allowed with `Allow: /` (`+12`) | Present, 0 `KEY_AI_BOTS` blocked, <3 explicitly allowed (`+8`, P2) | Present but ≥1 `KEY_AI_BOTS` blocked (`+2`, P0); missing `/robots.txt` (`+0`, P0) |
| 10 | **`/llms.txt` Summary Index** | **10** | HTTP 200, trimmed length ≥80 chars, first 300 chars (lowercased) do not contain `<html` (`+10`) | — | Missing, too short, or SPA HTML fallback (`+0`, P0) |
| 11 | **`/llms-full.txt` Full Knowledge File** | **4** | HTTP 200, trimmed length ≥120 chars, first 300 chars (lowercased) do not contain `<html` (`+4`) | — | Missing, too short, or HTML fallback (`+0`, P2) |
| 12 | **JSON-LD Structured Data** | **10** | ≥2 valid `@type` entries across `application/ld+json` blocks (supports `@graph` and arrays) (`+10`) | Exactly 1 valid `@type` entry (`+7`, P2) | 0 valid `@type` entries (`+0`, P0) |
| 13 | **SSR Visible Text Density** | **10** | ≥1200 visible characters in raw HTML (`+10`) | 600–1199 visible characters (`+6`, P1) | <600 visible characters (likely CSR/SPA shell) (`+2`, P0) |
| 14 | **`Accept: text/markdown` Negotiation** | **4** | Requesting `/` with `Accept: text/markdown, text/plain;q=0.8` returns HTTP 200 with `text/markdown` in `Content-Type` (`+4`) | — | Not supported (`+0`, P2) |

**Edge-cache warning for check #14:** Only enable `Accept: text/markdown` rewriting on `/` if your CDN/reverse proxy varies cache keys on the `Accept` header (`Vary: Accept`). Otherwise, Markdown responses can accidentally be served to human browsers.

---

## Priority Classification

- **`P0` (Critical):** Non-200 homepage, SSL expiring ≤14 days, missing `<title>` / short description, missing `/sitemap.xml`, blocked AI bots in `robots.txt`, missing `/robots.txt`, missing `/llms.txt`, missing JSON-LD, or SSR text <600 chars.
- **`P1` (High Impact):** Missing canonical, missing `<h1>`, missing OG tags (<2), thin sitemap (1–9 URLs), missing `hreflang` on global sites, TTFB >1800 ms, or SSR text 600–1199 chars.
- **`P2` (Polish):** Suboptimal `<title>` length, multiple `<h1>` tags, incomplete OG tags (2–3), `/sitemap-index.xml`-only setup, TTFB 801–1800 ms, no explicit `Allow: /` rules for AI bots, missing `/llms-full.txt`, single JSON-LD `@type`, or no `Accept: text/markdown` negotiation.

---

## Checked `KEY_AI_BOTS` in `robots.txt`

Exactly matching `KEY_AI_BOTS` in `backend/config.py`:

| Bot Token | Operator / Purpose | Policy Note |
| :--- | :--- | :--- |
| `OAI-SearchBot` | OpenAI / ChatGPT Search indexing | Allow for citations in ChatGPT Search |
| `GPTBot` | OpenAI web crawler | Allow if you want OpenAI models to know your brand/docs |
| `PerplexityBot` | Perplexity AI search indexing | Allow for Perplexity citations |
| `ClaudeBot` | Anthropic web crawler | Allow for Claude indexing |
| `Claude-SearchBot` | Anthropic search crawler | Allow for Claude search citations |
| `Google-Extended` | Google Gemini / AI grounding opt-in | Allow to permit AI overview/Gemini grounding |

**Rule evaluation logic** (matching `_parse_robots_ai_policy`):
- Comments (`# ...`) are stripped per line.
- Consecutive `User-agent:` lines share the same rule group.
- For each bot in `KEY_AI_BOTS`:
  - If an exact bot rule exists: `Disallow: /` without `Allow: /` counts as **blocked**; `Allow: /` increments `explicit_ai_allow`.
  - Otherwise, fall back to `User-agent: *`: `Disallow: /` without `Allow: /` counts as **blocked**.

---

## Full Crawler Taxonomy (`BOT_PATTERNS` in `backend/config.py`)

When parsing Nginx `indexradar_tsv` access logs, IndexRadar classifies 31 crawler patterns (order-sensitive, more specific User-Agents first):

- **AI Search & LLM Crawlers (`ai`):** `OAI-SearchBot`, `ChatGPT-User`, `GPTBot`, `PerplexityBot`, `Perplexity-User`, `Claude-SearchBot`, `Claude-User`, `ClaudeBot`, `Anthropic-AI`, `Google-Extended`, `Applebot-Extended`, `Meta-ExternalAgent`, `Amazonbot`, `CCBot`, `Cohere-AI`, `DeepSeekBot`, `YouBot`.
- **Global Search Engines (`search_global`):** `Googlebot`, `GoogleOther`, `Bingbot`, `Applebot`, `YandexBot`, `DuckDuckBot`, `Naver Yeti`.
- **China Search Engines (`search_cn`):** `Baiduspider`, `Bytespider`, `YisouSpider`, `SogouSpider`, `360Spider`, `PetalBot`, `Shenma`.

*(Note: `Applebot-Extended` is placed before `Applebot` because matching is substring-based and order-sensitive.)*
