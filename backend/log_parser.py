from __future__ import annotations

import datetime
import logging
import os
import re
from collections import defaultdict
from typing import Any

from config import BOT_PATTERNS, INTERNAL_ROOT_DOMAIN, NGINX_BOT_LOG_FILE, NGINX_LOG_DIR
from db import get_seo_conn

logger = logging.getLogger("seo_hub.log_parser")

# Nginx combined/main log regex:
# 203.0.113.10 - - [29/Dec/2026:09:48:19 +0800] "GET /sitemap.xml HTTP/1.1" 200 266 "-" "UA" "-"
COMBINED_RE = re.compile(
    r'^(?P<ip>\S+)\s+\S+\s+\S+\s+\[(?P<time>[^\]]+)\]\s+'
    r'"(?P<method>[A-Z]+)\s+(?P<uri>\S+)(?:\s+[^"]*)?"\s+'
    r'(?P<status>\d{3})\s+\d+\s+"(?P<referer>[^"]*)"\s+"(?P<ua>[^"]*)"'
)


def classify_bot(ua: str) -> tuple[str, str] | None:
    if not ua or ua == "-":
        return None
    low = ua.lower()
    for name, category, needle in BOT_PATTERNS:
        if needle in low:
            return name, category
    return None


def _clean_path(uri: str) -> str:
    if not uri:
        return "/"
    path = uri.split("?", 1)[0]
    return path[:200] if path else "/"


def _parse_combined_time(raw: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.strptime(raw, "%d/%b/%Y:%H:%M:%S %z")
    except Exception:
        return None


def _parse_iso_time(raw: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(raw)
    except Exception:
        return None


def _normalize_domain(host: str) -> str:
    h = (host or "").strip().lower().split(":", 1)[0]
    if INTERNAL_ROOT_DOMAIN and h == INTERNAL_ROOT_DOMAIN:
        return f"www.{INTERNAL_ROOT_DOMAIN}"
    return h or "unknown"


def _parse_line(line: str, is_tsv: bool, fallback_domain: str):
    if is_tsv:
        # Format: $time_iso8601\t$host\t$remote_addr\t$status\t$request_method\t$request_uri\t$request_time\t$http_referer\t$http_user_agent
        parts = line.rstrip("\r\n").split("\t")
        if len(parts) < 9:
            return None
        ts = _parse_iso_time(parts[0])
        if ts is None:
            return None
        domain = _normalize_domain(parts[1])
        try:
            status = int(parts[3])
        except ValueError:
            return None
        path = _clean_path(parts[5])
        try:
            resp_ms = float(parts[6]) * 1000.0
        except ValueError:
            resp_ms = 0.0
        ua = parts[8]
        bot = classify_bot(ua)
        if not bot:
            return None
        return ts, domain, bot[0], bot[1], status, path, resp_ms, ua
    else:
        m = COMBINED_RE.match(line)
        if not m:
            return None
        ua = m.group("ua")
        bot = classify_bot(ua)
        if not bot:
            return None
        ts = _parse_combined_time(m.group("time"))
        if ts is None:
            return None
        status = int(m.group("status"))
        path = _clean_path(m.group("uri"))
        domain = fallback_domain
        ref = m.group("referer")
        if fallback_domain == "shared" and ref.startswith("http"):
            hm = re.search(r"https?://([a-z0-9.-]+)", ref, re.I)
            if hm:
                domain = _normalize_domain(hm.group(1))
        return ts, domain, bot[0], bot[1], status, path, 0.0, ua


def sync_nginx_logs() -> dict[str, Any]:
    """增量解析 Nginx 日志，将搜索与 AI 爬虫访问聚合入 PostgreSQL。"""
    if not os.path.isdir(NGINX_LOG_DIR):
        return {"scanned_files": 0, "bot_hits_added": 0, "note": "log dir not mounted"}

    # Prefer structured multi-domain TSV log (indexradar.access.log / seo-hub.access.log)
    candidates = [NGINX_BOT_LOG_FILE, "indexradar.access.log", "seo-hub.access.log"]
    tsv_path = None
    for fname in candidates:
        if not fname:
            continue
        p = os.path.join(NGINX_LOG_DIR, fname)
        if os.path.isfile(p):
            tsv_path = p
            break

    targets: list[tuple[str, bool, str]] = []
    if tsv_path:
        targets.append((tsv_path, True, "unknown"))
    else:
        fallback_access = os.path.join(NGINX_LOG_DIR, "access.log")
        if os.path.isfile(fallback_access):
            targets.append((fallback_access, False, "shared"))

    with get_seo_conn() as conn:
        offset_rows = conn.execute("SELECT filepath, inode, byte_offset FROM log_parse_offsets").fetchall()
        offsets = {r["filepath"]: (r["inode"], r["byte_offset"]) for r in offset_rows}

    # 聚合容器
    hourly_agg: dict[tuple, list] = defaultdict(lambda: [0, 0, 0, 0, 0, 0.0])
    path_agg: dict[tuple, list] = defaultdict(lambda: [0, 0, None])
    error_samples: list[tuple] = []
    new_offsets: list[tuple[str, int, int]] = []
    total_bot_hits = 0

    for filepath, is_tsv, fallback_dom in targets:
        try:
            st = os.stat(filepath)
        except OSError:
            continue
        inode = st.st_ino
        size = st.st_size
        prev_inode, prev_offset = offsets.get(filepath, (inode, 0))
        start_offset = 0 if (prev_inode != inode or size < prev_offset) else prev_offset

        if start_offset >= size:
            continue

        # 单轮最多读取 25MB 避免长时间阻塞事件循环
        max_read = 25 * 1024 * 1024
        try:
            with open(filepath, "rb") as fh:
                fh.seek(start_offset)
                chunk = fh.read(max_read)
                # 对齐到最后完整换行符，防止半行截断
                last_nl = chunk.rfind(b"\n")
                if last_nl == -1:
                    continue
                end_offset = start_offset + last_nl + 1
                text = chunk[: last_nl + 1].decode("utf-8", errors="ignore")
        except OSError as exc:
            logger.warning("Cannot read log %s: %s", filepath, exc)
            continue

        for line in text.splitlines():
            parsed = _parse_line(line, is_tsv, fallback_dom)
            if not parsed:
                continue
            ts, domain, bot_name, bot_cat, status, path, resp_ms, ua = parsed
            total_bot_hits += 1

            hour_bucket = ts.replace(minute=0, second=0, microsecond=0)
            h_key = (hour_bucket, domain, bot_name, bot_cat)
            rec = hourly_agg[h_key]
            if 200 <= status < 300:
                rec[0] += 1
            elif 300 <= status < 400:
                rec[1] += 1
            elif 400 <= status < 500:
                rec[2] += 1
            else:
                rec[3] += 1
            rec[4] += 1
            rec[5] += resp_ms

            day_bucket = ts.date()
            p_key = (day_bucket, domain, bot_cat, path)
            prec = path_agg[p_key]
            prec[0] += 1
            if status >= 400:
                prec[1] += 1
            if prec[2] is None or ts > prec[2]:
                prec[2] = ts

            if status >= 400 and len(error_samples) < 120:
                error_samples.append((ts, domain, bot_name, bot_cat, status, path, ua[:220]))

        new_offsets.append((filepath, inode, end_offset))

    if hourly_agg or new_offsets:
        with get_seo_conn() as conn:
            for (hour_bucket, domain, bot_name, bot_cat), (s2, s3, s4, s5, tot, ms_sum) in hourly_agg.items():
                avg_ms = (ms_sum / tot) if tot else 0.0
                conn.execute(
                    """
                    INSERT INTO bot_hourly_stats (
                        hour_bucket, domain, bot_name, bot_category,
                        status_2xx, status_3xx, status_4xx, status_5xx, total_hits, avg_resp_ms
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (hour_bucket, domain, bot_name) DO UPDATE SET
                        status_2xx = bot_hourly_stats.status_2xx + EXCLUDED.status_2xx,
                        status_3xx = bot_hourly_stats.status_3xx + EXCLUDED.status_3xx,
                        status_4xx = bot_hourly_stats.status_4xx + EXCLUDED.status_4xx,
                        status_5xx = bot_hourly_stats.status_5xx + EXCLUDED.status_5xx,
                        total_hits = bot_hourly_stats.total_hits + EXCLUDED.total_hits,
                        avg_resp_ms = (
                            (bot_hourly_stats.avg_resp_ms * bot_hourly_stats.total_hits) +
                            (EXCLUDED.avg_resp_ms * EXCLUDED.total_hits)
                        ) / GREATEST(bot_hourly_stats.total_hits + EXCLUDED.total_hits, 1)
                    """,
                    (hour_bucket, domain, bot_name, bot_cat, s2, s3, s4, s5, tot, avg_ms),
                )

            # 只保留每个 (day, domain, category) 下较高频的路径，限制写入量
            sorted_paths = sorted(path_agg.items(), key=lambda x: -x[1][0])[:400]
            for (day_bucket, domain, bot_cat, path), (hits, err_hits, last_seen) in sorted_paths:
                conn.execute(
                    """
                    INSERT INTO bot_top_paths (day_bucket, domain, bot_category, path, hits, error_hits, last_seen)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (day_bucket, domain, bot_category, path) DO UPDATE SET
                        hits = bot_top_paths.hits + EXCLUDED.hits,
                        error_hits = bot_top_paths.error_hits + EXCLUDED.error_hits,
                        last_seen = GREATEST(bot_top_paths.last_seen, EXCLUDED.last_seen)
                    """,
                    (day_bucket, domain, bot_cat, path, hits, err_hits, last_seen),
                )

            for sample in error_samples:
                conn.execute(
                    """
                    INSERT INTO bot_recent_errors (seen_at, domain, bot_name, bot_category, status_code, path, user_agent)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    sample,
                )

            for fp, inode, offset in new_offsets:
                conn.execute(
                    """
                    INSERT INTO log_parse_offsets (filepath, inode, byte_offset, updated_at)
                    VALUES (%s, %s, %s, NOW())
                    ON CONFLICT (filepath) DO UPDATE SET
                        inode = EXCLUDED.inode,
                        byte_offset = EXCLUDED.byte_offset,
                        updated_at = NOW()
                    """,
                    (fp, inode, offset),
                )

            # 滚动清理，严格控制表体积
            conn.execute("DELETE FROM bot_hourly_stats WHERE hour_bucket < NOW() - INTERVAL '90 days'")
            conn.execute("DELETE FROM bot_top_paths WHERE day_bucket < CURRENT_DATE - INTERVAL '30 days'")
            conn.execute(
                """
                DELETE FROM bot_recent_errors
                WHERE id NOT IN (SELECT id FROM bot_recent_errors ORDER BY seen_at DESC LIMIT 300)
                """
            )

    return {"scanned_files": len(targets), "bot_hits_added": total_bot_hits}
