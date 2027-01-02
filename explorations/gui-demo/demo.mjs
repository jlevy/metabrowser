// The vendored vidtk submodule films, renders, and verifies the scenarios beside this
// file. This adapter names each demo, prepares the corpus and demo home (corpus.mjs),
// serves them with this checkout's `metab`, and hands vidtk the address.
//
//   node explorations/gui-demo/demo.mjs --check
//   node explorations/gui-demo/demo.mjs NAME [--setup] [--github live|cache] [-- VIDTK_ARGS...]
//   node explorations/gui-demo/demo.mjs --render NAME [-- VIDTK_ARGS...]
//   node explorations/gui-demo/demo.mjs --review [--serve] [--port PORT]
//   node explorations/gui-demo/demo.mjs --check-ui NAME [--setup] [--github live|cache]
//   node explorations/gui-demo/demo.mjs --prepare NAME [-- PREPARE_ARGS...]
//
// `--check` dry-runs every named demo through vidtk, offline: each scenario, its target
// map, and the settings the demo adds must load, and vidtk's checks must find no problem;
// and the README's demo block must embed the set it declares (`checkReadme`). It starts no
// server, browser, or host. NAME makes one demo: a setup run first when no
// demo cache is kept or `--setup` asks for one, then `vidtk make` into attic/gui-demo/NAME.
// Arguments after `--` go to `vidtk make` as they are, such as `--set pointer.seed=9`.
// `--prepare` readies a made demo for publishing (`prepare` below).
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
  scenarioStem,
  startServer,
} from "./corpus.mjs";
import { serveReviewPage, writeReviewPage } from "./review.mjs";
import { keepRevealFiles, warmPullComparisons, warmPullViews } from "./warm-pulls.mjs";

/**
 * Resolve the executable declared by the vendored vidtk submodule, or an explicit local
 * build via VIDTK_CLI. The submodule lets the demo adapter run the exact vidtk commit
 * under co-development.
 */
function vidtkEntry() {
  if (process.env.VIDTK_CLI) {
    return process.env.VIDTK_CLI;
  }
  const directory = path.join(REPO, "vendor", "vidtk");
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, "package.json"), "utf8"));
  return path.resolve(directory, manifest.bin.vidtk);
}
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
 * @typedef {{scenario: string, set: string[], deliver: string[], pulls?: number[], about: string}} Demo
 *   `scenario` is a file in scenarios/; `set` the `--set` values the demo adds to the
 *   scenario's own settings; `deliver` the deliveries vidtk makes besides the master and
 *   the web MP4; `pulls` any pinned pull request numbers whose comparison store setup warms.
 */

/**
 * The demos this repository makes, by the folder each is written to under attic/gui-demo.
 * Every scenario is in at least one, so `--check` covers every file.
 * @type {Record<string, Demo>}
 */
export const DEMOS = {
  "quick-macos-frame": {
    scenario: "quick.vidtk.md",
    set: [],
    deliver: ["--webp", "--still"],
    pulls: [974],
    about:
      "the hero README demo: studio-framed macOS window with drop-in titles, bottom-left keycaps, and lower-right frosted callouts",
  },
  "files-macos-frame": {
    scenario: "files-explore.vidtk.md",
    set: [],
    deliver: ["--webp", "--still"],
    about: "files, Files/Bytes overview, treemap, age grouping, JSON tree, and Mermaid docs",
  },
  "pulse-macos-frame": {
    scenario: "pulse-history.vidtk.md",
    set: [],
    deliver: ["--webp", "--still"],
    about: "repository Pulse, Activity feed, Contributors, and Git commit history",
  },
  "pulls-macos-frame": {
    scenario: "pr-review.vidtk.md",
    set: [],
    deliver: ["--webp", "--still"],
    pulls: [974, 1414, 1415, 1420, 1421, 1422, 1424, 1425],
    about:
      "Pulls list, native GitHub stacked PRs, # Quick Search, Guided Review, PR Commits (M), Docs diff, Split/Unified, and Issues (I)",
  },
  "quick-chrome": {
    scenario: "quick.vidtk.md",
    set: ["video.backend=chrome", "video.camera.frame=false"],
    deliver: [],
    pulls: [974],
    about: "the hero demo in headless Chrome",
  },
  "transitions-chrome": {
    scenario: "transitions.vidtk.md",
    set: [],
    deliver: [],
    about: "the camera comparison on Chrome's screencast",
  },
  "transitions-macos": {
    scenario: "transitions.vidtk.md",
    set: ["video.backend=macos"],
    deliver: [],
    about: "the camera comparison on the macOS window camera",
  },
  "home-macos-frame": {
    scenario: "home.vidtk.md",
    set: [],
    deliver: ["--still"],
    about: "the home screenshot in the native window",
  },
  "walkthrough-chrome": {
    scenario: "walkthrough.vidtk.md",
    set: [],
    deliver: [],
    pulls: [974],
    about: "the longer walk through, in headless Chrome",
  },
};

/** @param {Demo} demo */
const usesPulls = (demo) =>
  demo.scenario === "quick.vidtk.md" ||
  demo.scenario === "pr-review.vidtk.md" ||
  demo.scenario === "pulse-history.vidtk.md" ||
  demo.scenario === "walkthrough.vidtk.md";

/** @param {Demo} demo */
const preparesPulls = (demo) =>
  demo.scenario === "quick.vidtk.md" || demo.scenario === "pr-review.vidtk.md";

/** The demo the README embeds: its scenario's `publish` settings name its set. */
const README_DEMO = "quick-macos-frame";

/**
 * The release the README demo's sets are published on: one of its own, published and
 * mutable, so each new set is added beside the old ones and nothing a README names is
 * replaced (docs/dev-workflow.md, "Publishing a Demo From a Release"). vidtk reaches no
 * host, so this file runs the `gh` steps.
 */
const README_RELEASE = { repo: "jlevy/metabrowser", tag: "demos" };

/** `gh`: GH_CLI, which the tests point at a stand-in, or the one on PATH. */
const GH = process.env.GH_CLI ?? "gh";

/** @param {string[]} set */
const setFlags = (set) => set.flatMap((value) => ["--set", value]);

/**
 * Run a command in the checkout and resolve with its exit status, its output passed
 * through or collected.
 * @param {string} command
 * @param {string[]} args
 * @param {{env?: NodeJS.ProcessEnv, collect?: boolean}} [options]
 * @returns {Promise<{status: number, stdout: string}>}
 */
function run(command, args, { env = process.env, collect = false } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {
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
 * Run vidtk and resolve with its exit status, its output passed through or collected.
 * @param {string[]} args
 * @param {{env?: NodeJS.ProcessEnv, collect?: boolean}} [options]
 */
const vidtk = (args, options) => run(process.execPath, [vidtkEntry(), ...args], options);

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

/**
 * The committed README against the demo sets it declares, offline: its demo block embeds
 * exactly the declared set, and Git tracks no demo media. The README demo's scenario holds
 * the publish settings that name its declaration.
 * @returns {Promise<number>} vidtk's exit status
 */
async function checkReadme() {
  const scenario = path.join(SCENARIOS, DEMOS[README_DEMO].scenario);
  const env = { ...process.env, METABROWSER_DEMO_URL: CHECK_URL };
  const { status } = await vidtk(["check", "--settings", scenario], { env });
  return status;
}

/** Every named demo, dry-run, every scenario file named by one, and the README's demo. */
async function checkAll() {
  const named = new Set(Object.values(DEMOS).map((demo) => demo.scenario));
  const problems = fs
    .readdirSync(SCENARIOS)
    .filter((file) => file.endsWith(".md") && !named.has(file))
    .map((file) => `scenarios/${file} is in no demo of DEMOS (demo.mjs), so nothing checks it`);
  for (const [name, demo] of Object.entries(DEMOS)) {
    problems.push(...(await checkDemo(name, demo)));
  }
  if ((await checkReadme()) !== 0) {
    problems.push("README.md's demo block does not match its declaration (vidtk check, above)");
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
    if (report?.running === null && Array.isArray(report.queued) && report.queued.length === 0) {
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, LANE_POLL_MS));
  }
  throw new Error(`the Pulls prefetch lane did not report idle within ${LANE_IDLE_MS / 1000} s`);
}

/**
 * Run the scenario's real interactions off camera. The cold setup fills storage;
 * the headless rehearsal sees the current grouped Pulls landing on the filming server.
 * @param {Demo} demo @param {string} base @param {string} out @param {string[]} [settings]
 */
async function unfilmed(demo, base, out, settings = []) {
  const { status } = await vidtk(
    [
      "take",
      path.join(SCENARIOS, demo.scenario),
      "--no-warmup",
      ...setFlags([
        ...demo.set,
        ...settings,
        "video.camera.name=none",
        "video.camera.frame=false",
        "wait.timeout=60",
      ]),
      "--output",
      out,
    ],
    { env: { ...process.env, METABROWSER_DEMO_URL: base } },
  );
  if (status !== 0) {
    throw new Error(`the unfilmed run in ${out} failed (vidtk exited ${status})`);
  }
}

/**
 * Run a Pulls scenario without filming, then keep the cache it populated from GitHub.
 * @param {string} name @param {Demo} demo
 */
async function setupPullCache(name, demo) {
  clearCache();
  const server = await startServer({ github: "live" });
  try {
    console.log(`setup: ${name}, unfilmed, against GitHub, served at ${server.base}`);
    if (demo.pulls?.length) {
      await warmPullComparisons(server.base, demo.pulls);
    }
    await unfilmed(demo, server.base, path.join(OUT, name, "setup"));
    await laneIdle(server.base);
    if (preparesPulls(demo)) {
      await keepRevealFiles(server.base, path.join(OUT, name, "setup", "track.jsonl"));
    }
  } finally {
    await server.stop();
  }
  keepCache();
  console.log("setup ok: the cache is kept for takes to start from");
}

/**
 * Capture the reference and the demo with the same scenario and settings. Leave the
 * reference, take and audit together so the audit's timings can be checked in replay.
 * @param {string} scenario @param {string[]} settings @param {string} out
 * @param {NodeJS.ProcessEnv} env
 */
async function checkUi(scenario, settings, out, env) {
  const controls = path.join(out, "controls");
  const take = path.join(out, "app.take");
  const reference = await vidtk(["calibrate", scenario, ...settings, "--out", controls], { env });
  if (reference.status !== 0) {
    return reference.status;
  }
  const filmed = await vidtk(["take", scenario, ...settings, "--output", take], { env });
  if (filmed.status !== 0 && !fs.existsSync(path.join(take, "track.jsonl"))) {
    return filmed.status;
  }
  const audit = await vidtk(
    ["audit", take, "--calibration", path.join(controls, "calibration.json"), "--json"],
    { env, collect: true },
  );
  if (audit.stdout) {
    const report = path.join(out, "audit.json");
    fs.writeFileSync(report, audit.stdout);
    console.log(`UI audit: ${report}`);
  }
  return filmed.status || audit.status;
}

/**
 * Pre-capture health gate for live demo filming: assert the local server reports online
 * (green) Cloud Status so no filmed video or still shows a degraded/offline cloud.
 * @param {string} base
 */
async function assertServerOnline(base) {
  const deadline = Date.now() + 15000;
  let last = null;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${base}/api/health`, { signal: AbortSignal.timeout(2000) });
      if (response.ok) {
        const body = await response.json();
        last = body;
        const conn = body?.connectivity;
        const ghHost = conn?.hosts?.["github.com"];
        if (
          body?.level === "online" &&
          conn?.state === "online" &&
          conn?.manual_offline === false &&
          (!ghHost || ghHost.state === "online")
        ) {
          return;
        }
      }
    } catch {
      // Retry until deadline.
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(
    `Pre-capture health gate failed: expected online (green) Cloud Status on ${base}/api/health, ` +
      `got ${JSON.stringify({ level: last?.level, connectivity: last?.connectivity })}`,
  );
}

/**
 * Set up the app and run a demo or a UI check against the same warmed server.
 * @param {string} name @param {string[]} argv @param {boolean} [inspectUi]
 */
async function make(name, argv, inspectUi = false) {
  const demo = DEMOS[name];
  if (demo === undefined) {
    throw new Error(`no demo "${name}"; the demos are ${Object.keys(DEMOS).join(", ")}`);
  }
  const dash = argv.indexOf("--");
  const ours = dash < 0 ? argv : argv.slice(0, dash);
  const passed = dash < 0 ? [] : argv.slice(dash + 1);
  if (inspectUi && passed.length > 0) {
    throw new Error("--check-ui uses the named demo's capture settings");
  }
  const pulls = usesPulls(demo);
  const githubAt = ours.indexOf("--github");
  // Live demo filming defaults to `live` so Cloud Status stays online (green) across all
  // demos; `--check-ui` keeps `cache` for local non-Pulls scenarios.
  const github =
    githubAt < 0 ? (inspectUi ? (pulls ? "live" : "cache") : "live") : ours[githubAt + 1];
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
  const setupTrack = path.join(OUT, name, "setup", "track.jsonl");
  const preparePulls = preparesPulls(demo);
  const setupRequested = ours.includes("--setup");
  if (
    pulls &&
    (setupRequested || (preparePulls && !fs.existsSync(setupTrack)) || !restoreCache())
  ) {
    await setupPullCache(name, demo);
    restoreCache();
  }
  const server = await startServer({ github });
  try {
    const demoOut = (inspectUi && process.env.METABROWSER_UI_CHECK_OUT) || path.join(OUT, name);
    fs.mkdirSync(demoOut, { recursive: true });
    const out = inspectUi ? fs.mkdtempSync(path.join(demoOut, "ui-check-")) : demoOut;
    if (!pulls && setupRequested) {
      await unfilmed(demo, server.base, path.join(out, "setup"));
    }
    if (preparePulls) {
      // Discover the current grouped Pulls landing on this server and refresh those PR records
      // before filming; the scenario's own `warmup:` warms the live filming window itself.
      const rehearsal = path.join(out, "rehearsal");
      await unfilmed(demo, server.base, rehearsal, ["video.backend=chrome"]);
      await warmPullViews(server.base, path.join(rehearsal, "track.jsonl"), github);
    }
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
    const scenario = path.join(SCENARIOS, demo.scenario);
    const settings = setFlags(demo.set);
    const env = { ...process.env, METABROWSER_DEMO_URL: server.base };
    if (inspectUi) {
      console.log(`UI check: ${out}`);
      process.exitCode = await checkUi(scenario, settings, out, env);
      return;
    }
    if (github === "live") {
      await assertServerOnline(server.base);
    }
    const { status } = await vidtk(
      ["make", scenario, ...settings, ...demo.deliver, "--out", out, ...passed],
      { env },
    );
    writeReviewPage(DEMOS);
    process.exitCode = status;
  } finally {
    await server.stop();
  }
}

/**
 * @typedef {{set: string, name: string, dir: string, manifest: string, declaration: string,
 *   location: {baseUrl: string} | null, members: {name: string, size: number}[],
 *   fallback: {role: string, reason: string},
 *   next: {step: string, what: string, command: string | null}[]}} Prepared
 *   What `vidtk --json prepare` answers (vidtk's src/publish/prepare.ts, `PrepareResult`).
 */

/**
 * vidtk's prepare of a made demo, with the scenario it read and the environment that
 * loads it. Preparing again is cheap: a set's files are named by their content, and
 * vidtk leaves those already there.
 * @param {string} name @param {string[]} args
 * @returns {Promise<{set: Prepared, scenario: string, env: NodeJS.ProcessEnv}>}
 */
async function prepared(name, args) {
  const demo = DEMOS[name];
  if (demo === undefined) {
    throw new Error(`no demo "${name}"; the demos are ${Object.keys(DEMOS).join(", ")}`);
  }
  // Relative to the checkout, where vidtk runs, so the commands it prints name no path
  // of this machine.
  const scenario = path.relative(REPO, path.join(SCENARIOS, demo.scenario));
  const out = path.relative(REPO, path.join(OUT, name));
  const env = { ...process.env, METABROWSER_DEMO_URL: CHECK_URL };
  const made = await vidtk(
    ["--json", "prepare", scenario, ...setFlags(demo.set), "--out", out, ...args],
    { env, collect: true },
  );
  if (made.status !== 0) {
    throw new Error(
      `vidtk prepare exited ${made.status}, for the reason above; it prepares what ` +
        `\`make demo DEMO=${name}\` delivered`,
    );
  }
  return { set: /** @type {Prepared} */ (JSON.parse(made.stdout)), scenario, env };
}

/**
 * Prepare a made demo for publishing: vidtk copies its deliveries to a set named by their
 * content, with a manifest, in attic/gui-demo/NAME/sets; prints the README embed the set
 * would have; and checks the committed README against its declared sets, offline. vidtk
 * reaches no host, so the steps that upload, check over HTTP, and embed are
 * printed as commands; `make release-demo` runs them for the README demo
 * (docs/dev-workflow.md, "Publishing a Demo From a Release"). `args` go to
 * `vidtk prepare`, such as `--repo OWNER/REPO --tag demos`, which says where the set
 * will be served.
 * @param {string} name @param {string[]} args
 */
async function prepare(name, args) {
  const { set, scenario, env } = await prepared(name, args);
  console.log(`${name}: set ${set.set} of ${set.name}, manifest ${set.manifest}`);
  for (const member of set.members) {
    console.log(`  ${member.name}  ${member.size} bytes`);
  }
  console.log(`the <img> shows the ${set.fallback.role}: ${set.fallback.reason}`);
  if (set.location === null) {
    console.log(
      "\nNo host named, so no embed: pass --repo and --tag, or --base-url, in DEMO_ARGS.",
    );
  } else {
    console.log(`\nThe README embed, once ${set.location.baseUrl} serves the set:`);
    const embed = await vidtk(
      ["embed", set.location.baseUrl, "--manifest", set.manifest, "--settings", scenario],
      { env },
    );
    if (embed.status !== 0) {
      throw new Error(`vidtk embed exited ${embed.status}`);
    }
  }
  console.log("\nThe committed README against its declared demo sets, offline:");
  const checked = await checkReadme();
  console.log(
    `\nTo publish, run these from the checkout, with vidtk as \`node ${path.relative(REPO, vidtkEntry())}\`` +
      " (vidtk runs none of them):",
  );
  const publishSteps = set.next.filter(
    ({ step }) => step !== "list-unreferenced" && step !== "prune",
  );
  publishSteps.forEach((step, index) => {
    console.log(`${index + 1}. ${step.step}: ${step.what}`);
    if (step.command !== null) {
      console.log(`   ${step.command}`);
    }
  });
  process.exitCode = checked;
}

/** `--repo` and `--tag` for vidtk: the README demo's release. */
const releaseArgs = () => ["--repo", README_RELEASE.repo, "--tag", README_RELEASE.tag];

/**
 * The README demo's release, refused unless it can take a set and serve it: gh must
 * find it, and it must be published, since a draft's files are not public, and mutable,
 * since an immutable release takes no new files.
 * @returns {Promise<Map<string, number>>} each file on it, by name, with its size
 */
async function releaseAssets() {
  const { repo, tag } = README_RELEASE;
  const view = await run(
    GH,
    ["release", "view", tag, "--repo", repo, "--json", "isDraft,isImmutable,assets"],
    { collect: true },
  );
  if (view.status !== 0) {
    throw new Error(
      `gh could not read the release ${tag} of ${repo}, for the reason above. If it does ` +
        `not exist, create it once, published and mutable:\n` +
        `  gh release create ${tag} --repo ${repo} --title "Demo videos" ` +
        `--notes "The README's demo videos." --latest=false`,
    );
  }
  const facts = /** @type {{isDraft: boolean, isImmutable: boolean,
    assets: {name: string, size: number}[]}} */ (JSON.parse(view.stdout));
  if (facts.isDraft) {
    throw new Error(`${repo}'s release ${tag} is a draft, whose files nobody else can read`);
  }
  if (facts.isImmutable) {
    throw new Error(`${repo}'s release ${tag} is immutable, so it takes no new set`);
  }
  return new Map(facts.assets.map((asset) => [asset.name, asset.size]));
}

/**
 * Verify the README recording before uploading its prepared set. Upload only the files
 * the release lacks, then switch the README's embed and its declaration to the
 * set only once vidtk reads every file back over HTTP, by size and SHA-256. Rerunning it
 * after a failure finishes the same set.
 */
async function release() {
  const { repo, tag } = README_RELEASE;
  const { set, scenario, env } = await prepared(README_DEMO, releaseArgs());
  if (set.location === null) {
    throw new Error("vidtk prepare named no base URL for the release");
  }
  const recording = path.join(OUT, README_DEMO, scenarioStem(scenario));
  const verified = await vidtk(
    ["verify", `${recording}.take`, `${recording}.master.mp4`, "--still", `${recording}.png`],
    { env },
  );
  if (verified.status !== 0) {
    throw new Error("README demo verification failed before upload");
  }

  const files = set.members.map((member) => member.name).sort();
  const assets = await releaseAssets();
  const upload = [];
  for (const file of files) {
    const size = fs.statSync(path.join(REPO, set.dir, file)).size;
    const held = assets.get(file);
    if (held === undefined) {
      upload.push(path.join(set.dir, file));
    } else if (held !== size) {
      // A set's names are its content's, so other bytes under one are a broken upload.
      throw new Error(
        `${tag} holds ${file} with ${held} bytes, not the set's ${size}: delete it with ` +
          `\`gh release delete-asset ${tag} ${file} --repo ${repo} --yes\` and rerun`,
      );
    }
  }
  if (upload.length === 0) {
    console.log(`${tag} already holds every file of set ${set.set}`);
  } else {
    // Never --clobber, which deletes a file before replacing it.
    const sent = await run(GH, ["release", "upload", tag, ...upload, "--repo", repo]);
    if (sent.status !== 0) {
      throw new Error(`gh release upload exited ${sent.status}; rerun to finish the set`);
    }
  }
  const base = set.location.baseUrl;
  const read = await vidtk(["check", base, "--manifest", set.manifest, "--settings", scenario], {
    env,
  });
  if (read.status !== 0) {
    throw new Error(`${base} does not serve set ${set.set} whole, so the README is unchanged`);
  }
  const embedded = await vidtk(
    [
      "embed",
      base,
      "--manifest",
      set.manifest,
      "--write",
      "--release",
      tag,
      "--settings",
      scenario,
    ],
    { env },
  );
  if (embedded.status !== 0) {
    throw new Error(`vidtk embed exited ${embedded.status}`);
  }
  console.log(`commit README.md and ${set.declaration} together`);
}

/**
 * Read every committed demo set back from its host, all of its files or none.
 * @returns {Promise<number>} vidtk's exit status
 */
async function checkRelease() {
  const scenario = path.join(SCENARIOS, DEMOS[README_DEMO].scenario);
  const env = { ...process.env, METABROWSER_DEMO_URL: CHECK_URL };
  const { status } = await vidtk(["check", "--remote", "--settings", scenario], { env });
  return status;
}

/**
 * Re-render, deliver, and re-verify an existing take in attic/gui-demo/NAME without
 * re-filming, via `vidtk make --from`. Useful for iterating on studio stage framing,
 * overlays, or delivery settings.
 * @param {string} name @param {string[]} args
 */
async function rerender(name, args) {
  const demo = DEMOS[name];
  if (demo === undefined) {
    throw new Error(`no demo "${name}"; the demos are ${Object.keys(DEMOS).join(", ")}`);
  }
  const scenario = path.join(SCENARIOS, demo.scenario);
  const stem = scenarioStem(demo.scenario);
  const out = path.join(OUT, name);
  const take = path.join(out, `${stem}.take`);
  if (!fs.existsSync(path.join(take, "track.jsonl"))) {
    throw new Error(`no existing take at ${take}: run \`make demo DEMO=${name}\` first`);
  }
  const env = { ...process.env, METABROWSER_DEMO_URL: CHECK_URL };
  const { status } = await vidtk(
    [
      "make",
      scenario,
      "--from",
      take,
      ...setFlags(demo.set),
      ...demo.deliver,
      "--out",
      out,
      ...args,
    ],
    { env },
  );
  writeReviewPage(DEMOS);
  process.exitCode = status;
}

const isMain =
  process.argv[1] !== undefined && path.resolve(process.argv[1]) === path.resolve(HERE, "demo.mjs");

if (isMain) {
  const argv = process.argv.slice(2);
  try {
    if (argv[0] === "--vidtk") {
      process.exitCode = (await vidtk(argv.slice(1))).status;
    } else if (argv[0] === "--check") {
      await checkAll();
    } else if (argv[0] === "--render" && argv[1] !== undefined && !argv[1].startsWith("-")) {
      const rest = argv.slice(2);
      await rerender(argv[1], rest[0] === "--" ? rest.slice(1) : rest);
    } else if (argv[0] === "--review") {
      const rest = argv.slice(1);
      const serve = rest.includes("--serve");
      const portIndex = rest.indexOf("--port");
      const port = portIndex >= 0 && rest[portIndex + 1] ? Number(rest[portIndex + 1]) : undefined;
      if (serve) {
        const started = await serveReviewPage(DEMOS, port);
        console.log(`review gallery serving at ${started.url} (Ctrl+C to stop)`);
      } else {
        const written = writeReviewPage(DEMOS);
        console.log(`wrote ${written}`);
      }
    } else if (argv[0] === "--check-ui" && argv[1] !== undefined && !argv[1].startsWith("-")) {
      await make(argv[1], argv.slice(2), true);
    } else if (argv[0] === "--prepare" && argv[1] !== undefined && !argv[1].startsWith("-")) {
      const rest = argv.slice(2);
      await prepare(argv[1], rest[0] === "--" ? rest.slice(1) : rest);
    } else if (argv[0] === "--release" && argv.length === 1) {
      await release();
    } else if (argv[0] === "--check-release" && argv.length === 1) {
      process.exitCode = await checkRelease();
    } else if (argv[0] === undefined || argv[0].startsWith("-")) {
      throw new Error(
        `usage: demo.mjs --vidtk ARGS... | --check | --render NAME [-- VIDTK_ARGS...] |\n` +
          `       --review [--serve] [--port PORT] | --prepare NAME [-- PREPARE_ARGS...] |\n` +
          `       --release | --check-release |\n` +
          `       NAME [--setup] [--github live|cache] [-- VIDTK_ARGS...]\n` +
          `demos: ${Object.keys(DEMOS).join(", ")}\n` +
          `UI check: demo.mjs --check-ui NAME [--setup] [--github live|cache]`,
      );
    } else {
      await make(argv[0], argv.slice(1));
    }
  } catch (error) {
    console.error(/** @type {Error} */ (error).message);
    process.exit(2);
  }
}
