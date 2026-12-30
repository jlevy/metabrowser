// On-demand fontset switcher and stale/uncached pull controller.
//
// Loaded with `shell-tools` (for cross-window preference sync) and `settings-menu`
// (when the reader opens the gear menu). First-paint font selection, `<option selected>`,
// and `<link id="app-fontset-css">` are rendered server-side so this adds zero bytes to
// the startup-script budget.
(function mountFontsetSwitcher() {
  const host = /** @type {Window & {
    __metabrowserFontsetSwitchMounted?: boolean;
    __metabrowserFontEpoch?: number;
    getStoredInterfaceFont?(): string;
    applyInterfaceFont?(font: string, persist: boolean): void;
  }} */ (window);
  if (host.__metabrowserFontsetSwitchMounted) {
    return;
  }
  host.__metabrowserFontsetSwitchMounted = true;

  /**
   * The active preview surface host inside `#preview-pane`, or `pane` itself when
   * no `.preview-surface-host` wrapper is mounted.
   *
   * @param {HTMLElement | null} pane
   * @returns {HTMLElement | null}
   */
  function activePreviewRoot(pane) {
    if (!pane) {
      return null;
    }
    const store = /** @type {{
     *   MetabrowserSurfaceStore?: { activePreviewRoot?: (pane: HTMLElement | null) => HTMLElement | null },
     * }} */ (/** @type {unknown} */ (window)).MetabrowserSurfaceStore;
    if (typeof store?.activePreviewRoot === "function") {
      return store.activePreviewRoot(pane);
    }
    const children = pane.children;
    if (children) {
      for (let i = 0; i < children.length; i += 1) {
        const child = /** @type {HTMLElement | null | undefined} */ (children[i]);
        if (
          child?.classList?.contains("preview-surface-host") &&
          child?.dataset?.surfaceState === "active"
        ) {
          return child;
        }
      }
    }
    return pane;
  }

  function bumpFontEpoch() {
    host.__metabrowserFontEpoch = (host.__metabrowserFontEpoch || 0) + 1;
  }

  /**
   * @typedef {{
   *   id: string;
   *   label: string;
   *   status: string;
   *   delivery: string;
   *   etag: string;
   *   cssUrl: string;
   *   roleSummary?: { sans: string; serif: string; mono: string } | null;
   * }} FontsetMeta
   */
  const INTERFACE_FONT_KEY = "metabrowser.interfaceFont";
  /** @type {Record<string, FontsetMeta>} */
  const fontsets = { ...(window.METABROWSER_SETTINGS?.FONTSETS ?? {}) };
  /** @type {Map<string, Promise<void>>} */
  const inflightPulls = new Map();
  /** @type {Promise<void>} */
  let cssLoadPromise = Promise.resolve();

  /** @param {string} name */
  function readCookie(name) {
    try {
      const parts = document.cookie.split("; ");
      for (const part of parts) {
        if (part.startsWith(`${name}=`)) {
          return decodeURIComponent(part.slice(name.length + 1));
        }
      }
    } catch {
      // Ignore inaccessible cookie jar.
    }
    return "";
  }

  /** @param {string} name @param {string} value */
  function writeCookie(name, value) {
    try {
      // biome-ignore lint/suspicious/noDocumentCookie: host-only preference cookie shared across loopback server ports (mirrors app.js).
      document.cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=31536000; SameSite=Lax`;
    } catch {
      // Ignore inaccessible cookie jar.
    }
  }

  function getStoredInterfaceFont() {
    return readCookie(INTERFACE_FONT_KEY);
  }

  /** @param {string} font */
  function updateFontsetDetails(font) {
    const container = document.getElementById("app-font-details");
    const summary = fontsets[font]?.roleSummary;
    if (!container || !summary) {
      return;
    }
    for (const role of /** @type {const} */ (["sans", "serif", "mono"])) {
      const valueEl = container.querySelector(`[data-font-role="${role}"]`);
      if (valueEl) {
        valueEl.textContent = summary[role] || "";
      }
    }
  }

  /** @param {string} font @returns {Promise<void>} */
  function updateStylesheet(font) {
    const link = /** @type {HTMLLinkElement | null} */ (document.getElementById("app-fontset-css"));
    if (!link) {
      return Promise.resolve();
    }
    const meta = fontsets[font];
    const nextHref = meta?.cssUrl || `/api/fonts/fontsets/${encodeURIComponent(font)}.css`;
    if (link.getAttribute("href") === nextHref) {
      return cssLoadPromise;
    }
    cssLoadPromise = new Promise((resolve) => {
      const done = () => resolve();
      link.addEventListener("load", done, { once: true });
      link.addEventListener("error", done, { once: true });
    });
    link.setAttribute("href", nextHref);
    return cssLoadPromise;
  }

  /** @param {Promise<void>} cssReady */
  function refreshRenderedMath(cssReady) {
    const scope = activePreviewRoot(document.getElementById("preview-pane")) ?? document;
    if (!scope.querySelector(".kpress-math-render")) {
      return;
    }
    void cssReady.then(() => {
      const currentScope = activePreviewRoot(document.getElementById("preview-pane")) ?? document;
      if (!currentScope.querySelector(".kpress-math-render")) {
        return;
      }
      void window.metabrowser?.kpressInitMath?.(currentScope, { force: true });
    });
  }

  /** @param {string} font */
  function pullFontset(font) {
    const existing = inflightPulls.get(font);
    if (existing) {
      return existing;
    }
    const promise = (async () => {
      try {
        const resp = await fetch(`/api/fonts/fontsets/${encodeURIComponent(font)}/pull`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        });
        if (!resp.ok) {
          return;
        }
        const data = /** @type {{ fontset?: FontsetMeta }} */ (await resp.json());
        if (data.fontset && typeof data.fontset.id === "string") {
          fontsets[data.fontset.id] = data.fontset;
          if (document.documentElement.getAttribute("data-app-font") === data.fontset.id) {
            bumpFontEpoch();
            const cssReady = updateStylesheet(data.fontset.id);
            updateFontsetDetails(data.fontset.id);
            refreshRenderedMath(cssReady);
          }
        }
      } catch {
        // Offline or network error: keep system fallback rendering cleanly.
      } finally {
        inflightPulls.delete(font);
      }
    })();
    inflightPulls.set(font, promise);
    return promise;
  }

  /**
   * Apply a fontset choice, swap `#app-fontset-css`, and pull uncached/stale blobs when
   * selected by the reader (`persist === true`) or when an edited URL marked the active
   * fontset `stale`.
   *
   * @param {string} font
   * @param {boolean} persist
   */
  function applyInterfaceFont(font, persist) {
    const root = document.documentElement;
    const meta = fontsets[font];
    const previousFont = root.getAttribute("data-app-font");
    const previousMathText = root.getAttribute("data-kpress-math-text");
    root.setAttribute("data-app-font", font);
    if (meta?.delivery === "system" || font === "system") {
      root.setAttribute("data-kpress-math-text", "katex");
    } else {
      root.removeAttribute("data-kpress-math-text");
    }
    if (previousFont !== font || previousMathText !== root.getAttribute("data-kpress-math-text")) {
      bumpFontEpoch();
    }
    if (persist) {
      writeCookie(INTERFACE_FONT_KEY, font);
    }
    const sel = /** @type {HTMLSelectElement | null} */ (
      document.getElementById("app-font-select")
    );
    if (sel && sel.value !== font) {
      sel.value = font;
    }
    const cssReady = updateStylesheet(font);
    updateFontsetDetails(font);
    refreshRenderedMath(cssReady);
    if (meta?.delivery !== "cached") {
      return;
    }
    if (meta.status === "stale" || (persist && meta.status === "not_cached")) {
      void pullFontset(font);
    }
  }

  host.getStoredInterfaceFont = getStoredInterfaceFont;
  host.applyInterfaceFont = applyInterfaceFont;

  if (typeof MutationObserver === "function") {
    let observedProseFont = document.documentElement.getAttribute("data-prose-font");
    new MutationObserver(() => {
      const nextProseFont = document.documentElement.getAttribute("data-prose-font");
      if (nextProseFont !== observedProseFont) {
        observedProseFont = nextProseFont;
        bumpFontEpoch();
      }
    }).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-prose-font"],
    });
  }

  const active = document.documentElement.getAttribute("data-app-font") || "";
  const fontSelect = /** @type {HTMLSelectElement | null} */ (
    document.getElementById("app-font-select")
  );
  if (fontSelect) {
    const validIds = new Set(Array.from(fontSelect.options, (opt) => opt.value));
    const serverSelected =
      Array.from(fontSelect.options).find((opt) => opt.defaultSelected)?.value ||
      fontSelect.options[0]?.value ||
      "";
    // Honor an early reader interaction before this on-demand script loaded (select value
    // differs from server-rendered defaultSelected) without letting stale cached HTML
    // clobber a newer preference cookie.
    if (fontSelect.value && fontSelect.value !== serverSelected && validIds.has(fontSelect.value)) {
      applyInterfaceFont(fontSelect.value, true);
    } else {
      const stored = getStoredInterfaceFont();
      const target =
        (stored && validIds.has(stored) && stored) ||
        (active && validIds.has(active) && active) ||
        serverSelected;
      if (target) {
        applyInterfaceFont(target, false);
      }
    }
    fontSelect.addEventListener("change", (event) => {
      const target = event.currentTarget;
      if (target instanceof HTMLSelectElement) {
        applyInterfaceFont(target.value, true);
      }
    });
  }

  // If the active fontset was edited to point at new font URLs (`stale`), refresh blobs
  // asynchronously after reload and hot-swap `#app-fontset-css` once cached.
  const currentActive = document.documentElement.getAttribute("data-app-font") || "";
  if (currentActive && fontsets[currentActive]?.status === "stale") {
    void pullFontset(currentActive);
  }
})();
