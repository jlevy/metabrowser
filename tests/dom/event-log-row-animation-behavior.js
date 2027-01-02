// Browserless invariant tests for Cloud Menu Meters live row insertion animation
// (`src/metabrowser/builtin_plugins/event_log/event-log-views.js` and
// `src/metabrowser/static/health-status.js`).
//
// Exercises:
//   - Initial open renders settled with zero animations or entering attributes.
//   - Live ticks inserting API calls (`gh api ...`) and CLI commands (`git fetch ...`)
//     slide existing rows smoothly in lockstep (FLIP) while entering rows glide from the
//     insertion edge (`down` for newest-first, `up` for oldest-first).
//   - In-place DOM node preservation for unchanged rows, running->completed transitions,
//     running elapsed ticks (preserving the spinner node), and full-page eviction.
//   - Burst retargeting cancels prior in-flight slide animations cleanly.
//   - Reopen (`refresh({ animate: false })`), tab/category switches, reduced motion,
//     `cancelAnimations()`, and `dispose()` leave zero stuck classes, styles, or timers.
//   - `mountNetworkStatusControl` syncs live ticks at 250 ms alongside the rightmost
//     meter bar, passes `{ animate: false }` on reopen, and cancels animations on close.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { refHelpers } = require("./sdk-ref-fixture.js");

const repoRoot = path.resolve(__dirname, "../..");
const eventLogViewsFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/event_log/event-log-views.js",
);
const healthStatusFile = path.join(repoRoot, "src/metabrowser/static/health-status.js");
const healthStatusSource = fs.readFileSync(healthStatusFile, "utf8");

const ROW_HEIGHT = 48;

async function settle(turns = 8) {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

class MockText {
  constructor(data) {
    this.nodeName = "#text";
    this.nodeType = 3;
    this.data = String(data);
    this.parentNode = null;
  }
  get textContent() {
    return this.data;
  }
  set textContent(value) {
    this.data = String(value);
  }
  remove() {
    this.parentNode?.removeChild(this);
  }
}

/**
 * Deterministic layout + Web Animations DOM element stand-in.
 * Computes each `.event-log-row`'s live `getBoundingClientRect().top` from its current
 * index inside `.event-log-body` plus any active in-flight WAAPI `translate3d` Y offset,
 * so FLIP measurements and mid-flight burst retargeting mirror real browser geometry.
 */
class MockElement {
  constructor(tag, ownerDocument) {
    this.nodeName = tag.toUpperCase();
    this.localName = tag.toLowerCase();
    this.tagName = this.nodeName;
    this.nodeType = 1;
    this.ownerDocument = ownerDocument;
    this.parentNode = null;
    this.childNodes = [];
    this.attributes = new Map();
    this.dataset = {};
    this.classes = new Set();
    this.hidden = false;
    this.disabled = false;
    this.inert = false;
    this.id = "";
    this.type = "";
    this.scrollTop = 0;
    this._innerHTML = "";
    this.listeners = new Map();
    this.animations = [];
    this.activeTransformY = 0;
    this.style = {
      setProperty(name, value) {
        this[name] = value;
      },
      getPropertyValue(name) {
        return this[name] ?? "";
      },
      removeProperty(name) {
        delete this[name];
      },
    };
  }
  get children() {
    return this.childNodes.filter((c) => c.nodeType === 1);
  }
  get firstElementChild() {
    return this.children[0] ?? null;
  }
  get lastChild() {
    return this.childNodes.at(-1) ?? null;
  }
  get className() {
    return [...this.classes].join(" ");
  }
  set className(value) {
    this.classes = new Set(String(value).split(/\s+/).filter(Boolean));
  }
  get classList() {
    const classes = this.classes;
    return {
      add(...names) {
        for (const n of names) {
          classes.add(n);
        }
      },
      remove(...names) {
        for (const n of names) {
          classes.delete(n);
        }
      },
      contains: (n) => classes.has(n),
      toggle(n, on) {
        const next = on ?? !classes.has(n);
        if (next) {
          classes.add(n);
        } else {
          classes.delete(n);
        }
        return next;
      },
    };
  }
  get innerHTML() {
    return this._innerHTML;
  }
  set innerHTML(value) {
    this._innerHTML = String(value);
    this.childNodes = [];
  }
  get textContent() {
    if (this.childNodes.length === 0 && this._innerHTML) {
      return this._innerHTML.replace(/<[^>]+>/g, "");
    }
    return this.childNodes.map((c) => c.textContent).join("");
  }
  set textContent(value) {
    this._innerHTML = "";
    this.replaceChildren(new MockText(value));
  }
  append(...nodes) {
    for (const node of nodes) {
      const child = typeof node === "string" ? new MockText(node) : node;
      child.parentNode?.removeChild(child);
      child.parentNode = this;
      this.childNodes.push(child);
    }
  }
  insertBefore(node, before) {
    node.parentNode?.removeChild(node);
    node.parentNode = this;
    const idx = before === null ? this.childNodes.length : this.childNodes.indexOf(before);
    this.childNodes.splice(idx < 0 ? this.childNodes.length : idx, 0, node);
    return node;
  }
  removeChild(child) {
    const idx = this.childNodes.indexOf(child);
    if (idx >= 0) {
      this.childNodes.splice(idx, 1);
      child.parentNode = null;
    }
  }
  remove() {
    this.parentNode?.removeChild(this);
  }
  replaceChildren(...nodes) {
    for (const c of [...this.childNodes]) {
      this.removeChild(c);
    }
    this._innerHTML = "";
    this.append(...nodes);
  }
  contains(node) {
    for (let at = node; at; at = at.parentNode) {
      if (at === this) {
        return true;
      }
    }
    return false;
  }
  setAttribute(name, value) {
    const s = String(value);
    if (name === "id") {
      this.id = s;
    } else if (name === "class") {
      this.className = s;
    } else if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      this.dataset[key] = s;
    } else {
      this.attributes.set(name, s);
    }
  }
  getAttribute(name) {
    if (name === "id") {
      return this.id || null;
    }
    if (name === "class") {
      return this.className;
    }
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      return Object.hasOwn(this.dataset, key) ? this.dataset[key] : null;
    }
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  removeAttribute(name) {
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      delete this.dataset[key];
    } else {
      this.attributes.delete(name);
    }
  }
  addEventListener(type, listener) {
    const arr = this.listeners.get(type) ?? [];
    arr.push(listener);
    this.listeners.set(type, arr);
  }
  removeEventListener(type, listener) {
    const arr = this.listeners.get(type);
    if (!arr) {
      return;
    }
    const idx = arr.indexOf(listener);
    if (idx >= 0) {
      arr.splice(idx, 1);
    }
  }
  dispatchEvent(event) {
    const arr = [...(this.listeners.get(event.type) ?? [])];
    for (const fn of arr) {
      fn(event);
    }
  }
  querySelectorAll(selector) {
    const matches = [];
    const matchClass = selector.startsWith(".") ? selector.slice(1) : null;
    const keyMatch = /^\[data-key="([^"]+)"\]$/.exec(selector);
    const visit = (node) => {
      for (const child of node.childNodes) {
        if (child.nodeType !== 1) {
          continue;
        }
        if (
          (matchClass && child.classes.has(matchClass)) ||
          (keyMatch && child.dataset.key === keyMatch[1])
        ) {
          matches.push(child);
        }
        visit(child);
      }
    };
    visit(this);
    return matches;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
  getBoundingClientRect() {
    if (!this.parentNode) {
      return { top: 0, bottom: 0, height: 0, left: 0, right: 0, width: 0 };
    }
    const siblings = this.parentNode.children;
    const idx = siblings.indexOf(this);
    const layoutTop = 100 + Math.max(0, idx) * ROW_HEIGHT;
    const visualTop = layoutTop + this.activeTransformY;
    return {
      top: visualTop,
      bottom: visualTop + ROW_HEIGHT,
      height: ROW_HEIGHT,
      left: 0,
      right: 480,
      width: 480,
    };
  }
  animate(keyframes, options) {
    const record = this.ownerDocument.recordAnimation(this, keyframes, options);
    this.animations.push(record);
    return record;
  }
}

function createMockEnv({ reducedMotion = false } = {}) {
  let isReducedMotion = reducedMotion;
  const allAnimations = [];
  const doc = {
    defaultView: null,
    hidden: false,
    body: null,
    createElement(tag) {
      return new MockElement(tag, doc);
    },
    createTextNode(text) {
      return new MockText(text);
    },
    getElementById() {
      return null;
    },
    querySelector() {
      return null;
    },
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent() {},
    recordAnimation(target, keyframes, options) {
      const startMatch = /translate3d\(0,\s*([-\d.]+)px,\s*0\)/.exec(
        String(keyframes?.[0]?.transform ?? ""),
      );
      const startY = startMatch ? Number(startMatch[1]) : 0;
      target.activeTransformY = startY;
      const anim = {
        target,
        keyframes,
        options,
        startY,
        state: "running",
        onfinish: null,
        oncancel: null,
        finish() {
          if (this.state !== "running") {
            return;
          }
          this.state = "finished";
          target.activeTransformY = 0;
          this.onfinish?.();
        },
        cancel() {
          if (this.state !== "running") {
            return;
          }
          this.state = "cancelled";
          target.activeTransformY = 0;
          this.oncancel?.();
        },
        advanceHalfway() {
          if (this.state === "running") {
            target.activeTransformY = startY * 0.5;
          }
        },
      };
      allAnimations.push(anim);
      return anim;
    },
  };
  doc.body = new MockElement("body", doc);
  const win = {
    matchMedia: (query) => ({
      matches: query === "(prefers-reduced-motion: reduce)" ? isReducedMotion : false,
    }),
  };
  doc.defaultView = win;
  return {
    doc,
    win,
    allAnimations,
    setReducedMotion(next) {
      isReducedMotion = next;
    },
    finishAllAnimations() {
      for (const anim of [...allAnimations]) {
        if (anim.state === "running") {
          anim.finish();
        }
      }
    },
    runningAnimations() {
      return allAnimations.filter((a) => a.state === "running");
    },
  };
}

function makeRow(id, overrides = {}) {
  const num = Number(id.split(":")[1] ?? 1);
  return {
    type: "span",
    key: id,
    kind: "subprocess",
    traffic: "api",
    provider: "github",
    name: "gh api",
    cli: `gh api repos/octo/demo/pulls/${num}`,
    summary: `Fetch pull request #${num}`,
    start_ms: num * 100,
    dur_ms: 42,
    elapsed_ms: 42,
    outcome: "ok",
    state: "ended",
    client: null,
    pid: 1,
    span: num,
    parent: null,
    attrs: { http_status: 200 },
    children: 0,
    below: 0,
    matched: true,
    ...overrides,
  };
}

function makeTimelineResponse(rows, extra = {}) {
  return {
    log: {
      records: rows.length + 1,
      spans: rows.length,
      unfinished: rows.filter((r) => r.state === "unfinished").length,
      started: "2026-12-25T10:00:00.000Z",
      extent_ms: 1000,
      kinds: ["subprocess", "job", "request"],
      outcomes: ["ok", "failed", "in_progress"],
      traffic: ["api", "git_sync", "local"],
      edges_ms: [10, 100],
    },
    rows,
    total: extra.total ?? rows.length,
    offset: 0,
    limit: extra.limit ?? 40,
    has_more: extra.has_more ?? false,
    max_limit: 200,
  };
}

function makeSdk(doc) {
  const helpers = refHelpers(doc);
  return {
    formatInteger: (n) => String(n),
    latencyClass: helpers.latencyClass,
    icons: { toggle: "<svg></svg>" },
    createLoadingProgress: (_mode, label) => {
      const el = doc.createElement("div");
      el.textContent = label;
      return el;
    },
    mountInfiniteScrollSentinel: helpers.mountInfiniteScrollSentinel,
    filterControls: {
      keepFocus: () => () => {},
      groupHtml: () => "",
      bind: () => () => {},
    },
    navigation: { open: async () => {} },
  };
}

async function runEventLogRowAnimationTests() {
  const views = await import(pathToFileURL(eventLogViewsFile).href);
  const env = createMockEnv();
  const prevDoc = globalThis.document;
  globalThis.document = env.doc;

  try {
    const sdk = makeSdk(env.doc);

    // 1. Initial open renders settled with zero animations; live tick inserts BOTH an
    //    API call and a Git Sync CLI command with directional FLIP + entry animation;
    //    running row updates in place without re-entering or resetting its spinner.
    {
      const host = env.doc.createElement("div");
      env.doc.body.append(host);
      let currentRows = [
        makeRow("1:10", {
          traffic: "api",
          cli: "gh api graphql -f owner=octo",
          state: "unfinished",
          outcome: null,
          dur_ms: null,
          elapsed_ms: 120,
        }),
        makeRow("1:9", {
          traffic: "git_sync",
          provider: "git",
          name: "git fetch",
          cli: "git fetch --prune origin",
        }),
      ];

      const handle = views.createLiveMinibrowser(
        host,
        {
          view: "timeline",
          compact: true,
          limit: 40,
          readLiveView: async () => makeTimelineResponse(currentRows),
        },
        sdk,
      );
      await settle();

      // Invariant: initial open produces ZERO animations and ZERO entering markers.
      assert.equal(env.allAnimations.length, 0, "initial open must not animate");
      assert.equal(host.querySelectorAll(".event-log-row-entering").length, 0);
      const body = host.querySelector(".event-log-body");
      assert.equal(body.dataset.animatingInsert, undefined);

      const runningNodeBefore = host.querySelector('[data-key="1:10"]');
      const spinnerBefore = runningNodeBefore.querySelector(".event-log-outcome-spinner");
      const stableNodeBefore = host.querySelector('[data-key="1:9"]');
      assert.ok(spinnerBefore, "unfinished row renders spinner");

      // Invariant: refresh with unchanged keys (running row only ticks elapsed_ms)
      // produces ZERO animations and preserves both the row DOM node and its spinner node.
      currentRows = [
        makeRow("1:10", {
          traffic: "api",
          cli: "gh api graphql -f owner=octo",
          state: "unfinished",
          outcome: null,
          dur_ms: null,
          elapsed_ms: 360,
        }),
        currentRows[1],
      ];
      handle.refresh();
      await settle();
      assert.equal(env.allAnimations.length, 0, "ticking running row alone must not animate");
      assert.equal(host.querySelector('[data-key="1:10"]'), runningNodeBefore);
      assert.equal(
        runningNodeBefore.querySelector(".event-log-outcome-spinner"),
        spinnerBefore,
        "running spinner DOM node must be preserved across elapsed ticks",
      );

      // Invariant: live tick prepends a new Git Sync CLI command (1:11) AND a new API
      // call (1:12) while 1:10 transitions running -> completed.
      currentRows = [
        makeRow("1:12", {
          traffic: "api",
          cli: "gh api repos/octo/demo/pulls/12",
        }),
        makeRow("1:11", {
          traffic: "git_sync",
          provider: "git",
          name: "git fetch",
          cli: "git fetch origin main",
        }),
        makeRow("1:10", {
          traffic: "api",
          cli: "gh api graphql -f owner=octo",
          state: "ended",
          outcome: "ok",
          dur_ms: 480,
          elapsed_ms: 480,
        }),
        currentRows[1],
      ];
      handle.refresh();
      await settle();

      const node12 = host.querySelector('[data-key="1:12"]');
      const node11 = host.querySelector('[data-key="1:11"]');
      const node10 = host.querySelector('[data-key="1:10"]');
      const node9 = host.querySelector('[data-key="1:9"]');

      // Existing rows kept exact DOM node identity (including 1:10 transitioning running->ok!).
      assert.equal(node10, runningNodeBefore, "running->completed row preserves DOM node");
      assert.equal(node9, stableNodeBefore, "unchanged row preserves DOM node");
      assert.equal(node10.dataset.tone, "ok");
      assert.equal(node10.querySelector(".event-log-outcome-spinner"), null);

      // ONLY the two newly inserted rows are marked entering in the "down" direction.
      assert.equal(node12.classList.contains("event-log-row-entering"), true);
      assert.equal(node12.dataset.entering, "down");
      assert.equal(node11.classList.contains("event-log-row-entering"), true);
      assert.equal(node11.dataset.entering, "down");
      assert.equal(node10.classList.contains("event-log-row-entering"), false);
      assert.equal(node10.dataset.entering, undefined);
      assert.equal(node9.classList.contains("event-log-row-entering"), false);

      // FLIP: existing rows 1:10 and 1:9 shifted down by 2 * ROW_HEIGHT = 96px, so both
      // glide from -96px -> 0 in exact lockstep with entering rows 1:12 and 1:11!
      assert.equal(body.dataset.animatingInsert, "true");
      assert.equal(node10.animations.at(-1).startY, -2 * ROW_HEIGHT);
      assert.equal(node9.animations.at(-1).startY, -2 * ROW_HEIGHT);
      assert.equal(node12.animations.at(-1).startY, -2 * ROW_HEIGHT);
      assert.equal(node11.animations.at(-1).startY, -2 * ROW_HEIGHT);
      assert.equal(node12.animations.at(-1).keyframes[0].opacity, 0);
      assert.equal(node12.animations.at(-1).keyframes[1].opacity, 1);
      assert.equal(node10.animations.at(-1).keyframes[0].opacity, undefined);

      // Burst retargeting: advance halfway through the first burst, then insert 1:13.
      for (const anim of env.runningAnimations()) {
        anim.advanceHalfway();
      }
      const prevAnim10 = node10.animations.at(-1);
      const prevAnim12 = node12.animations.at(-1);
      currentRows = [
        makeRow("1:13", {
          traffic: "local",
          kind: "request",
          name: "GET /api/tree",
          cli: undefined,
        }),
        ...currentRows,
      ];
      handle.refresh();
      await settle();

      assert.equal(prevAnim10.state, "cancelled", "burst retarget cancels prior slide on 1:10");
      assert.equal(prevAnim12.state, "cancelled", "burst retarget cancels prior slide on 1:12");
      // Existing row 1:10 was halfway (-48px above its previous slot) and moved down 1 more
      // slot (-48px), so its continuous retargeted startY is -96px!
      assert.equal(node10.animations.at(-1).startY, -2 * ROW_HEIGHT);

      // Finishing all WAAPI animations + dispatching animationend cleans every attribute.
      env.finishAllAnimations();
      assert.equal(body.dataset.animatingInsert, undefined, "body clip clears when slides finish");
      for (const row of host.querySelectorAll(".event-log-row-entering")) {
        row.dispatchEvent({ type: "animationend" });
      }
      assert.equal(host.querySelectorAll(".event-log-row-entering").length, 0);

      // Reopen sync (`refresh({ animate: false })`): new row 1:14 settles with ZERO motion.
      const animCountBeforeReopen = env.allAnimations.length;
      currentRows = [makeRow("1:14", { traffic: "api" }), ...currentRows];
      handle.refresh({ animate: false });
      await settle();
      assert.equal(env.allAnimations.length, animCountBeforeReopen, "reopen sync must not animate");
      const node14 = host.querySelector('[data-key="1:14"]');
      assert.ok(node14);
      assert.equal(node14.classList.contains("event-log-row-entering"), false);
      assert.equal(node14.dataset.entering, undefined);

      // Full-page eviction (40-row limit): prepending 1:100 while evicting the oldest row
      // preserves ALL 39 surviving DOM nodes without detaching them.
      const rows40 = Array.from({ length: 40 }, (_, i) => makeRow(`1:${80 - i}`));
      currentRows = rows40;
      handle.refresh({ animate: false });
      await settle();
      const survivingBefore = rows40
        .slice(0, 39)
        .map((r) => host.querySelector(`[data-key="${r.key}"]`));
      currentRows = [makeRow("1:100"), ...rows40.slice(0, 39)];
      handle.refresh();
      await settle();
      const survivingAfter = rows40
        .slice(0, 39)
        .map((r) => host.querySelector(`[data-key="${r.key}"]`));
      for (let i = 0; i < 39; i += 1) {
        assert.equal(
          survivingAfter[i],
          survivingBefore[i],
          `surviving row ${i} must keep exact DOM node when oldest row rolls off bottom`,
        );
      }
      assert.equal(host.querySelector('[data-key="1:41"]'), null, "evicted 40th row removed");

      // Mid-flight cancelAnimations() & dispose() leave zero running animations or classes.
      assert.ok(env.runningAnimations().length > 0);
      handle.cancelAnimations();
      assert.equal(env.runningAnimations().length, 0);
      assert.equal(body.dataset.animatingInsert, undefined);
      assert.equal(host.querySelectorAll(".event-log-row-entering").length, 0);

      handle.dispose();
      host.remove();
    }

    // 2. Empty -> first row transition animates smoothly; reduced motion suppresses all motion.
    {
      env.allAnimations.length = 0;
      const host = env.doc.createElement("div");
      env.doc.body.append(host);
      let currentRows = [];
      const handle = views.createLiveMinibrowser(
        host,
        {
          view: "timeline",
          compact: true,
          limit: 40,
          readLiveView: async () => makeTimelineResponse(currentRows),
        },
        sdk,
      );
      await settle();
      assert.equal(env.allAnimations.length, 0);

      // First row arrives on live tick -> animates in.
      currentRows = [makeRow("2:1", { traffic: "api" })];
      handle.refresh();
      await settle();
      const firstRow = host.querySelector('[data-key="2:1"]');
      assert.equal(firstRow.dataset.entering, "down");
      assert.ok(firstRow.animations.length === 1 && firstRow.animations[0].startY < 0);
      handle.cancelAnimations();

      // Enable prefers-reduced-motion: reduce -> live tick inserts 2:2 with ZERO motion.
      env.setReducedMotion(true);
      const countBeforeReduced = env.allAnimations.length;
      currentRows = [makeRow("2:2", { traffic: "git_sync" }), ...currentRows];
      handle.refresh();
      await settle();
      assert.equal(
        env.allAnimations.length,
        countBeforeReduced,
        "prefers-reduced-motion must produce zero WAAPI animations",
      );
      const reducedRow = host.querySelector('[data-key="2:2"]');
      assert.equal(reducedRow.classList.contains("event-log-row-entering"), false);
      assert.equal(reducedRow.dataset.entering, undefined);
      assert.equal(host.querySelector(".event-log-body").dataset.animatingInsert, undefined);

      env.setReducedMotion(false);
      handle.dispose();
      host.remove();
    }

    // 3. Oldest-first order appends at bottom with upward entry direction (`data-entering="up"`).
    {
      env.allAnimations.length = 0;
      const host = env.doc.createElement("div");
      env.doc.body.append(host);
      let currentRows = [makeRow("3:1", { traffic: "api" })];
      const boundFilters = new Map();
      const orderSdk = {
        ...sdk,
        filterControls: {
          keepFocus: () => () => {},
          groupHtml: () => "",
          bind: (root, handlers) => {
            boundFilters.set(root, handlers);
            return () => boundFilters.delete(root);
          },
        },
      };
      const handle = views.createLiveMinibrowser(
        host,
        {
          view: "timeline",
          compact: false,
          limit: 40,
          readLiveView: async () => makeTimelineResponse(currentRows),
        },
        orderSdk,
      );
      await settle();
      const filtersHost = host.querySelector(".event-log-filters");
      boundFilters.get(filtersHost).onChange("event-log-order", "oldest", "one");
      await settle();
      assert.equal(env.allAnimations.length, 0, "order change must not trigger entry animation");

      currentRows = [
        currentRows[0],
        makeRow("3:2", {
          traffic: "git_sync",
          provider: "git",
          name: "git fetch",
          cli: "git fetch origin",
        }),
      ];
      handle.refresh();
      await settle();
      const appended = host.querySelector('[data-key="3:2"]');
      assert.equal(appended.dataset.entering, "up");
      assert.ok(appended.animations.length === 1 && appended.animations[0].startY > 0);
      handle.dispose();
      host.remove();
    }

    // 4. Latency view live silentRefresh reconciles rows in place and animates newly arriving rows.
    {
      env.allAnimations.length = 0;
      const host = env.doc.createElement("div");
      env.doc.body.append(host);
      let items = [makeRow("4:1", { elapsed_ms: 500, dur_ms: 500 })];
      const handle = views.createLiveMinibrowser(
        host,
        {
          view: "latency",
          compact: true,
          limit: 40,
          readLiveView: async () => ({
            log: makeTimelineResponse(items).log,
            items,
            timed: items.length,
            histogram: [0, items.length],
            edges_ms: [100],
          }),
        },
        sdk,
      );
      await settle();
      assert.equal(env.allAnimations.length, 0);
      const oldNode = host.querySelector('[data-key="4:1"]');

      items = [makeRow("4:2", { elapsed_ms: 900, dur_ms: 900 }), ...items];
      handle.refresh();
      await settle();
      assert.equal(host.querySelector('[data-key="4:1"]'), oldNode, "Latency reuses existing row");
      assert.equal(host.querySelector('[data-key="4:2"]').dataset.entering, "down");
      assert.equal(oldNode.dataset.entering, undefined);
      handle.dispose();
      host.remove();
    }
  } finally {
    globalThis.document = prevDoc;
  }
}

async function runHealthStatusSyncTests() {
  // Verify health-status.js syncs live list refreshes at 250 ms alongside the meter bar,
  // passes `{ animate: false }` on reopen, and calls `cancelAnimations()` on close/tab switch.
  const calls = [];
  let nowMs = 10_000;
  let tick = 0;
  const doc = createMockEnv().doc;
  const btn = doc.createElement("button");
  btn.id = "nav-network-btn";
  doc.body.append(btn);

  const ctx = vm.createContext({
    console,
    Date,
    Math,
    JSON,
    URLSearchParams,
    AbortController,
    CustomEvent: class CustomEvent {
      constructor(type, init) {
        this.type = type;
        this.detail = init?.detail;
      }
    },
    performance: { now: () => nowMs },
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    document: doc,
    window: null,
  });
  ctx.window = ctx;
  ctx.globalThis = ctx;
  vm.runInContext(healthStatusSource, ctx, { filename: healthStatusFile });
  const api = ctx.MetabrowserHealthStatus;

  const monitor = api.createHealthMonitor({
    fetch: async () => ({
      ok: true,
      status: 200,
      headers: new Map([
        ["x-activity-slot", "100"],
        ["x-activity-slot-offset-ms", String(tick * 250)],
      ]),
      json: async () => ({
        level: "online",
        mode: "mirror",
        connectivity: { state: "online", manual_offline: false, recovery_epoch: 0 },
        subsystems: [],
        activity: {
          bucket_s: 10,
          window_s: 240,
          in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
          buckets: [[tick, 0, 0, 0, tick * 128, 0]],
        },
        event_log: { state: "recording", summary: "Recording." },
      }),
    }),
    setTimeout: () => 1,
    clearTimeout: () => {},
    now: () => nowMs,
    isHidden: () => false,
    isNavigatorOnline: () => true,
    subscribeSseState: null,
    subscribeWindowEvents: null,
  });

  const controller = api.mountNetworkStatusControl({
    doc,
    win: ctx,
    button: btn,
    monitor,
    now: () => nowMs,
    githubEnabled: true,
    loadEventLogPlugin: async () => ({
      mountLiveMinibrowser: () => ({
        refresh(opts) {
          calls.push({ fn: "refresh", animate: opts?.animate ?? true });
        },
        cancelAnimations() {
          calls.push({ fn: "cancelAnimations" });
        },
        setView() {},
        setCategories() {},
        getCategories: () => ["api", "git_sync"],
        setFilter() {},
        getView: () => "timeline",
        getFilter: () => "network",
        dispose() {
          calls.push({ fn: "dispose" });
        },
      }),
    }),
  });

  await monitor.pollNow();
  controller.open("timeline");
  await settle();
  assert.equal(calls.length, 0, "initial mount does not invoke redundant refresh");

  // Live poll 250 ms later with a new API request triggers animated refresh immediately.
  nowMs += 250;
  tick = 1;
  await monitor.pollNow();
  await settle();
  assert.deepEqual(calls, [{ fn: "refresh", animate: true }]);

  // Another live poll 250 ms later triggers immediately (not throttled to 1000 ms).
  nowMs += 250;
  tick = 2;
  await monitor.pollNow();
  await settle();
  assert.deepEqual(calls, [
    { fn: "refresh", animate: true },
    { fn: "refresh", animate: true },
  ]);

  // Closing cancels any in-flight row animations; reopening refreshes with animate: false.
  calls.length = 0;
  controller.close();
  assert.deepEqual(calls, [{ fn: "cancelAnimations" }]);

  calls.length = 0;
  controller.open("timeline");
  await settle();
  assert.deepEqual(calls, [{ fn: "refresh", animate: false }]);

  controller.dispose();
  monitor.dispose();
}

async function main() {
  await runEventLogRowAnimationTests();
  await runHealthStatusSyncTests();
  console.log("event-log row animation behavior: all invariants passed");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
