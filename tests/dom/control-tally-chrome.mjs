// Live headless-Chrome invariant checks for inline control tallies inside tabs
// (`.tab-btn`) and segmented choosers / filter chips (`.chip`) across both font sets
// (Clean / System) and both themes (light / dark).
//
// docs/design-system.md, "Control Tallies":
// - Every label-to-tally horizontal pixel gap resolves to `--control-tally-gap`
//   uniformly across 1-digit, 2-digit, and 4-digit counts (`<= 1px` tolerance and
//   `<= 1px` spread between shortest and longest counts).
// - Inactive controls paint label and tally in the same `--muted` ink; active/selected
//   controls highlight the label (`--text` on tabs, `--link` on chips) while the tally
//   stays `--muted`.
// - Pending tallies (`.control-tally.tally-pending`) keep a compact shimmer width at the
//   same `--control-tally-gap` offset, and empty non-pending tallies collapse to 0 px.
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

const HTML = `<!doctype html>
<html data-theme="light">
<head>
<meta charset="utf-8">
<link rel="stylesheet" href="/kpress/css/style-tokens.css">
<link rel="stylesheet" href="/src/metabrowser/static/styles.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/github/styles.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/folder/activity.css">
<script>window.metabrowser = {};</script>
<script src="/src/metabrowser/static/filter-controls.js"></script>
<style>
  body { display: block; overflow: auto; padding: 24px; background: var(--bg); color: var(--text); font-family: var(--font-sans); }
  .section { margin-bottom: 16px; }
</style>
</head>
<body>
  <div class="section tree-pane" id="sidebar-tree-pane">
    <div class="nav-toolbar" id="nav-toolbar-pulls" data-nav-toolbar="pulls"></div>
    <div class="nav-toolbar" id="nav-toolbar-issues" data-nav-toolbar="issues"></div>
  </div>
  <div class="section nav-toolbar" id="nav-toolbar-pulls-wide">
    <div class="github-pulls-filters nav-toolbar-row" id="pulls-filters"></div>
  </div>
  <div class="section nav-toolbar" id="nav-toolbar-pending">
    <div class="github-pulls-filters nav-toolbar-row" id="pending-filters"></div>
  </div>
  <div class="section">
    <div class="tab-bar view-header-tabs" id="list-tabs" role="tablist">
      <button type="button" class="tab-btn active" id="lt-open" role="tab" aria-selected="true"><span>Open</span><span class="control-tally github-pulls-filter-count"> 23</span></button>
      <button type="button" class="tab-btn" id="lt-closed" role="tab" aria-selected="false"><span>Closed</span><span class="control-tally github-pulls-filter-count"> 1,237</span></button>
      <button type="button" class="tab-btn" id="lt-all" role="tab" aria-selected="false"><span>All</span><span class="control-tally github-pulls-filter-count"> 1,307</span></button>
      <button type="button" class="tab-btn" id="lt-one" role="tab" aria-selected="false"><span>Draft</span><span class="control-tally github-pulls-filter-count"> 5</span></button>
    </div>
  </div>
  <div class="section github-pull">
    <div class="tab-bar" id="pr-tabs" role="tablist">
      <a class="tab-btn active" id="pt-conv" role="tab" aria-selected="true" data-count="23">Conversation</a>
      <a class="tab-btn" id="pt-changes" role="tab" aria-selected="false" data-count="1,237">Changes</a>
      <a class="tab-btn" id="pt-checks" role="tab" aria-selected="false" data-count="5">Checks</a>
      <a class="tab-btn" id="pt-docs" role="tab" aria-selected="false">Docs</a>
      <a class="tab-btn" id="pt-empty" role="tab" aria-selected="false" data-count="">Empty</a>
    </div>
  </div>
  <div class="section" id="activity-chips"></div>
  <div class="section" id="multi-chips"></div>
  <script>
    const fc = window.metabrowser.filterControls;
    function mountSidebarChooser(toolbarId, key, counts) {
      const toolbar = document.getElementById(toolbarId);
      const filters = document.createElement("div");
      filters.className = "github-pulls-filters nav-toolbar-row";
      filters.innerHTML = fc.groupHtml({
        key,
        select: "one",
        layout: "joined",
        label: "Show",
        options: [
          { value: "open", label: "Open" },
          { value: "closed", label: "Closed" },
          { value: "all", label: "All" },
        ],
        value: "open",
      });
      for (const chip of filters.querySelectorAll("button.chip")) {
        const tally = document.createElement("span");
        tally.className = "control-tally";
        tally.setAttribute("aria-hidden", "true");
        tally.textContent = counts[chip.dataset.chipValue];
        chip.append(tally);
      }
      toolbar.replaceChildren(filters);
      fc.bind(filters, {});
      return filters;
    }
    const sidebarCounts = { open: " 16", closed: " 1,428", all: " 1,444" };
    mountSidebarChooser("nav-toolbar-pulls", "github-pulls-filter", sidebarCounts);
    mountSidebarChooser("nav-toolbar-issues", "issues-filter", sidebarCounts);

    const pullsHost = document.getElementById("pulls-filters");
    pullsHost.innerHTML = fc.groupHtml({
      key: "pulls-filter",
      select: "one",
      layout: "joined",
      label: "Show",
      options: [
        { value: "open", label: "Open" },
        { value: "closed", label: "Closed" },
        { value: "all", label: "All" },
        { value: "draft", label: "Draft" },
      ],
      value: "open",
    });
    const pullsCounts = { open: " 23", closed: " 1,237", all: " 1,307", draft: " 5" };
    for (const chip of pullsHost.querySelectorAll("button.chip")) {
      const tally = document.createElement("span");
      tally.className = "control-tally";
      tally.setAttribute("aria-hidden", "true");
      tally.textContent = pullsCounts[chip.dataset.chipValue];
      chip.append(tally);
    }

    const pendingHost = document.getElementById("pending-filters");
    pendingHost.innerHTML = fc.groupHtml({
      key: "pending-filter",
      select: "one",
      layout: "joined",
      label: "Pending",
      options: [
        { value: "pending", label: "Open" },
        { value: "empty", label: "Closed" },
        { value: "hidden", label: "Hidden" },
      ],
      value: "pending",
    });
    for (const chip of pendingHost.querySelectorAll("button.chip")) {
      const tally = document.createElement("span");
      if (chip.dataset.chipValue === "pending") {
        tally.className = "control-tally tally-pending tally-pending-narrow";
      } else if (chip.dataset.chipValue === "hidden") {
        tally.className = "control-tally";
        tally.textContent = " 99";
        tally.hidden = true;
      } else {
        tally.className = "control-tally";
      }
      tally.setAttribute("aria-hidden", "true");
      chip.append(tally);
    }

    document.getElementById("activity-chips").innerHTML = fc.groupHtml({
      key: "activity-kind",
      select: "one",
      layout: "wrap",
      label: "Filter activity by kind",
      className: "folder-activity-kind-group",
      options: [
        { value: "all", label: "All", tally: "1,307", className: "folder-activity-kind-chip" },
        { value: "pulls", label: "Pulls", tally: 23, className: "folder-activity-kind-chip" },
        { value: "issues", label: "Issues", tally: 5, className: "folder-activity-kind-chip" },
        { value: "reviews", label: "Reviews", className: "folder-activity-kind-chip" },
      ],
      value: "all",
    });

    document.getElementById("multi-chips").innerHTML = fc.groupHtml({
      key: "log-kind",
      select: "many",
      layout: "wrap",
      label: "Filter agent log by kind",
      options: [
        { value: "user", label: "User", tally: 23 },
        { value: "assistant", label: "Assistant", tally: 1237 },
        { value: "tool", label: "Tool", tally: 5 },
      ],
      value: ["user", "tool"],
    });
  </script>
</body>
</html>`;

const MIME = {
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
  ".svg": "image/svg+xml",
};

const server = http.createServer((req, res) => {
  const url = (req.url || "/").split("?")[0];
  if (url === "/") {
    res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
    res.end(HTML);
    return;
  }
  const file = url.startsWith("/kpress/")
    ? path.join(kpress, url.slice("/kpress/".length))
    : path.join(repo, url.slice(1));
  if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) {
    res.writeHead(404);
    res.end();
    return;
  }
  const ext = path.extname(file);
  res.writeHead(200, { "content-type": MIME[ext] || "application/octet-stream" });
  res.end(fs.readFileSync(file));
});

const MEASURE = `(() => {
  function textRangeRect(node, start, end) {
    const r = document.createRange();
    r.setStart(node, start);
    r.setEnd(node, end);
    return r.getBoundingClientRect();
  }
  function probeColor(varName) {
    const p = document.createElement("span");
    p.style.color = "var(" + varName + ")";
    document.body.append(p);
    const c = getComputedStyle(p).color;
    p.remove();
    return c;
  }
  function probePx(varName) {
    const p = document.createElement("span");
    p.style.marginLeft = "var(" + varName + ")";
    document.body.append(p);
    const px = parseFloat(getComputedStyle(p).marginLeft);
    p.remove();
    return px;
  }
  function measureControlWithSpan(btn) {
    const span = btn.querySelector(".control-tally");
    let labelRect;
    if (btn.firstChild.nodeType === Node.TEXT_NODE) {
      const text = btn.firstChild.textContent;
      labelRect = textRangeRect(btn.firstChild, 0, text.trimEnd().length);
    } else {
      labelRect = btn.firstChild.getBoundingClientRect();
    }
    const tallyBox = span.getBoundingClientRect();
    const numNode = span.firstChild;
    const raw = numNode ? numNode.textContent : "";
    const trimmedStart = raw.length - raw.trimStart().length;
    const numRect = numNode ? textRangeRect(numNode, trimmedStart, raw.length) : tallyBox;
    const selected =
      btn.classList.contains("active") ||
      btn.getAttribute("aria-checked") === "true" ||
      btn.getAttribute("aria-pressed") === "true";
    return {
      text: btn.textContent,
      selected,
      gapPx: +(numRect.left - labelRect.right).toFixed(2),
      spanGapPx: +(tallyBox.left - labelRect.right).toFixed(2),
      baselineDeltaPx: +Math.abs(numRect.bottom - labelRect.bottom).toFixed(2),
      labelColor: getComputedStyle(btn).color,
      tallyColor: getComputedStyle(span).color,
      tallyWidth: +tallyBox.width.toFixed(2),
      fontVariantNumeric: getComputedStyle(span).fontVariantNumeric,
    };
  }
  function measureDataCountTab(a) {
    const labelRect = textRangeRect(a.firstChild, 0, a.firstChild.textContent.length);
    const tabRect = a.getBoundingClientRect();
    const style = getComputedStyle(a);
    const afterStyle = getComputedStyle(a, "::after");
    // Measure exact rendered width of the count text in the same font with normal tracking.
    const probe = document.createElement("span");
    probe.style.cssText = [
      "position:fixed",
      "visibility:hidden",
      "font-family:" + style.fontFamily,
      "font-size:" + style.fontSize,
      "font-weight:" + style.fontWeight,
      "font-variant-numeric:" + afterStyle.fontVariantNumeric,
      "letter-spacing:" + afterStyle.letterSpacing,
      "white-space:nowrap",
    ].join(";");
    probe.textContent = a.getAttribute("data-count");
    document.body.append(probe);
    const countWidth = probe.getBoundingClientRect().width;
    probe.remove();
    const paddingRight = parseFloat(style.paddingRight);
    const tallyLeft = tabRect.right - paddingRight - countWidth;
    return {
      text: a.textContent + " " + a.getAttribute("data-count"),
      selected: a.classList.contains("active"),
      gapPx: +(tallyLeft - labelRect.right).toFixed(2),
      marginStartPx: +parseFloat(afterStyle.marginInlineStart).toFixed(2),
      labelColor: style.color,
      tallyColor: afterStyle.color,
      content: afterStyle.content,
      fontVariantNumeric: afterStyle.fontVariantNumeric,
    };
  }

  const pendingChip = document.querySelector('#pending-filters [data-chip-value="pending"]');
  const emptyChip = document.querySelector('#pending-filters [data-chip-value="empty"]');
  const hiddenChip = document.querySelector('#pending-filters [data-chip-value="hidden"]');
  const pendingLabelRect = textRangeRect(
    pendingChip.firstChild,
    0,
    pendingChip.firstChild.textContent.trimEnd().length,
  );
  const pendingSpanRect = pendingChip.querySelector(".control-tally").getBoundingClientRect();
  const emptySpanRect = emptyChip.querySelector(".control-tally").getBoundingClientRect();
  const hiddenSpanRect = hiddenChip.querySelector(".control-tally").getBoundingClientRect();

  const prConvLabel = textRangeRect(
    document.getElementById("pt-conv").firstChild,
    0,
    document.getElementById("pt-conv").firstChild.textContent.length,
  );
  const prDocsLabel = textRangeRect(
    document.getElementById("pt-docs").firstChild,
    0,
    document.getElementById("pt-docs").firstChild.textContent.length,
  );
  const prEmptyEl = document.getElementById("pt-empty");
  const prEmptyLabel = textRangeRect(
    prEmptyEl.firstChild,
    0,
    prEmptyEl.firstChild.textContent.length,
  );
  const prEmptyStyle = getComputedStyle(prEmptyEl);
  const prEmptyTrailingPx = +(
    prEmptyEl.getBoundingClientRect().right -
    parseFloat(prEmptyStyle.paddingRight) -
    prEmptyLabel.right
  ).toFixed(2);
  const actTallied = document.querySelector('#activity-chips [data-chip-value="pulls"]');
  const actUntallied = document.querySelector('#activity-chips [data-chip-value="reviews"]');
  const actTalliedLabel = textRangeRect(
    actTallied.firstChild,
    0,
    actTallied.firstChild.textContent.trimEnd().length,
  );
  const actUntalliedLabel = textRangeRect(
    actUntallied.firstChild,
    0,
    actUntallied.firstChild.textContent.trimEnd().length,
  );

  function measureJoinedSidebarChooser(toolbarId) {
    const bar = document.getElementById(toolbarId);
    const group = bar.querySelector(".chip-group");
    const groupStyle = getComputedStyle(group);
    const groupRect = group.getBoundingClientRect();
    const chips = [...group.querySelectorAll("button.chip")].map((btn) => {
      const rect = btn.getBoundingClientRect();
      const cs = getComputedStyle(btn);
      return {
        value: btn.dataset.chipValue,
        text: btn.textContent,
        left: +rect.left.toFixed(2),
        right: +rect.right.toFixed(2),
        top: +rect.top.toFixed(2),
        height: +rect.height.toFixed(2),
        width: +rect.width.toFixed(2),
        borderTopWidth: cs.borderTopWidth,
        borderLeftWidth: cs.borderLeftWidth,
        borderTopLeftRadius: parseFloat(cs.borderTopLeftRadius),
        borderBottomRightRadius: parseFloat(cs.borderBottomRightRadius),
      };
    });
    const adjacentGaps = chips.slice(1).map((c, i) => +(c.left - chips[i].right).toFixed(2));
    return {
      dataFit: group.getAttribute("data-fit"),
      groupBorderTopWidth: groupStyle.borderTopWidth,
      groupRadiusPx: parseFloat(groupStyle.borderTopLeftRadius),
      groupWidth: +groupRect.width.toFixed(2),
      adjacentGaps,
      chips,
      tallies: [...group.querySelectorAll("button.chip")].map(measureControlWithSpan),
    };
  }

  return {
    tokens: {
      gapPx: probePx("--control-tally-gap"),
      muted: probeColor("--muted"),
      text: probeColor("--text"),
      link: probeColor("--link"),
    },
    sidebarPulls: measureJoinedSidebarChooser("nav-toolbar-pulls"),
    sidebarIssues: measureJoinedSidebarChooser("nav-toolbar-issues"),
    pullsChooser: [...document.querySelectorAll("#pulls-filters button.chip")].map(
      measureControlWithSpan,
    ),
    listTabs: [...document.querySelectorAll("#list-tabs button.tab-btn")].map(
      measureControlWithSpan,
    ),
    prTabs: [...document.querySelectorAll('#pr-tabs a.tab-btn[data-count]:not([data-count=""])')].map(
      measureDataCountTab,
    ),
    activityChips: [
      ...document.querySelectorAll("#activity-chips button.chip"),
    ]
      .filter((btn) => btn.querySelector(".control-tally"))
      .map(measureControlWithSpan),
    multiChips: [...document.querySelectorAll("#multi-chips button.chip")].map(
      measureControlWithSpan,
    ),
    untalliedParity: {
      prTabBaselineDeltaPx: +Math.abs(prConvLabel.bottom - prDocsLabel.bottom).toFixed(2),
      prEmptyAfterContent: getComputedStyle(prEmptyEl, "::after").content,
      prEmptyTrailingPx,
      activityChipBaselineDeltaPx: +Math.abs(
        actTalliedLabel.bottom - actUntalliedLabel.bottom,
      ).toFixed(2),
    },
    pending: {
      gapPx: +(pendingSpanRect.left - pendingLabelRect.right).toFixed(2),
      widthPx: +pendingSpanRect.width.toFixed(2),
      emptyWidthPx: +emptySpanRect.width.toFixed(2),
      hiddenWidthPx: +hiddenSpanRect.width.toFixed(2),
    },
  };
})()`;

const TOLERANCE_PX = 1.0;

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
let chrome;
let passes = 0;
let summary = null;
try {
  chrome = await launchChrome(process.env.CHROME_BIN, {
    profiles: process.env.CHROME_PROFILES,
    width: 1000,
    height: 700,
  });
  await chrome.send("Page.navigate", {
    url: `http://127.0.0.1:${server.address().port}/`,
  });
  await chrome.waitFor('document.readyState === "complete"');
  await chrome.evaluate("document.fonts.ready.then(() => true)");

  for (const theme of ["light", "dark"]) {
    for (const fontset of ["kpress", "system"]) {
      await chrome.evaluate(
        `(() => {
          document.documentElement.setAttribute("data-theme", ${JSON.stringify(theme)});
          if (${JSON.stringify(fontset)} === "system") {
            document.documentElement.setAttribute("data-app-font", "system");
          } else {
            document.documentElement.removeAttribute("data-app-font");
          }
          return document.fonts.ready.then(() => true);
        })()`,
      );
      await chrome.evaluate(
        `new Promise((resolve) => {
          void getComputedStyle(document.body).color;
          requestAnimationFrame(() => {
            for (const anim of document.getAnimations()) {
              if (anim instanceof CSSTransition) anim.finish();
            }
            requestAnimationFrame(() => resolve(true));
          });
        })`,
      );
      const m = await chrome.evaluate(MEASURE);
      const tag = `${theme}/${fontset}`;
      if (theme === "light" && fontset === "kpress") {
        summary = m;
      }

      const expectedGap = m.tokens.gapPx;
      assert(expectedGap > 0, `${tag}: --control-tally-gap must resolve to positive px`);

      const groups = [
        { name: "sidebarPulls", items: m.sidebarPulls.tallies, selectedInk: m.tokens.link },
        { name: "sidebarIssues", items: m.sidebarIssues.tallies, selectedInk: m.tokens.link },
        { name: "pullsChooser", items: m.pullsChooser, selectedInk: m.tokens.link },
        { name: "listTabs", items: m.listTabs, selectedInk: m.tokens.text },
        { name: "prTabs", items: m.prTabs, selectedInk: m.tokens.text },
        { name: "activityChips", items: m.activityChips, selectedInk: m.tokens.link },
        { name: "multiChips", items: m.multiChips, selectedInk: m.tokens.link },
      ];

      // Both Pulls and Issues sidebar `Open | Closed | All` choosers inside the default
      // 300 px `.tree-pane` must render as one joined segmented control: zero gap between
      // adjacent segments, single outer rounded border, no individual-pill border/radius
      // split, single row, and pixel-identical geometry between Pulls and Issues.
      for (const [sideName, chooser] of [
        ["sidebarPulls", m.sidebarPulls],
        ["sidebarIssues", m.sidebarIssues],
      ]) {
        assert.equal(
          chooser.dataFit,
          null,
          `${tag} ${sideName}: must remain joined (data-fit=null) at default 300px sidebar width`,
        );
        assert.equal(
          chooser.groupBorderTopWidth,
          "1px",
          `${tag} ${sideName}: outer .chip-group must draw the single 1px frame`,
        );
        assert(
          chooser.groupRadiusPx > 0,
          `${tag} ${sideName}: outer .chip-group must be rounded (got ${chooser.groupRadiusPx}px)`,
        );
        assert.equal(chooser.chips.length, 3, `${tag} ${sideName}: expected Open/Closed/All`);
        for (let i = 0; i < chooser.chips.length; i += 1) {
          const chip = chooser.chips[i];
          assert.equal(
            chip.borderTopWidth,
            "0px",
            `${tag} ${sideName} "${chip.text}": joined segment must not draw individual top border`,
          );
          assert.equal(
            chip.borderTopLeftRadius,
            0,
            `${tag} ${sideName} "${chip.text}": joined segment must not split into rounded pill`,
          );
          assert.equal(
            chip.borderBottomRightRadius,
            0,
            `${tag} ${sideName} "${chip.text}": joined segment must not split into rounded pill`,
          );
          assert.equal(
            chip.borderLeftWidth,
            i === 0 ? "0px" : "1px",
            `${tag} ${sideName} "${chip.text}": expected hairline interior divider on adjacent segments`,
          );
          assert(
            Math.abs(chip.top - chooser.chips[0].top) <= 0.5,
            `${tag} ${sideName} "${chip.text}": wrapped onto second line (${chip.top} vs ${chooser.chips[0].top})`,
          );
        }
        for (const gap of chooser.adjacentGaps) {
          assert(
            Math.abs(gap) <= 0.5,
            `${tag} ${sideName}: adjacent joined segments must meet with 0px gap (got ${gap}px)`,
          );
        }
      }
      assert(
        Math.abs(m.sidebarPulls.groupWidth - m.sidebarIssues.groupWidth) <= 0.5,
        `${tag}: Pulls (${m.sidebarPulls.groupWidth}px) and Issues (${m.sidebarIssues.groupWidth}px) choosers must have identical joined width`,
      );

      // Narrowing the sidebar to 180 px must wrap BOTH Pulls and Issues cleanly to cluster,
      // and widening back to default 300 px must restore BOTH to joined.
      const narrowWrap = await chrome.evaluate(`(async () => {
        const pane = document.getElementById("sidebar-tree-pane");
        const step = () => new Promise((r) => {
          let k = 4;
          const next = () => (--k ? requestAnimationFrame(next) : r());
          requestAnimationFrame(next);
        });
        pane.style.width = "180px";
        await step();
        const narrow = {
          pulls: document.querySelector("#nav-toolbar-pulls .chip-group").getAttribute("data-fit"),
          issues: document.querySelector("#nav-toolbar-issues .chip-group").getAttribute("data-fit"),
        };
        pane.style.width = "";
        await step();
        const restored = {
          pulls: document.querySelector("#nav-toolbar-pulls .chip-group").getAttribute("data-fit"),
          issues: document.querySelector("#nav-toolbar-issues .chip-group").getAttribute("data-fit"),
        };
        return { narrow, restored };
      })()`);
      assert.deepEqual(
        narrowWrap,
        { narrow: { pulls: "wrap", issues: "wrap" }, restored: { pulls: null, issues: null } },
        `${tag}: both Pulls and Issues must wrap at 180px and restore to joined at default 300px`,
      );

      for (const { name, items, selectedInk } of groups) {
        const gaps = items.map((item) => item.gapPx);
        const spread = Math.max(...gaps) - Math.min(...gaps);
        assert(
          spread <= TOLERANCE_PX,
          `${tag} ${name}: uneven tally gaps across short/long counts (spread=${spread.toFixed(2)}px): ${JSON.stringify(items)}`,
        );
        for (const item of items) {
          assert(
            Math.abs(item.gapPx - expectedGap) <= TOLERANCE_PX,
            `${tag} ${name} "${item.text}": gap ${item.gapPx}px != --control-tally-gap (${expectedGap}px)`,
          );
          assert(
            item.fontVariantNumeric.includes("tabular-nums"),
            `${tag} ${name} "${item.text}": lost tabular-nums (${item.fontVariantNumeric})`,
          );
          assert.equal(
            item.tallyColor,
            m.tokens.muted,
            `${tag} ${name} "${item.text}": tally color must stay --muted`,
          );
          if (item.selected) {
            assert.equal(
              item.labelColor,
              selectedInk,
              `${tag} ${name} "${item.text}": selected label must highlight`,
            );
            assert.notEqual(
              item.labelColor,
              item.tallyColor,
              `${tag} ${name} "${item.text}": selected label must differ from muted tally`,
            );
          } else {
            assert.equal(
              item.labelColor,
              item.tallyColor,
              `${tag} ${name} "${item.text}": unselected label and tally must share one color`,
            );
          }
          if (typeof item.baselineDeltaPx === "number") {
            assert(
              item.baselineDeltaPx <= TOLERANCE_PX,
              `${tag} ${name} "${item.text}": baseline shifted by ${item.baselineDeltaPx}px`,
            );
          }
        }
      }

      assert.equal(
        m.pullsChooser.map((x) => x.text).join("|"),
        "Open 23|Closed 1,237|All 1,307|Draft 5",
        `${tag}: pulls chooser textContent preserves semantic space`,
      );
      assert(
        m.pending.widthPx > 8 && m.pending.widthPx < 30,
        `${tag}: pending shimmer keeps compact width (got ${m.pending.widthPx}px)`,
      );
      assert(
        Math.abs(m.pending.gapPx - expectedGap) <= TOLERANCE_PX,
        `${tag}: pending shimmer gap ${m.pending.gapPx}px != ${expectedGap}px`,
      );
      assert.equal(m.pending.emptyWidthPx, 0, `${tag}: empty non-pending tally collapses to 0px`);
      assert.equal(m.pending.hiddenWidthPx, 0, `${tag}: [hidden] tally collapses to 0px`);
      assert(
        m.untalliedParity.prTabBaselineDeltaPx <= 0.5,
        `${tag}: tallied PR tab baseline shifted vs untallied sibling by ${m.untalliedParity.prTabBaselineDeltaPx}px`,
      );
      assert.equal(
        m.untalliedParity.prEmptyAfterContent,
        "none",
        `${tag}: empty data-count="" must not generate ::after pseudo-element`,
      );
      assert(
        Math.abs(m.untalliedParity.prEmptyTrailingPx) <= 1.0,
        `${tag}: empty data-count="" left ${m.untalliedParity.prEmptyTrailingPx}px trailing gap`,
      );
      assert(
        m.untalliedParity.activityChipBaselineDeltaPx <= 0.5,
        `${tag}: tallied chip baseline shifted vs untallied sibling by ${m.untalliedParity.activityChipBaselineDeltaPx}px`,
      );

      passes += 1;
    }
  }
} finally {
  if (chrome) {
    await chrome.close();
  }
  server.close();
}

if (process.env.PRINT_CONTROL_TALLY_SUMMARY === "1" && summary) {
  process.stderr.write(`${JSON.stringify(summary, null, 2)}\n`);
}
process.stdout.write(`control tallies in Chrome: ${passes} passes passed\n`);
