from __future__ import annotations

import asyncio
import ctypes
import datetime
import gc
import html
import json
import logging
import re
import socket
import ssl
import time
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from config import (
    ALERT_COOLDOWN_MINUTES,
    ALERT_WEBHOOK_URL,
    AUDIT_TIMEOUT_SECONDS,
    KEY_AI_BOTS,
)
from db import get_seo_conn, to_json

logger = logging.getLogger("seo_hub.auditor")
_last_alert_sent: dict[str, float] = {}


def _trim_memory() -> None:
    """Release BeautifulSoup/lxml parse trees and hint glibc to return free arenas to OS."""
    gc.collect()
    try:
        libc = ctypes.CDLL("libc.so.6")
        if hasattr(libc, "malloc_trim"):
            libc.malloc_trim(0)
    except Exception:
        pass


def _collect_audit_alerts(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract actionable alerts for owned sites: downtime (non-200) or SSL expiring <= 14 days."""
    alerts: list[dict[str, Any]] = []
    for r in results:
        if r.get("site_type", "owned") != "owned":
            continue
        dom = r.get("domain", "unknown")
        if r.get("error"):
            alerts.append({"key": f"{dom}:error", "domain": dom, "reason": f"Audit error: {r['error']}"})
            continue
        status = r.get("http_status")
        if status != 200:
            alerts.append({"key": f"{dom}:http", "domain": dom, "reason": f"HTTP {status or 'UNREACHABLE'}"})
        ssl_days = r.get("ssl_days_left")
        if ssl_days is not None and ssl_days <= 14:
            alerts.append({"key": f"{dom}:ssl", "domain": dom, "reason": f"SSL expires in {ssl_days}d"})
    return alerts


def _truncate_utf8_bytes(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    suffix = "\n... (truncated)"
    budget = max(0, max_bytes - len(suffix.encode("utf-8")))
    cut = encoded[:budget].decode("utf-8", errors="ignore").rstrip()
    return cut + suffix


def build_webhook_payload(
    webhook_url: str,
    title: str,
    summary: str,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Format webhook JSON payload for Feishu/Lark, WeCom, DingTalk, Slack, Discord, and generic endpoints."""
    host = (urlparse(webhook_url).hostname or "").lower()
    if "feishu.cn" in host or "larksuite.com" in host:
        return {"msg_type": "text", "content": {"text": summary}}
    if "qyapi.weixin.qq.com" in host or "work.weixin.qq.com" in host:
        return {"msgtype": "text", "text": {"content": _truncate_utf8_bytes(summary, 2000)}}
    if "dingtalk.com" in host:
        return {"msgtype": "text", "text": {"content": summary}}
    payload: dict[str, Any] = {
        "title": title,
        "text": summary,
        "content": summary,
        "msg_type": "text",
    }
    if extras:
        payload.update(extras)
    return payload


def evaluate_webhook_response(status_code: int, body_text: str) -> tuple[bool, str]:
    """Validate both HTTP status and Feishu/WeCom/DingTalk JSON error codes."""
    if not (200 <= status_code < 300):
        detail = (body_text or "").strip()[:160]
        return False, f"HTTP {status_code}: {detail}" if detail else f"HTTP {status_code}"
    raw = (body_text or "").strip()
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except Exception:
            data = None
        if isinstance(data, dict):
            errcode = data.get("errcode")
            if isinstance(errcode, int) and errcode != 0:
                errmsg = str(data.get("errmsg") or "unknown error")[:120]
                return False, f"HTTP {status_code} errcode={errcode}: {errmsg}"
            code = data.get("code")
            if isinstance(code, int) and code != 0:
                msg = str(data.get("msg") or data.get("message") or "unknown error")[:120]
                return False, f"HTTP {status_code} code={code}: {msg}"
            status_val = data.get("StatusCode")
            if isinstance(status_val, int) and status_val != 0:
                msg = str(data.get("StatusMessage") or "unknown error")[:120]
                return False, f"HTTP {status_code} StatusCode={status_val}: {msg}"
    return True, f"HTTP {status_code}"


def get_effective_webhook_url() -> str:
    try:
        with get_seo_conn() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = 'alert_webhook_url'").fetchone()
        if row and (row["value"] or "").strip():
            return row["value"].strip()
    except Exception:
        pass
    return ALERT_WEBHOOK_URL


async def _notify_audit_alerts(results: list[dict[str, Any]]) -> int:
    webhook_url = get_effective_webhook_url()
    if not webhook_url:
        return 0
    alerts = _collect_audit_alerts(results)
    if not alerts:
        return 0
    now = time.monotonic()
    cooldown = max(1, ALERT_COOLDOWN_MINUTES) * 60
    due = [a for a in alerts if (now - _last_alert_sent.get(a["key"], -1e9)) >= cooldown]
    if not due:
        return 0
    lines = [f"[IndexRadar Alert] {len(due)} issue(s) detected:"]
    lines.extend(f"- {a['domain']}: {a['reason']}" for a in due)
    summary = "\n".join(lines)
    payload = build_webhook_payload(webhook_url, "IndexRadar Alert", summary, {"alerts": due})
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            resp = await client.post(webhook_url, json=payload)
            ok, msg = evaluate_webhook_response(resp.status_code, resp.text)
            if ok:
                for a in due:
                    _last_alert_sent[a["key"]] = now
                logger.info("Sent alert webhook for %d issue(s)", len(due))
                return len(due)
            logger.warning("Alert webhook rejected: %s", msg)
    except Exception as exc:
        logger.warning("Alert webhook failed: %s", exc)
    return 0

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _check_ssl_cert(hostname: str) -> tuple[int | None, str | None]:
    """同步检查目标主机 443 TLS 证书剩余天数与颁发者。"""
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((hostname, 443), timeout=6) as sock:
            with ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                not_after = cert.get("notAfter")
                issuer_parts = cert.get("issuer", ())
                issuer = None
                for part in issuer_parts:
                    for k, v in part:
                        if k in ("organizationName", "commonName"):
                            issuer = v
                            break
                    if issuer:
                        break
                if not_after:
                    expires = datetime.datetime.strptime(
                        not_after, "%b %d %H:%M:%S %Y %Z"
                    ).replace(tzinfo=datetime.timezone.utc)
                    delta = expires - datetime.datetime.now(datetime.timezone.utc)
                    return max(delta.days, -999), issuer
    except Exception:
        pass
    return None, None


def _parse_robots_ai_policy(robots_text: str) -> dict[str, Any]:
    """解析 robots.txt，检测是否有 Sitemap 声明、是否屏蔽主流 AI 爬虫。"""
    if not robots_text:
        return {"present": False, "has_sitemap_ref": False, "blocked_ai_bots": [], "explicit_ai_allow": 0}

    lines = [l.split("#", 1)[0].strip() for l in robots_text.splitlines()]
    has_sitemap = any(l.lower().startswith("sitemap:") for l in lines)

    current_agents: list[str] = []
    rules: dict[str, list[tuple[str, str]]] = {}
    for line in lines:
        if not line or ":" not in line:
            continue
        key, val = [x.strip() for x in line.split(":", 1)]
        kl = key.lower()
        if kl == "user-agent":
            if current_agents and any(a in rules and rules[a] for a in current_agents):
                current_agents = [val.lower()]
            else:
                current_agents.append(val.lower())
            rules.setdefault(val.lower(), [])
        elif kl in ("allow", "disallow") and current_agents:
            for ag in current_agents:
                rules.setdefault(ag, []).append((kl, val))

    blocked: list[str] = []
    explicit_allow = 0
    for bot in KEY_AI_BOTS:
        bl = bot.lower()
        bot_rules = rules.get(bl)
        if bot_rules is not None:
            if any(k == "disallow" and v == "/" for k, v in bot_rules) and not any(
                k == "allow" and v == "/" for k, v in bot_rules
            ):
                blocked.append(bot)
            elif any(k == "allow" and v == "/" for k, v in bot_rules):
                explicit_allow += 1
        else:
            # fallback wildcard
            star_rules = rules.get("*", [])
            if any(k == "disallow" and v == "/" for k, v in star_rules) and not any(
                k == "allow" and v == "/" for k, v in star_rules
            ):
                blocked.append(bot)

    return {
        "present": True,
        "has_sitemap_ref": has_sitemap,
        "blocked_ai_bots": blocked,
        "explicit_ai_allow": explicit_allow,
    }


def _extract_sitemap_count(xml_text: str) -> tuple[int, bool]:
    """统计 sitemap 中的 <loc> 数量，并检查是否包含 xhtml:link hreflang。"""
    if not xml_text:
        return 0, False
    locs = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml_text, re.I)
    has_xhtml = "xhtml:link" in xml_text or "hreflang=" in xml_text
    return len(locs), has_xhtml


async def _fetch(client: httpx.AsyncClient, url: str, extra_headers: dict | None = None):
    headers = {"User-Agent": BROWSER_UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
    if extra_headers:
        headers.update(extra_headers)
    t0 = time.perf_counter()
    try:
        async with client.stream("GET", url, headers=headers, follow_redirects=True) as resp:
            # 收到响应头即记为真实 TTFB，不把整页大体积 Body 下载算作 TTFB
            ttfb_ms = int((time.perf_counter() - t0) * 1000)
            await resp.aread()
        return resp, ttfb_ms, None
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        return None, ms, str(exc)


async def audit_single_site(site: dict[str, Any], *, persist: bool = True) -> dict[str, Any]:
    """对单个站点执行健康 + SEO + GEO 14 项深度体检；persist=False 用于公开只读体检不写库。"""
    domain = site["domain"].strip().lower()
    base_url = f"https://{domain}"
    timeout = httpx.Timeout(AUDIT_TIMEOUT_SECONDS, connect=6.0)

    ssl_days, ssl_issuer = await asyncio.to_thread(_check_ssl_cert, domain)

    async with httpx.AsyncClient(timeout=timeout, verify=False) as client:
        # 并发请求首页、robots.txt、sitemap.xml、llms.txt、llms-full.txt、Markdown 协商
        home_task = _fetch(client, base_url + "/")
        robots_task = _fetch(client, base_url + "/robots.txt")
        sitemap_task = _fetch(client, base_url + "/sitemap.xml")
        llms_task = _fetch(client, base_url + "/llms.txt")
        llms_full_task = _fetch(client, base_url + "/llms-full.txt")
        md_task = _fetch(client, base_url + "/", {"Accept": "text/markdown, text/plain;q=0.8"})

        (
            (home_resp, home_ms, home_err),
            (robots_resp, _, _),
            (sitemap_resp, _, _),
            (llms_resp, _, _),
            (llms_full_resp, _, _),
            (md_resp, _, _),
        ) = await asyncio.gather(
            home_task, robots_task, sitemap_task, llms_task, llms_full_task, md_task
        )

        # 若首屏 TTFB 偏慢（>1200ms），在并发风暴结束后静默复测一次以排除同机并发/网络偶发毛刺
        if home_resp is not None and home_resp.status_code == 200 and home_ms > 1200:
            retry_resp, retry_ms, _ = await _fetch(client, base_url + "/")
            if retry_resp is not None and retry_resp.status_code == 200:
                home_ms = min(home_ms, retry_ms)

        # 若 /sitemap.xml 404，尝试 Astro/WordPress 常见的 /sitemap-index.xml
        sitemap_alt_used = False
        if not sitemap_resp or sitemap_resp.status_code != 200:
            alt_resp, _, _ = await _fetch(client, base_url + "/sitemap-index.xml")
            if alt_resp and alt_resp.status_code == 200:
                sitemap_resp = alt_resp
                sitemap_alt_used = True

        # 若返回的是 <sitemapindex>，最多跟进前 5 个同域子 sitemap 汇总真实 URL 数
        sitemap_child_urls_override = 0
        sitemap_child_hreflang = False
        if sitemap_resp and sitemap_resp.status_code == 200 and "<sitemapindex" in sitemap_resp.text.lower():
            raw_children = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", sitemap_resp.text, re.I)
            child_urls: list[str] = []
            norm_domain = domain[4:] if domain.startswith("www.") else domain
            for raw_c in raw_children:
                cu = html.unescape(raw_c).strip()
                cp = urlparse(cu)
                chost = (cp.hostname or "").lower()
                chost_norm = chost[4:] if chost.startswith("www.") else chost
                if cp.scheme in ("http", "https") and chost_norm == norm_domain and cu not in child_urls:
                    child_urls.append(cu)
                if len(child_urls) >= 5:
                    break
            if child_urls:
                child_results = await asyncio.gather(*[_fetch(client, cu) for cu in child_urls])
                for cresp, _, _ in child_results:
                    if cresp is not None and cresp.status_code == 200 and "<urlset" in cresp.text.lower():
                        c_cnt, c_hl = _extract_sitemap_count(cresp.text)
                        sitemap_child_urls_override += c_cnt
                        sitemap_child_hreflang = sitemap_child_hreflang or c_hl

    http_status = home_resp.status_code if home_resp is not None else None
    final_url = str(home_resp.url) if home_resp is not None else base_url
    html_text = home_resp.text[:350000] if (home_resp is not None and http_status == 200) else ""

    title = ""
    description = ""
    canonical = ""
    html_lang = ""
    hreflangs: list[str] = []
    og_tags: dict[str, str] = {}
    twitter_card = ""
    json_ld_types: list[str] = []
    h1_list: list[str] = []
    visible_text_len = 0
    has_umami_script = False

    if html_text:
        soup = BeautifulSoup(html_text, "lxml")
        html_el = soup.find("html")
        if html_el and html_el.get("lang"):
            html_lang = str(html_el.get("lang")).strip()
        if soup.title and soup.title.string:
            title = re.sub(r"\s+", " ", soup.title.string).strip()

        for meta in soup.find_all("meta"):
            name = (meta.get("name") or "").lower().strip()
            prop = (meta.get("property") or "").lower().strip()
            content = (meta.get("content") or "").strip()
            if name == "description" and content:
                description = content
            elif name == "twitter:card" and content:
                twitter_card = content
            elif prop.startswith("og:") and content:
                og_tags[prop] = content[:180]

        for link in soup.find_all("link"):
            rels = [r.lower() for r in (link.get("rel") or [])]
            if "canonical" in rels and link.get("href"):
                canonical = str(link.get("href")).strip()
            if "alternate" in rels and link.get("hreflang"):
                hreflangs.append(str(link.get("hreflang")).strip())

        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            raw = (script.string or script.get_text() or "").strip()
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
                items = parsed.get("@graph", [parsed]) if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
                for it in items:
                    if isinstance(it, dict) and it.get("@type"):
                        t = it["@type"]
                        if isinstance(t, list):
                            json_ld_types.extend([str(x) for x in t])
                        else:
                            json_ld_types.append(str(t))
            except Exception:
                json_ld_types.append("InvalidJSON-LD")

        h1_list = [re.sub(r"\s+", " ", h.get_text()).strip()[:100] for h in soup.find_all("h1") if h.get_text().strip()]
        has_umami_script = ("data-website-id" in html_text) or ("umami" in html_text.lower() and "<script" in html_text.lower())

        # 提取纯文本字数（衡量 SSR/预渲染内容厚度，识别空壳 SPA）
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        visible_text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
        visible_text_len = len(visible_text)
        soup.decompose()

    # robots.txt 分析
    has_robots = bool(robots_resp is not None and robots_resp.status_code == 200 and len(robots_resp.text.strip()) > 0)
    robots_info = _parse_robots_ai_policy(robots_resp.text if has_robots else "")

    # sitemap.xml 分析
    has_sitemap = bool(
        sitemap_resp is not None
        and sitemap_resp.status_code == 200
        and ("<urlset" in sitemap_resp.text or "<sitemapindex" in sitemap_resp.text)
    )
    sitemap_urls, sitemap_has_hreflang = _extract_sitemap_count(sitemap_resp.text if has_sitemap else "")
    if has_sitemap and sitemap_child_urls_override > 0:
        sitemap_urls = sitemap_child_urls_override
        sitemap_has_hreflang = sitemap_has_hreflang or sitemap_child_hreflang

    # llms.txt & llms-full.txt 分析
    has_llms = bool(
        llms_resp is not None
        and llms_resp.status_code == 200
        and len(llms_resp.text.strip()) >= 80
        and "<html" not in llms_resp.text[:300].lower()
    )
    has_llms_full = bool(
        llms_full_resp is not None
        and llms_full_resp.status_code == 200
        and len(llms_full_resp.text.strip()) >= 120
        and "<html" not in llms_full_resp.text[:300].lower()
    )

    # Accept: text/markdown 协商检查
    md_ct = (md_resp.headers.get("content-type", "") if md_resp is not None else "").lower()
    supports_markdown = bool(md_resp is not None and md_resp.status_code == 200 and "text/markdown" in md_ct)

    # ==========================================================
    # 评分模型：SEO 50 分 + GEO 50 分 = 100 分
    # ==========================================================
    seo_score = 0
    geo_score = 0
    issues: list[dict[str, str]] = []

    if http_status != 200:
        issues.append({
            "priority": "P0",
            "category": "availability",
            "title": f"首页不可达或被拦截（HTTP {http_status or 'ERR'}）",
            "detail": home_err or "请检查 Nginx/上游服务状态或边缘 WAF 限流规则（429/403 会直接阻断所有搜索与 AI 爬虫）。",
        })
    else:
        # --- SEO (50 分) ---
        # 1. Title & Description (10)
        if title and 8 <= len(title) <= 80:
            seo_score += 5
        elif title:
            seo_score += 3
            issues.append({"priority": "P2", "category": "seo", "title": "Title 长度欠佳", "detail": f"当前 {len(title)} 字符，建议控制在 15–65 字符并突出核心关键词。"})
        else:
            issues.append({"priority": "P0", "category": "seo", "title": "缺失 <title> 标签", "detail": "补充包含核心搜索意图词与品牌名的标题。"})

        if description and len(description) >= 35:
            seo_score += 5
        else:
            issues.append({"priority": "P0", "category": "seo", "title": "缺失或过短的 Meta Description", "detail": "补充 80–160 字符的高转化摘要，直接影响搜索结果点击率（CTR）。"})

        # 2. Canonical + H1 语义结构 (8)
        if canonical:
            seo_score += 5
        else:
            issues.append({"priority": "P1", "category": "seo", "title": "缺失 Canonical 规范链接", "detail": "添加 <link rel=\"canonical\" href=\"...\"> 防止权重分散。"})
        if len(h1_list) == 1:
            seo_score += 3
        elif len(h1_list) > 1:
            seo_score += 1
            issues.append({"priority": "P2", "category": "seo", "title": f"页面存在 {len(h1_list)} 个 H1", "detail": "建议每页保留 1 个核心 H1 标题，清晰传达页面主题。"})
        else:
            issues.append({"priority": "P1", "category": "seo", "title": "页面缺失 H1 主标题", "detail": "在首屏补充 1 个包含主关键词的 H1 标题。"})

        # 3. Open Graph & Twitter Card (7)
        if len(og_tags) >= 4 and ("og:image" in og_tags):
            seo_score += 7
        elif len(og_tags) >= 2:
            seo_score += 4
            issues.append({"priority": "P2", "category": "seo", "title": "社交分享元数据不完整", "detail": "补齐 og:title / og:description / og:image / twitter:card，提升社交和 AI 卡片展现。"})
        else:
            issues.append({"priority": "P1", "category": "seo", "title": "缺失 Open Graph 元数据", "detail": "添加完整 OG 与 Twitter Card 标签及 1200×630 封面图。"})

        # 4. Sitemap 覆盖度 (10)
        if has_sitemap and sitemap_urls >= 10:
            seo_score += 10
        elif has_sitemap and sitemap_urls >= 1:
            seo_score += 6
            issues.append({
                "priority": "P1",
                "category": "seo",
                "title": f"Sitemap 页面矩阵单薄（仅 {sitemap_urls} 个 URL）",
                "detail": "参考标杆站构建场景页、功能长尾页或竞品对比页（Programmatic SEO）扩大搜索词覆盖面。",
            })
        else:
            issues.append({
                "priority": "P0",
                "category": "seo",
                "title": "缺失标准 /sitemap.xml",
                "detail": "生成并暴露 /sitemap.xml（包含 lastmod 与全部公开路由），并在 robots.txt 中声明。",
            })
        if sitemap_alt_used:
            issues.append({
                "priority": "P2",
                "category": "seo",
                "title": "Sitemap 仅在 /sitemap-index.xml，/sitemap.xml 为 404",
                "detail": "建议在 Nginx 增加 /sitemap.xml 到 /sitemap-index.xml 的 301 或静态映射，兼容所有爬虫默认路径。",
            })

        # 5. 国际化 hreflang (8)
        if len(hreflangs) >= 2:
            seo_score += 8
        elif site.get("region_focus") == "cn":
            # 纯国内产品不扣满，给基础分 4
            seo_score += 4
        else:
            issues.append({
                "priority": "P1",
                "category": "seo",
                "title": "缺少多语言 hreflang 全球化矩阵",
                "detail": "面向海外引流时，补充至少 en / zh-CN + x-default 独立语言路径与 hreflang 互指。",
            })

        # 6. 性能与 HTTPS 安全 (7)
        if home_ms <= 800:
            seo_score += 4
        elif home_ms <= 1800:
            seo_score += 2
            issues.append({"priority": "P2", "category": "perf", "title": f"首屏 TTFB 偏慢（{home_ms}ms）", "detail": "建议开启静态缓存、Brotli/Gzip 或海外 CDN 边缘缓存，将 TTFB 压至 500ms 以内。"})
        else:
            issues.append({"priority": "P1", "category": "perf", "title": f"首屏 TTFB 过慢（{home_ms}ms）", "detail": "高延迟会直接降低 Googlebot 抓取配额和海外转化率。"})
        if ssl_days is not None and ssl_days > 14:
            seo_score += 3
        elif ssl_days is not None:
            issues.append({"priority": "P0", "category": "security", "title": f"SSL 证书即将过期（剩余 {ssl_days} 天）", "detail": "立即检查 certbot / acme.sh 自动续期任务。"})

        # --- GEO (50 分，面向 AI 搜索与大模型引用优化) ---
        # 1. robots.txt AI 爬虫策略 (12)
        if has_robots and not robots_info["blocked_ai_bots"]:
            if robots_info["explicit_ai_allow"] >= 3:
                geo_score += 12
            else:
                geo_score += 8
                issues.append({
                    "priority": "P2",
                    "category": "geo",
                    "title": "robots.txt 未显式声明 AI 爬虫放行策略",
                    "detail": "建议在 robots.txt 顶部显式声明放行 OAI-SearchBot / GPTBot / PerplexityBot / ClaudeBot 并附 llms.txt 入口。",
                })
        elif has_robots and robots_info["blocked_ai_bots"]:
            geo_score += 2
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": f"robots.txt 屏蔽了 AI 爬虫：{', '.join(robots_info['blocked_ai_bots'])}",
                "detail": "屏蔽会导致 ChatGPT Search / Perplexity / Claude 无法收录和引用站点内容。",
            })
        else:
            issues.append({"priority": "P0", "category": "geo", "title": "缺失 /robots.txt", "detail": "添加标准 robots.txt，声明 Sitemap 并明确放行主流搜索与 AI 爬虫。"})

        # 2. llms.txt & llms-full.txt (14)
        if has_llms:
            geo_score += 10
        else:
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": "缺失 /llms.txt（AI 摘要知识清单）",
                "detail": "补充结构化 /llms.txt，用清晰事实语言介绍产品定位、核心功能、适用场景与核心页面链接。",
            })
        if has_llms_full:
            geo_score += 4
        else:
            issues.append({
                "priority": "P2",
                "category": "geo",
                "title": "可补充 /llms-full.txt 完整事实知识包",
                "detail": "汇总详细 FAQ、参数对比与使用案例，大幅提升大模型直接引用准确率。",
            })

        # 3. 结构化数据 JSON-LD (10)
        valid_ld = [t for t in json_ld_types if t != "InvalidJSON-LD"]
        if len(valid_ld) >= 2:
            geo_score += 10
        elif len(valid_ld) == 1:
            geo_score += 7
            issues.append({
                "priority": "P2",
                "category": "geo",
                "title": f"JSON-LD 较单一（仅 {valid_ld[0]}）",
                "detail": "建议采用 @graph 组合 Organization + SoftwareApplication/WebSite + FAQPage 结构化数据。",
            })
        else:
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": "缺失 JSON-LD 结构化数据",
                "detail": "添加 Schema.org JSON-LD（SoftwareApplication / Organization / FAQPage），帮助搜索引擎与 AI 精准理解实体关系。",
            })

        # 4. 首屏静态可读正文厚度（反空壳 SPA）(10)
        if visible_text_len >= 1200:
            geo_score += 10
        elif visible_text_len >= 600:
            geo_score += 6
            issues.append({
                "priority": "P1",
                "category": "geo",
                "title": f"首屏静态正文偏薄（{visible_text_len} 字符）",
                "detail": "AI 爬虫通常不执行复杂 JS，建议预渲染核心卖点、对比表与 FAQ 到初始 HTML 中（目标 ≥1500 字符）。",
            })
        else:
            geo_score += 2
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": f"首屏静态正文严重不足（仅 {visible_text_len} 字符，疑似纯 CSR/SPA）",
                "detail": "大部分 AI 抓取器与部分国内爬虫无法获取客户端渲染文本，请做 SSG/SSR 预渲染或首屏语义 HTML 注入。",
            })

        # 5. Accept: text/markdown 边缘协商 (4)
        if supports_markdown:
            geo_score += 4
        else:
            issues.append({
                "priority": "P2",
                "category": "geo",
                "title": "尚未支持 Accept: text/markdown 内容协商",
                "detail": "参考标杆站，可在 Nginx / Edge 层为携带 Accept: text/markdown 的 Agent 请求直接返回精简 Markdown。",
            })

    overall_score = min(100, seo_score + geo_score)
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    issues.sort(key=lambda x: priority_order.get(x["priority"], 9))

    checks_payload = {
        "title": title,
        "description": description,
        "canonical": canonical,
        "html_lang": html_lang,
        "h1_list": h1_list[:3],
        "hreflangs": hreflangs,
        "og_count": len(og_tags),
        "og_image": og_tags.get("og:image", ""),
        "twitter_card": twitter_card,
        "json_ld_types": list(dict.fromkeys(json_ld_types)),
        "has_umami": has_umami_script,
        "robots": robots_info,
        "sitemap_alt_used": sitemap_alt_used,
        "sitemap_has_hreflang": sitemap_has_hreflang,
        "server_header": home_resp.headers.get("server", "") if home_resp is not None else "",
    }

    if not persist:
        _trim_memory()
        return {
            "domain": domain,
            "site_type": site.get("site_type", "public"),
            "http_status": http_status,
            "final_url": final_url,
            "ttfb_ms": home_ms,
            "ssl_days_left": ssl_days,
            "ssl_issuer": ssl_issuer,
            "overall_score": overall_score,
            "seo_score": seo_score,
            "geo_score": geo_score,
            "text_length": visible_text_len,
            "sitemap_urls": sitemap_urls,
            "hreflang_count": len(hreflangs),
            "has_robots": has_robots,
            "has_sitemap": has_sitemap,
            "has_llms": has_llms,
            "has_llms_full": has_llms_full,
            "supports_markdown": supports_markdown,
            "checks": checks_payload,
            "issues": issues,
            "error_message": home_err,
        }

    with get_seo_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO site_audits (
                site_id, domain, http_status, final_url, ttfb_ms, ssl_days_left, ssl_issuer,
                overall_score, seo_score, geo_score, text_length, sitemap_urls, hreflang_count,
                has_robots, has_sitemap, has_llms, has_llms_full, supports_markdown,
                checks, issues, error_message
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s::jsonb, %s::jsonb, %s
            )
            RETURNING id, checked_at
            """,
            (
                site["id"], domain, http_status, final_url, home_ms, ssl_days, ssl_issuer,
                overall_score, seo_score, geo_score, visible_text_len, sitemap_urls, len(hreflangs),
                has_robots, has_sitemap, has_llms, has_llms_full, supports_markdown,
                to_json(checks_payload), to_json(issues), home_err,
            ),
        ).fetchone()

    return {
        "audit_id": row["id"],
        "checked_at": row["checked_at"].isoformat(),
        "domain": domain,
        "site_type": site.get("site_type", "owned"),
        "http_status": http_status,
        "ssl_days_left": ssl_days,
        "overall_score": overall_score,
        "seo_score": seo_score,
        "geo_score": geo_score,
        "issues_count": len(issues),
    }


async def audit_all_sites() -> list[dict[str, Any]]:
    with get_seo_conn() as conn:
        sites = conn.execute(
            "SELECT * FROM managed_sites WHERE enabled = TRUE ORDER BY site_type DESC, id ASC"
        ).fetchall()
    if not sites:
        return []
    # 控制并发度为 3，防止 1-2 GB 轻量云瞬时内存尖峰
    sem = asyncio.Semaphore(3)

    async def _run(s):
        async with sem:
            try:
                return await audit_single_site(s)
            except Exception as exc:
                logger.exception("Audit failed for %s: %s", s["domain"], exc)
                return {"domain": s["domain"], "site_type": s.get("site_type", "owned"), "error": str(exc)}

    results = list(await asyncio.gather(*[_run(s) for s in sites]))
    # 清理超过 90 天的历史审计快照，控制数据库体积
    with get_seo_conn() as conn:
        conn.execute("DELETE FROM site_audits WHERE checked_at < NOW() - INTERVAL '90 days'")
    await _notify_audit_alerts(results)
    _trim_memory()
    return results


async def fetch_site_asset(domain: str, asset_type: str) -> dict[str, Any]:
    """实时拉取站点的 robots.txt / sitemap.xml / llms.txt / llms-full.txt 供后台检视。"""
    allowed = {
        "robots": "/robots.txt",
        "sitemap": "/sitemap.xml",
        "llms": "/llms.txt",
        "llms-full": "/llms-full.txt",
    }
    if asset_type not in allowed:
        raise ValueError("Unsupported asset type")
    url = f"https://{domain}{allowed[asset_type]}"
    timeout = httpx.Timeout(AUDIT_TIMEOUT_SECONDS, connect=6.0)
    async with httpx.AsyncClient(timeout=timeout, verify=False) as client:
        resp, ms, err = await _fetch(client, url)
    if resp is None:
        return {"url": url, "status": None, "ms": ms, "error": err, "content": ""}
    return {
        "url": str(resp.url),
        "status": resp.status_code,
        "ms": ms,
        "content_type": resp.headers.get("content-type", ""),
        "content": resp.text[:40000],
    }


_SAMPLE_NON_HTML_RE = re.compile(
    r"\.(xml|png|jpe?g|webp|gif|svg|ico|pdf|zip|gz|tar|txt|json|css|js|mjs|woff2?|ttf|mp4|webm|mp3)(\?.*)?$",
    re.IGNORECASE,
)


async def sample_sitemap_pages(domain: str, limit: int = 10) -> dict[str, Any]:
    """On-demand concurrent sampling of inner pages from /sitemap.xml (max 20 pages, bounded memory)."""
    cap = max(1, min(20, int(limit)))
    base = f"https://{domain}"
    timeout = httpx.Timeout(AUDIT_TIMEOUT_SECONDS, connect=6.0)
    async with httpx.AsyncClient(timeout=timeout, verify=False) as client:
        sm_url = f"{base}/sitemap.xml"
        sm_resp, _, sm_err = await _fetch(client, sm_url)
        if sm_resp is None or sm_resp.status_code != 200:
            alt_url = f"{base}/sitemap-index.xml"
            alt_resp, _, alt_err = await _fetch(client, alt_url)
            if alt_resp is not None and alt_resp.status_code == 200:
                sm_resp, sm_url, sm_err = alt_resp, alt_url, None
            elif sm_err is None:
                sm_err = alt_err

        if sm_resp is None or sm_resp.status_code != 200:
            return {
                "domain": domain,
                "sitemap_url": sm_url,
                "total_sitemap_urls": 0,
                "sampled_count": 0,
                "ok_count": 0,
                "error_count": 0,
                "duplicate_titles": [],
                "missing_canonical_count": 0,
                "missing_h1_count": 0,
                "thin_pages_count": 0,
                "error": sm_err or f"HTTP {sm_resp.status_code if sm_resp else 'ERR'}",
                "pages": [],
            }

        xml_text = sm_resp.text[:500_000]
        if "<sitemapindex" in xml_text.lower():
            for raw_child in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml_text, flags=re.I):
                cu = html.unescape(raw_child).strip()
                if urlparse(cu).hostname and urlparse(cu).hostname.lower().removeprefix("www.") == domain.lower().removeprefix("www."):
                    c_resp, _, _ = await _fetch(client, cu)
                    if c_resp is not None and c_resp.status_code == 200:
                        xml_text = c_resp.text[:500_000]
                        sm_url = cu
                        break

        raw_locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml_text, flags=re.I)
        dom_norm = domain.lower().removeprefix("www.")
        deduped: list[str] = []
        seen: set[str] = set()
        for raw in raw_locs:
            u = html.unescape(raw).strip()
            if not u or u in seen:
                continue
            pu = urlparse(u)
            if pu.scheme not in ("http", "https") or not pu.hostname:
                continue
            if pu.hostname.lower().removeprefix("www.") != dom_norm:
                continue
            if _SAMPLE_NON_HTML_RE.search(pu.path or ""):
                continue
            seen.add(u)
            deduped.append(u)

        if len(deduped) <= cap:
            sample_urls = deduped
        else:
            step = (len(deduped) - 1) / float(cap - 1) if cap > 1 else 1.0
            sample_urls = list(dict.fromkeys(deduped[min(len(deduped) - 1, int(round(i * step)))] for i in range(cap)))

        sem = asyncio.Semaphore(4)

        async def _probe(u: str) -> dict[str, Any]:
            async with sem:
                resp, ms, err = await _fetch(client, u)
                if resp is None or resp.status_code != 200:
                    return {
                        "url": u,
                        "status": resp.status_code if resp is not None else None,
                        "ttfb_ms": ms,
                        "title": "",
                        "canonical_ok": False,
                        "h1_count": 0,
                        "text_length": 0,
                        "error": err or (f"HTTP {resp.status_code}" if resp is not None else "ERR"),
                    }
                soup = BeautifulSoup(resp.text[:250_000], "lxml")
                title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
                canon_tag = soup.find("link", attrs={"rel": lambda v: v and "canonical" in [x.lower() for x in (v if isinstance(v, list) else [v])]})
                canon = (canon_tag.get("href") or "").strip() if canon_tag else ""
                cp = urlparse(canon)
                canon_ok = bool(cp.scheme in ("http", "https") and cp.hostname and cp.hostname.lower().removeprefix("www.") == dom_norm)
                h1_count = len([h for h in soup.find_all("h1") if h.get_text(" ", strip=True)])
                for tag in soup(["script", "style", "noscript", "svg"]):
                    tag.decompose()
                text_len = len(re.sub(r"\s+", " ", soup.get_text(" ", strip=True)))
                soup.decompose()
                return {
                    "url": u,
                    "status": 200,
                    "ttfb_ms": ms,
                    "title": title[:120],
                    "canonical_ok": canon_ok,
                    "h1_count": h1_count,
                    "text_length": text_len,
                    "error": None,
                }

        pages = list(await asyncio.gather(*[_probe(u) for u in sample_urls])) if sample_urls else []

    ok_pages = [p for p in pages if p["status"] == 200]
    title_groups: dict[str, list[str]] = {}
    for p in ok_pages:
        if p["title"]:
            title_groups.setdefault(p["title"].lower(), []).append(p["url"])
    dup_titles = [{"title": k, "count": len(v), "urls": v} for k, v in title_groups.items() if len(v) > 1]
    _trim_memory()
    return {
        "domain": domain,
        "sitemap_url": sm_url,
        "total_sitemap_urls": len(deduped),
        "sampled_count": len(pages),
        "ok_count": len(ok_pages),
        "error_count": len(pages) - len(ok_pages),
        "duplicate_titles": dup_titles,
        "missing_canonical_count": sum(1 for p in ok_pages if not p["canonical_ok"]),
        "missing_h1_count": sum(1 for p in ok_pages if p["h1_count"] == 0),
        "thin_pages_count": sum(1 for p in ok_pages if p["text_length"] < 250),
        "pages": pages,
    }
