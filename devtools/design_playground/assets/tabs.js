// Real-renderer tabs:
// - Repo Overview: production mountFileOverviewPanel (totals, legend, breakdown, compact treemap)
//   + real viewHeaderHtml + real /api/git/log Commits nav rows (actorIdentityHtml, refChipHtml)
// - Large Docs: production /api/kpress/render + filterControls.menuGroupHtml picker
// - Large Diffs: production mountDiffView + /api/plugin/diff/comparison + menuGroupHtml picker
// - Widgets & Controls: production filterControls (single, multi, toggle, menu), buttons, badges, scrollboxes
import { mountDiffView } from "/plugin-static/diff/diff-view.js";
import { createCategoryPalette } from "/plugin-static/folder/category-palette.js";
import { mountFileOverviewPanel } from "/plugin-static/folder/file-overview-panel.js";
import { createFolderRollupControls } from "/plugin-static/folder/rollup-controls.js";
import { createFolderRollupProjectionPool } from "/plugin-static/folder/rollup-projection.js";

const config = window.PLAYGROUND_CONFIG;
const mb = window.metabrowser;
const icons = window.MetabrowserIcons;
const viewHeader = window.MetabrowserViewHeader;
const tuner = window.PlaygroundTuner;

const loadedTabs = new Set();
let activeDiffHandle = null;
let activeOverviewHandle = null;

function esc(value) {
  return mb.escapeHtml(String(value ?? ""));
}

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`${url} returned HTTP ${res.status}`);
  }
  return res.json();
}

function githubButtonHtml() {
  const mark =
    '<svg viewBox="-1.5 -1.5 19 19" fill="currentColor" aria-hidden="true">' +
    '<path d="M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656"/></svg>';
  return (
    `<span class="counterpart-button">` +
    `<a class="chip counterpart-open" href="#overview" title="View on GitHub">` +
    `<span class="counterpart-mark">${mark}</span></a>` +
    `<button type="button" class="chip chip-menu-trigger counterpart-more disclosure-toggle" aria-label="More GitHub links">` +
    `${icons.toggle}</button></span>`
  );
}

async function renderOverviewTab(panel) {
  activeOverviewHandle?.dispose?.();
  activeOverviewHandle = null;

  const headerHtml = viewHeader?.viewHeaderHtml
    ? viewHeader.viewHeaderHtml({
        title: config.repo_name,
        icon: icons.folder,
        iconClass: "view-header-icon",
        endHtml: githubButtonHtml(),
        metaHtml:
          `<span class="file-header-badge">Repository</span>` +
          `<span class="file-header-badge" data-tone="info">Live Checkout</span>`,
      })
    : `<div class="view-header"><div class="view-header-title-row"><span class="view-header-icon">${icons.folder}</span><h1>${esc(config.repo_name)}</h1><span class="view-header-end">${githubButtonHtml()}</span></div></div>`;

  panel.innerHTML =
    `<div class="pg-card">${headerHtml}</div>` +
    `<div class="pg-card folder-overview-host" id="pg-file-overview-card">` +
    `  <h3 class="pg-card-title">File Overview (production folder plugin)</h3>` +
    `  <div id="pg-file-overview-host"></div>` +
    `</div>` +
    `<div class="pg-two-col">` +
    `  <div class="pg-card">` +
    `    <div class="pg-card-head">` +
    `      <h3 class="pg-card-title">Commits Nav Preview</h3>` +
    `      <label class="pg-nav-width-control">Width <input type="range" id="pg-nav-width" min="220" max="380" value="300"></label>` +
    `    </div>` +
    `    <div class="pg-nav-box" id="pg-nav-preview"><p class="pg-muted-note" style="padding:10px">Loading commits…</p></div>` +
    `  </div>` +
    `  <div class="pg-card">` +
    `    <h3 class="pg-card-title">Commit Message &amp; Inline Monospace Scale Check</h3>` +
    `    <article class="kpress pg-inline-prose">` +
    `      <p>Commit <code class="git-commit-sha">c2fd743</code> updates <code>filter-controls.js</code> and <code>--scrollbar-width</code> so inline code aligns optically with enclosing prose (compare <code>1ex</code> ratios in the bar above).</p>` +
    `      <pre><code>def verify_optical_scale(prose_ex: float, mono_ex: float) -&gt; bool:\n    return 0.90 &lt;= (mono_ex / prose_ex) &lt;= 1.05  # == != =&gt; -&gt; &lt;= &gt;=</code></pre>` +
    `      <p>Toggle <strong>Ligatures On</strong> to inspect <code>-&gt;</code>, <code>=&gt;</code>, <code>!==</code>, and <code>&lt;=</code> on Fira Code, JetBrains Mono, or Google Sans Code.</p>` +
    `    </article>` +
    `  </div>` +
    `</div>`;

  // Mount Metabrowser's real File Overview panel (totals, legend, breakdown, compact treemap).
  const overviewHost = panel.querySelector("#pg-file-overview-host");
  if (overviewHost instanceof HTMLElement) {
    try {
      const palette = createCategoryPalette(window.METABROWSER_SETTINGS?.DISTRIBUTION_COLORS ?? []);
      const rollupControls = createFolderRollupControls(mb);
      const projectionPool = createFolderRollupProjectionPool();
      activeOverviewHandle = mountFileOverviewPanel(
        overviewHost,
        { path: "", raw: { is_dir: true, indexed: true } },
        mb,
        palette,
        projectionPool,
        rollupControls,
        {},
      );
    } catch (err) {
      overviewHost.innerHTML = `<div class="notice notice-error">${esc(err.message)}</div>`;
    }
  }

  // Mount live Commits nav rows via production actorIdentityHtml and refChipHtml.
  const navBox = panel.querySelector("#pg-nav-preview");
  const widthSlider = panel.querySelector("#pg-nav-width");
  if (navBox instanceof HTMLElement) {
    navBox.style.width = "300px";
    widthSlider?.addEventListener("input", () => {
      if (widthSlider instanceof HTMLInputElement) {
        navBox.style.width = `${widthSlider.value}px`;
      }
    });
    const log = await fetchJson("/api/git/log?limit=10").catch(() => null);
    const commits = Array.isArray(log?.commits) ? log.commits : [];
    const sampleRefs = [
      "main",
      "origin/stack/cosmetic-1-ui-polish",
      "origin/stack/cosmetic-2-commits-nav",
      "claude/consolidation-phase1-typography",
      "v0.14.0",
    ];
    const compacted = mb.compactRefLabels ? mb.compactRefLabels(sampleRefs) : sampleRefs;
    const rows = commits.map((c, idx) => {
      const actor = mb.actorIdentityHtml
        ? mb.actorIdentityHtml({ name: c.author_name || "Author" }, { iconOnly: true })
        : "";
      const chip =
        idx < sampleRefs.length && mb.refChipHtml
          ? mb.refChipHtml(sampleRefs[idx], {
              displayLabel: compacted[idx],
              kind: sampleRefs[idx].startsWith("v") ? "tag" : "local",
              current: idx === 0,
            })
          : "";
      const sha = esc((c.oid || c.sha || "").slice(0, 7));
      return (
        `<div class="git-graph-row pg-commit-row">` +
        `  <div class="pg-commit-top">` +
        `    <span class="git-commit-sha">${sha}</span>${chip}` +
        `    <span class="pg-commit-subject">${esc(c.subject || "")}</span>` +
        `  </div>` +
        `  <div class="git-graph-meta pg-commit-meta">${actor}` +
        `    <span class="git-graph-age pg-commit-age">${esc(c.author_date?.slice(0, 10) || "")}</span>` +
        `  </div>` +
        `</div>`
      );
    });
    navBox.innerHTML =
      rows.join("") || `<p class="pg-muted-note pg-commit-row">No commits loaded.</p>`;
  }
}

async function renderDocsTab(panel) {
  const docs = config.docs || [];
  let currentDoc = docs[0]?.path || "";
  panel.innerHTML =
    `<div class="pg-toolbar-strip">` +
    `  <span class="pg-font-role">Document</span>` +
    `  <div class="pg-menu-slot" id="pg-doc-picker"></div>` +
    `  <span class="pg-muted-note">Rendered live via <code>/api/kpress/render</code></span>` +
    `</div>` +
    `<div class="pg-card">` +
    `  <article class="kpress pg-specimen-prose">` +
    `    <h1>Heading 1 — Typography Specimen</h1>` +
    `    <h2>Heading 2 — Inline <code>code_scale</code> &amp; Variable Weight</h2>` +
    `    <h3>Heading 3 — Document Reading Rhythm</h3>` +
    `    <h4>Heading 4 — Dense Technical Notes</h4>` +
    `    <p>The quick brown fox inspects <code>--app-mono</code>, <strong>bold emphasis</strong>, and <em>italic prose</em> inside KPress’s real stylesheet. Numbers <code>0123456789</code>, punctuation <code>{} [] () =&gt; !=</code>, and identifiers like <code>kpress_static_url("css/style-tokens.css")</code> test optical balance immediately.</p>` +
    `    <blockquote><p>Blockquote prose paired with inline <code>--kpress-host-font-serif</code> and <code>--kpress-host-font-mono</code>.</p></blockquote>` +
    `    <pre><code>// Fenced code block specimen\nconst ratio = measureEx("mono") / measureEx("prose");\nif (ratio &gt;= 0.92 &amp;&amp; ratio &lt;= 1.04) return "balanced";</code></pre>` +
    `  </article>` +
    `</div>` +
    `<div class="pg-card" id="pg-kpress-doc-host"><p class="pg-muted-note">Rendering document…</p></div>`;

  const picker = panel.querySelector("#pg-doc-picker");
  const host = panel.querySelector("#pg-kpress-doc-host");
  async function loadDoc(docPath) {
    if (!host || !docPath) {
      return;
    }
    host.innerHTML = `<p class="pg-muted-note">Rendering <code>${esc(docPath)}</code> via KPress…</p>`;
    try {
      const data = await fetchJson(
        `/api/kpress/render?path=${encodeURIComponent(docPath)}&view=document`,
      );
      host.innerHTML = data.html || `<p class="pg-muted-note">Empty render.</p>`;
      tuner?.measureMetrics();
    } catch (err) {
      host.innerHTML = `<div class="notice notice-error">${esc(err.message)}</div>`;
    }
  }
  if (picker instanceof HTMLElement && docs.length > 0) {
    tuner.mountSingleMenu(
      picker,
      {
        key: "pg-doc",
        label: "Document",
        menuId: "pg-menu-doc",
        options: docs.map((d) => ({ value: d.path, label: d.label })),
      },
      () => currentDoc,
      (picked) => {
        currentDoc = picked;
        void loadDoc(picked);
      },
    );
    await loadDoc(currentDoc);
  }
}

async function renderDiffsTab(panel) {
  const commits = config.commits || [];
  let currentSha = commits[0]?.sha || "";
  panel.innerHTML =
    `<div class="pg-toolbar-strip">` +
    `  <span class="pg-font-role">Commit</span>` +
    `  <div class="pg-menu-slot" id="pg-commit-picker"></div>` +
    `  <span class="pg-muted-note">Rendered by production <code>mountDiffView</code> + <code>/api/plugin/diff/comparison</code></span>` +
    `</div>` +
    `<div class="metabrowser-diff-host" id="pg-diff-host"><p class="pg-muted-note">Loading commit diff…</p></div>`;

  const picker = panel.querySelector("#pg-commit-picker");
  const host = panel.querySelector("#pg-diff-host");
  async function loadCommit(sha) {
    if (!host || !sha) {
      return;
    }
    activeDiffHandle?.dispose?.();
    activeDiffHandle = null;
    host.innerHTML = `<p class="pg-muted-note">Fetching diff for <code>${esc(sha.slice(0, 7))}</code>…</p>`;
    try {
      const doc = await fetchJson(`/api/plugin/diff/comparison?revision=${encodeURIComponent(sha)}`);
      host.innerHTML = "";
      activeDiffHandle = mountDiffView(host, doc, mb, { showSummary: true });
      tuner?.measureMetrics();
    } catch (err) {
      host.innerHTML = `<div class="notice notice-error">Could not load diff: ${esc(err.message)}</div>`;
    }
  }
  if (picker instanceof HTMLElement && commits.length > 0) {
    tuner.mountSingleMenu(
      picker,
      {
        key: "pg-commit",
        label: "Commit",
        menuId: "pg-menu-commit",
        options: commits.map((c) => ({
          value: c.sha,
          label: `${c.short_sha} — ${c.subject.slice(0, 56)}`,
        })),
      },
      () => currentSha,
      (picked) => {
        currentSha = picked;
        void loadCommit(picked);
      },
    );
    await loadCommit(currentSha);
  } else if (host) {
    host.innerHTML = `<div class="notice">No Git commits detected in this checkout.</div>`;
  }
}

function renderWidgetsTab(panel) {
  const fc = mb.filterControls;
  const fullRef = "origin/stack/cosmetic-2-commits-nav";
  const compactRef = mb.compactRefLabel ? mb.compactRefLabel(fullRef) : fullRef;
  const refChips = mb.refChipHtml
    ? [
        mb.refChipHtml("main", { kind: "local", current: true }),
        mb.refChipHtml(fullRef, { kind: "remote" }),
        mb.refChipHtml(fullRef, { displayLabel: compactRef, kind: "remote" }),
        mb.refChipHtml("v0.14.0", { kind: "tag" }),
      ].join(" ")
    : "";

  panel.innerHTML =
    `<div class="pg-card">` +
    `  <h3 class="pg-card-title">Selection Widgets (filterControls — live 0.00 px shift check)</h3>` +
    `  <div class="pg-widget-row" id="pg-demo-single"></div>` +
    `  <div class="pg-widget-row" id="pg-demo-multi"></div>` +
    `  <div class="pg-widget-row">` +
    `    <div id="pg-demo-optout"></div>` +
    `    <div id="pg-demo-toggle"></div>` +
    `    <div id="pg-demo-menu"></div>` +
    `  </div>` +
    `  <div class="pg-shift-readout" id="pg-shift-readout">Click any segment to measure total group width delta.</div>` +
    `</div>` +
    `<div class="pg-card">` +
    `  <h3 class="pg-card-title">Buttons, Icon Buttons &amp; Optical Alignment (enable Centerlines above)</h3>` +
    `  <div class="pg-widget-row">` +
    `    <button type="button" class="btn">Default Button</button>` +
    `    <button type="button" class="btn btn-primary">Primary Action</button>` +
    `    <button type="button" class="icon-btn" aria-label="Copy">${icons.copy}</button>` +
    `    <button type="button" class="icon-btn" aria-label="Settings">${icons.gear}</button>` +
    `    ${githubButtonHtml()}` +
    `    <button type="button" class="summary-toggle disclosure-toggle"><span>19 files changed</span>${icons.toggle}</button>` +
    `  </div>` +
    `</div>` +
    `<div class="pg-card">` +
    `  <h3 class="pg-card-title">Badges, Ref Chips, Notices &amp; Data Literals</h3>` +
    `  <div class="pg-widget-row">` +
    `    <span class="file-header-badge">Neutral</span>` +
    `    <span class="file-header-badge" data-tone="info">Info</span>` +
    `    <span class="file-header-badge" data-tone="warning">Warning</span>` +
    `    <span class="file-header-badge" data-tone="danger">Danger</span>` +
    `    ${refChips}` +
    `  </div>` +
    `  <div class="notice pg-notice-gap">Notice with inline <code>--app-mono</code> literal and commit <span class="git-commit-sha">c2fd743</span> beside sans prose.</div>` +
    `  <input type="search" class="field pg-field-demo" placeholder="Filter issues, paths, or commits…">` +
    `</div>` +
    `<div class="pg-card">` +
    `  <h3 class="pg-card-title">Scrollbars Across Surfaces (tune --scrollbar-width above)</h3>` +
    `  <div class="pg-scroll-grid">` +
    `    <div class="pg-scrollbox pg-scrollbox-bg">${Array.from({ length: 18 }, (_, i) => `<div>--bg row ${i + 1}: standard document and main pane surface</div>`).join("")}</div>` +
    `    <div class="pg-scrollbox pg-scrollbox-sidebar">${Array.from({ length: 18 }, (_, i) => `<div>--sidebar-bg row ${i + 1}: navigation tree and panel surface</div>`).join("")}</div>` +
    `    <div class="pg-scrollbox pg-scrollbox-code">${Array.from({ length: 18 }, (_, i) => `line ${String(i + 1).padStart(2, "0")}: const horizontalOverflowSample = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ";`).join("\n")}</div>` +
    `  </div>` +
    `</div>`;

  const readout = panel.querySelector("#pg-shift-readout");
  const wireDemo = (id, spec) => {
    const host = panel.querySelector(`#${id}`);
    if (!host) {
      return;
    }
    let current = spec.value;
    const paint = () => {
      host.innerHTML = fc.groupHtml({ ...spec, value: current });
    };
    paint();
    fc.bind(host, {
      onChange(_key, val) {
        const before = host.querySelector(".chip-group")?.getBoundingClientRect().width ?? 0;
        current = val;
        paint();
        const after = host.querySelector(".chip-group")?.getBoundingClientRect().width ?? 0;
        if (readout) {
          readout.textContent = `Last click (${spec.label}): width ${before.toFixed(2)} px → ${after.toFixed(2)} px (Δ ${(after - before).toFixed(2)} px)`;
        }
      },
    });
  };

  wireDemo("pg-demo-single", {
    key: "demo-state",
    label: "PR state",
    layout: "joined",
    select: "one",
    value: "open",
    options: [
      { value: "open", label: "Open" },
      { value: "closed", label: "Closed" },
      { value: "all", label: "All" },
    ],
  });
  wireDemo("pg-demo-multi", {
    key: "demo-types",
    label: "File types",
    layout: "wrap",
    select: "many",
    value: ["code", "docs"],
    options: [
      { value: "code", label: "Code" },
      { value: "docs", label: "Docs" },
      { value: "data", label: "Data" },
      { value: "config", label: "Config" },
    ],
  });
  wireDemo("pg-demo-optout", {
    key: "demo-nocheck",
    label: "Opt-out (showCheck: false)",
    layout: "joined",
    select: "one",
    showCheck: false,
    value: "concise",
    options: [
      { value: "full", label: "Full" },
      { value: "concise", label: "Concise" },
      { value: "source", label: "Source" },
    ],
  });

  // Standalone toggleHtml demo
  const toggleHost = panel.querySelector("#pg-demo-toggle");
  if (toggleHost) {
    let pressed = true;
    const paintToggle = () => {
      toggleHost.innerHTML = fc.toggleHtml({
        key: "demo-ignored",
        label: "Show ignored",
        pressed,
        badge: 3,
      });
    };
    paintToggle();
    fc.bind(toggleHost, {
      onChange() {
        pressed = !pressed;
        paintToggle();
      },
    });
  }

  // Multi-select menuGroupHtml demo
  const menuHost = panel.querySelector("#pg-demo-menu");
  if (menuHost) {
    let chosen = [".py", ".md"];
    let open = false;
    const paintMenu = () => {
      menuHost.innerHTML = fc.menuGroupHtml({
        key: "demo-ext",
        label: "Extensions",
        select: "many",
        menuId: "pg-demo-ext-menu",
        anyLabel: "Any type",
        value: chosen,
        open,
        options: [
          { value: ".py", label: ".py", count: 142 },
          { value: ".js", label: ".js", count: 89 },
          { value: ".md", label: ".md", count: 64 },
          { value: ".css", label: ".css", count: 18 },
        ],
      });
      if (open) {
        fc.fitOpenMenus?.(menuHost);
      }
    };
    paintMenu();
    fc.bind(menuHost, {
      onChange(_key, val) {
        chosen = Array.isArray(val) ? val : [];
        paintMenu();
      },
      onMenuToggle(_key, nextOpen) {
        open = Boolean(nextOpen);
        paintMenu();
      },
    });
  }
}

async function activateTab(tabId) {
  const buttons = document.querySelectorAll("[data-pg-tab]");
  const panels = document.querySelectorAll("[data-pg-panel]");
  for (const btn of buttons) {
    const active = btn.getAttribute("data-pg-tab") === tabId;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  }
  for (const p of panels) {
    p.hidden = p.getAttribute("data-pg-panel") !== tabId;
  }
  if (tuner) {
    tuner.state.tab = tabId;
    tuner.applyState();
  }
  if (loadedTabs.has(tabId)) {
    return;
  }
  loadedTabs.add(tabId);
  const panel = document.querySelector(`[data-pg-panel="${tabId}"]`);
  if (!panel) {
    return;
  }
  if (tabId === "overview") {
    await renderOverviewTab(panel);
  } else if (tabId === "docs") {
    await renderDocsTab(panel);
  } else if (tabId === "diffs") {
    await renderDiffsTab(panel);
  } else if (tabId === "widgets") {
    renderWidgetsTab(panel);
  }
  tuner?.measureMetrics();
}

document.getElementById("pg-tab-bar")?.addEventListener("click", (event) => {
  const btn = event.target instanceof Element ? event.target.closest("[data-pg-tab]") : null;
  const tabId = btn?.getAttribute("data-pg-tab");
  if (tabId) {
    void activateTab(tabId);
  }
});

void activateTab(tuner?.state.tab || "overview");
