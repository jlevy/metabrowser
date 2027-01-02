// Production CSS optical-alignment and immediate-bug checks for badges, chips, inline
// badge icons, and bordered card/bar headers across both font sets (Clean / System) and
// both themes (light / dark).
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { launchChrome } from "./chrome-session.mjs";

const repo = path.resolve(fileURLToPath(new URL("../../", import.meta.url)));
const kpress = process.argv[2];
assert(
  kpress && fs.existsSync(path.join(kpress, "css/style-tokens.css")),
  "KPress production assets supplied",
);

const CIRCLE_X = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/></svg>`;
const CIRCLE_CHECK = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>`;
const CHECK_CHECK = `<svg viewBox="0 -0.25 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 7 17l-5-5"/><path d="m22 10-7.5 7.5L13 16"/></svg>`;
const GITHUB_MARK = `<svg viewBox="-1.5 -1.75 19 19" fill="currentColor"><path d="M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656"/></svg>`;
const CHEVRON = `<svg class="toggle-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"/></svg>`;
const SERIF_MARK = `<svg viewBox="0 0.5 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 20 12 5l5 15"/><path d="M8.7 15h6.6"/><path d="M5 20h4"/><path d="M15 20h4"/><path d="M10.5 5h3"/></svg>`;
const DOC_MARK = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"/><path d="M14 2v5a1 1 0 0 0 1 1h5"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/></svg>`;
const AVATAR = `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="currentColor"/></svg>`;

const HTML = `<!doctype html>
<html data-theme="light">
<head>
<meta charset="utf-8">
<link rel="stylesheet" href="/kpress/css/style-tokens.css">
<link rel="stylesheet" href="/src/metabrowser/static/styles.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/github/styles.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/diff/styles.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/folder/pulse.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/folder/contributors.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/event_log/styles.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/table/styles.css">
<style>
  body { display: block; overflow: auto; padding: 24px; background: var(--bg); color: var(--text); font-family: var(--font-sans); }
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 12px; }
  .card { width: 600px; margin-bottom: 12px; }
</style>
</head>
<body>
  <div class="row" id="badges">
    <span class="file-header-badge badge-completed" id="fh-title">Running</span>
    <span class="file-header-badge badge-pending" id="fh-upper">LIVE</span>
    <span class="file-header-badge badge-running" id="fh-lower">running</span>
    <span class="file-header-badge github-pull-badge" id="pr-open" data-state="open">Open</span>
    <span class="file-header-badge github-pull-badge" id="pr-upper" data-state="merged">MERGED</span>
    <span class="file-header-badge github-pull-badge" id="pr-lower" data-state="closed">closed</span>
    <span class="file-header-badge github-pull-badge github-pull-tone" id="pr-fail" data-tone="danger"><span class="github-pull-badge-glyph">${CIRCLE_X}</span>Checks failing</span>
    <span class="file-header-badge github-pull-badge github-pull-tone" id="pr-ok" data-tone="success"><span class="github-pull-badge-glyph">${CIRCLE_CHECK}</span>Success</span>
    <span class="file-header-badge github-pull-badge github-pull-tone" id="pr-met" data-tone="success"><span class="github-pull-badge-glyph">${CHECK_CHECK}</span>Met</span>
    <span class="github-pull-label" id="lbl-lower">bug</span>
    <span class="github-pull-label" id="lbl-title">Feature</span>
    <span class="github-pull-required" id="req">Required</span>
    <span class="view-header-topic" id="topic">design-system</span>
    <span class="file-header-badge badge-live" id="bg-live">Live</span>
    <span class="table-stored-mark" id="stored-mark">text</span>
    <span class="table-chip" id="table-chip"><span class="table-chip-label">A very long filter label that truncates cleanly</span><a class="table-chip-remove" id="chip-remove" href="#clear">×</a></span>
    <span class="tree-container-badge" id="vt-badge">VT</span>
  </div>

  <section class="page-card github-pull-card card">
    <div class="github-pull-card-head" id="card-head-lower"><span class="actor-identity github-pull-identity"><span class="actor-avatar">${AVATAR}</span><strong class="actor-name github-pull-author">octocat</strong></span> opened <time class="github-pull-age">5h ago</time></div>
  </section>
  <section class="page-card github-pull-card card">
    <div class="github-pull-card-head" id="card-head-badge"><span class="actor-identity github-pull-identity"><span class="actor-avatar">${AVATAR}</span><strong class="actor-name github-pull-author">Alice</strong></span> reviewed <time class="github-pull-age">5h ago</time> <span class="file-header-badge github-pull-badge" data-state="APPROVED">Approved</span></div>
  </section>
  <section class="page-card github-pull-card card">
    <div class="github-pull-card-head github-pull-guide-card-head inline-text-row" id="guide-head"><span class="file-header-badge github-pull-badge">Guided Review</span><span>Step 1 of 2</span></div>
  </section>
  <div class="metabrowser-diff-host card">
    <div class="diff-file-bar" id="diff-bar"><span class="diff-file-lead"><span class="diff-file-toggle"><span class="diff-file-kind">M</span><span class="diff-file-path">src/my_app_gpy.js</span></span><span class="diff-file-facts"><span class="diff-stat-add">+1</span><span class="diff-stat-del">-2</span></span></span><button class="diff-file-view">View file</button></div>
    <div class="diff-hunk diff-hunk-unified" id="diff-gutter-4">
      <div class="diff-line diff-line-add"><span class="diff-line-number" id="dnum-3">615</span><span class="diff-line-number" id="dnum-3-col2">615</span><span class="diff-line-marker">+</span><span class="diff-line-text">three digits</span></div>
      <div class="diff-line diff-line-del"><span class="diff-line-number" id="dnum-4">9909</span><span class="diff-line-number" id="dnum-4-col2">9909</span><span class="diff-line-marker">-</span><span class="diff-line-text">four digits</span></div>
    </div>
    <div class="diff-hunk diff-hunk-unified" id="diff-gutter-5" style="--diff-line-number-digits: 5;">
      <div class="diff-line diff-line-del"><span class="diff-line-number" id="dnum-5">10480</span><span class="diff-line-number" id="dnum-5-col2">10578</span><span class="diff-line-marker">-</span><span class="diff-line-text">five digits</span></div>
    </div>
    <div class="diff-hunk diff-hunk-split" id="diff-gutter-split" style="--diff-line-number-digits: 5;">
      <div class="diff-split-row">
        <div class="diff-split-side diff-split-old diff-line-del"><span class="diff-line-number" id="dnum-split-4-old">9909</span><span class="diff-line-marker">-</span><span class="diff-line-text">split old</span></div>
        <div class="diff-split-side diff-split-new diff-line-add"><span class="diff-line-number" id="dnum-split-5-new">10480</span><span class="diff-line-marker">+</span><span class="diff-line-text">split new</span></div>
      </div>
    </div>
    <div class="diff-hunk diff-hunk-current" id="diff-gutter-current" style="--diff-line-number-digits: 5;">
      <div class="diff-line diff-line-add"><span class="diff-line-number" id="dnum-cur-5">10578</span><span class="diff-line-marker">+</span><span class="diff-line-text">current five digits</span></div>
    </div>
  </div>

  <div class="event-log-row-head" style="width: 800px"><span class="event-log-chevron"></span><span class="file-header-badge event-log-kind" id="ev-kind">span</span></div>
  <div class="folder-contributors-login-wrap" id="bot-wrap"><span class="folder-contributors-login">@bot</span><span class="file-header-badge folder-contributors-badge" id="bg-contrib">Bot</span></div>

  <div class="row" id="fills">
    <span class="file-header-badge view-header-standing-badge-muted" id="bg-standing-muted">Archived</span>
    <span class="file-header-badge view-header-standing-badge-warning" id="bg-standing-warn">Shallow</span>
    <span class="file-header-badge folder-contributors-shallow-badge" id="bg-contrib-shallow">Shallow</span>
    <span class="file-header-badge repo-pulse-shallow-badge" id="bg-pulse-shallow">Shallow</span>
  </div>

  <div class="row" style="align-items: baseline;">
    <span id="tally-label">Ref</span>
    <span class="github-pull-stack-tally" id="tally"><span class="file-header-badge github-pull-badge" data-state="open">2 Open</span></span>
    <span class="github-pull-wide-labels" id="wide-labels"><span class="github-pull-label github-pull-label-compact" id="lbl-compact">bug</span></span>
    <span style="font-family: var(--font-mono); line-height: 2.2;"><span class="file-header-badge" id="mono-parent">Mono</span></span>
  </div>
  <div class="row" id="tiers">
    <span class="file-header-badge file-header-badge-compact badge-running" id="fh-compact">New</span>
    <span class="git-ref git-ref-local" id="ref-compact"><span class="git-ref-label">main</span></span>
    <span class="git-ref git-ref-local git-ref-standard" id="ref-standard"><span class="git-ref-label">main</span></span>
    <span class="git-ref git-ref-local" id="ref-compact-desc"><span class="git-ref-label">fix/buggy_pipe</span></span>
    <span class="git-ref git-ref-local git-ref-standard" id="ref-standard-desc"><span class="git-ref-label">fix/buggy_pipe</span></span>
    <details class="github-pull-stack-disclosure"><summary class="btn github-pull-stack-trigger disclosure-toggle" id="stack-trigger"><span class="github-pull-stack-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2 2 7l10 5 10-5-10-5z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/></svg></span><span class="github-pull-stack-position">12/12</span></summary></details>
    <span class="chip-group counterpart-group" id="cp-group"><a class="chip counterpart-open" id="cp-open" href="#gh"><span class="counterpart-mark">${GITHUB_MARK}</span></a><button type="button" class="chip chip-menu-trigger counterpart-more disclosure-toggle" id="cp-more" aria-label="More"><span class="chip-menu-caret">${CHEVRON}</span></button></span>
    <button type="button" class="btn table-live-pill" id="live-pill">Live</button>
    <a href="#checks" id="clickable-checks-link"><span class="file-header-badge github-pull-badge github-pull-tone" id="clickable-checks-badge" data-tone="danger">Checks failing</span></a>
    <a href="#row" class="table-ref" id="ctrl-table-ref">orders/42</a>
  </div>
  <div class="row" id="controls-optical">
    <button type="button" class="btn" id="ctrl-btn">Refresh</button>
    <div class="tab-bar" role="tablist"><button type="button" class="tab-btn active" id="ctrl-tab-btn">Overview</button><a class="tab-btn" id="ctrl-tab-link" href="#src">Source</a></div>
    <button type="button" class="menu-seg" id="ctrl-seg-serif" aria-label="Serif">${SERIF_MARK}</button>
    <button type="button" class="menu-item" id="ctrl-menu-item" style="width: auto;"><span class="menu-item-icon">${DOC_MARK}</span><span class="menu-item-label">Copy Link</span></button>
    <button type="button" class="summary-toggle" id="ctrl-sum-toggle" style="display: inline-flex; align-items: center; gap: 6px;"><span>8 files changed</span><span class="summary-toggle-chevron">${CHEVRON}</span></button>
    <button type="button" class="section-disclosure-trigger" id="ctrl-sec-disc">Details</button>
    <button type="button" class="fold-expander" id="ctrl-fold" style="width: 240px;"><span>Show 12 lines</span></button>
    <kbd class="kbd" id="ctrl-kbd">Enter</kbd>
    <button type="button" class="btn event-log-show" id="ctrl-ev-show">Show in timeline</button>
  </div>
  <div id="wrapped-buttons" style="width: 280px;">
    <button type="button" class="btn" id="ctrl-btn-wrap" style="max-width: 180px;">Retry loading this pull request comparison</button>
    <button type="button" class="btn" id="ctrl-btn-wrap-tall" style="max-width: 120px;">Retry loading this very long pull request comparison banner</button>
    <div class="github-pull-guide-pager" id="guide-pager-wrap">
      <button type="button" class="btn github-pull-guide-pager-previous" id="guide-prev-wrap">${CHEVRON}<span class="github-pull-guide-arrow-label">Step 1: Key decision: self-centered SVG viewBoxes and catalog alignment gate</span></button>
      <button type="button" class="btn github-pull-guide-pager-next" id="guide-next-wrap"><span class="github-pull-guide-arrow-label">Step 3: Changes: plugin alignment and issue-page.js header row fix</span>${CHEVRON}</button>
    </div>
  </div>
  <div class="menu git-ref-menu" id="ref-menu-sample" style="position: static;">
    <div class="menu-link-url git-ref-menu-header"><div class="git-ref-menu-kind">Local branch</div><div class="git-ref-menu-name">codex/treemap-first-paint-geometry</div></div>
  </div>
  <ul class="github-pull-checks" id="checks-grid">
    <li><span class="file-header-badge github-pull-badge github-pull-tone" data-tone="success">Success</span><span class="github-pull-check-said" id="check-said-1"><span>lint</span></span></li>
    <li><span class="file-header-badge github-pull-badge github-pull-tone" data-tone="danger">Checks failing</span><span class="github-pull-check-said" id="check-said-2"><span>chrome</span></span></li>
  </ul>
  <div style="color: var(--text); font-weight: 700;">
    <span class="github-pull-age age-min" id="rel-age"><span data-age-value>45m</span> ago</span>
    <span id="rel-age-color-probe" style="color: var(--file-age-min);"></span>
    <span id="rel-age-affix-probe" style="color: var(--muted);"></span>
  </div>
  <div class="row" id="segmented-controls">
    <span class="chip-group" id="seg-joined-first" data-select="one" data-layout="joined" role="radiogroup" aria-label="Pull state first">
      <button type="button" class="chip" role="radio" aria-checked="true">Open</button>
      <button type="button" class="chip" role="radio" aria-checked="false">Closed</button>
      <button type="button" class="chip" role="radio" aria-checked="false">All</button>
    </span>
    <span class="chip-group" id="seg-joined-mid" data-select="one" data-layout="joined" role="radiogroup" aria-label="Pull state mid">
      <button type="button" class="chip" role="radio" aria-checked="false">Open</button>
      <button type="button" class="chip" role="radio" aria-checked="true">Closed</button>
      <button type="button" class="chip" role="radio" aria-checked="false">All</button>
    </span>
    <span class="chip-group" id="seg-joined-last" data-select="one" data-layout="joined" role="radiogroup" aria-label="Pull state last">
      <button type="button" class="chip" role="radio" aria-checked="false">Open</button>
      <button type="button" class="chip" role="radio" aria-checked="false">Closed</button>
      <button type="button" class="chip" role="radio" aria-checked="true">All</button>
    </span>
    <span class="chip-group" id="seg-two-first" data-select="one" data-layout="joined" role="radiogroup" aria-label="Diff layout split">
      <button type="button" class="chip" role="radio" aria-checked="true">Split</button>
      <button type="button" class="chip" role="radio" aria-checked="false">Unified</button>
    </span>
    <span class="chip-group" id="seg-two-second" data-select="one" data-layout="joined" role="radiogroup" aria-label="Diff layout unified">
      <button type="button" class="chip" role="radio" aria-checked="false">Split</button>
      <button type="button" class="chip" role="radio" aria-checked="true">Unified</button>
    </span>
    <span class="chip-group" id="seg-joined-implicit" data-select="one" role="radiogroup" aria-label="Implicit joined">
      <button type="button" class="chip" role="radio" aria-checked="true">Files</button>
      <button type="button" class="chip" role="radio" aria-checked="false">Bytes</button>
    </span>
    <span class="chip-group" id="seg-wrap-layout" data-select="one" data-layout="wrap" role="radiogroup" aria-label="Wrapped layout">
      <button type="button" class="chip" role="radio" aria-checked="true">Open</button>
      <button type="button" class="chip" role="radio" aria-checked="false">Closed</button>
      <button type="button" class="chip" role="radio" aria-checked="false">All</button>
    </span>
    <span class="chip-group" id="seg-wrap-fit" data-select="one" data-layout="joined" data-fit="wrap" role="radiogroup" aria-label="Wrapped fit">
      <button type="button" class="chip" role="radio" aria-checked="false">Open</button>
      <button type="button" class="chip" role="radio" aria-checked="true">Closed</button>
      <button type="button" class="chip" role="radio" aria-checked="false">All</button>
    </span>
    <span class="chip-group" id="seg-disabled-left" data-select="one" data-layout="joined" role="radiogroup" aria-label="Rendered unavailable">
      <button type="button" class="chip" role="radio" aria-checked="false" aria-disabled="true">Rendered</button>
      <button type="button" class="chip" role="radio" aria-checked="true">Source</button>
    </span>
    <span class="chip-group" id="seg-disabled-both" data-select="one" data-layout="joined" role="radiogroup" aria-label="Layout disabled">
      <button type="button" class="chip" role="radio" aria-checked="true" aria-disabled="true">Split</button>
      <button type="button" class="chip" role="radio" aria-checked="false" aria-disabled="true">Unified</button>
    </span>
    <span class="chip-group" id="seg-disabled-right" data-select="one" data-layout="joined" role="radiogroup" aria-label="Right disabled">
      <button type="button" class="chip" role="radio" aria-checked="true">Rendered</button>
      <button type="button" class="chip" role="radio" aria-checked="false" aria-disabled="true">Source</button>
    </span>
    <span class="chip-group" id="seg-many" data-select="many" data-layout="wrap" role="group" aria-label="Event kinds">
      <button type="button" class="chip" aria-pressed="true">Tool call</button>
      <button type="button" class="chip" aria-pressed="false">Thinking</button>
      <button type="button" class="chip" aria-pressed="false">Result</button>
    </span>
    <button type="button" class="chip chip-toggle" id="seg-toggle-off" aria-pressed="false">Work offline</button>
    <button type="button" class="chip chip-toggle" id="seg-toggle-on" aria-pressed="true">Work offline</button>
    <span class="chip-group" id="seg-check-off" data-select="one" data-layout="joined" data-check="off" role="radiogroup" aria-label="Check disabled group">
      <button type="button" class="chip" role="radio" aria-checked="true">API</button>
      <button type="button" class="chip" role="radio" aria-checked="false">Local</button>
    </span>
    <button type="button" class="chip chip-toggle" id="seg-toggle-check-off" data-check="off" aria-pressed="true">Custom</button>
    <span class="chip-menu" aria-expanded="false">
      <button type="button" class="chip chip-menu-trigger disclosure-toggle" id="seg-menu-trigger" data-active="true">Past week<span class="chip-menu-caret">${CHEVRON}</span></button>
    </span>
    <button type="button" class="chip-clear" id="seg-chip-clear">Clear all</button>
  </div>
  <div class="row" id="menu-selection-probes">
    <div class="menu chip-menu-panel" id="seg-menu-panel" style="display: flex; position: static;">
      <button type="button" class="menu-item chip-menu-item" id="seg-menu-item-on" role="menuitemradio" aria-checked="true"><span class="chip-menu-check" aria-hidden="true">✓</span><span class="menu-item-label">Past week</span></button>
      <button type="button" class="menu-item chip-menu-item" id="seg-menu-item-off" role="menuitemradio" aria-checked="false"><span class="chip-menu-check" aria-hidden="true"></span><span class="menu-item-label">Documentation</span></button>
      <button type="button" class="menu-item chip-menu-item" id="seg-menu-item-counted" role="menuitemradio" aria-checked="false"><span class="chip-menu-check" aria-hidden="true"></span><span class="menu-item-icon">${CIRCLE_CHECK}</span><span class="menu-item-label">Open</span><span class="chip-menu-count">42</span></button>
    </div>
    <div class="menu-chooser" id="seg-menu-chooser" style="width: 120px;">
      <button type="button" class="menu-seg" id="seg-menu-seg-on" role="menuitemradio" aria-checked="true">${CIRCLE_CHECK}</button>
      <button type="button" class="menu-seg" id="seg-menu-seg-off" role="menuitemradio" aria-checked="false">${CIRCLE_X}</button>
    </div>
  </div>
</body>
</html>`;

const TYPES = {
  ".css": "text/css",
  ".woff2": "font/woff2",
  ".js": "text/javascript",
};

const missingAssets = [];
const server = http.createServer((req, res) => {
  const urlPath = (req.url ?? "/").split("?")[0];
  if (urlPath === "/") {
    res.setHeader("Content-Type", "text/html; charset=utf-8");
    res.end(HTML);
    return;
  }
  if (urlPath === "/favicon.ico") {
    res.writeHead(204).end();
    return;
  }
  const base = urlPath.startsWith("/kpress/") ? kpress : repo;
  const rel = decodeURIComponent(urlPath.replace(/^\/kpress\//, ""));
  const file = path.join(base, rel.replace(/^\/+/, ""));
  if (!file.startsWith(`${base}${path.sep}`)) {
    res.writeHead(403).end();
    return;
  }
  try {
    res.setHeader("Content-Type", TYPES[path.extname(file)] ?? "application/octet-stream");
    res.end(fs.readFileSync(file));
  } catch {
    missingAssets.push(urlPath);
    res.writeHead(404).end();
  }
});

const PROBE = `(() => {
  const probe = (el) => {
    const m = document.createElement("span");
    m.style.cssText = "display:inline-block;vertical-align:baseline;width:1cap;height:1ex;margin-inline-end:-1cap;";
    el.append(m);
    const mr = m.getBoundingClientRect();
    m.remove();
    return { base: mr.bottom, cap: mr.width, ex: mr.height };
  };
  const svgInkMid = (svg) => {
    const b = svg.getBBox();
    const vb = svg.viewBox.baseVal;
    const r = svg.getBoundingClientRect();
    const tf = getComputedStyle(svg).transform;
    if (tf && tf !== "none") {
      const m = new DOMMatrix(tf);
      const cx = b.x + b.width / 2 - (vb.x + vb.width / 2);
      const cy = b.y + b.height / 2 - (vb.y + vb.height / 2);
      const rcy = m.b * cx + m.d * cy;
      return r.top + r.height / 2 + rcy * (r.height / vb.height);
    }
    return r.top + (b.y + b.height / 2 - vb.y) * (r.height / vb.height);
  };
  const boxMetrics = (id, textSel = null) => {
    const box = document.getElementById(id);
    const br = box.getBoundingClientRect();
    const cs = getComputedStyle(box);
    const innerTop = br.top + parseFloat(cs.borderTopWidth);
    const innerBottom = br.bottom - parseFloat(cs.borderBottomWidth);
    const innerMid = (innerTop + innerBottom) / 2;
    const p = textSel === false ? null : probe(textSel ? box.querySelector(textSel) : box);
    const capMid = p ? p.base - p.cap / 2 : null;
    const exMid = p ? p.base - p.ex / 2 : null;
    const svg = box.querySelector("svg");
    let svgInfo = null;
    if (svg) {
      const sr = svg.getBoundingClientRect();
      const smid = svgInkMid(svg);
      svgInfo = {
        midFromInner: +(smid - innerMid).toFixed(2),
        midFromCap: capMid !== null ? +(smid - capMid).toFixed(2) : null,
        midFromEx: exMid !== null ? +(smid - exMid).toFixed(2) : null,
        botFromBase: p ? +(sr.bottom - p.base).toFixed(2) : null,
      };
    }
    return {
      id,
      outerH: +br.height.toFixed(2),
      outerW: +br.width.toFixed(2),
      fontSize: cs.fontSize,
      fontFamily: cs.fontFamily,
      lineHeight: cs.lineHeight,
      cap: p ? +p.cap.toFixed(2) : null,
      ex: p ? +p.ex.toFixed(2) : null,
      exMidErr: exMid !== null ? +(exMid - innerMid).toFixed(2) : null,
      capMidErr: capMid !== null ? +(capMid - innerMid).toFixed(2) : null,
      svg: svgInfo,
    };
  };
  const baselineDelta = (containerId, selA, selB) => {
    const box = document.getElementById(containerId);
    const a = probe(box.querySelector(selA));
    const b = probe(box.querySelector(selB));
    return +(b.base - a.base).toFixed(2);
  };
  const botWrap = document.getElementById("bot-wrap");
  const bodyBg = getComputedStyle(document.body).backgroundColor;
  const fillIds = ["bg-contrib", "bg-standing-muted", "bg-standing-warn", "bg-contrib-shallow", "bg-pulse-shallow"];
  const fills = fillIds.map((id) => ({
    id,
    bg: getComputedStyle(document.getElementById(id)).backgroundColor,
    differs: getComputedStyle(document.getElementById(id)).backgroundColor !== bodyBg,
  }));
  return {
    badges: [
      "fh-title", "fh-upper", "fh-lower",
      "pr-open", "pr-upper", "pr-lower",
      "pr-fail", "pr-ok", "pr-met",
      "lbl-lower", "lbl-title", "lbl-compact", "req", "topic",
    ].map((id) => boxMetrics(id)),
    labelDescender: (() => {
      const measure = (id) => {
        const el = document.getElementById(id);
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        const p = probe(el);
        const ctx = document.createElement("canvas").getContext("2d");
        ctx.font = cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily;
        const descent = ctx.measureText(el.textContent).actualBoundingBoxDescent;
        const innerBottom = r.bottom - parseFloat(cs.borderBottomWidth);
        return {
          clearance: +(innerBottom - p.base).toFixed(2),
          descent: +descent.toFixed(2),
        };
      };
      return {
        standard: measure("lbl-lower"),
        compact: measure("lbl-compact"),
      };
    })(),
    controls: {
      btn: boxMetrics("ctrl-btn"),
      chipJoined: boxMetrics("seg-joined-first", ":scope > .chip"),
      chipMenu: boxMetrics("seg-menu-trigger"),
      tabBtn: boxMetrics("ctrl-tab-btn"),
      tabLink: boxMetrics("ctrl-tab-link"),
      segSerif: boxMetrics("ctrl-seg-serif", false),
      menuItem: boxMetrics("ctrl-menu-item", ".menu-item-label"),
      sumToggle: boxMetrics("ctrl-sum-toggle", "span"),
      secDisc: boxMetrics("ctrl-sec-disc"),
      fold: boxMetrics("ctrl-fold", "span"),
      kbd: boxMetrics("ctrl-kbd"),
      tableRef: boxMetrics("ctrl-table-ref"),
      livePill: boxMetrics("live-pill"),
      evShow: boxMetrics("ctrl-ev-show"),
      cpOpen: boxMetrics("cp-open", false),
      cpMore: boxMetrics("cp-more", false),
      vtBadge: boxMetrics("vt-badge"),
    },
    headers: {
      cardLower: boxMetrics("card-head-lower", ".actor-name"),
      cardLowerBaseDelta: baselineDelta("card-head-lower", ".actor-name", ".github-pull-age"),
      cardBadge: boxMetrics("card-head-badge", ".actor-name"),
      cardBadgeBaseDelta: baselineDelta("card-head-badge", ".actor-name", ".github-pull-badge"),
      guideHead: boxMetrics("guide-head", ".github-pull-badge"),
      guideHeadBadgeMarginStart: getComputedStyle(
        document.querySelector("#guide-head > .github-pull-badge"),
      ).marginInlineStart,
      guideHeadBaseDelta: baselineDelta("guide-head", ".github-pull-badge", "span:last-child"),
      diffBar: boxMetrics("diff-bar", ".diff-file-path"),
      diffBarKindDelta: baselineDelta("diff-bar", ".diff-file-path", ".diff-file-kind"),
      diffBarViewDelta: baselineDelta("diff-bar", ".diff-file-path", ".diff-file-view"),
    },
    evKindWidth: +document.getElementById("ev-kind").getBoundingClientRect().width.toFixed(2),
    botGap: +(botWrap.children[1].getBoundingClientRect().left - botWrap.children[0].getBoundingClientRect().right).toFixed(2),
    fills,
    tallyBaselineDelta: (() => {
      const a = probe(document.getElementById("tally-label"));
      const b = probe(document.querySelector("#tally .github-pull-badge"));
      return +(b.base - a.base).toFixed(2);
    })(),
    wideLabelsBaselineDelta: (() => {
      const a = probe(document.getElementById("tally-label"));
      const b = probe(document.querySelector("#wide-labels .github-pull-label"));
      return +(b.base - a.base).toFixed(2);
    })(),
    storedMark: boxMetrics("stored-mark"),
    chipRemove: (() => {
      const el = document.getElementById("chip-remove");
      const r = el.getBoundingClientRect();
      return { w: +r.width.toFixed(2), h: +r.height.toFixed(2), flexShrink: getComputedStyle(el).flexShrink };
    })(),
    vtBadge: (() => {
      const el = document.getElementById("vt-badge");
      return { scrollW: el.scrollWidth, clientW: el.clientWidth };
    })(),
    tiers: {
      fhCompactH: +document.getElementById("fh-compact").getBoundingClientRect().height.toFixed(2),
      refCompact: boxMetrics("ref-compact", ".git-ref-label"),
      refStandard: boxMetrics("ref-standard", ".git-ref-label"),
      refCompactDesc: (() => {
        const el = document.getElementById("ref-compact-desc");
        const label = el.querySelector(".git-ref-label");
        const elRect = el.getBoundingClientRect();
        const labelRect = label.getBoundingClientRect();
        const p = probe(label);
        const cs = getComputedStyle(label);
        const ctx = document.createElement("canvas").getContext("2d");
        ctx.font = cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily;
        const descent = ctx.measureText(label.textContent).actualBoundingBoxDescent;
        return {
          ...boxMetrics("ref-compact-desc", ".git-ref-label"),
          elOverflows: el.scrollHeight > el.clientHeight + 0.5,
          labelExceedsChip: labelRect.height > elRect.height + 0.5,
          descenderClearance: +(labelRect.bottom - p.base).toFixed(2),
          chipBottomClearance: +(elRect.bottom - p.base).toFixed(2),
          descent: +descent.toFixed(2),
        };
      })(),
      refStandardDesc: (() => {
        const el = document.getElementById("ref-standard-desc");
        const label = el.querySelector(".git-ref-label");
        const elRect = el.getBoundingClientRect();
        const labelRect = label.getBoundingClientRect();
        const p = probe(label);
        const cs = getComputedStyle(label);
        const ctx = document.createElement("canvas").getContext("2d");
        ctx.font = cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily;
        const descent = ctx.measureText(label.textContent).actualBoundingBoxDescent;
        return {
          ...boxMetrics("ref-standard-desc", ".git-ref-label"),
          elOverflows: el.scrollHeight > el.clientHeight + 0.5,
          labelExceedsChip: labelRect.height > elRect.height + 0.5,
          descenderClearance: +(labelRect.bottom - p.base).toFixed(2),
          chipBottomClearance: +(elRect.bottom - p.base).toFixed(2),
          descent: +descent.toFixed(2),
        };
      })(),
      stackTrigger: (() => {
        const el = document.getElementById("stack-trigger");
        const br = el.getBoundingClientRect();
        const svgEl = el.querySelector("svg");
        const svg = svgEl.getBoundingClientRect();
        const pos = probe(el.querySelector(".github-pull-stack-position"));
        const innerMid = (br.top + parseFloat(getComputedStyle(el).borderTopWidth) + br.bottom - parseFloat(getComputedStyle(el).borderBottomWidth)) / 2;
        return {
          h: +br.height.toFixed(2),
          svgW: +svg.width.toFixed(2),
          svgH: +svg.height.toFixed(2),
          svgTranslate: getComputedStyle(svgEl).translate,
          svgMidErr: +(svgInkMid(svgEl) - innerMid).toFixed(2),
          capMidErr: +(pos.base - pos.cap / 2 - innerMid).toFixed(2),
          exMidErr: +(pos.base - pos.ex / 2 - innerMid).toFixed(2),
        };
      })(),
      cpGroupH: +document.getElementById("cp-group").getBoundingClientRect().height.toFixed(2),
      livePillH: +document.getElementById("live-pill").getBoundingClientRect().height.toFixed(2),
      checkLeftDelta: +(
        document.getElementById("check-said-2").getBoundingClientRect().left -
        document.getElementById("check-said-1").getBoundingClientRect().left
      ).toFixed(2),
      checkBadgeWidthDelta: (() => {
        const badges = [...document.querySelectorAll("#checks-grid > li > .github-pull-badge")];
        const widths = badges.map((el) => el.getBoundingClientRect().width);
        return +(Math.max(...widths) - Math.min(...widths)).toFixed(2);
      })(),
      radii: {
        stackTrigger: getComputedStyle(document.getElementById("stack-trigger")).borderRadius,
        clickableBadge: getComputedStyle(document.getElementById("clickable-checks-badge")).borderRadius,
        staticOpen: getComputedStyle(document.getElementById("pr-open")).borderRadius,
        staticLabel: getComputedStyle(document.getElementById("lbl-lower")).borderRadius,
        staticReq: getComputedStyle(document.getElementById("req")).borderRadius,
        staticTopic: getComputedStyle(document.getElementById("topic")).borderRadius,
        refCompact: getComputedStyle(document.getElementById("ref-compact")).borderRadius,
      },
      refInverse: (() => {
        const probeBg = document.createElement("span");
        probeBg.style.cssText = "background: var(--git-ref-bg); color: var(--git-ref-local);";
        document.body.append(probeBg);
        const expected = {
          bg: getComputedStyle(probeBg).color,
          fg: getComputedStyle(probeBg).backgroundColor,
        };
        probeBg.remove();
        const el = getComputedStyle(document.getElementById("ref-compact"));
        return { bg: el.backgroundColor, fg: el.color, expectedBg: expected.bg, expectedFg: expected.fg };
      })(),
      refMenuHeader: (() => {
        const kindEl = document.querySelector("#ref-menu-sample .git-ref-menu-kind");
        const nameEl = document.querySelector("#ref-menu-sample .git-ref-menu-name");
        const kr = kindEl.getBoundingClientRect();
        const nr = nameEl.getBoundingClientRect();
        const pMuted = document.createElement("span");
        pMuted.style.cssText = "color: var(--muted); background: var(--text);";
        document.body.append(pMuted);
        const muted = getComputedStyle(pMuted).color;
        const primary = getComputedStyle(pMuted).backgroundColor;
        pMuted.remove();
        return {
          stacked: nr.top >= kr.bottom - 0.5,
          kindColor: getComputedStyle(kindEl).color,
          nameColor: getComputedStyle(nameEl).color,
          muted,
          primary,
        };
      })(),
      hiddenPrimitives: (() => {
        const classes = [
          "btn",
          "chip",
          "tab-btn",
          "file-header-badge",
          "section-disclosure-trigger",
          "fold-expander",
        ];
        return Object.fromEntries(
          classes.map((cls) => {
            const el = document.createElement("button");
            el.type = "button";
            el.className = cls;
            el.hidden = true;
            el.textContent = "Hidden";
            document.body.append(el);
            const display = getComputedStyle(el).display;
            el.remove();
            return [cls, display];
          }),
        );
      })(),
      diffGutters: [
        ["dnum-3", 3],
        ["dnum-4", 3],
        ["dnum-5", 3],
        ["dnum-3-col2", 0],
        ["dnum-4-col2", 0],
        ["dnum-5-col2", 0],
        ["dnum-split-4-old", 3],
        ["dnum-split-5-new", 3],
        ["dnum-cur-5", 3],
      ].map(([id, wantBorderLeft]) => {
        const cell = document.getElementById(id);
        const br = cell.getBoundingClientRect();
        const borderLeft = parseFloat(getComputedStyle(cell).borderLeftWidth);
        const range = document.createRange();
        range.selectNodeContents(cell);
        const tr = range.getBoundingClientRect();
        return {
          id,
          wantBorderLeft,
          borderLeft,
          leftClearance: +(tr.left - (br.left + borderLeft)).toFixed(2),
          rightClearance: +(br.right - tr.right).toFixed(2),
        };
      }),
      wrappedButtons: ["ctrl-btn-wrap", "ctrl-btn-wrap-tall", "guide-prev-wrap", "guide-next-wrap"].map((id) => {
        const el = document.getElementById(id);
        const br = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        const r = Math.min(parseFloat(cs.borderTopLeftRadius) || 0, br.height / 2, br.width / 2);
        const range = document.createRange();
        range.selectNodeContents(el);
        const cr = range.getBoundingClientRect();
        const arcInset = (y) => (y >= r ? 0 : r - Math.sqrt(Math.max(0, r * r - (r - y) * (r - y))));
        const topInset = arcInset(Math.max(0, cr.top - br.top));
        const botInset = arcInset(Math.max(0, br.bottom - cr.bottom));
        const rd = (v) => +v.toFixed(2);
        return {
          id,
          outerH: rd(br.height),
          contentH: rd(cr.height),
          topOverflow: rd(br.top - cr.top),
          botOverflow: rd(cr.bottom - br.bottom),
          leftOverflow: rd(br.left - cr.left),
          rightOverflow: rd(cr.right - br.right),
          cornerClipLeft: rd(Math.max(topInset, botInset) - (cr.left - br.left)),
          cornerClipRight: rd(Math.max(topInset, botInset) - (br.right - cr.right)),
        };
      }),
    },
    relAge: (() => {
      const outer = getComputedStyle(document.getElementById("rel-age"));
      const value = getComputedStyle(document.querySelector("#rel-age > [data-age-value]"));
      const expected = getComputedStyle(document.getElementById("rel-age-color-probe")).color;
      return {
        mutedColor: getComputedStyle(document.getElementById("rel-age-affix-probe")).color,
        outerColor: outer.color,
        outerWeight: Number(outer.fontWeight),
        valueColor: value.color,
        valueWeight: Number(value.fontWeight),
        expectedValueColor: expected,
      };
    })(),
    segmented: (() => {
      const resolveBorder = (token) => {
        const el = document.createElement("span");
        el.style.cssText = "border: 1px solid " + token + "; background: " + token + ";";
        document.body.append(el);
        const cs = getComputedStyle(el);
        const color = cs.borderLeftColor;
        el.remove();
        return color;
      };
      const bordersOf = (el) => {
        const cs = getComputedStyle(el);
        const before = getComputedStyle(el, "::before");
        const rect = el.getBoundingClientRect();
        return {
          topW: cs.borderTopWidth,
          rightW: cs.borderRightWidth,
          bottomW: cs.borderBottomWidth,
          leftW: cs.borderLeftWidth,
          leftStyle: cs.borderLeftStyle,
          top: cs.borderTopColor,
          right: cs.borderRightColor,
          bottom: cs.borderBottomColor,
          left: cs.borderLeftColor,
          bg: cs.backgroundColor,
          color: cs.color,
          opacity: Number(cs.opacity),
          fontWeight: cs.fontWeight,
          paddingLeft: cs.paddingLeft,
          paddingRight: cs.paddingRight,
          height: +rect.height.toFixed(2),
          width: +rect.width.toFixed(3),
          before: {
            content: before.content,
            width: before.width,
            height: before.height,
            opacity: before.opacity,
            maskImage: before.maskImage || before.webkitMaskImage || "none",
          },
        };
      };
      const readGroup = (id) => {
        const group = document.getElementById(id);
        return {
          group: bordersOf(group),
          chips: [...group.querySelectorAll(":scope > .chip")].map((chip) => bordersOf(chip)),
        };
      };
      return {
        tokens: {
          link: resolveBorder("var(--link)"),
          outer: resolveBorder("var(--viz-border)"),
          subtle: resolveBorder("var(--viz-border-subtle)"),
          hoverBg: resolveBorder("var(--hover-bg)"),
          highlightBg: resolveBorder("var(--highlight-bg)"),
        },
        joinedFirst: readGroup("seg-joined-first"),
        joinedMid: readGroup("seg-joined-mid"),
        joinedLast: readGroup("seg-joined-last"),
        twoFirst: readGroup("seg-two-first"),
        twoSecond: readGroup("seg-two-second"),
        joinedImplicit: readGroup("seg-joined-implicit"),
        wrapLayout: readGroup("seg-wrap-layout"),
        wrapFit: readGroup("seg-wrap-fit"),
        disabledLeft: readGroup("seg-disabled-left"),
        disabledBoth: readGroup("seg-disabled-both"),
        disabledRight: readGroup("seg-disabled-right"),
        many: readGroup("seg-many"),
        checkOffGroup: readGroup("seg-check-off"),
        toggleOff: bordersOf(document.getElementById("seg-toggle-off")),
        toggleOn: bordersOf(document.getElementById("seg-toggle-on")),
        toggleCheckOff: bordersOf(document.getElementById("seg-toggle-check-off")),
        menuTrigger: bordersOf(document.getElementById("seg-menu-trigger")),
        chipClear: bordersOf(document.getElementById("seg-chip-clear")),
        tableChip: bordersOf(document.getElementById("table-chip")),
        counterpartOpen: bordersOf(document.querySelector("#cp-group .counterpart-open")),
        counterpartMore: bordersOf(document.querySelector("#cp-group .counterpart-more")),
        menuItemOn: bordersOf(document.getElementById("seg-menu-item-on")),
        menuItemOff: bordersOf(document.getElementById("seg-menu-item-off")),
      };
    })(),
    cleanFontLoaded: [...document.fonts].some(
      (f) => f.family.includes("Source Sans 3") && f.status === "loaded",
    ),
    monoBadge: (() => {
      const el = document.getElementById("mono-parent");
      const cs = getComputedStyle(el);
      return { fontFamily: cs.fontFamily, lineHeight: cs.lineHeight, outerH: +el.getBoundingClientRect().height.toFixed(2) };
    })(),
    bodyFont: getComputedStyle(document.body).fontFamily,
  };
})()`;

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
let chrome;
let passes = 0;
try {
  chrome = await launchChrome(process.env.CHROME_BIN, {
    profiles: process.env.CHROME_PROFILES,
    width: 1000,
    height: 900,
  });
  await chrome.send("DOM.enable");
  await chrome.send("CSS.enable");
  await chrome.send("Page.navigate", {
    url: `http://127.0.0.1:${server.address().port}/`,
  });
  await chrome.waitFor('document.readyState === "complete"');

  const nodeOf = async (selector) => {
    const { root: docNode } = await chrome.send("DOM.getDocument", { depth: 0 });
    const { nodeId } = await chrome.send("DOM.querySelector", {
      nodeId: docNode.nodeId,
      selector,
    });
    assert(nodeId > 0, `selector matched no node: ${selector}`);
    return nodeId;
  };
  const finishTransitions = () =>
    chrome.evaluate(`new Promise((resolve, reject) => {
      void getComputedStyle(document.body).color;
      requestAnimationFrame(() => {
        try {
          for (const anim of document.getAnimations()) {
            if (anim instanceof CSSTransition) anim.finish();
          }
          resolve(true);
        } catch (err) {
          reject(err);
        }
      });
    })`);
  const assertAllFourBorders = (chip, width, color, ctx) => {
    assert.equal(chip.topW, width, `${ctx} border-top-width`);
    assert.equal(chip.rightW, width, `${ctx} border-right-width`);
    assert.equal(chip.bottomW, width, `${ctx} border-bottom-width`);
    assert.equal(chip.leftW, width, `${ctx} border-left-width`);
    if (width !== "0px") {
      assert.equal(chip.top, color, `${ctx} border-top-color`);
      assert.equal(chip.right, color, `${ctx} border-right-color`);
      assert.equal(chip.bottom, color, `${ctx} border-bottom-color`);
      assert.equal(chip.left, color, `${ctx} border-left-color`);
    }
  };
  const assertJoinedDivider = (chip, color, ctx) => {
    assert.equal(chip.topW, "0px", `${ctx} border-top-width`);
    assert.equal(chip.rightW, "0px", `${ctx} border-right-width`);
    assert.equal(chip.bottomW, "0px", `${ctx} border-bottom-width`);
    assert.equal(chip.leftW, "1px", `${ctx} border-left-width`);
    assert.equal(chip.leftStyle, "solid", `${ctx} border-left-style`);
    assert.equal(chip.left, color, `${ctx} border-left-color`);
  };

  for (const theme of ["light", "dark"]) {
    for (const appFont of ["kpress", "system"]) {
      await chrome.evaluate(`(() => {
        document.documentElement.dataset.theme = ${JSON.stringify(theme)};
        document.documentElement.dataset.appFont = ${JSON.stringify(appFont)};
        return document.fonts.ready.then(() => true);
      })()`);
      await finishTransitions();
      const m = await chrome.evaluate(PROBE);
      const label = `${theme}/${appFont}`;
      assert.deepEqual(missingAssets, [], `${label} missing static assets`);
      if (appFont === "kpress") {
        assert(m.cleanFontLoaded, `${label} Source Sans 3 Variable did not load`);
      }

      for (const b of m.badges) {
        assert(
          Math.abs(b.capMidErr) <= 0.35,
          `${label} ${b.id}: capMidErr ${b.capMidErr}px exceeds 0.35px`,
        );
        if (b.svg) {
          assert(
            Math.abs(b.svg.midFromInner) <= 0.35,
            `${label} ${b.id}: icon ink midFromInner ${b.svg.midFromInner}px exceeds 0.35px`,
          );
          assert(
            Math.abs(b.svg.midFromCap) <= 0.35,
            `${label} ${b.id}: icon ink midFromCap ${b.svg.midFromCap}px exceeds 0.35px`,
          );
          assert(
            b.svg.botFromBase > 0,
            `${label} ${b.id}: icon should extend below baseline (${b.svg.botFromBase}px)`,
          );
        }
      }
      const byBadgeId = new Map(m.badges.map((b) => [b.id, b]));
      for (const id of ["lbl-lower", "lbl-title"]) {
        assert.equal(
          byBadgeId.get(id).outerH,
          20,
          `${label} ${id} standard .github-pull-label height must match 20px badge`,
        );
      }
      assert.equal(
        byBadgeId.get("lbl-compact").outerH,
        16,
        `${label} lbl-compact .github-pull-label-compact height must stay 16px`,
      );
      assert(
        m.labelDescender.standard.clearance >= m.labelDescender.standard.descent - 0.25,
        `${label} 20px .github-pull-label "bug" descender clearance ${m.labelDescender.standard.clearance}px < descent ${m.labelDescender.standard.descent}px`,
      );
      // Host Linux system-ui (DejaVu Sans 12px) has a 3px descent inside the 14px inner
      // height of the 16px compact chip, so descender clearance on the compact box is
      // pinned on the embedded KPress font.
      if (appFont === "kpress") {
        assert(
          m.labelDescender.compact.clearance >= m.labelDescender.compact.descent - 0.25,
          `${label} 16px .github-pull-label-compact "bug" descender clearance ${m.labelDescender.compact.clearance}px < descent ${m.labelDescender.compact.descent}px`,
        );
      }

      // Unified optical alignment across all control families (mb-pkkb):
      // every text-bearing control centers its capital band on innerMid (<= 0.35px),
      // and every SVG icon centers its true getBBox() ink on innerMid / capMid (<= 0.35px).
      for (const [name, c] of [
        ["btn", m.controls.btn],
        ["chipJoined", m.controls.chipJoined],
        ["chipMenu", m.controls.chipMenu],
        ["menuItem", m.controls.menuItem],
        ["sumToggle", m.controls.sumToggle],
        ["secDisc", m.controls.secDisc],
        ["fold", m.controls.fold],
        ["tableRef", m.controls.tableRef],
        ["livePill", m.controls.livePill],
        ["evShow", m.controls.evShow],
      ]) {
        assert(
          Math.abs(c.capMidErr) <= 0.35,
          `${label} ${name}: capMidErr ${c.capMidErr}px exceeds 0.35px`,
        );
        if (c.svg) {
          assert(
            Math.abs(c.svg.midFromInner) <= 0.35,
            `${label} ${name}: svg ink midFromInner ${c.svg.midFromInner}px exceeds 0.35px`,
          );
          assert(
            Math.abs(c.svg.midFromCap) <= 0.35,
            `${label} ${name}: svg ink midFromCap ${c.svg.midFromCap}px exceeds 0.35px`,
          );
        }
      }
      for (const [name, c] of [
        ["tabBtn", m.controls.tabBtn],
        ["tabLink", m.controls.tabLink],
        ["kbd", m.controls.kbd],
        ["vtBadge", m.controls.vtBadge],
      ]) {
        assert(
          Math.abs(c.capMidErr) <= 0.35,
          `${label} ${name}: capMidErr ${c.capMidErr}px exceeds 0.35px`,
        );
      }
      assert.equal(
        m.controls.evShow.outerH,
        26,
        `${label} .btn.event-log-show height must stay 26px`,
      );
      for (const dg of m.tiers.diffGutters) {
        assert.equal(
          dg.borderLeft,
          dg.wantBorderLeft,
          `${label} ${dg.id}: add/del gutter bar width`,
        );
        assert(
          dg.leftClearance >= 7.0,
          `${label} ${dg.id}: line number left clearance ${dg.leftClearance}px < 7.0px`,
        );
        assert(
          dg.rightClearance >= 7.0,
          `${label} ${dg.id}: line number right clearance ${dg.rightClearance}px < 7.0px`,
        );
      }
      for (const wb of m.tiers.wrappedButtons) {
        assert(
          wb.outerH > 26,
          `${label} ${wb.id}: expected multi-line wrap height > 26px, got ${wb.outerH}px`,
        );
        assert(
          wb.topOverflow <= 0 &&
            wb.botOverflow <= 0 &&
            wb.leftOverflow <= 0 &&
            wb.rightOverflow <= 0 &&
            wb.cornerClipLeft <= 0 &&
            wb.cornerClipRight <= 0,
          `${label} ${wb.id}: wrapped text overflows button border or corner arc (${JSON.stringify(wb)})`,
        );
      }
      assert.equal(m.controls.tabBtn.outerH, 30, `${label} .tab-btn height must stay 30px`);
      assert.equal(m.controls.tabLink.outerH, 30, `${label} a.tab-btn height must stay 30px`);
      assert(
        m.controls.secDisc.outerH >= 18,
        `${label} .section-disclosure-trigger hit height ${m.controls.secDisc.outerH}px`,
      );
      for (const [name, c] of [
        ["segSerif", m.controls.segSerif],
        ["cpOpen", m.controls.cpOpen],
        ["cpMore", m.controls.cpMore],
      ]) {
        assert(
          Math.abs(c.svg.midFromInner) <= 0.25,
          `${label} ${name}: icon-only ink midFromInner ${c.svg.midFromInner}px exceeds 0.25px`,
        );
      }

      const req = m.badges.find((b) => b.id === "req");
      const topic = m.badges.find((b) => b.id === "topic");
      assert.equal(req.outerH, 16, `${label} .github-pull-required height`);
      assert.equal(req.fontSize, "12px", `${label} .github-pull-required font-size`);
      assert.equal(topic.outerH, 16, `${label} .view-header-topic height`);

      // Bordered card and bar headers: 30px height, centered text, matching baselines, centered avatar.
      for (const [name, h] of [
        ["cardLower", m.headers.cardLower],
        ["cardBadge", m.headers.cardBadge],
        ["guideHead", m.headers.guideHead],
        ["diffBar", m.headers.diffBar],
      ]) {
        assert.equal(h.outerH, 30, `${label} ${name} height`);
        assert(
          Math.abs(h.capMidErr) <= 0.5,
          `${label} ${name}: capMidErr ${h.capMidErr}px exceeds 0.5px`,
        );
      }
      assert(
        Math.abs(m.headers.cardLower.svg.midFromInner) <= 0.5,
        `${label} cardLower avatar center offset ${m.headers.cardLower.svg.midFromInner}px`,
      );
      for (const [name, delta] of [
        ["cardLowerBaseDelta", m.headers.cardLowerBaseDelta],
        ["cardBadgeBaseDelta", m.headers.cardBadgeBaseDelta],
        ["guideHeadBaseDelta", m.headers.guideHeadBaseDelta],
        ["diffBarKindDelta", m.headers.diffBarKindDelta],
        ["diffBarViewDelta", m.headers.diffBarViewDelta],
      ]) {
        assert(Math.abs(delta) <= 0.5, `${label} ${name}: baseline delta ${delta}px exceeds 0.5px`);
      }

      assert(m.evKindWidth < 70, `${label} .event-log-kind stretched to ${m.evKindWidth}px`);
      assert(m.botGap >= 4, `${label} .folder-contributors-login-wrap gap ${m.botGap}px < 4px`);
      for (const f of m.fills) {
        assert(f.differs, `${label} ${f.id} background ${f.bg} matches page ground`);
      }
      assert(
        Math.abs(m.tallyBaselineDelta) <= 0.5,
        `${label} .github-pull-stack-tally baseline delta ${m.tallyBaselineDelta}px`,
      );
      assert(
        Math.abs(m.wideLabelsBaselineDelta) <= 0.5,
        `${label} .github-pull-wide-labels baseline delta ${m.wideLabelsBaselineDelta}px`,
      );
      assert(
        Math.abs(m.storedMark.capMidErr) <= 0.35,
        `${label} .table-stored-mark capMidErr ${m.storedMark.capMidErr}px`,
      );
      assert.equal(m.chipRemove.w, m.chipRemove.h, `${label} .table-chip-remove stays circular`);
      assert.equal(m.chipRemove.flexShrink, "0", `${label} .table-chip-remove does not shrink`);
      assert(
        m.vtBadge.scrollW <= m.vtBadge.clientW,
        `${label} .tree-container-badge "VT" clips (${m.vtBadge.scrollW} > ${m.vtBadge.clientW})`,
      );
      const fhTitle = m.badges.find((b) => b.id === "fh-title");
      assert.equal(fhTitle.outerH, 20, `${label} .file-header-badge standard height`);
      assert.equal(m.tiers.fhCompactH, 16, `${label} .file-header-badge-compact height`);
      assert.equal(
        m.headers.guideHeadBadgeMarginStart,
        "0px",
        `${label} #guide-head leading badge should not have margin-inline-start`,
      );
      assert.equal(m.tiers.refCompact.outerH, 16, `${label} .git-ref compact height`);
      assert.equal(m.tiers.refStandard.outerH, 20, `${label} .git-ref-standard height`);
      assert.equal(m.tiers.refCompactDesc.outerH, 16, `${label} .git-ref compact descender height`);
      assert.equal(
        m.tiers.refStandardDesc.outerH,
        20,
        `${label} .git-ref-standard descender height`,
      );
      for (const [name, ref] of [
        [".git-ref compact descender", m.tiers.refCompactDesc],
        [".git-ref-standard descender", m.tiers.refStandardDesc],
      ]) {
        assert(!ref.elOverflows, `${label} ${name} chip overflows vertically`);
        assert(!ref.labelExceedsChip, `${label} ${name} label exceeds chip height`);
        assert(
          ref.descenderClearance >= Math.min(ref.descent, ref.chipBottomClearance) - 0.25,
          `${label} ${name} clips descender ink inside chip (clearance ${ref.descenderClearance}px < min(descent ${ref.descent}px, chip ${ref.chipBottomClearance}px))`,
        );
        if (appFont === "kpress" || name === ".git-ref-standard descender") {
          assert(
            ref.descenderClearance >= ref.descent - 0.25,
            `${label} ${name} clips descender ink (clearance ${ref.descenderClearance}px < descent ${ref.descent}px)`,
          );
        }
        assert(Math.abs(ref.capMidErr) <= 0.35, `${label} ${name} capMidErr ${ref.capMidErr}px`);
      }
      assert(
        Math.abs(m.tiers.refCompact.capMidErr) <= 0.35,
        `${label} .git-ref compact capMidErr ${m.tiers.refCompact.capMidErr}px`,
      );
      assert(
        Math.abs(m.tiers.refStandard.capMidErr) <= 0.35,
        `${label} .git-ref-standard capMidErr ${m.tiers.refStandard.capMidErr}px`,
      );
      assert.equal(
        m.tiers.stackTrigger.h,
        m.tiers.cpGroupH,
        `${label} .github-pull-stack-trigger height matches .counterpart-group (24 px)`,
      );
      assert.equal(m.tiers.stackTrigger.h, 24, `${label} .github-pull-stack-trigger height`);
      assert.equal(m.tiers.stackTrigger.svgW, 16, `${label} stack trigger icon width`);
      assert.equal(m.tiers.stackTrigger.svgH, 16, `${label} stack trigger icon height`);
      assert.equal(
        m.tiers.stackTrigger.svgTranslate,
        "none",
        `${label} stack trigger icon translate should be none`,
      );
      assert(
        Math.abs(m.tiers.stackTrigger.svgMidErr) <= 0.35,
        `${label} stack trigger icon center offset ${m.tiers.stackTrigger.svgMidErr}px`,
      );
      assert(
        Math.abs(m.tiers.stackTrigger.capMidErr) <= 0.35,
        `${label} stack trigger text center offset ${m.tiers.stackTrigger.capMidErr}px`,
      );
      assert.equal(m.tiers.cpGroupH, 24, `${label} .counterpart-group height`);
      assert.equal(m.tiers.livePillH, 24, `${label} .table-live-pill height`);
      assert(
        Math.abs(m.tiers.checkLeftDelta) <= 0.5,
        `${label} .github-pull-checks column misaligned by ${m.tiers.checkLeftDelta}px`,
      );
      assert(
        m.tiers.checkBadgeWidthDelta <= 0.5,
        `${label} .github-pull-checks badge widths differ by ${m.tiers.checkBadgeWidthDelta}px`,
      );
      assert.equal(m.tiers.radii.stackTrigger, "999px", `${label} stack trigger radius`);
      assert.equal(m.tiers.radii.clickableBadge, "999px", `${label} clickable checks badge radius`);
      assert.equal(m.tiers.radii.staticOpen, "0px", `${label} static Open badge radius`);
      assert.equal(m.tiers.radii.staticLabel, "0px", `${label} static PR label radius`);
      assert.equal(m.tiers.radii.staticReq, "0px", `${label} static Required tag radius`);
      assert.equal(m.tiers.radii.staticTopic, "0px", `${label} static topic tag radius`);
      assert.equal(m.tiers.radii.refCompact, "3px", `${label} ref chip radius exception`);
      assert.equal(
        m.tiers.refInverse.bg,
        m.tiers.refInverse.expectedBg,
        `${label} ref chip solid inverse background`,
      );
      for (const [cls, display] of Object.entries(m.tiers.hiddenPrimitives)) {
        assert.equal(
          display,
          "none",
          `${label} .${cls}[hidden] leaked display=${display} instead of none`,
        );
      }
      assert.equal(
        m.tiers.refInverse.fg,
        m.tiers.refInverse.expectedFg,
        `${label} ref chip inverse text color`,
      );
      assert(m.tiers.refMenuHeader.stacked, `${label} branch menu header should be two lines`);
      assert.equal(
        m.tiers.refMenuHeader.kindColor,
        m.tiers.refMenuHeader.muted,
        `${label} branch menu kind line should be muted`,
      );
      assert.equal(
        m.tiers.refMenuHeader.nameColor,
        m.tiers.refMenuHeader.primary,
        `${label} branch menu name line should be primary ink`,
      );
      assert.equal(m.monoBadge.fontFamily, m.bodyFont, `${label} .file-header-badge inherits mono`);
      assert.equal(
        m.monoBadge.outerH,
        fhTitle.outerH,
        `${label} .file-header-badge inherits parent line-height`,
      );
      assert.equal(
        m.relAge.outerColor,
        m.relAge.mutedColor,
        `${label} relative age affix is muted in a line of bold body text`,
      );
      assert.equal(m.relAge.outerWeight, 400, `${label} relative age affix keeps regular weight`);
      assert.equal(
        m.relAge.valueColor,
        m.relAge.expectedValueColor,
        `${label} relative age duration carries freshness color`,
      );
      assert(
        m.relAge.valueWeight >= 600,
        `${label} relative age duration carries recent bold weight (got ${m.relAge.valueWeight})`,
      );

      // Selection widgets (mb-6rvv): neutral borders and interior dividers across all
      // states, constant 500 (--weight-medium) font weight on chips (0.00px toggle shift),
      // and budgeted-space 10px ::before check mask on selection chips (opt-out via
      // data-check="off", never on non-selection chips).
      const seg = m.segmented;
      const { link, outer, subtle, hoverBg, highlightBg } = seg.tokens;
      assert.notEqual(link, subtle, `${label} --link must differ from --viz-border-subtle`);
      assert.notEqual(link, outer, `${label} --link must differ from --viz-border`);

      const assertCheckSlot = (chip, selected, ctx) => {
        assert.equal(chip.fontWeight, "500", `${ctx} fontWeight`);
        assert.equal(chip.paddingLeft, "5px", `${ctx} paddingLeft`);
        assert.equal(chip.paddingRight, "8px", `${ctx} paddingRight`);
        assert.notEqual(chip.before.content, "none", `${ctx} ::before present`);
        assert.equal(chip.before.width, "10px", `${ctx} ::before width`);
        assert.equal(chip.before.height, "10px", `${ctx} ::before height`);
        assert.notEqual(chip.before.maskImage, "none", `${ctx} ::before mask`);
        assert.equal(chip.before.opacity, selected ? "1" : "0", `${ctx} ::before opacity`);
        if (selected) {
          assert.equal(chip.bg, highlightBg, `${ctx} selected background`);
          assert.equal(chip.color, link, `${ctx} selected ink`);
        }
      };

      // Joined groups: outer pill stays --viz-border (height 24px), first chip has no own
      // border, and EVERY interior divider stays neutral --viz-border-subtle regardless
      // of which segment is checked.
      for (const [name, g, checkedIdx] of [
        ["joinedFirst", seg.joinedFirst, 0],
        ["joinedMid", seg.joinedMid, 1],
        ["joinedLast", seg.joinedLast, 2],
        ["twoFirst", seg.twoFirst, 0],
        ["twoSecond", seg.twoSecond, 1],
        ["joinedImplicit", seg.joinedImplicit, 0],
      ]) {
        assert.equal(g.group.height, 24, `${label} ${name} outer height`);
        assertAllFourBorders(g.group, "1px", outer, `${label} ${name} outer pill`);
        assertAllFourBorders(g.chips[0], "0px", outer, `${label} ${name} first chip`);
        for (let i = 1; i < g.chips.length; i += 1) {
          assertJoinedDivider(g.chips[i], subtle, `${label} ${name} divider ${i}`);
        }
        g.chips.forEach((chip, i) => {
          assertCheckSlot(chip, i === checkedIdx, `${label} ${name} chip ${i}`);
        });
      }

      // Wrapped clusters (`data-layout="wrap"` and `data-fit="wrap"`), multi-select chips,
      // and standalone toggles: every pill keeps neutral --viz-border on all 4 sides.
      for (const [name, g, selectedIndices] of [
        ["wrapLayout", seg.wrapLayout, new Set([0])],
        ["wrapFit", seg.wrapFit, new Set([1])],
        ["many", seg.many, new Set([0])],
      ]) {
        assert.equal(g.group.topW, "0px", `${label} ${name} group has no outer border`);
        g.chips.forEach((chip, i) => {
          assertAllFourBorders(chip, "1px", outer, `${label} ${name} chip ${i}`);
          assertCheckSlot(chip, selectedIndices.has(i), `${label} ${name} chip ${i}`);
        });
      }

      assert.equal(seg.toggleOff.height, 24, `${label} toggleOff height`);
      assert.equal(seg.toggleOn.height, 24, `${label} toggleOn height`);
      assertAllFourBorders(seg.toggleOff, "1px", outer, `${label} toggleOff`);
      assertAllFourBorders(seg.toggleOn, "1px", outer, `${label} toggleOn`);
      assertCheckSlot(seg.toggleOff, false, `${label} toggleOff`);
      assertCheckSlot(seg.toggleOn, true, `${label} toggleOn`);

      // Opt-out via data-check="off": symmetric 9px inline padding, no ::before slot,
      // neutral borders, and constant 500 fontWeight.
      assertAllFourBorders(seg.checkOffGroup.group, "1px", outer, `${label} checkOffGroup outer`);
      assertJoinedDivider(seg.checkOffGroup.chips[1], subtle, `${label} checkOffGroup divider`);
      for (const [name, chip] of [
        ["checkOffGroup[0]", seg.checkOffGroup.chips[0]],
        ["checkOffGroup[1]", seg.checkOffGroup.chips[1]],
        ["toggleCheckOff", seg.toggleCheckOff],
      ]) {
        assert.equal(chip.fontWeight, "500", `${label} ${name} fontWeight`);
        assert.equal(chip.before.content, "none", `${label} ${name} has no ::before check`);
        assert.equal(chip.paddingLeft, "9px", `${label} ${name} paddingLeft`);
        assert.equal(chip.paddingRight, "9px", `${label} ${name} paddingRight`);
      }
      assertAllFourBorders(seg.toggleCheckOff, "1px", outer, `${label} toggleCheckOff`);

      // Non-selection chips never carry the ::before check slot; active menu trigger keeps
      // neutral --viz-border and constant 500 weight.
      assertAllFourBorders(seg.menuTrigger, "1px", outer, `${label} menuTrigger active`);
      assert.equal(seg.menuTrigger.bg, highlightBg, `${label} menuTrigger active bg`);
      assert.equal(seg.menuTrigger.color, link, `${label} menuTrigger active color`);
      assert.equal(seg.menuTrigger.fontWeight, "500", `${label} menuTrigger fontWeight`);
      for (const [name, el] of [
        ["menuTrigger", seg.menuTrigger],
        ["chipClear", seg.chipClear],
        ["tableChip", seg.tableChip],
        ["counterpartOpen", seg.counterpartOpen],
        ["counterpartMore", seg.counterpartMore],
      ]) {
        assert.equal(el.before.content, "none", `${label} ${name} must not have ::before check`);
      }

      // Dropdown rows stay constant 400 weight across unselected and selected states.
      assert.equal(seg.menuItemOn.fontWeight, "400", `${label} menuItemOn fontWeight`);
      assert.equal(seg.menuItemOff.fontWeight, "400", `${label} menuItemOff fontWeight`);

      // aria-disabled siblings keep neutral --viz-border-subtle dividers without breaking dimming.
      assertJoinedDivider(
        seg.disabledLeft.chips[1],
        subtle,
        `${label} disabledLeft center divider`,
      );
      assert.equal(seg.disabledLeft.chips[1].opacity, 1, `${label} disabledLeft checked opacity`);
      assert(seg.disabledLeft.chips[0].opacity < 0.6, `${label} disabledLeft dimmed opacity`);
      assertJoinedDivider(
        seg.disabledBoth.chips[1],
        subtle,
        `${label} disabledBoth center divider`,
      );
      assert.equal(
        seg.disabledBoth.chips[0].opacity,
        seg.disabledBoth.chips[1].opacity,
        `${label} disabledBoth shares dimmed opacity across both chips`,
      );
      assertJoinedDivider(
        seg.disabledRight.chips[1],
        subtle,
        `${label} disabledRight center divider`,
      );

      // Live toggle width-shift check: toggling selection causes <= 0.01px (0.00px) shift on
      // every segment, sibling left position, multi-select chip, standalone toggle, dropdown
      // row, and menu segment.
      const shiftReport = await chrome.evaluate(`(() => {
        const diffs = [];
        const record = (name, before, after) => {
          const delta = Math.abs(after - before);
          if (delta > 0.01) diffs.push({ name, before, after, delta: +delta.toFixed(4) });
        };
        const snapGroup = (group) => ({
          w: group.getBoundingClientRect().width,
          chips: [...group.querySelectorAll(":scope > .chip")].map((c) => {
            const r = c.getBoundingClientRect();
            return { w: r.width, l: r.left };
          }),
        });
        const joined = document.getElementById("seg-joined-first");
        const joinedChips = [...joined.querySelectorAll(":scope > .chip")];
        const baseJoined = snapGroup(joined);
        for (const nextIdx of [1, 2, 0]) {
          joinedChips.forEach((c, i) => c.setAttribute("aria-checked", String(i === nextIdx)));
          const now = snapGroup(joined);
          record("joined->idx" + nextIdx + ".groupW", baseJoined.w, now.w);
          now.chips.forEach((c, i) => {
            record("joined->idx" + nextIdx + ".chip" + i + ".w", baseJoined.chips[i].w, c.w);
            record("joined->idx" + nextIdx + ".chip" + i + ".l", baseJoined.chips[i].l, c.l);
          });
        }
        const many = document.getElementById("seg-many");
        const manyChips = [...many.querySelectorAll(":scope > .chip")];
        const baseMany = snapGroup(many);
        manyChips[0].setAttribute("aria-pressed", "false");
        manyChips[1].setAttribute("aria-pressed", "true");
        manyChips[2].setAttribute("aria-pressed", "true");
        const afterMany = snapGroup(many);
        afterMany.chips.forEach((c, i) => {
          record("many.chip" + i + ".w", baseMany.chips[i].w, c.w);
          record("many.chip" + i + ".l", baseMany.chips[i].l, c.l);
        });
        manyChips[0].setAttribute("aria-pressed", "true");
        manyChips[1].setAttribute("aria-pressed", "false");
        manyChips[2].setAttribute("aria-pressed", "false");

        const tog = document.getElementById("seg-toggle-off");
        const togW0 = tog.getBoundingClientRect().width;
        tog.setAttribute("aria-pressed", "true");
        const togW1 = tog.getBoundingClientRect().width;
        tog.setAttribute("aria-pressed", "false");
        record("toggle.w", togW0, togW1);

        const panel = document.getElementById("seg-menu-panel");
        const itemOn = document.getElementById("seg-menu-item-on");
        const itemOff = document.getElementById("seg-menu-item-off");
        const itemCounted = document.getElementById("seg-menu-item-counted");
        const iconItem = document.getElementById("ctrl-menu-item");
        const panelW0 = panel.getBoundingClientRect().width;
        const panelH0 = panel.getBoundingClientRect().height;
        const itemOnR0 = itemOn.getBoundingClientRect();
        const itemOffR0 = itemOff.getBoundingClientRect();
        const itemCountedH = itemCounted.getBoundingClientRect().height;
        const iconItemH = iconItem.getBoundingClientRect().height;
        // Selected (✓), unselected, iconed, and counted dropdown items must all share the
        // exact same height as each other and as iconed menu items (mb-tuut).
        record("menuItemOnVsOff.h", itemOnR0.height, itemOffR0.height);
        record("menuItemOnVsIcon.h", itemOnR0.height, iconItemH);
        record("menuItemOnVsCounted.h", itemOnR0.height, itemCountedH);
        const onCheck = itemOn.querySelector(".chip-menu-check");
        const offCheck = itemOff.querySelector(".chip-menu-check");
        itemOn.setAttribute("aria-checked", "false");
        itemOff.setAttribute("aria-checked", "true");
        if (onCheck) onCheck.textContent = "";
        if (offCheck) offCheck.textContent = "✓";
        const itemOnR1 = itemOn.getBoundingClientRect();
        const itemOffR1 = itemOff.getBoundingClientRect();
        record("menuPanel.w", panelW0, panel.getBoundingClientRect().width);
        record("menuPanel.h", panelH0, panel.getBoundingClientRect().height);
        record("menuItemOn.w", itemOnR0.width, itemOnR1.width);
        record("menuItemOn.h", itemOnR0.height, itemOnR1.height);
        record("menuItemOff.w", itemOffR0.width, itemOffR1.width);
        record("menuItemOff.h", itemOffR0.height, itemOffR1.height);
        itemOn.setAttribute("aria-checked", "true");
        itemOff.setAttribute("aria-checked", "false");
        if (onCheck) onCheck.textContent = "✓";
        if (offCheck) offCheck.textContent = "";

        const segOn = document.getElementById("seg-menu-seg-on");
        const segOff = document.getElementById("seg-menu-seg-off");
        const segOnW0 = segOn.getBoundingClientRect().width;
        const segOffW0 = segOff.getBoundingClientRect().width;
        segOn.setAttribute("aria-checked", "false");
        segOff.setAttribute("aria-checked", "true");
        record("menuSegOn.w", segOnW0, segOn.getBoundingClientRect().width);
        record("menuSegOff.w", segOffW0, segOff.getBoundingClientRect().width);
        segOn.setAttribute("aria-checked", "true");
        segOff.setAttribute("aria-checked", "false");

        return diffs;
      })()`);
      assert.deepEqual(shiftReport, [], `${label} selection toggle caused horizontal shift`);

      // Hovering chips adjacent to the checked segment keeps neutral --viz-border-subtle dividers.
      if (appFont === "kpress") {
        for (const [sel, expectBg, desc] of [
          ["#seg-joined-mid > .chip:nth-child(1)", hoverBg, "hover chip before middle checked"],
          ["#seg-joined-mid > .chip:nth-child(3)", hoverBg, "hover chip after middle checked"],
          ["#seg-joined-first > .chip:nth-child(2)", hoverBg, "hover chip after first checked"],
          [
            "#seg-disabled-right > .chip:nth-child(2)",
            "rgba(0, 0, 0, 0)",
            "hover disabled chip after checked",
          ],
        ]) {
          const nodeId = await nodeOf(sel);
          await chrome.send("CSS.forcePseudoState", { nodeId, forcedPseudoClasses: ["hover"] });
          let hovered;
          try {
            await finishTransitions();
            hovered = await chrome.evaluate(`(() => {
              const el = document.querySelector(${JSON.stringify(sel)});
              const group = el.parentElement;
              const chips = [...group.querySelectorAll(":scope > .chip")];
              return {
                bg: getComputedStyle(el).backgroundColor,
                leftColors: chips.map((c) => getComputedStyle(c).borderLeftColor),
              };
            })()`);
          } finally {
            await chrome
              .send("CSS.forcePseudoState", { nodeId, forcedPseudoClasses: [] })
              .catch(() => {});
            await finishTransitions();
          }
          assert.equal(hovered.bg, expectBg, `${label} ${desc} background`);
          if (sel.includes("#seg-joined-mid")) {
            assert.equal(hovered.leftColors[1], subtle, `${label} ${desc} left divider`);
            assert.equal(hovered.leftColors[2], subtle, `${label} ${desc} right divider`);
          } else {
            assert.equal(hovered.leftColors[1], subtle, `${label} ${desc} flanking divider`);
          }
        }
      }
      passes += 1;
    }
  }

  // Forced colors mode: flanking interior dividers stay neutral and equal, wrapped clusters
  // keep 1px borders on all four sides, and the ::before check mask draws in CanvasText
  // (opacity 1 when selected, 0 when unselected).
  await chrome.send("Emulation.setEmulatedMedia", {
    features: [{ name: "forced-colors", value: "active" }],
  });
  await finishTransitions();
  const forced = await chrome.evaluate(`(() => {
    const read = (sel) => {
      const el = document.querySelector(sel);
      const cs = getComputedStyle(el);
      const before = getComputedStyle(el, "::before");
      return {
        leftW: cs.borderLeftWidth,
        left: cs.borderLeftColor,
        topW: cs.borderTopWidth,
        beforeBg: before.backgroundColor,
        beforeOpacity: before.opacity,
      };
    };
    const bodyCs = getComputedStyle(document.body);
    return {
      matches: window.matchMedia("(forced-colors: active)").matches,
      canvasText: bodyCs.color,
      canvasBg: bodyCs.backgroundColor,
      midUnselected: read("#seg-joined-mid > .chip:nth-child(1)"),
      midLeft: read("#seg-joined-mid > .chip:nth-child(2)"),
      midRight: read("#seg-joined-mid > .chip:nth-child(3)"),
      wrapChecked: read("#seg-wrap-fit > .chip:nth-child(2)"),
      wrapNext: read("#seg-wrap-fit > .chip:nth-child(3)"),
      toggleOn: read("#seg-toggle-on"),
      toggleOff: read("#seg-toggle-off"),
    };
  })()`);
  await chrome.send("Emulation.setEmulatedMedia", {
    features: [{ name: "forced-colors", value: "none" }],
  });
  assert(forced.matches, "forced-colors: active emulated");
  assert.notEqual(forced.canvasText, forced.canvasBg, "forced-colors CanvasText != Canvas");
  assert.equal(forced.midLeft.leftW, "1px", "forced-colors joined mid left divider width");
  assert.equal(forced.midRight.leftW, "1px", "forced-colors joined mid right divider width");
  assert.equal(
    forced.midLeft.left,
    forced.midRight.left,
    "forced-colors joined mid flanking dividers match",
  );
  assert.equal(forced.wrapChecked.topW, "1px", "forced-colors wrapFit checked border width");
  assert.equal(forced.wrapNext.topW, "1px", "forced-colors wrapFit next sibling border width");
  assert.equal(forced.midLeft.beforeOpacity, "1", "forced-colors selected chip check visible");
  assert.equal(
    forced.midLeft.beforeBg,
    forced.canvasText,
    "forced-colors selected chip check uses CanvasText",
  );
  assert.equal(
    forced.midUnselected.beforeOpacity,
    "0",
    "forced-colors unselected chip check hidden",
  );
  assert.equal(forced.toggleOn.beforeOpacity, "1", "forced-colors pressed toggle check visible");
  assert.equal(
    forced.toggleOn.beforeBg,
    forced.canvasText,
    "forced-colors pressed toggle check uses CanvasText",
  );
  assert.equal(forced.toggleOff.beforeOpacity, "0", "forced-colors unpressed toggle check hidden");

  console.log(`badge alignment in Chrome: ${passes} passes passed`);
} finally {
  await chrome?.close();
  await new Promise((resolve) => server.close(resolve));
}
