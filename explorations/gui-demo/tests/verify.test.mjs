// verify.mjs: the take checks that read only a track and the stage's data, on hand-made
// records. Nothing here needs a take, a render, Chrome, or ffmpeg.
import assert from "node:assert/strict";
import os from "node:os";
import path from "node:path";
import { describe, test } from "node:test";
import { CAPTION_SECONDS, captionMinSeconds } from "../core/composition.mjs";
import { CORPUS } from "../corpus.mjs";
import { checkCaptions, checkLoading, hygieneRules } from "../verify.mjs";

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

describe("checkCaptions", () => {
  /** Stage data with these captions and nothing drawn, so only the timing is checked. */
  const stage = (/** @type {{t0: number, t1: number, text: string}[]} */ captions) =>
    /** @type {any} */ ({ overlays: true, duration: 10, captions, targets: [] });

  test("fails a caption the next one cuts short of the minimum", () => {
    const check = checkCaptions(
      stage([
        { t0: 1, t1: 2, text: "one" },
        { t0: 2, t1: 9, text: "two" },
      ]),
      [],
      CAPTION_SECONDS,
    );
    assert.equal(check.ok, false);
    assert.deepEqual(check.details, ['"one" shows for 1.00 s']);
  });

  test("passes a caption the end of the take cuts short", () => {
    const check = checkCaptions(stage([{ t0: 8.5, t1: 10, text: "last" }]), [], CAPTION_SECONDS);
    assert.equal(check.ok, true, check.details.join("; "));
  });

  test("passes captions that each stay the minimum", () => {
    const check = checkCaptions(
      stage([
        { t0: 1, t1: 3.5, text: "one" },
        { t0: 3.5, t1: 9, text: "two" },
      ]),
      [],
      CAPTION_SECONDS,
    );
    assert.equal(check.ok, true, check.details.join("; "));
  });
});

describe("captionMinSeconds", () => {
  test("is the scenario's minimum when it sets one", () => {
    assert.equal(captionMinSeconds({ captions: { min_seconds: 4 } }), 4);
  });

  test("is the one default the stage and the check share when it does not", () => {
    // verify.mjs once defaulted to 0 where the stage defaulted to CAPTION_SECONDS.
    assert.equal(captionMinSeconds({}), CAPTION_SECONDS);
    assert.ok(CAPTION_SECONDS > 0);
  });
});

describe("hygieneRules", () => {
  /** The names of the rules a text breaks. @param {string} text */
  const broken = (text) =>
    hygieneRules([])
      .filter(([, pattern]) => pattern.test(text))
      .map(([what]) => what);

  test("deny the demo corpus's absolute path", () => {
    assert.ok(broken(`opened ${CORPUS}/README.md`).some((what) => /demo home/.test(what)));
  });

  test("deny the demo corpus's path from the developer's home, as ~", () => {
    const fromHome = path.relative(os.homedir(), CORPUS);
    if (fromHome.startsWith("..")) {
      return; // METABROWSER_GUI_DEMO_HOME put the corpus outside the home folder.
    }
    assert.ok(broken(`~/${fromHome}/README.md`).some((what) => /demo home/.test(what)));
  });

  test("allow the corpus as the demo server shows it, under its own home", () => {
    assert.deepEqual(broken("~/src/metabrowser"), []);
  });

  test("deny the user name whatever its case, as a word of its own", () => {
    const name = os.userInfo().username;
    assert.ok(broken(`by ${name.toUpperCase()}`).includes("the user name"));
    assert.ok(!broken(`by j${name}`).includes("the user name"));
  });
});
