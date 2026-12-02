// core/overlays.mjs: the stage's states as pure functions of time, and the rule that two
// times with one `stateKey` draw one picture, which `eventTimes` and `verify` rely on.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { cursorAt, eventTimes, frameAt, stageSize, stateAt, stateKey } from "../core/overlays.mjs";

/** @param {Record<string, unknown>} [over] @returns {any} */
function stage(over = {}) {
  return {
    title: "t",
    window: { width: 400, height: 300, scale: 2 },
    duration: 4,
    frames: [
      { t: 0, file: "frames/0.png", content: 0 },
      { t: 1, file: "frames/1.png", content: 1 },
    ],
    pointer: [],
    clicks: [],
    keys: [],
    captions: [],
    zooms: [],
    chapters: [],
    targets: [],
    ...over,
  };
}

describe("frameAt", () => {
  const frames = /** @type {any} */ ([{ t: 0.5 }, { t: 1 }, { t: 2 }]);
  test("is -1 before the first frame", () => {
    assert.equal(frameAt(frames, 0.4), -1);
  });
  test("is the last frame at or before the time", () => {
    assert.equal(frameAt(frames, 0.5), 0);
    assert.equal(frameAt(frames, 1.99), 1);
    assert.equal(frameAt(frames, 2), 2);
    assert.equal(frameAt(frames, 99), 2);
  });
  test("is -1 with no frames", () => {
    assert.equal(frameAt([], 1), -1);
  });
});

describe("cursorAt", () => {
  test("is null with no pointer samples", () => {
    assert.equal(cursorAt(stage(), 1), null);
  });

  test("rests at the earlier sample across a long gap", () => {
    const s = stage({
      pointer: [
        { t: 0, x: 10, y: 10, cursor: "default" },
        { t: 1, x: 200, y: 100, cursor: "default" },
      ],
    });
    assert.deepEqual(cursorAt(s, 0.5), { x: 10, y: 10, kind: "arrow" });
    assert.deepEqual(cursorAt(s, 1), { x: 200, y: 100, kind: "arrow" });
  });

  test("moves part-way between samples that are close in time", () => {
    const s = stage({
      pointer: [
        { t: 0, x: 0, y: 0, cursor: "default" },
        { t: 0.02, x: 10, y: 20, cursor: "default" },
      ],
    });
    assert.deepEqual(cursorAt(s, 0.01), { x: 5, y: 10, kind: "arrow" });
  });

  test("snaps to the device-pixel grid", () => {
    const s = stage({
      pointer: [
        { t: 0, x: 0, y: 0, cursor: "default" },
        { t: 0.02, x: 1, y: 0, cursor: "default" },
      ],
    });
    // scale 2: the grid is half a CSS pixel, so a third of a pixel lands on a half.
    const at = /** @type {any} */ (cursorAt(s, 0.02 / 3));
    assert.equal(at.x, 0.5);
    assert.equal((at.x * 2) % 1, 0);
  });

  test("names the cursor kind from the CSS cursor under it", () => {
    const at = (/** @type {string} */ cursor) =>
      /** @type {any} */ (cursorAt(stage({ pointer: [{ t: 0, x: 1, y: 1, cursor }] }), 0)).kind;
    assert.equal(at("pointer"), "hand");
    assert.equal(at("text"), "text");
    assert.equal(at("default"), "arrow");
    assert.equal(at("col-resize"), "arrow");
  });
});

describe("stateAt and stateKey", () => {
  test("a click's ripple is drawn for a while and then gone", () => {
    const s = stage({ clicks: [{ t: 1, x: 5, y: 5 }] });
    assert.equal(stateAt(s, 0.9).ripples.length, 0);
    assert.equal(stateAt(s, 1.1).ripples.length, 1);
    assert.equal(stateAt(s, 3).ripples.length, 0);
  });

  test("a caption fades in, holds, and is gone after its end", () => {
    const s = stage({ captions: [{ t0: 1, t1: 3, text: "hi" }] });
    assert.equal(stateAt(s, 0.5).caption, null);
    assert.equal(stateAt(s, 2)?.caption?.text, "hi");
    assert.equal(stateAt(s, 2)?.caption?.opacity, 1);
    assert.equal(stateAt(s, 3.5).caption, null);
  });

  test("with overlays off, no caption, key badge, or chapter is drawn", () => {
    const s = stage({
      overlays: false,
      captions: [{ t0: 1, t1: 3, text: "hi" }],
      keys: [{ t: 1, label: "P" }],
      chapters: [{ t: 0.5, title: "A" }],
    });
    const state = stateAt(s, 1.5);
    assert.equal(state.caption, null);
    assert.deepEqual(state.badges, []);
    assert.equal(state.chapter, "");
  });

  test("the chapter is the newest one begun", () => {
    const s = stage({
      chapters: [
        { t: 0.5, title: "A" },
        { t: 2, title: "B" },
      ],
    });
    assert.equal(stateAt(s, 0).chapter, "");
    assert.equal(stateAt(s, 1).chapter, "A");
    assert.equal(stateAt(s, 3).chapter, "B");
  });

  test("a zoom ends back at identity", () => {
    const s = stage({
      zooms: [{ t0: 1, t1: 2, rect: { x: 100, y: 100, w: 100, h: 100 }, scale: 2 }],
    });
    assert.deepEqual(stateAt(s, 0).zoom, { scale: 1, x: 0, y: 0 });
    assert.ok(stateAt(s, 1.8).zoom.scale > 1);
    assert.deepEqual(stateAt(s, 3.5).zoom, { scale: 1, x: 0, y: 0 });
  });

  test("a frame with the bytes of an earlier one shows that earlier picture", () => {
    const s = stage({
      frames: [
        { t: 0, file: "a", content: 0 },
        { t: 1, file: "b", content: 1 },
        { t: 2, file: "c", content: 0 },
      ],
    });
    assert.equal(stateAt(s, 2.5).frame, 2);
    assert.equal(stateAt(s, 2.5).seen, 0);
    assert.equal(stateKey(stateAt(s, 0.5)), stateKey(stateAt(s, 2.5)));
    assert.notEqual(stateKey(stateAt(s, 0.5)), stateKey(stateAt(s, 1.5)));
  });

  test("the key ignores which frame is drawn but not what shows", () => {
    const a = stateAt(stage(), 0.5);
    const b = { ...a, frame: a.frame + 5 };
    assert.equal(stateKey(a), stateKey(b));
    assert.notEqual(stateKey(a), stateKey({ ...a, chapter: "x" }));
  });

  test("titleBar is -1 without a window frame and indexes the bars with one", () => {
    assert.equal(stateAt(stage(), 1).titleBar, -1);
    const s = stage({
      windowFrame: {
        top: 28,
        bars: [
          { t: 0, file: "bar0" },
          { t: 2, file: "bar1" },
        ],
      },
    });
    assert.equal(stateAt(s, 1).titleBar, 0);
    assert.equal(stateAt(s, 2.5).titleBar, 1);
  });
});

describe("eventTimes", () => {
  const fps = 20;

  test("a still stage has none", () => {
    assert.deepEqual(eventTimes(stage({ frames: [{ t: 0, file: "a", content: 0 }] }), fps), []);
  });

  test("a new frame is an event at the first output frame at or after it", () => {
    const times = eventTimes(stage(), fps);
    assert.deepEqual(times, [1]);
  });

  test("identical pictures yield none", () => {
    const s = stage({
      frames: [
        { t: 0, file: "a", content: 0 },
        { t: 1, file: "b", content: 0 },
      ],
    });
    assert.deepEqual(eventTimes(s, fps), []);
  });

  test("a change in any one drawn element yields an event", () => {
    const base = stage({ frames: [{ t: 0, file: "a", content: 0 }] });
    /** @type {Record<string, Record<string, unknown>>} */
    const changes = {
      pointer: {
        pointer: [
          { t: 0, x: 1, y: 1, cursor: "default" },
          { t: 2, x: 5, y: 5, cursor: "default" },
        ],
      },
      click: { clicks: [{ t: 2, x: 5, y: 5 }] },
      key: { keys: [{ t: 2, label: "T" }] },
      caption: { captions: [{ t0: 2, t1: 3, text: "x" }] },
      chapter: { chapters: [{ t: 2, title: "x" }] },
      zoom: { zooms: [{ t0: 2, t1: 3, rect: { x: 50, y: 50, w: 50, h: 50 }, scale: 2 }] },
      titleBar: {
        windowFrame: {
          top: 20,
          bars: [
            { t: 0, file: "a" },
            { t: 2, file: "b" },
          ],
        },
      },
    };
    for (const [name, over] of Object.entries(changes)) {
      const times = eventTimes({ ...base, ...over }, fps);
      assert.ok(times.length > 0, `${name} yields an event`);
      assert.ok(
        times.every((t) => t >= 2 && t <= base.duration),
        `${name} events fall at or after the change`,
      );
    }
  });

  test("the last output frame is asked for at the duration itself", () => {
    const s = stage({ duration: 1.01, captions: [{ t0: 0.2, t1: 5, text: "x" }] });
    const times = eventTimes(s, fps);
    assert.ok(times.every((t) => t <= s.duration));
  });
});

describe("stageSize", () => {
  test("with overlays off, is the window alone, its title bar included", () => {
    const framed = stage({ overlays: false, windowFrame: { top: 28, bars: [] } });
    assert.deepEqual(stageSize(framed), { width: 400, height: 328 });
  });

  test("is the window plus margins, rounded up to even numbers", () => {
    const { width, height } = stageSize(stage({ window: { width: 401, height: 301, scale: 1 } }));
    assert.equal(width % 2, 0);
    assert.equal(height % 2, 0);
    assert.ok(width > 401 && height > 301);
  });

  test("grows by the title bar's height when the window frame is drawn", () => {
    const plain = stageSize(stage());
    const framed = stageSize(stage({ windowFrame: { top: 28, bars: [] } }));
    assert.equal(framed.width, plain.width);
    assert.equal(framed.height - plain.height, 28);
  });

  test("an odd title bar still gives an even height", () => {
    const framed = stageSize(stage({ windowFrame: { top: 27, bars: [] } }));
    assert.equal(framed.height % 2, 0);
  });
});
