"use strict";
// A separate capability reader. It never changes the presentation-based verdict.
const fs = require("node:fs"), assert = require("node:assert/strict");
const {circular} = require("./analyze.cjs");
const {compare: originalCompare} = require("./calibration/analyze.cjs");
const q = (xs, p) => xs.length ? [...xs].sort((a, b) => a - b)[Math.min(xs.length - 1, Math.floor(xs.length * p))] : null;
const LIMITS = Object.freeze({minimumCalibration: 32, minimumSequenceSpan: 120, minimumLate: 17,
  minimumIntervalMs: 16, maximumIntervalMs: 17.5, residualP90Ms: 3});
const positiveId = value => Number.isSafeInteger(value) && value > 0;
const key = (source, sequence) => `${source}:${sequence}`;
class Refusal extends Error {}
function need(condition, reason) {if (!condition) throw new Refusal(reason);}
function infer(rows, alignment, anchorMs, endMs, clicks) {
  const evidence = {status: "unavailable", method: "Explicit Scheduler::BeginFrame source timestamps; exact AnimationFrame identity joins",
    phase_basis: "unique native sentinel click start, independent of latency", limits: LIMITS};
  try {
    need(alignment.status === "aligned" && Number.isFinite(alignment.offset_us), "page-trace-clock-unavailable");
    const pageMs = us => (us - alignment.offset_us) / 1000;
    const frames = rows.filter(r => r.pid === alignment.trace_pid && r.tid === alignment.trace_tid && r.name === "AnimationFrame" && r.ph === "b" &&
      Number.isFinite(r.ts) && 0 <= pageMs(r.ts) && pageMs(r.ts) <= endMs && r.args?.animation_frame_timing_info?.begin_frame_id?.sequence_number > 0)
      .map(r => ({frame_id: r.args.id, page_ms: pageMs(r.ts), ...r.args.animation_frame_timing_info.begin_frame_id})).sort((a, b) => a.page_ms - b.page_ms);
    need(frames.every(f => typeof f.frame_id === "string" && positiveId(f.source_id) && positiveId(f.sequence_number)), "unsafe-or-zero-animation-frame-identity");
    need(new Set(frames.map(f => f.frame_id)).size === frames.length, "duplicate-animation-frame-identity");
    const preFrames = frames.filter(f => f.page_ms < anchorMs), lateFrames = frames.filter(f => f.page_ms >= anchorMs);
    const allLateFrames = rows.filter(r => r.pid === alignment.trace_pid && r.tid === alignment.trace_tid && r.name === "AnimationFrame" && r.ph === "b" &&
      Number.isFinite(r.ts) && anchorMs <= pageMs(r.ts) && pageMs(r.ts) <= endMs);
    need(allLateFrames.length === lateFrames.length, "late-animation-frame-identity-unavailable");
    evidence.animation_frame_counts = {prelude: preFrames.length, late: lateFrames.length};
    need(preFrames.length >= LIMITS.minimumCalibration && lateFrames.length >= LIMITS.minimumLate, "insufficient-native-frame-coverage");
    const sources = new Set(frames.map(f => f.source_id));
    need(sources.size === 1, "animation-frame-source-changed-or-ambiguous");
    const source = preFrames[0].source_id;
    evidence.source_id = source;
    // Only exact, explicit fields in the documented legacy BeginFrameArgs payload.
    // No fallback to event ts, frame presentation time, zero/truncated IDs, or suffix matching.
    const scheduler = rows.filter(r => r.pid === alignment.trace_pid && r.name === "Scheduler::BeginFrame" && !["E", "e"].includes(r.ph));
    evidence.scheduler_records = scheduler.length;
    need(scheduler.length > 0, "scheduler-begin-frame-not-retained");
    const ticks = new Map();
    for (const row of scheduler) {
      const a = row.args?.args;
      need(a?.type === "BeginFrameArgs" && ["NORMAL", "MISSED"].includes(a.subtype) && positiveId(a.source_id) && positiveId(a.sequence_number) &&
        Number.isFinite(a.frame_time_us) && Number.isFinite(a.interval_us) && a.interval_us > 0 && Number.isFinite(row.ts), "unsupported-explicit-begin-frame-schema");
      if (a.source_id !== source) continue;
      const tick = {source_id: a.source_id, sequence_number: a.sequence_number, frame_time_us: a.frame_time_us,
        interval_us: a.interval_us, page_ms: pageMs(a.frame_time_us), event_ts_us: row.ts, scheduler_tid: row.tid};
      const identity = key(tick.source_id, tick.sequence_number), old = ticks.get(identity);
      if (old) need(old.frame_time_us === tick.frame_time_us && old.interval_us === tick.interval_us, "conflicting-duplicate-source-sequence");
      else ticks.set(identity, tick);
    }
    need(ticks.size > 0, "no-exact-source-id-match");
    const joined = frames.map(frame => {
      const tick = ticks.get(key(frame.source_id, frame.sequence_number));
      need(tick, "native-animation-frame-missing-exact-source-sequence");
      return {...frame, tick};
    });
    evidence.joined_frames = joined;
    const ordered = [...ticks.values()].sort((a, b) => a.frame_time_us - b.frame_time_us);
    // Use all retained ticks in this analysis window, never select by outcome or endpoint.
    const window = ordered.filter(t => preFrames[0].page_ms - 2 * LIMITS.maximumIntervalMs <= t.page_ms && t.page_ms <= endMs);
    need(window.every((t, i) => !i || (t.frame_time_us > window[i - 1].frame_time_us && t.sequence_number > window[i - 1].sequence_number)), "source-clock-sequence-or-time-reversed");
    need(window.every(t => LIMITS.minimumIntervalMs <= t.interval_us / 1000 && t.interval_us / 1000 <= LIMITS.maximumIntervalMs), "source-interval-outside-declared-range");
    const pre = window.filter(t => t.page_ms < anchorMs), late = window.filter(t => t.page_ms >= anchorMs);
    evidence.source_tick_counts = {prelude: pre.length, late: late.length};
    need(pre.length >= LIMITS.minimumCalibration && pre.at(-1).sequence_number - pre[0].sequence_number >= LIMITS.minimumSequenceSpan && late.length >= LIMITS.minimumLate, "insufficient-explicit-source-clock-span");
    const period = q(pre.map(t => t.interval_us / 1000), .5), origin = pre[0];
    const residual = t => t.page_ms - origin.page_ms - (t.sequence_number - origin.sequence_number) * period;
    const preResidual = q(pre.map(t => Math.abs(residual(t))), .9), lateResidual = q(late.map(t => Math.abs(residual(t))), .9);
    Object.assign(evidence, {period_ms: period, calibration_residual_p90_ms: preResidual, late_residual_p90_ms: lateResidual,
      source_ticks: window.map(t => ({...t, sequence_residual_ms: residual(t)}))});
    need(preResidual <= LIMITS.residualP90Ms && lateResidual <= LIMITS.residualP90Ms, "explicit-source-clock-progression-failed-3ms-check");
    const inputs = clicks.map((click, i) => {
      need(Number.isFinite(click.start_ms), "native-click-start-unavailable");
      const stamp = alignment.offset_us + click.start_ms * 1000;
      const nextIndex = ordered.findIndex(t => t.frame_time_us > stamp);
      need(nextIndex > 0, "native-click-not-bracketed-by-source-ticks");
      const previous = ordered[nextIndex - 1], next = ordered[nextIndex];
      need(next.sequence_number === previous.sequence_number + 1, "native-click-source-bracket-not-consecutive");
      const elapsed = stamp - previous.frame_time_us;
      need(Math.abs(next.frame_time_us - previous.frame_time_us - previous.interval_us) <= LIMITS.residualP90Ms * 1000,
        "native-click-source-bracket-interval-inconsistent");
      need(0 <= elapsed && elapsed < previous.interval_us, "native-click-outside-explicit-source-interval");
      return {ordinal: i + 1, native_click_start_ms: click.start_ms, previous, next,
        click_phase_fraction: elapsed / previous.interval_us};
    });
    evidence.inputs = inputs;
    return {...evidence, status: "inferred", limitation: "Chrome source-clock phase, not physical vsync/scanout; passive cc tracing may perturb timing."};
  } catch (error) {
    if (!(error instanceof Refusal)) throw error;
    return {...evidence, reason: error.message};
  }
}
function read(stem, original) {
  const side = JSON.parse(fs.readFileSync(stem + ".json.frame-trace.json"));
  const journal = JSON.parse(fs.readFileSync(stem + ".commands.json"));
  const rows = fs.readFileSync(stem + ".json.trace.jsonl", "utf8").trim().split("\n").map(JSON.parse);
  assert.equal(side.status, "retained"); assert.equal(original.count, 17);
  const clicks = original.samples.map(sample => sample.native_click);
  const model = infer(rows, side.clock_alignment, journal.frame_calibration_end.page.page_ms, clicks.at(-1).start_ms + 100, clicks);
  const phases = model.status === "inferred" ? model.inputs.map(i => i.click_phase_fraction) : [];
  const quartiles = [0, 0, 0, 0]; phases.forEach(p => quartiles[Math.floor(p * 4)]++);
  return {schema: "synthetic-source-clock-analysis/v1", condition: original.condition, count: original.count,
    phase_basis: original.phase_basis, model, bridge_valid: original.bridge_valid,
    native_click_processing_verified: original.native_click_processing_verified,
    native_click_mean_spacing_ms: original.native_click_mean_spacing_ms,
    input_resultant: phases.length ? circular(phases).resultant : null, quartile_counts: quartiles,
    original_presentation_model_status: original.model.status,
    original_presentation_model_reason: original.model.reason ?? null,
    diagnostic_only: true};
}
function compare(stock, dephased) {
  const verdict = originalCompare(stock, dephased);
  return {...verdict, schema: "synthetic-source-clock-verdict/v1", clock_basis: "explicit source-clock ticks",
    original_presentation_verdict_unchanged: true,
    decision: "Stop after these two synthetic captures. This separate capability result neither replaces the presentation verdict nor authorizes product contrasts or release."};
}
if (require.main === module) {
  assert.equal(process.argv.length, 3, "Usage: node source-clock.cjs CAPTURE_STEM");
  const stem = process.argv[2]; process.stdout.write(JSON.stringify(read(stem, JSON.parse(fs.readFileSync(stem + ".analysis.json"))), null, 2) + "\n");
}
module.exports = {infer, read, compare, LIMITS};
