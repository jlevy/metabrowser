/** @typedef {{start: number, end: number, text: string | null}} FollowLine */
/** @typedef {{type: "follow_page", generation: string, cursor: string, lines: FollowLine[],
 *   more: boolean, earlier: boolean, reset: boolean, omitted: boolean}} FollowPage */

// Retain one bounded page of rendered text, the same working set as the reader.
const RETAINED_LINES = 200;
const RETAINED_CHARS = 256 * 1024;
const OMITTED_RECORD = "… oversize record omitted …";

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

  /** @type {string | null} */
  let cursor = null;
  /** @type {MetabrowserFileWatchState} */
  let connection = "waiting";
  /** @type {string | null} */
  let error = null;
  /** @type {string[]} */
  let rows = [];
  let running = false;
  let wanted = false;
  let paused = false;
  let clipped = false;
  let reset = false;
  let chars = 0;
  /** @type {(() => void) | null} */
  let unwatch = null;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let retry;

  function drawStatus() {
    const state = paused
      ? "Paused"
      : connection === "live"
        ? "Following file"
        : connection === "refused"
          ? "Watch unavailable"
          : "Connecting to file";
    status.textContent = [
      error ?? state,
      reset ? "File replaced or rewritten" : "",
      clipped ? "Showing recent records" : "",
    ]
      .filter(Boolean)
      .join(" · ");
    toggle?.setAttribute("aria-pressed", String(!paused));
    if (toggle) {
      toggle.dataset.tipText = paused ? "Resume live follow" : "Pause live follow";
    }
  }

  /** @param {FollowPage} page */
  function append(page) {
    const atEnd = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 4;
    if (page.reset) {
      reset = true;
      rows = [];
      chars = 0;
    }
    clipped ||= page.earlier;
    for (const row of page.lines) {
      const text = row.text ?? OMITTED_RECORD;
      rows.push(text);
      chars += text.length;
    }
    if (page.omitted) {
      rows.push(OMITTED_RECORD);
      chars += OMITTED_RECORD.length;
    }
    while (rows.length > RETAINED_LINES || chars > RETAINED_CHARS) {
      chars -= rows.shift()?.length ?? 0;
      clipped = true;
    }
    if (page.reset || page.omitted || page.lines.length) {
      output.textContent = rows.length ? rows.join("\n") : "Waiting for a complete record.";
      if (atEnd) {
        scroller.scrollTop = scroller.scrollHeight;
      }
    }
  }

  function requestPage() {
    wanted = true;
    if (!paused && !running && !retry && !signal.aborted) {
      void read();
    }
  }

  /** @param {string | null} generation */
  function watch(generation) {
    unwatch ??= mb.watchFile(path, {
      generation,
      onChange: requestPage,
      onState(state) {
        connection = state;
        drawStatus();
      },
    });
  }

  async function read() {
    running = true;
    wanted = false;
    try {
      const answer = await mb.fetchPluginData(
        "log-tail",
        "records",
        { path, after: cursor ?? undefined },
        { signal },
      );
      if (signal.aborted) {
        return;
      }
      if (answer.type !== "follow_page") {
        error = "Could not read the file.";
        return;
      }
      const page = /** @type {FollowPage} */ (/** @type {unknown} */ (answer));
      if (paused) {
        wanted = true;
        return;
      }
      cursor = page.cursor;
      error = null;
      append(page);
      wanted ||= page.more;
      watch(page.generation);
    } catch (failure) {
      if (signal.aborted) {
        return;
      }
      const failed = /** @type {{status?: number}} */ (failure);
      if (failed.status === 409) {
        retry = setTimeout(() => {
          retry = undefined;
          requestPage();
        }, 250);
      } else {
        error = "Could not read the file.";
        if (failed.status === 404) {
          watch(null);
        }
      }
    } finally {
      running = false;
      if (!signal.aborted) {
        drawStatus();
        if (wanted) {
          requestPage();
        }
      }
    }
  }

  toggle.addEventListener("click", () => {
    paused = !paused;
    drawStatus();
    if (!paused) {
      requestPage();
    }
  });
  signal.addEventListener(
    "abort",
    () => {
      clearTimeout(retry);
      unwatch?.();
    },
    { once: true },
  );
  output.textContent = "Waiting for a complete record.";
  drawStatus();
  requestPage();
}
