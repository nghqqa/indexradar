import os

APP_NAME = os.getenv("APP_NAME", "IndexRadar")
APP_SUBTITLE = os.getenv("APP_SUBTITLE", "SEO & GEO Observatory")
NODE_LABEL = os.getenv("NODE_LABEL", "Self-Hosted")
UMAMI_PUBLIC_URL = os.getenv("UMAMI_PUBLIC_URL", "").strip()
INTERNAL_ROOT_DOMAIN = os.getenv("INTERNAL_ROOT_DOMAIN", "").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "change-me-now")
SESSION_SECRET = os.getenv("SESSION_SECRET", "indexradar-default-secret-change-me")
SESSION_MAX_AGE = int(os.getenv("SESSION_MAX_AGE", str(86400 * 7)))

SEO_DB_URL = os.getenv(
    "SEO_DB_URL",
    "postgresql://indexradar:indexradar@db:5432/indexradar",
)
# Optional: leave blank to run IndexRadar standalone without Umami
UMAMI_DB_URL = os.getenv("UMAMI_DB_URL", "").strip()

NGINX_LOG_DIR = os.getenv("NGINX_LOG_DIR", "/var/log/nginx")
NGINX_BOT_LOG_FILE = os.getenv("NGINX_BOT_LOG_FILE", "indexradar.access.log").strip()
AUDIT_INTERVAL_MINUTES = int(os.getenv("AUDIT_INTERVAL_MINUTES", "60"))
LOG_SYNC_INTERVAL_SECONDS = int(os.getenv("LOG_SYNC_INTERVAL_SECONDS", "60"))
AUDIT_TIMEOUT_SECONDS = float(os.getenv("AUDIT_TIMEOUT_SECONDS", "12.0"))
INDEXNOW_KEY = os.getenv("INDEXNOW_KEY", "").strip()
ALERT_WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL", "").strip()
ALERT_COOLDOWN_MINUTES = int(os.getenv("ALERT_COOLDOWN_MINUTES", "180"))

# Optional initial visibility queries (can be managed directly in the UI)
DEFAULT_VISIBILITY_QUERIES: list[dict[str, str]] = []


def _parse_seed_sites() -> list[dict]:
    """Parse optional SEED_SITES env var (comma-separated domains, e.g. 'example.com,docs.example.com')."""
    raw = os.getenv("SEED_SITES", "").strip()
    if not raw:
        return []
    sites = []
    for item in raw.split(","):
        dom = item.strip().lower().removeprefix("https://").removeprefix("http://").split("/", 1)[0]
        if not dom:
            continue
        sites.append(
            {
                "domain": dom,
                "name": dom,
                "site_type": "owned",
                "region_focus": "global",
                "umami_domain": dom,
                "notes": "Seeded from SEED_SITES",
            }
        )
    return sites


DEFAULT_SITES = _parse_seed_sites()

# 爬虫分类规则（顺序敏感：更具体的 UA 放在前面）
BOT_PATTERNS = [
    # AI 搜索与大模型抓取爬虫
    ("OAI-SearchBot", "ai", "oai-searchbot"),
    ("ChatGPT-User", "ai", "chatgpt-user"),
    ("GPTBot", "ai", "gptbot"),
    ("PerplexityBot", "ai", "perplexitybot"),
    ("Perplexity-User", "ai", "perplexity-user"),
    ("Claude-SearchBot", "ai", "claude-searchbot"),
    ("Claude-User", "ai", "claude-user"),
    ("ClaudeBot", "ai", "claudebot"),
    ("Anthropic-AI", "ai", "anthropic-ai"),
    ("Google-Extended", "ai", "google-extended"),
    ("Applebot-Extended", "ai", "applebot-extended"),
    ("Meta-ExternalAgent", "ai", "meta-externalagent"),
    ("Amazonbot", "ai", "amazonbot"),
    ("CCBot", "ai", "ccbot"),
    ("Cohere-AI", "ai", "cohere-ai"),
    ("DeepSeekBot", "ai", "deepseek"),
    ("YouBot", "ai", "youbot"),
    # 海外传统搜索引擎
    ("Googlebot", "search_global", "googlebot"),
    ("GoogleOther", "search_global", "googleother"),
    ("Bingbot", "search_global", "bingbot"),
    ("Applebot", "search_global", "applebot"),
    ("YandexBot", "search_global", "yandexbot"),
    ("DuckDuckBot", "search_global", "duckduckbot"),
    ("Naver Yeti", "search_global", "yeti/"),
    # 国内搜索引擎
    ("Baiduspider", "search_cn", "baiduspider"),
    ("Bytespider", "search_cn", "bytespider"),
    ("YisouSpider", "search_cn", "yisouspider"),
    ("SogouSpider", "search_cn", "sogou"),
    ("360Spider", "search_cn", "360spider"),
    ("PetalBot", "search_cn", "petalbot"),
    ("Shenma", "search_cn", "shenmaspider"),
]

# 引流来源归因字典（匹配 Umami referrer_domain）
AI_REFERRER_DOMAINS = {
    "chatgpt.com": "ChatGPT",
    "chat.openai.com": "ChatGPT",
    "perplexity.ai": "Perplexity",
    "claude.ai": "Claude",
    "gemini.google.com": "Gemini",
    "copilot.microsoft.com": "Copilot",
    "kimi.moonshot.cn": "Kimi",
    "kimi.com": "Kimi",
    "chat.deepseek.com": "DeepSeek",
    "doubao.com": "豆包",
    "yuanbao.tencent.com": "腾讯元宝",
    "metaso.cn": "秘塔 AI 搜索",
    "n.cn": "纳米搜索",
    "phind.com": "Phind",
    "you.com": "You.com",
    "grok.com": "Grok",
}

SEARCH_REFERRER_RULES = [
    ("google.", "Google", "search_global"),
    ("bing.com", "Bing", "search_global"),
    ("duckduckgo.com", "DuckDuckGo", "search_global"),
    ("yahoo.", "Yahoo", "search_global"),
    ("yandex.", "Yandex", "search_global"),
    ("ecosia.org", "Ecosia", "search_global"),
    ("search.brave.com", "Brave Search", "search_global"),
    ("baidu.com", "百度", "search_cn"),
    ("so.com", "360搜索", "search_cn"),
    ("sogou.com", "搜狗", "search_cn"),
    ("sm.cn", "神马搜索", "search_cn"),
    ("quark.cn", "夸克搜索", "search_cn"),
    ("toutiao.com", "头条搜索", "search_cn"),
]

# robots.txt 重点检查的 AI 爬虫名
KEY_AI_BOTS = [
    "OAI-SearchBot",
    "GPTBot",
    "PerplexityBot",
    "ClaudeBot",
    "Claude-SearchBot",
    "Google-Extended",
]
