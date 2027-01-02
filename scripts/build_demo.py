#!/usr/bin/env python3
"""
Build the zero-RAM, read-only static live demo at website/demo/ from frontend/.
Reuses the exact production UI (app.js, i18n.js, styles.css) plus demo-mock.js.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DEMO_DIR = ROOT / "website" / "demo"

DEMO_BANNER_CSS = """
  <style>
    .demo-ribbon {
      position: sticky; top: 0; z-index: 60;
      display: flex; align-items: center; justify-content: space-between; gap: 12px;
      padding: 8px 16px;
      background: #0f172a; color: #f8fafc;
      font-size: 12.5px; line-height: 1.4;
      border-bottom: 1px solid rgba(255,255,255,0.1);
    }
    .demo-ribbon-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .demo-badge {
      display: inline-flex; align-items: center; gap: 6px;
      padding: 2px 8px; border-radius: 999px;
      background: rgba(56, 189, 248, 0.16); color: #7dd3fc;
      font-weight: 600; font-size: 11px; letter-spacing: 0.02em;
    }
    .demo-badge::before {
      content: ""; width: 6px; height: 6px; border-radius: 999px; background: #38bdf8;
    }
    .demo-ribbon-actions { display: flex; align-items: center; gap: 10px; flex-shrink: 0; }
    .demo-ribbon a {
      color: #e2e8f0; text-decoration: none; font-weight: 500;
      padding: 4px 10px; border-radius: 6px; transition: background 0.15s;
    }
    .demo-ribbon a:hover { background: rgba(255,255,255,0.1); color: #fff; }
    .demo-ribbon a.demo-cta { background: #2563eb; color: #fff; }
    .demo-ribbon a.demo-cta:hover { background: #1d4ed8; }
    @media (max-width: 720px) {
      .demo-ribbon { flex-direction: column; align-items: flex-start; padding: 8px 12px; }
    }
  </style>
"""

DEMO_BANNER_HTML = """  <div id="demo-ribbon" class="demo-ribbon" role="region" aria-label="Live Demo Notice">
    <div class="demo-ribbon-left">
      <span class="demo-badge" id="demo-badge-label">LIVE READ-ONLY DEMO</span>
      <span id="demo-ribbon-text">Sample anonymized multi-site fleet · Zero backend RAM · Switch EN / 中文 in topbar</span>
    </div>
    <div class="demo-ribbon-actions">
      <a href="../" id="demo-back-link">← Website</a>
      <a class="demo-cta" href="https://github.com/nghqqa/indexradar" target="_blank" rel="noopener" id="demo-deploy-link">Deploy on GitHub ↗</a>
    </div>
  </div>
"""


def _replace_once(html: str, old: str, new: str, label: str) -> str:
    if old not in html:
        raise RuntimeError(f"build_demo.py: expected marker not found ({label}): {old!r}")
    return html.replace(old, new, 1)


def _sub_once(html: str, pattern: str, repl: str, label: str) -> str:
    updated, count = re.subn(pattern, repl, html, count=1)
    if count != 1:
        raise RuntimeError(f"build_demo.py: expected exactly 1 match for {label} (got {count})")
    return updated


def main() -> None:
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    for asset in ("app.js", "i18n.js", "styles.css"):
        shutil.copy2(FRONTEND / asset, DEMO_DIR / asset)

    html = (FRONTEND / "index.html").read_text(encoding="utf-8").replace("\r\n", "\n")
    # Update robots & SEO metadata for the public live demo
    html = _replace_once(
        html,
        '<meta name="robots" content="noindex, nofollow, noarchive" />',
        '<meta name="description" content="Interactive read-only live demo of IndexRadar — open-source self-hosted SEO & GEO observatory, AI crawler radar, and Search Console dashboard." />\n'
        '  <link rel="canonical" href="https://radar.nghqqa.cn/demo/" />',
        "robots meta",
    )
    html = _replace_once(
        html,
        "<title>IndexRadar · SEO &amp; GEO Observatory</title>",
        "<title>Live Demo · IndexRadar SEO &amp; GEO Observatory</title>",
        "title tag",
    )
    html = _sub_once(
        html,
        r'href="/static/styles\.css(\?v=[^"]+)?"',
        r'href="./styles.css\1"',
        "styles.css link",
    )
    html = _replace_once(html, "</head>", DEMO_BANNER_CSS + "</head>", "head closing tag")
    html = _replace_once(html, "<body>\n", "<body>\n" + DEMO_BANNER_HTML, "body opening tag")
    html = _sub_once(
        html,
        r'<script\s+src="/static/app\.js(\?v=[^"]+)?"\s+type="module"\s*></script>',
        r'<script src="./demo-mock.js?v=1"></script>\n  <script src="./app.js\1" type="module"></script>',
        "app.js module script",
    )

    if "/static/" in html:
        raise RuntimeError("build_demo.py: unrewritten /static/ reference remains in website/demo/index.html")
    if "./demo-mock.js" not in html or "./app.js" not in html or "./styles.css" not in html:
        raise RuntimeError("build_demo.py: required demo asset references are missing")

    with (DEMO_DIR / "index.html").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(html)
    print(f"Built static read-only demo in {DEMO_DIR}")


if __name__ == "__main__":
    main()
