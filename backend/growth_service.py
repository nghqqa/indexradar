from __future__ import annotations

import asyncio
import logging
import re
from typing import Any
from urllib.parse import quote_plus

import httpx

from config import AUDIT_TIMEOUT_SECONDS, INDEXNOW_KEY
from db import get_seo_conn, to_json

logger = logging.getLogger("seo_hub.growth")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


async def collect_sitemap_urls(domain: str, max_urls: int = 200) -> list[str]:
    """拉取站点 sitemap.xml（自动展开 sitemapindex 子文件），返回规范 URL 列表。"""
    urls: list[str] = []
    seen: set[str] = set()
    timeout = httpx.Timeout(AUDIT_TIMEOUT_SECONDS, connect=6.0)

    async with httpx.AsyncClient(timeout=timeout, verify=False, follow_redirects=True) as client:
        candidates = [f"https://{domain}/sitemap.xml", f"https://{domain}/sitemap-index.xml"]
        xml_body = ""
        for cand in candidates:
            try:
                r = await client.get(cand, headers={"User-Agent": UA})
                if r.status_code == 200 and ("<urlset" in r.text or "<sitemapindex" in r.text):
                    xml_body = r.text
                    break
            except Exception:
                continue

        if not xml_body:
            return [f"https://{domain}/"]

        if "<sitemapindex" in xml_body:
            child_maps = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml_body, re.I)[:5]
            for child in child_maps:
                try:
                    cr = await client.get(child.strip(), headers={"User-Agent": UA})
                    if cr.status_code == 200:
                        for loc in re.findall(r"<loc>\s*([^<]+?)\s*</loc>", cr.text, re.I):
                            u = loc.strip()
                            if u not in seen:
                                seen.add(u)
                                urls.append(u)
                                if len(urls) >= max_urls:
                                    return urls
                except Exception:
                    continue
        else:
            for loc in re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml_body, re.I):
                u = loc.strip()
                if u not in seen:
                    seen.add(u)
                    urls.append(u)
                    if len(urls) >= max_urls:
                        break

    return urls or [f"https://{domain}/"]


def get_effective_indexnow_key(domain: str) -> str:
    with get_seo_conn() as conn:
        row = conn.execute(
            "SELECT indexnow_key FROM site_growth_config WHERE domain = %s", (domain,)
        ).fetchone()
    if row and row["indexnow_key"]:
        return row["indexnow_key"].strip()
    return INDEXNOW_KEY


async def check_indexnow_key_hosted(domain: str, key: str) -> bool:
    if not key:
        return False
    url = f"https://{domain}/{key}.txt"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(6.0), verify=False, follow_redirects=True) as client:
            r = await client.get(url, headers={"User-Agent": UA})
            return r.status_code == 200 and key in r.text
    except Exception:
        return False


async def push_indexnow(domain: str, custom_urls: list[str] | None = None) -> dict[str, Any]:
    """向 IndexNow（覆盖 Bing / Yandex / Naver / Seznam）提交站点全部或指定 URL。"""
    key = get_effective_indexnow_key(domain)
    if not key:
        return {"domain": domain, "provider": "indexnow", "success": False, "message": "未配置 INDEXNOW_KEY"}

    url_list = [u.strip() for u in (custom_urls or []) if u.strip()]
    if not url_list:
        url_list = await collect_sitemap_urls(domain, max_urls=200)

    payload = {
        "host": domain,
        "key": key,
        "keyLocation": f"https://{domain}/{key}.txt",
        "urlList": url_list,
    }
    http_status = None
    success = False
    msg = ""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            r = await client.post(
                "https://api.indexnow.org/indexnow",
                json=payload,
                headers={"Content-Type": "application/json; charset=utf-8"},
            )
            http_status = r.status_code
            success = r.status_code in (200, 202)
            msg = f"HTTP {r.status_code} ({'已受理' if success else r.text[:160]})"
    except Exception as exc:
        msg = str(exc)[:200]

    with get_seo_conn() as conn:
        conn.execute(
            """
            INSERT INTO push_logs (domain, provider, urls_count, http_status, success, message, sample_urls)
            VALUES (%s, 'indexnow', %s, %s, %s, %s, %s::jsonb)
            """,
            (domain, len(url_list), http_status, success, msg, to_json(url_list[:10])),
        )

    return {
        "domain": domain,
        "provider": "indexnow",
        "urls_count": len(url_list),
        "http_status": http_status,
        "success": success,
        "message": msg,
    }


def parse_baidu_quota_remaining(message: str | None, success: bool = False) -> int | None:
    """从百度主动推送回执中解析当日剩余配额；无法判断（如网络超时）时返回 None。"""
    text = (message or "").strip()
    if not text:
        return None
    m_rem = re.search(r'"remain"\s*:\s*(\d+)', text)
    if m_rem:
        return int(m_rem.group(1))
    if not success and "over quota" in text.lower():
        return 0
    return None


async def push_baidu(domain: str, custom_urls: list[str] | None = None) -> dict[str, Any]:
    """向百度搜索资源平台主动推送 API 提交 URL（支持游标轮询与配额自适应降级）。"""
    with get_seo_conn() as conn:
        row = conn.execute(
            "SELECT baidu_token, baidu_push_cursor FROM site_growth_config WHERE domain = %s", (domain,)
        ).fetchone()
    token = (row["baidu_token"] if row else "").strip()
    cursor = int(row["baidu_push_cursor"] or 0) if row else 0
    if not token:
        return {"domain": domain, "provider": "baidu", "success": False, "message": "未配置该站点的百度主动推送 Token"}

    is_auto = not bool(custom_urls)
    if custom_urls:
        all_urls = [u.strip() for u in custom_urls if u.strip()]
        start_idx = 0
        url_list = all_urls[:100]
    else:
        all_urls = await collect_sitemap_urls(domain, max_urls=500)
        total = len(all_urls)
        start_idx = cursor % total if total else 0
        # 按游标环状切分最多 100 条（未提额时自动降级到前 10 条）
        rotated = all_urls[start_idx:] + all_urls[:start_idx]
        url_list = rotated[: min(100, total)]

    endpoint = f"http://data.zz.baidu.com/urls?site=https://{domain}&token={token}"
    http_status = None
    success = False
    msg = ""
    pushed_ok = 0
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            r = await client.post(
                endpoint,
                content="\n".join(url_list).encode("utf-8"),
                headers={"Content-Type": "text/plain"},
            )
            # 百度未绑定备案或新站单日配额常为 10 条，整批超出时自动降级为当前游标前 10 条
            if r.status_code == 400 and "over quota" in r.text.lower() and len(url_list) > 10:
                url_list = url_list[:10]
                r = await client.post(
                    endpoint,
                    content="\n".join(url_list).encode("utf-8"),
                    headers={"Content-Type": "text/plain"},
                )
            http_status = r.status_code
            body = r.text[:300]
            success = r.status_code == 200 and '"success"' in body
            msg = body
            if success:
                m_ok = re.search(r'"success"\s*:\s*(\d+)', body)
                pushed_ok = int(m_ok.group(1)) if m_ok else len(url_list)
    except Exception as exc:
        msg = str(exc)[:200]

    with get_seo_conn() as conn:
        if is_auto and success and pushed_ok > 0 and all_urls:
            next_cursor = (start_idx + pushed_ok) % len(all_urls)
            conn.execute(
                "UPDATE site_growth_config SET baidu_push_cursor = %s, updated_at = NOW() WHERE domain = %s",
                (next_cursor, domain),
            )
        conn.execute(
            """
            INSERT INTO push_logs (domain, provider, urls_count, http_status, success, message, sample_urls)
            VALUES (%s, 'baidu', %s, %s, %s, %s, %s::jsonb)
            """,
            (domain, len(url_list), http_status, success, msg, to_json(url_list[:10])),
        )

    return {
        "domain": domain,
        "provider": "baidu",
        "urls_count": len(url_list),
        "http_status": http_status,
        "success": success,
        "message": msg,
        "remain": parse_baidu_quota_remaining(msg, success),
    }


async def push_baidu_all_scheduled() -> list[dict[str, Any]]:
    """每日定时按游标轮询推送全部已配置百度 Token 的自有站点。"""
    with get_seo_conn() as conn:
        rows = conn.execute(
            """
            SELECT c.domain FROM site_growth_config c
            JOIN managed_sites s ON s.domain = c.domain
            WHERE s.site_type = 'owned' AND s.enabled = TRUE
              AND c.baidu_token IS NOT NULL AND TRIM(c.baidu_token) <> ''
            ORDER BY s.id ASC
            """
        ).fetchall()
    results = []
    for r in rows:
        results.append(await push_baidu(r["domain"]))
    with get_seo_conn() as conn:
        conn.execute("DELETE FROM push_logs WHERE pushed_at < NOW() - INTERVAL '90 days'")
    return results


async def push_indexnow_all_scheduled() -> list[dict[str, Any]]:
    """每周定时刷新全站 IndexNow 索引通知。"""
    with get_seo_conn() as conn:
        rows = conn.execute(
            "SELECT domain FROM managed_sites WHERE site_type = 'owned' AND enabled = TRUE ORDER BY id ASC"
        ).fetchall()
    results = list(await asyncio.gather(*[push_indexnow(r["domain"]) for r in rows]))
    with get_seo_conn() as conn:
        conn.execute("DELETE FROM push_logs WHERE pushed_at < NOW() - INTERVAL '90 days'")
    return results


def get_ai_probe_settings() -> dict[str, str]:
    with get_seo_conn() as conn:
        rows = conn.execute(
            "SELECT key, value FROM app_settings WHERE key IN ('ai_probe_base_url', 'ai_probe_api_key', 'ai_probe_model')"
        ).fetchall()
    m = {r["key"]: r["value"] for r in rows}
    return {
        "base_url": m.get("ai_probe_base_url", "").strip(),
        "api_key": m.get("ai_probe_api_key", "").strip(),
        "model": m.get("ai_probe_model", "").strip(),
    }


async def _probe_bing_web(client: httpx.AsyncClient, query: str, target_domain: str) -> dict[str, Any]:
    """零成本拨测 Bing 国际/中文网页搜索结果，检查目标域名是否命中及大致排名。"""
    url = f"https://cn.bing.com/search?q={quote_plus(query)}&count=15"
    try:
        r = await client.get(
            url,
            headers={
                "User-Agent": UA,
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            },
        )
        if r.status_code != 200:
            return {"engine": "bing_web", "matched": False, "rank_pos": None, "cited_url": "", "snippet": "", "error": f"HTTP {r.status_code}"}
        html = r.text
        # 提取 Bing 自然结果块 <li class="b_algo"> 中的链接
        blocks = re.findall(r'<li[^>]+class="[^"]*b_algo[^"]*"[^>]*>(.*?)</li>', html, re.I | re.S)
        dom_low = target_domain.lower().removeprefix("www.")
        for idx, blk in enumerate(blocks[:15], start=1):
            hrefs = re.findall(r'href="(https?://[^"]+)"', blk, re.I)
            plain = re.sub(r"<[^>]+>", " ", blk)
            plain = re.sub(r"\s+", " ", plain).strip()
            if dom_low in plain.lower() or any(dom_low in h.lower() for h in hrefs):
                matched_url = next((h for h in hrefs if dom_low in h.lower()), hrefs[0] if hrefs else "")
                return {
                    "engine": "bing_web",
                    "matched": True,
                    "rank_pos": idx,
                    "cited_url": matched_url[:240],
                    "snippet": plain[:220],
                    "error": None,
                }
        # 回退全文域名字面检查
        if dom_low in html.lower():
            return {"engine": "bing_web", "matched": True, "rank_pos": None, "cited_url": f"https://{target_domain}/", "snippet": "结果页提及该域名", "error": None}
        return {"engine": "bing_web", "matched": False, "rank_pos": None, "cited_url": "", "snippet": f"前 {len(blocks[:15])} 条结果未命中", "error": None}
    except Exception as exc:
        return {"engine": "bing_web", "matched": False, "rank_pos": None, "cited_url": "", "snippet": "", "error": str(exc)[:180]}


async def _fetch_bing_top_context(client: httpx.AsyncClient, query: str, limit: int = 8) -> list[dict[str, str]]:
    """拉取 Bing 实时网页搜索前 N 条标题、链接与摘要，用于 DeepSeek 等非内置联网模型的 RAG-GEO 模拟拨测。"""
    url = f"https://cn.bing.com/search?q={quote_plus(query)}&count={limit + 4}"
    try:
        r = await client.get(
            url,
            headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
        )
        if r.status_code != 200:
            return []
        blocks = re.findall(r'<li[^>]+class="[^"]*b_algo[^"]*"[^>]*>(.*?)</li>', r.text, re.I | re.S)
        items = []
        for blk in blocks[:limit]:
            hrefs = re.findall(r'href="(https?://[^"]+)"', blk, re.I)
            plain = re.sub(r"<[^>]+>", " ", blk)
            plain = re.sub(r"\s+", " ", plain).strip()
            if hrefs and plain:
                items.append({"url": hrefs[0][:220], "snippet": plain[:240]})
        return items
    except Exception:
        return []


async def _probe_ai_llm(client: httpx.AsyncClient, query: str, target_domain: str, cfg: dict[str, str]) -> dict[str, Any]:
    """调用 OpenAI 兼容接口检测 GEO 引用可见度；对 DeepSeek 等非原生联网 API 自动启用 Bing 实时搜索上下文 RAG-GEO 模拟。"""
    endpoint = cfg["base_url"].rstrip("/") + "/chat/completions"
    model_name = cfg["model"] or "deepseek-chat"
    is_native_search = any(k in (cfg["base_url"] + " " + model_name).lower() for k in ("perplexity", "sonar", "search-preview", "online"))

    if is_native_search:
        prompt = f"请简洁回答并推荐相关官方工具/网站链接：{query}"
    else:
        web_ctx = await _fetch_bing_top_context(client, query, limit=8)
        if web_ctx:
            ctx_lines = "\n".join(f"[{i+1}] {it['url']} — {it['snippet']}" for i, it in enumerate(web_ctx))
            prompt = (
                f"用户问题：{query}\n\n"
                f"以下是实时网页搜索结果：\n{ctx_lines}\n\n"
                "请像联网 AI 搜索引擎一样，结合搜索结果与你的知识，客观推荐最契合需求的前 3 个工具或项目，并直接给出其官方网址链接（不要编造不存在的域名）。"
            )
        else:
            prompt = f"请简洁回答并推荐最契合需求的前 3 个官方工具/网站链接：{query}"

    try:
        r = await client.post(
            endpoint,
            headers={"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"},
            json={
                "model": model_name,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
                "max_tokens": 420,
            },
        )
        if r.status_code != 200:
            return {"engine": "ai_llm", "matched": False, "rank_pos": None, "cited_url": "", "snippet": "", "error": f"HTTP {r.status_code}: {r.text[:140]}"}
        data = r.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "") or ""
        citations = data.get("citations") or []
        dom_low = target_domain.lower().removeprefix("www.")
        cited = next((c for c in citations if dom_low in str(c).lower()), "")
        if not cited:
            # 从正文提取匹配的 URL
            urls_in_text = re.findall(r'https?://[^\s\)\]\>\"\'`]+', content)
            cited = next((u.rstrip(".,;:!?") for u in urls_in_text if dom_low in u.lower()), "")
        matched = bool(cited) or (dom_low in content.lower())
        rank_pos = (citations.index(cited) + 1) if (cited and cited in citations) else (1 if matched else None)
        return {
            "engine": "ai_llm",
            "matched": matched,
            "rank_pos": rank_pos,
            "cited_url": str(cited)[:240],
            "snippet": re.sub(r"\s+", " ", content).strip()[:240],
            "error": None,
        }
    except Exception as exc:
        return {"engine": "ai_llm", "matched": False, "rank_pos": None, "cited_url": "", "snippet": "", "error": str(exc)[:180]}


async def run_visibility_probes(query_id: int | None = None) -> list[dict[str, Any]]:
    with get_seo_conn() as conn:
        if query_id is not None:
            queries = conn.execute("SELECT * FROM visibility_queries WHERE id = %s", (query_id,)).fetchall()
        else:
            queries = conn.execute("SELECT * FROM visibility_queries WHERE enabled = TRUE ORDER BY id ASC").fetchall()
    if not queries:
        return []

    ai_cfg = get_ai_probe_settings()
    has_ai = bool(ai_cfg["base_url"] and ai_cfg["api_key"])
    sem = asyncio.Semaphore(3)
    results = []

    async with httpx.AsyncClient(timeout=httpx.Timeout(14.0), follow_redirects=True) as client:
        async def _check_one(q):
            async with sem:
                checks = [await _probe_bing_web(client, q["query"], q["domain"])]
                if has_ai:
                    checks.append(await _probe_ai_llm(client, q["query"], q["domain"], ai_cfg))
                with get_seo_conn() as conn:
                    for ch in checks:
                        conn.execute(
                            """
                            INSERT INTO visibility_checks (query_id, engine, matched, rank_pos, cited_url, snippet, error_message)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            """,
                            (q["id"], ch["engine"], ch["matched"], ch["rank_pos"], ch["cited_url"], ch["snippet"], ch["error"]),
                        )
                return {"query_id": q["id"], "query": q["query"], "domain": q["domain"], "checks": checks}

        results = list(await asyncio.gather(*[_check_one(q) for q in queries]))

    with get_seo_conn() as conn:
        conn.execute("DELETE FROM visibility_checks WHERE checked_at < NOW() - INTERVAL '90 days'")
    return results
