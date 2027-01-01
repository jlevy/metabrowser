// Keep browser and native history labels on the route the main pane has actually shown.
// Loaded with the deferred shell tools. No renderer, fetch, or history entry of its own.

(() => {
  const preview = document.getElementById("preview-pane");
  if (!preview || window.MetabrowserPageLabels) {
    return;
  }

  const routes = window.MetabrowserNavigationRoute;
  const shellTitle = document.title;
  const fileHeader = ":scope > .view-header";
  const pullHeader = ":scope > .github-pull > .page-header .github-pull-title";
  const issueHeader =
    ":scope > .issue-host > .page-header .github-pull-title, :scope > .github-issue-page > .page-header .github-pull-title";
  const commitStage = ":scope > .git-commit-stage";
  const stackOverview = "Stack Overview";
  const pullsList = "Pull requests";
  const issuesList = "Issues";
  const rootIcons = new Map([
    ["folder", "folderDot"],
    ["git", "folderGit2"],
    ["mirror", "folderCloud"],
  ]);
  const pullIcons = new Map([
    ["draft", "gitPullRequestDraft"],
    ["closed", "gitPullRequestClosed"],
    ["merged", "gitMerge"],
  ]);
  const issueIcons = new Map([
    ["open", "circleDot"],
    ["completed", "circleCheck"],
    ["not_planned", "circleSlash"],
  ]);
  const tabNames = new Map([
    ["conversation", "Conversation"],
    ["docs", "Docs"],
    ["files", "Changes"],
    ["changes", "Changes"],
    ["guided", "Guided Review"],
    ["checks", "Checks"],
  ]);
  const filters = new Map([
    ["open", "Open"],
    ["closed", "Closed"],
    ["all", "All"],
  ]);

  /** @param {string | null | undefined} text */
  function plainText(text) {
    // biome-ignore lint/suspicious/noControlCharactersInRegex: plain text for the window and menus
    return (text ?? "").replace(/[\s\u0000-\u001f\u007f]+/gu, " ").trim();
  }

  /** @param {string} text */
  function boundedBridgeText(text) {
    const bytes = new TextEncoder().encode(text);
    // A streaming decode omits a partial UTF-8 character at the boundary.
    return bytes.length <= 512
      ? text
      : new TextDecoder().decode(bytes.subarray(0, 512), { stream: true });
  }

  /** @param {string} path */
  function basename(path) {
    return routes.displayPath(path.split("/").at(-1) ?? "");
  }

  /** @param {...(string | null | undefined)} parts */
  function contextText(...parts) {
    return parts.filter(Boolean).join(" · ");
  }

  /** @param {string} state @param {string} search */
  function listContext(state, search) {
    const searched = (new URLSearchParams(search).get("q") ?? "").trim().length > 0;
    return contextText(filters.get(state), searched ? "Search" : null);
  }

  function sourceContext() {
    const href = window.METABROWSER_TREE_SOURCE?.href;
    if (!href) {
      return window.METABROWSER_SOURCE_CHECKOUT?.working_tree ? "Working tree" : null;
    }
    // The shell supplies a canonical source root. Decode the selector once for display.
    const [, , kind, encoded] = href.split("/");
    const selector = decodeURIComponent(encoded);
    switch (kind) {
      case "worktree":
        return "Working tree";
      case "branch":
        return selector;
      case "remote":
        return `Remote ${selector}`;
      case "tag":
        return `Tag ${selector}`;
      case "rev":
        return `Commit ${window.MetabrowserFormatters.shortCommit(selector)}`;
      case "pull":
        return `Pull request #${selector}`;
      default:
        return null;
    }
  }

  /** @param {string | undefined} fragment */
  function lineContext(fragment) {
    const anchors = window.MetabrowserSourceLineAnchors;
    const range = anchors?.parse(fragment);
    return range && anchors ? anchors.spoken({ ...range, status: "shown", message: "" }) : null;
  }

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

  /**
   * Each mounted heading must match the current address. A connected, inert stage and
   * the retained page it replaces can coexist while a read is in flight. Direct active-root
   * selectors exclude stages and suspended sibling hosts, and identity matching excludes
   * the retained page.
   */
  function describe() {
    const root = activePreviewRoot(preview);
    const { pathname, search, hash } = window.location;
    const target = routes.parse(pathname, search, hash);
    if (target) {
      const source = sourceContext();
      if (!target.path && window.history.state?.gitLanding === true) {
        return {
          title: "Commits",
          icon: "gitCommit",
          context: source,
          committed: preview?.dataset.previewOwner === "git",
        };
      }
      const path = target.path.replace(/\/$/, "");
      const header = root?.querySelector(fileHeader);
      const committed = header?.getAttribute("data-path") === path;
      const folder = committed
        ? header?.classList.contains("folder-header")
        : target.path.endsWith("/");
      const basenameContext = path.includes("/")
        ? routes.displayPath(path.slice(0, path.lastIndexOf("/")))
        : null;
      const view = /** @type {string | null | undefined} */ (
        window.MetabrowserSourceLineAnchors?.preferredView(target)
      );
      const rootViewContext =
        view === "contributors"
          ? "Contributors"
          : view === "pulse"
            ? target.fragment === "pulse-releases"
              ? "Pulse · Releases"
              : target.fragment === "pulse-refs"
                ? "Pulse · Branches & Tags"
                : "Pulse"
            : view === "activity"
              ? "Activity"
              : null;
      const viewContext =
        view === "source" ? "Source" : view === "table" ? "Table" : rootViewContext;
      const rootKind = document.getElementById("header-root-kind")?.dataset.rootKind;
      const rootIcon = rootIcons.get(rootKind ?? "") || "folder";
      const fileIcon = committed
        ? header?.querySelector(".view-header-icon")?.getAttribute("data-page-icon")
        : null;
      return {
        title:
          (committed ? header?.querySelector(".view-header-title")?.textContent : null) ||
          basename(path) ||
          shellTitle,
        icon:
          path === ""
            ? rootIcon
            : folder
              ? "folder"
              : fileIcon && Object.hasOwn(window.MetabrowserIcons ?? {}, fileIcon)
                ? fileIcon
                : "file",
        context: contextText(
          source,
          basenameContext,
          rootViewContext ?? lineContext(target.fragment) ?? target.fragment ?? viewContext,
        ),
        committed,
      };
    }

    const pulls = window.MetabrowserPullRoute;
    const stack = pulls?.parseStack(pathname);
    const pull = pulls?.parsePull(pathname);
    const review = stack || pull;
    if (review) {
      const heading = root?.querySelector(pullHeader);
      const host = /** @type {HTMLElement | null | undefined} */ (heading?.closest(".github-pull"));
      const number = `#${review.number}`;
      const committed =
        !!heading &&
        !host?.inert &&
        host?.classList.contains(stack ? "pull-stack-host" : "pull-request-host") &&
        heading.querySelector(".github-pull-number")?.textContent === number;
      const title = committed
        ? heading.querySelector(".github-pull-title-text")?.textContent
        : null;
      const state = heading?.querySelector(".github-pull-state-icon")?.getAttribute("data-state");
      return {
        title: title || (stack ? stackOverview : `Pull request ${number}`),
        icon: stack ? "layers" : pullIcons.get(state ?? "") || "gitPullRequest",
        context: contextText(title || stack ? number : null, tabNames.get(review.tab), review.file),
        committed,
      };
    }

    const list = pulls?.parsePulls(pathname, search);
    if (list) {
      return {
        title: pullsList,
        icon: "gitPullRequest",
        context: listContext(list.state, search),
        committed: !!root?.querySelector(":scope > .pull-request-list-host > .github-pulls-page"),
      };
    }

    const issueRoutes = window.MetabrowserIssueRoute;
    const issue = issueRoutes?.parseIssue(pathname);
    if (issue) {
      const heading = root?.querySelector(issueHeader);
      const host = /** @type {HTMLElement | null | undefined} */ (
        heading?.closest(".issue-host, .github-issue-page")
      );
      const number = `#${issue.number}`;
      const committed =
        !!heading &&
        !host?.inert &&
        heading.querySelector(".github-pull-number")?.textContent === number;
      const title = committed
        ? heading.querySelector(".github-pull-title-text")?.textContent
        : null;
      const state = heading?.querySelector(".github-issue-state-icon")?.getAttribute("data-state");
      return {
        title: title || `Issue ${number}`,
        icon: issueIcons.get(state ?? "") || "circleDot",
        context: title ? number : null,
        committed,
      };
    }

    const issueListRoute = issueRoutes?.parseIssues(pathname, search);
    if (issueListRoute) {
      return {
        title: issuesList,
        icon: "circleDot",
        context: listContext(issueListRoute.state, search),
        committed: !!root?.querySelector(":scope > .issue-list-host"),
      };
    }

    const commit = routes.parseCommit(pathname);
    if (commit) {
      const stage = root?.querySelector(commitStage);
      const committed = stage?.getAttribute("data-revision") === commit.revision;
      const short = committed
        ? stage?.querySelector(".git-commit-sha")?.textContent
        : window.MetabrowserFormatters.shortCommit(commit.revision);
      const title = committed ? stage?.querySelector("h1.git-commit-subject")?.textContent : null;
      return {
        title: title || `Commit ${short || commit.revision}`,
        icon: "gitCommit",
        context: contextText(title ? short : null, commit.file),
        committed,
      };
    }

    return { title: shellTitle, icon: "folder", committed: false };
  }

  let published = "";
  let observedHref = window.location.href;
  function publish() {
    const { title, icon, context, committed } = describe();
    const plainTitle = plainText(title) || shellTitle;
    if (document.title !== plainTitle) {
      document.title = plainTitle;
    }
    if (!committed || !window.metabrowserHost?.actions?.includes("navigation-history")) {
      return;
    }
    const bridge =
      /** @type {Window & {webkit?: {messageHandlers?: {metabrowserNavigation?: {postMessage: (label: unknown) => void}}}}} */ (
        window
      );
    const label = {
      kind: "label",
      url: window.location.href,
      title: boundedBridgeText(plainTitle),
      icon,
      context: boundedBridgeText(plainText(context)) || null,
    };
    const signature = JSON.stringify(label);
    if (signature !== published) {
      bridge.webkit?.messageHandlers?.metabrowserNavigation?.postMessage(label);
      published = signature;
    }
  }

  let queued = false;
  function addressChanged() {
    if (observedHref !== window.location.href) {
      if (pendingHistoryTransition?.popstateSeen) {
        pendingHistoryTransition = null;
      }
      observedHref = window.location.href;
      published = "";
    }
    if (!queued) {
      queued = true;
      queueMicrotask(() => {
        queued = false;
        publish();
      });
    }
  }

  const HISTORY_TRANSITION_DURATION_MS = 90;
  const HISTORY_TRANSITION_OFFSET_PX = 8;
  const HISTORY_TRANSITION_TTL_MS = 600;
  /** @type {{direction: "back" | "forward", expiresAt: number, popstateSeen: boolean, popstateHref: string | null} | null} */
  let pendingHistoryTransition = null;
  /** @type {Animation[]} */
  let activeHistoryAnimations = [];

  function cancelHistoryAnimations() {
    for (const animation of activeHistoryAnimations) {
      animation.cancel();
    }
    activeHistoryAnimations = [];
  }

  /** @param {"back" | "forward"} direction */
  function prepareHistoryTransition(direction) {
    if (direction !== "back" && direction !== "forward") {
      return;
    }
    pendingHistoryTransition = {
      direction,
      expiresAt: Date.now() + HISTORY_TRANSITION_TTL_MS,
      popstateSeen: false,
      popstateHref: null,
    };
  }

  /** @param {Node | null} node @returns {boolean} */
  function isAnimatableNode(node) {
    if (!(node instanceof Element)) {
      return false;
    }
    if (
      node.classList.contains("preview-file-stage") ||
      node.classList.contains("loading") ||
      /** @type {HTMLElement} */ (node).inert
    ) {
      return false;
    }
    if (node.classList.contains("preview-surface-host")) {
      if (/** @type {HTMLElement} */ (node).dataset?.surfaceState !== "active") {
        return false;
      }
      const children = node.children;
      if (!children || typeof children.length !== "number") {
        return false;
      }
      return Array.from(children).some((child) => isAnimatableNode(child));
    }
    return true;
  }

  /** @param {"back" | "forward"} direction @param {HTMLElement | null} [host] */
  function animateHistoryArrival(direction, host = null) {
    cancelHistoryAnimations();
    if (!preview || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) {
      return;
    }
    const rtl = window.getComputedStyle?.(preview)?.direction === "rtl";
    const sign = (direction === "back" ? -1 : 1) * (rtl ? -1 : 1);
    const offset = sign * HISTORY_TRANSITION_OFFSET_PX;
    const root = host && host !== preview ? host : activePreviewRoot(preview);
    const targets = Array.from(root?.children ?? []).filter((child) => isAnimatableNode(child));
    for (const target of targets) {
      if (typeof target.animate !== "function") {
        continue;
      }
      const animation = target.animate(
        [
          { opacity: 0.92, transform: `translateX(${offset}px)` },
          { opacity: 1, transform: "translateX(0)" },
        ],
        {
          duration: HISTORY_TRANSITION_DURATION_MS,
          easing: "cubic-bezier(0.2, 0, 0, 1)",
        },
      );
      activeHistoryAnimations.push(animation);
      animation.addEventListener?.(
        "finish",
        () => {
          activeHistoryAnimations = activeHistoryAnimations.filter((item) => item !== animation);
        },
        { once: true },
      );
    }
  }

  /**
   * Consume a pending Back/Forward transition at most once for the active surface.
   *
   * @param {HTMLElement | null} [host]
   */
  function consumeHistoryTransition(host = null) {
    if (!pendingHistoryTransition?.popstateSeen) {
      return false;
    }
    const root = host && host !== preview ? host : activePreviewRoot(preview);
    if (!root || (root !== preview && !isAnimatableNode(root))) {
      return false;
    }
    const targets = Array.from(root.children ?? []).filter((child) => isAnimatableNode(child));
    if (targets.length === 0) {
      return false;
    }
    const transition = pendingHistoryTransition;
    pendingHistoryTransition = null;
    if (Date.now() <= transition.expiresAt && transition.popstateHref === window.location.href) {
      animateHistoryArrival(transition.direction, root);
      return true;
    }
    return false;
  }

  /**
   * Called by `MetabrowserSurfaceStore` when a surface commits (`H100`) or resumes
   * (Tier 1 / Tier 2), so history arrival animations and page labels update even when
   * activation flips attributes rather than adding `#preview-pane` child nodes.
   *
   * @param {HTMLElement | null} [host]
   */
  function surfaceActivated(host = null) {
    consumeHistoryTransition(host);
    addressChanged();
  }

  /** Stop suppressing repeats when traversing, including between equal URLs. */
  function restore() {
    if (pendingHistoryTransition) {
      if (Date.now() <= pendingHistoryTransition.expiresAt) {
        pendingHistoryTransition.popstateSeen = true;
        pendingHistoryTransition.popstateHref = window.location.href;
      } else {
        pendingHistoryTransition = null;
      }
    }
    observedHref = window.location.href;
    published = "";
    addressChanged();
  }

  /** @param {string} href */
  function rootViewForHref(href) {
    try {
      const parsed = new URL(href);
      const target = routes.parse(parsed.pathname, parsed.search, parsed.hash);
      if (target?.path !== "") {
        return null;
      }
      const view = /** @type {string | null | undefined} */ (
        window.MetabrowserSourceLineAnchors?.preferredView(target)
      );
      return view === "pulse" || view === "activity" || view === "contributors" ? view : null;
    } catch {
      return null;
    }
  }

  /** @param {HashChangeEvent} [event] */
  function handleHashChange(event) {
    if (pendingHistoryTransition) {
      const oldView = event?.oldURL ? rootViewForHref(event.oldURL) : null;
      const newView = rootViewForHref(window.location.href);
      // Clear pending transitions on in-page hash jumps (which do not replace `#preview-pane`
      // children) so they cannot animate an unrelated link click within the TTL window.
      if (oldView === newView) {
        pendingHistoryTransition = null;
      }
    }
    addressChanged();
  }

  // Most subtree work is body content (a diff, Markdown, a live log). Only changes
  // near an app-owned header, or the installation of a new pane, can change its identity.
  new MutationObserver((changes) => {
    const activeRoot = activePreviewRoot(preview);
    if (
      pendingHistoryTransition?.popstateSeen &&
      changes.some(
        (change) =>
          (change.target === preview || change.target === activeRoot) &&
          change.type === "childList" &&
          Array.from(change.addedNodes ?? []).some((node) => isAnimatableNode(node)),
      )
    ) {
      consumeHistoryTransition(activeRoot);
    }
    if (
      changes.some(({ target }) => {
        const node = target instanceof Element ? target : target.parentElement;
        return (
          node === preview ||
          node === activeRoot ||
          node?.matches(
            ".view-header, .github-pull, .pull-request-list-host, .issue-list-host, .issue-host, .github-issue-page",
          ) === true ||
          !!node?.closest(
            ".view-header-title, .page-header.github-pull-header, .git-commit-subject",
          )
        );
      })
    ) {
      addressChanged();
    }
  }).observe(preview, {
    childList: true,
    subtree: true,
    characterData: true,
    attributes: true,
    attributeFilter: ["data-state", "data-page-icon", "data-preview-owner", "data-surface-state"],
  });

  window.addEventListener("popstate", restore);
  window.addEventListener("pageshow", restore);
  window.addEventListener("hashchange", handleHashChange);
  window.addEventListener("metabrowser:navigation-fragment", addressChanged);

  /** @param {Record<string, any> | null | undefined} entry */
  function compactTallyEntry(entry) {
    if (!entry) {
      return null;
    }
    return {
      type: entry.type || null,
      total_files: entry.total_files === undefined ? null : entry.total_files,
      total_size: entry.total_size === undefined ? null : entry.total_size,
      size: entry.size === undefined ? null : entry.size,
      mtime: entry.mtime === undefined ? null : entry.mtime,
      mtime_ns: entry.mtime_ns === undefined ? null : entry.mtime_ns,
      newest_mtime_ns: entry.newest_mtime_ns === undefined ? null : entry.newest_mtime_ns,
      empty: entry.empty === undefined ? null : entry.empty,
      gitignored: !!entry.gitignored,
    };
  }

  /** @param {string[]} paths @param {Array<Record<string, any>> | null | undefined} tree */
  function cachedTallyEntries(paths, tree) {
    const wanted = new Set(paths);
    /** @type {Map<string, ReturnType<typeof compactTallyEntry>>} */
    const found = new Map();
    const stack = Array.isArray(tree) ? Array.from(tree) : [];
    while (stack.length > 0 && wanted.size > 0) {
      const node = stack.pop();
      if (!node) {
        continue;
      }
      if (wanted.has(node.path)) {
        found.set(node.path, compactTallyEntry(node));
        wanted.delete(node.path);
      }
      if (Array.isArray(node.children)) {
        for (let i = 0; i < node.children.length; i += 1) {
          stack.push(node.children[i]);
        }
      }
    }
    return found;
  }

  /**
   * Collect pending folder-tally watchdog diagnostics. Lives in the deferred
   * `shell-tools` bundle rather than startup `app.js` because the watchdog only
   * fires after `PENDING_TALLY_DIAGNOSTIC_DELAY_MS` (seconds after first paint).
   *
   * @param {{ elapsedMs: number, episode: number }} context
   * @param {Record<string, any>} env
   */
  function collectPendingTallyDiagnostic(context, env) {
    const cells = Array.from(document.querySelectorAll("#tab-files .tally-pending"));
    const fieldCounts = { age: 0, count: 0, other: 0, size: 0 };
    /** @type {Map<string, Record<string, any>>} */
    const rowsByPath = new Map();
    let visibleCells = 0;
    let withoutPath = 0;
    for (let i = 0; i < cells.length; i += 1) {
      const cell = cells[i];
      if (cell.classList.contains("size")) {
        fieldCounts.size += 1;
      } else if (cell.classList.contains("count")) {
        fieldCounts.count += 1;
      } else if (cell.classList.contains("tally-pending-narrow")) {
        fieldCounts.age += 1;
      } else {
        fieldCounts.other += 1;
      }
      const row = /** @type {HTMLElement | null} */ (cell.closest(".tree-item"));
      const hidden = !!row?.classList.contains("tree-item-filter-hidden");
      if (!hidden) {
        visibleCells += 1;
      }
      if (!row?.dataset.path) {
        withoutPath += 1;
        continue;
      }
      const rowPath = row.dataset.path;
      if (!rowsByPath.has(rowPath)) {
        rowsByPath.set(rowPath, {
          path: rowPath,
          hidden,
          row_type: row.classList.contains("tree-folder")
            ? "dir"
            : row.classList.contains("tree-symlink")
              ? "symlink"
              : "file",
          dom: {
            tip_files: row.dataset.tipFiles ?? null,
            tip_mtime: row.dataset.tipMtime ?? null,
            tip_size: row.dataset.tipSize ?? null,
          },
        });
      }
    }
    const allPaths = Array.from(rowsByPath.keys());
    const sampledPaths = allPaths.slice(0, env.sampleLimit || 20);
    const cachedEntries = cachedTallyEntries(sampledPaths, env.lastTreeRender?.tree);
    const samples = sampledPaths.map((samplePath) => {
      const sample = /** @type {Record<string, any>} */ (rowsByPath.get(samplePath));
      sample.file_store = compactTallyEntry(env.fileStore?.get?.(samplePath));
      sample.cached_tree = cachedEntries.get(samplePath) || null;
      return sample;
    });
    return {
      diagnostic_id: env.diagnosticId,
      kind: "pending-folder-tallies",
      captured_at: new Date().toISOString(),
      elapsed_ms: context.elapsedMs,
      episode: context.episode,
      current_path: env.currentPath,
      source: env.source,
      filter: env.filter,
      pending: {
        cells: cells.length,
        visible_cells: visibleCells,
        paths: allPaths.length,
        without_path: withoutPath,
        fields: fieldCounts,
        sample: samples,
        sample_truncated: allPaths.length > samples.length,
      },
      cached_tree: {
        root_nodes: env.lastTreeRender?.tree?.length || 0,
        tally_cache_status: env.lastTreeRender?.tallyCacheStatus || null,
      },
      progress: env.progress,
      event_stream: env.eventStream,
      document_visibility: document.visibilityState || null,
    };
  }

  /**
   * Refresh grouped tree sections in place on live updates. Lives in the deferred
   * `shell-tools` bundle rather than startup `app.js` because live section refreshes
   * never run at first paint.
   *
   * @param {Array<Record<string, any>>} sections
   * @param {string} truncationHtml
   * @param {Record<string, any>} deps
   */
  function refreshGroupedSectionsInPlace(sections, truncationHtml, deps) {
    const panel = document.getElementById("tab-files");
    if (!panel) {
      return;
    }
    const scroller = document.getElementById("tree-content");
    const scrollTop = scroller ? scroller.scrollTop : 0;
    const focused = /** @type {HTMLElement | null} */ (document.activeElement);
    const focusedId = focused?.closest?.("#tab-files .tree-section") ? focused.dataset.treeId : "";
    const opened = deps.openedSectionFolders();
    deps.prepareForMutation();
    const mounted = new Map(
      Array.from(panel.querySelectorAll(":scope > .tree-section")).map((el) => [
        /** @type {HTMLElement} */ (el).dataset.treeGroup || "",
        /** @type {HTMLElement} */ (el),
      ]),
    );
    /** @type {HTMLElement | null} */
    let previous = null;
    for (const section of sections) {
      const graft = deps.graftOpenedFolders(
        section.tree,
        opened.get(section.key) || [],
        (/** @type {string} */ p) => deps.getSubtree(p, section.key),
      );
      let el = mounted.get(section.key);
      mounted.delete(section.key);
      if (el) {
        const heading = el.querySelector(":scope > .tree-section-heading");
        if (heading) {
          heading.innerHTML = deps.treeSectionHeadingHtml(section);
        }
        const tree = el.querySelector(':scope > [role="tree"]');
        const template = document.createElement("template");
        template.innerHTML = deps.treeSectionTreeHtml(section, graft.tree, new Set(graft.expanded));
        if (tree) {
          tree.replaceWith(template.content);
        } else {
          el.append(template.content);
        }
      } else {
        const added = document.createElement("template");
        added.innerHTML = deps.treeSectionHtml(section, graft.tree, new Set(graft.expanded));
        el = /** @type {HTMLElement} */ (added.content.firstElementChild);
        if (previous) {
          previous.after(el);
        } else {
          const lead = panel.querySelector(":scope > .tree-section");
          if (lead) {
            lead.before(el);
          } else {
            panel.append(el);
          }
        }
      }
      previous = el;
    }
    for (const gone of mounted.values()) {
      gone.remove();
    }
    panel.querySelector(":scope > .recent-empty")?.remove();
    if (sections.length === 0) {
      panel.insertAdjacentHTML(
        "beforeend",
        '<div class="recent-empty">No files match the filters.</div>',
      );
    }
    panel.querySelector(":scope > .tree-truncation-note")?.remove();
    if (truncationHtml) {
      panel.insertAdjacentHTML("afterbegin", truncationHtml);
    }
    if (scroller) {
      scroller.scrollTop = scrollTop;
    }
    if (focusedId) {
      /** @type {HTMLElement | null} */ (
        document.querySelector(
          `#tab-files [data-tree-id="${deps.escapePathForSelector(focusedId)}"]`,
        )
      )?.focus({ preventScroll: true });
    }
    deps.afterRefresh();
  }

  /** @type {Window & {
    __metabrowserCollectPendingTallyDiagnostic?: typeof collectPendingTallyDiagnostic;
    __metabrowserRefreshGroupedSections?: typeof refreshGroupedSectionsInPlace;
  }} */ (window).__metabrowserCollectPendingTallyDiagnostic = collectPendingTallyDiagnostic;
  /** @type {Window & {
    __metabrowserRefreshGroupedSections?: typeof refreshGroupedSectionsInPlace;
  }} */ (window).__metabrowserRefreshGroupedSections = refreshGroupedSectionsInPlace;

  window.MetabrowserPageLabels = Object.freeze({
    addressChanged,
    // The native cover can reject an early message. Recompute from this entry
    // when the host confirms its URL, even if the heading has not changed.
    replay() {
      published = "";
      publish();
    },
    prepareHistoryTransition,
    surfaceActivated,
  });
  publish();
})();
