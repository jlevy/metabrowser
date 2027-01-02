// Headless Chrome E2E matrix for connectivity, MenuMeters, and Cloud Status popover:
//   Scenario 1: Header control geometry & ordering (left group #header-home ->
//               #root-details; right-aligned #nav-network-btn -> #settings-control,
//               with #nav-refresh inside #network-status-panel), calm 8-bar completed-history
//               header thumbnail placed left of the status-colored Cloud icon, stacked OKLCH
//               segments, pointer-only tooltip stability (mouseenter vs keyboard focus), and
//               Light/Dark computed WCAG contrast & distinct shapes for all 5 Cloud
//               icon states and --meter-* tokens.
//   Scenario 2: Narrow sidebar clamping (210 px), body-portaled #network-status-panel,
//               status badge + Work offline grouped on left beside pill Check now on
//               right, meter legend + 30 s volume summary + warm-amber offline shift,
//               internal body scrolling without clipping, lazy-loaded embedded event-log
//               minibrowser switching Timeline / Errors / By kind / Latency against live
//               /api/event-log/view/* routes, Work offline toggle round-trip, and Escape
//               dismissal returning focus.
//   Scenario 3: Two-plane resilience across Plane B (POST /api/source/connectivity on
//               Git repo + plain-folder online invariant under navigator.onLine=false)
//               and Plane A (CDP Network.emulateNetworkConditions drop and reconnect
//               with SSE /api/events recovering while keeping #tab-files and #tab-git).
//
// Usage:
//   CHROME_BIN=... CHROME_PROFILES=<dir> node tests/dom/connectivity-chrome.mjs '<json plan>'
import { launchChrome } from "./chrome-session.mjs";

const [rawPlan] = process.argv.slice(2);
if (!rawPlan || !process.env.CHROME_BIN || !process.env.CHROME_PROFILES) {
  throw new Error(
    "usage: CHROME_BIN=... CHROME_PROFILES=<dir> node tests/dom/connectivity-chrome.mjs '<plan>'",
  );
}

/** @type {{ gitBase: string, plainBase: string }} */
const plan = JSON.parse(rawPlan);
const STEP_MS = 20000;
const TOLERANCE_PX = 0.5;
const MIN_GRAPHIC_CONTRAST = 3.0;

const started = Date.now();
const step = (name) => process.stderr.write(`step ${name} ${Date.now() - started}ms\n`);
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const failures = [];
let checks = 0;
/**
 * @param {string} label
 * @param {boolean} ok
 * @param {unknown} [detail]
 */
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    const rendered =
      detail === ""
        ? ""
        : `: ${typeof detail === "string" ? detail : JSON.stringify(detail).slice(0, 600)}`;
    failures.push(`${label}${rendered}`);
  }
};

// Canvas sRGB alpha-compositing and WCAG 2.1 contrast calculation in real Chrome paint.
const PAINT_HELPER = `(() => {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const paint = (layers) => {
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, 1, 1);
    for (const [color, alpha] of layers) {
      ctx.globalAlpha = alpha;
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 1, 1);
    }
    return [...ctx.getImageData(0, 0, 1, 1).data];
  };
  const css = (rgba) => "rgb(" + rgba.slice(0, 3).join(" ") + ")";
  const ground = (el) => {
    const layers = [];
    for (let node = el.parentElement; node; node = node.parentElement) {
      const background = getComputedStyle(node).backgroundColor;
      const alpha = paint([[background, 1]])[3];
      if (alpha > 0) {
        layers.unshift([background, 1]);
      }
      if (alpha === 255) {
        break;
      }
    }
    layers.unshift(["rgb(255 255 255)", 1]);
    return css(paint(layers));
  };
  const luminance = (rgba) => {
    const [r, g, b] = rgba.slice(0, 3).map((v) => {
      const c = v / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a, b) => {
    const [hi, lo] = [luminance(paint([[a, 1]])), luminance(paint([[b, 1]]))].sort(
      (x, y) => y - x,
    );
    return Math.round(((hi + 0.05) / (lo + 0.05)) * 100) / 100;
  };
  return { paint, ground, contrast };
})()`;

const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles: process.env.CHROME_PROFILES,
  width: 1280,
  height: 900,
});

/** @type {Array<{ text: string }>} */
const pageExceptions = [];
/** @type {Array<{ text: string }>} */
const consoleErrors = [];
/** @type {Map<string, { url: string, method: string, postData: string | null }>} */
const pendingRequests = new Map();
/** @type {Array<{ url: string, method: string, postData: string | null, status: number }>} */
const networkLog = [];

try {
  step("chrome-launched");
  const { evaluate, on, send } = chrome;
  const waitFor = (expression, timeoutMs = STEP_MS) => chrome.waitFor(expression, timeoutMs);
  const frames = () =>
    evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))");

  on("Runtime.exceptionThrown", (params) => {
    const details = params?.exceptionDetails ?? {};
    const text = details.exception?.description || details.text || JSON.stringify(details);
    pageExceptions.push({ text: String(text) });
  });
  on("Runtime.consoleAPICalled", (params) => {
    if (params?.type === "error") {
      const text = (params.args ?? [])
        .map((arg) => arg.value ?? arg.description ?? "")
        .join(" ")
        .trim();
      consoleErrors.push({ text });
    }
  });
  on("Network.requestWillBeSent", (params) => {
    if (params?.requestId && params?.request?.url) {
      pendingRequests.set(params.requestId, {
        url: params.request.url,
        method: params.request.method ?? "GET",
        postData: typeof params.request.postData === "string" ? params.request.postData : null,
      });
    }
  });
  on("Network.responseReceived", (params) => {
    const req = params?.requestId ? pendingRequests.get(params.requestId) : null;
    if (req) {
      networkLog.push({
        url: req.url,
        method: req.method,
        postData: req.postData,
        status: params.response?.status ?? 0,
      });
    }
  });

  await send("Page.enable");
  await send("Runtime.enable");
  await send("Network.enable");

  // ── Scenario 1: Header Cloud Status control + MenuMeters geometry & contrast ──
  await send("Page.navigate", { url: `${plan.gitBase}/view/README.md` });
  await waitFor(`(() => {
    const net = window.MetabrowserNetworkStatus;
    const btn = document.getElementById("nav-network-btn");
    const tree = document.querySelector("#tab-files .tree-item");
    const md = document.querySelector(".md-body");
    return Boolean(
      net &&
      btn &&
      !btn.hasAttribute("data-tip-text") &&
      net.monitor.snapshot().serverHealth !== null &&
      window.__mbSseState === "ok" &&
      tree &&
      md
    );
  })()`);
  await frames();
  step("scenario-1-loaded");

  // Trigger one real local API fetch + poll: the compact top-bar Cloud icon always skips
  // Local traffic, so its 12 history bars stay idle. Then ingest a completed remote API +
  // Git Sync bucket into the live conveyor and verify the header icon activates remote bars
  // and glides smoothly leftward via device-pixel-snapped GPU transform.
  const localOnlyHeaderIdle = await evaluate(`(async () => {
    await fetch("/api/identity", { headers: { accept: "application/json" } });
    await window.MetabrowserNetworkStatus.monitor.pollNow();
    const bars = [...document.querySelectorAll("#nav-network-btn .nav-network-tape .nav-network-bar")];
    return bars.every((bar) => (bar.dataset.kind || "idle") === "idle");
  })()`);
  check(
    "MenuMeters header thumbnail skips Local-only traffic and stays idle",
    localOnlyHeaderIdle === true,
    { localOnlyHeaderIdle },
  );
  await evaluate(`(() => {
    const net = window.MetabrowserNetworkStatus;
    const snap = net.monitor.snapshot();
    // Advance +2 slots ahead of the server's live headSlot so ingest always
    // hard-reanchors cleanly (|driftMs| >= bucketMs / 2) regardless of the
    // wall-clock phase at test start, starting at 1200 ms (~467 ms before the
    // first 1 px glide step at dpr=1 on a 3 px / 10 s header tape). When
    // monitor.start() polls afterward, |driftMs| >= 10 s reanchors back cleanly.
    const headSlot = (snap.activityClock?.headSlot ?? 500) + 2;
    net.monitor.stop();
    net.conveyor.ingest({
      buckets: [
        [2, 1, 0, 0, 2048, 512],
        [0, 0, 0, 0, 0, 0],
      ],
      bucketS: 10,
      headSlot,
      slotOffsetMs: 1200,
      receivedAtMs: performance.now(),
    });
  })()`);
  await waitFor(
    `(() => {
    const bars = [...document.querySelectorAll("#nav-network-btn .nav-network-tape .nav-network-bar")];
    return bars.some((bar) => (bar.dataset.kind || "idle") !== "idle");
  })()`,
    5000,
  );
  await frames();

  const headerLayout = await evaluate(`(() => {
    const header = document.querySelector(".app-header");
    const home = document.getElementById("header-home");
    const info = document.getElementById("root-details");
    const settings = document.getElementById("settings-control");
    const refresh = document.getElementById("nav-refresh");
    const network = document.getElementById("nav-network-btn");
    if (!header || !home || !info || !settings || !network) {
      return null;
    }
    const order = [...header.children].map((el) => el.id || el.className);
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
    };
    const meter = network.querySelector(".nav-network-meter");
    const icon = network.querySelector(".nav-network-icon");
    const cloudSvg = icon?.querySelector("svg") ?? null;
    const cloudBody = cloudSvg?.querySelector(".nav-network-cloud-body") ?? null;
    const cloudSvgRect = cloudSvg ? cloudSvg.getBoundingClientRect() : null;
    const cloudBBox = cloudBody ? cloudBody.getBBox() : null;
    const cloudStrokeW = cloudBody ? parseFloat(getComputedStyle(cloudBody).strokeWidth) || 0 : 0;
    const cloudScaleY = cloudSvgRect ? cloudSvgRect.height / 24 : 0;
    const cloudInk =
      cloudSvgRect && cloudBBox
        ? {
            top: cloudSvgRect.top + (cloudBBox.y - cloudStrokeW / 2) * cloudScaleY,
            bottom:
              cloudSvgRect.top + (cloudBBox.y + cloudBBox.height + cloudStrokeW / 2) * cloudScaleY,
            height: (cloudBBox.height + cloudStrokeW) * cloudScaleY,
          }
        : null;
    const homeName = home.querySelector(".header-home-name");
    const homeNameRect = homeName ? homeName.getBoundingClientRect() : null;
    const homeNameCs = homeName ? getComputedStyle(homeName) : null;
    const homeNameBaseline =
      homeNameRect && homeNameCs
        ? homeNameRect.bottom - (parseFloat(homeNameCs.paddingBottom) || 0)
        : null;
    const viewport = meter?.querySelector(".nav-network-tape-viewport") ?? null;
    const tape = meter?.querySelector(".nav-network-tape") ?? null;
    const divider = meter?.querySelector(".nav-network-meter-divider") ?? null;
    const liveSlot = meter?.querySelector(".nav-network-bar-live-slot") ?? null;
    const historyBars = tape ? [...tape.querySelectorAll(".nav-network-bar")] : [];
    const liveBar = meter?.querySelector(".nav-network-bar-live") ?? null;
    const meterBox = meter ? box(meter) : null;
    const historyTrans = historyBars[0] ? getComputedStyle(historyBars[0]).transitionDuration : "";
    return {
      domOrder: {
        home: order.indexOf("header-home"),
        info: order.indexOf("root-details"),
        network: order.indexOf("nav-network-btn"),
        settings: order.indexOf("settings-control"),
        refreshInHeader: order.indexOf("nav-refresh"),
      },
      refreshInPanel: Boolean(refresh && document.getElementById("network-status-panel")?.contains(refresh)),
      hasStateDot: network.querySelector(".nav-network-state-dot") !== null,
      header: box(header),
      home: box(home),
      homeNameBaseline,
      info: box(info),
      settings: box(settings),
      network: box(network),
      meter: meterBox,
      icon: icon ? box(icon) : null,
      cloudInk,
      viewport: viewport ? box(viewport) : null,
      viewportOverflow: viewport ? getComputedStyle(viewport).overflow : "",
      hasDivider: divider !== null,
      hasLiveSlot: liveSlot !== null,
      hasLiveBar: liveBar !== null,
      historyCount: historyBars.length,
      historyTransitionDuration: historyTrans,
      tapeTransformBefore: tape ? getComputedStyle(tape).transform : "",
      bars: historyBars.map((bar) => ({
        box: box(bar),
        kind: bar.dataset.kind || "idle",
        level: parseFloat(bar.style.getPropertyValue("--nav-network-bar-level")) || 0,
        segCount: bar.querySelectorAll(".nav-network-seg").length,
      })),
    };
  })()`);

  // Wait up to 4.5 s for at least one physical-pixel (1 / dpr) glide step on the compact
  // 3 px / 10 s header tape, proving active GPU leftward glide with device-pixel snapping.
  const tapeGlide = await evaluate(`(async () => {
    const tape = document.querySelector("#nav-network-btn .nav-network-tape");
    const before = ${JSON.stringify(headerLayout?.tapeTransformBefore ?? "")};
    const dpr = window.devicePixelRatio || 1;
    const deadline = Date.now() + 4500;
    let after = getComputedStyle(tape).transform;
    while (after === before && Date.now() < deadline) {
      await new Promise((r) => requestAnimationFrame(r));
      after = getComputedStyle(tape).transform;
    }
    const match = /^matrix\\([^,]+,[^,]+,[^,]+,[^,]+,\\s*([^,]+),/.exec(after);
    const tx = match ? Number(match[1]) : NaN;
    const snapped = Number.isFinite(tx) && Math.abs(tx * dpr - Math.round(tx * dpr)) <= 0.01;
    return { after, tx, dpr, snapped };
  })()`);
  const tapeTransformAfter = tapeGlide.after;
  await evaluate(`window.MetabrowserNetworkStatus.monitor.start()`);

  check(
    "header: left group (#header-home -> #root-details) precedes right group (#nav-network-btn -> #settings-control) and #nav-refresh lives in #network-status-panel",
    headerLayout !== null &&
      headerLayout.domOrder.home >= 0 &&
      headerLayout.domOrder.home < headerLayout.domOrder.info &&
      headerLayout.domOrder.info < headerLayout.domOrder.network &&
      headerLayout.domOrder.network < headerLayout.domOrder.settings &&
      headerLayout.domOrder.refreshInHeader === -1 &&
      headerLayout.refreshInPanel === true &&
      headerLayout.hasStateDot === false,
    { domOrder: headerLayout?.domOrder, refreshInPanel: headerLayout?.refreshInPanel },
  );
  check(
    "header: all header controls have non-zero bounding boxes",
    headerLayout !== null &&
      headerLayout.home.width > 0 &&
      headerLayout.home.height > 0 &&
      headerLayout.info.width > 0 &&
      headerLayout.info.height > 0 &&
      headerLayout.network.width > 0 &&
      headerLayout.network.height > 0 &&
      headerLayout.settings.width > 0 &&
      headerLayout.settings.height > 0,
    headerLayout,
  );
  check(
    "header: [home][i] sit tightly on the left and [cloud][gear] sit tightly on the right (<= 4 px intra-group gap, >= 8 px between groups, zero overlap)",
    headerLayout !== null &&
      headerLayout.home.right <= headerLayout.info.left + TOLERANCE_PX &&
      headerLayout.info.left - headerLayout.home.right <= 4 + TOLERANCE_PX &&
      headerLayout.info.right + 8 - TOLERANCE_PX <= headerLayout.network.left &&
      headerLayout.network.right <= headerLayout.settings.left + TOLERANCE_PX &&
      headerLayout.settings.left - headerLayout.network.right <= 4 + TOLERANCE_PX &&
      headerLayout.network.top >= headerLayout.header.top - TOLERANCE_PX &&
      headerLayout.network.bottom <= headerLayout.header.bottom + TOLERANCE_PX &&
      headerLayout.settings.right <= headerLayout.header.right + TOLERANCE_PX,
    {
      home: headerLayout?.home,
      info: headerLayout?.info,
      network: headerLayout?.network,
      settings: headerLayout?.settings,
      gapHomeToInfo: headerLayout
        ? Math.round((headerLayout.info.left - headerLayout.home.right) * 10) / 10
        : null,
      gapInfoToNet: headerLayout
        ? Math.round((headerLayout.network.left - headerLayout.info.right) * 10) / 10
        : null,
      gapNetToSettings: headerLayout
        ? Math.round((headerLayout.settings.left - headerLayout.network.right) * 10) / 10
        : null,
    },
  );
  check(
    "MenuMeters header thumbnail: 8 complete history bars left of Cloud icon (no live slot, no divider, zero height transitions)",
    headerLayout !== null &&
      headerLayout.meter !== null &&
      headerLayout.icon !== null &&
      headerLayout.viewport !== null &&
      headerLayout.hasDivider === false &&
      headerLayout.hasLiveSlot === false &&
      headerLayout.hasLiveBar === false &&
      headerLayout.meter.right <= headerLayout.icon.left + TOLERANCE_PX &&
      headerLayout.viewportOverflow === "hidden" &&
      headerLayout.historyCount === 8 &&
      headerLayout.historyTransitionDuration === "0s" &&
      headerLayout.bars.every(
        (bar) =>
          bar.box.width > 0 &&
          bar.box.height >= 1 - TOLERANCE_PX &&
          bar.segCount === 4 &&
          bar.box.top >= headerLayout.meter.top - TOLERANCE_PX &&
          bar.box.bottom <= headerLayout.meter.bottom + TOLERANCE_PX,
      ),
    {
      meter: headerLayout?.meter,
      icon: headerLayout?.icon,
      viewport: headerLayout?.viewport,
      hasDivider: headerLayout?.hasDivider,
      hasLiveSlot: headerLayout?.hasLiveSlot,
      historyCount: headerLayout?.historyCount,
      historyTransitionDuration: headerLayout?.historyTransitionDuration,
    },
  );
  check(
    "MenuMeters header alignment: activity bar bottom aligns with Cloud icon painted bottom and repo name baseline within 1 px, and track stays shorter than the Cloud icon box",
    headerLayout !== null &&
      headerLayout.meter !== null &&
      headerLayout.icon !== null &&
      headerLayout.cloudInk !== null &&
      headerLayout.homeNameBaseline !== null &&
      headerLayout.meter.height < headerLayout.icon.height - 1.0 &&
      headerLayout.bars.every(
        (bar) =>
          Math.abs(bar.box.bottom - headerLayout.cloudInk.bottom) <= 1.0 &&
          Math.abs(bar.box.bottom - headerLayout.homeNameBaseline) <= 1.0,
      ),
    {
      meter: headerLayout?.meter,
      icon: headerLayout?.icon,
      cloudInk: headerLayout?.cloudInk,
      homeNameBaseline: headerLayout?.homeNameBaseline,
      barBottoms: headerLayout?.bars?.map((bar) => bar.box.bottom),
    },
  );
  check(
    "MenuMeters: remote traffic activates at least one header bar and glides tape via device-pixel-snapped GPU transform",
    Boolean(headerLayout?.bars.some((bar) => bar.kind !== "idle" && bar.level > 0)) &&
      headerLayout.tapeTransformBefore !== tapeTransformAfter &&
      tapeTransformAfter.startsWith("matrix(") &&
      tapeGlide.snapped === true,
    {
      before: headerLayout?.tapeTransformBefore,
      after: tapeTransformAfter,
      tx: tapeGlide.tx,
      dpr: tapeGlide.dpr,
      snapped: tapeGlide.snapped,
      trailing: headerLayout?.bars?.slice(-4),
    },
  );

  // Pointer-only hover tooltip: never opens on keyboard focus.
  await evaluate(`(() => {
    const btn = document.getElementById("nav-network-btn");
    btn.focus();
  })()`);
  await pause(420);
  const focusTooltip = await evaluate(`(() => {
    const tip = document.querySelector(".custom-tooltip");
    return {
      activeId: document.activeElement?.id ?? null,
      visibleClass: tip?.classList.contains("visible") ?? false,
      display: tip ? getComputedStyle(tip).display : "missing",
    };
  })()`);
  check(
    "tooltip: keyboard focus on #nav-network-btn never opens the hover tooltip",
    focusTooltip.activeId === "nav-network-btn" &&
      focusTooltip.visibleClass === false &&
      focusTooltip.display === "none",
    focusTooltip,
  );
  await evaluate(`document.getElementById("nav-network-btn").blur()`);

  // Hover mouseenter opens tooltip with .tip-name and .tip-detail and holds steady across 250 ms.
  await evaluate(`document.getElementById("nav-network-btn").dispatchEvent(
    new MouseEvent("mouseenter", { bubbles: false })
  )`);
  await waitFor(`(() => {
    const tip = document.querySelector(".custom-tooltip.visible");
    return Boolean(tip && tip.querySelector(".tip-name") && tip.querySelector(".tip-detail"));
  })()`);
  const readTooltip = `(() => {
    const tip = document.querySelector(".custom-tooltip");
    const r = tip.getBoundingClientRect();
    return {
      visible: tip.classList.contains("visible"),
      name: tip.querySelector(".tip-name")?.textContent?.trim() ?? "",
      detail: tip.querySelector(".tip-detail")?.textContent?.trim() ?? "",
      box: { left: r.left, top: r.top, width: r.width, height: r.height },
    };
  })()`;
  const tipBefore = await evaluate(readTooltip);
  await pause(250);
  const tipAfter = await evaluate(readTooltip);
  check(
    "tooltip: mouseenter opens MetabrowserTooltip with .tip-name and .tip-detail",
    tipBefore.visible &&
      tipBefore.name.startsWith("Network and logs") &&
      tipBefore.detail.length > 0 &&
      tipBefore.box.width > 0 &&
      tipBefore.box.height > 0,
    tipBefore,
  );
  check(
    "tooltip: bounding box holds steady across 250 ms",
    tipAfter.visible &&
      Math.abs(tipBefore.box.left - tipAfter.box.left) <= TOLERANCE_PX &&
      Math.abs(tipBefore.box.top - tipAfter.box.top) <= TOLERANCE_PX &&
      Math.abs(tipBefore.box.width - tipAfter.box.width) <= TOLERANCE_PX &&
      Math.abs(tipBefore.box.height - tipAfter.box.height) <= TOLERANCE_PX,
    { before: tipBefore.box, after: tipAfter.box },
  );
  await evaluate(`document.getElementById("nav-network-btn").dispatchEvent(
    new MouseEvent("mouseleave", { bubbles: false })
  )`);
  await waitFor(`(() => {
    const tip = document.querySelector(".custom-tooltip");
    return !tip || (!tip.classList.contains("visible") && getComputedStyle(tip).display === "none");
  })()`);
  step("scenario-1-tooltip");

  // Light and Dark theme computed contrast & distinct shapes for all 5 mirrored Cloud icon
  // states AND all --meter-* OKLCH telemetry tokens (bars, live slot, offline shift, text).
  const contrastMatrix = await evaluate(`(async () => {
    const { paint, ground, contrast } = ${PAINT_HELPER};
    const root = document.documentElement;
    const btn = document.getElementById("nav-network-btn");
    const icon = btn.querySelector(".nav-network-icon");
    const body = btn.querySelector(".nav-network-cloud-body");
    const slash = btn.querySelector(".nav-network-cloud-slash");
    const origTheme = root.dataset.theme ?? "";
    const origHealth = btn.dataset.health ?? "online";
    const origManual = btn.dataset.manualOffline ?? "false";
    // Pause live 500 ms glide polling while sampling synthetic health states so an
    // incoming poll never overwrites btn.dataset.health mid-matrix.
    const monitor = window.MetabrowserNetworkStatus?.monitor;
    monitor?.stop();
    const raf = () => new Promise((r) => requestAnimationFrame(r));
    const settleTransitions = async () => {
      await raf();
      for (
        let tick = 0;
        tick < 120 && document.getAnimations().some((a) => a instanceof CSSTransition);
        tick += 1
      ) {
        await raf();
      }
      await raf();
    };
    const states = [
      ["online", "online", "false"],
      ["degraded", "degraded", "false"],
      ["offline_passive", "offline", "false"],
      ["offline_manual", "offline", "true"],
      ["disconnected", "disconnected", "false"],
    ];
    const results = {};
    for (const theme of ["light", "dark"]) {
      root.dataset.theme = theme;
      await settleTransitions();
      const rootCs = getComputedStyle(root);
      const tokenVal = (name) => rootCs.getPropertyValue(name).trim();
      const surface = ground(icon);
      const raisedBg = tokenVal("--viz-surface-raised");
      const hoverBg = tokenVal("--hover-bg");
      const cloud = {};
      for (const [key, health, manual] of states) {
        btn.dataset.health = health;
        btn.dataset.manualOffline = manual;
        await settleTransitions();
        const bodyCs = getComputedStyle(body);
        const slashCs = getComputedStyle(slash);
        const rect = icon.getBoundingClientRect();
        const fillNone = bodyCs.fill === "none";
        const inkColor = fillNone ? bodyCs.stroke : bodyCs.fill;
        cloud[key] = {
          width: Math.round(rect.width * 100) / 100,
          height: Math.round(rect.height * 100) / 100,
          surface,
          fill: bodyCs.fill,
          stroke: bodyCs.stroke,
          fillNone,
          dasharray: bodyCs.strokeDasharray,
          slashDisplay: slashCs.display,
          contrast: contrast(inkColor, surface),
        };
      }
      const meter = {
        localOnHeader: contrast(tokenVal("--meter-local"), surface),
        localOnRaised: contrast(tokenVal("--meter-local"), raisedBg),
        localOnHover: contrast(tokenVal("--meter-local"), hoverBg),
        gitSyncOnHeader: contrast(tokenVal("--meter-git-sync"), surface),
        gitSyncOnRaised: contrast(tokenVal("--meter-git-sync"), raisedBg),
        apiOnHeader: contrast(tokenVal("--meter-api"), surface),
        apiOnRaised: contrast(tokenVal("--meter-api"), raisedBg),
        errorOnHeader: contrast(tokenVal("--meter-error"), surface),
        errorOnRaised: contrast(tokenVal("--meter-error"), raisedBg),
        offlineLocalOnHeader: contrast(tokenVal("--meter-offline-local"), surface),
        offlineLocalOnRaised: contrast(tokenVal("--meter-offline-local"), raisedBg),
        offlineTextOnRaised: contrast(tokenVal("--meter-offline-text"), raisedBg),
        bwDownOnRaised: contrast(tokenVal("--meter-bw-down-text"), raisedBg),
        bwUpOnRaised: contrast(tokenVal("--meter-bw-up-text"), raisedBg),
        errorTextOnRaised: contrast(tokenVal("--status-error-text"), raisedBg),
        onlineLocalRgb: paint([[tokenVal("--meter-local"), 1]]).slice(0, 3).join(","),
        offlineLocalRgb: paint([[tokenVal("--meter-offline-local"), 1]]).slice(0, 3).join(","),
      };
      results[theme] = { cloud, meter };
    }
    if (origTheme) {
      root.dataset.theme = origTheme;
    } else {
      delete root.dataset.theme;
    }
    btn.dataset.health = origHealth;
    btn.dataset.manualOffline = origManual;
    monitor?.start();
    await settleTransitions();
    return results;
  })()`);

  check(
    "themes: light and dark surfaces paint distinct backgrounds behind mirrored Cloud icon",
    contrastMatrix.light.cloud.online.surface !== contrastMatrix.dark.cloud.online.surface,
    {
      light: contrastMatrix.light.cloud.online.surface,
      dark: contrastMatrix.dark.cloud.online.surface,
    },
  );
  for (const theme of ["light", "dark"]) {
    const cloud = contrastMatrix[theme].cloud;
    for (const [key, expected] of [
      ["online", { filled: true, slash: false, dashed: false }],
      ["degraded", { filled: true, slash: false, dashed: false }],
      ["offline_passive", { filled: false, slash: false, dashed: false }],
      ["offline_manual", { filled: false, slash: true, dashed: false }],
      ["disconnected", { filled: false, slash: false, dashed: true }],
    ]) {
      const cell = cloud[key];
      const dashed = cell.dasharray !== "none" && cell.dasharray !== "";
      const shapeOk =
        cell.fillNone === !expected.filled &&
        (cell.slashDisplay !== "none") === expected.slash &&
        dashed === expected.dashed;
      check(
        `cloud contrast (${theme}, ${key}): distinct fill/slash/dash and >= ${MIN_GRAPHIC_CONTRAST}:1`,
        cell.width >= 12 && cell.height >= 12 && shapeOk && cell.contrast >= MIN_GRAPHIC_CONTRAST,
        cell,
      );
    }
    check(
      `cloud hues (${theme}): online green, degraded amber, offline red are distinct`,
      cloud.online.fill !== cloud.degraded.fill &&
        cloud.degraded.fill !== cloud.offline_passive.stroke &&
        cloud.online.fill !== cloud.offline_passive.stroke,
      {
        online: cloud.online.fill,
        degraded: cloud.degraded.fill,
        offline: cloud.offline_passive.stroke,
      },
    );
    const m = contrastMatrix[theme].meter;
    check(
      `meter OKLCH contrast (${theme}): graphic bars >= 3.0:1, legend & bandwidth inks >= 4.5:1, offline shifts palette`,
      m.localOnHeader >= MIN_GRAPHIC_CONTRAST &&
        m.localOnRaised >= MIN_GRAPHIC_CONTRAST &&
        m.localOnHover >= MIN_GRAPHIC_CONTRAST &&
        m.gitSyncOnHeader >= MIN_GRAPHIC_CONTRAST &&
        m.gitSyncOnRaised >= MIN_GRAPHIC_CONTRAST &&
        m.apiOnHeader >= MIN_GRAPHIC_CONTRAST &&
        m.apiOnRaised >= MIN_GRAPHIC_CONTRAST &&
        m.errorOnHeader >= MIN_GRAPHIC_CONTRAST &&
        m.errorOnRaised >= MIN_GRAPHIC_CONTRAST &&
        m.offlineLocalOnHeader >= MIN_GRAPHIC_CONTRAST &&
        m.offlineLocalOnRaised >= MIN_GRAPHIC_CONTRAST &&
        m.offlineTextOnRaised >= 4.5 &&
        m.bwDownOnRaised >= 4.5 &&
        m.bwUpOnRaised >= 4.5 &&
        m.errorTextOnRaised >= 4.5 &&
        m.onlineLocalRgb !== m.offlineLocalRgb,
      m,
    );
  }
  step("scenario-1-contrast");

  // ── Forced-colors mode: frameless chrome hover & open states visibly differ from rest ──
  await send("Emulation.setEmulatedMedia", {
    features: [{ name: "forced-colors", value: "active" }],
  });
  let forcedColorsResult = null;
  try {
    await frames();
    const fcSetup = await evaluate(`(() => {
      const btn = document.getElementById("settings-btn");
      const home = document.getElementById("header-home");
      return Promise.all(
        [...btn.getAnimations(), ...home.getAnimations()].map((a) => a.finished.catch(() => null)),
      ).then(() => {
        const probe = (borderColor) => {
          const el = document.createElement("div");
          el.style.border = "1px solid " + borderColor;
          document.body.append(el);
          const color = getComputedStyle(el).borderTopColor;
          el.remove();
          return color;
        };
        const homeRect = home.getBoundingClientRect();
        return {
          active: matchMedia("(forced-colors: active)").matches,
          canvas: probe("Canvas"),
          highlight: probe("Highlight"),
          tokenRest: probe("var(--chrome-rest-border)"),
          tokenHover: probe("var(--chrome-hover-border)"),
          btnRest: getComputedStyle(btn).borderTopColor,
          homeRest: getComputedStyle(home).borderTopColor,
          homeCenter: {
            x: homeRect.left + homeRect.width / 2,
            y: homeRect.top + homeRect.height / 2,
          },
        };
      });
    })()`);
    await evaluate(`document.getElementById("settings-btn").click()`);
    const btnOpen = await evaluate(`(() => {
      const btn = document.getElementById("settings-btn");
      return Promise.all(btn.getAnimations().map((a) => a.finished.catch(() => null))).then(
        () => getComputedStyle(btn).borderTopColor,
      );
    })()`);
    await evaluate(`document.getElementById("settings-btn").click()`);
    await send("Input.dispatchMouseEvent", {
      type: "mouseMoved",
      x: fcSetup.homeCenter.x,
      y: fcSetup.homeCenter.y,
    });
    const homeHover = await evaluate(`(() => {
      const home = document.getElementById("header-home");
      return Promise.all(home.getAnimations().map((a) => a.finished.catch(() => null))).then(
        () => getComputedStyle(home).borderTopColor,
      );
    })()`);
    await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 1, y: 1 });
    forcedColorsResult = { ...fcSetup, btnOpen, homeHover };
  } finally {
    await send("Emulation.setEmulatedMedia", { features: [] });
    await frames();
  }
  check(
    "forced-colors: --chrome-hover-border resolves to Highlight and hover/open borders differ from rest",
    forcedColorsResult !== null &&
      forcedColorsResult.active === true &&
      forcedColorsResult.highlight !== forcedColorsResult.canvas &&
      forcedColorsResult.tokenRest === forcedColorsResult.canvas &&
      forcedColorsResult.tokenHover === forcedColorsResult.highlight &&
      forcedColorsResult.btnRest === forcedColorsResult.canvas &&
      forcedColorsResult.btnOpen === forcedColorsResult.highlight &&
      forcedColorsResult.btnOpen !== forcedColorsResult.btnRest &&
      forcedColorsResult.homeRest === forcedColorsResult.canvas &&
      forcedColorsResult.homeHover === forcedColorsResult.highlight &&
      forcedColorsResult.homeHover !== forcedColorsResult.homeRest,
    forcedColorsResult,
  );
  step("scenario-1-forced-colors");

  // ── Scenario 2: Body-portaled Popover + Narrow/Wide Sidebar Geometry + Minibrowser ──
  const preOpen = await evaluate(`(() => {
    const panel = document.getElementById("network-status-panel");
    const slot = panel?.querySelector(".network-status-event-log");
    return {
      isDirectBodyChild: panel?.parentElement === document.body,
      hidden: panel?.hidden === true,
      slotChildren: slot ? slot.childElementCount : -1,
    };
  })()`);
  check(
    "popover: portaled to document.body and lazy-loads event-log only on open",
    preOpen.isDirectBodyChild && preOpen.hidden && preOpen.slotChildren === 0,
    preOpen,
  );

  // At the 180 px minimum sidebar width, #header-home/#header-root-kind never overlap
  // #root-details and the body-level #settings-menu never clips its .menu-row controls.
  await evaluate(`(() => {
    const pane = document.querySelector(".tree-pane");
    pane.style.width = "180px";
    pane.style.minWidth = "180px";
  })()`);
  await frames();
  const minSidebarGeometry = await evaluate(`(() => {
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width };
    };
    const pane = document.querySelector(".tree-pane");
    const header = document.querySelector(".app-header");
    const home = document.getElementById("header-home");
    const kind = document.getElementById("header-root-kind");
    const info = document.getElementById("root-details");
    const settingsBtn = document.getElementById("settings-btn");
    const network = document.getElementById("nav-network-btn");
    const menu = document.getElementById("settings-menu");
    settingsBtn.click();
    const menuRect = box(menu);
    const btnRect = box(settingsBtn);
    const menuScrollWidth = menu.scrollWidth;
    const menuClientWidth = menu.clientWidth;
    const isDirectBodyChild = menu.parentElement === document.body;
    settingsBtn.click();
    return {
      paneWidth: Math.round(pane.getBoundingClientRect().width),
      viewportWidth: window.innerWidth,
      header: box(header),
      home: box(home),
      kind: box(kind),
      info: box(info),
      network: box(network),
      btn: btnRect,
      menu: {
        ...menuRect,
        scrollWidth: menuScrollWidth,
        clientWidth: menuClientWidth,
        isDirectBodyChild,
      },
    };
  })()`);
  check(
    "header (180 px min sidebar): #header-root-kind stays inside #header-home with zero overlap onto #root-details and right-aligned [cloud][gear] stay inside header",
    Math.abs(minSidebarGeometry.paneWidth - 180) <= 2 &&
      minSidebarGeometry.home.width > 0 &&
      minSidebarGeometry.kind.width > 0 &&
      minSidebarGeometry.kind.left >= minSidebarGeometry.home.left - TOLERANCE_PX &&
      minSidebarGeometry.kind.right <= minSidebarGeometry.home.right + TOLERANCE_PX &&
      minSidebarGeometry.home.right <= minSidebarGeometry.info.left + TOLERANCE_PX &&
      minSidebarGeometry.kind.right <= minSidebarGeometry.info.left + TOLERANCE_PX &&
      minSidebarGeometry.info.right <= minSidebarGeometry.network.left + TOLERANCE_PX &&
      minSidebarGeometry.network.right <= minSidebarGeometry.btn.left + TOLERANCE_PX &&
      minSidebarGeometry.home.left >= minSidebarGeometry.header.left - TOLERANCE_PX &&
      minSidebarGeometry.btn.right <= minSidebarGeometry.header.right + TOLERANCE_PX,
    minSidebarGeometry,
  );
  check(
    "settings menu (180 px min sidebar): body-level, no internal horizontal clipping, fits viewport and aligns under gear",
    minSidebarGeometry.menu.isDirectBodyChild &&
      minSidebarGeometry.menu.width > 0 &&
      minSidebarGeometry.menu.scrollWidth <= minSidebarGeometry.menu.clientWidth &&
      minSidebarGeometry.menu.left >= 8 - TOLERANCE_PX &&
      minSidebarGeometry.menu.right <= minSidebarGeometry.viewportWidth - 8 + TOLERANCE_PX &&
      Math.abs(minSidebarGeometry.menu.left - minSidebarGeometry.btn.left) <= 2,
    minSidebarGeometry.menu,
  );

  // At a wide 450 px sidebar with a long repo name and short release-length version line,
  // #settings-menu stays directly aligned beneath #settings-btn instead of detaching left.
  await evaluate(`(() => {
    document.querySelector(".tree-pane").style.width = "450px";
  })()`);
  await frames();
  const wideSettingsMenu = await evaluate(`(() => {
    const nameEl = document.getElementById("header-home-name");
    const verEl = document.querySelector("#settings-menu .menu-version");
    const homeEl = document.getElementById("header-home");
    const infoEl = document.getElementById("root-details");
    const netEl = document.getElementById("nav-network-btn");
    const btn = document.getElementById("settings-btn");
    const menu = document.getElementById("settings-menu");
    const wideHomeRect = homeEl.getBoundingClientRect();
    const wideInfoRect = infoEl.getBoundingClientRect();
    const wideNetRect = netEl.getBoundingClientRect();
    const prevName = nameEl.textContent;
    const prevVer = verEl.textContent;
    nameEl.textContent = "organization-very-long-repository-name-for-wide-sidebar-test";
    verEl.textContent = "metab 0.19.0";
    btn.click();
    const btnRect = btn.getBoundingClientRect();
    const menuRect = menu.getBoundingClientRect();
    const out = {
      viewportWidth: window.innerWidth,
      wideHomeRight: wideHomeRect.right,
      wideInfoLeft: wideInfoRect.left,
      wideInfoRight: wideInfoRect.right,
      wideNetLeft: wideNetRect.left,
      btnLeft: btnRect.left,
      btnRight: btnRect.right,
      left: menuRect.left,
      right: menuRect.right,
      width: menuRect.width,
      scrollWidth: menu.scrollWidth,
      clientWidth: menu.clientWidth,
    };
    btn.focus();
    const modifiedTabsLeftAlone = [
      { metaKey: true },
      { ctrlKey: true },
      { altKey: true },
    ].every((mods) => {
      const ev = new KeyboardEvent("keydown", {
        key: "Tab",
        bubbles: true,
        cancelable: true,
        ...mods,
      });
      return btn.dispatchEvent(ev) && document.activeElement === btn && !menu.hidden;
    });
    const plainTab = new KeyboardEvent("keydown", {
      key: "Tab",
      bubbles: true,
      cancelable: true,
    });
    const plainTabForwarded =
      !btn.dispatchEvent(plainTab) &&
      plainTab.defaultPrevented &&
      menu.contains(document.activeElement);
    out.modifiedTabsLeftAlone = modifiedTabsLeftAlone;
    out.plainTabForwarded = plainTabForwarded;
    btn.click();
    nameEl.textContent = prevName;
    verEl.textContent = prevVer;
    return out;
  })()`);
  check(
    "header (450 px wide sidebar): [i] stays tightly beside repo name while [cloud][gear] sit far right",
    wideSettingsMenu.wideInfoLeft >= wideSettingsMenu.wideHomeRight - TOLERANCE_PX &&
      wideSettingsMenu.wideInfoLeft - wideSettingsMenu.wideHomeRight <= 4 + TOLERANCE_PX &&
      wideSettingsMenu.wideNetLeft - wideSettingsMenu.wideInfoRight >= 100,
    {
      wideHomeRight: wideSettingsMenu.wideHomeRight,
      wideInfoLeft: wideSettingsMenu.wideInfoLeft,
      wideInfoRight: wideSettingsMenu.wideInfoRight,
      wideNetLeft: wideSettingsMenu.wideNetLeft,
    },
  );
  check(
    "settings menu (450 px wide sidebar): stays aligned under #settings-btn with no clipping or detachment",
    wideSettingsMenu.btnLeft > 150 &&
      wideSettingsMenu.width > 0 &&
      wideSettingsMenu.scrollWidth <= wideSettingsMenu.clientWidth &&
      wideSettingsMenu.left >= 8 - TOLERANCE_PX &&
      wideSettingsMenu.right <= wideSettingsMenu.viewportWidth - 8 + TOLERANCE_PX &&
      Math.abs(wideSettingsMenu.left - wideSettingsMenu.btnLeft) <= 2,
    wideSettingsMenu,
  );
  check(
    "settings menu keydown: plain Tab forwards focus into #settings-menu and modified Tab chords are left alone",
    wideSettingsMenu.modifiedTabsLeftAlone && wideSettingsMenu.plainTabForwarded,
    wideSettingsMenu,
  );

  // Narrow the sidebar to 210 px and open #network-status-panel.
  await evaluate(`(() => {
    const pane = document.querySelector(".tree-pane");
    pane.style.width = "210px";
    pane.style.minWidth = "180px";
  })()`);
  await frames();
  const sidebarWidth = await evaluate(
    `Math.round(document.querySelector(".tree-pane").getBoundingClientRect().width)`,
  );
  check(
    "popover: sidebar resized narrow (~210 px) before opening",
    Math.abs(sidebarWidth - 210) <= 2,
    sidebarWidth,
  );

  const openCloudStatus = async () => {
    await evaluate(`document.getElementById("nav-network-btn").click()`);
    await waitFor(`(() => {
      const panel = document.getElementById("network-status-panel");
      const summary = panel?.querySelector(".network-status-event-log .event-log-summary");
      const loading = panel?.querySelector(".network-status-event-log .loading-progress");
      return Boolean(panel && !panel.hidden && summary && !loading);
    })()`);
    await frames();
  };
  await openCloudStatus();

  const popoverGeometry = await evaluate(`(() => {
    const panel = document.getElementById("network-status-panel");
    const btn = document.getElementById("nav-network-btn");
    const body = panel.querySelector(".network-status-body");
    const footer = panel.querySelector(".network-status-footer");
    const pRect = panel.getBoundingClientRect();
    const fRect = footer.getBoundingClientRect();
    const pCs = getComputedStyle(panel);
    const bCs = getComputedStyle(body);
    return {
      isDirectBodyChild: panel.parentElement === document.body,
      expanded: btn.getAttribute("aria-expanded"),
      viewport: { width: window.innerWidth, height: window.innerHeight },
      panel: {
        left: pRect.left,
        right: pRect.right,
        top: pRect.top,
        bottom: pRect.bottom,
        width: pRect.width,
        height: pRect.height,
        scrollWidth: panel.scrollWidth,
        clientWidth: panel.clientWidth,
        overflow: pCs.overflow,
      },
      bodyOverflowY: bCs.overflowY,
      footerBottom: fRect.bottom,
    };
  })()`);
  check(
    "popover: direct child of document.body, clamped strictly inside viewport with narrow sidebar",
    popoverGeometry.isDirectBodyChild &&
      popoverGeometry.expanded === "true" &&
      popoverGeometry.panel.left >= 8 - TOLERANCE_PX &&
      popoverGeometry.panel.right <= popoverGeometry.viewport.width - 8 + TOLERANCE_PX &&
      popoverGeometry.panel.top >= 8 - TOLERANCE_PX &&
      popoverGeometry.panel.bottom <= popoverGeometry.viewport.height - 8 + TOLERANCE_PX &&
      popoverGeometry.panel.width >= 280 &&
      popoverGeometry.panel.scrollWidth <= popoverGeometry.panel.clientWidth + 1 &&
      popoverGeometry.footerBottom <= popoverGeometry.panel.bottom + TOLERANCE_PX,
    popoverGeometry,
  );
  check(
    "popover: panel hides outer overflow while .network-status-body owns internal vertical scroll",
    popoverGeometry.panel.overflow === "hidden" &&
      (popoverGeometry.bodyOverflowY === "auto" || popoverGeometry.bodyOverflowY === "scroll"),
    { panelOverflow: popoverGeometry.panel.overflow, bodyOverflowY: popoverGeometry.bodyOverflowY },
  );

  const popoverHeaderVisuals = await evaluate(`(() => {
    const panel = document.getElementById("network-status-panel");
    const badgeSlot = panel.querySelector(".network-status-badge-slot");
    const badge = panel.querySelector(".network-status-badge");
    const offlineBtn = panel.querySelector(".network-status-offline-host button");
    const refreshBtn = panel.querySelector("#nav-refresh");
    const checkBtn = panel.querySelector(".network-status-check");
    const fullBtn = panel.querySelector(".network-status-full-btn");
    const firstTabId = panel.querySelector(".network-status-nav .tab-btn")?.dataset.healthTab ?? "";
    const meterRow = panel.querySelector(".network-status-meter-row");
    const wideMeter = panel.querySelector(".network-status-meter-wide");
    const wideViewport = wideMeter.querySelector(".nav-network-tape-viewport");
    const wideHistoryBars = [...wideMeter.querySelectorAll(".nav-network-tape .nav-network-bar")];
    const wideLiveSlot = wideMeter.querySelector(".nav-network-bar-live-slot");
    const wideLiveBar = wideMeter.querySelector(".nav-network-bar-live");
    const legend = panel.querySelector(".network-status-meter-legend");
    const inflight = panel.querySelector(".network-status-inflight");
    const totals = panel.querySelector(".network-status-meter-totals");
    const localChip = legend?.querySelector(".event-log-traffic-chip-local");
    const localChipBeforeCs = localChip ? getComputedStyle(localChip, "::before") : null;
    const bRect = badge.getBoundingClientRect();
    const bsRect = badgeSlot?.getBoundingClientRect() ?? null;
    const oRect = offlineBtn.getBoundingClientRect();
    const rRect = refreshBtn ? refreshBtn.getBoundingClientRect() : null;
    const mRect = meterRow.getBoundingClientRect();
    const wmRect = wideMeter.getBoundingClientRect();
    const wvRect = wideViewport.getBoundingClientRect();
    const wlRect = wideLiveSlot.getBoundingClientRect();
    const iRect = inflight.getBoundingClientRect();
    const liveSlotCs = getComputedStyle(wideLiveSlot);
    const allWideBars = [...wideHistoryBars, wideLiveBar].filter(Boolean);
    const wideWidths = allWideBars.map((bar) => Math.round(bar.getBoundingClientRect().width * 100) / 100);
    const wideMinW = Math.min(...wideWidths);
    const wideMaxW = Math.max(...wideWidths);
    const wideAllIntegers = wideWidths.every((w) => Math.abs(w - Math.round(w)) <= 0.01);
    const badgeRadius = getComputedStyle(badge).borderRadius;
    const inflightRadius = getComputedStyle(inflight).borderRadius;

    // Measure fixed width across Idle, Active, and N active labels (0 px shift).
    const origInflightText = inflight.textContent;
    const widths = {};
    for (const sample of ["Idle", "Active", "3 active", "12 active"]) {
      inflight.textContent = sample;
      widths[sample] = Math.round(inflight.getBoundingClientRect().width * 10) / 10;
    }
    inflight.textContent = origInflightText;

    // Measure fixed width on all 4 bandwidth readouts across short vs wide values (<= 0.5 px shift).
    const bwTotalsEl = totals?.querySelector(".network-status-bw-totals");
    const bwTotalDownEl = totals?.querySelector(".network-status-bw-total-down");
    const bwTotalUpEl = totals?.querySelector(".network-status-bw-total-up");
    const bwDownEl = totals?.querySelector(".network-status-bw-down");
    const bwUpEl = totals?.querySelector(".network-status-bw-up");
    const measureFixedWidth = (el, samples) => {
      if (!el) return { min: 0, max: 99 };
      const orig = el.textContent;
      let min = Infinity;
      let max = 0;
      for (const s of samples) {
        el.textContent = s;
        const w = el.getBoundingClientRect().width;
        if (w < min) min = w;
        if (w > max) max = w;
      }
      el.textContent = orig;
      return {
        min: Math.round(min * 10) / 10,
        max: Math.round(max * 10) / 10,
        drift: Math.round((max - min) * 10) / 10,
      };
    };
    const bwWidths = {
      totalDown: measureFixedWidth(bwTotalDownEl, ["↓ 0 B", "↓ 999.9 KB"]),
      totalUp: measureFixedWidth(bwTotalUpEl, ["↑ 0 B", "↑ 999.9 KB"]),
      down: measureFixedWidth(bwDownEl, ["↓ 0 B/s", "↓ 999.9 KB/s"]),
      up: measureFixedWidth(bwUpEl, ["↑ 0 B/s", "↑ 999.9 KB/s"]),
    };
    const btRect = bwTotalsEl?.getBoundingClientRect();
    const bdRect = bwDownEl?.getBoundingClientRect();
    const buRect = bwUpEl?.getBoundingClientRect();
    const totalsLeftOfSpeed = Boolean(
      btRect && buRect && bdRect && btRect.right <= buRect.left + 1 && buRect.right <= bdRect.left + 1,
    );
    const writerEl = panel.querySelector(".network-status-writer-status");
    const logPathText = panel.querySelector(".network-status-log-path-text")?.textContent?.trim() ?? "";
    const footerClean = {
      writerHidden: Boolean(writerEl && writerEl.hidden),
      hasLogPath: logPathText.length > 0,
      hasFailuresJsonLink: panel.querySelector('a[href="/api/event-log/failures"]') !== null,
      hasCliPill: panel.querySelector(".network-status-cmd-pill") !== null,
      hasOpenFullBtn: Boolean(fullBtn),
    };

    return {
      badgeHasCloud: badge.querySelector(".nav-network-icon svg") !== null,
      badgeHasDot: badge.querySelector(".nav-network-state-dot") !== null,
      badgeRadius,
      inflightRadius,
      badgeSlotSizerCount: badgeSlot?.querySelectorAll(".file-header-badge-sizer").length ?? 0,
      badgeHeightMatch: bsRect ? Math.abs(bsRect.height - bRect.height) <= 0.5 : false,
      offlineBesideBadge: oRect.left >= bRect.right - 1,
      refreshRightOfOffline: Boolean(
        rRect &&
          rRect.width > 0 &&
          rRect.left > oRect.right &&
          rRect.right <= iRect.left + 1 &&
          Math.abs(rRect.top + rRect.height / 2 - (oRect.top + oRect.height / 2)) <= 1.5 &&
          Math.abs(rRect.height - oRect.height) <= 1.0,
      ),
      refreshRect: rRect
        ? { left: rRect.left, right: rRect.right, top: rRect.top, height: rRect.height }
        : null,
      offlineRect: { left: oRect.left, right: oRect.right, top: oRect.top, height: oRect.height },
      hasCheckBtn: checkBtn !== null,
      firstTabId,
      fullBtnRadius: parseFloat(getComputedStyle(fullBtn).borderTopLeftRadius) || 0,
      fullBtnHeight: fullBtn.getBoundingClientRect().height,
      wideSpansFullRow: Math.abs(wmRect.width - mRect.width) <= 1,
      wideHasDivider: wideMeter.querySelector(".nav-network-meter-divider") !== null,
      liveSlotUnboxed:
        liveSlotCs.borderTopWidth === "0px" &&
        (liveSlotCs.backgroundColor === "rgba(0, 0, 0, 0)" ||
          liveSlotCs.backgroundColor === "transparent"),
      liveGapPx: Math.round((wlRect.left - wvRect.right) * 10) / 10,
      wideColumnCount: allWideBars.length,
      wideMinW,
      wideMaxW,
      wideAllIntegers,
      historyBarWidth: wideWidths[0] ?? 0,
      liveBarWidth: wideWidths.at(-1) ?? 0,
      inflightInHeaderTop: Math.abs(iRect.top - bRect.top) <= 4 && iRect.left >= oRect.right - 1,
      legendAboveMeter: Boolean(legend && legend.getBoundingClientRect().bottom <= mRect.top + 1),
      summaryHiddenOnline: panel.querySelector(".network-status-summary")?.hidden === true,
      inflightWidths: widths,
      bwWidths,
      totalsLeftOfSpeed,
      footerClean,
      legendVisible: Boolean(legend && legend.getBoundingClientRect().height > 0),
      legendSwatchCount: legend?.querySelectorAll("[data-legend]").length ?? 0,
      legendSummary: totals?.querySelector(".network-status-legend-summary")?.textContent?.trim() ?? "",
      bwDown: bwDownEl?.textContent?.trim() ?? "",
      bwUp: bwUpEl?.textContent?.trim() ?? "",
      bwTotals: bwTotalsEl
        ? Array.from(bwTotalsEl.children, (el) => el.textContent?.trim() ?? "").join(" ")
        : "",
      onlineSwatchColor: localChipBeforeCs
        ? localChipBeforeCs.borderTopColor || localChipBeforeCs.backgroundColor
        : "",
      localChipMaskImage: localChipBeforeCs?.maskImage ?? "",
      trafficChipsCheckOff:
        legend?.querySelector(".event-log-traffic-chips")?.getAttribute("data-check") === "off",
      wideLiveTip: wideLiveBar?.dataset.tipText ?? "",
      panelHeight: Math.round(panel.getBoundingClientRect().height * 10) / 10,
      viewportHeight: window.innerHeight,
    };
  })()`);
  check(
    "popover header: paired status + Work offline (no Check now), Timeline first, 10s bars / 4m totals left + 10s speed right (fixed width), minimal footer, nearly full height",
    popoverHeaderVisuals.badgeHasCloud &&
      !popoverHeaderVisuals.badgeHasDot &&
      popoverHeaderVisuals.badgeRadius === "0px" &&
      popoverHeaderVisuals.inflightRadius === "0px" &&
      popoverHeaderVisuals.badgeSlotSizerCount >= 4 &&
      popoverHeaderVisuals.badgeHeightMatch &&
      popoverHeaderVisuals.offlineBesideBadge &&
      popoverHeaderVisuals.refreshRightOfOffline &&
      !popoverHeaderVisuals.hasCheckBtn &&
      popoverHeaderVisuals.firstTabId === "timeline" &&
      popoverHeaderVisuals.fullBtnRadius >= popoverHeaderVisuals.fullBtnHeight / 2 - 0.5 &&
      popoverHeaderVisuals.wideSpansFullRow &&
      !popoverHeaderVisuals.wideHasDivider &&
      popoverHeaderVisuals.liveSlotUnboxed &&
      popoverHeaderVisuals.liveGapPx >= 5 &&
      popoverHeaderVisuals.wideColumnCount === 24 &&
      popoverHeaderVisuals.wideAllIntegers &&
      popoverHeaderVisuals.wideMaxW - popoverHeaderVisuals.wideMinW === 0 &&
      popoverHeaderVisuals.inflightInHeaderTop &&
      popoverHeaderVisuals.legendAboveMeter &&
      popoverHeaderVisuals.summaryHiddenOnline &&
      Math.abs(
        popoverHeaderVisuals.inflightWidths.Idle - popoverHeaderVisuals.inflightWidths.Active,
      ) <= 0.5 &&
      Math.abs(
        popoverHeaderVisuals.inflightWidths.Idle - popoverHeaderVisuals.inflightWidths["3 active"],
      ) <= 0.5 &&
      popoverHeaderVisuals.bwWidths.totalDown.drift <= 0.5 &&
      popoverHeaderVisuals.bwWidths.totalUp.drift <= 0.5 &&
      popoverHeaderVisuals.bwWidths.down.drift <= 0.5 &&
      popoverHeaderVisuals.bwWidths.up.drift <= 0.5 &&
      popoverHeaderVisuals.totalsLeftOfSpeed &&
      popoverHeaderVisuals.footerClean.writerHidden &&
      popoverHeaderVisuals.footerClean.hasLogPath &&
      !popoverHeaderVisuals.footerClean.hasFailuresJsonLink &&
      !popoverHeaderVisuals.footerClean.hasCliPill &&
      popoverHeaderVisuals.footerClean.hasOpenFullBtn &&
      popoverHeaderVisuals.legendVisible &&
      popoverHeaderVisuals.legendSwatchCount === 4 &&
      popoverHeaderVisuals.legendSummary.startsWith("4m:") &&
      popoverHeaderVisuals.bwDown.startsWith("↓ ") &&
      popoverHeaderVisuals.bwDown.endsWith("/s") &&
      popoverHeaderVisuals.bwUp.startsWith("↑ ") &&
      popoverHeaderVisuals.bwUp.endsWith("/s") &&
      popoverHeaderVisuals.bwTotals.startsWith("4m ↑ ") &&
      popoverHeaderVisuals.localChipMaskImage === "none" &&
      popoverHeaderVisuals.trafficChipsCheckOff &&
      popoverHeaderVisuals.wideLiveTip.startsWith("Now (live 10s):") &&
      popoverHeaderVisuals.panelHeight >= popoverHeaderVisuals.viewportHeight - 100,
    popoverHeaderVisuals,
  );

  // Clicking #nav-refresh inside the open Cloud Status popover runs MetabrowserRefreshPlan,
  // swaps the glyph slot to a spinner without shifting button width, and settles cleanly.
  const popoverRefreshCheck = await evaluate(`(async () => {
    const btn = document.getElementById("nav-refresh");
    if (!btn) return null;
    const widthBefore = Math.round(btn.getBoundingClientRect().width * 10) / 10;
    const beforeCount = window.__mbTreeRefreshProbe ?? 0;
    const onCleared = () => {
      window.__mbTreeRefreshProbe = (window.__mbTreeRefreshProbe ?? 0) + 1;
    };
    window.addEventListener("metabrowser:file-cache-cleared", onCleared, { once: true });
    btn.click();
    const refreshingAttr = btn.dataset.refreshing ?? "";
    const spinnerShown = getComputedStyle(btn.querySelector(".nav-refresh-spinner")).display !== "none";
    const svgHidden = getComputedStyle(btn.querySelector("svg")).display === "none";
    const widthDuring = Math.round(btn.getBoundingClientRect().width * 10) / 10;
    const deadline = Date.now() + 8000;
    while (btn.dataset.refreshing === "true" && Date.now() < deadline) {
      await new Promise((r) => setTimeout(r, 25));
    }
    window.removeEventListener("metabrowser:file-cache-cleared", onCleared);
    return {
      widthBefore,
      widthDuring,
      widthShift: Math.round(Math.abs(widthDuring - widthBefore) * 10) / 10,
      refreshingAttr,
      spinnerShown,
      svgHidden,
      settled: btn.dataset.refreshing !== "true" && !btn.hasAttribute("aria-disabled"),
      firedRefresh: (window.__mbTreeRefreshProbe ?? 0) > beforeCount,
    };
  })()`);
  check(
    "popover Refresh button: clicking #nav-refresh triggers refresh, spins without shifting width, and settles cleanly",
    popoverRefreshCheck !== null &&
      popoverRefreshCheck.refreshingAttr === "true" &&
      popoverRefreshCheck.spinnerShown === true &&
      popoverRefreshCheck.svgHidden === true &&
      popoverRefreshCheck.widthShift <= 0.5 &&
      popoverRefreshCheck.settled === true &&
      popoverRefreshCheck.firedRefresh === true,
    popoverRefreshCheck,
  );

  // On a local Git checkout with no remote, compact popover defaults to API + Git Sync
  // active (Local off): no raw Kind/Status/At least/Order bar, 4-column stable summary strip
  // (no From column), and zero local git CLI rows leaking in.
  const networkOnlyTimeline = await evaluate(`(() => {
    const names = Array.from(
      document.querySelectorAll("#network-status-panel .network-status-event-log .event-log-name"),
      (el) => el.textContent?.trim() ?? "",
    );
    const hasRawFilterBar =
      document.querySelector("#network-status-panel .event-log-filters") !== null;
    const hasDuplicateLiveBar =
      document.querySelector("#network-status-panel .event-log-live-bar") !== null;
    const chipStates = Array.from(
      document.querySelectorAll("#network-status-panel .event-log-traffic-chip"),
      (el) => [el.dataset.chipValue, el.getAttribute("aria-pressed")],
    );
    const summaryLabels = Array.from(
      document.querySelectorAll("#network-status-panel .event-log-summary-compact .event-log-stat-label"),
      (el) => el.textContent?.trim() ?? "",
    );
    return {
      leakedGitNames: names.filter((n) => n.startsWith("git ")),
      hasRawFilterBar,
      hasDuplicateLiveBar,
      chipStates,
      summaryLabels,
    };
  })()`);
  check(
    "compact popover header has unified top traffic choosers (API+Git Sync active, Local off), no duplicate live bar or raw filter bar, 4-col summary strip, and excludes local git CLI rows",
    networkOnlyTimeline.leakedGitNames.length === 0 &&
      networkOnlyTimeline.hasRawFilterBar === false &&
      networkOnlyTimeline.hasDuplicateLiveBar === false &&
      JSON.stringify(networkOnlyTimeline.chipStates) ===
        JSON.stringify([
          ["api", "true"],
          ["git_sync", "true"],
          ["local", "false"],
        ]) &&
      JSON.stringify(networkOnlyTimeline.summaryLabels) ===
        JSON.stringify(["Records", "Spans", "Unfinished", "Covers"]),
    networkOnlyTimeline,
  );

  // Enable the Local category chip so Timeline renders recorded local request and git spans,
  // and verify internal scrolling in a short viewport without clipping header or footer.
  const clickedAll = await evaluate(`(() => {
    const localBtn = document.querySelector(
      '#network-status-panel .event-log-traffic-chip-local'
    );
    if (!localBtn) return false;
    localBtn.click();
    return true;
  })()`);
  check(
    "live category bar has a Local chip and switches cleanly to All activity",
    clickedAll === true,
  );
  await waitFor(
    `document.querySelectorAll("#network-status-panel .network-status-event-log .event-log-row").length > 0`,
  );

  // Trigger a fresh server request while the popover is open on Timeline (All activity) and
  // verify a brand-new row streams into the top of the list automatically without clicking anything.
  const topKeyBeforeStream = await evaluate(
    `document.querySelector("#network-status-panel .network-status-event-log .event-log-row")?.getAttribute("data-key") ?? ""`,
  );
  await evaluate(`void fetch("/api/identity", { cache: "no-store" })`);
  await waitFor(
    `(() => {
      const top = document.querySelector("#network-status-panel .network-status-event-log .event-log-row")?.getAttribute("data-key") ?? "";
      return top.length > 0 && top !== ${JSON.stringify(topKeyBeforeStream)};
    })()`,
  );
  check("live Timeline streams new server activity automatically in place", true);

  await send("Emulation.setDeviceMetricsOverride", {
    width: 1280,
    height: 420,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await evaluate(`window.dispatchEvent(new Event("resize"))`);
  await frames();
  const scrollCheck = await evaluate(`(() => {
    const panel = document.getElementById("network-status-panel");
    const header = panel.querySelector(".network-status-header");
    const body = panel.querySelector(".network-status-body");
    const footer = panel.querySelector(".network-status-footer");
    const pBefore = panel.getBoundingClientRect();
    const hBefore = header.getBoundingClientRect().top;
    const fBefore = footer.getBoundingClientRect().bottom;
    const overflows = body.scrollHeight > body.clientHeight;
    body.scrollTop = 48;
    const moved = body.scrollTop;
    const hAfter = header.getBoundingClientRect().top;
    const fAfter = footer.getBoundingClientRect().bottom;
    body.scrollTop = 0;
    return {
      viewportHeight: window.innerHeight,
      panelBottom: pBefore.bottom,
      overflows,
      moved,
      headerPinned: Math.abs(hAfter - hBefore) <= 0.5,
      footerPinned: Math.abs(fAfter - fBefore) <= 0.5,
      footerInside: fAfter <= pBefore.bottom + 0.5,
    };
  })()`);
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1280,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await evaluate(`window.dispatchEvent(new Event("resize"))`);
  await frames();
  check(
    "popover: short viewport clamps height and scrolls .network-status-body internally with sticky header/footer",
    scrollCheck.panelBottom <= scrollCheck.viewportHeight - 8 + TOLERANCE_PX &&
      scrollCheck.overflows &&
      scrollCheck.moved > 0 &&
      scrollCheck.headerPinned &&
      scrollCheck.footerPinned &&
      scrollCheck.footerInside,
    scrollCheck,
  );

  // Switch across all 4 event-log minibrowser tabs and verify live /api/event-log/view/* data.
  const tabResults = {};
  for (const [tabId, routeSuffix] of [
    ["errors", "/api/event-log/view/errors"],
    ["kinds", "/api/event-log/view/kinds"],
    ["latency", "/api/event-log/view/slowest"],
    ["timeline", "/api/event-log/view/timeline"],
  ]) {
    const beforeCount = networkLog.filter(
      (entry) => entry.url.includes(routeSuffix) && entry.status === 200,
    ).length;
    await evaluate(
      `document.querySelector('#network-status-panel [data-health-tab="${tabId}"]')?.click()`,
    );
    await waitFor(`(() => {
      const btn = document.querySelector('#network-status-panel [data-health-tab="${tabId}"]');
      const slot = document.querySelector("#network-status-panel .network-status-event-log");
      const summary = slot?.querySelector(".event-log-summary");
      const loading = slot?.querySelector(".loading-progress");
      return Boolean(btn?.getAttribute("aria-selected") === "true" && summary && !loading);
    })()`);
    const snapshot = await evaluate(`(() => {
      const slot = document.querySelector("#network-status-panel .network-status-event-log");
      const stats = [...slot.querySelectorAll(".event-log-stat")].map((el) => [
        el.querySelector(".event-log-stat-label")?.textContent?.trim(),
        el.querySelector(".event-log-stat-value")?.textContent?.trim(),
      ]);
      const alerts = slot.querySelectorAll('[role="alert"]').length;
      const bodyChildren = slot.querySelector(".event-log-body")?.childElementCount ?? 0;
      const panelHeight =
        Math.round(document.getElementById("network-status-panel").getBoundingClientRect().height * 10) /
        10;
      return { stats, alerts, bodyChildren, panelHeight };
    })()`);
    const afterCount = networkLog.filter(
      (entry) => entry.url.includes(routeSuffix) && entry.status === 200,
    ).length;
    const recordsStat = snapshot.stats.find(([label]) => label === "Records")?.[1] ?? "0";
    const recordsCount = Number(String(recordsStat).replace(/,/g, ""));
    tabResults[tabId] = { ...snapshot, routeHits: afterCount - beforeCount, recordsCount };
    check(
      `minibrowser tab "${tabId}": live ${routeSuffix} returns 200 and renders real server records`,
      afterCount > beforeCount &&
        snapshot.alerts === 0 &&
        snapshot.bodyChildren > 0 &&
        recordsCount > 0,
      tabResults[tabId],
    );
  }
  const tabHeights = Object.values(tabResults).map((entry) => entry.panelHeight);
  check(
    "popover: panel height stays identical across every tab switch (zero vertical jump)",
    tabHeights.length === 4 && tabHeights.every((h) => h > 0 && Math.abs(h - tabHeights[0]) <= 0.5),
    {
      heightsByTab: Object.fromEntries(
        Object.entries(tabResults).map(([k, v]) => [k, v.panelHeight]),
      ),
    },
  );

  // Verify uniform fixed-height 3 px request bricks with 2 px gaps, zero thin 1 px top
  // overflow slivers, monotonic high-water-mark max stack size (starting at 12 bricks = 58 px,
  // stepping up cleanly 12 -> 16 -> 24 and holding steady when traffic subsides, capping
  // safely at 24 bricks = 118 px for extreme bursts), and exact integer widths across all 24 columns.
  const tickVerification = await evaluate(`(async () => {
    const net = window.MetabrowserNetworkStatus;
    const monitor = net.monitor;
    const conveyor = net.conveyor;
    const panel = document.getElementById("network-status-panel");
    const btn = document.getElementById("nav-network-btn");
    monitor.stop();
    const raf = () => new Promise((r) => requestAnimationFrame(r));
    const headSlot = 50000;
    const nowMs = performance.now();

    const inspectBar = (bar) => {
      const barRect = bar.getBoundingClientRect();
      const ticks = [...bar.querySelectorAll(".nav-network-tick")].map((el) => {
        const r = el.getBoundingClientRect();
        return {
          top: Math.round(r.top * 100) / 100,
          bottom: Math.round(r.bottom * 100) / 100,
          width: Math.round(r.width * 100) / 100,
          height: Math.round(r.height * 100) / 100,
          bg: getComputedStyle(el).backgroundColor,
        };
      });
      ticks.sort((a, b) => a.top - b.top);
      const tickGaps = [];
      for (let i = 1; i < ticks.length; i += 1) {
        tickGaps.push(Math.round((ticks[i].top - ticks[i - 1].bottom) * 100) / 100);
      }
      return {
        mode: bar.dataset.ticks || "",
        overflow: bar.dataset.overflow || "",
        kind: bar.dataset.kind || "",
        boxShadow: getComputedStyle(bar).boxShadow,
        barWidth: Math.round(barRect.width * 100) / 100,
        barHeight: Math.round(barRect.height * 100) / 100,
        tickCount: ticks.length,
        minTickHeight: ticks.length > 0 ? Math.min(...ticks.map((t) => t.height)) : 0,
        maxTickHeight: ticks.length > 0 ? Math.max(...ticks.map((t) => t.height)) : 0,
        tickGaps,
        tickColors: [...new Set(ticks.map((t) => t.bg))],
      };
    };

    // Part A: Live popover & header meter bricks across 1/3/7/12/30-req bursts (while net.panel is open).
    const wideMeter = panel.querySelector(".network-status-meter-wide");
    const wideHistory = [...panel.querySelectorAll(".network-status-meter-wide .nav-network-tape .nav-network-bar")];
    const wideLive = panel.querySelector(".network-status-meter-wide .nav-network-bar-live");
    const headerHistory = [...btn.querySelectorAll(".nav-network-meter .nav-network-tape .nav-network-bar")];
    const wideViewport = panel.querySelector(".network-status-meter-wide .nav-network-tape-viewport");
    const headerViewport = btn.querySelector(".nav-network-meter .nav-network-tape-viewport");
    const headerVpCs = getComputedStyle(headerViewport);

    conveyor.ingest({
      buckets: [
        [0, 0, 0, 0, 4096, 0],
        [1, 0, 0, 0, 512, 0],
        [2, 0, 0, 1, 4096, 512],
        [3, 2, 0, 2, 8192, 1024],
        [4, 3, 2, 3, 16384, 2048],
        [1, 1, 1, 27, 65536, 4096],
        [3, 0, 0, 2, 8192, 1024],
      ],
      bucketS: 5,
      headSlot,
      slotOffsetMs: 0,
      receivedAtMs: nowMs,
      inFlight: { api: 0, git_sync: 0, local: 0 },
      refreshing: false,
    });
    await raf();
    await raf();

    const wideWidths = [...wideHistory, wideLive].map(
      (bar) => Math.round(bar.getBoundingClientRect().width * 100) / 100,
    );
    const wideViewportRect = wideViewport.getBoundingClientRect();
    const liveWideMaxTicks = Number(wideMeter.dataset.maxTicks || "0");
    const liveWideTrackHeightPx = Math.round(wideViewportRect.height * 10) / 10;
    const liveHeaderTrackHeightPx =
      Math.round(
        (headerViewport.getBoundingClientRect().height -
          parseFloat(headerVpCs.paddingTop) -
          parseFloat(headerVpCs.paddingBottom)) *
          10,
      ) / 10;
    const livePopover = {
      bytesOnly: inspectBar(wideHistory.at(-6)),
      req1: inspectBar(wideHistory.at(-5)),
      req3: inspectBar(wideHistory.at(-4)),
      req7: inspectBar(wideHistory.at(-3)),
      req12: inspectBar(wideHistory.at(-2)),
      req30: inspectBar(wideHistory.at(-1)),
      live5: inspectBar(wideLive),
    };
    const liveHeader = {
      bytesOnly: inspectBar(headerHistory.at(-6)),
      req1: inspectBar(headerHistory.at(-5)),
      req3: inspectBar(headerHistory.at(-4)),
      req7: inspectBar(headerHistory.at(-3)),
      req12: inspectBar(headerHistory.at(-2)),
      req30: inspectBar(headerHistory.at(-1)),
    };

    // Part B: Fresh isolated popover instance in real Chrome CSS/DOM verifies B1 isolation,
    // default Local-off chart filtering + instant reveal on toggle, and monotonic capacity
    // stepping from clean 12-brick default (58 px) -> 16 (78 px) -> held 16 -> 24 (118 px).
    const origHeaderViewport = btn.querySelector(".nav-network-tape-viewport");
    const freshBtn = document.createElement("button");
    freshBtn.type = "button";
    freshBtn.className = "icon-btn nav-network-btn";
    freshBtn.innerHTML = '<span class="nav-network-meter"></span><span class="nav-network-icon"></span>';
    freshBtn.style.cssText = "position:fixed;top:0;right:0;opacity:0;pointer-events:none";
    document.body.append(freshBtn);
    const fresh = window.MetabrowserHealthStatus.mountNetworkStatusControl({
      doc: document,
      win: window,
      button: freshBtn,
      fetch: async () => new Response(JSON.stringify({ ok: true, status: "ok", activity: { buckets: [], bucket_s: 10, window_s: 240, head_slot: 100, slot_offset_ms: 0 } }), { status: 200, headers: { "content-type": "application/json" } }),
    });
    const singletonPreserved = window.MetabrowserNetworkStatus === net;
    fresh.monitor.stop();
    fresh.open();
    await raf();
    await raf();
    const freshWide = fresh.panel.querySelector(".network-status-meter-wide");
    const freshVp = freshWide.querySelector(".nav-network-tape-viewport");
    const freshBars = [...freshWide.querySelectorAll(".nav-network-tape .nav-network-bar")];
    const readFresh = () => ({
      maxTicks: Number(freshWide.dataset.maxTicks || "0"),
      trackPx: Math.round(freshVp.getBoundingClientRect().height * 10) / 10,
      originTopPx: Math.round(freshVp.getBoundingClientRect().top * 100) / 100,
      originBottomPx: Math.round(freshVp.getBoundingClientRect().bottom * 100) / 100,
      lastBar: inspectBar(freshBars.at(-1)),
    });
    const freshNow = performance.now();
    // Local is OFF by default: pure-local bucket renders idle until Local chooser is toggled ON.
    fresh.conveyor.ingest({
      buckets: [[0, 0, 0, 5, 4096, 0], [0, 0, 0, 0, 0, 0]],
      bucketS: 5,
      headSlot: 999,
      slotOffsetMs: 0,
      receivedAtMs: freshNow,
    });
    await raf();
    await raf();
    const freshLocalOff = readFresh();
    fresh.panel.querySelector(".event-log-traffic-chip-local")?.click();
    await raf();
    await raf();
    const freshLocalOn = readFresh();
    fresh.conveyor.ingest({
      buckets: [[4, 3, 2, 3, 16384, 2048], [0, 0, 0, 0, 0, 0]],
      bucketS: 5,
      headSlot: 1000,
      slotOffsetMs: 0,
      receivedAtMs: freshNow + 50,
    });
    await raf();
    await raf();
    const freshAt12 = readFresh();
    fresh.conveyor.ingest({
      buckets: [[5, 4, 2, 4, 16384, 2048], [0, 0, 0, 0, 0, 0]],
      bucketS: 5,
      headSlot: 1001,
      slotOffsetMs: 0,
      receivedAtMs: freshNow + 100,
    });
    await raf();
    await raf();
    const freshAt15 = readFresh();
    fresh.conveyor.ingest({
      buckets: [[1, 0, 0, 2, 1024, 256], [0, 0, 0, 0, 0, 0]],
      bucketS: 5,
      headSlot: 1002,
      slotOffsetMs: 0,
      receivedAtMs: freshNow + 200,
    });
    await raf();
    await raf();
    const freshHeldAt16 = readFresh();
    fresh.conveyor.ingest({
      buckets: [[6, 5, 2, 9, 32768, 4096], [0, 0, 0, 0, 0, 0]],
      bucketS: 5,
      headSlot: 1003,
      slotOffsetMs: 0,
      receivedAtMs: freshNow + 300,
    });
    await raf();
    await raf();
    const freshAt22 = readFresh();
    fresh.conveyor.ingest({
      buckets: [[2, 2, 1, 45, 90000, 4096], [0, 0, 0, 0, 0, 0]],
      bucketS: 5,
      headSlot: 1004,
      slotOffsetMs: 0,
      receivedAtMs: freshNow + 400,
    });
    await raf();
    await raf();
    const freshAt50 = readFresh();
    fresh.dispose();
    freshBtn.remove();
    const origHeaderViewportStillConnected = Boolean(origHeaderViewport?.isConnected);

    // Reopen the main popover cleanly for subsequent live-order and polish checks.
    net.open();
    await raf();
    await raf();

    const result = {
      singletonPreserved,
      origHeaderViewportStillConnected,
      freshLocalOff,
      freshLocalOn,
      freshAt12,
      freshAt15,
      freshHeldAt16,
      freshAt22,
      freshAt50,
      wideMaxTicks: liveWideMaxTicks,
      wideTrackHeightPx: liveWideTrackHeightPx,
      headerTrackHeightPx: liveHeaderTrackHeightPx,
      wideColumnWidths: {
        count: wideWidths.length,
        minW: Math.min(...wideWidths),
        maxW: Math.max(...wideWidths),
        allIntegers: wideWidths.every((w) => Math.abs(w - Math.round(w)) <= 0.01),
      },
      popover: livePopover,
      header: liveHeader,
    };
    monitor.start();
    await monitor.pollNow();
    return result;
  })()`);
  const BRICK_TOL_PX = 0.1;
  const fixedBricks = (
    bar,
    expectedCount,
    expectedOverflow,
    expectedColors,
    expectedBrick = 3,
    expectedGap = 2,
  ) => {
    const expectedHeight = expectedCount * expectedBrick + (expectedCount - 1) * expectedGap;
    const gapsOk =
      expectedCount <= 1 ||
      (bar.tickGaps.length === expectedCount - 1 &&
        bar.tickGaps.every((g) => Math.abs(g - expectedGap) <= BRICK_TOL_PX));
    return (
      bar.mode === "discrete" &&
      bar.overflow === (expectedOverflow ? "true" : "false") &&
      bar.boxShadow === "none" &&
      bar.tickCount === expectedCount &&
      Math.abs(bar.barHeight - expectedHeight) <= BRICK_TOL_PX &&
      Math.abs(bar.minTickHeight - expectedBrick) <= BRICK_TOL_PX &&
      Math.abs(bar.maxTickHeight - expectedBrick) <= BRICK_TOL_PX &&
      gapsOk &&
      bar.tickColors.length === expectedColors
    );
  };
  check(
    "MenuMeters fixed bricks (popover): isolated mount preserves live header (B1); Local starts off and toggles chart live; 12-brick (58 px) default steps monotonically 12 -> 16 (78 px) -> held 16 -> 24 (118 px), caps safely at 24, paints zero 1 px overflow slivers, and keeps exact integer widths across all 24 columns",
    tickVerification.singletonPreserved &&
      tickVerification.origHeaderViewportStillConnected &&
      tickVerification.freshLocalOff.lastBar.mode === "idle" &&
      tickVerification.freshLocalOff.lastBar.tickCount === 0 &&
      fixedBricks(tickVerification.freshLocalOn.lastBar, 5, false, 1, 3, 2) &&
      tickVerification.freshAt12.maxTicks === 12 &&
      Math.abs(tickVerification.freshAt12.trackPx - 58) <= TOLERANCE_PX &&
      Math.abs(
        tickVerification.freshAt12.originTopPx - Math.round(tickVerification.freshAt12.originTopPx),
      ) <= 0.01 &&
      Math.abs(
        tickVerification.freshAt12.originBottomPx -
          Math.round(tickVerification.freshAt12.originBottomPx),
      ) <= 0.01 &&
      fixedBricks(tickVerification.freshAt12.lastBar, 12, false, 4, 3, 2) &&
      tickVerification.freshAt15.maxTicks === 16 &&
      Math.abs(tickVerification.freshAt15.trackPx - 78) <= TOLERANCE_PX &&
      fixedBricks(tickVerification.freshAt15.lastBar, 15, false, 4, 3, 2) &&
      tickVerification.freshHeldAt16.maxTicks === 16 &&
      Math.abs(tickVerification.freshHeldAt16.trackPx - 78) <= TOLERANCE_PX &&
      fixedBricks(tickVerification.freshHeldAt16.lastBar, 3, false, 2, 3, 2) &&
      tickVerification.freshAt22.maxTicks === 24 &&
      Math.abs(tickVerification.freshAt22.trackPx - 118) <= TOLERANCE_PX &&
      fixedBricks(tickVerification.freshAt22.lastBar, 22, false, 4, 3, 2) &&
      tickVerification.freshAt50.maxTicks === 24 &&
      Math.abs(tickVerification.freshAt50.trackPx - 118) <= TOLERANCE_PX &&
      fixedBricks(tickVerification.freshAt50.lastBar, 24, true, 4, 3, 2) &&
      tickVerification.wideMaxTicks === 24 &&
      Math.abs(tickVerification.wideTrackHeightPx - 118) <= TOLERANCE_PX &&
      tickVerification.wideColumnWidths.count === 24 &&
      tickVerification.wideColumnWidths.allIntegers &&
      tickVerification.wideColumnWidths.maxW - tickVerification.wideColumnWidths.minW === 0 &&
      fixedBricks(tickVerification.popover.bytesOnly, 1, false, 1, 3, 2) &&
      fixedBricks(tickVerification.popover.req1, 1, false, 1, 3, 2) &&
      fixedBricks(tickVerification.popover.req3, 3, false, 2, 3, 2) &&
      fixedBricks(tickVerification.popover.req7, 7, false, 3, 3, 2) &&
      fixedBricks(tickVerification.popover.req12, 12, false, 4, 3, 2) &&
      fixedBricks(tickVerification.popover.req30, 24, true, 4, 3, 2) &&
      fixedBricks(tickVerification.popover.live5, 5, false, 2, 3, 2),
    tickVerification,
  );
  check(
    "MenuMeters contiguous bars (header thumbnail): 10 px track shows remote-only API + Git Sync + Errors (skipping Local) as pure contiguous 2.0 px slices with 0.0 px vertical gaps, caps at 5 slices, and paints zero 1 px overflow slivers",
    Math.abs(tickVerification.headerTrackHeightPx - 10) <= TOLERANCE_PX &&
      tickVerification.header.bytesOnly.mode === "idle" &&
      tickVerification.header.bytesOnly.tickCount === 0 &&
      fixedBricks(tickVerification.header.req1, 1, false, 1, 2, 0) &&
      fixedBricks(tickVerification.header.req3, 2, false, 1, 2, 0) &&
      fixedBricks(tickVerification.header.req7, 5, false, 2, 2, 0) &&
      fixedBricks(tickVerification.header.req12, 5, true, 3, 2, 0) &&
      fixedBricks(tickVerification.header.req30, 3, false, 3, 2, 0),
    tickVerification.header,
  );

  // B3: Guard that 420 px short viewport still holds sticky header/footer and scrollable body
  // even when wideMeterView is at its 24-brick (118 px) hard safety ceiling.
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1280,
    height: 420,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await evaluate(`window.dispatchEvent(new Event("resize"))`);
  await frames();
  const maxCapScrollCheck = await evaluate(`(() => {
    const panel = document.getElementById("network-status-panel");
    const wideMeter = panel.querySelector(".network-status-meter-wide");
    const body = panel.querySelector(".network-status-body");
    const footer = panel.querySelector(".network-status-footer");
    const pRect = panel.getBoundingClientRect();
    const fRect = footer.getBoundingClientRect();
    body.scrollTop = 48;
    const moved = body.scrollTop;
    body.scrollTop = 0;
    return {
      maxTicks: Number(wideMeter?.dataset.maxTicks || "0"),
      bodyClientHeight: body.clientHeight,
      moved,
      footerInside: fRect.bottom <= pRect.bottom + 0.5,
    };
  })()`);
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1280,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await evaluate(`window.dispatchEvent(new Event("resize"))`);
  await frames();
  check(
    "popover at 24-brick ceiling: 420 px short viewport still keeps sticky footer inside and body scrollable (B3)",
    maxCapScrollCheck.maxTicks === 24 &&
      maxCapScrollCheck.bodyClientHeight > 0 &&
      maxCapScrollCheck.moved > 0 &&
      maxCapScrollCheck.footerInside,
    maxCapScrollCheck,
  );

  // Verify live bar stacks incoming slices chronologically in arrival order, then
  // canonicalizes into standard grouped bottom-to-top order on slot rollover into history.
  const liveOrderCheck = await evaluate(`(async () => {
    const panel = document.getElementById("network-status-panel");
    const monitor = window.MetabrowserNetworkStatus.monitor;
    const conveyor = window.MetabrowserNetworkStatus.conveyor;
    const raf = () => new Promise((r) => requestAnimationFrame(r));
    monitor.stop();

    const readVisualBottomToTop = (bar) => {
      const ticks = [...bar.querySelectorAll(".nav-network-tick")].map((el) => ({
        bottom: el.getBoundingClientRect().bottom,
        cat:
          el.dataset.cat ||
          (el.closest(".nav-network-seg-local")
            ? "local"
            : el.closest(".nav-network-seg-git-sync")
              ? "git_sync"
              : el.closest(".nav-network-seg-api")
                ? "api"
                : "error"),
      }));
      ticks.sort((a, b) => b.bottom - a.bottom);
      return ticks.map((t) => t.cat);
    };

    const baseSlot = 950;
    const liveSteps = [
      [1, 0, 0, 0, 0, 0], // api
      [1, 0, 0, 1, 0, 0], // + local on top
      [1, 1, 0, 1, 0, 0], // + git_sync on top
      [2, 1, 0, 1, 0, 0], // + api on top
    ];
    for (const bucket of liveSteps) {
      conveyor.ingest({
        buckets: [bucket],
        bucketS: 5,
        headSlot: baseSlot,
        slotOffsetMs: 500,
      });
      await raf();
    }
    const wideLive = panel.querySelector(".network-status-meter-wide .nav-network-bar-live");
    const liveBottomToTop = readVisualBottomToTop(wideLive);

    // Roll forward one slot: the completed bar slides into the rightmost history column
    // and canonicalizes into grouped Git Sync -> API -> Error -> Local order (Local on top).
    conveyor.ingest({
      buckets: [liveSteps.at(-1), [0, 0, 0, 0, 0, 0]],
      bucketS: 5,
      headSlot: baseSlot + 1,
      slotOffsetMs: 500,
    });
    await raf();
    const newestHistory = panel
      .querySelectorAll(".network-status-meter-wide .nav-network-tape .nav-network-bar")
      .item(22);
    const historyBottomToTop = newestHistory ? readVisualBottomToTop(newestHistory) : [];

    monitor.start();
    await monitor.pollNow();
    return { liveBottomToTop, historyBottomToTop };
  })()`);
  check(
    "MenuMeters live chronological stacking: live bar stacks slices bottom-to-top in arrival order and canonicalizes into Git Sync -> API -> Error -> Local order (Local on top) on rollover into history",
    JSON.stringify(liveOrderCheck.liveBottomToTop) ===
      JSON.stringify(["api", "local", "git_sync", "api"]) &&
      JSON.stringify(liveOrderCheck.historyBottomToTop) ===
        JSON.stringify(["git_sync", "api", "api", "local"]),
    liveOrderCheck,
  );

  // Verify popover row chip-to-divider spacing, latency color spectrum, running amber+spinner,
  // and nav header Info (i) vs Settings gear centerline alignment (`mb-d924`).
  const polishChecks = await evaluate(`(async () => {
    const panel = document.getElementById("network-status-panel");
    const rows = [...panel.querySelectorAll(".event-log-row")];
    const chipClearances = rows
      .map((row) => {
        const kind = row.querySelector(".event-log-kind");
        if (!kind) return null;
        const rr = row.getBoundingClientRect();
        const kr = kind.getBoundingClientRect();
        const borderBottom = parseFloat(getComputedStyle(row).borderBottomWidth) || 0;
        return Math.round((rr.bottom - borderBottom - kr.bottom) * 100) / 100;
      })
      .filter((v) => v !== null);

    // Check latency class styles in live Chrome across all 4 tiers.
    const probeHost = document.createElement("div");
    probeHost.style.cssText = "position:fixed;left:-9999px;top:0";
    const tiers = ["latency-fast", "latency-normal", "latency-moderate", "latency-slow"];
    const latencyStyles = {};
    for (const cls of tiers) {
      const span = document.createElement("span");
      span.className = cls;
      span.textContent = "1.2 s";
      probeHost.append(span);
    }
    const runningRowProbe = document.createElement("div");
    runningRowProbe.className = "event-log-row";
    runningRowProbe.dataset.tone = "unfinished";
    const runningOutcomeProbe = document.createElement("span");
    runningOutcomeProbe.className = "event-log-outcome";
    runningOutcomeProbe.textContent = "running";
    runningRowProbe.append(runningOutcomeProbe);
    const mutedProbe = document.createElement("span");
    mutedProbe.style.color = "var(--muted)";
    probeHost.append(runningRowProbe, mutedProbe);
    document.body.append(probeHost);
    for (const cls of tiers) {
      const cs = getComputedStyle(probeHost.querySelector("." + cls));
      latencyStyles[cls] = { color: cs.color, fontWeight: Number(cs.fontWeight) };
    }
    const runningOutcomeCs = getComputedStyle(runningOutcomeProbe);
    const runningOutcomeStyle = {
      color: runningOutcomeCs.color,
      fontWeight: Number(runningOutcomeCs.fontWeight),
    };
    const mutedColor = getComputedStyle(mutedProbe).color;
    probeHost.remove();

    // Check GitHub API tab latency classes painted by renderGithubSummary.
    const ghSlot = panel.querySelector(".network-status-github");
    const prevGhHidden = ghSlot.hidden;
    ghSlot.hidden = false;
    window.MetabrowserHealthStatus.renderGithubSummary(document, ghSlot, {
      requests: {
        requests: 4,
        core: 4,
        graphql_points: 0,
        share_304: 0.25,
        peak_in_flight: 1,
        latency: { p50_ms: 25, p95_ms: 1450 },
      },
      lanes: {
        visible: { requests: 2, core: 2, share_304: 0.5, latency: { p50_ms: 18 } },
        background: { requests: 2, core: 2, share_304: 0, latency: { p50_ms: 1320 } },
      },
    });
    const ghStatValues = [...ghSlot.querySelectorAll(".network-status-gh-value")];
    const ghMedianFast = ghStatValues.some(
      (el) => el.classList.contains("latency-fast") && Number(getComputedStyle(el).fontWeight) === 400,
    );
    const ghP95Slow = ghStatValues.some(
      (el) => el.classList.contains("latency-slow") && Number(getComputedStyle(el).fontWeight) >= 700,
    );
    const ghLaneCells = [...ghSlot.querySelectorAll("tbody tr td:last-child")];
    const ghLaneFast = ghLaneCells.some(
      (el) => el.classList.contains("latency-fast") && Number(getComputedStyle(el).fontWeight) === 400,
    );
    const ghLaneSlow = ghLaneCells.some(
      (el) => el.classList.contains("latency-slow") && Number(getComputedStyle(el).fontWeight) >= 700,
    );
    ghSlot.replaceChildren();
    ghSlot.hidden = prevGhHidden;

    // Check Event Log row duration carries a latency-* class.
    const durClasses = [...panel.querySelectorAll(".event-log-dur")].map(
      (el) => [...el.classList].find((c) => c.startsWith("latency-")) || "",
    );

    // Check nav header Info (i) and Settings gear share one vertical centerline.
    const inkMid = (svg) => {
      if (!svg) return null;
      const box = svg.getBoundingClientRect();
      const ink = svg.getBBox();
      const vb = svg.viewBox.baseVal;
      return Math.round((box.top + ((ink.y + ink.height / 2 - vb.y) * box.height) / vb.height) * 100) / 100;
    };
    const infoMid = inkMid(document.querySelector("#root-details > button svg"));
    const gearMid = inkMid(document.querySelector("#settings-btn svg"));

    return {
      minChipClearancePx: chipClearances.length > 0 ? Math.min(...chipClearances) : -1,
      latencyStyles,
      runningOutcomeStyle,
      mutedColor,
      ghLatency: { ghMedianFast, ghP95Slow, ghLaneFast, ghLaneSlow },
      anyRowHasLatencyClass: durClasses.some((c) => c.startsWith("latency-")),
      infoMid,
      gearMid,
      headerDeltaPx:
        infoMid !== null && gearMid !== null
          ? Math.round(Math.abs(infoMid - gearMid) * 100) / 100
          : 999,
    };
  })()`);
  check(
    "popover row spacing: event-type chips keep >= 5 px vertical clearance above row divider lines (B2 @container 6px padding)",
    polishChecks.minChipClearancePx >= 5,
    polishChecks.minChipClearancePx,
  );
  check(
    "latency spectrum & running style: fast (< 50 ms) normal green, slow (>= 1 s) bold darker yellow, applied to Event Log & GitHub API latencies; running outcome is muted gray non-bold",
    polishChecks.latencyStyles["latency-fast"].fontWeight === 400 &&
      polishChecks.latencyStyles["latency-slow"].fontWeight >= 700 &&
      polishChecks.latencyStyles["latency-fast"].color !==
        polishChecks.latencyStyles["latency-slow"].color &&
      polishChecks.runningOutcomeStyle.color === polishChecks.mutedColor &&
      polishChecks.runningOutcomeStyle.fontWeight === 400 &&
      polishChecks.anyRowHasLatencyClass &&
      polishChecks.ghLatency.ghMedianFast &&
      polishChecks.ghLatency.ghP95Slow &&
      polishChecks.ghLatency.ghLaneFast &&
      polishChecks.ghLatency.ghLaneSlow,
    polishChecks,
  );
  check(
    "nav header icon alignment: Info (i) and Settings gear share the same vertical centerline (<= 0.5 px)",
    polishChecks.headerDeltaPx <= TOLERANCE_PX,
    {
      infoMid: polishChecks.infoMid,
      gearMid: polishChecks.gearMid,
      delta: polishChecks.headerDeltaPx,
    },
  );

  // Verify layout stability across ALL popover regions & tabs when live values change:
  // meter header strip, tab bar positions, 4-col summary strip, Timeline rows, By kind table,
  // and GitHub API stat grid + table must hold exact x/y/width/height (<= 0.5 px; outer <= 1 px).
  const layoutStability = await evaluate(`(async () => {
    const panel = document.getElementById("network-status-panel");
    const header = panel.querySelector(".network-status-header");
    const nav = panel.querySelector(".network-status-nav");
    const body = panel.querySelector(".network-status-body");
    const monitor = window.MetabrowserNetworkStatus.monitor;
    monitor.stop();
    const raf = () => new Promise((r) => requestAnimationFrame(r));
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return {
        left: Math.round(r.left * 100) / 100,
        top: Math.round(r.top * 100) / 100,
        width: Math.round(r.width * 100) / 100,
        height: Math.round(r.height * 100) / 100,
      };
    };
    const maxDelta = (a, b, keys = ["left", "top", "width", "height"]) => {
      if (!a || !b) return 999;
      return Math.round(Math.max(...keys.map((k) => Math.abs((a[k] ?? 0) - (b[k] ?? 0)))) * 100) / 100;
    };
    const maxListDelta = (listA, listB, keys = ["left", "width"]) => {
      if (listA.length === 0 || listA.length !== listB.length) return 999;
      return Math.max(...listA.map((a, i) => maxDelta(a, listB[i], keys)));
    };

    const snapshotShell = () => ({
      panel: rect(panel),
      header: rect(header),
      nav: rect(nav),
      tabs: [...panel.querySelectorAll(".network-status-nav .tab-btn")].map(rect),
      wideMeter: rect(panel.querySelector(".network-status-meter-wide")),
      legend: rect(panel.querySelector(".network-status-meter-legend")),
      inflight: rect(panel.querySelector(".network-status-inflight")),
      bwTotals: rect(panel.querySelector(".network-status-bw-totals")),
      bwDown: rect(panel.querySelector(".network-status-bw-down")),
      bwUp: rect(panel.querySelector(".network-status-bw-up")),
      summaryCells: [...panel.querySelectorAll(".event-log-summary-compact .event-log-stat")].map(
        rect,
      ),
    });

    // 1. Meter header strip + summary strip + Timeline row stability under wide live mutations.
    const beforeShell = snapshotShell();
    const firstRow = panel.querySelector(".event-log-row-head");
    const snapshotRow = (row) => ({
      row: rect(row),
      name: rect(row?.querySelector(".event-log-name")),
      dur: rect(row?.querySelector(".event-log-dur")),
      kind: rect(row?.querySelector(".event-log-kind")),
      outcome: rect(row?.querySelector(".event-log-outcome")),
    });
    const beforeRow = snapshotRow(firstRow);

    const inflightEl = panel.querySelector(".network-status-inflight");
    const summaryEl = panel.querySelector(".network-status-legend-summary");
    const totalDownEl = panel.querySelector(".network-status-bw-total-down");
    const totalUpEl = panel.querySelector(".network-status-bw-total-up");
    const downEl = panel.querySelector(".network-status-bw-down");
    const upEl = panel.querySelector(".network-status-bw-up");
    const statValues = [...panel.querySelectorAll(".event-log-summary-compact .event-log-stat-value")];
    const rowDurEl = firstRow?.querySelector(".event-log-dur");
    const rowOutcomeEl = firstRow?.querySelector(".event-log-outcome");

    const orig = {
      inflight: inflightEl.textContent,
      inflightActive: inflightEl.dataset.active ?? null,
      summary: summaryEl.innerHTML,
      totalDown: totalDownEl.textContent,
      totalUp: totalUpEl.textContent,
      down: downEl.textContent,
      downZero: downEl.dataset.zero ?? null,
      up: upEl.textContent,
      upZero: upEl.dataset.zero ?? null,
      stats: statValues.map((el) => [el.textContent, el.dataset.zero ?? null]),
      rowDur: rowDurEl?.textContent ?? "",
      rowOutcome: rowOutcomeEl?.textContent ?? "",
    };

    inflightEl.textContent = "12 active";
    inflightEl.dataset.active = orig.inflightActive === "true" ? "false" : "true";
    summaryEl.textContent = "2m: 53 API · 12 git sync · 128 local · 4 errors";
    totalDownEl.textContent = "↓ 12.4 MB";
    totalUpEl.textContent = "↑ 980.5 KB";
    downEl.textContent = "↓ 999.9 KB/s";
    downEl.dataset.zero = orig.downZero === "true" ? "false" : "true";
    upEl.textContent = "↑ 482.3 KB/s";
    upEl.dataset.zero = orig.upZero === "true" ? "false" : "true";
    const bigStats = ["123,456", "45,678", "99", "14 min 32 s"];
    statValues.forEach((el, idx) => {
      el.textContent = bigStats[idx] ?? "999";
      if (idx === 2) el.dataset.zero = "false";
    });
    if (rowDurEl) rowDurEl.textContent = "12 min 4 s";
    if (rowOutcomeEl) rowOutcomeEl.textContent = "timeout";
    await raf();
    const afterShell = snapshotShell();
    const afterRow = snapshotRow(firstRow);

    // Restore mutated Timeline / header values.
    inflightEl.textContent = orig.inflight;
    if (orig.inflightActive === null) delete inflightEl.dataset.active;
    else inflightEl.dataset.active = orig.inflightActive;
    summaryEl.innerHTML = orig.summary;
    totalDownEl.textContent = orig.totalDown;
    totalUpEl.textContent = orig.totalUp;
    downEl.textContent = orig.down;
    if (orig.downZero === null) delete downEl.dataset.zero;
    else downEl.dataset.zero = orig.downZero;
    upEl.textContent = orig.up;
    if (orig.upZero === null) delete upEl.dataset.zero;
    else upEl.dataset.zero = orig.upZero;
    statValues.forEach((el, idx) => {
      el.textContent = orig.stats[idx][0];
      if (orig.stats[idx][1] === null) delete el.dataset.zero;
      else el.dataset.zero = orig.stats[idx][1];
    });
    if (rowDurEl) rowDurEl.textContent = orig.rowDur;
    if (rowOutcomeEl) rowOutcomeEl.textContent = orig.rowOutcome;
    await raf();

    // 2. By kind fixed-layout table column stability under large value & long-name changes.
    panel.querySelector('[data-health-tab="kinds"]')?.click();
    for (let i = 0; i < 60 && !panel.querySelector(".event-log-table td"); i += 1) {
      await raf();
    }
    const kindTable = panel.querySelector(".event-log-table");
    const kindCells = kindTable ? [...kindTable.querySelectorAll("tbody tr:first-child td")] : [];
    const beforeKindCols = kindCells.map(rect);
    const origKindCells = kindCells.map((td) => td.textContent);
    const bigKind = [
      "GET /api/very/long/endpoint/name/that/must/truncate/cleanly/without/shifting",
      "9,999",
      "128",
      "1.42 s",
      "12.5 s",
      "14 min 32 s",
      "2 h 15 min",
    ];
    kindCells.forEach((td, i) => {
      td.textContent = bigKind[i] ?? td.textContent;
    });
    await raf();
    const afterKindCols = kindCells.map(rect);
    const kindTableOverflow =
      kindTable ? Math.round((kindTable.scrollWidth - body.clientWidth) * 10) / 10 : 999;
    const panelRectOnKinds = rect(panel);
    kindCells.forEach((td, i) => {
      td.textContent = origKindCells[i];
    });

    // 3. Latency and Errors tab outer panel & summary strip stability.
    panel.querySelector('[data-health-tab="latency"]')?.click();
    for (let i = 0; i < 60 && !panel.querySelector(".event-log-histogram"); i += 1) {
      await raf();
    }
    const panelRectOnLatency = rect(panel);
    const latencySummaryCells = [
      ...panel.querySelectorAll(".event-log-summary-compact .event-log-stat"),
    ].map(rect);
    const latencyFirstRow = panel.querySelector(".event-log-row-head");
    const latencyRowBefore = snapshotRow(latencyFirstRow);
    const latencyDurEl = latencyFirstRow?.querySelector(".event-log-dur");
    const origLatencyDur = latencyDurEl?.textContent ?? "";
    if (latencyDurEl) latencyDurEl.textContent = "14 min 32 s";
    await raf();
    const latencyRowAfter = snapshotRow(latencyFirstRow);
    if (latencyDurEl) latencyDurEl.textContent = origLatencyDur;

    panel.querySelector('[data-health-tab="errors"]')?.click();
    for (let i = 0; i < 60 && !panel.querySelector(".section-heading"); i += 1) {
      await raf();
    }
    const panelRectOnErrors = rect(panel);
    const errorsSummaryCells = [
      ...panel.querySelectorAll(".event-log-summary-compact .event-log-stat"),
    ].map(rect);

    // 4. GitHub API 4-col stat strip & fixed-layout table stability via real renderGithubSummary.
    const ghSlot = panel.querySelector(".network-status-github");
    const eventLogSlot = panel.querySelector(".network-status-event-log");
    const prevGhHidden = ghSlot.hidden;
    const prevLogHidden = eventLogSlot.hidden;
    eventLogSlot.hidden = true;
    ghSlot.hidden = false;
    const renderGh = window.MetabrowserHealthStatus.renderGithubSummary;
    renderGh(document, ghSlot, {
      requests: {
        requests: 1,
        core: 1,
        graphql_points: 0,
        share_304: 0,
        peak_in_flight: 1,
        latency: { p50_ms: 5, p95_ms: 12 },
      },
      lanes: {
        visible: { requests: 1, core: 1, share_304: 0, latency: { p50_ms: 5 } },
      },
    });
    await raf();
    const ghStripBefore = [...ghSlot.querySelectorAll(".network-status-gh-stat")].map(rect);
    const ghColsBefore = [...ghSlot.querySelectorAll(".network-status-gh-table tbody td")].map(rect);
    const ghClippedLabels = [...ghSlot.querySelectorAll(".network-status-gh-label")]
      .filter((el) => el.scrollWidth > el.clientWidth + 0.5)
      .map((el) => ({
        text: el.textContent,
        scrollWidth: el.scrollWidth,
        clientWidth: el.clientWidth,
      }));
    const panelRectOnGh = rect(panel);
    renderGh(document, ghSlot, {
      requests: {
        requests: 12345,
        core: 8910,
        graphql_points: 42000,
        share_304: 1,
        peak_in_flight: 32,
        latency: { p50_ms: 1420, p95_ms: 14200 },
      },
      lanes: {
        background: { requests: 9999, core: 4567, share_304: 1, latency: { p50_ms: 14200 } },
      },
    });
    await raf();
    const ghStripAfter = [...ghSlot.querySelectorAll(".network-status-gh-stat")].map(rect);
    const ghColsAfter = [...ghSlot.querySelectorAll(".network-status-gh-table tbody td")].map(rect);
    const ghTableEl = ghSlot.querySelector(".network-status-gh-table");
    const ghTableOverflow = ghTableEl
      ? Math.round((ghTableEl.scrollWidth - body.clientWidth) * 10) / 10
      : 999;
    ghSlot.replaceChildren();
    ghSlot.hidden = prevGhHidden;
    eventLogSlot.hidden = prevLogHidden;

    // A7: 4-char window labels ("120s" / "150s") fit inside .network-status-bw-totals-window.
    const bwWindowEl = panel.querySelector(".network-status-bw-totals-window");
    const origBwWindow = bwWindowEl?.textContent ?? "";
    if (bwWindowEl) bwWindowEl.textContent = "150s";
    await raf();
    const bwWindowClipped = bwWindowEl
      ? bwWindowEl.scrollWidth > bwWindowEl.clientWidth + 0.5
      : true;
    if (bwWindowEl) bwWindowEl.textContent = origBwWindow;

    // Return to Timeline tab and restart live monitor.
    panel.querySelector('[data-health-tab="timeline"]')?.click();
    await raf();
    monitor.start();

    return {
      panelOuterDrift: Math.max(
        maxDelta(beforeShell.panel, afterShell.panel, ["width", "height"]),
        maxDelta(beforeShell.panel, panelRectOnKinds, ["width", "height"]),
        maxDelta(beforeShell.panel, panelRectOnLatency, ["width", "height"]),
        maxDelta(beforeShell.panel, panelRectOnErrors, ["width", "height"]),
        maxDelta(beforeShell.panel, panelRectOnGh, ["width", "height"]),
      ),
      headerDrift: maxDelta(beforeShell.header, afterShell.header),
      navDrift: maxDelta(beforeShell.nav, afterShell.nav),
      tabsDrift: maxListDelta(beforeShell.tabs, afterShell.tabs, ["left", "top", "width"]),
      meterStripDrift: Math.max(
        maxDelta(beforeShell.wideMeter, afterShell.wideMeter),
        maxDelta(beforeShell.legend, afterShell.legend),
        maxDelta(beforeShell.inflight, afterShell.inflight),
        maxDelta(beforeShell.bwTotals, afterShell.bwTotals),
        maxDelta(beforeShell.bwDown, afterShell.bwDown),
        maxDelta(beforeShell.bwUp, afterShell.bwUp),
      ),
      summaryStripDrift: Math.max(
        maxListDelta(beforeShell.summaryCells, afterShell.summaryCells, [
          "left",
          "top",
          "width",
          "height",
        ]),
        maxListDelta(beforeShell.summaryCells, latencySummaryCells, [
          "left",
          "top",
          "width",
          "height",
        ]),
        maxListDelta(beforeShell.summaryCells, errorsSummaryCells, [
          "left",
          "top",
          "width",
          "height",
        ]),
      ),
      timelineRowDrift: Math.max(
        maxDelta(beforeRow.row, afterRow.row, ["width", "height"]),
        maxDelta(beforeRow.name, afterRow.name, ["left", "width"]),
        maxDelta(beforeRow.dur, afterRow.dur, ["left", "width"]),
        maxDelta(beforeRow.kind, afterRow.kind, ["left", "width"]),
        maxDelta(beforeRow.outcome, afterRow.outcome, ["left", "width"]),
      ),
      latencyRowDrift: latencyFirstRow
        ? Math.max(
            maxDelta(latencyRowBefore.row, latencyRowAfter.row, ["width", "height"]),
            maxDelta(latencyRowBefore.name, latencyRowAfter.name, ["left", "width"]),
            maxDelta(latencyRowBefore.dur, latencyRowAfter.dur, ["left", "width"]),
          )
        : 0,
      byKindColsDrift: maxListDelta(beforeKindCols, afterKindCols, ["left", "width"]),
      kindTableOverflow,
      ghStripDrift: maxListDelta(ghStripBefore, ghStripAfter, ["left", "top", "width", "height"]),
      ghColsDrift: maxListDelta(ghColsBefore, ghColsAfter, ["left", "width"]),
      ghTableOverflow,
      ghClippedLabels,
      bwWindowClipped,
    };
  })()`);
  check(
    "layout stability: outer popover (<= 1 px), meter header, tab bar, summary strip, Timeline/Latency/Errors/By kind/GitHub API (real renderGithubSummary) stay rock-steady (<= 0.5 px) with zero label clipping",
    layoutStability.panelOuterDrift <= 1.0 &&
      layoutStability.headerDrift <= TOLERANCE_PX &&
      layoutStability.navDrift <= TOLERANCE_PX &&
      layoutStability.tabsDrift <= TOLERANCE_PX &&
      layoutStability.meterStripDrift <= TOLERANCE_PX &&
      layoutStability.summaryStripDrift <= TOLERANCE_PX &&
      layoutStability.timelineRowDrift <= TOLERANCE_PX &&
      layoutStability.latencyRowDrift <= TOLERANCE_PX &&
      layoutStability.byKindColsDrift <= TOLERANCE_PX &&
      layoutStability.kindTableOverflow <= 1 &&
      layoutStability.ghStripDrift <= TOLERANCE_PX &&
      layoutStability.ghColsDrift <= TOLERANCE_PX &&
      layoutStability.ghTableOverflow <= 1 &&
      layoutStability.ghClippedLabels.length === 0 &&
      layoutStability.bwWindowClipped === false,
    layoutStability,
  );

  // A2 & A7: Responsive narrow-viewport audit (540, 460, 420, 360, 320 px):
  // By kind Name column & GitHub API Priority column never collapse and never overflow
  // .network-status-body; telemetry row never overflows at 320 px; short routes like
  // "GET /api/tree" fit cleanly at 540 px desktop width.
  // Crossing into a narrow window hides navigation and can dismiss its popovers
  // when focus moves. Open Cloud Status from an expanded pane at the new width.
  await evaluate(`document.getElementById("nav-network-btn").click()`);
  await waitFor(`document.getElementById("network-status-panel").hidden`);
  const narrowWidths = [540, 460, 420, 360, 320];
  const setWidth = (width) =>
    send("Emulation.setDeviceMetricsOverride", {
      width,
      height: 800,
      deviceScaleFactor: 1,
      mobile: false,
    });
  await setWidth(narrowWidths[0]);
  await waitFor(`document.getElementById("tree-pane").inert &&
    document.querySelector(".container").hasAttribute("data-nav-collapsed")`);
  await evaluate(`document.getElementById("nav-collapse-toggle").click()`);
  await waitFor(`!document.getElementById("tree-pane").inert &&
    !document.querySelector(".container").hasAttribute("data-nav-collapsed")`);
  await openCloudStatus();
  await evaluate(`(async () => {
    const raf = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    window.MetabrowserNetworkStatus.monitor.stop();
    const panel = document.getElementById("network-status-panel");
    const localChip = panel.querySelector(".event-log-traffic-chip-local");
    if (localChip?.getAttribute("aria-pressed") !== "true") {
      localChip?.click();
      await raf();
    }
    panel.querySelector('[data-health-tab="kinds"]')?.click();
  })()`);
  await waitFor(`document.querySelector("#network-status-panel .event-log-table tbody td")
      ?.getBoundingClientRect().width > 0`);
  const narrowAudit = [];
  for (const vw of narrowWidths) {
    await setWidth(vw);
    const probe = await evaluate(`(async () => {
      const raf = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      window.dispatchEvent(new Event("resize"));
      await raf();
      const panel = document.getElementById("network-status-panel");
      const body = panel.querySelector(".network-status-body");
      const totals = panel.querySelector(".network-status-meter-totals");
      const totalsOverflow = totals
        ? Math.round((totals.scrollWidth - totals.clientWidth) * 10) / 10
        : 999;

      // Measure By kind table on the already-settled Kinds view.
      const kindTable = panel.querySelector(".event-log-table");
      const nameTd = kindTable?.querySelector("tbody tr:first-child td:first-child");
      const origName = nameTd?.textContent ?? "";
      if (nameTd) nameTd.textContent = "GET /api/tree";
      await raf();
      const nameW = nameTd ? Math.round(nameTd.getBoundingClientRect().width * 10) / 10 : 0;
      const shortNameFits = nameTd ? nameTd.scrollWidth <= nameTd.clientWidth + 0.5 : false;
      if (nameTd) nameTd.textContent = origName;
      const kindBodyOverflow = Math.round((body.scrollWidth - body.clientWidth) * 10) / 10;

      // Measure GitHub API table rendered via real renderGithubSummary.
      const ghSlot = panel.querySelector(".network-status-github");
      const eventLogSlot = panel.querySelector(".network-status-event-log");
      eventLogSlot.hidden = true;
      ghSlot.hidden = false;
      window.MetabrowserHealthStatus.renderGithubSummary(document, ghSlot, {
        requests: {
          requests: 42,
          core: 30,
          graphql_points: 120,
          share_304: 0.4,
          peak_in_flight: 4,
          latency: { p50_ms: 85, p95_ms: 420 },
        },
        lanes: {
          visible: { requests: 12, core: 10, share_304: 0.5, latency: { p50_ms: 60 } },
          background: { requests: 30, core: 20, share_304: 0.35, latency: { p50_ms: 110 } },
        },
      });
      await raf();
      const priorityTd = ghSlot.querySelector(".network-status-gh-table tbody tr:first-child td:first-child");
      const priorityW = priorityTd ? Math.round(priorityTd.getBoundingClientRect().width * 10) / 10 : 0;
      const ghBodyOverflow = Math.round((body.scrollWidth - body.clientWidth) * 10) / 10;
      ghSlot.replaceChildren();
      ghSlot.hidden = true;
      eventLogSlot.hidden = false;
      await raf();
      const wideCols = [
        ...panel.querySelectorAll(".network-status-meter-wide .nav-network-tape .nav-network-bar"),
        panel.querySelector(".network-status-meter-wide .nav-network-bar-live"),
      ]
        .filter(Boolean)
        .map((bar) => Math.round(bar.getBoundingClientRect().width * 100) / 100);
      const wideColsUniformInt =
        wideCols.length === 24 &&
        wideCols.every((w) => Math.abs(w - Math.round(w)) <= 0.01) &&
        Math.max(...wideCols) - Math.min(...wideCols) === 0;
      return {
        vw: ${vw},
        panelW: Math.round(panel.getBoundingClientRect().width),
        wideColsUniformInt,
        wideColW: wideCols[0] ?? 0,
        totalsOverflow,
        nameW,
        shortNameFits,
        kindBodyOverflow,
        priorityW,
        ghBodyOverflow,
      };
    })()`);
    narrowAudit.push(probe);
  }
  await setWidth(1280);
  await evaluate(`(async () => {
    const raf = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    window.dispatchEvent(new Event("resize"));
    const panel = document.getElementById("network-status-panel");
    panel.querySelector('[data-health-tab="timeline"]')?.click();
    await raf();
    window.MetabrowserNetworkStatus.monitor.start();
  })()`);
  check(
    "narrow viewports (540..320 px): all 24 wide meter bars hold identical integer width, By kind Name >= 90 px, GitHub Priority >= 60 px, zero horizontal overflow across tables & telemetry row, and GET /api/tree fits at 540 px",
    narrowAudit.every(
      (p) =>
        p.panelW > 0 &&
        p.wideColW > 0 &&
        p.wideColsUniformInt &&
        p.totalsOverflow <= 1 &&
        p.nameW >= 90 &&
        p.kindBodyOverflow <= 1 &&
        p.priorityW >= 60 &&
        p.ghBodyOverflow <= 1 &&
        (p.vw < 540 || p.shortNameFits),
    ),
    narrowAudit,
  );

  // C2: Verify embedded `.event-log-kind` badges inside multi-part `.event-log-row-head`
  // disclosure buttons stay square (`0px`), carry no clickable-chip `::after` hover layer,
  // and draw no duplicate focus ring when the row button receives keyboard focus.
  // Wait for Timeline + Local rows to settle and pause the 250 ms live monitor across the
  // CDP pseudo-state audit so an async live refresh cannot detach `nodeId` between
  // `DOM.querySelector` and `CSS.forcePseudoState`.
  await send("DOM.enable");
  await send("CSS.enable");
  await evaluate(`(() => {
    const panel = document.getElementById("network-status-panel");
    const localChip = panel.querySelector(".event-log-traffic-chip-local");
    if (localChip?.getAttribute("aria-pressed") !== "true") {
      localChip?.click();
    }
  })()`);
  await waitFor(`(() => {
    const panel = document.getElementById("network-status-panel");
    if (!panel || panel.hidden) return false;
    if (panel.querySelector(".network-status-event-log .loading-progress")) return false;
    return panel.querySelector(".event-log-row-head") !== null;
  })()`);
  /**
   * Apply CDP `CSS.forcePseudoState` to a live node matched by *selectors* (first match wins),
   * run *readFn*, and always clear forced pseudo-states in `finally`. Retries cleanly if an
   * in-flight render detaches the node between `DOM.querySelector` and `CSS.forcePseudoState`.
   *
   * @param {string[]} selectors
   * @param {string[]} forcedPseudoClasses
   * @param {(matchedSelector: string) => Promise<unknown>} readFn
   */
  const withForcedPseudoState = async (selectors, forcedPseudoClasses, readFn) => {
    const isMissingNode = (err) =>
      typeof err?.message === "string" && err.message.includes("Could not find node");
    for (let attempt = 0; attempt < 3; attempt += 1) {
      const docResp = await send("DOM.getDocument", { depth: 0 });
      let nodeId = 0;
      let matchedSelector = "";
      for (const selector of selectors) {
        const found = await send("DOM.querySelector", {
          nodeId: docResp.root.nodeId,
          selector,
        });
        if (found.nodeId) {
          nodeId = found.nodeId;
          matchedSelector = selector;
          break;
        }
      }
      if (!nodeId) {
        return null;
      }
      try {
        await send("CSS.forcePseudoState", { nodeId, forcedPseudoClasses });
      } catch (err) {
        if (isMissingNode(err) && attempt < 2) {
          await sleep(50);
          continue;
        }
        throw err;
      }
      try {
        return await readFn(matchedSelector);
      } finally {
        await send("CSS.forcePseudoState", { nodeId, forcedPseudoClasses: [] }).catch((err) => {
          if (!isMissingNode(err)) {
            throw err;
          }
        });
      }
    }
    return null;
  };
  let eventLogKindAudit = null;
  await evaluate(`window.MetabrowserNetworkStatus?.monitor?.stop()`);
  try {
    eventLogKindAudit = await withForcedPseudoState(
      [
        '#network-status-panel .event-log-row:not([data-tone="unfinished"]) .event-log-row-head',
        "#network-status-panel .event-log-row-head",
      ],
      ["hover", "focus", "focus-visible"],
      (matchedSelector) =>
        evaluate(`(() => {
          const head = document.querySelector(${JSON.stringify(matchedSelector)});
          const kind = head?.querySelector(".event-log-kind");
          if (!head || !kind) return null;
          const headCs = getComputedStyle(head);
          const kindCs = getComputedStyle(kind);
          const afterCs = getComputedStyle(kind, "::after");
          return {
            borderRadius: kindCs.borderRadius,
            afterContent: afterCs.content,
            kindOutlineStyle: kindCs.outlineStyle,
            headOutlineStyle: headCs.outlineStyle,
          };
        })()`),
    );
  } finally {
    await evaluate(`window.MetabrowserNetworkStatus?.monitor?.start()`);
  }
  check(
    "static .event-log-kind inside multi-part .event-log-row-head stays square (0px) with no clickable-chip hover overlay or duplicate focus ring",
    eventLogKindAudit !== null &&
      eventLogKindAudit.borderRadius === "0px" &&
      (eventLogKindAudit.afterContent === "none" || eventLogKindAudit.afterContent === "normal") &&
      eventLogKindAudit.kindOutlineStyle === "none" &&
      eventLogKindAudit.headOutlineStyle === "solid",
    eventLogKindAudit,
  );

  // A3: Toggling category chips in "Open full logs" syncs back to the mounted popover on reopen.
  const fullOverlaySync = await evaluate(`(async () => {
    const raf = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const panel = document.getElementById("network-status-panel");
    const localChipBefore = panel.querySelector(".event-log-traffic-chip-local");
    if (localChipBefore?.getAttribute("aria-pressed") !== "true") {
      localChipBefore?.click();
      await raf();
    }
    const popoverLocalBefore = panel
      .querySelector(".event-log-traffic-chip-local")
      ?.getAttribute("aria-pressed");
    panel.querySelector(".network-status-full-btn")?.click();
    for (
      let i = 0;
      i < 120 && !document.querySelector(".network-status-full-modal .event-log-traffic-chip-local");
      i += 1
    ) {
      await raf();
    }
    const fullLocalChip = document.querySelector(
      ".network-status-full-modal .event-log-traffic-chip-local",
    );
    const fullLocalBefore = fullLocalChip?.getAttribute("aria-pressed") ?? null;
    fullLocalChip?.click();
    await raf();
    const fullLocalAfter = document
      .querySelector(".network-status-full-modal .event-log-traffic-chip-local")
      ?.getAttribute("aria-pressed");
    document.querySelector(".network-status-full-modal .modal-close")?.click();
    await raf();
    document.getElementById("nav-network-btn")?.click();
    await raf();
    const popoverLocalAfter = panel
      .querySelector(".event-log-traffic-chip-local")
      ?.getAttribute("aria-pressed");
    return {
      popoverLocalBefore,
      fullLocalBefore,
      fullLocalAfter,
      popoverLocalAfter,
    };
  })()`);
  check(
    "Open full logs category chip sync: toggling Local OFF in full overlay updates popover minibrowser on reopen",
    fullOverlaySync.popoverLocalBefore === "true" &&
      fullOverlaySync.fullLocalBefore === "true" &&
      fullOverlaySync.fullLocalAfter === "false" &&
      fullOverlaySync.popoverLocalAfter === "false",
    fullOverlaySync,
  );

  // Live row insertion animation in real Chrome: when a new request arrives while the
  // popover is open at scrollTop=0, the new row slides in from the top (`data-entering="down"`),
  // existing rows preserve DOM identity and FLIP-glide downward, and all animation classes
  // and clip attributes clean up cleanly once settled.
  const liveInsertAnim = await evaluate(`(async () => {
    const raf = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const panel = document.getElementById("network-status-panel");
    const localChip = panel.querySelector(".event-log-traffic-chip-local");
    const localWasOn = localChip?.getAttribute("aria-pressed") === "true";
    if (!localWasOn) {
      localChip?.click();
    }
    const deadline = Date.now() + 5000;
    while (
      Date.now() < deadline &&
      (!panel.querySelector(".event-log-body .event-log-row") ||
        panel.querySelector(".network-status-event-log .loading-progress"))
    ) {
      await raf();
    }
    const body = panel.querySelector(".event-log-body");
    const scroller = panel.querySelector(".network-status-body");
    if (scroller) scroller.scrollTop = 0;
    await raf();
    const initialEntering = panel.querySelectorAll(".event-log-row-entering").length;
    const prevTopRow = body?.querySelector(".event-log-row") ?? null;
    const prevTopKey = prevTopRow?.dataset?.key ?? null;

    let observed = null;
    const obs = new MutationObserver((mutations) => {
      if (observed) return;
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node instanceof HTMLElement && node.classList.contains("event-log-row")) {
            // animateRowInsertions runs synchronously right after DOM insertion, so sample
            // on the next microtask before the first animation frame completes.
            queueMicrotask(() => {
              if (observed) return;
              const newAnims = node.getAnimations();
              const prevAnims = prevTopRow ? prevTopRow.getAnimations() : [];
              observed = {
                newKey: node.dataset.key ?? null,
                enteringClass: node.classList.contains("event-log-row-entering"),
                enteringDir: node.dataset.entering ?? null,
                bodyClipping: body?.dataset.animatingInsert ?? null,
                newAnimCount: newAnims.length,
                prevRowPreserved: Boolean(prevTopRow && body?.contains(prevTopRow)),
                prevAnimCount: prevAnims.length,
              };
            });
            return;
          }
        }
      }
    });
    if (body) {
      obs.observe(body, { childList: true });
    }
    try {
      await fetch("/api/identity", { headers: { accept: "application/json" } });
      await window.MetabrowserNetworkStatus?.monitor?.pollNow();
      const waitEnd = Date.now() + 4000;
      while (!observed && Date.now() < waitEnd) {
        await raf();
      }
      // Pause background live polling while waiting for the observed insertion to settle so
      // unrelated local requests cannot kick off a second animation mid-assertion.
      window.MetabrowserNetworkStatus?.monitor?.stop();
      const settleEnd = Date.now() + 1500;
      while (
        Date.now() < settleEnd &&
        (panel.querySelectorAll(".event-log-row-entering").length > 0 ||
          panel.querySelectorAll("[data-entering]").length > 0 ||
          body?.dataset.animatingInsert !== undefined)
      ) {
        await raf();
      }
      const settled = {
        remainingEntering: panel.querySelectorAll(".event-log-row-entering").length,
        remainingDataEntering: panel.querySelectorAll("[data-entering]").length,
        bodyClippingAfter: body?.dataset.animatingInsert ?? null,
        topInlineTransform: body?.querySelector(".event-log-row")?.style.transform ?? "",
      };
      return { initialEntering, prevTopKey, observed, settled };
    } finally {
      obs.disconnect();
      window.MetabrowserNetworkStatus?.monitor?.start();
      if (!localWasOn && localChip?.getAttribute("aria-pressed") === "true") {
        localChip.click();
        await raf();
      }
    }
  })()`);
  check(
    "live row insertion in Chrome: initial open settled, new request animates in downward with existing row FLIP-gliding in place, and settles cleanly with zero stuck attributes",
    liveInsertAnim.initialEntering === 0 &&
      liveInsertAnim.observed !== null &&
      liveInsertAnim.observed.newKey !== liveInsertAnim.prevTopKey &&
      liveInsertAnim.observed.enteringClass === true &&
      liveInsertAnim.observed.enteringDir === "down" &&
      liveInsertAnim.observed.bodyClipping === "true" &&
      liveInsertAnim.observed.newAnimCount >= 1 &&
      liveInsertAnim.observed.prevRowPreserved === true &&
      liveInsertAnim.observed.prevAnimCount >= 1 &&
      liveInsertAnim.settled.remainingEntering === 0 &&
      liveInsertAnim.settled.remainingDataEntering === 0 &&
      liveInsertAnim.settled.bodyClippingAfter === null &&
      liveInsertAnim.settled.topInlineTransform === "",
    liveInsertAnim,
  );
  step("scenario-2-minibrowser-tabs");

  // Toggle "Work offline" inside the popover on the Git repo -> POST /api/source/connectivity,
  // GET /api/health flips to manual_offline, #nav-network-btn[data-health] becomes offline,
  // badge label changes Online -> Offline -> Online with 0.0 px width or toggle-position shift.
  const measureStatusHeader = `(() => {
    const panel = document.getElementById("network-status-panel");
    const badge = panel.querySelector(".network-status-badge");
    const toggle = panel.querySelector(".network-status-offline-toggle");
    const bRect = badge.getBoundingClientRect();
    const tRect = toggle.getBoundingClientRect();
    return {
      label: panel.querySelector(".network-status-badge-text")?.textContent?.trim() ?? "",
      summary: panel.querySelector(".network-status-summary")?.textContent?.trim() ?? "",
      badgeWidth: Math.round(bRect.width * 100) / 100,
      badgeHeight: Math.round(bRect.height * 100) / 100,
      toggleLeft: Math.round(tRect.left * 100) / 100,
      badgeRadius: getComputedStyle(badge).borderRadius,
      inflightRadius: getComputedStyle(panel.querySelector(".network-status-inflight")).borderRadius,
    };
  })()`;
  const statusHeaderBefore = await evaluate(measureStatusHeader);

  const connPostsBefore = networkLog.filter(
    (entry) => entry.method === "POST" && entry.url.includes("/api/source/connectivity"),
  ).length;
  await evaluate(`(() => {
    const toggle = document.querySelector(
      '#network-status-panel .network-status-offline-host button'
    );
    toggle?.click();
  })()`);
  await waitFor(`(() => {
    const btn = document.getElementById("nav-network-btn");
    const badge = document.querySelector("#network-status-panel .network-status-badge-text");
    return btn?.dataset.health === "offline" && badge?.textContent?.trim() === "Offline";
  })()`);
  const statusHeaderOffline = await evaluate(measureStatusHeader);
  const healthManualOffline = await evaluate(
    `(async () => (await fetch("/api/health", { cache: "no-store" })).json())()`,
  );
  const connPostsOffline = networkLog.filter(
    (entry) => entry.method === "POST" && entry.url.includes("/api/source/connectivity"),
  );
  check(
    "Work offline toggle ON: posts /api/source/connectivity, /api/health -> manual_offline, button -> offline, concise Offline label with full summary",
    connPostsOffline.length > connPostsBefore &&
      connPostsOffline.at(-1)?.status === 200 &&
      Boolean(connPostsOffline.at(-1)?.postData?.includes('"manual_offline":true')) &&
      healthManualOffline.level === "manual_offline" &&
      healthManualOffline.connectivity?.manual_offline === true &&
      healthManualOffline.mode === "checkout" &&
      statusHeaderOffline.label === "Offline" &&
      statusHeaderOffline.summary === "Working offline. Local files stay available.",
    { lastPost: connPostsOffline.at(-1), health: healthManualOffline, statusHeaderOffline },
  );

  const offlineVisualShift = await evaluate(`(() => {
    const { paint } = ${PAINT_HELPER};
    const rgb = (c) => paint([[c, 1]]).slice(0, 3).join(",");
    const panel = document.getElementById("network-status-panel");
    const btn = document.getElementById("nav-network-btn");
    const legend = panel.querySelector(".network-status-meter-legend");
    const totals = panel.querySelector(".network-status-meter-totals");
    const localChip = legend.querySelector(".event-log-traffic-chip-local");
    const localChipBeforeCs = localChip ? getComputedStyle(localChip, "::before") : null;
    const apiItem = legend.querySelector('[data-legend="api"]');
    const gitSyncItem = legend.querySelector('[data-legend="git_sync"]');
    const slash = btn.querySelector(".nav-network-cloud-slash");
    const toggle = panel.querySelector(".network-status-offline-host button");
    const toggleCs = toggle ? getComputedStyle(toggle) : null;
    const rootCs = getComputedStyle(document.documentElement);
    return {
      buttonManualOffline: btn.dataset.manualOffline,
      slashVisible: getComputedStyle(slash).display !== "none",
      headerMeterOffline: btn.querySelector(".nav-network-meter")?.dataset.offline,
      wideMeterOffline: panel.querySelector(".network-status-meter-wide")?.dataset.offline,
      legendOffline: legend.dataset.offline,
      apiPaused: apiItem?.dataset.paused,
      gitSyncPaused: gitSyncItem?.dataset.paused,
      apiLabel: apiItem?.textContent?.trim(),
      gitSyncLabel: gitSyncItem?.textContent?.trim(),
      summary: totals.querySelector(".network-status-legend-summary")?.textContent?.trim(),
      offlineSwatchColor: localChipBeforeCs
        ? localChipBeforeCs.borderTopColor || localChipBeforeCs.backgroundColor
        : "",
      togglePressed: toggle?.getAttribute("aria-pressed"),
      toggleColorRgb: toggleCs ? rgb(toggleCs.color) : "",
      linkRgb: rgb(rootCs.getPropertyValue("--link").trim()),
      toggleBgRgb: toggleCs ? rgb(toggleCs.backgroundColor) : "",
      highlightRgb: rgb(rootCs.getPropertyValue("--highlight-bg").trim()),
    };
  })()`);
  check(
    "Work offline toggle ON: shifts meter & legend to warm amber offline palette, shows Local only + paused API/Git Sync + slashed Cloud icon + blue active chip",
    offlineVisualShift.buttonManualOffline === "true" &&
      offlineVisualShift.slashVisible &&
      offlineVisualShift.headerMeterOffline === "true" &&
      offlineVisualShift.wideMeterOffline === "true" &&
      offlineVisualShift.legendOffline === "true" &&
      offlineVisualShift.apiPaused === "true" &&
      offlineVisualShift.gitSyncPaused === "true" &&
      offlineVisualShift.apiLabel === "API" &&
      offlineVisualShift.gitSyncLabel === "Git Sync" &&
      offlineVisualShift.summary.startsWith("Local only · 4m:") &&
      offlineVisualShift.offlineSwatchColor !== popoverHeaderVisuals.onlineSwatchColor &&
      offlineVisualShift.togglePressed === "true" &&
      offlineVisualShift.toggleColorRgb === offlineVisualShift.linkRgb &&
      offlineVisualShift.toggleBgRgb === offlineVisualShift.highlightRgb,
    { onlineSwatch: popoverHeaderVisuals.onlineSwatchColor, offlineVisualShift },
  );

  // A5: Verify offline full-size discrete local bricks (both normal and hard-capped bursts) and
  // offline local swatch stay visible in forced-colors: active with zero 1 px overflow sliver.
  await send("Emulation.setEmulatedMedia", {
    features: [{ name: "forced-colors", value: "active" }],
  });
  const forcedColorsOffline = await evaluate(`(async () => {
    const raf = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const panel = document.getElementById("network-status-panel");
    const localToggle = panel.querySelector(".event-log-traffic-chip-local");
    // C2: Verify unpressed Local swatch stays hollow (Canvas fill + CanvasText border)
    // while offline in forced-colors before enabling Local.
    if (localToggle?.getAttribute("aria-pressed") === "true") {
      localToggle.click();
      await raf();
    }
    const unpressedLocalBefore = panel.querySelector(".event-log-traffic-chip-local");
    const unpressedCs = unpressedLocalBefore
      ? getComputedStyle(unpressedLocalBefore, "::before")
      : null;
    const unpressedOfflineSwatchBg = unpressedCs?.backgroundColor ?? null;
    const unpressedOfflineSwatchBorder = unpressedCs?.borderTopColor ?? null;
    unpressedLocalBefore?.click();
    await raf();
    const { conveyor } = window.MetabrowserNetworkStatus;
    const buckets = Array.from({ length: 24 }, () => [0, 0, 0, 0, 0, 0]);
    buckets[19] = [8, 0, 0, 0, 0, 0]; // remote overflow burst on connected header meter (B1)
    buckets[20] = [0, 0, 0, 40, 0, 0]; // hard-capped burst (24 full 3 px bricks, no 1 px sliver)
    buckets[21] = [0, 0, 0, 20, 0, 0]; // 20 full 3 px bricks without truncation
    buckets[22] = [0, 0, 0, 3, 0, 0]; // 3 full 3 px bricks
    conveyor.ingest({ buckets, bucketS: 5, headSlot: 900, slotOffsetMs: 100 });
    await raf();
    const wideMeter = panel.querySelector(".network-status-meter-wide");
    const headerMeter = document.querySelector("#nav-network-btn .nav-network-meter");
    const bars = wideMeter.querySelectorAll(".nav-network-tape .nav-network-bar");
    const headerOverflowBar = headerMeter?.querySelector('.nav-network-bar[data-overflow="true"]');
    const capTicks = bars[20]?.querySelectorAll(".nav-network-seg-local .nav-network-tick") ?? [];
    const twentyTicks = bars[21]?.querySelectorAll(".nav-network-seg-local .nav-network-tick") ?? [];
    const discreteTick = bars[22]?.querySelector(".nav-network-seg-local .nav-network-tick");
    const offlineLocalChip = panel.querySelector(".event-log-traffic-chip-local");
    const bodyBg = getComputedStyle(document.body).backgroundColor;
    const bodyText = getComputedStyle(document.body).color;
    return {
      forcedColorsMatches: window.matchMedia("(forced-colors: active)").matches,
      wideOffline: wideMeter.dataset.offline,
      capMode: bars[20]?.dataset.ticks ?? null,
      capOverflowFlag: bars[20]?.dataset.overflow ?? null,
      capTickCount: capTicks.length,
      capBoxShadow: bars[20] ? getComputedStyle(bars[20]).boxShadow : null,
      twentyTickCount: twentyTicks.length,
      headerOverflowBoxShadow: headerOverflowBar
        ? getComputedStyle(headerOverflowBar).boxShadow
        : null,
      discreteMode: bars[22]?.dataset.ticks ?? null,
      bodyBg,
      bodyText,
      capTickBg: capTicks[0] ? getComputedStyle(capTicks[0]).backgroundColor : null,
      discreteTickBg: discreteTick ? getComputedStyle(discreteTick).backgroundColor : null,
      unpressedOfflineSwatchBg,
      unpressedOfflineSwatchBorder,
      offlineSwatchBg: offlineLocalChip
        ? getComputedStyle(offlineLocalChip, "::before").backgroundColor
        : null,
    };
  })()`);
  await send("Emulation.setEmulatedMedia", { features: [] });
  check(
    "forced-colors offline: hard-capped and normal discrete local bricks and offline local swatch render in CanvasText with zero 1 px overflow box-shadow slivers",
    forcedColorsOffline.forcedColorsMatches &&
      forcedColorsOffline.wideOffline === "true" &&
      forcedColorsOffline.capMode === "discrete" &&
      forcedColorsOffline.capOverflowFlag === "true" &&
      forcedColorsOffline.capTickCount === 24 &&
      forcedColorsOffline.capBoxShadow === "none" &&
      forcedColorsOffline.twentyTickCount === 20 &&
      forcedColorsOffline.headerOverflowBoxShadow === "none" &&
      forcedColorsOffline.discreteMode === "discrete" &&
      forcedColorsOffline.capTickBg === forcedColorsOffline.bodyText &&
      forcedColorsOffline.capTickBg !== forcedColorsOffline.bodyBg &&
      forcedColorsOffline.discreteTickBg === forcedColorsOffline.bodyText &&
      forcedColorsOffline.unpressedOfflineSwatchBg === forcedColorsOffline.bodyBg &&
      forcedColorsOffline.unpressedOfflineSwatchBorder === forcedColorsOffline.bodyText &&
      forcedColorsOffline.offlineSwatchBg === forcedColorsOffline.bodyText,
    forcedColorsOffline,
  );

  // Toggle "Work offline" back OFF -> recovers cleanly to online.
  const connPostsMid = connPostsOffline.length;
  await evaluate(`(() => {
    const toggle = document.querySelector(
      '#network-status-panel .network-status-offline-host button'
    );
    toggle?.click();
  })()`);
  await waitFor(`(() => {
    const btn = document.getElementById("nav-network-btn");
    const badge = document.querySelector("#network-status-panel .network-status-badge-text");
    return btn?.dataset.health === "online" && badge?.textContent?.trim() === "Online";
  })()`);
  const statusHeaderRecovered = await evaluate(measureStatusHeader);
  const healthRecovered = await evaluate(
    `(async () => (await fetch("/api/health", { cache: "no-store" })).json())()`,
  );
  const connPostsRecovered = networkLog.filter(
    (entry) => entry.method === "POST" && entry.url.includes("/api/source/connectivity"),
  );
  check(
    "Work offline toggle OFF: posts /api/source/connectivity, /api/health -> online, button -> online",
    connPostsRecovered.length > connPostsMid &&
      connPostsRecovered.at(-1)?.status === 200 &&
      Boolean(connPostsRecovered.at(-1)?.postData?.includes('"manual_offline":false')) &&
      healthRecovered.level === "online" &&
      healthRecovered.connectivity?.manual_offline === false,
    { lastPost: connPostsRecovered.at(-1), health: healthRecovered },
  );
  check(
    "fixed-width status badge & square static displays: toggling Work offline twice shifts .network-status-badge width and .network-status-offline-toggle left by <= 0.1 px (0.0 px) with 0px border-radius",
    Math.abs(statusHeaderBefore.badgeWidth - statusHeaderOffline.badgeWidth) <= 0.1 &&
      Math.abs(statusHeaderBefore.badgeWidth - statusHeaderRecovered.badgeWidth) <= 0.1 &&
      Math.abs(statusHeaderBefore.toggleLeft - statusHeaderOffline.toggleLeft) <= 0.1 &&
      Math.abs(statusHeaderBefore.toggleLeft - statusHeaderRecovered.toggleLeft) <= 0.1 &&
      statusHeaderBefore.badgeRadius === "0px" &&
      statusHeaderOffline.badgeRadius === "0px" &&
      statusHeaderBefore.inflightRadius === "0px" &&
      statusHeaderOffline.inflightRadius === "0px",
    {
      before: statusHeaderBefore,
      offline: statusHeaderOffline,
      recovered: statusHeaderRecovered,
    },
  );
  process.stderr.write(
    `chrome-metrics ${JSON.stringify({
      wideCols: tickVerification.wideColumnWidths,
      popoverBricks: {
        req1: {
          h: tickVerification.popover.req1.barHeight,
          min: tickVerification.popover.req1.minTickHeight,
          max: tickVerification.popover.req1.maxTickHeight,
          n: tickVerification.popover.req1.tickCount,
        },
        req3: {
          h: tickVerification.popover.req3.barHeight,
          min: tickVerification.popover.req3.minTickHeight,
          max: tickVerification.popover.req3.maxTickHeight,
          n: tickVerification.popover.req3.tickCount,
        },
        req7: {
          h: tickVerification.popover.req7.barHeight,
          min: tickVerification.popover.req7.minTickHeight,
          max: tickVerification.popover.req7.maxTickHeight,
          n: tickVerification.popover.req7.tickCount,
        },
        req12: {
          h: tickVerification.popover.req12.barHeight,
          min: tickVerification.popover.req12.minTickHeight,
          max: tickVerification.popover.req12.maxTickHeight,
          n: tickVerification.popover.req12.tickCount,
        },
        req30: {
          h: tickVerification.popover.req30.barHeight,
          min: tickVerification.popover.req30.minTickHeight,
          max: tickVerification.popover.req30.maxTickHeight,
          n: tickVerification.popover.req30.tickCount,
          overflow: tickVerification.popover.req30.overflow,
        },
      },
      statusHeader: {
        before: statusHeaderBefore,
        offline: statusHeaderOffline,
        recovered: statusHeaderRecovered,
      },
    })}\n`,
  );
  step("scenario-2-work-offline");

  // Escape key dismisses #network-status-panel cleanly and returns focus to #nav-network-btn.
  await evaluate(
    `document.querySelector("#network-status-panel .network-status-offline-host button")?.focus()`,
  );
  const focusedInsideBeforeEsc = await evaluate(
    `document.getElementById("network-status-panel").contains(document.activeElement)`,
  );
  await send("Input.dispatchKeyEvent", {
    type: "keyDown",
    key: "Escape",
    code: "Escape",
    windowsVirtualKeyCode: 27,
    nativeVirtualKeyCode: 27,
  });
  await send("Input.dispatchKeyEvent", {
    type: "keyUp",
    key: "Escape",
    code: "Escape",
    windowsVirtualKeyCode: 27,
    nativeVirtualKeyCode: 27,
  });
  await waitFor(`document.getElementById("network-status-panel")?.hidden === true`);
  const afterEscape = await evaluate(`(() => ({
    panelHidden: document.getElementById("network-status-panel")?.hidden === true,
    expanded: document.getElementById("nav-network-btn")?.getAttribute("aria-expanded"),
    activeId: document.activeElement?.id ?? null,
  }))()`);
  check(
    "Escape key dismisses #network-status-panel and returns focus to #nav-network-btn",
    focusedInsideBeforeEsc &&
      afterEscape.panelHidden &&
      afterEscape.expanded === "false" &&
      afterEscape.activeId === "nav-network-btn",
    { focusedInsideBeforeEsc, afterEscape },
  );

  // Restore sidebar width and verify zero console/page errors through Scenarios 1 & 2.
  await evaluate(`(() => {
    const pane = document.querySelector(".tree-pane");
    pane.style.width = "";
    pane.style.minWidth = "";
  })()`);
  check(
    "Scenarios 1 & 2 completed with zero console errors and zero uncaught page exceptions",
    consoleErrors.length === 0 && pageExceptions.length === 0,
    { consoleErrors, pageExceptions },
  );
  step("scenario-2-complete");

  // ── Scenario 3: Two-Plane Resilience (Plane B server offline + Plane A CDP drop) ──
  // Populate both #tab-files and #tab-git so we verify neither is destroyed across transitions.
  await evaluate(`document.querySelector('.nav-tab-bar [data-tab="git"]')?.click()`);
  await waitFor(`document.querySelectorAll("#tab-git .git-graph-row").length >= 2`);
  await evaluate(`document.querySelector('.nav-tab-bar [data-tab="files"]')?.click()`);
  const readUiPreserved = `(() => ({
    filesCount: document.querySelectorAll("#tab-files .tree-item").length,
    gitCount: document.querySelectorAll("#tab-git .git-graph-row").length,
    previewText: (document.querySelector(".md-body")?.textContent ?? "").includes("Connectivity Demo"),
    healthAttr: document.getElementById("nav-network-btn")?.dataset.health ?? null,
    sseState: window.__mbSseState ?? null,
    navigatorOnLine: navigator.onLine,
  }))()`;
  // The retained Files tree can be ready while its Markdown preview is still mounting.
  await waitFor(`((ui) => ui.filesCount > 0 && ui.previewText)(${readUiPreserved})`);
  const baselineUi = await evaluate(readUiPreserved);
  check(
    "baseline: cached #tab-files, #tab-git, and markdown preview are populated before offline transitions",
    baselineUi.filesCount > 0 &&
      baselineUi.gitCount >= 2 &&
      baselineUi.previewText &&
      baselineUi.healthAttr === "online" &&
      baselineUi.sseState === "ok",
    baselineUi,
  );

  // Plane B server offline via POST /api/source/connectivity { hint: "offline" }.
  const planeBOffline = await evaluate(`(async () => {
    const post = await fetch("/api/source/connectivity", {
      method: "POST",
      headers: { "content-type": "application/json", accept: "application/json" },
      body: JSON.stringify({ hint: "offline", reason: "chrome_e2e_plane_b" }),
    });
    const snap = await post.json();
    await window.MetabrowserNetworkStatus.monitor.pollNow();
    const health = await (await fetch("/api/health", { cache: "no-store" })).json();
    return { status: post.status, snap, health };
  })()`);
  await waitFor(`document.getElementById("nav-network-btn")?.dataset.health === "offline"`);
  const duringPlaneB = await evaluate(readUiPreserved);
  check(
    "Plane B offline: POST /api/source/connectivity flips /api/health and #nav-network-btn to offline without destroying tabs",
    planeBOffline.status === 200 &&
      planeBOffline.health.level === "offline" &&
      planeBOffline.health.connectivity?.manual_offline === false &&
      duringPlaneB.healthAttr === "offline" &&
      duringPlaneB.filesCount === baselineUi.filesCount &&
      duringPlaneB.gitCount === baselineUi.gitCount &&
      duringPlaneB.previewText,
    { planeBOffline: planeBOffline.health?.connectivity, duringPlaneB },
  );

  // Recover Plane B via POST /api/source/connectivity { hint: "online" }.
  const epochBeforeRecover = planeBOffline.health.connectivity?.recovery_epoch ?? 0;
  await evaluate(`(async () => {
    await fetch("/api/source/connectivity", {
      method: "POST",
      headers: { "content-type": "application/json", accept: "application/json" },
      body: JSON.stringify({ hint: "online", reason: "chrome_e2e_plane_b_recover" }),
    });
    await window.MetabrowserNetworkStatus.monitor.pollNow();
  })()`);
  await waitFor(`document.getElementById("nav-network-btn")?.dataset.health === "online"`);
  const healthAfterPlaneB = await evaluate(
    `(async () => (await fetch("/api/health", { cache: "no-store" })).json())()`,
  );
  check(
    "Plane B recovery: #nav-network-btn returns to online and recovery_epoch advances",
    healthAfterPlaneB.level === "online" &&
      (healthAfterPlaneB.connectivity?.recovery_epoch ?? 0) > epochBeforeRecover,
    healthAfterPlaneB.connectivity,
  );
  step("scenario-3-plane-b");

  // Plane A drop & recovery via CDP Network.emulateNetworkConditions.
  // In headless Chrome, offline:true severs loopback too, exercising Plane A disconnect
  // ("disconnected") and SSE /api/events recovery without destroying cached tabs.
  await send("Network.emulateNetworkConditions", {
    offline: true,
    latency: 0,
    downloadThroughput: 0,
    uploadThroughput: 0,
  });
  await waitFor(`(() => {
    const level = document.getElementById("nav-network-btn")?.dataset.health;
    return navigator.onLine === false && level === "disconnected";
  })()`);
  const duringPlaneA = await evaluate(readUiPreserved);
  check(
    "Plane A CDP offline: navigator.onLine=false, #nav-network-btn -> disconnected, #tab-files and #tab-git preserved",
    duringPlaneA.navigatorOnLine === false &&
      duringPlaneA.healthAttr === "disconnected" &&
      duringPlaneA.filesCount === baselineUi.filesCount &&
      duringPlaneA.gitCount === baselineUi.gitCount &&
      duringPlaneA.previewText,
    duringPlaneA,
  );

  // Restore network via CDP and verify SSE /api/events and #nav-network-btn recover cleanly.
  await send("Network.emulateNetworkConditions", {
    offline: false,
    latency: 0,
    downloadThroughput: -1,
    uploadThroughput: -1,
  });
  await waitFor(`(() => {
    const level = document.getElementById("nav-network-btn")?.dataset.health;
    return navigator.onLine === true && window.__mbSseState === "ok" && level === "online";
  })()`);
  const afterPlaneA = await evaluate(readUiPreserved);
  check(
    "Plane A CDP recovery: SSE /api/events reconnects to ok, #nav-network-btn returns to online, tabs preserved",
    afterPlaneA.navigatorOnLine === true &&
      afterPlaneA.sseState === "ok" &&
      afterPlaneA.healthAttr === "online" &&
      afterPlaneA.filesCount === baselineUi.filesCount &&
      afterPlaneA.gitCount === baselineUi.gitCount &&
      afterPlaneA.previewText,
    afterPlaneA,
  );
  // Confirm Git checkout also honors Plane B navigator.onLine=false while Plane A stays up.
  const checkoutNavOffline = await evaluate(`(async () => {
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    window.dispatchEvent(new Event("offline"));
    await window.MetabrowserNetworkStatus.monitor.pollNow();
    const offlineState = document.getElementById("nav-network-btn")?.dataset.health ?? null;
    delete navigator.onLine;
    window.dispatchEvent(new Event("online"));
    await window.MetabrowserNetworkStatus.monitor.pollNow();
    const recoveredState = document.getElementById("nav-network-btn")?.dataset.health ?? null;
    return { offlineState, recoveredState };
  })()`);
  check(
    "Git checkout honors Plane B navigator.onLine=false (offline -> online) while Plane A stays reachable",
    checkoutNavOffline.offlineState === "offline" && checkoutNavOffline.recoveredState === "online",
    checkoutNavOffline,
  );
  step("scenario-3-plane-a");

  // Plain folder invariant: on a plain directory (mode === "folder"), navigator.onLine === false
  // keeps #nav-network-btn at "online" while the local server (Plane A) stays reachable,
  // and CDP Network.emulateNetworkConditions offline/online recovers cleanly as well.
  await send("Page.navigate", { url: `${plan.plainBase}/view/README.md` });
  await waitFor(`(() => {
    const net = window.MetabrowserNetworkStatus;
    const btn = document.getElementById("nav-network-btn");
    return Boolean(
      net &&
      btn &&
      net.monitor.snapshot().serverHealth?.mode === "folder" &&
      btn.dataset.health === "online" &&
      window.__mbSseState === "ok" &&
      document.querySelectorAll("#tab-files .tree-item").length > 0
    );
  })()`);

  // Verify Plane B browser offline (navigator.onLine === false while local server Plane A stays reachable).
  const plainNavigatorOffline = await evaluate(`(async () => {
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    window.dispatchEvent(new Event("offline"));
    await window.MetabrowserNetworkStatus.monitor.pollNow();
    const snap = window.MetabrowserNetworkStatus.monitor.snapshot();
    const result = {
      navigatorOnLine: navigator.onLine,
      mode: snap.mode,
      level: snap.level,
      healthAttr: document.getElementById("nav-network-btn")?.dataset.health ?? null,
    };
    delete navigator.onLine;
    window.dispatchEvent(new Event("online"));
    await window.MetabrowserNetworkStatus.monitor.pollNow();
    return result;
  })()`);
  check(
    "plain folder invariant: navigator.onLine=false keeps #nav-network-btn online while Plane A is reachable",
    plainNavigatorOffline.navigatorOnLine === false &&
      plainNavigatorOffline.mode === "folder" &&
      plainNavigatorOffline.level === "online" &&
      plainNavigatorOffline.healthAttr === "online",
    plainNavigatorOffline,
  );

  // Also test CDP Network.emulateNetworkConditions on the plain folder: wait for any
  // in-flight /api/health poll to settle, verify Plane A semantics match actual loopback
  // reachability, and verify clean recovery once CDP offline is cleared.
  await send("Network.emulateNetworkConditions", {
    offline: true,
    latency: 0,
    downloadThroughput: 0,
    uploadThroughput: 0,
  });
  await waitFor(`navigator.onLine === false`);
  const loopbackReachable = await evaluate(`(async () => {
    try {
      const resp = await fetch("/api/health", { cache: "no-store" });
      return resp.ok;
    } catch {
      return false;
    }
  })()`);
  const expectedPlainCdpState = loopbackReachable ? "online" : "disconnected";
  await waitFor(
    `document.getElementById("nav-network-btn")?.dataset.health === ${JSON.stringify(expectedPlainCdpState)}`,
  );
  const plainCdpOffline = await evaluate(`(() => ({
    navigatorOnLine: navigator.onLine,
    healthAttr: document.getElementById("nav-network-btn")?.dataset.health ?? null,
    filesCount: document.querySelectorAll("#tab-files .tree-item").length,
  }))()`);
  await send("Network.emulateNetworkConditions", {
    offline: false,
    latency: 0,
    downloadThroughput: -1,
    uploadThroughput: -1,
  });
  await waitFor(`(() => {
    const level = document.getElementById("nav-network-btn")?.dataset.health;
    return navigator.onLine === true && window.__mbSseState === "ok" && level === "online";
  })()`);
  check(
    "plain folder CDP Network.emulateNetworkConditions: honors loopback Plane A reachability and recovers cleanly",
    plainCdpOffline.navigatorOnLine === false &&
      plainCdpOffline.filesCount > 0 &&
      plainCdpOffline.healthAttr === expectedPlainCdpState,
    { loopbackReachable, expectedPlainCdpState, ...plainCdpOffline },
  );

  check(
    "zero uncaught page exceptions across all scenarios",
    pageExceptions.length === 0,
    pageExceptions,
  );
  step("scenario-3-complete");
} finally {
  await chrome.close();
  step("closed");
}

if (failures.length > 0) {
  console.error(`connectivity in Chrome: ${failures.length} failure(s):\n${failures.join("\n")}`);
  process.exit(1);
}
console.log(`connectivity in Chrome: ${checks} checks passed`);
