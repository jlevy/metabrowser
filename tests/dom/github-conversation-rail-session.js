// Browserless session for shared GitHub UI primitives (`github-ui.js`), Conversation &
// Timeline engine (`conversation-view.js`), and responsive right-hand Metadata Rail
// (`metadata-rail.js`).
//
// Runs the production ES modules directly in Node over a lightweight DOM implementation
// and prints deterministic JSON verified by tests/test_github_conversation_rail_session.py.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(__dirname, "../..");
const githubDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");

class FakeNode {
  constructor(tag) {
    this.tagName = tag ? tag.toUpperCase() : "#text";
    this.attrs = new Map();
    const toDataAttr = (prop) =>
      `data-${String(prop).replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)}`;
    this.dataset = new Proxy(
      {},
      {
        get: (_t, prop) => {
          const val = this.attrs.get(toDataAttr(prop));
          return val === undefined ? undefined : val;
        },
        set: (_t, prop, value) => {
          this.attrs.set(toDataAttr(prop), String(value));
          return true;
        },
        deleteProperty: (_t, prop) => {
          this.attrs.delete(toDataAttr(prop));
          return true;
        },
      },
    );
    this.children = [];
    this.childNodes = this.children;
    this.parentNode = null;
    this.listeners = new Map();
    this.hidden = false;
    this._open = false;
    this._text = "";
    this.scrolled = false;
    this.classList = {
      toggle: (name, force) => {
        const set = new Set((this.attrs.get("class") || "").split(/\s+/).filter(Boolean));
        const has = set.has(name);
        const want = force === undefined ? !has : Boolean(force);
        if (want) {
          set.add(name);
        } else {
          set.delete(name);
        }
        this.attrs.set("class", [...set].join(" "));
      },
      contains: (name) => (this.attrs.get("class") || "").split(/\s+/).includes(name),
    };
  }
  get parentElement() {
    return this.parentNode instanceof FakeNode && this.parentNode.tagName !== "#text"
      ? this.parentNode
      : null;
  }
  get open() {
    return this._open;
  }
  set open(v) {
    this._open = Boolean(v);
    if (this._open) {
      this.attrs.set("open", "");
    } else {
      this.attrs.delete("open");
    }
  }
  get className() {
    return this.attrs.get("class") || "";
  }
  set className(v) {
    this.attrs.set("class", String(v));
  }
  get firstChild() {
    return this.children[0] || null;
  }
  get nextSibling() {
    if (!this.parentNode) {
      return null;
    }
    const idx = this.parentNode.children.indexOf(this);
    return idx >= 0 && idx + 1 < this.parentNode.children.length
      ? this.parentNode.children[idx + 1]
      : null;
  }
  get textContent() {
    if (this.tagName === "#text") {
      return this._text;
    }
    return this.children.map((c) => c.textContent).join("");
  }
  set textContent(v) {
    this.children = [];
    this.childNodes = this.children;
    this._text = String(v);
    if (this.tagName !== "#text" && this._text !== "") {
      const t = new FakeNode(null);
      t._text = this._text;
      t.parentNode = this;
      this.children.push(t);
    }
  }
  setAttribute(name, value) {
    this.attrs.set(name, String(value));
    if (name === "hidden") {
      this.hidden = true;
    }
    if (name === "open") {
      this._open = true;
    }
  }
  getAttribute(name) {
    return this.attrs.has(name) ? this.attrs.get(name) : null;
  }
  hasAttribute(name) {
    return this.attrs.has(name);
  }
  cloneNode(deep = false) {
    const copy = new FakeNode(this.tagName === "#text" ? null : this.tagName);
    copy._text = this._text;
    copy.hidden = this.hidden;
    copy._open = this._open;
    for (const [k, v] of this.attrs) {
      copy.attrs.set(k, v);
    }
    if (deep) {
      for (const child of this.children) {
        copy.append(child.cloneNode(true));
      }
    }
    return copy;
  }
  scrollIntoView() {
    this.scrolled = true;
  }
  remove() {
    if (!this.parentNode) {
      return;
    }
    const idx = this.parentNode.children.indexOf(this);
    if (idx >= 0) {
      this.parentNode.children.splice(idx, 1);
    }
    this.parentNode = null;
  }
  append(...items) {
    for (const item of items) {
      if (item === null || item === undefined) {
        continue;
      }
      const node =
        typeof item === "string" ? Object.assign(new FakeNode(null), { _text: item }) : item;
      if (node.parentNode) {
        node.remove();
      }
      node.parentNode = this;
      this.children.push(node);
    }
  }
  replaceChildren(...items) {
    for (const c of this.children) {
      c.parentNode = null;
    }
    this.children.length = 0;
    this.append(...items);
  }
  insertBefore(node, before) {
    if (node.parentNode) {
      node.remove();
    }
    node.parentNode = this;
    const idx = before ? this.children.indexOf(before) : -1;
    if (idx < 0) {
      this.children.push(node);
    } else {
      this.children.splice(idx, 0, node);
    }
  }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) {
      this.listeners.set(type, []);
    }
    this.listeners.get(type).push(fn);
  }
  dispatchEvent(event) {
    const fns = this.listeners.get(event.type) || [];
    for (const fn of fns) {
      fn(event);
    }
  }
  querySelectorAll(selector) {
    const out = [];
    const wantClass = selector.startsWith(".") ? selector.slice(1) : null;
    const wantId = selector.startsWith("#") ? selector.slice(1) : null;
    const visit = (n) => {
      for (const c of n.children) {
        if (wantClass && c.classList.contains(wantClass)) {
          out.push(c);
        } else if (wantId && c.getAttribute("id") === wantId) {
          out.push(c);
        } else if (!wantClass && !wantId && c.tagName === selector.toUpperCase()) {
          out.push(c);
        }
        visit(c);
      }
    };
    visit(this);
    return out;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
  closest() {
    return null;
  }
}

function installFakeDom() {
  const domStats = { domParserCalls: 0, observers: [] };
  globalThis.HTMLElement = FakeNode;
  globalThis.MouseEvent = class MouseEvent {
    constructor(type, opts = {}) {
      this.type = type;
      this.button = opts.button ?? 0;
      this.metaKey = Boolean(opts.metaKey);
      this.ctrlKey = Boolean(opts.ctrlKey);
      this.shiftKey = Boolean(opts.shiftKey);
      this.altKey = Boolean(opts.altKey);
      this.defaultPrevented = false;
    }
    preventDefault() {
      this.defaultPrevented = true;
    }
  };
  globalThis.IntersectionObserver = class IntersectionObserver {
    constructor(cb) {
      this.cb = cb;
      this.disconnected = false;
      domStats.observers.push(this);
    }
    observe(target) {
      this.target = target;
    }
    trigger(entries) {
      if (!this.disconnected) {
        this.cb(entries);
      }
    }
    disconnect() {
      this.disconnected = true;
    }
  };
  globalThis.document = {
    createElement: (tag) => new FakeNode(tag),
    createElementNS: (_ns, tag) => new FakeNode(tag),
    importNode: (node, deep) =>
      node && typeof node.cloneNode === "function" ? node.cloneNode(deep) : node,
  };
  globalThis.DOMParser = class DOMParser {
    parseFromString() {
      domStats.domParserCalls += 1;
      const svg = new FakeNode("svg");
      return { body: { firstElementChild: svg, querySelector: () => svg } };
    }
  };
  globalThis.window = {
    location: { hash: "#issuecomment-101" },
    history: { state: {}, replaceState() {} },
  };
  return domStats;
}

function fakeMb() {
  const counters = { decorateCalls: 0, owned: [] };
  const mb = {
    counters,
    icons: { copy: "<svg data-icon='copy'></svg>" },
    formatInteger: (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ","),
    formatTimestamp: (sec) => `ts:${Math.round(sec)}`,
    shortCommit: (oid) => String(oid).slice(0, 7),
    titleNodes: (text) => [text],
    ageLabel: (sec, opts = {}) => {
      const el = new FakeNode("time");
      el.className = opts.className || "";
      el.textContent = `age:${Math.round(sec)}`;
      if (opts.tip) {
        el.setAttribute("data-tip-text", opts.tip);
      }
      return el;
    },
    retellAge: (el, sec) => {
      el.textContent = `retold:${Math.round(sec)}`;
    },
    actorIdentity: (name, opts = {}) => {
      const el = new FakeNode("span");
      el.className = opts.className || "actor-identity";
      el.setAttribute("data-actor", name);
      if (opts.avatar) {
        el.setAttribute("data-avatar", opts.avatar);
      }
      el.textContent = name;
      return el;
    },
    decorateExternalLink: (a, opts) => {
      counters.decorateCalls += 1;
      a.setAttribute("data-external", opts?.icon ? `true:${opts.icon}` : "true");
      return a;
    },
    ownDelegate: (el) => {
      counters.owned.push(el);
      el.setAttribute("data-mb-owner", "test-owner");
      return el;
    },
    refChip: (name, opts = {}) => {
      const el = new FakeNode("span");
      el.className = `git-ref git-ref-${opts.kind || "remote"}`;
      el.textContent = opts.label || name;
      return el;
    },
    highlightChange: (el) => {
      el.setAttribute("data-highlighted", "true");
    },
  };
  return mb;
}

async function runWireParityMode(conv, mb) {
  const raw = fs.readFileSync(0, "utf8");
  const payload = JSON.parse(raw);
  const parsed = conv.parseUnifiedTimelineProjection(payload.projection, payload.revision);
  assert.ok(parsed, "parseUnifiedTimelineProjection returned null for Python wire payload");
  const renderedByKind = {};
  const renderedNodes = [];
  for (const ev of parsed.events) {
    const row = conv.renderTimelineEventRow(ev, { mb, sameRepo: payload.sameRepo });
    if (row) {
      renderedNodes.push(row);
      if (!renderedByKind[ev.kind]) {
        renderedByKind[ev.kind] = [];
      }
      const states = row
        .querySelectorAll(".github-issue-state-icon")
        .map((n) => n.getAttribute("data-state"));
      const links = row
        .querySelectorAll("a")
        .map((a) => ({ href: a.getAttribute("href"), external: a.getAttribute("data-external") }));
      renderedByKind[ev.kind].push({ text: row.textContent, issueStates: states, links });
    }
  }
  const threads = conv.groupReviewThreads(payload.reviewComments || [], parsed.reviewThreads);
  process.stdout.write(
    `${JSON.stringify(
      {
        eventCount: parsed.events.length,
        reviewThreadCount: parsed.reviewThreads.length,
        closingIssueCount: parsed.closingIssues.length,
        commentMetaKeys: Object.keys(parsed.commentMeta).sort(),
        descriptionReactions: parsed.descriptionReactions,
        renderedByKind,
        threads: threads.map((t) => ({
          rootId: t.root.id,
          replyCount: t.replies.length,
          resolved: t.resolved,
          resolvedBy: t.resolvedBy,
          outdated: t.outdated,
        })),
      },
      null,
      2,
    )}\n`,
  );
}

async function main() {
  const domStats = installFakeDom();
  const mb = fakeMb();

  const ui = await import(pathToFileURL(path.join(githubDir, "github-ui.js")).href);
  const conv = await import(pathToFileURL(path.join(githubDir, "conversation-view.js")).href);
  const rail = await import(pathToFileURL(path.join(githubDir, "metadata-rail.js")).href);

  if (process.argv.includes("--wire-stdin")) {
    await runWireParityMode(conv, mb);
    return;
  }

  // 1. Badges, edited cue, reactions bar, minimized disclosure, commitRef, entityMention
  const ownerBadge = ui.authorAssociationBadge("OWNER");
  assert.equal(ownerBadge?.textContent, "Owner");
  assert.equal(ui.authorAssociationBadge("NONE"), null);
  assert.equal(ui.botBadge(true)?.textContent, "bot");
  assert.equal(ui.botBadge(false), null);
  assert.equal(ui.editedCue("2026-12-24T12:00:00Z", mb)?.textContent, "edited");
  assert.equal(ui.tabCountPill(1234, mb)?.textContent, "1,234");

  const rxBar = ui.reactionsBar(
    [
      { content: "+1", count: 6 },
      { content: "rocket", count: 1 },
      { content: "heart", count: 0 },
      { content: "", count: 3 },
    ],
    mb,
  );
  assert.ok(rxBar);
  assert.equal(rxBar.children.length, 2);
  assert.equal(rxBar.children[0].textContent, "👍6");
  assert.equal(rxBar.children[1].textContent, "🚀1");

  const minBox = ui.minimizedDisclosure("OFF_TOPIC", ui.h("p", {}, ["hidden text"]));
  assert.equal(minBox.tagName, "DETAILS");
  assert.equal(minBox.children[0].textContent, "This comment was hidden as off topic.");

  // 1b. commitRef copyable delegates via mb.ownDelegate and caches registryIcon SVG parse
  const beforeCopyParses = domStats.domParserCalls;
  const openedRoutes = [];
  const cRef = ui.commitRef({
    oid: "1234567890abcdef1234567890abcdef12345678",
    href: "/commit/1234567890abcdef1234567890abcdef12345678",
    copyable: true,
    onOpen: (href) => openedRoutes.push(href),
    mb,
  });
  assert.equal(cRef.children[0].tagName, "A");
  assert.equal(cRef.children[0].textContent, "1234567");
  assert.equal(cRef.children[1].getAttribute("data-mb-copy"), "text");
  assert.equal(cRef.children[1].getAttribute("data-mb-owner"), "test-owner");
  assert.equal(mb.counters.owned.length, 1);

  // Second registryIcon call reuses cached template (no second DOMParser call)
  ui.commitRef({
    oid: "abcdef1234567890abcdef1234567890abcdef12",
    copyable: true,
    mb,
  });
  assert.equal(domStats.domParserCalls, beforeCopyParses + 1);

  // 1c. commitRef external single decorateExternalLink & invalid external URL returns plain span
  mb.counters.decorateCalls = 0;
  const extCommit = ui.commitRef({
    oid: "1234567890abcdef1234567890abcdef12345678",
    href: "https://github.com/octo/demo/commit/1234567890abcdef1234567890abcdef12345678",
    external: true,
    mb,
  });
  assert.equal(extCommit.tagName, "A");
  assert.equal(extCommit.getAttribute("data-external"), "true:github");
  assert.equal(mb.counters.decorateCalls, 1);

  mb.counters.decorateCalls = 0;
  const badExtCommit = ui.commitRef({
    oid: "1234567890abcdef1234567890abcdef12345678",
    href: "javascript:alert(1)",
    external: true,
    mb,
  });
  assert.equal(badExtCommit.tagName, "SPAN");
  assert.equal(mb.counters.decorateCalls, 0);

  // 1d. Strict internal href validation blocks javascript:, //, and unallowlisted paths
  for (const badHref of [
    "javascript:alert(1)",
    "//evil.example/issue/1",
    "/raw/secret",
    "/issue/../raw/secret",
    "https://evil.example/issue/1",
  ]) {
    const blockedCommit = ui.commitRef({
      oid: "1234567890abcdef1234567890abcdef12345678",
      href: badHref,
      onOpen: (href) => openedRoutes.push(href),
      mb,
    });
    assert.equal(blockedCommit.tagName, "SPAN", `commitRef allowed unsafe href: ${badHref}`);

    const blockedMention = ui.entityMention({
      kind: "issue",
      state: "open",
      title: "Unsafe",
      number: 1,
      href: badHref,
      onOpen: (href) => openedRoutes.push(href),
      mb,
    });
    assert.equal(
      blockedMention.querySelectorAll("a").length,
      0,
      `entityMention allowed unsafe href: ${badHref}`,
    );
  }
  assert.equal(openedRoutes.length, 0);

  // 1e. entityMention maps duplicate -> not_planned
  const dupMention = ui.entityMention({
    kind: "issue",
    state: "closed",
    state_reason: "duplicate",
    title: "Duplicate issue",
    number: 89,
    href: "/issue/89",
    mb,
  });
  assert.equal(
    dupMention.querySelector(".github-issue-state-icon")?.getAttribute("data-state"),
    "not_planned",
  );

  // 1f. stickyHeaderBar only reveals when header scrolled above scroll container
  const headerEl = ui.h("div", {});
  const sticky = ui.stickyHeaderBar({
    headerEl,
    paneEl: null,
    stateIcon: ui.h("span", {}),
    titleNodes: ["Title"],
    number: 42,
  });
  const io = domStats.observers.at(-1);
  assert.ok(io);
  assert.equal(sticky.element.hidden, true);
  // Hidden / zero-height header must NOT reveal sticky bar
  io.trigger([
    {
      isIntersecting: false,
      boundingClientRect: { height: 0, bottom: 0 },
      rootBounds: { top: 0 },
    },
  ]);
  assert.equal(sticky.element.hidden, true);
  // Header below viewport must NOT reveal sticky bar
  io.trigger([
    {
      isIntersecting: false,
      boundingClientRect: { height: 100, bottom: 400 },
      rootBounds: { top: 0 },
    },
  ]);
  assert.equal(sticky.element.hidden, true);
  // Header scrolled above top reveals sticky bar
  io.trigger([
    {
      isIntersecting: false,
      boundingClientRect: { height: 100, bottom: -10 },
      rootBounds: { top: 0 },
    },
  ]);
  assert.equal(sticky.element.hidden, false);
  // Header back in view hides sticky bar
  io.trigger([
    {
      isIntersecting: true,
      boundingClientRect: { height: 100, bottom: 50 },
      rootBounds: { top: 0 },
    },
  ]);
  assert.equal(sticky.element.hidden, true);
  sticky.dispose();

  // 2. Rendered text LRU cache (separate description vs part pools + PR vs Issue keys)
  const cache = conv.createRenderedTextCache();
  cache.remember("src1", "pull", 7, "body", "pull desc", {
    html: "<p>pull</p>",
    assets: ["a.css"],
  });
  cache.remember("src1", "issue", 7, "body", "issue desc", { html: "<p>issue</p>" });
  cache.remember("src1", "issue", 7, "issue_comment/10", "hi", { html: "<p>hi</p>" });
  assert.equal(cache.lookup("src1", "pull", 7, "body", "pull desc")?.html, "<p>pull</p>");
  assert.equal(cache.lookup("src1", "issue", 7, "body", "issue desc")?.html, "<p>issue</p>");
  assert.equal(cache.lookup("src1", "issue", 7, "body", "other desc"), null);
  const cacheStats = cache.stats();
  assert.equal(cacheStats.descriptions.texts, 2);
  assert.equal(cacheStats.parts.texts, 1);

  // 3. Unified timeline parsing + wire-accurate review_threads (no id, string root_comment_id)
  const parsed = conv.parseUnifiedTimelineProjection(
    {
      record_revision: "rev-1",
      state: "complete",
      events: [
        {
          kind: "labeled",
          id: "E1",
          actor: "alice",
          label: { name: "bug", color: "d73a4a" },
          created_at: "2026-12-24T10:00:00Z",
        },
        {
          kind: "renamed",
          id: "E2",
          actor: "alice",
          previous_title: "Old",
          current_title: "New",
          created_at: "2026-12-24T10:01:00Z",
        },
        {
          kind: "cross_referenced",
          id: "E3",
          actor: "bob",
          source_kind: "pull",
          source_number: 42,
          source_title: "Fix bug",
          source_state: "merged",
          created_at: "2026-12-24T10:02:00Z",
        },
        {
          kind: "head_ref_force_pushed",
          id: "E4",
          actor: "alice",
          ref_name: "feat",
          before_oid: "aaaaaaa000000000000000000000000000000000",
          after_oid: "bbbbbbb000000000000000000000000000000000",
          created_at: "2026-12-24T10:03:00Z",
        },
        {
          kind: "closed",
          id: "E5",
          actor: "alice",
          state_reason: "completed",
          commit_oid: "ccccccc000000000000000000000000000000000",
          created_at: "2026-12-24T10:04:00Z",
        },
      ],
      review_threads: [
        {
          root_comment_id: "500",
          is_resolved: true,
          is_outdated: false,
          resolved_by: "alice",
          resolved_by_avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
      ],
      closing_issues: [{ number: 88, title: "Track parity", state: "open" }],
      comment_meta: {
        "comment:101": { last_edited_at: "2026-12-24T11:00:00Z", is_minimized: false },
      },
      description_edited_at: "2026-12-24T09:00:00Z",
    },
    "rev-1",
  );
  assert.ok(parsed);
  assert.equal(parsed.events.length, 5);
  assert.equal(parsed.reviewThreads.length, 1);
  assert.equal(parsed.closingIssues.length, 1);

  const renderedEvents = parsed.events
    .map((ev) => conv.renderTimelineEventRow(ev, { mb, sameRepo: "octo/demo" }))
    .filter(Boolean);
  assert.equal(renderedEvents.length, 5);
  assert.match(renderedEvents[1].textContent, /Old → New/);
  assert.match(renderedEvents[2].textContent, /Fix bug #42/);
  assert.match(renderedEvents[4].textContent, /closed this as completed in ccccccc/);

  // 3b. scrollToCommentFragment opens collapsed ancestor <details> before scrolling
  const card = conv.buildConversationCard({
    kind: "comment",
    anchorId: "issuecomment-101",
    author: "alice",
    avatar: "https://avatars.githubusercontent.com/u/1?s=40",
    association: "MEMBER",
    isOriginalAuthor: true,
    verb: "commented",
    at: "2026-12-24T10:05:00Z",
    editedAt: "2026-12-24T11:00:00Z",
    reactions: [{ content: "+1", count: 2 }],
    bodyNode: ui.h("div", {}, ["hello"]),
    mb,
  });
  const collapsedDetails = conv.wrapResolvedThread({
    path: "a.py",
    resolvedBy: "alice",
    replyCount: 0,
    bodyNode: card,
    mb,
  });
  assert.equal(collapsedDetails.open, false);
  const stage = ui.h("div", {}, [collapsedDetails]);
  assert.equal(conv.scrollToCommentFragment(stage, mb), true);
  assert.equal(collapsedDetails.open, true);
  assert.equal(card.scrolled, true);
  assert.equal(card.getAttribute("data-highlighted"), "true");

  // 3c. extractSuggestionBlocks O(N) on 4,000 unclosed fences + normal extraction
  const suggestions = conv.extractSuggestionBlocks(
    "Please fix:\n```suggestion\nconst x = 2;\n```\n",
  );
  assert.deepEqual(suggestions, ["const x = 2;"]);
  const t0 = performance.now();
  const pathological = conv.extractSuggestionBlocks("```suggestion\n".repeat(4000));
  const elapsedMs = performance.now() - t0;
  assert.deepEqual(pathological, []);
  assert.ok(elapsedMs < 250, `extractSuggestionBlocks took too long: ${elapsedMs}ms`);
  const suggestionNode = conv.renderSuggestionPreview(suggestions[0], " const x = 1;");
  assert.match(suggestionNode.textContent, /Suggested change/);

  // 3d. groupReviewThreads resolves string root_comment_id against numeric comment.id
  const threads = conv.groupReviewThreads(
    [
      {
        id: 500,
        path: "a.py",
        line: 10,
        outdated: false,
        reply: false,
        at: "2026-12-24T10:00:00Z",
      },
      {
        id: 501,
        path: "a.py",
        line: 10,
        outdated: false,
        reply: true,
        inReplyTo: 500,
        at: "2026-12-24T10:01:00Z",
      },
    ],
    parsed.reviewThreads,
  );
  assert.equal(threads.length, 1);
  assert.equal(threads[0].resolved, true);
  assert.equal(threads[0].resolvedBy, "alice");
  assert.equal(threads[0].replies.length, 1);
  const resolvedBox = conv.wrapResolvedThread({
    path: "a.py",
    resolvedBy: "alice",
    replyCount: 1,
    bodyNode: ui.h("div", {}, ["thread"]),
    mb,
  });
  assert.match(resolvedBox.children[0].textContent, /Resolved by alice \(2 comments\)/);

  // 4. Metadata Rail ordering (populated sections only, Labels owned by header),
  // Issue zero-human-participants omission, empty -> null, milestone clamp, XSS defense
  const prRail = rail.describeMetadataRail({
    kind: "pull",
    reviewers: [{ login: "bob", state: "APPROVED" }],
    assignees: [{ login: "alice" }],
    labels: [{ name: "bug", color: "d73a4a" }],
    projects: [{ title: "Roadmap", status: "In Progress" }],
    milestone: { title: "v1.0", open_issues: 2, closed_issues: 8 },
    development: [{ number: 88, title: "Track parity", state: "open" }],
    participants: [{ login: "alice" }, { login: "bob" }],
    locked: true,
    activeLockReason: "resolved",
  });
  assert.deepEqual(
    prRail.sections.map((s) => s.id),
    ["reviewers", "assignees", "projects", "milestone", "development", "participants", "lock"],
  );

  const issueRailBotOnly = rail.describeMetadataRail({
    kind: "issue",
    issueType: { name: "Bug" },
    parentIssue: { number: 10, title: "Epic", state: "open" },
    subIssues: [{ number: 11, title: "Sub", state: "closed", state_reason: "completed" }],
    subIssuesSummary: { total: 1, completed: 1 },
    participants: [{ login: "dependabot[bot]", is_bot: true }],
  });
  assert.deepEqual(
    issueRailBotOnly.sections.map((s) => s.id),
    ["type", "relationships"],
  );

  // An issue or PR with zero populated rail sections returns null (no empty rail column)
  assert.equal(
    rail.renderMetadataRail({ kind: "issue", labels: [{ name: "bug" }], participants: [] }, { mb }),
    null,
  );

  const issueRailEl = rail.renderMetadataRail(
    {
      kind: "issue",
      assignees: [{ login: "alice", avatar_url: "https://avatars.githubusercontent.com/u/1?s=40" }],
      labels: [{ name: "enhancement", color: "a2eeef" }],
      issueType: { name: "Feature" },
      milestone: { title: "v2.0", open_issues: -5, closed_issues: 3 },
      parentIssue: {
        number: 10,
        title: "Dup parent",
        state: "closed",
        state_reason: "duplicate",
        href: "javascript:alert(1)",
      },
      participants: [
        { login: "alice", avatar_url: "https://avatars.githubusercontent.com/u/1?s=40" },
        { login: "bot[bot]", is_bot: true },
      ],
    },
    { mb },
  );
  assert.ok(issueRailEl);
  assert.equal(issueRailEl.tagName, "ASIDE");
  assert.equal(issueRailEl.querySelectorAll(".github-rail-section").length, 5);
  // Every rail section heading uses the shared uppercase companion-rail-heading primitive
  assert.equal(
    issueRailEl.querySelectorAll(".companion-rail-heading").filter((el) => el.tagName === "H3")
      .length,
    5,
  );
  assert.equal(issueRailEl.querySelectorAll(".github-rail-heading").length, 0);
  // Negative open_issues suppresses invalid milestone progress bar
  assert.equal(issueRailEl.querySelectorAll(".github-rail-progress").length, 0);
  // Internal parentIssue computes /issue/10 and ignores untrusted href, mapping duplicate -> not_planned
  const parentLink = issueRailEl.querySelector(".github-entity-mention-link");
  assert.equal(parentLink?.getAttribute("href"), "/issue/10");
  assert.equal(
    issueRailEl.querySelector(".github-issue-state-icon")?.getAttribute("data-state"),
    "not_planned",
  );
  // Narrow disclosure carries aria-controls matching sections container id
  const narrowSummary = issueRailEl.querySelector(".github-rail-narrow-summary");
  const sectionsContainer = issueRailEl.querySelector(".github-rail-sections");
  assert.equal(narrowSummary?.getAttribute("aria-controls"), sectionsContainer?.getAttribute("id"));
  // Narrow summaryBits include projects, relationships, and lock cues (Review A8)
  const cuesOnly = rail.describeMetadataRail({
    kind: "issue",
    projects: [{ title: "Roadmap" }],
    parentIssue: { number: 1, title: "Epic", state: "open" },
    locked: true,
  });
  assert.deepEqual(cuesOnly.summaryBits, ["1 project", "1 relationship", "Locked"]);

  process.stdout.write(
    `${JSON.stringify(
      {
        prRailOrder: prRail.sections.map((s) => s.id),
        issueRailBotOnlyOrder: issueRailBotOnly.sections.map((s) => s.id),
        timelineKinds: parsed.events.map((e) => e.kind),
        cacheStats,
        suggestionCount: suggestions.length,
        resolvedThreadReplies: threads[0].replies.length,
      },
      null,
      2,
    )}\n`,
  );
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
