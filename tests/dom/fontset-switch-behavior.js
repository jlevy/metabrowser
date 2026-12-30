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

function makeHarness({ initialFont = "public", withLink = true, pullResponse = null } = {}) {
  /** @type {Map<string, string>} */
  const rootAttrs = new Map([["data-app-font", initialFont]]);
  /** @type {Array<{ type: string, detail: { id: string, epoch: number } }>} */
  const events = [];
  /** @type {Map<string, Set<() => void>>} */
  const linkListeners = new Map([
    ["load", new Set()],
    ["error", new Set()],
  ]);
  let linkHref = withLink ? `/api/fonts/fontsets/${initialFont}.css?v=v1` : "";
  const link = withLink
    ? {
        getAttribute(name) {
          return name === "href" ? linkHref : null;
        },
        setAttribute(name, value) {
          if (name === "href") {
            linkHref = String(value);
          }
        },
        addEventListener(type, fn) {
          let set = linkListeners.get(type);
          if (!set) {
            set = new Set();
            linkListeners.set(type, set);
          }
          set.add(fn);
        },
        removeEventListener(type, fn) {
          linkListeners.get(type)?.delete(fn);
        },
        fire(type) {
          for (const fn of [...(linkListeners.get(type) ?? [])]) {
            linkListeners.get(type)?.delete(fn);
            fn();
          }
        },
      }
    : null;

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
      getElementById(id) {
        if (id === "app-fontset-css") {
          return link;
        }
        if (id === "app-font-select") {
          return fontSelect;
        }
        return null;
      },
      querySelector() {
        return null;
      },
    },
    fetch(url, init) {
      fetchCalls.push({ url, init });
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
  return { events, fetchCalls, link, rootAttrs, sandbox };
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
