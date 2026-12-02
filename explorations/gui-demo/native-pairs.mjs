// The native backend's camera experiments, 4 and 5, as one procedure: the app's own web
// view class, built from the app's configuration, in the WebKit gate's window
// (backends/macos/host.mjs), driven by in-process input with no permission granted, and
// filmed by the camera an experiment names. exp4.mjs runs it with the ScreenCaptureKit
// window camera, exp5.mjs with the `WKWebView.takeSnapshot` camera.
//
// It measures, against the research brief's rules where it has one:
//
// - Whether the input is the app's own: every quick-scenario take completes and every
//   event the page saw is trusted. The host never asks for focus; whether its app was
//   active at the end is reported, since a person clicking its window makes it so, and so
//   is how much of a person's real input over the window the host kept out of the take.
// - Whether the steps and targets repeat from take to take, experiment 1's rule.
// - Whether filming slows the app: takes with no camera and with the camera in
//   back-to-back pairs, the order alternating, compared step by step. The rule is
//   experiment 2's, a median ratio of at most `LATENCY_RATIO_LIMIT`.
// - The camera's cadence through the navigation pane's slide (scenarios/
//   transitions.md), against experiment 2's rule of at most `MISSED_LIMIT` missed frame.
//
// The result is written to results/<experiment>.json, which README.md's table cites.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { SLIDE_WINDOW_S, slideCadence } from "./core/cadence.mjs";
import { ofKind, readTrack } from "./core/track.mjs";
import { HERE, OUT } from "./corpus.mjs";
import { runBounded } from "./lifecycle.mjs";
import { cameraNamed, option, runTake } from "./take.mjs";

// The bound on the whole experiment: six real-time quick takes of about 25 s each with
// their servers' and the host's starts, and two transitions takes.
const BOUND_MS = 900000;
// The brief's accept rules, as experiments 1 and 2 apply them.
const LATENCY_RATIO_LIMIT = 1.1;
const MISSED_LIMIT = 1;

/** @param {number[]} values */
const median = (values) => values.toSorted((a, b) => a - b)[values.length >> 1];
/** @param {number} value */
const round = (value) => Math.round(value * 1000) / 1000;

/**
 * One native take.
 * @param {string} scenarioFile @param {string} camera @param {string} label
 */
async function take(scenarioFile, camera, label) {
  const out = path.join(OUT, "takes", label);
  const { ok, receipt } = await runTake({
    scenario: path.join(HERE, "scenarios", scenarioFile),
    out,
    backend: "macos",
    camera: cameraNamed(camera),
    github: "live",
  });
  if (!ok) {
    throw new Error(`${label}: the take failed: ${receipt.failures.join("; ")}`);
  }
  console.log(`${label}: ${receipt.duration_seconds} s, ${receipt.camera.frames} frames`);
  return { receipt, records: readTrack(path.join(out, "track.jsonl")) };
}

/** Each step's input to ready time, by its label or action. @param {any} receipt */
function readyTimes(receipt) {
  /** @type {Map<string, number>} */
  const times = new Map();
  for (const [index, step] of receipt.steps.entries()) {
    if (step.ready_ms != null) {
      times.set(
        `${index + 1} ${step.label ?? `${step.verb} ${step.argument}`.trim()}`,
        step.ready_ms,
      );
    }
  }
  return times;
}

/** What the page saw of the input, and what the host kept out. @param {{receipt: any, records: any[]}} take */
function inputSeen({ receipt, records }) {
  const seen = ofKind(records, "input");
  return {
    sent: ofKind(records, "sent").length,
    seen: seen.length,
    moves_seen: seen.filter((event) => event.type === "mousemove").length,
    moves_sent: ofKind(records, "sent").filter((event) => event.type === "mouseMoved").length,
    untrusted: seen.filter((event) => !event.trusted).length,
    app_active: receipt.host?.app_active ?? null,
    real_events_dropped: receipt.host?.dropped ?? null,
  };
}

/** The steps and target rectangles a take ran, for comparing takes. @param {any[]} records */
function shape(records) {
  return JSON.stringify(
    ofKind(records, "target").map(({ step, name, rect }) => ({ step, name, rect })),
  );
}

/**
 * Run one native camera experiment and write its result.
 * @param {{experiment: string, camera: string}} options `camera` is a `cameraNamed` name
 */
export function runNativePairs({ experiment, camera }) {
  return runBounded(BOUND_MS, async () => {
    const argv = process.argv.slice(2);
    const pairs = Number(option(argv, "--pairs", "3"));

    /** @type {{pair: number, order: string[], none: Map<string, number>, filmed: Map<string, number>}[]} */
    const results = [];
    /** @type {any[]} */
    const inputs = [];
    /** @type {any[]} */
    const cameras = [];
    /** @type {string[]} */
    const shapes = [];
    for (let pair = 1; pair <= pairs; pair++) {
      const order = pair % 2 === 1 ? ["none", camera] : [camera, "none"];
      /** @type {Record<string, any>} */
      const takes = {};
      for (const name of order) {
        takes[name] = await take("quick.md", name, `${experiment}-pair${pair}-${name}`);
        inputs.push({ take: `pair${pair}-${name}`, ...inputSeen(takes[name]) });
        shapes.push(shape(takes[name].records));
      }
      cameras.push(takes[camera].receipt.camera);
      results.push({
        pair,
        order,
        none: readyTimes(takes.none.receipt),
        filmed: readyTimes(takes[camera].receipt),
      });
    }
    const ratios = results.flatMap(({ none, filmed }) =>
      [...none]
        .filter(([step]) => filmed.has(step))
        .map(([step, ms]) => /** @type {number} */ (filmed.get(step)) / ms),
    );
    const latencyRatio = round(median(ratios));
    const slides = await take("transitions.md", camera, `${experiment}-transitions`);
    const cadence = slideCadence(slides.records);
    const worstMissed = Math.max(...cadence.map((row) => row.missed_frames));
    const inputOk = inputs.every((row) => row.untrusted === 0);

    const result = {
      kind: `gui-demo.${experiment}`,
      at: new Date().toISOString(),
      scenario: "explorations/gui-demo/scenarios/quick.md",
      camera_name: camera,
      engine: slides.receipt.tools.webkit,
      input: {
        rule: "every take completes, and every event the page saw is trusted",
        takes: inputs,
        pass: inputOk,
      },
      repeat: {
        rule: "every take runs the same steps on the same target rectangles",
        identical: shapes.every((one) => one === shapes[0]),
      },
      latency: {
        rule: `median ratio of the ${camera} camera to no camera at most ${LATENCY_RATIO_LIMIT}`,
        pairs: results.map(({ pair, order, none, filmed }) => ({
          pair,
          order,
          none_ms: Object.fromEntries(none),
          [`${camera}_ms`]: Object.fromEntries(filmed),
        })),
        median_ratio: latencyRatio,
        pass: latencyRatio <= LATENCY_RATIO_LIMIT,
      },
      camera: cameras,
      cadence: {
        rule: `at most ${MISSED_LIMIT} missed frame at 60 a second in a slide`,
        window_ms: round(SLIDE_WINDOW_S * 1000),
        slides: cadence,
        worst_missed: worstMissed,
        pass: worstMissed <= MISSED_LIMIT,
      },
      machine: { cpus: os.cpus().length, loadavg: os.loadavg().map((load) => round(load)) },
    };
    fs.mkdirSync(path.join(HERE, "results"), { recursive: true });
    fs.writeFileSync(
      path.join(HERE, "results", `${experiment}.json`),
      `${JSON.stringify(result, null, 2)}\n`,
    );
    console.log(
      `input ${inputOk ? "pass" : "FAIL"}; repeat ${result.repeat.identical}; latency ratio ` +
        `${latencyRatio} (${result.latency.pass ? "pass" : "FAIL"}); worst missed frames ` +
        `${worstMissed} (${result.cadence.pass ? "pass" : "FAIL"})`,
    );
    for (const row of cadence) {
      console.log(
        `  ${row.step}: ${row.frames} frames, ${row.fps} fps, largest gap ${row.largest_gap_ms} ms, ` +
          `missed ${row.missed_frames}`,
      );
    }
  });
}
