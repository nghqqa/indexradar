const state = {
  tab: "overview",
  days: 7,
  domain: "all",
  search: "",
  overview: null,
  bots: null,
  traffic: null,
  growth: null,
  sc: null,
  scProvider: "all",
  scSubtab: "queries",
  sites: [],
  charts: {},
  drawerSiteId: null,
  drawerTab: "diag",
  drawerAsset: "robots",
  drawerAssetText: "",
};

const TAB_TITLES = {
  overview: "站群总览",
  audits: "SEO & GEO 体检",
  bots: "搜索 & AI 爬虫雷达",
  traffic: "全球流量归因",
  "search-console": "搜索表现 (GSC / Bing)",
  growth: "推送与可见度",
  sites: "站点与标杆管理",
};

const CAT_LABELS = {
  ai: { text: "AI 爬虫", cls: "pill-blue" },
  search_global: { text: "海外搜索", cls: "pill-ok" },
  search_cn: { text: "国内搜索", cls: "pill-warn" },
  referral: { text: "外链推荐", cls: "" },
  internal: { text: "站群互跳", cls: "" },
  direct: { text: "直接访问", cls: "" },
};

const AVATAR_PALETTES = [
  ["#eff6ff", "#1d4ed8"],
  ["#ecfdf5", "#047857"],
  ["#fff7ed", "#c2410c"],
  ["#f5f3ff", "#6d28d9"],
  ["#fdf2f8", "#be185d"],
  ["#f0f9ff", "#0369a1"],
  ["#f8fafc", "#334155"],
];

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function esc(v) {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString("zh-CN");
}

function scoreTone(score) {
  if (score == null) return "";
  if (score >= 85) return "s-high";
  if (score >= 60) return "s-mid";
  return "s-low";
}

function siteAvatarHtml(domain, name) {
  let h = 0;
  for (let i = 0; i < domain.length; i++) h = (h * 31 + domain.charCodeAt(i)) >>> 0;
  const [bg, fg] = AVATAR_PALETTES[h % AVATAR_PALETTES.length];
  const ch = (domain.replace(/^www\./, "")[0] || name?.[0] || "S").toUpperCase();
  return `<span class="site-avatar" style="background:${bg};color:${fg}">${esc(ch)}</span>`;
}

function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 2600);
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (res.status === 401) {
    showLogin();
    throw new Error("Unauthorized");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function showLogin() {
  $("#app-shell").hidden = true;
  $("#login-view").hidden = false;
  setTimeout(() => $("#login-password")?.focus(), 50);
}

function showApp() {
  $("#login-view").hidden = true;
  $("#app-shell").hidden = false;
}

function getChart(id) {
  if (typeof echarts === "undefined") return null;
  const el = document.getElementById(id);
  if (!el) return null;
  if (state.charts[id]) state.charts[id].dispose();
  const c = echarts.init(el);
  state.charts[id] = c;
  return c;
}

const CHART_TOOLTIP = {
  backgroundColor: "rgba(255,255,255,0.96)",
  borderColor: "rgba(15,23,42,0.1)",
  borderWidth: 1,
  padding: [10, 12],
  textStyle: { color: "#0f172a", fontSize: 12 },
  extraCssText: "box-shadow: 0 8px 24px rgba(15,23,42,0.1); border-radius: 10px;",
};

window.addEventListener("resize", () => {
  Object.values(state.charts).forEach((c) => c && c.resize());
});

// ---------- 导航与筛选 ----------
function closeMobileNav() {
  $("#sidebar").classList.remove("open");
  $("#sidebar-scrim").hidden = true;
}

function switchTab(tab) {
  state.tab = tab;
  $("#page-title").textContent = TAB_TITLES[tab] || tab;
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
  // 仅在爬虫、流量与官方搜索表现页显示单站过滤下拉，减少视觉噪声
  const showDomFilter = tab === "bots" || tab === "traffic" || tab === "search-console";
  $("#domain-filter-wrap").hidden = !showDomFilter;
  closeMobileNav();
  loadActiveTab();
}

async function loadActiveTab() {
  try {
    if (state.tab === "overview" || state.tab === "audits") {
      await loadOverview();
    } else if (state.tab === "bots") {
      await loadBots();
    } else if (state.tab === "traffic") {
      await loadTraffic();
    } else if (state.tab === "search-console") {
      await loadSearchConsole();
    } else if (state.tab === "growth") {
      await loadGrowth();
    } else if (state.tab === "sites") {
      await loadSites();
    }
  } catch (err) {
    if (err.message !== "Unauthorized") toast(`加载失败：${err.message}`);
  }
}

function syncDomainSelector(sites) {
  const sel = $("#global-domain");
  const cur = state.domain;
  const opts = ['<option value="all">全部站点</option>'];
  sites
    .filter((s) => s.site_type === "owned")
    .forEach((s) => {
      opts.push(`<option value="${esc(s.domain)}">${esc(s.name)} (${esc(s.domain)})</option>`);
    });
  sel.innerHTML = opts.join("");
  sel.value = sites.some((s) => s.domain === cur) ? cur : "all";
  state.domain = sel.value;
}

// ---------- 1. 总览 & 2. 体检矩阵 ----------
async function loadOverview() {
  const data = await api(`/api/overview?days=${state.days}`);
  state.overview = data;
  state.sites = data.sites;
  syncDomainSelector(data.sites);
  const latestAudit = data.sites.map((s) => s.checked_at).filter(Boolean).sort().pop();
  $("#last-sync-meta").textContent = latestAudit ? `最近体检 ${latestAudit.slice(5, 16).replace("T", " ")}` : "";
  renderOverview(data);
  renderAuditMatrix(data.sites);
}

function renderOverview(data) {
  const k = data.kpis;
  const offlineCount = k.owned_total - k.owned_online;
  $("#overview-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-top">
        <span class="metric-label">站群综合评分</span>
        <span class="pill ${k.avg_overall_score >= 85 ? "pill-ok" : "pill-warn"}">自有 ${k.owned_total} 站</span>
      </div>
      <div class="metric-val-row">
        <span class="metric-value num">${k.avg_overall_score}</span>
        <span class="metric-unit">/ 100</span>
      </div>
      <div class="metric-foot num">SEO <strong>${k.avg_seo_score}/50</strong> · GEO <strong>${k.avg_geo_score}/50</strong></div>
    </div>
    <div class="metric-cell">
      <div class="metric-top">
        <span class="metric-label">在线健康率</span>
        ${offlineCount > 0 ? `<span class="pill pill-err">${offlineCount} 异常</span>` : `<span class="pill pill-ok">全部 200</span>`}
      </div>
      <div class="metric-val-row">
        <span class="metric-value num">${k.owned_online} / ${k.owned_total}</span>
      </div>
      <div class="metric-foot">每小时自动巡检 HTTPS 与 SSL</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top">
        <span class="metric-label">全站访客 · 近 ${data.days} 天</span>
        <span class="pill">海外 ${k.overseas_ratio}%</span>
      </div>
      <div class="metric-val-row">
        <span class="metric-value num">${fmtNum(k.visitors)}</span>
        <span class="metric-unit">UV</span>
      </div>
      <div class="metric-foot num">PV <strong>${fmtNum(k.pageviews)}</strong> · 自然引流 <strong>${fmtNum(k.search_referrals + k.ai_referrals)}</strong></div>
    </div>
    <div class="metric-cell">
      <div class="metric-top">
        <span class="metric-label">搜索 &amp; AI 爬虫抓取</span>
        ${k.bot_error_hits > 0 ? `<span class="pill pill-warn">${k.bot_error_hits} 异常</span>` : `<span class="pill pill-blue">AI ${fmtNum(k.bot_ai_hits)}</span>`}
      </div>
      <div class="metric-val-row">
        <span class="metric-value num">${fmtNum(k.bot_total_hits)}</span>
        <span class="metric-unit">次</span>
      </div>
      <div class="metric-foot num">AI <strong>${fmtNum(k.bot_ai_hits)}</strong> · 海外 <strong>${fmtNum(k.bot_global_search_hits)}</strong> · 国内 <strong>${fmtNum(k.bot_cn_search_hits)}</strong></div>
    </div>
  `;

  const c = getChart("chart-overview-trend");
  if (c) {
    const bucketSet = new Set([
      ...(data.traffic_trend || []).map((x) => x.bucket),
      ...(data.bot_trend || []).map((x) => x.bucket),
    ]);
    const labels = Array.from(bucketSet).sort();
    const tMap = Object.fromEntries((data.traffic_trend || []).map((x) => [x.bucket, x]));
    const bMap = Object.fromEntries((data.bot_trend || []).map((x) => [x.bucket, x]));
    c.setOption({
      tooltip: { trigger: "axis", ...CHART_TOOLTIP },
      grid: { top: 14, left: 38, right: 16, bottom: 26 },
      xAxis: {
        type: "category",
        data: labels,
        boundaryGap: false,
        axisLine: { lineStyle: { color: "#e2e8f0" } },
        axisTick: { show: false },
        axisLabel: { color: "#94a3b8", fontSize: 11 },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: "#f1f5f9" } },
        axisLabel: { color: "#94a3b8", fontSize: 11 },
      },
      series: [
        {
          name: "人类 PV",
          type: "line",
          smooth: 0.35,
          showSymbol: false,
          symbolSize: 6,
          data: labels.map((l) => tMap[l]?.pageviews || 0),
          lineStyle: { width: 2.2, color: "#0f172a" },
          itemStyle: { color: "#0f172a" },
          areaStyle: {
            color: {
              type: "linear", x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [{ offset: 0, color: "rgba(15,23,42,0.09)" }, { offset: 1, color: "rgba(15,23,42,0)" }],
            },
          },
        },
        {
          name: "传统搜索爬虫",
          type: "line",
          smooth: 0.35,
          showSymbol: false,
          symbolSize: 6,
          data: labels.map((l) => bMap[l]?.search_hits || 0),
          lineStyle: { width: 2, color: "#0071e3" },
          itemStyle: { color: "#0071e3" },
        },
        {
          name: "AI 爬虫",
          type: "line",
          smooth: 0.35,
          showSymbol: false,
          symbolSize: 6,
          data: labels.map((l) => bMap[l]?.ai_hits || 0),
          lineStyle: { width: 2, color: "#10b981" },
          itemStyle: { color: "#10b981" },
        },
      ],
    });
  }

  // 优先整改雷达
  const actions = data.priority_actions || [];
  $("#priority-count").textContent = `${actions.length} 项`;
  const plist = $("#priority-list");
  if (!actions.length) {
    plist.innerHTML = `
      <div class="healthy-card">
        <div class="healthy-icon">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polyline points="20 6 9 17 4 12"/></svg>
        </div>
        <h4 class="healthy-title">全站 P0 / P1 短板已清零</h4>
        <p class="healthy-desc">自有 ${k.owned_total} 个站点的核心元标签、Sitemap、llms.txt 与 AI 爬虫策略均处于健康状态。建议持续观察爬虫抓取走势并推送新页面。</p>
        <div class="healthy-actions">
          <button class="btn btn-secondary btn-xs" data-jump-tab="growth">前往主动推送</button>
          <button class="btn btn-secondary btn-xs" data-jump-tab="bots">查看爬虫雷达</button>
        </div>
      </div>`;
  } else {
    plist.innerHTML = actions
      .map(
        (a) => `
      <div class="issue-item">
        <div class="issue-top">
          <span class="pill ${a.priority === "P0" ? "pill-err" : "pill-warn"}">${esc(a.priority)}</span>
          <span class="mono" style="color:var(--ink-2)">${esc(a.domain)}</span>
          <span class="issue-title">${esc(a.title)}</span>
        </div>
        <div class="issue-detail">${esc(a.detail)}</div>
      </div>`
      )
      .join("");
  }

  // 全站综合态势表
  const q = state.search.trim().toLowerCase();
  const filtered = data.sites.filter(
    (s) => !q || s.domain.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)
  );
  $("#overview-sites-table tbody").innerHTML = filtered
    .map((s) => {
      const tone = scoreTone(s.overall_score);
      const stHtml =
        s.http_status == null
          ? `<span class="pill">未体检</span>`
          : s.http_status === 200
          ? `<span class="status-line num"><span class="dot-ok"></span>200 · ${s.ttfb_ms ?? "-"}ms</span>`
          : `<span class="pill pill-err">HTTP ${s.http_status}</span>`;

      const infra = [
        { k: "robots", ok: s.has_robots },
        { k: `sm:${s.sitemap_urls || 0}`, ok: s.has_sitemap && (s.sitemap_urls || 0) >= 10 },
        { k: "llms", ok: s.has_llms },
        { k: `i18n:${s.hreflang_count || 0}`, ok: (s.hreflang_count || 0) >= 2 || s.region_focus === "cn" },
      ]
        .map((f) => `<span class="infra-item ${f.ok ? "" : "is-miss"}"><i></i>${f.k}</span>`)
        .join("");

      return `
      <tr class="clickable" data-open-site="${s.id}">
        <td>
          <div class="site-id">
            ${siteAvatarHtml(s.domain, s.name)}
            <div class="site-meta">
              <div class="site-name-row">
                <span>${esc(s.name)}</span>
                ${s.site_type === "benchmark" ? `<span class="pill pill-blue">标杆</span>` : ""}
              </div>
              <div class="site-domain-row mono">
                <span>${esc(s.domain)}</span>
                <a class="ext-link" href="https://${esc(s.domain)}" target="_blank" rel="noopener" onclick="event.stopPropagation()" title="新标签打开">↗</a>
              </div>
            </div>
          </div>
        </td>
        <td>${stHtml}</td>
        <td>
          <div class="score-cell">
            <span class="score-val num ${tone}">${s.overall_score ?? "-"}</span>
            <div class="score-bar"><div class="score-fill ${tone}" style="width:${s.overall_score || 0}%"></div></div>
          </div>
        </td>
        <td class="num" style="color:var(--ink-2)">${s.seo_score ?? "-"} <span style="color:var(--ink-3)">/</span> ${s.geo_score ?? "-"}</td>
        <td><div class="infra-row">${infra}</div></td>
        <td class="col-right num">${s.site_type === "benchmark" ? "—" : `<strong>${fmtNum(s.visitors)}</strong> <span style="color:var(--ink-3)">/ ${fmtNum(s.pageviews)}</span>`}</td>
        <td class="col-right num">${s.site_type === "benchmark" ? "—" : `<strong>${fmtNum(s.bot_hits)}</strong> <span style="color:var(--accent)">(${fmtNum(s.ai_bot_hits)} AI)</span>`}</td>
        <td class="col-right">
          <button class="btn btn-secondary btn-xs" data-open-site="${s.id}">工作台</button>
        </td>
      </tr>`;
    })
    .join("");
}

function renderAuditMatrix(sites) {
  const q = state.search.trim().toLowerCase();
  const list = sites.filter((s) => !q || s.domain.toLowerCase().includes(q) || s.name.toLowerCase().includes(q));
  const yn = (v, critical = true) =>
    v ? `<span class="ck-ok">✓</span>` : `<span class="${critical ? "ck-err" : "ck-no"}">${critical ? "✕" : "—"}</span>`;
  $("#audit-matrix-table tbody").innerHTML = list
    .map((s) => {
      const tone = scoreTone(s.overall_score);
      const ld = s.checks?.json_ld_types?.length || 0;
      return `
      <tr class="clickable" data-open-site="${s.id}">
        <td>
          <div class="site-id">
            ${siteAvatarHtml(s.domain, s.name)}
            <div class="site-meta">
              <div class="site-name-row">${esc(s.name)} ${s.site_type === "benchmark" ? `<span class="pill pill-blue">标杆</span>` : ""}</div>
              <div class="site-domain-row mono">${esc(s.domain)}</div>
            </div>
          </div>
        </td>
        <td>
          <div class="score-cell">
            <span class="score-val num ${tone}">${s.overall_score ?? "-"}</span>
            <div class="score-bar"><div class="score-fill ${tone}" style="width:${s.overall_score || 0}%"></div></div>
          </div>
        </td>
        <td class="col-right num">${s.seo_score ?? "-"}</td>
        <td class="col-right num">${s.geo_score ?? "-"}</td>
        <td class="col-right num">${s.text_length < 600 ? `<span class="pill pill-err">${fmtNum(s.text_length)}</span>` : fmtNum(s.text_length) + " 字"}</td>
        <td class="col-right num">${s.has_sitemap ? fmtNum(s.sitemap_urls) + " 页" : `<span class="ck-err">缺失</span>`}</td>
        <td class="col-right num">${s.hreflang_count || 0}</td>
        <td class="col-right num">${ld > 0 ? ld : `<span class="ck-err">0</span>`}</td>
        <td class="col-center">${yn(s.has_robots)}</td>
        <td class="col-center">${yn(s.has_llms)}</td>
        <td class="col-center">${yn(s.has_llms_full, false)}</td>
        <td class="col-center">${yn(s.supports_markdown, false)}</td>
        <td class="col-right num">${s.ssl_days_left != null ? (s.ssl_days_left <= 14 ? `<span class="pill pill-err">${s.ssl_days_left}天</span>` : `${s.ssl_days_left}天`) : "—"}</td>
        <td class="col-right"><button class="btn btn-secondary btn-xs" data-open-site="${s.id}">诊断</button></td>
      </tr>`;
    })
    .join("");
}

// ---------- 3. 爬虫雷达 ----------
async function loadBots() {
  const data = await api(`/api/bots?days=${state.days}&domain=${encodeURIComponent(state.domain)}`);
  state.bots = data;

  const catMap = Object.fromEntries((data.by_category || []).map((x) => [x.bot_category, x]));
  const ai = catMap.ai?.hits || 0;
  const sg = catMap.search_global?.hits || 0;
  const sc = catMap.search_cn?.hits || 0;
  const errTot = (data.by_category || []).reduce((acc, r) => acc + (r.s4xx || 0) + (r.s5xx || 0), 0);

  $("#bot-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">爬虫总抓取</span><span class="pill">近 ${data.days} 天</span></div>
      <div class="metric-val-row"><span class="metric-value num">${fmtNum(ai + sg + sc)}</span><span class="metric-unit">次</span></div>
      <div class="metric-foot">${esc(data.domain === "all" ? "全部站点汇总" : data.domain)}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">AI 搜索与模型爬虫</span><span class="pill pill-blue">GEO</span></div>
      <div class="metric-val-row"><span class="metric-value num" style="color:var(--accent)">${fmtNum(ai)}</span><span class="metric-unit">次</span></div>
      <div class="metric-foot">OAI-SearchBot · GPTBot · Perplexity · Claude</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">海外 / 国内传统搜索</span></div>
      <div class="metric-val-row"><span class="metric-value num">${fmtNum(sg)} / ${fmtNum(sc)}</span></div>
      <div class="metric-foot">Google · Bing vs 百度 · 字节 · 神马</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">异常阻断（4xx / 5xx）</span>${errTot > 0 ? `<span class="pill pill-err">需留意</span>` : `<span class="pill pill-ok">健康</span>`}</div>
      <div class="metric-val-row"><span class="metric-value num" style="${errTot > 0 ? "color:var(--err)" : ""}">${fmtNum(errTot)}</span><span class="metric-unit">次</span></div>
      <div class="metric-foot">${errTot > 0 ? "切换下方「异常拦截」排查原因" : "无爬虫拦截或 5xx 报错"}</div>
    </div>
  `;

  const c = getChart("chart-bot-trend");
  if (c) {
    c.setOption({
      tooltip: { trigger: "axis", ...CHART_TOOLTIP },
      legend: { bottom: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: "#64748b", fontSize: 12 } },
      grid: { top: 14, left: 38, right: 16, bottom: 36 },
      xAxis: { type: "category", data: data.trend.map((x) => x.bucket), axisLine: { lineStyle: { color: "#e2e8f0" } }, axisTick: { show: false }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: "#f1f5f9" } }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      series: [
        { name: "AI 爬虫", type: "bar", stack: "bots", barMaxWidth: 26, data: data.trend.map((x) => x.ai), itemStyle: { color: "#0071e3", borderRadius: [0, 0, 0, 0] } },
        { name: "海外搜索", type: "bar", stack: "bots", barMaxWidth: 26, data: data.trend.map((x) => x.search_global), itemStyle: { color: "#10b981" } },
        { name: "国内搜索", type: "bar", stack: "bots", barMaxWidth: 26, data: data.trend.map((x) => x.search_cn), itemStyle: { color: "#94a3b8", borderRadius: [4, 4, 0, 0] } },
      ],
    });
  }

  $("#bot-domains-table tbody").innerHTML = (data.by_domain || []).length
    ? data.by_domain
        .map(
          (d) => `
      <tr>
        <td class="mono">${esc(d.domain)}</td>
        <td class="col-right num"><strong>${fmtNum(d.hits)}</strong></td>
        <td class="col-right num" style="color:var(--accent)">${fmtNum(d.ai_hits)}</td>
        <td class="col-right num">${fmtNum(d.global_hits)}</td>
        <td class="col-right num">${fmtNum(d.cn_hits)}</td>
        <td class="col-right num">${d.error_hits > 0 ? `<span class="pill pill-err">${d.error_hits}</span>` : "0"}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="empty-state">暂无爬虫抓取记录</td></tr>`;

  $("#bot-detail-table tbody").innerHTML = (data.by_bot || []).length
    ? data.by_bot
        .map((b) => {
          const cat = CAT_LABELS[b.bot_category] || { text: b.bot_category, cls: "" };
          const errs = (b.s4xx || 0) + (b.s5xx || 0);
          return `
        <tr>
          <td style="font-weight:600">${esc(b.bot_name)}</td>
          <td><span class="pill ${cat.cls}">${cat.text}</span></td>
          <td class="col-right num"><strong>${fmtNum(b.hits)}</strong></td>
          <td class="col-right num">${fmtNum(b.s2xx)}</td>
          <td class="col-right num">${fmtNum(b.s3xx)}</td>
          <td class="col-right num">${errs > 0 ? `<span class="ck-err">${fmtNum(errs)}</span>` : "0"}</td>
        </tr>`;
        })
        .join("")
    : `<tr><td colspan="6" class="empty-state">暂无记录</td></tr>`;

  $("#bot-paths-table tbody").innerHTML = (data.top_paths || []).length
    ? data.top_paths
        .map((p) => {
          const cat = CAT_LABELS[p.bot_category] || { text: p.bot_category, cls: "" };
          return `
        <tr>
          <td class="mono">${esc(p.domain)}</td>
          <td class="mono" title="${esc(p.path)}">${esc(p.path.slice(0, 46))}</td>
          <td><span class="pill ${cat.cls}">${cat.text}</span></td>
          <td class="col-right num">${fmtNum(p.hits)}</td>
          <td class="col-right num">${p.error_hits > 0 ? `<span class="ck-err">${p.error_hits}</span>` : "0"}</td>
        </tr>`;
        })
        .join("")
    : `<tr><td colspan="5" class="empty-state">暂无路径数据</td></tr>`;

  $("#bot-errors-table tbody").innerHTML = (data.recent_errors || []).length
    ? data.recent_errors
        .map(
          (e) => `
      <tr>
        <td class="num" style="color:var(--ink-3)">${esc(e.seen_at.slice(5, 16).replace("T", " "))}</td>
        <td class="mono">${esc(e.domain)}</td>
        <td>${esc(e.bot_name)}</td>
        <td><span class="pill pill-err">${e.status_code}</span></td>
        <td class="mono" title="${esc(e.path)}">${esc(e.path.slice(0, 42))}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="empty-state">近 ${data.days} 天无 4xx/5xx 拦截样本</td></tr>`;
}

// ---------- 4. 全球流量归因 ----------
async function loadTraffic() {
  const data = await api(`/api/traffic?days=${state.days}&domain=${encodeURIComponent(state.domain)}`);
  state.traffic = data;
  const s = data.summary;

  $("#traffic-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">总浏览量 (PV)</span><span class="pill">近 ${data.days} 天</span></div>
      <div class="metric-val-row"><span class="metric-value num">${fmtNum(s.pageviews)}</span></div>
      <div class="metric-foot num">独立访客 <strong>${fmtNum(s.visitors)}</strong> UV</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">海外访客占比</span><span class="pill pill-blue">Global</span></div>
      <div class="metric-val-row"><span class="metric-value num">${s.overseas_ratio}%</span></div>
      <div class="metric-foot num">国内 <strong>${fmtNum(s.cn_visitors)}</strong> · 海外 <strong>${fmtNum(s.overseas_visitors)}</strong></div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">搜索引擎自然引流</span></div>
      <div class="metric-val-row"><span class="metric-value num">${fmtNum(s.search_referrals)}</span><span class="metric-unit">UV</span></div>
      <div class="metric-foot">专题着陆 <strong>${fmtNum(s.seo_landing_visitors)}</strong> UV · CTA <strong>${fmtNum(s.seo_cta_clicks)}</strong> (${s.seo_cta_rate || 0}%)</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">AI 搜索引流访客</span><span class="pill pill-ok">GEO</span></div>
      <div class="metric-val-row"><span class="metric-value num" style="color:var(--accent)">${fmtNum(s.ai_referrals)}</span><span class="metric-unit">UV</span></div>
      <div class="metric-foot">ChatGPT · Perplexity · Claude · Kimi</div>
    </div>
  `;

  const ct = getChart("chart-traffic-trend");
  if (ct) {
    ct.setOption({
      tooltip: { trigger: "axis", ...CHART_TOOLTIP },
      legend: { bottom: 0, textStyle: { color: "#64748b", fontSize: 12 } },
      grid: { top: 14, left: 38, right: 16, bottom: 34 },
      xAxis: { type: "category", boundaryGap: false, data: data.trend.map((x) => x.bucket), axisLine: { lineStyle: { color: "#e2e8f0" } }, axisTick: { show: false }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: "#f1f5f9" } }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      series: [
        {
          name: "浏览量 (PV)",
          type: "line",
          smooth: 0.35,
          showSymbol: false,
          lineStyle: { color: "#0071e3", width: 2.2 },
          itemStyle: { color: "#0071e3" },
          areaStyle: {
            color: {
              type: "linear", x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [{ offset: 0, color: "rgba(0,113,227,0.14)" }, { offset: 1, color: "rgba(0,113,227,0)" }],
            },
          },
          data: data.trend.map((x) => x.pageviews),
        },
        {
          name: "独立访客 (UV)",
          type: "line",
          smooth: 0.35,
          showSymbol: false,
          lineStyle: { color: "#0f172a", width: 2 },
          itemStyle: { color: "#0f172a" },
          data: data.trend.map((x) => x.visitors),
        },
      ],
    });
  }

  const cc = getChart("chart-countries");
  if (cc) {
    const topC = (data.countries || []).slice(0, 12).reverse();
    cc.setOption({
      tooltip: { trigger: "axis", ...CHART_TOOLTIP },
      grid: { top: 8, left: 42, right: 20, bottom: 18 },
      xAxis: { type: "value", splitLine: { lineStyle: { color: "#f1f5f9" } }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      yAxis: { type: "category", data: topC.map((x) => x.country), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: "#334155", fontWeight: 600, fontSize: 11.5 } },
      series: [{ type: "bar", data: topC.map((x) => x.visitors), barWidth: 13, itemStyle: { color: "#0f172a", borderRadius: [0, 5, 5, 0] } }],
    });
  }

  const maxCh = Math.max(1, ...(data.channels || []).map((c) => c.visitors));
  $("#channel-bars").innerHTML = (data.channels || [])
    .map((c) => {
      const fillCls = c.label.includes("AI") ? "is-ai" : c.label.includes("搜索") ? "is-search" : "";
      return `
      <div class="ch-row">
        <span class="ch-label">${esc(c.label)}</span>
        <div class="ch-track"><div class="ch-fill ${fillCls}" style="width:${Math.round((c.visitors / maxCh) * 100)}%"></div></div>
        <span class="num col-right">${fmtNum(c.visitors)} UV</span>
      </div>`;
    })
    .join("");

  $("#traffic-sources-table tbody").innerHTML = (data.top_sources || []).length
    ? data.top_sources
        .map((r) => {
          const cat = CAT_LABELS[r.channel] || { text: r.channel, cls: "" };
          return `<tr><td style="font-weight:500">${esc(r.source)}</td><td><span class="pill ${cat.cls}">${cat.text}</span></td><td class="col-right num">${fmtNum(r.visitors)}</td><td class="col-right num">${fmtNum(r.pageviews)}</td></tr>`;
        })
        .join("")
    : `<tr><td colspan="4" class="empty-state">暂无外部引流来源记录</td></tr>`;

  $("#traffic-sites-table tbody").innerHTML = (data.by_site || [])
    .map(
      (r) => `
    <tr>
      <td><div class="site-name-row">${esc(r.name)}</div><div class="site-domain-row mono">${esc(r.domain)}</div></td>
      <td class="col-right num"><strong>${fmtNum(r.pageviews)}</strong></td>
      <td class="col-right num">${fmtNum(r.visitors)}</td>
      <td class="col-right num">${fmtNum(r.cn_visitors)} / ${fmtNum(r.overseas_visitors)}</td>
      <td class="col-right num" style="color:var(--ink-2)">${r.avg_lcp_ms ? r.avg_lcp_ms + "ms" : "—"} / ${r.avg_ttfb_ms ? r.avg_ttfb_ms + "ms" : "—"}</td>
    </tr>`
    )
    .join("");

  $("#traffic-pages-table tbody").innerHTML = (data.top_pages || []).length
    ? data.top_pages
        .slice(0, 15)
        .map(
          (p) => `
      <tr>
        <td class="mono">${esc(p.domain)}</td>
        <td class="mono" title="${esc(p.path)}">${esc(p.path.slice(0, 44))}</td>
        <td class="col-right num">${fmtNum(p.pageviews)}</td>
        <td class="col-right num">${fmtNum(p.visitors)}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="empty-state">暂无落地页数据</td></tr>`;

  $("#traffic-seo-table tbody").innerHTML = (data.seo_landings || []).length
    ? data.seo_landings
        .map((p) => {
          const rate = p.visitors > 0 ? ((p.cta_clicks / p.visitors) * 100).toFixed(1) + "%" : "—";
          return `
      <tr>
        <td class="mono">${esc(p.domain)}</td>
        <td class="mono" title="${esc(p.path)}">${esc(p.path.slice(0, 44))}</td>
        <td class="col-right num">${fmtNum(p.visitors)}</td>
        <td class="col-right num"><strong>${fmtNum(p.cta_clicks)}</strong></td>
        <td class="col-right num" style="color:var(--ok)">${rate}</td>
      </tr>`;
        })
        .join("")
    : `<tr><td colspan="5" class="empty-state">新上线的 57 个 SEO/GEO 专题页已挂载 CTA 转化埋点，等待搜索访客进入后实时统计。</td></tr>`;
}

// ---------- 5. 推送与可见度 ----------
async function loadGrowth() {
  const data = await api("/api/growth/overview");
  state.growth = data;
  const readyCnt = (data.sites || []).filter((s) => s.indexnow_ready).length;
  const bdCnt = (data.sites || []).filter((s) => s.has_baidu_token).length;
  const vs = data.visibility_summary;

  $("#growth-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">IndexNow 全球就绪</span><span class="pill ${readyCnt === data.sites.length ? "pill-ok" : "pill-warn"}">${readyCnt}/${data.sites.length}</span></div>
      <div class="metric-val-row"><span class="metric-value num">${readyCnt} / ${data.sites.length}</span></div>
      <div class="metric-foot mono">${esc(data.shared_indexnow_key ? data.shared_indexnow_key.slice(0, 14) + "…" : "未配置")}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">百度主动推送</span></div>
      <div class="metric-val-row"><span class="metric-value num">${bdCnt} / ${data.sites.length}</span></div>
      <div class="metric-foot">点击站点行填入百度站长 Token</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">Bing 核心词命中率</span><span class="pill">拉新 ${vs.non_brand_bing_hit_rate ?? 0}%</span></div>
      <div class="metric-val-row"><span class="metric-value num">${vs.bing_hit_rate}%</span></div>
      <div class="metric-foot num">总词 <strong>${vs.total_queries}</strong> · 非品牌痛点词 <strong>${vs.non_brand_queries ?? 0}</strong></div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">GEO AI 引用率</span><span class="pill ${vs.ai_enabled ? "pill-blue" : ""}">${vs.ai_enabled ? "已接入" : "未接 Key"}</span></div>
      <div class="metric-val-row"><span class="metric-value num" style="color:var(--accent)">${vs.ai_enabled ? vs.ai_hit_rate + "%" : "—"}</span></div>
      <div class="metric-foot">${vs.ai_enabled ? "已连接联网 AI 拨测模型" : "底部配置联网模型即可启用"}</div>
    </div>
  `;

  const qSel = $("#query-domain-select");
  if (qSel) {
    qSel.innerHTML = data.sites.map((s) => `<option value="${esc(s.domain)}">${esc(s.name)} (${esc(s.domain)})</option>`).join("");
  }

  $("#growth-sites-table tbody").innerHTML = data.sites
    .map(
      (s) => `
    <tr>
      <td>
        <div class="site-id">
          ${siteAvatarHtml(s.domain, s.name)}
          <div class="site-meta"><div class="site-name-row">${esc(s.name)}</div><div class="site-domain-row mono">${esc(s.domain)}</div></div>
        </div>
      </td>
      <td>${s.indexnow_ready ? `<span class="pill pill-ok">验证通过</span>` : `<span class="pill pill-err">未就绪</span>`}</td>
      <td>${s.has_baidu_token ? `<span class="pill pill-ok">已配置</span>` : `<span class="pill">未填</span>`}</td>
      <td class="col-right">
        <button class="btn btn-secondary btn-xs" data-push-in="${esc(s.domain)}">推 IndexNow</button>
        <button class="btn btn-secondary btn-xs" data-cfg-bd="${esc(s.domain)}">百度 Token</button>
        ${s.has_baidu_token ? `<button class="btn btn-secondary btn-xs" data-push-bd="${esc(s.domain)}">推百度</button>` : ""}
      </td>
    </tr>`
    )
    .join("");

  $("#growth-logs-table tbody").innerHTML = (data.push_logs || []).length
    ? data.push_logs
        .map(
          (l) => `
      <tr>
        <td class="num" style="color:var(--ink-3)">${esc(l.pushed_at.slice(5, 16).replace("T", " "))}</td>
        <td class="mono">${esc(l.domain)}</td>
        <td><span class="pill ${l.provider === "indexnow" ? "pill-blue" : "pill-warn"}">${esc(l.provider)}</span></td>
        <td class="col-right num">${l.urls_count}</td>
        <td><span class="pill ${l.success ? "pill-ok" : "pill-err"}" title="${esc(l.message)}">${l.success ? "已受理" : "失败"} · ${esc((l.message || "").slice(0, 26))}</span></td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="empty-state">尚未执行推送</td></tr>`;

  $("#growth-queries-table tbody").innerHTML = (data.queries || []).length
    ? data.queries
        .map((q) => {
          const bingCell = !q.bing_checked_at
            ? `<span class="pill">待测</span>`
            : q.bing_matched
            ? `<span class="pill pill-ok">命中${q.bing_rank ? " #" + q.bing_rank : ""}</span>`
            : `<span class="pill">未命中</span>`;
          const aiCell = !q.ai_checked_at
            ? `<span style="color:var(--ink-3)">—</span>`
            : q.ai_matched
            ? `<span class="pill pill-blue">已引用${q.ai_rank ? " #" + q.ai_rank : ""}</span>`
            : `<span class="pill pill-warn">未引用</span>`;
          const refText = q.ai_url || q.bing_url || q.ai_snippet || q.bing_snippet || "—";
          const intentBadge = q.intent_type === "brand" ? `<span class="pill">品牌</span>` : `<span class="pill pill-blue">拉新词</span>`;
          return `
        <tr>
          <td style="font-weight:500">${esc(q.query)} ${intentBadge} <span class="pill">${esc(q.locale)}</span></td>
          <td class="mono">${esc(q.domain)}</td>
          <td>${bingCell}</td>
          <td>${aiCell}</td>
          <td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;color:var(--ink-2)" title="${esc(refText)}">${esc(refText.slice(0, 56))}</td>
          <td class="col-right">
            <button class="btn btn-secondary btn-xs" data-probe-one="${q.id}">拨测</button>
            <button class="btn btn-ghost-danger btn-xs" data-del-query="${q.id}">删除</button>
          </td>
        </tr>`;
        })
        .join("")
    : `<tr><td colspan="6" class="empty-state">暂无监控词</td></tr>`;

  $("#ai-base-url").value = data.ai_settings?.base_url || "";
  $("#ai-model").value = data.ai_settings?.model || "";
  $("#ai-probe-status").textContent = data.ai_settings?.has_api_key ? "已配置 API Key" : "未配置（仅执行免费 Bing 拨测）";
}

// ---------- 5.5 官方搜索表现报表 (GSC / Bing) ----------
async function loadSearchConsole() {
  const days = Math.max(state.days, 7);
  const data = await api(
    `/api/search-console/report?days=${days}&domain=${encodeURIComponent(state.domain)}&provider=${encodeURIComponent(state.scProvider)}`
  );
  state.sc = data;
  const s = data.summary || {};
  const cfg = data.config || {};

  $("#sc-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-label">搜索总点击</div>
      <div class="metric-value">${fmtNum(s.total_clicks || 0)}</div>
      <div class="metric-sub">GSC ${fmtNum(s.gsc_clicks || 0)} · Bing ${fmtNum(s.bing_clicks || 0)}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-label">搜索总曝光</div>
      <div class="metric-value">${fmtNum(s.total_impressions || 0)}</div>
      <div class="metric-sub">GSC ${fmtNum(s.gsc_impressions || 0)} · Bing ${fmtNum(s.bing_impressions || 0)}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-label">平均点击率 / 排名</div>
      <div class="metric-value">${s.avg_ctr_pct || 0}%</div>
      <div class="metric-sub">平均排名 ${s.avg_position ? "#" + s.avg_position : "--"}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-label">Bing 索引 / 优化机会词</div>
      <div class="metric-value">${fmtNum(s.bing_indexed_total || 0)} <span style="font-size:14px;color:var(--muted);font-weight:500">/ ${s.opportunities_count || 0}</span></div>
      <div class="metric-sub">高曝光低点击待提 CTR 词数</div>
    </div>
  `;

  const syncParts = [];
  if (cfg.bing_last_sync) syncParts.push(`Bing 同步：${cfg.bing_last_sync.slice(0, 16).replace("T", " ")}`);
  if (cfg.gsc_last_sync) syncParts.push(`GSC 同步：${cfg.gsc_last_sync.slice(0, 16).replace("T", " ")}`);
  $("#sc-sync-meta").textContent = syncParts.length
    ? `${syncParts.join(" · ")}（每日 07:30 自动同步）`
    : "尚未同步官方搜索数据：请在下方填入 Bing Webmaster API Key 或配置 GSC 同步";

  const chart = getChart("chart-sc-trend");
  const series = data.daily_series || [];
  if (chart) {
    chart.setOption({
      tooltip: { trigger: "axis" },
      legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 8, textStyle: { color: "#64748b", fontSize: 12 } },
      grid: { left: 48, right: 48, top: 44, bottom: 28 },
      xAxis: {
        type: "category",
        data: series.map((d) => d.date.slice(5)),
        axisLine: { lineStyle: { color: "#e2e8f0" } },
        axisLabel: { color: "#64748b", fontSize: 11 },
      },
      yAxis: [
        { type: "value", name: "曝光", nameTextStyle: { color: "#94a3b8", fontSize: 11 }, splitLine: { lineStyle: { color: "#f1f5f9" } }, axisLabel: { color: "#64748b", fontSize: 11 } },
        { type: "value", name: "点击", nameTextStyle: { color: "#94a3b8", fontSize: 11 }, splitLine: { show: false }, axisLabel: { color: "#64748b", fontSize: 11 } },
      ],
      series: [
        { name: "GSC 曝光", type: "bar", stack: "imp", yAxisIndex: 0, data: series.map((d) => d.gsc_impressions), itemStyle: { color: "rgba(37, 99, 235, 0.22)", borderRadius: [2, 2, 0, 0] } },
        { name: "Bing 曝光", type: "bar", stack: "imp", yAxisIndex: 0, data: series.map((d) => d.bing_impressions), itemStyle: { color: "rgba(5, 150, 105, 0.22)", borderRadius: [2, 2, 0, 0] } },
        { name: "GSC 点击", type: "line", smooth: true, yAxisIndex: 1, data: series.map((d) => d.gsc_clicks), itemStyle: { color: "#2563eb" }, lineStyle: { width: 2.2 } },
        { name: "Bing 点击", type: "line", smooth: true, yAxisIndex: 1, data: series.map((d) => d.bing_clicks), itemStyle: { color: "#059669" }, lineStyle: { width: 2.2 } },
      ],
    }, true);
  }

  const provPill = (p) =>
    p === "gsc" ? '<span class="pill pill-blue">Google</span>' : '<span class="pill pill-ok">Bing</span>';

  const qRows = data.top_queries || [];
  $("#sc-queries-table tbody").innerHTML = qRows.length
    ? qRows
        .map(
          (r) => `<tr>
          <td>${provPill(r.provider)}</td>
          <td class="mono">${esc(r.domain)}</td>
          <td><strong>${esc(r.query)}</strong></td>
          <td class="num mono">${fmtNum(r.clicks)}</td>
          <td class="num mono">${fmtNum(r.impressions)}</td>
          <td class="num mono">${r.ctr_pct}%</td>
          <td class="num mono">${r.avg_position ? "#" + r.avg_position : "--"}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="7" class="empty-state">暂无搜索词数据（配置 Bing API Key 或 GSC 同步后自动呈现）</td></tr>`;

  const oppRows = data.opportunities || [];
  $("#sc-opps-table tbody").innerHTML = oppRows.length
    ? oppRows
        .map(
          (r) => `<tr>
          <td>${provPill(r.provider)}</td>
          <td class="mono">${esc(r.domain)}</td>
          <td><strong>${esc(r.query)}</strong></td>
          <td class="num mono">${fmtNum(r.impressions)}</td>
          <td class="num mono">${fmtNum(r.clicks)}</td>
          <td class="num mono"><span class="pill pill-warn">${r.ctr_pct}%</span></td>
          <td class="num mono">${r.avg_position ? "#" + r.avg_position : "--"}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="7" class="empty-state">暂无高曝光低点击机会词（需曝光 &ge; 10 且 CTR &lt; 3.5%）</td></tr>`;

  const pRows = data.top_pages || [];
  $("#sc-pages-table tbody").innerHTML = pRows.length
    ? pRows
        .map(
          (r) => `<tr>
          <td>${provPill(r.provider)}</td>
          <td class="mono" style="max-width:460px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"><a href="${esc(r.page_url)}" target="_blank" rel="noopener">${esc(r.page_url)}</a></td>
          <td class="num mono">${fmtNum(r.clicks)}</td>
          <td class="num mono">${fmtNum(r.impressions)}</td>
          <td class="num mono">${r.ctr_pct}%</td>
          <td class="num mono">${r.avg_position ? "#" + r.avg_position : "--"}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="empty-state">暂无着陆页搜索数据</td></tr>`;

  const idxRows = [];
  (data.index_snapshots || []).forEach((sn) => {
    if (sn.provider === "bing") {
      idxRows.push(`<tr>
        <td>${provPill("bing")}</td>
        <td class="mono">${esc(sn.domain)}</td>
        <td class="num mono">${fmtNum(sn.in_index)}</td>
        <td class="num mono">${fmtNum(sn.crawled_pages)}</td>
        <td class="num mono">${sn.crawl_errors > 0 ? `<span class="pill pill-err">${sn.crawl_errors}</span>` : "0"}</td>
        <td class="mono muted">${esc((sn.synced_at || "").slice(0, 16).replace("T", " "))}</td>
      </tr>`);
    }
  });
  (data.gsc_sitemaps || []).forEach((sm) => {
    const sub = (sm.contents || []).reduce((acc, c) => acc + Number(c.submitted || 0), 0);
    const ind = (sm.contents || []).reduce((acc, c) => acc + Number(c.indexed || 0), 0);
    idxRows.push(`<tr>
      <td>${provPill("gsc")}</td>
      <td class="mono">${esc(sm.path || "")}</td>
      <td class="num mono">${fmtNum(ind)}</td>
      <td class="num mono">${fmtNum(sub)}</td>
      <td class="num mono">${Number(sm.errors || 0) > 0 ? `<span class="pill pill-err">${sm.errors}</span>` : "0"}</td>
      <td class="mono muted">${esc((sm.lastDownloaded || "").slice(0, 16).replace("T", " "))}</td>
    </tr>`);
  });
  $("#sc-index-table tbody").innerHTML = idxRows.length
    ? idxRows.join("")
    : `<tr><td colspan="6" class="empty-state">暂无索引与 Sitemap 快照数据</td></tr>`;

  $("#sc-bing-status").textContent = cfg.has_bing_key
    ? cfg.bing_last_error
      ? `已配置 Key（部分报错：${cfg.bing_last_error}）`
      : `已配置 Key${cfg.bing_last_sync ? " · 最近同步 " + cfg.bing_last_sync.slice(0, 16).replace("T", " ") : ""}`
    : "在 Bing Webmaster → 右上角齿轮 → API 访问 → 生成 API Key";

  $("#sc-gsc-site").value = cfg.gsc_site_url || "";
  $("#sc-gsc-proxy").value = cfg.gsc_proxy_url || "";
  $("#sc-gsc-status").textContent = cfg.has_gsc_json
    ? cfg.gsc_last_error
      ? `已配置 (${cfg.gsc_client_email}) · 提示：${cfg.gsc_last_error}`
      : `已配置 (${cfg.gsc_client_email})${cfg.gsc_last_sync ? " · 最近同步 " + cfg.gsc_last_sync.slice(0, 16).replace("T", " ") : ""}`
    : cfg.gsc_last_sync
      ? `已通过桥接同步 · 最近同步 ${cfg.gsc_last_sync.slice(0, 16).replace("T", " ")}`
      : "国内服务器无法直连 Google API：可填海外代理，或点击左下角复制本机/GitHub Actions 一键同步命令";
}

// ---------- 6. 站点与标杆管理 ----------
async function loadSites() {
  const data = await api("/api/sites");
  state.sites = data.sites;
  syncDomainSelector(data.sites);
  $("#manage-sites-table tbody").innerHTML = data.sites
    .map(
      (s) => `
    <tr>
      <td>
        <div class="site-id">
          ${siteAvatarHtml(s.domain, s.name)}
          <div class="site-meta">
            <div class="site-name-row">${esc(s.name)}</div>
            <div class="site-domain-row mono"><a href="https://${esc(s.domain)}" target="_blank" rel="noopener">${esc(s.domain)}</a></div>
          </div>
        </div>
      </td>
      <td>${s.site_type === "benchmark" ? `<span class="pill pill-blue">外部标杆</span>` : `<span class="pill">自有站群</span>`}</td>
      <td>${s.region_focus === "cn" ? "国内" : s.region_focus === "overseas" ? "海外" : "全球"}</td>
      <td class="mono" style="color:var(--ink-2)">${esc(s.umami_domain || "—")}</td>
      <td style="color:var(--ink-2)">${esc(s.notes || "")}</td>
      <td class="col-right">
        <button class="btn btn-secondary btn-xs" data-recheck-site="${s.id}">体检</button>
        <button class="btn btn-ghost-danger btn-xs" data-del-site="${s.id}">移除</button>
      </td>
    </tr>`
    )
    .join("");
}

// ---------- 单站诊断抽屉工作台（3 Tab：诊断 / 历史趋势 / 实时资产） ----------
function openSiteDrawer(siteId, initialTab = "diag") {
  const site = (state.overview?.sites || state.sites).find((s) => s.id === Number(siteId));
  if (!site) return;
  state.drawerSiteId = site.id;
  state.drawerTab = initialTab;
  $("#drawer-title").textContent = site.name;
  $("#drawer-sub").textContent = `${site.domain} · 最近体检 ${site.checked_at ? site.checked_at.slice(0, 19).replace("T", " ") : "尚未体检"}`;
  $("#drawer-visit").href = `https://${site.domain}`;
  $$(".dtab").forEach((b) => b.classList.toggle("active", b.dataset.dtab === initialTab));
  $("#drawer-backdrop").hidden = false;
  renderDrawerContent(site);
}

async function renderDrawerContent(site) {
  const body = $("#drawer-body");
  if (state.drawerTab === "diag") {
    const score = site.overall_score ?? 0;
    const seo = site.seo_score ?? 0;
    const geo = site.geo_score ?? 0;
    const circ = 2 * Math.PI * 40;
    const dashOffset = circ * (1 - score / 100);
    const ringColor = score >= 85 ? "#10b981" : score >= 60 ? "#f59e0b" : "#e11d48";
    const c = site.checks || {};
    const issues = site.issues || [];

    body.innerHTML = `
      <div class="score-summary-card">
        <div class="ring-wrap">
          <svg width="96" height="96" viewBox="0 0 96 96">
            <circle cx="48" cy="48" r="40" fill="none" stroke="#e2e8f0" stroke-width="7"/>
            <circle cx="48" cy="48" r="40" fill="none" stroke="${ringColor}" stroke-width="7" stroke-linecap="round"
              stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${dashOffset.toFixed(1)}" transform="rotate(-90 48 48)"/>
          </svg>
          <div class="ring-center">
            <span class="ring-num num">${score}</span>
            <span class="ring-lbl">综合分</span>
          </div>
        </div>
        <div class="dim-bars">
          <div class="dim-row">
            <div class="dim-head"><span>搜索引擎优化（SEO）</span><strong class="num">${seo} / 50</strong></div>
            <div class="dim-track"><div class="dim-fill" style="width:${(seo / 50) * 100}%;background:#0f172a"></div></div>
          </div>
          <div class="dim-row">
            <div class="dim-head"><span>AI 生成式搜索优化（GEO）</span><strong class="num">${geo} / 50</strong></div>
            <div class="dim-track"><div class="dim-fill" style="width:${(geo / 50) * 100}%;background:#0071e3"></div></div>
          </div>
          <div class="metric-foot num">HTTP <strong>${site.http_status ?? "ERR"}</strong> · TTFB <strong>${site.ttfb_ms ?? "-"}ms</strong> · SSL 剩 <strong>${site.ssl_days_left ?? "-"}</strong> 天</div>
        </div>
      </div>

      <div class="kv-grid">
        <div class="kv-box"><div class="kv-k">Title</div><div class="kv-v">${esc(c.title || "缺失")}</div></div>
        <div class="kv-box"><div class="kv-k">Canonical &amp; Language</div><div class="kv-v mono">${esc(c.canonical || "缺失")} (${esc(c.html_lang || "-")})</div></div>
        <div class="kv-box"><div class="kv-k">内容与页面矩阵</div><div class="kv-v num">${fmtNum(site.text_length)} 字 · ${fmtNum(site.sitemap_urls)} URLs · hreflang: ${esc((c.hreflangs || []).join(", ") || "无")}</div></div>
        <div class="kv-box"><div class="kv-k">结构化数据 &amp; GEO 能力</div><div class="kv-v">${esc((c.json_ld_types || []).join(", ") || "无")} · MD 协商: ${site.supports_markdown ? "支持" : "关闭"}</div></div>
      </div>

      <div>
        <h4 style="margin:0 0 10px;font-size:13.5px">诊断建议（${issues.length}）</h4>
        <div class="issue-list" style="max-height:none">
          ${
            issues.length
              ? issues
                  .map(
                    (i) => `
            <div class="issue-item">
              <div class="issue-top">
                <span class="pill ${i.priority === "P0" ? "pill-err" : i.priority === "P1" ? "pill-warn" : ""}">${esc(i.priority)}</span>
                <span class="issue-title">${esc(i.title)}</span>
              </div>
              <div class="issue-detail">${esc(i.detail)}</div>
            </div>`
                  )
                  .join("")
              : `<div class="healthy-card" style="min-height:auto"><h4 class="healthy-title">当前站点各项指标均达标</h4><p class="healthy-desc">未检出 P0 / P1 / P2 优化项。</p></div>`
          }
        </div>
      </div>
    `;
  } else if (state.drawerTab === "history") {
    body.innerHTML = `
      <div>
        <h4 style="margin:0 0 4px;font-size:14px">历史体检评分演进</h4>
        <p class="panel-sub" style="margin-bottom:14px">追踪该站点最近 30 次自动与手动巡检的综合分、SEO 与 GEO 变化</p>
        <div id="chart-drawer-history" class="chart-box-sm"></div>
      </div>
      <div class="table-wrap">
        <table class="data-table" id="drawer-history-table">
          <thead><tr><th>时间</th><th class="col-right">总分</th><th class="col-right">SEO</th><th class="col-right">GEO</th><th class="col-right">TTFB</th><th class="col-right">Sitemap</th></tr></thead>
          <tbody><tr><td colspan="6" class="empty-state">加载历史记录中…</td></tr></tbody>
        </table>
      </div>
    `;
    const res = await api(`/api/audits/${site.id}/history?limit=30`);
    const hist = res.history || [];
    const ch = getChart("chart-drawer-history");
    if (ch) {
      ch.setOption({
        tooltip: { trigger: "axis", ...CHART_TOOLTIP },
        legend: { bottom: 0, textStyle: { color: "#64748b", fontSize: 12 } },
        grid: { top: 14, left: 36, right: 14, bottom: 34 },
        xAxis: { type: "category", data: hist.map((x) => x.checked_at.slice(5, 16).replace("T", " ")), axisLine: { lineStyle: { color: "#e2e8f0" } }, axisLabel: { color: "#94a3b8", fontSize: 10.5 } },
        yAxis: { type: "value", min: 0, max: 100, splitLine: { lineStyle: { color: "#f1f5f9" } }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
        series: [
          { name: "综合分", type: "line", smooth: 0.3, data: hist.map((x) => x.overall_score), lineStyle: { width: 2.2, color: "#0f172a" }, itemStyle: { color: "#0f172a" } },
          { name: "SEO", type: "line", smooth: 0.3, data: hist.map((x) => x.seo_score), lineStyle: { width: 1.8, color: "#10b981" }, itemStyle: { color: "#10b981" } },
          { name: "GEO", type: "line", smooth: 0.3, data: hist.map((x) => x.geo_score), lineStyle: { width: 1.8, color: "#0071e3" }, itemStyle: { color: "#0071e3" } },
        ],
      });
    }
    $("#drawer-history-table tbody").innerHTML = hist
      .slice()
      .reverse()
      .map(
        (h) => `
      <tr>
        <td class="num" style="color:var(--ink-2)">${esc(h.checked_at.slice(5, 16).replace("T", " "))}</td>
        <td class="col-right num"><strong>${h.overall_score}</strong></td>
        <td class="col-right num">${h.seo_score}</td>
        <td class="col-right num">${h.geo_score}</td>
        <td class="col-right num">${h.ttfb_ms ?? "-"}ms</td>
        <td class="col-right num">${h.sitemap_urls}</td>
      </tr>`
      )
      .join("");
  } else if (state.drawerTab === "assets") {
    body.innerHTML = `
      <div class="asset-toolbar">
        <div class="segmented segmented-sm">
          <button type="button" class="seg-btn ${state.drawerAsset === "robots" ? "active" : ""}" data-asset="robots">robots.txt</button>
          <button type="button" class="seg-btn ${state.drawerAsset === "sitemap" ? "active" : ""}" data-asset="sitemap">sitemap.xml</button>
          <button type="button" class="seg-btn ${state.drawerAsset === "llms" ? "active" : ""}" data-asset="llms">llms.txt</button>
          <button type="button" class="seg-btn ${state.drawerAsset === "llms-full" ? "active" : ""}" data-asset="llms-full">llms-full.txt</button>
        </div>
        <button type="button" class="btn btn-secondary btn-xs" id="btn-copy-asset">复制内容</button>
      </div>
      <div id="asset-meta" class="caption mono">正在拉取…</div>
      <pre id="drawer-asset-code" class="asset-code">加载中…</pre>
    `;
    await loadDrawerAsset(site.id, state.drawerAsset);
  }
}

async function loadDrawerAsset(siteId, assetType) {
  state.drawerAsset = assetType;
  const metaEl = $("#asset-meta");
  const codeEl = $("#drawer-asset-code");
  if (!codeEl) return;
  codeEl.textContent = "正在实时拉取…";
  try {
    const res = await api(`/api/sites/${siteId}/asset?asset_type=${assetType}`);
    state.drawerAssetText = res.content || "";
    if (metaEl) metaEl.textContent = `${res.url} · HTTP ${res.status ?? "ERR"} · ${res.ms}ms`;
    codeEl.textContent = res.content || res.error || "(空内容)";
  } catch (err) {
    codeEl.textContent = `拉取失败：${err.message}`;
  }
}

function closeDrawer() {
  $("#drawer-backdrop").hidden = true;
}

// ---------- 事件绑定 ----------
function bindEvents() {
  $("#toggle-pw")?.addEventListener("click", (e) => {
    const inp = $("#login-password");
    const isPw = inp.type === "password";
    inp.type = isPw ? "text" : "password";
    e.currentTarget.setAttribute("aria-pressed", String(isPw));
  });

  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = $("#login-error");
    errEl.hidden = true;
    const btn = $("#login-submit");
    btn.disabled = true;
    btn.textContent = "验证中…";
    try {
      await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ password: $("#login-password").value }),
      });
      $("#login-password").value = "";
      showApp();
      switchTab("overview");
    } catch (err) {
      errEl.textContent = err.message;
      errEl.hidden = false;
    } finally {
      btn.disabled = false;
      btn.textContent = "进入观测台";
    }
  });

  $("#btn-logout").addEventListener("click", async () => {
    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
    showLogin();
  });

  $("#brand-home")?.addEventListener("click", (e) => {
    e.preventDefault();
    switchTab("overview");
  });

  $$(".nav-item").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  $("#mobile-open-nav").addEventListener("click", () => {
    $("#sidebar").classList.add("open");
    $("#sidebar-scrim").hidden = false;
  });
  $("#mobile-close-nav").addEventListener("click", closeMobileNav);
  $("#sidebar-scrim").addEventListener("click", closeMobileNav);

  // 分段控制器：时间范围
  $$("#days-segment .seg-btn").forEach((b) =>
    b.addEventListener("click", () => {
      $$("#days-segment .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      state.days = Number(b.dataset.days);
      loadActiveTab();
    })
  );

  $("#global-domain").addEventListener("change", (e) => {
    state.domain = e.target.value;
    if (state.tab === "bots" || state.tab === "traffic") loadActiveTab();
  });

  $("#global-search").addEventListener("input", (e) => {
    state.search = e.target.value;
    if (state.overview) {
      renderOverview(state.overview);
      renderAuditMatrix(state.overview.sites);
    }
  });

  // 快捷键 `/` 聚焦搜索，`Esc` 关闭抽屉
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") {
      if (!$("#app-shell").hidden) {
        e.preventDefault();
        $("#global-search")?.focus();
      }
    } else if (e.key === "Escape") {
      closeDrawer();
      closeMobileNav();
    }
  });

  const runFullAudit = async () => {
    const b1 = $("#btn-run-audit");
    const b2 = $("#btn-audit-refresh");
    b1.disabled = true;
    if (b2) b2.disabled = true;
    toast("正在并发巡检全部站点健康与 SEO/GEO 信号…");
    try {
      await api("/api/audits/run", { method: "POST" });
      toast("全站体检已完成");
      await loadOverview();
    } catch (err) {
      toast(`巡检失败：${err.message}`);
    } finally {
      b1.disabled = false;
      if (b2) b2.disabled = false;
    }
  };
  $("#btn-run-audit").addEventListener("click", runFullAudit);
  $("#btn-audit-refresh").addEventListener("click", runFullAudit);

  $("#btn-sync-logs").addEventListener("click", async () => {
    const btn = $("#btn-sync-logs");
    btn.disabled = true;
    try {
      const r = await api("/api/bots/sync", { method: "POST" });
      toast(`日志同步完成，新增 ${r.bot_hits_added || 0} 条爬虫记录`);
      await loadBots();
    } catch (err) {
      toast(`同步失败：${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  // 子分段切换：爬虫路径/异常 & 流量分站/落地页
  $$("[data-botsub]").forEach((b) =>
    b.addEventListener("click", () => {
      $$("[data-botsub]").forEach((x) => x.classList.toggle("active", x === b));
      const isPaths = b.dataset.botsub === "paths";
      $("#bot-paths-wrap").hidden = !isPaths;
      $("#bot-errors-wrap").hidden = isPaths;
    })
  );
  $$("[data-trsub]").forEach((b) =>
    b.addEventListener("click", () => {
      $$("[data-trsub]").forEach((x) => x.classList.toggle("active", x === b));
      const mode = b.dataset.trsub;
      $("#traffic-sites-wrap").hidden = mode !== "sites";
      $("#traffic-pages-wrap").hidden = mode !== "pages";
      $("#traffic-seo-wrap").hidden = mode !== "seo";
    })
  );

  // 抽屉 Tab 切换
  $$(".dtab").forEach((b) =>
    b.addEventListener("click", () => {
      $$(".dtab").forEach((x) => x.classList.toggle("active", x === b));
      state.drawerTab = b.dataset.dtab;
      const site = (state.overview?.sites || state.sites).find((s) => s.id === state.drawerSiteId);
      if (site) renderDrawerContent(site);
    })
  );

  $("#add-site-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target).entries());
    try {
      await api("/api/sites", { method: "POST", body: JSON.stringify(payload) });
      e.target.reset();
      toast("站点已添加，后台正在执行首次体检");
      await loadSites();
    } catch (err) {
      toast(err.message);
    }
  });

  $("#btn-push-all-indexnow")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    toast("正在向 IndexNow 全球引擎提交全部站群 Sitemap URL…");
    try {
      const r = await api("/api/growth/push/indexnow", { method: "POST", body: JSON.stringify({ domain: "all" }) });
      const ok = (r.results || []).filter((x) => x.success).length;
      toast(`IndexNow 推送完成：${ok}/${r.results.length} 个站点已受理`);
      await loadGrowth();
    } catch (err) {
      toast(`推送失败：${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  $("#btn-run-probe")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    toast("正在执行核心词搜索收录与 GEO 可见度拨测…");
    try {
      const r = await api("/api/growth/probe", { method: "POST" });
      toast(`拨测完成，共检测 ${r.count} 个关键词`);
      await loadGrowth();
    } catch (err) {
      toast(`拨测失败：${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  $("#add-query-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target).entries());
    try {
      await api("/api/growth/queries", { method: "POST", body: JSON.stringify(payload) });
      e.target.query.value = "";
      toast("已添加监控关键词");
      await loadGrowth();
    } catch (err) {
      toast(err.message);
    }
  });

  $("#ai-settings-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target).entries());
    try {
      await api("/api/growth/ai-settings", { method: "POST", body: JSON.stringify(payload) });
      $("#ai-api-key").value = "";
      toast("AI 拨测端点配置已保存");
      await loadGrowth();
    } catch (err) {
      toast(err.message);
    }
  });

  // 委托点击事件
  document.addEventListener("click", async (e) => {
    const jumpEl = e.target.closest("[data-jump-tab]");
    if (jumpEl) {
      switchTab(jumpEl.dataset.jumpTab);
      return;
    }
    const openEl = e.target.closest("[data-open-site]");
    if (openEl) {
      openSiteDrawer(openEl.dataset.openSite);
      return;
    }
    const recheckEl = e.target.closest("[data-recheck-site]");
    if (recheckEl) {
      toast("正在执行单站体检…");
      await api(`/api/audits/run?site_id=${recheckEl.dataset.recheckSite}`, { method: "POST" });
      toast("单站体检完成");
      await loadOverview();
      return;
    }
    const delEl = e.target.closest("[data-del-site]");
    if (delEl) {
      if (!confirm("确定移除该站点及其历史体检记录？")) return;
      await api(`/api/sites/${delEl.dataset.delSite}`, { method: "DELETE" });
      toast("站点已移除");
      await loadSites();
      return;
    }
    const pushInEl = e.target.closest("[data-push-in]");
    if (pushInEl) {
      const dom = pushInEl.dataset.pushIn;
      toast(`正在向 IndexNow 推送 ${dom}…`);
      const r = await api("/api/growth/push/indexnow", { method: "POST", body: JSON.stringify({ domain: dom }) });
      toast(r.results?.[0]?.success ? `${dom} IndexNow 已受理` : `失败：${r.results?.[0]?.message || ""}`);
      await loadGrowth();
      return;
    }
    const cfgBdEl = e.target.closest("[data-cfg-bd]");
    if (cfgBdEl) {
      const dom = cfgBdEl.dataset.cfgBd;
      const tk = prompt(`请输入 ${dom} 在百度搜索资源平台的「普通收录 -> API 提交」Token：`);
      if (tk !== null) {
        await api("/api/growth/config", { method: "POST", body: JSON.stringify({ domain: dom, baidu_token: tk.trim() }) });
        toast("百度 Token 已保存");
        await loadGrowth();
      }
      return;
    }
    const pushBdEl = e.target.closest("[data-push-bd]");
    if (pushBdEl) {
      const dom = pushBdEl.dataset.pushBd;
      toast(`正在向百度推送 ${dom}…`);
      const r = await api("/api/growth/push/baidu", { method: "POST", body: JSON.stringify({ domain: dom }) });
      toast(r.results?.[0]?.success ? `${dom} 百度推送成功` : `回执：${r.results?.[0]?.message || ""}`);
      await loadGrowth();
      return;
    }
    const probeOneEl = e.target.closest("[data-probe-one]");
    if (probeOneEl) {
      toast("正在拨测该关键词…");
      await api(`/api/growth/probe?query_id=${probeOneEl.dataset.probeOne}`, { method: "POST" });
      await loadGrowth();
      toast("拨测完成");
      return;
    }
    const delQueryEl = e.target.closest("[data-del-query]");
    if (delQueryEl) {
      await api(`/api/growth/queries/${delQueryEl.dataset.delQuery}`, { method: "DELETE" });
      toast("已删除监控词");
      await loadGrowth();
      return;
    }
    const assetEl = e.target.closest("[data-asset]");
    if (assetEl && state.drawerSiteId) {
      $$("[data-asset]").forEach((x) => x.classList.toggle("active", x === assetEl));
      await loadDrawerAsset(state.drawerSiteId, assetEl.dataset.asset);
      return;
    }
    if (e.target.closest("#btn-copy-asset")) {
      const btn = $("#btn-copy-asset");
      try {
        await navigator.clipboard.writeText(state.drawerAssetText || "");
        btn.textContent = "已复制 ✓";
        btn.style.color = "var(--ok)";
        setTimeout(() => {
          btn.textContent = "复制内容";
          btn.style.color = "";
        }, 1500);
      } catch {
        toast("复制失败，请手动选中复制");
      }
    }
    const scProvBtn = e.target.closest("[data-sc-provider]");
    if (scProvBtn) {
      state.scProvider = scProvBtn.dataset.scProvider;
      $$("#sc-provider-seg .seg-btn").forEach((b) => b.classList.toggle("active", b === scProvBtn));
      await loadSearchConsole();
      return;
    }
    const scSubBtn = e.target.closest("[data-sc-subtab]");
    if (scSubBtn) {
      state.scSubtab = scSubBtn.dataset.scSubtab;
      $$("#sc-subtab-seg .seg-btn").forEach((b) => b.classList.toggle("active", b === scSubBtn));
      $("#sc-queries-wrap").hidden = state.scSubtab !== "queries";
      $("#sc-opps-wrap").hidden = state.scSubtab !== "opps";
      $("#sc-pages-wrap").hidden = state.scSubtab !== "pages";
      $("#sc-index-wrap").hidden = state.scSubtab !== "index";
      return;
    }
    if (e.target.closest("#btn-sync-bing")) {
      const btn = $("#btn-sync-bing");
      btn.disabled = true;
      toast("正在调用 Bing Webmaster 官方 API 同步全站数据…");
      try {
        const res = await api("/api/search-console/sync?provider=bing", { method: "POST" });
        const b = res.results?.bing || {};
        toast(b.ok ? `Bing 同步成功：${b.synced_sites} 站 · ${b.total_queries} 词` : b.message || "Bing 同步失败");
        await loadSearchConsole();
      } catch (err) {
        toast(err.message);
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (e.target.closest("#btn-sync-gsc")) {
      const btn = $("#btn-sync-gsc");
      btn.disabled = true;
      toast("正在同步 Google Search Console 官方数据…");
      try {
        const res = await api("/api/search-console/sync?provider=gsc", { method: "POST" });
        const g = res.results?.gsc || {};
        toast(g.ok ? `GSC 同步成功：${g.queries} 词 · ${g.pages} 页` : g.message || "GSC 同步失败");
        await loadSearchConsole();
      } catch (err) {
        toast(err.message);
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (e.target.closest("#btn-copy-gsc-cmd")) {
      const cfg = state.sc?.config || {};
      const siteVal = cfg.gsc_site_url || "sc-domain:example.com";
      const cmd = `python scripts/sync_gsc_local.py --creds ./gsc-service-account.json --site ${siteVal} --hub ${window.location.origin} --token ${cfg.sc_ingest_token || "<TOKEN>"}`;
      try {
        await navigator.clipboard.writeText(cmd);
        toast("已复制本机 / GitHub Actions GSC 同步命令 ✓");
      } catch {
        prompt("请手动复制下方 GSC 同步命令：", cmd);
      }
      return;
    }
  });

  $("#sc-bing-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const key = $("#sc-bing-key").value.trim();
    if (!key && !state.sc?.config?.has_bing_key) {
      toast("请输入 Bing Webmaster API Key");
      return;
    }
    try {
      if (key) {
        await api("/api/search-console/settings", { method: "POST", body: JSON.stringify({ bing_api_key: key }) });
        $("#sc-bing-key").value = "";
      }
      toast("Bing API Key 已保存，正在拉取全部已验证站点官方数据…");
      const res = await api("/api/search-console/sync?provider=bing", { method: "POST" });
      const b = res.results?.bing || {};
      toast(b.ok ? `Bing 同步完成：${b.synced_sites} 站 · ${b.total_daily} 天趋势 · ${b.total_queries} 词` : b.message || "同步失败");
      await loadSearchConsole();
    } catch (err) {
      toast(err.message);
    }
  });

  $("#sc-gsc-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      gsc_site_url: $("#sc-gsc-site").value.trim(),
      gsc_proxy_url: $("#sc-gsc-proxy").value.trim(),
    };
    const rawJson = $("#sc-gsc-json").value.trim();
    if (rawJson) payload.gsc_service_account_json = rawJson;
    try {
      await api("/api/search-console/settings", { method: "POST", body: JSON.stringify(payload) });
      $("#sc-gsc-json").value = "";
      toast("GSC 配置已保存");
      await loadSearchConsole();
    } catch (err) {
      toast(err.message);
    }
  });

  $("#drawer-close").addEventListener("click", closeDrawer);
  $("#drawer-backdrop").addEventListener("click", (e) => {
    if (e.target === $("#drawer-backdrop")) closeDrawer();
  });
  $("#drawer-recheck").addEventListener("click", async () => {
    if (!state.drawerSiteId) return;
    const btn = $("#drawer-recheck");
    btn.disabled = true;
    try {
      await api(`/api/audits/run?site_id=${state.drawerSiteId}`, { method: "POST" });
      await loadOverview();
      openSiteDrawer(state.drawerSiteId, state.drawerTab);
      toast("已刷新最新体检结果");
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
    }
  });
}

async function boot() {
  bindEvents();
  try {
    const auth = await api("/api/auth/status");
    if (auth.app_name) {
      document.title = `${auth.app_name} · ${auth.app_subtitle || "SEO & GEO Observatory"}`;
      const lb = $("#login-brand-name");
      const sb = $("#sidebar-brand-name");
      if (lb) lb.textContent = auth.app_name;
      if (sb) sb.textContent = auth.app_name;
    }
    if (auth.app_subtitle) {
      const sm = $("#sidebar-brand-meta");
      if (sm) sm.textContent = auth.app_subtitle;
    }
    if (auth.node_label) {
      const nl = $("#sidebar-node-label");
      if (nl) nl.textContent = auth.node_label;
    }
    const umLink = $("#sidebar-umami-link");
    if (umLink && auth.umami_url) {
      umLink.href = auth.umami_url;
      umLink.hidden = false;
    }
    if (auth.authenticated) {
      showApp();
      switchTab("overview");
    } else {
      showLogin();
    }
  } catch {
    showLogin();
  }
}

boot();
