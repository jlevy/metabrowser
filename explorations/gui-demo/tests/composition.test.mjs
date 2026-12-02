// core/composition.mjs: a take's track becomes the stage's data. The fixture is a take
// directory written here: a hand-made track and a few small frame files. No zoom, so
// nothing decodes a frame, and ffmpeg is not needed.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, test } from "node:test";
import { composeStage, damageBetween } from "../core/composition.mjs";

const root = fs.mkdtempSync(path.join(os.tmpdir(), "gui-demo-composition-"));
after(() => fs.rmSync(root, { recursive: true, force: true }));

/** Tiny stand-ins for frame files: composeStage hashes bytes and never decodes them. */
const BYTES = {
  a: Buffer.from("frame-a-bytes"),
  b: Buffer.from("frame-b-bytes"),
  bar: Buffer.from("bar-bytes"),
};

/**
 * Write a take directory and compose it.
 * @param {Record<string, unknown>[]} records after the take record @param {Record<string, Buffer>} files
 */
function compose(records, files) {
  const dir = fs.mkdtempSync(path.join(root, "take-"));
  fs.mkdirSync(path.join(dir, "frames"));
  for (const [name, bytes] of Object.entries(files)) {
    fs.writeFileSync(path.join(dir, "frames", name), bytes);
  }
  const take = {
    t: 0,
    kind: "take",
    title: "Fixture",
    window: { width: 100, height: 80, scale: 2 },
  };
  const lines = [take, ...records].map((record) => JSON.stringify(record));
  fs.writeFileSync(path.join(dir, "track.jsonl"), `${lines.join("\n")}\n`);
  return composeStage(dir);
}

const END = { t: 10, kind: "end" };

describe("composeStage frames", () => {
  test("drops a frame whose bytes repeat the one before", () => {
    const stage = compose(
      [
        { t: 0.1, kind: "frame", file: "1.png" },
        { t: 0.5, kind: "frame", file: "2.png" },
        { t: 0.9, kind: "frame", file: "3.png" },
        END,
      ],
      { "1.png": BYTES.a, "2.png": BYTES.a, "3.png": BYTES.b },
    );
    assert.deepEqual(
      stage.frames.map((frame) => frame.t),
      [0.1, 0.9],
    );
  });

  test("a frame that returns to earlier bytes has that frame's content index", () => {
    const stage = compose(
      [
        { t: 0.1, kind: "frame", file: "1.png" },
        { t: 0.5, kind: "frame", file: "2.png" },
        { t: 0.9, kind: "frame", file: "3.png" },
        END,
      ],
      { "1.png": BYTES.a, "2.png": BYTES.b, "3.png": BYTES.a },
    );
    assert.deepEqual(
      stage.frames.map((frame) => frame.content),
      [0, 1, 0],
    );
  });

  test("a frame from before the take's clock shows from its start", () => {
    const stage = compose([{ t: -0.3, kind: "frame", file: "1.png" }, END], {
      "1.png": BYTES.a,
    });
    assert.equal(stage.frames[0].t, 0);
  });

  test("uses a recorded sha256 instead of reading the file", () => {
    const stage = compose(
      [
        { t: 0, kind: "frame", file: "missing-1.png", sha256: "x" },
        { t: 1, kind: "frame", file: "missing-2.png", sha256: "x" },
        END,
      ],
      {},
    );
    assert.equal(stage.frames.length, 1);
  });

  test("refuses a track with no end record", () => {
    assert.throws(
      () => compose([{ t: 0, kind: "frame", file: "1.png" }], { "1.png": BYTES.a }),
      /no take or no end/,
    );
  });
});

describe("composeStage annotations", () => {
  test("a key step's badge is placed at the keydown the page saw", () => {
    const stage = compose(
      [
        { t: 1, kind: "step", phase: "begin", step: 0, verb: "key", argument: "T" },
        { t: 1.2, kind: "input", type: "keydown" },
        { t: 1.4, kind: "step", phase: "end", step: 0 },
        { t: 2, kind: "step", phase: "begin", step: 1, verb: "key", argument: "Q" },
        { t: 3, kind: "step", phase: "end", step: 1 },
        END,
      ],
      {},
    );
    // The second key step's page saw no keydown, so it gets no badge.
    assert.deepEqual(stage.keys, [{ t: 1.2, label: "T" }]);
  });

  test("clicks are the mousedowns; the pointer path excludes wheel events", () => {
    const stage = compose(
      [
        { t: 1, kind: "input", type: "mousemove", x: 1, y: 2, cursor: "pointer" },
        { t: 2, kind: "input", type: "mousedown", x: 3, y: 4 },
        { t: 3, kind: "input", type: "wheel", x: 9, y: 9 },
        { t: 4, kind: "input", type: "keydown" },
        END,
      ],
      {},
    );
    assert.deepEqual(stage.clicks, [{ t: 2, x: 3, y: 4 }]);
    assert.deepEqual(
      stage.pointer.map((p) => [p.x, p.y, p.cursor]),
      [
        [1, 2, "pointer"],
        [3, 4, "default"],
      ],
    );
  });

  test("a caption stays to its step's end, at least the minimum, never past the next caption", () => {
    const stage = compose(
      [
        { t: 1, kind: "caption", step: 0, text: "one" },
        { t: 1.5, kind: "step", phase: "end", step: 0 },
        { t: 2, kind: "caption", step: 1, text: "two" },
        { t: 9, kind: "step", phase: "end", step: 1 },
        END,
      ],
      {},
    );
    const [one, two] = stage.captions;
    // The first would last min_seconds (2.5 by default) but the next caption begins at 2.
    assert.equal(one.t0, 1);
    assert.equal(one.t1, 2);
    // The last runs to its step's end.
    assert.equal(two.t1, 9);
  });

  test("a caption honours the scenario's minimum seconds", () => {
    const dir = fs.mkdtempSync(path.join(root, "take-"));
    fs.mkdirSync(path.join(dir, "frames"));
    const records = [
      {
        t: 0,
        kind: "take",
        title: "x",
        window: { width: 1, height: 1, scale: 1 },
        captions: { min_seconds: 4 },
      },
      { t: 1, kind: "caption", step: 0, text: "c" },
      { t: 1.1, kind: "step", phase: "end", step: 0 },
      END,
    ];
    fs.writeFileSync(
      path.join(dir, "track.jsonl"),
      records.map((r) => JSON.stringify(r)).join("\n"),
    );
    assert.equal(composeStage(dir).captions[0].t1, 5);
  });

  test("chapters carry through, and a zoom out ends the zoom before it", () => {
    const rect = { x: 1, y: 1, w: 10, h: 10 };
    const stage = compose(
      [
        { t: 0.5, kind: "chapter", title: "Files" },
        { t: 2, kind: "zoom", rect, scale: 1.5 },
        { t: 4, kind: "zoom", out: true },
        END,
      ],
      {},
    );
    assert.deepEqual(stage.chapters, [{ t: 0.5, title: "Files" }]);
    assert.equal(stage.zooms.length, 1);
    assert.equal(stage.zooms[0].t0, 2);
    assert.equal(stage.zooms[0].t1, 4);
    assert.equal(stage.zooms[0].scale, 1.5);
  });
});

describe("composeStage windowFrame", () => {
  test("is absent when the track has no title_bar record", () => {
    const stage = compose([END], {});
    assert.equal("windowFrame" in stage, false);
  });

  test("carries the bar's height and stills, the first shown from the start", () => {
    const stage = compose(
      [
        { t: 0.4, kind: "title_bar", top: 28, file: "bar-1.png" },
        { t: 3, kind: "title_bar", top: 28, file: "bar-2.png" },
        END,
      ],
      { "bar-1.png": BYTES.bar, "bar-2.png": BYTES.a },
    );
    assert.equal(stage.windowFrame?.top, 28);
    assert.deepEqual(
      stage.windowFrame?.bars.map((bar) => bar.t),
      [0, 3],
    );
    assert.equal(stage.windowFrame?.bars[0].file, path.join("frames", "bar-1.png"));
  });
});

describe("damageBetween", () => {
  // Two 4x2 RGB frames; one pixel differs.
  const rgb = (/** @type {number[]} */ ...px) => Buffer.from(px);
  const same = rgb(...new Array(4 * 2 * 3).fill(0));

  test("is null for identical frames", () => {
    assert.equal(damageBetween(same, Buffer.from(same), 4, 2, 1), null);
  });

  test("bounds the changed pixels, in CSS pixels", () => {
    const after = Buffer.from(same);
    after[(1 * 4 + 2) * 3] = 255; // row 1, column 2
    assert.deepEqual(damageBetween(same, after, 4, 2, 1), { x: 2, y: 1, w: 1, h: 1 });
    assert.deepEqual(damageBetween(same, after, 4, 2, 2), { x: 1, y: 0.5, w: 0.5, h: 0.5 });
  });
});
