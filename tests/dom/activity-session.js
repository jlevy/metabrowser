// Browserless session: streamlined `Activity` (`Y`) chronological feed folder view
// (`activity-view.js`), pure feed model (`activity-model.js`), Overview `Recent Activity`
// upgrade & shared `"updates"` projection reuse (`repo-pulse-panel.js`), `Contributors` ->
// `Activity` contributor filter handoff (`contributors-view.js`), shared `"updates"`
// projection pagination & staleness restart (`plugin-sdk-views.js`), `object-list.js`
// (`mb.objects.mountList`), `preferredView`, and `mountCounterpart(..., { view: "activity" })`
// on exact production sources.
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
const overviewFile = path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/overview.js");
const pulsePanelFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js",
);
const contributorsViewFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/contributors-view.js",
);
const objectListFile = path.join(repoRoot, "src/metabrowser/static/object-list.js");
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
        // The list's skeletons, which a slow machine gets to see, are put in one by one.
        appendChild(child) {
          frag.childNodes.push(child);
          return child;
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
        scrollHeight: 2000,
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
          if (node._innerHTML.includes("data-chip-key")) {
            const openGroupRe = /<span([^>]*\bclass="[^"]*\bchip-group\b[^"]*"[^>]*)>/g;
            const spanTagRe = /<(\/?)span\b[^>]*>/g;
            const attrRe = /([a-zA-Z0-9_-]+)="([^"]*)"/g;
            const btnRe = /<button([^>]*)>([\s\S]*?)<\/button>/g;
            let matchedGroup = false;
            for (const gm of node._innerHTML.matchAll(openGroupRe)) {
              const bodyStart = gm.index + gm[0].length;
              spanTagRe.lastIndex = bodyStart;
              let depth = 1;
              let bodyEnd = -1;
              for (const tm of node._innerHTML.matchAll(spanTagRe)) {
                if (tm.index < bodyStart) {
                  continue;
                }
                depth += tm[1] === "/" ? -1 : 1;
                if (depth === 0) {
                  bodyEnd = tm.index;
                  break;
                }
              }
              if (bodyEnd < 0) {
                continue;
              }
              matchedGroup = true;
              const span = doc.createElement("span");
              for (const am of gm[1].matchAll(attrRe)) {
                span.setAttribute(am[1], am[2]);
              }
              for (const bm of node._innerHTML.slice(bodyStart, bodyEnd).matchAll(btnRe)) {
                const btn = doc.createElement("button");
                for (const am of bm[1].matchAll(attrRe)) {
                  btn.setAttribute(am[1], am[2]);
                }
                btn.textContent = bm[2].replace(/<[^>]+>/g, "");
                span.appendChild(btn);
              }
              node.appendChild(span);
            }
            if (!matchedGroup) {
              for (const bm of node._innerHTML.matchAll(btnRe)) {
                const btn = doc.createElement("button");
                for (const am of bm[1].matchAll(attrRe)) {
                  btn.setAttribute(am[1], am[2]);
                }
                btn.textContent = bm[2].replace(/<[^>]+>/g, "");
                node.appendChild(btn);
              }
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
    top_contributors: [],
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
        url: "https://github.com/octo/demo/releases/tag/v2.0.0",
        actor: {
          name: "Alice Octocat",
          login: "OctoAlice",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
      },
    ],
    releases_total: 1,
    branch_pulls: {},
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
    window: "all",
    scope: "default",
    grouped: true,
    anchored_now: 1766246399,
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
    raw_counts_by_kind: {
      commit: 6,
      merged: 2,
      "branch-created": 2,
      release: 1,
      "issue-opened": 1,
    },
    rows: [
      {
        type: "event",
        id: "ev-pull-52",
        href: "/pull/52",
        title: "Add Activity tab",
        updated_at: "2026-12-20T16:45:00Z",
        kind: "merged",
        tier: 1,
        verb: "merged",
        subject: { type: "pull-request", id: "52" },
        actor: {
          name: "Alice Octocat",
          login: "OctoAlice",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
        detail: { number: 52, base_ref: "main", comments_count: 3 },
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
        href: "/view/#pulse-releases",
        title: "Version 2.0",
        updated_at: "2026-12-19T12:00:00Z",
        kind: "release",
        tier: 1,
        verb: "published release",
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
    window: "all",
    scope: "default",
    grouped: true,
    anchored_now: 1766246399,
    complete: true,
    truncated: false,
    next_after: null,
    sources: sampleUpdatesPage1().sources,
    counts_by_kind: sampleUpdatesPage1().counts_by_kind,
    raw_counts_by_kind: sampleUpdatesPage1().raw_counts_by_kind,
    rows: [
      {
        type: "event",
        id: "ev-issue-9",
        href: "https://github.com/octo/demo/issues/9",
        title: "Keyboard focus on activity feed",
        updated_at: "2026-12-09T09:15:00Z",
        kind: "issue-opened",
        tier: 1,
        verb: "opened issue",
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
      assign() {},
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
      shownPin() {
        return "rev-init";
      },
      hasChanged() {
        return false;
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
  vm.runInContext(fs.readFileSync(filterControlsFile, "utf8"), sandbox, {
    filename: filterControlsFile,
  });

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
  const fc = mb.filterControls;
  sandbox.MetabrowserNavigationRoute.attachController({
    current() {
      return { path: "", fragment: "" };
    },
    open() {
      return Promise.resolve();
    },
  });
  const activityModel = await import(pathToFileURL(modelFile).href);
  const activityView = await import(pathToFileURL(viewFile).href);
  const overviewMod = await import(pathToFileURL(overviewFile).href);
  const pulsePanel = await import(pathToFileURL(pulsePanelFile).href);
  const contributorsView = await import(pathToFileURL(contributorsViewFile).href);
  const objectListMod = await import(pathToFileURL(objectListFile).href);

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
      actorAmp: activityModel.parseActivityFragment("activity&actor=gh%3AOctoAlice&window=7d"),
      actorQuery: activityModel.parseActivityFragment("activity?actor=git:aaaaaaaaaaaa&scope=all"),
      legacyReleases: activityModel.parseActivityFragment("#activity-releases"),
      legacyRefs: activityModel.parseActivityFragment("#activity-refs"),
      pulse: activityModel.parseActivityFragment("#pulse"),
      unrelated: activityModel.parseActivityFragment("contributor=gh:OctoAlice"),
    };
    const formattedFragments = {
      base: activityModel.formatActivityFragment({}),
      actor: activityModel.formatActivityFragment({ actor: "gh:OctoAlice" }),
    };

    const daySections = {
      live: activityModel.formatAgeGroupSection(
        { updated_at: "2026-12-20T17:59:30Z" },
        { nowMs: NOW_MS },
      ),
      pastHour: activityModel.formatAgeGroupSection(
        { updated_at: "2026-12-20T17:45:00Z" },
        { nowMs: NOW_MS },
      ),
      pastDay: activityModel.formatAgeGroupSection(
        { updated_at: "2026-12-20T10:00:00Z" },
        { nowMs: NOW_MS },
      ),
      pastWeek: activityModel.formatAgeGroupSection(
        { updated_at: "2026-12-18T12:00:00Z" },
        { nowMs: NOW_MS },
      ),
      pastMonth: activityModel.formatAgeGroupSection(
        { updated_at: "2026-12-09T09:15:00Z" },
        { nowMs: NOW_MS },
      ),
      older: activityModel.formatAgeGroupSection(
        { updated_at: "2026-10-01T00:00:00Z" },
        { nowMs: NOW_MS },
      ),
    };

    const forcePushKind = activityModel.describeActivityKind("force-push");
    const mergedKind = activityModel.describeActivityKind("merged");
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

    const enrichedGitActorWithName = activityModel.describeActivityView(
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
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: "git:aaaaaaaaaaaa" },
      { isGithub: true },
    );
    const enrichedGitActorLoginOnly = activityModel.describeActivityView(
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
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: "git:aaaaaaaaaaaa" },
      { isGithub: true },
    );

    const ghDesc = activityModel.describeActivityView(
      sampleUpdatesPage1(),
      sampleGhActivity(),
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null },
      { isGithub: true, formatInteger: mb.formatInteger, shortCommit: mb.shortCommit },
    );

    const offlineSignedOutDesc = activityModel.describeActivityView(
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
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null },
      { isGithub: true, formatInteger: mb.formatInteger },
    );

    const localNonGithubDesc = activityModel.describeActivityView(
      sampleUpdatesPage1({
        sources: [
          { id: "commits", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
          { id: "refs", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
        ],
      }),
      null,
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null },
      { isGithub: false, formatInteger: mb.formatInteger },
    );

    const rateLimitedGh = {
      state: "absent",
      reason: "rate_limited",
      refreshing: false,
      last_refresh: {
        outcome: "rate_limited",
        at: "2026-12-20T15:55:00Z",
        message: "GitHub API rate limit reached.",
      },
    };
    // Tier 1: healthy local Git feed rows already render -> suppress ambient rate-limit banner
    // inline and report degraded health to Cloud Status.
    const rateLimitedDesc = activityModel.describeActivityView(
      sampleUpdatesPage1(),
      rateLimitedGh,
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null },
      { isGithub: true },
    );
    // Tier 2: empty feed (zero rows to show) -> preserve honest inline notice with Retry.
    const rateLimitedEmptyDesc = activityModel.describeActivityView(
      sampleUpdatesPage1({ rows: [] }),
      rateLimitedGh,
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null },
      { isGithub: true },
    );

    // Saved data a newer Metabrowser wrote: the notice offers the page's one reset.
    const newerCacheDesc = activityModel.describeActivityView(
      sampleUpdatesPage1(),
      {
        state: "stale",
        reason: "newer_cache",
        refreshing: false,
        last_refresh: {
          outcome: "newer_cache",
          at: "2026-12-20T15:55:00Z",
          message: "catalog schema 9 is newer than this build",
        },
      },
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: null },
      { isGithub: true },
    );

    // GitHub activity held by the server (a core budget floor): nothing is on its way, so
    // the feed never says it refreshes, and the notice says why; in flight, it says so.
    const heldUpdates = {
      ...sampleUpdatesPage1(),
      sources: [
        { id: "commits", state: "ready", covers_since: null, reason: null },
        { id: "github-activity", state: "held", covers_since: null, reason: "budget_floor" },
      ],
    };
    const heldGhActivity = {
      state: "absent",
      reason: "not_cached",
      refreshing: false,
      last_refresh: null,
      hold: { reason: "budget_floor", retry_at: "2026-12-20T16:00:00Z" },
    };
    const heldUi = { window: "30d", scope: "default", kindGroup: "all", actorFilter: null };
    const heldDesc = activityModel.describeActivityView(heldUpdates, heldGhActivity, heldUi, {
      isGithub: true,
      githubInFlight: false,
    });
    const inFlightDesc = activityModel.describeActivityView(
      heldUpdates,
      { ...heldGhActivity, hold: null, refreshing: true },
      heldUi,
      { isGithub: true, githubInFlight: true },
    );

    // What the coverage bar says for each answer a source can give: a source nobody has
    // fetched, or that could not be read, leaves the feed empty of its rows.
    const source = (id, state, reason = null, coversSince = null) => ({
      id,
      state,
      covers_since: coversSince,
      reason,
    });
    const local = [source("commits", "ready"), source("refs", "ready")];
    const pulls = source("pull-requests", "ready", null, "2026-11-20T00:00:00Z");
    const coverageBar = {};
    for (const [said, sources, options] of [
      ["all read", [...local, source("issues", "ready"), source("github-activity", "ready")], {}],
      [
        "issues not fetched, the rest read",
        [...local, pulls, source("issues", "pending", "not_cached")],
        {},
      ],
      [
        "issues not read, the rest read",
        [...local, pulls, source("issues", "failed", "query_interrupted")],
        {},
      ],
      [
        "nothing of GitHub fetched, and nothing on its way",
        [
          ...local,
          source("pull-requests", "pending", "not_cached"),
          source("issues", "pending", "not_cached"),
          source("github-activity", "held", "budget_floor"),
        ],
        {},
      ],
      [
        "nothing of GitHub fetched, and it is on its way",
        [...local, source("issues", "pending", "not_cached")],
        { githubInFlight: true },
      ],
      [
        "nobody signed in",
        [
          ...local,
          source("issues", "pending", "not_cached"),
          source("github-activity", "failed", "not_logged_in"),
        ],
        {},
      ],
      // The Issues source says how the catalog's last refresh ended while none is saved.
      [
        "nobody signed in, and Issues were asked for",
        [
          ...local,
          source("issues", "failed", "not_logged_in"),
          source("github-activity", "failed", "not_logged_in"),
        ],
        {},
      ],
      [
        "nobody signed in, and only Issues were asked for",
        [
          ...local,
          pulls,
          source("issues", "failed", "not_logged_in"),
          source("github-activity", "ready", null, "2026-11-20T00:00:00Z"),
        ],
        {},
      ],
      [
        "no repository on GitHub, and Git not read",
        [source("commits", "failed", "source_failed"), source("refs", "ready")],
        { isGithub: false },
      ],
    ]) {
      const { feed } = activityModel.describeActivityView(
        sampleUpdatesPage1({ rows: [], counts_by_kind: {}, next_after: null, sources }),
        null,
        { window: "30d", scope: "default", kindGroup: "issues", actorFilter: null },
        { isGithub: true, ...options },
      );
      coverageBar[said] = {
        sources: Object.fromEntries(feed.coverage.map((s) => [s.label, s.state])),
        bar: feed.coverageSummary,
        feed: feed.emptyText,
      };
    }

    steps.push({
      step: "pure activity-model: fragments, day sections, feed rows, kind counts, actor labels & notices",
      parsedFragments,
      formattedFragments,
      daySections,
      forcePushBadge: forcePushKind.badge,
      mergedTone: mergedKind.tone,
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
      overviewClumpedKinds,
      enrichedGitActorLabels: {
        withName: enrichedGitActorWithName.actorLabel,
        loginOnly: enrichedGitActorLoginOnly.actorLabel,
      },
      unsafeRowHref: unsafeRow.href,
      ghFeedSummary: {
        status: ghDesc.status,
        kindChipLabels: ghDesc.feed.kindChips.map((c) => `${c.id}:${c.count}`),
        hasMore: ghDesc.feed.hasMore,
      },
      offlineSignedOut: {
        showNotice: offlineSignedOutDesc.githubNotice.show,
        coverageSummary: offlineSignedOutDesc.feed.coverageSummary,
      },
      localNonGithub: {
        coverageSummary: localNonGithubDesc.feed.coverageSummary,
        showNotice: localNonGithubDesc.githubNotice.show,
      },
      rateLimitedNotice: rateLimitedDesc.githubNotice,
      rateLimitedHealth: rateLimitedDesc.githubHealth,
      rateLimitedEmptyNotice: rateLimitedEmptyDesc.githubNotice,
      newerCacheNotice: newerCacheDesc.githubNotice,
      heldGithubActivity: {
        coverageSummary: heldDesc.feed.coverageSummary,
        notice: heldDesc.githubNotice,
        expected: mb.refreshHoldText(heldGhActivity.hold),
      },
      inFlightGithubActivity: {
        coverageSummary: inFlightDesc.feed.coverageSummary,
        showNotice: inFlightDesc.githubNotice.show,
      },
      coverageBar,
    });
  }

  // ── Step 2: Shared `"updates"` projection, `preferredView`, and Counterpart `/activity` ──
  {
    const preferredView = {
      rootActivity: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity",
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
      legacyReleases: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity-releases",
        kind: "folder",
      }),
      legacyRefs: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity-refs",
        kind: "folder",
      }),
    };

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
              return makeResponse(409, { code: "updates_stale", error: "Cursor expired." });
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
      anchoredNow: updH.get()?.anchored_now ?? null,
      seededEventTitle: projStore.get({ type: "event", id: "ev-pull-52" })?.title ?? null,
      seededUpdateTitle:
        projStore.get({ type: "update", id: "ref/refs/heads/main@2026-12-20T13:00:00Z" })?.title ??
        null,
    };
    await updH.refresh({ more: true });
    const afterStaleRestart = {
      generation: updH.get()?.generation ?? null,
      rowCount: updH.get()?.rows?.length ?? 0,
    };
    await updH.refresh({ more: true });
    const afterPage2 = {
      rowCount: updH.get()?.rows?.length ?? 0,
      nextAfter: updH.get()?.next_after ?? null,
      anchoredNowPinnedOnPage2: updatesRequests.some(
        (req) => req.includes("after=cursor-p2") && req.includes("now=1766246399"),
      ),
    };
    updH.release();

    // `preserveOnStale: true` keeps loaded rows and marks `stale_update_available: true` instead of resetting!
    const preserveStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-preserve", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(preserveStore, {
      fetch: async (url) => {
        const u = String(url);
        if (u.includes("after=cursor-p2")) {
          return makeResponse(409, { code: "updates_stale", error: "Cursor expired." });
        }
        return makeResponse(200, sampleUpdatesPage1());
      },
    });
    const preserveH = preserveStore.projection({
      name: "updates",
      params: { window: "all", scope: "default", grouped: "0" },
    });
    await turn();
    await turn();
    await preserveH.refresh({ after: "cursor-p2", preserveOnStale: true });
    const preserveOnStaleResult = {
      rowCount: preserveH.get()?.rows?.length ?? 0,
      staleUpdateAvailable: preserveH.get()?.stale_update_available === true,
    };
    preserveH.release();

    // Bare `updates.refresh()` must supersede an in-flight `Load more` (`refresh({ after })`).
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

    // `mountCounterpart` with `{ view: "activity" }` -> `/activity` and restore.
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
            url: "https://github.com/octo/demo/activity",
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
      step: "shared updates projection, preferredView, and counterpart /activity routing",
      preferredView,
      updatesProjection: {
        afterInitialPoll,
        afterStaleRestart,
        afterPage2,
        preserveOnStaleResult,
        bareRefreshSupersededLoadMore,
      },
      counterpart: {
        defaultHref,
        activityHref,
        restoredHref,
        requestedViewActivity: counterpartFetches.some((u) => u.includes("view=activity")),
      },
    });
  }

  // ── Step 3: Mounted streamlined `renderActivityView` feed-only lifecycle ──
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
    let ghRevision = "gh-act-rev-1";
    let ghActivityCalls = 0;

    const mockFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      apiRequests.push(`${method} ${u}`);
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
              title: "feat(activity): add kind filter chips",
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
    const navOpens = [];
    let notifyActive = null;
    const healthProviders = new Map();
    const liveObjects = {
      ...liveStore,
      registerHealthProvider(partId, fn) {
        healthProviders.set(partId, fn);
        return () => {
          if (healthProviders.get(partId) === fn) {
            healthProviders.delete(partId);
          }
        };
      },
    };
    const liveMb = {
      ...mb,
      objects: liveObjects,
      filterControls: fc,
      sanitizeHtml: (html) => String(html),
      navigation: {
        ...mb.navigation,
        open(target, opts) {
          navOpens.push({ target, opts });
          return Promise.resolve();
        },
      },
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
    const handle = await activityView.renderActivityView(viewContainer, { path: "" }, liveMb, {
      fetch: mockFetch,
      nowMs: NOW_MS,
      useUtcDaySections: true,
    });
    await handle.ready;
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    const sheetInjected = doc.head
      .querySelectorAll("link")
      .some((el) =>
        String(el.href || el.getAttribute("href") || "").includes(
          "/builtin_plugins/folder/activity.css",
        ),
      );
    const toolbarHasRefreshBtn = viewContainer
      .querySelectorAll(".folder-activity-toolbar button")
      .some((b) => b.textContent.trim().toLowerCase() === "refresh");
    const telemetryBandsAboveFeed = viewContainer.querySelectorAll(
      ".pulse-kpi-strip, .folder-pulse-summary, .folder-pulse-releases, .folder-pulse-refs, .folder-activity-summary, .folder-activity-releases, .folder-activity-refs",
    ).length;
    const pulseOrRefRequests = apiRequests.filter(
      (r) =>
        r.includes("/api/git/pulse") ||
        r.includes("/api/plugin/github/releases") ||
        r.includes("/api/source/refs"),
    ).length;
    const initialSectionHeadings = viewContainer
      .querySelectorAll(".mb-object-section-heading")
      .map((el) => el.textContent.trim());
    const feedPillSummary = {
      refChips: viewContainer
        .querySelectorAll(".folder-activity-feed .mb-object-item span.git-ref")
        .map((el) => el.textContent.trim()),
    };

    // Clicking a release row in the feed routes to `Pulse (L)` `#pulse-releases`!
    const releaseRowEl = viewContainer
      .querySelectorAll(".mb-object-item")
      .find((el) => el.textContent.includes("Version 2.0"));
    const releaseLinkEl = releaseRowEl?.querySelector("a") ?? null;
    assert.ok(releaseLinkEl, "expected release feed row link in activity list");
    releaseLinkEl.click();
    await turn();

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

    // Scroll to bottom -> auto-scroll sentinel appends page 2 row (`Dec 9, 2026`).
    const rowsBeforeLoadMore = viewContainer.querySelectorAll(".mb-object-item").length;
    const paginationSentinel = viewContainer.querySelector(
      ".folder-activity-pagination-sentinel .mb-infinite-scroll-sentinel",
    );
    assert.ok(
      paginationSentinel &&
        !paginationSentinel.hidden &&
        paginationSentinel.getAttribute("data-state") === "ready",
      "expected ready infinite-scroll sentinel",
    );
    const feedScroller = viewContainer.closest("#preview-pane") ?? viewContainer;
    feedScroller.scrollTop = 1200;
    feedScroller.dispatchEvent({ type: "scroll" });
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const rowsAfterLoadMore = viewContainer.querySelectorAll(".mb-object-item").length;
    feedScroller.scrollTop = 0;

    // Shell refresh (`1`) returns `true`, preserves avatar `<img>` identity, and refreshes `"updates"` once.
    const avatarBeforeRefresh = viewContainer.querySelector(".mb-object-item img");
    const updatesCallsBeforeRefresh = apiRequests.filter((r) =>
      r.startsWith("GET /api/updates?"),
    ).length;
    const refreshReturnedTrue = await handle.refresh();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const avatarAfterRefresh = viewContainer.querySelector(".mb-object-item img");
    const updatesCallsAfterRefresh = apiRequests.filter((r) =>
      r.startsWith("GET /api/updates?"),
    ).length;

    // Live fragment handoff (`#activity&actor=gh%3AOctoAlice`) filters feed & shows clearable actor chip.
    sandbox.dispatchEvent(
      new globalThis.CustomEvent("metabrowser:navigation-fragment", {
        detail: { target: { path: "", fragment: "activity&actor=gh%3AOctoAlice" } },
      }),
    );
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const actorChipEl = viewContainer.querySelector(".folder-activity-actor-chip");
    assert.equal(actorChipEl?.getAttribute("data-active"), "true");
    const actorChipText = actorChipEl?.textContent.trim() ?? null;
    const actorFilteredRequest = apiRequests.some((r) => r.includes("actor=gh%3AOctoAlice"));

    assert.equal(
      healthProviders.get("folder.activity")?.()?.level,
      "online",
      "mounted Activity view on GitHub root should register folder.activity health provider",
    );
    notifyActive?.(false);
    notifyActive?.(true);
    handle.dispose();
    assert.equal(
      healthProviders.has("folder.activity"),
      false,
      "disposing Activity view must unregister folder.activity health provider",
    );
    const listenersAdded = windowAddCount - addBefore;
    const listenersLeaked = listenersAdded - (windowRemoveCount - removeBefore);

    // Local-only Git repo: zero GitHub requests, zero notices, "Local Git only" coverage.
    const prevCtx = sandbox.METABROWSER_REPOSITORY_CONTEXT;
    sandbox.METABROWSER_REPOSITORY_CONTEXT = null;
    const localRequests = [];
    const localFetch = async (url) => {
      const u = String(url);
      localRequests.push(u);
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
      throw new Error(`Unexpected local fetch ${u}`);
    };
    const localStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-local-1", repository: "" }),
      }),
    );
    storeApi.registerPulseProjections(localStore, { fetch: localFetch });
    const localHealthProviders = new Map();
    const localObjects = {
      ...localStore,
      registerHealthProvider(partId, fn) {
        localHealthProviders.set(partId, fn);
        return () => localHealthProviders.delete(partId);
      },
    };
    const localContainer = doc.createElement("div");
    const localMb = { ...mb, objects: localObjects, filterControls: fc };
    const localHandle = await activityView.renderActivityView(
      localContainer,
      { path: "" },
      localMb,
      {
        fetch: localFetch,
        nowMs: NOW_MS,
        useUtcDaySections: true,
      },
    );
    await localHandle.ready;
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    assert.equal(
      localHealthProviders.size,
      0,
      "local-only Activity view must not register remote health providers",
    );
    const localOnly = {
      githubCalls: localRequests.filter((u) => u.includes("/api/plugin/github/")).length,
      pulseCalls: localRequests.filter((u) => u.includes("/api/git/pulse")).length,
      coverageSummary:
        localContainer.querySelector(".folder-activity-coverage")?.textContent.trim() ?? null,
      noticeCount: localContainer.querySelectorAll(".notice").length,
    };
    localHandle.dispose();
    sandbox.METABROWSER_REPOSITORY_CONTEXT = prevCtx;

    // Stale GitHub activity whose automatic POST answers `not_due` with the revision already
    // shown: the POST is in flight in between (the feed says GitHub activity refreshes), and
    // its answer is no new activity, so the feed is read once and not again for it.
    let releaseStalePost = () => {};
    const stalePostGate = new Promise((resolve) => {
      releaseStalePost = resolve;
    });
    const staleRequests = [];
    const staleActivity = sampleGhActivity({
      state: "stale",
      freshness: "stale",
      revision: "gh-stale-1",
    });
    const staleContributors = {
      state: "current",
      reason: null,
      freshness: "current",
      refreshing: false,
      hold: null,
      last_refresh: { outcome: "succeeded", at: "2026-12-20T15:55:00Z" },
      attributions_by_git_id: {},
      attributions_by_oid: {},
      profiles: {},
      pulls_by_login: {},
      pulls_limited: false,
      recent_pulls: [],
    };
    const staleFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      staleRequests.push(`${method} ${u}`);
      if (u.startsWith("/api/updates")) {
        return makeResponse(200, sampleUpdatesPage1({ next_after: null }));
      }
      if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
        await stalePostGate;
        return makeResponse(200, { refresh: "not_due", activity: staleActivity });
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        return makeResponse(200, staleActivity);
      }
      if (u.startsWith("/api/plugin/github/contributors-refresh") && method === "POST") {
        return makeResponse(200, { refresh: "not_due", contributors: staleContributors });
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, staleContributors);
      }
      throw new Error(`Unexpected stale fetch ${method} ${u}`);
    };
    const staleStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-stale-1", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(staleStore, {
      fetch: staleFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const staleContainer = doc.createElement("div");
    const staleHandle = await activityView.renderActivityView(
      staleContainer,
      { path: "" },
      { ...liveMb, objects: staleStore, mountCounterpart: () => Promise.resolve() },
      { fetch: staleFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await staleHandle.ready;
    const stalePostSent = async () => {
      const deadline = Date.now() + 5000;
      while (!staleRequests.some((r) => r.startsWith("POST /api/plugin/github/activity-refresh"))) {
        if (Date.now() >= deadline) {
          throw new Error("Timed out waiting for the stale automatic POST");
        }
        await new Promise((r) => setTimeout(r, 5));
      }
    };
    await stalePostSent();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const feedReads = () => staleRequests.filter((r) => r.startsWith("GET /api/updates?")).length;
    const staleWhilePosting = {
      feedReads: feedReads(),
      coverage:
        staleContainer.querySelector(".folder-activity-coverage")?.textContent.trim() ?? null,
    };
    releaseStalePost();
    await new Promise((r) => setTimeout(r, 40));
    await turn();
    const staleNotDue = {
      whilePosting: staleWhilePosting,
      feedReadsAfter: feedReads(),
      posts: staleRequests.filter((r) => r.startsWith("POST /api/plugin/github/activity-refresh"))
        .length,
    };
    staleHandle.dispose();

    steps.push({
      step: "mounted streamlined activity view: feed at top, zero telemetry bands, clumped disclosure, load more, refresh, actor handoff, local-only",
      sheetInjected,
      toolbarHasRefreshBtn,
      telemetryBandsAboveFeed,
      pulseOrRefRequests,
      initialSectionHeadings,
      feedPillSummary,
      releaseClickNav: navOpens[0] ?? null,
      clumpedDisclosure: {
        revealedMembers,
        revealedMemberActors,
      },
      pagination: {
        rowsBeforeLoadMore,
        rowsAfterLoadMore,
      },
      refresh: {
        returnedTrue: refreshReturnedTrue,
        avatarImgPreserved:
          Boolean(avatarBeforeRefresh) && avatarBeforeRefresh === avatarAfterRefresh,
        updatesCallsDeltaDuringRefresh: updatesCallsAfterRefresh - updatesCallsBeforeRefresh,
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
      staleNotDue,
    });
  }

  // ── Step 4: Overview `repo.pulse` shared `"updates"` reuse & deep links + `Contributors` -> `Activity` handoff ──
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
          progress: { state: "ready", commits_scanned: 250, truncated: false },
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

    const pulseSlot = overviewMod.createPanelSlot(
      { id: "repo.pulse", ...pulsePanel.createRepoPulsePanel(sharedMb) },
      sharedMb,
    );
    const recentSlot = overviewMod.createPanelSlot(
      { id: "repo.recent-activity", ...pulsePanel.createRepoRecentActivityPanel(sharedMb) },
      sharedMb,
    );
    const overviewHandle = pulsePanel.mountRepoPulsePanel(
      pulseSlot.body,
      { path: "" },
      { root: true, isGithub: true },
      sharedMb,
      {},
    );
    const recentHandle = pulsePanel.mountRepoRecentActivityPanel(
      recentSlot.body,
      { path: "" },
      { root: true, isGithub: true },
      sharedMb,
      {},
    );
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    const allActivityEl = recentSlot.slot.querySelector(".repo-pulse-all-activity");
    const overviewReleasesCountLink = pulseSlot.body.querySelector(".repo-pulse-count-releases");
    const overviewRailReleaseLink = pulseSlot.body.querySelector(".repo-pulse-rail-release-link");
    const recentHeadingHasTally = (
      recentSlot.slot.querySelector(".folder-overview-panel-heading")?.innerHTML ?? ""
    ).includes("heading-tally");
    const recentTitles = recentSlot.body
      .querySelectorAll(".repo-pulse-activity-title")
      .map((el) => el.textContent.trim());
    const recentRefChips = recentSlot.body
      .querySelectorAll(".repo-pulse-activity-row span.git-ref")
      .map((el) => el.textContent.trim());
    const sparklineEl = pulseSlot.body.querySelector(".repo-pulse-sparkline");
    assert.ok(allActivityEl && sparklineEl, "expected All activity link and clickable sparkline");
    assert.equal(overviewReleasesCountLink?.getAttribute("href"), "/view/#pulse-releases");
    assert.equal(overviewRailReleaseLink?.getAttribute("href"), "/view/#pulse-releases");
    overviewReleasesCountLink?.click();
    overviewRailReleaseLink?.click();
    allActivityEl.click();
    sparklineEl.click();

    // Activity defaults to `All` (D10), and switching to `30d` reuses Overview's warm `30d`
    // `"updates"` projection on the SAME store with zero extra GET!
    const actEl = doc.createElement("div");
    const actHandle = await activityView.renderActivityView(actEl, { path: "" }, sharedMb, {
      fetch: sharedFetch,
      nowMs: NOW_MS,
      useUtcDaySections: true,
    });
    await actHandle.ready;
    await turn();
    const updatesGetsBeforeSwitchTo30d = updatesGetCount;
    const chip30d = actEl
      .querySelectorAll("button")
      .find(
        (b) =>
          b.getAttribute("data-chip-key") === "activity-window" &&
          b.getAttribute("data-chip-value") === "30d",
      );
    assert.ok(chip30d, "expected 30d timeframe chip on Activity view");
    chip30d.click();
    await turn();
    const updatesGetsAfterSwitchTo30d = updatesGetCount;
    actHandle.dispose();
    overviewHandle.dispose();
    recentHandle.dispose();
    pulseSlot.disposeDisclosure();
    recentSlot.disposeDisclosure();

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
        allActivityHref: allActivityEl.getAttribute("href"),
        releasesCountHref: overviewReleasesCountLink?.getAttribute("href") ?? null,
        railReleaseHref: overviewRailReleaseLink?.getAttribute("href") ?? null,
        recentHeadingHasTally,
        recentTitles,
        recentRefChips,
        updatesGetsBeforeSwitchTo30d,
        updatesGetsAfterSwitchTo30d,
        zeroExtraUpdatesFetchOnSwitch: updatesGetsAfterSwitchTo30d === updatesGetsBeforeSwitchTo30d,
      },
      contributorsHandoff: {
        firstActivityLinkHref,
        secondActivityLinkHref,
      },
      openedTargets,
    });
  }

  // ── Step 5: Activity identity normalization & live clumped-disclosure hydration ──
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
    const resolvedActDesc = activityModel.describeActivityView(
      sampleUpdatesPage1(),
      sampleGhActivity(),
      { window: "30d", scope: "default", kindGroup: "all", actorFilter: "git:bbbbbbbbbbbb" },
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

    const clumpDoc = createMiniDocument();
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
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, sampleGhActivity());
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
    assert.ok(clumpDisclosureBtn, "expected clumped disclosure toggle");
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

    clumpGhContribValue = aliasGhSnap;
    for (const fn of [...clumpContribListeners]) {
      fn();
    }
    await turn();
    const childActorAfterHydration = readChildActor();

    clumpDisclosureBtn.click();
    await turn();
    const listenersAfterClose = clumpContribListeners.size;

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
      step: "activity identity normalization: normalized feed/filter actors and live clumped disclosure hydration",
      resolvedAliasActorFilterLabel: resolvedActDesc.actorLabel,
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

  // ── Step 6: Default branch label hygiene, stale load-more race guard, and fallback release href ──
  {
    const fallbackReleaseRow = {
      type: "event",
      id: "ev-rel-fallback",
      href: "/view/",
      title: "Published fallback release v2.1.0",
      updated_at: "2026-12-19T12:00:00Z",
      kind: "release",
      subject: { type: "release", id: "RE_v21" },
      actor: { name: "Alice Octocat", login: "OctoAlice", avatar_url: null },
      detail: { tag_name: "v2.1.0" },
    };
    const fallbackReleaseDesc = activityModel.describeFeedRow(fallbackReleaseRow);
    assert.equal(fallbackReleaseDesc.href, "/view/#pulse-releases");
    assert.equal(fallbackReleaseDesc.external, false);

    const prevCtx = sandbox.METABROWSER_REPOSITORY_CONTEXT;
    const prevPin = sandbox.METABROWSER_SOURCE_PIN;
    sandbox.METABROWSER_REPOSITORY_CONTEXT = {
      provider: "github",
      owner: "octo",
      name: "demo",
      host: "github.com",
      served_prefix: "",
      branch: "feature/xyz",
    };
    sandbox.METABROWSER_SOURCE_PIN = { ref: "refs/heads/feature/xyz" };

    /** @type {Array<() => void>} */
    const resolveDefaultPage2 = [];
    /** @type {Array<() => void>} */
    const resolveAllPage2 = [];
    let allPage2Fetches = 0;

    const raceDoc = createMiniDocument();
    const raceContainer = raceDoc.createElement("div");
    const raceFetch = async (url) => {
      const u = String(url);
      if (u.startsWith("/api/updates")) {
        if (u.includes("scope=default") && u.includes("after=cursor-default-p2")) {
          await new Promise((resolve) => {
            resolveDefaultPage2.push(resolve);
          });
          return makeResponse(200, sampleUpdatesPage2({ scope: "default" }));
        }
        if (u.includes("scope=all") && u.includes("after=cursor-all-p2")) {
          allPage2Fetches += 1;
          await new Promise((resolve) => {
            resolveAllPage2.push(resolve);
          });
          return makeResponse(200, sampleUpdatesPage2({ scope: "all" }));
        }
        if (u.includes("scope=all")) {
          return makeResponse(
            200,
            sampleUpdatesPage1({
              scope: "all",
              next_after: "cursor-all-p2",
              rows: [fallbackReleaseRow],
            }),
          );
        }
        return makeResponse(
          200,
          sampleUpdatesPage1({
            scope: "default",
            next_after: "cursor-default-p2",
            rows: [fallbackReleaseRow],
          }),
        );
      }
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, sampleGhActivity());
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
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
        });
      }
      throw new Error(`Unexpected Step 6 fetch ${u}`);
    };

    const raceStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-race-1", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(raceStore, {
      fetch: raceFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const raceMb = {
      ...mb,
      objects: raceStore,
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

    const raceHandle = await activityView.renderActivityView(raceContainer, { path: "" }, raceMb, {
      fetch: raceFetch,
      nowMs: NOW_MS,
      useUtcDaySections: true,
    });
    await raceHandle.ready;
    await new Promise((r) => setTimeout(r, 20));
    await turn();

    const findScopeChip = (containerEl, value) =>
      containerEl
        .querySelectorAll("button")
        .find(
          (b) =>
            b.getAttribute("data-chip-key") === "activity-scope" &&
            b.getAttribute("data-chip-value") === value,
        ) ?? null;
    const defaultScopeChipLabel = () =>
      findScopeChip(raceContainer, "default")?.textContent.trim() ?? null;

    // A2: Checked-out feature branch & pinned ref MUST NOT leak into `Default branch (...)`.
    const scopeLabelBeforeCache = defaultScopeChipLabel();
    assert.equal(scopeLabelBeforeCache, "Default branch");

    // A6: Mounted fallback release row exposes `href="/view/#pulse-releases"` on `<a class="mb-object-row">`.
    const mountedReleaseAnchorHref =
      raceContainer.querySelector(".mb-object-row")?.getAttribute("href") ?? null;
    assert.equal(mountedReleaseAnchorHref, "/view/#pulse-releases");

    // A2: Passive update once `repo-metadata` seeds `repository:root` standing.default_branch.
    raceStore.put(
      {
        type: "repository",
        id: "root",
        href: "/view/",
        title: "demo",
        updated_at: "2026-12-20T16:00:00Z",
      },
      {
        feed: "repo-metadata",
        generation: "meta-rev-1",
        facets: { standing: { default_branch: "trunk" } },
        facetRevisions: { standing: "meta-rev-1" },
      },
    );
    await turn();
    const scopeLabelAfterRepoMetadata = defaultScopeChipLabel();
    assert.equal(scopeLabelAfterRepoMetadata, "Default branch (trunk)");

    // A5: Start pagination on Handle A, swap to Handle B, start pagination on Handle B,
    // settle stale Handle A -> Handle B stays in loading state with zero duplicate fetches!
    const raceSentinel = raceContainer.querySelector(
      ".folder-activity-pagination-sentinel .mb-infinite-scroll-sentinel",
    );
    assert.ok(raceSentinel, "expected infinite-scroll sentinel on Handle A");
    const scrollRaceEnd = () => {
      raceContainer.scrollTop = 1200;
      raceContainer.dispatchEvent({ type: "scroll" });
    };
    scrollRaceEnd();
    await turn();
    assert.equal(resolveDefaultPage2.length, 1, "Handle A page 2 should be in flight");
    assert.equal(raceSentinel.getAttribute("data-state"), "loading");

    const allScopeChip = findScopeChip(raceContainer, "all");
    assert.ok(allScopeChip, "expected All branches scope chip");
    raceContainer.scrollTop = 0;
    allScopeChip.click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    assert.equal(
      raceSentinel.getAttribute("data-state"),
      "ready",
      "switching handle must return sentinel to ready state",
    );

    scrollRaceEnd();
    await turn();
    assert.equal(resolveAllPage2.length, 1, "Handle B page 2 should be in flight");
    assert.equal(raceSentinel.getAttribute("data-state"), "loading");

    // Resolve stale Handle A promise while Handle B is still in flight.
    resolveDefaultPage2[0]();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const disabledAfterStaleResolve = raceSentinel.getAttribute("data-state") === "loading";
    assert.equal(
      disabledAfterStaleResolve,
      true,
      "stale Handle A completion must not end loading state for in-flight Handle B",
    );
    // Scrolling again while Handle B is still in flight must NOT issue a duplicate page-2 fetch.
    scrollRaceEnd();
    await turn();
    const allPage2FetchesBeforeResolveB = allPage2Fetches;
    assert.equal(allPage2FetchesBeforeResolveB, 1);

    // Now finish Handle B's page-2 fetch cleanly.
    raceContainer.scrollTop = 0;
    resolveAllPage2[0]();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const disabledAfterActiveResolve = raceSentinel.getAttribute("data-state") === "loading";
    const rowsAfterActiveResolve = raceContainer.querySelectorAll(".mb-object-item").length;
    assert.equal(disabledAfterActiveResolve, false);
    assert.equal(rowsAfterActiveResolve, 2);
    raceHandle.dispose();

    // A2 (local-only cached `git-pulse` fallback): reads `default_branch` with 0 extra pulse fetches.
    sandbox.METABROWSER_REPOSITORY_CONTEXT = {
      provider: null,
      owner: null,
      name: null,
      host: null,
      served_prefix: "",
      branch: "feature/local-dev",
    };
    sandbox.METABROWSER_SOURCE_PIN = null;
    let pulseFetchCount = 0;
    const pulseCachedFetch = async (url) => {
      const u = String(url);
      if (u.startsWith("/api/git/pulse")) {
        pulseFetchCount += 1;
        return makeResponse(200, { is_repo: true, default_branch: "main", generation: "p-1" });
      }
      if (u.startsWith("/api/updates")) {
        return makeResponse(200, sampleUpdatesPage1({ next_after: null }));
      }
      throw new Error(`Unexpected cached-pulse fetch ${u}`);
    };
    const pulseCachedStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-pulse-cached-1", repository: "" }),
      }),
    );
    storeApi.registerPulseProjections(pulseCachedStore, { fetch: pulseCachedFetch });
    const prewarmPulse = pulseCachedStore.projection({
      name: "git-pulse",
      params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
    });
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    prewarmPulse.release();
    const pulseFetchesBeforeActivity = pulseFetchCount;

    const pulseCachedDoc = createMiniDocument();
    const pulseCachedContainer = pulseCachedDoc.createElement("div");
    const pulseCachedHandle = await activityView.renderActivityView(
      pulseCachedContainer,
      { path: "" },
      { ...mb, objects: pulseCachedStore, filterControls: fc },
      { fetch: pulseCachedFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await pulseCachedHandle.ready;
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const scopeLabelFromCachedPulse =
      findScopeChip(pulseCachedContainer, "default")?.textContent.trim() ?? null;
    const extraPulseFetchesByActivity = pulseFetchCount - pulseFetchesBeforeActivity;
    pulseCachedHandle.dispose();
    sandbox.METABROWSER_REPOSITORY_CONTEXT = prevCtx;
    sandbox.METABROWSER_SOURCE_PIN = prevPin;

    assert.equal(scopeLabelFromCachedPulse, "Default branch (main)");
    assert.equal(extraPulseFetchesByActivity, 0);

    steps.push({
      step: "activity review regressions: default branch hint, stale load-more guard, and fallback release href",
      defaultBranchScope: {
        beforeCache: scopeLabelBeforeCache,
        afterRepoMetadata: scopeLabelAfterRepoMetadata,
        fromCachedPulse: scopeLabelFromCachedPulse,
        extraPulseFetchesByActivity,
      },
      staleLoadMoreGuard: {
        disabledAfterStaleResolve,
        allPage2FetchesBeforeResolveB,
        disabledAfterActiveResolve,
        rowsAfterActiveResolve,
      },
      fallbackReleaseHref: {
        describedHref: fallbackReleaseDesc.href,
        mountedAnchorHref: mountedReleaseAnchorHref,
      },
    });
  }

  // ── Step 7 (mb-qdt9): Flicker kill (RECREATED_LOADING === 0), zero duplicate `/api/updates`, 304 ETag polls, speculative POST ──
  {
    const prevCtx = sandbox.METABROWSER_REPOSITORY_CONTEXT;
    const prevPin = sandbox.METABROWSER_SOURCE_PIN;
    sandbox.METABROWSER_REPOSITORY_CONTEXT = {
      provider: "github",
      owner: "octo",
      name: "demo",
      host: "github.com",
      served_prefix: "",
      branch: "trunk",
    };
    sandbox.METABROWSER_SOURCE_PIN = null;

    // 7a. `RECREATED_LOADING === 0` + zero duplicate `/api/updates` while stale `POST activity-refresh` starts.
    /** @type {Array<() => void>} */
    const releaseUpdates = [];
    /** @type {Array<() => void>} */
    const releaseGhPost = [];
    let updatesGetCount = 0;
    let ghGetCount = 0;
    let ghPhase = "stale";
    const raceFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/updates")) {
        updatesGetCount += 1;
        const callIndex = updatesGetCount;
        if (callIndex === 1) {
          await new Promise((resolve) => {
            releaseUpdates.push(resolve);
          });
        }
        return makeResponse(
          200,
          sampleUpdatesPage1({
            sources: [
              { id: "commits", state: "ready", covers_since: "2026-11-20T00:00:00Z", reason: null },
              {
                id: "github-activity",
                state: ghPhase === "current" ? "ready" : "stale",
                covers_since: "2026-12-01T00:00:00Z",
                reason: null,
              },
            ],
            next_after: null,
          }),
        );
      }
      if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
        await new Promise((resolve) => {
          releaseGhPost.push(resolve);
        });
        ghPhase = "refreshing";
        return makeResponse(202, {
          refresh: "started",
          activity: sampleGhActivity({
            state: "stale",
            refreshing: true,
            revision: "gh-stale-rev",
          }),
        });
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        ghGetCount += 1;
        if (ghPhase === "stale") {
          return makeResponse(
            200,
            sampleGhActivity({
              state: "stale",
              refreshing: false,
              revision: "gh-stale-rev",
            }),
          );
        }
        ghPhase = "current";
        return makeResponse(
          200,
          sampleGhActivity({
            state: "current",
            refreshing: false,
            revision: "gh-fresh-rev",
          }),
        );
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          last_refresh: null,
          attributions_by_git_id: {},
          attributions_by_oid: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      throw new Error(`Unexpected Step 7a fetch ${method} ${u}`);
    };

    const flickerStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-flicker-1", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(flickerStore, {
      fetch: raceFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    const flickerDoc = createMiniDocument();
    const flickerContainer = flickerDoc.createElement("div");
    const flickerHandle = await activityView.renderActivityView(
      flickerContainer,
      { path: "" },
      { ...mb, objects: flickerStore, filterControls: fc },
      { fetch: raceFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    const waitForCondition = async (predicate, label, timeoutMs = 5000) => {
      const deadline = Date.now() + timeoutMs;
      while (!predicate()) {
        if (Date.now() >= deadline) {
          throw new Error(`Timed out waiting for ${label}`);
        }
        await new Promise((r) => setTimeout(r, 5));
      }
      await turn();
    };
    const loadingBeforeTicks = flickerContainer.querySelector(".folder-activity-loading");
    assert.ok(loadingBeforeTicks, "expected initial loading block while /api/updates is pending");

    // Emit multiple sibling projection notifications while `/api/updates` is still pending.
    await waitForCondition(
      () => releaseUpdates.length === 1 && releaseGhPost.length === 1,
      "initial /api/updates and POST activity-refresh in flight",
    );
    flickerStore.put(
      {
        type: "repository",
        id: "root",
        href: "/view/",
        title: "demo",
        updated_at: "2026-12-20T16:00:00Z",
      },
      {
        feed: "repo-metadata",
        generation: "meta-tick-1",
        facets: { standing: { default_branch: "trunk" } },
        facetRevisions: { standing: "meta-tick-1" },
      },
    );
    await turn();
    const loadingAfterTicks = flickerContainer.querySelector(".folder-activity-loading");
    const loadingNodePreserved =
      Boolean(loadingBeforeTicks) && loadingBeforeTicks === loadingAfterTicks;
    assert.equal(loadingNodePreserved, true, "activity loading node must not be recreated");

    // Now resolve the first `/api/updates` while `github-activity` is still `stale, refreshing: false`
    // (POST 202 hasn't returned yet!): MUST NOT fire a duplicate `/api/updates`!
    assert.equal(releaseUpdates.length, 1);
    releaseUpdates[0]();
    await waitForCondition(
      () => !flickerContainer.querySelector(".folder-activity-loading"),
      "initial /api/updates paint",
    );
    const updatesGetsWhileStalePrePost = updatesGetCount;
    assert.equal(
      updatesGetsWhileStalePrePost,
      1,
      `expected 1 /api/updates while POST activity-refresh is starting, got ${updatesGetsWhileStalePrePost}`,
    );

    // Release POST 202 -> background poll settles to `current` with new revision -> ONE refresh!
    assert.equal(releaseGhPost.length, 1);
    releaseGhPost[0]();
    await waitForCondition(
      () => ghPhase === "current" && updatesGetCount >= 2,
      "github-activity settlement and follow-up /api/updates refresh",
    );
    const updatesGetsAfterGhSettled = updatesGetCount;
    assert.equal(
      updatesGetsAfterGhSettled,
      2,
      `expected exactly 1 follow-up /api/updates after github-activity settled, got ${updatesGetsAfterGhSettled}`,
    );
    flickerHandle.dispose();

    // 7b. Conditional 304 Not Modified polling + `{ speculative: true }` auto-refresh on `"github-activity"`.
    const postBodies = [];
    const seenIfNoneMatch = [];
    let pollStep = 0;
    const etagFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
        postBodies.push(init.body ? JSON.parse(String(init.body)) : {});
        return makeResponse(202, {
          refresh: "started",
          activity: sampleGhActivity({ state: "stale", refreshing: true, revision: "rev-0" }),
        });
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        const inm = init.headers?.["If-None-Match"] ?? null;
        if (inm) {
          seenIfNoneMatch.push(inm);
        }
        pollStep += 1;
        if (pollStep === 1) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ etag: '"act-stale-0"' }),
            json: async () =>
              sampleGhActivity({ state: "stale", refreshing: false, revision: "rev-0" }),
          };
        }
        if (pollStep === 2) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ etag: '"act-refresh-1"' }),
            json: async () =>
              sampleGhActivity({ state: "stale", refreshing: true, revision: "rev-0" }),
          };
        }
        if (pollStep === 3 || pollStep === 4) {
          assert.equal(inm, '"act-refresh-1"', "poll must send captured ETag in If-None-Match");
          return {
            ok: false,
            status: 304,
            headers: new Headers({ etag: '"act-refresh-1"' }),
            json: async () => {
              throw new Error("304 must not parse JSON");
            },
          };
        }
        assert.equal(inm, '"act-refresh-1"');
        return {
          ok: true,
          status: 200,
          headers: new Headers({ etag: '"act-done-2"' }),
          json: async () =>
            sampleGhActivity({ state: "current", refreshing: false, revision: "rev-2" }),
        };
      }
      throw new Error(`Unexpected Step 7b fetch ${method} ${u}`);
    };
    const etagStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-etag-1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(etagStore, {
      fetch: etagFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    const notifications = [];
    const specHandle = etagStore.projection(
      { name: "github-activity", params: { window: "30d" } },
      { speculative: true },
    );
    let resolveSpecSettled = () => {};
    const specSettledPromise = new Promise((resolve) => {
      resolveSpecSettled = resolve;
    });
    const unsubSpec = specHandle.subscribe(() => {
      const snap = specHandle.get();
      notifications.push({
        freshness: specHandle.freshness(),
        rev: snap?.revision ?? null,
        refreshing: snap?.refreshing ?? null,
      });
      if (snap?.state === "current") {
        resolveSpecSettled();
      }
    });
    if (specHandle.get()?.state === "current") {
      resolveSpecSettled();
    }
    await Promise.race([
      specSettledPromise,
      new Promise((_, reject) =>
        setTimeout(() => reject(new Error("Timed out waiting for Step 7b 304 polling")), 5000),
      ),
    ]);
    await turn();
    const settledState = specHandle.get()?.state ?? null;
    const settledRev = specHandle.get()?.revision ?? null;
    unsubSpec();
    specHandle.release();

    // 7c. Review A regressions (A2, A4, A6):
    // - A2a: Non-speculative acquire arriving while speculative GET is in flight upgrades auto-POST to `{}`.
    let releaseMidReadGet = () => {};
    const midReadGetGate = new Promise((resolve) => {
      releaseMidReadGet = resolve;
    });
    let midReadGetEntered = false;
    const midReadPosts = [];
    const midReadFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
        midReadPosts.push(init.body ? JSON.parse(String(init.body)) : {});
        return makeResponse(200, {
          refresh: "not_due",
          activity: sampleGhActivity({ state: "current", refreshing: false, revision: "mid-1" }),
        });
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        midReadGetEntered = true;
        await midReadGetGate;
        return makeResponse(
          200,
          sampleGhActivity({ state: "stale", refreshing: false, revision: "mid-0" }),
        );
      }
      throw new Error(`Unexpected Step 7c-mid fetch ${method} ${u}`);
    };
    const midReadStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-mid-1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(midReadStore, {
      fetch: midReadFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    const midSpec = midReadStore.projection(
      { name: "github-activity", params: { window: "30d" } },
      { speculative: true },
    );
    await waitForCondition(
      () => midReadGetEntered && midReadPosts.length === 0,
      "mid-read speculative GET",
    );
    // Visible tab joins while speculative GET is still in flight.
    const midVisible = midReadStore.projection({
      name: "github-activity",
      params: { window: "30d" },
    });
    releaseMidReadGet();
    await waitForCondition(() => midVisible.get()?.state === "current", "mid-read upgrade settle");
    assert.deepEqual(midReadPosts, [{}]);
    midSpec.release();
    midVisible.release();

    // - A2b: Visible tab joining while speculative POST is in flight aborts speculative POST via cancelWork()
    //   so stale `not_due` never clobbers the upgraded `202 started` refresh and no poll timer leaks.
    let specPostAborted = false;
    let resolveSpecPostEntered = () => {};
    const specPostEntered = new Promise((resolve) => {
      resolveSpecPostEntered = resolve;
    });
    let releaseSpecPost = () => {};
    const specPostGate = new Promise((resolve) => {
      releaseSpecPost = resolve;
    });
    const concurrentPosts = [];
    let concurrentGetCount = 0;
    const concurrentFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
        const body = init.body ? JSON.parse(String(init.body)) : {};
        concurrentPosts.push(body);
        if (body.speculative === true) {
          init.signal?.addEventListener("abort", () => {
            specPostAborted = true;
          });
          resolveSpecPostEntered();
          await specPostGate;
          return makeResponse(200, {
            refresh: "not_due",
            activity: sampleGhActivity({ state: "stale", refreshing: false, revision: "c-0" }),
          });
        }
        return makeResponse(202, {
          refresh: "started",
          activity: sampleGhActivity({ state: "stale", refreshing: true, revision: "c-0" }),
        });
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        concurrentGetCount += 1;
        if (concurrentGetCount === 1) {
          return makeResponse(
            200,
            sampleGhActivity({ state: "stale", refreshing: false, revision: "c-0" }),
          );
        }
        return makeResponse(
          200,
          sampleGhActivity({ state: "current", refreshing: false, revision: "c-2" }),
        );
      }
      throw new Error(`Unexpected Step 7c-conc fetch ${method} ${u}`);
    };
    const concStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-conc-1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(concStore, {
      fetch: concurrentFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    const concSpec = concStore.projection(
      { name: "github-activity", params: { window: "30d" } },
      { speculative: true },
    );
    await specPostEntered;
    const concVisible = concStore.projection({
      name: "github-activity",
      params: { window: "30d" },
    });
    assert.equal(specPostAborted, true, "speculative POST must be aborted on visible upgrade");
    releaseSpecPost();
    await waitForCondition(
      () => concVisible.get()?.state === "current" && concVisible.get()?.revision === "c-2",
      "upgraded non-speculative refresh settlement",
    );
    assert.deepEqual(concurrentPosts, [{ speculative: true }, {}]);
    concSpec.release();
    concVisible.release();

    // - A4: Stylesheet <link> load error resolves without poisoning loadedSheets/settledSheets and retries cleanly.
    const makeSheetDoc = () => {
      const headLinks = [];
      const docMock = {
        head: {
          append(node) {
            headLinks.push(node);
            if (headLinks.length === 1) {
              queueMicrotask(() => node._emit("error"));
            } else {
              node.sheet = {};
              queueMicrotask(() => node._emit("load"));
            }
          },
        },
        querySelector() {
          return headLinks.find((n) => n._connected) ?? null;
        },
        createElement() {
          const listeners = new Map();
          const el = {
            rel: "",
            href: "",
            sheet: null,
            _connected: true,
            addEventListener(type, fn) {
              listeners.set(type, fn);
            },
            remove() {
              el._connected = false;
            },
            _emit(type) {
              listeners.get(type)?.();
            },
          };
          return el;
        },
      };
      return { docMock, headLinks };
    };
    const { docMock: actSheetDoc, headLinks: actSheetLinks } = makeSheetDoc();
    await activityView.ensureActivityStyles(actSheetDoc);
    assert.equal(actSheetLinks.length, 1);
    assert.equal(actSheetLinks[0]._connected, false, "failed stylesheet link must be removed");
    await activityView.ensureActivityStyles(actSheetDoc);
    assert.equal(actSheetLinks.length, 2, "subsequent mount must retry after stylesheet error");
    assert.equal(actSheetLinks[1]._connected, true);

    // - A6: Switching to another cached updates filter key whose sources still mark github-activity
    //   pending refreshes that handle even when github-activity stays at the same revision.
    const keyUrls = [];
    let pullsUpdatesCount = 0;
    const pullsKindsParam = activityModel.findActivityKindGroup("pulls").kinds.join(",");
    const keyFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      keyUrls.push(`${method} ${u}`);
      if (u.startsWith("/api/updates")) {
        const isPulls = u.includes("kinds=");
        if (isPulls) {
          pullsUpdatesCount += 1;
        }
        const ghReady = !isPulls || pullsUpdatesCount >= 2;
        return makeResponse(200, {
          ...sampleUpdatesPage1({
            rows: [],
            generation: `gen-${isPulls ? "p" : "a"}-${pullsUpdatesCount}`,
          }),
          sources: [
            { id: "commits", state: "ready", covers_since: null, reason: null },
            {
              id: "github-activity",
              state: ghReady ? "ready" : "pending",
              covers_since: null,
              reason: ghReady ? null : "not_cached",
            },
          ],
        });
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        return makeResponse(
          200,
          sampleGhActivity({ state: "current", refreshing: false, revision: "same-rev-a6" }),
        );
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          last_refresh: null,
          attributions_by_git_id: {},
          attributions_by_oid: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      throw new Error(`Unexpected Step 7c-a6 fetch ${method} ${u}`);
    };
    const keyStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-a6-1", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(keyStore, {
      fetch: keyFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    // Pre-cache the `pulls` updates key with `github-activity: pending` while `all` gets `ready`.
    const prePulls = keyStore.projection({
      name: "updates",
      params: { window: "all", scope: "default", kinds: pullsKindsParam },
    });
    await waitForCondition(() => prePulls.get() !== undefined, "pre-cached pulls updates");
    prePulls.release();
    const keyDoc = createMiniDocument();
    const keyContainer = keyDoc.createElement("div");
    const keyHandle = await activityView.renderActivityView(
      keyContainer,
      { path: "" },
      { ...mb, objects: keyStore, filterControls: fc },
      { fetch: keyFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await waitForCondition(
      () => keyUrls.some((u) => u.includes("/api/plugin/github/activity")),
      "initial activity view github-activity settle",
    );
    // Click the Pulls kind chip -> switches to the previously cached `pulls` updates key ->
    // MUST refresh it once even though github-activity stayed at `same-rev-a6`!
    const pullsChip = keyContainer
      .querySelectorAll("button")
      .find((b) => b.dataset?.chipValue === "pulls");
    assert.ok(pullsChip, "expected pulls kind chip");
    pullsChip.click();
    await waitForCondition(
      () => pullsUpdatesCount >= 2,
      "A6 refresh of switched cached updates key",
    );
    keyHandle.dispose();

    sandbox.METABROWSER_REPOSITORY_CONTEXT = prevCtx;
    sandbox.METABROWSER_SOURCE_PIN = prevPin;

    // Notifications should NOT include extra ticks for the two 304 responses!
    const refreshingNotificationCount = notifications.filter((n) => n.refreshing === true).length;
    assert.deepEqual(postBodies, [{ speculative: true }]);
    assert.equal(seenIfNoneMatch.length, 3);
    assert.equal(settledState, "current");
    assert.equal(settledRev, "rev-2");
    assert.equal(
      refreshingNotificationCount,
      2,
      `expected only POST-202 + poll-1 notifications (0 on 304 polls), got ${JSON.stringify(notifications)}`,
    );

    steps.push({
      step: "mb-qdt9 flicker kill, zero duplicate updates race, 304 ETag polling, and speculative refresh",
      recreatedLoading: loadingNodePreserved ? 0 : 1,
      updatesGetsWhileStalePrePost,
      updatesGetsAfterGhSettled,
      ghGetCount,
      speculativePostBody: postBodies[0] ?? null,
      ifNoneMatchCount: seenIfNoneMatch.length,
      refreshingNotificationCount,
      settledState,
      settledRev,
      midReadUpgradePosts: midReadPosts,
      concurrentSpecPostAborted: specPostAborted,
      stylesheetRetrySucceeded: actSheetLinks.length === 2 && actSheetLinks[1]._connected === true,
      switchedUpdatesKeyRefreshed: pullsUpdatesCount >= 2,
    });
  }

  // ── Step 8: mb-05s5 mount settlement after Overview idle preload & Load more stale-cursor retry ──
  {
    const waitForCondition = async (predicate, label, timeoutMs = 5000) => {
      const deadline = Date.now() + timeoutMs;
      while (!predicate()) {
        if (Date.now() >= deadline) {
          throw new Error(`Timed out waiting for ${label}`);
        }
        await new Promise((r) => setTimeout(r, 5));
      }
      await turn();
    };
    const prevCtx = sandbox.METABROWSER_REPOSITORY_CONTEXT;
    const prevPin = sandbox.METABROWSER_SOURCE_PIN;
    sandbox.METABROWSER_REPOSITORY_CONTEXT = {
      repository: "github.com/octo/demo",
      host: "github.com",
      owner: "octo",
      name: "demo",
      default_branch: "main",
    };
    sandbox.METABROWSER_SOURCE_PIN = null;

    let mountUpdatesCalls = 0;
    let window7dUpdatesCalls = 0;
    let ghPreloaded = false;
    const mountFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/updates")) {
        if (u.includes("window=7d")) {
          window7dUpdatesCalls += 1;
          return makeResponse(200, {
            ...sampleUpdatesPage1({ generation: "upd-7d-ready", next_after: null }),
            sources: [
              { id: "commits", state: "ready", covers_since: null, reason: null },
              { id: "github-activity", state: "ready", covers_since: null, reason: null },
            ],
          });
        }
        mountUpdatesCalls += 1;
        if (!ghPreloaded) {
          // Overview cached a local-Git-only snapshot before github-activity finished.
          return makeResponse(200, {
            ...sampleUpdatesPage1({
              generation: "upd-pre-gh",
              rows: [sampleUpdatesPage1().rows[0]],
              next_after: null,
            }),
            sources: [
              { id: "commits", state: "ready", covers_since: null, reason: null },
              { id: "github-activity", state: "pending", covers_since: null, reason: "not_cached" },
            ],
          });
        }
        return makeResponse(200, {
          ...sampleUpdatesPage1({ generation: "upd-post-gh", next_after: null }),
          sources: [
            { id: "commits", state: "ready", covers_since: null, reason: null },
            { id: "github-activity", state: "ready", covers_since: null, reason: null },
          ],
        });
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        if (u.includes("window=7d")) {
          return makeResponse(
            200,
            sampleGhActivity({ state: "current", refreshing: false, revision: "rev-7d-distinct" }),
          );
        }
        ghPreloaded = true;
        return makeResponse(
          200,
          sampleGhActivity({ state: "current", refreshing: false, revision: "rev-preloaded-05s5" }),
        );
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          last_refresh: null,
          attributions_by_git_id: {},
          attributions_by_oid: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      throw new Error(`Unexpected Step 8 mount fetch ${method} ${u}`);
    };

    const mountStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-05s5-1", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(mountStore, {
      fetch: mountFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });

    // Simulate preloaded `updates` (local-only, github-activity: pending) and idle-preloaded
    // `github-activity` settling to `current` BEFORE Activity mounts on its default `all` window.
    const overviewUpdates = mountStore.projection({
      name: "updates",
      params: { window: "all", scope: "default" },
    });
    await waitForCondition(() => overviewUpdates.freshness() === "current", "overview updates");
    const idleGh = mountStore.projection(
      { name: "github-activity", params: { window: "all" } },
      { speculative: true },
    );
    await waitForCondition(() => idleGh.freshness() === "current", "idle github-activity");
    const updatesBeforeMount = mountUpdatesCalls;

    // Mount Activity while both projections are already `"current"` and idle.
    const actDoc = createMiniDocument();
    const actContainer = actDoc.createElement("div");
    const actHandle = await activityView.renderActivityView(
      actContainer,
      { path: "" },
      { ...mb, objects: mountStore, filterControls: fc },
      { fetch: mountFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await waitForCondition(
      () =>
        mountUpdatesCalls >= updatesBeforeMount + 1 &&
        actContainer.querySelectorAll(".mb-object-item").length >= 3,
      "mb-05s5 mount refreshes stale updates when github-activity is already current",
    );
    const updatesAfterFirstMount = mountUpdatesCalls;
    const rowsAfterFirstMount = actContainer.querySelectorAll(".mb-object-item").length;
    actHandle.dispose();

    // Second mount after `updates` already has `github-activity: ready` must NOT re-fetch.
    const actContainer2 = actDoc.createElement("div");
    const actHandle2 = await activityView.renderActivityView(
      actContainer2,
      { path: "" },
      { ...mb, objects: mountStore, filterControls: fc },
      { fetch: mountFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await turn();
    const updatesAfterSecondMount = mountUpdatesCalls;

    // A2: Switching time windows to `7d` (different github-activity revision, already ready updates)
    // resets per-window revision tracking and must NOT fire a duplicate 7d `/api/updates` fetch.
    const window7dChip = actContainer2
      .querySelectorAll("button")
      .find((b) => b.dataset?.chipValue === "7d");
    assert.ok(window7dChip, "expected 7d time window chip for A2 check");
    window7dChip.click();
    await waitForCondition(() => window7dUpdatesCalls >= 1, "7d updates initial load");
    await turn();
    actHandle2.dispose();
    overviewUpdates.release();
    idleGh.release();

    // Load more stale-cursor recovery: clicking Load more on a stale generation restarts
    // page 1 inside the projection and automatically follows up once for page 2.
    let staleLoadMoreAttempts = 0;
    let freshPage2Calls = 0;
    const lmFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/updates")) {
        if (u.includes("after=cursor-gen-1")) {
          staleLoadMoreAttempts += 1;
          return makeResponse(409, { code: "updates_stale", error: "Cursor expired." });
        }
        if (u.includes("after=cursor-gen-2")) {
          freshPage2Calls += 1;
          return makeResponse(200, sampleUpdatesPage2({ generation: "upd-lm-2" }));
        }
        if (staleLoadMoreAttempts === 0) {
          return makeResponse(
            200,
            sampleUpdatesPage1({ generation: "upd-lm-1", next_after: "cursor-gen-1" }),
          );
        }
        return makeResponse(
          200,
          sampleUpdatesPage1({ generation: "upd-lm-2", next_after: "cursor-gen-2" }),
        );
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        return makeResponse(
          200,
          sampleGhActivity({ state: "current", refreshing: false, revision: "rev-lm-1" }),
        );
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          last_refresh: null,
          attributions_by_git_id: {},
          attributions_by_oid: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      throw new Error(`Unexpected Step 8 load-more fetch ${method} ${u}`);
    };
    const lmStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-05s5-2", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(lmStore, {
      fetch: lmFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    const lmDoc = createMiniDocument();
    const lmContainer = lmDoc.createElement("div");
    const lmHandle = await activityView.renderActivityView(
      lmContainer,
      { path: "" },
      { ...mb, objects: lmStore, filterControls: fc },
      { fetch: lmFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await waitForCondition(
      () => lmContainer.querySelectorAll(".mb-object-item").length === 3,
      "initial load-more page 1",
    );
    const lmSentinel = lmContainer.querySelector(
      ".folder-activity-pagination-sentinel .mb-infinite-scroll-sentinel",
    );
    assert.ok(lmSentinel, "expected infinite-scroll sentinel for stale-cursor recovery");
    // Near the top (<= 120px on a short page 1): silently recovers from 409 updates_stale and fetches page 2.
    lmContainer.scrollHeight = 800;
    lmContainer.scrollTop = 40;
    lmContainer.dispatchEvent({ type: "scroll" });
    await waitForCondition(
      () => freshPage2Calls === 1 && lmContainer.querySelectorAll(".mb-object-item").length === 4,
      "Auto-scroll near top recovers from 409 updates_stale and appends page 2 cleanly",
    );
    const rowsAfterStaleLoadMore = lmContainer.querySelectorAll(".mb-object-item").length;
    lmHandle.dispose();

    // A1+A2: A bare refresh superseding an in-flight Load more must NOT be mistaken for a
    // `409 updates_stale` restart or trigger a spurious page 2 fetch on the new generation.
    let releaseSupersededPage2 = null;
    let spuriousPage2AfterSupersede = 0;
    let supPage1Calls = 0;
    const supFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/updates")) {
        if (u.includes("after=sup-cur-1")) {
          await new Promise((resolve) => {
            releaseSupersededPage2 = resolve;
          });
          return makeResponse(200, sampleUpdatesPage2({ generation: "upd-sup-1" }));
        }
        if (u.includes("after=sup-cur-2")) {
          spuriousPage2AfterSupersede += 1;
          return makeResponse(200, sampleUpdatesPage2({ generation: "upd-sup-2" }));
        }
        supPage1Calls += 1;
        if (supPage1Calls === 1) {
          return makeResponse(
            200,
            sampleUpdatesPage1({ generation: "upd-sup-1", next_after: "sup-cur-1" }),
          );
        }
        return makeResponse(
          200,
          sampleUpdatesPage1({ generation: "upd-sup-2", next_after: "sup-cur-2" }),
        );
      }
      if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
        return makeResponse(
          200,
          sampleGhActivity({ state: "current", refreshing: false, revision: "rev-sup-1" }),
        );
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          last_refresh: null,
          attributions_by_git_id: {},
          attributions_by_oid: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      throw new Error(`Unexpected Step 8 supersede fetch ${method} ${u}`);
    };
    const supStore = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-05s5-3", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(supStore, {
      fetch: supFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    const supDoc = createMiniDocument();
    const supContainer = supDoc.createElement("div");
    const supHandle = await activityView.renderActivityView(
      supContainer,
      { path: "" },
      { ...mb, objects: supStore, filterControls: fc },
      { fetch: supFetch, nowMs: NOW_MS, useUtcDaySections: true },
    );
    await waitForCondition(
      () => supContainer.querySelectorAll(".mb-object-item").length === 3,
      "superseded load-more initial page 1",
    );
    const supSentinel = supContainer.querySelector(
      ".folder-activity-pagination-sentinel .mb-infinite-scroll-sentinel",
    );
    assert.ok(supSentinel, "expected infinite-scroll sentinel for supersede check");
    supContainer.scrollTop = 1200;
    supContainer.dispatchEvent({ type: "scroll" });
    await waitForCondition(
      () => typeof releaseSupersededPage2 === "function",
      "load more in flight",
    );
    // Bare refresh supersedes the in-flight pagination and lands generation `upd-sup-2` on page 1.
    supContainer.scrollTop = 0;
    const supProj = supStore.projection({
      name: "updates",
      params: { window: "all", scope: "default" },
    });
    await supProj.refresh();
    supProj.release();
    // Now resolve the old superseded page 2 fetch (without abort-throwing).
    releaseSupersededPage2();
    await turn();
    await turn();
    supHandle.dispose();

    sandbox.METABROWSER_REPOSITORY_CONTEXT = prevCtx;
    sandbox.METABROWSER_SOURCE_PIN = prevPin;

    steps.push({
      step: "mb-05s5 mount settlement after Overview idle preload and Load more stale-cursor recovery",
      updatesBeforeMount,
      updatesAfterFirstMount,
      rowsAfterFirstMount,
      updatesAfterSecondMount,
      window7dUpdatesCalls,
      staleLoadMoreAttempts,
      freshPage2Calls,
      rowsAfterStaleLoadMore,
      spuriousPage2AfterSupersede,
    });
  }

  // ── Step 9: Verb-first layout, Associated events (inline + lazy + stack sub-group),
  //    Comments & Stacks chips, auto-ungroup + Raw toggle + provenance, source-horizon divider,
  //    end-of-window expansion, and scrolled-down non-disruptive stale banner ──
  {
    const waitFor = async (predicate, label, timeoutMs = 5000) => {
      const deadline = Date.now() + timeoutMs;
      while (!predicate()) {
        if (Date.now() >= deadline) {
          throw new Error(`Timed out waiting for ${label}`);
        }
        await new Promise((r) => setTimeout(r, 5));
      }
      await turn();
    };

    const p2Doc = createMiniDocument();
    const p2Pane = p2Doc.createElement("div");
    p2Pane.setAttribute("id", "preview-pane");
    p2Pane.clientHeight = 700;
    const p2Container = p2Doc.createElement("div");
    p2Container.className = "content-body folder-activity-host";
    p2Pane.appendChild(p2Container);
    p2Doc.body.replaceChildren(p2Pane);

    const p2Requests = [];
    const p2NavigatedRoutes = [];
    let itemEventCalls = 0;
    let triggerScrolledStale = false;

    const stackRow = {
      type: "event",
      id: "pull-stack/12/stack-merged@2026-12-20T17:00:00Z",
      href: "/stack/12",
      title: "Stack #12: Polish buttons and guide",
      updated_at: "2026-12-20T17:00:00Z",
      kind: "stack-merged",
      tier: 1,
      verb: "landed stack",
      subject: { type: "pull-stack", id: "12" },
      actor: {
        name: "Alice Octocat",
        login: "OctoAlice",
        avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
      },
      detail: {
        stack_number: 12,
        base_ref: "main",
        pr_count: 2,
        pr_numbers: [40, 41],
        complete_stack: true,
        comments_count: 5,
      },
      associated_count: 4,
      associated_truncated: false,
      associated: [
        {
          type: "event",
          id: "pull-request/40/merged@2026-12-20T16:55:00Z",
          href: "/pull/40",
          title: "Fix header 2-line title overlap",
          updated_at: "2026-12-20T16:55:00Z",
          kind: "merged",
          tier: 1,
          verb: "merged",
          subject: { type: "pull-request", id: "40" },
          actor: { name: "alice-laptop", contributor_id: "git:aaaaaaaaaaaa" },
          detail: { number: 40, merge_commit_short: "a08df25", comments_count: 3 },
        },
        {
          type: "event",
          id: "pull-request/41/merged@2026-12-20T17:00:00Z",
          href: "/pull/41",
          title: "Polish buttons and guide",
          updated_at: "2026-12-20T17:00:00Z",
          kind: "merged",
          tier: 1,
          verb: "merged",
          subject: { type: "pull-request", id: "41" },
          actor: { name: "Alice Octocat", login: "OctoAlice" },
          detail: { number: 41, merge_commit_short: "0ed9dcb" },
        },
        {
          type: "event",
          id: `commit/${COMMIT_1}/commit@2026-12-20T16:55:00Z`,
          href: `/commit/${COMMIT_1}`,
          title: "Merge pull request #40",
          updated_at: "2026-12-20T16:55:00Z",
          kind: "commit",
          tier: 2,
          verb: "merged commit",
          subject: { type: "commit", id: COMMIT_1 },
          actor: { name: "alice-laptop", contributor_id: "git:aaaaaaaaaaaa" },
          detail: { short_id: "1111111", is_merge: true },
        },
        {
          type: "event",
          id: "ref/refs/heads/stack/fix-1/branch-deleted@2026-12-20T17:01:00Z",
          href: "/view/",
          title: "stack/fix-1",
          updated_at: "2026-12-20T17:01:00Z",
          kind: "branch-deleted",
          tier: 3,
          verb: "deleted branch",
          subject: { type: "ref", id: "refs/heads/stack/fix-1" },
          actor: { name: "Alice Octocat", login: "OctoAlice" },
          detail: { branch: "stack/fix-1" },
        },
      ],
    };

    const truncatedPrRow = {
      type: "event",
      id: "pull-request/42/merged@2026-12-20T16:00:00Z",
      href: "/pull/42",
      title: "Enclose wrapped button text",
      updated_at: "2026-12-20T16:00:00Z",
      kind: "merged",
      tier: 1,
      verb: "merged",
      subject: { type: "pull-request", id: "42" },
      actor: {
        name: "Alice Octocat",
        login: "OctoAlice",
        avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
      },
      detail: {
        number: 42,
        base_ref: "main",
        merge_commit_short: "29e3a2f",
        comments_count: 4,
        stack_number: 12,
        stack_position: 1,
        stack_size: 3,
      },
      associated_count: 2,
      associated_truncated: true,
      associated: [
        {
          type: "event",
          id: `commit/${COMMIT_2}/commit@2026-12-20T16:00:00Z`,
          href: `/commit/${COMMIT_2}`,
          title: "Merge pull request #42",
          updated_at: "2026-12-20T16:00:00Z",
          kind: "commit",
          tier: 2,
          verb: "merged commit",
          subject: { type: "commit", id: COMMIT_2 },
          actor: { name: "Alice Octocat", login: "OctoAlice" },
          detail: { short_id: "2222222", is_merge: true },
        },
      ],
    };

    const olderCommitRow = {
      type: "event",
      id: `commit/${COMMIT_3}/commit@2026-11-15T10:00:00Z`,
      href: `/commit/${COMMIT_3}`,
      title: "Initial parser setup",
      updated_at: "2026-11-15T10:00:00Z",
      kind: "commit",
      tier: 2,
      verb: "committed",
      subject: { type: "commit", id: COMMIT_3 },
      actor: { name: "Bob", login: "bob" },
      detail: { short_id: "3333333" },
    };

    const rawCommitWithProvenance = {
      type: "event",
      id: `commit/${COMMIT_2}/commit@2026-12-20T16:00:00Z`,
      href: `/commit/${COMMIT_2}`,
      title: "Merge pull request #42",
      updated_at: "2026-12-20T16:00:00Z",
      kind: "commit",
      tier: 2,
      verb: "merged commit",
      subject: { type: "commit", id: COMMIT_2 },
      actor: { name: "Alice Octocat", login: "OctoAlice" },
      detail: {
        short_id: "2222222",
        is_merge: true,
        parent_event: {
          type: "event",
          id: truncatedPrRow.id,
          kind: "merged",
          title: "Enclose wrapped button text",
          href: "/pull/42",
        },
      },
    };

    const rawTagWithReleaseProvenance = {
      type: "event",
      id: "ref/refs/tags/v2.0.0/tag-created@2026-12-19T12:00:00Z",
      href: `/commit/${COMMIT_1}`,
      title: "v2.0.0",
      updated_at: "2026-12-19T12:00:00Z",
      kind: "tag-created",
      tier: 2,
      verb: "tagged",
      subject: { type: "ref", id: "refs/tags/v2.0.0" },
      actor: { name: "Alice Octocat", login: "OctoAlice" },
      detail: {
        tag_name: "v2.0.0",
        oid: COMMIT_1,
        parent_event: {
          type: "event",
          id: "ev-rel-v2",
          kind: "release",
          title: "v2.0.0",
          href: "/view/",
        },
      },
    };

    const p2CountsGrouped = {
      "stack-merged": 1,
      merged: 1,
      comment: 2,
      commit: 1,
    };
    const p2CountsRaw = {
      merged: 3,
      comment: 2,
      commit: 4,
      "branch-deleted": 2,
      "tag-created": 1,
      release: 1,
    };

    const p2Fetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      p2Requests.push(`${method} ${u}`);
      if (u.startsWith("/api/updates/item")) {
        itemEventCalls += 1;
        return makeResponse(200, {
          is_repo: true,
          generation: "p2-gen-1",
          item: truncatedPrRow,
          member_summaries: [],
          associated_events: [
            truncatedPrRow.associated[0],
            {
              type: "event",
              id: "ref/refs/heads/feat/buttons/branch-deleted@2026-12-20T16:02:00Z",
              href: "/view/",
              title: "feat/buttons",
              updated_at: "2026-12-20T16:02:00Z",
              kind: "branch-deleted",
              tier: 3,
              verb: "deleted branch",
              subject: { type: "ref", id: "refs/heads/feat/buttons" },
              actor: { name: "Alice Octocat", login: "OctoAlice" },
              detail: { branch: "feat/buttons" },
            },
          ],
        });
      }
      if (u.startsWith("/api/updates")) {
        if (u.includes("after=p2-cur-1") && triggerScrolledStale) {
          return makeResponse(409, { code: "updates_stale", error: "Feed updated." });
        }
        if (u.includes("kinds=commit%2Cpush") || u.includes("kinds=commit,push")) {
          return makeResponse(200, {
            ...sampleUpdatesPage1({
              generation: "p2-gen-commits",
              grouped: false,
              next_after: null,
              counts_by_kind: p2CountsGrouped,
              raw_counts_by_kind: p2CountsRaw,
              rows: [rawCommitWithProvenance, olderCommitRow],
            }),
          });
        }
        if (u.includes("grouped=0")) {
          return makeResponse(200, {
            ...sampleUpdatesPage1({
              generation: "p2-gen-raw",
              grouped: false,
              next_after: null,
              counts_by_kind: p2CountsRaw,
              raw_counts_by_kind: p2CountsRaw,
              rows: [rawCommitWithProvenance, rawTagWithReleaseProvenance],
            }),
          });
        }
        if (u.includes("window=30d")) {
          return makeResponse(200, {
            ...sampleUpdatesPage1({
              window: "30d",
              generation: "p2-gen-30d",
              next_after: null,
              counts_by_kind: p2CountsGrouped,
              raw_counts_by_kind: p2CountsRaw,
              rows: [stackRow, truncatedPrRow],
            }),
          });
        }
        if (u.includes("window=90d")) {
          return makeResponse(200, {
            ...sampleUpdatesPage1({
              window: "90d",
              generation: "p2-gen-90d",
              next_after: null,
              counts_by_kind: p2CountsGrouped,
              raw_counts_by_kind: p2CountsRaw,
              rows: [stackRow, truncatedPrRow, olderCommitRow],
            }),
          });
        }
        return makeResponse(200, {
          ...sampleUpdatesPage1({
            window: "all",
            generation: "p2-gen-1",
            anchored_now: 1766246399,
            next_after: "p2-cur-1",
            counts_by_kind: p2CountsGrouped,
            raw_counts_by_kind: p2CountsRaw,
            rows: [stackRow, truncatedPrRow, olderCommitRow],
          }),
        });
      }
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, sampleGhActivity({ revision: "p2-gh-1" }));
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          last_refresh: null,
          attributions_by_git_id: { "git:aaaaaaaaaaaa": "OctoAlice" },
          attributions_by_oid: {},
          profiles: {
            OctoAlice: {
              login: "OctoAlice",
              name: "Alice Octocat",
              avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
              is_bot: false,
            },
          },
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      throw new Error(`Unexpected Step 9 fetch ${method} ${u}`);
    };

    const p2Store = attachRealMountList(
      storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-p2-full", repository: "github.com/octo/demo" }),
      }),
    );
    storeApi.registerPulseProjections(p2Store, {
      fetch: p2Fetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const p2Mb = {
      ...mb,
      objects: p2Store,
      filterControls: fc,
      sanitizeHtml: (html) => String(html),
      navigation: {
        ...mb.navigation,
        openRoute(route) {
          p2NavigatedRoutes.push(route);
          return true;
        },
      },
      viewState: {
        subscribeActive(_el, fn) {
          fn(true);
          return () => {};
        },
      },
      mountCounterpart: () => Promise.resolve(),
    };

    const p2Handle = await activityView.renderActivityView(p2Container, { path: "" }, p2Mb, {
      fetch: p2Fetch,
      nowMs: NOW_MS,
      useUtcDaySections: true,
    });
    await p2Handle.ready;
    await waitFor(
      () => p2Container.querySelectorAll(".mb-object-item").length === 3,
      "Step 9 initial 3 feed rows",
    );

    // 9a. Default window is `All`, verb badges & merged PR check icon & comment tally & source horizon!
    const defaultWindowChipChecked =
      p2Container
        .querySelectorAll("button")
        .find(
          (b) =>
            b.getAttribute("data-chip-key") === "activity-window" &&
            b.getAttribute("data-chip-value") === "all",
        )
        ?.getAttribute("aria-checked") === "true";
    const chipSummary = p2Container
      .querySelectorAll(".folder-activity-kind-chip")
      .map((el) => `${el.getAttribute("data-chip-value")}:${el.textContent.trim()}`);
    const horizonDividerText =
      p2Container.querySelector(".mb-object-divider")?.textContent.trim() ?? null;
    const pr42Item = p2Container
      .querySelectorAll(".mb-object-item")
      .find((el) => el.dataset?.objectId === truncatedPrRow.id);
    const pr42MergedCheckGlyph = (
      pr42Item?.querySelector(".folder-activity-feed-icon")?.innerHTML ?? ""
    ).includes("m15 6.5 2 2 4-4");
    const pr42CommentTally = pr42Item?.querySelector(".folder-activity-comment-tally");
    const pr42CommentText = pr42CommentTally?.textContent.trim() ?? null;
    // Wide Activity row keeps upper-right `#N` in trail with canonical `[LayersIcon] 1/3`
    // stack pill directly below it (`mb-p8gs`), and `[Actor] [into base] ... [Age] [💬 N]` in meta.
    const pr42Meta = pr42Item?.querySelector(".mb-object-slot-meta");
    const pr42Trail = pr42Item?.querySelector(".mb-object-slot-trail");
    const pr42MetaChildren = pr42Meta?.children ?? [];
    const pr42ActorIdx = pr42MetaChildren.findIndex((el) =>
      el.classList?.contains("folder-activity-feed-actor-slot"),
    );
    const pr42TargetIdx = pr42MetaChildren.findIndex((el) =>
      el.classList?.contains("folder-activity-feed-target"),
    );
    const pr42AgeIdx = pr42MetaChildren.findIndex((el) =>
      el.classList?.contains("folder-activity-feed-age"),
    );
    const pr42CommentIdx = pr42MetaChildren.findIndex((el) =>
      el.classList?.contains("folder-activity-comment-tally"),
    );
    assert.ok(
      pr42ActorIdx >= 0 &&
        pr42TargetIdx > pr42ActorIdx &&
        pr42AgeIdx > pr42TargetIdx &&
        pr42CommentIdx > pr42AgeIdx,
      `expected [Actor] -> [into main] -> [Age] -> [💬 N] in Activity meta slot (got ${pr42ActorIdx}, ${pr42TargetIdx}, ${pr42AgeIdx}, ${pr42CommentIdx})`,
    );
    assert.equal(
      pr42Item?.querySelector(".folder-activity-feed-pill"),
      null,
      "invented .folder-activity-feed-pill is retired",
    );
    assert.equal(
      pr42Trail?.querySelector(".folder-activity-feed-age"),
      null,
      "Activity trail slot keeps upper-right #N without duplicating age",
    );
    assert.equal(
      pr42Trail?.querySelector(".folder-activity-entity-ref")?.textContent.trim(),
      "#42",
    );
    const pr42StackPill = pr42Trail?.querySelector(".folder-activity-stack-pill");
    assert.ok(
      pr42StackPill && !pr42StackPill.hidden,
      "stacked PR shows canonical stack pill below #42",
    );
    assert.equal(pr42StackPill.textContent.trim(), "1/3");
    assert.equal(pr42StackPill.getAttribute("data-tip-text"), "Stack #12, position 1 of 3");
    assert.equal(pr42StackPill.getAttribute("data-stack-href"), "/stack/12");
    assert.ok(
      (pr42StackPill.querySelector(".folder-activity-stack-icon")?.innerHTML ?? "").includes(
        "<svg",
      ),
      "stack pill renders layers SVG icon",
    );
    const routesBeforeStackClick = p2NavigatedRoutes.length;
    pr42StackPill.click();
    assert.deepEqual(p2NavigatedRoutes.slice(routesBeforeStackClick), ["/stack/12"]);
    p2NavigatedRoutes.length = routesBeforeStackClick;
    pr42CommentTally?.click();

    // Verify harmonized semantic verb tones & icons (`mb-bg33`) directly through describeFeedRow.
    const checkVerb = (kind, detail, expectedIcon, expectedTone) => {
      const desc = activityModel.describeFeedRow(
        {
          type: "event",
          id: `check:${kind}:${JSON.stringify(detail)}`,
          kind,
          title: "Test event",
          href: "/pull/1",
          updated_at: "2026-12-20T17:00:00Z",
          detail,
        },
        {},
      );
      assert.equal(desc.icon, expectedIcon, `${kind} icon`);
      assert.equal(desc.verbTone, expectedTone, `${kind} tone`);
    };
    checkVerb("opened", { number: 1 }, "pull", "success");
    checkVerb("opened", { number: 1, draft: true }, "gitPullRequestDraft", "neutral");
    checkVerb("opened", { number: 1, action: "reopened" }, "pull", "success");
    checkVerb("ready-for-review", { number: 1 }, "pull", "success");
    checkVerb("issue-opened", { number: 2 }, "issue", "success");
    checkVerb("issue-opened", { number: 2, action: "reopened" }, "issue", "success");
    checkVerb("stack-opened", { stack_number: 5, pr_count: 2 }, "layers", "success");
    checkVerb("approved", { number: 1 }, "fileCheck", "success");
    checkVerb("changes-requested", { number: 1 }, "fileDiff", "danger");
    checkVerb("commit", { short_id: "abcdef1" }, "gitCommitVertical", "neutral");

    // 9b. Inline complete `Associated events (4)` on landed stack -> ZERO `/api/updates/item` fetch,
    //     member PRs directly visible + pre-collapsed sub-disclosure (`1 merge commit, 1 deleted branch`).
    const stackItem = p2Container
      .querySelectorAll(".mb-object-item")
      .find((el) => el.dataset?.objectId === stackRow.id);
    const stackDisclosure = stackItem?.querySelector(".mb-object-disclosure");
    const stackDisclosureLabel = stackDisclosure?.textContent.trim() ?? null;
    stackDisclosure?.click();
    await turn();
    const itemCallsAfterInlineExpand = itemEventCalls;
    const stackPrItems =
      stackItem.querySelector(".folder-activity-associated-list")?.children ?? [];
    const stackPrTitles = stackPrItems
      .map((li) => li.querySelector(".folder-activity-child-title")?.textContent.trim() ?? "")
      .filter(Boolean);
    // Associated PR child row #40 carries `[Actor] -> [Age] -> [💬 3] -> [#40]` (`mb-2zu1`).
    const pr40ChildRow = stackPrItems[0]?.querySelector(".folder-activity-associated-row");
    const pr40ChildParts = pr40ChildRow?.children ?? [];
    const pr40ChildActorIdx = pr40ChildParts.findIndex((el) =>
      el.classList?.contains("folder-activity-child-actor"),
    );
    const pr40ChildAgeIdx = pr40ChildParts.findIndex((el) =>
      el.classList?.contains("folder-activity-child-age"),
    );
    const pr40ChildCommentIdx = pr40ChildParts.findIndex((el) =>
      el.classList?.contains("folder-activity-comment-tally"),
    );
    const pr40ChildRefIdx = pr40ChildParts.findIndex((el) =>
      el.classList?.contains("folder-activity-child-entity-ref"),
    );
    assert.ok(
      pr40ChildActorIdx >= 0 &&
        pr40ChildAgeIdx > pr40ChildActorIdx &&
        pr40ChildCommentIdx > pr40ChildAgeIdx &&
        pr40ChildRefIdx > pr40ChildCommentIdx,
      `expected [Actor] -> [Age] -> [💬 N] -> [#N] on associated PR row (got ${pr40ChildActorIdx}, ${pr40ChildAgeIdx}, ${pr40ChildCommentIdx}, ${pr40ChildRefIdx})`,
    );
    assert.equal(pr40ChildParts[pr40ChildCommentIdx]?.textContent.trim(), "3");
    assert.equal(pr40ChildParts[pr40ChildRefIdx]?.textContent.trim(), "#40");
    // Clicking `[💬 3]` on the associated child row navigates to `/pull/40#conversation`
    // without triggering parent row navigation; verify and restore `p2NavigatedRoutes`.
    const routesBeforeChildClick = p2NavigatedRoutes.length;
    pr40ChildParts[pr40ChildCommentIdx]?.click();
    assert.deepEqual(p2NavigatedRoutes.slice(routesBeforeChildClick), ["/pull/40#conversation"]);
    p2NavigatedRoutes.length = routesBeforeChildClick;
    const stackSubToggle = stackItem.querySelector(".folder-activity-sub-disclosure");
    const stackSubLabel = stackSubToggle?.textContent.trim() ?? null;
    const stackSubHasAriaControls = Boolean(stackSubToggle?.getAttribute("aria-controls"));
    stackSubToggle?.click();
    await turn();
    const stackSubRevealedCount = stackItem.querySelectorAll(
      ".folder-activity-sub-children-list .folder-activity-associated-item",
    ).length;

    // 9c. Truncated `Associated events (2)` on pull request #42 -> keyboard `ArrowRight` lazily fetches
    //     `/api/updates/item?type=event&...&now=1766246399`, then `ArrowLeft` collapses keeping focus!
    const pr42Link = pr42Item.querySelector(".mb-object-row");
    pr42Link.focus();
    pr42Link.dispatchEvent({ type: "focus" });
    pr42Link.dispatchEvent({
      type: "keydown",
      key: "ArrowRight",
      bubbles: true,
      altKey: false,
      ctrlKey: false,
      metaKey: false,
    });
    await waitFor(
      () =>
        itemEventCalls === 1 &&
        pr42Item.querySelectorAll(".folder-activity-associated-item").length === 2,
      "lazy /api/updates/item?type=event expansion",
    );
    const lazyItemRequestPinnedNow = p2Requests.some(
      (r) =>
        r.includes("/api/updates/item") && r.includes("type=event") && r.includes("now=1766246399"),
    );
    const pr42ExpandedChildCount = pr42Item.querySelectorAll(
      ".folder-activity-associated-item",
    ).length;
    pr42Link.dispatchEvent({
      type: "keydown",
      key: "ArrowLeft",
      bubbles: true,
      altKey: false,
      ctrlKey: false,
      metaKey: false,
    });
    await turn();
    const pr42CollapsedAfterLeft = pr42Item.getAttribute("aria-expanded") === "false";
    const pr42FocusKeptAfterLeft = p2Doc.activeElement === pr42Link;

    // 9d. Scrolled down + 409 updates_stale -> non-disruptive "New activity available." banner (no row wipe!).
    triggerScrolledStale = true;
    p2Pane.scrollTop = 1100;
    p2Pane.dispatchEvent({ type: "scroll" });
    await waitFor(
      () => Boolean(p2Container.querySelector(".folder-activity-stale-banner")),
      "scrolled-down stale banner",
    );
    const rowsPreservedOnScrolledStale = p2Container.querySelectorAll(".mb-object-item").length;
    triggerScrolledStale = false;
    p2Container.querySelector(".folder-activity-stale-refresh")?.click();
    await waitFor(
      () => !p2Container.querySelector(".folder-activity-stale-banner"),
      "stale banner cleared after Refresh click",
    );

    // 9e. Auto-ungroup on `Commits` chip (Tier-2 `kinds` without `grouped=0` so grouped counts
    // stay intact, + `"via #42"` provenance link click -> `/pull/42`).
    const commitsChip = p2Container
      .querySelectorAll(".folder-activity-kind-chip")
      .find((el) => el.getAttribute("data-chip-value") === "commits");
    commitsChip?.click();
    await waitFor(
      () => Boolean(p2Container.querySelector(".folder-activity-provenance")),
      "auto-ungrouped commits with provenance",
    );
    const commitsAutoUngroupedUrl = p2Requests.some(
      (r) => r.includes("kinds=commit") && !r.includes("grouped=0"),
    );
    const commitsProvenanceEl = p2Container.querySelector(".folder-activity-provenance");
    const commitsProvenanceLabel = commitsProvenanceEl?.textContent.trim() ?? null;
    commitsProvenanceEl?.click();

    // 9f. Return to `All` and toggle `Raw` (`grouped=0`) -> shows `via Release v2.0.0`!
    const allChip = p2Container
      .querySelectorAll(".folder-activity-kind-chip")
      .find((el) => el.getAttribute("data-chip-value") === "all");
    allChip?.click();
    await waitFor(
      () => p2Container.querySelector(".folder-activity-raw-toggle")?.hidden === false,
      "Raw toggle visible under All",
    );
    const rawChipBtn = p2Container.querySelector(".folder-activity-raw-chip");
    rawChipBtn?.click();
    await waitFor(
      () =>
        p2Container
          .querySelectorAll(".folder-activity-provenance")
          .some((el) => el.textContent.includes("via Release")),
      "Raw mode renders release provenance",
    );
    const rawProvenanceLabels = p2Container
      .querySelectorAll(".folder-activity-provenance")
      .map((el) => el.textContent.trim());
    // Turn Raw mode back off before testing end-of-window expansion on 30d.
    p2Container.querySelector(".folder-activity-raw-chip")?.click();
    await turn();

    // 9g. End-of-window footer on `30d` -> `Switch to 90d` & `Show all history`!
    const win30dBtn = p2Container
      .querySelectorAll("button")
      .find(
        (b) =>
          b.getAttribute("data-chip-key") === "activity-window" &&
          b.getAttribute("data-chip-value") === "30d",
      );
    win30dBtn?.click();
    await waitFor(
      () => p2Container.querySelector(".folder-activity-end-footer")?.hidden === false,
      "end-of-window footer on 30d",
    );
    const endFooterLabel30d =
      p2Container.querySelector(".folder-activity-end-label")?.textContent.trim() ?? null;
    const endExpandButtons30d = p2Container
      .querySelectorAll(".folder-activity-window-expand")
      .map((b) => b.textContent.trim());
    p2Container.querySelector('.folder-activity-window-expand[data-expand-window="90d"]')?.click();
    await waitFor(
      () => p2Requests.some((r) => r.includes("window=90d")),
      "Switch to 90d fetches 90d window",
    );
    const switchedTo90d = p2Requests.some((r) => r.includes("window=90d"));
    p2Handle.dispose();

    steps.push({
      step: "events UI: verb-first rows, associated events (inline/lazy/stack), chips, Raw toggle, provenance, horizon, and end-of-window",
      defaultWindowChipChecked,
      chipSummary,
      horizonDividerText,
      pr42MergedCheckGlyph,
      pr42CommentText,
      stackDisclosureLabel,
      itemCallsAfterInlineExpand,
      stackPrTitles,
      stackSubLabel,
      stackSubHasAriaControls,
      stackSubRevealedCount,
      lazyItemRequestPinnedNow,
      pr42ExpandedChildCount,
      pr42CollapsedAfterLeft,
      pr42FocusKeptAfterLeft,
      rowsPreservedOnScrolledStale,
      commitsAutoUngroupedUrl,
      commitsProvenanceLabel,
      rawProvenanceLabels,
      navigatedRoutes: p2NavigatedRoutes,
      endFooterLabel30d,
      endExpandButtons30d,
      switchedTo90d,
    });
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
