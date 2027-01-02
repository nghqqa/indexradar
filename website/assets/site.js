(() => {
  const isZh = (document.documentElement.lang || "").toLowerCase().startsWith("zh");
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const track = (name, data) => {
    try {
      if (window.umami && typeof window.umami.track === "function") {
        window.umami.track(name, data || {});
      }
    } catch {
      // Ignore analytics failures
    }
  };

  // Interactive Console Tour Tabs
  const tabs = Array.from(document.querySelectorAll(".tour-tab"));
  const img = document.getElementById("tour-img");
  const title = document.getElementById("tour-title");
  const desc = document.getElementById("tour-desc");
  const pills = document.getElementById("tour-pills");

  if (tabs.length && img && title && desc && pills) {
    tabs.forEach((btn) => {
      btn.addEventListener("click", () => {
        tabs.forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
        img.src = btn.dataset.img;
        img.alt = btn.dataset.alt || btn.dataset.title;
        title.textContent = btn.dataset.title || "";
        desc.textContent = btn.dataset.desc || "";
        const tags = (btn.dataset.pills || "").split("|").filter(Boolean);
        pills.innerHTML = tags.map((t) => `<span class="pill-tag">${esc(t)}</span>`).join("");
      });
    });
  }

  // Copy Code Buttons
  document.querySelectorAll("[data-copy-target]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = document.getElementById(btn.dataset.copyTarget);
      if (!target) return;
      const orig = btn.textContent;
      try {
        await navigator.clipboard.writeText(target.textContent.trim());
        btn.classList.add("copied");
        btn.textContent = btn.dataset.copiedLabel || "Copied";
        setTimeout(() => {
          btn.classList.remove("copied");
          btn.textContent = orig;
        }, 1600);
      } catch {
        const range = document.createRange();
        range.selectNodeContents(target);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
      }
    });
  });

  // Mobile Menu Toggle
  const menuBtn = document.getElementById("menu-btn");
  const drawer = document.getElementById("mobile-drawer");
  if (menuBtn && drawer) {
    const closeMenu = () => {
      menuBtn.setAttribute("aria-expanded", "false");
      drawer.hidden = true;
    };
    menuBtn.addEventListener("click", () => {
      const next = menuBtn.getAttribute("aria-expanded") !== "true";
      menuBtn.setAttribute("aria-expanded", String(next));
      drawer.hidden = !next;
    });
    drawer.querySelectorAll("a").forEach((a) => a.addEventListener("click", closeMenu));
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeMenu();
    });
  }

  // Shared state for last scanned site (auto-fills booking modal)
  let lastAudit = null;

  // Lead / Booking Modal
  const modal = document.getElementById("lead-modal");
  const leadForm = document.getElementById("lead-form");
  const leadDomain = document.getElementById("lead-domain");
  const leadTier = document.getElementById("lead-tier");
  const leadContact = document.getElementById("lead-contact");
  const leadNotes = document.getElementById("lead-notes");
  const leadHp = document.getElementById("lead-hp");
  const leadStatus = document.getElementById("lead-status");
  const leadSubmit = document.getElementById("lead-submit");

  const openLeadModal = (tier, presetDomain) => {
    if (!modal) return;
    if (leadTier && tier) leadTier.value = tier;
    if (leadDomain) {
      const dom = presetDomain || (lastAudit && lastAudit.domain) || "";
      if (dom) leadDomain.value = dom;
    }
    if (leadStatus) {
      leadStatus.hidden = true;
      leadStatus.textContent = "";
      leadStatus.className = "modal-status";
    }
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    setTimeout(() => {
      if (leadDomain && !leadDomain.value) leadDomain.focus();
      else if (leadContact) leadContact.focus();
    }, 40);
  };

  const closeLeadModal = () => {
    if (!modal) return;
    modal.hidden = true;
    document.body.style.overflow = "";
  };

  if (modal) {
    document.querySelectorAll("[data-open-lead]").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.preventDefault();
        const tier = el.getAttribute("data-open-lead") || "remediation";
        openLeadModal(tier);
      });
    });
    modal.querySelectorAll("[data-close-lead]").forEach((el) => {
      el.addEventListener("click", closeLeadModal);
    });
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeLeadModal();
    });
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !modal.hidden) closeLeadModal();
    });
  }

  if (leadForm && leadSubmit && leadStatus) {
    leadForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const domainVal = (leadDomain?.value || "").trim();
      const contactVal = (leadContact?.value || "").trim();
      const tierVal = leadTier?.value || "remediation";
      const notesVal = (leadNotes?.value || "").trim();
      if (!domainVal || !contactVal) return;

      const origText = leadSubmit.textContent;
      leadSubmit.disabled = true;
      leadSubmit.textContent = isZh ? "提交中..." : "Submitting...";
      leadStatus.hidden = true;

      const matchesLast =
        lastAudit && domainVal.toLowerCase().replace(/^https?:\/\//, "").split("/")[0] === lastAudit.domain;
      try {
        const resp = await fetch("/api/public/lead", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            domain: domainVal,
            contact: contactVal,
            tier: tierVal,
            lang: isZh ? "zh" : "en",
            notes: notesVal,
            audit_score: matchesLast ? lastAudit.overall_score : null,
            seo_score: matchesLast ? lastAudit.seo_score : null,
            geo_score: matchesLast ? lastAudit.geo_score : null,
            hp: leadHp ? leadHp.value : "",
          }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          throw new Error(data.detail || (isZh ? "提交失败，请稍后重试或直接发邮件至 hi@nghqqa.cn" : "Submission failed. Please retry or email hi@nghqqa.cn."));
        }
        track("seo_lead_submit", { tier: tierVal, lang: isZh ? "zh" : "en" });
        leadStatus.className = "modal-status ok";
        leadStatus.textContent = isZh
          ? `已收到你的预约（编号 #${data.lead_id || "OK"}）！我们会在 12 小时内通过 ${contactVal} 联系你并发送详细方案。`
          : `Request received (#${data.lead_id || "OK"})! We'll reply to ${contactVal} within 12 hours with your scope & timeline.`;
        leadStatus.hidden = false;
        leadForm.reset();
      } catch (err) {
        leadStatus.className = "modal-status err";
        leadStatus.textContent = err.message || String(err);
        leadStatus.hidden = false;
      } finally {
        leadSubmit.disabled = false;
        leadSubmit.textContent = origText;
      }
    });
  }

  // Hero Instant 5s Audit Widget
  const scanForm = document.getElementById("scan-form");
  const scanInput = document.getElementById("scan-url");
  const scanBtn = document.getElementById("scan-btn");
  const scanErr = document.getElementById("scan-error");
  const scanResult = document.getElementById("scan-result");

  const renderScanResult = (d) => {
    if (!scanResult) return;
    const score = Number(d.overall_score || 0);
    const scoreCls = score >= 90 ? "score-good" : score >= 70 ? "score-mid" : "score-low";
    const s = d.signals || {};
    const chips = [
      { ok: s.has_llms, label: s.has_llms ? "/llms.txt ✓" : "/llms.txt ✗" },
      { ok: s.has_llms_full, warn: !s.has_llms_full, label: s.has_llms_full ? "/llms-full.txt ✓" : "/llms-full.txt —" },
      { ok: (s.json_ld_types || []).length > 0, label: (s.json_ld_types || []).length ? `JSON-LD (${s.json_ld_types.length}) ✓` : "JSON-LD ✗" },
      {
        ok: s.has_robots && (s.blocked_ai_bots || []).length === 0 && (s.explicit_ai_allow || 0) >= 3,
        warn: s.has_robots && (s.blocked_ai_bots || []).length === 0 && (s.explicit_ai_allow || 0) < 3,
        label: (s.blocked_ai_bots || []).length
          ? (isZh ? `AI 爬虫被拦截 (${s.blocked_ai_bots.length})` : `AI Bots Blocked (${s.blocked_ai_bots.length})`)
          : `AI Allow: ${s.explicit_ai_allow || 0}`,
      },
      { ok: s.has_canonical, label: s.has_canonical ? "Canonical ✓" : "Canonical ✗" },
      { ok: (s.text_length || 0) >= 1200, warn: (s.text_length || 0) >= 600 && (s.text_length || 0) < 1200, label: `SSR ${s.text_length || 0} chars` },
    ];

    const issues = (d.issues || []).slice(0, 5);
    const issuesHtml = issues.length
      ? `<ul class="scan-issues">${issues
          .map(
            (it) =>
              `<li><span class="prio-tag prio-${esc(it.priority)}">${esc(it.priority)}</span><div><strong>${esc(it.title)}</strong><span>${esc(it.detail)}</span></div></li>`
          )
          .join("")}</ul>`
      : `<div class="modal-status ok">${isZh ? "太棒了！全部 14 项 SEO & GEO 核心指标均无 P0/P1 阻断问题。" : "Clean sweep! Zero P0/P1 blockers detected across all 14 SEO & GEO checks."}</div>`;

    const ctaCopy =
      score < 95
        ? isZh
          ? `发现 <strong>${d.total_issues || issues.length} 项待优化点</strong>（${d.p0_count || 0} 项 P0 关键缺陷）。想 48 小时内直接拉到 95–100 分？`
          : `Found <strong>${d.total_issues || issues.length} issue(s)</strong> (${d.p0_count || 0} P0 blockers) hurting Google &amp; AI citations. Want us to fix them in 48h?`
        : isZh
          ? `基线非常优秀！建议部署私有 IndexRadar 监控 AI 爬虫抓取并加 CI 门禁防回归。`
          : `Strong baseline! Lock it in with private AI crawler radar &amp; a GitHub Actions PR gate.`;

    const primaryBtnLabel =
      score < 95
        ? isZh
          ? "帮我一站式代改 (¥1,499 种子价)"
          : "Fix This Site ($399 Seed)"
        : isZh
          ? "部署私有监控看板 (¥2,999)"
          : "Book Private Radar Setup ($799)";
    const primaryTier = score < 95 ? "remediation" : "full";
    const secondaryBtnLabel = isZh ? "¥99 拿 4 件套成品代码包" : "4 Ready-to-Paste Files ($49)";

    scanResult.innerHTML = `
      <div class="scan-res-head">
        <div class="scan-score-group">
          <div class="scan-score-badge ${scoreCls} num">
            <strong>${score}</strong>
            <span>/ 100</span>
          </div>
          <div class="scan-meta">
            <h3>${esc(d.domain)}</h3>
            <p class="num">SEO <strong>${d.seo_score}/50</strong> &middot; GEO <strong>${d.geo_score}/50</strong> &middot; HTTP ${esc(d.http_status || "ERR")} &middot; TTFB ${esc(d.ttfb_ms ?? "-")}ms &middot; Sitemap ${esc(s.sitemap_urls ?? 0)} URLs</p>
          </div>
        </div>
        <button type="button" class="scan-close" id="scan-close-btn" aria-label="${isZh ? "关闭报告" : "Close report"}">&times;</button>
      </div>
      <div class="scan-signals">
        ${chips.map((c) => `<span class="sig-chip ${c.ok ? "ok" : c.warn ? "warn" : "bad"}">${esc(c.label)}</span>`).join("")}
      </div>
      ${issuesHtml}
      <div class="scan-cta-bar">
        <div class="scan-cta-copy">${ctaCopy}</div>
        <div class="scan-cta-btns">
          <button type="button" class="btn btn-primary" id="scan-cta-primary">${primaryBtnLabel}</button>
          ${score < 95 ? `<button type="button" class="btn btn-secondary" id="scan-cta-secondary">${secondaryBtnLabel}</button>` : ""}
        </div>
      </div>
    `;
    scanResult.hidden = false;

    document.getElementById("scan-close-btn")?.addEventListener("click", () => {
      scanResult.hidden = true;
    });
    document.getElementById("scan-cta-primary")?.addEventListener("click", () => {
      track("seo_cta_click", { cta: "scan-result-primary", tier: primaryTier, score });
      openLeadModal(primaryTier, d.domain);
    });
    document.getElementById("scan-cta-secondary")?.addEventListener("click", () => {
      track("seo_cta_click", { cta: "scan-result-audit", tier: "audit", score });
      openLeadModal("audit", d.domain);
    });
  };

  if (scanForm && scanInput && scanBtn) {
    const runScan = async (targetDomain) => {
      const val = (targetDomain || scanInput.value || "").trim();
      if (!val) {
        scanInput.focus();
        return;
      }
      scanInput.value = val;
      if (scanErr) {
        scanErr.hidden = true;
        scanErr.textContent = "";
      }
      const origLabel = scanBtn.textContent;
      scanBtn.disabled = true;
      scanBtn.textContent = isZh ? "正在体检 14 项指标..." : "Scanning 14 checks...";
      try {
        const resp = await fetch("/api/public/audit", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            url: val,
            region_focus: isZh ? "cn" : "global",
            lang: isZh ? "zh" : "en",
          }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          throw new Error(data.detail || (isZh ? "体检请求失败，请检查域名格式或稍后再试。" : "Audit failed. Please check the domain and retry."));
        }
        lastAudit = data;
        track("seo_instant_scan", { domain: data.domain, score: data.overall_score, lang: isZh ? "zh" : "en" });
        renderScanResult(data);
      } catch (err) {
        if (scanErr) {
          scanErr.textContent = err.message || String(err);
          scanErr.hidden = false;
        }
      } finally {
        scanBtn.disabled = false;
        scanBtn.textContent = origLabel;
      }
    };

    scanForm.addEventListener("submit", (e) => {
      e.preventDefault();
      runScan();
    });

    document.querySelectorAll("[data-try-domain]").forEach((btn) => {
      btn.addEventListener("click", () => {
        runScan(btn.getAttribute("data-try-domain") || "");
      });
    });
  }
})();
