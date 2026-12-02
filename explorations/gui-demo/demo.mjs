// Metabrowser's demo videos, made by vidtk from the scenarios beside this file. vidtk (a
// submodule at vendor/vidtk while it stabilizes; docs/development.md, "Demo Videos") films,
// renders, and verifies; this adapter names each demo, prepares the corpus and the demo
// home (corpus.mjs), serves them with this checkout's `metab`, and hands vidtk the address.
//
//   node explorations/gui-demo/demo.mjs --check
//   node explorations/gui-demo/demo.mjs NAME [--setup] [--github live|cache] [-- VIDTK_ARGS...]
//
// `--check` dry-runs every named demo through vidtk, offline: each scenario, its target
// map, and the settings the demo adds must load, and vidtk's checks must find no problem.
// It starts no server, browser, or host. NAME makes one demo: a setup run first when no
// demo cache is kept or `--setup` asks for one, then `vidtk make` into attic/gui-demo/NAME.
// Arguments after `--` go to `vidtk make` as they are, such as `--set pointer.seed=9`.
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import {
  buildCorpus,
  clearCache,
  HERE,
  keepCache,
  METAB,
  OUT,
  REPO,
  restoreCache,
  startServer,
} from "./corpus.mjs";

/**
 * vidtk's command line: VIDTK_CLI, or the build of the submodule that `make vidtk` leaves.
 * Once vidtk is on npm it is a dev dependency, and this is its installed entry point.
 */
const VIDTK =
  process.env.VIDTK_CLI ?? path.join(REPO, "vendor", "vidtk", "dist", "src", "cli", "main.js");
const SCENARIOS = path.join(HERE, "scenarios");
/**
 * The address a dry run gives a scenario's `url`. A dry run opens nothing, but vidtk
 * expands the variable when the scenario loads and refuses one that is unset.
 */
const CHECK_URL = "http://127.0.0.1:9/";
// How long the setup run's background reads may take to finish once its last step is
// done: the Pulls prefetch lane reads each listed pull request's records. gui-demo's setup
// waited for it after every step, which took up to 30 s on a cold cache (2026-11-30).
const LANE_IDLE_MS = 60000;
const LANE_POLL_MS = 500;

/**
 * @typedef {{scenario: string, set: string[], deliver: string[], about: string}} Demo
 *   `scenario` is a file in scenarios/; `set` the `--set` values the demo adds to the
 *   scenario's own settings; `deliver` the deliveries vidtk makes besides the master and
 *   the web MP4.
 */

/**
 * The demos this repository makes, by the folder each is written to under attic/gui-demo.
 * Every scenario is in at least one, so `--check` covers every file.
 * @type {Record<string, Demo>}
 */
export const DEMOS = {
  "quick-macos-frame": {
    scenario: "quick.md",
    set: [],
    deliver: ["--webp", "--gif", "--still"],
    about: "the README take: the native window with its title bar, no overlays",
  },
  "quick-chrome": {
    scenario: "quick.md",
    set: ["video.backend=chrome", "video.camera.frame=false"],
    deliver: [],
    about: "the same steps in headless Chrome",
  },
  "transitions-chrome": {
    scenario: "transitions.md",
    set: [],
    deliver: [],
    about: "the camera comparison on Chrome's screencast",
  },
  "transitions-macos": {
    scenario: "transitions.md",
    set: ["video.backend=macos"],
    deliver: [],
    about: "the camera comparison on the macOS window camera",
  },
  "home-macos-frame": {
    scenario: "home.md",
    set: [],
    deliver: ["--still"],
    about: "the home screenshot in the native window",
  },
  "walkthrough-chrome": {
    scenario: "walkthrough.md",
    set: [],
    deliver: [],
    about: "the longer walk through, in headless Chrome",
  },
};

/** @param {string[]} set */
const setFlags = (set) => set.flatMap((value) => ["--set", value]);

/**
 * Run vidtk and resolve with its exit status, its output passed through or collected.
 * @param {string[]} args
 * @param {{env?: NodeJS.ProcessEnv, collect?: boolean}} [options]
 * @returns {Promise<{status: number, stdout: string}>}
 */
function vidtk(args, { env = process.env, collect = false } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [VIDTK, ...args], {
      cwd: REPO,
      env,
      stdio: ["ignore", collect ? "pipe" : "inherit", "inherit"],
    });
    let stdout = "";
    child.stdout?.setEncoding("utf8").on("data", (chunk) => {
      stdout += chunk;
    });
    child.once("error", reject);
    child.once("close", (code, signal) => resolve({ status: code ?? (signal ? 128 : 1), stdout }));
  });
}

/**
 * Dry-run one demo through vidtk: its scenario loads, its settings resolve, and vidtk's
 * checks find nothing wrong.
 * @param {string} name @param {Demo} demo
 * @returns {Promise<string[]>} what is wrong, or nothing
 */
async function checkDemo(name, demo) {
  const args = [
    "--json",
    "make",
    path.join(SCENARIOS, demo.scenario),
    ...setFlags(demo.set),
    ...demo.deliver,
    "--out",
    path.join(OUT, name),
    "--dry-run",
  ];
  const env = { ...process.env, METABROWSER_DEMO_URL: CHECK_URL };
  const { status, stdout } = await vidtk(args, { env, collect: true });
  /** @type {{backend?: string, camera?: string, deliveries?: string[], problems?: string[], summary?: {steps: number, min_seconds: number}}} */
  let plan = {};
  try {
    plan = JSON.parse(stdout);
  } catch {
    // Not a plan: vidtk refused the scenario, and said why on standard error.
  }
  const problems = [...(plan.problems ?? [])];
  if (status !== 0 && problems.length === 0) {
    problems.push(`vidtk exited ${status}`);
  }
  if (problems.length === 0) {
    const summary = plan.summary;
    const deliveries = (plan.deliveries ?? []).map((file) => path.basename(file)).join(", ");
    console.log(
      `${name}: ${demo.scenario} on ${plan.backend}, ${plan.camera} camera, ` +
        `${summary?.steps} steps, at least ${summary?.min_seconds} s; ${deliveries}`,
    );
  }
  return problems.map((problem) => `${name}: ${problem}`);
}

/** Every named demo, dry-run, and every scenario file named by one. */
async function checkAll() {
  const named = new Set(Object.values(DEMOS).map((demo) => demo.scenario));
  const problems = fs
    .readdirSync(SCENARIOS)
    .filter((file) => file.endsWith(".md") && !named.has(file))
    .map((file) => `scenarios/${file} is in no demo of DEMOS (demo.mjs), so nothing checks it`);
  for (const [name, demo] of Object.entries(DEMOS)) {
    problems.push(...(await checkDemo(name, demo)));
  }
  if (problems.length > 0) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log(`demo check ok: ${Object.keys(DEMOS).length} demos`);
}

/**
 * Wait until the server's Pulls prefetch lane has nothing running or queued, so the kept
 * cache holds every read the setup run started, not only those its waits named.
 * @param {string} base
 */
async function laneIdle(base) {
  const deadline = Date.now() + LANE_IDLE_MS;
  while (Date.now() < deadline) {
    const report = /** @type {{running?: unknown, queued?: unknown[]} | null} */ (
      await fetch(`${base}/api/plugin/github/pulls-prefetch`)
        .then((response) => (response.ok ? response.json() : null))
        .catch(() => null)
    );
    if (
      report === null ||
      ((report.running ?? null) === null && (report.queued ?? []).length === 0)
    ) {
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, LANE_POLL_MS));
  }
  throw new Error(`the Pulls prefetch lane was still busy after ${LANE_IDLE_MS / 1000} s`);
}

/**
 * Fill the demo cache: run the demo's scenario once, unfilmed, from an empty cache with
 * the developer's signed-in `gh`, then keep the cache every take starts from.
 * @param {string} name @param {Demo} demo
 */
async function setup(name, demo) {
  clearCache();
  const server = await startServer({ github: "live" });
  try {
    console.log(`setup: ${name}, unfilmed, against GitHub, served at ${server.base}`);
    const { status } = await vidtk(
      [
        "take",
        path.join(SCENARIOS, demo.scenario),
        ...setFlags(demo.set),
        // No camera, and the waits a cold cache needs: the first read of a pull request
        // from GitHub took up to 4.3 s in gui-demo (its README, "What Changes the Brief").
        ...setFlags(["video.camera.name=none", "wait.timeout=60"]),
        "--output",
        path.join(OUT, name, "setup"),
      ],
      { env: { ...process.env, METABROWSER_DEMO_URL: server.base } },
    );
    if (status !== 0) {
      throw new Error(`the setup run failed (vidtk exited ${status}), so no cache was kept`);
    }
    await laneIdle(server.base);
  } finally {
    await server.stop();
  }
  keepCache();
  console.log("setup ok: the cache is kept for takes to start from");
}

/**
 * Make one demo: setup if needed, then `vidtk make` against a server on the kept cache.
 * @param {string} name @param {string[]} argv
 */
async function make(name, argv) {
  const demo = DEMOS[name];
  if (demo === undefined) {
    throw new Error(`no demo "${name}"; the demos are ${Object.keys(DEMOS).join(", ")}`);
  }
  const dash = argv.indexOf("--");
  const ours = dash < 0 ? argv : argv.slice(0, dash);
  const passed = dash < 0 ? [] : argv.slice(dash + 1);
  const githubAt = ours.indexOf("--github");
  const github = githubAt < 0 ? "live" : ours[githubAt + 1];
  if (github !== "live" && github !== "cache") {
    throw new Error(`--github is live or cache, not "${github}"`);
  }
  const problems = await checkDemo(name, demo);
  if (problems.length > 0) {
    throw new Error(problems.join("\n"));
  }
  if (!fs.existsSync(METAB)) {
    throw new Error(`no metab at ${METAB}: run "make install", or set GUI_DEMO_METAB`);
  }
  const corpus = buildCorpus();
  console.log(`corpus: HEAD at ${corpus.commit.slice(0, 10)}${corpus.created ? " (cloned)" : ""}`);
  if (ours.includes("--setup") || !restoreCache()) {
    await setup(name, demo);
    restoreCache();
  }
  const server = await startServer({ github });
  const out = path.join(OUT, name);
  try {
    fs.mkdirSync(out, { recursive: true });
    // What vidtk's receipt cannot know: the app it filmed and the corpus it served.
    const served = {
      kind: "metabrowser.demo.server",
      demo: name,
      metab: server.version,
      corpus,
      github,
    };
    fs.writeFileSync(path.join(out, "server.json"), `${JSON.stringify(served, null, 2)}\n`);
    console.log(`${name}: ${demo.about}; ${server.version} served at ${server.base}`);
    const { status } = await vidtk(
      [
        "make",
        path.join(SCENARIOS, demo.scenario),
        ...setFlags(demo.set),
        ...demo.deliver,
        "--out",
        out,
        ...passed,
      ],
      { env: { ...process.env, METABROWSER_DEMO_URL: server.base } },
    );
    process.exitCode = status;
  } finally {
    await server.stop();
  }
}

const argv = process.argv.slice(2);
try {
  if (argv[0] === "--check") {
    await checkAll();
  } else if (argv[0] === undefined || argv[0].startsWith("-")) {
    throw new Error(
      `usage: demo.mjs --check | NAME [--setup] [--github live|cache] [-- VIDTK_ARGS...]\n` +
        `demos: ${Object.keys(DEMOS).join(", ")}`,
    );
  } else {
    await make(argv[0], argv.slice(1));
  }
} catch (error) {
  console.error(/** @type {Error} */ (error).message);
  process.exit(2);
}
