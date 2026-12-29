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
   * Each mounted heading must match the current address. A connected, inert stage and
   * the retained page it replaces can coexist while a read is in flight. Direct pane
   * selectors exclude the stage, and identity matching excludes the retained page.
   */
  function describe() {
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
      const header = preview?.querySelector(fileHeader);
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
      const heading = preview?.querySelector(pullHeader);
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
        committed: !!preview?.querySelector(
          ":scope > .pull-request-list-host > .github-pulls-page",
        ),
      };
    }

    const issueRoutes = window.MetabrowserIssueRoute;
    const issue = issueRoutes?.parseIssue(pathname);
    if (issue) {
      const heading = preview?.querySelector(issueHeader);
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
        committed: !!preview?.querySelector(":scope > .issue-list-host"),
      };
    }

    const commit = routes.parseCommit(pathname);
    if (commit) {
      const stage = preview?.querySelector(commitStage);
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

  /** @param {"back" | "forward"} direction */
  function animateHistoryArrival(direction) {
    cancelHistoryAnimations();
    if (!preview || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) {
      return;
    }
    const rtl = window.getComputedStyle?.(preview)?.direction === "rtl";
    const sign = (direction === "back" ? -1 : 1) * (rtl ? -1 : 1);
    const offset = sign * HISTORY_TRANSITION_OFFSET_PX;
    const targets = Array.from(preview.children ?? []).filter(
      (child) =>
        child instanceof Element &&
        !child.classList.contains("preview-file-stage") &&
        !child.classList.contains("loading") &&
        !(/** @type {HTMLElement} */ (child).inert),
    );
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
    if (
      pendingHistoryTransition?.popstateSeen &&
      changes.some(
        (change) =>
          change.target === preview &&
          change.type === "childList" &&
          Array.from(change.addedNodes ?? []).some(
            (node) =>
              node instanceof Element &&
              !node.classList.contains("preview-file-stage") &&
              !node.classList.contains("loading") &&
              !(/** @type {HTMLElement} */ (node).inert),
          ),
      )
    ) {
      const transition = pendingHistoryTransition;
      pendingHistoryTransition = null;
      if (Date.now() <= transition.expiresAt && transition.popstateHref === window.location.href) {
        animateHistoryArrival(transition.direction);
      }
    }
    if (
      changes.some(({ target }) => {
        const node = target instanceof Element ? target : target.parentElement;
        return (
          node === preview ||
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
    attributeFilter: ["data-state", "data-page-icon", "data-preview-owner"],
  });

  window.addEventListener("popstate", restore);
  window.addEventListener("pageshow", restore);
  window.addEventListener("hashchange", handleHashChange);
  window.addEventListener("metabrowser:navigation-fragment", addressChanged);
  window.MetabrowserPageLabels = Object.freeze({ addressChanged, prepareHistoryTransition });
  publish();
})();
