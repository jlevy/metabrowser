"use strict";
const assert = require("node:assert/strict");
const COUNT = 17, SPACING_MS = 250, MAX_LATE_MS = 125;
const OFFSETS_MS = Object.freeze([0, 2, 4, 6, 8, 10, 12, 14]);
const clock = () => ({monotonic_ms: performance.now(), epoch_ms: Date.now()});
function schedule(condition) {
  assert.ok(["stock", "dephased"].includes(condition));
  return Array.from({length: COUNT}, (_, index) => ({ordinal: index + 1,
    target_offset_ms: index * SPACING_MS,
    after_move_ms: condition === "stock" ? 0 : OFFSETS_MS[index % OFFSETS_MS.length]}));
}
async function pulse({condition, point, send, delay, now = clock, journal = {}}) {
  assert.ok(Number.isFinite(point?.x) && Number.isFinite(point?.y));
  Object.assign(journal, {schema: "post-move-calibration-commands/v1", condition, schedule: schedule(condition), inputs: [], status: "started"});
  const origin = now().monotonic_ms + 100;
  journal.first_move_target_monotonic_ms = origin;
  for (const plan of journal.schedule) {
    const row = {...plan, commands: []}; journal.inputs.push(row);
    row.target_monotonic_ms = origin + plan.target_offset_ms;
    const remaining = row.target_monotonic_ms - now().monotonic_ms;
    if (remaining > 0) await delay(remaining);
    row.target_lateness_ms = now().monotonic_ms - row.target_monotonic_ms;
    assert.ok(row.target_lateness_ms < MAX_LATE_MS, "Missed absolute target; refuse burst/catch-up inputs");
    async function command(type, extra = {}) {
      const entry = {type, sent: now()}; row.commands.push(entry);
      try {await send("Input.dispatchMouseEvent", {...extra, type, x: point.x, y: point.y}); entry.acknowledged = now();}
      catch (error) {entry.error = String(error); throw error;}
    }
    await command("mouseMoved");
    row.after_move_wait_started = now();
    if (plan.after_move_ms) await delay(plan.after_move_ms);
    row.after_move_wait_finished = now();
    await command("mousePressed", {button: "left", buttons: 1, clickCount: 1});
    await command("mouseReleased", {button: "left", buttons: 0, clickCount: 1});
  }
  journal.status = "completed";
  return journal;
}
module.exports = {pulse, schedule, COUNT, SPACING_MS, MAX_LATE_MS};
