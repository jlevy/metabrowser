"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs");
const schedule = require("./launch-contract.json").schedule;
function summarize(manifest) {
  assert.equal(manifest.arms.length, 8);
  const captures = manifest.arms.map((arm, i) => {
    for (const key of ["arm", "block", "condition", "cadence", "pair", "slot"]) assert.equal(arm[key], schedule[i][key]);
    assert.equal(arm.captures.length, 1);
    assert.equal(arm.captures[0].status, "retained");
    const data = arm.captures[0].late_population;
    assert.equal(data.full_late.count, 17); assert.equal(data.early_late.count, 4);
    return {...schedule[i], data};
  });
  function difference(before, after) {
    return {full_median_ms: after.full_late.median_ms - before.full_late.median_ms,
      full_p90_ms: after.full_late.p90_ms - before.full_late.p90_ms,
      full_max_ms: after.full_late.max_ms - before.full_late.max_ms,
      early_median_ms: after.early_late.median_ms - before.early_late.median_ms,
      early_max_ms: after.early_late.max_ms - before.early_late.max_ms,
      late_window_duration_ms: after.late_window.duration_ms - before.late_window.duration_ms,
      render_work_delta: Object.fromEntries(Object.keys(before.late_window.render_work).map(name => [name, {
        count: after.late_window.render_work[name].count - before.late_window.render_work[name].count,
        wall_union_ms: after.late_window.render_work[name].wall_union_ms - before.late_window.render_work[name].wall_union_ms,
      }])), same_settled_dom: JSON.stringify(before.settled_dom) === JSON.stringify(after.settled_dom)};
  }
  const version = [], intervention = [];
  for (const block of [1, 2]) {
    for (const cadence of ["stock", "swept"]) {
      const pair = captures.filter(a => a.block === block && a.cadence === cadence);
      version.push({block, cadence, direction: "candidate minus control", ...difference(pair.find(a => a.condition === "control").data, pair.find(a => a.condition === "candidate").data)});
    }
    for (const condition of ["control", "candidate"]) {
      const pair = captures.filter(a => a.block === block && a.condition === condition);
      const stock = pair.find(a => a.cadence === "stock").data, swept = pair.find(a => a.cadence === "swept").data;
      const eligible = stock.phase.status === "inferred" && swept.phase.status === "inferred" && swept.phase.spread_enough && stock.phase.input_resultant >= .6 && stock.phase.input_resultant - swept.phase.input_resultant >= .25;
      intervention.push({block, condition, direction: "swept minus stock", phase_inference_eligible: Boolean(eligible),
        stock_resultant: stock.phase.input_resultant ?? null, swept_resultant: swept.phase.input_resultant ?? null,
        ...difference(stock, swept)});
    }
  }
  return {schema: "dephased-input-comparison/v1", diagnostic_only: true, version_contrasts: version,
    cadence_contrasts: intervention, all_phase_contrasts_eligible: intervention.every(row => row.phase_inference_eligible),
    decision: "No automatic causal or release verdict. Check actual phase spread, anchors, full distributions, processing and render-work deltas; retain exp-152 hold."};
}
if (require.main === module) {
  assert.equal(process.argv.length, 3, "Usage: node summarize.cjs CAMPAIGN_JSON");
  process.stdout.write(JSON.stringify(summarize(JSON.parse(fs.readFileSync(process.argv[2]))), null, 2) + "\n");
}
module.exports = {summarize};
