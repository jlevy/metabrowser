"use strict";
const fs = require("node:fs"), path = require("node:path"), crypto = require("node:crypto"), assert = require("node:assert/strict");
const root = __dirname, hash = bytes => crypto.createHash("sha256").update(bytes).digest("hex");
function replaceOnce(text, anchor, replacement) {
  assert.equal(text.split(anchor).length, 2, "Transformation anchor must occur exactly once");
  return text.replace(anchor, replacement);
}
function prepare() {
  const provenance = require("./source-provenance.json"), output = {};
  for (const [name, digest] of Object.entries(provenance.copied)) {
    const bytes = fs.readFileSync(path.join(root, "inputs", name));
    assert.equal(hash(bytes), digest, "Authenticated input changed: " + name);
    output[name] = bytes;
  }
  const traceName = "prepared/frame-trace-hook.cjs", runName = "calibration/run.cjs";
  output[traceName] = Buffer.from(replaceOnce(output[traceName].toString(),
    'const CATEGORIES = ["devtools.timeline", "blink.user_timing", "latency"];',
    'const CATEGORIES = ["devtools.timeline", "blink.user_timing", "latency", "cc"];'));
  let runner = output[runName].toString();
  runner = replaceOnce(runner, 'const liveGroups = new Set();',
    'const sourceClock = require("../source-clock.cjs");\nconst liveGroups = new Set();');
  runner = replaceOnce(runner, 'record.analysis = analyze(stem); write(stem + ".analysis.json", record.analysis);',
    'record.analysis = analyze(stem); write(stem + ".analysis.json", record.analysis);\n        record.source_clock = sourceClock.read(stem, record.analysis); write(stem + ".source-clock.json", record.source_clock);');
  runner = replaceOnce(runner, 'manifest.verdict = compare(...manifest.captures.map(row => row.analysis));',
    'manifest.verdict = compare(...manifest.captures.map(row => row.analysis));\n    manifest.source_clock_verdict = sourceClock.compare(...manifest.captures.map(row => row.source_clock));\n    write(path.join(options.output, "source-clock-verdict.json"), manifest.source_clock_verdict);');
  output[runName] = Buffer.from(runner);
  for (const [name, bytes] of Object.entries(output)) {
    const file = path.join(root, name); fs.mkdirSync(path.dirname(file), {recursive: true});
    if (fs.existsSync(file)) assert.equal(hash(fs.readFileSync(file)), hash(bytes), "Derived file differs: " + name);
    else fs.writeFileSync(file, bytes, {flag: "wx"});
  }
  const dependencies = Object.fromEntries(Object.entries(output).filter(([name]) => name !== "calibration/smoke.cjs")
    .map(([name, bytes]) => [path.relative("calibration", name), hash(bytes)]));
  dependencies["../source-clock.cjs"] = hash(fs.readFileSync(path.join(root, "source-clock.cjs")));
  const file = path.join(root, "calibration/dependencies.json"), bytes = JSON.stringify(dependencies, null, 2) + "\n";
  if (fs.existsSync(file)) assert.equal(fs.readFileSync(file, "utf8"), bytes, "Frozen runtime dependencies changed");
  else fs.writeFileSync(file, bytes, {flag: "wx"});
  return {source_run: provenance.source_run, authenticated_inputs: Object.keys(output).length,
    changed_runtime_files: [traceName, runName], unchanged_capture_schedule_analysis_cleanup: true};
}
if (require.main === module) process.stdout.write(JSON.stringify(prepare()) + "\n");
module.exports = {prepare, replaceOnce};
