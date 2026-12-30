# IndexRadar MCP Server Guide / 使用指南

[English](#english) · [简体中文](#简体中文)

---

<a id="english"></a>

## English

**IndexRadar MCP Server** (`mcp_server.py`) brings IndexRadar's exact **14-point SEO & GEO (AI Search) audit rubric (`SEO 50 + GEO 50 = 100`)**, competitive benchmarking, asset inspection, offline local repo checks, and Nginx AI crawler log analysis directly into any MCP-compatible AI client (**Claude Code, Cursor, Codex, Antigravity, Windsurf, Claude Desktop**).

- **Zero external dependencies**: Python 3.10+ standard library only (`pip install` is **not** required).
- **100% read-only & safe**: Never writes files, executes shell commands, or reads environment secrets. Live fetches enforce `http(s)://` only, same-site redirect boundaries, 2 MiB response caps, and strict TLS verification.
- **No server required**: Works standalone on your laptop without deploying Docker or PostgreSQL.

### Quick Setup

Clone the repository once:

```bash
git clone https://github.com/nghqqa/indexradar.git
```

#### Claude Code (CLI)

```bash
claude mcp add indexradar -s user -- python /absolute/path/to/indexradar/mcp_server.py
```

#### Cursor / Windsurf / Claude Desktop / Antigravity (`mcpServers` JSON)

Add the following entry to your client's MCP configuration file:

```json
{
  "mcpServers": {
    "indexradar": {
      "command": "python",
      "args": ["/absolute/path/to/indexradar/mcp_server.py"]
    }
  }
}
```

> **Windows users**: Replace `"/absolute/path/to/indexradar/mcp_server.py"` with `"C:/path/to/indexradar/mcp_server.py"` (or `"C:\\path\\to\\indexradar\\mcp_server.py"`), and ensure `python` resolves to Python 3.10+.

Verify the server starts cleanly:

```bash
python /absolute/path/to/indexradar/mcp_server.py --version
```

### Available Tools (5 Read-Only Tools)

| Tool | Description | Key Parameters |
| :--- | :--- | :--- |
| `seo_geo_audit` | Run the 14-point SEO (50) + GEO (50) = 100 live audit on any `http(s)://` URL with P0/P1/P2 fixes. | `url` *(required)*, `region_focus` (`global`\|`cn`), `timeout` (`2..30`), `format` (`markdown`\|`json`) |
| `seo_geo_compare` | Benchmark 2–5 websites side-by-side (scores, TTFB, SSR text length, sitemap size, AI crawler readiness, top P0/P1 gaps). | `urls` *(required, 2–5 URLs)*, `region_focus`, `timeout` |
| `seo_inspect_asset` | Fetch and analyze a specific asset: `robots.txt` (AI bot allow/block check), `sitemap.xml` (URL count & samples), `llms.txt`, `llms-full.txt`, or `markdown` (`Accept: text/markdown` probe). | `url` *(required)*, `asset` *(required)*, `timeout`, `max_chars` (`500..12000`) |
| `seo_audit_local_repo` | Run an offline 14-point SEO & GEO audit on a local frontend/static repo or build directory (scans root, `public/`, `dist/`, `static/`, `out/`, `website/`, `docs/`). | `path` *(required)*, `domain` *(default: `example.com`)*, `region_focus` |
| `seo_bot_log_summary` | Parse a local Nginx access log (IndexRadar TSV or standard Combined format) to summarize AI bots vs. search bots, 2xx/3xx/4xx/5xx health, top paths, and top crawler errors. | `log_path` *(required)*, `top_n` (`1..50`), `max_bytes` (`64 KiB..20 MiB`) |

### Example Prompts

- *"Audit `https://example.com` with IndexRadar MCP and list the top P0/P1 SEO and GEO fixes."*
- *"Compare `https://mysite.com` against `https://competitor1.com` and `https://competitor2.com` for AI search readiness."*
- *"Inspect `robots.txt` and `llms.txt` on `https://example.com` to see if OAI-SearchBot or ClaudeBot is blocked."*
- *"Run an offline SEO & GEO audit on `./dist` for domain `docs.example.com` before I deploy."*
- *"Summarize AI crawler traffic and 4xx/5xx errors in `/var/log/nginx/indexradar.access.log`."*

---

<a id="简体中文"></a>

## 简体中文

**IndexRadar MCP Server**（`mcp_server.py`）将 IndexRadar 的 **14 项 SEO + GEO（AI 搜索就绪度）100 分体检引擎（SEO 50 + GEO 50）**、竞品横向对比、关键资产透视、本地代码库离线体检与 Nginx AI 爬虫日志分析，直接接入任意支持 MCP 协议的 AI 客户端（**Claude Code、Cursor、Codex、Antigravity、Windsurf、Claude Desktop**）。

- **零第三方依赖**：仅依赖 Python 3.10+ 标准库，**无需 `pip install`**。
- **100% 只读安全**：不修改任何文件、不执行 Shell、不读取环境变量密钥；联网拉取强制限制 `http(s)://`、同站跳转边界、单响应 2 MiB 上限与严格 TLS 证书校验。
- **无需部署服务端**：不依赖 Docker 或 PostgreSQL，拉下仓库即可在本地直接用。

### 快速接入

先克隆仓库：

```bash
git clone https://github.com/nghqqa/indexradar.git
```

#### Claude Code（命令行一行接入）

```bash
claude mcp add indexradar -s user -- python /你的路径/indexradar/mcp_server.py
```

#### Cursor / Windsurf / Claude Desktop / Antigravity（`mcpServers` JSON 配置）

在对应客户端的 MCP 配置文件中加入：

```json
{
  "mcpServers": {
    "indexradar": {
      "command": "python",
      "args": ["/你的路径/indexradar/mcp_server.py"]
    }
  }
}
```

> **Windows 用户提示**：将路径替换为正斜杠形式（如 `"E:/indexradar/mcp_server.py"`），并确保 `python` 为 Python 3.10+。

验证本地可正常启动：

```bash
python /你的路径/indexradar/mcp_server.py --version
```

### 工具清单（5 个只读工具）

| 工具名 | 功能说明 | 核心参数 |
| :--- | :--- | :--- |
| `seo_geo_audit` | 对任意公网 `http(s)://` 网址执行 14 项 SEO（50）+ GEO（50）= 100 分体检，输出 Markdown 报告或 JSON 及 P0/P1/P2 修复建议。 | `url` *(必填)*、`region_focus`（`global`\|`cn`）、`timeout`（`2..30`）、`format`（`markdown`\|`json`） |
| `seo_geo_compare` | 横向对比 2–5 个网站（自有站 vs 竞品/标杆站）的综合得分、TTFB、SSR 文本厚度、Sitemap 规模、AI 爬虫放行情况与核心差距。 | `urls` *(必填，2–5 个 URL)*、`region_focus`、`timeout` |
| `seo_inspect_asset` | 拉取并结构化解析指定 SEO/GEO 资产：`robots.txt`（附 AI 爬虫拦截分析）、`sitemap.xml`（URL 总数与样例）、`llms.txt`、`llms-full.txt` 或 `markdown`（探测 `Accept: text/markdown` 协商）。 | `url` *(必填)*、`asset` *(必填)*、`timeout`、`max_chars`（`500..12000`） |
| `seo_audit_local_repo` | 纯离线只读审计本地前端/静态项目目录（自动扫描根目录及 `public/`、`dist/`、`static/`、`out/`、`website/`、`docs/`），适合上线前自检。 | `path` *(必填)*、`domain`（默认 `example.com`）、`region_focus` |
| `seo_bot_log_summary` | 只读解析本地 Nginx 访问日志（兼容 IndexRadar TSV 与标准 Combined 格式），统计 30+ AI/搜索爬虫抓取量、2xx/3xx/4xx/5xx 健康度与 Top 异常路径。 | `log_path` *(必填)*、`top_n`（`1..50`）、`max_bytes`（`64 KiB..20 MiB`） |

### 常用对话示例

- 「用 IndexRadar MCP 给 `https://example.com` 做一次 SEO 和 GEO 体检，按 P0/P1 列出最值得修的问题。」
- 「横向对比一下 `https://mysite.com` 和两个竞品站的 AI 搜索就绪度和 TTFB。」
- 「帮我查一下 `https://example.com` 的 `robots.txt` 和 `llms.txt`，看看有没有误拦 GPTBot 或 ClaudeBot。」
- 「发版前先离线审计一下我本地的 `./dist` 目录，域名按 `docs.example.com` 算。」
- 「分析一下这份 Nginx 日志 `/var/log/nginx/indexradar.access.log`，重点看 AI 爬虫抓取情况和 4xx/5xx 报错。」
