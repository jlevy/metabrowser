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
// 6. The keyboard list opens symbol ranges, restores focus on Back, and closes on Escape.
import assert from "node:assert/strict";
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
    const excludeChip = document.querySelector('[data-chip-key="ca-ignored"][data-chip-value="exclude"]');
    return {
      excludeChecked: excludeChip?.getAttribute("aria-checked") === "true",
      kpis: document.querySelectorAll(".ca-kpi-card").length,
      sections: [...document.querySelectorAll(".ca-tables-region > section[data-section]")].map((s) => s.dataset.section),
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

  // Return to the folder and use real keyboard events with larger text in dark mode.
  await chrome.send("Emulation.setEmulatedMedia", {
    features: [
      { name: "prefers-reduced-motion", value: "reduce" },
      { name: "prefers-color-scheme", value: "dark" },
    ],
  });
  const backToCode = async () => {
    await chrome.evaluate("history.back()");
    await chrome.waitFor(`${ACTIVE_VIEWPORT}?.querySelector("canvas")?.width > 0`, 15000);
  };
  const press = async (key, windowsVirtualKeyCode) => {
    for (const type of ["keyDown", "keyUp"]) {
      await chrome.send("Input.dispatchKeyEvent", {
        type,
        key,
        code: key,
        windowsVirtualKeyCode,
        text: type === "keyDown" && key === "Enter" ? "\r" : "",
      });
    }
  };
  const browser = `${ACTIVE_VIEWPORT}.parentElement.querySelector(".ca-source-browser")`;
  const list = `${browser}.querySelector("select[size]")`;
  await backToCode();
  await chrome.evaluate(`(() => {
    ${browser}.style.fontSize = "150%";
    ${browser}.querySelector("summary").focus();
  })()`);
  await press("Enter", 13);
  await chrome.waitFor(`${browser}.open && ${list}.options.length > 1`);
  await press("Tab", 9);
  assert.equal(
    await chrome.evaluate(`document.activeElement === ${browser}.querySelector("select")`),
    true,
  );
  await press("Tab", 9);
  assert.equal(await chrome.evaluate(`document.activeElement === ${list}`), true);
  const { nodes } = await chrome.send("Accessibility.getFullAXTree");
  assert.ok(
    nodes.some(
      (node) => node.role?.value === "listbox" && node.name?.value === "Symbols and dependencies",
    ),
  );
  await press("ArrowDown", 40);
  const keyboard = await chrome.evaluate(`({
    label: ${list}.selectedOptions[0].textContent,
    fits: ${list}.clientWidth <= ${browser}.clientWidth,
    focus: getComputedStyle(${list}).outlineStyle,
    theme: document.documentElement.dataset.theme,
    reduced: matchMedia("(prefers-reduced-motion: reduce)").matches,
  })`);
  await press("Enter", 13);
  await chrome.waitFor(`location.pathname.endsWith("/src/a.py") && location.hash === "#L4-L12"`);
  await backToCode();
  await chrome.waitFor(`document.activeElement === ${list}`);
  await press("ArrowDown", 40);
  assert.equal(
    await chrome.evaluate(`${list}.selectedOptions[0].textContent`),
    "Depends on src/b.py",
  );
  await press("Enter", 13);
  await chrome.waitFor(
    `location.pathname.endsWith("/src/b.py") && document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn.active[data-tab="source"]') !== null`,
  );
  await backToCode();
  await chrome.waitFor(`document.activeElement === ${list}`);
  await press("Escape", 27);
  await chrome.waitFor(
    `!${browser}.open && document.activeElement === ${browser}.querySelector("summary")`,
  );

  // A file-only Source jump must round-trip even for Markdown, which opens in
  // Document by default. History and reload have only the URL to select the view.
  await press("Enter", 13);
  await chrome.waitFor(`${browser}.open && ${list}.options.length > 0`);
  await chrome.evaluate(`(() => {
    const file = ${browser}.querySelector("select");
    file.value = "README.md";
    file.dispatchEvent(new Event("change"));
    ${list}.focus();
  })()`);
  assert.equal(await chrome.evaluate(`${list}.selectedOptions[0].textContent`), "README.md");
  await press("Enter", 13);
  const markdownSource = `location.pathname.endsWith("/README.md") && location.search === "?plain=1" &&
    document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"][data-rendered-path="README.md"][data-active-view="source"]') !== null`;
  await chrome.waitFor(markdownSource);
  await backToCode();
  await chrome.waitFor(`document.activeElement === ${list}`);
  await chrome.evaluate("history.forward()");
  await chrome.waitFor(markdownSource);
  await chrome.send("Page.reload", {});
  await chrome.waitFor(
    `performance.getEntriesByType("navigation")[0]?.type === "reload" && ${markdownSource}`,
  );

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
      keyboard,
    })}\n`,
  );
} finally {
  await chrome?.close();
  await server.stop();
}
