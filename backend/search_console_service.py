from __future__ import annotations

import asyncio
import datetime
import json
import logging
import re
import secrets
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from db import get_seo_conn, to_json

logger = logging.getLogger("seo_hub.search_console")

BING_API_BASE = "https://ssl.bing.com/webmaster/api.svc/json"
GSC_API_BASE = "https://www.googleapis.com/webmasters/v3"
GSC_SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]


def _get_setting(key: str, default: str = "") -> str:
    with get_seo_conn() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = %s", (key,)).fetchone()
    return (row["value"] if row else default).strip()


def _set_setting(key: str, value: str) -> None:
    with get_seo_conn() as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (%s, %s, NOW())
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
            """,
            (key, value),
        )


def ensure_ingest_token() -> str:
    token = _get_setting("sc_ingest_token")
    if not token:
        token = secrets.token_urlsafe(24)
        _set_setting("sc_ingest_token", token)
    return token


def get_sc_settings() -> dict[str, Any]:
    with get_seo_conn() as conn:
        rows = conn.execute(
            """
            SELECT key, value FROM app_settings
            WHERE key IN (
                'bing_api_key', 'gsc_site_url', 'gsc_service_account_json',
                'gsc_proxy_url', 'sc_ingest_token', 'bing_last_sync',
                'bing_last_error', 'gsc_last_sync', 'gsc_last_error'
            )
            """
        ).fetchall()
    m = {r["key"]: r["value"] for r in rows}
    ingest_token = m.get("sc_ingest_token", "").strip() or ensure_ingest_token()
    gsc_json = m.get("gsc_service_account_json", "").strip()
    gsc_email = ""
    if gsc_json:
        try:
            gsc_email = json.loads(gsc_json).get("client_email", "")
        except Exception:
            gsc_email = "(JSON 格式无效)"
    return {
        "bing_api_key": m.get("bing_api_key", "").strip(),
        "has_bing_key": bool(m.get("bing_api_key", "").strip()),
        "gsc_site_url": m.get("gsc_site_url", "").strip(),
        "gsc_service_account_json": gsc_json,
        "has_gsc_json": bool(gsc_json),
        "gsc_client_email": gsc_email,
        "gsc_proxy_url": m.get("gsc_proxy_url", "").strip(),
        "sc_ingest_token": ingest_token,
        "bing_last_sync": m.get("bing_last_sync", ""),
        "bing_last_error": m.get("bing_last_error", ""),
        "gsc_last_sync": m.get("gsc_last_sync", ""),
        "gsc_last_error": m.get("gsc_last_error", ""),
    }


def save_sc_settings(
    bing_api_key: str | None = None,
    gsc_site_url: str | None = None,
    gsc_service_account_json: str | None = None,
    gsc_proxy_url: str | None = None,
) -> dict[str, Any]:
    if bing_api_key is not None and bing_api_key.strip() != "":
        _set_setting("bing_api_key", bing_api_key.strip())
    if gsc_site_url is not None:
        _set_setting("gsc_site_url", gsc_site_url.strip())
    if gsc_service_account_json is not None and gsc_service_account_json.strip() != "":
        parsed = json.loads(gsc_service_account_json.strip())
        if not parsed.get("client_email") or not parsed.get("private_key"):
            raise ValueError("Service Account JSON 缺少 client_email 或 private_key 字段")
        _set_setting("gsc_service_account_json", gsc_service_account_json.strip())
    if gsc_proxy_url is not None:
        _set_setting("gsc_proxy_url", gsc_proxy_url.strip())
    ensure_ingest_token()
    return get_sc_settings()


def _parse_bing_date(raw: Any) -> datetime.date | None:
    if not raw:
        return None
    s = str(raw)
    m = re.search(r"/Date\((\d+)", s)
    if m:
        ts_ms = int(m.group(1))
        return datetime.datetime.fromtimestamp(ts_ms / 1000.0, tz=datetime.timezone.utc).date()
    try:
        return datetime.date.fromisoformat(s[:10])
    except Exception:
        return None


def _extract_domain_from_url(url: str, fallback: str = "unknown") -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
        return host or fallback
    except Exception:
        return fallback


async def _bing_get(client: httpx.AsyncClient, endpoint: str, site_url: str, api_key: str) -> list[dict[str, Any]]:
    url = f"{BING_API_BASE}/{endpoint}?siteUrl={quote(site_url, safe='')}&apikey={quote(api_key, safe='')}"
    r = await client.get(url, headers={"Accept": "application/json"})
    if r.status_code != 200:
        raise RuntimeError(f"Bing {endpoint} HTTP {r.status_code}: {r.text[:180]}")
    data = r.json()
    items = data.get("d", data) if isinstance(data, dict) else data
    return items if isinstance(items, list) else []


async def _bing_get_optional(
    client: httpx.AsyncClient, endpoint: str, site_url: str, api_key: str
) -> list[dict[str, Any]]:
    try:
        return await _bing_get(client, endpoint, site_url, api_key)
    except Exception:
        return []


def _normalize_bing_feeds(feed_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    feeds_out: list[dict[str, Any]] = []
    for f in feed_rows:
        f_url = str(f.get("Url") or "").strip()
        if not f_url:
            continue
        dt = _parse_bing_date(f.get("LastCrawled"))
        feeds_out.append(
            {
                "path": f_url,
                "status": str(f.get("Status") or ""),
                "submitted": int(f.get("UrlCount") or 0),
                "last_crawled": dt.isoformat() if dt else "",
            }
        )
    return feeds_out


async def sync_bing_all() -> dict[str, Any]:
    """调用 Bing Webmaster 官方 REST API，拉取全部自有站点的日趋势、关键词、页面、Sitemap 与索引健康度。"""
    cfg = get_sc_settings()
    api_key = cfg["bing_api_key"]
    if not api_key:
        return {"ok": False, "provider": "bing", "message": "尚未配置 Bing Webmaster API Key"}

    with get_seo_conn() as conn:
        domains = [
            r["domain"]
            for r in conn.execute(
                "SELECT domain FROM managed_sites WHERE site_type = 'owned' AND enabled = TRUE ORDER BY id ASC"
            ).fetchall()
        ]

    synced_sites = 0
    errors: list[str] = []
    total_daily = 0
    total_queries = 0
    total_pages = 0
    cutoff = datetime.date.today() - datetime.timedelta(days=30)
    # 跨站点汇总页面明细，避免 Bing 将子域名流量归并到主站 GetPageStats 时在子域同步阶段被清空
    global_pages_by_domain: dict[str, dict[str, dict[str, float]]] = {}

    async with httpx.AsyncClient(timeout=httpx.Timeout(18.0, connect=8.0)) as client:
        for domain in domains:
            site_url = f"https://{domain}/"
            try:
                traffic_rows, query_rows, page_rows, crawl_rows, feed_rows = await asyncio.gather(
                    _bing_get(client, "GetRankAndTrafficStats", site_url, api_key),
                    _bing_get(client, "GetQueryStats", site_url, api_key),
                    _bing_get(client, "GetPageStats", site_url, api_key),
                    _bing_get(client, "GetCrawlStats", site_url, api_key),
                    _bing_get_optional(client, "GetFeeds", site_url, api_key),
                )
            except Exception:
                # 尝试不带末尾斜杠的 siteUrl 兼容格式
                try:
                    alt_url = f"https://{domain}"
                    traffic_rows, query_rows, page_rows, crawl_rows, feed_rows = await asyncio.gather(
                        _bing_get(client, "GetRankAndTrafficStats", alt_url, api_key),
                        _bing_get(client, "GetQueryStats", alt_url, api_key),
                        _bing_get(client, "GetPageStats", alt_url, api_key),
                        _bing_get(client, "GetCrawlStats", alt_url, api_key),
                        _bing_get_optional(client, "GetFeeds", alt_url, api_key),
                    )
                except Exception as exc2:
                    errors.append(f"{domain}: {str(exc2)[:120]}")
                    continue

            # 1. 日趋势入库
            daily_records = []
            for row in traffic_rows:
                dt = _parse_bing_date(row.get("Date"))
                if not dt:
                    continue
                clicks = int(row.get("Clicks") or 0)
                imps = int(row.get("Impressions") or 0)
                ctr = round(clicks / imps, 4) if imps > 0 else 0.0
                daily_records.append(("bing", domain, dt, clicks, imps, ctr, 0.0))

            # 2. 关键词聚合（Bing GetQueryStats 返回多天明细，按 query 汇总近 28 天）
            q_agg: dict[str, dict[str, float]] = {}
            for row in query_rows:
                q_text = str(row.get("Query") or "").strip()
                if not q_text:
                    continue
                dt = _parse_bing_date(row.get("Date"))
                if dt and dt < cutoff:
                    continue
                clicks = int(row.get("Clicks") or 0)
                imps = int(row.get("Impressions") or 0)
                pos = float(row.get("AvgImpressionPosition") or row.get("AvgClickPosition") or 0.0)
                bucket = q_agg.setdefault(q_text, {"clicks": 0, "imps": 0, "pos_w": 0.0, "w": 0.0})
                bucket["clicks"] += clicks
                bucket["imps"] += imps
                if pos > 0:
                    weight = max(imps, 1)
                    bucket["pos_w"] += pos * weight
                    bucket["w"] += weight

            # 3. 页面聚合（按实际 URL 所属子域归属，支持去重保留最大值避免主站/子站重复计次）
            per_site_pages: dict[tuple[str, str], dict[str, float]] = {}
            for row in page_rows:
                p_url = str(row.get("Query") or row.get("Url") or "").strip()
                if not p_url:
                    continue
                dt = _parse_bing_date(row.get("Date"))
                if dt and dt < cutoff:
                    continue
                p_dom = _extract_domain_from_url(p_url, fallback=domain)
                clicks = int(row.get("Clicks") or 0)
                imps = int(row.get("Impressions") or 0)
                pos = float(row.get("AvgImpressionPosition") or row.get("AvgClickPosition") or 0.0)
                bucket = per_site_pages.setdefault((p_dom, p_url), {"clicks": 0, "imps": 0, "pos_w": 0.0, "w": 0.0})
                bucket["clicks"] += clicks
                bucket["imps"] += imps
                if pos > 0:
                    weight = max(imps, 1)
                    bucket["pos_w"] += pos * weight
                    bucket["w"] += weight

            for (p_dom, p_url), b in per_site_pages.items():
                dom_map = global_pages_by_domain.setdefault(p_dom, {})
                prev = dom_map.get(p_url)
                if prev is None or (b["clicks"], b["imps"]) > (prev["clicks"], prev["imps"]):
                    dom_map[p_url] = b

            # 4. 最新索引与抓取统计（即使新验证子站尚无 CrawlStats，也写入 Sitemap 与 0 索引快照）
            latest_crawl = None
            latest_dt = None
            for row in crawl_rows:
                dt = _parse_bing_date(row.get("Date"))
                if dt and (latest_dt is None or dt >= latest_dt):
                    latest_dt = dt
                    latest_crawl = row

            feeds_norm = _normalize_bing_feeds(feed_rows)

            with get_seo_conn() as conn:
                for rec in daily_records:
                    conn.execute(
                        """
                        INSERT INTO sc_daily_stats (provider, domain, stat_date, clicks, impressions, ctr, avg_position)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (provider, domain, stat_date) DO UPDATE SET
                            clicks = EXCLUDED.clicks,
                            impressions = EXCLUDED.impressions,
                            ctr = EXCLUDED.ctr,
                            avg_position = EXCLUDED.avg_position
                        """,
                        rec,
                    )
                conn.execute("DELETE FROM sc_query_stats WHERE provider = 'bing' AND domain = %s AND window_days = 28", (domain,))
                top_q = sorted(q_agg.items(), key=lambda kv: (kv[1]["clicks"], kv[1]["imps"]), reverse=True)[:100]
                for q_text, b in top_q:
                    clicks = int(b["clicks"])
                    imps = int(b["imps"])
                    ctr = round(clicks / imps, 4) if imps > 0 else 0.0
                    avg_pos = round(b["pos_w"] / b["w"], 2) if b["w"] > 0 else 0.0
                    conn.execute(
                        """
                        INSERT INTO sc_query_stats (provider, domain, window_days, query, clicks, impressions, ctr, avg_position, synced_at)
                        VALUES ('bing', %s, 28, %s, %s, %s, %s, %s, NOW())
                        """,
                        (domain, q_text[:240], clicks, imps, ctr, avg_pos),
                    )
                conn.execute(
                    """
                    INSERT INTO sc_index_snapshots (provider, domain, synced_at, in_index, crawled_pages, crawl_errors, sitemaps)
                    VALUES ('bing', %s, NOW(), %s, %s, %s, %s::jsonb)
                    ON CONFLICT (provider, domain) DO UPDATE SET
                        synced_at = NOW(),
                        in_index = EXCLUDED.in_index,
                        crawled_pages = EXCLUDED.crawled_pages,
                        crawl_errors = EXCLUDED.crawl_errors,
                        sitemaps = EXCLUDED.sitemaps
                    """,
                    (
                        domain,
                        int(latest_crawl.get("InIndex") or 0) if latest_crawl else 0,
                        int(latest_crawl.get("CrawledPages") or 0) if latest_crawl else 0,
                        int(latest_crawl.get("CrawlErrors") or 0) if latest_crawl else 0,
                        to_json(feeds_norm),
                    ),
                )
            synced_sites += 1
            total_daily += len(daily_records)
            total_queries += len(top_q)

    # 统一写入全站汇总后的 Bing 页面表，确保单子域筛选能精准看到自身页面
    if synced_sites > 0:
        with get_seo_conn() as conn:
            conn.execute("DELETE FROM sc_page_stats WHERE provider = 'bing' AND window_days = 28")
            for p_dom, url_map in global_pages_by_domain.items():
                top_p = sorted(url_map.items(), key=lambda kv: (kv[1]["clicks"], kv[1]["imps"]), reverse=True)[:100]
                for p_url, b in top_p:
                    clicks = int(b["clicks"])
                    imps = int(b["imps"])
                    ctr = round(clicks / imps, 4) if imps > 0 else 0.0
                    avg_pos = round(b["pos_w"] / b["w"], 2) if b["w"] > 0 else 0.0
                    conn.execute(
                        """
                        INSERT INTO sc_page_stats (provider, domain, window_days, page_url, clicks, impressions, ctr, avg_position, synced_at)
                        VALUES ('bing', %s, 28, %s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (provider, domain, window_days, page_url) DO UPDATE SET
                            clicks = EXCLUDED.clicks, impressions = EXCLUDED.impressions,
                            ctr = EXCLUDED.ctr, avg_position = EXCLUDED.avg_position, synced_at = NOW()
                        """,
                        (p_dom, p_url[:500], clicks, imps, ctr, avg_pos),
                    )
                    total_pages += 1

    now_iso = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")
    if synced_sites > 0:
        _set_setting("bing_last_sync", now_iso)
    _set_setting("bing_last_error", "; ".join(errors[:3]) if errors else "")

    return {
        "ok": synced_sites > 0,
        "provider": "bing",
        "synced_sites": synced_sites,
        "total_daily": total_daily,
        "total_queries": total_queries,
        "total_pages": total_pages,
        "errors": errors,
    }


def ingest_gsc_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """将 GSC 官方 API 返回的日趋势、关键词、页面和 Sitemap 快照写入数据库（服务端直连或本地桥接共用）。"""
    site_prop = str(payload.get("site_url") or "").strip()
    daily_rows = payload.get("daily") or []
    query_rows = payload.get("queries") or []
    page_rows = payload.get("pages") or []
    sitemaps = payload.get("sitemaps") or []
    root_domain = site_prop.replace("sc-domain:", "").replace("https://", "").replace("http://", "").strip("/") or "unknown"

    with get_seo_conn() as conn:
        # 1. 日趋势（支持按子域或整域）
        for r in daily_rows:
            dt = _parse_bing_date(r.get("date"))
            if not dt:
                continue
            dom = str(r.get("domain") or root_domain).lower()
            clicks = int(r.get("clicks") or 0)
            imps = int(r.get("impressions") or 0)
            ctr = round(float(r.get("ctr") or (clicks / imps if imps > 0 else 0.0)), 4)
            pos = round(float(r.get("position") or 0.0), 2)
            conn.execute(
                """
                INSERT INTO sc_daily_stats (provider, domain, stat_date, clicks, impressions, ctr, avg_position)
                VALUES ('gsc', %s, %s, %s, %s, %s, %s)
                ON CONFLICT (provider, domain, stat_date) DO UPDATE SET
                    clicks = EXCLUDED.clicks,
                    impressions = EXCLUDED.impressions,
                    ctr = EXCLUDED.ctr,
                    avg_position = EXCLUDED.avg_position
                """,
                (dom, dt, clicks, imps, ctr, pos),
            )

        # 2. 关键词（覆盖最近 28 天快照）
        conn.execute("DELETE FROM sc_query_stats WHERE provider = 'gsc' AND window_days = 28")
        for r in query_rows[:200]:
            q_text = str(r.get("query") or "").strip()
            if not q_text:
                continue
            dom = str(r.get("domain") or root_domain).lower()
            clicks = int(r.get("clicks") or 0)
            imps = int(r.get("impressions") or 0)
            ctr = round(float(r.get("ctr") or (clicks / imps if imps > 0 else 0.0)), 4)
            pos = round(float(r.get("position") or 0.0), 2)
            conn.execute(
                """
                INSERT INTO sc_query_stats (provider, domain, window_days, query, clicks, impressions, ctr, avg_position, synced_at)
                VALUES ('gsc', %s, 28, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (provider, domain, window_days, query) DO UPDATE SET
                    clicks = EXCLUDED.clicks, impressions = EXCLUDED.impressions,
                    ctr = EXCLUDED.ctr, avg_position = EXCLUDED.avg_position, synced_at = NOW()
                """,
                (dom, q_text[:240], clicks, imps, ctr, pos),
            )

        # 3. 页面（自动提取所属子域名）
        conn.execute("DELETE FROM sc_page_stats WHERE provider = 'gsc' AND window_days = 28")
        for r in page_rows[:200]:
            p_url = str(r.get("page") or r.get("page_url") or "").strip()
            if not p_url:
                continue
            dom = _extract_domain_from_url(p_url, fallback=root_domain)
            clicks = int(r.get("clicks") or 0)
            imps = int(r.get("impressions") or 0)
            ctr = round(float(r.get("ctr") or (clicks / imps if imps > 0 else 0.0)), 4)
            pos = round(float(r.get("position") or 0.0), 2)
            conn.execute(
                """
                INSERT INTO sc_page_stats (provider, domain, window_days, page_url, clicks, impressions, ctr, avg_position, synced_at)
                VALUES ('gsc', %s, 28, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (provider, domain, window_days, page_url) DO UPDATE SET
                    clicks = EXCLUDED.clicks, impressions = EXCLUDED.impressions,
                    ctr = EXCLUDED.ctr, avg_position = EXCLUDED.avg_position, synced_at = NOW()
                """,
                (dom, p_url[:500], clicks, imps, ctr, pos),
            )

        # 4. Sitemap 索引快照
        total_submitted = 0
        total_indexed = 0
        total_errors = 0
        for sm in sitemaps:
            total_errors += int(sm.get("errors") or 0)
            for c in sm.get("contents") or []:
                total_submitted += int(c.get("submitted") or 0)
                total_indexed += int(c.get("indexed") or 0)
        conn.execute(
            """
            INSERT INTO sc_index_snapshots (provider, domain, synced_at, in_index, crawled_pages, crawl_errors, sitemaps)
            VALUES ('gsc', %s, NOW(), %s, %s, %s, %s::jsonb)
            ON CONFLICT (provider, domain) DO UPDATE SET
                synced_at = NOW(),
                in_index = EXCLUDED.in_index,
                crawled_pages = EXCLUDED.crawled_pages,
                crawl_errors = EXCLUDED.crawl_errors,
                sitemaps = EXCLUDED.sitemaps
            """,
            (root_domain, total_indexed, total_submitted, total_errors, to_json(sitemaps)),
        )

    now_iso = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")
    _set_setting("gsc_last_sync", now_iso)
    _set_setting("gsc_last_error", "")
    return {
        "ok": True,
        "provider": "gsc",
        "daily": len(daily_rows),
        "queries": len(query_rows),
        "pages": len(page_rows),
        "sitemaps": len(sitemaps),
    }


def _fetch_gsc_token_sync(sa_info: dict[str, Any], proxy_url: str = "") -> str:
    import requests
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    creds = service_account.Credentials.from_service_account_info(sa_info, scopes=GSC_SCOPES)
    sess = requests.Session()
    if proxy_url:
        sess.proxies = {"http": proxy_url, "https": proxy_url}
    creds.refresh(Request(session=sess))
    if not creds.token:
        raise RuntimeError("未能获取 Google OAuth2 Access Token")
    return creds.token


async def sync_gsc_all() -> dict[str, Any]:
    """调用 Google Search Console 官方 REST API（支持配置海外代理，或使用 scripts/sync_gsc_local.py 本地推送）。"""
    cfg = get_sc_settings()
    if not cfg["has_gsc_json"]:
        return {"ok": False, "provider": "gsc", "message": "尚未配置 Google Service Account JSON"}

    site_url = cfg["gsc_site_url"]
    proxy_url = cfg["gsc_proxy_url"]
    try:
        sa_info = json.loads(cfg["gsc_service_account_json"])
        token = await asyncio.to_thread(_fetch_gsc_token_sync, sa_info, proxy_url)
    except Exception as exc:
        err_msg = f"Google OAuth 鉴权失败（国内服务器直连 Google 通常超时，请配置代理或使用本地桥接脚本 sync_gsc_local.py）：{str(exc)[:180]}"
        _set_setting("gsc_last_error", err_msg)
        return {"ok": False, "provider": "gsc", "message": err_msg}

    end_dt = datetime.date.today() - datetime.timedelta(days=2)
    start_90 = end_dt - datetime.timedelta(days=89)
    start_28 = end_dt - datetime.timedelta(days=27)
    encoded_site = quote(site_url, safe="")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    client_kwargs: dict[str, Any] = {"timeout": httpx.Timeout(25.0, connect=10.0)}
    if proxy_url:
        client_kwargs["proxy"] = proxy_url

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            r_daily, r_query, r_page, r_sm = await asyncio.gather(
                client.post(
                    f"{GSC_API_BASE}/sites/{encoded_site}/searchAnalytics/query",
                    headers=headers,
                    json={"startDate": start_90.isoformat(), "endDate": end_dt.isoformat(), "dimensions": ["date"], "rowLimit": 200},
                ),
                client.post(
                    f"{GSC_API_BASE}/sites/{encoded_site}/searchAnalytics/query",
                    headers=headers,
                    json={"startDate": start_28.isoformat(), "endDate": end_dt.isoformat(), "dimensions": ["query"], "rowLimit": 150},
                ),
                client.post(
                    f"{GSC_API_BASE}/sites/{encoded_site}/searchAnalytics/query",
                    headers=headers,
                    json={"startDate": start_28.isoformat(), "endDate": end_dt.isoformat(), "dimensions": ["page"], "rowLimit": 150},
                ),
                client.get(f"{GSC_API_BASE}/sites/{encoded_site}/sitemaps", headers=headers),
            )
            for name, resp in [("daily", r_daily), ("query", r_query), ("page", r_page)]:
                if resp.status_code != 200:
                    raise RuntimeError(f"GSC {name} HTTP {resp.status_code}: {resp.text[:180]}")

            root_dom = site_url.replace("sc-domain:", "").replace("https://", "").replace("http://", "").strip("/") or "unknown"
            daily = [
                {
                    "domain": root_dom,
                    "date": (row.get("keys") or [""])[0],
                    "clicks": row.get("clicks", 0),
                    "impressions": row.get("impressions", 0),
                    "ctr": row.get("ctr", 0.0),
                    "position": row.get("position", 0.0),
                }
                for row in (r_daily.json().get("rows") or [])
            ]
            queries = [
                {
                    "domain": root_dom,
                    "query": (row.get("keys") or [""])[0],
                    "clicks": row.get("clicks", 0),
                    "impressions": row.get("impressions", 0),
                    "ctr": row.get("ctr", 0.0),
                    "position": row.get("position", 0.0),
                }
                for row in (r_query.json().get("rows") or [])
            ]
            pages = [
                {
                    "page": (row.get("keys") or [""])[0],
                    "clicks": row.get("clicks", 0),
                    "impressions": row.get("impressions", 0),
                    "ctr": row.get("ctr", 0.0),
                    "position": row.get("position", 0.0),
                }
                for row in (r_page.json().get("rows") or [])
            ]
            sitemaps = r_sm.json().get("sitemap", []) if r_sm.status_code == 200 else []
            return ingest_gsc_payload({
                "site_url": site_url,
                "daily": daily,
                "queries": queries,
                "pages": pages,
                "sitemaps": sitemaps,
            })
    except Exception as exc:
        err_msg = str(exc)[:220]
        _set_setting("gsc_last_error", err_msg)
        return {"ok": False, "provider": "gsc", "message": err_msg}


async def sync_all_search_consoles() -> dict[str, Any]:
    cfg = get_sc_settings()
    out: dict[str, Any] = {}
    if cfg["has_bing_key"]:
        out["bing"] = await sync_bing_all()
    if cfg["has_gsc_json"]:
        out["gsc"] = await sync_gsc_all()
    return out


def get_search_console_report(days: int = 30, domain: str = "all", provider: str = "all") -> dict[str, Any]:
    days = max(7, min(days, 90))
    since_dt = datetime.date.today() - datetime.timedelta(days=days)
    cfg = get_sc_settings()

    dom_filter_sql = ""
    dom_params: list[Any] = []
    page_dom_filter_sql = ""
    page_dom_params: list[Any] = []
    gsc_scope = "all"
    if domain and domain != "all":
        page_dom_filter_sql = " AND domain = %s"
        page_dom_params = [domain]
        gsc_root = (
            cfg.get("gsc_site_url", "")
            .replace("sc-domain:", "")
            .replace("https://", "")
            .replace("http://", "")
            .strip("/")
            .lower()
        )
        if gsc_root and domain != gsc_root and domain.endswith("." + gsc_root):
            dom_filter_sql = " AND (domain = %s OR (provider = 'gsc' AND domain = %s))"
            dom_params = [domain, gsc_root]
            gsc_scope = "root_domain_fallback"
        else:
            dom_filter_sql = " AND domain = %s"
            dom_params = [domain]
            gsc_scope = "exact"

    prov_filter_sql = ""
    prov_params: list[Any] = []
    if provider in ("gsc", "bing"):
        prov_filter_sql = " AND provider = %s"
        prov_params = [provider]

    with get_seo_conn() as conn:
        daily_rows = conn.execute(
            f"""
            SELECT stat_date, provider,
                   SUM(clicks) AS clicks,
                   SUM(impressions) AS impressions,
                   AVG(NULLIF(avg_position, 0)) AS avg_pos
            FROM sc_daily_stats
            WHERE stat_date >= %s {dom_filter_sql} {prov_filter_sql}
            GROUP BY stat_date, provider
            ORDER BY stat_date ASC
            """,
            [since_dt, *dom_params, *prov_params],
        ).fetchall()

        query_rows = conn.execute(
            f"""
            SELECT provider, domain, query, clicks, impressions, ctr, avg_position, synced_at
            FROM sc_query_stats
            WHERE window_days = 28 {dom_filter_sql} {prov_filter_sql}
            ORDER BY clicks DESC, impressions DESC
            LIMIT 100
            """,
            [*dom_params, *prov_params],
        ).fetchall()

        page_rows = conn.execute(
            f"""
            SELECT provider, domain, page_url, clicks, impressions, ctr, avg_position, synced_at
            FROM sc_page_stats
            WHERE window_days = 28 {page_dom_filter_sql} {prov_filter_sql}
            ORDER BY clicks DESC, impressions DESC
            LIMIT 100
            """,
            [*page_dom_params, *prov_params],
        ).fetchall()

        snap_rows = conn.execute(
            "SELECT * FROM sc_index_snapshots ORDER BY provider ASC, domain ASC"
        ).fetchall()

    # 拼装日期序列
    date_map: dict[str, dict[str, Any]] = {}
    gsc_clicks = gsc_imps = bing_clicks = bing_imps = 0
    pos_vals: list[float] = []
    for r in daily_rows:
        d_str = r["stat_date"].isoformat()
        bucket = date_map.setdefault(
            d_str,
            {"date": d_str, "gsc_clicks": 0, "gsc_impressions": 0, "bing_clicks": 0, "bing_impressions": 0},
        )
        c = int(r["clicks"] or 0)
        im = int(r["impressions"] or 0)
        if r["provider"] == "gsc":
            bucket["gsc_clicks"] += c
            bucket["gsc_impressions"] += im
            gsc_clicks += c
            gsc_imps += im
        else:
            bucket["bing_clicks"] += c
            bucket["bing_impressions"] += im
            bing_clicks += c
            bing_imps += im
        if r["avg_pos"]:
            pos_vals.append(float(r["avg_pos"]))

    total_clicks = gsc_clicks + bing_clicks
    total_imps = gsc_imps + bing_imps
    avg_ctr = round(total_clicks / total_imps * 100, 2) if total_imps > 0 else 0.0

    # 从 query 表补充平均排名
    if not pos_vals:
        pos_vals = [float(q["avg_position"]) for q in query_rows if float(q["avg_position"] or 0) > 0]
    avg_pos = round(sum(pos_vals) / len(pos_vals), 1) if pos_vals else 0.0

    queries_out = []
    opportunities = []
    for q in query_rows:
        item = {
            "provider": q["provider"],
            "domain": q["domain"],
            "query": q["query"],
            "clicks": int(q["clicks"]),
            "impressions": int(q["impressions"]),
            "ctr_pct": round(float(q["ctr"] or 0) * 100, 2),
            "avg_position": round(float(q["avg_position"] or 0), 1),
        }
        queries_out.append(item)
        # 高曝光低点击机会词（曝光 >= 10 且 CTR < 3.5%）
        if item["impressions"] >= 10 and item["ctr_pct"] < 3.5:
            opportunities.append(item)
    opportunities.sort(key=lambda x: x["impressions"], reverse=True)

    pages_out = [
        {
            "provider": p["provider"],
            "domain": p["domain"],
            "page_url": p["page_url"],
            "clicks": int(p["clicks"]),
            "impressions": int(p["impressions"]),
            "ctr_pct": round(float(p["ctr"] or 0) * 100, 2),
            "avg_position": round(float(p["avg_position"] or 0), 1),
        }
        for p in page_rows
    ]

    snaps_out = []
    bing_indexed_total = 0
    gsc_sitemaps = []
    for s in snap_rows:
        item = {
            "provider": s["provider"],
            "domain": s["domain"],
            "synced_at": s["synced_at"].isoformat() if s.get("synced_at") else "",
            "in_index": int(s["in_index"] or 0),
            "crawled_pages": int(s["crawled_pages"] or 0),
            "crawl_errors": int(s["crawl_errors"] or 0),
            "sitemaps": s["sitemaps"] or [],
        }
        snaps_out.append(item)
        if s["provider"] == "bing":
            bing_indexed_total += item["in_index"]
        elif s["provider"] == "gsc":
            gsc_sitemaps.extend(item["sitemaps"])

    return {
        "days": days,
        "domain": domain,
        "provider": provider,
        "summary": {
            "total_clicks": total_clicks,
            "total_impressions": total_imps,
            "avg_ctr_pct": avg_ctr,
            "avg_position": avg_pos,
            "gsc_clicks": gsc_clicks,
            "gsc_impressions": gsc_imps,
            "bing_clicks": bing_clicks,
            "bing_impressions": bing_imps,
            "bing_indexed_total": bing_indexed_total,
            "opportunities_count": len(opportunities),
            "gsc_scope": gsc_scope,
        },
        "daily_series": [date_map[k] for k in sorted(date_map.keys())],
        "top_queries": queries_out,
        "opportunities": opportunities[:50],
        "top_pages": pages_out,
        "index_snapshots": snaps_out,
        "gsc_sitemaps": gsc_sitemaps,
        "config": {
            "has_bing_key": cfg["has_bing_key"],
            "has_gsc_json": cfg["has_gsc_json"],
            "gsc_site_url": cfg["gsc_site_url"],
            "gsc_client_email": cfg["gsc_client_email"],
            "gsc_proxy_url": cfg["gsc_proxy_url"],
            "sc_ingest_token": cfg["sc_ingest_token"],
            "bing_last_sync": cfg["bing_last_sync"],
            "bing_last_error": cfg["bing_last_error"],
            "gsc_last_sync": cfg["gsc_last_sync"],
            "gsc_last_error": cfg["gsc_last_error"],
        },
    }
