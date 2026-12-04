import { spawn, spawnSync, execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { pathToFileURL } from "node:url";
import { createEvidenceFinalizer, errorText, retainAttempt } from "./evidence.mjs";

const support = path.join(process.env.RUNNER_TEMP, "mb-phase-attribution");
const evidence = path.join(support, "evidence");
const candidate = path.join(support, "candidate");
const { Connection, sleep } = await import(pathToFileURL(path.join(candidate, "explorations/performance-loop/pr-cdp.mjs")));
const { startTrustedInputPulse, waitForClientQuiescence } = await import(pathToFileURL(path.join(candidate, "explorations/performance-loop/capture-browser.js")));
const observerSource = fs.readFileSync(new URL("./event-phases.js", import.meta.url), "utf8");
const origin = "http://127.0.0.1:9001";
const children = new Set();
let activeRow;
let activePath;

function save() {
  if (activePath) fs.writeFileSync(activePath, `${JSON.stringify(activeRow, null, 2)}\n`);
}
function kill(child, signal = "SIGTERM") {
  if (!child.pid) return;
  try { process.kill(-child.pid, signal); }
  catch (error) { if (error.code !== "ESRCH") throw error; }
}
function abort(reason) {
  if (activeRow) { activeRow.error ??= reason; activeRow.abort_reason = reason; save(); }
  for (const child of children) kill(child, "SIGKILL");
  process.exit(1);
}
for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => abort(signal));
// Leave time for the always-run hashing/upload steps after this capture stage.
const watchdog = setTimeout(() => abort("Capture exceeded its fixed 465-second ceiling"), 465_000);
function start(command, args, options = {}) {
  const child = spawn(command, args, { detached: true, ...options });
  children.add(child);
  child.on("error", (error) => { child.startError = error; children.delete(child); });
  child.on("exit", () => children.delete(child));
  return child;
}
async function stop(child) {
  for (const signal of ["SIGTERM", "SIGKILL"]) {
    if (child.startError || child.exitCode !== null || child.signalCode !== null) return;
    kill(child, signal);
    for (let i = 0; i < 30 && child.exitCode === null && child.signalCode === null; i++) await sleep(100);
  }
  if (child.exitCode === null && child.signalCode === null) throw Error("Child failed to stop");
}
function readContext(file) {
  try { return fs.readFileSync(file, "utf8"); }
  catch (error) { return { unavailable: error.code }; }
}
function context(server) {
  const files = ["/proc/loadavg", "/proc/stat", "/proc/self/cgroup", "/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/cpu.stat", "/sys/fs/cgroup/cpu.pressure"];
  if (server?.pid) files.push(`/proc/${server.pid}/stat`, `/proc/${server.pid}/status`);
  return { epoch_ms: Date.now(), load: os.loadavg(), files: Object.fromEntries(files.map((file) => [file, readContext(file)])) };
}
async function stage(row, name, server, action) {
  const timing = { name, before: context(server) };
  row.stages.push(timing);
  save();
  const started = performance.now();
  try { return await action(); }
  finally { timing.wall_ms = performance.now() - started; timing.after = context(server); save(); }
}
async function browser(name) {
  const profile = path.join(support, `chrome-${name}`);
  fs.mkdirSync(profile);
  const fd = fs.openSync(path.join(evidence, `${name}.chrome.log`), "w");
  const child = start(process.env.CHROME_BIN, ["--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-renderer-backgrounding", "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows", "--disable-features=Translate,MediaRouter", "--force-device-scale-factor=1", "--window-size=1600,1180", `--user-data-dir=${profile}`, "about:blank"], { stdio: ["ignore", "ignore", fd] });
  fs.closeSync(fd);
  let connection;
  try {
    const portFile = path.join(profile, "DevToolsActivePort");
    const deadline = Date.now() + 15_000;
    while (!fs.existsSync(portFile)) {
      if (Date.now() > deadline || child.exitCode !== null || child.startError) throw Error("Chrome unavailable");
      await sleep(50);
    }
    const [port, endpoint] = fs.readFileSync(portFile, "utf8").trim().split("\n");
    connection = new Connection(`ws://127.0.0.1:${port}${endpoint}`);
    await connection.open();
    const version = await connection.send("Browser.getVersion");
    const page = await connection.newPage();
    await page.send("Page.enable");
    await page.send("Runtime.enable");
    await page.send("Network.enable");
    await page.send("Emulation.setDeviceMetricsOverride", { width: 1600, height: 1040, deviceScaleFactor: 1, mobile: false });
    await sleep(500);
    return { page, version, close: async () => { connection.close(); await stop(child); } };
  } catch (error) { connection?.close(); await stop(child); throw error; }
}
async function evaluate(page, expression) {
  const result = await page.send("Runtime.evaluate", { expression, returnByValue: true }, 15_000);
  if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}
async function json(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw Error(`HTTP ${response.status}`);
  return response.json();
}
async function navigate(browser, attempt) {
  const responses = attempt.document_responses;
  const off = browser.page.on("Network.responseReceived", (event) => { if (event.type === "Document") responses.push(event.response); });
  const loaded = browser.page.once("Page.loadEventFired", () => true, 15_000);
  // Observe the rejection even if Page.navigate itself fails first.
  loaded.catch(() => {});
  attempt.issued_epoch_ms = Date.now();
  try {
    return await retainAttempt(attempt, async () => {
      const result = await browser.page.send("Page.navigate", { url: `${origin}/view/` }, 15_000);
      if (result.errorText) throw Error(result.errorText);
      await loaded;
    }, async () => {
      const timing = await evaluate(browser.page, `({time_origin_epoch_ms: performance.timeOrigin, navigation: performance.getEntriesByType("navigation")[0]?.toJSON(), visibility: document.visibilityState, viewport: [innerWidth, innerHeight]})`);
      Object.assign(attempt, timing);
      if (!(timing.navigation?.responseStart > 0) || timing.visibility !== "visible" || JSON.stringify(timing.viewport) !== "[1600,1040]" || responses.length !== 1 || responses[0].status !== 200) throw Error("Invalid document timing, visibility, viewport, or HTTP response");
    }, save);
  } finally { off(); }
}
async function waitForShell(page) {
  const deadline = Date.now() + 15_000;
  do {
    if (await evaluate(page, 'document.readyState === "complete" && typeof window.metabrowser?.perf?.snapshot === "function" && Boolean(document.querySelector(\'[role="treeitem"]\'))')) return;
    await sleep(50);
  } while (Date.now() < deadline);
  throw Error("No usable shell and first row in 15 seconds");
}
async function inventoryDone(row) {
  const deadline = Date.now() + 45_000;
  row.progress_samples = [];
  do {
    const sample = { epoch_ms: Date.now(), progress: await json(`${origin}/api/index/progress`) };
    row.progress_samples.push(sample);
    save();
    if (sample.progress.status === "done") return sample.progress;
    if (sample.progress.status === "truncated") throw Error("Inventory truncated");
    await sleep(500);
  } while (Date.now() < deadline);
  throw Error("Inventory did not settle in 45 seconds");
}
const schedule = [["control", "candidate"], ["candidate", "control"], ["control", "candidate"]];
try {
  for (const [pairIndex, pair] of schedule.entries()) for (const [position, side] of pair.entries()) {
    const sequence = pairIndex * 2 + position + 1;
    const name = `${sequence}-${side}`;
    const row = { sequence, pair: pairIndex + 1, position: position + 1, side, origin, stages: [] };
    activeRow = row;
    activePath = path.join(evidence, `${name}.json`);
    save();
    let first, settled, server, pulse, failure;
    const finalizeStartup = createEvidenceFinalizer(row, [
      ["input_pulses", () => pulse?.stop()],
      ["event_phases", () => first ? evaluate(first.page, "globalThis.__phaseAttribution?.finish()") : undefined],
      ["product_responsiveness", () => first ? evaluate(first.page, "window.metabrowser?.perf?.responsiveness()") : undefined],
    ], save);
    try {
      await stage(row, "install", null, async () => {
        const wheel = fs.readFileSync(path.join(support, `${side}.wheel-path`), "utf8").trim();
        const runtime = path.join(support, "runtime/bin/python");
        const fd = fs.openSync(path.join(evidence, `${name}.install.log`), "w");
        try {
          const result = spawnSync("uv", ["--config-file", path.join(candidate, "uv.toml"), "pip", "install", "--no-deps", "--compile-bytecode", "--reinstall-package", "metabrowser", "--python", runtime, wheel], { stdio: ["ignore", fd, fd], timeout: 30_000 });
          if (result.error || result.status !== 0) throw Error(`Wheel switch failed: ${result.error ?? result.status}`);
        } finally { fs.closeSync(fd); }
        execFileSync("uv", ["pip", "check", "--python", runtime], { stdio: "inherit", timeout: 15_000 });
        row.version = execFileSync(path.join(support, "runtime/bin/metab"), ["--version"], { encoding: "utf8", timeout: 15_000 }).trim();
        row.wheel = path.basename(wheel);
        if (row.version !== `metab ${row.wheel.split("-")[1]}`) throw Error(`Installed version mismatch: ${row.version}`);
      });
      first = await stage(row, "startup-browser", null, () => browser(`${name}-startup`));
      row.browser = first.version;
      await first.page.send("Page.addScriptToEvaluateOnNewDocument", { source: observerSource });
      const fd = fs.openSync(path.join(evidence, `${name}.server.log`), "w");
      row.spawn_epoch_ms = Date.now();
      server = start(path.join(support, "runtime/bin/metab"), [path.join(support, "project-10"), "--no-open", "--port", "9001"], { cwd: path.join(support, "project-10"), stdio: ["ignore", fd, fd], env: { ...process.env, METABROWSER_INVENTORY_PROVIDER: "python", METABROWSER_DEBUG: "1", METABROWSER_RECORD_RECENT: "0", METABROWSER_REQUEST_LOG: "verbose", METABROWSER_LOG_LEVEL: "INFO", XDG_CACHE_HOME: path.join(support, `${name}-cache`), XDG_CONFIG_HOME: path.join(support, `${name}-config`), METABROWSER_STATE_DIR: path.join(support, `${name}-state`) } });
      fs.closeSync(fd);
      await stage(row, "http-readiness", server, async () => {
        const deadline = Date.now() + 15_000;
        while (Date.now() < deadline) {
          try { await json(`${origin}/api/routes`); row.http_ready_epoch_ms = Date.now(); return; }
          catch (error) { if (server.exitCode !== null || server.startError) throw error; await sleep(50); }
        }
        throw Error("HTTP readiness deadline");
      });
      // Save/context sampling time counts toward this fixed arrival offset.
      await sleep(Math.max(0, row.http_ready_epoch_ms + 825 - Date.now()));
      row.startup = { regime: "startup", document_responses: [] };
      await stage(row, "startup-navigation", server, () => navigate(first, row.startup));
      row.startup_delay_ms = row.startup.time_origin_epoch_ms - row.http_ready_epoch_ms;
      row.progress_after_startup = await json(`${origin}/api/index/progress`);
      await waitForShell(first.page);
      pulse = await startTrustedInputPulse(first.page);
      row.progress_settled = await stage(row, "inventory-with-input", server, () => inventoryDone(row));
      await stage(row, "client-settle-with-input", server, async () => {
        await sleep(1000);
        await waitForClientQuiescence(first.page, 10_000);
      });
      const finalization = await finalizeStartup();
      if (finalization.errors.length || finalization.skipped.length) throw Error("Startup evidence finalization incomplete");
      if (row.event_phases.dropped || row.event_phases.ever_hidden || row.event_phases.trusted_clicks !== row.input_pulses || row.product_responsiveness.interaction_inputs !== row.input_pulses) throw Error("Incomplete or inconsistent trusted input evidence");
      await first.close(); first = null;
      settled = await stage(row, "settled-browser", server, () => browser(`${name}-settled`));
      row.settled_browser = settled.version;
      row.settled = { regime: "settled-cold-profile", document_responses: [] };
      await stage(row, "settled-navigation", server, () => navigate(settled, row.settled));
      save();
      console.log(JSON.stringify({ pair: row.pair, sequence, side, startup_ttfb_ms: row.startup.navigation.responseStart, startup_server: row.startup.navigation.serverTiming, settled_ttfb_ms: row.settled.navigation.responseStart, startup_delay_ms: row.startup_delay_ms, input_pulses: row.input_pulses }));
    } catch (error) { failure = error; row.error = errorText(error); save(); }
    finally {
      // Reuse the same finalization, including a rejected pulse stop, before close.
      await finalizeStartup();
      for (const [operation, close] of [
        ["startup-browser", () => first?.close()],
        ["settled-browser", () => settled?.close()],
        ["server", () => server ? stop(server) : undefined],
      ]) {
        try { await close(); }
        catch (error) {
          (row.cleanup_errors ??= []).push({ operation, error: errorText(error) });
          failure ??= error;
          row.error ??= errorText(error);
        }
      }
      save();
    }
    if (failure !== undefined) throw failure;
  }
} finally { clearTimeout(watchdog); }
