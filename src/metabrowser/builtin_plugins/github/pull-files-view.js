// A pull request's changed files under its row in the Pulls tab: the paint. Browser only.
//
// Every decision is pull-files-tree.js's, which tests/dom/github-pull-files-tree-session.js runs
// from the command line; this builds the rows it describes, draws only those near the view,
// and hands back what a reader does to them.
//
// The group follows the Files tree's row contract (docs/design-system.md, "Container Rows"):
// one `.tree-children[role="group"]` after the pull request's run and last line, owned by its
// row as a folder's children are, whose chevron follows the lines on the row's last line, the
// toggle for the pointer (pulls-panel.js), folders that lead with the registry's chevron in
// the tree's icon slot and file rows with the change letter a patch's children carry in place
// of an icon, the tree's indent and row height, and the inline change
// stats: a file's own, and a folder's rolled up from every file under it, open or closed, as
// a Files folder keeps its size whichever way it is turned. Its rows are the shell's
// `.changed-file-row` class set (static/styles.css), the Diff summary's too, so the two trees
// of changed files draw one row. It takes none of `.tree-item`, `[data-tree-id]`, or the
// Files tree's keyboard, which the shell keeps for the Files tab: these rows are the
// plugin's, and their keys come from the Pulls tab's host.
//
// The rows are one flat list in the group, each with its level, place, and set size, as a
// tree drawn a window at a time is: a list at GitHub's cap is 3,346 rows, and only those in
// the view and FILE_ROWS_OVERSCAN more each way are in the document, positioned by their index.
// The row that holds the anchor is always drawn, so focus never leaves with a scroll.
//
// A path is GitHub's users' text. Its name is painted with textContent, it reaches an address
// only through the route's encoder, and no value from GitHub reaches a class, a style, or
// markup; the only markup parsed is the shell's own chevron.
//
// A list with rows is never covered by a spinner: while its refresh is asked for or runs, the
// group carries `.mb-refreshing-group`, and the folder and file names, which are the rows'
// primary ink, breathe together (docs/design-system.md, "Refreshing Content"). The rows stay
// usable, so nothing marks them busy; the live region says what changed. The spinner is only
// for a list with no rows yet.

import { createFileTreeController } from "./pull-files-tree.js";
import { alignRefreshing, h, isPlainClick } from "./pull-page.js";

const LISTING_FILES = "Listing changed files…";

// Rows drawn past the view each way. Chrome 152, 2026-11-03, with a 700px nav pane:
// 67 DOM rows at the top and 111 mid-list, including the anchored row, for 1,503 real
// rows and 4,539 stress rows. Across 120 key steps, median work was 0.6 ms at both
// sizes and the maxima 4.1 and 1.4 ms. These measure navigation paint, not diff loading.
export const FILE_ROWS_OVERSCAN = 40;

/**
 * @typedef {import("./pull-files-tree.js").TreeRow} TreeRow
 * @typedef {import("./pull-files-tree.js").FileTreeModel} FileTreeModel
 * @typedef {import("./pull-files-tree.js").FilePage} FilePage
 */

/**
 * @typedef {{
 *   element: HTMLElement,
 *   at: number,
 *   content: string,
 *   folder: boolean,
 * }} DrawnRow
 */

/**
 * Mount one pull request's tree. It is attached under the row by `attach`, and survives the
 * row being built again: the list keys its rows by what they show.
 *
 * @param {{
 *   number: number,
 *   autoExpandFiles: number,
 *   current: string | null,
 *   shown: boolean,
 *   scrollRoot: HTMLElement | null,
 *   chevron: () => Node | null,
 *   changeLineNodes: MetabrowserPublicSdk["changeLineNodes"],
 *   href: (path: string) => string | null,
 *   requests?: import("./operational-requests.js").OperationalRequests,
 *   request: import("./pull-files-tree.js").FileTreeDependencies["request"],
 *   decorateExternalLink: MetabrowserPublicSdk["decorateExternalLink"],
 *   page: () => FilePage | null,
 *   open: (route: {file: string, replace: boolean, jumped: boolean}) => void,
 *   leave: () => void,
 *   focusedIn: () => void,
 *   held?: (hold: "opening", heldMs: number, outcome: string) => void,
 *   tree: MetabrowserChangedFilesTree | (() => PromiseLike<MetabrowserChangedFilesTree>),
 *   formatCount: (count: number) => string,
 *   id?: string,
 *   list?: import("./pull-files-tree.js").FileListSource,
 * }} host *number* is the tree's key and its pull request; *list* reads another list in its
 *   place, a stack's under its Stack Overview row, which names its group by *id*.
 */
export function mountFileTree(host) {
  const id = host.id ?? `github-pull-files-${host.number}`;
  const group = h("div", {
    class: "tree-children tree-children-collapsed github-pull-files",
    role: "group",
    id,
  });
  const listening = new AbortController();
  const { signal } = listening;
  const missing =
    typeof window.metabrowser?.createLoadingProgress === "function"
      ? window.metabrowser.createLoadingProgress("missing", LISTING_FILES)
      : h("span", { class: "mb-delayed-loading", role: "status", "aria-label": LISTING_FILES }, [
          h("span", { class: "recent-loading", "aria-hidden": "true" }),
        ]);
  const spinner = h("span", { class: "mb-delayed-loading", "aria-hidden": "true" }, [
    h("span", { class: "spinner spinner-sm" }),
  ]);
  const lineText = h("span");
  const line = h("p", { class: "github-pull-files-line" }, [missing, spinner, lineText]);
  const notice = h("div", { class: "github-pull-files-notice-host" });
  const list = h("div", { class: "github-pull-files-rows" });
  const live = h("span", { class: "sr-only", "aria-live": "polite" });
  group.replaceChildren(line, notice, list, live);

  /** The item the tree hangs from: the pull request's row (pulls-panel.js). */
  /** @type {HTMLElement | null} */
  let owner = null;
  /** The tree's toggle for the pointer: the pull request's lines and the chevron after them. */
  /** @type {HTMLElement | null} */
  let toggle = null;
  /** @type {FileTreeModel | null} */
  let model = null;
  /** @type {Map<string, DrawnRow>} */
  const drawn = new Map();
  /** @type {Map<string, number>} */
  let index = new Map();
  // Anchor settlement can remove an offscreen focused row before replacement paint.
  /** @type {HTMLElement | null} */
  let removedFocus = null;
  /** @type {HTMLElement | null} */
  let retryButton = null;
  let rowHeight = 0;
  let disposed = false;

  /** The row height the stylesheet gives every row, read once it is in the document. */
  function heightOfRow() {
    if (rowHeight <= 0) {
      const token = Number.parseFloat(getComputedStyle(list).getPropertyValue("--ui-row-height"));
      rowHeight = Number.isFinite(token) && token > 0 ? token : 0;
    }
    return rowHeight;
  }

  /**
   * Whether the tree is open, said where the Files tree says a folder's: `aria-expanded` on
   * the row that owns it, and `.expanded` and `.collapsed` on its toggle, which turn the
   * chevron. The toggle is hidden from assistive technology, so the row alone says the state
   * (mb-1z7j).
   *
   * @param {boolean} expanded
   */
  function showState(expanded) {
    owner?.setAttribute("aria-expanded", String(expanded));
    if (toggle !== null) {
      toggle.classList.toggle("expanded", expanded);
      toggle.classList.toggle("collapsed", !expanded);
    }
  }

  /** The level of the pull request's row the tree hangs from. */
  function ownerLevel() {
    const level = Number(owner?.getAttribute("aria-level"));
    return Number.isInteger(level) && level > 0 ? level : 1;
  }

  /** @param {TreeRow} row */
  function contentOf(row) {
    return row.kind === "folder"
      ? JSON.stringify([row.name, row.additions, row.deletions])
      : JSON.stringify([
          row.name,
          row.badge,
          row.status,
          row.additions,
          row.deletions,
          row.previousName,
        ]);
  }

  /**
   * A row's `+A −D`, its own or a folder's rolled up, or nothing for a row that knows no
   * counts.
   *
   * @param {TreeRow} row
   * @returns {Node[]}
   */
  function statsOf(row) {
    const stats = controller.tree()?.changeStats(row, host.formatCount) ?? null;
    return stats === null
      ? []
      : [
          h(
            "span",
            { class: "changed-file-stats github-pull-file-stats", "aria-hidden": "true" },
            host.changeLineNodes(stats),
          ),
        ];
  }

  /**
   * A row's parts, which are only text and the shell's chevron.
   *
   * @param {TreeRow} row
   * @returns {Node[]}
   */
  function partsOf(row) {
    const name = h(
      "span",
      { class: "changed-file-name github-pull-file-name mb-refreshing-text" },
      [row.name],
    );
    if (row.kind === "folder") {
      return [
        h("span", { class: "changed-file-toggle", "aria-hidden": "true" }, [host.chevron()]),
        name,
        ...statsOf(row),
      ];
    }
    const badge = h(
      "span",
      {
        class: "tree-container-badge file-change-status",
        "data-file-status": row.status,
        "aria-hidden": "true",
      },
      [row.badge],
    );
    return [badge, name, ...statsOf(row)];
  }

  /**
   * What a row is called, for a screen reader, as every tree of changed files names its
   * rows (`rowLabel`): set wherever the row is placed, so a row whose files or counts a
   * later page changes is named as it now is.
   *
   * @param {TreeRow} row
   */
  function labelOf(row) {
    return controller.tree()?.rowLabel(row, host.formatCount) ?? row.name;
  }

  /**
   * The parts of a row that change while it is drawn: its place, its state, its marks.
   *
   * @param {HTMLElement} element
   * @param {TreeRow} row
   * @param {number} at
   */
  function place(element, row, at) {
    element.style.top = `${at * heightOfRow()}px`;
    element.style.setProperty("--github-pull-file-depth", String(row.depth + 1));
    element.setAttribute("tabindex", row.id === controller.anchor() ? "0" : "-1");
    // A level under the pull request's row, as a folder's children are, which is itself a
    // level under a stack's row while the list is grouped by stack (pulls-panel.js).
    element.setAttribute("aria-level", String(row.depth + 1 + ownerLevel()));
    element.setAttribute("aria-posinset", String(row.position));
    element.setAttribute("aria-setsize", String(row.setSize));
    element.setAttribute("aria-label", labelOf(row));
    if (row.kind === "folder") {
      // The tooltip says what the folder's sums leave out, the counts alone, as its
      // accessible name does, and nothing when they leave nothing out: its name is on the row
      // already (docs/design-system.md, "Tooltips Add Information").
      const missing = controller.tree()?.missingCounts(row, host.formatCount) ?? "";
      if (missing === "") {
        delete element.dataset.tipText;
      } else {
        element.dataset.tipText = missing;
      }
      element.classList.toggle("expanded", row.expanded);
      element.classList.toggle("collapsed", !row.expanded);
      element.setAttribute("aria-expanded", String(row.expanded));
    } else {
      const current = row.id === controller.current();
      element.classList.toggle("selected", current);
      element.setAttribute("aria-selected", String(current));
      const muted = controller.isMuted(row.id);
      element.classList.toggle("github-pull-file-muted", muted);
      const tip = muted ? `${row.display}: not in this comparison` : row.display;
      element.dataset.tipText =
        row.previousName === null ? tip : `${tip}, from ${row.previousName}`;
    }
  }

  /**
   * @param {TreeRow} row
   * @param {number} at
   * @returns {DrawnRow}
   */
  function build(row, at) {
    const href = row.kind === "file" ? host.href(row.path) : null;
    const element = /** @type {HTMLElement} */ (
      h(
        row.kind === "file" && href !== null ? "a" : "div",
        {
          class:
            row.kind === "folder"
              ? "changed-file-row github-pull-folder-row disclosure-toggle"
              : "changed-file-row github-pull-file-row",
          role: "treeitem",
          tabindex: "-1",
          ...(href === null ? {} : { href }),
        },
        partsOf(row),
      )
    );
    element.dataset.id = row.id;
    place(element, row, at);
    return { element, at, content: contentOf(row), folder: row.kind === "folder" };
  }

  /**
   * Draw the rows near the view, and the anchor's, in their order; leave the rest out.
   * A drawn row keeps its element, so focus on it stays.
   */
  /**
   * Paint the visible row window. When *previousIds* is provided (a live update to a tree
   * that already had rows drawn), newly arrived and stat-changed visible rows flash with
   * the shared `highlightChange` treatment. When *scrollAnchorId* names a surviving row
   * inside this tree, keep it mounted during the pass so `preserveScrollAnchor` can measure
   * its new position even across >`FILE_ROWS_OVERSCAN` insertions above it.
   *
   * @param {ReadonlySet<string> | null} [previousIds]
   * @param {string | null} [scrollAnchorId]
   */
  function paintWindow(previousIds = null, scrollAnchorId = null) {
    if (disposed || model === null || owner === null) {
      return;
    }
    const rows = model.rows;
    // A closed tree keeps what it drew, so it opens again as it was.
    if (!model.expanded || model.opening) {
      return;
    }
    const height = host.scrollRoot === null ? 0 : heightOfRow();
    list.style.height = `${rows.length * height}px`;
    if (rows.length === 0 || height <= 0 || host.scrollRoot === null) {
      for (const entry of drawn.values()) {
        entry.element.remove();
      }
      drawn.clear();
      return;
    }
    const shared = controller.tree();
    if (shared === null) {
      return;
    }
    const view = host.scrollRoot.getBoundingClientRect();
    const top = list.getBoundingClientRect().top;
    const { start, end } = shared.windowRange({
      count: rows.length,
      rowHeight: height,
      viewTop: view.top,
      viewBottom: view.bottom,
      listTop: top,
      overscan: FILE_ROWS_OVERSCAN,
    });
    const anchorAt = (() => {
      const anchor = controller.anchor();
      return anchor === null ? undefined : index.get(anchor);
    })();
    const scrollAnchorAt = scrollAnchorId === null ? undefined : index.get(scrollAnchorId);
    /** @type {number[]} */
    const extras = [];
    if (anchorAt !== undefined && (anchorAt < start || anchorAt >= end)) {
      extras.push(anchorAt);
    }
    if (
      scrollAnchorAt !== undefined &&
      scrollAnchorAt !== anchorAt &&
      (scrollAnchorAt < start || scrollAnchorAt >= end)
    ) {
      extras.push(scrollAnchorAt);
    }
    extras.sort((a, b) => a - b);
    /** @type {number[]} */
    const wanted = [];
    for (const at of extras) {
      if (at < start) {
        wanted.push(at);
      }
    }
    for (let at = start; at < end; at += 1) {
      wanted.push(at);
    }
    for (const at of extras) {
      if (at >= end) {
        wanted.push(at);
      }
    }
    const keep = new Set(wanted.map((at) => rows[at].id));
    for (const [rowId, entry] of drawn) {
      if (!keep.has(rowId)) {
        entry.element.remove();
        drawn.delete(rowId);
      }
    }
    // What is drawn is in the rows' order, which a change of rows keeps: a new row goes before
    // the first drawn one after it, and none that is drawn moves.
    let cursor = /** @type {HTMLElement | null} */ (list.firstElementChild);
    let built = 0;
    for (const at of wanted) {
      const row = rows[at];
      let entry = drawn.get(row.id);
      if (entry !== undefined && entry.folder !== (row.kind === "folder")) {
        entry.element.remove();
        drawn.delete(row.id);
        entry = undefined;
      }
      if (entry === undefined) {
        entry = build(row, at);
        drawn.set(row.id, entry);
        list.insertBefore(entry.element, cursor);
        if (previousIds !== null && !previousIds.has(row.id)) {
          window.metabrowser?.highlightChange?.(entry.element, { signal });
        }
        built += 1;
        continue;
      }
      const content = contentOf(row);
      if (entry.content !== content) {
        entry.element.replaceChildren(...partsOf(row));
        entry.content = content;
        if (previousIds !== null) {
          window.metabrowser?.highlightChange?.(entry.element, { signal });
        }
        built += 1;
      }
      entry.at = at;
      place(entry.element, row, at);
      if (entry.element === cursor) {
        cursor = /** @type {HTMLElement | null} */ (cursor.nextElementSibling);
      }
    }
    // A name drawn into a refreshing list joins the others' breath rather than starting its own.
    if (built > 0 && model.refreshing) {
      alignRefreshing(list);
    }
  }

  /**
   * First visible surviving navigational row in the scroll container, used to keep the
   * reader's viewport anchored when this tree (or its chrome) grows or shrinks above or
   * around their scroll position. Rows inside this tree that are deleted or renamed in
   * *next* are skipped so anchoring falls back cleanly to the next surviving visible row.
   *
   * @param {FileTreeModel} next
   * @returns {{element: HTMLElement, rowId: string | null} | null}
   */
  function visibleScrollAnchor(next) {
    const scroller = host.scrollRoot;
    if (
      scroller === null ||
      typeof scroller.querySelectorAll !== "function" ||
      typeof scroller.getBoundingClientRect !== "function"
    ) {
      return null;
    }
    const top = scroller.getBoundingClientRect().top;
    const treeOpen = next.expanded && !next.opening;
    for (const node of scroller.querySelectorAll(
      ".github-pulls-row, .github-pull-file-row, .github-pull-folder-row",
    )) {
      if (!(node instanceof HTMLElement) || typeof node.getBoundingClientRect !== "function") {
        continue;
      }
      const rect = node.getBoundingClientRect();
      if (!(rect.bottom > rect.top && rect.bottom > top)) {
        continue;
      }
      if (typeof list.contains === "function" && list.contains(node)) {
        const id = node.dataset.id;
        if (!treeOpen || id === undefined || !index.has(id)) {
          continue;
        }
        return { element: node, rowId: id };
      }
      return { element: node, rowId: null };
    }
    return null;
  }

  /** @param {FileTreeModel} next */
  function paint(next) {
    const focusedRetry = retryButton !== null && retryButton === document.activeElement;
    const focused =
      removedFocus ??
      (focusedRetry ? retryButton : null) ??
      [...drawn.values()].find((entry) => entry.element === document.activeElement)?.element ??
      null;
    removedFocus = null;
    const previousModel = model;
    const changedRows = previousModel === null || previousModel.rowsVersion !== next.rowsVersion;
    const changedList = previousModel !== null && previousModel.listVersion !== next.listVersion;
    const previousIds =
      changedList && previousModel.rows.length > 0
        ? new Set(previousModel.rows.map((row) => row.id))
        : null;
    model = next;
    if (changedRows) {
      index = new Map(next.rows.map((row, at) => [row.id, at]));
    }
    /** @type {string | null} */
    let scrollAnchorId = null;
    const applyPaint = () => {
      // An opening tree stays closed for its first read, so it opens once, at its height.
      group.classList.toggle("tree-children-collapsed", !next.expanded || next.opening);
      group.setAttribute("aria-label", next.label);
      showState(next.expanded);
      const showMissing = next.loading && next.line === null;
      const showLineCount = next.line !== null;
      missing.hidden = !showMissing;
      lineText.textContent = showLineCount ? next.line : "";
      lineText.hidden = !showLineCount;
      spinner.hidden = !(next.loading && showLineCount);
      line.hidden = !showMissing && !showLineCount;
      // The names breathe as paint; the rows stay fully usable, so the group is not marked busy.
      group.classList.toggle("mb-refreshing-group", next.refreshing);
      retryButton = null;
      if (next.notice === null) {
        notice.replaceChildren();
      } else {
        const isError = next.notice.severity === "error";
        const box = h(
          "div",
          {
            class: "notice github-pull-files-notice",
            ...(isError ? { role: "alert" } : {}),
            ...(next.notice.severity === null ? {} : { "data-severity": next.notice.severity }),
          },
          [h("span", {}, [next.notice.text])],
        );
        if (next.notice.help != null) {
          box.append(
            host.decorateExternalLink(
              h(
                "a",
                { href: "https://cli.github.com/", target: "_blank", rel: "noopener noreferrer" },
                [next.notice.help === "install" ? "Install GitHub CLI" : "Update GitHub CLI"],
              ),
            ),
          );
        }
        if (next.notice.action !== null) {
          const press = h("button", { type: "button", class: "btn" }, ["Retry"]);
          retryButton = press;
          press.addEventListener("click", () => void controller.retry());
          box.append(press);
        }
        notice.replaceChildren(box);
      }
      // Error notices announce assertively; exclude them from the polite live span.
      const politeLive =
        next.notice?.severity === "error" ? "" : next.live || (next.loading ? LISTING_FILES : "");
      if (live.textContent !== politeLive) {
        live.textContent = politeLive;
      }
      paintWindow(previousIds, scrollAnchorId);
    };
    const scroller = host.scrollRoot;
    const scrollTopBefore = scroller?.scrollTop ?? 0;
    if (previousModel !== null && typeof window.metabrowser?.preserveScrollAnchor === "function") {
      window.metabrowser.preserveScrollAnchor(
        scroller,
        () => {
          const found = visibleScrollAnchor(next);
          scrollAnchorId = found?.rowId ?? null;
          return found?.element ?? null;
        },
        applyPaint,
      );
      if (scroller !== null && scroller.scrollTop !== scrollTopBefore) {
        paintWindow(previousIds);
      }
    } else {
      applyPaint();
    }
    // Transfer only focus this replacement removed; an unrelated control keeps its focus.
    // The settled anchor is drawn even when it was outside the previous row window.
    if (focused !== null && !focused.isConnected && document.activeElement === document.body) {
      const anchor = controller.anchor();
      const arriving =
        (focusedRetry ? retryButton : null) ?? (anchor === null ? null : drawnElement(anchor));
      if (arriving === null) {
        host.leave();
      } else {
        arriving.focus({ preventScroll: true });
        arriving.scrollIntoView({ block: "nearest" });
      }
    }
  }

  /** @param {string} rowId */
  const drawnElement = (rowId) => drawn.get(rowId)?.element ?? null;

  const controller = createFileTreeController(
    {
      request: host.request,
      requests: host.requests,
      schedule: (callback, delayMs) => window.setTimeout(callback, delayMs),
      cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
      now: () => Date.now(),
      isVisible: () => document.visibilityState === "visible",
      formatCount: host.formatCount,
      render: paint,
      markAnchor(previous, next, focus) {
        const leaving = previous === null ? null : drawnElement(previous);
        leaving?.setAttribute("tabindex", "-1");
        if (next === null) {
          return;
        }
        const wasFocused = leaving !== null && leaving === document.activeElement;
        paintWindow();
        if (!focus && wasFocused && leaving !== null && !leaving.isConnected) {
          removedFocus = leaving;
        }
        const arriving = drawnElement(next);
        arriving?.setAttribute("tabindex", "0");
        if (arriving !== null && focus) {
          arriving.focus({ preventScroll: true });
          arriving.scrollIntoView({ block: "nearest" });
        }
      },
      markCurrent(previous, next) {
        for (const rowId of [previous, next]) {
          const at = rowId === null ? undefined : index.get(rowId);
          const element = rowId === null ? null : drawnElement(rowId);
          if (element !== null && at !== undefined && model !== null) {
            place(element, model.rows[at], at);
          }
        }
      },
      markMuted(rowId) {
        const at = index.get(rowId);
        const element = drawnElement(rowId);
        if (element !== null && at !== undefined && model !== null) {
          place(element, model.rows[at], at);
        }
      },
      page: host.page,
      open: host.open,
      routable: (path) => host.href(path) !== null,
      leave: host.leave,
      ...(host.held === undefined ? {} : { held: host.held }),
      tree: host.tree,
    },
    {
      number: host.number,
      autoExpandFiles: host.autoExpandFiles,
      current: host.current,
      shown: host.shown,
      ...(host.list === undefined ? {} : { list: host.list }),
    },
  );

  /** @param {EventTarget | null} target */
  const rowOf = (target) =>
    target instanceof Element
      ? /** @type {HTMLElement | null} */ (
          target.closest(".github-pull-file-row, .github-pull-folder-row")
        )
      : null;
  list.addEventListener(
    "click",
    (event) => {
      const row = rowOf(event.target);
      if (row === null || row.dataset.id === undefined) {
        return;
      }
      // A file's new tab and copied address are the browser's own.
      if (row.tagName === "A" && !isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      controller.activate(row.dataset.id);
    },
    { signal },
  );
  list.addEventListener(
    "focusin",
    (event) => {
      const row = rowOf(event.target);
      if (row !== null && row.dataset.id !== undefined) {
        controller.focused(row.dataset.id);
        host.focusedIn();
      }
    },
    { signal },
  );
  /** @type {number | null} */
  let frame = null;
  const onScroll = () => {
    if (frame === null) {
      frame = window.requestAnimationFrame(() => {
        frame = null;
        paintWindow();
      });
    }
  };
  host.scrollRoot?.addEventListener("scroll", onScroll, { passive: true, signal });
  const sized = typeof ResizeObserver === "function" ? new ResizeObserver(onScroll) : null;
  if (host.scrollRoot !== null) {
    sized?.observe(host.scrollRoot);
  }

  return Object.freeze({
    group,
    controller,
    /**
     * Hang the tree under a pull request's row, the item that owns it, as a folder owns its
     * children, after the item's run and last line; *line*, the toggle on the last line, its
     * lines and the chevron after them, carries the toggle's state (pulls-panel.js,
     * `buildRow`). A repaint of the list may build all three again.
     *
     * @param {HTMLElement} item
     * @param {HTMLElement} row
     * @param {HTMLElement} line
     */
    attach(item, row, line) {
      owner = row;
      toggle = line;
      row.setAttribute("aria-owns", id);
      if (model !== null) {
        showState(model.expanded);
      }
      if (group.parentNode !== item) {
        item.append(group);
      }
    },
    /** Release offscreen DOM while retaining logical folders, selection and cached rows. */
    detach() {
      controller.setShown(false);
      owner?.removeAttribute("aria-owns");
      owner = null;
      toggle = null;
      for (const entry of drawn.values()) {
        entry.element.remove();
      }
      drawn.clear();
      group.remove();
    },
    /** The list around it moved: draw what is in view now. */
    repaint: paintWindow,
    dispose() {
      disposed = true;
      listening.abort();
      sized?.disconnect();
      if (frame !== null) {
        window.cancelAnimationFrame(frame);
      }
      controller.dispose();
      drawn.clear();
      owner?.removeAttribute("aria-owns");
      group.remove();
    },
  });
}
