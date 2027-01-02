// Browser checks for the Code Analysis tab: lazy loading, keyboard focus,
// real Canvas2D painting for Code River & Complexity Contours in both Light and Dark themes,
// official family swatch parity, layout at 1280px and 720px, Cycle Inspector, and retention.
import { spawn } from "node:child_process";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const [metab, root, port, state] = process.argv.slice(2);
const base = `http://127.0.0.1:${port}`;

async function serve() {
  const server = spawn(
    metab,
    [
      "serve",
      root,
      "--no-open",
      "--port",
      port,
      "--cache-dir",
      path.join(state, "cache"),
      "--config-dir",
      path.join(state, "config"),
    ],
    {
      stdio: ["ignore", "pipe", "pipe"],
      env: { ...process.env, METABROWSER_LOG_LEVEL: "WARNING" },
    },
  );
  const exited = new Promise((resolve) => server.once("exit", resolve));
  let output = "";
  await new Promise((resolve, reject) => {
    const bound = setTimeout(() => reject(new Error(`no server: ${output}`)), 30000);
    const read = (chunk) => {
      output += chunk;
      if (output.includes("Serving ") && output.includes(base)) {
        clearTimeout(bound);
        resolve();
      }
    };
    server.stdout.on("data", read);
    server.stderr.on("data", read);
    server.once("exit", () => reject(new Error(`server exited: ${output}`)));
  });
  return {
    async stop() {
      server.kill("SIGTERM");
      let bound;
      await Promise.race([exited, new Promise((resolve) => (bound = setTimeout(resolve, 20000)))]);
      clearTimeout(bound);
      if (server.exitCode === null && server.signalCode === null) {
        server.kill("SIGKILL");
        await exited;
      }
    },
  };
}

const ACTIVE = '#preview-pane > .preview-surface-host[data-surface-state="active"]';
const CODE_TAB = `document.querySelector('${ACTIVE} > .tab-bar > .tab-btn[data-tab="code"]')`;
const OVERVIEW_TAB = `document.querySelector('${ACTIVE} > .tab-bar > .tab-btn[data-tab="overview"]')`;
const SUMMARY = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-language-table tfoot .ca-total-row')`;
const IGNORED = `document.querySelector('${ACTIVE} [data-active-view="true"] input[data-chip-check="ca-include-ignored"]')`;
const DIAGNOSTICS = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-diagnostics .section-disclosure-trigger')`;
const RETRY = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-retry-btn')`;
const HOTSPOTS = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-hotspots')`;
const RIVER_CANVAS = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-river-stage canvas')`;
const CONTOURS_CANVAS = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-contours-stage canvas')`;
const CYCLE_BADGE = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-cycle-badge')`;
const CYCLE_INSPECTOR = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-cycle-inspector')`;

const inspectCanvasSample = `((canvas) => {
  if (!canvas || canvas.width === 0 || canvas.height === 0) {
    return { width: 0, height: 0, distinctColors: 0, checksum: 0 };
  }
  const ctx = canvas.getContext('2d');
  const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
  const colors = new Set();
  let checksum = 0;
  const stride = Math.max(4, Math.floor(data.length / 4000) * 4);
  for (let i = 0; i < data.length; i += stride) {
    const r = data[i];
    const g = data[i + 1];
    const b = data[i + 2];
    const a = data[i + 3];
    if (a > 0) {
      colors.add((r << 16) | (g << 8) | b);
      checksum = (checksum * 31 + r * 3 + g * 5 + b * 7) % 1000000007;
    }
  }
  return {
    width: canvas.width,
    height: canvas.height,
    distinctColors: colors.size,
    checksum,
  };
})`;

const inspectLayout = `(() => {
  const root = document.querySelector('${ACTIVE} [data-active-view="true"] .ca-root');
  const bounds = root.getBoundingClientRect();
  const cells = [...root.querySelectorAll('.ca-language-table th, .ca-language-table td, .ca-folder-row')];
  const river = root.querySelector('.ca-river-stage canvas');
  const contours = root.querySelector('.ca-contours-stage canvas');
  const sample = ${inspectCanvasSample};
  return {
    width: Math.round(bounds.width),
    viewportWidth: innerWidth,
    overflow: Math.max(0, root.scrollWidth - root.clientWidth),
    clipped: cells.filter((cell) => {
      const rect = cell.getBoundingClientRect();
      return rect.left < bounds.left - 1 || rect.right > bounds.right + 1;
    }).length,
    languageRows: [...root.querySelectorAll('.ca-language-table tbody tr')].map((row) => row.textContent.trim()),
    folders: [...root.querySelectorAll('.ca-folder-row')].map((row) => row.textContent.trim()),
    coverage: root.querySelector('.ca-coverage')?.textContent.trim(),
    summary: [...root.querySelectorAll('.ca-language-table tfoot .ca-total-row th, .ca-language-table tfoot .ca-total-row td')].map((cell) => cell.textContent.trim()).join(' '),
    hotspotRows: root.querySelectorAll('.ca-hotspot-table tbody tr').length,
    reviewNotes: root.querySelectorAll('.ca-margin-note').length,
    playheadVisible: Boolean(root.querySelector('.ca-river-playhead') && !root.querySelector('.ca-river-playhead').hidden),
    riverCanvas: sample(river),
    contoursCanvas: sample(contours),
    diagnosticsExpanded: root.querySelector('.ca-diagnostics .section-disclosure-trigger')?.getAttribute('aria-expanded'),
    diagnosticsHidden: root.querySelector('.ca-diagnostics-body')?.hidden,
    fontSize: getComputedStyle(root.querySelector('.ca-language-table tfoot .ca-total-row')).fontSize,
    bodyFontSize: getComputedStyle(root).fontSize,
  };
})()`;

const inspectTheme = `(() => {
  const root = document.querySelector('${ACTIVE} [data-active-view="true"] .ca-root');
  const summary = root.querySelector('.ca-language-table tfoot .ca-total-row');
  const swatch = root.querySelector('[data-distribution-key="family:python"]');
  const palette = window.metabrowser.fileTypes.distributionColor('family:python');
  const theme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  const probe = document.createElement('span');
  probe.style.backgroundColor = palette[theme];
  document.body.append(probe);
  const expectedSwatchColor = getComputedStyle(probe).backgroundColor;
  probe.remove();
  const sample = ${inspectCanvasSample};
  return {
    color: getComputedStyle(summary).color,
    background: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(),
    swatchColor: swatch ? getComputedStyle(swatch).backgroundColor : null,
    expectedSwatchColor,
    visible: summary.getBoundingClientRect().height > 0,
    riverCanvas: sample(root.querySelector('.ca-river-stage canvas')),
    contoursCanvas: sample(root.querySelector('.ca-contours-stage canvas')),
  };
})()`;

const server = await serve();
let chrome;
try {
  chrome = await launchChrome(process.env.CHROME_BIN, { profiles: process.env.CHROME_PROFILES });
  const requests = [];
  chrome.on("Network.requestWillBeSent", ({ request }) => {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/api/plugin/code-analysis/")) {
      requests.push({
        route: url.pathname.split("/").at(-1),
        params: Object.fromEntries(url.searchParams),
      });
    }
  });
  await chrome.send("Network.enable");
  await chrome.send("Emulation.setDeviceMetricsOverride", {
    width: 1280,
    height: 900,
    deviceScaleFactor: 2,
    mobile: false,
  });
  await chrome.send("Page.navigate", { url: `${base}/view/` });
  await chrome.waitFor(`${CODE_TAB} !== null`, 30000);
  const lazyAssets = [
    "code-analysis-view.js",
    "code-analysis-model.js",
    "code-analysis.css",
    "viz-canvas.js",
    "canvas-motion.js",
    "cycle-inspector.js",
    "complexity-contours-engine.js",
    "complexity-contours-panel.js",
    "code-river-engine.js",
    "code-river-panel.js",
  ];
  const eagerLoaded = await chrome.evaluate(`performance.getEntriesByType('resource')
    .map((entry) => new URL(entry.name).pathname)
    .filter((name) => name.startsWith('/plugin-static/code-analysis/') &&
      ${JSON.stringify(lazyAssets)}.some((asset) => name.endsWith('/' + asset)))`);
  const requestsBeforeOpen = requests.length;

  await chrome.evaluate(`${CODE_TAB}.click()`);
  await chrome.waitFor(
    `${SUMMARY} !== null && ${IGNORED} !== null && ${HOTSPOTS} !== null && (${RIVER_CANVAS}?.width ?? 0) > 0 && (${CONTOURS_CANVAS}?.width ?? 0) > 0 && Boolean(document.querySelector('${ACTIVE} [data-active-view="true"] .ca-river-playhead') && !document.querySelector('${ACTIVE} [data-active-view="true"] .ca-river-playhead').hidden)`,
    30000,
  );
  await chrome.waitFor(
    `Boolean(document.querySelector('link[href*="/plugin-static/code-analysis/"][href$="/code-analysis.css"]')?.sheet)`,
    10000,
  );
  // Allow one animation frame so dual-buffer cross-dissolve settles before sampling pixels.
  await chrome.evaluate(
    `new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`,
  );
  const initial = await chrome.evaluate(inspectLayout);
  const initiallyChecked = await chrome.evaluate(`${IGNORED}.checked`);

  // Open Cycle Inspector via header badge and confirm loop renders.
  await chrome.evaluate(`${CYCLE_BADGE}?.click()`);
  await chrome.waitFor(`${CYCLE_INSPECTOR} !== null`, 10000);
  const cycleInspectorText = await chrome.evaluate(`${CYCLE_INSPECTOR}.textContent.trim()`);

  // Space must keep checkbox focus through replacement of the report.
  await chrome.evaluate(`${IGNORED}.focus(); window.codeSummaryCheckbox = ${IGNORED}`);
  async function key(key, code, virtualKey) {
    for (const type of ["keyDown", "keyUp"]) {
      await chrome.send("Input.dispatchKeyEvent", {
        type,
        key,
        code,
        ...(key === "Enter" && type === "keyDown" ? { text: "\r" } : {}),
        windowsVirtualKeyCode: virtualKey,
        nativeVirtualKeyCode: virtualKey,
      });
    }
  }
  await key(" ", "Space", 32);
  await chrome.waitFor(
    `${IGNORED}.checked && ${SUMMARY}?.textContent.includes('145') && ${HOTSPOTS} !== null`,
    30000,
  );
  const afterSpace = await chrome.evaluate(`({
    sameControl: ${IGNORED} === window.codeSummaryCheckbox,
    focused: document.activeElement === ${IGNORED},
    checked: ${IGNORED}.checked,
    summary: ${SUMMARY}.textContent.trim(),
  })`);

  await chrome.evaluate(`${DIAGNOSTICS}.click()`);
  const diagnosticsOpened = await chrome.evaluate(
    `${DIAGNOSTICS}.getAttribute('aria-expanded') === 'true'`,
  );

  await chrome.evaluate(`document.documentElement.setAttribute('data-theme', 'light')`);
  await chrome.evaluate(
    `new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`,
  );
  const light = await chrome.evaluate(inspectTheme);
  await chrome.evaluate(`document.documentElement.setAttribute('data-theme', 'dark')`);
  await chrome.evaluate(
    `new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`,
  );
  const dark = await chrome.evaluate(inspectTheme);

  const beforeRevisit = requests.length;
  await chrome.evaluate(`${OVERVIEW_TAB}.click()`);
  await chrome.waitFor(`${OVERVIEW_TAB}.classList.contains('active')`, 10000);
  await chrome.evaluate(`${CODE_TAB}.click()`);
  await chrome.waitFor(`${SUMMARY} !== null && (${RIVER_CANVAS}?.width ?? 0) > 0`, 10000);
  const retained = await chrome.evaluate(`({
    checked: ${IGNORED}.checked,
    summary: ${SUMMARY}.textContent.trim(),
    diagnosticsExpanded: ${DIAGNOSTICS}.getAttribute('aria-expanded'),
    riverRestored: (${RIVER_CANVAS}?.width ?? 0) > 0,
    contoursRestored: (${CONTOURS_CANVAS}?.width ?? 0) > 0,
  })`);
  const requestsAfterRevisit = requests.length;

  await chrome.send("Emulation.setDeviceMetricsOverride", {
    width: 720,
    height: 900,
    deviceScaleFactor: 2,
    mobile: false,
  });
  await chrome.evaluate(
    `new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`,
  );
  const narrow = await chrome.evaluate(inspectLayout);
  // A failed keyboard retry should be immediately repeatable. Once it succeeds,
  // focus should remain in the report, even though the Retry button is gone.
  await chrome.send("Network.setBlockedURLs", { urls: ["*code-analysis/report*"] });
  await chrome.evaluate(`${IGNORED}.click()`);
  await chrome.waitFor(`${RETRY} !== null`, 10000);
  await chrome.evaluate(`${RETRY}.focus(); window.firstRetry = ${RETRY}`);
  await key("Enter", "Enter", 13);
  await chrome.waitFor(`${RETRY} !== null && ${RETRY} !== window.firstRetry`, 10000);
  const retryFocused = await chrome.evaluate(`document.activeElement === ${RETRY}`);
  await chrome.send("Network.setBlockedURLs", { urls: [] });
  await key("Enter", "Enter", 13);
  await chrome.waitFor(`${SUMMARY} !== null`, 30000);
  const recoveredFocus = await chrome.evaluate(`document.activeElement === ${DIAGNOSTICS}`);
  process.stdout.write(
    `${JSON.stringify({
      eagerLoaded,
      requestsBeforeOpen,
      initial,
      initiallyChecked,
      cycleInspectorText,
      afterSpace,
      diagnosticsOpened,
      light,
      dark,
      retained,
      beforeRevisit,
      requestsAfterRevisit,
      narrow,
      requests: requests.slice(0, requestsAfterRevisit),
      retryFocused,
      recoveredFocus,
    })}\n`,
  );
} finally {
  await chrome?.close();
  await server.stop();
}
