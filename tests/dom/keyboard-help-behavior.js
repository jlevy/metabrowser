const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");

class FakeElement {
  constructor(tagName, document) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = document;
    this.parentNode = null;
    this.children = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.className = "";
    this.hidden = false;
    this.id = "";
    this.isContentEditable = false;
    this.textContent = "";
  }

  // As the DOM has them: an element's nodes, text among them (here an element named "#text").
  get childNodes() {
    return this.children;
  }
  get firstChild() {
    return this.children[0] ?? null;
  }
  insertBefore(node, before) {
    node.remove();
    node.parentNode = this;
    const index = before === null ? this.children.length : this.children.indexOf(before);
    this.children.splice(index, 0, node);
    return node;
  }

  get nodeType() {
    return this.tagName === "#TEXT" ? 3 : 1;
  }

  get nodeValue() {
    return this.textContent;
  }

  get isConnected() {
    let node = this;
    while (node) {
      if (node === this.ownerDocument.body) {
        return true;
      }
      node = node.parentNode;
    }
    return false;
  }

  append(...values) {
    // A string becomes a text node, as in the DOM, here an element named "#text".
    const children = values.map((value) => {
      if (typeof value !== "string") {
        return value;
      }
      const text = new FakeElement("#text", this.ownerDocument);
      text.textContent = value;
      return text;
    });
    for (const child of children) {
      if (child.parentNode) {
        child.parentNode.children = child.parentNode.children.filter((node) => node !== child);
      }
      child.parentNode = this;
      this.children.push(child);
    }
  }

  replaceChildren(...children) {
    for (const child of this.children) {
      child.parentNode = null;
    }
    this.children = [];
    this.append(...children);
  }

  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((child) => child !== this);
      this.parentNode = null;
    }
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  hasAttribute(name) {
    return this.attributes.has(name);
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  addEventListener(type, listener) {
    const values = this.listeners.get(type) || [];
    values.push(listener);
    this.listeners.set(type, values);
  }

  removeEventListener(type, listener) {
    this.listeners.set(
      type,
      (this.listeners.get(type) || []).filter((candidate) => candidate !== listener),
    );
  }

  dispatchEvent(event) {
    event.target ||= this;
    for (const listener of this.listeners.get(event.type) || []) {
      listener(event);
    }
  }

  querySelectorAll(selector) {
    const values = [];
    function visit(element) {
      const match = selector.startsWith(".")
        ? element.className.split(/\s+/).includes(selector.slice(1))
        : selector.startsWith("[")
          ? element.getAttribute(selector.slice(1, -1).split("=")[0]) !== null
          : element.tagName.toLowerCase() === selector;
      if (match) {
        values.push(element);
      }
      for (const child of element.children) {
        visit(child);
      }
    }
    for (const child of this.children) {
      visit(child);
    }
    return values;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
}

class FakeDocument {
  constructor() {
    this.body = new FakeElement("body", this);
    this.activeElement = this.body;
    this.listeners = new Map();
  }

  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  addEventListener(type, listener, options) {
    const values = this.listeners.get(type) || [];
    values.push({ listener, options });
    this.listeners.set(type, values);
  }

  removeEventListener(type, listener) {
    this.listeners.set(
      type,
      (this.listeners.get(type) || []).filter((entry) => entry.listener !== listener),
    );
  }
}

const document = new FakeDocument();
const viewSdk = require("./sdk-sandbox.js").createSdkSandbox();
viewSdk.document = document;
const viewLoads = [];
const sandbox = {
  document,
  metabrowser: {
    decorateExternalLink: viewSdk.metabrowser.decorateExternalLink,
    ensureAsset: (name) =>
      new Promise((resolve, reject) => viewLoads.push({ name, resolve, reject })),
  },
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
for (const filename of [
  "keyboard-shortcuts.js",
  "keyboard-help.js",
  "tree-keyboard-navigation.js",
]) {
  vm.runInContext(
    fs.readFileSync(path.join(repoRoot, "src/metabrowser/static", filename), "utf-8"),
    sandbox,
    { filename },
  );
}

const shortcuts = sandbox.MetabrowserKeyboardShortcuts.create({ document });
const hintHost = document.createElement("div");
document.body.append(hintHost);
let modalOpen = false;
let openedTrigger = null;
let closeCount = 0;
let deactivateModalScope = null;
const body = document.createElement("div");
const modalControl = Object.freeze({
  connect(element) {
    element.setAttribute("data-modal-control", "true");
    return () => element.removeAttribute("data-modal-control");
  },
});
const overlay = {
  createModal(options) {
    return Object.freeze({
      body,
      close() {
        closeCount += 1;
        modalOpen = false;
        deactivateModalScope?.();
        deactivateModalScope = null;
      },
      control: modalControl,
      dispose() {},
      isOpen: () => modalOpen,
      open(trigger) {
        modalOpen = true;
        openedTrigger = trigger;
        deactivateModalScope = options.shortcuts.activateScope(options.scope, {
          exclusive: true,
        });
      },
    });
  },
};

const failures = [];
function check(label, condition, detail = "") {
  if (!condition) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
}

const help = sandbox.MetabrowserKeyboardHelp.create({
  document,
  hintHost,
  overlay,
  resolveFocusFallback: () => null,
  shortcuts,
});

check("Help creation does not load view helpers", viewLoads.length === 0);

// Help renders its groups when it opens and, while open, on a registration;
// the strip reconciles only on the registry events it displays. Counting each
// renderer's one write says how often it ran.
const groupsHost = body.querySelector(".help-shortcut-groups");
check("Help does not render while closed", groupsHost.children.length === 0);
let helpRenders = 0;
const replaceGroups = groupsHost.replaceChildren.bind(groupsHost);
groupsHost.replaceChildren = (...children) => {
  helpRenders += 1;
  replaceGroups(...children);
};
let stripReconciles = 0;
const appendHints = hintHost.append.bind(hintHost);
hintHost.append = (...children) => {
  stripReconciles += 1;
  appendHints(...children);
};
function keydown(values) {
  const event = {
    altKey: false,
    ctrlKey: false,
    defaultPrevented: false,
    isComposing: false,
    metaKey: false,
    repeat: false,
    shiftKey: false,
    target: document.body,
    preventDefault() {
      this.defaultPrevented = true;
    },
    ...values,
  };
  for (const entry of document.listeners.get("keydown") || []) {
    entry.listener(event);
  }
  return event;
}
function headings() {
  return body.querySelectorAll("h4").map((element) => element.textContent);
}
const paragraphs = body.querySelectorAll("p").map((element) => element.textContent);
check(
  "approved three-sentence description",
  paragraphs.includes("Metabrowser runs a local server for one folder."),
);
check(
  "approved navigation description",
  paragraphs.includes(
    "Use the navigation pane and filters to explore its live file inventory; select a file to open a preview in the main pane.",
  ),
);
check(
  "approved trusted-plugin description",
  paragraphs.includes(
    "Built-in and trusted installed plugins provide views for different file types.",
  ),
);
const projectLink = body.querySelector("a");
check(
  "public project URL",
  projectLink.getAttribute("href") === "https://github.com/jlevy/metabrowser",
);
check(
  "safe new tab",
  projectLink.getAttribute("target") === "_blank" &&
    projectLink.getAttribute("rel") === "noopener noreferrer",
);
check(
  "new tab accessible name",
  projectLink.getAttribute("aria-label").includes("opens in a new tab"),
);

const helpButton = hintHost.querySelector("button");
check("persistent Help button", helpButton?.getAttribute("aria-label") === "Help");
check(
  "Help button receives modal control",
  helpButton?.getAttribute("data-modal-control") === "true",
);
check("punctuation shortcut has no guessed ARIA", !helpButton.hasAttribute("aria-keyshortcuts"));
// Shift leads the strip, ahead of Help: the one key that shows all the others. It is no
// command, so it is a reminder, hidden from assistive technology as the reveal it calls
// up is, its keycap the single-key entry point's.
const revealHint = hintHost.children[0];
check(
  "Shift leads the strip, ahead of Help",
  hintHost.children.length === 2 && hintHost.children[1] === helpButton,
  JSON.stringify(hintHost.children.map((child) => child.textContent || child.className)),
);
check(
  "the Shift lead is a hidden reminder: a Shift symbol keycap and Reveal keys",
  JSON.stringify([
    revealHint?.tagName,
    revealHint?.className,
    revealHint?.getAttribute("aria-hidden"),
    revealHint
      ?.querySelectorAll("kbd")
      .map((keycap) => [keycap.textContent, keycap.getAttribute("aria-hidden")]),
    revealHint?.querySelector(".visually-hidden")?.textContent,
    revealHint?.querySelector(".nav-shortcut-label")?.textContent,
  ]) ===
    JSON.stringify(["SPAN", "nav-shortcut-hint", "true", [["⇧", "true"]], "Shift", "Reveal keys"]),
);
// The resting strip is one row: its items show from the start as far as their widths and
// gaps fit, so the last drops first, and the lead shows even where it alone does not fit.
const fits = sandbox.MetabrowserKeyboardHelp.stripItemsThatFit;
check(
  "the strip's fit drops items from the end and never the lead",
  JSON.stringify(
    [300, 247.9, 247.8, 155.2, 155.1, 100, 0].map((available) =>
      fits([105.7, 43.5, 86.7], available, 6),
    ),
  ) === JSON.stringify([3, 3, 2, 2, 1, 1, 1]),
);
check(
  "the strip's fit shows a lone lead and an empty strip as they are",
  fits([105.7], 10, 6) === 1 && fits([], 10, 6) === 0,
);
helpButton.dispatchEvent({ type: "click" });
check("pointer trigger reaches modal", modalOpen && openedTrigger === helpButton);
check(
  "opening Help renders it once, though opening also changes the scope",
  helpRenders === 1 && JSON.stringify(headings()) === JSON.stringify(["Anywhere", "Help"]),
  JSON.stringify({ headings: headings(), helpRenders }),
);
shortcuts.invoke("help.close");
check("Help close descriptor reaches modal", closeCount === 1);

const originalHelpButton = helpButton;
let quickOpenCount = 0;
shortcuts.register({
  bindings: [{ key: "t" }, { key: "/" }],
  control: Object.freeze({
    connect(element) {
      element.setAttribute("data-quick-control", "true");
      return () => element.removeAttribute("data-quick-control");
    },
  }),
  copy: {
    action: "Quick File",
    description: "Find and open a file from the current folder.",
    hint: "Quick File",
  },
  group: "anywhere",
  handler: () => {
    quickOpenCount += 1;
    return true;
  },
  id: "quick-file.open",
  order: 20,
  scope: "global",
  surfaces: { help: "always", nav: "always" },
});
const hintButtons = hintHost.querySelectorAll("button");
check("later registration appears in hints", hintButtons.length === 2);
check("Help trigger identity is stable", hintButtons[0] === originalHelpButton);
check(
  "Quick File exposes representable alias",
  hintButtons[1].getAttribute("aria-keyshortcuts") === "T",
);
// The strip names one way in. `/` stays bound and stays in Help; spelling out
// every alias in a permanent one-line reminder is what made it verbose.
check(
  "compact strip shows only the preferred key",
  hintButtons[1].querySelectorAll(".kbd").length === 1 &&
    hintButtons[1].querySelector(".kbd").textContent === "T",
);
check(
  "the alias is not dropped, only unadvertised",
  hintButtons[1].textContent.indexOf("/") === -1 &&
    shortcuts
      .snapshot("help")
      .flatMap((group) => group.commands)
      .find((command) => command.id === "quick-file.open").bindings.visible.length === 2,
);
hintButtons[1].dispatchEvent({ type: "click" });
check("Quick File button invokes registry", quickOpenCount === 1);
check("a registration while Help is closed does not render it", helpRenders === 1);

// A handled key publishes nothing, so at rest it costs the strip no work.
const stripBeforeKey = stripReconciles;
const quickKey = keydown({ key: "t" });
check(
  "a handled key at rest does no strip work",
  quickKey.defaultPrevented && quickOpenCount === 2 && stripReconciles === stripBeforeKey,
);

// A batch of registrations reconciles the strip once.
const stripBeforeBatch = stripReconciles;
shortcuts.batch(() => {
  const releaseFirst = shortcuts.register({
    bindings: [{ key: "x" }],
    copy: { action: "First", description: "Do the first thing.", hint: "First" },
    group: "anywhere",
    handler: () => true,
    id: "test.first",
    order: 30,
    scope: "global",
    surfaces: { help: "always", nav: "always" },
  });
  shortcuts.register({
    bindings: [{ key: "y" }],
    copy: { action: "Second", description: "Do the second thing.", hint: "Second" },
    group: "anywhere",
    handler: () => true,
    id: "test.second",
    order: 40,
    scope: "global",
    surfaces: { help: "always" },
  })();
  releaseFirst();
});
check(
  "a batch reconciles the strip once",
  stripReconciles === stripBeforeBatch + 1 && hintHost.children.length === 3,
  JSON.stringify({ added: stripReconciles - stripBeforeBatch }),
);
check("a reconcile keeps the Shift lead's node first", hintHost.children[0] === revealHint);
check("a batch while Help is closed does not render it", helpRenders === 1);

shortcuts.register({
  bindings: [{ key: "Enter" }, { key: " " }],
  copy: {
    action: "Open or toggle",
    description: "Open the focused file, toggle the focused folder, or show the next page.",
    hint: "Open or toggle",
  },
  group: "navigation",
  handler: () => true,
  id: "tree.activate",
  order: 70,
  scope: "tree",
  surfaces: { help: "always", nav: "active" },
});
check(
  "inactive tree hint is absent",
  hintHost.querySelectorAll("button").length === 2 && hintHost.children.length === 3,
);
const deactivateTree = shortcuts.activateScope("tree");
check("active tree hint appears", hintHost.children.length === 4);
check(
  "scope reconciliation keeps the Shift lead and the Help trigger",
  hintHost.children[0] === revealHint && hintHost.children[1] === originalHelpButton,
);
deactivateTree();
check("tree hint disappears", hintHost.children.length === 3);
check(
  "scope changes reconcile the strip and leave closed Help alone",
  helpRenders === 1 && JSON.stringify(headings()) === JSON.stringify(["Anywhere", "Help"]),
);

check("Help reuses the first open load", viewLoads.length === 1);
// The earlier shortcut open started one load; repeated opens share it.
help.open(helpButton);
check("reopening Help renders what changed while it was closed", helpRenders === 2);
check(
  "full Help preserves group order",
  JSON.stringify(headings()) === JSON.stringify(["Anywhere", "Navigation", "Help"]),
  JSON.stringify(headings()),
);
check(
  "Help copy comes from descriptors",
  body
    .querySelectorAll(".help-command-description")
    .some((element) => element.textContent.includes("Find and open a file")),
);
shortcuts.batch(() => {
  shortcuts.register({
    bindings: [{ key: "z" }],
    copy: { action: "Later", description: "Do a later thing.", hint: "Later" },
    group: "navigation",
    handler: () => true,
    id: "test.later",
    order: 80,
    scope: "tree",
    surfaces: { help: "always" },
  })();
});
check("open Help renders a batch of registrations once", helpRenders === 3);
viewLoads[0].resolve();
shortcuts.invoke("help.close");
check("Help can reopen and close", closeCount === 2);
help.open(helpButton);
check("reopening Help with nothing changed does not render it again", helpRenders === 3);
shortcuts.invoke("help.close");

// Help ends with one note, its Shift a keycap from the single-key entry point.
const shiftNote = body.querySelector(".help-shortcut-note");
check(
  "Help ends with the Shift note, after the groups",
  shiftNote?.parentNode?.children.at(-1) === shiftNote &&
    shiftNote.parentNode.children.at(-2)?.className === "help-shortcut-groups",
);
check(
  "the note's Shift pairs a visually hidden Shift span with an aria-hidden ⇧ keycap in a sentence",
  JSON.stringify(
    shiftNote?.children.map((child) => [
      child.tagName,
      child.className || null,
      child.textContent,
      child.tagName === "KBD" ? child.getAttribute("aria-hidden") : null,
    ]),
  ) ===
    JSON.stringify([
      ["#TEXT", null, "Press ", null],
      ["SPAN", "visually-hidden", "Shift", null],
      ["KBD", "kbd", "⇧", "true"],
      ["#TEXT", null, " to see relevant shortcut reminders.", null],
    ]),
  JSON.stringify(shiftNote?.children.map((child) => [child.tagName, child.textContent])),
);

// While Shift reveals the keys, a second layer lists the live `reveal` surface,
// reminders only, every binding of a coalesced item; the resting strip stays as it is.
// The stack keys are Control chords, bound on a Mac and written as it writes them.
sandbox.navigator = { platform: "MacIntel" };
const stackKeys = [
  ["n", "test.stack.top", 10],
  ["p", "test.stack.base", 20],
].map(([key, id, order]) =>
  shortcuts.register({
    bindings: [{ control: true, key }],
    copy: { action: id, description: "Walk the stack.", hint: "Stack" },
    group: "pull-stack",
    handler: () => true,
    id,
    order,
    scope: "global",
    surfaces: { help: "always", reveal: "always" },
  }),
);
delete sandbox.navigator;
const restingButtons = hintHost.querySelectorAll("button");
let stripBeforeReveal = stripReconciles;
shortcuts.register({
  bindings: [{ key: "u" }],
  copy: { action: "Up", description: "Open the parent folder.", hint: "Up" },
  group: "controls",
  handler: () => true,
  id: "test.targeted",
  order: 10,
  scope: "global",
  surfaces: { help: "always", reveal: "always" },
  targeted: true,
})();
stripBeforeReveal = stripReconciles;
check("no reveal layer at rest", hintHost.querySelector(".nav-shortcut-reveal") === null);
shortcuts.setRevealed(true);
const revealLayer = hintHost.querySelector(".nav-shortcut-reveal");
check(
  "revealing adds one hidden reveal layer",
  revealLayer?.getAttribute("aria-hidden") === "true" && stripReconciles === stripBeforeReveal + 1,
);
check(
  "the reveal layer is reminders, listing live commands only, with every coalesced key",
  JSON.stringify(
    revealLayer?.children.map((item) => [
      item.tagName,
      item.querySelectorAll("kbd").map((keycap) => keycap.textContent),
      item.querySelector(".nav-shortcut-label")?.textContent,
    ]),
  ) ===
    JSON.stringify([
      ["SPAN", ["?"], "Help"],
      ["SPAN", ["⌃N", "⌃P"], "Stack"],
    ]),
  JSON.stringify(
    revealLayer?.children.map((item) => [
      item.tagName,
      item.querySelectorAll("kbd").map((keycap) => keycap.textContent),
    ]),
  ),
);
check(
  "the resting strip keeps its Shift lead and its buttons while revealed",
  hintHost.children[0] === revealHint &&
    hintHost.querySelectorAll("button").length === restingButtons.length &&
    hintHost.querySelectorAll("button").every((button, index) => button === restingButtons[index]),
);
shortcuts.setRevealed(false);
check(
  "ending the reveal removes its layer",
  hintHost.querySelector(".nav-shortcut-reveal") === null,
);
const stripBeforeRest = stripReconciles;
shortcuts.refreshBadges();
const tagged = document.createElement("button");
document.body.append(tagged);
shortcuts.attachTarget("test.targeted", tagged).detach();
check("target events at rest do no strip work", stripReconciles === stripBeforeRest);
for (const release of stackKeys) {
  release();
}

// The tree's own registrations, rendered as Help renders them: a movement row
// lists its arrow and its letter alias as one "or" group with one spoken phrase.
const treeShortcuts = sandbox.MetabrowserKeyboardShortcuts.create({ document });
const treeNavigator = sandbox.MetabrowserTreeKeyboardNavigation.create({
  activate: () => null,
  container: document.createElement("nav"),
  document,
  navigate() {},
  setFolderExpanded() {},
  shortcuts: treeShortcuts,
});
const treeHelp = document.createElement("div");
sandbox.MetabrowserKeyboardHelp.renderHelpGroups(
  treeHelp,
  treeShortcuts.snapshot("help", { includeInactive: true }),
  treeShortcuts.appendBinding,
);
function renderedHelpBinding(action) {
  const row = treeHelp
    .querySelectorAll(".help-command-row")
    .find((candidate) => candidate.querySelector(".help-command-label").textContent === action);
  const binding = row?.querySelector(".help-command-binding");
  return binding
    ? {
        keys: binding.querySelectorAll("kbd").map((element) => element.textContent),
        separators: binding
          .querySelectorAll(".shortcut-binding-separator")
          .map((element) => element.textContent),
        spoken: binding.querySelector(".visually-hidden")?.textContent,
      }
    : null;
}
check(
  "Help lists Down or J for Next item",
  JSON.stringify(renderedHelpBinding("Next item")) ===
    JSON.stringify({ keys: ["↓", "J"], separators: ["or"], spoken: "Down arrow or J" }),
  JSON.stringify(renderedHelpBinding("Next item")),
);
check(
  "Help lists Up or K for Previous item",
  JSON.stringify(renderedHelpBinding("Previous item")) ===
    JSON.stringify({ keys: ["↑", "K"], separators: ["or"], spoken: "Up arrow or K" }),
  JSON.stringify(renderedHelpBinding("Previous item")),
);
treeNavigator.dispose();
treeShortcuts.dispose();

// A Control chord in Help is one keycap, ⌃N, as macOS writes it (mb-lnqj). A screen
// reader may name ⌃ by its Unicode name, so the row speaks the chord as its phrase,
// "Control N", with the keycap hidden from assistive technology, as alternatives are.
sandbox.navigator = { platform: "MacIntel" };
const chordShortcuts = sandbox.MetabrowserKeyboardShortcuts.create({ document });
chordShortcuts.register({
  bindings: [{ control: true, key: "n" }],
  copy: {
    action: "Next in stack",
    description: "Open the next pull request toward the top of the stack.",
    hint: "Stack",
  },
  group: "pull-stack",
  handler: () => true,
  id: "test.chord.next",
  order: 10,
  scope: "global",
  surfaces: { help: "always" },
});
delete sandbox.navigator;
const chordHelp = document.createElement("div");
sandbox.MetabrowserKeyboardHelp.renderHelpGroups(
  chordHelp,
  chordShortcuts.snapshot("help", { includeInactive: true }),
  chordShortcuts.appendBinding,
);
const chordBinding = chordHelp
  .querySelectorAll(".help-command-row")
  .find((row) => row.querySelector(".help-command-label").textContent === "Next in stack")
  ?.querySelector(".help-command-binding");
const chordRendered = {
  keys: chordBinding?.querySelectorAll("kbd").map((element) => element.textContent),
  separators: chordBinding?.querySelectorAll(".shortcut-binding-separator").length,
  spoken: chordBinding?.querySelector(".visually-hidden")?.textContent ?? null,
  hidden: chordBinding
    ?.querySelectorAll("kbd")
    .map((element) => element.getAttribute("aria-hidden")),
};
check(
  "Help lists a Control chord as one keycap, ⌃N, spoken Control N with the glyph hidden",
  JSON.stringify(chordRendered) ===
    JSON.stringify({ keys: ["⌃N"], separators: 0, spoken: "Control N", hidden: ["true"] }),
  JSON.stringify(chordRendered),
);
chordShortcuts.dispose();
(async () => {
  await Promise.resolve();
  await Promise.resolve();
  check(
    "Help loads only its on-demand helper bundle",
    viewLoads.length === 1 && viewLoads[0].name === "sdk-views",
  );
  check(
    "Help project link uses shared GitHub mark",
    projectLink.children.at(-1)?.getAttribute("data-external-kind") === "github",
  );
  help.dispose();
  check("dispose clears hints", hintHost.children.length === 0);
  check("dispose unregisters Help", shortcuts.present("help.open") === null);
  const abandoned = sandbox.MetabrowserKeyboardHelp.create({
    document,
    overlay,
    hintHost,
    shortcuts,
  });
  const abandonedLink = body.querySelectorAll("a").at(-1);
  abandoned.open();
  viewLoads[1].reject(new Error("helpers unavailable"));
  await Promise.resolve();
  await Promise.resolve();
  abandoned.open();
  check("a later Help open retries a failed helper load", viewLoads.length === 3);
  abandoned.dispose();
  viewLoads[2].resolve();
  await Promise.resolve();
  check("late helpers cannot decorate disposed Help", abandonedLink.children.length === 0);
  shortcuts.dispose();

  if (failures.length > 0) {
    console.error(failures.join("\n"));
    process.exitCode = 1;
  } else {
    console.log("OK keyboard help");
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
