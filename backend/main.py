from __future__ import annotations

import asyncio
from collections import deque
import datetime
import hmac
import ipaddress
import logging
import os
import re
import socket
import time
from contextlib import asynccontextmanager
from typing import Any

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field

import public_funnel
from auditor import (
    audit_all_sites,
    audit_single_site,
    build_webhook_payload,
    evaluate_webhook_response,
    fetch_site_asset,
    get_effective_webhook_url,
    sample_sitemap_pages,
)
from config import (
    ADMIN_PASSWORD,
    ALERT_WEBHOOK_URL,
    APP_NAME,
    APP_SUBTITLE,
    AUDIT_INTERVAL_MINUTES,
    INDEXNOW_KEY,
    LOG_SYNC_INTERVAL_SECONDS,
    NODE_LABEL,
    SESSION_MAX_AGE,
    SESSION_SECRET,
    UMAMI_PUBLIC_URL,
)
from db import close_pools, get_seo_conn, init_pools, is_umami_enabled
from growth_service import (
    check_indexnow_key_hosted,
    get_ai_probe_settings,
    get_effective_indexnow_key,
    parse_baidu_quota_remaining,
    push_baidu,
    push_baidu_all_scheduled,
    push_indexnow,
    push_indexnow_all_scheduled,
    run_visibility_probes,
)
from log_parser import sync_nginx_logs
from search_console_service import (
    ensure_ingest_token,
    get_search_console_report,
    ingest_gsc_payload,
    save_sc_settings,
    sync_all_search_consoles,
    sync_bing_all,
    sync_gsc_all,
)
from umami_service import get_umami_overview

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
# Prevent httpx/httpcore INFO logs from recording query-string credentials (e.g. Bing apikey, Baidu token)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("seo_hub.main")

COOKIE_NAME = "seo_hub_session"
serializer = URLSafeTimedSerializer(SESSION_SECRET, salt="seo-hub-auth")
scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")
audit_lock = asyncio.Lock()

LOGIN_RATE_WINDOW_SECONDS = 300
LOGIN_RATE_MAX_FAILURES = 10
_login_failures: dict[str, deque[float]] = {}
_RESERVED_HOST_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home.arpa")


def _client_ip(request: Request) -> str:
    xff = (request.headers.get("x-forwarded-for") or "").split(",", 1)[0].strip()
    if xff:
        return xff
    xri = (request.headers.get("x-real-ip") or "").strip()
    if xri:
        return xri
    return request.client.host if request.client else "unknown"


def _prune_login_failures(ip: str, now: float) -> deque[float]:
    q = _login_failures.get(ip)
    if q is None:
        return deque()
    cutoff = now - LOGIN_RATE_WINDOW_SECONDS
    while q and q[0] < cutoff:
        q.popleft()
    if not q:
        _login_failures.pop(ip, None)
    return q


def _check_login_rate_limit(ip: str, now: float | None = None) -> None:
    ts = time.monotonic() if now is None else now
    q = _prune_login_failures(ip, ts)
    if len(q) >= LOGIN_RATE_MAX_FAILURES:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登录尝试过于频繁，请 5 分钟后再试",
        )


def _record_login_failure(ip: str, now: float | None = None) -> None:
    ts = time.monotonic() if now is None else now
    if len(_login_failures) > 2048 and ip not in _login_failures:
        _login_failures.clear()
    q = _prune_login_failures(ip, ts)
    q.append(ts)
    _login_failures[ip] = q


def _clear_login_failures(ip: str) -> None:
    _login_failures.pop(ip, None)


def _validate_public_domain(raw_domain: str) -> str:
    dom = raw_domain.strip().lower().removeprefix("https://").removeprefix("http://").split("/", 1)[0]
    dom = dom.split(":", 1)[0].rstrip(".")
    if not dom or dom == "localhost" or dom.endswith(_RESERVED_HOST_SUFFIXES):
        raise HTTPException(status_code=400, detail="不允许添加本地或内网保留域名")
    try:
        ipaddress.ip_address(dom)
        raise HTTPException(status_code=400, detail="请填写公网域名而非 IP 地址")
    except ValueError:
        pass
    if not re.match(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", dom):
        raise HTTPException(status_code=400, detail="域名格式不正确")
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
                raise HTTPException(status_code=400, detail="目标域名解析至非公网地址，已拒绝添加")
    except HTTPException:
        raise
    except OSError:
        # Allow adding domains whose DNS is temporarily unreachable from this container
        pass
    return dom


async def _scheduled_log_sync():
    try:
        res = await asyncio.to_thread(sync_nginx_logs)
        if res.get("bot_hits_added", 0) > 0:
            logger.info("Nginx log sync: %s", res)
    except Exception as exc:
        logger.exception("Scheduled log sync error: %s", exc)


async def _scheduled_audit():
    if audit_lock.locked():
        return
    async with audit_lock:
        try:
            res = await audit_all_sites()
            logger.info("Scheduled SEO/GEO audit finished for %d sites", len(res))
        except Exception as exc:
            logger.exception("Scheduled audit error: %s", exc)


async def _scheduled_baidu_push():
    try:
        res = await push_baidu_all_scheduled()
        logger.info("Scheduled daily Baidu cursor push finished: %d sites", len(res))
    except Exception as exc:
        logger.exception("Scheduled Baidu push error: %s", exc)


async def _scheduled_indexnow_push():
    try:
        res = await push_indexnow_all_scheduled()
        logger.info("Scheduled weekly IndexNow refresh finished: %d sites", len(res))
    except Exception as exc:
        logger.exception("Scheduled IndexNow push error: %s", exc)


async def _scheduled_sc_sync():
    try:
        res = await sync_all_search_consoles()
        logger.info("Scheduled GSC/Bing API sync finished: %s", list(res.keys()))
    except Exception as exc:
        logger.exception("Scheduled GSC/Bing sync error: %s", exc)


def _mask_webhook_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if len(raw) <= 32:
        return raw[:14] + "…"
    return f"{raw[:26]}…{raw[-6:]}"


def _validate_webhook_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        return ""
    if not url.startswith(("https://", "http://")):
        raise HTTPException(status_code=400, detail="Webhook URL must start with https:// or http://")
    _validate_public_domain(url)
    return url


def _get_webhook_settings() -> dict[str, Any]:
    with get_seo_conn() as conn:
        rows = conn.execute(
            """
            SELECT key, value FROM app_settings
            WHERE key IN (
                'alert_webhook_url',
                'weekly_digest_enabled',
                'weekly_digest_lang',
                'weekly_digest_last_sent',
                'weekly_digest_last_status'
            )
            """
        ).fetchall()
    m = {r["key"]: (r["value"] or "").strip() for r in rows}
    db_url = m.get("alert_webhook_url", "")
    eff_url = db_url or ALERT_WEBHOOK_URL
    enabled_raw = m.get("weekly_digest_enabled", "")
    enabled = (enabled_raw.lower() == "true") if enabled_raw else bool(eff_url)
    lang = m.get("weekly_digest_lang", "zh").lower()
    if lang not in ("zh", "en"):
        lang = "zh"
    return {
        "configured": bool(eff_url),
        "from_env": bool(not db_url and ALERT_WEBHOOK_URL),
        "webhook_url_masked": _mask_webhook_url(eff_url),
        "weekly_digest_enabled": enabled,
        "weekly_digest_lang": lang,
        "last_sent": m.get("weekly_digest_last_sent", ""),
        "last_status": m.get("weekly_digest_last_status", ""),
    }


def _format_weekly_digest_text(overview: dict[str, Any], lang: str = "zh") -> str:
    k = overview.get("kpis") or {}
    actions = overview.get("weekly_actions") or []
    is_zh = lang != "en"
    if is_zh:
        lines = [
            f"[{APP_NAME}] 每周 SEO & GEO Top 3 优先行动",
            f"站群均分：{k.get('avg_overall_score', 0)}/100（在线 {k.get('owned_online', 0)}/{k.get('owned_total', 0)}）"
            f" · 近7天访客：{k.get('visitors', 0)} UV · 爬虫抓取：{k.get('bot_total_hits', 0)}（AI {k.get('bot_ai_hits', 0)}）",
            "",
        ]
        if not actions:
            lines.append("本周暂无紧急行动项，建议持续观察 Search Console 曝光与爬虫抓取走势。")
        else:
            for idx, a in enumerate(actions, 1):
                lines.append(f"#{idx} [{a.get('priority')}] {a.get('domain')} — {a.get('title_zh') or a.get('title_en')}")
                lines.append(f"   指标：{a.get('metric_zh') or a.get('metric_en')}")
                lines.append(f"   建议：{a.get('detail_zh') or a.get('detail_en')}")
        return "\n".join(lines)

    lines = [
        f"[{APP_NAME}] Weekly SEO & GEO Top 3 Actions",
        f"Fleet Score: {k.get('avg_overall_score', 0)}/100 (Online {k.get('owned_online', 0)}/{k.get('owned_total', 0)})"
        f" · 7d Visitors: {k.get('visitors', 0)} UV · Bot Crawls: {k.get('bot_total_hits', 0)} (AI {k.get('bot_ai_hits', 0)})",
        "",
    ]
    if not actions:
        lines.append("No urgent weekly actions this week. Keep monitoring Search Console impressions and crawler trends.")
    else:
        for idx, a in enumerate(actions, 1):
            lines.append(f"#{idx} [{a.get('priority')}] {a.get('domain')} — {a.get('title_en') or a.get('title_zh')}")
            lines.append(f"   Metric: {a.get('metric_en') or a.get('metric_zh')}")
            lines.append(f"   Action: {a.get('detail_en') or a.get('detail_zh')}")
    return "\n".join(lines)


async def _send_weekly_digest(force: bool = False) -> dict[str, Any]:
    cfg = _get_webhook_settings()
    webhook_url = get_effective_webhook_url()
    if not webhook_url:
        return {"ok": False, "status_code": None, "message": "Webhook URL is not configured", "preview": ""}
    if not force and not cfg["weekly_digest_enabled"]:
        return {"ok": False, "status_code": None, "message": "Weekly digest is disabled", "preview": ""}

    overview = await get_overview(days=7)
    summary = _format_weekly_digest_text(overview, lang=cfg["weekly_digest_lang"])
    payload = build_webhook_payload(
        webhook_url,
        f"{APP_NAME} Weekly Top 3 Actions",
        summary,
        {"weekly_actions": overview.get("weekly_actions") or []},
    )
    ok = False
    status_code: int | None = None
    msg = ""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0)) as client:
            resp = await client.post(webhook_url, json=payload)
            status_code = resp.status_code
            ok, msg = evaluate_webhook_response(resp.status_code, resp.text)
    except Exception as exc:
        msg = str(exc)[:160]

    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with get_seo_conn() as conn:
        for k_name, v_val in (
            ("weekly_digest_last_sent", now_iso),
            ("weekly_digest_last_status", "OK (" + msg + ")" if ok else "ERR (" + msg + ")"),
        ):
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (%s, %s, NOW())
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
                """,
                (k_name, v_val),
            )
    return {"ok": ok, "status_code": status_code, "message": msg, "preview": summary}


async def _scheduled_weekly_digest():
    try:
        res = await _send_weekly_digest(force=False)
        if res.get("ok"):
            logger.info("Scheduled weekly Top 3 digest delivered: %s", res.get("message"))
    except Exception as exc:
        logger.exception("Scheduled weekly digest error: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_pools()
    # 启动后立即异步做一次日志同步；如果尚无审计记录则后台触发首次全站体检
    await _scheduled_log_sync()
    with get_seo_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) AS c FROM site_audits").fetchone()["c"]
    if cnt == 0:
        asyncio.create_task(_scheduled_audit())

    scheduler.add_job(
        _scheduled_log_sync,
        "interval",
        seconds=LOG_SYNC_INTERVAL_SECONDS,
        id="sync_nginx_logs",
        replace_existing=True,
    )
    scheduler.add_job(
        _scheduled_audit,
        "interval",
        minutes=AUDIT_INTERVAL_MINUTES,
        id="audit_all_sites",
        replace_existing=True,
    )
    scheduler.add_job(
        _scheduled_baidu_push,
        CronTrigger(hour=8, minute=30, timezone="Asia/Shanghai"),
        id="daily_baidu_cursor_push",
        replace_existing=True,
    )
    scheduler.add_job(
        _scheduled_indexnow_push,
        CronTrigger(day_of_week="sun", hour=9, minute=0, timezone="Asia/Shanghai"),
        id="weekly_indexnow_push",
        replace_existing=True,
    )
    scheduler.add_job(
        _scheduled_sc_sync,
        CronTrigger(hour=7, minute=30, timezone="Asia/Shanghai"),
        id="daily_search_console_sync",
        replace_existing=True,
    )
    scheduler.add_job(
        _scheduled_weekly_digest,
        CronTrigger(day_of_week="mon", hour=9, minute=0, timezone="Asia/Shanghai"),
        id="weekly_top3_digest",
        replace_existing=True,
    )
    scheduler.start()
    if ADMIN_PASSWORD in ("change-me-now", "indexradar-demo", "admin", "password", "123456"):
        logger.warning("SECURITY WARNING: ADMIN_PASSWORD is using a weak/default value! Update .env immediately.")
    if "default-secret" in SESSION_SECRET or len(SESSION_SECRET) < 16:
        logger.warning("SECURITY WARNING: SESSION_SECRET is using a weak/default value! Set a strong random secret in .env.")
    logger.info("%s started (audit=%dm, log_sync=%ds)", APP_NAME, AUDIT_INTERVAL_MINUTES, LOG_SYNC_INTERVAL_SECONDS)
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)
        close_pools()


app = FastAPI(title=APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None)


# ---------- 鉴权 ----------
def _is_authenticated(request: Request) -> bool:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return False
    try:
        data = serializer.loads(token, max_age=SESSION_MAX_AGE)
        return isinstance(data, dict) and data.get("role") == "admin"
    except (BadSignature, SignatureExpired):
        return False


def require_auth(request: Request):
    if not _is_authenticated(request):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


class LoginPayload(BaseModel):
    password: str = Field(..., min_length=1)


class SiteCreatePayload(BaseModel):
    domain: str = Field(..., min_length=3, max_length=120)
    name: str = Field(..., min_length=1, max_length=80)
    site_type: str = Field(default="owned", pattern="^(owned|benchmark)$")
    region_focus: str = Field(default="global", pattern="^(global|cn|overseas)$")
    umami_domain: str | None = None
    notes: str = ""


class SiteUpdatePayload(BaseModel):
    name: str | None = None
    site_type: str | None = Field(default=None, pattern="^(owned|benchmark)$")
    region_focus: str | None = Field(default=None, pattern="^(global|cn|overseas)$")
    umami_domain: str | None = None
    notes: str | None = None
    enabled: bool | None = None


@app.get("/api/health")
async def health():
    return {"ok": True, "service": APP_NAME, "time": datetime.datetime.now().isoformat()}


app.include_router(public_funnel.router)
public_funnel.register_admin_lead_routes(app, require_auth)


@app.get("/api/auth/status")
async def auth_status(request: Request):
    return {
        "authenticated": _is_authenticated(request),
        "app_name": APP_NAME,
        "app_subtitle": APP_SUBTITLE,
        "node_label": NODE_LABEL,
        "umami_url": UMAMI_PUBLIC_URL,
        "umami_enabled": is_umami_enabled(),
    }


@app.post("/api/auth/login")
async def login(payload: LoginPayload, response: Response, request: Request):
    ip = _client_ip(request)
    _check_login_rate_limit(ip)
    if not hmac.compare_digest(payload.password, ADMIN_PASSWORD):
        _record_login_failure(ip)
        raise HTTPException(status_code=401, detail="密码不正确")
    _clear_login_failures(ip)
    token = serializer.dumps({"role": "admin"})
    is_https = request.headers.get("x-forwarded-proto") == "https" or request.url.scheme == "https"
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=SESSION_MAX_AGE,
        path="/",
    )
    return {"ok": True}


@app.post("/api/auth/logout")
async def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


# ---------- 核心聚合总览 ----------
_SCANNER_ERROR_PATH_RE = re.compile(
    r"(\.php(\b|/|$)|/wp-|/\.env|/\.git|/config\.ya?ml|/cgi-bin|/phpmyadmin|/adminer)",
    re.IGNORECASE,
)


def _build_weekly_top_actions(
    owned_sites: list[dict[str, Any]],
    sc_queries: list[dict[str, Any]],
    sc_snapshots: list[dict[str, Any]],
    bot_error_paths: list[dict[str, Any]],
    unmatched_vis: list[dict[str, Any]],
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Build a deterministic, diverse Weekly Top-N action list across all telemetry signals."""
    candidates: list[dict[str, Any]] = []
    site_by_dom = {s["domain"]: s for s in owned_sites}

    # 1. Audit blockers (downtime / expiring SSL / P0-P1 audit issues)
    for s in owned_sites:
        dom = s["domain"]
        sid = s.get("id")
        http_st = s.get("http_status")
        ssl_days = s.get("ssl_days_left")
        if http_st is not None and http_st != 200:
            candidates.append(
                {
                    "id": f"audit_blocker:{dom}:http",
                    "kind": "audit_blocker",
                    "priority": "P0",
                    "impact_score": 100,
                    "domain": dom,
                    "site_id": sid,
                    "target_tab": "site-drawer",
                    "metric_en": f"HTTP {http_st}",
                    "metric_zh": f"HTTP {http_st}",
                    "title_en": f"Restore homepage availability ({dom})",
                    "title_zh": f"优先恢复首页可访问性（{dom}）",
                    "detail_en": f"Latest check returned HTTP {http_st}. Inspect origin/Nginx health and re-audit immediately.",
                    "detail_zh": f"最近巡检返回 HTTP {http_st}，请立即排查源站与 Nginx 反代状态并复测。",
                }
            )
            continue
        if ssl_days is not None and ssl_days <= 14:
            candidates.append(
                {
                    "id": f"audit_blocker:{dom}:ssl",
                    "kind": "audit_blocker",
                    "priority": "P0",
                    "impact_score": 96,
                    "domain": dom,
                    "site_id": sid,
                    "target_tab": "site-drawer",
                    "metric_en": f"SSL {ssl_days}d left",
                    "metric_zh": f"SSL 剩 {ssl_days} 天",
                    "title_en": f"Renew SSL certificate soon ({dom})",
                    "title_zh": f"尽快续期 SSL 证书（{dom}）",
                    "detail_en": f"Certificate expires in {ssl_days} days. Verify acme.sh / certbot auto-renewal and reload Nginx.",
                    "detail_zh": f"证书仅剩 {ssl_days} 天到期，请检查 acme.sh / certbot 自动续期并重载 Nginx。",
                }
            )
        for iss in s.get("issues") or []:
            prio = iss.get("priority")
            if prio in ("P0", "P1"):
                candidates.append(
                    {
                        "id": f"audit_blocker:{dom}:{iss.get('title', '')[:32]}",
                        "kind": "audit_blocker",
                        "priority": prio,
                        "impact_score": 94 if prio == "P0" else 82,
                        "domain": dom,
                        "site_id": sid,
                        "target_tab": "site-drawer",
                        "metric_en": f"Score {s.get('overall_score', 0)}/100",
                        "metric_zh": f"评分 {s.get('overall_score', 0)}/100",
                        "title_en": iss.get("title") or f"Fix {prio} SEO/GEO blocker",
                        "title_zh": iss.get("title") or f"修复 {prio} 级 SEO/GEO 短板",
                        "detail_en": iss.get("detail") or "Open site diagnostics to resolve this blocker.",
                        "detail_zh": iss.get("detail") or "打开站点诊断工作台按建议修复。",
                    }
                )
                break

    # 2. Search Console quick-win CTR / Page 1-2 queries
    for q in sc_queries:
        imps = int(q.get("impressions") or 0)
        clicks = int(q.get("clicks") or 0)
        ctr = float(q.get("ctr") or 0.0)
        pos = float(q.get("avg_position") or 0.0)
        query_txt = (q.get("query") or "").strip()
        dom = (q.get("domain") or "").strip()
        prov = (q.get("provider") or "gsc").upper()
        if not query_txt or imps < 5:
            continue
        is_primary = imps >= 10 and ((0 < pos <= 20) or ctr < 0.035) and ctr < 0.05
        is_zero_click_win = imps >= 5 and clicks == 0 and (0 < pos <= 20)
        if not (is_primary or is_zero_click_win):
            continue
        impact = 78 + min(14, imps // 10) + (6 if clicks == 0 else 0)
        pos_str = f"#{pos:.1f}" if pos > 0 else "—"
        ctr_pct = f"{ctr * 100:.1f}%"
        candidates.append(
            {
                "id": f"ctr_opportunity:{dom}:{query_txt}",
                "kind": "ctr_opportunity",
                "priority": "P1",
                "impact_score": impact,
                "domain": dom,
                "site_id": (site_by_dom.get(dom) or {}).get("id"),
                "target_tab": "search-console",
                "metric_en": f"{imps} imps · {clicks} clicks · {pos_str}",
                "metric_zh": f"{imps} 曝光 · {clicks} 点击 · 排名 {pos_str}",
                "title_en": f'Capture clicks for "{query_txt}" ({prov})',
                "title_zh": f'优化高曝光词「{query_txt}」点击率（{prov}）',
                "detail_en": f"Already ranking {pos_str} with CTR {ctr_pct}. Sharpen <title>, meta description, H1, and add a targeted FAQ answer.",
                "detail_zh": f"当前平均排名 {pos_str}、点击率 {ctr_pct}，建议针对该词优化 Title、首屏 H1 与 FAQ 问答以承接点击。",
            }
        )

    # 3. Crawled-by-bots yet zero-indexed or crawl-error gap
    snap_by_dom: dict[str, dict[str, Any]] = {}
    for sn in sc_snapshots:
        dom = (sn.get("domain") or "").strip()
        if dom not in site_by_dom:
            continue
        prev = snap_by_dom.get(dom)
        if prev is None or sn.get("provider") == "bing":
            snap_by_dom[dom] = sn

    for dom, sn in snap_by_dom.items():
        s = site_by_dom[dom]
        in_idx = int(sn.get("in_index") or 0)
        crawl_errs = int(sn.get("crawl_errors") or 0)
        bot_hits = int(s.get("bot_hits") or 0)
        sm_urls = int(s.get("sitemap_urls") or 0)
        if sm_urls < 1:
            continue
        if in_idx == 0 and (bot_hits >= 5 or crawl_errs > 0):
            impact = 76 + (5 if crawl_errs > 0 else 0) + min(8, bot_hits // 20)
            err_note_en = f", {crawl_errs} crawl errors" if crawl_errs > 0 else ""
            err_note_zh = f"、{crawl_errs} 个抓取错误" if crawl_errs > 0 else ""
            candidates.append(
                {
                    "id": f"index_gap:{dom}",
                    "kind": "index_gap",
                    "priority": "P1",
                    "impact_score": impact,
                    "domain": dom,
                    "site_id": s.get("id"),
                    "target_tab": "growth",
                    "metric_en": f"0 indexed · {bot_hits} crawls{err_note_en}",
                    "metric_zh": f"收录 0 · 抓取 {bot_hits}{err_note_zh}",
                    "title_en": f"Unblock indexing for {dom}",
                    "title_zh": f"推进 {dom} 破零收录",
                    "detail_en": f"Sitemap exposes {sm_urls} URLs and bots are crawling, yet Bing index is still 0. Trigger IndexNow/Baidu push and add cross-site links.",
                    "detail_zh": f"Sitemap 含 {sm_urls} 个页面且已有爬虫访问，但 Bing 收录仍为 0；建议补充主站内链并触发 IndexNow/百度推送。",
                }
            )

    # 4. Real non-scanner crawler 4xx/5xx error paths (7d)
    for row in bot_error_paths:
        dom = (row.get("domain") or "").strip()
        path = (row.get("path") or "").strip()
        errs = int(row.get("error_hits") or 0)
        if dom not in site_by_dom or errs < 2 or not path:
            continue
        if _SCANNER_ERROR_PATH_RE.search(path):
            continue
        impact = 73 + min(12, errs * 2)
        candidates.append(
            {
                "id": f"bot_error:{dom}:{path}",
                "kind": "bot_error",
                "priority": "P1" if errs >= 4 else "P2",
                "impact_score": impact,
                "domain": dom,
                "site_id": site_by_dom[dom].get("id"),
                "target_tab": "bots",
                "metric_en": f"{errs} bot errors (7d)",
                "metric_zh": f"近 7 天 {errs} 次爬虫异常",
                "title_en": f"Fix crawler errors on {path}",
                "title_zh": f"排查爬虫高频报错路径 {path}",
                "detail_en": f"Search/AI bots hit {errs} errors on {dom}{path} in the last 7 days. Fix the response, add a 301 redirect, or block template noise in robots.txt.",
                "detail_zh": f"近 7 天搜索/AI 爬虫访问 {dom}{path} 触发 {errs} 次 4xx/5xx；建议修复响应、补 301 重定向或在 robots.txt 拦截噪音路径。",
            }
        )

    # 5. Unmatched GEO / AI citation queries
    unmatched_by_dom: dict[str, list[dict[str, Any]]] = {}
    for row in unmatched_vis:
        dom = (row.get("domain") or "").strip()
        if dom in site_by_dom:
            unmatched_by_dom.setdefault(dom, []).append(row)

    for dom, rows in unmatched_by_dom.items():
        sample_q = (rows[0].get("query") or "").strip()
        cnt = len(rows)
        impact = 66 + min(8, cnt * 2)
        candidates.append(
            {
                "id": f"citation_gap:{dom}",
                "kind": "citation_gap",
                "priority": "P2",
                "impact_score": impact,
                "domain": dom,
                "site_id": site_by_dom[dom].get("id"),
                "target_tab": "growth",
                "metric_en": f"{cnt} uncited queries",
                "metric_zh": f"{cnt} 个核心词未被引用",
                "title_en": f"Improve AI citation coverage ({dom})",
                "title_zh": f"补强 {dom} 的 AI 答案引用",
                "detail_en": f'"{sample_q}" is not yet cited by AI/Bing probes. Add clear entity summary, comparison section, and FAQPage JSON-LD.',
                "detail_zh": f"核心词「{sample_q}」尚未在 AI/Bing 探测中被引用，建议补充实体定义、竞品对比块与 FAQPage 结构化数据。",
            }
        )

    candidates.sort(key=lambda x: (-x["impact_score"], 0 if x["priority"] == "P0" else (1 if x["priority"] == "P1" else 2), x["domain"], x["id"]))

    # Diversity selection: Pass 1 prefers distinct action kinds, Pass 2 fills remaining slots
    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_kinds: set[str] = set()
    for c in candidates:
        if len(selected) >= limit:
            break
        if c["kind"] not in seen_kinds:
            selected.append(c)
            seen_ids.add(c["id"])
            seen_kinds.add(c["kind"])

    for c in candidates:
        if len(selected) >= limit:
            break
        if c["id"] not in seen_ids:
            selected.append(c)
            seen_ids.add(c["id"])

    return selected


@app.get("/api/overview", dependencies=[Depends(require_auth)])
async def get_overview(days: int = Query(7, ge=1, le=90)):
    with get_seo_conn() as conn:
        sites = conn.execute(
            """
            SELECT
                s.*,
                a.id AS audit_id,
                a.checked_at,
                a.http_status,
                a.ttfb_ms,
                a.ssl_days_left,
                a.overall_score,
                a.seo_score,
                a.geo_score,
                a.text_length,
                a.sitemap_urls,
                a.hreflang_count,
                a.has_robots,
                a.has_sitemap,
                a.has_llms,
                a.has_llms_full,
                a.supports_markdown,
                a.checks,
                a.issues,
                a.error_message
            FROM managed_sites s
            LEFT JOIN LATERAL (
                SELECT * FROM site_audits
                WHERE site_id = s.id
                ORDER BY checked_at DESC
                LIMIT 1
            ) a ON TRUE
            ORDER BY CASE WHEN s.site_type = 'owned' THEN 0 ELSE 1 END, s.id ASC
            """
        ).fetchall()

        # 近 days 天爬虫总量（按分类）
        bot_summary = conn.execute(
            """
            SELECT
                bot_category,
                COALESCE(SUM(total_hits), 0)::int AS hits,
                COALESCE(SUM(status_4xx + status_5xx), 0)::int AS error_hits
            FROM bot_hourly_stats
            WHERE hour_bucket >= NOW() - (%s || ' days')::interval
            GROUP BY bot_category
            """,
            (days,),
        ).fetchall()

        # 按天/小时的爬虫趋势（合并供总览双曲线展示）
        unit = "hour" if days <= 2 else "day"
        bot_trend = conn.execute(
            f"""
            SELECT
                date_trunc('{unit}', hour_bucket AT TIME ZONE 'Asia/Shanghai') AS bucket,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'ai'), 0)::int AS ai_hits,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category IN ('search_global', 'search_cn')), 0)::int AS search_hits
            FROM bot_hourly_stats
            WHERE hour_bucket >= NOW() - (%s || ' days')::interval
            GROUP BY 1
            ORDER BY 1 ASC
            """,
            (days,),
        ).fetchall()

        # 按站点统计近 days 天爬虫抓取数
        bot_by_domain = conn.execute(
            """
            SELECT
                domain,
                COALESCE(SUM(total_hits), 0)::int AS total_bots,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'ai'), 0)::int AS ai_bots,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'search_global'), 0)::int AS global_search_bots,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'search_cn'), 0)::int AS cn_search_bots
            FROM bot_hourly_stats
            WHERE hour_bucket >= NOW() - (%s || ' days')::interval
            GROUP BY domain
            """,
            (days,),
        ).fetchall()

        sc_queries_for_actions = conn.execute(
            """
            SELECT provider, domain, query, clicks, impressions, ctr, avg_position
            FROM sc_query_stats
            WHERE impressions >= 5
            ORDER BY impressions DESC
            LIMIT 40
            """
        ).fetchall()

        sc_snapshots_for_actions = conn.execute(
            """
            SELECT provider, domain, in_index, crawled_pages, crawl_errors
            FROM sc_index_snapshots
            """
        ).fetchall()

        bot_error_paths_7d = conn.execute(
            """
            SELECT domain, path, COALESCE(SUM(error_hits), 0)::int AS error_hits
            FROM bot_top_paths
            WHERE day_bucket >= CURRENT_DATE - INTERVAL '7 days' AND error_hits > 0
            GROUP BY domain, path
            ORDER BY error_hits DESC
            LIMIT 30
            """
        ).fetchall()

        unmatched_vis_rows = conn.execute(
            """
            SELECT q.domain, q.query, q.intent_type, c.engine
            FROM visibility_queries q
            JOIN managed_sites s ON s.domain = q.domain AND s.site_type = 'owned' AND s.enabled = TRUE
            JOIN LATERAL (
                SELECT engine, matched FROM visibility_checks
                WHERE query_id = q.id
                ORDER BY checked_at DESC
                LIMIT 1
            ) c ON TRUE
            WHERE q.enabled = TRUE AND c.matched = FALSE
            ORDER BY CASE WHEN q.intent_type = 'brand' THEN 0 ELSE 1 END, q.id ASC
            LIMIT 30
            """
        ).fetchall()

    umami_data = await asyncio.to_thread(get_umami_overview, days, "all")
    umami_map = {row["domain"]: row for row in umami_data["by_site"]}
    bot_dom_map = {row["domain"]: row for row in bot_by_domain}

    owned_sites = [s for s in sites if s["site_type"] == "owned" and s["enabled"]]
    online_count = sum(1 for s in owned_sites if s["http_status"] == 200)
    audited_owned = [s for s in owned_sites if s["overall_score"] is not None]
    avg_overall = round(sum(s["overall_score"] for s in audited_owned) / len(audited_owned), 1) if audited_owned else 0
    avg_seo = round(sum(s["seo_score"] for s in audited_owned) / len(audited_owned), 1) if audited_owned else 0
    avg_geo = round(sum(s["geo_score"] for s in audited_owned) / len(audited_owned), 1) if audited_owned else 0

    bot_cat_map = {r["bot_category"]: r for r in bot_summary}
    total_ai_bots = bot_cat_map.get("ai", {}).get("hits", 0)
    total_global_bots = bot_cat_map.get("search_global", {}).get("hits", 0)
    total_cn_bots = bot_cat_map.get("search_cn", {}).get("hits", 0)
    total_bot_errors = sum(r["error_hits"] for r in bot_summary)

    # 合并每个站点的 Umami + Bot 指标
    enriched_sites = []
    all_p0_issues = []
    for s in sites:
        item = dict(s)
        u = umami_map.get(s["umami_domain"] or s["domain"], {})
        b = bot_dom_map.get(s["domain"], {})
        item["pageviews"] = u.get("pageviews", 0)
        item["visitors"] = u.get("visitors", 0)
        item["overseas_visitors"] = u.get("overseas_visitors", 0)
        item["cn_visitors"] = u.get("cn_visitors", 0)
        item["bot_hits"] = b.get("total_bots", 0)
        item["ai_bot_hits"] = b.get("ai_bots", 0)
        if item.get("checked_at"):
            item["checked_at"] = item["checked_at"].isoformat()
        if item.get("created_at"):
            item["created_at"] = item["created_at"].isoformat()
        if item.get("updated_at"):
            item["updated_at"] = item["updated_at"].isoformat()
        enriched_sites.append(item)

        if s["site_type"] == "owned" and s["issues"]:
            for iss in s["issues"]:
                if iss.get("priority") in ("P0", "P1"):
                    all_p0_issues.append({"domain": s["domain"], "site_name": s["name"], **iss})

    all_p0_issues.sort(key=lambda x: (0 if x["priority"] == "P0" else 1, x["domain"]))
    enriched_owned = [s for s in enriched_sites if s["site_type"] == "owned" and s["enabled"]]
    weekly_actions = _build_weekly_top_actions(
        owned_sites=enriched_owned,
        sc_queries=sc_queries_for_actions,
        sc_snapshots=sc_snapshots_for_actions,
        bot_error_paths=bot_error_paths_7d,
        unmatched_vis=unmatched_vis_rows,
        limit=3,
    )

    return {
        "days": days,
        "kpis": {
            "owned_total": len(owned_sites),
            "owned_online": online_count,
            "avg_overall_score": avg_overall,
            "avg_seo_score": avg_seo,
            "avg_geo_score": avg_geo,
            "pageviews": umami_data["summary"]["pageviews"],
            "visitors": umami_data["summary"]["visitors"],
            "overseas_ratio": umami_data["summary"]["overseas_ratio"],
            "ai_referrals": umami_data["summary"]["ai_referrals"],
            "search_referrals": umami_data["summary"]["search_referrals"],
            "bot_total_hits": total_ai_bots + total_global_bots + total_cn_bots,
            "bot_ai_hits": total_ai_bots,
            "bot_global_search_hits": total_global_bots,
            "bot_cn_search_hits": total_cn_bots,
            "bot_error_hits": total_bot_errors,
        },
        "sites": enriched_sites,
        "priority_actions": all_p0_issues[:24],
        "weekly_actions": weekly_actions,
        "traffic_trend": umami_data["trend"],
        "bot_trend": [
            {
                "bucket": r["bucket"].strftime("%m-%d %H:00" if unit == "hour" else "%m-%d"),
                "ai_hits": r["ai_hits"],
                "search_hits": r["search_hits"],
            }
            for r in bot_trend
        ],
    }


# ---------- SEO / GEO 审计接口 ----------
@app.post("/api/audits/run", dependencies=[Depends(require_auth)])
async def run_audits(site_id: int | None = None):
    if audit_lock.locked():
        return {"status": "busy", "message": "已有巡检任务正在执行，请稍候刷新"}
    async with audit_lock:
        if site_id is not None:
            with get_seo_conn() as conn:
                site = conn.execute("SELECT * FROM managed_sites WHERE id = %s", (site_id,)).fetchone()
            if not site:
                raise HTTPException(status_code=404, detail="站点不存在")
            res = await audit_single_site(site)
            return {"status": "done", "results": [res]}
        results = await audit_all_sites()
        return {"status": "done", "results": results}


@app.get("/api/audits/{site_id}/history", dependencies=[Depends(require_auth)])
async def site_audit_history(site_id: int, limit: int = Query(30, ge=1, le=100)):
    with get_seo_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, checked_at, http_status, ttfb_ms, ssl_days_left,
                   overall_score, seo_score, geo_score, text_length, sitemap_urls
            FROM site_audits
            WHERE site_id = %s
            ORDER BY checked_at DESC
            LIMIT %s
            """,
            (site_id, limit),
        ).fetchall()
    for r in rows:
        r["checked_at"] = r["checked_at"].isoformat()
    return {"history": list(reversed(rows))}


# ---------- Nginx 爬虫雷达接口 ----------
@app.post("/api/bots/sync", dependencies=[Depends(require_auth)])
async def trigger_bot_sync():
    res = await asyncio.to_thread(sync_nginx_logs)
    return res


@app.get("/api/bots", dependencies=[Depends(require_auth)])
async def get_bot_radar(
    days: int = Query(7, ge=1, le=90),
    domain: str = Query("all"),
):
    unit = "hour" if days <= 2 else "day"
    params: list[Any] = [days]
    dom_where = ""
    if domain and domain != "all":
        dom_where = "AND domain = %s"
        params.append(domain)

    with get_seo_conn() as conn:
        by_category = conn.execute(
            f"""
            SELECT
                bot_category,
                COALESCE(SUM(total_hits), 0)::int AS hits,
                COALESCE(SUM(status_2xx), 0)::int AS s2xx,
                COALESCE(SUM(status_3xx), 0)::int AS s3xx,
                COALESCE(SUM(status_4xx), 0)::int AS s4xx,
                COALESCE(SUM(status_5xx), 0)::int AS s5xx
            FROM bot_hourly_stats
            WHERE hour_bucket >= NOW() - (%s || ' days')::interval {dom_where}
            GROUP BY bot_category
            """,
            params,
        ).fetchall()

        by_bot = conn.execute(
            f"""
            SELECT
                bot_name,
                bot_category,
                COALESCE(SUM(total_hits), 0)::int AS hits,
                COALESCE(SUM(status_2xx), 0)::int AS s2xx,
                COALESCE(SUM(status_3xx), 0)::int AS s3xx,
                COALESCE(SUM(status_4xx), 0)::int AS s4xx,
                COALESCE(SUM(status_5xx), 0)::int AS s5xx,
                ROUND(AVG(avg_resp_ms))::int AS avg_ms
            FROM bot_hourly_stats
            WHERE hour_bucket >= NOW() - (%s || ' days')::interval {dom_where}
            GROUP BY bot_name, bot_category
            ORDER BY hits DESC
            LIMIT 25
            """,
            params,
        ).fetchall()

        by_domain = conn.execute(
            """
            SELECT
                domain,
                COALESCE(SUM(total_hits), 0)::int AS hits,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'ai'), 0)::int AS ai_hits,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'search_global'), 0)::int AS global_hits,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'search_cn'), 0)::int AS cn_hits,
                COALESCE(SUM(status_4xx + status_5xx), 0)::int AS error_hits
            FROM bot_hourly_stats
            WHERE hour_bucket >= NOW() - (%s || ' days')::interval
            GROUP BY domain
            ORDER BY hits DESC
            """,
            (days,),
        ).fetchall()

        trend = conn.execute(
            f"""
            SELECT
                date_trunc('{unit}', hour_bucket AT TIME ZONE 'Asia/Shanghai') AS bucket,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'ai'), 0)::int AS ai,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'search_global'), 0)::int AS search_global,
                COALESCE(SUM(total_hits) FILTER (WHERE bot_category = 'search_cn'), 0)::int AS search_cn
            FROM bot_hourly_stats
            WHERE hour_bucket >= NOW() - (%s || ' days')::interval {dom_where}
            GROUP BY 1
            ORDER BY 1 ASC
            """,
            params,
        ).fetchall()

        top_paths = conn.execute(
            f"""
            SELECT
                domain,
                bot_category,
                path,
                SUM(hits)::int AS hits,
                SUM(error_hits)::int AS error_hits,
                MAX(last_seen) AS last_seen
            FROM bot_top_paths
            WHERE day_bucket >= CURRENT_DATE - (%s || ' days')::interval {dom_where}
            GROUP BY domain, bot_category, path
            ORDER BY hits DESC
            LIMIT 30
            """,
            params,
        ).fetchall()

        err_params: list[Any] = [days]
        err_dom_where = ""
        if domain and domain != "all":
            err_dom_where = "AND domain = %s"
            err_params.append(domain)
        recent_errors = conn.execute(
            f"""
            SELECT seen_at, domain, bot_name, bot_category, status_code, path
            FROM bot_recent_errors
            WHERE seen_at >= NOW() - (%s || ' days')::interval {err_dom_where}
            ORDER BY seen_at DESC
            LIMIT 40
            """,
            err_params,
        ).fetchall()

    for p in top_paths:
        if p["last_seen"]:
            p["last_seen"] = p["last_seen"].isoformat()
    for e in recent_errors:
        if e["seen_at"]:
            e["seen_at"] = e["seen_at"].isoformat()

    return {
        "days": days,
        "domain": domain,
        "by_category": by_category,
        "by_bot": by_bot,
        "by_domain": by_domain,
        "trend": [
            {
                "bucket": r["bucket"].strftime("%m-%d %H:00" if unit == "hour" else "%m-%d"),
                "ai": r["ai"],
                "search_global": r["search_global"],
                "search_cn": r["search_cn"],
            }
            for r in trend
        ],
        "top_paths": top_paths,
        "recent_errors": recent_errors,
    }


# ---------- Umami 全球流量聚合 ----------
@app.get("/api/traffic", dependencies=[Depends(require_auth)])
async def get_traffic(
    days: int = Query(7, ge=1, le=90),
    domain: str = Query("all"),
):
    return await asyncio.to_thread(get_umami_overview, days, domain)


# ---------- 站点管理与实时资产预览 ----------
@app.get("/api/sites", dependencies=[Depends(require_auth)])
async def list_sites():
    with get_seo_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM managed_sites ORDER BY CASE WHEN site_type='owned' THEN 0 ELSE 1 END, id ASC"
        ).fetchall()
    for r in rows:
        r["created_at"] = r["created_at"].isoformat()
        r["updated_at"] = r["updated_at"].isoformat()
    return {"sites": rows}


@app.post("/api/sites", dependencies=[Depends(require_auth)])
async def create_site(payload: SiteCreatePayload):
    dom = await asyncio.to_thread(_validate_public_domain, payload.domain)
    with get_seo_conn() as conn:
        try:
            row = conn.execute(
                """
                INSERT INTO managed_sites (domain, name, site_type, region_focus, umami_domain, notes)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (dom, payload.name.strip(), payload.site_type, payload.region_focus, payload.umami_domain or (dom if payload.site_type == "owned" else None), payload.notes.strip()),
            ).fetchone()
        except Exception as exc:
            raise HTTPException(status_code=409, detail=f"添加失败（可能域名已存在）：{exc}")
    # 后台立即对新站点跑一次体检
    asyncio.create_task(audit_single_site(row))
    row["created_at"] = row["created_at"].isoformat()
    row["updated_at"] = row["updated_at"].isoformat()
    return {"site": row}


@app.patch("/api/sites/{site_id}", dependencies=[Depends(require_auth)])
async def update_site(site_id: int, payload: SiteUpdatePayload):
    fields = []
    values: list[Any] = []
    for k, v in payload.model_dump(exclude_unset=True).items():
        fields.append(f"{k} = %s")
        values.append(v)
    if not fields:
        raise HTTPException(status_code=400, detail="没有需要更新的字段")
    fields.append("updated_at = NOW()")
    values.append(site_id)
    with get_seo_conn() as conn:
        row = conn.execute(
            f"UPDATE managed_sites SET {', '.join(fields)} WHERE id = %s RETURNING *",
            values,
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="站点不存在")
    row["created_at"] = row["created_at"].isoformat()
    row["updated_at"] = row["updated_at"].isoformat()
    return {"site": row}


@app.delete("/api/sites/{site_id}", dependencies=[Depends(require_auth)])
async def delete_site(site_id: int):
    with get_seo_conn() as conn:
        row = conn.execute("DELETE FROM managed_sites WHERE id = %s RETURNING id", (site_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="站点不存在")
    return {"deleted": site_id}


@app.get("/api/sites/{site_id}/asset", dependencies=[Depends(require_auth)])
async def preview_site_asset(site_id: int, asset_type: str = Query(..., pattern="^(robots|sitemap|llms|llms-full)$")):
    with get_seo_conn() as conn:
        site = conn.execute("SELECT domain FROM managed_sites WHERE id = %s", (site_id,)).fetchone()
    if not site:
        raise HTTPException(status_code=404, detail="站点不存在")
    return await fetch_site_asset(site["domain"], asset_type)


@app.get("/api/sites/{site_id}/sample-audit", dependencies=[Depends(require_auth)])
async def api_sample_sitemap_audit(site_id: int, limit: int = Query(10, ge=1, le=20)):
    with get_seo_conn() as conn:
        site = conn.execute("SELECT domain FROM managed_sites WHERE id = %s", (site_id,)).fetchone()
    if not site:
        raise HTTPException(status_code=404, detail="站点不存在")
    return await sample_sitemap_pages(site["domain"], limit=limit)


class WebhookSettingsPayload(BaseModel):
    webhook_url: str | None = None
    clear_webhook: bool = False
    weekly_digest_enabled: bool = True
    weekly_digest_lang: str = Field(default="zh", pattern="^(zh|en)$")


@app.get("/api/settings/webhook", dependencies=[Depends(require_auth)])
async def api_get_webhook_settings():
    return _get_webhook_settings()


@app.post("/api/settings/webhook", dependencies=[Depends(require_auth)])
async def api_save_webhook_settings(payload: WebhookSettingsPayload):
    items: list[tuple[str, str]] = [
        ("weekly_digest_enabled", "true" if payload.weekly_digest_enabled else "false"),
        ("weekly_digest_lang", payload.weekly_digest_lang),
    ]
    if payload.clear_webhook:
        items.append(("alert_webhook_url", ""))
    elif payload.webhook_url is not None and payload.webhook_url.strip():
        validated = _validate_webhook_url(payload.webhook_url)
        items.append(("alert_webhook_url", validated))

    with get_seo_conn() as conn:
        for k_name, v_val in items:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (%s, %s, NOW())
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
                """,
                (k_name, v_val),
            )
    return _get_webhook_settings()


@app.post("/api/settings/webhook/test", dependencies=[Depends(require_auth)])
async def api_test_webhook_digest():
    res = await _send_weekly_digest(force=True)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("message") or "Webhook delivery failed")
    return res


# ---------- 第二阶段：主动推送（IndexNow / 百度）与搜索/AI 可见度拨测 ----------
class GrowthConfigPayload(BaseModel):
    domain: str
    baidu_token: str | None = None
    indexnow_key: str | None = None


class PushRequestPayload(BaseModel):
    domain: str = "all"  # 'all' or specific domain
    urls: list[str] | None = None


class VisibilityQueryCreatePayload(BaseModel):
    domain: str = Field(..., min_length=3, max_length=120)
    query: str = Field(..., min_length=2, max_length=160)
    locale: str = Field(default="zh", pattern="^(zh|en|global)$")
    intent_type: str = Field(default="non_brand", pattern="^(brand|non_brand)$")


class AiProbeSettingsPayload(BaseModel):
    base_url: str = ""
    api_key: str = ""
    model: str = ""


@app.get("/api/growth/overview", dependencies=[Depends(require_auth)])
async def growth_overview():
    with get_seo_conn() as conn:
        sites = conn.execute(
            "SELECT id, domain, name, region_focus FROM managed_sites WHERE site_type = 'owned' AND enabled = TRUE ORDER BY id ASC"
        ).fetchall()
        cfgs = conn.execute("SELECT * FROM site_growth_config").fetchall()
        logs = conn.execute(
            "SELECT * FROM push_logs ORDER BY pushed_at DESC LIMIT 30"
        ).fetchall()
        baidu_today_rows = conn.execute(
            """
            SELECT DISTINCT ON (domain) domain, success, message
            FROM push_logs
            WHERE provider = 'baidu'
              AND (pushed_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date
              AND (message ILIKE '%"remain"%' OR message ILIKE '%over quota%')
            ORDER BY domain, pushed_at DESC, id DESC
            """
        ).fetchall()
        queries = conn.execute(
            """
            SELECT
                q.*,
                bw.checked_at AS bing_checked_at,
                bw.matched AS bing_matched,
                bw.rank_pos AS bing_rank,
                bw.cited_url AS bing_url,
                bw.snippet AS bing_snippet,
                ai.checked_at AS ai_checked_at,
                ai.matched AS ai_matched,
                ai.rank_pos AS ai_rank,
                ai.cited_url AS ai_url,
                ai.snippet AS ai_snippet
            FROM visibility_queries q
            LEFT JOIN LATERAL (
                SELECT * FROM visibility_checks
                WHERE query_id = q.id AND engine = 'bing_web'
                ORDER BY checked_at DESC LIMIT 1
            ) bw ON TRUE
            LEFT JOIN LATERAL (
                SELECT * FROM visibility_checks
                WHERE query_id = q.id AND engine = 'ai_llm'
                ORDER BY checked_at DESC LIMIT 1
            ) ai ON TRUE
            ORDER BY q.id ASC
            """
        ).fetchall()

    cfg_map = {c["domain"]: c for c in cfgs}
    baidu_remain_map = {
        r["domain"]: parse_baidu_quota_remaining(r["message"], bool(r["success"]))
        for r in baidu_today_rows
    }
    # 并发检测每个站点的 IndexNow key 验证文件可达状态
    async def _enrich_site(s):
        c = cfg_map.get(s["domain"], {})
        eff_key = (c.get("indexnow_key") or INDEXNOW_KEY or "").strip()
        hosted = await check_indexnow_key_hosted(s["domain"], eff_key) if eff_key else False
        has_bd = bool((c.get("baidu_token") or "").strip())
        remain_today = baidu_remain_map.get(s["domain"]) if has_bd else None
        return {
            **s,
            "indexnow_key_preview": (eff_key[:8] + "…" + eff_key[-4:]) if len(eff_key) >= 12 else eff_key,
            "indexnow_ready": hosted,
            "has_baidu_token": has_bd,
            "baidu_push_cursor": int(c.get("baidu_push_cursor") or 0),
            "baidu_remain_today": remain_today,
            "baidu_quota_exhausted": bool(has_bd and remain_today == 0),
        }

    site_rows = list(await asyncio.gather(*[_enrich_site(s) for s in sites]))

    for l in logs:
        l["pushed_at"] = l["pushed_at"].isoformat()
    for q in queries:
        q["created_at"] = q["created_at"].isoformat()
        if q.get("bing_checked_at"):
            q["bing_checked_at"] = q["bing_checked_at"].isoformat()
        if q.get("ai_checked_at"):
            q["ai_checked_at"] = q["ai_checked_at"].isoformat()

    ai_cfg = get_ai_probe_settings()
    bing_checked = [q for q in queries if q["bing_checked_at"]]
    bing_hit_rate = round(sum(1 for q in bing_checked if q["bing_matched"]) / len(bing_checked) * 100, 1) if bing_checked else 0.0
    nb_checked = [q for q in bing_checked if q.get("intent_type") == "non_brand"]
    nb_hit_rate = round(sum(1 for q in nb_checked if q["bing_matched"]) / len(nb_checked) * 100, 1) if nb_checked else 0.0
    ai_checked = [q for q in queries if q["ai_checked_at"]]
    ai_hit_rate = round(sum(1 for q in ai_checked if q["ai_matched"]) / len(ai_checked) * 100, 1) if ai_checked else 0.0

    return {
        "shared_indexnow_key": INDEXNOW_KEY,
        "sites": site_rows,
        "push_logs": logs,
        "queries": queries,
        "visibility_summary": {
            "total_queries": len(queries),
            "non_brand_queries": sum(1 for q in queries if q.get("intent_type") == "non_brand"),
            "bing_hit_rate": bing_hit_rate,
            "non_brand_bing_hit_rate": nb_hit_rate,
            "ai_hit_rate": ai_hit_rate,
            "ai_enabled": bool(ai_cfg["base_url"] and ai_cfg["api_key"]),
        },
        "ai_settings": {
            "base_url": ai_cfg["base_url"],
            "model": ai_cfg["model"],
            "has_api_key": bool(ai_cfg["api_key"]),
        },
    }


@app.post("/api/growth/config", dependencies=[Depends(require_auth)])
async def save_growth_config(payload: GrowthConfigPayload):
    dom = payload.domain.strip().lower()
    with get_seo_conn() as conn:
        existing = conn.execute("SELECT * FROM site_growth_config WHERE domain = %s", (dom,)).fetchone()
        new_in = payload.indexnow_key.strip() if payload.indexnow_key is not None else (existing["indexnow_key"] if existing else "")
        new_bd = payload.baidu_token.strip() if payload.baidu_token is not None else (existing["baidu_token"] if existing else "")
        conn.execute(
            """
            INSERT INTO site_growth_config (domain, indexnow_key, baidu_token, updated_at)
            VALUES (%s, %s, %s, NOW())
            ON CONFLICT (domain) DO UPDATE SET
                indexnow_key = EXCLUDED.indexnow_key,
                baidu_token = EXCLUDED.baidu_token,
                updated_at = NOW()
            """,
            (dom, new_in, new_bd),
        )
    return {"ok": True, "domain": dom}


@app.post("/api/growth/push/indexnow", dependencies=[Depends(require_auth)])
async def api_push_indexnow(payload: PushRequestPayload):
    if payload.domain == "all":
        with get_seo_conn() as conn:
            domains = [
                r["domain"]
                for r in conn.execute("SELECT domain FROM managed_sites WHERE site_type = 'owned' AND enabled = TRUE").fetchall()
            ]
        results = list(await asyncio.gather(*[push_indexnow(d) for d in domains]))
        return {"results": results}
    res = await push_indexnow(payload.domain.strip().lower(), payload.urls)
    return {"results": [res]}


@app.post("/api/growth/push/baidu", dependencies=[Depends(require_auth)])
async def api_push_baidu(payload: PushRequestPayload):
    if payload.domain == "all":
        with get_seo_conn() as conn:
            domains = [
                r["domain"]
                for r in conn.execute(
                    "SELECT domain FROM site_growth_config WHERE baidu_token IS NOT NULL AND TRIM(baidu_token) <> ''"
                ).fetchall()
            ]
        if not domains:
            raise HTTPException(status_code=400, detail="尚未给任何站点配置百度主动推送 Token")
        results = list(await asyncio.gather(*[push_baidu(d) for d in domains]))
        return {"results": results}
    res = await push_baidu(payload.domain.strip().lower(), payload.urls)
    return {"results": [res]}


@app.post("/api/growth/queries", dependencies=[Depends(require_auth)])
async def add_visibility_query(payload: VisibilityQueryCreatePayload):
    with get_seo_conn() as conn:
        try:
            row = conn.execute(
                """
                INSERT INTO visibility_queries (domain, query, locale, intent_type)
                VALUES (%s, %s, %s, %s)
                RETURNING *
                """,
                (payload.domain.strip().lower(), payload.query.strip(), payload.locale, payload.intent_type),
            ).fetchone()
        except Exception as exc:
            raise HTTPException(status_code=409, detail=f"关键词已存在或无效：{exc}")
    row["created_at"] = row["created_at"].isoformat()
    return {"query": row}


@app.delete("/api/growth/queries/{query_id}", dependencies=[Depends(require_auth)])
async def del_visibility_query(query_id: int):
    with get_seo_conn() as conn:
        conn.execute("DELETE FROM visibility_queries WHERE id = %s", (query_id,))
    return {"deleted": query_id}


@app.post("/api/growth/probe", dependencies=[Depends(require_auth)])
async def api_run_probe(query_id: int | None = None):
    results = await run_visibility_probes(query_id)
    return {"count": len(results), "results": results}


@app.post("/api/growth/ai-settings", dependencies=[Depends(require_auth)])
async def save_ai_probe_settings(payload: AiProbeSettingsPayload):
    items = [
        ("ai_probe_base_url", payload.base_url.strip()),
        ("ai_probe_model", payload.model.strip()),
    ]
    if payload.api_key.strip():
        items.append(("ai_probe_api_key", payload.api_key.strip()))
    with get_seo_conn() as conn:
        for k, v in items:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (%s, %s, NOW())
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
                """,
                (k, v),
            )
    return {"ok": True}


# ---------- GSC / Bing 官方搜索表现报表 ----------
class SearchConsoleSettingsPayload(BaseModel):
    bing_api_key: str | None = None
    gsc_site_url: str | None = None
    gsc_service_account_json: str | None = None
    gsc_proxy_url: str | None = None


@app.get("/api/search-console/report", dependencies=[Depends(require_auth)])
async def api_sc_report(
    days: int = Query(30, ge=7, le=90),
    domain: str = Query("all"),
    provider: str = Query("all"),
):
    return await asyncio.to_thread(get_search_console_report, days, domain, provider)


@app.post("/api/search-console/settings", dependencies=[Depends(require_auth)])
async def api_sc_save_settings(payload: SearchConsoleSettingsPayload):
    try:
        cfg = await asyncio.to_thread(
            save_sc_settings,
            payload.bing_api_key,
            payload.gsc_site_url,
            payload.gsc_service_account_json,
            payload.gsc_proxy_url,
        )
        return {"ok": True, "has_bing_key": cfg["has_bing_key"], "has_gsc_json": cfg["has_gsc_json"]}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"保存配置失败：{exc}")


@app.post("/api/search-console/sync", dependencies=[Depends(require_auth)])
async def api_sc_sync(provider: str = Query("all")):
    if provider == "bing":
        return {"results": {"bing": await sync_bing_all()}}
    if provider == "gsc":
        return {"results": {"gsc": await sync_gsc_all()}}
    return {"results": await sync_all_search_consoles()}


@app.post("/api/search-console/gsc/ingest")
async def api_sc_gsc_ingest(request: Request):
    """支持本机脚本或 GitHub Actions 通过 X-SC-Ingest-Token 推送 GSC 官方数据。"""
    token = (request.headers.get("X-SC-Ingest-Token") or "").strip()
    expected = ensure_ingest_token()
    if not _is_authenticated(request) and (not token or not hmac.compare_digest(token, expected)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid ingest token")
    body = await request.json()
    return await asyncio.to_thread(ingest_gsc_payload, body)


# ---------- 静态前端托管 ----------
FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
if os.path.isdir(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
async def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    index_path = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.isfile(index_path):
        return FileResponse(index_path)
    return JSONResponse({"detail": "Frontend not built"}, status_code=404)
