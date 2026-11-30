// Experiment 2: Chrome's two cameras side by side, Chrome's screencast and virtual-time
// stepping, filming the transitions scenario.
//
//   node explorations/gui-demo/exp2.mjs [--pairs 3] [--stepped-runs 3]
//
// It measures three things, each against the research brief's accept rule:
//
// - Whether filming slows the app. Takes with no camera and with the screencast run in
//   back-to-back pairs, the order alternating from pair to pair, and each step's input to
//   ready time is compared. The rule is a median ratio of at most `LATENCY_RATIO_LIMIT`.
// - How evenly the screencast delivers frames while the navigation pane slides, when every
//   frame of the page changes. The rule is at most `MISSED_LIMIT` missed frames at 60 a
//   second in any half second of a transition.
// - Whether the stepping camera repeats itself: the frame hashes of several stepped takes
//   compared in order.
//
// The result is written to results/exp2.json, which README.md's table cites.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { ofKind, readTrack } from "./core/track.mjs";
import { HERE, OUT } from "./corpus.mjs";
import { runBounded } from "./lifecycle.mjs";
import { cameraNamed, option, runTake } from "./take.mjs";

// The bound on the whole experiment: six real-time takes of the transitions scenario at
// about 10 s each with their servers' and Chrome's starts, and three stepped takes, which
// run at the screenshot's pace, 80 to 150 ms a frame.
const BOUND_MS = 900000;
// The brief's accept rules for experiment 2 (Spike Plan, "Experiments in Order").
const LATENCY_RATIO_LIMIT = 1.1;
const MISSED_LIMIT = 1;
// The output frame interval the cadence is judged against, in seconds.
const FRAME_S = 1 / 60;
// How much of a transition step is judged: from its input, the navigation pane's 180 ms
// slide (styles.css, `--motion-reveal`) and two frames to land.
const SLIDE_WINDOW_S = 0.18 + 2 * FRAME_S;
// The steps of scenarios/transitions.yaml that slide the navigation pane.
const SLIDES = ["hide", "show"];

/** @param {number[]} values */
const median = (values) => values.toSorted((a, b) => a - b)[values.length >> 1];
/** @param {number} value */
const round = (value) => Math.round(value * 1000) / 1000;

const scenario = path.join(HERE, "scenarios", "transitions.yaml");

/**
 * One take of the transitions scenario.
 * @param {string} name a camera name that take.mjs knows, or "none"
 * @param {string} label the take's directory under OUT/takes/
 */
async function take(name, label) {
  const out = path.join(OUT, "takes", label);
  const { ok, receipt } = await runTake({
    scenario,
    out,
    camera: cameraNamed(name),
    github: "cache",
  });
  if (!ok) {
    throw new Error(`${label}: the take failed: ${receipt.failures.join("; ")}`);
  }
  console.log(`${label}: ${receipt.duration_seconds} s, ${receipt.camera.frames} frames`);
  return { out, receipt, records: readTrack(path.join(out, "track.jsonl")) };
}

/**
 * Each step's input to ready time, by the step's label or action.
 * @param {any} receipt @returns {Map<string, number>}
 */
function readyTimes(receipt) {
  /** @type {Map<string, number>} */
  const times = new Map();
  for (const step of receipt.steps) {
    if (step.ready_ms != null) {
      times.set(step.label ?? `${step.verb} ${step.argument}`.trim(), step.ready_ms);
    }
  }
  return times;
}

/**
 * The screencast's cadence over each slide: frames delivered, the largest gap, and the
 * most frames missed at 60 a second in the window.
 * @param {any[]} records
 */
function slideCadence(records) {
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

await runBounded(BOUND_MS, async () => {
  const argv = process.argv.slice(2);
  const pairs = Number(option(argv, "--pairs", "3"));
  const steppedRuns = Number(option(argv, "--stepped-runs", "3"));

  // Back-to-back pairs, alternating which camera goes first.
  /** @type {{pair: number, order: string[], none: Map<string, number>, jpeg: Map<string, number>, cadence: any[]}[]} */
  const results = [];
  for (let pair = 1; pair <= pairs; pair++) {
    const order = pair % 2 === 1 ? ["none", "jpeg"] : ["jpeg", "none"];
    /** @type {Record<string, any>} */
    const takes = {};
    for (const name of order) {
      takes[name] = await take(name, `exp2-pair${pair}-${name}`);
    }
    results.push({
      pair,
      order,
      none: readyTimes(takes.none.receipt),
      jpeg: readyTimes(takes.jpeg.receipt),
      cadence: slideCadence(takes.jpeg.records),
    });
  }
  const ratios = results.flatMap(({ none, jpeg }) =>
    [...none]
      .filter(([step]) => jpeg.has(step))
      .map(([step, ms]) => /** @type {number} */ (jpeg.get(step)) / ms),
  );
  const latencyRatio = round(median(ratios));
  const cadence = results.flatMap(({ pair, cadence: rows }) =>
    rows.map((row) => ({ pair, ...row })),
  );
  const worstMissed = Math.max(...cadence.map((row) => row.missed_frames));

  // The stepping camera, several times, compared frame by frame.
  /** @type {string[][]} */
  const hashRuns = [];
  /** @type {any[]} */
  const steppedReceipts = [];
  for (let run = 1; run <= steppedRuns; run++) {
    const { receipt, records } = await take("stepped-main-thread", `exp2-stepped${run}`);
    steppedReceipts.push(receipt.camera);
    hashRuns.push(ofKind(records, "frame").map((frame) => String(frame.sha256)));
  }
  const first = hashRuns[0];
  const repeat = hashRuns.slice(1).map((hashes) => {
    const shared = Math.min(first.length, hashes.length);
    let equal = 0;
    for (let i = 0; i < shared; i++) {
      equal += hashes[i] === first[i] ? 1 : 0;
    }
    return { frames: hashes.length, equal_to_first: equal, of: first.length };
  });

  const result = {
    kind: "gui-demo.exp2",
    at: new Date().toISOString(),
    scenario: "explorations/gui-demo/scenarios/transitions.yaml",
    latency: {
      rule: `median ratio of screencast to no camera at most ${LATENCY_RATIO_LIMIT}`,
      pairs: results.map(({ pair, order, none, jpeg }) => ({
        pair,
        order,
        none_ms: Object.fromEntries(none),
        screencast_ms: Object.fromEntries(jpeg),
      })),
      median_ratio: latencyRatio,
      pass: latencyRatio <= LATENCY_RATIO_LIMIT,
    },
    cadence: {
      rule: `at most ${MISSED_LIMIT} missed frame at 60 a second in any half second of a slide`,
      window_ms: round(SLIDE_WINDOW_S * 1000),
      slides: cadence,
      worst_missed: worstMissed,
      pass: worstMissed <= MISSED_LIMIT,
    },
    stepped: {
      runs: steppedRuns,
      frames_per_run: hashRuns.map((hashes) => hashes.length),
      repeat,
      identical: repeat.every(
        (row) => row.frames === first.length && row.equal_to_first === first.length,
      ),
      camera: steppedReceipts,
    },
    machine: { cpus: os.cpus().length, loadavg: os.loadavg().map((load) => round(load)) },
  };
  fs.mkdirSync(path.join(HERE, "results"), { recursive: true });
  fs.writeFileSync(path.join(HERE, "results", "exp2.json"), `${JSON.stringify(result, null, 2)}\n`);
  console.log(
    `latency ratio ${latencyRatio} (${result.latency.pass ? "pass" : "FAIL"}); worst missed frames ` +
      `${worstMissed} (${result.cadence.pass ? "pass" : "FAIL"}); stepped runs identical ${result.stepped.identical}`,
  );
  for (const row of cadence) {
    console.log(
      `  pair ${row.pair} ${row.step}: ${row.frames} frames, ${row.fps} fps, largest gap ` +
        `${row.largest_gap_ms} ms, missed ${row.missed_frames}`,
    );
  }
  if (!result.latency.pass || !result.cadence.pass) {
    process.exitCode = 1;
  }
});
