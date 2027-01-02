import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Allow running unit tests on lightweight local setups where psycopg is only installed in Docker/CI
if "psycopg" not in sys.modules:
    try:
        import psycopg  # noqa: F401
    except ImportError:
        psycopg_mod = types.ModuleType("psycopg")
        psycopg_rows = types.ModuleType("psycopg.rows")
        psycopg_rows.dict_row = object()
        psycopg_mod.rows = psycopg_rows
        pool_mod = types.ModuleType("psycopg_pool")
        pool_mod.ConnectionPool = object
        sys.modules["psycopg"] = psycopg_mod
        sys.modules["psycopg.rows"] = psycopg_rows
        sys.modules["psycopg_pool"] = pool_mod

from fastapi import HTTPException  # noqa: E402

import auditor  # noqa: E402
import growth_service  # noqa: E402
import log_parser  # noqa: E402
import main as app_main  # noqa: E402
import umami_service  # noqa: E402


class TestCoreLogic(unittest.TestCase):
    def test_bot_classification_priority(self):
        self.assertEqual(log_parser.classify_bot("Mozilla/5.0 (compatible; OAI-SearchBot/1.0)"), ("OAI-SearchBot", "ai"))
        self.assertEqual(log_parser.classify_bot("Mozilla/5.0 (compatible; ClaudeBot/1.0)"), ("ClaudeBot", "ai"))
        self.assertEqual(log_parser.classify_bot("Mozilla/5.0 (compatible; Googlebot/2.1)"), ("Googlebot", "search_global"))
        self.assertEqual(log_parser.classify_bot("Mozilla/5.0 (compatible; Baiduspider/2.0)"), ("Baiduspider", "search_cn"))
        self.assertIsNone(log_parser.classify_bot("Mozilla/5.0 Chrome/131.0.0.0 Safari/537.36"))

    def test_tsv_log_parsing(self):
        line = (
            "2026-12-29T10:15:30+08:00\texample.com\t203.0.113.10\t200\tGET\t"
            "/guides/seo/?utm=1\t0.042\t-\tMozilla/5.0 (compatible; PerplexityBot/1.0)"
        )
        parsed = log_parser._parse_line(line, is_tsv=True, fallback_domain="unknown")
        self.assertIsNotNone(parsed)
        ts, domain, bot_name, bot_cat, status, path, resp_ms, _ = parsed
        self.assertEqual(domain, "example.com")
        self.assertEqual((bot_name, bot_cat), ("PerplexityBot", "ai"))
        self.assertEqual(status, 200)
        self.assertEqual(path, "/guides/seo/")
        self.assertAlmostEqual(resp_ms, 42.0, places=2)
        self.assertEqual(ts.hour, 10)

    def test_robots_ai_policy_parser(self):
        robots_allow = """
        User-agent: OAI-SearchBot
        User-agent: GPTBot
        User-agent: PerplexityBot
        Allow: /

        User-agent: ClaudeBot
        Disallow: /

        Sitemap: https://example.com/sitemap.xml
        """
        res = auditor._parse_robots_ai_policy(robots_allow)
        self.assertTrue(res["present"])
        self.assertTrue(res["has_sitemap_ref"])
        self.assertEqual(res["explicit_ai_allow"], 3)
        self.assertEqual(res["blocked_ai_bots"], ["ClaudeBot"])

    def test_sitemap_count_and_hreflang(self):
        xml = """
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
                xmlns:xhtml="http://www.w3.org/1999/xhtml">
          <url>
            <loc>https://example.com/</loc>
            <xhtml:link rel="alternate" hreflang="en" href="https://example.com/" />
          </url>
          <url><loc>https://example.com/zh/</loc></url>
        </urlset>
        """
        cnt, has_hreflang = auditor._extract_sitemap_count(xml)
        self.assertEqual(cnt, 2)
        self.assertTrue(has_hreflang)

    def test_referrer_classification(self):
        self.assertEqual(umami_service._classify_referrer("chatgpt.com"), ("ai", "ChatGPT"))
        self.assertEqual(umami_service._classify_referrer("www.google.com"), ("search_global", "Google"))
        self.assertEqual(umami_service._classify_referrer("www.baidu.com"), ("search_cn", "百度"))
        self.assertEqual(umami_service._classify_referrer(None)[0], "direct")

    def test_login_rate_limit_window(self):
        ip = "198.51.100.77"
        app_main._clear_login_failures(ip)
        t0 = 1000.0
        for i in range(app_main.LOGIN_RATE_MAX_FAILURES):
            app_main._check_login_rate_limit(ip, now=t0 + i)
            app_main._record_login_failure(ip, now=t0 + i)
        with self.assertRaises(HTTPException) as ctx:
            app_main._check_login_rate_limit(ip, now=t0 + 20)
        self.assertEqual(ctx.exception.status_code, 429)
        app_main._check_login_rate_limit(ip, now=t0 + app_main.LOGIN_RATE_WINDOW_SECONDS + 20)
        app_main._clear_login_failures(ip)

    def test_public_domain_ssrf_guard(self):
        for bad in ("localhost", "127.0.0.1", "169.254.169.254", "db.internal", "printer.local"):
            with self.assertRaises(HTTPException):
                app_main._validate_public_domain(bad)

        private_addr = [(2, 1, 6, "", ("10.0.0.5", 443))]
        with patch("main.socket.getaddrinfo", return_value=private_addr):
            with self.assertRaises(HTTPException):
                app_main._validate_public_domain("internal.example.com")

        public_addr = [(2, 1, 6, "", ("93.184.216.34", 443))]
        with patch("main.socket.getaddrinfo", return_value=public_addr):
            self.assertEqual(app_main._validate_public_domain("https://Example.com/path"), "example.com")

    def test_audit_alert_collection(self):
        sample = [
            {"domain": "ok.example.com", "site_type": "owned", "http_status": 200, "ssl_days_left": 60},
            {"domain": "down.example.com", "site_type": "owned", "http_status": 502, "ssl_days_left": 50},
            {"domain": "expiring.example.com", "site_type": "owned", "http_status": 200, "ssl_days_left": 10},
            {"domain": "bench.example.com", "site_type": "benchmark", "http_status": 403, "ssl_days_left": 5},
        ]
        alerts = auditor._collect_audit_alerts(sample)
        keys = [a["key"] for a in alerts]
        self.assertEqual(keys, ["down.example.com:http", "expiring.example.com:ssl"])
        auditor._trim_memory()

    def test_fetch_measures_header_ttfb_not_body_download(self):
        import asyncio

        class _SlowBodyResp:
            status_code = 200
            url = "https://example.com/"
            headers = {"content-type": "text/html"}
            text = "<html>ok</html>"

            async def aread(self):
                await asyncio.sleep(0.08)
                return b"<html>ok</html>"

        class _FakeStreamCtx:
            async def __aenter__(self):
                await asyncio.sleep(0.01)
                return _SlowBodyResp()

            async def __aexit__(self, exc_type, exc, tb):
                return False

        class _FakeClient:
            def stream(self, method, url, headers=None, follow_redirects=True):
                self.last = (method, url)
                return _FakeStreamCtx()

        resp, ttfb_ms, err = asyncio.run(auditor._fetch(_FakeClient(), "https://example.com/"))
        self.assertIsNone(err)
        self.assertEqual(resp.status_code, 200)
        # TTFB should capture header wait (~10ms), not the 80ms body download
        self.assertLess(ttfb_ms, 70)


    def test_bing_feed_normalization_and_domain_extraction(self):
        import search_console_service as sc

        feeds = sc._normalize_bing_feeds(
            [
                {
                    "Url": "https://tools.nghqqa.cn/sitemap.xml",
                    "Status": "Success",
                    "UrlCount": 41,
                    "LastCrawled": "/Date(1798526839000)/",
                },
                {"Url": ""},
            ]
        )
        self.assertEqual(len(feeds), 1)
        self.assertEqual(feeds[0]["path"], "https://tools.nghqqa.cn/sitemap.xml")
        self.assertEqual(feeds[0]["status"], "Success")
        self.assertEqual(feeds[0]["submitted"], 41)
        self.assertTrue(feeds[0]["last_crawled"].startswith("2026-"))
        self.assertEqual(
            sc._extract_domain_from_url("https://zpocket.nghqqa.cn/guide.html", fallback="www.nghqqa.cn"),
            "zpocket.nghqqa.cn",
        )

    def test_http_client_loggers_suppress_info_credential_leaks(self):
        import logging

        self.assertGreaterEqual(logging.getLogger("httpx").level, logging.WARNING)
        self.assertGreaterEqual(logging.getLogger("httpcore").level, logging.WARNING)

    def test_weekly_top_actions_ranking_and_diversity(self):
        owned_sites = [
            {"id": 1, "domain": "alpha.example.com", "http_status": 200, "ssl_days_left": 60, "overall_score": 100, "bot_hits": 45, "sitemap_urls": 20, "issues": []},
            {"id": 2, "domain": "beta.example.com", "http_status": 200, "ssl_days_left": 55, "overall_score": 96, "bot_hits": 30, "sitemap_urls": 15, "issues": []},
        ]
        sc_queries = [
            {"provider": "bing", "domain": "alpha.example.com", "query": "fast cli tool", "clicks": 0, "impressions": 49, "ctr": 0.0, "avg_position": 9.0},
            {"provider": "bing", "domain": "alpha.example.com", "query": "cli download", "clicks": 0, "impressions": 31, "ctr": 0.0, "avg_position": 7.2},
        ]
        sc_snapshots = [
            {"provider": "bing", "domain": "beta.example.com", "in_index": 0, "crawled_pages": 2, "crawl_errors": 1},
        ]
        bot_error_paths = [
            {"domain": "alpha.example.com", "path": "/wp-config.php", "error_hits": 9},
            {"domain": "alpha.example.com", "path": "/docs/old-page", "error_hits": 4},
        ]
        unmatched_vis = [
            {"domain": "beta.example.com", "query": "Beta CLI review", "intent_type": "brand", "engine": "ai_llm"},
        ]
        top3 = app_main._build_weekly_top_actions(owned_sites, sc_queries, sc_snapshots, bot_error_paths, unmatched_vis, limit=3)
        self.assertEqual(len(top3), 3)
        # Diverse action kinds across Top 3 and scanner path /wp-config.php filtered out
        kinds = [a["kind"] for a in top3]
        self.assertEqual(kinds, ["ctr_opportunity", "index_gap", "bot_error"])
        self.assertNotIn("wp-config.php", str(top3))
        for item in top3:
            self.assertTrue(item["title_en"] and item["title_zh"])
            self.assertTrue(item["detail_en"] and item["detail_zh"])

    def test_webhook_payload_formatting_and_weekly_digest_text(self):
        feishu = auditor.build_webhook_payload("https://open.feishu.cn/open-apis/bot/v2/hook/abc", "T", "hello")
        self.assertEqual(feishu, {"msg_type": "text", "content": {"text": "hello"}})
        wecom = auditor.build_webhook_payload("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc", "T", "hello")
        self.assertEqual(wecom, {"msgtype": "text", "text": {"content": "hello"}})
        long_zh = "企业微信周报内容" * 400
        wecom_long = auditor.build_webhook_payload("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc", "T", long_zh)
        self.assertLessEqual(len(wecom_long["text"]["content"].encode("utf-8")), 2000)
        self.assertTrue(wecom_long["text"]["content"].endswith("... (truncated)"))
        ding = auditor.build_webhook_payload("https://oapi.dingtalk.com/robot/send?access_token=xyz", "T", "hello")
        self.assertEqual(ding, {"msgtype": "text", "text": {"content": "hello"}})
        slack = auditor.build_webhook_payload("https://hooks.slack.com/services/a/b/c", "T", "hello", {"k": 1})
        self.assertEqual(slack["text"], "hello")
        self.assertEqual(slack["k"], 1)

        self.assertEqual(auditor.evaluate_webhook_response(200, '{"errcode":0,"errmsg":"ok"}')[0], True)
        self.assertEqual(auditor.evaluate_webhook_response(204, "")[0], True)
        ok_wc, msg_wc = auditor.evaluate_webhook_response(200, '{"errcode":93000,"errmsg":"invalid webhook url"}')
        self.assertFalse(ok_wc)
        self.assertIn("errcode=93000", msg_wc)
        ok_fs, msg_fs = auditor.evaluate_webhook_response(200, '{"code":19024,"msg":"Key Words Not Match"}')
        self.assertFalse(ok_fs)
        self.assertIn("code=19024", msg_fs)
        ok_http, _ = auditor.evaluate_webhook_response(500, "internal error")
        self.assertFalse(ok_http)

        masked = app_main._mask_webhook_url("https://open.feishu.cn/open-apis/bot/v2/hook/secret123456")
        self.assertNotIn("secret", masked)
        self.assertTrue(masked.endswith("123456"))

        overview_sample = {
            "kpis": {"avg_overall_score": 98.5, "owned_online": 8, "owned_total": 8, "visitors": 320, "bot_total_hits": 660, "bot_ai_hits": 210},
            "weekly_actions": [
                {
                    "priority": "P1",
                    "domain": "example.com",
                    "title_zh": "优化高曝光词",
                    "title_en": "Capture clicks",
                    "metric_zh": "50 曝光",
                    "metric_en": "50 imps",
                    "detail_zh": "优化标题",
                    "detail_en": "Sharpen title",
                }
            ],
        }
        zh_txt = app_main._format_weekly_digest_text(overview_sample, lang="zh")
        en_txt = app_main._format_weekly_digest_text(overview_sample, lang="en")
        self.assertIn("Top 3", zh_txt)
        self.assertIn("优化高曝光词", zh_txt)
        self.assertIn("Capture clicks", en_txt)

    def test_baidu_quota_remaining_parser(self):
        self.assertEqual(growth_service.parse_baidu_quota_remaining('{"remain":0,"success":10}', True), 0)
        self.assertEqual(growth_service.parse_baidu_quota_remaining('{"remain":95,"success":5}', True), 95)
        self.assertEqual(
            growth_service.parse_baidu_quota_remaining('{"error":400,"message":"over quota"}', False),
            0,
        )
        self.assertIsNone(growth_service.parse_baidu_quota_remaining("ReadTimeout", False))
        self.assertIsNone(growth_service.parse_baidu_quota_remaining("", False))

    def test_public_funnel_domain_rate_limit_and_formatting(self):
        import public_funnel

        self.assertEqual(public_funnel.normalize_public_domain("https://Example.COM/path?q=1", resolve_dns=False), "example.com")
        for bad in ("localhost", "127.0.0.1", "foo.internal", "not a domain"):
            with self.assertRaises(HTTPException):
                public_funnel.normalize_public_domain(bad, resolve_dns=False)

        bucket = {}
        public_funnel._check_rate_limit(bucket, "203.0.113.1", 60.0, 2, "limit", now=100.0)
        public_funnel._check_rate_limit(bucket, "203.0.113.1", 60.0, 2, "limit", now=110.0)
        with self.assertRaises(HTTPException) as ctx:
            public_funnel._check_rate_limit(bucket, "203.0.113.1", 60.0, 2, "limit", now=120.0)
        self.assertEqual(ctx.exception.status_code, 429)
        public_funnel._check_rate_limit(bucket, "203.0.113.1", 60.0, 2, "limit", now=170.0)

        sample_raw = {
            "domain": "demo.example.com",
            "http_status": 200,
            "final_url": "https://demo.example.com/",
            "ttfb_ms": 210,
            "ssl_days_left": 80,
            "overall_score": 62,
            "seo_score": 44,
            "geo_score": 18,
            "text_length": 400,
            "sitemap_urls": 5,
            "hreflang_count": 0,
            "has_robots": True,
            "has_sitemap": True,
            "has_llms": False,
            "has_llms_full": False,
            "supports_markdown": False,
            "checks": {
                "title": "Demo",
                "description": "",
                "canonical": "",
                "h1_list": [],
                "og_count": 0,
                "json_ld_types": [],
                "robots": {"explicit_ai_allow": 0, "blocked_ai_bots": ["GPTBot"]},
                "sitemap_has_hreflang": False,
            },
            "issues": [{"priority": "P0", "category": "geo", "title": "缺失 /llms.txt", "detail": "详情"}],
        }
        en_out = public_funnel.format_public_audit_response(sample_raw, lang="en", region_focus="global")
        self.assertEqual(en_out["recommended_tier"], "remediation")
        self.assertGreaterEqual(en_out["p0_count"], 3)
        self.assertTrue(any("llms.txt" in i["title"] for i in en_out["issues"]))
        zh_out = public_funnel.format_public_audit_response(sample_raw, lang="zh", region_focus="cn")
        self.assertTrue(any("缺失 /llms.txt" in i["title"] for i in zh_out["issues"]))


if __name__ == "__main__":
    unittest.main()
