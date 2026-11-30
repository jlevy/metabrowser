// The whole pipeline in one command: setup when the demo cache is missing, then a filmed
// take, the render, and the checks. It stops at the first step that fails, so a video that
// fails `verify` is left beside its verdict rather than passed off as good.
//
//   node explorations/gui-demo/make.mjs [--scenario FILE] [--github live|cache] [--setup]
//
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
const withScenario = scenario === undefined ? [] : ["--scenario", scenario];

/** @type {[string, string[]][]} */
const steps = [];
if (argv.includes("--setup") || !fs.existsSync(path.join(OUT, "kept-cache"))) {
  steps.push(["setup.mjs", withScenario]);
}
steps.push(["take.mjs", [...withScenario, "--camera", "jpeg", "--github", github]]);
steps.push(["render.mjs", []]);
steps.push(["verify.mjs", []]);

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
console.log(`video: ${path.relative(process.cwd(), path.join(OUT, "quick-chrome.mp4"))}`);
