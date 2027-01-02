// Code River panel controller — multi-axis ThemeRiver / Streamgraph storyline with
// PR merge-line + file-lineage overlay, Pinned PR Bar, zero-Git Import Depth fallback,
// and live Timeline Playhead coupled to Complexity Contours.

import { createStageCompositor } from "./canvas-motion.js";
import { formatUtcDate, renderRiver } from "./code-river-engine.js";
import { clamp, createStageTooltipAnchor, readHostVizTheme, safeCssColor } from "./viz-canvas.js";

/** @typedef {import("./code-river-engine.js").PullRequestRecord} PullRequestRecord */
/** @typedef {import("./code-river-engine.js").RiverSeriesInput} RiverSeriesInput */
/** @typedef {import("./viz-canvas.js").VizThemePalette} VizThemePalette */

const DEFAULT_STAGE_WIDTH = 720;
const DEFAULT_STAGE_HEIGHT = 276;
const EXPANDED_STAGE_HEIGHT = 440;
const PR_CAP_OPTIONS = Object.freeze([25, 50, 100, 250, 500, 0]);
const PLAYBACK_DURATION_MS = 9000;

/** @param {MetabrowserProgressSnapshot | null | undefined} progress */
function hasMeasuredProgress(progress) {
  if (!progress || typeof progress !== "object") {
    return false;
  }
  const hasCount =
    typeof progress.count === "number" && Number.isFinite(progress.count) && progress.count > 0;
  const hasTotal =
    typeof progress.total === "number" && Number.isFinite(progress.total) && progress.total > 0;
  return hasCount || hasTotal || Boolean(progress.detail);
}

/** @type {ReadonlyArray<{ id: string, label: string }>} */
const RIVER_AXES = Object.freeze([
  { id: "languages", label: "Languages" },
  { id: "categories", label: "Categories" },
  { id: "modules", label: "Modules" },
  { id: "churn", label: "Churn" },
  { id: "kinds", label: "Commit Kinds" },
  { id: "depth", label: "Import Depth" },
]);

/** @type {Readonly<Record<string, { light: string, dark: string }>>} */
const CATEGORY_PALETTE = Object.freeze({
  code: { light: "#0079c3", dark: "#5ab2fa" },
  test: { light: "#7562c2", dark: "#aa9bfa" },
  doc: { light: "#098b47", dark: "#61c380" },
  data: { light: "#008686", dark: "#00c3c3" },
  config: { light: "#b45700", dark: "#ed9055" },
  other: { light: "#6d767e", dark: "#a4acb7" },
});

/** @type {Readonly<Record<string, { light: string, dark: string }>>} */
const KIND_PALETTE = Object.freeze({
  feat: { light: "#098b47", dark: "#61c380" },
  fix: { light: "#c93b2b", dark: "#f27468" },
  refactor: { light: "#7562c2", dark: "#aa9bfa" },
  docs: { light: "#0079c3", dark: "#5ab2fa" },
  test: { light: "#008686", dark: "#00c3c3" },
  perf: { light: "#b45700", dark: "#ed9055" },
  chore: { light: "#6d767e", dark: "#a4acb7" },
  style: { light: "#a4509a", dark: "#dc89d1" },
  port: { light: "#6e7e00", dark: "#a3b64a" },
  other: { light: "#5e7180", dark: "#95a8b8" },
});

const MODULE_PALETTE = Object.freeze({
  light: Object.freeze([
    "#0079c3",
    "#098b47",
    "#b45700",
    "#7562c2",
    "#008686",
    "#ba4c42",
    "#6e7e00",
    "#a4509a",
    "#0081a0",
  ]),
  dark: Object.freeze([
    "#5ab2fa",
    "#61c380",
    "#ed9055",
    "#aa9bfa",
    "#00c3c3",
    "#f4877a",
    "#a3b64a",
    "#dc89d1",
    "#0fbde7",
  ]),
});

/** @param {string} axis */
export function allowedModesForAxis(axis) {
  if (axis === "churn") {
    return [
      { id: "silhouette", label: "Stream" },
      { id: "wiggle", label: "Wiggle" },
      { id: "stacked", label: "Stacked" },
    ];
  }
  return [
    { id: "silhouette", label: "Stream" },
    { id: "stacked", label: "Stacked" },
    { id: "normalized", label: "100% Share" },
  ];
}

/** @param {string} relPath */
function shortChipPath(relPath) {
  const parts = relPath.split("/").filter(Boolean);
  if (parts.length <= 2) {
    return parts.join("/") || relPath;
  }
  return `${parts[parts.length - 2]}/${parts[parts.length - 1]}`;
}

/** @param {string} title */
function shortMilestone(title) {
  const clean = title.replace(/^Merge pull request #(\d+).*/i, "PR #$1").trim();
  return clean.length > 26 ? `${clean.slice(0, 24)}…` : clean;
}

/**
 * @typedef {{
 *   doc: Document,
 *   mb: MetabrowserPublicSdk,
 *   openFile: (servedPath: string, fragment?: string) => void,
 *   setPlayheadCutoff: (ts: number | null) => void,
 * }} RiverHostApi
 */

/**
 * @typedef {{
 *   path: string,
 *   graph: Record<string, unknown> | null,
 *   history: Record<string, unknown> | null,
 *   graphPending: boolean,
 *   historyPending: boolean,
 *   historyProgress?: MetabrowserProgressSnapshot | null,
 *   activeLanguage: string | null,
 * }} RiverPayload
 */

let riverPanelSeq = 0;

/**
 * Mount the interactive Code River panel inside `host`.
 *
 * @param {HTMLElement} host
 * @param {RiverHostApi} api
 */
export function mountCodeRiverPanel(host, api) {
  const { doc, mb } = api;
  const prCapMenuId = `ca-river-prcap-menu-${++riverPanelSeq}`;

  /**
   * @type {{
   *   axis: string,
   *   mode: "silhouette" | "wiggle" | "stacked" | "normalized",
   *   soloId: string | null,
   *   showPrs: boolean,
   *   prCap: number,
   *   prCapMenuOpen: boolean,
   *   showShockwaves: boolean,
   *   expanded: boolean,
   *   playheadT: number,
   *   playing: boolean,
   *   hoverBucket: number | null,
   *   hoverSeries: number | null,
   *   hoveredPrId: string | null,
   *   pinnedPrId: string | null,
   *   hoveredPrFilePath: string | null,
   * }}
   */
  const state = {
    axis: "languages",
    mode: "silhouette",
    soloId: null,
    showPrs: true,
    prCap: 250,
    prCapMenuOpen: false,
    showShockwaves: true,
    expanded: false,
    playheadT: 1,
    playing: false,
    hoverBucket: null,
    hoverSeries: null,
    hoveredPrId: null,
    pinnedPrId: null,
    hoveredPrFilePath: null,
  };

  /** @type {RiverPayload} */
  let payload = {
    path: "",
    graph: null,
    history: null,
    graphPending: false,
    historyPending: false,
    historyProgress: null,
    activeLanguage: null,
  };

  let lastPath = "";
  let disposed = false;
  let suspended = false;
  /** @type {MetabrowserTallyProgressHandle | null} */
  let historyTally = null;
  /** @type {ReturnType<typeof renderRiver> | null} */
  let lastRenderRes = null;
  /** @type {RiverSeriesInput[]} */
  let lastSeries = [];
  /** @type {number | null} */
  let playbackRaf = null;
  let playbackLastTs = 0;

  // Scrub drag state
  let scrubbing = false;
  let scrubMoved = false;
  let scrubStartX = 0;

  // Structural DOM
  host.textContent = "";
  const section = doc.createElement("section");
  section.className = "ca-section ca-river-section";
  section.setAttribute("data-section", "code-river");

  const headingRow = doc.createElement("div");
  headingRow.className = "ca-heading-row";
  const heading = doc.createElement("h2");
  heading.className = "section-heading";
  heading.textContent = "Code River";
  const toolbar = doc.createElement("div");
  toolbar.className = "ca-viz-toolbar";
  headingRow.append(heading, toolbar);

  const noteBanner = doc.createElement("p");
  noteBanner.className = "ca-section-note ca-river-note";
  noteBanner.hidden = true;

  const loadingSurface = doc.createElement("div");
  loadingSurface.className = "ca-loading-surface ca-river-loading-surface";
  loadingSurface.setAttribute("aria-hidden", "true");
  loadingSurface.hidden = true;

  const frame = doc.createElement("div");
  frame.className = "ca-stage-frame ca-river-frame";

  const stageEl = doc.createElement("div");
  stageEl.className = "ca-river-stage";
  const canvas = doc.createElement("canvas");
  canvas.className = "ca-viz-canvas";
  canvas.setAttribute("aria-label", "Code River storyline visualization");
  stageEl.append(canvas);

  const pinnedPrBar = doc.createElement("div");
  pinnedPrBar.className = "ca-river-pinned-pr";
  pinnedPrBar.hidden = true;

  const playheadBar = doc.createElement("div");
  playheadBar.className = "ca-river-playhead";
  playheadBar.hidden = true;

  const playBtn = doc.createElement("button");
  playBtn.type = "button";
  playBtn.className = "chip ca-play-btn";
  playBtn.textContent = "Play";

  const slider = doc.createElement("input");
  slider.type = "range";
  slider.className = "ca-playhead-slider";
  slider.min = "6";
  slider.max = "100";
  slider.value = "100";
  slider.setAttribute("aria-label", "Code River timeline playhead");

  const playheadDateEl = doc.createElement("span");
  playheadDateEl.className = "ca-playhead-date";
  playheadDateEl.textContent = "HEAD";

  const resetBtn = doc.createElement("button");
  resetBtn.type = "button";
  resetBtn.className = "chip chip-clear ca-playhead-reset";
  resetBtn.textContent = "Reset";
  resetBtn.hidden = true;

  playheadBar.append(playBtn, slider, playheadDateEl, resetBtn);

  const readoutEl = doc.createElement("div");
  readoutEl.className = "ca-river-readout";

  frame.append(stageEl, pinnedPrBar, playheadBar, readoutEl);
  section.append(headingRow, noteBanner, loadingSurface, frame);
  host.append(section);

  const compositor = createStageCompositor(canvas, { doc });
  const tipAnchor = createStageTooltipAnchor(doc, stageEl, mb);

  /** @type {(() => void) | null} */
  let unbindToolbar = null;

  /**
   * @param {HTMLElement} targetHost
   * @param {"missing" | "busy"} kind
   * @param {string} accessibleLabel
   * @returns {MetabrowserTallyProgressHandle}
   */
  function mountTallyProgress(targetHost, kind, accessibleLabel) {
    if (typeof mb.createTallyProgress === "function") {
      return mb.createTallyProgress(targetHost, { kind, label: accessibleLabel, doc });
    }
    const element = mb.createLoadingProgress(
      kind === "busy" ? "updating" : "missing",
      accessibleLabel,
      doc,
    );
    targetHost.append(element);
    return {
      element,
      update() {},
      clear() {
        element.remove();
      },
      dispose() {
        element.remove();
      },
    };
  }

  function disposeHistoryTally() {
    historyTally?.dispose();
    historyTally = null;
  }

  function renderHistoryStatus() {
    if (payload.historyPending && !payload.history) {
      noteBanner.hidden = false;
      frame.hidden = true;
      if (!historyTally) {
        noteBanner.replaceChildren();
        historyTally = mountTallyProgress(noteBanner, "missing", "Scanning Git commit history");
      }
      if (payload.historyProgress) {
        historyTally.update(payload.historyProgress);
      }
      loadingSurface.hidden = !hasMeasuredProgress(payload.historyProgress);
      return;
    }
    disposeHistoryTally();
    loadingSurface.hidden = true;
    frame.hidden = false;
    noteBanner.hidden = true;
    noteBanner.replaceChildren();
  }

  function getHistory() {
    const h = payload.history;
    if (!h || typeof h !== "object" || !h.git_available) {
      return null;
    }
    return /** @type {Record<string, any>} */ (h);
  }

  function getPrLineage() {
    const h = getHistory();
    const pl = h?.pr_lineage && typeof h.pr_lineage === "object" ? h.pr_lineage : null;
    return {
      prs: /** @type {PullRequestRecord[]} */ (Array.isArray(pl?.prs) ? pl.prs : []),
      paths: /** @type {string[]} */ (Array.isArray(pl?.paths) ? pl.paths : []),
      categories: /** @type {string[]} */ (Array.isArray(pl?.categories) ? pl.categories : []),
      languages: /** @type {string[]} */ (Array.isArray(pl?.languages) ? pl.languages : []),
      subsystems: /** @type {string[]} */ (Array.isArray(pl?.subsystems) ? pl.subsystems : []),
      fileModT: /** @type {number[][]} */ (Array.isArray(pl?.file_mod_t) ? pl.file_mod_t : []),
    };
  }

  function getShockwaves() {
    const h = getHistory();
    return Array.isArray(h?.shockwaves) ? h.shockwaves : [];
  }

  function getDepthProfile() {
    const g = payload.graph;
    const dp = g?.depth_profile && typeof g.depth_profile === "object" ? g.depth_profile : null;
    return /** @type {Record<string, any> | null} */ (dp);
  }

  /** @returns {Array<{ id: string, label: string }>} */
  function availableAxes() {
    const h = getHistory();
    const riv = h?.river && typeof h.river === "object" ? h.river : null;
    const dp = getDepthProfile();
    /** @type {Array<{ id: string, label: string }>} */
    const out = [];
    for (const ax of RIVER_AXES) {
      if (
        ax.id === "languages" &&
        Array.isArray(riv?.language_series) &&
        riv.language_series.length
      ) {
        out.push(ax);
      } else if (
        ax.id === "categories" &&
        Array.isArray(riv?.category_series) &&
        riv.category_series.length
      ) {
        out.push(ax);
      } else if (
        ax.id === "modules" &&
        Array.isArray(riv?.module_series) &&
        riv.module_series.length
      ) {
        out.push(ax);
      } else if (ax.id === "churn" && Array.isArray(riv?.delta_series) && riv.delta_series.length) {
        out.push(ax);
      } else if (
        ax.id === "kinds" &&
        Array.isArray(riv?.pr_kind_series) &&
        riv.pr_kind_series.length
      ) {
        out.push(ax);
      } else if (
        ax.id === "depth" &&
        !(payload.historyPending && !payload.history) &&
        Array.isArray(dp?.series) &&
        dp.series.length &&
        Array.isArray(dp?.labels) &&
        dp.labels.length
      ) {
        out.push(ax);
      }
    }
    return out;
  }

  /** @param {VizThemePalette} theme */
  function resolveActiveConfig(theme) {
    const avail = availableAxes();
    const effectiveAxis = avail.some((a) => a.id === state.axis)
      ? state.axis
      : (avail[0]?.id ?? "depth");
    if (effectiveAxis !== state.axis && avail.length > 0) {
      state.axis = effectiveAxis;
    }
    const allowedModes = allowedModesForAxis(effectiveAxis);
    const effectiveMode = allowedModes.some((m) => m.id === state.mode)
      ? state.mode
      : /** @type {"silhouette" | "wiggle" | "stacked" | "normalized"} */ (allowedModes[0].id);
    if (effectiveMode !== state.mode) {
      state.mode = effectiveMode;
    }

    const h = getHistory();
    const riv = h?.river && typeof h.river === "object" ? h.river : null;
    const dp = getDepthProfile();
    const isDepth = effectiveAxis === "depth";
    const isLanguages = effectiveAxis === "languages";
    const isCategories = effectiveAxis === "categories";
    const isChurn = effectiveAxis === "churn";
    const isKinds = effectiveAxis === "kinds";

    const rawSeries = isLanguages
      ? (riv?.language_series ?? [])
      : isCategories
        ? (riv?.category_series ?? [])
        : isDepth
          ? (dp?.series ?? [])
          : isChurn
            ? (riv?.delta_series ?? [])
            : isKinds
              ? (riv?.pr_kind_series ?? [])
              : (riv?.module_series ?? []);

    const labels = isDepth
      ? Array.isArray(dp?.labels)
        ? dp.labels
        : []
      : Array.isArray(riv?.labels)
        ? riv.labels
        : [];
    const bucketCommits = isDepth
      ? []
      : Array.isArray(riv?.bucket_commits)
        ? riv.bucket_commits
        : [];

    /** @type {RiverSeriesInput[]} */
    const series = [];
    for (let idx = 0; idx < rawSeries.length; idx += 1) {
      const s = rawSeries[idx];
      if (!s || typeof s !== "object") {
        continue;
      }
      const id = String(s.id ?? idx);
      const label = String(s.label ?? id);
      let lightCol = theme.accent;
      let darkCol = theme.accent;
      if (isLanguages || isDepth) {
        lightCol = theme.resolveFamilyHex(id, false);
        darkCol = theme.resolveFamilyHex(id, true);
      } else if (isCategories) {
        const entry = CATEGORY_PALETTE[id] ?? CATEGORY_PALETTE.other;
        lightCol = entry.light;
        darkCol = entry.dark;
      } else if (isKinds) {
        const entry = KIND_PALETTE[id] ?? KIND_PALETTE.other;
        lightCol = entry.light;
        darkCol = entry.dark;
      } else {
        lightCol = MODULE_PALETTE.light[idx % MODULE_PALETTE.light.length];
        darkCol = MODULE_PALETTE.dark[idx % MODULE_PALETTE.dark.length];
      }
      series.push({
        id,
        label,
        color: lightCol,
        dark: darkCol,
        values: Array.isArray(s.values) ? s.values : [],
      });
    }

    return {
      axis: effectiveAxis,
      mode: effectiveMode,
      isDepth,
      isLanguages,
      isCategories,
      isChurn,
      isKinds,
      labels: /** @type {string[]} */ (labels),
      bucketCommits: /** @type {number[]} */ (bucketCommits),
      unit: isKinds ? "commits" : isChurn ? "delta lines" : isDepth ? "SLOC" : "lines",
      labelValueMode: /** @type {"last" | "sum"} */ (
        isChurn || isKinds || isDepth ? "sum" : "last"
      ),
      series,
    };
  }

  /** @param {ReturnType<typeof resolveActiveConfig>} cfg @param {ReturnType<typeof getPrLineage>} prLin */
  function prSeriesIdsForConfig(cfg, prLin) {
    if (cfg.isCategories) {
      return prLin.categories;
    }
    if (cfg.isLanguages) {
      return prLin.languages.length ? prLin.languages : null;
    }
    if (cfg.axis === "modules" || cfg.isChurn) {
      return prLin.subsystems;
    }
    return null;
  }

  function stopPlayback() {
    state.playing = false;
    playBtn.textContent = "Play";
    if (playbackRaf !== null && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(playbackRaf);
    }
    playbackRaf = null;
  }

  /** @param {number} nextT */
  function setPlayhead(nextT) {
    const clamped = clamp(nextT, 0.06, 1);
    state.playheadT = clamped;
    slider.value = String(Math.round(clamped * 100));
    const atHead = clamped >= 0.995;
    resetBtn.hidden = atHead;
    const h = getHistory();
    if (h && typeof h.first_commit_ts === "number" && typeof h.last_commit_ts === "number") {
      if (atHead) {
        playheadDateEl.textContent = "HEAD";
        api.setPlayheadCutoff(null);
      } else {
        const cutoffTs = Math.round(
          h.first_commit_ts + clamped * Math.max(1, h.last_commit_ts - h.first_commit_ts),
        );
        playheadDateEl.textContent = formatUtcDate(cutoffTs) || `${Math.round(clamped * 100)}%`;
        api.setPlayheadCutoff(cutoffTs);
      }
    } else {
      playheadDateEl.textContent = "HEAD";
      api.setPlayheadCutoff(null);
    }
    paint("none");
  }

  function startPlayback() {
    if (disposed || suspended) {
      return;
    }
    if (state.playheadT >= 0.99) {
      state.playheadT = 0.06;
    }
    state.playing = true;
    playBtn.textContent = "Pause";
    playbackLastTs = typeof performance !== "undefined" ? performance.now() : Date.now();
    /** @param {number} now */
    const tick = (now) => {
      if (disposed || suspended || !state.playing) {
        playbackRaf = null;
        return;
      }
      const dt = Math.max(0, now - playbackLastTs);
      playbackLastTs = now;
      const next = state.playheadT + dt / PLAYBACK_DURATION_MS;
      if (next >= 1) {
        setPlayhead(1);
        stopPlayback();
        return;
      }
      setPlayhead(next);
      if (typeof requestAnimationFrame === "function") {
        playbackRaf = requestAnimationFrame(tick);
      }
    };
    if (typeof requestAnimationFrame === "function") {
      playbackRaf = requestAnimationFrame(tick);
    }
  }

  function renderToolbar() {
    unbindToolbar?.();
    unbindToolbar = null;
    toolbar.textContent = "";

    const theme = readHostVizTheme(doc, mb);
    const cfg = resolveActiveConfig(theme);
    const avail = availableAxes();
    const prCount = getPrLineage().prs.length;
    const swCount = getShockwaves().length;

    if (!mb.filterControls || !avail.length) {
      return;
    }

    const axisSlot = doc.createElement("span");
    axisSlot.className = "ca-toolbar-slot";
    axisSlot.innerHTML = mb.filterControls.groupHtml({
      key: "ca-river-axis",
      select: "one",
      layout: "joined",
      label: "Code River axis",
      options: avail.map((a) => ({ value: a.id, label: a.label })),
      value: cfg.axis,
    });

    const modeSlot = doc.createElement("span");
    modeSlot.className = "ca-toolbar-slot";
    modeSlot.innerHTML = mb.filterControls.groupHtml({
      key: "ca-river-mode",
      select: "one",
      layout: "joined",
      label: "Code River layout mode",
      options: allowedModesForAxis(cfg.axis).map((m) => ({ value: m.id, label: m.label })),
      value: cfg.mode,
    });

    toolbar.append(axisSlot, modeSlot);

    if (!cfg.isDepth && prCount > 0) {
      const visCount = state.prCap > 0 && prCount > state.prCap ? state.prCap : prCount;
      const prLabel =
        visCount < prCount
          ? `PRs (${mb.formatInteger(visCount)}/${mb.formatInteger(prCount)})`
          : `PRs (${mb.formatInteger(prCount)})`;
      const prSlot = doc.createElement("span");
      prSlot.className = "ca-toolbar-slot";
      prSlot.innerHTML = mb.filterControls.toggleHtml({
        key: "ca-river-prs",
        label: prLabel,
        pressed: state.showPrs,
      });
      toolbar.append(prSlot);

      if (state.showPrs && prCount > 25) {
        const capSlot = doc.createElement("span");
        capSlot.className = "ca-toolbar-slot";
        capSlot.innerHTML = mb.filterControls.menuGroupHtml({
          key: "ca-river-prcap",
          label: "Visible pull requests",
          select: "one",
          menuId: prCapMenuId,
          anyLabel: "All PRs",
          anyValue: "0",
          open: state.prCapMenuOpen,
          value: String(state.prCap),
          options: PR_CAP_OPTIONS.filter((c) => c > 0).map((c) => ({
            value: String(c),
            label: `${c} PRs`,
          })),
        });
        toolbar.append(capSlot);
      }
    }

    if (!cfg.isDepth && swCount > 0) {
      const swSlot = doc.createElement("span");
      swSlot.className = "ca-toolbar-slot";
      swSlot.innerHTML = mb.filterControls.toggleHtml({
        key: "ca-river-shockwaves",
        label: `Shockwaves (${mb.formatInteger(swCount)})`,
        pressed: state.showShockwaves,
      });
      toolbar.append(swSlot);
    }

    const expandBtn = doc.createElement("button");
    expandBtn.type = "button";
    expandBtn.className = "chip ca-expand-btn";
    expandBtn.textContent = state.expanded ? "Compact" : "Expand";
    expandBtn.setAttribute("aria-pressed", String(state.expanded));
    expandBtn.setAttribute("aria-label", "Toggle Code River height");
    expandBtn.addEventListener("click", () => {
      state.expanded = !state.expanded;
      stageEl.classList.toggle("is-expanded", state.expanded);
      renderToolbar();
      paint("none");
    });
    toolbar.append(expandBtn);

    unbindToolbar = mb.filterControls.bind(toolbar, {
      onChange(key, value) {
        if (disposed) {
          return;
        }
        if (key === "ca-river-axis") {
          state.axis = value;
          const allowed = allowedModesForAxis(value);
          if (!allowed.some((m) => m.id === state.mode)) {
            state.mode = /** @type {"silhouette" | "wiggle" | "stacked" | "normalized"} */ (
              allowed[0].id
            );
          }
          state.soloId = null;
          if (value === "depth") {
            stopPlayback();
          }
          renderToolbar();
          renderPinnedPrBar();
          renderReadout(null);
          paint("layout");
        } else if (key === "ca-river-mode") {
          if (
            value === "silhouette" ||
            value === "wiggle" ||
            value === "stacked" ||
            value === "normalized"
          ) {
            state.mode = value;
            renderToolbar();
            paint("layout");
          }
        }
      },
      onToggle(key, pressed) {
        if (disposed) {
          return;
        }
        if (key === "ca-river-prs") {
          state.showPrs = pressed;
          if (!pressed) {
            state.hoveredPrId = null;
            state.hoveredPrFilePath = null;
          }
          renderToolbar();
          renderPinnedPrBar();
          paint("layout");
        } else if (key === "ca-river-shockwaves") {
          state.showShockwaves = pressed;
          renderToolbar();
          paint("layout");
        }
      },
      onMenuToggle(key, open) {
        if (disposed) {
          return;
        }
        if (key === "ca-river-prcap") {
          state.prCapMenuOpen = open;
          renderToolbar();
        }
      },
      onMenuPick(key, value) {
        if (disposed) {
          return;
        }
        if (key === "ca-river-prcap") {
          const parsed = value === null ? 0 : Number.parseInt(value, 10);
          state.prCap = Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
          state.prCapMenuOpen = false;
          renderToolbar();
          paint("layout");
        }
      },
    });
  }

  function renderPinnedPrBar() {
    const theme = readHostVizTheme(doc, mb);
    const cfg = resolveActiveConfig(theme);
    const prLin = getPrLineage();
    const pr =
      !cfg.isDepth && state.showPrs && state.pinnedPrId
        ? (prLin.prs.find((p) => String(p.id) === state.pinnedPrId) ?? null)
        : null;
    if (!pr) {
      pinnedPrBar.hidden = true;
      pinnedPrBar.textContent = "";
      return;
    }

    pinnedPrBar.hidden = false;
    pinnedPrBar.textContent = "";

    const serIds = prSeriesIdsForConfig(cfg, prLin);
    /** @type {Map<string, string>} */
    const serColorMap = new Map();
    for (const s of cfg.series) {
      serColorMap.set(s.id, safeCssColor(theme.isDark && s.dark ? s.dark : s.color, theme.accent));
    }
    const rawFiles = Array.isArray(payload.graph?.files) ? payload.graph.files : [];
    /** @type {Map<string, string>} */
    const servedByRel = new Map();
    for (const f of rawFiles) {
      if (f && typeof f === "object" && typeof f.path === "string") {
        servedByRel.set(f.path, typeof f.served_path === "string" ? f.served_path : f.path);
      }
    }

    const head = doc.createElement("div");
    head.className = "ca-river-pinned-head";
    const meta = doc.createElement("div");
    meta.className = "ca-river-pinned-meta";

    const sId = pr.sha ? mb.shortCommit(String(pr.sha)) : "";
    const prTag =
      pr.num !== null && pr.num !== undefined ? `PR #${pr.num}` : sId ? `Merge ${sId}` : "PR";
    const badge = doc.createElement("span");
    badge.className = "ca-river-pr-badge";
    badge.textContent = prTag;

    const title = doc.createElement("strong");
    title.className = "ca-river-pr-title";
    title.textContent = String(pr.title || sId || prTag);

    const mergeDate = formatUtcDate(pr.merge_ts ?? 0);
    const cCnt = Math.max(1, Number(pr.commit_count ?? 1));
    const fCnt = Number(pr.files_count ?? pr.file_ids?.length ?? 0);
    const ins = Math.max(0, Number(pr.ins ?? 0));
    const dels = Math.max(0, Number(pr.del ?? 0));

    const stats = doc.createElement("span");
    stats.className = "ca-river-pr-stats";
    stats.textContent = `${mergeDate ? `${mergeDate} · ` : ""}${mb.formatInteger(cCnt)} ${cCnt === 1 ? "commit" : "commits"} · ${mb.formatInteger(fCnt)} ${fCnt === 1 ? "file" : "files"} · +${mb.formatInteger(ins)}/-${mb.formatInteger(dels)}`;

    meta.append(badge, title, stats);

    const unpinBtn = doc.createElement("button");
    unpinBtn.type = "button";
    unpinBtn.className = "chip chip-clear ca-river-unpin-btn";
    unpinBtn.textContent = "Unpin";
    unpinBtn.addEventListener("click", () => {
      state.pinnedPrId = null;
      state.hoveredPrFilePath = null;
      renderPinnedPrBar();
      paint("layout");
    });

    head.append(meta, unpinBtn);
    pinnedPrBar.append(head);

    const filesWrap = doc.createElement("div");
    filesWrap.className = "ca-river-pr-files";
    const fids = Array.isArray(pr.file_ids) ? pr.file_ids.slice(0, 32) : [];
    const mergePos = Number(pr.merge_t ?? 1);

    for (const fid of fids) {
      if (fid < 0 || fid >= prLin.paths.length) {
        continue;
      }
      const fp = prLin.paths[fid];
      if (!fp) {
        continue;
      }
      const sid = serIds && fid < serIds.length ? serIds[fid] : "";
      const dotCol = serColorMap.get(sid) ?? theme.accent;
      const modArr = fid < prLin.fileModT.length ? prLin.fileModT[fid] : [];
      const prevCnt = modArr.filter((pt) => Number.isFinite(pt) && pt < mergePos - 1e-4).length;

      const chip = doc.createElement("button");
      chip.type = "button";
      chip.className = "chip ca-river-file-chip";
      if (state.hoveredPrFilePath === fp) {
        chip.classList.add("is-active");
      }
      chip.setAttribute("data-tip-text", `${fp} (${prevCnt} prior edits)`);

      const dot = doc.createElement("span");
      dot.className = "ca-river-file-swatch";
      dot.setAttribute("aria-hidden", "true");
      dot.style.background = dotCol;

      const name = doc.createElement("span");
      name.className = "ca-river-file-name";
      name.textContent = shortChipPath(fp);

      chip.append(dot, name);
      if (prevCnt > 0) {
        const prev = doc.createElement("span");
        prev.className = "ca-river-file-prev";
        prev.textContent = `${prevCnt}x`;
        chip.append(prev);
      }

      chip.addEventListener("mouseenter", () => {
        state.hoveredPrFilePath = fp;
        paint("hover");
      });
      chip.addEventListener("mouseleave", () => {
        if (state.hoveredPrFilePath === fp) {
          state.hoveredPrFilePath = null;
          paint("hover");
        }
      });
      chip.addEventListener("click", () => {
        api.openFile(servedByRel.get(fp) ?? fp);
      });
      filesWrap.append(chip);
    }

    if (!filesWrap.childNodes.length) {
      const none = doc.createElement("span");
      none.className = "ca-river-readout-hint";
      none.textContent = "No modified file paths recorded for this PR.";
      filesWrap.append(none);
    }
    pinnedPrBar.append(filesWrap);
  }

  /** @param {ReturnType<ReturnType<typeof renderRiver>["hitTest"]>} hit */
  function renderReadout(hit) {
    const theme = readHostVizTheme(doc, mb);
    const cfg = resolveActiveConfig(theme);
    const h = getHistory();
    const soloNote = state.soloId ? ` · Solo: ${state.soloId} (click to clear)` : "";

    readoutEl.textContent = "";
    const left = doc.createElement("span");
    left.className = "ca-river-readout-main";
    const right = doc.createElement("span");
    right.className = "ca-river-readout-hint";

    if (hit?.isPrFileDot && hit.pr) {
      const prTag = hit.pr.num != null ? `PR #${hit.pr.num}` : "PR";
      const prevN = hit.structuredTip.pullRequest?.prevCount ?? 0;
      left.textContent = `${hit.filePath ?? ""} · ${prTag} · ${mb.formatInteger(prevN)} prior edits${soloNote}`;
      right.textContent = "Click dot to open file";
    } else if (hit?.isPullRequest && hit.pr) {
      const prTag = hit.pr.num != null ? `PR #${hit.pr.num}` : "PR";
      const prInfo = hit.structuredTip.pullRequest;
      left.textContent = `${prTag} · ${prInfo?.title ?? ""} · ${mb.formatInteger(prInfo?.commitCount ?? 1)} commits · ${mb.formatInteger(prInfo?.filesCount ?? 0)} files${soloNote}`;
      right.textContent = "Click PR marker to pin lineage";
    } else if (hit?.structuredTip) {
      const tip = hit.structuredTip;
      const prCountText =
        typeof tip.prValue === "number" && Number.isFinite(tip.prValue)
          ? ` · ${mb.formatInteger(tip.prValue)} ${tip.prValue === 1 ? "commit" : "commits"}`
          : "";
      left.textContent = `${tip.label} · ${mb.formatInteger(tip.total)} ${cfg.unit}${prCountText}${soloNote}`;
      right.textContent = tip.rows
        .slice(0, 3)
        .map((r) => `${r.label} ${r.pct.toFixed(0)}%`)
        .join(" · ");
    } else if (cfg.isDepth) {
      const dp = getDepthProfile();
      const unm = typeof dp?.unmeasured_files === "number" ? dp.unmeasured_files : 0;
      left.textContent = `Import Depth profile across ${cfg.labels.length} topological layers${unm > 0 ? ` (${mb.formatInteger(unm)} unmeasured files omitted)` : ""}${soloNote}`;
      right.textContent = h
        ? "Click a language stream to solo"
        : "Non-Git folder: showing structural Import Depth";
    } else if (h) {
      const commits = typeof h.total_commits === "number" ? h.total_commits : 0;
      const fpNote = h.used_first_parent ? " (mainline first-parent)" : "";
      left.textContent = `${mb.formatInteger(commits)} commits${fpNote}${soloNote}`;
      right.textContent =
        "Click stream to solo · Drag plot to scrub timeline · Click PR markers to pin";
    } else {
      left.textContent = "";
      right.textContent = "";
    }

    readoutEl.append(left, right);
  }

  /** @param {"none" | "hover" | "layout"} [transition] */
  function paint(transition = "none") {
    if (disposed || suspended) {
      return;
    }
    const theme = readHostVizTheme(doc, mb);
    const cfg = resolveActiveConfig(theme);
    lastSeries = cfg.series;

    // Show/hide playhead bar based on Git time axis vs Import Depth
    const showPlayhead = !cfg.isDepth && cfg.labels.length > 1 && Boolean(getHistory());
    playheadBar.hidden = !showPlayhead;
    if (!showPlayhead && state.playheadT < 0.995) {
      state.playheadT = 1;
      slider.value = "100";
      playheadDateEl.textContent = "HEAD";
      resetBtn.hidden = true;
      api.setPlayheadCutoff(null);
    }

    renderHistoryStatus();
    if (payload.historyPending && !payload.history) {
      return;
    }

    const defaultStageH = state.expanded ? EXPANDED_STAGE_HEIGHT : DEFAULT_STAGE_HEIGHT;
    const stageRect = stageEl.getBoundingClientRect?.();
    const cw = Math.max(
      260,
      Math.round(stageRect?.width || stageEl.clientWidth || DEFAULT_STAGE_WIDTH),
    );
    const ch = Math.max(
      200,
      Math.round(stageRect?.height || stageEl.clientHeight || defaultStageH),
    );
    const dpr = Math.min(3, Math.max(1, doc.defaultView?.devicePixelRatio || 1));
    const tw = Math.max(1, Math.round(cw * dpr));
    const th = Math.max(1, Math.round(ch * dpr));

    const h = getHistory();
    const maxIdx = Math.max(0, cfg.labels.length - 1);
    const rawMs = !cfg.isDepth && Array.isArray(h?.milestones) ? h.milestones : [];
    const keptMs = rawMs.length > 12 ? [rawMs[0], ...rawMs.slice(1).slice(-11)] : rawMs;
    const milestones = keptMs.map((m) => ({
      idx: clamp(Math.round(Number(m.bucket_idx ?? 0)), 0, maxIdx),
      label: shortMilestone(String(m.title || (m.sha ? mb.shortCommit(String(m.sha)) : ""))),
      kind: m.kind === "pr-merge" ? "milestone" : "peak",
    }));

    const shockwaves =
      !cfg.isDepth && state.showShockwaves
        ? getShockwaves()
            .filter((sw) => sw && typeof sw.idx === "number" && sw.idx >= 0 && sw.idx <= maxIdx)
            .map((sw) => ({
              idx: clamp(Math.round(sw.idx), 0, maxIdx),
              files: Number(sw.files) || 0,
              title: String(
                sw.subject || (sw.sha ? mb.shortCommit(String(sw.sha)) : "") || "Large commit",
              ),
              month: cfg.labels[sw.idx] ?? "",
            }))
        : [];

    const prLin = getPrLineage();
    const pullRequests =
      !cfg.isDepth && state.showPrs && prLin.prs.length > 0
        ? {
            prs: prLin.prs,
            paths: prLin.paths,
            fileSeriesIds: prSeriesIdsForConfig(cfg, prLin),
            fileModT: prLin.fileModT,
            maxVisible: state.prCap > 0 ? state.prCap : null,
            activePrId: state.hoveredPrId,
            pinnedPrId: state.pinnedPrId,
            activeFilePath: state.hoveredPrFilePath,
          }
        : null;

    const prBars =
      !cfg.isDepth && cfg.bucketCommits.length === cfg.labels.length && cfg.labels.length > 1
        ? {
            values: cfg.bucketCommits,
            label: "Commits / bucket",
          }
        : null;

    const effectiveSolo =
      state.soloId ??
      ((cfg.isLanguages || cfg.isDepth) && payload.activeLanguage ? payload.activeLanguage : null);

    lastRenderRes = compositor.render({
      tw,
      th,
      transition,
      paint(ctx) {
        ctx.save();
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const res = renderRiver(
          ctx,
          { x: 0, y: 0, w: cw, h: ch },
          {
            labels: cfg.labels,
            series: cfg.series,
            mode: cfg.mode,
            unit: cfg.unit,
            labelValueMode: cfg.labelValueMode,
            pal: theme,
            soloId: effectiveSolo,
            hoverBucket: state.hoverBucket,
            hoverSeries: state.hoverSeries,
            playheadT: showPlayhead ? state.playheadT : null,
            padL: 18,
            padR: 18,
            padT: milestones.length ? 38 : 26,
            padB: 24,
            formatInteger: (n) => mb.formatInteger(n),
            shortCommit: (c) => mb.shortCommit(c),
            overlays: !cfg.isDepth ? { prBars, milestones, shockwaves, pullRequests } : null,
          },
        );
        ctx.restore();
        return res;
      },
    });
  }

  /** @param {number} clientX */
  function scrubFromClientX(clientX) {
    if (!lastRenderRes || !getHistory()) {
      return;
    }
    const theme = readHostVizTheme(doc, mb);
    if (resolveActiveConfig(theme).isDepth) {
      return;
    }
    const rect = canvas.getBoundingClientRect?.();
    if (!rect || rect.width <= 0) {
      return;
    }
    const pr = lastRenderRes.plotRect;
    const t = clamp((clientX - rect.left - pr.x) / Math.max(1, pr.w), 0.06, 1);
    stopPlayback();
    setPlayhead(t);
  }

  /** @param {MouseEvent} ev */
  const onMouseDown = (ev) => {
    if (ev.button !== 0 || !lastRenderRes) {
      return;
    }
    scrubbing = true;
    scrubMoved = false;
    scrubStartX = ev.clientX;
  };

  /** @param {MouseEvent} ev */
  const onMouseMove = (ev) => {
    if (!lastRenderRes) {
      return;
    }
    if (scrubbing) {
      if (Math.abs(ev.clientX - scrubStartX) > 4) {
        scrubMoved = true;
      }
      if (scrubMoved) {
        scrubFromClientX(ev.clientX);
        return;
      }
    }
    const rect = canvas.getBoundingClientRect?.();
    if (!rect || rect.width <= 0) {
      return;
    }
    const hit = lastRenderRes.hitTest(ev.clientX - rect.left, ev.clientY - rect.top);
    const nb = hit ? hit.bucketIdx : null;
    const ns = hit ? hit.seriesIdx : null;
    const nextPrId = hit?.isPullRequest ? hit.prId : null;
    const nextPrFile = hit?.isPrFileDot ? hit.filePath : null;
    canvas.style.cursor =
      hit && (hit.isPullRequest || hit.seriesIdx !== null) ? "pointer" : "ew-resize";

    if (
      nb !== state.hoverBucket ||
      ns !== state.hoverSeries ||
      nextPrId !== state.hoveredPrId ||
      nextPrFile !== state.hoveredPrFilePath
    ) {
      state.hoverBucket = nb;
      state.hoverSeries = ns;
      state.hoveredPrId = nextPrId;
      state.hoveredPrFilePath = nextPrFile;
      renderReadout(hit);
      paint("hover");
    }
    if (hit) {
      tipAnchor.show(hit.id, hit.anchor, hit.tipHtml);
    } else {
      tipAnchor.hide();
    }
  };

  /** @param {MouseEvent} ev */
  const onClick = (ev) => {
    if (!lastRenderRes) {
      return;
    }
    if (scrubMoved) {
      scrubMoved = false;
      return;
    }
    const rect = canvas.getBoundingClientRect?.();
    if (!rect || rect.width <= 0) {
      return;
    }
    const hit = lastRenderRes.hitTest(ev.clientX - rect.left, ev.clientY - rect.top);
    if (!hit) {
      return;
    }
    if (hit.isPrFileDot && hit.filePath) {
      const rawFiles = Array.isArray(payload.graph?.files) ? payload.graph.files : [];
      const match = rawFiles.find((f) => f && typeof f === "object" && f.path === hit.filePath);
      api.openFile(typeof match?.served_path === "string" ? match.served_path : hit.filePath);
      return;
    }
    if (hit.isPullRequest && hit.prId) {
      state.pinnedPrId = state.pinnedPrId === hit.prId ? null : hit.prId;
      state.hoveredPrFilePath = null;
      tipAnchor.hide();
      renderPinnedPrBar();
      paint("layout");
      return;
    }
    if (hit.seriesIdx !== null && lastSeries[hit.seriesIdx]) {
      const sid = lastSeries[hit.seriesIdx].id;
      state.soloId = state.soloId === sid ? null : sid;
      renderReadout(hit);
      paint("layout");
      return;
    }
    if (state.soloId !== null) {
      state.soloId = null;
      renderReadout(hit);
      paint("layout");
    }
  };

  const onMouseLeave = () => {
    scrubbing = false;
    canvas.style.cursor = "default";
    if (
      state.hoverBucket !== null ||
      state.hoverSeries !== null ||
      state.hoveredPrId !== null ||
      state.hoveredPrFilePath !== null
    ) {
      state.hoverBucket = null;
      state.hoverSeries = null;
      state.hoveredPrId = null;
      state.hoveredPrFilePath = null;
      renderReadout(null);
      paint("hover");
    }
    tipAnchor.hide();
  };

  const onWinMouseUp = () => {
    scrubbing = false;
  };

  playBtn.addEventListener("click", () => {
    if (state.playing) {
      stopPlayback();
    } else {
      startPlayback();
    }
  });
  slider.addEventListener("input", () => {
    stopPlayback();
    setPlayhead(Number(slider.value) / 100);
  });
  resetBtn.addEventListener("click", () => {
    stopPlayback();
    setPlayhead(1);
  });

  canvas.addEventListener("mousedown", onMouseDown);
  canvas.addEventListener("mousemove", onMouseMove);
  canvas.addEventListener("click", onClick);
  canvas.addEventListener("mouseleave", onMouseLeave);
  const win = doc.defaultView;
  win?.addEventListener("mouseup", onWinMouseUp);

  /** @type {ResizeObserver | null} */
  let resizeObserver = null;
  if (typeof ResizeObserver === "function") {
    resizeObserver = new ResizeObserver(() => {
      if (!disposed && !suspended) {
        paint("none");
      }
    });
    resizeObserver.observe(stageEl);
  }

  /** @type {MutationObserver | null} */
  let themeObserver = null;
  if (typeof MutationObserver === "function" && doc.documentElement) {
    themeObserver = new MutationObserver(() => {
      if (disposed) {
        return;
      }
      renderPinnedPrBar();
      if (!suspended) {
        paint("none");
      }
    });
    themeObserver.observe(doc.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
  }

  return Object.freeze({
    /** @param {MetabrowserProgressSnapshot | null} snapshot */
    setProgress(snapshot) {
      if (disposed) {
        return;
      }
      payload = { ...payload, historyProgress: snapshot };
      if (payload.historyPending && !payload.history) {
        renderHistoryStatus();
      }
    },
    /** @param {RiverPayload} next */
    update(next) {
      if (disposed) {
        return;
      }
      const scopeChanged = next.path !== lastPath;
      const historyChanged = next.history !== payload.history;
      const pendingChanged = next.historyPending !== payload.historyPending;
      const graphChanged = next.graph !== payload.graph;
      const langChanged = next.activeLanguage !== payload.activeLanguage;
      const progressChanged = next.historyProgress !== payload.historyProgress;
      const hasGitHistory = Boolean(next.history?.git_available);

      // Ignore unrelated /graph progress or Cycle Inspector updates when Git history is active.
      if (
        !scopeChanged &&
        !historyChanged &&
        !pendingChanged &&
        !langChanged &&
        (!graphChanged || hasGitHistory || next.historyPending)
      ) {
        payload = next;
        if (progressChanged && payload.historyPending && !payload.history) {
          renderHistoryStatus();
        }
        return;
      }

      payload = next;
      lastPath = next.path;

      if (scopeChanged) {
        disposeHistoryTally();
        stopPlayback();
        state.soloId = null;
        state.pinnedPrId = null;
        state.hoveredPrId = null;
        state.hoveredPrFilePath = null;
        state.playheadT = 1;
        slider.value = "100";
        playheadDateEl.textContent = "HEAD";
        resetBtn.hidden = true;
      }

      if (payload.historyPending && !payload.history) {
        renderHistoryStatus();
        renderToolbar();
        return;
      }

      // If Git history just arrived while sitting on depth fallback, upgrade smoothly to Languages.
      const h = getHistory();
      if (h && state.axis === "depth" && availableAxes().some((a) => a.id === "languages")) {
        state.axis = "languages";
      }

      renderHistoryStatus();
      renderToolbar();
      renderPinnedPrBar();
      renderReadout(null);
      paint("layout");
    },
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      disposeHistoryTally();
      stopPlayback();
      tipAnchor.hide();
      compositor.suspend();
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      paint("none");
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      disposeHistoryTally();
      stopPlayback();
      unbindToolbar?.();
      resizeObserver?.disconnect();
      themeObserver?.disconnect();
      canvas.removeEventListener("mousedown", onMouseDown);
      canvas.removeEventListener("mousemove", onMouseMove);
      canvas.removeEventListener("click", onClick);
      canvas.removeEventListener("mouseleave", onMouseLeave);
      win?.removeEventListener("mouseup", onWinMouseUp);
      tipAnchor.dispose();
      compositor.destroy();
    },
  });
}
