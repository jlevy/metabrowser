// Real Chrome navigation, visual-stability, and flicker probe for Pulse, Activity, and Contributors.
//
// Usage: node explorations/performance-loop/pulse-activity-probe.mjs <profileDir> <planJsonOrAtFile>
//
// Measurement-only CDP driver (zero external dependencies; reuses Connection/sleep from pr-cdp.mjs).
// Passively observes fetch timings/payloads, Element.prototype.replaceChildren loading recreations,
// LayoutShift entries, MutationObserver loading events, rAF height/visibility timelines, and CDP
// Network 304 / wire-byte accounting across Overview, Activity (Y), Pulse (L), and Contributors (C).

import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { Connection, sleep } from "./pr-cdp.mjs";

const CHROME_CANDIDATES = [
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/Applications/Chromium.app/Contents/MacOS/Chromium",
  "/usr/bin/google-chrome",
  "/usr/bin/google-chrome-stable",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
];

const CHROME_NAMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"];

/**
 * Resolve a Chrome or Chromium binary on macOS or Linux without relying on a single hardcoded path.
 * @param {string | undefined} requested
 * @returns {string}
 */
function resolveChromeExecutable(requested) {
  const candidates = [];
  if (requested) {
    candidates.push(requested);
  }
  if (process.env.CHROME_BIN) {
    candidates.push(process.env.CHROME_BIN);
  }
  candidates.push(...CHROME_CANDIDATES);
  for (const candidate of candidates) {
    if (candidate && fs.existsSync(candidate)) {
      return path.resolve(candidate);
    }
  }
  const pathEntries = (process.env.PATH || "").split(path.delimiter).filter(Boolean);
  for (const name of CHROME_NAMES) {
    for (const dir of pathEntries) {
      const candidate = path.join(dir, name);
      if (fs.existsSync(candidate)) {
        return path.resolve(candidate);
      }
    }
  }
  throw new Error("Chrome or Chromium was not found; set CHROME_BIN or pass chrome in the plan");
}

/** @type {(() => Promise<void>) | null} */
let activeChromeCleanup = null;
/** @type {Promise<void> | null} */
let signalShutdownPromise = null;

/**
 * Install SIGINT/SIGTERM handlers that cleanly close Chrome and delete its ephemeral profile.
 * @returns {() => void}
 */
function installSignalHandlers() {
  /** @param {NodeJS.Signals} sig */
  const onSignal = (sig) => {
    const exitCode = sig === "SIGINT" ? 130 : 143;
    if (!signalShutdownPromise) {
      signalShutdownPromise = (async () => {
        try {
          if (activeChromeCleanup) {
            await activeChromeCleanup();
          }
        } catch {}
      })();
    }
    void signalShutdownPromise.finally(() => {
      process.exit(exitCode);
    });
  };
  process.on("SIGINT", onSignal);
  process.on("SIGTERM", onSignal);
  return () => {
    process.off("SIGINT", onSignal);
    process.off("SIGTERM", onSignal);
  };
}

/**
 * @param {import("node:child_process").ChildProcess} chrome
 * @param {Connection | null} conn
 * @param {string} profileDir
 */
async function stopChrome(chrome, conn, profileDir) {
  try {
    if (conn) {
      try {
        await conn.send("Browser.close", {}, undefined, 1500);
      } catch {}
      conn.close();
    }
  } catch {}
  if (chrome.exitCode === null && chrome.signalCode === null) {
    try {
      chrome.kill("SIGTERM");
    } catch {}
    const deadline = Date.now() + 1500;
    while (chrome.exitCode === null && chrome.signalCode === null && Date.now() < deadline) {
      await sleep(50);
    }
    if (chrome.exitCode === null && chrome.signalCode === null) {
      try {
        chrome.kill("SIGKILL");
      } catch {}
      await sleep(100);
    }
  }
  for (let attempt = 0; attempt < 5; attempt += 1) {
    try {
      fs.rmSync(profileDir, { recursive: true, force: true });
      break;
    } catch {
      await sleep(150);
    }
  }
}

/**
 * Launch an isolated Chrome instance with CDP Network/Runtime/Page listeners attached.
 * @param {{
 *   profileDir: string,
 *   chromeBin?: string,
 *   headed?: boolean,
 *   width?: number,
 *   height?: number,
 *   endpointTimeoutMs?: number,
 * }} options
 */
async function launchChrome({
  profileDir,
  chromeBin,
  headed = false,
  width = 1440,
  height = 900,
  endpointTimeoutMs = 30000,
}) {
  const executable = resolveChromeExecutable(chromeBin);
  fs.rmSync(profileDir, { recursive: true, force: true });
  fs.mkdirSync(profileDir, { recursive: true });
  const args = [
    ...(headed ? [] : ["--headless=new"]),
    "--remote-debugging-port=0",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-background-networking",
    "--disable-renderer-backgrounding",
    "--disable-background-timer-throttling",
    "--disable-backgrounding-occluded-windows",
    "--disable-features=Translate,MediaRouter",
    "--force-device-scale-factor=1",
    `--window-size=${width},${height + (headed ? 140 : 0)}`,
    `--user-data-dir=${profileDir}`,
    "about:blank",
  ];

  const chrome = spawn(executable, args, { stdio: ["ignore", "ignore", "pipe"] });
  /** @type {Error | null} */
  let launchError = null;
  chrome.once("error", (error) => {
    launchError = error;
  });
  chrome.stderr?.on("data", () => {});

  /** @type {Connection | null} */
  let conn = null;
  /** @type {Promise<void> | null} */
  let closePromise = null;
  const close = () => {
    if (!closePromise) {
      closePromise = (async () => {
        try {
          await stopChrome(chrome, conn, profileDir);
        } finally {
          if (activeChromeCleanup === close) {
            activeChromeCleanup = null;
          }
        }
      })();
    }
    return closePromise;
  };
  activeChromeCleanup = close;

  try {
    /** @type {string | null} */
    let wsUrl = null;
    const portFile = path.join(profileDir, "DevToolsActivePort");
    const deadline = Date.now() + endpointTimeoutMs;
    while (!wsUrl && Date.now() < deadline) {
      if (launchError !== null) {
        throw new Error(`Chrome could not start (${executable})`, { cause: launchError });
      }
      if (chrome.exitCode !== null || chrome.signalCode !== null) {
        throw new Error(`Chrome exited during launch (${chrome.exitCode ?? chrome.signalCode})`);
      }
      if (fs.existsSync(portFile)) {
        const [port, wsPath] = fs.readFileSync(portFile, "utf8").trim().split("\n");
        if (port && wsPath) {
          wsUrl = `ws://127.0.0.1:${port}${wsPath}`;
        }
      }
      if (!wsUrl) {
        await sleep(100);
      }
    }
    if (!wsUrl) {
      throw new Error(
        `Chrome did not publish a DevTools endpoint within ${endpointTimeoutMs / 1000} s`,
      );
    }

    conn = new Connection(wsUrl);
    await conn.open();
    const version = await conn.send("Browser.getVersion", {}, undefined, 10000);
    const page = await conn.newPage("about:blank");

    /** @type {Array<{
     *   id: string,
     *   url: string,
     *   method: string,
     *   status: number | null,
     *   fromDiskCache: boolean,
     *   encodedDataLength: number,
     * }>} */
    const networkEntries = [];
    /** @type {Map<string, (typeof networkEntries)[number]>} */
    const byRequestId = new Map();
    /** @type {Array<{ text: string, url: string, line?: number }>} */
    const exceptions = [];
    /** @type {Array<{ text: string }>} */
    const consoleErrors = [];

    page.on("Network.requestWillBeSent", (params) => {
      const entry = {
        id: String(params.requestId),
        url: String(params.request?.url || ""),
        method: String(params.request?.method || "GET").toUpperCase(),
        status: null,
        fromDiskCache: false,
        encodedDataLength: 0,
      };
      byRequestId.set(entry.id, entry);
      networkEntries.push(entry);
    });
    page.on("Network.responseReceived", (params) => {
      const entry = byRequestId.get(String(params.requestId));
      if (!entry) {
        return;
      }
      entry.status = typeof params.response?.status === "number" ? params.response.status : null;
      entry.fromDiskCache = Boolean(params.response?.fromDiskCache);
      if (typeof params.response?.encodedDataLength === "number") {
        entry.encodedDataLength = Math.max(
          entry.encodedDataLength,
          params.response.encodedDataLength,
        );
      }
    });
    page.on("Network.loadingFinished", (params) => {
      const entry = byRequestId.get(String(params.requestId));
      if (!entry) {
        return;
      }
      if (typeof params.encodedDataLength === "number") {
        entry.encodedDataLength = Math.max(entry.encodedDataLength, params.encodedDataLength);
      }
    });
    page.on("Runtime.exceptionThrown", (params) => {
      const details = params.exceptionDetails || {};
      exceptions.push({
        text: String(details.exception?.description || details.text || "exception").slice(0, 400),
        url: String(details.url || ""),
        line: typeof details.lineNumber === "number" ? details.lineNumber : undefined,
      });
    });
    page.on("Runtime.consoleAPICalled", (params) => {
      if (params.type !== "error") {
        return;
      }
      const text = (params.args || [])
        .map((arg) => arg.value ?? arg.description ?? "")
        .join(" ")
        .slice(0, 300);
      consoleErrors.push({ text });
    });

    await page.send("Page.enable");
    await page.send("Runtime.enable");
    await page.send("Network.enable");
    await page.send("Emulation.setDeviceMetricsOverride", {
      width,
      height,
      deviceScaleFactor: 1,
      mobile: false,
    });

    return {
      conn,
      page,
      version,
      executable,
      networkEntries,
      exceptions,
      consoleErrors,
      close,
    };
  } catch (error) {
    await close();
    throw error;
  }
}

/**
 * Passive in-page observer injected before any document script runs.
 * Serialized verbatim into Page.addScriptToEvaluateOnNewDocument.
 */
const PROBE_SCRIPT = `(() => {
  if (window.__pulseBenchProbe) {
    return;
  }
  const LOADING_SEL = [
    ".mb-delayed-loading",
    ".mb-loading-block",
    ".recent-loading",
    ".mb-object-row-skeleton",
    ".folder-overview-loading",
    ".folder-activity-loading",
    ".folder-pulse-loading",
    ".folder-contributors-loading",
    ".repo-pulse-loading",
    ".repo-recent-activity-loading",
    ".mb-refreshing",
    ".tally-pending"
  ].join(", ");

  const SLOT_CLASSES = new Set([
    "folder-activity-content",
    "folder-activity-state-slot",
    "folder-activity-feed-list-host",
    "folder-pulse-content",
    "folder-pulse-state-slot",
    "folder-contributors-layout",
    "folder-contributors-state-slot",
    "repo-recent-activity-status",
    "repo-recent-activity-list",
    "repo-pulse-history",
    "repo-pulse-digest",
    "folder-overview-panel"
  ]);

  let nextNodeId = 1;
  const nodeIds = new WeakMap();
  const nodeCreatedAt = new WeakMap();
  const now1 = () => Math.round(performance.now() * 10) / 10;
  const idOf = (node) => {
    let id = nodeIds.get(node);
    if (!id) {
      id = nextNodeId++;
      nodeIds.set(node, id);
      nodeCreatedAt.set(node, now1());
    }
    return id;
  };
  const clsOf = (el) => (el && typeof el.className === "string" ? el.className.trim() : "");
  const hostTag = (el) => {
    if (!el || !el.parentElement) {
      return "";
    }
    const p = el.parentElement;
    const tag = (p.tagName || "").toLowerCase();
    const cls = clsOf(p);
    return tag + (cls ? "." + cls.split(/\\s+/).slice(0, 2).join(".") : "");
  };

  const state = {
    marks: [],
    domClicks: [],
    fetches: [],
    loadingEvents: [],
    replaceEvents: [],
    slotVisibilityEvents: [],
    heightTimeline: [],
    layoutShifts: [],
    visibleLoadingFrames: [],
  };

  document.addEventListener("click", (ev) => {
    const target = ev.target;
    const btn = target && target.closest ? target.closest(".tab-btn") : null;
    if (btn) {
      state.domClicks.push({ t: now1(), tab: btn.getAttribute("data-tab") });
    }
  }, true);

  // 1. Passive fetch wrapper capturing exact API response timings without blocking on JSON parse
  const pendingSummaryParses = new Set();
  const origFetch = window.fetch.bind(window);
  window.fetch = async function patchedFetch(input, init) {
    const url = typeof input === "string" ? input : (input && input.url) || String(input);
    const method = (init && init.method) || (input && input.method) || "GET";
    const startMs = now1();
    const rec = {
      url,
      method: method.toUpperCase(),
      startMs,
      endMs: null,
      durationMs: null,
      status: null,
      summary: null,
      error: null,
    };
    state.fetches.push(rec);
    try {
      const resp = await origFetch(input, init);
      rec.status = resp.status;
      rec.endMs = now1();
      rec.durationMs = Math.round((rec.endMs - rec.startMs) * 10) / 10;
      const ct = resp.headers.get("content-type") || "";
      if (ct.includes("application/json")) {
        try {
          const cloned = resp.clone();
          const parseJob = cloned
            .json()
            .then((data) => {
              if (data && typeof data === "object") {
                const s = {};
                if (data.progress && typeof data.progress === "object") {
                  s.progress = data.progress.state;
                  s.scanned = data.progress.commits_scanned;
                }
                if (typeof data.state === "string") s.state = data.state;
                if (typeof data.freshness === "string") s.freshness = data.freshness;
                if (typeof data.refreshing === "boolean") s.refreshing = data.refreshing;
                if (typeof data.refresh === "string") s.refresh = data.refresh;
                if (typeof data.available === "boolean") s.available = data.available;
                if (typeof data.reason === "string") s.reason = data.reason;
                if (typeof data.revision === "string") s.rev = data.revision.slice(0, 12);
                if (Array.isArray(data.rows)) s.rows = data.rows.length;
                if (Array.isArray(data.refs)) s.refs = data.refs.length;
                if (Array.isArray(data.sources)) {
                  s.sources = data.sources.map((x) => x.id + ":" + x.state);
                }
                if (data.churn && typeof data.churn === "object") s.churn = data.churn.state;
                for (const nested of ["repo_metadata", "activity", "releases", "contributors"]) {
                  if (data[nested] && typeof data[nested] === "object") {
                    s[nested + "_state"] = data[nested].state;
                    s[nested + "_refreshing"] = data[nested].refreshing;
                  }
                }
                rec.summary = s;
              }
            })
            .catch(() => {})
            .finally(() => {
              pendingSummaryParses.delete(parseJob);
            });
          pendingSummaryParses.add(parseJob);
        } catch {}
      }
      return resp;
    } catch (err) {
      rec.endMs = now1();
      rec.durationMs = Math.round((rec.endMs - rec.startMs) * 10) / 10;
      rec.error = err && err.name ? err.name : String(err);
      throw err;
    }
  };

  // 2. Passive replaceChildren observer detecting loading-node destructions & recreations
  const origReplaceChildren = Element.prototype.replaceChildren;
  Element.prototype.replaceChildren = function patchedReplaceChildren(...nodes) {
    try {
      const cls = clsOf(this);
      const tracked =
        cls.includes("state-slot") ||
        cls.includes("feed-list-host") ||
        cls.includes("mb-object-list") ||
        cls.includes("repo-pulse-history") ||
        cls.includes("repo-recent-activity-status") ||
        cls.includes("folder-activity") ||
        cls.includes("folder-pulse") ||
        cls.includes("folder-contributors");
      if (tracked && this.isConnected) {
        const oldClasses = Array.from(this.children).slice(0, 4).map((c) => clsOf(c));
        const oldLoadingIds = Array.from(
          this.querySelectorAll ? this.querySelectorAll(LOADING_SEL) : [],
        ).map((el) => idOf(el));
        const res = origReplaceChildren.apply(this, nodes);
        const newClasses = Array.from(this.children).slice(0, 4).map((c) => clsOf(c));
        const newLoadingIds = Array.from(
          this.querySelectorAll ? this.querySelectorAll(LOADING_SEL) : [],
        ).map((el) => idOf(el));
        state.replaceEvents.push({
          t: now1(),
          target: cls.split(/\\s+/).slice(0, 3).join("."),
          oldCount: oldClasses.length,
          newCount: newClasses.length,
          oldClasses,
          newClasses,
          oldLoadingIds,
          newLoadingIds,
          recreatedLoading:
            oldLoadingIds.length > 0 &&
            newLoadingIds.length > 0 &&
            oldLoadingIds[0] !== newLoadingIds[0],
        });
        return res;
      }
    } catch {}
    return origReplaceChildren.apply(this, nodes);
  };

  // 3. LayoutShift observer (buffered, non-input shifts only)
  try {
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (!entry.hadRecentInput && entry.value > 0) {
          state.layoutShifts.push({
            t: Math.round(entry.startTime * 10) / 10,
            value: Math.round(entry.value * 100000) / 100000,
            sources: (entry.sources || []).slice(0, 4).map((s) => {
              const n = s.node;
              if (!n || n.nodeType !== 1) {
                return "";
              }
              return (
                n.tagName.toLowerCase() +
                "." +
                clsOf(n).split(/\\s+/).slice(0, 2).join(".")
              );
            }),
          });
        }
      }
    }).observe({ type: "layout-shift", buffered: true });
  } catch {}

  // 4. MutationObserver for loading placeholders & tracked slot visibility flips
  const collectLoading = (node) => {
    const out = [];
    if (!node || node.nodeType !== 1) {
      return out;
    }
    if (node.matches && node.matches(LOADING_SEL)) {
      out.push(node);
    }
    if (node.querySelectorAll) {
      for (const el of node.querySelectorAll(LOADING_SEL)) {
        out.push(el);
      }
    }
    return out;
  };

  const mo = new MutationObserver((mutations) => {
    const t = now1();
    for (const m of mutations) {
      if (m.type === "childList") {
        for (const n of m.addedNodes) {
          for (const el of collectLoading(n)) {
            state.loadingEvents.push({
              ev: "add",
              t,
              id: idOf(el),
              cls: clsOf(el),
              aria: el.getAttribute("aria-label") || "",
              host: hostTag(el),
            });
          }
        }
        for (const n of m.removedNodes) {
          for (const el of collectLoading(n)) {
            const born = nodeCreatedAt.get(el) || t;
            state.loadingEvents.push({
              ev: "remove",
              t,
              id: idOf(el),
              cls: clsOf(el),
              aria: el.getAttribute("aria-label") || "",
              aliveMs: Math.round((t - born) * 10) / 10,
            });
          }
        }
      } else if (m.type === "attributes" && m.target && m.target.nodeType === 1) {
        const el = m.target;
        if (m.attributeName === "hidden") {
          const clsList = clsOf(el).split(/\\s+/);
          if (clsList.some((c) => SLOT_CLASSES.has(c))) {
            state.slotVisibilityEvents.push({
              t,
              cls: clsList.slice(0, 3).join("."),
              hidden: el.hidden === true,
            });
          }
        }
      }
    }
  });

  const startObservers = () => {
    mo.observe(document.documentElement, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["hidden", "data-active-view"],
    });
  };
  if (document.documentElement) {
    startObservers();
  } else {
    document.addEventListener("DOMContentLoaded", startObservers, { once: true });
  }

  // 5. rAF height, row-count, README-top, and visible-loading sampler
  let lastHeightSig = "";
  let lastVisibleLoadingSig = "";
  let lastSampleT = 0;

  function sampleFrame() {
    const t = now1();
    const pane = document.getElementById("preview-pane");
    const activeEl = pane ? pane.querySelector(':scope > [data-active-view="true"]') : null;
    const activeTab = activeEl ? activeEl.getAttribute("data-tab-content") : null;

    const h = (sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      return Math.round(el.getBoundingClientRect().height);
    };
    const sh = (sel) => {
      const el = document.querySelector(sel);
      return el ? Math.round(el.scrollHeight) : null;
    };
    const topOf = (sel) => {
      const el = document.querySelector(sel);
      return el ? Math.round(el.getBoundingClientRect().top * 10) / 10 : null;
    };

    const snap = {
      t,
      tab: activeTab,
      paneSH: sh("#preview-pane"),
      actH: h('[data-tab-content="activity"]'),
      actRows: document.querySelectorAll('[data-tab-content="activity"] .mb-object-item').length,
      actSkels: document.querySelectorAll(
        '[data-tab-content="activity"] .mb-object-row-skeleton',
      ).length,
      actSlotVis: Boolean(
        document.querySelector(
          '[data-tab-content="activity"] .folder-activity-state-slot:not([hidden])',
        ),
      ),
      pulseH: h('[data-tab-content="pulse"]'),
      pulseKpis: document.querySelectorAll(
        '[data-tab-content="pulse"] .folder-pulse-kpi, [data-tab-content="pulse"] .pulse-kpi, [data-tab-content="pulse"] .pulse-kpi-card',
      ).length,
      contribH: h('[data-tab-content="contributors"]'),
      contribRows: document.querySelectorAll(
        '[data-tab-content="contributors"] .folder-contributors-item',
      ).length,
      ovPulseH: h('.folder-overview-panel[data-section="pulse-overview"]'),
      ovRecentH: h('.folder-overview-panel[data-section="recent-activity"]'),
      ovRecentRows: document.querySelectorAll(".repo-recent-activity-list > li").length,
      readmeTop: topOf(".folder-overview-panel-document"),
    };
    const heightSig = JSON.stringify({ ...snap, t: 0 });
    if (heightSig !== lastHeightSig) {
      lastHeightSig = heightSig;
      state.heightTimeline.push(snap);
    }

    const visLoading = [];
    for (const el of document.querySelectorAll(LOADING_SEL)) {
      if (
        el.closest("[hidden]") ||
        el.closest('[style*="display: none"]') ||
        el.closest('[style*="display:none"]') ||
        el.closest("#sidebar")
      ) {
        continue;
      }
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) {
        continue;
      }
      const cs = getComputedStyle(el);
      if (cs.display === "none") {
        continue;
      }
      const inner = el.querySelector(".recent-loading") || el;
      const innerCs = getComputedStyle(inner);
      visLoading.push({
        id: idOf(el),
        cls: clsOf(el).split(/\\s+/).slice(0, 3).join("."),
        vis: cs.visibility,
        op: Math.round(parseFloat(innerCs.opacity || "1") * 100) / 100,
        h: Math.round(r.height),
      });
    }
    const visSig = JSON.stringify(visLoading.map((x) => [x.id, x.cls, x.vis, x.h]));
    if (visSig !== lastVisibleLoadingSig || (visLoading.length > 0 && t - lastSampleT >= 200)) {
      lastVisibleLoadingSig = visSig;
      lastSampleT = t;
      state.visibleLoadingFrames.push({ t, tab: activeTab, items: visLoading });
    }

    requestAnimationFrame(sampleFrame);
  }
  requestAnimationFrame(sampleFrame);

  window.__pulseBenchProbe = {
    mark(name) {
      const t = now1();
      state.marks.push({ name, t });
      return t;
    },
    snapshot() {
      return state;
    },
    async drain(timeoutMs = 2000) {
      const deadline = performance.now() + timeoutMs;
      while (pendingSummaryParses.size > 0 && performance.now() < deadline) {
        const remaining = Math.max(10, deadline - performance.now());
        await Promise.race([
          Promise.allSettled(Array.from(pendingSummaryParses)),
          new Promise((resolve) => setTimeout(resolve, remaining)),
        ]);
      }
    },
    async drainAndSnapshot(timeoutMs = 2000) {
      await this.drain(timeoutMs);
      return state;
    },
  };
})();`;

/**
 * Create minimal trusted-input page helpers over one CDP session.
 * @param {import("./pr-cdp.mjs").Session} page
 */
function makeDriver(page) {
  /**
   * @param {string} expression
   * @param {number} [timeoutMs]
   */
  async function evaluate(expression, timeoutMs = 30000) {
    const reply = await page.send(
      "Runtime.evaluate",
      { expression, returnByValue: true, awaitPromise: true },
      timeoutMs,
    );
    if (reply.exceptionDetails) {
      throw new Error(
        `evaluate failed: ${expression.slice(0, 140)}: ${JSON.stringify(reply.exceptionDetails).slice(0, 300)}`,
      );
    }
    return reply.result.value;
  }

  /**
   * @param {string} expression
   * @param {number} [timeoutMs]
   * @param {number} [pollMs]
   */
  async function waitFor(expression, timeoutMs = 15000, pollMs = 30) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (await evaluate(expression, Math.max(1000, deadline - Date.now()))) {
        return true;
      }
      await sleep(pollMs);
    }
    return false;
  }

  /** @param {string} selector */
  async function click(selector) {
    const sel = JSON.stringify(selector);
    const point = await evaluate(`(() => {
      const el = document.querySelector(${sel});
      if (!el) return null;
      el.scrollIntoView({ block: "nearest", inline: "nearest" });
      const r = el.getBoundingClientRect();
      return {
        x: Math.round(r.x + Math.min(r.width / 2, 60)),
        y: Math.round(r.y + r.height / 2),
        w: r.width,
        h: r.height,
      };
    })()`);
    if (!point || point.w === 0 || point.h === 0) {
      throw new Error(`click target missing or zero-sized: ${selector}`);
    }
    await page.send("Input.dispatchMouseEvent", {
      type: "mouseMoved",
      x: point.x,
      y: point.y,
    });
    await page.send("Input.dispatchMouseEvent", {
      type: "mousePressed",
      x: point.x,
      y: point.y,
      button: "left",
      clickCount: 1,
    });
    await page.send("Input.dispatchMouseEvent", {
      type: "mouseReleased",
      x: point.x,
      y: point.y,
      button: "left",
      clickCount: 1,
    });
    return point;
  }

  return { evaluate, waitFor, click };
}

/**
 * Wait until conditionJs holds, no /api/ fetches are in flight, and probe mutations go quiet.
 * @param {ReturnType<typeof makeDriver>} drv
 * @param {string} conditionJs
 * @param {{ minWaitMs?: number, quietMs?: number, maxWaitMs?: number }} [options]
 */
async function waitForSettled(
  drv,
  conditionJs,
  { minWaitMs = 0, quietMs = 1200, maxWaitMs = 15000 } = {},
) {
  const t0 = Date.now();
  if (minWaitMs > 0) {
    await sleep(minWaitMs);
  }
  let lastMutationCount = -1;
  /** @type {number | null} */
  let quietSince = null;
  while (Date.now() - t0 < maxWaitMs) {
    const status = await drv.evaluate(`(() => {
      const st = window.__pulseBenchProbe.snapshot();
      const inFlight = st.fetches.filter(
        (f) => f.endMs === null && (f.url.includes("/api/") || f.url.includes("/plugin/")),
      ).length;
      const cond = Boolean(${conditionJs});
      const mutCount =
        st.loadingEvents.length + st.replaceEvents.length + st.heightTimeline.length;
      return { cond, inFlight, mutCount };
    })()`);
    if (status.cond && status.inFlight === 0) {
      if (status.mutCount !== lastMutationCount) {
        lastMutationCount = status.mutCount;
        quietSince = Date.now();
      } else if (quietSince !== null && Date.now() - quietSince >= quietMs) {
        return { settled: true, elapsedMs: Date.now() - t0 };
      }
    } else {
      lastMutationCount = status.mutCount;
      quietSince = null;
    }
    await sleep(80);
  }
  return { settled: false, elapsedMs: Date.now() - t0 };
}

/**
 * Wait for Activity tab settlement (live GitHub settlement when expectLiveGithub, else local quiet).
 * @param {ReturnType<typeof makeDriver>} drv
 * @param {{ expectLiveGithub?: boolean, maxWaitMs?: number }} [options]
 */
async function waitActivitySettled(drv, { expectLiveGithub = false, maxWaitMs = 20000 } = {}) {
  if (!expectLiveGithub) {
    return waitForSettled(
      drv,
      `document.querySelectorAll('[data-tab-content="activity"] .mb-object-item').length > 0 && !document.querySelector('[data-tab-content="activity"] .folder-activity-state-slot:not([hidden])')`,
      { minWaitMs: 300, quietMs: 1200, maxWaitMs },
    );
  }
  const t0 = Date.now();
  while (Date.now() - t0 < maxWaitMs) {
    const done = await drv.evaluate(`(() => {
      const st = window.__pulseBenchProbe.snapshot();
      const rows = document.querySelectorAll('[data-tab-content="activity"] .mb-object-item').length;
      const actDone = st.fetches.some(
        (f) =>
          f.url.includes("/api/plugin/github/activity") &&
          f.endMs !== null &&
          f.summary &&
          f.summary.refreshing === false &&
          f.summary.state === "current",
      );
      const updatesAfter =
        actDone &&
        st.fetches.some(
          (f) =>
            f.url.includes("/api/updates") &&
            f.endMs !== null &&
            f.summary &&
            Array.isArray(f.summary.sources) &&
            f.summary.sources.includes("github-activity:ready"),
        );
      return { rows, actDone, updatesAfter };
    })()`);
    if (done.rows > 0 && done.actDone && done.updatesAfter) {
      await sleep(500);
      return { settled: true, elapsedMs: Date.now() - t0 };
    }
    await sleep(150);
  }
  return { settled: false, elapsedMs: Date.now() - t0 };
}

/**
 * Execute one configured scenario (`full_tour`, `dwell_click_activity`, or `direct_activity`).
 * @param {Awaited<ReturnType<typeof launchChrome>>} browser
 * @param {{
 *   name: string,
 *   mode?: "full_tour" | "dwell_click_activity" | "direct_activity",
 *   baseUrl: string,
 *   opts?: {
 *     overviewDwellMs?: number,
 *     doWarmTabRoundTrip?: boolean,
 *     expectLiveGithub?: boolean,
 *     maxWaitMs?: number,
 *   },
 * }} scenario
 */
async function runScenario(browser, scenario) {
  const { page } = browser;
  const drv = makeDriver(page);
  const mode = scenario.mode || "full_tour";
  const opts = scenario.opts || {};
  const dwellMs = opts.overviewDwellMs ?? 3000;
  const maxWaitMs = opts.maxWaitMs ?? 15000;
  const expectLiveGithub = Boolean(opts.expectLiveGithub);
  const netStart = browser.networkEntries.length;
  const excStart = browser.exceptions.length;
  const errStart = browser.consoleErrors.length;

  if (mode === "dwell_click_activity") {
    await page.send("Page.navigate", { url: `${scenario.baseUrl}/view/` });
    await drv.waitFor(`Boolean(document.querySelector('.tab-btn[data-tab="activity"]'))`, 15000);
    await drv.evaluate(`window.__pulseBenchProbe.mark("overview_tabs_present")`);
    await sleep(dwellMs);
    await drv.evaluate(`window.__pulseBenchProbe.mark("click_activity")`);
    await drv.click('.tab-btn[data-tab="activity"]');
    const actWait = await waitActivitySettled(drv, {
      expectLiveGithub,
      maxWaitMs: Math.max(maxWaitMs, 20000),
    });
    await drv.evaluate(`window.__pulseBenchProbe.mark("activity_done")`);
    return {
      mode,
      waits: { activity: actWait },
      probe: await drv.evaluate(`window.__pulseBenchProbe.drainAndSnapshot()`),
      network: browser.networkEntries.slice(netStart),
      exceptions: browser.exceptions.slice(excStart),
      consoleErrors: browser.consoleErrors.slice(errStart),
    };
  }

  if (mode === "direct_activity") {
    await page.send("Page.navigate", { url: `${scenario.baseUrl}/view/#activity` });
    await drv.waitFor(`Boolean(document.querySelector('[data-tab-content="activity"]'))`, 15000);
    await drv.evaluate(`window.__pulseBenchProbe.mark("activity_mounted")`);
    const actWait = await waitActivitySettled(drv, {
      expectLiveGithub,
      maxWaitMs: Math.max(maxWaitMs, 20000),
    });
    await drv.evaluate(`window.__pulseBenchProbe.mark("activity_done")`);
    return {
      mode,
      waits: { activity: actWait },
      probe: await drv.evaluate(`window.__pulseBenchProbe.drainAndSnapshot()`),
      network: browser.networkEntries.slice(netStart),
      exceptions: browser.exceptions.slice(excStart),
      consoleErrors: browser.consoleErrors.slice(errStart),
    };
  }

  // Default: full_tour (Overview -> dwell -> Activity -> Pulse -> Contributors [+ optional warm round-trip])
  await page.send("Page.navigate", { url: `${scenario.baseUrl}/view/` });
  await drv.waitFor(`Boolean(document.querySelector('.tab-btn[data-tab="overview"]'))`, 15000);
  await drv.evaluate(`window.__pulseBenchProbe.mark("overview_tabs_present")`);

  const ovWait = await waitForSettled(
    drv,
    `document.querySelectorAll('.repo-recent-activity-list > li').length > 0 && document.querySelectorAll('.repo-pulse-kpi-strip .pulse-kpi, .repo-pulse-kpi-strip .pulse-kpi-card').length > 0`,
    { minWaitMs: dwellMs, quietMs: 800, maxWaitMs },
  );
  await drv.evaluate(`window.__pulseBenchProbe.mark("overview_done")`);

  const tActClick = await drv.evaluate(`window.__pulseBenchProbe.mark("click_activity")`);
  await drv.click('.tab-btn[data-tab="activity"]');
  const actWait = await waitForSettled(
    drv,
    `document.querySelectorAll('[data-tab-content="activity"] .mb-object-item').length > 0 && !document.querySelector('[data-tab-content="activity"] .folder-activity-state-slot:not([hidden])')`,
    { minWaitMs: 300, quietMs: 1500, maxWaitMs },
  );
  await drv.evaluate(`window.__pulseBenchProbe.mark("activity_done")`);

  const tPulseClick = await drv.evaluate(`window.__pulseBenchProbe.mark("click_pulse")`);
  await drv.click('.tab-btn[data-tab="pulse"]');
  const pulseWait = await waitForSettled(
    drv,
    `document.querySelectorAll('[data-tab-content="pulse"] .folder-pulse-kpi, [data-tab-content="pulse"] .pulse-kpi, [data-tab-content="pulse"] .pulse-kpi-card').length > 0 && !document.querySelector('[data-tab-content="pulse"] .folder-pulse-state-slot:not([hidden])')`,
    { minWaitMs: 300, quietMs: 1200, maxWaitMs },
  );
  await drv.evaluate(`window.__pulseBenchProbe.mark("pulse_done")`);

  const tContribClick = await drv.evaluate(`window.__pulseBenchProbe.mark("click_contributors")`);
  await drv.click('.tab-btn[data-tab="contributors"]');
  const contribWait = await waitForSettled(
    drv,
    `document.querySelectorAll('[data-tab-content="contributors"] .folder-contributors-item').length > 0 && !document.querySelector('[data-tab-content="contributors"] .folder-contributors-state-slot:not([hidden])')`,
    { minWaitMs: 300, quietMs: 1200, maxWaitMs },
  );
  await drv.evaluate(`window.__pulseBenchProbe.mark("contributors_done")`);

  let warmSwitch = false;
  if (opts.doWarmTabRoundTrip) {
    await drv.evaluate(`window.__pulseBenchProbe.mark("warm_switch_overview")`);
    await drv.click('.tab-btn[data-tab="overview"]');
    await sleep(400);
    await drv.evaluate(`window.__pulseBenchProbe.mark("warm_switch_activity")`);
    await drv.click('.tab-btn[data-tab="activity"]');
    await sleep(500);
    await drv.evaluate(`window.__pulseBenchProbe.mark("warm_switch_pulse")`);
    await drv.click('.tab-btn[data-tab="pulse"]');
    await sleep(500);
    await drv.evaluate(`window.__pulseBenchProbe.mark("warm_switch_contributors")`);
    await drv.click('.tab-btn[data-tab="contributors"]');
    await sleep(500);
    await drv.evaluate(`window.__pulseBenchProbe.mark("warm_switch_done")`);
    warmSwitch = true;
  }

  return {
    mode,
    waits: { overview: ovWait, activity: actWait, pulse: pulseWait, contributors: contribWait },
    clicks: { activity: tActClick, pulse: tPulseClick, contributors: tContribClick },
    warmSwitch,
    probe: await drv.evaluate(`window.__pulseBenchProbe.drainAndSnapshot()`),
    network: browser.networkEntries.slice(netStart),
    exceptions: browser.exceptions.slice(excStart),
    consoleErrors: browser.consoleErrors.slice(errStart),
  };
}

/** @param {string} raw */
function loadPlan(raw) {
  if (raw.startsWith("@")) {
    return JSON.parse(fs.readFileSync(raw.slice(1), "utf8"));
  }
  return JSON.parse(raw);
}

async function main() {
  const [profileDir, planArg] = process.argv.slice(2);
  if (!profileDir || !planArg) {
    throw new Error("usage: pulse-activity-probe.mjs <profileDir> <planJson|@planFile>");
  }
  const plan = loadPlan(planArg);
  const viewport = plan.viewport || { width: 1440, height: 900 };
  const uninstallSignals = installSignalHandlers();
  /** @type {Awaited<ReturnType<typeof launchChrome>> | null} */
  let browser = null;
  try {
    browser = await launchChrome({
      profileDir,
      chromeBin: plan.chrome,
      headed: Boolean(plan.headed),
      width: Number(viewport.width) || 1440,
      height: Number(viewport.height) || 900,
    });
    await browser.page.send("Page.addScriptToEvaluateOnNewDocument", { source: PROBE_SCRIPT });
    /** @type {Record<string, unknown>} */
    const scenarios = {};
    for (const scenario of plan.scenarios || []) {
      process.stderr.write(`[pulse-probe] ${scenario.name} (${scenario.mode || "full_tour"})\n`);
      scenarios[scenario.name] = await runScenario(browser, scenario);
      await browser.page.send("Page.navigate", { url: "about:blank" });
      await sleep(250);
    }
    const output = {
      browser_version: browser.version?.product || "",
      viewport: {
        width: Number(viewport.width) || 1440,
        height: Number(viewport.height) || 900,
      },
      scenarios,
    };
    process.stdout.write(JSON.stringify(output));
  } finally {
    if (browser) {
      await browser.close();
    }
    uninstallSignals();
  }
}

await main();
