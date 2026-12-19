// Lifecycle contracts for the binary plugin's Bytes view.
//
// Same shape as markdown-mount-behavior.js: import the renderer module, drive
// it with a fake SDK and container doubles, and assert mount, append,
// restart-on-change, disposal, and every error state without a DOM.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const repoRoot = path.resolve(process.argv[2]);
const failures = [];

// bytes-view.js imports a sibling module, which a data-URL import cannot
// resolve. Link real files through vm modules, the same way load-plugins.js
// does, and share the host's intrinsics so values cross the boundary with
// their identities intact.
const context = vm.createContext({
  AbortController,
  Array,
  Error,
  JSON,
  Math,
  Number,
  Object,
  Promise,
  String,
  TypeError,
  Uint8Array,
  atob,
  clearTimeout,
  console,
  queueMicrotask,
  setTimeout,
});

const moduleCache = new Map();

async function moduleFor(filepath) {
  const resolved = path.resolve(filepath);
  const cached = moduleCache.get(resolved);
  if (cached) {
    return cached;
  }
  const module = new vm.SourceTextModule(fs.readFileSync(resolved, "utf-8"), {
    context,
    identifier: resolved,
  });
  moduleCache.set(resolved, module);
  await module.link((specifier, referencing) =>
    moduleFor(path.resolve(path.dirname(referencing.identifier), specifier)),
  );
  return module;
}

async function importModule(relativePath) {
  const module = await moduleFor(path.join(repoRoot, relativePath));
  await module.evaluate();
  return module.namespace;
}

function check(name, condition, detail = "failed") {
  if (!condition) {
    failures.push(`${name}: ${detail}`);
  }
}

function makeElement(selector) {
  const classes = new Set();
  let html = "";
  let children = [];
  return {
    selector,
    get innerHTML() {
      return html;
    },
    set innerHTML(value) {
      html = value;
      children = value ? [{}] : [];
    },
    get firstChild() {
      return children[0] ?? null;
    },
    textContent: "",
    hidden: false,
    listeners: [],
    // The view marks the surface with the tone its unwrapped text should take,
    // so the double has to model class state, not just markup.
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      contains: (name) => classes.has(name),
      toggle(name, force) {
        const on = force === undefined ? !classes.has(name) : Boolean(force);
        if (on) {
          classes.add(name);
        } else {
          classes.delete(name);
        }
        return on;
      },
    },
    addEventListener(type, fn) {
      if (type === "click") {
        this.listeners.push(fn);
      }
    },
    insertAdjacentHTML(_position, addition) {
      html += addition;
      children.push({});
    },
    click() {
      for (const fn of this.listeners.slice()) {
        fn();
      }
    },
  };
}

/** A container whose element identities reset each time innerHTML is written. */
function makeContainer(decorateElement = () => {}) {
  let elements = new Map();
  let html = "";
  return {
    get innerHTML() {
      return html;
    },
    set innerHTML(value) {
      html = value;
      elements = new Map();
    },
    // The view mounts one Load more control at each end of the content, so it
    // asks for all of them rather than the first. Both accessors resolve to
    // the same element objects, or a listener attached through one would be
    // invisible to a click delivered through the other.
    querySelectorAll(selector) {
      const occurrences = html.split(`class="btn ${selector.slice(1)}"`).length - 1;
      const count = occurrences || (html.includes(selector.slice(1)) ? 1 : 0);
      return Array.from({ length: count }, (_unused, index) => {
        const key = `${selector}#${index}`;
        if (!elements.has(key)) {
          const element = makeElement(key);
          decorateElement(element, selector);
          elements.set(key, element);
        }
        return elements.get(key);
      });
    },
    querySelector(selector) {
      // The double is permissive: any selector the renderer asks for is
      // present only if the painted markup mentions its class.
      return this.querySelectorAll(selector)[0] ?? null;
    },
  };
}

function base64(bytes) {
  return Buffer.from(Uint8Array.from(bytes)).toString("base64");
}

function chunkEnvelope(overrides) {
  return {
    type: "binary_chunk",
    path: "a.bin",
    offset: 0,
    bytes_read: 4,
    next_offset: 4,
    logical_size: 8,
    max_preview_bytes: 20971520,
    has_more: true,
    mtime_hash: "hash-1",
    content_base64: base64([0x41, 0x42, 0xff, 0x00]),
    ...overrides,
  };
}

function makeSdk() {
  const requests = [];
  return {
    requests,
    mb: {
      escapeHtml: (value) =>
        String(value)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;"),
      formatSize: (bytes) => `${bytes} B`,
      partialNoticeHtml: createSdkSandbox().metabrowser.partialNoticeHtml,
      fetchPluginData(plugin, route, params, options) {
        return new Promise((resolve, reject) => {
          requests.push({ plugin, route, params, options, resolve, reject });
        });
      },
    },
  };
}

function settle() {
  return new Promise((resolve) => setImmediate(resolve));
}

function contentOf(container) {
  const node = container.querySelector(".binary-bytes-content");
  return node ? node.innerHTML : "";
}

(async () => {
  const { DEFAULT_ACCENT_RUN_BUDGET } = await importModule(
    "src/metabrowser/builtin_plugins/binary/byte-format.js",
  );
  const { mountBytesView, renderChunkState, decodeBase64, measureSurface } = await importModule(
    "src/metabrowser/builtin_plugins/binary/bytes-view.js",
  );

  // ── Measurement degrades rather than throwing ───────────────────
  const fallback = measureSurface(null);
  check(
    "an unmeasurable surface falls back to fixed metrics",
    fallback.charsPerLine > 0 && fallback.lineHeightPx > 0,
    JSON.stringify(fallback),
  );

  // ── Decoding ────────────────────────────────────────────────────
  const decoded = decodeBase64(base64([0, 1, 254, 255]));
  check("base64 decodes to a byte array", decoded instanceof Uint8Array, String(decoded));
  check(
    "base64 decodes every byte value exactly",
    Array.from(decoded).join(",") === "0,1,254,255",
    Array.from(decoded).join(","),
  );

  // ── First mount ─────────────────────────────────────────────────
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    check("the first mount issues one request", requests.length === 1, String(requests.length));
    check("the first request starts at offset zero", requests[0].params.offset === 0);
    check("the first request names the file", requests[0].params.path === "a.bin");
    requests[0].resolve(chunkEnvelope({}));
    const handle = await mounted;
    check(
      "the decoded chunk is painted",
      contentOf(container).includes("AB"),
      contentOf(container),
    );
    check(
      "high bytes render as hex tokens",
      contentOf(container).includes("‹FF›"),
      contentOf(container),
    );
    check(
      "control bytes render as hex codes, not Control Pictures",
      contentOf(container).includes("‹00›") && !/[␀-␿]/.test(contentOf(container)),
      contentOf(container),
    );
    check("a handle with dispose is returned", typeof handle.dispose === "function");

    // ── Load more appends ─────────────────────────────────────────
    const before = contentOf(container);
    container.querySelector(".metabrowser-load-more").click();
    check("load more issues a second request", requests.length === 2, String(requests.length));
    check(
      "load more resumes at next_offset",
      requests[1].params.offset === 4,
      String(requests[1].params.offset),
    );
    requests[1].resolve(
      chunkEnvelope({
        offset: 4,
        next_offset: 8,
        has_more: false,
        content_base64: base64([0x43, 0x44, 0x45, 0x46]),
      }),
    );
    await settle();
    const after = contentOf(container);
    check("mounted bytes are not re-rendered", after.startsWith(before), after);
    check("the appended chunk is visible", after.includes("CDEF"), after);
    // Each chunk is its own content-visibility block. Appending into one
    // shared surface is what made repeated Load more degrade quadratically:
    // every append relaid out everything already mounted.
    check(
      "each loaded chunk becomes its own block",
      (after.match(/class="binary-bytes-block"/g) || []).length === 2,
      after.slice(0, 200),
    );
    check(
      "each block declares an intrinsic size so the scrollbar stays honest",
      (after.match(/contain-intrinsic-size/g) || []).length === 2,
      after.slice(0, 200),
    );
    // The notice is what hides, taking its control with it: a box announcing
    // a partial file over a complete one is the failure worth guarding.
    check(
      "the exhausted notice is hidden",
      container.querySelector(".binary-bytes-notice").hidden === true,
    );
    handle.dispose();
  }

  // ── Resize preserves the DOM until its line geometry changes ───
  //
  // A first ResizeObserver notification is not necessarily a change from
  // the geometry used to mount the bytes. It can be, though, so exercise
  // both cases through a normal mount and the real measurement helper.
  for (const firstWidth of [640, 320]) {
    const geometry = { width: 640, lineHeight: 20 };
    const timers = new Map();
    let nextTimer = 0;
    let observer;
    Object.assign(context, {
      document: {
        createElement: () => ({
          style: {},
          setAttribute() {},
          getBoundingClientRect: () => ({ width: 800 }), // 100 glyphs, 8 px each.
          remove() {},
        }),
      },
      getComputedStyle: () => ({ lineHeight: String(geometry.lineHeight), fontSize: "16" }),
      ResizeObserver: class {
        constructor(callback) {
          this.callback = callback;
          observer = this;
        }
        observe(target) {
          this.target = target;
        }
        disconnect() {
          this.target = null;
        }
      },
      setTimeout(callback) {
        const id = ++nextTimer;
        timers.set(id, callback);
        return id;
      },
      clearTimeout: (id) => timers.delete(id),
    });
    const notify = () => observer.callback([{ contentRect: { width: geometry.width } }]);
    const flush = () => {
      const pending = [...timers.values()];
      timers.clear();
      for (const callback of pending) {
        callback();
      }
    };
    try {
      const { mb, requests } = makeSdk();
      const container = makeContainer((element, selector) => {
        if (selector === ".binary-bytes-content") {
          Object.defineProperty(element, "clientWidth", { get: () => geometry.width });
          element.appendChild = () => {};
        }
      });
      const text = "0123456789".repeat(20);
      const mounted = mountBytesView(container, { path: "a.bin" }, mb);
      requests[0].resolve(chunkEnvelope({ content_base64: Buffer.from(text).toString("base64") }));
      const handle = await mounted;
      const content = container.querySelector(".binary-bytes-content");
      const firstChild = content.firstChild;
      const initialHtml = content.innerHTML;
      check("normal mount observes its container", observer.target === container);
      geometry.width = firstWidth;
      notify();
      check("resize waits for the debounce", content.firstChild === firstChild);
      flush();
      check(
        "the first resize only replaces content if its geometry changed",
        firstWidth === 640
          ? content.firstChild === firstChild && content.innerHTML === initialHtml
          : content.firstChild !== firstChild && content.innerHTML !== initialHtml,
      );

      const settledChild = content.firstChild;
      geometry.width += 2; // A measured width change that fits the same number of columns.
      notify();
      notify();
      flush();
      check("equivalent line geometry keeps the original DOM", content.firstChild === settledChild);

      const beforeNarrow = content.innerHTML;
      geometry.width = firstWidth - 10;
      notify();
      geometry.width = firstWidth / 2;
      notify();
      check("successive resizes share one pending rebuild", timers.size === 1);
      check("pending resizes leave content intact", content.firstChild === settledChild);
      flush();
      check("a narrower pane replaces the old blocks", content.firstChild !== settledChild);
      check(
        "a narrower pane breaks more lines and keeps every loaded byte",
        content.innerHTML.split("\n").length > beforeNarrow.split("\n").length &&
          content.innerHTML.replace(/<[^>]*>|\n/g, "") === text,
        content.innerHTML,
      );
      const beforeHeight = content.innerHTML;
      geometry.lineHeight = 24;
      geometry.width += 2;
      notify();
      flush();
      check(
        "a new line height updates block size without changing line breaks",
        content.innerHTML !== beforeHeight &&
          content.innerHTML.split("\n").length === beforeHeight.split("\n").length &&
          content.innerHTML.replace(/<[^>]*>|\n/g, "") === text,
      );
      check("resize uses retained bytes without refetching", requests.length === 1);

      const beforeDispose = content.firstChild;
      geometry.width /= 2;
      notify();
      handle.dispose();
      check(
        "disposal cancels the pending resize and observer",
        timers.size === 0 && !observer.target,
      );
      flush();
      check("disposal leaves the mounted DOM untouched", content.firstChild === beforeDispose);
    } finally {
      delete context.document;
      delete context.getComputedStyle;
      delete context.ResizeObserver;
      context.setTimeout = setTimeout;
      context.clearTimeout = clearTimeout;
    }
  }

  // ── A Load more control at each end ─────────────────────────────
  //
  // The header control scrolls away, so a reader who reaches the end of the
  // loaded bytes had no way to ask for more without scrolling back up.
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    requests[0].resolve(chunkEnvelope({}));
    await mounted;

    const markup = container.innerHTML;
    check(
      "a control is mounted above and below the content",
      markup.indexOf('data-position="top"') < markup.indexOf("binary-bytes-content") &&
        markup.indexOf("binary-bytes-content") < markup.indexOf('data-position="bottom"'),
      markup,
    );
    check(
      "both controls are found together",
      container.querySelectorAll(".metabrowser-load-more").length === 2,
      String(container.querySelectorAll(".metabrowser-load-more").length),
    );

    // The trailing control must actually load, not just look like the header.
    const buttons = container.querySelectorAll(".metabrowser-load-more");
    buttons[1].click();
    check(
      "the trailing control loads the next chunk",
      requests.length === 2 && requests[1].params.offset === 4,
      String(requests.length),
    );
    requests[1].resolve(chunkEnvelope({ offset: 4, next_offset: 8, has_more: false }));
    await settle();
    check(
      "both notices retire together when nothing remains",
      container.querySelectorAll(".binary-bytes-notice").every((n) => n.hidden === true),
      JSON.stringify(container.querySelectorAll(".binary-bytes-notice").map((n) => n.hidden)),
    );
  }

  // ── A file larger than the preview cap ──────────────────────────
  //
  // The server used to refuse these outright, so the view existed for binaries
  // and declined the large ones with nothing to look at. It now serves a
  // capped prefix, and the view has to distinguish "that was the whole file"
  // from "that is all you get" — both have no Load more.
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "big.bin" }, mb);
    requests[0].resolve(
      chunkEnvelope({ next_offset: 4, logical_size: 999, has_more: true, preview_limited: true }),
    );
    await mounted;
    check(
      "a capped file still opens with its first chunk",
      contentOf(container).includes("AB"),
      contentOf(container),
    );

    container.querySelectorAll(".metabrowser-load-more")[0].click();
    requests[1].resolve(
      chunkEnvelope({
        offset: 4,
        next_offset: 8,
        logical_size: 999,
        has_more: false,
        preview_limited: true,
      }),
    );
    await settle();

    check(
      "the notice stays once loading stops at the cap",
      container.querySelectorAll(".binary-bytes-notice").every((n) => n.hidden === false),
      JSON.stringify(container.querySelectorAll(".binary-bytes-notice").map((n) => n.hidden)),
    );
    check(
      "it says the limit was reached, not that the file ended",
      container
        .querySelectorAll(".partial-notice-label")
        .every((l) => l.textContent === "Preview limit reached."),
      JSON.stringify(container.querySelectorAll(".partial-notice-label").map((l) => l.textContent)),
    );
    check(
      "no control is offered, because nothing more is coming",
      container.querySelectorAll(".metabrowser-load-more").every((b) => b.hidden === true),
      JSON.stringify(container.querySelectorAll(".metabrowser-load-more").map((b) => b.hidden)),
    );
  }

  // ── A file that simply finishes ─────────────────────────────────
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    requests[0].resolve(chunkEnvelope({ next_offset: 8, has_more: false, preview_limited: false }));
    await mounted;
    check(
      "a complete file shows no notice at all",
      container.querySelectorAll(".binary-bytes-notice").every((n) => n.hidden === true),
      JSON.stringify(container.querySelectorAll(".binary-bytes-notice").map((n) => n.hidden)),
    );
  }

  // ── Load more does not race itself ──────────────────────────────
  //
  // next_offset only advances when a response lands, so repeated clicks
  // during one open request used to re-request the same window and append it
  // once per click — the same bytes duplicated in the DOM, and duplicated
  // again for find-in-page and select-all.
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    requests[0].resolve(chunkEnvelope({ content_base64: base64([0x41, 0x42, 0x43, 0x44]) }));
    await mounted;

    const more = container.querySelector(".metabrowser-load-more");
    more.click();
    more.click();
    more.click();
    check(
      "clicks during an open request issue no further requests",
      requests.length === 2,
      String(requests.length),
    );

    requests[1].resolve(
      chunkEnvelope({
        offset: 4,
        next_offset: 8,
        has_more: false,
        content_base64: base64([0x45, 0x46, 0x47, 0x48]),
      }),
    );
    await settle();
    const painted = contentOf(container);
    check("the chunk is appended exactly once", painted.split("EFGH").length - 1 === 1, painted);
    check(
      "each loaded chunk is still one block",
      (painted.match(/class="binary-bytes-block"/g) || []).length === 2,
      painted,
    );

    // A click after the request settles is a normal request again, not a
    // permanently wedged control.
    const { mb: mb2, requests: requests2 } = makeSdk();
    const container2 = makeContainer();
    const mounted2 = mountBytesView(container2, { path: "b.bin" }, mb2);
    requests2[0].resolve(chunkEnvelope({}));
    await mounted2;
    container2.querySelector(".metabrowser-load-more").click();
    await settle();
    check(
      "the guard clears once a request settles",
      requests2.length === 2,
      String(requests2.length),
    );
  }

  // ── The accent is one decision for the whole view ───────────────
  //
  // The budget used to be spent per chunk and mid-render: the first N runs
  // were colored and everything after them was not, so a file's treatment
  // changed partway down and read as a rendering fault. The decision is now
  // made against everything mounted, and withdrawing it re-renders what is
  // already there.
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    // Affordable first chunk: readable text around one code byte, so the
    // accented rendering is observable rather than vacuously absent.
    const calm = base64([0x41, 0x42, 0xff, 0x43]);
    // Second chunk alternates every byte, so its run count is its length.
    // Sized from the constant so raising the budget cannot quietly turn this
    // into a test that no longer reaches the branch it is here to cover.
    const churn = [];
    for (let i = 0; i < DEFAULT_ACCENT_RUN_BUDGET + 1000; i += 1) {
      churn.push(i % 2 === 0 ? 0x41 : 0xff);
    }
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    requests[0].resolve(chunkEnvelope({ content_base64: calm }));
    await mounted;
    check(
      "an affordable first chunk is accented",
      contentOf(container).includes('<span class="binary-byte-code">') &&
        container.querySelector(".binary-bytes-note").hidden === true,
      contentOf(container),
    );

    container.querySelector(".metabrowser-load-more").click();
    requests[1].resolve(
      chunkEnvelope({
        offset: 4,
        next_offset: 4 + churn.length,
        logical_size: 4 + churn.length,
        has_more: false,
        content_base64: base64(churn),
      }),
    );
    await settle();
    const painted = contentOf(container);
    check(
      "blowing the budget withdraws the accent everywhere, not below a line",
      !painted.includes("binary-byte-code"),
      painted.slice(0, 200),
    );
    check(
      "the first chunk's bytes survive the re-render",
      painted.includes("AB‹FF›C"),
      painted.slice(0, 200),
    );
    check(
      "the surface is told to default to the code tone",
      container.querySelector(".binary-bytes-content").classList.contains("binary-bytes-plain"),
    );
    check(
      "the withdrawal is stated to the reader",
      container.querySelector(".binary-bytes-note").hidden === false,
    );
  }

  // ── File replaced between chunks ────────────────────────────────
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    requests[0].resolve(chunkEnvelope({ content_base64: base64([0x41, 0x41, 0x41, 0x41]) }));
    await mounted;
    container.querySelector(".metabrowser-load-more").click();
    requests[1].resolve(
      chunkEnvelope({
        offset: 4,
        mtime_hash: "hash-2",
        has_more: false,
        content_base64: base64([0x5a, 0x5a, 0x5a, 0x5a]),
      }),
    );
    await settle();
    check("a changed file restarts at byte zero", requests.length === 3, String(requests.length));
    check("the restart requests offset zero", requests[2].params.offset === 0);
    check(
      "bytes from the previous version are discarded",
      !contentOf(container).includes("AAAA"),
      contentOf(container),
    );
  }

  // ── Loading placeholder ─────────────────────────────────────────
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    check(
      "a placeholder is painted before the first chunk arrives",
      container.innerHTML.includes("mb-delayed-loading"),
      container.innerHTML,
    );
    const raced = await Promise.race([mounted, Promise.resolve("pending")]);
    check("the mount stays pending until its request settles", raced === "pending");
    requests[0].resolve(chunkEnvelope({}));
    (await mounted).dispose();
  }

  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const controller = new AbortController();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb, {
      signal: controller.signal,
    });
    controller.abort();
    requests[0].resolve(chunkEnvelope({ content_base64: base64([0x5a, 0x5a, 0x5a, 0x5a]) }));
    const handle = await mounted;
    check(
      "a late completion after an external abort paints nothing",
      !contentOf(container).includes("ZZZZ"),
      contentOf(container),
    );
    handle.dispose();
  }

  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    requests[0].resolve(chunkEnvelope({}));
    const handle = await mounted;
    container.querySelector(".metabrowser-load-more").click();
    const pendingSignal = requests[1].options.signal;
    handle.dispose();
    check("dispose aborts the in-flight request", pendingSignal.aborted === true);
    handle.dispose();
    check("dispose is idempotent", true);
    requests[1].resolve(
      chunkEnvelope({ offset: 4, content_base64: base64([0x5a, 0x5a, 0x5a, 0x5a]) }),
    );
    await settle();
    check(
      "a late completion after dispose paints nothing",
      !contentOf(container).includes("ZZZZ"),
      contentOf(container),
    );
  }

  // ── Independent mounts ──────────────────────────────────────────
  {
    const { mb, requests } = makeSdk();
    const first = makeContainer();
    const second = makeContainer();
    const firstMount = mountBytesView(first, { path: "a.bin" }, mb);
    const secondMount = mountBytesView(second, { path: "b.bin" }, mb);
    check("each mount issues its own request", requests.length === 2, String(requests.length));
    requests[1].resolve(
      chunkEnvelope({
        path: "b.bin",
        mtime_hash: "hash-b",
        next_offset: 40,
        content_base64: base64([0x42, 0x42, 0x42, 0x42]),
      }),
    );
    requests[0].resolve(
      chunkEnvelope({ mtime_hash: "hash-a", content_base64: base64([0x41, 0x41, 0x41, 0x41]) }),
    );
    const [firstHandle, secondHandle] = await Promise.all([firstMount, secondMount]);
    check("the first mount paints its own bytes", contentOf(first).includes("AAAA"));
    check("the second mount paints its own bytes", contentOf(second).includes("BBBB"));

    second.querySelector(".metabrowser-load-more").click();
    check(
      "each mount keeps its own offset",
      requests[2].params.offset === 40,
      String(requests[2].params.offset),
    );
    firstHandle.dispose();
    secondHandle.dispose();
  }

  // ── Error states ────────────────────────────────────────────────
  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "big.bin" }, mb);
    const oversize = new Error("fetchPluginData binary/chunk: 413");
    oversize.status = 413;
    oversize.payload = { max_preview_bytes: 1024 };
    requests[0].reject(oversize);
    await mounted;
    check(
      // The cutoff is the answer's (`max_preview_bytes`), not the sentence's.
      "the oversize state says the file is too large",
      container.innerHTML.includes("This file is too large to preview.") &&
        !container.innerHTML.includes("1024 B"),
      container.innerHTML,
    );
    check(
      "the oversize state offers no load control",
      !container.innerHTML.includes("binary-bytes-more"),
      container.innerHTML,
    );
  }

  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "gone.bin" }, mb);
    const missing = new Error("fetchPluginData binary/chunk: 404");
    missing.status = 404;
    requests[0].reject(missing);
    await mounted;
    check(
      "a missing file reports its own state",
      container.innerHTML.includes("no longer available"),
      container.innerHTML,
    );
    check("failure states are announced", container.innerHTML.includes('role="alert"'));
  }

  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin.gz" }, mb);
    const undecodable = new Error("fetchPluginData binary/chunk: 422");
    undecodable.status = 422;
    requests[0].reject(undecodable);
    await mounted;
    check(
      "an undecodable artifact reports decompression",
      container.innerHTML.includes("compressed file could not be read"),
      container.innerHTML,
    );
  }

  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "a.bin" }, mb);
    requests[0].reject(new Error("network down"));
    await mounted;
    check(
      "an unclassified failure still reports a state",
      container.innerHTML.includes("Could not load these bytes."),
      container.innerHTML,
    );
  }

  {
    const { mb, requests } = makeSdk();
    const container = makeContainer();
    const mounted = mountBytesView(container, { path: "empty.bin" }, mb);
    requests[0].resolve(
      chunkEnvelope({
        bytes_read: 0,
        next_offset: 0,
        logical_size: 0,
        has_more: false,
        content_base64: "",
      }),
    );
    await mounted;
    check(
      "an empty file reports an empty state",
      container.innerHTML.includes("This file is empty."),
      container.innerHTML,
    );
  }

  // ── Pure state rendering ────────────────────────────────────────
  {
    const { mb } = makeSdk();
    const loading = renderChunkState({ status: "loading" }, mb);
    check("the loading state defers its placeholder", loading.includes("mb-delayed-loading"));
    // Loading states are shapes, not sentences (design-system.md): a
    // skeleton at line pitch, named only for screen readers.
    check("the loading state draws a skeleton", loading.includes("bytes-loading"), loading);
    check(
      "the loading state names itself for screen readers",
      loading.includes('aria-label="Loading bytes"'),
      loading,
    );
    check("the loading state shows no visible copy", !/>[^<]*\S[^<]*</.test(loading), loading);

    const dense = renderChunkState(
      {
        status: "ready",
        bytesLoaded: 4,
        logicalSize: 8,
        hasMore: true,
        accentDropped: true,
      },
      mb,
    );
    check("a withdrawn accent is stated", dense.includes("Coloring is off"), dense);
    // The note has to be checkable by looking at the screen. "Alternate too
    // often" was true but abstract; two files showing the same byte count
    // behaved differently with nothing on screen to explain which was which.
    check("the note says what the reader can see", dense.includes("almost every character"), dense);
    // The note blames alternation, not the proportion of non-printable bytes:
    // a file of readable strings punctuated by separators trips the budget
    // while being mostly printable, and the old wording called that file
    // "nearly every byte is non-printable".
    check(
      "the note does not claim the file is mostly non-printable",
      !dense.includes("non-printable"),
      dense,
    );
    check(
      "a withdrawn accent tells the surface which tone to default to",
      dense.includes("binary-bytes-content no-highlight binary-bytes-plain"),
      dense,
    );
    // Progress is stated once, in the notice. The view used to carry a second
    // readout strip above it saying the same numbers in a second box.
    check(
      "progress is stated exactly once",
      (dense.match(/partial-notice-readout/g) || []).length === 2 &&
        !dense.includes("binary-bytes-readout"),
      dense,
    );

    const complete = renderChunkState(
      { status: "ready", bytesLoaded: 8, logicalSize: 8, hasMore: false, accentDropped: false },
      mb,
    );
    check("a complete view states no note", !complete.includes("Coloring is off"));
    check(
      "an accented view leaves the surface on its default tone",
      !complete.includes("binary-bytes-plain"),
      complete,
    );

    // Wrapping a large run in CSS is quadratic, so the surface must not offer
    // the browser that job: lines arrive pre-broken into `white-space: pre`.
    check(
      "the surface does not ask CSS to wrap",
      !complete.includes("pre-wrap") && !complete.includes("overflow-wrap"),
      complete,
    );

    // These are bytes, not source. Without the opt-out, highlight.js runs over
    // the block after mount and rewrites the byte runs into hljs token spans.
    check(
      "the byte surface opts out of syntax highlighting",
      complete.includes("binary-bytes-content no-highlight"),
      complete,
    );
    check("the load control is a labelled button primitive", complete.includes('class="btn '));
    check("the load control declares its type", complete.includes('type="button"'));
  }

  if (failures.length) {
    console.error(`binary bytes view FAILURES:\n- ${failures.join("\n- ")}`);
    process.exit(1);
  }
  console.log("binary bytes view OK");
})();
