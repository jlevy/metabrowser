// Focused paint-exempt Chrome verification for the Code Analysis folder tab:
//
// 1. Plain folder Overview load fetches ZERO lazy Code tab assets (`code-analysis-view.js`,
//    `code-analysis.css`, `viz-stage.js`, `plate-host.js`, `*-layout.js`).
// 2. Opening the Code tab defaults to `Exclude ignored`, renders KPIs + 6 breakdown tables,
//    and paints DPR-scaled Canvas2D Terrain, Bow-Tie, and Karyotype plates with real pixels.
// 3. Switching `data-theme` between light and dark updates resolved OKLCH palette tokens and
//    repaints the canvas with distinct theme background pixels.
// 4. Switching tabs (Code -> Overview -> Code) suspends and releases GPU canvas backing
//    stores (`0x0`) on leave and restores full DPR backing stores on return.
// 5. Clicking a Micro-Locus symbol block in Karyotype navigates straight to `#Lstart-Lend`
//    in Metabrowser's Source view.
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

const PLATE_HOST_MODULE = `performance.getEntriesByType("resource").map((e) => e.name).find((n) => new URL(n).pathname.endsWith("/plate-host.js"))`;
const CODE_TAB = `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn[data-tab="code"]')`;
const OVERVIEW_TAB = `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn[data-tab="overview"]')`;
const ACTIVE_VIEWPORT = `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > [data-active-view="true"] .ca-plate-viewport')`;

const sampleCanvas = `(async () => {
  const modUrl = ${PLATE_HOST_MODULE};
  const { inspectCodeAnalysisPlate } = await import(modUrl);
  const vp = ${ACTIVE_VIEWPORT};
  const snap = inspectCodeAnalysisPlate(vp);
  const canvas = vp.querySelector("canvas.ca-plate-canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
  const corner = [data[0], data[1], data[2]];
  let nonCorner = 0;
  for (let i = 0; i < data.length; i += 16) {
    if (Math.abs(data[i] - corner[0]) > 4 || Math.abs(data[i + 1] - corner[1]) > 4 || Math.abs(data[i + 2] - corner[2]) > 4) {
      nonCorner += 1;
    }
  }
  return {
    plateId: snap.plateId,
    suspended: snap.suspended,
    dpr: snap.dpr,
    backingWidth: snap.backingWidth,
    backingHeight: snap.backingHeight,
    offscreenWidth: snap.offscreenWidth,
    theme: snap.theme,
    paletteBg: snap.palette?.bg ?? null,
    corner,
    nonCorner,
  };
})()`;

const server = await serve();
let chrome;
try {
  chrome = await launchChrome(process.env.CHROME_BIN, {
    profiles: process.env.CHROME_PROFILES,
  });
  await chrome.send("Emulation.setDeviceMetricsOverride", {
    width: 1280,
    height: 900,
    deviceScaleFactor: 2,
    mobile: false,
  });
  await chrome.send("Page.navigate", { url: `${base}/view/` });
  await chrome.waitFor(`${CODE_TAB} !== null`, 30000);

  // 1. Plain Overview load must NOT fetch any lazy Code tab assets.
  const eagerLoaded = await chrome.evaluate(`(() => {
    const names = performance.getEntriesByType("resource").map((e) => e.name);
    const forbidden = [
      "code-analysis-view.js",
      "code-analysis.css",
      "viz-stage.js",
      "plate-host.js",
      "terrain-layout.js",
      "bowtie-layout.js",
      "karyotype-layout.js",
    ];
    return forbidden.filter((f) => names.some((n) => new URL(n).pathname.endsWith("/" + f)));
  })()`);

  // 2. Open Code tab and verify default ignored=exclude, KPIs, tables, and Terrain paint.
  await chrome.evaluate(`${CODE_TAB}.click()`);
  await chrome.waitFor(
    `${ACTIVE_VIEWPORT}?.querySelector("canvas.ca-plate-canvas")?.width > 0 && document.querySelectorAll(".ca-kpi-card").length === 4`,
    30000,
  );
  // Wait one frame for rAF paint to settle.
  await chrome.evaluate(
    `new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`,
  );

  const tabMeta = await chrome.evaluate(`(() => {
    const root = document.querySelector(".ca-root");
    const rootWidth = root ? root.getBoundingClientRect().width : 0;
    const showIgnored = document.querySelector('input[data-chip-check="ca-include-ignored"]');
    const headingRows = [...document.querySelectorAll(".ca-section-head")].map((el) => ({
      text: el.querySelector(".section-heading")?.textContent?.trim() ?? "",
      width: Math.round(el.getBoundingClientRect().width),
      borderBottomWidth: getComputedStyle(el).borderBottomWidth,
    }));
    const standaloneHeadings = [
      ...document.querySelectorAll(".ca-section > .section-heading:not(.ca-diagnostics-heading)"),
    ].map((el) => ({
      text: el.textContent?.trim() ?? "",
      width: Math.round(el.getBoundingClientRect().width),
      borderBottomWidth: getComputedStyle(el).borderBottomWidth,
    }));
    const pythonSwatch = document.querySelector('[data-section="code"] tbody tr:first-child .ca-swatch');
    const probe = document.createElement("span");
    const officialPy = window.metabrowser.fileTypes.distributionColor("family:python");
    probe.style.backgroundColor = officialPy.light;
    document.body.append(probe);
    const expectedPyLightBg = getComputedStyle(probe).backgroundColor;
    probe.remove();
    const totalRowInteractive = document
      .querySelector('[data-section="code"] tbody tr.ca-total-row')
      ?.classList.contains("data-grid-row-interactive");
    const ageRowsInteractive = [
      ...document.querySelectorAll('[data-section="ages"] tbody tr'),
    ].some((tr) => tr.classList.contains("data-grid-row-interactive"));
    const firstLangRowInteractive = document
      .querySelector('[data-section="code"] tbody tr:first-child')
      ?.classList.contains("data-grid-row-interactive");
    return {
      showIgnoredPresent: showIgnored !== null,
      showIgnoredChecked: showIgnored?.checked === true,
      droppedChoosersCount: document.querySelectorAll('[data-chip-key="ca-size"], [data-chip-key="ca-time"], [data-chip-key="ca-ignored"]').length,
      kpis: document.querySelectorAll(".ca-kpi-card").length,
      sections: [...document.querySelectorAll(".ca-tables-region > section[data-section]")].map((s) => s.dataset.section),
      rootWidth: Math.round(rootWidth),
      headingRows,
      standaloneHeadings,
      pythonDistributionKey: pythonSwatch?.getAttribute("data-distribution-key") ?? null,
      pythonSwatchLightBg: pythonSwatch ? getComputedStyle(pythonSwatch).backgroundColor : null,
      expectedPyLightBg,
      totalRowInteractive: Boolean(totalRowInteractive),
      ageRowsInteractive,
      firstLangRowInteractive: Boolean(firstLangRowInteractive),
    };
  })()`);
  const terrainLight = await chrome.evaluate(sampleCanvas);

  // 3. Switch to Bow-Tie plate and sample pixels.
  await chrome.evaluate(
    `document.querySelector('[data-chip-key="ca-viz-mode"][data-chip-value="bowtie"]').click()`,
  );
  await chrome.waitFor(
    `(async () => { const { inspectCodeAnalysisPlate } = await import(${PLATE_HOST_MODULE}); return inspectCodeAnalysisPlate(${ACTIVE_VIEWPORT})?.plateId === "bowtie"; })()`,
    10000,
  );
  await chrome.evaluate(
    `new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`,
  );
  const bowtieLight = await chrome.evaluate(sampleCanvas);

  // 4. Toggle dark theme and confirm OKLCH palette & canvas corner pixel change.
  await chrome.evaluate(`document.documentElement.setAttribute("data-theme", "dark")`);
  await chrome.evaluate(
    `new Promise((r) => setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(r)), 150))`,
  );
  const bowtieDark = await chrome.evaluate(sampleCanvas);
  await chrome.evaluate(`document.documentElement.setAttribute("data-theme", "light")`);
  await chrome.evaluate(
    `new Promise((r) => setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(r)), 150))`,
  );

  // 5. Switch to Overview -> Code tab surface suspends and releases GPU canvas backing stores.
  await chrome.evaluate(`${OVERVIEW_TAB}.click()`);
  await chrome.evaluate(`new Promise((r) => setTimeout(r, 200))`);
  const suspendedState = await chrome.evaluate(`(async () => {
    const { inspectCodeAnalysisPlate } = await import(${PLATE_HOST_MODULE});
    const vp = document.querySelector('.ca-plate-viewport');
    const snap = vp ? inspectCodeAnalysisPlate(vp) : null;
    return snap ? { suspended: snap.suspended, backingWidth: snap.backingWidth, offscreenWidth: snap.offscreenWidth } : null;
  })()`);

  // Return to Code tab -> resumes cleanly with full DPR backing stores.
  await chrome.evaluate(`${CODE_TAB}.click()`);
  await chrome.waitFor(
    `${ACTIVE_VIEWPORT}?.querySelector("canvas.ca-plate-canvas")?.width > 0`,
    15000,
  );
  await chrome.evaluate(
    `new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`,
  );
  const resumedState = await chrome.evaluate(sampleCanvas);

  // 6. Switch to Karyotype and click first Micro-Locus symbol block -> navigates to #Lstart-Lend in Source view.
  await chrome.evaluate(
    `document.querySelector('[data-chip-key="ca-viz-mode"][data-chip-value="karyotype"]').click()`,
  );
  await chrome.waitFor(
    `(async () => { const { inspectCodeAnalysisPlate } = await import(${PLATE_HOST_MODULE}); return inspectCodeAnalysisPlate(${ACTIVE_VIEWPORT})?.plateId === "karyotype"; })()`,
    10000,
  );
  await chrome.evaluate(
    `new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`,
  );
  const karyotypeLight = await chrome.evaluate(sampleCanvas);

  const symTarget = await chrome.evaluate(`(async () => {
    const { inspectCodeAnalysisPlate } = await import(${PLATE_HOST_MODULE});
    const vp = ${ACTIVE_VIEWPORT};
    const canvas = vp.querySelector("canvas.ca-plate-canvas");
    const snap = inspectCodeAnalysisPlate(vp);
    const block = snap.layout?.defaultBlocks?.[0];
    if (!block) return null;
    canvas.scrollIntoView({ block: "center" });
    await new Promise((r) => requestAnimationFrame(r));
    const rect = canvas.getBoundingClientRect();
    return {
      path: snap.layout.defaultFile.servedPath,
      name: block.symbol.name,
      startLine: block.symbol.startLine,
      endLine: block.symbol.endLine,
      x: rect.left + block.x + block.w * 0.5,
      y: rect.top + block.y + block.h * 0.5,
    };
  })()`);

  let navigated = null;
  if (symTarget) {
    for (const type of ["mousePressed", "mouseReleased"]) {
      await chrome.send("Input.dispatchMouseEvent", {
        type,
        x: symTarget.x,
        y: symTarget.y,
        button: "left",
        clickCount: 1,
      });
    }
    const ok = await chrome
      .waitFor(
        `decodeURIComponent(location.pathname).endsWith(${JSON.stringify(`/${symTarget.path}`)}) && /^#L\\d+/.test(location.hash)`,
        15000,
      )
      .then(
        () => true,
        () => false,
      );
    navigated = await chrome.evaluate(`({
      ok: ${JSON.stringify(ok)},
      pathname: decodeURIComponent(location.pathname),
      hash: location.hash,
    })`);
  }

  process.stdout.write(
    `${JSON.stringify({
      eagerLoaded,
      tabMeta,
      terrainLight,
      bowtieLight,
      bowtieDark,
      suspendedState,
      resumedState,
      karyotypeLight,
      symTarget,
      navigated,
    })}\n`,
  );
} finally {
  await chrome?.close();
  await server.stop();
}
