import json
import sys
import tempfile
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
    def test_initialize_and_server_instructions(self):
        resp = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertIsNotNone(resp)
        result = resp["result"]
        self.assertEqual(result["protocolVersion"], mcp_server.PROTO)
        self.assertEqual(result["serverInfo"]["name"], "indexradar")
        self.assertIn("seo_geo_audit", result["instructions"])
        self.assertIn("seo_bot_log_summary", result["instructions"])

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
                "seo_audit_local_repo",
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
    def test_seo_geo_compare(self, mock_audit):
        mock_audit.side_effect = [
            _fake_audit_result("a.example.com", 98, 48, 50, ttfb=80),
            _fake_audit_result(
                "b.example.com",
                72,
                40,
                32,
                ttfb=650,
                issues=[{"priority": "P0", "category": "geo", "title": "Missing /llms.txt", "detail": "Add llms.txt"}],
            ),
        ]
        out = mcp_server.dispatch("seo_geo_compare", {"urls": ["https://a.example.com", "https://b.example.com"]})
        self.assertIn("Benchmark Leader: `a.example.com` (98/100)", out)
        self.assertIn("Missing /llms.txt", out)

    @patch.object(mcp_server.audit_site, "fetch_url")
    def test_seo_inspect_asset_robots_and_sitemap(self, mock_fetch):
        mock_fetch.return_value = {
            "status": 200,
            "url": "https://example.com/robots.txt",
            "ms": 42,
            "headers": {"content-type": "text/plain"},
            "text": SAMPLE_ROBOTS,
            "error": None,
        }
        out = mcp_server.dispatch("seo_inspect_asset", {"url": "https://example.com", "asset": "robots.txt"})
        self.assertIn("explicit AI allows=6", out)
        self.assertIn("blocked AI bots=none", out)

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
            self.assertIn("public/index.html", report)
            self.assertIn("96/100", report)

    def test_seo_bot_log_summary_tsv_and_combined(self):
        sample_log = "\n".join([
            "2026-12-30T08:00:01+08:00\texample.com\t198.51.100.1\t200\tGET\t/\t0.012\t-\tMozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
            "2026-12-30T08:01:02+08:00\texample.com\t198.51.100.2\t200\tGET\t/llms.txt\t0.008\t-\tMozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.4; +https://openai.com/gptbot)",
            "2026-12-30T08:02:03+08:00\texample.com\t198.51.100.3\t404\tGET\t/missing-page\t0.005\t-\tMozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",
            '198.51.100.4 - - [30/Dec/2026:08:03:04 +0800] "GET / HTTP/1.1" 400 385 "-" "Mozilla/5.0 (compatible; Baiduspider/2.0; +http://www.baidu.com/search/spider.html)"',
            '198.51.100.5 - - [30/Dec/2026:08:04:05 +0800] "GET / HTTP/1.1" 200 1234 "-" "Mozilla/5.0 Chrome/131.0.0.0"',
        ]) + "\n"

        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "access.log"
            log_file.write_text(sample_log, encoding="utf-8")
            summary = mcp_server.dispatch("seo_bot_log_summary", {"log_path": str(log_file)})
            self.assertIn("Total Bot Hits:** **4**", summary)
            self.assertIn("AI Bots: **2**", summary)
            self.assertIn("Global Search: **1**", summary)
            self.assertIn("CN Search: **1**", summary)
            self.assertIn("Total 4xx/5xx Crawler Errors:** **2**", summary)
            self.assertIn("ClaudeBot", summary)
            self.assertIn("/missing-page", summary)
            self.assertIn("Baiduspider", summary)


if __name__ == "__main__":
    unittest.main()
