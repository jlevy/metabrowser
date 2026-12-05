"use strict";
const fs = require("node:fs"), path = require("node:path"), cp = require("node:child_process"), crypto = require("node:crypto"), assert = require("node:assert/strict");
const {stopOwnedGroup} = require("./cleanup.cjs"), {analyze, compare} = require("./analyze.cjs");
const write = (file, value) => fs.writeFileSync(file, JSON.stringify(value, null, 2) + "\n", {flag: "wx"});
const sourceClock = require("../source-clock.cjs");
const liveGroups = new Set();
let activeStem = null;
let cancelled = false;
function parse(argv) {
  const result = {};
  for (let i = 0; i < argv.length; i += 2) {assert.ok(["--chrome", "--python", "--output"].includes(argv[i]) && argv[i + 1] && !result[argv[i].slice(2)]); result[argv[i].slice(2)] = path.resolve(argv[i + 1]);}
  for (const key of ["chrome", "python", "output"]) assert.ok(result[key], "Usage: node run.cjs --chrome FILE --python FILE --output NEW_DIR");
  return result;
}
async function command(executable, args, log) {
  assert.ok(!cancelled, "Calibration cancelled; no further process may launch");
  const out = fs.openSync(log + ".stdout", "wx"), err = fs.openSync(log + ".stderr", "wx");
  const child = cp.spawn(executable, args, {detached: true, stdio: ["ignore", out, err], env: {...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONPATH: ""}});
  if (child.pid) liveGroups.add(child.pid);
  fs.closeSync(out); fs.closeSync(err);
  let timer;
  const done = new Promise(resolve => {child.once("error", error => resolve({error: String(error)})); child.once("close", (code, signal) => resolve({code, signal}));});
  const result = await Promise.race([done, new Promise(resolve => {timer = setTimeout(() => resolve({timeout: true}), 60000);})]);
  clearTimeout(timer); const launcherCleanup = await stopOwnedGroup(child.pid); liveGroups.delete(child.pid);
  return {...result, launcher_cleanup: launcherCleanup};
}
async function main(options) {
  assert.equal(process.platform, "linux"); assert.equal(process.arch, "x64"); assert.equal(process.version, "v24.18.0");
  for (const key of ["TMPDIR", "UV_CACHE_DIR", "CARGO_TARGET_DIR"]) assert.ok(process.env[key]);
  assert.ok(!fs.existsSync(options.output)); fs.mkdirSync(options.output, {recursive: true});
  for (const [signal, code] of [["SIGINT", 130], ["SIGTERM", 143]]) process.once(signal, () => {
    cancelled = true;
    void (async () => {
      const cleanup = [];
      if (activeStem && fs.existsSync(activeStem + ".process.json")) {
        try {cleanup.push(await stopOwnedGroup(JSON.parse(fs.readFileSync(activeStem + ".process.json")).chrome_pid));}
        catch (error) {cleanup.push({error: String(error)});}
      }
      for (const pid of liveGroups) {try {cleanup.push(await stopOwnedGroup(pid));} catch (error) {cleanup.push({pid, error: String(error)});}}
      write(path.join(options.output, "interrupted.json"), {signal, cleanup, evidence_preserved: true}); process.exit(code);
    })();
  });
  for (const [relative, digest] of Object.entries(require("./dependencies.json"))) {
    const actual = crypto.createHash("sha256").update(fs.readFileSync(path.resolve(__dirname, relative))).digest("hex"); assert.equal(actual, digest, "Frozen dependency changed: " + relative);
  }
  const manifest = {schema: "post-move-calibration-run/v1", conditions: ["stock", "dephased"], captures: [], diagnostic_only: true, status: "started"};
  const uv = args => ["run", "--no-project", "--offline", "--python", options.python, "python", ...args];
  try {
    const identity = await command("uv", uv(["-c", "import sys; assert sys.version_info[:3] == (3,13,14); print(sys.version)"]), path.join(options.output, "python-identity")); assert.equal(identity.code, 0); assert.ok(identity.launcher_cleanup.group_gone);
    for (const condition of manifest.conditions) {
      const stem = path.join(options.output, condition);
      activeStem = stem;
      const result = await command("xvfb-run", ["-a", "-s", "-screen 0 1920x1200x24", process.execPath, path.join(__dirname, "capture.cjs"), options.chrome, stem, condition], stem + "-capture");
      // Even an operational failure must not erase a completed capture or cause a replacement.
      if (fs.existsSync(stem + ".process.json")) {const processRecord = JSON.parse(fs.readFileSync(stem + ".process.json")); write(stem + ".runner-cleanup.json", await stopOwnedGroup(processRecord.chrome_pid));}
      const record = {condition, process: result, collected: fs.existsSync(stem + ".collected.json")}; manifest.captures.push(record);
      if (record.collected) {
        const replay = await command("uv", uv([path.resolve(__dirname, "../replay_receipts.py"), stem]), stem + "-replay"); assert.equal(replay.code, 0); assert.ok(replay.launcher_cleanup.group_gone);
        record.analysis = analyze(stem); write(stem + ".analysis.json", record.analysis);
        record.source_clock = sourceClock.read(stem, record.analysis); write(stem + ".source-clock.json", record.source_clock);
      }
      assert.equal(result.code, 0, "Capture/cleanup failed; evidence retained, no next capture or replacement");
      assert.ok(result.launcher_cleanup.group_gone, "Launcher group remains; stop before next capture");
      assert.ok(record.collected);
      activeStem = null;
    }
    manifest.verdict = compare(...manifest.captures.map(row => row.analysis));
    manifest.source_clock_verdict = sourceClock.compare(...manifest.captures.map(row => row.source_clock));
    write(path.join(options.output, "source-clock-verdict.json"), manifest.source_clock_verdict);
    manifest.status = manifest.verdict.status;
    if (manifest.status !== "phase-control-demonstrated-on-synthetic-fixture") process.exitCode = 2;
  } catch (error) {manifest.status = "stopped-operationally"; manifest.error = String(error.stack || error); process.exitCode = 1;}
  finally {write(path.join(options.output, "calibration.json"), manifest);}
}
if (require.main === module) main(parse(process.argv.slice(2))).catch(error => {process.stderr.write(String(error.stack || error) + "\n"); process.exitCode = 1;});
module.exports = {parse, command, main};
