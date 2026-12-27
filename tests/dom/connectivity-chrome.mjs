// Headless Chrome E2E matrix for connectivity, MenuMeters, and Cloud Status popover:
//   Scenario 1: Header control geometry & ordering (left group #header-home ->
//               #root-details -> #settings-control; right-aligned #nav-refresh ->
//               #nav-network-btn), smooth 12-bar conveyor meter (11
//               history bars gliding left + 1 pinned live bar) placed left of the
//               mirrored status-colored Cloud icon, stacked OKLCH segments, pointer-only
//               tooltip stability (mouseenter vs keyboard focus), and Light/Dark computed
//               WCAG contrast & distinct shapes for all 5 Cloud icon states and --meter-*
//               tokens.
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

  // Trigger one real local API fetch + poll and wait for a completed 5 s bucket to enter
  // the calm header history tape so MenuMeters glides smoothly leftward.
  await evaluate(`(async () => {
    await fetch("/api/identity", { headers: { accept: "application/json" } });
    await window.MetabrowserNetworkStatus.monitor.pollNow();
  })()`);
  await waitFor(
    `(() => {
    const bars = [...document.querySelectorAll("#nav-network-btn .nav-network-tape .nav-network-bar")];
    return bars.some((bar) => (bar.dataset.kind || "idle") !== "idle");
  })()`,
    10000,
  );
  await frames();

  const headerLayout = await evaluate(`(() => {
    const header = document.querySelector(".app-header");
    const home = document.getElementById("header-home");
    const info = document.getElementById("root-details");
    const settings = document.getElementById("settings-control");
    const refresh = document.getElementById("nav-refresh");
    const network = document.getElementById("nav-network-btn");
    if (!header || !home || !info || !settings || !refresh || !network) {
      return null;
    }
    const order = [...header.children].map((el) => el.id || el.className);
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
    };
    const meter = network.querySelector(".nav-network-meter");
    const icon = network.querySelector(".nav-network-icon");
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
        settings: order.indexOf("settings-control"),
        refresh: order.indexOf("nav-refresh"),
        network: order.indexOf("nav-network-btn"),
      },
      hasStateDot: network.querySelector(".nav-network-state-dot") !== null,
      header: box(header),
      home: box(home),
      info: box(info),
      settings: box(settings),
      refresh: box(refresh),
      network: box(network),
      meter: meterBox,
      icon: icon ? box(icon) : null,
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

  // Sample tape transform again after 180 ms to verify smooth GPU leftward glide while active.
  await pause(180);
  const tapeTransformAfter = await evaluate(
    `getComputedStyle(document.querySelector("#nav-network-btn .nav-network-tape")).transform`,
  );

  check(
    "header: left group (#header-home -> #root-details -> #settings-control) precedes right group (#nav-refresh -> #nav-network-btn)",
    headerLayout !== null &&
      headerLayout.domOrder.home >= 0 &&
      headerLayout.domOrder.home < headerLayout.domOrder.info &&
      headerLayout.domOrder.info < headerLayout.domOrder.settings &&
      headerLayout.domOrder.settings < headerLayout.domOrder.refresh &&
      headerLayout.domOrder.refresh < headerLayout.domOrder.network &&
      headerLayout.hasStateDot === false,
    headerLayout?.domOrder,
  );
  check(
    "header: all header controls have non-zero bounding boxes",
    headerLayout !== null &&
      headerLayout.home.width > 0 &&
      headerLayout.home.height > 0 &&
      headerLayout.info.width > 0 &&
      headerLayout.info.height > 0 &&
      headerLayout.settings.width > 0 &&
      headerLayout.settings.height > 0 &&
      headerLayout.refresh.width > 0 &&
      headerLayout.refresh.height > 0 &&
      headerLayout.network.width > 0 &&
      headerLayout.network.height > 0,
    headerLayout,
  );
  check(
    "header: [home][i][gear] sit tightly on the left and [refresh][cloud] sit tightly on the right (<= 4 px intra-group gap, >= 8 px between groups, zero overlap)",
    headerLayout !== null &&
      headerLayout.home.right <= headerLayout.info.left + TOLERANCE_PX &&
      headerLayout.info.left - headerLayout.home.right <= 4 + TOLERANCE_PX &&
      headerLayout.info.right <= headerLayout.settings.left + TOLERANCE_PX &&
      headerLayout.settings.left - headerLayout.info.right <= 4 + TOLERANCE_PX &&
      headerLayout.settings.right + 8 - TOLERANCE_PX <= headerLayout.refresh.left &&
      headerLayout.refresh.right <= headerLayout.network.left + TOLERANCE_PX &&
      headerLayout.network.left - headerLayout.refresh.right <= 4 + TOLERANCE_PX &&
      headerLayout.network.top >= headerLayout.header.top - TOLERANCE_PX &&
      headerLayout.network.bottom <= headerLayout.header.bottom + TOLERANCE_PX &&
      headerLayout.network.right <= headerLayout.header.right + TOLERANCE_PX,
    {
      home: headerLayout?.home,
      info: headerLayout?.info,
      settings: headerLayout?.settings,
      refresh: headerLayout?.refresh,
      network: headerLayout?.network,
      gapHomeToInfo: headerLayout
        ? Math.round((headerLayout.info.left - headerLayout.home.right) * 10) / 10
        : null,
      gapInfoToSettings: headerLayout
        ? Math.round((headerLayout.settings.left - headerLayout.info.right) * 10) / 10
        : null,
      gapSettingsToRefresh: headerLayout
        ? Math.round((headerLayout.refresh.left - headerLayout.settings.right) * 10) / 10
        : null,
      gapRefreshToNet: headerLayout
        ? Math.round((headerLayout.network.left - headerLayout.refresh.right) * 10) / 10
        : null,
    },
  );
  check(
    "MenuMeters header thumbnail: 12 complete history bars left of Cloud icon (no live slot, no divider, zero height transitions)",
    headerLayout !== null &&
      headerLayout.meter !== null &&
      headerLayout.icon !== null &&
      headerLayout.viewport !== null &&
      headerLayout.hasDivider === false &&
      headerLayout.hasLiveSlot === false &&
      headerLayout.hasLiveBar === false &&
      headerLayout.meter.right <= headerLayout.icon.left + TOLERANCE_PX &&
      headerLayout.viewportOverflow === "hidden" &&
      headerLayout.historyCount === 12 &&
      headerLayout.historyTransitionDuration === "0s" &&
      headerLayout.bars.every(
        (bar) =>
          bar.box.width > 0 &&
          bar.box.height >= 1 - TOLERANCE_PX &&
          bar.segCount === 3 &&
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
    "MenuMeters: live local traffic activates at least one bar and glides tape smoothly via GPU transform",
    Boolean(headerLayout?.bars.some((bar) => bar.kind !== "idle" && bar.level > 0)) &&
      headerLayout.tapeTransformBefore !== tapeTransformAfter &&
      tapeTransformAfter.startsWith("matrix("),
    {
      before: headerLayout?.tapeTransformBefore,
      after: tapeTransformAfter,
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
    "header (180 px min sidebar): #header-root-kind stays inside #header-home with zero overlap onto #root-details",
    Math.abs(minSidebarGeometry.paneWidth - 180) <= 2 &&
      minSidebarGeometry.home.width > 0 &&
      minSidebarGeometry.kind.width > 0 &&
      minSidebarGeometry.kind.left >= minSidebarGeometry.home.left - TOLERANCE_PX &&
      minSidebarGeometry.kind.right <= minSidebarGeometry.home.right + TOLERANCE_PX &&
      minSidebarGeometry.home.right <= minSidebarGeometry.info.left + TOLERANCE_PX &&
      minSidebarGeometry.kind.right <= minSidebarGeometry.info.left + TOLERANCE_PX &&
      minSidebarGeometry.home.left >= minSidebarGeometry.header.left - TOLERANCE_PX &&
      minSidebarGeometry.network.right <= minSidebarGeometry.header.right + TOLERANCE_PX,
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
    const btn = document.getElementById("settings-btn");
    const menu = document.getElementById("settings-menu");
    const prevName = nameEl.textContent;
    const prevVer = verEl.textContent;
    nameEl.textContent = "organization-very-long-repository-name-for-wide-sidebar-test";
    verEl.textContent = "metab 0.19.0";
    btn.click();
    const btnRect = btn.getBoundingClientRect();
    const menuRect = menu.getBoundingClientRect();
    const out = {
      viewportWidth: window.innerWidth,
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

  await evaluate(`document.getElementById("nav-network-btn").click()`);
  await waitFor(`(() => {
    const panel = document.getElementById("network-status-panel");
    const summary = panel?.querySelector(".network-status-event-log .event-log-summary");
    const loading = panel?.querySelector(".network-status-event-log .loading-progress");
    return Boolean(panel && !panel.hidden && summary && !loading);
  })()`);
  await frames();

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
    const badge = panel.querySelector(".network-status-badge");
    const offlineBtn = panel.querySelector(".network-status-offline-host button");
    const checkBtn = panel.querySelector(".network-status-check");
    const fullBtn = panel.querySelector(".network-status-full-btn");
    const firstTabId = panel.querySelector(".network-status-nav .tab-btn")?.dataset.healthTab ?? "";
    const meterRow = panel.querySelector(".network-status-meter-row");
    const wideMeter = panel.querySelector(".network-status-meter-wide");
    const wideViewport = wideMeter.querySelector(".nav-network-tape-viewport");
    const wideHistoryBar = wideMeter.querySelector(".nav-network-tape .nav-network-bar");
    const wideLiveSlot = wideMeter.querySelector(".nav-network-bar-live-slot");
    const wideLiveBar = wideMeter.querySelector(".nav-network-bar-live");
    const legend = panel.querySelector(".network-status-meter-legend");
    const inflight = panel.querySelector(".network-status-inflight");
    const totals = panel.querySelector(".network-status-meter-totals");
    const localSwatch = legend?.querySelector(".network-status-swatch-local");
    const bRect = badge.getBoundingClientRect();
    const oRect = offlineBtn.getBoundingClientRect();
    const mRect = meterRow.getBoundingClientRect();
    const wmRect = wideMeter.getBoundingClientRect();
    const wvRect = wideViewport.getBoundingClientRect();
    const wlRect = wideLiveSlot.getBoundingClientRect();
    const iRect = inflight.getBoundingClientRect();
    const liveSlotCs = getComputedStyle(wideLiveSlot);

    // Measure fixed width across Idle, Refreshing, and N active labels (0 px shift).
    const origInflightText = inflight.textContent;
    const widths = {};
    for (const sample of ["Idle", "Refreshing", "3 active"]) {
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
      btRect && bdRect && buRect && btRect.right <= bdRect.left + 1 && bdRect.right <= buRect.left + 1,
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
      offlineBesideBadge: oRect.left >= bRect.right - 1,
      hasCheckBtn: checkBtn !== null,
      firstTabId,
      fullBtnRadius: parseFloat(getComputedStyle(fullBtn).borderTopLeftRadius) || 0,
      wideSpansFullRow: Math.abs(wmRect.width - mRect.width) <= 1,
      wideHasDivider: wideMeter.querySelector(".nav-network-meter-divider") !== null,
      liveSlotUnboxed:
        liveSlotCs.borderTopWidth === "0px" &&
        (liveSlotCs.backgroundColor === "rgba(0, 0, 0, 0)" ||
          liveSlotCs.backgroundColor === "transparent"),
      liveGapPx: Math.round((wlRect.left - wvRect.right) * 10) / 10,
      historyBarWidth: Math.round(wideHistoryBar.getBoundingClientRect().width * 10) / 10,
      liveBarWidth: Math.round(wideLiveBar.getBoundingClientRect().width * 10) / 10,
      inflightBelowMeterRow: iRect.top >= mRect.bottom - 1,
      inflightWidths: widths,
      bwWidths,
      totalsLeftOfSpeed,
      footerClean,
      legendVisible: Boolean(legend && legend.getBoundingClientRect().height > 0),
      legendSwatchCount: legend?.querySelectorAll(".network-status-legend-item").length ?? 0,
      legendSummary: totals?.querySelector(".network-status-legend-summary")?.textContent?.trim() ?? "",
      bwDown: bwDownEl?.textContent?.trim() ?? "",
      bwUp: bwUpEl?.textContent?.trim() ?? "",
      bwTotals: bwTotalsEl
        ? Array.from(bwTotalsEl.children, (el) => el.textContent?.trim() ?? "").join(" ")
        : "",
      onlineSwatchColor: localSwatch ? getComputedStyle(localSwatch).backgroundColor : "",
      wideLiveTip: wideLiveBar?.dataset.tipText ?? "",
      panelHeight: Math.round(panel.getBoundingClientRect().height * 10) / 10,
      viewportHeight: window.innerHeight,
    };
  })()`);
  check(
    "popover header: paired status + Work offline (no Check now), Timeline first, 5s bars / 2m totals left + 10s speed right (fixed width), minimal footer, nearly full height",
    popoverHeaderVisuals.badgeHasCloud &&
      !popoverHeaderVisuals.badgeHasDot &&
      popoverHeaderVisuals.offlineBesideBadge &&
      !popoverHeaderVisuals.hasCheckBtn &&
      popoverHeaderVisuals.firstTabId === "timeline" &&
      popoverHeaderVisuals.fullBtnRadius >= 99 &&
      popoverHeaderVisuals.wideSpansFullRow &&
      !popoverHeaderVisuals.wideHasDivider &&
      popoverHeaderVisuals.liveSlotUnboxed &&
      popoverHeaderVisuals.liveGapPx >= 5 &&
      Math.abs(popoverHeaderVisuals.historyBarWidth - popoverHeaderVisuals.liveBarWidth) <= 1.2 &&
      popoverHeaderVisuals.inflightBelowMeterRow &&
      Math.abs(
        popoverHeaderVisuals.inflightWidths.Idle - popoverHeaderVisuals.inflightWidths.Refreshing,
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
      popoverHeaderVisuals.legendSwatchCount === 3 &&
      popoverHeaderVisuals.legendSummary.startsWith("2m:") &&
      popoverHeaderVisuals.bwDown.startsWith("↓ ") &&
      popoverHeaderVisuals.bwDown.endsWith("/s") &&
      popoverHeaderVisuals.bwUp.startsWith("↑ ") &&
      popoverHeaderVisuals.bwUp.endsWith("/s") &&
      popoverHeaderVisuals.bwTotals.startsWith("2m ↓ ") &&
      popoverHeaderVisuals.wideLiveTip.startsWith("Now (live 5s):") &&
      popoverHeaderVisuals.panelHeight >= popoverHeaderVisuals.viewportHeight - 100,
    popoverHeaderVisuals,
  );

  // On a local Git checkout with no remote, "Network only" (default) must NOT leak local
  // git CLI subprocesses into Timeline, and live Timeline must default to "Newest first".
  const networkOnlyTimeline = await evaluate(`(() => {
    const names = Array.from(
      document.querySelectorAll("#network-status-panel .network-status-event-log .event-log-row-name"),
      (el) => el.textContent?.trim() ?? "",
    );
    const newestChip = document.querySelector(
      '#network-status-panel .event-log-filters [data-chip-key="event-log-order"][data-chip-value="newest"]',
    );
    return {
      leakedGitNames: names.filter((n) => n.startsWith("git ")),
      newestChecked: newestChip?.getAttribute("aria-checked") === "true",
    };
  })()`);
  check(
    "live Timeline under Network only excludes local git CLI rows and defaults to Newest first",
    networkOnlyTimeline.leakedGitNames.length === 0 && networkOnlyTimeline.newestChecked,
    networkOnlyTimeline,
  );

  // Switch live scope to "All activity" so Timeline renders recorded local request and git spans,
  // and verify internal scrolling in a short viewport without clipping header or footer.
  const clickedAll = await evaluate(`(() => {
    const allBtn = document.querySelector(
      '#network-status-panel .event-log-live-bar [data-chip-value="all"]'
    );
    if (!allBtn) return false;
    allBtn.click();
    return true;
  })()`);
  check("live scope bar has an All activity chip and switches cleanly", clickedAll === true);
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
  step("scenario-2-minibrowser-tabs");

  // Toggle "Work offline" inside the popover on the Git repo -> POST /api/source/connectivity,
  // GET /api/health flips to manual_offline, #nav-network-btn[data-health] becomes offline.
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
    return btn?.dataset.health === "offline" && badge?.textContent?.trim() === "Working offline";
  })()`);
  const healthManualOffline = await evaluate(
    `(async () => (await fetch("/api/health", { cache: "no-store" })).json())()`,
  );
  const connPostsOffline = networkLog.filter(
    (entry) => entry.method === "POST" && entry.url.includes("/api/source/connectivity"),
  );
  check(
    "Work offline toggle ON: posts /api/source/connectivity, /api/health -> manual_offline, button -> offline",
    connPostsOffline.length > connPostsBefore &&
      connPostsOffline.at(-1)?.status === 200 &&
      Boolean(connPostsOffline.at(-1)?.postData?.includes('"manual_offline":true')) &&
      healthManualOffline.level === "manual_offline" &&
      healthManualOffline.connectivity?.manual_offline === true &&
      healthManualOffline.mode === "checkout",
    { lastPost: connPostsOffline.at(-1), health: healthManualOffline },
  );

  const offlineVisualShift = await evaluate(`(() => {
    const { paint } = ${PAINT_HELPER};
    const rgb = (c) => paint([[c, 1]]).slice(0, 3).join(",");
    const panel = document.getElementById("network-status-panel");
    const btn = document.getElementById("nav-network-btn");
    const legend = panel.querySelector(".network-status-meter-legend");
    const totals = panel.querySelector(".network-status-meter-totals");
    const localSwatch = legend.querySelector(".network-status-swatch-local");
    const apiItem = legend.querySelector('[data-legend="upstream"]');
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
      apiLabel: apiItem?.textContent?.trim(),
      summary: totals.querySelector(".network-status-legend-summary")?.textContent?.trim(),
      offlineSwatchColor: getComputedStyle(localSwatch).backgroundColor,
      togglePressed: toggle?.getAttribute("aria-pressed"),
      toggleColorRgb: toggleCs ? rgb(toggleCs.color) : "",
      linkRgb: rgb(rootCs.getPropertyValue("--link").trim()),
      toggleBgRgb: toggleCs ? rgb(toggleCs.backgroundColor) : "",
      highlightRgb: rgb(rootCs.getPropertyValue("--highlight-bg").trim()),
    };
  })()`);
  check(
    "Work offline toggle ON: shifts meter & legend to warm amber offline palette, shows Local only + Remote API (paused) + slashed Cloud icon + blue active chip",
    offlineVisualShift.buttonManualOffline === "true" &&
      offlineVisualShift.slashVisible &&
      offlineVisualShift.headerMeterOffline === "true" &&
      offlineVisualShift.wideMeterOffline === "true" &&
      offlineVisualShift.legendOffline === "true" &&
      offlineVisualShift.apiPaused === "true" &&
      offlineVisualShift.apiLabel === "Remote API (paused)" &&
      offlineVisualShift.summary.startsWith("Local only · 2m:") &&
      offlineVisualShift.offlineSwatchColor !== popoverHeaderVisuals.onlineSwatchColor &&
      offlineVisualShift.togglePressed === "true" &&
      offlineVisualShift.toggleColorRgb === offlineVisualShift.linkRgb &&
      offlineVisualShift.toggleBgRgb === offlineVisualShift.highlightRgb,
    { onlineSwatch: popoverHeaderVisuals.onlineSwatchColor, offlineVisualShift },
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
  await waitFor(`document.querySelectorAll("#tab-files .tree-item").length > 0`);

  const readUiPreserved = `(() => ({
    filesCount: document.querySelectorAll("#tab-files .tree-item").length,
    gitCount: document.querySelectorAll("#tab-git .git-graph-row").length,
    previewText: (document.querySelector(".md-body")?.textContent ?? "").includes("Connectivity Demo"),
    healthAttr: document.getElementById("nav-network-btn")?.dataset.health ?? null,
    sseState: window.__mbSseState ?? null,
    navigatorOnLine: navigator.onLine,
  }))()`;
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
