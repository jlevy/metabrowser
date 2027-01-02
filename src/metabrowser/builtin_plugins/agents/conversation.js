// File, indexed, and single-document sessions share one transcript renderer, including nested
// subagents up to INLINE_DEPTH and full-pane drill-down beyond it.
import {
  childSubject,
  collectPrerenderableProse,
  computeWindowTrim,
  conversationGroups,
  createConversationSearch,
  createConversationState,
  createConversationToolPairs,
  MAX_RENDERED_GROUPS,
  planBoundaryActivityMerge,
  sessionKey,
  splitPrerenderProse,
} from "./conversation-state.js";
import { browserClock, createPoller, LIVE_POLL_MS } from "./poller.js";
import { statusBadge } from "./session-rows.js";
import {
  createWatchLease,
  ensureConversationStyles,
  readConversation,
  refusal,
} from "./support.js";

export { conversationGroups };

/** @typedef {import("./conversation-state.js").ConversationSubject} Subject */
/** @typedef {import("./conversation-state.js").ConversationSession} Session */
/** @typedef {import("./conversation-state.js").ConversationRow} Row */
/** @typedef {import("./conversation-state.js").ConversationPage} Page */
/** @typedef {{
 *   sourceText: string, path: string, prose: boolean, controller: AbortController | null,
 *   handle: {dispose(): void} | null, settled: boolean
 * }} MessageFragment */
/** @typedef {{setActive(active: boolean): void, dispose(): void}} InlineChildHandle */

/** The CSS depth that stays readable in the view pane. Open deeper branches as a
 * conversation to give them the full width. The ancestry guard follows them there. */
const INLINE_DEPTH = 3;

/** @template {keyof HTMLElementTagNameMap} Tag
 * @param {Document} doc @param {Tag} tag @param {string} [classes] @param {string} [text]
 * @returns {HTMLElementTagNameMap[Tag]}
 */
function element(doc, tag, classes = "", text = "") {
  const node = doc.createElement(tag);
  node.className = classes;
  node.textContent = text;
  return node;
}

/** @param {Document} doc @param {string} label @param {() => void} onClick */
function button(doc, label, onClick) {
  const btn = element(doc, "button", "btn", label);
  btn.type = "button";
  btn.addEventListener("click", onClick);
  return btn;
}

/** @param {Document} doc @param {string} label */
function disclosure(doc, label) {
  const details = element(doc, "details", "agents-conversation-details");
  const summary = doc.createElement("summary");
  summary.className = "section-disclosure-trigger disclosure-toggle";
  summary.textContent = label;
  summary.setAttribute("aria-expanded", "false");
  details.append(summary);
  details.addEventListener("toggle", () => {
    summary.setAttribute("aria-expanded", String(details.open));
  });
  return { details, summary };
}

/** @param {HTMLElement} node */
function scrollingParent(node) {
  const view = node.ownerDocument.defaultView;
  let parent = node.parentElement;
  while (parent && view) {
    if (["auto", "scroll"].includes(view.getComputedStyle(parent).overflowY)) {
      return parent;
    }
    parent = parent.parentElement;
  }
  return node.ownerDocument.scrollingElement;
}

/** @param {MetabrowserPublicSdk} mb @param {HTMLElement} host @param {number | null} timestamp */
function age(mb, host, timestamp) {
  host.innerHTML = mb.ageLabelHtml(timestamp, { style: "relative", now: Date.now() / 1000 });
  host.hidden = !host.firstElementChild;
}

/** @param {string} source */
function mayBeStructured(source) {
  return /^(?:[[{]|(?:`{3,}|~{3,})[ \t]*json[ \t]*\r?\n)/i.test(source.trimStart());
}

/** @param {string} source @returns {object | null} */
export function structuredMessage(source) {
  if (!mayBeStructured(source)) {
    return null;
  }
  const fence = /^(`{3,}|~{3,})[ \t]*json[ \t]*\r?\n([\s\S]*?)\r?\n\1$/i.exec(source.trim());
  try {
    const value = JSON.parse(fence?.[2] ?? source);
    return value !== null && typeof value === "object" ? value : null;
  } catch {
    return null;
  }
}

/** @param {Document} doc @param {string} value */
function toolCode(doc, value) {
  const code = element(doc, "pre", "code-block");
  code.append(element(doc, "code", "", value));
  return code;
}

/** @param {Session} session */
function nameOf(session) {
  return session.title || session.session_id;
}

/** @param {HTMLElement} host @param {MetabrowserPublicSdk} mb */
function makeSourceDialog(host, mb) {
  const doc = host.ownerDocument;
  const dialog = element(doc, "dialog", "modal-dialog agents-conversation-source-dialog");
  const head = element(doc, "header", "modal-header");
  head.append(
    element(doc, "span", "modal-title", "JSON source"),
    button(doc, "Close", () => close(true)),
  );
  const body = element(doc, "div", "modal-body");
  dialog.setAttribute("aria-label", "JSON source");
  dialog.append(head, body);
  host.append(dialog);
  /** @type {{dispose?: () => void} | undefined} */
  let tree;
  /** @type {AbortController | undefined} */
  let sourceRender;
  let request = 0;
  /** @type {HTMLButtonElement | null} */
  let invoker = null;

  /** @param {boolean} restoreFocus */
  function clear(restoreFocus) {
    request += 1;
    tree?.dispose?.();
    tree = undefined;
    sourceRender?.abort();
    sourceRender = undefined;
    body.replaceChildren();
    const focus = invoker;
    invoker = null;
    if (restoreFocus && focus?.isConnected && !focus.closest("[hidden]")) {
      focus.focus({ preventScroll: true });
    }
  }

  /** @param {boolean} restoreFocus */
  function close(restoreFocus) {
    if (dialog.open) {
      dialog.close();
    }
    clear(restoreFocus);
  }

  dialog.addEventListener("close", () => {
    if (!dialog.open && invoker) {
      clear(true);
    }
  });

  /** @param {Row} row @param {HTMLButtonElement} from */
  async function open(row, from) {
    clear(false);
    const token = ++request;
    invoker = from;
    const loc = row.locator;
    const source = loc.path ?? "Indexed history";
    const absence =
      row.raw_omitted === "page_raw_budget"
        ? "This record is too large to show here. Open the source file to inspect it."
        : "This source record is unavailable.";
    const address =
      loc.offset !== null
        ? `Byte ${mb.formatInteger(loc.offset)}`
        : loc.ordinal === null
          ? ""
          : `Record ${mb.formatInteger(loc.ordinal)}`;
    body.replaceChildren(
      element(
        doc,
        "p",
        "agents-conversation-source-location",
        [source, address].filter(Boolean).join(" · "),
      ),
      row.raw == null
        ? element(doc, "p", "", absence)
        : mb.createLoadingProgress("missing", "Reading JSON source"),
    );
    const waiting = body.lastElementChild;
    if ((loc.source === "rollout" || loc.source === "document") && loc.path) {
      const targetPath = loc.path;
      body.append(
        button(doc, "Open source file", () => {
          close(false);
          void mb.navigation.open({ path: targetPath }, { viewId: "source" });
        }),
      );
    }
    if (!dialog.open) {
      dialog.showModal();
    }
    if (row.raw == null) {
      return;
    }
    const sourceView = disclosure(doc, "JSON source");
    const sourceBody = element(doc, "div");
    sourceView.details.append(sourceBody);
    let renderedSource = false;
    sourceView.details.addEventListener("toggle", () => {
      if (!sourceView.details.open || renderedSource || token !== request) {
        return;
      }
      renderedSource = true;
      sourceRender = new AbortController();
      mb.renderSourceView(
        sourceBody,
        { content: JSON.stringify(row.raw, null, 2), ext: ".json" },
        { lineStart: 1, signal: sourceRender.signal },
      );
    });
    body.append(sourceView.details);
    try {
      const structured = await mb.loadStructuredTree();
      if (token === request && dialog.open) {
        const outlet = element(doc, "div", "structured-tree-mount");
        waiting?.replaceWith(outlet);
        tree = structured.renderInlineTree(outlet, row.raw, { initialExpansion: "embedded" });
      }
    } catch {
      if (token === request) {
        waiting?.replaceWith(element(doc, "p", "", "The JSON Tree could not be loaded."));
      }
    }
  }

  return {
    open,
    close: () => close(false),
    dispose() {
      clear(false);
      dialog.remove();
    },
  };
}

/** @param {HTMLElement} host @param {HTMLElement} viewHost @param {MetabrowserPublicSdk} mb
 * @param {string} path
 * @param {() => void} onUnavailable Called if the root session has no readable conversation source.
 * @param {Promise<Page | null>} [openingPage] The root read started with the header.
 */
export async function mountConversation(host, viewHost, mb, path, onUnavailable, openingPage) {
  await ensureConversationStyles(host.ownerDocument);
  const doc = host.ownerDocument;
  const panel = element(doc, "div", "agents-conversation");
  const dialog = makeSourceDialog(host, mb);
  host.prepend(panel);
  /** @typedef {(child: Session, ancestry: ReadonlySet<string>, from: HTMLButtonElement) => void} OpenChild */
  /** @typedef {ReturnType<typeof branch>} Branch */
  /** @type {{panel: HTMLElement, branch: Branch, focus?: HTMLButtonElement, scroll?: number}[]} */
  const frames = [];
  let shown = !host.hidden;
  let suspended = false;
  let viewActive = mb.viewState.isActive(viewHost);

  function isLiveNow() {
    return viewActive && shown && !suspended;
  }

  /** @type {OpenChild} */
  function openChild(child, ancestry, from) {
    const previous = frames.at(-1);
    if (!previous) {
      return;
    }
    dialog.close();
    previous.focus = from;
    previous.scroll = scrollingParent(previous.panel)?.scrollTop;
    previous.branch.setActive(false);
    previous.panel.hidden = true;
    const page = element(doc, "section", "agents-conversation-frame");
    page.append(button(doc, "Back to parent", back));
    const title = element(doc, "h3", "section-heading", nameOf(child));
    title.tabIndex = -1;
    page.append(title);
    const next = branch(page, childSubject(child), ancestry, 0);
    frames.push({ panel: page, branch: next });
    panel.append(page);
    next.setActive(isLiveNow());
    const scroller = scrollingParent(page);
    if (scroller) {
      scroller.scrollTop = 0;
    }
    title.focus({ preventScroll: true });
  }

  function back() {
    if (frames.length < 2) {
      return;
    }
    dialog.close();
    const current = frames.pop();
    current?.branch.dispose();
    current?.panel.remove();
    const previous = frames.at(-1);
    if (!previous) {
      return;
    }
    previous.panel.hidden = false;
    const scroll = scrollingParent(previous.panel);
    if (scroll && previous.scroll !== undefined) {
      scroll.scrollTop = previous.scroll;
    }
    previous.focus?.focus({ preventScroll: true });
    previous.branch.setActive(isLiveNow());
  }

  /** @param {HTMLElement} branchHost @param {Subject} subject @param {ReadonlySet<string>} parents
   * @param {number} depth @param {() => void} [reportUnavailable]
   */
  function branch(branchHost, subject, parents, depth, reportUnavailable) {
    const content = element(doc, "section", "agents-conversation-branch");
    const toolbar = element(doc, "div", "agents-conversation-toolbar");
    const status = element(doc, "p", "agents-conversation-status");
    const waiting = mb.createLoadingProgress("missing", "Reading conversation");
    status.setAttribute("role", "status");
    const controls = mb.filterControls;
    const live = controls?.liveToggle?.(doc, true);
    if (live) {
      toolbar.append(live);
    }
    toolbar.append(status);
    const family = disclosure(doc, "Subagents");
    family.details.hidden = true;
    const entries = element(doc, "ul", "agents-conversation-family");
    family.details.append(entries);
    const source = disclosure(doc, "Sources");
    source.details.hidden = true;
    const sources = element(doc, "div", "agents-conversation-sources");
    source.details.append(sources);
    const earlier = button(doc, "Load earlier messages", () => void load("before"));
    earlier.hidden = true;
    const retry = button(doc, "Retry", () => void load("latest"));
    retry.hidden = true;
    const windowNote = element(
      doc,
      "p",
      "agents-conversation-status agents-conversation-window-note",
    );
    windowNote.hidden = true;
    const list = element(doc, "ol", "agents-conversation-events");

    /** @type {Element | null} */
    let followedLatest = null;
    function followLatest() {
      followedLatest = list.lastElementChild;
      followedLatest?.scrollIntoView({ block: "end" });
    }
    const jump = button(doc, "Jump to latest", () => {
      if (trimmedTail) {
        state.cancel();
        void load("latest");
        return;
      }
      followLatest();
      fresh = 0;
      drawStatus();
    });
    jump.hidden = true;
    toolbar.append(jump);

    const notices = element(doc, "p", "agents-conversation-status");
    const find = disclosure(doc, "Find in loaded records");
    const findControls = element(doc, "div", "agents-conversation-toolbar");
    find.details.classList.add("agents-conversation-find");
    const query = element(doc, "input");
    query.type = "search";
    query.setAttribute("aria-label", "Find in loaded records");
    const previousMatch = button(doc, "Previous match", () => moveMatch(-1));
    const nextMatch = button(doc, "Next match", () => moveMatch(1));
    const count = element(doc, "p", "agents-conversation-status");
    count.setAttribute("role", "status");
    findControls.append(query, previousMatch, nextMatch);
    find.details.append(findControls, count);
    find.details.addEventListener("toggle", () => {
      if (find.details.open) {
        query.focus({ preventScroll: true });
      } else {
        query.value = "";
        clearHighlight();
        search.setQuery("");
        drawSearch();
      }
    });
    content.append(
      toolbar,
      find.details,
      source.details,
      family.details,
      retry,
      earlier,
      windowNote,
      waiting,
      list,
      notices,
    );
    branchHost.append(content);

    /** @type {Map<string, HTMLElement>} */
    const anchors = new Map();
    const search = createConversationSearch();
    const toolPairs = createConversationToolPairs();
    /** @type {Map<string, HTMLButtonElement>} */
    const toolLinks = new Map();
    /** @type {Map<string, HTMLElement>} */
    const recordNodes = new Map();
    /** @type {WeakMap<HTMLElement, {rowIds: string[], fragments: HTMLElement[], children: InlineChildHandle[], ages: HTMLElement[], anchorKeys: string[]}>} */
    const groupOwned = new WeakMap();
    /** @type {HTMLElement | null} */
    let highlighted = null;
    let trimmedHead = false;
    let trimmedTail = false;

    function drawSearch() {
      const { active: searchActive, count: total, position } = search.state();
      const older = !earlier.hidden ? " · Earlier records can be loaded" : "";
      count.textContent = !searchActive
        ? ""
        : total === 0
          ? `No matches in loaded records${older}`
          : `${position ? `${mb.formatInteger(position)} of ` : ""}${mb.formatInteger(total)} matches${older}`;
      previousMatch.disabled = nextMatch.disabled = total === 0;
    }

    function clearHighlight() {
      highlighted?.removeAttribute("data-conversation-match");
      highlighted = null;
    }

    /** @param {-1 | 1} step */
    function moveMatch(step) {
      clearHighlight();
      const id = search.move(step);
      const target = id === null ? null : recordNodes.get(id);
      if (target) {
        revealRecord(target);
        highlighted = target;
        target.setAttribute("data-conversation-match", "");
      }
      drawSearch();
    }

    /** @param {HTMLElement} target */
    function revealRecord(target) {
      let ancestor = target.parentElement;
      while (ancestor && ancestor !== list) {
        if (ancestor instanceof HTMLDetailsElement) {
          ancestor.open = true;
        }
        ancestor = ancestor.parentElement;
      }
      const detail = target.querySelector(":scope > details");
      if (detail instanceof HTMLDetailsElement) {
        detail.open = true;
      }
      target.scrollIntoView({ block: "center" });
    }

    query.addEventListener("input", () => {
      clearHighlight();
      search.setQuery(query.value);
      drawSearch();
    });
    query.addEventListener("keydown", (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      if (event.key === "Enter" && !event.isComposing) {
        event.preventDefault();
        moveMatch(event.shiftKey ? -1 : 1);
      }
    });
    drawSearch();

    /** @type {Set<InlineChildHandle>} */
    const inline = new Set();
    /** @type {Map<HTMLElement, number | null>} */
    const ages = new Map();
    /** @type {Map<HTMLElement, MessageFragment>} */
    const fragments = new Map();
    /** @type {WeakMap<Page, MetabrowserMarkdownFragmentBatch>} */
    const pageBatches = new WeakMap();
    /** @type {WeakMap<Page, {path: string, texts: string[]}>} */
    const pageDeferredProse = new WeakMap();
    /** @type {Set<AbortController>} */
    const deferredControllers = new Set();
    /** @type {MetabrowserMarkdownFragmentBatch | null} */
    let currentBatch = null;
    let currentRenderPath = ("path" in subject ? subject.path : "") || path;
    let active = false;
    let paused = false;
    let ready = false;
    let alive = true;
    let started = false;
    let drawKey = "";
    /** @type {Page["source"] | null} */
    let origin = null;
    /** @type {Session | null} */
    let currentSession = null;
    /** @type {(() => void) | null} */
    let unwatch = null;
    let watched = "";
    /** @type {{dispose: () => void} | null} */
    let monitorLease = null;
    let monitorKey = "";
    let filesLive = false;
    let needsFollow = false;
    let agedAt = 0;
    let fresh = 0;
    /** @type {string | null} */
    let failure = null;
    let catalogWaiting = false;
    /** @type {number | undefined} */
    let timer;
    /** @type {Set<() => void>} */
    const watchListeners = new Set();

    function notifyWatchListeners() {
      for (const listener of watchListeners) {
        listener();
      }
    }

    /** @param {Element | null} latest @param {Element | null} scroller */
    function canFollowTail(latest, scroller) {
      if (!latest || !scroller || search.state().active || trimmedTail) {
        return false;
      }
      const selection = doc.getSelection();
      if (selection && !selection.isCollapsed && content.contains(selection.anchorNode)) {
        return false;
      }
      const bounds = scroller.getBoundingClientRect();
      const pageScroll = scroller === doc.scrollingElement;
      const end = pageScroll ? doc.documentElement.clientHeight : bounds.bottom;
      const bottom = latest.getBoundingClientRect().bottom;
      return bottom <= end + 4 && bottom > (pageScroll ? 0 : bounds.top);
    }

    // Only visible rows spend work parsing JSON or requesting a Markdown render.
    const fragmentObserver = new IntersectionObserver((observed) => {
      for (const entry of observed) {
        if (entry.isIntersecting && entry.target instanceof HTMLElement) {
          const fragment = fragments.get(entry.target);
          if (fragment) {
            void renderFragment(entry.target, fragment);
          }
        }
      }
    });

    /** @param {HTMLElement} text @param {MessageFragment} fragment */
    async function renderFragment(text, fragment) {
      if (!alive || !active || fragment.controller || fragment.settled) {
        return;
      }
      const controller = new AbortController();
      fragment.controller = controller;
      try {
        const value = structuredMessage(fragment.sourceText);
        const outlet = element(doc, "div");
        const structured = value ? await mb.loadStructuredTree() : null;
        const markdown =
          !structured && fragment.prose
            ? await mb.mountMarkdownFragment(outlet, {
                path: fragment.path,
                sourceText: fragment.sourceText,
                signal: controller.signal,
              })
            : null;
        if (fragment.controller !== controller || !alive || !active) {
          markdown?.dispose();
          return;
        }
        const tail =
          followedLatest === list.lastElementChild &&
          canFollowTail(followedLatest, scrollingParent(list))
            ? followedLatest
            : null;
        if (structured && value) {
          outlet.className = "structured-tree-mount";
          text.replaceChildren(outlet);
          const tree = structured.renderInlineTree(outlet, value, { initialExpansion: "embedded" });
          fragment.handle = { dispose: () => tree?.dispose?.() };
          text.classList.add("agents-conversation-structured");
        } else if (markdown) {
          text.replaceChildren(...outlet.childNodes);
          fragment.handle = markdown;
          text.classList.add("agents-conversation-markdown");
        } else {
          text.replaceChildren(toolCode(doc, fragment.sourceText));
        }
        fragment.settled = true;
        fragment.controller = null;
        tail?.scrollIntoView({ block: "end" });
        text.removeAttribute("aria-busy");
        fragmentObserver.unobserve(text);
      } catch {
        if (fragment.controller === controller) {
          fragment.controller = null;
          fragment.settled = true;
          text.removeAttribute("aria-busy");
          text.classList.remove("agents-conversation-rich-text");
          text.replaceChildren(
            element(doc, "div", "agents-conversation-status", "Formatted message unavailable"),
            fragment.prose
              ? doc.createTextNode(fragment.sourceText)
              : toolCode(doc, fragment.sourceText),
          );
          fragmentObserver.unobserve(text);
        }
      }
    }

    /** Hydrate older off-screen prose fragments in one background batch right after first
     * paint, preserving the reader's scroll position when rows above the viewport settle.
     *
     * @param {string} renderPath
     * @param {string[]} texts
     */
    async function hydrateDeferredProse(renderPath, texts) {
      if (
        !alive ||
        !active ||
        texts.length === 0 ||
        typeof mb.renderMarkdownFragments !== "function"
      ) {
        return;
      }
      const bgController = new AbortController();
      deferredControllers.add(bgController);
      try {
        const bgBatch = await mb.renderMarkdownFragments({
          path: renderPath,
          fragments: texts,
          signal: bgController.signal,
        });
        if (!alive || !active || bgController.signal.aborted) {
          return;
        }
        const scroller = scrollingParent(list);
        const wasAtTail =
          followedLatest === list.lastElementChild && canFollowTail(followedLatest, scroller);
        const scrollerTop = scroller
          ? scroller === doc.scrollingElement
            ? 0
            : scroller.getBoundingClientRect().top
          : 0;
        // Anchor on the first visible group intersecting the viewport so hydrating rows
        // both above and below the viewport compensates only for above-anchor height changes.
        /** @type {Element | null} */
        let anchor = null;
        let anchorTop = 0;
        if (scroller && !wasAtTail) {
          for (const child of list.children) {
            const rect = child.getBoundingClientRect();
            if (rect.bottom > scrollerTop) {
              anchor = child;
              anchorTop = rect.top;
              break;
            }
          }
        }
        for (const [node, fragment] of fragments) {
          if (
            fragment.settled ||
            !fragment.prose ||
            fragment.controller !== null ||
            !bgBatch.has(fragment.sourceText)
          ) {
            continue;
          }
          try {
            const handle = bgBatch.mount(node, fragment.sourceText);
            if (handle) {
              fragment.handle = handle;
              fragment.settled = true;
              node.classList.add("agents-conversation-markdown");
              node.removeAttribute("aria-busy");
              fragmentObserver.unobserve(node);
            }
          } catch {
            // Leave failed off-screen rows for normal IntersectionObserver fallback.
          }
        }
        if (wasAtTail) {
          followLatest();
        } else if (anchor && scroller && anchor.isConnected) {
          const shift = anchor.getBoundingClientRect().top - anchorTop;
          if (shift !== 0) {
            scroller.scrollTop += shift;
          }
        }
      } catch {
        // Off-screen rows stay observed by fragmentObserver for lazy fallback.
      } finally {
        deferredControllers.delete(bgController);
      }
    }

    /** @param {boolean} [dispose] */
    function stopFragments(dispose = false) {
      fragmentObserver.disconnect();
      for (const bg of deferredControllers) {
        bg.abort();
      }
      deferredControllers.clear();
      for (const fragment of fragments.values()) {
        fragment.controller?.abort();
        fragment.controller = null;
        if (dispose) {
          fragment.handle?.dispose();
          fragment.handle = null;
        }
      }
    }

    /** Dispose every fragment, age entry, row node, and inline child owned by an evicted group.
     * @param {HTMLElement} groupEl
     */
    function disposeGroupNode(groupEl) {
      const owned = groupOwned.get(groupEl);
      if (owned) {
        const evicted = new Set(owned.rowIds);
        for (const id of evicted) {
          if (highlighted === recordNodes.get(id)) {
            clearHighlight();
          }
          recordNodes.delete(id);
          toolLinks.delete(id);
        }
        search.remove(evicted);
        for (const survivingId of toolPairs.remove(evicted)) {
          const control = toolLinks.get(survivingId);
          if (control) {
            control.hidden = true;
          }
        }
        for (const node of owned.fragments) {
          const frag = fragments.get(node);
          if (frag) {
            fragmentObserver.unobserve(node);
            frag.controller?.abort();
            frag.handle?.dispose();
            fragments.delete(node);
          }
        }
        for (const childHandle of owned.children) {
          childHandle.dispose();
          inline.delete(childHandle);
        }
        for (const timeEl of owned.ages) {
          ages.delete(timeEl);
        }
        for (const key of owned.anchorKeys) {
          anchors.delete(key);
        }
        groupOwned.delete(groupEl);
      }
      groupEl.remove();
    }

    const clock = browserClock();
    const poll = createPoller({
      ...clock,
      intervalMs: LIVE_POLL_MS,
      isVisible: () => active && clock.isVisible(),
      run: async () => {
        if (catalogWaiting) {
          await load("latest");
        } else if (!paused && !trimmedTail && (!filesLive || needsFollow)) {
          await load("after");
        }
        if (Date.now() - agedAt >= 30_000) {
          for (const [time, timestamp] of ages) {
            age(mb, time, timestamp);
          }
          agedAt = Date.now();
        }
      },
    });
    const state = createConversationState(subject, read, (page, rows, direction) => {
      mb.perf.measure(
        depth === 0 && !ready ? "startup:agentsConversation" : "agents:conversationUpdate",
        () => paint(page, rows, direction),
      );
    });

    const unsubPluginEvents = mb.subscribePluginEvents?.("agents", "update", (payload) => {
      if (!alive || !active || paused || trimmedTail) {
        return;
      }
      const detail =
        /** @type {{scope?: unknown, path?: unknown, agent?: unknown, session_id?: unknown, file_changed?: unknown, facts_delta?: unknown}} */ (
          payload ?? {}
        );
      const changed =
        detail.file_changed === true ||
        (typeof detail.facts_delta === "number" && detail.facts_delta > 0);
      if (!changed) {
        return;
      }
      const matchPath = origin?.watch_path ?? ("path" in subject ? subject.path : null);
      if (matchPath && detail.path === matchPath) {
        queueRead();
        return;
      }
      const expectedAgent = "agent" in subject ? subject.agent : currentSession?.agent;
      const expectedId = "agent" in subject ? subject.id : currentSession?.session_id;
      if (
        expectedAgent &&
        expectedId &&
        detail.agent === expectedAgent &&
        detail.session_id === expectedId
      ) {
        queueRead();
      }
    });

    /** @param {Record<string, string>} reqQuery @param {AbortSignal} signal */
    async function read(reqQuery, signal) {
      /** @type {Page} */
      let page;
      if (openingPage && reqQuery.path === path && !reqQuery.before && !reqQuery.after) {
        const first = openingPage;
        openingPage = undefined;
        const prefetched = await first;
        signal.throwIfAborted();
        if (prefetched?.source.kind && prefetched.source.kind !== "unavailable") {
          page = prefetched;
        } else {
          page = await readConversation(mb, reqQuery, signal);
        }
      } else {
        page = await readConversation(mb, reqQuery, signal);
      }
      signal.throwIfAborted();
      if (page.source.kind === "unavailable") {
        return page;
      }
      const renderPath = page.source.path || ("path" in subject ? subject.path : "") || path;
      const proseTexts = collectPrerenderableProse(
        page.rows,
        (text) => structuredMessage(text) !== null,
      );
      const edge = reqQuery.before || reqQuery.after ? "end" : "start";
      const { immediate, deferred } = splitPrerenderProse(proseTexts, undefined, edge);
      if (renderPath && immediate.length > 0 && typeof mb.renderMarkdownFragments === "function") {
        try {
          const batch = await mb.renderMarkdownFragments({
            path: renderPath,
            fragments: immediate,
            signal,
          });
          signal.throwIfAborted();
          pageBatches.set(page, batch);
        } catch (error) {
          if (signal.aborted) {
            throw error;
          }
          // Fall back cleanly to per-row lazy rendering when the batch call fails.
        }
      }
      if (renderPath && deferred.length > 0 && typeof mb.renderMarkdownFragments === "function") {
        pageDeferredProse.set(page, { path: renderPath, texts: deferred });
      }
      return page;
    }

    function drawStatus() {
      const stateText = paused ? "Paused" : filesLive ? "Following file" : "Live polling";
      const text =
        failure ??
        (ready ? (origin?.kind === "unavailable" ? "Source unavailable" : stateText) : "");
      waiting.hidden = ready || failure !== null;
      if (status.textContent !== text || status.firstElementChild) {
        status.textContent = text;
      }
      if (live && controls) {
        controls.setTogglePressed?.(live, !paused);
        live.dataset.tipText = paused ? "Resume live follow" : "Pause live follow";
      }
      jump.hidden = fresh === 0 && !trimmedTail;
      jump.textContent =
        trimmedTail || fresh === 0
          ? "Jump to latest"
          : `Jump to latest (${mb.formatInteger(fresh)})`;
    }

    /** @param {import("./conversation-state.js").ConversationDirection} direction */
    async function load(direction) {
      const { pending } = state.state();
      if (pending || !active || (direction === "after" && (paused || trimmedTail))) {
        return;
      }
      if (direction === "after") {
        needsFollow = false;
      }
      try {
        failure = null;
        await state.load(direction);
      } catch (error) {
        if (alive && active) {
          if (direction === "after") {
            needsFollow = true;
          }
          const failed = refusal(error);
          catalogWaiting = failed.code === "catalog_incomplete";
          failure = failed.message;
          retry.hidden = ready;
        }
      } finally {
        if (alive && active) {
          drawStatus();
          if ((needsFollow || (state.state().more && direction === "after")) && !failure) {
            queueRead();
          }
        }
      }
    }

    function queueRead() {
      needsFollow = true;
      if (active && !paused && !trimmedTail && !state.state().pending && timer === undefined) {
        timer = doc.defaultView?.setTimeout(() => {
          timer = undefined;
          if (clock.isVisible()) {
            void load("after");
          }
        }, 0);
      }
    }

    function watch() {
      const following = active && !paused && !trimmedTail;
      const watchPath = following ? (origin?.watch_path ?? "") : "";
      if (watchPath !== watched) {
        unwatch?.();
        unwatch = null;
        watched = watchPath;
        filesLive = false;
        if (watchPath && mb.sourceKind() === "filesystem") {
          unwatch = mb.watchFile(watchPath, {
            generation: origin?.generation,
            onChange: queueRead,
            onState(value) {
              filesLive = value === "live";
              drawStatus();
            },
          });
        }
      }

      // Scoped SessionMonitor lease covers all 4 providers (including Gemini JSON chats and
      // Codex indexed stores) and releases immediately on collapse, pause, hide, or dispose.
      /** @type {Record<string, unknown> | null} */
      let leasePayload = null;
      if (following) {
        if (watchPath) {
          leasePayload = { scope: "session", path: watchPath };
        } else if (currentSession) {
          leasePayload = {
            scope: "session",
            agent: currentSession.agent,
            id: currentSession.session_id,
            folder: currentSession.home,
          };
        } else if ("agent" in subject) {
          leasePayload = {
            scope: "session",
            agent: subject.agent,
            id: subject.id,
            folder: subject.home,
          };
        }
      }
      const nextMonitorKey = leasePayload ? JSON.stringify(leasePayload) : "";
      if (nextMonitorKey !== monitorKey) {
        monitorLease?.dispose();
        monitorLease = null;
        monitorKey = nextMonitorKey;
        if (leasePayload) {
          monitorLease = createWatchLease(leasePayload, {
            isVisible: () => alive && active && !paused && clock.isVisible(),
            subscribeVisibility: (listener) => {
              const stopPage = clock.subscribeVisibility(listener);
              watchListeners.add(listener);
              return () => {
                stopPage();
                watchListeners.delete(listener);
              };
            },
          });
        }
      } else {
        notifyWatchListeners();
      }
    }

    /** @param {HTMLElement} time @param {number | null} timestamp @param {HTMLElement[]} [ownedAges] */
    function drawAge(time, timestamp, ownedAges) {
      ages.set(time, timestamp);
      ownedAges?.push(time);
      age(mb, time, timestamp);
    }

    /** @param {Session} child @param {ReadonlySet<string>} ancestry
     * @param {HTMLDetailsElement | null} activity
     * @param {InlineChildHandle[]} [ownedChildren]
     * @param {HTMLElement[]} [ownedAges]
     * @param {string[]} [ownedAnchorKeys] */
    function childRow(child, ancestry, activity, ownedChildren, ownedAges, ownedAnchorKeys) {
      const key = sessionKey(child);
      const slot = element(doc, "div", "agents-conversation-child");
      const title = nameOf(child);
      const time = element(doc, "span", "agents-conversation-time compact-timestamp");
      drawAge(time, child.last_activity, ownedAges);
      const badge = element(
        doc,
        "span",
        `file-header-badge ${statusBadge(child.status)}`,
        child.unavailable_reason ? "unavailable" : child.status,
      );
      const line = element(doc, "div", "agents-conversation-child-row");
      slot.append(line);
      const unavailable = child.unavailable_reason || ancestry.has(key);
      if (unavailable) {
        line.append(element(doc, "span", "", title), badge, time);
        return slot;
      }
      const open = button(doc, "Open conversation", () => openChild(child, ancestry, open));
      if (depth >= INLINE_DEPTH) {
        line.append(element(doc, "span", "", title), badge, open, time);
        return slot;
      }
      const fold = disclosure(doc, title);
      const nested = element(doc, "div", "agents-conversation-nested");
      fold.details.append(nested);
      slot.replaceChildren(fold.details, time);
      fold.summary.append(badge);
      let transcript = /** @type {Branch | null} */ (null);
      /** @type {InlineChildHandle} */
      const handle = {
        setActive(on) {
          transcript?.setActive(on && fold.details.open && (activity?.open ?? true));
        },
        dispose() {
          activity?.removeEventListener("toggle", refresh);
          transcript?.dispose();
        },
      };
      function refresh() {
        handle.setActive(active);
      }
      inline.add(handle);
      ownedChildren?.push(handle);
      activity?.addEventListener("toggle", refresh);
      fold.details.addEventListener("toggle", () => {
        if (fold.details.open && !transcript) {
          nested.prepend(open);
          transcript = branch(nested, childSubject(child), ancestry, depth + 1);
        }
        refresh();
      });
      anchors.set(key, fold.summary);
      ownedAnchorKeys?.push(key);
      return slot;
    }

    /** @param {HTMLElement} node @param {Row} row @param {string | null} [sourceText]
     * @param {boolean} [prose] @param {HTMLElement[]} [ownedFragments] */
    function trackFragment(node, row, sourceText = row.text, prose = true, ownedFragments) {
      if (!sourceText) {
        return;
      }
      const fragmentPath = row.locator.path ?? currentRenderPath;
      if (prose) {
        node.classList.add("chrome-prose", "agents-conversation-rich-text");
        // Mount pre-rendered inert KPress HTML synchronously before DOM insertion so
        // assistant messages and plans paint formatted on Frame 1 with zero raw-Markdown flash.
        if (currentBatch?.has(sourceText)) {
          try {
            const handle = currentBatch.mount(node, sourceText);
            if (handle) {
              node.classList.add("agents-conversation-markdown");
              fragments.set(node, {
                sourceText,
                path: fragmentPath,
                prose: true,
                controller: null,
                handle,
                settled: true,
              });
              ownedFragments?.push(node);
              return;
            }
          } catch {
            // Isolate unexpected mount errors so paint() completes and lazy fallback takes over.
          }
        }
      }
      // Keep plain text visible while rich Markdown / JSON Tree renders lazily so there is
      // zero layout jump and zero visible loading prose (`test_loading_states.py`).
      node.setAttribute("aria-busy", "true");
      fragments.set(node, {
        sourceText,
        path: fragmentPath,
        prose,
        controller: null,
        handle: null,
        settled: false,
      });
      ownedFragments?.push(node);
      if (active) {
        fragmentObserver.observe(node);
      }
    }

    /** @param {Row} row @param {string} value @param {HTMLElement[]} [ownedFragments] */
    function toolOutput(row, value, ownedFragments) {
      if (!mayBeStructured(value)) {
        return toolCode(doc, value);
      }
      const hostEl = element(doc, "div");
      hostEl.append(toolCode(doc, value));
      trackFragment(hostEl, row, value, false, ownedFragments);
      return hostEl;
    }

    /** @param {Row} row @param {ReadonlySet<string>} ancestry
     * @param {HTMLDetailsElement | null} activity
     * @param {{rowIds: string[], fragments: HTMLElement[], children: InlineChildHandle[], ages: HTMLElement[], anchorKeys: string[]}} owned */
    function eventRow(row, ancestry, activity, owned) {
      const item = element(doc, "li", "agents-conversation-event");
      recordNodes.set(row.id, item);
      owned.rowIds.push(row.id);
      const time = element(doc, "div", "agents-conversation-time compact-timestamp");
      drawAge(time, row.timestamp, owned.ages);
      const json = button(doc, "{}", () => void dialog.open(row, json));
      json.classList.add("agents-conversation-json");
      json.setAttribute("aria-label", "Open JSON source");
      json.dataset.tipText = "Open JSON source";
      if (row.kind === "prompt" || (row.kind === "text" && row.role === "assistant")) {
        const text = element(doc, "div", "agents-conversation-text", row.text ?? row.title ?? "");
        if (row.role === "assistant") {
          trackFragment(text, row, row.text, true, owned.fragments);
        }
        const bubble = element(doc, "div", "agents-conversation-message");
        if (row.role === "user") {
          bubble.classList.add("agents-conversation-prompt");
        }
        bubble.append(
          element(doc, "span", "visually-hidden", row.role === "user" ? "User: " : "Assistant: "),
          text,
          json,
        );
        if (row.attachments?.length) {
          const attachments = element(doc, "ul", "agents-conversation-attachments");
          attachments.setAttribute("aria-label", "Attachments");
          for (const attachment of row.attachments) {
            const kind = attachment.kind === "image" ? "Image attachment" : "Document attachment";
            attachments.append(
              element(doc, "li", "", attachment.name ? `${kind} · ${attachment.name}` : kind),
            );
          }
          json.before(attachments);
        }
        if (row.role === "user") {
          item.classList.add("agents-conversation-user");
          if (
            text.textContent &&
            (text.textContent.length > 280 || text.textContent.split("\n").length > 4)
          ) {
            const expandable = disclosure(doc, "Read full message");
            const full = element(doc, "div", text.className, text.textContent);
            text.classList.add("agents-conversation-preview");
            expandable.details.append(full);
            expandable.details.addEventListener("toggle", () => {
              text.hidden = expandable.details.open;
            });
            json.before(expandable.details);
          }
        }
        item.append(time, bubble);
      } else {
        item.classList.add("agents-conversation-action");
        const work = disclosure(doc, row.title || row.tool_name || row.kind.replace("-", " "));
        const details = element(doc, "div", "agents-conversation-work-body");
        const tool = row.tool_activity;
        if (tool) {
          /** @type {[string, string | null | undefined][]} */
          const fields = [
            ["Working directory", tool.cwd],
            ["Status", tool.status],
            ["Exit code", tool.exit_code == null ? null : mb.formatInteger(tool.exit_code)],
            [
              "Duration",
              tool.duration_ms == null ? null : `${mb.formatInteger(tool.duration_ms)} ms`,
            ],
          ];
          const metadata = element(doc, "dl", "agents-conversation-tool-metadata");
          for (const [label, value] of fields) {
            if (value) {
              metadata.append(element(doc, "dt", "", label), element(doc, "dd", "", value));
            }
          }
          if (metadata.childElementCount) {
            details.append(metadata);
          }
          if (tool.command) {
            const command = toolCode(doc, tool.command);
            command.setAttribute("aria-label", "Command");
            details.append(element(doc, "p", "agents-conversation-status", "Command"), command);
          }
          if (tool.paths?.length) {
            const files = element(doc, "ul", "agents-conversation-tool-paths");
            for (const file of tool.paths) {
              const entry = element(doc, "li");
              entry.append(element(doc, "code", "", file));
              files.append(entry);
            }
            details.append(files);
          }
          for (const patch of tool.patches ?? []) {
            const recorded = disclosure(doc, `Recorded patch · ${patch.path}`);
            const code = element(doc, "pre", "code-block");
            code.append(element(doc, "code", "", patch.text));
            recorded.details.append(code);
            details.append(recorded.details);
          }
          if (tool.output) {
            const output = toolOutput(row, tool.output, owned.fragments);
            output.setAttribute("aria-label", "Output");
            details.append(element(doc, "p", "agents-conversation-status", "Output"), output);
          }
          if (tool.id && tool.phase !== "complete") {
            const link = button(doc, tool.phase === "call" ? "Go to output" : "Go to call", () => {
              const peer = toolPairs.peer(row.id);
              const target = peer ? recordNodes.get(peer) : undefined;
              if (target) {
                revealRecord(target);
                target.querySelector("summary")?.focus({ preventScroll: true });
              }
            });
            link.hidden = true;
            link.classList.add("agents-conversation-tool-peer");
            toolLinks.set(row.id, link);
            for (const id of toolPairs.add(row)) {
              const control = toolLinks.get(id);
              if (control) {
                control.hidden = !toolPairs.peer(id);
              }
            }
            details.append(link);
          }
        }
        if (row.tasks?.length) {
          const tasks = element(doc, "ol", "agents-conversation-tool-paths");
          for (const task of row.tasks) {
            const entry = element(doc, "li", "", task.text);
            if (task.status) {
              entry.append(element(doc, "span", "agents-conversation-status", ` · ${task.status}`));
            }
            tasks.append(entry);
          }
          details.append(tasks);
        }
        if (row.text) {
          const toolPayload = row.kind === "tool-call" || row.kind === "tool-result";
          if (toolPayload) {
            const code = toolOutput(row, row.text, owned.fragments);
            if (row.kind === "tool-call" && tool?.command) {
              const args = disclosure(doc, "Arguments");
              args.details.append(code);
              details.append(args.details);
            } else {
              details.append(code);
            }
          } else {
            const body = element(doc, "div", "agents-conversation-text", row.text);
            if (row.kind === "plan") {
              trackFragment(body, row, row.text, true, owned.fragments);
            }
            details.append(body);
          }
        }
        details.append(json);
        work.details.append(details);
        item.append(work.details, time);
      }
      for (const child of row.children) {
        const key = sessionKey(child);
        if (child.relation_kind !== "reference" && !anchors.has(key)) {
          item.append(
            childRow(child, ancestry, activity, owned.children, owned.ages, owned.anchorKeys),
          );
        } else if (!child.unavailable_reason && !ancestry.has(key)) {
          item.append(childLink(child, ancestry));
        }
      }
      return item;
    }

    /** @param {ReturnType<typeof conversationGroups>[number]} group
     * @param {ReadonlySet<string>} ancestry */
    function groupRow(group, ancestry) {
      /** @type {{rowIds: string[], fragments: HTMLElement[], children: InlineChildHandle[], ages: HTMLElement[], anchorKeys: string[]}} */
      const owned = { rowIds: [], fragments: [], children: [], ages: [], anchorKeys: [] };
      if (group.kind === "message") {
        const node = eventRow(group.rows[0], ancestry, null, owned);
        node.dataset.agentsGroup = "message";
        groupOwned.set(node, owned);
        return node;
      }
      const item = element(
        doc,
        "li",
        "agents-conversation-event agents-conversation-action agents-conversation-activity",
      );
      item.dataset.agentsGroup = "activity";
      item.dataset.agentsActivityCount = String(group.rows.length);
      const work = disclosure(doc, `Activity (${mb.formatInteger(group.rows.length)} records)`);
      const rowsEl = element(doc, "ol", "agents-conversation-activity-events");
      rowsEl.append(...group.rows.map((row) => eventRow(row, ancestry, work.details, owned)));
      work.details.append(rowsEl);
      const time = element(doc, "div", "agents-conversation-time compact-timestamp");
      drawAge(time, group.rows.at(-1)?.timestamp ?? null, owned.ages);
      item.append(work.details, time);
      groupOwned.set(item, owned);
      return item;
    }

    /** Merge consecutive boundary activity rows directly into an existing Activity disclosure.
     * @param {HTMLElement} targetGroupEl @param {Row[]} mergedRows @param {"before" | "after"} side
     * @param {ReadonlySet<string>} ancestry
     */
    function mergeIntoActivityGroup(targetGroupEl, mergedRows, side, ancestry) {
      const workDetails = /** @type {HTMLDetailsElement | null} */ (
        targetGroupEl.querySelector(":scope > details")
      );
      const rowsEl = workDetails?.querySelector(":scope > ol.agents-conversation-activity-events");
      const summary = workDetails?.querySelector(":scope > summary");
      const owned = groupOwned.get(targetGroupEl);
      if (!workDetails || !rowsEl || !summary || !owned) {
        return;
      }
      const nodes = mergedRows.map((row) => eventRow(row, ancestry, workDetails, owned));
      if (side === "before") {
        rowsEl.prepend(...nodes);
      } else {
        rowsEl.append(...nodes);
        const timeEl = /** @type {HTMLElement | null} */ (
          targetGroupEl.querySelector(":scope > .agents-conversation-time")
        );
        const latestTs = mergedRows.at(-1)?.timestamp ?? null;
        if (timeEl && latestTs !== null) {
          drawAge(timeEl, latestTs);
        }
      }
      const total = Number(targetGroupEl.dataset.agentsActivityCount || "0") + mergedRows.length;
      targetGroupEl.dataset.agentsActivityCount = String(total);
      summary.textContent = `Activity (${mb.formatInteger(total)} records)`;
    }

    /** Enforce MAX_RENDERED_GROUPS windowed DOM ceiling without breaking scroll position.
     * @param {"before" | "after" | "latest"} direction
     */
    function trimWindow(direction) {
      const trim = computeWindowTrim(list.children.length, direction, MAX_RENDERED_GROUPS);
      if (trim.dropCount <= 0) {
        return;
      }
      for (let i = 0; i < trim.dropCount; i++) {
        const victim = trim.side === "start" ? list.firstElementChild : list.lastElementChild;
        if (!(victim instanceof HTMLElement)) {
          break;
        }
        disposeGroupNode(victim);
      }
      if (trim.side === "start") {
        trimmedHead = true;
      } else {
        trimmedTail = true;
      }
      windowNote.hidden = false;
      windowNote.textContent = trimmedTail
        ? "Showing an earlier window of this session. Select Jump to latest to return to the live tail."
        : "Earlier turns outside the active window were trimmed to keep scrolling smooth.";
    }

    /** @param {Session} child @param {ReadonlySet<string>} ancestry */
    function childLink(child, ancestry) {
      const link = button(doc, nameOf(child), () => {
        const anchor = anchors.get(sessionKey(child));
        if (anchor?.isConnected) {
          let ancestor = anchor.parentElement?.parentElement;
          while (ancestor && content.contains(ancestor)) {
            if (ancestor.tagName === "DETAILS") {
              /** @type {HTMLDetailsElement} */ (ancestor).open = true;
            }
            ancestor = ancestor.parentElement;
          }
          anchor.scrollIntoView({ block: "nearest" });
          anchor.focus({ preventScroll: true });
        } else {
          openChild(child, ancestry, link);
        }
      });
      link.setAttribute("aria-label", `Go to subagent ${nameOf(child)}`);
      return link;
    }

    /** @param {Page} page @param {ReadonlySet<string>} ancestry */
    function drawFamily(page, ancestry) {
      const signature = JSON.stringify([page.family, [...anchors.keys()]]);
      if (signature === drawKey) {
        return;
      }
      drawKey = signature;
      family.details.hidden = page.family.children_total === 0;
      family.summary.textContent = `Subagents (${mb.formatInteger(page.family.children_total)})`;
      entries.replaceChildren();
      for (const child of page.family.children) {
        const item = element(doc, "li");
        const key = sessionKey(child);
        const anchor = anchors.get(key);
        if (anchor?.isConnected || (!child.unavailable_reason && !ancestry.has(key))) {
          item.append(childLink(child, ancestry));
        } else {
          item.textContent = `${nameOf(child)} · Unavailable`;
        }
        entries.append(item);
      }
    }

    /** @param {Page} page @param {Row[]} rows
     * @param {import("./conversation-state.js").ConversationDirection} direction */
    function paint(page, rows, direction) {
      const unavailable = !ready && page.source.kind === "unavailable";
      const ancestry = new Set(parents).add(sessionKey(page.session));
      if (page.reset || direction === "latest") {
        stopFragments(true);
        fragments.clear();
        for (const child of inline) {
          child.dispose();
        }
        inline.clear();
        ages.clear();
        anchors.clear();
        recordNodes.clear();
        toolLinks.clear();
        toolPairs.clear();
        clearHighlight();
        search.clear();
        list.replaceChildren();
        followedLatest = null;
        fresh = 0;
        trimmedHead = false;
        trimmedTail = false;
        windowNote.hidden = true;
      }
      const scroller = scrollingParent(list);
      const previousScrollHeight = scroller?.scrollHeight ?? 0;
      const top = scroller?.scrollTop ?? 0;
      const atEnd = depth === 0 && canFollowTail(list.lastElementChild, scroller);
      const grouped = conversationGroups(rows);

      search.add(rows, direction === "before" && !page.reset);

      currentBatch = pageBatches.get(page) ?? null;
      pageBatches.delete(page);
      currentRenderPath = page.source.path || ("path" in subject ? subject.path : "") || path;
      try {
        if (direction === "before" && !page.reset) {
          const firstEl = list.firstElementChild;
          const edgeIsActivity =
            firstEl instanceof HTMLElement && firstEl.dataset.agentsGroup === "activity";
          const edgeCount = edgeIsActivity ? Number(firstEl.dataset.agentsActivityCount || "0") : 0;
          const plan = planBoundaryActivityMerge(grouped, "before", edgeIsActivity, edgeCount);
          if (plan.mergedRows.length && firstEl instanceof HTMLElement) {
            mergeIntoActivityGroup(firstEl, plan.mergedRows, "before", ancestry);
          }
          const nodes = plan.standaloneGroups.map((group) => groupRow(group, ancestry));
          if (nodes.length) {
            list.prepend(...nodes);
          }
          if (scroller) {
            scroller.scrollTop = top + scroller.scrollHeight - previousScrollHeight;
          }
          trimWindow("before");
        } else {
          const lastEl = list.lastElementChild;
          const edgeIsActivity =
            direction === "after" &&
            !page.reset &&
            lastEl instanceof HTMLElement &&
            lastEl.dataset.agentsGroup === "activity";
          const edgeCount = edgeIsActivity ? Number(lastEl.dataset.agentsActivityCount || "0") : 0;
          const plan =
            direction === "after" && !page.reset
              ? planBoundaryActivityMerge(grouped, "after", edgeIsActivity, edgeCount)
              : { mergedRows: [], standaloneGroups: grouped };
          if (plan.mergedRows.length && lastEl instanceof HTMLElement) {
            mergeIntoActivityGroup(lastEl, plan.mergedRows, "after", ancestry);
          }
          const nodes = plan.standaloneGroups.map((group) => groupRow(group, ancestry));
          if (nodes.length) {
            list.append(...nodes);
          }
          trimWindow(direction);
          if (direction === "after" && !page.reset && rows.length) {
            if (atEnd) {
              followLatest();
              fresh = 0;
            } else {
              fresh += rows.length;
            }
          }
        }
      } finally {
        currentBatch = null;
      }

      ready = true;
      catalogWaiting = false;
      retry.hidden = true;
      earlier.hidden = state.state().before === null || trimmedHead;
      earlier.textContent = depth ? "Load earlier child messages" : "Load earlier messages";
      drawSearch();
      if (rows.length || !origin || page.reset) {
        notices.textContent = [
          ...(page.reset ? ["The source changed. Showing the latest records."] : []),
          ...(list.childElementCount === 0 ? ["No conversation records are available."] : []),
          ...page.source.notices,
        ].join(" ");
      }
      if (page.source.kind !== "unavailable" || !origin || page.reset) {
        origin = page.source;
      }
      currentSession = page.session;
      source.details.hidden = page.source.path === null;
      const files = page.source.path ?? "";
      if (sources.textContent !== files) {
        sources.textContent = files;
      }
      drawFamily(page, ancestry);
      watch();
      drawStatus();
      const deferred = pageDeferredProse.get(page);
      pageDeferredProse.delete(page);
      if (deferred && alive && active) {
        void hydrateDeferredProse(deferred.path, deferred.texts);
      }
      if (unavailable) {
        reportUnavailable?.();
      }
    }

    live?.addEventListener("click", () => {
      paused = !paused;
      if (paused) {
        state.cancel("after");
      } else {
        queueRead();
      }
      watch();
      drawStatus();
    });

    return {
      /** @param {boolean} on */
      setActive(on) {
        if (active === on) {
          return;
        }
        active = on;
        if (active) {
          for (const [text, fragment] of fragments) {
            if (!fragment.settled) {
              fragmentObserver.observe(text);
            }
          }
          poll.start();
          if (!started || !ready) {
            started = true;
            void load("latest");
          } else if (!paused && !trimmedTail) {
            queueRead();
          }
        } else {
          stopFragments();
          poll.stop();
          state.cancel();
          doc.defaultView?.clearTimeout(timer);
          timer = undefined;
        }
        watch();
        for (const child of inline) {
          child.setActive(active);
        }
      },
      dispose() {
        alive = false;
        this.setActive(false);
        unsubPluginEvents?.();
        monitorLease?.dispose();
        monitorLease = null;
        stopFragments(true);
        fragments.clear();
        for (const child of inline) {
          child.dispose();
        }
        poll.dispose();
        state.dispose();
        content.remove();
      },
    };
  }

  const page = element(doc, "section", "agents-conversation-frame");
  panel.append(page);
  const root = branch(page, { path }, new Set(), 0, onUnavailable);
  frames.push({ panel: page, branch: root });
  root.setActive(isLiveNow());
  const unsubscribe = mb.viewState.subscribeActive(viewHost, (active) => {
    viewActive = active;
    frames.at(-1)?.branch.setActive(isLiveNow());
  });
  return {
    /** @param {boolean} visible */
    setShown(visible) {
      shown = visible;
      if (!visible) {
        dialog.close();
      }
      frames.at(-1)?.branch.setActive(isLiveNow());
    },
    suspend() {
      suspended = true;
      dialog.close();
      frames.at(-1)?.branch.setActive(false);
    },
    resume() {
      suspended = false;
      frames.at(-1)?.branch.setActive(isLiveNow());
    },
    dispose() {
      unsubscribe();
      dialog.dispose();
      for (const frame of frames) {
        frame.branch.dispose();
      }
      panel.remove();
    },
  };
}
