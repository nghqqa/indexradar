import ast
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = REPO_ROOT / "frontend"
DEMO_DIR = REPO_ROOT / "website" / "demo"
BACKEND_DIR = REPO_ROOT / "backend"


def _read_norm(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


class TestFrontendAndDriftContracts(unittest.TestCase):
    def test_demo_assets_match_frontend(self):
        for name in ("app.js", "i18n.js", "styles.css"):
            src = _read_norm(FRONTEND_DIR / name)
            dst = _read_norm(DEMO_DIR / name)
            self.assertEqual(
                src,
                dst,
                f"website/demo/{name} drifted from frontend/{name}; run `python scripts/build_demo.py`",
            )

    def test_demo_index_html_has_mock_and_no_static_prefix(self):
        demo_html = _read_norm(DEMO_DIR / "index.html")
        self.assertIn("./demo-mock.js", demo_html, "website/demo/index.html is missing ./demo-mock.js")
        self.assertRegex(demo_html, r'<script\s+src="\./app\.js(\?v=[^"]+)?"\s+type="module"\s*></script>')
        self.assertRegex(demo_html, r'href="\./styles\.css(\?v=[^"]+)?"')
        self.assertNotIn("/static/", demo_html, "Unrewritten /static/ asset path found in website/demo/index.html")

    def test_build_demo_is_idempotent(self):
        before = _read_norm(DEMO_DIR / "index.html")
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "build_demo.py")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"build_demo.py failed: {proc.stderr or proc.stdout}")
        after = _read_norm(DEMO_DIR / "index.html")
        self.assertEqual(
            before,
            after,
            "website/demo/index.html was stale relative to scripts/build_demo.py output",
        )

    def test_frontend_i18n_imports_and_js_syntax(self):
        i18n_src = _read_norm(FRONTEND_DIR / "i18n.js")
        app_src = _read_norm(FRONTEND_DIR / "app.js")

        exported_all = set(re.findall(r"^export\s+(?:function|const|let)\s+([A-Za-z0-9_]+)", i18n_src, re.M))
        exported_fns = set(re.findall(r"^export\s+function\s+([A-Za-z0-9_]+)", i18n_src, re.M))
        imp_match = re.search(r"import\s*\{([^}]+)\}\s*from\s*[\"']\./i18n\.js(?:\?v=[^\"']+)?[\"']", app_src)
        self.assertIsNotNone(imp_match, "frontend/app.js must import from ./i18n.js")
        imported = {sym.strip() for sym in imp_match.group(1).split(",") if sym.strip()}

        unknown_imports = sorted(imported - exported_all)
        self.assertEqual(unknown_imports, [], f"frontend/app.js imports unknown symbols from i18n.js: {unknown_imports}")

        missing_imports = [
            fn for fn in sorted(exported_fns - imported) if re.search(rf"(?<![.\w]){re.escape(fn)}\s*\(", app_src)
        ]
        self.assertEqual(
            missing_imports,
            [],
            f"frontend/app.js calls i18n.js helper(s) without importing them: {missing_imports}",
        )

        node = shutil.which("node")
        if node:
            for js_file in (
                FRONTEND_DIR / "app.js",
                FRONTEND_DIR / "i18n.js",
                DEMO_DIR / "app.js",
                DEMO_DIR / "i18n.js",
                DEMO_DIR / "demo-mock.js",
                REPO_ROOT / "website" / "assets" / "site.js",
            ):
                res = subprocess.run([node, "--check", str(js_file)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, f"JS syntax error in {js_file}: {res.stderr}")

    def test_i18n_dictionary_symmetry_and_key_coverage(self):
        i18n_src = _read_norm(FRONTEND_DIR / "i18n.js")
        app_src = _read_norm(FRONTEND_DIR / "app.js")
        html_src = _read_norm(FRONTEND_DIR / "index.html")

        idx_en = i18n_src.find("en: {")
        idx_zh = i18n_src.find("zh: {")
        idx_end = i18n_src.find("};", idx_zh)
        self.assertTrue(0 <= idx_en < idx_zh < idx_end, "Could not locate en/zh blocks in frontend/i18n.js")

        en_keys = set(re.findall(r'["\']([A-Za-z0-9_.\-]+)["\']\s*:', i18n_src[idx_en:idx_zh]))
        zh_keys = set(re.findall(r'["\']([A-Za-z0-9_.\-]+)["\']\s*:', i18n_src[idx_zh:idx_end]))
        self.assertEqual(sorted(en_keys - zh_keys), [], "i18n keys present in en but missing in zh")
        self.assertEqual(sorted(zh_keys - en_keys), [], "i18n keys present in zh but missing in en")

        used_js = set(re.findall(r'\bt\(\s*["\']([A-Za-z0-9_.\-]+)["\']', app_src))
        used_html = set(re.findall(r'data-i18n(?:-[a-z]+)?=["\']([A-Za-z0-9_.\-]+)["\']', html_src))
        used = used_js | used_html
        self.assertEqual(sorted(used - en_keys), [], "Used i18n key(s) missing from frontend/i18n.js")

    def test_frontend_dom_ids_and_api_routes_exist(self):
        app_src = _read_norm(FRONTEND_DIR / "app.js")
        html_src = _read_norm(FRONTEND_DIR / "index.html")
        main_src = _read_norm(BACKEND_DIR / "main.py")

        js_ids = set(re.findall(r'\$\(\s*["\']#([A-Za-z0-9_\-]+)["\']\s*\)', app_src)) | set(
            re.findall(r'getElementById\(\s*["\']([A-Za-z0-9_\-]+)["\']\s*\)', app_src)
        )
        known_ids = set(re.findall(r'id=["\']([A-Za-z0-9_\-]+)["\']', html_src)) | set(
            re.findall(r'id=["\']([A-Za-z0-9_\-]+)["\']', app_src)
        )
        self.assertEqual(sorted(js_ids - known_ids), [], "frontend/app.js references missing DOM ID(s)")

        api_calls = sorted(set(re.findall(r'api\(\s*[`"\'](/api/[^`"\'?$]+)', app_src)))
        backend_routes = sorted(set(re.findall(r'@app\.(?:get|post|put|patch|delete)\(\s*["\'](/api/[^"\']+)', main_src)))
        for call in api_calls:
            matched = any(
                route.startswith(call) or re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", route), call)
                for route in backend_routes
            )
            self.assertTrue(matched, f"frontend/app.js calls unknown API endpoint: {call}")

    def test_bot_patterns_parity_between_backend_and_mcp(self):
        cfg_tree = ast.parse(_read_norm(BACKEND_DIR / "config.py"))
        mcp_tree = ast.parse(_read_norm(REPO_ROOT / "mcp_server.py"))

        def _extract_bot_patterns(tree: ast.AST):
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id == "BOT_PATTERNS":
                            return [tuple(x) for x in ast.literal_eval(node.value)]
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "BOT_PATTERNS":
                    return [tuple(x) for x in ast.literal_eval(node.value)]
            raise AssertionError("BOT_PATTERNS not found")

        self.assertEqual(
            _extract_bot_patterns(cfg_tree),
            _extract_bot_patterns(mcp_tree),
            "BOT_PATTERNS drifted between backend/config.py and mcp_server.py",
        )

    def test_env_example_documents_all_backend_config_vars(self):
        cfg_src = _read_norm(BACKEND_DIR / "config.py")
        env_src = _read_norm(REPO_ROOT / ".env.example")
        cfg_vars = set(re.findall(r'os\.getenv\(\s*["\']([A-Z0-9_]+)["\']', cfg_src))
        documented = set(re.findall(r"^(?:#\s*)?([A-Z0-9_]+)=", env_src, re.M))
        self.assertEqual(
            sorted(cfg_vars - documented),
            [],
            ".env.example is missing env var(s) read in backend/config.py",
        )


if __name__ == "__main__":
    unittest.main()
