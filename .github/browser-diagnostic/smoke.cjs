"use strict";
const fs = require("node:fs"), path = require("node:path"), cp = require("node:child_process"), crypto = require("node:crypto"), assert = require("node:assert/strict"), vm = require("node:vm");
const {prepare, replaceOnce} = require("./prepare.cjs");
prepare();
const {infer, compare} = require("./source-clock.cjs");
const {phaseModel} = require("./analyze.cjs");
const {compare: presentationCompare} = require("./calibration/analyze.cjs");
const clone = value => JSON.parse(JSON.stringify(value));
function fixture(condition = "stock") {
  const rows = [], align = {status: "aligned", trace_pid: 10, trace_tid: 11, offset_us: 1e6};
  const periodUs = 16666, source = 4294967296, originUs = 1100000;
  for (let i = 0; i < 450; i++) {
    const us = originUs + i * periodUs, sequence = i + 1;
    rows.push({name: "Scheduler::BeginFrame", ph: "X", pid: 10, tid: 12, ts: us + 200,
      args: {args: {type: "BeginFrameArgs", subtype: "NORMAL", source_id: source, sequence_number: sequence, frame_time_us: us, interval_us: periodUs}}});
    rows.push({name: "AnimationFrame", ph: "b", pid: 10, tid: 11, ts: us + 500,
      args: {id: String(sequence), animation_frame_timing_info: {begin_frame_id: {source_id: source, sequence_number: sequence}}}});
    rows.push({name: "AnimationFrame::Presentation", ph: "n", pid: 10, tid: 11, ts: us + (us < 4100000 ? 1000 : 5000), args: {id: String(sequence)}});
  }
  const clicks = Array.from({length: 17}, (_, i) => ({start_ms: 3210 + i * 250 + (condition === "dephased" ? i % 8 * 2 : 0), processing_verified: true}));
  return {rows, align, anchor: 3100, end: clicks.at(-1).start_ms + 100, clicks};
}
const run = f => infer(f.rows, f.align, f.anchor, f.end, f.clicks);
function comparison(condition, model) {
  const phases = model.inputs?.map(i => i.click_phase_fraction) || [], quartiles = [0, 0, 0, 0];
  for (const p of phases) quartiles[Math.floor(p * 4)]++;
  const {circular} = require("./analyze.cjs");
  return {condition, count: 17, model, bridge_valid: true, native_click_processing_verified: true,
    native_click_mean_spacing_ms: 250, input_resultant: phases.length ? circular(phases).resultant : null, quartile_counts: quartiles};
}
function main() {
  for (const name of ["prepare.cjs", "source-clock.cjs", "calibration/run.cjs", "prepared/frame-trace-hook.cjs"]) new vm.Script(fs.readFileSync(path.join(__dirname, name), "utf8"));
  assert.throws(() => replaceOnce("absent", "anchor", "replacement"));
  assert.throws(() => replaceOnce("anchoranchor", "anchor", "replacement"));
  const stock = fixture(), swept = fixture("dephased"), model = run(stock), sweptModel = run(swept);
  assert.equal(model.status, "inferred"); assert.equal(model.inputs.length, 17);
  assert.equal(compare(comparison("stock", model), comparison("dephased", sweptModel)).status, "phase-control-demonstrated-on-synthetic-fixture");
  // A visibly wrong presentation lattice must remain refused while independent source evidence can succeed.
  const old = phaseModel(stock.rows, stock.align, stock.anchor, stock.end);
  assert.equal(old.status, "unavailable"); assert.ok(old.late_residual_p90_ms > 3);
  const presentationVerdict = presentationCompare(comparison("stock", old), comparison("dephased", old));
  assert.equal(presentationVerdict.status, "refused-inference");
  const before = JSON.stringify(presentationVerdict);
  compare(comparison("stock", model), comparison("dephased", sweptModel));
  assert.equal(JSON.stringify(presentationVerdict), before);
  // Neither event execution time nor selected latency participates in source phase.
  const movedExecution = clone(stock); movedExecution.rows.filter(r => r.name === "Scheduler::BeginFrame").forEach(r => {r.ts += 7000;});
  assert.deepEqual(run(movedExecution).inputs.map(i => i.click_phase_fraction), model.inputs.map(i => i.click_phase_fraction));
  const changedOutcome = clone(stock); changedOutcome.clicks.forEach(c => {c.exact_ms = 999; c.selected = {name: "pointerdown", start_ms: 0, exact_ms: 1000};});
  assert.deepEqual(run(changedOutcome).inputs, model.inputs);
  const duplicates = clone(stock); duplicates.rows.push(clone(duplicates.rows[0])); assert.equal(run(duplicates).status, "inferred");
  const conflict = clone(stock); conflict.rows.push({...clone(conflict.rows[0]), args: {args: {...conflict.rows[0].args.args, frame_time_us: conflict.rows[0].args.args.frame_time_us + 1}}});
  assert.equal(run(conflict).reason, "conflicting-duplicate-source-sequence");
  for (const field of ["source_id", "sequence_number", "frame_time_us", "interval_us"]) {
    const f = clone(stock); delete f.rows[0].args.args[field]; assert.equal(run(f).reason, "unsupported-explicit-begin-frame-schema");
  }
  const unsafe = clone(stock); unsafe.rows[0].args.args.source_id = 2 ** 53; assert.equal(run(unsafe).reason, "unsupported-explicit-begin-frame-schema");
  const zero = clone(stock); zero.rows[0].args.args.source_id = 0; assert.equal(run(zero).reason, "unsupported-explicit-begin-frame-schema");
  const wrongPid = clone(stock); wrongPid.rows.filter(r => r.name === "Scheduler::BeginFrame").forEach(r => {r.pid = 99;}); assert.equal(run(wrongPid).reason, "scheduler-begin-frame-not-retained");
  const changedSource = clone(stock); changedSource.rows[1].args.animation_frame_timing_info.begin_frame_id.source_id++; assert.equal(run(changedSource).reason, "animation-frame-source-changed-or-ambiguous");
  const noTick = clone(stock); noTick.rows.shift(); assert.equal(run(noTick).reason, "native-animation-frame-missing-exact-source-sequence");
  const missingBracket = clone(stock), absentSeq = model.inputs[0].next.sequence_number;
  missingBracket.rows = missingBracket.rows.filter(r => r.args?.args?.sequence_number !== absentSeq && r.args?.id !== String(absentSeq));
  assert.equal(run(missingBracket).reason, "native-click-source-bracket-not-consecutive");
  const invalidLate = clone(stock); invalidLate.rows.find(r => r.name === "AnimationFrame" && r.ts > 5e6).args.animation_frame_timing_info.begin_frame_id.sequence_number = 0;
  assert.equal(run(invalidLate).reason, "late-animation-frame-identity-unavailable");
  const drift = clone(stock); drift.rows.filter(r => r.name === "Scheduler::BeginFrame" && r.args.args.frame_time_us > 5e6).forEach(r => {r.args.args.frame_time_us += 4000;});
  assert.equal(run(drift).reason, "explicit-source-clock-progression-failed-3ms-check");
  // Freeze guard: only the two authorized runtime files differ from authenticated input.
  const expected = require("./source-provenance.json").copied;
  for (const [name, digest] of Object.entries(expected)) {
    const actual = crypto.createHash("sha256").update(fs.readFileSync(path.join(__dirname, name))).digest("hex");
    assert.equal(actual === digest, !["calibration/run.cjs", "prepared/frame-trace-hook.cjs"].includes(name));
  }
  const runner = fs.readFileSync(path.join(__dirname, "calibration/run.cjs"), "utf8");
  assert.ok(runner.includes('manifest.status = manifest.verdict.status;'));
  assert.ok(runner.includes('if (manifest.status !== "phase-control-demonstrated-on-synthetic-fixture") process.exitCode = 2;'));
  const prior = cp.spawnSync(process.execPath, [path.join(__dirname, "calibration/smoke.cjs")], {encoding: "utf8"});
  assert.equal(prior.status, 0, prior.stderr); process.stdout.write(prior.stdout);
  const result = {status: "passed", browser_launched: false, product_launched: false,
    checks: ["authenticated input and exactly two runtime transformations", "17+17 source-clock native-phase and unchanged comparison gates",
      "presentation refusal remains separate", "source frame time independent of trace execution timestamp and latency outcome",
      "exact joins and identical duplicate collapse", "missing fields, unsafe/zero IDs, wrong process, source change, conflicting duplicates refuse",
      "every native click requires consecutive source-tick bracket", "late missing frame identity and source progression over 3 ms refuse",
      "unchanged original scheduling, cleanup, deadline and comparison mocks"]};
  fs.writeFileSync(path.join(__dirname, "smoke.json"), JSON.stringify(result, null, 2) + "\n");
  process.stdout.write("Source-clock capability mocks passed; no browser or product launched.\n");
}
main();
