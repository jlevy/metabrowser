// Browser checks for the report-only Code summary: lazy loading, keyboard focus,
// theme contrast, layout, ignored scope, and retained tab state.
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
const SUMMARY = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-summary-totals')`;
const IGNORED = `document.querySelector('${ACTIVE} [data-active-view="true"] input[data-chip-check="ca-include-ignored"]')`;
const DIAGNOSTICS = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-diagnostics .section-disclosure-trigger')`;
const RETRY = `document.querySelector('${ACTIVE} [data-active-view="true"] .ca-retry-btn')`;

const inspectLayout = `(() => {
  const root = document.querySelector('${ACTIVE} [data-active-view="true"] .ca-root');
  const bounds = root.getBoundingClientRect();
  const cells = [...root.querySelectorAll('.ca-language-table th, .ca-language-table td, .ca-folder-row')];
  return {
    width: Math.round(bounds.width),
    viewportWidth: innerWidth,
    overflow: Math.max(0, root.scrollWidth - root.clientWidth),
    clipped: cells.filter((cell) => {
      const rect = cell.getBoundingClientRect();
      return rect.left < bounds.left - 1 || rect.right > bounds.right + 1;
    }).length,
    tables: root.querySelectorAll('table').length,
    languageRows: [...root.querySelectorAll('.ca-language-table tbody tr')].map((row) => row.textContent.trim()),
    folders: [...root.querySelectorAll('.ca-folder-row')].map((row) => row.textContent.trim()),
    coverage: root.querySelector('.ca-coverage')?.textContent.trim(),
    summary: root.querySelector('.ca-summary-totals')?.textContent.trim(),
    visualizations: root.querySelectorAll('canvas, .ca-viz-slot, [data-chip-key]').length,
    diagnosticsExpanded: root.querySelector('.ca-diagnostics .section-disclosure-trigger')?.getAttribute('aria-expanded'),
    diagnosticsHidden: root.querySelector('.ca-diagnostics-body')?.hidden,
    interactiveLanguageRows: root.querySelectorAll('.ca-language-table tbody tr[tabindex], .ca-language-table tbody button').length,
    fontSize: getComputedStyle(root.querySelector('.ca-summary-totals')).fontSize,
    bodyFontSize: getComputedStyle(root).fontSize,
  };
})()`;
const inspectTheme = `(() => {
  const root = document.querySelector('${ACTIVE} [data-active-view="true"] .ca-root');
  const summary = root.querySelector('.ca-summary-totals');
  const swatch = root.querySelector('[data-distribution-key="family:python"]');
  const palette = window.metabrowser.fileTypes.distributionColor('family:python');
  const theme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  const probe = document.createElement('span');
  probe.style.backgroundColor = palette[theme];
  document.body.append(probe);
  const expectedSwatchColor = getComputedStyle(probe).backgroundColor;
  probe.remove();
  return {
    color: getComputedStyle(summary).color,
    background: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(),
    swatchColor: swatch ? getComputedStyle(swatch).backgroundColor : null,
    expectedSwatchColor,
    visible: summary.getBoundingClientRect().height > 0,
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
  const codeAssets = [
    "code-analysis-view.js",
    "code-analysis-model.js",
    "code-analysis.css",
    "viz-stage.js",
    "plate-host.js",
    "terrain-layout.js",
    "bowtie-layout.js",
    "karyotype-layout.js",
  ];
  const eagerLoaded = await chrome.evaluate(`performance.getEntriesByType('resource')
    .map((entry) => new URL(entry.name).pathname)
    .filter((name) => name.startsWith('/plugin-static/code-analysis/') &&
      ${JSON.stringify(codeAssets)}.some((asset) => name.endsWith('/' + asset)))`);
  const requestsBeforeOpen = requests.length;
  await chrome.evaluate(`${CODE_TAB}.click()`);
  await chrome.waitFor(`${SUMMARY} !== null && ${IGNORED} !== null`, 30000);
  await chrome.waitFor(
    `Boolean(document.querySelector('link[href*="/plugin-static/code-analysis/"][href$="/code-analysis.css"]')?.sheet)`,
    10000,
  );
  const initial = await chrome.evaluate(inspectLayout);
  const initiallyChecked = await chrome.evaluate(`${IGNORED}.checked`);

  // Space must keep checkbox focus through replacement of the report. Tab then
  // reaches Diagnostics, the only remaining control after the scope checkbox.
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
  await chrome.waitFor(`${IGNORED}.checked && ${SUMMARY}?.textContent.includes('145')`, 30000);
  const afterSpace = await chrome.evaluate(`({
    sameControl: ${IGNORED} === window.codeSummaryCheckbox,
    focused: document.activeElement === ${IGNORED},
    checked: ${IGNORED}.checked,
    summary: ${SUMMARY}.textContent.trim(),
  })`);
  await key("Tab", "Tab", 9);
  const afterTab = await chrome.evaluate(`({
    diagnosticsFocused: document.activeElement === ${DIAGNOSTICS},
    tag: document.activeElement.tagName,
  })`);
  await key(" ", "Space", 32);
  const diagnosticsOpened = await chrome.evaluate(
    `${DIAGNOSTICS}.getAttribute('aria-expanded') === 'true'`,
  );

  await chrome.evaluate(`document.documentElement.setAttribute('data-theme', 'light')`);
  const light = await chrome.evaluate(inspectTheme);
  await chrome.evaluate(`document.documentElement.setAttribute('data-theme', 'dark')`);
  const dark = await chrome.evaluate(inspectTheme);
  const beforeRevisit = requests.length;
  await chrome.evaluate(`${OVERVIEW_TAB}.click()`);
  await chrome.waitFor(`${OVERVIEW_TAB}.classList.contains('active')`, 10000);
  await chrome.evaluate(`${CODE_TAB}.click()`);
  await chrome.waitFor(`${SUMMARY} !== null`, 10000);
  const retained = await chrome.evaluate(`({ checked: ${IGNORED}.checked,
    summary: ${SUMMARY}.textContent.trim(),
    diagnosticsExpanded: ${DIAGNOSTICS}.getAttribute('aria-expanded'),
  })`);
  const requestsAfterRevisit = requests.length;

  await chrome.send("Emulation.setDeviceMetricsOverride", {
    width: 720,
    height: 900,
    deviceScaleFactor: 2,
    mobile: false,
  });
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
  const resources = await chrome.evaluate(
    `performance.getEntriesByType('resource').map((entry) => new URL(entry.name).pathname)`,
  );
  const forbiddenLoaded = resources.filter(
    (name) =>
      name.startsWith("/plugin-static/code-analysis/") &&
      codeAssets.slice(3).some((asset) => name.endsWith(`/${asset}`)),
  );
  process.stdout.write(
    `${JSON.stringify({
      eagerLoaded,
      requestsBeforeOpen,
      initial,
      initiallyChecked,
      afterSpace,
      afterTab,
      diagnosticsOpened,
      light,
      dark,
      retained,
      beforeRevisit,
      requestsAfterRevisit,
      narrow,
      forbiddenLoaded,
      requests: requests.slice(0, requestsAfterRevisit),
      retryFocused,
      recoveredFocus,
    })}\n`,
  );
} finally {
  await chrome?.close();
  await server.stop();
}
