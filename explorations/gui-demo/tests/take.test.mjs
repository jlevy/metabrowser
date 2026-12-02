// take.mjs: the pieces of a take that need no browser, host, or server.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { scanWhile } from "../take.mjs";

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
