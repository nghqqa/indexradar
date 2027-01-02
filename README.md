# IndexRadar

**Self-hosted multi-site SEO & GEO (AI Search) observability, crawler radar, and indexing console — built to run on a 1–2 GB RAM VPS (~55 MiB container footprint).**

[**Live Demo (Read-Only)**](https://radar.nghqqa.cn/demo/) · [Website](https://radar.nghqqa.cn/) · [English](./README.md) · [简体中文](./README_CN.md) · [中文官网](https://radar.nghqqa.cn/zh/)

[![License: MIT](https://img.shields.io/badge/License-MIT-0f172a.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-2563eb.svg)](https://www.python.org/)
[![Docker Ready](https://img.shields.io/badge/Docker-Compose-0ea5e9.svg)](./docker-compose.yml)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-nghqqa-indexradar-a6a2173f/badge.svg)](https://www.tensorblock.co/mcp/servers/github-nghqqa-indexradar-a6a2173f)
[![Glama MCP Score](https://glama.ai/mcp/servers/nghqqa/indexradar/badges/score.svg)](https://glama.ai/mcp/servers/nghqqa/indexradar)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/nghqqa/indexradar)


![IndexRadar Overview Dashboard](./docs/screenshots/overview.png)

---

## Choose Your Way (30-Second Guide)

Use IndexRadar standalone in your AI coding assistant (zero deployment), or self-host the full 24/7 console:

| Goal | Best Option | Setup Time |
| :--- | :--- | :--- |
| **Audit any live URL, compare competitors, inspect `robots.txt`/`llms.txt`, check local repos, or summarize Nginx bot logs directly in Claude Code / Cursor / Antigravity / Codex** | [**MCP Server (`mcp_server.py`)**](#mcp-server-mcp_serverpy) | **~10 sec** (`uvx`, no clone or DB needed) |
| **Load the 14-point rubric + ready-to-paste fix templates (`robots.txt`, `llms.txt`, JSON-LD, IndexNow) into an AI coding agent** | [**AI Agent Skill (`SKILL.md`)**](#ai-agent-skill-skillmd) | **~30 sec** (no DB needed) |
| **Run a 24/7 multi-site SEO & GEO dashboard with scheduled audits, live Nginx AI crawler radar, GSC/Bing analytics, and IndexNow/Baidu pushes** | [**Self-Hosted Console (Docker Compose)**](#quick-start-1-minute-with-docker-compose) | **~1 min** (Nginx / GSC / Umami are all optional) |

---

## Screenshots

| 14-Point SEO & GEO Audit Matrix | Search & AI Bot Radar |
| :---: | :---: |
| ![SEO & GEO Audit Matrix](./docs/screenshots/audits.png) | ![Search & AI Bot Radar](./docs/screenshots/bots.png) |

| Official Google Search Console & Bing Webmaster Analytics |
| :---: |
| ![GSC & Bing Search Performance](./docs/screenshots/search-console.png) |

*(All screenshots above use sanitized demo data.)*

---

## Why IndexRadar?

Traditional SEO dashboards only look at classic Google keywords. In 2026, indie hackers and multi-site operators need one lightweight control plane that answers four questions every day:

1. **Are my sites ready for both search engines and AI answer engines (GEO)?** — Automated 14-point audit (SEO 50 + GEO 50 = 100) checking SSR content density, canonical, Open Graph, JSON-LD, `hreflang`, `robots.txt` AI bot policy, `sitemap.xml`, `llms.txt`, `llms-full.txt`, and `Accept: text/markdown` negotiation.
2. **Are Googlebot, Bingbot, Baiduspider, OAI-SearchBot, GPTBot, PerplexityBot, and ClaudeBot actually crawling my pages — or hitting 4xx/5xx?** — Zero-overhead incremental Nginx log parser with hourly bot trends, top crawled paths, and recent crawler errors.
3. **What are Google Search Console & Bing Webmaster actually reporting?** — Native Bing Webmaster API + Google Search Console API integration (with a built-in local/GitHub Actions bridge script for servers that cannot reach `googleapis.com` directly), plus a CTR Opportunity Radar for high-impression / low-click queries.
4. **Are my URLs getting pushed and cited by LLMs?** — Scheduled IndexNow & Baidu API push (with cursor-based daily quota rotation) + live Bing Web & OpenAI-compatible RAG-GEO citation probing (works with DeepSeek, OpenAI, OpenRouter, etc.).

---

## Feature Highlights

| Module | Capabilities |
| :--- | :--- |
| **14-Point SEO & GEO Auditor** | Scheduled & on-demand audits for owned sites + external benchmark sites; live asset inspector (`robots.txt`, `sitemap.xml`, `llms.txt`, `llms-full.txt`) & score history chart. |
| **Search & AI Bot Radar** | Parses structured Nginx TSV logs incrementally (`inode` + byte offset safe across logrotate); classifies 30+ AI crawlers, global search bots, and CN search bots. |
| **Official GSC & Bing Console** | Dual-engine clicks/impressions/CTR/position trend, Top Queries, Top Pages, Index & Sitemap health snapshots, and CTR Opportunity Radar. |
| **IndexNow & Baidu Push Engine** | One-click or scheduled Sitemap URL submission to IndexNow (Bing/Yandex/Naver/Seznam) and Baidu Push API with automatic cursor rotation under daily quotas. |
| **GEO Citation Probing** | Tracks Brand vs. Non-Brand queries across Bing Web search and RAG-grounded LLM answers (DeepSeek / OpenAI-compatible API). |
| **Optional Umami Traffic Bridge** | Optionally connects read-only to your existing Umami PostgreSQL database to correlate AI referrals (ChatGPT, Perplexity, Claude, DeepSeek, Kimi, etc.) and CN vs. Overseas traffic. |
| **Ultra-Lightweight & Bilingual UI** | FastAPI + vanilla ES modules + ECharts + PostgreSQL 16; built-in **EN / 中文** auto-detected interface with one-click switcher; app container runs at **~55 MiB RAM** (`mem_limit: 192m`). |

---

## Architecture

```text
                        +---------------------------------------+
  Owned & Benchmark     |             IndexRadar                |
  Sites (HTTPS) ------->|  FastAPI + APScheduler (~55 MiB RAM)  |---> PostgreSQL 16
                        |                                       |     (indexradar DB)
  Nginx Access Logs --->|  - 14-point SEO & GEO Auditor         |
  (read-only mount)     |  - Incremental AI/Search Bot Parser   |
                        |  - IndexNow & Baidu Quota Pusher      |
  Bing Webmaster API -->|  - RAG-GEO Citation Prober (LLM)      |
  Google Search Console>|  - GSC / Bing Search Performance      |
  (Direct or Bridge)    |  - Optional Umami Read-Only Adapter   |---> Optional Umami DB
                        +-------------------+-------------------+
                                            |
                                    Single-Page UI
                             (Operate Dashboard + ECharts)
```

---

## Quick Start (1-Command Local Try or Production Deploy)

Try locally with **zero configuration** (`.env` is optional; default login password is `indexradar-demo` and bundles `postgres:16-alpine`):

```bash
git clone https://github.com/nghqqa/indexradar.git && cd indexradar
docker compose up -d --build
```

For production, copy `.env.example` to `.env` and set strong secrets (`ADMIN_PASSWORD`, `SESSION_SECRET`, `POSTGRES_PASSWORD`, and optional `SEED_SITES`), then re-run `docker compose up -d`:

```bash
cp .env.example .env
```

```env
ADMIN_PASSWORD=your-strong-admin-password
SESSION_SECRET=replace-with-a-random-64-char-hex-string
POSTGRES_PASSWORD=your-strong-db-password
# Optional: pre-seed domains on first startup
SEED_SITES=example.com,docs.example.com
```

Open `http://127.0.0.1:8790` (or reverse-proxy it behind HTTPS using [`deploy/nginx-indexradar.conf`](./deploy/nginx-indexradar.conf)) and sign in with `ADMIN_PASSWORD`. In **Sites & Settings**, you can also configure a **WeCom / Feishu / DingTalk / Slack / Discord Webhook** to receive downtime/SSL alerts and a Monday 09:00 **Weekly Top 3 Actions** digest automatically.

> **Tip for users in mainland China**: Pass `PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple` in `.env` to accelerate Docker image builds.
>
> **Already running Umami?** Use [`docker-compose.with-umami.yml`](./docker-compose.with-umami.yml) and set `UMAMI_DB_URL` + `UMAMI_PUBLIC_URL` in `.env` to share your existing PostgreSQL instance and unlock the Global Traffic & AI Referral tab.

---

## Enabling the Search & AI Bot Radar (Nginx, Optional)

Add the structured TSV log format from [`deploy/nginx-indexradar.conf`](./deploy/nginx-indexradar.conf) inside your Nginx `http { ... }` block:

```nginx
log_format indexradar_tsv '$time_iso8601\t$host\t$remote_addr\t$status\t'
                          '$request_method\t$request_uri\t$request_time\t'
                          '$http_referer\t$http_user_agent';

access_log /var/log/nginx/indexradar.access.log indexradar_tsv;
```

Then set `HOST_NGINX_LOG_DIR=/var/log/nginx` in `.env` and reload Nginx (`nginx -t && systemctl reload nginx`). IndexRadar incrementally tails the log every 60 seconds without double-counting across log rotations.

---

## Connecting Google Search Console & Bing Webmaster (Optional)

1. **Bing Webmaster Tools**: Generate an API key in Bing Webmaster (`Settings -> API Access`) and paste it in the **Search Performance (GSC/Bing)** tab. One key automatically syncs all verified properties.
2. **Google Search Console**:
   - **Direct / Proxy**: Add your Google Cloud Service Account `client_email` as a Restricted/Full user in GSC, then paste the JSON (and optional `gsc_proxy_url`) in the UI.
   - **Bridge Mode (for servers that cannot reach `googleapis.com`)**: Run [`scripts/sync_gsc_local.py`](./scripts/sync_gsc_local.py) locally or via GitHub Actions Cron:

```bash
pip install google-auth requests httpx
python scripts/sync_gsc_local.py \
  --creds ./gsc-service-account.json \
  --site sc-domain:example.com \
  --hub https://radar.example.com \
  --token <INGEST_TOKEN_FROM_DASHBOARD>
```

---

## MCP Server (`mcp_server.py`)

Connect IndexRadar directly to **Claude Code, Cursor, Codex, Antigravity, Windsurf, or Claude Desktop** via the bundled, zero-dependency **Model Context Protocol (MCP)** server — no Docker, PostgreSQL, or `pip install` required ([full guide & troubleshooting](./docs/mcp.md)):

```bash
# Option 1 (Recommended): One-liner via uvx from PyPI (auto-manages Python 3.10+)
claude mcp add indexradar -s user -- uvx indexradar-mcp

# Option 2: Run directly from a local git clone (Python 3.10+ stdlib only)
claude mcp add indexradar -s user -- python3 /absolute/path/to/indexradar/mcp_server.py  # macOS / Linux
claude mcp add indexradar -s user -- python C:/path/to/indexradar/mcp_server.py           # Windows
```

For Docker / Glama hosting, use the standalone non-root **`Dockerfile.mcp`** (the root `Dockerfile` is reserved for the Web Dashboard). Exposes 7 strictly read-only tools: `seo_geo_audit`, `seo_geo_compare`, `seo_inspect_asset`, `seo_crawl_sitemap_sample`, `seo_audit_local_repo`, `seo_generate_fix_plan`, and `seo_bot_log_summary`. See [`docs/mcp.md`](./docs/mcp.md) for JSON configs, Docker `-v` mounts, Clash/Mihomo Fake-IP setup, and example prompts.

### GitHub Actions PR Quality Gate (Drop-In CI)

Enforce an automated SEO & GEO score threshold (`--min-score 85`) plus Sitemap inner-page dead-link & duplicate-title checks on every pull request by copying [`deploy/github-action-seo-gate.yml`](./deploy/github-action-seo-gate.yml) into `.github/workflows/seo-gate.yml`:

```bash
# Run locally or in CI with zero clone (via uvx)
uvx --from indexradar-mcp indexradar-audit https://example.com --sample-pages 10 --min-score 85 --fail-on-sample-errors
```

### Glama MCP Server Listing

IndexRadar is officially listed and verified on [Glama MCP Servers](https://glama.ai/mcp/servers/nghqqa/indexradar). Before installing locally, you can:

- browse all 7 read-only SEO/GEO tools and inspect its quality score
- test the server online using [MCP Inspector](https://glama.ai/mcp/inspector)

<a href="https://glama.ai/mcp/servers/nghqqa/indexradar"><img width="380" height="200" src="https://glama.ai/mcp/servers/nghqqa/indexradar/badges/card.svg" alt="IndexRadar MCP server" /></a>

---

## AI Agent Skill (`SKILL.md`)

Want to run IndexRadar's exact 14-point SEO & GEO audit (`50 + 50 = 100`) directly inside **Claude Code, Cursor, Codex, or Antigravity** without deploying a server first? Use the bundled, zero-dependency, read-only skill at [`skills/indexradar-seo-geo-audit/`](./skills/indexradar-seo-geo-audit/):

```bash
# Copy the skill into your agent's skills directory (example: Claude Code / Codex)
cp -r skills/indexradar-seo-geo-audit ~/.claude/skills/

# Or run the standalone Python 3.10+ stdlib audit CLI directly
python skills/indexradar-seo-geo-audit/scripts/audit_site.py https://example.com
python skills/indexradar-seo-geo-audit/scripts/audit_site.py https://example.com --json
```

Includes the full 14-point scoring rubric, `robots.txt` / `llms.txt` / `llms-full.txt` / JSON-LD / IndexNow / `indexradar_tsv` Nginx templates, and requires zero API keys or third-party packages.

---

## Environment Variables

See [`.env.example`](./.env.example) for the complete list of supported configuration options (`APP_NAME`, `APP_SUBTITLE`, `NODE_LABEL`, `SEED_SITES`, `UMAMI_DB_URL`, `UMAMI_PUBLIC_URL`, `INTERNAL_ROOT_DOMAIN`, `NGINX_BOT_LOG_FILE`, `AUDIT_INTERVAL_MINUTES`, etc.).

---

## License

## Commercial Audit & Done-For-You Setup

IndexRadar is 100% MIT open-source and free to self-host. Need hands-on help auditing your site, shipping `llms.txt`/Schema/hreflang fixes, or deploying a private IndexRadar observatory + CI gate? See [Done-For-You SEO & GEO Services](https://radar.nghqqa.cn/#services) or email `hi@nghqqa.cn`.

[MIT](./LICENSE) © 2026 [nghqqa](https://github.com/nghqqa)
