/** @typedef {{start: number, end: number, text: string | null}} FollowLine */
/** @typedef {{type: "follow_page", generation: string, resume: string, lines: FollowLine[],
 *   more: boolean, earlier: boolean, reset: boolean, omitted: boolean}} FollowPage */

// Retain one bounded page of rendered text, the same working set as the reader.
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
  const status = document.createElement("p");
  status.className = "log-tail-status";
  status.setAttribute("role", "status");
  container.replaceChildren(status);
  if (!path || !controls || mb.sourceKind() !== "filesystem") {
    status.textContent = "Live follow is unavailable for this file.";
    return;
  }

  const toolbar = document.createElement("div");
  toolbar.className = "log-tail-toolbar";
  toolbar.innerHTML = controls.toggleHtml({
    key: "follow",
    label: "Live",
    icon: mb.icons.activity,
    ariaLabel: "Follow live",
    pressed: true,
  });
  const toggle = toolbar.querySelector("button");
  if (!toggle) {
    return;
  }
  toolbar.append(status);
  const output = document.createElement("pre");
  output.className = "log-tail-output";
  output.tabIndex = 0;
  output.setAttribute("aria-label", "Recent log records");
  const scroller = document.createElement("div");
  scroller.className = "log-tail-scroll";
  scroller.append(output);
  container.replaceChildren(toolbar, scroller);

  const doc = container.ownerDocument;
  let active = false;
  /** @type {string | null} */
  let generation = null;
  /** @type {string | null} */
  let cursor = null;
  /** @type {MetabrowserFileWatchState} */
  let connection = "waiting";
  /** @type {string | null} */
  let error = null;
  /** @type {string[]} */
  let rows = [];
  /** @type {AbortController | undefined} */
  let pending;
  let wanted = false;
  let paused = false;
  let clipped = false;
  let reset = false;
  let chars = 0;
  /** @type {(() => void) | null} */
  let unwatch = null;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let retry;
  let retryDelay = FIRST_RETRY_MS;

  function visible() {
    return active && !doc.hidden;
  }

  function readingOlderRecords() {
    const selection = doc.getSelection();
    return (
      scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight > 4 ||
      (selection !== null &&
        !selection.isCollapsed &&
        (output.contains(selection.anchorNode) || output.contains(selection.focusNode)))
    );
  }

  function canRead() {
    return visible() && !signal.aborted && !paused && !readingOlderRecords();
  }

  function drawStatus() {
    const readingOlder = readingOlderRecords();
    const state = paused
      ? "Paused"
      : readingOlder
        ? "Reading older records"
        : connection === "live"
          ? "Following file"
          : connection === "refused"
            ? "Watch unavailable"
            : "Connecting to file";
    const message = [
      paused || readingOlder ? state : (error ?? state),
      reset ? "File replaced or rewritten" : "",
      clipped ? "Showing recent records" : "",
    ]
      .filter(Boolean)
      .join(" · ");
    if (status.textContent !== message) {
      status.textContent = message;
    }
    if (toggle) {
      controls?.setTogglePressed(toggle, !paused);
      toggle.dataset.tipText = paused ? "Resume live follow" : "Pause live follow";
    }
  }

  /** @param {FollowPage} page */
  function append(page) {
    if (page.reset) {
      reset = true;
      rows = [];
      chars = 0;
    }
    clipped ||= page.earlier;
    if (page.omitted) {
      // A suffix began inside a record whose terminator precedes the returned rows.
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
      if (answer.type !== "follow_page") {
        error = "Could not read the file.";
        return;
      }
      const page = /** @type {FollowPage} */ (/** @type {unknown} */ (answer));
      if (!canRead()) {
        wanted = true;
        return;
      }
      cursor = page.resume;
      generation = page.generation;
      retryDelay = FIRST_RETRY_MS;
      error = null;
      append(page);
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
      pending = undefined;
      if (!signal.aborted) {
        drawStatus();
        if (wanted) {
          requestPage();
        }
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
