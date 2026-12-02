// How evenly a camera delivered frames through the navigation pane's slide, for the camera
// experiments (exp2.mjs for Chrome's cameras, exp5.mjs for the native one).
import { ofKind } from "./track.mjs";

// The output frame interval the cadence is judged against, in seconds.
export const FRAME_S = 1 / 60;
// How much of a transition step is judged: from its input, the navigation pane's 180 ms
// slide (styles.css, `--motion-reveal`) and two frames to land.
export const SLIDE_WINDOW_S = 0.18 + 2 * FRAME_S;
// The steps of scenarios/transitions.yaml that slide the navigation pane.
const SLIDES = ["hide", "show"];

/** @param {number} value */
const round = (value) => Math.round(value * 1000) / 1000;

/**
 * A camera's cadence over each slide: frames delivered, the largest gap, and the most
 * frames missed at 60 a second in the window.
 * @param {any[]} records a take's track
 */
export function slideCadence(records) {
  const frames = ofKind(records, "frame").map((frame) => frame.t);
  const begins = ofKind(records, "step").filter((step) => step.phase === "begin");
  return SLIDES.map((label) => {
    const begin = begins.find((step) => step.label === label);
    if (begin === undefined) {
      throw new Error(`the transitions scenario has no step labelled ${label}`);
    }
    const t0 = begin.t;
    const t1 = t0 + SLIDE_WINDOW_S;
    const inWindow = frames.filter((t) => t >= t0 && t <= t1);
    const times = [t0, ...inWindow, t1];
    const gaps = times.slice(1).map((t, i) => t - times[i]);
    const missed = gaps.reduce((sum, gap) => sum + Math.max(0, Math.round(gap / FRAME_S) - 1), 0);
    return {
      step: label,
      frames: inWindow.length,
      fps: round(inWindow.length / SLIDE_WINDOW_S),
      largest_gap_ms: round(Math.max(...gaps) * 1000),
      missed_frames: missed,
    };
  });
}
