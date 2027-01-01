// Production stylesheets in production load order (KPress tokens -> static/styles.css ->
// KPress document.css & components.css -> plugin stylesheets), in headless Chrome:
// verifies that `*::-webkit-scrollbar` is active (not silently overridden to 11 px by
// `scrollbar-width: thin`) on navigation, preview, code/text, menu, modal, plugin, and
// KPress inserts; that intentional hidden scrollbars stay 0 px; and that forced-colors
// preserves system-color contrast without losing slim geometry.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { launchChrome } from "./chrome-session.mjs";

const repo = path.resolve(fileURLToPath(new URL("../../", import.meta.url)));
const kpress = process.argv[2];
assert(
  kpress && fs.existsSync(path.join(kpress, "css/document.css")),
  "KPress production assets supplied",
);

// Production cascade order: KPress style-tokens precedes static/styles.css in <head>,
// while KPress document.css / components.css and plugin stylesheets load afterward.
const html = `<!doctype html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8">
  <link rel="stylesheet" href="/kpress/css/style-tokens.css">
  <link rel="stylesheet" href="/src/metabrowser/static/styles.css">
  <link rel="stylesheet" href="/kpress/css/document.css">
  <link rel="stylesheet" href="/kpress/css/components.css">
  <link rel="stylesheet" href="/src/metabrowser/builtin_plugins/diff/styles.css">
  <link rel="stylesheet" href="/src/metabrowser/builtin_plugins/table/styles.css">
  <link rel="stylesheet" href="/src/metabrowser/builtin_plugins/event_log/styles.css">
  <link rel="stylesheet" href="/src/metabrowser/builtin_plugins/github/styles.css">
  <link rel="stylesheet" href="/src/metabrowser/builtin_plugins/markdown/markdown.css">
  <script src="/src/metabrowser/static/scrollbar-hover.js" defer></script>
  <style>
    body { display: block; overflow: auto; padding: 16px; }
    .fixture-box { margin-bottom: 12px; }
    .fixture-wide-pane { width: 1200px; height: 140px; }
    .fixture-narrow-pane { width: 640px; height: 140px; }
    .fixture-nav { width: 260px; height: 120px; }
    .fixture-small,
    #preview-pane .fixture-small { width: 260px; min-width: 0; max-width: 260px; height: 90px; max-height: 90px; }
    .fixture-tall { min-height: 480px; height: 480px; flex: none; }
    .fixture-wide { min-width: 1600px; width: 1600px; height: 24px; flex: none; }
    .fixture-both { min-width: 1600px; width: 1600px; min-height: 480px; height: 480px; flex: none; }
    .fixture-menu-open { position: static; display: flex; width: 220px; height: 90px; }
    .fixture-toc-open { position: static; display: block; width: 200px; height: 90px; visibility: visible; opacity: 1; transform: none; }
    .fixture-modal { height: 90px; width: 260px; }
  </style>
</head>
<body>
  <div class="tree-content fixture-box fixture-nav" id="tree-content">
    <div class="fixture-tall">nav tree rows</div>
  </div>
  <div class="tree-content fixture-box fixture-nav" id="tree-content-idle">
    <div>short nav tree</div>
  </div>

  <div class="preview-pane fixture-box fixture-wide-pane" id="preview-pane">
    <div class="fixture-tall">
      <div class="metabrowser-kpress-host">
        <article class="kpress kpress-doc">
          <div class="kpress-doc-layout kpress-content-with-toc has-toc">
            <nav class="kpress-toc fixture-toc-open" id="kpress-toc-docked">
              <div class="fixture-tall">docked toc items</div>
            </nav>
            <div class="kpress-long-text">
              <pre class="kpress-code fixture-small" id="kpress-code"><div class="fixture-wide">wide kpress code</div></pre>
              <pre class="kpress-code fixture-small"><button class="kpress-code-copy" type="button"></button><code id="kpress-code-with-copy"><div class="fixture-wide">wide copyable code</div></code></pre>
              <div class="kpress-code-scroll fixture-small" id="kpress-code-scroll"><div class="fixture-wide">wide kpress code scroll</div></div>
              <div class="kpress-table-wrap fixture-small" id="kpress-table-wrap"><div class="fixture-wide">wide kpress table</div></div>
              <div class="kpress-math-display fixture-small" id="kpress-math-display"><div class="fixture-wide">wide kpress math</div></div>
              <pre class="kpress-diagram-source fixture-small" id="kpress-diagram-source"><div class="fixture-wide">wide diagram source</div></pre>
              <div class="kpress-diagram-rendered fixture-small" id="kpress-diagram-rendered"><div class="fixture-wide">wide diagram rendered</div></div>
              <div class="kpress-tabs">
                <div class="kpress-tab-list fixture-small" id="kpress-tab-list" role="tablist"><div class="fixture-wide">wide tabs</div></div>
                <div class="kpress-tab-panel fixture-small" id="kpress-tab-panel"><div class="fixture-tall">tall tab panel</div></div>
              </div>
              <div class="annotated-para">
                <div class="para-caption fixture-small" id="kpress-para-caption"><div class="fixture-tall">tall annotation</div></div>
              </div>
            </div>
          </div>
        </article>
      </div>
    </div>
  </div>

  <div class="preview-pane fixture-box fixture-narrow-pane" id="preview-pane-narrow">
    <div class="metabrowser-kpress-host">
      <article class="kpress kpress-doc">
        <div class="kpress-doc-layout kpress-content-with-toc has-toc">
          <nav class="kpress-toc fixture-toc-open" data-kpress-toc-bound="true" id="kpress-toc-narrow">
            <div class="fixture-tall">narrow overlay toc</div>
          </nav>
        </div>
      </article>
    </div>
  </div>

  <div class="metabrowser-diff-host fixture-box">
    <article class="kpress">
      <div class="kpress-prose">
        <pre class="kpress-code fixture-small" id="diff-kpress-code"><div class="fixture-wide">wide diff markdown code</div></pre>
        <div class="kpress-table-wrap fixture-small" id="diff-kpress-table"><div class="fixture-wide">wide diff markdown table</div></div>
      </div>
    </article>
    <div class="diff-file-body fixture-small" id="diff-file-body"><div class="fixture-wide">wide diff body</div></div>
  </div>

  <pre class="code-block fixture-box fixture-small" id="code-block"><code style="display:block" class="fixture-both">wide tall code</code></pre>
  <pre class="code-block metabrowser-source-lines fixture-box" style="width:260px">
    <span class="source-line-numbers">1</span>
    <code id="source-lines-code"><span style="display:inline-block" class="fixture-wide">wide source line</span></code>
  </pre>
  <div class="md-body fixture-box"><pre class="fixture-small" id="md-fallback-pre"><code style="display:block" class="fixture-wide">wide fallback pre</code></pre></div>

  <div class="menu settings-menu fixture-menu-open fixture-box" id="settings-menu"><div class="fixture-tall">menu rows</div></div>
  <div class="chip-menu" aria-expanded="true"><div class="menu chip-menu-panel fixture-menu-open fixture-box" id="chip-menu-panel"><div class="fixture-tall">chip menu rows</div></div></div>
  <div class="modal-body fixture-modal fixture-box" id="modal-body"><div class="fixture-tall">modal content</div></div>
  <pre class="event-log-attrs fixture-small fixture-box" id="event-log-attrs"><div class="fixture-both">event log attrs</div></pre>
  <div class="table-scroll fixture-small fixture-box" id="table-scroll"><div class="fixture-both">table grid</div></div>

  <div class="preview-pane fixture-box fixture-wide-pane" id="preview-pane-idle">
    <div>short preview</div>
  </div>

  <div class="network-status-body fixture-box fixture-nav" id="network-status-body">
    <div class="fixture-tall">tall network status</div>
  </div>
  <div class="network-status-body fixture-box fixture-nav" id="network-status-body-idle">
    <div>short network status</div>
  </div>

  <div class="network-status-nav fixture-box" style="width:220px">
    <div class="tab-bar" id="network-tab-bar" style="width:200px;height:40px">
      <div style="min-width:600px;height:20px">overflowing network tabs</div>
    </div>
  </div>

  <div class="container fixture-box" style="width:560px;height:140px;position:relative">
    <div class="tree-pane" id="split-tree-pane" style="width:260px">
      <div class="tree-content" id="split-tree-content">
        <div class="fixture-tall">nav rows next to divider</div>
      </div>
    </div>
    <div class="resize-handle" id="split-resize-handle"></div>
    <div class="preview-frame" style="min-height:0">
      <div class="preview-pane"><div>main pane beside divider</div></div>
    </div>
  </div>
</body>
</html>`;

const missingAssets = [];
const server = http.createServer((req, res) => {
  const urlPath = (req.url ?? "/").split("?")[0];
  if (urlPath === "/") {
    res.setHeader("Content-Type", "text/html; charset=utf-8");
    res.end(html);
    return;
  }
  if (urlPath === "/favicon.ico") {
    res.writeHead(204).end();
    return;
  }
  const base = urlPath.startsWith("/kpress/") ? kpress : repo;
  const file = path.join(base, decodeURIComponent(urlPath.replace(/^\/kpress\//, "")));
  if (!file.startsWith(`${base}${path.sep}`)) {
    missingAssets.push(`403 ${urlPath}`);
    res.writeHead(403).end();
    return;
  }
  try {
    res.setHeader(
      "Content-Type",
      file.endsWith(".css")
        ? "text/css; charset=utf-8"
        : file.endsWith(".js")
          ? "application/javascript; charset=utf-8"
          : "text/plain",
    );
    res.end(fs.readFileSync(file));
  } catch {
    missingAssets.push(`404 ${urlPath}`);
    res.writeHead(404).end();
  }
});

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const address = server.address();
assert(address && typeof address === "object", "ephemeral port assigned");

/** @type {Awaited<ReturnType<typeof launchChrome>> | undefined} */
let chrome;
try {
  chrome = await launchChrome(process.env.CHROME_BIN ?? "", {
    profiles: process.env.CHROME_PROFILES ?? "",
    width: 1400,
    height: 1000,
  });
  await chrome.send("Page.navigate", { url: `http://127.0.0.1:${address.port}/` });
  const deadline = Date.now() + 10000;
  let ready = false;
  while (Date.now() < deadline) {
    ready = await chrome.evaluate(
      `document.readyState === "complete" && getComputedStyle(document.documentElement).getPropertyValue("--scrollbar-width").trim() !== ""`,
    );
    if (ready) {
      break;
    }
    await new Promise((r) => setTimeout(r, 50));
  }
  assert(ready, "page became ready and loaded --scrollbar-width before timeout");
  assert.deepEqual(missingAssets, [], "all production and KPress stylesheets loaded");

  const measureAll = () =>
    chrome.evaluate(`(() => {
      const rootStyle = getComputedStyle(document.documentElement);
      const token = (name) => rootStyle.getPropertyValue(name).trim();
      const read = (id) => {
        const el = document.getElementById(id);
        if (!el) return null;
        const cs = getComputedStyle(el);
        return {
          gutterX: el.offsetWidth - el.clientWidth - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth),
          gutterY: el.offsetHeight - el.clientHeight - parseFloat(cs.borderTopWidth) - parseFloat(cs.borderBottomWidth),
          overflowX: el.scrollWidth > el.clientWidth,
          overflowY: el.scrollHeight > el.clientHeight,
          scrollbarWidth: cs.scrollbarWidth,
        };
      };
      const ids = [
        "tree-content",
        "tree-content-idle",
        "preview-pane",
        "preview-pane-idle",
        "network-status-body",
        "network-status-body-idle",
        "kpress-toc-docked",
        "kpress-toc-narrow",
        "kpress-code",
        "kpress-code-with-copy",
        "kpress-code-scroll",
        "kpress-table-wrap",
        "kpress-math-display",
        "kpress-diagram-source",
        "kpress-diagram-rendered",
        "kpress-tab-list",
        "kpress-tab-panel",
        "kpress-para-caption",
        "diff-kpress-code",
        "diff-kpress-table",
        "diff-file-body",
        "code-block",
        "source-lines-code",
        "md-fallback-pre",
        "settings-menu",
        "chip-menu-panel",
        "modal-body",
        "event-log-attrs",
        "table-scroll",
        "network-tab-bar",
      ];
      return {
        supportsSelector: CSS.supports("selector(::-webkit-scrollbar)"),
        forcedColors: matchMedia("(forced-colors: active)").matches,
        tokens: {
          width: token("--scrollbar-width"),
          borderWidth: token("--scrollbar-thumb-border-width"),
          restWidth: token("--scrollbar-thumb-rest-width"),
          thumb: token("--scrollbar-thumb"),
          thumbHover: token("--scrollbar-thumb-hover"),
          thumbBorder: token("--scrollbar-thumb-border"),
        },
        surfaces: Object.fromEntries(ids.map((id) => [id, read(id)])),
      };
    })()`);

  const expectAxis = (surfaces, id, axis, expected, expectedProp = "auto", label = "") => {
    const s = surfaces[id];
    assert(s, `${label}${id}: missing element`);
    const overflowKey = axis === "x" ? "overflowY" : "overflowX";
    const gutterKey = axis === "x" ? "gutterX" : "gutterY";
    assert.equal(s[overflowKey], true, `${label}${id}: expected ${overflowKey} to be true`);
    assert.equal(
      s[gutterKey],
      expected,
      `${label}${id}: expected ${gutterKey}=${expected}px, got ${s[gutterKey]}px (scrollbar-width=${s.scrollbarWidth})`,
    );
    assert.equal(
      s.scrollbarWidth,
      expectedProp,
      `${label}${id}: expected computed scrollbar-width=${expectedProp}, got ${s.scrollbarWidth}`,
    );
  };
  const expectIdleVertical = (surfaces, id, expected, label = "") => {
    const s = surfaces[id];
    assert(s, `${label}${id}: missing element`);
    assert.equal(s.overflowY, false, `${label}${id}: expected overflowY to be false`);
    assert.equal(
      s.gutterX,
      expected,
      `${label}${id}: expected idle gutterX=${expected}px, got ${s.gutterX}px (scrollbar-width=${s.scrollbarWidth})`,
    );
    assert.equal(
      s.scrollbarWidth,
      "auto",
      `${label}${id}: expected computed scrollbar-width=auto, got ${s.scrollbarWidth}`,
    );
  };

  for (const theme of ["light", "dark"]) {
    await chrome.evaluate(`(() => {
      document.documentElement.setAttribute("data-theme", ${JSON.stringify(theme)});
      document.documentElement.setAttribute("data-kpress-resolved-theme", ${JSON.stringify(theme)});
    })()`);
    const res = await measureAll();
    const label = `[${theme}] `;
    assert.equal(
      res.supportsSelector,
      true,
      `${label}Chrome supports ::-webkit-scrollbar selector`,
    );
    const expectedWidth = parseFloat(res.tokens.width);
    const borderWidth = parseFloat(res.tokens.borderWidth);
    const restWidth = parseFloat(res.tokens.restWidth);
    const expandedThumb = expectedWidth - 2 * borderWidth;
    assert(
      expectedWidth > 0 && expectedWidth !== 11 && expectedWidth < 15,
      `${label}--scrollbar-width must stay distinct from Chrome thin (11px) and classic OS (15px) bars, got ${res.tokens.width}`,
    );
    assert(
      restWidth >= 2 && restWidth <= 4,
      `${label}--scrollbar-thumb-rest-width must be very narrow (2..4px), got ${res.tokens.restWidth}`,
    );
    assert(
      expandedThumb >= 7 && expandedThumb <= 10,
      `${label}expanded pill thumb (width - 2*border) must grow comfortably above rest (${restWidth}px) to 7..10px, got ${expandedThumb}px`,
    );

    // Primary panes & nav column share one unified --scrollbar-width track; idle
    // non-overflowing panes keep the exact same gutter via overflow-y: scroll (mb-o81f).
    expectAxis(res.surfaces, "tree-content", "x", expectedWidth, "auto", label);
    expectIdleVertical(res.surfaces, "tree-content-idle", expectedWidth, label);
    expectAxis(res.surfaces, "preview-pane", "x", expectedWidth, "auto", label);
    expectIdleVertical(res.surfaces, "preview-pane-idle", expectedWidth, label);
    expectAxis(res.surfaces, "network-status-body", "x", expectedWidth, "auto", label);
    expectIdleVertical(res.surfaces, "network-status-body-idle", expectedWidth, label);

    // Code and text inserts
    expectAxis(res.surfaces, "code-block", "x", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "code-block", "y", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "source-lines-code", "y", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "md-fallback-pre", "y", expectedWidth, "auto", label);

    // KPress embedded inserts (document + rendered Markdown diff)
    for (const id of [
      "kpress-code",
      "kpress-code-with-copy",
      "kpress-code-scroll",
      "kpress-table-wrap",
      "kpress-math-display",
      "kpress-diagram-source",
      "kpress-diagram-rendered",
      "kpress-tab-list",
      "diff-kpress-code",
      "diff-kpress-table",
    ]) {
      expectAxis(res.surfaces, id, "y", expectedWidth, "auto", label);
    }
    expectAxis(res.surfaces, "kpress-tab-panel", "x", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "kpress-para-caption", "x", expectedWidth, "auto", label);

    // Menus, popovers, modals, and plugin scrollers
    expectAxis(res.surfaces, "settings-menu", "x", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "chip-menu-panel", "x", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "modal-body", "x", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "event-log-attrs", "x", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "event-log-attrs", "y", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "table-scroll", "x", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "table-scroll", "y", expectedWidth, "auto", label);
    expectAxis(res.surfaces, "diff-file-body", "y", expectedWidth, "auto", label);

    // Narrow KPress TOC overlay drawer retains its slim visible scrollbar
    expectAxis(res.surfaces, "kpress-toc-narrow", "x", expectedWidth, "auto", label);

    // Intentional hidden scrollbars stay 0 px
    expectAxis(res.surfaces, "kpress-toc-docked", "x", 0, "none", label);
    expectAxis(res.surfaces, "network-tab-bar", "y", 0, "none", label);
  }

  // Verify hover-expansion & collapse animation with zero layout shift and nested isolation.
  const hoverBox = await chrome.evaluate(`(() => {
    const pane = document.getElementById("preview-pane");
    pane.scrollIntoView({ block: "center" });
    const r = pane.getBoundingClientRect();
    const cs = getComputedStyle(pane);
    const gutter = pane.offsetWidth - pane.clientWidth - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
    return {
      x: r.right - parseFloat(cs.borderRightWidth) - gutter / 2,
      y: r.top + r.height / 2,
      clientWidth: pane.clientWidth,
      jsMounted: document.documentElement.hasAttribute("data-sb-js"),
    };
  })()`);
  assert.equal(hoverBox.jsMounted, true, "scrollbar-hover.js marks root with data-sb-js");
  await chrome.send("Input.dispatchMouseEvent", {
    type: "mouseMoved",
    x: hoverBox.x,
    y: hoverBox.y,
  });
  await new Promise((r) => setTimeout(r, 260));
  const hoveredState = await chrome.evaluate(`(() => {
    const pane = document.getElementById("preview-pane");
    const nested = document.getElementById("kpress-code");
    return {
      paneAttr: pane.getAttribute("data-sb-v"),
      paneOpen: parseFloat(getComputedStyle(pane).getPropertyValue("--sb-v-open")),
      paneClientWidth: pane.clientWidth,
      nestedOpen: parseFloat(getComputedStyle(nested).getPropertyValue("--sb-v-open")),
    };
  })()`);
  assert.equal(
    hoveredState.paneAttr,
    "open",
    "hovering preview-pane track opens vertical scrollbar",
  );
  assert.equal(hoveredState.paneOpen, 1, "hovering track animates --sb-v-open to 1");
  assert.equal(
    hoveredState.paneClientWidth,
    hoverBox.clientWidth,
    "hover expansion keeps zero layout shift (Delta clientWidth === 0)",
  );
  assert.equal(
    hoveredState.nestedOpen,
    0,
    "direct-child firewall isolates nested scrollers from outer --sb-v-open",
  );
  await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 4, y: 4 });
  await new Promise((r) => setTimeout(r, 260));
  const closedState = await chrome.evaluate(`(() => {
    const pane = document.getElementById("preview-pane");
    return {
      paneAttr: pane.getAttribute("data-sb-v"),
      paneOpen: parseFloat(getComputedStyle(pane).getPropertyValue("--sb-v-open")),
      paneClientWidth: pane.clientWidth,
    };
  })()`);
  assert.equal(closedState.paneAttr, null, "mouse-away clears data-sb-v after closing animation");
  assert.equal(closedState.paneOpen, 0, "mouse-away animates --sb-v-open back to 0");
  assert.equal(
    closedState.paneClientWidth,
    hoverBox.clientWidth,
    "collapse keeps zero layout shift",
  );

  // Approach zone (inward slop just left of track) opens smoothly too.
  const approachBox = await chrome.evaluate(`(() => {
    const pane = document.getElementById("preview-pane");
    const r = pane.getBoundingClientRect();
    const cs = getComputedStyle(pane);
    const gutter = pane.offsetWidth - pane.clientWidth - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
    return {
      x: r.right - parseFloat(cs.borderRightWidth) - gutter - 4,
      y: r.top + r.height / 2,
    };
  })()`);
  await chrome.send("Input.dispatchMouseEvent", {
    type: "mouseMoved",
    x: approachBox.x,
    y: approachBox.y,
  });
  await new Promise((r) => setTimeout(r, 260));
  const approachOpen = await chrome.evaluate(
    `parseFloat(getComputedStyle(document.getElementById("preview-pane")).getPropertyValue("--sb-v-open"))`,
  );
  assert.equal(approachOpen, 1, "hovering within inward approach zone opens vertical scrollbar");
  await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 4, y: 4 });
  await new Promise((r) => setTimeout(r, 260));

  // Reduced-motion mode snaps immediately without waiting for animation duration.
  await chrome.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-reduced-motion", value: "reduce" }],
  });
  try {
    await chrome.send("Input.dispatchMouseEvent", {
      type: "mouseMoved",
      x: hoverBox.x,
      y: hoverBox.y,
    });
    const reducedOpen = await chrome.evaluate(
      `parseFloat(getComputedStyle(document.getElementById("preview-pane")).getPropertyValue("--sb-v-open"))`,
    );
    assert.equal(reducedOpen, 1, "prefers-reduced-motion snaps open immediately");
    await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 4, y: 4 });
    const reducedClosed = await chrome.evaluate(
      `parseFloat(getComputedStyle(document.getElementById("preview-pane")).getPropertyValue("--sb-v-open"))`,
    );
    assert.equal(reducedClosed, 0, "prefers-reduced-motion snaps closed immediately");
  } finally {
    await chrome.send("Emulation.setEmulatedMedia", { features: [] });
  }

  // Nav scrollbar directly beside .resize-handle stays open on top of the visible thumb
  // while .resize-handle retains its col-resize grab zone on the divider / main gutter side.
  const splitBox = await chrome.evaluate(`(() => {
    const tc = document.getElementById("split-tree-content");
    const pane = document.getElementById("split-tree-pane");
    tc.scrollIntoView({ block: "center" });
    const r = tc.getBoundingClientRect();
    const pr = pane.getBoundingClientRect();
    const cs = getComputedStyle(document.documentElement);
    const borderW = parseFloat(cs.getPropertyValue("--scrollbar-thumb-border-width"));
    const restW = parseFloat(cs.getPropertyValue("--scrollbar-thumb-rest-width"));
    const thumbCenterX = r.right - borderW - restW / 2;
    const y = r.top + r.height / 2;
    const dividerGrabX = pr.right + 2;
    return {
      thumbCenterX,
      y,
      dividerGrabX,
      thumbHitId: document.elementFromPoint(thumbCenterX, y)?.id ?? null,
      dividerHitId: document.elementFromPoint(dividerGrabX, y)?.id ?? null,
    };
  })()`);
  assert.equal(
    splitBox.thumbHitId,
    "split-tree-content",
    `.resize-handle must not cover #tree-content scrollbar thumb (hit ${splitBox.thumbHitId})`,
  );
  assert.equal(
    splitBox.dividerHitId,
    "split-resize-handle",
    `.resize-handle retains col-resize grab zone into main gutter (hit ${splitBox.dividerHitId})`,
  );
  await chrome.send("Input.dispatchMouseEvent", {
    type: "mouseMoved",
    x: splitBox.thumbCenterX,
    y: splitBox.y,
  });
  await new Promise((r) => setTimeout(r, 260));
  const navThumbOpen = await chrome.evaluate(
    `parseFloat(getComputedStyle(document.getElementById("split-tree-content")).getPropertyValue("--sb-v-open"))`,
  );
  assert.equal(
    navThumbOpen,
    1,
    "hovering directly over nav scrollbar thumb opens and stays open beside .resize-handle",
  );
  await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 4, y: 4 });
  await new Promise((r) => setTimeout(r, 260));

  // Forced-colors mode maps thumb and border tokens to system colors while preserving slim gutters.
  let forced;
  await chrome.send("Emulation.setEmulatedMedia", {
    features: [{ name: "forced-colors", value: "active" }],
  });
  try {
    forced = await measureAll();
  } finally {
    await chrome.send("Emulation.setEmulatedMedia", { features: [] });
  }
  assert.equal(forced.forcedColors, true, "forced-colors emulation active");
  assert.equal(forced.tokens.thumb.toLowerCase(), "buttontext");
  assert.equal(forced.tokens.thumbHover.toLowerCase(), "highlight");
  assert.equal(forced.tokens.thumbBorder.toLowerCase(), "canvas");
  const expectedForcedWidth = parseFloat(forced.tokens.width);
  expectAxis(forced.surfaces, "tree-content", "x", expectedForcedWidth, "auto", "[forced] ");
  expectIdleVertical(forced.surfaces, "tree-content-idle", expectedForcedWidth, "[forced] ");
  expectAxis(forced.surfaces, "preview-pane", "x", expectedForcedWidth, "auto", "[forced] ");
  expectIdleVertical(forced.surfaces, "preview-pane-idle", expectedForcedWidth, "[forced] ");
  expectAxis(forced.surfaces, "network-status-body", "x", expectedForcedWidth, "auto", "[forced] ");
  expectIdleVertical(forced.surfaces, "network-status-body-idle", expectedForcedWidth, "[forced] ");
  expectAxis(forced.surfaces, "kpress-code", "y", expectedForcedWidth, "auto", "[forced] ");
  expectAxis(forced.surfaces, "kpress-toc-docked", "x", 0, "none", "[forced] ");

  process.stdout.write(
    `scrollbars in Chrome: ok (width=${forced.tokens.width}, rest=${forced.tokens.restWidth}, border=${forced.tokens.borderWidth}, surfaces=${Object.keys(forced.surfaces).length})\n`,
  );
} finally {
  if (chrome) {
    await chrome.close();
  }
  server.close();
}
