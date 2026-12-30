// Metabrowser — on-demand loading for vendored browser libraries.
//
// A script in the shell's eager path is fetched, parsed, and evaluated
// whether or not anything uses it, and that cost is invisible in a request
// count. Libraries that are large, narrowly used, or both are published as
// named bundles instead and fetched the first time a consumer asks for one.
// See "Asset Loading Tiers" in docs/project/architecture/arch-browser-shell.md
// for which tier an asset belongs in and why.
//
// The server publishes the bundles as window.METABROWSER_ASSET_BUNDLES:
// a name maps to the ordered scripts that define it. An entry can promise the
// global it provides or be gated on a global its predecessor installs (a
// Chart.js plugin is inert without Chart). Order matters, so the scripts load
// in sequence.
//
// ensureAsset(name) resolves when the bundle's globals are present. It is
// safe to call from every render: a loaded bundle resolves immediately and
// simultaneous callers share the one in-flight load rather than racing to
// append duplicate <script> tags. Successful entries are retained separately,
// so retrying after a later entry fails never evaluates them twice.
//
// A bundle can instead be one ES module, `{module: url}`: a library whose build
// imports its own parts by relative specifiers, so the browser fetches only the
// parts a caller reaches (Mermaid's entry imports one chunk set per diagram
// type). ensureModule(name) imports it once and resolves to its namespace;
// simultaneous callers share the import, and a failed import is retried by the
// next caller rather than remembered.

((global) => {
  /** @typedef {{src: string, requires?: string, provides?: string}} AssetEntry */
  /** @typedef {{module: string}} ModuleEntry */

  /** @type {Set<string>} */
  const loaded = new Set();
  /** @type {Map<string, Promise<void>>} */
  const loading = new Map();
  /** @type {Set<string>} */
  const loadedScripts = new Set();
  /** @type {Map<string, Promise<void>>} */
  const loadingScripts = new Map();

  /** @returns {Record<string, Array<AssetEntry>>} */
  function bundles() {
    const published = global.METABROWSER_ASSET_BUNDLES;
    if (!published || typeof published !== "object") {
      return {};
    }
    return published;
  }

  /**
   * Late arrival has to re-enhance what is already on screen, which is what
   * app.js listens for. Emitted per script so a consumer that only needs the
   * first one does not wait for the rest.
   * @param {string} src
   */
  function notifyLoaded(src) {
    global.dispatchEvent(
      new CustomEvent("metabrowser:optional-asset-loaded", { detail: { src: src } }),
    );
  }

  /**
   * @param {AssetEntry} entry
   * @returns {Promise<void>}
   */
  function loadScript(entry) {
    return new Promise((resolve, reject) => {
      const src = entry.src;
      const script = global.document.createElement("script");
      script.src = src;
      // Sequenced, not parallel: a bundle's later scripts read globals its
      // earlier ones install.
      script.async = false;
      script.onload = () => {
        try {
          assertProvidedGlobal(entry);
        } catch (error) {
          script.remove();
          reject(error);
          return;
        }
        notifyLoaded(src);
        resolve();
      };
      script.onerror = () => {
        script.remove();
        reject(new Error(`Failed to load asset: ${src}`));
      };
      global.document.head.appendChild(script);
    });
  }

  /**
   * A load event says the browser fetched and evaluated a script; it does not
   * prove that the library initialized. Validate an entry's declared public
   * effect before retaining or announcing it.
   * @param {AssetEntry} entry
   */
  function assertProvidedGlobal(entry) {
    if (!entry.provides) {
      return;
    }
    const globals = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (global));
    if (!globals[entry.provides]) {
      throw new Error(`Asset ${entry.src} did not provide expected global: ${entry.provides}`);
    }
  }

  /**
   * Share and retain each successful script independently of its bundle.
   * A later entry can fail after an earlier module has installed process-wide
   * listeners; retrying that bundle must resume at the failed entry instead of
   * evaluating the successful module again.
   *
   * @param {AssetEntry} entry
   * @returns {Promise<void>}
   */
  function ensureScript(entry) {
    const src = entry.src;
    if (loadedScripts.has(src)) {
      try {
        assertProvidedGlobal(entry);
        return Promise.resolve();
      } catch (error) {
        // A stronger declaration may expose an earlier incomplete load. Do
        // not let the src-only cache turn that missing global into success.
        loadedScripts.delete(src);
        return Promise.reject(error);
      }
    }
    const inFlight = loadingScripts.get(src);
    if (inFlight) {
      return inFlight.then(() => {
        try {
          assertProvidedGlobal(entry);
        } catch (error) {
          // The first caller may have made a weaker src-only declaration.
          // Do not retain that fetch as satisfying a concurrent stronger
          // postcondition; the stronger bundle's first retry must refetch.
          loadedScripts.delete(src);
          throw error;
        }
      });
    }
    const pending = loadScript(entry)
      .then(() => {
        loadedScripts.add(src);
      })
      .finally(() => {
        loadingScripts.delete(src);
      });
    loadingScripts.set(src, pending);
    return pending;
  }

  /**
   * Load the named bundle, once. Resolves when every script in it that still
   * applies has run; rejects if the bundle is unknown or a script fails, so a
   * caller can say so rather than rendering into a surface that will not work.
   * @param {string} name
   * @returns {Promise<void>}
   */
  function ensureAsset(name) {
    if (loaded.has(name)) {
      return Promise.resolve();
    }
    const inFlight = loading.get(name);
    if (inFlight) {
      return inFlight;
    }
    const entries = bundles()[name];
    if (!Array.isArray(entries) || entries.length === 0) {
      return Promise.reject(new Error(`Unknown asset bundle: ${name}`));
    }
    /** @type {Array<Array<AssetEntry>>} */
    const waves = [];
    for (const entry of entries) {
      const prev = waves[waves.length - 1];
      if (prev && prev[0].requires === entry.requires) {
        prev.push(entry);
      } else {
        waves.push([entry]);
      }
    }
    const pending = waves
      .reduce(
        (chain, wave) =>
          chain.then(() => {
            const requires = wave[0].requires;
            const globals = /** @type {Record<string, unknown>} */ (
              /** @type {unknown} */ (global)
            );
            if (requires && !globals[requires]) {
              return undefined;
            }
            return Promise.allSettled(wave.map((entry) => ensureScript(entry))).then((results) => {
              const failed = results.find((result) => result.status === "rejected");
              if (failed) {
                throw failed.reason;
              }
            });
          }),
        /** @type {Promise<void>} */ (Promise.resolve()),
      )
      .then(() => {
        loaded.add(name);
      })
      .finally(() => {
        loading.delete(name);
      });
    loading.set(name, pending);
    return pending;
  }

  /**
   * Each module bundle's import, in flight or settled successfully.
   * @type {Map<string, Promise<unknown>>}
   */
  const modules = new Map();
  /** Module bundles whose import succeeded. @type {Set<string>} */
  const importedModules = new Set();

  /**
   * Whether the named bundle is ready: its scripts ran, or its module was imported. A
   * load or import still in flight, or one that failed, is not.
   * @param {string} name
   * @returns {boolean}
   */
  function assetLoaded(name) {
    return loaded.has(name) || importedModules.has(name);
  }

  /**
   * The namespace of the named module bundle, imported once.
   * @param {string} name
   * @returns {Promise<unknown>}
   */
  function ensureModule(name) {
    const known = modules.get(name);
    if (known) {
      return known;
    }
    const entries = /** @type {unknown} */ (bundles()[name]);
    const entry = Array.isArray(entries) && entries.length === 1 ? entries[0] : null;
    const url =
      entry && typeof entry === "object" && typeof entry.module === "string" ? entry.module : "";
    if (!url) {
      return Promise.reject(new Error(`Unknown module bundle: ${name}`));
    }
    const pending = import(url).then(
      (namespace) => {
        importedModules.add(name);
        return namespace;
      },
      (error) => {
        modules.delete(name);
        throw error;
      },
    );
    modules.set(name, pending);
    return pending;
  }

  global.MetabrowserAssets = {
    ensureAsset: ensureAsset,
    assetLoaded: assetLoaded,
    ensureModule: ensureModule,
  };
})(window);
