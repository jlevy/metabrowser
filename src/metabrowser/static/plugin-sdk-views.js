// View-phase code: what a view's renderer calls, and the first tree does not.
//
// plugin-sdk.js is a startup script, so every byte of it is fetched before the first
// tree paints. Two things are here instead, in one file because nothing uses either
// without the other: a Source view's line gutter and `#L` anchors
// (`window.MetabrowserSourceLineAnchors`), and the SDK helpers that build a view's
// markup -- the Source surface, ref chips and their action menus, the copy
// wrapper, age labels and the partial-content notice -- with
// the syntax service, since nothing asks for a token until a view shows code.
//
// It is the `sdk-views` on-demand bundle. `loadViewComposition` fetches it beside the
// view compositor, and plugin-sdk.js (`loadPluginsForKind`) fetches it before it
// evaluates any plugin's code on a path that has no compositor, such as the commit
// page's or the pull-request page's. So every helper is on `window.metabrowser`
// wherever a plugin's code can run: while its module evaluates, in any hook, in any
// handler. A plugin sees the same SDK it always did.
//
// That wait is on the plugin's code, not on its transfer: the loader starts the
// plugin's stylesheets and preloads its module beside this file, so a plugin loaded
// without the compositor takes no round trip more than when these helpers were part of
// a startup script. When this file cannot be fetched the load is refused, no plugin's
// code has run, and the caller says so; a plugin whose own assets fail is logged and
// skipped, as it always was.
//
// Measured 2026-10-01 in Chrome 152: the helpers were 5,632 of plugin-sdk.js's 22,308
// compressed bytes as a startup script, and the gutter's module 7,692 more as a
// startup script of its own. As two bundles they were two requests beside the
// compositor's, on a pool of six connections the tree and the prefetched syntax
// library also use, and a plugin loaded without the compositor got one of them and
// not the other. See explorations/performance-loop/experiments/exp-037.

// ── Line numbers and line anchors ─────────────────────────────────────────────
//
// A source view shows a gutter of line numbers beside its code. A `/view/` address
// whose fragment is `#L10`, `#L10-L20`, or `#L10C5-L20C8` highlights those lines, and
// scrolls the first one into view once the file is open and whenever the fragment
// changes. Clicking a line number anchors that line, and shift-clicking extends the
// anchor to a range; either replaces the address through the navigation controller,
// so the address bar, and a copy of it, carries the anchor. Columns are kept in the
// address but highlight whole lines. An address that anchors lines, or carries
// GitHub's `plain=1`, opens a file in its Source view (`preferredView`).
//
// The gutter is also a keyboard control, a vertical slider over the lines: Tab
// reaches it, the arrow keys, Page Up, Page Down, Home, and End move the anchor, and
// Shift with any of them extends it to a range. Its value is the anchored range in
// words, which a screen reader announces as the anchor moves; an anchor set any other
// way is announced by a visually hidden status line.
//
// The fragment is the only state: `describe` turns it and what the view has loaded
// into what to highlight and what to say, and `nextFragment` and `keyStep` turn a
// click or a key into the next fragment. None touches the DOM. A view may show its
// text in several code blocks under one gutter, such as a Markdown file's front
// matter and its body; each block's highlight is offset by the lines above it.
// CSS paints the highlight from the anchored
// lines and the measured height of one line, which is the gutter's height over its
// line count: rendered line boxes are rounded, so a position computed in `lh` units
// drifts off its line far down a large file. A large file shows only its first part
// until Load more; a line past that part is reported as not loaded rather than guessed
// at, and becomes the anchor, scrolled to, once Load more reaches it. A view mounted
// when its tab is first shown scrolls to the anchor at once; a view the shell renders
// into its inert stage waits for the fragment event the shell delivers once the view
// is in the pane.
//
// tests/dom/source-line-anchors-session.js runs these functions, and the DOM glue
// against a small fake document, from the command line.

((global) => {
  /**
   * Whether *el* sits inside a surface host currently retained off-document by
   * `MetabrowserSurfaceStore` (Tier 2 detachment), so `!el.isConnected` must not
   * trigger pruner teardown. Works on detached subtrees and minimal DOM stubs.
   *
   * @param {Element | Node | null | undefined} el
   * @returns {boolean}
   */
  function isRetainedDetached(el) {
    if (!el) {
      return false;
    }
    if (typeof global.MetabrowserSurfaceStore?.isRetainedDetached === "function") {
      return global.MetabrowserSurfaceStore.isRetainedDetached(/** @type {Element} */ (el));
    }
    const element = /** @type {HTMLElement} */ (el);
    if (typeof element.closest === "function") {
      try {
        if (element.closest('[data-surface-disposed="true"]') !== null) {
          return false;
        }
        if (element.closest('[data-surface-retained="true"]') !== null) {
          return true;
        }
      } catch {
        // Minimal DOM stubs may not support attribute selectors in closest().
      }
    }
    /** @type {Node | null} */
    let cur = el;
    while (cur) {
      const node = /** @type {HTMLElement} */ (cur);
      if (
        node.dataset?.surfaceDisposed === "true" ||
        node.getAttribute?.("data-surface-disposed") === "true"
      ) {
        return false;
      }
      if (
        node.dataset?.surfaceRetained === "true" ||
        node.getAttribute?.("data-surface-retained") === "true"
      ) {
        return true;
      }
      cur = node.parentElement ?? node.parentNode ?? null;
    }
    return false;
  }

  (() => {
    // The same grammar as the GitHub reducer's `_LINE_ANCHOR` in
    // builtin_plugins/github/urls.py: lines and columns from 1, at most nine digits.
    const ANCHOR =
      /^L([1-9][0-9]{0,8})(?:C([1-9][0-9]{0,8}))?(?:-L([1-9][0-9]{0,8})(?:C([1-9][0-9]{0,8}))?)?$/;

    /**
     * @typedef {Readonly<{start: number, end: number}>} LineRange
     * @typedef {Readonly<{lines: number, truncated: boolean}>} LoadedText
     * @typedef {Readonly<{
     *   status: "none" | "shown" | "partial" | "not-loaded" | "past-end",
     *   start: number,
     *   end: number,
     *   message: string,
     * }>} AnchorState
     * @typedef {Readonly<{path: string, query?: string, fragment?: string}>} Target
     * @typedef {Readonly<{
     *   current(): Target | null,
     *   open(target: Target, options: {replace: boolean}): Promise<void>,
     * }>} Navigation
     * @typedef {{
     *   pre: HTMLElement,
     *   gutter: HTMLElement,
     *   notice: HTMLElement | null,
     *   status: HTMLElement,
     *   statusText: string,
     *   statusLive: boolean,
     *   target: HTMLElement | null,
     *   path: string,
     *   loaded: LoadedText,
     *   navigation: Navigation | null,
     *   applied: string,
     *   chosen: string,
     *   focus: number,
     *   state: AnchorState,
     *   observer: ResizeObserver | null,
     * }} View
     */

    /**
     * The lines a fragment anchors, in order, or null for any other fragment.
     *
     * @param {string | null | undefined} fragment
     * @returns {LineRange | null}
     */
    function parse(fragment) {
      const match = ANCHOR.exec(typeof fragment === "string" ? fragment : "");
      if (!match) {
        return null;
      }
      const first = Number(match[1]);
      const last = match[3] ? Number(match[3]) : first;
      return Object.freeze({ start: Math.min(first, last), end: Math.max(first, last) });
    }

    /**
     * Lines in a text as a source view shows them: a final newline ends the last line
     * rather than starting another, and a partial last line still counts.
     *
     * @param {string} text
     */
    function countLines(text) {
      if (!text) {
        return 0;
      }
      let lines = 0;
      let index = text.indexOf("\n");
      while (index !== -1) {
        lines += 1;
        index = text.indexOf("\n", index + 1);
      }
      return text.endsWith("\n") ? lines : lines + 1;
    }

    /**
     * A source view's text with every line ending as LF: CRLF and a lone CR each become
     * one LF. It is what countLines counts and what a copy takes. A view's first render
     * and each part Load more appends go through this one function, so the text reads
     * the same however it was loaded.
     *
     * A file is loaded in parts cut at byte offsets, which can fall between a CR and its
     * LF. `afterCarriageReturn` says the text loaded before this one ended with a CR,
     * which was shown as a line ending already; an LF that starts this text is the rest
     * of that ending and adds no line. So the parts of a text, each normalized with the
     * flag for the part before it, join to the whole text normalized.
     *
     * @param {string} text
     * @param {boolean} [afterCarriageReturn]
     */
    function normalizeLineEndings(text, afterCarriageReturn = false) {
      const rest = afterCarriageReturn && text.startsWith("\n") ? text.slice(1) : text;
      return rest.includes("\r") ? rest.replace(/\r\n?/g, "\n") : rest;
    }

    /**
     * The gutter's numbers for lines `from + 1` through `lines`, each on its own line.
     * After line `from`, the text starts with the newline that ends that line.
     *
     * @param {number} lines
     * @param {number} [from]
     */
    function gutterText(lines, from = 0) {
      const numbers = new Array(Math.max(0, lines - from));
      for (let index = 0; index < numbers.length; index++) {
        numbers[index] = from + index + 1;
      }
      return (from > 0 && numbers.length > 0 ? "\n" : "") + numbers.join("\n");
    }

    /** @param {number} value */
    function grouped(value) {
      return value.toLocaleString("en-US");
    }

    /**
     * What a fragment highlights in a view that has loaded some lines of its file.
     *
     * @param {string | null | undefined} fragment
     * @param {LoadedText} loaded
     * @returns {AnchorState}
     */
    function describe(fragment, loaded) {
      const range = parse(fragment);
      if (!range) {
        return Object.freeze({ status: "none", start: 0, end: 0, message: "" });
      }
      const { start, end } = range;
      const lines = Math.max(0, loaded.lines);
      const single = start === end;
      const asked = single ? `Line ${grouped(start)}` : `Lines ${grouped(start)}–${grouped(end)}`;
      const loadedPart = lines === 1 ? "line 1" : `lines 1–${grouped(lines)}`;
      if (start > lines && loaded.truncated) {
        const message =
          `${asked} ${single ? "is" : "are"} past the part of this file loaded so far ` +
          `(${loadedPart}). Load more to reach ${single ? "it" : "them"}.`;
        return Object.freeze({ status: "not-loaded", start, end, message });
      }
      if (start > lines) {
        const fileLines = lines === 1 ? "1 line" : `${grouped(lines)} lines`;
        const message = `${asked} ${single ? "is" : "are"} past the end of this file, which has ${fileLines}.`;
        return Object.freeze({ status: "past-end", start, end, message });
      }
      if (end > lines) {
        const message = loaded.truncated
          ? `${asked} continue past the part of this file loaded so far (${loadedPart}). Load more to see the rest.`
          : `${asked} run past the end of this file, which ends at line ${grouped(lines)}.`;
        return Object.freeze({ status: "partial", start, end: lines, message });
      }
      return Object.freeze({ status: "shown", start, end, message: "" });
    }

    /**
     * The fragment a click on a line number sets. A plain click anchors the line; a
     * shift-click extends from the current anchor's first line to the clicked one.
     *
     * @param {string | null | undefined} current
     * @param {number} line
     * @param {boolean} extend
     */
    function nextFragment(current, line, extend) {
      const range = extend ? parse(current) : null;
      if (!range || range.start === line) {
        return `L${line}`;
      }
      const first = Math.min(range.start, line);
      const last = Math.max(range.start, line);
      return `L${first}-L${last}`;
    }

    /**
     * The anchor a key on the focused gutter sets, and the line the key moved: Up and
     * Down move one line, Page Up and Page Down a page, Home and End to the first and
     * last loaded line. With Shift the key moves only the range's moving end, `focus`,
     * and keeps the other end; without it the anchor becomes the one line moved to.
     * With nothing anchored, a key starts from `origin`, the first line in view.
     *
     * @param {string | null | undefined} current
     * @param {number} focus The moving end of the current range, or 0 for its last line.
     * @param {string} key
     * @param {boolean} extend
     * @param {Readonly<{lines: number, page: number, origin: number}>} layout
     * @returns {Readonly<{fragment: string, focus: number}> | null} Null for any other key.
     */
    function keyStep(current, focus, key, extend, layout) {
      const lines = Math.max(0, layout.lines);
      if (lines < 1) {
        return null;
      }
      const range = parse(current);
      const page = Math.max(1, layout.page);
      const from = range
        ? focus === range.start || focus === range.end
          ? focus
          : range.end
        : Math.min(lines, Math.max(1, layout.origin));
      // With nothing anchored, the first move anchors the line it starts from.
      const step = range ? 1 : 0;
      /** @type {Record<string, number>} */
      const moves = {
        ArrowDown: from + step,
        ArrowUp: from - step,
        PageDown: from + page,
        PageUp: from - page,
        Home: 1,
        End: lines,
      };
      if (!Object.hasOwn(moves, key)) {
        return null;
      }
      const line = Math.min(lines, Math.max(1, moves[key]));
      if (!extend || !range) {
        return Object.freeze({ fragment: `L${line}`, focus: line });
      }
      const fixed = from === range.start ? range.end : range.start;
      const first = Math.min(fixed, line);
      const last = Math.max(fixed, line);
      const fragment = first === last ? `L${first}` : `L${first}-L${last}`;
      return Object.freeze({ fragment, focus: line });
    }

    /**
     * The highlighted lines in words, as the gutter's value and the status line say them.
     *
     * @param {AnchorState} state
     */
    function spoken(state) {
      if (state.status !== "shown" && state.status !== "partial") {
        return "No line anchored";
      }
      return state.start === state.end
        ? `Line ${grouped(state.start)}`
        : `Lines ${grouped(state.start)}–${grouped(state.end)}`;
    }

    const ROOT_ONLY_FOLDER_VIEWS = new Set(["contributors", "pulse", "activity"]);
    const VIEW_ID_FRAGMENT = /^([a-z][a-z0-9_-]*)(?:[?&]|$)/;

    /**
     * The view an address asks a file or folder to open in: its Source view when the
     * address anchors lines or carries GitHub's `plain=1`, Table when `?table=` is set,
     * root-only Git views (`pulse`, `activity`, `contributors`) on the root folder, or
     * any offered folder view ID whose fragment starts with `#<viewId>` (optionally
     * followed by `?` or `&` parameters) when *offeredViews* is supplied. Null leaves
     * the choice to the item's views.
     *
     * @param {Target | null | undefined} target
     * @param {ReadonlyArray<string | {id?: string}> | null} [offeredViews]
     * @returns {"source" | "table" | null}
     */
    function preferredView(target, offeredViews) {
      if (!target) {
        return null;
      }
      const plain = (target.query || "").split("&").includes("plain=1");
      if (plain || parse(target.fragment)) {
        return "source";
      }
      if (new URLSearchParams(target.query).has("table")) {
        return "table";
      }
      const frag = typeof target.fragment === "string" ? target.fragment : "";
      if (!target.path && (frag === "contributors" || /^contributor=[^&]+/.test(frag))) {
        return /** @type {"source" | "table"} */ (/** @type {unknown} */ ("contributors"));
      }
      if (
        !target.path &&
        (frag === "pulse" ||
          frag === "pulse-releases" ||
          frag === "pulse-refs" ||
          /^pulse(?:[?&]|$)/.test(frag))
      ) {
        return /** @type {"source" | "table"} */ (/** @type {unknown} */ ("pulse"));
      }
      if (!target.path && (frag === "activity" || /^activity(?:[?&]|$)/.test(frag))) {
        return /** @type {"source" | "table"} */ (/** @type {unknown} */ ("activity"));
      }
      if (offeredViews && frag) {
        const match = VIEW_ID_FRAGMENT.exec(frag);
        if (match) {
          const candidate = match[1];
          if (!(target.path && ROOT_ONLY_FOLDER_VIEWS.has(candidate))) {
            for (const entry of offeredViews) {
              const id = typeof entry === "string" ? entry : entry?.id;
              if (id === candidate) {
                return /** @type {"source" | "table"} */ (/** @type {unknown} */ (candidate));
              }
            }
          }
        }
      }
      return null;
    }

    /**
     * The line under a point in the gutter, from its offset below the gutter's top.
     *
     * @param {number} offsetY
     * @param {number} lineHeight
     * @param {number} lines
     */
    function lineAt(offsetY, lineHeight, lines) {
      if (!(lineHeight > 0) || lines < 1) {
        return 0;
      }
      return Math.min(lines, Math.max(1, Math.floor(offsetY / lineHeight) + 1));
    }

    /**
     * The gutter's markup for a source view's text: one number per line, as one text
     * node. It is a slider over the lines, whose children assistive technology does not
     * read, because the code already has the lines; `mount` sets its value.
     *
     * @param {string} text
     * @param {number} [lineStart] The excerpt's first line in its host document.
     */
    function gutterHtml(text, lineStart) {
      const lines = countLines(text);
      if (lineStart !== undefined) {
        const numbers = Array.from({ length: lines }, (_unused, index) => lineStart + index);
        return `<span class="source-line-numbers" aria-hidden="true">${numbers.join("\n")}</span>`;
      }
      return (
        '<span class="source-line-numbers" role="slider" tabindex="0" aria-label="Line numbers" ' +
        `aria-orientation="vertical" aria-valuemin="1" aria-valuemax="${Math.max(1, lines)}" ` +
        `aria-valuenow="1" aria-valuetext="No line anchored">${gutterText(lines)}</span>`
      );
    }

    // ── DOM glue ──────────────────────────────────────────────────────────────

    /** @type {Set<View>} */
    const views = new Set();

    // The anchor a view could not show because Load more had not reached it. Load more
    // either appends to the view or renders it again; either way `refresh` follows and
    // scrolls to the anchor once it is there. One file is shown at a time, so one slot.
    /** @type {{path: string, fragment: string} | null} */
    let awaiting = null;

    /** @param {string} path */
    function filePath(path) {
      return path.endsWith("/") ? path.slice(0, -1) : path;
    }

    /**
     * The code blocks under a view's gutter, in order.
     *
     * @param {HTMLElement} pre
     * @returns {HTMLElement[]}
     */
    function codeParts(pre) {
      return /** @type {HTMLElement[]} */ (
        Array.from(pre.childNodes).filter(
          (node) => node.nodeType === 1 && /** @type {Element} */ (node).tagName === "CODE",
        )
      );
    }

    /**
     * Count the lines a view shows, and offset each code block's highlight by the lines
     * in the blocks above it. Each block starts on a line of its own.
     *
     * @param {HTMLElement} pre
     */
    function layoutParts(pre) {
      const parts = codeParts(pre);
      let lines = 0;
      for (const code of parts) {
        if (parts.length > 1) {
          code.style.setProperty("--mb-line-offset", String(lines));
        }
        lines += countLines(code.textContent || "");
      }
      if (parts.length > 1) {
        pre.style.setProperty("--mb-source-parts", String(parts.length));
      }
      return lines;
    }

    /** @param {View} view */
    function currentTarget(view) {
      try {
        const target = view.navigation?.current() ?? null;
        return target && filePath(target.path) === filePath(view.path) ? target : null;
      } catch (_error) {
        // Navigation is not attached yet; the fragment event after the open applies it.
        return null;
      }
    }

    // A view leaves the registry once its container has been replaced. The shell
    // renders into a connected stage and moves the nodes into the pane, so a view is
    // connected from mount until its file is closed; retained Tier 2 surfaces stay
    // registered while detached and are disposed explicitly on eviction.
    function prune() {
      for (const view of views) {
        if (!view.pre.isConnected && !isRetainedDetached(view.pre)) {
          view.observer?.disconnect();
          views.delete(view);
        }
      }
    }

    /** @param {View} view */
    function paintNotice(view) {
      if (!view.state.message) {
        view.notice?.remove();
        view.notice = null;
        return;
      }
      if (!view.notice) {
        const notice = view.pre.ownerDocument.createElement("div");
        notice.className = "notice metabrowser-source-anchor-notice";
        notice.setAttribute("role", "status");
        (view.pre.closest(".content-copy-wrap") ?? view.pre).before(notice);
        view.notice = notice;
      }
      view.notice.textContent = view.state.message;
    }

    /**
     * The rendered height of one line. The gutter is one text node of the code's line
     * boxes, so its height over its line count is exact where `1lh` is not: at 110% zoom
     * a band placed in `lh` units is 32 lines off by line 40,000.
     *
     * @param {View} view
     */
    function linePitch(view) {
      const height = view.gutter.getBoundingClientRect().height;
      return view.loaded.lines > 0 && height > 0 ? height / view.loaded.lines : 0;
    }

    /** @param {View} view */
    function measure(view) {
      const pitch = linePitch(view);
      if (pitch > 0) {
        view.pre.style.setProperty("--mb-line-pitch", `${pitch}px`);
      }
    }

    /** @param {View} view */
    function reveal(view) {
      view.pre.style.removeProperty("--mb-line-focus");
      view.target?.scrollIntoView({ block: "center", inline: "nearest" });
    }

    /**
     * The gutter's value, and the status line, which is empty while the gutter has focus
     * because a screen reader announces the focused gutter's own value as it changes.
     *
     * @param {View} view
     */
    function paintValue(view) {
      const { status, start, end } = view.state;
      const lit = status === "shown" || status === "partial";
      const moving = lit && view.focus >= start && view.focus <= end ? view.focus : start;
      view.gutter.setAttribute("aria-valuemax", String(Math.max(1, view.loaded.lines)));
      view.gutter.setAttribute("aria-valuenow", String(lit ? moving : 1));
      view.gutter.setAttribute("aria-valuetext", spoken(view.state));
      const focused = view.pre.ownerDocument.activeElement === view.gutter;
      view.statusText = lit && !focused ? `${spoken(view.state)} highlighted.` : "";
      if (view.statusLive) {
        view.status.textContent = view.statusText;
      }
    }

    /** @param {View} view */
    function paintHighlight(view) {
      const { status, start, end } = view.state;
      const lit = status === "shown" || status === "partial";
      view.pre.classList.toggle("has-line-anchor", lit);
      if (!lit) {
        view.pre.style.removeProperty("--mb-line-first");
        view.pre.style.removeProperty("--mb-line-last");
        view.target?.remove();
        view.target = null;
        return;
      }
      view.pre.style.setProperty("--mb-line-first", String(start));
      view.pre.style.setProperty("--mb-line-last", String(end));
      if (!view.target) {
        const target = view.pre.ownerDocument.createElement("span");
        target.className = "source-line-anchor-target";
        view.gutter.appendChild(target);
        view.target = target;
      }
      measure(view);
    }

    /**
     * Show a fragment in a view: the highlight and the notice follow it, and the first
     * anchored line scrolls into view when asked.
     *
     * @param {View} view
     * @param {string} fragment
     * @param {boolean} scroll
     */
    function apply(view, fragment, scroll) {
      view.applied = fragment;
      view.state = describe(fragment, view.loaded);
      if (view.state.status === "not-loaded") {
        awaiting = { path: filePath(view.path), fragment };
      } else if (scroll && awaiting?.path === filePath(view.path)) {
        awaiting = null;
      }
      paintHighlight(view);
      paintNotice(view);
      paintValue(view);
      if (scroll) {
        reveal(view);
      }
    }

    /**
     * Anchor a fragment the reader chose on the gutter, and put it in the address
     * through the navigation controller, which then delivers it back to this view. A
     * chosen line stays where the reader is.
     *
     * @param {View} view
     * @param {string} fragment
     */
    function choose(view, fragment) {
      apply(view, fragment, false);
      const target = currentTarget(view);
      if (!target || !view.navigation) {
        return;
      }
      view.chosen = fragment;
      const next = target.query
        ? { path: target.path, query: target.query, fragment }
        : { path: target.path, fragment };
      void view.navigation.open(next, { replace: true }).catch((error) => {
        view.chosen = "";
        console.warn("Could not put the line anchor in the address", error);
      });
    }

    /**
     * @param {View} view
     * @param {MouseEvent} event
     */
    function handleGutterClick(view, event) {
      if (event.button !== 0 || event.target !== view.gutter) {
        return;
      }
      const line = lineAt(event.offsetY, linePitch(view), view.loaded.lines);
      if (!line) {
        return;
      }
      view.focus = line;
      choose(view, nextFragment(view.applied, line, event.shiftKey));
    }

    /**
     * The nearest element above a view that scrolls vertically, or null.
     *
     * @param {HTMLElement} pre
     * @returns {HTMLElement | null}
     */
    function scrollingPane(pre) {
      const frame = pre.ownerDocument.defaultView;
      for (let node = pre.parentElement; node; node = node.parentElement) {
        const overflow = frame?.getComputedStyle(node).overflowY;
        if (
          (overflow === "auto" || overflow === "scroll") &&
          node.scrollHeight > node.clientHeight
        ) {
          return node;
        }
      }
      return null;
    }

    /**
     * @param {View} view
     * @param {KeyboardEvent} event
     */
    function handleGutterKey(view, event) {
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      // A page is what the pane that scrolls the view shows, or the window when the
      // page itself scrolls; the first line in view is the one at that pane's top.
      const pitch = linePitch(view);
      const pane = scrollingPane(view.pre);
      const height = pane ? pane.clientHeight : global.innerHeight;
      const above =
        (pane ? pane.getBoundingClientRect().top : 0) - view.gutter.getBoundingClientRect().top;
      const step = keyStep(view.applied, view.focus, event.key, event.shiftKey, {
        lines: view.loaded.lines,
        page: pitch > 0 && height > 0 ? Math.floor(height / pitch) - 1 : 1,
        origin: pitch > 0 && above > 0 ? lineAt(above, pitch, view.loaded.lines) : 1,
      });
      if (!step) {
        return;
      }
      event.preventDefault();
      view.focus = step.focus;
      choose(view, step.fragment);
      // The line the key moved to comes into view, however little the page scrolls.
      if (view.target) {
        view.pre.style.setProperty("--mb-line-focus", String(step.focus));
        view.target.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
    }

    /**
     * Wire line anchors into a source view just rendered into `host`, and paint the
     * current address's anchor. Scrolling waits for the fragment event the shell
     * delivers once the view is in the pane.
     *
     * @param {ParentNode} host
     * @param {{path: string, truncated: boolean, navigation: Navigation | null}} options
     */
    function mount(host, options) {
      prune();
      const pre = /** @type {HTMLElement | null} */ (
        host.querySelector("pre.metabrowser-source-lines")
      );
      const gutter = /** @type {HTMLElement | null} */ (
        pre?.querySelector(".source-line-numbers") ?? null
      );
      if (!pre || !gutter || codeParts(pre).length === 0) {
        return;
      }
      const status = pre.ownerDocument.createElement("span");
      status.className = "visually-hidden metabrowser-source-anchor-status";
      status.setAttribute("role", "status");
      (pre.closest(".content-copy-wrap") ?? pre).before(status);
      /** @type {View} */
      const view = {
        pre,
        gutter,
        notice: null,
        status,
        statusText: "",
        statusLive: false,
        target: null,
        path: options.path,
        loaded: Object.freeze({ lines: layoutParts(pre), truncated: options.truncated }),
        navigation: options.navigation,
        applied: "",
        chosen: "",
        focus: 0,
        state: describe("", { lines: 0, truncated: false }),
        observer: null,
      };
      views.add(view);
      // A live region created and filled in one task is not announced, so the status
      // line takes its first words in a later task, and every change after that at once.
      global.setTimeout(() => {
        view.statusLive = true;
        view.status.textContent = view.statusText;
      }, 0);
      if (typeof global.ResizeObserver === "function") {
        // Zoom, a late web font, or a tab shown for the first time changes the line
        // box; measure again so the highlight stays on its lines.
        view.observer = new global.ResizeObserver(() => {
          if (view.target) {
            measure(view);
          }
        });
        view.observer.observe(gutter);
      }
      // A shift-click would otherwise extend the page's text selection to the gutter.
      gutter.addEventListener("mousedown", (event) => {
        if (event.shiftKey) {
          event.preventDefault();
        }
      });
      gutter.addEventListener("click", (event) => handleGutterClick(view, event));
      gutter.addEventListener("keydown", (event) => handleGutterKey(view, event));
      // Outside the shell's inert stage, the view is being shown now, when its tab is
      // first opened, and no fragment event will follow; scroll to the anchor at once.
      apply(view, currentTarget(view)?.fragment || "", !pre.closest("[inert]"));
    }

    /**
     * Number the lines Load more appended to a view. An append only adds lines (a view
     * rendered again is a new view), so the numbers after the ones the gutter shows are
     * appended as the text is, in text nodes of at most 64 KiB (source-append.js, which
     * Load more loads before it refreshes). Writing every number into the gutter's first
     * text node instead cost a node of millions of characters per click, which WebKit
     * lays out slowly, and in WebKit left the rest of the nodes its HTML parser had split
     * the gutter into on screen after the new numbers.
     *
     * @param {View} view
     * @param {number} lines
     */
    function appendNumbers(view, lines) {
      const { gutter } = view;
      const owner = gutter.ownerDocument;
      const fragment = owner.createDocumentFragment();
      const added = gutterText(lines, view.loaded.lines);
      for (const piece of global.MetabrowserSourceAppend.textPieces(added)) {
        fragment.appendChild(owner.createTextNode(piece));
      }
      // Before the scroll target, which follows the numbers it is placed over.
      gutter.insertBefore(fragment, view.target?.parentNode === gutter ? view.target : null);
    }

    /**
     * Bring the views under `root` in line with what Load more loaded, whether it
     * appended to the view or rendered it again: renumber the gutter and reapply the
     * anchor, scrolling to it if it has just been reached.
     *
     * @param {ParentNode} root
     * @param {{content_truncated?: boolean}} loaded The cache value after the append.
     */
    function refresh(root, loaded) {
      prune();
      for (const view of views) {
        if (!root.contains(view.pre)) {
          continue;
        }
        const lines = layoutParts(view.pre);
        if (lines > view.loaded.lines) {
          appendNumbers(view, lines);
        }
        view.loaded = Object.freeze({ lines, truncated: !!loaded.content_truncated });
        const reached =
          awaiting?.path === filePath(view.path) && awaiting.fragment === view.applied;
        apply(view, view.applied, false);
        if (reached && view.state.status !== "not-loaded") {
          awaiting = null;
          reveal(view);
        }
      }
    }

    /** @param {Event} event */
    function handleFragment(event) {
      const detail = /** @type {CustomEvent<{target?: Target}>} */ (event).detail;
      const target = detail?.target;
      if (!target) {
        return;
      }
      prune();
      for (const view of views) {
        if (!view.pre.isConnected) {
          continue;
        }
        if (
          typeof view.pre.closest === "function" &&
          view.pre.closest('[data-surface-state="suspended"], [data-surface-state="staged"]')
        ) {
          continue;
        }
        if (filePath(target.path) === filePath(view.path)) {
          const fragment = target.fragment || "";
          const own = fragment === view.chosen;
          view.chosen = "";
          if (!own) {
            view.focus = 0;
          }
          apply(view, fragment, !own);
        }
      }
    }

    if (typeof global.addEventListener === "function") {
      global.addEventListener("metabrowser:navigation-fragment", handleFragment);
    }

    global.MetabrowserSourceLineAnchors = Object.freeze({
      countLines,
      describe,
      gutterHtml,
      keyStep,
      lineAt,
      mount,
      nextFragment,
      normalizeLineEndings,
      parse,
      preferredView,
      refresh,
      spoken,
    });
  })();

  // ── SDK view helpers and the syntax service ───────────────────────────────────

  const mb = global.metabrowser;
  if (!mb || typeof mb.registerView !== "function") {
    throw new Error("plugin-sdk-views.js requires window.metabrowser");
  }
  // Defined above, in this same script: a Source view cannot be without its gutter.
  const definedLineAnchors = global.MetabrowserSourceLineAnchors;
  if (!definedLineAnchors) {
    throw new Error("plugin-sdk-views.js did not define the line anchors");
  }
  const lineAnchors = definedLineAnchors;
  const { delegateOwnerAttribute, ownDelegate, escapeHtml, formatSize } = mb;

  /**
   * Default visible character budget (in grapheme clusters, including the single `…`
   * U+2026) when compacting a ref chip label for a space-tight context such as a Commits
   * navigation row. Sized so a narrow navigation column still leaves room for the commit
   * graph gutter, the subject floor, and author/age metadata beside a branch or tag chip.
   */
  const DEFAULT_COMPACT_REF_MAX_CHARS = 18;

  /**
   * Minimum leading grapheme clusters preserved before an elision in a compacted ref
   * label (`cutStart >= minPrefix`), so the reader always keeps the opening namespace or
   * stem and never sees a leading ellipsis.
   */
  const DEFAULT_COMPACT_REF_MIN_PREFIX = 5;

  /**
   * Minimum trailing grapheme clusters preserved after an elision when the budget
   * allows, keeping the distinguishing end of a branch or tag visible.
   */
  const DEFAULT_COMPACT_REF_MIN_SUFFIX = 4;

  /**
   * Shortest contiguous shared substring (in grapheme clusters) counted as corpus
   * redundancy when scoring candidate elision windows across sibling ref names.
   */
  const COMPACT_REF_MIN_SHARED_LEN = 3;

  /**
   * Shared contiguous run length at which the run-length bonus saturates, so multi-segment
   * shared prefixes or middles outweigh accidental 3-character overlaps without growing
   * without bound.
   */
  const COMPACT_REF_RUN_CAP = 24;

  /** Delimiters where starting or ending an elision avoids splitting a token mid-word. */
  const COMPACT_REF_DELIMITERS = new Set(["/", "-", "_", ".", ":"]);

  /** Shared grapheme segmenter so elision never splits combining marks, flags, or ZWJ emoji. */
  const GRAPHEME_SEGMENTER =
    typeof Intl !== "undefined" && typeof Intl.Segmenter === "function"
      ? new Intl.Segmenter(undefined, { granularity: "grapheme" })
      : null;

  /**
   * Segment `text` into user-perceived grapheme clusters (falling back to code points when
   * `Intl.Segmenter` is unavailable).
   *
   * @param {string} text
   * @returns {string[]}
   */
  function splitGraphemes(text) {
    if (!GRAPHEME_SEGMENTER) {
      return Array.from(text);
    }
    /** @type {string[]} */
    const out = [];
    for (const part of GRAPHEME_SEGMENTER.segment(text)) {
      out.push(part.segment);
    }
    return out;
  }

  /**
   * @typedef {{
   *   allLabels?: Iterable<string>,
   *   maxChars?: number,
   *   minPrefix?: number,
   *   minSuffix?: number,
   * }} CompactRefOptions
   * @typedef {{
   *   maxChars: number,
   *   minPrefix: number,
   *   minSuffix: number,
   * }} NormalizedCompactRefOptions
   * @typedef {{
   *   corpusSet: Set<string>,
   *   gramDocFreq: Map<string, number>,
   * }} RefCorpusIndex
   * @typedef {{
   *   s: number,
   *   sharedChars: number,
   *   score: number,
   *   distance: number,
   *   result: string,
   * }} CompactRefCandidate
   */

  /**
   * @param {CompactRefOptions | undefined} options
   * @returns {NormalizedCompactRefOptions}
   */
  function normalizeCompactRefOptions(options) {
    const maxChars =
      typeof options?.maxChars === "number" && Number.isFinite(options.maxChars)
        ? Math.floor(options.maxChars)
        : DEFAULT_COMPACT_REF_MAX_CHARS;
    const minPrefix =
      typeof options?.minPrefix === "number" && Number.isFinite(options.minPrefix)
        ? Math.max(0, Math.floor(options.minPrefix))
        : DEFAULT_COMPACT_REF_MIN_PREFIX;
    const minSuffix =
      typeof options?.minSuffix === "number" && Number.isFinite(options.minSuffix)
        ? Math.max(0, Math.floor(options.minSuffix))
        : DEFAULT_COMPACT_REF_MIN_SUFFIX;
    return { maxChars, minPrefix, minSuffix };
  }

  /**
   * Index the 3-grams of one label into `gramDocFreq`, contributing at most 1 per 3-gram.
   *
   * @param {string} name
   * @param {Map<string, number>} gramDocFreq
   */
  function addLabelGrams(name, gramDocFreq) {
    const chars = splitGraphemes(name);
    if (chars.length < COMPACT_REF_MIN_SHARED_LEN) {
      return;
    }
    /** @type {Set<string>} */
    const seen = new Set();
    for (let i = 0; i <= chars.length - COMPACT_REF_MIN_SHARED_LEN; i += 1) {
      const gram = chars[i] + chars[i + 1] + chars[i + 2];
      if (!seen.has(gram)) {
        seen.add(gram);
        gramDocFreq.set(gram, (gramDocFreq.get(gram) ?? 0) + 1);
      }
    }
  }

  /**
   * Build a 3-gram document-frequency index over distinct ref labels in `allLabels`.
   * Each distinct label contributes at most 1 per 3-gram so internal repetition inside
   * one name is never mistaken for sharing across siblings.
   *
   * @param {Iterable<string>} allLabels
   * @returns {RefCorpusIndex}
   */
  function buildRefCorpusIndex(allLabels) {
    /** @type {Set<string>} */
    const corpusSet = new Set();
    for (const raw of allLabels) {
      const name = String(raw ?? "");
      if (name) {
        corpusSet.add(name);
      }
    }
    /** @type {Map<string, number>} */
    const gramDocFreq = new Map();
    if (corpusSet.size <= 1) {
      return { corpusSet, gramDocFreq };
    }
    for (const name of corpusSet) {
      addLabelGrams(name, gramDocFreq);
    }
    return { corpusSet, gramDocFreq };
  }

  /** @type {WeakMap<readonly string[], {length: number, index: RefCorpusIndex}>} */
  const cachedAllLabelsCorpus = new WeakMap();

  /**
   * Reuse the base 3-gram index when callers repeatedly compact subsets against the same
   * repo-wide `allLabels` array (such as appending Commit nav pages against `/api/git/refs`),
   * indexing only any requested labels missing from the cached array.
   *
   * @param {Set<string>} requested
   * @param {Iterable<string> | undefined} allLabels
   * @returns {RefCorpusIndex}
   */
  function buildCorpusForCompactLabels(requested, allLabels) {
    if (Array.isArray(allLabels) && allLabels.length > 0) {
      let cached = cachedAllLabelsCorpus.get(allLabels);
      if (!cached || cached.length !== allLabels.length) {
        cached = { length: allLabels.length, index: buildRefCorpusIndex(allLabels) };
        cachedAllLabelsCorpus.set(allLabels, cached);
      }
      /** @type {string[]} */
      const extras = [];
      for (const name of requested) {
        if (name && !cached.index.corpusSet.has(name)) {
          extras.push(name);
        }
      }
      if (extras.length === 0) {
        return cached.index;
      }
      const corpusSet = new Set(cached.index.corpusSet);
      const gramDocFreq = new Map(cached.index.gramDocFreq);
      if (cached.index.corpusSet.size === 1) {
        for (const existing of cached.index.corpusSet) {
          addLabelGrams(existing, gramDocFreq);
        }
      }
      for (const name of extras) {
        corpusSet.add(name);
        addLabelGrams(name, gramDocFreq);
      }
      return { corpusSet, gramDocFreq };
    }
    /** @type {Set<string>} */
    const corpusSource = new Set(requested);
    if (allLabels) {
      for (const raw of allLabels) {
        const name = String(raw ?? "");
        if (name) {
          corpusSource.add(name);
        }
      }
    }
    return buildRefCorpusIndex(corpusSource);
  }

  /**
   * Score every code-point position of `label` by how many other labels in `corpus` share
   * a contiguous substring of length `>= COMPACT_REF_MIN_SHARED_LEN` covering it, returning
   * O(1)-query prefix sums for shared-character counts and normalized commonality weights.
   *
   * @param {string} label
   * @param {string[]} chars
   * @param {RefCorpusIndex} corpus
   * @returns {{sharedPrefix: Int32Array, weightPrefix: Float64Array}}
   */
  function scoreRefPositions(label, chars, corpus) {
    const len = chars.length;
    const sharedPrefix = new Int32Array(len + 1);
    const weightPrefix = new Float64Array(len + 1);
    const selfCount = corpus.corpusSet.has(label) ? 1 : 0;
    if (corpus.corpusSet.size <= selfCount || len < COMPACT_REF_MIN_SHARED_LEN) {
      return { sharedPrefix, weightPrefix };
    }
    const charPeers = new Int32Array(len);
    for (let j = 0; j <= len - COMPACT_REF_MIN_SHARED_LEN; j += 1) {
      const gram = chars[j] + chars[j + 1] + chars[j + 2];
      const peers = (corpus.gramDocFreq.get(gram) ?? 0) - selfCount;
      if (peers > 0) {
        for (let offset = 0; offset < COMPACT_REF_MIN_SHARED_LEN; offset += 1) {
          if (peers > charPeers[j + offset]) {
            charPeers[j + offset] = peers;
          }
        }
      }
    }
    const runLen = new Int32Array(len);
    let maxPeers = 0;
    for (let i = 0; i < len; ) {
      if (charPeers[i] === 0) {
        i += 1;
        continue;
      }
      let end = i;
      while (end < len && charPeers[end] > 0) {
        if (charPeers[end] > maxPeers) {
          maxPeers = charPeers[end];
        }
        end += 1;
      }
      const span = end - i;
      for (let k = i; k < end; k += 1) {
        runLen[k] = span;
      }
      i = end;
    }
    const maxPeerLog = maxPeers > 0 ? Math.log2(1 + maxPeers) : 1;
    for (let i = 0; i < len; i += 1) {
      const peers = charPeers[i];
      sharedPrefix[i + 1] = sharedPrefix[i] + (peers > 0 ? 1 : 0);
      if (peers > 0) {
        const normPeer = Math.log2(1 + peers) / maxPeerLog;
        const runFactor = Math.min(runLen[i], COMPACT_REF_RUN_CAP) / COMPACT_REF_RUN_CAP;
        const weight = (0.5 + 0.5 * normPeer) * (0.5 + 0.5 * runFactor);
        weightPrefix[i + 1] = weightPrefix[i] + weight;
      } else {
        weightPrefix[i + 1] = weightPrefix[i];
      }
    }
    return { sharedPrefix, weightPrefix };
  }

  /**
   * Gentle delimiter-boundary bonus for eliding `[s, e)`: cutting cleanly at both ends
   * (`>= 1.9`) always beats splitting a token on one end (`<= 1.3`), and absorbing a
   * trailing delimiter (`…alpha`) beats leaving a leading delimiter on the suffix.
   *
   * @param {string[]} chars
   * @param {number} s
   * @param {number} e
   * @returns {number}
   */
  function compactBoundaryScore(chars, s, e) {
    let bonus = 0;
    if (s > 0) {
      if (COMPACT_REF_DELIMITERS.has(chars[s])) {
        bonus += 1.2;
      } else if (COMPACT_REF_DELIMITERS.has(chars[s - 1])) {
        bonus += 1.0;
      }
    }
    if (e < chars.length) {
      if (COMPACT_REF_DELIMITERS.has(chars[e - 1])) {
        bonus += 1.3;
      } else if (COMPACT_REF_DELIMITERS.has(chars[e])) {
        bonus += 0.9;
      }
    }
    return bonus;
  }

  /**
   * Rank all valid single-ellipsis cut windows `[s, s + elideLen)` for `label`.
   * Primary objective: maximize shared characters elided (minimize unique characters lost).
   * Secondary: maximize normalized commonality + delimiter boundary cleanliness.
   * Tie-breakers: closest to middle elision biased slightly toward keeping the tail.
   *
   * @param {string} label
   * @param {string[]} chars
   * @param {RefCorpusIndex} corpus
   * @param {NormalizedCompactRefOptions} config
   * @param {boolean} [relaxSuffix]
   * @returns {CompactRefCandidate[]}
   */
  function rankCompactRefCandidates(label, chars, corpus, config, relaxSuffix = false) {
    const len = chars.length;
    const keepChars = config.maxChars - 1;
    const elideLen = len - keepChars;
    const effectiveMinPrefix = Math.min(config.minPrefix, keepChars);
    const effectiveMinSuffix = relaxSuffix
      ? Math.min(1, keepChars - effectiveMinPrefix)
      : Math.min(config.minSuffix, keepChars - effectiveMinPrefix);
    const sMin = effectiveMinPrefix;
    const sMax = Math.max(sMin, keepChars - effectiveMinSuffix);
    const targetPrefix = Math.max(sMin, Math.min(sMax, Math.floor(keepChars * 0.45)));
    const { sharedPrefix, weightPrefix } = scoreRefPositions(label, chars, corpus);
    /** @type {CompactRefCandidate[]} */
    const candidates = [];
    for (let s = sMin; s <= sMax; s += 1) {
      const e = s + elideLen;
      const sharedChars = sharedPrefix[e] - sharedPrefix[s];
      const score = weightPrefix[e] - weightPrefix[s] + compactBoundaryScore(chars, s, e);
      const distance = Math.abs(s - targetPrefix);
      const result = `${chars.slice(0, s).join("")}…${chars.slice(e).join("")}`;
      candidates.push({ s, sharedChars, score, distance, result });
    }
    candidates.sort((a, b) => {
      if (b.sharedChars !== a.sharedChars) {
        return b.sharedChars - a.sharedChars;
      }
      if (Math.abs(b.score - a.score) > 1e-9) {
        return b.score - a.score;
      }
      if (a.distance !== b.distance) {
        return a.distance - b.distance;
      }
      return a.s - b.s;
    });
    return candidates;
  }

  /**
   * Compact one ref label to at most `maxChars` grapheme clusters (including `…`),
   * never cutting before the first `minPrefix` grapheme clusters and preferring to elide
   * the most shared subsequences across `options.allLabels`.
   *
   * When compacting a whole set of refs, prefer `compactRefLabels`, which builds the
   * corpus index once in O(N * L) and avoids collisions across distinct refs.
   *
   * @param {string} label
   * @param {CompactRefOptions} [options]
   * @returns {string}
   */
  function compactRefLabel(label, options = {}) {
    const text = String(label ?? "");
    const config = normalizeCompactRefOptions(options);
    if (config.maxChars <= 0) {
      return "";
    }
    const chars = splitGraphemes(text);
    if (chars.length <= config.maxChars) {
      return text;
    }
    if (config.maxChars === 1) {
      return "…";
    }
    const corpus = buildCorpusForCompactLabels(new Set([text]), options.allLabels);
    return rankCompactRefCandidates(text, chars, corpus, config)[0].result;
  }

  /**
   * Try to assign every item in `group` a distinct candidate not in `used` and not in
   * `forbidden`, using Kuhn's augmenting-path bipartite matching (`O(|group| * |choices|)`)
   * in deterministic ranked candidate order. Pre-filters candidates so unsatisfiable groups
   * reject immediately in linear time without backtracking stalls.
   *
   * @param {Array<{label: string, choices: string[]}>} group
   * @param {Set<string>} used
   * @param {ReadonlySet<string>} forbidden
   * @returns {Map<string, string> | null}
   */
  function assignDistinctAlternatives(group, used, forbidden) {
    /** @type {string[][]} */
    const filtered = [];
    /** @type {Set<string>} */
    const availableUnion = new Set();
    for (const item of group) {
      const choices = item.choices.filter((value) => !forbidden.has(value) && !used.has(value));
      if (choices.length === 0) {
        return null;
      }
      filtered.push(choices);
      for (const value of choices) {
        availableUnion.add(value);
      }
    }
    if (availableUnion.size < group.length) {
      return null;
    }
    /** @type {Map<string, number>} */
    const ownerOf = new Map();
    /**
     * @param {number} itemIdx
     * @param {Set<string>} visited
     * @returns {boolean}
     */
    function augment(itemIdx, visited) {
      for (const value of filtered[itemIdx]) {
        if (visited.has(value)) {
          continue;
        }
        visited.add(value);
        const prevOwner = ownerOf.get(value);
        if (prevOwner === undefined || augment(prevOwner, visited)) {
          ownerOf.set(value, itemIdx);
          return true;
        }
      }
      return false;
    }
    for (let i = 0; i < group.length; i += 1) {
      if (!augment(i, new Set())) {
        return null;
      }
    }
    /** @type {Map<string, string>} */
    const picked = new Map();
    for (const [value, itemIdx] of ownerOf) {
      picked.set(group[itemIdx].label, value);
    }
    return picked;
  }

  /**
   * Compact a collection of ref labels together against their shared corpus, returning a
   * deterministic Map from each distinct input label to its compacted display label
   * (order-independent and collision-avoiding).
   *
   * @param {Iterable<string>} labels
   * @param {CompactRefOptions} [options]
   * @returns {Map<string, string>}
   */
  function compactRefLabels(labels, options = {}) {
    const config = normalizeCompactRefOptions(options);
    /** @type {Set<string>} */
    const requested = new Set();
    for (const raw of labels) {
      requested.add(String(raw ?? ""));
    }
    /** @type {Map<string, string>} */
    const out = new Map();
    if (requested.size === 0) {
      return out;
    }
    if (config.maxChars <= 0) {
      for (const label of requested) {
        out.set(label, "");
      }
      return out;
    }
    const corpus = buildCorpusForCompactLabels(requested, options.allLabels);
    /** @type {Set<string>} */
    const used = new Set();
    /** @type {Array<{label: string, chars: string[], candidates: CompactRefCandidate[]}>} */
    const longItems = [];
    for (const label of requested) {
      const chars = splitGraphemes(label);
      if (chars.length <= config.maxChars) {
        out.set(label, label);
        used.add(label);
      } else if (config.maxChars === 1) {
        out.set(label, "…");
      } else {
        longItems.push({
          label,
          chars,
          candidates: rankCompactRefCandidates(label, chars, corpus, config),
        });
      }
    }
    longItems.sort((a, b) => (a.label < b.label ? -1 : a.label > b.label ? 1 : 0));
    /** @type {Map<string, Array<{label: string, chars: string[], candidates: CompactRefCandidate[]}>>} */
    const byPrimary = new Map();
    for (const item of longItems) {
      const primary = item.candidates[0].result;
      const bucket = byPrimary.get(primary);
      if (bucket) {
        bucket.push(item);
      } else {
        byPrimary.set(primary, [item]);
      }
    }
    /** @type {Array<[string, Array<{label: string, chars: string[], candidates: CompactRefCandidate[]}>]>} */
    const conflicts = [];
    for (const [primary, group] of byPrimary) {
      if (group.length === 1 && !used.has(primary)) {
        out.set(group[0].label, primary);
        used.add(primary);
      } else {
        conflicts.push([primary, group]);
      }
    }
    conflicts.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
    /** @param {{label: string, chars: string[], candidates: CompactRefCandidate[]}} item @param {boolean} relaxed */
    const uniqueChoices = (item, relaxed) => {
      const list = relaxed
        ? [
            ...item.candidates,
            ...rankCompactRefCandidates(item.label, item.chars, corpus, config, true),
          ]
        : item.candidates;
      /** @type {string[]} */
      const values = [];
      /** @type {Set<string>} */
      const seen = new Set();
      for (const candidate of list) {
        if (!seen.has(candidate.result)) {
          seen.add(candidate.result);
          values.push(candidate.result);
        }
      }
      return values;
    };
    for (const [primary, group] of conflicts) {
      if (group.length > 1) {
        // Prefer moving every colliding peer onto a distinct candidate that no other
        // peer in the colliding group can also produce, so every peer exposes what
        // distinguishes it instead of hiding behind an ambiguous cut.
        const primaryItems = group.map((item) => ({
          label: item.label,
          choices: uniqueChoices(item, false),
        }));
        const relaxedItems = group.map((item) => ({
          label: item.label,
          choices: uniqueChoices(item, true),
        }));
        /** @param {Array<{label: string, choices: string[]}>} items */
        const sharedAcrossPeers = (items) => {
          /** @type {Map<string, number>} */
          const counts = new Map();
          for (const item of items) {
            for (const value of item.choices) {
              counts.set(value, (counts.get(value) ?? 0) + 1);
            }
          }
          /** @type {Set<string>} */
          const shared = new Set([primary]);
          for (const [value, count] of counts) {
            if (count > 1) {
              shared.add(value);
            }
          }
          return shared;
        };
        const onlyPrimary = new Set([primary]);
        /** @param {Array<{label: string, choices: string[]}>} items */
        const allIdenticalChoiceSets = (items) => {
          const firstSet = new Set(items[0].choices);
          return items.every(
            (item) =>
              item.choices.length === firstSet.size &&
              item.choices.every((value) => firstSet.has(value)),
          );
        };
        // First prefer cuts that genuinely distinguish each peer from every other peer.
        // If every peer in the colliding group produces the exact same single-ellipsis
        // candidate set (they differ only inside the elided middle), preserve their clean
        // primary cut rather than shifting them onto worse mid-word cuts.
        const resolved =
          assignDistinctAlternatives(primaryItems, used, sharedAcrossPeers(primaryItems)) ??
          assignDistinctAlternatives(relaxedItems, used, sharedAcrossPeers(relaxedItems)) ??
          (allIdenticalChoiceSets(relaxedItems)
            ? null
            : (assignDistinctAlternatives(primaryItems, used, onlyPrimary) ??
              assignDistinctAlternatives(relaxedItems, used, onlyPrimary)));
        if (resolved) {
          for (const [label, chosen] of resolved) {
            out.set(label, chosen);
            used.add(chosen);
          }
          continue;
        }
        if (allIdenticalChoiceSets(relaxedItems) && !used.has(primary)) {
          for (const item of group) {
            out.set(item.label, primary);
          }
          used.add(primary);
          continue;
        }
      }
      // Otherwise let the best-scoring member keep `primary` if available, and give the
      // remaining members their best unused alternative (falling back gracefully if none).
      const ordered = [...group].sort((a, b) => {
        const ca = a.candidates[0];
        const cb = b.candidates[0];
        if (cb.sharedChars !== ca.sharedChars) {
          return cb.sharedChars - ca.sharedChars;
        }
        if (Math.abs(cb.score - ca.score) > 1e-9) {
          return cb.score - ca.score;
        }
        return a.label < b.label ? -1 : a.label > b.label ? 1 : 0;
      });
      for (const item of ordered) {
        const choices = uniqueChoices(item, true);
        const chosen = choices.find((value) => !used.has(value)) ?? item.candidates[0].result;
        out.set(item.label, chosen);
        used.add(chosen);
      }
    }
    return out;
  }

  /**
   * @typedef {{
   *   label?: string, displayLabel?: string, kind?: string, head?: boolean,
   *   menu?: "inline" | "sibling" | false, copy?: "inline" | "sibling" | false,
   *   ref?: string, repository?: string | null, snapshot?: string, current?: boolean,
   *   size?: "compact" | "standard",
   * }} RefChipOptions
   */

  /** @param {string} name @param {RefChipOptions} options */
  function refChipParts(name, options) {
    const kind = options.kind === "tag" ? "tag" : options.kind === "remote" ? "remote" : "local";
    const menu = options.menu ?? options.copy ?? "inline";
    const label = options.label ?? name;
    const displayLabel = options.displayLabel || label;
    const classes = ["git-ref", `git-ref-${kind}`];
    if (options.size === "standard") {
      classes.push("git-ref-standard");
    }
    if (options.head) {
      classes.push("git-ref-head");
    }
    if (menu === "inline") {
      classes.push("git-ref-action", "disclosure-toggle");
    }
    return {
      tag: menu === "inline" ? "button" : "span",
      className: classes.join(" "),
      label,
      displayLabel,
      action: menu
        ? JSON.stringify({
            name,
            label,
            kind,
            ref: options.ref,
            repository: options.repository,
            snapshot: options.snapshot,
            current: options.current,
          })
        : null,
    };
  }

  const refCaret = () =>
    `<span class="git-ref-menu-caret" aria-hidden="true">${global.MetabrowserIcons?.toggle ?? ""}</span>`;

  /** @param {string} name @param {RefChipOptions} [options] */
  function refChipHtml(name, options = {}) {
    const { tag, className, label, displayLabel, action } = refChipParts(name, options);
    const button = tag === "button";
    const compactedSpan = !button && displayLabel !== label;
    return (
      `<${tag} class="${className}" data-tip-text="${escapeHtml(label)}"` +
      (action ? ` data-ref-menu="${escapeHtml(action)}"` : "") +
      (button
        ? ` type="button" aria-haspopup="menu" aria-expanded="false" aria-label="Actions for ${escapeHtml(label)}"${delegateOwnerAttribute()}`
        : "") +
      `><span class="git-ref-label"${compactedSpan ? ' aria-hidden="true"' : ""}>${escapeHtml(displayLabel)}</span>` +
      (compactedSpan ? `<span class="sr-only">${escapeHtml(label)}</span>` : "") +
      (button ? refCaret() : "") +
      `</${tag}>`
    );
  }

  /** @param {HTMLButtonElement} button @param {string} label */
  function configureRefTrigger(button, label) {
    button.type = "button";
    button.setAttribute("aria-haspopup", "menu");
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-label", `Actions for ${label}`);
    ownDelegate(button);
  }

  /** @param {string} name @param {RefChipOptions} [options] @returns {HTMLElement} */
  function refChip(name, options = {}) {
    const { tag, className, label, displayLabel, action } = refChipParts(name, options);
    const chip = document.createElement(tag);
    chip.className = className;
    chip.dataset.tipText = label;
    const compactedSpan = tag !== "button" && displayLabel !== label;
    const text = document.createElement("span");
    text.className = "git-ref-label";
    if (compactedSpan) {
      text.setAttribute("aria-hidden", "true");
    }
    text.textContent = displayLabel;
    chip.append(text);
    if (compactedSpan) {
      const fullName = document.createElement("span");
      fullName.className = "sr-only";
      fullName.textContent = label;
      chip.append(fullName);
    }
    if (action) {
      chip.setAttribute("data-ref-menu", action);
    }
    if (tag === "button") {
      configureRefTrigger(/** @type {HTMLButtonElement} */ (chip), label);
      const caret = document.createElement("span");
      caret.className = "git-ref-menu-caret";
      caret.setAttribute("aria-hidden", "true");
      caret.innerHTML = global.MetabrowserIcons?.toggle || "";
      chip.append(caret);
    }
    return chip;
  }

  /** What the arrow between a merge's two branches is called: a reader hears "wip merges
   * into topic". */
  const MERGE_ARROW_NAME = "merges into";

  /**
   * A merge, in the one notation every surface uses: the source branch, an arrow, then the
   * target branch, left to right (docs/project/architecture/arch-interface-git-history.md,
   * "Merge Direction"). For a pull
   * request the source is its head and the target its base. Each side is a `refChip`, and
   * `options` applies to both.
   *
   * The group is a left-to-right island (`dir="ltr"`), as a path is, so the arrow points
   * from the source to the target in a right-to-left page too, and its order in the
   * document, source first, is the order a screen reader reads.
   *
   * @param {{name: string} & RefChipOptions} source The branch whose commits merge.
   * @param {{name: string} & RefChipOptions} target The branch they merge into.
   * @param {RefChipOptions} [options]
   * @returns {HTMLElement}
   */
  function mergeRefs(source, target, options = {}) {
    /** @param {{name: string} & RefChipOptions} side @param {string} role */
    const chip = (side, role) => {
      const element = refChip(side.name, { ...options, ...side });
      element.classList.add(role);
      return element;
    };
    const arrow = document.createElement("span");
    arrow.className = "merge-refs-arrow";
    arrow.setAttribute("role", "img");
    arrow.setAttribute("aria-label", MERGE_ARROW_NAME);
    // No tooltip: it would restate the two names beside it, and a chip cut short carries
    // its own (docs/design-system.md, "Tooltips Add Information").
    // The spaces are text, so a copied selection reads "wip → topic".
    arrow.textContent = " → ";
    const group = document.createElement("span");
    group.className = "merge-refs";
    group.setAttribute("dir", "ltr");
    group.append(chip(source, "merge-refs-source"), arrow, chip(target, "merge-refs-target"));
    return group;
  }

  /** @type {WeakMap<HTMLButtonElement, Element>} */
  const refMenuSourceChips = new WeakMap();

  /**
   * Expose the full ref name as `data-tip-text` on a sibling overlay `.git-ref-menu-hit`
   * trigger only when the underlying chip does not already show the whole name (compacted
   * via `displayLabel`, CSS-ellipsized inside `.git-ref-label`, or horizontally clipped by
   * a containing row). Leaving it off unclipped full-length chips preserves
   * "Tooltips Add Information" (docs/design-system.md).
   *
   * @param {HTMLButtonElement} button
   * @param {Element} chip
   * @param {string} label
   * @param {boolean} clippedByContainer
   */
  function syncRefOverlayTip(button, chip, label, clippedByContainer) {
    if (!label) {
      button.removeAttribute("data-tip-text");
      if (button.dataset) {
        delete button.dataset.tipText;
      }
      return;
    }
    const labelEl = chip.querySelector(".git-ref-label");
    const shown = labelEl ? (labelEl.textContent ?? "") : (chip.textContent ?? "");
    const compacted = shown !== label;
    const overflowed = Boolean(
      labelEl &&
        typeof labelEl.scrollWidth === "number" &&
        typeof labelEl.clientWidth === "number" &&
        labelEl.scrollWidth > labelEl.clientWidth,
    );
    if (compacted || overflowed || clippedByContainer) {
      button.setAttribute("data-tip-text", label);
    } else {
      button.removeAttribute("data-tip-text");
      if (button.dataset) {
        delete button.dataset.tipText;
      }
    }
  }

  /** Overlay full-chip menu buttons as siblings of clickable rows and picker buttons.
   * Read geometry on entry and remove its listeners when the controls are hidden or recycled.
   * @param {HTMLElement} primary
   * @param {HTMLElement} host
   * @returns {() => void}
   */
  function mountRefMenus(primary, host) {
    const chips = [...primary.querySelectorAll("[data-ref-menu]")];
    if (!chips.length) {
      return () => {};
    }
    host.classList.add("git-ref-menu-host");
    const layer = document.createElement("span");
    layer.className = "git-ref-menu-layer";
    const buttons = chips.map((chip) => {
      const button = document.createElement("button");
      button.className = "git-ref-menu-hit disclosure-toggle";
      const label = chip.getAttribute("data-tip-text") ?? "";
      configureRefTrigger(button, label);
      syncRefOverlayTip(button, chip, label, false);
      button.setAttribute("data-ref-menu", chip.getAttribute("data-ref-menu") ?? "");
      refMenuSourceChips.set(button, chip);
      button.innerHTML = refCaret();
      layer.append(button);
      return button;
    });
    host.append(layer);
    let hiding = false;
    function hide() {
      hiding = true;
      const active = document.activeElement;
      const menu = activeRefMenu;
      const owned = menu !== null && layer.contains(menu.trigger);
      const restore = layer.contains(active) || (owned && menu.menu.contains(active));
      if (owned) {
        menu.close(false);
      }
      if (restore) {
        primary.focus({ preventScroll: true });
      }
      global.removeEventListener("resize", hide);
      document.removeEventListener("scroll", hideOnScroll, true);
      document.removeEventListener("pointerdown", outsidePointer, true);
      layer.hidden = true;
      for (const button of buttons) {
        button.tabIndex = -1;
      }
      hiding = false;
    }
    /** @param {Event} event */
    function hideOnScroll(event) {
      if (!insideRefMenu(event?.target ?? null)) {
        hide();
      }
    }
    /** A pane splitter may prevent focus movement while changing the clipping box.
     * Release the overlay before that drag. The open menu handles its own dismissal.
     * @param {PointerEvent} event
     */
    function outsidePointer(event) {
      if (
        !host.contains(/** @type {Node | null} */ (event.target)) &&
        !insideRefMenu(event.target)
      ) {
        hide();
      }
    }
    function position() {
      if (hiding) {
        return;
      }
      const box = host.getBoundingClientRect();
      const primaryBox = primary.getBoundingClientRect();
      layer.hidden = false;
      for (let index = 0; index < chips.length; index++) {
        const rect = chips[index].getBoundingClientRect();
        // A chip can fit its own group yet be clipped by a narrower metadata line.
        // Keep the sibling hit target inside every containing box through the primary.
        let left = primaryBox.left;
        let right = primaryBox.right;
        for (
          let ancestor = chips[index].parentElement;
          ancestor;
          ancestor = ancestor.parentElement
        ) {
          const box = ancestor.getBoundingClientRect();
          left = Math.max(left, box.left);
          right = Math.min(right, box.right);
          if (ancestor === primary) {
            break;
          }
        }
        const button = buttons[index];
        const visibleLeft = Math.max(rect.left, left);
        const visibleRight = Math.min(rect.right, right);
        const visibleWidth = Math.max(0, visibleRight - visibleLeft);
        button.hidden = visibleRight <= visibleLeft;
        button.style.left = `${visibleLeft - box.left}px`;
        button.style.top = `${rect.top - box.top}px`;
        button.style.width = `${visibleWidth}px`;
        button.style.height = `${rect.height}px`;
        button.tabIndex = button.hidden ? -1 : 0;
        syncRefOverlayTip(
          button,
          chips[index],
          chips[index].getAttribute("data-tip-text") ?? "",
          visibleWidth + 0.5 < rect.width,
        );
      }
      global.addEventListener("resize", hide);
      document.addEventListener("scroll", hideOnScroll, true);
      document.addEventListener("pointerdown", outsidePointer, true);
    }
    /** @param {FocusEvent | PointerEvent} event */
    function leave(event) {
      if (
        !host.contains(/** @type {Node | null} */ (event.relatedTarget)) &&
        !insideRefMenu(event.relatedTarget) &&
        !(activeRefMenu && layer.contains(activeRefMenu.trigger)) &&
        (event.type === "focusout" || !host.contains(document.activeElement))
      ) {
        hide();
      }
    }
    /** @param {MouseEvent} event */
    function openChip(event) {
      const at = chips.findIndex((chip) =>
        chip.contains(/** @type {Node | null} */ (event.target)),
      );
      if (at < 0) {
        return;
      }
      event.stopPropagation();
      event.preventDefault();
      position();
      buttons[at].click();
    }
    hide();
    primary.addEventListener("click", openChip, true);
    host.addEventListener("pointerenter", position);
    host.addEventListener("focusin", position);
    host.addEventListener("pointerleave", leave);
    host.addEventListener("focusout", leave);
    return () => {
      hide();
      primary.removeEventListener("click", openChip, true);
      host.removeEventListener("pointerenter", position);
      host.removeEventListener("focusin", position);
      host.removeEventListener("pointerleave", leave);
      host.removeEventListener("focusout", leave);
      layer.remove();
    };
  }

  /** @typedef {{name: string, label: string, kind: string, ref?: string,
   * repository?: string | null, snapshot?: string, current?: boolean}} RefMenuData */
  /** @type {{ trigger: HTMLButtonElement, menu: HTMLElement, close(focus: boolean): void } | null} */
  let activeRefMenu = null;
  let refMenuIsSwitching = false;
  let refMenuContextId = 0;

  /** @param {EventTarget | null} target */
  function insideRefMenu(target) {
    return activeRefMenu !== null && target instanceof Node && activeRefMenu.menu.contains(target);
  }

  /** @param {RefMenuData} data */
  function refDestination(data) {
    const context =
      global.METABROWSER_CHECKOUT_REF_CONTEXT ??
      global.METABROWSER_REPOSITORY_CONTEXT ??
      mb.repository;
    const tag = data.kind === "tag";
    const isMirror =
      !global.METABROWSER_SOURCE_CHECKOUT &&
      Boolean(
        global.METABROWSER_SOURCE_PIN &&
          global.document.querySelector(".header-path[data-mirror-location]"),
      );
    // A checkout's origin is the only remote in the shell context. Local tags carry
    // no remote provenance. A GitHub pull's sides supply their own repository.
    const origin = context?.host === "github.com" ? `${context.owner}/${context.name}` : null;
    const originBranch = data.ref?.startsWith("refs/remotes/origin/");
    const checkedOriginBranch =
      data.ref === `refs/heads/${context?.branch}` && context?.branch_on_origin;
    const hosted =
      data.repository !== undefined
        ? data.repository
        : originBranch || checkedOriginBranch || (isMirror && tag)
          ? origin
          : null;
    const name =
      data.repository === undefined
        ? (/^refs\/remotes\/[^/]+\/(.+)$/.exec(data.ref ?? "")?.[1] ?? data.name)
        : data.name;
    const parts = name.split("/");
    const url =
      hosted &&
      /^[a-z0-9-]+\/[a-z0-9_.-]+$/i.test(hosted) &&
      hosted.split("/").every((part) => part !== "." && part !== "..") &&
      parts.every((part) => part !== "" && part !== "." && part !== ".." && !part.includes("\\"))
        ? "https://github.com/" +
          hosted +
          "/tree/refs/" +
          (tag ? "tags/" : "heads/") +
          parts.map(encodeURIComponent).join("/")
        : null;
    return { name, url, origin, isMirror };
  }

  /** @param {RefMenuData} data @param {HTMLElement} status */
  async function visitRef(data, status) {
    if (!data.ref || refMenuIsSwitching) {
      return;
    }
    if (global.MetabrowserSourceRoutes) {
      const href = global.MetabrowserSourceRoutes.refHref(
        data.ref,
        Boolean(global.METABROWSER_SOURCE_CHECKOUT),
        "",
      );
      if (href === null) {
        status.textContent = "This branch or tag cannot be opened from here.";
      } else {
        global.location.assign(href);
      }
      return;
    }
    refMenuIsSwitching = true;
    status.replaceChildren(
      createLoadingProgress("updating", "Opening revision", status.ownerDocument),
    );
    /** @type {(leaving: boolean) => void} */
    let decided = () => {};
    let leaving = false;
    const held = global.MetabrowserSourcePinGuard?.hold(
      new Promise((resolve) => {
        decided = resolve;
      }),
    );
    if (held === false) {
      decided(false);
      refMenuIsSwitching = false;
      status.textContent = "Another switch is already in progress.";
      return;
    }
    try {
      const selection = data.snapshot ? { oid: data.snapshot, under: data.ref } : { ref: data.ref };
      const postPin = (/** @type {AbortSignal | undefined} */ signal) =>
        global.fetch("/api/source/pin", {
          method: "POST",
          headers: { "content-type": "application/json" },
          cache: "no-store",
          body: JSON.stringify(selection),
          signal,
        });
      const timeoutMs = Number(global.METABROWSER_SETTINGS?.STATUS_REQUEST_TIMEOUT_MS) || 10_000;
      const deadline = global.MetabrowserRequestErrors?.withRequestDeadline;
      const canDeadline =
        typeof deadline === "function" &&
        typeof AbortSignal === "function" &&
        typeof AbortSignal.timeout === "function" &&
        typeof AbortSignal.any === "function";
      const response = canDeadline
        ? await deadline(postPin, { timeoutMs })
        : await postPin(undefined);
      if (response.status === 200) {
        global.location.assign("/view/");
        leaving = true;
      } else {
        // The answer's words and code are an agent's (`metab --api`); the menu says what
        // the reader can do (docs/design-system-messages.md).
        status.textContent =
          response.status === 202
            ? "This branch or tag is still being fetched. Try again shortly."
            : "Could not open this branch or tag.";
      }
    } catch {
      status.textContent = "Could not open this branch or tag.";
    } finally {
      decided(leaving);
      if (!leaving) {
        refMenuIsSwitching = false;
      }
    }
  }

  /** @param {HTMLButtonElement} trigger @param {boolean} last */
  function openRefMenu(trigger, last = false) {
    if (activeRefMenu?.trigger === trigger) {
      activeRefMenu.close(true);
      return;
    }
    activeRefMenu?.close(false);
    const raw = trigger.getAttribute("data-ref-menu");
    if (!raw) {
      return;
    }
    const data = /** @type {RefMenuData} */ (JSON.parse(raw));
    const tag = data.kind === "tag";
    const kind = tag ? "Tag" : data.kind === "remote" ? "Remote branch" : "Local branch";
    const { name, url, origin, isMirror } = refDestination(data);
    const viewable = data.snapshot
      ? isMirror
      : (isMirror || global.METABROWSER_SOURCE_CHECKOUT) &&
        (data.repository === undefined ||
          (origin !== null && data.repository?.toLowerCase() === origin.toLowerCase()));
    const doc = global.document;
    const menu = doc.createElement("div");
    menu.className = "menu git-ref-menu";
    menu.setAttribute("data-ref-action-menu", "");
    menu.setAttribute("role", "menu");
    menu.setAttribute("aria-label", `${kind} ${data.label}`);
    const context = doc.createElement("div");
    context.className = "menu-link-url git-ref-menu-header";
    const contextId = `git-ref-menu-${++refMenuContextId}`;
    context.setAttribute("id", contextId);
    context.setAttribute("aria-hidden", "true");
    const kindLine = doc.createElement("div");
    kindLine.className = "git-ref-menu-kind";
    kindLine.textContent = kind;
    const nameLine = doc.createElement("div");
    nameLine.className = "git-ref-menu-name";
    global.MetabrowserFormatters.setBreakableUrlContent(nameLine, data.label, doc);
    context.append(kindLine, nameLine);
    const status = doc.createElement("div");
    status.className = "git-ref-menu-status";
    status.setAttribute("role", "status");
    const copy = doc.createElement("button");
    copy.type = "button";
    renderLinkMenuItem(
      copy,
      tag ? "Copy Tag Name" : "Copy Branch Name",
      global.MetabrowserIcons?.copy ?? "",
    );
    copy.addEventListener("click", async () => {
      try {
        if (!global.navigator.clipboard) {
          throw new Error("Clipboard unavailable");
        }
        await global.navigator.clipboard.writeText(name);
        status.textContent = tag ? "Tag name copied" : "Branch name copied";
      } catch {
        status.textContent = "Copy failed";
      }
    });
    /** @type {HTMLElement[]} */
    const items = [copy];
    if (data.ref && viewable && !data.current) {
      const view = doc.createElement("button");
      view.type = "button";
      renderLinkMenuItem(
        view,
        data.snapshot ? "View PR Head in Metabrowser" : tag ? "View This Tag" : "View This Branch",
        destinationGlyphs.arrowRight,
      );
      view.addEventListener("click", () => void visitRef(data, status));
      items.push(view);
    }
    const destination = doc.createElement("div");
    if (url) {
      destination.className = "menu-link-url";
      global.MetabrowserFormatters.setBreakableUrlContent(destination, url, doc);
      destination.setAttribute("id", `${contextId}-url`);
      destination.setAttribute("aria-hidden", "true");
      const open = externalLinkMenuItem(url, "Open on GitHub", () => close(true));
      open.setAttribute("aria-describedby", `${contextId}-url`);
      items.push(open);
    }
    for (const item of items) {
      if (!item.hasAttribute("aria-describedby")) {
        item.setAttribute("aria-describedby", contextId);
      }
    }
    menu.append(context, ...items, status);
    if (url) {
      menu.insertBefore(destination, items.at(-1) ?? status);
    }
    // A nested menu stays inside its native disclosure's focus boundary but outside
    // the scrolling panel, so it can still be positioned and read at the viewport.
    const disclosure = /** @type {HTMLDetailsElement | null} */ (
      trigger.closest("details[data-ref-menu-container]")
    );
    (disclosure ?? doc.body).append(menu);

    const controller = new AbortController();
    const signal = controller.signal;
    const observer = new MutationObserver(() => {
      if (!trigger.isConnected) {
        close(false);
      }
    });
    observer.observe(doc.body, { childList: true, subtree: true });

    const sourceChip = refMenuSourceChips.get(trigger);
    // A chooser can close beneath these actions, leaving its visible button as the owner.
    const owner = doc.getElementById(trigger.dataset.returnFocus ?? "") ?? trigger;
    // It closes as every menu does (docs/design-system.md, "Every Menu Closes Alike"); a
    // press on the source chip beneath its overlay is the trigger's.
    const dismissal = global.metabrowser.menus?.dismissible({
      name: "git-ref-menu",
      trigger: owner,
      inside: (node) => menu.contains(node) || Boolean(sourceChip?.contains(node)),
      isOpen: () => menu.isConnected,
      close: () => close(false),
    });
    /** @param {boolean} focus */
    function close(focus) {
      controller.abort();
      observer.disconnect();
      dismissal?.dispose();
      activeRefMenu = null;
      menu.remove();
      trigger.setAttribute("aria-expanded", "false");
      if (focus && owner.isConnected) {
        owner.focus({ preventScroll: true });
      }
    }
    activeRefMenu = { trigger, menu, close };
    disclosure?.addEventListener(
      "toggle",
      () => {
        if (!disclosure.open) {
          close(false);
        }
      },
      { signal },
    );
    trigger.setAttribute("aria-expanded", "true");
    const rect = trigger.getBoundingClientRect();
    const viewport = doc.documentElement;
    const margin = 6;
    menu.style.left =
      Math.max(margin, Math.min(rect.left, viewport.clientWidth - menu.offsetWidth - margin)) +
      "px";
    menu.style.top = `${Math.max(
      margin,
      rect.bottom + margin + menu.offsetHeight <= viewport.clientHeight
        ? rect.bottom + margin
        : rect.top - menu.offsetHeight - margin,
    )}px`;
    dismissal?.opened();
    items[last ? items.length - 1 : 0].focus({ preventScroll: true });
    // A press can land on the source chip beneath its overlay. Keep focus from moving to
    // the underlying row before it forwards the click.
    doc.addEventListener(
      "pointerdown",
      (event) => {
        if (event.target instanceof Node && sourceChip?.contains(event.target)) {
          event.preventDefault();
        }
      },
      { capture: true, signal },
    );
    doc.addEventListener(
      "scroll",
      (event) => {
        if (!insideRefMenu(event.target)) {
          close(true);
        }
      },
      { capture: true, signal },
    );
    global.addEventListener("resize", () => close(true), { signal });
    menu.addEventListener("keydown", (event) => {
      if (event.key === "Tab") {
        close(true);
        return;
      }
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      const index = items.indexOf(/** @type {HTMLElement} */ (doc.activeElement));
      const next =
        event.key === "ArrowDown"
          ? (index + 1) % items.length
          : event.key === "ArrowUp"
            ? (index + items.length - 1) % items.length
            : event.key === "Home"
              ? 0
              : event.key === "End"
                ? items.length - 1
                : null;
      // Escape is the shared closing's, which gives focus back to the trigger.
      if (next === null) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      items[next].focus({ preventScroll: true });
    });
  }

  /** @param {Event} event */
  function refTrigger(event) {
    const target = /** @type {Element | null} */ (event.target);
    const button = target?.closest?.("button[data-ref-menu]");
    return button && global.MetabrowserPluginHost.isOwnedDelegate(button)
      ? /** @type {HTMLButtonElement} */ (button)
      : null;
  }
  global.document?.addEventListener?.("click", (event) => {
    const trigger = refTrigger(event);
    if (trigger) {
      openRefMenu(trigger);
    }
  });
  global.document?.addEventListener?.("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
      return;
    }
    const trigger = refTrigger(event);
    if (!trigger) {
      return;
    }
    event.preventDefault();
    openRefMenu(trigger, event.key === "ArrowUp");
  });
  global.addEventListener?.("pageshow", (event) => {
    if (event.persisted) {
      refMenuIsSwitching = false;
    }
  });

  /**
   * The neutral person in an avatar's box where there is no avatar: Lucide 1.17.0's
   * `circle-user-round.svg`, at upstream commit 896aba0d195a4fec38ad7c4a90d00cb3389ebfea, as
   * the icon registry's glyphs are Lucide's (icons.js), drawn in the box's muted ink. Its ISC
   * copyright and license are the Lucide notice beside `destinationGlyphs` below, and
   * NOTICE.md lists it. It is here, beside the one component that draws it, in this view
   * bundle, and not in the registry, a startup script every folder's first paint fetches,
   * where it cost 92 compressed bytes (devtools/check_startup_scripts.py, 2026-11-16).
   */
  const PERSON_GLYPH = // Lucide `circle-user-round`
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"' +
    ' stroke-linecap="round" stroke-linejoin="round">' +
    '<path d="M17.925 20.056a6 6 0 0 0-11.851.001"/><circle cx="12" cy="11" r="4"/>' +
    '<circle cx="12" cy="12" r="10"/></svg>';

  function personGlyph() {
    return PERSON_GLYPH;
  }

  const AVATAR_ALLOWED_HOSTS = new Set(["avatars.githubusercontent.com"]);

  /**
   * Validate an avatar URL against the explicit HTTPS avatar host allowlist, rejecting
   * non-HTTPS schemes, embedded credentials, whitespace, control characters, and arbitrary
   * external hosts.
   *
   * @param {unknown} raw
   * @returns {string | null}
   */
  function safeAvatarUrl(raw) {
    if (typeof raw !== "string" || !raw || /[\s\p{Cc}]/u.test(raw)) {
      return null;
    }
    try {
      const parsed = new URL(raw);
      if (
        parsed.protocol !== "https:" ||
        parsed.port !== "" ||
        parsed.username !== "" ||
        parsed.password !== "" ||
        !AVATAR_ALLOWED_HOSTS.has(parsed.hostname.toLowerCase())
      ) {
        return null;
      }
      return parsed.href;
    } catch {
      return null;
    }
  }

  function blocksRemoteAvatars() {
    return (
      global.METABROWSER_SETTINGS?.BLOCK_REMOTE_IMAGES === true ||
      global.navigator?.onLine === false
    );
  }

  /**
   * A person, as every page draws one (docs/design-system.md, "Actor Identity"): an
   * avatar's box, then the bold name in the shell's person-name primitive, `.actor-name`.
   * The box is `--actor-avatar-size` square from first paint whatever it holds, so the name
   * starts in one place with an avatar or without one, and an avatar that arrives later or
   * fails moves nothing. It holds the avatar where the caller has one, and the shell's
   * neutral person glyph where it has none; an avatar that fails to load gives its box to
   * the glyph.
   *
   * `avatar` is an https address on the explicit avatar host allowlist
   * (`avatars.githubusercontent.com`, matching `capabilities.py`'s `untrusted_shell_csp` and
   * `github/avatars.py`); anything else draws the glyph. The image says nothing the name
   * beside it does not, so its text is empty, and it sends no referrer and no credentials,
   * its size and privacy attributes set before its `src`. Requested in anonymous CORS mode,
   * it loads only from an allowed host that sends `Access-Control-Allow-Origin`; any other
   * image shows the glyph.
   * When it loads is its placement's, lazy unless the caller asks for eager
   * (docs/design-system.md, "A Repaint Keeps Its Images"). `placeholder: false` draws no box
   * for a person with no avatar, for a dense list row whose avatar comes with its row.
   * `iconOnly: true` draws only the avatar's box (always kept even if `placeholder` is false)
   * with no visible `.actor-name`, carrying a non-empty `name` as the icon's accessible label
   * (`role="img"` and `aria-label`, never a tooltip attribute) and marking an unnamed icon
   * `aria-hidden="true"`.
   *
   * @param {string} name
   * @param {{avatar?: string | null, loading?: "lazy" | "eager", className?: string,
   *   nameClass?: string, placeholder?: boolean, avatarSize?: number,
   *   iconOnly?: boolean}} [options]
   * @returns {HTMLElement}
   */
  function actorIdentity(name, options = {}) {
    const iconOnly = options.iconOnly === true;
    const identity = document.createElement("span");
    identity.className = `actor-identity${iconOnly ? " actor-identity-icon-only" : ""}${options.className ? ` ${options.className}` : ""}`;
    const labelText = String(name ?? "").trim();
    if (iconOnly) {
      if (labelText) {
        identity.setAttribute("role", "img");
        identity.setAttribute("aria-label", labelText);
      } else {
        identity.setAttribute("aria-hidden", "true");
      }
    }
    const validAvatar = safeAvatarUrl(options.avatar);
    const avatar = validAvatar !== null && !blocksRemoteAvatars() ? validAvatar : null;
    const avatarSize =
      typeof options.avatarSize === "number" &&
      Number.isFinite(options.avatarSize) &&
      options.avatarSize > 0
        ? String(Math.round(options.avatarSize))
        : "18";
    if (iconOnly || validAvatar !== null || options.placeholder !== false) {
      const box = document.createElement("span");
      box.className = "actor-avatar";
      box.setAttribute("aria-hidden", "true");
      if (avatar === null) {
        box.innerHTML = personGlyph();
      } else {
        const image = document.createElement("img");
        image.className = "actor-avatar-image";
        for (const [attribute, value] of Object.entries({
          alt: "",
          width: avatarSize,
          height: avatarSize,
          loading: options.loading === "eager" ? "eager" : "lazy",
          decoding: "async",
          fetchpriority: "low",
          crossorigin: "anonymous",
          referrerpolicy: "no-referrer",
        })) {
          image.setAttribute(attribute, value);
        }
        image.addEventListener(
          "error",
          () => {
            box.replaceChildren();
            box.innerHTML = personGlyph();
          },
          { once: true },
        );
        image.setAttribute("src", avatar);
        box.append(image);
      }
      identity.append(box);
    }
    if (!iconOnly) {
      const label = document.createElement("strong");
      label.className = `actor-name${options.nameClass ? ` ${options.nameClass}` : ""}`;
      label.textContent = name;
      identity.append(label);
    }
    return identity;
  }

  /**
   * The same identity as markup, for a view that writes its markup as text, as the Git
   * panel's commit summary and hover tooltip do: the box with a validated avatar image or
   * the person glyph, then the bold name (or icon-only when `iconOnly: true`, carrying a
   * non-empty `name` in `role="img"` and `aria-label`).
   *
   * @param {string} name
   * @param {{avatar?: string | null, loading?: "lazy" | "eager", className?: string,
   *   nameClass?: string, avatarSize?: number, iconOnly?: boolean}} [options]
   * @returns {string}
   */
  function actorIdentityHtml(name, options = {}) {
    const iconOnly = options.iconOnly === true;
    const validAvatar = safeAvatarUrl(options.avatar);
    const avatar = validAvatar !== null && !blocksRemoteAvatars() ? validAvatar : null;
    const avatarSize =
      typeof options.avatarSize === "number" &&
      Number.isFinite(options.avatarSize) &&
      options.avatarSize > 0
        ? String(Math.round(options.avatarSize))
        : "18";
    const loading = options.loading === "eager" ? "eager" : "lazy";
    const boxInner =
      avatar === null
        ? personGlyph()
        : `<img class="actor-avatar-image" alt="" width="${avatarSize}" height="${avatarSize}"` +
          ` loading="${loading}" decoding="async" fetchpriority="low" crossorigin="anonymous"` +
          ` referrerpolicy="no-referrer" src="${escapeHtml(avatar)}">`;
    const classes = `actor-identity${iconOnly ? " actor-identity-icon-only" : ""}${options.className ? ` ${escapeHtml(options.className)}` : ""}`;
    const labelText = String(name ?? "").trim();
    const identityAttrs = iconOnly
      ? labelText
        ? ` role="img" aria-label="${escapeHtml(labelText)}"`
        : ' aria-hidden="true"'
      : "";
    const nameHtml = iconOnly
      ? ""
      : `<strong class="actor-name${options.nameClass ? ` ${escapeHtml(options.nameClass)}` : ""}">` +
        `${escapeHtml(name)}</strong>`;
    return (
      `<span class="${classes}"${identityAttrs}>` +
      `<span class="actor-avatar" aria-hidden="true">${boxInner}</span>` +
      `${nameHtml}</span>`
    );
  }

  // A drawn age, the shell's one builder (`MetabrowserFormatters.ageLabel` in formatters.js):
  // its label in its freshness class, which alone sets its ink, after the call site's own
  // class, which places it (docs/design-system.md, "Age"). A plugin draws every age it shows
  // with these, so none can be drawn without its ink.

  /**
   * An age as an element, empty where the time is not known.
   * @param {number | null | undefined} secondsSinceEpoch
   * @param {MetabrowserAgeLabelOptions} [options]
   * @returns {HTMLSpanElement}
   */
  function ageLabel(secondsSinceEpoch, options) {
    return global.MetabrowserFormatters.ageLabel(global.document, secondsSinceEpoch, options);
  }

  /**
   * An age as markup, or "" where the time is not known.
   * @param {number | null | undefined} secondsSinceEpoch
   * @param {MetabrowserAgeLabelOptions} [options]
   * @returns {string}
   */
  function ageLabelHtml(secondsSinceEpoch, options) {
    return global.MetabrowserFormatters.ageLabelHtml(secondsSinceEpoch, options);
  }

  // A freshness class is one of the stylesheet's age-* classes, and a call site's own class
  // ends in "-age" instead; tests/test_age_single_source.py holds both, so telling an age again
  // can swap its freshness class and keep every other. Not a startup script's: only a view
  // that keeps its ages tells them again, and the startup scripts' budget had no room for it.
  const FRESHNESS_CLASS = /^age-/;

  /**
   * Tell a drawn age as of now, as a ticking or kept view does: its label, and its freshness
   * class in place of the one it had, its other classes kept. Returns its label.
   * @param {Element} element
   * @param {number | null | undefined} secondsSinceEpoch
   * @param {MetabrowserAgeOptions} [options]
   * @returns {string}
   */
  function retellAge(element, secondsSinceEpoch, options) {
    const parts = global.MetabrowserFormatters.ageParts(Number(secondsSinceEpoch) || 0, options);
    global.MetabrowserFormatters.setAgeContent(element, parts, global.document);
    const had = element.getAttribute("class") ?? "";
    const kept = had.split(/\s+/).filter((name) => name !== "" && !FRESHNESS_CLASS.test(name));
    const wanted = [...kept, parts.className].filter(Boolean).join(" ");
    if (had !== wanted) {
      element.setAttribute("class", wanted);
    }
    return parts.label;
  }

  /**
   * An age's freshness tier, "sec" … "old", as a treemap's fill reads it, or null where the
   * time is not known: the drawn age's own tier, so a fill and a label never disagree.
   * @param {unknown} mtimeSeconds
   * @returns {MetabrowserAgeBucket | null}
   */
  function ageBucket(mtimeSeconds) {
    if (typeof mtimeSeconds !== "number") {
      return null;
    }
    const { className } = global.MetabrowserFormatters.age(mtimeSeconds);
    return className === "" ? null : /** @type {MetabrowserAgeBucket} */ (className.slice(4));
  }

  const HIGHLIGHT_TOKEN_CLASS_RE = /^[A-Za-z_][A-Za-z0-9_-]*$/;
  /** @type {Readonly<Record<string, string>>} */
  const HIGHLIGHT_ENTITIES = Object.freeze({
    "&amp;": "&",
    "&lt;": "<",
    "&gt;": ">",
    "&quot;": '"',
    "&#x27;": "'",
  });
  /** @type {TextEncoder | null} */
  let syntaxTextEncoder = null;
  /** @param {boolean} flow */
  function yamlKeyVariants(flow) {
    const flowPunctuation = flow ? String.raw`,\[\]{}` : "";
    const separation = String.raw`[ \t${flowPunctuation}]|$`;
    const nonSeparator = String.raw`[^\s${flowPunctuation}]`;
    const plainFirst = String.raw`[^\s,\[\]{}#&*!|>'"%@\x60?:-]`;
    const plainPart = String.raw`[^\s:#${flowPunctuation}]`;
    const plainStart = `(?:${plainFirst}|[?:-](?=${nonSeparator}))`;
    const plain = String.raw`${plainStart}(?:[ \t]*(?:${plainPart}|:(?=${nonSeparator}))|(?<![ \t])#)*`;

    // A flow entry can follow comments or an explicit-key marker, and a
    // key can carry a tag and an anchor in either order.
    const flowGap = String.raw`(?:\s|#[^\r\n]*[\r\n])*`;
    const flowProperty = String.raw`(?:!<[^>\r\n]+>|!(?!<)[^\s${flowPunctuation}]*|&[^\s${flowPunctuation}]+)(?=\s)`;
    const entry = flow
      ? String.raw`(?<=[{[,]${flowGap}(?:\?(?=\s)${flowGap})?(?:${flowProperty}${flowGap}){0,2})`
      : String.raw`(?<=^\uFEFF?[ \t]*(?:(?:[?-]|[!&]\S+)[ \t]+)*)`;

    // Check the key's first character before looking back at indentation.
    // A quoted flow key can touch its value. Plain keys still need a
    // separator so a scalar such as foo:true keeps its meaning.
    const quotedSeparator = flow ? "" : `(?=${separation})`;
    return [
      { begin: String.raw`(?=${plainStart})${entry}${plain}[ \t]*:(?=${separation})` },
      { begin: String.raw`(?=")${entry}"(?:\\[^\r\n]|[^"\\\r\n])*"[ \t]*:${quotedSeparator}` },
      { begin: String.raw`(?=')${entry}'(?:''|[^'\r\n])*'[ \t]*:${quotedSeparator}` },
    ];
  }

  // Highlight.js 11.9 shares its ASCII key mode between block and flow
  // collections. Extend the two contexts separately before they compile.
  function registerYamlKeys() {
    const highlighter = global.hljs;
    if (
      typeof highlighter?.getLanguage !== "function" ||
      typeof highlighter.registerLanguage !== "function"
    ) {
      return;
    }
    /** @typedef {{
     *   className?: string, scope?: string, variants?: Array<{begin: string}>, contains?: YamlMode[]
     * }} YamlMode */
    /** @typedef {Record<string, unknown> & {contains: YamlMode[]}} YamlGrammar */
    const yaml = /** @type {{rawDefinition?: () => YamlGrammar} | undefined} */ (
      highlighter.getLanguage("yaml")
    );
    if (typeof yaml?.rawDefinition !== "function") {
      return;
    }
    // Autodetection may have compiled the previous definition already.
    const yamlDefinition = yaml.rawDefinition;
    highlighter.registerLanguage("yaml", () => {
      const grammar = yamlDefinition();
      const block = grammar.contains.find(
        (mode) => mode.className === "attr" || mode.scope === "attr",
      );
      if (block) {
        const flow = { ...block, variants: yamlKeyVariants(true) };
        // The two flow collections use one entry mode. Swap its key mode
        // without changing the surrounding quoting and value rules.
        for (const collection of grammar.contains) {
          for (const entry of collection.contains ?? []) {
            const index = entry.contains?.indexOf(block) ?? -1;
            if (entry.contains && index >= 0) {
              entry.contains[index] = flow;
            }
          }
        }
        block.variants = yamlKeyVariants(false);
      }
      return grammar;
    });
    global.removeEventListener?.("metabrowser:optional-asset-loaded", registerYamlKeys);
  }
  global.addEventListener?.("metabrowser:optional-asset-loaded", registerYamlKeys);
  registerYamlKeys();

  // The shell leaves the terminal flag behind for view helpers that arrive later.
  let syntaxAssetsSettled = global.METABROWSER_OPTIONAL_ASSETS_SETTLED === true;
  if (typeof global.addEventListener === "function") {
    global.addEventListener("metabrowser:optional-assets-loaded", () => {
      syntaxAssetsSettled = true;
    });
  }

  function syntaxHighlightMaxBytes() {
    const configured = Number(
      /** @type {{SYNTAX_HIGHLIGHT_MAX_BYTES?: unknown} | undefined} */ (
        global.METABROWSER_SETTINGS
      )?.SYNTAX_HIGHLIGHT_MAX_BYTES,
    );
    return Number.isFinite(configured) && configured >= 0 ? configured : 0;
  }

  /** @param {string} value */
  function utf8ByteLength(value) {
    syntaxTextEncoder ??= new global.TextEncoder();
    return syntaxTextEncoder.encode(value).byteLength;
  }

  /**
   * Record one safe plain-text fallback without making diagnostics part of
   * the syntax service's correctness path. Labels are fixed-cardinality and
   * metadata never includes source text.
   * @param {"over_limit" | "no_grammar" | "markup_rejected" | "lexer_threw" | "timeout"} reason
   * @param {string} language
   * @param {number} inputBytes
   */
  function recordSyntaxFallback(reason, language, inputBytes) {
    const recorder = global.metabrowser?.perf;
    if (typeof recorder?.measure !== "function") {
      return;
    }
    try {
      recorder.measure(`syntaxHighlight:fallback:${reason}`, () => undefined, {
        input_bytes: inputBytes,
        language: String(language).slice(0, 80),
      });
    } catch (_diagnosticError) {
      // Plain-text fallback must remain safe when an injected profiler fails.
    }
  }

  /** @param {string} language */
  function syntaxGrammarReady(language) {
    return (
      typeof global.hljs?.highlight === "function" &&
      typeof global.hljs?.getLanguage === "function" &&
      Boolean(global.hljs.getLanguage(language))
    );
  }

  function syntaxAbortError() {
    return new global.DOMException("Syntax highlighting was aborted.", "AbortError");
  }

  /**
   * Wait for a requested grammar or the terminal optional-asset event.
   * @param {string} language
   * @param {AbortSignal | undefined} signal
   * @returns {Promise<boolean>}
   */
  function waitForSyntaxAssets(language, signal) {
    if (signal?.aborted) {
      return Promise.reject(syntaxAbortError());
    }
    if (syntaxGrammarReady(language)) {
      return Promise.resolve(true);
    }
    if (syntaxAssetsSettled || typeof global.addEventListener !== "function") {
      return Promise.resolve(false);
    }
    return new Promise((resolve, reject) => {
      function cleanup() {
        global.removeEventListener("metabrowser:optional-asset-loaded", onAsset);
        global.removeEventListener("metabrowser:optional-assets-loaded", onTerminal);
        signal?.removeEventListener("abort", onAbort);
      }
      function onAsset() {
        if (syntaxGrammarReady(language)) {
          cleanup();
          resolve(true);
        }
      }
      function onTerminal() {
        cleanup();
        resolve(syntaxGrammarReady(language));
      }
      function onAbort() {
        cleanup();
        reject(syntaxAbortError());
      }
      global.addEventListener("metabrowser:optional-asset-loaded", onAsset);
      global.addEventListener("metabrowser:optional-assets-loaded", onTerminal);
      signal?.addEventListener("abort", onAbort, { once: true });
    });
  }

  /** @param {Record<string, any> | null | undefined} data */
  function isLargeTextPreview(data) {
    if (!data) {
      return false;
    }
    if (data.highlight_disabled) {
      return true;
    }
    if (typeof data.content === "string") {
      return utf8ByteLength(data.content) > syntaxHighlightMaxBytes();
    }
    const size = Number(data.size);
    return Number.isFinite(size) && size >= 0 && size > syntaxHighlightMaxBytes();
  }

  /**
   * Convert Highlight.js's constrained markup to token data without an HTML parser.
   * @param {string} markup
   * @returns {MetabrowserSyntaxTokenLines | null}
   */
  function scanHighlightMarkup(markup) {
    /** @type {MetabrowserSyntaxTokenLines} */
    const lines = [[]];
    /** @type {string[][]} */
    const classStack = [];
    let offset = 0;

    /** @param {string} text */
    function appendText(text) {
      if (text.length === 0) {
        return;
      }
      const classes = classStack.flat();
      const line = lines[lines.length - 1];
      const previous = line[line.length - 1];
      if (
        previous &&
        previous.classes.length === classes.length &&
        previous.classes.every((name, index) => name === classes[index])
      ) {
        previous.text += text;
      } else {
        line.push({ classes, text });
      }
    }

    while (offset < markup.length) {
      if (markup.startsWith("</span>", offset)) {
        if (classStack.length === 0) {
          return null;
        }
        classStack.pop();
        offset += "</span>".length;
        continue;
      }
      if (markup.startsWith('<span class="', offset)) {
        const end = markup.indexOf('">', offset);
        if (end < 0) {
          return null;
        }
        const opening = markup.slice(offset, end + 2);
        const match = /^<span class="([^"]+)">$/.exec(opening);
        const classes = match?.[1].split(" ") ?? [];
        if (
          classes.length === 0 ||
          !classes.some((name) => name.startsWith("hljs-") || name.startsWith("language-")) ||
          !classes.every((name) => HIGHLIGHT_TOKEN_CLASS_RE.test(name))
        ) {
          return null;
        }
        classStack.push(classes);
        offset = end + 2;
        continue;
      }
      const character = markup[offset];
      if (character === "<") {
        return null;
      }
      if (character === "&") {
        const end = markup.indexOf(";", offset);
        if (end < 0) {
          return null;
        }
        const entity = markup.slice(offset, end + 1);
        const decoded = HIGHLIGHT_ENTITIES[entity];
        if (decoded === undefined) {
          return null;
        }
        appendText(decoded);
        offset = end + 1;
        continue;
      }
      if (character === "\n") {
        lines.push([]);
        offset += 1;
        continue;
      }
      let end = offset + 1;
      while (end < markup.length && !"<&\n".includes(markup[end])) {
        end += 1;
      }
      appendText(markup.slice(offset, end));
      offset = end;
    }
    return classStack.length === 0 ? lines : null;
  }

  /**
   * Minimum UTF-8 byte size for routing syntax highlighting to the shared classic
   * Web Worker (`static/syntax-worker.js`). Below 4 KiB main-thread Highlight.js
   * completes in < 2 ms without postMessage overhead; above it (up to the 512 KiB
   * highlight cutoff, where `static/app.js` measured 233–245 ms synchronously),
   * highlighting runs completely off the main thread.
   */
  const SYNTAX_WORKER_MIN_BYTES = 4 * 1024;
  /** Safety timeout per active worker highlight so a stalled worker never blocks the queue. */
  const SYNTAX_WORKER_TIMEOUT_MS = 10_000;
  const ENCODED_TRAVERSAL_RE = /%2e|%2f|%5c/i;
  /** Minimum reserved gutter digits for truncated files (covers up to 999,999 lines). */
  const MIN_TRUNCATED_GUTTER_DIGITS = 6;
  /** Maximum reserved gutter digits (matches the 9-digit `#L` anchor grammar). */
  const MAX_GUTTER_DIGITS = 9;

  /**
   * Create a tagged TimeoutError so callers distinguish worker timeouts from
   * worker unavailability and never re-run a timed-out grammar on the main thread.
   * @returns {Error}
   */
  function syntaxTimeoutError() {
    const error = new Error("Syntax worker timed out");
    error.name = "TimeoutError";
    return error;
  }

  /**
   * Validate a same-origin `/static/*.js` asset URL for the syntax worker,
   * rejecting opaque origins, protocol-relative URLs, and path traversal.
   * @param {unknown} rawUrl
   * @returns {string}
   */
  function validatedStaticWorkerUrl(rawUrl) {
    if (
      typeof rawUrl !== "string" ||
      !rawUrl ||
      rawUrl.startsWith("//") ||
      ENCODED_TRAVERSAL_RE.test(rawUrl)
    ) {
      return "";
    }
    const rawOrigin = global.location?.origin;
    if (rawOrigin === "null") {
      return "";
    }
    const origin = typeof rawOrigin === "string" && rawOrigin ? rawOrigin : "";
    if (!origin && !rawUrl.startsWith("/static/")) {
      return "";
    }
    const base = origin ? `${origin}/` : "http://localhost/";
    let parsed;
    try {
      parsed = new global.URL(rawUrl, base);
    } catch {
      return "";
    }
    if (origin && parsed.origin !== origin) {
      return "";
    }
    if (
      !parsed.pathname.startsWith("/static/") ||
      !parsed.pathname.endsWith(".js") ||
      parsed.pathname.includes("..")
    ) {
      return "";
    }
    return origin ? parsed.href : `${parsed.pathname}${parsed.search}`;
  }

  /**
   * Resolve the shell-published stamped Highlight.js runtime and grammar script URLs
   * for `syntax-worker.js` from `window.METABROWSER_SYNTAX_SCRIPT_ASSETS`,
   * decoupling worker imports from any future DOM-touching optional scripts.
   * @returns {string[]}
   */
  function defaultSyntaxWorkerScriptUrls() {
    const sourceEntries = Array.isArray(global.METABROWSER_SYNTAX_SCRIPT_ASSETS)
      ? global.METABROWSER_SYNTAX_SCRIPT_ASSETS
      : global.METABROWSER_OPTIONAL_SCRIPT_ASSETS;
    if (!Array.isArray(sourceEntries)) {
      return [];
    }
    /** @type {string[]} */
    const urls = [];
    for (const entry of sourceEntries) {
      const src =
        typeof entry === "string"
          ? entry
          : entry && typeof entry === "object" && typeof entry.src === "string"
            ? entry.src
            : "";
      const valid = validatedStaticWorkerUrl(src);
      if (valid) {
        urls.push(valid);
      }
    }
    return urls;
  }

  /**
   * @typedef {
   *   | { ok: true, lines: MetabrowserSyntaxTokenLines }
   *   | { ok: false, reason: "no_grammar" | "markup_rejected" | "lexer_threw" }
   * } SyntaxWorkerTokensOutcome
   * @typedef {
   *   | { ok: true, html: string, language: string }
   *   | { ok: false, reason: "no_grammar" | "markup_rejected" | "lexer_threw" }
   * } SyntaxWorkerHtmlOutcome
   * @typedef {{
   *   abort: () => void,
   *   id: number,
   *   op: "highlight-tokens" | "highlight-html",
   *   payload: unknown,
   *   reject: (reason: unknown) => void,
   *   resolve: (value: unknown) => void,
   *   signal?: AbortSignal,
   * }} SyntaxWorkerRequest
   */

  /**
   * Create a lazy single-in-flight classic Web Worker client for Highlight.js.
   *
   * Mirrors `markdown-worker-client.js`: lazy construction on the first request,
   * FIFO dispatch, generation-checked event handlers, abort-by-termination for an
   * active synchronous highlight, per-request timeout protection, and fatal
   * failure latching so callers fall back cleanly to main-thread Highlight.js.
   *
   * @param {{
   *   workerUrl?: string,
   *   scriptUrls?: ReadonlyArray<string>,
   *   WorkerConstructor?: typeof Worker,
   *   timeoutMs?: number,
   * }=} options
   */
  function createSyntaxWorkerClient(options = {}) {
    const rawWorkerUrl =
      options.workerUrl ?? global.METABROWSER_ASSET_BUNDLES?.["syntax-worker"]?.[0]?.src ?? "";
    const workerUrl = validatedStaticWorkerUrl(rawWorkerUrl);
    const scriptUrls = (options.scriptUrls ?? defaultSyntaxWorkerScriptUrls())
      .map((entry) => validatedStaticWorkerUrl(entry))
      .filter(Boolean);
    const WorkerCtor = options.WorkerConstructor ?? global.Worker;
    const timeoutMs =
      typeof options.timeoutMs === "number" &&
      Number.isFinite(options.timeoutMs) &&
      options.timeoutMs > 0
        ? options.timeoutMs
        : SYNTAX_WORKER_TIMEOUT_MS;

    let sequence = 0;
    let disposed = false;
    /** @type {Error | null} */
    let fatalError = null;
    /** @type {Worker | null} */
    let worker = null;
    let workerGeneration = 0;
    /** @type {SyntaxWorkerRequest | null} */
    let active = null;
    /** @type {ReturnType<typeof setTimeout> | null} */
    let activeTimer = null;
    /** @type {SyntaxWorkerRequest[]} */
    const queue = [];

    function clearActiveTimer() {
      if (activeTimer !== null) {
        global.clearTimeout(activeTimer);
        activeTimer = null;
      }
    }

    /** @param {SyntaxWorkerRequest} request */
    function detachAbort(request) {
      request.signal?.removeEventListener("abort", request.abort);
    }

    function drainRequests() {
      const requests = [...(active ? [active] : []), ...queue];
      active = null;
      queue.length = 0;
      clearActiveTimer();
      return requests;
    }

    function terminateWorker() {
      workerGeneration += 1;
      const current = worker;
      worker = null;
      try {
        current?.terminate();
      } catch {
        // Ignore termination failures on an already-closed worker.
      }
    }

    /** @param {Error} error */
    function fail(error) {
      if (fatalError || disposed) {
        return;
      }
      fatalError = error;
      terminateWorker();
      for (const request of drainRequests()) {
        detachAbort(request);
        request.reject(error);
      }
    }

    function ensureWorker() {
      if (worker) {
        return worker;
      }
      if (typeof WorkerCtor !== "function" || !workerUrl || scriptUrls.length === 0) {
        throw new Error("Syntax worker unavailable");
      }
      let created;
      try {
        created = new WorkerCtor(workerUrl);
      } catch (error) {
        const failure = error instanceof Error ? error : new Error("Syntax worker init failed");
        fail(failure);
        throw failure;
      }
      worker = created;
      workerGeneration += 1;
      const generation = workerGeneration;
      created.onmessage = (event) => {
        if (worker === created && workerGeneration === generation) {
          handleMessage(event);
        }
      };
      created.onerror = () => {
        if (worker === created && workerGeneration === generation) {
          fail(new Error("Syntax worker failed"));
        }
      };
      created.onmessageerror = () => {
        if (worker === created && workerGeneration === generation) {
          fail(new Error("Syntax worker message error"));
        }
      };
      created.postMessage({ id: 0, op: "init", payload: { scripts: scriptUrls } });
      return created;
    }

    /** @param {MessageEvent} event */
    function handleMessage(event) {
      const message = event?.data;
      if (!message || typeof message !== "object") {
        fail(new Error("Syntax worker protocol error"));
        return;
      }
      if (message.fatal === true) {
        fail(new Error("Syntax worker fatal error"));
        return;
      }
      if (!active || message.id !== active.id || !("result" in message)) {
        fail(new Error("Syntax worker protocol error"));
        return;
      }
      const request = active;
      active = null;
      clearActiveTimer();
      detachAbort(request);
      request.resolve(message.result);
      pump();
    }

    function pump() {
      while (!disposed && !fatalError && !active && queue.length > 0) {
        const request = queue.shift();
        if (!request) {
          return;
        }
        if (request.signal?.aborted) {
          detachAbort(request);
          request.reject(syntaxAbortError());
          continue;
        }
        active = request;
        activeTimer = global.setTimeout(() => {
          if (active !== request || disposed) {
            return;
          }
          active = null;
          clearActiveTimer();
          detachAbort(request);
          terminateWorker();
          request.reject(syntaxTimeoutError());
          pump();
        }, timeoutMs);
        try {
          const currentWorker = ensureWorker();
          currentWorker.postMessage({ id: request.id, op: request.op, payload: request.payload });
        } catch (error) {
          const failure = error instanceof Error ? error : new Error("Syntax worker post failed");
          if (!fatalError) {
            fail(failure);
          }
        }
      }
    }

    /** @param {SyntaxWorkerRequest} request */
    function abortRequest(request) {
      if (active === request) {
        active = null;
        clearActiveTimer();
        detachAbort(request);
        request.reject(syntaxAbortError());
        terminateWorker();
        pump();
        return;
      }
      const index = queue.indexOf(request);
      if (index === -1) {
        return;
      }
      queue.splice(index, 1);
      detachAbort(request);
      request.reject(syntaxAbortError());
    }

    function isAvailable() {
      return (
        !disposed &&
        fatalError === null &&
        typeof WorkerCtor === "function" &&
        workerUrl.length > 0 &&
        scriptUrls.length > 0
      );
    }

    /**
     * @param {"highlight-tokens" | "highlight-html"} op
     * @param {unknown} payload
     * @param {{ signal?: AbortSignal }=} requestOptions
     * @returns {Promise<unknown>}
     */
    function run(op, payload, requestOptions = {}) {
      if (requestOptions.signal?.aborted) {
        return Promise.reject(syntaxAbortError());
      }
      if (disposed) {
        return Promise.reject(syntaxAbortError());
      }
      if (fatalError) {
        return Promise.reject(fatalError);
      }
      if (!isAvailable()) {
        return Promise.reject(new Error("Syntax worker unavailable"));
      }
      sequence += 1;
      return new Promise((resolve, reject) => {
        /** @type {SyntaxWorkerRequest} */
        const request = {
          abort: () => abortRequest(request),
          id: sequence,
          op,
          payload,
          reject,
          resolve,
          signal: requestOptions.signal,
        };
        request.signal?.addEventListener("abort", request.abort, { once: true });
        queue.push(request);
        pump();
      });
    }

    return Object.freeze({
      isAvailable,
      failed() {
        return fatalError !== null;
      },
      dispose() {
        if (disposed) {
          return;
        }
        disposed = true;
        terminateWorker();
        const reason = syntaxAbortError();
        for (const request of drainRequests()) {
          detachAbort(request);
          request.reject(reason);
        }
      },
      /**
       * @param {string} source
       * @param {string} language
       * @param {{ signal?: AbortSignal }=} requestOptions
       * @returns {Promise<SyntaxWorkerTokensOutcome>}
       */
      highlightTokens(source, language, requestOptions = {}) {
        return /** @type {Promise<SyntaxWorkerTokensOutcome>} */ (
          run("highlight-tokens", { source, language }, requestOptions)
        );
      },
      /**
       * @param {string} source
       * @param {string} classNames
       * @param {{ signal?: AbortSignal }=} requestOptions
       * @returns {Promise<SyntaxWorkerHtmlOutcome>}
       */
      highlightHtml(source, classNames, requestOptions = {}) {
        return /** @type {Promise<SyntaxWorkerHtmlOutcome>} */ (
          run("highlight-html", { source, classNames }, requestOptions)
        );
      },
    });
  }

  /** @type {ReturnType<typeof createSyntaxWorkerClient> | null} */
  let sharedSyntaxWorkerClient = null;

  function sharedSyntaxWorker() {
    if (!sharedSyntaxWorkerClient) {
      sharedSyntaxWorkerClient = createSyntaxWorkerClient();
    }
    return sharedSyntaxWorkerClient;
  }

  /**
   * Whether *source* exceeds the configured UTF-8 syntax-highlighting byte cutoff.
   * Uses UTF-16 length bounds to avoid encoding short ASCII strings unnecessarily.
   * @param {string} source
   * @param {number} [inputBytes]
   * @returns {boolean}
   */
  function isSyntaxOverLimit(source, inputBytes) {
    const maxBytes = syntaxHighlightMaxBytes();
    if (typeof inputBytes === "number") {
      return inputBytes > maxBytes;
    }
    if (source.length > maxBytes) {
      return true;
    }
    // A UTF-16 code unit encodes to at most 3 UTF-8 bytes (or 4 per surrogate pair = 2/unit).
    if (source.length * 3 <= maxBytes) {
      return false;
    }
    return utf8ByteLength(source) > maxBytes;
  }

  /**
   * Whether *source* should be routed to the shared syntax worker.
   * Uses UTF-16 length as an O(1) lower bound before encoding multibyte strings.
   * @param {string} source
   * @param {number} [inputBytes]
   * @returns {boolean}
   */
  function shouldUseSyntaxWorker(source, inputBytes) {
    if (!sharedSyntaxWorker().isAvailable()) {
      return false;
    }
    const maxBytes = syntaxHighlightMaxBytes();
    if (typeof inputBytes === "number") {
      return inputBytes >= SYNTAX_WORKER_MIN_BYTES && inputBytes <= maxBytes;
    }
    if (source.length > maxBytes) {
      return false;
    }
    // A UTF-16 code unit encodes to at most 3 UTF-8 bytes (or 4 per surrogate pair = 2/unit).
    if (source.length * 3 < SYNTAX_WORKER_MIN_BYTES) {
      return false;
    }
    const bytes = utf8ByteLength(source);
    return bytes >= SYNTAX_WORKER_MIN_BYTES && bytes <= maxBytes;
  }

  global.MetabrowserSyntaxWorker = Object.freeze({
    MIN_BYTES: SYNTAX_WORKER_MIN_BYTES,
    MAX_BYTES: () => syntaxHighlightMaxBytes(),
    TIMEOUT_MS: SYNTAX_WORKER_TIMEOUT_MS,
    createClient: createSyntaxWorkerClient,
    isAvailable: () => sharedSyntaxWorker().isAvailable(),
    isOverLimit: isSyntaxOverLimit,
    shouldUseWorker: shouldUseSyntaxWorker,
    highlightTokens: (source, language, requestOptions) =>
      sharedSyntaxWorker().highlightTokens(source, language, requestOptions),
    highlightHtml: (source, classNames, requestOptions) =>
      sharedSyntaxWorker().highlightHtml(source, classNames, requestOptions),
  });

  /**
   * Highlight source through the host grammar registry and return DOM-free token lines.
   * Large inputs (>= SYNTAX_WORKER_MIN_BYTES) run off the main thread in the shared
   * classic syntax worker when available, with transparent main-thread fallback.
   * @param {string} source
   * @param {string} language
   * @param {{signal?: AbortSignal}} [options]
   * @returns {Promise<MetabrowserSyntaxTokenLines | null>}
   */
  async function highlightSyntax(source, language, options = {}) {
    if (options.signal?.aborted) {
      throw syntaxAbortError();
    }
    const inputBytes = utf8ByteLength(source);
    if (inputBytes > syntaxHighlightMaxBytes()) {
      recordSyntaxFallback("over_limit", language, inputBytes);
      return null;
    }
    if (shouldUseSyntaxWorker(source, inputBytes)) {
      try {
        const outcome = await sharedSyntaxWorker().highlightTokens(source, language, {
          signal: options.signal,
        });
        if (options.signal?.aborted) {
          throw syntaxAbortError();
        }
        if (outcome && outcome.ok === true && Array.isArray(outcome.lines)) {
          return outcome.lines;
        }
        if (outcome && outcome.ok === false && outcome.reason) {
          recordSyntaxFallback(outcome.reason, language, inputBytes);
          return null;
        }
      } catch (error) {
        if (
          options.signal?.aborted ||
          (error && typeof error === "object" && "name" in error && error.name === "AbortError")
        ) {
          throw syntaxAbortError();
        }
        if (
          error &&
          typeof error === "object" &&
          "name" in error &&
          error.name === "TimeoutError"
        ) {
          // Never re-run a grammar that hung the worker synchronously on the main thread.
          recordSyntaxFallback("timeout", language, inputBytes);
          return null;
        }
        // Worker unavailable or fatal init failure: fall through to main-thread hljs.
      }
    }
    if (!(await waitForSyntaxAssets(language, options.signal))) {
      recordSyntaxFallback("no_grammar", language, inputBytes);
      return null;
    }
    if (options.signal?.aborted) {
      throw syntaxAbortError();
    }
    try {
      const result = global.hljs.highlight(source, { language, ignoreIllegals: true });
      if (!result || typeof result.value !== "string") {
        recordSyntaxFallback("markup_rejected", language, inputBytes);
        return null;
      }
      const lines = scanHighlightMarkup(result.value);
      const sourceLines = source.split("\n");
      if (
        lines === null ||
        lines.length !== sourceLines.length ||
        lines.some((runs, index) => runs.map((run) => run.text).join("") !== sourceLines[index])
      ) {
        recordSyntaxFallback("markup_rejected", language, inputBytes);
        return null;
      }
      return lines;
    } catch (_error) {
      recordSyntaxFallback("lexer_threw", language, inputBytes);
      return null;
    }
  }

  /**
   * How much of a partially-loaded payload is showing, or null when it is
   * complete. One reading of the payload, so the banner, the footer control,
   * and the header readout cannot disagree about whether more remains.
   *
   * @param {Record<string, any> | null | undefined} data
   * @returns {{loaded: string, total: string} | null}
   */
  function textPreviewProgress(data) {
    if (!data) {
      return null;
    }
    const totalBytes = data.size_uncompressed || data.logical_size || data.size || 0;
    const bytesRead = data.bytes_read || data.content_bytes || 0;
    const truncated =
      !!data.content_truncated ||
      (typeof data.bytes_read === "number" && totalBytes > 0 && bytesRead < totalBytes);
    if (!truncated) {
      return null;
    }
    return { loaded: formatSize(bytesRead), total: formatSize(totalBytes) };
  }

  /**
   * The Load more control itself. Emitted at both ends of partial content —
   * see docs/design-system.md, "Continuing partial content": a reader who has
   * scrolled to the end of what loaded is exactly the reader who wants more,
   * and sending them back to the top to ask for it is the whole problem.
   *
   * @param {"top" | "bottom"} position
   * @param {string | null | undefined} action
   * @returns {string}
   */
  function loadMoreButtonHtml(position, action) {
    // `action: null` means the caller wires its own listener — a view that
    // tracks its own offsets cannot be continued by the shell's text loader.
    // Otherwise the SDK's delegated listener runs the registered action it names
    // as "name()": the shell's text loader by default. No inline handler is
    // written, so the page policy for an untrusted source needs none.
    const named = typeof action === "string" && action ? action : "loadMoreCurrentText()";
    const handler = action === null ? "" : ` data-mb-load-more="${escapeHtml(named)}"`;
    return (
      `<button class="btn metabrowser-load-more" type="button" data-position="${position}"` +
      `${handler}${delegateOwnerAttribute()}>` +
      "Load more</button>"
    );
  }

  /**
   * The shared partial-content notice.
   *
   * Every surface that says "this is only part of the file" is this box, in
   * core and in plugins alike — see docs/design-system.md, "Continuing partial
   * content". A use-site class rides along for querying and positioning, but
   * the message and its buttons move together when the view hides or replaces
   * the row. Only the message is inside the bordered notice.
   *
   * `showControl: false` states the condition without offering to continue —
   * for content that is partial and will stay partial, such as a file larger
   * than a view is willing to load. That is still a partial-content notice; a
   * reader who cannot see the whole file needs telling either way.
   *
   * @param {{loaded: string, total: string} | {readout: string}} progress
   * @param {"top" | "bottom"} position
   * @param {{useSiteClass?: string, action?: string | null, hidden?: boolean,
   *          label?: string, showControl?: boolean}} [options]
   * @returns {string}
   */
  function partialNoticeHtml(progress, position, options) {
    const useSiteClass = options?.useSiteClass ? ` ${options.useSiteClass}` : "";
    const hidden = options?.hidden ? " hidden" : "";
    const label = options?.label ?? "Partial file.";
    const readout =
      "readout" in progress ? progress.readout : `Showing ${progress.loaded} of ${progress.total}.`;
    const control =
      options?.showControl === false ? "" : loadMoreButtonHtml(position, options?.action);
    return (
      `<div class="notice-row partial-notice${useSiteClass}" data-position="${position}"${hidden}>` +
      // The progress figures live in their own element so a view that updates
      // in place can rewrite them without taking the label with them.
      `<div class="notice" data-severity="warning" role="status"><strong class="partial-notice-label">${escapeHtml(label)}</strong> ` +
      `<span class="partial-notice-readout">${escapeHtml(readout)}</span></div>` +
      control +
      "</div>"
    );
  }

  /**
   * Build an inline operational notice using the shell's shared `.notice-row` +
   * `.notice[data-severity]` primitive and at most one `.btn` primary action.
   *
   * @param {{
   *   severity?: "warning" | "error" | "neutral",
   *   text: string,
   *   actionLabel?: string | null,
   *   onAction?: (() => void) | null,
   *   linkLabel?: string | null,
   *   onLink?: (() => void) | null,
   *   doc?: Document,
   * }} options
   * @returns {HTMLDivElement}
   */
  function renderInlineNotice(options) {
    const doc = options.doc ?? document;
    const severity = options.severity ?? "warning";
    const row = doc.createElement("div");
    row.className = "notice-row";
    const box = doc.createElement("div");
    box.className = "notice";
    if (severity !== "neutral") {
      box.setAttribute("data-severity", severity);
    }
    box.setAttribute("role", severity === "error" ? "alert" : "status");
    box.append(doc.createTextNode(options.text));
    if (options.linkLabel && typeof options.onLink === "function") {
      const onLink = options.onLink;
      const link = doc.createElement("button");
      link.type = "button";
      link.className = "btn notice-inline-link";
      link.textContent = options.linkLabel;
      link.addEventListener("click", () => onLink());
      box.append(doc.createTextNode(" "), link);
    }
    row.append(box);
    if (options.actionLabel && typeof options.onAction === "function") {
      const onAction = options.onAction;
      const action = doc.createElement("button");
      action.type = "button";
      action.className = "btn";
      action.textContent = options.actionLabel;
      action.addEventListener("click", () => onAction());
      row.append(action);
    }
    return row;
  }

  /**
   * The partial-content banner, mounted before the content.
   *
   * @param {Record<string, any> | null | undefined} data
   * @returns {string}
   */
  function renderTextTruncationWarning(data) {
    const progress = textPreviewProgress(data);
    return progress
      ? partialNoticeHtml(progress, "top", {
          useSiteClass: "metabrowser-source-truncation-warning",
        })
      : "";
  }

  /**
   * Trailing companion to the banner, mounted after the content.
   *
   * @param {Record<string, any> | null | undefined} data
   * @returns {string}
   */
  function renderTextLoadMoreFooter(data) {
    const progress = textPreviewProgress(data);
    return progress
      ? partialNoticeHtml(progress, "bottom", { useSiteClass: "metabrowser-source-more-footer" })
      : "";
  }

  /** @param {string} innerHtml */
  function wrapWithCopy(innerHtml) {
    // A delegated click listener (installed once at SDK init) handles
    // .content-copy-btn clicks and copies the wrapped <code> text; no
    // inline handler is needed.
    return (
      '<div class="content-copy-wrap">' +
      '<button class="icon-btn icon-btn-reveal icon-btn-overlay content-copy-btn"' +
      ' type="button" data-mb-copy="wrap"' +
      delegateOwnerAttribute() +
      ' data-tip-text="Copy content" aria-label="Copy content">' +
      (global.MetabrowserIcons?.copy ?? "") +
      "</button>" +
      innerHtml +
      "</div>"
    );
  }

  /**
   * The server's syntax-language tables, which the settings type does not name.
   *
   * @typedef {{
   *   SYNTAX_LANGUAGE_BY_BASENAME?: Record<string, string>,
   *   SYNTAX_LANGUAGE_BY_EXTENSION?: Record<string, string>,
   * }} SyntaxLanguageSettings
   */

  function syntaxLanguageSettings() {
    const settings = /** @type {SyntaxLanguageSettings} */ (global.METABROWSER_SETTINGS || {});
    return settings;
  }

  /** @param {string} ext */
  function langForExtension(ext) {
    const languageByExtension = syntaxLanguageSettings().SYNTAX_LANGUAGE_BY_EXTENSION || {};
    return languageByExtension[ext || ""] || "";
  }

  /** @param {string} pathOrName @param {string} [ext] */
  function langForPath(pathOrName, ext = "") {
    const languageByBasename = syntaxLanguageSettings().SYNTAX_LANGUAGE_BY_BASENAME || {};
    const pathParts = String(pathOrName || "")
      .replaceAll("\\", "/")
      .split("/");
    let basename = (pathParts[pathParts.length - 1] || "").toLowerCase();
    for (const compressionSuffix of [".gz", ".zlib"]) {
      if (basename.endsWith(compressionSuffix)) {
        basename = basename.slice(0, -compressionSuffix.length);
        break;
      }
    }
    let logicalExtension = ext.toLowerCase();
    if (!logicalExtension) {
      const dot = basename.lastIndexOf(".");
      logicalExtension = dot > 0 ? basename.slice(dot) : "";
    }
    return languageByBasename[basename] || langForExtension(logicalExtension);
  }

  /**
   * Highlight an embedded Source block after it is mounted. The Markdown
   * compositor leaves KPress's server-highlighted code alone, so excerpts use
   * the same token service as diffs here.
   * @param {Element} code
   * @param {string} language
   * @param {AbortSignal | undefined} signal
   */
  async function highlightSourceExcerpt(code, language, signal) {
    try {
      const lines = await highlightSyntax(code.textContent ?? "", language, { signal });
      if (!lines || signal?.aborted || !code.isConnected || code.classList.contains("hljs")) {
        return;
      }
      const doc = code.ownerDocument;
      const rows = code.children;
      for (const [index, runs] of lines.entries()) {
        const row = rows[index];
        if (!row || !runs.some((run) => run.classes.length)) {
          continue;
        }
        const fragment = doc.createDocumentFragment();
        for (const run of runs) {
          if (run.classes.length === 0) {
            fragment.append(run.text);
          } else {
            const token = doc.createElement("span");
            token.className = run.classes.join(" ");
            token.textContent = run.text;
            fragment.append(token);
          }
        }
        row.replaceChildren(fragment);
      }
      code.classList.add("hljs");
    } catch (error) {
      if (!signal?.aborted) {
        console.warn("Could not highlight Source excerpt", error);
      }
    }
  }

  /**
   * Estimate the maximum line-number digit count for a truncated Source view so
   * `.source-line-numbers` can reserve its width up front via `--mb-gutter-digits`
   * and avoid a full-file WebKit reflow when Load more crosses 99,999 lines.
   *
   * @param {string} normalizedText
   * @param {Record<string, unknown>} data
   * @returns {number | null}
   */
  function expectedSourceGutterDigits(normalizedText, data) {
    const truncated = Boolean(data.content_truncated) || textPreviewProgress(data) !== null;
    if (!truncated) {
      return null;
    }
    const loadedLines = lineAnchors.countLines(normalizedText);
    let estimatedTotalLines = Math.max(1, loadedLines);
    const declaredLines = Number(data.total_lines);
    if (Number.isFinite(declaredLines) && declaredLines > estimatedTotalLines) {
      estimatedTotalLines = Math.ceil(declaredLines);
    }
    const totalBytes = Number(data.size_uncompressed || data.logical_size || data.size || 0);
    const bytesRead = Number(data.bytes_read || data.content_bytes || 0);
    if (
      Number.isFinite(totalBytes) &&
      Number.isFinite(bytesRead) &&
      totalBytes > bytesRead &&
      bytesRead > 0 &&
      loadedLines > 0
    ) {
      const extrapolated = Math.ceil(loadedLines * (totalBytes / bytesRead));
      if (Number.isFinite(extrapolated) && extrapolated > estimatedTotalLines) {
        estimatedTotalLines = extrapolated;
      }
    }
    return Math.min(
      MAX_GUTTER_DIGITS,
      Math.max(String(estimatedTotalLines).length, MIN_TRUNCATED_GUTTER_DIGITS),
    );
  }

  /**
   * Render the shared bounded Source surface used by generic text-like views.
   *
   * `options.parts` shows the text in consecutive code blocks under one gutter, each
   * highlighted in its own language, such as a Markdown file's YAML front matter and
   * its body. The parts must join to the content, and every part but the last must end
   * with a newline. The text shows as one block instead when the parts do not, when the
   * file is too large to highlight, and when only part of it is loaded, because Load
   * more appends to the one block.
   *
   * @param {HTMLElement} container
   * @param {Record<string, unknown> & {content?: string, ext?: string}} data
   * @param {{parts?: ReadonlyArray<Readonly<{text: string, language: string}>>, lineStart?: number, signal?: AbortSignal}} [options]
   */
  function renderSourceView(container, data, options = {}) {
    const truncationWarning = renderTextTruncationWarning(data);
    const loadMoreFooter = renderTextLoadMoreFooter(data);
    const content = typeof data.content === "string" ? data.content : "";
    const large = isLargeTextPreview(data);
    let languageClass = "plaintext no-highlight";
    if (!large) {
      const language = langForPath(
        typeof data.path === "string" ? data.path : "",
        typeof data.ext === "string" ? data.ext : "",
      );
      languageClass = language ? `language-${language}` : "plaintext";
    }
    // Line numbers and #L anchors are part of a Source view's first paint.
    // The HTML parser turns CR and CRLF into LF, so the gutter counts the same text.
    // Load more appends text nodes, which no parser reads, through the same function.
    const normalize = (/** @type {string} */ text) => lineAnchors.normalizeLineEndings(text);
    const text = normalize(content);
    // Each part starts on a line of its own, so every part but the last ends a line;
    // then the gutter's count of the whole text is the lines the parts show.
    const given = Array.isArray(options.parts) ? options.parts : [];
    const parts =
      !large &&
      !data.content_truncated &&
      given.length > 1 &&
      given.map((part) => normalize(part.text)).join("") === text &&
      given.slice(0, -1).every((part) => normalize(part.text).endsWith("\n"))
        ? given.map((part) => ({
            text: part.text,
            languageClass: /^[A-Za-z0-9_+-]+$/.test(part.language)
              ? `language-${part.language}`
              : "plaintext",
          }))
        : [{ text: content, languageClass }];
    const lineStart =
      options.lineStart !== undefined &&
      Number.isSafeInteger(options.lineStart) &&
      options.lineStart > 0
        ? options.lineStart
        : undefined;
    let nextLine = lineStart ?? 1;
    const codes = parts
      .map((part) => {
        const plain = normalize(part.text);
        const body =
          lineStart === undefined
            ? escapeHtml(plain)
            : plain
                .split("\n")
                .map((line, index, lines) =>
                  !line && index === lines.length - 1
                    ? ""
                    : `<span class="source-excerpt-line" data-line="${nextLine++}">${escapeHtml(line)}</span>`,
                )
                .join("\n");
        return `<code class="${part.languageClass}">${body}</code>`;
      })
      .join("");
    // Copy takes the first code element in the wrap, so several parts copy one payload.
    const payload =
      parts.length > 1
        ? `<code data-mb-copy-payload class="no-highlight" hidden>${escapeHtml(text)}</code>`
        : "";
    const code =
      lineStart === undefined
        ? `${payload}<pre class="code-block metabrowser-source-lines">${lineAnchors.gutterHtml(text)}${codes}</pre>`
        : `<pre class="code-block metabrowser-source-lines source-excerpt" style="--mb-excerpt-digits:${String(nextLine - 1).length}ch">${codes}</pre>`;
    container.classList.add("metabrowser-source-host");
    const gutterDigits = lineStart === undefined ? expectedSourceGutterDigits(text, data) : null;
    if (gutterDigits !== null) {
      container.style?.setProperty("--mb-gutter-digits", String(gutterDigits));
    } else {
      container.style?.removeProperty("--mb-gutter-digits");
    }
    container.innerHTML = truncationWarning + wrapWithCopy(code) + loadMoreFooter;
    if (lineStart !== undefined) {
      const exact = container.ownerDocument.createElement("code");
      exact.hidden = true;
      exact.setAttribute("data-mb-copy-payload", "");
      exact.textContent = content;
      container.querySelector(".content-copy-wrap")?.prepend(exact);
      const excerpt = container.querySelectorAll(".metabrowser-source-lines > code");
      for (const [index, block] of excerpt.entries()) {
        const syntax = parts[index]?.languageClass;
        if (syntax?.startsWith("language-")) {
          void highlightSourceExcerpt(block, syntax.slice("language-".length), options.signal);
        }
      }
      return;
    }
    // The shell's navigation takes the `replace` option the gutter passes; its
    // declared option type is the plugin-facing one, which does not name it.
    const navigation = /** @type {Parameters<typeof lineAnchors.mount>[1]["navigation"]} */ (
      /** @type {unknown} */ (global.MetabrowserNavigationRoute?.navigation ?? null)
    );
    lineAnchors.mount(container, {
      path: typeof data.path === "string" ? data.path : "",
      truncated: !!data.content_truncated,
      navigation,
    });
  }

  // Destination marks are view-phase presentation only: they grant no trust or URL
  // privileges. PR state stays with its plugin, which may supply a known icon.
  const githubHosts = new Set([
    "github.com",
    "www.github.com",
    "cli.github.com",
    "docs.github.com",
    "gist.github.com",
    "api.github.com",
  ]);
  const entityPath =
    /^\/[A-Za-z\d](?:[A-Za-z\d-]*[A-Za-z\d])?\/[A-Za-z\d_.-]+\/(issues|pull)\/[1-9]\d*(?:\/|$)/;
  /** @param {string | null} href @returns {"github" | "issue" | "pull" | null} */
  function githubDestination(href) {
    if (!href || /[\s\\]|\p{Cc}/u.test(href)) {
      return null;
    }
    let url;
    try {
      url = new URL(href, global.location?.origin);
    } catch {
      return null;
    }
    if (
      !/^(https?:)$/.test(url.protocol) ||
      url.username ||
      url.password ||
      url.port ||
      !githubHosts.has(url.hostname)
    ) {
      return null;
    }
    const entity = url.hostname === "github.com" ? entityPath.exec(url.pathname) : null;
    if (
      entity === null ||
      (entity[1] === "pull" &&
        /^commits\/[a-f0-9]{40}\/?$/i.test(url.pathname.slice(entity[0].length)))
    ) {
      return "github";
    }
    return entity[1] === "issues" ? "issue" : "pull";
  }

  /* GitHub mark: Primer Octicons mark-github-16.svg, unchanged path, at
   * ea8e6bb79894cc7e85564ee9b53d86b418738d04 (2026-03-18).
   * https://github.com/primer/octicons/blob/ea8e6bb79894cc7e85564ee9b53d86b418738d04/icons/mark-github-16.svg
   * MIT License
   * Copyright (c) 2026 GitHub Inc.
   * Permission is hereby granted, free of charge, to any person obtaining a copy
   * of this software and associated documentation files (the "Software"), to deal
   * in the Software without restriction, including without limitation the rights
   * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
   * copies of the Software, and to permit persons to whom the Software is
   * furnished to do so, subject to the following conditions:
   * The above copyright notice and this permission notice shall be included in all
   * copies or substantial portions of the Software.
   * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
   * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
   * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
   * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
   * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
   * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
   * SOFTWARE.
   */
  const destinationGlyphs = {
    // Padded viewBox matches Lucide's 20/24 (83.3%) visual ink coverage alongside 16/19 (84.2%).
    github:
      '<svg viewBox="-1.5 -1.75 19 19" fill="currentColor"><path d="M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656"/></svg>',
    /* Lucide 1.17.0: circle-dot.svg and git-pull-request.svg, neutral entity marks, and
     * circle-user-round.svg, the person in an actor identity's box.
     * arrow-right.svg and arrow-up-right.svg mark menu navigation.
     * https://github.com/lucide-icons/lucide/tree/896aba0d195a4fec38ad7c4a90d00cb3389ebfea/icons
     * ISC License
     * Copyright (c) 2026 Lucide Icons and Contributors
     * Permission to use, copy, modify, and/or distribute this software for any
     * purpose with or without fee is hereby granted, provided that the above
     * copyright notice and this permission notice appear in all copies.
     * THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
     * WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
     * MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
     * ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
     * WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
     * ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
     * OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
     *
     * Portions derived from Feather Icons (including arrow-right, arrow-up-right,
     * link, and clock in this script):
     * The MIT License (MIT)
     * Copyright (c) 2013-present Cole Bemis
     * Permission is hereby granted, free of charge, to any person obtaining a copy
     * of this software and associated documentation files (the "Software"), to deal
     * in the Software without restriction, including without limitation the rights
     * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
     * copies of the Software, and to permit persons to whom the Software is
     * furnished to do so, subject to the following conditions:
     * The above copyright notice and this permission notice shall be included in all
     * copies or substantial portions of the Software.
     * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
     * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
     * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
     * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
     * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
     * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
     * SOFTWARE.
     */
    issue: // Lucide `circle-dot`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="1"/></svg>',
    pull: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M13 6h3a2 2 0 0 1 2 2v7"/><line x1="6" x2="6" y1="9" y2="21"/></svg>', // Lucide `git-pull-request`
    arrowRight: // Lucide `arrow-right`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>',
    arrowUpRight: // Lucide `arrow-up-right`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 7h10v10"/><path d="M7 17 17 7"/></svg>',
  };
  /* Lucide 1.17.0 glyphs for repository standing and Repository Pulse surfaces. */
  const pulseGlyphs = Object.freeze({
    star: '<svg viewBox="0 -0.46 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z"/></svg>', // Lucide `star`
    gitFork: // Lucide `git-fork`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><circle cx="18" cy="6" r="3"/><path d="M18 9v2c0 .6-.4 1-1 1H7c-.6 0-1-.4-1-1V9"/><path d="M12 12v3"/></svg>',
    eye: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></svg>', // Lucide `eye`
    scale: // Lucide `scale`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="M7 21h10"/><path d="M12 3v18"/><path d="M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2"/></svg>',
    link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>', // Lucide `link`
    tag: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"/><circle cx="7.5" cy="7.5" r=".5" fill="currentColor"/></svg>', // Lucide `tag`
    gitCommitVertical: // Lucide `git-commit-vertical`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v6"/><circle cx="12" cy="12" r="3"/><path d="M12 15v6"/></svg>',
    gitBranch: // Lucide `git-branch`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="6" x2="6" y1="3" y2="15"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/></svg>',
    circleCheck: // Lucide `circle-check`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>',
    circleX: // Lucide `circle-x`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/></svg>',
    clock: // Lucide `clock`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>',
    layers: // Lucide `layers`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"/><path d="M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12"/><path d="M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17"/></svg>',
    gitMerge: // Bespoke: Lucide git-merge with upper-right completion check mark (Principle 10)
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M6 21V9a9 9 0 0 0 9 9"/><path d="m15 6.5 2 2 4-4"/></svg>',
    gitPullRequestDraft: // Lucide `git-pull-request-draft`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M18 6V5"/><path d="M18 11v-1"/><line x1="6" x2="6" y1="9" y2="21"/></svg>',
    gitPullRequestClosed: // Lucide `git-pull-request-closed`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="6" r="3"/><path d="M6 9v12"/><path d="m21 3-6 6"/><path d="m21 9-6-6"/><path d="M18 11.5V15"/><circle cx="18" cy="18" r="3"/></svg>',
    circleSlash: // Lucide `circle-slash`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="9" x2="15" y1="15" y2="9"/></svg>',
    fileCheck: // Lucide `file-check`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"/><path d="M14 2v5a1 1 0 0 0 1 1h5"/><path d="m9 15 2 2 4-4"/></svg>',
    fileDiff: // Lucide `file-diff`
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"/><path d="M9 10h6"/><path d="M12 13V7"/><path d="M9 17h6"/></svg>',
    messageSquare: // Lucide `message-square`
      '<svg viewBox="-3 -2.5 30 30" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z"/></svg>',
  });

  /**
   * Look up an on-demand SVG glyph for repository standing and pulse surfaces.
   *
   * @param {string} name
   * @returns {string}
   */
  function pulseGlyph(name) {
    if (Object.hasOwn(pulseGlyphs, name)) {
      return pulseGlyphs[/** @type {keyof typeof pulseGlyphs} */ (name)];
    }
    if (Object.hasOwn(destinationGlyphs, name)) {
      return destinationGlyphs[/** @type {keyof typeof destinationGlyphs} */ (name)];
    }
    return "";
  }
  /** @type {MetabrowserGithubPullStateIcon | null} */
  let cachedPullStateIcon = null;
  /** @type {Promise<MetabrowserGithubPullStateIcon | null> | null} */
  let pendingPullStateIcon = null;

  /**
   * Lazily load the GitHub plugin's `pullStateIcon` helper on demand, resolving to `null`
   * when the GitHub plugin is disabled or unavailable.
   *
   * @returns {Promise<MetabrowserGithubPullStateIcon | null>}
   */
  function loadPullStateIcon() {
    if (cachedPullStateIcon) {
      return Promise.resolve(cachedPullStateIcon);
    }
    if (pendingPullStateIcon) {
      return pendingPullStateIcon;
    }
    const loader = mb.plugins?.load;
    if (typeof loader !== "function") {
      return Promise.resolve(null);
    }
    pendingPullStateIcon = Promise.resolve(loader("github"))
      .then((exports) => {
        const fn =
          exports &&
          typeof exports === "object" &&
          typeof (/** @type {{pullStateIcon?: unknown}} */ (exports).pullStateIcon) === "function"
            ? /** @type {MetabrowserGithubPullStateIcon} */ (
                /** @type {{pullStateIcon: unknown}} */ (exports).pullStateIcon
              )
            : null;
        if (fn) {
          cachedPullStateIcon = fn;
        }
        return fn;
      })
      .catch(() => null)
      .finally(() => {
        pendingPullStateIcon = null;
      });
    return pendingPullStateIcon;
  }

  /** @typedef {"github" | "issue" | "pull" | "file"} LinkMarkKind */
  /** @typedef {{node: HTMLElement, pair?: HTMLSpanElement, leading?: boolean, kind?: LinkMarkKind, svg?: string, supplied?: Element, href?: string | null}} LinkMark */
  /** @type {WeakMap<HTMLElement, LinkMark>} */
  const linkMarks = new WeakMap();
  /** @type {Intl.Segmenter | undefined} */
  let linkLabelSegments;
  /** The class of the span an image the page does not load becomes (inert_html.py). */
  const IMAGE_FALLBACK_CLASS = "mb-image-fallback";

  /**
   * Whether *anchor*'s whole content is images: a badge, or the fallback an image the page
   * does not load becomes, with no label for a mark to accompany. github.com draws no
   * mark on one, and here it landed on a line of its own under the badges. The *mark* the
   * decorator put in it is not content.
   *
   * @param {HTMLElement} anchor
   * @param {HTMLElement | undefined} mark
   */
  function holdsImagesOnly(anchor, mark) {
    let images = 0;
    for (const child of Array.from(anchor.childNodes)) {
      if (child === mark) {
        continue;
      }
      if (child.nodeType === 3) {
        if ((child.nodeValue ?? "").trim() !== "") {
          return false;
        }
      } else if (child.nodeType === 1) {
        const element = /** @type {Element} */ (child);
        if (element.tagName !== "IMG" && !element.classList.contains(IMAGE_FALLBACK_CLASS)) {
          return false;
        }
        images += 1;
      }
    }
    return images > 0;
  }

  /** Unwrap the owned box, leaving its original label text in place. @param {LinkMark} mark */
  function removeLinkMark(mark) {
    mark.node.remove();
    if (mark.pair) {
      mark.pair.replaceWith(...mark.pair.childNodes);
      mark.pair = undefined;
    }
  }

  /** Bind an icon to the adjacent grapheme in an inline box. The label keeps its styling
   * and can break at its usual places, including in long URLs in narrow panes.
   * @param {HTMLElement} anchor @param {LinkMark} mark @param {boolean} leading
   */
  function placeLinkMark(anchor, mark, leading) {
    if (mark.leading === leading && anchor.contains?.(mark.node)) {
      return;
    }
    removeLinkMark(mark);
    mark.leading = leading;
    const document = anchor.ownerDocument;
    const walker = document.createTreeWalker?.(anchor, NodeFilter.SHOW_TEXT);
    let label = null;
    for (let node = walker?.nextNode(); node; node = walker?.nextNode()) {
      if (node.nodeValue?.trim()) {
        label = node;
        if (leading) {
          break;
        }
      }
    }
    if (label) {
      const text = label.nodeValue ?? "";
      linkLabelSegments ??= new Intl.Segmenter();
      const edge = linkLabelSegments
        .segment(text)
        .containing(leading ? text.search(/\S/u) : text.trimEnd().length - 1);
      if (edge) {
        const pair = document.createElement("span");
        pair.className = "link-icon-and-label";
        const range = document.createRange();
        range.setStart(label, leading ? 0 : edge.index);
        range.setEnd(label, leading ? edge.index + edge.segment.length : text.length);
        range.surroundContents(pair);
        if (leading) {
          pair.prepend(mark.node);
        } else {
          pair.append(mark.node);
        }
        mark.pair = pair;
        return;
      }
    }
    if (leading) {
      anchor.insertBefore(mark.node, anchor.firstChild);
    } else {
      anchor.append(mark.node);
    }
  }

  /** @param {HTMLElement} anchor @param {LinkMarkKind | null} kind
   * @param {{svg?: string, className?: string, style?: string, supplied?: Element, leading?: boolean}} [options]
   */
  function drawLinkMark(
    anchor,
    kind,
    { svg, className = "", style, supplied, leading = true } = {},
  ) {
    let mark = linkMarks.get(anchor);
    if (kind === null || holdsImagesOnly(anchor, mark?.node)) {
      if (mark) {
        removeLinkMark(mark);
      }
      linkMarks.delete(anchor);
      return;
    }
    if (!mark) {
      const node = anchor.ownerDocument.createElement("span");
      node.setAttribute("aria-hidden", "true");
      mark = { node };
      linkMarks.set(anchor, mark);
    }
    if (mark.kind !== kind || mark.svg !== svg || mark.supplied !== supplied) {
      if (supplied) {
        mark.node.replaceChildren(supplied);
      } else {
        mark.node.innerHTML = kind === "file" ? (svg ?? "") : destinationGlyphs[kind];
      }
      if (kind === "file") {
        mark.node.removeAttribute("data-external-kind");
      } else {
        mark.node.setAttribute("data-external-kind", kind);
      }
      mark.kind = kind;
      mark.svg = svg;
      mark.supplied = supplied;
    }
    mark.href = anchor.getAttribute("href");
    const type = kind === "file" ? "file-identity-icon" : "external-link-icon";
    mark.node.className = ["link-destination-icon", type, leading && "link-icon-leading", className]
      .filter(Boolean)
      .join(" ");
    if (style) {
      mark.node.setAttribute("style", style);
    } else if (mark.node.getAttribute("style") !== null) {
      mark.node.removeAttribute("style");
    }
    placeLinkMark(anchor, mark, leading);
  }

  /** Decorate a final external destination without changing the link's label or navigation.
   * Only the calling view may supply a state icon; document attributes are never read.
   * @template {HTMLElement} T
   * @param {T} anchor
   * @param {{icon?: Element | "github", position?: "before" | "after"}} [options]
   * @returns {T}
   */
  function decorateExternalLink(anchor, options = {}) {
    const href = anchor.getAttribute("href");
    const existing = linkMarks.get(anchor);
    if (existing?.kind === "file" && existing.href === href) {
      return anchor;
    }
    const destination = anchor.tagName === "A" ? githubDestination(href) : null;
    const kind = destination === null ? null : options.icon === "github" ? "github" : destination;
    const supplied = kind === "github" || options.icon === "github" ? undefined : options.icon;
    drawLinkMark(anchor, kind, { supplied, leading: options.position !== "after" });
    return anchor;
  }

  /**
   * Two menu rows for an external URL supplied by the host or a trusted view. The
   * caller owns the menu's open state and focus, and may announce the copy result.
   *
   * @param {string} url
   * @param {{onActivate?: () => void, onCopyResult?: (result: "copied" | "failed") => void}} [options]
   * @returns {[HTMLButtonElement, HTMLAnchorElement]}
   */
  function externalLinkMenuItems(url, options = {}) {
    if (!/^https?:\/\//i.test(url)) {
      throw new TypeError("An external link menu needs an HTTP or HTTPS URL");
    }
    const doc = global.document;
    const copy = doc.createElement("button");
    renderLinkMenuItem(copy, "Copy Link", global.MetabrowserIcons?.copy ?? "");
    copy.setAttribute("type", "button");
    copy.addEventListener("click", () => {
      options.onActivate?.();
      const clipboard = global.navigator?.clipboard;
      if (!clipboard || typeof clipboard.writeText !== "function") {
        options.onCopyResult?.("failed");
        return;
      }
      clipboard.writeText(url).then(
        () => options.onCopyResult?.("copied"),
        () => options.onCopyResult?.("failed"),
      );
    });
    return [copy, externalLinkMenuItem(url, "Open in Browser", options.onActivate)];
  }

  /** @param {HTMLElement} item @param {string} text @param {string} glyph */
  function renderLinkMenuItem(item, text, glyph) {
    item.className = "menu-item";
    item.setAttribute("role", "menuitem");
    item.setAttribute("tabindex", "-1");
    const icon = global.document.createElement("span");
    icon.className = "menu-item-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.innerHTML = glyph;
    const label = global.document.createElement("span");
    label.className = "menu-item-label";
    label.textContent = text;
    item.append(icon, label);
    mb.ownDelegate(item);
  }

  /** @param {string} url @param {string} label @param {(() => void) | undefined} activate */
  function externalLinkMenuItem(url, label, activate) {
    const external = global.document.createElement("a");
    renderLinkMenuItem(external, label, destinationGlyphs.arrowUpRight);
    external.setAttribute("data-web-view", "external");
    external.setAttribute("href", url);
    external.setAttribute("target", "_blank");
    external.setAttribute("rel", "noopener");
    external.addEventListener("click", () => activate?.());
    return external;
  }

  /** Each counterpart provider's mark, drawn before its label. */
  /** @type {Record<string, string>} */
  const counterpartMarks = { github: destinationGlyphs.github };
  /** How long a copied link's confirmation stays under the button, as a code copy's does. */
  const COUNTERPART_COPIED_MS = 1500;
  let counterpartDestinationId = 0;
  /**
   * How far the open menu stays inside the edges of the box it is shown in: the room every
   * floating surface keeps from the window's edge (`MENU_WINDOW_MARGIN` in
   * filter-controls.js, `TOOLTIP_VIEWPORT_MARGIN` in app.js).
   */
  const COUNTERPART_MENU_MARGIN = 8;

  /**
   * The horizontal extent in which *el* can be seen: the padding box, less its scrollbar,
   * of its nearest ancestor that clips its overflow, which on every page that draws the
   * button is the main view (`.preview-pane`), or else the window's.
   * @param {Element} el
   * @returns {{left: number, right: number}}
   */
  function inlineClipOf(el) {
    const doc = el.ownerDocument;
    const view = doc.defaultView;
    for (let box = el.parentElement; box && view; box = box.parentElement) {
      if (view.getComputedStyle(box).overflowX !== "visible") {
        const left = box.getBoundingClientRect().left + box.clientLeft;
        return { left, right: left + box.clientWidth };
      }
    }
    return { left: 0, right: doc.documentElement.clientWidth };
  }

  /**
   * Place the open *menu* under its button *root*, its containing block, inside the box it
   * is seen in (`inlineClipOf`; docs/design-system.md, "View on GitHub"): on the button's
   * start edge where it fits there, else on the button's end edge (`data-align="end"`)
   * where that fits, else on the box's start edge (`data-align="pinned"`), no wider than
   * the box. Measured against the window, a menu flipped to the button's end in a narrow
   * main view ran past the main view's start, under the navigation pane.
   * @param {HTMLElement} root
   * @param {HTMLElement} menu
   */
  function placeCounterpartMenu(root, menu) {
    delete menu.dataset.align;
    // A document without layout, as the browserless sessions' is, keeps the default.
    if (typeof menu.getBoundingClientRect !== "function" || !root.ownerDocument.defaultView) {
      return;
    }
    menu.style.removeProperty("inset-inline-start");
    menu.style.removeProperty("max-inline-size");
    const clip = inlineClipOf(root);
    const start = clip.left + COUNTERPART_MENU_MARGIN;
    const end = clip.right - COUNTERPART_MENU_MARGIN;
    const anchor = root.getBoundingClientRect();
    const width = menu.getBoundingClientRect().width;
    if (anchor.left + width <= end) {
      return;
    }
    if (anchor.right - width >= start) {
      menu.dataset.align = "end";
      return;
    }
    menu.dataset.align = "pinned";
    menu.style.setProperty("inset-inline-start", `${start - anchor.left}px`);
    if (width > end - start) {
      menu.style.setProperty("max-inline-size", `${Math.max(0, end - start)}px`);
    }
  }

  /**
   * A page's external counterpart as a split button (docs/design-system.md, "View on
   * GitHub"): a link to the counterpart, its provider's mark and label, joined to a
   * chevron that opens a menu of Copy Link and Open in Browser. *counterpart* is what
   * `GET /api/counterpart` answers, so the provider supplies the label and the URL, and
   * another provider draws the same control.
   *
   * The root carries `data-view-on-<provider>`, which names the button. The links carry
   * the macOS app's contract, which names no site (mb-730z): the link
   * `data-web-view="open"`, and the menu's Open in Browser `data-web-view="external"`. In
   * a browser the link opens the page in a new tab; the app shows a plain click on it in a
   * web pane of its own, in a popover, when the page is on a site it knows. Nothing here
   * knows of the app.
   *
   * The menu is a menu button's: the chevron opens it with focus on its first item, the
   * arrow keys, Home, and End move among the items, and Escape, a second click on the
   * chevron, or an item closes it and gives focus back to the chevron, where a focused item
   * the menu hid would leave it nowhere (WebKit does not focus a clicked button). Tab or a
   * press outside closes it and leaves focus to the key or the press. A chord held with
   * Command, Control, or Option is left to the browser, but for Option-Tab, which closes
   * it as Tab does. A press, focus, or the window leaving it closes it too, through the
   * shared closing every menu has (`metabrowser.menus.dismissible`), whose listeners are
   * held only while a menu is open.
   *
   * Copy Link's result, "Link copied" or "Copy failed", shows under the button for
   * `COUNTERPART_COPIED_MS` in a status line, a polite live region a screen reader
   * announces, and on the chevron's tooltip.
   *
   * @param {MetabrowserCounterpart} counterpart
   * @returns {HTMLElement}
   */
  function counterpartButton(counterpart) {
    const doc = global.document;
    const hook = `data-view-on-${counterpart.provider}`;
    const root = doc.createElement("span");
    root.className = "counterpart";
    root.setAttribute(hook, "");
    const group = doc.createElement("span");
    group.className = "chip-group counterpart-group";
    group.dataset.layout = "joined";
    const open = doc.createElement("a");
    open.className = "chip counterpart-open";
    open.setAttribute("data-web-view", "open");
    open.setAttribute("href", counterpart.url);
    open.setAttribute("target", "_blank");
    open.setAttribute("rel", "noopener");
    open.setAttribute("aria-label", counterpart.label);
    open.dataset.tipText = outsideUrlLabel(counterpart.url) ?? counterpart.url;
    const mark = doc.createElement("span");
    mark.className = "counterpart-mark";
    mark.setAttribute("aria-hidden", "true");
    mark.innerHTML = counterpartMarks[counterpart.provider] ?? "";
    open.append(mark);
    const more = doc.createElement("button");
    more.type = "button";
    more.className = "chip chip-menu-trigger counterpart-more disclosure-toggle";
    more.setAttribute("aria-haspopup", "menu");
    more.setAttribute("aria-expanded", "false");
    more.setAttribute("aria-label", `${counterpart.label}: Copy Link or Open in Browser`);
    const restingTip = "Copy Link or Open in Browser";
    more.dataset.tipText = restingTip;
    const caret = doc.createElement("span");
    caret.className = "chip-menu-caret";
    caret.setAttribute("aria-hidden", "true");
    caret.innerHTML = global.MetabrowserIcons?.toggle ?? "";
    more.append(caret);
    group.append(open, more);
    const menu = doc.createElement("div");
    menu.className = "menu counterpart-menu";
    menu.setAttribute("role", "menu");
    menu.setAttribute("aria-label", counterpart.label);
    menu.hidden = true;
    const destination = doc.createElement("div");
    destination.className = "menu-link-url";
    const destinationId = `counterpart-url-${++counterpartDestinationId}`;
    destination.setAttribute("id", destinationId);
    destination.setAttribute("aria-hidden", "true");
    global.MetabrowserFormatters.setBreakableUrlContent(destination, counterpart.url, doc);
    let copies = 0;
    const [copy, external] = externalLinkMenuItems(counterpart.url, {
      onActivate: () => close(true),
      onCopyResult(result) {
        const words = result === "copied" ? "Link copied" : "Copy failed";
        const copied = ++copies;
        status.dataset.result = result;
        status.textContent = words;
        more.dataset.tipText = words;
        global.setTimeout(() => {
          // A later copy's confirmation keeps its own time.
          if (copied === copies) {
            delete status.dataset.result;
            status.textContent = "";
            more.dataset.tipText = restingTip;
          }
        }, COUNTERPART_COPIED_MS);
      },
    });
    copy.dataset.counterpartAction = "copy";
    for (const item of [copy, external]) {
      item.setAttribute("aria-describedby", destinationId);
    }
    menu.append(destination, copy, external);
    // Empty until a copy, and in the page from the start: a live region made and filled at
    // once is not announced.
    const status = doc.createElement("span");
    status.className = "counterpart-status";
    status.setAttribute("role", "status");
    root.append(group, menu, status);

    /** @type {HTMLElement[]} */
    const items = [copy, external];
    /** @param {boolean} refocus whether focus goes back to the chevron */
    function close(refocus) {
      if (!menu.hidden) {
        menu.hidden = true;
        more.setAttribute("aria-expanded", "false");
      }
      dismissal?.closed();
      if (refocus) {
        more.focus();
      }
    }
    // It closes as every menu does (docs/design-system.md, "Every Menu Closes Alike").
    const dismissal = global.metabrowser.menus?.dismissible({
      name: "counterpart-menu",
      trigger: more,
      inside: (node) => menu.contains(node),
      isOpen: () => !menu.hidden,
      close: () => close(false),
    });
    /** @param {number} at the item to focus, from the end when negative */
    function show(at) {
      if (menu.hidden) {
        menu.hidden = false;
        placeCounterpartMenu(root, menu);
        more.setAttribute("aria-expanded", "true");
        dismissal?.opened();
      }
      items[((at % items.length) + items.length) % items.length].focus();
    }
    more.addEventListener("click", () => (menu.hidden ? show(0) : close(true)));
    // A chord is the browser's and the app's, Command-Up among them (mb-i1wy).
    more.addEventListener("keydown", (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        show(event.key === "ArrowDown" ? 0 : -1);
      }
    });
    menu.addEventListener("keydown", (event) => {
      // Tab leaves the menu, and so does Option-Tab, with which Safari moves focus: either
      // closes it and cancels nothing. Any other chord is the browser's and the app's.
      if (event.key === "Tab") {
        close(false);
        return;
      }
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      const at = items.indexOf(/** @type {HTMLElement} */ (doc.activeElement));
      const moves = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 };
      // Escape is the shared closing's, which gives focus back to the chevron.
      if (event.key in moves) {
        event.preventDefault();
        show(moves[/** @type {keyof typeof moves} */ (event.key)]);
      }
    });
    return root;
  }

  /** The page each slot last asked for, so a repaint of the same page asks once. */
  /** @type {WeakMap<Element, { pageKey: string, slotKey: string }>} */
  const counterpartAsked = new WeakMap();
  /**
   * The pages answered or asked for lately, most recent last: the last answer, the
   * server reason (so mutable negative answers like `untracked` or `not_on_origin`
   * revalidate on the next mount instead of staying stale), the revision + invalidation
   * generation it was answered at, and the request in flight.
   * Within one revision, a cached answer serves subsequent slots with zero fetches; when
   * the revision changes or `invalidateCounterpartCache()` fires, the stale answer is
   * drawn synchronously while a fresh request revalidates it.
   * @type {Map<string, {
   *   answer?: MetabrowserCounterpart | null,
   *   reason?: string | null,
   *   revision?: string,
   *   generation?: number,
   *   asking?: Promise<MetabrowserCounterpart | null>,
   *   askingKey?: string,
   * }>}
   */
  const counterpartPages = new Map();
  /**
   * Negative reasons that remain immutable for the lifetime of a revision/session.
   * Mutable working-tree / origin-reachability negatives (`uncommitted`, `untracked`,
   * `ignored`, `missing`, `not_on_origin`) must revalidate rather than being served fresh
   * from cache so `git add` / `git commit` / `git push` immediately surfaces View on GitHub.
   */
  const IMMUTABLE_NEGATIVE_COUNTERPART_REASONS = new Set(["no_repository", "not_a_page"]);
  /**
   * How many pages `counterpartPages` keeps: more than a session goes back to. An entry is
   * the address and the answer's three strings. In Node 24 on 2026-11-18, 64 entries of
   * typical addresses held 39 KB of heap, and 64 of the longest the server reads,
   * `MAX_PAGE_CHARS` (16 KiB), 2.1 MB, with every string flat and distinct.
   */
  const COUNTERPART_PAGES_MAX = 64;
  let counterpartCacheGeneration = 0;

  /** @returns {string} */
  function currentCounterpartRevision() {
    const scopeRev =
      /** @type {{ scope?: () => { revision?: string } | null } | undefined} */ (objects)?.scope?.()
        ?.revision ?? "";
    const ctxRev = global.METABROWSER_REPOSITORY_CONTEXT?.revision ?? "";
    return `${scopeRev}\0${ctxRev}`;
  }

  /**
   * Invalidate all cached counterpart answers while retaining their last known links for
   * stale-while-revalidate drawing on the next mount.
   */
  function invalidateCounterpartCache() {
    counterpartCacheGeneration += 1;
    for (const entry of counterpartPages.values()) {
      delete entry.asking;
      delete entry.askingKey;
    }
  }

  global.addEventListener?.("metabrowser:pin-changed", () => {
    invalidateCounterpartCache();
  });
  global.addEventListener?.("metabrowser:file-cache-cleared", () => {
    invalidateCounterpartCache();
  });

  /** @param {string} key @returns {NonNullable<ReturnType<typeof counterpartPages.get>>} */
  function counterpartPage(key) {
    const kept = counterpartPages.get(key) ?? {};
    counterpartPages.delete(key);
    counterpartPages.set(key, kept);
    for (const oldest of counterpartPages.keys()) {
      if (counterpartPages.size <= COUNTERPART_PAGES_MAX) {
        break;
      }
      counterpartPages.delete(oldest);
    }
    return kept;
  }

  /**
   * Key `counterpartPages` and `counterpartAsked` by `(page, view)` so root tabs with their
   * own GitHub counterpart (such as `view=contributors` -> `/graphs/contributors`) cache and
   * cancel independently of the default `/view/` counterpart.
   * @param {string} page
   * @param {string} [view]
   */
  function counterpartKey(page, view) {
    const cleanView = typeof view === "string" ? view.trim() : "";
    return cleanView ? `${page}\0${cleanView}` : page;
  }

  /**
   * Whether *kept* holds a fresh revision-scoped answer at *revision*.
   *
   * @param {NonNullable<ReturnType<typeof counterpartPages.get>> | undefined} kept
   * @param {string} revision
   * @param {number} generation
   * @param {{ revalidate?: boolean }} [options]
   * @returns {boolean}
   */
  function isCounterpartCacheFresh(kept, revision, generation, options) {
    if (!kept || kept.answer === undefined) {
      return false;
    }
    if (
      kept.answer === null &&
      (typeof kept.reason !== "string" || !IMMUTABLE_NEGATIVE_COUNTERPART_REASONS.has(kept.reason))
    ) {
      return false;
    }
    if (kept.revision !== revision || kept.generation !== generation) {
      return false;
    }
    if (options?.revalidate === true) {
      return false;
    }
    return true;
  }

  /**
   * Ask for *page*'s counterpart, returning a cached revision-scoped answer with zero
   * fetches when fresh and coalescing concurrent requests for the same revision.
   * @param {string} page
   * @param {string} [view]
   * @param {{ revalidate?: boolean }} [options]
   * @returns {Promise<MetabrowserCounterpart | null>}
   */
  function askCounterpart(page, view = "", options) {
    const cleanView = typeof view === "string" ? view.trim() : "";
    const key = counterpartKey(page, cleanView);
    const revision = currentCounterpartRevision();
    const generation = counterpartCacheGeneration;
    const kept = counterpartPage(key);
    if (isCounterpartCacheFresh(kept, revision, generation, options)) {
      return Promise.resolve(/** @type {MetabrowserCounterpart | null} */ (kept.answer));
    }
    const flightKey = `${revision}\0${generation}`;
    if (kept.asking === undefined || kept.askingKey !== flightKey) {
      const asking = (async () => {
        /** @type {{counterpart?: MetabrowserCounterpart | null, reason?: string | null} | null} */
        let answer = null;
        let ok = false;
        try {
          const url = `/api/counterpart?page=${encodeURIComponent(page)}${
            cleanView ? `&view=${encodeURIComponent(cleanView)}` : ""
          }`;
          const response = await global.fetch(url);
          ok = response.ok;
          answer = response.ok ? await response.json() : null;
        } catch {
          // A server that went away draws no button; the next page asks again.
          answer = null;
        }
        const counterpart = answer?.counterpart ?? null;
        const resolved =
          counterpart !== null && /^https:\/\//.test(counterpart.url) ? counterpart : null;
        const reason = typeof answer?.reason === "string" ? answer.reason : null;
        return { ok, resolved, reason };
      })();
      const resultPromise = asking.then(({ ok, resolved, reason }) => {
        if (
          ok &&
          generation === counterpartCacheGeneration &&
          revision === currentCounterpartRevision()
        ) {
          kept.answer = resolved;
          kept.reason = reason;
          kept.revision = revision;
          kept.generation = generation;
        }
        if (kept.asking === resultPromise) {
          delete kept.asking;
          delete kept.askingKey;
        }
        return resolved;
      });
      kept.asking = resultPromise;
      kept.askingKey = flightKey;
    }
    return /** @type {Promise<MetabrowserCounterpart | null>} */ (kept.asking);
  }

  /**
   * Start asking for *page*'s counterpart before its header is drawn, so the answer can
   * arrive with it: the shell calls this as a file's or a folder's page starts loading.
   * `mountCounterpart` then waits for this request rather than making another.
   * @param {string} page
   * @param {{view?: string, revalidate?: boolean}} [options]
   * @returns {Promise<void>} Resolves when the counterpart request finishes.
   */
  async function prefetchCounterpart(page, options) {
    await askCounterpart(page, options?.view ?? "", options);
  }

  /**
   * Put *counterpart*'s button in *slot*, keeping the one there when it is the same.
   * @param {Element} slot
   * @param {MetabrowserCounterpart | null} counterpart
   * @returns {HTMLElement | null}
   */
  function drawCounterpart(slot, counterpart) {
    const shown = /** @type {HTMLElement | null} */ (slot.querySelector(".counterpart"));
    if (counterpart === null) {
      slot.setAttribute("data-counterpart-state", "none");
      slot.replaceChildren();
      return null;
    }
    slot.removeAttribute("data-counterpart-state");
    const link = shown?.querySelector(".counterpart-open") ?? null;
    if (
      shown !== null &&
      link?.getAttribute("href") === counterpart.url &&
      shown.hasAttribute(`data-view-on-${counterpart.provider}`) &&
      link.getAttribute("aria-label") === counterpart.label
    ) {
      return shown;
    }
    const button = counterpartButton(counterpart);
    slot.replaceChildren(button);
    return button;
  }

  /**
   * Ask the server for *page*'s counterpart (`GET /api/counterpart`, the one place a
   * github.com URL is made) and put its button in *slot*, the `.view-header-end` after a
   * page's title. *page* is the page's address as `location.pathname` spells it. A page
   * with none, or an answer that does not arrive, leaves the slot empty. Asked
   * again for the page a slot already asked for, it asks nothing; a slot asked for
   * another page before an answer lands drops that answer. A page answered for the active
   * revision is drawn synchronously with zero fetches; after a revision change or cache
   * invalidation, the previous answer is drawn synchronously while revalidating, and the
   * new answer replaces the button only when it differs. A request `prefetchCounterpart`
   * started is waited for, not repeated.
   *
   * When a deactivating view passes `releaseView`, the slot is restored to *page*'s
   * default counterpart only if that view is still the current owner of *slot*, so a
   * sibling view activated earlier in the same tab switch keeps its own counterpart.
   *
   * @param {Element} slot
   * @param {string} page
   * @param {{view?: string, releaseView?: string, revalidate?: boolean}} [options]
   * @returns {Promise<HTMLElement | null>}
   */
  async function mountCounterpart(slot, page, options) {
    pruneDisconnectedRepoStandings();
    const header =
      typeof slot.closest === "function"
        ? (slot.closest(".view-header") ?? slot.parentElement)
        : slot.parentElement;
    if (header && typeof header.querySelector === "function") {
      const standingEl = /** @type {HTMLElement | null} */ (
        header.querySelector(".view-header-standing[data-repo-standing]")
      );
      if (standingEl) {
        mountRepoStanding(standingEl);
      }
    }
    const releaseView = typeof options?.releaseView === "string" ? options.releaseView.trim() : "";
    if (releaseView) {
      const currentOwner = counterpartAsked.get(slot);
      if (
        currentOwner !== undefined &&
        currentOwner.pageKey !== counterpartKey(page, releaseView)
      ) {
        return /** @type {HTMLElement | null} */ (slot.querySelector(".counterpart"));
      }
    }
    const view = typeof options?.view === "string" ? options.view.trim() : "";
    const pageKey = counterpartKey(page, view);
    const revision = currentCounterpartRevision();
    const generation = counterpartCacheGeneration;
    const slotKey = `${revision}\0${generation}\0${pageKey}`;
    if (options?.revalidate !== true && counterpartAsked.get(slot)?.slotKey === slotKey) {
      return /** @type {HTMLElement | null} */ (slot.querySelector(".counterpart"));
    }
    counterpartAsked.set(slot, { pageKey, slotKey });
    const kept = counterpartPages.get(pageKey);
    if (kept?.answer !== undefined) {
      const drawn = drawCounterpart(slot, kept.answer);
      if (
        isCounterpartCacheFresh(kept, revision, generation, options) &&
        kept.asking === undefined
      ) {
        counterpartPage(pageKey);
        return drawn;
      }
    }
    const counterpart = await askCounterpart(page, view, options);
    if (counterpartAsked.get(slot)?.slotKey !== slotKey) {
      return null;
    }
    return drawCounterpart(slot, counterpart);
  }

  /**
   * The tree of a change set's files, which the Pulls tab and a diff's Diff summary both
   * draw: static/changed-files-tree.js, the `changed-files-tree` on-demand bundle. Loaded
   * the first time a plugin asks, and once; a failed load rejects, and the next call tries
   * again.
   *
   * @returns {Promise<MetabrowserChangedFilesTree>}
   */
  // A change set's size line, "77 commits · 83 files changed · 2.3 MB compressed (14.0 MB raw
  // diff)", the line a page header gives its change set above its Diff summary
  // (docs/design-system.md, "Change Size Line"). The shared painter gives the counts
  // their emphasis and the byte values the Files navigation's size style. The words
  // and parentheses keep the line's weight and ink. Here, not in a startup
  // script: only a commit's or a pull request's page, and a commit's hover card, draw it.

  /**
   * A change set's size line in its parts: each group a count and its words, set apart by
   * muted dots, each kept with the group before it by a no-break space, so no line starts
   * with one, and said as a comma. A count `undefined` is left out and one null is "?"; the
   * size group is there once the pushed size is known.
   *
   * @param {MetabrowserChangeSizeInput} change
   * @returns {MetabrowserChangeSizeLine}
   */
  function changeSizeLine(change) {
    /** @param {number | null} count */
    const written = (count) => (count === null ? "?" : mb.formatInteger(count));
    /**
     * @param {number} bytes
     * @returns {{number: string, sizeStyle: "size" | "size size-large"}}
     */
    const bytePart = (bytes) => ({
      number: formatSize(bytes),
      sizeStyle: mb.sizeClass(bytes) ? "size size-large" : "size",
    });
    /** @type {Array<{parts: MetabrowserCountParts, words: string}>} */
    const groups = [];
    if (change.commits !== undefined) {
      const noun = change.commits === 1 ? "commit" : "commits";
      groups.push({
        parts: [{ number: written(change.commits) }, ` ${noun}`],
        words: `${written(change.commits)} ${noun}`,
      });
    }
    const files = change.files === 1 ? "file changed" : "files changed";
    groups.push({
      parts: [{ number: written(change.files) }, ` ${files}`],
      words: `${written(change.files)} ${files}`,
    });
    /** @type {MetabrowserCountParts} */
    let sizeParts = [];
    let tooltip = null;
    if (typeof change.pushedBytes === "number") {
      const pushed = bytePart(change.pushedBytes);
      sizeParts = [pushed, " compressed"];
      groups.push({ parts: [], words: `${pushed.number} compressed` });
      tooltip = `${pushed.number} compressed: what Git pushes for this change.`;
      if (typeof change.diffBytes === "number") {
        const diff = bytePart(change.diffBytes);
        sizeParts = [...sizeParts, " (", diff, " raw diff)"];
        groups.push({ parts: [], words: `${diff.number} raw diff` });
        tooltip += ` ${diff.number} raw diff: its patch, uncompressed.`;
      }
    }
    const separator = { separator: "·", spoken: ", " };
    const counts = groups.filter((group) => group.parts.length > 0).map((group) => group.parts);
    /** @type {MetabrowserCountParts} */
    const parts = [...counts, ...(sizeParts.length > 0 ? [sizeParts] : [])].flatMap((group, at) => [
      ...(at === 0 ? [] : ["\u00a0", separator, " "]),
      ...group,
    ]);
    const text = parts
      .map((part) =>
        typeof part === "string"
          ? part
          : "number" in part
            ? part.number
            : "separator" in part
              ? part.separator
              : "",
      )
      .join("");
    return {
      parts,
      sizeParts,
      text,
      label: groups.map((group) => group.words).join(", "),
      tooltip,
    };
  }

  /**
   * The line's counts, and its size in a `span.change-size-line-size` whose tooltip says
   * what each size is.
   * @param {MetabrowserChangeSizeLine} line
   */
  function sizeLineSplit(line) {
    const at = line.parts.length - line.sizeParts.length;
    return { counts: line.parts.slice(0, at), size: line.sizeParts };
  }

  /**
   * A change set's size line as the nodes of one `span.change-size-line`.
   * @param {MetabrowserChangeSizeLine} line
   * @returns {Array<Node | string>}
   */
  function changeSizeLineNodes(line) {
    const { counts, size } = sizeLineSplit(line);
    const element = document.createElement("span");
    element.className = "change-size-line";
    element.append(...mb.countPartsNodes(counts));
    if (size.length > 0) {
      const sized = document.createElement("span");
      sized.className = "change-size-line-size";
      if (line.tooltip !== null) {
        sized.dataset.tipText = line.tooltip;
      }
      sized.append(...mb.countPartsNodes(size));
      element.append(sized);
    }
    return [element];
  }

  /**
   * A change set's size line as markup, for a view that writes its markup as text, as the
   * Git panel's commit summary does.
   * @param {MetabrowserChangeSizeLine} line
   * @returns {string}
   */
  function changeSizeLineHtml(line) {
    const { counts, size } = sizeLineSplit(line);
    const paint = global.MetabrowserFormatters.countPartsHtml;
    const tip = line.tooltip === null ? "" : ` data-tip-text="${escapeHtml(line.tooltip)}"`;
    return (
      `<span class="change-size-line">${paint(counts)}` +
      (size.length > 0 ? `<span class="change-size-line-size"${tip}>${paint(size)}</span>` : "") +
      "</span>"
    );
  }

  // Limit how long a view waits to localize links before rendering. In nine cold loads
  // of a checkout's README from 127.0.0.1 in headless Chromium 152 on 2026-11-26, the asset
  // took 4 to 25 ms and always arrived before the Markdown request started. On 2026-11-27,
  // with the link card in a bundle of its own, 40 cold loads of a checkout's Markdown file
  // in headless Chrome 158 waited medians of 23.1 and 24.7 ms, at most 31.6 (server.py,
  // `repository-links`, has the measurement). The limit lets every surface render if that
  // optional request stalls.
  const REPOSITORY_LINKS_WAIT_MS = 250;

  /** @type {Promise<MetabrowserRepositoryLinksRuntime | null> | null} */
  let repositoryLinksWait = null;

  /**
   * The link resolver for a page with a GitHub repository's identity. All views join one
   * load and stop waiting at the same deadline. A stalled request stays in flight, so a
   * later view can use the resolver once installed. A failed request can be retried.
   *
   * @returns {Promise<MetabrowserRepositoryLinksRuntime | null>}
   */
  function loadRepositoryLinks() {
    if (!mb.repository) {
      return Promise.resolve(null);
    }
    if (global.MetabrowserRepositoryLinks) {
      return Promise.resolve(global.MetabrowserRepositoryLinks);
    }
    repositoryLinksWait ??= new Promise((resolve) => {
      const deadline = setTimeout(() => resolve(null), REPOSITORY_LINKS_WAIT_MS);
      void Promise.resolve()
        .then(() => mb.ensureAsset("repository-links"))
        .then(
          () => resolve(global.MetabrowserRepositoryLinks ?? null),
          (error) => {
            repositoryLinksWait = null;
            console.warn("metabrowser: repository links are unavailable", error);
            resolve(null);
          },
        )
        .finally(() => clearTimeout(deadline));
    });
    return repositoryLinksWait;
  }

  // ── Link cards, until their bundle loads ──────────────────────
  //
  // Every link in authored text has its link card on every page, whatever repository it
  // serves (docs/design-system.md, "Tooltips on Links"). The card, its registry, and its
  // providers are the `link-previews` bundle, code that runs only once a pointer rests on a
  // registered link, so the page loads it at the first such rest (server.py has the
  // measurement). Until then a surface's links are kept here by identity, with one
  // delegated listener per root, and only while the page keeps the root, since a page read
  // by touch or keyboard never loads it. The first `pointerover` of one, not from a touch,
  // loads the bundle, whose registry then takes every link and the rest that load began, as
  // old as the load took (`rest` in static/link-previews.js), so that rest shows its card; a
  // press or a focus meanwhile ends it. From then on each call goes straight to the
  // registry. A bundle that does not load leaves every link as it was, its author's title
  // given back, with one warning. tests/dom/link-preview-loader-session.js runs this file
  // whole.

  const LINK_PREVIEWS_BUNDLE = "link-previews";
  /** Cooldown before retrying the link-previews bundle after a transient load failure. */
  const LINK_CARDS_RETRY_COOLDOWN_MS = 30_000;
  /** Bounds URL parsing work for one link, as the resolver's `MAX_URL_LENGTH` does. */
  const MAX_OUTSIDE_URL_LENGTH = 16 * 1024;

  /**
   * @typedef {{target: MetabrowserLinkPreviewTarget, options: {authorTitle?: string | null}, titlesReturned?: boolean}} PendingLink
   * @typedef {{links: Map<Element, PendingLink>, over: (event: Event) => void, out: (event: Event) => void, ref: WeakRef<Element>}} PendingRoot
   * @typedef {{root: Element, anchor: Element, since: number, ended: boolean}} PendingRest
   */

  /** @type {"waiting" | "loading" | "loaded" | "failed"} */
  let linkCards = "waiting";
  /** Monotonic timestamp of the last failed bundle load, for cooldown retries. @type {number | null} */
  let linkCardsFailedAt = null;
  /** Each root's links, and its listeners, until the bundle loads. @type {WeakMap<Element, PendingRoot>} */
  const pendingRoots = new WeakMap();
  /** Those roots, to hand over. @type {Set<WeakRef<Element>>} */
  const pendingRootRefs = new Set();
  const collectedRoots = new FinalizationRegistry((/** @type {WeakRef<Element>} */ ref) =>
    pendingRootRefs.delete(ref),
  );
  /** @type {WeakMap<Element, Element>} */
  const pendingRootOf = new WeakMap();
  /** The pointer's rest on a registered link while the bundle loads. @type {PendingRest | null} */
  let pendingRest = null;

  function linkCardsNow() {
    return typeof global.performance?.now === "function" ? global.performance.now() : Date.now();
  }

  function linkCardsInCooldown() {
    if (linkCards !== "failed") {
      return false;
    }
    if (
      linkCardsFailedAt !== null &&
      linkCardsNow() - linkCardsFailedAt >= LINK_CARDS_RETRY_COOLDOWN_MS
    ) {
      linkCards = "waiting";
      linkCardsFailedAt = null;
      return false;
    }
    return true;
  }

  global.addEventListener?.("online", () => {
    if (linkCards === "failed") {
      linkCards = "waiting";
      linkCardsFailedAt = null;
    }
  });

  function linkCardRegistry() {
    return linkCards === "loaded" ? (global.MetabrowserLinkPreviews ?? null) : null;
  }

  /**
   * Give *anchor*, a link of *root* that opens *target*, its link card, in place of any it
   * had: a page here (a `view` or `route` answer, or a rendered diff's `view-head` link), or
   * one on another site (`{kind: "external", url}`). *root* is the element whose cards its
   * surface puts away together (`disposePreviews`). The surface takes *authorTitle*, its
   * author's title, off the link when this answers that the link has a card: before the
   * bundle loads, whether the target is one a card is about (`namesLinkCard`). A link the
   * registry then turns down, or every link when it cannot load, gets that title back.
   *
   * @param {Element} root
   * @param {Element} anchor
   * @param {MetabrowserLinkPreviewTarget} target
   * @param {{authorTitle?: string | null}} [options]
   * @returns {boolean}
   */
  function previewLink(root, anchor, target, options = {}) {
    if (anchor.tagName === "A") {
      const link = /** @type {HTMLAnchorElement} */ (anchor);
      const head = target?.kind === "view-head";
      const path =
        target?.kind === "view"
          ? target.target?.path
          : head && target.href.startsWith("/view/")
            ? target.href.slice("/view/".length).split("#", 1)[0]
            : "";
      /** @type {ReturnType<MetabrowserPublicSdk["fileTypeIcon"]> | undefined} */
      let file;
      if (
        typeof path === "string" &&
        path &&
        !path.endsWith("/") &&
        anchor.getAttribute("download") === null
      ) {
        const displayPath =
          head || mb.sourceKind?.() === "git_revision"
            ? global.MetabrowserGitPath?.text(path)
            : path.replaceAll("%25", "%");
        file = displayPath ? mb.fileTypeIcon?.(displayPath) : undefined;
      }
      if (file?.svg) {
        drawLinkMark(link, "file", file);
      } else if (linkMarks.get(link)?.kind === "file") {
        drawLinkMark(link, null);
      }
    }
    const registry = linkCardRegistry();
    if (registry !== null) {
      return registry.register(root, anchor, target, mb, options);
    }
    if (!namesLinkCard(target)) {
      forgetPreview(anchor);
      return false;
    }
    const previous = pendingRootOf.get(anchor);
    if (previous !== undefined && previous !== root) {
      pendingRoots.get(previous)?.links.delete(anchor);
      if (pendingRest?.anchor === anchor) {
        pendingRest.root = root;
      }
    }
    pendingRootOf.set(anchor, root);
    const inCooldown = linkCardsInCooldown();
    listenBeforeCards(root).links.set(
      anchor,
      inCooldown ? { target, options, titlesReturned: true } : { target, options },
    );
    return !inCooldown;
  }

  /** *anchor* has no card any more. @param {Element} anchor */
  function forgetPreview(anchor) {
    const registry = linkCardRegistry();
    if (registry !== null) {
      registry.forget(anchor);
      return;
    }
    const root = pendingRootOf.get(anchor);
    if (root === undefined) {
      return;
    }
    pendingRootOf.delete(anchor);
    pendingRoots.get(root)?.links.delete(anchor);
    giveAuthorTitlesBack(anchor);
    if (pendingRest?.anchor === anchor) {
      pendingRest = null;
    }
  }

  /**
   * Forget the cards of *root*'s links, and put away the one it shows and no other
   * surface's, as a surface does with a text it replaces or disposes.
   *
   * @param {Element} root
   */
  function disposePreviews(root) {
    const registry = linkCardRegistry();
    if (registry !== null) {
      registry.dispose(root);
      return;
    }
    const state = pendingRoots.get(root);
    if (state === undefined) {
      return;
    }
    pendingRoots.delete(root);
    pendingRootRefs.delete(state.ref);
    root.removeEventListener("pointerover", state.over);
    root.removeEventListener("pointerout", state.out);
    for (const anchor of state.links.keys()) {
      pendingRootOf.delete(anchor);
      giveAuthorTitlesBack(anchor);
    }
    if (pendingRest?.root === root) {
      pendingRest = null;
    }
  }

  /**
   * Whether a card is about *target*, as far as the registry's reading (`subject` in
   * static/link-previews.js) can be told without it: an in-app answer, or an address on
   * another site (`outsideAddress`), so a mail link has none.
   *
   * @param {unknown} target
   */
  function namesLinkCard(target) {
    if (!target || typeof target !== "object") {
      return false;
    }
    const { kind, url } = /** @type {{kind?: unknown, url?: unknown}} */ (target);
    if (kind === "view" || kind === "view-head" || kind === "route") {
      return true;
    }
    return kind === "external" && outsideAddress(url) !== null;
  }

  /**
   * Where a link to another site goes, as the browser follows it: *url* read against the
   * page's address, if that is an `http` or `https` address off the page's origin, so a
   * mail link, and `http:x.md` on an `http` page, have none. The card reads it too
   * (`outsideSubject` in static/link-previews.js), so the two cannot disagree.
   *
   * @param {unknown} url
   * @returns {URL | null}
   */
  function outsideAddress(url) {
    if (typeof url !== "string" || url.length > MAX_OUTSIDE_URL_LENGTH) {
      return null;
    }
    try {
      const page = new URL(global.document.baseURI);
      const address = new URL(url, page);
      return /^https?:$/.test(address.protocol) && address.origin !== page.origin ? address : null;
    } catch (_error) {
      return null;
    }
  }
  /**
   * A compact URL for a tooltip. Keep the host, optional port, and ends of a long
   * destination. Decode readable escapes while keeping URL delimiters and unsafe
   * Unicode characters escaped.
   * @param {string} url The absolute destination.
   * @returns {string | null}
   */
  function outsideUrlLabel(url) {
    const address = outsideAddress(url);
    if (!address) {
      return null;
    }
    const path = address.pathname === "/" ? "" : address.pathname;
    const suffix = path + address.search + address.hash;
    let readable = suffix;
    try {
      const decoded = decodeURI(suffix);
      if (!/\p{C}/u.test(decoded)) {
        readable = decoded;
      }
    } catch (_error) {
      // A URL may contain a percent escape that is not valid UTF-8.
    }
    const characters = Array.from(readable);
    const compact =
      characters.length > 100
        ? `${characters.slice(0, 64).join("")}…${characters.slice(-35).join("")}`
        : readable;
    return address.host + compact;
  }
  /** @param {string} url @param {Element} [anchor] */
  function outsideLinkGlyph(url, anchor) {
    const mark = anchor && linkMarks.get(/** @type {HTMLElement} */ (anchor));
    const kind = mark?.kind;
    if (kind && kind !== "file") {
      return mark.supplied?.outerHTML ?? destinationGlyphs[kind];
    }
    return destinationGlyphs[githubDestination(url) ?? "arrowUpRight"];
  }
  global.MetabrowserOutsideLinks = Object.freeze({
    address: outsideAddress,
    label: outsideUrlLabel,
    glyph: outsideLinkGlyph,
  });

  /** @param {Element} root @returns {PendingRoot} */
  function listenBeforeCards(root) {
    let state = pendingRoots.get(root);
    if (state === undefined) {
      state = {
        links: new Map(),
        over: (event) => pointerOverBeforeCards(root, event),
        out: (event) => pointerOutBeforeCards(root, event),
        ref: new WeakRef(root),
      };
      pendingRoots.set(root, state);
      pendingRootRefs.add(state.ref);
      collectedRoots.register(root, state.ref);
      root.addEventListener("pointerover", state.over);
      root.addEventListener("pointerout", state.out);
    }
    return state;
  }

  /**
   * The registered link of *root* at or above *node*, or null.
   * @param {Element} root
   * @param {EventTarget | null} node
   * @returns {Element | null}
   */
  function pendingAnchorOf(root, node) {
    const links = pendingRoots.get(root)?.links;
    for (let at = /** @type {Node | null} */ (node); links && at && at !== root; ) {
      if (links.has(/** @type {Element} */ (at))) {
        return /** @type {Element} */ (at);
      }
      at = at.parentNode;
    }
    return null;
  }

  /**
   * A rest begins on the registered link the pointer moved onto, and loads the bundle; a
   * touch is a tap that opens the link.
   * @param {Element} root
   * @param {Event} event
   */
  function pointerOverBeforeCards(root, event) {
    if (/** @type {PointerEvent} */ (event).pointerType === "touch") {
      return;
    }
    if (linkCardsInCooldown()) {
      return;
    }
    const anchor = pendingAnchorOf(root, event.target);
    if (anchor === null || pendingRest?.anchor === anchor) {
      return;
    }
    pendingRest = { root, anchor, since: global.performance.now(), ended: false };
    loadLinkCards();
  }

  /**
   * The rest ends when the pointer leaves its link for anything outside it.
   * @param {Element} root
   * @param {Event} event
   */
  function pointerOutBeforeCards(root, event) {
    const rest = pendingRest;
    if (rest === null || rest.root !== root) {
      return;
    }
    const related = /** @type {PointerEvent} */ (event).relatedTarget;
    if (related !== null && rest.anchor.contains(/** @type {Node} */ (related))) {
      return;
    }
    if (pendingAnchorOf(root, event.target) === rest.anchor) {
      pendingRest = null;
    }
  }

  /** A press or a focus while the bundle loads: that rest shows no card. */
  function endRestBeforeCards() {
    if (pendingRest !== null) {
      pendingRest.ended = true;
    }
  }

  /** Load the bundle, once (with bounded cooldown retry after transient failure), and hand it every link registered here. */
  function loadLinkCards() {
    if (linkCardsInCooldown() || linkCards !== "waiting") {
      return;
    }
    linkCards = "loading";
    const page = global.document;
    page.addEventListener("pointerdown", endRestBeforeCards, true);
    page.addEventListener("focusin", endRestBeforeCards, true);
    const listened = () => {
      page.removeEventListener("pointerdown", endRestBeforeCards, true);
      page.removeEventListener("focusin", endRestBeforeCards, true);
    };
    void Promise.resolve()
      .then(() => mb.ensureAsset(LINK_PREVIEWS_BUNDLE))
      .then(() => {
        const registry = global.MetabrowserLinkPreviews;
        if (registry === undefined) {
          throw new Error(`the ${LINK_PREVIEWS_BUNDLE} bundle installed no registry`);
        }
        return registry;
      })
      .then(
        (registry) => {
          listened();
          handOverLinkCards(registry);
        },
        (error) => {
          listened();
          console.warn("metabrowser: link cards are unavailable", error);
          handOverLinkCards(null);
        },
      );
  }

  /**
   * Hand every link of a root the page still keeps to *registry*, or, with none, since the
   * bundle did not load, give each back the titles its surface handed its card, as a link
   * the registry turns down gets them (`giveAuthorTitlesBack`), while retaining the weak root
   * registrations so a later hover after cooldown or reconnect can recover cleanly.
   * @param {MetabrowserLinkPreviewsRuntime | null} registry
   */
  function handOverLinkCards(registry) {
    const rest = pendingRest;
    const refs = Array.from(pendingRootRefs);
    pendingRest = null;
    linkCards = registry ? "loaded" : "failed";
    linkCardsFailedAt = registry ? null : linkCardsNow();
    if (!registry) {
      for (const ref of refs) {
        const root = ref.deref();
        const state = root && pendingRoots.get(root);
        if (!root || !state) {
          pendingRootRefs.delete(ref);
          continue;
        }
        for (const [anchor, link] of state.links) {
          giveAuthorTitlesBack(anchor);
          link.titlesReturned = true;
        }
      }
      return;
    }
    pendingRootRefs.clear();
    for (const ref of refs) {
      const root = ref.deref();
      const state = root && pendingRoots.get(root);
      if (!root || !state) {
        continue;
      }
      pendingRoots.delete(root);
      root.removeEventListener("pointerover", state.over);
      root.removeEventListener("pointerout", state.out);
      for (const [anchor, link] of state.links) {
        pendingRootOf.delete(anchor);
        if (registry.register(root, anchor, link.target, mb, link.options)) {
          if (link.titlesReturned) {
            takeAuthorTitles(anchor, link.options.authorTitle);
          }
        } else {
          giveAuthorTitlesBack(anchor);
        }
      }
    }
    if (rest !== null) {
      registry.rest(rest.anchor, {
        elapsed: global.performance.now() - rest.since,
        ended: rest.ended,
      });
    }
  }

  // ── An author's title, which a link's card says ───────────────
  //
  // A native `title` is a second tooltip over a link's card, so a surface that hands its
  // link's title to the card takes every title off the link and what it holds
  // (docs/design-system.md, "Tooltips on Links"). A title is also what assistive technology
  // reads of a link: its name where nothing else names it, else its description. So the
  // titles leave through `takeAuthorTitles` alone, which keeps the one the card says for
  // assistive technology, and `giveAuthorTitlesBack` gives back exactly what it took and
  // added wherever the link's card ends: here, and in the card's registry
  // (`forget` and `dispose` in static/link-previews.js). A link without a card then reads
  // as its author wrote it. tests/dom/link-preview-loader-session.js holds both on what
  // Chrome's accessibility tree reads of the same markup.

  /**
   * What `takeAuthorTitles` took off the link and its descendants and what it added.
   *
   * @typedef {{titles: ReadonlyArray<readonly [Element, string]>, added: ReadonlyArray<readonly [Element, string, string]>}} HeldTitles
   * @type {WeakMap<Element, HeldTitles>}
   */
  const heldTitles = new WeakMap();

  /**
   * Take every title off *anchor*, a link whose card now says *authorTitle*, and off each
   * element inside it, as a surface does once `previewLink` answers that the link has a
   * card, and keep *authorTitle* for assistive technology, which read it there: as the
   * link's `aria-label` where nothing else names the link, and otherwise as its
   * `aria-description`, unless it says the link's name again. Neither replaces one the link
   * already has. A title that names an image stays with the image as its aria-label.
   * A later call for the same link gives back what the last one took first.
   *
   * @param {Element} anchor
   * @param {string | null | undefined} authorTitle
   */
  function takeAuthorTitles(anchor, authorTitle) {
    giveAuthorTitlesBack(anchor);
    const anchorTitle = anchor.getAttribute("title");
    /** @type {Array<readonly [Element, string]>} */
    const titles = [];
    /** @type {Array<readonly [Element, string, string]>} */
    const added = [];
    for (const element of [anchor, ...Array.from(anchor.querySelectorAll("[title]"))]) {
      const title = element.getAttribute("title");
      if (title !== null) {
        titles.push([element, title]);
        element.removeAttribute("title");
        if (
          element.tagName === "IMG" &&
          !element.hasAttribute("alt") &&
          !element.hasAttribute("aria-label") &&
          !element.hasAttribute("aria-labelledby") &&
          collapsedWords(title) !== ""
        ) {
          element.setAttribute("aria-label", title);
          added.push([element, "aria-label", title]);
        }
      }
    }
    const said = collapsedWords(authorTitle);
    const titleNamesImage =
      anchorTitle === null && added.some(([, , value]) => collapsedWords(value) === said);
    if (said !== "" && !titleNamesImage) {
      const name = nameWithoutTitles(anchor);
      const named = name !== "" || anchor.hasAttribute("aria-labelledby");
      const attribute = named ? "aria-description" : "aria-label";
      const described = anchor.hasAttribute("aria-describedby");
      if (!anchor.hasAttribute(attribute) && !(named && (described || said === name))) {
        anchor.setAttribute(attribute, said);
        added.push([anchor, attribute, said]);
      }
    }
    if (titles.length > 0 || added.length > 0) {
      heldTitles.set(anchor, Object.freeze({ titles, added }));
    }
  }

  /**
   * Give *anchor*, a link with no card any more, back each title `takeAuthorTitles` took off
   * it and what it holds, and take off it what that added, unless something has changed it
   * since. Release a file mark too when the link no longer opens that destination.
   *
   * @param {Element} anchor
   */
  function giveAuthorTitlesBack(anchor) {
    // Both pending and loaded cards release links here. A pin change can remove
    // or replace a diff link's href before disposal, leaving its old file mark.
    const link = /** @type {HTMLElement} */ (anchor);
    const mark = linkMarks.get(link);
    if (mark?.kind === "file" && mark.href !== anchor.getAttribute("href")) {
      drawLinkMark(link, null);
    }
    const held = heldTitles.get(anchor);
    if (held === undefined) {
      return;
    }
    heldTitles.delete(anchor);
    for (const [element, attribute, value] of held.added) {
      if (element.getAttribute(attribute) === value) {
        element.removeAttribute(attribute);
      }
    }
    for (const [element, title] of held.titles) {
      if (!element.hasAttribute("title")) {
        element.setAttribute("title", title);
      }
    }
  }

  /**
   * The words that name *anchor* apart from any title, as assistive technology reads a link:
   * its `aria-label`, else its text, else the names of its images; "" for none.
   *
   * @param {Element} anchor
   */
  function nameWithoutTitles(anchor) {
    const label = collapsedWords(anchor.getAttribute("aria-label"));
    if (label !== "") {
      return label;
    }
    const text = collapsedWords(anchor.textContent);
    if (text !== "") {
      return text;
    }
    return collapsedWords(
      Array.from(
        anchor.querySelectorAll("img"),
        (image) => image.getAttribute("aria-label") || image.getAttribute("alt"),
      ).join(" "),
    );
  }

  /** @param {unknown} words */
  function collapsedWords(words) {
    return typeof words === "string" ? words.replace(/\s+/g, " ").trim() : "";
  }

  function loadChangedFilesTree() {
    return mb.ensureAsset("changed-files-tree").then(() => {
      const tree = global.MetabrowserChangedFilesTree;
      if (tree === undefined) {
        throw new Error("metabrowser.loadChangedFilesTree: the bundle installed no tree");
      }
      return tree;
    });
  }

  /**
   * An on-demand module bundle's absolute URL, or null for a name that is not one: what a
   * frame of a plugin's own imports to run the module in that frame's realm, where the
   * namespace `ensureModule` returns cannot reach (markdown/diagram-frame.js). Here and not
   * in the startup scripts, asset-loader.js among them, since only a view that draws such
   * a frame asks; it reads a bundle as `ensureModule` does, which
   * tests/dom/markdown-diagram-frame-session.js checks shape by shape.
   *
   * @param {string} name
   * @returns {string | null}
   */
  function moduleUrl(name) {
    // A module bundle is one `{module: url}` entry (asset-loader.js, `ensureModule`).
    const entries = /** @type {unknown} */ (global.METABROWSER_ASSET_BUNDLES?.[name]);
    const entry = Array.isArray(entries) && entries.length === 1 ? entries[0] : null;
    const url =
      entry && typeof entry === "object" && typeof entry.module === "string" ? entry.module : "";
    return url ? new URL(url, global.location.href).href : null;
  }

  /** @param {Document} document */
  function indexProgressGlyph(document) {
    const glyph = document.createElement("span");
    glyph.className = "index-progress-spinner";
    glyph.setAttribute("aria-hidden", "true");
    return glyph;
  }

  /** @type {MetabrowserPublicSdk["createLoadingProgress"]} */
  function createLoadingProgress(kind, label, document = global.document) {
    const element = document.createElement("span");
    element.classList.add(
      "mb-delayed-loading",
      kind === "missing" ? "mb-loading-block" : "mb-loading-mark",
    );
    element.setAttribute("role", "status");
    element.setAttribute("aria-label", label);
    const shape =
      kind === "missing" ? document.createElement("span") : indexProgressGlyph(document);
    if (kind === "missing") {
      shape.className = "recent-loading";
      shape.setAttribute("aria-hidden", "true");
    }
    element.append(shape);
    return element;
  }

  /**
   * Format a factual measured-progress count from a typed descriptor, or `""` when no
   * measured count exists yet (so the caller paints only the neutral spinner + `aria-label`).
   *
   * @param {MetabrowserProgressSnapshot} progress
   * @returns {string}
   */
  function formatIndexProgressText(progress) {
    const fmt = (/** @type {number} */ n) =>
      typeof mb.formatInteger === "function" ? mb.formatInteger(n) : n.toLocaleString("en-US");
    const plural = progress.pluralUnit ?? `${progress.unit}s`;
    let base = "";
    if (
      typeof progress.total === "number" &&
      Number.isFinite(progress.total) &&
      progress.total > 0 &&
      typeof progress.count === "number" &&
      Number.isFinite(progress.count) &&
      progress.count >= 0
    ) {
      const done = Math.trunc(progress.count);
      const total = Math.trunc(progress.total);
      const noun = progress.showUnit === true ? ` ${total === 1 ? progress.unit : plural}` : "";
      const verb = progress.verb ?? "checked";
      const verbSuffix = verb === "" ? "" : ` ${verb}`;
      base = `${fmt(done)} of ${fmt(total)}${noun}${verbSuffix}`;
    } else if (
      typeof progress.count === "number" &&
      Number.isFinite(progress.count) &&
      progress.count > 0
    ) {
      const count = Math.trunc(progress.count);
      const prefix = progress.approximate ? "~" : "";
      const noun = count === 1 ? progress.unit : plural;
      const verb = progress.verb ?? "scanned";
      const verbSuffix = verb === "" ? "" : ` ${verb}`;
      base = `${prefix}${fmt(count)} ${noun}${verbSuffix}`;
    } else {
      return "";
    }
    const detail = progress.detail;
    if (
      detail &&
      typeof detail.count === "number" &&
      Number.isFinite(detail.count) &&
      detail.count >= 0 &&
      typeof detail.unit === "string" &&
      detail.unit.trim() !== ""
    ) {
      const detailCount = Math.trunc(detail.count);
      const detailPlural = detail.pluralUnit ?? `${detail.unit}s`;
      const detailNoun = detailCount === 1 ? detail.unit : detailPlural;
      return `${base} · ${fmt(detailCount)} ${detailNoun}`;
    }
    return base;
  }

  /**
   * Paint an inline index status with the same spinner and typography as the Files scan.
   * Repeated calls keep the nodes mounted and change the live text only when a factual
   * measured count exists; when no count is known yet, paints only the neutral spinner
   * with `aria-label` and zero visible status prose.
   * A dedicated count slot can opt into the quiet period when it first mounts.
   * @param {HTMLElement} container
   * @param {MetabrowserIndexProgress} progress
   * @param {{ delayed?: boolean }} [options]
   */
  function renderIndexProgress(container, progress, options) {
    container.classList.add("index-progress");
    if (options?.delayed) {
      container.classList.add("mb-delayed-loading");
    }
    const message = formatIndexProgressText(progress);
    const previous = /** @type {HTMLElement | null} */ (
      container.querySelector(".index-progress-text")
    );
    if (previous) {
      if (message === "") {
        container.setAttribute("aria-label", progress.label);
        if (previous.textContent !== "") {
          previous.textContent = "";
        }
        previous.hidden = true;
      } else {
        container.removeAttribute("aria-label");
        previous.hidden = false;
        if (previous.textContent !== message) {
          previous.textContent = message;
        }
      }
      return;
    }
    container.setAttribute("role", "status");
    container.setAttribute("aria-live", "polite");
    const spinner = indexProgressGlyph(container.ownerDocument);
    const text = container.ownerDocument.createElement("span");
    text.className = "index-progress-text";
    if (message === "") {
      container.setAttribute("aria-label", progress.label);
      text.textContent = "";
      text.hidden = true;
    } else {
      container.removeAttribute("aria-label");
      text.textContent = message;
    }
    container.replaceChildren(spinner, text);
  }

  /**
   * Mount one persistent `.mb-delayed-loading` outer wrapper into *host* so upgrading
   * from Tier 1 (neutral missing shape or spinner + `aria-label`, zero visible prose)
   * to Tier 2 (`.index-progress-spinner` + `.index-progress-text`) never detaches the
   * wrapper or resets `--loading-state-delay`.
   *
   * @type {MetabrowserPublicSdk["createTallyProgress"]}
   */
  function createTallyProgress(host, options) {
    const doc = options.doc ?? host.ownerDocument ?? global.document;
    const kind = options.kind === "busy" ? "busy" : "missing";
    const delayed = options.delayed !== false;
    let currentLabel = options.label;

    const element = doc.createElement("span");
    if (delayed) {
      element.classList.add("mb-delayed-loading");
    }
    element.classList.add(kind === "missing" ? "mb-loading-block" : "mb-loading-mark");
    element.setAttribute("role", "status");
    element.setAttribute("aria-live", "polite");
    element.setAttribute("aria-label", currentLabel);

    /** @type {HTMLSpanElement | null} */
    let spinnerNode = null;
    /** @type {HTMLSpanElement | null} */
    let textNode = null;
    let inTier2 = false;
    let mounted = true;
    let disposed = false;

    if (kind === "missing") {
      const shape = doc.createElement("span");
      shape.className = "recent-loading";
      shape.setAttribute("aria-hidden", "true");
      element.append(shape);
    } else {
      spinnerNode = indexProgressGlyph(doc);
      element.append(spinnerNode);
    }
    host.append(element);

    /** @param {MetabrowserProgressSnapshot} progress */
    function update(progress) {
      if (disposed || !mounted || !progress) {
        return;
      }
      const nextLabel =
        typeof progress.label === "string" && progress.label !== "" ? progress.label : currentLabel;
      const message = formatIndexProgressText(progress);
      if (message === "") {
        currentLabel = nextLabel;
        if (element.getAttribute("aria-label") !== currentLabel) {
          element.setAttribute("aria-label", currentLabel);
        }
        if (inTier2 && textNode) {
          if (textNode.textContent !== "") {
            textNode.textContent = "";
          }
          textNode.hidden = true;
        }
        return;
      }
      if (!inTier2) {
        inTier2 = true;
        element.classList.remove("mb-loading-block", "mb-loading-mark");
        element.classList.add("index-progress");
        if (!spinnerNode) {
          spinnerNode = indexProgressGlyph(doc);
        }
        textNode = doc.createElement("span");
        textNode.className = "index-progress-text";
        textNode.textContent = message;
        if (kind === "busy" && spinnerNode.parentNode === element) {
          element.append(textNode);
        } else {
          element.replaceChildren(spinnerNode, textNode);
        }
      } else if (textNode) {
        textNode.hidden = false;
        if (textNode.textContent !== message) {
          textNode.textContent = message;
        }
      }
      if (element.getAttribute("aria-label") !== null) {
        element.removeAttribute("aria-label");
      }
    }

    function clear() {
      if (!mounted) {
        return;
      }
      mounted = false;
      element.remove();
    }

    function dispose() {
      disposed = true;
      clear();
    }

    return {
      element,
      update,
      clear,
      dispose,
    };
  }

  /**
   * Build the HTTP error rejected by `fetchPluginDataStream` matching `fetchPluginData`.
   *
   * @param {string} message
   * @param {number} status
   * @param {unknown} payload
   * @returns {Error & { status?: number, payload?: unknown }}
   */
  function pluginDataStreamError(message, status, payload) {
    /** @type {Error & { status?: number, payload?: unknown }} */
    const err = new Error(message);
    err.status = status;
    err.payload = payload;
    return err;
  }

  /**
   * GET a progressive plugin data hook with `Accept: application/x-ndjson, application/json`.
   * Negotiates either an incremental NDJSON stream (`progress`, `batch`, `result`, `error`
   * frames) or a synchronous `application/json` response with `fetchPluginData` error parity.
   *
   * @type {MetabrowserPublicSdk["fetchPluginDataStream"]}
   */
  async function fetchPluginDataStream(plugin, route, params, options) {
    if (!plugin || !route) {
      throw new Error("fetchPluginDataStream: plugin + route are required");
    }
    // On a plain local folder (`FOLDER_POLL_MS` idle sleep), nudge MenuMeter once if a
    // progressive plugin stream stays open past 250 ms so live `Tools` bricks animate
    // without adding any overhead to fast (<250 ms) or idle calls.
    /** @type {ReturnType<typeof setTimeout> | null} */
    const wakeTimer =
      typeof global.setTimeout === "function"
        ? global.setTimeout(() => {
            const host =
              /** @type {{ MetabrowserNetworkStatus?: { checkNow?: () => unknown } }} */ (
                /** @type {unknown} */ (global)
              );
            host.MetabrowserNetworkStatus?.checkNow?.();
          }, 250)
        : null;
    try {
      return await fetchPluginDataStreamCore(plugin, route, params, options);
    } finally {
      if (wakeTimer !== null && typeof global.clearTimeout === "function") {
        global.clearTimeout(wakeTimer);
      }
    }
  }

  /** @type {MetabrowserPublicSdk["fetchPluginDataStream"]} */
  async function fetchPluginDataStreamCore(plugin, route, params, options) {
    const url = new URL(
      `/api/plugin/${encodeURIComponent(plugin)}/${encodeURIComponent(route)}`,
      global.location.origin,
    );
    if (params && typeof params === "object") {
      for (const [k, v] of Object.entries(params)) {
        for (const item of Array.isArray(v) ? v : [v]) {
          if (item !== undefined && item !== null) {
            url.searchParams.append(k, String(item));
          }
        }
      }
    }
    const signal = options?.signal;
    const makeAbortError = () => {
      if (signal?.reason !== undefined) {
        return signal.reason;
      }
      if (typeof global.DOMException === "function") {
        return new global.DOMException("The operation was aborted.", "AbortError");
      }
      const abortErr = new Error("The operation was aborted.");
      abortErr.name = "AbortError";
      return abortErr;
    };

    const resp = await fetch(url.toString(), {
      method: "GET",
      headers: { Accept: "application/x-ndjson, application/json" },
      signal,
    });
    if (!resp.ok) {
      /** @type {unknown} */
      let payload = null;
      if (typeof resp.text === "function") {
        try {
          const rawText = await resp.text();
          if (rawText) {
            try {
              payload = JSON.parse(rawText);
            } catch (_parseErr) {
              payload = rawText;
            }
          }
        } catch (_readErr) {
          payload = null;
        }
      } else if (typeof resp.json === "function") {
        try {
          payload = await resp.json();
        } catch (_jsonErr) {
          payload = null;
        }
      }
      throw pluginDataStreamError(
        `fetchPluginDataStream ${plugin}/${route}: ${resp.status}`,
        resp.status,
        payload,
      );
    }

    const contentType = String(resp.headers?.get?.("content-type") ?? "").toLowerCase();
    if (!contentType.includes("application/x-ndjson")) {
      const responseBytes = Number(resp.headers?.get?.("content-length"));
      const decode = () => resp.json();
      const recorder = global.metabrowser?.perf;
      const data =
        typeof recorder?.measureAsync === "function"
          ? await recorder.measureAsync("pluginData:decode", decode, {
              plugin,
              response_bytes: Number.isFinite(responseBytes) ? responseBytes : null,
              route,
            })
          : await decode();
      if (data && typeof data === "object" && data.type === "plugin_error") {
        throw pluginDataStreamError(
          typeof data.error === "string" && data.error
            ? data.error
            : "Could not load this view's data.",
          resp.status,
          data,
        );
      }
      return data;
    }

    /** @type {MetabrowserProgressSnapshot | null} */
    let pendingProgress = null;
    /** @type {number | null} */
    let rafId = null;
    let settled = false;

    const cancelPendingProgress = () => {
      pendingProgress = null;
      if (rafId !== null) {
        if (typeof global.cancelAnimationFrame === "function") {
          global.cancelAnimationFrame(rafId);
        }
        rafId = null;
      }
    };

    /** @param {MetabrowserProgressSnapshot} progress */
    const scheduleProgress = (progress) => {
      if (settled || typeof options?.onProgress !== "function") {
        return;
      }
      if (typeof global.requestAnimationFrame === "function") {
        pendingProgress = progress;
        if (rafId === null) {
          rafId = global.requestAnimationFrame(() => {
            rafId = null;
            if (settled || pendingProgress === null) {
              pendingProgress = null;
              return;
            }
            const next = pendingProgress;
            pendingProgress = null;
            options.onProgress?.(next);
          });
        }
      } else {
        options.onProgress(progress);
      }
    };

    /**
     * @param {string} rawLine
     * @returns {{ done: false } | { done: true, value: any }}
     */
    const handleFrameLine = (rawLine) => {
      if (signal?.aborted) {
        throw makeAbortError();
      }
      const parsed = /** @type {unknown} */ (JSON.parse(rawLine));
      if (!parsed || typeof parsed !== "object") {
        throw new Error(`fetchPluginDataStream ${plugin}/${route}: malformed NDJSON frame`);
      }
      const frame = /** @type {Record<string, unknown>} */ (parsed);
      if (frame.type === "progress") {
        if (frame.progress && typeof frame.progress === "object") {
          scheduleProgress(/** @type {MetabrowserProgressSnapshot} */ (frame.progress));
        }
        return { done: false };
      }
      if (frame.type === "batch") {
        const batchProgress =
          frame.progress && typeof frame.progress === "object"
            ? /** @type {MetabrowserProgressSnapshot} */ (frame.progress)
            : undefined;
        options?.onBatch?.(/** @type {any} */ (frame.data), batchProgress);
        if (batchProgress !== undefined) {
          scheduleProgress(batchProgress);
        }
        return { done: false };
      }
      if (frame.type === "result") {
        const resultData = frame.data;
        if (
          resultData &&
          typeof resultData === "object" &&
          /** @type {Record<string, unknown>} */ (resultData).type === "plugin_error"
        ) {
          const pluginErr = /** @type {Record<string, unknown>} */ (resultData);
          throw pluginDataStreamError(
            typeof pluginErr.error === "string" && pluginErr.error
              ? pluginErr.error
              : "Could not load this view's data.",
            resp.status,
            resultData,
          );
        }
        return { done: true, value: resultData };
      }
      if (frame.type === "error") {
        const status =
          typeof frame.status === "number" && Number.isFinite(frame.status) ? frame.status : 500;
        const payload = frame.error ?? null;
        const detail =
          payload &&
          typeof payload === "object" &&
          typeof (/** @type {Record<string, unknown>} */ (payload).error) === "string" &&
          /** @type {Record<string, unknown>} */ (payload).error !== ""
            ? String(/** @type {Record<string, unknown>} */ (payload).error)
            : typeof payload === "string" && payload !== ""
              ? payload
              : `fetchPluginDataStream ${plugin}/${route}: ${status}`;
        throw pluginDataStreamError(detail, status, payload);
      }
      return { done: false };
    };

    if (!resp.body || typeof resp.body.getReader !== "function") {
      try {
        if (signal?.aborted) {
          throw makeAbortError();
        }
        const text = await resp.text();
        if (signal?.aborted) {
          throw makeAbortError();
        }
        for (const part of text.split("\n")) {
          const rawLine = part.trim();
          if (rawLine === "") {
            continue;
          }
          const outcome = handleFrameLine(rawLine);
          if (outcome.done) {
            settled = true;
            cancelPendingProgress();
            return outcome.value;
          }
        }
        throw new Error(
          `fetchPluginDataStream ${plugin}/${route}: stream ended without a terminal frame`,
        );
      } finally {
        settled = true;
        cancelPendingProgress();
      }
    }

    const reader = resp.body.getReader();
    const decoder = new global.TextDecoder("utf-8");
    let readerClosed = false;
    const cancelReaderQuietly = async () => {
      if (readerClosed) {
        return;
      }
      readerClosed = true;
      try {
        await reader.cancel();
      } catch (_cancelErr) {
        // Ignore cancellation failures while unwinding an ended or aborted stream.
      }
    };

    let cleanupAbort = () => {};
    /** @type {Promise<never> | null} */
    let abortPromise = null;
    if (signal) {
      if (signal.aborted) {
        settled = true;
        cancelPendingProgress();
        await cancelReaderQuietly();
        throw makeAbortError();
      }
      /** @type {Array<() => void>} */
      const abortCleanups = [];
      abortPromise = new Promise((_, reject) => {
        const onAbort = () => {
          settled = true;
          cancelPendingProgress();
          void cancelReaderQuietly();
          reject(makeAbortError());
        };
        signal.addEventListener("abort", onAbort, { once: true });
        abortCleanups.push(() => signal.removeEventListener("abort", onAbort));
      });
      abortPromise.catch(() => {});
      cleanupAbort = () => {
        for (const fn of abortCleanups) {
          fn();
        }
      };
    }

    let buffer = "";
    try {
      while (true) {
        const nextChunk = abortPromise
          ? await Promise.race([reader.read(), abortPromise])
          : await reader.read();
        if (nextChunk.done) {
          readerClosed = true;
          buffer += decoder.decode();
          break;
        }
        if (nextChunk.value !== undefined) {
          buffer +=
            typeof nextChunk.value === "string"
              ? nextChunk.value
              : decoder.decode(nextChunk.value, { stream: true });
        }
        let newlineIndex = buffer.indexOf("\n");
        while (newlineIndex !== -1) {
          const rawLine = buffer.slice(0, newlineIndex).trim();
          buffer = buffer.slice(newlineIndex + 1);
          if (rawLine !== "") {
            const outcome = handleFrameLine(rawLine);
            if (outcome.done) {
              settled = true;
              cancelPendingProgress();
              await cancelReaderQuietly();
              return outcome.value;
            }
          }
          newlineIndex = buffer.indexOf("\n");
        }
      }
      for (const part of buffer.split("\n")) {
        const rawLine = part.trim();
        if (rawLine === "") {
          continue;
        }
        const outcome = handleFrameLine(rawLine);
        if (outcome.done) {
          settled = true;
          cancelPendingProgress();
          return outcome.value;
        }
      }
      throw new Error(
        `fetchPluginDataStream ${plugin}/${route}: stream ended without a terminal frame`,
      );
    } finally {
      settled = true;
      cancelPendingProgress();
      cleanupAbort();
      if (!readerClosed) {
        await cancelReaderQuietly();
      }
      try {
        reader.releaseLock?.();
      } catch (_releaseErr) {
        // Ignore if reader lock was already released.
      }
    }
  }

  /** @type {WeakMap<HTMLElement, Map<string, HTMLElement>>} */
  const operationalOwners = new WeakMap();

  /**
   * Build the non-optional event-log query for a failure that ended at *at*.
   *
   * @this {Partial<MetabrowserPublicSdk> | undefined}
   * @param {string | null} at
   * @returns {MetabrowserEventDetailsQuery}
   */
  function failureDetailsQuery(at) {
    return buildFailureDetailsQuery(at, this?.eventReports ?? mb.eventReports ?? null);
  }

  /**
   * @param {string | null} at
   * @param {Pick<MetabrowserEventReports, "page" | "failureWindowS"> | null} reports
   * @returns {MetabrowserEventDetailsQuery}
   */
  function buildFailureDetailsQuery(at, reports) {
    const parsed = typeof at === "string" ? Date.parse(at) : Number.NaN;
    const windowMs = (reports?.failureWindowS ?? 3600) * 1000;
    /** @param {number} ms */
    const utcSecond = (ms) => `${new Date(ms).toISOString().slice(0, 19)}Z`;
    return {
      client: reports?.page ?? null,
      since: Number.isFinite(parsed) ? utcSecond(parsed - windowMs) : null,
      until: Number.isFinite(parsed) ? utcSecond(parsed + 60_000) : null,
    };
  }

  /**
   * A scoped operational status, separate from notices about the content. A detached
   * host stages the same component before a lazy view joins the shell. Diagnostics and
   * event-log history live in the Cloud Status popover (`static/health-status.js`).
   * @type {MetabrowserPublicSdk["mountOperationalStatus"]}
   */
  function mountOperationalStatus(host, options) {
    const document = global.document;
    const element = document.createElement("div");
    element.className = "operational-status";
    element.dataset.scope = options.scope;
    element.hidden = true;
    const message = document.createElement("span");
    message.className = "operational-status-message";
    const spinner = document.createElement("span");
    spinner.className = "mb-loading-mark";
    spinner.append(indexProgressGlyph(document));
    spinner.setAttribute("aria-hidden", "true");
    const text = document.createElement("span");
    text.className = "mb-refreshing-muted";
    message.append(spinner, text);
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "btn";
    const link = document.createElement("a");
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const pending = createLoadingProgress("updating", "");
    element.append(message, retry, link, pending);
    let disposed = false;
    /** @type {MetabrowserOperationalStatus | null} */
    let current = null;
    if (host !== null) {
      const owners = operationalOwners.get(host) ?? new Map();
      const prior = owners.get(options.scope);
      if (prior !== undefined) {
        prior.remove();
      }
      owners.set(options.scope, element);
      operationalOwners.set(host, owners);
      host.append(element);
    }
    retry.addEventListener("click", () => {
      if (!disposed && current?.action?.kind === "activate" && current.action.disabled === false) {
        options.activate();
      }
    });
    /** @param {MetabrowserOperationalStatus | null} model */
    function update(model) {
      const owners = host === null ? null : operationalOwners.get(host);
      if (disposed || (host !== null && owners?.get(options.scope) !== element)) {
        return;
      }
      const focused = document.activeElement;
      current = model;
      element.hidden = model == null;
      if (host !== null) {
        if (model != null) {
          for (const other of owners?.values() ?? []) {
            if (other !== element) {
              other.hidden = true;
            }
          }
        }
        host.hidden = ![...(owners?.values() ?? [])].some((owner) => !owner.hidden);
      }
      const busy = model?.busy === true;
      const working = model?.state === "working";
      pending.hidden = !working;
      message.hidden = working;
      text.classList.toggle("mb-refreshing", busy && !working);
      if (working && pending.getAttribute("aria-label") !== model.text) {
        pending.setAttribute("aria-label", model.text);
      }
      spinner.classList.toggle("mb-delayed-loading", model?.retrying === true);
      spinner.hidden = model?.retrying !== true;
      const role = model?.state === "failed" ? "alert" : "status";
      if (message.getAttribute("role") !== role) {
        message.setAttribute("role", role);
      }
      if (busy) {
        message.setAttribute("aria-busy", "true");
      } else {
        message.removeAttribute("aria-busy");
      }
      const copy = working ? "" : (model?.text ?? "");
      if (text.textContent !== copy) {
        text.textContent = copy;
      }
      const action = model?.action ?? null;
      const isActivate = action?.kind === "activate";
      const isLink = action?.kind === "link";
      retry.hidden = !isActivate;
      link.hidden = !isLink;
      const retryLabel = isActivate ? action.label : "";
      if (retry.textContent !== retryLabel) {
        retry.textContent = retryLabel;
      }
      retry.setAttribute("aria-disabled", String(!(isActivate && !action.disabled)));
      const linkLabel = isLink ? action.label : "";
      if (link.textContent !== linkLabel) {
        link.textContent = linkLabel;
      }
      if (isLink) {
        link.href = action.href;
      } else {
        link.removeAttribute("href");
      }
      if ((focused === retry && retry.hidden) || (focused === link && link.hidden)) {
        options.restoreFocus();
      }
    }
    update(null);
    return {
      element,
      update,
      dispose() {
        update(null);
        disposed = true;
        if (host !== null) {
          const owners = operationalOwners.get(host);
          if (owners?.get(options.scope) === element) {
            owners.delete(options.scope);
          }
        }
        element.remove();
      },
    };
  }

  /**
   * Decide what a live comparison surface does when a newer comparison answer arrives.
   *
   * Every live surface follows new data automatically by default ("Automatic Live Updates"
   * in docs/design-system.md). `"offer"` is structurally unreachable unless `pinned === true`
   * (the reader explicitly navigated back to or pinned an earlier comparison).
   *
   * @type {Window["metabrowser"]["resolveLiveComparison"]}
   */
  const resolveLiveComparison = (input) => {
    if (input.nextKey === null) {
      return input.drawnKey === null ? "wait" : "keep";
    }
    if (input.drawnKey === null) {
      return "show";
    }
    if (input.nextKey === input.drawnKey) {
      return "keep";
    }
    if (input.equivalent === true) {
      return input.kept === false ? "follow" : "keep";
    }
    if (input.pinned === true) {
      return "offer";
    }
    if (input.pending === true && input.kept !== false) {
      return "hold";
    }
    return "follow";
  };

  /**
   * Track ownership across async view replacements and centrally dispose obsolete handles.
   *
   * @type {Window["metabrowser"]["createMountClaim"]}
   */
  const createMountClaim = () => {
    let current = 0;
    /** @type {{ dispose?: () => void } | null} */
    let active = null;
    /** @type {((handle: any) => void) | null} */
    let activeDispose = null;
    /** @param {any} handle @param {((handle: any) => void) | undefined} disposeHandle */
    const disposeOf = (handle, disposeHandle) => {
      if (handle == null) {
        return;
      }
      if (typeof disposeHandle === "function") {
        disposeHandle(handle);
      } else if (typeof handle.dispose === "function") {
        handle.dispose();
      }
    };
    return {
      claim() {
        current += 1;
        return current;
      },
      isCurrent(token) {
        return token === current && current > 0;
      },
      commit(token, handle, disposeHandle) {
        if (token !== current || current === 0) {
          disposeOf(handle, disposeHandle);
          return false;
        }
        if (active !== null && active !== handle) {
          const previous = active;
          const previousDispose = activeDispose;
          active = null;
          activeDispose = null;
          try {
            disposeOf(previous, previousDispose ?? undefined);
          } catch (error) {
            disposeOf(handle, disposeHandle);
            throw error;
          }
          if (token !== current) {
            disposeOf(handle, disposeHandle);
            return false;
          }
        }
        active = handle ?? null;
        activeDispose = typeof disposeHandle === "function" ? disposeHandle : null;
        return true;
      },
      invalidate() {
        current += 1;
        if (active !== null) {
          const previous = active;
          const previousDispose = activeDispose;
          active = null;
          activeDispose = null;
          disposeOf(previous, previousDispose ?? undefined);
        }
      },
      currentHandle() {
        return active;
      },
    };
  };

  /**
   * Apply a live-comparison event (`answer`, `goBack`, `takeLatest`, `retireEarlier`,
   * `reset`) on top of `resolveLiveComparison`, returning one unified state for the view,
   * history, and controls. Only `goBack` can create `pinned: true`; `offer` is only non-null
   * when `pinned === true`, differs from `drawn`, and targets the latest comparison; and an
   * upstream answer matching `drawn` clears `pinned` and `offer` automatically.
   *
   * @type {Window["metabrowser"]["transitionLiveComparison"]}
   */
  const transitionLiveComparison = (state, event) => {
    const drawn = state.drawn ?? null;
    const pinned = state.pinned === true;
    const followed = state.followed ?? null;
    const currentOffer =
      pinned && state.offer != null && drawn !== null && state.offer.key !== drawn.key
        ? state.offer
        : null;
    if (event.type === "reset") {
      return { action: "reset", drawn: null, pinned: false, followed: null, offer: null };
    }
    if (event.type === "retireEarlier") {
      return { action: "retireEarlier", drawn, pinned, followed: null, offer: currentOffer };
    }
    if (event.type === "takeLatest") {
      const latest = event.target !== undefined ? event.target : currentOffer;
      if (latest === null) {
        return { action: "keep", drawn, pinned, followed, offer: currentOffer };
      }
      if (drawn !== null && latest.key === drawn.key) {
        return { action: "keep", drawn, pinned: false, followed, offer: null };
      }
      return {
        action: "takeLatest",
        drawn: latest,
        pinned: false,
        followed: event.keepEarlier === true && drawn !== null ? drawn : null,
        offer: null,
      };
    }
    if (event.type === "goBack") {
      const earlier = event.target !== undefined ? event.target : followed;
      if (earlier === null) {
        return { action: "keep", drawn, pinned, followed, offer: currentOffer };
      }
      const candidateOffer = event.offer !== undefined ? event.offer : drawn;
      if (candidateOffer !== null && candidateOffer.key === earlier.key) {
        return {
          action: drawn === null ? "show" : drawn.key === earlier.key ? "keep" : "follow",
          drawn: earlier,
          pinned: false,
          followed: null,
          offer: null,
        };
      }
      if (drawn !== null && earlier.key === drawn.key) {
        return { action: "keep", drawn, pinned, followed, offer: currentOffer };
      }
      const offer =
        candidateOffer !== null && candidateOffer.key !== earlier.key ? candidateOffer : null;
      return { action: "goBack", drawn: earlier, pinned: true, followed: null, offer };
    }
    const next = event.next ?? null;
    const action = resolveLiveComparison({
      drawnKey: drawn?.key ?? null,
      nextKey: next?.key ?? null,
      equivalent: event.equivalent,
      pending: event.pending,
      pinned,
      kept: event.kept,
    });
    if (action === "wait") {
      return { action, drawn: null, pinned: false, followed: null, offer: null };
    }
    if (action === "show") {
      return { action, drawn: next, pinned: false, followed: null, offer: null };
    }
    if (action === "follow") {
      const nextFollowed =
        event.keepEarlier === false || next === null
          ? null
          : event.equivalent === true
            ? followed !== null && followed.key !== next.key
              ? followed
              : null
            : drawn !== null && drawn.key !== next.key
              ? drawn
              : null;
      return { action, drawn: next, pinned: false, followed: nextFollowed, offer: null };
    }
    if (action === "offer") {
      return { action, drawn, pinned: true, followed: null, offer: next };
    }
    if (action === "hold") {
      return {
        action,
        drawn,
        pinned: false,
        followed: event.keepEarlier === false ? null : followed,
        offer: null,
      };
    }
    const reverted =
      next !== null && drawn !== null && (next.key === drawn.key || event.equivalent === true);
    const nextPinned = reverted ? false : pinned;
    const nextFollowed =
      nextPinned || event.keepEarlier === false
        ? null
        : followed !== null && drawn !== null && followed.key !== drawn.key
          ? followed
          : null;
    return { action: "keep", drawn, pinned: nextPinned, followed: nextFollowed, offer: null };
  };

  /**
   * The `scrollTop` that keeps an anchored row at its previous viewport offset in a
   * virtualized fixed-row-height list when rows are inserted or removed above it.
   *
   * @type {Window["metabrowser"]["anchoredScrollTop"]}
   */
  const anchoredScrollTop = (input) => {
    const fallback = Number.isFinite(input.fallbackTop) ? Math.max(0, input.fallbackTop) : 0;
    if (
      !Number.isFinite(input.anchorIndex) ||
      input.anchorIndex < 0 ||
      !Number.isFinite(input.rowHeight) ||
      !(input.rowHeight > 0) ||
      !Number.isFinite(input.offset)
    ) {
      return fallback;
    }
    const target = input.anchorIndex * input.rowHeight + input.offset;
    return Number.isFinite(target) ? Math.max(0, target) : fallback;
  };

  /**
   * Run *mutate* while keeping an anchored element stationary inside *scroller* when
   * content above it grows or shrinks. Leaves `scrollTop` untouched at the top of the
   * scroller (`scrollTop <= 0`) or when the anchor element is absent before or after.
   *
   * @type {Window["metabrowser"]["preserveScrollAnchor"]}
   */
  const preserveScrollAnchor = (scroller, readAnchor, mutate) => {
    if (scroller === null || scroller.scrollTop <= 0) {
      mutate();
      return;
    }
    const captured = readAnchor();
    if (captured === null) {
      mutate();
      return;
    }
    const before = "element" in captured ? captured.element : captured;
    const resolve = "element" in captured ? captured.resolve : undefined;
    if (
      !before.isConnected ||
      typeof before.getBoundingClientRect !== "function" ||
      typeof scroller.getBoundingClientRect !== "function"
    ) {
      mutate();
      return;
    }
    const beforeOffset = before.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    mutate();
    const after = before.isConnected ? before : (resolve?.() ?? null);
    if (after === null || !after.isConnected || typeof after.getBoundingClientRect !== "function") {
      return;
    }
    const afterOffset = after.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    const delta = afterOffset - beforeOffset;
    if (Number.isFinite(delta) && Math.abs(delta) > 0.5) {
      scroller.scrollTop = Math.max(0, scroller.scrollTop + delta);
    }
  };

  const DEFAULT_INFINITE_SCROLL_ROOT_MARGIN = "0px 0px 400px 0px";

  /**
   * Parse the bottom pixel lookahead from a CSS `rootMargin` string (1–4 values).
   *
   * @param {string} margin
   * @returns {number}
   */
  function parseBottomMarginPx(margin) {
    const parts = String(margin || "")
      .trim()
      .split(/\s+/)
      .filter(Boolean);
    const bottomToken = parts.length >= 3 ? parts[2] : (parts[0] ?? "400px");
    const parsed = Number.parseFloat(bottomToken);
    return Number.isFinite(parsed) ? Math.max(0, parsed) : 400;
  }

  /**
   * @param {Node | null | undefined} ancestor
   * @param {Node | null | undefined} node
   * @returns {boolean}
   */
  function isNodeAncestor(ancestor, node) {
    if (!ancestor || !node) {
      return false;
    }
    /** @type {Node | null} */
    let cur = node;
    while (cur) {
      if (cur === ancestor) {
        return true;
      }
      cur = cur.parentNode;
    }
    return false;
  }

  /**
   * @param {HTMLElement} node
   * @returns {boolean}
   */
  function isHiddenInTree(node) {
    /** @type {Node | null} */
    let cur = node;
    while (cur) {
      const el = /** @type {HTMLElement} */ (cur);
      const surfaceState =
        el.dataset?.surfaceState ?? el.getAttribute?.("data-surface-state") ?? null;
      const subtabState = el.dataset?.subtabState ?? el.getAttribute?.("data-subtab-state") ?? null;
      if (
        el.hidden === true ||
        el.hasAttribute?.("hidden") === true ||
        el.inert === true ||
        el.hasAttribute?.("inert") === true ||
        el.style?.display === "none" ||
        surfaceState === "suspended" ||
        surfaceState === "staged" ||
        subtabState === "suspended" ||
        el.classList?.contains("preview-file-stage") ||
        el.classList?.contains("view-tab-panel-hidden")
      ) {
        return true;
      }
      cur = cur.parentNode;
    }
    return false;
  }

  /**
   * Find the nearest scrollable ancestor containing *node*, or `null` for the viewport.
   *
   * @param {HTMLElement} node
   * @returns {HTMLElement | null}
   */
  function findInfiniteScrollRoot(node) {
    const view = node.ownerDocument?.defaultView ?? global;
    const getStyle = typeof view?.getComputedStyle === "function" ? view.getComputedStyle : null;
    /** @type {Node | null} */
    let cur = node.parentNode;
    /** @type {HTMLElement | null} */
    let measuredFallback = null;
    /** @type {HTMLElement | null} */
    let topElement = null;
    while (
      cur &&
      (cur.nodeType === 1 ||
        typeof (/** @type {HTMLElement} */ (cur).tagName) === "string" ||
        typeof (/** @type {HTMLElement} */ (cur).localName) === "string")
    ) {
      const el = /** @type {HTMLElement} */ (cur);
      if (
        el.id === "preview-pane" ||
        el.classList?.contains("preview-pane") ||
        el.classList?.contains("network-status-body") ||
        el.classList?.contains("tree-content")
      ) {
        return el;
      }
      if (el.localName !== "body" && el.localName !== "html") {
        if (getStyle) {
          try {
            const overflowY = getStyle(el)?.overflowY;
            if (overflowY === "auto" || overflowY === "scroll") {
              return el;
            }
          } catch {
            // Minimal fake DOM elements may not support getComputedStyle.
          }
        } else if (typeof el.scrollHeight === "number" && el.scrollHeight > 0) {
          measuredFallback = el;
        }
        topElement = el;
      }
      cur = cur.parentNode;
    }
    if (getStyle !== null) {
      return null;
    }
    return measuredFallback ?? topElement;
  }

  /**
   * Evaluate whether *scroller* has measured geometry and is within *lookaheadPx* of its
   * bottom (including short viewports whose rendered rows do not yet overflow *scroller*).
   *
   * @param {HTMLElement | null} scroller
   * @param {number} lookaheadPx
   * @returns {"near" | "far" | "unknown"}
   */
  function checkScrollGeometry(scroller, lookaheadPx) {
    if (!scroller) {
      return "unknown";
    }
    const clientHeight = scroller.clientHeight;
    const scrollHeight = scroller.scrollHeight;
    if (
      typeof clientHeight !== "number" ||
      typeof scrollHeight !== "number" ||
      !Number.isFinite(clientHeight) ||
      !Number.isFinite(scrollHeight) ||
      clientHeight <= 0 ||
      scrollHeight <= 0
    ) {
      return "unknown";
    }
    const scrollTop =
      typeof scroller.scrollTop === "number" && Number.isFinite(scroller.scrollTop)
        ? scroller.scrollTop
        : 0;
    return scrollHeight - (scrollTop + clientHeight) <= lookaheadPx ? "near" : "far";
  }

  /**
   * Mount an automatic scroll-driven pagination sentinel inside *host*
   * (docs/design-system.md, "Automatic Scroll-Driven Pagination").
   *
   * @type {Window["metabrowser"]["mountInfiniteScrollSentinel"]}
   */
  const mountInfiniteScrollSentinel = (host, options) => {
    const doc = options.doc ?? host.ownerDocument ?? global.document;
    const rootMargin =
      typeof options.rootMargin === "string" && options.rootMargin.trim()
        ? options.rootMargin.trim()
        : DEFAULT_INFINITE_SCROLL_ROOT_MARGIN;
    const lookaheadPx = parseBottomMarginPx(rootMargin);
    const hasCustomError = typeof options.hasError === "function";

    const sentinel = doc.createElement("div");
    sentinel.className = "mb-infinite-scroll-sentinel";
    sentinel.setAttribute("data-mb-infinite-sentinel", "");
    sentinel.setAttribute("data-state", "idle");
    sentinel.hidden = true;

    const progress = createLoadingProgress("updating", options.label, doc);
    progress.hidden = true;

    const errorHost = doc.createElement("div");
    errorHost.className = "mb-infinite-scroll-error";
    errorHost.hidden = true;

    sentinel.append(progress, errorHost);

    const MAX_CONSECUTIVE_AUTO_REFILLS = 4;
    let disposed = options.signal?.aborted === true;
    let intersecting = false;
    let prevLoading = false;
    let prevReady = false;
    let recheckQueued = false;
    let requestToken = 0;
    let activeToken = 0;
    let sawLoadingDuringRequest = false;
    let pausedForScroll = false;
    /** @type {number | null} */
    let pausedHeight = null;
    let consecutiveAutoRefills = 0;
    /** @type {string | null} */
    let internalError = null;
    /** @type {string | null} */
    let renderedErrorText = null;
    /** @type {IntersectionObserver | null} */
    let observer = null;
    /** @type {HTMLElement | null | undefined} */
    let observedRoot;
    /** @type {HTMLElement | null} */
    let scrollListenerTarget = null;

    if (!disposed) {
      host.append(sentinel);
    }

    /** @returns {HTMLElement | null} */
    function resolveScroller() {
      if (options.scroller !== undefined) {
        return options.scroller;
      }
      return findInfiniteScrollRoot(sentinel);
    }

    /** @returns {number | null} */
    function measureScrollHeight() {
      const scroller = resolveScroller();
      const target = scroller ?? doc.documentElement ?? doc.body ?? null;
      const height = target?.scrollHeight;
      return typeof height === "number" && Number.isFinite(height) ? height : null;
    }

    function resetAutoPause() {
      pausedForScroll = false;
      pausedHeight = null;
      consecutiveAutoRefills = 0;
    }

    /** @returns {boolean} */
    function currentHasError() {
      return (hasCustomError && Boolean(options.hasError?.())) || internalError !== null;
    }

    /** @returns {string} */
    function currentErrorText() {
      const fromOpt = options.errorMessage?.();
      if (typeof fromOpt === "string" && fromOpt.trim()) {
        return fromOpt.trim();
      }
      if (typeof internalError === "string" && internalError.trim()) {
        return internalError.trim();
      }
      return "Could not read the next page.";
    }

    function detachScrollListener() {
      if (scrollListenerTarget !== null) {
        scrollListenerTarget.removeEventListener?.("scroll", onScrollFallback);
        scrollListenerTarget = null;
      }
    }

    function ensureObserver() {
      if (disposed) {
        return;
      }
      const view = doc.defaultView ?? global;
      const IO =
        typeof view?.IntersectionObserver === "function"
          ? view.IntersectionObserver
          : typeof global.IntersectionObserver === "function"
            ? global.IntersectionObserver
            : null;
      const scroller = resolveScroller();
      const validRoot = scroller !== null && isNodeAncestor(scroller, sentinel) ? scroller : null;

      if (IO !== null) {
        detachScrollListener();
        if (observer === null || observedRoot !== validRoot) {
          observer?.disconnect();
          observedRoot = validRoot;
          observer = new IO(
            (entries) => {
              if (disposed) {
                return;
              }
              const nextIntersecting = entries.some((entry) => entry.isIntersecting);
              if (!nextIntersecting) {
                resetAutoPause();
              }
              intersecting = nextIntersecting;
              if (intersecting) {
                triggerLoadMore();
              }
            },
            { root: validRoot, rootMargin },
          );
          observer.observe(sentinel);
        }
        return;
      }

      if (scrollListenerTarget !== validRoot) {
        detachScrollListener();
        if (validRoot !== null && typeof validRoot.addEventListener === "function") {
          scrollListenerTarget = validRoot;
          validRoot.addEventListener("scroll", onScrollFallback, { passive: true });
        }
      }
    }

    /**
     * @param {() => unknown} invoke
     * @param {boolean} auto
     * @returns {boolean} True when *invoke* returned a Promise.
     */
    function runRequest(invoke, auto) {
      if (disposed) {
        return false;
      }
      const token = ++requestToken;
      activeToken = token;
      internalError = null;
      sawLoadingDuringRequest = false;
      const heightBefore = auto ? measureScrollHeight() : null;
      const hadHeightMetric = heightBefore !== null && heightBefore > 0;
      if (auto) {
        consecutiveAutoRefills += 1;
      }
      /** @type {unknown} */
      let result;
      try {
        result = invoke();
      } catch {
        if (activeToken === token) {
          activeToken = 0;
        }
        internalError = "Could not read the next page.";
        sync(false);
        return false;
      }
      if (options.isLoading()) {
        sawLoadingDuringRequest = true;
      }
      if (result && typeof (/** @type {Promise<unknown>} */ (result).then) === "function") {
        void Promise.resolve(result).then(
          () => {
            if (activeToken === token) {
              activeToken = 0;
            }
            if (disposed) {
              return;
            }
            if (auto && options.canLoadMore() && !options.isLoading() && !currentHasError()) {
              const heightAfter = measureScrollHeight();
              const noHeightGrowth = hadHeightMetric && heightAfter === heightBefore;
              const noLoadingTransition = !sawLoadingDuringRequest;
              const hitCap = consecutiveAutoRefills >= MAX_CONSECUTIVE_AUTO_REFILLS;
              if (noHeightGrowth || noLoadingTransition || hitCap) {
                pausedForScroll = true;
                pausedHeight = heightAfter;
                sync(false);
                return;
              }
            }
            sync(true);
          },
          () => {
            if (activeToken === token) {
              activeToken = 0;
            }
            if (!disposed) {
              internalError = "Could not read the next page.";
              sync(false);
            }
          },
        );
        return true;
      }
      if (activeToken === token) {
        activeToken = 0;
      }
      if (
        auto &&
        !disposed &&
        options.canLoadMore() &&
        !options.isLoading() &&
        !currentHasError()
      ) {
        const heightAfter = measureScrollHeight();
        if (
          !sawLoadingDuringRequest ||
          (hadHeightMetric && heightAfter === heightBefore) ||
          consecutiveAutoRefills >= MAX_CONSECUTIVE_AUTO_REFILLS
        ) {
          pausedForScroll = true;
          pausedHeight = heightAfter;
        }
      }
      return false;
    }

    function triggerLoadMore() {
      if (
        disposed ||
        pausedForScroll ||
        activeToken !== 0 ||
        !options.canLoadMore() ||
        options.isLoading() ||
        currentHasError() ||
        isHiddenInTree(sentinel)
      ) {
        return;
      }
      runRequest(options.onLoadMore, true);
    }

    function handleRetry() {
      if (disposed || activeToken !== 0 || options.isLoading()) {
        return;
      }
      internalError = null;
      renderedErrorText = null;
      resetAutoPause();
      const retryFn = typeof options.onRetry === "function" ? options.onRetry : options.onLoadMore;
      const isAsync = runRequest(retryFn, false);
      if (!disposed && !isAsync && !hasCustomError && !options.isLoading()) {
        sync(false);
      }
    }

    function onScrollFallback() {
      if (disposed || isHiddenInTree(sentinel)) {
        return;
      }
      resetAutoPause();
      const scroller = resolveScroller();
      if (checkScrollGeometry(scroller, lookaheadPx) === "near") {
        triggerLoadMore();
      }
    }

    function queueRecheck() {
      if (disposed || recheckQueued || pausedForScroll) {
        return;
      }
      recheckQueued = true;
      void Promise.resolve().then(() => {
        recheckQueued = false;
        if (
          disposed ||
          pausedForScroll ||
          activeToken !== 0 ||
          !options.canLoadMore() ||
          options.isLoading() ||
          currentHasError() ||
          isHiddenInTree(sentinel)
        ) {
          return;
        }
        if (observer !== null) {
          intersecting = false;
          observer.disconnect();
          observer.observe(sentinel);
          return;
        }
        const scroller = resolveScroller();
        if (checkScrollGeometry(scroller, lookaheadPx) === "near") {
          triggerLoadMore();
        }
      });
    }

    /** @param {boolean} [allowRecheck] */
    function sync(allowRecheck = true) {
      if (disposed) {
        return;
      }
      ensureObserver();
      const canMore = Boolean(options.canLoadMore());
      const loading = Boolean(options.isLoading());
      if (loading) {
        internalError = null;
        if (activeToken !== 0) {
          sawLoadingDuringRequest = true;
        }
      }
      const errored = currentHasError();

      if (!canMore) {
        resetAutoPause();
      } else if (pausedForScroll && pausedHeight !== null) {
        const currentHeight = measureScrollHeight();
        if (currentHeight !== null && currentHeight !== pausedHeight) {
          resetAutoPause();
        }
      }

      if (prevLoading && !loading) {
        activeToken = 0;
      }

      if (errored) {
        sentinel.hidden = false;
        sentinel.setAttribute("data-state", "error");
        progress.hidden = true;
        const msg = currentErrorText();
        if (renderedErrorText !== msg || errorHost.hidden) {
          renderedErrorText = msg;
          errorHost.replaceChildren(
            renderInlineNotice({
              severity: "error",
              text: msg,
              actionLabel: "Retry",
              onAction: handleRetry,
              doc,
            }),
          );
          errorHost.hidden = false;
        }
      } else if (loading) {
        sentinel.hidden = false;
        sentinel.setAttribute("data-state", "loading");
        progress.hidden = false;
        if (!errorHost.hidden) {
          errorHost.hidden = true;
          errorHost.replaceChildren();
          renderedErrorText = null;
        }
      } else if (canMore) {
        sentinel.hidden = false;
        sentinel.setAttribute("data-state", "ready");
        progress.hidden = true;
        if (!errorHost.hidden) {
          errorHost.hidden = true;
          errorHost.replaceChildren();
          renderedErrorText = null;
        }
      } else {
        sentinel.hidden = true;
        sentinel.setAttribute("data-state", "idle");
        progress.hidden = true;
        if (!errorHost.hidden) {
          errorHost.hidden = true;
          errorHost.replaceChildren();
          renderedErrorText = null;
        }
      }

      const nowReady = canMore && !loading && !errored;
      const becameReady = nowReady && (prevLoading || !prevReady);
      prevLoading = loading;
      prevReady = nowReady;

      if (allowRecheck && nowReady && !pausedForScroll && (becameReady || intersecting)) {
        queueRecheck();
      }
    }

    function check() {
      if (disposed) {
        return;
      }
      resetAutoPause();
      ensureObserver();
      if (
        activeToken !== 0 ||
        !options.canLoadMore() ||
        options.isLoading() ||
        currentHasError() ||
        isHiddenInTree(sentinel)
      ) {
        return;
      }
      const scroller = resolveScroller();
      const geometry = checkScrollGeometry(scroller, lookaheadPx);
      if (geometry === "near") {
        triggerLoadMore();
        return;
      }
      if (geometry === "far") {
        return;
      }
      if (observer !== null) {
        if (intersecting) {
          triggerLoadMore();
        } else {
          intersecting = false;
          observer.disconnect();
          observer.observe(sentinel);
        }
        return;
      }
      triggerLoadMore();
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      activeToken = 0;
      intersecting = false;
      observer?.disconnect();
      observer = null;
      observedRoot = undefined;
      detachScrollListener();
      options.signal?.removeEventListener("abort", dispose);
      sentinel.remove();
    }

    if (!disposed) {
      options.signal?.addEventListener("abort", dispose, { once: true });
      sync();
    }

    return Object.freeze({
      sync,
      check,
      element: sentinel,
      dispose,
    });
  };

  /** @type {Window["metabrowser"]["mountStructuredNodeTable"]} */
  const mountStructuredNodeTable = async (host, readPage, options) => {
    const [{ mountNodeTable }] = await Promise.all([
      import("./structured-node-table.js"),
      _loadStylesheet("/static/structured-tree.css").catch(() => {}),
    ]);
    return mountNodeTable(host, readPage, { partialNotice: partialNoticeHtml, ...options });
  };

  /** @type {Window["metabrowser"]["createStructuredPageReader"]} */
  const createStructuredPageReader = async (path, options) => {
    const { createStructuredPageReader: create } = await import("./structured-page-reader.js");
    return create(mb.fetchPluginData, path, options);
  };
  /** @type {Window["metabrowser"]["mountStructuredExcerpt"]} */
  const mountStructuredExcerpt = async (host, options) => {
    const { mountStructuredExcerpt: mount } = await import("./structured-excerpt.js");
    return mount(host, mb, options);
  };
  /** @type {Window["metabrowser"]["createCopyButton"]} */
  const createCopyButton = async (doc, label, readText, signal) => {
    const { createCopyButton: create } = await import("./copy-button.js");
    return create(doc, label, readText, signal);
  };

  // ── Object store, collections, projections, and views (mb.objects) ────────────
  //
  // Lives in the single `sdk-views` on-demand bundle so every view and plugin sees
  // `window.metabrowser.objects` synchronously with zero eager startup bytes and zero extra
  // waterfall round trips. `window.MetabrowserObjectStore.createObjectStore` is a pure
  // factory tested directly in Node (`tests/dom/object-store-session.js`).

  const OBJECT_TYPE_TOKEN_RE = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/;
  const OBJECT_UTC_TIMESTAMP_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
  const OBJECT_VALID_SHAPES = new Set(["nav-row", "wide-row", "card", "page"]);
  const OBJECT_VALID_SCOPES = new Set(["revision", "repository", "root"]);
  const OBJECT_VALID_FRESHNESS = new Set([
    "absent",
    "pending",
    "current",
    "stale",
    "refreshing",
    "error",
  ]);
  const DEFAULT_MAX_TYPE_ENTRIES = 2000;
  const DEFAULT_MAX_IDLE_PROJECTIONS = 64;
  // The longest delay `setTimeout` keeps: past it, browsers and Node fire at once. A later
  // revalidation fires at this bound, reads again, and is armed again from the answer.
  const MAX_TIMER_DELAY_MS = 2 ** 31 - 1;
  // The least a projection's revalidation waits, and its first wait when the time its value
  // names is not ahead: an answer that still names a hold already due, or a read that
  // failed. The server lifts a hold within 10 ms of its `retry_at` (measured), but a browser
  // whose clock runs ahead of the server's (`metab remote`) reads too early and is refused:
  // 30 ms ahead was enough in Chromium, and one or two waits of two seconds cleared clocks up
  // to 3 s apart. As the floor of every wait it also bounds how often a server can be read.
  const REVALIDATION_RETRY_MS = 2000;
  // Each wait for a time that is still not ahead doubles, to this. The hold's sentence names
  // a minute ("Next attempt after 5:04 PM"), so a lift seen within a minute keeps it true to
  // its own precision.
  const REVALIDATION_RETRY_MAX_MS = 60_000;
  const GENERATION_PAIR_RE = /^(\d+):(\d+)$/;

  /** @param {string} value */
  function hasControlChar(value) {
    for (let i = 0; i < value.length; i += 1) {
      const code = value.charCodeAt(i);
      if (code <= 0x1f || code === 0x7f) {
        return true;
      }
    }
    return false;
  }

  /**
   * Validate an object `href` before admitting it to the store or painting `<a href>`.
   * Allows root-relative paths (`/` excluding protocol-relative `//` and `/\`), in-document
   * fragments (`#`), and explicit `http:` / `https:` URLs; rejects `javascript:`, `data:`,
   * `vbscript:`, control characters, and whitespace-padded schemes.
   *
   * @param {unknown} href
   * @returns {boolean}
   */
  function isSafeObjectHref(href) {
    if (typeof href !== "string" || href.length === 0 || href !== href.trim()) {
      return false;
    }
    if (hasControlChar(href)) {
      return false;
    }
    if (href.startsWith("#")) {
      return true;
    }
    if (href.startsWith("/")) {
      return !href.startsWith("//") && !href.startsWith("/\\");
    }
    if (/^https?:\/\//i.test(href)) {
      try {
        const parsed = new URL(href);
        return parsed.protocol === "http:" || parsed.protocol === "https:";
      } catch {
        return false;
      }
    }
    return false;
  }

  /**
   * Deterministic canonical key for an object reference `{type, id, parent?}`. Top-level
   * references encode as `${type}\0${id}`; parented references encode a length-prefixed
   * recursive parent chain led by `\x01` so they cannot collide with top-level keys.
   *
   * @param {MetabrowserObjectRef} ref
   * @param {Set<unknown>} [seen]
   * @returns {string}
   */
  function canonicalObjectKey(ref, seen) {
    if (
      !ref ||
      typeof ref !== "object" ||
      typeof ref.type !== "string" ||
      !OBJECT_TYPE_TOKEN_RE.test(ref.type) ||
      typeof ref.id !== "string"
    ) {
      throw new TypeError("object reference requires canonical type and string id");
    }
    if (ref.parent === undefined || ref.parent === null) {
      return `${ref.type}\0${ref.id}`;
    }
    const visited = seen ?? new Set();
    if (visited.has(ref)) {
      throw new TypeError("object reference parent chain must be acyclic");
    }
    visited.add(ref);
    const parentKey = canonicalObjectKey(ref.parent, visited);
    return `\x01${parentKey.length}:${parentKey}\0${ref.type}\0${ref.id}`;
  }

  /**
   * Deterministic canonical key for `{name, params?, parent?}`. Refuses pagination cursor
   * `after` in `params`.
   *
   * @param {{name: string, params?: Record<string, string | readonly string[]> | null, parent?: {type: string, id: string} | null}} ref
   * @returns {string}
   */
  function canonicalParameterizedKey(ref) {
    if (
      !ref ||
      typeof ref !== "object" ||
      typeof ref.name !== "string" ||
      !OBJECT_TYPE_TOKEN_RE.test(ref.name)
    ) {
      throw new TypeError("collection/projection reference requires canonical lowercase name");
    }
    const params = ref.params && typeof ref.params === "object" ? ref.params : {};
    const paramKeys = Object.keys(params).sort();
    const parts = [];
    for (const key of paramKeys) {
      if (key === "after") {
        throw new TypeError(
          "collection/projection params must not include pagination cursor 'after'",
        );
      }
      const value = params[key];
      if (Array.isArray(value)) {
        for (const item of value) {
          if (item !== undefined) {
            parts.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(item))}`);
          }
        }
      } else if (value !== undefined) {
        parts.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`);
      }
    }
    const parentPart = ref.parent ? canonicalObjectKey(ref.parent) : "";
    return `${ref.name}\0${parentPart}\0${parts.join("&")}`;
  }

  /**
   * Strict header validation run on every object entering the store.
   *
   * @param {unknown} raw
   * @returns {MetabrowserObjectRecord}
   */
  function validateObjectHeader(raw) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      throw new TypeError("object record must be a plain object");
    }
    const obj = /** @type {Record<string, unknown>} */ (raw);
    if (typeof obj.type !== "string" || !OBJECT_TYPE_TOKEN_RE.test(obj.type)) {
      throw new TypeError(`invalid object type: ${String(obj.type)}`);
    }
    if (typeof obj.id !== "string") {
      throw new TypeError(`object ${obj.type} requires string id`);
    }
    if (obj.parent !== undefined && obj.parent !== null) {
      canonicalObjectKey(/** @type {MetabrowserObjectRef} */ (obj.parent));
    }
    if (!isSafeObjectHref(obj.href)) {
      throw new TypeError(`object ${obj.type}/${obj.id} requires safe href`);
    }
    if (typeof obj.title !== "string") {
      throw new TypeError(`object ${obj.type}/${obj.id} requires string title`);
    }
    if (
      obj.updated_at !== null &&
      obj.updated_at !== undefined &&
      (typeof obj.updated_at !== "string" || !OBJECT_UTC_TIMESTAMP_RE.test(obj.updated_at))
    ) {
      throw new TypeError(`object ${obj.type}/${obj.id} has invalid updated_at timestamp`);
    }
    if (obj.actor !== null && obj.actor !== undefined) {
      if (typeof obj.actor !== "object" || Array.isArray(obj.actor)) {
        throw new TypeError(`object ${obj.type}/${obj.id} actor must be an object or null`);
      }
      const actor = /** @type {Record<string, unknown>} */ (obj.actor);
      if (typeof actor.name !== "string") {
        throw new TypeError(`object ${obj.type}/${obj.id} actor requires string name`);
      }
    }
    return /** @type {MetabrowserObjectRecord} */ ({
      ...obj,
      updated_at: obj.updated_at === undefined ? null : obj.updated_at,
      actor: obj.actor === undefined ? null : obj.actor,
    });
  }

  /**
   * Compare two fixed-width UTC-second timestamps (`null` sorts older than any timestamp).
   *
   * @param {string | null} candidate
   * @param {string | null} current
   * @returns {boolean}
   */
  function isStrictlyNewerTimestamp(candidate, current) {
    if (candidate === null) {
      return false;
    }
    if (current === null) {
      return true;
    }
    return candidate > current;
  }

  /**
   * Decide whether *candidate* generation or facet revision supersedes *current*.
   * Finite numbers and `<epoch>:<seq>` pairs are ordered monotonically, non-finite numbers
   * (`NaN`, `Infinity`) are rejected, and distinct opaque string tokens supersede one another.
   *
   * @param {string | number | null} candidate
   * @param {string | number | null} current
   * @returns {boolean}
   */
  function isNewerGeneration(candidate, current) {
    if (candidate === null || (typeof candidate === "number" && !Number.isFinite(candidate))) {
      return false;
    }
    if (current === null) {
      return true;
    }
    if (typeof candidate === "number" && typeof current === "number") {
      return Number.isFinite(current) ? candidate > current : true;
    }
    if (typeof candidate === "string" && typeof current === "string") {
      const candMatch = GENERATION_PAIR_RE.exec(candidate);
      const currMatch = GENERATION_PAIR_RE.exec(current);
      if (candMatch && currMatch) {
        const cEpoch = Number(candMatch[1]);
        const pEpoch = Number(currMatch[1]);
        if (cEpoch !== pEpoch) {
          return cEpoch > pEpoch;
        }
        return Number(candMatch[2]) > Number(currMatch[2]);
      }
    }
    return candidate !== current;
  }

  /**
   * Call *callback* once the page is next shown; the returned function stops waiting.
   *
   * @param {() => void} callback
   * @returns {() => void}
   */
  function whenPageVisible(callback) {
    const doc = global.document;
    if (!doc || typeof doc.addEventListener !== "function") {
      callback();
      return () => {};
    }
    const shown = () => {
      if (doc.visibilityState !== "hidden") {
        doc.removeEventListener("visibilitychange", shown);
        callback();
      }
    };
    doc.addEventListener("visibilitychange", shown);
    return () => doc.removeEventListener("visibilitychange", shown);
  }

  /**
   * Create an isolated `mb.objects` store instance (objects, atomic facets, collections,
   * ref-counted projections, view registry, pin/repository scoping, and refresh-plan bridge).
   * *now*, the timers, *isVisible*, and *whenVisible* are what a projection's revalidation
   * (`revalidateAt`) runs on: the clock, `setTimeout`, and the page's visibility by default.
   *
   * @param {{
   *   loadListModule?: () => Promise<MetabrowserObjectListModule>,
   *   prefetchListModule?: () => void,
   *   getScope?: () => {revision?: string | null, repository?: string | null},
   *   provideRefreshPart?: (id: MetabrowserRefreshPart, fn: () => unknown) => () => void,
   *   provideRefreshTooltip?: (
   *     tab: string,
   *     detail: () => string | MetabrowserRefreshTooltipTiming | null,
   *   ) => () => void,
   *   maxIdleProjections?: number,
   *   now?: () => number,
   *   setTimeout?: typeof setTimeout,
   *   clearTimeout?: typeof clearTimeout,
   *   isOnline?: () => boolean,
   *   isVisible?: () => boolean,
   *   whenVisible?: (callback: () => void) => () => void,
   * }} [deps]
   * @returns {MetabrowserObjectsApi & {
   *   isOnline(): boolean,
   *   isVisible(): boolean,
   *   notifyConnectivity(online: boolean): void,
   *   notifyVisibility(visible: boolean): void,
   * }}
   */
  function createObjectStore(deps = {}) {
    /**
     * @typedef {MetabrowserProjectionSource & {
     *   onConnectivityChange?: (online: boolean, active?: boolean) => void,
     *   onVisibilityChange?: (visible: boolean) => void,
     * }} ConnectivityProjectionSource
     */
    /**
     * @typedef {{
     *   summary: MetabrowserObjectRecord,
     *   summaryFeed: string,
     *   summaryGeneration: string | number | null,
     *   facets: Map<string, {value: unknown, revision: string | number | null}>,
     *   snapshot: MetabrowserObjectRecord,
     * }} StoredEntry
     */

    const isOnline =
      typeof deps.isOnline === "function"
        ? deps.isOnline
        : () =>
            global.navigator?.onLine !== false &&
            /** @type {{ __mbManualOffline?: boolean }} */ (/** @type {unknown} */ (global))
              .__mbManualOffline !== true;
    const isVisible =
      typeof deps.isVisible === "function"
        ? deps.isVisible
        : () => global.document?.visibilityState !== "hidden";

    const maxIdleProjections =
      typeof deps.maxIdleProjections === "number" &&
      Number.isFinite(deps.maxIdleProjections) &&
      deps.maxIdleProjections >= 0
        ? Math.floor(deps.maxIdleProjections)
        : DEFAULT_MAX_IDLE_PROJECTIONS;
    // The clock, timers, and page visibility a projection's revalidation runs on.
    const now = typeof deps.now === "function" ? deps.now : () => Date.now();
    const setTimer =
      deps.setTimeout ??
      (typeof global.setTimeout === "function" ? global.setTimeout.bind(global) : setTimeout);
    const clearTimer =
      deps.clearTimeout ??
      (typeof global.clearTimeout === "function" ? global.clearTimeout.bind(global) : clearTimeout);
    const pageVisible = deps.isVisible ?? (() => global.document?.visibilityState !== "hidden");
    const whenVisible = deps.whenVisible ?? whenPageVisible;

    /** @type {Map<string, {normalize?: (raw: unknown) => unknown, load?: MetabrowserObjectLoader, scope: "revision" | "repository" | "root", maxEntries: number}>} */
    const types = new Map();
    /** @type {Map<string, Map<string, StoredEntry>>} */
    const tables = new Map();
    /**
     * Unsubscribed (evictable) keys per type in LRU order so `enforceCap()` runs in O(1)
     * amortized even when subscribed entries outnumber `maxEntries`.
     *
     * @type {Map<string, Set<string>>}
     */
    const evictableByType = new Map();
    /** @type {Map<string, Set<(obj: MetabrowserObjectRecord | undefined) => void>>} */
    const objectListeners = new Map();
    /**
     * @typedef {{
     *   promise: Promise<MetabrowserObjectRecord | undefined>,
     *   controller: AbortController,
     *   waiters: number,
     *   scope: "revision" | "repository" | "root",
     *   epoch: number,
     *   abortedByInvalidation: boolean,
     * }} InFlightEnsure
     */
    /** @type {Map<string, InFlightEnsure>} */
    const inFlightEnsures = new Map();
    /** @type {Map<string, MetabrowserObjectViewSpec>} */
    const views = new Map();
    /** @type {Map<string, MetabrowserCollectionFactory>} */
    const collectionFactories = new Map();
    /**
     * @typedef {{
     *   scope: "revision" | "repository" | "root",
     *   handle: MetabrowserCollectionSource,
     *   refs: number,
     *   invalidated: boolean,
     *   listeners: Set<() => void>,
     *   unsubscribeSource: (() => void) | null,
     * }} ActiveCollection
     */
    /** @type {Map<string, ActiveCollection>} */
    const activeCollections = new Map();
    /** @type {Map<string, MetabrowserProjectionFactory>} */
    const projectionFactories = new Map();
    /**
     * @typedef {{
     *   key: string,
     *   ref: MetabrowserProjectionRef,
     *   scope: "revision" | "repository" | "root",
     *   value: unknown,
     *   freshness: MetabrowserFreshness,
     *   error: unknown,
     *   refs: number,
     *   listeners: Set<() => void>,
     *   inFlight: Promise<unknown> | null,
     *   inFlightIsRefresh: boolean,
     *   inFlightOptionsKey: string | null,
     *   tracked: number,
     *   trackedEpoch: number,
     *   epoch: number,
     *   invalidatedWhileHeld: boolean,
     *   disposed: boolean,
     *   source: MetabrowserProjectionSource,
     *   eagerRefs: number,
     *   revalidation: {cancel: () => void} | null,
     *   revalidationRetryMs: number,
     * }} ActiveProjection
     */
    /** @type {Map<string, ActiveProjection>} */
    const activeProjections = new Map();
    /**
     * Whether each run was still its projection's own when it settled, under the promise
     * `runProjection` answers it with. `refreshRun` tells a caller how the run ended from
     * that and from how the promise settled, and from nothing a handler writes on its way:
     * whatever throws while the projection takes an answer or a failure, the end told is
     * the one the run had. Only the run sets its entry, so it stays true whatever the
     * projection does next.
     *
     * @type {WeakMap<Promise<unknown>, {own: boolean}>}
     */
    const runStates = new WeakMap();
    /** @type {MetabrowserRefreshRun} */
    const RUN_SUPERSEDED = Object.freeze({ ended: "superseded" });
    /** @type {MetabrowserRefreshRun} */
    const RUN_ABORTED = Object.freeze({ ended: "aborted" });
    /**
     * Idle (`refs === 0`) projection keys ordered least-recently-idled first for bounded LRU
     * eviction with `source.dispose?.()`.
     *
     * @type {Set<string>}
     */
    const idleProjectionKeys = new Set();

    /** Monotonic scope epochs prevent stale pre-invalidation async flights from poisoning a new scope. */
    const scopeEpochs = {
      revision: 0,
      repository: 0,
      root: 0,
    };

    const initialScope = deps.getScope?.() ?? {};
    let revisionScope = /** @type {string | null} */ (initialScope.revision ?? null);
    let repositoryScope = /** @type {string | null} */ (initialScope.repository ?? null);
    let listPrefetched = false;

    /** @param {string} type */
    function scopeForType(type) {
      const reg = types.get(type);
      if (reg) {
        return reg.scope;
      }
      if (
        type === "pull-request" ||
        type === "pull-stack" ||
        type === "issue" ||
        type === "release"
      ) {
        return "repository";
      }
      return "revision";
    }

    /** @param {string} type */
    function tableFor(type) {
      let table = tables.get(type);
      if (!table) {
        table = new Map();
        tables.set(type, table);
      }
      return table;
    }

    /** @param {string} type */
    function evictableSetFor(type) {
      let set = evictableByType.get(type);
      if (!set) {
        set = new Set();
        evictableByType.set(type, set);
      }
      return set;
    }

    /** @param {string} key */
    function hasObjectSubscribers(key) {
      const subs = objectListeners.get(key);
      return Boolean(subs && subs.size > 0);
    }

    /** @param {StoredEntry} entry */
    function rebuildSnapshot(entry) {
      /** @type {Record<string, unknown>} */
      const merged = { ...entry.summary };
      for (const [facetName, facet] of entry.facets.entries()) {
        merged[facetName] = facet.value;
      }
      entry.snapshot = Object.freeze(/** @type {MetabrowserObjectRecord} */ (merged));
      return entry.snapshot;
    }

    /** @param {string} key @param {MetabrowserObjectRecord | undefined} snapshot */
    function notifyObject(key, snapshot) {
      const listeners = objectListeners.get(key);
      if (!listeners || listeners.size === 0) {
        return;
      }
      for (const listener of [...listeners]) {
        try {
          listener(snapshot);
        } catch (error) {
          console.error("metabrowser objects subscriber error", error);
        }
      }
    }

    /** @param {ActiveCollection} entry */
    function notifyCollection(entry) {
      for (const listener of [...entry.listeners]) {
        try {
          listener();
        } catch (error) {
          console.error("metabrowser collection subscriber error", error);
        }
      }
    }

    /** @param {string} type @param {Map<string, StoredEntry>} table */
    function enforceCap(type, table) {
      const maxEntries = types.get(type)?.maxEntries ?? DEFAULT_MAX_TYPE_ENTRIES;
      if (table.size <= maxEntries) {
        return;
      }
      const evictable = evictableByType.get(type);
      if (!evictable || evictable.size === 0) {
        return;
      }
      for (const key of evictable) {
        if (table.size <= maxEntries) {
          break;
        }
        evictable.delete(key);
        table.delete(key);
      }
    }

    /** @param {ActiveProjection} proj */
    function disposeProjection(proj) {
      if (proj.disposed) {
        return;
      }
      proj.disposed = true;
      proj.epoch += 1;
      proj.inFlight = null;
      proj.inFlightIsRefresh = false;
      proj.inFlightOptionsKey = null;
      clearRevalidation(proj);
      idleProjectionKeys.delete(proj.key);
      if (activeProjections.get(proj.key) === proj) {
        activeProjections.delete(proj.key);
      }
      proj.source.dispose?.();
    }

    function evictIdleProjections() {
      while (idleProjectionKeys.size > maxIdleProjections) {
        const oldestKey = idleProjectionKeys.values().next().value;
        if (oldestKey === undefined) {
          break;
        }
        idleProjectionKeys.delete(oldestKey);
        const victim = activeProjections.get(oldestKey);
        if (victim && victim.refs === 0) {
          disposeProjection(victim);
        }
      }
    }

    /**
     * Drop every object table, in-flight ensure, collection, and projection matching
     * *targetScope*.
     *
     * @param {"revision" | "repository" | "root"} targetScope
     */
    function invalidateScope(targetScope) {
      scopeEpochs[targetScope] += 1;

      for (const [flightKey, flight] of inFlightEnsures.entries()) {
        if (flight.scope === targetScope) {
          flight.abortedByInvalidation = true;
          inFlightEnsures.delete(flightKey);
          flight.controller.abort();
        }
      }

      for (const [type, table] of tables.entries()) {
        if (scopeForType(type) !== targetScope) {
          continue;
        }
        const keys = [...table.keys()];
        table.clear();
        evictableByType.get(type)?.clear();
        for (const key of keys) {
          notifyObject(key, undefined);
        }
      }

      for (const [key, entry] of activeCollections.entries()) {
        if (entry.scope === targetScope) {
          entry.invalidated = true;
          entry.unsubscribeSource?.();
          entry.unsubscribeSource = null;
          entry.handle.release?.();
          activeCollections.delete(key);
          notifyCollection(entry);
          entry.listeners.clear();
        }
      }

      for (const proj of [...activeProjections.values()]) {
        if (proj.scope === targetScope) {
          proj.epoch += 1;
          proj.value = undefined;
          proj.freshness = "absent";
          proj.error = null;
          proj.inFlight = null;
          proj.inFlightIsRefresh = false;
          proj.inFlightOptionsKey = null;
          clearRevalidation(proj);
          proj.source.onInvalidate?.();
          if (proj.refs > 0) {
            proj.invalidatedWhileHeld = true;
          }
          for (const listener of [...proj.listeners]) {
            try {
              listener();
            } catch (error) {
              console.error("metabrowser projection listener error", error);
            }
          }
          if (proj.refs <= 0) {
            disposeProjection(proj);
          }
        }
      }
    }

    /**
     * Ask every live projection named in *names* afresh, as after the server discarded the
     * data their sources read. One that a surface holds runs its explicit `refresh()` now,
     * past whatever it had on its way, whose answer is then dropped: the run's epoch moves,
     * and a source's `refresh()` cancels the polls and requests it started before. One that
     * no surface holds is disposed, so the next acquire reads afresh with a new source,
     * allowed the automatic refresh a first read may start. The value a held projection
     * shows stays until its refresh answers. Settles once every held one's refresh has.
     *
     * @param {readonly string[]} names
     * @returns {Promise<void>}
     */
    function restartProjections(names) {
      const named = new Set(names);
      /** @type {Promise<unknown>[]} */
      const runs = [];
      for (const proj of [...activeProjections.values()]) {
        if (proj.disposed || !named.has(proj.ref.name)) {
          continue;
        }
        if (proj.refs <= 0) {
          disposeProjection(proj);
          continue;
        }
        proj.epoch += 1;
        proj.inFlight = null;
        proj.inFlightIsRefresh = false;
        proj.inFlightOptionsKey = null;
        clearRevalidation(proj);
        runs.push(runProjection(proj, true).catch(() => undefined));
      }
      return Promise.all(runs).then(() => undefined);
    }

    /** @param {{revision?: string | null, repository?: string | null}} next */
    function setScope(next) {
      if (next.revision !== undefined && next.revision !== revisionScope) {
        revisionScope = next.revision;
        invalidateScope("revision");
      }
      if (next.repository !== undefined && next.repository !== repositoryScope) {
        repositoryScope = next.repository;
        invalidateScope("repository");
      }
    }

    /** @param {string} type @param {MetabrowserObjectTypeRegistration} spec */
    function registerType(type, spec) {
      if (typeof type !== "string" || !OBJECT_TYPE_TOKEN_RE.test(type)) {
        throw new TypeError(`registerType: invalid canonical type token ${String(type)}`);
      }
      const scope = spec.scope ?? scopeForType(type);
      if (!OBJECT_VALID_SCOPES.has(scope)) {
        throw new TypeError(`registerType: invalid scope ${String(scope)}`);
      }
      const maxEntries =
        typeof spec.maxEntries === "number" &&
        Number.isFinite(spec.maxEntries) &&
        spec.maxEntries > 0
          ? Math.floor(spec.maxEntries)
          : DEFAULT_MAX_TYPE_ENTRIES;
      types.set(type, {
        normalize: typeof spec.normalize === "function" ? spec.normalize : undefined,
        load: typeof spec.load === "function" ? spec.load : undefined,
        scope,
        maxEntries,
      });
    }

    /** @param {string} type @param {MetabrowserObjectShape} shape @param {MetabrowserObjectViewSpec} view */
    function registerView(type, shape, view) {
      if (typeof type !== "string" || !OBJECT_TYPE_TOKEN_RE.test(type)) {
        throw new TypeError(`registerView: invalid canonical type token ${String(type)}`);
      }
      if (!OBJECT_VALID_SHAPES.has(shape)) {
        throw new TypeError(`registerView: unsupported shape ${String(shape)}`);
      }
      if (!view || typeof view.describe !== "function" || typeof view.paint !== "function") {
        throw new TypeError("registerView: requires { describe, paint } functions");
      }
      views.set(`${type}\0${shape}`, Object.freeze({ describe: view.describe, paint: view.paint }));
    }

    /** @param {string} type @param {MetabrowserObjectShape} shape */
    function getView(type, shape) {
      return views.get(`${type}\0${shape}`) ?? null;
    }

    /** @param {unknown} raw @param {MetabrowserObjectPutOptions} [options] */
    function put(raw, options = {}) {
      const prelimType =
        raw &&
        typeof raw === "object" &&
        typeof (/** @type {Record<string, unknown>} */ (raw).type) === "string"
          ? /** @type {string} */ (/** @type {Record<string, unknown>} */ (raw).type)
          : null;
      const typeSpec = prelimType ? types.get(prelimType) : undefined;
      const normalizedInput = typeSpec?.normalize ? typeSpec.normalize(raw) : raw;
      const validated = validateObjectHeader(normalizedInput);
      const key = canonicalObjectKey(validated);
      const table = tableFor(validated.type);
      const existing = table.get(key);
      const feed = typeof options.feed === "string" && options.feed ? options.feed : "default";
      const generation =
        options.generation !== undefined && options.generation !== null ? options.generation : null;

      let changed = false;
      /** @type {StoredEntry} */
      let entry;

      if (!existing) {
        entry = {
          summary: Object.freeze({ ...validated }),
          summaryFeed: feed,
          summaryGeneration: generation,
          facets: new Map(),
          snapshot: Object.freeze({ ...validated }),
        };
        changed = true;
      } else {
        entry = existing;
        // Refresh LRU order on touch.
        table.delete(key);
        const timestampRegression = isStrictlyNewerTimestamp(
          entry.summary.updated_at,
          validated.updated_at,
        );
        const sameFeedUpdate =
          feed === entry.summaryFeed &&
          !timestampRegression &&
          isNewerGeneration(generation, entry.summaryGeneration);
        const shouldUpdateSummary =
          options.facetsOnly !== true &&
          (options.force === true ||
            isStrictlyNewerTimestamp(validated.updated_at, entry.summary.updated_at) ||
            sameFeedUpdate);

        if (shouldUpdateSummary) {
          entry.summary = Object.freeze({ ...validated });
          entry.summaryFeed = feed;
          entry.summaryGeneration = generation;
          changed = true;
        }
      }

      if (options.facets && typeof options.facets === "object") {
        for (const [facetName, facetValue] of Object.entries(options.facets)) {
          if (facetValue === undefined) {
            continue;
          }
          const revision =
            options.facetRevisions && options.facetRevisions[facetName] !== undefined
              ? options.facetRevisions[facetName]
              : generation;
          const prev = entry.facets.get(facetName);
          if (
            prev &&
            options.force !== true &&
            !(revision === null && prev.revision === null) &&
            !isNewerGeneration(revision, prev.revision)
          ) {
            continue;
          }
          entry.facets.set(facetName, { value: facetValue, revision });
          changed = true;
        }
      }

      table.set(key, entry);
      const evictable = evictableSetFor(validated.type);
      evictable.delete(key);
      if (!hasObjectSubscribers(key)) {
        evictable.add(key);
      }
      enforceCap(validated.type, table);

      if (changed) {
        const snapshot = rebuildSnapshot(entry);
        notifyObject(key, snapshot);
        return snapshot;
      }
      return entry.snapshot;
    }

    /** @param {MetabrowserObjectRef} ref */
    function get(ref) {
      const key = canonicalObjectKey(ref);
      const table = tables.get(ref.type);
      const entry = table?.get(key);
      return entry ? entry.snapshot : undefined;
    }

    /**
     * Subscribe to updates for one object reference.
     *
     * @param {MetabrowserObjectRef} ref
     * @param {(object: MetabrowserObjectRecord | undefined) => void} listener
     * @returns {() => void}
     */
    function subscribe(ref, listener) {
      const key = canonicalObjectKey(ref);
      let listeners = objectListeners.get(key);
      if (!listeners) {
        listeners = new Set();
        objectListeners.set(key, listeners);
      }
      const bucket = listeners;
      const wasEmpty = bucket.size === 0;
      bucket.add(listener);
      if (wasEmpty) {
        evictableByType.get(ref.type)?.delete(key);
      }
      let active = true;
      return () => {
        if (!active) {
          return;
        }
        active = false;
        bucket.delete(listener);
        if (objectListeners.get(key) === bucket && bucket.size === 0) {
          objectListeners.delete(key);
          if (tables.get(ref.type)?.has(key)) {
            const evictable = evictableSetFor(ref.type);
            evictable.delete(key);
            evictable.add(key);
          }
        }
      };
    }

    /**
     * Ensure an object and its requested facets are cached, coalescing concurrent reads and
     * honoring per-caller `AbortSignal` without aborting sibling waiters.
     *
     * @param {MetabrowserObjectRef} ref
     * @param {{facets?: readonly string[], signal?: AbortSignal}} [options]
     * @returns {Promise<MetabrowserObjectRecord | undefined>}
     */
    function ensure(ref, options = {}) {
      const key = canonicalObjectKey(ref);
      const wantedFacets = Array.isArray(options.facets) ? [...new Set(options.facets)].sort() : [];
      const table = tables.get(ref.type);
      const existing = table?.get(key);
      const missingFacets = wantedFacets.filter((facet) => !existing?.facets.has(facet));

      if (existing && missingFacets.length === 0) {
        return Promise.resolve(existing.snapshot);
      }
      if (options.signal?.aborted) {
        return Promise.reject(
          options.signal.reason ?? new DOMException("The operation was aborted.", "AbortError"),
        );
      }
      const typeSpec = types.get(ref.type);
      if (!typeSpec?.load) {
        return Promise.resolve(existing?.snapshot);
      }

      const targetScope = scopeForType(ref.type);
      const startEpoch = scopeEpochs[targetScope];
      const flightKey = `${key}\0${missingFacets.join(",")}`;
      let flight = inFlightEnsures.get(flightKey);
      if (
        flight &&
        (flight.controller.signal.aborted ||
          flight.abortedByInvalidation ||
          flight.epoch !== startEpoch)
      ) {
        inFlightEnsures.delete(flightKey);
        flight = undefined;
      }
      if (!flight) {
        const controller = new AbortController();
        /** @type {InFlightEnsure} */
        const created = {
          promise: Promise.resolve(undefined),
          controller,
          waiters: 0,
          scope: targetScope,
          epoch: startEpoch,
          abortedByInvalidation: false,
        };
        created.promise = Promise.resolve()
          .then(() => typeSpec.load?.(ref, { facets: missingFacets, signal: controller.signal }))
          .then((loaded) => {
            if (
              scopeEpochs[targetScope] !== startEpoch ||
              controller.signal.aborted ||
              created.abortedByInvalidation
            ) {
              return undefined;
            }
            if (loaded && typeof loaded === "object") {
              const rec = /** @type {Record<string, unknown>} */ (loaded);
              if (
                "object" in rec &&
                rec.object &&
                typeof rec.object === "object" &&
                !("type" in rec && "id" in rec)
              ) {
                const facets =
                  rec.facets && typeof rec.facets === "object"
                    ? /** @type {Record<string, unknown>} */ (rec.facets)
                    : undefined;
                const facetRevisions =
                  rec.facetRevisions && typeof rec.facetRevisions === "object"
                    ? /** @type {Record<string, string | number | null>} */ (rec.facetRevisions)
                    : undefined;
                return put(rec.object, { facets, facetRevisions });
              }
              /** @type {Record<string, unknown>} */
              const extractedFacets = {};
              let hasExtractedFacets = false;
              for (const facetName of missingFacets) {
                if (Object.hasOwn(rec, facetName) && rec[facetName] !== undefined) {
                  extractedFacets[facetName] = rec[facetName];
                  hasExtractedFacets = true;
                }
              }
              return put(rec, hasExtractedFacets ? { facets: extractedFacets } : undefined);
            }
            return get(ref);
          })
          .finally(() => {
            if (inFlightEnsures.get(flightKey) === created) {
              inFlightEnsures.delete(flightKey);
            }
          });
        flight = created;
        inFlightEnsures.set(flightKey, flight);
      }

      const activeFlight = flight;
      activeFlight.waiters += 1;
      const callerSignal = options.signal;
      if (!callerSignal) {
        return activeFlight.promise.finally(() => {
          activeFlight.waiters = Math.max(0, activeFlight.waiters - 1);
        });
      }

      return new Promise((resolve, reject) => {
        let settled = false;
        const onAbort = () => {
          if (settled) {
            return;
          }
          settled = true;
          callerSignal.removeEventListener("abort", onAbort);
          activeFlight.waiters = Math.max(0, activeFlight.waiters - 1);
          if (activeFlight.waiters === 0) {
            if (inFlightEnsures.get(flightKey) === activeFlight) {
              inFlightEnsures.delete(flightKey);
            }
            activeFlight.controller.abort();
          }
          reject(
            callerSignal.reason ?? new DOMException("The operation was aborted.", "AbortError"),
          );
        };
        callerSignal.addEventListener("abort", onAbort, { once: true });
        activeFlight.promise.then(
          (value) => {
            if (settled) {
              return;
            }
            settled = true;
            callerSignal.removeEventListener("abort", onAbort);
            activeFlight.waiters = Math.max(0, activeFlight.waiters - 1);
            resolve(value);
          },
          (error) => {
            if (settled) {
              return;
            }
            settled = true;
            callerSignal.removeEventListener("abort", onAbort);
            activeFlight.waiters = Math.max(0, activeFlight.waiters - 1);
            reject(error);
          },
        );
      });
    }

    /** @param {string} name @param {MetabrowserCollectionFactory} openHandle */
    function registerCollection(name, openHandle) {
      if (typeof name !== "string" || !OBJECT_TYPE_TOKEN_RE.test(name)) {
        throw new TypeError(`registerCollection: invalid name ${String(name)}`);
      }
      if (typeof openHandle !== "function") {
        throw new TypeError("registerCollection: factory must be a function");
      }
      collectionFactories.set(name, openHandle);
    }

    /** @param {MetabrowserCollectionRef} ref @returns {MetabrowserCollectionHandle} */
    function collection(ref) {
      const key = canonicalParameterizedKey(ref);
      let entry = activeCollections.get(key);
      if (!entry) {
        const factory = collectionFactories.get(ref.name);
        if (!factory) {
          throw new Error(`No collection registered for ${ref.name}`);
        }
        const source = factory(ref, api);
        const scope = source.scope ?? "revision";
        /** @type {ActiveCollection} */
        const created = {
          scope,
          handle: source,
          refs: 0,
          invalidated: false,
          listeners: new Set(),
          unsubscribeSource: null,
        };
        const unsub = source.subscribe(() => {
          if (!created.invalidated) {
            notifyCollection(created);
          }
        });
        created.unsubscribeSource = typeof unsub === "function" ? unsub : null;
        entry = created;
        activeCollections.set(key, entry);
      }
      entry.refs += 1;
      let released = false;
      const retained = entry;
      /** @type {Set<() => void>} */
      const ownedListeners = new Set();
      return Object.freeze({
        ref,
        rows: () => (released || retained.invalidated ? [] : retained.handle.rows()),
        freshness: () =>
          released || retained.invalidated ? "absent" : retained.handle.freshness(),
        more: () =>
          released || retained.invalidated
            ? Promise.resolve()
            : retained.handle.more
              ? retained.handle.more()
              : Promise.resolve(),
        refresh: () =>
          released || retained.invalidated
            ? Promise.resolve()
            : retained.handle.refresh
              ? retained.handle.refresh()
              : Promise.resolve(),
        /** @param {() => void} listener */
        subscribe(listener) {
          if (released || retained.invalidated) {
            return () => {};
          }
          retained.listeners.add(listener);
          ownedListeners.add(listener);
          return () => {
            retained.listeners.delete(listener);
            ownedListeners.delete(listener);
          };
        },
        release() {
          if (released) {
            return;
          }
          released = true;
          for (const listener of ownedListeners) {
            retained.listeners.delete(listener);
          }
          ownedListeners.clear();
          retained.refs = Math.max(0, retained.refs - 1);
          if (retained.refs === 0 && activeCollections.get(key) === retained) {
            retained.unsubscribeSource?.();
            retained.unsubscribeSource = null;
            retained.handle.release?.();
            activeCollections.delete(key);
          }
        },
      });
    }

    /** @param {string} name @param {MetabrowserProjectionFactory} openHandle */
    function registerProjection(name, openHandle) {
      if (typeof name !== "string" || !OBJECT_TYPE_TOKEN_RE.test(name)) {
        throw new TypeError(`registerProjection: invalid name ${String(name)}`);
      }
      if (typeof openHandle !== "function") {
        throw new TypeError("registerProjection: factory must be a function");
      }
      projectionFactories.set(name, openHandle);
    }

    /** @param {ActiveProjection} proj */
    function notifyProjection(proj) {
      for (const listener of [...proj.listeners]) {
        try {
          listener();
        } catch (error) {
          console.error("metabrowser projection subscriber error", error);
        }
      }
    }

    /**
     * The work `controls.track` counts for *proj*'s current epoch. Work belongs to the epoch
     * that started it, as an answer does (`runProjection`): a restart, an invalidation, a
     * superseding refresh, or disposal drops the count with the answers, whether or not the
     * source's cancel reaches the request.
     *
     * @param {ActiveProjection} proj
     * @returns {number}
     */
    function trackedWork(proj) {
      return proj.trackedEpoch === proj.epoch ? proj.tracked : 0;
    }

    /**
     * The freshness a handle reports: any projection whose source has tracked work in flight
     * (`controls.track`) reads `refreshing` (when a snapshot is cached) or `pending` (when
     * absent), matching `runProjection` so views never see stale failure state while a
     * remount or reconnect retry is on the wire.
     *
     * @param {ActiveProjection} proj
     * @returns {MetabrowserFreshness}
     */
    function reportedFreshness(proj) {
      const freshness = OBJECT_VALID_FRESHNESS.has(proj.freshness) ? proj.freshness : "absent";
      if (trackedWork(proj) > 0) {
        return proj.value !== undefined ? "refreshing" : "pending";
      }
      return freshness;
    }

    /**
     * When *proj*'s source wants what it holds read again (`revalidateAt`): a time in
     * milliseconds, `Infinity` for only when a surface next takes it, or null for never.
     *
     * @param {ActiveProjection} proj
     * @returns {number | null}
     */
    function revalidationTime(proj) {
      if (typeof proj.source.revalidateAt !== "function" || proj.value === undefined) {
        return null;
      }
      const at = proj.source.revalidateAt(proj.value);
      return typeof at === "number" && !Number.isNaN(at) ? at : null;
    }

    /**
     * Read *proj* again behind what it shows, as its source asked: its freshness stays until
     * the answer lands, so a surface keeps saying what it holds meanwhile. Joins a read on
     * its way.
     *
     * @param {ActiveProjection} proj
     */
    function revalidate(proj) {
      if (proj.inFlight || proj.disposed || proj.refs <= 0) {
        return;
      }
      void runProjection(proj, false, undefined, true).catch(() => {});
    }

    /** @param {ActiveProjection} proj */
    function clearRevalidation(proj) {
      const pending = proj.revalidation;
      proj.revalidation = null;
      pending?.cancel();
    }

    /**
     * Arm *proj*'s one revalidation at the time its source names for its value, while a
     * surface holds it. It belongs to the epoch it was armed in, so a restart, invalidation,
     * or superseding refresh leaves it nothing to do, and it waits for the page to be shown
     * rather than reading in a hidden one. It never waits less than `REVALIDATION_RETRY_MS`:
     * a time that is not that far ahead, as an answer still naming a hold already due or a
     * read that failed leaves, is read again after a wait that doubles each time to
     * `REVALIDATION_RETRY_MAX_MS`, until an answer names no time or one ahead.
     *
     * @param {ActiveProjection} proj
     */
    function armRevalidation(proj) {
      clearRevalidation(proj);
      const at = revalidationTime(proj);
      if (at === null || !Number.isFinite(at)) {
        // Nothing to wait for, or only for a surface to take it.
        proj.revalidationRetryMs = REVALIDATION_RETRY_MS;
        return;
      }
      if (proj.disposed || proj.refs <= 0) {
        return;
      }
      const ahead = at - now();
      const retrying = !(ahead >= REVALIDATION_RETRY_MS);
      if (!retrying) {
        proj.revalidationRetryMs = REVALIDATION_RETRY_MS;
      }
      const delay = retrying ? proj.revalidationRetryMs : ahead;
      const epoch = proj.epoch;
      /** @type {(() => void) | null} */
      let stopWaiting = null;
      const live = () =>
        proj.revalidation === entry &&
        !proj.disposed &&
        proj.epoch === epoch &&
        proj.refs > 0 &&
        activeProjections.get(proj.key) === proj;
      const run = () => {
        if (!live()) {
          return;
        }
        proj.revalidation = null;
        if (retrying) {
          proj.revalidationRetryMs = Math.min(
            proj.revalidationRetryMs * 2,
            REVALIDATION_RETRY_MAX_MS,
          );
        }
        revalidate(proj);
      };
      const timer = setTimer(
        () => {
          if (!live()) {
            return;
          }
          if (pageVisible()) {
            run();
          } else {
            stopWaiting = whenVisible(run);
          }
        },
        Math.min(delay, MAX_TIMER_DELAY_MS),
      );
      const entry = {
        cancel() {
          clearTimer(timer);
          stopWaiting?.();
          stopWaiting = null;
        },
      };
      proj.revalidation = entry;
    }

    /** @param {ActiveProjection} proj @param {unknown} snapshot */
    function applyProjectionSnapshot(proj, snapshot) {
      proj.value = snapshot;
      proj.freshness = "current";
      proj.error = null;
      proj.invalidatedWhileHeld = false;
      if (typeof proj.source.seedObjects === "function") {
        proj.source.seedObjects(snapshot, api);
      }
      armRevalidation(proj);
      notifyProjection(proj);
    }

    /** @param {unknown} error @returns {boolean} */
    function isAbortError(error) {
      return Boolean(
        error &&
          typeof error === "object" &&
          "name" in error &&
          /** @type {{name?: unknown}} */ (error).name === "AbortError",
      );
    }

    /**
     * @param {ActiveProjection} proj
     * @param {boolean} forceRefresh
     * @param {unknown} [refreshOptions]
     * @param {boolean} [quiet] A revalidation, which keeps the freshness shown until it lands.
     */
    function runProjection(proj, forceRefresh, refreshOptions, quiet = false) {
      const hasDistinctRefresh = typeof proj.source.refresh === "function";
      let optionsKey = null;
      if (refreshOptions !== undefined) {
        try {
          optionsKey = JSON.stringify(refreshOptions) ?? null;
        } catch {
          optionsKey = String(refreshOptions);
        }
      }
      if (proj.inFlight) {
        if (forceRefresh && !proj.inFlightIsRefresh && hasDistinctRefresh) {
          // Supersede an offline `read()` when an explicit `refresh()` arrives mid-flight.
          proj.epoch += 1;
        } else if (
          forceRefresh &&
          proj.inFlightIsRefresh &&
          optionsKey !== proj.inFlightOptionsKey
        ) {
          // Supersede an in-flight refresh whenever options differ, including a bare page-1
          // `refresh()` (`optionsKey === null`) superseding an in-flight `refresh({ after })`.
          proj.epoch += 1;
        } else {
          return proj.inFlight;
        }
      }
      const runEpoch = proj.epoch;
      const isRefresh = forceRefresh && hasDistinctRefresh;
      const hadValue = proj.value !== undefined;
      if (!quiet) {
        proj.freshness = hadValue ? "refreshing" : "pending";
        proj.error = null;
      }

      /** @type {Promise<unknown>} */
      let task;
      const clearFlight = () => {
        if (proj.inFlight === task) {
          proj.inFlight = null;
          proj.inFlightIsRefresh = false;
          proj.inFlightOptionsKey = null;
        }
      };
      // The projection's own once it takes this run's answer or its failure: until then,
      // and for good if it has moved past the run by then, the run is superseded.
      const state = { own: false };

      task = Promise.resolve()
        .then(() => {
          if (proj.epoch !== runEpoch || activeProjections.get(proj.key) !== proj) {
            return undefined;
          }
          if (isRefresh && typeof proj.source.refresh === "function") {
            return proj.source.refresh(refreshOptions);
          }
          return proj.source.read(
            /** @type {MetabrowserProjectionAcquireOptions | undefined} */ (refreshOptions),
          );
        })
        .then(
          (result) => {
            if (proj.epoch !== runEpoch || activeProjections.get(proj.key) !== proj) {
              return undefined;
            }
            state.own = true;
            clearFlight();
            applyProjectionSnapshot(proj, result);
            return result;
          },
          (error) => {
            if (proj.epoch !== runEpoch || activeProjections.get(proj.key) !== proj) {
              throw error;
            }
            state.own = true;
            clearFlight();
            // The value it keeps is still due when it was, and a revalidation that failed is
            // tried again after its wait: a superseded run's timer is gone.
            armRevalidation(proj);
            if (isAbortError(error)) {
              proj.error = null;
              proj.freshness = proj.value !== undefined ? "stale" : "absent";
              notifyProjection(proj);
              throw error;
            }
            proj.error = error;
            proj.freshness = proj.value !== undefined ? "stale" : "error";
            notifyProjection(proj);
            throw error;
          },
        )
        .finally(clearFlight);
      runStates.set(task, state);
      // Record the active flight BEFORE notifying subscribers so re-entrant `refresh()` calls
      // coalesce or supersede cleanly instead of racing ahead of this run.
      proj.inFlight = task;
      proj.inFlightIsRefresh = isRefresh;
      proj.inFlightOptionsKey = isRefresh ? optionsKey : null;
      if (!quiet) {
        notifyProjection(proj);
      }
      return task;
    }

    /**
     * Acquire a ref-counted shared projection handle (`OD-5`). Multiple surfaces share one
     * cached snapshot, one in-flight request, and one freshness vocabulary, seeding embedded
     * top-N objects into `mb.objects` automatically.
     *
     * @param {MetabrowserProjectionRef} ref
     * @param {MetabrowserProjectionAcquireOptions} [acquireOptions]
     * @returns {MetabrowserProjectionHandle}
     */
    function projection(ref, acquireOptions) {
      const key = canonicalParameterizedKey(ref);
      let proj = activeProjections.get(key);
      const isReused = Boolean(proj);
      if (!proj) {
        const factory = projectionFactories.get(ref.name);
        if (!factory) {
          throw new Error(`No projection registered for ${ref.name}`);
        }
        /** @type {ActiveProjection | null} */
        let target = null;
        /** @type {MetabrowserProjectionControls} */
        const controls = Object.freeze({
          /** @param {unknown} snapshot @param {{freshness?: MetabrowserFreshness}} [options] */
          update(snapshot, options = {}) {
            if (!target || target.disposed || activeProjections.get(key) !== target) {
              return;
            }
            target.value = snapshot;
            target.freshness =
              options.freshness && OBJECT_VALID_FRESHNESS.has(options.freshness)
                ? options.freshness
                : "current";
            target.error = null;
            target.invalidatedWhileHeld = false;
            if (typeof target.source.seedObjects === "function") {
              target.source.seedObjects(snapshot, api);
            }
            armRevalidation(target);
            notifyProjection(target);
          },
          /** @param {unknown} error @param {{freshness?: MetabrowserFreshness}} [options] */
          fail(error, options = {}) {
            if (!target || target.disposed || activeProjections.get(key) !== target) {
              return;
            }
            target.error = error;
            target.freshness =
              options.freshness && OBJECT_VALID_FRESHNESS.has(options.freshness)
                ? options.freshness
                : target.value !== undefined
                  ? "stale"
                  : "error";
            notifyProjection(target);
          },
          /**
           * Whether every surface holding the projection now took it speculatively, as none
           * holding it did: what a source asks of its own accord is speculative only then.
           */
          speculative() {
            return target === null || target.eagerRefs === 0;
          },
          /** @param {Promise<unknown>} work */
          track(work) {
            if (!target || target.disposed || activeProjections.get(key) !== target) {
              return;
            }
            const owner = target;
            const before = reportedFreshness(owner);
            const hadError = owner.error !== null;
            const epoch = owner.epoch;
            if (hadError || owner.freshness === "error") {
              owner.error = null;
              owner.freshness = owner.value !== undefined ? "stale" : "absent";
            }
            owner.tracked = trackedWork(owner) + 1;
            owner.trackedEpoch = epoch;
            if (reportedFreshness(owner) !== before || hadError) {
              notifyProjection(owner);
            }
            const settle = () => {
              if (owner.trackedEpoch !== epoch) {
                return;
              }
              const was = reportedFreshness(owner);
              owner.tracked -= 1;
              if (
                !owner.disposed &&
                activeProjections.get(key) === owner &&
                reportedFreshness(owner) !== was
              ) {
                notifyProjection(owner);
              }
            };
            work.then(settle, settle);
          },
        });
        const source = factory(ref, api, controls);
        const scope = source.scope ?? "revision";
        const initial = typeof source.initial === "function" ? source.initial() : undefined;
        proj = {
          key,
          ref,
          scope,
          value: initial,
          freshness: initial !== undefined ? "current" : "absent",
          error: null,
          refs: 0,
          listeners: new Set(),
          inFlight: null,
          inFlightIsRefresh: false,
          inFlightOptionsKey: null,
          tracked: 0,
          trackedEpoch: 0,
          epoch: 0,
          invalidatedWhileHeld: false,
          disposed: false,
          source,
          eagerRefs: 0,
          revalidation: null,
          revalidationRetryMs: REVALIDATION_RETRY_MS,
        };
        target = proj;
        activeProjections.set(key, proj);
      }
      const wasIdle = isReused && proj.refs === 0;
      idleProjectionKeys.delete(key);
      proj.refs += 1;
      const eager = acquireOptions?.speculative !== true;
      if (eager) {
        proj.eagerRefs += 1;
      }
      const retained = proj;
      if (retained.freshness === "absent") {
        void runProjection(retained, false, acquireOptions).catch(() => {});
      } else if (isReused && !retained.inFlight && revalidationTime(retained) !== null) {
        // What it holds is due to be read again, however long ago: a surface that takes it
        // reads it first, and its source decides what to ask once the answer lands. A read
        // on its way already will, told of this surface by `onAcquire` as ever.
        revalidate(retained);
      } else if (wasIdle && !retained.inFlight) {
        retained.source.onResume?.(retained.value, acquireOptions);
      } else if (isReused && !wasIdle) {
        retained.source.onAcquire?.(retained.value, acquireOptions);
      }

      let released = false;
      /** @type {Set<() => void>} */
      const ownedListeners = new Set();

      return Object.freeze({
        ref,
        get: () => retained.value,
        freshness: () => reportedFreshness(retained),
        error: () => retained.error,
        /** @param {unknown} [options] */
        refresh: (options) =>
          released ? Promise.resolve(undefined) : runProjection(retained, true, options),
        /**
         * `refresh(options)`, answered with how that run ended and never rejected.
         *
         * A caller that decides its next step from the end of its own request reads it
         * here and nowhere else. The projection tells its subscribers of an answer or a
         * failure before the promise of the run settles, and a subscriber may start the
         * next run then: by the time a handler of that promise runs, `freshness()`,
         * `error()` and `get()` can speak of another run. Two views that each read the
         * handle there took the other's request for the end of their own and asked in
         * turn without end.
         *
         * A run the projection had moved past is `superseded`, whatever became of its
         * request: what overtook it is on its way or has landed, and the caller looks
         * again. A run that was the projection's own is `applied` with the answer, or
         * `failed` with the error that ended it. One whose request was aborted with
         * nothing in its place is `aborted`, as is an ask through a released handle, which
         * runs nothing: the caller that asks again at once for either asks in a loop.
         *
         * @param {unknown} [options]
         * @returns {Promise<MetabrowserRefreshRun>}
         */
        refreshRun(options) {
          if (released) {
            return Promise.resolve(RUN_ABORTED);
          }
          const task = runProjection(retained, true, options);
          const own = () => runStates.get(task)?.own === true;
          return task.then(
            (snapshot) => (own() ? Object.freeze({ ended: "applied", snapshot }) : RUN_SUPERSEDED),
            (error) => {
              if (!own()) {
                return RUN_SUPERSEDED;
              }
              return isAbortError(error) ? RUN_ABORTED : Object.freeze({ ended: "failed", error });
            },
          );
        },
        /** @param {() => void} listener */
        subscribe(listener) {
          if (released) {
            return () => {};
          }
          retained.listeners.add(listener);
          ownedListeners.add(listener);
          return () => {
            retained.listeners.delete(listener);
            ownedListeners.delete(listener);
          };
        },
        release() {
          if (released) {
            return;
          }
          released = true;
          for (const listener of ownedListeners) {
            retained.listeners.delete(listener);
          }
          ownedListeners.clear();
          retained.refs = Math.max(0, retained.refs - 1);
          if (eager) {
            retained.eagerRefs = Math.max(0, retained.eagerRefs - 1);
          }
          if (retained.refs === 0) {
            clearRevalidation(retained);
            if (retained.inFlight && typeof retained.source.onIdle === "function") {
              // Cancel-capable projections abort active work on idle; bump epoch and clear
              // `inFlight` first so the aborted promise never poisons freshness to `"error"`
              // or wedges future refreshes.
              retained.epoch += 1;
              retained.inFlight = null;
              retained.inFlightIsRefresh = false;
              retained.inFlightOptionsKey = null;
              retained.freshness = retained.value !== undefined ? "stale" : "absent";
              retained.error = null;
            }
            retained.source.onIdle?.();
            if (retained.invalidatedWhileHeld || activeProjections.get(key) !== retained) {
              disposeProjection(retained);
            } else {
              idleProjectionKeys.delete(key);
              idleProjectionKeys.add(key);
              evictIdleProjections();
            }
          }
        },
      });
    }

    /**
     * Read the currently cached snapshot of a projection without acquiring a handle or starting
     * a network request. Matches exact *ref* first; when `ref.params` is omitted and no
     * parameterless projection is cached, returns the first cached snapshot registered under
     * `ref.name` (if any).
     *
     * @param {MetabrowserProjectionRef} ref
     * @returns {unknown}
     */
    function peekProjection(ref) {
      const exact = activeProjections.get(canonicalParameterizedKey(ref));
      if (exact && !exact.disposed && exact.value !== undefined) {
        return exact.value;
      }
      if (ref.params === undefined) {
        for (const proj of activeProjections.values()) {
          if (!proj.disposed && proj.ref.name === ref.name && proj.value !== undefined) {
            return proj.value;
          }
        }
      }
      return undefined;
    }

    /**
     * Queue a refresh-plan part or tooltip before `shell-tools` mounts `MetabrowserRefreshPlan`.
     *
     * @param {Record<string, unknown> & {release: (() => void) | null, cancelled: boolean}} entry
     * @returns {() => void}
     */
    function queuePendingRefreshEntry(entry) {
      const queueKey = Symbol.for("metabrowser.pendingRefreshParts");
      const bag = /** @type {Record<symbol, Set<any> | undefined>} */ (
        /** @type {unknown} */ (global)
      );
      let queue = bag[queueKey];
      if (!queue) {
        queue = new Set();
        bag[queueKey] = queue;
      }
      queue.add(entry);
      return () => {
        entry.cancelled = true;
        queue.delete(entry);
        entry.release?.();
        entry.release = null;
      };
    }

    /**
     * Register a refreshable projection or collection with the shell's single navigation
     * Refresh (`static/refresh-plan.js`), avoiding duplicate per-page Refresh controls.
     * Registrations that arrive before `shell-tools` mounts `MetabrowserRefreshPlan` are
     * queued on the global realm and drained as soon as `mount()` runs.
     *
     * @param {MetabrowserRefreshPart} partId
     * @param {() => unknown} refreshFn
     * @returns {() => void}
     */
    function registerRefreshPart(partId, refreshFn) {
      if (typeof deps.provideRefreshPart === "function") {
        return deps.provideRefreshPart(partId, refreshFn);
      }
      const plan = global.MetabrowserRefreshPlan?.plan();
      if (plan && typeof plan.provide === "function") {
        return plan.provide(partId, refreshFn);
      }
      return queuePendingRefreshEntry({
        kind: "part",
        partId,
        refreshFn,
        release: null,
        cancelled: false,
      });
    }

    /**
     * Register a refresh-button tooltip provider with the shell's single navigation
     * Refresh (`static/refresh-plan.js`). Registrations that arrive before `shell-tools`
     * mounts `MetabrowserRefreshPlan` share the same pre-mount queue as `registerRefreshPart`.
     *
     * @param {string} tab
     * @param {() => string | MetabrowserRefreshTooltipTiming | null} detail
     * @returns {() => void}
     */
    function registerRefreshTooltip(tab, detail) {
      if (typeof deps.provideRefreshTooltip === "function") {
        return deps.provideRefreshTooltip(tab, detail);
      }
      const plan = global.MetabrowserRefreshPlan?.plan();
      if (plan && typeof plan.provideTooltip === "function") {
        return plan.provideTooltip(tab, detail);
      }
      return queuePendingRefreshEntry({
        kind: "tooltip",
        tab,
        detail,
        release: null,
        cancelled: false,
      });
    }

    /**
     * Register a plugin or subsystem health provider with the shell's health monitor
     * (`static/health-status.js`). Registrations that arrive before `shell-tools` mounts
     * `MetabrowserNetworkStatus` are queued on `Symbol.for("metabrowser.pendingHealthProviders")`
     * and drained once the monitor starts.
     *
     * @param {string} partId
     * @param {() => unknown} fn
     * @returns {() => void}
     */
    function registerHealthProvider(partId, fn) {
      if (typeof partId !== "string" || !partId || typeof fn !== "function") {
        throw new TypeError("registerHealthProvider requires a partId and provider function");
      }
      const host =
        /** @type {{ MetabrowserNetworkStatus?: { monitor?: { registerProvider?: (id: string, provider: () => unknown) => () => void } } }} */ (
          /** @type {unknown} */ (global)
        );
      const registerLive = host.MetabrowserNetworkStatus?.monitor?.registerProvider;
      if (typeof registerLive === "function") {
        return registerLive(partId, fn);
      }
      const queueKey = Symbol.for("metabrowser.pendingHealthProviders");
      const bag = /** @type {Record<symbol, Set<any> | undefined>} */ (
        /** @type {unknown} */ (global)
      );
      let queue = bag[queueKey];
      if (!queue) {
        queue = new Set();
        bag[queueKey] = queue;
      }
      const entry = {
        partId,
        fn,
        release: /** @type {(() => void) | null} */ (null),
        cancelled: false,
      };
      queue.add(entry);
      return () => {
        entry.cancelled = true;
        queue.delete(entry);
        entry.release?.();
        entry.release = null;
      };
    }

    function loadListModule() {
      if (typeof deps.loadListModule === "function") {
        return deps.loadListModule();
      }
      if (typeof mb.ensureModule === "function") {
        return /** @type {Promise<MetabrowserObjectListModule>} */ (mb.ensureModule("object-list"));
      }
      return /** @type {Promise<MetabrowserObjectListModule>} */ (import("./object-list.js"));
    }

    function prefetchList() {
      if (listPrefetched) {
        return;
      }
      listPrefetched = true;
      if (typeof deps.prefetchListModule === "function") {
        deps.prefetchListModule();
        return;
      }
      const run = () => {
        void loadListModule().catch(() => {
          listPrefetched = false;
        });
      };
      if (typeof mb.whenIdle === "function") {
        mb.whenIdle(run, { timeout: 2000 });
      } else {
        run();
      }
    }

    /**
     * Mount the shared object list host (`static/object-list.js`, loaded on demand).
     *
     * @param {HTMLElement} container
     * @param {MetabrowserObjectListOptions} options
     * @returns {Promise<MetabrowserObjectListHandle>}
     */
    async function mountList(container, options) {
      const mod = await loadListModule();
      return mod.mountList(container, { store: api, ...options });
    }

    /** @param {boolean} online */
    function notifyConnectivity(online) {
      for (const proj of [...activeProjections.values()]) {
        if (proj.disposed) {
          continue;
        }
        const source = /** @type {ConnectivityProjectionSource} */ (proj.source);
        source.onConnectivityChange?.(online, proj.refs > 0);
        if (
          online &&
          proj.refs > 0 &&
          !proj.inFlight &&
          trackedWork(proj) === 0 &&
          proj.value === undefined
        ) {
          void runProjection(proj, false).catch(() => {});
        }
      }
    }

    /** @param {boolean} visible */
    function notifyVisibility(visible) {
      for (const proj of [...activeProjections.values()]) {
        if (proj.disposed || proj.refs <= 0) {
          continue;
        }
        const source = /** @type {ConnectivityProjectionSource} */ (proj.source);
        source.onVisibilityChange?.(visible);
      }
    }

    /** @type {MetabrowserObjectsApi & {
     *   isOnline(): boolean,
     *   isVisible(): boolean,
     *   notifyConnectivity(online: boolean): void,
     *   notifyVisibility(visible: boolean): void,
     *   registerHealthProvider(partId: string, fn: () => unknown): () => void,
     * }} */
    const api = Object.freeze({
      get,
      put,
      subscribe,
      ensure,
      collection,
      projection,
      peekProjection,
      registerType,
      registerCollection,
      registerProjection,
      registerView,
      getView,
      setScope,
      invalidateScope,
      restartProjections,
      scope: () => Object.freeze({ revision: revisionScope, repository: repositoryScope }),
      registerRefreshPart,
      registerRefreshTooltip,
      registerHealthProvider,
      mountList,
      prefetchList,
      isOnline,
      isVisible,
      notifyConnectivity,
      notifyVisibility,
    });

    return api;
  }

  // ── Repository Pulse and Standing projections ────────────────────────────────

  // Single-source refresh-outcome policy table mirroring Python `REFRESH_FAILURE_OUTCOMES`
  // in `builtin_plugins/github/pull_record.py` (parity-checked by
  // `tests/test_refresh_outcome_parity.py`). Every string is fixed reader copy chosen by the
  // outcome code, never the server's own `last_refresh.message`.
  /** @type {Readonly<Record<RefreshFailureOutcome, RefreshOutcomePolicy>>} */
  const REFRESH_OUTCOME_POLICIES = Object.freeze({
    gh_missing: Object.freeze({
      text: "GitHub CLI is not installed.",
      autoPause: true,
      action: "install_gh",
      noticeVisible: false,
      severity: "error",
    }),
    gh_too_old: Object.freeze({
      text: "GitHub CLI needs an update.",
      autoPause: true,
      action: "update_gh",
      noticeVisible: false,
      severity: "error",
    }),
    gh_stack_missing: Object.freeze({
      text: "GitHub CLI stack extension is not installed.",
      autoPause: true,
      action: "none",
      noticeVisible: false,
      severity: "warning",
    }),
    not_logged_in: Object.freeze({
      text: "Run gh auth login --hostname github.com to sign in to GitHub.",
      autoPause: true,
      action: "none",
      noticeVisible: false,
      severity: "error",
    }),
    account_changed: Object.freeze({
      text: "Your GitHub CLI account changed; retry to load it again.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "warning",
    }),
    rate_limited: Object.freeze({
      text: null,
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "warning",
    }),
    not_found_or_private: Object.freeze({
      text: null,
      autoPause: true,
      action: "none",
      noticeVisible: false,
      severity: "error",
    }),
    is_pull_request: Object.freeze({
      text: "This number is a pull request, not an issue.",
      autoPause: true,
      action: "none",
      noticeVisible: false,
      severity: "warning",
    }),
    not_github: Object.freeze({
      text: "This repository is not hosted on github.com.",
      autoPause: true,
      action: "none",
      noticeVisible: false,
      severity: "error",
    }),
    network_error: Object.freeze({
      text: "Could not reach GitHub.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    github_unavailable: Object.freeze({
      text: "GitHub is temporarily unavailable.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    gh_failed: Object.freeze({
      text: "GitHub CLI could not complete the request.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    newer_cache: Object.freeze({
      text: "Saved GitHub data was written by a newer version of Metabrowser.",
      autoPause: true,
      action: "reset_data",
      noticeVisible: true,
      severity: "error",
    }),
    unknown_cache: Object.freeze({
      text: "Saved GitHub data could not be verified for this version of Metabrowser.",
      autoPause: true,
      action: "reset_data",
      noticeVisible: true,
      severity: "error",
    }),
    cache_unwritable: Object.freeze({
      text: "Could not save the GitHub update.",
      autoPause: true,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    unreadable: Object.freeze({
      text: "GitHub returned data Metabrowser could not read.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    object_corrupt: Object.freeze({
      text: "A Git object in this repository could not be read.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    commits_unavailable: Object.freeze({
      text: "Could not load the pull request’s commits.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    comparison_too_large: Object.freeze({
      text: "This pull request’s diff is too large to compute here.",
      autoPause: false,
      action: "none",
      noticeVisible: true,
      severity: "warning",
    }),
    head_mismatch: Object.freeze({
      text: "The pull request changed while loading; retry to load the latest revision.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "warning",
    }),
    fetch_failed: Object.freeze({
      text: "Could not fetch the pull request’s Git commits.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    refreshing_elsewhere: Object.freeze({
      text: "Another Metabrowser window is already refreshing this repository.",
      autoPause: false,
      action: "retry",
      noticeVisible: false,
      severity: "warning",
    }),
    lender_missing: Object.freeze({
      text: "The local repository could not be accessed.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    git_failed: Object.freeze({
      text: "Git could not complete the local repository operation.",
      autoPause: false,
      action: "retry",
      noticeVisible: true,
      severity: "error",
    }),
    record_too_large: Object.freeze({
      text: "This pull request is larger than Metabrowser can load.",
      autoPause: false,
      action: "none",
      noticeVisible: true,
      severity: "warning",
    }),
  });

  /**
   * @param {string} outcome
   * @returns {outcome is RefreshFailureOutcome}
   */
  function isKnownRefreshFailure(outcome) {
    return typeof outcome === "string" && Object.hasOwn(REFRESH_OUTCOME_POLICIES, outcome);
  }

  /**
   * @param {string} outcome
   * @returns {RefreshOutcomePolicy | null}
   */
  function refreshOutcomePolicy(outcome) {
    return isKnownRefreshFailure(outcome) ? REFRESH_OUTCOME_POLICIES[outcome] : null;
  }

  /**
   * When the next attempt is made, as the reader's clock says it: a time of day in the
   * locale's short form when *stamp* falls on *nowMs*'s day, "2:05 PM", and otherwise a short
   * date and time, "11/19/26, 2:05 PM", or null when *stamp* names no instant. It is the one
   * formatter of `rateLimitText` and `refreshHoldText`, which take the envelope's stamp, so
   * no surface prints the ISO string. The whole timestamp the shell prints elsewhere,
   * "11/18/2026, 2:05:00 PM", left the pull request page's held note 120 px wider than the
   * age it replaces, so it left the author's row from 640 px down (B3 of review B on #506).
   *
   * @param {string} stamp An ISO 8601 instant: a hold's `retry_at` or a limit's `reset_at`.
   * @param {number} nowMs
   * @returns {string | null}
   */
  function nextAttemptTime(stamp, nowMs) {
    const at = Date.parse(stamp);
    if (!Number.isFinite(at)) {
      return null;
    }
    const day = new Intl.DateTimeFormat(undefined, {
      year: "numeric",
      month: "numeric",
      day: "numeric",
    });
    const today = day.format(at) === day.format(nowMs);
    return new Intl.DateTimeFormat(
      undefined,
      today ? { timeStyle: "short" } : { dateStyle: "short", timeStyle: "short" },
    ).format(at);
  }

  /**
   * *text*, then when the next attempt is made, if *stamp* names one.
   *
   * @param {string} text
   * @param {string | null} stamp
   * @param {number} nowMs
   * @returns {string}
   */
  function withNextAttempt(text, stamp, nowMs) {
    const when = stamp === null ? null : nextAttemptTime(stamp, nowMs);
    return when === null ? text : `${text} Next attempt after ${when}.`;
  }

  /**
   * What a rate limit says to a reader, with the time *stamp* names, or none when the limit
   * names no end. It opens with "GitHub rate limit", whole, which the pull request page's
   * held note keeps visible when it must cut the rest.
   *
   * @param {string | null} stamp The ISO 8601 instant the next attempt is made at.
   * @param {number} [nowMs] The caller's clock; the reader's when it has none.
   * @returns {string}
   */
  function rateLimitText(stamp, nowMs = Date.now()) {
    return withNextAttempt("GitHub rate limit reached.", stamp, nowMs);
  }

  // What a reader is told when the server would refuse an automatic ask (an envelope's
  // `hold`, `RefreshHold` in `builtin_plugins/github/repository_snapshot.py`, whose reasons
  // `tests/test_refresh_outcome_parity.py` checks against these keys). A rate limit says
  // `rateLimitText`, as every other GitHub surface does.
  /** @type {Readonly<Record<Exclude<RefreshHoldReason, "rate_limit">, string>>} */
  const REFRESH_HOLD_TEXT = Object.freeze({
    budget_floor: "Background GitHub updates are paused to keep rate limit for your own requests.",
    self_ceiling: "Background GitHub updates are paused for this hour.",
    backoff: "Waiting before asking GitHub again.",
  });

  /**
   * What *hold* says to a reader, with the time its `retry_at` names, if any.
   *
   * @param {RefreshHold} hold
   * @param {number} [nowMs] The caller's clock; the reader's when it has none.
   * @returns {string}
   */
  function refreshHoldText(hold, nowMs = Date.now()) {
    if (hold.reason === "rate_limit") {
      return rateLimitText(hold.retry_at, nowMs);
    }
    return withNextAttempt(REFRESH_HOLD_TEXT[hold.reason], hold.retry_at, nowMs);
  }

  /** @param {unknown} value @returns {RefreshHold | null} */
  function readRefreshHold(value) {
    if (!value || typeof value !== "object") {
      return null;
    }
    const rec = /** @type {Record<string, unknown>} */ (value);
    const reason = rec.reason;
    if (reason !== "rate_limit" && !Object.hasOwn(REFRESH_HOLD_TEXT, String(reason))) {
      return null;
    }
    return Object.freeze({
      reason: /** @type {RefreshHoldReason} */ (reason),
      retry_at: typeof rec.retry_at === "string" && rec.retry_at ? rec.retry_at : null,
    });
  }

  /**
   * What a GitHub snapshot's handle is doing, the one answer every view paints from:
   * `in_flight` only while the handle's own request is (`pending` or `refreshing`) or the
   * server's job runs (`refreshing` on the envelope); `failed` when the handle's request
   * failed, which outranks an envelope's `refreshing` because a handle whose poll failed
   * no longer follows that job; `held` when the envelope says an automatic ask would be
   * refused now (`hold`); and otherwise `idle`. No absence of data is read as work on its
   * way.
   *
   * @param {Pick<MetabrowserProjectionHandle, "get" | "freshness" | "error"> | null} handle
   * @param {unknown} [snapshot] the envelope, when the caller holds a newer one than the handle
   * @returns {RefreshWork}
   */
  function refreshWork(handle, snapshot = handle?.get()) {
    const env =
      snapshot && typeof snapshot === "object"
        ? /** @type {Record<string, unknown>} */ (snapshot)
        : null;
    const freshness = handle ? handle.freshness() : "absent";
    if (freshness === "pending" || freshness === "refreshing") {
      return Object.freeze({ state: "in_flight", hold: null });
    }
    if (freshness === "error" || handle?.error()) {
      return Object.freeze({ state: "failed", hold: null });
    }
    if (env?.refreshing === true) {
      return Object.freeze({ state: "in_flight", hold: null });
    }
    const hold = readRefreshHold(env?.hold);
    return Object.freeze({ state: hold === null ? "idle" : "held", hold });
  }

  /**
   * What a refresh that ended with *outcome* says: the surface's own words for it, the
   * shared policy's fixed copy, or *fallback* for any outcome neither names.
   *
   * @param {string} outcome
   * @param {Readonly<Record<string, string>>} own
   * @param {string} fallback
   * @returns {string}
   */
  function refreshFailureText(outcome, own, fallback) {
    if (Object.hasOwn(own, outcome)) {
      return own[outcome];
    }
    const policy = refreshOutcomePolicy(outcome);
    return policy !== null && policy.text !== null ? policy.text : fallback;
  }

  /**
   * The link that fixes a refresh's *outcome*, beside its sentence, or undefined.
   *
   * @param {string} outcome
   * @returns {"install" | "update" | undefined}
   */
  function setupHelp(outcome) {
    const policy = refreshOutcomePolicy(outcome);
    if (policy === null) {
      return undefined;
    }
    return policy.action === "install_gh"
      ? "install"
      : policy.action === "update_gh"
        ? "update"
        : undefined;
  }

  /**
   * Whether an automatic ask for *snapshot* would be refused, so none is sent: a
   * repository not on GitHub, an outcome whose policy pauses watching (`refreshPaused`), or
   * the envelope's `hold` until its `retry_at` has passed on *nowMs*'s clock. A hold that
   * names no time (`self_ceiling`) stands until the snapshot is read again. Only automatic
   * asks wait: the server alone judges a reader's own.
   *
   * @param {unknown} snapshot
   * @param {{nowMs?: number}} [options]
   * @returns {boolean}
   */
  function autoRefreshHeld(snapshot, { nowMs = Date.now() } = {}) {
    if (!snapshot || typeof snapshot !== "object") {
      return false;
    }
    const hold = readRefreshHold(/** @type {Record<string, unknown>} */ (snapshot).hold);
    const lifted = hold?.retry_at != null && Date.parse(hold.retry_at) <= nowMs;
    return (hold !== null && !lifted) || refreshPaused(snapshot);
  }

  /**
   * Whether *snapshot* carries a stale `backoff` hold from a `network_error` refresh that
   * reconnect recovery (`onConnectivityChange(true)`) should clear immediately instead of
   * waiting for the pre-reconnect backoff window (`retry_at`). Rate-limit, budget-floor,
   * self-ceiling, and non-network backoff holds are never cleared here.
   *
   * @param {unknown} snapshot
   * @returns {boolean}
   */
  function hasNetworkErrorBackoffHold(snapshot) {
    if (!snapshot || typeof snapshot !== "object") {
      return false;
    }
    const rec = /** @type {Record<string, unknown>} */ (snapshot);
    const hold = readRefreshHold(rec.hold);
    if (hold === null || hold.reason !== "backoff") {
      return false;
    }
    const lastRefresh =
      rec.last_refresh && typeof rec.last_refresh === "object"
        ? /** @type {Record<string, unknown>} */ (rec.last_refresh)
        : null;
    return lastRefresh?.outcome === "network_error";
  }

  /**
   * Return *snapshot* with a stale `network_error` backoff `hold` cleared, leaving all
   * other holds (`rate_limit`, `budget_floor`, `self_ceiling`, non-network `backoff`)
   * untouched.
   *
   * @template T
   * @param {T} snapshot
   * @returns {T}
   */
  function clearNetworkErrorBackoffHold(snapshot) {
    if (!hasNetworkErrorBackoffHold(snapshot)) {
      return snapshot;
    }
    return /** @type {T} */ ({
      .../** @type {Record<string, unknown>} */ (snapshot),
      hold: null,
    });
  }

  /**
   * When an envelope's hold is due to be read again (a projection's `revalidateAt`): at its
   * `retry_at`, or only when a surface next takes it when it names no time; null with no
   * hold.
   *
   * @param {unknown} snapshot
   * @returns {number | null}
   */
  function holdLiftsAt(snapshot) {
    const hold =
      snapshot && typeof snapshot === "object"
        ? readRefreshHold(/** @type {Record<string, unknown>} */ (snapshot).hold)
        : null;
    if (hold === null) {
      return null;
    }
    const at = hold.retry_at === null ? Number.NaN : Date.parse(hold.retry_at);
    return Number.isFinite(at) ? at : Number.POSITIVE_INFINITY;
  }

  /**
   * The hold *envelope* names, as one value two envelopes are compared by: its reason and
   * the time it gives, or null when it names none.
   *
   * @param {unknown} envelope
   * @returns {string | null}
   */
  function holdNamed(envelope) {
    const hold =
      envelope && typeof envelope === "object"
        ? readRefreshHold(/** @type {Record<string, unknown>} */ (envelope).hold)
        : null;
    return hold === null ? null : `${hold.reason}@${hold.retry_at ?? ""}`;
  }

  /**
   * The refresh a GitHub source asks for of its own accord, and the one place that says
   * when it is due again. The four sources share it, a reader's Retry and a view's ask
   * through the source among its asks.
   *
   * The source decides whether asking is worth it at all: the data is stale, no job runs,
   * and no hold stands by its clock (`autoRefreshHeld`). `due` then says whether the ask
   * may go, `begin` records the ask that is sent, and the request that carried it says
   * what came of it:
   *
   * - Nothing is due while the browser is offline.
   * - An ask is due when none is on record, or when the snapshot names another hold than
   *   the last answer did: the backoff a failed job left has lifted, or a held ask is free
   *   to go. A flag set as the ask was sent and freed only by an answer that named a hold
   *   never asked again for a job that started and then failed.
   * - The answer to one ask never starts the next, whatever either clock says, because the
   *   same answer names the same hold. A server that goes on naming a hold the page's
   *   clock has passed is read again (`REVALIDATION_RETRY_MS`) and is not asked again.
   * - An answer whose job is running (`refreshing`) is judged by the first envelope that
   *   says the job has ended (`seen`): the hold that envelope names is the answer's, none
   *   after a job that ended well and the backoff after one that failed. A failure whose
   *   backoff has lifted by then names none either, so it is not asked for again: the page
   *   must see the job end while that backoff stands.
   * - An ask is judged by its own request and nothing else. Whoever ends a run before the
   *   answer says so as it does (`abandon`), and that ask is forgotten and due again. A
   *   request that failed stays asked for the hold it was sent under, so a server that
   *   cannot answer is not asked in a loop, and nothing here sends when a request settles.
   * - A request that got no answer was not refused, so its ask is due again once every
   *   surface has let the projection go and one takes it again (`released`).
   * - A connection that comes back makes what was judged before it due once more, whatever
   *   the snapshot names (`reconnected`). An ask on its way, or a job still followed, goes
   *   on to its own end.
   * - A warm-up's ask is held to a share of its own, so what came of it says nothing of an
   *   ask for a surface a reader looks at, which is due.
   *
   * @param {{isOnline: () => boolean}} options
   */
  function createStandingAsk({ isOnline }) {
    /**
     * The last ask: the hold its answer named, or until then the one it was sent under
     * (undefined, which no snapshot names, once a reconnect makes it due); how far it has
     * come; and whether it was a warm-up's.
     *
     * @type {{
     *   hold: string | null | undefined,
     *   state: "sent" | "running" | "answered" | "unanswered",
     *   speculative: boolean,
     * } | null}
     */
    let last = null;
    // Whether the server has answered at least one ask for this projection (including a
    // refusal such as HTTP 400 or 409, or a running job that ended). Kept separate from
    // `last` so a transport-failed first lookup stays unanswered across reconnect/remount,
    // while an aborted or transport-failed Retry after an answered lookup never resets
    // `asked()` back to false.
    let answeredOnce = false;
    return Object.freeze({
      /**
       * Whether an ask may be sent now for *snapshot*, *speculative* when it would be a
       * warm-up's.
       *
       * @param {unknown} snapshot
       * @param {boolean} [speculative]
       */
      due(snapshot, speculative = false) {
        if (!isOnline()) {
          return false;
        }
        if (last === null || (last.speculative && !speculative)) {
          return true;
        }
        const judged = last.state === "answered" || last.state === "unanswered";
        return judged && last.hold !== holdNamed(snapshot);
      },
      /**
       * Record that the ask is being sent while *snapshot* is what the source holds.
       *
       * @param {unknown} snapshot
       * @param {boolean} [speculative]
       */
      begin(snapshot, speculative = false) {
        /** @type {NonNullable<typeof last>} */
        const mine = { hold: holdNamed(snapshot), state: "sent", speculative };
        last = mine;
        return Object.freeze({
          /**
           * The server answered with *envelope*: judged now, or once the job it reports
           * ends. An answer without one, as a refusal is, stays asked for the hold it was
           * sent under.
           *
           * @param {unknown} envelope
           */
          answer(envelope) {
            if (last !== mine) {
              return;
            }
            answeredOnce = true;
            const rec =
              envelope && typeof envelope === "object"
                ? /** @type {Record<string, unknown>} */ (envelope)
                : null;
            if (rec?.refreshing === true) {
              mine.state = "running";
              return;
            }
            if (rec !== null) {
              mine.hold = holdNamed(rec);
            }
            mine.state = "answered";
          },
          /**
           * The request failed: it stays asked for the hold it was sent under. *unanswered*
           * says that no answer came at all.
           *
           * @param {boolean} unanswered
           */
          failed(unanswered) {
            if (last === mine && mine.state === "sent") {
              if (!unanswered) {
                answeredOnce = true;
              }
              mine.state = unanswered ? "unanswered" : "answered";
            }
          },
        });
      },
      /**
       * An envelope read since: one that says a running job ended answers the ask.
       *
       * @param {unknown} envelope
       */
      seen(envelope) {
        if (
          last?.state === "running" &&
          envelope &&
          typeof envelope === "object" &&
          /** @type {Record<string, unknown>} */ (envelope).refreshing !== true
        ) {
          answeredOnce = true;
          last.hold = holdNamed(envelope);
          last.state = "answered";
        }
      },
      /** The run is ending: an ask no answer has come for was never judged. */
      abandon() {
        if (last?.state === "sent") {
          last = null;
        }
      },
      /** No surface holds the projection any more: an ask that got no answer is forgotten. */
      released() {
        if (last?.state === "unanswered") {
          last = null;
        }
      },
      /** The connection came back, and the source follows no job: what was judged is due. */
      reconnected() {
        if (last === null || last.state === "sent") {
          return;
        }
        if (last.state === "unanswered") {
          last = null;
          return;
        }
        last.state = "answered";
        last.hold = undefined;
      },
      /** Whether the server has answered an ask, so the next is the page's own, not a first lookup. */
      asked() {
        return answeredOnce;
      },
      /** Whether the ask on record is a warm-up's. */
      warmed() {
        return last?.speculative === true;
      },
      /** Forget what was asked, so the ask is due again. */
      forget() {
        last = null;
        answeredOnce = false;
      },
    });
  }

  /**
   * Whether no ask for *snapshot* is worth sending, hold or none: a repository not on
   * GitHub, or an outcome whose policy pauses watching.
   *
   * @param {unknown} snapshot
   * @returns {boolean}
   */
  function refreshPaused(snapshot) {
    if (!snapshot || typeof snapshot !== "object") {
      return false;
    }
    const rec = /** @type {Record<string, unknown>} */ (snapshot);
    if (rec.state === "not_github") {
      return true;
    }
    const reason = typeof rec.reason === "string" ? rec.reason : "";
    if (refreshOutcomePolicy(reason)?.autoPause === true) {
      return true;
    }
    const last =
      rec.last_refresh && typeof rec.last_refresh === "object"
        ? /** @type {Record<string, unknown>} */ (rec.last_refresh)
        : null;
    const outcome = typeof last?.outcome === "string" ? last.outcome : "";
    return refreshOutcomePolicy(outcome)?.autoPause === true;
  }

  /**
   * Report *work*, the request a projection's read or resume started, in flight until it
   * settles (`controls.track`), so a view never sees the gap between the two.
   *
   * @param {MetabrowserProjectionControls | undefined} controls
   * @param {Promise<unknown>} work
   */
  function trackWork(controls, work) {
    if (typeof controls?.track === "function") {
      controls.track(work);
    } else {
      void work;
    }
  }

  /**
   * Whether background refresh watching should pause on *outcome*.
   *
   * @param {string} outcome
   * @returns {boolean}
   */
  function shouldPauseRefreshWatch(outcome) {
    return refreshOutcomePolicy(outcome)?.autoPause === true;
  }

  // ── Reset saved data ────────────────────────────────────────────────────────

  // The remedy the policies above name `reset_data`, for saved data this version cannot read
  // (`newer_cache`, `unknown_cache`). The clear discards everything this version of the
  // GitHub plugin keeps for the repository, and leaves what another version keeps in a
  // store of its own (`cache_clear_handler` in builtin_plugins/github/sidekick.py), so it
  // is one action of the page, whichever surface offered it: Overview, Pulse, Activity, and
  // Contributors (builtin_plugins/folder/github-notice.js), the Pulls tab and `/pulls`
  // (pulls-panel.js), and a pull request's page (pull-page.js) all press this one.
  const SAVED_DATA_CLEAR_ROUTE = "/api/plugin/github/cache-clear";
  const SAVED_DATA_RESET_LABEL = "Reset saved data";
  const SAVED_DATA_RESET_FAILED = "Could not reset saved GitHub data.";
  // Every press joins the clear that is running, so one that is never answered would hold
  // every surface's button until a reload. The server answers within its own wait for the
  // cache's lock (`DirLock`, cache/local_sqlite.py), so this is past that wait: a slow
  // clear is answered, and only a lost one ends here.
  const SAVED_DATA_CLEAR_TIMEOUT_MS = 40_000;
  // The shared projections read from the repository's saved GitHub data. `updates` carries
  // GitHub events too, and the Activity view reads it again once `github-activity` settles.
  const SAVED_GITHUB_PROJECTIONS = Object.freeze([
    "repo-metadata",
    "github-contributors",
    "github-activity",
    "github-releases",
  ]);

  /**
   * The one reset of saved GitHub data for the page whose projections *store* holds.
   *
   * `reset()` posts the clear once, however many surfaces press it while it runs, and
   * answers whether the data was cleared. The server's words stay out of the page: a
   * refusal, or a request with no answer by its deadline, is `false`, which the pressed surface says
   * as `failed`, and nothing reads again. A clear that succeeded restarts every live
   * projection in `SAVED_GITHUB_PROJECTIONS` (`restartProjections`), so no answer asked
   * for before it lands, then tells each `subscribe` listener, the surfaces that hold
   * saved data of their own and read it again, and answers once the restarted
   * projections have. A surface unsubscribes when it goes.
   *
   * @param {MetabrowserObjectsApi} store
   * @param {{fetch?: typeof fetch, deadline?: (timeoutMs: number) => AbortSignal}} [deps]
   * @returns {MetabrowserSavedGitHubData}
   */
  function createSavedDataReset(store, deps = {}) {
    /** @type {Promise<boolean> | null} */
    let running = null;
    /** @type {Set<() => void>} */
    const listeners = new Set();

    /** @returns {Promise<boolean>} */
    async function clear() {
      try {
        const response = await (deps.fetch ?? global.fetch).call(global, SAVED_DATA_CLEAR_ROUTE, {
          method: "POST",
          headers: { "content-type": "application/json" },
          cache: "no-store",
          body: "{}",
          signal: (deps.deadline ?? ((ms) => AbortSignal.timeout(ms)))(SAVED_DATA_CLEAR_TIMEOUT_MS),
        });
        return response.ok;
      } catch {
        return false;
      }
    }

    /** @returns {Promise<boolean>} */
    async function run() {
      try {
        if (!(await clear())) {
          return false;
        }
        const restarted = store.restartProjections(SAVED_GITHUB_PROJECTIONS);
        for (const listener of [...listeners]) {
          try {
            listener();
          } catch (error) {
            console.error("metabrowser saved GitHub data listener error", error);
          }
        }
        await restarted;
        return true;
      } finally {
        running = null;
      }
    }

    return Object.freeze({
      label: SAVED_DATA_RESET_LABEL,
      failed: SAVED_DATA_RESET_FAILED,
      reset() {
        running ??= run();
        return running;
      },
      /** @param {() => void} listener */
      subscribe(listener) {
        listeners.add(listener);
        return () => {
          listeners.delete(listener);
        };
      },
    });
  }

  // Bounded background poll cadence for asynchronous `/api/git/pulse` indexing and
  // `/api/plugin/github/repo-metadata-refresh` jobs. Both stop immediately when settled,
  // invalidated, or released (`onIdle` / `dispose`).
  const GIT_PULSE_POLL_INTERVAL_MS = 200;
  const REPO_METADATA_POLL_INTERVAL_MS = 250;
  const PROJECTION_MAX_POLLS = 120;
  const PROJECTION_REQUEST_TIMEOUT_MS = 15_000;
  // How long a GitHub source waits for one answer of its routes: a read of saved data, or
  // the acknowledgement of an ask, which admits a job and does not wait for it. The bound
  // is what the server can take with nothing lost, so that a slow answer is taken and only
  // a lost one ends here. A request that finds this build's store unborn waits for
  // another's carry into it (`SEED_READ_WAIT_S`, builtin_plugins/github/provider_seed.py)
  // or carries the earlier catalog itself, which took a few seconds at the store's bounds
  // (measured beside that constant), and any read can then wait out SQLite's busy timeout
  // behind a writer (`BUSY_TIMEOUT_MS`, cache/local_sqlite.py). Those two waits alone come
  // to the bound of the other projections. `tests/test_github_source_deadline.py` takes
  // the wait from each route's own first request to such a store and holds this above the
  // two together; what is left is for the carry, a loaded machine, and the transfer.
  const GITHUB_SOURCE_REQUEST_TIMEOUT_MS = 30_000;
  const PROJECTION_POLL_BACKOFF_BASE_MS = 1_000;
  const PROJECTION_POLL_BACKOFF_CAP_MS = 30_000;

  // Outcomes that indicate an automatic background `POST` should not loop are derived from
  // `REFRESH_OUTCOME_POLICIES` via `isKnownRefreshFailure`. An explicit user `refresh()`
  // (`{ retry: true }`) still attempts a fresh read.

  /**
   * Register the canonical repository pulse object types (`repository`, `contributor`,
   * `release`, `event`, `update`) and shared `mb.objects` projections (`"git-pulse"`,
   * `"git-pulse-commits"`, `"repo-metadata"`, `"git-contributors"`, `"git-contributor"`,
   * `"github-contributors"`, `"updates"`, `"github-activity"`, `"github-releases"`) on
   * *store*. Safe to call on isolated stores in browserless sessions with injected deps.
   *
   * @param {MetabrowserObjectsApi} store
   * @param {{
   *   fetch?: typeof fetch,
   *   setTimeout?: typeof setTimeout,
   *   clearTimeout?: typeof clearTimeout,
   *   gitPollIntervalMs?: number,
   *   metadataPollIntervalMs?: number,
   *   maxPolls?: number,
   *   now?: () => number,
   *   isOnline?: () => boolean,
   *   isVisible?: () => boolean,
   *   requestTimeoutMs?: number,
   *   withRequestDeadline?: MetabrowserPublicSdk["errors"]["withRequestDeadline"],
   * }} [deps]
   */
  function registerPulseProjections(store, deps = {}) {
    /**
     * @typedef {MetabrowserProjectionSource & {
     *   onConnectivityChange?: (online: boolean, active?: boolean) => void,
     *   onVisibilityChange?: (visible: boolean) => void,
     * }} ConnectivityProjectionSource
     */
    const extStore =
      /** @type {MetabrowserObjectsApi & { isOnline?: () => boolean, isVisible?: () => boolean }} */ (
        store
      );
    /** @type {typeof fetch} */
    const fetchImpl = (input, init) => {
      const fn = deps.fetch ?? global.fetch;
      if (typeof fn !== "function") {
        return Promise.reject(new Error("fetch is unavailable"));
      }
      return fn.call(global, input, init);
    };
    const setTimer =
      deps.setTimeout ??
      (typeof global.setTimeout === "function" ? global.setTimeout.bind(global) : setTimeout);
    const clearTimer =
      deps.clearTimeout ??
      (typeof global.clearTimeout === "function" ? global.clearTimeout.bind(global) : clearTimeout);
    const gitPollMs = deps.gitPollIntervalMs ?? GIT_PULSE_POLL_INTERVAL_MS;
    const metadataPollMs = deps.metadataPollIntervalMs ?? REPO_METADATA_POLL_INTERVAL_MS;
    const maxPolls = deps.maxPolls ?? PROJECTION_MAX_POLLS;
    // The clock a hold lifts by (`autoRefreshHeld`).
    const now = typeof deps.now === "function" ? deps.now : () => Date.now();
    const requestTimeoutMs = deps.requestTimeoutMs ?? PROJECTION_REQUEST_TIMEOUT_MS;
    const githubTimeoutMs = deps.requestTimeoutMs ?? GITHUB_SOURCE_REQUEST_TIMEOUT_MS;
    const isOnline =
      typeof deps.isOnline === "function"
        ? deps.isOnline
        : typeof extStore.isOnline === "function"
          ? extStore.isOnline
          : () => global.navigator?.onLine !== false;
    const isVisible =
      typeof deps.isVisible === "function"
        ? deps.isVisible
        : typeof extStore.isVisible === "function"
          ? extStore.isVisible
          : () => global.document?.visibilityState !== "hidden";

    /**
     * Build an Error annotated with HTTP status and optional structured server `code`.
     *
     * @param {"GET" | "POST"} method
     * @param {string} route
     * @param {number} status
     * @param {string | null} code
     * @returns {Error & {status: number, code: string | null}}
     */
    function makeHttpError(method, route, status, code) {
      const err = /** @type {Error & {status: number, code: string | null}} */ (
        new Error(`${method} ${route} failed (${status})`)
      );
      err.status = status;
      err.code = code;
      return err;
    }

    /**
     * Read structured `code` from an error JSON response without throwing if non-JSON.
     *
     * @param {Response} response
     * @returns {Promise<string | null>}
     */
    async function readResponseCode(response) {
      try {
        const body = await response.json();
        return body && typeof body === "object" && typeof body.code === "string" ? body.code : null;
      } catch {
        return null;
      }
    }

    /**
     * Read an `ETag` response header safely across real `Response` objects and lightweight
     * browserless test mocks that may omit `headers` or `headers.get`.
     *
     * @param {Response | null | undefined} response
     * @returns {string | null}
     */
    function readResponseEtag(response) {
      if (!response?.headers || typeof response.headers.get !== "function") {
        return null;
      }
      const raw = response.headers.get("etag");
      return typeof raw === "string" && raw.trim() ? raw.trim() : null;
    }

    /** @param {unknown} error @returns {boolean} */
    function isAbortErr(error) {
      return Boolean(
        error &&
          typeof error === "object" &&
          "name" in error &&
          /** @type {{name?: unknown}} */ (error).name === "AbortError",
      );
    }

    /**
     * Re-run a projection's `read()` on connectivity recovery when an initial GET failed
     * before any snapshot landed (`lastSnapshot === null`), forwarding the result or error
     * into *controls*.
     *
     * @param {ConnectivityProjectionSource} source
     * @param {MetabrowserProjectionControls | undefined} controls
     * @param {() => boolean} isDisposed
     */
    function recoverInitialRead(source, controls, isDisposed) {
      trackWork(
        controls,
        Promise.resolve()
          .then(() => source.read())
          .then(
            /** @param {unknown} snapshot */
            (snapshot) => {
              if (isDisposed() || snapshot === undefined) {
                return;
              }
              const isRefreshing =
                snapshot &&
                typeof snapshot === "object" &&
                /** @type {Record<string, unknown>} */ (snapshot).refreshing === true;
              controls?.update(snapshot, {
                freshness: isRefreshing ? "refreshing" : "current",
              });
            },
            /** @param {unknown} error */
            (error) => {
              if (!isDisposed() && !isAbortErr(error)) {
                controls?.fail?.(error, { freshness: "error" });
              }
            },
          ),
      );
    }

    /** @param {unknown} error @returns {boolean} */
    function isTransportError(error) {
      if (!error || typeof error !== "object") {
        return true;
      }
      if (isAbortErr(error)) {
        return false;
      }
      if (
        "status" in error &&
        typeof (/** @type {{status?: unknown}} */ (error).status) === "number"
      ) {
        const status = /** @type {{status: number}} */ (error).status;
        return status === 0 || status === 408 || status === 425 || status === 429 || status >= 500;
      }
      return true;
    }

    /**
     * Wrap `fetchImpl` + response decoding in `withRequestDeadline` when available,
     * degrading cleanly in minimal unit-test sandboxes that omit `MetabrowserRequestErrors`.
     *
     * @template T
     * @param {string} route
     * @param {RequestInit} init
     * @param {(response: Response) => Promise<T>} decode
     * @param {number} [timeoutMs]
     * @returns {Promise<T>}
     */
    function fetchWithDeadline(route, init, decode, timeoutMs = requestTimeoutMs) {
      const owner = init.signal ?? undefined;
      const run = async (/** @type {AbortSignal | undefined} */ signal) => {
        const response = await fetchImpl(route, signal ? { ...init, signal } : init);
        return decode(response);
      };
      const deadline =
        deps.withRequestDeadline ?? global.MetabrowserRequestErrors?.withRequestDeadline;
      const canDeadline =
        typeof deadline === "function" &&
        Number.isFinite(timeoutMs) &&
        timeoutMs > 0 &&
        typeof AbortSignal === "function" &&
        typeof AbortSignal.timeout === "function" &&
        typeof AbortSignal.any === "function";
      if (canDeadline) {
        return deadline((signal) => run(signal), { owner, timeoutMs });
      }
      return run(owner);
    }

    /**
     * One request of a GitHub source, bounded by what the server can take to answer it
     * (`GITHUB_SOURCE_REQUEST_TIMEOUT_MS`). Every request the four GitHub sources send
     * goes through here. A request given up on may still be answered, so what a source
     * does with the answer stays outside *decode*.
     *
     * @template T
     * @param {string} route
     * @param {RequestInit} init
     * @param {(response: Response) => Promise<T>} decode
     * @returns {Promise<T>}
     */
    function githubRequest(route, init, decode) {
      return fetchWithDeadline(route, init, decode, githubTimeoutMs);
    }

    /** Whether *snapshot* says that the server's job runs. @param {unknown} snapshot */
    function isRefreshing(snapshot) {
      return Boolean(
        snapshot &&
          typeof snapshot === "object" &&
          /** @type {Record<string, unknown>} */ (snapshot).refreshing === true,
      );
    }

    /**
     * Centralized poller shared by all 9 pulse/activity/releases/contributors projections.
     * Pauses scheduled polls while hidden without burning `maxPolls`, resumes when visible,
     * and applies bounded exponential backoff on transient poll read errors instead of
     * hammering at 200–250 ms or dying permanently.
     *
     * @param {{
     *   pollMs: number,
     *   maxPolls: number,
     *   isDisposed: () => boolean,
     *   getToken: () => number,
     *   onStep: (token: number) => Promise<boolean>,
     *   onTimeout: () => void,
     *   onError: (error: unknown) => void,
     * }} config
     */
    function createProjectionPoller(config) {
      /** @type {ReturnType<typeof setTimeout> | null} */
      let pollTimer = null;
      /** @type {ReturnType<typeof setTimeout> | null} */
      let waitTimer = null;
      /** @type {((ok: boolean) => void) | null} */
      let waitResolve = null;
      /** @type {(() => void) | null} */
      let visibleResolve = null;
      let pollCount = 0;
      let errorStreak = 0;
      let paused = false;
      let pausedToken = 0;
      /** @type {number | null} */
      let stepToken = null;
      /** @type {number | null} */
      let waitToken = null;
      /** @type {number | null} */
      let loopToken = null;

      function isPending() {
        const current = config.getToken();
        return (
          pollTimer !== null ||
          (paused && pausedToken === current) ||
          stepToken === current ||
          waitToken === current ||
          loopToken === current
        );
      }

      function cancel() {
        if (pollTimer !== null) {
          clearTimer(pollTimer);
          pollTimer = null;
        }
        if (waitTimer !== null) {
          clearTimer(waitTimer);
          waitTimer = null;
        }
        if (waitResolve !== null) {
          const resolve = waitResolve;
          waitResolve = null;
          resolve(false);
        }
        if (visibleResolve !== null) {
          const resolve = visibleResolve;
          visibleResolve = null;
          resolve();
        }
        pollCount = 0;
        errorStreak = 0;
        paused = false;
        stepToken = null;
        waitToken = null;
        loopToken = null;
      }

      /** @param {number} token @param {number} [delayOverrideMs] */
      function schedule(token, delayOverrideMs) {
        if (config.isDisposed() || token !== config.getToken() || isPending()) {
          return;
        }
        if (!isVisible()) {
          paused = true;
          pausedToken = token;
          return;
        }
        if (pollCount >= config.maxPolls) {
          config.onTimeout();
          return;
        }
        paused = false;
        pollCount += 1;
        const delayMs = delayOverrideMs ?? config.pollMs;
        pollTimer = setTimer(async () => {
          pollTimer = null;
          if (config.isDisposed() || token !== config.getToken()) {
            return;
          }
          if (!isVisible()) {
            pollCount = Math.max(0, pollCount - 1);
            paused = true;
            pausedToken = token;
            return;
          }
          stepToken = token;
          let stepDone = true;
          /** @type {number | undefined} */
          let nextDelayMs;
          try {
            const done = await config.onStep(token);
            if (config.isDisposed() || token !== config.getToken()) {
              return;
            }
            errorStreak = 0;
            stepDone = done;
          } catch (error) {
            if (config.isDisposed() || token !== config.getToken() || isAbortErr(error)) {
              return;
            }
            config.onError(error);
            if (config.isDisposed() || token !== config.getToken()) {
              return;
            }
            if (isTransportError(error)) {
              nextDelayMs = Math.min(
                PROJECTION_POLL_BACKOFF_CAP_MS,
                PROJECTION_POLL_BACKOFF_BASE_MS * 2 ** errorStreak,
              );
              errorStreak += 1;
              stepDone = false;
            }
          } finally {
            if (stepToken === token) {
              stepToken = null;
            }
          }
          if (!stepDone) {
            schedule(token, nextDelayMs);
          }
        }, delayMs);
      }

      /**
       * Sleep one poll step inside an explicit `refresh()` loop, pausing while hidden
       * without consuming `maxPolls` and resolving `false` immediately on `cancel()`.
       *
       * @param {number} token
       * @returns {Promise<boolean>}
       */
      async function waitStep(token) {
        if (config.isDisposed() || token !== config.getToken()) {
          return false;
        }
        waitToken = token;
        try {
          while (!config.isDisposed() && token === config.getToken()) {
            if (!isVisible()) {
              await new Promise((resolve) => {
                visibleResolve = () => {
                  visibleResolve = null;
                  resolve(undefined);
                };
              });
              continue;
            }
            if (pollCount >= config.maxPolls) {
              return false;
            }
            pollCount += 1;
            const slept = await new Promise((resolve) => {
              let settled = false;
              const finish = (/** @type {boolean} */ ok) => {
                if (settled) {
                  return;
                }
                settled = true;
                if (waitResolve === finish) {
                  waitResolve = null;
                }
                resolve(ok);
              };
              waitResolve = finish;
              waitTimer = setTimer(() => {
                waitTimer = null;
                finish(true);
              }, config.pollMs);
            });
            if (!slept) {
              if (config.isDisposed() || token !== config.getToken()) {
                return false;
              }
              // Interrupted because the tab became hidden: loop to await visibility.
              continue;
            }
            return !config.isDisposed() && token === config.getToken();
          }
          return false;
        } finally {
          if (waitToken === token) {
            waitToken = null;
          }
        }
      }

      /**
       * Own the poller across an explicit `refresh()` wait loop so neither `schedule()` nor
       * reconnect recovery can interleave during `waitStep` sleeps or between iterations.
       *
       * @template T
       * @param {number} token
       * @param {() => Promise<T>} fn
       * @returns {Promise<T>}
       */
      async function withWaitLoop(token, fn) {
        if (config.isDisposed() || token !== config.getToken()) {
          return fn();
        }
        loopToken = token;
        try {
          return await fn();
        } finally {
          if (loopToken === token) {
            loopToken = null;
          }
        }
      }

      /** @param {boolean} visible */
      function onVisibilityChange(visible) {
        if (!visible) {
          if (pollTimer !== null) {
            clearTimer(pollTimer);
            pollTimer = null;
            pollCount = Math.max(0, pollCount - 1);
            paused = true;
            pausedToken = config.getToken();
          }
          if (waitTimer !== null) {
            clearTimer(waitTimer);
            waitTimer = null;
            pollCount = Math.max(0, pollCount - 1);
            if (waitResolve !== null) {
              const resolve = waitResolve;
              waitResolve = null;
              resolve(false);
            }
          }
          return;
        }
        if (visibleResolve !== null) {
          const resolve = visibleResolve;
          visibleResolve = null;
          resolve();
        }
        if (paused && !config.isDisposed() && pausedToken === config.getToken()) {
          paused = false;
          errorStreak = 0;
          schedule(config.getToken());
        }
      }

      return Object.freeze({
        schedule,
        waitStep,
        withWaitLoop,
        onVisibilityChange,
        cancel,
        isPending,
      });
    }

    /**
     * Build the abort error for an aborted `AbortSignal`, safe across VM realms where a host
     * `DOMException` may not satisfy `instanceof Error`.
     *
     * @param {AbortSignal} signal
     * @returns {unknown}
     */
    function signalAbortError(signal) {
      if (isAbortErr(signal.reason)) {
        return signal.reason;
      }
      const err = new Error("The operation was aborted.");
      err.name = "AbortError";
      return err;
    }

    /**
     * Shared `onConnectivityChange` lifecycle for the four GitHub projections (`repo-metadata`,
     * `github-contributors`, `github-activity`, `github-releases`).
     *
     * Going offline cancels only an in-flight upstream `POST` (leaving Plane A local `GET`s and
     * active pollers intact) and abandons that unjudged ask without poisoning the projection.
     * Coming online marks judged asks due once no job or `POST` is active, clears any stale
     * `network_error` backoff hold, and resumes `follow` or `recoverInitialRead` only when the
     * source is idle — never racing an in-flight `read()`, poll step, `POST`, or explicit
     * `refresh()` wait loop.
     *
     * @param {{
     *   isDisposed: () => boolean,
     *   isBusy: () => boolean,
     *   isPollerPending: () => boolean,
     *   hasActivePost: () => boolean,
     *   abortActivePost: () => void,
     *   standingAsk: ReturnType<typeof createStandingAsk>,
     *   clearSnapshotBackoff: () => void,
     *   getSnapshot: () => unknown,
     *   followSnapshot: (snapshot: unknown) => void,
     *   recoverInitial: () => void,
     *   markReconnectedDuringRead: () => void,
     * }} config
     * @returns {(online: boolean, active?: boolean) => void}
     */
    function createGitHubConnectivityHandler(config) {
      return (online, active = true) => {
        if (!online) {
          if (config.hasActivePost()) {
            config.standingAsk.abandon();
            config.abortActivePost();
          }
          return;
        }
        const pollerPending = config.isPollerPending();
        const hasPost = config.hasActivePost();
        if (!pollerPending && !hasPost) {
          config.standingAsk.reconnected();
        }
        config.clearSnapshotBackoff();
        if (!active || config.isDisposed()) {
          return;
        }
        if (config.isBusy()) {
          if (!pollerPending && !hasPost) {
            config.markReconnectedDuringRead();
          }
          return;
        }
        const snapshot = config.getSnapshot();
        if (snapshot !== null) {
          config.followSnapshot(snapshot);
        } else {
          config.recoverInitial();
        }
      };
    }

    store.registerType("repository", { scope: "repository" });
    store.registerType("contributor", { scope: "revision" });
    store.registerType("release", { scope: "repository" });
    store.registerType("event", { scope: "revision" });
    store.registerType("update", { scope: "revision" });

    store.registerProjection("git-pulse", (ref, _api, controls) => {
      const params = ref.params ?? {};
      const query = new URLSearchParams({
        window: typeof params.window === "string" && params.window ? params.window : "all",
        scope: typeof params.scope === "string" && params.scope ? params.scope : "default",
        include_churn:
          typeof params.include_churn === "string" && params.include_churn
            ? params.include_churn
            : "0",
        sync: typeof params.sync === "string" && params.sync ? params.sync : "0",
      });
      const route = `/api/git/pulse?${query.toString()}`;

      /** @type {AbortController | null} */
      let activeController = null;
      let runToken = 0;
      let disposed = false;

      /** @param {number} token */
      async function fetchPulse(token) {
        const controller = new AbortController();
        activeController = controller;
        try {
          const payload = await fetchWithDeadline(
            route,
            {
              method: "GET",
              headers: { Accept: "application/json" },
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", route, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return payload;
          }
          return payload;
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      /** @param {unknown} snapshot @returns {boolean} */
      function isIndexing(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return false;
        }
        const rec = /** @type {Record<string, unknown>} */ (snapshot);
        const progress =
          rec.progress && typeof rec.progress === "object"
            ? /** @type {Record<string, unknown>} */ (rec.progress)
            : null;
        return rec.is_repo === true && progress?.state === "indexing";
      }

      const poller = createProjectionPoller({
        pollMs: gitPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const next = await fetchPulse(token);
          if (disposed || token !== runToken) {
            return true;
          }
          const indexing = isIndexing(next);
          controls?.update(next, { freshness: indexing ? "refreshing" : "current" });
          return !indexing;
        },
        onTimeout() {
          controls?.fail?.(new Error("Repository pulse indexing timed out."), {
            freshness: "error",
          });
        },
        onError(error) {
          // Surface non-abort poll failures while indexing so the panel exits loading with Retry.
          controls?.fail?.(error, { freshness: "error" });
        },
      });

      function cancelWork() {
        runToken += 1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
      }

      async function readOnce() {
        cancelWork();
        const token = runToken;
        const snapshot = await fetchPulse(token);
        if (!disposed && token === runToken && isIndexing(snapshot)) {
          poller.schedule(token);
        }
        return snapshot;
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "revision",
        read: readOnce,
        refresh: readOnce,
        seedObjects(snapshot, api) {
          if (!snapshot || typeof snapshot !== "object") {
            return;
          }
          const rec = /** @type {Record<string, unknown>} */ (snapshot);
          if (rec.is_repo !== true) {
            return;
          }
          const generation =
            typeof rec.generation === "string" && rec.generation ? rec.generation : null;
          const contributors = Array.isArray(rec.top_contributors) ? rec.top_contributors : [];
          for (const item of contributors) {
            if (item && typeof item === "object" && item.type === "contributor") {
              try {
                api.put(item, { feed: "git-pulse", generation });
              } catch {
                // Skip non-canonical entries without disrupting projection delivery.
              }
            }
          }
          const latest = rec.latest_commit;
          if (
            latest &&
            typeof latest === "object" &&
            /** @type {Record<string, unknown>} */ (latest).type === "commit"
          ) {
            try {
              api.put(latest, { feed: "git-pulse", generation });
            } catch {
              // Skip non-canonical entries.
            }
          }
        },
        onIdle: cancelWork,
        onResume(snapshot) {
          if (disposed) {
            return;
          }
          if (isIndexing(snapshot)) {
            poller.schedule(runToken);
          }
        },
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate: cancelWork,
        dispose() {
          disposed = true;
          cancelWork();
        },
      };
      return source;
    });

    store.registerProjection("git-pulse-commits", (ref, _api, controls) => {
      const params = ref.params ?? {};
      const query = new URLSearchParams({
        window: typeof params.window === "string" && params.window ? params.window : "30d",
        scope: typeof params.scope === "string" && params.scope ? params.scope : "default",
        sync: typeof params.sync === "string" && params.sync ? params.sync : "0",
      });
      if (
        (typeof params.now === "string" && params.now) ||
        (typeof params.now === "number" && Number.isFinite(params.now))
      ) {
        query.set("now", String(params.now));
      }
      const route = `/api/git/pulse/commits?${query.toString()}`;

      /** @type {AbortController | null} */
      let activeController = null;
      let runToken = 0;
      let disposed = false;

      /** @param {number} token */
      async function fetchCommitBars(token) {
        const controller = new AbortController();
        activeController = controller;
        try {
          const payload = await fetchWithDeadline(
            route,
            {
              method: "GET",
              headers: { Accept: "application/json" },
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", route, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return payload;
          }
          return payload;
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      /** @param {unknown} snapshot @returns {boolean} */
      function isCommitBarsIndexing(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return false;
        }
        const rec = /** @type {Record<string, unknown>} */ (snapshot);
        if (rec.is_repo !== true) {
          return false;
        }
        const progress =
          rec.progress && typeof rec.progress === "object"
            ? /** @type {Record<string, unknown>} */ (rec.progress)
            : null;
        return (
          progress?.state === "indexing" || (rec.available === false && rec.reason === "indexing")
        );
      }

      const poller = createProjectionPoller({
        pollMs: gitPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const next = await fetchCommitBars(token);
          if (disposed || token !== runToken) {
            return true;
          }
          const indexing = isCommitBarsIndexing(next);
          controls?.update(next, { freshness: indexing ? "refreshing" : "current" });
          return !indexing;
        },
        onTimeout() {
          controls?.fail?.(new Error("Commit bar history indexing timed out."), {
            freshness: "error",
          });
        },
        onError(error) {
          controls?.fail?.(error, { freshness: "error" });
        },
      });

      function cancelWork() {
        runToken += 1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
      }

      async function readOnce() {
        cancelWork();
        const token = runToken;
        const snapshot = await fetchCommitBars(token);
        if (!disposed && token === runToken && isCommitBarsIndexing(snapshot)) {
          poller.schedule(token);
        }
        return snapshot;
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "revision",
        read: readOnce,
        refresh: readOnce,
        onIdle: cancelWork,
        onResume(snapshot) {
          if (disposed) {
            return;
          }
          if (isCommitBarsIndexing(snapshot)) {
            poller.schedule(runToken);
          }
        },
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate: cancelWork,
        dispose() {
          disposed = true;
          cancelWork();
        },
      };
      return source;
    });

    store.registerProjection("repo-metadata", (_ref, _api, controls) => {
      const GET_ROUTE = "/api/plugin/github/repo-metadata";
      const POST_ROUTE = "/api/plugin/github/repo-metadata-refresh";

      /** @type {AbortController | null} */
      let activeController = null;
      /** @type {AbortController | null} */
      let activePostController = null;
      let runToken = 0;
      let reconnectedReadToken = -1;
      let disposed = false;
      // The refresh this source asks for, a reader's Retry among its asks (`postRefresh`).
      const standingAsk = createStandingAsk({ isOnline });
      /** @type {unknown} */
      let lastSnapshot = null;

      /** @param {unknown} snapshot @returns {boolean} */
      function hasStanding(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return false;
        }
        const env = /** @type {Record<string, unknown>} */ (snapshot);
        const repo =
          env.repository && typeof env.repository === "object"
            ? /** @type {Record<string, unknown>} */ (env.repository)
            : null;
        return Boolean(repo?.standing && typeof repo.standing === "object");
      }

      /** @param {number} token */
      async function fetchStatus(token) {
        const controller = new AbortController();
        activeController = controller;
        try {
          const payload = await githubRequest(
            GET_ROUTE,
            {
              method: "GET",
              headers: { Accept: "application/json" },
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", GET_ROUTE, response.status, code);
              }
              return response.json();
            },
          );
          if (!disposed && token === runToken) {
            standingAsk.seen(payload);
          }
          return payload;
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      /** @param {number} token @param {boolean} retry */
      async function postRefresh(token, retry) {
        const controller = new AbortController();
        activePostController = controller;
        const asked = standingAsk.begin(lastSnapshot);
        try {
          const payload = await githubRequest(
            POST_ROUTE,
            {
              method: "POST",
              headers: {
                Accept: "application/json",
                "content-type": "application/json",
              },
              cache: "no-store",
              body: JSON.stringify(retry ? { retry: true } : {}),
              signal: controller.signal,
            },
            async (response) => {
              if (response.status === 409) {
                const servedPin = response.headers?.get?.("x-metabrowser-pin-changed") ?? null;
                if (servedPin !== null) {
                  throw makeHttpError("POST", POST_ROUTE, 409, "pin_changed");
                }
                return null;
              }
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("POST", POST_ROUTE, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return null;
          }
          if (controller.signal.aborted) {
            throw signalAbortError(controller.signal);
          }
          const answer =
            payload && typeof payload === "object"
              ? /** @type {{refresh?: string, repo_metadata?: unknown}} */ (payload)
              : null;
          asked.answer(answer?.repo_metadata);
          return answer;
        } catch (error) {
          if (!controller.signal.aborted) {
            asked.failed(isTransportError(error));
          }
          throw error;
        } finally {
          if (activePostController === controller) {
            activePostController = null;
          }
        }
      }

      /** @param {unknown} snapshot @returns {boolean} */
      function shouldAutoRefresh(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return false;
        }
        const rec = /** @type {Record<string, unknown>} */ (snapshot);
        const state = typeof rec.state === "string" ? rec.state : "";
        if (state !== "absent" && state !== "stale") {
          return false;
        }
        return rec.refreshing !== true && !autoRefreshHeld(rec, { nowMs: now() });
      }

      const poller = createProjectionPoller({
        pollMs: metadataPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const next = await fetchStatus(token);
          if (disposed || token !== runToken) {
            return true;
          }
          lastSnapshot = next;
          const refreshing =
            next &&
            typeof next === "object" &&
            /** @type {Record<string, unknown>} */ (next).refreshing === true;
          controls?.update(next, { freshness: refreshing ? "refreshing" : "current" });
          return !refreshing;
        },
        onTimeout() {
          controls?.fail?.(new Error("Repository metadata refresh timed out."), {
            freshness: hasStanding(lastSnapshot) ? "stale" : "error",
          });
        },
        onError(error) {
          // Keep prior cached standing intact on poll failure; clear pending when uncached.
          controls?.fail?.(error, { freshness: hasStanding(lastSnapshot) ? "stale" : "error" });
        },
      });

      function cancelWork() {
        runToken += 1;
        reconnectedReadToken = -1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
        if (activePostController !== null) {
          activePostController.abort();
          activePostController = null;
        }
        // An ask this aborted before its answer was never judged.
        standingAsk.abandon();
      }

      /** @param {number} token */
      async function startBackgroundRefresh(token) {
        try {
          const started = await postRefresh(token, false);
          if (disposed || token !== runToken || !started?.repo_metadata) {
            return;
          }
          const env = /** @type {Record<string, unknown>} */ (started.repo_metadata);
          lastSnapshot = env;
          const refreshing = env.refreshing === true;
          controls?.update(env, { freshness: refreshing ? "refreshing" : "current" });
          if (refreshing) {
            poller.schedule(token);
          }
        } catch (error) {
          if (disposed || token !== runToken || isAbortErr(error)) {
            return;
          }
          // Surface non-abort cold POST failures so standing clears pending and panel offers Retry.
          controls?.fail?.(error, { freshness: hasStanding(lastSnapshot) ? "stale" : "error" });
        }
      }

      /**
       * What *snapshot* calls for: its running job is followed to its end, or the ask it
       * warrants is sent if one is due. A read, a surface's return, and a reconnect all
       * end here.
       *
       * @param {unknown} snapshot
       */
      function follow(snapshot) {
        const token = runToken;
        if (isRefreshing(snapshot)) {
          poller.schedule(token);
        } else if (standingAsk.due(snapshot) && shouldAutoRefresh(snapshot)) {
          trackWork(controls, startBackgroundRefresh(token));
        }
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "repository",
        // A held snapshot is read again when its hold lifts, and when a surface takes it.
        revalidateAt: holdLiftsAt,
        async read() {
          cancelWork();
          const token = runToken;
          let snapshot = await fetchStatus(token);
          if (disposed || token !== runToken) {
            return snapshot;
          }
          if (reconnectedReadToken === token) {
            reconnectedReadToken = -1;
            snapshot = clearNetworkErrorBackoffHold(snapshot);
          }
          lastSnapshot = snapshot;
          follow(snapshot);
          return snapshot;
        },
        async refresh() {
          cancelWork();
          const token = runToken;
          const started = await postRefresh(token, true);
          if (disposed || token !== runToken) {
            return started?.repo_metadata ?? null;
          }
          if (!started?.repo_metadata) {
            const fallback = await fetchStatus(token);
            if (!disposed && token === runToken) {
              lastSnapshot = fallback;
            }
            return fallback;
          }
          const env = /** @type {Record<string, unknown>} */ (started.repo_metadata);
          lastSnapshot = env;
          if (env.refreshing !== true) {
            return env;
          }
          controls?.update(env, { freshness: "refreshing" });
          // Poll until settled so explicit callers awaiting refresh() see the updated state.
          return poller.withWaitLoop(token, async () => {
            let latest = env;
            while (await poller.waitStep(token)) {
              const next = await fetchStatus(token);
              if (disposed || token !== runToken) {
                return latest;
              }
              latest = /** @type {Record<string, unknown>} */ (next);
              lastSnapshot = latest;
              if (latest.refreshing !== true) {
                return latest;
              }
              controls?.update(latest, { freshness: "refreshing" });
            }
            if (!disposed && token === runToken && latest.refreshing === true) {
              throw new Error("Repository metadata refresh timed out.");
            }
            return latest;
          });
        },
        seedObjects(snapshot, api) {
          if (!snapshot || typeof snapshot !== "object") {
            return;
          }
          const env = /** @type {Record<string, unknown>} */ (snapshot);
          const repo =
            env.repository && typeof env.repository === "object"
              ? /** @type {Record<string, unknown>} */ (env.repository)
              : null;
          if (!repo?.standing || typeof repo.standing !== "object") {
            return;
          }
          const revision = typeof env.revision === "string" && env.revision ? env.revision : null;
          const title =
            typeof repo.title === "string" && repo.title.trim() ? repo.title : "Repository";
          const updatedAt = typeof repo.updated_at === "string" ? repo.updated_at : null;
          api.put(
            {
              type: "repository",
              id: "root",
              href: "/view/",
              title,
              updated_at: updatedAt,
              url: typeof repo.url === "string" ? repo.url : null,
            },
            {
              feed: "repo-metadata",
              generation: revision,
              facets: { standing: repo.standing },
              facetRevisions: { standing: revision },
            },
          );
          const releases = Array.isArray(env.releases) ? env.releases : [];
          for (const rel of releases) {
            if (rel && typeof rel === "object" && rel.type === "release") {
              try {
                api.put(rel, { feed: "repo-metadata", generation: revision });
              } catch {
                // Skip non-canonical release records.
              }
            }
          }
        },
        onIdle() {
          cancelWork();
          standingAsk.released();
        },
        onResume(snapshot) {
          if (disposed) {
            return;
          }
          lastSnapshot = snapshot;
          follow(snapshot);
        },
        onConnectivityChange: createGitHubConnectivityHandler({
          isDisposed: () => disposed,
          isBusy: () =>
            activeController !== null || activePostController !== null || poller.isPending(),
          isPollerPending: () => poller.isPending(),
          hasActivePost: () => activePostController !== null,
          abortActivePost: () => {
            const controller = activePostController;
            activePostController = null;
            controller?.abort();
          },
          standingAsk,
          clearSnapshotBackoff: () => {
            lastSnapshot = clearNetworkErrorBackoffHold(lastSnapshot);
          },
          getSnapshot: () => lastSnapshot,
          followSnapshot: (snapshot) => follow(snapshot),
          recoverInitial: () => recoverInitialRead(source, controls, () => disposed),
          markReconnectedDuringRead: () => {
            reconnectedReadToken = runToken;
          },
        }),
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate() {
          standingAsk.forget();
          lastSnapshot = null;
          cancelWork();
        },
        dispose() {
          disposed = true;
          cancelWork();
        },
      };
      return source;
    });

    const GIT_CONTRIBUTORS_VALID_SORTS = new Set(["commits", "recent", "name"]);
    const FULL_OID_RE = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i;
    const CONTRIBUTORS_REFRESH_BATCH_CAP = 20;

    /** @param {unknown} snapshot @returns {boolean} */
    function isGitProgressIndexing(snapshot) {
      if (!snapshot || typeof snapshot !== "object") {
        return false;
      }
      const rec = /** @type {Record<string, unknown>} */ (snapshot);
      const progress =
        rec.progress && typeof rec.progress === "object"
          ? /** @type {Record<string, unknown>} */ (rec.progress)
          : null;
      return rec.is_repo === true && progress?.state === "indexing";
    }

    store.registerProjection("git-contributors", (ref, _api, controls) => {
      const params = ref.params ?? {};
      const rawSort = typeof params.sort === "string" ? params.sort : "commits";
      const baseQuery = new URLSearchParams({
        window: typeof params.window === "string" && params.window ? params.window : "all",
        scope: typeof params.scope === "string" && params.scope ? params.scope : "default",
        sort: GIT_CONTRIBUTORS_VALID_SORTS.has(rawSort) ? rawSort : "commits",
        include_bots:
          typeof params.include_bots === "string" && params.include_bots
            ? params.include_bots
            : "1",
        include_coauthors:
          typeof params.include_coauthors === "string" && params.include_coauthors
            ? params.include_coauthors
            : "0",
        sync: typeof params.sync === "string" && params.sync ? params.sync : "0",
      });
      if (typeof params.q === "string" && params.q) {
        baseQuery.set("q", params.q);
      }
      if (
        (typeof params.limit === "string" && params.limit) ||
        (typeof params.limit === "number" && Number.isFinite(params.limit))
      ) {
        baseQuery.set("limit", String(params.limit));
      }
      if (
        (typeof params.now === "string" && params.now) ||
        (typeof params.now === "number" && Number.isFinite(params.now))
      ) {
        baseQuery.set("now", String(params.now));
      }

      /** @param {string | null} [after] */
      function routeFor(after = null) {
        if (!after) {
          return `/api/git/contributors?${baseQuery.toString()}`;
        }
        const paged = new URLSearchParams(baseQuery);
        paged.set("after", after);
        return `/api/git/contributors?${paged.toString()}`;
      }

      /** @type {AbortController | null} */
      let activeController = null;
      let runToken = 0;
      let disposed = false;
      /** @type {Record<string, unknown> | null} */
      let lastSnapshot = null;

      /** @param {number} token @param {string | null} [after] */
      async function fetchPage(token, after = null) {
        const route = routeFor(after);
        const controller = new AbortController();
        activeController = controller;
        try {
          const payload = await fetchWithDeadline(
            route,
            {
              method: "GET",
              headers: { Accept: "application/json" },
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", route, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return payload;
          }
          return payload;
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      const poller = createProjectionPoller({
        pollMs: gitPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const next = await fetchPage(token, null);
          if (disposed || token !== runToken) {
            return true;
          }
          if (next && typeof next === "object") {
            lastSnapshot = /** @type {Record<string, unknown>} */ (next);
          }
          const indexing = isGitProgressIndexing(next);
          controls?.update(next, { freshness: indexing ? "refreshing" : "current" });
          return !indexing;
        },
        onTimeout() {
          controls?.fail?.(new Error("Contributors indexing timed out."), {
            freshness: "error",
          });
        },
        onError(error) {
          controls?.fail?.(error, { freshness: "error" });
        },
      });

      function cancelWork() {
        runToken += 1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
      }

      async function readOnce() {
        cancelWork();
        const token = runToken;
        const snapshot = await fetchPage(token, null);
        if (!disposed && token === runToken) {
          if (snapshot && typeof snapshot === "object") {
            lastSnapshot = /** @type {Record<string, unknown>} */ (snapshot);
          }
          if (isGitProgressIndexing(snapshot)) {
            poller.schedule(token);
          }
        }
        return snapshot;
      }

      /** @param {unknown} [options] */
      async function refreshOrPage(options) {
        const opts =
          options && typeof options === "object"
            ? /** @type {{after?: unknown, more?: unknown}} */ (options)
            : null;
        const explicitAfter =
          typeof opts?.after === "string" && opts.after.trim() ? opts.after.trim() : null;
        const cursor =
          explicitAfter ??
          (opts?.more === true && typeof lastSnapshot?.next_after === "string"
            ? lastSnapshot.next_after
            : null);
        if (!cursor) {
          return readOnce();
        }
        cancelWork();
        const token = runToken;
        try {
          const nextPage = await fetchPage(token, cursor);
          if (disposed || token !== runToken) {
            return lastSnapshot ?? nextPage;
          }
          if (!nextPage || typeof nextPage !== "object") {
            return lastSnapshot ?? nextPage;
          }
          const pageRec = /** @type {Record<string, unknown>} */ (nextPage);
          const prevRows = Array.isArray(lastSnapshot?.rows) ? lastSnapshot.rows : [];
          const addedRows = Array.isArray(pageRec.rows) ? pageRec.rows : [];
          /** @type {Set<string>} */
          const seenIds = new Set();
          /** @type {unknown[]} */
          const combined = [];
          for (const row of [...prevRows, ...addedRows]) {
            if (row && typeof row === "object") {
              const id = /** @type {Record<string, unknown>} */ (row).id;
              if (typeof id === "string" && id) {
                if (seenIds.has(id)) {
                  continue;
                }
                seenIds.add(id);
              }
            }
            combined.push(row);
          }
          const merged = {
            ...(lastSnapshot ?? {}),
            ...pageRec,
            rows: combined,
          };
          lastSnapshot = merged;
          return merged;
        } catch (error) {
          const errCode =
            error && typeof error === "object" && "code" in error
              ? /** @type {{code?: unknown}} */ (error).code
              : null;
          if (errCode === "contributors_stale") {
            // Index generation moved while paginating: restart cleanly from page 1.
            return readOnce();
          }
          throw error;
        }
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "revision",
        read: readOnce,
        refresh: refreshOrPage,
        seedObjects(snapshot, api) {
          if (!snapshot || typeof snapshot !== "object") {
            return;
          }
          const rec = /** @type {Record<string, unknown>} */ (snapshot);
          if (rec.is_repo !== true) {
            return;
          }
          const generation =
            typeof rec.generation === "string" && rec.generation ? rec.generation : null;
          const rows = Array.isArray(rec.rows) ? rec.rows : [];
          for (const item of rows) {
            if (item && typeof item === "object" && item.type === "contributor") {
              try {
                api.put(item, { feed: "git-contributors", generation });
              } catch {
                // Skip non-canonical entries without disrupting projection delivery.
              }
            }
          }
        },
        onIdle: cancelWork,
        onResume(snapshot) {
          if (disposed) {
            return;
          }
          if (snapshot && typeof snapshot === "object") {
            lastSnapshot = /** @type {Record<string, unknown>} */ (snapshot);
          }
          if (isGitProgressIndexing(snapshot)) {
            poller.schedule(runToken);
          }
        },
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate() {
          lastSnapshot = null;
          cancelWork();
        },
        dispose() {
          disposed = true;
          lastSnapshot = null;
          cancelWork();
        },
      };
      return source;
    });

    store.registerProjection("git-contributor", (ref, _api, controls) => {
      const params = ref.params ?? {};
      const query = new URLSearchParams({
        id: typeof params.id === "string" ? params.id.trim() : "",
        scope: typeof params.scope === "string" && params.scope ? params.scope : "default",
        commits_limit:
          (typeof params.commits_limit === "string" && params.commits_limit) ||
          (typeof params.commits_limit === "number" && Number.isFinite(params.commits_limit))
            ? String(params.commits_limit)
            : "10",
        include_identities:
          typeof params.include_identities === "string" && params.include_identities
            ? params.include_identities
            : "0",
        sync: typeof params.sync === "string" && params.sync ? params.sync : "0",
      });
      const route = `/api/git/contributor?${query.toString()}`;

      /** @type {AbortController | null} */
      let activeController = null;
      let runToken = 0;
      let disposed = false;

      /** @param {number} token */
      async function fetchDetail(token) {
        const controller = new AbortController();
        activeController = controller;
        try {
          const payload = await fetchWithDeadline(
            route,
            {
              method: "GET",
              headers: { Accept: "application/json" },
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", route, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return payload;
          }
          return payload;
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      const poller = createProjectionPoller({
        pollMs: gitPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const next = await fetchDetail(token);
          if (disposed || token !== runToken) {
            return true;
          }
          const indexing = isGitProgressIndexing(next);
          controls?.update(next, { freshness: indexing ? "refreshing" : "current" });
          return !indexing;
        },
        onTimeout() {
          controls?.fail?.(new Error("Contributor detail indexing timed out."), {
            freshness: "error",
          });
        },
        onError(error) {
          controls?.fail?.(error, { freshness: "error" });
        },
      });

      function cancelWork() {
        runToken += 1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
      }

      async function readOnce() {
        cancelWork();
        const token = runToken;
        const snapshot = await fetchDetail(token);
        if (!disposed && token === runToken && isGitProgressIndexing(snapshot)) {
          poller.schedule(token);
        }
        return snapshot;
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "revision",
        read: readOnce,
        refresh: readOnce,
        seedObjects(snapshot, api) {
          if (!snapshot || typeof snapshot !== "object") {
            return;
          }
          const rec = /** @type {Record<string, unknown>} */ (snapshot);
          if (rec.is_repo !== true) {
            return;
          }
          const generation =
            typeof rec.generation === "string" && rec.generation ? rec.generation : null;
          const contributor = rec.contributor;
          if (
            contributor &&
            typeof contributor === "object" &&
            /** @type {Record<string, unknown>} */ (contributor).type === "contributor"
          ) {
            try {
              api.put(/** @type {Parameters<typeof api.put>[0]} */ (contributor), {
                feed: "git-contributor",
                generation,
              });
            } catch {
              // Skip non-canonical entries.
            }
          }
          const commits = Array.isArray(rec.recent_commits) ? rec.recent_commits : [];
          for (const commit of commits) {
            if (commit && typeof commit === "object" && commit.type === "commit") {
              try {
                api.put(commit, { feed: "git-contributor", generation });
              } catch {
                // Skip non-canonical entries.
              }
            }
          }
        },
        onIdle: cancelWork,
        onResume(snapshot) {
          if (disposed) {
            return;
          }
          if (isGitProgressIndexing(snapshot)) {
            poller.schedule(runToken);
          }
        },
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate: cancelWork,
        dispose() {
          disposed = true;
          cancelWork();
        },
      };
      return source;
    });

    store.registerProjection("github-contributors", (ref, _api, controls) => {
      const params = ref.params ?? {};
      const targetLogin = typeof params.login === "string" ? params.login.trim() : "";
      const recentLimit =
        (typeof params.recent_limit === "string" && params.recent_limit.trim()) ||
        (typeof params.recent_limit === "number" && Number.isFinite(params.recent_limit))
          ? String(params.recent_limit).trim()
          : "";
      const getQuery = new URLSearchParams();
      if (targetLogin) {
        getQuery.set("login", targetLogin);
        if (recentLimit) {
          getQuery.set("recent_limit", recentLimit);
        }
      }
      const GET_ROUTE = getQuery.size
        ? `/api/plugin/github/contributors?${getQuery.toString()}`
        : "/api/plugin/github/contributors";
      const POST_ROUTE = "/api/plugin/github/contributors-refresh";

      /** @type {AbortController | null} */
      let activeController = null;
      /** @type {AbortController | null} */
      let activePostController = null;
      let runToken = 0;
      let reconnectedReadToken = -1;
      let disposed = false;
      // The refresh this source asks for, among its asks every one a view or a reader
      // sends through it (`postRefresh`): the server's one job answers them all.
      const standingAsk = createStandingAsk({ isOnline });
      /** @type {unknown} */
      let lastSnapshot = null;

      /** @param {unknown} snapshot @returns {boolean} */
      function hasCachedData(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return false;
        }
        const env = /** @type {Record<string, unknown>} */ (snapshot);
        return env.state === "current" || env.state === "stale";
      }

      /**
       * @param {unknown} snapshot
       * @returns {{sample_oids?: string[], logins?: string[], retry?: boolean, speculative?: boolean} | null}
       */
      function autoRefreshTargets(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return null;
        }
        const rec = /** @type {Record<string, unknown>} */ (snapshot);
        // A contributor's own page first asks as the reader who opened it, which the server
        // alone judges. What it asks again by itself is the reader's own too (`asSent`), so
        // it would pass the backoff that the failure before it left. It waits until the
        // envelope names no hold at all: whether one has lifted is the server's clock to
        // say, which a browser on another machine can be ahead of.
        const held = targetLogin
          ? refreshPaused(rec) || (standingAsk.asked() && holdNamed(rec) !== null)
          : autoRefreshHeld(rec, { nowMs: now() });
        if (rec.refreshing === true || held) {
          return null;
        }
        const profiles =
          rec.profiles && typeof rec.profiles === "object"
            ? /** @type {Record<string, unknown>} */ (rec.profiles)
            : {};
        if (targetLogin) {
          const lower = targetLogin.toLowerCase();
          /** @type {Record<string, unknown> | null} */
          let matched = null;
          for (const [key, val] of Object.entries(profiles)) {
            if (key.toLowerCase() === lower && val && typeof val === "object") {
              matched = /** @type {Record<string, unknown>} */ (val);
              break;
            }
          }
          if (!matched || matched.stale === true) {
            return { logins: [targetLogin] };
          }
          return null;
        }
        /** @type {string[]} */
        const staleLogins = [];
        for (const [key, val] of Object.entries(profiles)) {
          if (
            val &&
            typeof val === "object" &&
            /** @type {Record<string, unknown>} */ (val).stale === true
          ) {
            staleLogins.push(key);
            if (staleLogins.length >= CONTRIBUTORS_REFRESH_BATCH_CAP) {
              break;
            }
          }
        }
        return staleLogins.length > 0 ? { logins: staleLogins, speculative: true } : null;
      }

      /**
       * Normalize explicit or default `refresh(options)` payloads to the server's closed JSON schema.
       *
       * @param {unknown} options
       * @returns {{sample_oids?: string[], logins?: string[], retry?: boolean, speculative?: boolean} | null}
       */
      function normalizeRefreshBody(options) {
        const opts =
          options && typeof options === "object"
            ? /** @type {Record<string, unknown>} */ (options)
            : null;
        /** @type {string[]} */
        const oids = [];
        /** @type {Set<string>} */
        const seenOids = new Set();
        /** @type {string[]} */
        const logins = [];
        /** @type {Set<string>} */
        const seenLogins = new Set();

        /** @param {unknown} list */
        const addOids = (list) => {
          if (!Array.isArray(list)) {
            return;
          }
          for (const item of list) {
            if (typeof item !== "string") {
              continue;
            }
            const clean = item.trim().toLowerCase();
            if (FULL_OID_RE.test(clean) && !seenOids.has(clean)) {
              seenOids.add(clean);
              oids.push(clean);
              if (oids.length >= CONTRIBUTORS_REFRESH_BATCH_CAP) {
                break;
              }
            }
          }
        };

        /** @param {unknown} list */
        const addLogins = (list) => {
          if (!Array.isArray(list)) {
            return;
          }
          for (const item of list) {
            if (typeof item !== "string") {
              continue;
            }
            const clean = item.trim();
            const lower = clean.toLowerCase();
            if (clean && !seenLogins.has(lower)) {
              seenLogins.add(lower);
              logins.push(clean);
              if (logins.length >= CONTRIBUTORS_REFRESH_BATCH_CAP) {
                break;
              }
            }
          }
        };

        if (opts) {
          addOids(opts.sample_oids);
          addLogins(opts.logins);
          if (oids.length === 0 && logins.length === 0 && targetLogin) {
            addLogins([targetLogin]);
          }
          if (oids.length === 0 && logins.length === 0) {
            return null;
          }
          /** @type {{sample_oids?: string[], logins?: string[], retry?: boolean, speculative?: boolean}} */
          const body = {};
          if (oids.length > 0) {
            body.sample_oids = oids;
          }
          if (logins.length > 0) {
            body.logins = logins;
          }
          if (opts.retry === true) {
            body.retry = true;
          }
          if (opts.speculative === true) {
            body.speculative = true;
          }
          return body;
        }

        if (targetLogin) {
          return { logins: [targetLogin], retry: true };
        }
        if (lastSnapshot && typeof lastSnapshot === "object") {
          const rec = /** @type {Record<string, unknown>} */ (lastSnapshot);
          if (rec.profiles && typeof rec.profiles === "object") {
            addLogins(Object.keys(rec.profiles));
          }
          if (rec.attributions_by_oid && typeof rec.attributions_by_oid === "object") {
            addOids(Object.keys(rec.attributions_by_oid));
          }
        }
        if (oids.length === 0 && logins.length === 0) {
          return null;
        }
        /** @type {{sample_oids?: string[], logins?: string[], retry?: boolean}} */
        const body = { retry: true };
        if (oids.length > 0) {
          body.sample_oids = oids;
        }
        if (logins.length > 0) {
          body.logins = logins;
        }
        return body;
      }

      /** @param {number} token */
      async function fetchStatus(token) {
        const controller = new AbortController();
        activeController = controller;
        try {
          const payload = await githubRequest(
            GET_ROUTE,
            {
              method: "GET",
              headers: { Accept: "application/json" },
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", GET_ROUTE, response.status, code);
              }
              return response.json();
            },
          );
          if (!disposed && token === runToken) {
            standingAsk.seen(payload);
          }
          return payload;
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      /**
       * The body as this handle sends it. A contributor's own page asks for that
       * contributor because a reader opened it, and says so with `selected`: the server
       * never reads that off the shape of a body, since a view's automatic batch can
       * name one login and no commit too.
       *
       * @param {{sample_oids?: string[], logins?: string[], retry?: boolean, speculative?: boolean}} body
       * @returns {{sample_oids?: string[], logins?: string[], retry?: boolean, speculative?: boolean, selected?: boolean}}
       */
      function asSent(body) {
        const own =
          targetLogin !== "" &&
          body.speculative !== true &&
          !body.sample_oids?.length &&
          body.logins?.length === 1 &&
          body.logins[0].toLowerCase() === targetLogin.toLowerCase();
        return own ? { ...body, selected: true } : body;
      }

      /**
       * @param {number} token
       * @param {{sample_oids?: string[], logins?: string[], retry?: boolean, speculative?: boolean}} body
       */
      async function postRefresh(token, body) {
        const controller = new AbortController();
        activePostController = controller;
        const asked = standingAsk.begin(lastSnapshot, body.speculative === true);
        try {
          const payload = await githubRequest(
            POST_ROUTE,
            {
              method: "POST",
              headers: {
                Accept: "application/json",
                "content-type": "application/json",
              },
              cache: "no-store",
              body: JSON.stringify(asSent(body)),
              signal: controller.signal,
            },
            async (response) => {
              if (response.status === 409) {
                const servedPin = response.headers?.get?.("x-metabrowser-pin-changed") ?? null;
                if (servedPin !== null) {
                  throw makeHttpError("POST", POST_ROUTE, 409, "pin_changed");
                }
                return null;
              }
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("POST", POST_ROUTE, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return null;
          }
          if (controller.signal.aborted) {
            throw signalAbortError(controller.signal);
          }
          const answer =
            payload && typeof payload === "object"
              ? /** @type {{refresh?: string, contributors?: unknown}} */ (payload)
              : null;
          asked.answer(answer?.contributors);
          return answer;
        } catch (error) {
          if (!controller.signal.aborted) {
            asked.failed(isTransportError(error));
          }
          throw error;
        } finally {
          if (activePostController === controller) {
            activePostController = null;
          }
        }
      }

      const poller = createProjectionPoller({
        pollMs: metadataPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const next = await fetchStatus(token);
          if (disposed || token !== runToken) {
            return true;
          }
          lastSnapshot = next;
          const refreshing =
            next &&
            typeof next === "object" &&
            /** @type {Record<string, unknown>} */ (next).refreshing === true;
          controls?.update(next, { freshness: refreshing ? "refreshing" : "current" });
          return !refreshing;
        },
        onTimeout() {
          controls?.fail?.(new Error("GitHub contributor refresh timed out."), {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        },
        onError(error) {
          controls?.fail?.(error, {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        },
      });

      function cancelWork() {
        runToken += 1;
        reconnectedReadToken = -1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
        if (activePostController !== null) {
          activePostController.abort();
          activePostController = null;
        }
        // An ask this aborted before its answer was never judged.
        standingAsk.abandon();
      }

      /**
       * @param {number} token
       * @param {{sample_oids?: string[], logins?: string[], retry?: boolean, speculative?: boolean}} body
       */
      async function startBackgroundRefresh(token, body) {
        try {
          const started = await postRefresh(token, body);
          if (disposed || token !== runToken || !started?.contributors) {
            return;
          }
          const env = /** @type {Record<string, unknown>} */ (started.contributors);
          const refreshing = env.refreshing === true;
          if (targetLogin) {
            if (refreshing) {
              if (lastSnapshot && typeof lastSnapshot === "object") {
                const marked = {
                  .../** @type {Record<string, unknown>} */ (lastSnapshot),
                  refreshing: true,
                  hold: null,
                };
                lastSnapshot = marked;
                controls?.update(marked, { freshness: "refreshing" });
              }
              poller.schedule(token);
            } else {
              const targeted = await fetchStatus(token);
              if (!disposed && token === runToken) {
                lastSnapshot = targeted;
                controls?.update(targeted, { freshness: "current" });
              }
            }
            return;
          }
          lastSnapshot = env;
          controls?.update(env, { freshness: refreshing ? "refreshing" : "current" });
          if (refreshing) {
            poller.schedule(token);
          }
        } catch (error) {
          if (disposed || token !== runToken || isAbortErr(error)) {
            return;
          }
          controls?.fail?.(error, {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        }
      }

      /**
       * Follow the job *env* says is running until an envelope says it has ended, and
       * return that envelope; or the newest one read when this run is over first. A job
       * still running after the last poll is a failure.
       *
       * @param {number} token
       * @param {Record<string, unknown>} env
       * @returns {Promise<Record<string, unknown>>}
       */
      async function pollUntilSettled(token, env) {
        if (!targetLogin) {
          lastSnapshot = env;
          controls?.update(env, { freshness: "refreshing" });
        } else if (lastSnapshot && typeof lastSnapshot === "object") {
          const marked = {
            .../** @type {Record<string, unknown>} */ (lastSnapshot),
            refreshing: true,
            hold: null,
          };
          lastSnapshot = marked;
          controls?.update(marked, { freshness: "refreshing" });
        }
        return poller.withWaitLoop(token, async () => {
          let latest = env;
          while (await poller.waitStep(token)) {
            const next = await fetchStatus(token);
            if (disposed || token !== runToken) {
              return latest;
            }
            latest = /** @type {Record<string, unknown>} */ (next);
            lastSnapshot = latest;
            if (latest.refreshing !== true) {
              return latest;
            }
            controls?.update(latest, { freshness: "refreshing" });
          }
          if (!disposed && token === runToken && latest.refreshing === true) {
            throw new Error("GitHub contributor refresh timed out.");
          }
          return latest;
        });
      }

      /**
       * What *snapshot* calls for: its running job is followed to its end, or the ask it
       * warrants is sent if one is due. A read, a surface's return, and a reconnect all
       * end here.
       *
       * @param {unknown} snapshot
       */
      function follow(snapshot) {
        const token = runToken;
        if (isRefreshing(snapshot)) {
          poller.schedule(token);
          return;
        }
        const targets = autoRefreshTargets(snapshot);
        if (targets && standingAsk.due(snapshot, targets.speculative === true)) {
          trackWork(controls, startBackgroundRefresh(token, targets));
        }
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "repository",
        // A held snapshot is read again when its hold lifts, and when a surface takes it.
        revalidateAt: holdLiftsAt,
        async read() {
          cancelWork();
          const token = runToken;
          let snapshot = await fetchStatus(token);
          if (disposed || token !== runToken) {
            return snapshot;
          }
          if (reconnectedReadToken === token) {
            reconnectedReadToken = -1;
            snapshot = clearNetworkErrorBackoffHold(snapshot);
          }
          lastSnapshot = snapshot;
          follow(snapshot);
          return snapshot;
        },
        async refresh(options) {
          cancelWork();
          const token = runToken;
          const body = normalizeRefreshBody(options);
          if (!body) {
            const latest = await fetchStatus(token);
            if (!disposed && token === runToken) {
              lastSnapshot = latest;
            }
            return latest;
          }
          // An ask that joins a job already running is dropped: that job reads only what
          // its own ask named (`start_refresh` in builtin_plugins/github/contributors.py).
          // So once the job it joined has ended this ask is sent again, for the server to
          // judge on its own. A contributor's own lookup joins only a job for that same
          // contributor, which reads what it asked for. An ask is sent again only when a
          // poll has shown the job it joined ended, so each send follows a wait and spends
          // one of the run's polls: a server that is always busy ends the wait as a job
          // that never ends does (`pollUntilSettled`).
          const joinsOnlyItsOwn = asSent(body).selected === true;
          for (;;) {
            const started = await postRefresh(token, body);
            if (disposed || token !== runToken) {
              return started?.contributors ?? lastSnapshot;
            }
            if (!started?.contributors) {
              const fallback = await fetchStatus(token);
              if (!disposed && token === runToken) {
                lastSnapshot = fallback;
              }
              return fallback;
            }
            const env = /** @type {Record<string, unknown>} */ (started.contributors);
            // Poll until settled so explicit callers awaiting refresh(options) see updated data.
            const settled = env.refreshing === true ? await pollUntilSettled(token, env) : null;
            if (disposed || token !== runToken) {
              return settled ?? env;
            }
            if (settled !== null && started.refresh === "joined" && !joinsOnlyItsOwn) {
              continue;
            }
            if (settled !== null) {
              return settled;
            }
            if (targetLogin) {
              const targeted = await fetchStatus(token);
              if (!disposed && token === runToken) {
                lastSnapshot = targeted;
              }
              return targeted;
            }
            lastSnapshot = env;
            return env;
          }
        },
        seedObjects(snapshot, api) {
          if (!snapshot || typeof snapshot !== "object") {
            return;
          }
          const env = /** @type {Record<string, unknown>} */ (snapshot);
          const revision = typeof env.revision === "string" && env.revision ? env.revision : null;
          const profiles =
            env.profiles && typeof env.profiles === "object"
              ? /** @type {Record<string, unknown>} */ (env.profiles)
              : null;
          if (!profiles) {
            return;
          }
          for (const raw of Object.values(profiles)) {
            if (!raw || typeof raw !== "object") {
              continue;
            }
            const profile = /** @type {Record<string, unknown>} */ (raw);
            const login = typeof profile.login === "string" ? profile.login.trim() : "";
            if (!login) {
              continue;
            }
            const displayName =
              typeof profile.name === "string" && profile.name.trim() ? profile.name.trim() : login;
            try {
              api.put(
                {
                  type: "contributor",
                  id: `gh:${login}`,
                  href: `/view/#contributor=${encodeURIComponent(`gh:${login}`)}`,
                  title: displayName,
                  updated_at: typeof profile.fetched_at === "string" ? profile.fetched_at : null,
                  actor: {
                    name: displayName,
                    login,
                    avatar_url: typeof profile.avatar_url === "string" ? profile.avatar_url : null,
                    is_bot: profile.is_bot === true,
                    contributor_id: `gh:${login}`,
                  },
                },
                {
                  feed: "github-contributors",
                  generation: revision,
                  facets: { profile },
                  facetRevisions: { profile: revision },
                },
              );
            } catch {
              // Skip non-canonical entries.
            }
          }
        },
        onIdle() {
          cancelWork();
          standingAsk.released();
        },
        onResume(snapshot) {
          if (disposed) {
            return;
          }
          lastSnapshot = snapshot;
          follow(snapshot);
        },
        onConnectivityChange: createGitHubConnectivityHandler({
          isDisposed: () => disposed,
          isBusy: () =>
            activeController !== null || activePostController !== null || poller.isPending(),
          isPollerPending: () => poller.isPending(),
          hasActivePost: () => activePostController !== null,
          abortActivePost: () => {
            const controller = activePostController;
            activePostController = null;
            controller?.abort();
          },
          standingAsk,
          clearSnapshotBackoff: () => {
            lastSnapshot = clearNetworkErrorBackoffHold(lastSnapshot);
          },
          getSnapshot: () => lastSnapshot,
          followSnapshot: (snapshot) => follow(snapshot),
          recoverInitial: () => recoverInitialRead(source, controls, () => disposed),
          markReconnectedDuringRead: () => {
            reconnectedReadToken = runToken;
          },
        }),
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate() {
          standingAsk.forget();
          lastSnapshot = null;
          cancelWork();
        },
        dispose() {
          disposed = true;
          cancelWork();
        },
      };
      return source;
    });

    const UPDATES_CORE_SOURCE_IDS = new Set(["commits", "refs"]);
    const ACTIVITY_BRANCHES_CAP = 20;
    // Matches `_MAX_BRANCH_LEN` in `src/metabrowser/builtin_plugins/github/activity.py`.
    const ACTIVITY_BRANCH_NAME_MAX_CHARS = 256;

    /** @param {unknown} snapshot @returns {boolean} */
    function hasCorePendingUpdateSource(snapshot) {
      if (!snapshot || typeof snapshot !== "object") {
        return false;
      }
      const rec = /** @type {Record<string, unknown>} */ (snapshot);
      if (rec.is_repo !== true || !Array.isArray(rec.sources)) {
        return false;
      }
      return rec.sources.some((entry) => {
        if (!entry || typeof entry !== "object") {
          return false;
        }
        const src = /** @type {Record<string, unknown>} */ (entry);
        return (
          typeof src.id === "string" &&
          UPDATES_CORE_SOURCE_IDS.has(src.id) &&
          src.state === "pending"
        );
      });
    }

    store.registerProjection("updates", (ref, _api, controls) => {
      const params = ref.params ?? {};
      const baseQuery = new URLSearchParams({
        window: typeof params.window === "string" && params.window ? params.window : "30d",
        scope: typeof params.scope === "string" && params.scope ? params.scope : "default",
      });
      const optionalKeys = [
        "kinds",
        "actor",
        "sources",
        "bucket_start",
        "bucket_end",
        "limit",
        "sync",
        "grouped",
        "now",
      ];
      for (const key of optionalKeys) {
        const val = params[key];
        if (typeof val === "boolean") {
          baseQuery.set(key, val ? "1" : "0");
        } else if (
          (typeof val === "string" && val.trim()) ||
          (typeof val === "number" && Number.isFinite(val))
        ) {
          baseQuery.set(key, String(val).trim());
        }
      }
      if (!baseQuery.has("kinds") && typeof params.kind === "string" && params.kind.trim()) {
        baseQuery.set("kinds", params.kind.trim());
      }
      if (!baseQuery.has("now")) {
        const rawAnchored = params.anchored_now;
        if (
          (typeof rawAnchored === "string" && rawAnchored.trim()) ||
          (typeof rawAnchored === "number" && Number.isFinite(rawAnchored))
        ) {
          baseQuery.set("now", String(rawAnchored).trim());
        }
      }

      /** @param {unknown} snapshot @returns {number | null} */
      function extractAnchoredNow(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return null;
        }
        const raw = /** @type {Record<string, unknown>} */ (snapshot).anchored_now;
        if (typeof raw === "number" && Number.isFinite(raw) && raw >= 0) {
          return Math.trunc(raw);
        }
        return null;
      }

      /** @type {AbortController | null} */
      let activeController = null;
      let runToken = 0;
      let disposed = false;
      /** @type {Record<string, unknown> | null} */
      let lastSnapshot = null;
      /** @type {number | null} */
      let anchoredNow = null;

      /** @param {string | null} [after] @param {number | null} [pinnedNow] */
      function routeFor(after = null, pinnedNow = anchoredNow) {
        if (!after) {
          return `/api/updates?${baseQuery.toString()}`;
        }
        const paged = new URLSearchParams(baseQuery);
        paged.set("after", after);
        if (!paged.has("now") && pinnedNow !== null) {
          paged.set("now", String(pinnedNow));
        }
        return `/api/updates?${paged.toString()}`;
      }

      /** @param {number} token @param {string | null} [after] @param {number | null} [pinnedNow] */
      async function fetchPage(token, after = null, pinnedNow = anchoredNow) {
        const route = routeFor(after, pinnedNow);
        const controller = new AbortController();
        activeController = controller;
        try {
          const payload = await fetchWithDeadline(
            route,
            {
              method: "GET",
              headers: { Accept: "application/json" },
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", route, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return payload;
          }
          return payload;
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      const poller = createProjectionPoller({
        pollMs: gitPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const next = await fetchPage(token, null, null);
          if (disposed || token !== runToken) {
            return true;
          }
          if (next && typeof next === "object") {
            const nextRec = /** @type {Record<string, unknown>} */ (next);
            lastSnapshot = nextRec;
            anchoredNow = extractAnchoredNow(nextRec);
          }
          const pending = hasCorePendingUpdateSource(next);
          controls?.update(next, { freshness: pending ? "refreshing" : "current" });
          return !pending;
        },
        onTimeout() {
          controls?.fail?.(new Error("Activity feed loading timed out."), {
            freshness: "error",
          });
        },
        onError(error) {
          controls?.fail?.(error, { freshness: "error" });
        },
      });

      function cancelWork() {
        runToken += 1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
      }

      async function readOnce() {
        cancelWork();
        anchoredNow = null;
        const token = runToken;
        const snapshot = await fetchPage(token, null, null);
        if (!disposed && token === runToken) {
          if (snapshot && typeof snapshot === "object") {
            const snapRec = /** @type {Record<string, unknown>} */ (snapshot);
            lastSnapshot = snapRec;
            anchoredNow = extractAnchoredNow(snapRec);
          }
          if (hasCorePendingUpdateSource(snapshot)) {
            poller.schedule(token);
          }
        }
        return snapshot;
      }

      /** @param {unknown} [options] */
      async function refreshOrPage(options) {
        const opts =
          options && typeof options === "object"
            ? /** @type {{after?: unknown, more?: unknown, preserveOnStale?: unknown, anchored_now?: unknown}} */ (
                options
              )
            : null;
        const explicitAfter =
          typeof opts?.after === "string" && opts.after.trim() ? opts.after.trim() : null;
        const cursor =
          explicitAfter ??
          (opts?.more === true && typeof lastSnapshot?.next_after === "string"
            ? lastSnapshot.next_after
            : null);
        if (!cursor) {
          return readOnce();
        }
        const explicitAnchored =
          typeof opts?.anchored_now === "number" &&
          Number.isFinite(opts.anchored_now) &&
          opts.anchored_now >= 0
            ? Math.trunc(opts.anchored_now)
            : null;
        const pinnedNow = explicitAnchored ?? anchoredNow ?? extractAnchoredNow(lastSnapshot);
        const preserveOnStale = opts?.preserveOnStale === true;
        cancelWork();
        const token = runToken;
        try {
          const nextPage = await fetchPage(token, cursor, pinnedNow);
          if (disposed || token !== runToken) {
            return lastSnapshot ?? nextPage;
          }
          if (!nextPage || typeof nextPage !== "object") {
            return lastSnapshot ?? nextPage;
          }
          const pageRec = /** @type {Record<string, unknown>} */ (nextPage);
          const prevRows = Array.isArray(lastSnapshot?.rows) ? lastSnapshot.rows : [];
          const addedRows = Array.isArray(pageRec.rows) ? pageRec.rows : [];
          /** @type {Set<string>} */
          const seenKeys = new Set();
          /** @type {unknown[]} */
          const combined = [];
          for (const row of [...prevRows, ...addedRows]) {
            if (row && typeof row === "object") {
              const rec = /** @type {Record<string, unknown>} */ (row);
              const rowKey =
                typeof rec.type === "string" && typeof rec.id === "string"
                  ? `${rec.type}\0${rec.id}`
                  : "";
              if (rowKey) {
                if (seenKeys.has(rowKey)) {
                  continue;
                }
                seenKeys.add(rowKey);
              }
            }
            combined.push(row);
          }
          const sameGeneration =
            typeof lastSnapshot?.generation === "string" &&
            lastSnapshot.generation.length > 0 &&
            lastSnapshot.generation === pageRec.generation;
          const keptAnchoredNow =
            pinnedNow ?? extractAnchoredNow(pageRec) ?? extractAnchoredNow(lastSnapshot);
          if (keptAnchoredNow !== null) {
            anchoredNow = keptAnchoredNow;
          }
          /** @type {Record<string, unknown>} */
          const merged = {
            ...(lastSnapshot ?? {}),
            ...pageRec,
            rows: combined,
            stale_update_available: false,
          };
          if (keptAnchoredNow !== null) {
            merged.anchored_now = keptAnchoredNow;
          }
          if (sameGeneration && lastSnapshot) {
            if (lastSnapshot.counts_by_kind && typeof lastSnapshot.counts_by_kind === "object") {
              merged.counts_by_kind = lastSnapshot.counts_by_kind;
            }
            if (
              lastSnapshot.raw_counts_by_kind &&
              typeof lastSnapshot.raw_counts_by_kind === "object"
            ) {
              merged.raw_counts_by_kind = lastSnapshot.raw_counts_by_kind;
            }
          }
          lastSnapshot = merged;
          return merged;
        } catch (error) {
          const errCode =
            error && typeof error === "object" && "code" in error
              ? /** @type {{code?: unknown}} */ (error).code
              : null;
          if (errCode === "updates_stale") {
            if (preserveOnStale && lastSnapshot !== null) {
              // Surface non-disruptive stale-update indication instead of wiping loaded pages
              // and yanking scroll depth back to row 1 while the reader is scrolled down.
              lastSnapshot = {
                ...lastSnapshot,
                stale_update_available: true,
              };
              return lastSnapshot;
            }
            // Near the top (or default caller): restart cleanly from page 1.
            return readOnce();
          }
          throw error;
        }
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "revision",
        read: readOnce,
        refresh: refreshOrPage,
        seedObjects(snapshot, api) {
          if (!snapshot || typeof snapshot !== "object") {
            return;
          }
          const rec = /** @type {Record<string, unknown>} */ (snapshot);
          if (rec.is_repo !== true) {
            return;
          }
          const generation =
            typeof rec.generation === "string" && rec.generation ? rec.generation : null;
          const rows = Array.isArray(rec.rows) ? rec.rows : [];
          for (const item of rows) {
            if (
              item &&
              typeof item === "object" &&
              (item.type === "event" || item.type === "update")
            ) {
              try {
                api.put(item, { feed: "updates", generation });
              } catch {
                // Skip non-canonical entries without disrupting projection delivery.
              }
            }
          }
        },
        onIdle: cancelWork,
        onResume(snapshot) {
          if (disposed) {
            return;
          }
          if (snapshot && typeof snapshot === "object") {
            const snapRec = /** @type {Record<string, unknown>} */ (snapshot);
            lastSnapshot = snapRec;
            anchoredNow = extractAnchoredNow(snapRec);
          }
          if (hasCorePendingUpdateSource(snapshot)) {
            poller.schedule(runToken);
          }
        },
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate() {
          lastSnapshot = null;
          anchoredNow = null;
          cancelWork();
        },
        dispose() {
          disposed = true;
          lastSnapshot = null;
          anchoredNow = null;
          cancelWork();
        },
      };
      return source;
    });

    store.registerProjection("github-activity", (ref, _api, controls) => {
      const params = ref.params ?? {};
      const windowParam =
        typeof params.window === "string" && params.window.trim() ? params.window.trim() : "30d";
      const nowParam =
        (typeof params.now === "string" && params.now.trim()) ||
        (typeof params.now === "number" && Number.isFinite(params.now))
          ? String(params.now).trim()
          : "";
      /** @type {string[]} */
      const branchesList = [];
      /** @type {Set<string>} */
      const seenBranches = new Set();
      const rawBranches = params.branch;
      const branchCandidates = Array.isArray(rawBranches)
        ? rawBranches
        : typeof rawBranches === "string"
          ? [rawBranches]
          : [];
      for (const candidate of branchCandidates) {
        if (typeof candidate !== "string") {
          continue;
        }
        const clean = candidate.trim();
        if (
          !clean ||
          clean.length > ACTIVITY_BRANCH_NAME_MAX_CHARS ||
          /\p{Cc}/u.test(clean) ||
          seenBranches.has(clean)
        ) {
          continue;
        }
        seenBranches.add(clean);
        branchesList.push(clean);
        if (branchesList.length >= ACTIVITY_BRANCHES_CAP) {
          break;
        }
      }

      const getQuery = new URLSearchParams({ window: windowParam });
      for (const branchName of branchesList) {
        getQuery.append("branch", branchName);
      }
      if (nowParam) {
        getQuery.set("now", nowParam);
      }
      const GET_ROUTE = `/api/plugin/github/activity?${getQuery.toString()}`;
      const POST_ROUTE = "/api/plugin/github/activity-refresh";
      const hasCustomQuery = windowParam !== "30d" || branchesList.length > 0 || Boolean(nowParam);

      /** @type {AbortController | null} */
      let activeController = null;
      /** @type {AbortController | null} */
      let activePostController = null;
      let runToken = 0;
      let reconnectedReadToken = -1;
      let disposed = false;
      // The refresh this source asks for, a reader's Retry among its asks (`postRefresh`).
      const standingAsk = createStandingAsk({ isOnline });
      /** @type {unknown} */
      let lastSnapshot = null;
      /** @type {string | null} */
      let lastEtag = null;

      /** @param {unknown} snapshot @returns {boolean} */
      function hasCachedData(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return false;
        }
        const env = /** @type {Record<string, unknown>} */ (snapshot);
        return env.state === "current" || env.state === "stale";
      }

      /** @param {unknown} snapshot @returns {boolean} */
      function shouldAutoRefresh(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return false;
        }
        const rec = /** @type {Record<string, unknown>} */ (snapshot);
        const state = typeof rec.state === "string" ? rec.state : "";
        if (state !== "absent" && state !== "stale") {
          return false;
        }
        if (rec.refreshing === true || autoRefreshHeld(rec, { nowMs: now() })) {
          return false;
        }
        return true;
      }

      /**
       * @param {number} token
       * @param {{conditional?: boolean}} [options]
       * @returns {Promise<{notModified: boolean, snapshot: unknown}>}
       */
      async function fetchStatus(token, options = {}) {
        const controller = new AbortController();
        activeController = controller;
        /** @type {Record<string, string>} */
        const headers = { Accept: "application/json" };
        if (options.conditional === true && lastEtag !== null && lastSnapshot !== null) {
          headers["If-None-Match"] = lastEtag;
        }
        try {
          const answer = await githubRequest(
            GET_ROUTE,
            {
              method: "GET",
              headers,
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              const etag = readResponseEtag(response);
              if (response.status === 304) {
                return { notModified: true, etag, payload: undefined };
              }
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", GET_ROUTE, response.status, code);
              }
              return { notModified: false, etag, payload: await response.json() };
            },
          );
          const own = !disposed && token === runToken;
          if (answer.notModified) {
            if (own && answer.etag !== null) {
              lastEtag = answer.etag;
            }
            return { notModified: true, snapshot: lastSnapshot };
          }
          if (own) {
            lastEtag = answer.etag;
            standingAsk.seen(answer.payload);
          }
          return { notModified: false, snapshot: answer.payload };
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      /**
       * @param {number} token
       * @param {{retry?: boolean, speculative?: boolean}} body
       */
      async function postRefresh(token, body) {
        const controller = new AbortController();
        activePostController = controller;
        const asked = standingAsk.begin(lastSnapshot, body.speculative === true);
        try {
          const payload = await githubRequest(
            POST_ROUTE,
            {
              method: "POST",
              headers: {
                Accept: "application/json",
                "content-type": "application/json",
              },
              cache: "no-store",
              body: JSON.stringify(body),
              signal: controller.signal,
            },
            async (response) => {
              if (response.status === 409) {
                const servedPin = response.headers?.get?.("x-metabrowser-pin-changed") ?? null;
                if (servedPin !== null) {
                  throw makeHttpError("POST", POST_ROUTE, 409, "pin_changed");
                }
                return null;
              }
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("POST", POST_ROUTE, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return null;
          }
          if (controller.signal.aborted) {
            throw signalAbortError(controller.signal);
          }
          const answer =
            payload && typeof payload === "object"
              ? /** @type {{refresh?: string, activity?: unknown}} */ (payload)
              : null;
          asked.answer(answer?.activity);
          return answer;
        } catch (error) {
          if (!controller.signal.aborted) {
            asked.failed(isTransportError(error));
          }
          throw error;
        } finally {
          if (activePostController === controller) {
            activePostController = null;
          }
        }
      }

      const poller = createProjectionPoller({
        pollMs: metadataPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const fetched = await fetchStatus(token, { conditional: true });
          if (disposed || token !== runToken) {
            return true;
          }
          if (fetched.notModified) {
            const stillRefreshing =
              lastSnapshot &&
              typeof lastSnapshot === "object" &&
              /** @type {Record<string, unknown>} */ (lastSnapshot).refreshing === true;
            return !stillRefreshing;
          }
          const next = fetched.snapshot;
          lastSnapshot = next;
          const refreshing =
            next &&
            typeof next === "object" &&
            /** @type {Record<string, unknown>} */ (next).refreshing === true;
          controls?.update(next, { freshness: refreshing ? "refreshing" : "current" });
          return !refreshing;
        },
        onTimeout() {
          controls?.fail?.(new Error("GitHub activity refresh timed out."), {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        },
        onError(error) {
          controls?.fail?.(error, {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        },
      });

      function cancelWork() {
        runToken += 1;
        reconnectedReadToken = -1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
        if (activePostController !== null) {
          activePostController.abort();
          activePostController = null;
        }
        // An ask this aborted before its answer was never judged.
        standingAsk.abandon();
      }

      /**
       * @param {number} token
       * @param {{retry?: boolean, speculative?: boolean}} [body]
       */
      async function startBackgroundRefresh(token, body = {}) {
        try {
          const started = await postRefresh(token, body);
          if (disposed || token !== runToken || !started?.activity) {
            return;
          }
          const env = /** @type {Record<string, unknown>} */ (started.activity);
          const refreshing = env.refreshing === true;
          if (refreshing) {
            // POST flipped `refreshing` to true without returning the GET response ETag; clear
            // `lastEtag` so poll 1 captures the refreshing-state ETag and subsequent polls hit 304.
            lastEtag = null;
          }
          if (hasCustomQuery) {
            if (refreshing) {
              if (lastSnapshot && typeof lastSnapshot === "object") {
                const marked = {
                  .../** @type {Record<string, unknown>} */ (lastSnapshot),
                  refreshing: true,
                  hold: null,
                };
                lastSnapshot = marked;
                controls?.update(marked, { freshness: "refreshing" });
              }
              poller.schedule(token);
            } else {
              const exact = (await fetchStatus(token)).snapshot;
              if (!disposed && token === runToken) {
                lastSnapshot = exact;
                controls?.update(exact, { freshness: "current" });
              }
            }
            return;
          }
          lastSnapshot = env;
          controls?.update(env, { freshness: refreshing ? "refreshing" : "current" });
          if (refreshing) {
            poller.schedule(token);
          }
        } catch (error) {
          if (disposed || token !== runToken || isAbortErr(error)) {
            return;
          }
          controls?.fail?.(error, {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        }
      }

      /**
       * What *snapshot* calls for: its running job is followed to its end, or the ask it
       * warrants is sent if one is due. A read, a surface's return, and a reconnect all
       * end here.
       *
       * @param {unknown} snapshot
       * @param {boolean} speculative whether every surface that wants it is a warm-up
       */
      function follow(snapshot, speculative) {
        const token = runToken;
        if (isRefreshing(snapshot)) {
          poller.schedule(token);
        } else if (standingAsk.due(snapshot, speculative) && shouldAutoRefresh(snapshot)) {
          trackWork(
            controls,
            startBackgroundRefresh(token, speculative ? { speculative: true } : {}),
          );
        }
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "repository",
        // A held snapshot is read again when its hold lifts, and when a surface takes it.
        revalidateAt: holdLiftsAt,
        async read() {
          cancelWork();
          const token = runToken;
          let snapshot = (await fetchStatus(token)).snapshot;
          if (disposed || token !== runToken) {
            return snapshot;
          }
          if (reconnectedReadToken === token) {
            reconnectedReadToken = -1;
            snapshot = clearNetworkErrorBackoffHold(snapshot);
          }
          lastSnapshot = snapshot;
          follow(snapshot, controls?.speculative?.() === true);
          return snapshot;
        },
        async refresh(options) {
          cancelWork();
          const token = runToken;
          const opts =
            options && typeof options === "object"
              ? /** @type {{retry?: unknown, speculative?: unknown}} */ (options)
              : null;
          /** @type {{retry?: boolean, speculative?: boolean}} */
          const body = {};
          if (opts) {
            if (opts.retry === true) {
              body.retry = true;
            }
            if (opts.speculative === true) {
              body.speculative = true;
            }
          } else {
            body.retry = true;
          }
          const started = await postRefresh(token, body);
          if (disposed || token !== runToken) {
            return started?.activity ?? lastSnapshot;
          }
          if (!started?.activity) {
            const fallback = (await fetchStatus(token)).snapshot;
            if (!disposed && token === runToken) {
              lastSnapshot = fallback;
            }
            return fallback;
          }
          const env = /** @type {Record<string, unknown>} */ (started.activity);
          if (env.refreshing !== true) {
            if (hasCustomQuery) {
              const exact = (await fetchStatus(token)).snapshot;
              if (!disposed && token === runToken) {
                lastSnapshot = exact;
              }
              return exact;
            }
            lastSnapshot = env;
            return env;
          }
          lastEtag = null;
          if (!hasCustomQuery) {
            lastSnapshot = env;
            controls?.update(env, { freshness: "refreshing" });
          } else if (lastSnapshot && typeof lastSnapshot === "object") {
            const marked = {
              .../** @type {Record<string, unknown>} */ (lastSnapshot),
              refreshing: true,
              hold: null,
            };
            lastSnapshot = marked;
            controls?.update(marked, { freshness: "refreshing" });
          }
          // Poll until settled so explicit callers awaiting refresh() see updated data.
          return poller.withWaitLoop(token, async () => {
            let latest = env;
            while (await poller.waitStep(token)) {
              const fetched = await fetchStatus(token, { conditional: true });
              if (disposed || token !== runToken) {
                return latest;
              }
              if (fetched.notModified) {
                continue;
              }
              latest = /** @type {Record<string, unknown>} */ (fetched.snapshot);
              lastSnapshot = latest;
              if (latest.refreshing !== true) {
                return latest;
              }
              controls?.update(latest, { freshness: "refreshing" });
            }
            if (!disposed && token === runToken && latest.refreshing === true) {
              throw new Error("GitHub activity refresh timed out.");
            }
            return latest;
          });
        },
        seedObjects(snapshot, api) {
          if (!snapshot || typeof snapshot !== "object") {
            return;
          }
          const env = /** @type {Record<string, unknown>} */ (snapshot);
          const revision = typeof env.revision === "string" && env.revision ? env.revision : null;
          const releases = Array.isArray(env.releases) ? env.releases : [];
          for (const rel of releases) {
            if (rel && typeof rel === "object" && rel.type === "release") {
              try {
                api.put(rel, { feed: "github-activity", generation: revision });
              } catch {
                // Skip non-canonical release records.
              }
            }
          }
        },
        onIdle() {
          cancelWork();
          standingAsk.released();
        },
        /**
         * @param {unknown} snapshot
         * @param {MetabrowserProjectionAcquireOptions} [acquireOptions]
         */
        onResume(snapshot, acquireOptions) {
          if (disposed) {
            return;
          }
          lastSnapshot = snapshot;
          follow(snapshot, acquireOptions?.speculative === true);
        },
        /**
         * @param {unknown} snapshot
         * @param {MetabrowserProjectionAcquireOptions} [acquireOptions]
         */
        onAcquire(snapshot, acquireOptions) {
          if (disposed || acquireOptions?.speculative === true || !standingAsk.warmed()) {
            return;
          }
          // Only a warm-up asked: the surface a reader looks at asks in its place.
          const currentSnap = snapshot ?? lastSnapshot;
          if (standingAsk.due(currentSnap) && shouldAutoRefresh(currentSnap)) {
            cancelWork();
            trackWork(controls, startBackgroundRefresh(runToken, {}));
          }
        },
        onConnectivityChange: createGitHubConnectivityHandler({
          isDisposed: () => disposed,
          isBusy: () =>
            activeController !== null || activePostController !== null || poller.isPending(),
          isPollerPending: () => poller.isPending(),
          hasActivePost: () => activePostController !== null,
          abortActivePost: () => {
            const controller = activePostController;
            activePostController = null;
            controller?.abort();
          },
          standingAsk,
          clearSnapshotBackoff: () => {
            lastSnapshot = clearNetworkErrorBackoffHold(lastSnapshot);
          },
          getSnapshot: () => lastSnapshot,
          followSnapshot: (snapshot) => follow(snapshot, controls?.speculative?.() === true),
          recoverInitial: () => recoverInitialRead(source, controls, () => disposed),
          markReconnectedDuringRead: () => {
            reconnectedReadToken = runToken;
          },
        }),
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate() {
          standingAsk.forget();
          lastSnapshot = null;
          lastEtag = null;
          cancelWork();
        },
        dispose() {
          disposed = true;
          lastEtag = null;
          cancelWork();
        },
      };
      return source;
    });

    store.registerProjection("github-releases", (ref, _api, controls) => {
      const params = ref.params ?? {};
      const rawLimit = params.limit;
      let limitParam = "";
      if (typeof rawLimit === "string" && /^\d+$/.test(rawLimit.trim())) {
        const parsed = Number.parseInt(rawLimit.trim(), 10);
        if (parsed >= 1 && parsed <= 100) {
          limitParam = String(parsed);
        }
      } else if (typeof rawLimit === "number" && Number.isInteger(rawLimit)) {
        if (rawLimit >= 1 && rawLimit <= 100) {
          limitParam = String(rawLimit);
        }
      }
      const GET_BASE = "/api/plugin/github/releases";
      const POST_ROUTE = "/api/plugin/github/releases-refresh";
      const hasCustomLimit = Boolean(limitParam);

      /** @param {string | null} [after] */
      function routeFor(after = null) {
        const query = new URLSearchParams();
        if (limitParam) {
          query.set("limit", limitParam);
        }
        if (after) {
          query.set("after", after);
        }
        const qs = query.toString();
        return qs ? `${GET_BASE}?${qs}` : GET_BASE;
      }

      /** @type {AbortController | null} */
      let activeController = null;
      /** @type {AbortController | null} */
      let activePostController = null;
      /** @type {AbortController | null} */
      let activePageController = null;
      let runToken = 0;
      let reconnectedReadToken = -1;
      let pageToken = 0;
      let disposed = false;
      // The refresh this source asks for, a reader's Retry among its asks (`postRefresh`).
      const standingAsk = createStandingAsk({ isOnline });
      /** @type {Record<string, unknown> | null} */
      let lastSnapshot = null;
      /** @type {string | null} */
      let lastEtag = null;

      /** @param {unknown} snapshot @returns {boolean} */
      function hasCachedData(snapshot) {
        if (!snapshot || typeof snapshot !== "object") {
          return false;
        }
        const env = /** @type {Record<string, unknown>} */ (snapshot);
        return env.state === "current" || env.state === "stale";
      }

      /**
       * Whether an initial read should kick off a background `POST /api/plugin/github/releases-refresh`.
       * When `repo_metadata` already holds the complete release list (`complete === true`), skip
       * unnecessary REST traffic until an explicit refresh is requested.
       *
       * @param {unknown} snapshot
       * @param {boolean} [speculative]
       * @returns {{retry?: boolean, speculative?: boolean} | null}
       */
      function autoRefreshBody(snapshot, speculative = false) {
        if (!snapshot || typeof snapshot !== "object") {
          return null;
        }
        const rec = /** @type {Record<string, unknown>} */ (snapshot);
        const state = typeof rec.state === "string" ? rec.state : "";
        if (state !== "absent" && state !== "stale") {
          return null;
        }
        if (rec.refreshing === true || autoRefreshHeld(rec, { nowMs: now() })) {
          return null;
        }
        if (rec.backing === "repo_metadata") {
          return rec.complete === true ? null : { speculative: true };
        }
        return speculative ? { speculative: true } : {};
      }

      /**
       * Preserve already-paginated rows and `next_after` when a page-1 refresh/poll envelope
       * describes the exact same `(generation, backing)` snapshot.
       *
       * @param {Record<string, unknown> | null} prev
       * @param {unknown} next
       * @returns {unknown}
       */
      function mergePreservingPaginated(prev, next) {
        if (!prev || !next || typeof next !== "object") {
          return next;
        }
        const nextRec = /** @type {Record<string, unknown>} */ (next);
        const sameGen =
          typeof prev.generation === "string" &&
          prev.generation.length > 0 &&
          prev.generation === nextRec.generation &&
          prev.backing === nextRec.backing;
        if (
          sameGen &&
          Array.isArray(prev.rows) &&
          Array.isArray(nextRec.rows) &&
          prev.rows.length > nextRec.rows.length
        ) {
          return {
            ...nextRec,
            rows: prev.rows,
            next_after: prev.next_after,
          };
        }
        return nextRec;
      }

      /**
       * @param {number} token
       * @param {string | null} [after]
       * @param {{conditional?: boolean}} [options]
       * @returns {Promise<{notModified: boolean, snapshot: unknown}>}
       */
      async function fetchPage(token, after = null, options = {}) {
        const route = routeFor(after);
        const controller = new AbortController();
        activeController = controller;
        /** @type {Record<string, string>} */
        const headers = { Accept: "application/json" };
        if (
          after === null &&
          options.conditional === true &&
          lastEtag !== null &&
          lastSnapshot !== null
        ) {
          headers["If-None-Match"] = lastEtag;
        }
        try {
          const answer = await githubRequest(
            route,
            {
              method: "GET",
              headers,
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              const etag = readResponseEtag(response);
              if (response.status === 304) {
                return { notModified: true, etag, payload: undefined };
              }
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", route, response.status, code);
              }
              return { notModified: false, etag, payload: await response.json() };
            },
          );
          const own = !disposed && token === runToken && after === null;
          if (answer.notModified) {
            if (own && answer.etag !== null) {
              lastEtag = answer.etag;
            }
            return { notModified: true, snapshot: lastSnapshot };
          }
          if (own) {
            lastEtag = answer.etag;
            standingAsk.seen(answer.payload);
          }
          return { notModified: false, snapshot: answer.payload };
        } finally {
          if (activeController === controller) {
            activeController = null;
          }
        }
      }

      /** @param {string} after */
      async function fetchCursorPage(after) {
        const route = routeFor(after);
        if (activePageController !== null) {
          activePageController.abort();
          activePageController = null;
        }
        const controller = new AbortController();
        activePageController = controller;
        try {
          return await githubRequest(
            route,
            {
              method: "GET",
              headers: { Accept: "application/json" },
              cache: "no-store",
              signal: controller.signal,
            },
            async (response) => {
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("GET", route, response.status, code);
              }
              return response.json();
            },
          );
        } finally {
          if (activePageController === controller) {
            activePageController = null;
          }
        }
      }

      /**
       * @param {number} token
       * @param {{retry?: boolean, speculative?: boolean}} body
       */
      async function postRefresh(token, body) {
        const controller = new AbortController();
        activePostController = controller;
        const asked = standingAsk.begin(lastSnapshot, body.speculative === true);
        try {
          const payload = await githubRequest(
            POST_ROUTE,
            {
              method: "POST",
              headers: {
                Accept: "application/json",
                "content-type": "application/json",
              },
              cache: "no-store",
              body: JSON.stringify(body),
              signal: controller.signal,
            },
            async (response) => {
              if (response.status === 409) {
                const servedPin = response.headers?.get?.("x-metabrowser-pin-changed") ?? null;
                if (servedPin !== null) {
                  throw makeHttpError("POST", POST_ROUTE, 409, "pin_changed");
                }
                return null;
              }
              if (!response.ok) {
                const code = await readResponseCode(response);
                throw makeHttpError("POST", POST_ROUTE, response.status, code);
              }
              return response.json();
            },
          );
          if (disposed || token !== runToken) {
            return null;
          }
          if (controller.signal.aborted) {
            throw signalAbortError(controller.signal);
          }
          const answer =
            payload && typeof payload === "object"
              ? /** @type {{refresh?: string, releases?: unknown}} */ (payload)
              : null;
          asked.answer(answer?.releases);
          return answer;
        } catch (error) {
          if (!controller.signal.aborted) {
            asked.failed(isTransportError(error));
          }
          throw error;
        } finally {
          if (activePostController === controller) {
            activePostController = null;
          }
        }
      }

      const poller = createProjectionPoller({
        pollMs: metadataPollMs,
        maxPolls,
        isDisposed: () => disposed,
        getToken: () => runToken,
        async onStep(token) {
          const fetched = await fetchPage(token, null, { conditional: true });
          if (disposed || token !== runToken) {
            return true;
          }
          if (fetched.notModified) {
            return lastSnapshot?.refreshing !== true;
          }
          const effectiveNext = mergePreservingPaginated(lastSnapshot, fetched.snapshot);
          if (effectiveNext && typeof effectiveNext === "object") {
            lastSnapshot = /** @type {Record<string, unknown>} */ (effectiveNext);
          }
          const refreshing =
            effectiveNext &&
            typeof effectiveNext === "object" &&
            /** @type {Record<string, unknown>} */ (effectiveNext).refreshing === true;
          controls?.update(effectiveNext, { freshness: refreshing ? "refreshing" : "current" });
          return !refreshing;
        },
        onTimeout() {
          controls?.fail?.(new Error("GitHub releases refresh timed out."), {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        },
        onError(error) {
          controls?.fail?.(error, {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        },
      });

      function cancelWork() {
        runToken += 1;
        reconnectedReadToken = -1;
        pageToken += 1;
        poller.cancel();
        if (activeController !== null) {
          activeController.abort();
          activeController = null;
        }
        if (activePostController !== null) {
          activePostController.abort();
          activePostController = null;
        }
        if (activePageController !== null) {
          activePageController.abort();
          activePageController = null;
        }
        // An ask this aborted before its answer was never judged.
        standingAsk.abandon();
      }

      /**
       * @param {number} token
       * @param {{retry?: boolean, speculative?: boolean}} body
       */
      async function startBackgroundRefresh(token, body) {
        try {
          const started = await postRefresh(token, body);
          if (disposed || token !== runToken) {
            return;
          }
          if (!started?.releases) {
            if (lastSnapshot?.refreshing === true) {
              poller.schedule(token);
            }
            return;
          }
          const env = /** @type {Record<string, unknown>} */ (started.releases);
          const refreshing = env.refreshing === true;
          if (refreshing) {
            lastEtag = null;
          }
          if (hasCustomLimit) {
            if (refreshing) {
              if (lastSnapshot && typeof lastSnapshot === "object") {
                const marked = { ...lastSnapshot, refreshing: true, hold: null };
                lastSnapshot = marked;
                controls?.update(marked, { freshness: "refreshing" });
              }
              poller.schedule(token);
            } else {
              const exact = (await fetchPage(token, null)).snapshot;
              if (!disposed && token === runToken) {
                const effectiveExact = mergePreservingPaginated(lastSnapshot, exact);
                if (effectiveExact && typeof effectiveExact === "object") {
                  lastSnapshot = /** @type {Record<string, unknown>} */ (effectiveExact);
                }
                controls?.update(effectiveExact, { freshness: "current" });
              }
            }
            return;
          }
          const effectiveEnv = /** @type {Record<string, unknown>} */ (
            mergePreservingPaginated(lastSnapshot, env)
          );
          lastSnapshot = effectiveEnv;
          controls?.update(effectiveEnv, { freshness: refreshing ? "refreshing" : "current" });
          if (refreshing) {
            poller.schedule(token);
          }
        } catch (error) {
          if (disposed || token !== runToken || isAbortErr(error)) {
            return;
          }
          controls?.fail?.(error, {
            freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
          });
        }
      }

      /**
       * What *snapshot* calls for: its running job is followed to its end, or the ask it
       * warrants is sent if one is due. A read, a surface's return, and a reconnect all
       * end here.
       *
       * @param {unknown} snapshot
       * @param {boolean} speculative whether every surface that wants it is a warm-up
       */
      function follow(snapshot, speculative) {
        const token = runToken;
        if (isRefreshing(snapshot)) {
          poller.schedule(token);
          return;
        }
        // Topping up the list the repository's metadata holds is a warm-up's ask whoever
        // wants it, so a surface a reader looks at does not send it twice.
        const body = autoRefreshBody(snapshot, speculative);
        if (body !== null && standingAsk.due(snapshot, body.speculative === true)) {
          trackWork(controls, startBackgroundRefresh(token, body));
        }
      }

      async function readOnce() {
        cancelWork();
        const token = runToken;
        let snapshot = (await fetchPage(token, null)).snapshot;
        if (disposed || token !== runToken) {
          return snapshot;
        }
        if (reconnectedReadToken === token) {
          reconnectedReadToken = -1;
          snapshot = clearNetworkErrorBackoffHold(snapshot);
        }
        if (snapshot && typeof snapshot === "object") {
          lastSnapshot = /** @type {Record<string, unknown>} */ (snapshot);
        }
        follow(snapshot, controls?.speculative?.() === true);
        return snapshot;
      }

      /** @type {ConnectivityProjectionSource} */
      const source = {
        scope: "repository",
        // A held snapshot is read again when its hold lifts, and when a surface takes it.
        revalidateAt: holdLiftsAt,
        read: readOnce,
        async refresh(options) {
          const opts =
            options && typeof options === "object"
              ? /** @type {{after?: unknown, more?: unknown, retry?: unknown, speculative?: unknown}} */ (
                  options
                )
              : null;
          const explicitAfter =
            typeof opts?.after === "string" && opts.after.trim() ? opts.after.trim() : null;
          const cursor =
            explicitAfter ??
            (opts?.more === true && typeof lastSnapshot?.next_after === "string"
              ? lastSnapshot.next_after
              : null);

          if (cursor) {
            const token = runToken;
            pageToken += 1;
            const pToken = pageToken;
            try {
              const nextPage = await fetchCursorPage(cursor);
              if (disposed || token !== runToken || pToken !== pageToken) {
                return lastSnapshot ?? nextPage;
              }
              if (!nextPage || typeof nextPage !== "object") {
                return lastSnapshot ?? nextPage;
              }
              const pageRec = /** @type {Record<string, unknown>} */ (nextPage);
              const prevGen =
                typeof lastSnapshot?.generation === "string" && lastSnapshot.generation
                  ? lastSnapshot.generation
                  : null;
              const pageGen =
                typeof pageRec.generation === "string" && pageRec.generation
                  ? pageRec.generation
                  : null;
              if (
                (prevGen !== null && pageGen !== null && prevGen !== pageGen) ||
                (lastSnapshot?.backing === "releases" && pageRec.backing !== "releases")
              ) {
                return lastSnapshot;
              }
              const prevRows = Array.isArray(lastSnapshot?.rows) ? lastSnapshot.rows : [];
              const addedRows = Array.isArray(pageRec.rows) ? pageRec.rows : [];
              /** @type {Set<string>} */
              const seenIds = new Set();
              /** @type {unknown[]} */
              const combined = [];
              for (const row of [...prevRows, ...addedRows]) {
                if (row && typeof row === "object") {
                  const rec = /** @type {Record<string, unknown>} */ (row);
                  const rowId = typeof rec.id === "string" ? rec.id : "";
                  if (rowId) {
                    if (seenIds.has(rowId)) {
                      continue;
                    }
                    seenIds.add(rowId);
                  }
                }
                combined.push(row);
              }
              /** @type {Record<string, unknown>} */
              const merged = {
                ...(lastSnapshot ?? {}),
                ...pageRec,
                rows: combined,
              };
              lastSnapshot = merged;
              if (
                merged.refreshing === true &&
                !poller.isPending() &&
                activePostController === null &&
                activeController === null
              ) {
                poller.schedule(token);
              }
              return merged;
            } catch (error) {
              const errCode =
                error && typeof error === "object" && "code" in error
                  ? /** @type {{code?: unknown}} */ (error).code
                  : null;
              if (errCode === "releases_stale") {
                // Releases generation moved while paginating: restart cleanly from page 1.
                return readOnce();
              }
              throw error;
            }
          }

          cancelWork();
          const token = runToken;
          const startPageToken = pageToken;
          /** @type {{retry?: boolean, speculative?: boolean}} */
          const body = {};
          if (opts) {
            if (opts.retry === true) {
              body.retry = true;
            }
            if (opts.speculative === true) {
              body.speculative = true;
            }
          } else {
            body.retry = true;
          }
          /**
           * Commit a terminal snapshot when cursor pagination (`pageToken !== startPageToken`)
           * superseded `runProjection`'s epoch while this explicit refresh remained authoritative.
           *
           * @param {unknown} snapshot
           * @returns {unknown}
           */
          const finalizeExplicit = (snapshot) => {
            const effective = mergePreservingPaginated(lastSnapshot, snapshot);
            if (!disposed && token === runToken) {
              if (effective && typeof effective === "object") {
                lastSnapshot = /** @type {Record<string, unknown>} */ (effective);
              }
              if (pageToken !== startPageToken) {
                const refreshing =
                  effective &&
                  typeof effective === "object" &&
                  /** @type {Record<string, unknown>} */ (effective).refreshing === true;
                controls?.update(effective, { freshness: refreshing ? "refreshing" : "current" });
              }
            }
            return effective;
          };
          try {
            const started = await postRefresh(token, body);
            if (disposed || token !== runToken) {
              return started?.releases ?? lastSnapshot;
            }
            if (!started?.releases) {
              const fallback = (await fetchPage(token, null)).snapshot;
              if (disposed || token !== runToken) {
                return fallback;
              }
              const effectiveFallback = finalizeExplicit(fallback);
              if (
                effectiveFallback &&
                typeof effectiveFallback === "object" &&
                /** @type {Record<string, unknown>} */ (effectiveFallback).refreshing === true
              ) {
                poller.schedule(token);
              }
              return effectiveFallback;
            }
            const env = /** @type {Record<string, unknown>} */ (started.releases);
            if (env.refreshing !== true) {
              if (hasCustomLimit) {
                const exact = (await fetchPage(token, null)).snapshot;
                if (disposed || token !== runToken) {
                  return exact;
                }
                return finalizeExplicit(exact);
              }
              return finalizeExplicit(env);
            }
            lastEtag = null;
            /** @type {Record<string, unknown>} */
            let latest = env;
            if (!hasCustomLimit) {
              const effectiveEnv = /** @type {Record<string, unknown>} */ (
                mergePreservingPaginated(lastSnapshot, env)
              );
              latest = effectiveEnv;
              lastSnapshot = effectiveEnv;
              controls?.update(effectiveEnv, { freshness: "refreshing" });
            } else if (lastSnapshot && typeof lastSnapshot === "object") {
              const marked = { ...lastSnapshot, refreshing: true, hold: null };
              latest = marked;
              lastSnapshot = marked;
              controls?.update(marked, { freshness: "refreshing" });
            }
            return await poller.withWaitLoop(token, async () => {
              while (await poller.waitStep(token)) {
                const fetched = await fetchPage(token, null, { conditional: true });
                if (disposed || token !== runToken) {
                  return latest;
                }
                if (fetched.notModified) {
                  continue;
                }
                latest = /** @type {Record<string, unknown>} */ (
                  mergePreservingPaginated(lastSnapshot, fetched.snapshot)
                );
                lastSnapshot = latest;
                if (latest.refreshing !== true) {
                  if (pageToken !== startPageToken) {
                    controls?.update(latest, { freshness: "current" });
                  }
                  return latest;
                }
                controls?.update(latest, { freshness: "refreshing" });
              }
              if (!disposed && token === runToken && latest.refreshing === true) {
                throw new Error("GitHub releases refresh timed out.");
              }
              if (!disposed && token === runToken && pageToken !== startPageToken) {
                controls?.update(latest, { freshness: "current" });
              }
              return latest;
            });
          } catch (error) {
            if (
              !disposed &&
              token === runToken &&
              pageToken !== startPageToken &&
              !isAbortErr(error)
            ) {
              controls?.fail?.(error, {
                freshness: hasCachedData(lastSnapshot) ? "stale" : "error",
              });
            }
            throw error;
          }
        },
        seedObjects(snapshot, api) {
          if (!snapshot || typeof snapshot !== "object") {
            return;
          }
          const env = /** @type {Record<string, unknown>} */ (snapshot);
          const revision = typeof env.revision === "string" && env.revision ? env.revision : null;
          const rows = Array.isArray(env.rows) ? env.rows : [];
          for (const rel of rows) {
            if (rel && typeof rel === "object" && rel.type === "release") {
              try {
                api.put(rel, { feed: "github-releases", generation: revision });
              } catch {
                // Skip non-canonical release records.
              }
            }
          }
        },
        onIdle() {
          cancelWork();
          standingAsk.released();
        },
        /**
         * @param {unknown} snapshot
         * @param {MetabrowserProjectionAcquireOptions} [acquireOptions]
         */
        onResume(snapshot, acquireOptions) {
          if (disposed) {
            return;
          }
          if (snapshot && typeof snapshot === "object") {
            lastSnapshot = /** @type {Record<string, unknown>} */ (snapshot);
          }
          follow(snapshot, acquireOptions?.speculative === true);
        },
        /**
         * @param {unknown} snapshot
         * @param {MetabrowserProjectionAcquireOptions} [acquireOptions]
         */
        onAcquire(snapshot, acquireOptions) {
          if (disposed || acquireOptions?.speculative === true || !standingAsk.warmed()) {
            return;
          }
          // Only a warm-up asked: the surface a reader looks at asks in its place, unless
          // it would ask as a warm-up does (`follow`).
          const currentSnap = snapshot ?? lastSnapshot;
          const body = autoRefreshBody(currentSnap, false);
          if (body !== null && body.speculative !== true && standingAsk.due(currentSnap)) {
            cancelWork();
            trackWork(controls, startBackgroundRefresh(runToken, body));
          }
        },
        onConnectivityChange: createGitHubConnectivityHandler({
          isDisposed: () => disposed,
          isBusy: () =>
            activeController !== null || activePostController !== null || poller.isPending(),
          isPollerPending: () => poller.isPending(),
          hasActivePost: () => activePostController !== null,
          abortActivePost: () => {
            const controller = activePostController;
            activePostController = null;
            controller?.abort();
          },
          standingAsk,
          clearSnapshotBackoff: () => {
            lastSnapshot = clearNetworkErrorBackoffHold(lastSnapshot);
          },
          getSnapshot: () => lastSnapshot,
          followSnapshot: (snapshot) => follow(snapshot, controls?.speculative?.() === true),
          recoverInitial: () => recoverInitialRead(source, controls, () => disposed),
          markReconnectedDuringRead: () => {
            reconnectedReadToken = runToken;
          },
        }),
        onVisibilityChange: (visible) => poller.onVisibilityChange(visible),
        onInvalidate() {
          standingAsk.forget();
          lastSnapshot = null;
          lastEtag = null;
          cancelWork();
        },
        dispose() {
          disposed = true;
          lastSnapshot = null;
          lastEtag = null;
          cancelWork();
        },
      };
      return source;
    });
  }

  const LICENSE_ROOT_NAMES = new Set([
    "license",
    "license.md",
    "license.txt",
    "licence",
    "licence.md",
    "licence.txt",
    "copying",
    "copying.md",
    "copying.txt",
  ]);

  /**
   * Find an in-repo root license file path from `fileCatalog` without extra requests.
   *
   * @param {MetabrowserPublicSdk["fileCatalog"] | null | undefined} catalog
   * @returns {string | null}
   */
  function findRootLicensePath(catalog) {
    if (!catalog || typeof catalog.snapshot !== "function") {
      return null;
    }
    const files = catalog.snapshot()?.files;
    if (!Array.isArray(files)) {
      return null;
    }
    for (const file of files) {
      if (
        file &&
        typeof file.path === "string" &&
        !file.path.includes("/") &&
        LICENSE_ROOT_NAMES.has(file.path.toLowerCase())
      ) {
        return file.path;
      }
    }
    return null;
  }

  /** @type {WeakMap<HTMLElement, Readonly<{dispose(): void, refresh(): Promise<unknown>}>>} */
  const mountedRepoStandings = new WeakMap();
  /** @type {Set<{element: HTMLElement, dispose: () => void, refresh: () => Promise<unknown>}>} */
  const activeRepoStandings = new Set();

  function pruneDisconnectedRepoStandings() {
    for (const entry of [...activeRepoStandings]) {
      if (entry.element.isConnected === false && !isRetainedDetached(entry.element)) {
        entry.dispose();
      }
    }
  }

  /**
   * Refresh every connected root `.view-header-standing` instance (optionally scoped to *root*),
   * coalescing through `"repo-metadata"`'s shared in-flight handle so Refresh on any root tab
   * (Overview, Treemap, etc.) issues at most one POST.
   *
   * @param {ParentNode | null} [root]
   * @returns {Promise<void>}
   */
  async function refreshRepoStandings(root = null) {
    pruneDisconnectedRepoStandings();
    /** @type {Promise<unknown>[]} */
    const jobs = [];
    for (const entry of [...activeRepoStandings]) {
      if (entry.element.isConnected === false) {
        continue;
      }
      if (root && typeof root.contains === "function" && !root.contains(entry.element)) {
        continue;
      }
      jobs.push(entry.refresh());
    }
    await Promise.all(jobs);
  }

  /**
   * Paint one described repository standing state into *element*, preserving clean box
   * height and using the shell's count, age, icon, and loading primitives.
   *
   * @param {HTMLElement} element
   * @param {MetabrowserRepoStandingDescription} desc
   */
  function paintRepoStanding(element, desc) {
    const doc = element.ownerDocument ?? global.document;
    const descEl =
      element.parentElement && typeof element.parentElement.querySelector === "function"
        ? /** @type {HTMLElement | null} */ (
            element.parentElement.querySelector("[data-repo-description]")
          )
        : null;
    const homepageEl =
      element.parentElement && typeof element.parentElement.querySelector === "function"
        ? /** @type {HTMLElement | null} */ (
            element.parentElement.querySelector("[data-repo-homepage]")
          )
        : null;
    const paintDescription = () => {
      if (!descEl) {
        return;
      }
      if (desc.mode === "pending") {
        descEl.replaceChildren();
        descEl.removeAttribute("data-tip-text");
        descEl.hidden = false;
        return;
      }
      const topics = Array.isArray(desc.topics) ? desc.topics : [];
      if (desc.mode === "ready" && (desc.description || topics.length > 0)) {
        /** @type {Node[]} */
        const parts = [];
        if (desc.description) {
          const textSpan = doc.createElement("span");
          textSpan.className = "view-header-description-text";
          textSpan.textContent = desc.description;
          textSpan.setAttribute("data-tip-text", desc.description);
          parts.push(textSpan);
        }
        if (topics.length > 0) {
          const maxTopics = global.MetabrowserViewHeader?.VIEW_HEADER_MAX_TOPICS ?? 6;
          const topicsWrap = doc.createElement("span");
          topicsWrap.className = "view-header-topics";
          const visible = topics.slice(0, maxTopics);
          const hidden = topics.slice(maxTopics);
          for (const topic of visible) {
            const chip = doc.createElement("span");
            chip.className = "view-header-topic";
            chip.textContent = topic;
            topicsWrap.append(chip);
          }
          if (hidden.length > 0) {
            const moreChip = doc.createElement("span");
            moreChip.className = "view-header-topic view-header-topic-more";
            moreChip.textContent = `+${mb.formatInteger(hidden.length)} more`;
            moreChip.setAttribute("data-tip-text", hidden.join(", "));
            topicsWrap.append(moreChip);
          }
          parts.push(topicsWrap);
        }
        descEl.replaceChildren(...parts);
        descEl.removeAttribute("data-tip-text");
        descEl.hidden = false;
        return;
      }
      descEl.replaceChildren();
      descEl.removeAttribute("data-tip-text");
      descEl.hidden = true;
    };
    const paintHomepage = () => {
      if (!homepageEl) {
        return;
      }
      if (desc.mode === "ready" && desc.homepage) {
        const link = doc.createElement("a");
        link.className = "view-header-homepage-link";
        link.setAttribute("href", desc.homepage.url);
        link.setAttribute("target", "_blank");
        link.setAttribute("rel", "noopener noreferrer");
        link.setAttribute("data-tip-text", desc.homepage.url);
        const iconWrap = doc.createElement("span");
        iconWrap.className = "view-header-standing-icon view-header-homepage-icon";
        iconWrap.setAttribute("aria-hidden", "true");
        iconWrap.innerHTML = pulseGlyph("link");
        const label = doc.createElement("span");
        label.className = "view-header-homepage-label";
        label.textContent = desc.homepage.label;
        link.append(iconWrap, label);
        homepageEl.replaceChildren(link);
        homepageEl.hidden = false;
        return;
      }
      homepageEl.replaceChildren();
      homepageEl.hidden = true;
    };
    element.setAttribute("data-standing-mode", desc.mode);
    paintDescription();
    paintHomepage();
    if (desc.mode === "hidden" || desc.mode === "quiet") {
      element.replaceChildren();
      return;
    }
    if (desc.mode === "pending") {
      const progress = createLoadingProgress("missing", "Loading repository standing", doc);
      progress.classList.add("view-header-standing-pending");
      element.replaceChildren(progress);
      return;
    }

    /** @type {Node[]} */
    const nodes = [];

    /** @param {Node} item */
    const appendSeparated = (item) => {
      if (nodes.length > 0) {
        const sep = doc.createElement("span");
        sep.className = "view-header-standing-sep";
        sep.append(...mb.countPartsNodes([{ separator: "·", spoken: ", " }]));
        nodes.push(sep);
      }
      nodes.push(item);
    };

    if (desc.badges.length > 0) {
      const badgeCluster = doc.createElement("span");
      badgeCluster.className = "view-header-standing-badges";
      for (const badge of desc.badges) {
        const span = doc.createElement("span");
        span.className = `file-header-badge view-header-standing-badge view-header-standing-badge-${badge.tone}`;
        span.textContent = badge.label;
        badgeCluster.append(span);
      }
      nodes.push(badgeCluster);
    }

    if (desc.forkParent) {
      const forkWrap = doc.createElement("span");
      forkWrap.className = "view-header-standing-item view-header-standing-fork";
      forkWrap.append(doc.createTextNode("Forked from "));
      if (desc.forkParent.url) {
        const link = doc.createElement("a");
        link.className = "view-header-standing-link";
        link.setAttribute("href", desc.forkParent.url);
        link.setAttribute("target", "_blank");
        link.setAttribute("rel", "noopener noreferrer");
        link.textContent = desc.forkParent.name;
        forkWrap.append(link);
      } else {
        forkWrap.append(doc.createTextNode(desc.forkParent.name));
      }
      appendSeparated(forkWrap);
    }

    for (const counter of desc.counters) {
      const item = doc.createElement("span");
      item.className = `view-header-standing-item view-header-standing-counter view-header-standing-${counter.key}`;
      item.setAttribute("data-standing-counter", counter.key);
      if (counter.tooltip) {
        item.setAttribute("data-tip-text", counter.tooltip);
      }
      const iconWrap = doc.createElement("span");
      iconWrap.className = "view-header-standing-icon";
      iconWrap.setAttribute("aria-hidden", "true");
      iconWrap.innerHTML = pulseGlyph(counter.icon);
      item.append(iconWrap);
      item.append(...mb.countPartsNodes([{ number: counter.display }, ` ${counter.label}`]));
      appendSeparated(item);
    }

    if (desc.license) {
      const licWrap = doc.createElement("span");
      licWrap.className = "view-header-standing-item view-header-standing-license";
      if (desc.license.tooltip) {
        licWrap.setAttribute("data-tip-text", desc.license.tooltip);
      }
      const iconWrap = doc.createElement("span");
      iconWrap.className = "view-header-standing-icon";
      iconWrap.setAttribute("aria-hidden", "true");
      iconWrap.innerHTML = pulseGlyph("scale");
      licWrap.append(iconWrap);
      if (desc.license.href) {
        const link = doc.createElement("a");
        link.className = "view-header-standing-link";
        link.setAttribute("href", desc.license.href);
        link.textContent = desc.license.label;
        const targetPath = desc.license.href.replace(/^\/view\//, "");
        link.addEventListener("click", (event) => {
          const mouse = /** @type {MouseEvent} */ (event);
          if (
            mouse.defaultPrevented ||
            mouse.button !== 0 ||
            mouse.metaKey ||
            mouse.ctrlKey ||
            mouse.shiftKey ||
            mouse.altKey
          ) {
            return;
          }
          if (typeof mb.navigation?.open === "function") {
            mouse.preventDefault();
            void mb.navigation.open({ path: decodeURIComponent(targetPath) });
          }
        });
        licWrap.append(link);
      } else {
        licWrap.append(doc.createTextNode(desc.license.label));
      }
      appendSeparated(licWrap);
    }

    element.replaceChildren(...nodes);
  }

  /**
   * Bind a root `.view-header-standing` element to the shared `"repo-metadata"` projection
   * and `{ type: "repository", id: "root" }` store record. Idempotent per element; disposes
   * automatically once detached or superseded.
   *
   * @param {HTMLElement} element
   * @param {{
   *   store?: MetabrowserObjectsApi,
   *   repoContext?: Window["METABROWSER_REPOSITORY_CONTEXT"],
   *   fileCatalog?: MetabrowserPublicSdk["fileCatalog"] | null,
   * }} [options]
   * @returns {Readonly<{dispose(): void, refresh(): Promise<unknown>}>}
   */
  function mountRepoStanding(element, options = {}) {
    const existing = mountedRepoStandings.get(element);
    if (existing) {
      return existing;
    }
    const store = options.store ?? objects;
    const repoContext =
      options.repoContext !== undefined
        ? options.repoContext
        : global.METABROWSER_REPOSITORY_CONTEXT;
    const catalog = options.fileCatalog !== undefined ? options.fileCatalog : mb.fileCatalog;

    let disposed = false;
    let lastSignature = "";
    const handle = store.projection({ name: "repo-metadata" });

    function repaint() {
      if (disposed) {
        return;
      }
      const headerRuntime = global.MetabrowserViewHeader;
      if (!headerRuntime || typeof headerRuntime.describeRepoStanding !== "function") {
        return;
      }
      const snapshot = handle.get() ?? store.get({ type: "repository", id: "root" }) ?? null;
      const licensePath = findRootLicensePath(catalog);
      const desc = headerRuntime.describeRepoStanding(snapshot, repoContext, {
        formatInteger: mb.formatInteger,
        licensePath,
        inFlight: refreshWork(handle).state === "in_flight",
      });
      const rev =
        snapshot &&
        typeof snapshot === "object" &&
        typeof (/** @type {Record<string, unknown>} */ (snapshot).revision) === "string"
          ? /** @type {string} */ (/** @type {Record<string, unknown>} */ (snapshot).revision)
          : "";
      const signature = JSON.stringify([rev, desc]);
      if (signature === lastSignature) {
        return;
      }
      lastSignature = signature;
      paintRepoStanding(element, desc);
    }

    const scheduleCheckAndRepaint = () => {
      if (disposed) {
        return;
      }
      if (element.isConnected === false) {
        queueMicrotask(() => {
          if (!disposed && element.isConnected === false) {
            dispose();
          }
        });
        return;
      }
      repaint();
    };

    const unsubProj = handle.subscribe(scheduleCheckAndRepaint);
    const unsubObj = store.subscribe({ type: "repository", id: "root" }, scheduleCheckAndRepaint);
    const unsubCatalog =
      catalog && typeof catalog.subscribe === "function"
        ? catalog.subscribe(scheduleCheckAndRepaint)
        : () => {};

    const refresh = () =>
      disposed ? Promise.resolve(undefined) : handle.refresh().catch(() => undefined);

    /** @type {{element: HTMLElement, dispose: () => void, refresh: () => Promise<unknown>}} */
    const record = { element, dispose, refresh };
    activeRepoStandings.add(record);

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      activeRepoStandings.delete(record);
      mountedRepoStandings.delete(element);
      unsubCatalog();
      unsubObj();
      unsubProj();
      handle.release();
    }

    const controller = Object.freeze({ dispose, refresh });
    mountedRepoStandings.set(element, controller);
    repaint();
    return controller;
  }

  global.MetabrowserObjectStore = Object.freeze({
    createObjectStore,
    registerPulseProjections,
    createSavedDataReset,
    mountRepoStanding,
    refreshRepoStandings,
    canonicalObjectKey,
    canonicalParameterizedKey,
    isSafeObjectHref,
    validateObjectHeader,
  });

  function readShellScope() {
    const guard = global.MetabrowserSourcePinGuard;
    const pin = guard
      ? guard.shownPin(global.METABROWSER_SOURCE_PIN, global.METABROWSER_SOURCE_CHECKOUT)
      : undefined;
    const repo = global.METABROWSER_REPOSITORY_CONTEXT;
    const repoKey =
      repo && typeof repo.owner === "string" && typeof repo.name === "string"
        ? `${repo.host ?? "github.com"}/${repo.owner}/${repo.name}`
        : null;
    return {
      revision: pin === undefined ? null : (pin ?? "working-tree"),
      repository: repoKey,
    };
  }

  const objects = createObjectStore({
    getScope: readShellScope,
  });
  registerPulseProjections(objects);
  const savedGitHubData = createSavedDataReset(objects);

  if (typeof global.addEventListener === "function") {
    global.addEventListener("online", () => objects.notifyConnectivity(objects.isOnline()));
    global.addEventListener("offline", () => objects.notifyConnectivity(false));
    global.addEventListener("metabrowser:connectivity", () =>
      objects.notifyConnectivity(objects.isOnline()),
    );
  }
  if (typeof global.document?.addEventListener === "function") {
    global.document.addEventListener("visibilitychange", () => {
      objects.notifyVisibility(global.document.visibilityState !== "hidden");
    });
  }

  let pinChangedInvalidated = false;
  if (typeof global.addEventListener === "function") {
    global.addEventListener("metabrowser:pin-changed", (event) => {
      const detail =
        event && typeof event === "object" && "detail" in event
          ? /** @type {{pin?: unknown} | null | undefined} */ (event.detail)
          : null;
      const rawPin = detail && "pin" in detail ? detail.pin : undefined;
      const nextRevision =
        typeof rawPin === "string" && rawPin.length > 0
          ? rawPin
          : rawPin === null || rawPin === ""
            ? "working-tree"
            : readShellScope().revision;
      if (nextRevision !== objects.scope().revision) {
        pinChangedInvalidated = true;
        objects.setScope({ revision: nextRevision });
      } else if (!pinChangedInvalidated) {
        pinChangedInvalidated = true;
        objects.invalidateScope("revision");
      }
    });
  }

  /**
   * Mount the shared SDK view-header frame (`mb-7t5s`) into *container*, fetching the
   * on-demand `view-header` bundle if not yet loaded.
   *
   * @type {Window["metabrowser"]["mountViewHeaderFrame"]}
   */
  const mountViewHeaderFrame = async (container, parts) => {
    if (!global.MetabrowserViewHeader?.mountFrame && typeof mb.ensureAsset === "function") {
      await mb.ensureAsset("view-header");
    }
    const header = global.MetabrowserViewHeader;
    if (!header || typeof header.mountFrame !== "function") {
      throw new Error("view-header bundle did not provide mountFrame");
    }
    return header.mountFrame(container, parts);
  };

  const KPRESS_RENDER_FAILED = "This document could not be rendered.";
  /** @type {Set<string>} */
  const _loadedKpressAssets = new Set();
  /** @type {Map<string, Promise<void>>} */
  const _loadingKpressAssets = new Map();
  const _KPRESS_ASSET_MANIFEST_SCHEMA = "kpress-asset-manifest-v2";
  /** Bounds a missing stylesheet load/error event before a later render can retry. */
  const _stylesheetLoadTimeoutMs = 10_000;
  /** Detects cached stylesheets whose browsers expose `sheet` without a load event. */
  const _stylesheetReadyPollMs = 50;

  /** @param {unknown} payload @returns {string} */
  function formatKpressError(payload) {
    const body =
      payload && typeof payload === "object" ? /** @type {{error?: unknown}} */ (payload) : {};
    return typeof body.error === "string" && body.error ? body.error : KPRESS_RENDER_FAILED;
  }

  function _headOrBody() {
    return global.document && (global.document.head || global.document.body);
  }

  /**
   * Share an in-flight load and mark the asset complete only after it succeeds.
   * @param {string} key
   * @param {() => Promise<void>} load
   * @returns {Promise<void>}
   */
  function _loadKpressAssetOnce(key, load) {
    if (_loadedKpressAssets.has(key)) {
      return Promise.resolve();
    }
    const existing = _loadingKpressAssets.get(key);
    if (existing) {
      return existing;
    }
    const pending = load()
      .then(() => {
        _loadedKpressAssets.add(key);
      })
      .finally(() => {
        _loadingKpressAssets.delete(key);
      });
    _loadingKpressAssets.set(key, pending);
    return pending;
  }

  /**
   * Whether the page itself links `url` as a stylesheet: a `<link>` the page was served
   * with, not one this loader appended (those carry data-kpress-asset and are tracked in
   * the loaded and loading sets).
   * @param {string} url
   * @returns {boolean}
   */
  function _pageLinksStylesheet(url) {
    const doc = global.document;
    if (typeof doc.querySelectorAll !== "function") {
      return false;
    }
    const wanted = new URL(url, doc.baseURI).href;
    const links = /** @type {NodeListOf<HTMLLinkElement>} */ (
      doc.querySelectorAll('link[rel~="stylesheet"]:not([data-kpress-asset])')
    );
    return Array.from(links).some((link) => link.href === wanted);
  }

  /** @param {string} url @returns {Promise<void>} */
  function _loadStylesheet(url) {
    if (!url || !global.document) {
      return Promise.resolve();
    }
    const parent = _headOrBody();
    if (!parent || typeof global.document.createElement !== "function") {
      return Promise.resolve();
    }
    // A sheet the page already links is loaded, and a second link would move its rules
    // later in the cascade. The shell's <head> links KPress's style-tokens.css before
    // static/styles.css, so the shell's :root tokens outrank KPress's same-named ones
    // (--font-sans, --font-mono, --kpress-print-page-margin). Linked again after
    // styles.css, KPress's would win from the first rendered document on.
    if (!_loadedKpressAssets.has(url) && _pageLinksStylesheet(url)) {
      _loadedKpressAssets.add(url);
    }
    return _loadKpressAssetOnce(
      url,
      () =>
        new Promise((resolve, reject) => {
          const link = global.document.createElement("link");
          let settled = false;
          /** @type {ReturnType<typeof setTimeout> | null} */
          let readyPoll = null;
          /** @type {ReturnType<typeof setTimeout> | null} */
          let loadTimeout = null;

          const clearLoadTimers = () => {
            if (readyPoll !== null) {
              clearTimeout(readyPoll);
            }
            if (loadTimeout !== null) {
              clearTimeout(loadTimeout);
            }
          };
          const succeed = () => {
            if (settled) {
              return;
            }
            settled = true;
            clearLoadTimers();
            resolve();
          };
          /** @param {Error} error */
          const fail = (error) => {
            if (settled) {
              return;
            }
            settled = true;
            clearLoadTimers();
            if (typeof link.remove === "function") {
              link.remove();
            }
            reject(error);
          };
          const detectCachedStylesheet = () => {
            if (settled) {
              return;
            }
            if (link.sheet) {
              succeed();
              return;
            }
            readyPoll = setTimeout(detectCachedStylesheet, _stylesheetReadyPollMs);
          };

          link.rel = "stylesheet";
          link.href = url;
          link.setAttribute("data-kpress-asset", "");
          link.onload = succeed;
          link.onerror = () => fail(new Error(`Failed to load KPress stylesheet: ${url}`));
          loadTimeout = setTimeout(
            () => fail(new Error(`Timed out loading KPress stylesheet: ${url}`)),
            _stylesheetLoadTimeoutMs,
          );
          parent.appendChild(link);
          detectCachedStylesheet();
        }),
    );
  }

  /** @param {string} url @param {"module" | "classic"} loading @returns {Promise<void>} */
  function _loadScript(url, loading) {
    if (!url || !global.document) {
      return Promise.resolve();
    }
    const parent = _headOrBody();
    if (!parent || typeof global.document.createElement !== "function") {
      return Promise.resolve();
    }
    return _loadKpressAssetOnce(
      url,
      () =>
        new Promise((resolve, reject) => {
          const script = global.document.createElement("script");
          script.type = loading === "classic" ? "text/javascript" : "module";
          script.src = url;
          script.async = false;
          script.setAttribute("data-kpress-asset", "");
          script.onload = () => resolve();
          script.onerror = () => {
            if (typeof script.remove === "function") {
              script.remove();
            }
            reject(new Error(`Failed to load KPress asset: ${url}`));
          };
          parent.appendChild(script);
        }),
    );
  }

  // toc.js is loaded via dynamic import (not a <script> tag) so we can capture
  // its initKpressToc export and drive it per rendered document. Its load-time
  // self-init runs once against the page; per-render wiring + teardown is owned
  // by kpressInitToc below.
  /** @type {((container: HTMLElement, config?: {visible?: (context: {scrollTop(): number}) => boolean}) => (() => void) | null) | null} */
  let _kpressInitTocFn = null;
  /** @typedef {Parameters<MetabrowserPublicSdk["loadKpressAssets"]>[0]} KpressManifest */
  /** @typedef {KpressManifest["assets"][number]} KpressManifestEntry */
  /** @typedef {Parameters<MetabrowserPublicSdk["fetchKpressRender"]>[0]} KpressRenderCtx */
  /** @typedef {Awaited<ReturnType<MetabrowserPublicSdk["fetchKpressRender"]>>} KpressRenderResult */

  /** @param {KpressManifestEntry | null | undefined} asset @param {string} url */
  function _isTocScript(asset, url) {
    return asset?.id === "js/toc.js" || url.endsWith("/toc.js");
  }
  /** @param {string} url */
  async function _loadKpressTocModule(url) {
    try {
      await _loadKpressAssetOnce(url, async () => {
        const mod = await import(url);
        if (mod && typeof mod.initKpressToc === "function") {
          _kpressInitTocFn = mod.initKpressToc;
        }
      });
    } catch (err) {
      // A failed TOC module must not break document rendering; the doc still
      // shows, just without sidebar/drawer behavior.
      if (global.console?.warn) {
        global.console.warn("metabrowser: failed to load kpress toc.js", err);
      }
    }
  }

  /** @param {KpressManifestEntry | null | undefined} asset */
  function _kpressAssetUrl(asset) {
    return asset?.public_url || asset?.output_path || asset?.path || "";
  }

  /** @param {Record<string, string> | null | undefined} importMap */
  function _installKpressImportMap(importMap) {
    if (!importMap || typeof importMap !== "object" || !Object.keys(importMap).length) {
      return;
    }
    const parent = _headOrBody();
    if (!parent || !global.document || typeof global.document.createElement !== "function") {
      return;
    }
    const payload = JSON.stringify({ imports: importMap });
    const key = `importmap:${payload}`;
    if (_loadedKpressAssets.has(key)) {
      return;
    }
    const script = global.document.createElement("script");
    script.type = "importmap";
    script.textContent = payload;
    script.setAttribute("data-kpress-asset", "");
    parent.appendChild(script);
    _loadedKpressAssets.add(key);
  }

  /** @param {KpressManifest | null | undefined} manifest */
  function _validateKpressAssetManifest(manifest) {
    if (!manifest || manifest.schema_version !== _KPRESS_ASSET_MANIFEST_SCHEMA) {
      throw new Error(
        `Unsupported KPress asset manifest schema: ${manifest?.schema_version || "missing"}`,
      );
    }
    if (!Array.isArray(manifest.assets)) {
      throw new Error("Invalid KPress asset manifest: assets must be an array");
    }
    for (const asset of manifest.assets) {
      if (!asset?.entry_point || asset.loading === "resource") {
        continue;
      }
      if (!_kpressAssetUrl(asset)) {
        throw new Error(`KPress entry point ${asset.id || "<unknown>"} has no URL`);
      }
    }
  }

  /** @param {KpressManifest} manifest */
  async function loadKpressAssets(manifest) {
    _validateKpressAssetManifest(manifest);
    const entryPoints = manifest.assets.filter((asset) => asset?.entry_point === true);
    // Install the import map before launching any async loads so a synchronous throw
    // never leaves orphaned stylesheet or script promises with unhandled rejections.
    _installKpressImportMap(manifest.import_map);
    /** @type {Promise<void>[]} */
    const styleLoads = [];
    for (const asset of entryPoints) {
      if (asset.loading !== "stylesheet") {
        continue;
      }
      const url = _kpressAssetUrl(asset);
      if (!url) {
        throw new Error(`KPress entry point ${asset.id || "<unknown>"} has no URL`);
      }
      styleLoads.push(_loadStylesheet(url));
    }
    /** @type {Promise<void>[]} */
    const scriptLoads = [];
    for (const asset of entryPoints) {
      if (asset.loading !== "module" && asset.loading !== "classic") {
        continue;
      }
      const url = _kpressAssetUrl(asset);
      if (!url) {
        throw new Error(`KPress entry point ${asset.id || "<unknown>"} has no URL`);
      }
      if (_isTocScript(asset, url)) {
        scriptLoads.push(_loadKpressTocModule(url));
        continue;
      }
      // The Markdown plugin imports KPress's diagram module itself, with the figures and
      // the Mermaid it supplies (builtin_plugins/markdown/diagrams.js, through the
      // `kpress-diagrams` module bundle at this same URL). Loaded here, it would bind its
      // zero-configuration behavior, which draws nothing without `globalThis.mermaid`.
      if (asset?.id === "js/diagrams.js" || url.endsWith("/diagrams.js")) {
        continue;
      }
      scriptLoads.push(_loadScript(url, asset.loading));
    }
    await Promise.all([...styleLoads, ...scriptLoads]);
  }

  // Wire KPress's TOC for a freshly mounted document and return its disposer.
  // KPress's toc.js owns the behavior; the host's only jobs are to mark a scroll
  // element [data-kpress-viewport] (the preview pane) and call this on mount /
  // dispose on unmount. Returns null if toc.js has not loaded yet. *config* is
  // KPress's own per-binding configuration, such as the toggle's `visible` policy
  // the Markdown plugin supplies (builtin_plugins/markdown/toc-toggle.js).
  /**
   * Lazily enhance KPress KaTeX math nodes inside *container*, applying the active
   * Metabrowser fontset's Math Text composites and measured KaTeX metric tables.
   * Imports `./kpress-math.js` on demand only when `.kpress-math-render` nodes exist.
   *
   * @param {ParentNode | null | undefined} container
   * @param {{ force?: boolean }} [options]
   * @returns {Promise<number>}
   */
  async function kpressInitMath(container, options) {
    if (!container || typeof container.querySelector !== "function") {
      return 0;
    }
    if (!container.querySelector(".kpress-math-render")) {
      return 0;
    }
    try {
      const mod = await import("./kpress-math.js");
      return await mod.enhanceKpressMath(container, options);
    } catch (err) {
      if (global.console?.warn) {
        global.console.warn("metabrowser: kpress math init failed", err);
      }
      return 0;
    }
  }

  /**
   * @param {HTMLElement} container
   * @param {{visible?: (context: {scrollTop(): number}) => boolean}} [config]
   * @returns {(() => void) | null}
   */
  function kpressInitToc(container, config) {
    if (typeof _kpressInitTocFn !== "function" || !container) {
      return null;
    }
    try {
      return _kpressInitTocFn(container, config);
    } catch (err) {
      if (global.console?.warn) {
        global.console.warn("metabrowser: kpress toc init failed", err);
      }
      return null;
    }
  }

  // Per-path in-flight controller so a fast file switch aborts the older
  // request rather than racing two responses into the same container.
  /** @type {Map<string, AbortController>} */
  const _kpressInflight = new Map();

  /**
   * @param {KpressRenderCtx} ctx
   * @param {string} [viewId]
   * @param {Record<string, unknown>} [options]
   * @returns {Promise<KpressRenderResult>}
   */
  async function fetchKpressRender(ctx, viewId, options) {
    const path = typeof options?.path === "string" && options.path ? options.path : ctx?.path;
    if (!path) {
      throw new Error("fetchKpressRender: ctx.path is required");
    }
    const url = new URL("/api/kpress/render", global.location.origin);
    url.searchParams.set("path", path);
    url.searchParams.set("view", viewId || "document");
    const rawProfile = options && (options.profile || options.printProfile);
    const profile = typeof rawProfile === "string" && rawProfile ? rawProfile : undefined;
    if (profile) {
      url.searchParams.set("profile", profile);
    }
    // "off" for a document embedded in host navigation that is already the
    // reader's way around it; omitted means KPress' own thresholds decide.
    const includeToc = typeof options?.includeToc === "string" ? options.includeToc : undefined;
    if (includeToc) {
      url.searchParams.set("toc", includeToc);
    }
    const dedupKey =
      typeof options?.dedupKey === "string" && options.dedupKey ? options.dedupKey : path;
    const previous = _kpressInflight.get(dedupKey);
    if (previous) {
      previous.abort();
    }
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const externalSignal = /** @type {AbortSignal | undefined} */ (options?.signal);
    const abortFromExternal = () => controller?.abort();
    if (externalSignal?.aborted) {
      controller?.abort();
    } else {
      externalSignal?.addEventListener("abort", abortFromExternal, { once: true });
    }
    if (controller) {
      _kpressInflight.set(dedupKey, controller);
    }

    const sourceText = options?.sourceText;
    if (sourceText !== undefined && typeof sourceText !== "string") {
      throw new Error("fetchKpressRender: options.sourceText must be a string");
    }
    let resp;
    try {
      const fetchOptions =
        sourceText === undefined
          ? { method: "GET", signal: controller ? controller.signal : undefined }
          : {
              body: JSON.stringify({
                path,
                profile,
                source_text: sourceText,
                view: viewId || "document",
              }),
              headers: { "content-type": "application/json" },
              method: "POST",
              signal: controller ? controller.signal : undefined,
            };
      resp = await fetch(url.toString(), fetchOptions);
    } finally {
      externalSignal?.removeEventListener("abort", abortFromExternal);
      if (controller && _kpressInflight.get(dedupKey) === controller) {
        _kpressInflight.delete(dedupKey);
      }
    }

    /** @type {unknown} */
    let payload = null;
    try {
      payload = await resp.json();
    } catch (_e) {
      payload = { error: KPRESS_RENDER_FAILED };
    }
    if (!resp.ok) {
      /** @type {Error & {status?: number, payload?: unknown}} */
      const err = new Error(formatKpressError(payload));
      err.status = resp.status;
      err.payload = payload;
      throw err;
    }
    const renderPayload = /** @type {KpressRenderResult} */ (payload);
    const assets = renderPayload.assets || /** @type {KpressManifest} */ ({});
    _validateKpressAssetManifest(assets);
    try {
      await loadKpressAssets(assets);
    } catch (err) {
      if (global.console?.warn) {
        global.console.warn(
          "metabrowser: KPress document rendered with one or more unavailable assets",
          err,
        );
      }
    }
    return renderPayload;
  }

  /** @returns {ReturnType<MetabrowserPublicSdk["loadStructuredTree"]>} */
  async function loadStructuredTree() {
    const [, , expansion] = await Promise.all([
      mb.ensureAsset("structured-tree"),
      _loadStylesheet("/static/structured-tree.css"),
      import("./structured-expansion.js"),
    ]);
    const preview = global.__structuredPreview;
    const tree = global.__structuredTree;
    if (!preview || !tree) {
      throw new Error("Structured Tree unavailable");
    }
    return {
      ...preview,
      ...tree,
      renderInlineTree: expansion.createTreeRenderer(tree.renderInlineTree),
    };
  }

  /**
   * @typedef {{
   *   compact?: boolean,
   *   tone?: "completed" | "failed" | "running" | "pending" | "adapter" | "compressed" | "live",
   *   className?: string,
   *   title?: string,
   *   doc?: Document,
   * }} StatusBadgeOptions
   */

  /**
   * Build a standard (20px) or compact (16px) static status badge.
   *
   * @param {string} label
   * @param {StatusBadgeOptions} [options]
   * @returns {HTMLSpanElement}
   */
  function statusBadge(label, options = {}) {
    const owner = options.doc ?? document;
    const badge = owner.createElement("span");
    const classes = ["file-header-badge"];
    if (options.compact) {
      classes.push("file-header-badge-compact");
    }
    if (options.tone) {
      classes.push(`badge-${options.tone}`);
    }
    if (options.className) {
      classes.push(options.className);
    }
    badge.className = classes.join(" ");
    badge.textContent = label;
    if (options.title) {
      badge.dataset.tipText = options.title;
    }
    return badge;
  }

  // Shared latency color tiers (docs/design-system.md, "Latency").
  // Thresholds are upper bounds in milliseconds; >= 1000 ms takes bold darker yellow.
  const LATENCY_TIERS = Object.freeze([
    Object.freeze({ maxMs: 50, className: "latency-fast" }),
    Object.freeze({ maxMs: 250, className: "latency-normal" }),
    Object.freeze({ maxMs: 1000, className: "latency-moderate" }),
    Object.freeze({ maxMs: Infinity, className: "latency-slow" }),
  ]);

  /**
   * Map a non-negative duration in milliseconds to its design-system latency tier class
   * (`latency-fast`, `latency-normal`, `latency-moderate`, or `latency-slow`), or `""`
   * when the duration is missing or invalid.
   *
   * @param {number | null | undefined} ms
   * @returns {string}
   */
  function latencyClass(ms) {
    if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) {
      return "";
    }
    for (const tier of LATENCY_TIERS) {
      if (ms < tier.maxMs) {
        return tier.className;
      }
    }
    return "latency-slow";
  }

  Object.assign(mb, {
    latencyClass,
    objects,
    pulseGlyph,
    mountViewHeaderFrame,
    fetchKpressRender: fetchKpressRender,
    loadKpressAssets: loadKpressAssets,
    kpressInitMath: kpressInitMath,
    kpressInitToc: kpressInitToc,
    formatKpressError: formatKpressError,
    loadStructuredTree,
    REFRESH_OUTCOME_POLICIES,
    REFRESH_HOLD_TEXT,
    isKnownRefreshFailure,
    refreshOutcomePolicy,
    rateLimitText,
    refreshHoldText,
    refreshWork,
    autoRefreshHeld,
    refreshFailureText,
    setupHelp,
    shouldPauseRefreshWatch,
    savedGitHubData,
    failureDetailsQuery,
    anchoredScrollTop,
    createLoadingProgress,
    createTallyProgress,
    fetchPluginDataStream,
    createMountClaim,
    mountInfiniteScrollSentinel,
    mountOperationalStatus,
    mountStructuredNodeTable,
    createStructuredPageReader,
    mountStructuredExcerpt,
    createCopyButton,
    preserveScrollAnchor,
    resolveLiveComparison,
    transitionLiveComparison,

    actorIdentity,
    actorIdentityHtml,
    changeSizeLine,
    changeSizeLineHtml,
    changeSizeLineNodes,
    counterpartButton,
    decorateExternalLink,
    disposePreviews,
    externalLinkMenuItems,
    forgetPreview,
    giveAuthorTitlesBack,
    loadChangedFilesTree,
    loadPullStateIcon,
    loadRepositoryLinks,
    invalidateCounterpartCache,
    mountCounterpart,
    prefetchCounterpart,
    previewLink,
    DEFAULT_COMPACT_REF_MAX_CHARS,
    DEFAULT_COMPACT_REF_MIN_PREFIX,
    DEFAULT_COMPACT_REF_MIN_SUFFIX,
    compactRefLabel,
    compactRefLabels,
    refChipHtml,
    refChip,
    mergeRefs,
    statusBadge,
    mountRefMenus,
    mountRefCopies: mountRefMenus,
    ageBucket,
    ageLabel,
    ageLabelHtml,
    retellAge,
    takeAuthorTitles,
    highlightSyntax: highlightSyntax,
    isLargeTextPreview: isLargeTextPreview,
    langForExtension: langForExtension,
    langForPath: langForPath,
    partialNoticeHtml: partialNoticeHtml,
    renderInlineNotice: renderInlineNotice,
    renderIndexProgress,
    renderSourceView: renderSourceView,
    renderTextLoadMoreFooter: renderTextLoadMoreFooter,
    renderTextTruncationWarning: renderTextTruncationWarning,
    wrapWithCopy: wrapWithCopy,
    moduleUrl,
  });
})(/** @type {Window & typeof globalThis} */ (typeof window !== "undefined" ? window : globalThis));
