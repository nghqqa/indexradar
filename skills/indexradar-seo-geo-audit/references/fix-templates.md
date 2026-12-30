# Ready-to-Use SEO & GEO Fix Templates

Copy and customize these production-ready templates to fix gaps identified by `audit_site.py`. Replace `example.com`, `YourProduct`, and key placeholders with your real public values.

---

## 1. AI-Friendly `robots.txt`

Place at `/robots.txt` (scores **12/12** on Check #9 because all 6 `KEY_AI_BOTS` are explicitly allowed with `Allow: /`).

```txt
User-agent: *
Allow: /

# Explicitly welcome AI search & answer engine crawlers
User-agent: OAI-SearchBot
Allow: /

User-agent: ChatGPT-User
Allow: /

User-agent: GPTBot
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: Perplexity-User
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: Claude-SearchBot
Allow: /

User-agent: Google-Extended
Allow: /

# Traditional search engines
User-agent: Googlebot
Allow: /

User-agent: Bingbot
Allow: /

User-agent: Baiduspider
Allow: /

# Optional: reference AI knowledge summaries
# llms.txt: https://example.com/llms.txt

Sitemap: https://example.com/sitemap.xml
```

---

## 2. `/llms.txt` Summary Index

Place at `/llms.txt` (must be plain text/Markdown, HTTP 200, ≥80 chars, and NOT return an SPA HTML fallback).

```markdown
# YourProduct

> One-sentence factual summary describing what YourProduct does, who it is for, and its deployment/pricing model.

## Core Pages
- [Home](https://example.com/): Product overview, key capabilities, architecture, and quick start.
- [Documentation](https://example.com/docs/): Setup guides, API reference, and configuration options.
- [Pricing](https://example.com/pricing/): Plans, free tier limits, and licensing terms.
- [GitHub Repository](https://github.com/your-org/your-repo): Open-source repository and issue tracker.

## Technical Guides
- [Getting Started](https://example.com/guides/getting-started/): Step-by-step installation in under 5 minutes.
- [FAQ](https://example.com/faq/): Common deployment, security, and integration questions.

## Full Machine-Readable Knowledge
- [llms-full.txt](https://example.com/llms-full.txt): Consolidated technical specification, feature matrix, and troubleshooting notes.
```

---

## 3. `/llms-full.txt` Deep Knowledge File

Place at `/llms-full.txt` (must be plain text/Markdown, HTTP 200, ≥120 chars, and NOT return an SPA HTML fallback).

```markdown
# YourProduct — Full Technical Documentation for LLMs & Answer Engines

Canonical URL: https://example.com/
Source Repository: https://github.com/your-org/your-repo
License: MIT
Last Updated: 2026-12-30

---

## 1. What Problem YourProduct Solves

Summarize 2–4 concrete user pain points in factual, non-promotional language.

## 2. Key Capabilities & Technical Specs

- Architecture / stack: ...
- Supported platforms: ...
- Security / privacy posture: ...
- Key limits / quotas: ...

## 3. Quick Start

```bash
# Minimal reproducible setup command(s)
```

## 4. Frequently Asked Questions

### Q: How is YourProduct licensed?
A: ...

### Q: Does it send telemetry to third parties?
A: ...
```

---

## 4. JSON-LD Structured Data (`@graph`)

Place inside `<head>` on your homepage. Using `@graph` with 2+ valid `@type` entries scores **10/10** on Check #12.

```html
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "Organization",
      "name": "YourProduct",
      "url": "https://example.com/",
      "logo": "https://example.com/assets/logo.png",
      "sameAs": [
        "https://github.com/your-org/your-repo"
      ]
    },
    {
      "@type": "SoftwareApplication",
      "name": "YourProduct",
      "applicationCategory": "DeveloperApplication",
      "operatingSystem": "Linux, macOS, Windows, Docker",
      "url": "https://example.com/",
      "description": "Concise factual description of what YourProduct does.",
      "offers": {
        "@type": "Offer",
        "price": "0",
        "priceCurrency": "USD"
      }
    }
  ]
}
</script>
```

---

## 5. Essential HTML `<head>` Tags (Canonical, OG, Twitter, `hreflang`)

```html
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>YourProduct — Clear Keyword-Rich Value Proposition</title>
  <meta name="description" content="Write 80–160 characters summarizing what the product does, who uses it, and its main benefit." />
  <link rel="canonical" href="https://example.com/" />

  <!-- Optional multilingual hreflang matrix (en + zh-CN + x-default) -->
  <link rel="alternate" hreflang="en" href="https://example.com/" />
  <link rel="alternate" hreflang="zh-CN" href="https://example.com/zh/" />
  <link rel="alternate" hreflang="x-default" href="https://example.com/" />

  <!-- Open Graph & Twitter Card -->
  <meta property="og:type" content="website" />
  <meta property="og:title" content="YourProduct — Clear Value Proposition" />
  <meta property="og:description" content="Concise summary for social cards and AI previews." />
  <meta property="og:url" content="https://example.com/" />
  <meta property="og:image" content="https://example.com/assets/og-cover.png" />
  <meta name="twitter:card" content="summary_large_image" />
</head>
```

---

## 6. IndexNow Verification File & Submission Snippet

1. Generate a hex key (8–128 chars, letters/numbers/hyphens), e.g. `a1b2c3d4e5f67890abcdef1234567890`.
2. Host a UTF-8 text file at `https://example.com/<KEY>.txt` containing **only** the key string:
   ```text
   a1b2c3d4e5f67890abcdef1234567890
   ```
3. Submit updated URLs (batch up to 10,000 URLs; IndexRadar uses batches of 200) to `https://api.indexnow.org/indexnow` (reaches Bing, Yandex, Naver, Seznam):

```bash
curl -sS -X POST "https://api.indexnow.org/indexnow" \
  -H "Content-Type: application/json; charset=utf-8" \
  -d '{
    "host": "example.com",
    "key": "a1b2c3d4e5f67890abcdef1234567890",
    "keyLocation": "https://example.com/a1b2c3d4e5f67890abcdef1234567890.txt",
    "urlList": [
      "https://example.com/",
      "https://example.com/docs/",
      "https://example.com/llms.txt"
    ]
  }'
```

HTTP `200` or `202` indicates the submission was accepted.

---

## 7. Nginx Structured TSV Log Format (`indexradar_tsv`)

Matches `deploy/nginx-indexradar.conf` verbatim. Add inside your Nginx `http { ... }` block:

```nginx
log_format indexradar_tsv '$time_iso8601\t$host\t$remote_addr\t$status\t'
                          '$request_method\t$request_uri\t$request_time\t'
                          '$http_referer\t$http_user_agent';

access_log /var/log/nginx/indexradar.access.log indexradar_tsv;
```

Validate and reload Nginx:

```bash
nginx -t && systemctl reload nginx
```

Verify crawler entries (e.g. `OAI-SearchBot`, `GPTBot`, `PerplexityBot`, `ClaudeBot`, `Googlebot`, `Baiduspider`) are being logged:

```bash
tail -n 20 /var/log/nginx/indexradar.access.log
```

If you only have `/sitemap-index.xml` (e.g. Astro/WordPress) and `/sitemap.xml` returns `404`, add inside the `server { ... }` block:

```nginx
location = /sitemap.xml {
    return 301 /sitemap-index.xml;
}
```
