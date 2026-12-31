// Compact folder treemap: the map component (treemap-map.js) at a small,
// fixed height, under File Overview's type breakdown.
//
// It answers the question the breakdown above it cannot, where in the folder
// the space or the files sit, at a glance, without leaving the Overview. It
// draws the same tree the Treemap view does and follows the section's measure
// and Show ignored. It shares the section's hover, so pointing at a breakdown
// legend entry marks that family's cells here too. A cell opens the Treemap
// view: a folder's cell at that folder, a file's or a remainder's at the
// folder holding it, and the outer box, labelled with the folder's name, at
// the folder itself. Every cell, however small, names itself in its tooltip.
//
// Its box is decided by the breakdown's answer, which the section holds its
// first paint for (file-overview-panel.js), so the box is there or not from
// that paint on instead of appearing or going away under the reader: it is
// left out when the index failed, stopped at its cap before finishing this
// folder, or the folder holds no files in the population shown, since the
// breakdown above already says why; otherwise it is kept, with a skeleton
// until the map draws. The map asks for its own deep rollup only once the
// index has settled: during a scan every answer would be discarded, and the
// deep one is the costliest body the route serves (ROLLUP_BODY_CACHE_ENTRIES
// in settings.py).

import { createCompactLayout } from "./treemap-compact-layout.js";
import {
  createTreemapMap,
  isCompleteSnapshot,
  peekWarmTreemapRollup,
  retainTreemap,
  TREEMAP_LOADING_HTML,
  TREEMAP_VIEW_ID,
  treemapAvailability,
  treemapRollupQuery,
  warmTreemapRollup,
  withOuterBox,
} from "./treemap-map.js";
import { decodeRollupEnvelope } from "./treemap-rollup-decode.js";

/** @typedef {{classFor: (key: string) => string, styleFor: (key: string) => string, paint: (element: HTMLElement, key: string) => void}} TreemapPalette */
/** @typedef {{metric: "size" | "files", includeIgnored: boolean}} TreemapState */
/** @typedef {{mount: (container: HTMLElement) => () => void, get: () => TreemapState, subscribe: (listener: (state: TreemapState) => void) => () => void}} FolderRollupControls */

const UNAVAILABLE_HTML = '<div class="preview-empty">Treemap unavailable.</div>';

/**
 * The folder a cell opens the Treemap at: a folder's own, or the one holding
 * a file. A remainder carries its folder's path.
 * @param {Record<string, any>} cell
 * @returns {string}
 */
function treemapFolderOf(cell) {
  if (cell.kind !== "file") {
    return cell.path;
  }
  const slash = cell.path.lastIndexOf("/");
  return slash === -1 ? "" : cell.path.slice(0, slash);
}

/**
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} context
 * @param {MetabrowserPublicSdk} mb
 * @param {TreemapPalette} palette
 * @param {FolderRollupControls} rollupControls
 * @param {{signal?: AbortSignal, hover?: import("./distribution-hover.js").DistributionHover}} options
 * @returns {{dispose: () => void, suspend: () => void, resume: () => void, follow: (snapshot: Record<string, any> | null) => void, refresh: () => Promise<void>}}
 *   `follow` takes each answer the section's breakdown gets (null when its
 *   request failed with nothing to show), and `refresh` reads the map again
 *   once its watch has started.
 */
export function mountCompactTreemap(container, context, mb, palette, rollupControls, options) {
  const path = context.path || "";
  let state = rollupControls.get();
  let disposed = false;
  let suspended = false;
  let needsRedrawOnResume = false;
  /** The breakdown's last answer; undefined until it has one. */
  /** @type {Record<string, any> | null | undefined} */
  let section;
  /** The map's own last answer. */
  /** @type {Record<string, any> | null} */
  let envelope = null;
  /** @type {Record<string, any> | null} */
  let tree = null;
  let failed = false;
  let lastWidth = -1;
  /** @type {ReturnType<MetabrowserPublicSdk["watchRollup"]> | null} */
  let watch = null;
  /** @type {(() => void) | null} */
  let cancelFullRollupWarmup = null;
  /** @type {boolean | null} */
  let warmedIgnoredState = null;

  function scheduleFullRollupWarmup() {
    if (
      disposed ||
      suspended ||
      typeof mb.fetchRollup !== "function" ||
      !isCompleteSnapshot(envelope) ||
      !envelope?.node
    ) {
      return;
    }
    const targetIgnored = state.includeIgnored;
    if (peekWarmTreemapRollup(mb, path, targetIgnored) !== null) {
      warmedIgnoredState = targetIgnored;
      return;
    }
    if (warmedIgnoredState === targetIgnored) {
      return;
    }
    warmedIgnoredState = targetIgnored;
    cancelFullRollupWarmup?.();
    cancelFullRollupWarmup = null;
    const run = (/** @type {{signal?: AbortSignal}} */ ctx) => {
      cancelFullRollupWarmup = null;
      if (disposed || suspended || ctx?.signal?.aborted) {
        if (warmedIgnoredState === targetIgnored) {
          warmedIgnoredState = null;
        }
        return;
      }
      return warmTreemapRollup(mb, path, targetIgnored, { signal: ctx?.signal });
    };
    const warmup = /** @type {any} */ (mb)?.warmup;
    if (warmup && typeof warmup.registerWarmup === "function") {
      try {
        cancelFullRollupWarmup = warmup.registerWarmup("T2", `treemap:full-rollup:${path}`, run, {
          scope: `route:/view/${path}`,
        });
        return;
      } catch {
        // Fall back to `mb.whenIdle` below.
      }
    }
    if (typeof mb.whenIdle === "function") {
      try {
        cancelFullRollupWarmup = mb.whenIdle(() => {
          void run({});
        });
      } catch {
        cancelFullRollupWarmup = null;
      }
    }
  }

  container.classList.add("tm-compact");
  const viewport = document.createElement("div");
  viewport.className = "tm-viewport tm-viewport-compact";
  viewport.setAttribute("role", "application");
  viewport.setAttribute("aria-label", "Folder treemap");
  // Keep the live region mounted and give it the notice's box only when it has a message.
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  status.setAttribute("data-severity", "warning");
  container.append(viewport, status);

  const backgroundLayout = typeof Worker === "function" ? createCompactLayout() : undefined;
  const map = createTreemapMap(mb, palette, viewport, {
    size: "compact",
    backgroundLayout,
    getState: () => state,
    hover: options.hover,
    onActivate(cell) {
      void mb.navigation.open({ path: treemapFolderOf(cell) }, { viewId: TREEMAP_VIEW_ID });
    },
  });

  /**
   * Files in the population shown, from the answer's totals: emptiness is a
   * fact of the data, not of how many cells a box had room for.
   * @param {Record<string, any>} node
   */
  function shownFiles(node) {
    return state.includeIgnored ? node.total_files : node.unignored_files;
  }

  const activeContainer = /** @type {HTMLElement} */ (
    container.closest("[data-tab-content]") || container
  );

  function startWatch() {
    watch = mb.watchRollup(
      path,
      {
        active: () => !suspended && mb.viewState.isActive(activeContainer),
        ...treemapRollupQuery(),
        encoding: "compact",
        /** @param {unknown} error */
        onError(error) {
          if (disposed) {
            return;
          }
          console.warn("Could not load the compact treemap.", error);
          if (!isCompleteSnapshot(envelope) || !envelope?.node) {
            failed = true;
            relayout();
          } else if (!status.textContent) {
            status.className = "notice tm-status";
            status.textContent = "Could not refresh the treemap. Showing the previous data.";
          }
        },
      },
      /** @param {Record<string, any>} next */
      (next) => {
        if (disposed || retainTreemap(envelope, next)) {
          return;
        }
        envelope = decodeRollupEnvelope(next);
        tree = envelope.node ? withOuterBox(envelope.node) : null;
        failed = false;
        status.textContent = "";
        status.className = "";
        relayout();
        scheduleFullRollupWarmup();
      },
    );
  }

  // The breakdown controls only the box. Its tallies may change while the deep
  // watch still holds exactly the same tree, in which case there is nothing to draw.
  function sectionPresentation() {
    const availability = section === undefined ? "loading" : treemapAvailability(section, false);
    if (
      section === null ||
      availability === "unavailable" ||
      (availability === "map" && section?.node && shownFiles(section.node) === 0)
    ) {
      return "hidden";
    }
    return availability;
  }

  function relayout() {
    if (disposed) {
      return;
    }
    if (suspended) {
      needsRedrawOnResume = true;
      return;
    }
    const presentation = sectionPresentation();
    if (presentation === "hidden") {
      container.hidden = true;
      map.render(null);
      return;
    }
    container.hidden = false;
    if (presentation !== "map") {
      // Still scanning: the map's own request waits for the index to settle.
      map.render(null, { placeholderHtml: TREEMAP_LOADING_HTML });
      return;
    }
    if (!watch) {
      startWatch();
    }
    const availability = treemapAvailability(envelope, failed);
    if (availability !== "map") {
      map.render(null, {
        placeholderHtml: availability === "unavailable" ? UNAVAILABLE_HTML : TREEMAP_LOADING_HTML,
      });
      return;
    }
    lastWidth = viewport.clientWidth;
    map.render(tree, {
      placeholderHtml: TREEMAP_LOADING_HTML,
    });
  }
  relayout();

  const unsubscribeControls = rollupControls.subscribe((next) => {
    if (next.metric !== state.metric || next.includeIgnored !== state.includeIgnored) {
      const ignoredChanged = next.includeIgnored !== state.includeIgnored;
      state = next;
      if (suspended) {
        needsRedrawOnResume = true;
      } else {
        relayout();
        if (ignoredChanged) {
          scheduleFullRollupWarmup();
        }
      }
    }
  });
  const unsubscribeActive = mb.viewState.subscribeActive(activeContainer, (active) => {
    if (active && !suspended && watch?.stale()) {
      void watch.refresh();
    }
  });
  // The map's width follows the pane; its height is fixed in styles.css.
  const resizeObserver =
    typeof ResizeObserver !== "undefined"
      ? new ResizeObserver(() => {
          if (suspended) {
            return;
          }
          const width = viewport.clientWidth;
          if (width !== lastWidth) {
            lastWidth = width;
            relayout();
          }
        })
      : null;
  resizeObserver?.observe(viewport);

  const abort = () => dispose();
  options.signal?.addEventListener("abort", abort, { once: true });

  function suspend() {
    if (disposed || suspended) {
      return;
    }
    suspended = true;
    if (cancelFullRollupWarmup) {
      cancelFullRollupWarmup();
      cancelFullRollupWarmup = null;
      warmedIgnoredState = null;
    }
    resizeObserver?.disconnect();
    backgroundLayout?.cancel();
    map.suspend();
    mb.tooltip.hide(container);
  }

  function resume() {
    if (disposed || !suspended) {
      return;
    }
    suspended = false;
    resizeObserver?.observe(viewport);
    const mapNeedsRedraw = map.resume({ redraw: false });
    const widthChanged = viewport.clientWidth !== lastWidth;
    const shouldRelayout = needsRedrawOnResume || mapNeedsRedraw || widthChanged;
    needsRedrawOnResume = false;
    if (shouldRelayout) {
      relayout();
    }
    if (mb.viewState.isActive(activeContainer) && watch?.stale()) {
      void watch.refresh();
    }
    if (
      isCompleteSnapshot(envelope) &&
      envelope?.node &&
      peekWarmTreemapRollup(mb, path, state.includeIgnored) === null
    ) {
      if (warmedIgnoredState === state.includeIgnored && !cancelFullRollupWarmup) {
        warmedIgnoredState = null;
      }
      scheduleFullRollupWarmup();
    }
  }

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    suspended = false;
    cancelFullRollupWarmup?.();
    cancelFullRollupWarmup = null;
    options.signal?.removeEventListener("abort", abort);
    resizeObserver?.disconnect();
    watch?.dispose();
    unsubscribeControls();
    unsubscribeActive();
    map.dispose();
    // The map's tooltip, and no other surface's (mb-alff).
    mb.tooltip.hide(container);
  }
  return Object.freeze({
    dispose,
    suspend,
    resume,
    /** @param {Record<string, any> | null} snapshot */
    follow(snapshot) {
      if (
        treemapAvailability(envelope, false) === "map" &&
        retainTreemap(section ?? null, snapshot)
      ) {
        return;
      }
      const previous = sectionPresentation();
      section = snapshot;
      if (previous !== sectionPresentation()) {
        relayout();
      }
    },
    async refresh() {
      await watch?.refresh();
      await backgroundLayout?.whenPainted();
    },
  });
}
