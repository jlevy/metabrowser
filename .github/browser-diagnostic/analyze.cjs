"use strict";
const fs = require("node:fs"), assert = require("node:assert/strict");
const {TAIL_COUNT, EARLY_COUNT, gaps} = require("./cadence.cjs");
const read = file => JSON.parse(fs.readFileSync(file, "utf8"));
const quantile = (xs, q) => xs.length ? [...xs].sort((a, b) => a - b)[Math.min(xs.length - 1, Math.floor(xs.length * q))] : null;
const modulo = (value, period) => ((value % period) + period) % period;
// The sentinel click triggers its paint. Never select the phase basis by latency.
const PHASE_BASIS = "unique native click start";
const LATE_AFTER_CLICK_MS = 100;
function nativeClick(gesture) {
  const clicks = gesture.events.filter(event => event.name === "click");
  assert.equal(clicks.length, 1, "Phase basis requires exactly one native click per trusted gesture");
  assert.ok(Number.isFinite(clicks[0].start_ms));
  return clicks[0];
}
function circular(phases) {
  const angles = phases.map(p => 2 * Math.PI * p);
  const c = angles.reduce((s, x) => s + Math.cos(x), 0) / angles.length;
  const s = angles.reduce((sum, x) => sum + Math.sin(x), 0) / angles.length;
  return {resultant: Math.hypot(c, s), angle: Math.atan2(s, c)};
}
function unionMs(intervals) {
  const sorted = intervals.filter(([a, b]) => b > a).sort((a, b) => a[0] - b[0]);
  let sum = 0, left = null, right = null;
  for (const [a, b] of sorted) {
    if (left === null) {left = a; right = b;}
    else if (a <= right) right = Math.max(right, b);
    else {sum += right - left; left = a; right = b;}
  }
  return sum + (left === null ? 0 : right - left);
}
function phaseModel(rows, alignment, anchorMs, endMs) {
  const main = rows.filter(r => r.pid === alignment.trace_pid && r.tid === alignment.trace_tid);
  const begins = new Map(main.filter(r => r.name === "AnimationFrame" && r.ph === "b" && r.args?.animation_frame_timing_info?.begin_frame_id?.sequence_number > 0).map(r => [r.args.id, r]));
  const presentations = main.filter(r => r.name === "AnimationFrame::Presentation" && begins.has(r.args?.id)).map(r => {
    const id = begins.get(r.args.id).args.animation_frame_timing_info.begin_frame_id;
    return {page_ms: (r.ts - alignment.offset_us) / 1000, sequence: id.sequence_number, source: id.source_id, frame_id: r.args.id};
  }).sort((a, b) => a.page_ms - b.page_ms);
  const pre = presentations.filter(r => r.page_ms < anchorMs);
  const late = presentations.filter(r => anchorMs <= r.page_ms && r.page_ms <= endMs);
  const result = {status: "unavailable", method: "Pre-completion native frame-ID / presentation fit; late presentation residual validation", calibration_frames: pre.length, late_frames: late.length};
  if (pre.length < 32 || new Set(pre.map(r => r.source)).size !== 1) return {...result, reason: "Insufficient native calibration frames or changing frame source"};
  const slopes = [];
  for (let i = 0; i < pre.length; i++) for (let j = i + 1; j < pre.length; j++) {
    const n = pre[j].sequence - pre[i].sequence;
    if (n >= 120) slopes.push((pre[j].page_ms - pre[i].page_ms) / n);
  }
  if (!slopes.length) return {...result, reason: "Calibration does not span 120 native frame sequences"};
  const period = quantile(slopes, .5);
  if (!(16 <= period && period <= 17.5)) return {...result, period_ms: period, reason: "Native fit outside declared approximately 60 Hz range"};
  const c = circular(pre.map(r => modulo(r.page_ms - period * r.sequence, period) / period));
  const origin = modulo(c.angle / (2 * Math.PI), 1) * period;
  const residual = r => Math.min(modulo(r.page_ms - origin, period), modulo(origin - r.page_ms, period));
  const calibrationResidual = quantile(pre.map(residual), .9), lateResidual = quantile(late.map(residual), .9);
  Object.assign(result, {period_ms: period, phase_origin_page_ms_modulo_period: origin,
    calibration_resultant: c.resultant, calibration_residual_p90_ms: calibrationResidual,
    late_residual_p90_ms: lateResidual, frame_source: pre[0].source,
    late_presentations: late});
  if (c.resultant < .8 || calibrationResidual > 3 || late.length < 17 || lateResidual > 3 || late.some(r => r.source !== pre[0].source)) return {...result, reason: "Native presentation clock fit failed declared reliability checks"};
  return {...result, status: "inferred", limitation: "Presentation-derived lattice; not hardware vsync or physical scanout. No endpoint-to-compositor flow claim."};
}
function distribution(gestures) {
  const values = gestures.map(g => g.selected.exact_ms);
  const observed = gestures.map(g => g.events.filter(e => e.observer_selected)).filter(es => es.length).map(es => Math.max(...es.map(e => Math.floor(e.exact_ms / 8 + .5) * 8)));
  return {count: values.length, values_ms: values, median_ms: quantile(values, .5), p90_ms: quantile(values, .9), p95_ms: quantile(values, .95), max_ms: quantile(values, 1),
    observer_selected: {count: observed.length, rounded_values_ms: observed, p95_ms: quantile(observed, .95)},
    processing_verified: gestures.filter(g => g.selected.processing_verified).length,
    endpoint_counts: Object.fromEntries(["presentation-feedback", "fallback", "unknown"].map(name => [name, gestures.filter(g => g.selected.endpoint === name).length]))};
}
function analyze(stem) {
  const cadence = read(stem + ".json.cadence.json"), replay = read(stem + ".receipts.json");
  const side = read(stem + ".json.frame-trace.json"), network = read(stem + ".json.network.json"), server = read(stem + ".server.json").body;
  const rows = fs.readFileSync(stem + ".json.trace.jsonl", "utf8").trim().split("\n").map(JSON.parse);
  const align = side.clock_alignment;
  assert.equal(align.status, "aligned"); assert.equal(cadence.status, "complete");
  assert.deepEqual(cadence.planned_gaps_ms, gaps(cadence.condition));
  assert.equal(cadence.inputs.length, replay.gestures.length);
  cadence.inputs.forEach((row, i) => {assert.equal(row.ordinal, i + 1); assert.equal(replay.gestures[i].ordinal, row.ordinal);});
  const dispatched = cadence.inputs.filter(r => r.tail_ordinal !== null);
  assert.equal(dispatched.length, TAIL_COUNT);
  dispatched.forEach((row, i) => assert.equal(row.tail_ordinal, i + 1));
  const late = dispatched.map(r => replay.gestures[r.ordinal - 1]);
  const inventory = cadence.anchors.inventory_done, quiet = cadence.anchors.client_quiet;
  assert.equal(quiet.state.fetchesInFlight, 0); assert.ok(quiet.page.page_ms >= inventory.page.page_ms);
  late.forEach(g => assert.ok(g.receipt.received_ms >= inventory.page.page_ms));
  const progress = server.rows.filter(r => String(r.request) === cadence.anchors.progress_response.request_id);
  assert.equal(progress.length, 1); assert.equal(progress[0].path, "/api/index/progress"); assert.equal(progress[0].status, 200);
  const lateClicks = late.map(nativeClick);
  lateClicks.forEach(click => assert.ok(click.start_ms >= inventory.page.page_ms, "Late native click predates the completion mark"));
  const finalEnd = lateClicks.at(-1).start_ms + LATE_AFTER_CLICK_MS;
  assert.ok(side.standard_profile.profile_snapshot_started_ms >= finalEnd, "Fixed click-relative render window exceeds retained profile");
  const phase = phaseModel(rows, align, inventory.page.page_ms, finalEnd);
  const main = rows.filter(r => r.pid === align.trace_pid && r.tid === align.trace_tid);
  const spans = main.filter(r => r.ph === "X" && Number.isFinite(r.dur)).map(r => ({...r, start: (r.ts - align.offset_us) / 1000, end: (r.ts + r.dur - align.offset_us) / 1000}));
  const frameTimes = main.filter(r => r.name === "AnimationFrame::Presentation").map(r => (r.ts - align.offset_us) / 1000);
  const rootResponses = network.events.filter(e => e.method === "Network.responseReceived" && new URL(e.response.url).pathname === "/api/tree" && new URL(e.response.url).searchParams.get("depth") === "0");
  assert.ok(rootResponses.length, "No retained root navigation tally");
  const finalResponse = rootResponses.at(-1), header = Object.entries(finalResponse.response.headers).find(([name]) => name.toLowerCase() === "x-mb-diagnostic-request")[1];
  const tallies = server.rows.filter(r => String(r.request) === String(header)); assert.equal(tallies.length, 1);
  const tally = tallies[0], tallyStart = tally.enter_epoch_ns / 1e6 - inventory.page.time_origin_ms;
  assert.ok(tally.threads.some(t => t.provider?.coverage_complete === true && t.provider?.queries?.some(q => q.kind === "NavigationQuery")), "Final root tally must retain complete navigation coverage");
  const tallyEnd = tallyStart + (tally.asgi_end_ns - tally.asgi_enter_ns) / 1e6;
  const request = network.events.find(e => e.method === "Network.requestWillBeSent" && e.requestId === finalResponse.requestId);
  assert.ok(request, "Final tally browser request missing");
  const relative = ns => tallyStart + (ns - tally.asgi_enter_ns) / 1e6;
  const finalTally = {request_id: header, browser_request_id: finalResponse.requestId,
    request_page_ms: (request.timestamp * 1e6 - align.offset_us) / 1000,
    response_page_ms: (finalResponse.timestamp * 1e6 - align.offset_us) / 1000,
    server_start_page_ms_approx: tallyStart, server_end_page_ms_approx: tallyEnd,
    server_row: tally, workers: tally.threads.map(t => ({function: t.function, start_page_ms_approx: relative(t.worker_start_ns), end_page_ms_approx: relative(t.worker_end_ns), thread_cpu_ms: t.thread_cpu_ns / 1e6, queue_ms: (t.worker_start_ns - t.submit_ns) / 1e6, resume_ms: (t.resume_ns - t.worker_end_ns) / 1e6}))};
  const renderNames = ["FunctionCall", "UpdateLayoutTree", "Layout", "PrePaint", "Paint"];
  const enriched = late.map((g, i) => {
    const start = g.selected.start_ms, end = start + g.selected.exact_ms;
    const clickStart = lateClicks[i].start_ms;
    const selectedSpans = spans.filter(r => r.start < end && r.end > start);
    const render = Object.fromEntries(renderNames.map(name => {
      const selected = selectedSpans.filter(r => r.name === name);
      return [name, {count: selected.length, wall_union_ms: unionMs(selected.map(r => [Math.max(start, r.start), Math.min(end, r.end)]))}];
    }));
    return {...g, tail_ordinal: i + 1, dispatch: dispatched[i], native_click: lateClicks[i],
      earliest_native_start_ms: Math.min(...g.events.map(event => event.start_ms)),
      since_inventory_done_ms: clickStart - inventory.page.page_ms, since_client_quiet_ms: clickStart - quiet.page.page_ms,
      phase_fraction: phase.status === "inferred" ? modulo(clickStart - phase.phase_origin_page_ms_modulo_period, phase.period_ms) / phase.period_ms : null,
      selected_event_phase_fraction: phase.status === "inferred" ? modulo(start - phase.phase_origin_page_ms_modulo_period, phase.period_ms) / phase.period_ms : null,
      native_presentations_during_endpoint: frameTimes.filter(t => start <= t && t <= end + .002).length,
      click_during_final_tally_browser: finalTally.request_page_ms <= clickStart && clickStart <= finalTally.response_page_ms,
      overlaps_final_tally_browser: start < finalTally.response_page_ms && end > finalTally.request_page_ms,
      overlaps_final_tally_server_approx: start < tallyEnd && end > tallyStart,
      render};
  });
  if (phase.status === "inferred") {
    const phases = enriched.map(g => g.phase_fraction), quartiles = [0, 0, 0, 0];
    phases.forEach(p => quartiles[Math.min(3, Math.floor(p * 4))]++);
    const c = circular(phases);
    Object.assign(phase, {input_phase_fractions: phases, input_resultant: c.resultant, quartile_counts: quartiles, spread_enough: quartiles.every(n => n >= 2) && c.resultant <= .45});
  }
  const windowStart = lateClicks[0].start_ms;
  const windowSpans = spans.filter(r => r.start < finalEnd && r.end > windowStart);
  const renderWork = Object.fromEntries(renderNames.map(name => {
    const matching = windowSpans.filter(r => r.name === name);
    return [name, {count: matching.length, wall_union_ms: unionMs(matching.map(r => [Math.max(windowStart, r.start), Math.min(finalEnd, r.end)]))}];
  }));
  return {schema: "dephased-input-analysis/v1", condition: cadence.condition, diagnostic_only: true,
    anchors: {...cadence.anchors, progress_server_row: progress[0]}, final_root_tally: finalTally,
    full_late: distribution(late), early_late: distribution(late.slice(0, EARLY_COUNT)),
    within_first_second: distribution(late.filter(g => {const elapsed = nativeClick(g).start_ms - inventory.page.page_ms; return 0 <= elapsed && elapsed <= 1000;})),
    phase: {...phase, basis: PHASE_BASIS}, gestures: enriched, settled_dom: side.page.settled,
    late_window: {basis: PHASE_BASIS, after_last_click_ms: LATE_AFTER_CLICK_MS, start_ms: windowStart, end_ms: finalEnd, duration_ms: finalEnd - windowStart, render_work: renderWork},
    limitations: ["17-input p95 is its maximum; first-four early tail is descriptive, not a precise tail quantile.", "Only the planned waits preserve mean spacing. Actual acknowledgement, dispatch and receipt spacing must be examined.", "Server/page epoch bridge is approximate; native CDP request/response and input timestamps share the aligned monotonic clock.", "Per-input render spans are clipped wall time, may include unrelated work, and do not establish compositor flow or CPU time.", "Full extended-window observer metric is retained separately and cannot replace exp-152 qualification."]};
}
if (require.main === module) {
  const stem = process.argv[2]; assert.ok(stem && process.argv.length === 3, "Usage: node analyze.cjs CAPTURE_STEM");
  const result = analyze(stem);
  fs.writeFileSync(stem + ".dephased.json", JSON.stringify(result, null, 2) + "\n", {flag: "wx"});
  process.stdout.write(JSON.stringify({condition: result.condition, late_count: result.full_late.count, phase: result.phase.status}) + "\n");
}
module.exports = {analyze, phaseModel, unionMs, circular, distribution, nativeClick, PHASE_BASIS};
