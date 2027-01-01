// Capture the website's unframed inserts from a running local Metabrowser.
//
//   metab serve PATH --no-open --port 4890
//   node explorations/gui-demo/website/capture.mjs treemap 4890 "$TMPDIR/map"
//   ffmpeg -framerate 30 -i "$TMPDIR/map/%04d.png" -pix_fmt yuv420p map.mp4
//
// Use a disposable HOME and a public corpus under ~/src as in ../corpus.mjs.
// For treemap serve jlevy/flowmark (7dfd0421). For document serve tests/e2e/docs
// from jlevy/kpress (ab0a790e). For grouping serve the public Metabrowser
// files with their last commit times, excluding .git. Network needs a separate
// live server with a public GitHub checkout, signed-in gh, and a private
// writable event log. Open Pulls and Issues there before filming. Pulls uses the public
// jlevy/metabrowser demo checkout with .git and a demo cache populated for
// #1353 and #974. Enable Work offline on that demo server before filming.
// Review frames for local paths, errors and private data before publishing.
import { linkSync, mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { setTimeout as pause } from "node:timers/promises";
import { launchChrome } from "../../../tests/dom/chrome-session.mjs";

const shots = new Map([
  ["treemap", treemap],
  ["document", documentView],
  ["grouping", grouping],
  ["network", network],
  ["pulls", pulls],
]);
const [scene, port, output] = process.argv.slice(2);
const shoot = shots.get(scene);
if (!shoot || !/^\d+$/.test(port) || +port < 1 || +port > 65535 || !output || !process.env.TMPDIR) {
  throw new Error(`Set TMPDIR and pass ${[...shots.keys()].join("|")} PORT NEW_OUTPUT_DIR`);
}
const base = `http://127.0.0.1:${port}`;
mkdirSync(output);
const chrome =
  process.env.CHROME_PATH ??
  (process.platform === "darwin"
    ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    : "google-chrome");
const width = 1200;
const height = 820;
// On a busy external disk a cold Chrome start or a first render can exceed two minutes.
const readyMs = 180_000;
const browser = await launchChrome(chrome, {
  profiles: process.env.TMPDIR,
  startBoundMs: readyMs,
  width,
  height,
  args: [
    "--disable-background-networking",
    "--disable-sync",
    "--disable-component-update",
    "--disable-extensions",
    "--use-mock-keychain",
    "--password-store=basic",
    "--force-color-profile=srgb",
  ],
});
const { send, evaluate, waitFor } = browser;
// A suspended preview can own the same controls as the active one.
const element = (selector) =>
  `[...document.querySelectorAll(${JSON.stringify(selector)})].find(el => el.getClientRects().length)`;
const visible = (selector) => waitFor(`!!${element(selector)}`, readyMs);
let frame = 0;
const next = () => join(output, `${String(frame++).padStart(4, "0")}.png`);

// A pause repeats one lossless frame. Stepping each scroll by frame number keeps
// the resulting speed independent of the time Chrome takes to encode the PNG.
async function hold(frames) {
  const { data } = await send("Page.captureScreenshot", { format: "png" });
  const first = next();
  writeFileSync(first, Buffer.from(data, "base64"), { flag: "wx" });
  for (let i = 1; i < frames; i++) {
    linkSync(first, next());
  }
}

async function scroll(selector, end, frames) {
  const pane = element(selector);
  const start = await evaluate(`${pane}.scrollTop`);
  for (let i = 1; i <= frames; i++) {
    const progress = (1 - Math.cos((Math.PI * i) / frames)) / 2;
    const y = Math.round(start + (end - start) * progress);
    await evaluate(`${pane}.scrollTop = ${y}`);
    await hold(1);
  }
}

async function click(selector) {
  await visible(selector);
  const [x, y] = await evaluate(`(() => {
    const r = ${element(selector)}.getBoundingClientRect();
    return [r.x + r.width / 2, r.y + r.height / 2];
  })()`);
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
  for (const type of ["mousePressed", "mouseReleased"]) {
    await send("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1 });
  }
  // Leave the viewport before a tooltip opens. A stationary pointer over
  // scrolling content can otherwise hover a different row on every frame.
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: -1, y: -1 });
}

async function treemap() {
  await click('[data-tab="treemap"]');
  await visible(".folder-treemap-host .tm-cell-label");
  await pause(650);
  await hold(90);
  // One change of metric, with time to compare the two maps.
  const bytes =
    '[data-active-view="true"] [data-chip-key="folder-rollup-metric"][data-chip-value="size"]';
  await click(bytes);
  await visible(`${bytes}[aria-checked="true"]`);
  await pause(900);
  await hold(120);
}

async function press(key, code, windowsVirtualKeyCode) {
  for (const type of ["rawKeyDown", "keyUp"]) {
    await send("Input.dispatchKeyEvent", { type, key, code, windowsVirtualKeyCode });
  }
}

async function documentView() {
  await click('#tab-files [data-path="index.md"]');
  await visible(".kpress-toc");
  await press("\\", "Backslash", 220);
  await visible(".container[data-nav-collapsed]");
  await evaluate("document.fonts.ready.then(() => true)");
  await pause(800);
  const [table, math] = await evaluate(`["Tables", "Math"].map(title =>
    [...document.querySelectorAll("h2")].find(h => h.innerText === title)
      .getBoundingClientRect().top + document.querySelector("#preview-pane").scrollTop
  )`);
  await evaluate(`document.querySelector("#preview-pane").scrollTop = ${table - 75}`);
  await pause(1000);
  await waitFor(`document.querySelector("#preview-pane").clientHeight >= ${height - 2}`, 30000);
  await hold(33);
  await scroll("#preview-pane", math - 110, 92);
  await visible('[data-kpress-diagram-status="rendered"]');
  await hold(28);
  await scroll("#preview-pane", math + 62, 40);
  await hold(47);
}

async function grouping() {
  await hold(30);
  for (const group of ["age", "type"]) {
    await click('[data-chip-menu-toggle="group"]');
    await pause(350);
    await hold(33);
    await click(`#filter-group-menu [data-chip-value="${group}"]`);
    await visible('#tab-files:not([aria-busy="true"]) .tree-section[data-tree-group]');
    await pause(600);
    await hold(group === "age" ? 54 : 42);
  }
  await scroll("#tree-content", 240, 45);
  await hold(33);
}

async function network() {
  await visible('#nav-network-btn[data-health="online"]');
  await hold(24);
  await click('[aria-label^="Network and logs ("]');
  const panel = ".network-status-panel";
  await visible(`${panel} [data-health-tab="github"]`);
  await visible(".network-status-log-path-text");
  if (
    !(await evaluate(
      'document.querySelector(".network-status-log-path-text").innerText.startsWith("~/")',
    ))
  ) {
    throw new Error("Serve with a private log directory under the demo home");
  }
  // Keep the remote API filter. The default also includes Git sync.
  const git = `${panel} .event-log-traffic-chip-git-sync[aria-pressed="true"]`;
  if (await evaluate(`!!${element(git)}`)) {
    await click(git);
  }
  await click('[data-health-tab="timeline"]');
  await waitFor(
    `[...document.querySelectorAll('.network-status-event-log .event-log-row[data-traffic="api"] .event-log-name')].some(row =>
      row.textContent.startsWith("gh api ") && row.getBoundingClientRect().bottom < innerHeight
    )`,
    readyMs,
  );
  await pause(650);
  await hold(100);
  await click('[data-health-tab="github"]');
  await visible(".network-status-gh-table");
  await pause(650);
  await hold(101);
}

async function pulls() {
  if (!(await evaluate("!!document.querySelector('[data-manual-offline=\"true\"]')"))) {
    throw new Error("Enable Work offline on the isolated demo server before capturing Pulls");
  }
  await click('.nav-tab-bar [data-tab="pulls"]');
  await visible(".github-pulls-row[data-number]");
  await click('[data-pulls-filter="all"]');
  await visible('[data-pulls-filter="all"][aria-selected="true"]');
  const distance = 650;
  await waitFor(
    `document.querySelector("#preview-pane").scrollHeight > ${distance + height}`,
    readyMs,
  );
  await pause(1200);
  await hold(30);
  await scroll("#preview-pane", distance, 90);
  await hold(24);

  // Cut to stable URLs. List order changes as new PRs arrive in the demo cache.
  for (const [number, heading] of [
    [1353, "Caching and Prefetching Architecture"],
    [974, "Feature: Quick Search"],
  ]) {
    await send("Page.navigate", { url: `${base}/pull/${number}` });
    await waitFor(
      `document.querySelector(".github-pull-header .github-pull-number")?.innerText.includes("#${number}")`,
      readyMs,
    );
    await visible(`.github-pulls-row.selected[data-number="${number}"]`);
    await visible(".github-pull-guided-review .github-pull-guide-steps-number");
    await evaluate("document.fonts.ready.then(() => true)");
    if (number === 1353) {
      await pause(850);
      await hold(36);
    }
    await press("d", "KeyD", 68);
    // The first block can be a short changelog fragment. Wait for the document itself.
    await waitFor(
      `document.querySelector('#preview-pane').innerText.includes(${JSON.stringify(heading)})`,
      readyMs,
    );
    await pause(650);
    await hold(45);
  }
}

try {
  await send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 2,
    mobile: false,
  });
  await send("Page.navigate", { url: `${base}/view/` });
  // On a cold start the server-rendered tree can arrive before the shell's CSS.
  await waitFor('document.readyState === "complete"', readyMs);
  await visible("#tab-files .tree-item");
  await waitFor(
    '!!document.querySelector("#preview-pane:not([aria-busy]):not([data-preview-pending-claim]) [data-active-view=true]")',
    readyMs,
  );
  await evaluate("document.fonts.ready.then(() => true)");
  await pause(650);
  await shoot();
  console.log(`${scene} captured ${frame} frames at 30 fps in ${output}`);
} finally {
  await browser.close();
}
