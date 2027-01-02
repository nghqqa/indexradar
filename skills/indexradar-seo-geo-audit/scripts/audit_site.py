#!/usr/bin/env python3
"""Read-only, zero-dependency 14-point SEO & GEO site auditor matching IndexRadar.

Standard library only (Python 3.10+). No shell execution, dynamic code loading,
environment secret reads, or requests outside the user-specified target domain.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import argparse
import datetime
import html.parser
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_TIMEOUT = 10.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MiB safety cap per fetch
MAX_HTML_CHARS = 350_000
MAX_REDIRECTS = 5

# Exact KEY_AI_BOTS list from IndexRadar backend/config.py
KEY_AI_BOTS: tuple[str, ...] = (
    "OAI-SearchBot",
    "GPTBot",
    "PerplexityBot",
    "ClaudeBot",
    "Claude-SearchBot",
    "Google-Extended",
)

_SKIP_TEXT_TAGS = frozenset({"script", "style", "noscript", "svg"})


def _normalize_host(host: str) -> str:
    return host.strip().lower().rstrip(".")


def _hosts_match(origin_host: str, candidate_host: str) -> bool:
    """Allow same host or apex <-> www. counterpart only."""
    a = _normalize_host(origin_host)
    b = _normalize_host(candidate_host)
    if not a or not b:
        return False
    if a == b:
        return True
    a_bare = a[4:] if a.startswith("www.") else a
    b_bare = b[4:] if b.startswith("www.") else b
    return a_bare == b_bare


_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def _allow_private_net() -> bool:
    return os.getenv("INDEXRADAR_ALLOW_PRIVATE_NET", "").strip().lower() in ("1", "true", "yes")


def _allow_fake_ip() -> bool:
    return os.getenv("INDEXRADAR_ALLOW_FAKE_IP", "").strip().lower() in ("1", "true", "yes")


def _is_fake_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return ip_obj.ipv4_mapped in _FAKE_IP_NET
    return isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _FAKE_IP_NET


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        if _is_blocked_ip(ip_obj.ipv4_mapped):
            return True
        return False
    if _allow_fake_ip() and _is_fake_ip(ip_obj):
        return False
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _blocked_ip_message(target: str, ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, *, via_dns: bool = False) -> str:
    ip_str = str(ip_obj)
    prefix = f"Blocked host '{target}' resolving to" if via_dns else f"Blocked IP address '{target}'"
    if _is_fake_ip(ip_obj):
        detail = f"{prefix} Fake-IP/benchmarking range 198.18.0.0/15 ({ip_str})" if via_dns else f"{prefix} in Fake-IP/benchmarking range 198.18.0.0/15"
        return (
            f"{detail}. This usually indicates a local TUN proxy Fake-IP mode "
            "(e.g. Clash, Mihomo, Surge). Prefer standard HTTP/HTTPS proxy env vars, "
            "or set INDEXRADAR_ALLOW_FAKE_IP=1 to allow only 198.18.0.0/15."
        )
    if via_dns:
        return (
            f"{prefix} private/reserved IP '{ip_str}'. "
            "Set INDEXRADAR_ALLOW_PRIVATE_NET=1 only for trusted local debugging."
        )
    return (
        f"Blocked private/reserved IP address '{target}'. "
        "Set INDEXRADAR_ALLOW_PRIVATE_NET=1 only for trusted local debugging."
    )


def _is_blocked_hostname(host: str) -> bool:
    clean = host.strip().lower().strip("[]").rstrip(".")
    return clean == "localhost" or clean.endswith(".localhost") or clean.endswith(".local")


def _assert_public_host(host: str, port: int | None = None, *, resolve_dns: bool = False) -> None:
    """Block loopback, private, link-local (incl. cloud metadata), multicast, reserved, and unspecified targets."""
    if _allow_private_net():
        return
    clean = host.strip().lower().strip("[]").rstrip(".")
    if not clean:
        raise ValueError("URL is missing a valid hostname.")
    if _is_blocked_hostname(clean):
        raise ValueError(
            f"Blocked local/internal hostname '{host}'. "
            "Set INDEXRADAR_ALLOW_PRIVATE_NET=1 only for trusted local debugging."
        )
    try:
        ip_obj = ipaddress.ip_address(clean.split("%", 1)[0])
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if _is_blocked_ip(ip_obj):
            raise ValueError(_blocked_ip_message(host, ip_obj, via_dns=False))
        return
    if not resolve_dns:
        return
    try:
        infos = socket.getaddrinfo(clean, port or 0, type=socket.SOCK_STREAM)
    except socket.gaierror:
        # Let normal request execution report DNS resolution failures cleanly.
        return
    for info in infos:
        addr = info[4][0]
        if not isinstance(addr, str):
            continue
        addr_clean = addr.split("%", 1)[0]
        try:
            resolved_ip = ipaddress.ip_address(addr_clean)
        except ValueError:
            continue
        if _is_blocked_ip(resolved_ip):
            raise ValueError(_blocked_ip_message(host, resolved_ip, via_dns=True))


def validate_target_url(raw_url: str) -> tuple[str, str, str, int | None]:
    """Validate URL and return (scheme, host, base_origin, explicit_port)."""
    candidate = raw_url.strip()
    if not candidate:
        raise ValueError("URL cannot be empty.")
    if "://" not in candidate:
        raise ValueError("URL must start with http:// or https://.")

    parsed = urlparse(candidate)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme '{scheme}'. Only http:// and https:// are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not allowed.")
    host = parsed.hostname
    if not host:
        raise ValueError("URL is missing a valid hostname.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid port in URL: {exc}") from exc

    norm_host = _normalize_host(host)
    _assert_public_host(norm_host, port, resolve_dns=False)
    default_port = 443 if scheme == "https" else 80
    netloc = f"{norm_host}:{port}" if (port and port != default_port) else norm_host
    if ":" in norm_host and not norm_host.startswith("["):
        netloc = f"[{norm_host}]:{port}" if (port and port != default_port) else f"[{norm_host}]"
    base_origin = f"{scheme}://{netloc}"
    return scheme, norm_host, base_origin, port


def normalize_target_url(raw_url: str) -> str:
    """Return normalized http(s) URL preserving path and query (fragment stripped)."""
    _, _, base_origin, _ = validate_target_url(raw_url)
    parsed = urlparse(raw_url.strip())
    path = parsed.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    if parsed.query:
        return f"{base_origin}{path}?{parsed.query}"
    return f"{base_origin}{path}"


class _SameSiteRedirectHandler(HTTPRedirectHandler):
    """Enforce http/https scheme, same-site host boundary, and redirect limit."""

    def __init__(self, allowed_host: str, max_redirects: int = MAX_REDIRECTS) -> None:
        super().__init__()
        self.allowed_host = allowed_host
        self.max_redirects = max_redirects
        self.redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.redirect_count += 1
        if self.redirect_count > self.max_redirects:
            raise URLError(f"Too many redirects (>{self.max_redirects}).")
        parsed = urlparse(newurl)
        if parsed.scheme.lower() not in ("http", "https"):
            raise URLError(f"Blocked redirect to unsupported scheme '{parsed.scheme}'.")
        if parsed.username or parsed.password:
            raise URLError("Blocked redirect containing credentials.")
        target_host = parsed.hostname or ""
        if not _hosts_match(self.allowed_host, target_host):
            raise URLError(f"Blocked cross-host redirect to '{target_host}'.")
        try:
            _assert_public_host(target_host, parsed.port, resolve_dns=True)
        except ValueError as exc:
            raise URLError(str(exc)) from exc
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _PageMetadataParser(html.parser.HTMLParser):
    """Lightweight stdlib HTML parser matching IndexRadar auditor extractions."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.html_lang = ""
        self._in_title = False
        self._title_parts: list[str] = []
        self._in_h1 = False
        self._current_h1: list[str] = []
        self.h1_list: list[str] = []
        self._in_ld_json = False
        self._ld_parts: list[str] = []
        self.json_ld_raw: list[str] = []
        self.description = ""
        self.twitter_card = ""
        self.og_tags: dict[str, str] = {}
        self.canonical = ""
        self.hreflangs: list[str] = []
        self.has_umami_attr = False
        self.has_umami_script = False
        self._in_script = False
        self._skip_depth = 0
        self._text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tl = tag.lower()
        attr_map = {(k.lower() if k else ""): (v or "") for k, v in attrs}

        if "data-website-id" in attr_map:
            self.has_umami_attr = True

        if tl == "html" and not self.html_lang:
            lang = attr_map.get("lang", "").strip()
            if lang:
                self.html_lang = lang
        elif tl == "title":
            self._in_title = True
        elif tl == "meta":
            name = attr_map.get("name", "").lower().strip()
            prop = attr_map.get("property", "").lower().strip()
            content = attr_map.get("content", "").strip()
            if name == "description" and content:
                self.description = content
            elif name == "twitter:card" and content:
                self.twitter_card = content
            elif prop.startswith("og:") and content:
                self.og_tags[prop] = content[:180]
        elif tl == "link":
            rels = attr_map.get("rel", "").lower().split()
            href = attr_map.get("href", "").strip()
            hreflang = attr_map.get("hreflang", "").strip()
            if "canonical" in rels and href:
                self.canonical = href
            if "alternate" in rels and hreflang:
                self.hreflangs.append(hreflang)
        elif tl == "h1":
            self._in_h1 = True
            self._current_h1 = []
        elif tl == "script":
            self._in_script = True
            stype = attr_map.get("type", "").lower().strip()
            src = attr_map.get("src", "").lower()
            if "umami" in src:
                self.has_umami_script = True
            if stype == "application/ld+json":
                self._in_ld_json = True
                self._ld_parts = []

        if tl in _SKIP_TEXT_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        tl = tag.lower()
        if tl == "title":
            self._in_title = False
        elif tl == "h1" and self._in_h1:
            text = re.sub(r"\s+", " ", "".join(self._current_h1)).strip()[:100]
            if text:
                self.h1_list.append(text)
            self._in_h1 = False
            self._current_h1 = []
        elif tl == "script":
            if self._in_ld_json:
                raw = "".join(self._ld_parts).strip()
                if raw:
                    self.json_ld_raw.append(raw)
                self._in_ld_json = False
                self._ld_parts = []
            self._in_script = False

        if tl in _SKIP_TEXT_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
        if self._in_h1:
            self._current_h1.append(data)
        if self._in_ld_json:
            self._ld_parts.append(data)
        if self._in_script and "umami" in data.lower():
            self.has_umami_script = True
        if self._skip_depth == 0:
            self._text_parts.append(data)

    @property
    def title(self) -> str:
        return re.sub(r"\s+", " ", "".join(self._title_parts)).strip()

    @property
    def visible_text_len(self) -> int:
        visible = re.sub(r"\s+", " ", " ".join(self._text_parts)).strip()
        return len(visible)


def _extract_json_ld_types(raw_blocks: list[str]) -> list[str]:
    types: list[str] = []
    for raw in raw_blocks:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                items = parsed.get("@graph", [parsed])
                if not isinstance(items, list):
                    items = [parsed]
            elif isinstance(parsed, list):
                items = parsed
            else:
                items = []
            for item in items:
                if isinstance(item, dict) and item.get("@type"):
                    t = item["@type"]
                    if isinstance(t, list):
                        types.extend(str(x) for x in t)
                    else:
                        types.append(str(t))
        except (json.JSONDecodeError, TypeError, ValueError):
            types.append("InvalidJSON-LD")
    return types


def parse_html_metadata(html_text: str) -> dict[str, Any]:
    """Parse homepage HTML signals using Python stdlib html.parser."""
    parser = _PageMetadataParser()
    parser.feed(html_text[:MAX_HTML_CHARS])
    parser.close()
    json_ld_types = _extract_json_ld_types(parser.json_ld_raw)
    return {
        "title": parser.title,
        "description": parser.description,
        "canonical": parser.canonical,
        "html_lang": parser.html_lang,
        "hreflangs": parser.hreflangs,
        "og_tags": parser.og_tags,
        "twitter_card": parser.twitter_card,
        "json_ld_types": json_ld_types,
        "h1_list": parser.h1_list,
        "visible_text_len": parser.visible_text_len,
        "has_umami": parser.has_umami_attr or parser.has_umami_script,
    }


def parse_robots_ai_policy(robots_text: str) -> dict[str, Any]:
    """Parse robots.txt for Sitemap ref and KEY_AI_BOTS policy (matches IndexRadar)."""
    if not robots_text or not robots_text.strip():
        return {
            "present": False,
            "has_sitemap_ref": False,
            "blocked_ai_bots": [],
            "explicit_ai_allow": 0,
        }

    lines = [line.split("#", 1)[0].strip() for line in robots_text.splitlines()]
    has_sitemap = any(line.lower().startswith("sitemap:") for line in lines)

    current_agents: list[str] = []
    rules: dict[str, list[tuple[str, str]]] = {}
    for line in lines:
        if not line or ":" not in line:
            continue
        key, val = (part.strip() for part in line.split(":", 1))
        kl = key.lower()
        if kl == "user-agent":
            if current_agents and any(a in rules and rules[a] for a in current_agents):
                current_agents = [val.lower()]
            else:
                current_agents.append(val.lower())
            rules.setdefault(val.lower(), [])
        elif kl in ("allow", "disallow") and current_agents:
            for agent in current_agents:
                rules.setdefault(agent, []).append((kl, val))

    blocked: list[str] = []
    explicit_allow = 0
    for bot in KEY_AI_BOTS:
        bot_rules = rules.get(bot.lower())
        if bot_rules is not None:
            has_disallow_root = any(k == "disallow" and v == "/" for k, v in bot_rules)
            has_allow_root = any(k == "allow" and v == "/" for k, v in bot_rules)
            if has_disallow_root and not has_allow_root:
                blocked.append(bot)
            elif has_allow_root:
                explicit_allow += 1
        else:
            star_rules = rules.get("*", [])
            has_disallow_root = any(k == "disallow" and v == "/" for k, v in star_rules)
            has_allow_root = any(k == "allow" and v == "/" for k, v in star_rules)
            if has_disallow_root and not has_allow_root:
                blocked.append(bot)

    return {
        "present": True,
        "has_sitemap_ref": has_sitemap,
        "blocked_ai_bots": blocked,
        "explicit_ai_allow": explicit_allow,
    }


def extract_sitemap_count(xml_text: str) -> tuple[int, bool]:
    """Count <loc> entries in sitemap XML and detect hreflang annotations."""
    if not xml_text:
        return 0, False
    locs = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml_text, re.IGNORECASE)
    has_xhtml = "xhtml:link" in xml_text or "hreflang=" in xml_text
    return len(locs), has_xhtml


def _check_ssl_cert(hostname: str, port: int = 443, timeout: float = 6.0) -> tuple[int | None, str | None, str | None]:
    """Inspect TLS certificate expiry and issuer using strict default verification."""
    try:
        _assert_public_host(hostname, port, resolve_dns=True)
        ctx = ssl.create_default_context()
        with socket.create_connection((hostname, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                if not cert:
                    return None, None, "No peer certificate returned."
                not_after = cert.get("notAfter")
                issuer_parts = cert.get("issuer", ())
                issuer = None
                for part in issuer_parts:
                    for key, value in part:
                        if key in ("organizationName", "commonName"):
                            issuer = value
                            break
                    if issuer:
                        break
                if not_after:
                    expires = datetime.datetime.strptime(
                        not_after, "%b %d %H:%M:%S %Y %Z"
                    ).replace(tzinfo=datetime.timezone.utc)
                    delta = expires - datetime.datetime.now(datetime.timezone.utc)
                    return max(delta.days, -999), issuer, None
                return None, issuer, None
    except ssl.SSLError as exc:
        return None, None, f"TLS error: {exc}"
    except (OSError, socket.timeout) as exc:
        return None, None, f"TLS connection failed: {exc}"


def _decode_bytes(data: bytes, content_type: str) -> str:
    charset = "utf-8"
    match = re.search(r"charset=([^\s;]+)", content_type, re.IGNORECASE)
    if match:
        charset = match.group(1).strip("\"'")
    try:
        return data.decode(charset, errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


def fetch_url(
    url: str,
    allowed_host: str,
    timeout: float = DEFAULT_TIMEOUT,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Perform a bounded, read-only HTTP(S) GET with strict TLS and redirect checks."""
    headers = {
        "User-Agent": BROWSER_UA,
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
    }
    if extra_headers:
        headers.update(extra_headers)

    ssl_ctx = ssl.create_default_context()
    opener = build_opener(
        _SameSiteRedirectHandler(allowed_host),
        HTTPSHandler(context=ssl_ctx),
    )
    req = Request(url, headers=headers, method="GET")
    t0 = time.perf_counter()
    try:
        parsed_req = urlparse(url)
        if parsed_req.hostname:
            _assert_public_host(parsed_req.hostname, parsed_req.port, resolve_dns=True)
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
            truncated = len(raw) > MAX_RESPONSE_BYTES
            if truncated:
                raw = raw[:MAX_RESPONSE_BYTES]
            ms = int((time.perf_counter() - t0) * 1000)
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            text = _decode_bytes(raw, resp_headers.get("content-type", ""))
            return {
                "status": int(resp.status),
                "url": str(resp.geturl()),
                "headers": resp_headers,
                "text": text,
                "ms": ms,
                "truncated": truncated,
                "error": None,
            }
    except HTTPError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        body = ""
        try:
            raw = exc.read(65536)
            body = _decode_bytes(raw, resp_headers.get("content-type", ""))
        except Exception:
            pass
        return {
            "status": int(exc.code),
            "url": str(exc.geturl() or url),
            "headers": resp_headers,
            "text": body,
            "ms": ms,
            "truncated": False,
            "error": None,
        }
    except (URLError, ssl.SSLError, OSError, TimeoutError) as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        reason = getattr(exc, "reason", exc)
        return {
            "status": None,
            "url": url,
            "headers": {},
            "text": "",
            "ms": ms,
            "truncated": False,
            "error": str(reason),
        }


def _score_status(score: int, max_score: int, warn_if_partial: bool = True) -> str:
    if score >= max_score:
        return "Pass"
    if score > 0 and warn_if_partial:
        return "Warn"
    return "Fail"


def score_audit_payload(
    *,
    domain: str,
    url: str,
    home: dict[str, Any],
    robots: dict[str, Any],
    sitemap: dict[str, Any],
    sitemap_alt_used: bool,
    llms: dict[str, Any],
    llms_full: dict[str, Any],
    md: dict[str, Any],
    ssl_days: int | None,
    ssl_issuer: str | None,
    ssl_error: str | None,
    region_focus: str = "global",
    sitemap_urls_override: int | None = None,
    sitemap_has_hreflang_override: bool = False,
) -> dict[str, Any]:
    """Compute the exact 14-point SEO (50) + GEO (50) = 100 audit report."""
    http_status = home.get("status")
    final_url = home.get("url") or url
    home_ms = int(home.get("ms") or 0)
    home_err = home.get("error")
    html_text = home.get("text", "") if http_status == 200 else ""

    meta = parse_html_metadata(html_text) if html_text else {
        "title": "",
        "description": "",
        "canonical": "",
        "html_lang": "",
        "hreflangs": [],
        "og_tags": {},
        "twitter_card": "",
        "json_ld_types": [],
        "h1_list": [],
        "visible_text_len": 0,
        "has_umami": False,
    }

    title = meta["title"]
    description = meta["description"]
    canonical = meta["canonical"]
    hreflangs = meta["hreflangs"]
    og_tags = meta["og_tags"]
    json_ld_types = meta["json_ld_types"]
    h1_list = meta["h1_list"]
    visible_text_len = meta["visible_text_len"]

    robots_text = robots.get("text", "")
    has_robots = bool(robots.get("status") == 200 and robots_text.strip())
    robots_info = parse_robots_ai_policy(robots_text if has_robots else "")

    sitemap_text = sitemap.get("text", "")
    has_sitemap = bool(
        sitemap.get("status") == 200
        and ("<urlset" in sitemap_text or "<sitemapindex" in sitemap_text)
    )
    sitemap_urls, sitemap_has_hreflang = extract_sitemap_count(sitemap_text if has_sitemap else "")
    if has_sitemap and sitemap_urls_override is not None and sitemap_urls_override > 0:
        sitemap_urls = sitemap_urls_override
        sitemap_has_hreflang = sitemap_has_hreflang or sitemap_has_hreflang_override

    llms_text = llms.get("text", "")
    has_llms = bool(
        llms.get("status") == 200
        and len(llms_text.strip()) >= 80
        and "<html" not in llms_text[:300].lower()
    )

    llms_full_text = llms_full.get("text", "")
    has_llms_full = bool(
        llms_full.get("status") == 200
        and len(llms_full_text.strip()) >= 120
        and "<html" not in llms_full_text[:300].lower()
    )

    md_ct = str((md.get("headers") or {}).get("content-type", "")).lower()
    supports_markdown = bool(md.get("status") == 200 and "text/markdown" in md_ct)

    seo_score = 0
    geo_score = 0
    issues: list[dict[str, str]] = []
    breakdown: list[dict[str, Any]] = []

    if http_status != 200:
        issues.append({
            "priority": "P0",
            "category": "availability",
            "title": f"Homepage unreachable or blocked (HTTP {http_status or 'ERR'})",
            "detail": home_err or "Check origin/Nginx status, TLS certificate, or WAF rate limits (403/429 block search & AI bots).",
        })
        if ssl_error:
            issues.append({
                "priority": "P0",
                "category": "security",
                "title": "TLS certificate check failed",
                "detail": ssl_error,
            })
        unavailable_items = [
            (1, "SEO", "Title & Meta Description", 10),
            (2, "SEO", "Canonical Link", 5),
            (3, "SEO", "H1 Structure", 3),
            (4, "SEO", "Open Graph & Twitter Card", 7),
            (5, "SEO", "Sitemap Coverage", 10),
            (6, "SEO", "Internationalization (hreflang)", 8),
            (7, "SEO", "TTFB Latency", 4),
            (8, "SEO", "HTTPS / SSL Certificate", 3),
            (9, "GEO", "robots.txt AI Crawler Policy", 12),
            (10, "GEO", "/llms.txt Summary Index", 10),
            (11, "GEO", "/llms-full.txt Deep Knowledge File", 4),
            (12, "GEO", "JSON-LD Structured Data", 10),
            (13, "GEO", "SSR Visible Text Density", 10),
            (14, "GEO", "Accept: text/markdown Negotiation", 4),
        ]
        for idx, cat, name, max_pts in unavailable_items:
            breakdown.append({
                "id": idx,
                "category": cat,
                "check": name,
                "score": 0,
                "max": max_pts,
                "status": "Fail",
                "finding": f"Skipped (homepage HTTP {http_status or 'ERR'})",
            })
    else:
        # 1. Title & Meta Description (10)
        td_score = 0
        td_notes: list[str] = []
        if title and 8 <= len(title) <= 80:
            td_score += 5
            td_notes.append(f"title {len(title)} chars")
        elif title:
            td_score += 3
            td_notes.append(f"title {len(title)} chars (target 15-65)")
            issues.append({
                "priority": "P2",
                "category": "seo",
                "title": "Title length suboptimal",
                "detail": f"Current length is {len(title)} chars; aim for 15-65 chars with core keywords.",
            })
        else:
            td_notes.append("missing <title>")
            issues.append({
                "priority": "P0",
                "category": "seo",
                "title": "Missing <title> tag",
                "detail": "Add a concise title containing your brand name and primary search intent.",
            })

        if description and len(description) >= 35:
            td_score += 5
            td_notes.append(f"description {len(description)} chars")
        else:
            td_notes.append(f"description {'missing' if not description else f'short ({len(description)} chars)'}")
            issues.append({
                "priority": "P0",
                "category": "seo",
                "title": "Missing or short meta description",
                "detail": "Add an 80-160 character meta description to improve search CTR.",
            })
        seo_score += td_score
        breakdown.append({
            "id": 1, "category": "SEO", "check": "Title & Meta Description",
            "score": td_score, "max": 10,
            "status": _score_status(td_score, 10),
            "finding": "; ".join(td_notes),
        })

        # 2. Canonical Link (5)
        can_score = 5 if canonical else 0
        if not canonical:
            issues.append({
                "priority": "P1",
                "category": "seo",
                "title": "Missing canonical link",
                "detail": 'Add <link rel="canonical" href="..."> to avoid duplicate indexing.',
            })
        seo_score += can_score
        breakdown.append({
            "id": 2, "category": "SEO", "check": "Canonical Link",
            "score": can_score, "max": 5,
            "status": _score_status(can_score, 5),
            "finding": canonical or "Missing <link rel=\"canonical\">",
        })

        # 3. H1 Structure (3)
        if len(h1_list) == 1:
            h1_score = 3
            h1_note = f"1 H1: {h1_list[0][:50]}"
        elif len(h1_list) > 1:
            h1_score = 1
            h1_note = f"{len(h1_list)} H1 tags found"
            issues.append({
                "priority": "P2",
                "category": "seo",
                "title": f"Page has {len(h1_list)} H1 headings",
                "detail": "Keep exactly 1 primary H1 heading per page for clear topic hierarchy.",
            })
        else:
            h1_score = 0
            h1_note = "Missing H1"
            issues.append({
                "priority": "P1",
                "category": "seo",
                "title": "Missing H1 heading",
                "detail": "Add one primary <h1> heading summarizing the page topic.",
            })
        seo_score += h1_score
        breakdown.append({
            "id": 3, "category": "SEO", "check": "H1 Structure",
            "score": h1_score, "max": 3,
            "status": _score_status(h1_score, 3),
            "finding": h1_note,
        })

        # 4. Open Graph & Twitter Card (7)
        if len(og_tags) >= 4 and "og:image" in og_tags:
            og_score = 7
            og_note = f"{len(og_tags)} OG tags + og:image"
        elif len(og_tags) >= 2:
            og_score = 4
            og_note = f"{len(og_tags)} OG tags ({'with' if 'og:image' in og_tags else 'missing'} og:image)"
            issues.append({
                "priority": "P2",
                "category": "seo",
                "title": "Incomplete social preview metadata",
                "detail": "Add og:title, og:description, og:image, og:url, and twitter:card.",
            })
        else:
            og_score = 0
            og_note = f"{len(og_tags)} OG tags"
            issues.append({
                "priority": "P1",
                "category": "seo",
                "title": "Missing Open Graph metadata",
                "detail": "Add Open Graph tags, Twitter Card metadata, and a 1200x630 cover image.",
            })
        seo_score += og_score
        breakdown.append({
            "id": 4, "category": "SEO", "check": "Open Graph & Twitter Card",
            "score": og_score, "max": 7,
            "status": _score_status(og_score, 7),
            "finding": og_note,
        })

        # 5. Sitemap Coverage (10)
        if has_sitemap and sitemap_urls >= 10:
            sm_score = 10
            sm_note = f"{sitemap_urls} URLs" + (" (via /sitemap-index.xml)" if sitemap_alt_used else "")
        elif has_sitemap and sitemap_urls >= 1:
            sm_score = 6
            sm_note = f"{sitemap_urls} URL(s)" + (" (via /sitemap-index.xml)" if sitemap_alt_used else "")
            issues.append({
                "priority": "P1",
                "category": "seo",
                "title": f"Thin sitemap coverage ({sitemap_urls} URL(s))",
                "detail": "Expand with documentation, use-case, guide, or comparison pages to grow search surface area.",
            })
        else:
            sm_score = 0
            sm_note = "Missing valid /sitemap.xml"
            issues.append({
                "priority": "P0",
                "category": "seo",
                "title": "Missing standard /sitemap.xml",
                "detail": "Expose a valid XML sitemap at /sitemap.xml and declare it in robots.txt.",
            })
        if sitemap_alt_used:
            issues.append({
                "priority": "P2",
                "category": "seo",
                "title": "Sitemap only served at /sitemap-index.xml",
                "detail": "Add a 301 redirect or static alias from /sitemap.xml to /sitemap-index.xml.",
            })
        seo_score += sm_score
        breakdown.append({
            "id": 5, "category": "SEO", "check": "Sitemap Coverage",
            "score": sm_score, "max": 10,
            "status": _score_status(sm_score, 10),
            "finding": sm_note,
        })

        # 6. Internationalization hreflang (8)
        if len(hreflangs) >= 2:
            hl_score = 8
            hl_note = ", ".join(hreflangs[:5])
        elif region_focus == "cn":
            hl_score = 4
            hl_note = "China-only baseline (region_focus=cn)"
        else:
            hl_score = 0
            hl_note = f"{len(hreflangs)} hreflang tag(s)"
            issues.append({
                "priority": "P1",
                "category": "seo",
                "title": "Missing multilingual hreflang alternates",
                "detail": "For global traffic, expose en / zh-CN + x-default paths with reciprocal hreflang links.",
            })
        seo_score += hl_score
        breakdown.append({
            "id": 6, "category": "SEO", "check": "Internationalization (hreflang)",
            "score": hl_score, "max": 8,
            "status": _score_status(hl_score, 8),
            "finding": hl_note,
        })

        # 7. TTFB Latency (4)
        if home_ms <= 800:
            ttfb_score = 4
            ttfb_note = f"{home_ms} ms"
        elif home_ms <= 1800:
            ttfb_score = 2
            ttfb_note = f"{home_ms} ms (slow)"
            issues.append({
                "priority": "P2",
                "category": "perf",
                "title": f"Elevated homepage TTFB ({home_ms} ms)",
                "detail": "Enable static caching, Brotli/Gzip, or CDN edge caching to target <=500 ms.",
            })
        else:
            ttfb_score = 0
            ttfb_note = f"{home_ms} ms (very slow)"
            issues.append({
                "priority": "P1",
                "category": "perf",
                "title": f"Slow homepage TTFB ({home_ms} ms)",
                "detail": "High latency hurts crawl budget and conversion; cache HTML or move behind a CDN.",
            })
        seo_score += ttfb_score
        breakdown.append({
            "id": 7, "category": "SEO", "check": "TTFB Latency",
            "score": ttfb_score, "max": 4,
            "status": _score_status(ttfb_score, 4),
            "finding": ttfb_note,
        })

        # 8. HTTPS / SSL Certificate (3)
        if ssl_days is not None and ssl_days > 14:
            ssl_score = 3
            ssl_note = f"Valid ({ssl_days} days left" + (f", {ssl_issuer})" if ssl_issuer else ")")
        elif ssl_days is not None:
            ssl_score = 0
            ssl_note = f"Expiring soon ({ssl_days} days left)"
            issues.append({
                "priority": "P0",
                "category": "security",
                "title": f"SSL certificate expiring soon ({ssl_days} days left)",
                "detail": "Inspect certbot / acme.sh renewal jobs immediately.",
            })
        else:
            ssl_score = 0
            ssl_note = ssl_error or "No HTTPS TLS certificate"
            if ssl_error:
                issues.append({
                    "priority": "P1",
                    "category": "security",
                    "title": "TLS certificate inspection failed",
                    "detail": ssl_error,
                })
        seo_score += ssl_score
        breakdown.append({
            "id": 8, "category": "SEO", "check": "HTTPS / SSL Certificate",
            "score": ssl_score, "max": 3,
            "status": _score_status(ssl_score, 3),
            "finding": ssl_note,
        })

        # 9. robots.txt AI Crawler Policy (12)
        if has_robots and not robots_info["blocked_ai_bots"]:
            if robots_info["explicit_ai_allow"] >= 3:
                rob_score = 12
                rob_note = f"{robots_info['explicit_ai_allow']} explicit AI allows, 0 blocked"
            else:
                rob_score = 8
                rob_note = f"{robots_info['explicit_ai_allow']} explicit AI allows (recommend >=3)"
                issues.append({
                    "priority": "P2",
                    "category": "geo",
                    "title": "robots.txt lacks explicit AI crawler Allow rules",
                    "detail": "Explicitly allow OAI-SearchBot, GPTBot, PerplexityBot, ClaudeBot, Claude-SearchBot, and Google-Extended.",
                })
        elif has_robots and robots_info["blocked_ai_bots"]:
            rob_score = 2
            blocked_str = ", ".join(robots_info["blocked_ai_bots"])
            rob_note = f"Blocked: {blocked_str}"
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": f"robots.txt blocks AI crawlers: {blocked_str}",
                "detail": "Blocking these bots prevents ChatGPT Search, Perplexity, and Claude from indexing or citing your site.",
            })
        else:
            rob_score = 0
            rob_note = "Missing /robots.txt"
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": "Missing /robots.txt",
                "detail": "Add /robots.txt declaring your Sitemap and allowing major search and AI crawlers.",
            })
        geo_score += rob_score
        breakdown.append({
            "id": 9, "category": "GEO", "check": "robots.txt AI Crawler Policy",
            "score": rob_score, "max": 12,
            "status": _score_status(rob_score, 12, warn_if_partial=(rob_score >= 8)),
            "finding": rob_note,
        })

        # 10. /llms.txt Summary Index (10)
        llms_score = 10 if has_llms else 0
        if has_llms:
            llms_note = f"Present ({len(llms_text.strip())} chars)"
        else:
            llms_note = "Missing, <80 chars, or HTML fallback"
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": "Missing /llms.txt AI summary index",
                "detail": "Publish a plain-text Markdown /llms.txt (>=80 chars) linking core pages and factual product specs.",
            })
        geo_score += llms_score
        breakdown.append({
            "id": 10, "category": "GEO", "check": "/llms.txt Summary Index",
            "score": llms_score, "max": 10,
            "status": _score_status(llms_score, 10),
            "finding": llms_note,
        })

        # 11. /llms-full.txt Deep Knowledge File (4)
        llms_full_score = 4 if has_llms_full else 0
        if has_llms_full:
            llms_full_note = f"Present ({len(llms_full_text.strip())} chars)"
        else:
            llms_full_note = "Missing, <120 chars, or HTML fallback"
            issues.append({
                "priority": "P2",
                "category": "geo",
                "title": "Consider adding /llms-full.txt",
                "detail": "Publish a consolidated plain-text knowledge file (>=120 chars) for one-shot LLM context ingestion.",
            })
        geo_score += llms_full_score
        breakdown.append({
            "id": 11, "category": "GEO", "check": "/llms-full.txt Deep Knowledge File",
            "score": llms_full_score, "max": 4,
            "status": "Pass" if has_llms_full else "Warn",
            "finding": llms_full_note,
        })

        # 12. JSON-LD Structured Data (10)
        valid_ld = [t for t in json_ld_types if t != "InvalidJSON-LD"]
        unique_ld = list(dict.fromkeys(json_ld_types))
        if len(valid_ld) >= 2:
            ld_score = 10
            ld_note = ", ".join(list(dict.fromkeys(valid_ld))[:5])
        elif len(valid_ld) == 1:
            ld_score = 7
            ld_note = f"Single type: {valid_ld[0]}"
            issues.append({
                "priority": "P2",
                "category": "geo",
                "title": f"Limited JSON-LD schema (only {valid_ld[0]})",
                "detail": "Combine Organization + SoftwareApplication/WebSite + FAQPage inside an @graph block.",
            })
        else:
            ld_score = 0
            ld_note = "Invalid JSON-LD" if "InvalidJSON-LD" in unique_ld else "None found"
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": "Missing JSON-LD structured data",
                "detail": "Add Schema.org JSON-LD (SoftwareApplication, Organization, FAQPage) for reliable entity extraction.",
            })
        geo_score += ld_score
        breakdown.append({
            "id": 12, "category": "GEO", "check": "JSON-LD Structured Data",
            "score": ld_score, "max": 10,
            "status": _score_status(ld_score, 10),
            "finding": ld_note,
        })

        # 13. SSR Visible Text Density (10)
        if visible_text_len >= 1200:
            ssr_score = 10
            ssr_note = f"{visible_text_len} visible chars"
        elif visible_text_len >= 600:
            ssr_score = 6
            ssr_note = f"{visible_text_len} visible chars (thin)"
            issues.append({
                "priority": "P1",
                "category": "geo",
                "title": f"Thin SSR visible text ({visible_text_len} chars)",
                "detail": "Pre-render core copy, comparisons, and FAQs in raw HTML (target >=1200-1500 chars).",
            })
        else:
            ssr_score = 2
            ssr_note = f"{visible_text_len} visible chars (likely CSR/SPA)"
            issues.append({
                "priority": "P0",
                "category": "geo",
                "title": f"Critically thin SSR text ({visible_text_len} chars)",
                "detail": "AI fetchers rarely run heavy client JS. Enable SSG/SSR or inline semantic HTML.",
            })
        geo_score += ssr_score
        breakdown.append({
            "id": 13, "category": "GEO", "check": "SSR Visible Text Density",
            "score": ssr_score, "max": 10,
            "status": _score_status(ssr_score, 10, warn_if_partial=(ssr_score >= 6)),
            "finding": ssr_note,
        })

        # 14. Accept: text/markdown Negotiation (4)
        md_score = 4 if supports_markdown else 0
        if supports_markdown:
            md_note = f"Supported ({md_ct.split(';', 1)[0]})"
        else:
            md_note = "Not enabled (optional bonus)"
            issues.append({
                "priority": "P2",
                "category": "geo",
                "title": "No Accept: text/markdown content negotiation",
                "detail": "Optional: serve Markdown for Accept: text/markdown requests (only when CDN varies cache by Accept).",
            })
        geo_score += md_score
        breakdown.append({
            "id": 14, "category": "GEO", "check": "Accept: text/markdown Negotiation",
            "score": md_score, "max": 4,
            "status": "Pass" if supports_markdown else "Warn",
            "finding": md_note,
        })

    overall_score = min(100, seo_score + geo_score)
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    issues.sort(key=lambda item: priority_order.get(item["priority"], 9))

    return {
        "url": url,
        "domain": domain,
        "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "region_focus": region_focus,
        "http_status": http_status,
        "final_url": final_url,
        "ttfb_ms": home_ms,
        "ssl_days_left": ssl_days,
        "ssl_issuer": ssl_issuer,
        "ssl_error": ssl_error,
        "overall_score": overall_score,
        "seo_score": seo_score,
        "geo_score": geo_score,
        "text_length": visible_text_len,
        "sitemap_urls": sitemap_urls,
        "hreflang_count": len(hreflangs),
        "has_robots": has_robots,
        "has_sitemap": has_sitemap,
        "has_llms": has_llms,
        "has_llms_full": has_llms_full,
        "supports_markdown": supports_markdown,
        "checks": {
            "title": title,
            "description": description,
            "canonical": canonical,
            "html_lang": meta["html_lang"],
            "h1_list": h1_list[:3],
            "hreflangs": hreflangs,
            "og_count": len(og_tags),
            "og_image": og_tags.get("og:image", ""),
            "twitter_card": meta["twitter_card"],
            "json_ld_types": list(dict.fromkeys(json_ld_types)),
            "has_umami": meta["has_umami"],
            "robots": robots_info,
            "sitemap_alt_used": sitemap_alt_used,
            "sitemap_has_hreflang": sitemap_has_hreflang,
            "server_header": (home.get("headers") or {}).get("server", ""),
        },
        "breakdown": breakdown,
        "issues": issues,
        "error_message": home_err,
    }


def audit_url(raw_url: str, timeout: float = DEFAULT_TIMEOUT, region_focus: str = "global") -> dict[str, Any]:
    """Run a live, read-only 14-point SEO & GEO audit against an http/https URL.

    HTML and Accept: text/markdown negotiation are requested at the normalized
    target URL (preserving any subpath/query), while site-wide assets
    (/robots.txt, /sitemap.xml, /llms.txt, /llms-full.txt) are fetched from the
    origin root.
    """
    scheme, host, base_origin, port = validate_target_url(raw_url)
    page_url = normalize_target_url(raw_url)
    _assert_public_host(host, port, resolve_dns=True)
    clamped_timeout = max(2.0, min(30.0, float(timeout)))

    ssl_days: int | None = None
    ssl_issuer: str | None = None
    ssl_error: str | None = None

    with ThreadPoolExecutor(max_workers=6) as pool:
        ssl_future = (
            pool.submit(_check_ssl_cert, host, port or 443, min(clamped_timeout, 6.0))
            if scheme == "https"
            else None
        )
        home_future = pool.submit(fetch_url, page_url, host, timeout=clamped_timeout)
        robots_future = pool.submit(fetch_url, base_origin + "/robots.txt", host, timeout=clamped_timeout)
        sitemap_future = pool.submit(fetch_url, base_origin + "/sitemap.xml", host, timeout=clamped_timeout)
        llms_future = pool.submit(fetch_url, base_origin + "/llms.txt", host, timeout=clamped_timeout)
        llms_full_future = pool.submit(fetch_url, base_origin + "/llms-full.txt", host, timeout=clamped_timeout)
        md_future = pool.submit(
            fetch_url,
            page_url,
            host,
            timeout=clamped_timeout,
            extra_headers={"Accept": "text/markdown, text/plain;q=0.8"},
        )

        if ssl_future is not None:
            ssl_days, ssl_issuer, ssl_error = ssl_future.result()
        home = home_future.result()
        robots = robots_future.result()
        sitemap = sitemap_future.result()
        llms = llms_future.result()
        llms_full = llms_full_future.result()
        md = md_future.result()

    sitemap_alt_used = False
    if sitemap.get("status") != 200:
        alt = fetch_url(base_origin + "/sitemap-index.xml", host, timeout=clamped_timeout)
        if alt.get("status") == 200:
            sitemap = alt
            sitemap_alt_used = True

    sitemap_urls_override: int | None = None
    sitemap_has_hreflang_override = False
    sm_body = sitemap.get("text") or ""
    if sitemap.get("status") == 200 and "<sitemapindex" in sm_body.lower():
        child_urls: list[str] = []
        for raw_child in _SITEMAP_LOC_RE.findall(sm_body):
            child_url = html.unescape(raw_child).strip()
            cp = urlparse(child_url)
            if cp.scheme.lower() in ("http", "https") and cp.hostname and _hosts_match(cp.hostname, host):
                if child_url not in child_urls:
                    child_urls.append(child_url)
            if len(child_urls) >= 5:
                break
        if child_urls:
            total_child_urls = 0
            any_hreflang = False
            with ThreadPoolExecutor(max_workers=min(5, len(child_urls))) as child_pool:
                child_futs = [
                    child_pool.submit(fetch_url, cu, host, timeout=min(clamped_timeout, 8.0))
                    for cu in child_urls
                ]
                for fut in child_futs:
                    cresp = fut.result()
                    ctext = cresp.get("text") or ""
                    if cresp.get("status") == 200 and "<urlset" in ctext.lower():
                        c_cnt, c_hl = extract_sitemap_count(ctext)
                        total_child_urls += c_cnt
                        any_hreflang = any_hreflang or c_hl
            if total_child_urls > 0:
                sitemap_urls_override = total_child_urls
                sitemap_has_hreflang_override = any_hreflang

    return score_audit_payload(
        domain=host,
        url=page_url,
        home=home,
        robots=robots,
        sitemap=sitemap,
        sitemap_alt_used=sitemap_alt_used,
        llms=llms,
        llms_full=llms_full,
        md=md,
        ssl_days=ssl_days,
        ssl_issuer=ssl_issuer,
        ssl_error=ssl_error,
        region_focus=region_focus,
        sitemap_urls_override=sitemap_urls_override,
        sitemap_has_hreflang_override=sitemap_has_hreflang_override,
    )


def format_markdown_report(result: dict[str, Any]) -> str:
    """Render audit results as a concise Markdown report."""
    ssl_summary = (
        f"Valid ({result['ssl_days_left']}d left" + (f", {result['ssl_issuer']})" if result.get("ssl_issuer") else ")")
        if result.get("ssl_days_left") is not None
        else (result.get("ssl_error") or "No TLS")
    )
    robots_info = (result.get("checks") or {}).get("robots") or {}
    lines = [
        f"## IndexRadar SEO & GEO Audit: `{result['domain']}`",
        "",
        f"- **Overall Score:** **{result['overall_score']}/100** (`SEO {result['seo_score']}/50 + GEO {result['geo_score']}/50`)",
        f"- **HTTP / TLS:** `HTTP {result.get('http_status') or 'ERR'}` · TTFB `{result.get('ttfb_ms', 0)} ms` · TLS: {ssl_summary}",
        f"- **Final URL:** {result.get('final_url')}",
        (
            f"- **Key Signals:** {result['text_length']} visible chars · "
            f"{result['sitemap_urls']} sitemap URLs · {result['hreflang_count']} hreflangs · "
            f"robots.txt ({robots_info.get('explicit_ai_allow', 0)} explicit AI allows, "
            f"{len(robots_info.get('blocked_ai_bots', []))} blocked) · "
            f"llms.txt={'yes' if result['has_llms'] else 'no'} · "
            f"llms-full.txt={'yes' if result['has_llms_full'] else 'no'} · "
            f"markdown={'yes' if result['supports_markdown'] else 'no'}"
        ),
        "",
        "| # | Category | Check | Score | Status | Finding |",
        "| :- | :--- | :--- | :-: | :-: | :--- |",
    ]
    for item in result.get("breakdown", []):
        finding = str(item.get("finding", "")).replace("|", "\\|")
        lines.append(
            f"| {item['id']} | {item['category']} | {item['check']} | "
            f"`{item['score']}/{item['max']}` | {item['status']} | {finding} |"
        )

    issues = result.get("issues", [])
    lines.extend(["", "### Prioritized Issues"])
    if not issues:
        lines.append("- None. All 14 checks passed with zero issues.")
    else:
        for issue in issues:
            lines.append(f"- **[{issue['priority']}]** ({issue['category']}) **{issue['title']}** — {issue['detail']}")

    lines.extend([
        "",
        "---",
        "*Continuous monitoring? Self-host open-source [IndexRadar](https://github.com/nghqqa/indexradar) "
        "([Website](https://radar.nghqqa.cn/) · [Live Demo](https://radar.nghqqa.cn/demo/)) "
        "for hourly audits, Nginx AI crawler radar, IndexNow/Baidu pushes, and GSC/Bing dashboards.*",
    ])
    return "\n".join(lines)


_SITEMAP_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_NON_HTML_EXT_RE = re.compile(
    r"\.(xml|png|jpe?g|webp|gif|svg|ico|pdf|zip|gz|tar|txt|json|css|js|mjs|woff2?|ttf|mp4|webm|mp3)(\?.*)?$",
    re.IGNORECASE,
)


def extract_sitemap_urls(xml_text: str, host: str, limit: int = 20) -> list[str]:
    """Extract evenly sampled same-site HTML candidate URLs from sitemap XML."""
    raw_locs = _SITEMAP_LOC_RE.findall(xml_text or "")
    deduped: list[str] = []
    seen: set[str] = set()
    for raw in raw_locs:
        u = html.unescape(raw).strip()
        if not u or u in seen:
            continue
        parsed = urlparse(u)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
            continue
        if not _hosts_match(parsed.hostname, host):
            continue
        if _NON_HTML_EXT_RE.search(parsed.path or ""):
            continue
        seen.add(u)
        deduped.append(u)

    cap = max(1, min(50, int(limit)))
    if len(deduped) <= cap:
        return deduped
    # Deterministic spread: include first URL and evenly spaced entries across the sitemap
    step = (len(deduped) - 1) / float(cap - 1) if cap > 1 else 1.0
    picked: list[str] = []
    picked_set: set[str] = set()
    for i in range(cap):
        idx = min(len(deduped) - 1, int(round(i * step)))
        cand = deduped[idx]
        if cand not in picked_set:
            picked.append(cand)
            picked_set.add(cand)
    return picked


def crawl_sitemap_sample(
    raw_url: str,
    sample_size: int = 10,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Fetch /sitemap.xml and concurrently audit a sample of inner pages for 4xx/5xx, duplicate titles/descriptions, canonical, H1, and thin content."""
    _, host, base_origin, port = validate_target_url(raw_url)
    _assert_public_host(host, port, resolve_dns=True)
    clamped_timeout = max(2.0, min(30.0, float(timeout)))
    cap = max(1, min(20, int(sample_size)))

    sitemap_url = base_origin + "/sitemap.xml"
    sm_resp = fetch_url(sitemap_url, host, timeout=clamped_timeout)
    if sm_resp.get("status") != 200:
        alt_url = base_origin + "/sitemap-index.xml"
        alt_resp = fetch_url(alt_url, host, timeout=clamped_timeout)
        if alt_resp.get("status") == 200:
            sm_resp = alt_resp
            sitemap_url = alt_url

    if sm_resp.get("status") != 200:
        return {
            "domain": host,
            "sitemap_url": sitemap_url,
            "sitemap_status": sm_resp.get("status"),
            "total_sitemap_urls": 0,
            "sampled_count": 0,
            "ok_count": 0,
            "error_count": 0,
            "duplicate_titles": [],
            "duplicate_descriptions": [],
            "missing_canonical_count": 0,
            "missing_h1_count": 0,
            "thin_pages_count": 0,
            "issues": [
                {
                    "priority": "P0",
                    "category": "seo",
                    "title": "Sitemap unavailable for inner-page sampling",
                    "detail": f"GET {sitemap_url} returned HTTP {sm_resp.get('status') or 'ERR'} ({sm_resp.get('error') or 'unreachable'}).",
                }
            ],
            "pages": [],
        }

    xml_text = sm_resp.get("text") or ""
    # If this is a sitemap index pointing to child .xml files, follow the first same-host child sitemap
    if "<sitemapindex" in xml_text.lower():
        child_locs = _SITEMAP_LOC_RE.findall(xml_text)
        for raw_child in child_locs:
            child_url = html.unescape(raw_child).strip()
            cp = urlparse(child_url)
            if cp.scheme.lower() in ("http", "https") and cp.hostname and _hosts_match(cp.hostname, host):
                child_resp = fetch_url(child_url, host, timeout=clamped_timeout)
                if child_resp.get("status") == 200 and (child_resp.get("text") or ""):
                    xml_text = child_resp.get("text") or ""
                    sitemap_url = child_url
                    break

    total_urls, _ = extract_sitemap_count(xml_text)
    sample_urls = extract_sitemap_urls(xml_text, host, limit=cap)

    def _audit_one(u: str) -> dict[str, Any]:
        resp = fetch_url(u, host, timeout=clamped_timeout)
        st = resp.get("status")
        if st != 200:
            return {
                "url": u,
                "status": st,
                "ttfb_ms": resp.get("ms", 0),
                "title": "",
                "description": "",
                "canonical": "",
                "canonical_ok": False,
                "h1_count": 0,
                "text_length": 0,
                "error": resp.get("error") or f"HTTP {st}",
            }
        meta = parse_html_metadata(resp.get("text") or "")
        canon = (meta.get("canonical") or "").strip()
        canon_ok = False
        if canon:
            cp = urlparse(canon)
            canon_ok = bool(cp.scheme in ("http", "https") and cp.hostname and _hosts_match(cp.hostname, host))
        return {
            "url": u,
            "status": 200,
            "ttfb_ms": resp.get("ms", 0),
            "title": (meta.get("title") or "").strip(),
            "description": (meta.get("description") or "").strip(),
            "canonical": canon,
            "canonical_ok": canon_ok,
            "h1_count": len(meta.get("h1_list") or []),
            "text_length": int(meta.get("visible_text_len") or 0),
            "error": None,
        }

    pages: list[dict[str, Any]] = []
    if sample_urls:
        with ThreadPoolExecutor(max_workers=min(4, len(sample_urls))) as pool:
            pages = list(pool.map(_audit_one, sample_urls))

    ok_pages = [p for p in pages if p["status"] == 200]
    err_pages = [p for p in pages if p["status"] != 200]

    title_map: dict[str, list[str]] = {}
    desc_map: dict[str, list[str]] = {}
    missing_canon = 0
    missing_h1 = 0
    thin_pages = 0
    for p in ok_pages:
        if p["title"]:
            title_map.setdefault(p["title"].lower(), []).append(p["url"])
        if p["description"]:
            desc_map.setdefault(p["description"].lower(), []).append(p["url"])
        if not p["canonical_ok"]:
            missing_canon += 1
        if p["h1_count"] == 0:
            missing_h1 += 1
        if p["text_length"] < 250:
            thin_pages += 1

    dup_titles = [{"value": k, "urls": v} for k, v in title_map.items() if len(v) > 1]
    dup_descs = [{"value": k, "urls": v} for k, v in desc_map.items() if len(v) > 1]

    issues: list[dict[str, str]] = []
    if err_pages:
        sample_bad = ", ".join(f"{p['url']} ({p['status'] or 'ERR'})" for p in err_pages[:3])
        issues.append(
            {
                "priority": "P0",
                "category": "availability",
                "title": f"{len(err_pages)} sampled sitemap URL(s) returned non-200",
                "detail": f"Remove dead links from sitemap.xml or add 301 redirects: {sample_bad}",
            }
        )
    if dup_titles:
        issues.append(
            {
                "priority": "P1",
                "category": "seo",
                "title": f"{len(dup_titles)} duplicate <title> group(s) across sampled pages",
                "detail": "Give each indexable page a unique <title> targeting its own primary intent to avoid keyword cannibalization.",
            }
        )
    if dup_descs:
        issues.append(
            {
                "priority": "P2",
                "category": "seo",
                "title": f"{len(dup_descs)} duplicate meta description group(s)",
                "detail": "Differentiate meta descriptions across subpages to improve SERP CTR.",
            }
        )
    if missing_canon:
        issues.append(
            {
                "priority": "P1",
                "category": "seo",
                "title": f"{missing_canon}/{len(ok_pages)} sampled page(s) missing valid self-domain canonical",
                "detail": "Add a same-origin absolute <link rel=\"canonical\"> tag on every subpage.",
            }
        )
    if missing_h1:
        issues.append(
            {
                "priority": "P1",
                "category": "seo",
                "title": f"{missing_h1}/{len(ok_pages)} sampled page(s) missing <h1>",
                "detail": "Include one clear semantic <h1> headline per page.",
            }
        )
    if thin_pages:
        issues.append(
            {
                "priority": "P2",
                "category": "geo",
                "title": f"{thin_pages}/{len(ok_pages)} sampled page(s) have thin SSR content (<250 chars)",
                "detail": "Expand server-rendered prose or FAQ content so search & AI crawlers can extract complete answers.",
            }
        )

    return {
        "domain": host,
        "sitemap_url": sitemap_url,
        "sitemap_status": 200,
        "total_sitemap_urls": total_urls,
        "sampled_count": len(pages),
        "ok_count": len(ok_pages),
        "error_count": len(err_pages),
        "duplicate_titles": dup_titles,
        "duplicate_descriptions": dup_descs,
        "missing_canonical_count": missing_canon,
        "missing_h1_count": missing_h1,
        "thin_pages_count": thin_pages,
        "issues": issues,
        "pages": pages,
    }


def format_sample_markdown(sample: dict[str, Any]) -> str:
    """Render sitemap inner-page sample audit results as Markdown."""
    lines = [
        f"## Sitemap Inner-Page Sample Audit: `{sample['domain']}`",
        "",
        f"- **Sitemap:** {sample['sitemap_url']} (`{sample['total_sitemap_urls']}` total URLs · `{sample['sampled_count']}` sampled)",
        (
            f"- **Health:** `{sample['ok_count']}/{sample['sampled_count']}` HTTP 200 · "
            f"`{sample['error_count']}` errors · `{len(sample['duplicate_titles'])}` dup titles · "
            f"`{sample['missing_canonical_count']}` missing canonical · `{sample['missing_h1_count']}` missing H1 · "
            f"`{sample['thin_pages_count']}` thin pages"
        ),
        "",
        "| URL | HTTP | TTFB | Canonical | H1 | Chars | Title |",
        "| :--- | :-: | :-: | :-: | :-: | :-: | :--- |",
    ]
    for p in sample.get("pages", []):
        st = f"`{p['status']}`" if p.get("status") else "`ERR`"
        title_cell = (p.get("title") or p.get("error") or "—")[:60].replace("|", "\\|")
        canon_cell = "yes" if p.get("canonical_ok") else "no"
        lines.append(
            f"| {p['url']} | {st} | {p.get('ttfb_ms', 0)}ms | {canon_cell} | {p.get('h1_count', 0)} | {p.get('text_length', 0)} | {title_cell} |"
        )
    lines.extend(["", "### Inner-Page Issues"])
    if not sample.get("issues"):
        lines.append("- None. All sampled sitemap pages passed status, uniqueness, canonical, H1, and content thickness checks.")
    else:
        for iss in sample["issues"]:
            lines.append(f"- **[{iss['priority']}]** ({iss['category']}) **{iss['title']}** — {iss['detail']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only 14-point SEO & GEO audit CLI (IndexRadar rubric: SEO 50 + GEO 50 = 100).",
    )
    parser.add_argument("url", help="Target http:// or https:// URL to audit (e.g. https://example.com)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Output structured JSON instead of Markdown")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="Per-request timeout in seconds (default: 10)")
    parser.add_argument(
        "--region-focus",
        choices=("global", "cn"),
        default="global",
        help="Site audience focus; 'cn' grants a 4/8 hreflang baseline when <2 alternates exist.",
    )
    parser.add_argument(
        "--sample-pages",
        type=int,
        default=0,
        help="Optionally sample and audit N inner URLs from /sitemap.xml (0..20, default: 0).",
    )
    parser.add_argument(
        "--min-score",
        type=int,
        default=0,
        help="CI quality gate: exit with code 3 if overall_score < MIN_SCORE (0..100, default: 0).",
    )
    parser.add_argument(
        "--fail-on-sample-errors",
        action="store_true",
        help="CI quality gate: exit with code 3 if any sampled sitemap page returns non-200.",
    )
    parser.add_argument(
        "--step-summary",
        action="store_true",
        help="Append Markdown output to GITHUB_STEP_SUMMARY when running inside GitHub Actions.",
    )
    args = parser.parse_args(argv)

    try:
        result = audit_url(args.url, timeout=args.timeout, region_focus=args.region_focus)
        sample_result = (
            crawl_sitemap_sample(args.url, sample_size=args.sample_pages, timeout=args.timeout)
            if args.sample_pages and args.sample_pages > 0
            else None
        )
    except ValueError as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc), "url": args.url}, ensure_ascii=False, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        if args.as_json:
            print(json.dumps({"error": f"Unexpected audit error: {exc}", "url": args.url}, ensure_ascii=False, indent=2))
        else:
            print(f"Audit failed: {exc}", file=sys.stderr)
        return 1

    if sample_result is not None:
        result["sitemap_sample"] = sample_result

    md_output = format_markdown_report(result)
    if sample_result is not None:
        md_output = md_output + "\n\n" + format_sample_markdown(sample_result)

    if args.step_summary:
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write(md_output + "\n")

    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(md_output)

    gate_failed = False
    if args.min_score > 0 and int(result.get("overall_score", 0)) < args.min_score:
        print(
            f"CI Gate failed: overall_score {result.get('overall_score', 0)} < min_score {args.min_score}",
            file=sys.stderr,
        )
        gate_failed = True
    if args.fail_on_sample_errors and sample_result is not None and int(sample_result.get("error_count", 0)) > 0:
        print(
            f"CI Gate failed: {sample_result['error_count']} sampled sitemap page(s) returned non-200",
            file=sys.stderr,
        )
        gate_failed = True
    return 3 if gate_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
