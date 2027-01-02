// The navigation metadata line under each main tab, laid out by headless Chrome against a
// live `metab` server: the Files totals, the Commits tally, the Pulls count, and the
// separate bottom operation status, in the states each one passes through.
//
//   CHROME_BIN=... CHROME_PROFILES=<dir> GH_HOLD=<file> GH_SCENARIO=<file> GH_BIN=<file> \
//     node tests/dom/nav-metadata-chrome.mjs <server base URL>
//
// tests/test_nav_metadata_chrome.py serves a checkout of the GitHub stand-in with a fake
// `gh` (GH_BIN, the only gh on the server's PATH) that waits while GH_HOLD exists and
// answers from GH_SCENARIO. This script rewrites the scenario to make the next refresh
// fail, and finally takes the fake's execute bit away, so the server finds no gh at all.
// The test owns the profile directory and stops this process's whole group, Chrome
// included, however the run ends (tests/process_group.py).
//
// The three were three recipes: 13px text 6px under the Files filters, 13px text centred
// in the Commits toolbar slot, and 12px muted text hard against the Pulls filters' rule.
// They are one component, `.nav-metadata` (docs/design-system.md, "Navigation Metadata
// Line"), and what that promises is layout, which only a browser computes. In every state
// below, at the default pane width and at a wide one: every line has one type and inset,
// the first line sits the same distance under the rule above it on every tab, the last the
// same distance over the rule under it, a pending tally sits where its figures will, and a
// band is its lines and nothing else. At the wide width, where every state's text fits on
// its lines, each tab's band is one height in every state; the Files split wraps as it
// should, and operation remedies wrap in their own bottom slot. In a narrow pane the Pulls count is cut
// short on its one line. And in a pane too narrow for it, the Commits tally, which stands in
// the toolbar slot, wraps between its phrases at its own line height, as the tab bar over
// it wraps between its tabs (docs/design-system.md, "Navigation Toolbars Wrap"), held to
// that rule by tests/dom/nav-toolbar-wrap.mjs at every width from the narrowest. Over all of
// it the navigation's header holds still in every state on every tab: the navigation's
// Refresh is there under every tab from the first paint.
//
// The states are the real ones where the running app can reach them, and otherwise the
// markup the production code writes: the server's own Commits slot, read from the page it
// serves; the class and text git-panel.js and app.js give the failed tally and the Files
// remarks, read from their source; and `treeSummaryHtml`, which the page itself calls.
//
// Each step writes `phase <name> <ms since start>` to stderr, so a slow run says where.
import fs from "node:fs";
import path from "node:path";
import { launchChrome, switchFontsetExpr } from "./chrome-session.mjs";
import { judge, linesOf, NARROWEST, SWEEP, WIDTHS } from "./nav-toolbar-wrap.mjs";

const [base] = process.argv.slice(2);
const { GH_HOLD: HOLD, GH_SCENARIO: SCENARIO, GH_BIN } = process.env;
if (!base || !HOLD || !SCENARIO || !GH_BIN || !process.env.CHROME_BIN) {
  throw new Error(
    "usage: CHROME_BIN CHROME_PROFILES GH_HOLD GH_SCENARIO GH_BIN nav-metadata-chrome.mjs <base URL>",
  );
}
const STATIC = path.resolve(import.meta.dirname, "../../src/metabrowser/static");
const started = Date.now();
const phase = (name) => process.stderr.write(`phase ${name} ${Date.now() - started}\n`);
// Text positions are fractional; under half a pixel is not a different place.
const TOLERANCE_PX = 0.5;
// Wide enough that every state's text, the longest remedy included, is one line; and
// narrower than the stand-in's count, "102 pull requests · 100 open", which must keep to its line.
const WIDE_PX = 720;
const NARROW_PX = 120;
// Each wait's bound: a paint, or a fake `gh` refresh of the stand-in's catalog, which takes
// a second or two on a loaded machine. Chrome's start is bounded in chrome-session.mjs.
const STEP_MS = 30000;

const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
};
const near = (a, b) => Math.abs(a - b) <= TOLERANCE_PX;

/** A class string or text the production source writes, read from it. */
function sourceString(file, pattern) {
  const match = pattern.exec(fs.readFileSync(path.join(STATIC, file), "utf8"));
  if (!match) {
    throw new Error(`${file}: ${pattern} not found`);
  }
  return match[1];
}
const FAILED_TALLY = sourceString("git-panel.js", /failed\.className = "([^"]+)";/);
const SELECTION_NOTE = sourceString("app.js", /note\.className = "(tree-selection-note[^"]*)";/);
const STALE_NOTE = sourceString("app.js", /note\.className = "(recent-stale-note[^"]*)";/);
const STALE_TEXT = sourceString("app.js", /"(Recent files may be out of date; retrying…)"/);

// In the page: the visible metadata lines of the tab in front, as one band, with the edge
// above it and the rule under its last line. The edge above is the toolbar's rule when the
// band stands under it; in the toolbar slot it is the foot of what stands over the slot:
// the revision row, which a checkout shows over Files and Commits alike, or else the tab
// bar's rule.
const BAND = `(() => {
  const visible = (el) => el.getClientRects().length > 0;
  const lines = [...document.querySelectorAll(".nav-metadata")].filter(visible);
  if (lines.length === 0) return null;
  const toolbar = [...document.querySelectorAll("[data-nav-toolbar]")].find(visible);
  const over = [document.querySelector(".nav-tab-bar"), document.getElementById("nav-source-ref")]
    .filter((el) => el && visible(el))
    .at(-1);
  const inToolbar = lines[0].closest(".nav-toolbar") !== null;
  const above = (inToolbar ? over : toolbar).getBoundingClientRect().bottom;
  const pane = document.querySelector(".tree-pane").getBoundingClientRect();
  const px = (value) => parseFloat(value) || 0;
  const described = lines.map((el) => {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    const contentTop = r.top + px(cs.borderTopWidth) + px(cs.paddingTop);
    const contentBottom = r.bottom - px(cs.borderBottomWidth) - px(cs.paddingBottom);
    const range = document.createRange();
    range.selectNodeContents(el);
    const glyphs = [...range.getClientRects()].filter((g) => g.width > 0 && g.height > 0);
    // Where a pending tally's middle sits in its line box, as a share of the line.
    const shimmers = [...el.querySelectorAll(".tally-pending")].map((shimmer) => {
      const s = shimmer.getBoundingClientRect();
      return (s.top + s.height / 2 - contentTop) / px(cs.lineHeight);
    });
    return {
      cls: el.className,
      text: el.textContent.replace(/\\s+/g, " ").trim(),
      // What the line reads as laid out: each item of the flex line is a run of its own.
      innerText: el.innerText,
      // A count summary's numbers, each with its weight and the display of what holds it
      // ("Count Summaries Bold Their Numbers"): inline in one item, never an item itself.
      numbers: [...el.querySelectorAll(".summary-number")].map((number) => ({
        text: number.textContent,
        weight: getComputedStyle(number).fontWeight,
        within: getComputedStyle(number.parentElement).display,
      })),
      note: el.classList.contains("nav-metadata-note"),
      fontSize: cs.fontSize,
      fontWeight: cs.fontWeight,
      fontFamily: cs.fontFamily,
      lineHeight: px(cs.lineHeight),
      color: cs.color,
      columnGap: cs.columnGap,
      contentTop,
      contentBottom,
      lines: Math.round((contentBottom - contentTop) / px(cs.lineHeight)),
      textLeft: glyphs.length ? Math.min(...glyphs.map((g) => g.left)) - pane.left : null,
      shimmers,
    };
  });
  const first = described[0];
  const last = described[described.length - 1];
  // The rule under the band: the slot's own when the band stands in it.
  const under = inToolbar ? toolbar : lines[lines.length - 1];
  const ruleWidth = parseFloat(getComputedStyle(under).borderBottomWidth) || 0;
  const ruleTop = under.getBoundingClientRect().bottom - ruleWidth;
  return {
    inToolbar,
    lines: described,
    ruleWidth,
    above: first.contentTop - above,
    below: ruleTop - last.contentBottom,
    height: ruleTop + ruleWidth - above,
  };
})()`;

// In the page: each rule between the navigation's sections that is on screen (the tab
// bar's, the toolbar's in front, and a band's under its last line) as far as it paints,
// its ends against the pane's own edges inside its border. The tree's scroller reserves
// its scrollbar's gutter (`scrollbar-gutter: stable`) and clips what it holds at its
// padding box, so a line inside it painted its rule short of the pane's right edge by
// --scrollbar-width in a 300 px pane, wherever the tree was scrolled and whether or not
// it overflowed.
const RULES = `(() => {
  const pane = document.querySelector(".tree-pane");
  const box = pane.getBoundingClientRect();
  const style = getComputedStyle(pane);
  const left = box.left + parseFloat(style.borderLeftWidth);
  const right = box.right - parseFloat(style.borderRightWidth);
  const scroller = document.getElementById("tree-content");
  const clip = scroller.getBoundingClientRect().left + scroller.clientLeft + scroller.clientWidth;
  const ruled = (el) =>
    el.getClientRects().length > 0 && parseFloat(getComputedStyle(el).borderBottomWidth) > 0;
  return {
    overflows: scroller.scrollHeight > scroller.clientHeight,
    rules: [...pane.querySelectorAll(".nav-tab-bar, [data-nav-toolbar], .nav-metadata")]
      .filter(ruled)
      .map((el) => {
        const r = el.getBoundingClientRect();
        const held = scroller.contains(el);
        return {
          cls: el.className,
          held,
          left: r.left - left,
          right: right - (held ? Math.min(r.right, clip) : r.right),
        };
      }),
  };
})()`;
// The pane's heights each tab's rules are read at: the window's, where the stand-in's tree
// fits, and one short enough that every tab's content overflows its scroller.
const SHORT_PANE_PX = 220;

// In the page: the navigation's header, which no tab and no state moves: each box in it, and
// whether the navigation's Cloud Status trigger (`#nav-network-btn`, which hosts Refresh
// inside its popover) shows from the first paint.
const HEADER = `(() => {
  const round = (value) => Math.round(value * 100) / 100;
  const at = (el) => {
    const r = el.getBoundingClientRect();
    return { left: round(r.left), top: round(r.top), width: round(r.width), height: round(r.height) };
  };
  const network = document.getElementById("nav-network-btn");
  return {
    boxes: [...document.querySelector(".app-header").children]
      .filter((el) => el.getClientRects().length > 0)
      .map((el) => [el.id || el.className, at(el)]),
    shown: network !== null && getComputedStyle(network).visibility === "visible",
  };
})()`;

const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles: process.env.CHROME_PROFILES,
  width: 1280,
  height: 900,
});
// Each state's band at the default pane width, and at the wide one.
const bands = {};
const wide = {};
// Each state's header, at the default pane width.
const headers = {};
// Each state's rules, at the narrowest, default, and wide panes, at the window's height and
// a short one.
const rules = [];
let narrowCount = null;
try {
  phase("chrome");
  const evaluate = chrome.evaluate;
  const waitFor = (expression) => chrome.waitFor(expression, STEP_MS);
  const click = (selector) =>
    evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  const frames = () =>
    evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))");
  const paneWidth = async (px) => {
    await evaluate(`(() => {
      const pane = document.querySelector(".tree-pane");
      pane.style.width = ${JSON.stringify(px ? `${px}px` : "")};
      pane.style.minWidth = ${JSON.stringify(px === NARROW_PX ? "0" : "")};
      document.querySelector(".tree-content").scrollTop = 0;
    })()`);
    await frames();
  };
  // `setup`, an expression, puts a state in place in the same task as each read, so a live
  // repaint cannot land between them: the tree summary repaints itself when its counts or a
  // tree reload arrive (`paintTreeSummary` in app.js), and on a slow runner one replaced a
  // stubbed pending line before it was read (CI, 2026-11-23).
  const measure = async (name, setup = null) => {
    const read = setup === null ? BAND : `(${setup}, ${BAND})`;
    await paneWidth(null);
    bands[name] = await evaluate(read);
    headers[name] = await evaluate(HEADER);
    await paneWidth(WIDE_PX);
    wide[name] = await evaluate(read);
    await paneWidth(null);
    check(`${name}: has a metadata line`, bands[name] !== null && wide[name] !== null);
    phase(name);
  };
  const measureRules = async (name) => {
    for (const height of [null, SHORT_PANE_PX]) {
      await evaluate(
        `document.querySelector(".tree-pane").style.height = ${JSON.stringify(height ? `${height}px` : "")}`,
      );
      for (const width of [NARROWEST + 1, null, WIDE_PX]) {
        await paneWidth(width);
        rules.push({
          name,
          width: width ?? "default",
          height: height ?? "window",
          ...(await evaluate(RULES)),
        });
      }
    }
    await evaluate(`document.querySelector(".tree-pane").style.height = ""`);
    await paneWidth(null);
    phase(`${name} rules`);
  };
  const connection = `document.querySelector("#nav-operational-status:not([hidden]) .operational-status:not([hidden])")?.textContent ?? ""`;
  const measureOperation = async (name) => {
    const originalTheme = await evaluate("document.documentElement.dataset.theme");
    for (const theme of ["light", "dark"]) {
      await evaluate(`document.documentElement.dataset.theme = ${JSON.stringify(theme)}`);
      for (const width of [180, WIDE_PX]) {
        await paneWidth(width);
        const status = await evaluate(`(() => {
          const host = document.getElementById("nav-operational-status");
          const scroller = document.getElementById("tree-content");
          const roots = [...host.children].filter((el) => !el.hidden);
          const root = roots[0];
          const box = host.getBoundingClientRect();
          const content = scroller.getBoundingClientRect();
          const before = box.top;
          scroller.scrollTop = scroller.scrollHeight;
          const result = {
            count: roots.length,
            separate: !scroller.contains(host),
            below: box.top >= content.bottom - ${TOLERANCE_PX},
            fixed: host.getBoundingClientRect().top === before,
            fits: root.scrollWidth <= root.clientWidth && box.height > 0,
            metadata: document.querySelectorAll("#nav-metadata-pulls .nav-metadata").length,
            advisories: host.querySelectorAll(".notice").length,
          };
          scroller.scrollTop = 0;
          return result;
        })()`);
        check(
          `${name}: ${theme} ${width}px separate fixed status fits`,
          status.count === 1 &&
            status.separate &&
            status.below &&
            status.fixed &&
            status.fits &&
            status.metadata === 1 &&
            status.advisories === 0,
          JSON.stringify(status),
        );
      }
    }
    await evaluate(`document.documentElement.dataset.theme = ${JSON.stringify(originalTheme)}`);
    await paneWidth(null);
  };
  const scenario = (failure) => {
    const answers = JSON.parse(fs.readFileSync(SCENARIO, "utf8"));
    answers.api_failure = failure;
    fs.writeFileSync(SCENARIO, JSON.stringify(answers));
  };
  // A panel that could not load: its band gives way to the alert, as the lines went with the
  // panel when they were its first rows, and shows again once the alert is gone (styles.css,
  // after `.nav-metadata-band`). `fail` puts the alert where the shell's failure does, and
  // returns how to take it away; each state reads whether the band is shown.
  const givesWay = (band, fail) =>
    evaluate(`(() => {
      const band = document.getElementById(${JSON.stringify(band)});
      const shown = () => band.childElementCount > 0 && getComputedStyle(band).display !== "none";
      const before = shown();
      const restore = (${fail})();
      const failed = shown();
      restore();
      return [before, failed, shown()];
    })()`);
  const afterSummary = (html) =>
    evaluate(
      `[...document.querySelectorAll("#nav-metadata-files .nav-metadata")].at(-1).insertAdjacentHTML("afterend", ${JSON.stringify(html)})`,
    );

  await chrome.send("Page.enable");
  await chrome.send("Page.navigate", { url: `${base}/view/` });
  await waitFor(`document.querySelector(".tree-summary .tree-summary-tracked") !== null`);
  await measure("files");
  await measureRules("files");
  const tallyRightAlign = [];
  for (const [label, height] of [
    ["non-overflowing", null],
    ["overflowing", SHORT_PANE_PX],
  ]) {
    await evaluate(
      `document.querySelector(".tree-pane").style.height = ${JSON.stringify(height ? `${height}px` : "")}`,
    );
    const sample = await evaluate(`(() => {
      const scroller = document.getElementById("tree-content");
      const summaryBytes = document.querySelector(".tree-summary .tree-summary-line > :last-child");
      const rowSize = document.querySelector("#tab-files .tree-item .tree-item-size");
      const expectedGutter = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--scrollbar-width"));
      if (!scroller || !summaryBytes || !rowSize) return null;
      const scrollerStyle = getComputedStyle(scroller);
      return {
        overflows: scroller.scrollHeight > scroller.clientHeight,
        gutter:
          scroller.offsetWidth -
          scroller.clientWidth -
          parseFloat(scrollerStyle.borderLeftWidth) -
          parseFloat(scrollerStyle.borderRightWidth),
        expectedGutter,
        summaryRight: Math.round(summaryBytes.getBoundingClientRect().right * 100) / 100,
        rowRight: Math.round(rowSize.getBoundingClientRect().right * 100) / 100,
      };
    })()`);
    tallyRightAlign.push({ label, sample });
  }
  await evaluate(`document.querySelector(".tree-pane").style.height = ""`);
  check(
    "files: right-aligned tally totals align flush with tree row sizes across non-overflowing and overflowing states (mb-fgca, mb-o81f)",
    tallyRightAlign.every(({ label, sample }) => {
      if (!sample) {
        return false;
      }
      const wantOverflow = label === "overflowing";
      return (
        sample.overflows === wantOverflow &&
        Math.abs(sample.gutter - sample.expectedGutter) <= 0.5 &&
        Math.abs(sample.summaryRight - sample.rowRight) <= 0.5
      );
    }),
    JSON.stringify(tallyRightAlign),
  );
  // The line as the inline first paint draws it, before its counts arrive, and as it
  // reads while the index is still being counted: the same words in the same type.
  const stubSummary = (args) =>
    `document.querySelector(".tree-summary").outerHTML = treeSummaryHtml(${args})`;
  await measure("files pending", stubSummary("null, null, null"));
  await evaluate(stubSummary("null, 12797, 413800000"));
  await measure("files counting", stubSummary("null, 12797, 413800000"));
  // A filter's remarks: muted lines of the same band.
  await evaluate(
    `_renderFilteredTally({recency: "all", types: "md", size: "all", showIgnored: true}, 2)`,
  );
  await measure("files filtered");
  await measureRules("files filtered");
  await afterSummary(
    `<div class="${SELECTION_NOTE}" role="status">docs is outside this filter.</div>`,
  );
  await measure("files selection outside");
  await evaluate(`document.querySelector(".tree-selection-note").remove()`);
  await afterSummary(`<div class="${STALE_NOTE}" role="status">${STALE_TEXT}</div>`);
  await measure("files recent stale");
  await evaluate(
    `document.querySelectorAll(".tree-summary-filtered, .recent-stale-note").forEach((n) => n.remove())`,
  );
  // Grouped or recency, the panel's alert (failGroupedTree's own); the tree's, the scroller's.
  const filesFailed = await givesWay(
    "nav-metadata-files",
    `() => {
      const panel = document.getElementById("tab-files");
      const kept = [...panel.childNodes];
      failGroupedTree("nav-metadata-chrome");
      return () => panel.replaceChildren(...kept);
    }`,
  );
  check(
    "files: the band gives way to the panel's alert",
    `${filesFailed}` === "true,false,true",
    filesFailed,
  );
  const treeFailed = await givesWay(
    "nav-metadata-files",
    `() => {
      const alert = document.createElement("div");
      alert.setAttribute("role", "alert");
      document.getElementById("tree-content").prepend(alert);
      return () => alert.remove();
    }`,
  );
  check(
    "files: the band gives way to the scroller's alert",
    `${treeFailed}` === "true,false,true",
    treeFailed,
  );
  // The band's shadow is over what the scroller holds, positioned rows too, and the toolbars,
  // whose menus open over it, are over the band.
  const stacking =
    await evaluate(`["nav-metadata-files", "nav-metadata-git", "nav-filter-bar", "nav-toolbar-git"].map(
    (id) => getComputedStyle(document.getElementById(id)).zIndex,
  )`);
  check(
    "the band stacks over the scroller and under the toolbars",
    `${stacking}` === "1,1,2,2",
    stacking,
  );

  // Contextual tab density (docs/design-system.md, "The Tab Bar"): run while on Files so
  // `#preview-pane > .tab-bar` is mounted. Inside both `tab-host` panes (`.tree-pane` and
  // `.preview-pane`), horizontal tab padding is compact in narrow panes, expands to
  // `--file-tab-padding-x` in wide panes, stays continuous inside nested inline-size
  // containers (registered `@property --tab-padding-x`), and keeps every nav tab row's
  // leading label pinned on `--pane-header-padding-x`.
  // `navigationController.start()` / `renderFile()` mounts `#preview-pane > .tab-bar`
  // asynchronously after `.tree-summary` lands, so wait for the main tab bar to commit.
  await waitFor(
    `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar .tab-btn') !== null`,
  );
  const tabDensity = await evaluate(
    `(() => {
    const navPane = document.querySelector(".tree-pane");
    const previewPane = document.getElementById("preview-pane");
    const savedNav = [navPane.style.width, navPane.style.minWidth];
    const savedPreview = [previewPane.style.flex, previewPane.style.width, previewPane.style.maxWidth];
    const rootStyle = getComputedStyle(document.documentElement);
    const compactPx = parseFloat(rootStyle.getPropertyValue("--tab-compact-padding-x"));
    const fullPx = parseFloat(rootStyle.getPropertyValue("--file-tab-padding-x"));
    const insetPx = parseFloat(rootStyle.getPropertyValue("--pane-header-padding-x"));
    const sampleNav = (widthPx) => {
      navPane.style.minWidth = "0";
      navPane.style.width = widthPx + "px";
      const bar = document.querySelector(".nav-tab-bar");
      const barLeft = bar.getBoundingClientRect().left;
      const barInsetPx = parseFloat(getComputedStyle(bar).getPropertyValue("--pane-header-padding-x"));
      const tabs = [...bar.querySelectorAll(".tab-btn")];
      const first = tabs[0];
      const firstStyle = getComputedStyle(first);
      const padLeft = parseFloat(firstStyle.paddingLeft);
      const padRight = parseFloat(firstStyle.paddingRight);
      const labelLeft = first.getBoundingClientRect().left + padLeft - barLeft;
      const firstTop = first.getBoundingClientRect().top;
      const wrappedFirst = tabs.find((el) => el.getBoundingClientRect().top > firstTop + 1) ?? null;
      const wrappedLabelLeft = wrappedFirst
        ? wrappedFirst.getBoundingClientRect().left +
          parseFloat(getComputedStyle(wrappedFirst).paddingLeft) -
          barLeft
        : null;
      return { insetPx: barInsetPx, padLeft, padRight, labelLeft, wrappedLabelLeft };
    };
    const narrow = sampleNav(180);
    const defaultWidth = sampleNav(300);
    const wide = sampleNav(520);
    navPane.style.width = savedNav[0];
    navPane.style.minWidth = savedNav[1];
    const mainTab = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar .tab-btn');
    const mainWide = mainTab
      ? {
          paneWidth: previewPane.clientWidth,
          padLeft: parseFloat(getComputedStyle(mainTab).paddingLeft),
          padRight: parseFloat(getComputedStyle(mainTab).paddingRight),
        }
      : null;
    // Probe continuity across the 480px boundary inside a nested inline-size container
    // (mirroring .folder-overview-host around .tab-bar.structured-excerpt-tabs).
    const nestedOuter = document.createElement("div");
    nestedOuter.style.cssText = "container-type: inline-size; padding-inline: 40px;";
    const nestedBar = document.createElement("div");
    nestedBar.className = "tab-bar";
    const nestedBtn = document.createElement("button");
    nestedBtn.className = "tab-btn";
    nestedBtn.textContent = "Nested";
    nestedBar.append(nestedBtn);
    nestedOuter.append(nestedBar);
    previewPane.append(nestedOuter);
    const setPreviewWidth = (px) => {
      previewPane.style.flex = "0 0 " + px + "px";
      previewPane.style.width = px + "px";
      previewPane.style.maxWidth = px + "px";
    };
    setPreviewWidth(360);
    const mainNarrow = mainTab
      ? {
          paneWidth: previewPane.clientWidth,
          padLeft: parseFloat(getComputedStyle(mainTab).paddingLeft),
          padRight: parseFloat(getComputedStyle(mainTab).paddingRight),
        }
      : null;
    setPreviewWidth(479);
    const nestedAt479 = parseFloat(getComputedStyle(nestedBtn).paddingLeft);
    const mainAt479 = mainTab ? parseFloat(getComputedStyle(mainTab).paddingLeft) : null;
    nestedOuter.remove();
    previewPane.style.flex = savedPreview[0];
    previewPane.style.width = savedPreview[1];
    previewPane.style.maxWidth = savedPreview[2];
    return {
      compactPx,
      fullPx,
      insetPx,
      narrow,
      defaultWidth,
      wide,
      mainWide,
      mainNarrow,
      nestedAt479,
      mainAt479,
    };
  })()`,
  );
  check(
    "contextual tab density: narrow nav pane uses compact padding and keeps its scaled column inset on both rows",
    near(tabDensity.narrow.padLeft, tabDensity.compactPx) &&
      near(tabDensity.narrow.padRight, tabDensity.compactPx) &&
      tabDensity.narrow.insetPx < tabDensity.defaultWidth.insetPx - 0.5 &&
      near(tabDensity.narrow.labelLeft, tabDensity.narrow.insetPx) &&
      tabDensity.narrow.wrappedLabelLeft !== null &&
      near(tabDensity.narrow.wrappedLabelLeft, tabDensity.narrow.insetPx),
    JSON.stringify(tabDensity.narrow),
  );
  check(
    "contextual tab density: default 300px nav pane scales padding between compact and full while keeping the 12px baseline column inset",
    tabDensity.defaultWidth.padLeft > tabDensity.compactPx + 0.5 &&
      tabDensity.defaultWidth.padLeft < tabDensity.fullPx - 0.5 &&
      near(tabDensity.defaultWidth.padLeft, tabDensity.defaultWidth.padRight) &&
      near(tabDensity.defaultWidth.insetPx, tabDensity.insetPx) &&
      near(tabDensity.defaultWidth.labelLeft, tabDensity.defaultWidth.insetPx),
    JSON.stringify(tabDensity.defaultWidth),
  );
  check(
    "contextual tab density: wide nav pane expands to full --file-tab-padding-x and widens its column inset monotonically",
    near(tabDensity.wide.padLeft, tabDensity.fullPx) &&
      near(tabDensity.wide.padRight, tabDensity.fullPx) &&
      tabDensity.wide.insetPx > tabDensity.defaultWidth.insetPx + 0.5 &&
      near(tabDensity.wide.labelLeft, tabDensity.wide.insetPx),
    JSON.stringify(tabDensity.wide),
  );
  check(
    "contextual tab density: wide main-view tab bar is mounted and keeps full --file-tab-padding-x",
    tabDensity.mainWide !== null &&
      tabDensity.mainWide.paneWidth >= 480 &&
      near(tabDensity.mainWide.padLeft, tabDensity.fullPx) &&
      near(tabDensity.mainWide.padRight, tabDensity.fullPx),
    JSON.stringify(tabDensity.mainWide),
  );
  check(
    "contextual tab density: narrowed main-view tab bar scales padding contextually below --file-tab-padding-x",
    tabDensity.mainNarrow !== null &&
      tabDensity.mainNarrow.paneWidth < 480 &&
      tabDensity.mainNarrow.padLeft > tabDensity.compactPx + 0.5 &&
      tabDensity.mainNarrow.padLeft < tabDensity.fullPx - 0.5 &&
      near(tabDensity.mainNarrow.padLeft, tabDensity.mainNarrow.padRight),
    JSON.stringify(tabDensity.mainNarrow),
  );
  check(
    "contextual tab density: nested inline-size container inherits resolved tab-host padding without snapping at 479px",
    tabDensity.mainAt479 !== null && near(tabDensity.nestedAt479, tabDensity.mainAt479),
    JSON.stringify({ nestedAt479: tabDensity.nestedAt479, mainAt479: tabDensity.mainAt479 }),
  );

  await click('.nav-tab-bar [data-tab="git"]');
  // The click opens Commits once Git discovery registers it, and the server ships its
  // toolbar ("Show merges" checkbox) and metadata band (pending count span) in front.
  await waitFor(`document.getElementById("nav-toolbar-git")?.hidden === false`);
  await waitFor(`document.querySelector("#nav-metadata-git .git-history-summary-count") !== null`);
  const commitsToolbar = await evaluate(`(() => {
    const toolbar = document.getElementById("nav-toolbar-git");
    const checkbox = toolbar?.querySelector('input[data-chip-check="show-merges"]');
    return {
      hasToolbarRow: toolbar?.querySelector(".nav-toolbar-row") !== null,
      checkboxUnchecked: checkbox instanceof HTMLInputElement && checkbox.checked === false,
      labelText: toolbar?.querySelector(".git-history-show-merges")?.textContent?.trim() ?? null,
    };
  })()`);
  check(
    "commits: toolbar carries unchecked Show merges checkbox in .nav-toolbar-row",
    commitsToolbar.hasToolbarRow === true &&
      commitsToolbar.checkboxUnchecked === true &&
      commitsToolbar.labelText === "Show merges",
    JSON.stringify(commitsToolbar),
  );
  await measure("commits");
  await measureRules("commits");
  // The Commits tally and the tab bar wrap in a pane too narrow for them: every width from
  // the narrowest, in both font sets, the tally as the stand-in has it and as a large, old
  // repository's reads. Each is held to the wrap rule; the tally's lines are its own line
  // height apart, with no gap, and the tabs' a tab's height.
  const COMMITS = {
    bar: "#nav-metadata-git .nav-metadata",
    row: "#nav-metadata-git .nav-metadata",
    tokens: {
      pad: "var(--nav-metadata-padding-y)",
      line: "calc(var(--nav-metadata-line-height) * var(--nav-font-size))",
      column: "var(--nav-metadata-gap)",
    },
  };
  const TABS = { bar: ".nav-tab-bar", row: ".nav-tab-bar", tokens: {} };
  // The tally the stand-in settles at, not the pending shimmer, which has a count span too:
  // its first commit's age lands with its count. Each case writes its own markup in the
  // sweep's own page call, so what a sweep measures does not depend on when the summary
  // lands or whether the panel draws it again.
  await waitFor(`document.querySelector("#nav-metadata-git .git-history-summary-first") !== null`);
  const SUMMARY = `document.querySelector("#nav-metadata-git .git-history-summary")`;
  const tallyOf = (html) => `(() => { ${SUMMARY}.innerHTML = ${JSON.stringify(html)}; })()`;
  const TALLY = tallyOf(await evaluate(`${SUMMARY}.innerHTML`));
  // The spans git-panel.js (renderHistorySummary) writes, with a large, old repository's text.
  const LONG_TALLY = tallyOf(
    '<span class="git-history-summary-count"><span class="summary-number">123,456</span> commits</span>' +
      '<span class="git-history-summary-first"><span>begun</span>' +
      '<span class="git-history-summary-age age-old">12mo</span><span>ago</span></span>',
  );
  const sweep = (spec, before = "undefined") =>
    evaluate(`(${before}, (${SWEEP})(${JSON.stringify({ widths: WIDTHS, ...spec })}))`);
  const wrapped = {
    tally: await evaluate(
      `[...${SUMMARY}.querySelectorAll(".git-history-summary-count, .git-history-summary-first > span")].map((span) => span.textContent).join(" ")`,
    ),
  };
  const initialFont =
    (await evaluate('document.documentElement.getAttribute("data-app-font")')) || "public";
  for (const set of ["kpress", "system"]) {
    await evaluate(switchFontsetExpr(set));
    await frames();
    for (const [name, before] of [
      ["the tally", TALLY],
      ["a long tally", LONG_TALLY],
    ]) {
      const measured = await sweep(COMMITS, before);
      const { pad, line, column } = measured.tokens;
      const verdict = judge(`Commits, ${name}, ${set} fonts`, measured, {
        pad,
        line,
        gap: 0,
        column,
      });
      check(
        `Commits, ${name}, ${set} fonts: keeps the wrap rule`,
        verdict.failures.length === 0,
        verdict.failures.slice(0, 6).join("\n"),
      );
      wrapped[`commits, ${name}, ${set}`] = verdict.oneLineFrom;
    }
    // The settled tally back in place of the long one.
    await evaluate(TALLY);
    const tabs = await sweep(TABS);
    // A tab is its own line: its height, as the widest pane draws it.
    const tab = tabs.rows.at(-1).units[0];
    const verdict = judge(`the tab bar, ${set} fonts`, tabs, {
      pad: 0,
      line: tab.bottom - tab.top,
      gap: 0,
      column: 0,
      overlap: 1,
    });
    check(
      `the tab bar, ${set} fonts: keeps the wrap rule`,
      verdict.failures.length === 0,
      verdict.failures.slice(0, 6).join("\n"),
    );
    const narrowLines = linesOf(tabs.rows.find((row) => row.width === NARROWEST)).map((l) =>
      l.units.map((u) => u.name),
    );
    if (set === "kpress") {
      // Clean uses the vendored sidebar font, so its narrowest-pane break is cross-platform.
      check(
        `the tab bar, ${set} fonts: wraps at the narrowest pane, Commits under Files, Pulls, and Issues`,
        JSON.stringify(narrowLines) === JSON.stringify([["files", "pulls", "issues"], ["git"]]),
        JSON.stringify(narrowLines),
      );
    } else {
      // System font metrics vary by OS (e.g. SF Pro on macOS vs DejaVu/Liberation on Linux),
      // so hold the cross-platform invariant: two ordered rows with Files first and Commits last.
      check(
        `the tab bar, ${set} fonts: wraps cleanly onto two ordered rows at the narrowest pane`,
        narrowLines.length === 2 &&
          JSON.stringify(narrowLines.flat()) ===
            JSON.stringify(["files", "pulls", "issues", "git"]),
        JSON.stringify(narrowLines),
      );
    }
    wrapped[`tabs, ${set}`] = verdict.oneLineFrom;
  }
  await evaluate(switchFontsetExpr(initialFont));
  await frames();
  phase(`wrapped ${JSON.stringify(wrapped)}`);
  // The metadata band as the server ships it, before the count arrives, read from the page it serves.
  await evaluate(`(async () => {
    const page = await (await fetch("/view/")).text();
    const shipped = new DOMParser().parseFromString(page, "text/html");
    document.getElementById("nav-metadata-git").innerHTML =
      shipped.getElementById("nav-metadata-git").innerHTML;
  })()`);
  await measure("commits pending");
  await evaluate(
    `document.getElementById("nav-metadata-git").innerHTML = '<div class="${FAILED_TALLY}">History unavailable</div>'`,
  );
  await measure("commits failed");

  // The fake gh holds every call while GH_HOLD exists, so the list has no rows yet.
  await click('.nav-tab-bar [data-tab="pulls"]');
  await waitFor(`(() => {
    const shape = document.querySelector(".github-pulls-foot > [role=status]");
    return shape !== null && shape.getAttribute("aria-label") !== null &&
      getComputedStyle(shape).visibility === "visible";
  })()`);
  check(
    "the first Pulls read has no competing operational footer",
    await evaluate("document.getElementById('nav-operational-status').hidden"),
  );
  await measure("pulls loading");
  await measureRules("pulls loading");
  fs.rmSync(HOLD);
  await waitFor(
    "document.querySelector('.github-pulls-item') !== null && document.getElementById('nav-operational-status').hidden",
  );
  await measure("pulls updated");
  await measureRules("pulls updated");

  // Issues tab: shares the exact `.nav-toolbar-row` filter chrome, `.nav-metadata` band
  // inset/height/bold numerals, and line-1 state icon centering with Pulls and Files.
  await click('.nav-tab-bar [data-tab="issues"]');
  await waitFor(`document.getElementById("nav-toolbar-issues")?.hidden === false`);
  await waitFor(`document.querySelector(".github-issues-row") !== null`);
  await measure("issues updated");
  await measureRules("issues updated");
  const issuesChrome = await evaluate(`(() => {
    const toolbar = document.getElementById("nav-toolbar-issues");
    const rowTop = document.querySelector(".github-issues-row-top");
    const icon = rowTop?.querySelector(".github-issue-state-icon");
    const title = rowTop?.querySelector(".github-issues-row-title");
    const range = document.createRange();
    if (title) range.selectNodeContents(title);
    const firstLine = [...range.getClientRects()].find((r) => r.width > 0 && r.height > 0);
    const iconBox = icon?.getBoundingClientRect();
    const iconMid = iconBox ? iconBox.top + iconBox.height / 2 : null;
    const lineMid = firstLine ? firstLine.top + firstLine.height / 2 : null;
    return {
      hasToolbarRow: toolbar?.querySelector(".nav-toolbar-row") !== null,
      hasTabBar: toolbar?.querySelector(".tab-bar") !== null,
      iconLineDeltaPx: iconMid !== null && lineMid !== null ? Math.abs(iconMid - lineMid) : null,
      iconHeightPx: iconBox ? iconBox.height : null,
      titleLineHeightPx: title ? parseFloat(getComputedStyle(title).lineHeight) : null,
    };
  })()`);
  check(
    "issues: sidebar toolbar uses .nav-toolbar-row and never .tab-bar",
    issuesChrome.hasToolbarRow === true && issuesChrome.hasTabBar === false,
    JSON.stringify(issuesChrome),
  );
  check(
    "issues: state icon centers vertically on the first title line",
    issuesChrome.iconLineDeltaPx !== null &&
      issuesChrome.iconLineDeltaPx <= 2.5 &&
      issuesChrome.iconHeightPx !== null &&
      issuesChrome.titleLineHeightPx !== null &&
      Math.abs(issuesChrome.iconHeightPx - issuesChrome.titleLineHeightPx) <= 1.5,
    JSON.stringify(issuesChrome),
  );
  // Switch back to Pulls before the failure scenario mutates fake gh.
  await click('.nav-tab-bar [data-tab="pulls"]');
  await waitFor(`document.getElementById("nav-toolbar-pulls")?.hidden === false`);
  await click("#nav-network-btn");
  await waitFor(`document.getElementById("network-status-panel")?.hidden === false`);
  await waitFor(`(() => {
    const button = document.querySelector('#nav-refresh');
    button.dispatchEvent(new Event('pointerover'));
    const [title, stats] = button.dataset.tipText.split("\\n");
    return title.startsWith('Refreshed ') && stats?.includes('request') &&
      stats.includes('GitHub CLI');
  })()`);
  await evaluate(
    `document.querySelector('#nav-refresh').dispatchEvent(new MouseEvent('mouseenter'))`,
  );
  await waitFor(`(() => {
    const tip = document.querySelector('.custom-tooltip.visible');
    const detail = tip?.querySelector('.tip-detail');
    return detail?.textContent.includes('GitHub CLI') &&
      detail.getBoundingClientRect().top > tip.getBoundingClientRect().top;
  })()`);
  await click("#nav-network-btn");
  await waitFor(`document.getElementById("network-status-panel")?.hidden === true`);
  // As pulls-nav.js's showFailure puts it, first in the tab's panel.
  const pullsFailed = await givesWay(
    "nav-metadata-pulls",
    `() => {
      const alert = document.createElement("p");
      alert.className = "github-pulls-empty";
      alert.setAttribute("role", "alert");
      document.getElementById("tab-pulls").prepend(alert);
      return () => alert.remove();
    }`,
  );
  check(
    "pulls: the band gives way to the panel's alert",
    `${pullsFailed}` === "true,false,true",
    pullsFailed,
  );
  // The longest state word and grouped counts still leave the tally visible at 180px.
  await paneWidth(180);
  const minimum = await evaluate(`(() => {
    const total = document.querySelector(".github-pulls-total-line");
    const lead = total.querySelector(".github-pulls-total-lead");
    const scope = total.querySelector(".github-pulls-total-scope");
    const originalLead = lead.innerHTML;
    const originalScope = scope.innerHTML;
    lead.querySelector(".summary-number").textContent = "123,456";
    scope.querySelector(".summary-number").textContent = "123,453";
    scope.lastChild.textContent = " closed";
    const result = {
      leadClips: lead.scrollWidth > lead.clientWidth,
      scopeFits: scope.scrollWidth <= scope.clientWidth &&
        scope.getBoundingClientRect().right <= total.getBoundingClientRect().right + 0.5,
    };
    lead.innerHTML = originalLead;
    scope.innerHTML = originalScope;
    return result;
  })()`);
  check(
    "pulls minimum: the state tally stays whole when the total clips",
    minimum.leadClips && minimum.scopeFits,
    JSON.stringify(minimum),
  );

  // In a pane narrower than the supported minimum, the heading still uses one line.
  await paneWidth(NARROW_PX);
  narrowCount = await evaluate(`(() => {
    const line = document.querySelector(".github-pulls-status");
    const lead = line.querySelector(".github-pulls-total-lead");
    const cs = getComputedStyle(line);
    return {
      lines: Math.round(parseFloat(cs.height) / parseFloat(cs.lineHeight)),
      cut: lead.scrollWidth > lead.clientWidth,
    };
  })()`);
  await paneWidth(null);
  // A refresh that cannot reach GitHub, then one gh refuses until it is signed in, then no
  // gh at all: the rows stay, and the bottom status says why and what to do.
  // The list's part of Refresh asks only while no refresh of the list runs, as when the
  // catalog's pages still arrive. The operational message or count says when it is busy.
  const reloadReady = `!document.querySelector("#nav-refresh")?.hasAttribute("aria-disabled") &&
    document.querySelector(".operational-status-message[aria-busy], .github-pulls-status[aria-busy]")?.getAttribute("aria-busy") !== "true"`;
  scenario({ stderr: "error connecting to api.github.com\n", exit: 1 });
  await waitFor(reloadReady);
  await click("#nav-network-btn");
  await waitFor(`document.getElementById("network-status-panel")?.hidden === false`);
  const spins = await evaluate(
    "(() => { const button = document.querySelector('#nav-refresh'); button.click(); return getComputedStyle(button.querySelector('.nav-refresh-spinner')).display !== 'none'; })()",
  );
  check("Refresh shows a spinner on the button", spins === true);
  await click("#nav-network-btn");
  await waitFor(`document.getElementById("network-status-panel")?.hidden === true`);
  // Tier 1: ambient network failure over cached PR rows stays out of #nav-operational-status
  // and surfaces via Cloud Status (#nav-network-btn) via the registered github-pulls provider.
  await waitFor(
    `(async () => {
      const snap = await window.MetabrowserNetworkStatus?.monitor?.pollNow?.();
      const pulls = snap?.subsystems?.find((s) => s.id === "github-pulls");
      return Boolean(pulls && pulls.level === "offline" && !pulls.refreshing);
    })()`,
  );
  check(
    "pulls unreachable: Cloud Status reflects offline and #nav-operational-status stays hidden over cached rows",
    await evaluate(
      "document.getElementById('nav-network-btn')?.dataset.health === 'offline' && document.getElementById('nav-operational-status').hidden === true",
    ),
  );
  await measure("pulls unreachable");
  scenario({ stderr: "To get started with GitHub CLI, please run:  gh auth login\n", exit: 4 });
  await waitFor(reloadReady);
  await click("#nav-refresh");
  await waitFor(`(${connection}).includes("gh auth login")`);
  check(
    "pulls signed out: actionable status omits inline Details toggle",
    await evaluate("document.querySelector('.operational-status-details-toggle') === null"),
  );
  await measure("pulls signed out");
  await measureOperation("pulls signed out");
  fs.chmodSync(GH_BIN, 0o644);
  await waitFor(reloadReady);
  await click("#nav-refresh");
  await waitFor(`(${connection}).includes("Install GitHub CLI")`);
  check(
    "pulls without gh: actionable status omits inline Details toggle",
    await evaluate("document.querySelector('.operational-status-details-toggle') === null"),
  );
  await measure("pulls without gh");
  await measureOperation("pulls without gh");
} finally {
  await chrome.close();
  phase("closed");
}

// The header holds still on every tab and in every state: the navigation's Refresh is there
// under every tab from the first paint, so nothing in the row moves when another tab comes
// to the front.
check(
  "the header was read on every tab",
  ["files", "commits", "pulls loading", "pulls updated", "issues updated"].every(
    (name) => name in headers,
  ),
  Object.keys(headers).join(", "),
);
for (const [name, header] of Object.entries(headers)) {
  check(
    `${name}: the header holds still`,
    JSON.stringify(header.boxes) === JSON.stringify(headers.files.boxes),
    `${JSON.stringify(header.boxes)} against ${JSON.stringify(headers.files.boxes)}`,
  );
  check(`${name}: the navigation's Cloud Status control shows`, header.shown, String(header.shown));
}

// One type for every line on every tab, in every state, at both widths: the Files totals'
// first line is the reference, a remark is the same type in the muted ink, and the text
// starts at the navigation column's one inset.
const reference = bands.files?.lines[0];
const notes = Object.values(bands).flatMap((band) => band?.lines.filter((line) => line.note) ?? []);
for (const [width, measured] of [
  ["default", bands],
  ["wide", wide],
]) {
  const widthRef = measured.files?.lines[0] ?? reference;
  for (const [name, band] of Object.entries(measured)) {
    if (band === null || reference === undefined) {
      continue;
    }
    const at = `${name} (${width})`;
    for (const line of band.lines) {
      const where = `${at} "${line.text.slice(0, 40)}"`;
      check(`${where}: is a metadata line`, line.cls.split(" ").includes("nav-metadata"), line.cls);
      for (const property of ["fontSize", "fontWeight", "fontFamily", "lineHeight", "columnGap"]) {
        check(
          `${where}: ${property}`,
          line[property] === reference[property],
          `${line[property]} against ${reference[property]}`,
        );
      }
      const ink = line.note ? notes[0].color : reference.color;
      check(`${where}: color`, line.color === ink, `${line.color} against ${ink}`);
      if (line.textLeft !== null && widthRef?.textLeft !== null) {
        check(`${where}: inset`, near(line.textLeft, widthRef.textLeft), `${line.textLeft}`);
      }
      // A count summary's number is bold, and inline in one item of the line with its
      // words: as an item of its own, the line's gap would part it from them, and it
      // would read as a run of its own (docs/design-system.md, "Count Summaries Bold Their
      // Numbers").
      for (const number of line.numbers) {
        check(`${where}: ${number.text} is bold`, number.weight === "700", number.weight);
        check(
          `${where}: ${number.text} is inline in its item`,
          !/flex|grid/.test(number.within),
          number.within,
        );
      }
      // A pending tally sits where its figures will: across the middle of the line box,
      // where the text's own middle is, not at its top.
      for (const middle of line.shimmers) {
        check(`${where}: a pending tally's middle`, middle > 0.4 && middle < 0.65, `${middle}`);
      }
    }
    // The same distance under the rule above and over the rule below, in the toolbar slot
    // (Commits) as under a toolbar (Files, Pulls).
    check(`${at}: above`, near(band.above, bands.files.above), `${band.above}`);
    check(`${at}: below`, near(band.below, bands.files.below), `${band.below}`);
    check(`${at}: above equals below`, near(band.above, band.below), `${band.above}/${band.below}`);
    // Its height is its lines' and nothing else.
    const lines = band.lines.reduce((sum, line) => sum + line.lines, 0);
    const expected = lines * reference.lineHeight + band.above + band.below + band.ruleWidth;
    check(`${at}: height`, near(band.height, expected), `${band.height} against ${expected}`);
  }
}
check("a remark is muted", notes.length > 0 && notes[0].color !== reference?.color);
// The filter's remark is one item of its line: its number bold and inline with its words,
// so it reads as one run, its spaces where they are written (mb-roa9).
for (const [width, measured] of [
  ["default", bands],
  ["wide", wide],
]) {
  const remark = measured["files filtered"]?.lines.find((line) =>
    line.cls.split(" ").includes("tree-summary-filtered"),
  );
  check(
    `files filtered (${width}): the remark's one number`,
    JSON.stringify(remark?.numbers.map((number) => number.text)) === JSON.stringify(["2"]),
    JSON.stringify(remark?.numbers),
  );
  check(
    `files filtered (${width}): the remark reads as one run`,
    remark?.innerText === remark?.text && remark?.text === "Filtered to 2 files.",
    JSON.stringify(remark?.innerText),
  );
  const count = measured["pulls updated"]?.lines[0];
  check(
    `pulls updated (${width}): both numbers are bold in one line`,
    count?.numbers.length === 2 &&
      count.numbers.every((number) => number.weight === "700") &&
      count.lines === 1 &&
      count.text.replace(" · ,", " · ") ===
        `${count.numbers[0].text} pull requests · ${count.numbers[1].text} open`,
    JSON.stringify(count),
  );
  const issuesCount = measured["issues updated"]?.lines[0];
  check(
    `issues updated (${width}): numbers are bold in one line`,
    issuesCount?.numbers.length >= 1 &&
      issuesCount.numbers.every((number) => number.weight === "700") &&
      issuesCount.lines === 1,
    JSON.stringify(issuesCount),
  );
}
// The pending tallies of Files and Commits sit alike in their lines.
const shimmerOf = (name) => bands[name]?.lines[0].shimmers[0];
check(
  "Files and Commits pending tallies sit alike",
  shimmerOf("commits pending") !== undefined &&
    Math.abs(shimmerOf("commits pending") - shimmerOf("files pending")) * reference.lineHeight <=
      TOLERANCE_PX,
  `${shimmerOf("files pending")} / ${shimmerOf("commits pending")}`,
);
// Where each state's text fits, Files, Commits, and a settled Pulls list use one line.
// Pulls operation status never adds a count metadata line.
for (const name of [
  "files pending",
  "files counting",
  "commits",
  "commits pending",
  "commits failed",
]) {
  check(`${name}: one line's height`, near(wide[name]?.height, wide.files?.height));
}
check(
  "commits: the line sits in its metadata band under the toolbar",
  bands.commits?.inToolbar === false,
);
check("settled pulls: one line", wide["pulls updated"]?.lines.length === 1);
check("settled pulls: one line’s height", near(wide["pulls updated"]?.height, wide.files?.height));
for (const name of ["pulls unreachable", "pulls signed out", "pulls without gh"]) {
  check(
    `${name}: the loading band's height`,
    near(wide[name]?.height, wide["pulls loading"]?.height),
  );
}
check("pulls: one count line while loading", wide["pulls loading"]?.lines.length === 1);
check(
  "pulls: in a narrow pane the count is cut short on its one line",
  narrowCount?.lines === 1 && narrowCount?.cut === true,
  JSON.stringify(narrowCount),
);

// Every rule between the navigation's sections runs the pane's full width, as the tab bar's
// does, on every tab, at every pane width and height, whether the content under it
// overflows its scroller or not: no metadata line is inside the scroller, so none is cut
// short at its scrollbar's gutter (mb-vgx3).
for (const measured of rules) {
  const at = `${measured.name} (${measured.width} wide, ${measured.height} tall)`;
  check(`${at}: a tab bar and toolbar rule`, measured.rules.length >= 2, JSON.stringify(measured));
  check(
    `${at}: a metadata line's rule`,
    measured.rules.some((rule) => rule.cls.split(" ").includes("nav-metadata")),
    JSON.stringify(measured.rules),
  );
  for (const rule of measured.rules) {
    const what = `${at}: "${rule.cls}"`;
    check(`${what} is not in the tree's scroller`, rule.held === false);
    check(`${what} starts at the pane's left edge`, near(rule.left, 0), `${rule.left}`);
    check(`${what} ends at the pane's right edge`, near(rule.right, 0), `${rule.right} short`);
  }
}
for (const tab of ["files", "pulls"]) {
  const seen = rules.filter((measured) => measured.name.startsWith(tab));
  check(
    `${tab}: rules read over content that overflows`,
    seen.some((m) => m.overflows),
  );
  check(
    `${tab}: rules read over content that fits`,
    seen.some((m) => !m.overflows),
  );
}
process.stderr.write(
  `rules ${JSON.stringify(
    rules.map((m) => ({
      at: `${m.name} ${m.width}x${m.height}${m.overflows ? " overflowing" : ""}`,
      short: m.rules.map((rule) => `${rule.cls.split(" ")[0]} ${rule.right.toFixed(2)}`),
    })),
  )}\n`,
);

if (failures.length > 0) {
  process.stderr.write(`${JSON.stringify({ bands, wide }, null, 1)}\n`);
  throw new Error(
    `nav metadata line in Chrome, ${failures.length} of ${checks} checks failed:\n${failures.join("\n")}`,
  );
}
process.stdout.write(`nav metadata line in Chrome: ${checks} checks passed\n`);
