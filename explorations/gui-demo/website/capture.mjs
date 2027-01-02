// Capture the website's unframed 2x feature excerpts and posters from a local Metabrowser.
//
// External server mode:
//   metab serve PATH --no-open --port 4890
//   node explorations/gui-demo/website/capture.mjs treemap 4890 "$OUT/treemap" [--poster-only]
//
// Self-hosted isolated corpus mode (clones HEAD into DEMO_HOME/src/metabrowser with
// real commit mtimes, restores the offline PR demo cache, and shuts down cleanly):
//   node explorations/gui-demo/website/capture.mjs overview --corpus "$OUT/overview" [--poster-only]
//
// Every capture enforces light theme, 1200x820 @ 2x (2400x1640 -> 1600x1094), settled
// active preview surfaces with zero loading/breathing states, and DOM hygiene checks
// against local paths, private emails, and stale test copy.
import { linkSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import { dirname, join } from "node:path";
import { setTimeout as pause } from "node:timers/promises";
import { launchChrome } from "../../../tests/dom/chrome-session.mjs";
import { buildCorpus, restoreCache, startServer, stopAll } from "../corpus.mjs";

const FPS = 30;
// 1200x820 @ 2x (2400x1640) matches vidtk's desktop window layout and resizes
// cleanly at the exact 1600x1094 showcase aspect ratio (1.4634 vs 1.4625).
const WIDTH = 1200;
const HEIGHT = 820;
const SCALE = 2;
const READY_MS = 180_000;

const BUSY_SELECTORS = [
  ".mb-delayed-loading",
  ".spinner",
  '[data-tone="refreshing"]',
  ".mb-refreshing",
  ".recent-loading",
  ".github-pull-summary-pending",
  ".tally-pending",
  ".github-pulls-change-pending",
  ".github-commits-diff-pending",
  '[class*="skeleton"]',
  '.metabrowser-diff-host .diff-file-view[aria-busy="true"]',
];

const HYGIENE_RULES = [
  { name: "private state path", pattern: /retake-github/i },
  { name: "local macOS/Linux user path", pattern: /(?:\/Users\/|\/home\/)[A-Za-z0-9._-]+/ },
  { name: "local Windows user path", pattern: /[A-Z]:\\Users\\[A-Za-z0-9._-]+/ },
  { name: "retired changelog.d directory", pattern: /\bchangelog\.d\b/ },
  { name: "KPress e2e fixture copy", pattern: /lazily load KaTeX/i },
  { name: "raw email address", pattern: /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/ },
];

/**
 * Parse CLI flags and positional arguments.
 * @param {string[]} argv
 */
function parseCli(argv) {
  let posterOnly = false;
  let useCorpus = false;
  let overwrite = false;
  /** @type {string[]} */
  const positional = [];
  for (const arg of argv) {
    if (arg === "--poster-only") {
      posterOnly = true;
    } else if (arg === "--corpus") {
      useCorpus = true;
    } else if (arg === "--overwrite") {
      overwrite = true;
    } else if (arg.startsWith("-")) {
      throw new Error(`Unknown flag: ${arg}`);
    } else {
      positional.push(arg);
    }
  }
  const scene = positional[0];
  const port = useCorpus ? null : positional[1];
  const output = useCorpus ? positional[1] : positional[2];
  return { scene, port, output, posterOnly, useCorpus, overwrite };
}

const shots = new Map([
  ["overview", overview],
  ["treemap", treemap],
  ["pulls", pulls],
  ["commits", commits],
  ["documents", documents],
  ["search", search],
  ["grouping", grouping],
]);

const cli = parseCli(process.argv.slice(2));
const shoot = shots.get(cli.scene);
const validPort =
  cli.useCorpus ||
  (cli.port !== null && /^\d+$/.test(cli.port) && +cli.port >= 1 && +cli.port <= 65535);
if (!shoot || !validPort || !cli.output) {
  const names = [...shots.keys()].join("|");
  throw new Error(
    `Usage: capture.mjs <${names}> <PORT|--corpus> <OUTPUT_DIR> [--poster-only] [--overwrite]`,
  );
}

const profilesDir = process.env.TMPDIR || os.tmpdir();
if (cli.overwrite) {
  rmSync(cli.output, { recursive: true, force: true });
  mkdirSync(cli.output, { recursive: true });
} else {
  mkdirSync(dirname(cli.output), { recursive: true });
  mkdirSync(cli.output);
}

let demoServer = null;
let browser = null;
let send;
let evaluate;
let waitFor;
let base = "";

const chrome =
  process.env.CHROME_PATH ??
  (process.platform === "darwin"
    ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    : "google-chrome");

// A suspended preview surface can retain identical controls in the DOM.
const element = (selector) =>
  `[...document.querySelectorAll(${JSON.stringify(selector)})].find(el => {
    const host = el.closest(".preview-surface-host");
    if (host && host.getAttribute("data-surface-state") !== "active") return false;
    return el.getClientRects().length > 0;
  })`;

const visible = (selector) => waitFor(`!!${element(selector)}`, READY_MS);

let frame = 0;
/** @type {Record<string, number>} */
const marks = { start: 0 };

const nextFramePath = () => join(cli.output, `${String(frame++).padStart(4, "0")}.png`);

function mark(name) {
  marks[name] = frame;
}

/**
 * Wait until the active preview surface is mounted, fonts are ready, and no loading,
 * refreshing, or skeleton/breathing indicators are visible.
 */
async function waitSettled() {
  await waitFor(
    `(() => {
      const pane = document.querySelector("#preview-pane");
      if (!pane || pane.hasAttribute("aria-busy") || pane.hasAttribute("data-preview-pending-claim")) {
        return false;
      }
      const files = document.querySelector("#tab-files");
      if (files && files.getAttribute("aria-busy") === "true") {
        return false;
      }
      const activeHost = pane.querySelector(':scope > .preview-surface-host[data-surface-state="active"]');
      const activeView = activeHost
        ? activeHost.children.length > 0
        : !!pane.querySelector(':scope > [data-active-view="true"], :scope > .pull-request-host, :scope > .git-commit-header');
      if (!activeView) {
        return false;
      }
      const busy = ${JSON.stringify(BUSY_SELECTORS)}.some(sel =>
        [...document.querySelectorAll(sel)].some(el => {
          if (el.closest(".tree-lazy-placeholder, .tree-children.collapsed")) return false;
          const host = el.closest(".preview-surface-host");
          if (host && host.getAttribute("data-surface-state") !== "active") return false;
          if (el.closest(".view-tab-panel-hidden, [hidden]")) return false;
          const style = getComputedStyle(el);
          if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) <= 0) {
            return false;
          }
          const r = el.getBoundingClientRect();
          return (
            r.width > 0 &&
            r.height > 0 &&
            r.bottom > 0 &&
            r.top < window.innerHeight &&
            r.right > 0 &&
            r.left < window.innerWidth
          );
        })
      );
      return !busy;
    })()`,
    READY_MS,
  );
  await evaluate(
    "document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))",
  );
}

/**
 * Fail fast if visible DOM text contains local machine paths, private emails, or stale copy.
 */
async function assertHygiene() {
  const text = await evaluate("document.body.innerText || ''");
  for (const rule of HYGIENE_RULES) {
    const match = text.match(rule.pattern);
    if (match) {
      throw new Error(`Hygiene check failed (${rule.name}): matched ${JSON.stringify(match[0])}`);
    }
  }
}

/** Clear accidental pane focus outline unless focus is intentionally shown (e.g. search). */
async function blurActive() {
  await evaluate(
    "if (document.activeElement instanceof HTMLElement) document.activeElement.blur()",
  );
  await pause(80);
}

/**
 * Record one lossless PNG frame and hard-link repeats for static holds.
 * @param {number} frames
 */
async function hold(frames) {
  const count = cli.posterOnly ? 1 : frames;
  const { data } = await send("Page.captureScreenshot", { format: "png" });
  const first = nextFramePath();
  writeFileSync(first, Buffer.from(data, "base64"), { flag: "wx" });
  for (let i = 1; i < count; i++) {
    linkSync(first, nextFramePath());
  }
}

/**
 * Enforce the pre-capture health gate: #nav-network-btn must be online (green), never
 * degraded, offline, disconnected, or manually offline.
 */
async function assertOnlineHealth() {
  await waitFor(
    `(() => {
      const btn = document.querySelector("#nav-network-btn");
      return (
        !!btn &&
        btn.getAttribute("data-health") === "online" &&
        btn.getAttribute("data-manual-offline") !== "true"
      );
    })()`,
    15_000,
  );
  const health = await evaluate(`(() => {
    const btn = document.querySelector("#nav-network-btn");
    return {
      health: btn?.getAttribute("data-health") ?? null,
      manualOffline: btn?.getAttribute("data-manual-offline") ?? null,
    };
  })()`);
  if (health.health !== "online" || health.manualOffline === "true") {
    throw new Error(
      `Health gate failed: #nav-network-btn must be online (green), got ${JSON.stringify(health)}`,
    );
  }
}

/** Capture and record the named poster frame after settling, health, and hygiene checks. */
async function capturePoster({ blur = true, holdFrames = 45 } = {}) {
  await waitSettled();
  await assertOnlineHealth();
  if (blur) {
    await blurActive();
  }
  await assertHygiene();
  mark("poster");
  await hold(holdFrames);
}

/**
 * Smooth cosine-eased scroll stepped frame-by-frame for constant playback velocity.
 * @param {string} selector @param {number} end @param {number} frames
 */
async function scroll(selector, end, frames) {
  if (cli.posterOnly) {
    return;
  }
  const pane = element(selector);
  const start = await evaluate(`${pane}.scrollTop`);
  for (let i = 1; i <= frames; i++) {
    const progress = (1 - Math.cos((Math.PI * i) / frames)) / 2;
    const y = Math.round(start + (end - start) * progress);
    await evaluate(`${pane}.scrollTop = ${y}`);
    await hold(1);
  }
}

async function movePointerAway() {
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: -1, y: -1 });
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
  await movePointerAway();
}

async function press(key, code, windowsVirtualKeyCode) {
  for (const type of ["rawKeyDown", "keyUp"]) {
    await send("Input.dispatchKeyEvent", { type, key, code, windowsVirtualKeyCode });
  }
}

/** 1. Repository Overview — poster framed at the top showing metrics, sparkline, and summary. */
async function overview() {
  await evaluate('document.querySelector("#preview-pane").scrollTop = 0');
  await waitSettled();
  await pause(400);
  await capturePoster({ blur: true, holdFrames: 60 });
  if (cli.posterOnly) {
    return;
  }
  const filesSummaryTop = await evaluate(`(() => {
    const pane = document.querySelector("#preview-pane");
    const headings = [...pane.querySelectorAll("h2, h3, .section-title, .folder-summary-header, [data-section]")];
    const target = headings.find(el => /FILES SUMMARY/i.test(el.textContent || ""));
    if (!target) return 560;
    return Math.max(0, Math.round(target.getBoundingClientRect().top + pane.scrollTop - 20));
  })()`);
  await scroll("#preview-pane", filesSummaryTop, 72);
  await waitSettled();
  await hold(78);
}

/** 2. Directory Treemap — Files <-> Bytes toggle + hover tooltip on Metabrowser checkout. */
async function treemap() {
  await click('[data-tab="treemap"]');
  await visible(".folder-treemap-host .tm-cell-label");
  await waitSettled();
  await pause(400);
  if (!cli.posterOnly) {
    await blurActive();
    await assertHygiene();
    await hold(75);
  }
  const bytes =
    '[data-active-view="true"] [data-chip-key="folder-rollup-metric"][data-chip-value="size"]';
  await click(bytes);
  await visible(`${bytes}[aria-checked="true"]`);
  await waitSettled();
  await pause(500);
  // Hover a lower-half folder label so the tooltip floats cleanly over the map, never the legend.
  const point = await evaluate(`(() => {
    const labels = [...document.querySelectorAll('.preview-surface-host[data-surface-state="active"] [data-active-view="true"] .tm-cell-label, #preview-pane > [data-active-view="true"] .tm-cell-label')];
    const preferred =
      labels.find(el => el.textContent?.trim() === "builtin_plugins/") ||
      labels.find(el => el.textContent?.trim() === "experiments/") ||
      labels.find(el => el.textContent?.trim() === "golden/") ||
      labels.find(el => el.textContent?.trim() === "src/");
    if (!preferred) return null;
    const r = preferred.getBoundingClientRect();
    return [r.x + Math.min(r.width / 2, 32), r.y + r.height / 2];
  })()`);
  if (point) {
    await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: point[0], y: point[1] });
    await pause(350);
  }
  await capturePoster({ blur: true, holdFrames: 105 });
  await movePointerAway();
}

/** Scroll an element into view inside its own scroll container without scrolling `window`. */
async function scrollSidebarTo(selector) {
  await evaluate(`(() => {
    const container = document.querySelector("#tree-content");
    const el = document.querySelector(${JSON.stringify(selector)});
    if (!container || !el) return;
    const cRect = container.getBoundingClientRect();
    const eRect = el.getBoundingClientRect();
    const target = container.scrollTop + (eRect.top - cRect.top) - Math.round(cRect.height * 0.25);
    container.scrollTop = Math.max(0, target);
    window.scrollTo(0, 0);
  })()`);
  await pause(120);
}

/** 3. Pull Requests & Native GitHub Stacked PRs — nav scroll -> Stack Overview -> multiple PRs (Docs, Split Diff, Guided Review). */
async function pulls() {
  await click('.nav-tab-bar [data-tab="pulls"]');
  await visible(".github-pulls-row[data-number]");
  await click('[data-pulls-filter="all"]');
  await visible('[data-pulls-filter="all"][aria-selected="true"]');
  await waitSettled();
  await assertOnlineHealth();

  if (!cli.posterOnly) {
    await blurActive();
    await assertHygiene();
    await hold(18);
    // Scroll the Pulls nav column to showcase real PR volume and native GitHub stacked PR groups.
    await scroll("#tree-content", 460, 42);
    await hold(14);
    await scroll("#tree-content", 140, 28);
    await hold(10);
  }

  // Locate and expand the 7-PR native GitHub stack (#1416) inside #tree-content (never scrolling window).
  await waitFor(
    "!!document.querySelector('.github-pulls-stack-row[data-stack=\"1416\"]')",
    READY_MS,
  );
  await scrollSidebarTo('.github-pulls-stack-row[data-stack="1416"]');
  if (
    !(await evaluate("!!document.querySelector('.github-pulls-whole-row[data-stack=\"1416\"]')"))
  ) {
    await click('.github-pulls-stack-row[data-stack="1416"]');
    await visible('.github-pulls-whole-row[data-stack="1416"]');
  }
  await waitSettled();

  // Open Stack Overview (/stack/1416) to showcase native multi-PR stack navigation and combined diff.
  await click('.github-pulls-whole-row[data-stack="1416"]');
  await visible(".pull-stack-host > .github-pull-header");
  await waitSettled();
  await assertOnlineHealth();
  // Expand the stack members card inside Stack Overview so all 7 stacked PR layers are clearly visible.
  if (
    await evaluate(
      '!!document.querySelector(".pull-stack-host .github-pull-stack-members-body-collapsed")',
    )
  ) {
    await click(".pull-stack-host .github-pull-stack-members-toggle");
    await waitSettled();
  }
  await evaluate('document.querySelector("#preview-pane").scrollTop = 0; window.scrollTo(0, 0);');
  await scrollSidebarTo('.github-pulls-stack-row[data-stack="1416"]');
  await waitSettled();
  await pause(350);

  // Poster showcases green Cloud Status, expanded 7-PR Stack #1416 in nav, Stack Overview, and combined Split Diff.
  await capturePoster({ blur: true, holdFrames: 48 });
  if (cli.posterOnly) {
    return;
  }

  // Scroll through Stack #1416's combined Split Diff.
  await scroll("#preview-pane", 540, 44);
  await hold(20);

  // Click into stacked pull request 1425 (7/7 in stack 1416) and browse its rendered Markdown Docs diff.
  await scrollSidebarTo('.github-pulls-row[data-number="1425"]');
  await click('.github-pulls-row[data-number="1425"]');
  await waitFor(
    'document.querySelector(".github-pull-header .github-pull-number")?.innerText.includes("#1425")',
    READY_MS,
  );
  await waitSettled();
  await evaluate("window.scrollTo(0, 0)");
  await hold(18);
  await press("d", "KeyD", 68);
  await waitSettled();
  await pause(300);
  await hold(26);
  await scroll("#preview-pane", 340, 34);
  await hold(16);

  // Click a second PR in the same stack (#1421, 4/7) and browse its syntax-highlighted Split Diff.
  await scrollSidebarTo('.github-pulls-row[data-number="1421"]');
  await click('.github-pulls-row[data-number="1421"]');
  await waitFor(
    'document.querySelector(".github-pull-header .github-pull-number")?.innerText.includes("#1421")',
    READY_MS,
  );
  await waitSettled();
  await press("g", "KeyG", 71);
  await waitFor(
    "!!document.querySelector('.preview-surface-host[data-surface-state=\"active\"] .metabrowser-diff-host .diff-file-view, .metabrowser-diff-host .diff-file-view')",
    READY_MS,
  );
  await waitSettled();
  await evaluate("window.scrollTo(0, 0)");
  await pause(300);
  await hold(26);
  await scroll("#preview-pane", 420, 36);
  await hold(16);

  // Jump to Guided Review pull request 974 and step into Step 1 with its cited syntax-highlighted diff.
  await send("Page.navigate", { url: `${base}/pull/974` });
  await waitFor(
    'document.querySelector(".github-pull-header .github-pull-number")?.innerText.includes("#974")',
    READY_MS,
  );
  await visible(".github-pull-guided-review .github-pull-guide-steps-number");
  await waitSettled();
  await evaluate(`(() => {
    const links = [...document.querySelectorAll('.preview-surface-host[data-surface-state="active"] .github-pull-guided-review .github-pull-guide-steps-link, .github-pull-guided-review .github-pull-guide-steps-link')];
    links[1]?.click();
    window.scrollTo(0, 0);
  })()`);
  await waitFor(
    '!!document.querySelector(".github-pull-guided-review .diff-file-view, .github-pull-guided-review .metabrowser-diff-host, .github-pull-guided-review pre")',
    READY_MS,
  );
  await waitSettled();
  await assertOnlineHealth();
  await pause(300);
  await hold(34);
  await scroll("#preview-pane", 320, 30);
  await hold(22);
}

/** 4. Git Commit Graph & Local Diffs — multi-branch graph + syntax-highlighted Split Diff. */
async function commits() {
  await click('.nav-tab-bar [data-tab="git"]');
  await visible("#tab-git .git-graph-row[data-ordinal]");
  await waitSettled();
  // Pick a visible recent code commit with a compact header and clean syntax-highlighted Split Diff.
  const ordinal = await evaluate(`(() => {
    const rows = [...document.querySelectorAll("#tab-git .git-graph-row[data-ordinal]")].slice(0, 15);
    const match =
      rows.find(row => /\\b(feat|fix)\\(macos\\):/i.test(row.textContent || "")) ||
      rows.find(row => /\\b(perf|fix|feat)\\((table|diff|syntax|cache|github|ui|plugins)/i.test(row.textContent || "")) ||
      rows[0];
    if (match) match.scrollIntoView({ block: "nearest" });
    return match ? match.getAttribute("data-ordinal") : "0";
  })()`);
  await click(`#tab-git .git-graph-row[data-ordinal="${ordinal}"]`);
  await waitFor(
    `!!document.querySelector('#tab-git .git-graph-row.selected[data-ordinal="${ordinal}"]')`,
    READY_MS,
  );
  await waitFor(
    "!!document.querySelector('.preview-surface-host[data-surface-state=\"active\"] .metabrowser-diff-host .diff-file-view, .metabrowser-diff-host .diff-file-view')",
    READY_MS,
  );
  // Ensure Split view is active.
  const splitSelector =
    '.preview-surface-host[data-surface-state="active"] [data-chip-key="diff-layout"][data-chip-value="split"], [data-chip-key="diff-layout"][data-chip-value="split"]';
  if (await evaluate(`!!${element(splitSelector)}`)) {
    await click(splitSelector);
  }
  await waitSettled();
  await evaluate('document.querySelector("#preview-pane").scrollTop = 0');
  await waitSettled();
  await pause(450);
  await capturePoster({ blur: true, holdFrames: 54 });
  if (cli.posterOnly) {
    return;
  }
  await scroll("#preview-pane", 420, 72);
  await hold(48);
}

/** 5. Rich Markdown Docs — real engineering docs with Mermaid, wide tables, KaTeX, and blue TOC. */
async function documents() {
  await send("Page.navigate", { url: `${base}/view/docs/project/architecture/arch-sqlite.md` });
  await visible(".kpress-toc");
  await visible('[data-kpress-diagram-status="rendered"]');
  // Collapse left nav so the docked blue CONTENTS rail anchors cleanly on the right.
  if (!(await evaluate('!!document.querySelector(".container[data-nav-collapsed]")'))) {
    await press("\\", "Backslash", 220);
    await visible(".container[data-nav-collapsed]");
  }
  await waitSettled();
  await pause(500);
  // Frame the SQLite Taxonomy heading, compact Mermaid architecture diagram, and wide table.
  const diagramStart = await evaluate(`(() => {
    const pane = document.querySelector("#preview-pane");
    const heading = [...pane.querySelectorAll("h2")].find(h =>
      /SQLite Taxonomy/i.test(h.innerText || "")
    );
    if (!heading) return 0;
    return Math.max(0, Math.round(heading.getBoundingClientRect().top + pane.scrollTop - 24));
  })()`);
  await evaluate(`document.querySelector("#preview-pane").scrollTop = ${diagramStart}`);
  await waitSettled();
  await pause(450);
  await capturePoster({ blur: true, holdFrames: 54 });
  if (cli.posterOnly) {
    return;
  }
  // Scroll smoothly across the Mermaid diagram into the wide taxonomy table.
  await scroll("#preview-pane", diagramStart + 420, 60);
  await hold(36);
  // Transition to docs/design-system.md Optical Fontset Calibration to showcase KaTeX equations.
  await send("Page.navigate", { url: `${base}/view/docs/design-system.md` });
  await visible(".kpress-toc");
  await waitFor('!!document.querySelector(".katex-display")', READY_MS);
  await waitSettled();
  const mathTop = await evaluate(`(() => {
    const pane = document.querySelector("#preview-pane");
    const heading = [...pane.querySelectorAll("h3")].find(h =>
      /Optical Fontset Calibration/i.test(h.innerText || "")
    );
    if (!heading) return 0;
    return Math.max(0, Math.round(heading.getBoundingClientRect().top + pane.scrollTop - 24));
  })()`);
  await evaluate(`document.querySelector("#preview-pane").scrollTop = ${mathTop}`);
  await waitSettled();
  await pause(400);
  await hold(48);
}

/** 6. Quick Search — T file jump and # PR jump floating over Commits / Pulls. */
async function search() {
  await click('.nav-tab-bar [data-tab="git"]');
  await visible("#tab-git .git-graph-row[data-ordinal]");
  await waitSettled();
  // Select a visible recent code commit in the background so the palette floats over code + commit graph.
  const ordinal = await evaluate(`(() => {
    const rows = [...document.querySelectorAll("#tab-git .git-graph-row[data-ordinal]")].slice(0, 15);
    const match =
      rows.find(row => /\\b(feat|fix)\\(macos\\):/i.test(row.textContent || "")) ||
      rows.find(row => /\\b(perf|fix|feat)\\((table|diff|syntax|cache|github|ui|plugins)/i.test(row.textContent || "")) ||
      rows[0];
    if (match) match.scrollIntoView({ block: "nearest" });
    return match ? match.getAttribute("data-ordinal") : "0";
  })()`);
  await click(`#tab-git .git-graph-row[data-ordinal="${ordinal}"]`);
  await waitSettled();
  await pause(300);
  await press("t", "KeyT", 84);
  await visible(".search-palette-overlay:not([hidden]) .search-palette-input:focus");
  const query = "design-system.md";
  if (cli.posterOnly) {
    await send("Input.insertText", { text: query });
  } else {
    for (const ch of query) {
      await send("Input.insertText", { text: ch });
      await hold(2);
    }
  }
  await waitFor(
    `(() => {
      const selected = document.querySelector('.search-palette-overlay:not([hidden]) [role="option"][aria-selected="true"]');
      const spinning = [...document.querySelectorAll('.search-palette-overlay .spinner')].some(el => el.getClientRects().length > 0);
      return !!selected && selected.textContent.includes("design-system.md") && !spinning;
    })()`,
    READY_MS,
  );
  await pause(250);
  // Keep focus inside the Quick Search input for the poster!
  await capturePoster({ blur: false, holdFrames: 42 });
  if (cli.posterOnly) {
    return;
  }
  await press("Enter", "Enter", 13);
  await waitFor('!document.querySelector(".search-palette-overlay:not([hidden])")', READY_MS);
  await waitSettled();
  await pause(350);
  await hold(30);
}

/** 7. Grouping & Recent — By age (fresh commit badges) + By file type on a real Git checkout. */
async function grouping() {
  await evaluate('document.querySelector("#preview-pane").scrollTop = 0');
  await waitSettled();
  // Scroll main pane to Files Summary + embedded treemap so Grouping looks distinct from Overview.
  const summaryTop = await evaluate(`(() => {
    const pane = document.querySelector("#preview-pane");
    const headings = [...pane.querySelectorAll("h2, h3, .section-title, .folder-summary-header")];
    const target = headings.find(el => /FILES SUMMARY/i.test(el.textContent || ""));
    return target ? Math.max(0, Math.round(target.getBoundingClientRect().top + pane.scrollTop - 16)) : 0;
  })()`);
  if (summaryTop > 0) {
    await evaluate(`document.querySelector("#preview-pane").scrollTop = ${summaryTop}`);
  }
  if (!cli.posterOnly) {
    await blurActive();
    await assertHygiene();
    await hold(30);
  }
  // Group by age first so fresh recency buckets and age badges shine.
  await click('[data-chip-menu-toggle="group"]');
  await pause(250);
  if (!cli.posterOnly) {
    await hold(24);
  }
  await click('#filter-group-menu [data-chip-value="age"]');
  await visible('#tab-files:not([aria-busy="true"]) .tree-section[data-tree-group]');
  await waitSettled();
  await pause(450);
  await capturePoster({ blur: true, holdFrames: 54 });
  if (cli.posterOnly) {
    return;
  }
  // Then switch to By file type and scroll the grouped tree.
  await click('[data-chip-menu-toggle="group"]');
  await pause(250);
  await hold(24);
  await click('#filter-group-menu [data-chip-value="type"]');
  await visible('#tab-files:not([aria-busy="true"]) .tree-section[data-tree-group]');
  await waitSettled();
  await pause(450);
  await hold(42);
  await scroll("#tree-content", 240, 45);
  await hold(30);
}

try {
  let port = cli.port;
  if (cli.useCorpus) {
    buildCorpus();
    restoreCache();
    // Always film with live `gh` so Cloud Status stays online (green) across every clip and poster.
    demoServer = await startServer({ github: "live" });
    port = String(demoServer.port);
  }
  base = `http://127.0.0.1:${port}`;

  browser = await launchChrome(chrome, {
    profiles: profilesDir,
    startBoundMs: READY_MS,
    width: WIDTH,
    height: HEIGHT,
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
  ({ send, evaluate, waitFor } = browser);

  await send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await send("Emulation.setDeviceMetricsOverride", {
    width: WIDTH,
    height: HEIGHT,
    deviceScaleFactor: SCALE,
    mobile: false,
  });
  await send("Page.navigate", { url: `${base}/view/` });
  await waitFor('document.readyState === "complete"', READY_MS);
  await visible("#tab-files .tree-item");
  await waitSettled();
  await assertOnlineHealth();
  await pause(450);
  await shoot();
  mark("end");
  writeFileSync(
    join(cli.output, "marks.json"),
    `${JSON.stringify(
      {
        scene: cli.scene,
        fps: FPS,
        width: WIDTH * SCALE,
        height: HEIGHT * SCALE,
        frames: frame,
        marks,
      },
      null,
      2,
    )}\n`,
  );
  console.log(`${cli.scene} captured ${frame} frame(s) at ${FPS} fps in ${cli.output}`);
} finally {
  if (browser) {
    await browser.close();
  }
  if (demoServer) {
    await stopAll();
  }
}
