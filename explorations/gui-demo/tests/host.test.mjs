// backends/macos/host.mjs: the line protocol to the native host, against stand-in hosts,
// Node scripts written here, so neither Swift nor macOS is needed.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, test } from "node:test";
import { connectHost } from "../backends/macos/host.mjs";

const root = fs.mkdtempSync(path.join(os.tmpdir(), "gui-demo-host-"));
after(() => fs.rmSync(root, { recursive: true, force: true }));

const WINDOW = /** @type {const} */ ({ width: 100, height: 80, scale: 2, theme: "light" });
const READY = JSON.stringify({
  event: "ready",
  engine: { webkit_bundle_version: "1", macos: "1" },
});
// Each failure below must arrive long before the host's bounds (15 s a command, 30 s to be
// ready), which is what it would take without its fix.
const QUICK = { timeout: 5000 };

/**
 * An executable stand-in host that runs `body` in Node.
 * @param {string} name @param {string} body
 */
function standIn(name, body) {
  const file = path.join(root, name);
  fs.writeFileSync(file, `#!${process.execPath}\n${body}\n`, { mode: 0o755 });
  return file;
}

describe("connectHost", () => {
  test("a host that exits before it is ready fails at once", QUICK, async () => {
    const host = standIn("exits", "process.exit(3);");
    await assert.rejects(connectHost(host, { window: WINDOW }), /exited \(3\)/);
  });

  test("a host that cannot be started fails the open, not the process", QUICK, async () => {
    await assert.rejects(
      connectHost(path.join(root, "no-such-host"), { window: WINDOW }),
      /ENOENT/,
    );
  });

  test("answers a command by its id", QUICK, async () => {
    const host = standIn(
      "echo",
      `console.log(${JSON.stringify(READY)});
       require("node:readline").createInterface({ input: process.stdin }).on("line", (line) => {
         const { id } = JSON.parse(line);
         console.log(JSON.stringify({ id, ok: true, value: "42" }));
       });`,
    );
    const opened = await connectHost(host, { window: WINDOW });
    try {
      assert.equal(await opened.evaluate("6 * 7"), 42);
    } finally {
      await opened.close();
    }
  });

  test("an error reply with no id fails the command waiting on it", QUICK, async () => {
    const host = standIn(
      "unreadable",
      `console.log(${JSON.stringify(READY)});
       require("node:readline").createInterface({ input: process.stdin }).on("line", () => {
         console.log(JSON.stringify({ ok: false, error: "not a JSON object: ..." }));
       });`,
    );
    const opened = await connectHost(host, { window: WINDOW });
    try {
      await assert.rejects(opened.evaluate("1"), /could not read a command: not a JSON object/);
    } finally {
      await opened.close();
    }
  });

  test("a host whose input is closed fails the command, not the process", QUICK, async () => {
    // It stops reading before it says it is ready, so the command's write meets a closed pipe.
    const host = standIn(
      "deaf",
      `require("node:fs").closeSync(0);
       console.log(${JSON.stringify(READY)});
       setTimeout(() => process.exit(0), 1000);`,
    );
    const opened = await connectHost(host, { window: WINDOW });
    try {
      await assert.rejects(opened.evaluate("1"), /the host.s input failed: .*EPIPE/);
    } finally {
      await opened.close();
    }
  });
});
