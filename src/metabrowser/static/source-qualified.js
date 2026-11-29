// A qualified code document keeps its URL selector and its render's resolved revision.

(() => {
  const source = window.METABROWSER_TREE_SOURCE;
  const base = window.location.href;
  const events = "/api/event-log";
  const status = "/api/source/status";
  const sourceRoutes = new Set([status, "/api/source/refs"]);
  const readPosts = new Set(["/api/kpress/render", "/api/kpress/export", "/api/events/watch"]);

  /** @param {string} value */
  const atom = (value) =>
    encodeURIComponent(value).replace(/[!'()*]/g, (ch) => hex(ch.charCodeAt(0)));

  /** @param {number} byte */
  function hex(byte) {
    return `%${byte.toString(16).toUpperCase().padStart(2, "0")}`;
  }

  /** @param {string | Uint8Array} path */
  function filePath(path) {
    if (typeof path === "string") {
      return path.split("/").map(atom).join("/");
    }
    return Array.from(path, (byte) => {
      const ch = String.fromCharCode(byte);
      return /[A-Za-z0-9._~/-]/.test(ch) ? ch : hex(byte);
    }).join("");
  }

  /**
   * @param {MetabrowserTreeSourceKind} kind
   * @param {string} selector
   */
  function root(kind, selector) {
    return `/tree/${kind}/${kind === "worktree" ? "" : `${atom(selector)}/`}`;
  }

  /**
   * @param {MetabrowserTreeSourceKind} kind
   * @param {string} selector
   * @param {string | Uint8Array} path
   * @param {string} fragment
   */
  function codeHref(kind, selector, path = "", fragment = "") {
    return root(kind, selector) + filePath(path) + (fragment ? `#${atom(fragment)}` : "");
  }

  /**
   * A chooser row's source comes from the ref namespace, independent of the shown tip.
   * @param {string | null} ref
   * @param {boolean} checkout
   * @param {string} path A URL-encoded path from the currently shown document.
   */
  function refHref(ref, checkout, path) {
    if (ref === null) {
      return checkout ? root("worktree", "") + path : null;
    }
    if (!checkout && ref.startsWith("refs/remotes/origin/")) {
      return root("branch", ref.slice("refs/remotes/origin/".length)) + path;
    }
    for (const [prefix, kind] of /** @type {const} */ ([
      ["refs/heads/", "branch"],
      ["refs/tags/", "tag"],
      ["refs/remotes/", "remote"],
    ])) {
      if (ref.startsWith(prefix)) {
        return root(kind, ref.slice(prefix.length)) + path;
      }
    }
    const pull = /^refs\/pull\/([1-9]\d*)\/head$/.exec(ref);
    return pull === null ? null : root("pull", pull[1]) + path;
  }

  /** @param {string | null} pathname */
  function encodedPath(pathname) {
    if (source !== undefined && pathname?.startsWith(source.href)) {
      return pathname.slice(source.href.length);
    }
    if (!pathname?.startsWith("/view/")) {
      return "";
    }
    const path = pathname.slice("/view/".length);
    if (window.METABROWSER_SOURCE_KIND !== "git_revision") {
      return path;
    }
    try {
      return window.MetabrowserGitPath?.urlPath(path) ?? "";
    } catch {
      // Existing container addresses can combine a Git path and a virtual suffix.
      return "";
    }
  }

  /** @param {string} path @param {string} query */
  function encodeGitTarget(path, query) {
    // The GitPath names a stored blob. A virtual container entry belongs to the
    // presentation of that blob, so its path travels in a separate query field.
    const cut = path.search(/\/(?!g1-|$)/);
    const git = window.MetabrowserGitPath;
    if (!git) {
      throw new TypeError("qualified Git route requires its path codec");
    }
    return cut < 0
      ? { path: git.urlPath(path), query }
      : {
          path: git.urlPath(path.slice(0, cut)),
          query: [query, `_mb_entry=${atom(path.slice(cut + 1))}`].filter(Boolean).join("&"),
        };
  }

  /** @param {string} path @param {string} query */
  function decodeGitTarget(path, query) {
    const wire = window.MetabrowserGitPath?.wireFromUrl(path);
    if (wire === undefined) {
      return null;
    }
    const parts = query.split("&");
    const entry = parts.filter((part) => part.startsWith("_mb_entry="));
    if (entry.length === 0) {
      return { path: wire, query };
    }
    const inner = decodeURIComponent(entry[0].slice("_mb_entry=".length));
    if (entry.length > 1 || !wire || wire.endsWith("/") || !inner) {
      return null;
    }
    return { path: `${wire}/${inner}`, query: parts.filter((part) => part !== entry[0]).join("&") };
  }

  /** @param {string} address @param {string} method */
  function scopeURL(address, method = "GET") {
    if (source === undefined) {
      return null;
    }
    const url = new URL(address, base);
    if (url.origin !== new URL(base).origin) {
      return null;
    }
    const path = url.pathname;
    if (method === "POST" ? !readPosts.has(path) : method !== "GET" && method !== "HEAD") {
      return null;
    }
    // An explicit view already identifies the source and path to read.
    if (path === "/api/file" && url.searchParams.has("tree_view")) {
      return null;
    }
    if (
      path !== "/raw" &&
      !path.startsWith("/raw/") &&
      !sourceRoutes.has(path) &&
      (!path.startsWith("/api/") ||
        path === events ||
        path.startsWith(`${events}/`) ||
        path.startsWith("/api/source/") ||
        path.startsWith("/api/plugin/github/"))
    ) {
      return null;
    }
    url.searchParams.set("_mb_source", source.href);
    if (source.oid !== null && path !== status) {
      url.searchParams.set("_mb_revision", source.oid);
    }
    return url;
  }

  /** @param {string} address */
  function rawHref(address) {
    if (source?.href === "/tree/worktree/" && address.startsWith("/raw/")) {
      return `/raw-worktree/${address.slice("/raw/".length)}`;
    }
    const url = scopeURL(address);
    return url === null ? address : url.pathname + url.search + url.hash;
  }

  /**
   * Attach the source to model reads from this document. A Request keeps its user-provided
   * method, body, credentials and signal; static and repository-wide URLs stay as written.
   * @param {typeof fetch} fetchImpl
   * @returns {typeof fetch}
   */
  function scopedFetch(fetchImpl) {
    return (input, init) => {
      const method = (
        init?.method ?? (input instanceof Request ? input.method : "GET")
      ).toUpperCase();
      const address =
        typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const url = scopeURL(address, method);
      return fetchImpl(
        url === null ? input : input instanceof Request ? new Request(url, input) : url,
        init,
      );
    };
  }

  window.MetabrowserSourceRoutes = Object.freeze({
    codeHref,
    decodeGitTarget,
    encodedPath,
    encodeGitTarget,
    rawHref,
    refHref,
    scopedFetch,
  });
  if (source !== undefined && typeof window.fetch === "function") {
    window.fetch = scopedFetch(window.fetch.bind(window));
  }
})();
