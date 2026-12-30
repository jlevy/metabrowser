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
import { mountPullPage } from "/plugin-static/github/pull-page.js";
import { renderFontMatrixTab } from "./matrix.js";

const config = window.PLAYGROUND_CONFIG;
const mb = window.metabrowser;
const icons = window.MetabrowserIcons;
const viewHeader = window.MetabrowserViewHeader;
const tuner = window.PlaygroundTuner;

const loadedTabs = new Set();
let activeDiffHandle = null;
let activeOverviewHandle = null;
let activeHeaderHandle = null;
let activePullHandle = null;

function esc(value) {
  return mb.escapeHtml(String(value ?? ""));
}

function highlightCode(text, language) {
  const hljs = window.hljs;
  if (!language || language === "plain" || !hljs || typeof hljs.highlight !== "function") {
    return esc(text);
  }
  try {
    return hljs.highlight(text, { language, ignoreIllegals: true }).value;
  } catch (_err) {
    return esc(text);
  }
}

function renderColoredDiffText(text, innerLanguage = "css", lineClass = "pg-proof-diff-line") {
  return text
    .split("\n")
    .map((line) => {
      if (line.startsWith("@@")) {
        return `<span class="${lineClass}" data-kind="hunk">${esc(line)}</span>`;
      }
      if (line.startsWith("+") && !line.startsWith("+++")) {
        const body = highlightCode(line.slice(1), innerLanguage);
        return `<span class="${lineClass}" data-kind="add">+${body}</span>`;
      }
      if (line.startsWith("-") && !line.startsWith("---")) {
        const body = highlightCode(line.slice(1), innerLanguage);
        return `<span class="${lineClass}" data-kind="del">-${body}</span>`;
      }
      if (line.startsWith("$ ")) {
        return `<span class="${lineClass}"><span class="hljs-meta">$</span> ${highlightCode(line.slice(2), "bash")}</span>`;
      }
      if (/^[0-9a-f]{7}\s/.test(line)) {
        return `<span class="${lineClass}"><span class="hljs-number">${esc(line.slice(0, 7))}</span>${esc(line.slice(7))}</span>`;
      }
      return `<span class="${lineClass}">${highlightCode(line, innerLanguage)}</span>`;
    })
    .join("");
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
    `<span class="counterpart" data-view-on-github="">` +
    `<span class="chip-group counterpart-group" data-layout="joined">` +
    `<a class="chip counterpart-open" href="#overview" aria-label="View on GitHub" title="View on GitHub">` +
    `<span class="counterpart-mark" aria-hidden="true">${mark}</span></a>` +
    `<button type="button" class="chip chip-menu-trigger counterpart-more disclosure-toggle" aria-haspopup="menu" aria-expanded="false" aria-label="View on GitHub: Copy Link or Open in Browser">` +
    `<span class="chip-menu-caret" aria-hidden="true">${icons.toggle}</span></button>` +
    `</span></span>`
  );
}

async function renderOverviewTab(panel) {
  activeOverviewHandle?.dispose?.();
  activeOverviewHandle = null;
  activeHeaderHandle?.dispose?.();
  activeHeaderHandle = null;

  panel.innerHTML =
    `<div class="pg-card pg-card-header" id="pg-repo-header-host"></div>` +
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
    `    <h3 class="pg-card-title">Commit Message, Optical A/s Alignment &amp; Inline Monospace Check</h3>` +
    `    <div class="pg-caps-strip" aria-label="All-caps label scale preview">` +
    `      <span class="pg-caps-item is-active">Files</span>` +
    `      <span class="pg-caps-item">Commits</span>` +
    `      <span class="pg-caps-item">Pulls</span>` +
    `      <span class="pg-caps-item">Contents</span>` +
    `      <span class="pg-caps-item">Overview</span>` +
    `    </div>` +
    `    <div class="pg-optical-strip" aria-label="Sans, Serif, and Mono A/s baseline comparison">` +
    `      <span class="pg-optical-sample"><span class="pg-optical-tag">Sans</span><span class="pg-optical-sans">AAss Hamburge</span></span>` +
    `      <span class="pg-optical-sample"><span class="pg-optical-tag">Serif</span><span class="pg-optical-serif">AAss Hamburge</span></span>` +
    `      <span class="pg-optical-sample"><span class="pg-optical-tag">Mono</span><span class="pg-optical-mono">AAss 0123</span></span>` +
    `    </div>` +
    `    <div class="pg-numeral-strip" aria-label="Sans numeral stem, zero style, and tabular alignment comparison">` +
    `      <div class="pg-numeral-main">` +
    `        <div class="pg-numeral-stem"><span class="pg-optical-tag">0–9</span>HOno 0123456789</div>` +
    `        <div class="pg-numeral-prose">Released v2.4.0 on 2026-12-29: 1,234.56 MB, 98.7%, 04:05:09, #1284</div>` +
    `        <div class="pg-numeral-weights">` +
    `          <span class="pg-num-light">L: 0123456789</span>` +
    `          <span class="pg-num-med">M: 1,234.56 MB</span>` +
    `          <span class="pg-num-bold">B: 1,234.56 MB</span>` +
    `          <em>It: v2.4.0 (#1284)</em>` +
    `        </div>` +
    `      </div>` +
    `      <div class="pg-numeral-tnum" aria-label="Tabular column bold-shift check">` +
    `        <div>1,234.56 MB</div>` +
    `        <div class="pg-num-med">8,901.20 MB</div>` +
    `        <div class="pg-num-bold">10,135.76 MB</div>` +
    `      </div>` +
    `    </div>` +
    `    <div class="chrome-prose metabrowser-kpress-host"><article class="kpress pg-inline-prose"><div class="kpress-prose">` +
    `      <p>Commit <code class="git-commit-sha">c2fd743</code> updates <code>filter-controls.js</code> and <code>--scrollbar-width</code> so inline code aligns optically with enclosing prose (compare <code>1ex</code> ratios in the bar above).</p>` +
    `      <div class="pg-wrap-stress-head">` +
    `        <span class="pg-wrap-stress-label">Wrapped inline code in UI Sans (340px)</span>` +
    `        <span class="file-header-badge file-header-badge-compact" id="pg-wrap-gap-chrome">gap —</span>` +
    `      </div>` +
    `      <p class="pg-wrap-stress-box" id="pg-wrap-stress-chrome">Check <code>prose_line_height</code> beside <code>--label-caps-scale</code> and <code>mono_regular</code> plus <code>padding-block</code> across consecutive wrapped lines with <code>font-size-adjust</code> and <code>size-adjust</code> tokens.</p>` +
    `      <pre class="kpress-code"><code class="hljs">${highlightCode('def verify_optical_scale(prose_ex: float, mono_ex: float) -> bool:\n    return 0.90 <= (mono_ex / prose_ex) <= 1.05  # == != => -> <= >=', "python")}</code></pre>` +
    `      <p>Toggle <strong>Ligatures On</strong> to inspect <code>-&gt;</code>, <code>=&gt;</code>, <code>!==</code>, and <code>&lt;=</code> on Fira Code, JetBrains Mono, or Google Sans Code.</p>` +
    `    </div></article></div>` +
    `  </div>` +
    `</div>`;

  const headerHost = panel.querySelector("#pg-repo-header-host");
  if (headerHost instanceof HTMLElement && viewHeader?.mountFrame) {
    activeHeaderHandle = viewHeader.mountFrame(headerHost, {
      className: "folder-header",
      path: "",
      title: config.repo_name,
      iconHtml: icons.folder,
      endHtml: githubButtonHtml(),
      lineHtml:
        `<span class="file-header-badge">Repository</span>` +
        `<span class="file-header-badge" data-tone="info">Live Checkout</span>`,
      counterpart: true,
    });
  }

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
        `    <span class="git-graph-age">${esc(c.author_date?.slice(0, 10) || "")}</span>` +
        `  </div>` +
        `</div>`
      );
    });
    navBox.innerHTML =
      rows.join("") || `<p class="pg-muted-note pg-commit-row">No commits loaded.</p>`;
  }
  tuner?.measureMetrics();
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
    `  <article class="kpress pg-specimen-prose"><div class="kpress-prose">` +
    `    <h1>Heading 1 — Typography Specimen</h1>` +
    `    <h2>A2 · High — <code>mountRefMenu()</code> &amp; Variable Weight</h2>` +
    `    <h3>Heading 3 — <code>parseTokens()</code> Reading Rhythm</h3>` +
    `    <h4>Heading 4 — Dense Technical Notes (<code>--weight-medium</code>)</h4>` +
    `    <h5>Heading 5 — Bold Prose Subheading with <code>mono_bold</code></h5>` +
    `    <h6>Heading 6 — Italic Fine-Print Heading</h6>` +
    `    <p><strong>Comparing Python <code>flock</code>-free locks too?</strong> Adjacent regular prose with <code>flock</code>, <strong>bold emphasis</strong>, <em>italic prose</em>, and inline numerals (v2.4.0 · 1,234.56 MB · 98.7% · 04:05:09 · #1284) inside KPress’s real stylesheet.</p>` +
    `    <p>The quick brown fox inspects <code>--app-mono</code>, numbers <code>0123456789</code>, punctuation <code>{} [] () =&gt; !=</code>, and identifiers like <code>kpress_static_url("css/style-tokens.css")</code> to test optical balance immediately.</p>` +
    `    <div class="pg-wrap-stress-head">` +
    `      <span class="pg-wrap-stress-label">Wrapped inline code in Document Prose (toggles Serif / Sans)</span>` +
    `      <span class="file-header-badge file-header-badge-compact" id="pg-wrap-gap-doc">gap —</span>` +
    `    </div>` +
    `    <p class="pg-wrap-stress-box" id="pg-wrap-stress-doc">Wrap <code>prose_line_height</code> beside <code>--kpress-line-height-normal</code> and <code>mono_regular</code> plus <code>padding-block</code> across consecutive lines with <code>font-size-adjust</code> and <code>size-adjust</code> tokens.</p>` +
    `    <blockquote><p>Blockquote prose paired with inline <code>--kpress-host-font-serif</code> and <code>--kpress-host-font-mono</code>.</p></blockquote>` +
    `    <pre class="kpress-code"><code class="hljs">${highlightCode('// Fenced code block specimen\nconst ratio = measureEx("mono") / measureEx("prose");\nif (ratio >= 0.92 && ratio <= 1.04) return "balanced";', "javascript")}</code></pre>` +
    `  </div></article>` +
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
      void mb.kpressInitMath?.(host);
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
      onToggle(_key, nextPressed) {
        pressed = Boolean(nextPressed);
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
      onMenuPick(_key, val) {
        if (val === null) {
          chosen = [];
        } else if (chosen.includes(val)) {
          chosen = chosen.filter((item) => item !== val);
        } else {
          chosen = [...chosen, val];
        }
        paintMenu();
      },
      onMenuToggle(_key, nextOpen) {
        open = Boolean(nextOpen);
        paintMenu();
      },
    });
  }
}

const MONO_SAMPLES = {
  code: {
    label: "Python Code (syntax colored)",
    language: "python",
    text:
      `def rmsnorm(xs: list[float], eps: float = 1e-5) -> list[float]:\n` +
      `    ms = sum(x * x for x in xs) / len(xs)\n` +
      `    scale = (ms + eps) ** -0.5  # O0 vs 0, Il1|\n` +
      `    return [x * scale for x in xs]\n\n` +
      `for step in range(1_000):\n` +
      `    lr_t = 0.01 * (1 - step / 1_000)\n` +
      `    print(f"step {step + 1:4d} | loss {0.1428:.4f}")`,
  },
  diff: {
    label: "Git Diff & Terminal (colored)",
    language: "diff",
    text:
      `@@ -412,6 +412,8 @@ :root {\n` +
      `-  --mono-block-font-size: 13px;\n` +
      `+  --mono-block-font-size: var(--ui-small-font-size);\n` +
      `+  --mono-block-scale: 0.92;\n` +
      ` }\n\n` +
      `$ git log --oneline -3\n` +
      `768e82b feat(ui): neutral borders & budgeted checks\n` +
      `0d4b3e1 feat(git): icon-only author & compact ref chips`,
  },
  confusables: {
    label: "Confusables & Punctuation",
    language: "plain",
    text:
      `Il1|  IIl1||  I_l_1_|  file://localhost:8080\n` +
      `O0o   OO00oo   FL350 FL850   10.0.0.1\n` +
      `rn m  rnm  minimum  modern  memory\n` +
      `5S 8B 2Z 6G 9g q9 db pq\n` +
      `{}[]()<>  => -> <= >= != == === !==\n` +
      `.,;:'"\`  -- -_ ~= @#$%^&*+`,
  },
  ligatures: {
    label: "Programming Ligatures",
    language: "typescript",
    text:
      `// Arrows, equality, logic, pipes, and assignment\n` +
      `const check = (a: number, b: number) => a !== b && a <= b && b >= 0;\n` +
      `const flow = input |> parse ?? fallback; // -> <- => <= >= <=>\n` +
      `// Equality: == === != !== =/=   Logic: && || ?? ?. ?: ::\n` +
      `// Comments: // /* */ <!-- --> </> /> <tag/>`,
  },
};

async function renderPrTab(panel) {
  activePullHandle?.dispose?.();
  activePullHandle = null;

  panel.innerHTML =
    `<div class="pg-toolbar-strip">` +
    `  <span class="pg-font-role">Pull Request</span>` +
    `  <div class="pg-menu-slot" id="pg-pr-picker"></div>` +
    `  <span class="pg-muted-note">Rendered by production <code>mountPullPage</code> (PR commentary uses <code>.chrome-prose</code> UI Sans)</span>` +
    `</div>` +
    `<div class="content-body github-pull-host pg-pull-host" id="pg-pull-page-host"><p class="pg-muted-note" style="padding:14px">Loading pull request…</p></div>`;

  const picker = panel.querySelector("#pg-pr-picker");
  const host = panel.querySelector("#pg-pull-page-host");
  if (!(host instanceof HTMLElement)) {
    return;
  }

  let rows = [];
  try {
    const data = await fetchJson("/api/plugin/github/pulls?state=all&limit=25");
    rows = Array.isArray(data?.rows) ? data.rows : [];
  } catch (err) {
    host.innerHTML = `<div class="notice notice-error">Could not load cached pull requests: ${esc(err.message)}</div>`;
    return;
  }

  if (rows.length === 0) {
    host.innerHTML = `<div class="notice">No cached pull requests in this checkout yet.</div>`;
    return;
  }

  // Prefer a PR with rich reviews/discussion (e.g. merged PRs with multi-round reviews) as default.
  const preferred =
    rows.find((r) => [1269, 1257, 1262, 1267].includes(r.number)) || rows[0];
  let currentNum = String(preferred.number);

  const mountSelectedPull = (numStr) => {
    const num = Number(numStr);
    if (!Number.isFinite(num) || num <= 0) {
      return;
    }
    activePullHandle?.dispose?.();
    activePullHandle = null;
    host.innerHTML = "";
    host.className = "content-body github-pull-host pg-pull-host";
    try {
      activePullHandle = mountPullPage(
        host,
        {
          number: num,
          tab: "conversation",
          open: () => {},
        },
        mb,
      );
    } catch (err) {
      host.innerHTML = `<div class="notice notice-error">Could not mount PR #${num}: ${esc(err.message)}</div>`;
    }
  };

  if (picker instanceof HTMLElement) {
    tuner.mountSingleMenu(
      picker,
      {
        key: "pg-pr",
        label: "Pull request",
        menuId: "pg-menu-pr",
        options: rows.map((r) => ({
          value: String(r.number),
          label: `#${r.number} (${r.state || "open"}) — ${String(r.title || "").slice(0, 52)}`,
        })),
      },
      () => currentNum,
      (picked) => {
        currentNum = picked;
        mountSelectedPull(picked);
      },
    );
  }
  mountSelectedPull(currentNum);
}

function renderMonoCompareTab(panel) {
  const fc = mb.filterControls;
  const monoList = config.catalog.mono || [];
  const popularIds = monoList.filter((m) => m.popular).map((m) => m.id);
  let selectedIds = [...popularIds];
  let sampleKey = "code";
  let sampleText = MONO_SAMPLES[sampleKey].text;
  let cardSize = "medium";
  let normalizeMode = "advance";
  let showInlineProse = true;

  panel.innerHTML =
    `<div class="pg-card">` +
    `  <div class="pg-toolbar-strip">` +
    `    <span class="pg-font-role">Sample</span>` +
    `    <div class="pg-menu-slot" id="pg-mono-sample"></div>` +
    `    <div id="pg-mono-card-size"></div>` +
    `    <div id="pg-mono-normalize"></div>` +
    `    <div id="pg-mono-inline-toggle"></div>` +
    `    <button type="button" class="btn" id="pg-mono-popular">Popular (${popularIds.length})</button>` +
    `    <button type="button" class="btn" id="pg-mono-all">All (${monoList.length})</button>` +
    `    <button type="button" class="btn" id="pg-mono-clear">Clear</button>` +
    `  </div>` +
    `  <div class="pg-widget-row" id="pg-mono-picker"></div>` +
    `  <textarea class="pg-mono-editor" id="pg-mono-editor" spellcheck="false" aria-label="Comparison proof text"></textarea>` +
    `</div>` +
    `<div class="pg-proof-grid" id="pg-proof-grid" data-card-size="${cardSize}" data-normalize="${normalizeMode}"></div>`;

  const pickerHost = panel.querySelector("#pg-mono-picker");
  const sampleHost = panel.querySelector("#pg-mono-sample");
  const sizeHost = panel.querySelector("#pg-mono-card-size");
  const normHost = panel.querySelector("#pg-mono-normalize");
  const inlineHost = panel.querySelector("#pg-mono-inline-toggle");
  const editor = panel.querySelector("#pg-mono-editor");
  const grid = panel.querySelector("#pg-proof-grid");
  if (editor instanceof HTMLTextAreaElement) {
    editor.value = sampleText;
  }

  // Synchronized drag-to-pan across all cards so columns line up identically.
  let panX = 0;
  let panY = 0;
  let drag = null;
  const applyPan = () => {
    if (!grid) {
      return;
    }
    for (const el of grid.querySelectorAll(".pg-proof-sample")) {
      el.scrollLeft = panX;
      el.scrollTop = panY;
    }
  };
  grid?.addEventListener("pointerdown", (event) => {
    const sampleEl =
      event.target instanceof Element ? event.target.closest(".pg-proof-sample") : null;
    if (!(sampleEl instanceof HTMLElement) || event.button !== 0) {
      return;
    }
    drag = {
      id: event.pointerId,
      el: sampleEl,
      sx: event.clientX,
      sy: event.clientY,
      ox: panX,
      oy: panY,
    };
    sampleEl.setPointerCapture(event.pointerId);
    grid.classList.add("is-panning");
  });
  grid?.addEventListener("pointermove", (event) => {
    if (!drag || event.pointerId !== drag.id) {
      return;
    }
    panX = Math.max(0, drag.ox - (event.clientX - drag.sx));
    panY = Math.max(0, drag.oy - (event.clientY - drag.sy));
    applyPan();
  });
  const endPan = () => {
    if (!drag) {
      return;
    }
    if (drag.el.hasPointerCapture?.(drag.id)) {
      drag.el.releasePointerCapture(drag.id);
    }
    grid?.classList.remove("is-panning");
    drag = null;
  };
  grid?.addEventListener("pointerup", endPan);
  grid?.addEventListener("pointercancel", endPan);

  const paintPicker = () => {
    if (!pickerHost) {
      return;
    }
    pickerHost.innerHTML = fc.groupHtml({
      key: "pg-mono-faces",
      label: "Monospace faces to compare",
      layout: "wrap",
      select: "many",
      value: selectedIds,
      options: monoList.map((m) => ({
        value: m.id,
        label: m.label.replace(/\s*\([^)]*\)\s*$/, ""),
        tip: m.note,
      })),
    });
  };

  const proofFeaturesFor = (opt, isCurrent) => {
    if (isCurrent) {
      return "var(--font-mono-features, normal)";
    }
    const base =
      tuner.state.ligatures === "on"
        ? '"liga" 1, "clig" 1, "calt" 1, "dlig" 1'
        : '"liga" 0, "calt" 0';
    const extra = String(opt?.feature_settings || "").trim();
    return extra && extra !== "normal" ? `${base}, ${extra}` : base;
  };

  const paintGrid = () => {
    if (!grid) {
      return;
    }
    grid.setAttribute("data-card-size", cardSize);
    grid.setAttribute("data-normalize", normalizeMode);
    const chosen = monoList.filter((m) => selectedIds.includes(m.id));
    if (chosen.length === 0) {
      grid.innerHTML = `<div class="notice">Select one or more monospace fonts above to compare side by side.</div>`;
      return;
    }
    for (const opt of chosen) {
      void tuner.loadOptionFont(opt);
    }
    const sampleLang = MONO_SAMPLES[sampleKey]?.language || "plain";
    const renderedSample =
      sampleLang === "diff"
        ? renderColoredDiffText(sampleText, "css")
        : highlightCode(sampleText, sampleLang);
    grid.innerHTML = chosen
      .map((opt) => {
        const adv = opt.metrics?.advance;
        const xh = opt.metrics?.xHeight;
        const advScale = adv ? (0.6 / adv).toFixed(4) : "1";
        const xhScale = xh ? (0.52 / xh).toFixed(4) : "1";
        const metricsText = opt.metrics
          ? `adv ${opt.metrics.advance.toFixed(2)} · cap ${opt.metrics.cap.toFixed(2)} · xH ${opt.metrics.xHeight.toFixed(2)}`
          : "system metrics";
        const weightBadge = tuner.describeFontWeights ? tuner.describeFontWeights(opt) : "";
        const isCurrent = tuner.state.mono === opt.id;
        const inlineHtml = showInlineProse
          ? `<div class="pg-proof-prose-inline">In prose: inspect <code>filter-controls.js</code>, <strong><code>--app-mono</code></strong>, and <code>0O Il1| =&gt; !=</code> beside running text.</div>`
          : "";
        const stretchStyle = opt.stretch ? `;--pg-proof-stretch:${esc(opt.stretch)}` : "";
        const fvsStyle = opt.variation ? `;--pg-proof-fvs:${esc(opt.variation)}` : "";
        const featuresStyle = `;--pg-proof-features:${esc(proofFeaturesFor(opt, isCurrent))}`;
        return (
          `<section class="pg-proof-card" data-pg-card-id="${esc(opt.id)}" data-active-mono="${isCurrent}" style="--pg-proof-font:${esc(opt.stack)};--pg-proof-advance-scale:${advScale};--pg-proof-xheight-scale:${xhScale}${stretchStyle}${fvsStyle}${featuresStyle}">` +
          `  <div class="pg-proof-head">` +
          `    <div>` +
          `      <span class="pg-proof-title">${esc(opt.label)}</span> ` +
          `      <span class="file-header-badge file-header-badge-compact" data-pg-card-weight="${esc(opt.id)}">${esc(weightBadge)}</span> ` +
          `      <span class="pg-proof-meta">${esc(metricsText)}</span>` +
          `    </div>` +
          `    <button type="button" class="btn" data-pg-apply-mono="${esc(opt.id)}">${isCurrent ? "Active Mono" : "Use in Playground"}</button>` +
          `  </div>` +
          `  <pre class="pg-proof-sample hljs">${renderedSample}</pre>` +
          `  ${inlineHtml}` +
          `</section>`
        );
      })
      .join("");
    applyPan();
  };

  paintPicker();
  if (pickerHost) {
    fc.bind(pickerHost, {
      onChange(_key, val) {
        if (typeof val !== "string") {
          return;
        }
        selectedIds = selectedIds.includes(val)
          ? selectedIds.filter((id) => id !== val)
          : [...selectedIds, val];
        paintPicker();
        paintGrid();
      },
    });
  }

  if (sampleHost instanceof HTMLElement) {
    tuner.mountSingleMenu(
      sampleHost,
      {
        key: "pg-mono-sample",
        label: "Sample",
        menuId: "pg-menu-mono-sample",
        options: Object.entries(MONO_SAMPLES).map(([id, spec]) => ({
          value: id,
          label: spec.label,
        })),
      },
      () => sampleKey,
      (picked) => {
        sampleKey = picked;
        sampleText = MONO_SAMPLES[picked]?.text || "";
        if (editor instanceof HTMLTextAreaElement) {
          editor.value = sampleText;
        }
        paintGrid();
      },
    );
  }

  if (sizeHost) {
    const paintSize = () => {
      sizeHost.innerHTML = fc.groupHtml({
        key: "pg-card-size",
        label: "Card size",
        layout: "joined",
        select: "one",
        value: cardSize,
        options: [
          { value: "large", label: "Large" },
          { value: "medium", label: "Medium" },
          { value: "small", label: "Small" },
        ],
      });
    };
    paintSize();
    fc.bind(sizeHost, {
      onChange(_key, val) {
        if (typeof val === "string") {
          cardSize = val;
          paintSize();
          paintGrid();
        }
      },
    });
  }

  if (normHost) {
    const paintNorm = () => {
      normHost.innerHTML = fc.groupHtml({
        key: "pg-norm",
        label: "Metric normalization",
        layout: "joined",
        select: "one",
        value: normalizeMode,
        options: [
          { value: "advance", label: "Norm Width (0.60)" },
          { value: "xheight", label: "Norm x-Height" },
          { value: "off", label: "Raw px" },
        ],
      });
    };
    paintNorm();
    fc.bind(normHost, {
      onChange(_key, val) {
        if (typeof val === "string") {
          normalizeMode = val;
          paintNorm();
          paintGrid();
        }
      },
    });
  }

  if (inlineHost) {
    const paintInline = () => {
      inlineHost.innerHTML = fc.toggleHtml({
        key: "pg-inline-prose",
        label: "Inline prose strip",
        pressed: showInlineProse,
      });
    };
    paintInline();
    fc.bind(inlineHost, {
      onToggle(_key, pressed) {
        showInlineProse = Boolean(pressed);
        paintInline();
        paintGrid();
      },
    });
  }

  panel.querySelector("#pg-mono-popular")?.addEventListener("click", () => {
    selectedIds = [...popularIds];
    paintPicker();
    paintGrid();
  });
  panel.querySelector("#pg-mono-all")?.addEventListener("click", () => {
    selectedIds = monoList.map((m) => m.id);
    paintPicker();
    paintGrid();
  });
  panel.querySelector("#pg-mono-clear")?.addEventListener("click", () => {
    selectedIds = [];
    paintPicker();
    paintGrid();
  });
  editor?.addEventListener("input", () => {
    if (editor instanceof HTMLTextAreaElement) {
      sampleText = editor.value;
      paintGrid();
    }
  });
  const syncProofCards = () => {
    if (!grid) {
      return;
    }
    for (const card of grid.querySelectorAll(".pg-proof-card[data-pg-card-id]")) {
      if (!(card instanceof HTMLElement)) {
        continue;
      }
      const id = card.getAttribute("data-pg-card-id");
      if (!id) {
        continue;
      }
      const opt = monoList.find((m) => m.id === id);
      const isCurrent = tuner.state.mono === id;
      card.setAttribute("data-active-mono", String(isCurrent));
      if (opt) {
        card.style.setProperty("--pg-proof-features", proofFeaturesFor(opt, isCurrent));
      }
      const btn = card.querySelector("[data-pg-apply-mono]");
      if (btn) {
        btn.textContent = isCurrent ? "Active Mono" : "Use in Playground";
      }
      const badgeEl = card.querySelector("[data-pg-card-weight]");
      if (badgeEl && opt && tuner.describeFontWeights) {
        badgeEl.textContent = tuner.describeFontWeights(opt);
      }
    }
  };

  grid?.addEventListener("click", (event) => {
    const btn =
      event.target instanceof Element ? event.target.closest("[data-pg-apply-mono]") : null;
    const monoId = btn?.getAttribute("data-pg-apply-mono");
    if (!monoId) {
      return;
    }
    if (tuner.setFont) {
      tuner.setFont("mono", monoId);
    } else {
      tuner.state.mono = monoId;
      tuner.syncDrawerInputs();
      tuner.applyState();
    }
  });
  window.addEventListener("playground:state", syncProofCards);

  paintGrid();
}

const VALID_TABS = new Set(["overview", "docs", "diffs", "pr", "mono", "matrix", "widgets"]);

async function activateTab(rawTabId) {
  const tabId = VALID_TABS.has(rawTabId) ? rawTabId : "overview";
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
  } else if (tabId === "pr") {
    await renderPrTab(panel);
  } else if (tabId === "mono") {
    renderMonoCompareTab(panel);
  } else if (tabId === "matrix") {
    renderFontMatrixTab(panel, { config, mb, tuner });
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
