from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from config import DEFAULT_SITES, DEFAULT_VISIBILITY_QUERIES, SEO_DB_URL, UMAMI_DB_URL

logger = logging.getLogger("seo_hub.db")

seo_pool: ConnectionPool | None = None
umami_pool: ConnectionPool | None = None

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS managed_sites (
    id SERIAL PRIMARY KEY,
    domain TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    site_type TEXT NOT NULL DEFAULT 'owned', -- 'owned' | 'benchmark'
    region_focus TEXT NOT NULL DEFAULT 'global', -- 'global' | 'cn' | 'overseas'
    umami_domain TEXT,
    notes TEXT DEFAULT '',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS site_audits (
    id BIGSERIAL PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES managed_sites(id) ON DELETE CASCADE,
    domain TEXT NOT NULL,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    http_status INTEGER,
    final_url TEXT,
    ttfb_ms INTEGER,
    ssl_days_left INTEGER,
    ssl_issuer TEXT,
    overall_score INTEGER NOT NULL DEFAULT 0,
    seo_score INTEGER NOT NULL DEFAULT 0,
    geo_score INTEGER NOT NULL DEFAULT 0,
    text_length INTEGER NOT NULL DEFAULT 0,
    sitemap_urls INTEGER NOT NULL DEFAULT 0,
    hreflang_count INTEGER NOT NULL DEFAULT 0,
    has_robots BOOLEAN NOT NULL DEFAULT FALSE,
    has_sitemap BOOLEAN NOT NULL DEFAULT FALSE,
    has_llms BOOLEAN NOT NULL DEFAULT FALSE,
    has_llms_full BOOLEAN NOT NULL DEFAULT FALSE,
    supports_markdown BOOLEAN NOT NULL DEFAULT FALSE,
    checks JSONB NOT NULL DEFAULT '{}'::jsonb,
    issues JSONB NOT NULL DEFAULT '[]'::jsonb,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_site_audits_site_time
    ON site_audits (site_id, checked_at DESC);

CREATE TABLE IF NOT EXISTS bot_hourly_stats (
    hour_bucket TIMESTAMPTZ NOT NULL,
    domain TEXT NOT NULL,
    bot_name TEXT NOT NULL,
    bot_category TEXT NOT NULL, -- 'ai' | 'search_global' | 'search_cn'
    status_2xx INTEGER NOT NULL DEFAULT 0,
    status_3xx INTEGER NOT NULL DEFAULT 0,
    status_4xx INTEGER NOT NULL DEFAULT 0,
    status_5xx INTEGER NOT NULL DEFAULT 0,
    total_hits INTEGER NOT NULL DEFAULT 0,
    avg_resp_ms REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (hour_bucket, domain, bot_name)
);

CREATE INDEX IF NOT EXISTS idx_bot_hourly_time_domain
    ON bot_hourly_stats (hour_bucket DESC, domain);

CREATE TABLE IF NOT EXISTS bot_top_paths (
    day_bucket DATE NOT NULL,
    domain TEXT NOT NULL,
    bot_category TEXT NOT NULL,
    path TEXT NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0,
    error_hits INTEGER NOT NULL DEFAULT 0,
    last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (day_bucket, domain, bot_category, path)
);

CREATE INDEX IF NOT EXISTS idx_bot_top_paths_day_domain
    ON bot_top_paths (day_bucket DESC, domain, hits DESC);

CREATE TABLE IF NOT EXISTS bot_recent_errors (
    id BIGSERIAL PRIMARY KEY,
    seen_at TIMESTAMPTZ NOT NULL,
    domain TEXT NOT NULL,
    bot_name TEXT NOT NULL,
    bot_category TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    path TEXT NOT NULL,
    user_agent TEXT
);

CREATE INDEX IF NOT EXISTS idx_bot_recent_errors_time
    ON bot_recent_errors (seen_at DESC);

CREATE TABLE IF NOT EXISTS log_parse_offsets (
    filepath TEXT PRIMARY KEY,
    inode BIGINT NOT NULL,
    byte_offset BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS site_growth_config (
    domain TEXT PRIMARY KEY,
    indexnow_key TEXT DEFAULT '',
    baidu_token TEXT DEFAULT '',
    baidu_push_cursor INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE site_growth_config ADD COLUMN IF NOT EXISTS baidu_push_cursor INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS push_logs (
    id BIGSERIAL PRIMARY KEY,
    pushed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    domain TEXT NOT NULL,
    provider TEXT NOT NULL, -- 'indexnow' | 'baidu'
    urls_count INTEGER NOT NULL DEFAULT 0,
    http_status INTEGER,
    success BOOLEAN NOT NULL DEFAULT FALSE,
    message TEXT DEFAULT '',
    sample_urls JSONB NOT NULL DEFAULT '[]'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_push_logs_time ON push_logs (pushed_at DESC);

CREATE TABLE IF NOT EXISTS visibility_queries (
    id SERIAL PRIMARY KEY,
    domain TEXT NOT NULL,
    query TEXT NOT NULL,
    locale TEXT NOT NULL DEFAULT 'zh',
    intent_type TEXT NOT NULL DEFAULT 'non_brand', -- 'brand' | 'non_brand'
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (domain, query)
);

ALTER TABLE visibility_queries ADD COLUMN IF NOT EXISTS intent_type TEXT NOT NULL DEFAULT 'non_brand';

CREATE TABLE IF NOT EXISTS visibility_checks (
    id BIGSERIAL PRIMARY KEY,
    query_id INTEGER NOT NULL REFERENCES visibility_queries(id) ON DELETE CASCADE,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    engine TEXT NOT NULL, -- 'bing_web' | 'ai_llm'
    matched BOOLEAN NOT NULL DEFAULT FALSE,
    rank_pos INTEGER,
    cited_url TEXT DEFAULT '',
    snippet TEXT DEFAULT '',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_visibility_checks_q_time
    ON visibility_checks (query_id, checked_at DESC);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sc_daily_stats (
    provider TEXT NOT NULL, -- 'gsc' | 'bing'
    domain TEXT NOT NULL,
    stat_date DATE NOT NULL,
    clicks INTEGER NOT NULL DEFAULT 0,
    impressions INTEGER NOT NULL DEFAULT 0,
    ctr REAL NOT NULL DEFAULT 0,
    avg_position REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (provider, domain, stat_date)
);

CREATE INDEX IF NOT EXISTS idx_sc_daily_date ON sc_daily_stats (stat_date DESC, provider);

CREATE TABLE IF NOT EXISTS sc_query_stats (
    provider TEXT NOT NULL,
    domain TEXT NOT NULL,
    window_days INTEGER NOT NULL DEFAULT 28,
    query TEXT NOT NULL,
    clicks INTEGER NOT NULL DEFAULT 0,
    impressions INTEGER NOT NULL DEFAULT 0,
    ctr REAL NOT NULL DEFAULT 0,
    avg_position REAL NOT NULL DEFAULT 0,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (provider, domain, window_days, query)
);

CREATE TABLE IF NOT EXISTS sc_page_stats (
    provider TEXT NOT NULL,
    domain TEXT NOT NULL,
    window_days INTEGER NOT NULL DEFAULT 28,
    page_url TEXT NOT NULL,
    clicks INTEGER NOT NULL DEFAULT 0,
    impressions INTEGER NOT NULL DEFAULT 0,
    ctr REAL NOT NULL DEFAULT 0,
    avg_position REAL NOT NULL DEFAULT 0,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (provider, domain, window_days, page_url)
);

CREATE TABLE IF NOT EXISTS sc_index_snapshots (
    provider TEXT NOT NULL,
    domain TEXT NOT NULL,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    in_index INTEGER NOT NULL DEFAULT 0,
    crawled_pages INTEGER NOT NULL DEFAULT 0,
    crawl_errors INTEGER NOT NULL DEFAULT 0,
    sitemaps JSONB NOT NULL DEFAULT '[]'::jsonb,
    PRIMARY KEY (provider, domain)
);

CREATE TABLE IF NOT EXISTS service_leads (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    domain TEXT NOT NULL,
    contact TEXT NOT NULL,
    tier TEXT NOT NULL DEFAULT 'remediation',
    lang TEXT NOT NULL DEFAULT 'en',
    notes TEXT DEFAULT '',
    audit_score INTEGER,
    seo_score INTEGER,
    geo_score INTEGER,
    client_ip TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new'
);

CREATE INDEX IF NOT EXISTS idx_service_leads_created ON service_leads (created_at DESC);
"""


def init_pools() -> None:
    global seo_pool, umami_pool
    # Keep pool sizes lightweight so IndexRadar runs smoothly on 1-2 GB RAM VPS instances
    seo_pool = ConnectionPool(
        conninfo=SEO_DB_URL,
        min_size=1,
        max_size=4,
        kwargs={"row_factory": dict_row, "autocommit": True},
        open=True,
    )
    if UMAMI_DB_URL:
        try:
            umami_pool = ConnectionPool(
                conninfo=UMAMI_DB_URL,
                min_size=1,
                max_size=3,
                kwargs={"row_factory": dict_row, "autocommit": True},
                open=True,
            )
            logger.info("Umami read-only pool initialized")
        except Exception as exc:
            logger.warning("Umami DB pool disabled (connection failed): %s", exc)
            umami_pool = None
    else:
        umami_pool = None
        logger.info("UMAMI_DB_URL not set; running without Umami traffic integration")
    with seo_pool.connection() as conn:
        conn.execute(SCHEMA_SQL)
        # 种子写入默认站群（仅当表为空时）
        row = conn.execute("SELECT COUNT(*) AS cnt FROM managed_sites").fetchone()
        if row and row["cnt"] == 0:
            for site in DEFAULT_SITES:
                conn.execute(
                    """
                    INSERT INTO managed_sites (domain, name, site_type, region_focus, umami_domain, notes)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (domain) DO NOTHING
                    """,
                    (
                        site["domain"],
                        site["name"],
                        site["site_type"],
                        site["region_focus"],
                        site["umami_domain"],
                        site["notes"],
                    ),
                )
            logger.info("Seeded %d default sites into managed_sites", len(DEFAULT_SITES))

        # 幂等补充预置监控词（支持新增非品牌痛点词，同时同步已有默认词的 intent_type）
        for item in DEFAULT_VISIBILITY_QUERIES:
            itype = item.get("intent_type", "non_brand")
            conn.execute(
                """
                INSERT INTO visibility_queries (domain, query, locale, intent_type)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (domain, query) DO UPDATE SET intent_type = EXCLUDED.intent_type
                """,
                (item["domain"], item["query"], item["locale"], itype),
            )


def close_pools() -> None:
    global seo_pool, umami_pool
    if seo_pool:
        seo_pool.close()
        seo_pool = None
    if umami_pool:
        umami_pool.close()
        umami_pool = None


@contextmanager
def get_seo_conn():
    if seo_pool is None:
        raise RuntimeError("SEO DB pool not initialized")
    with seo_pool.connection() as conn:
        yield conn


def is_umami_enabled() -> bool:
    return umami_pool is not None


@contextmanager
def get_umami_conn():
    if umami_pool is None:
        raise RuntimeError("Umami DB pool not initialized")
    with umami_pool.connection() as conn:
        yield conn


def to_json(data) -> str:
    return json.dumps(data, ensure_ascii=False)
