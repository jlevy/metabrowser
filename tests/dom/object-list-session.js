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
    this.scrollTop = 0;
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
    const dispatchKey = (key) =>
      handle.element.dispatchEvent({
        type: "keydown",
        key,
        altKey: false,
        ctrlKey: false,
        metaKey: false,
        preventDefault() {},
      });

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
    col.emit([
      makePR(0, "Newest"),
      makePR(1, "Alpha updated"),
      makePR(2, "Beta"),
      makePR(3, "Gamma"),
    ]);

    const firstItemAfter = handle.element.childNodes.find((n) => n.dataset?.objectId === "1");
    const avatarAfterUpdate =
      firstItemAfter.childNodes[0].childNodes[1].childNodes[0].childNodes[0];

    steps.push({
      step: "pane keyboard contract, disclosure, sections, and in-place live update",
      expandedAfterRight,
      activationsAfterJ,
      activationsAfterEnter: activations,
      focusPreserved: doc.activeElement === focusedLinkBeforeUpdate,
      disclosurePreserved: handle.state().expanded.includes("pull-request\u00001"),
      avatarNodePreserved: avatarBeforeUpdate === avatarAfterUpdate,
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

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
