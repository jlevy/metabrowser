// audit.mjs: each step's busy states and its reads made again.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { audit } from "../audit.mjs";

const step = (/** @type {number} */ index, /** @type {number} */ t) => ({
  t,
  kind: "step",
  phase: "begin",
  step: index,
  verb: "key",
  argument: String(index),
});
const fetched = (/** @type {number} */ t, /** @type {string} */ url, body = "") => ({
  t,
  kind: "fetch",
  method: body ? "POST" : "GET",
  url,
  body,
  status: 200,
  ms: 5,
});

describe("audit", () => {
  const records = [
    { t: 0, kind: "take", scenario: "s.md", backend: "chrome", ok: true },
    fetched(0.1, "/api/tree?path=a"),
    fetched(0.2, "/static/app.js"),
    fetched(0.3, "/api/events"),
    { t: 0.5, kind: "busy", busy: [".spinner"] },
    step(0, 1),
    { t: 1.2, kind: "busy", busy: [] },
    fetched(1.3, "/api/tree?path=a"),
    fetched(1.4, "/api/x", "aa"),
    step(1, 2),
    { t: 2.1, kind: "wait", step: 1, ready_ms: 40 },
    fetched(2.2, "/api/x", "bb"),
    fetched(2.3, "/api/x", "aa"),
    { t: 3, kind: "end" },
  ];
  const report = audit(/** @type {any} */ (records));

  test("windows run from each step to the next, the opening before the first", () => {
    assert.deepEqual(
      report.steps.map((s) => [s.label, s.reads, s.ready_ms ?? null]),
      [
        ["open", 1, null],
        ["key 0", 2, null],
        ["key 1", 2, 40],
      ],
    );
  });

  test("a busy state counts in each window it shows in", () => {
    assert.deepEqual(report.steps[0].busy_ms, { ".spinner": 500 });
    assert.deepEqual(report.steps[1].busy_ms, { ".spinner": 200 });
    assert.deepEqual(report.steps[2].busy_ms, {});
  });

  test("a read is again only with the same method, address, and body", () => {
    assert.deepEqual(
      report.steps.map((s) => s.again.map((a) => a.url)),
      [[], ["GET /api/tree?path=a"], ["POST /api/x #aa"]],
    );
    assert.equal(report.totals.reads, 5);
    assert.equal(report.totals.again, 2);
  });
});
