// core/pointer.mjs, core/typing.mjs, core/profiles.mjs: a seed reproduces a take, and a
// different seed gives a different one.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { difficultyBits, pointerMove, progress, Rng } from "../core/pointer.mjs";
import { h264Level, PROFILE_NAMES, profile } from "../core/profiles.mjs";
import { enterPause, keyIntervals } from "../core/typing.mjs";

describe("Rng", () => {
  const draw = (/** @type {number} */ seed) => {
    const rng = new Rng(seed);
    return [rng.random(), rng.random(), rng.gauss()];
  };
  test("one seed, one sequence", () => {
    assert.deepEqual(draw(7), draw(7));
  });
  test("another seed, another sequence", () => {
    assert.notDeepEqual(draw(7), draw(8));
  });
  test("random() stays in [0, 1)", () => {
    const rng = new Rng(3);
    for (let i = 0; i < 1000; i++) {
      const x = rng.random();
      assert.ok(x >= 0 && x < 1);
    }
  });
});

describe("pointerMove", () => {
  const from = { x: 10, y: 20 };
  const to = { x: 600, y: 300 };
  const move = (/** @type {number} */ seed) => pointerMove(from, to, 24, new Rng(seed));

  test("the same seed gives the same path and timing", () => {
    assert.deepEqual(move(5), move(5));
  });

  test("different seeds give different paths", () => {
    assert.notDeepEqual(move(5).samples, move(6).samples);
  });

  test("ends exactly on the target, at the move's duration", () => {
    const m = move(5);
    const last = m.samples.at(-1);
    assert.deepEqual([last?.x, last?.y], [to.x, to.y]);
    assert.equal(last?.dt, m.duration);
  });

  test("sample times only move forward", () => {
    const { samples } = move(9);
    for (let i = 1; i < samples.length; i++) {
      assert.ok(samples[i].dt > samples[i - 1].dt);
    }
  });

  test("a farther move takes longer on average than a nearer one", () => {
    const mean = (/** @type {number} */ distance) => {
      let sum = 0;
      for (let seed = 0; seed < 50; seed++) {
        sum += pointerMove(from, { x: from.x + distance, y: from.y }, 24, new Rng(seed)).duration;
      }
      return sum / 50;
    };
    assert.ok(mean(800) > mean(80));
  });

  test("a move to where the pointer already is is one sample", () => {
    const m = pointerMove(from, from, 24, new Rng(1));
    assert.equal(m.samples.length, 1);
  });

  test("consumes the same draws whatever the distance, so later moves stay aligned", () => {
    const a = new Rng(4);
    const b = new Rng(4);
    pointerMove(from, from, 24, a);
    pointerMove(from, to, 24, b);
    assert.equal(a.random(), b.random());
  });
});

describe("pointer helpers", () => {
  test("difficulty grows with distance and shrinks with target width", () => {
    assert.ok(difficultyBits(500, 20) > difficultyBits(100, 20));
    assert.ok(difficultyBits(500, 20) > difficultyBits(500, 100));
  });
  test("progress runs from 0 to 1 and never goes backward", () => {
    assert.equal(progress(0), 0);
    assert.equal(progress(1), 1);
    let last = 0;
    for (let u = 0; u <= 1; u += 0.05) {
      assert.ok(progress(u) >= last);
      last = progress(u);
    }
  });
});

describe("keyIntervals", () => {
  const text = "browsing-history.md";
  const intervals = (/** @type {number} */ seed) => keyIntervals(text, new Rng(seed));

  test("the same seed gives the same timings", () => {
    assert.deepEqual(intervals(21), intervals(21));
  });
  test("different seeds differ", () => {
    assert.notDeepEqual(intervals(21), intervals(22));
  });
  test("one positive interval for each character", () => {
    const out = intervals(21);
    assert.equal(out.length, text.length);
    assert.ok(out.every((s) => s > 0));
  });
  test("a longer text extends, not rewrites, the earlier timings", () => {
    const short = keyIntervals("abc", new Rng(2));
    const long = keyIntervals("abcdef", new Rng(2));
    assert.deepEqual(long.slice(0, 3), short);
  });
  test("enterPause is deterministic per seed and positive", () => {
    assert.equal(enterPause(new Rng(3)), enterPause(new Rng(3)));
    assert.ok(enterPause(new Rng(3)) > 0);
  });
});

describe("profiles", () => {
  test("every named profile resolves to itself", () => {
    for (const name of PROFILE_NAMES) {
      assert.equal(profile(name).name, name);
    }
  });
  test("an unknown profile is refused, listing the choices", () => {
    assert.throws(() => profile("webm"), /unknown profile "webm"; choose one of/);
  });
  test("h264Level grows with the video's size and rate, and refuses what none admits", () => {
    const small = Number(h264Level(640, 360, 30));
    const big = Number(h264Level(3840, 2160, 60));
    assert.ok(big > small);
    assert.throws(() => h264Level(100000, 100000, 60), /no H\.264 level/);
  });
  test("web derivation pins the level for the video it is given", () => {
    const args = profile("web").deriveArgs({ width: 1280, height: 720, fps: 30, scale: 2 });
    assert.equal(args[args.indexOf("-level:v") + 1], h264Level(1280, 720, 30));
  });
});
