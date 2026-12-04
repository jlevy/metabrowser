import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { createEvidenceFinalizer, retainAttempt } from "./evidence.mjs";

const source = fs.readFileSync(new URL("./event-phases.js", import.meta.url), "utf8");

test("retains reported phases, drains pending events, bounds memory, and counts trusted sentinel clicks", () => {
  let observer;
  let now = 10;
  const listeners = new Map();
  const document = {
    visibilityState: "visible",
    addEventListener: (name, handler) => listeners.set(name, handler),
    removeEventListener: (name) => listeners.delete(name),
  };
  class FakeObserver {
    constructor(callback) { this.callback = callback; observer = this; }
    observe(options) { assert.equal(options.durationThreshold, 16); }
    takeRecords() { return [entry(99)]; }
    disconnect() { this.disconnected = true; }
  }
  const context = vm.createContext({ document, performance: { now: () => now }, PerformanceObserver: FakeObserver });
  vm.runInContext(source, context);
  const entry = (id) => ({
    interactionId: id, name: "click", target: { id: "metabrowser-performance-input-sentinel" },
    startTime: 3, processingStart: 7, processingEnd: 8, duration: 24,
  });
  const click = listeners.get("click");
  click({ isTrusted: false, target: entry(1).target });
  click({ isTrusted: true, target: { id: "unrelated" } });
  click({ isTrusted: true, target: entry(1).target });
  now = 15;
  click({ isTrusted: true, target: entry(1).target });
  observer.callback({ getEntries: () => [entry(0), entry(1), ...Array.from({ length: 1024 }, () => entry(2))] });
  document.visibilityState = "hidden";
  listeners.get("visibilitychange")();
  const result = context.__phaseAttribution.finish();
  assert.equal(result.event_entries_seen, 1026);
  assert.equal(result.event_entries_retained, 1024);
  assert.equal(result.dropped, 2);
  assert.equal(result.trusted_clicks, 2);
  assert.equal(result.first_click_ms, 10);
  assert.equal(result.last_click_ms, 15);
  assert.equal(result.ever_hidden, true);
  assert.deepEqual(JSON.parse(JSON.stringify(result.entries[0])), {
    interaction_id: 1, name: "click", target_id: "metabrowser-performance-input-sentinel",
    start_ms: 3, processing_start_ms: 7, processing_end_ms: 8, duration_ms: 24,
  });
  assert.equal(observer.disconnected, true);
  assert.equal(listeners.size, 0);
});

test("failure finalization stops once, retains independent exports and preserves the primary error", async () => {
  const row = { error: "inventory deadline" };
  const calls = [];
  const saved = [];
  const finalize = createEvidenceFinalizer(row, [
    ["input_pulses", async () => { calls.push("stop"); throw Error("stop failed"); }],
    ["event_phases", async () => { calls.push("observer"); throw Error("observer failed"); }],
    ["product_responsiveness", async () => { calls.push("product"); return { interaction_inputs: 7 }; }],
  ], () => saved.push(JSON.parse(JSON.stringify(row))));
  const first = finalize();
  assert.equal(finalize(), first);
  await first;
  await finalize();
  assert.deepEqual(calls, ["stop", "observer", "product"]);
  assert.equal(row.error, "inventory deadline");
  assert.deepEqual(row.product_responsiveness, { interaction_inputs: 7 });
  assert.deepEqual(row.startup_finalization.errors.map((entry) => entry.operation), ["input_pulses", "event_phases"]);
  assert.equal(saved.length, 3);
});

test("successful finalization preserves the stop count and export order without a second pulse stop", async () => {
  const row = {};
  const calls = [];
  const finalize = createEvidenceFinalizer(row, [
    ["input_pulses", () => { calls.push("stop"); return 12; }],
    ["event_phases", () => { calls.push("observer"); return { trusted_clicks: 12 }; }],
    ["product_responsiveness", () => { calls.push("product"); return { interaction_inputs: 12 }; }],
  ], () => {});
  await finalize();
  await finalize();
  assert.deepEqual(calls, ["stop", "observer", "product"]);
  assert.equal(row.input_pulses, 12);
  assert.equal(row.event_phases.trusted_clicks, 12);
  assert.deepEqual(row.startup_finalization.errors, []);
});

test("a failed navigation retains its response and timing export before propagating the primary error", async () => {
  const failure = Error("load deadline");
  const attempt = { document_responses: [] };
  let saved;
  await assert.rejects(retainAttempt(attempt, async () => {
    attempt.document_responses.push({ status: 200 });
    throw failure;
  }, async () => {
    attempt.navigation = { requestStart: 3, responseStart: 7 };
  }, () => { saved = JSON.parse(JSON.stringify(attempt)); }), (error) => error === failure);
  assert.equal(saved.completed, false);
  assert.equal(saved.document_responses[0].status, 200);
  assert.equal(saved.navigation.responseStart, 7);
  assert.match(saved.error, /load deadline/);
});

test("a navigation export failure cannot replace the original navigation failure", async () => {
  const failure = Error("navigation failed");
  const attempt = { document_responses: [{ status: 200 }] };
  let saves = 0;
  await assert.rejects(retainAttempt(attempt, () => { throw failure; }, () => {
    throw Error("renderer unavailable");
  }, () => { saves += 1; }), (error) => error === failure);
  assert.equal(saves, 1);
  assert.match(attempt.timing_export_error, /renderer unavailable/);
  assert.equal(attempt.document_responses[0].status, 200);
});
