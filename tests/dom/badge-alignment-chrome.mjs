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
const CHECK_CHECK = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 7 17l-5-5"/><path d="m22 10-7.5 7.5L13 16"/></svg>`;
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
    <span class="repo-pulse-topic" id="topic">design-system</span>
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
    <span class="github-pull-wide-labels" id="wide-labels"><span class="github-pull-label">bug</span></span>
    <span style="font-family: var(--font-mono); line-height: 2.2;"><span class="file-header-badge" id="mono-parent">Mono</span></span>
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
    m.style.cssText = "display:inline-block;vertical-align:baseline;width:1cap;height:1ex;";
    el.append(m);
    const mr = m.getBoundingClientRect();
    m.remove();
    return { base: mr.bottom, cap: mr.width, ex: mr.height };
  };
  const boxMetrics = (id, textSel = null) => {
    const box = document.getElementById(id);
    const br = box.getBoundingClientRect();
    const cs = getComputedStyle(box);
    const innerTop = br.top + parseFloat(cs.borderTopWidth);
    const innerBottom = br.bottom - parseFloat(cs.borderBottomWidth);
    const innerMid = (innerTop + innerBottom) / 2;
    const p = probe(textSel ? box.querySelector(textSel) : box);
    const capMid = p.base - p.cap / 2;
    const exMid = p.base - p.ex / 2;
    const svg = box.querySelector("svg");
    let svgInfo = null;
    if (svg) {
      const sr = svg.getBoundingClientRect();
      const smid = (sr.top + sr.bottom) / 2;
      svgInfo = {
        midFromInner: +(smid - innerMid).toFixed(2),
        midFromEx: +(smid - exMid).toFixed(2),
        botFromBase: +(sr.bottom - p.base).toFixed(2),
      };
    }
    return {
      id,
      outerH: +br.height.toFixed(2),
      outerW: +br.width.toFixed(2),
      fontSize: cs.fontSize,
      fontFamily: cs.fontFamily,
      lineHeight: cs.lineHeight,
      cap: +p.cap.toFixed(2),
      ex: +p.ex.toFixed(2),
      capMidErr: +(capMid - innerMid).toFixed(2),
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
      "lbl-lower", "lbl-title", "req", "topic",
    ].map((id) => boxMetrics(id)),
    headers: {
      cardLower: boxMetrics("card-head-lower", ".actor-name"),
      cardLowerBaseDelta: baselineDelta("card-head-lower", ".actor-name", ".github-pull-age"),
      cardBadge: boxMetrics("card-head-badge", ".actor-name"),
      cardBadgeBaseDelta: baselineDelta("card-head-badge", ".actor-name", ".github-pull-badge"),
      guideHead: boxMetrics("guide-head", ".github-pull-badge"),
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
  await chrome.send("Page.navigate", {
    url: `http://127.0.0.1:${server.address().port}/`,
  });
  await chrome.waitFor('document.readyState === "complete"');

  for (const theme of ["light", "dark"]) {
    for (const appFont of ["clean", "system"]) {
      await chrome.evaluate(`(() => {
        document.documentElement.dataset.theme = ${JSON.stringify(theme)};
        document.documentElement.dataset.appFont = ${JSON.stringify(appFont)};
        return document.fonts.ready.then(() => true);
      })()`);
      const m = await chrome.evaluate(PROBE);
      const label = `${theme}/${appFont}`;
      assert.deepEqual(missingAssets, [], `${label} missing static assets`);
      if (appFont === "clean") {
        assert(m.cleanFontLoaded, `${label} Source Sans 3 Variable did not load`);
      }

      for (const b of m.badges) {
        assert(
          Math.abs(b.capMidErr) <= 0.35,
          `${label} ${b.id}: capMidErr ${b.capMidErr}px exceeds 0.35px`,
        );
        if (b.svg) {
          const expectedMidFromEx = -(b.cap - b.ex) / 4;
          assert(
            Math.abs(b.svg.midFromInner) <= 1.0,
            `${label} ${b.id}: icon midFromInner ${b.svg.midFromInner}px exceeds 1.0px`,
          );
          assert(
            Math.abs(b.svg.midFromEx - expectedMidFromEx) <= 0.35,
            `${label} ${b.id}: icon midFromEx ${b.svg.midFromEx}px differs from (cap-ex)/4 (${expectedMidFromEx.toFixed(2)}px)`,
          );
          assert(
            b.svg.botFromBase > 0,
            `${label} ${b.id}: icon should extend below baseline (${b.svg.botFromBase}px)`,
          );
        }
      }

      const req = m.badges.find((b) => b.id === "req");
      const topic = m.badges.find((b) => b.id === "topic");
      assert.equal(req.outerH, 16, `${label} .github-pull-required height`);
      assert.equal(req.fontSize, "12px", `${label} .github-pull-required font-size`);
      assert.equal(topic.outerH, 16, `${label} .repo-pulse-topic height`);

      // Bordered card and bar headers: centered text, matching baselines, centered avatar.
      for (const [name, h] of [
        ["cardLower", m.headers.cardLower],
        ["cardBadge", m.headers.cardBadge],
        ["guideHead", m.headers.guideHead],
        ["diffBar", m.headers.diffBar],
      ]) {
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
      assert.equal(m.monoBadge.fontFamily, m.bodyFont, `${label} .file-header-badge inherits mono`);
      assert.equal(
        m.monoBadge.outerH,
        fhTitle.outerH,
        `${label} .file-header-badge inherits parent line-height`,
      );
      passes += 1;
    }
  }
  console.log(`badge alignment in Chrome: ${passes} passes passed`);
} finally {
  await chrome?.close();
  await new Promise((resolve) => server.close(resolve));
}
