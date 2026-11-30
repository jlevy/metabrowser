// Experiment 1: the Chrome driver, the page helper, and the event track, with no camera.
//
//   node explorations/gui-demo/exp1.mjs [--runs 5]
//
// It proves that named targets resolve, that waits resolve on readiness signals with no
// sleeps, and that input arrives trusted. The pass rule is the brief's: five runs in a row
// complete with the same steps and the same target rectangles. The result is written to
// results/exp1.json, which README.md's table cites.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { ofKind, readTrack } from "./core/track.mjs";
import { HERE, OUT } from "./corpus.mjs";
import { runBounded } from "./lifecycle.mjs";
import { option, runTake } from "./take.mjs";

// The bound on the whole experiment: five takes of the quick scenario at about 35 s each
// with their servers' and Chrome's starts.
const BOUND_MS = 600000;

/** @param {number[]} values */
const median = (values) => values.toSorted((a, b) => a - b)[values.length >> 1];

await runBounded(BOUND_MS, async () => {
  const runs = Number(option(process.argv.slice(2), "--runs", "5"));
  const scenario = path.join(HERE, "scenarios", "quick.yaml");
  /** @type {any[]} */
  const takes = [];
  for (let run = 1; run <= runs; run++) {
    const out = path.join(OUT, "takes", `exp1-run${run}`);
    const { ok, receipt } = await runTake({ scenario, out, camera: null });
    const records = readTrack(path.join(out, "track.jsonl"));
    const inputs = ofKind(records, "input");
    takes.push({
      run,
      ok,
      failures: receipt.failures,
      duration_seconds: receipt.duration_seconds,
      loadavg: receipt.machine.loadavg,
      steps: receipt.steps,
      // What must be the same in every run: the steps, where each target was and where it
      // was pressed, and every point of the pointer's path and every key, as sent.
      signature: {
        steps: receipt.steps.map((/** @type {any} */ s) => [s.verb, s.argument, s.wait, s.ok]),
        targets: ofKind(records, "target").map((t) => [t.name, t.rect, t.point, t.hit]),
        sent: ofKind(records, "sent").map((s) => [s.type, s.x ?? null, s.y ?? null, s.key ?? null]),
      },
      sent: ofKind(records, "sent").length,
      seen: inputs.length,
      untrusted: inputs.filter((input) => !input.trusted).length,
      waits: ofKind(records, "wait").length,
      waits_resolved: ofKind(records, "wait").filter((wait) => wait.ok).length,
    });
    console.log(
      `run ${run}: ${ok ? "ok" : "FAILED"}, ${receipt.steps.length} steps, ` +
        `${receipt.duration_seconds} s, load ${receipt.machine.loadavg[0]}`,
    );
  }
  /** @param {"steps" | "targets" | "sent"} part */
  const same = (part) =>
    takes.every(
      (take) => JSON.stringify(take.signature[part]) === JSON.stringify(takes[0].signature[part]),
    );
  const latency = takes[0].steps
    .map((/** @type {any} */ step, /** @type {number} */ index) => {
      const ready = takes.map((take) => take.steps[index]?.ready_ms).filter((ms) => ms != null);
      return ready.length === 0
        ? null
        : {
            step: index + 1,
            action: `${step.verb} ${step.argument}`.trim(),
            wait: step.wait,
            ready_ms: { min: Math.min(...ready), median: median(ready), max: Math.max(...ready) },
          };
    })
    .filter((row) => row !== null);
  const result = {
    kind: "gui-demo.exp1",
    at: new Date().toISOString(),
    scenario: "explorations/gui-demo/scenarios/quick.yaml",
    runs,
    pass: takes.every((take) => take.ok) && same("steps") && same("targets"),
    all_completed: takes.every((take) => take.ok),
    same_steps: same("steps"),
    same_target_rectangles: same("targets"),
    same_input_sent: same("sent"),
    steps: takes[0].steps.length,
    targets: takes[0].signature.targets.length,
    events_sent_per_run: takes.map((take) => take.sent),
    events_seen_per_run: takes.map((take) => take.seen),
    untrusted_events: takes.reduce((sum, take) => sum + take.untrusted, 0),
    waits_resolved: `${takes.reduce((sum, take) => sum + take.waits_resolved, 0)} of ${takes.reduce((sum, take) => sum + take.waits, 0)}`,
    duration_seconds: takes.map((take) => take.duration_seconds),
    latency,
    machine: { cpus: os.cpus().length, loadavg_per_run: takes.map((take) => take.loadavg) },
    failures: takes.flatMap((take) =>
      take.failures.map((/** @type {string} */ f) => `run ${take.run}: ${f}`),
    ),
  };
  fs.mkdirSync(path.join(HERE, "results"), { recursive: true });
  fs.writeFileSync(path.join(HERE, "results", "exp1.json"), `${JSON.stringify(result, null, 2)}\n`);
  console.log(
    `${result.pass ? "PASS" : "FAIL"}: ${runs} runs, completed ${result.all_completed}, same steps ` +
      `${result.same_steps}, same target rectangles ${result.same_target_rectangles}, same input ` +
      `${result.same_input_sent}, untrusted events ${result.untrusted_events}, waits ${result.waits_resolved}`,
  );
  for (const row of latency) {
    const { min, median: mid, max } = row.ready_ms;
    console.log(
      `  ${String(row.step).padStart(2)} ${row.action.padEnd(44)} ${min} / ${mid} / ${max} ms`,
    );
  }
  if (!result.pass) {
    process.exitCode = 1;
  }
});
