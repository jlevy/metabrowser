"use strict";
const fs = require("node:fs"), path = require("node:path"), cp = require("node:child_process"), os = require("node:os"), assert = require("node:assert/strict");
const {sha} = require("./campaign.cjs"), pins = require("./pins.json");
function main(support, shard) {
  const evidence = path.join(support, "evidence"), root = path.join(support, "held");
  const counts = fs.readFileSync(path.join(evidence, "count.txt"), "utf8");
  const files = Number(counts.match(/^files\s+([\d,]+)/m)?.[1].replaceAll(",", "")), dirs = Number(counts.match(/^dirs\s+([\d,]+)/m)?.[1].replaceAll(",", ""));
  assert.equal(files, pins.visible_files); assert.equal(dirs, pins.visible_dirs);
  const browser = JSON.parse(fs.readFileSync(path.join(evidence, "browser-identity.json"))); assert.equal(browser.status, "verified");
  const locks = Object.fromEntries(["uv.lock", "uv.toml", "package-lock.json"].map(p => [p, sha(fs.readFileSync(path.join(root, p)))]));
  for (const [p, expected] of Object.entries(pins.source_runtime)) assert.equal(sha(fs.readFileSync(path.join(root, p))), expected, "Runtime input differs: " + p);
  const result = {runner_id: `${process.env.GITHUB_RUN_ID}:${process.env.GITHUB_RUN_ATTEMPT}:${process.env.GITHUB_JOB}:${shard}`,
    runner_name: process.env.RUNNER_NAME, shard_id: shard, architecture: process.arch, logical_cpus: os.cpus().length,
    driver_commit: process.env.GITHUB_SHA, launcher_sha256: sha(fs.readFileSync(path.join(__dirname, "campaign.cjs"))),
    cpu_model: [...new Set(os.cpus().map(c => c.model))].join(";"), kernel: os.release(), os_release: fs.readFileSync("/etc/os-release", "utf8"),
    image_os: process.env.ImageOS, image_version: process.env.ImageVersion, node: process.version,
    uv: cp.execFileSync("uv", ["--version"], {encoding: "utf8"}).trim(), python: fs.readFileSync(path.join(evidence, "python-identity.txt"), "utf8").trim(),
    chrome: Object.fromEntries(Object.keys(pins.browser).map(k => [k, browser.browser[k]])), locks, lock_sha256: locks["uv.lock"],
    capture_sha256: sha(fs.readFileSync(path.join(__dirname, "inputs/capture-browser.js"))),
    corpus: {visible_files: files, visible_dirs: dirs, projects: pins.projects, recipe_sha256: pins.source_runtime["devtools/bench_serving.py"]}};
  fs.writeFileSync(path.join(evidence, "host-identity.json"), JSON.stringify(result, null, 2) + "\n", {flag: "wx"});
}
if (require.main === module) {assert.equal(process.argv.length, 4); main(...process.argv.slice(2));}
module.exports = {main};
