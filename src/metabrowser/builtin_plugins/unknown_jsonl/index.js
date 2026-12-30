// Generic JSONL and NDJSON views: Log and Raw JSON draw with the agents plugin's
// renderers, and Table draws with the table plugin's shared grid (`mountTable`),
// each loaded on demand through declared dependencies (`requires = ["agents", "table"]`).
(() => {
  const mb = window.metabrowser;
  if (!mb) {
    console.error("metabrowser unknown-jsonl plugin: window.metabrowser missing — SDK not loaded");
    return;
  }

  /** @type {WeakMap<HTMLElement, object>} */
  const mounts = new WeakMap();
  /** @type {{disposeLog: (container?: HTMLElement) => void} | null} */
  let agentLog = null;

  /** @type {WeakMap<HTMLElement, object>} */
  const tableMounts = new WeakMap();
  /** @type {Promise<{mountTable: typeof import("../table/table-view.js").mountTable}> | null} */
  let tableModule = null;
  /** @type {ReturnType<MetabrowserPublicSdk["loadStructuredTree"]> | null} */
  let structuredTreePromise = null;

  /**
   * Lazily load the shared inline structured tree renderer only when an open record
   * actually renders a JSON cell, so opening generic JSONL/NDJSON tables pays no eager cost.
   *
   * @param {HTMLElement} host
   * @param {unknown} value
   */
  function renderJson(host, value) {
    let disposed = false;
    /** @type {{dispose?: () => void} | null} */
    let inner = null;
    if (typeof mb.loadStructuredTree !== "function") {
      host.textContent = JSON.stringify(value);
      return undefined;
    }
    structuredTreePromise ??= mb.loadStructuredTree();
    const pending = structuredTreePromise;
    void pending.then(
      (tree) => {
        if (disposed || !host.isConnected) {
          return;
        }
        const mount = host.ownerDocument.createElement("div");
        mount.className = "structured-tree-mount";
        host.replaceChildren(mount);
        inner = tree.renderInlineTree(mount, value, { virtualize: false }) ?? null;
      },
      () => {
        if (structuredTreePromise === pending) {
          structuredTreePromise = null;
        }
        if (!disposed && host.isConnected) {
          host.textContent = JSON.stringify(value);
        }
      },
    );
    return {
      dispose() {
        disposed = true;
        inner?.dispose?.();
        inner = null;
      },
    };
  }

  /** @param {"renderLog" | "renderRaw"} renderer @returns {Parameters<typeof mb.registerView>[2]} */
  function sharedView(renderer) {
    return {
      async render(container, ctx) {
        const mount = {};
        mounts.set(container, mount);
        const provider = await (await mb.plugins.load("agents")).loadLogRenderers();
        agentLog = provider;
        if (mounts.get(container) !== mount) {
          return;
        }
        return provider[renderer](container, ctx);
      },
      dispose(container) {
        mounts.delete(container);
        // Raw JSON holds nothing to release; the log view's filters and listeners do.
        if (renderer === "renderLog") {
          agentLog?.disposeLog(container);
        }
      },
    };
  }

  /** @returns {Parameters<typeof mb.registerView>[2]} */
  function tableView() {
    return {
      async render(container, ctx) {
        const mount = {};
        tableMounts.set(container, mount);
        tableModule ??=
          /** @type {Promise<{mountTable: typeof import("../table/table-view.js").mountTable}>} */ (
            mb.plugins.load("table")
          );
        const pending = tableModule;
        let mod;
        try {
          mod = await pending;
        } catch (err) {
          if (tableModule === pending) {
            tableModule = null;
          }
          throw err;
        }
        if (tableMounts.get(container) !== mount) {
          return;
        }
        return mod.mountTable(container, {
          path: ctx.path ?? "",
          renderJson,
        });
      },
      dispose(container) {
        tableMounts.delete(container);
      },
    };
  }

  mb.registerView("unknown-jsonl", "log", sharedView("renderLog"));
  mb.registerView("unknown-jsonl", "table", tableView());
  mb.registerView("unknown-jsonl", "raw", sharedView("renderRaw"));
})();
