import assert from "node:assert/strict";
import { cpuSnapshot, gateClock, createFullRunner, sha256, stockSha } from "./quiet-boundary.mjs";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync, spawn } from "node:child_process";
const root = process.cwd();
const evidence = path.join(process.env.NATIVE_FINAL, "evidence");
const gateOutput = path.join(process.env.NATIVE_FINAL, "gate-output");
const readJson = (file) => JSON.parse(fs.readFileSync(file));
const host = readJson(path.join(evidence, "approved-host.json"));
const source = readJson(path.join(evidence, "product-pins.json")).native_commit;
fs.mkdirSync(evidence, { recursive: true });
function command(file, args) {
  return execFileSync(file, args, { encoding: "utf8", timeout: 120000 }).trim();
}
function snapshot(label) {
  const commands = [
    ["os", "sw_vers", []],
    ["xcode", "xcodebuild", ["-version"]],
    ["swift", "swift", ["--version"]],
    ["power", "pmset", ["-g", "custom"]],
    ["powerSource", "pmset", ["-g", "batt"]],
    ["display", "system_profiler", ["SPDisplaysDataType", "-json"]],
    [
      "foreground",
      "osascript",
      [
        "-e",
        'tell application "System Events" to get name of first application process whose frontmost is true',
      ],
    ],
    ["disk", "df", ["-h", root]],
    ["chrome", process.env.CHROME_BIN, ["--version"]],
  ];
  const result = {
    label,
    at: new Date().toISOString(),
    cpu: os.cpus()[0]?.model,
    cores: os.cpus().length,
    memory: os.totalmem(),
    load: os.loadavg(),
    commands: {},
  };
  for (const [name, file, args] of commands) {
    try {
      result.commands[name] = { output: command(file, args) };
    } catch (error) {
      result.commands[name] = { error: String(error) };
    }
  }
  fs.writeFileSync(path.join(evidence, label + ".json"), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
}
function admitted(samples) {
  assert.equal(samples.length, 2, "pilot must measure both engines once");
  assert.deepEqual(new Set(samples.map((s) => s.engine)), new Set(["chrome", "webkit"]));
  for (const sample of samples) {
    assert.equal(sample.error, null, "pilot sample failed");
    assert.equal(sample.screen_locked, false, "screen locked");
    const engine = sample.record?.engine;
    if (sample.engine === "chrome") {
      assert.equal(engine?.product, host.runtime.product);
      assert.equal(engine?.revision, host.runtime.revision);
    } else assert.equal(engine?.webkit_bundle_version, host.webkit);
    const env = sample.record?.environment;
    assert.equal(env?.visibility, "visible", "page not initially visible");
    assert.equal(env?.visibility_at_end, "visible", "page not visible at completion");
    assert.deepEqual(env?.viewport, { width: 1200, height: 820 }, "viewport differs from protocol");
    assert(
      Number.isFinite(env?.frame_interval_ms) && env.frame_interval_ms > 0,
      "no frame cadence",
    );
    assert(
      Number.isFinite(env?.device_pixel_ratio) && env.device_pixel_ratio > 0,
      "no pixel ratio",
    );
  }
  assert.equal(
    samples[0].record.environment.device_pixel_ratio,
    samples[1].record.environment.device_pixel_ratio,
    "pixel ratios differ",
  );
}
assert.equal(command("git", ["rev-parse", "HEAD"]), source);
assert.equal(command("git", ["status", "--porcelain", "--untracked-files=no"]), "");
const runtime = command(process.env.FINAL_METAB, ["--version"]);
snapshot("host-before");
const swiftProbe = [
  "import AppKit",
  "import Foundation",
  'let value: [String: Any] = ["lowPowerMode": ProcessInfo.processInfo.isLowPowerModeEnabled,',
  '"screens": NSScreen.screens.map { screen in ["width": screen.visibleFrame.width, "height": screen.visibleFrame.height, "scale": screen.backingScaleFactor] }]',
  "let data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])",
  "print(String(decoding: data, as: UTF8.self))",
].join("\n");
const gui = JSON.parse(command("swift", ["-e", swiftProbe]));
fs.writeFileSync(path.join(evidence, "gui.json"), JSON.stringify(gui, null, 2));
assert.equal(gui.lowPowerMode, false, "Low Power Mode prevents the normal-conditions rerun");
assert(
  gui.screens.some((s) => s.width >= 1200 && s.height >= 842),
  "no visible display can contain the protocol window",
);
assert.equal(
  fs.statSync("/dev/console").uid,
  process.getuid(),
  "runner is not the console session",
);
command("launchctl", ["print", "gui/" + process.getuid()]);
let activeChild;
process.on("SIGTERM", () => activeChild?.kill("SIGTERM"));
process.on("SIGINT", () => activeChild?.kill("SIGINT"));
async function runGate(name, extra, limit) {
  const directory = path.join(gateOutput, name);
  const log = fs.openSync(path.join(evidence, name + ".log"), "w");
  const full = name === "full";
  const stockFile = "apps/macos/webkit-gate/run.mjs";
  const runFile = full ? "apps/macos/webkit-gate/run-quiet-control.mjs" : stockFile;
  if (full) {
    const staged = createFullRunner(fs.readFileSync(stockFile, "utf8"));
    fs.writeFileSync(runFile, staged, {flag:"wx"});
    fs.writeFileSync(path.join(evidence,"full-runner-identity.json"), JSON.stringify({
      stock_sha256:stockSha, control_sha256:sha256(staged), source_commit:source,
      prior_run:47486675451, measurement:"one common full post-setup quiet boundary",
    }, null, 2));
  }
  const child = spawn(
    process.execPath,
    [
      runFile,
      "--metab",
      process.env.FINAL_METAB,
      ...extra,
      "--out",
      directory,
    ],
    { stdio: full ? ["ignore", "pipe", "pipe", "ipc"] : ["ignore", "pipe", "pipe"] },
  );
  activeChild = child;
  const write = (data) => {
    fs.writeSync(log, data);
    process.stdout.write(data);
  };
  child.stdout.on("data", write);
  child.stderr.on("data", write);
  const foreground = setInterval(() => {
    let active;
    try {
      active = execFileSync(
        "osascript",
        [
          "-e",
          'tell application "System Events" to get name of first application process whose frontmost is true',
        ],
        { encoding: "utf8", timeout: 3000 },
      ).trim();
    } catch (error) {
      active = String(error);
    }
    fs.appendFileSync(
      path.join(evidence, name + "-foreground.jsonl"),
      JSON.stringify({ at: new Date().toISOString(), foreground: active, load: os.loadavg(), ...(full ? cpuSnapshot() : {}) }) +
        "\n",
    );
  }, 10000);
  let deadline = false;
  const timer = gateClock(limit, () => {
    deadline = true;
    child.kill("SIGTERM");
  });
  if (full) child.on("message", msg => timer.notice(msg));
  const code = await new Promise((resolve, reject) => {
    child.on("error", reject);
    child.on("exit", (code, signal) => resolve(signal ?? code));
  }).finally(() => {
    clearInterval(foreground);
    timer.stop();
    fs.closeSync(log);
    if (full) fs.unlinkSync(runFile);
    activeChild = undefined;
  });
  assert(!deadline, name + " exceeded its deadline; partial evidence retained");
  assert.equal(code, 0, name + " harness process failed");
  if (full) assert(timer.resumed(), "post-setup admission was not completed");
  return directory;
}
const pilot = await runGate(
  "pilot",
  ["--pairs", "1", "--warmup", "0", "--cases", "clamp"],
  8 * 60 * 1000,
);
const pilotSamples = fs
  .readFileSync(path.join(pilot, "samples.jsonl"), "utf8")
  .trim()
  .split("\n")
  .map(JSON.parse);
admitted(pilotSamples);
fs.writeFileSync(
  path.join(evidence, "pilot-admission.json"),
  JSON.stringify(
    {
      accepted: true,
      samples: pilotSamples.map((s) => ({ engine: s.engine, environment: s.record.environment })),
      explanation:
        "Both real engines rendered visible pages at the same viewport and pixel ratio; GUI console owned by runner, Low Power Mode off.",
    },
    null,
    2,
  ),
);
console.log(
  "Host prerequisites proved. Starting all cases with five measured pairs and one warm-up pair.",
);
const full = await runGate("full", ["--pairs", "5", "--warmup", "1"], 45 * 60 * 1000);
snapshot("host-after");
const results = JSON.parse(fs.readFileSync(path.join(full, "summary.json"), "utf8"));
assert.equal(results.meta.pairs, 5);
assert(results.meta.finished, "measurement did not finish");
assert.deepEqual(results.meta.cases, host.cases);
assert.equal(results.meta.macos, host.macos);
assert.equal(results.meta.webkit, host.webkit);
assert.equal(results.meta.machine, host.machine);
assert.equal(results.meta.cores, host.cores);
assert.equal(results.meta.metab, runtime);
assert.equal(results.meta.commit, source.slice(0, 12));
assert.deepEqual(
  results.summary.map((s) => s.case),
  results.meta.cases,
);
const errors = [];
const fullSamples = fs
  .readFileSync(path.join(full, "samples.jsonl"), "utf8")
  .trim()
  .split("\n")
  .map(JSON.parse);
const samplePairs = new Map();
assert.equal(fullSamples.length, host.cases.length * 12);
for (const sample of fullSamples) {
  const key = sample.case + ":" + sample.warmup + ":" + sample.pair;
  samplePairs.set(key, [...(samplePairs.get(key) ?? []), sample]);
}
for (const caseName of host.cases) {
  for (const index of [null, 0, 1, 2, 3, 4])
    assert.ok(
      samplePairs.has(caseName + ":" + (index === null) + ":" + index),
      "missing stock pair " + caseName,
    );
}
for (const [key, samples] of samplePairs) {
  try {
    admitted(samples);
  } catch (error) {
    errors.push(key + ": inadmissible environment: " + error);
  }
}
for (const item of results.summary) {
  if (item.pairs !== 5 || item.expected_pairs !== 5) errors.push(item.case + ": wrong pair count");
  if (!item.complete) errors.push(item.case + ": incomplete");
  if (item.failures.length) errors.push(...item.failures.map((x) => item.case + ": " + x));
  if (item.diagnostic) continue;
  for (const row of item.rows) {
    if (row.gated && row.verdict !== "pass" && row.verdict !== "under 5 ms")
      errors.push(item.case + " / " + row.name + ": " + row.verdict);
  }
}
fs.writeFileSync(
  path.join(evidence, "case-verdicts.json"),
  JSON.stringify(
    {
      passed: errors.length === 0,
      errors,
      source,
      runtime,
      cases: results.summary.map(({ case: name, diagnostic, complete, pairs, failures, rows }) => ({
        name,
        diagnostic,
        complete,
        pairs,
        failures,
        passed: !errors.some(error => error.startsWith(name + ":") || error.startsWith(name + " / ")),
        rows,
      })),
    },
    null,
    2,
  ),
);
console.log(JSON.stringify({ passed: errors.length === 0, errors }, null, 2));
const checks = await runGate("checks", ["--checks"], 10 * 60 * 1000);
assert.deepEqual(readJson(path.join(checks, "checks.json")).failures, []);
if (errors.length) process.exitCode = 1;
