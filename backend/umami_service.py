from __future__ import annotations

import logging
from typing import Any

from config import AI_REFERRER_DOMAINS, INTERNAL_ROOT_DOMAIN, SEARCH_REFERRER_RULES
from db import get_umami_conn, is_umami_enabled

logger = logging.getLogger("seo_hub.umami")


def _classify_referrer(ref_domain: str | None) -> tuple[str, str]:
    """将 Umami 的 referrer_domain 归因为 (channel, label)。"""
    if not ref_domain:
        return "direct", "直接访问 / 无来源"
    d = ref_domain.lower().strip()
    if d.startswith("www."):
        d = d[4:]
    if INTERNAL_ROOT_DOMAIN and (d == INTERNAL_ROOT_DOMAIN or d.endswith("." + INTERNAL_ROOT_DOMAIN)):
        return "internal", f"站群互跳 ({INTERNAL_ROOT_DOMAIN})"
    for key, label in AI_REFERRER_DOMAINS.items():
        if d == key or d.endswith("." + key):
            return "ai", label
    for needle, label, channel in SEARCH_REFERRER_RULES:
        if needle in d:
            return channel, label
    return "referral", d


def _empty_umami_overview(days: int) -> dict[str, Any]:
    return {
        "enabled": False,
        "days": days,
        "summary": {
            "pageviews": 0,
            "visitors": 0,
            "cn_visitors": 0,
            "overseas_visitors": 0,
            "overseas_ratio": 0.0,
            "ai_referrals": 0,
            "search_referrals": 0,
            "seo_landing_visitors": 0,
            "seo_cta_clicks": 0,
            "seo_cta_rate": 0.0,
        },
        "by_site": [],
        "trend": [],
        "countries": [],
        "channels": [],
        "top_sources": [],
        "top_pages": [],
        "seo_landings": [],
    }


def get_umami_overview(days: int = 7, domain: str | None = None) -> dict[str, Any]:
    """只读聚合 Umami 数据库：PV/UV、国内外分布、国家 Top、搜索/AI 引流、Top 落地页与 CWV。"""
    days = max(1, min(days, 90))
    if not is_umami_enabled():
        return _empty_umami_overview(days)
    params: list[Any] = [days]
    domain_clause = ""
    if domain and domain != "all":
        domain_clause = "AND w.domain = %s"
        params.append(domain)

    try:
        return _query_umami_overview(days, domain_clause, params)
    except Exception as exc:
        logger.warning("Umami query failed, returning empty fallback: %s", exc)
        return _empty_umami_overview(days)


def _query_umami_overview(days: int, domain_clause: str, params: list[Any]) -> dict[str, Any]:
    with get_umami_conn() as conn:
        # 1. 各站点汇总 PV / UV / 国家数
        by_site = conn.execute(
            f"""
            SELECT
                w.website_id::text AS website_id,
                w.name,
                w.domain,
                COUNT(e.event_id) FILTER (WHERE e.event_type = 1) AS pageviews,
                COUNT(DISTINCT e.session_id) AS visitors,
                COUNT(DISTINCT e.visit_id) AS visits,
                COUNT(DISTINCT s.session_id) FILTER (WHERE s.country IS NOT NULL AND s.country <> 'CN') AS overseas_visitors,
                COUNT(DISTINCT s.session_id) FILTER (WHERE s.country = 'CN') AS cn_visitors,
                ROUND(AVG(e.lcp) FILTER (WHERE e.lcp > 0 AND e.lcp < 60000))::int AS avg_lcp_ms,
                ROUND(AVG(e.ttfb) FILTER (WHERE e.ttfb > 0 AND e.ttfb < 30000))::int AS avg_ttfb_ms
            FROM website w
            LEFT JOIN website_event e
                ON w.website_id = e.website_id
                AND e.created_at >= NOW() - (%s || ' days')::interval
            LEFT JOIN session s
                ON e.session_id = s.session_id
            WHERE w.deleted_at IS NULL {domain_clause}
            GROUP BY w.website_id, w.name, w.domain
            ORDER BY pageviews DESC, visitors DESC
            """,
            params,
        ).fetchall()

        # 2. 按天/小时趋势
        bucket_unit = "hour" if days <= 2 else "day"
        trend = conn.execute(
            f"""
            SELECT
                date_trunc('{bucket_unit}', e.created_at AT TIME ZONE 'Asia/Shanghai') AS bucket,
                COUNT(e.event_id) FILTER (WHERE e.event_type = 1) AS pageviews,
                COUNT(DISTINCT e.session_id) AS visitors
            FROM website_event e
            JOIN website w ON w.website_id = e.website_id
            WHERE w.deleted_at IS NULL
              AND e.created_at >= NOW() - (%s || ' days')::interval
              {domain_clause}
            GROUP BY 1
            ORDER BY 1 ASC
            """,
            params,
        ).fetchall()

        # 3. 国家/地区分布 Top 15
        countries = conn.execute(
            f"""
            SELECT
                COALESCE(NULLIF(TRIM(s.country), ''), 'UN') AS country,
                COUNT(DISTINCT e.session_id) AS visitors,
                COUNT(e.event_id) FILTER (WHERE e.event_type = 1) AS pageviews
            FROM website_event e
            JOIN website w ON w.website_id = e.website_id
            JOIN session s ON s.session_id = e.session_id
            WHERE w.deleted_at IS NULL
              AND e.created_at >= NOW() - (%s || ' days')::interval
              {domain_clause}
            GROUP BY 1
            ORDER BY visitors DESC
            LIMIT 15
            """,
            params,
        ).fetchall()

        # 4. 引流来源（按 referrer_domain 聚合后在 Python 层精确归类为 AI / 海外搜索 / 国内搜索 / 外链 / 直接）
        ref_rows = conn.execute(
            f"""
            SELECT
                e.referrer_domain,
                COUNT(e.event_id) FILTER (WHERE e.event_type = 1) AS pageviews,
                COUNT(DISTINCT e.session_id) AS visitors
            FROM website_event e
            JOIN website w ON w.website_id = e.website_id
            WHERE w.deleted_at IS NULL
              AND e.event_type = 1
              AND e.created_at >= NOW() - (%s || ' days')::interval
              {domain_clause}
            GROUP BY e.referrer_domain
            ORDER BY visitors DESC
            LIMIT 200
            """,
            params,
        ).fetchall()

        # 5. Top 落地页
        top_pages = conn.execute(
            f"""
            SELECT
                w.domain,
                COALESCE(NULLIF(e.url_path, ''), '/') AS path,
                COUNT(e.event_id) AS pageviews,
                COUNT(DISTINCT e.session_id) AS visitors
            FROM website_event e
            JOIN website w ON w.website_id = e.website_id
            WHERE w.deleted_at IS NULL
              AND e.event_type = 1
              AND e.created_at >= NOW() - (%s || ' days')::interval
              {domain_clause}
            GROUP BY w.domain, 2
            ORDER BY pageviews DESC
            LIMIT 20
            """,
            params,
        ).fetchall()

        # 6. SEO/GEO 专题页（/en/, /guides/, /alternatives/）及所有触发过 seo_cta_click 的页面着陆表现与转化率
        landing_params: list[Any] = [*params, days]
        seo_landing_stats = conn.execute(
            f"""
            WITH target_pages AS (
                SELECT DISTINCT
                    e.website_id,
                    COALESCE(NULLIF(e.url_path, ''), '/') AS path
                FROM website_event e
                JOIN website w ON w.website_id = e.website_id
                WHERE w.deleted_at IS NULL
                  AND e.created_at >= NOW() - (%s || ' days')::interval
                  AND (
                    e.url_path LIKE '/en%%'
                    OR e.url_path LIKE '/guides/%%'
                    OR e.url_path LIKE '/alternatives/%%'
                    OR (e.event_type = 2 AND e.event_name = 'seo_cta_click')
                  )
                  {domain_clause}
            )
            SELECT
                w.domain,
                tp.path,
                COUNT(e.event_id) FILTER (WHERE e.event_type = 1) AS pageviews,
                COUNT(DISTINCT e.session_id) FILTER (WHERE e.event_type = 1) AS visitors,
                COUNT(e.event_id) FILTER (WHERE e.event_type = 2 AND e.event_name = 'seo_cta_click') AS cta_clicks
            FROM target_pages tp
            JOIN website w ON w.website_id = tp.website_id
            LEFT JOIN website_event e
                ON e.website_id = tp.website_id
                AND COALESCE(NULLIF(e.url_path, ''), '/') = tp.path
                AND e.created_at >= NOW() - (%s || ' days')::interval
            GROUP BY w.domain, tp.path
            ORDER BY cta_clicks DESC, pageviews DESC
            LIMIT 30
            """,
            landing_params,
        ).fetchall()

    # 汇总渠道归因
    channel_totals = {
        "ai": {"label": "AI 搜索引流", "visitors": 0, "pageviews": 0},
        "search_global": {"label": "海外搜索引擎", "visitors": 0, "pageviews": 0},
        "search_cn": {"label": "国内搜索引擎", "visitors": 0, "pageviews": 0},
        "referral": {"label": "外部推荐 / 社媒", "visitors": 0, "pageviews": 0},
        "internal": {"label": "站群内部互跳", "visitors": 0, "pageviews": 0},
        "direct": {"label": "直接访问", "visitors": 0, "pageviews": 0},
    }
    source_map: dict[tuple[str, str], dict[str, Any]] = {}

    for r in ref_rows:
        ch, label = _classify_referrer(r["referrer_domain"])
        channel_totals[ch]["visitors"] += r["visitors"]
        channel_totals[ch]["pageviews"] += r["pageviews"]
        if ch in ("ai", "search_global", "search_cn", "referral"):
            k = (ch, label)
            if k not in source_map:
                source_map[k] = {"channel": ch, "source": label, "visitors": 0, "pageviews": 0}
            source_map[k]["visitors"] += r["visitors"]
            source_map[k]["pageviews"] += r["pageviews"]

    top_sources = sorted(source_map.values(), key=lambda x: (-x["visitors"], -x["pageviews"]))[:20]

    total_pv = sum(s["pageviews"] for s in by_site)
    total_uv = sum(s["visitors"] for s in by_site)
    total_cn = sum(s["cn_visitors"] for s in by_site)
    total_overseas = sum(s["overseas_visitors"] for s in by_site)
    known_geo = total_cn + total_overseas
    overseas_ratio = round((total_overseas / known_geo) * 100, 1) if known_geo > 0 else 0.0

    seo_landing_uv = sum(r["visitors"] for r in seo_landing_stats)
    seo_cta_clicks = sum(r["cta_clicks"] for r in seo_landing_stats)
    seo_cta_rate = round((seo_cta_clicks / seo_landing_uv) * 100, 1) if seo_landing_uv > 0 else 0.0

    return {
        "enabled": True,
        "days": days,
        "summary": {
            "pageviews": total_pv,
            "visitors": total_uv,
            "cn_visitors": total_cn,
            "overseas_visitors": total_overseas,
            "overseas_ratio": overseas_ratio,
            "ai_referrals": channel_totals["ai"]["visitors"],
            "search_referrals": channel_totals["search_global"]["visitors"] + channel_totals["search_cn"]["visitors"],
            "seo_landing_visitors": seo_landing_uv,
            "seo_cta_clicks": seo_cta_clicks,
            "seo_cta_rate": seo_cta_rate,
        },
        "by_site": by_site,
        "trend": [
            {
                "bucket": t["bucket"].strftime("%m-%d %H:00" if bucket_unit == "hour" else "%m-%d"),
                "pageviews": t["pageviews"],
                "visitors": t["visitors"],
            }
            for t in trend
        ],
        "countries": countries,
        "channels": list(channel_totals.values()),
        "top_sources": top_sources,
        "top_pages": top_pages,
        "seo_landings": seo_landing_stats,
    }
