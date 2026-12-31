#!/usr/bin/env node
// Standalone performance-only vidtk Click-Walk Transition Auditor.
// Completely separate from explorations/gui-demo/ (which is for marketing/docs demos).
//
// Usage:
//   node explorations/performance-loop/click-audit.mjs --check
//   node explorations/performance-loop/click-audit.mjs [--suite auto|local|github|all]
//       [--backend chrome|macos] [--url http://127.0.0.1:PORT | --repo PATH]
//       [--metab PATH] [--github-cache DIR | --use-user-cache] [--github-mode cache|live]
//       [--lead-in SECONDS] [--hold SECONDS] [--out DIR] [--render [mp4|webm|both]]
//       [--chrome PATH] [--json]
//   node explorations/performance-loop/click-audit.mjs --compare BASELINE.json CANDIDATE.json [--json]

import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "..", "..");
const SCENARIO_PATH = path.join(HERE, "click-audit.vidtk.md");
const TARGETS_PATH = path.join(HERE, "click-audit-targets.yaml");
const DEFAULT_BENCH_ROOT = path.join(REPO, ".bench", "vidtk-click-audit");
const DEFAULT_CORPUS = path.join(REPO, ".bench", "perf-review-corpus");
const DEFAULT_METAB = process.env.CLICK_AUDIT_METAB ?? path.join(REPO, ".venv", "bin", "metab");
const CHECK_URL = "http://127.0.0.1:9/";

// Background heartbeat/telemetry endpoints that are not click-triggered data fetches.
const AUDIT_IGNORE_PATTERNS = [
  "^data:",
  "^/api/health(?:\\?|$)",
  "^/api/event-log/client(?:\\?|$)",
];
const AUDIT_IGNORE_REGEXES = AUDIT_IGNORE_PATTERNS.map((src) => new RegExp(src));

// Status thresholds (RAIL 100 ms instant-response budget).
const INSTANT_MAX_MS = 100;
const SERVER_READY_MS = 60_000;
const SERVER_EXIT_MS = 5_000;
const POLL_MS = 100;

/** @type {Record<StepStatus, number>} */
const STATUS_SEVERITY = {
  FAILED: 4,
  BUSY: 3,
  MISSED_PREFETCH: 2,
  SLOW: 1,
  INSTANT: 0,
};

/**
 * @typedef {"INSTANT" | "SLOW" | "MISSED_PREFETCH" | "BUSY" | "FAILED"} StepStatus
 * @typedef {"auto" | "local" | "github" | "all"} SuiteMode
 * @typedef {"chrome" | "macos"} BackendMode
 * @typedef {"cache" | "live"} GithubMode
 *
 * @typedef {{
 *   label: string,
 *   click?: string,
 *   key?: string,
 *   wait?: string,
 *   hold?: number,
 * }} RawStep
 *
 * @typedef {{
 *   step: string,
 *   index: number,
 *   verb: string,
 *   argument: string,
 *   ok: boolean,
 *   duration_ms: number,
 *   first_change_ms: number | null,
 *   ready_ms: number | null,
 *   still_ms: number | null,
 *   visual_settle_ms: number | null,
 *   frames_total: number,
 *   camera_frames: number,
 *   camera_repeats: number,
 *   page_frames: number,
 *   busy_frames: number,
 *   busy_ms: number,
 *   busy_selectors: string[],
 *   blank_frames: number,
 *   flash_frames: number,
 *   requests_after_click: number,
 *   repeated_requests: number,
 *   requests: Array<{ method: string, url: string, status: number, ms: number }>,
 *   status: StepStatus,
 * }} StepSummary
 *
 * @typedef {{
 *   kind: "metabrowser.click-audit.report",
 *   version: 1,
 *   timestamp: string,
 *   backend: BackendMode,
 *   suite_requested: SuiteMode,
 *   suite_effective: "local" | "github" | "all",
 *   target_url: string,
 *   repo: string | null,
 *   metab_version: string | null,
 *   take_dir: string,
 *   ok: boolean,
 *   failures: string[],
 *   skipped_steps: Array<{ label: string, reason: string }>,
 *   totals: {
 *     steps: number,
 *     instant: number,
 *     slow: number,
 *     missed_prefetch: number,
 *     busy: number,
 *     failed: number,
 *     duration_ms_sum: number,
 *     duration_ms_max: number,
 *     busy_frames: number,
 *     blank_frames: number,
 *     requests_after_click: number,
 *     repeated_requests: number,
 *   },
 *   steps: StepSummary[],
 *   worst_first: StepSummary[],
 * }} AuditReportDoc
 */

/** @type {Array<() => Promise<void>>} */
const activeStops = [];

/**
 * Register a cleanup callback run at most once, LIFO, on normal exit or signal.
 * @param {() => Promise<void>} fn
 * @returns {() => Promise<void>}
 */
function onStop(fn) {
  let done = false;
  const once = async () => {
    if (!done) {
      done = true;
      const idx = activeStops.indexOf(once);
      if (idx >= 0) {
        activeStops.splice(idx, 1);
      }
      await fn();
    }
  };
  activeStops.push(once);
  return once;
}

async function stopAll() {
  for (const fn of [...activeStops].reverse()) {
    try {
      await fn();
    } catch (error) {
      console.error(`cleanup error: ${/** @type {Error} */ (error).message}`);
    }
  }
}

for (const signal of /** @type {const} */ (["SIGINT", "SIGTERM", "SIGHUP"])) {
  process.once(signal, async () => {
    await stopAll();
    process.exit(130);
  });
}

/** @param {number} ms */
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Resolve the vendored vidtk CLI entrypoint (or VIDTK_CLI override). */
function vidtkEntry() {
  if (process.env.VIDTK_CLI) {
    return process.env.VIDTK_CLI;
  }
  const dir = path.join(REPO, "vendor", "vidtk");
  const pkg = JSON.parse(fs.readFileSync(path.join(dir, "package.json"), "utf8"));
  return path.resolve(dir, pkg.bin.vidtk);
}

/**
 * Run a child command and return exit status + optional collected stdout/stderr.
 * @param {string} command
 * @param {string[]} args
 * @param {{ env?: NodeJS.ProcessEnv, cwd?: string, collect?: boolean, quietStderr?: boolean }} [options]
 * @returns {Promise<{ status: number, stdout: string, stderr: string }>}
 */
function runCommand(
  command,
  args,
  { env = process.env, cwd = REPO, collect = false, quietStderr = false } = {},
) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {
      cwd,
      env,
      stdio: ["ignore", collect ? "pipe" : "inherit", collect || quietStderr ? "pipe" : "inherit"],
    });
    let stdout = "";
    let stderr = "";
    child.stdout?.setEncoding("utf8").on("data", (chunk) => {
      stdout += chunk;
    });
    child.stderr?.setEncoding("utf8").on("data", (chunk) => {
      stderr += chunk;
    });
    child.once("error", reject);
    child.once("close", (code, signal) => {
      resolve({ status: code ?? (signal ? 128 : 1), stdout, stderr });
    });
  });
}

/**
 * Run vidtk with the given args.
 * @param {string[]} args
 * @param {{ env?: NodeJS.ProcessEnv, collect?: boolean, quietStderr?: boolean }} [options]
 */
function runVidtk(args, options) {
  return runCommand(process.execPath, [vidtkEntry(), ...args], options);
}

/** Format a local filesystem timestamp `YYYYMMDD-HHMMSS`. */
function stampNow() {
  const d = new Date();
  const pad = (/** @type {number} */ n) => String(n).padStart(2, "0");
  return (
    `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-` +
    `${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`
  );
}

/** @returns {Promise<number>} */
function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const addr = srv.address();
      const port = typeof addr === "object" && addr !== null ? addr.port : 0;
      srv.close(() => resolve(port));
    });
  });
}

/**
 * Parse YAML steps from `click-audit.vidtk.md` front matter.
 * Keeps `click-audit.vidtk.md` as the single source of truth for step labels and targets.
 * @param {string} markdown
 * @returns {RawStep[]}
 */
function parseScenarioSteps(markdown) {
  const match = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/.exec(markdown);
  if (!match) {
    throw new Error(`No YAML front matter found in ${SCENARIO_PATH}`);
  }
  const frontMatter = match[1];
  const lines = frontMatter.split(/\r?\n/);
  const stepsIndex = lines.findIndex((line) => /^steps:\s*$/.test(line));
  if (stepsIndex < 0) {
    throw new Error(`No steps: block found in ${SCENARIO_PATH}`);
  }
  /** @type {RawStep[]} */
  const steps = [];
  /** @type {Record<string, string> | null} */
  let current = null;
  for (let i = stepsIndex + 1; i < lines.length; i++) {
    const raw = lines[i];
    if (/^\S/.test(raw)) {
      break;
    }
    const trimmed = raw.trim();
    if (trimmed === "" || trimmed.startsWith("#")) {
      continue;
    }
    const itemMatch = /^-\s+([a-zA-Z0-9_]+):\s*(.*)$/.exec(trimmed);
    if (itemMatch) {
      if (current !== null) {
        steps.push(toRawStep(current));
      }
      current = { [itemMatch[1]]: unquoteYaml(itemMatch[2]) };
      continue;
    }
    const fieldMatch = /^([a-zA-Z0-9_]+):\s*(.*)$/.exec(trimmed);
    if (fieldMatch && current !== null) {
      current[fieldMatch[1]] = unquoteYaml(fieldMatch[2]);
    }
  }
  if (current !== null) {
    steps.push(toRawStep(current));
  }
  return steps;
}

/** @param {string} value */
function unquoteYaml(value) {
  const trimmed = value.trim();
  if (
    (trimmed.startsWith('"') && trimmed.endsWith('"')) ||
    (trimmed.startsWith("'") && trimmed.endsWith("'"))
  ) {
    return trimmed.slice(1, -1);
  }
  return trimmed;
}

/**
 * @param {Record<string, string>} obj
 * @returns {RawStep}
 */
function toRawStep(obj) {
  /** @type {RawStep} */
  const step = { label: obj.label ?? "" };
  if (obj.click !== undefined) {
    step.click = obj.click;
  }
  if (obj.key !== undefined) {
    step.key = obj.key;
  }
  if (obj.wait !== undefined) {
    step.wait = obj.wait;
  }
  if (obj.hold !== undefined) {
    step.hold = Number(obj.hold);
  }
  return step;
}

/** Quote a scalar value safely for YAML. @param {string} value */
function yamlScalar(value) {
  if (
    /^[A-Za-z0-9._:/()-]+$/.test(value) &&
    !["true", "false", "null", "yes", "no"].includes(value)
  ) {
    return value;
  }
  return JSON.stringify(value);
}

/**
 * Build a standalone scenario file inside the run directory for the selected suite steps.
 * @param {{
 *   steps: RawStep[],
 *   backend: BackendMode,
 *   leadInSec: number,
 *   hold: number,
 * }} options
 * @returns {string}
 */
function renderEffectiveScenario({ steps, backend, leadInSec, hold }) {
  const stepLines = steps.flatMap((step) => {
    const out = [`  - label: ${yamlScalar(step.label)}`];
    if (step.click !== undefined) {
      out.push(`    click: ${yamlScalar(step.click)}`);
    }
    if (step.key !== undefined) {
      out.push(`    key: ${yamlScalar(step.key)}`);
    }
    if (step.wait !== undefined) {
      out.push(`    wait: ${yamlScalar(step.wait)}`);
    }
    if (step.hold !== undefined) {
      out.push(`    hold: ${step.hold}`);
    }
    return out;
  });

  return [
    "---",
    "format: vidtk/v1.0",
    'title: "Metabrowser: performance click-walk transition audit"',
    "url: $METABROWSER_CLICK_AUDIT_URL",
    "video:",
    `  backend: ${backend}`,
    "  camera: { name: auto, frame: false }",
    "  overlays: false",
    "  scale: 1",
    "window: { width: 1280, height: 860, theme: light }",
    `targets: ${JSON.stringify(TARGETS_PATH)}`,
    "pointer: { seed: 7, fitts_a: 0.03, fitts_b: 0.02, jitter: 0 }",
    "typing: { seed: 11, wpm: 250, jitter: 0 }",
    `lead_in: ${leadInSec}`,
    `hold: ${hold}`,
    "tail: 0.3",
    "wait: { timeout: 30 }",
    "audit:",
    "  ignore:",
    ...AUDIT_IGNORE_PATTERNS.map((pattern) => `    - ${JSON.stringify(pattern)}`),
    "steps:",
    ...stepLines,
    "---",
    "# Effective Click-Audit Run Scenario",
    "",
  ].join("\n");
}

/**
 * Validate `click-audit.vidtk.md` offline through vidtk for both chrome and macos backends.
 * @param {string} [scenarioFile]
 * @returns {Promise<{ ok: boolean, steps: number, problems: string[] }>}
 */
async function validateScenarioOffline(scenarioFile = SCENARIO_PATH) {
  const env = { ...process.env, METABROWSER_CLICK_AUDIT_URL: CHECK_URL };
  /** @type {string[]} */
  const problems = [];
  let steps = 0;

  for (const backend of /** @type {const} */ (["chrome", "macos"])) {
    const res = await runVidtk(
      ["--json", "take", "--dry-run", scenarioFile, "--set", `video.backend=${backend}`],
      { env, collect: true },
    );
    /** @type {{ summary?: { steps?: number }, problems?: string[], error?: string }} */
    let parsed = {};
    try {
      parsed = JSON.parse(res.stdout);
    } catch {
      // Handled below via status and stderr.
    }
    if (parsed.summary?.steps) {
      steps = parsed.summary.steps;
    }
    if (parsed.error) {
      problems.push(`${backend}: ${parsed.error}`);
    }
    for (const p of parsed.problems ?? []) {
      problems.push(`${backend}: ${p}`);
    }
    if (res.status !== 0 && problems.length === 0) {
      problems.push(
        `${backend}: vidtk take --dry-run exited ${res.status}: ${(res.stderr || res.stdout).trim()}`,
      );
    }
  }

  return { ok: problems.length === 0, steps, problems };
}

/**
 * Create a wrapper bin dir containing the user's signed-in `gh` when `--github-mode live` is set.
 * @param {string} runDir
 */
function signedInGhDir(runDir) {
  const real = execFileSync("which", ["gh"], { encoding: "utf8" }).trim();
  const binDir = path.join(runDir, "_gh-bin");
  fs.mkdirSync(binDir, { recursive: true });
  const quote = (/** @type {string} */ s) => `'${s.replaceAll("'", "'\\''")}'`;
  fs.writeFileSync(
    path.join(binDir, "gh"),
    `#!/bin/sh\nHOME=${quote(os.homedir())} exec ${quote(real)} "$@"\n`,
    { mode: 0o755 },
  );
  return binDir;
}

/**
 * Start a local `metab serve` instance against `repoPath` and wait until initial indexing completes.
 * @param {{
 *   metab: string,
 *   repoPath: string,
 *   runDir: string,
 *   githubCache: string | null,
 *   githubMode: GithubMode,
 * }} options
 */
async function startMetabServer({ metab, repoPath, runDir, githubCache, githubMode }) {
  if (!fs.existsSync(metab)) {
    throw new Error(`No metab executable at ${metab}. Run "make install" or pass --metab <path>.`);
  }
  if (!fs.existsSync(repoPath)) {
    throw new Error(`Repository path does not exist: ${repoPath}`);
  }

  const isolatedHome = path.join(DEFAULT_BENCH_ROOT, "_local-env");
  const cacheDir = githubCache ? path.resolve(githubCache) : path.join(isolatedHome, "cache");
  const configDir = path.join(isolatedHome, "config");
  const stateDir = path.join(runDir, "metab-state");
  for (const dir of [isolatedHome, cacheDir, configDir, stateDir]) {
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  }

  const port = await freePort();
  const logPath = path.join(runDir, "metab-server.log");
  const logFd = fs.openSync(logPath, "w", 0o600);

  /** @type {NodeJS.ProcessEnv} */
  const env = {
    ...process.env,
    METABROWSER_CACHE_DIR: cacheDir,
    METABROWSER_CONFIG_DIR: configDir,
    METABROWSER_STATE_DIR: stateDir,
    METABROWSER_RECORD_RECENT: "0",
  };
  if (githubMode === "live") {
    env.PATH = `${signedInGhDir(runDir)}${path.delimiter}${process.env.PATH ?? ""}`;
  } else {
    env.PATH = `${path.join(REPO, "tests", "no-real-gh")}${path.delimiter}${process.env.PATH ?? ""}`;
    env.METABROWSER_NETWORK_PROBE = "0";
  }

  /** @type {import("node:child_process").ChildProcess} */
  let child;
  try {
    child = spawn(metab, ["serve", repoPath, "--no-open", "--port", String(port)], {
      cwd: REPO,
      detached: true,
      env,
      stdio: ["ignore", logFd, logFd],
    });
  } finally {
    fs.closeSync(logFd);
  }

  /** @type {Error | null} */
  let spawnError = null;
  child.once("error", (err) => {
    spawnError = err;
  });

  const stop = onStop(async () => {
    const alive = () =>
      child.pid !== undefined && child.exitCode === null && child.signalCode === null;
    /** @param {NodeJS.Signals} sig */
    const send = (sig) => {
      try {
        process.kill(-(/** @type {number} */ (child.pid)), sig);
      } catch {
        child.kill(sig);
      }
    };
    if (alive()) {
      send("SIGTERM");
    }
    for (let elapsed = 0; alive() && elapsed < SERVER_EXIT_MS; elapsed += POLL_MS) {
      await pause(POLL_MS);
    }
    if (alive()) {
      send("SIGKILL");
    }
  });

  const base = `http://127.0.0.1:${port}`;
  try {
    const deadline = Date.now() + SERVER_READY_MS;
    let complete = false;
    while (!complete && Date.now() < deadline) {
      if (spawnError !== null) {
        throw new Error(`metab could not start: ${/** @type {Error} */ (spawnError).message}`);
      }
      if (child.exitCode !== null || child.signalCode !== null) {
        const tail = fs.existsSync(logPath) ? fs.readFileSync(logPath, "utf8").slice(-1500) : "";
        throw new Error(`metab exited early (${child.exitCode ?? child.signalCode}):\n${tail}`);
      }
      try {
        const res = await fetch(`${base}/api/index/progress`, {
          signal: AbortSignal.timeout(2000),
        });
        if (res.ok) {
          const data = /** @type {{ complete?: boolean }} */ (await res.json());
          complete = data.complete === true;
        }
      } catch {
        // Server still starting.
      }
      if (!complete) {
        await pause(POLL_MS);
      }
    }
    if (!complete) {
      throw new Error(`metab did not finish indexing within ${SERVER_READY_MS / 1000} s`);
    }
    const version = execFileSync(metab, ["--version"], {
      encoding: "utf8",
      timeout: 15_000,
    }).trim();
    return { base, port, version, logPath, stop };
  } catch (error) {
    await stop();
    throw error;
  }
}

/**
 * Probe the live server for GitHub Pulls / Stacks / Issues availability and root files.
 * @param {string} baseUrl
 */
async function probeServerCapabilities(baseUrl) {
  const base = baseUrl.replace(/\/+$/, "");

  /** @param {string} route */
  const fetchJson = async (route) => {
    try {
      const res = await fetch(`${base}${route}`, { signal: AbortSignal.timeout(5000) });
      if (!res.ok) {
        return null;
      }
      return await res.json();
    } catch {
      return null;
    }
  };

  const [pullsData, issuesData, stacksData, treeData] = await Promise.all([
    fetchJson("/api/plugin/github/pulls?state=open&limit=50"),
    fetchJson("/api/plugin/github/issues?state=open&limit=20"),
    fetchJson("/api/plugin/github/stacks"),
    fetchJson("/api/tree?path="),
  ]);

  const pullItems = Array.isArray(pullsData?.rows)
    ? pullsData.rows
    : Array.isArray(pullsData?.items)
      ? pullsData.items
      : Array.isArray(pullsData?.pulls)
        ? pullsData.pulls
        : [];
  const issueItems = Array.isArray(issuesData?.rows)
    ? issuesData.rows
    : Array.isArray(issuesData?.items)
      ? issuesData.items
      : Array.isArray(issuesData?.issues)
        ? issuesData.issues
        : [];

  const stacksList = Array.isArray(stacksData?.stacks)
    ? stacksData.stacks
    : Array.isArray(pullsData?.stacks)
      ? pullsData.stacks
      : [];
  const openPullNumbers = new Set(
    pullItems
      .map((/** @type {Record<string, unknown>} */ pr) => Number(pr?.number))
      .filter((n) => Number.isFinite(n)),
  );
  // Mirror groupByStack in pull-stacks.js: filter native stacks intersecting listed open
  // PRs and sort newest-first by updated_at so we probe the stack rendered at stack.row(1)
  // using its native stack number (never passing a PR number to /api/plugin/github/stack).
  const rankedStacks = stacksList
    .filter((/** @type {Record<string, unknown>} */ s) => {
      if (typeof s?.number !== "number" || !Number.isFinite(s.number)) {
        return false;
      }
      if (openPullNumbers.size === 0) {
        return true;
      }
      const members = Array.isArray(s?.pulls) ? s.pulls : [];
      return members.some((m) => openPullNumbers.has(Number(m)));
    })
    .slice()
    .sort(
      (/** @type {Record<string, unknown>} */ left, /** @type {Record<string, unknown>} */ right) =>
        String(right?.updated_at ?? "").localeCompare(String(left?.updated_at ?? "")),
    );
  const topStack = rankedStacks[0] ?? null;
  const hasStacks = topStack !== null;
  let hasStackGuided = false;
  if (topStack !== null) {
    if (topStack.has_guided_review === true || topStack.guide) {
      hasStackGuided = true;
    } else {
      const stackDetail = await fetchJson(
        `/api/plugin/github/stack?number=${encodeURIComponent(String(topStack.number))}`,
      );
      hasStackGuided = Boolean(stackDetail?.guide);
    }
  }
  const guidedIndex = pullItems.findIndex(
    (/** @type {Record<string, unknown>} */ pr) =>
      pr?.has_guided_review === true || pr?.guided_review === true || Boolean(pr?.guide),
  );

  const rawRootEntries = Array.isArray(treeData?.entries)
    ? treeData.entries
    : Array.isArray(treeData?.children)
      ? treeData.children
      : [];
  const rootEntries = rawRootEntries.map(
    (/** @type {{ path?: string, name?: string }} */ e) => e.path ?? e.name,
  );

  return {
    pullCount: pullItems.length,
    issueCount: issueItems.length,
    hasPulls: pullItems.length > 0,
    hasTwoPulls: pullItems.length >= 2,
    hasGuided: guidedIndex >= 0,
    guidedRowNth: guidedIndex >= 0 ? guidedIndex + 1 : 1,
    hasStacks,
    hasStackGuided,
    hasIssues: issueItems.length > 0,
    hasTwoIssues: issueItems.length >= 2,
    rootFiles: new Set(rootEntries.filter((/** @type {unknown} */ x) => typeof x === "string")),
  };
}

const GITHUB_NAV_LABELS = new Set([
  "nav.pulls.first",
  "nav.files.return2",
  "nav.pulls.revisit",
  "nav.issues.first",
  "nav.files.return3",
  "nav.issues.revisit",
]);

/**
 * Select the effective steps for the requested suite and live server capabilities.
 * @param {RawStep[]} allSteps
 * @param {SuiteMode} requestedSuite
 * @param {Awaited<ReturnType<typeof probeServerCapabilities>>} caps
 */
function selectSteps(allSteps, requestedSuite, caps) {
  const hasAnyGithub = caps.hasPulls || caps.hasIssues;
  /** @type {"local" | "github" | "all"} */
  const effectiveSuite =
    requestedSuite === "auto" ? (hasAnyGithub ? "all" : "local") : requestedSuite;

  const includeLocal = effectiveSuite === "local" || effectiveSuite === "all";
  const includeGithub = effectiveSuite === "github" || effectiveSuite === "all";

  if (requestedSuite === "github" && !hasAnyGithub) {
    throw new Error(
      "Requested --suite github, but the target server returned 0 cached pull requests and 0 cached issues. " +
        "Pass --github-cache <dir>, --use-user-cache, or --url <running-server> with GitHub cache.",
    );
  }

  /** @type {RawStep[]} */
  const selected = [];
  /** @type {Array<{ label: string, reason: string }>} */
  const skipped = [];
  /** @type {Set<string>} */
  const skippedFileGroups = new Set();

  const primaryPullNth = caps.hasGuided ? caps.guidedRowNth : 1;
  const secondaryPullNth = primaryPullNth === 1 ? 2 : 1;

  for (const rawStep of allSteps) {
    const step = { ...rawStep };
    const { label } = step;

    const isGithubNav = GITHUB_NAV_LABELS.has(label);
    const isPullStep = label.startsWith("pulls.");
    const isStackStep = label.startsWith("stacks.");
    const isIssueStep = label.startsWith("issues.");
    const isGithubStep = isGithubNav || isPullStep || isStackStep || isIssueStep;

    if (isGithubStep && !includeGithub) {
      skipped.push({ label, reason: "local suite omits GitHub transitions" });
      continue;
    }
    if (!isGithubStep && !includeLocal) {
      skipped.push({ label, reason: "github suite omits local transitions" });
      continue;
    }

    if (label.startsWith("file.") && caps.rootFiles.size > 0) {
      const fileGroup = label.split(".").slice(0, 2).join(".");
      const targetMatch = /^tree\.row\((.+)\)$/.exec(step.click ?? "");
      if (targetMatch) {
        const targetFile = targetMatch[1];
        if (!caps.rootFiles.has(targetFile)) {
          skippedFileGroups.add(fileGroup);
          skipped.push({
            label,
            reason: `target file ${targetFile} not present in served root`,
          });
          continue;
        }
      } else if (skippedFileGroups.has(fileGroup)) {
        skipped.push({
          label,
          reason: `target file for ${fileGroup} not present in served root`,
        });
        continue;
      }
    }

    if (isGithubStep) {
      if ((label.includes("pulls") || isPullStep) && !caps.hasPulls) {
        skipped.push({ label, reason: "no cached pull requests on server" });
        continue;
      }
      if ((label.includes("issues") || isIssueStep) && !caps.hasIssues) {
        skipped.push({ label, reason: "no cached issues on server" });
        continue;
      }
      if (label === "pulls.pull1.guided" && !caps.hasGuided) {
        skipped.push({ label, reason: "no cached pull request with a Guided Review tab" });
        continue;
      }
      if ((label === "pulls.pull2.open" || label === "pulls.pull1.revisit") && !caps.hasTwoPulls) {
        skipped.push({ label, reason: "fewer than 2 cached pull requests on server" });
        continue;
      }
      if (isStackStep && !caps.hasStacks) {
        skipped.push({ label, reason: "no cached PR stacks on server" });
        continue;
      }
      if (label === "stacks.guided.revisit" && !caps.hasStackGuided) {
        skipped.push({ label, reason: "top cached stack has no Guided Review tab" });
        continue;
      }
      if ((label === "issues.row2" || label === "issues.row1.revisit") && !caps.hasTwoIssues) {
        skipped.push({ label, reason: "fewer than 2 cached issues on server" });
        continue;
      }

      if (label === "pulls.pull1.open" || label === "pulls.pull1.revisit") {
        step.click = `pulls.row(${primaryPullNth})`;
      } else if (label === "pulls.pull2.open") {
        step.click = `pulls.row(${secondaryPullNth})`;
      }
    }

    selected.push(step);
  }

  return { effectiveSuite, selected, skipped };
}

/**
 * Parse `track.jsonl` records from a take directory.
 * @param {string} trackPath
 * @returns {Array<Record<string, unknown>>}
 */
function readTrackRecords(trackPath) {
  return fs
    .readFileSync(trackPath, "utf8")
    .split(/\r?\n/)
    .filter((line) => line.trim() !== "")
    .map((line) => JSON.parse(line));
}

/**
 * Classify a transition step status from its measured signals.
 * @param {{
 *   ok: boolean,
 *   duration_ms: number,
 *   busy_frames: number,
 *   blank_frames: number,
 *   requests_after_click: number,
 *   repeated_requests: number,
 * }} m
 * @returns {StepStatus}
 */
function classifyStep(m) {
  if (!m.ok) {
    return "FAILED";
  }
  if (m.busy_frames > 0 || m.blank_frames > 0) {
    return "BUSY";
  }
  if (m.requests_after_click > 0 || m.repeated_requests > 0) {
    return "MISSED_PREFETCH";
  }
  if (m.duration_ms > INSTANT_MAX_MS) {
    return "SLOW";
  }
  return "INSTANT";
}

/**
 * Combine `receipt.json`, `track.jsonl`, and `vidtk --json audit` into the per-step report.
 * @param {{
 *   takeDir: string,
 *   vidtkAudit: Record<string, unknown>,
 *   backend: BackendMode,
 *   suiteRequested: SuiteMode,
 *   suiteEffective: "local" | "github" | "all",
 *   targetUrl: string,
 *   repo: string | null,
 *   metabVersion: string | null,
 *   skipped: Array<{ label: string, reason: string }>,
 * }} input
 * @returns {AuditReportDoc}
 */
function buildReport(input) {
  const receipt = JSON.parse(fs.readFileSync(path.join(input.takeDir, "receipt.json"), "utf8"));
  const records = readTrackRecords(path.join(input.takeDir, "track.jsonl"));

  const endT = Math.max(0, ...records.map((r) => (typeof r.t === "number" ? r.t : 0)));
  const stepBegins = records.filter((r) => r.kind === "step" && r.phase === "begin");
  const stepEnds = new Map(
    records
      .filter((r) => r.kind === "step" && r.phase === "end")
      .map((r) => [/** @type {number} */ (r.step), /** @type {number} */ (r.t)]),
  );
  const busyRecords = records.filter((r) => r.kind === "busy");
  const pageRecords = records.filter((r) => r.kind === "page");
  const frameRecords = records.filter((r) => r.kind === "frame");
  const sentRecords = records.filter((r) => r.kind === "sent");
  const waitRecords = new Map(
    records
      .filter((r) => r.kind === "wait" && typeof r.step === "number")
      .map((r) => [/** @type {number} */ (r.step), r]),
  );
  const seenRequests = new Map();
  const nonIgnoredRequests = records
    .filter((r) => {
      if (r.kind !== "request" || typeof r.t !== "number") {
        return false;
      }
      const url = String(r.url ?? "");
      return !AUDIT_IGNORE_REGEXES.some((pattern) => pattern.test(url));
    })
    .map((r) => {
      const method = String(r.method ?? "GET");
      const url = String(r.url ?? "");
      const body = typeof r.body === "string" ? r.body : "";
      const key = `${method} ${url}${body === "" ? "" : ` #${body}`}`;
      const prior = seenRequests.get(key) ?? 0;
      seenRequests.set(key, prior + 1);
      return {
        t: /** @type {number} */ (r.t),
        method,
        url,
        status: Number(r.status ?? 0),
        ms: Math.round(Number(r.ms ?? 0)),
        repeated: prior > 0,
      };
    });

  /** @type {Array<{ from: number, to: number }>} */
  const busyIntervals = [];
  for (let i = 0; i < busyRecords.length; i++) {
    const rec = busyRecords[i];
    const selectors = Array.isArray(rec.busy) ? rec.busy : [];
    if (selectors.length > 0 && typeof rec.t === "number") {
      const nextT = i + 1 < busyRecords.length ? Number(busyRecords[i + 1].t) : endT;
      if (nextT >= rec.t) {
        busyIntervals.push({ from: rec.t, to: nextT });
      }
    }
  }

  /** @param {number} t */
  const isBusyAt = (t) => busyIntervals.some((iv) => t >= iv.from && t <= iv.to);

  const auditSteps = new Map(
    (Array.isArray(input.vidtkAudit.steps) ? input.vidtkAudit.steps : []).map(
      (/** @type {{ step: number }} */ s) => [s.step, s],
    ),
  );
  const metricsObj = /** @type {{ steps?: Array<Record<string, unknown>> } | null} */ (
    input.vidtkAudit.metrics ?? null
  );
  const metricSteps = new Map(
    (Array.isArray(metricsObj?.steps) ? metricsObj.steps : []).map((s) => [
      /** @type {number} */ (s.step),
      s,
    ]),
  );
  const receiptSteps = new Map(
    (Array.isArray(receipt.steps) ? receipt.steps : []).map((/** @type {{ step: number }} */ s) => [
      s.step,
      s,
    ]),
  );

  /** @type {StepSummary[]} */
  const steps = stepBegins.map((begin, idx) => {
    const stepNum = /** @type {number} */ (begin.step);
    const startTimeSec = /** @type {number} */ (begin.t);
    const nextBeginT =
      idx + 1 < stepBegins.length ? /** @type {number} */ (stepBegins[idx + 1].t) : endT;
    const toT = stepEnds.get(stepNum) ?? nextBeginT;

    const rStep = /** @type {Record<string, unknown>} */ (receiptSteps.get(stepNum) ?? {});
    const aStep = /** @type {Record<string, unknown>} */ (auditSteps.get(stepNum) ?? {});
    const mStep = /** @type {Record<string, unknown> | undefined} */ (metricSteps.get(stepNum));

    const label =
      (typeof begin.label === "string" && begin.label) ||
      (typeof rStep.label === "string" && rStep.label) ||
      `${String(begin.verb ?? "")} ${String(begin.argument ?? "")}`.trim();

    const visualSettleMs =
      typeof mStep?.settle_ms === "number" ? Math.round(mStep.settle_ms) : null;
    const readyMs = typeof rStep.ready_ms === "number" ? Math.round(rStep.ready_ms) : null;
    const stillMs = typeof rStep.still_ms === "number" ? Math.round(rStep.still_ms) : null;
    const firstChangeMs =
      typeof mStep?.first_change_ms === "number"
        ? Math.round(mStep.first_change_ms)
        : typeof rStep.first_change_ms === "number"
          ? Math.round(rStep.first_change_ms)
          : null;

    const durationMs = visualSettleMs ?? readyMs ?? stillMs ?? 0;

    const cameraFrames = typeof mStep?.frames === "number" ? mStep.frames : 0;
    const cameraRepeats = typeof mStep?.repeats === "number" ? mStep.repeats : 0;
    const pageFrames = typeof rStep.frames === "number" ? rStep.frames : 0;
    const framesTotal = mStep ? cameraFrames + cameraRepeats : pageFrames;

    // Count camera frames and page frames during active busy state in this step's window.
    const stepAnchorT =
      typeof mStep?.anchor_ms === "number" ? mStep.anchor_ms / 1000 : startTimeSec;
    const busyCameraFrames = frameRecords.filter(
      (f) => typeof f.t === "number" && f.t >= stepAnchorT && f.t <= toT && isBusyAt(f.t),
    ).length;
    const busyPageFrames = pageRecords.filter(
      (p) =>
        typeof p.t === "number" &&
        p.t >= stepAnchorT &&
        p.t <= toT &&
        typeof p.busy === "number" &&
        p.busy > 0,
    ).length;

    const busyMsMap = /** @type {Record<string, number>} */ (aStep.busy_ms ?? {});
    const busySelectors = Object.keys(busyMsMap);
    const busyMs = busySelectors.reduce((max, sel) => Math.max(max, busyMsMap[sel] ?? 0), 0);
    const busyFrames =
      busyCameraFrames > 0
        ? busyCameraFrames
        : busyPageFrames > 0
          ? busyPageFrames
          : busyMs > 0
            ? 1
            : 0;

    const blanksArr = Array.isArray(mStep?.blanks) ? mStep.blanks : [];
    const blankFrames = blanksArr.reduce(
      (sum, /** @type {{ frames?: number }} */ b) => sum + (b.frames ?? 0),
      0,
    );
    const flashesArr = Array.isArray(mStep?.flashes) ? mStep.flashes : [];
    const flashFrames = flashesArr.reduce(
      (sum, /** @type {{ frames?: number }} */ f) => sum + (f.frames ?? 0),
      0,
    );

    // Attribute click-triggered requests strictly to `[clickTimeSec, settledTimeSec]` so
    // pre-click hover prefetches and post-settle hold background warmups never bleed into
    // this step's `MISSED_PREFETCH` count.
    const waitRec = waitRecords.get(stepNum);
    const inStepSent = sentRecords.filter((e) =>
      typeof e.step === "number"
        ? e.step === stepNum
        : typeof e.t === "number" && e.t >= startTimeSec && e.t < toT,
    );
    const clickSent = inStepSent.find((e) => e.type !== "mouseMoved" && typeof e.t === "number");
    const clickTimeSec =
      typeof clickSent?.t === "number"
        ? clickSent.t
        : typeof mStep?.anchor_ms === "number"
          ? mStep.anchor_ms / 1000
          : startTimeSec;
    const visualEndSec = visualSettleMs !== null ? clickTimeSec + visualSettleMs / 1000 : null;
    const waitEndSec = typeof waitRec?.t === "number" ? waitRec.t : null;
    const rawSettledSec =
      waitEndSec !== null && visualEndSec !== null
        ? Math.max(waitEndSec, visualEndSec)
        : (waitEndSec ?? visualEndSec ?? toT);
    const settledTimeSec = Math.min(toT, Math.max(clickTimeSec, rawSettledSec));

    const windowRequests = nonIgnoredRequests.filter(
      (r) => r.t >= clickTimeSec && r.t <= settledTimeSec,
    );
    const stepRequests = windowRequests.map(({ method, url, status, ms }) => ({
      method,
      url,
      status,
      ms,
    }));
    const requestsAfterClick = stepRequests.length;
    const repeatedRequests = windowRequests.filter((r) => r.repeated).length;
    const stepOk = rStep.ok !== false && waitRec?.ok !== false;

    const status = classifyStep({
      ok: stepOk,
      duration_ms: durationMs,
      busy_frames: busyFrames,
      blank_frames: blankFrames,
      requests_after_click: requestsAfterClick,
      repeated_requests: repeatedRequests,
    });

    return {
      step: label,
      index: stepNum,
      verb: String(begin.verb ?? rStep.verb ?? ""),
      argument: String(begin.argument ?? rStep.argument ?? ""),
      ok: stepOk,
      duration_ms: durationMs,
      first_change_ms: firstChangeMs,
      ready_ms: readyMs,
      still_ms: stillMs,
      visual_settle_ms: visualSettleMs,
      frames_total: framesTotal,
      camera_frames: cameraFrames,
      camera_repeats: cameraRepeats,
      page_frames: pageFrames,
      busy_frames: busyFrames,
      busy_ms: busyMs,
      busy_selectors: busySelectors,
      blank_frames: blankFrames,
      flash_frames: flashFrames,
      requests_after_click: requestsAfterClick,
      repeated_requests: repeatedRequests,
      requests: stepRequests,
      status,
    };
  });

  const worstFirst = [...steps].sort((a, b) => {
    const sev = STATUS_SEVERITY[b.status] - STATUS_SEVERITY[a.status];
    if (sev !== 0) {
      return sev;
    }
    if (b.busy_frames !== a.busy_frames) {
      return b.busy_frames - a.busy_frames;
    }
    if (b.blank_frames !== a.blank_frames) {
      return b.blank_frames - a.blank_frames;
    }
    if (b.duration_ms !== a.duration_ms) {
      return b.duration_ms - a.duration_ms;
    }
    if (b.requests_after_click !== a.requests_after_click) {
      return b.requests_after_click - a.requests_after_click;
    }
    return a.index - b.index;
  });

  const totals = {
    steps: steps.length,
    instant: steps.filter((s) => s.status === "INSTANT").length,
    slow: steps.filter((s) => s.status === "SLOW").length,
    missed_prefetch: steps.filter((s) => s.status === "MISSED_PREFETCH").length,
    busy: steps.filter((s) => s.status === "BUSY").length,
    failed: steps.filter((s) => s.status === "FAILED").length,
    duration_ms_sum: steps.reduce((sum, s) => sum + s.duration_ms, 0),
    duration_ms_max: steps.reduce((max, s) => Math.max(max, s.duration_ms), 0),
    busy_frames: steps.reduce((sum, s) => sum + s.busy_frames, 0),
    blank_frames: steps.reduce((sum, s) => sum + s.blank_frames, 0),
    requests_after_click: steps.reduce((sum, s) => sum + s.requests_after_click, 0),
    repeated_requests: steps.reduce((sum, s) => sum + s.repeated_requests, 0),
  };

  return {
    kind: "metabrowser.click-audit.report",
    version: 1,
    timestamp: new Date().toISOString(),
    backend: input.backend,
    suite_requested: input.suiteRequested,
    suite_effective: input.suiteEffective,
    target_url: input.targetUrl,
    repo: input.repo,
    metab_version: input.metabVersion,
    take_dir: input.takeDir,
    ok: receipt.ok === true,
    failures: Array.isArray(receipt.failures) ? receipt.failures : [],
    skipped_steps: input.skipped,
    totals,
    steps,
    worst_first: worstFirst,
  };
}

/**
 * Format a Markdown table for a list of StepSummary rows.
 * @param {StepSummary[]} rows
 */
function formatStepTable(rows) {
  const header = [
    "| step | duration_ms | frames_total | busy_frames | blank_frames | requests_after_click | repeated_requests | status |",
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
  ];
  const body = rows.map(
    (r) =>
      `| \`${r.step}\` | ${r.duration_ms} | ${r.frames_total} | ${r.busy_frames} | ${r.blank_frames} | ` +
      `${r.requests_after_click} | ${r.repeated_requests} | ${r.status} |`,
  );
  return [...header, ...body].join("\n");
}

/**
 * Format the full Markdown report (header + worst-first table + walkthrough-order table).
 * @param {AuditReportDoc} report
 */
function formatMarkdownReport(report) {
  const lines = [
    "# Metabrowser Click-Walk Transition Audit",
    "",
    `- **Backend:** \`${report.backend}\``,
    `- **Suite:** \`${report.suite_effective}\` (requested: \`${report.suite_requested}\`)`,
    `- **Target:** \`${report.target_url}\`${report.repo ? ` (\`${report.repo}\`)` : ""}`,
    `- **Take:** \`${report.take_dir}\``,
    `- **Totals:** ${report.totals.steps} steps — ` +
      `${report.totals.instant} INSTANT, ${report.totals.slow} SLOW, ` +
      `${report.totals.missed_prefetch} MISSED_PREFETCH, ${report.totals.busy} BUSY` +
      `${report.totals.failed > 0 ? `, ${report.totals.failed} FAILED` : ""}; ` +
      `max ${report.totals.duration_ms_max} ms, sum ${report.totals.duration_ms_sum} ms, ` +
      `${report.totals.busy_frames} busy frames, ${report.totals.blank_frames} blank frames, ` +
      `${report.totals.requests_after_click} post-click requests (${report.totals.repeated_requests} repeated)`,
  ];

  if (report.failures.length > 0) {
    lines.push("", "## Failures", ...report.failures.map((f) => `- ${f}`));
  }

  lines.push(
    "",
    "## Worst Transitions First",
    "",
    formatStepTable(report.worst_first),
    "",
    "## Walkthrough Order",
    "",
    formatStepTable(report.steps),
  );

  const missedSteps = report.worst_first.filter((s) => s.requests.length > 0);
  if (missedSteps.length > 0) {
    lines.push("", "## Post-Click Requests Detail", "");
    for (const s of missedSteps) {
      const urls = s.requests.map((r) => `${r.method} ${r.url} (${r.status}, ${r.ms} ms)`);
      lines.push(`- \`${s.step}\` (${s.requests_after_click} reads): ${urls.join("; ")}`);
    }
  }

  if (report.skipped_steps.length > 0) {
    lines.push(
      "",
      `## Skipped Steps (${report.skipped_steps.length})`,
      "",
      ...report.skipped_steps.map((s) => `- \`${s.label}\`: ${s.reason}`),
    );
  }

  return `${lines.join("\n")}\n`;
}

/**
 * Compare two `report.json` files and format a diff table.
 * @param {string} baselinePath
 * @param {string} candidatePath
 */
function compareReports(baselinePath, candidatePath) {
  /** @type {AuditReportDoc} */
  const base = JSON.parse(fs.readFileSync(baselinePath, "utf8"));
  /** @type {AuditReportDoc} */
  const cand = JSON.parse(fs.readFileSync(candidatePath, "utf8"));

  const baseMap = new Map(base.steps.map((s) => [s.step, s]));
  const candMap = new Map(cand.steps.map((s) => [s.step, s]));
  const allLabels = [...new Set([...baseMap.keys(), ...candMap.keys()])];

  const rows = allLabels.map((step) => {
    const b = baseMap.get(step);
    const c = candMap.get(step);
    const bMs = b?.duration_ms ?? null;
    const cMs = c?.duration_ms ?? null;
    const dMs = bMs !== null && cMs !== null ? cMs - bMs : null;
    const dFrames = b !== undefined && c !== undefined ? c.frames_total - b.frames_total : null;
    const dBusy = b !== undefined && c !== undefined ? c.busy_frames - b.busy_frames : null;
    const dBlank = b !== undefined && c !== undefined ? c.blank_frames - b.blank_frames : null;
    const dReq =
      b !== undefined && c !== undefined ? c.requests_after_click - b.requests_after_click : null;

    let verdict = "UNCHANGED";
    if (b === undefined) {
      verdict = "ADDED";
    } else if (c === undefined) {
      verdict = "REMOVED";
    } else {
      const sevDiff = (STATUS_SEVERITY[c.status] ?? 0) - (STATUS_SEVERITY[b.status] ?? 0);
      const regressed =
        sevDiff > 0 || (dBusy ?? 0) > 0 || (dBlank ?? 0) > 0 || (dReq ?? 0) > 0 || (dMs ?? 0) >= 15;
      const improved =
        sevDiff < 0 ||
        (dBusy ?? 0) < 0 ||
        (dBlank ?? 0) < 0 ||
        (dReq ?? 0) < 0 ||
        (dMs ?? 0) <= -15;
      if (regressed) {
        verdict = "REGRESSED";
      } else if (improved) {
        verdict = "IMPROVED";
      }
    }

    return {
      step,
      baseline_ms: bMs,
      candidate_ms: cMs,
      delta_ms: dMs,
      delta_frames: dFrames,
      delta_busy: dBusy,
      delta_blank: dBlank,
      delta_requests: dReq,
      status: `${b?.status ?? "-"} → ${c?.status ?? "-"}`,
      verdict,
    };
  });

  /** @param {number | null} n */
  const fmtDelta = (n) => (n === null ? "-" : n > 0 ? `+${n}` : String(n));

  const lines = [
    "# Click-Audit Comparison",
    "",
    `- **Baseline:** \`${baselinePath}\` (${base.totals.duration_ms_sum} ms sum, ${base.totals.busy} BUSY, ${base.totals.missed_prefetch} MISSED_PREFETCH)`,
    `- **Candidate:** \`${candidatePath}\` (${cand.totals.duration_ms_sum} ms sum, ${cand.totals.busy} BUSY, ${cand.totals.missed_prefetch} MISSED_PREFETCH)`,
    "",
    "| step | base_ms | cand_ms | Δms | Δframes | Δbusy | Δblank | Δreq | status | verdict |",
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ...rows.map(
      (r) =>
        `| \`${r.step}\` | ${r.baseline_ms ?? "-"} | ${r.candidate_ms ?? "-"} | ` +
        `${fmtDelta(r.delta_ms)} | ${fmtDelta(r.delta_frames)} | ${fmtDelta(r.delta_busy)} | ` +
        `${fmtDelta(r.delta_blank)} | ${fmtDelta(r.delta_requests)} | ${r.status} | ${r.verdict} |`,
    ),
    "",
  ];

  return {
    json: {
      kind: "metabrowser.click-audit.compare",
      baseline: baselinePath,
      candidate: candidatePath,
      rows,
    },
    markdown: lines.join("\n"),
  };
}

/**
 * Optionally render the audit take to MP4 and/or WebM for visual frame inspection.
 * @param {string} takeDir
 * @param {string} runDir
 * @param {"mp4" | "webm" | "both"} format
 */
async function renderReplay(takeDir, runDir, format) {
  const outputs = [];
  if (format === "mp4" || format === "both") {
    const out = path.join(runDir, "replay.mp4");
    const res = await runVidtk(["render", takeDir, "--out", out]);
    if (res.status !== 0) {
      throw new Error(`vidtk render (mp4) exited ${res.status}`);
    }
    outputs.push(out);
  }
  if (format === "webm" || format === "both") {
    const out = path.join(runDir, "replay.webm");
    const res = await runVidtk(["render", takeDir, "--profile", "webm", "--out", out]);
    if (res.status !== 0) {
      throw new Error(`vidtk render (webm) exited ${res.status}`);
    }
    outputs.push(out);
  }
  return outputs;
}

/** Print CLI help text. */
function printHelp() {
  console.log(
    [
      "Usage: node explorations/performance-loop/click-audit.mjs [options]",
      "",
      "Options:",
      "  --check                           Validate click-audit.vidtk.md offline via vidtk (chrome + macos)",
      "  --suite <auto|local|github|all>   Transition suite to run (default: auto)",
      "  --backend <chrome|macos>          Capture backend (default: chrome)",
      "  --url <http://127.0.0.1:PORT>     Connect to an already-running metab server",
      "  --repo <path>                     Start a fresh metab serve on this repo (default: .bench/perf-review-corpus or repo root)",
      "  --metab <path>                    Path to metab binary (default: .venv/bin/metab)",
      "  --github-cache <dir>              METABROWSER_CACHE_DIR to mount when spawning metab serve",
      "  --use-user-cache                  Mount ~/.cache/metabrowser (read-only offline GitHub mode by default)",
      "  --github-mode <cache|live>        GitHub mode for spawned server (default: cache)",
      "  --lead-in <seconds>               Post-open settle window before first click (default: 1.5)",
      "  --hold <seconds>                  Hold window after each transition settles (default: 0.25)",
      "  --out <dir>                       Output directory (default: .bench/vidtk-click-audit/<timestamp>)",
      "  --render [mp4|webm|both]          Also render replay video(s) of the take for visual inspection",
      "  --chrome <path>                   Explicit Chrome executable path for vidtk take",
      "  --compare <base.json> <cand.json> Diff two report.json files side-by-side",
      "  --json                            Print JSON output to stdout instead of Markdown",
      "  -h, --help                        Show this help message",
    ].join("\n"),
  );
}

/**
 * Parse CLI arguments.
 * @param {string[]} argv
 */
function parseArgs(argv) {
  /** @type {{
   *   help: boolean,
   *   check: boolean,
   *   suite: SuiteMode,
   *   backend: BackendMode,
   *   url: string | null,
   *   repo: string | null,
   *   metab: string,
   *   githubCache: string | null,
   *   useUserCache: boolean,
   *   githubMode: GithubMode,
   *   leadInSec: number,
   *   hold: number,
   *   out: string | null,
   *   render: null | "mp4" | "webm" | "both",
   *   chrome: string | null,
   *   compare: [string, string] | null,
   *   json: boolean,
   * }} */
  const opts = {
    help: false,
    check: false,
    suite: "auto",
    backend: "chrome",
    url: null,
    repo: null,
    metab: DEFAULT_METAB,
    githubCache: null,
    useUserCache: false,
    githubMode: "cache",
    leadInSec: 1.5,
    hold: 0.25,
    out: null,
    render: null,
    chrome: null,
    compare: null,
    json: false,
  };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    const next = () => {
      if (i + 1 >= argv.length) {
        throw new Error(`Missing value after ${arg}`);
      }
      i += 1;
      return argv[i];
    };

    if (arg === "-h" || arg === "--help") {
      opts.help = true;
    } else if (arg === "--check") {
      opts.check = true;
    } else if (arg === "--json") {
      opts.json = true;
    } else if (arg === "--use-user-cache") {
      opts.useUserCache = true;
    } else if (arg === "--suite") {
      const v = next();
      if (v !== "auto" && v !== "local" && v !== "github" && v !== "all") {
        throw new Error(`Invalid --suite "${v}" (expected auto|local|github|all)`);
      }
      opts.suite = v;
    } else if (arg === "--backend") {
      const v = next();
      if (v !== "chrome" && v !== "macos") {
        throw new Error(`Invalid --backend "${v}" (expected chrome|macos)`);
      }
      opts.backend = v;
    } else if (arg === "--url") {
      opts.url = next();
    } else if (arg === "--repo") {
      opts.repo = path.resolve(next());
    } else if (arg === "--metab") {
      opts.metab = path.resolve(next());
    } else if (arg === "--github-cache") {
      opts.githubCache = path.resolve(next());
    } else if (arg === "--github-mode") {
      const v = next();
      if (v !== "cache" && v !== "live") {
        throw new Error(`Invalid --github-mode "${v}" (expected cache|live)`);
      }
      opts.githubMode = v;
    } else if (arg === "--lead-in") {
      const v = Number(next());
      if (!Number.isFinite(v) || v < 0) {
        throw new Error("Invalid --lead-in (expected non-negative number of seconds)");
      }
      opts.leadInSec = v;
    } else if (arg === "--hold") {
      const v = Number(next());
      if (!Number.isFinite(v) || v < 0) {
        throw new Error("Invalid --hold (expected non-negative number of seconds)");
      }
      opts.hold = v;
    } else if (arg === "--out") {
      opts.out = path.resolve(next());
    } else if (arg === "--chrome") {
      opts.chrome = path.resolve(next());
    } else if (arg === "--render") {
      const peek = argv[i + 1];
      if (peek === "mp4" || peek === "webm" || peek === "both") {
        opts.render = peek;
        i += 1;
      } else {
        opts.render = "mp4";
      }
    } else if (arg === "--compare") {
      const a = next();
      const b = next();
      opts.compare = [path.resolve(a), path.resolve(b)];
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }
  return opts;
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));

  if (opts.help) {
    printHelp();
    return;
  }

  if (opts.compare !== null) {
    const diff = compareReports(opts.compare[0], opts.compare[1]);
    if (opts.json) {
      console.log(JSON.stringify(diff.json, null, 2));
    } else {
      console.log(diff.markdown);
    }
    return;
  }

  // Always validate the canonical scenario offline before doing any live work.
  const check = await validateScenarioOffline(SCENARIO_PATH);
  if (!check.ok) {
    console.error(`click-audit scenario check failed:\n${check.problems.join("\n")}`);
    process.exit(1);
  }
  if (opts.check) {
    if (opts.json) {
      console.log(
        JSON.stringify({ ok: true, scenario: SCENARIO_PATH, steps: check.steps }, null, 2),
      );
    } else {
      console.log(
        `click-audit check ok: ${path.relative(REPO, SCENARIO_PATH)} (${check.steps} steps, chrome + macos valid)`,
      );
    }
    return;
  }

  const runDir = opts.out ?? path.join(DEFAULT_BENCH_ROOT, stampNow());
  fs.mkdirSync(runDir, { recursive: true });

  /** @type {Awaited<ReturnType<typeof startMetabServer>> | null} */
  let spawned = null;
  let targetUrl = opts.url;
  let repoUsed = opts.repo;
  let metabVersion = null;

  if (targetUrl === null) {
    repoUsed = opts.repo ?? (fs.existsSync(DEFAULT_CORPUS) ? DEFAULT_CORPUS : REPO);
    const githubCache =
      opts.githubCache ??
      (opts.useUserCache ? path.join(os.homedir(), ".cache", "metabrowser") : null);
    console.error(
      `Starting metab serve on ${repoUsed} (cache: ${githubCache ?? "isolated-local"}, github-mode: ${opts.githubMode})...`,
    );
    spawned = await startMetabServer({
      metab: opts.metab,
      repoPath: repoUsed,
      runDir,
      githubCache,
      githubMode: opts.githubMode,
    });
    targetUrl = spawned.base;
    metabVersion = spawned.version;
    console.error(`Server ready at ${targetUrl} (${metabVersion})`);
  }

  try {
    const allSteps = parseScenarioSteps(fs.readFileSync(SCENARIO_PATH, "utf8"));
    const caps = await probeServerCapabilities(targetUrl);
    const { effectiveSuite, selected, skipped } = selectSteps(allSteps, opts.suite, caps);

    if (selected.length === 0) {
      throw new Error("No steps selected for this suite and server configuration.");
    }

    const effectiveScenarioPath = path.join(runDir, "scenario.vidtk.md");
    fs.writeFileSync(
      effectiveScenarioPath,
      renderEffectiveScenario({
        steps: selected,
        backend: opts.backend,
        leadInSec: opts.leadInSec,
        hold: opts.hold,
      }),
    );

    const effCheck = await validateScenarioOffline(effectiveScenarioPath);
    if (!effCheck.ok) {
      throw new Error(`Effective scenario failed validation:\n${effCheck.problems.join("\n")}`);
    }

    const takeDir = path.join(runDir, "take");
    console.error(
      `Running vidtk take (${selected.length} steps, backend=${opts.backend}, suite=${effectiveSuite}, lead_in=${opts.leadInSec}s)...`,
    );
    const takeArgs = ["take", effectiveScenarioPath, "--no-warmup", "--output", takeDir];
    if (opts.chrome !== null) {
      takeArgs.push("--chrome", opts.chrome);
    }
    const takeEnv = { ...process.env, METABROWSER_CLICK_AUDIT_URL: targetUrl };
    const takeRes = await runVidtk(takeArgs, { env: takeEnv });
    if (takeRes.status !== 0 && !fs.existsSync(path.join(takeDir, "track.jsonl"))) {
      throw new Error(`vidtk take failed with status ${takeRes.status}`);
    }

    console.error(`Running vidtk --json audit on ${takeDir}...`);
    const auditRes = await runVidtk(["--json", "audit", takeDir], {
      env: takeEnv,
      collect: true,
    });
    if (!auditRes.stdout.trim()) {
      throw new Error(
        `vidtk --json audit produced no JSON output (exit ${auditRes.status}): ${auditRes.stderr}`,
      );
    }
    const vidtkAudit = JSON.parse(auditRes.stdout);
    fs.writeFileSync(
      path.join(runDir, "vidtk-audit.json"),
      `${JSON.stringify(vidtkAudit, null, 2)}\n`,
    );

    const report = buildReport({
      takeDir,
      vidtkAudit,
      backend: opts.backend,
      suiteRequested: opts.suite,
      suiteEffective: effectiveSuite,
      targetUrl,
      repo: repoUsed,
      metabVersion,
      skipped,
    });

    const reportJsonPath = path.join(runDir, "report.json");
    const reportMdPath = path.join(runDir, "report.md");
    const markdown = formatMarkdownReport(report);
    fs.writeFileSync(reportJsonPath, `${JSON.stringify(report, null, 2)}\n`);
    fs.writeFileSync(reportMdPath, markdown);

    if (opts.render !== null) {
      console.error(`Rendering replay (${opts.render})...`);
      const rendered = await renderReplay(takeDir, runDir, opts.render);
      console.error(`Rendered replay: ${rendered.join(", ")}`);
    }

    console.error(`Saved report: ${reportJsonPath} and ${reportMdPath}`);
    if (opts.json) {
      console.log(JSON.stringify(report, null, 2));
    } else {
      console.log(markdown);
    }

    if (!report.ok) {
      process.exitCode = 1;
    }
  } finally {
    if (spawned !== null) {
      await spawned.stop();
    }
  }
}

main().catch(async (error) => {
  await stopAll();
  console.error(/** @type {Error} */ (error).message);
  process.exit(1);
});
