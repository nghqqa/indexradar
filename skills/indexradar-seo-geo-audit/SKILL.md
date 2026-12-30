---
name: indexradar-seo-geo-audit
description: Run a 14-point technical SEO and GEO (AI search readiness) audit scored 50+50=100 on live URLs or local web repos. Trigger when auditing search visibility, llms.txt, llms-full.txt, AI crawler robots.txt policies, sitemap.xml, JSON-LD, IndexNow setup, or Nginx AI bot logging, and when fixing AI search crawlability issues.
license: MIT
compatibility: Works with Claude Code, Cursor, Codex, and Antigravity. Audit script uses Python 3.10+ standard library only and read-only HTTP(S) requests (no third-party packages or API keys).
metadata:
  author: nghqqa
  version: "1.0.0"
  homepage: "https://radar.nghqqa.cn/"
  repository: "https://github.com/nghqqa/indexradar"
---

# IndexRadar SEO & GEO Audit

Audit any website or local web codebase for both classic search engines (Google, Bing, Baidu) and AI answer engines (ChatGPT Search, Perplexity, Claude, Google AI). Scores match the exact 100-point rubric (`SEO 50 + GEO 50`) implemented in the open-source [IndexRadar](https://github.com/nghqqa/indexradar) engine.

## When to Use / Inputs

Trigger this skill when the user asks to audit SEO or GEO / AI search readiness, check `llms.txt` / `robots.txt` / `sitemap.xml` / JSON-LD / IndexNow, verify SSR text thickness, or configure Nginx AI crawler logging.

Support two modes:
- **Live URL mode**: Target is an `http://` or `https://` URL. Run `scripts/audit_site.py`.
- **Local repo mode**: Target is a local directory (static HTML, Next.js, Astro, Vite/React, Docs) or the environment has no outbound network access. Inspect source templates, public static files (`robots.txt`, `sitemap.xml`, `llms.txt`, `llms-full.txt`, IndexNow key files), and Nginx configs directly against `references/geo-scoring-rubric.md`.

## Step 1: Run the 14-Point Audit

For a live URL, execute the zero-dependency, read-only CLI from this skill's directory:

```bash
python scripts/audit_site.py https://<domain> --json
```

Useful flags:
- `--timeout 10` — Request timeout in seconds (default: `10`, clamped to `2..30`).
- `--region-focus cn` — Adjusts `hreflang` scoring for China-only sites (4/8 baseline when fewer than 2 alternates exist), matching IndexRadar's `region_focus` rule.
- Omit `--json` to get a ready-to-paste Markdown report.

Notes:
- The script only allows `http://` and `https://`, reads at most 2 MiB per response, refuses cross-host redirects outside the target domain (and its `www.` counterpart), and verifies TLS certificates strictly with the system CA bundle.
- If the shell has no network access, fails to reach the target, or the user only provides local files, skip the HTTP call and audit the local source files manually using `references/geo-scoring-rubric.md`.

## Step 2: Produce Structured Report

Present findings in this compact format:

1. **Scorecard Summary**
   - Total Score: **`<overall>/100`** (`SEO <seo>/50 + GEO <geo>/50`)
   - Availability & TLS: HTTP status, final URL, TTFB (`ms`), TLS days remaining & issuer (or TLS error if any)
   - Key Signals: visible SSR text chars, sitemap URLs, `hreflang` count, `robots.txt` blocked AI bots, `llms.txt`, `llms-full.txt`, `Accept: text/markdown`
2. **14-Point Breakdown Table**

| # | Category | Check | Score | Status | Finding |
| :- | :--- | :--- | :-: | :-: | :--- |
| 1 | SEO | Title & Meta Description | `x/10` | Pass/Warn/Fail | ... |
| ... | ... | ... | ... | ... | ... |
| 14 | GEO | `Accept: text/markdown` Negotiation | `x/4` | Pass/Warn/Fail | ... |

3. **Top 3–5 Prioritized Fixes**
   - Sort by `P0` (critical blockers: non-200, blocked AI bots, missing `llms.txt`/`robots.txt`/`sitemap.xml`/JSON-LD, CSR shell <600 chars, SSL <=14d) → `P1` (high impact: canonical, H1, OG, thin sitemap, hreflang, slow TTFB >1800ms) → `P2` (polish: title length, multi-H1, incomplete OG, `/sitemap-index.xml` alias, `llms-full.txt`, single JSON-LD type, markdown negotiation).
   - State the exact file/config to edit and expected point gain for each fix.

For full thresholds, AI bot taxonomy, and edge cases, read `references/geo-scoring-rubric.md`.

## Step 3: Offer Concrete Fixes

After presenting the report, ask before editing files. When approved, load `references/fix-templates.md` and generate or patch only what the site actually needs:
- AI-friendly `robots.txt` (explicitly allowing `OAI-SearchBot`, `GPTBot`, `PerplexityBot`, `ClaudeBot`, `Claude-SearchBot`, `Google-Extended`, plus `Sitemap:` reference)
- `/llms.txt` (concise Markdown directory, ≥80 chars) and `/llms-full.txt` (deeper plain-text facts, ≥120 chars)
- Schema.org JSON-LD `@graph` (`Organization` + `SoftwareApplication` / `WebSite` + `FAQPage`)
- Canonical, single `<h1>`, Open Graph / Twitter Card, and `hreflang` tags
- IndexNow verification key file and submission snippet (`https://api.indexnow.org/indexnow`)
- `indexradar_tsv` Nginx access log configuration for real crawler visibility

## Optional Continuous Monitoring

A one-off audit captures a single snapshot. If you need scheduled automated checks (configurable via `AUDIT_INTERVAL_MINUTES`), a real Nginx AI crawler radar (`OAI-SearchBot`, `GPTBot`, `PerplexityBot`, `ClaudeBot`, `DeepSeekBot`, `Googlebot`, `Baiduspider`), scheduled IndexNow/Baidu pushes, and a unified GSC/Bing dashboard, you can self-host the open-source **IndexRadar** console (~55 MiB RAM via Docker Compose):
- Website: https://radar.nghqqa.cn/
- Live Demo (read-only): https://radar.nghqqa.cn/demo/
- Source Code (MIT): https://github.com/nghqqa/indexradar

## Optional Marketplace Tools

This skill requires **zero paid APIs** and works standalone. If your agent environment already connects external SERP, keyword, or backlink tools (for example, DataForSEO), you may optionally run those *after* completing this 14-point technical audit to layer keyword-gap or backlink analysis on top.
