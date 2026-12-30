// Browserless session: the table of contents of an untrusted document.
//
// Under the untrusted profile KPress's toc.js cannot run, so the server sends KPress's
// entries, anchored to the `user-content-` headings, and the page draws and runs its own
// table of contents (builtin_plugins/markdown/inert-toc.js). This session runs the
// production placeRendered (place-rendered.js, then inert-render.js) on the render recorded by
// tests/test_inert_toc.py in tests/fixtures/inert-toc-render.json -- Python's HTML parse
// of the server's inert HTML, rebuilt by the production static/inert-html.js -- then
// wires the table of contents in a scrolling viewport: the entry for the section at the
// reading line is active, a heading with no layout box is stepped past, the narrow toggle
// opens and closes the drawer, an entry click closes it, the toggle shows only once the
// reader has reached the document (toc-toggle.js), and disposal removes every listener.
// Paint, the real scroll, and the stylesheet's layout are the QA runbook's and
// tests/test_overview_readme_toc_chrome.py's.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(__dirname, "../..");
const recorded = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/inert-toc-render.json"), "utf8"),
);
const inertPath = path.join(repoRoot, "src/metabrowser/static/inert-html.js");
const sandbox = { window: {}, URL };
vm.runInNewContext(fs.readFileSync(inertPath, "utf8"), sandbox, { filename: inertPath });
const inert = sandbox.window.MetabrowserInertHtml;

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

// A small element tree: enough of the DOM for the modules under test, with selectors
// limited to compounds of a tag, classes, and attributes, optionally after `:scope >`.
class Listeners {
  constructor() {
    this.listeners = new Map();
  }
  addEventListener(type, listener) {
    const set = this.listeners.get(type) ?? new Set();
    set.add(listener);
    this.listeners.set(type, set);
  }
  removeEventListener(type, listener) {
    this.listeners.get(type)?.delete(listener);
  }
  dispatch(type, init = {}) {
    const event = {
      type,
      target: this,
      button: 0,
      defaultPrevented: false,
      preventDefault() {
        this.defaultPrevented = true;
      },
      ...init,
    };
    for (const listener of [...(this.listeners.get(type) ?? [])]) {
      listener(event);
    }
    return event;
  }
  count() {
    return [...this.listeners.values()].reduce((total, set) => total + set.size, 0);
  }
}

class Text {
  constructor(value, ownerDocument) {
    this.nodeType = 3;
    this.nodeValue = value;
    this.ownerDocument = ownerDocument;
    this.parentElement = null;
  }
  get textContent() {
    return this.nodeValue;
  }
}

class Element extends Listeners {
  constructor(tag, ownerDocument) {
    super();
    this.nodeType = 1;
    this.tagName = tag.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.attributes = new Map();
    this.childNodes = [];
    this.parentElement = null;
    this.scrollTop = 0;
    this.innerHTML = "";
    const element = this;
    this.classList = {
      add: (...names) => element.setClasses([...element.classes(), ...names]),
      contains: (name) => element.classes().includes(name),
      toggle(name, force) {
        const on = force ?? !element.classes().includes(name);
        element.setClasses(element.classes().filter((each) => each !== name));
        if (on) {
          element.setClasses([...element.classes(), name]);
        }
        return on;
      },
    };
  }
  classes() {
    return (this.getAttribute("class") ?? "").split(/\s+/).filter(Boolean);
  }
  setClasses(names) {
    this.setAttribute("class", [...new Set(names)].join(" "));
  }
  get className() {
    return this.getAttribute("class") ?? "";
  }
  set className(value) {
    this.setAttribute("class", value);
  }
  get textContent() {
    return this.childNodes.map((node) => node.textContent).join("");
  }
  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
  removeAttribute(name) {
    this.attributes.delete(name);
  }
  append(...nodes) {
    for (const node of nodes) {
      node.parentElement = this;
      this.childNodes.push(node);
    }
  }
  replaceChildren(...nodes) {
    this.childNodes = [];
    this.append(...nodes);
  }
  descendants() {
    return this.childNodes
      .filter((node) => node.nodeType === 1)
      .flatMap((node) => [node, ...node.descendants()]);
  }
  matches(selector) {
    return selector.split(",").some((one) => matchesCompound(this, one.trim()));
  }
  closest(selector) {
    for (let element = this; element; element = element.parentElement) {
      if (element.matches(selector)) {
        return element;
      }
    }
    return null;
  }
  querySelectorAll(selector) {
    const child = /^:scope\s*>\s*/.exec(selector);
    const pool = child ? this.childNodes.filter((node) => node.nodeType === 1) : this.descendants();
    const rest = child ? selector.slice(child[0].length) : selector;
    return pool.filter((element) => element.matches(rest));
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

function matchesCompound(element, selector) {
  const parts = selector.match(/^[a-z0-9]+|\.[\w-]+|\[[^\]]+\]/gi) ?? [];
  assert(parts.join("") === selector, `the session cannot match selector ${selector}`);
  return parts.every((part) => {
    if (part.startsWith(".")) {
      return element.classes().includes(part.slice(1));
    }
    if (part.startsWith("[")) {
      const [, name, value] = /^\[([\w-]+)(?:="((?:[^"\\]|\\.)*)")?\]$/.exec(part) ?? [];
      assert(name, `the session cannot match attribute ${part}`);
      const actual = element.getAttribute(name);
      return value === undefined ? actual !== null : actual === value.replace(/\\(.)/g, "$1");
    }
    return element.tagName.toLowerCase() === part.toLowerCase();
  });
}

const pageDocument = {
  createElement: (tag) => new Element(tag, pageDocument),
  createTextNode: (value) => new Text(String(value), pageDocument),
};

// The template the page parses the server's HTML into, from Python's parse of it.
function templateNodes(nodes) {
  return nodes.map((node) =>
    typeof node === "string"
      ? { nodeType: 3, nodeValue: node }
      : {
          nodeType: 1,
          tagName: node.tag.toUpperCase(),
          getAttribute: (name) => node.attrs.find(([key]) => key === name)?.[1] ?? null,
          childNodes: templateNodes(node.children),
        },
  );
}

// The page's own parse is a real browser's; everything after it is production code.
sandbox.window.MetabrowserInertHtml = Object.freeze({
  ...inert,
  sanitizeHtml: (_html, base) =>
    inert.sanitizeNodes(templateNodes(recorded.tree), pageDocument, base),
});
globalThis.window = sandbox.window;

function entries(article) {
  return article.querySelectorAll("a.toc-link").map((link) => ({
    level: link.parentElement.className,
    href: link.getAttribute("href"),
    text: link.textContent,
  }));
}

function state(article, viewport) {
  const toggle = article.querySelector(".kpress-toc-toggle");
  const backdrop = article.querySelector(".kpress-toc-backdrop");
  return {
    scrollTop: viewport.scrollTop,
    active: article.querySelector("a.active")?.getAttribute("href") ?? null,
    activeMarked: article.querySelector("[data-active]")?.getAttribute("href") ?? null,
    expanded: toggle.getAttribute("aria-expanded"),
    drawerOpen: article.querySelector(".kpress-toc").classList.contains("kpress-mobile-visible"),
    backdropVisible: backdrop.classList.contains("kpress-visible"),
    toggleShown: toggle.classList.contains("show-toggle"),
  };
}

async function main() {
  // The module the views place a render through: it imports inert-render.js for an
  // inert render, as it does in the page, and hands that module back.
  const { placeRendered } = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/place-rendered.js"))
      .href
  );
  const mb = { ensureAsset: async () => undefined };

  // The viewport scrolls; each heading sits at a fixed offset in the document.
  const viewport = new Element("main", pageDocument);
  viewport.setAttribute("data-kpress-viewport", "");
  viewport.clientHeight = 800;
  viewport.getBoundingClientRect = () => ({ top: 100, height: 800 });
  const target = new Element("div", pageDocument);
  viewport.append(target);

  // The link enhancer sees the prose alone, so the table of contents takes none of its
  // limit from the document's own links.
  const enhanced = [];
  const { inert: render } = await placeRendered(
    target,
    { html: "", inert: true, toc: recorded.toc, model: { headings: recorded.headings } },
    mb,
    (root) => enhanced.push(root),
  );
  assert(render, "an inert render is placed by the inert module");
  const article = render.inertArticle(target);
  assert(article, "the inert article is the render's container's child");
  const headings = article.querySelectorAll("h1, h2, h3, h4, h5, h6");
  // Where the document starts down the viewport's scroll: at its top, as an opened file's
  // does, until the session moves it below a folder Overview's other panels. The toggle
  // measures the element the render is mounted in, which a folder Overview collapses to no
  // height while the article clipped inside it keeps its own.
  let documentTop = 0;
  let mountedHeight = 10_000;
  const box = (height) => ({
    top: 100 + documentTop - viewport.scrollTop,
    bottom: 100 + documentTop - viewport.scrollTop + height,
    width: 1000,
    height,
  });
  target.getBoundingClientRect = () => box(mountedHeight);
  article.getBoundingClientRect = () => box(10_000);
  headings.forEach((heading, index) => {
    heading.getBoundingClientRect = () => ({
      top: 100 + documentTop + index * 1000 - viewport.scrollTop,
    });
  });

  // A render KPress drew no table of contents for gets none, and entries that do not
  // point at an anchor in the document are left out.
  const plain = new Element("div", pageDocument);
  await placeRendered(
    plain,
    { html: "", inert: true, toc: false, model: { headings: recorded.headings } },
    mb,
  );
  const forged = new Element("div", pageDocument);
  await placeRendered(
    forged,
    {
      html: "",
      inert: true,
      toc: true,
      model: {
        headings: [
          { level: 1, title: "Outside", href: "https://example.com/" },
          { level: 1, title: "Unanchored", href: "#install" },
          { level: 1, title: "Missing", href: "#user-content-missing" },
          { level: 9, title: "Install", href: "#user-content-install" },
        ],
      },
    },
    mb,
  );

  /** @type {Array<() => void>} */
  const frames = [];
  const flush = () => {
    for (const frame of frames.splice(0)) {
      frame();
    }
  };
  const windowTarget = new Listeners();
  windowTarget.innerHeight = 800;
  windowTarget.scrollY = 0;
  const opened = [];
  const dispose = render.wireInertToc(article, {
    open: (fragment) => opened.push(fragment),
    schedule: (callback) => frames.push(callback),
    cancel: () => {},
    windowTarget,
  });
  assert(
    article.querySelector(".kpress-toc").getAttribute("data-kpress-toc-bound") === "true",
    "wireInertToc stamps data-kpress-toc-bound for KPress narrow-drawer CSS",
  );
  const transcript = {
    headingIds: headings.map((heading) => heading.getAttribute("id")),
    layout: article.querySelector(".kpress-doc-layout").className,
    entries: entries(article),
    enhancerRoot: enhanced.map((root) => ({
      className: root.className,
      tocLinks: root.querySelectorAll("a.toc-link").length,
      links: root.querySelectorAll("a[href]").length,
    })),
    withoutToc: plain.querySelector(".kpress-toc") === null,
    forgedEntries: entries(render.inertArticle(forged)),
    atTop: state(article, viewport),
  };
  for (const entry of transcript.entries) {
    assert(
      article.querySelector(`[id="${entry.href.slice(1)}"]`)?.tagName.startsWith("H"),
      `${entry.href} names a heading`,
    );
  }

  // Scroll so the fourth heading (constructor, 4000px down) crosses the reading line.
  viewport.scrollTop = 3900;
  viewport.dispatch("scroll");
  viewport.dispatch("scroll");
  transcript.scrollFramesQueued = frames.length;
  flush();
  transcript.scrolled = state(article, viewport);

  // A heading with no layout box, as one inside a closed disclosure, reports an all-zero
  // rectangle, whose top of 0 is above the reading line wherever the reader is. The search
  // steps past it, so the section above it stays active; laid out again, it is active.
  const constructorHeading = headings.find(
    (heading) => heading.getAttribute("id") === "user-content-constructor",
  );
  const laidOut = constructorHeading.getBoundingClientRect;
  constructorHeading.getBoundingClientRect = () => ({
    top: 0,
    bottom: 0,
    left: 0,
    right: 0,
    width: 0,
    height: 0,
  });
  viewport.dispatch("scroll");
  flush();
  transcript.hiddenHeading = state(article, viewport);
  constructorHeading.getBoundingClientRect = laidOut;
  viewport.dispatch("scroll");
  flush();
  transcript.shownAgain = state(article, viewport).active;

  // A run of hidden headings that reaches the end of the search range: the step forward
  // finds no laid-out heading, and the section above the run stays active.
  const lastHeadings = headings.filter((heading) =>
    ["user-content-constructor", "user-content-troubleshooting"].includes(
      heading.getAttribute("id"),
    ),
  );
  const shown = lastHeadings.map((heading) => heading.getBoundingClientRect);
  for (const heading of lastHeadings) {
    heading.getBoundingClientRect = () => ({
      top: 0,
      bottom: 0,
      left: 0,
      right: 0,
      width: 0,
      height: 0,
    });
  }
  viewport.dispatch("scroll");
  flush();
  transcript.hiddenRun = state(article, viewport).active;
  lastHeadings.forEach((heading, index) => {
    heading.getBoundingClientRect = shown[index];
  });
  viewport.dispatch("scroll");
  flush();

  const toggle = article.querySelector(".kpress-toc-toggle");
  transcript.toggleNamed = {
    accessible: toggle.getAttribute("aria-label"),
    tooltip: toggle.getAttribute("title"),
    appTooltip: toggle.getAttribute("data-tip-text"),
  };
  toggle.dispatch("click");
  transcript.toggleOpened = state(article, viewport);
  const troubleshooting = article
    .querySelectorAll("a.toc-link")
    .find((link) => link.getAttribute("href") === "#user-content-troubleshooting");
  const plainClick = troubleshooting.dispatch("click");
  transcript.entryClicked = {
    ...state(article, viewport),
    opened: [...opened],
    defaultPrevented: plainClick.defaultPrevented,
  };
  // A modified click (a new tab) is the browser's; the page does not navigate.
  const modifiedClick = troubleshooting.dispatch("click", { metaKey: true });
  transcript.modifiedClick = {
    opened: [...opened],
    defaultPrevented: modifiedClick.defaultPrevented,
  };
  toggle.dispatch("click");
  article.querySelector(".kpress-toc-backdrop").dispatch("click");
  transcript.backdropClicked = state(article, viewport);

  // A README a folder's Overview shows 1,000px down the pane: the narrow toggle waits past
  // the threshold until the reader reaches the README's beginning, and goes above it.
  documentTop = 1000;
  transcript.belowOtherPanels = {};
  for (const [label, scrollTop] of [
    ["pastThreshold", 500],
    ["justAbove", 980],
    ["reached", 1005],
    ["backAbove", 500],
  ]) {
    viewport.scrollTop = scrollTop;
    viewport.dispatch("scroll");
    flush();
    transcript.belowOtherPanels[label] = {
      scrollTop,
      toggleShown: toggle.classList.contains("show-toggle"),
    };
  }

  // That README's panel collapsed, with the pane scrolled past it onto a panel below: the
  // body it is mounted in has no height and the article clipped in it keeps its own, so the
  // article still spans the pane's top and the body does not. The toggle goes, and comes
  // back once the panel opens again.
  transcript.collapsedPanel = {};
  for (const [label, height] of [
    ["collapsed", 0],
    ["expandedAgain", 10_000],
  ]) {
    mountedHeight = height;
    viewport.scrollTop = 1600;
    viewport.dispatch("scroll");
    flush();
    const articleBox = article.getBoundingClientRect();
    transcript.collapsedPanel[label] = {
      scrollTop: viewport.scrollTop,
      mountedHeight: target.getBoundingClientRect().height,
      articleSpansPaneTop: articleBox.top <= 100 && articleBox.bottom > 100,
      toggleShown: toggle.classList.contains("show-toggle"),
    };
  }

  dispose();
  assert(
    article.querySelector(".kpress-toc").getAttribute("data-kpress-toc-bound") === null,
    "dispose removes data-kpress-toc-bound from the inert TOC",
  );
  const listeners = [viewport, toggle, ...article.descendants()].reduce(
    (total, element) => total + element.count(),
    0,
  );
  transcript.disposed = { listeners };
  console.log(JSON.stringify(transcript, null, 2));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
