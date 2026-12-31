// Browserless session for the `/issue/<n>` page (`builtin_plugins/github/issue-page.js`),
// visible-first issue prefetch (`issues-panel.js`), and pull-request detail metadata
// projection (`describePullMetadata` in `pull-page.js`).
//
// Drives production ES modules directly in Node and prints deterministic JSON pinned by
// tests/golden/cli-ui-github-issue-page.tryscript.md.

const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const repoRoot = path.resolve(__dirname, "../..");
const githubDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");

const RECORD_REV = "a".repeat(64);
const RECORD_REV_2 = "b".repeat(64);
const NOW_MS = Date.parse("2026-12-24T12:00:00Z");

const SAMPLE_ENVELOPE = {
  state: "current",
  reason: null,
  source: "https://github.com/octo/demo",
  number: 42,
  has_issues_enabled: true,
  fetched_at: "2026-12-24T11:55:00Z",
  verified_at: "2026-12-24T11:59:00Z",
  verified_by: "record",
  changed: false,
  record_revision: RECORD_REV,
  fresh_for_s: 300,
  probe_every_s: 60,
  refreshing: false,
  last_refresh: { outcome: "succeeded", at: "2026-12-24T11:55:00Z" },
  repository_labels: [
    { name: "bug", color: "d73a4a", description: "Something is not working" },
    { name: "parity", color: "0e8a16", description: "GitHub parity" },
  ],
  labels_pending: false,
  record: {
    schema_version: 1,
    projection_version: 1,
    source: "https://github.com/octo/demo",
    number: 42,
    fetched_at: "2026-12-24T11:55:00Z",
    reader: "alice",
    etags: {},
    enriched: true,
    issue: {
      number: 42,
      title: "Add full GitHub Issues browsing",
      body: "Track issue detail page parity.",
      body_truncated: false,
      state: "closed",
      state_reason: "completed",
      labels: [{ name: "bug", color: null, description: null }],
      author: "alice",
      author_avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
      author_association: "owner",
      author_is_bot: false,
      assignees: [{ login: "bob", avatar_url: "https://avatars.githubusercontent.com/u/2?s=40" }],
      milestone: { number: 3, title: "v1.0", state: "open", open_issues: 2, closed_issues: 8 },
      issue_type: { name: "Feature", color: "blue", description: "New capability" },
      reactions: [
        { content: "+1", count: 5 },
        { content: "rocket", count: 2 },
      ],
      comments_count: 1,
      locked: false,
      active_lock_reason: null,
      pinned: false,
      last_edited_at: "2026-12-24T11:30:00Z",
      created_at: "2026-12-20T10:00:00Z",
      updated_at: "2026-12-24T11:50:00Z",
      closed_at: "2026-12-24T11:50:00Z",
      closed_by: "alice",
      closed_by_avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
      parent_issue: { number: 10, title: "Roadmap epic", state: "open", state_reason: null },
      sub_issues: [
        { number: 43, title: "Issue catalog", state: "closed", state_reason: "completed" },
      ],
      sub_issues_total: 1,
      sub_issues_completed: 1,
      linked_prs: [
        { number: 99, title: "Implement issues tab", state: "merged", href: "/pull/99" },
        {
          number: 120,
          title: "Upstream helper",
          state: "open",
          repository: "other/repo",
          href: "https://github.com/other/repo/pull/120",
        },
      ],
      participants: [
        { login: "alice", avatar_url: "https://avatars.githubusercontent.com/u/1?s=40" },
        { login: "bob", avatar_url: "https://avatars.githubusercontent.com/u/2?s=40" },
      ],
      html_url: "https://github.com/octo/demo/issues/42",
    },
    comments: [
      {
        id: 501,
        author: "bob",
        author_avatar_url: "https://avatars.githubusercontent.com/u/2?s=40",
        author_association: "member",
        author_is_bot: false,
        body: "Looks great!",
        body_truncated: false,
        reactions: [{ content: "heart", count: 1 }],
        last_edited_at: null,
        is_minimized: false,
        minimized_reason: null,
        html_url: "https://github.com/octo/demo/issues/42#issuecomment-501",
        created_at: "2026-12-21T09:00:00Z",
        updated_at: "2026-12-21T09:00:00Z",
      },
    ],
    truncated: { comments: false, text: false },
  },
};

class MiniNode {
  constructor(tag) {
    this.tagName = tag ? tag.toUpperCase() : "#text";
    this.attrs = new Map();
    this.children = [];
    this.childNodes = this.children;
    this.parentNode = null;
    this.listeners = new Map();
    this.hidden = false;
    this._open = false;
    this._text = "";
    const toDataAttr = (prop) =>
      `data-${String(prop).replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)}`;
    this.dataset = new Proxy(
      {},
      {
        get: (_t, prop) => this.attrs.get(toDataAttr(prop)),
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
    this.classList = {
      add: (...names) => {
        const set = new Set((this.attrs.get("class") || "").split(/\s+/).filter(Boolean));
        for (const n of names) {
          set.add(n);
        }
        this.attrs.set("class", [...set].join(" "));
      },
      toggle: (name, force) => {
        const set = new Set((this.attrs.get("class") || "").split(/\s+/).filter(Boolean));
        const want = force === undefined ? !set.has(name) : Boolean(force);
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
    return this.parentNode instanceof MiniNode && this.parentNode.tagName !== "#text"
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
    return this.tagName === "#text" ? this._text : this.children.map((c) => c.textContent).join("");
  }
  set textContent(v) {
    this.children = [];
    this.childNodes = this.children;
    this._text = String(v);
    if (this.tagName !== "#text" && this._text !== "") {
      const t = new MiniNode(null);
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
  removeAttribute(name) {
    this.attrs.delete(name);
    if (name === "hidden") {
      this.hidden = false;
    }
    if (name === "open") {
      this._open = false;
    }
  }
  hasAttribute(name) {
    return this.attrs.has(name);
  }
  cloneNode(deep = false) {
    const copy = new MiniNode(this.tagName === "#text" ? null : this.tagName);
    copy._text = this._text;
    copy.hidden = this.hidden;
    copy._open = this._open;
    for (const [k, v] of this.attrs) {
      copy.attrs.set(k, v);
    }
    if (deep) {
      for (const c of this.children) {
        copy.append(c.cloneNode(true));
      }
    }
    return copy;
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
        typeof item === "string" ? Object.assign(new MiniNode(null), { _text: item }) : item;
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
  closest() {
    return null;
  }
  querySelectorAll(selector) {
    const out = [];
    const wantClass = selector.startsWith(".") ? selector.slice(1) : null;
    const wantId = selector.startsWith("#") ? selector.slice(1) : null;
    const wantLang = selector === 'pre[lang="mermaid"]';
    const visit = (n) => {
      for (const c of n.children) {
        if (wantClass && c.classList.contains(wantClass)) {
          out.push(c);
        } else if (wantId && c.getAttribute("id") === wantId) {
          out.push(c);
        } else if (wantLang && c.tagName === "PRE" && c.getAttribute("lang") === "mermaid") {
          out.push(c);
        } else if (!wantClass && !wantId && !wantLang && c.tagName === selector.toUpperCase()) {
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
}

/** What the page's one button is called for each thing it can do, and what a press sends. */
async function pressRemedies(issuePage, mb) {
  const refreshFailed = {
    last_refresh: { outcome: "network_error", message: null, reset_at: null, at: null },
  };
  const pages = {
    "no read was answered": null,
    "the issue is not saved": {
      ...SAMPLE_ENVELOPE,
      ...refreshFailed,
      state: "absent",
      reason: "not_cached",
      record_revision: null,
      record: null,
    },
    "the issue is saved, and its refresh failed": { ...SAMPLE_ENVELOPE, ...refreshFailed },
  };
  const turns = async () => {
    for (let i = 0; i < 12; i += 1) {
      await new Promise((resolve) => setImmediate(resolve));
    }
  };
  const pressed = [];
  for (const [when, envelope] of Object.entries(pages)) {
    const sent = [];
    globalThis.fetch = async (route, init) => {
      sent.push(`${init?.method ?? "GET"} ${route.split("?")[0]}`);
      if (envelope === null) {
        throw new TypeError("Failed to fetch");
      }
      return { status: 200, headers: { get: () => null }, json: async () => envelope };
    };
    const container = new MiniNode("div");
    const handle = issuePage.mountIssuePage(container, { number: 42 }, mb);
    await turns();
    const button = container.querySelector(".github-pull-remedy");
    sent.length = 0;
    for (const press of button.listeners.get("click")) {
      press();
    }
    pressed.push({ when, button: button.textContent, sends: sent[0] });
    await turns();
    handle.dispose();
  }
  return pressed;
}

/** What an issue's rail says is linked, before a read has brought that and after one has. */
async function linksOfIssues(issuePage, mb) {
  const said = [];
  for (const enriched of [false, true]) {
    const envelope = structuredClone(SAMPLE_ENVELOPE);
    envelope.record.enriched = enriched;
    envelope.record.issue.linked_prs = [];
    globalThis.fetch = async () => ({
      status: 200,
      headers: { get: () => null },
      json: async () => envelope,
    });
    const container = new MiniNode("div");
    const handle = issuePage.mountIssuePage(container, { number: 42 }, mb);
    await handle.ready;
    const section = container
      .querySelectorAll(".github-rail-section")
      .find((node) => node.textContent.startsWith("Development"));
    said.push({
      page: "issue",
      when: enriched ? "nothing is linked" : "what is linked was not read",
      says: section?.querySelector(".github-rail-note").textContent ?? null,
    });
    handle.dispose();
  }
  return said;
}

/** What a pull request's rail says is linked, which its timeline brings. */
function linksOfPulls(pullPage, rail, envelope, projection) {
  const timelines = {
    "its timeline was not read": null,
    "its timeline could not be read": { ...projection, state: "unavailable", closingIssues: [] },
    "nothing is linked": { ...projection, closingIssues: [] },
  };
  return Object.entries(timelines).map(([when, timeline]) => ({
    page: "pull",
    when,
    says:
      rail
        .describeMetadataRail(pullPage.describePullMetadata(envelope, timeline).rail)
        .sections.find((section) => section.id === "development")?.note ?? null,
  }));
}

async function runDomMountChecks(issuePage, sdkMb) {
  let diagramCreated = 0;
  let diagramDisposed = 0;
  let counterpartCalls = 0;
  let fetchStep = 0;
  const timers = new Map();
  let nextTimer = 1;

  globalThis.HTMLElement = MiniNode;
  globalThis.MouseEvent = class MouseEvent {};
  globalThis.DOMParser = class DOMParser {
    parseFromString() {
      const svg = new MiniNode("svg");
      return { body: { firstElementChild: svg, querySelector: () => svg } };
    }
  };
  globalThis.document = {
    visibilityState: "visible",
    createElement: (tag) => new MiniNode(tag),
    importNode: (node, deep) => (node?.cloneNode ? node.cloneNode(deep) : node),
    addEventListener() {},
    removeEventListener() {},
  };
  globalThis.window = {
    metabrowser: sdkMb,
    location: { pathname: "/issue/42", hash: "", assign() {} },
    history: { state: {}, pushState() {}, replaceState() {} },
    addEventListener() {},
    removeEventListener() {},
    setTimeout(cb, ms) {
      const id = nextTimer++;
      timers.set(id, { cb, ms });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    MetabrowserInertHtml: {
      sanitizeHtml: (html) => html,
      kpressProse: (html) => {
        const wrap = new MiniNode("div");
        if (html.includes("mermaid")) {
          const pre = new MiniNode("pre");
          pre.setAttribute("lang", "mermaid");
          wrap.append(pre);
        } else {
          wrap.textContent = html;
        }
        return wrap;
      },
    },
  };
  Object.defineProperty(globalThis, "navigator", {
    value: { onLine: true },
    configurable: true,
  });

  const rev2Envelope = structuredClone(SAMPLE_ENVELOPE);
  rev2Envelope.record_revision = RECORD_REV_2;
  rev2Envelope.record.issue.body = "Updated body with diagram.";

  globalThis.fetch = async (route, init) => {
    const method = init?.method || "GET";
    if (method === "GET" && route === "/api/plugin/github/issue?number=42") {
      fetchStep += 1;
      if (fetchStep === 1) {
        return {
          status: 200,
          headers: { get: (k) => (k === "etag" ? '"e1"' : null) },
          json: async () => SAMPLE_ENVELOPE,
        };
      }
      if (fetchStep === 2) {
        return {
          status: 304,
          headers: {
            get: (k) =>
              k === "etag"
                ? '"e1"'
                : k === "x-metabrowser-verified"
                  ? "catalog 2026-12-24T12:00:00Z"
                  : null,
          },
          json: async () => null,
        };
      }
      return {
        status: 200,
        headers: { get: (k) => (k === "etag" ? '"e2"' : null) },
        json: async () => rev2Envelope,
      };
    }
    if (method === "POST" && route === "/api/plugin/github/issue-timeline") {
      const body = JSON.parse(init.body);
      return {
        status: 200,
        headers: { get: () => null },
        json: async () => ({
          record_revision: body.record_revision,
          state: "complete",
          events: [{ kind: "comment", id: "501" }],
          comment_meta: {
            "comment:501": {
              last_edited_at: "2026-12-24T11:45:00Z",
              is_minimized: true,
              minimized_reason: "OUTDATED",
            },
          },
        }),
      };
    }
    if (method === "GET" && route.startsWith("/api/plugin/github/issue-markdown?")) {
      return {
        status: 200,
        headers: { get: () => null },
        json: async () => ({ html: "<pre lang='mermaid'>graph TD</pre>", assets: {} }),
      };
    }
    return { status: 202, headers: { get: () => null }, json: async () => ({ started: true }) };
  };

  const mb = {
    errors: {
      withRequestDeadline: (fn) => fn(new AbortController().signal),
      waitForSignal: (p) => p,
    },
    objects: {
      get: (ref) =>
        ref.type === "issue" && ref.id === "42"
          ? { number: 42, title: "Catalog seeded title", state: "open" }
          : undefined,
    },
    plugins: {
      load: async () => ({
        drawDiagrams: () => {
          diagramCreated += 1;
          return {
            dispose() {
              diagramDisposed += 1;
            },
          };
        },
      }),
    },
    ensureAsset: async () => {},
    loadKpressAssets: async () => {},
    loadRepositoryLinks: async () => null,
    mountCounterpart: () => {
      counterpartCalls += 1;
    },
    formatInteger: (n) => String(n),
    formatTimestamp: (s) => `ts:${Math.round(s)}`,
    titleNodes: (t) => [t],
    ageLabel: (s, o = {}) => {
      const el = new MiniNode("time");
      el.className = o.className || "";
      el.textContent = `age:${Math.round(s)}`;
      return el;
    },
    retellAge: () => {},
    actorIdentity: (name) => {
      const el = new MiniNode("span");
      el.className = "actor-identity";
      el.textContent = name;
      return el;
    },
    decorateExternalLink: (a) => a,
    ownDelegate: (el) => el,
    icons: { copy: "<svg></svg>" },
  };

  const container = new MiniNode("div");
  const handle = issuePage.mountIssuePage(container, { number: 42 }, mb);
  assert.equal(typeof handle.refresh, "function", "mountIssuePage must expose refresh()");

  // Check shell layout: `.github-detail-shell` must NOT carry `.page-reading-column`
  // while `.github-detail-main` carries `.page-reading-column` so the 70rem companion rail expands.
  const shellEl = container.querySelector(".github-detail-shell");
  const mainEl = container.querySelector(".github-detail-main");
  assert.ok(shellEl && !shellEl.classList.contains("page-reading-column"));
  assert.ok(mainEl?.classList.contains("page-reading-column"));

  // Before GET completes, cold open painted catalog seeded title + quiet-period hold class.
  const headerEl = container.querySelector(".github-pull-header");
  assert.match(headerEl.textContent, /Catalog seeded title/);
  assert.equal(headerEl.classList.contains("github-pull-cold"), true);
  const titleRowCold = headerEl.querySelector(".github-pull-title-row");
  const counterpartCold = titleRowCold?.querySelector(".view-header-end");
  assert.ok(titleRowCold && counterpartCold, "cold header mounts counterpart inside title row");

  await handle.ready;
  assert.equal(
    headerEl.querySelector(".github-pull-title-row"),
    titleRowCold,
    "loaded header paint must reuse the same .github-pull-title-row node",
  );
  assert.equal(
    titleRowCold.querySelector(".view-header-end"),
    counterpartCold,
    "loaded header paint must keep counterpartCorner mounted without detaching it",
  );
  // Loaded issue header follows the 5-tier priority order:
  // Title -> Who & when + comments (`.github-pull-meta`) -> Unified badges & labels (`.github-pull-labels`).
  const headerClasses = headerEl.children.map((el) => el.className);
  const titleIdx = headerClasses.findIndex((c) => c.split(/\s+/).includes("github-pull-title-row"));
  const metaIdx = headerClasses.findIndex((c) => c.split(/\s+/).includes("github-pull-meta"));
  const labelsIdx = headerClasses.findIndex((c) => c.split(/\s+/).includes("github-pull-labels"));
  assert.ok(
    titleIdx === 0 && metaIdx === 1 && labelsIdx === 2,
    `expected title -> meta -> labels order on issue header, got ${JSON.stringify(headerClasses)}`,
  );
  const labelsRowEl = headerEl.querySelector(".github-pull-labels");
  const issueStateChip = labelsRowEl?.querySelector(".github-issue-badge");
  const headerLabelChip = labelsRowEl?.querySelector(".github-pull-label");
  assert.ok(issueStateChip, "issue state badge must live inside unified .github-pull-labels row");
  assert.ok(
    headerLabelChip && !headerLabelChip.classList.contains("github-pull-label-compact"),
    "issue detail header labels must use standard .github-pull-label (not compact)",
  );
  // Before issue-markdown resolves, every unrendered text slot carries `.chrome-prose` and
  // renders its plain fallback in a `<div>` (not `<pre>`) so it inherits `--prose-sans-font`.
  const initialPlainNodes = container.querySelectorAll(".github-pull-plain");
  assert.ok(initialPlainNodes.length >= 2, "expected plain fallback nodes before markdown renders");
  for (const plainNode of initialPlainNodes) {
    assert.equal(plainNode.tagName, "DIV", "plain fallback must be a <div>, not <pre>");
    assert.ok(
      plainNode.parentElement?.classList.contains("chrome-prose"),
      "plain fallback parent text slot must carry .chrome-prose",
    );
  }
  for (let i = 0; i < 12; i += 1) {
    await new Promise((r) => setImmediate(r));
  }

  // Timeline commentMeta["comment:501"] applied minimized disclosure & edited cue!
  const commentCard = container.querySelector("#issuecomment-501");
  assert.ok(commentCard);
  assert.match(commentCard.textContent, /edited/);
  assert.match(commentCard.textContent, /This comment was hidden as outdated\./);

  // Every issue description and comment text slot carries `.chrome-prose` so it reads in
  // sans even when the serif reading-font setting is active (docs/design-system.md).
  const textSlots = container.querySelectorAll(".github-pull-text");
  assert.ok(textSlots.length >= 2, "expected issue description and comment text slots");
  for (const textSlot of textSlots) {
    assert.ok(
      textSlot.classList.contains("chrome-prose"),
      `issue text slot ${textSlot.dataset.part} must carry .chrome-prose`,
    );
  }

  // Capture body card, rail node, and narrow disclosure before 304 poll.
  const bodyEl = container.querySelector(".github-pull-body");
  const railSlotEl = container.querySelector(".github-rail-slot");
  const railBefore = railSlotEl.firstChild;
  const descBefore = bodyEl.firstChild;
  const narrowBefore = railBefore.querySelector(".github-rail-narrow-disclosure");
  narrowBefore.open = true;
  const diagramsBefore304 = diagramCreated;
  assert.ok(diagramsBefore304 >= 1, "Mermaid diagram should mount");

  // Trigger 304 poll via scheduled timer.
  const pollEntry = [...timers.values()].at(-1);
  timers.clear();
  pollEntry.cb();
  for (let i = 0; i < 10; i += 1) {
    await new Promise((r) => setImmediate(r));
  }

  // 304 must keep body card, rail node, open disclosure, counterpart count, and Mermaid handles!
  assert.equal(bodyEl.firstChild, descBefore, "304 poll must not rebuild body DOM");
  assert.equal(railSlotEl.firstChild, railBefore, "304 poll must not rebuild rail DOM");
  assert.equal(narrowBefore.open, true, "304 poll must preserve narrow disclosure state");
  assert.equal(counterpartCalls, 1, "mountCounterpart must not re-run on unchanged pathname");
  assert.equal(diagramCreated, diagramsBefore304, "304 poll must not remount Mermaid diagrams");
  assert.equal(diagramDisposed, 0);

  // Trigger rev2 poll -> old Mermaid diagrams MUST be disposed before rebuilding!
  const rev2Entry = [...timers.values()].at(-1);
  timers.clear();
  rev2Entry.cb();
  for (let i = 0; i < 12; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
  assert.equal(diagramDisposed, diagramsBefore304, "revision change must dispose prior diagrams");
  assert.equal(
    headerEl.querySelector(".github-pull-title-row"),
    titleRowCold,
    "refresh paint must keep the persistent .github-pull-title-row wrapper",
  );

  // Unmount disposes remaining Mermaid diagrams cleanly.
  const totalCreated = diagramCreated;
  handle.dispose();
  assert.equal(diagramDisposed, totalCreated, "dispose must clean up all Mermaid diagrams");

  // An issue with no GitHub labels still renders `.github-pull-labels` holding its state
  // badge (and issue-type badge when present) so the badges & labels row never collapses.
  {
    const noLabelsEnv = {
      ...SAMPLE_ENVELOPE,
      record: {
        ...SAMPLE_ENVELOPE.record,
        issue: {
          ...SAMPLE_ENVELOPE.record.issue,
          issue_type: { name: "Feature", color: "blue", description: "New capability" },
          labels: [],
        },
      },
    };
    timers.clear();
    globalThis.fetch = async (_route, init) => {
      if ((init?.method ?? "GET") === "GET") {
        return { status: 200, headers: { get: () => null }, json: async () => noLabelsEnv };
      }
      return {
        status: 200,
        headers: { get: () => null },
        json: async () => ({ refresh: "not_due", issue: noLabelsEnv }),
      };
    };
    const noLabelsBox = new MiniNode("div");
    const noLabelsHandle = issuePage.mountIssuePage(noLabelsBox, { number: 42 }, mb);
    await noLabelsHandle.ready;
    const unifiedRow = noLabelsBox
      .querySelector(".github-pull-header")
      ?.querySelector(".github-pull-labels");
    assert.ok(
      unifiedRow,
      "unlabelled issue header keeps .github-pull-labels for state/type badges",
    );
    assert.ok(
      unifiedRow.querySelector(".github-issue-badge"),
      "unified row holds issue state badge",
    );
    const typeBadge = unifiedRow.querySelector(".github-issue-type-badge");
    assert.ok(
      typeBadge && typeBadge.textContent === "Feature",
      "unified row holds issue type badge",
    );
    assert.equal(unifiedRow.querySelector(".github-pull-label"), null, "no label chips when empty");
    noLabelsHandle.dispose();
  }

  // Absent issue + later poll read failure must render "Retry" (GET) with failed styling,
  // never "Fetch issue" (POST); saved issue with prior last_refresh + 429 refusal must show
  // the 429 refusal rather than the older last_refresh text.
  {
    const absentEnv = {
      ...SAMPLE_ENVELOPE,
      state: "absent",
      reason: "not_cached",
      record_revision: null,
      last_refresh: null,
      record: null,
    };
    const absentSent = [];
    let absentReadCount = 0;
    timers.clear();
    globalThis.fetch = async (route, init) => {
      const method = init?.method ?? "GET";
      absentSent.push(`${method} ${route.split("?")[0]}`);
      if (method === "GET") {
        absentReadCount += 1;
        if (absentReadCount === 1) {
          return { status: 200, headers: { get: () => null }, json: async () => absentEnv };
        }
        throw new TypeError("Failed to fetch");
      }
      return {
        status: 200,
        headers: { get: () => null },
        json: async () => ({ refresh: "not_due", issue: absentEnv }),
      };
    };
    const absentBox = new MiniNode("div");
    const absentHandle = issuePage.mountIssuePage(absentBox, { number: 42 }, mb);
    for (let i = 0; i < 12; i += 1) {
      await new Promise((r) => setImmediate(r));
    }
    const nextPoll = [...timers.values()].at(-1);
    timers.clear();
    nextPoll.cb();
    for (let i = 0; i < 12; i += 1) {
      await new Promise((r) => setImmediate(r));
    }
    const statusRow = absentBox.querySelector(".github-pull-status");
    const failureEl = absentBox.querySelector(".github-pull-failure");
    const remedyBtn = absentBox.querySelector(".github-pull-remedy");
    assert.equal(statusRow?.classList.contains("github-pull-status-failed"), true);
    assert.equal(failureEl?.textContent, "Could not load this issue from the server.");
    assert.equal(remedyBtn?.textContent, "Retry");
    absentSent.length = 0;
    for (const click of remedyBtn.listeners.get("click")) {
      click();
    }
    assert.equal(absentSent[0], "GET /api/plugin/github/issue");
    absentHandle.dispose();

    const priorFailEnv = {
      ...SAMPLE_ENVELOPE,
      last_refresh: { outcome: "network_error", message: null, reset_at: null, at: null },
    };
    globalThis.fetch = async (_route, init) => {
      const method = init?.method ?? "GET";
      if (method === "POST") {
        return {
          status: 429,
          headers: { get: () => null },
          json: async () => ({ code: "too_many" }),
        };
      }
      return { status: 200, headers: { get: () => null }, json: async () => priorFailEnv };
    };
    const refusedBox = new MiniNode("div");
    const refusedHandle = issuePage.mountIssuePage(refusedBox, { number: 42 }, mb);
    await refusedHandle.ready;
    refusedHandle.refresh();
    for (let i = 0; i < 12; i += 1) {
      await new Promise((r) => setImmediate(r));
    }
    const refusedStatus = refusedBox.querySelector(".github-pull-status");
    const refusedFailure = refusedBox.querySelector(".github-pull-failure");
    const refusedBtn = refusedBox.querySelector(".github-pull-remedy");
    assert.equal(refusedStatus?.classList.contains("github-pull-status-failed"), true);
    assert.equal(
      refusedFailure?.textContent,
      "The refresh could not start while other pull requests are being fetched.",
    );
    assert.equal(refusedBtn?.textContent, "Retry");
    refusedHandle.dispose();
  }

  return {
    shellWideForRail: !shellEl.classList.contains("page-reading-column"),
    mainHasReadingColumn: mainEl.classList.contains("page-reading-column"),
    preservedDomOn304: true,
    diagramsBalanced: diagramCreated === diagramDisposed && diagramCreated > 0,
    remedies: await pressRemedies(issuePage, mb),
    links: await linksOfIssues(issuePage, mb),
  };
}

async function main() {
  const sdkMb = createSdkSandbox().metabrowser;
  globalThis.window = { metabrowser: sdkMb };
  const issuePage = await import(pathToFileURL(path.join(githubDir, "issue-page.js")).href);
  const pullPage = await import(pathToFileURL(path.join(githubDir, "pull-page.js")).href);
  const rail = await import(pathToFileURL(path.join(githubDir, "metadata-rail.js")).href);
  const conv = await import(pathToFileURL(path.join(githubDir, "conversation-view.js")).href);
  const panelMod = await import(pathToFileURL(path.join(githubDir, "issues-panel.js")).href);
  const asks = await import(pathToFileURL(path.join(githubDir, "automatic-asks.js")).href);

  // 1. Pure describeIssue states: absent, schema_mismatch, PR redirect (valid & malicious),
  //    rate-limit reset_at hold, not_found_or_private failure, cross-repo linkedPrs href.
  const absentModel = issuePage.describeIssue(
    {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      number: 42,
      has_issues_enabled: true,
      fetched_at: null,
      verified_at: null,
      verified_by: null,
      record_revision: null,
      refreshing: false,
      last_refresh: null,
      record: null,
    },
    { number: 42, nowMs: NOW_MS },
  );
  assert.equal(absentModel.canRefresh, true);
  assert.equal(absentModel.message, "This issue has not been fetched yet.");

  const schemaMismatchModel = issuePage.describeIssue(
    {
      state: "absent",
      reason: "schema_mismatch",
      source: "https://github.com/octo/demo",
      number: 42,
      has_issues_enabled: true,
      fetched_at: null,
      verified_at: null,
      verified_by: null,
      record_revision: null,
      refreshing: false,
      last_refresh: { outcome: "not_found_or_private", at: "2026-12-24T11:55:00Z" },
      record: null,
    },
    { number: 42, nowMs: NOW_MS },
  );
  assert.match(schemaMismatchModel.message ?? "", /older format/);
  assert.match(schemaMismatchModel.failure ?? "", /could not find this issue/i);

  const redirectModel = issuePage.describeIssue(
    {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      number: 7,
      has_issues_enabled: true,
      is_pull_request: true,
      redirect_to: "/pull/7",
      fetched_at: null,
      verified_at: null,
      verified_by: null,
      record_revision: null,
      refreshing: false,
      last_refresh: null,
      record: null,
    },
    { number: 7, nowMs: NOW_MS },
  );
  assert.equal(redirectModel.isPullRequest, true);
  assert.equal(redirectModel.redirectTo, "/pull/7");

  const unsafeRedirectModel = issuePage.describeIssue(
    {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      number: 7,
      has_issues_enabled: true,
      is_pull_request: true,
      redirect_to: "javascript:alert(1)",
      fetched_at: null,
      verified_at: null,
      verified_by: null,
      record_revision: null,
      refreshing: false,
      last_refresh: null,
      record: null,
    },
    { number: 7, nowMs: NOW_MS },
  );
  assert.equal(unsafeRedirectModel.redirectTo, null);

  const limited = {
    ...SAMPLE_ENVELOPE,
    last_refresh: {
      outcome: "rate_limited",
      at: "2026-12-24T11:55:00Z",
      reset_at: "2026-12-24T12:15:00Z",
    },
  };
  assert.equal(asks.rateLimitLifts(limited), Date.parse("2026-12-24T12:15:00Z"));
  // While the limit holds, GitHub is not asked again, and to read again would mend no ask.
  const refused = issuePage.describeIssue(limited, {
    number: 42,
    nowMs: Date.parse("2026-12-24T12:00:00Z"),
    error: "The refresh could not be started.",
    errorFromRefresh: true,
  });
  assert.equal(refused.remedy, null);
  // The latest request error takes precedence over an older `last_refresh` failure, and a
  // read failure always offers to read again (`"read"`) rather than asking GitHub.
  const absentReadFailed = issuePage.describeIssue(
    {
      ...SAMPLE_ENVELOPE,
      state: "absent",
      reason: "not_cached",
      record_revision: null,
      last_refresh: null,
      record: null,
    },
    { number: 42, nowMs: NOW_MS, error: "Could not load this issue from the server." },
  );
  assert.equal(absentReadFailed.failure, "Could not load this issue from the server.");
  assert.equal(absentReadFailed.remedy, "read");

  const failedTwice = issuePage.describeIssue(
    { ...SAMPLE_ENVELOPE, last_refresh: { outcome: "network_error" } },
    { number: 42, nowMs: NOW_MS, error: "This issue could not be loaded." },
  );
  assert.equal(failedTwice.failure, "This issue could not be loaded.");
  assert.equal(failedTwice.remedy, "read");

  const refusedOverPrior = issuePage.describeIssue(
    { ...SAMPLE_ENVELOPE, last_refresh: { outcome: "network_error" } },
    {
      number: 42,
      nowMs: NOW_MS,
      error: "The refresh could not start while other pull requests are being fetched.",
      errorFromRefresh: true,
    },
  );
  assert.equal(
    refusedOverPrior.failure,
    "The refresh could not start while other pull requests are being fetched.",
  );
  assert.equal(refusedOverPrior.remedy, "refresh");

  const currentModel = issuePage.describeIssue(SAMPLE_ENVELOPE, { number: 42, nowMs: NOW_MS });
  assert.equal(currentModel.issue?.displayState, "completed");
  assert.equal(currentModel.issue?.labels[0].color, "d73a4a");
  assert.equal(currentModel.issue?.subIssuesSummary?.completed, 1);
  assert.equal(
    currentModel.issue?.linkedPrs[1].href,
    "https://github.com/other/repo/pull/120",
    "cross-repo linked_prs must read item.href",
  );
  assert.equal(currentModel.comments.length, 1);
  assert.equal(
    issuePage.issuePartText(SAMPLE_ENVELOPE.record, "body"),
    "Track issue detail page parity.",
  );
  assert.equal(
    issuePage.issuePartText(SAMPLE_ENVELOPE.record, "issue_comment/501"),
    "Looks great!",
  );

  // 2. Auto-fetch on absent (not_cached): triggers POST issue-refresh with NO boolean `held`,
  //    zero dead-screen message during fetch, and stale auto-refresh sends 64-hex `held`.
  const absentRefreshBodies = [];
  const absentRenders = [];
  let absentPoll = 0;
  const absentCtrl = issuePage.createIssueController(
    {
      async request(method, route, options) {
        if (method === "GET" && route === "/api/plugin/github/issue?number=55") {
          absentPoll += 1;
          if (absentPoll === 1) {
            return {
              status: 200,
              etag: '"a1"',
              body: {
                state: "absent",
                reason: "not_cached",
                source: "https://github.com/octo/demo",
                number: 55,
                has_issues_enabled: true,
                fetched_at: null,
                verified_at: null,
                verified_by: null,
                record_revision: null,
                refreshing: false,
                last_refresh: null,
                record: null,
              },
            };
          }
          return { status: 200, etag: '"a2"', body: { ...SAMPLE_ENVELOPE, number: 55 } };
        }
        if (method === "POST" && route === "/api/plugin/github/issue-refresh") {
          absentRefreshBodies.push(options?.body ?? null);
          return {
            status: 202,
            etag: null,
            body: {
              refresh: "started",
              issue: {
                state: "pending",
                reason: null,
                source: "https://github.com/octo/demo",
                number: 55,
                has_issues_enabled: true,
                fetched_at: null,
                verified_at: null,
                verified_by: null,
                record_revision: null,
                refreshing: true,
                last_refresh: null,
                record: null,
              },
            },
          };
        }
        return { status: 404, etag: null, body: null };
      },
      schedule: () => 1,
      cancel: () => {},
      now: () => NOW_MS,
      isVisible: () => true,
      render(m) {
        absentRenders.push({ status: m.status, refreshing: m.refreshing, message: m.message });
      },
      renderMarkdown() {},
    },
    { number: 55 },
  );
  absentCtrl.start();
  await new Promise((r) => setTimeout(r, 10));
  absentCtrl.dispose();
  assert.deepEqual(absentRefreshBodies, [{ number: 55, retry: true }]);
  assert.ok(
    absentRenders.every((r) => r.message !== "This issue has not been fetched yet."),
    "normal absent open must never flash the dead not-fetched screen",
  );

  // Stale auto-refresh sends exact 64-hex record_revision as `held` (never boolean).
  const staleRefreshBodies = [];
  let staleTimer = null;
  const staleCtrl = issuePage.createIssueController(
    {
      async request(method, route, options) {
        if (method === "GET") {
          return {
            status: 200,
            etag: '"s1"',
            body: { ...SAMPLE_ENVELOPE, state: "stale" },
          };
        }
        if (method === "POST" && route === "/api/plugin/github/issue-refresh") {
          staleRefreshBodies.push(options?.body ?? null);
          return { status: 200, etag: null, body: { refresh: "not_due", issue: SAMPLE_ENVELOPE } };
        }
        return { status: 404, etag: null, body: null };
      },
      schedule(cb, ms) {
        if (ms === 500) {
          staleTimer = cb;
        }
        return 1;
      },
      cancel() {},
      now: () => NOW_MS,
      isVisible: () => true,
      render() {},
      renderMarkdown() {},
    },
    { number: 42 },
  );
  staleCtrl.start();
  await new Promise((r) => setTimeout(r, 10));
  assert.ok(staleTimer, "stale issue schedules held refresh");
  staleTimer();
  await new Promise((r) => setTimeout(r, 10));
  staleCtrl.dispose();
  assert.deepEqual(staleRefreshBodies, [{ number: 42, retry: false, held: RECORD_REV }]);

  // 3. Controller flow: GET issue -> POST timeline -> GET markdown -> 304 poll (valid
  //    x-metabrowser-verified header) -> manual refresh POST issue-refresh (no `held`).
  const requests = [];
  const renderedParts = [];
  const timelines = [];
  let scheduled = [];
  let nextHandle = 1;
  let pollCount = 0;

  const controller = issuePage.createIssueController(
    {
      async request(method, route, options) {
        requests.push({ method, route, etag: options?.etag ?? null, body: options?.body ?? null });
        if (method === "GET" && route === "/api/plugin/github/issue?number=42") {
          pollCount += 1;
          if (pollCount === 1) {
            return { status: 200, etag: '"e1"', body: SAMPLE_ENVELOPE };
          }
          return {
            status: 304,
            etag: '"e1"',
            verified: "catalog 2026-12-24T12:00:00Z",
            body: null,
          };
        }
        if (method === "POST" && route === "/api/plugin/github/issue-timeline") {
          return {
            status: 200,
            etag: null,
            body: {
              record_revision: RECORD_REV,
              state: "complete",
              events: [
                { kind: "labeled", actor: "alice", label: { name: "bug", color: "d73a4a" } },
                { kind: "comment", id: "501" },
                { kind: "closed", actor: "alice", state_reason: "completed" },
              ],
            },
          };
        }
        if (method === "GET" && route.startsWith("/api/plugin/github/issue-markdown?")) {
          const part = new URL(`http://local${route}`).searchParams.get("part");
          return {
            status: 200,
            etag: null,
            body: { html: `<p>rendered:${part}</p>`, assets: [] },
          };
        }
        if (method === "POST" && route === "/api/plugin/github/issue-refresh") {
          return { status: 202, etag: null, body: { started: true } };
        }
        return { status: 404, etag: null, body: null };
      },
      schedule(cb, delayMs) {
        const id = nextHandle++;
        scheduled.push({ id, delayMs, cb });
        return id;
      },
      cancel(id) {
        scheduled = scheduled.filter((item) => item.id !== id);
      },
      now: () => NOW_MS,
      isVisible: () => true,
      render() {},
      renderMarkdown(part, rendered) {
        renderedParts.push({ part, html: rendered.html });
      },
      renderTimeline(proj) {
        timelines.push(proj);
      },
    },
    { number: 42 },
  );

  controller.start();
  await new Promise((r) => setTimeout(r, 10));
  controller.requestMarkdown("body");
  controller.requestMarkdown("issue_comment/501");
  await new Promise((r) => setTimeout(r, 10));
  await controller.poll();
  const after304Freshness = controller.snapshot().freshness;
  assert.equal(after304Freshness, "Updated just now");
  controller.refresh();
  await new Promise((r) => setTimeout(r, 10));
  controller.dispose();

  const manualRefreshReq = requests.find(
    (r) => r.method === "POST" && r.route === "/api/plugin/github/issue-refresh",
  );
  assert.deepEqual(manualRefreshReq?.body, { number: 42, retry: true });
  assert.equal(renderedParts.length, 2);
  assert.equal(timelines.length, 1);
  assert.equal(timelines[0].events.length, 3);

  // 4. Speculative visible-first issues-prefetch in createIssuesController.
  const prefetchPayloads = [];
  const listCtrl = panelMod.createIssuesController({
    request: async (method, route, options) => {
      if (method === "POST" && route === "/api/plugin/github/issues-prefetch") {
        prefetchPayloads.push(options?.body ?? null);
        return { status: 202, etag: null, body: { prefetch: "started" } };
      }
      return {
        status: 200,
        etag: '"l1"',
        body: {
          state: "current",
          reason: null,
          source: "https://github.com/octo/demo",
          has_issues_enabled: true,
          refreshing: false,
          generation: "1:1",
          rows: [],
        },
      };
    },
    schedule: (fn) => {
      fn();
      return 1;
    },
    cancel: () => {},
    now: () => Date.now(),
  });
  listCtrl.start({ shown: true });
  await new Promise((r) => setTimeout(r, 10));
  listCtrl.prefetchVisible([42, 41, 42, 0, -1], { immediate: true });
  listCtrl.prefetchVisible([42, 41], { immediate: true });
  listCtrl.dispose();
  assert.deepEqual(prefetchPayloads, [{ records: [42, 41], changed: true }]);

  // 5. Pull-request metadata rail + unified timeline enrichment (wire-accurate keys)
  const prProjection = conv.parseUnifiedTimelineProjection(
    {
      record_revision: RECORD_REV,
      state: "complete",
      events: [{ kind: "labeled", id: "L1", actor: "alice", label: { name: "parity" } }],
      closing_issues: [
        {
          number: 42,
          title: "Add full GitHub Issues browsing",
          state: "closed",
          state_reason: "completed",
        },
      ],
      review_threads: [
        {
          root_comment_id: "900",
          is_resolved: true,
          is_outdated: false,
          resolved_by: "alice",
        },
      ],
      comment_meta: {
        "comment:201": { last_edited_at: "2026-12-24T11:40:00Z", is_minimized: false },
        "review:10": {
          last_edited_at: "2026-12-24T11:42:00Z",
          is_minimized: true,
          minimized_reason: "RESOLVED",
        },
      },
      description_edited_at: "2026-12-24T11:10:00Z",
    },
    RECORD_REV,
  );
  const prEnvelope = {
    repository_labels: SAMPLE_ENVELOPE.repository_labels,
    record: {
      pull: {
        author: "alice",
        author_association: "owner",
        author_is_bot: false,
        labels: [{ name: "parity" }],
        assignees: [{ login: "alice" }],
        requested_reviewers: [{ login: "carol" }],
        requested_teams: [{ slug: "core", name: "Core Team" }],
        milestone: { title: "v1.0", open_issues: 1, closed_issues: 4 },
        reactions: [{ content: "+1", count: 3 }],
        participants: [{ login: "alice" }, { login: "bob" }],
        locked: false,
        active_lock_reason: null,
      },
      reviews: [{ id: 10, author: "bob", state: "APPROVED" }],
      issue_comments: [
        {
          id: 201,
          author: "bob",
          author_association: "member",
          reactions: [{ content: "rocket", count: 1 }],
        },
      ],
      review_comments: [{ id: 900, author: "bob" }],
    },
  };
  const prMeta = pullPage.describePullMetadata(prEnvelope, prProjection);
  assert.ok(prMeta);
  assert.equal(prMeta.cardMeta.get("review/10")?.isMinimized, true);
  assert.equal(prMeta.cardMeta.get("review/10")?.minimizedReason, "RESOLVED");
  const prRailSummary = rail.describeMetadataRail(prMeta.rail);

  // 6. DOM mount checks: rail container width, cold catalog seed, 304 memoization, diagram disposal.
  conv.sharedRenderedTextCache.clear();
  const { links, ...domMount } = await runDomMountChecks(issuePage, sdkMb);

  process.stdout.write(
    `${JSON.stringify(
      {
        absentCanRefresh: absentModel.canRefresh,
        absentAutoRefreshBodies: absentRefreshBodies,
        staleAutoRefreshBodies: staleRefreshBodies,
        redirectTo: redirectModel.redirectTo,
        after304Freshness,
        issueDisplayState: currentModel.issue?.displayState,
        issueLabelColor: currentModel.issue?.labels[0].color,
        crossRepoLinkedPrHref: currentModel.issue?.linkedPrs[1].href ?? null,
        issueCommentCount: currentModel.comments.length,
        renderedParts,
        timelineKinds: timelines[0].events.map((e) => e.kind),
        requestLog: requests.map((r) => `${r.method} ${r.route}`),
        prefetchPayloads,
        prRailSections: prRailSummary.sections.map((s) => `${s.id}:${s.count}`),
        links: [...links, ...linksOfPulls(pullPage, rail, prEnvelope, prProjection)],
        prDescriptionEditedAt: prMeta.description.editedAt,
        prComment201EditedAt: prMeta.cardMeta.get("comment/201")?.editedAt ?? null,
        prReview10Minimized: prMeta.cardMeta.get("review/10")?.isMinimized ?? false,
        domMount,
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
