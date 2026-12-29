// Generate a static HTML review gallery for recorded GUI demos under attic/gui-demo/,
// styled directly by Metabrowser's own stylesheet (src/metabrowser/static/styles.css)
// and design tokens, and optionally serve it over localhost with HTTP Range support for
// instant video scrubbing during iterative review.
//
//   node explorations/gui-demo/demo.mjs --review              # write attic/gui-demo/review.html
//   node explorations/gui-demo/demo.mjs --review --serve      # write + serve on 127.0.0.1:47891
//   node explorations/gui-demo/demo.mjs --review --serve --port 47892
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { OUT, REPO, scenarioStem } from "./corpus.mjs";

const README_BUDGET_BYTES = 5 * 1024 * 1024;
const DEFAULT_PORT = 47891;
const STYLESHEET = path.join(REPO, "src", "metabrowser", "static", "styles.css");
const ICON_FILE = path.join(REPO, "images", "metabrowser-icon.png");

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
  ".svg": "image/svg+xml",
  ".mp4": "video/mp4",
  ".webp": "image/webp",
  ".png": "image/png",
  ".gif": "image/gif",
  ".webm": "video/webm",
  ".json": "application/json; charset=utf-8",
};

/**
 * Locate KPress's vendored static assets (Source Sans 3 Variable font faces) in the
 * checkout's `.venv`, if installed, so served review pages render in the exact Clean
 * interface font set Metabrowser uses.
 * @returns {string | null}
 */
function findKpressStaticDir() {
  const libDir = path.join(REPO, ".venv", "lib");
  if (!fs.existsSync(libDir)) {
    return null;
  }
  for (const entry of fs.readdirSync(libDir)) {
    const candidate = path.join(libDir, entry, "site-packages", "kpress", "format", "static");
    if (fs.existsSync(path.join(candidate, "css", "style-tokens.css"))) {
      return candidate;
    }
  }
  return null;
}

/**
 * @typedef {{
 *   name: string,
 *   scenario: string,
 *   about: string,
 *   stem: string,
 *   mp4: { rel: string, bytes: number, mtimeMs: number } | null,
 *   webp: { rel: string, bytes: number, mtimeMs: number } | null,
 *   still: { rel: string, bytes: number, mtimeMs: number } | null,
 *   durationSeconds: number | null,
 *   width: number | null,
 *   height: number | null,
 *   fps: number | null,
 *   capturedFrames: number | null,
 *   takeOk: boolean | null,
 *   takeFailures: string[],
 *   steps: { index: number, t: number, label: string, caption: string | null }[],
 * }} ReviewCard
 */

/** @param {string} file */
function readJsonSafe(file) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    return null;
  }
}

/** @param {string} dir @param {string} fileName @param {string} demoName */
function assetInfo(dir, fileName, demoName) {
  const full = path.join(dir, fileName);
  if (!fs.existsSync(full)) {
    return null;
  }
  const stat = fs.statSync(full);
  return {
    rel: `${encodeURIComponent(demoName)}/${encodeURIComponent(fileName)}`,
    bytes: stat.size,
    mtimeMs: Math.round(stat.mtimeMs),
  };
}

/**
 * Extract step timestamps and captions from track.jsonl for clickable timeline seeking.
 * @param {string} trackFile
 * @returns {{ index: number, t: number, label: string, caption: string | null }[]}
 */
function readStepTimeline(trackFile) {
  if (!fs.existsSync(trackFile)) {
    return [];
  }
  /** @type {Map<number, { index: number, t: number, label: string, caption: string | null }>} */
  const byStep = new Map();
  /** @type {Map<number, string>} */
  const pendingCaptions = new Map();
  for (const line of fs.readFileSync(trackFile, "utf8").split("\n")) {
    if (!line.trim()) {
      continue;
    }
    let rec;
    try {
      rec = JSON.parse(line);
    } catch {
      continue;
    }
    if (rec.kind === "step" && rec.phase === "begin" && typeof rec.step === "number") {
      const text = [rec.verb, rec.argument].filter(Boolean).join(" ").trim() || "step";
      byStep.set(rec.step, {
        index: rec.step + 1,
        t: Math.max(0, Number(rec.t) || 0),
        label: text,
        caption: pendingCaptions.get(rec.step) ?? null,
      });
    } else if (rec.kind === "caption" && typeof rec.step === "number") {
      const text = String(rec.text ?? "");
      const existing = byStep.get(rec.step);
      if (existing) {
        existing.caption = text;
      } else if (text) {
        pendingCaptions.set(rec.step, text);
      }
    } else if (rec.kind === "callout" && typeof rec.step === "number" && rec.out !== true) {
      const text = [rec.title, rec.body].filter(Boolean).join(" — ");
      const existing = byStep.get(rec.step);
      if (existing && !existing.caption) {
        existing.caption = text || null;
      } else if (text && !pendingCaptions.has(rec.step)) {
        pendingCaptions.set(rec.step, text);
      }
    }
  }
  return [...byStep.values()].sort((a, b) => a.index - b.index);
}

/**
 * Collect metadata for each named demo in `demos`.
 * @param {Record<string, { scenario: string, about: string }>} demos
 * @returns {ReviewCard[]}
 */
export function collectReviewCards(demos) {
  /** @type {ReviewCard[]} */
  const cards = [];
  for (const [name, demo] of Object.entries(demos)) {
    const dir = path.join(OUT, name);
    const stem = scenarioStem(demo.scenario);
    const mp4 = assetInfo(dir, `${stem}.mp4`, name);
    const webp = assetInfo(dir, `${stem}.webp`, name);
    const still = assetInfo(dir, `${stem}.png`, name);
    const mp4Receipt = readJsonSafe(path.join(dir, `${stem}.mp4.json`));
    const takeReceipt = readJsonSafe(path.join(dir, `${stem}.take`, "receipt.json"));
    const steps = readStepTimeline(path.join(dir, `${stem}.take`, "track.jsonl"));
    const cap = mp4Receipt?.video ?? null;
    const duration =
      typeof cap?.duration_seconds === "number"
        ? cap.duration_seconds
        : typeof takeReceipt?.duration_seconds === "number"
          ? takeReceipt.duration_seconds
          : null;
    cards.push({
      name,
      scenario: demo.scenario,
      about: demo.about,
      stem,
      mp4,
      webp,
      still,
      durationSeconds: duration,
      width: typeof cap?.width === "number" ? cap.width : null,
      height: typeof cap?.height === "number" ? cap.height : null,
      fps: typeof cap?.fps === "number" ? cap.fps : null,
      capturedFrames:
        typeof takeReceipt?.frames?.captured === "number" ? takeReceipt.frames.captured : null,
      takeOk: typeof takeReceipt?.ok === "boolean" ? takeReceipt.ok : null,
      takeFailures: Array.isArray(takeReceipt?.failures) ? takeReceipt.failures.map(String) : [],
      steps,
    });
  }
  return cards;
}

/** @param {string} text */
function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

/** @param {string} fromDir @param {string} toFile */
function relPosix(fromDir, toFile) {
  return path.relative(fromDir, toFile).split(path.sep).join("/");
}

/**
 * Render the review HTML document using Metabrowser's own stylesheet and design tokens.
 * @param {ReviewCard[]} cards
 * @param {string} generatedIso
 * @param {{ styleHref?: string, fontHref?: string | null }} [assets]
 */
export function renderReviewHtml(cards, generatedIso, assets = {}) {
  const kpressDir = findKpressStaticDir();
  const styleHref = assets.styleHref ?? relPosix(OUT, STYLESHEET);
  const iconHref = assets.iconHref ?? (fs.existsSync(ICON_FILE) ? relPosix(OUT, ICON_FILE) : null);
  const fontHref =
    assets.fontHref !== undefined
      ? assets.fontHref
      : kpressDir !== null
        ? relPosix(OUT, path.join(kpressDir, "css", "style-tokens.css"))
        : null;
  const payload = JSON.stringify({
    generatedIso,
    readmeBudgetBytes: README_BUDGET_BYTES,
    cards,
  }).replaceAll("</", "<\\/");

  const fontLink = fontHref ? `    <link rel="stylesheet" href="${escapeHtml(fontHref)}" />\n` : "";

  return `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Metabrowser · GUI Video Review</title>
    <script>
      (function () {
        try {
          var saved = localStorage.getItem("metabrowser.demo.review.theme.v1");
          if (saved === "dark") {
            document.documentElement.dataset.theme = "dark";
          }
        } catch {}
      })();
    </script>
${fontLink}    <link rel="stylesheet" href="${escapeHtml(styleHref)}" />
    <style>
      /* Page-layout stylesheet for the demo review gallery.
         All colors, typography, radii, elevation, focus rings, and control
         primitives (.btn, .btn-primary, .field-textarea, .panel-card,
         .panel-card-head, .toolbar-divider, .chip, .chip-group,
         .file-header-badge, .badge-*, .size, .kbd,
         .section-disclosure-trigger, .disclosure-toggle, .heading-tally)
         come directly from src/metabrowser/static/styles.css. */

      html.theme-anim body.standalone-page,
      html.theme-anim .review-topbar,
      html.theme-anim .panel-card,
      html.theme-anim .panel-card-head,
      html.theme-anim .review-media,
      html.theme-anim .review-controls,
      html.theme-anim .review-stats,
      html.theme-anim .review-timeline,
      html.theme-anim .review-dock,
      html.theme-anim .review-dock-head {
        transition: var(--theme-transition);
      }

      /* ── Top bar (follows .app-header / .nav-toolbar-row rhythm) ── */
      .review-topbar {
        position: sticky;
        top: 0;
        z-index: var(--z-overlay);
        background: var(--header-bg);
        color: var(--header-text);
        border-bottom: 1px solid var(--border);
        box-shadow: var(--shadow-sm);
      }
      .review-topbar-inner {
        max-width: 1760px;
        margin: 0 auto;
        padding: var(--pane-header-padding-y) var(--content-padding-x);
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: var(--nav-toolbar-gap) 16px;
      }
      .review-identity {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: var(--page-title-gap);
        min-width: 0;
      }
      .review-brand {
        display: inline-flex;
        align-items: center;
        gap: var(--tree-icon-gap);
        color: var(--text);
        font-size: var(--body-font-size);
        font-weight: var(--weight-bold);
        line-height: var(--page-title-line-height);
      }
      .review-brand img {
        width: 22px;
        height: 22px;
        border-radius: 5px;
        flex: none;
      }
      .review-meta {
        color: var(--muted);
        font-size: var(--body-font-size);
        font-variant-numeric: var(--tabular-numerals);
      }
      .review-toolbar {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: var(--nav-toolbar-gap);
      }

      /* ── Main gallery grid ── */
      .review-main {
        max-width: 1760px;
        margin: 0 auto;
        padding: var(--content-padding-y) var(--content-padding-x) 140px;
      }
      .review-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(620px, 1fr));
        gap: 20px;
      }
      .review-grid.theater {
        grid-template-columns: minmax(0, var(--content-wide-max-width));
        justify-content: center;
      }

      /* ── Demo card typography slots (envelope from .panel-card) ── */
      .review-card-head-row {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }
      .review-card-title-group {
        display: inline-flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 8px;
        min-width: 0;
      }
      .review-card-title {
        font-family: var(--font-sans);
        font-size: var(--body-font-size);
        font-weight: var(--weight-bold);
        color: var(--text);
        line-height: 1.3;
      }
      .review-card-scenario {
        font-family: var(--font-sans);
        font-size: var(--nav-font-size);
        color: var(--muted);
      }
      .review-card-about {
        font-family: var(--font-sans);
        font-size: var(--nav-font-size);
        color: var(--muted);
      }
      .review-card-badge {
        font-variant-numeric: var(--tabular-numerals);
      }

      /* ── Media stage ── */
      .review-media {
        position: relative;
        background: var(--viz-surface-sunken);
        border-bottom: 1px solid var(--border);
        aspect-ratio: 2544 / 1924;
        display: grid;
        place-items: center;
      }
      .review-media video,
      .review-media img {
        width: 100%;
        height: 100%;
        object-fit: contain;
        display: block;
      }
      .review-empty {
        color: var(--muted);
        font-size: var(--body-font-size);
        text-align: center;
        padding: var(--content-padding-x);
      }

      /* ── Card controls & metadata rows ── */
      .review-controls {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: var(--nav-toolbar-gap) 12px;
        padding: 8px var(--boxed-prose-padding-inline);
        background: var(--viz-surface-raised);
        border-bottom: 1px solid var(--border);
      }
      .review-controls-group {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: var(--nav-toolbar-gap);
      }
      .review-timecode {
        font-family: var(--font-sans);
        font-size: var(--nav-font-size);
        font-weight: var(--weight-medium);
        font-variant-numeric: var(--tabular-numerals);
        color: var(--text);
        min-width: 96px;
      }
      .review-stats {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: 4px 12px;
        padding: 7px var(--boxed-prose-padding-inline);
        font-family: var(--font-sans);
        font-size: var(--nav-font-size);
        font-variant-numeric: var(--tabular-numerals);
        color: var(--muted);
        background: var(--viz-surface);
      }
      .review-stat {
        display: inline-flex;
        align-items: baseline;
        gap: 4px;
      }
      .review-stat-value {
        color: var(--text);
        font-weight: var(--weight-bold);
      }
      .review-size-ok {
        color: var(--status-success-text);
        font-weight: var(--weight-bold);
      }
      .review-size-warn {
        color: var(--status-warning-text);
        font-weight: var(--weight-bold);
      }

      /* ── Step timeline disclosure ── */
      .review-timeline {
        border-top: 1px solid var(--border);
        padding: 7px var(--boxed-prose-padding-inline);
        background: var(--viz-surface);
      }
      .review-timeline-trigger {
        font-size: var(--label-font-size);
        font-weight: var(--label-font-weight);
        letter-spacing: var(--label-letter-spacing);
        text-transform: var(--label-text-transform);
        color: var(--label-color);
      }
      .review-timeline-trigger:hover {
        color: var(--text);
      }
      .review-timeline-trigger:focus-visible {
        outline: var(--focus-ring-width) solid var(--focus-ring-color);
        outline-offset: var(--focus-ring-offset-outset);
      }
      .review-step-list {
        margin-top: 8px;
      }
      .review-step-list[hidden] {
        display: none;
      }
      .review-step-time {
        color: var(--muted);
        font-variant-numeric: var(--tabular-numerals);
        margin-inline-end: 5px;
      }

      /* ── Timestamped feedback notes dock ── */
      .review-dock {
        position: fixed;
        right: var(--content-padding-x);
        bottom: var(--content-padding-y);
        width: min(520px, calc(100vw - 2 * var(--content-padding-x)));
        background: var(--viz-surface);
        border: 1px solid var(--viz-border-strong);
        border-radius: var(--radius-document);
        box-shadow: var(--shadow-lg);
        z-index: var(--z-overlay);
      }
      .review-dock-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        min-height: var(--section-bar-height);
        padding: 6px 12px;
        background: var(--panel-header-bg);
        border-bottom: 1px solid var(--border);
      }
      .review-dock.collapsed .review-dock-head {
        border-bottom: 0;
      }
      .review-dock-title {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: var(--label-font-size);
        font-weight: var(--label-font-weight);
        letter-spacing: var(--label-letter-spacing);
        text-transform: var(--label-text-transform);
        color: var(--text);
      }
      .review-dock-body {
        padding: 10px 12px;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .review-dock.collapsed .review-dock-body {
        display: none;
      }
      .review-dock-textarea {
        min-height: 96px;
      }
      .review-dock-actions {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }
      .review-dock-hint {
        font-size: var(--nav-font-size);
        color: var(--muted);
      }
      .review-dock-buttons {
        display: inline-flex;
        align-items: center;
        gap: var(--nav-toolbar-gap);
      }
      .review-shortcuts {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: var(--kbd-font-size);
        color: var(--muted);
      }
      @media (max-width: 720px) {
        .review-grid {
          grid-template-columns: 1fr;
        }
      }
    </style>
  </head>
  <body class="standalone-page">
    <header class="review-topbar">
      <div class="review-topbar-inner">
        <div class="review-identity">
          <div class="review-brand">
            ${iconHref ? `<img src="${escapeHtml(iconHref)}" alt="" />` : ""}
            <span>Metabrowser GUI Video Review</span>
          </div>
          <span id="review-summary" class="review-meta"></span>
        </div>

        <div class="review-toolbar">
          <div class="chip-group" data-layout="joined" data-select="one" role="radiogroup" aria-label="Layout">
            <button type="button" id="layout-grid" class="chip" role="radio" aria-checked="true">Grid</button>
            <button type="button" id="layout-theater" class="chip" role="radio" aria-checked="false">Theater</button>
          </div>

          <div class="chip-group" data-layout="joined" data-select="one" role="radiogroup" aria-label="Playback speed" id="speed-group">
            <button type="button" class="chip" role="radio" data-speed="0.5" aria-checked="false">0.5×</button>
            <button type="button" class="chip" role="radio" data-speed="1" aria-checked="true">1×</button>
            <button type="button" class="chip" role="radio" data-speed="1.5" aria-checked="false">1.5×</button>
          </div>

          <span class="toolbar-divider" aria-hidden="true"></span>

          <button type="button" id="play-all" class="btn">Play all</button>
          <button type="button" id="pause-all" class="btn">Pause all</button>
          <button type="button" id="toggle-unrecorded" class="chip chip-toggle" aria-pressed="false">Show all demos</button>
          <button type="button" id="reload-page" class="btn">Reload page</button>

          <span class="toolbar-divider" aria-hidden="true"></span>

          <div class="chip-group" data-layout="joined" data-select="one" role="radiogroup" aria-label="Theme" id="theme-group">
            <button type="button" class="chip" role="radio" data-theme-choice="light" aria-checked="true">Light</button>
            <button type="button" class="chip" role="radio" data-theme-choice="dark" aria-checked="false">Dark</button>
          </div>
        </div>
      </div>
    </header>

    <main class="review-main">
      <div id="grid" class="review-grid"></div>
    </main>

    <aside id="feedback-dock" class="review-dock collapsed" aria-label="Timestamped feedback notes">
      <div class="review-dock-head">
        <span class="review-dock-title">
          <span>Feedback Notes</span>
          <span id="notes-count" class="heading-tally"></span>
        </span>
        <button type="button" id="toggle-dock" class="btn disclosure-toggle" aria-expanded="false">Expand</button>
      </div>
      <div class="review-dock-body">
        <textarea
          id="feedback-text"
          class="field-textarea review-dock-textarea"
          placeholder="Click “+ Note @ time” on any video to capture exact timestamps, then copy and paste into chat…"
        ></textarea>
        <div class="review-dock-actions">
          <span id="copy-status" class="review-dock-hint">Saved locally in browser storage</span>
          <div class="review-dock-buttons">
            <span class="review-shortcuts"><kbd class="kbd">Esc</kbd> hide</span>
            <button type="button" id="clear-notes" class="btn">Clear</button>
            <button type="button" id="copy-notes" class="btn btn-primary">Copy feedback</button>
          </div>
        </div>
      </div>
    </aside>

    <script id="review-data" type="application/json">${payload}</script>
    <script>
      const DATA = JSON.parse(document.getElementById("review-data").textContent);
      const FEATURED = new Set([
        "quick-macos-frame",
        "files-macos-frame",
        "pulse-macos-frame",
        "pulls-macos-frame",
      ]);
      const NOTES_KEY = "metabrowser.demo.review.notes.v1";
      const THEME_KEY = "metabrowser.demo.review.theme.v1";
      let showAll = false;
      let globalSpeed = 1;

      requestAnimationFrame(() => {
        document.documentElement.classList.add("theme-anim");
      });

      const fmtBytes = (n) =>
        n == null
          ? "—"
          : n >= 1048576
            ? (n / 1048576).toFixed(2) + " MB"
            : (n / 1024).toFixed(0) + " KB";

      const fmtTime = (s) => {
        if (!Number.isFinite(s)) return "0:00.0";
        const m = Math.floor(s / 60);
        const r = s - m * 60;
        return m + ":" + (r < 10 ? "0" : "") + r.toFixed(1);
      };

      const fmtGenerated = (iso) => {
        const d = new Date(iso);
        if (Number.isNaN(d.getTime())) return iso;
        return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
      };

      // Theme radio group synced with html[data-theme="dark"]
      const themeButtons = [...document.querySelectorAll("#theme-group .chip")];
      function applyTheme(choice) {
        const dark = choice === "dark";
        if (dark) {
          document.documentElement.dataset.theme = "dark";
        } else {
          delete document.documentElement.dataset.theme;
        }
        try {
          localStorage.setItem(THEME_KEY, dark ? "dark" : "light");
        } catch {}
        for (const btn of themeButtons) {
          btn.setAttribute("aria-checked", String(btn.dataset.themeChoice === (dark ? "dark" : "light")));
        }
      }
      applyTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
      for (const btn of themeButtons) {
        btn.addEventListener("click", () => applyTheme(btn.dataset.themeChoice));
      }

      // Header summary metadata
      const readyCount = DATA.cards.filter((c) => c.mp4 !== null && c.capturedFrames !== 0).length;
      const summaryEl = document.getElementById("review-summary");
      summaryEl.textContent =
        readyCount + " recorded · updated " + fmtGenerated(DATA.generatedIso);

      // Feedback notes dock
      const dock = document.getElementById("feedback-dock");
      const notes = document.getElementById("feedback-text");
      const notesCount = document.getElementById("notes-count");
      const copyStatus = document.getElementById("copy-status");
      const toggleDock = document.getElementById("toggle-dock");

      function updateNotesCount() {
        const lines = notes.value.split("\\n").filter((l) => l.trim().length > 0).length;
        notesCount.replaceChildren();
        if (lines > 0) {
          const dot = document.createElement("span");
          dot.className = "heading-tally-dot";
          dot.setAttribute("aria-hidden", "true");
          dot.textContent = "·";
          const fig = document.createElement("span");
          fig.className = "heading-tally-figure";
          fig.textContent = String(lines);
          notesCount.append(" ", dot, " ", fig, lines === 1 ? " line" : " lines");
        }
      }

      function setDockOpen(open) {
        dock.classList.toggle("collapsed", !open);
        toggleDock.setAttribute("aria-expanded", String(open));
        toggleDock.textContent = open ? "Hide" : "Expand";
      }

      try {
        notes.value = localStorage.getItem(NOTES_KEY) || "";
      } catch {}
      updateNotesCount();

      notes.addEventListener("input", () => {
        try {
          localStorage.setItem(NOTES_KEY, notes.value);
        } catch {}
        updateNotesCount();
      });
      notes.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
          setDockOpen(false);
          toggleDock.focus();
        }
      });
      toggleDock.addEventListener("click", () => {
        setDockOpen(dock.classList.contains("collapsed"));
      });
      document.getElementById("clear-notes").addEventListener("click", () => {
        notes.value = "";
        try {
          localStorage.removeItem(NOTES_KEY);
        } catch {}
        updateNotesCount();
      });
      document.getElementById("copy-notes").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(notes.value);
          copyStatus.textContent = "Copied to clipboard";
          setTimeout(() => {
            copyStatus.textContent = "Saved locally in browser storage";
          }, 2000);
        } catch {
          notes.select();
          copyStatus.textContent = "Selected — press Cmd+C";
        }
      });

      function appendNote(demoName, seconds) {
        setDockOpen(true);
        const prefix =
          (notes.value && !notes.value.endsWith("\\n") ? "\\n" : "") +
          "[" +
          demoName +
          " @ " +
          fmtTime(seconds) +
          "] ";
        notes.value += prefix;
        try {
          localStorage.setItem(NOTES_KEY, notes.value);
        } catch {}
        updateNotesCount();
        notes.focus();
        notes.setSelectionRange(notes.value.length, notes.value.length);
      }

      function makeHeadingTally(count, singular, plural) {
        const span = document.createElement("span");
        span.className = "heading-tally";
        const dot = document.createElement("span");
        dot.className = "heading-tally-dot";
        dot.setAttribute("aria-hidden", "true");
        dot.textContent = "·";
        const fig = document.createElement("span");
        fig.className = "heading-tally-figure";
        fig.textContent = String(count);
        span.append(" ", dot, " ", fig, " ", count === 1 ? singular : plural);
        return span;
      }

      const grid = document.getElementById("grid");

      function renderCards() {
        grid.replaceChildren();
        const visible = DATA.cards.filter(
          (c) => showAll || FEATURED.has(c.name) || c.mp4 !== null,
        );
        for (const card of visible) {
          const el = document.createElement("article");
          el.className = "panel-card";

          const hasMedia = card.mp4 !== null || card.webp !== null || card.still !== null;
          const blankTake = card.capturedFrames === 0;
          const badgeTone = !hasMedia
            ? "badge-pending"
            : blankTake || card.takeOk === false
              ? "badge-failed"
              : "badge-completed";
          const statusText = !hasMedia
            ? "Not recorded"
            : blankTake
              ? "0 frames"
              : card.takeOk === false
                ? "Take failed"
                : "Ready" +
                  (card.durationSeconds != null ? " · " + card.durationSeconds.toFixed(1) + " s" : "");

          // Header
          const head = document.createElement("div");
          head.className = "panel-card-head";
          const headRow = document.createElement("div");
          headRow.className = "review-card-head-row";

          const titleGroup = document.createElement("div");
          titleGroup.className = "review-card-title-group";
          const title = document.createElement("h2");
          title.className = "review-card-title";
          title.textContent = card.name;
          const badge = document.createElement("span");
          badge.className = "file-header-badge review-card-badge " + badgeTone;
          badge.textContent = statusText;
          titleGroup.append(title, badge);

          const scenarioLabel = document.createElement("span");
          scenarioLabel.className = "review-card-scenario";
          scenarioLabel.textContent = card.scenario;

          headRow.append(titleGroup, scenarioLabel);
          const about = document.createElement("div");
          about.className = "review-card-about";
          about.textContent = card.about;
          head.append(headRow, about);

          // Media
          const media = document.createElement("div");
          media.className = "review-media";

          let mode = card.mp4 ? "mp4" : card.webp ? "webp" : card.still ? "still" : "none";
          let videoEl = null;
          const timecode = document.createElement("span");
          timecode.className = "review-timecode";
          timecode.textContent = "0:00.0 / 0:00.0";

          function mountMedia(nextMode) {
            mode = nextMode;
            media.replaceChildren();
            videoEl = null;
            if (mode === "mp4" && card.mp4) {
              const v = document.createElement("video");
              v.src = card.mp4.rel + "?v=" + card.mp4.mtimeMs;
              v.controls = true;
              v.loop = true;
              v.muted = true;
              v.playsInline = true;
              v.autoplay = true;
              v.preload = "metadata";
              v.playbackRate = globalSpeed;
              const sync = () => {
                timecode.textContent =
                  fmtTime(v.currentTime) + " / " + fmtTime(v.duration || card.durationSeconds || 0);
              };
              v.addEventListener("timeupdate", sync);
              v.addEventListener("loadedmetadata", () => {
                v.playbackRate = globalSpeed;
                sync();
              });
              videoEl = v;
              media.append(v);
            } else if (mode === "webp" && card.webp) {
              const img = document.createElement("img");
              img.src = card.webp.rel + "?v=" + card.webp.mtimeMs;
              img.alt = card.name + " animated WebP";
              media.append(img);
            } else if (mode === "still" && card.still) {
              const img = document.createElement("img");
              img.src = card.still.rel + "?v=" + card.still.mtimeMs;
              img.alt = card.name + " still PNG";
              media.append(img);
            } else {
              const empty = document.createElement("div");
              empty.className = "review-empty";
              empty.textContent = "No recording yet — run make demo DEMO=" + card.name;
              media.append(empty);
            }
          }
          mountMedia(mode);

          // Controls bar
          const controls = document.createElement("div");
          controls.className = "review-controls";
          const left = document.createElement("div");
          left.className = "review-controls-group";

          if (card.mp4) {
            const back = document.createElement("button");
            back.type = "button";
            back.className = "btn";
            back.textContent = "−0.5s";
            back.addEventListener("click", () => {
              if (videoEl) {
                videoEl.pause();
                videoEl.currentTime = Math.max(0, videoEl.currentTime - 0.5);
              }
            });

            const fwd = document.createElement("button");
            fwd.type = "button";
            fwd.className = "btn";
            fwd.textContent = "+0.5s";
            fwd.addEventListener("click", () => {
              if (videoEl) {
                videoEl.pause();
                videoEl.currentTime = Math.min(videoEl.duration || 999, videoEl.currentTime + 0.5);
              }
            });

            const noteBtn = document.createElement("button");
            noteBtn.type = "button";
            noteBtn.className = "btn";
            noteBtn.textContent = "+ Note @ time";
            noteBtn.addEventListener("click", () => {
              if (videoEl) videoEl.pause();
              appendNote(card.name, videoEl ? videoEl.currentTime : 0);
            });

            left.append(timecode, back, fwd, noteBtn);
          }

          const modeGroup = document.createElement("div");
          modeGroup.className = "chip-group";
          modeGroup.dataset.layout = "joined";
          modeGroup.dataset.select = "one";
          modeGroup.setAttribute("role", "radiogroup");
          modeGroup.setAttribute("aria-label", card.name + " format");

          const modes = [
            ["mp4", "MP4", card.mp4],
            ["webp", "WebP", card.webp],
            ["still", "Still", card.still],
          ];
          const modeButtons = [];
          function syncModeButtons(activeKey) {
            for (const btn of modeButtons) {
              btn.setAttribute("aria-checked", String(btn.dataset.mode === activeKey));
            }
          }
          for (const [key, label, asset] of modes) {
            const b = document.createElement("button");
            b.type = "button";
            b.className = "chip";
            b.dataset.mode = key;
            b.setAttribute("role", "radio");
            b.setAttribute("aria-checked", String(key === mode && asset !== null));
            b.textContent = label;
            if (!asset) {
              b.setAttribute("aria-disabled", "true");
              b.title = label + " not delivered for this demo";
            } else {
              b.addEventListener("click", () => {
                syncModeButtons(key);
                mountMedia(key);
              });
            }
            modeButtons.push(b);
            modeGroup.append(b);
          }
          controls.append(left, modeGroup);

          // Stats row (shared .size token + semantic budget status)
          const stats = document.createElement("div");
          stats.className = "review-stats";
          const addStat = (label, value, valueClass) => {
            const item = document.createElement("span");
            item.className = "review-stat";
            item.append(label + " ");
            const val = document.createElement("span");
            val.className = valueClass;
            val.textContent = value;
            item.append(val);
            stats.append(item);
          };
          addStat("MP4", fmtBytes(card.mp4?.bytes), card.mp4 ? "size size-large" : "size");
          if (card.webp) {
            const overBudget = card.webp.bytes > DATA.readmeBudgetBytes;
            addStat(
              "WebP",
              fmtBytes(card.webp.bytes) + (overBudget ? " (over 5 MiB README budget)" : ""),
              overBudget ? "review-size-warn" : "review-size-ok",
            );
          } else {
            addStat("WebP", "—", "size");
          }
          addStat("PNG", fmtBytes(card.still?.bytes), "size");
          if (card.width && card.height) {
            const dim = document.createElement("span");
            dim.textContent =
              card.width + "×" + card.height + (card.fps ? " · " + card.fps + " fps" : "");
            stats.append(dim);
          }
          if (card.mp4?.mtimeMs) {
            const rec = document.createElement("span");
            rec.textContent = "Recorded " + fmtGenerated(new Date(card.mp4.mtimeMs).toISOString());
            stats.append(rec);
          }

          el.append(head, media, controls, stats);

          // Step timeline using Metabrowser's shared .section-disclosure-trigger + wrapping .chip-group
          if (card.steps.length > 0 && card.mp4) {
            const section = document.createElement("div");
            section.className = "review-timeline";

            const trigger = document.createElement("button");
            trigger.type = "button";
            trigger.className = "section-disclosure-trigger disclosure-toggle review-timeline-trigger";
            trigger.setAttribute("aria-expanded", "false");
            trigger.append("Jump to step", makeHeadingTally(card.steps.length, "step", "steps"));

            const list = document.createElement("div");
            list.className = "chip-group review-step-list";
            list.dataset.layout = "wrap";
            list.hidden = true;

            trigger.addEventListener("click", () => {
              const next = trigger.getAttribute("aria-expanded") !== "true";
              trigger.setAttribute("aria-expanded", String(next));
              list.hidden = !next;
            });

            for (const step of card.steps) {
              const sb = document.createElement("button");
              sb.type = "button";
              sb.className = "chip";
              sb.title = step.caption || step.label;
              const ts = document.createElement("span");
              ts.className = "review-step-time";
              ts.textContent = fmtTime(step.t);
              sb.append(ts, step.label);
              sb.addEventListener("click", () => {
                if (mode !== "mp4") {
                  syncModeButtons("mp4");
                  mountMedia("mp4");
                }
                if (videoEl) {
                  videoEl.currentTime = step.t;
                  videoEl.play().catch(() => {});
                }
              });
              list.append(sb);
            }
            section.append(trigger, list);
            el.append(section);
          }

          grid.append(el);
        }
      }

      // Layout segmented control
      const btnGrid = document.getElementById("layout-grid");
      const btnTheater = document.getElementById("layout-theater");
      btnGrid.addEventListener("click", () => {
        grid.classList.remove("theater");
        btnGrid.setAttribute("aria-checked", "true");
        btnTheater.setAttribute("aria-checked", "false");
      });
      btnTheater.addEventListener("click", () => {
        grid.classList.add("theater");
        btnTheater.setAttribute("aria-checked", "true");
        btnGrid.setAttribute("aria-checked", "false");
      });

      // Playback speed segmented control
      const speedButtons = [...document.querySelectorAll("#speed-group .chip")];
      for (const btn of speedButtons) {
        btn.addEventListener("click", () => {
          globalSpeed = Number(btn.dataset.speed);
          for (const other of speedButtons) {
            other.setAttribute("aria-checked", String(other === btn));
          }
          for (const v of document.querySelectorAll("video")) {
            v.playbackRate = globalSpeed;
          }
        });
      }

      document.getElementById("play-all").addEventListener("click", () => {
        for (const v of document.querySelectorAll("video")) v.play().catch(() => {});
      });
      document.getElementById("pause-all").addEventListener("click", () => {
        for (const v of document.querySelectorAll("video")) v.pause();
      });
      document.getElementById("toggle-unrecorded").addEventListener("click", (e) => {
        showAll = !showAll;
        e.currentTarget.setAttribute("aria-pressed", String(showAll));
        renderCards();
      });
      document.getElementById("reload-page").addEventListener("click", () => location.reload());

      renderCards();

      // Auto-reload when served over localhost and any recorded video changes on disk.
      if (location.protocol === "http:" || location.protocol === "https:") {
        const snapshot = (cards) =>
          cards
            .map((c) => [c.name, c.mp4?.mtimeMs ?? 0, c.webp?.mtimeMs ?? 0, c.still?.mtimeMs ?? 0].join(":"))
            .join("|");
        const initial = snapshot(DATA.cards);
        setInterval(async () => {
          try {
            const res = await fetch("/_review/version", { cache: "no-store" });
            if (!res.ok) return;
            const info = await res.json();
            if (typeof info.version === "string" && info.version !== initial) {
              location.reload();
            }
          } catch {}
        }, 3000);
      }
    </script>
  </body>
</html>
`;
}

/**
 * Write `attic/gui-demo/review.html` for the supplied demo registry and return its path.
 * @param {Record<string, { scenario: string, about: string }>} demos
 */
export function writeReviewPage(demos) {
  fs.mkdirSync(OUT, { recursive: true });
  const file = path.join(OUT, "review.html");
  const cards = collectReviewCards(demos);
  fs.writeFileSync(file, renderReviewHtml(cards, new Date().toISOString()), "utf8");
  return file;
}

/**
 * Send a local static file with optional HTTP Range support (206 Partial Content).
 * @param {http.IncomingMessage} req
 * @param {http.ServerResponse} res
 * @param {string} target
 */
function serveFile(req, res, target) {
  const stat = fs.statSync(target);
  if (!stat.isFile()) {
    res.writeHead(404).end("not found");
    return;
  }
  const type = MIME[path.extname(target)] ?? "application/octet-stream";
  const range = req.headers.range;
  if (range) {
    const match = /^bytes=(\d*)-(\d*)$/.exec(range);
    if (match) {
      const start = match[1] ? Number(match[1]) : 0;
      const end = match[2] ? Math.min(Number(match[2]), stat.size - 1) : stat.size - 1;
      if (start <= end && start < stat.size) {
        res.writeHead(206, {
          "content-type": type,
          "content-range": `bytes ${start}-${end}/${stat.size}`,
          "accept-ranges": "bytes",
          "content-length": String(end - start + 1),
          "cache-control": "no-store",
        });
        fs.createReadStream(target, { start, end }).pipe(res);
        return;
      }
    }
  }
  res.writeHead(200, {
    "content-type": type,
    "accept-ranges": "bytes",
    "content-length": String(stat.size),
    "cache-control": "no-store",
  });
  fs.createReadStream(target).pipe(res);
}

/**
 * Serve `attic/gui-demo/` over localhost with HTTP Range support for video scrubbing,
 * serving Metabrowser's own `styles.css` and vendored fonts and rebuilding `review.html`
 * dynamically on each request to `/review.html` or `/`.
 * @param {Record<string, { scenario: string, about: string }>} demos
 * @param {number} port
 */
export function serveReviewPage(demos, port = DEFAULT_PORT) {
  const kpressDir = findKpressStaticDir();
  writeReviewPage(demos);
  const server = http.createServer((req, res) => {
    const url = new URL(req.url ?? "/", `http://127.0.0.1:${port}`);
    const pathname = decodeURIComponent(url.pathname);
    if (pathname === "/" || pathname === "/review.html") {
      const html = renderReviewHtml(collectReviewCards(demos), new Date().toISOString(), {
        styleHref: "/_metabrowser/styles.css",
        iconHref: fs.existsSync(ICON_FILE) ? "/_metabrowser/icon.png" : null,
        fontHref: kpressDir !== null ? "/_metabrowser/kpress/css/style-tokens.css" : null,
      });
      res.writeHead(200, {
        "content-type": MIME[".html"],
        "cache-control": "no-store",
      });
      res.end(html);
      return;
    }
    if (pathname === "/_review/version") {
      const version = collectReviewCards(demos)
        .map((c) =>
          [c.name, c.mp4?.mtimeMs ?? 0, c.webp?.mtimeMs ?? 0, c.still?.mtimeMs ?? 0].join(":"),
        )
        .join("|");
      res.writeHead(200, {
        "content-type": MIME[".json"],
        "cache-control": "no-store",
      });
      res.end(JSON.stringify({ version }));
      return;
    }
    if (pathname === "/_metabrowser/styles.css" && fs.existsSync(STYLESHEET)) {
      serveFile(req, res, STYLESHEET);
      return;
    }
    if (pathname === "/_metabrowser/icon.png" && fs.existsSync(ICON_FILE)) {
      serveFile(req, res, ICON_FILE);
      return;
    }
    if (kpressDir !== null && pathname.startsWith("/_metabrowser/kpress/")) {
      const rel = pathname.slice("/_metabrowser/kpress/".length);
      const target = path.resolve(kpressDir, rel);
      if (target.startsWith(`${kpressDir}${path.sep}`) && fs.existsSync(target)) {
        serveFile(req, res, target);
        return;
      }
      res.writeHead(404).end("not found");
      return;
    }
    const target = path.resolve(OUT, `.${pathname}`);
    if (!target.startsWith(`${OUT}${path.sep}`) || !fs.existsSync(target)) {
      res.writeHead(404).end("not found");
      return;
    }
    serveFile(req, res, target);
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => {
      const addr = server.address();
      const boundPort = typeof addr === "object" && addr ? addr.port : port;
      resolve({ server, url: `http://127.0.0.1:${boundPort}/review.html`, port: boundPort });
    });
  });
}
