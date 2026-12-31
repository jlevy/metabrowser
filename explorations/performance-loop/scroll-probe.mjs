// Reusable continuous wheel-scroll jank benchmark harness for Metabrowser.
//
// Starts an isolated `metab` server against a local repository corpus, launches Chrome over
// CDP (`./pr-cdp.mjs`), and drives continuous 60 Hz `Input.dispatchMouseEvent` (`mouseWheel`)
// scrolling across six core surfaces:
//   1. Large Markdown (`docs/design-system.md`)
//   2. Large Source (`src/metabrowser/static/app.js`)
//   3. Structured Tree (`package-lock.json` -> Tree tab, `packages` expanded)
//   4. Multi-file Commit Diff (initial layout + toggled Split/Unified layout)
//   5. Commits navigation list (`#tree-content`)
//   6. Files navigation tree (`#tree-content`, key source folders expanded)
//
// Usage:
//   node explorations/performance-loop/scroll-probe.mjs \
//     [--metab PATH] [--corpus PATH] [--commit SHA] [--port N] \
//     [--headed] [--ticks N] [--out FILE]

import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";
import { CHROME, Connection, sleep } from "./pr-cdp.mjs";

const { values: args } = parseArgs({
  options: {
    metab: { type: "string" },
    corpus: { type: "string", default: "." },
    commit: { type: "string" },
    port: { type: "string" },
    headed: { type: "boolean", default: false },
    ticks: { type: "string", default: "50" },
    out: { type: "string" },
  },
});

const CORPUS = path.resolve(String(args.corpus ?? "."));
const TICKS = Math.max(1, Number.parseInt(String(args.ticks ?? "50"), 10));
if (!Number.isFinite(TICKS) || TICKS <= 0) {
  throw new Error("--ticks must be a positive integer");
}

function resolveMetabBinary() {
  if (args.metab) {
    return path.resolve(String(args.metab));
  }
  const localVenv = path.resolve(".venv/bin/metab");
  if (fs.existsSync(localVenv)) {
    return localVenv;
  }
  const corpusVenv = path.join(CORPUS, ".venv/bin/metab");
  if (fs.existsSync(corpusVenv)) {
    return corpusVenv;
  }
  return "metab";
}

const METAB = resolveMetabBinary();

/** Pick an ephemeral localhost port from the kernel when --port is omitted. */
async function freePort() {
  return await new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const addr = /** @type {import("node:net").AddressInfo} */ (probe.address());
      probe.close(() => resolve(addr.port));
    });
  });
}

/** Auto-discover a recent commit touching at least 20 files in *corpus*. */
function discoverMultiFileCommit(corpus) {
  const output = execFileSync(
    "git",
    ["-C", corpus, "log", "--numstat", "--format=COMMIT:%H", "-n", "200"],
    { encoding: "utf8", maxBuffer: 16 * 1024 * 1024 },
  );
  let bestSha = "";
  let bestCount = -1;
  let currentSha = "";
  let currentCount = 0;

  const commitFinished = () => {
    if (!currentSha) {
      return null;
    }
    if (currentCount > bestCount) {
      bestSha = currentSha;
      bestCount = currentCount;
    }
    if (currentCount >= 20) {
      return { sha: currentSha, files: currentCount };
    }
    return null;
  };

  for (const line of output.split("\n")) {
    if (line.startsWith("COMMIT:")) {
      const found = commitFinished();
      if (found) {
        return found;
      }
      currentSha = line.slice("COMMIT:".length).trim();
      currentCount = 0;
    } else if (line.trim() !== "") {
      currentCount += 1;
    }
  }
  const lastFound = commitFinished();
  if (lastFound) {
    return lastFound;
  }
  if (!bestSha) {
    throw new Error(`could not find any git commits in ${corpus}`);
  }
  return { sha: bestSha, files: bestCount };
}

/**
 * Evaluate a JS expression in the active CDP session and return its JSON value.
 * @param {import("./pr-cdp.mjs").Session} session
 * @param {string} expression
 * @returns {Promise<any>}
 */
async function evaluate(session, expression) {
  const reply = await session.send("Runtime.evaluate", {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  if (reply.exceptionDetails) {
    const desc =
      reply.exceptionDetails.exception?.description ||
      reply.exceptionDetails.text ||
      "Runtime.evaluate failed";
    throw new Error(desc);
  }
  return reply.result?.value;
}

/**
 * Poll until *predicateExpression* evaluates truthy in the page.
 * @param {import("./pr-cdp.mjs").Session} session
 * @param {string} predicateExpression
 * @param {string} label
 * @param {number} [timeoutMs]
 */
async function waitFor(session, predicateExpression, label, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const ok = await evaluate(session, `Boolean(${predicateExpression})`);
    if (ok) {
      return;
    }
    await sleep(100);
  }
  throw new Error(`timed out waiting for ${label}`);
}

/**
 * Navigate to *url* and wait for the load event plus initial paint settle.
 * @param {import("./pr-cdp.mjs").Session} session
 * @param {string} url
 */
async function goto(session, url) {
  const loaded = session.once("Page.loadEventFired", () => true, 30000);
  await session.send("Page.navigate", { url });
  await loaded;
  await sleep(300);
}

/**
 * Drive continuous wheel scrolling on *scrollerSelector* and collect frame, LoAF,
 * long-task, DOM-node, and optional diff-hydration metrics.
 *
 * @param {import("./pr-cdp.mjs").Session} session
 * @param {{
 *   name: string,
 *   scrollerSelector: string,
 *   ticks: number,
 *   deltaY?: number,
 *   measureDiffHydration?: boolean,
 * }} options
 */
async function probeScroll(session, options) {
  const { name, scrollerSelector, ticks, deltaY = 280, measureDiffHydration = false } = options;

  const target = await evaluate(
    session,
    `(() => {
      const el = document.querySelector(${JSON.stringify(scrollerSelector)});
      if (!el) {
        return null;
      }
      el.scrollTop = 0;
      const rect = el.getBoundingClientRect();
      return {
        x: Math.round(rect.left + rect.width / 2),
        y: Math.round(rect.top + rect.height / 2),
        width: Math.round(rect.width),
        height: Math.round(rect.height),
        scrollHeight: Math.round(el.scrollHeight),
        clientHeight: Math.round(el.clientHeight),
      };
    })()`,
  );
  if (!target || target.width <= 0 || target.height <= 0) {
    throw new Error(`${name}: scroll target ${scrollerSelector} is missing or hidden`);
  }

  await sleep(150);

  await evaluate(
    session,
    `(() => {
      const scroller = document.querySelector(${JSON.stringify(scrollerSelector)});
      const state = {
        running: true,
        domNodesStart: document.querySelectorAll("*").length,
        frameDeltas: [],
        lastTs: 0,
        loafCount: 0,
        loafMaxMs: 0,
        longTaskCount: 0,
        longTaskMaxMs: 0,
        maxVisibleUnhydratedDiffs: 0,
        framesWithUnhydratedDiffs: 0,
        observers: [],
      };
      const observe = (type, onEntry) => {
        try {
          const observer = new PerformanceObserver((list) => {
            for (const entry of list.getEntries()) {
              onEntry(entry);
            }
          });
          observer.observe({ type, buffered: false });
          state.observers.push(observer);
        } catch {}
      };
      observe("long-animation-frame", (entry) => {
        state.loafCount += 1;
        if (entry.duration > state.loafMaxMs) {
          state.loafMaxMs = entry.duration;
        }
      });
      observe("longtask", (entry) => {
        state.longTaskCount += 1;
        if (entry.duration > state.longTaskMaxMs) {
          state.longTaskMaxMs = entry.duration;
        }
      });

      const countUnhydratedDiffs = () => {
        const paneRect = scroller.getBoundingClientRect();
        let unhydrated = 0;
        for (const section of scroller.querySelectorAll(".diff-file")) {
          if (section.classList.contains("diff-file-collapsed")) {
            continue;
          }
          const body = section.querySelector(".diff-file-body");
          if (!body || body.hidden || body.classList.contains("diff-file-body-collapsed")) {
            continue;
          }
          const rect = body.getBoundingClientRect();
          if (rect.height <= 0 || rect.bottom <= paneRect.top || rect.top >= paneRect.bottom) {
            continue;
          }
          const reserved = body.style.getPropertyValue("--diff-reserved-height").trim() !== "";
          const hasRendered =
            body.querySelector(".diff-hunk, .diff-availability, .diff-markdown, .diff-structured") !==
            null;
          if (reserved || (!hasRendered && body.children.length === 0)) {
            unhydrated += 1;
          }
        }
        return unhydrated;
      };

      const step = (ts) => {
        if (!state.running) {
          return;
        }
        if (state.lastTs > 0) {
          state.frameDeltas.push(ts - state.lastTs);
        }
        state.lastTs = ts;
        if (${JSON.stringify(measureDiffHydration)}) {
          const count = countUnhydratedDiffs();
          if (count > 0) {
            state.framesWithUnhydratedDiffs += 1;
            if (count > state.maxVisibleUnhydratedDiffs) {
              state.maxVisibleUnhydratedDiffs = count;
            }
          }
        }
        requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
      window.__scrollProbe = state;
      return true;
    })()`,
  );

  for (let i = 0; i < ticks; i += 1) {
    await session.send("Input.dispatchMouseEvent", {
      type: "mouseWheel",
      x: target.x,
      y: target.y,
      deltaX: 0,
      deltaY,
    });
    await sleep(16);
  }

  await sleep(220);

  const metrics = await evaluate(
    session,
    `(() => {
      const state = window.__scrollProbe;
      state.running = false;
      for (const observer of state.observers) {
        try {
          observer.disconnect();
        } catch {}
      }
      const scroller = document.querySelector(${JSON.stringify(scrollerSelector)});
      const deltas = [...state.frameDeltas].sort((a, b) => a - b);
      const percentile = (p) => {
        if (deltas.length === 0) {
          return 0;
        }
        const index = Math.min(deltas.length - 1, Math.floor((deltas.length - 1) * p));
        return Math.round(deltas[index] * 100) / 100;
      };
      const round = (value) => Math.round(value * 100) / 100;
      return {
        domNodesStart: state.domNodesStart,
        domNodesEnd: document.querySelectorAll("*").length,
        scrollHeight: scroller ? Math.round(scroller.scrollHeight) : 0,
        scrolledTo: scroller ? Math.round(scroller.scrollTop) : 0,
        frames: deltas.length,
        frameP50Ms: percentile(0.5),
        frameP95Ms: percentile(0.95),
        frameMaxMs: deltas.length > 0 ? round(deltas[deltas.length - 1]) : 0,
        over18ms: deltas.filter((d) => d > 18).length,
        over33ms: deltas.filter((d) => d > 33).length,
        over50ms: deltas.filter((d) => d > 50).length,
        loafCount: state.loafCount,
        loafMaxMs: round(state.loafMaxMs),
        longTaskCount: state.longTaskCount,
        longTaskMaxMs: round(state.longTaskMaxMs),
        maxVisibleUnhydratedDiffs: state.maxVisibleUnhydratedDiffs,
        framesWithUnhydratedDiffs: state.framesWithUnhydratedDiffs,
      };
    })()`,
  );

  return { surface: name, ...metrics };
}

function formatSummaryTable(rows) {
  const headers = [
    ["Surface", 28],
    ["Frames", 7],
    ["P50", 7],
    ["P95", 7],
    ["Max", 7],
    [">18", 5],
    [">33", 5],
    [">50", 5],
    ["LoAF", 6],
    ["LT", 5],
    ["Unhyd", 6],
    ["ScrollTo", 9],
  ];
  const pad = (val, width, left = false) =>
    left ? String(val).padEnd(width) : String(val).padStart(width);
  const lines = [
    headers.map(([label, width], idx) => pad(label, width, idx === 0)).join("  "),
    headers.map(([, width]) => "-".repeat(width)).join("  "),
  ];
  for (const row of rows) {
    const cells = [
      pad(row.surface.slice(0, 28), 28, true),
      pad(row.frames, 7),
      pad(row.frameP50Ms.toFixed(1), 7),
      pad(row.frameP95Ms.toFixed(1), 7),
      pad(row.frameMaxMs.toFixed(1), 7),
      pad(row.over18ms, 5),
      pad(row.over33ms, 5),
      pad(row.over50ms, 5),
      pad(row.loafCount, 6),
      pad(row.longTaskCount, 5),
      pad(row.maxVisibleUnhydratedDiffs, 6),
      pad(row.scrolledTo, 9),
    ];
    lines.push(cells.join("  "));
  }
  return lines.join("\n");
}

async function main() {
  const port = args.port ? Number.parseInt(String(args.port), 10) : await freePort();
  if (!Number.isInteger(port) || port <= 0) {
    throw new Error("--port must be a positive integer");
  }
  const commitInfo = args.commit
    ? { sha: String(args.commit), files: null }
    : discoverMultiFileCommit(CORPUS);
  const origin = `http://127.0.0.1:${port}`;
  const runtimeDir = fs.mkdtempSync(path.join(os.tmpdir(), "metab-scroll-probe-"));
  const cacheDir = path.join(runtimeDir, "cache");
  const cfgDir = path.join(runtimeDir, "cfg");
  const stateDir = path.join(runtimeDir, "state");
  const profileDir = path.join(runtimeDir, "chrome-profile");
  const serverLog = path.join(runtimeDir, "server.log");
  for (const dir of [cacheDir, cfgDir, stateDir, profileDir]) {
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  }

  /** @type {import("node:child_process").ChildProcess | null} */
  let server = null;
  /** @type {import("node:child_process").ChildProcess | null} */
  let chrome = null;
  /** @type {Connection | null} */
  let conn = null;

  try {
    const logFd = fs.openSync(serverLog, "w", 0o600);
    server = spawn(
      METAB,
      ["serve", CORPUS, "--no-open", "--port", String(port), "--cache-dir", cacheDir],
      {
        cwd: CORPUS,
        detached: true,
        stdio: ["ignore", logFd, logFd],
        env: {
          ...process.env,
          METABROWSER_CACHE_DIR: cacheDir,
          METABROWSER_CONFIG_DIR: cfgDir,
          METABROWSER_STATE_DIR: stateDir,
          METABROWSER_RECORD_RECENT: "0",
        },
      },
    );
    fs.closeSync(logFd);

    let spawnError = null;
    server.on("error", (error) => {
      spawnError = error;
    });
    let ready = false;
    for (let i = 0; i < 300; i += 1) {
      if (spawnError !== null) {
        throw new Error(`could not start ${METAB}: ${spawnError}`);
      }
      if (server.exitCode !== null) {
        break;
      }
      try {
        const res = await fetch(`${origin}/api/tree?depth=1`);
        if (res.ok) {
          ready = true;
          break;
        }
      } catch {}
      await sleep(100);
    }
    if (!ready) {
      const tail = fs.existsSync(serverLog) ? fs.readFileSync(serverLog, "utf8").slice(-2000) : "";
      throw new Error(`metab server did not become ready on ${origin}: ${tail}`);
    }

    const chromeFlags = [
      ...(args.headed ? [] : ["--headless=new"]),
      "--remote-debugging-port=0",
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-background-networking",
      "--disable-component-update",
      "--disable-default-apps",
      "--disable-sync",
      "--disable-domain-reliability",
      "--no-pings",
      "--metrics-recording-only",
      "--password-store=basic",
      "--use-mock-keychain",
      "--disable-renderer-backgrounding",
      "--disable-backgrounding-occluded-windows",
      "--disable-background-timer-throttling",
      "--force-color-profile=srgb",
      "--force-device-scale-factor=1",
      "--window-size=1400,900",
      `--user-data-dir=${profileDir}`,
      "about:blank",
    ];
    chrome = spawn(CHROME, chromeFlags, { stdio: ["ignore", "ignore", "ignore"] });
    const portFile = path.join(profileDir, "DevToolsActivePort");
    for (let i = 0; i < 300; i += 1) {
      if (fs.existsSync(portFile)) {
        const [wsPort, wsPath] = fs.readFileSync(portFile, "utf8").trim().split("\n");
        if (wsPort && wsPath) {
          conn = new Connection(`ws://127.0.0.1:${wsPort}${wsPath}`);
          await conn.open();
          break;
        }
      }
      await sleep(100);
    }
    if (!conn) {
      throw new Error("Chrome did not expose a DevTools endpoint");
    }

    const session = await conn.newPage("about:blank");
    await session.send("Page.enable");
    await session.send("Runtime.enable");
    await session.send("Emulation.setDeviceMetricsOverride", {
      width: 1400,
      height: 900,
      deviceScaleFactor: 1,
      mobile: false,
    });

    const surfaces = [];

    // 1. Large Markdown (`docs/design-system.md`)
    await goto(session, `${origin}/view/docs/design-system.md`);
    await waitFor(
      session,
      `(() => {
        const pane = document.getElementById("preview-pane");
        return pane && pane.scrollHeight > pane.clientHeight + 500;
      })()`,
      "docs/design-system.md render",
    );
    surfaces.push(
      await probeScroll(session, {
        name: "markdown:docs/design-system.md",
        scrollerSelector: "#preview-pane",
        ticks: TICKS,
      }),
    );

    // 2. Large Source (`src/metabrowser/static/app.js`)
    await goto(session, `${origin}/view/src/metabrowser/static/app.js`);
    await waitFor(
      session,
      `(() => {
        const pane = document.getElementById("preview-pane");
        return pane && pane.scrollHeight > pane.clientHeight + 500;
      })()`,
      "src/metabrowser/static/app.js render",
    );
    surfaces.push(
      await probeScroll(session, {
        name: "source:static/app.js",
        scrollerSelector: "#preview-pane",
        ticks: TICKS,
      }),
    );

    // 3. Structured Tree (`package-lock.json` -> Tree tab, expanding `packages`)
    await goto(session, `${origin}/view/package-lock.json`);
    await waitFor(
      session,
      `(() => {
        const tabs = Array.from(document.querySelectorAll("button, [role='tab']"));
        return tabs.some((el) => el.textContent?.trim() === "Tree");
      })()`,
      "package-lock.json Tree tab",
    );
    await evaluate(
      session,
      `(() => {
        const tabs = Array.from(document.querySelectorAll("button, [role='tab']"));
        const treeTab = tabs.find((el) => el.textContent?.trim() === "Tree");
        treeTab?.click();
      })()`,
    );
    await waitFor(
      session,
      `document.querySelector(".tree-viewport .srow-container") !== null`,
      "structured tree rows",
    );
    await evaluate(
      session,
      `(() => {
        for (const row of document.querySelectorAll(".tree-viewport .srow-container")) {
          if (row.textContent?.includes("packages") && row.getAttribute("aria-expanded") !== "true") {
            row.click();
            return true;
          }
        }
        return false;
      })()`,
    );
    await waitFor(
      session,
      `(() => {
        const vp = document.querySelector(".tree-viewport");
        return vp && vp.scrollHeight > vp.clientHeight + 500;
      })()`,
      "expanded package-lock.json structured tree",
    );
    surfaces.push(
      await probeScroll(session, {
        name: "structured-tree:package-lock",
        scrollerSelector: ".tree-viewport",
        ticks: TICKS,
      }),
    );

    // 4. Multi-file Commit Diff (initial layout + toggled Split/Unified layout)
    await goto(session, `${origin}/commit/${commitInfo.sha}`);
    await waitFor(
      session,
      `(() => {
        const pane = document.getElementById("preview-pane");
        return pane && pane.querySelectorAll(".diff-file").length > 0 && pane.scrollHeight > pane.clientHeight + 200;
      })()`,
      `commit diff ${commitInfo.sha}`,
    );
    const initialLayout = await evaluate(
      session,
      `document.querySelector(".diff-root")?.dataset.layout || "initial"`,
    );
    surfaces.push(
      await probeScroll(session, {
        name: `commit-diff:${initialLayout}`,
        scrollerSelector: "#preview-pane",
        ticks: TICKS,
        measureDiffHydration: true,
      }),
    );

    const toggledLayout = await evaluate(
      session,
      `(() => {
        const pane = document.getElementById("preview-pane");
        if (pane) {
          pane.scrollTop = 0;
        }
        const root = document.querySelector(".diff-root");
        const current = root?.dataset.layout === "split" ? "split" : "unified";
        const next = current === "split" ? "unified" : "split";
        const button = document.querySelector(\`[data-chip-value="\${next}"]\`);
        if (!button) {
          return null;
        }
        button.click();
        return next;
      })()`,
    );
    if (toggledLayout) {
      await waitFor(
        session,
        `(() => {
          const root = document.querySelector(".diff-root");
          return root && root.dataset.layout === ${JSON.stringify(toggledLayout)} && !root.dataset.layoutPending;
        })()`,
        `commit diff layout ${toggledLayout}`,
      );
      await sleep(200);
      surfaces.push(
        await probeScroll(session, {
          name: `commit-diff:${toggledLayout}`,
          scrollerSelector: "#preview-pane",
          ticks: TICKS,
          measureDiffHydration: true,
        }),
      );
    }

    // 5. Commits nav list (`#tree-content`)
    await evaluate(session, `document.querySelector('.tab-btn[data-tab="git"]')?.click()`);
    await waitFor(
      session,
      `(() => {
        const el = document.getElementById("tree-content");
        const tab = document.getElementById("tab-git");
        return el && tab && !tab.hidden && el.scrollHeight > el.clientHeight + 100;
      })()`,
      "Commits navigation list",
    );
    surfaces.push(
      await probeScroll(session, {
        name: "nav:commits-list",
        scrollerSelector: "#tree-content",
        ticks: TICKS,
      }),
    );

    // 6. Files nav tree (`#tree-content`, expanding key directories)
    await evaluate(session, `document.querySelector('.tab-btn[data-tab="files"]')?.click()`);
    await waitFor(
      session,
      `(() => {
        const tab = document.getElementById("tab-files");
        return tab && !tab.hidden && tab.querySelector(".tree-folder") !== null;
      })()`,
      "Files navigation tree",
    );
    for (const folderPath of ["docs", "src", "src/metabrowser", "src/metabrowser/static"]) {
      const clicked = await evaluate(
        session,
        `(() => {
          const row = document.querySelector(\`#tab-files .tree-folder[data-path=${JSON.stringify(folderPath)}]\`);
          if (!row) {
            return false;
          }
          if (!row.classList.contains("expanded")) {
            row.click();
          }
          return true;
        })()`,
      );
      if (clicked) {
        await waitFor(
          session,
          `(() => {
            const row = document.querySelector(\`#tab-files .tree-folder[data-path=${JSON.stringify(folderPath)}]\`);
            return Boolean(row && row.classList.contains("expanded"));
          })()`,
          `expanding folder ${folderPath}`,
          10000,
        );
        await sleep(150);
      }
    }
    surfaces.push(
      await probeScroll(session, {
        name: "nav:files-tree",
        scrollerSelector: "#tree-content",
        ticks: TICKS,
      }),
    );

    const report = {
      recorder: "scroll-probe/v1",
      started: new Date().toISOString(),
      metab: METAB,
      corpus: CORPUS,
      commit: commitInfo,
      ticks: TICKS,
      headed: Boolean(args.headed),
      host: {
        cpus: os.cpus().length,
        platform: `${os.platform()} ${os.release()}`,
      },
      surfaces,
    };

    process.stderr.write(`${formatSummaryTable(surfaces)}\n`);
    const json = `${JSON.stringify(report, null, 2)}\n`;
    if (args.out) {
      const outPath = path.resolve(String(args.out));
      fs.mkdirSync(path.dirname(outPath), { recursive: true });
      fs.writeFileSync(outPath, json, "utf8");
    } else {
      process.stdout.write(json);
    }
  } finally {
    if (conn) {
      conn.close();
    }
    if (chrome && chrome.exitCode === null && chrome.signalCode === null) {
      try {
        chrome.kill("SIGTERM");
      } catch {}
    }
    if (server && server.exitCode === null && server.signalCode === null) {
      const exited = new Promise((resolve) => server.once("exit", resolve));
      try {
        process.kill(-server.pid, "SIGTERM");
      } catch {}
      const done = await Promise.race([exited.then(() => true), sleep(3000).then(() => false)]);
      if (!done) {
        try {
          process.kill(-server.pid, "SIGKILL");
        } catch {}
      }
    }
    fs.rmSync(runtimeDir, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
