<!-- mcp-name: io.github.nghqqa/indexradar -->

# IndexRadar MCP Server Guide / 使用指南

[English](#english) · [简体中文](#简体中文)

---

<a id="english"></a>

## English

**IndexRadar MCP Server** (`mcp_server.py`) brings IndexRadar's exact **14-point SEO & GEO (AI Search) audit rubric (`SEO 50 + GEO 50 = 100`)**, competitive benchmarking, asset inspection, offline local repo checks, and Nginx AI crawler log analysis directly into any MCP-compatible AI client (**Claude Code, Cursor, Codex, Antigravity, Windsurf, Claude Desktop**).

- **Zero external dependencies**: Python 3.10+ standard library only (`pip install` is **not** required).
- **100% read-only & safe**: Never writes files, executes shell commands, or reads environment secrets. Live fetches enforce `http(s)://` only, block private/loopback/link-local/cloud-metadata IPs by default (SSRF protection; for local TUN Fake-IP proxies like Clash/Mihomo/Surge using `198.18.0.0/15`, prefer HTTP/HTTPS proxy env vars or opt in narrowly with `INDEXRADAR_ALLOW_FAKE_IP=1`; full private-net opt-in only via `INDEXRADAR_ALLOW_PRIVATE_NET=1`), enforce same-site redirect boundaries, 2 MiB response caps, and strict TLS verification.
- **No server required**: Works standalone on your laptop without deploying Docker or PostgreSQL.

### Quick Setup

#### Option 1: Zero-Clone Quick Start with `uvx` (Recommended)

No `git clone`, no manual file paths, and `uvx` automatically handles Python 3.10+ even if your system default Python is older:

**Claude Code (CLI):**

```bash
claude mcp add indexradar -s user -- uvx --from git+https://github.com/nghqqa/indexradar.git indexradar-mcp
```

**Cursor / Windsurf / Claude Desktop / Antigravity (`mcpServers` JSON):**

```json
{
  "mcpServers": {
    "indexradar": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/nghqqa/indexradar.git", "indexradar-mcp"]
    }
  }
}
```

#### Option 2: Run from a Local Clone (No `uv` Needed, Python 3.10+ Stdlib Only)

Clone the repository once:

```bash
git clone https://github.com/nghqqa/indexradar.git
```

**Claude Code (CLI):**

```bash
# macOS / Linux
claude mcp add indexradar -s user -- python3 /absolute/path/to/indexradar/mcp_server.py

# Windows
claude mcp add indexradar -s user -- python C:/path/to/indexradar/mcp_server.py
```

**Cursor / Windsurf / Claude Desktop / Antigravity (`mcpServers` JSON):**

Add the following entry to your client's MCP configuration file (use `python3` on macOS/Linux, or `python` on Windows):

```json
{
  "mcpServers": {
    "indexradar": {
      "command": "python3",
      "args": ["/absolute/path/to/indexradar/mcp_server.py"]
    }
  }
}
```

> **Windows users**: Use `"command": "python"`, replace the script path with `"C:/path/to/indexradar/mcp_server.py"` (or `"C:\\path\\to\\indexradar\\mcp_server.py"`), and verify `python --version` is **3.10+**.

Verify the server starts cleanly:

```bash
python3 /absolute/path/to/indexradar/mcp_server.py --version   # macOS / Linux
python /absolute/path/to/indexradar/mcp_server.py --version    # Windows
```

#### Option 3: Docker & Glama Deployment (`Dockerfile.mcp`)

The repository root `Dockerfile` builds the **FastAPI Web Dashboard** (`uvicorn main:app --port 8790`). For MCP stdio hosting and **Glama** submissions, use the dedicated zero-dependency **`Dockerfile.mcp`** (runs as a non-root user on `python:3.11-slim` and copies only `mcp_server.py` and `skills/indexradar-seo-geo-audit/scripts/audit_site.py`):

```bash
docker build -f Dockerfile.mcp -t indexradar-mcp .
docker run --rm -i indexradar-mcp
```

In `mcpServers` JSON (3 live web tools work out of the box):

```json
{
  "mcpServers": {
    "indexradar": {
      "command": "docker",
      "args": ["run", "--rm", "-i", "indexradar-mcp"]
    }
  }
}
```

> **Using local tools (`seo_audit_local_repo` / `seo_bot_log_summary`) inside Docker**: A container cannot see host files unless you mount them read-only with `-v`. For example:
>
> ```json
> {
>   "mcpServers": {
>     "indexradar": {
>       "command": "docker",
>       "args": [
>         "run", "--rm", "-i",
>         "-v", "/path/to/your-site:/workspace:ro",
>         "-v", "/var/log/nginx:/var/log/nginx:ro",
>         "indexradar-mcp"
>       ]
>     }
>   }
> }
> ```
>
> Then pass `/workspace` or `/var/log/nginx/indexradar.access.log` as the tool path.

> **Glama listing note**: `glama.json` follows `https://glama.ai/mcp/schemas/server.json` (which only accepts `maintainers`). When configuring the Docker build in Glama's admin dashboard, explicitly point the Dockerfile path to **`Dockerfile.mcp`** rather than the root `Dockerfile`.

#### Ask Your AI Agent to Install It

Paste this directly into Claude Code, Cursor, Codex, or Antigravity:

> *"Install the IndexRadar MCP server (`https://github.com/nghqqa/indexradar`) for my MCP client. Prefer `uvx --from git+https://github.com/nghqqa/indexradar.git indexradar-mcp` if `uvx` is available, otherwise clone the repo and wire `mcp_server.py` with Python 3.10+. Verify with `--version` and run a quick `seo_geo_audit` on `https://example.com`."*

### Available Tools (5 Read-Only Tools)

| Tool | Description | Key Parameters |
| :--- | :--- | :--- |
| `seo_geo_audit` | Run the 14-point SEO (50) + GEO (50) = 100 live audit on any `http(s)://` URL with P0/P1/P2 fixes. Subpaths (e.g. `/zh/`) are preserved for HTML & `Accept: text/markdown` checks; site-wide assets (`/robots.txt`, `/sitemap.xml`, `/llms.txt`, `/llms-full.txt`) are fetched from the origin root. | `url` *(required)*, `region_focus` (`global`\|`cn`), `timeout` (`2..30`), `format` (`markdown`\|`json`) |
| `seo_geo_compare` | Concurrently benchmark 2–5 distinct websites side-by-side (scores, TTFB, SSR text length, sitemap size, AI crawler readiness, top P0/P1 gaps). Deduplicates normalized URLs and isolates per-site errors. | `urls` *(required, 2–5 URLs)*, `region_focus`, `timeout` |
| `seo_inspect_asset` | Fetch and analyze a specific asset: `robots.txt` (AI bot allow/block & Sitemap directive check), `sitemap.xml` (URL count & samples), `llms.txt`, `llms-full.txt` (always from origin root), or `markdown` (probes `Accept: text/markdown` on the exact URL path passed). | `url` *(required)*, `asset` *(required)*, `timeout`, `max_chars` (`500..12000`) |
| `seo_audit_local_repo` | Run an offline 14-point SEO & GEO audit on a local frontend/static repo or build directory (locks onto the primary `index.html` directory across root, `dist/`, `build/`, `out/`, `.output/public/`, `public/`, `static/`, `website/`, `docs/`, then resolves assets from the same directory with fallback to `public/` and root). Clearly labels offline-simulated checks (`HTTPS/SSL`, `TTFB`) and skipped checks (`Accept: text/markdown`). | `path` *(required)*, `domain` *(default: `example.com`)*, `region_focus` |
| `seo_bot_log_summary` | Parse a local Nginx access log (IndexRadar TSV or standard Combined format) to summarize AI bots vs. search bots, 2xx/3xx/4xx/5xx health, top paths, and top crawler errors. | `log_path` *(required)*, `top_n` (`1..50`), `max_bytes` (`64 KiB..20 MiB`) |

### Example Prompts

- *"Audit `https://example.com` with IndexRadar MCP and list the top P0/P1 SEO and GEO fixes."*
- *"Compare `https://mysite.com` against `https://competitor1.com` and `https://competitor2.com` for AI search readiness."*
- *"Inspect `robots.txt` and `llms.txt` on `https://example.com` to see if OAI-SearchBot or ClaudeBot is blocked."*
- *"Run an offline SEO & GEO audit on `./dist` for domain `docs.example.com` before I deploy."*
- *"Summarize AI crawler traffic and 4xx/5xx errors in `/var/log/nginx/indexradar.access.log`."*

### Troubleshooting

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| `Blocked host '...' resolving to Fake-IP '198.18.x.x'` | Local TUN Fake-IP proxy (Clash / Mihomo / Surge / Sing-box) resolves public domains to `198.18.0.0/15`. | Prefer setting `HTTP_PROXY` / `HTTPS_PROXY`, or add `"env": {"INDEXRADAR_ALLOW_FAKE_IP": "1"}` to your `mcpServers` entry (narrowly allows `198.18.0.0/15` while keeping localhost & cloud metadata blocked). |
| Syntax error or `TypeError` on startup | Default `python` is older than 3.10 (common with system or older Conda environments). | Switch to `uvx` (Option 1), or point `"command"` to Python 3.10+ (`python3.11` / full executable path). Check with `python --version`. |
| `Directory does not exist` / `Log file does not exist` under Docker | Docker containers are isolated from the host filesystem by default. | Add `-v /host/path:/workspace:ro` to `docker run` args and pass the container path (`/workspace`). |
| Live audit blocked by WAF / no outbound internet | Target site challenges bots or your environment is offline. | Run `seo_audit_local_repo` against your local build output (`./dist`, `./out`, `./public`, etc.). |

---

<a id="简体中文"></a>

## 简体中文

**IndexRadar MCP Server**（`mcp_server.py`）将 IndexRadar 的 **14 项 SEO + GEO（AI 搜索就绪度）100 分体检引擎（SEO 50 + GEO 50）**、竞品横向对比、关键资产透视、本地代码库离线体检与 Nginx AI 爬虫日志分析，直接接入任意支持 MCP 协议的 AI 客户端（**Claude Code、Cursor、Codex、Antigravity、Windsurf、Claude Desktop**）。

- **零第三方依赖**：仅依赖 Python 3.10+ 标准库，**无需 `pip install`**。
- **100% 只读安全**：不修改任何文件、不执行 Shell、不读取环境变量密钥；联网拉取强制限制 `http(s)://`、默认拦截私网/回环/链路本地/云元数据 IP（SSRF 防护；若使用 Clash/Mihomo/Surge TUN Fake-IP `198.18.0.0/15`，建议改用 HTTP/HTTPS 代理环境变量，或仅通过 `INDEXRADAR_ALLOW_FAKE_IP=1` 精细放行 Fake-IP 网段；仅在可信本机调试时使用 `INDEXRADAR_ALLOW_PRIVATE_NET=1` 放行内网）、同站跳转边界、单响应 2 MiB 上限与严格 TLS 证书校验。
- **无需部署服务端**：不依赖 Docker 或 PostgreSQL，拉下仓库即可在本地直接用。

### 快速接入

#### 方式 1：用 `uvx` 免克隆一行接入（推荐）

无需 `git clone`、无需手写路径，且 `uvx` 会自动管理 Python 3.10+ 环境（即使本机默认是 Python 3.9 也能直接用）：

**Claude Code（命令行）：**

```bash
claude mcp add indexradar -s user -- uvx --from git+https://github.com/nghqqa/indexradar.git indexradar-mcp
```

**Cursor / Windsurf / Claude Desktop / Antigravity（`mcpServers` JSON 配置）：**

```json
{
  "mcpServers": {
    "indexradar": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/nghqqa/indexradar.git", "indexradar-mcp"]
    }
  }
}
```

#### 方式 2：从本地克隆直接运行（无需 `uv`，仅需 Python 3.10+ 标准库）

先克隆仓库：

```bash
git clone https://github.com/nghqqa/indexradar.git
```

**Claude Code（命令行）：**

```bash
# macOS / Linux
claude mcp add indexradar -s user -- python3 /你的路径/indexradar/mcp_server.py

# Windows
claude mcp add indexradar -s user -- python E:/indexradar/mcp_server.py
```

**Cursor / Windsurf / Claude Desktop / Antigravity（`mcpServers` JSON 配置）：**

在对应客户端的 MCP 配置文件中加入（macOS/Linux 用 `python3`，Windows 用 `python`）：

```json
{
  "mcpServers": {
    "indexradar": {
      "command": "python3",
      "args": ["/你的路径/indexradar/mcp_server.py"]
    }
  }
}
```

> **Windows 用户提示**：将 `command` 改为 `"python"`，路径替换为正斜杠形式（如 `"E:/indexradar/mcp_server.py"`），并用 `python --version` 确认版本 **>= 3.10**。

验证本地可正常启动：

```bash
python3 /你的路径/indexradar/mcp_server.py --version   # macOS / Linux
python /你的路径/indexradar/mcp_server.py --version    # Windows
```

#### 方式 3：Docker 与 Glama 收录部署（`Dockerfile.mcp`）

仓库根目录的 `Dockerfile` 用于构建 **FastAPI Web Dashboard**（`uvicorn main:app --port 8790`）。MCP 容器化运行与提报 **Glama** 时，请使用独立的零依赖 **`Dockerfile.mcp`**（基于 `python:3.11-slim`，非 root 用户运行，仅打包 `mcp_server.py` 与 `skills/indexradar-seo-geo-audit/scripts/audit_site.py`）：

```bash
docker build -f Dockerfile.mcp -t indexradar-mcp .
docker run --rm -i indexradar-mcp
```

在 `mcpServers` JSON 中通过 Docker 启动（3 个在线审计工具开箱即用）：

```json
{
  "mcpServers": {
    "indexradar": {
      "command": "docker",
      "args": ["run", "--rm", "-i", "indexradar-mcp"]
    }
  }
}
```

> **在 Docker 模式下使用本地工具（`seo_audit_local_repo` / `seo_bot_log_summary`）**：容器默认看不到宿主机文件，需要通过 `-v` 以只读模式挂载目录，例如：
>
> ```json
> {
>   "mcpServers": {
>     "indexradar": {
>       "command": "docker",
>       "args": [
>         "run", "--rm", "-i",
>         "-v", "/你的网站目录:/workspace:ro",
>         "-v", "/var/log/nginx:/var/log/nginx:ro",
>         "indexradar-mcp"
>       ]
>     }
>   }
> }
> ```
>
> 调用工具时传入容器内路径 `/workspace` 或 `/var/log/nginx/indexradar.access.log` 即可。

> **Glama 提报说明**：`glama.json` 遵循 `https://glama.ai/mcp/schemas/server.json`（仅允许 `maintainers` 字段）。在 Glama 后台配置镜像构建时，请明确指定 Dockerfile 路径为 **`Dockerfile.mcp`**，不要使用根目录的 Web Dashboard `Dockerfile`。

#### 让 AI 帮你一键安装

直接把下面这句话发给 Claude Code、Cursor、Codex 或 Antigravity：

> 「帮我把 IndexRadar MCP Server（`https://github.com/nghqqa/indexradar`）接入当前客户端：如果本机有 `uvx`，直接配置 `uvx --from git+https://github.com/nghqqa/indexradar.git indexradar-mcp`；否则克隆仓库并用 Python 3.10+ 接入 `mcp_server.py`。配置完成后验证 `--version`，并对 `https://example.com` 跑一次 `seo_geo_audit` 确认可用。」

### 工具清单（5 个只读工具）

| 工具名 | 功能说明 | 核心参数 |
| :--- | :--- | :--- |
| `seo_geo_audit` | 对任意公网 `http(s)://` 网址执行 14 项 SEO（50）+ GEO（50）= 100 分体检，输出 Markdown 报告或 JSON 及 P0/P1/P2 修复建议。传入子路径（如 `/zh/`）时保留路径用于抓取 HTML 与 `Accept: text/markdown` 探测，站点级资产（`/robots.txt`、`/sitemap.xml`、`/llms.txt`、`/llms-full.txt`）仍从根路径拉取。 | `url` *(必填)*、`region_focus`（`global`\|`cn`）、`timeout`（`2..30`）、`format`（`markdown`\|`json`） |
| `seo_geo_compare` | 并发横向对比 2–5 个不重复网站（自有站 vs 竞品/标杆站）的综合得分、TTFB、SSR 文本厚度、Sitemap 规模、AI 爬虫放行情况与核心差距；自动归一化去重，单站异常不拖垮整体对比。 | `urls` *(必填，2–5 个 URL)*、`region_focus`、`timeout` |
| `seo_inspect_asset` | 拉取并结构化解析指定 SEO/GEO 资产：`robots.txt`（附 AI 爬虫拦截与 Sitemap 指令分析）、`sitemap.xml`（URL 总数与样例）、`llms.txt`、`llms-full.txt`（均从根路径拉取）或 `markdown`（按传入的完整 URL 路径探测 `Accept: text/markdown` 协商）。 | `url` *(必填)*、`asset` *(必填)*、`timeout`、`max_chars`（`500..12000`） |
| `seo_audit_local_repo` | 纯离线只读审计本地前端/静态项目目录（优先锁定包含 `index.html` 的主目录，覆盖根目录、`dist/`、`build/`、`out/`、`.output/public/`、`public/`、`static/`、`website/`、`docs/`，再优先从同目录查找站点资产并回退 `public/` 与根目录）；报告头部显式标注离线模拟/跳过项（`HTTPS/SSL`、`TTFB`、`Accept: text/markdown`）。 | `path` *(必填)*、`domain`（默认 `example.com`）、`region_focus` |
| `seo_bot_log_summary` | 只读解析本地 Nginx 访问日志（兼容 IndexRadar TSV 与标准 Combined 格式），统计 30+ AI/搜索爬虫抓取量、2xx/3xx/4xx/5xx 健康度与 Top 异常路径。 | `log_path` *(必填)*、`top_n`（`1..50`）、`max_bytes`（`64 KiB..20 MiB`） |

### 常用对话示例

- 「用 IndexRadar MCP 给 `https://example.com` 做一次 SEO 和 GEO 体检，按 P0/P1 列出最值得修的问题。」
- 「横向对比一下 `https://mysite.com` 和两个竞品站的 AI 搜索就绪度和 TTFB。」
- 「帮我查一下 `https://example.com` 的 `robots.txt` 和 `llms.txt`，看看有没有误拦 GPTBot 或 ClaudeBot。」
- 「发版前先离线审计一下我本地的 `./dist` 目录，域名按 `docs.example.com` 算。」
- 「分析一下这份 Nginx 日志 `/var/log/nginx/indexradar.access.log`，重点看 AI 爬虫抓取情况和 4xx/5xx 报错。」

### 常见问题排查（Troubleshooting）

| 现象 | 原因 | 解决方法 |
| :--- | :--- | :--- |
| 报错 `resolving to Fake-IP '198.18.x.x'` | 开启了 Clash / Mihomo / Surge / Sing-box 的 TUN Fake-IP 模式，公网域名被解析到 `198.18.0.0/15`。 | 优先配置 `HTTP_PROXY` / `HTTPS_PROXY`，或在 `mcpServers` 里增加 `"env": {"INDEXRADAR_ALLOW_FAKE_IP": "1"}`（仅精准放行 `198.18.0.0/15`，仍拦截本机回环与云元数据地址）。 |
| 启动报语法错误或 `TypeError` | 系统默认 `python` 版本低于 3.10（常见于旧版 Conda 或系统 Python）。 | 改用 `uvx`（方式 1），或在 `"command"` 中显式指定 Python 3.10+ 路径（用 `python --version` 自检）。 |
| Docker 模式下报目录或日志文件不存在 | 容器默认无法读取宿主机文件系统。 | 在 `docker run` 参数里加 `-v /宿主机路径:/workspace:ro`，并在调用工具时传容器内路径 `/workspace`。 |
| 线上抓取被 WAF 拦截或无外网环境 | 目标站拦截爬虫或处于离线环境。 | 改用 `seo_audit_local_repo` 直接离线审计本地构建目录（如 `./dist`、`./out`、`./public`）。 |
