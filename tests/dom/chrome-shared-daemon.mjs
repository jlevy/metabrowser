// One warm headless Chrome daemon kept alive for a pytest shard so each standard Chrome
// test attaches via CDP Target.createBrowserContext instead of spawning a new browser
// process (docs/project/specs/active/plan-2026-12-23-fast-ci-and-release-engineering.md).
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/chrome-shared-daemon.mjs BOUND_MS
//
// Prints one JSON line `{"wsUrl": "ws://127.0.0.1:<port>/devtools/browser/<id>"}` to
// stdout when ready, then waits until stdin closes or SIGTERM arrives before stopping
// Chrome cleanly.
import { startSharedBrowser } from "./chrome-session.mjs";

const bound = Number(process.argv[2]);
const browser = await startSharedBrowser(/** @type {string} */ (process.env.CHROME_BIN), {
  profiles: /** @type {string} */ (process.env.CHROME_PROFILES),
  startBoundMs: bound,
});

process.stdout.write(`${JSON.stringify({ wsUrl: browser.browserWsUrl })}\n`);

let shuttingDown = false;
const shutdown = async () => {
  if (shuttingDown) {
    return;
  }
  shuttingDown = true;
  try {
    await browser.close();
  } finally {
    process.exit(0);
  }
};

process.stdin.resume();
process.stdin.once("end", () => {
  void shutdown();
});
process.stdin.once("close", () => {
  void shutdown();
});
process.once("SIGTERM", () => {
  void shutdown();
});
process.once("SIGINT", () => {
  void shutdown();
});
