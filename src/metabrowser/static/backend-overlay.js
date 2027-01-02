// Reversible activation, live SSE generation reconciliation, and multi-backend
// federation for hot-loadable `mb-backend/v1` plugins.
//
// Loaded on demand via `ensureAsset("backend-overlay")` only when a worktree
// attaches a remote backend plugin or a plugin invokes `mb.federate(...)`,
// keeping eager startup transfer cost at zero bytes.

(() => {
  if (window.MetabrowserBackendOverlay) {
    return;
  }

  /**
   * @typedef {{
   *   pluginName: string,
   *   moduleUrl: string,
   *   assetsDigest: string,
   *   stylesKey: string,
   *   requires: readonly string[],
   *   generation: number,
   *   revoked: boolean,
   *   abortController: AbortController,
   *   views: Array<{ kindId: string, viewId: string, spec: MetabrowserPublicViewSpec }>,
   *   disposers: Array<() => void>,
   * }} ActivationRecord
   */

  /**
   * @typedef {{
   *   registerView(kindId: string, viewId: string, spec: MetabrowserPublicViewSpec, options?: { hot?: boolean }): boolean,
   *   unregisterView(kindId: string, viewId: string, expectedSpec: MetabrowserPublicViewSpec): boolean,
   *   clearPluginCaches(name: string): void,
   *   replaceAssetTable(config: MetabrowserPublicPluginAssetsConfig): void,
   *   getBaseSdk(): MetabrowserPublicSdk,
   *   onOverlayChanged?: (detail: MetabrowserPublicOverlayChangeDetail) => void,
   * }} OverlayHostHooks
   */

  /**
   * Strict worktree-only overlay guard: pinned Git revisions and non-worktree
   * qualified sources never mount or reconcile remote backend plugins.
   *
   * @param {{ METABROWSER_SOURCE_KIND?: unknown, METABROWSER_SOURCE_PIN?: unknown, METABROWSER_TREE_SOURCE?: unknown }} [win]
   * @returns {boolean}
   */
  function isWorktreeOverlayAllowed(win = window) {
    if (win.METABROWSER_SOURCE_KIND === "git_revision") {
      return false;
    }
    const pin = win.METABROWSER_SOURCE_PIN;
    if (pin && typeof pin === "object") {
      return false;
    }
    const tree = /** @type {{ kind?: string } | null | undefined} */ (
      /** @type {unknown} */ (win.METABROWSER_TREE_SOURCE)
    );
    if (
      tree &&
      typeof tree === "object" &&
      typeof tree.kind === "string" &&
      tree.kind !== "worktree"
    ) {
      return false;
    }
    return true;
  }

  /**
   * Build a generation-scoped SDK proxy passed to one hot-loadable plugin's
   * `activate(mb)`. Every registration, listener, and shortcut created through
   * this registrar is tracked on `record` and cleanly revoked on disable or
   * replacement. Late registrations after revocation are ignored safely.
   *
   * @param {MetabrowserPublicSdk} baseMb
   * @param {OverlayHostHooks} hostHooks
   * @param {ActivationRecord} record
   * @returns {MetabrowserPublicSdk & { readonly signal: AbortSignal, onDispose(fn: () => void): void }}
   */
  function createScopedRegistrar(baseMb, hostHooks, record) {
    const trackDisposer = (/** @type {unknown} */ maybeDispose) => {
      if (typeof maybeDispose !== "function") {
        return;
      }
      const fn = /** @type {() => void} */ (maybeDispose);
      if (record.revoked) {
        try {
          fn();
        } catch (error) {
          console.error(`metabrowser plugin '${record.pluginName}' late dispose error:`, error);
        }
        return;
      }
      record.disposers.push(fn);
    };

    const scopedShortcuts = Object.freeze({
      attach(
        /** @type {HTMLElement} */ element,
        /** @type {Parameters<NonNullable<MetabrowserPublicSdk["shortcuts"]>["attach"]>[1]} */ options,
      ) {
        if (record.revoked || !baseMb.shortcuts?.attach) {
          return {
            retarget() {},
            detach() {},
          };
        }
        const handle = baseMb.shortcuts.attach(element, {
          ...(options || {}),
          signal: options?.signal ?? record.abortController.signal,
        });
        trackDisposer(() => handle.detach());
        return handle;
      },
    });

    /** @type {MetabrowserPublicSdk & { readonly signal: AbortSignal, onDispose(fn: () => void): void }} */
    const scoped = Object.assign(Object.create(baseMb), {
      signal: record.abortController.signal,
      onDispose(/** @type {() => void} */ fn) {
        trackDisposer(fn);
      },
      registerView(
        /** @type {string} */ kindId,
        /** @type {string} */ viewId,
        /** @type {MetabrowserPublicViewSpec} */ spec,
      ) {
        if (record.revoked) {
          return;
        }
        const accepted = hostHooks.registerView(kindId, viewId, spec, { hot: true });
        if (accepted) {
          record.views.push({ kindId, viewId, spec });
        }
      },
      onInventoryChange(
        /** @type {Parameters<MetabrowserPublicSdk["onInventoryChange"]>[0]} */ listener,
      ) {
        if (record.revoked) {
          return () => {};
        }
        const unsub = baseMb.onInventoryChange(listener);
        trackDisposer(unsub);
        return unsub;
      },
      watchFile(
        /** @type {Parameters<MetabrowserPublicSdk["watchFile"]>[0]} */ path,
        /** @type {Parameters<MetabrowserPublicSdk["watchFile"]>[1]} */ listener,
      ) {
        if (record.revoked) {
          return () => {};
        }
        const unsub = baseMb.watchFile(path, listener);
        trackDisposer(unsub);
        return unsub;
      },
      watchRollup(
        /** @type {Parameters<MetabrowserPublicSdk["watchRollup"]>[0]} */ path,
        /** @type {Parameters<MetabrowserPublicSdk["watchRollup"]>[1]} */ listener,
        /** @type {Parameters<MetabrowserPublicSdk["watchRollup"]>[2]} */ options,
      ) {
        if (record.revoked) {
          return () => {};
        }
        const unsub = baseMb.watchRollup(path, listener, options);
        trackDisposer(unsub);
        return unsub;
      },
      shortcuts: scopedShortcuts,
    });
    return scoped;
  }

  /**
   * Parallel same-origin fan-out across one or more plugin data hooks with
   * partial-degradation isolation and cooperative abort on navigation.
   *
   * @param {readonly MetabrowserPublicFederateCall[]} calls
   * @param {MetabrowserPublicFederateOptions} [options]
   * @returns {Promise<MetabrowserPublicFederateResult>}
   */
  async function federate(calls, options = {}) {
    if (!Array.isArray(calls)) {
      throw new TypeError("metabrowser.federate: calls must be an array");
    }
    const fetchData =
      typeof options.fetchPluginData === "function"
        ? options.fetchPluginData
        : window.metabrowser?.fetchPluginData;
    if (typeof fetchData !== "function") {
      throw new Error("metabrowser.federate: fetchPluginData is unavailable");
    }
    const controller = new AbortController();
    const externalSignals = [options.signal, options.navigationSignal].filter(
      /** @returns {s is AbortSignal} */ (s) => Boolean(s),
    );
    const onAbort = () => {
      if (!controller.signal.aborted) {
        controller.abort();
      }
    };
    for (const sig of externalSignals) {
      if (sig.aborted) {
        controller.abort();
        break;
      }
      sig.addEventListener("abort", onAbort, { once: true });
    }

    /** @type {ReturnType<typeof setTimeout> | null} */
    let timeoutHandle = null;
    if (typeof options.timeoutMs === "number" && options.timeoutMs > 0) {
      timeoutHandle = setTimeout(() => {
        if (!controller.signal.aborted) {
          controller.abort();
        }
      }, options.timeoutMs);
    }

    try {
      const settled = await Promise.allSettled(
        calls.map(async (call, index) => {
          const key = call.key || `${call.plugin}/${call.route}#${index}`;
          const data = await fetchData(call.plugin, call.route, call.params, {
            signal: controller.signal,
          });
          if (
            data &&
            typeof data === "object" &&
            /** @type {Record<string, unknown>} */ (data).type === "plugin_error"
          ) {
            const detail =
              /** @type {Record<string, unknown>} */ (data).detail ||
              /** @type {Record<string, unknown>} */ (data).error ||
              "plugin_error";
            return /** @type {MetabrowserPublicFederateItem} */ ({
              key,
              plugin: call.plugin,
              route: call.route,
              ok: false,
              error: String(detail),
              data,
            });
          }
          return /** @type {MetabrowserPublicFederateItem} */ ({
            key,
            plugin: call.plugin,
            route: call.route,
            ok: true,
            data,
          });
        }),
      );

      /** @type {MetabrowserPublicFederateItem[]} */
      const results = settled.map((outcome, index) => {
        const call = calls[index];
        const key = call.key || `${call.plugin}/${call.route}#${index}`;
        if (outcome.status === "fulfilled") {
          return outcome.value;
        }
        const reason = outcome.reason;
        if (typeof console !== "undefined" && typeof console.error === "function") {
          console.error(
            "[metabrowser] federated plugin call failed:",
            call.plugin,
            call.route,
            reason,
          );
        }
        return {
          key,
          plugin: call.plugin,
          route: call.route,
          ok: false,
          error: controller.signal.aborted
            ? "Request was cancelled."
            : "Plugin data could not be loaded.",
        };
      });
      const degraded = results.some((item) => !item.ok);
      return Object.freeze({
        degraded,
        aborted: controller.signal.aborted,
        results: Object.freeze(results),
      });
    } finally {
      if (timeoutHandle !== null) {
        clearTimeout(timeoutHandle);
      }
      for (const sig of externalSignals) {
        sig.removeEventListener("abort", onAbort);
      }
    }
  }

  /**
   * Single-owner browser controller for hot-loadable backend plugin activation,
   * revocation, replacement, dependency cascade, and SSE generation reconciliation.
   *
   * @param {OverlayHostHooks} hostHooks
   * @param {{ window?: { METABROWSER_SOURCE_KIND?: unknown, METABROWSER_SOURCE_PIN?: unknown, METABROWSER_TREE_SOURCE?: unknown } }} [env]
   */
  function createOverlayController(hostHooks, env = {}) {
    const win = env.window ?? window;
    /** @type {string | null} */
    let serverInstanceId = null;
    let generation = 0;
    let overlayDigest = "base";
    let reconcileSeq = 0;
    /** @type {Map<string, MetabrowserPluginAssets>} */
    const activeHotDescriptors = new Map();
    /** @type {Map<string, ActivationRecord>} */
    const activations = new Map();
    /** @type {Map<string, number>} */
    const pluginTokens = new Map();
    /** @type {Set<string>} */
    const basePluginNames = new Set();

    /** @param {string} name */
    function bumpToken(name) {
      const next = (pluginTokens.get(name) ?? 0) + 1;
      pluginTokens.set(name, next);
      return next;
    }

    /** @param {MetabrowserPluginAssets} descriptor */
    function stylesKeyOf(descriptor) {
      return Array.isArray(descriptor.styles) ? descriptor.styles.join("\0") : "";
    }

    /**
     * Revoke one hot-loadable plugin completely: dispose hooks, unregister only
     * views owned by this activation, abort its signal, and clear SDK caches so
     * re-enable at an unchanged URL cleanly re-activates.
     *
     * @param {string} pluginName
     * @returns {boolean}
     */
    function revokePlugin(pluginName) {
      bumpToken(pluginName);
      const record = activations.get(pluginName);
      const hadDescriptor = activeHotDescriptors.delete(pluginName);
      if (record) {
        activations.delete(pluginName);
        record.revoked = true;
        try {
          record.abortController.abort();
        } catch (error) {
          console.error(`metabrowser plugin '${pluginName}' abort error:`, error);
        }
        // Run custom disposers in reverse registration order inside independent boundaries.
        for (let i = record.disposers.length - 1; i >= 0; i -= 1) {
          try {
            record.disposers[i]();
          } catch (error) {
            console.error(`metabrowser plugin '${pluginName}' dispose error:`, error);
          }
        }
        record.disposers.length = 0;
        for (const entry of record.views) {
          hostHooks.unregisterView(entry.kindId, entry.viewId, entry.spec);
        }
        record.views.length = 0;
      }
      hostHooks.clearPluginCaches(pluginName);
      return Boolean(record || hadDescriptor);
    }

    /**
     * Transitively revoke any remaining hot plugin whose declared `requires`
     * points at a missing or already-revoked plugin.
     *
     * @returns {string[]}
     */
    function cascadeRevokeBrokenRequires() {
      /** @type {string[]} */
      const cascaded = [];
      let changed = true;
      while (changed) {
        changed = false;
        for (const [name, desc] of Array.from(activeHotDescriptors.entries())) {
          const reqs = Array.isArray(desc.requires) ? desc.requires : [];
          const missing = reqs.some(
            (dep) => !basePluginNames.has(dep) && !activeHotDescriptors.has(dep),
          );
          if (missing) {
            revokePlugin(name);
            cascaded.push(name);
            changed = true;
          }
        }
      }
      return cascaded;
    }

    /**
     * Reserve an import token for `descriptor` before awaiting `import(url)`.
     * Returns `null` if worktree overlays are disallowed or the descriptor is stale.
     *
     * @param {MetabrowserPluginAssets} descriptor
     * @returns {{ token: number, moduleUrl: string, generation: number } | null}
     */
    function beginHotImport(descriptor) {
      if (!isWorktreeOverlayAllowed(win)) {
        return null;
      }
      const current = activeHotDescriptors.get(descriptor.name);
      if (!current || current.module !== descriptor.module) {
        return null;
      }
      const token = bumpToken(descriptor.name);
      return { token, moduleUrl: descriptor.module, generation };
    }

    /**
     * Activate an imported hot-loadable ES module if and only if its import
     * token is still current (refuses late `import()` completions after disable
     * or replacement). Rolls back all partial registrations if `activate(mb)` throws.
     *
     * @param {MetabrowserPluginAssets} descriptor
     * @param {Record<string, unknown>} moduleExports
     * @param {{ token: number, moduleUrl: string, generation: number }} claim
     * @returns {Promise<{ activated: boolean, stale?: boolean, error?: unknown }>}
     */
    async function completeHotActivation(descriptor, moduleExports, claim) {
      const current = activeHotDescriptors.get(descriptor.name);
      if (
        !isWorktreeOverlayAllowed(win) ||
        !current ||
        current.module !== claim.moduleUrl ||
        pluginTokens.get(descriptor.name) !== claim.token
      ) {
        return { activated: false, stale: true };
      }

      // Already activated for this exact token?
      const existing = activations.get(descriptor.name);
      if (existing && !existing.revoked && existing.moduleUrl === descriptor.module) {
        return { activated: true };
      }

      const activateFn = moduleExports?.activate;
      if (typeof activateFn !== "function") {
        const err = new TypeError(
          `hot-loadable plugin '${descriptor.name}' must export activate(mb)`,
        );
        console.error(err.message);
        revokePlugin(descriptor.name);
        return { activated: false, error: err };
      }

      /** @type {ActivationRecord} */
      const record = {
        pluginName: descriptor.name,
        moduleUrl: descriptor.module,
        assetsDigest: descriptor.assetsDigest || "",
        stylesKey: stylesKeyOf(descriptor),
        requires: Array.isArray(descriptor.requires) ? [...descriptor.requires] : [],
        generation,
        revoked: false,
        abortController: new AbortController(),
        views: [],
        disposers: [],
      };
      activations.set(descriptor.name, record);
      const scopedMb = createScopedRegistrar(hostHooks.getBaseSdk(), hostHooks, record);

      try {
        const maybeDisposer = await Promise.resolve(activateFn(scopedMb));
        // Re-check currency after async activate() finishes.
        if (record.revoked || pluginTokens.get(descriptor.name) !== claim.token) {
          if (typeof maybeDisposer === "function") {
            try {
              maybeDisposer();
            } catch (error) {
              console.error(`metabrowser plugin '${descriptor.name}' stale dispose error:`, error);
            }
          }
          return { activated: false, stale: true };
        }
        if (typeof maybeDisposer === "function") {
          record.disposers.push(/** @type {() => void} */ (maybeDisposer));
        }
        return { activated: true };
      } catch (error) {
        console.error(`metabrowser plugin '${descriptor.name}' activate() threw:`, error);
        revokePlugin(descriptor.name);
        // Cascade-revoke any dependent hot plugin that required this broken provider.
        cascadeRevokeBrokenRequires();
        return { activated: false, error };
      }
    }

    /**
     * Apply a full `/api/plugins/assets` (or initial shell) asset configuration.
     *
     * @param {MetabrowserPublicPluginAssetsConfig} config
     * @param {{ initial?: boolean }} [options]
     * @returns {{ applied: boolean, changed: boolean, removedPlugins: string[], changedPlugins: string[] }}
     */
    function applyAssetsConfig(config, options = {}) {
      const nextInstanceId =
        typeof config.server_instance_id === "string" ? config.server_instance_id : null;
      const nextGeneration = typeof config.generation === "number" ? config.generation : 0;
      const nextDigest = typeof config.overlay_digest === "string" ? config.overlay_digest : "base";

      if (
        !options.initial &&
        nextInstanceId !== null &&
        serverInstanceId !== null &&
        nextInstanceId === serverInstanceId &&
        nextGeneration < generation
      ) {
        return { applied: false, changed: false, removedPlugins: [], changedPlugins: [] };
      }

      const overlayAllowed = isWorktreeOverlayAllowed(win);
      /** @type {Record<string, MetabrowserPluginAssets>} */
      const nextPluginsFiltered = {};
      /** @type {Record<string, string[]>} */
      const nextKindsFiltered = {};

      basePluginNames.clear();
      /** @type {Map<string, MetabrowserPluginAssets>} */
      const nextHot = new Map();

      for (const [name, desc] of Object.entries(config.plugins || {})) {
        if (desc.hotLoadable === true) {
          if (overlayAllowed) {
            nextPluginsFiltered[name] = desc;
            nextHot.set(name, desc);
          }
        } else {
          basePluginNames.add(name);
          nextPluginsFiltered[name] = desc;
        }
      }
      for (const [kind, names] of Object.entries(config.kinds || {})) {
        const kept = names.filter((/** @type {string} */ n) =>
          Object.hasOwn(nextPluginsFiltered, n),
        );
        if (kept.length > 0) {
          nextKindsFiltered[kind] = kept;
        }
      }

      /** @type {string[]} */
      const removedPlugins = [];
      /** @type {string[]} */
      const changedPlugins = [];

      // 1. Revoke removed or replaced hot plugins.
      for (const [name, prev] of Array.from(activeHotDescriptors.entries())) {
        const next = nextHot.get(name);
        if (!next) {
          revokePlugin(name);
          removedPlugins.push(name);
          continue;
        }
        const replaced =
          prev.module !== next.module ||
          (prev.assetsDigest || "") !== (next.assetsDigest || "") ||
          stylesKeyOf(prev) !== stylesKeyOf(next);
        if (replaced) {
          revokePlugin(name);
          changedPlugins.push(name);
        }
      }

      // 2. Register newly added or replaced hot descriptors.
      for (const [name, next] of nextHot.entries()) {
        if (!activeHotDescriptors.has(name)) {
          activeHotDescriptors.set(name, next);
          if (!changedPlugins.includes(name)) {
            changedPlugins.push(name);
          }
        }
      }

      // 3. Cascade-revoke any hot plugin with broken requirements.
      const cascaded = cascadeRevokeBrokenRequires();
      for (const name of cascaded) {
        delete nextPluginsFiltered[name];
        if (!removedPlugins.includes(name)) {
          removedPlugins.push(name);
        }
      }
      if (cascaded.length > 0) {
        for (const kind of Object.keys(nextKindsFiltered)) {
          nextKindsFiltered[kind] = nextKindsFiltered[kind].filter((n) =>
            Object.hasOwn(nextPluginsFiltered, n),
          );
          if (nextKindsFiltered[kind].length === 0) {
            delete nextKindsFiltered[kind];
          }
        }
      }

      const effectiveDigest = overlayAllowed ? nextDigest : "base";
      const prevInstanceId = serverInstanceId;
      const prevGeneration = generation;
      const prevDigest = overlayDigest;

      serverInstanceId = nextInstanceId;
      generation = overlayAllowed ? nextGeneration : 0;
      overlayDigest = effectiveDigest;

      hostHooks.replaceAssetTable({
        server_instance_id: serverInstanceId ?? undefined,
        generation,
        overlay_digest: overlayDigest,
        plugins: nextPluginsFiltered,
        kinds: nextKindsFiltered,
        offeredViews: config.offeredViews,
      });

      const changed =
        !options.initial &&
        (prevInstanceId !== serverInstanceId ||
          prevGeneration !== generation ||
          prevDigest !== overlayDigest ||
          removedPlugins.length > 0 ||
          changedPlugins.length > 0);

      if (changed) {
        hostHooks.onOverlayChanged?.({
          serverInstanceId,
          generation,
          overlayDigest,
          removedPlugins,
          changedPlugins,
        });
      }

      return { applied: true, changed, removedPlugins, changedPlugins };
    }

    /**
     * Reconcile against an SSE `plugins.changed` or `fs.snapshot` signal by
     * fetching `GET /api/plugins/assets` only when `(server_instance_id, generation, overlay_digest)`
     * has changed. Out-of-order replies are discarded cleanly.
     *
     * @param {{ server_instance_id?: string | null, generation?: number | null, plugin_generation?: number | null, overlay_digest?: string | null }} signalMeta
     * @param {() => Promise<MetabrowserPublicPluginAssetsConfig>} fetchAssets
     * @returns {Promise<{ fetched: boolean, applied: boolean, changed: boolean }>}
     */
    async function reconcileFromServer(signalMeta, fetchAssets) {
      if (!isWorktreeOverlayAllowed(win)) {
        // Revision pages never apply overlays; if anything was somehow mounted, revoke it.
        if (activeHotDescriptors.size > 0 || activations.size > 0) {
          for (const name of Array.from(activeHotDescriptors.keys())) {
            revokePlugin(name);
          }
        }
        return { fetched: false, applied: false, changed: false };
      }

      const incomingInstance =
        typeof signalMeta?.server_instance_id === "string" ? signalMeta.server_instance_id : null;
      const rawGen =
        typeof signalMeta?.generation === "number"
          ? signalMeta.generation
          : typeof signalMeta?.plugin_generation === "number"
            ? signalMeta.plugin_generation
            : null;
      const incomingDigest =
        typeof signalMeta?.overlay_digest === "string" ? signalMeta.overlay_digest : null;

      if (
        incomingInstance !== null &&
        serverInstanceId !== null &&
        incomingInstance === serverInstanceId &&
        rawGen !== null &&
        rawGen === generation &&
        (incomingDigest === null || incomingDigest === overlayDigest)
      ) {
        return { fetched: false, applied: false, changed: false };
      }

      reconcileSeq += 1;
      const mySeq = reconcileSeq;
      const config = await fetchAssets();
      if (mySeq !== reconcileSeq) {
        return { fetched: true, applied: false, changed: false };
      }
      const outcome = applyAssetsConfig(config);
      return { fetched: true, applied: outcome.applied, changed: outcome.changed };
    }

    function snapshotState() {
      return Object.freeze({
        serverInstanceId,
        generation,
        overlayDigest,
        activeHotPlugins: Object.freeze(Array.from(activeHotDescriptors.keys()).sort()),
        activatedPlugins: Object.freeze(Array.from(activations.keys()).sort()),
      });
    }

    return Object.freeze({
      applyAssetsConfig,
      beginHotImport,
      completeHotActivation,
      reconcileFromServer,
      revokePlugin,
      snapshotState,
    });
  }

  window.MetabrowserBackendOverlay = Object.freeze({
    createOverlayController,
    createScopedRegistrar,
    federate,
    isWorktreeOverlayAllowed,
  });
})();
