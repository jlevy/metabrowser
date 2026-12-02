// core/cadence.mjs: how many frames a camera delivered through each slide.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { SLIDE_WINDOW_S, slideCadence } from "../core/cadence.mjs";

const begin = (/** @type {string} */ label, /** @type {number} */ t) => ({
  t,
  kind: "step",
  phase: "begin",
  label,
});
const frame = (/** @type {number} */ t) => ({ t, kind: "frame" });

describe("slideCadence", () => {
  test("reports hide then show, counting only frames inside each window", () => {
    const records = [
      begin("hide", 1),
      frame(0.9), // before the window
      frame(1.05),
      frame(1.1),
      begin("show", 5),
      frame(5.05),
      frame(5 + SLIDE_WINDOW_S + 0.5), // after the window
    ];
    const [hide, show] = slideCadence(records);
    assert.equal(hide.step, "hide");
    assert.equal(hide.frames, 2);
    assert.equal(show.step, "show");
    assert.equal(show.frames, 1);
  });

  test("a camera that sent nothing missed every frame of the window", () => {
    const [hide] = slideCadence([begin("hide", 1), begin("show", 5)]);
    assert.equal(hide.frames, 0);
    assert.equal(hide.fps, 0);
    assert.ok(hide.missed_frames > 0);
    assert.equal(hide.largest_gap_ms, Math.round(SLIDE_WINDOW_S * 1000000) / 1000);
  });

  test("a frame every output frame misses none and has no large gap", () => {
    const frames = [];
    for (let t = 1; t <= 1 + SLIDE_WINDOW_S; t += 1 / 60) {
      frames.push(frame(t));
    }
    const [hide] = slideCadence([begin("hide", 1), begin("show", 9), ...frames]);
    assert.equal(hide.missed_frames, 0);
    assert.ok(hide.largest_gap_ms < 20);
  });

  test("a stall shows as missed frames and a large gap", () => {
    const [hide] = slideCadence([begin("hide", 1), begin("show", 9), frame(1.0), frame(1.1)]);
    assert.ok(hide.missed_frames >= 4);
    assert.ok(hide.largest_gap_ms >= 100);
  });

  test("names the missing step when the scenario has none", () => {
    assert.throws(() => slideCadence([begin("hide", 1)]), /no step labelled show/);
  });
});
