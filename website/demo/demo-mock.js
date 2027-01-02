/**
 * IndexRadar Read-Only Static Live Demo Mock Layer
 * Intercepts /api/* fetch requests with realistic, 100% anonymized multi-site telemetry.
 * Zero backend processes, zero database, zero RAM overhead.
 */
(function () {
  "use strict";

  const origFetch = window.fetch.bind(window);
  const NOW = new Date();

  function isZh() {
    try {
      const p = new URLSearchParams(window.location.search).get("lang");
      if (p === "zh") return true;
      if (p === "en") return false;
      const saved = window.localStorage.getItem("indexradar_lang");
      if (saved === "zh") return true;
      if (saved === "en") return false;
    } catch (_) {}
    return (navigator.language || "").toLowerCase().startsWith("zh");
  }

  function syncDemoBanner() {
    const zh = isZh();
    const badge = document.getElementById("demo-badge-label");
    const txt = document.getElementById("demo-ribbon-text");
    const back = document.getElementById("demo-back-link");
    const cta = document.getElementById("demo-deploy-link");
    if (badge) badge.textContent = zh ? "只读在线演示" : "LIVE READ-ONLY DEMO";
    if (txt) {
      txt.textContent = zh
        ? "当前为脱敏示例站群数据 · 纯静态零内存占用 · 可在右上角一键切换 EN / 中文"
        : "Sample anonymized multi-site fleet · Zero backend RAM · Switch EN / 中文 in topbar";
    }
    if (back) {
      back.textContent = zh ? "← 返回官网" : "← Website";
      back.href = zh ? "../zh/" : "../";
    }
    if (cta) cta.textContent = zh ? "GitHub 一键自托管 ↗" : "Deploy on GitHub ↗";
  }

  document.addEventListener("DOMContentLoaded", () => {
    syncDemoBanner();
    document.addEventListener("click", (e) => {
      if (e.target && e.target.closest && e.target.closest("[data-lang-btn]")) {
        setTimeout(syncDemoBanner, 20);
      }
    });
  });

  function isoDaysAgo(days, hourOffset = 0) {
    const d = new Date(NOW.getTime() - days * 86400000 - hourOffset * 3600000);
    return d.toISOString();
  }

  function dateStrDaysAgo(days) {
    const d = new Date(NOW.getTime() - days * 86400000);
    return d.toISOString().slice(0, 10);
  }

  function mdBucket(daysAgo) {
    const d = new Date(NOW.getTime() - daysAgo * 86400000);
    return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }

  const DEMO_SITES = [
    {
      id: 1,
      domain: "cloudkit.dev",
      name: "CloudKit OSS Docs",
      site_type: "owned",
      region_focus: "global",
      umami_domain: "cloudkit.dev",
      notes: "Developer documentation & CLI landing site",
      enabled: true,
      created_at: isoDaysAgo(62),
      updated_at: isoDaysAgo(1),
      audit_id: 410,
      checked_at: isoDaysAgo(0, 1),
      http_status: 200,
      ttfb_ms: 148,
      ssl_days_left: 74,
      overall_score: 96,
      seo_score: 48,
      geo_score: 48,
      text_length: 4280,
      sitemap_urls: 64,
      hreflang_count: 3,
      has_robots: true,
      has_sitemap: true,
      has_llms: true,
      has_llms_full: true,
      supports_markdown: true,
      checks: {
        title: "CloudKit — Lightweight Edge Workers & Local Tunnel CLI",
        description: "Deploy zero-config edge functions, inspect HTTP traffic, and share localhost securely with an MIT-licensed developer CLI.",
        canonical: "https://cloudkit.dev/",
        html_lang: "en",
        h1_list: ["Build and ship edge tools without cloud lock-in"],
        hreflangs: ["en", "zh-CN", "x-default"],
        og_count: 6,
        og_image: "https://cloudkit.dev/og-cover.png",
        twitter_card: "summary_large_image",
        json_ld_types: ["Organization", "SoftwareApplication", "FAQPage"],
        has_umami: true,
        robots: { present: true, has_sitemap_ref: true, blocked_ai_bots: [], explicit_ai_allow: 6 },
        sitemap_alt_used: false,
        sitemap_has_hreflang: true,
        server_header: "nginx",
      },
      issues: [],
      error_message: null,
      base_pv: 4820,
      base_uv: 2140,
      overseas_share: 0.72,
      base_bots: 1680,
      base_ai_bots: 640,
    },
    {
      id: 2,
      domain: "pdfcraft.app",
      name: "PDFCraft Toolbox",
      site_type: "owned",
      region_focus: "global",
      umami_domain: "pdfcraft.app",
      notes: "Browser-local PDF & image compression tools",
      enabled: true,
      created_at: isoDaysAgo(58),
      updated_at: isoDaysAgo(2),
      audit_id: 411,
      checked_at: isoDaysAgo(0, 1),
      http_status: 200,
      ttfb_ms: 212,
      ssl_days_left: 68,
      overall_score: 91,
      seo_score: 45,
      geo_score: 46,
      text_length: 3150,
      sitemap_urls: 48,
      hreflang_count: 3,
      has_robots: true,
      has_sitemap: true,
      has_llms: true,
      has_llms_full: true,
      supports_markdown: false,
      checks: {
        title: "PDFCraft — Free Browser-Local PDF & Image Batch Compressor",
        description: "Compress up to 100MB PDFs and batch-convert images locally in WebAssembly with zero uploads and no watermarks.",
        canonical: "https://pdfcraft.app/",
        html_lang: "en",
        h1_list: ["Fast, private PDF & image tools in your browser"],
        hreflangs: ["en", "zh-CN", "x-default"],
        og_count: 5,
        og_image: "https://pdfcraft.app/og-image.jpg",
        twitter_card: "summary_large_image",
        json_ld_types: ["WebApplication", "FAQPage"],
        has_umami: true,
        robots: { present: true, has_sitemap_ref: true, blocked_ai_bots: [], explicit_ai_allow: 5 },
        sitemap_alt_used: false,
        sitemap_has_hreflang: true,
        server_header: "nginx",
      },
      issues: [
        {
          priority: "P2",
          category: "geo",
          title: "Accept: text/markdown negotiation not enabled",
          detail: "Return concise Markdown for AI agents requesting Accept: text/markdown on non-CDN origins.",
        },
      ],
      error_message: null,
      base_pv: 6390,
      base_uv: 3420,
      overseas_share: 0.44,
      base_bots: 2140,
      base_ai_bots: 790,
    },
    {
      id: 3,
      domain: "promptlab.io",
      name: "PromptLab Studio",
      site_type: "owned",
      region_focus: "global",
      umami_domain: "promptlab.io",
      notes: "Open-source prompt evaluation & MCP sandbox",
      enabled: true,
      created_at: isoDaysAgo(45),
      updated_at: isoDaysAgo(1),
      audit_id: 412,
      checked_at: isoDaysAgo(0, 1),
      http_status: 200,
      ttfb_ms: 286,
      ssl_days_left: 55,
      overall_score: 84,
      seo_score: 44,
      geo_score: 40,
      text_length: 1920,
      sitemap_urls: 22,
      hreflang_count: 2,
      has_robots: true,
      has_sitemap: true,
      has_llms: true,
      has_llms_full: false,
      supports_markdown: false,
      checks: {
        title: "PromptLab — Self-Hosted Prompt Evals & MCP Regression Runner",
        description: "Run deterministic LLM prompt benchmarks, compare model latency, and inspect MCP tool schemas locally.",
        canonical: "https://promptlab.io/",
        html_lang: "en",
        h1_list: ["Deterministic prompt evaluations for AI engineers"],
        hreflangs: ["en", "x-default"],
        og_count: 5,
        og_image: "https://promptlab.io/og.png",
        twitter_card: "summary_large_image",
        json_ld_types: ["SoftwareApplication", "Organization"],
        has_umami: true,
        robots: { present: true, has_sitemap_ref: true, blocked_ai_bots: [], explicit_ai_allow: 4 },
        sitemap_alt_used: false,
        sitemap_has_hreflang: false,
        server_header: "nginx",
      },
      issues: [
        {
          priority: "P1",
          category: "seo",
          title: "Add Chinese / localized hreflang landing pages",
          detail: "Adding /zh/ and comparison pages captures high-intent non-brand developer queries.",
        },
        {
          priority: "P2",
          category: "geo",
          title: "Missing /llms-full.txt complete knowledge pack",
          detail: "Publish /llms-full.txt with CLI examples, benchmarks, and FAQs to boost citation accuracy.",
        },
      ],
      error_message: null,
      base_pv: 2610,
      base_uv: 1180,
      overseas_share: 0.81,
      base_bots: 1190,
      base_ai_bots: 510,
    },
    {
      id: 4,
      domain: "sqlbench.dev",
      name: "SQLBench Cloud",
      site_type: "owned",
      region_focus: "global",
      umami_domain: "sqlbench.dev",
      notes: "PostgreSQL query plan visualizer (new SPA migration)",
      enabled: true,
      created_at: isoDaysAgo(21),
      updated_at: isoDaysAgo(1),
      audit_id: 413,
      checked_at: isoDaysAgo(0, 1),
      http_status: 200,
      ttfb_ms: 495,
      ssl_days_left: 41,
      overall_score: 68,
      seo_score: 36,
      geo_score: 32,
      text_length: 740,
      sitemap_urls: 6,
      hreflang_count: 0,
      has_robots: true,
      has_sitemap: true,
      has_llms: false,
      has_llms_full: false,
      supports_markdown: false,
      checks: {
        title: "SQLBench — PostgreSQL EXPLAIN Plan Analyzer",
        description: "Visualize slow PostgreSQL queries and index bottlenecks in seconds.",
        canonical: "https://sqlbench.dev/",
        html_lang: "en",
        h1_list: ["PostgreSQL EXPLAIN Visualizer"],
        hreflangs: [],
        og_count: 3,
        og_image: "",
        twitter_card: "summary",
        json_ld_types: ["WebSite"],
        has_umami: true,
        robots: { present: true, has_sitemap_ref: true, blocked_ai_bots: [], explicit_ai_allow: 0 },
        sitemap_alt_used: false,
        sitemap_has_hreflang: false,
        server_header: "nginx",
      },
      issues: [
        {
          priority: "P0",
          category: "geo",
          title: "Missing /llms.txt (AI knowledge manifest)",
          detail: "Add structured /llms.txt summarizing features, pricing/license, and key documentation URLs.",
        },
        {
          priority: "P1",
          category: "geo",
          title: "Thin static HTML body (740 chars)",
          detail: "Pre-render feature comparisons and FAQs into initial HTML (target >= 1,500 chars) for non-JS AI bots.",
        },
        {
          priority: "P1",
          category: "seo",
          title: "Sparse Sitemap coverage (6 URLs)",
          detail: "Expand programmatic guide pages (e.g., index tuning, sequential scan fixes) to grow non-brand reach.",
        },
      ],
      error_message: null,
      base_pv: 1120,
      base_uv: 540,
      overseas_share: 0.66,
      base_bots: 520,
      base_ai_bots: 145,
    },
    {
      id: 5,
      domain: "docs.acme-oss.org",
      name: "Acme OSS Hub",
      site_type: "owned",
      region_focus: "cn",
      umami_domain: "docs.acme-oss.org",
      notes: "Chinese developer handbook & release archive",
      enabled: true,
      created_at: isoDaysAgo(80),
      updated_at: isoDaysAgo(3),
      audit_id: 414,
      checked_at: isoDaysAgo(0, 1),
      http_status: 200,
      ttfb_ms: 118,
      ssl_days_left: 82,
      overall_score: 92,
      seo_score: 46,
      geo_score: 46,
      text_length: 5120,
      sitemap_urls: 92,
      hreflang_count: 2,
      has_robots: true,
      has_sitemap: true,
      has_llms: true,
      has_llms_full: true,
      supports_markdown: false,
      checks: {
        title: "Acme OSS — 开源工程实践文档中心",
        description: "面向独立开发者与小团队的自托管架构、Nginx 调优、PostgreSQL 运维与 AI 检索指南。",
        canonical: "https://docs.acme-oss.org/",
        html_lang: "zh-CN",
        h1_list: ["自托管工程实践与开源文档库"],
        hreflangs: ["zh-CN", "x-default"],
        og_count: 5,
        og_image: "https://docs.acme-oss.org/og.png",
        twitter_card: "summary_large_image",
        json_ld_types: ["Organization", "WebSite", "FAQPage"],
        has_umami: true,
        robots: { present: true, has_sitemap_ref: true, blocked_ai_bots: [], explicit_ai_allow: 6 },
        sitemap_alt_used: false,
        sitemap_has_hreflang: false,
        server_header: "nginx",
      },
      issues: [],
      error_message: null,
      base_pv: 3290,
      base_uv: 1480,
      overseas_share: 0.18,
      base_bots: 1420,
      base_ai_bots: 310,
    },
    {
      id: 6,
      domain: "docs.stripe.com",
      name: "Stripe Docs (Benchmark)",
      site_type: "benchmark",
      region_focus: "global",
      umami_domain: null,
      notes: "External SEO & GEO reference benchmark (excluded from owned averages)",
      enabled: true,
      created_at: isoDaysAgo(60),
      updated_at: isoDaysAgo(1),
      audit_id: 415,
      checked_at: isoDaysAgo(0, 1),
      http_status: 200,
      ttfb_ms: 164,
      ssl_days_left: 61,
      overall_score: 98,
      seo_score: 49,
      geo_score: 49,
      text_length: 6840,
      sitemap_urls: 240,
      hreflang_count: 6,
      has_robots: true,
      has_sitemap: true,
      has_llms: true,
      has_llms_full: true,
      supports_markdown: true,
      checks: {
        title: "Stripe Documentation",
        description: "Explore our guides and examples to integrate Stripe.",
        canonical: "https://docs.stripe.com/",
        html_lang: "en",
        h1_list: ["Stripe Documentation"],
        hreflangs: ["en", "zh-CN", "ja", "fr", "de", "x-default"],
        og_count: 6,
        og_image: "https://docs.stripe.com/og.png",
        twitter_card: "summary_large_image",
        json_ld_types: ["Organization", "WebSite", "TechArticle"],
        has_umami: false,
        robots: { present: true, has_sitemap_ref: true, blocked_ai_bots: [], explicit_ai_allow: 6 },
        sitemap_alt_used: false,
        sitemap_has_hreflang: true,
        server_header: "cloudflare",
      },
      issues: [],
      error_message: null,
      base_pv: 0,
      base_uv: 0,
      overseas_share: 0,
      base_bots: 0,
      base_ai_bots: 0,
    },
  ];

  function scaleForDays(days) {
    return Math.max(0.25, days / 7);
  }

  function buildOverview(days) {
    const k = scaleForDays(days);
    const sites = DEMO_SITES.map((s) => {
      const pv = Math.round(s.base_pv * k);
      const uv = Math.round(s.base_uv * k);
      const ov = Math.round(uv * s.overseas_share);
      const cn = Math.max(0, uv - ov);
      const bots = Math.round(s.base_bots * k);
      const aiBots = Math.round(s.base_ai_bots * k);
      return {
        ...s,
        pageviews: pv,
        visitors: uv,
        overseas_visitors: ov,
        cn_visitors: cn,
        bot_hits: bots,
        ai_bot_hits: aiBots,
      };
    });

    const owned = sites.filter((s) => s.site_type === "owned");
    const avgOverall = +(owned.reduce((a, b) => a + b.overall_score, 0) / owned.length).toFixed(1);
    const avgSeo = +(owned.reduce((a, b) => a + b.seo_score, 0) / owned.length).toFixed(1);
    const avgGeo = +(owned.reduce((a, b) => a + b.geo_score, 0) / owned.length).toFixed(1);
    const totalPv = owned.reduce((a, b) => a + b.pageviews, 0);
    const totalUv = owned.reduce((a, b) => a + b.visitors, 0);
    const totalOv = owned.reduce((a, b) => a + b.overseas_visitors, 0);
    const totalAiBots = owned.reduce((a, b) => a + b.ai_bot_hits, 0);
    const totalBots = owned.reduce((a, b) => a + b.bot_hits, 0);
    const totalGlobalBots = Math.round((totalBots - totalAiBots) * 0.62);
    const totalCnBots = Math.max(0, totalBots - totalAiBots - totalGlobalBots);

    const points = Math.min(days, 30);
    const trafficTrend = [];
    const botTrend = [];
    for (let i = points - 1; i >= 0; i--) {
      const wave = 0.84 + 0.28 * Math.sin(i * 0.72) + (points - i) * 0.008;
      trafficTrend.push({
        bucket: mdBucket(i),
        pageviews: Math.round((totalPv / points) * wave),
        visitors: Math.round((totalUv / points) * wave),
      });
      botTrend.push({
        bucket: mdBucket(i),
        ai_hits: Math.round((totalAiBots / points) * (0.85 + 0.3 * Math.cos(i * 0.65))),
        search_hits: Math.round(((totalGlobalBots + totalCnBots) / points) * (0.9 + 0.2 * Math.sin(i * 0.5))),
      });
    }

    const actions = [];
    owned.forEach((s) => {
      (s.issues || []).forEach((iss) => {
        if (iss.priority === "P0" || iss.priority === "P1") {
          actions.push({ domain: s.domain, site_name: s.name, ...iss });
        }
      });
    });

    return {
      days,
      kpis: {
        owned_total: owned.length,
        owned_online: owned.length,
        avg_overall_score: avgOverall,
        avg_seo_score: avgSeo,
        avg_geo_score: avgGeo,
        pageviews: totalPv,
        visitors: totalUv,
        overseas_ratio: totalUv ? +((totalOv / totalUv) * 100).toFixed(1) : 0,
        ai_referrals: Math.round(totalUv * 0.118),
        search_referrals: Math.round(totalUv * 0.446),
        bot_total_hits: totalBots,
        bot_ai_hits: totalAiBots,
        bot_global_search_hits: totalGlobalBots,
        bot_cn_search_hits: totalCnBots,
        bot_error_hits: Math.round(14 * k),
      },
      sites,
      priority_actions: actions,
      weekly_actions: [
        {
          id: "audit_blocker:sqlbench.dev:llms",
          kind: "audit_blocker",
          priority: "P0",
          impact_score: 94,
          domain: "sqlbench.dev",
          site_id: 4,
          target_tab: "site-drawer",
          metric_en: "Score 68/100",
          metric_zh: "评分 68/100",
          title_en: "Publish /llms.txt for AI crawlers",
          title_zh: "补齐 /llms.txt 供 AI 爬虫理解",
          detail_en: "OAI-SearchBot hit 404 on /llms.txt. Publish a concise Markdown site index to lift GEO score.",
          detail_zh: "OAI-SearchBot 访问 /llms.txt 返回 404，建议发布精简 Markdown 索引以提升 GEO 评分。",
        },
        {
          id: "ctr_opportunity:pdfcraft.app:compress-pdf-100mb",
          kind: "ctr_opportunity",
          priority: "P1",
          impact_score: 88,
          domain: "pdfcraft.app",
          site_id: 2,
          target_tab: "search-console",
          metric_en: "420 imps · 6 clicks · #8.4",
          metric_zh: "420 曝光 · 6 点击 · 排名 #8.4",
          title_en: 'Capture clicks for "compress pdf 100mb locally" (GSC)',
          title_zh: "优化高曝光词「compress pdf 100mb locally」点击率（GSC）",
          detail_en: "Already ranking #8.4 with 1.4% CTR. Sharpen <title>, meta description, H1, and add a targeted FAQ answer.",
          detail_zh: "当前平均排名 #8.4、点击率 1.4%，建议针对该词优化 Title、首屏 H1 与 FAQ 问答以承接点击。",
        },
        {
          id: "bot_error:pdfcraft.app:/legacy/v1-compressor",
          kind: "bot_error",
          priority: "P2",
          impact_score: 79,
          domain: "pdfcraft.app",
          site_id: 2,
          target_tab: "bots",
          metric_en: "6 bot errors (7d)",
          metric_zh: "近 7 天 6 次爬虫异常",
          title_en: "Fix crawler errors on /legacy/v1-compressor",
          title_zh: "排查爬虫高频报错路径 /legacy/v1-compressor",
          detail_en: "Googlebot hit 6 404 errors on /legacy/v1-compressor in 7d. Add a 301 redirect to the new compressor route.",
          detail_zh: "近 7 天 Googlebot 访问 /legacy/v1-compressor 触发 6 次 404，建议补 301 重定向至新版压缩页。",
        },
      ],
      traffic_trend: trafficTrend,
      bot_trend: botTrend,
    };
  }

  function buildBots(days, domain) {
    const k = scaleForDays(days);
    const owned = DEMO_SITES.filter((s) => s.site_type === "owned");
    const target = domain && domain !== "all" ? owned.filter((s) => s.domain === domain) : owned;
    const share = target.reduce((a, b) => a + b.base_bots, 0) / owned.reduce((a, b) => a + b.base_bots, 0);
    const m = k * Math.max(share, 0.08);

    const byBot = [
      { bot_name: "Googlebot", bot_category: "search_global", hits: Math.round(1960 * m), s2xx: Math.round(1890 * m), s3xx: Math.round(64 * m), s4xx: Math.round(6 * m), s5xx: 0, avg_ms: 48 },
      { bot_name: "OAI-SearchBot", bot_category: "ai", hits: Math.round(920 * m), s2xx: Math.round(905 * m), s3xx: Math.round(14 * m), s4xx: Math.round(1 * m), s5xx: 0, avg_ms: 36 },
      { bot_name: "Bingbot", bot_category: "search_global", hits: Math.round(880 * m), s2xx: Math.round(852 * m), s3xx: Math.round(25 * m), s4xx: Math.round(3 * m), s5xx: 0, avg_ms: 54 },
      { bot_name: "GPTBot", bot_category: "ai", hits: Math.round(740 * m), s2xx: Math.round(730 * m), s3xx: Math.round(10 * m), s4xx: 0, s5xx: 0, avg_ms: 31 },
      { bot_name: "Baiduspider", bot_category: "search_cn", hits: Math.round(690 * m), s2xx: Math.round(665 * m), s3xx: Math.round(21 * m), s4xx: Math.round(4 * m), s5xx: 0, avg_ms: 62 },
      { bot_name: "ClaudeBot", bot_category: "ai", hits: Math.round(460 * m), s2xx: Math.round(456 * m), s3xx: Math.round(4 * m), s4xx: 0, s5xx: 0, avg_ms: 29 },
      { bot_name: "PerplexityBot", bot_category: "ai", hits: Math.round(340 * m), s2xx: Math.round(336 * m), s3xx: Math.round(4 * m), s4xx: 0, s5xx: 0, avg_ms: 34 },
      { bot_name: "Bytespider", bot_category: "search_cn", hits: Math.round(310 * m), s2xx: Math.round(301 * m), s3xx: Math.round(7 * m), s4xx: Math.round(2 * m), s5xx: 0, avg_ms: 58 },
      { bot_name: "YandexBot", bot_category: "search_global", hits: Math.round(240 * m), s2xx: Math.round(235 * m), s3xx: Math.round(5 * m), s4xx: 0, s5xx: 0, avg_ms: 71 },
      { bot_name: "DeepSeekBot", bot_category: "ai", hits: Math.round(185 * m), s2xx: Math.round(185 * m), s3xx: 0, s4xx: 0, s5xx: 0, avg_ms: 41 },
    ];

    const catAgg = {};
    byBot.forEach((b) => {
      if (!catAgg[b.bot_category]) {
        catAgg[b.bot_category] = { bot_category: b.bot_category, hits: 0, s2xx: 0, s3xx: 0, s4xx: 0, s5xx: 0 };
      }
      catAgg[b.bot_category].hits += b.hits;
      catAgg[b.bot_category].s2xx += b.s2xx;
      catAgg[b.bot_category].s3xx += b.s3xx;
      catAgg[b.bot_category].s4xx += b.s4xx;
      catAgg[b.bot_category].s5xx += b.s5xx;
    });

    const points = Math.min(days, 30);
    const trend = [];
    for (let i = points - 1; i >= 0; i--) {
      const w = 0.85 + 0.3 * Math.sin(i * 0.6);
      trend.push({
        bucket: mdBucket(i),
        ai: Math.round(((catAgg.ai?.hits || 0) / points) * w),
        search_global: Math.round(((catAgg.search_global?.hits || 0) / points) * (0.9 + 0.2 * Math.cos(i * 0.5))),
        search_cn: Math.round(((catAgg.search_cn?.hits || 0) / points) * (0.85 + 0.25 * Math.sin(i * 0.8))),
      });
    }

    const domName = domain && domain !== "all" ? domain : "cloudkit.dev";
    const topPaths = [
      { domain: domName, bot_category: "ai", path: "/llms.txt", hits: Math.round(412 * m), error_hits: 0, last_seen: isoDaysAgo(0, 1) },
      { domain: domName, bot_category: "search_global", path: "/sitemap.xml", hits: Math.round(365 * m), error_hits: 0, last_seen: isoDaysAgo(0, 1) },
      { domain: domName, bot_category: "ai", path: "/llms-full.txt", hits: Math.round(298 * m), error_hits: 0, last_seen: isoDaysAgo(0, 2) },
      { domain: domain === "all" ? "pdfcraft.app" : domName, bot_category: "search_global", path: "/compress-pdf-100mb/", hits: Math.round(274 * m), error_hits: 0, last_seen: isoDaysAgo(0, 2) },
      { domain: domain === "all" ? "promptlab.io" : domName, bot_category: "ai", path: "/guides/mcp-evals/", hits: Math.round(215 * m), error_hits: 0, last_seen: isoDaysAgo(0, 3) },
      { domain: domain === "all" ? "docs.acme-oss.org" : domName, bot_category: "search_cn", path: "/guides/nginx-ai-bots/", hits: Math.round(188 * m), error_hits: 0, last_seen: isoDaysAgo(0, 4) },
      { domain: domain === "all" ? "sqlbench.dev" : domName, bot_category: "ai", path: "/llms.txt", hits: Math.round(42 * m), error_hits: Math.round(42 * m), last_seen: isoDaysAgo(0, 5) },
    ];

    const recentErrors = [
      { seen_at: isoDaysAgo(0, 2), domain: domain === "all" ? "sqlbench.dev" : domName, bot_name: "OAI-SearchBot", bot_category: "ai", status_code: 404, path: "/llms.txt" },
      { seen_at: isoDaysAgo(0, 6), domain: domain === "all" ? "pdfcraft.app" : domName, bot_name: "Googlebot", bot_category: "search_global", status_code: 404, path: "/legacy/v1-compressor" },
      { seen_at: isoDaysAgo(1, 3), domain: domain === "all" ? "docs.acme-oss.org" : domName, bot_name: "Baiduspider", bot_category: "search_cn", status_code: 404, path: "/wp-login.php" },
    ];

    return {
      days,
      domain,
      by_category: Object.values(catAgg),
      by_bot: byBot,
      by_domain: owned.map((s) => {
        const hits = Math.round(s.base_bots * k);
        const ai = Math.round(s.base_ai_bots * k);
        const gl = Math.round((hits - ai) * 0.62);
        return {
          domain: s.domain,
          hits,
          ai_hits: ai,
          global_hits: gl,
          cn_hits: Math.max(0, hits - ai - gl),
          error_hits: s.domain === "sqlbench.dev" ? Math.round(8 * k) : Math.round(2 * k),
        };
      }),
      trend,
      top_paths: topPaths,
      recent_errors: recentErrors,
    };
  }

  function buildTraffic(days, domain) {
    const k = scaleForDays(days);
    const owned = DEMO_SITES.filter((s) => s.site_type === "owned");
    const filtered = domain && domain !== "all" ? owned.filter((s) => s.domain === domain) : owned;
    const bySite = filtered.map((s) => {
      const pv = Math.round(s.base_pv * k);
      const uv = Math.round(s.base_uv * k);
      const ov = Math.round(uv * s.overseas_share);
      return {
        website_id: `demo-${s.id}`,
        name: s.name,
        domain: s.domain,
        pageviews: pv,
        visitors: uv,
        visits: Math.round(uv * 1.24),
        overseas_visitors: ov,
        cn_visitors: Math.max(0, uv - ov),
        avg_lcp_ms: 920 + s.id * 110,
        avg_ttfb_ms: s.ttfb_ms,
      };
    });

    const totalPv = bySite.reduce((a, b) => a + b.pageviews, 0);
    const totalUv = bySite.reduce((a, b) => a + b.visitors, 0);
    const totalOv = bySite.reduce((a, b) => a + b.overseas_visitors, 0);
    const totalCn = bySite.reduce((a, b) => a + b.cn_visitors, 0);
    const ovRatio = totalUv ? +((totalOv / totalUv) * 100).toFixed(1) : 0;

    const aiUv = Math.round(totalUv * 0.118);
    const gSearchUv = Math.round(totalUv * 0.312);
    const cnSearchUv = Math.round(totalUv * 0.134);
    const refUv = Math.round(totalUv * 0.165);
    const intUv = Math.round(totalUv * 0.052);
    const dirUv = Math.max(0, totalUv - aiUv - gSearchUv - cnSearchUv - refUv - intUv);

    const points = Math.min(days, 30);
    const trend = [];
    for (let i = points - 1; i >= 0; i--) {
      const w = 0.85 + 0.25 * Math.sin(i * 0.7);
      trend.push({
        bucket: mdBucket(i),
        pageviews: Math.round((totalPv / points) * w),
        visitors: Math.round((totalUv / points) * w),
      });
    }

    const domLabel = domain && domain !== "all" ? domain : "cloudkit.dev";
    const landingUv = Math.round(totalUv * 0.29);
    const ctaClicks = Math.round(landingUv * 0.146);

    return {
      days,
      summary: {
        pageviews: totalPv,
        visitors: totalUv,
        cn_visitors: totalCn,
        overseas_visitors: totalOv,
        overseas_ratio: ovRatio,
        ai_referrals: aiUv,
        search_referrals: gSearchUv + cnSearchUv,
        seo_landing_visitors: landingUv,
        seo_cta_clicks: ctaClicks,
        seo_cta_rate: landingUv ? +((ctaClicks / landingUv) * 100).toFixed(1) : 0,
      },
      by_site: bySite,
      trend,
      countries: [
        { country: "CN", visitors: totalCn, pageviews: Math.round(totalCn * 2.1) },
        { country: "US", visitors: Math.round(totalOv * 0.42), pageviews: Math.round(totalOv * 0.96) },
        { country: "DE", visitors: Math.round(totalOv * 0.13), pageviews: Math.round(totalOv * 0.28) },
        { country: "JP", visitors: Math.round(totalOv * 0.11), pageviews: Math.round(totalOv * 0.24) },
        { country: "SG", visitors: Math.round(totalOv * 0.1), pageviews: Math.round(totalOv * 0.21) },
        { country: "GB", visitors: Math.round(totalOv * 0.09), pageviews: Math.round(totalOv * 0.19) },
        { country: "CA", visitors: Math.round(totalOv * 0.07), pageviews: Math.round(totalOv * 0.15) },
      ],
      channels: [
        { label: "AI 搜索引流", visitors: aiUv, pageviews: Math.round(aiUv * 2.4) },
        { label: "海外搜索引擎", visitors: gSearchUv, pageviews: Math.round(gSearchUv * 2.1) },
        { label: "国内搜索引擎", visitors: cnSearchUv, pageviews: Math.round(cnSearchUv * 1.9) },
        { label: "外部推荐 / 社媒", visitors: refUv, pageviews: Math.round(refUv * 2.2) },
        { label: "站群内部互跳", visitors: intUv, pageviews: Math.round(intUv * 1.8) },
        { label: "直接访问", visitors: dirUv, pageviews: Math.round(dirUv * 1.7) },
      ],
      top_sources: [
        { channel: "search_global", source: "Google", visitors: Math.round(gSearchUv * 0.78), pageviews: Math.round(gSearchUv * 1.65) },
        { channel: "search_global", source: "Bing", visitors: Math.round(gSearchUv * 0.19), pageviews: Math.round(gSearchUv * 0.4) },
        { channel: "search_cn", source: "百度", visitors: Math.round(cnSearchUv * 0.84), pageviews: Math.round(cnSearchUv * 1.6) },
        { channel: "ai", source: "ChatGPT", visitors: Math.round(aiUv * 0.46), pageviews: Math.round(aiUv * 1.1) },
        { channel: "ai", source: "Perplexity", visitors: Math.round(aiUv * 0.27), pageviews: Math.round(aiUv * 0.65) },
        { channel: "ai", source: "Claude", visitors: Math.round(aiUv * 0.14), pageviews: Math.round(aiUv * 0.34) },
        { channel: "ai", source: "DeepSeek", visitors: Math.round(aiUv * 0.08), pageviews: Math.round(aiUv * 0.18) },
        { channel: "ai", source: "Kimi", visitors: Math.round(aiUv * 0.05), pageviews: Math.round(aiUv * 0.11) },
        { channel: "referral", source: "github.com", visitors: Math.round(refUv * 0.56), pageviews: Math.round(refUv * 1.3) },
        { channel: "referral", source: "news.ycombinator.com", visitors: Math.round(refUv * 0.29), pageviews: Math.round(refUv * 0.68) },
      ],
      top_pages: [
        { domain: domLabel, path: "/", pageviews: Math.round(totalPv * 0.32), visitors: Math.round(totalUv * 0.34) },
        { domain: domain === "all" ? "pdfcraft.app" : domLabel, path: "/compress-pdf-100mb/", pageviews: Math.round(totalPv * 0.16), visitors: Math.round(totalUv * 0.18) },
        { domain: domain === "all" ? "cloudkit.dev" : domLabel, path: "/guides/self-hosted-tunnel/", pageviews: Math.round(totalPv * 0.11), visitors: Math.round(totalUv * 0.12) },
        { domain: domain === "all" ? "promptlab.io" : domLabel, path: "/alternatives/promptfoo/", pageviews: Math.round(totalPv * 0.09), visitors: Math.round(totalUv * 0.09) },
        { domain: domain === "all" ? "docs.acme-oss.org" : domLabel, path: "/guides/nginx-ai-bots/", pageviews: Math.round(totalPv * 0.08), visitors: Math.round(totalUv * 0.08) },
      ],
      seo_landings: [
        { domain: domain === "all" ? "cloudkit.dev" : domLabel, path: "/guides/self-hosted-tunnel/", pageviews: Math.round(totalPv * 0.11), visitors: Math.round(landingUv * 0.36), cta_clicks: Math.round(ctaClicks * 0.41) },
        { domain: domain === "all" ? "promptlab.io" : domLabel, path: "/alternatives/promptfoo/", pageviews: Math.round(totalPv * 0.09), visitors: Math.round(landingUv * 0.28), cta_clicks: Math.round(ctaClicks * 0.32) },
        { domain: domain === "all" ? "pdfcraft.app" : domLabel, path: "/en/batch-pdf-compress/", pageviews: Math.round(totalPv * 0.07), visitors: Math.round(landingUv * 0.22), cta_clicks: Math.round(ctaClicks * 0.19) },
        { domain: domain === "all" ? "docs.acme-oss.org" : domLabel, path: "/guides/nginx-ai-bots/", pageviews: Math.round(totalPv * 0.05), visitors: Math.round(landingUv * 0.14), cta_clicks: Math.round(ctaClicks * 0.08) },
      ],
    };
  }

  function buildGrowth() {
    const owned = DEMO_SITES.filter((s) => s.site_type === "owned");
    const queries = [
      {
        id: 1, domain: "cloudkit.dev", query: "open source self-hosted ngrok alternative CLI", locale: "en", intent_type: "non_brand", enabled: true, created_at: isoDaysAgo(20),
        bing_checked_at: isoDaysAgo(0, 4), bing_matched: true, bing_rank: 4, bing_url: "https://cloudkit.dev/guides/self-hosted-tunnel/", bing_snippet: "CloudKit — Lightweight MIT-licensed edge worker & local tunnel CLI.",
        ai_checked_at: isoDaysAgo(0, 4), ai_matched: true, ai_rank: 2, ai_url: "https://cloudkit.dev/", ai_snippet: "For self-hosted tunneling without SaaS lock-in, CloudKit (cloudkit.dev) provides a lightweight CLI...",
      },
      {
        id: 2, domain: "pdfcraft.app", query: "free online 100MB PDF compressor no upload WebAssembly", locale: "en", intent_type: "non_brand", enabled: true, created_at: isoDaysAgo(18),
        bing_checked_at: isoDaysAgo(0, 4), bing_matched: true, bing_rank: 3, bing_url: "https://pdfcraft.app/compress-pdf-100mb/", bing_snippet: "Compress 100MB PDF files locally in your browser with PDFCraft.",
        ai_checked_at: isoDaysAgo(0, 4), ai_matched: true, ai_rank: 1, ai_url: "https://pdfcraft.app/", ai_snippet: "PDFCraft (pdfcraft.app) processes PDFs entirely inside WebAssembly so files never leave your device...",
      },
      {
        id: 3, domain: "promptlab.io", query: "self-hosted MCP tool evaluation benchmark runner", locale: "en", intent_type: "non_brand", enabled: true, created_at: isoDaysAgo(14),
        bing_checked_at: isoDaysAgo(0, 4), bing_matched: true, bing_rank: 6, bing_url: "https://promptlab.io/guides/mcp-evals/", bing_snippet: "Deterministic MCP schema & prompt regression testing with PromptLab.",
        ai_checked_at: isoDaysAgo(0, 4), ai_matched: true, ai_rank: 3, ai_url: "https://promptlab.io/", ai_snippet: "PromptLab Studio (promptlab.io) supports automated MCP tool schema audits and prompt eval suites.",
      },
      {
        id: 4, domain: "sqlbench.dev", query: "PostgreSQL EXPLAIN analyze visual flamegraph tool", locale: "en", intent_type: "non_brand", enabled: true, created_at: isoDaysAgo(10),
        bing_checked_at: isoDaysAgo(0, 4), bing_matched: false, bing_rank: null, bing_url: "", bing_snippet: "Not found in top 15 results",
        ai_checked_at: isoDaysAgo(0, 4), ai_matched: false, ai_rank: null, ai_url: "", ai_snippet: "Recommended Dalibo explain.dalibo.com, pgMustard, and Depesz (sqlbench.dev not yet cited).",
      },
      {
        id: 5, domain: "docs.acme-oss.org", query: "Nginx 监控 GPTBot ClaudeBot AI 爬虫日志方案", locale: "zh", intent_type: "non_brand", enabled: true, created_at: isoDaysAgo(12),
        bing_checked_at: isoDaysAgo(0, 4), bing_matched: true, bing_rank: 2, bing_url: "https://docs.acme-oss.org/guides/nginx-ai-bots/", bing_snippet: "通过结构化 Nginx TSV 日志实时统计 OAI-SearchBot 与 ClaudeBot 抓取频率。",
        ai_checked_at: isoDaysAgo(0, 4), ai_matched: true, ai_rank: 2, ai_url: "https://docs.acme-oss.org/guides/nginx-ai-bots/", ai_snippet: "可以参考 Acme OSS 文档中的 Nginx TSV 爬虫分类实践...",
      },
      {
        id: 6, domain: "cloudkit.dev", query: "CloudKit OSS CLI", locale: "en", intent_type: "brand", enabled: true, created_at: isoDaysAgo(30),
        bing_checked_at: isoDaysAgo(0, 4), bing_matched: true, bing_rank: 1, bing_url: "https://cloudkit.dev/", bing_snippet: "CloudKit — Lightweight Edge Workers & Local Tunnel CLI.",
        ai_checked_at: isoDaysAgo(0, 4), ai_matched: true, ai_rank: 1, ai_url: "https://cloudkit.dev/", ai_snippet: "CloudKit (cloudkit.dev) is an open-source edge worker and local tunnel CLI.",
      },
    ];

    return {
      shared_indexnow_key: "demo8f3a9c12e4b07d6a5f2e1c9b",
      sites: owned.map((s, idx) => ({
        id: s.id,
        domain: s.domain,
        name: s.name,
        region_focus: s.region_focus,
        indexnow_key_preview: "demo8f3a…1c9b",
        indexnow_ready: s.domain !== "sqlbench.dev",
        has_baidu_token: idx !== 3,
        baidu_push_cursor: (idx * 10 + 10) % Math.max(s.sitemap_urls, 10),
        baidu_remain_today: idx === 3 ? null : idx < 2 ? 0 : 10,
        baidu_quota_exhausted: idx < 2,
      })),
      push_logs: [
        { id: 301, pushed_at: isoDaysAgo(0, 3), domain: "cloudkit.dev", provider: "indexnow", urls_count: 64, http_status: 200, success: true, message: "HTTP 200 (Accepted)", sample_urls: ["https://cloudkit.dev/", "https://cloudkit.dev/guides/self-hosted-tunnel/"] },
        { id: 300, pushed_at: isoDaysAgo(0, 3), domain: "pdfcraft.app", provider: "indexnow", urls_count: 48, http_status: 202, success: true, message: "HTTP 202 (Accepted)", sample_urls: ["https://pdfcraft.app/", "https://pdfcraft.app/compress-pdf-100mb/"] },
        { id: 299, pushed_at: isoDaysAgo(0, 8), domain: "docs.acme-oss.org", provider: "baidu", urls_count: 10, http_status: 200, success: true, message: '{"remain":0,"success":10}', sample_urls: ["https://docs.acme-oss.org/guides/nginx-ai-bots/"] },
        { id: 298, pushed_at: isoDaysAgo(1, 8), domain: "promptlab.io", provider: "baidu", urls_count: 10, http_status: 200, success: true, message: '{"remain":0,"success":10}', sample_urls: ["https://promptlab.io/guides/mcp-evals/"] },
      ],
      queries,
      visibility_summary: {
        total_queries: queries.length,
        non_brand_queries: queries.filter((q) => q.intent_type === "non_brand").length,
        bing_hit_rate: 83.3,
        non_brand_bing_hit_rate: 80.0,
        ai_hit_rate: 83.3,
        ai_enabled: true,
      },
      ai_settings: {
        base_url: "https://api.deepseek.com/v1",
        model: "deepseek-chat",
        has_api_key: true,
      },
    };
  }

  function buildSearchConsole(days, domain, provider) {
    const owned = DEMO_SITES.filter((s) => s.site_type === "owned");
    const domFactor = domain && domain !== "all" ? 0.28 : 1.0;
    const includeGsc = provider === "all" || provider === "gsc";
    const includeBing = provider === "all" || provider === "bing";

    const dailySeries = [];
    let gscClicks = 0, gscImps = 0, bingClicks = 0, bingImps = 0;
    for (let i = days - 1; i >= 0; i--) {
      const growth = 0.78 + ((days - i) / days) * 0.45 + 0.14 * Math.sin(i * 0.65);
      const gc = includeGsc ? Math.round(92 * domFactor * growth) : 0;
      const gi = includeGsc ? Math.round(2840 * domFactor * growth) : 0;
      const bc = includeBing ? Math.round(38 * domFactor * growth) : 0;
      const bi = includeBing ? Math.round(1120 * domFactor * growth) : 0;
      gscClicks += gc;
      gscImps += gi;
      bingClicks += bc;
      bingImps += bi;
      dailySeries.push({
        date: dateStrDaysAgo(i + 2),
        gsc_clicks: gc,
        gsc_impressions: gi,
        bing_clicks: bc,
        bing_impressions: bi,
      });
    }

    const allQueries = [
      { provider: "gsc", domain: "pdfcraft.app", query: "compress 100mb pdf free no upload", clicks: 418, impressions: 6920, ctr_pct: 6.04, avg_position: 3.4 },
      { provider: "gsc", domain: "cloudkit.dev", query: "self hosted ngrok alternative open source", clicks: 312, impressions: 8450, ctr_pct: 3.69, avg_position: 5.2 },
      { provider: "gsc", domain: "promptlab.io", query: "mcp server evaluation framework", clicks: 194, impressions: 7820, ctr_pct: 2.48, avg_position: 7.8 },
      { provider: "bing", domain: "cloudkit.dev", query: "lightweight edge worker cli", clicks: 146, impressions: 4620, ctr_pct: 3.16, avg_position: 4.1 },
      { provider: "gsc", domain: "docs.acme-oss.org", query: "nginx 统计 ai 爬虫 gptbot claudebot", clicks: 128, impressions: 2340, ctr_pct: 5.47, avg_position: 2.9 },
      { provider: "gsc", domain: "pdfcraft.app", query: "batch image compressor webassembly", clicks: 89, impressions: 5410, ctr_pct: 1.65, avg_position: 9.6 },
      { provider: "bing", domain: "promptlab.io", query: "promptfoo self hosted alternative", clicks: 64, impressions: 3290, ctr_pct: 1.95, avg_position: 8.4 },
      { provider: "gsc", domain: "sqlbench.dev", query: "postgres explain visualize slow query", clicks: 31, impressions: 2890, ctr_pct: 1.07, avg_position: 14.2 },
    ].filter((q) => (provider === "all" || q.provider === provider) && (domain === "all" || q.domain === domain));

    const allPages = [
      { provider: "gsc", domain: "pdfcraft.app", page_url: "https://pdfcraft.app/compress-pdf-100mb/", clicks: 540, impressions: 12800, ctr_pct: 4.22, avg_position: 4.1 },
      { provider: "gsc", domain: "cloudkit.dev", page_url: "https://cloudkit.dev/guides/self-hosted-tunnel/", clicks: 382, impressions: 11200, ctr_pct: 3.41, avg_position: 5.4 },
      { provider: "gsc", domain: "promptlab.io", page_url: "https://promptlab.io/guides/mcp-evals/", clicks: 248, impressions: 9400, ctr_pct: 2.64, avg_position: 7.2 },
      { provider: "bing", domain: "cloudkit.dev", page_url: "https://cloudkit.dev/", clicks: 214, impressions: 5980, ctr_pct: 3.58, avg_position: 3.8 },
      { provider: "gsc", domain: "docs.acme-oss.org", page_url: "https://docs.acme-oss.org/guides/nginx-ai-bots/", clicks: 176, impressions: 3420, ctr_pct: 5.15, avg_position: 3.1 },
      { provider: "gsc", domain: "sqlbench.dev", page_url: "https://sqlbench.dev/", clicks: 48, impressions: 3910, ctr_pct: 1.23, avg_position: 13.8 },
    ].filter((p) => (provider === "all" || p.provider === provider) && (domain === "all" || p.domain === domain));

    const opportunities = allQueries.filter((q) => q.impressions >= 10 && q.ctr_pct < 3.5);
    const totalClicks = gscClicks + bingClicks;
    const totalImps = gscImps + bingImps;

    const gscSitemaps = [
      { path: "https://cloudkit.dev/sitemap.xml", lastSubmitted: isoDaysAgo(1), errors: 0, warnings: 0, contents: [{ type: "web", submitted: 64, indexed: 61 }] },
      { path: "https://pdfcraft.app/sitemap.xml", lastSubmitted: isoDaysAgo(1), errors: 0, warnings: 0, contents: [{ type: "web", submitted: 48, indexed: 45 }] },
      { path: "https://promptlab.io/sitemap.xml", lastSubmitted: isoDaysAgo(2), errors: 0, warnings: 0, contents: [{ type: "web", submitted: 22, indexed: 19 }] },
    ];

    const snaps = [
      { provider: "gsc", domain: "demo-fleet", synced_at: isoDaysAgo(0, 6), in_index: 125, crawled_pages: 134, crawl_errors: 0, sitemaps: gscSitemaps },
      ...owned.map((s) => ({
        provider: "bing",
        domain: s.domain,
        synced_at: isoDaysAgo(0, 6),
        in_index: Math.max(4, s.sitemap_urls - 2),
        crawled_pages: s.sitemap_urls + 18,
        crawl_errors: s.domain === "sqlbench.dev" ? 2 : 0,
        sitemaps: [],
      })),
    ];

    return {
      days,
      domain,
      provider,
      summary: {
        total_clicks: totalClicks,
        total_impressions: totalImps,
        avg_ctr_pct: totalImps ? +((totalClicks / totalImps) * 100).toFixed(2) : 0,
        avg_position: 6.2,
        gsc_clicks: gscClicks,
        gsc_impressions: gscImps,
        bing_clicks: bingClicks,
        bing_impressions: bingImps,
        bing_indexed_total: snaps.filter((x) => x.provider === "bing").reduce((a, b) => a + b.in_index, 0),
        opportunities_count: opportunities.length,
        gsc_scope: domain === "all" ? "all" : "exact",
      },
      daily_series: dailySeries,
      top_queries: allQueries,
      opportunities,
      top_pages: allPages,
      index_snapshots: snaps,
      gsc_sitemaps: gscSitemaps,
      config: {
        has_bing_key: true,
        has_gsc_json: true,
        gsc_site_url: "sc-domain:cloudkit.dev",
        gsc_client_email: "indexradar-demo@demo-project.iam.gserviceaccount.com",
        gsc_proxy_url: "",
        sc_ingest_token: "demo-read-only-token-not-active",
        bing_last_sync: isoDaysAgo(0, 6),
        bing_last_error: "",
        gsc_last_sync: isoDaysAgo(0, 5),
        gsc_last_error: "",
      },
    };
  }

  function buildAuditHistory(siteId) {
    const s = DEMO_SITES.find((x) => x.id === siteId) || DEMO_SITES[0];
    const history = [];
    for (let i = 14; i >= 0; i--) {
      const delta = Math.round((i / 14) * 12);
      const ov = Math.max(45, s.overall_score - delta);
      const seo = Math.max(22, Math.round(ov * 0.5));
      const geo = Math.max(20, ov - seo);
      history.push({
        id: 1000 + i,
        checked_at: isoDaysAgo(i * 2),
        http_status: 200,
        ttfb_ms: s.ttfb_ms + Math.round(Math.sin(i) * 28),
        ssl_days_left: s.ssl_days_left + i * 2,
        overall_score: ov,
        seo_score: seo,
        geo_score: geo,
        text_length: Math.max(400, s.text_length - delta * 60),
        sitemap_urls: Math.max(2, s.sitemap_urls - Math.floor(i / 3)),
      });
    }
    return { history };
  }

  function buildAssetPreview(siteId, assetType) {
    const s = DEMO_SITES.find((x) => x.id === siteId) || DEMO_SITES[0];
    const dom = s.domain;
    const assets = {
      robots: {
        path: "/robots.txt",
        ct: "text/plain; charset=utf-8",
        body: `# ${s.name} — Search & AI Crawler Policy\n# Machine-readable manifests: https://${dom}/llms.txt\n\nUser-agent: OAI-SearchBot\nUser-agent: GPTBot\nUser-agent: PerplexityBot\nUser-agent: ClaudeBot\nUser-agent: Googlebot\nUser-agent: Bingbot\nUser-agent: Baiduspider\nUser-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: https://${dom}/sitemap.xml\n`,
      },
      sitemap: {
        path: "/sitemap.xml",
        ct: "application/xml; charset=utf-8",
        body: `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n  <url>\n    <loc>https://${dom}/</loc>\n    <lastmod>${dateStrDaysAgo(1)}</lastmod>\n    <xhtml:link rel="alternate" hreflang="en" href="https://${dom}/" />\n    <xhtml:link rel="alternate" hreflang="zh-CN" href="https://${dom}/zh/" />\n  </url>\n  <url>\n    <loc>https://${dom}/guides/</loc>\n    <lastmod>${dateStrDaysAgo(2)}</lastmod>\n  </url>\n</urlset>\n`,
      },
      llms: {
        path: "/llms.txt",
        ct: "text/markdown; charset=utf-8",
        body: s.has_llms
          ? `# ${s.name}\n\n> ${s.checks.description}\n\n## Core Pages\n- [Homepage](https://${dom}/)\n- [Documentation & Guides](https://${dom}/guides/)\n- [Full Context Pack](https://${dom}/llms-full.txt)\n- [Sitemap](https://${dom}/sitemap.xml)\n`
          : "",
      },
      "llms-full": {
        path: "/llms-full.txt",
        ct: "text/markdown; charset=utf-8",
        body: s.has_llms_full
          ? `# ${s.name} — Complete Technical Reference\n\n## Overview\n${s.checks.description}\n\n## Architecture & Benchmarks\n- License: MIT\n- Self-hosted friendly with zero mandatory SaaS dependencies\n- Average TTFB: ${s.ttfb_ms} ms\n\n## Frequently Asked Questions\nQ: How do I self-host ${s.name}?\nA: Run \`docker compose up -d\` and expose HTTPS via Nginx or Caddy.\n`
          : "",
      },
    };
    const item = assets[assetType] || assets.robots;
    const ok = Boolean(item.body);
    return {
      url: `https://${dom}${item.path}`,
      status: ok ? 200 : 404,
      ms: 42 + siteId * 7,
      content_type: item.ct,
      content: item.body || "(404 Not Found — configure this asset to improve your GEO score)",
    };
  }

  function jsonResponse(data, status = 200) {
    return new Response(JSON.stringify(data), {
      status,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  window.fetch = async function (input, init) {
    const rawUrl = typeof input === "string" ? input : input?.url || "";
    const url = new URL(rawUrl, window.location.origin);
    if (!url.pathname.startsWith("/api/")) {
      return origFetch(input, init);
    }

    const method = ((init && init.method) || "GET").toUpperCase();
    const p = url.pathname;

    if (p === "/api/auth/status") {
      return jsonResponse({
        authenticated: true,
        app_name: "IndexRadar",
        app_subtitle: "Read-Only Live Demo",
        node_label: "Demo Sandbox",
        umami_url: "",
        umami_enabled: true,
      });
    }

    if (method !== "GET") {
      const msg = isZh()
        ? "只读演示模式 — 请通过 Docker Compose 自托管部署后执行实时写入操作。"
        : "Read-only demo mode — deploy IndexRadar via Docker Compose to run live actions.";
      return jsonResponse({ detail: msg }, 403);
    }

    if (p === "/api/overview") {
      const days = Math.max(1, Math.min(90, Number(url.searchParams.get("days")) || 7));
      return jsonResponse(buildOverview(days));
    }
    if (p === "/api/bots") {
      const days = Math.max(1, Math.min(90, Number(url.searchParams.get("days")) || 7));
      const domain = url.searchParams.get("domain") || "all";
      return jsonResponse(buildBots(days, domain));
    }
    if (p === "/api/traffic") {
      const days = Math.max(1, Math.min(90, Number(url.searchParams.get("days")) || 7));
      const domain = url.searchParams.get("domain") || "all";
      return jsonResponse(buildTraffic(days, domain));
    }
    if (p === "/api/growth/overview") {
      return jsonResponse(buildGrowth());
    }
    if (p === "/api/search-console/report") {
      const days = Math.max(7, Math.min(90, Number(url.searchParams.get("days")) || 30));
      const domain = url.searchParams.get("domain") || "all";
      const provider = url.searchParams.get("provider") || "all";
      return jsonResponse(buildSearchConsole(days, domain, provider));
    }
    if (p === "/api/sites") {
      return jsonResponse({ sites: DEMO_SITES });
    }
    if (p === "/api/settings/webhook") {
      return jsonResponse({
        configured: true,
        from_env: false,
        webhook_url_masked: "https://hooks.slack.com/se…DEMO01",
        weekly_digest_enabled: true,
        weekly_digest_lang: isZh() ? "zh" : "en",
        last_sent: isoDaysAgo(1, 0),
        last_status: "OK (HTTP 200)",
      });
    }
    const histMatch = p.match(/^\/api\/audits\/(\d+)\/history$/);
    if (histMatch) {
      return jsonResponse(buildAuditHistory(Number(histMatch[1])));
    }
    const assetMatch = p.match(/^\/api\/sites\/(\d+)\/asset$/);
    if (assetMatch) {
      const assetType = url.searchParams.get("asset_type") || "robots";
      return jsonResponse(buildAssetPreview(Number(assetMatch[1]), assetType));
    }
    const sampleMatch = p.match(/^\/api\/sites\/(\d+)\/sample-audit$/);
    if (sampleMatch) {
      const sid = Number(sampleMatch[1]);
      const s = DEMO_SITES.find((x) => x.id === sid) || DEMO_SITES[0];
      const dom = s.domain;
      const pages = [
        { url: `https://${dom}/`, status: 200, ttfb_ms: s.ttfb_ms, title: s.checks.title, canonical_ok: true, h1_count: 1, text_length: s.text_length, error: null },
        { url: `https://${dom}/guides/`, status: 200, ttfb_ms: s.ttfb_ms + 18, title: `${s.name} Guides & Architecture`, canonical_ok: true, h1_count: 1, text_length: 2450, error: null },
        { url: `https://${dom}/pricing/`, status: 200, ttfb_ms: s.ttfb_ms + 24, title: `${s.name} Pricing & Self-Hosting`, canonical_ok: true, h1_count: 1, text_length: 1620, error: null },
        { url: `https://${dom}/changelog/`, status: sid === 4 ? 404 : 200, ttfb_ms: s.ttfb_ms + 32, title: sid === 4 ? "" : `${s.name} Release Notes`, canonical_ok: sid !== 4, h1_count: sid === 4 ? 0 : 1, text_length: sid === 4 ? 0 : 1180, error: sid === 4 ? "HTTP 404" : null },
      ];
      const okCount = pages.filter((x) => x.status === 200).length;
      return jsonResponse({
        domain: dom,
        sitemap_url: `https://${dom}/sitemap.xml`,
        total_sitemap_urls: s.sitemap_urls || 24,
        sampled_count: pages.length,
        ok_count: okCount,
        error_count: pages.length - okCount,
        duplicate_titles: [],
        missing_canonical_count: pages.filter((x) => x.status === 200 && !x.canonical_ok).length,
        missing_h1_count: pages.filter((x) => x.status === 200 && x.h1_count === 0).length,
        thin_pages_count: 0,
        pages,
      });
    }

    return jsonResponse({ detail: "Demo endpoint not mocked" }, 404);
  };
})();
