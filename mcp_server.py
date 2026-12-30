#!/usr/bin/env python3
"""IndexRadar MCP Server — 14-point SEO & GEO (AI Search) audit & crawler log analysis over stdio.

Zero third-party dependencies (Python 3.10+ standard library only).
Implements newline-delimited JSON-RPC 2.0 over stdio (MCP protocol 2025-06-18).

Tools (5 read-only tools):
    seo_geo_audit(url, ...)          Run live 14-point SEO (50) + GEO (50) = 100 audit on a URL
    seo_geo_compare(urls, ...)       Benchmark 2-5 websites side-by-side across SEO & GEO metrics
    seo_inspect_asset(url, asset)    Inspect robots.txt, sitemap.xml, llms.txt, llms-full.txt, or markdown negotiation
    seo_audit_local_repo(path, ...)  Offline 14-point SEO & GEO audit on a local web repo or build directory
    seo_bot_log_summary(log_path)    Summarize AI & search crawler hits, status codes, and 4xx/5xx errors from Nginx logs

Usage (any MCP client):
    claude mcp add indexradar -s user -- python /path/to/indexradar/mcp_server.py
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent
SKILL_SCRIPTS_DIR = REPO_ROOT / "skills" / "indexradar-seo-geo-audit" / "scripts"
BACKEND_DIR = REPO_ROOT / "backend"

for _p in (SKILL_SCRIPTS_DIR, BACKEND_DIR):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import audit_site  # noqa: E402

try:
    from config import BOT_PATTERNS as _BACKEND_BOT_PATTERNS  # noqa: E402
except Exception:
    _BACKEND_BOT_PATTERNS = None

SERVER_NAME = "indexradar"
SERVER_VERSION = "1.0.0"
PROTO = "2025-06-18"
MAX_TOOL_OUTPUT_CHARS = 32_000
MAX_LOCAL_FILE_BYTES = 2 * 1024 * 1024

SERVER_INSTRUCTIONS = (
    "IndexRadar MCP is a read-only, zero-dependency technical SEO and GEO (AI Search readiness) "
    "audit and crawler-log analysis server implementing the exact 14-point IndexRadar rubric "
    "(SEO 50 + GEO 50 = 100).\n\n"
    "Recommended workflow:\n"
    "1. Live single-site audit: call `seo_geo_audit` on an http(s):// URL to get the 100-point scorecard, "
    "14-check breakdown table, and P0/P1/P2 prioritized fixes.\n"
    "2. Competitive benchmarking: call `seo_geo_compare` with 2-5 URLs (e.g., your site vs. competitors) "
    "to compare SEO/GEO scores, TTFB, SSR text thickness, sitemap size, and AI crawler readiness side-by-side.\n"
    "3. Deep asset inspection: call `seo_inspect_asset` to inspect raw `robots.txt` (with AI bot policy breakdown), "
    "`sitemap.xml` (with URL count and samples), `llms.txt`, `llms-full.txt`, or `Accept: text/markdown` negotiation.\n"
    "4. Pre-deploy / offline audit: call `seo_audit_local_repo` on a local frontend/static project directory "
    "(HTML, Astro, Vite, Next.js, Docs) to audit without network access.\n"
    "5. Crawler log radar: call `seo_bot_log_summary` on a local Nginx access log (standard Combined or IndexRadar TSV) "
    "to inspect AI bot vs. search bot volume, 2xx/3xx/4xx/5xx health, and top crawler error paths.\n\n"
    "All tools are strictly read-only and never modify files, execute shell commands, or read environment secrets."
)

FALLBACK_BOT_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("OAI-SearchBot", "ai", "oai-searchbot"),
    ("ChatGPT-User", "ai", "chatgpt-user"),
    ("GPTBot", "ai", "gptbot"),
    ("PerplexityBot", "ai", "perplexitybot"),
    ("Perplexity-User", "ai", "perplexity-user"),
    ("Claude-SearchBot", "ai", "claude-searchbot"),
    ("Claude-User", "ai", "claude-user"),
    ("ClaudeBot", "ai", "claudebot"),
    ("Anthropic-AI", "ai", "anthropic-ai"),
    ("Google-Extended", "ai", "google-extended"),
    ("Applebot-Extended", "ai", "applebot-extended"),
    ("Meta-ExternalAgent", "ai", "meta-externalagent"),
    ("Amazonbot", "ai", "amazonbot"),
    ("CCBot", "ai", "ccbot"),
    ("Cohere-AI", "ai", "cohere-ai"),
    ("DeepSeekBot", "ai", "deepseek"),
    ("YouBot", "ai", "youbot"),
    ("Googlebot", "search_global", "googlebot"),
    ("GoogleOther", "search_global", "googleother"),
    ("Bingbot", "search_global", "bingbot"),
    ("Applebot", "search_global", "applebot"),
    ("YandexBot", "search_global", "yandexbot"),
    ("DuckDuckBot", "search_global", "duckduckbot"),
    ("Naver Yeti", "search_global", "yeti/"),
    ("Baiduspider", "search_cn", "baiduspider"),
    ("Bytespider", "search_cn", "bytespider"),
    ("YisouSpider", "search_cn", "yisouspider"),
    ("SogouSpider", "search_cn", "sogou"),
    ("360Spider", "search_cn", "360spider"),
    ("PetalBot", "search_cn", "petalbot"),
    ("Shenma", "search_cn", "shenmaspider"),
)

BOT_PATTERNS = tuple(_BACKEND_BOT_PATTERNS) if _BACKEND_BOT_PATTERNS else FALLBACK_BOT_PATTERNS

COMBINED_LOG_RE = re.compile(
    r'^(?P<ip>\S+)\s+\S+\s+\S+\s+\[(?P<time>[^\]]+)\]\s+'
    r'"(?P<method>[A-Z]+)\s+(?P<uri>\S+)(?:\s+[^"]*)?"\s+'
    r'(?P<status>\d{3})\s+\d+\s+"(?P<referer>[^"]*)"\s+"(?P<ua>[^"]*)"'
)

SITEMAP_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)


def _clamp_timeout(raw: Any, default: float = audit_site.DEFAULT_TIMEOUT) -> float:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError("timeout must be a number between 2 and 30.")
    return max(2.0, min(30.0, float(raw)))


def _clamp_int(raw: Any, name: str, default: int, lo: int, hi: int) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"{name} must be an integer between {lo} and {hi}.")
    return max(lo, min(hi, raw))


def _validate_region_focus(raw: Any) -> str:
    val = "global" if raw is None else str(raw).strip().lower()
    if val not in ("global", "cn"):
        raise ValueError("region_focus must be 'global' or 'cn'.")
    return val


def _classify_bot(ua: str) -> tuple[str, str] | None:
    if not ua or ua == "-":
        return None
    low = ua.lower()
    for name, category, needle in BOT_PATTERNS:
        if needle in low:
            return name, category
    return None


# ---------------- Tool Implementations ----------------

def t_seo_geo_audit(
    url: str,
    region_focus: str = "global",
    timeout: float = audit_site.DEFAULT_TIMEOUT,
    output_format: str = "markdown",
) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url is required and must be a non-empty http:// or https:// URL.")
    rf = _validate_region_focus(region_focus)
    t = _clamp_timeout(timeout)
    fmt = (output_format or "markdown").strip().lower()
    if fmt not in ("markdown", "json"):
        raise ValueError("format must be 'markdown' or 'json'.")

    result = audit_site.audit_url(url.strip(), timeout=t, region_focus=rf)
    if fmt == "json":
        return json.dumps(result, ensure_ascii=False, indent=2)
    return audit_site.format_markdown_report(result)


def t_seo_geo_compare(
    urls: list[str],
    region_focus: str = "global",
    timeout: float = audit_site.DEFAULT_TIMEOUT,
) -> str:
    if not isinstance(urls, list) or len(urls) < 2 or len(urls) > 5:
        raise ValueError("urls must be a list of 2 to 5 http(s):// URLs.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in urls:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("Every item in urls must be a non-empty string.")
        u = item.strip()
        audit_site.validate_target_url(u)
        if u not in seen:
            seen.add(u)
            cleaned.append(u)
    if len(cleaned) < 2:
        raise ValueError("Provide at least 2 distinct URLs to compare.")

    rf = _validate_region_focus(region_focus)
    t = _clamp_timeout(timeout)

    results: list[dict[str, Any]] = []
    for u in cleaned:
        results.append(audit_site.audit_url(u, timeout=t, region_focus=rf))

    ranked = sorted(results, key=lambda r: (r["overall_score"], r["geo_score"], -r.get("ttfb_ms", 0)), reverse=True)
    leader = ranked[0]

    lines = [
        "## IndexRadar SEO & GEO Side-by-Side Comparison",
        "",
        "| Site | Overall | SEO | GEO | HTTP / TTFB | SSR Chars | Sitemap URLs | AI Bots Blocked | llms.txt | llms-full | Markdown |",
        "| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |",
    ]
    for r in ranked:
        robots = (r.get("checks") or {}).get("robots") or {}
        blocked_cnt = len(robots.get("blocked_ai_bots", []))
        lines.append(
            f"| `{r['domain']}` | **{r['overall_score']}/100** | {r['seo_score']}/50 | {r['geo_score']}/50 | "
            f"`{r.get('http_status') or 'ERR'}` / {r.get('ttfb_ms', 0)}ms | {r['text_length']} | {r['sitemap_urls']} | "
            f"{blocked_cnt} | {'yes' if r['has_llms'] else 'no'} | {'yes' if r['has_llms_full'] else 'no'} | "
            f"{'yes' if r['supports_markdown'] else 'no'} |"
        )

    lines.extend([
        "",
        f"### Benchmark Leader: `{leader['domain']}` ({leader['overall_score']}/100)",
        "",
        "### Top P0 / P1 Gaps per Site",
    ])
    for r in ranked:
        top_issues = [i for i in r.get("issues", []) if i["priority"] in ("P0", "P1")][:4]
        if not top_issues:
            lines.append(f"- **`{r['domain']}`**: Zero P0/P1 blockers.")
        else:
            joined = "; ".join(f"[{i['priority']}] {i['title']}" for i in top_issues)
            lines.append(f"- **`{r['domain']}`**: {joined}")

    return "\n".join(lines)


def t_seo_inspect_asset(
    url: str,
    asset: str,
    timeout: float = audit_site.DEFAULT_TIMEOUT,
    max_chars: int = 4000,
) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url is required and must be a non-empty http:// or https:// URL.")
    _, host, base_origin, _ = audit_site.validate_target_url(url.strip())
    t = _clamp_timeout(timeout)
    cap = _clamp_int(max_chars, "max_chars", 4000, 500, 12000)

    asset_key = (asset or "").strip().lower()
    asset_map: dict[str, tuple[str, dict[str, str] | None]] = {
        "robots.txt": ("/robots.txt", None),
        "sitemap.xml": ("/sitemap.xml", None),
        "llms.txt": ("/llms.txt", None),
        "llms-full.txt": ("/llms-full.txt", None),
        "markdown": ("/", {"Accept": "text/markdown, text/plain;q=0.8"}),
    }
    if asset_key not in asset_map:
        raise ValueError("asset must be one of: robots.txt, sitemap.xml, llms.txt, llms-full.txt, markdown.")

    path, extra_headers = asset_map[asset_key]
    target = base_origin + path
    resp = audit_site.fetch_url(target, host, timeout=t, extra_headers=extra_headers)
    if asset_key == "sitemap.xml" and resp.get("status") != 200:
        alt_target = base_origin + "/sitemap-index.xml"
        alt = audit_site.fetch_url(alt_target, host, timeout=t)
        if alt.get("status") == 200:
            resp = alt
            target = alt_target

    status = resp.get("status")
    headers = resp.get("headers") or {}
    ct = headers.get("content-type", "")
    text = resp.get("text") or ""
    err = resp.get("error")

    lines = [
        f"## SEO/GEO Asset Inspection: `{host}` (`{asset_key}`)",
        "",
        f"- **Fetched URL:** {target}",
        f"- **HTTP Status:** `{status or 'ERR'}` · **TTFB:** `{resp.get('ms', 0)} ms` · **Content-Type:** `{ct or 'n/a'}`",
        f"- **Body Size:** {len(text)} chars",
    ]
    if err:
        lines.append(f"- **Error:** {err}")

    if status == 200 and text:
        if asset_key == "robots.txt":
            policy = audit_site.parse_robots_ai_policy(text)
            blocked = policy.get("blocked_ai_bots", [])
            lines.append(
                f"- **AI Crawler Policy:** explicit AI allows={policy.get('explicit_ai_allow', 0)}, "
                f"blocked AI bots={', '.join(blocked) if blocked else 'none'}, "
                f"declares sitemap={'yes' if policy.get('has_sitemap_directive') else 'no'}"
            )
        elif asset_key == "sitemap.xml":
            cnt, has_hreflang = audit_site.extract_sitemap_count(text)
            locs = SITEMAP_LOC_RE.findall(text)[:10]
            lines.append(f"- **Sitemap Summary:** {cnt} URLs · xhtml:link hreflang={'yes' if has_hreflang else 'no'}")
            if locs:
                lines.append("- **Sample URLs (first 10):** " + ", ".join(f"`{u}`" for u in locs))
        elif asset_key == "markdown":
            is_md = "text/markdown" in ct.lower() or "text/x-markdown" in ct.lower()
            lines.append(f"- **Markdown Negotiation Supported:** {'yes' if is_md else 'no'}")

        snippet = text[:cap]
        truncated_note = f"\n\n*(truncated at {cap} of {len(text)} chars)*" if len(text) > cap else ""
        lines.extend(["", "### Content Preview", "```text", snippet, "```" + truncated_note])
    else:
        lines.extend(["", "*Asset unavailable or returned empty body.*"])

    return "\n".join(lines)


def _read_local_text(file_path: Path) -> str | None:
    if not file_path.is_file():
        return None
    try:
        if file_path.stat().st_size > MAX_LOCAL_FILE_BYTES:
            raw = file_path.read_bytes()[:MAX_LOCAL_FILE_BYTES]
            return raw.decode("utf-8", errors="replace")
        return file_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _locate_local_asset(root: Path, candidates: tuple[str, ...]) -> tuple[Path | None, str | None]:
    search_dirs = [root, root / "public", root / "dist", root / "static", root / "out", root / "website", root / "docs"]
    for d in search_dirs:
        if not d.is_dir():
            continue
        for name in candidates:
            p = d / name
            text = _read_local_text(p)
            if text is not None:
                return p, text
    return None, None


def _local_resp(text: str | None, url: str, content_type: str) -> dict[str, Any]:
    if text is None:
        return {"status": 404, "url": url, "ms": 0, "headers": {}, "text": "", "error": None}
    return {
        "status": 200,
        "url": url,
        "ms": 1,
        "headers": {"content-type": content_type},
        "text": text,
        "error": None,
    }


def t_seo_audit_local_repo(
    path: str,
    domain: str = "example.com",
    region_focus: str = "global",
) -> str:
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path is required and must point to a local directory.")
    root = Path(path.strip()).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Directory does not exist: {root}")

    rf = _validate_region_focus(region_focus)
    clean_domain = (domain or "example.com").strip().lower()
    clean_domain = re.sub(r"^https?://", "", clean_domain).split("/", 1)[0] or "example.com"
    base_url = f"https://{clean_domain}"

    html_path, html_text = _locate_local_asset(root, ("index.html",))
    robots_path, robots_text = _locate_local_asset(root, ("robots.txt",))
    sitemap_path, sitemap_text = _locate_local_asset(root, ("sitemap.xml",))
    sitemap_alt_used = False
    if sitemap_text is None:
        sitemap_path, sitemap_text = _locate_local_asset(root, ("sitemap-index.xml",))
        if sitemap_text is not None:
            sitemap_alt_used = True
    llms_path, llms_text = _locate_local_asset(root, ("llms.txt",))
    llms_full_path, llms_full_text = _locate_local_asset(root, ("llms-full.txt",))

    if html_text is None:
        raise ValueError(
            f"No index.html found under {root} (checked root, public/, dist/, static/, out/, website/, docs/)."
        )

    result = audit_site.score_audit_payload(
        domain=clean_domain,
        url=base_url + "/",
        home=_local_resp(html_text, base_url + "/", "text/html; charset=utf-8"),
        robots=_local_resp(robots_text, base_url + "/robots.txt", "text/plain; charset=utf-8"),
        sitemap=_local_resp(sitemap_text, base_url + "/sitemap.xml", "application/xml; charset=utf-8"),
        sitemap_alt_used=sitemap_alt_used,
        llms=_local_resp(llms_text, base_url + "/llms.txt", "text/markdown; charset=utf-8"),
        llms_full=_local_resp(llms_full_text, base_url + "/llms-full.txt", "text/markdown; charset=utf-8"),
        md=_local_resp(None, base_url + "/", "text/markdown; charset=utf-8"),
        ssl_days=90,
        ssl_issuer="Offline Local Audit (TLS skipped)",
        ssl_error=None,
        region_focus=rf,
    )

    def _rel(p: Path | None) -> str:
        if p is None:
            return "missing"
        try:
            return str(p.relative_to(root)).replace("\\", "/")
        except ValueError:
            return str(p)

    header = [
        f"> **Offline Local Repo Audit:** `{root}` (TLS & live `Accept: text/markdown` checks are simulated/skipped offline)",
        f"> **Files Detected:** `index.html={_rel(html_path)}` · `robots.txt={_rel(robots_path)}` · "
        f"`sitemap={_rel(sitemap_path)}` · `llms.txt={_rel(llms_path)}` · `llms-full.txt={_rel(llms_full_path)}`",
        "",
    ]
    return "\n".join(header) + audit_site.format_markdown_report(result)


def t_seo_bot_log_summary(
    log_path: str,
    top_n: int = 15,
    max_bytes: int = 5 * 1024 * 1024,
) -> str:
    if not isinstance(log_path, str) or not log_path.strip():
        raise ValueError("log_path is required and must point to a readable Nginx access log file.")
    p = Path(log_path.strip()).expanduser().resolve()
    if not p.exists() or not p.is_file():
        raise ValueError(f"Log file does not exist: {p}")

    limit = _clamp_int(top_n, "top_n", 15, 1, 50)
    byte_cap = _clamp_int(max_bytes, "max_bytes", 5 * 1024 * 1024, 65_536, 20 * 1024 * 1024)

    file_size = p.stat().st_size
    truncated = file_size > byte_cap
    with p.open("rb") as fh:
        if truncated:
            fh.seek(file_size - byte_cap)
            raw = fh.read()
            nl = raw.find(b"\n")
            if nl != -1:
                raw = raw[nl + 1:]
        else:
            raw = fh.read()

    text = raw.decode("utf-8", errors="replace")
    total_lines = 0
    bot_hits = 0
    category_counts: Counter[str] = Counter()
    bot_status: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"category": "", "total": 0, "2xx": 0, "3xx": 0, "4xx_5xx": 0}
    )
    domain_counts: Counter[str] = Counter()
    path_counts: Counter[tuple[str, str]] = Counter()
    error_paths: Counter[tuple[str, str, int, str]] = Counter()

    for line in text.splitlines():
        if not line.strip():
            continue
        total_lines += 1
        domain = "default"
        status = 0
        path = "/"
        ua = ""

        if "\t" in line:
            parts = line.split("\t")
            if len(parts) >= 9:
                domain = (parts[1] or "default").strip().lower().split(":", 1)[0]
                try:
                    status = int(parts[3])
                except ValueError:
                    continue
                path = (parts[5] or "/").split("?", 1)[0][:200] or "/"
                ua = parts[8]
            else:
                continue
        else:
            m = COMBINED_LOG_RE.match(line)
            if not m:
                continue
            status = int(m.group("status"))
            path = (m.group("uri") or "/").split("?", 1)[0][:200] or "/"
            ua = m.group("ua")

        classified = _classify_bot(ua)
        if not classified:
            continue
        bot_name, cat = classified
        bot_hits += 1
        category_counts[cat] += 1
        domain_counts[domain] += 1
        path_counts[(domain, path)] += 1

        entry = bot_status[bot_name]
        entry["category"] = cat
        entry["total"] += 1
        if 200 <= status < 300:
            entry["2xx"] += 1
        elif 300 <= status < 400:
            entry["3xx"] += 1
        elif status >= 400:
            entry["4xx_5xx"] += 1
            error_paths[(domain, bot_name, status, path)] += 1

    tail_note = f" (tailed last {byte_cap // 1024} KiB of {file_size // 1024} KiB)" if truncated else ""
    lines = [
        f"## IndexRadar Nginx Crawler Log Summary: `{p.name}`",
        "",
        f"- **Scanned Lines:** {total_lines}{tail_note}",
        f"- **Total Bot Hits:** **{bot_hits}** · AI Bots: **{category_counts['ai']}** · "
        f"Global Search: **{category_counts['search_global']}** · CN Search: **{category_counts['search_cn']}**",
        f"- **Total 4xx/5xx Crawler Errors:** **{sum(error_paths.values())}**",
    ]

    if bot_hits == 0:
        lines.extend(["", "*No known search or AI crawler hits matched in the scanned log window.*"])
        return "\n".join(lines)

    if len(domain_counts) > 1 or "default" not in domain_counts:
        lines.extend(["", "### Hits by Domain"])
        for dom, cnt in domain_counts.most_common(limit):
            lines.append(f"- `{dom}`: {cnt}")

    lines.extend([
        "",
        "### Active Crawlers",
        "| Bot | Category | Total | 2xx | 3xx | 4xx/5xx |",
        "| :--- | :--- | :-: | :-: | :-: | :-: |",
    ])
    for bot_name, info in sorted(bot_status.items(), key=lambda kv: kv[1]["total"], reverse=True)[:limit]:
        lines.append(
            f"| {bot_name} | `{info['category']}` | {info['total']} | "
            f"{info['2xx']} | {info['3xx']} | {info['4xx_5xx']} |"
        )

    lines.extend(["", f"### Top {min(limit, len(path_counts))} Crawled Paths"])
    for (dom, pth), cnt in path_counts.most_common(limit):
        prefix = f"`{dom}` " if dom != "default" else ""
        lines.append(f"- {prefix}`{pth}` — {cnt} hits")

    lines.extend(["", "### Top 4xx / 5xx Crawler Errors"])
    if not error_paths:
        lines.append("- None. All crawler requests returned 2xx/3xx.")
    else:
        for (dom, bot_name, status, pth), cnt in error_paths.most_common(limit):
            prefix = f"`{dom}` " if dom != "default" else ""
            lines.append(f"- **{status}** · {prefix}{bot_name} · `{pth}` ({cnt}x)")

    return "\n".join(lines)


# ---------------- MCP Tool Registry ----------------

_READONLY_NETWORK_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": True,
}

_READONLY_LOCAL_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "seo_geo_audit",
        "description": (
            "Run IndexRadar's read-only 14-point technical SEO & GEO (AI Search readiness) audit "
            "(scored SEO 50 + GEO 50 = 100) on any live http:// or https:// URL. Checks HTTP/TLS, TTFB, "
            "Title/Description, Canonical, H1, Open Graph/Twitter Cards, hreflang, robots.txt AI crawler policy "
            "(OAI-SearchBot, GPTBot, PerplexityBot, ClaudeBot, Claude-SearchBot, Google-Extended), sitemap.xml, "
            "llms.txt, llms-full.txt, JSON-LD, SSR text density, and Accept: text/markdown negotiation. "
            "Returns a Markdown scorecard or structured JSON with P0/P1/P2 fixes. "
            "（对任意公网 URL 执行 14 项 SEO+GEO 100 分实时体检，输出 Markdown 报告或 JSON 及 P0/P1/P2 修复建议。）"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["url"],
            "properties": {
                "url": {
                    "type": "string",
                    "minLength": 8,
                    "description": "Target http:// or https:// URL to audit (e.g. 'https://example.com').",
                },
                "region_focus": {
                    "type": "string",
                    "enum": ["global", "cn"],
                    "default": "global",
                    "description": "Audience focus: 'global' (default) or 'cn' (grants a 4/8 hreflang baseline for China-only sites).",
                },
                "timeout": {
                    "type": "number",
                    "minimum": 2,
                    "maximum": 30,
                    "default": 10,
                    "description": "Per-request HTTP timeout in seconds (clamped to 2..30).",
                },
                "format": {
                    "type": "string",
                    "enum": ["markdown", "json"],
                    "default": "markdown",
                    "description": "Output format: 'markdown' (default human-readable report) or 'json' (full structured payload).",
                },
            },
        },
        "annotations": _READONLY_NETWORK_ANNOTATIONS,
    },
    {
        "name": "seo_geo_compare",
        "description": (
            "Benchmark 2 to 5 websites side-by-side using IndexRadar's 14-point SEO & GEO scoring rubric. "
            "Produces a ranked comparison table (Overall, SEO, GEO, HTTP/TTFB, SSR text chars, Sitemap URLs, "
            "blocked AI bots, llms.txt, llms-full.txt, Markdown negotiation) plus top P0/P1 gaps for each site. "
            "（横向对比 2-5 个自有站或竞品站的 SEO+GEO 得分、TTFB、SSR 文本厚度与 AI 爬虫就绪度。）"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["urls"],
            "properties": {
                "urls": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 5,
                    "items": {"type": "string", "minLength": 8},
                    "description": "List of 2 to 5 distinct http:// or https:// URLs to compare.",
                },
                "region_focus": {
                    "type": "string",
                    "enum": ["global", "cn"],
                    "default": "global",
                    "description": "Audience focus applied to all audited sites ('global' or 'cn').",
                },
                "timeout": {
                    "type": "number",
                    "minimum": 2,
                    "maximum": 30,
                    "default": 10,
                    "description": "Per-request HTTP timeout in seconds (clamped to 2..30).",
                },
            },
        },
        "annotations": _READONLY_NETWORK_ANNOTATIONS,
    },
    {
        "name": "seo_inspect_asset",
        "description": (
            "Fetch and analyze a specific SEO/GEO asset from a live website: 'robots.txt' (with AI crawler allow/block analysis), "
            "'sitemap.xml' (auto-falls back to /sitemap-index.xml, counts URLs and lists samples), 'llms.txt', 'llms-full.txt', "
            "or 'markdown' (probes Accept: text/markdown content negotiation on '/'). "
            "（拉取并解析目标站的 robots.txt、sitemap.xml、llms.txt、llms-full.txt 或 Markdown 内容协商响应。）"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["url", "asset"],
            "properties": {
                "url": {
                    "type": "string",
                    "minLength": 8,
                    "description": "Base http:// or https:// URL of the target website.",
                },
                "asset": {
                    "type": "string",
                    "enum": ["robots.txt", "sitemap.xml", "llms.txt", "llms-full.txt", "markdown"],
                    "description": "Which SEO/GEO asset to fetch and inspect.",
                },
                "timeout": {
                    "type": "number",
                    "minimum": 2,
                    "maximum": 30,
                    "default": 10,
                    "description": "HTTP timeout in seconds (clamped to 2..30).",
                },
                "max_chars": {
                    "type": "integer",
                    "minimum": 500,
                    "maximum": 12000,
                    "default": 4000,
                    "description": "Maximum characters of raw asset content to include in the preview (default: 4000).",
                },
            },
        },
        "annotations": _READONLY_NETWORK_ANNOTATIONS,
    },
    {
        "name": "seo_audit_local_repo",
        "description": (
            "Run an offline, read-only 14-point SEO & GEO audit against a local website repository or build output directory "
            "(automatically searches root, public/, dist/, static/, out/, website/, docs/ for index.html, robots.txt, "
            "sitemap.xml, llms.txt, and llms-full.txt). Ideal for pre-deploy checks without network access. "
            "（离线只读审计本地前端/静态网站目录的 SEO 与 GEO 完整度，无需联网，适合上线前自检。）"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["path"],
            "properties": {
                "path": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Absolute or relative path to the local website repository or static build directory.",
                },
                "domain": {
                    "type": "string",
                    "default": "example.com",
                    "description": "Canonical domain name used in the offline audit report (e.g. 'example.com').",
                },
                "region_focus": {
                    "type": "string",
                    "enum": ["global", "cn"],
                    "default": "global",
                    "description": "Audience focus: 'global' (default) or 'cn'.",
                },
            },
        },
        "annotations": _READONLY_LOCAL_ANNOTATIONS,
    },
    {
        "name": "seo_bot_log_summary",
        "description": (
            "Parse a local Nginx access log file (supports both IndexRadar TSV format and standard Nginx Combined format) "
            "and summarize AI crawler hits (OAI-SearchBot, GPTBot, PerplexityBot, ClaudeBot, DeepSeekBot, etc.) vs. "
            "classic search engine bots (Googlebot, Bingbot, Baiduspider, Bytespider, etc.), including 2xx/3xx/4xx/5xx "
            "health, top crawled paths, and top crawler error URLs. Read-only and tail-bounded for memory safety. "
            "（只读解析本地 Nginx 访问日志，统计 AI 爬虫与搜索引擎抓取分布、状态码健康度及 Top 4xx/5xx 异常路径。）"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["log_path"],
            "properties": {
                "log_path": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Path to a readable local Nginx access log file.",
                },
                "top_n": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 15,
                    "description": "Maximum number of rows to display per summary section (default: 15).",
                },
                "max_bytes": {
                    "type": "integer",
                    "minimum": 65536,
                    "maximum": 20971520,
                    "default": 5242880,
                    "description": "Maximum trailing bytes to read from large log files (default: 5 MiB, max: 20 MiB).",
                },
            },
        },
        "annotations": _READONLY_LOCAL_ANNOTATIONS,
    },
]


def dispatch(name: str, args_dict: dict[str, Any]) -> str:
    if not isinstance(args_dict, dict):
        raise ValueError("Tool arguments must be a JSON object.")
    if name == "seo_geo_audit":
        return t_seo_geo_audit(
            url=args_dict.get("url", ""),
            region_focus=args_dict.get("region_focus", "global"),
            timeout=args_dict.get("timeout", audit_site.DEFAULT_TIMEOUT),
            output_format=args_dict.get("format", "markdown"),
        )
    if name == "seo_geo_compare":
        return t_seo_geo_compare(
            urls=args_dict.get("urls"),
            region_focus=args_dict.get("region_focus", "global"),
            timeout=args_dict.get("timeout", audit_site.DEFAULT_TIMEOUT),
        )
    if name == "seo_inspect_asset":
        return t_seo_inspect_asset(
            url=args_dict.get("url", ""),
            asset=args_dict.get("asset", ""),
            timeout=args_dict.get("timeout", audit_site.DEFAULT_TIMEOUT),
            max_chars=args_dict.get("max_chars", 4000),
        )
    if name == "seo_audit_local_repo":
        return t_seo_audit_local_repo(
            path=args_dict.get("path", ""),
            domain=args_dict.get("domain", "example.com"),
            region_focus=args_dict.get("region_focus", "global"),
        )
    if name == "seo_bot_log_summary":
        return t_seo_bot_log_summary(
            log_path=args_dict.get("log_path", ""),
            top_n=args_dict.get("top_n", 15),
            max_bytes=args_dict.get("max_bytes", 5 * 1024 * 1024),
        )
    raise ValueError(f"Unknown tool: {name}")


# ---------------- JSON-RPC 2.0 / stdio Loop ----------------

def handle(msg: Any) -> dict[str, Any] | None:
    if not isinstance(msg, dict):
        return None
    method = msg.get("method", "")
    mid = msg.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": PROTO,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": SERVER_INSTRUCTIONS,
            },
        }
    if method == "notifications/initialized" or (isinstance(method, str) and method.startswith("notifications/")):
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        if not isinstance(params, dict):
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": "Invalid params object."}], "isError": True},
            }
        try:
            tool_name = str(params.get("name", ""))
            text = dispatch(tool_name, params.get("arguments") or {})
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "content": [{"type": "text", "text": text[:MAX_TOOL_OUTPUT_CHARS]}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "content": [{"type": "text", "text": f"Tool execution error: {exc}"}],
                    "isError": True,
                },
            }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if mid is not None:
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "error": {"code": -32601, "message": f"method not found: {method}"},
        }
    return None


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    parser = argparse.ArgumentParser(
        prog="indexradar-mcp",
        description="IndexRadar MCP Server (stdio JSON-RPC 2.0, zero external dependencies).",
    )
    parser.add_argument("--version", action="version", version=f"{SERVER_NAME} {SERVER_VERSION}")
    parser.parse_args(argv)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        try:
            resp = handle(msg)
        except Exception as exc:
            mid = msg.get("id") if isinstance(msg, dict) else None
            if mid is None:
                print(f"[indexradar-mcp] ignored malformed frame: {exc}", file=sys.stderr)
                continue
            resp = {
                "jsonrpc": "2.0",
                "id": mid,
                "error": {"code": -32603, "message": f"internal error: {exc}"},
            }
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
