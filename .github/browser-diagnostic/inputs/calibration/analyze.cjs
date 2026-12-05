"use strict";
const fs = require("node:fs"), assert = require("node:assert/strict");
const {phaseModel, nativeClick, circular, distribution} = require("../analyze.cjs");
const {COUNT, schedule} = require("./sequence.cjs");
const read = file => JSON.parse(fs.readFileSync(file));
const fraction = (t, model) => ((t - model.phase_origin_page_ms_modulo_period) % model.period_ms + model.period_ms) % model.period_ms / model.period_ms;
function analyze(stem) {
  const journal = read(stem + ".commands.json"), replay = read(stem + ".receipts.json"), side = read(stem + ".json.frame-trace.json");
  const rows = fs.readFileSync(stem + ".json.trace.jsonl", "utf8").trim().split("\n").map(JSON.parse);
  assert.equal(journal.status, "completed"); assert.equal(journal.inputs.length, COUNT); assert.equal(replay.gestures.length, COUNT);
  assert.deepEqual(journal.schedule, schedule(journal.condition));
  const clicks = replay.gestures.map(nativeClick);
  const end = clicks.at(-1).start_ms + 100;
  assert.ok(side.standard_profile.profile_snapshot_started_ms >= end);
  const model = phaseModel(rows, side.clock_alignment, journal.frame_calibration_end.page.page_ms, end);
  const bridges = [journal.frame_calibration_end, journal.after_inputs].map(mark => ({offset_ms: mark.page.page_ms - (mark.before.monotonic_ms + mark.after.monotonic_ms) / 2, half_bracket_ms: (mark.after.monotonic_ms - mark.before.monotonic_ms) / 2}));
  const bridgeValid = bridges.every(b => b.half_bracket_ms <= 2) && Math.abs(bridges[0].offset_ms - bridges[1].offset_ms) <= bridges[0].half_bracket_ms + bridges[1].half_bracket_ms + 1;
  const samples = replay.gestures.map((g, i) => {
    assert.equal(g.ordinal, i + 1);
    const command = journal.inputs[i];
    assert.deepEqual(command.commands.map(row => row.type), ["mouseMoved", "mousePressed", "mouseReleased"]);
    command.commands.forEach(row => assert.ok(row.acknowledged.monotonic_ms >= row.sent.monotonic_ms));
    return {...g, native_click: clicks[i], command,
      click_phase_fraction: model.status === "inferred" ? fraction(clicks[i].start_ms, model) : null,
      command_phases_approx: model.status === "inferred" && bridgeValid ? command.commands.map(row => ({type: row.type,
        send_phase: fraction(row.sent.monotonic_ms + bridges[0].offset_ms, model), ack_phase: fraction(row.acknowledged.monotonic_ms + bridges[0].offset_ms, model),
        elapsed_ms: row.acknowledged.monotonic_ms - row.sent.monotonic_ms})) : null};
  });
  const phases = samples.map(row => row.click_phase_fraction), quartiles = [0, 0, 0, 0];
  if (model.status === "inferred") phases.forEach(p => quartiles[Math.min(3, Math.floor(p * 4))]++);
  return {schema: "post-move-calibration-analysis/v1", condition: journal.condition, count: COUNT,
    phase_basis: "unique native sentinel click start, independent of latency", model, bridges, bridge_valid: bridgeValid,
    native_click_mean_spacing_ms: (clicks.at(-1).start_ms - clicks[0].start_ms) / (COUNT - 1),
    native_click_intervals_ms: clicks.slice(1).map((click, i) => click.start_ms - clicks[i].start_ms),
    input_resultant: model.status === "inferred" ? circular(phases).resultant : null, quartile_counts: quartiles,
    native_click_processing_verified: clicks.every(click => click.processing_verified),
    latency_descriptive_only: distribution(replay.gestures), samples,
    limitation: "Synthetic absolute-deadline calibration; no product, release gate, or stock-scheduler latency comparison."};
}
function compare(stock, dephased) {
  assert.equal(stock.condition, "stock"); assert.equal(dephased.condition, "dephased");
  const reasons = [];
  for (const row of [stock, dephased]) {
    if (row.count !== COUNT) reasons.push(row.condition + ":count");
    if (row.model.status !== "inferred") reasons.push(row.condition + ":frame-fit");
    if (!row.bridge_valid) reasons.push(row.condition + ":command-clock-bridge");
    if (!row.native_click_processing_verified) reasons.push(row.condition + ":native-click-processing");
  }
  if (!(stock.input_resultant >= .6)) reasons.push("stock-sequence-not-phase-concentrated");
  if (!(dephased.input_resultant <= .45 && dephased.quartile_counts.every(n => n >= 2))) reasons.push("native-click-phase-spread-insufficient");
  if (!(stock.input_resultant - dephased.input_resultant >= .25)) reasons.push("phase-concentration-reduction-insufficient");
  const meanDifference = dephased.native_click_mean_spacing_ms - stock.native_click_mean_spacing_ms;
  if (!(Math.abs(meanDifference) <= 1)) reasons.push("realized-mean-spacing-difference-exceeds-1ms");
  return {schema: "post-move-calibration-verdict/v1", status: reasons.length ? "refused-inference" : "phase-control-demonstrated-on-synthetic-fixture",
    reasons, counts: [stock.count, dephased.count], mean_spacing_difference_ms: meanDifference,
    resultants: {stock: stock.input_resultant, dephased: dephased.input_resultant},
    decision: "Stop after this fixed calibration. No candidate contrast or release decision is authorized by its result."};
}
if (require.main === module) {assert.equal(process.argv.length, 3); process.stdout.write(JSON.stringify(analyze(process.argv[2]), null, 2) + "\n");}
module.exports = {analyze, compare};
