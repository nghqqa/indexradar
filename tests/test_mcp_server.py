import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import mcp_server  # noqa: E402


SAMPLE_HTML = (
    '<html lang="en"><head>'
    "<title>Example Product — Technical SEO & GEO Observatory</title>"
    '<meta name="description" content="A clear, factual meta description of Example Product with enough length for search engines and AI previews.">'
    '<link rel="canonical" href="https://example.com/">'
    '<link rel="alternate" hreflang="en" href="https://example.com/">'
    '<link rel="alternate" hreflang="zh-CN" href="https://example.com/zh/">'
    '<link rel="alternate" hreflang="x-default" href="https://example.com/">'
    '<meta property="og:type" content="website">'
    '<meta property="og:title" content="Example Product">'
    '<meta property="og:description" content="Example summary for social cards.">'
    '<meta property="og:url" content="https://example.com/">'
    '<meta property="og:image" content="https://example.com/og.png">'
    '<meta name="twitter:card" content="summary_large_image">'
    '<script type="application/ld+json">'
    '{"@context":"https://schema.org","@graph":['
    '{"@type":"Organization","name":"Example"},'
    '{"@type":"SoftwareApplication","name":"Example"}'
    "]}</script>"
    "</head><body>"
    "<h1>Example Product</h1>"
    + ("<p>" + "Structured SSR content about technical SEO and AI answer engine readiness. " * 25 + "</p>")
    + "</body></html>"
)

SAMPLE_ROBOTS = """User-agent: *
Allow: /
User-agent: OAI-SearchBot
Allow: /
User-agent: GPTBot
Allow: /
User-agent: PerplexityBot
Allow: /
User-agent: ClaudeBot
Allow: /
User-agent: Claude-SearchBot
Allow: /
User-agent: Google-Extended
Allow: /
Sitemap: https://example.com/sitemap.xml
"""

SAMPLE_SITEMAP = (
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    + "".join(f"<url><loc>https://example.com/p{i}/</loc></url>" for i in range(12))
    + "</urlset>"
)

SAMPLE_LLMS = (
    "# Example Product\n\n"
    "> Factual summary of Example Product for AI search engines, answer engines, and coding agents.\n\n"
    "- [Home](https://example.com/)\n"
)
SAMPLE_LLMS_FULL = "# Example Product Full Spec\n\n" + ("Detailed factual specification and FAQ. " * 6)


def _fake_audit_result(domain: str, overall: int, seo: int, geo: int, ttfb: int = 120, issues=None):
    return {
        "url": f"https://{domain}/",
        "domain": domain,
        "checked_at": "2026-12-30T00:00:00+00:00",
        "region_focus": "global",
        "http_status": 200,
        "final_url": f"https://{domain}/",
        "ttfb_ms": ttfb,
        "ssl_days_left": 75,
        "ssl_issuer": "Let's Encrypt",
        "ssl_error": None,
        "overall_score": overall,
        "seo_score": seo,
        "geo_score": geo,
        "text_length": 2400,
        "sitemap_urls": 24,
        "hreflang_count": 3,
        "has_robots": True,
        "has_sitemap": True,
        "has_llms": overall >= 80,
        "has_llms_full": overall >= 90,
        "supports_markdown": overall >= 95,
        "checks": {
            "robots": {
                "explicit_ai_allow": 6,
                "blocked_ai_bots": [] if overall >= 80 else ["GPTBot"],
            }
        },
        "breakdown": [
            {"id": 1, "category": "SEO", "check": "Title & Meta Description", "score": 10, "max": 10, "status": "Pass", "finding": "OK"}
        ],
        "issues": issues if issues is not None else [],
        "error_message": None,
    }


class TestIndexRadarMcpProtocol(unittest.TestCase):
    def test_initialize_and_protocol_negotiation(self):
        for ver in ("2025-06-18", "2025-03-26", "2024-11-05"):
            resp = mcp_server.handle({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": ver},
            })
            self.assertIsNotNone(resp)
            result = resp["result"]
            self.assertEqual(result["protocolVersion"], ver)
            self.assertEqual(result["serverInfo"]["name"], "indexradar")
            self.assertIn("seo_geo_audit", result["instructions"])
            self.assertIn("seo_bot_log_summary", result["instructions"])

        fallback = mcp_server.handle({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "initialize",
            "params": {"protocolVersion": "2099-01-01"},
        })
        self.assertEqual(fallback["result"]["protocolVersion"], "2025-06-18")

        default_resp = mcp_server.handle({"jsonrpc": "2.0", "id": 12, "method": "initialize", "params": {}})
        self.assertEqual(default_resp["result"]["protocolVersion"], mcp_server.PROTO)

    def test_import_does_not_load_backend_config(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO_ROOT / "backend")
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, mcp_server; "
                "assert 'config' not in sys.modules, 'config leaked'; "
                "assert 'backend.config' not in sys.modules, 'backend.config leaked'; "
                "print('OK')",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(proc.stdout.strip(), "OK")
        self.assertEqual(mcp_server.KEY_AI_BOTS, mcp_server.audit_site.KEY_AI_BOTS)

    def test_tools_list_schemas_and_annotations(self):
        resp = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = resp["result"]["tools"]
        names = [t["name"] for t in tools]
        self.assertEqual(
            names,
            [
                "seo_geo_audit",
                "seo_geo_compare",
                "seo_inspect_asset",
                "seo_crawl_sitemap_sample",
                "seo_audit_local_repo",
                "seo_generate_fix_plan",
                "seo_bot_log_summary",
            ],
        )
        for tool in tools:
            schema = tool["inputSchema"]
            self.assertEqual(schema.get("type"), "object")
            self.assertIs(schema.get("additionalProperties"), False)
            ann = tool.get("annotations", {})
            self.assertIs(ann.get("readOnlyHint"), True)
            self.assertIs(ann.get("destructiveHint"), False)
            self.assertIs(ann.get("idempotentHint"), True)

    def test_ping_notifications_and_malformed_frames(self):
        self.assertEqual(mcp_server.handle({"jsonrpc": "2.0", "id": 3, "method": "ping"})["result"], {})
        self.assertIsNone(mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertIsNone(mcp_server.handle([1, 2, 3]))
        self.assertIsNone(mcp_server.handle("bad-frame"))
        err = mcp_server.handle({"jsonrpc": "2.0", "id": 4, "method": "unknown/method"})
        self.assertEqual(err["error"]["code"], -32601)

    def test_unknown_tool_returns_is_error(self):
        resp = mcp_server.handle({
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "no_such_tool", "arguments": {}},
        })
        self.assertTrue(resp["result"]["isError"])
        self.assertIn("Unknown tool", resp["result"]["content"][0]["text"])

    def test_additional_properties_and_non_object_arguments_rejected(self):
        unknown_arg = mcp_server.handle({
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "seo_geo_audit", "arguments": {"url": "https://example.com", "bogus": 123}},
        })
        self.assertTrue(unknown_arg["result"]["isError"])
        self.assertIn("Unknown argument", unknown_arg["result"]["content"][0]["text"])

        for bad_args in ([], "not-an-object", 123, False):
            resp = mcp_server.handle({
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "seo_geo_audit", "arguments": bad_args},
            })
            self.assertTrue(resp["result"]["isError"], msg=f"Should reject arguments={bad_args!r}")
            self.assertIn("JSON object", resp["result"]["content"][0]["text"])

    def test_main_returns_parse_error_for_invalid_json(self):
        fake_stdin = io.StringIO("{not-valid-json\n")
        fake_stdout = io.StringIO()
        with patch.object(sys, "stdin", fake_stdin), patch.object(sys, "stdout", fake_stdout):
            code = mcp_server.main([])
        self.assertEqual(code, 0)
        payload = json.loads(fake_stdout.getvalue().strip())
        self.assertEqual(payload["jsonrpc"], "2.0")
        self.assertIsNone(payload["id"])
        self.assertEqual(payload["error"]["code"], -32700)

    def test_max_output_truncation_keeps_json_valid_and_marks_markdown(self):
        huge_issues = [
            {
                "priority": "P1",
                "category": "seo",
                "title": f"Issue {i}",
                "detail": "X" * 200,
            }
            for i in range(40)
        ]
        big_result = _fake_audit_result("example.com", 55, 30, 25, issues=huge_issues)
        with patch.object(mcp_server.audit_site, "audit_url", return_value=big_result), \
             patch.object(mcp_server, "MAX_TOOL_OUTPUT_CHARS", 1200):
            resp = mcp_server.handle({
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {"name": "seo_geo_audit", "arguments": {"url": "https://example.com", "format": "json"}},
            })
            self.assertFalse(resp["result"]["isError"])
            text = resp["result"]["content"][0]["text"]
            self.assertLessEqual(len(text), 1200)
            parsed = json.loads(text)
            self.assertIs(parsed.get("_truncated"), True)

        long_md = "\n".join(f"- line {i}: " + ("A" * 50) for i in range(60))
        with patch.object(mcp_server, "MAX_TOOL_OUTPUT_CHARS", 500):
            truncated_md = mcp_server._truncate_tool_output(long_md, expect_json=False)
            self.assertLessEqual(len(truncated_md), 500)
            self.assertIn("*(output truncated at 500 chars)*", truncated_md)


class TestIndexRadarMcpTools(unittest.TestCase):
    @patch.object(mcp_server.audit_site, "audit_url")
    def test_seo_geo_audit_markdown_and_json(self, mock_audit):
        mock_audit.return_value = _fake_audit_result("example.com", 96, 48, 48)
        md = mcp_server.dispatch("seo_geo_audit", {"url": "https://example.com"})
        self.assertIn("96/100", md)
        self.assertIn("example.com", md)

        raw_json = mcp_server.dispatch("seo_geo_audit", {"url": "https://example.com", "format": "json"})
        parsed = json.loads(raw_json)
        self.assertEqual(parsed["overall_score"], 96)

    @patch.object(mcp_server.audit_site, "audit_url")
    def test_seo_geo_compare_concurrent_dedup_error_and_none_ttfb(self, mock_audit):
        barrier = threading.Barrier(2, timeout=3.0)

        def _fake_by_url(url: str, **kwargs):
            barrier.wait()
            if "a.example.com" in url:
                return _fake_audit_result("a.example.com", 98, 48, 50, ttfb=80)
            return _fake_audit_result(
                "b.example.com",
                72,
                40,
                32,
                ttfb=650,
                issues=[{"priority": "P0", "category": "geo", "title": "Missing /llms.txt", "detail": "Add llms.txt"}],
            )

        mock_audit.side_effect = _fake_by_url
        out = mcp_server.dispatch(
            "seo_geo_compare",
            {"urls": ["https://a.example.com", "https://a.example.com/", "https://b.example.com"]},
        )
        self.assertEqual(mock_audit.call_count, 2)
        self.assertIn("Benchmark Leader: `a.example.com` (98/100)", out)
        self.assertIn("Missing /llms.txt", out)

        with self.assertRaises(ValueError):
            mcp_server.dispatch("seo_geo_compare", {"urls": ["https://example.com", "https://example.com/"]})

        # Single-site exception tolerance + http_status=None / ttfb_ms=None sorting
        def _fake_with_failure(url: str, **kwargs):
            if "fail.example.com" in url:
                raise RuntimeError("boom timeout")
            if "ok-zero.example.com" in url:
                res = _fake_audit_result("ok-zero.example.com", 0, 0, 0, ttfb=None)
                res["http_status"] = 500
                return res
            return _fake_audit_result("good.example.com", 90, 45, 45, ttfb=110)

        mock_audit.side_effect = _fake_with_failure
        out2 = mcp_server.dispatch(
            "seo_geo_compare",
            {"urls": ["https://fail.example.com", "https://ok-zero.example.com", "https://good.example.com"]},
        )
        self.assertIn("`good.example.com`", out2)
        self.assertIn("`fail.example.com`", out2)
        self.assertIn("`ERR` / n/a", out2)
        # Same score 0: successful HTTP response ranks before http_status=None
        self.assertLess(out2.index("| `ok-zero.example.com` |"), out2.index("| `fail.example.com` |"))

    @patch.object(mcp_server.audit_site, "fetch_url")
    def test_seo_inspect_asset_robots_sitemap_markdown_and_fence(self, mock_fetch):
        mock_fetch.return_value = {
            "status": 200,
            "url": "https://example.com/robots.txt",
            "ms": 42,
            "headers": {"content-type": "text/plain"},
            "text": SAMPLE_ROBOTS,
            "error": None,
        }
        out = mcp_server.dispatch("seo_inspect_asset", {"url": "https://example.com/zh/", "asset": "robots.txt"})
        self.assertEqual(mock_fetch.call_args.args[0], "https://example.com/robots.txt")
        self.assertIn("explicit AI allows=6", out)
        self.assertIn("blocked AI bots=none", out)
        self.assertIn("declares sitemap=yes", out)

        mock_fetch.return_value = {
            "status": 200,
            "url": "https://example.com/sitemap.xml",
            "ms": 50,
            "headers": {"content-type": "application/xml"},
            "text": SAMPLE_SITEMAP,
            "error": None,
        }
        sm = mcp_server.dispatch("seo_inspect_asset", {"url": "https://example.com", "asset": "sitemap.xml"})
        self.assertIn("12 URLs", sm)
        self.assertIn("https://example.com/p0/", sm)

        # Subpath preserved for markdown negotiation + dynamic fence for embedded backticks
        mock_fetch.return_value = {
            "status": 200,
            "url": "https://example.com/zh/",
            "ms": 30,
            "headers": {"content-type": "text/markdown; charset=utf-8"},
            "text": "# Guide\n\n```bash\necho hello\n```\n",
            "error": None,
        }
        md_out = mcp_server.dispatch("seo_inspect_asset", {"url": "https://example.com/zh/", "asset": "markdown"})
        self.assertEqual(mock_fetch.call_args.args[0], "https://example.com/zh/")
        self.assertIn("Markdown Negotiation Supported:** yes", md_out)
        self.assertIn("````text", md_out)
        self.assertIn("```bash", md_out)

    @patch.object(mcp_server.audit_site, "fetch_url")
    @patch.object(mcp_server.audit_site, "_check_ssl_cert", return_value=(90, "TestCA", None))
    def test_audit_url_preserves_subpath_and_fetches_root_assets(self, _mock_ssl, mock_fetch):
        requested_urls: list[str] = []

        def _fake_fetch(url: str, allowed_host: str, timeout: float = 10.0, extra_headers=None):
            requested_urls.append(url)
            if extra_headers and "text/markdown" in extra_headers.get("Accept", ""):
                return {"status": 200, "url": url, "ms": 20, "headers": {"content-type": "text/markdown"}, "text": "# zh", "error": None}
            if url.endswith("/robots.txt"):
                return {"status": 200, "url": url, "ms": 20, "headers": {"content-type": "text/plain"}, "text": SAMPLE_ROBOTS, "error": None}
            if url.endswith("/sitemap.xml"):
                return {"status": 200, "url": url, "ms": 20, "headers": {"content-type": "application/xml"}, "text": SAMPLE_SITEMAP, "error": None}
            if url.endswith("/llms.txt"):
                return {"status": 200, "url": url, "ms": 20, "headers": {"content-type": "text/markdown"}, "text": SAMPLE_LLMS, "error": None}
            if url.endswith("/llms-full.txt"):
                return {"status": 200, "url": url, "ms": 20, "headers": {"content-type": "text/markdown"}, "text": SAMPLE_LLMS_FULL, "error": None}
            return {"status": 200, "url": url, "ms": 30, "headers": {"content-type": "text/html"}, "text": SAMPLE_HTML, "error": None}

        mock_fetch.side_effect = _fake_fetch
        with patch.object(
            mcp_server.audit_site.socket,
            "getaddrinfo",
            return_value=[(2, 1, 6, "", ("93.184.216.34", 443))],
        ):
            result = mcp_server.audit_site.audit_url("https://example.com/zh/?ref=test#section")
        self.assertEqual(result["url"], "https://example.com/zh/?ref=test")
        self.assertIn("https://example.com/zh/?ref=test", requested_urls)
        self.assertIn("https://example.com/robots.txt", requested_urls)
        self.assertIn("https://example.com/sitemap.xml", requested_urls)
        self.assertIn("https://example.com/llms.txt", requested_urls)
        self.assertIn("https://example.com/llms-full.txt", requested_urls)

    def test_ssrf_blocking_and_opt_in_override(self):
        blocked_urls = [
            "http://127.0.0.1/",
            "http://localhost:8080/",
            "http://sub.localhost/",
            "http://router.local/",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/",
            "http://[::ffff:127.0.0.1]/",
            "http://10.0.0.1/",
            "http://172.16.0.5/",
            "http://192.168.1.10/",
            "http://0.0.0.0/",
        ]
        with patch.dict(os.environ, {"INDEXRADAR_ALLOW_PRIVATE_NET": ""}, clear=False):
            for bad in blocked_urls:
                with self.assertRaises(ValueError, msg=f"SSRF should block {bad}"):
                    mcp_server.audit_site.validate_target_url(bad)

            # DNS resolution pointing to private IP must also be blocked
            fake_addrinfo = [(2, 1, 6, "", ("169.254.169.254", 0))]
            with patch.object(mcp_server.audit_site.socket, "getaddrinfo", return_value=fake_addrinfo):
                with self.assertRaises(ValueError):
                    mcp_server.audit_site._assert_public_host("metadata.example.com", 80, resolve_dns=True)

        with patch.dict(os.environ, {"INDEXRADAR_ALLOW_PRIVATE_NET": "1"}, clear=False):
            scheme, host, origin, port = mcp_server.audit_site.validate_target_url("http://127.0.0.1:8080/health")
            self.assertEqual((scheme, host, origin, port), ("http", "127.0.0.1", "http://127.0.0.1:8080", 8080))

        # Fake-IP (198.18.0.0/15) gives proxy-specific message and can be opted in without allowing 127.0.0.1
        with patch.dict(
            os.environ,
            {"INDEXRADAR_ALLOW_PRIVATE_NET": "", "INDEXRADAR_ALLOW_FAKE_IP": ""},
            clear=False,
        ):
            fake_ip_info = [(2, 1, 6, "", ("198.18.2.209", 443))]
            with patch.object(mcp_server.audit_site.socket, "getaddrinfo", return_value=fake_ip_info):
                with self.assertRaises(ValueError) as ctx:
                    mcp_server.audit_site._assert_public_host("www.example.com", 443, resolve_dns=True)
            self.assertIn("INDEXRADAR_ALLOW_FAKE_IP=1", str(ctx.exception))
            self.assertIn("198.18.0.0/15", str(ctx.exception))

        with patch.dict(
            os.environ,
            {"INDEXRADAR_ALLOW_PRIVATE_NET": "", "INDEXRADAR_ALLOW_FAKE_IP": "1"},
            clear=False,
        ):
            fake_ip_info = [(2, 1, 6, "", ("198.18.2.209", 443))]
            with patch.object(mcp_server.audit_site.socket, "getaddrinfo", return_value=fake_ip_info):
                mcp_server.audit_site._assert_public_host("www.example.com", 443, resolve_dns=True)
            # Loopback and metadata remain blocked even when Fake-IP is allowed
            with self.assertRaises(ValueError):
                mcp_server.audit_site.validate_target_url("http://127.0.0.1/")
            with self.assertRaises(ValueError):
                mcp_server.audit_site.validate_target_url("http://169.254.169.254/")

        # http:// and https:// both consistently raise ValueError when DNS resolves to a private IP
        with patch.dict(
            os.environ,
            {"INDEXRADAR_ALLOW_PRIVATE_NET": "", "INDEXRADAR_ALLOW_FAKE_IP": ""},
            clear=False,
        ):
            priv_info = [(2, 1, 6, "", ("10.0.0.5", 80))]
            with patch.object(mcp_server.audit_site.socket, "getaddrinfo", return_value=priv_info):
                with self.assertRaises(ValueError):
                    mcp_server.audit_site.fetch_url("http://internal.example.com/", "internal.example.com")
                with self.assertRaises(ValueError):
                    mcp_server.audit_site.audit_url("http://internal.example.com/")
                with self.assertRaises(ValueError):
                    mcp_server.audit_site.audit_url("https://internal.example.com/")

    def test_seo_audit_local_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pub = root / "public"
            pub.mkdir()
            (pub / "index.html").write_text(SAMPLE_HTML, encoding="utf-8")
            (pub / "robots.txt").write_text(SAMPLE_ROBOTS, encoding="utf-8")
            (pub / "sitemap.xml").write_text(SAMPLE_SITEMAP, encoding="utf-8")
            (pub / "llms.txt").write_text(SAMPLE_LLMS, encoding="utf-8")
            (pub / "llms-full.txt").write_text(SAMPLE_LLMS_FULL, encoding="utf-8")

            report = mcp_server.dispatch("seo_audit_local_repo", {"path": str(root), "domain": "example.com"})
            self.assertIn("Offline Local Repo Audit", report)
            self.assertIn("Offline Score Caveats", report)
            self.assertIn("public/index.html", report)
            self.assertIn("96/100", report)

        # Primary dir (dist/) assets take priority over public/ fallback
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist = root / "dist"
            pub = root / "public"
            dist.mkdir()
            pub.mkdir()
            (dist / "index.html").write_text(SAMPLE_HTML, encoding="utf-8")
            (dist / "robots.txt").write_text(SAMPLE_ROBOTS, encoding="utf-8")
            (pub / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
            (pub / "llms.txt").write_text(SAMPLE_LLMS, encoding="utf-8")
            report = mcp_server.dispatch("seo_audit_local_repo", {"path": str(root), "domain": "example.com"})
            self.assertIn("robots.txt=dist/robots.txt", report)
            self.assertIn("llms.txt=public/llms.txt", report)

    def test_seo_bot_log_summary_tsv_and_combined(self):
        sample_log = "\n".join([
            "2026-12-30T08:00:01+08:00\texample.com\t198.51.100.1\t200\tGET\t/\t0.012\t-\tMozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
            "2026-12-30T08:01:02+08:00\texample.com\t198.51.100.2\t200\tGET\t/llms.txt\t0.008\t-\tMozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.4; +https://openai.com/gptbot)",
            "2026-12-30T08:02:03+08:00\texample.com\t198.51.100.3\t404\tGET\t/missing-page\t0.005\t-\tMozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",
            '198.51.100.4 - - [30/Dec/2026:08:03:04 +0800] "GET / HTTP/1.1" 400 385 "-" "Mozilla/5.0 (compatible; Baiduspider/2.0; +http://www.baidu.com/search/spider.html)"',
            '198.51.100.6 - - [30/Dec/2026:08:03:10 +0800] "GET /cached HTTP/1.1" 304 - "-" "Mozilla/5.0 (compatible; Bingbot/2.0)\tExtra"',
            '198.51.100.5 - - [30/Dec/2026:08:04:05 +0800] "GET / HTTP/1.1" 200 1234 "-" "Mozilla/5.0 Chrome/131.0.0.0"',
        ]) + "\n"

        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "access.log"
            log_file.write_text(sample_log, encoding="utf-8")
            summary = mcp_server.dispatch("seo_bot_log_summary", {"log_path": str(log_file)})
            self.assertIn("Total Bot Hits:** **5**", summary)
            self.assertIn("AI Bots: **2**", summary)
            self.assertIn("Global Search: **2**", summary)
            self.assertIn("CN Search: **1**", summary)
            self.assertIn("Total 4xx/5xx Crawler Errors:** **2**", summary)
            self.assertIn("ClaudeBot", summary)
            self.assertIn("Bingbot", summary)
            self.assertIn("/missing-page", summary)
            self.assertIn("Baiduspider", summary)

    @patch.object(mcp_server.audit_site, "crawl_sitemap_sample")
    def test_seo_crawl_sitemap_sample_markdown_and_json(self, mock_sample):
        mock_sample.return_value = {
            "domain": "example.com",
            "sitemap_url": "https://example.com/sitemap.xml",
            "sitemap_status": 200,
            "total_sitemap_urls": 12,
            "sampled_count": 2,
            "ok_count": 2,
            "error_count": 0,
            "duplicate_titles": [],
            "duplicate_descriptions": [],
            "missing_canonical_count": 0,
            "missing_h1_count": 0,
            "thin_pages_count": 0,
            "issues": [],
            "pages": [
                {"url": "https://example.com/", "status": 200, "ttfb_ms": 20, "title": "Home", "canonical_ok": True, "h1_count": 1, "text_length": 1200, "error": None},
                {"url": "https://example.com/docs", "status": 200, "ttfb_ms": 25, "title": "Docs", "canonical_ok": True, "h1_count": 1, "text_length": 900, "error": None},
            ],
        }
        md = mcp_server.dispatch("seo_crawl_sitemap_sample", {"url": "https://example.com", "sample_pages": 5})
        self.assertIn("Sitemap Inner-Page Sample Audit: `example.com`", md)
        self.assertIn("2/2", md)
        raw = mcp_server.dispatch("seo_crawl_sitemap_sample", {"url": "https://example.com", "format": "json"})
        parsed = json.loads(raw)
        self.assertEqual(parsed["sampled_count"], 2)

    def test_seo_generate_fix_plan_static_and_nextjs_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1) Minimal static HTML missing robots, sitemap, llms, canonical, JSON-LD
            (root / "index.html").write_text("<html><head><title>Acme</title></head><body><p>Hello</p></body></html>", encoding="utf-8")
            plan = mcp_server.dispatch("seo_generate_fix_plan", {"path": str(root), "domain": "acme.dev"})
            self.assertIn("Static HTML / Nginx", plan)
            self.assertIn("OAI-SearchBot", plan)
            self.assertIn("https://acme.dev/sitemap.xml", plan)
            self.assertIn("llms.txt", plan)
            self.assertIn("application/ld+json", plan)
            self.assertIn("Read-only plan", plan)

        with tempfile.TemporaryDirectory() as tmp_next:
            nroot = Path(tmp_next)
            # 2) Next.js App Router source repo without built index.html
            (nroot / "package.json").write_text(json.dumps({"dependencies": {"next": "15.0.0"}}), encoding="utf-8")
            (nroot / "app").mkdir()
            plan_next = mcp_server.dispatch(
                "seo_generate_fix_plan",
                {"path": str(nroot), "domain": "nextdemo.io", "site_name": "NextDemo"},
            )
            self.assertIn("Next.js (App Router)", plan_next)
            self.assertIn("public/robots.txt", plan_next)
            self.assertIn("app/layout.tsx", plan_next)
            self.assertIn("app/sitemap.ts", plan_next)
            self.assertIn("# NextDemo", plan_next)


if __name__ == "__main__":
    unittest.main()
