// verify.mjs: the take checks that read only a track and the stage's data, on hand-made
// records. Nothing here needs a take, a render, Chrome, or ffmpeg.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { checkLoading } from "../verify.mjs";

/** @param {number} step @param {number} t @param {number} end */
const step = (step, t, end) => [
  { t, kind: "step", phase: "begin", step, verb: "click", argument: "x" },
  { t: end, kind: "step", phase: "end", step },
];

describe("checkLoading", () => {
  test("fails a busy state shown in the tail, after the last step's end", () => {
    // The take films until its end record, and the still is drawn there.
    const records = [
      ...step(0, 1, 5),
      { t: 5.4, kind: "busy", busy: [".loading"] },
      { t: 6.2, kind: "end", ok: true },
    ];
    const check = checkLoading(records);
    assert.equal(check.ok, false);
    assert.match(check.details[0], /\.loading shown for 800 ms at 5\.40 s/);
  });

  test("passes a busy state that clears before the end record", () => {
    const records = [
      ...step(0, 1, 5),
      { t: 5.4, kind: "busy", busy: [".loading"] },
      { t: 5.4, kind: "busy", busy: [] },
      { t: 6.2, kind: "end", ok: true },
    ];
    assert.equal(checkLoading(records).ok, true);
  });

  test("a busy state after the end record is not filmed", () => {
    const records = [
      ...step(0, 1, 5),
      { t: 6.2, kind: "end", ok: true },
      { t: 6.5, kind: "busy", busy: [".x"] },
    ];
    assert.equal(checkLoading(records).ok, true);
  });
});
