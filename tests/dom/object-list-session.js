// Browserless session: `static/object-list.js` (`createVariableWindow`, `createListModel`,
// and `mountList`) against a lightweight DOM stand-in. Covers variable-height windowing,
// compact unwindowed Overview slices, both keyboard contracts (`enter` and `move`),
// disclosure, `sectionOf`, automatic in-place updates preserving focus/disclosures/avatar
// `<img>` nodes/scroll anchor, skeleton delay, header fallback on throwing views, and
// disposal.
//
// `node tests/dom/object-list-session.js` prints the record;
// `tests/test_object_list_session.py` holds it to its invariants.

const path = require("node:path");
const { pathToFileURL } = require("node:url");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...args) => {
  if (!String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    emitWarning.call(process, warning, ...args);
  }
};

class FakeNode {
  constructor(ownerDocument, tagName) {
    this.ownerDocument = ownerDocument;
    this.tagName = tagName;
    this.parentNode = null;
    this.childNodes = [];
    this.attributes = new Map();
    this.dataset = {};
    this.style = {};
    this.hidden = false;
    this._scrollTop = 0;
    this.clientHeight = 200;
    this._text = "";
    this._classes = new Set();
    this._listeners = new Map();
    this._rectHeight = 50;
    this.classList = {
      add: (...names) => {
        for (const n of names) {
          if (n) {
            this._classes.add(n);
          }
        }
      },
      remove: (...names) => {
        for (const n of names) {
          this._classes.delete(n);
        }
      },
      contains: (name) => this._classes.has(name),
    };
  }
  get className() {
    return [...this._classes].join(" ");
  }
  set className(value) {
    this._classes = new Set(String(value).split(/\s+/).filter(Boolean));
  }
  get _layoutHeight() {
    if (this.style.height) {
      const parsed = Number.parseFloat(this.style.height);
      if (Number.isFinite(parsed)) {
        return parsed;
      }
    }
    if (
      this.classList.contains("mb-object-item") ||
      this.classList.contains("mb-object-section-heading") ||
      this.classList.contains("mb-object-row-skeleton") ||
      this.classList.contains("mb-object-empty")
    ) {
      return this._rectHeight;
    }
    return this.childNodes.reduce((sum, child) => sum + child._layoutHeight, 0);
  }
  get scrollHeight() {
    if (this.childNodes.length === 0) {
      return this.clientHeight;
    }
    return Math.max(
      this.clientHeight,
      this.childNodes.reduce((sum, child) => sum + child._layoutHeight, 0),
    );
  }
  get scrollTop() {
    return this._scrollTop;
  }
  set scrollTop(value) {
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) {
      this._scrollTop = 0;
      return;
    }
    const maxScrollTop = Math.max(0, this.scrollHeight - this.clientHeight);
    this._scrollTop = Math.min(Math.max(0, numeric), maxScrollTop);
  }
  get isConnected() {
    let cur = this;
    while (cur.parentNode) {
      cur = cur.parentNode;
    }
    return cur === this.ownerDocument.body;
  }
  get firstChild() {
    return this.childNodes[0] ?? null;
  }
  get firstElementChild() {
    return this.childNodes[0] ?? null;
  }
  get nextSibling() {
    if (!this.parentNode) {
      return null;
    }
    const idx = this.parentNode.childNodes.indexOf(this);
    return idx >= 0 ? (this.parentNode.childNodes[idx + 1] ?? null) : null;
  }
  get textContent() {
    if (this.childNodes.length === 0) {
      return this._text;
    }
    return this.childNodes.map((c) => c.textContent).join("");
  }
  set textContent(value) {
    this.childNodes = [];
    this._text = String(value);
  }
  get href() {
    return this.attributes.get("href") ?? "";
  }
  set href(value) {
    this.attributes.set("href", String(value));
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  removeAttribute(name) {
    this.attributes.delete(name);
  }
  appendChild(child) {
    if (child.tagName === "#fragment") {
      for (const item of [...child.childNodes]) {
        this.appendChild(item);
      }
      child.childNodes = [];
      return child;
    }
    if (child.parentNode) {
      child.parentNode.removeChild(child);
    }
    child.parentNode = this;
    this.childNodes.push(child);
    return child;
  }
  append(...nodes) {
    for (const node of nodes) {
      this.appendChild(node);
    }
  }
  insertBefore(child, reference) {
    if (child.parentNode) {
      child.parentNode.removeChild(child);
    }
    child.parentNode = this;
    if (reference === null) {
      this.childNodes.push(child);
      return child;
    }
    const idx = this.childNodes.indexOf(reference);
    if (idx === -1) {
      this.childNodes.push(child);
    } else {
      this.childNodes.splice(idx, 0, child);
    }
    return child;
  }
  removeChild(child) {
    const idx = this.childNodes.indexOf(child);
    if (idx >= 0) {
      this.childNodes.splice(idx, 1);
      child.parentNode = null;
    }
    return child;
  }
  remove() {
    if (this.parentNode) {
      this.parentNode.removeChild(this);
    }
  }
  replaceChildren(...nodes) {
    for (const child of [...this.childNodes]) {
      child.parentNode = null;
    }
    this.childNodes = [];
    for (const node of nodes) {
      this.appendChild(node);
    }
  }
  addEventListener(type, fn) {
    if (!this._listeners.has(type)) {
      this._listeners.set(type, new Set());
    }
    this._listeners.get(type).add(fn);
  }
  removeEventListener(type, fn) {
    this._listeners.get(type)?.delete(fn);
  }
  dispatchEvent(event) {
    for (const fn of [...(this._listeners.get(event.type) ?? [])]) {
      fn(event);
    }
  }
  focus() {
    this.ownerDocument.activeElement = this;
    this.dispatchEvent({ type: "focus" });
  }
  getBoundingClientRect() {
    let top = 0;
    if (this.parentNode) {
      for (const sibling of this.parentNode.childNodes) {
        if (sibling === this) {
          break;
        }
        const h = sibling.style.height
          ? Number.parseFloat(sibling.style.height)
          : sibling._rectHeight;
        top += Number.isFinite(h) ? h : 50;
      }
    }
    const height = this.style.height ? Number.parseFloat(this.style.height) : this._rectHeight;
    return { top, bottom: top + height, height };
  }
}

function createFakeDocument() {
  const doc = {
    activeElement: null,
    defaultView: null,
    createElement(tag) {
      return new FakeNode(doc, tag.toUpperCase());
    },
    createDocumentFragment() {
      return new FakeNode(doc, "#fragment");
    },
  };
  doc.body = new FakeNode(doc, "BODY");
  return doc;
}

function createMockCollection(initialRows, initialFreshness = "current") {
  let rows = initialRows.slice();
  let freshness = initialFreshness;
  const listeners = new Set();
  return {
    rows: () => rows,
    freshness: () => freshness,
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    emit(nextRows, nextFreshness = freshness) {
      rows = nextRows.slice();
      freshness = nextFreshness;
      for (const fn of [...listeners]) {
        fn();
      }
    },
  };
}

function createMockStore() {
  const views = new Map();
  return {
    get: () => undefined,
    subscribe: () => () => {},
    registerView(type, shape, spec) {
      views.set(`${type}\0${shape}`, spec);
    },
    getView(type, shape) {
      return views.get(`${type}\0${shape}`) ?? null;
    },
  };
}

function makePR(
  n,
  title,
  updatedAt = "2026-12-19T12:00:00Z",
  avatarUrl = "https://avatars.example/ada.png",
) {
  return {
    type: "pull-request",
    id: String(n),
    href: `/pull/${n}`,
    title,
    updated_at: updatedAt,
    actor: { name: "Ada", login: "ada", avatar_url: avatarUrl },
    section: n <= 2 ? "Today" : "Earlier",
    hasFiles: n === 1,
  };
}

async function main() {
  const listModulePath = path.resolve(__dirname, "../../src/metabrowser/static/object-list.js");
  const mod = await import(pathToFileURL(listModulePath).href);
  const steps = [];

  // 1. Variable-height windowing keeps focused and current rows mounted off-screen.
  {
    const win = mod.createVariableWindow({ estimate: 50, overscan: 1 });
    const keys = Array.from({ length: 100 }, (_, i) => `pull-request\u0000${i + 1}`);
    win.setKeys(keys);
    win.measure("pull-request\u00001", 120);
    const slices = win.range(2500, 2700, ["pull-request\u00001", "pull-request\u000099"]);
    const mountedKeys = slices.filter((s) => s.kind === "row").map((s) => s.key);
    const gapCount = slices.filter((s) => s.kind === "gap").length;
    steps.push({
      step: "variable-height windowing protects focused and current rows",
      totalHeight: win.totalHeight(),
      firstKept: mountedKeys.includes("pull-request\u00001"),
      lastKept: mountedKeys.includes("pull-request\u000099"),
      mountedCount: mountedKeys.length,
      gapCount,
    });
  }

  // 2. Compact unwindowed Overview slice (`density: "compact"`, `windowed: false`, `limit: 2`).
  {
    const doc = createFakeDocument();
    const container = doc.createElement("div");
    doc.body.appendChild(container);
    const store = createMockStore();
    const seenDensities = [];
    store.registerView("pull-request", "wide-row", {
      describe(obj, ctx) {
        seenDensities.push(ctx.density);
        return { title: obj.title, compact: ctx.density === "compact" };
      },
      paint(frame, desc) {
        const span = frame.element.ownerDocument.createElement("span");
        span.textContent = desc.title;
        frame.slots.title.replaceChildren(span);
        return {
          update(next) {
            span.textContent = next.title;
          },
          dispose() {},
        };
      },
    });

    const col = createMockCollection([
      makePR(1, "First"),
      makePR(2, "Second"),
      makePR(3, "Third"),
      makePR(4, "Fourth"),
    ]);
    const handle = mod.mountList(container, {
      collection: col,
      store,
      shape: "wide-row",
      density: "compact",
      windowed: false,
      limit: 2,
    });

    const items = handle.element.childNodes;
    steps.push({
      step: "compact unwindowed Overview slice honors limit and density",
      renderedCount: items.length,
      hasCompactClass: handle.element.classList.contains("mb-object-list--compact"),
      hasUnwindowedClass: handle.element.classList.contains("mb-object-list--unwindowed"),
      seenDensities,
    });
    handle.dispose();
  }

  // 3. Keyboard contracts (`enter` vs `move`), sections, disclosure, and in-place update preserving focus & avatar `<img>`.
  {
    const doc = createFakeDocument();
    const container = doc.createElement("div");
    doc.body.appendChild(container);
    const store = createMockStore();
    let imgCreations = 0;

    store.registerView("pull-request", "wide-row", {
      describe(obj) {
        return { title: obj.title, avatarUrl: obj.actor?.avatar_url ?? null };
      },
      paint(frame, initial) {
        const d = frame.element.ownerDocument;
        const img = d.createElement("img");
        imgCreations += 1;
        img.setAttribute("src", initial.avatarUrl ?? "");
        const titleEl = d.createElement("span");
        frame.slots.lead.replaceChildren(img);
        frame.slots.title.replaceChildren(titleEl);
        const apply = (desc) => {
          titleEl.textContent = desc.title;
          if (img.getAttribute("src") !== (desc.avatarUrl ?? "")) {
            img.setAttribute("src", desc.avatarUrl ?? "");
          }
        };
        apply(initial);
        return { update: apply, dispose() {} };
      },
    });

    const activations = [];
    const col = createMockCollection([makePR(1, "Alpha"), makePR(2, "Beta"), makePR(3, "Gamma")]);

    const handle = mod.mountList(container, {
      collection: col,
      store,
      shape: "wide-row",
      windowed: false,
      activation: "enter",
      sectionOf: (obj) => obj.section,
      canExpand: (obj) => Boolean(obj.hasFiles),
      renderChildren(host, obj) {
        const child = host.ownerDocument.createElement("div");
        child.textContent = `files-of-${obj.id}`;
        host.appendChild(child);
      },
      onActivate: (obj, detail) => activations.push({ id: obj.id, replace: detail.replace }),
    });

    // Focus first row, expand via ArrowRight, verify disclosure opens.
    handle.focusRow();
    const dispatchKey = (key, extra = {}) => {
      let prevented = false;
      handle.element.dispatchEvent({
        type: "keydown",
        key,
        altKey: false,
        ctrlKey: false,
        metaKey: false,
        target: doc.activeElement ?? handle.element,
        get defaultPrevented() {
          return prevented;
        },
        preventDefault() {
          prevented = true;
        },
        ...extra,
      });
      return prevented;
    };

    // Modifier chords (Command, Control, Option) must never be cancelled or move focus (A11).
    const focusBeforeChords = handle.state().focused;
    const chordDefaultPrevented = [];
    for (const modifier of ["altKey", "ctrlKey", "metaKey"]) {
      for (const chordKey of ["ArrowDown", "j", "J", "Enter", "Home", "End"]) {
        chordDefaultPrevented.push(dispatchKey(chordKey, { [modifier]: true }));
      }
    }
    const modifierChordsUntouched =
      chordDefaultPrevented.every((p) => p === false) &&
      handle.state().focused === focusBeforeChords &&
      activations.length === 0;

    dispatchKey("ArrowRight");
    const expandedAfterRight = handle.state().expanded;

    // Move focus down with 'j' (does NOT activate in `enter` mode), then Enter activates.
    dispatchKey("j");
    const activationsAfterJ = activations.length;
    dispatchKey("Enter");
    const focusedLinkBeforeUpdate = doc.activeElement;
    const firstItem = handle.element.childNodes.find((n) => n.dataset?.objectId === "1");
    const avatarBeforeUpdate = firstItem.childNodes[0].childNodes[1].childNodes[0].childNodes[0];

    // Live update prepends a new pull request and updates pull request 1's title in place.
    const earlierHeadingBefore = handle.element.childNodes.find(
      (n) =>
        n.classList?.contains("mb-object-section-heading") && n.dataset?.sectionId === "Earlier",
    );
    col.emit([
      makePR(0, "Newest"),
      makePR(1, "Alpha updated"),
      makePR(2, "Beta"),
      makePR(3, "Gamma"),
    ]);

    const firstItemAfter = handle.element.childNodes.find((n) => n.dataset?.objectId === "1");
    const avatarAfterUpdate =
      firstItemAfter.childNodes[0].childNodes[1].childNodes[0].childNodes[0];
    const earlierHeadingAfter = handle.element.childNodes.find(
      (n) =>
        n.classList?.contains("mb-object-section-heading") && n.dataset?.sectionId === "Earlier",
    );

    steps.push({
      step: "pane keyboard contract, disclosure, sections, and in-place live update",
      modifierChordsUntouched,
      expandedAfterRight,
      activationsAfterJ,
      activationsAfterEnter: activations,
      focusPreserved: doc.activeElement === focusedLinkBeforeUpdate,
      disclosurePreserved: handle.state().expanded.includes("pull-request\u00001"),
      avatarNodePreserved: avatarBeforeUpdate === avatarAfterUpdate,
      sectionHeadingNodePreservedOnPrepend: earlierHeadingBefore === earlierHeadingAfter,
      imgCreations,
      sectionHeadings: handle.element.childNodes
        .filter((n) => n.classList?.contains("mb-object-section-heading"))
        .map((n) => n.textContent),
    });
    handle.dispose();
  }

  // 4. `activation: "move"` keyboard contract + header fallback on throwing views + disposal.
  {
    const doc = createFakeDocument();
    const container = doc.createElement("div");
    doc.body.appendChild(container);
    const store = createMockStore();
    const errors = [];
    const origError = console.error;
    console.error = (...args) => errors.push(String(args[0]));

    store.registerView("pull-request", "nav-row", {
      describe() {
        throw new Error("boom in describe");
      },
      paint() {},
    });

    const moveActivations = [];
    const col = createMockCollection([makePR(10, "Ten"), makePR(11, "Eleven")]);
    const handle = mod.mountList(container, {
      collection: col,
      store,
      shape: "nav-row",
      windowed: false,
      activation: "move",
      onActivate: (obj, detail) => moveActivations.push({ id: obj.id, replace: detail.replace }),
    });

    handle.focusRow();
    handle.element.dispatchEvent({
      type: "keydown",
      key: "ArrowDown",
      altKey: false,
      ctrlKey: false,
      metaKey: false,
      preventDefault() {},
    });

    const fallbackTitles = handle.element.childNodes.map((item) => item.textContent);
    handle.dispose();
    console.error = origError;

    steps.push({
      step: "nav move activation, single-logged throwing-view fallback, and disposal",
      moveActivations,
      loggedErrorCount: errors.length,
      fallbackHasTitle: fallbackTitles.every((t) => t.includes("Ten") || t.includes("Eleven")),
      disposedContainerEmpty: container.childNodes.length === 0,
    });
  }

  // 5. Delayed loading skeletons and scroll-anchor preservation during scrolled live prepend.
  {
    const doc = createFakeDocument();
    const scroller = doc.createElement("div");
    scroller.clientHeight = 150;
    const container = doc.createElement("div");
    scroller.appendChild(container);
    doc.body.appendChild(scroller);
    const store = createMockStore();
    store.registerView("pull-request", "wide-row", {
      describe: (obj) => ({ title: obj.title }),
      paint(frame, initial) {
        const span = frame.element.ownerDocument.createElement("span");
        frame.slots.title.replaceChildren(span);
        const apply = (desc) => {
          span.textContent = desc.title;
        };
        apply(initial);
        return { update: apply, dispose() {} };
      },
    });

    const pendingCol = createMockCollection([], "pending");
    const handle = mod.mountList(container, {
      collection: pendingCol,
      store,
      shape: "wide-row",
      windowed: true,
      rowEstimate: 50,
      scrollRoot: scroller,
    });

    const skeletonsImmediate = handle.element.childNodes.filter((n) =>
      n.classList?.contains("mb-object-row-skeleton"),
    ).length;
    await new Promise((resolve) => setTimeout(resolve, 90));
    const skeletonsAfterDelay = handle.element.childNodes.filter((n) =>
      n.classList?.contains("mb-object-row-skeleton"),
    ).length;

    // Emit initial 20 items, scroll down so row #6 is anchored, then prepend 3 new rows.
    const baseItems = Array.from({ length: 20 }, (_, i) => makePR(i + 1, `PR ${i + 1}`));
    pendingCol.emit(baseItems, "current");
    scroller.scrollTop = 250; // row index 5 (id="6") sits at offset 250
    scroller.dispatchEvent({ type: "scroll" });

    const prepended = [
      makePR(101, "New A"),
      makePR(102, "New B"),
      makePR(103, "New C"),
      ...baseItems,
    ];
    pendingCol.emit(prepended, "current");
    const scrollTopAfterPrepend = scroller.scrollTop;
    handle.dispose();

    steps.push({
      step: "loading skeleton delay and scrolled live-prepend anchor preservation",
      skeletonsImmediate,
      skeletonsAfterDelay,
      scrollTopAfterPrepend,
    });
  }

  // 6. Initial & virtual re-mount disclosure state and fresh object/position closures (A2).
  {
    const doc = createFakeDocument();
    const scroller = doc.createElement("div");
    scroller.clientHeight = 150;
    const container = doc.createElement("div");
    scroller.appendChild(container);
    doc.body.appendChild(scroller);

    const storeObjects = new Map();
    const storeListeners = new Map();
    const observedPositions = new Map();
    const liveStore = {
      get: (ref) => storeObjects.get(mod.objectRefKey(ref)),
      subscribe(ref, fn) {
        const key = mod.objectRefKey(ref);
        if (!storeListeners.has(key)) {
          storeListeners.set(key, new Set());
        }
        storeListeners.get(key).add(fn);
        return () => storeListeners.get(key)?.delete(fn);
      },
      put(obj) {
        const key = mod.objectRefKey(obj);
        storeObjects.set(key, obj);
        for (const fn of [...(storeListeners.get(key) ?? [])]) {
          fn(obj);
        }
      },
      views: new Map(),
      registerView(type, shape, spec) {
        this.views.set(`${type}\0${shape}`, spec);
      },
      getView(type, shape) {
        return this.views.get(`${type}\0${shape}`) ?? null;
      },
    };
    liveStore.registerView("pull-request", "wide-row", {
      describe(obj, ctx) {
        observedPositions.set(obj.id, ctx.position);
        return { title: obj.title };
      },
      paint(frame, desc) {
        const span = frame.element.ownerDocument.createElement("span");
        span.textContent = desc.title;
        frame.slots.title.replaceChildren(span);
        return {
          update(next) {
            span.textContent = next.title;
          },
          dispose() {},
        };
      },
    });

    const items = Array.from({ length: 30 }, (_, i) => makePR(i + 1, `PR ${i + 1}`));
    for (const item of items) {
      liveStore.put(item);
    }
    const col = createMockCollection(items);
    const handle = mod.mountList(container, {
      collection: col,
      store: liveStore,
      shape: "wide-row",
      windowed: true,
      rowEstimate: 50,
      overscan: 1,
      scrollRoot: scroller,
      canExpand: (obj) => Boolean(obj.hasFiles),
      renderChildren(host, obj) {
        const el = host.ownerDocument.createElement("div");
        el.textContent = `children-${obj.id}`;
        host.appendChild(el);
      },
    });

    const item1 = handle.element.childNodes.find((n) => n.dataset?.objectId === "1");
    const item2 = handle.element.childNodes.find((n) => n.dataset?.objectId === "2");
    const toggle1 = item1.childNodes[0].childNodes[0];
    const toggle2 = item2.childNodes[0].childNodes[0];
    const initialDisclosureClean =
      toggle1.hidden === false &&
      toggle1.getAttribute("aria-expanded") === "false" &&
      item1.getAttribute("aria-expanded") === "false" &&
      toggle2.hidden === true &&
      item2.getAttribute("aria-expanded") === null;

    // Expand row 1 via its toggle button, move focus far away, scroll row 1 out and back in.
    toggle1.dispatchEvent({ type: "click", preventDefault() {}, stopPropagation() {} });
    // Move focus to row 25 so row 1 is not protected when scrolled away.
    scroller.scrollTop = 1200;
    scroller.dispatchEvent({ type: "scroll" });
    const row25 = handle.element.childNodes.find((n) => n.dataset?.objectId === "25");
    row25.childNodes[0].childNodes[1].focus();
    scroller.dispatchEvent({ type: "scroll" });
    const row1UnmountedWhileFar = !handle.element.childNodes.some(
      (n) => n.dataset?.objectId === "1",
    );
    // Scroll back to top: row 1 re-mounts with childrenHost visible and children rendered (A2).
    scroller.scrollTop = 0;
    scroller.dispatchEvent({ type: "scroll" });
    const item1Remounted = handle.element.childNodes.find((n) => n.dataset?.objectId === "1");
    const childrenHostRemounted = item1Remounted.childNodes[1];
    const remountedExpandedWithChildren =
      childrenHostRemounted.hidden === false &&
      childrenHostRemounted.textContent === "children-1" &&
      item1Remounted.getAttribute("aria-expanded") === "true";

    // Row 2 becomes expandable on update and receives a new title; clicking its toggle works.
    const updated2 = { ...items[1], title: "Item two now expandable", hasFiles: true };
    liveStore.put(updated2);
    const item2After = handle.element.childNodes.find((n) => n.dataset?.objectId === "2");
    const toggle2After = item2After.childNodes[0].childNodes[0];
    const labelUpdated =
      toggle2After.hidden === false &&
      toggle2After.getAttribute("aria-label") === "Toggle details for Item two now expandable";
    toggle2After.dispatchEvent({ type: "click", preventDefault() {}, stopPropagation() {} });
    const becameExpandableAndClicked = handle.state().expanded.includes("pull-request\u00002");

    // Prepend a new row, then emit a store update on row 1; context.position must be 1, not stale 0.
    const prependedItem = makePR(999, "Prepended");
    liveStore.put(prependedItem);
    col.emit([prependedItem, ...items]);
    liveStore.put({ ...items[0], title: "Item one store update" });
    const storeUpdateUsedFreshPosition = observedPositions.get("1") === 1;

    handle.dispose();
    steps.push({
      step: "disclosure initialization on mount/remount and fresh object/position closures",
      initialDisclosureClean,
      row1UnmountedWhileFar,
      remountedExpandedWithChildren,
      labelUpdated,
      becameExpandableAndClicked,
      storeUpdateUsedFreshPosition,
    });
  }

  // 7. Virtualized O(log N + visible) scroll, section measurement, and large live prepend without blank viewport (A3).
  {
    const doc = createFakeDocument();
    const scroller = doc.createElement("div");
    scroller.clientHeight = 150;
    const container = doc.createElement("div");
    scroller.appendChild(container);
    doc.body.appendChild(scroller);

    let describeCalls = 0;
    let updateCalls = 0;
    let sectionOfCalls = 0;
    let collectionRowsCalls = 0;

    const store = createMockStore();
    store.registerView("pull-request", "wide-row", {
      describe(obj) {
        describeCalls += 1;
        return { title: obj.title };
      },
      paint(frame, desc) {
        const span = frame.element.ownerDocument.createElement("span");
        span.textContent = desc.title;
        frame.slots.title.replaceChildren(span);
        return {
          update(next) {
            updateCalls += 1;
            span.textContent = next.title;
          },
          dispose() {},
        };
      },
    });

    const bigList = Array.from({ length: 200 }, (_, i) => makePR(i + 1, `PR ${i + 1}`));
    const baseCol = createMockCollection(bigList);
    const countedCol = {
      rows() {
        collectionRowsCalls += 1;
        return baseCol.rows();
      },
      freshness: () => baseCol.freshness(),
      subscribe: (fn) => baseCol.subscribe(fn),
      emit: (rows, f) => baseCol.emit(rows, f),
    };

    const handle = mod.mountList(container, {
      collection: countedCol,
      store,
      shape: "wide-row",
      windowed: true,
      rowEstimate: 50,
      overscan: 2,
      scrollRoot: scroller,
      sectionOf(obj) {
        sectionOfCalls += 1;
        return obj.id === "1" || obj.id === "2" ? "Today" : "Earlier";
      },
    });

    // Give mounted section headings a non-default measured height (28px) and verify measurement.
    for (const child of handle.element.childNodes) {
      if (child.classList?.contains("mb-object-section-heading")) {
        child._rectHeight = 28;
      }
    }
    handle.sync();

    // Scroll by 5px: must NOT rebuild entries, call collection.rows(), or re-patch mounted rows (A3).
    const beforeScroll = { describeCalls, updateCalls, sectionOfCalls, collectionRowsCalls };
    const spacersBeforeScroll = handle.element.childNodes.filter((n) =>
      n.classList?.contains("mb-object-spacer"),
    );
    scroller.scrollTop = 5;
    scroller.dispatchEvent({ type: "scroll" });
    const scrollDelta = {
      describeDelta: describeCalls - beforeScroll.describeCalls,
      updateDelta: updateCalls - beforeScroll.updateCalls,
      sectionOfDelta: sectionOfCalls - beforeScroll.sectionOfCalls,
      collectionRowsDelta: collectionRowsCalls - beforeScroll.collectionRowsCalls,
    };
    const spacersAfterScroll = handle.element.childNodes.filter((n) =>
      n.classList?.contains("mb-object-spacer"),
    );
    const spacerReused =
      spacersBeforeScroll.length > 0 && spacersBeforeScroll[0] === spacersAfterScroll[0];
    // Total virtual height = 200 rows * 50px + 2 measured section headings * 28px = 10056px (A3).
    const virtualTotalHeight = handle.element.childNodes.reduce(
      (sum, child) =>
        sum +
        (child.style?.height ? Number.parseFloat(child.style.height) : (child._rectHeight ?? 50)),
      0,
    );
    const sectionHeadingsMeasured = virtualTotalHeight === 200 * 50 + 2 * 28;

    // Large live prepend (15 rows = 750px) above scrollTop = 250 must anchor BEFORE range() so
    // the anchor row stays mounted immediately with zero blank viewport (A3).
    handle.dispose();
    const scroller2 = doc.createElement("div");
    scroller2.clientHeight = 150;
    const container2 = doc.createElement("div");
    scroller2.appendChild(container2);
    doc.body.appendChild(scroller2);
    const prependBase = Array.from({ length: 20 }, (_, i) => makePR(i + 1, `PR ${i + 1}`));
    const prependCol = createMockCollection(prependBase);
    const handle2 = mod.mountList(container2, {
      collection: prependCol,
      store,
      shape: "wide-row",
      windowed: true,
      rowEstimate: 50,
      overscan: 2,
      scrollRoot: scroller2,
    });
    scroller2.scrollTop = 250; // anchor row is id="6" (index 5)
    scroller2.dispatchEvent({ type: "scroll" });
    const fifteen = Array.from({ length: 15 }, (_, i) => makePR(1000 + i, `Live ${i + 1}`));
    prependCol.emit([...fifteen, ...prependBase]);
    const scrollTopAfterLargePrepend = scroller2.scrollTop;
    const anchorMountedImmediately = handle2.element.childNodes.some(
      (n) => n.dataset?.objectId === "6",
    );
    handle2.dispose();

    steps.push({
      step: "virtualized scroll avoids rebuilds/repaints and large prepend keeps viewport populated",
      scrollDelta,
      spacerReused,
      sectionHeadingsMeasured,
      scrollTopAfterLargePrepend,
      anchorMountedImmediately,
    });
  }

  // 8. Interactive target guard, native Enter without onActivate, single onFocusChange, J/K, pending cleanup, collapsed focus, no-window fallback, setCurrent, and unsafe href sanitization (A6, A8, A9, A13).
  {
    const doc = createFakeDocument();
    const scroller = doc.createElement("div");
    scroller.clientHeight = 150;
    const container = doc.createElement("div");
    scroller.appendChild(container);
    doc.body.appendChild(scroller);

    const focusChanges = [];
    const activations = [];
    const currentSnapshots = new Map();
    const store = createMockStore();
    store.registerView("pull-request", "wide-row", {
      describe(obj, ctx) {
        currentSnapshots.set(obj.id, ctx.current);
        return { title: obj.title };
      },
      paint(frame, desc) {
        const span = frame.element.ownerDocument.createElement("span");
        span.textContent = desc.title;
        frame.slots.title.replaceChildren(span);
        return {
          update(next) {
            span.textContent = next.title;
          },
          dispose() {},
        };
      },
    });

    const rows = [
      { ...makePR(1, "One"), href: "javascript:alert(1)" },
      makePR(2, "Two"),
      makePR(3, "Three"),
      ...Array.from({ length: 15 }, (_, i) => makePR(i + 4, `Row ${i + 4}`)),
    ];
    const col = createMockCollection(rows);
    const handle = mod.mountList(container, {
      collection: col,
      store,
      shape: "wide-row",
      windowed: true,
      rowEstimate: 50,
      overscan: 1,
      scrollRoot: scroller,
      sectionOf: (obj) => ({
        id: obj.section,
        label: obj.section,
        collapsible: true,
      }),
      canExpand: (obj) => obj.id === "1",
      renderChildren(host) {
        const btn = host.ownerDocument.createElement("button");
        btn.textContent = "Child action";
        host.appendChild(btn);
      },
      onActivate: (obj) => activations.push(obj.id),
      onFocusChange: (obj) => focusChanges.push(obj.id),
    });

    // Unsafe javascript: href is sanitized to "#" defensively in object-list.js.
    const firstItem = handle.element.childNodes.find((n) => n.dataset?.objectId === "1");
    const sanitizedUnsafeHref = firstItem.childNodes[0].childNodes[1].href === "#";

    // Expand row 1 so we have a real child button inside `.mb-object-children`.
    firstItem.childNodes[0].childNodes[0].dispatchEvent({
      type: "click",
      preventDefault() {},
      stopPropagation() {},
    });
    const sectionToggle = handle.element.childNodes.find((n) =>
      n.classList?.contains("mb-object-section-heading"),
    ).childNodes[0];
    const disclosureToggle = firstItem.childNodes[0].childNodes[0];
    const childButton = firstItem.childNodes[1].childNodes[0];

    const fireEnterOn = (target) => {
      let prevented = false;
      handle.element.dispatchEvent({
        type: "keydown",
        key: "Enter",
        target,
        altKey: false,
        ctrlKey: false,
        metaKey: false,
        get defaultPrevented() {
          return prevented;
        },
        preventDefault() {
          prevented = true;
        },
      });
      return prevented;
    };

    const interactiveTargetsIgnored =
      fireEnterOn(sectionToggle) === false &&
      fireEnterOn(disclosureToggle) === false &&
      fireEnterOn(childButton) === false &&
      activations.length === 0;

    // Uppercase J / K move focus and fire onFocusChange ONCE per step (A6).
    handle.focusRow();
    const fireNavKey = (key) => {
      handle.element.dispatchEvent({
        type: "keydown",
        key,
        target: doc.activeElement,
        altKey: false,
        ctrlKey: false,
        metaKey: false,
        preventDefault() {},
      });
    };
    fireNavKey("J");
    fireNavKey("K");
    const focusChangesForJThenK = focusChanges.slice();

    // Collapsing "Today" section keeps focus on visible "Earlier" row and refuses hidden focus (A8).
    sectionToggle.dispatchEvent({ type: "click" });
    const focusedAfterCollapse = handle.state().focused;
    const modelCheck = mod.createListModel({
      sectionOf: (obj) => ({ id: obj.section, label: obj.section, collapsible: true }),
    });
    modelCheck.setObjects(rows.slice(0, 4));
    modelCheck.setSectionCollapsed("Today", true);
    const hiddenFocusRejected = modelCheck.setFocus("pull-request\u00001") === false;

    // setCurrent() on an off-screen row mounts it and re-describes context.current (A8).
    handle.setCurrent({ type: "pull-request", id: "18" });
    const offscreenCurrentMounted =
      handle.element.childNodes.some((n) => n.dataset?.objectId === "18") &&
      currentSnapshots.get("18") === true;

    // Transitioning from populated windowed/sectioned list to empty "pending" clears sections & spacers immediately (A8).
    col.emit([], "pending");
    const childrenImmediatelyOnPending = handle.element.childNodes.length;
    handle.dispose();

    // Omitting `onActivate` leaves native Enter navigation un-cancelled (A6), and omitting `store`
    // works cleanly when `window` is undefined in Node (A8).
    const container3 = doc.createElement("div");
    doc.body.appendChild(container3);
    const nativeCol = createMockCollection([makePR(1, "Native")]);
    const nativeHandle = mod.mountList(container3, {
      collection: nativeCol,
      windowed: false,
    });
    nativeHandle.focusRow();
    let nativeEnterPrevented = false;
    nativeHandle.element.dispatchEvent({
      type: "keydown",
      key: "Enter",
      target: doc.activeElement,
      altKey: false,
      ctrlKey: false,
      metaKey: false,
      preventDefault() {
        nativeEnterPrevented = true;
      },
    });
    nativeHandle.dispose();

    // objectRefKey includes parent references consistently with MetabrowserObjectStore (A9/A13).
    const parentKeysDistinct =
      mod.objectRefKey({
        type: "changed-file",
        id: "README.md",
        parent: { type: "pull-request", id: "1" },
      }) !==
      mod.objectRefKey({
        type: "changed-file",
        id: "README.md",
        parent: { type: "pull-request", id: "2" },
      });

    steps.push({
      step: "interactive target guards, single focus callback, J/K, pending cleanup, setCurrent, and href safety",
      sanitizedUnsafeHref,
      interactiveTargetsIgnored,
      focusChangesForJThenK,
      focusedAfterCollapse,
      hiddenFocusRejected,
      offscreenCurrentMounted,
      childrenImmediatelyOnPending,
      nativeEnterPrevented,
      parentKeysDistinct,
    });
  }

  // 9. Browser-accurate scrollTop clamping preserves live-prepend anchor near bottom (B1).
  {
    const doc = createFakeDocument();
    const scroller = doc.createElement("div");
    scroller.clientHeight = 150;
    const container = doc.createElement("div");
    scroller.appendChild(container);
    doc.body.appendChild(scroller);
    const store = createMockStore();
    store.registerView("pull-request", "wide-row", {
      describe: (obj) => ({ title: obj.title }),
      paint(frame, desc) {
        const span = frame.element.ownerDocument.createElement("span");
        span.textContent = desc.title;
        frame.slots.title.replaceChildren(span);
        return {
          update(next) {
            span.textContent = next.title;
          },
          dispose() {},
        };
      },
    });

    const baseRows = Array.from({ length: 20 }, (_, i) => makePR(i + 1, `PR ${i + 1}`));
    const col = createMockCollection(baseRows);
    const handle = mod.mountList(container, {
      collection: col,
      store,
      shape: "wide-row",
      windowed: true,
      rowEstimate: 50,
      overscan: 1,
      scrollRoot: scroller,
    });

    // Scroll all the way to the bottom: scrollHeight = 1000, clientHeight = 150, max scrollTop = 850.
    // Anchor row at offset 850 is index 17 (id="18").
    const preScrollHeight = scroller.scrollHeight;
    scroller.scrollTop = 850;
    scroller.dispatchEvent({ type: "scroll" });

    // Prepend 5 rows (+250px): target anchored scrollTop is 1100, which exceeds old max 850.
    // renderWindow() must grow DOM scrollHeight to 1250 BEFORE assigning scroller.scrollTop = 1100.
    const added = Array.from({ length: 5 }, (_, i) => makePR(2000 + i, `Live ${i + 1}`));
    col.emit([...added, ...baseRows]);

    const postScrollHeight = scroller.scrollHeight;
    const scrollTopAfterBottomPrepend = scroller.scrollTop;
    const mountedIdsAfterBottomPrepend = handle.element.childNodes
      .map((n) => n.dataset?.objectId)
      .filter(Boolean);
    handle.dispose();

    steps.push({
      step: "clamping scrollTop preserves anchor and viewport on live prepend near bottom",
      preScrollHeight,
      postScrollHeight,
      scrollTopAfterBottomPrepend,
      anchorMountedAtBottom: mountedIdsAfterBottomPrepend.includes("18"),
      bottomRowsMounted:
        mountedIdsAfterBottomPrepend.includes("19") && mountedIdsAfterBottomPrepend.includes("20"),
    });
  }

  // 10. Windowed labeled disclosures: sync/async remeasure(), scroll & focus stability, and inline dividers.
  {
    const doc = createFakeDocument();
    const scroller = doc.createElement("div");
    scroller.clientHeight = 200;
    const container = doc.createElement("div");
    scroller.appendChild(container);
    doc.body.appendChild(scroller);
    const store = createMockStore();
    store.registerView("pull-request", "wide-row", {
      describe: (obj) => ({ title: obj.title }),
      paint(frame, desc) {
        const span = frame.element.ownerDocument.createElement("span");
        span.textContent = desc.title;
        frame.slots.title.replaceChildren(span);
        return {
          update(next) {
            span.textContent = next.title;
          },
          dispose() {},
        };
      },
    });

    const rows = Array.from({ length: 12 }, (_, i) => ({
      ...makePR(i + 1, `PR ${i + 1}`),
      associated_count: i === 2 || i === 5 ? 3 : 0,
    }));
    const col = createMockCollection(rows);
    /** @type {(() => void) | null} */
    let triggerAsyncGrow = null;
    const handle = mod.mountList(container, {
      collection: col,
      store,
      shape: "wide-row",
      windowed: true,
      rowEstimate: 50,
      overscan: 2,
      scrollRoot: scroller,
      dividerBefore: (obj) =>
        obj.id === "4" ? { id: "horizon", label: "Older history begins here" } : null,
      canExpand: (obj) => Number(obj.associated_count || 0) > 0,
      disclosureLabel: (obj) =>
        Number(obj.associated_count || 0) > 0
          ? `Associated events (${obj.associated_count})`
          : null,
      renderChildren(host, obj, ctx) {
        const itemEl = host.parentNode;
        const placeholder = doc.createElement("div");
        placeholder.textContent = `Details for ${obj.id}`;
        host.replaceChildren(placeholder);
        // Simulate initial expanded height growth (50 -> 90), then async fill (90 -> 190).
        itemEl._rectHeight = 90;
        triggerAsyncGrow = () => {
          itemEl._rectHeight = 190;
          ctx?.remeasure();
        };
        return () => {
          itemEl._rectHeight = 50;
        };
      },
    });

    const dividerEl = handle.element.childNodes.find((n) =>
      n.classList?.contains("mb-object-divider"),
    );
    const dividerRendered =
      Boolean(dividerEl) &&
      dividerEl.getAttribute("role") === "separator" &&
      dividerEl.textContent === "Older history begins here";

    // Keyboard navigation skips the divider cleanly (row 3 -> row 4).
    const row3Item = handle.element.childNodes.find((n) => n.dataset?.objectId === "3");
    const row3Toggle = row3Item.childNodes.find((n) =>
      n.classList?.contains("mb-object-disclosure-row"),
    )?.childNodes[0];
    const labeledToggleOk =
      Boolean(row3Toggle) &&
      row3Toggle.classList.contains("mb-object-disclosure--labeled") &&
      row3Toggle.getAttribute("tabindex") === "0" &&
      row3Toggle.textContent === "Associated events (3)";

    const heightBeforeExpand = scroller.scrollHeight;
    row3Toggle.focus();
    row3Toggle.dispatchEvent({
      type: "click",
      preventDefault() {},
      stopPropagation() {},
    });
    const heightAfterSyncExpand = scroller.scrollHeight;
    const focusKeptOnToggleAfterSync = doc.activeElement === row3Toggle;

    // Async child payload grows row 3 from 90 -> 190 and calls ctx.remeasure()!
    triggerAsyncGrow?.();
    const heightAfterAsyncExpand = scroller.scrollHeight;
    const focusKeptOnToggleAfterAsync = doc.activeElement === row3Toggle;

    // Appending page 2 while scrolled down preserves scrollTop cleanly.
    scroller.scrollTop = 260;
    scroller.dispatchEvent({ type: "scroll" });
    const scrollBeforeAppend = scroller.scrollTop;
    const page2 = Array.from({ length: 10 }, (_, i) => makePR(100 + i, `Older ${i + 1}`));
    col.emit([...rows, ...page2]);
    const scrollAfterAppend = scroller.scrollTop;
    const heightAfterAppend = scroller.scrollHeight;

    // Collapsing row 3 via click shrinks scrollHeight cleanly.
    scroller.scrollTop = 0;
    scroller.dispatchEvent({ type: "scroll" });
    const row3Remounted = handle.element.childNodes.find((n) => n.dataset?.objectId === "3");
    const row3ToggleAgain = row3Remounted.childNodes.find((n) =>
      n.classList?.contains("mb-object-disclosure-row"),
    )?.childNodes[0];
    row3ToggleAgain.dispatchEvent({
      type: "click",
      preventDefault() {},
      stopPropagation() {},
    });
    const heightAfterCollapse = scroller.scrollHeight;
    handle.dispose();

    steps.push({
      step: "windowed labeled disclosures remeasure dynamically, preserve focus/scroll, and virtualize inline dividers",
      dividerRendered,
      labeledToggleOk,
      heightBeforeExpand,
      heightAfterSyncExpand,
      heightAfterAsyncExpand,
      heightAfterCollapse,
      focusKeptOnToggleAfterSync,
      focusKeptOnToggleAfterAsync,
      scrollBeforeAppend,
      scrollAfterAppend,
      heightAfterAppend,
    });
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
