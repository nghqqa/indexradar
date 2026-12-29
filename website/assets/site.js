(() => {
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
        pills.innerHTML = tags.map((t) => `<span class="pill-tag">${t}</span>`).join("");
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
        // Fallback selection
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
    const close = () => {
      menuBtn.setAttribute("aria-expanded", "false");
      drawer.hidden = true;
    };
    menuBtn.addEventListener("click", () => {
      const next = menuBtn.getAttribute("aria-expanded") !== "true";
      menuBtn.setAttribute("aria-expanded", String(next));
      drawer.hidden = !next;
    });
    drawer.querySelectorAll("a").forEach((a) => a.addEventListener("click", close));
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") close();
    });
  }
})();
