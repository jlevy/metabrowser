"use strict";
// Read-only replay of authenticated arm 2. No browser, corpus, or product launch.
const fs = require("node:fs"), path = require("node:path"), crypto = require("node:crypto"), assert = require("node:assert/strict");
const sha = bytes => crypto.createHash("sha256").update(bytes).digest("hex");
const circularR = xs => Math.hypot(xs.reduce((s, x) => s + Math.cos(2 * Math.PI * x), 0), xs.reduce((s, x) => s + Math.sin(2 * Math.PI * x), 0)) / xs.length;
function explore(members) {
  const manifest = fs.readFileSync(path.join(members, "SHA256SUMS"), "utf8");
  const pins = new Map(manifest.trim().split("\n").map(line => {const [digest, file] = line.split(/\s+/, 2); return [file.replace(/^\.\//, ""), digest];}));
  const inputs = {};
  function read(name, json = true) {
    const bytes = fs.readFileSync(path.join(members, name));
    const digest = sha(bytes); assert.equal(digest, pins.get(name), `Artifact member hash differs: ${name}`);
    inputs[name] = digest; return json ? JSON.parse(bytes) : bytes.toString();
  }
  const stem = "browser-cadence/02-candidate-swept-startup";
  const analysis = read(stem + ".dephased.json"), side = read(stem + ".json.frame-trace.json"), cadence = read(stem + ".json.cadence.json");
  const trace = read(stem + ".json.trace.jsonl", false).trim().split("\n").map(JSON.parse);
  assert.equal(analysis.phase.status, "inferred"); assert.equal(analysis.gestures.length, 17);
  const bridge = ["inventory_done", "client_quiet"].map(name => {
    const mark = cadence.anchors[name];
    return {name, page_minus_node_midpoint_ms: mark.page.page_ms - (mark.before.monotonic_ms + mark.after.monotonic_ms) / 2,
      half_bracket_ms: (mark.after.monotonic_ms - mark.before.monotonic_ms) / 2};
  });
  const offset = bridge[0].page_minus_node_midpoint_ms, period = analysis.phase.period_ms;
  const phase = time => ((time - analysis.phase.phase_origin_page_ms_modulo_period) % period + period) % period / period;
  const moves = trace.filter(row => row.pid === side.clock_alignment.trace_pid && row.tid === side.clock_alignment.trace_tid && row.name === "EventDispatch" && row.args?.data?.type === "mousemove")
    .map(row => ({page_ms: (row.ts - side.clock_alignment.offset_us) / 1000, wall_ms: row.dur / 1000})).sort((a, b) => a.page_ms - b.page_ms);
  const samples = analysis.gestures.map(g => {
    const press = g.events.filter(event => event.name === "pointerdown"); assert.equal(press.length, 1);
    const move = moves.filter(row => row.page_ms < press[0].processing_start_ms).at(-1);
    assert.ok(move && 0 <= press[0].start_ms - move.page_ms && press[0].start_ms - move.page_ms < 5, "Ambiguous preceding native move");
    const outer = g.dispatch.dispatch_started.monotonic_ms + offset;
    return {tail_ordinal: g.tail_ordinal,
      previous_planned_wait_ms: g.tail_ordinal === 1 ? null : analysis.gestures[g.tail_ordinal - 2].dispatch.planned_wait_ms,
      outer_dispatch_start_page_ms_approx: outer, native_mousemove_processing_page_ms: move.page_ms,
      native_pointerdown_start_ms: press[0].start_ms, native_click_start_ms: g.native_click.start_ms,
      outer_phase_fraction_approx: phase(outer), move_phase_fraction: phase(move.page_ms), click_phase_fraction: phase(g.native_click.start_ms),
      outer_to_move_ms_approx: move.page_ms - outer, move_to_pointerdown_ms: press[0].start_ms - move.page_ms,
      pointerdown_to_click_ms: g.native_click.start_ms - press[0].start_ms,
      outer_dispatch_ack_elapsed_ms: g.dispatch.dispatch_finished.monotonic_ms - g.dispatch.dispatch_started.monotonic_ms};
  });
  const range = key => ({min: Math.min(...samples.map(row => row[key])), max: Math.max(...samples.map(row => row[key]))});
  return {schema: "exploratory-cdp-phase-reset/v1", source_run: 47455875992, artifact: 15903934401,
    artifact_sha256: "a02b01c317786dea2cefafeb6f06c890a94e7aea5c5e550735eb6f404dd8e05e", checked_member_sha256: inputs,
    phase_basis: "native click, independent of duration", native_period_ms: period, bridges: bridge,
    bridge_offset_disagreement_ms: Math.abs(bridge[0].page_minus_node_midpoint_ms - bridge[1].page_minus_node_midpoint_ms),
    circular_resultants: {outer_dispatch_start_approx: circularR(samples.map(row => row.outer_phase_fraction_approx)), native_mousemove_processing: circularR(samples.map(row => row.move_phase_fraction)), native_click: circularR(samples.map(row => row.click_phase_fraction))},
    elapsed_ranges_ms: Object.fromEntries(["outer_to_move_ms_approx", "move_to_pointerdown_ms", "pointerdown_to_click_ms", "outer_dispatch_ack_elapsed_ms"].map(key => [key, range(key)])),
    samples, interpretation: "Outer dispatch starts spread; native move processing and following click concentrate. The awaited move is the leading phase-reset hypothesis.",
    limitations: ["Post hoc exploratory replay, not a preregistered causal test.", "The original driver retained only outer command-group brackets, not each CDP command acknowledgement.", "Node/page conversion uses midpoint of a bounded mark exchange; native event comparisons share the aligned trace clock.", "Native move processing is not the browser's move-arrival timestamp or proof of an exact compositor flow.", "Incomplete crossed campaign; no release qualification or candidate-regression verdict."]};
}
if (require.main === module) {assert.equal(process.argv.length, 3, "Usage: node explore-sequence.cjs ARTIFACT_MEMBERS"); process.stdout.write(JSON.stringify(explore(process.argv[2]), null, 2) + "\n");}
module.exports = {explore};
