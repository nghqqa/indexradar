import {
  getLang,
  isZh,
  setLang,
  t,
  applyStaticI18n,
  formatNumber,
  translateChannelLabel,
} from "./i18n.js?v=3";

const state = {
  tab: "overview",
  days: 7,
  domain: "all",
  search: "",
  auth: null,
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

const CAT_CLS = {
  ai: "pill-blue",
  search_global: "pill-ok",
  search_cn: "pill-warn",
  referral: "",
  internal: "",
  direct: "",
};

function catInfo(cat) {
  const key = `cat.${cat}`;
  const label = t(key);
  return {
    text: label === key ? cat : label,
    cls: CAT_CLS[cat] || "",
  };
}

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
  return formatNumber(n);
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

function updateBrandTitle() {
  const appName = state.auth?.app_name || "IndexRadar";
  const sub = state.auth?.app_subtitle || t("app.defaultSubtitle");
  document.title = `${appName} · ${sub}`;
  const sm = $("#sidebar-brand-meta");
  if (sm && !state.auth?.app_subtitle) sm.textContent = t("app.defaultSubtitle");
}

function updateLastAuditMeta() {
  const sites = state.overview?.sites || state.sites || [];
  const latestAudit = sites.map((s) => s.checked_at).filter(Boolean).sort().pop();
  $("#last-sync-meta").textContent = latestAudit
    ? t("top.lastAudit", { time: latestAudit.slice(5, 16).replace("T", " ") })
    : "";
}

function switchLanguage(lang) {
  setLang(lang, true);
  applyStaticI18n(document);
  updateBrandTitle();
  $("#page-title").textContent = t(`tab.${state.tab}`);
  updateLastAuditMeta();
  if (state.sites.length) syncDomainSelector(state.sites);

  if (state.tab === "overview" && state.overview) renderOverview(state.overview);
  if (state.tab === "audits" && state.overview) renderAuditMatrix(state.overview.sites);
  if (state.tab === "bots" && state.bots) renderBots(state.bots);
  if (state.tab === "traffic" && state.traffic) renderTraffic(state.traffic);
  if (state.tab === "growth" && state.growth) renderGrowth(state.growth);
  if (state.tab === "search-console" && state.sc) renderSearchConsole(state.sc);
  if (state.tab === "sites" && state.sites.length) renderSites(state.sites);

  if (!$("#drawer-backdrop").hidden && state.drawerSiteId) {
    openSiteDrawer(state.drawerSiteId, state.drawerTab);
  }
}

// ---------- Navigation & Filtering ----------
function closeMobileNav() {
  $("#sidebar").classList.remove("open");
  $("#sidebar-scrim").hidden = true;
}

function switchTab(tab) {
  state.tab = tab;
  $("#page-title").textContent = t(`tab.${tab}`);
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
  const showDomFilter = tab === "bots" || tab === "traffic" || tab === "search-console";
  const showSearchFilter = tab === "overview" || tab === "audits";
  $("#domain-filter-wrap").hidden = !showDomFilter;
  const searchWrap = $("#search-filter-wrap");
  if (searchWrap) searchWrap.hidden = !showSearchFilter;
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
    if (err.message !== "Unauthorized") toast(t("msg.loadFail", { msg: err.message }));
  }
}

function syncDomainSelector(sites) {
  const sel = $("#global-domain");
  const cur = state.domain;
  const opts = [`<option value="all">${esc(t("top.allSites"))}</option>`];
  sites
    .filter((s) => s.site_type === "owned")
    .forEach((s) => {
      opts.push(`<option value="${esc(s.domain)}">${esc(s.name)} (${esc(s.domain)})</option>`);
    });
  sel.innerHTML = opts.join("");
  sel.value = sites.some((s) => s.domain === cur) ? cur : "all";
  state.domain = sel.value;
}

// ---------- 1. Overview & 2. Audit Matrix ----------
async function loadOverview() {
  const data = await api(`/api/overview?days=${state.days}`);
  state.overview = data;
  state.sites = data.sites;
  syncDomainSelector(data.sites);
  updateLastAuditMeta();
  renderOverview(data);
  renderAuditMatrix(data.sites);
}

function renderOverview(data) {
  const k = data.kpis;
  const offlineCount = k.owned_total - k.owned_online;
  $("#overview-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-top">
        <span class="metric-label">${esc(t("ov.kpiScore"))}</span>
        <span class="pill ${k.avg_overall_score >= 85 ? "pill-ok" : "pill-warn"}">${esc(t("ov.kpiOwned", { n: k.owned_total }))}</span>
      </div>
      <div class="metric-val-row">
        <span class="metric-value num">${k.avg_overall_score}</span>
        <span class="metric-unit">/ 100</span>
      </div>
      <div class="metric-foot num">SEO <strong>${k.avg_seo_score}/50</strong> · GEO <strong>${k.avg_geo_score}/50</strong></div>
    </div>
    <div class="metric-cell">
      <div class="metric-top">
        <span class="metric-label">${esc(t("ov.kpiOnline"))}</span>
        ${offlineCount > 0 ? `<span class="pill pill-err">${esc(t("ov.kpiOffline", { n: offlineCount }))}</span>` : `<span class="pill pill-ok">${esc(t("ov.kpiAll200"))}</span>`}
      </div>
      <div class="metric-val-row">
        <span class="metric-value num">${k.owned_online} / ${k.owned_total}</span>
      </div>
      <div class="metric-foot">${esc(t("ov.kpiAutoCheck"))}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top">
        <span class="metric-label">${esc(t("ov.kpiVisitors", { days: data.days }))}</span>
        <span class="pill">${esc(t("ov.kpiOverseas", { pct: k.overseas_ratio }))}</span>
      </div>
      <div class="metric-val-row">
        <span class="metric-value num">${fmtNum(k.visitors)}</span>
        <span class="metric-unit">UV</span>
      </div>
      <div class="metric-foot num">PV <strong>${fmtNum(k.pageviews)}</strong> · ${esc(t("ov.kpiOrganic"))} <strong>${fmtNum(k.search_referrals + k.ai_referrals)}</strong></div>
    </div>
    <div class="metric-cell">
      <div class="metric-top">
        <span class="metric-label">${esc(t("ov.kpiBots"))}</span>
        ${k.bot_error_hits > 0 ? `<span class="pill pill-warn">${esc(t("ov.kpiBotErr", { n: k.bot_error_hits }))}</span>` : `<span class="pill pill-blue">AI ${fmtNum(k.bot_ai_hits)}</span>`}
      </div>
      <div class="metric-val-row">
        <span class="metric-value num">${fmtNum(k.bot_total_hits)}</span>
        <span class="metric-unit">${esc(t("ov.kpiHitsUnit"))}</span>
      </div>
      <div class="metric-foot num">${t("ov.kpiBotBreak", { ai: fmtNum(k.bot_ai_hits), sg: fmtNum(k.bot_global_search_hits), sc: fmtNum(k.bot_cn_search_hits) })}</div>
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
      grid: { top: 14, left: 42, right: 16, bottom: 26 },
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
          name: t("ov.legPv"),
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
          name: t("ov.legSearch"),
          type: "line",
          smooth: 0.35,
          showSymbol: false,
          symbolSize: 6,
          data: labels.map((l) => bMap[l]?.search_hits || 0),
          lineStyle: { width: 2, color: "#0071e3" },
          itemStyle: { color: "#0071e3" },
        },
        {
          name: t("ov.legAi"),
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

  // Weekly Top 3 Actions
  const weekly = data.weekly_actions || [];
  const wBadge = $("#weekly-actions-badge");
  const wGrid = $("#weekly-actions-grid");
  if (wBadge) wBadge.textContent = t("ov.weeklyTopN", { n: weekly.length });
  if (wGrid) {
    if (!weekly.length) {
      wGrid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">${esc(t("ov.weeklyEmpty"))}</div>`;
    } else {
      const zh = isZh();
      wGrid.innerHTML = weekly
        .map((a, idx) => {
          const prioCls = a.priority === "P0" ? "pill-err" : a.priority === "P1" ? "pill-warn" : "pill-blue";
          const title = zh ? a.title_zh || a.title_en : a.title_en || a.title_zh;
          const detail = zh ? a.detail_zh || a.detail_en : a.detail_en || a.detail_zh;
          const metric = zh ? a.metric_zh || a.metric_en : a.metric_en || a.metric_zh;
          const kindLabel = t(`ov.weeklyKind.${a.kind}`);
          const ctaLabel = t(`ov.weeklyCta.${a.target_tab || "growth"}`);
          const btnAttr =
            a.target_tab === "site-drawer" && a.site_id
              ? `data-open-site="${a.site_id}"`
              : `data-jump-tab="${esc(a.target_tab || "growth")}"`;
          return `
          <div class="weekly-card">
            <div class="weekly-top">
              <span class="weekly-rank num">#${idx + 1}</span>
              <span class="pill ${prioCls}">${esc(a.priority)}</span>
              <span class="weekly-kind">${esc(kindLabel)}</span>
              <span class="weekly-dom mono">${esc(a.domain)}</span>
            </div>
            <div class="weekly-title">${esc(title)}</div>
            <div class="weekly-detail">${esc(detail)}</div>
            <div class="weekly-foot">
              <span class="weekly-metric num">${esc(metric)}</span>
              <button class="btn btn-secondary btn-xs" ${btnAttr}>${esc(ctaLabel)}</button>
            </div>
          </div>`;
        })
        .join("");
    }
  }

  // Priority Action Radar
  const actions = data.priority_actions || [];
  $("#priority-count").textContent = t("ov.countItems", { n: actions.length });
  const plist = $("#priority-list");
  if (!actions.length) {
    plist.innerHTML = `
      <div class="healthy-card">
        <div class="healthy-icon">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polyline points="20 6 9 17 4 12"/></svg>
        </div>
        <h4 class="healthy-title">${esc(t("ov.healthyTitle"))}</h4>
        <p class="healthy-desc">${esc(t("ov.healthyDesc", { n: k.owned_total }))}</p>
        <div class="healthy-actions">
          <button class="btn btn-secondary btn-xs" data-jump-tab="growth">${esc(t("ov.btnToPush"))}</button>
          <button class="btn btn-secondary btn-xs" data-jump-tab="bots">${esc(t("ov.btnToBots"))}</button>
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

  // Fleet Health Matrix Table
  const q = state.search.trim().toLowerCase();
  const filtered = data.sites.filter(
    (s) => !q || s.domain.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)
  );
  $("#overview-sites-table tbody").innerHTML = filtered
    .map((s) => {
      const tone = scoreTone(s.overall_score);
      const stHtml =
        s.http_status == null
          ? `<span class="pill">${esc(t("ov.unaudited"))}</span>`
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
                ${s.site_type === "benchmark" ? `<span class="pill pill-blue">${esc(t("ov.benchmark"))}</span>` : ""}
              </div>
              <div class="site-domain-row mono">
                <span>${esc(s.domain)}</span>
                <a class="ext-link" href="https://${esc(s.domain)}" target="_blank" rel="noopener" onclick="event.stopPropagation()" title="${esc(t("ov.openNewTab"))}">↗</a>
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
          <button class="btn btn-secondary btn-xs" data-open-site="${s.id}">${esc(t("ov.workbench"))}</button>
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
              <div class="site-name-row">${esc(s.name)} ${s.site_type === "benchmark" ? `<span class="pill pill-blue">${esc(t("ov.benchmark"))}</span>` : ""}</div>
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
        <td class="col-right num">${s.text_length < 600 ? `<span class="pill pill-err">${fmtNum(s.text_length)}</span>` : esc(t("au.chars", { n: fmtNum(s.text_length) }))}</td>
        <td class="col-right num">${s.has_sitemap ? esc(t("au.pages", { n: fmtNum(s.sitemap_urls) })) : `<span class="ck-err">${esc(t("au.missing"))}</span>`}</td>
        <td class="col-right num">${s.hreflang_count || 0}</td>
        <td class="col-right num">${ld > 0 ? ld : `<span class="ck-err">0</span>`}</td>
        <td class="col-center">${yn(s.has_robots)}</td>
        <td class="col-center">${yn(s.has_llms)}</td>
        <td class="col-center">${yn(s.has_llms_full, false)}</td>
        <td class="col-center">${yn(s.supports_markdown, false)}</td>
        <td class="col-right num">${s.ssl_days_left != null ? (s.ssl_days_left <= 14 ? `<span class="pill pill-err">${esc(t("au.days", { n: s.ssl_days_left }))}</span>` : esc(t("au.days", { n: s.ssl_days_left }))) : "—"}</td>
        <td class="col-right"><button class="btn btn-secondary btn-xs" data-open-site="${s.id}">${esc(t("au.diagnose"))}</button></td>
      </tr>`;
    })
    .join("");
}

// ---------- 3. Bot Radar ----------
async function loadBots() {
  const data = await api(`/api/bots?days=${state.days}&domain=${encodeURIComponent(state.domain)}`);
  state.bots = data;
  renderBots(data);
}

function renderBots(data) {
  const catMap = Object.fromEntries((data.by_category || []).map((x) => [x.bot_category, x]));
  const ai = catMap.ai?.hits || 0;
  const sg = catMap.search_global?.hits || 0;
  const sc = catMap.search_cn?.hits || 0;
  const errTot = (data.by_category || []).reduce((acc, r) => acc + (r.s4xx || 0) + (r.s5xx || 0), 0);

  $("#bot-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("bot.kpiTotal"))}</span><span class="pill">${esc(t("bot.kpiLastDays", { days: data.days }))}</span></div>
      <div class="metric-val-row"><span class="metric-value num">${fmtNum(ai + sg + sc)}</span><span class="metric-unit">${esc(t("ov.kpiHitsUnit"))}</span></div>
      <div class="metric-foot">${esc(data.domain === "all" ? t("bot.kpiAllDomains") : data.domain)}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("bot.kpiAi"))}</span><span class="pill pill-blue">GEO</span></div>
      <div class="metric-val-row"><span class="metric-value num" style="color:var(--accent)">${fmtNum(ai)}</span><span class="metric-unit">${esc(t("ov.kpiHitsUnit"))}</span></div>
      <div class="metric-foot">OAI-SearchBot · GPTBot · Perplexity · Claude</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("bot.kpiSearch"))}</span></div>
      <div class="metric-val-row"><span class="metric-value num">${fmtNum(sg)} / ${fmtNum(sc)}</span></div>
      <div class="metric-foot">${esc(t("bot.kpiSearchSub"))}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("bot.kpiErrors"))}</span>${errTot > 0 ? `<span class="pill pill-err">${esc(t("bot.kpiCheck"))}</span>` : `<span class="pill pill-ok">${esc(t("bot.kpiHealthy"))}</span>`}</div>
      <div class="metric-val-row"><span class="metric-value num" style="${errTot > 0 ? "color:var(--err)" : ""}">${fmtNum(errTot)}</span><span class="metric-unit">${esc(t("ov.kpiHitsUnit"))}</span></div>
      <div class="metric-foot">${esc(errTot > 0 ? t("bot.kpiErrHint") : t("bot.kpiOkHint"))}</div>
    </div>
  `;

  const c = getChart("chart-bot-trend");
  if (c) {
    c.setOption({
      tooltip: { trigger: "axis", ...CHART_TOOLTIP },
      legend: { bottom: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: "#64748b", fontSize: 12 } },
      grid: { top: 14, left: 42, right: 16, bottom: 36 },
      xAxis: { type: "category", data: data.trend.map((x) => x.bucket), axisLine: { lineStyle: { color: "#e2e8f0" } }, axisTick: { show: false }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: "#f1f5f9" } }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      series: [
        { name: t("cat.ai"), type: "bar", stack: "bots", barMaxWidth: 26, data: data.trend.map((x) => x.ai), itemStyle: { color: "#0071e3", borderRadius: [0, 0, 0, 0] } },
        { name: t("cat.search_global"), type: "bar", stack: "bots", barMaxWidth: 26, data: data.trend.map((x) => x.search_global), itemStyle: { color: "#10b981" } },
        { name: t("cat.search_cn"), type: "bar", stack: "bots", barMaxWidth: 26, data: data.trend.map((x) => x.search_cn), itemStyle: { color: "#94a3b8", borderRadius: [4, 4, 0, 0] } },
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
    : `<tr><td colspan="6" class="empty-state">${esc(t("bot.emptyDomains"))}</td></tr>`;

  $("#bot-detail-table tbody").innerHTML = (data.by_bot || []).length
    ? data.by_bot
        .map((b) => {
          const cat = catInfo(b.bot_category);
          const errs = (b.s4xx || 0) + (b.s5xx || 0);
          return `
        <tr>
          <td style="font-weight:600">${esc(b.bot_name)}</td>
          <td><span class="pill ${cat.cls}">${esc(cat.text)}</span></td>
          <td class="col-right num"><strong>${fmtNum(b.hits)}</strong></td>
          <td class="col-right num">${fmtNum(b.s2xx)}</td>
          <td class="col-right num">${fmtNum(b.s3xx)}</td>
          <td class="col-right num">${errs > 0 ? `<span class="ck-err">${fmtNum(errs)}</span>` : "0"}</td>
        </tr>`;
        })
        .join("")
    : `<tr><td colspan="6" class="empty-state">${esc(t("bot.emptyDetail"))}</td></tr>`;

  $("#bot-paths-table tbody").innerHTML = (data.top_paths || []).length
    ? data.top_paths
        .map((p) => {
          const cat = catInfo(p.bot_category);
          return `
        <tr>
          <td class="mono">${esc(p.domain)}</td>
          <td class="mono" title="${esc(p.path)}">${esc(p.path.slice(0, 46))}</td>
          <td><span class="pill ${cat.cls}">${esc(cat.text)}</span></td>
          <td class="col-right num">${fmtNum(p.hits)}</td>
          <td class="col-right num">${p.error_hits > 0 ? `<span class="ck-err">${p.error_hits}</span>` : "0"}</td>
        </tr>`;
        })
        .join("")
    : `<tr><td colspan="5" class="empty-state">${esc(t("bot.emptyPaths"))}</td></tr>`;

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
    : `<tr><td colspan="5" class="empty-state">${esc(t("bot.emptyErrors", { days: data.days }))}</td></tr>`;
}

// ---------- 4. Global Traffic ----------
async function loadTraffic() {
  const data = await api(`/api/traffic?days=${state.days}&domain=${encodeURIComponent(state.domain)}`);
  state.traffic = data;
  renderTraffic(data);
}

function renderTraffic(data) {
  const s = data.summary;

  $("#traffic-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("tr.kpiPv"))}</span><span class="pill">${esc(t("bot.kpiLastDays", { days: data.days }))}</span></div>
      <div class="metric-val-row"><span class="metric-value num">${fmtNum(s.pageviews)}</span></div>
      <div class="metric-foot num">${t("tr.kpiUvFoot", { n: fmtNum(s.visitors) })}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("tr.kpiGlobal"))}</span><span class="pill pill-blue">Global</span></div>
      <div class="metric-val-row"><span class="metric-value num">${s.overseas_ratio}%</span></div>
      <div class="metric-foot num">${t("tr.kpiCnGlobalFoot", { cn: fmtNum(s.cn_visitors), ov: fmtNum(s.overseas_visitors) })}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("tr.kpiSearch"))}</span></div>
      <div class="metric-val-row"><span class="metric-value num">${fmtNum(s.search_referrals)}</span><span class="metric-unit">UV</span></div>
      <div class="metric-foot">${t("tr.kpiSearchFoot", { land: fmtNum(s.seo_landing_visitors), cta: fmtNum(s.seo_cta_clicks), rate: s.seo_cta_rate || 0 })}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("tr.kpiAi"))}</span><span class="pill pill-ok">GEO</span></div>
      <div class="metric-val-row"><span class="metric-value num" style="color:var(--accent)">${fmtNum(s.ai_referrals)}</span><span class="metric-unit">UV</span></div>
      <div class="metric-foot">ChatGPT · Perplexity · Claude · Kimi</div>
    </div>
  `;

  const ct = getChart("chart-traffic-trend");
  if (ct) {
    ct.setOption({
      tooltip: { trigger: "axis", ...CHART_TOOLTIP },
      legend: { bottom: 0, textStyle: { color: "#64748b", fontSize: 12 } },
      grid: { top: 14, left: 42, right: 16, bottom: 34 },
      xAxis: { type: "category", boundaryGap: false, data: data.trend.map((x) => x.bucket), axisLine: { lineStyle: { color: "#e2e8f0" } }, axisTick: { show: false }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: "#f1f5f9" } }, axisLabel: { color: "#94a3b8", fontSize: 11 } },
      series: [
        {
          name: t("tr.legPv"),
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
          name: t("tr.legUv"),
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
      const disp = translateChannelLabel(c.label);
      const fillCls = c.label.includes("AI") ? "is-ai" : c.label.includes("搜索") || disp.includes("Search") ? "is-search" : "";
      return `
      <div class="ch-row">
        <span class="ch-label">${esc(disp)}</span>
        <div class="ch-track"><div class="ch-fill ${fillCls}" style="width:${Math.round((c.visitors / maxCh) * 100)}%"></div></div>
        <span class="num col-right">${fmtNum(c.visitors)} UV</span>
      </div>`;
    })
    .join("");

  $("#traffic-sources-table tbody").innerHTML = (data.top_sources || []).length
    ? data.top_sources
        .map((r) => {
          const cat = catInfo(r.channel);
          return `<tr><td style="font-weight:500">${esc(r.source)}</td><td><span class="pill ${cat.cls}">${esc(cat.text)}</span></td><td class="col-right num">${fmtNum(r.visitors)}</td><td class="col-right num">${fmtNum(r.pageviews)}</td></tr>`;
        })
        .join("")
    : `<tr><td colspan="4" class="empty-state">${esc(t("tr.emptySources"))}</td></tr>`;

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
    : `<tr><td colspan="4" class="empty-state">${esc(t("tr.emptyPages"))}</td></tr>`;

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
    : `<tr><td colspan="5" class="empty-state">${esc(t("tr.emptySeo"))}</td></tr>`;
}

// ---------- 5. Push & Visibility ----------
async function loadGrowth() {
  const data = await api("/api/growth/overview");
  state.growth = data;
  renderGrowth(data);
}

function renderGrowth(data) {
  const readyCnt = (data.sites || []).filter((s) => s.indexnow_ready).length;
  const bdCnt = (data.sites || []).filter((s) => s.has_baidu_token).length;
  const vs = data.visibility_summary;

  $("#growth-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("gr.kpiIn"))}</span><span class="pill ${readyCnt === data.sites.length ? "pill-ok" : "pill-warn"}">${readyCnt}/${data.sites.length}</span></div>
      <div class="metric-val-row"><span class="metric-value num">${readyCnt} / ${data.sites.length}</span></div>
      <div class="metric-foot mono">${esc(data.shared_indexnow_key ? data.shared_indexnow_key.slice(0, 14) + "…" : t("gr.kpiNotSet"))}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("gr.kpiBaidu"))}</span></div>
      <div class="metric-val-row"><span class="metric-value num">${bdCnt} / ${data.sites.length}</span></div>
      <div class="metric-foot">${esc(t("gr.kpiBaiduSub"))}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("gr.kpiBing"))}</span><span class="pill">${esc(t("gr.kpiNonBrand", { pct: vs.non_brand_bing_hit_rate ?? 0 }))}</span></div>
      <div class="metric-val-row"><span class="metric-value num">${vs.bing_hit_rate}%</span></div>
      <div class="metric-foot num">${t("gr.kpiQueriesFoot", { tot: vs.total_queries, nb: vs.non_brand_queries ?? 0 })}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-top"><span class="metric-label">${esc(t("gr.kpiAi"))}</span><span class="pill ${vs.ai_enabled ? "pill-blue" : ""}">${esc(vs.ai_enabled ? t("gr.kpiAiOn") : t("gr.kpiAiOff"))}</span></div>
      <div class="metric-val-row"><span class="metric-value num" style="color:var(--accent)">${vs.ai_enabled ? vs.ai_hit_rate + "%" : "—"}</span></div>
      <div class="metric-foot">${esc(vs.ai_enabled ? t("gr.kpiAiOnSub") : t("gr.kpiAiOffSub"))}</div>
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
      <td>${s.indexnow_ready ? `<span class="pill pill-ok">${esc(t("gr.verified"))}</span>` : `<span class="pill pill-err">${esc(t("gr.notReady"))}</span>`}</td>
      <td>${s.has_baidu_token ? `<span class="pill pill-ok">${esc(t("gr.configured"))}</span>` : `<span class="pill">${esc(t("gr.unset"))}</span>`}</td>
      <td class="col-right">
        <button class="btn btn-secondary btn-xs" data-push-in="${esc(s.domain)}">${esc(t("gr.btnPushIn"))}</button>
        <button class="btn btn-secondary btn-xs" data-cfg-bd="${esc(s.domain)}">${esc(t("gr.btnBaiduTk"))}</button>
        ${
          !s.has_baidu_token
            ? ""
            : s.baidu_quota_exhausted
            ? `<button class="btn btn-secondary btn-xs" disabled title="${esc(t("gr.btnPushBdFullTip"))}">${esc(t("gr.btnPushBdFull"))}</button>`
            : `<button class="btn btn-secondary btn-xs" data-push-bd="${esc(s.domain)}">${esc(
                typeof s.baidu_remain_today === "number" && s.baidu_remain_today > 0
                  ? t("gr.btnPushBdLeft", { n: s.baidu_remain_today })
                  : t("gr.btnPushBd")
              )}</button>`
        }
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
        <td><span class="pill ${l.success ? "pill-ok" : "pill-err"}" title="${esc(l.message)}">${esc(l.success ? t("gr.accepted") : t("gr.failed"))} · ${esc((l.message || "").slice(0, 26))}</span></td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="empty-state">${esc(t("gr.emptyLogs"))}</td></tr>`;

  $("#growth-queries-table tbody").innerHTML = (data.queries || []).length
    ? data.queries
        .map((q) => {
          const bingCell = !q.bing_checked_at
            ? `<span class="pill">${esc(t("gr.pending"))}</span>`
            : q.bing_matched
            ? `<span class="pill pill-ok">${esc(t("gr.matched"))}${q.bing_rank ? " #" + q.bing_rank : ""}</span>`
            : `<span class="pill">${esc(t("gr.missed"))}</span>`;
          const aiCell = !q.ai_checked_at
            ? `<span style="color:var(--ink-3)">—</span>`
            : q.ai_matched
            ? `<span class="pill pill-blue">${esc(t("gr.cited"))}${q.ai_rank ? " #" + q.ai_rank : ""}</span>`
            : `<span class="pill pill-warn">${esc(t("gr.uncited"))}</span>`;
          const refText = q.ai_url || q.bing_url || q.ai_snippet || q.bing_snippet || "—";
          const intentBadge = q.intent_type === "brand" ? `<span class="pill">${esc(t("gr.badgeBrand"))}</span>` : `<span class="pill pill-blue">${esc(t("gr.badgeNonBrand"))}</span>`;
          return `
        <tr>
          <td style="font-weight:500">${esc(q.query)} ${intentBadge} <span class="pill">${esc(q.locale)}</span></td>
          <td class="mono">${esc(q.domain)}</td>
          <td>${bingCell}</td>
          <td>${aiCell}</td>
          <td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;color:var(--ink-2)" title="${esc(refText)}">${esc(refText.slice(0, 56))}</td>
          <td class="col-right">
            <button class="btn btn-secondary btn-xs" data-probe-one="${q.id}">${esc(t("gr.btnProbe"))}</button>
            <button class="btn btn-ghost-danger btn-xs" data-del-query="${q.id}">${esc(t("gr.btnDelete"))}</button>
          </td>
        </tr>`;
        })
        .join("")
    : `<tr><td colspan="6" class="empty-state">${esc(t("gr.emptyQueries"))}</td></tr>`;

  $("#ai-base-url").value = data.ai_settings?.base_url || "";
  $("#ai-model").value = data.ai_settings?.model || "";
  $("#ai-probe-status").textContent = data.ai_settings?.has_api_key ? t("gr.aiKeySet") : t("gr.aiKeyUnset");
}

// ---------- 5.5 Official Search Performance (GSC / Bing) ----------
async function loadSearchConsole() {
  const days = Math.max(state.days, 7);
  const data = await api(
    `/api/search-console/report?days=${days}&domain=${encodeURIComponent(state.domain)}&provider=${encodeURIComponent(state.scProvider)}`
  );
  state.sc = data;
  renderSearchConsole(data);
}

function renderSearchConsole(data) {
  const s = data.summary || {};
  const cfg = data.config || {};

  $("#sc-kpis").innerHTML = `
    <div class="metric-cell">
      <div class="metric-label">${esc(t("sc.kpiClicks"))}</div>
      <div class="metric-value">${fmtNum(s.total_clicks || 0)}</div>
      <div class="metric-sub">GSC ${fmtNum(s.gsc_clicks || 0)} · Bing ${fmtNum(s.bing_clicks || 0)}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-label">${esc(t("sc.kpiImpr"))}</div>
      <div class="metric-value">${fmtNum(s.total_impressions || 0)}</div>
      <div class="metric-sub">GSC ${fmtNum(s.gsc_impressions || 0)} · Bing ${fmtNum(s.bing_impressions || 0)}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-label">${esc(t("sc.kpiCtr"))}</div>
      <div class="metric-value">${s.avg_ctr_pct || 0}%</div>
      <div class="metric-sub">${esc(t("sc.kpiAvgPos", { pos: s.avg_position ? "#" + s.avg_position : "--" }))}</div>
    </div>
    <div class="metric-cell">
      <div class="metric-label">${esc(t("sc.kpiIndex"))}</div>
      <div class="metric-value">${fmtNum(s.bing_indexed_total || 0)} <span style="font-size:14px;color:var(--muted);font-weight:500">/ ${s.opportunities_count || 0}</span></div>
      <div class="metric-sub">${esc(t("sc.kpiIndexSub"))}</div>
    </div>
  `;

  const syncParts = [];
  if (cfg.bing_last_sync) syncParts.push(`Bing: ${cfg.bing_last_sync.slice(0, 16).replace("T", " ")}`);
  if (cfg.gsc_last_sync) syncParts.push(`GSC: ${cfg.gsc_last_sync.slice(0, 16).replace("T", " ")}`);
  $("#sc-sync-meta").textContent = syncParts.length
    ? t("sc.syncMeta", { parts: syncParts.join(" · ") })
    : t("sc.syncMetaEmpty");

  const chart = getChart("chart-sc-trend");
  const series = data.daily_series || [];
  if (chart) {
    chart.setOption({
      tooltip: { trigger: "axis" },
      legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 8, textStyle: { color: "#64748b", fontSize: 12 } },
      grid: { left: 52, right: 48, top: 52, bottom: 28 },
      xAxis: {
        type: "category",
        data: series.map((d) => d.date.slice(5)),
        axisLine: { lineStyle: { color: "#e2e8f0" } },
        axisLabel: { color: "#64748b", fontSize: 11 },
      },
      yAxis: [
        { type: "value", name: t("sc.axisImpr"), nameGap: 14, nameTextStyle: { color: "#94a3b8", fontSize: 11 }, splitLine: { lineStyle: { color: "#f1f5f9" } }, axisLabel: { color: "#64748b", fontSize: 11 } },
        { type: "value", name: t("sc.axisClicks"), nameGap: 14, nameTextStyle: { color: "#94a3b8", fontSize: 11 }, splitLine: { show: false }, axisLabel: { color: "#64748b", fontSize: 11 } },
      ],
      series: [
        { name: t("sc.serGscImpr"), type: "bar", stack: "imp", yAxisIndex: 0, data: series.map((d) => d.gsc_impressions), itemStyle: { color: "rgba(37, 99, 235, 0.22)", borderRadius: [2, 2, 0, 0] } },
        { name: t("sc.serBingImpr"), type: "bar", stack: "imp", yAxisIndex: 0, data: series.map((d) => d.bing_impressions), itemStyle: { color: "rgba(5, 150, 105, 0.22)", borderRadius: [2, 2, 0, 0] } },
        { name: t("sc.serGscClicks"), type: "line", smooth: true, yAxisIndex: 1, data: series.map((d) => d.gsc_clicks), itemStyle: { color: "#2563eb" }, lineStyle: { width: 2.2 } },
        { name: t("sc.serBingClicks"), type: "line", smooth: true, yAxisIndex: 1, data: series.map((d) => d.bing_clicks), itemStyle: { color: "#059669" }, lineStyle: { width: 2.2 } },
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
    : `<tr><td colspan="7" class="empty-state">${esc(t("sc.emptyQueries"))}</td></tr>`;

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
    : `<tr><td colspan="7" class="empty-state">${esc(t("sc.emptyOpps"))}</td></tr>`;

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
    : `<tr><td colspan="6" class="empty-state">${esc(t("sc.emptyPages"))}</td></tr>`;

  const idxRows = [];
  (data.index_snapshots || []).forEach((sn) => {
    if (sn.provider === "bing") {
      const smList = Array.isArray(sn.sitemaps) ? sn.sitemaps : [];
      const smTotal = smList.reduce((acc, f) => acc + Number(f.submitted || 0), 0);
      const smBadge = smList.length
        ? ` <span class="pill pill-info" title="${esc(smList.map((f) => `${f.path} (${f.status})`).join("\n"))}">Sitemap ${smTotal || smList.length}</span>`
        : "";
      idxRows.push(`<tr>
        <td>${provPill("bing")}</td>
        <td class="mono">${esc(sn.domain)}${smBadge}</td>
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
    : `<tr><td colspan="6" class="empty-state">${esc(t("sc.emptyIndex"))}</td></tr>`;

  const bingSyncDot = cfg.bing_last_sync
    ? t("sc.lastSyncDot", { time: cfg.bing_last_sync.slice(0, 16).replace("T", " ") })
    : "";
  $("#sc-bing-status").textContent = cfg.has_bing_key
    ? cfg.bing_last_error
      ? t("sc.bingErr", { err: cfg.bing_last_error })
      : t("sc.bingOk", { sync: bingSyncDot })
    : t("sc.bingSub");

  $("#sc-gsc-site").value = cfg.gsc_site_url || "";
  $("#sc-gsc-proxy").value = cfg.gsc_proxy_url || "";
  const gscSyncDot = cfg.gsc_last_sync
    ? t("sc.lastSyncDot", { time: cfg.gsc_last_sync.slice(0, 16).replace("T", " ") })
    : "";
  $("#sc-gsc-status").textContent = cfg.has_gsc_json
    ? cfg.gsc_last_error
      ? t("sc.gscErr", { email: cfg.gsc_client_email, err: cfg.gsc_last_error })
      : t("sc.gscOk", { email: cfg.gsc_client_email, sync: gscSyncDot })
    : cfg.gsc_last_sync
      ? t("sc.gscBridgeOk", { time: cfg.gsc_last_sync.slice(0, 16).replace("T", " ") })
      : t("sc.gscBridgeHint");
}

// ---------- 6. Sites & Benchmarks ----------
async function loadSites() {
  const [data, wh] = await Promise.all([
    api("/api/sites"),
    api("/api/settings/webhook").catch(() => null),
  ]);
  state.sites = data.sites;
  syncDomainSelector(data.sites);
  renderSites(data.sites);
  if (wh) renderWebhookSettings(wh);
}

function renderWebhookSettings(wh) {
  const langEl = $("#wh-lang");
  const enEl = $("#wh-enabled");
  const stEl = $("#wh-status");
  if (langEl && wh.weekly_digest_lang) langEl.value = wh.weekly_digest_lang;
  if (enEl) enEl.checked = Boolean(wh.weekly_digest_enabled);
  if (stEl) {
    if (!wh.configured) {
      stEl.textContent = t("st.whUnset");
    } else {
      const sent = wh.last_sent ? ` · ${t("st.whLastSent", { time: wh.last_sent.slice(0, 16).replace("T", " "), st: wh.last_status || "OK" })}` : "";
      stEl.textContent = `${t("st.whActive", { url: wh.webhook_url_masked })}${sent}`;
    }
  }
}

function renderSites(sites) {
  $("#manage-sites-table tbody").innerHTML = sites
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
      <td>${s.site_type === "benchmark" ? `<span class="pill pill-blue">${esc(t("st.roleBench"))}</span>` : `<span class="pill">${esc(t("st.roleOwned"))}</span>`}</td>
      <td>${esc(s.region_focus === "cn" ? t("st.regCn") : s.region_focus === "overseas" ? t("st.regOverseas") : t("st.regGlobal"))}</td>
      <td class="mono" style="color:var(--ink-2)">${esc(s.umami_domain || "—")}</td>
      <td style="color:var(--ink-2)">${esc(s.notes || "")}</td>
      <td class="col-right">
        <button class="btn btn-secondary btn-xs" data-recheck-site="${s.id}">${esc(t("st.btnAudit"))}</button>
        <button class="btn btn-ghost-danger btn-xs" data-del-site="${s.id}">${esc(t("st.btnRemove"))}</button>
      </td>
    </tr>`
    )
    .join("");
}

// ---------- Site Diagnostics & Live Asset Drawer ----------
function openSiteDrawer(siteId, initialTab = "diag") {
  const site = (state.overview?.sites || state.sites).find((s) => s.id === Number(siteId));
  if (!site) return;
  state.drawerSiteId = site.id;
  state.drawerTab = initialTab;
  $("#drawer-title").textContent = site.name;
  $("#drawer-sub").textContent = t("dr.subMeta", {
    domain: site.domain,
    time: site.checked_at ? site.checked_at.slice(0, 19).replace("T", " ") : t("dr.neverAudited"),
  });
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
            <span class="ring-lbl">${esc(t("dr.overall"))}</span>
          </div>
        </div>
        <div class="dim-bars">
          <div class="dim-row">
            <div class="dim-head"><span>${esc(t("dr.seoDim"))}</span><strong class="num">${seo} / 50</strong></div>
            <div class="dim-track"><div class="dim-fill" style="width:${(seo / 50) * 100}%;background:#0f172a"></div></div>
          </div>
          <div class="dim-row">
            <div class="dim-head"><span>${esc(t("dr.geoDim"))}</span><strong class="num">${geo} / 50</strong></div>
            <div class="dim-track"><div class="dim-fill" style="width:${(geo / 50) * 100}%;background:#0071e3"></div></div>
          </div>
          <div class="metric-foot num">HTTP <strong>${site.http_status ?? "ERR"}</strong> · TTFB <strong>${site.ttfb_ms ?? "-"}ms</strong> · ${esc(t("dr.sslLeft", { days: site.ssl_days_left ?? "-" }))}</div>
        </div>
      </div>

      <div class="kv-grid">
        <div class="kv-box"><div class="kv-k">Title</div><div class="kv-v">${esc(c.title || t("au.missing"))}</div></div>
        <div class="kv-box"><div class="kv-k">Canonical &amp; Language</div><div class="kv-v mono">${esc(c.canonical || t("au.missing"))} (${esc(c.html_lang || "-")})</div></div>
        <div class="kv-box"><div class="kv-k">${esc(t("dr.kvContent"))}</div><div class="kv-v num">${esc(t("au.chars", { n: fmtNum(site.text_length) }))} · ${fmtNum(site.sitemap_urls)} URLs · hreflang: ${esc((c.hreflangs || []).join(", ") || t("dr.none"))}</div></div>
        <div class="kv-box"><div class="kv-k">${esc(t("dr.kvStruct"))}</div><div class="kv-v">${esc((c.json_ld_types || []).join(", ") || t("dr.none"))} · ${esc(t("dr.mdNeg"))}: ${esc(site.supports_markdown ? t("dr.supported") : t("dr.disabled"))}</div></div>
      </div>

      <div>
        <h4 style="margin:0 0 10px;font-size:13.5px">${esc(t("dr.suggestions", { n: issues.length }))}</h4>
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
              : `<div class="healthy-card" style="min-height:auto"><h4 class="healthy-title">${esc(t("dr.allPassTitle"))}</h4><p class="healthy-desc">${esc(t("dr.allPassDesc"))}</p></div>`
          }
        </div>
      </div>
    `;
  } else if (state.drawerTab === "history") {
    body.innerHTML = `
      <div>
        <h4 style="margin:0 0 4px;font-size:14px">${esc(t("dr.histTitle"))}</h4>
        <p class="panel-sub" style="margin-bottom:14px">${esc(t("dr.histSub"))}</p>
        <div id="chart-drawer-history" class="chart-box-sm"></div>
      </div>
      <div class="table-wrap">
        <table class="data-table" id="drawer-history-table">
          <thead><tr><th>${esc(t("dr.thTime"))}</th><th class="col-right">${esc(t("dr.thTotal"))}</th><th class="col-right">SEO</th><th class="col-right">GEO</th><th class="col-right">TTFB</th><th class="col-right">Sitemap</th></tr></thead>
          <tbody><tr><td colspan="6" class="empty-state">${esc(t("dr.loadingHist"))}</td></tr></tbody>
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
          { name: t("dr.overall"), type: "line", smooth: 0.3, data: hist.map((x) => x.overall_score), lineStyle: { width: 2.2, color: "#0f172a" }, itemStyle: { color: "#0f172a" } },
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
        <button type="button" class="btn btn-secondary btn-xs" id="btn-copy-asset">${esc(t("dr.copyAsset"))}</button>
      </div>
      <div id="asset-meta" class="caption mono">${esc(t("dr.fetching"))}</div>
      <pre id="drawer-asset-code" class="asset-code">${esc(t("dr.loading"))}</pre>
    `;
    await loadDrawerAsset(site.id, state.drawerAsset);
  } else if (state.drawerTab === "sample") {
    body.innerHTML = `
      <div class="asset-toolbar">
        <div>
          <h4 style="margin:0 0 3px;font-size:14px">${esc(t("dr.sampleTitle"))}</h4>
          <p class="panel-sub" style="margin:0">${esc(t("dr.sampleSub"))}</p>
        </div>
        <button type="button" class="btn btn-secondary btn-xs" id="btn-run-sample">${esc(t("dr.sampleRun"))}</button>
      </div>
      <div id="drawer-sample-summary" class="caption mono">${esc(t("dr.sampleLoading"))}</div>
      <div class="table-wrap">
        <table class="data-table" id="drawer-sample-table">
          <thead><tr><th>URL</th><th class="col-right">HTTP</th><th class="col-right">Canonical</th><th class="col-right">H1</th><th class="col-right">${esc(t("au.thText"))}</th><th>Title</th></tr></thead>
          <tbody><tr><td colspan="6" class="empty-state">${esc(t("dr.sampleLoading"))}</td></tr></tbody>
        </table>
      </div>
    `;
    const runSample = async () => {
      const sumEl = $("#drawer-sample-summary");
      const tbody = $("#drawer-sample-table tbody");
      if (sumEl) sumEl.textContent = t("dr.sampleLoading");
      try {
        const res = await api(`/api/sites/${site.id}/sample-audit?limit=10`);
        if (sumEl) {
          sumEl.textContent = t("dr.sampleSummary", {
            ok: res.ok_count || 0,
            sampled: res.sampled_count || 0,
            total: res.total_sitemap_urls || 0,
            errs: res.error_count || 0,
            dups: (res.duplicate_titles || []).length,
            canon: res.missing_canonical_count || 0,
            thin: res.thin_pages_count || 0,
          });
        }
        const pages = res.pages || [];
        if (tbody) {
          tbody.innerHTML = pages.length
            ? pages
                .map((p) => {
                  const shortUrl = p.url.replace(/^https?:\/\/[^/]+/, "") || "/";
                  const stPill =
                    p.status === 200
                      ? `<span class="status-line num"><span class="dot-ok"></span>200</span>`
                      : `<span class="pill pill-err">${esc(p.status || "ERR")}</span>`;
                  return `
                  <tr>
                    <td class="mono" style="max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(p.url)}"><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(shortUrl)}</a></td>
                    <td class="col-right">${stPill}</td>
                    <td class="col-right">${p.canonical_ok ? "✓" : `<span style="color:var(--err)">✕</span>`}</td>
                    <td class="col-right num">${p.h1_count || 0}</td>
                    <td class="col-right num" style="color:${(p.text_length || 0) < 250 ? "var(--warn)" : "var(--ink-2)"}">${fmtNum(p.text_length || 0)}</td>
                    <td style="max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(p.title || p.error || "")}">${esc(p.title || p.error || "—")}</td>
                  </tr>`;
                })
                .join("")
            : `<tr><td colspan="6" class="empty-state">${esc(res.error || t("dr.sampleEmpty"))}</td></tr>`;
        }
      } catch (err) {
        if (sumEl) sumEl.textContent = t("dr.fetchFail", { msg: err.message });
      }
    };
    $("#btn-run-sample")?.addEventListener("click", runSample);
    await runSample();
  }
}

async function loadDrawerAsset(siteId, assetType) {
  state.drawerAsset = assetType;
  const metaEl = $("#asset-meta");
  const codeEl = $("#drawer-asset-code");
  if (!codeEl) return;
  codeEl.textContent = t("dr.fetching");
  try {
    const res = await api(`/api/sites/${siteId}/asset?asset_type=${assetType}`);
    state.drawerAssetText = res.content || "";
    if (metaEl) metaEl.textContent = `${res.url} · HTTP ${res.status ?? "ERR"} · ${res.ms}ms`;
    codeEl.textContent = res.content || res.error || t("dr.emptyAsset");
  } catch (err) {
    codeEl.textContent = t("dr.fetchFail", { msg: err.message });
  }
}

function closeDrawer() {
  $("#drawer-backdrop").hidden = true;
}

// ---------- Event Bindings ----------
function bindEvents() {
  $$("[data-lang-btn]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const target = btn.dataset.langBtn;
      if (target && target !== getLang()) switchLanguage(target);
    })
  );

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
    btn.textContent = t("login.verifying");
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
      btn.textContent = t("login.submit");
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

  // Segmented days filter
  $$("#days-segment .seg-btn").forEach((b) =>
    b.addEventListener("click", () => {
      $$("#days-segment .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      state.days = Number(b.dataset.days);
      loadActiveTab();
    })
  );

  $("#global-domain").addEventListener("change", (e) => {
    state.domain = e.target.value;
    if (state.tab === "bots" || state.tab === "traffic" || state.tab === "search-console") {
      loadActiveTab();
    }
  });

  $("#global-search").addEventListener("input", (e) => {
    state.search = e.target.value;
    if (state.overview) {
      renderOverview(state.overview);
      renderAuditMatrix(state.overview.sites);
    }
  });

  // Keyboard shortcuts: `/` focus search, `Esc` close drawer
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
    toast(t("msg.auditingAll"));
    try {
      await api("/api/audits/run", { method: "POST" });
      toast(t("msg.auditDone"));
      await loadOverview();
    } catch (err) {
      toast(t("msg.auditFail", { msg: err.message }));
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
      toast(t("msg.logsSynced", { n: r.bot_hits_added || 0 }));
      await loadBots();
    } catch (err) {
      toast(t("msg.syncFail", { msg: err.message }));
    } finally {
      btn.disabled = false;
    }
  });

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
      toast(t("msg.siteAdded"));
      await loadSites();
    } catch (err) {
      toast(err.message);
    }
  });

  $("#webhook-settings-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const urlVal = ($("#wh-url")?.value || "").trim();
    const payload = {
      webhook_url: urlVal || null,
      weekly_digest_lang: $("#wh-lang")?.value || "zh",
      weekly_digest_enabled: Boolean($("#wh-enabled")?.checked),
    };
    try {
      const res = await api("/api/settings/webhook", { method: "POST", body: JSON.stringify(payload) });
      if ($("#wh-url")) $("#wh-url").value = "";
      renderWebhookSettings(res);
      toast(t("st.whSaved"));
    } catch (err) {
      toast(err.message);
    }
  });

  $("#btn-webhook-test")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const res = await api("/api/settings/webhook/test", { method: "POST" });
      toast(t("st.whTestOk", { msg: res.message || "200" }));
      const wh = await api("/api/settings/webhook").catch(() => null);
      if (wh) renderWebhookSettings(wh);
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  $("#btn-push-all-indexnow")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    toast(t("msg.pushingAllIn"));
    try {
      const r = await api("/api/growth/push/indexnow", { method: "POST", body: JSON.stringify({ domain: "all" }) });
      const ok = (r.results || []).filter((x) => x.success).length;
      toast(t("msg.pushAllDone", { ok, tot: r.results.length }));
      await loadGrowth();
    } catch (err) {
      toast(t("msg.pushFail", { msg: err.message }));
    } finally {
      btn.disabled = false;
    }
  });

  $("#btn-run-probe")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    toast(t("msg.probingAll"));
    try {
      const r = await api("/api/growth/probe", { method: "POST" });
      toast(t("msg.probeDone", { n: r.count }));
      await loadGrowth();
    } catch (err) {
      toast(t("msg.probeFail", { msg: err.message }));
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
      toast(t("msg.queryAdded"));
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
      toast(t("msg.aiSaved"));
      await loadGrowth();
    } catch (err) {
      toast(err.message);
    }
  });

  // Delegated click handlers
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
      toast(t("msg.auditingOne"));
      await api(`/api/audits/run?site_id=${recheckEl.dataset.recheckSite}`, { method: "POST" });
      toast(t("msg.auditOneDone"));
      await loadOverview();
      return;
    }
    const delEl = e.target.closest("[data-del-site]");
    if (delEl) {
      if (!confirm(t("msg.confirmDelSite"))) return;
      await api(`/api/sites/${delEl.dataset.delSite}`, { method: "DELETE" });
      toast(t("msg.siteDeleted"));
      await loadSites();
      return;
    }
    const pushInEl = e.target.closest("[data-push-in]");
    if (pushInEl) {
      const dom = pushInEl.dataset.pushIn;
      toast(t("msg.pushingIn", { domain: dom }));
      const r = await api("/api/growth/push/indexnow", { method: "POST", body: JSON.stringify({ domain: dom }) });
      toast(
        r.results?.[0]?.success
          ? t("msg.pushInOk", { domain: dom })
          : t("msg.failPrefix", { msg: r.results?.[0]?.message || "" })
      );
      await loadGrowth();
      return;
    }
    const cfgBdEl = e.target.closest("[data-cfg-bd]");
    if (cfgBdEl) {
      const dom = cfgBdEl.dataset.cfgBd;
      const tk = prompt(t("msg.promptBaidu", { domain: dom }));
      if (tk !== null) {
        await api("/api/growth/config", { method: "POST", body: JSON.stringify({ domain: dom, baidu_token: tk.trim() }) });
        toast(t("msg.baiduSaved"));
        await loadGrowth();
      }
      return;
    }
    const pushBdEl = e.target.closest("[data-push-bd]");
    if (pushBdEl) {
      const dom = pushBdEl.dataset.pushBd;
      toast(t("msg.pushingBd", { domain: dom }));
      const r = await api("/api/growth/push/baidu", { method: "POST", body: JSON.stringify({ domain: dom }) });
      toast(
        r.results?.[0]?.success
          ? t("msg.pushBdOk", { domain: dom })
          : t("msg.receiptPrefix", { msg: r.results?.[0]?.message || "" })
      );
      await loadGrowth();
      return;
    }
    const probeOneEl = e.target.closest("[data-probe-one]");
    if (probeOneEl) {
      toast(t("msg.probingOne"));
      await api(`/api/growth/probe?query_id=${probeOneEl.dataset.probeOne}`, { method: "POST" });
      await loadGrowth();
      toast(t("msg.probeOneDone"));
      return;
    }
    const delQueryEl = e.target.closest("[data-del-query]");
    if (delQueryEl) {
      await api(`/api/growth/queries/${delQueryEl.dataset.delQuery}`, { method: "DELETE" });
      toast(t("msg.queryDeleted"));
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
        btn.textContent = t("dr.copied");
        btn.style.color = "var(--ok)";
        setTimeout(() => {
          btn.textContent = t("dr.copyAsset");
          btn.style.color = "";
        }, 1500);
      } catch {
        toast(t("msg.copyFail"));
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
      toast(t("msg.syncingBing"));
      try {
        const res = await api("/api/search-console/sync?provider=bing", { method: "POST" });
        const b = res.results?.bing || {};
        toast(b.ok ? t("msg.bingSyncOk", { sites: b.synced_sites, queries: b.total_queries }) : b.message || t("msg.bingSyncFail"));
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
      toast(t("msg.syncingGsc"));
      try {
        const res = await api("/api/search-console/sync?provider=gsc", { method: "POST" });
        const g = res.results?.gsc || {};
        toast(g.ok ? t("msg.gscSyncOk", { queries: g.queries, pages: g.pages }) : g.message || t("msg.gscSyncFail"));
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
        toast(t("msg.gscCmdCopied"));
      } catch {
        prompt(t("msg.gscCmdPrompt"), cmd);
      }
      return;
    }
  });

  $("#sc-bing-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const key = $("#sc-bing-key").value.trim();
    if (!key && !state.sc?.config?.has_bing_key) {
      toast(t("msg.enterBingKey"));
      return;
    }
    try {
      if (key) {
        await api("/api/search-console/settings", { method: "POST", body: JSON.stringify({ bing_api_key: key }) });
        $("#sc-bing-key").value = "";
      }
      toast(t("msg.bingSavedSyncing"));
      const res = await api("/api/search-console/sync?provider=bing", { method: "POST" });
      const b = res.results?.bing || {};
      toast(
        b.ok
          ? t("msg.bingFullSync", { sites: b.synced_sites, daily: b.total_daily, queries: b.total_queries })
          : b.message || t("msg.bingSyncFail")
      );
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
      toast(t("msg.gscSaved"));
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
      toast(t("msg.drawerRefreshed"));
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
    }
  });
}

async function boot() {
  applyStaticI18n(document);
  bindEvents();
  try {
    const auth = await api("/api/auth/status");
    state.auth = auth;
    if (auth.app_name) {
      const lb = $("#login-brand-name");
      const sb = $("#sidebar-brand-name");
      if (lb) lb.textContent = auth.app_name;
      if (sb) sb.textContent = auth.app_name;
    }
    if (auth.app_subtitle) {
      const sm = $("#sidebar-brand-meta");
      if (sm) sm.textContent = auth.app_subtitle;
    }
    updateBrandTitle();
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
