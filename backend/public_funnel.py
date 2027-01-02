from __future__ import annotations

import asyncio
import datetime
import ipaddress
import logging
import re
import socket
import time
from collections import deque
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from auditor import audit_single_site, build_webhook_payload, evaluate_webhook_response, get_effective_webhook_url
from db import get_seo_conn

logger = logging.getLogger("seo-hub.public")

router = APIRouter(tags=["public-funnel"])

_AUDIT_SEMAPHORE = asyncio.Semaphore(2)
_AUDIT_RATE_WINDOW = 60.0
_AUDIT_RATE_MAX = 4
_LEAD_RATE_WINDOW = 600.0
_LEAD_RATE_MAX = 3
_AUDIT_CACHE_TTL = 300.0
_AUDIT_CACHE_MAX = 64

_audit_hits: dict[str, deque[float]] = {}
_lead_hits: dict[str, deque[float]] = {}
_audit_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}

_RESERVED_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home.arpa")
_VALID_TIERS = {
    "audit": ("Deep Audit & Fix Blueprint ($99 Seed)", "深度体检 + 修复清单 (¥299 种子价)"),
    "remediation": ("Done-For-You Remediation ($399 Seed)", "一站式 SEO+GEO 代改 (¥1,499 种子价)"),
    "full": ("Full Fix + Private Radar ($799 Seed)", "全栈整改 + 私有监控看板 (¥2,999 种子价)"),
    "free_check": ("Free Quick Consultation", "免费基线评估咨询"),
}


class PublicAuditPayload(BaseModel):
    url: str = Field(..., min_length=3, max_length=255)
    region_focus: str = Field("global", pattern="^(global|cn)$")
    lang: str = Field("en", pattern="^(en|zh)$")


class PublicLeadPayload(BaseModel):
    domain: str = Field(..., min_length=3, max_length=255)
    contact: str = Field(..., min_length=3, max_length=120)
    tier: str = Field("remediation", max_length=32)
    lang: str = Field("en", pattern="^(en|zh)$")
    notes: str = Field("", max_length=800)
    audit_score: int | None = Field(None, ge=0, le=100)
    seo_score: int | None = Field(None, ge=0, le=50)
    geo_score: int | None = Field(None, ge=0, le=50)
    hp: str = Field("", max_length=64)  # Honeypot anti-spam field


def _client_ip(request: Request) -> str:
    xff = (request.headers.get("x-forwarded-for") or "").split(",", 1)[0].strip()
    if xff:
        return xff
    xri = (request.headers.get("x-real-ip") or "").strip()
    if xri:
        return xri
    return request.client.host if request.client else "unknown"


def _check_rate_limit(
    bucket: dict[str, deque[float]],
    ip: str,
    window: float,
    limit: int,
    detail: str,
    now: float | None = None,
) -> None:
    ts = time.monotonic() if now is None else now
    if len(bucket) > 2048 and ip not in bucket:
        bucket.clear()
    q = bucket.get(ip)
    if q is None:
        q = deque()
    cutoff = ts - window
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=detail)
    q.append(ts)
    bucket[ip] = q


def normalize_public_domain(raw_url: str, *, resolve_dns: bool = True) -> str:
    raw = (raw_url or "").strip().lower()
    raw = re.sub(r"^https?://", "", raw)
    dom = raw.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].split(":", 1)[0].rstrip(".")
    if not dom or dom == "localhost" or dom.endswith(_RESERVED_SUFFIXES):
        raise HTTPException(status_code=400, detail="Local or reserved hostnames are not allowed.")
    try:
        ipaddress.ip_address(dom)
        raise HTTPException(status_code=400, detail="Please enter a public domain name instead of an IP address.")
    except ValueError:
        pass
    if not re.match(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", dom):
        raise HTTPException(status_code=400, detail="Invalid domain format (e.g. example.com).")
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(dom, 443, type=socket.SOCK_STREAM)
            for info in infos:
                ip_obj = ipaddress.ip_address(info[4][0])
                if (
                    ip_obj.is_private
                    or ip_obj.is_loopback
                    or ip_obj.is_link_local
                    or ip_obj.is_multicast
                    or ip_obj.is_reserved
                    or ip_obj.is_unspecified
                ):
                    raise HTTPException(status_code=400, detail="Domain resolves to a non-public IP address.")
        except HTTPException:
            raise
        except OSError:
            raise HTTPException(status_code=400, detail="Could not resolve domain DNS. Please check the spelling.")
    return dom


def _build_english_issues(raw: dict[str, Any], region_focus: str) -> list[dict[str, str]]:
    """Build crisp English issue cards from structured audit metrics without duplicating scoring logic."""
    if raw.get("http_status") != 200:
        return [{
            "priority": "P0",
            "category": "seo",
            "title": f"Homepage unreachable (HTTP {raw.get('http_status') or 'ERR'})",
            "detail": raw.get("error_message") or "Verify DNS, TLS certificate, and firewall rules.",
        }]

    checks = raw.get("checks") or {}
    robots = checks.get("robots") or {}
    issues: list[dict[str, str]] = []

    if not raw.get("has_llms"):
        issues.append({
            "priority": "P0",
            "category": "geo",
            "title": "Missing /llms.txt AI summary index",
            "detail": "Publish a clean Markdown /llms.txt listing your product facts, docs, and pricing so ChatGPT, Claude, and Perplexity cite you accurately.",
        })
    valid_ld = [t for t in (checks.get("json_ld_types") or []) if t != "InvalidJSON-LD"]
    if not valid_ld:
        issues.append({
            "priority": "P0",
            "category": "geo",
            "title": "Missing Schema.org JSON-LD structured data",
            "detail": "Add Organization, SoftwareApplication/WebSite, and FAQPage JSON-LD for reliable entity extraction.",
        })
    elif len(valid_ld) == 1:
        issues.append({
            "priority": "P2",
            "category": "geo",
            "title": f"Single JSON-LD entity ({valid_ld[0]})",
            "detail": "Combine Organization + SoftwareApplication + FAQPage in a @graph for richer search & AI snippets.",
        })

    text_len = int(raw.get("text_length") or 0)
    if text_len < 600:
        issues.append({
            "priority": "P0",
            "category": "geo",
            "title": f"Thin SSR HTML text ({text_len} chars — likely CSR/SPA shell)",
            "detail": "Most AI crawlers skip heavy client-side JS. Pre-render key value props, comparisons, and FAQs into initial HTML.",
        })
    elif text_len < 1200:
        issues.append({
            "priority": "P1",
            "category": "geo",
            "title": f"Light static HTML content ({text_len} chars)",
            "detail": "Expand server-rendered copy and FAQ answers to >= 1,200 visible chars for stronger AI citations.",
        })

    if not raw.get("has_robots"):
        issues.append({
            "priority": "P0",
            "category": "geo",
            "title": "Missing /robots.txt",
            "detail": "Publish /robots.txt with Sitemap link and explicit Allow rules for search and AI crawlers.",
        })
    elif robots.get("blocked_ai_bots"):
        bots = ", ".join(robots["blocked_ai_bots"][:5])
        issues.append({
            "priority": "P0",
            "category": "geo",
            "title": f"robots.txt blocks AI crawlers ({bots})",
            "detail": "Unblock OAI-SearchBot, PerplexityBot, and Claude-SearchBot if you want AI search visibility.",
        })
    elif int(robots.get("explicit_ai_allow") or 0) < 3:
        issues.append({
            "priority": "P2",
            "category": "geo",
            "title": "robots.txt lacks explicit AI crawler Allow directives",
            "detail": "Explicitly allow OAI-SearchBot, GPTBot, PerplexityBot, ClaudeBot, and Google-Extended.",
        })

    if not raw.get("has_sitemap"):
        issues.append({
            "priority": "P0",
            "category": "seo",
            "title": "Missing /sitemap.xml",
            "detail": "Generate an XML sitemap listing all canonical landing pages and submit it to GSC & Bing.",
        })
    elif int(raw.get("sitemap_urls") or 0) < 10:
        issues.append({
            "priority": "P1",
            "category": "seo",
            "title": f"Thin sitemap coverage ({raw.get('sitemap_urls', 0)} URLs)",
            "detail": "Add high-intent comparison, use-case, and guide landing pages to capture long-tail search traffic.",
        })

    if not checks.get("canonical"):
        issues.append({
            "priority": "P1",
            "category": "seo",
            "title": "Missing rel=canonical tag",
            "detail": "Add a self-referencing canonical URL to avoid duplicate-URL equity dilution.",
        })

    h1s = checks.get("h1_list") or []
    if len(h1s) == 0:
        issues.append({
            "priority": "P1",
            "category": "seo",
            "title": "Missing primary <h1> heading",
            "detail": "Include exactly one descriptive <h1> headline in server-rendered HTML.",
        })
    elif len(h1s) > 1:
        issues.append({
            "priority": "P2",
            "category": "seo",
            "title": f"Multiple <h1> headings ({len(h1s)} found)",
            "detail": "Keep a single primary <h1> and demote secondary headings to <h2>.",
        })

    title = checks.get("title") or ""
    if not title:
        issues.append({"priority": "P0", "category": "seo", "title": "Missing <title> tag", "detail": "Add a clear 30-60 char title with your core positioning."})
    elif not (15 <= len(title) <= 65):
        issues.append({"priority": "P2", "category": "seo", "title": f"Title length suboptimal ({len(title)} chars)", "detail": "Keep <title> between 15 and 65 characters to avoid SERP truncation."})

    if not checks.get("description"):
        issues.append({"priority": "P1", "category": "seo", "title": "Missing meta description", "detail": "Add a 70-160 char meta description to improve search CTR."})

    if int(raw.get("hreflang_count") or 0) < 2 and not checks.get("sitemap_has_hreflang") and region_focus != "cn":
        issues.append({
            "priority": "P1",
            "category": "seo",
            "title": "Missing multilingual hreflang alternates",
            "detail": "Add hreflang + x-default links if targeting international search markets.",
        })

    if not raw.get("has_llms_full"):
        issues.append({
            "priority": "P2",
            "category": "geo",
            "title": "Missing /llms-full.txt deep knowledge pack",
            "detail": "Publish /llms-full.txt with full FAQs, architecture specs, and comparisons for one-shot LLM ingestion.",
        })

    if not raw.get("supports_markdown"):
        issues.append({
            "priority": "P2",
            "category": "geo",
            "title": "No Accept: text/markdown content negotiation",
            "detail": "Optional bonus: serve clean Markdown when AI agents send Accept: text/markdown (only on Vary-safe CDNs).",
        })

    ttfb = int(raw.get("ttfb_ms") or 0)
    if ttfb > 800:
        issues.append({
            "priority": "P1" if ttfb > 1500 else "P2",
            "category": "seo",
            "title": f"Elevated homepage TTFB ({ttfb} ms)",
            "detail": "Target <800 ms TTFB via edge caching, pre-rendering, or faster origin response.",
        })

    order = {"P0": 0, "P1": 1, "P2": 2}
    issues.sort(key=lambda x: order.get(x["priority"], 9))
    return issues


def format_public_audit_response(raw: dict[str, Any], *, lang: str = "en", region_focus: str = "global") -> dict[str, Any]:
    checks = raw.get("checks") or {}
    robots = checks.get("robots") or {}
    issues = raw.get("issues") or []
    if lang == "en":
        issues = _build_english_issues(raw, region_focus)
    score = int(raw.get("overall_score") or 0)
    if score < 85:
        rec_tier = "remediation"
    elif score < 95:
        rec_tier = "audit"
    else:
        rec_tier = "full"

    return {
        "domain": raw.get("domain"),
        "http_status": raw.get("http_status"),
        "final_url": raw.get("final_url"),
        "ttfb_ms": raw.get("ttfb_ms"),
        "ssl_days_left": raw.get("ssl_days_left"),
        "overall_score": score,
        "seo_score": int(raw.get("seo_score") or 0),
        "geo_score": int(raw.get("geo_score") or 0),
        "recommended_tier": rec_tier,
        "signals": {
            "text_length": int(raw.get("text_length") or 0),
            "sitemap_urls": int(raw.get("sitemap_urls") or 0),
            "hreflang_count": int(raw.get("hreflang_count") or 0),
            "has_robots": bool(raw.get("has_robots")),
            "explicit_ai_allow": int(robots.get("explicit_ai_allow") or 0),
            "blocked_ai_bots": list(robots.get("blocked_ai_bots") or []),
            "has_sitemap": bool(raw.get("has_sitemap")),
            "has_llms": bool(raw.get("has_llms")),
            "has_llms_full": bool(raw.get("has_llms_full")),
            "supports_markdown": bool(raw.get("supports_markdown")),
            "json_ld_types": [t for t in (checks.get("json_ld_types") or []) if t != "InvalidJSON-LD"],
            "has_canonical": bool(checks.get("canonical")),
            "h1_count": len(checks.get("h1_list") or []),
            "og_count": int(checks.get("og_count") or 0),
            "title": (checks.get("title") or "")[:90],
        },
        "issues": issues[:8],
        "total_issues": len(issues),
        "p0_count": sum(1 for i in issues if i.get("priority") == "P0"),
        "p1_count": sum(1 for i in issues if i.get("priority") == "P1"),
    }


async def _notify_lead_webhook(lead: dict[str, Any]) -> None:
    webhook_url = get_effective_webhook_url()
    if not webhook_url:
        return
    tier_label = _VALID_TIERS.get(lead["tier"], (lead["tier"], lead["tier"]))[1]
    score_txt = (
        f"{lead['audit_score']}/100 (SEO {lead.get('seo_score')}, GEO {lead.get('geo_score')})"
        if lead.get("audit_score") is not None
        else "未附带基线分"
    )
    body = (
        f"🔥 IndexRadar 新付费线索 (#{lead['id']})\n"
        f"- 站点: {lead['domain']}\n"
        f"- 意向档位: {tier_label}\n"
        f"- 联系方式: {lead['contact']}\n"
        f"- 体检得分: {score_txt}\n"
        f"- 来源语言: {lead['lang']}\n"
        f"- 备注: {lead['notes'] or '(无)'}\n"
        f"- 时间: {datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')} (CST)"
    )
    payload = build_webhook_payload(webhook_url, f"IndexRadar 新线索: {lead['domain']}", body, lead)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            resp = await client.post(webhook_url, json=payload)
            ok, msg = evaluate_webhook_response(resp.status_code, resp.text)
            if not ok:
                logger.warning("Lead webhook delivery warning: %s", msg)
    except Exception as exc:
        logger.warning("Lead webhook delivery failed: %s", exc)


@router.post("/api/public/audit")
async def public_instant_audit(payload: PublicAuditPayload, request: Request):
    ip = _client_ip(request)
    _check_rate_limit(
        _audit_hits,
        ip,
        _AUDIT_RATE_WINDOW,
        _AUDIT_RATE_MAX,
        "Rate limit exceeded: max 4 instant scans per minute. Please retry shortly.",
    )
    domain = await asyncio.to_thread(normalize_public_domain, payload.url, resolve_dns=True)
    cache_key = (domain, payload.region_focus)
    now = time.monotonic()
    cached = _audit_cache.get(cache_key)
    if cached and (now - cached[0]) < _AUDIT_CACHE_TTL:
        out = format_public_audit_response(cached[1], lang=payload.lang, region_focus=payload.region_focus)
        out["cached"] = True
        return out

    async with _AUDIT_SEMAPHORE:
        raw = await audit_single_site(
            {"id": 0, "domain": domain, "site_type": "public", "region_focus": payload.region_focus},
            persist=False,
        )
    if len(_audit_cache) >= _AUDIT_CACHE_MAX:
        oldest_key = min(_audit_cache, key=lambda k: _audit_cache[k][0])
        _audit_cache.pop(oldest_key, None)
    _audit_cache[cache_key] = (time.monotonic(), raw)
    out = format_public_audit_response(raw, lang=payload.lang, region_focus=payload.region_focus)
    out["cached"] = False
    return out


@router.post("/api/public/lead")
async def public_submit_lead(payload: PublicLeadPayload, request: Request):
    # Silent honeypot drop for bots
    if payload.hp.strip():
        return {"ok": True, "lead_id": 0}

    ip = _client_ip(request)
    _check_rate_limit(
        _lead_hits,
        ip,
        _LEAD_RATE_WINDOW,
        _LEAD_RATE_MAX,
        "Too many inquiries submitted. Please email hi@nghqqa.cn directly.",
    )
    domain = normalize_public_domain(payload.domain, resolve_dns=False)
    contact = payload.contact.strip()
    if len(contact) < 3:
        raise HTTPException(status_code=400, detail="Please provide a valid email, WeChat ID, or Telegram handle.")
    tier = payload.tier if payload.tier in _VALID_TIERS else "remediation"
    notes = payload.notes.strip()[:800]

    with get_seo_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO service_leads (domain, contact, tier, lang, notes, audit_score, seo_score, geo_score, client_ip)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, created_at
            """,
            (
                domain,
                contact,
                tier,
                payload.lang,
                notes,
                payload.audit_score,
                payload.seo_score,
                payload.geo_score,
                ip,
            ),
        ).fetchone()

    lead_info = {
        "id": row["id"],
        "domain": domain,
        "contact": contact,
        "tier": tier,
        "lang": payload.lang,
        "notes": notes,
        "audit_score": payload.audit_score,
        "seo_score": payload.seo_score,
        "geo_score": payload.geo_score,
    }
    asyncio.create_task(_notify_lead_webhook(lead_info))
    return {"ok": True, "lead_id": row["id"], "domain": domain, "tier": tier}


def register_admin_lead_routes(app: Any, require_auth_dep: Any) -> None:
    @app.get("/api/leads")
    async def list_service_leads(limit: int = 50, _: None = Depends(require_auth_dep)):
        clamped = max(1, min(200, limit))
        with get_seo_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, domain, contact, tier, lang, notes, audit_score, seo_score, geo_score, status
                FROM service_leads
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (clamped,),
            ).fetchall()
        return {"items": rows, "total": len(rows)}
