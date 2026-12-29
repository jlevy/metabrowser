// Behavioral checks for corpus-aware compact ref-chip labels, `displayLabel` separation
// in `refChip` / `refChipHtml`, and full-name tooltip presentation through both
// `tipAddsInformation` (app.js) and `mountRefMenus`'s `.git-ref-menu-hit` overlays.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { performance } = require("node:perf_hooks");

const { createSdkSandbox } = require("./sdk-sandbox.js");
const { FakeElement } = require("./pulls-test-dom.js");

const repoRoot = path.resolve(__dirname, "../..");
const appSource = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/app.js"), "utf8");

/** Lift a top-level function verbatim from app.js so tooltip checks run production code. */
function liftAppFunction(name) {
  const match = new RegExp(`\\nfunction ${name}\\(`).exec(appSource);
  assert(match, `app.js ${name} was not found`);
  const start = match.index + 1;
  return appSource.slice(start, appSource.indexOf("\n}\n", start) + 2);
}

/** Assert every structural invariant of a compacted ref label. */
function assertCompactInvariants(original, compacted, { maxChars, minPrefix }) {
  const origChars = Array.from(original);
  const outChars = Array.from(compacted);
  assert(
    outChars.length <= maxChars,
    `expected <= ${maxChars} code points for ${original}, got ${compacted} (${outChars.length})`,
  );
  if (origChars.length <= maxChars) {
    assert.equal(compacted, original, `short ref ${original} must pass through untouched`);
    return;
  }
  const ellipsisIdx = outChars.indexOf("…");
  assert(ellipsisIdx >= 0, `compacted ref ${compacted} must contain U+2026 ellipsis`);
  assert.equal(
    outChars.indexOf("…", ellipsisIdx + 1),
    -1,
    `compacted ref ${compacted} must contain exactly one ellipsis`,
  );
  const expectedMinPrefix = Math.min(minPrefix, Math.max(0, maxChars - 1));
  assert(
    ellipsisIdx >= expectedMinPrefix,
    `compacted ref ${compacted} cut before first ${expectedMinPrefix} code points`,
  );
  const prefix = outChars.slice(0, ellipsisIdx);
  const suffix = outChars.slice(ellipsisIdx + 1);
  assert.deepEqual(
    prefix,
    origChars.slice(0, prefix.length),
    `prefix of ${compacted} must match ${original}`,
  );
  assert.deepEqual(
    suffix,
    origChars.slice(origChars.length - suffix.length),
    `suffix of ${compacted} must match ${original}`,
  );
  assert(
    origChars.length - prefix.length - suffix.length >= 2,
    `compaction of ${original} -> ${compacted} must elide at least 2 code points`,
  );
}

/** A deterministic FakeElement subclass supporting querySelector, boxes, and scroll widths. */
class TestElement extends FakeElement {
  constructor(tag) {
    super(tag);
    this.scrollWidth = 0;
    this.clientWidth = 0;
    this.scrollHeight = 0;
    this.clientHeight = 0;
    this.box = null;
  }
  removeEventListener(type) {
    this.listeners.delete(type);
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
    if (selector === "*") {
      return this.childNodes.flatMap((node) =>
        node instanceof TestElement ? [node, ...node.querySelectorAll("*")] : [],
      );
    }
    if (selector === ":scope.git-ref > .git-ref-label") {
      if (!this.classList.contains("git-ref")) {
        return [];
      }
      return this.childNodes.filter(
        (node) => node instanceof TestElement && node.classList.contains("git-ref-label"),
      );
    }
    return this.childNodes.flatMap((node) =>
      node instanceof TestElement
        ? [...(node.matchesPart(selector) ? [node] : []), ...node.querySelectorAll(selector)]
        : [],
    );
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
  get parentElement() {
    return this.parentNode;
  }
  getBoundingClientRect() {
    return this.box ?? { left: 0, right: 300, top: 0, width: 300, height: 22 };
  }
}

function loadTooltipChecks() {
  const tipSandbox = {
    HTMLElement: TestElement,
  };
  vm.createContext(tipSandbox);
  const code = ["tipComparable", "tipAnchorIsCut", "tipAddsInformation"]
    .map(liftAppFunction)
    .join("\n");
  vm.runInContext(code, tipSandbox, { filename: "app.js (tooltip checks)" });
  return {
    tipAnchorIsCut: tipSandbox.tipAnchorIsCut,
    tipAddsInformation: tipSandbox.tipAddsInformation,
  };
}

const doc = {
  activeElement: null,
  createElement: (tag) => new TestElement(tag),
  addEventListener() {},
  removeEventListener() {},
};
const sandbox = createSdkSandbox({
  HTMLElement: TestElement,
  document: doc,
  MetabrowserIcons: { toggle: "<svg></svg>", copy: "<svg></svg>" },
});
const mb = sandbox.metabrowser;
const MAX = mb.DEFAULT_COMPACT_REF_MAX_CHARS;
const MIN_PREFIX = mb.DEFAULT_COMPACT_REF_MIN_PREFIX;

assert.equal(MAX, 18);
assert.equal(MIN_PREFIX, 5);
assert.equal(typeof mb.compactRefLabel, "function");
assert.equal(typeof mb.compactRefLabels, "function");

// ── 1. Short refs pass through untouched ──────────────────────
{
  const shortRefs = ["", "a", "main", "origin/trunk", "v1.2.3", "exactly-18-chars!!"];
  assert.equal(Array.from("exactly-18-chars!!").length, MAX);
  const map = mb.compactRefLabels(shortRefs);
  for (const name of shortRefs) {
    assert.equal(mb.compactRefLabel(name, { allLabels: shortRefs }), name);
    assert.equal(map.get(name), name);
  }
}

// ── 2. Shared prefix family: claude/... ───────────────────────
{
  const family = [
    "claude/fix-nav-scrollbars",
    "claude/fix-pr-overview",
    "claude/polish-header-icons",
  ];
  const map = mb.compactRefLabels(family);
  const results = family.map((name) => map.get(name));
  assert.equal(new Set(results).size, family.length, "claude/* labels must stay distinct");
  for (const name of family) {
    const out = map.get(name);
    assertCompactInvariants(name, out, { maxChars: MAX, minPrefix: MIN_PREFIX });
    // Single-label helper with allLabels agrees with the non-colliding batch output.
    assert.equal(mb.compactRefLabel(name, { allLabels: family }), out);
  }
  // Shared prefix chars ("/fix-", "e/fix-", "e/") are elided so distinguishing tails survive.
  assert(map.get("claude/fix-nav-scrollbars").endsWith("scrollbars"));
  assert(map.get("claude/fix-pr-overview").endsWith("pr-overview"));
  assert(map.get("claude/polish-header-icons").endsWith("header-icons"));
}

// ── 3. Shared deep prefix family: origin/consolidation/phase... ─
{
  const family = [
    "origin/consolidation/phase1-storage-cleanup",
    "origin/consolidation/phase1-query-cache",
    "origin/consolidation/phase2-migrations",
  ];
  const map = mb.compactRefLabels(family);
  const results = family.map((name) => map.get(name));
  assert.equal(new Set(results).size, family.length, "consolidation/* labels must stay distinct");
  for (const name of family) {
    assertCompactInvariants(name, map.get(name), { maxChars: MAX, minPrefix: MIN_PREFIX });
  }
  // Distinguishing phase/feature tokens survive while `consolidation/phase` is elided.
  assert(map.get("origin/consolidation/phase1-storage-cleanup").endsWith("rage-cleanup"));
  assert(map.get("origin/consolidation/phase1-query-cache").endsWith("query-cache"));
  assert(map.get("origin/consolidation/phase2-migrations").endsWith("2-migrations"));
  assert(!map.get("origin/consolidation/phase1-storage-cleanup").includes("consolidation"));
  assert(!map.get("origin/consolidation/phase1-query-cache").includes("consolidation"));
  assert(!map.get("origin/consolidation/phase2-migrations").includes("consolidation"));
}

// ── 4. Shared middle subsequence ──────────────────────────────
{
  const family = ["feat/shared-middle-part-alpha", "fix/shared-middle-part-beta"];
  const map = mb.compactRefLabels(family);
  assert.equal(new Set(map.values()).size, 2);
  for (const name of family) {
    assertCompactInvariants(name, map.get(name), { maxChars: MAX, minPrefix: MIN_PREFIX });
  }
  assert(map.get("feat/shared-middle-part-alpha").startsWith("feat/"));
  assert(map.get("feat/shared-middle-part-alpha").endsWith("alpha"));
  assert(map.get("fix/shared-middle-part-beta").startsWith("fix/"));
  assert(map.get("fix/shared-middle-part-beta").endsWith("beta"));
  assert(!map.get("feat/shared-middle-part-alpha").includes("middle"));
  assert(!map.get("fix/shared-middle-part-beta").includes("middle"));
}

// ── 5. Unique long ref with no peers falls back to clean middle elision ──
{
  const withDelims = "refactor/decouple-history-renderer";
  const outDelims = mb.compactRefLabel(withDelims);
  assertCompactInvariants(withDelims, outDelims, { maxChars: MAX, minPrefix: MIN_PREFIX });
  assert.equal(outDelims, "refactor/…renderer");

  const plain = "abcdefghijklmnopqrstuvwxyz";
  const outPlain = mb.compactRefLabel(plain);
  assertCompactInvariants(plain, outPlain, { maxChars: MAX, minPrefix: MIN_PREFIX });
  const prefixLen = Array.from(outPlain).indexOf("…");
  const suffixLen = Array.from(outPlain).length - prefixLen - 1;
  assert(prefixLen >= MIN_PREFIX && suffixLen >= prefixLen, `got ${outPlain}`);
}

// ── 6. Unicode & astral code points (never split UTF-16 surrogates) ──
{
  const cjk = [
    "origin/日本語-ブランチ-機能追加-アルファ",
    "origin/日本語-ブランチ-機能追加-ベータ",
  ];
  const cjkMap = mb.compactRefLabels(cjk);
  assert.equal(new Set(cjkMap.values()).size, 2);
  for (const name of cjk) {
    assertCompactInvariants(name, cjkMap.get(name), { maxChars: MAX, minPrefix: MIN_PREFIX });
  }
  assert(cjkMap.get(cjk[0]).endsWith("アルファ"));
  assert(cjkMap.get(cjk[1]).endsWith("ベータ"));

  const astral = ["feat/🚀✨🎉🔥💡-shared-middle-alpha", "feat/🚀✨🎉🔥💡-shared-middle-beta"];
  const astralMap = mb.compactRefLabels(astral);
  assert.equal(new Set(astralMap.values()).size, 2);
  for (const name of astral) {
    const out = astralMap.get(name);
    assertCompactInvariants(name, out, { maxChars: MAX, minPrefix: MIN_PREFIX });
    // No lone UTF-16 surrogates after compaction.
    assert(!/[\uD800-\uDFFF]/.test(out.replace(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g, "")));
  }
}

// ── 7. Collision avoidance & order independence ───────────────
{
  // Both prefix-11111-suffix-end and prefix-22222-suffix-end have every 3-gram shared
  // with the corpus, so their #1 candidate collides on "prefix-…suffix-end".
  const labels = ["prefix-11111-suffix-end", "prefix-22222-suffix-end", "other-11111-22222-xyz"];
  const forward = mb.compactRefLabels(labels);
  const reversed = mb.compactRefLabels([...labels].reverse());
  assert.equal(
    new Set(forward.values()).size,
    3,
    "colliding peers must resolve to distinct labels",
  );
  for (const name of labels) {
    assertCompactInvariants(name, forward.get(name), { maxChars: MAX, minPrefix: MIN_PREFIX });
    assert.equal(
      forward.get(name),
      reversed.get(name),
      `compactRefLabels must be order-independent for ${name}`,
    );
  }
  assert(forward.get("prefix-11111-suffix-end").includes("11111"));
  assert(forward.get("prefix-22222-suffix-end").includes("22222"));

  // Collision with an already-short literal ref in the same corpus.
  const longName = "refactor/decouple-history-renderer";
  const shortCollision = mb.compactRefLabel(longName); // "refactor/…renderer"
  const withShort = mb.compactRefLabels([shortCollision, longName]);
  assert.equal(withShort.get(shortCollision), shortCollision);
  assert.notEqual(withShort.get(longName), shortCollision);
  assertCompactInvariants(longName, withShort.get(longName), {
    maxChars: MAX,
    minPrefix: MIN_PREFIX,
  });

  // Unavoidable single-window collision keeps clean primary cut rather than shifting
  // peers onto worse arbitrary mid-word cuts (A9).
  const unavoidable = [
    "origin/team/2026/sprint-14-feature-x-v1",
    "origin/team/2026/sprint-15-feature-x-v1",
  ];
  const unavoidableMap = mb.compactRefLabels(unavoidable);
  for (const name of unavoidable) {
    assertCompactInvariants(name, unavoidableMap.get(name), {
      maxChars: MAX,
      minPrefix: MIN_PREFIX,
    });
  }
  assert.equal(
    unavoidableMap.get(unavoidable[0]),
    unavoidableMap.get(unavoidable[1]),
    "unavoidable middle-only collisions keep clean primary cut",
  );

  // Single-sibling allLabels in compactRefLabel matches compactRefLabels (A2).
  assert.equal(
    mb.compactRefLabel("origin/consolidation/phase1-storage-cleanup", {
      allLabels: ["origin/consolidation/phase1-query-cache"],
    }),
    mb
      .compactRefLabels(["origin/consolidation/phase1-storage-cleanup"], {
        allLabels: ["origin/consolidation/phase1-query-cache"],
      })
      .get("origin/consolidation/phase1-storage-cleanup"),
    "compactRefLabel must include label itself in corpus when allLabels holds one sibling",
  );

  // Multi-code-point grapheme clusters (NFD combining marks, flags, ZWJ emoji) never split (A7).
  const nfdPair = ["feat/xe\u030112345678901234", "feat/xe\u0301abcdefghijk123"];
  const nfdCompact = mb.compactRefLabels(nfdPair).get(nfdPair[0]);
  assert(nfdCompact.includes("…"), `NFD label must compact: ${nfdCompact}`);
  assert(!nfdCompact.includes("…\u0301"), `combining mark attached to ellipsis: ${nfdCompact}`);
  const flagCompact = mb.compactRefLabel("aaaa🇺🇸-shared-middle-branch-alpha", {
    allLabels: ["aaaa🇺🇸-shared-middle-branch-beta"],
  });
  assert(
    !flagCompact.includes("\u{1F1FA}…") && !flagCompact.includes("…\u{1F1F8}"),
    `regional-indicator flag split: ${flagCompact}`,
  );
  const zwjFamily = "👨‍👩‍👧‍👦";
  const zwjCompact = mb.compactRefLabel(`abcd${zwjFamily}efghijklmnopqrstuvwxyz`, {
    allLabels: [`abcd${zwjFamily}efghijklmno1234567890`],
  });
  assert(zwjCompact.includes(zwjFamily), `ZWJ emoji cluster split: ${zwjCompact}`);

  // Regression guard for A1: colliding 8-ref group with an unsatisfiable trailing pair
  // must reject/solve in linear/bipartite time (< 25 ms) at both default and larger maxChars.
  const adversarialGroup = [
    "origi/a1-shared-pipeline-0001-long-feature-v1",
    "origi/b2-shared-pipeline-0002-long-feature-v1",
    "origi/c3-shared-pipeline-0003-long-feature-v1",
    "origi/d4-shared-pipeline-0004-long-feature-v1",
    "origi/e5-shared-pipeline-0005-long-feature-v1",
    "origi/f6-shared-pipeline-0006-long-feature-v1",
    "origi/zz-shared-pipeline-0014-long-feature-v1",
    "origi/zz-shared-pipeline-0015-long-feature-v1",
  ];
  for (const limit of [18, 22]) {
    const t0 = performance.now();
    const res = mb.compactRefLabels(adversarialGroup, { maxChars: limit });
    const dt = performance.now() - t0;
    assert.equal(res.size, adversarialGroup.length);
    assert(dt < 25, `adversarial 8-ref collision at maxChars=${limit} took ${dt.toFixed(1)} ms`);
  }
}

// ── 8. Unusual option bounds stay clamped and valid ───────────
{
  const longRef = "origin/consolidation/phase1-storage-cleanup";
  assertCompactInvariants(
    longRef,
    mb.compactRefLabel(longRef, { maxChars: 6, minPrefix: 5, minSuffix: 4 }),
    { maxChars: 6, minPrefix: 5 },
  );
  assertCompactInvariants(
    longRef,
    mb.compactRefLabel(longRef, { maxChars: 8, minPrefix: 10, minSuffix: 4 }),
    { maxChars: 8, minPrefix: 10 },
  );
  assert.equal(mb.compactRefLabel(longRef, { maxChars: 1 }), "…");
  assert.equal(mb.compactRefLabel(longRef, { maxChars: 0 }), "");
}

// ── 9. Performance on a large 500-ref corpus ──────────────────
{
  const bigCorpus = [];
  for (let i = 0; i < 500; i += 1) {
    bigCorpus.push(
      `origin/consolidation/phase${(i % 4) + 1}-worker-task-${String(i).padStart(4, "0")}`,
    );
  }
  const start = performance.now();
  const map = mb.compactRefLabels(bigCorpus);
  const elapsedMs = performance.now() - start;
  assert.equal(map.size, 500);
  assert.equal(new Set(map.values()).size, 500, "all 500 distinct refs must stay distinct");
  assert(elapsedMs < 200, `500-ref compaction took ${elapsedMs.toFixed(1)} ms`);
}

// ── 10. refChip / refChipHtml displayLabel separation & tooltip contract ──
{
  const { tipAddsInformation } = loadTooltipChecks();
  const full = "origin/consolidation/phase1-storage-cleanup";
  const display = "origi…rage-cleanup";
  const ref = `refs/remotes/${full}`;

  const html = mb.refChipHtml(full, {
    label: full,
    displayLabel: display,
    kind: "remote",
    ref,
    menu: "inline",
  });
  assert(html.includes(`data-tip-text="${full}"`), "refChipHtml keeps full label in data-tip-text");
  assert(
    html.includes(`aria-label="Actions for ${full}"`),
    "refChipHtml keeps full label in aria-label",
  );
  assert(
    html.includes(`<span class="git-ref-label">${display}</span>`),
    "refChipHtml renders displayLabel in .git-ref-label",
  );
  const menuMatch = html.match(/data-ref-menu="([^"]+)"/);
  assert(menuMatch, "refChipHtml emits data-ref-menu");
  const menuData = JSON.parse(menuMatch[1].replaceAll("&quot;", '"'));
  assert.equal(menuData.name, full);
  assert.equal(menuData.label, full);

  // Escaping of displayLabel and full-name .sr-only text in passive refChipHtml.
  const escapedHtml = mb.refChipHtml("feat/<tag>-long-name", {
    label: "feat/<tag>-long-name",
    displayLabel: "feat/…<tag>",
    menu: false,
  });
  assert(
    escapedHtml.includes('<span class="git-ref-label" aria-hidden="true">feat/…&lt;tag&gt;</span>'),
  );
  assert(escapedHtml.includes('<span class="sr-only">feat/&lt;tag&gt;-long-name</span>'));
  assert(!escapedHtml.includes("<tag>"));

  // Empty displayLabel falls back to canonical label instead of blanking the chip (A6).
  const emptyDisplayHtml = mb.refChipHtml("main", { label: "main", displayLabel: "", menu: false });
  assert(emptyDisplayHtml.includes('<span class="git-ref-label">main</span>'));
  assert(!emptyDisplayHtml.includes("sr-only"));

  // Passive (menu: false) compacted refChip keeps full-name .sr-only text AND still triggers
  // tipAddsInformation because visually hidden .sr-only text does not repeat the visual label.
  const passiveCompacted = mb.refChip(full, {
    label: full,
    displayLabel: display,
    kind: "remote",
    menu: false,
  });
  assert.equal(
    passiveCompacted.querySelector(".git-ref-label").getAttribute("aria-hidden"),
    "true",
  );
  assert.equal(passiveCompacted.querySelector(".sr-only").textContent, full);
  assert.equal(
    tipAddsInformation(passiveCompacted),
    true,
    "passive compacted chip must show full-name tooltip despite .sr-only full name",
  );

  // Inline compacted refChip: even when NOT CSS-overflowed (scrollWidth === clientWidth),
  // tipAddsInformation returns true because visible text !== data-tip-text.
  const inlineCompacted = mb.refChip(full, {
    label: full,
    displayLabel: display,
    kind: "remote",
    ref,
    menu: "inline",
  });
  const inlineLabel = inlineCompacted.querySelector(".git-ref-label");
  inlineLabel.clientWidth = 120;
  inlineLabel.scrollWidth = 120;
  assert.equal(inlineLabel.textContent, display);
  assert.equal(inlineCompacted.getAttribute("data-tip-text"), full);
  assert.equal(inlineCompacted.getAttribute("aria-label"), `Actions for ${full}`);
  assert.equal(JSON.parse(inlineCompacted.getAttribute("data-ref-menu")).label, full);
  assert.equal(
    tipAddsInformation(inlineCompacted),
    true,
    "compacted inline chip must show full-name tooltip even without CSS overflow",
  );

  // Inline short uncompacted refChip without CSS overflow suppresses redundant tooltip.
  const inlineShort = mb.refChip("main", { label: "main", kind: "branch", menu: "inline" });
  const shortLabel = inlineShort.querySelector(".git-ref-label");
  shortLabel.clientWidth = 40;
  shortLabel.scrollWidth = 40;
  assert.equal(
    tipAddsInformation(inlineShort),
    false,
    "uncompacted unclipped inline chip must not show a redundant tooltip",
  );

  // Sibling overlay (.git-ref-menu-hit) mounted via mountRefMenus:
  const compactedChip = mb.refChip(full, {
    label: full,
    displayLabel: display,
    kind: "remote",
    ref,
    menu: "sibling",
  });
  compactedChip.box = { left: 10, right: 120, top: 3, width: 110, height: 16 };
  const compactedLabel = compactedChip.querySelector(".git-ref-label");
  compactedLabel.clientWidth = 100;
  compactedLabel.scrollWidth = 100;

  const shortChip = mb.refChip("main", {
    label: "main",
    kind: "branch",
    ref: "refs/heads/main",
    menu: "sibling",
  });
  shortChip.box = { left: 130, right: 170, top: 3, width: 40, height: 16 };
  const shortChipLabel = shortChip.querySelector(".git-ref-label");
  shortChipLabel.clientWidth = 30;
  shortChipLabel.scrollWidth = 30;

  const primary = new TestElement("div");
  primary.box = { left: 0, right: 300, top: 0, width: 300, height: 22 };
  const host = new TestElement("div");
  host.box = { left: 0, right: 300, top: 0, width: 300, height: 22 };
  primary.append(compactedChip, shortChip);
  host.append(primary);
  const release = mb.mountRefMenus(primary, host);

  const hits = host.querySelectorAll(".git-ref-menu-hit");
  assert.equal(hits.length, 2);
  // Before pointerenter/position, compacted chip's overlay already carries full data-tip-text.
  assert.equal(hits[0].getAttribute("data-tip-text"), full);
  assert.equal(hits[0].getAttribute("aria-label"), `Actions for ${full}`);
  assert.equal(JSON.parse(hits[0].getAttribute("data-ref-menu")).label, full);
  assert.equal(tipAddsInformation(hits[0]), true);
  assert.equal(hits[1].getAttribute("data-tip-text"), null);

  // Trigger position() on pointerenter at full width: compacted keeps tip, short omits tip.
  host.listeners.get("pointerenter")({ target: host });
  assert.equal(hits[0].getAttribute("data-tip-text"), full);
  assert.equal(tipAddsInformation(hits[0]), true);
  assert.equal(hits[1].getAttribute("data-tip-text"), null);

  // Narrow the row so the short chip is horizontally clipped: now its overlay gets a tip too.
  primary.box = { left: 0, right: 150, top: 0, width: 150, height: 22 };
  host.listeners.get("pointerenter")({ target: host });
  assert.equal(hits[1].getAttribute("data-tip-text"), "main");
  assert.equal(tipAddsInformation(hits[1]), true);

  release();
}

console.log("OK compact ref label behavior");
