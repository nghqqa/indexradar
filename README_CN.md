# IndexRadar（收录雷达）

**轻量级自托管多站点 SEO & GEO（AI 搜索优化）巡检、爬虫雷达与收录增长控制台 —— 单容器仅占约 55 MiB 内存，1–2 GB 轻量云 VPS 轻松运行。**

[**在线体验 Demo（免登录只读）**](https://radar.nghqqa.cn/demo/?lang=zh) · [项目官网](https://radar.nghqqa.cn/zh/) · [English Site](https://radar.nghqqa.cn/) · [English README](./README.md) · [简体中文](./README_CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-0f172a.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-2563eb.svg)](https://www.python.org/)
[![Docker Ready](https://img.shields.io/badge/Docker-Compose-0ea5e9.svg)](./docker-compose.yml)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-nghqqa-indexradar-a6a2173f/badge.svg)](https://www.tensorblock.co/mcp/servers/github-nghqqa-indexradar-a6a2173f)
[![Glama MCP Score](https://glama.ai/mcp/servers/nghqqa/indexradar/badges/score.svg)](https://glama.ai/mcp/servers/nghqqa/indexradar)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/nghqqa/indexradar)


![IndexRadar 站群总览控制台](./docs/screenshots/zh/overview.png)

---

## 30 秒选型指南：我该用哪种方式？

IndexRadar 既可以**免部署直接接进你的 AI 客户端**，也可以**自托管成 7×24 监控控制台**：

| 你的目标 | 推荐方式 | 上手耗时 |
| :--- | :--- | :--- |
| **直接在 Claude Code / Cursor / Antigravity / Codex 里做网站体检、竞品对比、透视 `robots.txt`/`llms.txt`、离线审计本地项目或分析 Nginx 爬虫日志** | [**MCP Server（`mcp_server.py`）**](#mcp-servermcp_serverpy) | **~10 秒**（`uvx` 免克隆、无需数据库） |
| **给 AI 编程助手加载 14 项评分细则与即用修复模板（`robots.txt`、`llms.txt`、JSON-LD、IndexNow）** | [**AI Agent Skill（`SKILL.md`）**](#ai-agent-skillskillmd) | **~30 秒**（无需数据库） |
| **部署 7×24 多站点 SEO & GEO 控制台（定时巡检、Nginx 爬虫雷达、GSC/Bing 数据、IndexNow/百度推送）** | [**Docker Compose 自托管面板**](#一分钟-docker-compose-快速启动) | **~1 分钟**（Nginx / GSC / Umami 均为可选） |

---

## 控制台界面预览（脱敏演示数据）

| 14 项 SEO & GEO 评分矩阵 | 搜索 & AI 爬虫雷达 |
| :---: | :---: |
| ![14 项 SEO & GEO 评分矩阵](./docs/screenshots/zh/audits.png) | ![搜索与 AI 爬虫雷达](./docs/screenshots/zh/bots.png) |

| 官方搜索引擎表现（Google Search Console & Bing Webmaster） |
| :---: |
| ![GSC 与 Bing 搜索表现](./docs/screenshots/zh/search-console.png) |

---

## 为什么做 IndexRadar？

独立开发者和站群站长同时维护多个官网、文档站、工具站时，传统 SEO 工具要么动辄几十美元月费，要么完全看不到 **AI 搜索引擎（GEO）** 的抓取与引用情况。IndexRadar 用一个极简控制台统一解决 4 个核心问题：

1. **站点的 SEO & GEO 基本功是否达标？** — 14 项自动化巡检评分体系（SEO 50 分 + GEO 50 分 = 100 分），覆盖首屏 SSR 文本厚度、Canonical、OG 标签、JSON-LD 结构化数据、`hreflang`、`robots.txt` AI 爬虫放行策略、`sitemap.xml`、`llms.txt`、`llms-full.txt` 以及 `Accept: text/markdown` 内容协商，并支持接入外部标杆站量化差距。
2. **搜索引擎和 AI 爬虫到底有没有来抓？抓到了哪些 4xx/5xx？** — 零侵入增量解析 Nginx 访问日志（基于 `inode` + 偏移量持久化，天然兼容 `logrotate`），实时区分 30+ 种 AI 爬虫（`OAI-SearchBot`、`GPTBot`、`PerplexityBot`、`ClaudeBot`、`DeepSeekBot` 等）、海外搜索引擎与国内搜索引擎（`Baiduspider`、`Bytespider` 等）。
3. **Google 和 Bing 官方后台的真实曝光、点击与高潜词是什么？** — 原生接入 **Bing Webmaster API** 与 **Google Search Console API**，自动计算「高曝光低点击（CTR 机会雷达）」词库与 Sitemap 索引健康快照；内置本地 / GitHub Actions 桥接脚本，**国内服务器无法直连 `googleapis.com` 也能丝滑同步 GSC 数据**。
4. **新页面如何快速推送，并验证大模型有没有引用我的网站？** — 内置 **IndexNow 全球秒推**、**百度主动推送（带游标轮转，自动适配每日 10 条配额并随配额上涨自动扩容）**，以及基于实时搜索上下文的 **RAG-GEO 可见度拨测**（支持 DeepSeek 及任意 OpenAI 兼容 API）。

---

## 核心功能一览

- **14 项 SEO & GEO 体检矩阵**：定时自动巡检 + 单站即时重检 + 评分历史趋势图 + 在线预览 `robots.txt` / `sitemap.xml` / `llms.txt` / `llms-full.txt`。
- **搜索 & AI 爬虫雷达**：按小时统计 AI / 海外搜索 / 国内搜索抓取趋势、Top 抓取路径、最近 4xx/5xx 报错样本。
- **官方搜索表现（GSC + Bing）**：双引擎曝光/点击/CTR/平均排名曲线、Top 搜索词、Top 落地页、CTR 优化机会词雷达与 Sitemap 错误监控。
- **自动推送与可见度拨测**：一键/定时向 IndexNow 与百度提交全站 Sitemap URL；区分品牌词（Brand）与非品牌拉新痛点词（Non-Brand）监测 Bing 排名与大模型引用率。
- **可选 Umami 流量归因集成 & 中英双语 UI**：内置 **EN / 中文** 自动识别与顶栏一键切换；不依赖 Umami 即可独立运行；如果服务器已有 Umami，只需填写 `UMAMI_DB_URL` 即可只读聚合国内外访客占比、ChatGPT / Perplexity / DeepSeek / Kimi 等 AI 引流来源与落地页 CTA 转化。

---

## 一分钟 Docker Compose 快速启动

本地零配置体验（`.env` 为可选，内置 `postgres:16-alpine`，默认体验密码 `indexradar-demo`）：

```bash
git clone https://github.com/nghqqa/indexradar.git && cd indexradar
docker compose up -d --build
```

生产部署请复制 `.env.example` 为 `.env`，修改管理员密码、Session 密钥与数据库密码后执行 `docker compose up -d`：

```bash
cp .env.example .env
```

```env
ADMIN_PASSWORD=your-strong-admin-password
SESSION_SECRET=replace-with-a-random-64-char-hex-string
POSTGRES_PASSWORD=your-strong-db-password
# 可选：首次启动自动预置站点（逗号分隔）
SEED_SITES=example.com,docs.example.com
# 国内服务器推荐取消下面注释加速 Docker 构建：
PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple
```

访问 `http://127.0.0.1:8790`（生产环境建议参考 [`deploy/nginx-indexradar.conf`](./deploy/nginx-indexradar.conf) 配置 HTTPS 反代并加上 `X-Robots-Tag: noindex, nofollow`）。在后台「**站点与设置**」页面可直接配置 **企业微信 / 飞书 / 钉钉 / Slack / Discord Webhook**，开启宕机/SSL 告警与每周一 09:00 **Weekly Top 3 优先行动周报**自动推送。

> **已有 Umami 的服务器**：可使用 [`docker-compose.with-umami.yml`](./docker-compose.with-umami.yml) 复用现有 PostgreSQL 实例，无需多起一个数据库容器。

---

## 配置 Nginx 开启搜索 & AI 爬虫雷达（可选）

在宿主机 Nginx 的 `http { ... }` 块中加入 [`deploy/nginx-indexradar.conf`](./deploy/nginx-indexradar.conf) 中的 TSV 日志格式：

```nginx
log_format indexradar_tsv '$time_iso8601\t$host\t$remote_addr\t$status\t'
                          '$request_method\t$request_uri\t$request_time\t'
                          '$http_referer\t$http_user_agent';

access_log /var/log/nginx/indexradar.access.log indexradar_tsv;
```

在 `.env` 中设置 `HOST_NGINX_LOG_DIR=/var/log/nginx` 并重载 Nginx（`nginx -t && systemctl reload nginx`），IndexRadar 将每 60 秒自动增量解析最新爬虫日志。

---

## 接入 Google Search Console（可选，支持国内服务器桥接）

如果部署机器位于中国大陆无法直连 `googleapis.com`，除了在面板配置海外代理外，也可以在本机或 GitHub Actions 定时任务中运行内置桥接脚本 [`scripts/sync_gsc_local.py`](./scripts/sync_gsc_local.py)：

```bash
pip install google-auth requests httpx
python scripts/sync_gsc_local.py \
  --creds ./gsc-service-account.json \
  --site sc-domain:example.com \
  --hub https://radar.example.com \
  --token <在控制台「搜索表现」页复制的 Ingest Token>
```

---

## MCP Server（`mcp_server.py`）

仓库内置零第三方依赖的 **Model Context Protocol（MCP）服务端**（无需 Docker、PostgreSQL 或 `pip install`），可直接接入 **Claude Code / Cursor / Codex / Antigravity / Windsurf / Claude Desktop**（完整配置、Docker 挂载与常见报错排查见 [`docs/mcp.md`](./docs/mcp.md#简体中文)）：

```bash
# 方式 1（推荐）：通过 uvx 从 PyPI 免克隆一行接入（自动管理 Python 3.10+ 环境）
claude mcp add indexradar -s user -- uvx indexradar-mcp

# 方式 2：从本地克隆直接运行（仅需 Python 3.10+ 标准库）
claude mcp add indexradar -s user -- python3 /你的路径/indexradar/mcp_server.py  # macOS / Linux
claude mcp add indexradar -s user -- python E:/indexradar/mcp_server.py           # Windows
```

Docker / Glama 容器化部署请使用独立的非 root **`Dockerfile.mcp`**（根目录 `Dockerfile` 仍用于 Web Dashboard）。内置 7 个纯只读工具：`seo_geo_audit`（14 项 SEO+GEO 实时体检）、`seo_geo_compare`（2–5 站并发横向对比）、`seo_inspect_asset`（透视 `robots.txt`/`sitemap.xml`/`llms.txt`/Markdown 协商）、`seo_crawl_sitemap_sample`（Sitemap 内页并发抽检 4xx/重复标题/Canonical/薄内容）、`seo_audit_local_repo`（本地项目离线体检）、`seo_generate_fix_plan`（按框架自动生成 P0/P1/P2 修复配置补丁）与 `seo_bot_log_summary`（Nginx AI 爬虫日志统计）。

### GitHub Actions PR 质量门禁（开箱即用 CI）

将 [`deploy/github-action-seo-gate.yml`](./deploy/github-action-seo-gate.yml) 复制到你的网站仓库 `.github/workflows/seo-gate.yml`，每次提 PR 自动执行 14 项评分 + Sitemap 内页死链/重复标题抽检，并将 Markdown 评分表贴到 PR 评论（低于阈值自动拦阻合并）：

```bash
# 本机或 CI 中免克隆一行运行（uvx）
uvx --from indexradar-mcp indexradar-audit https://example.com --sample-pages 10 --min-score 85 --fail-on-sample-errors
```

### Glama MCP 目录页与在线试用

IndexRadar 已正式通过官方认证并上线 [Glama MCP 目录](https://glama.ai/mcp/servers/nghqqa/indexradar)。在本地安装前，你可以直接：

- 浏览全部 7 个纯只读 SEO/GEO 工具定义与质量评分
- 通过 [MCP Inspector](https://glama.ai/mcp/inspector) 在线测试服务端响应

<a href="https://glama.ai/mcp/servers/nghqqa/indexradar"><img width="380" height="200" src="https://glama.ai/mcp/servers/nghqqa/indexradar/badges/card.svg" alt="IndexRadar MCP server" /></a>

---

## AI Agent Skill（`SKILL.md`）

不想先部署服务端、希望直接在 **Claude Code / Cursor / Codex / Antigravity** 中复用 IndexRadar 的 14 项 SEO & GEO 体检口径（`50 + 50 = 100`）？仓库内置了零第三方依赖、纯只读的配套 Skill：[`skills/indexradar-seo-geo-audit/`](./skills/indexradar-seo-geo-audit/)。

```bash
# 复制到 Agent 技能目录（以 Claude Code 为例）
cp -r skills/indexradar-seo-geo-audit ~/.claude/skills/

# 也可以直接运行零依赖的 Python 3.10+ 审计脚本
python skills/indexradar-seo-geo-audit/scripts/audit_site.py https://example.com
python skills/indexradar-seo-geo-audit/scripts/audit_site.py https://example.com --json
```

内含完整 14 项评分细则、AI 爬虫名单，以及 `robots.txt` / `llms.txt` / `llms-full.txt` / JSON-LD / IndexNow / `indexradar_tsv` Nginx 日志即用模板，无需任何 API Key。

---

## 开源协议

## 商业体检与代部署支持

IndexRadar 本身永久 MIT 开源免费。如果你的独立站、出海 SaaS 或外贸官网希望由我们直接落地 SEO/GEO 整改、配置 `llms.txt`/JSON-LD/爬虫雷达或私有部署 IndexRadar + CI 门禁，可查看 [专项体检与工程代改方案](https://radar.nghqqa.cn/zh/#services) 或联系 `hi@nghqqa.cn`。

基于 [MIT License](./LICENSE) 开源 © 2026 [nghqqa](https://github.com/nghqqa)
