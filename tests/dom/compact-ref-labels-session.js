// Browserless session: corpus-aware compact ref-chip labels and full-name preservation
// (docs/design-system.md, "Branch Chips"; arch-interface-git-history.md,
// "Compact Labels in Tight Spaces").
//
// Runs the production plugin SDK (`static/plugin-sdk-views.js`) against a recording DOM
// and prints deterministic JSON pinning:
// - short refs staying verbatim,
// - shared-prefix and shared-middle corpus compaction,
// - deterministic order-independent collision resolution,
// - grapheme-cluster preservation (NFD combining marks, flags, ZWJ emoji),
// - `refChip` / `refChipHtml` `displayLabel` vs canonical `label` in tooltips, menus,
//   `aria-label`, `.sr-only` text, and `mountRefMenus` sibling overlay tips.

const assert = require("node:assert/strict");
const { createSdkSandbox } = require("./sdk-sandbox.js");
const { FakeElement } = require("./pulls-test-dom.js");

class SessionElement extends FakeElement {
  constructor(tag) {
    super(tag);
    this.clientWidth = 0;
    this.scrollWidth = 0;
    this.box = null;
  }

  getBoundingClientRect() {
    return this.box ?? { left: 0, right: 300, top: 0, width: 300, height: 22 };
  }

  get parentElement() {
    return this.parentNode;
  }

  getAttribute(name) {
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      return this.dataset[key] ?? null;
    }
    return super.getAttribute(name);
  }

  removeAttribute(name) {
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      delete this.dataset[key];
    }
    super.removeAttribute(name);
  }

  removeEventListener(type) {
    this.listeners.delete(type);
  }

  matchesPart(selector) {
    if (selector.startsWith(":scope.")) {
      return this.classList.contains(selector.slice(7));
    }
    if (selector.startsWith(".")) {
      return this.classList.contains(selector.slice(1));
    }
    if (selector.startsWith("[")) {
      return this.getAttribute(selector.slice(1, -1)) !== null;
    }
    return this.localName === selector;
  }

  querySelectorAll(selector) {
    if (selector === ":scope.git-ref > .git-ref-label") {
      return this.classList.contains("git-ref")
        ? this.childNodes.filter(
            (node) => node instanceof SessionElement && node.classList.contains("git-ref-label"),
          )
        : [];
    }
    return this.childNodes.flatMap((node) =>
      node instanceof SessionElement
        ? [...(node.matchesPart(selector) ? [node] : []), ...node.querySelectorAll(selector)]
        : [],
    );
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

const doc = {
  activeElement: null,
  createElement: (tag) => new SessionElement(tag),
  addEventListener() {},
  removeEventListener() {},
};

const sandbox = createSdkSandbox({
  HTMLElement: SessionElement,
  document: doc,
  MetabrowserIcons: { toggle: "<svg></svg>", copy: "<svg></svg>" },
});
const mb = sandbox.metabrowser;

const sharedCorpus = [
  "main",
  "claude/cosmetic-ui-fixes",
  "claude/git-history-compaction",
  "origin/consolidation/phase1-storage-cleanup",
  "origin/consolidation/phase1-query-cache",
  "origin/consolidation/phase1-index-builder",
  "origin/consolidation/phase2-storage-cleanup",
];
const compacted = mb.compactRefLabels(sharedCorpus);
const reversed = mb.compactRefLabels([...sharedCorpus].reverse());
for (const name of sharedCorpus) {
  assert.equal(compacted.get(name), reversed.get(name));
}

const collisionCorpus = [
  "prefix-11111-suffix-end",
  "prefix-22222-suffix-end",
  "other-11111-22222-xyz",
];
const collided = mb.compactRefLabels(collisionCorpus);

const full = "origin/consolidation/phase1-storage-cleanup";
const display = compacted.get(full);
const ref = `refs/remotes/${full}`;

const inlineBtn = mb.refChip(full, {
  label: full,
  displayLabel: display,
  kind: "remote",
  ref,
  menu: "inline",
});
const siblingSpan = mb.refChip(full, {
  label: full,
  displayLabel: display,
  kind: "remote",
  ref,
  menu: "sibling",
});
siblingSpan.box = { left: 10, right: 120, top: 3, width: 110, height: 16 };
const shortSpan = mb.refChip("main", {
  label: "main",
  kind: "local",
  ref: "refs/heads/main",
  menu: "sibling",
});
shortSpan.box = { left: 130, right: 170, top: 3, width: 40, height: 16 };
const primary = new SessionElement("div");
primary.box = { left: 0, right: 300, top: 0, width: 300, height: 22 };
const host = new SessionElement("div");
host.box = { left: 0, right: 300, top: 0, width: 300, height: 22 };
primary.append(siblingSpan, shortSpan);
host.append(primary);
const release = mb.mountRefMenus(primary, host);
const hits = host.querySelectorAll(".git-ref-menu-hit");

const passiveHtml = mb.refChipHtml(full, {
  label: full,
  displayLabel: display,
  kind: "remote",
  menu: false,
});
const emptyFallbackHtml = mb.refChipHtml("main", { label: "main", displayLabel: "", menu: false });

const output = {
  corpus: Object.fromEntries(sharedCorpus.map((name) => [name, compacted.get(name)])),
  singleSiblingMatchesBatch:
    mb.compactRefLabel(full, { allLabels: ["origin/consolidation/phase1-query-cache"] }) ===
    mb
      .compactRefLabels([full], { allLabels: ["origin/consolidation/phase1-query-cache"] })
      .get(full),
  collisions: Object.fromEntries(collisionCorpus.map((name) => [name, collided.get(name)])),
  graphemes: {
    nfd: mb
      .compactRefLabels(["feat/xe\u030112345678901234", "feat/xe\u0301abcdefghijk123"])
      .get("feat/xe\u030112345678901234"),
    flag: mb.compactRefLabel("aaaa🇺🇸-shared-middle-branch-alpha", {
      allLabels: ["aaaa🇺🇸-shared-middle-branch-beta"],
    }),
    zwj: mb.compactRefLabel("abcd👨‍👩‍👧‍👦efghijklmnopqrstuvwxyz", {
      allLabels: ["abcd👨‍👩‍👧‍👦efghijklmno1234567890"],
    }),
  },
  chips: {
    inline: {
      visible: inlineBtn.querySelector(".git-ref-label").textContent,
      tip: inlineBtn.getAttribute("data-tip-text"),
      ariaLabel: inlineBtn.getAttribute("aria-label"),
      menuLabel: JSON.parse(inlineBtn.getAttribute("data-ref-menu")).label,
    },
    sibling: {
      visible: siblingSpan.querySelector(".git-ref-label").textContent,
      visibleAriaHidden: siblingSpan.querySelector(".git-ref-label").getAttribute("aria-hidden"),
      srOnly: siblingSpan.querySelector(".sr-only").textContent,
      overlayTipCompacted: hits[0].getAttribute("data-tip-text"),
      overlayAriaLabel: hits[0].getAttribute("aria-label"),
      overlayTipUncompacted: hits[1].getAttribute("data-tip-text"),
    },
    passiveHtml,
    emptyFallbackHtml,
  },
};

release();
console.log(JSON.stringify(output, null, 2));
