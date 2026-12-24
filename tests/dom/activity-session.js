// Browserless session: `Activity` (`Y`) folder view (`activity-view.js`), pure
// activity model (`activity-model.js`), Overview `Recent Activity` upgrade & clickable
// sparkline (`repo-pulse-panel.js`), `Contributors` -> `Activity` handoff
// (`contributors-view.js`), `.view-header` latest release chip (`view-header.js`),
// shared `mb.objects` projections (`"updates"`, `"github-activity"`), `object-list.js`
// (`mb.objects.mountList`), `preferredView`, and `mountCounterpart(..., { view: "activity" })`
// on the exact production sources.
//
// `node tests/dom/activity-session.js` prints one JSON record;
// `tests/test_activity_session.py` holds it to invariants and
// `tests/golden/cli-ui-activity.tryscript.md` pins the transcript.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const repoRoot = path.resolve(__dirname, "../..");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

const modelFile = path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/activity-model.js");
const viewFile = path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/activity-view.js");
const timelineFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/pulse-timeline-chart.js",
);
const pulsePanelFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js",
);
const contributorsViewFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/contributors-view.js",
);
const objectListFile = path.join(repoRoot, "src/metabrowser/static/object-list.js");
const viewHeaderFile = path.join(repoRoot, "src/metabrowser/static/view-header.js");
const filterControlsFile = path.join(repoRoot, "src/metabrowser/static/filter-controls.js");

const NOW_MS = Date.parse("2026-12-20T18:00:00Z");

function createMiniDocument() {
  const docListeners = new Map();
  const doc = {
    nodeType: 9,
    parentNode: null,
    body: null,
    head: null,
    activeElement: null,
    documentElement: {
      clientWidth: 1200,
      clientHeight: 900,
      getAttribute: () => null,
    },
    createTextNode(text) {
      return {
        nodeType: 3,
        data: String(text),
        parentNode: null,
        get parentElement() {
          return this.parentNode && this.parentNode.nodeType === 1 ? this.parentNode : null;
        },
        get textContent() {
          return this.data;
        },
        set textContent(v) {
          this.data = String(v);
        },
        remove() {
          if (this.parentNode) {
            this.parentNode.removeChild(this);
          }
        },
      };
    },
    createDocumentFragment() {
      const frag = {
        nodeType: 11,
        childNodes: [],
        append(...items) {
          for (const item of items) {
            if (item === null || item === undefined) {
              continue;
            }
            const child = typeof item === "string" ? doc.createTextNode(item) : item;
            frag.childNodes.push(child);
          }
        },
      };
      return frag;
    },
    createElement(tag) {
      const attrs = new Map();
      const classes = new Set();
      const listeners = new Map();
      const styleProps = new Map();
      const dataset = {};
      const node = {
        nodeType: 1,
        tagName: String(tag).toUpperCase(),
        ownerDocument: doc,
        parentNode: null,
        childNodes: [],
        hidden: false,
        disabled: false,
        checked: false,
        value: "",
        type: "",
        placeholder: "",
        rel: "",
        href: "",
        tabIndex: -1,
        scrollTop: 0,
        clientHeight: 600,
        scrollHeight: 600,
        offsetWidth: 200,
        offsetHeight: 120,
        scrollIntoViewCalls: 0,
        isConnected: true,
        dataset,
        _innerHTML: "",
        _textContent: "",
        get id() {
          return attrs.get("id") ?? "";
        },
        set id(val) {
          attrs.set("id", String(val));
        },
        get className() {
          return [...classes].join(" ");
        },
        set className(val) {
          classes.clear();
          for (const c of String(val).split(/\s+/).filter(Boolean)) {
            classes.add(c);
          }
        },
        classList: {
          add(...names) {
            for (const n of names) {
              if (n) {
                classes.add(n);
              }
            }
          },
          remove(...names) {
            for (const n of names) {
              classes.delete(n);
            }
          },
          toggle(n, force) {
            if (force === undefined ? !classes.has(n) : Boolean(force)) {
              classes.add(n);
            } else {
              classes.delete(n);
            }
          },
          contains(n) {
            return classes.has(n);
          },
        },
        style: {
          setProperty(name, value) {
            styleProps.set(name, String(value));
          },
          getPropertyValue(name) {
            return styleProps.get(name) ?? "";
          },
        },
        setAttribute(name, value) {
          const str = String(value);
          attrs.set(name, str);
          if (name === "class") {
            node.className = str;
          } else if (name === "href") {
            node.href = str;
          } else if (name === "tabindex") {
            node.tabIndex = Number.parseInt(str, 10);
          } else if (name.startsWith("data-")) {
            const prop = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
            dataset[prop] = str;
          }
        },
        getAttribute(name) {
          if (name === "class") {
            return node.className;
          }
          return attrs.has(name) ? attrs.get(name) : null;
        },
        hasAttribute(name) {
          return attrs.has(name);
        },
        removeAttribute(name) {
          attrs.delete(name);
          if (name.startsWith("data-")) {
            const prop = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
            delete dataset[prop];
          }
        },
        addEventListener(type, fn) {
          if (!listeners.has(type)) {
            listeners.set(type, new Set());
          }
          listeners.get(type).add(fn);
        },
        removeEventListener(type, fn) {
          listeners.get(type)?.delete(fn);
        },
        dispatchEvent(event) {
          const ev = event ?? { type: "click" };
          ev.target = ev.target ?? node;
          ev.defaultPrevented = false;
          ev.cancelBubble = false;
          ev.preventDefault = () => {
            ev.defaultPrevented = true;
          };
          ev.stopPropagation = () => {
            ev.cancelBubble = true;
          };
          let cur = node;
          while (cur) {
            ev.currentTarget = cur;
            const curListeners = cur._getListeners ? cur._getListeners(ev.type) : [];
            for (const fn of [...curListeners]) {
              fn(ev);
            }
            if (ev.cancelBubble || !ev.bubbles) {
              break;
            }
            cur = cur.parentNode;
          }
          if (!ev.cancelBubble && ev.bubbles) {
            ev.currentTarget = doc;
            for (const fn of [...(docListeners.get(ev.type) ?? [])]) {
              fn(ev);
            }
          }
          return !ev.defaultPrevented;
        },
        _getListeners(type) {
          return listeners.get(type) ?? [];
        },
        click() {
          node.dispatchEvent({
            type: "click",
            bubbles: true,
            button: 0,
            metaKey: false,
            ctrlKey: false,
            shiftKey: false,
            altKey: false,
          });
        },
        focus() {
          doc.activeElement = node;
        },
        scrollIntoView() {
          node.scrollIntoViewCalls += 1;
        },
        getBoundingClientRect() {
          return { top: 0, left: 0, bottom: 32, right: 400, width: 400, height: 32 };
        },
        get children() {
          return node.childNodes.filter((c) => c && c.nodeType === 1);
        },
        get firstChild() {
          return node.childNodes[0] ?? null;
        },
        get lastChild() {
          return node.childNodes[node.childNodes.length - 1] ?? null;
        },
        get nextSibling() {
          if (!node.parentNode) {
            return null;
          }
          const idx = node.parentNode.childNodes.indexOf(node);
          return idx >= 0 ? (node.parentNode.childNodes[idx + 1] ?? null) : null;
        },
        get previousSibling() {
          if (!node.parentNode) {
            return null;
          }
          const idx = node.parentNode.childNodes.indexOf(node);
          return idx > 0 ? (node.parentNode.childNodes[idx - 1] ?? null) : null;
        },
        get parentElement() {
          return node.parentNode && node.parentNode.nodeType === 1 ? node.parentNode : null;
        },
        get firstElementChild() {
          return node.children[0] ?? null;
        },
        get lastElementChild() {
          const els = node.children;
          return els.length > 0 ? els[els.length - 1] : null;
        },
        get textContent() {
          if (node.childNodes.length === 0) {
            return node._textContent;
          }
          return node.childNodes.map((c) => (c.nodeType === 3 ? c.data : c.textContent)).join("");
        },
        set textContent(val) {
          node.childNodes = [];
          node._innerHTML = "";
          node._textContent = String(val);
        },
        get innerHTML() {
          return node._innerHTML;
        },
        set innerHTML(val) {
          node.childNodes = [];
          node._textContent = "";
          node._innerHTML = String(val);
          // Parse simple `<button ...>label</button>` inside chip-groups so filterControls clicks work.
          if (node._innerHTML.includes("data-chip-key")) {
            const groupRe = /<span([^>]*)>([\s\S]*?)<\/span>/g;
            const attrRe = /([a-zA-Z0-9_-]+)="([^"]*)"/g;
            const btnRe = /<button([^>]*)>([^<]*)<\/button>/g;
            for (const gm of node._innerHTML.matchAll(groupRe)) {
              const span = doc.createElement("span");
              for (const am of gm[1].matchAll(attrRe)) {
                span.setAttribute(am[1], am[2]);
              }
              for (const bm of gm[2].matchAll(btnRe)) {
                const btn = doc.createElement("button");
                for (const am of bm[1].matchAll(attrRe)) {
                  btn.setAttribute(am[1], am[2]);
                }
                btn.textContent = bm[2];
                span.appendChild(btn);
              }
              node.appendChild(span);
            }
          } else if (node._innerHTML.includes("view-header-standing-link")) {
            const attrRe = /([a-zA-Z0-9_-]+)="([^"]*)"/g;
            const linkRe = /<a([^>]*)>([^<]*)<\/a>/g;
            for (const lm of node._innerHTML.matchAll(linkRe)) {
              const link = doc.createElement("a");
              for (const am of lm[1].matchAll(attrRe)) {
                link.setAttribute(am[1], am[2]);
              }
              link.appendChild(doc.createTextNode(lm[2]));
              node.appendChild(link);
            }
          }
        },
        appendChild(child) {
          if (child.nodeType === 11) {
            for (const sub of [...child.childNodes]) {
              node.appendChild(sub);
            }
            child.childNodes = [];
            return child;
          }
          if (child.parentNode) {
            child.parentNode.removeChild(child);
          }
          child.parentNode = node;
          node.childNodes.push(child);
          return child;
        },
        insertBefore(child, ref) {
          if (child.parentNode) {
            child.parentNode.removeChild(child);
          }
          child.parentNode = node;
          if (!ref) {
            node.childNodes.push(child);
            return child;
          }
          const idx = node.childNodes.indexOf(ref);
          if (idx >= 0) {
            node.childNodes.splice(idx, 0, child);
          } else {
            node.childNodes.push(child);
          }
          return child;
        },
        removeChild(child) {
          const idx = node.childNodes.indexOf(child);
          if (idx >= 0) {
            node.childNodes.splice(idx, 1);
            child.parentNode = null;
          }
          return child;
        },
        append(...items) {
          for (const item of items) {
            if (item === null || item === undefined) {
              continue;
            }
            const child = typeof item === "string" ? doc.createTextNode(item) : item;
            node.appendChild(child);
          }
        },
        replaceChildren(...items) {
          for (const c of [...node.childNodes]) {
            c.parentNode = null;
          }
          node.childNodes = [];
          node._innerHTML = "";
          node._textContent = "";
          node.append(...items);
        },
        remove() {
          if (node.parentNode) {
            node.parentNode.removeChild(node);
          }
        },
        contains(other) {
          let cur = other;
          while (cur) {
            if (cur === node) {
              return true;
            }
            cur = cur.parentNode;
          }
          return false;
        },
        matches(selector) {
          return matchesSimpleSelector(node, selector);
        },
        closest(selector) {
          let cur = node;
          while (cur && cur.nodeType === 1) {
            if (matchesSimpleSelector(cur, selector)) {
              return cur;
            }
            cur = cur.parentElement;
          }
          return null;
        },
        querySelector(selector) {
          return node.querySelectorAll(selector)[0] ?? null;
        },
        querySelectorAll(selector) {
          const results = [];
          const visit = (parent) => {
            for (const child of parent.childNodes) {
              if (child.nodeType !== 1) {
                continue;
              }
              if (matchesSimpleSelector(child, selector)) {
                results.push(child);
              }
              visit(child);
            }
          };
          visit(node);
          return results;
        },
      };
      return node;
    },
    getElementById(id) {
      return doc.querySelector(`[id="${id}"]`);
    },
    querySelector(selector) {
      return doc.body?.querySelector(selector) ?? doc.head?.querySelector(selector) ?? null;
    },
    querySelectorAll(selector) {
      return [
        ...(doc.head?.querySelectorAll(selector) ?? []),
        ...(doc.body?.querySelectorAll(selector) ?? []),
      ];
    },
    addEventListener(type, fn) {
      if (!docListeners.has(type)) {
        docListeners.set(type, new Set());
      }
      docListeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      docListeners.get(type)?.delete(fn);
    },
  };
  doc.head = doc.createElement("head");
  doc.head.parentNode = doc;
  doc.body = doc.createElement("body");
  doc.body.parentNode = doc;
  return doc;
}

function matchesSimpleSelector(node, selector) {
  if (node?.nodeType !== 1) {
    return false;
  }
  const parts = selector
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  for (const part of parts) {
    const chain = part.split(/\s+/).filter(Boolean);
    if (chain.length > 1) {
      if (!matchesCompound(node, chain[chain.length - 1])) {
        continue;
      }
      let idx = chain.length - 2;
      let ancestor = node.parentElement;
      while (idx >= 0 && ancestor) {
        if (matchesCompound(ancestor, chain[idx])) {
          idx -= 1;
        }
        ancestor = ancestor.parentElement;
      }
      if (idx < 0) {
        return true;
      }
    } else if (matchesCompound(node, part)) {
      return true;
    }
  }
  return false;
}

function matchesCompound(node, compound) {
  let rest = compound;
  const attrRe = /\[([^\]=]+)(?:="([^"]*)")?\]/g;
  for (const m of rest.matchAll(attrRe)) {
    const [, name, expected] = m;
    if (!node.hasAttribute(name)) {
      return false;
    }
    if (expected !== undefined && node.getAttribute(name) !== expected) {
      return false;
    }
  }
  rest = rest.replace(attrRe, "");
  const idMatch = /#([a-zA-Z0-9_-]+)/.exec(rest);
  if (idMatch) {
    if (node.getAttribute("id") !== idMatch[1]) {
      return false;
    }
    rest = rest.replace(idMatch[0], "");
  }
  const tagMatch = /^[a-zA-Z][a-zA-Z0-9-]*/.exec(rest);
  if (tagMatch) {
    if (node.tagName !== tagMatch[0].toUpperCase()) {
      return false;
    }
    rest = rest.slice(tagMatch[0].length);
  }
  for (const m of rest.matchAll(/\.([a-zA-Z0-9_-]+)/g)) {
    if (!node.classList.contains(m[1])) {
      return false;
    }
  }
  return true;
}

function makeResponse(status, body, headers = {}) {
  const lower = Object.fromEntries(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), v]));
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get(name) {
        return lower[String(name).toLowerCase()] ?? null;
      },
    },
    async json() {
      return body;
    },
  };
}

const turn = () => new Promise((resolve) => setTimeout(resolve, 0));

const COMMIT_1 = "1111111111111111111111111111111111111111";
const COMMIT_2 = "2222222222222222222222222222222222222222";
const COMMIT_3 = "3333333333333333333333333333333333333333";

function samplePulse(overrides = {}) {
  return {
    is_repo: true,
    generation: "pulse-gen-1",
    scope: "default",
    window: "30d",
    default_branch: "main",
    served_ref: "main",
    shallow: false,
    progress: { state: "ready", commits_scanned: 42, truncated: false },
    totals: {
      commits_default: 42,
      commits_all: 48,
      commits_window: 14,
      non_merge_window: 11,
      branches: 4,
      tags: 3,
      contributors_total: 8,
      contributors_window: 3,
    },
    churn: {
      state: "ready",
      files: 19,
      additions: 480,
      deletions: 120,
      exact: true,
    },
    latest_commit: {
      type: "commit",
      id: COMMIT_1,
      href: `/commit/${COMMIT_1}`,
      title: "feat(activity): add feed pagination",
      updated_at: "2026-12-20T16:30:00Z",
      actor: {
        name: "Alice Octocat",
        login: "OctoAlice",
        avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
      },
    },
    cadence: {
      unit: "day",
      buckets: [
        { start: "2026-12-18T00:00:00Z", end: "2026-12-19T00:00:00Z", commits: 4, authors: 2 },
        { start: "2026-12-19T00:00:00Z", end: "2026-12-20T00:00:00Z", commits: 0, authors: 0 },
        { start: "2026-12-20T00:00:00Z", end: "2026-12-21T00:00:00Z", commits: 10, authors: 3 },
      ],
    },
    by_weekday: [3, 4, 2, 1, 3, 1, 0],
    active_branches: [
      {
        name: "main",
        oid: COMMIT_1,
        updated_at: "2026-12-20T16:30:00Z",
        is_default: true,
      },
      {
        name: "feat/activity",
        oid: COMMIT_2,
        updated_at: "2026-12-20T14:00:00Z",
        is_default: false,
      },
    ],
    top_contributors: [
      {
        type: "contributor",
        id: "git:aaaaaaaaaaaa",
        href: "/view/#contributor=git%3Aaaaaaaaaaaaa",
        title: "Alice Octocat",
        updated_at: "2026-12-20T16:30:00Z",
        actor: {
          name: "Alice Octocat",
          login: "OctoAlice",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
        commits: 10,
        share: 0.71,
        last_commit_at: "2026-12-20T16:30:00Z",
      },
    ],
    ...overrides,
  };
}

function sampleGhActivity(overrides = {}) {
  return {
    state: "current",
    reason: null,
    freshness: "current",
    source: "https://github.com/octo/demo",
    reader: "OctoAlice",
    window: "30d",
    fetched_at: "2026-12-20T17:00:00Z",
    fresh_for_s: 300,
    revision: "gh-act-rev-1",
    refreshing: false,
    last_refresh: { outcome: "succeeded", at: "2026-12-20T15:55:00Z" },
    covers_since: {
      activity: "2026-11-20T00:00:00Z",
      events: "2026-12-01T00:00:00Z",
    },
    activity_items: [],
    event_items: [],
    releases: [
      {
        type: "release",
        id: "RE_v2",
        href: "https://github.com/octo/demo/releases/tag/v2.0.0",
        tag_name: "v2.0.0",
        title: "Version 2.0",
        published_at: "2026-12-20T12:00:00Z",
        updated_at: "2026-12-20T12:00:00Z",
        is_prerelease: false,
        is_draft: false,
        has_notes: true,
        notes_excerpt: "Highlights: Activity tab and unified feed.",
        url: "https://github.com/octo/demo/releases/tag/v2.0.0",
        actor: {
          name: "Alice Octocat",
          login: "OctoAlice",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
      },
      {
        type: "release",
        id: "RE_v2_rc1",
        tag_name: "v2.0.0-rc.1",
        title: "Release Candidate 1",
        published_at: "2026-12-15T10:00:00Z",
        is_prerelease: true,
        is_draft: false,
        has_notes: true,
        notes_excerpt: "Plain fallback notes for RC1.",
        url: "https://github.com/octo/demo/releases/tag/v2.0.0-rc.1",
        actor: null,
      },
    ],
    releases_total: 2,
    pull_velocity: {
      available: true,
      opened: 6,
      merged: 5,
      closed: 1,
      open_total: 3,
      open_ready: 2,
      open_failing: 1,
      limited: false,
    },
    issue_velocity: {
      open_total: 7,
      opened: 4,
      closed: 3,
      bounded: true,
      covers_since: "2026-11-20T00:00:00Z",
    },
    branch_pulls: {
      "feat/activity": [{ number: 52, title: "Add Activity tab", state: "open" }],
    },
    ...overrides,
  };
}

function sampleRepoMetadata(overrides = {}) {
  return {
    state: "current",
    reason: null,
    freshness: "current",
    source: "https://github.com/octo/demo",
    revision: "meta-rev-1",
    refreshing: false,
    last_refresh: { outcome: "succeeded", at: "2026-12-20T15:55:00Z" },
    repository: {
      type: "repository",
      id: "root",
      href: "/view/",
      title: "octo/demo",
      url: "https://github.com/octo/demo",
      standing: {
        stars: 1200,
        forks: 80,
        watchers: 40,
        visibility: "public",
        is_private: false,
        is_archived: false,
        is_template: false,
        is_fork: false,
        releases_total: 2,
        latest_release: {
          type: "release",
          id: "RE_v2",
          tag_name: "v2.0.0",
          title: "Version 2.0",
          published_at: "2026-12-20T12:00:00Z",
          url: "https://github.com/octo/demo/releases/tag/v2.0.0",
          is_prerelease: false,
        },
      },
    },
    releases: [],
    ...overrides,
  };
}

function sampleUpdatesPage1(overrides = {}) {
  return {
    is_repo: true,
    generation: "upd-gen-1",
    window: "30d",
    scope: "default",
    complete: true,
    truncated: false,
    next_after: "cursor-p2",
    sources: [
      { id: "commits", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
      { id: "refs", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
      { id: "pull-requests", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
      {
        id: "github-activity",
        state: "ready",
        covers_since: "2026-12-01T00:00:00Z",
        reason: null,
      },
    ],
    counts_by_kind: {
      commit: 4,
      merged: 2,
      "branch-created": 1,
      release: 1,
      "issue-opened": 1,
    },
    rows: [
      {
        type: "event",
        id: "ev-pull-52",
        href: "/pull/52",
        title: "Merge pull request #52: Add Activity tab",
        updated_at: "2026-12-20T16:45:00Z",
        kind: "merged",
        subject: { type: "pull-request", id: "52" },
        actor: {
          name: "Alice Octocat",
          login: "OctoAlice",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
        detail: { number: 52 },
        changes: { files: 4, additions: 210, deletions: 18 },
      },
      {
        type: "update",
        id: "ref/refs/heads/main@2026-12-20T13:00:00Z",
        href: `/commit/${COMMIT_1}`,
        title: "Pushes to main",
        updated_at: "2026-12-20T15:00:00Z",
        since: "2026-12-20T13:00:00Z",
        until: "2026-12-20T15:00:00Z",
        open: false,
        subject: { type: "ref", id: "refs/heads/main" },
        actor: {
          name: "Alice Octocat",
          login: "OctoAlice",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
        counts: { pushes: 3 },
        members: [
          { type: "commit", id: COMMIT_1 },
          { type: "commit", id: COMMIT_2 },
          { type: "commit", id: COMMIT_3 },
        ],
        members_truncated: false,
        changes: { files: 6, additions: 140, deletions: 25 },
      },
      {
        type: "event",
        id: "ev-rel-v2",
        href: "/view/#activity-releases",
        title: "Published release v2.0.0",
        updated_at: "2026-12-19T12:00:00Z",
        kind: "release",
        subject: { type: "release", id: "RE_v2" },
        actor: {
          name: "Alice Octocat",
          login: "OctoAlice",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
        detail: { tag_name: "v2.0.0" },
      },
    ],
    ...overrides,
  };
}

function sampleUpdatesPage2(overrides = {}) {
  return {
    is_repo: true,
    generation: "upd-gen-1",
    window: "30d",
    scope: "default",
    complete: true,
    truncated: false,
    next_after: null,
    sources: sampleUpdatesPage1().sources,
    counts_by_kind: sampleUpdatesPage1().counts_by_kind,
    rows: [
      {
        type: "event",
        id: "ev-issue-9",
        href: "https://github.com/octo/demo/issues/9",
        title: "Opened issue #9: Keyboard focus on cadence chart",
        updated_at: "2026-12-09T09:15:00Z",
        kind: "issue-opened",
        subject: { type: "issue", id: "9" },
        actor: { name: "Bob", login: "bob", avatar_url: null },
        detail: { number: 9 },
      },
    ],
    ...overrides,
  };
}

async function main() {
  const doc = createMiniDocument();
  const windowListeners = new Map();
  let windowAddCount = 0;
  let windowRemoveCount = 0;
  const assignedUrls = [];

  const sandbox = createSdkSandbox({
    document: doc,
    Node: Object,
    MutationObserver: class MutationObserver {
      observe() {}
      disconnect() {}
    },
    location: {
      origin: "http://localhost",
      pathname: "/view/",
      href: "http://localhost/view/",
      hash: "",
      assign(url) {
        assignedUrls.push(String(url));
      },
    },
    METABROWSER_REPOSITORY_CONTEXT: {
      provider: "github",
      owner: "octo",
      name: "demo",
      host: "github.com",
      served_prefix: "",
    },
    METABROWSER_SOURCE_CHECKOUT: { working_tree: true },
    METABROWSER_SOURCE_KIND: "checkout",
    MetabrowserSourcePinGuard: {
      holdCalls: 0,
      shownPin() {
        return "rev-init";
      },
      hasChanged() {
        return false;
      },
      hold(promise) {
        this.holdCalls += 1;
        void Promise.resolve(promise).catch(() => {});
        return true;
      },
    },
    MetabrowserInertHtml: {
      sanitizeHtml(raw) {
        return String(raw);
      },
      kpressProse(raw) {
        return `<div class="kpress-prose-inert">${String(raw)}</div>`;
      },
    },
    addEventListener(type, fn, opts) {
      windowAddCount += 1;
      if (!windowListeners.has(type)) {
        windowListeners.set(type, new Set());
      }
      windowListeners.get(type).add(fn);
      if (opts && typeof opts === "object" && opts.signal) {
        opts.signal.addEventListener(
          "abort",
          () => {
            windowRemoveCount += 1;
            windowListeners.get(type)?.delete(fn);
          },
          { once: true },
        );
      }
    },
    removeEventListener(type, fn) {
      windowRemoveCount += 1;
      windowListeners.get(type)?.delete(fn);
    },
    dispatchEvent(event) {
      for (const fn of [...(windowListeners.get(event.type) ?? [])]) {
        fn(event);
      }
      return true;
    },
  });
  vm.runInContext(fs.readFileSync(viewHeaderFile, "utf8"), sandbox, { filename: viewHeaderFile });
  vm.runInContext(fs.readFileSync(filterControlsFile, "utf8"), sandbox, {
    filename: filterControlsFile,
  });

  // Expose browser globals for ESM production imports.
  globalThis.window = sandbox;
  globalThis.document = doc;
  globalThis.location = sandbox.location;
  globalThis.HTMLElement = Object;
  globalThis.Node = Object;
  globalThis.Element = Object;
  globalThis.CustomEvent = class CustomEvent {
    constructor(type, init = {}) {
      this.type = type;
      this.detail = init.detail ?? null;
    }
  };
  globalThis.requestAnimationFrame = (fn) => {
    fn();
    return 1;
  };
  globalThis.cancelAnimationFrame = () => {};

  const mb = sandbox.metabrowser;
  const storeApi = sandbox.MetabrowserObjectStore;
  const vh = sandbox.MetabrowserViewHeader;
  const fc = sandbox.MetabrowserFilterControls;
  const activityModel = await import(pathToFileURL(modelFile).href);
  const activityView = await import(pathToFileURL(viewFile).href);
  const timelineMod = await import(pathToFileURL(timelineFile).href);
  const pulsePanel = await import(pathToFileURL(pulsePanelFile).href);
  const contributorsView = await import(pathToFileURL(contributorsViewFile).href);
  const objectListMod = await import(pathToFileURL(objectListFile).href);

  /** Attach real production `object-list.js` `mountList` to an object store instance. */
  function attachRealMountList(store) {
    return {
      ...store,
      mountList: async (container, opts) => objectListMod.mountList(container, { store, ...opts }),
    };
  }

  const steps = [];

  // ── Step 1: Pure `activity-model.js` invariants ─────────────────────────
  {
    const parsedFragments = {
      plain: activityModel.parseActivityFragment("activity"),
      releases: activityModel.parseActivityFragment("#activity-releases"),
      refs: activityModel.parseActivityFragment("#activity-refs"),
      actorAmp: activityModel.parseActivityFragment("activity&actor=gh%3AOctoAlice&window=7d"),
      actorQuery: activityModel.parseActivityFragment("activity?actor=git:aaaaaaaaaaaa&scope=all"),
      unrelated: activityModel.parseActivityFragment("contributor=gh:OctoAlice"),
    };
    const formattedFragments = {
      base: activityModel.formatActivityFragment({}),
      releases: activityModel.formatActivityFragment({ section: "releases" }),
      refs: activityModel.formatActivityFragment({ section: "refs" }),
      actor: activityModel.formatActivityFragment({ actor: "gh:OctoAlice" }),
    };

    const daySections = {
      today: activityModel.formatLocalDaySection(
        { updated_at: "2026-12-20T16:45:00Z" },
        { nowMs: NOW_MS, useUtc: true },
      ),
      yesterday: activityModel.formatLocalDaySection(
        { updated_at: "2026-12-19T12:00:00Z" },
        { nowMs: NOW_MS, useUtc: true },
      ),
      older: activityModel.formatLocalDaySection(
        { updated_at: "2026-12-09T09:15:00Z" },
        { nowMs: NOW_MS, useUtc: true },
      ),
    };

    const forcePushKind = activityModel.describeActivityKind("force-push");
    const updateCountsText = activityModel.formatUpdateCounts({ pushes: 3, comments: 2 });
    const updateCountsSingular = activityModel.formatUpdateCounts({ pushes: 1, comments: 1 });
    const clumpedRow = activityModel.describeFeedRow(sampleUpdatesPage1().rows[1]);
    const commitRow = activityModel.describeFeedRow({
      type: "event",
      id: "ev-commit-1",
      href: `/commit/${COMMIT_1}`,
      title: "feat(activity): add feed pagination",
      updated_at: "2026-12-20T16:30:00Z",
      kind: "commit",
      subject: { type: "commit", id: COMMIT_1 },
    });
    const releaseEventRow = activityModel.describeFeedRow(sampleUpdatesPage1().rows[2]);
    const unsafeRow = activityModel.describeFeedRow({
      type: "event",
      id: "ev-unsafe",
      href: "javascript:alert(1)",
      title: "Bad link",
      updated_at: "2026-12-20T10:00:00Z",
      kind: "commit",
    });

    // A5: active branch normalization keeps valid comma-containing names and drops invalid ones.
    const activeBranchNames = activityModel.extractActiveBranchNames({
      active_branches: [
        { name: "main" },
        { name: "feat/activity" },
        { name: "release/1,2" },
        { name: "bad\nbranch" },
        { name: "x".repeat(257) },
        { name: "main" },
      ],
    });

    // A2: Overview Recent Activity classifies clumped UpdateRow records using plural `counts` + `subject.type`.
    const overviewClumpedPulse = pulsePanel.describeRepoPulse(samplePulse(), null, null, {
      isGithub: true,
      updatesSnapshot: {
        rows: [
          {
            type: "update",
            id: "pull-request/52@2026-12-20T15:00:00Z",
            href: "/pull/52",
            title: "4 comments on #52",
            updated_at: "2026-12-20T15:30:00Z",
            since: "2026-12-20T15:00:00Z",
            until: "2026-12-20T15:30:00Z",
            open: false,
            subject: { type: "pull-request", id: "52" },
            counts: { comments: 4 },
            members: [],
          },
          {
            type: "update",
            id: "issue/9@2026-12-20T14:00:00Z",
            href: "https://github.com/octo/demo/issues/9",
            title: "2 comments on issue #9",
            updated_at: "2026-12-20T14:30:00Z",
            since: "2026-12-20T14:00:00Z",
            until: "2026-12-20T14:30:00Z",
            open: false,
            subject: { type: "issue", id: "9" },
            counts: { comments: 2 },
            members: [],
          },
          sampleUpdatesPage1().rows[1],
        ],
      },
    });
    const overviewClumpedKinds = overviewClumpedPulse.recentActivity.rows.map((r) => ({
      id: r.id,
      kind: r.kind,
      icon: r.icon,
    }));

    // A10: bookmarked `#activity&actor=git:<hash>` preserves contributor label after gh enrichment.
    const enrichedGitActorWithName = activityModel.describeActivityView(
      samplePulse(),
      sampleUpdatesPage1({
        rows: [
          {
            ...sampleUpdatesPage1().rows[0],
            actor: {
              contributor_id: "gh:OctoAlice",
              login: "OctoAlice",
              name: "Alice Octocat",
              avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
            },
          },
        ],
      }),
      sampleGhActivity(),
      sampleRepoMetadata(),
      null,
      {
        window: "30d",
        scope: "default",
        kindGroup: "all",
        actorFilter: "git:aaaaaaaaaaaa",
        activeBucket: null,
      },
      { isGithub: true },
    );
    const enrichedGitActorLoginOnly = activityModel.describeActivityView(
      samplePulse(),
      sampleUpdatesPage1({
        rows: [
          {
            ...sampleUpdatesPage1().rows[0],
            actor: {
              contributor_id: "gh:OctoAlice",
              login: "OctoAlice",
              name: "",
              avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
            },
          },
        ],
      }),
      sampleGhActivity(),
      sampleRepoMetadata(),
      null,
      {
        window: "30d",
        scope: "default",
        kindGroup: "all",
        actorFilter: "git:aaaaaaaaaaaa",
        activeBucket: null,
      },
      { isGithub: true },
    );

    const ghDesc = activityModel.describeActivityView(
      samplePulse(),
      sampleUpdatesPage1(),
      sampleGhActivity(),
      sampleRepoMetadata(),
      null,
      {
        window: "30d",
        scope: "default",
        kindGroup: "all",
        actorFilter: null,
        activeBucket: {
          start: "2026-12-20T00:00:00Z",
          end: "2026-12-21T00:00:00Z",
          label: "Dec 20, 2026",
        },
      },
      { isGithub: true, formatInteger: mb.formatInteger, shortCommit: mb.shortCommit },
    );

    const longWindowDesc = activityModel.describeActivityView(
      samplePulse({ window: "1y" }),
      sampleUpdatesPage1({ window: "1y" }),
      sampleGhActivity({ window: "1y" }),
      sampleRepoMetadata(),
      null,
      { window: "1y", scope: "default", kindGroup: "all", actorFilter: null, activeBucket: null },
      { isGithub: true, formatInteger: mb.formatInteger, shortCommit: mb.shortCommit },
    );

    const indexingDesc = activityModel.describeActivityView(
      samplePulse({
        progress: { state: "indexing", commits_scanned: 5, truncated: false },
        by_weekday: null,
      }),
      sampleUpdatesPage1(),
      sampleGhActivity(),
      sampleRepoMetadata(),
      null,
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null, activeBucket: null },
      { isGithub: true },
    );

    const offlineTagsDesc = activityModel.describeActivityView(
      samplePulse(),
      sampleUpdatesPage1({
        sources: [
          { id: "commits", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
          { id: "refs", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
          {
            id: "github-activity",
            state: "unsupported",
            covers_since: null,
            reason: "not_logged_in",
          },
        ],
      }),
      {
        state: "absent",
        reason: "not_logged_in",
        refreshing: false,
        last_refresh: { outcome: "not_logged_in", at: "2026-12-20T15:55:00Z" },
      },
      null,
      {
        branches: [],
        tags: [
          {
            name: "v1.0.0",
            ref: "refs/tags/v1.0.0",
            commit: COMMIT_3,
            committed_at: 1796083200.0,
            default: false,
            checked_out: false,
            current: false,
          },
        ],
      },
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null, activeBucket: null },
      { isGithub: true, formatInteger: mb.formatInteger },
    );

    // A8: non-GitHub local repo omits any `gh` sign-in prompt.
    const localNonGithubDesc = activityModel.describeActivityView(
      samplePulse(),
      sampleUpdatesPage1({
        sources: [
          { id: "commits", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
          { id: "refs", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
        ],
      }),
      null,
      null,
      {
        branches: [],
        tags: [
          {
            name: "v1.0.0",
            ref: "refs/tags/v1.0.0",
            commit: COMMIT_3,
            committed_at: 1796083200.0,
            default: false,
            checked_out: false,
            current: false,
          },
        ],
      },
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null, activeBucket: null },
      { isGithub: false, formatInteger: mb.formatInteger },
    );

    const rateLimitedDesc = activityModel.describeActivityView(
      samplePulse(),
      sampleUpdatesPage1(),
      {
        state: "absent",
        reason: "rate_limited",
        refreshing: false,
        last_refresh: {
          outcome: "rate_limited",
          at: "2026-12-20T15:55:00Z",
          message: "GitHub API rate limit reached.",
        },
      },
      null,
      null,
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null, activeBucket: null },
      { isGithub: true },
    );

    steps.push({
      step: "pure activity-model: fragments, day sections, feed rows, KPIs, churn gating, weekday pending, offline tags & notices",
      parsedFragments,
      formattedFragments,
      daySections,
      forcePushBadge: forcePushKind.badge,
      updateCountsText,
      updateCountsSingular,
      clumpedRow: {
        kind: clumpedRow.kind,
        badge: clumpedRow.badge,
        pill: clumpedRow.pill,
        refPill: clumpedRow.refPill,
        detailText: clumpedRow.detailText,
        expandable: clumpedRow.expandable,
        memberCount: clumpedRow.memberCount,
      },
      feedRefAndShaPills: {
        commitSha: commitRow.commitSha,
        releaseTagPill: releaseEventRow.refPill,
      },
      activeBranchNames,
      overviewClumpedKinds,
      enrichedGitActorLabels: {
        withName: enrichedGitActorWithName.actorLabel,
        loginOnly: enrichedGitActorLoginOnly.actorLabel,
      },
      unsafeRowHref: unsafeRow.href,
      ghSummary: {
        status: ghDesc.status,
        commitsTotal: ghDesc.summary.commits.total,
        nonMergeWindow: ghDesc.summary.commits.nonMerge,
        churnRequested30d: ghDesc.summary.churn.requested,
        churnState30d: ghDesc.summary.churn.state,
        churnRequested1y: longWindowDesc.summary.churn.requested,
        prMerged: ghDesc.summary.pulls.merged,
        prOpenReady: ghDesc.summary.pulls.openReady,
        issueBounded: ghDesc.summary.issues.bounded,
        cadenceSelectedCount: ghDesc.summary.cadence.buckets.filter((b) => b.selected).length,
        weekdaysReady: ghDesc.summary.weekdays.ready,
        weekdaysPendingWhileIndexing: indexingDesc.summary.weekdays.pending,
        releaseTags: ghDesc.releases.items.map(
          (r) => `${r.tagName}:${r.isLatest ? "latest" : r.isPrerelease ? "pre" : "rel"}`,
        ),
        branchPrChips: ghDesc.branches.items.map(
          (b) => `${b.name}:${b.pulls.map((p) => `#${p.number}`).join(",")}`,
        ),
        kindChipLabels: ghDesc.feed.kindChips.map((c) => `${c.id}:${c.count}`),
        hasMore: ghDesc.feed.hasMore,
      },
      offlineSignedOut: {
        releaseBacking: offlineTagsDesc.releases.backing,
        releaseCount: offlineTagsDesc.releases.items.length,
        tagColumnCount: offlineTagsDesc.tags.items.length,
        tagItem: offlineTagsDesc.tags.items[0] ?? null,
        showNotice: offlineTagsDesc.githubNotice.show,
        coverageSummary: offlineTagsDesc.feed.coverageSummary,
      },
      localNonGithub: {
        releaseCount: localNonGithubDesc.releases.items.length,
        tagColumnCount: localNonGithubDesc.tags.items.length,
        coverageSummary: localNonGithubDesc.feed.coverageSummary,
        showNotice: localNonGithubDesc.githubNotice.show,
      },
      rateLimitedNotice: rateLimitedDesc.githubNotice,
    });
  }

  // ── Step 2: Shared projections (`updates`, `github-activity`), `preferredView`, `.view-header` release chip & Counterpart ──
  {
    const preferredView = {
      rootActivity: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity",
        kind: "folder",
      }),
      rootReleases: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity-releases",
        kind: "folder",
      }),
      rootRefs: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity-refs",
        kind: "folder",
      }),
      rootActorAmp: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity&actor=gh%3AOctoAlice",
        kind: "folder",
      }),
      rootActorQuery: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity?actor=git:aaaaaaaaaaaa",
        kind: "folder",
      }),
      subfolderActivity: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "src",
        fragment: "activity",
        kind: "folder",
      }),
    };

    // `.view-header` standing links: frame-0 synchronous HTML delegates via `onStandingLinkClick`
    // before `mountRepoStanding` repaints live DOM nodes, and live `mountRepoStanding` never
    // double-fires (`navOpens.length === 1`).
    const standingMetadata = sampleRepoMetadata({
      repository: {
        ...sampleRepoMetadata().repository,
        standing: {
          ...sampleRepoMetadata().repository.standing,
          license: { spdx_id: "MIT", name: "MIT License" },
        },
      },
    });
    const standingDesc = vh.describeRepoStanding(
      standingMetadata,
      sandbox.METABROWSER_REPOSITORY_CONTEXT,
      { formatInteger: mb.formatInteger, licensePath: "LICENSE" },
    );
    const standingHtml = vh.renderRepoStandingHtml(standingDesc, {
      pulseGlyph: mb.pulseGlyph,
      ageLabelHtml: mb.ageLabelHtml,
      countPartsHtml: sandbox.MetabrowserFormatters.countPartsHtml,
    });
    assert.ok(
      standingHtml.includes('data-standing-action="releases"'),
      "expected synchronous view-header standing HTML to mark latest-release click delegation",
    );
    assert.ok(
      standingHtml.includes('data-standing-license-path="LICENSE"'),
      "expected synchronous view-header standing HTML to mark license click delegation",
    );
    const navOpens = [];
    sandbox.MetabrowserNavigationRoute.attachController({
      current() {
        return { path: "", fragment: "" };
      },
      open(target, opts) {
        navOpens.push({ target, opts });
        return Promise.resolve();
      },
    });

    const standingEl = doc.createElement("div");
    standingEl.className = "view-header-standing page-header-line";
    standingEl.setAttribute("data-repo-standing", "");
    doc.body.appendChild(standingEl);

    // Frame-0 delegated clicks (before `mountRepoStanding` runs).
    standingEl.innerHTML = standingHtml;
    const frame0ReleaseLink = standingEl.querySelector('a[data-standing-action="releases"]');
    const frame0LicenseLink = standingEl.querySelector("a[data-standing-license-path]");
    assert.ok(frame0ReleaseLink, "expected frame-0 latest release link");
    assert.ok(frame0LicenseLink, "expected frame-0 license link");
    const cloneOpen = (entry) => ({
      target: entry?.target ? { ...entry.target } : null,
      opts: entry?.opts ? { ...entry.opts } : undefined,
    });
    frame0ReleaseLink.click();
    assert.equal(navOpens.length, 1, "frame-0 delegated release click must open once");
    assert.deepEqual(cloneOpen(navOpens[0]), {
      target: { path: "", fragment: "activity-releases" },
      opts: { viewId: "activity" },
    });
    // Text-node click target inside frame-0 license link also delegates via `parentElement`.
    frame0LicenseLink.dispatchEvent({
      type: "click",
      bubbles: true,
      button: 0,
      metaKey: false,
      ctrlKey: false,
      shiftKey: false,
      altKey: false,
      target: frame0LicenseLink.firstChild,
    });
    assert.equal(navOpens.length, 2, "frame-0 delegated license click must open once");
    assert.deepEqual(cloneOpen(navOpens[1]), {
      target: { path: "LICENSE" },
      opts: undefined,
    });
    // Modified click (`metaKey: true`) must not intercept.
    frame0ReleaseLink.dispatchEvent({
      type: "click",
      bubbles: true,
      button: 0,
      metaKey: true,
      ctrlKey: false,
      shiftKey: false,
      altKey: false,
    });
    assert.equal(navOpens.length, 2, "modified frame-0 click must not call nav.open");

    // Live `mountRepoStanding` clicks: direct listener prevents default so document-level
    // `onStandingLinkClick` does NOT double-fire.
    navOpens.length = 0;
    const standingStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-s1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(standingStore, {
      fetch: async (url) => {
        if (String(url).startsWith("/api/plugin/github/repo-metadata")) {
          return makeResponse(200, standingMetadata);
        }
        return makeResponse(200, {});
      },
    });
    const standingHandle = storeApi.mountRepoStanding(standingEl, {
      store: standingStore,
      repoContext: sandbox.METABROWSER_REPOSITORY_CONTEXT,
      fileCatalog: {
        snapshot: () => ({ complete: true, files: [{ path: "LICENSE" }] }),
        subscribe: () => () => {},
      },
    });
    await turn();
    await turn();
    const headerReleaseLink = standingEl.querySelector('a[href="/view/#activity-releases"]');
    const headerLicenseLink = standingEl.querySelector('a[href="/view/LICENSE"]');
    assert.ok(
      headerReleaseLink,
      "expected header latest release link to point to /view/#activity-releases",
    );
    assert.ok(headerLicenseLink, "expected live header license link to point to /view/LICENSE");
    headerReleaseLink.click();
    assert.equal(
      navOpens.length,
      1,
      "live mountRepoStanding release click must not double-fire with document delegate",
    );
    headerLicenseLink.click();
    assert.equal(
      navOpens.length,
      2,
      "live mountRepoStanding license click must open once without double-fire",
    );
    assert.deepEqual(cloneOpen(navOpens[1]), {
      target: { path: "LICENSE" },
      opts: undefined,
    });
    standingHandle.dispose();
    standingEl.remove();

    // `"updates"` projection: pending core source poll -> ready, pagination, 409 updates_stale restart.
    const updatesRequests = [];
    let updatesReadIndex = 0;
    let triggerStaleOnce = true;
    const projStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-p2", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(projStore, {
      fetch: async (url, init = {}) => {
        const u = String(url);
        const method = init.method ?? "GET";
        updatesRequests.push(`${method} ${u}`);
        if (u.startsWith("/api/updates")) {
          if (u.includes("after=cursor-p2")) {
            if (triggerStaleOnce) {
              triggerStaleOnce = false;
              return makeResponse(409, {
                code: "updates_stale",
                error: "Cursor expired.",
              });
            }
            return makeResponse(200, sampleUpdatesPage2({ generation: "upd-gen-2" }));
          }
          updatesReadIndex += 1;
          if (updatesReadIndex === 1) {
            return makeResponse(
              200,
              sampleUpdatesPage1({
                rows: [],
                next_after: null,
                sources: [
                  { id: "commits", state: "pending", covers_since: null, reason: "indexing" },
                ],
              }),
            );
          }
          if (updatesReadIndex === 2) {
            return makeResponse(200, sampleUpdatesPage1());
          }
          return makeResponse(200, sampleUpdatesPage1({ generation: "upd-gen-2" }));
        }
        if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
          return makeResponse(202, {
            refresh: "started",
            activity: sampleGhActivity({ state: "absent", refreshing: true, revision: null }),
          });
        }
        if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
          const ghGets = updatesRequests.filter((r) =>
            r.startsWith("GET /api/plugin/github/activity"),
          ).length;
          if (ghGets === 1) {
            return makeResponse(200, {
              state: "absent",
              reason: "not_cached",
              freshness: "absent",
              refreshing: false,
              last_refresh: null,
              releases: [],
              branch_pulls: {},
            });
          }
          return makeResponse(200, sampleGhActivity({ window: "7d", revision: "gh-act-rev-7d" }));
        }
        throw new Error(`Unexpected fetch ${method} ${u}`);
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 5,
    });

    const updH = projStore.projection({
      name: "updates",
      params: { window: "30d", scope: "default" },
    });
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const afterInitialPoll = {
      rowCount: updH.get()?.rows?.length ?? 0,
      seededEventTitle: projStore.get({ type: "event", id: "ev-pull-52" })?.title ?? null,
      seededUpdateTitle:
        projStore.get({ type: "update", id: "ref/refs/heads/main@2026-12-20T13:00:00Z" })?.title ??
        null,
    };
    // First `more: true` hits 409 updates_stale -> cleanly restarts from page 1 (`upd-gen-2`).
    await updH.refresh({ more: true });
    const afterStaleRestart = {
      generation: updH.get()?.generation ?? null,
      rowCount: updH.get()?.rows?.length ?? 0,
    };
    // Second `more: true` appends page 2 cleanly.
    await updH.refresh({ more: true });
    const afterPage2 = {
      rowCount: updH.get()?.rows?.length ?? 0,
      nextAfter: updH.get()?.next_after ?? null,
    };
    updH.release();

    // A6: Bare `updates.refresh()` must supersede an in-flight `Load more` (`refresh({ after })`)
    // instead of coalescing onto it.
    let resolveDelayedLoadMore = null;
    let supPage1Count = 0;
    const supStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-sup", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(supStore, {
      fetch: async (url) => {
        const u = String(url);
        if (u.includes("after=cursor-p2")) {
          await new Promise((resolve) => {
            resolveDelayedLoadMore = resolve;
          });
          return makeResponse(200, sampleUpdatesPage2({ generation: "upd-gen-stale-p2" }));
        }
        supPage1Count += 1;
        return makeResponse(
          200,
          sampleUpdatesPage1({
            generation: supPage1Count === 1 ? "upd-gen-initial" : "upd-gen-superseded-p1",
          }),
        );
      },
    });
    const supH = supStore.projection({
      name: "updates",
      params: { window: "30d", scope: "default" },
    });
    await turn();
    await turn();
    const loadMoreFlight = supH.refresh({ after: "cursor-p2" });
    await turn();
    const bareRefreshFlight = supH.refresh();
    await bareRefreshFlight;
    const genAfterBareRefresh = supH.get()?.generation ?? null;
    const rowsAfterBareRefresh = supH.get()?.rows?.length ?? 0;
    resolveDelayedLoadMore?.();
    await loadMoreFlight.catch(() => {});
    await turn();
    const bareRefreshSupersededLoadMore = {
      issuedFreshPage1WhileLoadMoreInFlight: supPage1Count === 2,
      genAfterBareRefresh,
      rowsAfterBareRefresh,
      genAfterLateLoadMoreResolved: supH.get()?.generation ?? null,
      rowsAfterLateLoadMoreResolved: supH.get()?.rows?.length ?? 0,
    };
    supH.release();

    // A5: `"github-activity"` projection: repeatable `?branch=` (including comma-containing names),
    // cold absent -> auto POST -> poll -> custom window GET + seeded release.
    const ghH = projStore.projection({
      name: "github-activity",
      params: { window: "7d", branch: ["main", "feat/activity", "release/1,2"] },
    });
    await new Promise((r) => setTimeout(r, 40));
    await turn();
    const ghActResult = {
      state: ghH.get()?.state ?? null,
      window: ghH.get()?.window ?? null,
      revision: ghH.get()?.revision ?? null,
      seededReleaseTitle: projStore.get({ type: "release", id: "RE_v2" })?.title ?? null,
      autoPostIssued: updatesRequests.some((r) =>
        r.startsWith("POST /api/plugin/github/activity-refresh"),
      ),
      customQueryIssued: updatesRequests.some((r) =>
        r.includes(
          "/api/plugin/github/activity?window=7d&branch=main&branch=feat%2Factivity&branch=release%2F1%2C2",
        ),
      ),
      legacyBranchesParamNeverSent: !updatesRequests.some((r) => r.includes("branches=")),
    };
    ghH.release();

    // `"github-releases"` projection: incomplete `repo_metadata` preview -> speculative auto-POST ->
    // full paginated cache, 409 `releases_stale` cursor restart, and page-2 append!
    const releasesProjReqs = [];
    let relGetCount = 0;
    let relStaleOnce = true;
    const relStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-rel-1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(relStore, {
      fetch: async (url, init = {}) => {
        const u = String(url);
        const method = init.method ?? "GET";
        releasesProjReqs.push(`${method} ${u}`);
        if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
          return makeResponse(202, {
            refresh: "started",
            releases: {
              state: "stale",
              reason: null,
              freshness: "stale",
              backing: "repo_metadata",
              revision: "rel-rev-preview",
              generation: "0123456789abcdef",
              refreshing: true,
              latest_release_id: "RE_v2",
              rows: sampleGhActivity().releases,
              next_after: null,
              complete: false,
              truncated: true,
              cached_count: 2,
              total_count: 3,
              limit: 2,
            },
          });
        }
        if (u.startsWith("/api/plugin/github/releases") && method === "GET") {
          if (
            u.includes("after=v1%3A0123456789abcdef%3A2") ||
            u.includes("after=v1:0123456789abcdef:2")
          ) {
            if (relStaleOnce) {
              relStaleOnce = false;
              return makeResponse(409, { code: "releases_stale", error: "Cursor expired." });
            }
            return makeResponse(200, {
              state: "current",
              reason: null,
              freshness: "current",
              backing: "releases",
              revision: "rel-rev-full-2",
              generation: "fedcba9876543210",
              refreshing: false,
              latest_release_id: "RE_v2",
              rows: [
                {
                  type: "release",
                  id: "RE_v1",
                  href: "https://github.com/octo/demo/releases/tag/v1.0.0",
                  tag_name: "v1.0.0",
                  title: "Version 1.0",
                  published_at: "2026-12-01T10:00:00Z",
                  updated_at: "2026-12-01T10:00:00Z",
                  is_prerelease: false,
                  is_draft: false,
                  has_notes: false,
                  url: "https://github.com/octo/demo/releases/tag/v1.0.0",
                  actor: null,
                },
              ],
              next_after: null,
              complete: true,
              truncated: false,
              cached_count: 3,
              total_count: 3,
              limit: 2,
            });
          }
          if (
            u.includes("after=v1%3Afedcba9876543210%3A2") ||
            u.includes("after=v1:fedcba9876543210:2")
          ) {
            return makeResponse(200, {
              state: "current",
              reason: null,
              freshness: "current",
              backing: "releases",
              revision: "rel-rev-full-2",
              generation: "fedcba9876543210",
              refreshing: false,
              latest_release_id: "RE_v2",
              rows: [
                {
                  type: "release",
                  id: "RE_v1",
                  href: "https://github.com/octo/demo/releases/tag/v1.0.0",
                  tag_name: "v1.0.0",
                  title: "Version 1.0",
                  published_at: "2026-12-01T10:00:00Z",
                  updated_at: "2026-12-01T10:00:00Z",
                  is_prerelease: false,
                  is_draft: false,
                  has_notes: false,
                  url: "https://github.com/octo/demo/releases/tag/v1.0.0",
                  actor: null,
                },
              ],
              next_after: null,
              complete: true,
              truncated: false,
              cached_count: 3,
              total_count: 3,
              limit: 2,
            });
          }
          relGetCount += 1;
          if (relGetCount === 1) {
            return makeResponse(200, {
              state: "stale",
              reason: null,
              freshness: "stale",
              backing: "repo_metadata",
              revision: "rel-rev-preview",
              generation: "0123456789abcdef",
              refreshing: false,
              latest_release_id: "RE_v2",
              rows: sampleGhActivity().releases,
              next_after: null,
              complete: false,
              truncated: true,
              cached_count: 2,
              total_count: 3,
              limit: 2,
            });
          }
          if (relGetCount === 2) {
            return makeResponse(200, {
              state: "current",
              reason: null,
              freshness: "current",
              backing: "releases",
              revision: "rel-rev-full-1",
              generation: "0123456789abcdef",
              refreshing: false,
              latest_release_id: "RE_v2",
              rows: sampleGhActivity().releases,
              next_after: "v1:0123456789abcdef:2",
              complete: true,
              truncated: false,
              cached_count: 3,
              total_count: 3,
              limit: 2,
            });
          }
          return makeResponse(200, {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: "rel-rev-full-2",
            generation: "fedcba9876543210",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: sampleGhActivity().releases,
            next_after: "v1:fedcba9876543210:2",
            complete: true,
            truncated: false,
            cached_count: 3,
            total_count: 3,
            limit: 2,
          });
        }
        throw new Error(`Unexpected releases projection fetch ${method} ${u}`);
      },
      metadataPollIntervalMs: 5,
      maxPolls: 5,
    });
    const relH = relStore.projection({ name: "github-releases", params: { limit: "2" } });
    await new Promise((r) => setTimeout(r, 40));
    await turn();
    const afterRelAuto = {
      backing: relH.get()?.backing ?? null,
      rowCount: relH.get()?.rows?.length ?? 0,
      totalCount: relH.get()?.total_count ?? null,
      nextAfter: relH.get()?.next_after ?? null,
      seededTitle: relStore.get({ type: "release", id: "RE_v2" })?.title ?? null,
      autoPostIssued: releasesProjReqs.some((r) =>
        r.startsWith("POST /api/plugin/github/releases-refresh"),
      ),
    };
    await relH.refresh({ more: true });
    const afterRelStale = {
      generation: relH.get()?.generation ?? null,
      rowCount: relH.get()?.rows?.length ?? 0,
    };
    await relH.refresh({ more: true });
    const afterRelPage2 = {
      rowCount: relH.get()?.rows?.length ?? 0,
      nextAfter: relH.get()?.next_after ?? null,
      seededPage2Title: relStore.get({ type: "release", id: "RE_v1" })?.title ?? null,
    };
    relH.release();

    // Review A (A3): paginating `"github-releases"` with `more`/`after` while a background
    // refresh is polling (`refreshing: true`) or while an auto-POST is in flight must NEVER abort
    // the POST or drop `schedulePoll`, and must settle cleanly once the refresh finishes.
    {
      let pollStep = 0;
      const pollStore = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-rel-a3-poll", repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(pollStore, {
        fetch: async (url) => {
          const u = String(url);
          if (
            u.includes("after=v1%3Aaaaa1111aaaa1111%3A2") ||
            u.includes("after=v1:aaaa1111aaaa1111:2")
          ) {
            return makeResponse(200, {
              state: "stale",
              reason: null,
              freshness: "stale",
              backing: "repo_metadata",
              revision: "rel-a3-prev",
              generation: "aaaa1111aaaa1111",
              refreshing: true,
              latest_release_id: "RE_v2",
              rows: [
                {
                  type: "release",
                  id: "RE_v1_5",
                  href: "https://github.com/octo/demo/releases/tag/v1.5.0",
                  tag_name: "v1.5.0",
                  title: "Version 1.5",
                  published_at: "2026-12-05T10:00:00Z",
                  updated_at: "2026-12-05T10:00:00Z",
                  is_prerelease: false,
                  is_draft: false,
                  has_notes: false,
                  url: "https://github.com/octo/demo/releases/tag/v1.5.0",
                  actor: null,
                },
              ],
              next_after: null,
              complete: false,
              truncated: true,
              cached_count: 3,
              total_count: 5,
              limit: 2,
            });
          }
          pollStep += 1;
          if (pollStep <= 2) {
            return makeResponse(200, {
              state: "stale",
              reason: null,
              freshness: "stale",
              backing: "repo_metadata",
              revision: "rel-a3-prev",
              generation: "aaaa1111aaaa1111",
              refreshing: true,
              latest_release_id: "RE_v2",
              rows: sampleGhActivity().releases,
              next_after: "v1:aaaa1111aaaa1111:2",
              complete: false,
              truncated: true,
              cached_count: 3,
              total_count: 5,
              limit: 2,
            });
          }
          return makeResponse(200, {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: "rel-a3-full",
            generation: "bbbb2222bbbb2222",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: sampleGhActivity().releases,
            next_after: "v1:bbbb2222bbbb2222:2",
            complete: true,
            truncated: false,
            cached_count: 5,
            total_count: 5,
            limit: 2,
          });
        },
        metadataPollIntervalMs: 15,
        maxPolls: 8,
      });
      const pollH = pollStore.projection({ name: "github-releases", params: { limit: "2" } });
      await turn();
      await turn();
      assert.equal(pollH.get()?.refreshing, true, "A3 setup must start refreshing");
      await pollH.refresh({ more: true });
      assert.equal(
        pollH.get()?.rows?.length,
        3,
        "A3 cursor pagination must append page 2 rows while refreshing",
      );
      assert.equal(
        pollH.get()?.refreshing,
        true,
        "A3 merged snapshot stays refreshing until poll settles",
      );
      const waitForSettled = (handle, timeoutMs = 3000) =>
        new Promise((resolve, reject) => {
          if (handle.get()?.refreshing === false) {
            resolve(undefined);
            return;
          }
          const timer = setTimeout(() => {
            unsub();
            reject(new Error("timed out waiting for releases projection to settle"));
          }, timeoutMs);
          const unsub = handle.subscribe(() => {
            if (handle.get()?.refreshing === false) {
              clearTimeout(timer);
              unsub();
              resolve(undefined);
            }
          });
        });
      await waitForSettled(pollH);
      await turn();
      assert.equal(
        pollH.get()?.refreshing,
        false,
        "A3 polling must continue after cursor pagination and settle cleanly",
      );
      assert.equal(pollH.get()?.backing, "releases");
      assert.equal(pollH.get()?.complete, true);
      pollH.release();

      // Also verify paginating while background auto-POST is in flight does NOT abort the POST!
      let postAborted = false;
      let resolvePost = null;
      let postPhase = 0;
      const postStore = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-rel-a3-post", repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(postStore, {
        fetch: async (url, init = {}) => {
          const u = String(url);
          const method = init.method ?? "GET";
          if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
            init.signal?.addEventListener("abort", () => {
              postAborted = true;
            });
            await new Promise((resolve) => {
              resolvePost = resolve;
            });
            return makeResponse(202, {
              refresh: "started",
              releases: {
                state: "stale",
                reason: null,
                freshness: "stale",
                backing: "repo_metadata",
                revision: "rel-a3-post-prev",
                generation: "cccc3333cccc3333",
                refreshing: true,
                latest_release_id: "RE_v2",
                rows: sampleGhActivity().releases,
                next_after: "v1:cccc3333cccc3333:2",
                complete: false,
                truncated: true,
                cached_count: 3,
                total_count: 5,
                limit: 2,
              },
            });
          }
          if (
            u.includes("after=v1%3Acccc3333cccc3333%3A2") ||
            u.includes("after=v1:cccc3333cccc3333:2")
          ) {
            return makeResponse(200, {
              state: "stale",
              reason: null,
              freshness: "stale",
              backing: "repo_metadata",
              revision: "rel-a3-post-prev",
              generation: "cccc3333cccc3333",
              refreshing: true,
              latest_release_id: "RE_v2",
              rows: [
                {
                  type: "release",
                  id: "RE_v1_4",
                  href: "https://github.com/octo/demo/releases/tag/v1.4.0",
                  tag_name: "v1.4.0",
                  title: "Version 1.4",
                  published_at: "2026-12-04T10:00:00Z",
                  updated_at: "2026-12-04T10:00:00Z",
                  is_prerelease: false,
                  is_draft: false,
                  has_notes: false,
                  url: "https://github.com/octo/demo/releases/tag/v1.4.0",
                  actor: null,
                },
              ],
              next_after: null,
              complete: false,
              truncated: true,
              cached_count: 3,
              total_count: 5,
              limit: 2,
            });
          }
          postPhase += 1;
          if (postPhase === 1) {
            return makeResponse(200, {
              state: "stale",
              reason: null,
              freshness: "stale",
              backing: "repo_metadata",
              revision: "rel-a3-post-prev",
              generation: "cccc3333cccc3333",
              refreshing: false,
              latest_release_id: "RE_v2",
              rows: sampleGhActivity().releases,
              next_after: "v1:cccc3333cccc3333:2",
              complete: false,
              truncated: true,
              cached_count: 3,
              total_count: 5,
              limit: 2,
            });
          }
          return makeResponse(200, {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: "rel-a3-post-full",
            generation: "dddd4444dddd4444",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: sampleGhActivity().releases,
            next_after: null,
            complete: true,
            truncated: false,
            cached_count: 5,
            total_count: 5,
            limit: 2,
          });
        },
        metadataPollIntervalMs: 10,
        maxPolls: 8,
      });
      const postH = postStore.projection({ name: "github-releases", params: { limit: "2" } });
      await turn();
      await turn();
      assert.ok(resolvePost, "A3 expected background auto-POST to be in flight");
      await postH.refresh({ after: "v1:cccc3333cccc3333:2" });
      assert.equal(postAborted, false, "A3 cursor pagination must NOT abort in-flight auto-POST");
      assert.equal(
        postH.get()?.rows?.length,
        3,
        "A3 cursor pagination appended rows while POST in flight",
      );
      resolvePost();
      await waitForSettled(postH);
      await turn();
      assert.equal(postH.get()?.refreshing, false, "A3 background POST + poll must settle cleanly");
      assert.equal(postH.get()?.backing, "releases");
      assert.equal(postH.get()?.complete, true);
      postH.release();
    }

    // B1: Explicit `refresh({ retry: true })` overlapped by cursor pagination `refresh({ after })`
    // (during polling AND while POST is in flight) must preserve paginated rows across same-gen
    // polls and commit the terminal settled snapshot even though `runProjection` bumped `proj.epoch`.
    {
      const genA = "aaaa1111aaaa1111";
      const genB = "bbbb2222bbbb2222";
      const genC = "cccc3333cccc3333";
      const makeRel = (id, tag) => ({
        type: "release",
        id,
        href: `https://github.com/octo/demo/releases/tag/${tag}`,
        tag_name: tag,
        title: `Release ${tag}`,
        published_at: "2026-12-04T10:00:00Z",
        updated_at: "2026-12-04T10:00:00Z",
        is_prerelease: false,
        is_draft: false,
        has_notes: false,
        url: `https://github.com/octo/demo/releases/tag/${tag}`,
        actor: null,
      });
      const sampleRows = [
        makeRel("RE_b1_1", "v4.0.0"),
        makeRel("RE_b1_2", "v3.0.0"),
        makeRel("RE_b1_3", "v2.0.0"),
        makeRel("RE_b1_4", "v1.0.0"),
      ];
      const page1Rows = sampleRows.slice(0, 2);
      const page2Rows = sampleRows.slice(2, 4);
      let explicitPollStep = 0;
      let sawIntermediateRows = null;
      let resolvePostInFlight = null;
      let explicitPhase = "poll";

      const expStore = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-rel-b1", repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(expStore, {
        fetch: async (url) => {
          const u = String(url);
          if (u.includes("/api/plugin/github/releases-refresh")) {
            if (explicitPhase === "post_settle") {
              await new Promise((resolve) => {
                resolvePostInFlight = resolve;
              });
              return makeResponse(200, {
                refresh: "fresh",
                releases: {
                  state: "current",
                  reason: null,
                  freshness: "current",
                  backing: "releases",
                  revision: "rel-b1-settled-post",
                  generation: genC,
                  refreshing: false,
                  latest_release_id: "RE_v2",
                  rows: sampleRows.slice(0, 2),
                  next_after: `v1:${genC}:2`,
                  complete: true,
                  truncated: false,
                  cached_count: 5,
                  total_count: 5,
                  limit: 2,
                },
              });
            }
            if (explicitPhase === "post_fail") {
              await new Promise((resolve) => {
                resolvePostInFlight = resolve;
              });
              return makeResponse(503, { error: "upstream unavailable", code: "refresh_failed" });
            }
            return makeResponse(202, {
              refresh: "started",
              releases: {
                state: "stale",
                reason: null,
                freshness: "refreshing",
                backing: "releases",
                revision: "rel-b1-a",
                generation: genA,
                refreshing: true,
                latest_release_id: "RE_v2",
                rows: page1Rows,
                next_after: `v1:${genA}:2`,
                complete: false,
                truncated: false,
                cached_count: 4,
                total_count: 5,
                limit: 2,
              },
            });
          }
          if (u.includes("after=")) {
            const activeGen =
              explicitPhase === "poll" ? genA : explicitPhase === "post_settle" ? genB : genC;
            return makeResponse(200, {
              state: "stale",
              reason: null,
              freshness: "refreshing",
              backing: "releases",
              revision: `rel-b1-${activeGen}`,
              generation: activeGen,
              refreshing: true,
              latest_release_id: "RE_v2",
              rows: page2Rows,
              next_after: null,
              complete: false,
              truncated: false,
              cached_count: 4,
              total_count: 5,
              limit: 2,
            });
          }
          // Initial GET or explicit poll GET
          if (explicitPhase === "poll") {
            explicitPollStep += 1;
            if (explicitPollStep === 1) {
              // Initial page-1 read
              return makeResponse(200, {
                state: "current",
                reason: null,
                freshness: "current",
                backing: "releases",
                revision: "rel-b1-a",
                generation: genA,
                refreshing: false,
                latest_release_id: "RE_v2",
                rows: page1Rows,
                next_after: `v1:${genA}:2`,
                complete: true,
                truncated: false,
                cached_count: 4,
                total_count: 4,
                limit: 2,
              });
            }
            if (explicitPollStep === 2) {
              // First intermediate poll while refresh still running (same generation)
              return makeResponse(200, {
                state: "stale",
                reason: null,
                freshness: "refreshing",
                backing: "releases",
                revision: "rel-b1-a",
                generation: genA,
                refreshing: true,
                latest_release_id: "RE_v2",
                rows: page1Rows,
                next_after: `v1:${genA}:2`,
                complete: false,
                truncated: false,
                cached_count: 4,
                total_count: 5,
                limit: 2,
              });
            }
            // Final settled poll (new generation genB)
            return makeResponse(200, {
              state: "current",
              reason: null,
              freshness: "current",
              backing: "releases",
              revision: "rel-b1-b",
              generation: genB,
              refreshing: false,
              latest_release_id: "RE_v2",
              rows: sampleRows.slice(0, 2),
              next_after: `v1:${genB}:2`,
              complete: true,
              truncated: false,
              cached_count: 5,
              total_count: 5,
              limit: 2,
            });
          }
          return makeResponse(200, {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: "rel-b1-a",
            generation: genA,
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: page1Rows,
            next_after: `v1:${genA}:2`,
            complete: true,
            truncated: false,
            cached_count: 4,
            total_count: 4,
            limit: 2,
          });
        },
        metadataPollIntervalMs: 25,
        maxPolls: 8,
      });

      const expH = expStore.projection({ name: "github-releases" });
      await turn();
      await turn();
      assert.equal(expH.get()?.generation, genA);
      assert.equal(expH.get()?.rows?.length, 2);

      const unsubExp = expH.subscribe(() => {
        const snap = expH.get();
        if (explicitPollStep === 2 && snap?.refreshing === true) {
          sawIntermediateRows = snap?.rows?.length ?? null;
        }
      });

      // Start explicit manual refresh (enters poll loop), then paginate mid-poll.
      const manualFlight = expH.refresh({ retry: true });
      await turn();
      await turn();
      assert.equal(expH.get()?.refreshing, true, "B1 manual refresh should mark refreshing: true");
      await expH.refresh({ after: `v1:${genA}:2` });
      assert.equal(
        expH.get()?.rows?.length,
        4,
        "B1 cursor pagination mid-manual-refresh must append page 2",
      );
      await manualFlight;
      await turn();
      unsubExp();
      assert.equal(
        sawIntermediateRows,
        4,
        "B1 intermediate same-generation poll must preserve paginated rows",
      );
      assert.equal(
        expH.get()?.refreshing,
        false,
        "B1 terminal settled snapshot must commit even after cursor pagination bumped proj.epoch",
      );
      assert.equal(
        expH.get()?.generation,
        genB,
        "B1 terminal settled snapshot must advance to the new generation",
      );

      // Overlap cursor pagination while explicit POST is in flight and settles directly (200).
      explicitPhase = "post_settle";
      resolvePostInFlight = null;
      const postManualFlight = expH.refresh({ retry: true });
      await turn();
      await turn();
      assert.ok(resolvePostInFlight, "B1 expected explicit POST to be in flight");
      await expH.refresh({ after: `v1:${genB}:2` });
      assert.equal(expH.get()?.rows?.length, 4, "B1 page 2 appends while explicit POST in flight");
      resolvePostInFlight();
      await postManualFlight;
      await turn();
      assert.equal(expH.get()?.refreshing, false, "B1 in-flight POST settle must clear refreshing");
      assert.equal(expH.get()?.generation, genC, "B1 in-flight POST settle must commit genC");

      // Overlap cursor pagination while explicit POST fails (503) -> error must surface via controls.fail.
      explicitPhase = "post_fail";
      resolvePostInFlight = null;
      const failFlight = expH.refresh({ retry: true }).catch((err) => err);
      await turn();
      await turn();
      assert.ok(resolvePostInFlight, "B1 expected failing explicit POST to be in flight");
      await expH.refresh({ after: `v1:${genC}:2` });
      resolvePostInFlight();
      const caughtErr = await failFlight;
      await turn();
      assert.ok(
        caughtErr && typeof caughtErr.message === "string",
        "B1 failing explicit refresh still rejects its caller",
      );
      assert.equal(
        expH.freshness(),
        "stale",
        "B1 failing explicit refresh after pagination must transition freshness to stale",
      );
      assert.ok(
        expH.error(),
        "B1 failing explicit refresh after pagination must record the error via controls.fail",
      );
      expH.release();
    }

    // `mountCounterpart` with `{ view: "activity" }` -> `/pulse` and restore.
    const counterpartFetches = [];
    const prevFetch = sandbox.fetch;
    sandbox.fetch = async (url) => {
      const u = String(url);
      counterpartFetches.push(u);
      if (u.includes("view=activity")) {
        return makeResponse(200, {
          page: "/view/",
          counterpart: {
            provider: "github",
            label: "View on GitHub",
            url: "https://github.com/octo/demo/pulse",
          },
          reason: null,
        });
      }
      return makeResponse(200, {
        page: "/view/",
        counterpart: {
          provider: "github",
          label: "View on GitHub",
          url: "https://github.com/octo/demo",
        },
        reason: null,
      });
    };
    const corner = doc.createElement("span");
    corner.className = "view-header-end";
    corner.setAttribute("data-counterpart", "");
    await mb.mountCounterpart(corner, "/view/");
    const defaultHref = corner.querySelector(".counterpart-open")?.getAttribute("href") ?? null;
    await mb.mountCounterpart(corner, "/view/", { view: "activity" });
    const activityHref = corner.querySelector(".counterpart-open")?.getAttribute("href") ?? null;
    await mb.mountCounterpart(corner, "/view/");
    const restoredHref = corner.querySelector(".counterpart-open")?.getAttribute("href") ?? null;
    sandbox.fetch = prevFetch;

    steps.push({
      step: "shared projections, preferredView, view-header release link, and counterpart routing",
      preferredView,
      viewHeaderRelease: {
        descExternalHref: standingDesc.latestRelease?.href ?? null,
        htmlPointsToInAppFragment: standingHtml.includes('href="/view/#activity-releases"'),
        clickOpenedTarget: navOpens[0] ?? null,
      },
      updatesProjection: {
        afterInitialPoll,
        afterStaleRestart,
        afterPage2,
        bareRefreshSupersededLoadMore,
      },
      ghActivityProjection: ghActResult,
      ghReleasesProjection: {
        afterRelAuto,
        afterRelStale,
        afterRelPage2,
      },
      counterpart: {
        defaultHref,
        activityHref,
        restoredHref,
        requestedViewActivity: counterpartFetches.some((u) => u.includes("view=activity")),
      },
    });
  }

  // ── Step 3: Mounted `renderActivityView` full lifecycle ─────────────────
  {
    const previewPane = doc.createElement("div");
    previewPane.setAttribute("id", "preview-pane");
    const viewHeaderCorner = doc.createElement("div");
    viewHeaderCorner.className = "view-header-end";
    viewHeaderCorner.setAttribute("data-counterpart", "");
    const viewHeader = doc.createElement("div");
    viewHeader.className = "view-header";
    viewHeader.appendChild(viewHeaderCorner);
    const viewContainer = doc.createElement("div");
    viewContainer.className = "content-body folder-activity-host";
    viewContainer.setAttribute("data-active-view", "true");
    previewPane.append(viewHeader, viewContainer);
    doc.body.replaceChildren(previewPane);

    const apiRequests = [];
    const pinBodies = [];
    let ghRevision = "gh-act-rev-1";
    let ghActivityCalls = 0;
    let releaseNotesFetchesForV2 = 0;
    let delayNextPulseRefresh = false;
    let nextPulseEmptyBranches = false;

    const samplePaginatedReleasesPage1 = [
      ...sampleGhActivity().releases,
      ...Array.from({ length: 4 }, (_, idx) => ({
        type: "release",
        id: `RE_v1_${idx + 3}`,
        href: `https://github.com/octo/demo/releases/tag/v1.${idx + 3}.0`,
        tag_name: `v1.${idx + 3}.0`,
        title: `Version 1.${idx + 3}`,
        published_at: `2026-12-0${idx + 3}T10:00:00Z`,
        updated_at: `2026-12-0${idx + 3}T10:00:00Z`,
        is_prerelease: false,
        is_draft: false,
        has_notes: false,
        url: `https://github.com/octo/demo/releases/tag/v1.${idx + 3}.0`,
        actor: null,
      })),
    ];
    const samplePaginatedReleasesPage2 = [
      {
        type: "release",
        id: "RE_v1_0",
        href: "https://github.com/octo/demo/releases/tag/v1.0.0",
        tag_name: "v1.0.0",
        title: "Version 1.0",
        published_at: "2026-11-28T10:00:00Z",
        updated_at: "2026-11-28T10:00:00Z",
        is_prerelease: false,
        is_draft: false,
        has_notes: false,
        url: "https://github.com/octo/demo/releases/tag/v1.0.0",
        actor: null,
      },
    ];

    const mockFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      apiRequests.push(`${method} ${u}`);
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "pulse-act-1",
          scope: "default",
          window: "30d",
          progress: {
            state: "ready",
            commits_scanned: 250,
            truncated: false,
            covers_since: null,
            reason: null,
          },
          available: false,
          reason: "over_cap",
          total_commits: 250,
          cap: 200,
          commits: [],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        if (delayNextPulseRefresh) {
          delayNextPulseRefresh = false;
          await new Promise((r) => setTimeout(r, 15));
        }
        return makeResponse(
          200,
          nextPulseEmptyBranches ? samplePulse({ active_branches: [] }) : samplePulse(),
        );
      }
      if (u.startsWith("/api/updates/item")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "upd-gen-1",
          item: sampleUpdatesPage1().rows[1],
          member_summaries: [
            {
              type: "commit",
              id: COMMIT_1,
              href: `/commit/${COMMIT_1}`,
              title: "feat(activity): add feed pagination",
              updated_at: "2026-12-20T15:00:00Z",
              actor: { name: "Alice Octocat", login: "OctoAlice" },
            },
            {
              type: "commit",
              id: COMMIT_2,
              href: `/commit/${COMMIT_2}`,
              title: "feat(activity): add cadence click filter",
              updated_at: "2026-12-20T14:00:00Z",
              actor: { name: "Alice Octocat", login: "OctoAlice" },
            },
          ],
        });
      }
      if (u.startsWith("/api/updates")) {
        if (u.includes("after=cursor-p2")) {
          return makeResponse(200, sampleUpdatesPage2());
        }
        if (u.includes("bucket_start=")) {
          return makeResponse(
            200,
            sampleUpdatesPage1({
              rows: [sampleUpdatesPage1().rows[0]],
              next_after: null,
            }),
          );
        }
        if (u.includes("actor=gh%3AOctoAlice")) {
          return makeResponse(
            200,
            sampleUpdatesPage1({
              rows: [sampleUpdatesPage1().rows[0], sampleUpdatesPage1().rows[1]],
              next_after: null,
            }),
          );
        }
        return makeResponse(200, sampleUpdatesPage1());
      }
      if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
        return makeResponse(200, {
          refresh: "not_due",
          releases: {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: ghRevision,
            generation: "0123456789abcdef",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: samplePaginatedReleasesPage1,
            next_after: "v1:0123456789abcdef:6",
            complete: true,
            truncated: false,
            cached_count: 7,
            total_count: 7,
            limit: 6,
          },
        });
      }
      if (u.startsWith("/api/plugin/github/releases") && method === "GET") {
        if (u.includes("after=")) {
          return makeResponse(200, {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: ghRevision,
            generation: "0123456789abcdef",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: samplePaginatedReleasesPage2,
            next_after: null,
            complete: true,
            truncated: false,
            cached_count: 7,
            total_count: 7,
            limit: 6,
          });
        }
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          backing: "releases",
          revision: ghRevision,
          generation: "0123456789abcdef",
          refreshing: false,
          latest_release_id: "RE_v2",
          rows: samplePaginatedReleasesPage1,
          next_after: "v1:0123456789abcdef:6",
          complete: true,
          truncated: false,
          cached_count: 7,
          total_count: 7,
          limit: 6,
        });
      }
      if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
        ghRevision = "gh-act-rev-2";
        return makeResponse(200, {
          refresh: "not_due",
          activity: sampleGhActivity({ revision: ghRevision }),
        });
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        ghActivityCalls += 1;
        return makeResponse(200, sampleGhActivity({ revision: ghRevision }));
      }
      if (u.startsWith("/api/plugin/github/repo-metadata")) {
        return makeResponse(200, sampleRepoMetadata());
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          last_refresh: { outcome: "succeeded", at: "2026-12-20T15:55:00Z" },
          attributions_by_git_id: {
            "git:aaaaaaaaaaaa": "OctoAlice",
            "git:bbbbbbbbbbbb": "OctoAlice",
          },
          attributions_by_oid: {},
          profiles: {
            OctoAlice: {
              login: "OctoAlice",
              name: "Alice Octocat",
              avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
              is_bot: false,
              stale: false,
            },
          },
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      if (u.startsWith("/api/plugin/github/release-markdown")) {
        if (u.includes("id=RE_v2_rc1")) {
          return makeResponse(422, { code: "render_failed", error: "Could not render." });
        }
        releaseNotesFetchesForV2 += 1;
        return makeResponse(200, {
          release_id: "RE_v2",
          tag_name: "v2.0.0",
          revision: ghRevision,
          truncated: false,
          html:
            ghRevision === "gh-act-rev-2"
              ? "<p><strong>Release 2.0 (rev 2)</strong> refreshed.</p>"
              : "<p><strong>Release 2.0</strong> is ready.</p>",
          assets: null,
        });
      }
      if (u === "/api/source/pin" && method === "POST") {
        pinBodies.push(JSON.parse(init.body));
        return makeResponse(200, { changed: true });
      }
      if (u.startsWith("/api/source/refs?kind=branch")) {
        return makeResponse(200, {
          kind: "branch",
          query: "",
          refs: [
            {
              name: "main",
              ref: "refs/heads/main",
              commit: COMMIT_1,
              committed_at: 1797784200.0,
              default: true,
              checked_out: true,
              current: false,
            },
            {
              name: "feat/activity",
              ref: "refs/heads/feat/activity",
              commit: COMMIT_2,
              committed_at: 1797775200.0,
              default: false,
              checked_out: false,
              current: false,
              pulls: [
                { number: 52, title: "feat: Add Activity tab", state: "open" },
                { number: 49, title: "fix: Older draft PR", state: "merged" },
              ],
              pulls_total: 2,
            },
          ],
        });
      }
      if (u.startsWith("/api/source/refs?kind=tag")) {
        return makeResponse(200, {
          kind: "tag",
          query: "",
          refs: [
            {
              name: "v2.0.0",
              ref: "refs/tags/v2.0.0",
              commit: COMMIT_1,
              committed_at: 1797768000.0,
              default: false,
              checked_out: false,
              current: false,
            },
          ],
        });
      }
      throw new Error(`Unexpected Step 3 fetch ${method} ${u}`);
    };

    const liveStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-act-1", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(liveStore, {
      fetch: mockFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });

    const counterpartCalls = [];
    let notifyActive = null;
    const liveMb = {
      ...mb,
      objects: liveStore,
      filterControls: fc,
      sanitizeHtml: (html) => String(html),
      viewState: {
        subscribeActive(_el, fn) {
          notifyActive = fn;
          fn(true);
          return () => {
            notifyActive = null;
          };
        },
      },
      mountCounterpart(_corner, page, opts) {
        counterpartCalls.push({ page, view: opts?.view ?? "" });
        return Promise.resolve();
      },
    };

    const addBefore = windowAddCount;
    const removeBefore = windowRemoveCount;
    sandbox.location.hash = "#activity-releases";
    const handle = await activityView.renderActivityView(viewContainer, { path: "" }, liveMb, {
      fetch: mockFetch,
      nowMs: NOW_MS,
      useUtcDaySections: true,
    });
    await handle.ready;
    sandbox.location.hash = "";
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    const sheetInjected = doc.head
      .querySelectorAll("link")
      .some((el) =>
        String(el.href || el.getAttribute("href") || "").includes(
          "/builtin_plugins/folder/activity.css",
        ),
      );
    // A9 + A5: cold mount waits for git-pulse active_branches -> 0 branchless fetches, first GET uses repeatable ?branch=.
    const initialGhActivityGets = apiRequests.filter((r) =>
      r.startsWith("GET /api/plugin/github/activity"),
    );
    const coldBranchlessGhActivityCalls = initialGhActivityGets.filter(
      (r) => !r.includes("branch="),
    ).length;
    const firstGhActivityUrl = initialGhActivityGets[0] ?? null;
    const toolbarHasRefreshBtn = viewContainer
      .querySelectorAll(".folder-activity-toolbar button")
      .some((b) => b.textContent.trim().toLowerCase() === "refresh");
    const relSec = viewContainer.querySelector(".folder-activity-releases");
    assert.equal(
      relSec?.getAttribute("data-section"),
      "activity-releases",
      "expected data-section='activity-releases' instead of duplicate static DOM id",
    );
    assert.equal(relSec?.id || "", "", "releases section must not use static duplicate id");
    const relToggle = viewContainer.querySelector(
      ".folder-activity-releases .folder-activity-section-toggle",
    );
    const relBody = viewContainer.querySelector(
      ".folder-activity-releases .folder-activity-section-body",
    );
    assert.ok(
      relToggle?.getAttribute("aria-controls") &&
        relToggle.getAttribute("aria-controls") === relBody?.id,
      "releases disclosure trigger must wire aria-controls to its body id",
    );
    const refsSec = viewContainer.querySelector(".folder-activity-refs");
    assert.equal(
      refsSec?.getAttribute("data-section"),
      "activity-refs",
      "expected dedicated data-section='activity-refs' section",
    );
    const refsToggle = viewContainer.querySelector(
      ".folder-activity-refs .folder-activity-section-toggle",
    );
    const refsBody = viewContainer.querySelector(
      ".folder-activity-refs .folder-activity-section-body",
    );
    assert.ok(
      refsToggle?.getAttribute("aria-controls") &&
        refsToggle.getAttribute("aria-controls") === refsBody?.id,
      "branches & tags disclosure trigger must wire aria-controls to its body id",
    );
    assert.equal(
      viewContainer.querySelectorAll(".folder-activity-pin-btn").length,
      0,
      "ad-hoc View branch / View tag pin buttons must be deleted",
    );
    assert.equal(
      activityModel.describeActivityKind("merged").tone,
      "merged",
      "merged PR events must use the merged purple tone, never green/blue",
    );
    const releasesScrolled = (relSec?.scrollIntoViewCalls ?? 0) > 0;
    const weekdayBarsCount = viewContainer.querySelectorAll(".folder-activity-weekday-col").length;
    const initialSectionHeadings = viewContainer
      .querySelectorAll(".mb-object-section-heading")
      .map((el) => el.textContent.trim());

    // Band 2 Releases inline "Show all" + "Load more" pagination backed by `"github-releases"`.
    const releasesPreviewCount = viewContainer.querySelectorAll(
      ".folder-activity-release-item",
    ).length;
    const showAllReleasesBtn = viewContainer.querySelector(".folder-activity-releases-show-all");
    assert.ok(showAllReleasesBtn, "expected inline Show all releases button");
    showAllReleasesBtn.click();
    await turn();
    const releasesAfterShowAll = viewContainer.querySelectorAll(
      ".folder-activity-release-item",
    ).length;
    const loadMoreReleasesBtn = viewContainer.querySelector(".folder-activity-releases-load-more");
    assert.ok(loadMoreReleasesBtn, "expected inline Load more releases button");
    loadMoreReleasesBtn.click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const releasesAfterLoadMore = viewContainer.querySelectorAll(
      ".folder-activity-release-item",
    ).length;

    // Expand KPress release notes on v2.0.0 (inert HTML) and v2.0.0-rc.1 (plain fallback).
    const notesToggles = viewContainer.querySelectorAll(".folder-activity-release-notes-toggle");
    notesToggles[0].click();
    notesToggles[1].click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const releaseNotesArticle0 = viewContainer
      .querySelectorAll(".folder-activity-release-notes")[0]
      ?.querySelector("article.kpress-inert");
    const releaseNotesText1 =
      viewContainer.querySelectorAll(".folder-activity-release-notes")[1]?.textContent.trim() ?? "";

    // Band 3 standalone `mb.refChip(..., { menu: "inline" })` opens `.git-ref-menu` via
    // `plugin-sdk-views.js` delegation and posts `POST /api/source/pin` under `MetabrowserSourcePinGuard.hold`.
    const prevSandboxFetch = sandbox.fetch;
    sandbox.fetch = mockFetch;
    const holdBefore = sandbox.MetabrowserSourcePinGuard.holdCalls;
    const branchRefChipBtn = viewContainer.querySelector(
      ".folder-activity-branches-list button.git-ref[data-ref-menu]",
    );
    assert.ok(branchRefChipBtn, "expected standalone inline mb.refChip trigger on branch row");
    const tagRefChipBtn = viewContainer.querySelector(
      ".folder-activity-tags-list button.git-ref.git-ref-tag[data-ref-menu]",
    );
    assert.ok(tagRefChipBtn, "expected standalone inline mb.refChip trigger on tag row");
    // Review A (A2): inline ref chips must pass bare branch/tag `name` (never `refs/heads/...`
    // or `refs/tags/...`) so Copy Branch/Tag Name and Open on GitHub never double prefixes.
    const branchRefPayload = JSON.parse(branchRefChipBtn.getAttribute("data-ref-menu") || "{}");
    assert.equal(branchRefPayload.name, "main", "branch chip data-ref-menu.name must be bare name");
    assert.equal(branchRefPayload.ref, "refs/heads/main");
    const tagRefPayload = JSON.parse(tagRefChipBtn.getAttribute("data-ref-menu") || "{}");
    assert.equal(tagRefPayload.name, "v2.0.0", "tag chip data-ref-menu.name must be bare name");
    assert.equal(tagRefPayload.ref, "refs/tags/v2.0.0");

    const copiedRefNames = [];
    const prevNavigator = sandbox.navigator;
    const prevCheckoutRefCtx = sandbox.METABROWSER_CHECKOUT_REF_CONTEXT;
    const prevSourceCheckout = sandbox.METABROWSER_SOURCE_CHECKOUT;
    const prevSourcePin = sandbox.METABROWSER_SOURCE_PIN;
    sandbox.navigator = {
      clipboard: {
        async writeText(text) {
          copiedRefNames.push(String(text));
        },
      },
    };
    const addBeforeMenu = windowAddCount;
    const removeBeforeMenu = windowRemoveCount;
    branchRefChipBtn.click();
    await turn();
    const refMenuItems = doc.body
      .querySelectorAll(".git-ref-menu .menu-item")
      .map((el) => el.textContent.trim());
    const copyBranchItem = doc.body
      .querySelectorAll(".git-ref-menu .menu-item")
      .find((el) => el.textContent.includes("Copy Branch Name"));
    assert.ok(copyBranchItem, "expected Copy Branch Name inside inline ref dropdown menu");
    copyBranchItem.click();
    await turn();
    assert.equal(
      copiedRefNames[0],
      "main",
      "Copy Branch Name must copy bare 'main', not refs/heads/main",
    );
    const viewBranchItem = doc.body
      .querySelectorAll(".git-ref-menu .menu-item")
      .find((el) => el.textContent.includes("View This Branch"));
    assert.ok(viewBranchItem, "expected View This Branch inside inline ref dropdown menu");
    viewBranchItem.click();
    await turn();
    // Toggle the chip trigger again to close the inline ref menu cleanly so its AbortSignal tears down.
    branchRefChipBtn.click();
    await turn();

    // Verify Open on GitHub URL for an origin-backed branch and a mirror tag (zero doubled prefixes).
    sandbox.METABROWSER_CHECKOUT_REF_CONTEXT = {
      host: "github.com",
      owner: "octo",
      name: "demo",
      branch: "main",
      branch_on_origin: true,
    };
    branchRefChipBtn.click();
    await turn();
    const openBranchLink = doc.body.querySelector(".git-ref-menu a.menu-item[href]");
    assert.equal(
      openBranchLink?.getAttribute("href"),
      "https://github.com/octo/demo/tree/refs/heads/main",
      "Open on GitHub for branch must never double refs/heads/refs/heads/",
    );
    branchRefChipBtn.click();
    await turn();

    sandbox.METABROWSER_CHECKOUT_REF_CONTEXT = prevCheckoutRefCtx;
    sandbox.METABROWSER_SOURCE_CHECKOUT = null;
    sandbox.METABROWSER_SOURCE_PIN = "rev-init";
    const mirrorMarker = doc.createElement("div");
    mirrorMarker.className = "header-path";
    mirrorMarker.setAttribute("data-mirror-location", "true");
    doc.body.appendChild(mirrorMarker);
    tagRefChipBtn.click();
    await turn();
    const copyTagItem = doc.body
      .querySelectorAll(".git-ref-menu .menu-item")
      .find((el) => el.textContent.includes("Copy Tag Name"));
    assert.ok(copyTagItem, "expected Copy Tag Name inside inline tag dropdown menu");
    copyTagItem.click();
    await turn();
    assert.equal(
      copiedRefNames[1],
      "v2.0.0",
      "Copy Tag Name must copy bare 'v2.0.0', not refs/tags/v2.0.0",
    );
    const openTagLink = doc.body.querySelector(".git-ref-menu a.menu-item[href]");
    assert.equal(
      openTagLink?.getAttribute("href"),
      "https://github.com/octo/demo/tree/refs/tags/v2.0.0",
      "Open on GitHub for tag must never double refs/tags/refs/tags/",
    );
    tagRefChipBtn.click();
    await turn();
    mirrorMarker.remove();
    sandbox.METABROWSER_SOURCE_CHECKOUT = prevSourceCheckout;
    sandbox.METABROWSER_SOURCE_PIN = prevSourcePin;
    sandbox.navigator = prevNavigator;
    const menuListenersAdded = windowAddCount - addBeforeMenu;
    const menuListenersRemoved = windowRemoveCount - removeBeforeMenu;
    assert.equal(
      menuListenersAdded,
      menuListenersRemoved,
      "inline ref menu must clean up all window listeners on close",
    );
    // Keep the view's own window listener accounting scoped strictly to `renderActivityView`.
    windowAddCount -= menuListenersAdded;
    windowRemoveCount -= menuListenersRemoved;
    sandbox.fetch = prevSandboxFetch;
    const pinHoldDelta = sandbox.MetabrowserSourcePinGuard.holdCalls - holdBefore;

    const branchPullLine = viewContainer.querySelector(".folder-activity-ref-pull");
    const branchPullSummary = branchPullLine
      ? {
          href: branchPullLine.getAttribute("href"),
          title:
            branchPullLine.querySelector(".folder-activity-ref-pull-title")?.textContent.trim() ??
            null,
          number:
            branchPullLine.querySelector(".folder-activity-ref-pull-number")?.textContent.trim() ??
            null,
          more:
            branchPullLine.querySelector(".folder-activity-ref-pull-more")?.textContent.trim() ??
            null,
        }
      : null;
    const refsSectionSummary = {
      branchChips: viewContainer
        .querySelectorAll(".folder-activity-branches-list button.git-ref")
        .map((el) => el.textContent.trim()),
      tagChips: viewContainer
        .querySelectorAll(".folder-activity-tags-list button.git-ref.git-ref-tag")
        .map((el) => el.textContent.trim()),
      badges: viewContainer
        .querySelectorAll(".folder-activity-refs .source-ref-selector-badge")
        .map((el) => el.textContent.trim()),
      refMenuItems,
      branchPullSummary,
    };
    const feedPillSummary = {
      refChips: viewContainer
        .querySelectorAll(".folder-activity-feed .mb-object-item span.git-ref")
        .map((el) => el.textContent.trim()),
    };

    // Click clumped update disclosure button -> fetches `/api/updates/item` and reveals members.
    const disclosureBtn = viewContainer
      .querySelectorAll(".mb-object-disclosure")
      .find((btn) => !btn.hidden);
    assert.ok(disclosureBtn, "expected clumped update disclosure toggle");
    disclosureBtn.click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const revealedMembers = viewContainer
      .querySelectorAll(".folder-activity-child-title")
      .map((el) => el.textContent.trim());
    const revealedMemberActors = viewContainer
      .querySelectorAll(".folder-activity-child-actor")
      .map((el) => ({
        name: el.querySelector(".actor-name")?.textContent ?? null,
        login: el.querySelector(".pulse-digest-actor-login")?.textContent ?? null,
        avatar: el.querySelector("img")?.getAttribute("src") ?? null,
      }));
    const kpiStripUsesSharedPrimitive =
      Boolean(viewContainer.querySelector(".folder-activity-kpi-grid.pulse-kpi-strip")) &&
      viewContainer.querySelectorAll(".pulse-kpi.folder-activity-kpi").length >= 5;

    // Click `Load more` -> appends page 2 row (`Dec 9, 2026`).
    const rowsBeforeLoadMore = viewContainer.querySelectorAll(".mb-object-item").length;
    const loadMoreBtn = viewContainer.querySelector(".folder-activity-load-more");
    assert.ok(loadMoreBtn, "expected Load more button");
    loadMoreBtn.click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const rowsAfterLoadMore = viewContainer.querySelectorAll(".mb-object-item").length;

    // Click a cadence histogram bar -> narrows Band 3 with `bucket_start=` + shows clearable chip.
    const cadenceSlots = viewContainer.querySelectorAll(".folder-activity-cadence-slot");
    cadenceSlots[2].click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const narrowedRowCount = viewContainer.querySelectorAll(".mb-object-item").length;
    const bucketChipEl = viewContainer.querySelector(".folder-activity-bucket-chip");
    assert.equal(
      bucketChipEl?.getAttribute("data-active"),
      "true",
      "active bucket chip must use data-active='true'",
    );
    assert.equal(
      bucketChipEl?.classList.contains("active"),
      false,
      "active bucket chip must not use unstyled .chip.active",
    );
    const bucketChipText = bucketChipEl?.textContent.trim() ?? null;
    // Clear the bucket chip.
    bucketChipEl?.click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();

    // A4 + A9: Shell refresh (`1`) returns `true`, preserves avatar `<img>` identity, refreshes
    // `"updates"` exactly ONCE even when gh-activity settles before pulse, and reloads expanded
    // release notes cleanly on revision advance without re-entrant `notesSig` clobbering.
    const avatarBeforeRefresh = viewContainer.querySelector(".mb-object-item img");
    const updatesCallsBeforeRefresh = apiRequests.filter((r) =>
      r.startsWith("GET /api/updates?"),
    ).length;
    delayNextPulseRefresh = true;
    const refreshReturnedTrue = await handle.refresh();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const avatarAfterRefresh = viewContainer.querySelector(".mb-object-item img");
    const updatesCallsAfterRefresh = apiRequests.filter((r) =>
      r.startsWith("GET /api/updates?"),
    ).length;
    const releaseNotesRefreshedOnRev2 =
      viewContainer
        .querySelectorAll(".folder-activity-release-notes")[0]
        ?.textContent.includes("rev 2") ?? false;

    // A5: When active_branches becomes empty on refresh, tracked branches reset and omit `?branch=`.
    const ghGetsBeforeEmptyBranches = apiRequests.filter((r) =>
      r.startsWith("GET /api/plugin/github/activity"),
    ).length;
    nextPulseEmptyBranches = true;
    await handle.refresh();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    nextPulseEmptyBranches = false;
    const ghGetsAfterEmptyBranches = apiRequests
      .filter((r) => r.startsWith("GET /api/plugin/github/activity"))
      .slice(ghGetsBeforeEmptyBranches);
    const clearedBranchesQuery =
      ghGetsAfterEmptyBranches[ghGetsAfterEmptyBranches.length - 1] ?? null;

    // Live fragment handoff (`#activity&actor=gh%3AOctoAlice`) filters feed & shows clearable actor chip.
    sandbox.dispatchEvent(
      new globalThis.CustomEvent("metabrowser:navigation-fragment", {
        detail: { target: { path: "", fragment: "activity&actor=gh%3AOctoAlice" } },
      }),
    );
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const actorChipText =
      viewContainer.querySelector(".folder-activity-actor-chip")?.textContent.trim() ?? null;
    const actorFilteredRequest = apiRequests.some((r) => r.includes("actor=gh%3AOctoAlice"));

    // Deactivating restores Counterpart; re-activating reclaims; disposing restores & cleans up listeners.
    notifyActive?.(false);
    notifyActive?.(true);
    handle.dispose();
    const listenersAdded = windowAddCount - addBefore;
    const listenersLeaked = listenersAdded - (windowRemoveCount - removeBefore);

    // Review A (A5): At the cache cap (`backing === "releases"`, `complete === false`,
    // `truncated === true`, `next_after === null`), do NOT render a Load more trigger or call
    // `POST /api/plugin/github/releases-refresh`; render a calm muted cap caption and keep rows!
    {
      let capRefreshPostCount = 0;
      const capFetch = async (url, init = {}) => {
        const u = String(url);
        const method = init.method ?? "GET";
        if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
          capRefreshPostCount += 1;
          return makeResponse(200, { refresh: "not_due" });
        }
        if (u.startsWith("/api/plugin/github/releases") && method === "GET") {
          if (u.includes("after=")) {
            return makeResponse(200, {
              state: "current",
              reason: null,
              freshness: "current",
              backing: "releases",
              revision: "rel-cap-rev",
              generation: "cap0000000000001",
              refreshing: false,
              latest_release_id: "RE_v2",
              rows: samplePaginatedReleasesPage2,
              next_after: null,
              complete: false,
              truncated: true,
              cached_count: 7,
              total_count: 1200,
              limit: 6,
            });
          }
          return makeResponse(200, {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: "rel-cap-rev",
            generation: "cap0000000000001",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: samplePaginatedReleasesPage1,
            next_after: "v1:cap0000000000001:6",
            complete: false,
            truncated: true,
            cached_count: 7,
            total_count: 1200,
            limit: 6,
          });
        }
        return mockFetch(url, init);
      };
      const capStore = attachRealMountList(
        storeApi.createObjectStore({
          getScope: () => ({ revision: "rev-act-cap", repository: "github.com/octo/demo" }),
        }),
      );
      storeApi.registerPulseProjections(capStore, {
        fetch: capFetch,
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });
      const capContainer = doc.createElement("div");
      const capMb = { ...mb, objects: capStore, filterControls: fc };
      const capHandle = await activityView.renderActivityView(capContainer, { path: "" }, capMb, {
        fetch: capFetch,
        nowMs: NOW_MS,
        useUtcDaySections: true,
      });
      await capHandle.ready;
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      const capShowAll = capContainer.querySelector(".folder-activity-releases-show-all");
      assert.ok(capShowAll, "A5 expected Show all button before expanding preview");
      capShowAll.click();
      await turn();
      const capLoadMore = capContainer.querySelector(".folder-activity-releases-load-more");
      assert.ok(capLoadMore, "A5 expected Load more while next_after cursor remains");
      capLoadMore.click();
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      assert.equal(
        capContainer.querySelectorAll(".folder-activity-release-item").length,
        7,
        "A5 must preserve all 7 loaded release rows at the cache cap",
      );
      assert.equal(
        capContainer.querySelector(".folder-activity-releases-load-more"),
        null,
        "A5 must NOT render a Load more trigger once truncated cache cap reaches next_after === null",
      );
      assert.equal(
        capContainer.querySelector(".folder-activity-releases-count")?.textContent.trim(),
        "Showing the latest 7 releases",
        "A5 must render calm muted cap caption at cache cap",
      );
      assert.equal(capRefreshPostCount, 0, "A5 must never POST releases-refresh at cache cap");
      capHandle.dispose();
    }

    // Local-only Git repo: zero GitHub requests, zero notices, offline tag fallback works.
    const prevCtx = sandbox.METABROWSER_REPOSITORY_CONTEXT;
    sandbox.METABROWSER_REPOSITORY_CONTEXT = null;
    const localRequests = [];
    const localFetch = async (url) => {
      const u = String(url);
      localRequests.push(u);
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "pulse-local-1",
          scope: "default",
          window: "30d",
          progress: {
            state: "ready",
            commits_scanned: 250,
            truncated: false,
            covers_since: null,
            reason: null,
          },
          available: false,
          reason: "over_cap",
          total_commits: 250,
          cap: 200,
          commits: [],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(200, samplePulse());
      }
      if (u.startsWith("/api/updates")) {
        return makeResponse(
          200,
          sampleUpdatesPage1({
            next_after: null,
            sources: [
              { id: "commits", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
              { id: "refs", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
            ],
            counts_by_kind: { commit: 3 },
            rows: [sampleUpdatesPage1().rows[1]],
          }),
        );
      }
      if (u.startsWith("/api/source/refs?kind=branch")) {
        return makeResponse(200, {
          kind: "branch",
          query: "",
          refs: [
            {
              name: "main",
              ref: "refs/heads/main",
              commit: COMMIT_1,
              committed_at: 1797784200.0,
              default: true,
              checked_out: true,
              current: false,
            },
          ],
        });
      }
      if (u.startsWith("/api/source/refs?kind=tag")) {
        return makeResponse(200, {
          kind: "tag",
          query: "",
          refs: [
            {
              name: "v0.9.0",
              ref: "refs/tags/v0.9.0",
              commit: COMMIT_3,
              committed_at: 1796083200.0,
              default: false,
              checked_out: false,
              current: false,
            },
          ],
        });
      }
      throw new Error(`Unexpected local fetch ${u}`);
    };
    const localStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-local-1", repository: "" }),
      }),
    );
    storeApi.registerPulseProjections(localStore, { fetch: localFetch });
    const localContainer = doc.createElement("div");
    const localMb = { ...mb, objects: localStore, filterControls: fc };
    const localHandle = await activityView.renderActivityView(
      localContainer,
      { path: "" },
      localMb,
      {
        fetch: localFetch,
        canPin: false,
        nowMs: NOW_MS,
        useUtcDaySections: true,
      },
    );
    await localHandle.ready;
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const localOnly = {
      githubCalls: localRequests.filter((u) => u.includes("/api/plugin/github/")).length,
      releasesHidden: localContainer.querySelector(".folder-activity-releases")?.hidden === true,
      branchChip:
        localContainer
          .querySelector(".folder-activity-branches-list button.git-ref")
          ?.textContent.trim() ?? null,
      tagChip:
        localContainer
          .querySelector(".folder-activity-tags-list button.git-ref.git-ref-tag")
          ?.textContent.trim() ?? null,
      tagHasAgeLabel: localContainer
        .querySelectorAll(".folder-activity-tags-list span.folder-activity-ref-age")
        .some(
          (el) =>
            /\bage-\w+/.test(el.className) &&
            Boolean(el.textContent.trim()) &&
            Boolean(el.getAttribute("data-tip-text")),
        ),
      tagCommitHref:
        localContainer
          .querySelector(".folder-activity-tags-list a.folder-activity-ref-sha")
          ?.getAttribute("href") ?? null,
      coverageSummary:
        localContainer.querySelector(".folder-activity-coverage")?.textContent.trim() ?? null,
      noticeCount: localContainer.querySelectorAll(".notice").length,
    };
    localHandle.dispose();
    sandbox.METABROWSER_REPOSITORY_CONTEXT = prevCtx;

    steps.push({
      step: "mounted activity view: 4 bands, paginated releases, two-column refs with inline menus, inert release notes, clumped disclosure, load more, cadence click, refresh, fragment handoff, local-only",
      sheetInjected,
      toolbarHasRefreshBtn,
      releasesScrolled,
      releasesPagination: {
        previewCount: releasesPreviewCount,
        afterShowAll: releasesAfterShowAll,
        afterLoadMore: releasesAfterLoadMore,
      },
      weekdayBarsCount,
      initialSectionHeadings,
      releaseNotes: {
        inertKpressRendered: Boolean(releaseNotesArticle0),
        plainExcerptFallback: releaseNotesText1,
        refreshedOnRev2: releaseNotesRefreshedOnRev2,
        fetchesForV2: releaseNotesFetchesForV2,
      },
      pin: {
        holdDelta: pinHoldDelta,
        postedRef: pinBodies[0]?.ref ?? null,
      },
      refsSectionSummary,
      feedPillSummary,
      clumpedDisclosure: {
        revealedMembers,
        revealedMemberActors,
      },
      kpiStripUsesSharedPrimitive,
      pagination: {
        rowsBeforeLoadMore,
        rowsAfterLoadMore,
      },
      cadenceFilter: {
        narrowedRowCount,
        bucketChipText,
        requestedBucketStart: apiRequests.some((r) => r.includes("bucket_start=")),
      },
      refresh: {
        returnedTrue: refreshReturnedTrue,
        avatarImgPreserved:
          Boolean(avatarBeforeRefresh) && avatarBeforeRefresh === avatarAfterRefresh,
        updatesCallsDeltaDuringRefresh: updatesCallsAfterRefresh - updatesCallsBeforeRefresh,
      },
      branchQueryLifecycle: {
        coldBranchlessGhActivityCalls,
        firstGhActivityUrl,
        clearedBranchesQuery,
      },
      actorHandoff: {
        actorChipText,
        actorFilteredRequest,
      },
      counterpartCalls,
      listenersAdded,
      listenersLeaked,
      ghActivityCalled: ghActivityCalls >= 1,
      localOnly,
    });
  }

  // ── Step 4: Overview `repo.pulse` shared `updates` upgrade & `Contributors` -> `Activity` handoff ──
  {
    let updatesGetCount = 0;
    const sharedStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-shared-1", repository: "github.com/octo/demo" }),
      }),
    );
    const sharedFetch = async (url) => {
      const u = String(url);
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "pulse-shared-1",
          scope: "default",
          window: "all",
          progress: {
            state: "ready",
            commits_scanned: 250,
            truncated: false,
            covers_since: null,
            reason: null,
          },
          available: false,
          reason: "over_cap",
          total_commits: 250,
          cap: 200,
          commits: [],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(200, samplePulse());
      }
      if (u.startsWith("/api/updates")) {
        updatesGetCount += 1;
        return makeResponse(200, sampleUpdatesPage1());
      }
      if (u.startsWith("/api/plugin/github/repo-metadata")) {
        return makeResponse(200, sampleRepoMetadata());
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "absent",
          reason: "not_logged_in",
          freshness: "absent",
          refreshing: false,
          last_refresh: null,
          attributions_by_oid: {},
          attributions_by_git_id: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, sampleGhActivity());
      }
      if (u.startsWith("/api/plugin/github/releases")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          backing: "releases",
          revision: "gh-rel-s4",
          generation: "0123456789abcdef",
          refreshing: false,
          latest_release_id: "RE_v2",
          rows: sampleGhActivity().releases,
          next_after: null,
          complete: true,
          truncated: false,
          cached_count: 2,
          total_count: 2,
          limit: 20,
        });
      }
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      if (u.startsWith("/api/git/contributors")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "c-gen-1",
          scope: "default",
          window: "all",
          default_branch: "main",
          progress: { state: "ready", commits_scanned: 14, truncated: false },
          axis: {
            unit: "week",
            start: "2026-12-01T00:00:00Z",
            end: "2026-12-21T00:00:00Z",
            bucket_count: 3,
          },
          timeline: [4, 0, 10],
          total: 2,
          rows: [
            {
              type: "contributor",
              id: "git:aaaaaaaaaaaa",
              href: "/view/#contributor=git%3Aaaaaaaaaaaaa",
              title: "Alice",
              updated_at: "2026-12-20T16:30:00Z",
              actor: { name: "Alice", login: null, avatar_url: null, is_bot: false },
              commits: 10,
              coauthored: 0,
              share: 0.71,
              first_commit_at: "2026-12-01T00:00:00Z",
              last_commit_at: "2026-12-20T16:30:00Z",
              sample_oids: [COMMIT_1],
              sparkline: [4, 0, 6],
            },
            {
              type: "contributor",
              id: "git:bbbbbbbbbbbb",
              href: "/view/#contributor=git%3Abbbbbbbbbbbb",
              title: "Bob",
              updated_at: "2026-12-19T10:00:00Z",
              actor: { name: "Bob", login: null, avatar_url: null, is_bot: false },
              commits: 4,
              coauthored: 0,
              share: 0.29,
              first_commit_at: "2026-12-02T00:00:00Z",
              last_commit_at: "2026-12-19T10:00:00Z",
              sample_oids: [COMMIT_2],
              sparkline: [0, 0, 4],
            },
          ],
          next_after: null,
          complete: true,
          truncated: false,
        });
      }
      if (u.startsWith("/api/git/contributor")) {
        const id = new URL(`http://localhost${u}`).searchParams.get("id") || "git:aaaaaaaaaaaa";
        return makeResponse(200, {
          is_repo: true,
          contributor: {
            id,
            actor: {
              name: id.includes("aaa") ? "Alice" : "Bob",
              login: null,
              avatar_url: null,
              is_bot: false,
            },
            commits: id.includes("aaa") ? 10 : 4,
            coauthored: 0,
            share: id.includes("aaa") ? 0.71 : 0.29,
            first_commit_at: "2026-12-01T00:00:00Z",
            last_commit_at: "2026-12-20T16:30:00Z",
            identities: [],
          },
          areas: { items: [], truncated: false, commits_scanned: 0 },
          recent_commits: [],
        });
      }
      throw new Error(`Unexpected Step 4 fetch ${u}`);
    };
    storeApi.registerPulseProjections(sharedStore, { fetch: sharedFetch });

    const openedTargets = [];
    const sharedMb = {
      ...mb,
      objects: sharedStore,
      filterControls: fc,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
      navigation: {
        ...mb.navigation,
        open(target, opts) {
          openedTargets.push({ target, opts });
          return Promise.resolve();
        },
      },
    };

    // Mount Overview `repo.pulse`: verifies `Full activity` link, NO `.heading-tally` on Recent Activity,
    // shared `"updates"` rows, and clickable sparkline -> Activity (`Y`).
    const overviewEl = doc.createElement("div");
    const overviewHandle = pulsePanel.mountRepoPulsePanel(
      overviewEl,
      { path: "" },
      { root: true, isGithub: true },
      sharedMb,
      {},
    );
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    const fullActivityEl = overviewEl.querySelector(".repo-pulse-full-activity");
    const overviewReleasesCountLink = overviewEl.querySelector(".repo-pulse-count-releases");
    const overviewRailReleaseLink = overviewEl.querySelector(".repo-pulse-rail-release-link");
    const subheadings = overviewEl.querySelectorAll(".repo-pulse-col-heading");
    const recentHeadingHasTally = (subheadings[1]?.innerHTML ?? "").includes("heading-tally");
    const recentTitles = overviewEl
      .querySelectorAll(".repo-pulse-activity-title")
      .map((el) => el.textContent.trim());
    const recentRefChips = overviewEl
      .querySelectorAll(".repo-pulse-activity-row span.git-ref")
      .map((el) => el.textContent.trim());
    const sparklineEl = overviewEl.querySelector(".repo-pulse-sparkline");
    assert.ok(fullActivityEl && sparklineEl, "expected Full activity link and clickable sparkline");
    assert.equal(
      overviewReleasesCountLink?.getAttribute("href"),
      "/view/#activity-releases",
      "Overview Releases tally link must point to /view/#activity-releases",
    );
    assert.equal(
      overviewRailReleaseLink?.getAttribute("href"),
      "/view/#activity-releases",
      "Overview rail latest release link must point to /view/#activity-releases",
    );
    overviewReleasesCountLink?.click();
    overviewRailReleaseLink?.click();
    fullActivityEl.click();
    sparklineEl.click();

    // Switching Overview -> Activity on the SAME store reuses the warm `"updates"` projection (0 extra GET)!
    const updatesGetsBeforeActivity = updatesGetCount;
    const actEl = doc.createElement("div");
    const actHandle = await activityView.renderActivityView(actEl, { path: "" }, sharedMb, {
      fetch: sharedFetch,
      nowMs: NOW_MS,
      useUtcDaySections: true,
    });
    await actHandle.ready;
    await turn();
    const updatesGetsAfterActivity = updatesGetCount;
    actHandle.dispose();
    overviewHandle.dispose();

    // Mount `Contributors` (`C`) -> check `View all in Activity` button updates href on selection change & opens Activity.
    const contribEl = doc.createElement("div");
    const contribHandle = await contributorsView.renderContributorsView(
      contribEl,
      { path: "" },
      sharedMb,
    );
    await contribHandle.ready;
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const firstActivityLinkHref =
      contribEl.querySelector(".folder-contributors-activity-link")?.getAttribute("href") ?? null;
    // Switch selection to Bob -> `id` in `bodySig` updates the Activity handoff link!
    const contribRows = contribEl.querySelectorAll(".folder-contributors-row");
    assert.ok(contribRows.length >= 2, "expected at least 2 contributor rows");
    contribRows[1].click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const secondActivityLink = contribEl.querySelector(".folder-contributors-activity-link");
    const secondActivityLinkHref = secondActivityLink?.getAttribute("href") ?? null;
    secondActivityLink?.click();
    contribHandle.dispose();

    steps.push({
      step: "overview shared updates upgrade, clickable sparkline, zero-duplicate switch, and contributors -> activity handoff",
      overview: {
        fullActivityHref: fullActivityEl.getAttribute("href"),
        releasesCountHref: overviewReleasesCountLink?.getAttribute("href") ?? null,
        railReleaseHref: overviewRailReleaseLink?.getAttribute("href") ?? null,
        recentHeadingHasTally,
        recentTitles,
        recentRefChips,
        updatesGetsBeforeActivity,
        updatesGetsAfterActivity,
        zeroExtraUpdatesFetchOnSwitch: updatesGetsAfterActivity === updatesGetsBeforeActivity,
      },
      contributorsHandoff: {
        firstActivityLinkHref,
        secondActivityLinkHref,
      },
      openedTargets,
    });
  }

  // ── Step 5: 24h hourly continuity, multi-month bucket_step, and Activity timeline captions/ticks DOM ──
  {
    const sparse24hPulse = samplePulse({
      window: "24h",
      cadence: {
        unit: "hour",
        buckets: [
          {
            start: "2026-12-20T02:00:00Z",
            end: "2026-12-20T03:00:00Z",
            commits: 2,
            authors: 1,
          },
          {
            start: "2026-12-20T14:00:00Z",
            end: "2026-12-20T15:00:00Z",
            commits: 5,
            authors: 2,
          },
          {
            start: "2026-12-20T22:00:00Z",
            end: "2026-12-20T23:00:00Z",
            commits: 1,
            authors: 1,
          },
        ],
      },
    });
    const desc24h = activityModel.describeActivityView(
      sparse24hPulse,
      sampleUpdatesPage1(),
      null,
      null,
      null,
      {
        window: "24h",
        scope: "default",
        kindGroup: "all",
        actorFilter: null,
        activeBucket: null,
      },
      { isGithub: false, nowMs: NOW_MS },
    );
    const nonZero24h = desc24h.summary.cadence.buckets
      .filter((b) => b.commits > 0)
      .map((b) => ({ start: b.start, commits: b.commits, label: b.label, tooltip: b.tooltip }));

    const allQuarterPulse = samplePulse({
      window: "all",
      cadence: {
        unit: "month",
        bucket_step: 3,
        buckets: [
          { start: "2024-01-01T00:00:00Z", end: "2024-04-01T00:00:00Z", commits: 4, authors: 2 },
          { start: "2024-04-01T00:00:00Z", end: "2024-07-01T00:00:00Z", commits: 6, authors: 2 },
          { start: "2024-07-01T00:00:00Z", end: "2024-10-01T00:00:00Z", commits: 2, authors: 1 },
          { start: "2024-10-01T00:00:00Z", end: "2025-01-01T00:00:00Z", commits: 8, authors: 3 },
        ],
      },
    });
    const descQuarter = activityModel.describeActivityView(
      allQuarterPulse,
      sampleUpdatesPage1(),
      null,
      null,
      null,
      {
        window: "all",
        scope: "default",
        kindGroup: "all",
        actorFilter: null,
        activeBucket: null,
      },
      { isGithub: false, nowMs: NOW_MS },
    );

    // Review A (A2): live wire shape WITHOUT `bucket_step` infers 2-month and 3-month steps
    // cleanly from `[start, end)` timestamps before Layer 7 backend `bucket_step` arrives.
    const wireQuarterNoStep = samplePulse({
      window: "all",
      cadence: {
        unit: "month",
        buckets: [
          { start: "2024-01-01T00:00:00Z", end: "2024-04-01T00:00:00Z", commits: 4, authors: 2 },
          { start: "2024-04-01T00:00:00Z", end: "2024-07-01T00:00:00Z", commits: 6, authors: 2 },
          { start: "2024-07-01T00:00:00Z", end: "2024-10-01T00:00:00Z", commits: 2, authors: 1 },
          { start: "2024-10-01T00:00:00Z", end: "2025-01-01T00:00:00Z", commits: 8, authors: 3 },
        ],
      },
    });
    const descQuarterInferred = activityModel.describeActivityView(
      wireQuarterNoStep,
      sampleUpdatesPage1(),
      null,
      null,
      null,
      {
        window: "all",
        scope: "default",
        kindGroup: "all",
        actorFilter: null,
        activeBucket: null,
      },
      { isGithub: false, nowMs: NOW_MS },
    );
    assert.equal(
      descQuarterInferred.summary.cadence.bucketStep,
      3,
      "must infer quarter step from [start, end) without bucket_step",
    );
    assert.equal(descQuarterInferred.summary.cadence.caption, "Commits per quarter · All time");
    const wireTwoMonthNoStep = samplePulse({
      window: "all",
      cadence: {
        unit: "month",
        buckets: [
          { start: "2024-01-01T00:00:00Z", end: "2024-03-01T00:00:00Z", commits: 3, authors: 1 },
          { start: "2024-03-01T00:00:00Z", end: "2024-05-01T00:00:00Z", commits: 5, authors: 2 },
        ],
      },
    });
    const descTwoMonthInferred = activityModel.describeActivityView(
      wireTwoMonthNoStep,
      sampleUpdatesPage1(),
      null,
      null,
      null,
      {
        window: "all",
        scope: "default",
        kindGroup: "all",
        actorFilter: null,
        activeBucket: null,
      },
      { isGithub: false, nowMs: NOW_MS },
    );
    assert.equal(
      descTwoMonthInferred.summary.cadence.bucketStep,
      2,
      "must infer 2-month step from [start, end) without bucket_step",
    );
    assert.equal(descTwoMonthInferred.summary.cadence.caption, "Commits per 2 months · All time");

    // Review A (A1): wide/medium/narrow tick spacing enforces minimum fractional gap for
    // medium bucket counts (`count = 10, 11, 20`) so labels keep >= 95px clearance at 44rem.
    const mkMonthlyBuckets = (count, stepMonths = 1) =>
      Array.from({ length: count }, (_, i) => {
        const y1 = 2020 + Math.floor((i * stepMonths) / 12);
        const m1 = (i * stepMonths) % 12;
        const y2 = 2020 + Math.floor(((i + 1) * stepMonths) / 12);
        const m2 = ((i + 1) * stepMonths) % 12;
        return {
          start: new Date(Date.UTC(y1, m1, 1)).toISOString().replace(/\.\d{3}Z$/, "Z"),
          end: new Date(Date.UTC(y2, m2, 1)).toISOString().replace(/\.\d{3}Z$/, "Z"),
          commits: i + 1,
          authors: 1,
        };
      });
    for (const [count, stepMonths] of [
      [10, 1],
      [11, 1],
      [20, 3],
    ]) {
      const buckets = mkMonthlyBuckets(count, stepMonths);
      for (const [density, minGap] of [
        ["wide", 0.14],
        ["medium", 0.2],
        ["narrow", 0.3],
      ]) {
        const ticks = timelineMod.pickAxisTicks(buckets, {
          bucket: "month",
          density,
        });
        assert.ok(ticks.length >= 3, `expected >= 3 ${density} ticks for count=${count}`);
        assert.equal(ticks[0].index, 0);
        assert.equal(ticks[ticks.length - 1].index, count - 1);
        for (let i = 1; i < ticks.length; i += 1) {
          const gap = (ticks[i].positionPct - ticks[i - 1].positionPct) / 100;
          assert.ok(
            gap >= minGap - 1e-4,
            `count=${count} ${density} gap ${gap.toFixed(4)} < ${minGap} between ${ticks[i - 1].label} and ${ticks[i].label}`,
          );
        }
      }
    }

    // Review A (A3): skewed/wide-span (>168h), non-monotonic, malformed, and multi-hour
    // hourly inputs stay bounded and intact without exploding or smashing bucket widths.
    const wideSpanHourly = [
      { start: "2026-12-01T00:00:00Z", end: "2026-12-01T01:00:00Z", commits: 1, authors: 1 },
      { start: "2026-12-20T22:00:00Z", end: "2026-12-20T23:00:00Z", commits: 2, authors: 1 },
    ];
    assert.equal(
      timelineMod.normalizeHourlyBuckets(wideSpanHourly),
      wideSpanHourly,
      "normalizeHourlyBuckets must return >168h wide-span input unchanged",
    );
    const nonMonotonicHourly = [
      { start: "2026-12-20T14:00:00Z", end: "2026-12-20T15:00:00Z", commits: 2, authors: 1 },
      { start: "2026-12-20T02:00:00Z", end: "2026-12-20T03:00:00Z", commits: 1, authors: 1 },
    ];
    assert.equal(
      timelineMod.normalizeHourlyBuckets(nonMonotonicHourly),
      nonMonotonicHourly,
      "normalizeHourlyBuckets must return non-monotonic input unchanged",
    );
    const malformedHourly = [
      { start: "2026-12-20T05:00:00Z", end: "2026-12-20T04:00:00Z", commits: 1, authors: 1 },
    ];
    assert.equal(
      timelineMod.normalizeHourlyBuckets(malformedHourly),
      malformedHourly,
      "normalizeHourlyBuckets must return malformed end<=start input unchanged",
    );
    const multiHourPulse = samplePulse({
      window: "24h",
      cadence: {
        unit: "hour",
        buckets: [
          { start: "2026-12-20T00:00:00Z", end: "2026-12-20T02:00:00Z", commits: 3, authors: 1 },
          { start: "2026-12-20T02:00:00Z", end: "2026-12-20T04:00:00Z", commits: 5, authors: 2 },
          { start: "2026-12-20T04:00:00Z", end: "2026-12-20T06:00:00Z", commits: 1, authors: 1 },
        ],
      },
    });
    const descMultiHour = activityModel.describeActivityView(
      multiHourPulse,
      sampleUpdatesPage1(),
      null,
      null,
      null,
      {
        window: "24h",
        scope: "default",
        kindGroup: "all",
        actorFilter: null,
        activeBucket: null,
      },
      { isGithub: false, nowMs: NOW_MS },
    );
    assert.equal(
      descMultiHour.summary.cadence.bucketStep,
      2,
      "2-hour buckets without bucket_step must infer bucketStep=2 before hourly expansion",
    );
    assert.equal(
      descMultiHour.summary.cadence.buckets.length,
      3,
      "multi-hour buckets must stay intact without 1-hour expansion",
    );
    assert.equal(descMultiHour.summary.cadence.caption, "Commits per 2 hours · Last 24h (UTC)");
    const wideSpanPulse = samplePulse({
      window: "24h",
      cadence: { unit: "hour", buckets: wideSpanHourly },
    });
    const descWideSpan = activityModel.describeActivityView(
      wideSpanPulse,
      sampleUpdatesPage1(),
      null,
      null,
      null,
      {
        window: "24h",
        scope: "default",
        kindGroup: "all",
        actorFilter: null,
        activeBucket: null,
      },
      { isGithub: false, nowMs: NOW_MS },
    );
    assert.equal(
      descWideSpan.summary.cadence.buckets.length,
      2,
      "wide-span >168h hourly pulse must remain bounded to raw buckets",
    );

    // Mount Activity view and verify captions + responsive ticks render cleanly in DOM.
    const fetch24 = async (url) => {
      const u = String(url);
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "pulse-24h-1",
          scope: "default",
          window: "24h",
          progress: {
            state: "ready",
            commits_scanned: 250,
            truncated: false,
            covers_since: null,
            reason: null,
          },
          available: false,
          reason: "over_cap",
          total_commits: 250,
          cap: 200,
          commits: [],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(200, sparse24hPulse);
      }
      if (u.startsWith("/api/updates")) {
        return makeResponse(200, sampleUpdatesPage1({ next_after: null }));
      }
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      return makeResponse(404, {});
    };
    const tlStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-act-tl", repository: "" }),
      }),
    );
    storeApi.registerPulseProjections(tlStore, {
      fetch: fetch24,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    let triggerWindowChange = null;
    const baseFc = fc ?? mb.filterControls;
    const tlMb = {
      ...mb,
      objects: tlStore,
      filterControls: {
        ...baseFc,
        bind(rootEl, handlers) {
          if (rootEl.classList?.contains?.("folder-activity-toolbar")) {
            triggerWindowChange = handlers.onChange ?? null;
          }
          return baseFc ? baseFc.bind(rootEl, handlers) : () => {};
        },
      },
      navigation: {
        ...mb.navigation,
        current: () => ({ path: "", fragment: "activity" }),
        open: async () => {},
        openRoute: () => true,
      },
    };
    const el = doc.createElement("div");
    doc.body.append(el);
    const handle = await activityView.renderActivityView(el, { path: "" }, tlMb, {
      isGithub: false,
      fetch: fetch24,
      nowMs: NOW_MS,
      useUtcDaySections: true,
    });
    await handle.ready;
    assert.ok(triggerWindowChange, "expected Activity toolbar filterControls handler");
    triggerWindowChange("activity-window", "24h", "one");
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const actDom = {
      cadenceCaption:
        el.querySelector(".folder-activity-cadence-caption")?.textContent?.trim() ?? null,
      weekdayCaption:
        el.querySelector(".folder-activity-weekday-caption")?.textContent?.trim() ?? null,
      slotCount: el.querySelectorAll(".folder-activity-cadence-slot").length,
      tickCount: el.querySelectorAll(".folder-activity-axis-labels .pulse-timeline-tick").length,
      firstTickLabel:
        el.querySelector(".folder-activity-axis-labels .pulse-timeline-tick")?.textContent ?? null,
    };
    handle.dispose();
    el.remove();

    steps.push({
      step: "timeline axes: 24h hourly continuity & UTC ticks, multi-month bucket_step, and Activity DOM captions",
      h24: {
        bucketCount: desc24h.summary.cadence.buckets.length,
        caption: desc24h.summary.cadence.caption,
        weekdayCaption: desc24h.summary.weekdays.caption,
        tickCounts: {
          narrow: desc24h.summary.cadence.ticks.narrow.length,
          medium: desc24h.summary.cadence.ticks.medium.length,
          wide: desc24h.summary.cadence.ticks.wide.length,
        },
        mediumLabels: desc24h.summary.cadence.ticks.medium.map((t) => t.label),
        nonZero24h,
      },
      quarter: {
        bucketStep: descQuarter.summary.cadence.bucketStep,
        caption: descQuarter.summary.cadence.caption,
        firstTooltip: descQuarter.summary.cadence.buckets[0]?.tooltip ?? null,
      },
      actDom,
    });
  }

  // ── Step 6: Activity identity normalization & deduplicated KPI contributor totals ──
  {
    const aliasGhSnap = {
      state: "current",
      attributions_by_git_id: {
        "git:aaaaaaaaaaaa": "OctoAlice",
        "git:bbbbbbbbbbbb": "OctoAlice",
      },
      attributions_by_oid: {},
      profiles: {
        OctoAlice: {
          login: "OctoAlice",
          name: "Alice Octocat",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
          is_bot: false,
        },
      },
    };
    const pulseWithAliases = samplePulse({
      totals: {
        ...samplePulse().totals,
        contributors_window: 3,
        contributors_total: 8,
      },
      top_contributors: [
        {
          id: "git:aaaaaaaaaaaa",
          actor: { name: "Alice Work" },
          commits: 6,
          last_commit_at: "2026-12-20T16:30:00Z",
        },
        {
          id: "git:bbbbbbbbbbbb",
          actor: { name: "Alice Home" },
          commits: 4,
          last_commit_at: "2026-12-19T12:00:00Z",
        },
        {
          id: "git:cccccccccccc",
          actor: { name: "Bob Local" },
          commits: 2,
          last_commit_at: "2026-12-18T12:00:00Z",
        },
      ],
    });
    const dedupedActDesc = activityModel.describeActivityView(
      pulseWithAliases,
      sampleUpdatesPage1(),
      sampleGhActivity(),
      sampleRepoMetadata(),
      null,
      {
        window: "30d",
        scope: "default",
        kindGroup: "all",
        actorFilter: "git:bbbbbbbbbbbb",
        activeBucket: null,
      },
      { isGithub: true, githubContributorsSnapshot: aliasGhSnap },
    );
    const normalizedFeedRow = activityModel.describeFeedRow(
      {
        type: "event",
        id: "ev-local-commit",
        href: `/commit/${COMMIT_1}`,
        title: "fix: normalize author",
        updated_at: "2026-12-20T16:30:00Z",
        kind: "commit",
        subject: { type: "commit", id: COMMIT_1 },
        actor: { name: "alice-laptop", contributor_id: "git:bbbbbbbbbbbb" },
      },
      { githubContributorsSnapshot: aliasGhSnap },
    );

    // A6: open clumped commit disclosures subscribe to `githubContributorsHandle`, repaint live
    // when canonical identities arrive, and unsubscribe cleanly on close AND view disposal.
    const clumpDoc = createMiniDocument("git");
    const clumpContainer = clumpDoc.createElement("div");
    let clumpGhContribValue = {
      state: "absent",
      reason: null,
      freshness: "absent",
      refreshing: false,
      attributions_by_git_id: {},
      attributions_by_oid: {},
      profiles: {},
      pulls_by_login: {},
      pulls_limited: false,
      recent_pulls: [],
    };
    const clumpContribListeners = new Set();
    let clumpContribReleased = 0;
    const clumpMockFetch = async (url) => {
      const u = String(url);
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(200, samplePulse());
      }
      if (u.startsWith("/api/updates/item")) {
        return makeResponse(200, {
          is_repo: true,
          member_summaries: [
            {
              id: `ev-clump-${COMMIT_1}`,
              kind: "commit",
              title: "fix: normalize clumped commit author",
              href: `/commit/${COMMIT_1}`,
              updated_at: "2026-12-20T16:30:00Z",
              actor: { name: "alice-laptop", contributor_id: "git:bbbbbbbbbbbb" },
              detail: { sha: COMMIT_1 },
            },
          ],
        });
      }
      if (u.startsWith("/api/updates")) {
        return makeResponse(200, sampleUpdatesPage1());
      }
      if (u.startsWith("/api/plugin/github/releases")) {
        return makeResponse(200, {
          state: "current",
          revision: "clump-rel-1",
          refreshing: false,
          releases: [],
          has_more: false,
          next_after: null,
          complete: true,
          truncated: false,
          cached_count: 0,
          total_count: 0,
          limit: 6,
        });
      }
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, sampleGhActivity());
      }
      if (u.startsWith("/api/plugin/github/repo-metadata")) {
        return makeResponse(200, sampleRepoMetadata());
      }
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { kind: "branch", query: "", refs: [] });
      }
      return makeResponse(404, {});
    };

    const clumpStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-clump-1", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(clumpStore, {
      fetch: clumpMockFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const origClumpProjection = clumpStore.projection.bind(clumpStore);
    clumpStore.projection = (ref) => {
      if (ref?.name === "github-contributors") {
        return {
          ref,
          get: () => clumpGhContribValue,
          freshness: () => "current",
          error: () => null,
          refresh: async () => clumpGhContribValue,
          subscribe(fn) {
            clumpContribListeners.add(fn);
            return () => {
              clumpContribListeners.delete(fn);
            };
          },
          release() {
            clumpContribReleased += 1;
          },
        };
      }
      return origClumpProjection(ref);
    };
    const clumpMb = {
      ...mb,
      objects: clumpStore,
      filterControls: fc,
      sanitizeHtml: (html) => String(html),
      viewState: {
        subscribeActive(_el, fn) {
          fn(true);
          return () => {};
        },
      },
      mountCounterpart: () => Promise.resolve(),
    };
    sandbox.METABROWSER_REPOSITORY_CONTEXT = {
      host: "github.com",
      owner: "octo",
      name: "demo",
      served_prefix: "",
      branch: "main",
      revision: COMMIT_1,
    };
    const clumpHandle = await activityView.renderActivityView(
      clumpContainer,
      { path: "" },
      clumpMb,
      {
        fetch: clumpMockFetch,
        nowMs: NOW_MS,
        useUtcDaySections: true,
      },
    );
    await clumpHandle.ready;
    await new Promise((r) => setTimeout(r, 25));
    await turn();

    const listenersBeforeExpand = clumpContribListeners.size;
    const clumpDisclosureBtn = clumpContainer
      .querySelectorAll(".mb-object-disclosure")
      .find((btn) => !btn.hidden);
    assert.ok(clumpDisclosureBtn, "expected clumped disclosure toggle in A6 test");
    clumpDisclosureBtn.click();
    await new Promise((r) => setTimeout(r, 25));
    await turn();

    const listenersWhileOpen = clumpContribListeners.size;
    const readChildActor = () => {
      const wrap = clumpContainer.querySelector(".folder-activity-child-actor");
      return {
        name: wrap?.querySelector(".actor-name")?.textContent.trim() || null,
        login: wrap?.querySelector(".pulse-digest-actor-login")?.textContent.trim() || null,
        avatar: wrap?.querySelector("img")?.getAttribute("src") ?? null,
      };
    };
    const childActorBeforeHydration = readChildActor();

    // Hydrate github-contributors while the clumped disclosure is open -> repaints live!
    clumpGhContribValue = aliasGhSnap;
    for (const fn of [...clumpContribListeners]) {
      fn();
    }
    await turn();
    const childActorAfterHydration = readChildActor();

    // Closing the disclosure unsubscribes its contributor listener cleanly.
    clumpDisclosureBtn.click();
    await turn();
    const listenersAfterClose = clumpContribListeners.size;

    // Reopen disclosure and dispose the whole view -> zero leaked subscriptions.
    clumpDisclosureBtn.click();
    await new Promise((r) => setTimeout(r, 25));
    await turn();
    const listenersAfterReopen = clumpContribListeners.size;
    clumpHandle.dispose();
    const listenersAfterDispose = clumpContribListeners.size;

    assert.equal(listenersBeforeExpand, 1);
    assert.equal(listenersWhileOpen, 2);
    assert.equal(childActorBeforeHydration.name, "alice-laptop");
    assert.equal(childActorAfterHydration.name, "Alice Octocat");
    assert.equal(childActorAfterHydration.login, "@OctoAlice");
    assert.equal(listenersAfterClose, 1);
    assert.equal(listenersAfterReopen, 2);
    assert.equal(listenersAfterDispose, 0);
    assert.equal(clumpContribReleased, 1);

    steps.push({
      step: "activity identity normalization: deduplicated KPI contributor totals and normalized feed/filter actors",
      dedupedContributors: dedupedActDesc.summary.contributors,
      resolvedAliasActorFilterLabel: dedupedActDesc.actorLabel,
      normalizedFeedRowActor: {
        name: normalizedFeedRow.actorName,
        login: normalizedFeedRow.actorLogin,
        avatarUrl: normalizedFeedRow.avatarUrl,
      },
      clumpedDisclosureLiveIdentity: {
        before: childActorBeforeHydration,
        after: childActorAfterHydration,
        listeners: {
          beforeExpand: listenersBeforeExpand,
          whileOpen: listenersWhileOpen,
          afterClose: listenersAfterClose,
          afterReopen: listenersAfterReopen,
          afterDispose: listenersAfterDispose,
        },
      },
    });
  }

  // ── Step 7: Stacked per-commit bars on Activity with PR #N & Stack #S hierarchy, toggle, local fallback, and degradation ──
  {
    const OID_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const OID_B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    const OID_MERGE_HEAD = "cccccccccccccccccccccccccccccccccccccccc";
    const OID_MERGE = "dddddddddddddddddddddddddddddddddddddddd";
    const OID_BIN = "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee";
    const OID_LOCAL = "ffffffffffffffffffffffffffffffffffffffff";

    const commitBarsPayload = {
      is_repo: true,
      generation: "act-bars-1",
      scope: "default",
      window: "30d",
      default_branch: "main",
      shallow: false,
      progress: {
        state: "ready",
        commits_scanned: 5,
        truncated: false,
        covers_since: null,
        reason: null,
      },
      available: true,
      reason: null,
      total_commits: 5,
      cap: 200,
      commits: [
        {
          oid: OID_A,
          short_oid: "aaaaaaa",
          authored_at: 1766000000,
          committed_at: 1766000000,
          subject: "feat: build chart engine",
          author_name: "Alice Work",
          contributor_id: "git:aaaaaaaaaaaa",
          is_bot: false,
          additions: 120,
          deletions: 30,
          files_changed: 3,
          is_merge: false,
          parent_count: 1,
          merge_parent_oid: null,
          pr_number: 51,
        },
        {
          oid: OID_B,
          short_oid: "bbbbbbb",
          authored_at: 1766086400,
          committed_at: 1766086400,
          subject: "test: add chart tests (#51)",
          author_name: "Alice Work",
          contributor_id: "git:aaaaaaaaaaaa",
          is_bot: false,
          additions: 80,
          deletions: 10,
          files_changed: 2,
          is_merge: false,
          parent_count: 1,
          merge_parent_oid: null,
          pr_number: 51,
        },
        {
          oid: OID_MERGE,
          short_oid: "ddddddd",
          authored_at: 1766172800,
          committed_at: 1766172800,
          subject: "Merge pull request #52 from octo/feat-activity",
          author_name: "Alice Work",
          contributor_id: "git:aaaaaaaaaaaa",
          is_bot: false,
          additions: 0,
          deletions: 0,
          files_changed: 0,
          is_merge: true,
          parent_count: 2,
          merge_parent_oid: OID_MERGE_HEAD,
          pr_number: 52,
        },
        {
          oid: OID_BIN,
          short_oid: "eeeeeee",
          authored_at: 1766259200,
          committed_at: 1766259200,
          subject: "assets: add icon sprite",
          author_name: "Bob Local",
          contributor_id: "git:bbbbbbbbbbbb",
          is_bot: false,
          additions: 0,
          deletions: 0,
          files_changed: 1,
          is_merge: false,
          parent_count: 1,
          merge_parent_oid: null,
          pr_number: null,
        },
        {
          oid: OID_LOCAL,
          short_oid: "fffffff",
          authored_at: 1766345600,
          committed_at: 1766345600,
          subject: "fix: standalone squash (#77)",
          author_name: "Bob Local",
          contributor_id: "git:bbbbbbbbbbbb",
          is_bot: false,
          additions: 14,
          deletions: 6,
          files_changed: 1,
          is_merge: false,
          parent_count: 1,
          merge_parent_oid: null,
          pr_number: 77,
        },
      ],
    };

    const ghActWithGroups = sampleGhActivity({
      commit_groups: {
        available: true,
        stacks_available: true,
        truncated: false,
        pulls: [
          {
            number: 51,
            title: "Build stacked commit chart engine",
            state: "merged",
            href: "/pull/51",
            merged_at: "2025-12-18T12:00:00Z",
            head_oid: OID_B,
            merge_commit_oid: null,
            base_ref: "main",
            head_ref: "feat/commit-bars-1",
            stack_number: 7,
          },
          {
            number: 52,
            title: "Wire Activity commit bars",
            state: "merged",
            href: "/pull/52",
            merged_at: "2025-12-19T12:00:00Z",
            head_oid: OID_MERGE_HEAD,
            merge_commit_oid: OID_MERGE,
            base_ref: "feat/commit-bars-1",
            head_ref: "feat/commit-bars-2",
            stack_number: 7,
          },
        ],
        stacks: [
          {
            number: 7,
            title: "Stack #7",
            href: "/stack/7",
            base_ref: "main",
            open: false,
            pull_numbers: [51, 52],
          },
        ],
      },
    });

    const actBarsFetch = async (url) => {
      const u = String(url);
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, commitBarsPayload);
      }
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(200, samplePulse());
      }
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, ghActWithGroups);
      }
      if (u.startsWith("/api/plugin/github/repo-metadata")) {
        return makeResponse(200, sampleRepoMetadata());
      }
      if (u.startsWith("/api/plugin/github/releases")) {
        return makeResponse(200, {
          state: "current",
          backing: "none",
          rows: [],
          total_count: 0,
          cached_count: 0,
          complete: true,
          truncated: false,
          refreshing: false,
          next_after: null,
        });
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          attributions_by_git_id: { "git:aaaaaaaaaaaa": "OctoAlice" },
          attributions_by_oid: {},
          profiles: {
            OctoAlice: {
              login: "OctoAlice",
              name: "Alice Octocat",
              avatar_url: null,
              is_bot: false,
            },
          },
        });
      }
      if (u.startsWith("/api/updates")) {
        return makeResponse(200, sampleUpdatesPage1({ next_after: null }));
      }
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      return makeResponse(404, {});
    };

    const openedRoutes = [];
    let triggerChartMode = null;
    const baseFc = fc ?? mb.filterControls;
    const barsStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-act-bars", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(barsStore, {
      fetch: actBarsFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const barsMb = {
      ...mb,
      objects: barsStore,
      filterControls: {
        ...baseFc,
        bind(rootEl, handlers) {
          if (rootEl.classList?.contains?.("folder-activity-charts-grid")) {
            triggerChartMode = handlers.onChange ?? null;
          }
          return baseFc ? baseFc.bind(rootEl, handlers) : () => {};
        },
      },
      navigation: {
        ...mb.navigation,
        current: () => ({ path: "", fragment: "activity" }),
        open: async () => {},
        openRoute: (href) => {
          openedRoutes.push(href);
          return true;
        },
      },
    };
    const hostEl = doc.createElement("div");
    doc.body.append(hostEl);
    const actBarsHandle = await activityView.renderActivityView(hostEl, { path: "" }, barsMb, {
      isGithub: true,
      fetch: actBarsFetch,
      nowMs: NOW_MS,
      useUtcDaySections: true,
    });
    await actBarsHandle.ready;
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    const commitSlots = hostEl.querySelectorAll(".pulse-commit-bar-slot");
    const prBrackets = hostEl.querySelectorAll(".pulse-commit-bracket--pr");
    const stackBrackets = hostEl.querySelectorAll(".pulse-commit-bracket--stack");

    // Click commit bar, PR bracket, and Stack bracket to verify direct route navigation.
    commitSlots[0]?.click();
    prBrackets[0]?.click();
    stackBrackets[0]?.click();

    const githubStackedDom = {
      timelineMode:
        hostEl.querySelector(".folder-activity-timeline")?.getAttribute("data-timeline-mode") ??
        null,
      hasModeSwitcher: Boolean(hostEl.querySelector(".folder-activity-chart-controls")),
      caption:
        hostEl.querySelector(".folder-activity-cadence-caption")?.textContent?.trim() ?? null,
      barCount: commitSlots.length,
      addSegs: hostEl.querySelectorAll(".pulse-commit-seg-add").length,
      delSegs: hostEl.querySelectorAll(".pulse-commit-seg-del").length,
      mergeSegs: hostEl.querySelectorAll(".pulse-commit-seg-merge").length,
      emptySegs: hostEl.querySelectorAll(".pulse-commit-seg-empty").length,
      prBrackets: prBrackets.map((b) => ({
        tag: b.tagName,
        href: b.getAttribute("href"),
        text: b.textContent.trim(),
        gridColumn: b.style.getPropertyValue("grid-column"),
      })),
      stackBrackets: stackBrackets.map((b) => ({
        tag: b.tagName,
        href: b.getAttribute("href"),
        text: b.textContent.trim(),
        gridColumn: b.style.getPropertyValue("grid-column"),
      })),
      openedRoutes: [...openedRoutes],
    };

    // Switch to `By period` (`cadence`) mode -> bucketed histogram appears!
    assert.ok(triggerChartMode, "expected Activity chart mode switcher handler");
    triggerChartMode("activity-cadence-mode", "cadence", "one");
    await turn();
    const afterSwitchToPeriod = {
      timelineMode:
        hostEl.querySelector(".folder-activity-timeline")?.getAttribute("data-timeline-mode") ??
        null,
      bucketSlots: hostEl.querySelectorAll(".folder-activity-cadence-slot").length,
      stackedBars: hostEl.querySelectorAll(".pulse-commit-bar-slot").length,
    };

    // Switch back to `Per commit` (`commits`) mode -> stacked bars return cleanly!
    triggerChartMode("activity-cadence-mode", "commits", "one");
    await turn();
    const afterSwitchBackToCommits = {
      timelineMode:
        hostEl.querySelector(".folder-activity-timeline")?.getAttribute("data-timeline-mode") ??
        null,
      stackedBars: hostEl.querySelectorAll(".pulse-commit-bar-slot").length,
    };
    actBarsHandle.dispose();
    hostEl.remove();

    // Local-only Git repo with `(#77)` fallback: pull request #77 renders as non-link `<span>`, 0 GitHub calls.
    let localGhCalls = 0;
    const localBarsFetch = async (url) => {
      const u = String(url);
      if (u.includes("/api/plugin/github/")) {
        localGhCalls += 1;
        return makeResponse(404, {});
      }
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          ...commitBarsPayload,
          total_commits: 1,
          commits: [commitBarsPayload.commits[4]],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(
          200,
          samplePulse({
            totals: { ...samplePulse().totals, commits_window: 1, commits_default: 1 },
          }),
        );
      }
      if (u.startsWith("/api/updates")) {
        return makeResponse(200, sampleUpdatesPage1({ next_after: null }));
      }
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      return makeResponse(404, {});
    };
    const localBarsStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-loc-bars", repository: "" }),
      }),
    );
    storeApi.registerPulseProjections(localBarsStore, {
      fetch: localBarsFetch,
      gitPollIntervalMs: 5,
    });
    const localEl = doc.createElement("div");
    doc.body.append(localEl);
    const localBarsHandle = await activityView.renderActivityView(
      localEl,
      { path: "" },
      { ...mb, objects: localBarsStore },
      { isGithub: false, fetch: localBarsFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await localBarsHandle.ready;
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const localPrBrackets = localEl.querySelectorAll(".pulse-commit-bracket--pr");
    const localFallbackDom = {
      githubCalls: localGhCalls,
      barCount: localEl.querySelectorAll(".pulse-commit-bar-slot").length,
      prBracketTag: localPrBrackets[0]?.tagName ?? null,
      prBracketHref: localPrBrackets[0]?.getAttribute("href") ?? null,
      prBracketText: localPrBrackets[0]?.textContent?.trim() ?? null,
    };
    localBarsHandle.dispose();
    localEl.remove();

    // Shallow & over-cap Activity repos make 0 `/api/git/pulse/commits` requests and degrade cleanly.
    let skippedCommitBarCalls = 0;
    const shallowFetch = async (url) => {
      const u = String(url);
      if (u.startsWith("/api/git/pulse/commits")) {
        skippedCommitBarCalls += 1;
        return makeResponse(200, {
          is_repo: true,
          available: false,
          reason: "shallow",
          commits: [],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(
          200,
          samplePulse({ shallow: true, shallow_since: "2026-12-01T00:00:00Z" }),
        );
      }
      if (u.startsWith("/api/updates")) {
        return makeResponse(200, sampleUpdatesPage1({ next_after: null }));
      }
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      return makeResponse(404, {});
    };
    const shallowStore = attachRealMountList(
      storeApi.createObjectStore({ getScope: () => ({ revision: "rev-shallow", repository: "" }) }),
    );
    storeApi.registerPulseProjections(shallowStore, { fetch: shallowFetch, gitPollIntervalMs: 5 });
    const shallowEl = doc.createElement("div");
    doc.body.append(shallowEl);
    const shallowHandle = await activityView.renderActivityView(
      shallowEl,
      { path: "" },
      { ...mb, objects: shallowStore },
      { isGithub: false, fetch: shallowFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await shallowHandle.ready;
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const shallowDegraded = {
      commitBarCalls: skippedCommitBarCalls,
      hasModeSwitcher: Boolean(shallowEl.querySelector(".folder-activity-chart-controls")),
      bucketSlots: shallowEl.querySelectorAll(".folder-activity-cadence-slot").length,
      stackedBars: shallowEl.querySelectorAll(".pulse-commit-bar-slot").length,
      noticeCount: shallowEl.querySelectorAll(".notice").length,
    };
    shallowHandle.dispose();
    shallowEl.remove();

    steps.push({
      step: "stacked per-commit bars on Activity: PR #N & Stack #S hierarchy brackets, mode toggle, local-only fallback, and shallow degradation",
      githubStackedDom,
      afterSwitchToPeriod,
      afterSwitchBackToCommits,
      localFallbackDom,
      shallowDegraded,
    });
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
