// take.mjs: the pieces of a take that need no browser, host, or server.
import assert from "node:assert/strict";
import path from "node:path";
import { describe, test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { loadScenario, resolveVideo } from "../core/scenario.mjs";
import { CORPUS, OUT } from "../corpus.mjs";
import { DEFAULT_SCENARIO, defaultVideoPaths, scanWhile, videoPaths } from "../take.mjs";

describe("scanWhile", () => {
  test("scans while the promise is pending, stops when it settles, and returns its value", async () => {
    let scans = 0;
    const value = await scanWhile(
      sleep(60).then(() => "waited"),
      async () => {
        scans += 1;
      },
      10,
    );
    assert.equal(value, "waited");
    assert.ok(scans >= 2, `${scans} scans in 60 ms at one per 10 ms`);
    const atSettle = scans;
    await sleep(40);
    assert.equal(scans, atSettle);
  });

  test("rejects as soon as a scan fails, without waiting for the promise", async () => {
    const started = Date.now();
    await assert.rejects(
      scanWhile(
        sleep(500),
        async () => {
          throw new Error("the page could not be read");
        },
        10,
      ),
      /could not be read/,
    );
    assert.ok(Date.now() - started < 400);
  });

  test("rejects with the promise's error, and stops scanning", async () => {
    let scans = 0;
    await assert.rejects(
      scanWhile(
        sleep(30).then(() => {
          throw new Error("the wait failed");
        }),
        async () => {
          scans += 1;
        },
        10,
      ),
      /the wait failed/,
    );
    const atSettle = scans;
    await sleep(40);
    assert.equal(scans, atSettle);
  });
});

describe("defaultVideoPaths", () => {
  test("is where make.mjs puts the default scenario's take and video", () => {
    // render.mjs and verify.mjs read these when no --take or --out is given; they once
    // named a take and a video no scenario made.
    const { scenario } = loadScenario(DEFAULT_SCENARIO, { DEMO_CORPUS: CORPUS });
    const output = resolveVideo(DEFAULT_SCENARIO, scenario.video).output;
    assert.deepEqual(defaultVideoPaths(), {
      take: path.join(OUT, "takes", output),
      out: path.join(OUT, output),
    });
    assert.deepEqual(videoPaths(output), defaultVideoPaths());
  });
});
