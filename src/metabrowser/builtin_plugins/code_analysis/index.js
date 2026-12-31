// Built-in Code Analysis plugin: lightweight eager entry point.
//
// Asset loading tier: eager stub only. The view controller, pure model and stylesheet
// load on demand when a user first opens Code, adding no requests to plain folder loads.
//
// The plugin declares `[plugin] availability` in manifest.toml so it is only mounted
// when `fdu >= 0.8.0` is available on PATH.

const mb = window.metabrowser;
if (!mb) {
  throw new Error("code-analysis plugin: window.metabrowser is not available");
}

/**
 * Lazy-mount wrapper returning a synchronous surface-retention handle so `suspend()`,
 * `resume()`, `dispose()`, and `refresh()` remain race-free even if invoked while the
 * dynamic module import is still in flight.
 *
 * @param {HTMLElement} container
 * @param {MetabrowserPublicRenderContext} ctx
 */
function renderCodeTab(container, ctx) {
  /** @type {{ suspend?: () => void, resume?: () => void, dispose?: () => void, refresh?: (next: MetabrowserPublicRenderContext) => Promise<boolean> } | null} */
  let inner = null;
  let disposed = false;
  let suspended = false;
  /** @type {MetabrowserPublicRenderContext | null} */
  let pendingRefresh = null;

  const ready = import("./code-analysis-view.js").then((viewMod) => {
    if (disposed) {
      return;
    }
    inner = viewMod.mountCodeAnalysisView(container, pendingRefresh ?? ctx, mb);
    pendingRefresh = null;
    if (suspended) {
      inner.suspend?.();
    }
  });

  return Object.freeze({
    ready,
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      inner?.suspend?.();
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      inner?.resume?.();
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      suspended = false;
      pendingRefresh = null;
      inner?.dispose?.();
      inner = null;
    },
    /** @param {MetabrowserPublicRenderContext} next */
    async refresh(next) {
      if (disposed) {
        return false;
      }
      if (inner?.refresh) {
        return inner.refresh(next);
      }
      pendingRefresh = next;
      await ready;
      return !disposed;
    },
  });
}

mb.registerView("folder", "code", { render: renderCodeTab });

export {};
