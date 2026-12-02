// The loading audit: a scenario's journey, run as a take with no camera, and what a person
// would have seen wait: each step's busy states (targets.yaml, `busy`) and for how long, and
// each request the page made again for something it had already read.
//
//   node explorations/gui-demo/audit.mjs SCENARIO [--backend chrome|macos] [--out DIR]
//     [--github live|cache]
//   node explorations/gui-demo/audit.mjs --take DIR    (a take already made, filmed or not)
//
// It writes `audit.json` beside the take's track and prints the same as text. A step's window
// runs from its action to the next step's, so what a step leaves loading is its own. The
// opening, before the first step, is the page's first load. A request is "again" when the
// page sent the same one earlier in the take: the same method, address, and body, so a
// POST asking for something new is not a repeat. The event stream and the shell's own
// static files are left out.
//
// The audit judges nothing: a busy state and a repeat are what the product work reads
// (docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md). A take whose wait
// fell back to its bound is still reported, and its failure printed.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ofKind, readTrack } from "./core/track.mjs";
import { OUT } from "./corpus.mjs";
import { option, positional, runTake } from "./take.mjs";

// Requests that are not reads of the subject: the shell's long-lived event stream, which is
// one request for the whole take, and its static assets, which are versioned and cached.
const NOT_READS = [/^\/api\/events\b/, /^\/static\//, /^\/plugin-static\//, /^data:/];

/**
 * @param {import("./core/track.mjs").TrackRecord[]} records
 */
export function audit(records) {
  const take = records.find((record) => record.kind === "take") ?? {};
  const end = Math.max(...records.map((record) => record.t));
  const begins = ofKind(records, "step").filter((record) => record.phase === "begin");
  const waits = new Map(ofKind(records, "wait").map((record) => [record.step, record]));
  const windows = [
    { step: -1, label: "open", from: Number.NEGATIVE_INFINITY, to: begins[0]?.t ?? end },
    ...begins.map((begin, index) => ({
      step: begin.step,
      label: `${begin.verb} ${begin.argument}`.trim(),
      from: begin.t,
      to: begins[index + 1]?.t ?? end,
      ready_ms: waits.get(begin.step)?.ready_ms ?? null,
    })),
  ];
  const busy = ofKind(records, "busy");
  const fetches = ofKind(records, "fetch").filter(
    (record) => !NOT_READS.some((pattern) => pattern.test(record.url)),
  );
  /** @type {Map<string, number>} */
  const sent = new Map();
  /** @type {Map<number, {url: string, at: number, ms: number}[]>} */
  const againIn = new Map();
  /** @type {Map<number, number>} */
  const readsIn = new Map();
  const windowOf = (/** @type {number} */ t) =>
    windows.find((window) => t >= window.from && t < window.to) ?? windows.at(-1);
  for (const fetched of fetches) {
    const window = /** @type {any} */ (windowOf(fetched.t));
    readsIn.set(window.step, (readsIn.get(window.step) ?? 0) + 1);
    const key = `${fetched.method} ${fetched.url}${fetched.body ? ` #${fetched.body}` : ""}`;
    const before = sent.get(key) ?? 0;
    sent.set(key, before + 1);
    if (before > 0) {
      const list = againIn.get(window.step) ?? [];
      list.push({
        url: key,
        at: Math.round(fetched.t * 1000) / 1000,
        ms: fetched.ms,
        status: fetched.status,
      });
      againIn.set(window.step, list);
    }
  }
  const steps = windows.map((window) => {
    /** @type {Record<string, number>} */
    const shown = {};
    // The elements that were busy (helper.js, `busyWhere`), each once, in the order seen.
    const where = new Set();
    busy.forEach((state, index) => {
      const from = Math.max(state.t, window.from);
      const to = Math.min(busy[index + 1]?.t ?? end, window.to);
      if (to > from) {
        for (const selector of state.busy) {
          shown[selector] = (shown[selector] ?? 0) + (to - from) * 1000;
        }
        for (const element of state.where ?? []) {
          where.add(element);
        }
      }
    });
    return {
      step: window.step,
      label: window.label,
      ...(window.ready_ms === undefined ? {} : { ready_ms: window.ready_ms }),
      busy_ms: Object.fromEntries(
        Object.entries(shown)
          .map(([selector, ms]) => [selector, Math.round(ms)])
          .sort((a, b) => Number(b[1]) - Number(a[1])),
      ),
      busy_where: [...where],
      reads: readsIn.get(window.step) ?? 0,
      again: againIn.get(window.step) ?? [],
    };
  });
  const repeated = [...sent]
    .filter(([, count]) => count > 1)
    .sort((a, b) => b[1] - a[1])
    .map(([url, count]) => ({ url, count }));
  return {
    kind: "gui-demo.audit",
    scenario: take.scenario,
    backend: take.backend,
    ok: take.ok,
    failures: take.failures ?? [],
    duration_seconds: take.duration_seconds,
    loadavg: take.machine?.loadavg,
    metab: take.tools?.metab,
    totals: {
      busy_steps: steps.filter((step) => Object.keys(step.busy_ms).length > 0).length,
      reads: fetches.length,
      again: steps.reduce((sum, step) => sum + step.again.length, 0),
    },
    steps,
    repeated,
  };
}

/** @param {ReturnType<typeof audit>} report */
export function describeAudit(report) {
  const lines = [
    `${report.scenario} on ${report.backend}, ${report.duration_seconds} s, load ${report.loadavg?.join(" ")}, ${report.metab}`,
    `${report.totals.busy_steps} steps showed a busy state; ${report.totals.reads} reads, ${report.totals.again} of them again`,
  ];
  for (const failure of report.failures) {
    lines.push(`FAILED ${failure}`);
  }
  for (const step of report.steps) {
    const busy = Object.entries(step.busy_ms).map(([selector, ms]) => `${selector} ${ms} ms`);
    const head = `${String(step.step + 1).padStart(2)} ${step.label}`;
    const ready = step.ready_ms == null ? "" : `  ready ${step.ready_ms} ms`;
    lines.push(
      `${head}${ready}  reads ${step.reads}${busy.length ? `\n     busy: ${busy.join(", ")}` : ""}`,
    );
    for (const element of step.busy_where) {
      lines.push(`       ${element}`);
    }
    const again = new Map();
    for (const repeat of step.again) {
      again.set(repeat.url, (again.get(repeat.url) ?? 0) + 1);
    }
    for (const [url, count] of again) {
      lines.push(`     again ${count}x ${url.slice(0, 150)}`);
    }
  }
  lines.push("repeated over the take:");
  for (const { url, count } of report.repeated.slice(0, 25)) {
    lines.push(`  ${String(count).padStart(3)}x ${url.slice(0, 150)}`);
  }
  return lines.join("\n");
}

async function main() {
  const argv = process.argv.slice(2);
  const takeDir = option(argv, "--take", "");
  let dir = takeDir;
  if (dir === "") {
    const file = positional(argv);
    if (file === undefined) {
      throw new Error("usage: audit.mjs SCENARIO [--backend B] [--out DIR] | --take DIR");
    }
    const backend = option(argv, "--backend", "") || undefined;
    const name = path.basename(file, path.extname(file));
    dir = option(argv, "--out", path.join(OUT, "audits", `${name}-${backend ?? "default"}`));
    await runTake({
      scenario: file,
      out: dir,
      backend,
      camera: null,
      github: /** @type {any} */ (option(argv, "--github", "live")),
      log: (line) => console.error(line),
    });
  }
  const report = audit(readTrack(path.join(dir, "track.jsonl")));
  fs.writeFileSync(path.join(dir, "audit.json"), `${JSON.stringify(report, null, 2)}\n`);
  console.log(describeAudit(report));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await main();
}
