#!/usr/bin/env python3
"""IndexRadar MCP Server — 14-point SEO & GEO (AI Search) audit & crawler log analysis over stdio.

Zero third-party dependencies (Python 3.10+ standard library only).
Implements newline-delimited JSON-RPC 2.0 over stdio (MCP protocol 2025-06-18).

Tools (7 read-only tools):
    seo_geo_audit(url, ...)             Run live 14-point SEO (50) + GEO (50) = 100 audit on a URL
    seo_geo_compare(urls, ...)          Benchmark 2-5 websites side-by-side across SEO & GEO metrics
    seo_inspect_asset(url, asset)       Inspect robots.txt, sitemap.xml, llms.txt, llms-full.txt, or markdown negotiation
    seo_crawl_sitemap_sample(url, ...)  Sample and audit inner URLs from /sitemap.xml for 4xx/5xx, duplicate titles, canonical, H1, and thin content
    seo_audit_local_repo(path, ...)     Offline 14-point SEO & GEO audit on a local web repo or build directory
    seo_generate_fix_plan(path, ...)    Detect local framework (Next.js/Astro/Nuxt/Vite/FastAPI/Static) and output tailored P0/P1/P2 SEO/GEO fix snippets
    seo_bot_log_summary(log_path)       Summarize AI & search crawler hits, status codes, and 4xx/5xx errors from Nginx logs

Usage (any MCP client):
    claude mcp add indexradar -s user -- python /path/to/indexradar/mcp_server.py
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parent
SKILL_SCRIPTS_DIR = REPO_ROOT / "skills" / "indexradar-seo-geo-audit" / "scripts"

try:
    from . import audit_site  # installed package mode (uvx / pip)
except ImportError:
    if SKILL_SCRIPTS_DIR.is_dir() and str(SKILL_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SKILL_SCRIPTS_DIR))
    import audit_site  # noqa: E402

SERVER_NAME = "indexradar"
SERVER_VERSION = "1.1.0"
SUPPORTED_PROTOCOLS: tuple[str, ...] = ("2025-06-18", "2025-03-26", "2024-11-05")
PROTO = SUPPORTED_PROTOCOLS[0]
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
    "4. Inner-page sitemap sampling: call `seo_crawl_sitemap_sample` on a live site to concurrently audit 1-20 inner URLs "
    "from `/sitemap.xml` for 4xx/5xx broken pages, duplicate titles/descriptions, missing canonicals, missing H1s, and thin SSR content.\n"
    "5. Pre-deploy / offline audit: call `seo_audit_local_repo` on a local frontend/static project directory "
    "(HTML, Astro, Vite, Next.js, Docs) to audit without network access.\n"
    "6. Framework-aware fix plan: call `seo_generate_fix_plan` on a local web repository to auto-detect its stack "
    "(Next.js App/Pages Router, Astro, Nuxt, Vite/React/Vue, FastAPI, Static HTML/Nginx) and generate ready-to-apply "
    "P0/P1/P2 SEO & GEO config/code snippets without modifying any files.\n"
    "7. Crawler log radar: call `seo_bot_log_summary` on a local Nginx access log (standard Combined or IndexRadar TSV) "
    "to inspect AI bot vs. search bot volume, 2xx/3xx/4xx/5xx health, and top crawler error paths.\n\n"
    "Fallback & troubleshooting guidance:\n"
    "- If a live URL check fails due to a local TUN Fake-IP proxy (`198.18.0.0/15`, e.g., Clash/Mihomo/Surge), "
    "explain the cause to the user and suggest setting `HTTP_PROXY`/`HTTPS_PROXY` or `INDEXRADAR_ALLOW_FAKE_IP=1`.\n"
    "- If live fetching is blocked by a WAF or offline network and the user has local source/build files, "
    "offer `seo_audit_local_repo` as an offline fallback.\n\n"
    "All tools are strictly read-only and never modify files, execute shell commands, or read environment secrets."
)

KEY_AI_BOTS: tuple[str, ...] = (
    "OAI-SearchBot",
    "GPTBot",
    "PerplexityBot",
    "ClaudeBot",
    "Claude-SearchBot",
    "Google-Extended",
)

BOT_PATTERNS: tuple[tuple[str, str, str], ...] = (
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

COMBINED_LOG_RE = re.compile(
    r'^(?P<ip>\S+)\s+\S+\s+\S+\s+\[(?P<time>[^\]]+)\]\s+'
    r'"(?P<method>[A-Z]+)\s+(?P<uri>\S+)(?:\s+[^"]*)?"\s+'
    r'(?P<status>\d{3})\s+(?:\d+|-)\s+"(?P<referer>[^"]*)"\s+"(?P<ua>[^"]*)"'
)

SITEMAP_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_STATUS_3DIGIT_RE = re.compile(r"^\d{3}$")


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


def _compare_error_result(target_url: str, exc: Exception) -> dict[str, Any]:
    parsed = urlparse(target_url)
    host = (parsed.hostname or target_url).lower()
    err_msg = str(exc) or exc.__class__.__name__
    return {
        "url": target_url,
        "domain": host,
        "checked_at": None,
        "region_focus": "global",
        "http_status": None,
        "final_url": target_url,
        "ttfb_ms": None,
        "ssl_days_left": None,
        "ssl_issuer": None,
        "ssl_error": None,
        "overall_score": 0,
        "seo_score": 0,
        "geo_score": 0,
        "text_length": 0,
        "sitemap_urls": 0,
        "hreflang_count": 0,
        "has_robots": False,
        "has_sitemap": False,
        "has_llms": False,
        "has_llms_full": False,
        "supports_markdown": False,
        "checks": {"robots": {"blocked_ai_bots": [], "explicit_ai_allow": 0}},
        "breakdown": [],
        "issues": [
            {
                "priority": "P0",
                "category": "availability",
                "title": f"Audit error: {err_msg[:80]}",
                "detail": err_msg,
            }
        ],
        "error_message": err_msg,
    }


def _compare_sort_key(r: dict[str, Any]) -> tuple[int, int, int, int]:
    return (
        int(r.get("overall_score") or 0),
        int(r.get("geo_score") or 0),
        1 if r.get("http_status") is not None else 0,
        -(int(r.get("ttfb_ms") or 0)),
    )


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
        norm_url = audit_site.normalize_target_url(item.strip())
        if norm_url not in seen:
            seen.add(norm_url)
            cleaned.append(norm_url)
    if len(cleaned) < 2:
        raise ValueError("Provide at least 2 distinct URLs to compare.")

    rf = _validate_region_focus(region_focus)
    t = _clamp_timeout(timeout)

    def _run_one(target: str) -> dict[str, Any]:
        try:
            return audit_site.audit_url(target, timeout=t, region_focus=rf)
        except Exception as exc:
            return _compare_error_result(target, exc)

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(5, len(cleaned))) as pool:
        results = list(pool.map(_run_one, cleaned))

    ranked = sorted(results, key=_compare_sort_key, reverse=True)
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
        ttfb_val = r.get("ttfb_ms")
        ttfb_text = f"{ttfb_val}ms" if ttfb_val is not None else "n/a"
        lines.append(
            f"| `{r['domain']}` | **{r['overall_score']}/100** | {r['seo_score']}/50 | {r['geo_score']}/50 | "
            f"`{r.get('http_status') or 'ERR'}` / {ttfb_text} | {r['text_length']} | {r['sitemap_urls']} | "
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


def _markdown_fence(content: str, min_len: int = 4) -> str:
    max_run = max((len(m.group(0)) for m in re.finditer(r"`+", content)), default=0)
    return "`" * max(min_len, max_run + 1)


def t_seo_crawl_sitemap_sample(
    url: str,
    sample_pages: int = 10,
    timeout: float = audit_site.DEFAULT_TIMEOUT,
    output_format: str = "markdown",
) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("'url' must be a non-empty http:// or https:// URL string.")
    fmt = (output_format or "markdown").strip().lower()
    if fmt not in ("markdown", "json"):
        raise ValueError("'format' must be 'markdown' or 'json'.")
    cap = _clamp_int(sample_pages, "sample_pages", 10, 1, 20)
    clamped_timeout = _clamp_timeout(timeout)
    result = audit_site.crawl_sitemap_sample(url.strip(), sample_size=cap, timeout=clamped_timeout)
    if fmt == "json":
        return json.dumps(result, ensure_ascii=False, indent=2)
    return audit_site.format_sample_markdown(result)


def t_seo_inspect_asset(
    url: str,
    asset: str,
    timeout: float = audit_site.DEFAULT_TIMEOUT,
    max_chars: int = 4000,
) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url is required and must be a non-empty http:// or https:// URL.")
    raw_url = url.strip()
    _, host, base_origin, _ = audit_site.validate_target_url(raw_url)
    page_url = audit_site.normalize_target_url(raw_url)
    t = _clamp_timeout(timeout)
    cap = _clamp_int(max_chars, "max_chars", 4000, 500, 12000)

    asset_key = (asset or "").strip().lower()
    asset_map: dict[str, tuple[str, dict[str, str] | None]] = {
        "robots.txt": (base_origin + "/robots.txt", None),
        "sitemap.xml": (base_origin + "/sitemap.xml", None),
        "llms.txt": (base_origin + "/llms.txt", None),
        "llms-full.txt": (base_origin + "/llms-full.txt", None),
        "markdown": (page_url, {"Accept": "text/markdown, text/plain;q=0.8"}),
    }
    if asset_key not in asset_map:
        raise ValueError("asset must be one of: robots.txt, sitemap.xml, llms.txt, llms-full.txt, markdown.")

    target, extra_headers = asset_map[asset_key]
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
                f"declares sitemap={'yes' if policy.get('has_sitemap_ref') else 'no'}"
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
        fence = _markdown_fence(snippet, min_len=4)
        lines.extend(["", "### Content Preview", f"{fence}text", snippet, fence])
        if len(text) > cap:
            lines.extend(["", f"*(truncated at {cap} of {len(text)} chars)*"])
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


_LOCAL_SEARCH_REL_DIRS: tuple[str, ...] = (
    "",
    "dist",
    "build",
    "out",
    ".output/public",
    "public",
    "static",
    "website",
    "docs",
)


def _locate_in_dirs(dirs: list[Path], candidates: tuple[str, ...]) -> tuple[Path | None, str | None]:
    for d in dirs:
        if not d.is_dir():
            continue
        for name in candidates:
            p = d / name
            text = _read_local_text(p)
            if text is not None:
                return p, text
    return None, None


def _unique_dirs(paths: list[Path]) -> list[Path]:
    result: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp not in seen:
            seen.add(rp)
            result.append(p)
    return result


def _locate_local_repo_assets(root: Path) -> tuple[Path, dict[str, tuple[Path | None, str | None]]]:
    candidate_dirs = [root / rel if rel else root for rel in _LOCAL_SEARCH_REL_DIRS]
    primary_dir: Path | None = None
    html_pair: tuple[Path | None, str | None] = (None, None)
    for d in candidate_dirs:
        if not d.is_dir():
            continue
        text = _read_local_text(d / "index.html")
        if text is not None:
            primary_dir = d
            html_pair = (d / "index.html", text)
            break
    if primary_dir is None or html_pair[1] is None:
        raise ValueError(
            f"No index.html found under {root} "
            "(checked root, dist/, build/, out/, .output/public/, public/, static/, website/, docs/)."
        )

    asset_dirs = _unique_dirs([primary_dir, root / "public", root])
    sitemap_pair = _locate_in_dirs(asset_dirs, ("sitemap.xml",))
    sitemap_alt_used = False
    if sitemap_pair[1] is None:
        alt_pair = _locate_in_dirs(asset_dirs, ("sitemap-index.xml",))
        if alt_pair[1] is not None:
            sitemap_pair = alt_pair
            sitemap_alt_used = True

    return primary_dir, {
        "index.html": html_pair,
        "robots.txt": _locate_in_dirs(asset_dirs, ("robots.txt",)),
        "sitemap": sitemap_pair,
        "sitemap_alt_used": (None, "1" if sitemap_alt_used else None),
        "llms.txt": _locate_in_dirs(asset_dirs, ("llms.txt",)),
        "llms-full.txt": _locate_in_dirs(asset_dirs, ("llms-full.txt",)),
    }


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

    primary_dir, assets = _locate_local_repo_assets(root)
    html_path, html_text = assets["index.html"]
    robots_path, robots_text = assets["robots.txt"]
    sitemap_path, sitemap_text = assets["sitemap"]
    sitemap_alt_used = assets["sitemap_alt_used"][1] is not None
    llms_path, llms_text = assets["llms.txt"]
    llms_full_path, llms_full_text = assets["llms-full.txt"]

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
        ssl_issuer="Offline Local Audit (TLS simulated)",
        ssl_error=None,
        region_focus=rf,
    )

    def _rel(p: Path | None) -> str:
        if p is None:
            return "missing"
        try:
            rel = str(p.relative_to(root)).replace("\\", "/")
            return rel or "."
        except ValueError:
            return str(p)

    header = [
        f"> **Offline Local Repo Audit:** `{root}` (primary dir: `{_rel(primary_dir)}`)",
        "> **Offline Score Caveats:** `HTTPS / SSL Certificate` (3 pts) and `TTFB Latency` (4 pts) are simulated as Pass (N/A offline); "
        "`Accept: text/markdown` (4 pts) is skipped (`0/4`, N/A without an HTTP server). Live production scores may differ.",
        f"> **Files Detected:** `index.html={_rel(html_path)}` · `robots.txt={_rel(robots_path)}` · "
        f"`sitemap={_rel(sitemap_path)}` · `llms.txt={_rel(llms_path)}` · `llms-full.txt={_rel(llms_full_path)}`",
        "",
    ]
    return "\n".join(header) + audit_site.format_markdown_report(result)


def _detect_repo_framework(root: Path, primary_dir: Path | None) -> dict[str, str]:
    """Detect common web frameworks from manifest/config files (read-only)."""
    pkg_text = _read_local_text(root / "package.json")
    deps: dict[str, Any] = {}
    if pkg_text:
        try:
            pkg = json.loads(pkg_text)
            if isinstance(pkg, dict):
                for section in ("dependencies", "devDependencies"):
                    sec = pkg.get(section)
                    if isinstance(sec, dict):
                        deps.update(sec)
        except Exception:
            pass

    if "next" in deps or any((root / n).exists() for n in ("next.config.js", "next.config.mjs", "next.config.ts")):
        has_app = (root / "app").is_dir() or (root / "src" / "app").is_dir()
        app_dir = "src/app" if (root / "src" / "app").is_dir() else "app"
        if has_app:
            return {
                "id": "nextjs-app",
                "label": "Next.js (App Router)",
                "static_dir": "public",
                "head_target": f"{app_dir}/layout.tsx (Next.js Metadata API)",
                "ssr_hint": "Keep core landing copy and semantic HTML in Server Components (avoid wrapping the whole page in `'use client'`).",
            }
        return {
            "id": "nextjs-pages",
            "label": "Next.js (Pages Router)",
            "static_dir": "public",
            "head_target": "pages/index.tsx (`next/head`) & pages/_document.tsx",
            "ssr_hint": "Export `getStaticProps` or `getServerSideProps` so search & AI bots receive rendered HTML.",
        }
    if "astro" in deps or any((root / n).exists() for n in ("astro.config.mjs", "astro.config.ts", "astro.config.js")):
        return {
            "id": "astro",
            "label": "Astro",
            "static_dir": "public",
            "head_target": "src/layouts/Layout.astro (`<head>`)",
            "ssr_hint": "Render primary content in `.astro` components rather than client-only islands (`client:only`).",
        }
    if "nuxt" in deps or any((root / n).exists() for n in ("nuxt.config.ts", "nuxt.config.js")):
        return {
            "id": "nuxt",
            "label": "Nuxt",
            "static_dir": "public",
            "head_target": "nuxt.config.ts (`app.head`) & `useSeoMeta()`",
            "ssr_hint": "Keep `ssr: true` (or `nitro.prerender`) enabled for marketing and docs routes.",
        }
    if "vite" in deps or "react" in deps or "vue" in deps:
        return {
            "id": "vite-spa",
            "label": "Vite / SPA (React/Vue)",
            "static_dir": "public",
            "head_target": "index.html (`<head>`)",
            "ssr_hint": "Pure client-side SPAs often look empty to AI crawlers (<600 chars SSR). Add build-time prerendering (e.g., `vite-ssg` / `vite-plugin-prerender`) or static SEO landing pages.",
        }
    py_text = (_read_local_text(root / "pyproject.toml") or "") + "\n" + (_read_local_text(root / "requirements.txt") or "")
    if "fastapi" in py_text.lower():
        static_rel = "static" if (root / "static").is_dir() else ("public" if (root / "public").is_dir() else ".")
        return {
            "id": "fastapi",
            "label": "FastAPI / Python Web",
            "static_dir": static_rel,
            "head_target": "HTML templates / `index.html`",
            "ssr_hint": "Return server-rendered HTML or static landing pages directly via FastAPI / Nginx.",
        }

    rel_static = "."
    if primary_dir is not None:
        try:
            rel_static = str(primary_dir.relative_to(root)).replace("\\", "/") or "."
        except ValueError:
            rel_static = "."
    elif (root / "public").is_dir():
        rel_static = "public"
    elif (root / "website").is_dir():
        rel_static = "website"
    return {
        "id": "static-nginx",
        "label": "Static HTML / Nginx",
        "static_dir": rel_static,
        "head_target": (f"{rel_static}/index.html" if rel_static != "." else "index.html"),
        "ssr_hint": "Ensure core copy, headings, and FAQ answers are rendered directly in static HTML.",
    }


def _join_rel(base_dir: str, filename: str) -> str:
    return filename if base_dir in ("", ".") else f"{base_dir.rstrip('/')}/{filename}"


def t_seo_generate_fix_plan(
    path: str,
    domain: str = "example.com",
    site_name: str = "",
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

    primary_dir: Path | None = None
    assets: dict[str, tuple[Path | None, str | None]]
    has_html = True
    try:
        primary_dir, assets = _locate_local_repo_assets(root)
    except ValueError:
        has_html = False
        asset_dirs = _unique_dirs([root / "public", root / "static", root / "website", root])
        sitemap_pair = _locate_in_dirs(asset_dirs, ("sitemap.xml", "sitemap-index.xml"))
        assets = {
            "index.html": (None, None),
            "robots.txt": _locate_in_dirs(asset_dirs, ("robots.txt",)),
            "sitemap": sitemap_pair,
            "sitemap_alt_used": (None, "1" if sitemap_pair[0] and sitemap_pair[0].name == "sitemap-index.xml" else None),
            "llms.txt": _locate_in_dirs(asset_dirs, ("llms.txt",)),
            "llms-full.txt": _locate_in_dirs(asset_dirs, ("llms-full.txt",)),
        }

    fw = _detect_repo_framework(root, primary_dir)
    if not has_html and fw["id"] == "static-nginx":
        raise ValueError(
            f"No index.html or recognized web framework manifest found under {root} "
            "(checked package.json, next/astro/nuxt configs, pyproject.toml, and index.html)."
        )

    html_text = assets["index.html"][1]
    robots_text = assets["robots.txt"][1]
    sitemap_text = assets["sitemap"][1]
    llms_text = assets["llms.txt"][1]
    llms_full_text = assets["llms-full.txt"][1]

    brand = (site_name or "").strip()
    if not brand and html_text:
        meta_preview = audit_site.parse_html_metadata(html_text)
        brand = (meta_preview.get("title") or "").split("|")[0].split("—")[0].split("-")[0].strip()
    if not brand:
        brand = clean_domain.split(".")[0].capitalize()

    by_id: dict[int, dict[str, Any]] = {}
    score_line = "Source-only scan (no built `index.html` found — auditing static assets + framework head checklist)"
    if has_html:
        result = audit_site.score_audit_payload(
            domain=clean_domain,
            url=base_url + "/",
            home=_local_resp(html_text, base_url + "/", "text/html; charset=utf-8"),
            robots=_local_resp(robots_text, base_url + "/robots.txt", "text/plain; charset=utf-8"),
            sitemap=_local_resp(sitemap_text, base_url + "/sitemap.xml", "application/xml; charset=utf-8"),
            sitemap_alt_used=assets["sitemap_alt_used"][1] is not None,
            llms=_local_resp(llms_text, base_url + "/llms.txt", "text/markdown; charset=utf-8"),
            llms_full=_local_resp(llms_full_text, base_url + "/llms-full.txt", "text/markdown; charset=utf-8"),
            md=_local_resp(None, base_url + "/", "text/markdown; charset=utf-8"),
            ssl_days=90,
            ssl_issuer="Offline Local Audit",
            ssl_error=None,
            region_focus=rf,
        )
        by_id = {int(c["id"]): c for c in result.get("breakdown") or []}
        score_line = (
            f"Offline Score: **{result['overall_score']}/100** "
            f"(SEO `{result['seo_score']}/50` + GEO `{result['geo_score']}/50`; "
            "`Accept: text/markdown` is 0/4 offline)"
        )

    def _needs(check_id: int, missing_asset: bool = False) -> tuple[bool, int]:
        if not has_html:
            return missing_asset, 0
        item = by_id.get(check_id)
        if not item:
            return False, 0
        gap = int(item.get("max", 0)) - int(item.get("score", 0))
        return gap > 0, gap

    static_dir = fw["static_dir"]
    fixes: list[tuple[int, str]] = []  # (priority_order: 0=P0, 1=P1, 2=P2, markdown_block)

    # 1. robots.txt AI crawler policy (#9)
    robots_bad, robots_gap = _needs(9, missing_asset=not bool((robots_text or "").strip()))
    if robots_bad:
        target = _join_rel(static_dir, "robots.txt")
        pts = f" · +{robots_gap} pts" if robots_gap else ""
        note = " (or export `app/robots.ts` in Next.js App Router)" if fw["id"] == "nextjs-app" else ""
        block = (
            f"### [P0{pts}] Create/Update `{target}`{note}\n"
            f"Explicitly allow major search & AI crawlers and point to `{base_url}/sitemap.xml`:\n"
            "```txt\n"
            "User-agent: *\n"
            "Allow: /\n\n"
            "User-agent: OAI-SearchBot\nAllow: /\n"
            "User-agent: GPTBot\nAllow: /\n"
            "User-agent: PerplexityBot\nAllow: /\n"
            "User-agent: ClaudeBot\nAllow: /\n"
            "User-agent: Claude-SearchBot\nAllow: /\n"
            "User-agent: Google-Extended\nAllow: /\n\n"
            f"Sitemap: {base_url}/sitemap.xml\n"
            "```"
        )
        fixes.append((0, block))

    # 2. /llms.txt (#10) & /llms-full.txt (#11)
    llms_bad, llms_gap = _needs(10, missing_asset=not bool(llms_text and len(llms_text.strip()) >= 80))
    if llms_bad:
        target = _join_rel(static_dir, "llms.txt")
        pts = f" · +{llms_gap} pts" if llms_gap else ""
        block = (
            f"### [P0{pts}] Add `{target}` (AI Search Directory)\n"
            "Give ChatGPT Search, Perplexity, and Claude a clean >=80-char Markdown index:\n"
            "```markdown\n"
            f"# {brand}\n\n"
            f"> Concise 1-2 sentence summary of what {brand} does, who it is for, and its core differentiators.\n\n"
            "## Core Pages\n"
            f"- [Home]({base_url}/): Product overview, features, and quick start.\n"
            f"- [Documentation]({base_url}/docs/): Setup guide, API reference, and FAQ.\n\n"
            "## Full Machine-Readable Knowledge\n"
            f"- [llms-full.txt]({base_url}/llms-full.txt): Extended technical specification and FAQ.\n"
            "```"
        )
        fixes.append((0, block))

    # 3. sitemap.xml (#5)
    sm_bad, sm_gap = _needs(5, missing_asset=not bool(sitemap_text and ("<urlset" in sitemap_text or "<sitemapindex" in sitemap_text)))
    if sm_bad:
        target = _join_rel(static_dir, "sitemap.xml")
        pts = f" · +{sm_gap} pts" if sm_gap else ""
        fw_tip = ""
        if fw["id"] == "nextjs-app":
            fw_tip = " (recommended: generate dynamically with `app/sitemap.ts`)"
        elif fw["id"] == "astro":
            fw_tip = " (recommended: install `@astrojs/sitemap` in `astro.config.*`)"
        block = (
            f"### [P0{pts}] Add/Expand `{target}`{fw_tip}\n"
            "Include all canonical indexable pages (at least 3 URLs for full score):\n"
            "```xml\n"
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"  <url><loc>{base_url}/</loc><priority>1.0</priority></url>\n"
            f"  <url><loc>{base_url}/docs/</loc><priority>0.8</priority></url>\n"
            f"  <url><loc>{base_url}/pricing/</loc><priority>0.7</priority></url>\n"
            "</urlset>\n"
            "```"
        )
        fixes.append((0, block))

    # 4. Head metadata bundle (#1 Title/Desc, #2 Canonical, #4 OG, #6 hreflang, #12 JSON-LD)
    head_gaps: list[str] = []
    head_pts = 0
    head_snippets: list[str] = []

    td_bad, td_gap = _needs(1, missing_asset=not has_html)
    if td_bad:
        head_gaps.append("Title & Meta Description")
        head_pts += td_gap
        head_snippets.append(
            f"<title>{brand} — Clear Value Proposition (15–65 chars)</title>\n"
            f'<meta name="description" content="Concise 80–160 char summary of {brand} targeting primary user search intent." />'
        )
    can_bad, can_gap = _needs(2, missing_asset=not has_html)
    if can_bad:
        head_gaps.append("Canonical")
        head_pts += can_gap
        head_snippets.append(f'<link rel="canonical" href="{base_url}/" />')
    og_bad, og_gap = _needs(4, missing_asset=not has_html)
    if og_bad:
        head_gaps.append("Open Graph & Twitter Card")
        head_pts += og_gap
        head_snippets.append(
            '<meta property="og:type" content="website" />\n'
            f'<meta property="og:title" content="{brand}" />\n'
            f'<meta property="og:description" content="Concise summary for social & AI previews." />\n'
            f'<meta property="og:url" content="{base_url}/" />\n'
            f'<meta property="og:image" content="{base_url}/og-cover.png" />\n'
            '<meta name="twitter:card" content="summary_large_image" />'
        )
    hl_bad, hl_gap = _needs(6, missing_asset=False)
    if hl_bad:
        head_gaps.append("hreflang")
        head_pts += hl_gap
        head_snippets.append(
            f'<link rel="alternate" hreflang="en" href="{base_url}/" />\n'
            f'<link rel="alternate" hreflang="x-default" href="{base_url}/" />'
        )
    jld_bad, jld_gap = _needs(12, missing_asset=not has_html)
    if jld_bad:
        head_gaps.append("JSON-LD @graph")
        head_pts += jld_gap
        jld_obj = {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "Organization", "name": brand, "url": f"{base_url}/"},
                {"@type": "WebSite", "name": brand, "url": f"{base_url}/"},
            ],
        }
        head_snippets.append(
            '<script type="application/ld+json">\n'
            + json.dumps(jld_obj, indent=2, ensure_ascii=False)
            + "\n</script>"
        )

    if head_snippets:
        prio = 0 if (td_bad or jld_bad) else 1
        tag = "P0" if prio == 0 else "P1"
        pts = f" · +{head_pts} pts" if head_pts else ""
        block = (
            f"### [{tag}{pts}] Patch `<head>` in `{fw['head_target']}` ({', '.join(head_gaps)})\n"
            "```html\n"
            + "\n".join(head_snippets)
            + "\n```"
        )
        fixes.append((prio, block))

    # 5. H1 (#3) & SSR visible text density (#13)
    h1_bad, h1_gap = _needs(3, missing_asset=False)
    ssr_bad, ssr_gap = _needs(13, missing_asset=False)
    if h1_bad or ssr_bad:
        prio = 0 if ssr_bad else 1
        tag = "P0" if prio == 0 else "P1"
        pts = f" · +{h1_gap + ssr_gap} pts" if (h1_gap + ssr_gap) else ""
        notes = []
        if h1_bad:
            notes.append("- Ensure exactly **1 primary `<h1>`** headline exists on the landing page.")
        if ssr_bad:
            notes.append(f"- Increase initial SSR visible text to **>= 1,800 chars** (at minimum >= 600 chars). {fw['ssr_hint']}")
        fixes.append((prio, f"### [{tag}{pts}] Fix Heading & SSR Content Density\n" + "\n".join(notes)))

    # 6. /llms-full.txt (#11)
    llms_full_bad, llms_full_gap = _needs(11, missing_asset=not bool(llms_full_text and len(llms_full_text.strip()) >= 120))
    if llms_full_bad:
        target = _join_rel(static_dir, "llms-full.txt")
        pts = f" · +{llms_full_gap} pts" if llms_full_gap else ""
        block = (
            f"### [P2{pts}] Add `{target}` (Deep Reference for LLM Retrieval)\n"
            f"Publish a >=120-char plain-Markdown file covering architecture, pricing/licensing, CLI/API examples, and FAQs for `{brand}`."
        )
        fixes.append((2, block))

    # 7. Accept: text/markdown negotiation (#14)
    md_block = (
        "### [P2 · +4 pts live] Optional: Serve `Accept: text/markdown` Negotiation\n"
        + (
            "In FastAPI, inspect `request.headers.get('accept', '')` and return `Response(llms_text, media_type='text/markdown; charset=utf-8')` when `text/markdown` is requested."
            if fw["id"] == "fastapi"
            else (
                "Add an Nginx `map` + `location = /` rewrite to serve `/llms.txt` when AI clients send `Accept: text/markdown`:\n"
                "```nginx\n"
                'map $http_accept $prefer_markdown { default 0; "~*text/markdown" 1; }\n'
                "location = / {\n"
                "  if ($prefer_markdown) { rewrite ^ /llms.txt last; }\n"
                "  try_files /index.html =404;\n"
                "}\n"
                "```"
            )
        )
    )
    fixes.append((2, md_block))

    fixes.sort(key=lambda item: item[0])
    out = [
        f"# IndexRadar SEO & GEO Fix Plan: `{clean_domain}`",
        "",
        f"- **Repository:** `{root}`",
        f"- **Detected Framework:** `{fw['label']}` (`static_dir={static_dir}`, head: `{fw['head_target']}`)",
        f"- **Baseline:** {score_line}",
        "- **Mode:** Read-only plan (no files modified — review and apply the snippets below).",
        "",
    ]
    if len(fixes) == 1 and fixes[0][0] == 2:
        out.append("> All offline static SEO & GEO checks are already passing! Only live server-side polish remains below.")
        out.append("")
    out.extend(block + "\n" for _, block in fixes)
    return "\n".join(out).strip() + "\n"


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

        tsv_parts = line.split("\t") if "\t" in line else None
        if tsv_parts is not None and len(tsv_parts) >= 9 and _STATUS_3DIGIT_RE.match(tsv_parts[3].strip()):
            domain = (tsv_parts[1] or "default").strip().lower().split(":", 1)[0]
            status = int(tsv_parts[3].strip())
            path = (tsv_parts[5] or "/").split("?", 1)[0][:200] or "/"
            ua = tsv_parts[8]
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
            "llms.txt, llms-full.txt, JSON-LD, SSR text density, and Accept: text/markdown negotiation "
            "(requested at the exact URL path you pass; site-wide assets robots.txt, sitemap.xml, llms.txt, "
            "llms-full.txt are always fetched from the origin root). "
            "Returns a Markdown scorecard or structured JSON with P0/P1/P2 fixes. "
            "（对任意公网 URL 执行 14 项 SEO+GEO 100 分实时体检，子路径保留用于页面与 Markdown 探测，站点级资产始终从根路径拉取。）"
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
            "'sitemap.xml' (auto-falls back to /sitemap-index.xml, counts URLs and lists samples), 'llms.txt', 'llms-full.txt' "
            "(always fetched from the origin root), or 'markdown' (probes Accept: text/markdown content negotiation on the exact "
            "URL path you pass). "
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
        "name": "seo_crawl_sitemap_sample",
        "description": (
            "Fetch a live website's /sitemap.xml (with /sitemap-index.xml fallback) and concurrently audit a sample "
            "of 1 to 20 inner HTML pages for non-200 status codes (4xx/5xx), duplicate <title> or meta descriptions, "
            "missing/off-domain canonical tags, missing <h1> headlines, and thin SSR content (<250 visible chars). "
            "Read-only and SSRF-protected. "
            "（抓取目标站 /sitemap.xml 并并发抽检 1-20 个内页，自动排查 4xx/5xx 死链、重复 Title/Description、缺失 Canonical/H1 与薄内容页。）"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["url"],
            "properties": {
                "url": {
                    "type": "string",
                    "minLength": 8,
                    "description": "Base http:// or https:// URL of the target website (e.g. 'https://example.com').",
                },
                "sample_pages": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "default": 10,
                    "description": "Number of inner sitemap URLs to sample and audit (clamped to 1..20, default: 10).",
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
                    "description": "Output format: 'markdown' (default table & issue summary) or 'json' (structured payload).",
                },
            },
        },
        "annotations": _READONLY_NETWORK_ANNOTATIONS,
    },
    {
        "name": "seo_audit_local_repo",
        "description": (
            "Run an offline, read-only 14-point SEO & GEO audit against a local website repository or build output directory "
            "(prioritizes the first directory with index.html across root, dist/, build/, out/, .output/public/, public/, static/, "
            "website/, docs/, then resolves site assets from the same directory before falling back to public/ and root). "
            "Ideal for pre-deploy checks without network access. "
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
        "name": "seo_generate_fix_plan",
        "description": (
            "Read-only framework-aware SEO & GEO fix plan generator for a local web repository. Detects the stack "
            "(Next.js App/Pages Router, Astro, Nuxt, Vite/React/Vue SPA, FastAPI, or Static HTML/Nginx), audits missing "
            "or low-scoring checks offline, and outputs prioritized (P0/P1/P2), copy-pasteable config & code snippets "
            "(robots.txt, llms.txt, llms-full.txt, sitemap.xml, canonical/OG/hreflang/JSON-LD, SSR guidance, and "
            "Accept: text/markdown negotiation) tailored to the exact target paths of that framework without modifying any files. "
            "（只读识别本地项目框架并按 P0/P1/P2 生成可直接复制落地的 SEO/GEO 修复配置与代码补丁，不自动修改任何文件。）"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["path"],
            "properties": {
                "path": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Absolute or relative path to the local web repository or static build directory.",
                },
                "domain": {
                    "type": "string",
                    "default": "example.com",
                    "description": "Target production domain used inside generated canonical, sitemap, robots.txt, and llms.txt snippets.",
                },
                "site_name": {
                    "type": "string",
                    "default": "",
                    "description": "Optional brand/product name used in generated templates (auto-inferred from <title> or domain if omitted).",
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


_TOOL_MAP: dict[str, dict[str, Any]] = {tool["name"]: tool for tool in TOOLS}


def _truncate_json_output(text: str, max_chars: int) -> str:
    try:
        obj = json.loads(text)
    except (ValueError, TypeError):
        return json.dumps({"_truncated": True, "error": "Output exceeded maximum length."}, ensure_ascii=False)

    if not isinstance(obj, dict):
        return json.dumps({"_truncated": True, "error": "Output exceeded maximum length."}, ensure_ascii=False)

    obj["_truncated"] = True

    def _dump(compact: bool) -> str:
        if compact:
            return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        return json.dumps(obj, ensure_ascii=False, indent=2)

    out = _dump(compact=False)
    if len(out) <= max_chars:
        return out
    out = _dump(compact=True)
    if len(out) <= max_chars:
        return out

    # Step 1: shorten verbose detail/finding/meta strings
    checks = obj.get("checks")
    if isinstance(checks, dict):
        for key in ("description", "title", "canonical", "server_header"):
            val = checks.get(key)
            if isinstance(val, str) and len(val) > 80:
                checks[key] = val[:77] + "..."
        h1_list = checks.get("h1_list")
        if isinstance(h1_list, list):
            checks["h1_list"] = [str(x)[:60] for x in h1_list[:3]]
        hreflangs = checks.get("hreflangs")
        if isinstance(hreflangs, list) and len(hreflangs) > 10:
            checks["hreflangs"] = hreflangs[:10]
        out = _dump(compact=True)
        if len(out) <= max_chars:
            return out

    issues = obj.get("issues")
    if isinstance(issues, list):
        for issue in issues:
            if isinstance(issue, dict) and isinstance(issue.get("detail"), str) and len(issue["detail"]) > 120:
                issue["detail"] = issue["detail"][:117] + "..."
            if isinstance(issue, dict) and isinstance(issue.get("title"), str) and len(issue["title"]) > 80:
                issue["title"] = issue["title"][:77] + "..."
        out = _dump(compact=True)
        if len(out) <= max_chars:
            return out

    breakdown = obj.get("breakdown")
    if isinstance(breakdown, list):
        for item in breakdown:
            if isinstance(item, dict) and isinstance(item.get("finding"), str) and len(item["finding"]) > 80:
                item["finding"] = item["finding"][:77] + "..."
        out = _dump(compact=True)
        if len(out) <= max_chars:
            return out

    # Step 2: drop trailing issues while recording count
    if isinstance(issues, list):
        omitted = 0
        while issues and len(_dump(compact=True)) > max_chars:
            issues.pop()
            omitted += 1
            obj["_truncated_issues_omitted"] = omitted
        out = _dump(compact=True)
        if len(out) <= max_chars:
            return out

    # Step 3: drop optional verbose sections if still over budget
    for drop_key in ("checks", "breakdown", "issues"):
        if drop_key in obj:
            obj.pop(drop_key, None)
            out = _dump(compact=True)
            if len(out) <= max_chars:
                return out

    # Step 4: minimal guaranteed-valid JSON summary
    minimal = {
        "_truncated": True,
        "domain": obj.get("domain"),
        "overall_score": obj.get("overall_score"),
        "seo_score": obj.get("seo_score"),
        "geo_score": obj.get("geo_score"),
        "http_status": obj.get("http_status"),
    }
    return json.dumps(minimal, ensure_ascii=False, separators=(",", ":"))


def _truncate_tool_output(text: str, *, expect_json: bool = False, max_chars: int | None = None) -> str:
    limit = MAX_TOOL_OUTPUT_CHARS if max_chars is None else max_chars
    if len(text) <= limit:
        return text
    if expect_json:
        return _truncate_json_output(text, limit)
    note = f"\n\n*(output truncated at {limit} chars)*"
    budget = max(0, limit - len(note))
    head = text[:budget]
    last_nl = head.rfind("\n")
    if last_nl >= budget // 2:
        head = head[:last_nl]
    return head + note


def _validate_tool_arguments(name: str, args_dict: dict[str, Any]) -> None:
    tool_def = _TOOL_MAP.get(name)
    if tool_def is None:
        raise ValueError(f"Unknown tool: {name}")
    schema = tool_def.get("inputSchema") or {}
    if schema.get("additionalProperties") is False:
        allowed_keys = set((schema.get("properties") or {}).keys())
        unknown = sorted(k for k in args_dict.keys() if k not in allowed_keys)
        if unknown:
            raise ValueError(f"Unknown argument(s) for '{name}': {', '.join(unknown)}")


def dispatch(name: str, args_dict: dict[str, Any]) -> str:
    if not isinstance(args_dict, dict):
        raise ValueError("Tool arguments must be a JSON object.")
    _validate_tool_arguments(name, args_dict)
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
    if name == "seo_crawl_sitemap_sample":
        return t_seo_crawl_sitemap_sample(
            url=args_dict.get("url", ""),
            sample_pages=args_dict.get("sample_pages", 10),
            timeout=args_dict.get("timeout", audit_site.DEFAULT_TIMEOUT),
            output_format=args_dict.get("format", "markdown"),
        )
    if name == "seo_audit_local_repo":
        return t_seo_audit_local_repo(
            path=args_dict.get("path", ""),
            domain=args_dict.get("domain", "example.com"),
            region_focus=args_dict.get("region_focus", "global"),
        )
    if name == "seo_generate_fix_plan":
        return t_seo_generate_fix_plan(
            path=args_dict.get("path", ""),
            domain=args_dict.get("domain", "example.com"),
            site_name=args_dict.get("site_name", ""),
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
        params = msg.get("params")
        req_proto = params.get("protocolVersion") if isinstance(params, dict) else None
        negotiated = req_proto if (isinstance(req_proto, str) and req_proto in SUPPORTED_PROTOCOLS) else PROTO
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": negotiated,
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
        raw_params = msg.get("params")
        params = {} if raw_params is None else raw_params
        if not isinstance(params, dict):
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": "Invalid params object."}], "isError": True},
            }
        try:
            tool_name = str(params.get("name", ""))
            raw_args = params.get("arguments")
            args_obj = {} if raw_args is None else raw_args
            text = dispatch(tool_name, args_obj)
            expect_json = (
                tool_name == "seo_geo_audit"
                and isinstance(args_obj, dict)
                and str(args_obj.get("format", "markdown")).strip().lower() == "json"
            )
            bounded = _truncate_tool_output(text, expect_json=expect_json)
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "content": [{"type": "text", "text": bounded}],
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
            parse_err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
            sys.stdout.write(json.dumps(parse_err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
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
