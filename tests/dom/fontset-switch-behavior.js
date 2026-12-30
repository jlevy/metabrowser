// Behavioral check for `src/metabrowser/static/fontset-switch.js`.
//
// Runs the production fontset-switch.js inside a lightweight Node VM harness to verify
// monotonically increasing `window.__metabrowserFontEpoch`, `metabrowser:fontset-change`
// CustomEvent dispatch timing (after stylesheet load, or immediately when no stylesheet
// load is pending), superseding-switch race cancellation, and post-pull notification.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const switchSource = fs.readFileSync(
  path.join(repoRoot, "src/metabrowser/static/fontset-switch.js"),
  "utf-8",
);
const failures = [];

function check(label, condition, detail = "") {
  if (!condition) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
}

function flushMicrotasks() {
  return new Promise((resolve) => setImmediate(resolve));
}

function makeLinkNode(initialAttrs = {}) {
  /** @type {Map<string, string>} */
  const attrs = new Map(Object.entries(initialAttrs));
  /** @type {Map<string, Set<() => void>>} */
  const listeners = new Map([
    ["load", new Set()],
    ["error", new Set()],
  ]);
  return {
    parentNode: null,
    nextSibling: null,
    getAttribute(name) {
      return attrs.get(name) ?? null;
    },
    setAttribute(name, value) {
      attrs.set(name, String(value));
    },
    removeAttribute(name) {
      attrs.delete(name);
    },
    addEventListener(type, fn) {
      let set = listeners.get(type);
      if (!set) {
        set = new Set();
        listeners.set(type, set);
      }
      set.add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    fire(type) {
      for (const fn of [...(listeners.get(type) ?? [])]) {
        listeners.get(type)?.delete(fn);
        fn();
      }
    },
  };
}

function makeHarness({
  initialFont = "public",
  initialMathText = null,
  withLink = true,
  withDomTree = false,
  hasMathRender = false,
  pullResponse = null,
  fetchImpl = null,
} = {}) {
  /** @type {Map<string, string>} */
  const rootAttrs = new Map([["data-app-font", initialFont]]);
  if (initialMathText !== null) {
    rootAttrs.set("data-kpress-math-text", initialMathText);
  }
  /** @type {Array<{ type: string, detail: { id: string, epoch: number } }>} */
  const events = [];
  const mathInitCalls = [];
  /** @type {Array<ReturnType<typeof makeLinkNode>>} */
  const headChildren = [];
  const head = {
    children: headChildren,
    insertBefore(node, refNode) {
      const idx = refNode ? headChildren.indexOf(refNode) : -1;
      if (idx === -1) {
        headChildren.push(node);
      } else {
        headChildren.splice(idx, 0, node);
      }
      node.parentNode = head;
      for (let i = 0; i < headChildren.length; i += 1) {
        headChildren[i].nextSibling = headChildren[i + 1] ?? null;
      }
      return node;
    },
    removeChild(node) {
      const idx = headChildren.indexOf(node);
      if (idx !== -1) {
        headChildren.splice(idx, 1);
      }
      node.parentNode = null;
      node.nextSibling = null;
      for (let i = 0; i < headChildren.length; i += 1) {
        headChildren[i].nextSibling = headChildren[i + 1] ?? null;
      }
      return node;
    },
  };
  const createdLinks = [];
  const initialLink = withLink
    ? makeLinkNode({
        id: "app-fontset-css",
        rel: "stylesheet",
        href: `/api/fonts/fontsets/${initialFont}.css?v=v1`,
      })
    : null;
  if (initialLink && withDomTree) {
    head.insertBefore(initialLink, null);
  }
  const link = initialLink;

  const fontSelect = {
    value: initialFont,
    options: [
      { value: "public", defaultSelected: initialFont === "public" },
      { value: "noto", defaultSelected: initialFont === "noto" },
      { value: "hanken", defaultSelected: initialFont === "hanken" },
      { value: "system", defaultSelected: initialFont === "system" },
    ],
    addEventListener() {},
  };

  class FakeCustomEvent {
    constructor(type, init = {}) {
      this.type = type;
      this.detail = init.detail;
    }
  }

  class FakeHTMLSelectElement {}

  const fetchCalls = [];
  const sandbox = {
    Array,
    Map,
    Promise,
    Set,
    console,
    encodeURIComponent,
    decodeURIComponent,
    CustomEvent: FakeCustomEvent,
    HTMLSelectElement: FakeHTMLSelectElement,
    METABROWSER_SETTINGS: {
      FONTSETS: {
        public: {
          id: "public",
          label: "Public",
          status: "cached",
          delivery: "cached",
          etag: "v1",
          cssUrl: "/api/fonts/fontsets/public.css?v=v1",
        },
        noto: {
          id: "noto",
          label: "Noto",
          status: "cached",
          delivery: "cached",
          etag: "n1",
          cssUrl: "/api/fonts/fontsets/noto.css?v=n1",
        },
        hanken: {
          id: "hanken",
          label: "Hanken",
          status: "not_cached",
          delivery: "cached",
          etag: "h1",
          cssUrl: "/api/fonts/fontsets/hanken.css?v=h1",
        },
        system: {
          id: "system",
          label: "System",
          status: "system",
          delivery: "system",
          etag: "s1",
          cssUrl: "/api/fonts/fontsets/system.css?v=s1",
        },
      },
    },
    metabrowser: {
      kpressInitMath(scope, opts) {
        mathInitCalls.push({ scope, opts });
        return Promise.resolve();
      },
    },
    document: {
      cookie: "",
      documentElement: {
        getAttribute(name) {
          return rootAttrs.get(name) ?? null;
        },
        setAttribute(name, value) {
          rootAttrs.set(name, String(value));
        },
        removeAttribute(name) {
          rootAttrs.delete(name);
        },
      },
      ...(withDomTree
        ? {
            createElement(tag) {
              if (tag !== "link") {
                throw new Error(`unexpected tag ${tag}`);
              }
              const node = makeLinkNode();
              createdLinks.push(node);
              return node;
            },
          }
        : {}),
      getElementById(id) {
        if (id === "app-fontset-css") {
          if (withDomTree) {
            return (
              headChildren.find((child) => child.getAttribute("id") === "app-fontset-css") ?? null
            );
          }
          return link;
        }
        if (id === "app-font-select") {
          return fontSelect;
        }
        return null;
      },
      querySelector(selector) {
        if (hasMathRender && selector === ".kpress-math-render") {
          return { className: "kpress-math-render" };
        }
        return null;
      },
    },
    fetch(url, init) {
      fetchCalls.push({ url, init });
      if (fetchImpl) {
        return fetchImpl(url, init);
      }
      if (!pullResponse) {
        return Promise.resolve({ ok: false });
      }
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(pullResponse),
      });
    },
    dispatchEvent(event) {
      events.push({ type: event.type, detail: event.detail });
      return true;
    },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(switchSource, sandbox, { filename: "fontset-switch.js" });
  return {
    createdLinks,
    events,
    fetchCalls,
    headChildren,
    link,
    mathInitCalls,
    rootAttrs,
    sandbox,
  };
}

async function main() {
  // 1. Initial mount with unchanged font emits no spurious fontset-change event.
  const h1 = makeHarness({ initialFont: "public" });
  await flushMicrotasks();
  check(
    "mount on unchanged font emits zero events",
    h1.events.length === 0,
    JSON.stringify(h1.events),
  );

  // 2. Switching public -> noto bumps epoch and waits for stylesheet load before dispatching.
  h1.sandbox.applyInterfaceFont("noto", true);
  check("epoch incremented to 1 on switch", h1.sandbox.__metabrowserFontEpoch === 1);
  check(
    "event waits until stylesheet load fires",
    h1.events.length === 0,
    JSON.stringify(h1.events),
  );
  h1.link.fire("load");
  await flushMicrotasks();
  check(
    "event dispatches with id and epoch once stylesheet finishes loading",
    h1.events.length === 1 &&
      h1.events[0].type === "metabrowser:fontset-change" &&
      h1.events[0].detail.id === "noto" &&
      h1.events[0].detail.epoch === 1,
    JSON.stringify(h1.events),
  );

  // 3. Re-applying the already-active fontset is a no-op (no epoch bump, no event).
  h1.sandbox.applyInterfaceFont("noto", false);
  await flushMicrotasks();
  check("no-op reapply keeps epoch at 1", h1.sandbox.__metabrowserFontEpoch === 1);
  check("no-op reapply dispatches no extra event", h1.events.length === 1);

  // 4. Superseding rapid switch cancels stale pending dispatch and emits only the latest font.
  h1.sandbox.applyInterfaceFont("public", true);
  h1.sandbox.applyInterfaceFont("system", true);
  check("rapid double switch advances epoch to 3", h1.sandbox.__metabrowserFontEpoch === 3);
  check(
    "system sets data-kpress-math-text=katex",
    h1.rootAttrs.get("data-kpress-math-text") === "katex",
  );
  h1.link.fire("load");
  await flushMicrotasks();
  check(
    "only the latest superseding switch dispatches fontset-change",
    h1.events.length === 2 &&
      h1.events[1].detail.id === "system" &&
      h1.events[1].detail.epoch === 3,
    JSON.stringify(h1.events),
  );

  // 5. Without #app-fontset-css link, switching dispatches immediately without hanging.
  const h2 = makeHarness({ initialFont: "public", withLink: false });
  h2.sandbox.applyInterfaceFont("system", true);
  check(
    "switch without stylesheet link dispatches synchronously",
    h2.events.length === 1 &&
      h2.events[0].type === "metabrowser:fontset-change" &&
      h2.events[0].detail.id === "system" &&
      h2.events[0].detail.epoch === 1,
    JSON.stringify(h2.events),
  );

  // 6. Switching to an uncached font triggers pullFontset and dispatches again after new CSS loads.
  const h3 = makeHarness({
    initialFont: "public",
    pullResponse: {
      fontset: {
        id: "hanken",
        label: "Hanken",
        status: "cached",
        delivery: "cached",
        etag: "h2",
        cssUrl: "/api/fonts/fontsets/hanken.css?v=h2",
      },
    },
  });
  h3.sandbox.applyInterfaceFont("hanken", true);
  h3.link.fire("load");
  await flushMicrotasks();
  // Pull finished and swapped stylesheet to ?v=h2; fire its load event too.
  h3.link.fire("load");
  await flushMicrotasks();
  check(
    "pull completion bumps epoch and dispatches updated fontset-change",
    h3.fetchCalls.length === 1 &&
      h3.events.length >= 1 &&
      h3.events[h3.events.length - 1].detail.id === "hanken" &&
      h3.events[h3.events.length - 1].detail.epoch === h3.sandbox.__metabrowserFontEpoch &&
      h3.sandbox.__metabrowserFontEpoch === 2,
    JSON.stringify({ events: h3.events, epoch: h3.sandbox.__metabrowserFontEpoch }),
  );
  check(
    "pull completion mirrors updated metadata into METABROWSER_SETTINGS.FONTSETS",
    h3.sandbox.METABROWSER_SETTINGS.FONTSETS.hanken.etag === "h2",
    JSON.stringify(h3.sandbox.METABROWSER_SETTINGS.FONTSETS.hanken),
  );

  // 7. Interleaved prose-font __metabrowserFontEpoch bump mid-load does not drop fontset-change.
  const h4 = makeHarness({ initialFont: "public" });
  h4.sandbox.applyInterfaceFont("noto", true);
  // Simulate app.js:applyProseFont() bumping the shared epoch while noto.css is still loading.
  h4.sandbox.__metabrowserFontEpoch += 1;
  h4.link.fire("load");
  await flushMicrotasks();
  check(
    "prose-font epoch bump mid-load does not suppress metabrowser:fontset-change",
    h4.events.length === 1 && h4.events[0].detail.id === "noto" && h4.events[0].detail.epoch === 2,
    JSON.stringify(h4.events),
  );

  // 8. Rapid switch cancels stale refreshRenderedMath and invokes kpressInitMath only for latest.
  const h5 = makeHarness({ initialFont: "public", hasMathRender: true });
  await flushMicrotasks();
  check(
    "mount on unchanged font does not invoke kpressInitMath",
    h5.mathInitCalls.length === 0,
    JSON.stringify(h5.mathInitCalls.length),
  );
  h5.sandbox.applyInterfaceFont("noto", true);
  h5.sandbox.applyInterfaceFont("system", true);
  await flushMicrotasks();
  check(
    "cancelled first switch does not trigger premature kpressInitMath",
    h5.mathInitCalls.length === 0,
    JSON.stringify(h5.mathInitCalls.length),
  );
  h5.link.fire("load");
  await flushMicrotasks();
  check(
    "only the surviving switch invokes kpressInitMath once settled",
    h5.mathInitCalls.length === 1,
    JSON.stringify(h5.mathInitCalls.length),
  );

  // 9. Fresh <link> swap ignores queued load events on a superseded link and cleans up on revert.
  const h6 = makeHarness({ initialFont: "public", withDomTree: true });
  h6.sandbox.applyInterfaceFont("noto", true);
  const notoLink = h6.createdLinks[0];
  h6.sandbox.applyInterfaceFont("system", true);
  const systemLink = h6.createdLinks[1];
  check(
    "superseded link is removed immediately on replacement switch",
    !h6.headChildren.includes(notoLink) && h6.headChildren.includes(systemLink),
  );
  // Stale queued load on superseded notoLink cannot prematurely settle systemLink.
  notoLink.fire("load");
  await flushMicrotasks();
  check(
    "stale load on superseded link emits no event",
    h6.events.length === 0,
    JSON.stringify(h6.events),
  );
  systemLink.fire("load");
  await flushMicrotasks();
  check(
    "surviving link takes #app-fontset-css, removes prior link, and dispatches event",
    h6.events.length === 1 &&
      h6.events[0].detail.id === "system" &&
      h6.headChildren.length === 1 &&
      h6.headChildren[0] === systemLink &&
      systemLink.getAttribute("id") === "app-fontset-css",
    JSON.stringify({ events: h6.events, headCount: h6.headChildren.length }),
  );
  // Switching away (system -> noto) and immediately back (noto -> system) before noto loads
  // cancels notoLink and dispatches system immediately without letting noto clobber #app-fontset-css.
  h6.sandbox.applyInterfaceFont("noto", true);
  const revertedNotoLink = h6.createdLinks[2];
  h6.sandbox.applyInterfaceFont("system", true);
  await flushMicrotasks();
  revertedNotoLink.fire("load");
  await flushMicrotasks();
  check(
    "switching back to already-loaded link cancels pending link and keeps active id",
    h6.events.length === 2 &&
      h6.events[1].detail.id === "system" &&
      h6.headChildren.length === 1 &&
      h6.headChildren[0] === systemLink,
    JSON.stringify({ events: h6.events, headCount: h6.headChildren.length }),
  );

  // 10. Mount hydration preserves kpress-math.js offline data-kpress-math-text="katex".
  const h7 = makeHarness({
    initialFont: "public",
    initialMathText: "katex",
    hasMathRender: true,
  });
  await flushMicrotasks();
  check(
    "mount hydration preserves offline data-kpress-math-text=katex with zero events or math re-renders",
    h7.rootAttrs.get("data-kpress-math-text") === "katex" &&
      h7.events.length === 0 &&
      h7.mathInitCalls.length === 0 &&
      !h7.sandbox.__metabrowserFontEpoch,
    JSON.stringify({
      mathText: h7.rootAttrs.get("data-kpress-math-text"),
      events: h7.events,
      mathCalls: h7.mathInitCalls.length,
    }),
  );

  // 11. Synchronous fetch throw inside pullFontset does not poison inflightPulls; retry succeeds.
  let attempt = 0;
  const h8 = makeHarness({
    initialFont: "public",
    fetchImpl() {
      attempt += 1;
      if (attempt === 1) {
        throw new Error("sync network failure");
      }
      return Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve({
            fontset: {
              id: "hanken",
              label: "Hanken",
              status: "cached",
              delivery: "cached",
              etag: "h3",
              cssUrl: "/api/fonts/fontsets/hanken.css?v=h3",
            },
          }),
      });
    },
  });
  h8.sandbox.applyInterfaceFont("hanken", true);
  h8.link.fire("load");
  await flushMicrotasks();
  await flushMicrotasks();
  // Retry should invoke fetch a second time (proving inflightPulls was cleaned up).
  h8.sandbox.applyInterfaceFont("hanken", true);
  await flushMicrotasks();
  await flushMicrotasks();
  h8.link.fire("load");
  await flushMicrotasks();
  check(
    "sync fetch throw clears inflightPulls so retry completes pull and dispatches event",
    attempt === 2 &&
      h8.sandbox.METABROWSER_SETTINGS.FONTSETS.hanken.etag === "h3" &&
      h8.events[h8.events.length - 1].detail.id === "hanken",
    JSON.stringify({ attempt, events: h8.events }),
  );
}

main()
  .catch((error) => {
    failures.push(`fontset-switch session threw: ${error?.stack || error}`);
  })
  .then(() => {
    if (failures.length > 0) {
      console.error(failures.join("\n"));
      process.exitCode = 1;
    } else {
      console.log("OK fontset-switch");
    }
  });
