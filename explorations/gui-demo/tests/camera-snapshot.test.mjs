// backends/macos/camera-snapshot.mjs: the snapshot camera's stop, against a stand-in host
// that answers `film` and `stopFilm` as Drive.swift does.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, test } from "node:test";
import { snapshotCamera } from "../backends/macos/camera-snapshot.mjs";

const root = fs.mkdtempSync(path.join(os.tmpdir(), "gui-demo-snapshot-"));
after(() => fs.rmSync(root, { recursive: true, force: true }));

/** A host whose `stopFilm` answers `filmed`, over one frame it wrote. */
function hostAnswering(/** @type {Record<string, unknown>} */ filmed) {
  return {
    film: async () => undefined,
    stopFilm: async () => ({
      frames: [
        { index: 0, wall_ms: 1000, requested_ms: 990, file: "000000.jpg", width: 4, height: 2 },
      ],
      snapshots: 1,
      errors: [],
      latency_ms: { min: 10, median: 10, max: 10 },
      error: null,
      ...filmed,
    }),
  };
}

/** Film with `host` and stop. */
async function filmAndStop(/** @type {any} */ host) {
  const frames = fs.mkdtempSync(path.join(root, "frames-"));
  fs.writeFileSync(path.join(frames, "000000.jpg"), "jpeg");
  const camera = snapshotCamera({ format: "jpeg" });
  await camera.start(host, frames, /** @type {any} */ (null));
  return camera.stop();
}

describe("snapshotCamera stop", () => {
  test("returns the frames the host filmed", async () => {
    const capture = await filmAndStop(hostAnswering({}));
    assert.equal(capture.frames.length, 1);
    assert.equal(capture.frames[0].bytes, 4);
  });

  test("fails when a snapshot failed and the host stopped filming early", async () => {
    await assert.rejects(
      filmAndStop(hostAnswering({ error: "a snapshot failed: the web view has no window" })),
      /the snapshot camera stopped early: a snapshot failed: the web view has no window/,
    );
  });
});
