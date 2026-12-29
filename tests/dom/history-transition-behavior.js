// Browserless checks for the subtle #preview-pane-only directional history transition
// wired through shell-keymap.js (MetabrowserNativeNavigation.prepareHistoryTransition)
// and page-labels.js (popstate + #preview-pane child commit).
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const staticDir = path.resolve(__dirname, "../../src/metabrowser/static");

function createHarness({ reducedMotion = false, direction = "ltr" } = {}) {
  const animations = [];
  const listeners = new Map();
  let observerCallback = null;

  class Element {
    constructor(classes = [], { inert = false } = {}) {
      this.classes = new Set(classes);
      this.inert = inert;
      this.children = [];
      this.dataset = {};
      this.textContent = "";
      this.classList = { contains: (name) => this.classes.has(name) };
    }
    getAttribute() {
      return null;
    }
    querySelector() {
      return null;
    }
    matches() {
      return false;
    }
    closest() {
      return null;
    }
    animate(keyframes, options) {
      const record = {
        target: this,
        keyframes,
        options,
        cancelled: false,
        finishListeners: [],
        cancel() {
          this.cancelled = true;
        },
        addEventListener(type, fn) {
          if (type === "finish") {
            this.finishListeners.push(fn);
          }
        },
      };
      animations.push(record);
      return record;
    }
  }

  const preview = new Element(["preview-pane"]);
  const treePane = new Element(["tree-pane"]);
  const header = new Element(["view-header"]);
  const stage = new Element(["preview-file-stage"], { inert: true });
  preview.children = [header, stage];

  const document = {
    title: "demo",
    documentElement: {
      getAttribute: () => "kpress",
    },
    getElementById: (id) =>
      id === "preview-pane" ? preview : id === "tree-pane" ? treePane : null,
  };

  let nowMs = 10_000;
  const DateShim = class extends Date {
    static now() {
      return nowMs;
    }
  };

  const sandbox = {
    Date: DateShim,
    Element,
    URLSearchParams,
    TextEncoder,
    TextDecoder,
    setTimeout,
    clearTimeout,
    queueMicrotask: (fn) => fn(),
    document,
    history: { state: null },
    location: new URL("http://127.0.0.1:8457/view/a.md"),
    matchMedia: (query) => ({
      matches: query === "(prefers-reduced-motion: reduce)" && reducedMotion,
    }),
    getComputedStyle: (el) => ({ direction: el === preview ? direction : "ltr" }),
    MutationObserver: class {
      constructor(cb) {
        observerCallback = cb;
      }
      observe() {}
      disconnect() {}
    },
    addEventListener: (name, fn) => listeners.set(name, fn),
    metabrowser: { registerView() {} },
    metabrowserHost: { actions: ["navigation-history"] },
    webkit: { messageHandlers: { metabrowserNavigation: { postMessage() {} } } },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  for (const name of ["navigation.js", "formatters.js", "page-labels.js"]) {
    const filename = path.join(staticDir, name);
    vm.runInContext(fs.readFileSync(filename, "utf8"), sandbox, { filename });
  }

  return {
    animations,
    preview,
    treePane,
    header,
    stage,
    sandbox,
    advanceTime(ms) {
      nowMs += ms;
    },
    firePopstate(nextPath) {
      sandbox.location = new URL(nextPath, sandbox.location);
      listeners.get("popstate")();
    },
    fireHashChange(nextPath) {
      const oldURL = sandbox.location.href;
      sandbox.location = new URL(nextPath, sandbox.location);
      listeners.get("hashchange")({ oldURL, newURL: sandbox.location.href });
    },
    navigateWithoutPopstate(nextPath) {
      sandbox.location = new URL(nextPath, sandbox.location);
      sandbox.MetabrowserPageLabels.addressChanged();
    },
    commitChild(node) {
      preview.children = [node, stage];
      observerCallback([{ target: preview, type: "childList", addedNodes: [node] }]);
    },
  };
}

// 1. Back in LTR nudges only direct non-stage content children rightward (-8px -> 0, 90ms).
{
  const h = createHarness({ reducedMotion: false, direction: "ltr" });
  h.sandbox.MetabrowserPageLabels.prepareHistoryTransition("back");
  h.firePopstate("/view/b.md");
  const next = new h.sandbox.Element(["view-header"]);
  h.commitChild(next);
  assert.equal(h.animations.length, 1);
  assert.equal(h.animations[0].target, next);
  assert.notEqual(h.animations[0].target, h.preview);
  assert.notEqual(h.animations[0].target, h.treePane);
  assert.notEqual(h.animations[0].target, h.stage);
  assert.equal(h.animations[0].keyframes[0].transform, "translateX(-8px)");
  assert.equal(h.animations[0].keyframes[1].transform, "translateX(0)");
  assert.equal(h.animations[0].options.duration, 90);

  // Consumed once: a later non-history commit does not animate.
  h.commitChild(new h.sandbox.Element(["view-header"]));
  assert.equal(h.animations.length, 1);
}

// 2. Forward in LTR nudges leftward (+8px -> 0), and mirrors in RTL.
{
  const ltr = createHarness({ direction: "ltr" });
  ltr.sandbox.MetabrowserPageLabels.prepareHistoryTransition("forward");
  ltr.firePopstate("/view/c.md");
  ltr.commitChild(new ltr.sandbox.Element(["view-header"]));
  assert.equal(ltr.animations[0].keyframes[0].transform, "translateX(8px)");

  const rtl = createHarness({ direction: "rtl" });
  rtl.sandbox.MetabrowserPageLabels.prepareHistoryTransition("back");
  rtl.firePopstate("/view/b.md");
  rtl.commitChild(new rtl.sandbox.Element(["view-header"]));
  assert.equal(rtl.animations[0].keyframes[0].transform, "translateX(8px)");
}

// 3. Prefers-reduced-motion skips directional translation cleanly.
{
  const h = createHarness({ reducedMotion: true });
  h.sandbox.MetabrowserPageLabels.prepareHistoryTransition("back");
  h.firePopstate("/view/b.md");
  h.commitChild(new h.sandbox.Element(["view-header"]));
  assert.equal(h.animations.length, 0);
}

// 4. Expired hint (> 600ms) or non-popstate commit does not leak onto later clicks.
{
  const h = createHarness();
  h.sandbox.MetabrowserPageLabels.prepareHistoryTransition("back");
  h.commitChild(new h.sandbox.Element(["view-header"]));
  assert.equal(h.animations.length, 0);
  h.advanceTime(1000);
  h.firePopstate("/view/b.md");
  h.commitChild(new h.sandbox.Element(["view-header"]));
  assert.equal(h.animations.length, 0);
}

// 5. Delayed `.loading` placeholder does not consume pendingHistoryTransition before real content arrives (B9).
{
  const h = createHarness();
  h.sandbox.MetabrowserPageLabels.prepareHistoryTransition("back");
  h.firePopstate("/view/b.md");
  h.commitChild(new h.sandbox.Element(["loading", "mb-delayed-loading"]));
  assert.equal(h.animations.length, 0);
  const realContent = new h.sandbox.Element(["view-header"]);
  h.commitChild(realContent);
  assert.equal(h.animations.length, 1);
  assert.equal(h.animations[0].target, realContent);
}

// 6. Hash-only or non-replacing popstate does not leak onto an unrelated link click within TTL (A9).
{
  const h = createHarness();
  h.sandbox.location = new URL("http://127.0.0.1:8457/view/a.md#L20");
  h.sandbox.MetabrowserPageLabels.addressChanged();
  h.sandbox.MetabrowserPageLabels.prepareHistoryTransition("back");
  h.firePopstate("/view/a.md#L10");
  h.fireHashChange("/view/a.md#L10");
  // User clicks a regular link within 600ms: must NOT animate with stale Back direction.
  h.navigateWithoutPopstate("/view/other.md");
  h.commitChild(new h.sandbox.Element(["view-header"]));
  assert.equal(h.animations.length, 0);

  // Returning from a line hash to no hash also clears the hint.
  h.sandbox.location = new URL("http://127.0.0.1:8457/view/a.md#L20");
  h.sandbox.MetabrowserPageLabels.addressChanged();
  h.sandbox.MetabrowserPageLabels.prepareHistoryTransition("back");
  h.firePopstate("/view/a.md");
  h.fireHashChange("/view/a.md");
  h.navigateWithoutPopstate("/view/other2.md");
  h.commitChild(new h.sandbox.Element(["view-header"]));
  assert.equal(h.animations.length, 0);

  // Even without hashchange (non-replacing popstate), a subsequent location change clears the hint.
  h.sandbox.MetabrowserPageLabels.prepareHistoryTransition("forward");
  h.firePopstate("/view/tab-a.md");
  h.navigateWithoutPopstate("/view/tab-b.md");
  h.commitChild(new h.sandbox.Element(["view-header"]));
  assert.equal(h.animations.length, 0);
}

console.log("OK history transition behavior");
