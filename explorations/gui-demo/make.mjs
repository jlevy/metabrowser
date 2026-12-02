// The whole pipeline in one command, from one scenario file: setup when the demo cache is
// missing, then a filmed take, the render, and the checks. It stops at the first step that
// fails, so a video that fails `verify` is left beside its verdict rather than passed off
// as good. A failed `verify` is the start of the review, not the end of the run: README.md,
// "Review a Take", says how each failure is traced and fixed.
//
//   node explorations/gui-demo/make.mjs [SCENARIO] [--check] [--setup] [--github live|cache]
//     [--backend chrome|macos] [--camera NAME] [--frame | --no-frame]
//     [--overlays | --no-overlays] [--out NAME]
//
// The scenario's `video:` block says how the video is made (scenarios/README.md), so the
// scenario file alone regenerates its video; each flag overrides one field of the block
// for one run. With no SCENARIO the quick click-through is made.
// `--check` validates the scenario and its target references, prints what it would make,
// and starts no browser or host. `--setup` refills the demo cache even when one is kept,
// which a scenario that opens a pull request the cache lacks needs. Each step is its own
// script, so any one of them can be rerun alone (README.md, "Run It").
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { checkScenario, summarize } from "./core/check.mjs";
import { loadScenario, resolveVideo, stillPath } from "./core/scenario.mjs";
import { CORPUS, HERE, OUT, REPO } from "./corpus.mjs";
import { RENDER_BOUND_MS } from "./render.mjs";
import { SETUP_BOUND_MS } from "./setup.mjs";
import { option, positional, TAKE_BOUND_MS, videoOverrides } from "./take.mjs";
import { VERIFY_BOUND_MS } from "./verify.mjs";

// Each step runs under its own script's bound (lifecycle.mjs, `runBounded`), which stops
// what the script started and exits. make.mjs gives a step that bound and this much more,
// for those stops: up to 5 s each for the demo server and the native host to exit before
// they are killed (corpus.mjs SERVER_EXIT_MS, host.mjs `close`), and Chrome's close. A
// step still running then is sent SIGTERM, whose handler runs the same stops.
const STOP_GRACE_MS = 30000;
/** Each step's bound. */
const BOUND_MS = /** @type {Record<string, number>} */ ({
  "setup.mjs": SETUP_BOUND_MS,
  "take.mjs": TAKE_BOUND_MS,
  "render.mjs": RENDER_BOUND_MS,
  "verify.mjs": VERIFY_BOUND_MS,
});

const argv = process.argv.slice(2);
const file = path.resolve(positional(argv) ?? path.join(HERE, "scenarios/quick.md"));
const github = option(argv, "--github", "live");

/** @type {import("./core/scenario.mjs").Video} */
let video;
/** @type {import("./core/scenario.mjs").Loaded} */
let loaded;
/** @type {string | null} the still's PNG, or null for a video */
let stillFile;
try {
  loaded = loadScenario(file, { DEMO_CORPUS: CORPUS });
  video = resolveVideo(file, loaded.scenario.video, videoOverrides(argv, "--out"));
  stillFile = video.still === null ? null : stillPath(REPO, video.still);
  if (github !== "live" && github !== "cache") {
    throw new Error(`--github is live or cache, not "${github}"`);
  }
  const problems = checkScenario(loaded, video.backend);
  if (problems.length > 0) {
    throw new Error(
      `${path.relative(process.cwd(), file)} has problems:\n  ${problems.join("\n  ")}`,
    );
  }
} catch (error) {
  console.error(/** @type {Error} */ (error).message);
  process.exit(1);
}

const take = path.join(OUT, "takes", video.output);
const out = path.join(OUT, video.output);

if (argv.includes("--check")) {
  const summary = summarize(loaded, video.backend);
  const lines = [
    `scenario: ${path.relative(process.cwd(), file)} ("${loaded.scenario.title}")`,
    `targets:  ${path.relative(process.cwd(), loaded.mapFile)}, every reference found`,
    `steps:    ${summary.steps} on ${video.backend}; ${summary.captions} captions, ` +
      `${summary.zooms} zooms, ${summary.chapters.length} chapters` +
      (summary.chapters.length === 0 ? "" : ` (${summary.chapters.join(", ")})`),
    `backend:  ${video.backend}`,
    `camera:   ${video.camera}${video.backend === "macos" ? (video.frame ? " (macOS window frame)" : " (web content only)") : ""}`,
    `output:   ${path.relative(process.cwd(), stillFile ?? `${out}.mp4`)}`,
    `length:   at least ${summary.minSeconds} s (lead-in, holds, typing, tail; waits add more)`,
    "check ok",
  ];
  console.log(lines.join("\n"));
  process.exit(0);
}

const withScenario = ["--scenario", file];

/** @type {[string, string[]][]} */
const steps = [];
if (argv.includes("--setup") || !fs.existsSync(path.join(OUT, "kept-cache"))) {
  steps.push(["setup.mjs", withScenario]);
}
steps.push([
  "take.mjs",
  [
    file,
    "--backend",
    video.backend,
    "--camera",
    video.camera,
    ...(video.backend === "macos" ? [video.frame ? "--frame" : "--no-frame"] : []),
    video.overlays ? "--overlays" : "--no-overlays",
    "--github",
    github,
    "--out",
    take,
  ],
]);
if (stillFile === null) {
  steps.push(["render.mjs", ["--take", take, "--out", out]]);
  steps.push(["verify.mjs", ["--take", take, "--out", out]]);
} else {
  steps.push(["render.mjs", ["--take", take, "--still", stillFile]]);
  steps.push(["verify.mjs", ["--take", take, "--out", out, "--still", stillFile]]);
}

for (const [script, args] of steps) {
  console.log(
    `>> node ${path.relative(process.cwd(), path.join(HERE, script))} ${args.join(" ")}`.trim(),
  );
  const result = spawnSync(process.execPath, [path.join(HERE, script), ...args], {
    stdio: "inherit",
    timeout: BOUND_MS[script] + STOP_GRACE_MS,
  });
  if (result.status !== 0) {
    const why = result.error === undefined ? "" : `, ${result.error.message}`;
    console.error(`${script} failed (exit ${result.status ?? result.signal}${why}); stopping`);
    if (script === "verify.mjs") {
      console.error(
        'each failure is a defect to trace and fix in the app: README.md, "Review a Take"',
      );
    }
    process.exit(result.status ?? 1);
  }
}
console.log(
  stillFile === null
    ? `video: ${path.relative(process.cwd(), `${out}.mp4`)}`
    : `still: ${path.relative(process.cwd(), stillFile)}`,
);
