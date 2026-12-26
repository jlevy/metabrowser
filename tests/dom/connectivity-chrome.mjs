// Headless Chrome E2E matrix for connectivity, MenuMeters, and Cloud Status popover:
//   Scenario 1: Header Cloud Status control geometry & ordering (#nav-refresh ->
//               #nav-network-btn -> #settings-control), 12 MenuMeters micro-bars,
//               pointer-only tooltip stability (mouseenter vs keyboard focus), and
//               Light/Dark computed contrast & non-color shapes for .nav-network-state-dot.
//   Scenario 2: Narrow sidebar clamping (210 px), body-portaled #network-status-panel,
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

  // Trigger one real local API fetch + poll so the MenuMeters activity ring has non-idle data.
  await evaluate(`(async () => {
    await fetch("/api/identity", { headers: { accept: "application/json" } });
    await window.MetabrowserNetworkStatus.monitor.pollNow();
  })()`);
  await frames();

  const headerLayout = await evaluate(`(() => {
    const header = document.querySelector(".app-header");
    const refresh = document.getElementById("nav-refresh");
    const network = document.getElementById("nav-network-btn");
    const settings = document.getElementById("settings-control");
    if (!header || !refresh || !network || !settings) {
      return null;
    }
    const order = [...header.children].map((el) => el.id || el.className);
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
    };
    const meter = network.querySelector(".nav-network-meter");
    const bars = meter ? [...meter.querySelectorAll(".nav-network-bar")] : [];
    const meterBox = meter ? box(meter) : null;
    return {
      domOrder: {
        refresh: order.indexOf("nav-refresh"),
        network: order.indexOf("nav-network-btn"),
        settings: order.indexOf("settings-control"),
      },
      header: box(header),
      refresh: box(refresh),
      network: box(network),
      settings: box(settings),
      meter: meterBox,
      bars: bars.map((bar) => ({
        box: box(bar),
        kind: bar.dataset.kind || "idle",
        level: parseFloat(bar.style.getPropertyValue("--nav-network-bar-level")) || 0,
      })),
    };
  })()`);

  check(
    "header: #nav-network-btn sits between #nav-refresh and #settings-control in DOM order",
    headerLayout !== null &&
      headerLayout.domOrder.refresh >= 0 &&
      headerLayout.domOrder.refresh < headerLayout.domOrder.network &&
      headerLayout.domOrder.network < headerLayout.domOrder.settings,
    headerLayout?.domOrder,
  );
  check(
    "header: all three controls have non-zero bounding boxes",
    headerLayout !== null &&
      headerLayout.refresh.width > 0 &&
      headerLayout.refresh.height > 0 &&
      headerLayout.network.width > 0 &&
      headerLayout.network.height > 0 &&
      headerLayout.settings.width > 0 &&
      headerLayout.settings.height > 0,
    headerLayout,
  );
  check(
    "header: #nav-refresh, #nav-network-btn, #settings-control are strictly ordered with zero overlap",
    headerLayout !== null &&
      headerLayout.refresh.right <= headerLayout.network.left + TOLERANCE_PX &&
      headerLayout.network.right <= headerLayout.settings.left + TOLERANCE_PX &&
      headerLayout.network.top >= headerLayout.header.top - TOLERANCE_PX &&
      headerLayout.network.bottom <= headerLayout.header.bottom + TOLERANCE_PX,
    {
      refresh: headerLayout?.refresh,
      network: headerLayout?.network,
      settings: headerLayout?.settings,
    },
  );
  check(
    "MenuMeters: 12 .nav-network-bar micro-bars render inside .nav-network-meter",
    headerLayout !== null &&
      headerLayout.meter !== null &&
      headerLayout.meter.width > 0 &&
      headerLayout.meter.height > 0 &&
      headerLayout.bars.length === 12 &&
      headerLayout.bars.every(
        (bar) =>
          bar.box.width > 0 &&
          bar.box.height >= 1 - TOLERANCE_PX &&
          bar.box.left >= headerLayout.meter.left - TOLERANCE_PX &&
          bar.box.right <= headerLayout.meter.right + TOLERANCE_PX &&
          bar.box.top >= headerLayout.meter.top - TOLERANCE_PX &&
          bar.box.bottom <= headerLayout.meter.bottom + TOLERANCE_PX,
      ),
    {
      meter: headerLayout?.meter,
      barCount: headerLayout?.bars?.length,
      sampleBar: headerLayout?.bars?.at(-1),
    },
  );
  check(
    "MenuMeters: live local traffic activates at least one trailing bar",
    Boolean(headerLayout?.bars.some((bar) => bar.kind !== "idle" && bar.level > 0)),
    headerLayout?.bars?.slice(-4),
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

  // Light and Dark theme computed contrast & non-color shapes for .nav-network-state-dot.
  const dotMatrix = await evaluate(`(async () => {
    const { paint, ground, contrast } = ${PAINT_HELPER};
    const root = document.documentElement;
    const btn = document.getElementById("nav-network-btn");
    const dot = btn.querySelector(".nav-network-state-dot");
    const origTheme = root.dataset.theme ?? "";
    const origHealth = btn.dataset.health ?? "online";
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
    const results = {};
    for (const theme of ["light", "dark"]) {
      root.dataset.theme = theme;
      await settleTransitions();
      results[theme] = {};
      for (const state of ["online", "degraded", "offline", "disconnected"]) {
        btn.dataset.health = state;
        await settleTransitions();
        const cs = getComputedStyle(dot);
        const rect = dot.getBoundingClientRect();
        const bgRgba = paint([[cs.backgroundColor, 1]]);
        const borderRgba = paint([[cs.borderTopColor, 1]]);
        const surface = ground(dot);
        const isHollow = state === "offline" || state === "disconnected";
        const inkColor = isHollow ? cs.borderTopColor : cs.backgroundColor;
        results[theme][state] = {
          visible: cs.visibility === "visible" && parseFloat(cs.opacity) > 0,
          width: Math.round(rect.width * 100) / 100,
          height: Math.round(rect.height * 100) / 100,
          surface,
          bgAlpha: bgRgba[3],
          borderAlpha: borderRgba[3],
          borderWidth: parseFloat(cs.borderTopWidth) || 0,
          borderStyle: cs.borderTopStyle,
          borderRadius: cs.borderRadius,
          transform: cs.transform,
          contrast: contrast(inkColor, surface),
        };
      }
    }
    if (origTheme) {
      root.dataset.theme = origTheme;
    } else {
      delete root.dataset.theme;
    }
    btn.dataset.health = origHealth;
    await settleTransitions();
    return results;
  })()`);

  check(
    "themes: light and dark surfaces paint distinct backgrounds behind .nav-network-state-dot",
    dotMatrix.light.online.surface !== dotMatrix.dark.online.surface,
    { light: dotMatrix.light.online.surface, dark: dotMatrix.dark.online.surface },
  );
  for (const theme of ["light", "dark"]) {
    for (const state of ["online", "degraded", "offline", "disconnected"]) {
      const cell = dotMatrix[theme][state];
      const isHollow = state === "offline" || state === "disconnected";
      const shapeOk =
        state === "online"
          ? cell.bgAlpha === 255 && cell.borderRadius !== "0px" && cell.transform === "none"
          : state === "degraded"
            ? cell.bgAlpha === 255 && cell.borderRadius === "0px" && cell.transform !== "none"
            : state === "offline"
              ? cell.bgAlpha === 0 &&
                cell.borderWidth >= 1 &&
                cell.borderStyle === "solid" &&
                cell.borderRadius !== "0px"
              : cell.bgAlpha === 0 &&
                cell.borderWidth >= 1 &&
                cell.borderStyle === "solid" &&
                cell.borderRadius === "0px";
      check(
        `contrast (${theme}, ${state}): .nav-network-state-dot visible, distinct shape, >= ${MIN_GRAPHIC_CONTRAST}:1`,
        cell.visible &&
          cell.width >= 5 &&
          cell.height >= 5 &&
          shapeOk &&
          cell.contrast >= MIN_GRAPHIC_CONTRAST &&
          (isHollow ? cell.borderAlpha === 255 : cell.bgAlpha === 255),
        cell,
      );
    }
  }
  step("scenario-1-contrast");

  // ── Scenario 2: Body-portaled Popover + Narrow Sidebar Clamping + Minibrowser ──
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

  // Switch live scope to "All activity" so Timeline renders recorded local request spans,
  // and verify internal scrolling in a short viewport without clipping header or footer.
  await evaluate(`(() => {
    const allBtn = document.querySelector(
      '#network-status-panel .event-log-live-bar [data-filter-value="all"]'
    );
    allBtn?.click();
  })()`);
  await waitFor(
    `document.querySelectorAll("#network-status-panel .network-status-event-log .event-log-row").length > 0`,
  );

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
      return { stats, alerts, bodyChildren };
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
  await evaluate(`document.querySelector("#network-status-panel .network-status-check")?.focus()`);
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
