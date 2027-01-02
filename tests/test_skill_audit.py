import ast
import contextlib
import io
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import Request

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
SKILL_DIR = REPO_ROOT / "skills" / "indexradar-seo-geo-audit"
SKILL_SCRIPTS_DIR = SKILL_DIR / "scripts"

for p in (BACKEND_DIR, SKILL_SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# Allow running without psycopg installed locally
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

try:
    import auditor  # noqa: E402
except Exception:
    auditor = None

import config as backend_config  # noqa: E402
import audit_site  # noqa: E402


FULL_PASS_HTML = (
    '<html lang="en"><head>'
    "<title>Example Product — Fast SEO and GEO Observatory</title>"
    '<meta name="description" content="A concise, high-converting meta description with enough length for search engines and AI previews.">'
    '<link rel="canonical" href="https://example.com/">'
    '<link rel="alternate" hreflang="en" href="https://example.com/">'
    '<link rel="alternate" hreflang="zh-CN" href="https://example.com/zh/">'
    '<link rel="alternate" hreflang="x-default" href="https://example.com/">'
    '<meta property="og:type" content="website">'
    '<meta property="og:title" content="Example Product">'
    '<meta property="og:description" content="Example summary for cards.">'
    '<meta property="og:url" content="https://example.com/">'
    '<meta property="og:image" content="https://example.com/og.png">'
    '<meta name="twitter:card" content="summary_large_image">'
    '<script type="application/ld+json">'
    '{"@context":"https://schema.org","@graph":['
    '{"@type":"Organization","name":"Example"},'
    '{"@type":"SoftwareApplication","name":"Example"}'
    "]}</script>"
    "</head><body>"
    "<h1>Example Product Headline</h1>"
    + ("<p>" + "Structured SSR content about technical SEO and AI search visibility. " * 25 + "</p>")
    + "</body></html>"
)

FULL_PASS_ROBOTS = """
User-agent: *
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

FULL_PASS_SITEMAP = (
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    + "".join(f"<url><loc>https://example.com/p{i}/</loc></url>" for i in range(12))
    + "</urlset>"
)

FULL_PASS_LLMS = "# Example Product\n\n> Factual summary of Example Product for answer engines and coding agents.\n\n- [Home](https://example.com/)\n"
FULL_PASS_LLMS_FULL = "# Example Product Full Docs\n\n" + ("Detailed factual product specification and FAQ answer. " * 5)


def _resp(status=200, text="", ms=120, headers=None, url="https://example.com/", error=None):
    return {
        "status": status,
        "text": text,
        "ms": ms,
        "headers": headers or {},
        "url": url,
        "truncated": False,
        "error": error,
    }


def _parse_simple_frontmatter(md_text: str) -> tuple[dict, str]:
    match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", md_text, re.DOTALL)
    if not match:
        raise AssertionError("SKILL.md is missing valid YAML frontmatter delimiters")
    raw_yaml, body = match.group(1), match.group(2)
    try:
        import yaml  # type: ignore
        return yaml.safe_load(raw_yaml), body
    except ImportError:
        # Minimal parser for flat keys + one nested metadata block
        data: dict = {}
        current_nested: str | None = None
        for line in raw_yaml.splitlines():
            if not line.strip() or line.strip().startswith("#"):
                continue
            if line.startswith("  ") and current_nested is not None:
                k, v = line.strip().split(":", 1)
                data[current_nested][k.strip()] = v.strip().strip('"').strip("'")
            else:
                k, v = line.split(":", 1)
                key = k.strip()
                val = v.strip()
                if val == "":
                    data[key] = {}
                    current_nested = key
                else:
                    data[key] = val.strip('"').strip("'")
                    current_nested = None
        return data, body


class TestSkillAudit(unittest.TestCase):
    def test_key_ai_bots_match_backend_config(self):
        self.assertEqual(list(audit_site.KEY_AI_BOTS), list(backend_config.KEY_AI_BOTS))

    def test_perfect_score_50_plus_50_equals_100(self):
        result = audit_site.score_audit_payload(
            domain="example.com",
            url="https://example.com",
            home=_resp(text=FULL_PASS_HTML, ms=120, headers={"server": "nginx"}),
            robots=_resp(text=FULL_PASS_ROBOTS),
            sitemap=_resp(text=FULL_PASS_SITEMAP),
            sitemap_alt_used=False,
            llms=_resp(text=FULL_PASS_LLMS),
            llms_full=_resp(text=FULL_PASS_LLMS_FULL),
            md=_resp(text="# Example", headers={"content-type": "text/markdown; charset=utf-8"}),
            ssl_days=75,
            ssl_issuer="Let's Encrypt",
            ssl_error=None,
        )
        self.assertEqual(result["seo_score"], 50)
        self.assertEqual(result["geo_score"], 50)
        self.assertEqual(result["overall_score"], 100)
        self.assertEqual(len(result["breakdown"]), 14)
        self.assertEqual(result["issues"], [])
        self.assertTrue(result["supports_markdown"])
        self.assertEqual(result["sitemap_urls"], 12)
        self.assertEqual(result["hreflang_count"], 3)

    def test_minimal_spa_penalties_match_auditor(self):
        sparse_html = (
            "<html><head>"
            "<title>Hi</title>"
            '<meta name="description" content="Too short">'
            '<meta property="og:title" content="Hi">'
            "</head><body><h1>One</h1><h1>Two</h1><div id='root'></div></body></html>"
        )
        # Expected:
        # SEO: title(3) + desc(0) + canonical(0) + multi-H1(1) + og(0) + sitemap(0) + hreflang(0) + ttfb(0) + ssl(0) = 4
        # GEO: robots(0) + llms(0) + llms-full(0) + json-ld(0) + ssr<600(2) + md(0) = 2
        result = audit_site.score_audit_payload(
            domain="spa.example.com",
            url="https://spa.example.com",
            home=_resp(text=sparse_html, ms=2500),
            robots=_resp(status=404, text=""),
            sitemap=_resp(status=404, text=""),
            sitemap_alt_used=False,
            llms=_resp(status=200, text="<!doctype html><html>SPA fallback</html>"),
            llms_full=_resp(status=404, text=""),
            md=_resp(status=200, text=sparse_html, headers={"content-type": "text/html"}),
            ssl_days=5,
            ssl_issuer="TestCA",
            ssl_error=None,
        )
        self.assertEqual(result["seo_score"], 4)
        self.assertEqual(result["geo_score"], 2)
        self.assertEqual(result["overall_score"], 6)
        self.assertFalse(result["has_llms"])
        self.assertFalse(result["has_llms_full"])
        self.assertFalse(result["supports_markdown"])
        self.assertTrue(any(i["priority"] == "P0" for i in result["issues"]))

    def test_robots_policy_parity_with_backend(self):
        sample = """
        # Comment line
        User-agent: OAI-SearchBot
        User-agent: GPTBot
        User-agent: PerplexityBot
        Allow: /

        User-agent: ClaudeBot
        Disallow: /

        Sitemap: https://example.com/sitemap.xml
        """
        skill_res = audit_site.parse_robots_ai_policy(sample)
        expected = {
            "present": True,
            "has_sitemap_ref": True,
            "blocked_ai_bots": ["ClaudeBot"],
            "explicit_ai_allow": 3,
        }
        self.assertEqual(skill_res, expected)
        if auditor is not None:
            self.assertEqual(skill_res, auditor._parse_robots_ai_policy(sample))

    def test_cn_region_focus_and_sitemap_alt_fallback(self):
        html_no_hreflang = FULL_PASS_HTML.replace(
            '<link rel="alternate" hreflang="en" href="https://example.com/">', ""
        ).replace(
            '<link rel="alternate" hreflang="zh-CN" href="https://example.com/zh/">', ""
        ).replace(
            '<link rel="alternate" hreflang="x-default" href="https://example.com/">', ""
        )
        res_cn = audit_site.score_audit_payload(
            domain="cn.example.com",
            url="https://cn.example.com",
            home=_resp(text=html_no_hreflang, ms=150),
            robots=_resp(text=FULL_PASS_ROBOTS),
            sitemap=_resp(text=FULL_PASS_SITEMAP),
            sitemap_alt_used=True,
            llms=_resp(text=FULL_PASS_LLMS),
            llms_full=_resp(text=FULL_PASS_LLMS_FULL),
            md=_resp(text="not md", headers={"content-type": "text/html"}),
            ssl_days=90,
            ssl_issuer="TrustAsia",
            ssl_error=None,
            region_focus="cn",
        )
        self.assertEqual(res_cn["seo_score"], 46)  # -4 for cn hreflang baseline
        self.assertTrue(res_cn["checks"]["sitemap_alt_used"])
        self.assertTrue(any("sitemap-index.xml" in i["title"] for i in res_cn["issues"]))

    def test_sitemapindex_override_counts_child_urls(self):
        sm_index = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            "<sitemap><loc>https://example.com/sitemap-0.xml</loc></sitemap>"
            "</sitemapindex>"
        )
        res = audit_site.score_audit_payload(
            domain="example.com",
            url="https://example.com",
            home=_resp(text=FULL_PASS_HTML, ms=120),
            robots=_resp(text=FULL_PASS_ROBOTS),
            sitemap=_resp(text=sm_index),
            sitemap_alt_used=False,
            llms=_resp(text=FULL_PASS_LLMS),
            llms_full=_resp(text=FULL_PASS_LLMS_FULL),
            md=_resp(text="# Example", headers={"content-type": "text/markdown; charset=utf-8"}),
            ssl_days=90,
            ssl_issuer="Let's Encrypt",
            ssl_error=None,
            sitemap_urls_override=120,
            sitemap_has_hreflang_override=True,
        )
        self.assertEqual(res["sitemap_urls"], 120)
        self.assertEqual(res["seo_score"], 50)
        self.assertEqual(res["overall_score"], 100)

    def test_non_200_homepage_scores_zero(self):
        res = audit_site.score_audit_payload(
            domain="down.example.com",
            url="https://down.example.com",
            home=_resp(status=502, text="", ms=300),
            robots=_resp(text=FULL_PASS_ROBOTS),
            sitemap=_resp(text=FULL_PASS_SITEMAP),
            sitemap_alt_used=False,
            llms=_resp(text=FULL_PASS_LLMS),
            llms_full=_resp(text=FULL_PASS_LLMS_FULL),
            md=_resp(status=502, text=""),
            ssl_days=60,
            ssl_issuer="Let's Encrypt",
            ssl_error=None,
        )
        self.assertEqual(res["overall_score"], 0)
        self.assertEqual(res["seo_score"], 0)
        self.assertEqual(res["geo_score"], 0)
        self.assertEqual(len(res["breakdown"]), 14)
        self.assertEqual(res["issues"][0]["category"], "availability")

    def test_invalid_url_schemes_rejected(self):
        bad_urls = [
            "file:///etc/passwd",
            "ftp://example.com/file",
            "javascript:alert(1)",
            "https://user:pass@example.com/",
            "example.com",
            "",
        ]
        for bad in bad_urls:
            with self.assertRaises(ValueError, msg=f"Should reject {bad}"):
                audit_site.validate_target_url(bad)

        stderr_buf = io.StringIO()
        with contextlib.redirect_stderr(stderr_buf):
            code = audit_site.main(["file:///etc/passwd"])
        self.assertEqual(code, 2)
        self.assertIn("Unsupported URL scheme", stderr_buf.getvalue())

        stdout_buf = io.StringIO()
        with contextlib.redirect_stdout(stdout_buf):
            code = audit_site.main(["ftp://example.com", "--json"])
        self.assertEqual(code, 2)
        payload = json.loads(stdout_buf.getvalue())
        self.assertIn("error", payload)

    def test_same_site_redirect_boundary(self):
        handler = audit_site._SameSiteRedirectHandler("example.com")
        req = Request("https://example.com/")
        # Cross-host redirect must be blocked
        with self.assertRaises(URLError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example.org/steal")
        # Non-HTTP scheme redirect must be blocked
        handler2 = audit_site._SameSiteRedirectHandler("example.com")
        with self.assertRaises(URLError):
            handler2.redirect_request(req, None, 302, "Found", {}, "file:///etc/passwd")
        # Same-site www redirect allowed (mock DNS to avoid fake-ip/offline variance)
        handler3 = audit_site._SameSiteRedirectHandler("example.com")
        with patch.object(
            audit_site.socket,
            "getaddrinfo",
            return_value=[(2, 1, 6, "", ("93.184.216.34", 443))],
        ):
            redirected = handler3.redirect_request(req, None, 301, "Moved", {}, "https://www.example.com/")
        self.assertIsNotNone(redirected)

        # Same-site redirect whose DNS resolves to private/metadata IP must be blocked
        handler4 = audit_site._SameSiteRedirectHandler("example.com")
        with patch.object(
            audit_site.socket,
            "getaddrinfo",
            return_value=[(2, 1, 6, "", ("169.254.169.254", 443))],
        ):
            with self.assertRaises(URLError):
                handler4.redirect_request(req, None, 302, "Found", {}, "https://www.example.com/secret")

    def test_cli_json_and_markdown_outputs(self):
        fake = audit_site.score_audit_payload(
            domain="example.com",
            url="https://example.com",
            home=_resp(text=FULL_PASS_HTML, ms=95),
            robots=_resp(text=FULL_PASS_ROBOTS),
            sitemap=_resp(text=FULL_PASS_SITEMAP),
            sitemap_alt_used=False,
            llms=_resp(text=FULL_PASS_LLMS),
            llms_full=_resp(text=FULL_PASS_LLMS_FULL),
            md=_resp(text="# ok", headers={"content-type": "text/markdown"}),
            ssl_days=80,
            ssl_issuer="Let's Encrypt",
            ssl_error=None,
        )
        with patch.object(audit_site, "audit_url", return_value=fake):
            out_json = io.StringIO()
            with contextlib.redirect_stdout(out_json):
                self.assertEqual(audit_site.main(["https://example.com", "--json"]), 0)
            parsed = json.loads(out_json.getvalue())
            self.assertEqual(parsed["overall_score"], 100)
            self.assertEqual(len(parsed["breakdown"]), 14)

            out_md = io.StringIO()
            with contextlib.redirect_stdout(out_md):
                self.assertEqual(audit_site.main(["https://example.com"]), 0)
            md_text = out_md.getvalue()
            self.assertIn("100/100", md_text)
            self.assertIn("| # | Category | Check | Score | Status | Finding |", md_text)
            self.assertIn("https://github.com/nghqqa/indexradar", md_text)

    def test_sitemap_sample_extraction_crawl_and_ci_gates(self):
        xml = """
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://example.com/</loc></url>
          <url><loc>https://example.com/pricing</loc></url>
          <url><loc>https://example.com/docs/intro</loc></url>
          <url><loc>https://example.com/broken</loc></url>
          <url><loc>https://example.com/logo.png</loc></url>
          <url><loc>https://other.org/ignored</loc></url>
        </urlset>
        """
        urls = audit_site.extract_sitemap_urls(xml, "example.com", limit=10)
        self.assertEqual(
            urls,
            [
                "https://example.com/",
                "https://example.com/pricing",
                "https://example.com/docs/intro",
                "https://example.com/broken",
            ],
        )

        dup_html = (
            "<html><head><title>Shared Title</title>"
            "<meta name='description' content='Shared description'>"
            "<link rel='canonical' href='https://example.com/pricing'></head>"
            "<body><h1>Pricing</h1>" + ("Detailed content " * 25) + "</body></html>"
        )
        thin_html = "<html><head><title>Shared Title</title></head><body>Short</body></html>"

        def fake_fetch(url, host, timeout=10.0, extra_headers=None):
            if url.endswith("/sitemap.xml"):
                return {"status": 200, "text": xml, "ms": 10, "error": None}
            if url.endswith("/broken"):
                return {"status": 404, "text": "Not Found", "ms": 12, "error": "HTTP 404"}
            if url.endswith("/docs/intro"):
                return {"status": 200, "text": thin_html, "ms": 15, "error": None}
            return {"status": 200, "text": dup_html, "ms": 14, "error": None}

        with patch.object(audit_site, "_assert_public_host", return_value=None), patch.object(
            audit_site, "fetch_url", side_effect=fake_fetch
        ):
            sample = audit_site.crawl_sitemap_sample("https://example.com", sample_size=10)
        self.assertEqual(sample["sampled_count"], 4)
        self.assertEqual(sample["ok_count"], 3)
        self.assertEqual(sample["error_count"], 1)
        self.assertEqual(len(sample["duplicate_titles"]), 1)
        self.assertEqual(sample["missing_canonical_count"], 1)
        self.assertEqual(sample["missing_h1_count"], 1)
        self.assertEqual(sample["thin_pages_count"], 1)
        md = audit_site.format_sample_markdown(sample)
        self.assertIn("Sitemap Inner-Page Sample Audit", md)
        self.assertIn("/broken", md)

        # CLI --min-score and --fail-on-sample-errors return exit code 3
        low_audit = {"domain": "example.com", "overall_score": 72, "seo_score": 36, "geo_score": 36, "http_status": 200, "ttfb_ms": 50, "final_url": "https://example.com/", "text_length": 500, "sitemap_urls": 4, "hreflang_count": 0, "has_llms": False, "has_llms_full": False, "supports_markdown": False, "breakdown": [], "issues": [], "checks": {}}
        with patch.object(audit_site, "audit_url", return_value=low_audit), patch.object(
            audit_site, "crawl_sitemap_sample", return_value=sample
        ):
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = audit_site.main(["https://example.com", "--sample-pages", "4", "--min-score", "85", "--fail-on-sample-errors"])
            self.assertEqual(code, 3)
            self.assertIn("min_score 85", err.getvalue())
            self.assertIn("sampled sitemap page(s)", err.getvalue())

    def test_skill_frontmatter_and_line_budget(self):
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        fm, body = _parse_simple_frontmatter(skill_md)
        self.assertEqual(fm["name"], SKILL_DIR.name)
        self.assertEqual(fm["license"], "MIT")
        desc = fm["description"]
        self.assertGreaterEqual(len(desc), 150)
        self.assertLessEqual(len(desc), 400)
        self.assertIn("llms.txt", desc)
        self.assertIn("robots.txt", desc)
        self.assertIn("sitemap.xml", desc)
        self.assertIn("IndexNow", desc)
        self.assertIn("metadata", fm)
        self.assertEqual(fm["metadata"]["author"], "nghqqa")
        self.assertEqual(fm["metadata"]["homepage"], "https://radar.nghqqa.cn/")
        self.assertEqual(fm["metadata"]["repository"], "https://github.com/nghqqa/indexradar")
        self.assertLessEqual(len(body.splitlines()), 250)

    def test_audit_script_static_safety(self):
        src = (SKILL_SCRIPTS_DIR / "audit_site.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        allowed_roots = {
            "__future__", "argparse", "concurrent", "datetime", "html", "ipaddress",
            "json", "os", "re", "socket", "ssl", "sys", "time", "typing", "urllib",
        }
        forbidden_calls = {"eval", "exec", "__import__", "compile"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], allowed_roots)
            elif isinstance(node, ast.ImportFrom):
                self.assertIsNotNone(node.module)
                self.assertIn(node.module.split(".")[0], allowed_roots)
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, forbidden_calls)
        self.assertNotIn("CERT_NONE", src)
        self.assertNotIn("check_hostname = False", src)
        self.assertNotIn("subprocess", src)
        self.assertNotIn("os.system", src)


if __name__ == "__main__":
    unittest.main()
