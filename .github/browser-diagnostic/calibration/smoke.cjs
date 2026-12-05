"use strict";
const fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict"), vm = require("node:vm");
const {pulse, schedule} = require("./sequence.cjs"), {stopOwnedGroup} = require("./cleanup.cjs"), {compare} = require("./analyze.cjs");
async function main() {
  for (const file of ["sequence.cjs", "cleanup.cjs", "capture.cjs", "analyze.cjs", "run.cjs"]) new vm.Script(fs.readFileSync(path.join(__dirname, file), "utf8"));
  const warmup = fs.readFileSync(path.join(__dirname, "capture.cjs"), "utf8").match(/await driver\.evaluate\(session, `(new Promise[^`]+)`, true\)/);
  assert.ok(warmup); new vm.Script(warmup[1]);
  for (const condition of ["stock", "dephased"]) {
    let tick = 0, outstanding = 0, peak = 0;
    const rows = await pulse({condition, point: {x: 1.5, y: 1.5}, now: () => ({monotonic_ms: tick, epoch_ms: tick}),
      delay: async ms => {tick += ms;}, send: async (method, payload) => {assert.equal(method, "Input.dispatchMouseEvent"); outstanding++; peak = Math.max(peak, outstanding); tick += payload.type === "mouseMoved" ? 12 : .5; await Promise.resolve(); outstanding--;}});
    assert.equal(rows.inputs.length, 17); assert.equal(peak, 1); assert.equal(rows.status, "completed");
    assert.equal(rows.inputs.at(-1).target_monotonic_ms - rows.inputs[0].target_monotonic_ms, 4000);
    for (const row of rows.inputs) {
      assert.deepEqual(row.commands.map(c => c.type), ["mouseMoved", "mousePressed", "mouseReleased"]);
      assert.equal(row.commands[1].sent.monotonic_ms - row.commands[0].acknowledged.monotonic_ms, row.after_move_ms);
      assert.equal(row.target_lateness_ms, 0);
    }
    assert.equal(rows.inputs[0].after_move_ms, 0); assert.equal(rows.inputs.at(-1).after_move_ms, 0);
  }
  assert.throws(() => schedule("adaptive"));
  let tick = 0;
  await assert.rejects(() => pulse({condition: "stock", point: {x: 1, y: 1}, now: () => ({monotonic_ms: tick}), delay: async ms => {tick += ms + 125;}, send: async () => {}}), /Missed absolute target/);
  const esrch = () => Object.assign(new Error("gone"), {code: "ESRCH"});
  let live = true; const signals = [];
  const stopped = await stopOwnedGroup(123, {kill: (_pid, signal) => {if (!live) throw esrch(); if (signal) {signals.push(signal); live = false;}}, sleep: async () => {}});
  assert.ok(stopped.group_gone); assert.deepEqual(signals, ["SIGTERM"]);
  const persistent = await stopOwnedGroup(123, {kill: () => {}, sleep: async () => {}}); assert.equal(persistent.group_gone, false);
  const stock = {condition: "stock", count: 17, model: {status: "inferred"}, bridge_valid: true, native_click_processing_verified: true, input_resultant: .96, quartile_counts: [17, 0, 0, 0], native_click_mean_spacing_ms: 250};
  const swept = {...stock, condition: "dephased", input_resultant: .1, quartile_counts: [5, 4, 4, 4], native_click_mean_spacing_ms: 250.5};
  assert.equal(compare(stock, swept).status, "phase-control-demonstrated-on-synthetic-fixture");
  assert.equal(compare(stock, {...swept, input_resultant: .96, quartile_counts: [17, 0, 0, 0]}).status, "refused-inference");
  assert.ok(compare(stock, {...swept, native_click_mean_spacing_ms: 252}).reasons.includes("realized-mean-spacing-difference-exceeds-1ms"));
  assert.ok(compare(stock, {...swept, model: {status: "unavailable"}}).reasons.includes("dephased:frame-fit"));
  fs.writeFileSync(path.join(__dirname, "smoke.json"), JSON.stringify({status: "passed", synthetic_only: true, browser_launched: false,
    checks: ["generated syntax", "17 independent inputs per condition and equal four-second target span", "each mouse command acknowledged sequentially; offset follows move acknowledgement", "missed deadlines refuse catch-up", "owned-group cleanup and persistent-process refusal without profile deletion", "native spread and realized mean-spacing conditions refuse invalid calibration"]}, null, 2) + "\n");
  process.stdout.write("Synthetic calibration source mocks passed; no Chrome or product launched.\n");
}
main().catch(error => {process.stderr.write(String(error.stack || error) + "\n"); process.exitCode = 1;});
