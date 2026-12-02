// render.mjs: the frame pipe to the encoder, with a Node child standing in for ffmpeg, so
// neither ffmpeg nor Chrome is needed.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { framePipe } from "../render.mjs";

/** A child that reads its stdin until it ends, as ffmpeg reading frames does. */
const READER = ["-e", "process.stdin.resume()"];

describe("framePipe", () => {
  test("abort stops a child still reading its input, so a failed capture can exit", async () => {
    const pipe = framePipe(process.execPath, READER, "reader");
    await pipe.send(Buffer.from("a frame"));
    await pipe.abort();
    assert.equal(pipe.child.signalCode, "SIGKILL");
  });

  test("finish ends the input and waits for a clean exit", async () => {
    const pipe = framePipe(process.execPath, READER, "reader");
    await pipe.send(Buffer.from("a frame"));
    await pipe.finish();
    assert.equal(pipe.child.exitCode, 0);
  });

  test("finish reports a child that failed", async () => {
    const pipe = framePipe(process.execPath, ["-e", "process.exit(3)"], "encoder");
    await assert.rejects(pipe.finish(), /encoder exited with status 3/);
  });
});
