"use strict";
// Only the 16 waits inside the late population differ between conditions.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const TAIL_COUNT = 17;
const EARLY_COUNT = 4;
const STOCK_MS = 250;
// Balanced residues and cumulative offsets at 60 Hz, for both limiting cases
// of acknowledgement pacing. Actual native phase spread still must be proven.
const SWEEP_MS = Object.freeze([243, 249, 247, 245, 255, 257, 253, 251]);
function gaps(condition) {
  assert.ok(["stock", "swept"].includes(condition));
  const result = Array.from({length: TAIL_COUNT - 1}, (_, i) => condition === "stock" ? STOCK_MS : SWEEP_MS[i % SWEEP_MS.length]);
  assert.equal(result.reduce((a, b) => a + b, 0), 4000);
  return result;
}
const stamp = () => ({epoch_ms: Date.now(), monotonic_ms: performance.now()});

function start({condition, dispatch, delay, mark, beforeRemove, remove, output, now = stamp}) {
  const planned = gaps(condition);
  const evidence = {schema: "dephased-input-cadence/v1", condition, tail_count: TAIL_COUNT,
    early_count: EARLY_COUNT, planned_gaps_ms: planned, inputs: [], anchors: {}, status: "running"};
  let running = true, count = 0, late = 0, armed = false, failure = null;
  let resolveLate, rejectLate;
  const lateDone = new Promise((resolve, reject) => {resolveLate = resolve; rejectLate = reject;});
  lateDone.catch(() => {});
  const completion = (async () => {
    try {
      while (running) {
        // Snapshot classification before dispatch: an in-flight startup click cannot become late.
        const tailOrdinal = armed ? ++late : null;
        assert.ok(count < 2048, "Controlled input evidence cap reached");
        const row = {ordinal: count + 1, tail_ordinal: tailOrdinal, dispatch_started: now()};
        evidence.inputs.push(row);
        await dispatch();
        count += 1;
        row.dispatch_finished = now();
        if (tailOrdinal === TAIL_COUNT) {resolveLate(); break;}
        row.planned_wait_ms = tailOrdinal === null ? STOCK_MS : planned[tailOrdinal - 1];
        row.wait_started = now();
        await delay(row.planned_wait_ms);
        row.wait_finished = now();
      }
    } catch (error) {failure = error; rejectLate(error);}
  })();
  return {
    evidence,
    async armLate(progress) {
      assert.equal(progress.status, "done", "Truncated inventory cannot define this matched tail");
      assert.ok(!armed && !evidence.anchors.inventory_done, "Tail already armed");
      assert.ok(progress.diagnostic_progress?.request_id, "Triggering progress response lacks server request ID");
      evidence.anchors.progress_response = progress.diagnostic_progress;
      const {diagnostic_progress, ...body} = progress;
      evidence.anchors.progress_body = body;
      evidence.anchors.inventory_done = await mark("inventory-done");
      armed = true;
    },
    async markQuiet(state) {
      evidence.anchors.client_quiet = {...await mark("client-quiet"), state};
    },
    async waitLate() {await lateDone;},
    async stop() {
      running = false;
      await completion;
      try {
        if (failure) throw failure;
        assert.equal(late, TAIL_COUNT, "Incomplete fixed late population");
        await delay(100); // Existing observer-delivery settlement; no eighteenth click.
        evidence.status = "complete";
        return count;
      } finally {
        evidence.finished = now();
        if (failure) evidence.error = String(failure);
        try {await beforeRemove?.();} finally {
          try {await remove();} finally {
            if (output) fs.writeFileSync(output, JSON.stringify(evidence, null, 2) + "\n", {flag: "wx"});
          }
        }
      }
    },
  };
}
module.exports = {start, gaps, TAIL_COUNT, EARLY_COUNT, SWEEP_MS};
