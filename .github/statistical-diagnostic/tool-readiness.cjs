"use strict";
// Setup-only admission. Preserve the complete display string while checking its version.
const fs = require("node:fs"), cp = require("node:child_process"), assert = require("node:assert/strict");
const pins = require("./pins.json");
function semanticVersion(tool, stdout) {
  const text = stdout.trim();
  if (tool === "node") return /^v(\d+\.\d+\.\d+)$/.exec(text)?.[1] ?? null;
  if (tool === "uv") return /^uv (\d+\.\d+\.\d+)(?: \([^()\r\n]+\))?$/.exec(text)?.[1] ?? null;
  throw new Error("Unsupported readiness tool: " + tool);
}
function captureVersions(output, run = (tool, args) => cp.spawnSync(tool, args, {encoding: "utf8", timeout: 10000})) {
  const checks = [];
  for (const [tool, expected] of [["node", pins.runtime.node.slice(1)], ["uv", pins.runtime.uv]]) {
    const result = run(tool, ["--version"]), stdout = result.stdout ?? "", stderr = result.stderr ?? "";
    fs.writeFileSync(output + `.${tool}.stdout`, stdout, {flag: "wx"});
    fs.writeFileSync(output + `.${tool}.stderr`, stderr, {flag: "wx"});
    const observed = semanticVersion(tool, stdout);
    checks.push({tool, command: [tool, "--version"], expected, observed, full_stdout: stdout, full_stderr: stderr,
      exit_status: result.status ?? null, signal: result.signal ?? null, error: result.error ? String(result.error) : null,
      admitted: result.status === 0 && !result.error && observed === expected});
  }
  const receipt = {schema: "cli0170-tool-readiness/v1", status: checks.every(check => check.admitted) ? "verified" : "refused", checks};
  fs.writeFileSync(output, JSON.stringify(receipt, null, 2) + "\n", {flag: "wx"});
  return receipt;
}
if (require.main === module) {
  assert.equal(process.argv.length, 3, "Usage: node tool-readiness.cjs NEW_RECEIPT.json");
  const receipt = captureVersions(process.argv[2]);
  process.stdout.write(JSON.stringify(receipt) + "\n");
  if (receipt.status !== "verified") process.exitCode = 1;
}
module.exports = {semanticVersion, captureVersions};
