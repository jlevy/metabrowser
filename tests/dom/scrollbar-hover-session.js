// Browserless state-machine tests for production static/scrollbar-hover.js:
// exercises hit-testing (LTR, RTL, horizontal, idle skip, hidden scrollbar skip,
// nested inner-wins priority) and controller transitions (WAAPI open/close,
// mid-flight reversal, drag lock + release, pointerleave/blur, touch ignore,
// prefers-reduced-motion snap, and disposal).
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const source = fs.readFileSync(
  path.join(repoRoot, "src/metabrowser/static/scrollbar-hover.js"),
  "utf8",
);

function makeElement(opts) {
  const attrs = new Map();
  const styles = new Map();
  const animations = [];
  const el = {
    nodeType: 1,
    tagName: (opts.tagName || "DIV").toUpperCase(),
    parentElement: opts.parentElement || null,
    offsetWidth: opts.offsetWidth ?? 300,
    clientWidth: opts.clientWidth ?? 290,
    offsetHeight: opts.offsetHeight ?? 200,
    clientHeight: opts.clientHeight ?? 200,
    scrollWidth: opts.scrollWidth ?? 290,
    scrollHeight: opts.scrollHeight ?? 600,
    rect: opts.rect || { left: 0, right: 300, top: 0, bottom: 200 },
    computed: {
      borderLeftWidth: opts.borderLeft || "0px",
      borderRightWidth: opts.borderRight || "0px",
      borderTopWidth: opts.borderTop || "0px",
      borderBottomWidth: opts.borderBottom || "0px",
      direction: opts.direction || "ltr",
      scrollbarWidth: opts.scrollbarWidth || "auto",
      getPropertyValue(prop) {
        return styles.get(prop) ?? "";
      },
    },
    getBoundingClientRect() {
      return this.rect;
    },
    setAttribute(k, v) {
      attrs.set(k, String(v));
    },
    getAttribute(k) {
      return attrs.has(k) ? attrs.get(k) : null;
    },
    hasAttribute(k) {
      return attrs.has(k);
    },
    removeAttribute(k) {
      attrs.delete(k);
    },
    style: {
      setProperty(prop, val) {
        styles.set(prop, String(val));
      },
      removeProperty(prop) {
        styles.delete(prop);
      },
      getPropertyValue(prop) {
        return styles.get(prop) ?? "";
      },
    },
    animate(keyframes, timing) {
      const anim = {
        keyframes,
        timing,
        cancelled: false,
        onfinish: null,
        cancel() {
          this.cancelled = true;
        },
        finish() {
          const last = keyframes[keyframes.length - 1];
          for (const [k, v] of Object.entries(last)) {
            styles.set(k, String(v));
          }
          if (typeof this.onfinish === "function") {
            this.onfinish();
          }
        },
      };
      animations.push(anim);
      return anim;
    },
    _animations: animations,
    _styles: styles,
    _attrs: attrs,
  };
  return el;
}

function makeListeners() {
  const map = new Map();
  return {
    addEventListener(type, fn) {
      if (!map.has(type)) {
        map.set(type, new Set());
      }
      map.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      map.get(type)?.delete(fn);
    },
    dispatch(type, event) {
      for (const fn of [...(map.get(type) || [])]) {
        fn(event);
      }
    },
    count(type) {
      return map.get(type)?.size || 0;
    },
  };
}

function loadRuntime() {
  const sandbox = { window: {}, Object, WeakMap, Math, Number, String };
  sandbox.window = sandbox;
  vm.runInNewContext(source, sandbox, { filename: "scrollbar-hover.js" });
  return sandbox.window.MetabrowserScrollbarHover;
}

const runtime = loadRuntime();
assert(runtime && typeof runtime.hitTest === "function", "runtime exported hitTest");
assert(typeof runtime.createController === "function", "runtime exported createController");

const getStyle = (el) => el.computed;

// 1. Hit-test: LTR vertical, RTL vertical, horizontal, idle skip, hidden skip, nested inner-wins.
{
  const htmlEl = makeElement({ tagName: "HTML" });
  const outer = makeElement({
    parentElement: htmlEl,
    offsetWidth: 400,
    clientWidth: 390,
    offsetHeight: 300,
    clientHeight: 290,
    scrollWidth: 900,
    scrollHeight: 900,
    rect: { left: 0, right: 400, top: 0, bottom: 300 },
  });
  const inner = makeElement({
    parentElement: outer,
    offsetWidth: 200,
    clientWidth: 190,
    offsetHeight: 150,
    clientHeight: 150,
    scrollWidth: 190,
    scrollHeight: 500,
    rect: { left: 20, right: 220, top: 20, bottom: 170 },
  });
  const idle = makeElement({
    parentElement: outer,
    offsetWidth: 200,
    clientWidth: 190,
    offsetHeight: 150,
    clientHeight: 150,
    scrollHeight: 150, // non-overflowing idle gutter!
    rect: { left: 20, right: 220, top: 20, bottom: 170 },
  });
  const hidden = makeElement({
    parentElement: outer,
    offsetWidth: 200,
    clientWidth: 190,
    offsetHeight: 150,
    clientHeight: 150,
    scrollHeight: 500,
    scrollbarWidth: "none",
    rect: { left: 20, right: 220, top: 20, bottom: 170 },
  });
  const rtl = makeElement({
    parentElement: htmlEl,
    direction: "rtl",
    offsetWidth: 300,
    clientWidth: 290,
    offsetHeight: 200,
    clientHeight: 200,
    scrollHeight: 500,
    rect: { left: 100, right: 400, top: 0, bottom: 200 },
  });

  const assertHit = (actual, v, h) => {
    assert.equal(actual.v, v);
    assert.equal(actual.h, h);
  };

  // Outer LTR right track (390..400) & bottom track (290..300)
  assertHit(runtime.hitTest(outer, 395, 100, getStyle), outer, null);
  assertHit(runtime.hitTest(outer, 389, 100, getStyle), null, null);
  assertHit(runtime.hitTest(outer, 385, 100, getStyle, runtime.HOVER_SLOP_PX), outer, null);
  assertHit(runtime.hitTest(outer, 383, 100, getStyle, runtime.HOVER_SLOP_PX), null, null);
  assertHit(runtime.hitTest(outer, 100, 295, getStyle), null, outer);
  assertHit(runtime.hitTest(outer, 100, 285, getStyle, runtime.HOVER_SLOP_PX), null, outer);
  assertHit(runtime.hitTest(outer, 100, 283, getStyle, runtime.HOVER_SLOP_PX), null, null);
  assertHit(runtime.hitTest(outer, 395, 295, getStyle), outer, outer);

  // Inner overflowing vertical track wins over outer
  assertHit(runtime.hitTest(inner, 215, 80, getStyle), inner, null);

  // Idle non-overflowing scroller is skipped
  assertHit(runtime.hitTest(idle, 215, 80, getStyle), null, null);

  // Hidden scrollbar-width: none scroller is skipped
  assertHit(runtime.hitTest(hidden, 215, 80, getStyle), null, null);

  // RTL vertical scrollbar lives on left edge (100..110, plus inward slop up to 116)
  assertHit(runtime.hitTest(rtl, 105, 80, getStyle), rtl, null);
  assertHit(runtime.hitTest(rtl, 115, 80, getStyle, runtime.HOVER_SLOP_PX), rtl, null);
  assertHit(runtime.hitTest(rtl, 117, 80, getStyle, runtime.HOVER_SLOP_PX), null, null);
  assertHit(runtime.hitTest(rtl, 395, 80, getStyle), null, null);
}

// 2. Controller lifecycle: open, close, mid-flight reversal, drag lock, touch ignore, blur, reduced motion, dispose.
{
  const root = makeElement({ tagName: "HTML" });
  const rootEvents = makeListeners();
  root.addEventListener = rootEvents.addEventListener;
  root.removeEventListener = rootEvents.removeEventListener;

  const pane = makeElement({
    parentElement: root,
    offsetWidth: 300,
    clientWidth: 290,
    offsetHeight: 200,
    clientHeight: 200,
    scrollHeight: 800,
    rect: { left: 0, right: 300, top: 0, bottom: 200 },
  });

  const winEvents = makeListeners();
  let reduced = false;
  const pointTarget = pane;
  const doc = {
    documentElement: root,
    elementFromPoint: () => pointTarget,
  };
  const win = {
    addEventListener: winEvents.addEventListener,
    removeEventListener: winEvents.removeEventListener,
    getComputedStyle: getStyle,
    matchMedia: () => ({ matches: reduced }),
  };

  const ctrl = runtime.createController({
    document: doc,
    window: win,
    root,
    getStyle,
    prefersReducedMotion: () => reduced,
  });

  assert.equal(root.hasAttribute("data-sb-js"), true, "marks root on mount");

  // Touch events ignored
  winEvents.dispatch("pointermove", {
    pointerType: "touch",
    target: pane,
    clientX: 295,
    clientY: 100,
  });
  assert.equal(pane.getAttribute("data-sb-v"), null, "touch pointermove does not open scrollbar");

  // Mouse enter vertical track -> WAAPI open animation 0 -> 1
  winEvents.dispatch("pointermove", {
    pointerType: "mouse",
    target: pane,
    clientX: 295,
    clientY: 100,
  });
  assert.equal(pane.getAttribute("data-sb-v"), "open");
  assert.equal(pane._animations.length, 1);
  assert.equal(pane._animations[0].keyframes[0]["--sb-v-open"], "0");
  assert.equal(pane._animations[0].keyframes[1]["--sb-v-open"], "1");
  assert.equal(pane._animations[0].timing.duration, runtime.ANIMATION_MS);

  // Mid-flight reversal at progress 0.4 -> closes smoothly from 0.4 to 0 with proportional duration
  pane._styles.set("--sb-v-open", "0.4");
  winEvents.dispatch("pointermove", {
    pointerType: "mouse",
    target: pane,
    clientX: 120,
    clientY: 100,
  });
  assert.equal(pane._animations[0].cancelled, true, "cancels prior open animation");
  assert.equal(pane.getAttribute("data-sb-v"), "closing");
  assert.equal(pane._animations.length, 2);
  assert.equal(pane._animations[1].keyframes[0]["--sb-v-open"], "0.4");
  assert.equal(pane._animations[1].keyframes[1]["--sb-v-open"], "0");
  assert.equal(pane._animations[1].timing.duration, Math.round(runtime.ANIMATION_MS * 0.4));
  pane._animations[1].finish();
  assert.equal(pane.getAttribute("data-sb-v"), null, "clears attribute after close finishes");
  assert.equal(pane._styles.has("--sb-v-open"), false, "removes inline property after close");

  // pointerdown inside approach slop (outside native track) must NOT engage drag lock
  winEvents.dispatch("pointerdown", {
    pointerType: "mouse",
    button: 0,
    target: pane,
    clientX: 286,
    clientY: 100,
  });
  assert.equal(ctrl.dragging.v, null, "pointerdown in approach slop does not lock drag");

  // Drag lock: pointerdown on track locks open even when dragging 150px left or past viewport edge
  winEvents.dispatch("pointerdown", {
    pointerType: "mouse",
    button: 0,
    target: pane,
    clientX: 295,
    clientY: 100,
  });
  assert.equal(pane.getAttribute("data-sb-v"), "open");
  pane._animations[2].finish();
  assert.equal(pane._styles.get("--sb-v-open"), "1");

  winEvents.dispatch("pointermove", {
    pointerType: "mouse",
    target: pane,
    clientX: 140,
    clientY: 120,
  });
  assert.equal(pane.getAttribute("data-sb-v"), "open", "stays open while dragging outside track");
  assert.equal(pane._animations.length, 3, "no close animation started during drag");

  rootEvents.dispatch("pointerleave", {});
  assert.equal(pane.getAttribute("data-sb-v"), "open", "pointerleave keeps dragging bar open");

  // pointerup outside track releases drag lock and closes
  winEvents.dispatch("pointerup", {
    pointerType: "mouse",
    button: 0,
    target: pane,
    clientX: 140,
    clientY: 120,
  });
  assert.equal(pane.getAttribute("data-sb-v"), "closing");
  pane._animations[3].finish();
  assert.equal(pane.getAttribute("data-sb-v"), null);

  // Reduced motion snaps immediately with 0 WAAPI calls
  reduced = true;
  const animCountBefore = pane._animations.length;
  winEvents.dispatch("pointermove", {
    pointerType: "mouse",
    target: pane,
    clientX: 295,
    clientY: 100,
  });
  assert.equal(
    pane._animations.length,
    animCountBefore,
    "reduced motion creates no WAAPI animation",
  );
  assert.equal(pane.getAttribute("data-sb-v"), "open");
  assert.equal(pane._styles.get("--sb-v-open"), "1");

  // Window blur clears active state
  winEvents.dispatch("blur", {});
  assert.equal(pane.getAttribute("data-sb-v"), null);
  assert.equal(pane._styles.has("--sb-v-open"), false);

  // Dispose removes data-sb-js and detaches all listeners
  ctrl.dispose();
  assert.equal(root.hasAttribute("data-sb-js"), false);
  assert.equal(winEvents.count("pointermove"), 0);
  assert.equal(winEvents.count("pointerdown"), 0);
  assert.equal(winEvents.count("pointerup"), 0);
  assert.equal(rootEvents.count("pointerleave"), 0);
}

process.stdout.write("scrollbar hover session: ok\n");
