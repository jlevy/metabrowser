// The whole pipeline in one command: setup when the demo cache is missing, then a filmed
// take, the render, and the checks. It stops at the first step that fails, so a video that
// fails `verify` is left beside its verdict rather than passed off as good.
//
//   node explorations/gui-demo/make.mjs [--backend chrome|macos] [--scenario FILE]
//     [--github live|cache] [--setup]
//
// `--backend macos` films the app's web view in the native host with the snapshot camera
// and writes quick-webkit.mp4; the default films headless Chrome and writes
// quick-chrome.mp4.
// `--setup` refills the demo cache even when one is kept, which a scenario that opens a
// pull request the cache lacks needs. Each step is its own script, so any one of them can
// be rerun alone (README.md, "Run It").
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { HERE, OUT } from "./corpus.mjs";

const argv = process.argv.slice(2);
/** @param {string} name */
const value = (name) => {
  const at = argv.indexOf(name);
  return at >= 0 ? argv[at + 1] : undefined;
};
const scenario = value("--scenario");
const github = value("--github") ?? "live";
const backend = value("--backend") ?? "chrome";
const name = backend === "macos" ? "quick-webkit" : "quick-chrome";
const take = path.join(OUT, "takes", name);
const out = path.join(OUT, name);
const withScenario = scenario === undefined ? [] : ["--scenario", scenario];

/** @type {[string, string[]][]} */
const steps = [];
if (argv.includes("--setup") || !fs.existsSync(path.join(OUT, "kept-cache"))) {
  steps.push(["setup.mjs", withScenario]);
}
const camera = backend === "macos" ? "snapshot" : "jpeg";
steps.push([
  "take.mjs",
  [...withScenario, "--backend", backend, "--camera", camera, "--github", github, "--out", take],
]);
steps.push(["render.mjs", ["--take", take, "--out", out]]);
steps.push(["verify.mjs", ["--take", take, "--out", out]]);

for (const [script, args] of steps) {
  console.log(
    `>> node ${path.relative(process.cwd(), path.join(HERE, script))} ${args.join(" ")}`.trim(),
  );
  const result = spawnSync(process.execPath, [path.join(HERE, script), ...args], {
    stdio: "inherit",
  });
  if (result.status !== 0) {
    console.error(`${script} failed (exit ${result.status ?? result.signal}); stopping`);
    process.exit(result.status ?? 1);
  }
}
console.log(`video: ${path.relative(process.cwd(), `${out}.mp4`)}`);
