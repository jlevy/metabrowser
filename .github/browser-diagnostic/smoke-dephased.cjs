"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const cadence = require("./cadence.cjs"), analyzer = require("./analyze.cjs");
const {summarize} = require("./summarize.cjs");
const schedule = require("./launch-contract.json").schedule;
const checks = [];
async function controller(condition) {
  let tick = 0, releaseFirst, dispatches = 0, removed = 0, identities = 0;
  const first = new Promise(resolve => {releaseFirst = resolve;});
  const waits = [];
  const pulse = cadence.start({condition, dispatch: async () => {dispatches++; tick++; if (dispatches === 1) await first;},
    delay: async ms => {waits.push(ms); tick += ms; await Promise.resolve();},
    now: () => ({epoch_ms: tick, monotonic_ms: tick}),
    mark: async name => ({name, page: {page_ms: tick, time_origin_ms: 0}}),
    beforeRemove: async () => {identities++;}, remove: async () => {removed++;}});
  await pulse.armLate({status: "done", entries: 123, diagnostic_progress: {request_id: "7"}});
  releaseFirst();
  await pulse.waitLate();
  await pulse.markQuiet({fetchesInFlight: 0});
  assert.equal(await pulse.stop(), 18);
  assert.equal(dispatches, 18); assert.equal(removed, 1); assert.equal(identities, 1);
  assert.equal(pulse.evidence.inputs[0].tail_ordinal, null, "In-flight startup dispatch retains its classification");
  assert.deepEqual(pulse.evidence.inputs.slice(1).map(row => row.tail_ordinal), Array.from({length: 17}, (_, i) => i + 1));
  assert.deepEqual(waits, [250, ...cadence.gaps(condition), 100]);
  assert.equal(pulse.evidence.anchors.progress_body.entries, 123);
  assert.equal(pulse.evidence.status, "complete");
  return pulse.evidence;
}
function frameRows() {
  const result = [];
  for (let n = 1; n <= 480; n++) {
    const ts = n * (50000 / 3), id = String(n);
    result.push({name: "AnimationFrame", ph: "b", pid: 1, tid: 2, ts: ts - 1000,
      args: {id, animation_frame_timing_info: {begin_frame_id: {sequence_number: n, source_id: 1}}}});
    result.push({name: "AnimationFrame::Presentation", ph: "n", pid: 1, tid: 2, ts, args: {id}});
  }
  return result;
}
function fixture(evidence) {
  const dir = path.join(__dirname, "fixtures"); fs.mkdirSync(dir, {recursive: true});
  const stem = path.join(dir, "synthetic");
  const put = (suffix, value) => fs.writeFileSync(stem + suffix, JSON.stringify(value, null, 2) + "\n");
  const inv = 3100, epoch = 100000, rows = frameRows();
  const selected = i => ({name: "pointerdown", start_ms: i === 0 ? 1000 : 3200 + (i - 1) * 250,
    exact_ms: i % 2 ? 16 : 32, endpoint: "presentation-feedback", processing_verified: true,
    input_ms: .1, handling_ms: .05, after_processing_ms: (i % 2 ? 16 : 32) - .15, observer_selected: true});
  const gestures = Array.from({length: 18}, (_, i) => ({ordinal: i + 1, selected: selected(i), events: [selected(i), {...selected(i), name: "click", start_ms: selected(i).start_ms + .2, exact_ms: 8, observer_selected: false}], receipt: {received_ms: selected(i).start_ms + .25}}));
  const ev = structuredClone(evidence);
  ev.anchors.inventory_done = {page: {page_ms: inv, time_origin_ms: epoch}};
  ev.anchors.client_quiet = {page: {page_ms: 4300, time_origin_ms: epoch}, state: {fetchesInFlight: 0}};
  put(".json.cadence.json", ev); put(".receipts.json", {gestures});
  put(".json.frame-trace.json", {clock_alignment: {status: "aligned", trace_pid: 1, trace_tid: 2, offset_us: 0}, page: {settled: {fixture: true}}, standard_profile: {profile_snapshot_started_ms: 7500}});
  rows.push({name: "Paint", ph: "X", pid: 1, tid: 2, ts: 3200500, dur: 200, args: {}});
  fs.writeFileSync(stem + ".json.trace.jsonl", rows.map(JSON.stringify).join("\n") + "\n");
  put(".json.network.json", {events: [
    {method: "Network.requestWillBeSent", requestId: "browser-8", timestamp: 3.2},
    {method: "Network.responseReceived", requestId: "browser-8", timestamp: 4,
      response: {url: "http://127.0.0.1/api/tree?depth=0", headers: {"x-mb-diagnostic-request": "8"}}},
  ]});
  put(".server.json", {body: {rows: [
    {request: 7, path: "/api/index/progress", status: 200},
    {request: 8, path: "/api/tree", enter_epoch_ns: (epoch + 3200) * 1e6, asgi_enter_ns: 0, asgi_end_ns: 800e6,
      threads: [{function: "mock NavigationQuery", submit_ns: 1e6, worker_start_ns: 2e6, worker_end_ns: 790e6, resume_ns: 795e6, thread_cpu_ns: 600e6,
        provider: {coverage_complete: true, queries: [{kind: "NavigationQuery"}]}}]},
  ]}});
  return stem;
}
async function main() {
  checks.push(...require("./smoke-corpus.cjs").run());
  const output = require("./prepare.cjs").prepare();
  Object.values(output).forEach(source => new vm.Script(source));
  assert.throws(() => cadence.gaps("unknown"));
  for (const kind of ["stock", "swept"]) {
    assert.equal(cadence.gaps(kind).length, 16); assert.equal(cadence.gaps(kind).reduce((a, b) => a + b), 4000);
  }
  assert.deepEqual(schedule.slice(0, 4).map(a => [a.condition, a.cadence]), schedule.slice(4).reverse().map(a => [a.condition, a.cadence]));
  checks.push("unique source anchors, generated syntax, fixed reversed crossed blocks, zero-sum waits");
  const stock = await controller("stock"); await controller("swept");
  checks.push("in-flight startup classification, exactly 17 late clicks, no extra boundary click, preserved 100 ms observer settlement");
  let release; const held = new Promise(resolve => {release = resolve;}); let removed = false;
  const invalid = cadence.start({condition: "stock", dispatch: () => held, delay: async () => {}, mark: async () => ({}), remove: async () => {removed = true;}});
  await assert.rejects(() => invalid.armLate({status: "truncated"}), /Truncated/);
  const stopping = invalid.stop(); release(); await assert.rejects(() => stopping, /Incomplete/); assert.ok(removed);
  checks.push("truncated inventory and incomplete tail refuse without bypassing cleanup");
  const model = analyzer.phaseModel(frameRows(), {trace_pid: 1, trace_tid: 2, offset_us: 0}, 3100, 7500);
  assert.equal(model.status, "inferred"); assert.ok(Math.abs(model.period_ms - 50 / 3) < .0001);
  assert.equal(analyzer.phaseModel([], {trace_pid: 1, trace_tid: 2}, 3100, 7500).status, "unavailable");
  const bad = frameRows().map(row => row.name === "AnimationFrame::Presentation" && row.ts > 3100e3 ? {...row, ts: row.ts + 6000} : row);
  assert.equal(analyzer.phaseModel(bad, {trace_pid: 1, trace_tid: 2, offset_us: 0}, 3100, 7500).status, "unavailable");
  assert.equal(analyzer.unionMs([[0, 2], [1, 3], [4, 5]]), 4);
  checks.push("pre-completion frame-clock fit, failed late fit refusal, nested span union");
  const stem = fixture(stock), result = analyzer.analyze(stem);
  assert.equal(result.full_late.count, 17); assert.equal(result.early_late.count, 4);
  assert.equal(result.full_late.p95_ms, result.full_late.max_ms);
  assert.equal(result.final_root_tally.request_id, "8");
  assert.ok(Math.abs(result.gestures[0].render.Paint.wall_union_ms - .2) < 1e-9);
  assert.ok(result.gestures[0].overlaps_final_tally_browser);
  assert.ok(result.gestures[0].click_during_final_tally_browser);
  assert.equal(result.phase.spread_enough, false, "Perfectly phase-locked synthetic clicks cannot admit phase-sweep inference");
  const changed = JSON.parse(fs.readFileSync(stem + ".receipts.json"));
  for (const g of changed.gestures) {
    const other = {name: "pointerup", start_ms: g.selected.start_ms + 157, exact_ms: 250, endpoint: "presentation-feedback", processing_verified: true};
    g.events.push(other); g.selected = other;
  }
  fs.writeFileSync(stem + ".receipts.json", JSON.stringify(changed));
  const changedResult = analyzer.analyze(stem);
  assert.deepEqual(changedResult.phase, result.phase, "Changing the maximum-duration event cannot change phase eligibility");
  assert.equal(changedResult.within_first_second.count, result.within_first_second.count);
  assert.deepEqual(changedResult.late_window, result.late_window);
  assert.notEqual(changedResult.full_late.max_ms, result.full_late.max_ms, "Latency still selects the maximum native event");
  assert.notEqual(changedResult.gestures[0].selected_event_phase_fraction, result.gestures[0].selected_event_phase_fraction);
  assert.throws(() => analyzer.nativeClick({events: []}), /exactly one/);
  assert.throws(() => analyzer.nativeClick({events: [{name: "click"}, {name: "click"}]}), /exactly one/);
  fixture(stock); // Leave the retained mock fixture in its ordinary, valid state.
  checks.push("unique native click phase basis and time membership invariant to a different maximum-duration event");
  const arms = schedule.map(arm => ({...arm, captures: [{status: "retained", late_population: result}]}));
  const compared = summarize({arms}); assert.equal(compared.all_phase_contrasts_eligible, false);
  assert.equal(compared.version_contrasts.length, 4); assert.equal(compared.cadence_contrasts.length, 4);
  assert.ok(compared.version_contrasts.every(row => row.full_median_ms === 0));
  checks.push("end-to-end synthetic joins, 17/4 denominators, tally overlap, render work, phase-spread refusal and crossed comparisons");
  fs.writeFileSync(path.join(__dirname, "smoke-dephased.json"), JSON.stringify({status: "passed", checks, product_or_browser_launched: false, hosted_mutations: false}, null, 2) + "\n");
  process.stdout.write("Dephased static/controller/analysis mocks passed; no product, browser or hosted run.\n");
}
main().catch(error => {process.stderr.write(String(error.stack || error) + "\n"); process.exitCode = 1;});
