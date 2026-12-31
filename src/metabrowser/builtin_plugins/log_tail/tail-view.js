/** @typedef {{start: number, end: number, text: string | null}} FollowLine */
/** @typedef {{type: "follow_page", generation: string, resume: string, lines: FollowLine[],
 *   more: boolean, earlier: boolean, reset: boolean, omitted: boolean,
 *   earlier_cursor?: string | null}} FollowPage */

// Retain one bounded page of rendered text, matching the reader's per-page ceiling.
const RETAINED_LINES = 200;
const RETAINED_CHARS = 256 * 1024;
const OMITTED_RECORD = "… oversize record omitted …";
const FIRST_RETRY_MS = 250;
const MAX_RETRY_MS = 5000;

/** @type {Promise<void> | undefined} */
let styles;
function loadStyles() {
  styles ??= new Promise((resolve) => {
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = new URL("./tail.css", import.meta.url).href;
    link.addEventListener("load", () => resolve(), { once: true });
    link.addEventListener("error", () => resolve(), { once: true });
    document.head.append(link);
  });
  return styles;
}

/**
 * @param {typeof window.metabrowser} mb
 * @param {HTMLElement} container
 * @param {MetabrowserPublicRenderContext} context
 * @param {AbortSignal} signal
 */
export async function mount(mb, container, context, signal) {
  await loadStyles();
  if (signal.aborted) {
    return;
  }
  const path = context.path ?? "";
  const controls = mb.filterControls;
  const doc = container.ownerDocument;
  const status = doc.createElement("p");
  status.className = "log-tail-status";
  status.setAttribute("role", "status");
  container.replaceChildren(status);
  if (!path || !controls?.liveToggle || mb.sourceKind() !== "filesystem") {
    status.textContent = "Live follow is unavailable for this file.";
    return;
  }

  const toolbar = doc.createElement("div");
  toolbar.className = "log-tail-toolbar";
  const toggle = controls.liveToggle(doc, true);
  const earlierBtn = doc.createElement("button");
  earlierBtn.type = "button";
  earlierBtn.className = "btn-secondary log-tail-earlier";
  earlierBtn.textContent = "Load earlier";
  earlierBtn.hidden = true;
  toolbar.append(toggle, earlierBtn, status);

  const scroller = doc.createElement("div");
  scroller.className = "log-tail-scroll";
  const output = Object.assign(doc.createElement("pre"), { className: "log-tail-output" });
  scroller.append(output);
  container.replaceChildren(toolbar, scroller);

  /** @type {string[]} */
  let rows = [];
  let chars = 0;
  /** @type {string | null} */
  let cursor = null;
  /** @type {string | null} */
  let earlierCursor = null;
  /** @type {string | null} */
  let generation = null;
  let paused = false;
  let active = true;
  let wanted = false;
  let clipped = false;
  let reset = false;
  let loadingEarlier = false;
  /** @type {string | null} */
  let error = null;
  /** @type {"waiting" | "live" | "refused"} */
  let connection = "waiting";
  /** @type {(() => void) | null} */
  let unwatch = null;
  /** @type {AbortController | null} */
  let pending = null;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let retry;
  let retryDelay = FIRST_RETRY_MS;

  const visible = () => active && doc.visibilityState !== "hidden";

  function hasSelectionInside() {
    const sel = doc.getSelection?.();
    if (!sel || sel.isCollapsed || sel.rangeCount === 0) {
      return false;
    }
    const anchor = sel.anchorNode;
    return Boolean(anchor && scroller.contains(anchor));
  }

  function atBottom() {
    return scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <= 4;
  }

  function readingOlder() {
    return (
      (!atBottom() && scroller.scrollHeight > scroller.clientHeight + 4) || hasSelectionInside()
    );
  }

  function canRead() {
    return !signal.aborted && visible() && !paused && !readingOlder();
  }

  function drawStatus() {
    const older = readingOlder();
    const state = paused
      ? "Paused"
      : older
        ? "Paused while reading earlier lines"
        : connection === "live"
          ? "Following file"
          : connection === "refused"
            ? "Watch unavailable"
            : "Live";
    const message = [
      paused || older ? state : (error ?? state),
      reset ? "File replaced or rewritten" : "",
      clipped ? "Showing recent records" : "",
    ]
      .filter(Boolean)
      .join(" · ");
    if (status.textContent !== message) {
      status.textContent = message;
    }
    controls?.setTogglePressed?.(toggle, !paused);
    toggle.dataset.tipText = paused ? "Resume live follow" : "Pause live follow";
    earlierBtn.hidden = !earlierCursor;
    earlierBtn.disabled = loadingEarlier;
  }

  /** @param {FollowPage} page @param {boolean} [isInitial] */
  function append(page, isInitial = false) {
    if (page.reset) {
      reset = true;
      rows = [];
      chars = 0;
      earlierCursor = null;
    }
    if (isInitial || page.reset) {
      earlierCursor = page.earlier_cursor ?? null;
    }
    clipped ||= page.earlier;
    if (page.omitted) {
      rows.push(OMITTED_RECORD);
      chars += OMITTED_RECORD.length;
    }
    for (const row of page.lines) {
      const text = row.text ?? OMITTED_RECORD;
      rows.push(text);
      chars += text.length;
    }
    while (rows.length > RETAINED_LINES || chars > RETAINED_CHARS) {
      chars -= rows.shift()?.length ?? 0;
      clipped = true;
    }
    if (page.reset || page.omitted || page.lines.length) {
      output.textContent = rows.length ? rows.join("\n") : "Waiting for a complete record.";
      scroller.scrollTop = scroller.scrollHeight;
    }
  }

  /** @param {FollowPage} page */
  function prepend(page) {
    if (page.reset) {
      append(page);
      return;
    }
    earlierCursor = page.earlier_cursor ?? null;
    const incoming = page.lines.map((row) => row.text ?? OMITTED_RECORD);
    if (incoming.length === 0) {
      return;
    }
    const prevHeight = scroller.scrollHeight;
    rows = [...incoming, ...rows];
    chars = rows.reduce((sum, item) => sum + item.length, 0);
    while (rows.length > RETAINED_LINES * 2 || chars > RETAINED_CHARS * 2) {
      chars -= rows.pop()?.length ?? 0;
    }
    output.textContent = rows.join("\n");
    scroller.scrollTop += Math.max(0, scroller.scrollHeight - prevHeight);
  }

  function requestPage() {
    wanted = true;
    if (canRead() && !pending && retry === undefined) {
      void read();
    }
  }

  function watch() {
    unwatch ??= mb.watchFile(path, {
      generation,
      onChange: requestPage,
      onState(state) {
        connection = state;
        drawStatus();
      },
    });
  }

  function clearRetry() {
    clearTimeout(retry);
    retry = undefined;
  }

  function scheduleRetry() {
    wanted = true;
    if (canRead()) {
      retry = setTimeout(() => {
        retry = undefined;
        requestPage();
      }, retryDelay);
      retryDelay = Math.min(retryDelay * 2, MAX_RETRY_MS);
    }
  }

  async function read() {
    const controller = new AbortController();
    pending = controller;
    wanted = false;
    try {
      const answer = await mb.fetchPluginData(
        "log-tail",
        "records",
        { path, after: cursor ?? undefined },
        { signal: controller.signal },
      );
      if (controller.signal.aborted) {
        return;
      }
      if (!answer || typeof answer !== "object" || answer.type !== "follow_page") {
        error = "Could not read the file.";
        return;
      }
      const page = /** @type {FollowPage} */ (/** @type {unknown} */ (answer));
      if (!canRead()) {
        wanted = true;
        return;
      }
      const isInitial = cursor === null;
      cursor = page.resume;
      generation = page.generation;
      retryDelay = FIRST_RETRY_MS;
      error = null;
      append(page, isInitial);
      wanted ||= page.more;
      watch();
    } catch (failure) {
      if (controller.signal.aborted) {
        return;
      }
      const failed = /** @type {{status?: number}} */ (failure);
      error = "Could not read the file.";
      if ([404, 409, 429].includes(failed.status ?? 0) || !failed.status || failed.status >= 500) {
        scheduleRetry();
      }
    } finally {
      pending = null;
      if (!signal.aborted) {
        drawStatus();
        if (wanted) {
          requestPage();
        }
      }
    }
  }

  async function loadEarlier() {
    if (!earlierCursor || loadingEarlier || signal.aborted) {
      return;
    }
    loadingEarlier = true;
    paused = true;
    clearRetry();
    pending?.abort();
    drawStatus();
    try {
      const answer = await mb.fetchPluginData(
        "log-tail",
        "records",
        { path, before: earlierCursor },
        { signal },
      );
      if (signal.aborted) {
        return;
      }
      if (answer && typeof answer === "object" && answer.type === "follow_page") {
        const page = /** @type {FollowPage} */ (/** @type {unknown} */ (answer));
        error = null;
        prepend(page);
      }
    } catch (_err) {
      if (!signal.aborted) {
        error = "Could not read earlier lines.";
      }
    } finally {
      loadingEarlier = false;
      if (!signal.aborted) {
        drawStatus();
      }
    }
  }

  function detachWatch() {
    clearRetry();
    pending?.abort();
    unwatch?.();
    unwatch = null;
    connection = "waiting";
  }

  function updateVisibility() {
    if (visible()) {
      requestPage();
    } else {
      detachWatch();
    }
  }

  function readingPositionChanged() {
    if (wanted && canRead()) {
      requestPage();
    }
    drawStatus();
  }

  toggle.addEventListener("click", () => {
    paused = !paused;
    if (paused) {
      clearRetry();
      pending?.abort();
    } else {
      scroller.scrollTop = scroller.scrollHeight;
      requestPage();
    }
    drawStatus();
  });
  earlierBtn.addEventListener("click", () => {
    void loadEarlier();
  });
  scroller.addEventListener("scroll", readingPositionChanged);
  doc.addEventListener("selectionchange", readingPositionChanged);
  doc.addEventListener("visibilitychange", updateVisibility);
  output.textContent = "Waiting for a complete record.";
  const stopActive = mb.viewState.subscribeActive(container, (value) => {
    active = value;
    updateVisibility();
  });
  signal.addEventListener(
    "abort",
    () => {
      detachWatch();
      stopActive();
      scroller.removeEventListener("scroll", readingPositionChanged);
      doc.removeEventListener("selectionchange", readingPositionChanged);
      doc.removeEventListener("visibilitychange", updateVisibility);
    },
    { once: true },
  );
  drawStatus();
}
