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
  <div class="row" id="tiers">
    <span class="file-header-badge file-header-badge-compact badge-running" id="fh-compact">New</span>
    <span class="git-ref git-ref-local" id="ref-compact"><span class="git-ref-label">main</span></span>
    <span class="git-ref git-ref-local git-ref-standard" id="ref-standard"><span class="git-ref-label">main</span></span>
    <span class="git-ref git-ref-local" id="ref-compact-desc"><span class="git-ref-label">fix/buggy_pipe</span></span>
    <span class="git-ref git-ref-local git-ref-standard" id="ref-standard-desc"><span class="git-ref-label">fix/buggy_pipe</span></span>
    <details class="github-pull-stack-disclosure"><summary class="btn github-pull-stack-trigger disclosure-toggle" id="stack-trigger"><span class="github-pull-stack-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2 2 7l10 5 10-5-10-5z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/></svg></span><span class="github-pull-stack-position">12/12</span></summary></details>
    <span class="chip-group counterpart-group" id="cp-group"><a class="chip counterpart-open"><span class="counterpart-label">View on GitHub</span></a></span>
    <button type="button" class="btn table-live-pill" id="live-pill">Live</button>
    <a href="#checks" id="clickable-checks-link"><span class="file-header-badge github-pull-badge github-pull-tone" id="clickable-checks-badge" data-tone="danger">Checks failing</span></a>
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
          svgMidErr: +((svg.top + svg.bottom) / 2 - innerMid).toFixed(2),
          capMidErr: +(pos.base - pos.cap / 2 - innerMid).toFixed(2),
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
        if (appFont === "clean" || name === ".git-ref-standard descender") {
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
      assert.equal(m.tiers.stackTrigger.h, 20, `${label} .github-pull-stack-trigger height`);
      assert.equal(m.tiers.stackTrigger.svgW, 12, `${label} stack trigger icon width`);
      assert.equal(m.tiers.stackTrigger.svgH, 12, `${label} stack trigger icon height`);
      assert.equal(
        m.tiers.stackTrigger.svgTranslate,
        "none",
        `${label} stack trigger icon translate should be none`,
      );
      assert(
        Math.abs(m.tiers.stackTrigger.svgMidErr) <= 0.5,
        `${label} stack trigger icon center offset ${m.tiers.stackTrigger.svgMidErr}px`,
      );
      assert(
        Math.abs(m.tiers.stackTrigger.capMidErr) <= 0.5,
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
      passes += 1;
    }
  }
  console.log(`badge alignment in Chrome: ${passes} passes passed`);
} finally {
  await chrome?.close();
  await new Promise((resolve) => server.close(resolve));
}
