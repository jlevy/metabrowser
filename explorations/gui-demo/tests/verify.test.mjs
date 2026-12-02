// verify.mjs: the take checks that read only a track and the stage's data, on hand-made
// records. Nothing here needs a take, a render, Chrome, or ffmpeg.
import assert from "node:assert/strict";
import os from "node:os";
import path from "node:path";
import { describe, test } from "node:test";
import { CAPTION_SECONDS, captionMinSeconds } from "../core/composition.mjs";
import { CORPUS } from "../corpus.mjs";
import {
  checkCaptions,
  checkCursor,
  checkLoading,
  hygieneBreaks,
  hygieneRules,
} from "../verify.mjs";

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
      .filter((rule) => rule.pattern.test(text))
      .map((rule) => rule.name);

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

describe("hygieneBreaks", () => {
  const name = os.userInfo().username;
  // A public file's authorship line, as the corpus's pyproject.toml has one.
  const author = `{ name="Ada ${name}", email="ada@example.com" }`;
  /** The names of the rules a text breaks. @param {string} text @param {string[]} allowed */
  const broken = (text, allowed) =>
    hygieneBreaks(text, hygieneRules([]), allowed).map((found) => found.name);

  test("pass a name inside an allowed string", () => {
    const text = `authors = [\n    ${author},\n]\nmaintainers = [\n    ${author},\n]`;
    assert.ok(broken(text, []).includes("the user name"));
    assert.deepEqual(broken(text, [author]), []);
  });

  test("fail the same name outside the allowed string", () => {
    const text = `authors = [\n    ${author},\n]\nopened by ${name}`;
    const found = hygieneBreaks(text, hygieneRules([]), [author]).filter(
      (each) => each.name === "the user name",
    );
    assert.deepEqual(
      found.map((each) => each.index),
      [text.lastIndexOf(name)],
    );
  });

  test("fail a home path an allowed string covers, absolute or from ~", () => {
    const absolute = `opened ${CORPUS}/README.md as ${name}`;
    assert.ok(broken(absolute, [absolute]).some((what) => /demo home/.test(what)));
    assert.ok(broken(absolute, [absolute]).includes("the home directory"));
    assert.ok(!broken(absolute, [absolute]).includes("the user name"));
    const fromHome = path.relative(os.homedir(), CORPUS);
    if (fromHome.startsWith("..")) {
      return; // METABROWSER_GUI_DEMO_HOME put the corpus outside the home folder.
    }
    const tilde = `opened ~/${fromHome}/README.md`;
    assert.ok(broken(tilde, [tilde]).includes("the demo home's real path from ~"));
  });

  test("mask only the exact string, so a near copy still fails", () => {
    assert.ok(broken(author.toUpperCase(), [author]).includes("the user name"));
  });
});

describe("checkCursor", () => {
  const FPS = 60;
  const target = { t: 1, name: "tree.row(README.md)", rect: { x: 0, y: 0, w: 100, h: 20 } };
  /** Stage data whose modelled pointer rests on the target from 0.5 s. */
  const stage = /** @type {any} */ ({
    duration: 3,
    window: { width: 400, height: 300, scale: 2 },
    pointer: [{ t: 0.5, x: 10, y: 10 }],
    zooms: [],
    targets: [target],
  });
  /** A step's begin and end records. @param {string} verb @param {number} t */
  const stepOf = (verb, t) => [
    { t, kind: "step", phase: "begin", step: 0, verb, argument: "x" },
    { t: t + 0.5, kind: "step", phase: "end", step: 0 },
  ];
  const press = { t: 1.2, kind: "input", type: "mousedown", trusted: true, x: 10, y: 10 };
  /** The stage page's measurement of the drawn cursor, on the frame before the press's. */
  const drawn = [{ frame: 70, t: 70 / FPS, tip: { x: 10, y: 10 }, window: { x: 0, y: 0 } }];

  test("passes a take that clicks nothing as not applicable, saying so", () => {
    const records = [...stepOf("key", 1), { t: 1.1, kind: "input", type: "keydown" }];
    const check = checkCursor(records, stage, [], FPS);
    assert.equal(check.name, "cursor");
    assert.equal(check.ok, true);
    assert.match(check.summary, /^not applicable: no clicks to check/);
    assert.deepEqual(check.details, []);
  });

  test("passes a click whose cursor is on its target, modelled and drawn", () => {
    const check = checkCursor([...stepOf("click", 1), press], stage, drawn, FPS);
    assert.equal(check.ok, true, check.details.join("\n"));
    assert.match(check.summary, /^1 clicks/);
  });

  test("fails a click with no drawn cursor measured", () => {
    const check = checkCursor([...stepOf("click", 1), press], stage, [], FPS);
    assert.equal(check.ok, false);
    assert.match(check.details.join("\n"), /the drawn cursor is at nowhere/);
  });

  test("fails a click step whose press the page never saw", () => {
    const check = checkCursor(stepOf("click", 1), stage, drawn, FPS);
    assert.equal(check.ok, false);
    assert.match(check.details.join("\n"), /1 click steps, and the page saw 0 presses/);
  });
});
