// Browserless session: `Pulse` (`L`) folder view (`pulse-view.js`), pure pulse model
// (`pulse-model.js`), stacked per-commit bars with PR & PR-stack brackets
// (`pulse-timeline-chart.js`), `.view-header` latest release chip (`view-header.js`),
// shared `mb.objects` projections (`"github-activity"`, `"github-releases"`),
// `preferredView`, and `mountCounterpart(..., { view: "pulse" })` on exact production sources.
//
// `node tests/dom/pulse-session.js` prints one JSON record;
// `tests/test_pulse_session.py` holds it to invariants and
// `tests/golden/cli-ui-pulse.tryscript.md` pins the transcript.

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

const modelFile = path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/pulse-model.js");
const viewFile = path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/pulse-view.js");
const timelineFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/pulse-timeline-chart.js",
);
const viewHeaderFile = path.join(repoRoot, "src/metabrowser/static/view-header.js");
const filterControlsFile = path.join(repoRoot, "src/metabrowser/static/filter-controls.js");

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
      title: "feat(pulse): add repository pulse tab",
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
        notes_excerpt: "Highlights: Pulse tab and velocity telemetry.",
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
      "feat/activity": [{ number: 52, title: "Add Pulse tab", state: "open" }],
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
  const pulseModel = await import(pathToFileURL(modelFile).href);
  const pulseView = await import(pathToFileURL(viewFile).href);
  const timelineMod = await import(pathToFileURL(timelineFile).href);

  const steps = [];

  // ── Step 1: Pure `pulse-model.js` invariants ──────────────────────────
  {
    const parsedFragments = {
      plain: pulseModel.parsePulseFragment("pulse"),
      releases: pulseModel.parsePulseFragment("#pulse-releases"),
      refs: pulseModel.parsePulseFragment("#pulse-refs"),
      sectionAmp: pulseModel.parsePulseFragment("pulse&section=releases"),
      sectionQuery: pulseModel.parsePulseFragment("pulse?section=refs"),
      legacyActivityReleases: pulseModel.parsePulseFragment("#activity-releases"),
      legacyActivityRefs: pulseModel.parsePulseFragment("#activity-refs"),
      unrelated: pulseModel.parsePulseFragment("contributor=gh:OctoAlice"),
    };
    const formattedFragments = {
      base: pulseModel.formatPulseFragment({}),
      releases: pulseModel.formatPulseFragment({ section: "releases" }),
      refs: pulseModel.formatPulseFragment({ section: "refs" }),
    };

    const activeBranchNames = pulseModel.extractActiveBranchNames({
      active_branches: [
        { name: "main" },
        { name: "feat/activity" },
        { name: "release/1,2" },
        { name: "bad\nbranch" },
        { name: "x".repeat(257) },
        { name: "main" },
      ],
    });

    const ghDesc = pulseModel.describePulseView(
      samplePulse(),
      sampleGhActivity(),
      sampleRepoMetadata(),
      null,
      { window: "30d", scope: "default" },
      { isGithub: true, formatInteger: mb.formatInteger, shortCommit: mb.shortCommit },
    );

    const longWindowDesc = pulseModel.describePulseView(
      samplePulse({ window: "1y" }),
      sampleGhActivity({ window: "1y" }),
      sampleRepoMetadata(),
      null,
      { window: "1y", scope: "default" },
      { isGithub: true, formatInteger: mb.formatInteger, shortCommit: mb.shortCommit },
    );

    const indexingDesc = pulseModel.describePulseView(
      samplePulse({
        progress: { state: "indexing", commits_scanned: 5, truncated: false },
        by_weekday: null,
      }),
      sampleGhActivity(),
      sampleRepoMetadata(),
      null,
      { window: "30d", scope: "default" },
      { isGithub: true },
    );

    const offlineTagsDesc = pulseModel.describePulseView(
      samplePulse(),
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
      { window: "30d", scope: "default" },
      { isGithub: true, formatInteger: mb.formatInteger },
    );

    const localNonGithubDesc = pulseModel.describePulseView(
      samplePulse(),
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
      { window: "30d", scope: "default" },
      { isGithub: false, formatInteger: mb.formatInteger },
    );

    const rateLimitedNotice = pulseModel.describeGitHubActivityNotice(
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
      { isGithub: true },
    );
    // Tier 1: ambient GitHub rate_limited over healthy local Git Pulse suppresses the inline
    // banner and reports degraded health for the Cloud Status popover.
    const tier1RateLimitedPulseDesc = pulseModel.describePulseView(
      samplePulse(),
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
      { window: "30d", scope: "default" },
      { isGithub: true },
    );

    // Saved data a newer Metabrowser wrote: the notice offers the page's one reset over the
    // activity the record still holds.
    const newerCacheNotice = pulseModel.describeGitHubActivityNotice(
      {
        ...sampleGhActivity(),
        state: "stale",
        reason: "newer_cache",
        refreshing: false,
        last_refresh: {
          outcome: "newer_cache",
          at: "2026-12-20T15:55:00Z",
          message: "catalog schema 9 is newer than this build",
        },
      },
      { isGithub: true },
    );

    // Deduplicated contributor KPI totals when two local Git IDs alias to one GitHub login.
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
    const dedupedPulseDesc = pulseModel.describePulseView(
      samplePulse({
        totals: { ...samplePulse().totals, contributors_window: 3, contributors_total: 8 },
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
      }),
      sampleGhActivity(),
      sampleRepoMetadata(),
      null,
      { window: "30d", scope: "default" },
      { isGithub: true, githubContributorsSnapshot: aliasGhSnap },
    );

    steps.push({
      step: "pure pulse-model: fragments, KPIs, churn gating, weekday pending, deduplicated contributors, offline tags & notices",
      parsedFragments,
      formattedFragments,
      activeBranchNames,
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
        weekdaysReady: ghDesc.summary.weekdays.ready,
        weekdaysPendingWhileIndexing: indexingDesc.summary.weekdays.pending,
        releaseTags: ghDesc.releases.items.map(
          (r) => `${r.tagName}:${r.isLatest ? "latest" : r.isPrerelease ? "pre" : "rel"}`,
        ),
        branchPrChips: ghDesc.branches.items.map(
          (b) => `${b.name}:${b.pulls.map((p) => `#${p.number}`).join(",")}`,
        ),
      },
      dedupedContributors: dedupedPulseDesc.summary.contributors,
      offlineSignedOut: {
        releaseBacking: offlineTagsDesc.releases.backing,
        releaseCount: offlineTagsDesc.releases.items.length,
        tagColumnCount: offlineTagsDesc.tags.items.length,
        tagItem: offlineTagsDesc.tags.items[0] ?? null,
        showNotice: offlineTagsDesc.githubNotice.show,
      },
      localNonGithub: {
        releaseCount: localNonGithubDesc.releases.items.length,
        tagColumnCount: localNonGithubDesc.tags.items.length,
        showNotice: localNonGithubDesc.githubNotice.show,
      },
      rateLimitedNotice,
      tier1RateLimitedOverLocal: {
        showNotice: tier1RateLimitedPulseDesc.githubNotice.show,
        health: tier1RateLimitedPulseDesc.githubHealth,
      },
      newerCacheNotice,
    });
  }

  // ── Step 2: Shared projections (`github-activity`, `github-releases`), `preferredView`, `.view-header` release chip & Counterpart ──
  {
    const preferredView = {
      rootPulse: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "pulse",
        kind: "folder",
      }),
      rootReleases: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "pulse-releases",
        kind: "folder",
      }),
      rootRefs: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "pulse-refs",
        kind: "folder",
      }),
      rootPulseQuery: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "pulse&section=releases",
        kind: "folder",
      }),
      subfolderPulse: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "src",
        fragment: "pulse",
        kind: "folder",
      }),
      legacyActivityReleases: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity-releases",
        kind: "folder",
      }),
      legacyActivityRefs: sandbox.MetabrowserSourceLineAnchors.preferredView({
        path: "",
        fragment: "activity-refs",
        kind: "folder",
      }),
    };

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
      !standingHtml.includes('data-standing-action="releases"') &&
        !standingHtml.includes("data-standing-ci"),
      "standing HTML should omit duplicate latest-release and CI status items",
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

    standingEl.innerHTML = standingHtml;
    const frame0LicenseLink = standingEl.querySelector("a[data-standing-license-path]");
    assert.ok(frame0LicenseLink, "expected frame-0 license link");
    const cloneOpen = (entry) => ({
      target: entry?.target ? { ...entry.target } : null,
      opts: entry?.opts ? { ...entry.opts } : undefined,
    });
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
    assert.equal(navOpens.length, 1, "frame-0 delegated license click must open once");
    assert.deepEqual(cloneOpen(navOpens[0]), {
      target: { path: "LICENSE" },
      opts: undefined,
    });
    frame0LicenseLink.dispatchEvent({
      type: "click",
      bubbles: true,
      button: 0,
      metaKey: true,
      ctrlKey: false,
      shiftKey: false,
      altKey: false,
    });
    assert.equal(navOpens.length, 1, "modified frame-0 click must not call nav.open");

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
    const headerReleaseLink = standingEl.querySelector('a[href="/view/#pulse-releases"]');
    const headerLicenseLink = standingEl.querySelector('a[href="/view/LICENSE"]');
    assert.equal(headerReleaseLink, null, "live standing line omits duplicate latest release link");
    assert.ok(headerLicenseLink, "expected live header license link to point to /view/LICENSE");
    headerLicenseLink.click();
    assert.equal(
      navOpens.length,
      1,
      "live mountRepoStanding license click must open once without double-fire",
    );
    standingHandle.dispose();
    standingEl.remove();

    // `"github-activity"` projection: repeatable `?branch=` (including comma-containing names),
    // cold absent -> auto POST -> poll -> custom window GET + seeded release.
    const ghReqs = [];
    const projStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-p2", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(projStore, {
      fetch: async (url, init = {}) => {
        const u = String(url);
        const method = init.method ?? "GET";
        ghReqs.push(`${method} ${u}`);
        if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
          return makeResponse(202, {
            refresh: "started",
            activity: sampleGhActivity({ state: "absent", refreshing: true, revision: null }),
          });
        }
        if (u.startsWith("/api/plugin/github/activity") && method === "GET") {
          const ghGets = ghReqs.filter((r) =>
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
      autoPostIssued: ghReqs.some((r) => r.startsWith("POST /api/plugin/github/activity-refresh")),
      customQueryIssued: ghReqs.some((r) =>
        r.includes(
          "/api/plugin/github/activity?window=7d&branch=main&branch=feat%2Factivity&branch=release%2F1%2C2",
        ),
      ),
      legacyBranchesParamNeverSent: !ghReqs.some((r) => r.includes("branches=")),
    };
    ghH.release();

    // `"github-releases"` projection: incomplete `repo_metadata` preview -> speculative auto-POST ->
    // full paginated cache, 409 `releases_stale` cursor restart, page-2 append, and overlap guards.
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

    // `mountCounterpart` with `{ view: "pulse" }` -> `/pulse` and restore.
    const counterpartFetches = [];
    const prevFetch = sandbox.fetch;
    sandbox.fetch = async (url) => {
      const u = String(url);
      counterpartFetches.push(u);
      if (u.includes("view=pulse")) {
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
    await mb.mountCounterpart(corner, "/view/", { view: "pulse" });
    const pulseHref = corner.querySelector(".counterpart-open")?.getAttribute("href") ?? null;
    await mb.mountCounterpart(corner, "/view/");
    const restoredHref = corner.querySelector(".counterpart-open")?.getAttribute("href") ?? null;
    sandbox.fetch = prevFetch;

    steps.push({
      step: "shared projections, preferredView, view-header release link, and counterpart routing",
      preferredView,
      viewHeaderRelease: {
        omitsReleaseLink: !standingHtml.includes('href="/view/#pulse-releases"'),
        omitsReleaseItem: !standingHtml.includes("view-header-standing-release"),
        omitsCiItem: !standingHtml.includes("data-standing-ci"),
      },
      ghActivityProjection: ghActResult,
      ghReleasesProjection: {
        afterRelAuto,
        afterRelStale,
        afterRelPage2,
      },
      counterpart: {
        defaultHref,
        pulseHref,
        restoredHref,
        requestedViewPulse: counterpartFetches.some((u) => u.includes("view=pulse")),
      },
    });
  }

  // ── Step 3: Mounted `renderPulseView` full 3-band lifecycle ──────────────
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
    viewContainer.className = "content-body folder-pulse-host";
    viewContainer.setAttribute("data-active-view", "true");
    previewPane.append(viewHeader, viewContainer);
    doc.body.replaceChildren(previewPane);

    const apiRequests = [];
    const pinBodies = [];
    let ghRevision = "gh-act-rev-1";
    let ghActivityCalls = 0;
    let releaseNotesFetchesForV2 = 0;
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
        return makeResponse(
          200,
          nextPulseEmptyBranches ? samplePulse({ active_branches: [] }) : samplePulse(),
        );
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
                { number: 52, title: "feat: Add Pulse tab", state: "open" },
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

    const liveStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-pulse-1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(liveStore, {
      fetch: mockFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });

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
    const counterpartCalls = [];
    let notifyActive = null;
    const liveMb = {
      ...mb,
      objects: liveObjects,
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
    sandbox.location.hash = "#pulse-releases";
    const handle = await pulseView.renderPulseView(viewContainer, { path: "" }, liveMb, {
      fetch: mockFetch,
    });
    await handle.ready;
    sandbox.location.hash = "";
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    const sheetInjected = doc.head
      .querySelectorAll("link")
      .some((el) =>
        String(el.href || el.getAttribute("href") || "").includes(
          "/builtin_plugins/folder/pulse-tab.css",
        ),
      );
    const updatesRequestsMade = apiRequests.filter((r) => r.includes("/api/updates")).length;
    const initialGhActivityGets = apiRequests.filter((r) =>
      r.startsWith("GET /api/plugin/github/activity"),
    );
    const coldBranchlessGhActivityCalls = initialGhActivityGets.filter(
      (r) => !r.includes("branch="),
    ).length;
    const firstGhActivityUrl = initialGhActivityGets[0] ?? null;
    const toolbarHasRefreshBtn = viewContainer
      .querySelectorAll(".folder-pulse-toolbar button")
      .some((b) => b.textContent.trim().toLowerCase() === "refresh");
    const relSec = viewContainer.querySelector(".folder-pulse-releases");
    assert.equal(
      relSec?.getAttribute("data-section"),
      "pulse-releases",
      "expected data-section='pulse-releases' instead of duplicate static DOM id",
    );
    assert.equal(relSec?.id || "", "", "releases section must not use static duplicate id");
    const relToggle = viewContainer.querySelector(
      ".folder-pulse-releases .folder-pulse-section-toggle",
    );
    const relBody = viewContainer.querySelector(
      ".folder-pulse-releases .folder-pulse-section-body",
    );
    assert.ok(
      relToggle?.getAttribute("aria-controls") &&
        relToggle.getAttribute("aria-controls") === relBody?.id,
      "releases disclosure trigger must wire aria-controls to its body id",
    );
    const refsSec = viewContainer.querySelector(".folder-pulse-refs");
    assert.equal(
      refsSec?.getAttribute("data-section"),
      "pulse-refs",
      "expected dedicated data-section='pulse-refs' section",
    );
    const refsToggle = viewContainer.querySelector(
      ".folder-pulse-refs .folder-pulse-section-toggle",
    );
    const refsBody = viewContainer.querySelector(".folder-pulse-refs .folder-pulse-section-body");
    assert.ok(
      refsToggle?.getAttribute("aria-controls") &&
        refsToggle.getAttribute("aria-controls") === refsBody?.id,
      "branches & tags disclosure trigger must wire aria-controls to its body id",
    );
    assert.equal(
      viewContainer.querySelectorAll(".folder-pulse-pin-btn").length,
      0,
      "ad-hoc View branch / View tag pin buttons must never be rendered",
    );
    const releasesScrolled = (relSec?.scrollIntoViewCalls ?? 0) > 0;
    const weekdayBarsCount = viewContainer.querySelectorAll(".folder-pulse-weekday-col").length;
    const kpiStripUsesSharedPrimitive =
      Boolean(viewContainer.querySelector(".folder-pulse-kpi-grid.pulse-kpi-strip")) &&
      viewContainer.querySelectorAll(".pulse-kpi.folder-pulse-kpi").length >= 5;

    // Band 2 Releases inline "Show all" expansion + automatic scroll-driven pagination backed by `"github-releases"`.
    const releasesPreviewCount = viewContainer.querySelectorAll(
      ".folder-pulse-release-item",
    ).length;
    const showAllReleasesBtn = viewContainer.querySelector(".folder-pulse-releases-show-all");
    assert.ok(showAllReleasesBtn, "expected inline Show all releases button");
    showAllReleasesBtn.click();
    await turn();
    const releasesAfterShowAll = viewContainer.querySelectorAll(
      ".folder-pulse-release-item",
    ).length;
    const releasesSentinel = viewContainer.querySelector(
      ".folder-pulse-releases-sentinel .mb-infinite-scroll-sentinel",
    );
    assert.ok(
      releasesSentinel &&
        !releasesSentinel.hidden &&
        releasesSentinel.getAttribute("data-state") === "ready",
      "expected ready infinite-scroll sentinel for expanded releases",
    );
    const releasesScroller = viewContainer.closest("#preview-pane") ?? viewContainer;
    releasesScroller.scrollTop = 1200;
    releasesScroller.dispatchEvent({ type: "scroll" });
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const releasesAfterLoadMore = viewContainer.querySelectorAll(
      ".folder-pulse-release-item",
    ).length;
    releasesScroller.scrollTop = 0;

    // Expand KPress release notes on v2.0.0 (inert HTML) and v2.0.0-rc.1 (plain fallback).
    const notesToggles = viewContainer.querySelectorAll(".folder-pulse-release-notes-toggle");
    notesToggles[0].click();
    notesToggles[1].click();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const releaseNotesHosts = viewContainer.querySelectorAll(".folder-pulse-release-notes");
    assert.ok(releaseNotesHosts.length >= 2, "expected release notes containers");
    for (const host of releaseNotesHosts) {
      assert.ok(
        host.classList.contains("chrome-prose"),
        "release notes container must carry .chrome-prose so it renders in sans",
      );
    }
    const releaseNotesArticle0 = releaseNotesHosts[0]?.querySelector("article.kpress-inert");
    const releaseNotesText1 = releaseNotesHosts[1]?.textContent.trim() ?? "";

    // Band 3 standalone `mb.refChip(..., { menu: "inline" })` opens `.git-ref-menu` via
    // `plugin-sdk-views.js` delegation and posts `POST /api/source/pin` under `MetabrowserSourcePinGuard.hold`.
    const prevSandboxFetch = sandbox.fetch;
    sandbox.fetch = mockFetch;
    const holdBefore = sandbox.MetabrowserSourcePinGuard.holdCalls;
    const branchRefChipBtn = viewContainer.querySelector(
      ".folder-pulse-branches-list button.git-ref[data-ref-menu]",
    );
    assert.ok(branchRefChipBtn, "expected standalone inline mb.refChip trigger on branch row");
    const tagRefChipBtn = viewContainer.querySelector(
      ".folder-pulse-tags-list button.git-ref.git-ref-tag[data-ref-menu]",
    );
    assert.ok(tagRefChipBtn, "expected standalone inline mb.refChip trigger on tag row");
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
    assert.equal(copiedRefNames[0], "main");
    const viewBranchItem = doc.body
      .querySelectorAll(".git-ref-menu .menu-item")
      .find((el) => el.textContent.includes("View This Branch"));
    assert.ok(viewBranchItem, "expected View This Branch inside inline ref dropdown menu");
    viewBranchItem.click();
    await turn();
    branchRefChipBtn.click();
    await turn();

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
    assert.equal(copiedRefNames[1], "v2.0.0");
    const openTagLink = doc.body.querySelector(".git-ref-menu a.menu-item[href]");
    assert.equal(
      openTagLink?.getAttribute("href"),
      "https://github.com/octo/demo/tree/refs/tags/v2.0.0",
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
    windowAddCount -= menuListenersAdded;
    windowRemoveCount -= menuListenersRemoved;
    sandbox.fetch = prevSandboxFetch;
    const pinHoldDelta = sandbox.MetabrowserSourcePinGuard.holdCalls - holdBefore;

    const branchPullLine = viewContainer.querySelector(".folder-pulse-ref-pull");
    const branchPullSummary = branchPullLine
      ? {
          href: branchPullLine.getAttribute("href"),
          title:
            branchPullLine.querySelector(".folder-pulse-ref-pull-title")?.textContent.trim() ??
            null,
          number:
            branchPullLine.querySelector(".folder-pulse-ref-pull-number")?.textContent.trim() ??
            null,
          more:
            branchPullLine.querySelector(".folder-pulse-ref-pull-more")?.textContent.trim() ?? null,
        }
      : null;
    const refsSectionSummary = {
      branchChips: viewContainer
        .querySelectorAll(".folder-pulse-branches-list button.git-ref")
        .map((el) => el.textContent.trim()),
      tagChips: viewContainer
        .querySelectorAll(".folder-pulse-tags-list button.git-ref.git-ref-tag")
        .map((el) => el.textContent.trim()),
      badges: viewContainer
        .querySelectorAll(".folder-pulse-refs .source-ref-selector-badge")
        .map((el) => el.textContent.trim()),
      refMenuItems,
      branchPullSummary,
    };

    // Collapse Branches & Tags then deliver live fragment `#pulse-refs` -> expands and scrolls!
    refsToggle?.click();
    await turn();
    const refsCollapsedBeforeFragment = refsBody?.hidden === true;
    const refsScrollBefore = refsSec?.scrollIntoViewCalls ?? 0;
    sandbox.dispatchEvent(
      new globalThis.CustomEvent("metabrowser:navigation-fragment", {
        detail: { target: { path: "", fragment: "pulse-refs" } },
      }),
    );
    await turn();
    const refsExpandedAfterFragment = refsBody?.hidden === false;
    const refsScrolledOnFragment = (refsSec?.scrollIntoViewCalls ?? 0) > refsScrollBefore;

    // Shell refresh (`1`) returns `true`, preserves release avatar `<img>`, and reloads expanded notes.
    const avatarBeforeRefresh = viewContainer.querySelector(".folder-pulse-releases img");
    const refreshReturnedTrue = await handle.refresh();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const avatarAfterRefresh = viewContainer.querySelector(".folder-pulse-releases img");
    const releaseNotesRefreshedOnRev2 =
      viewContainer
        .querySelectorAll(".folder-pulse-release-notes")[0]
        ?.textContent.includes("rev 2") ?? false;

    // When active_branches becomes empty on refresh, tracked branches reset and omit `?branch=`.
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

    assert.equal(
      healthProviders.get("folder.pulse")?.()?.level,
      "online",
      "mounted Pulse view on GitHub root should register folder.pulse health provider",
    );
    notifyActive?.(false);
    notifyActive?.(true);
    handle.dispose();
    assert.equal(
      healthProviders.has("folder.pulse"),
      false,
      "disposing Pulse view must unregister folder.pulse health provider",
    );
    const listenersAdded = windowAddCount - addBefore;
    const listenersLeaked = listenersAdded - (windowRemoveCount - removeBefore);

    // At the cache cap (`backing === "releases"`, `complete === false`, `truncated === true`,
    // `next_after === null`), do NOT render Load more or POST releases-refresh; show cap caption.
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
      const capStore = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-pulse-cap", repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(capStore, {
        fetch: capFetch,
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });
      const capContainer = doc.createElement("div");
      const capMb = { ...mb, objects: capStore, filterControls: fc };
      const capHandle = await pulseView.renderPulseView(capContainer, { path: "" }, capMb, {
        fetch: capFetch,
      });
      await capHandle.ready;
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      const capShowAll = capContainer.querySelector(".folder-pulse-releases-show-all");
      assert.ok(capShowAll, "expected Show all button before expanding preview");
      capShowAll.click();
      await turn();
      const capSentinel = capContainer.querySelector(
        ".folder-pulse-releases-sentinel .mb-infinite-scroll-sentinel",
      );
      assert.ok(
        capSentinel && !capSentinel.hidden && capSentinel.getAttribute("data-state") === "ready",
        "expected ready infinite-scroll sentinel while next_after cursor remains",
      );
      capContainer.scrollTop = 1200;
      capContainer.dispatchEvent({ type: "scroll" });
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      assert.equal(
        capContainer.querySelectorAll(".folder-pulse-release-item").length,
        7,
        "must preserve all 7 loaded release rows at the cache cap",
      );
      assert.equal(
        capSentinel.hidden,
        true,
        "must hide infinite-scroll sentinel once truncated cache cap reaches next_after === null",
      );
      assert.equal(
        capContainer.querySelector(".folder-pulse-releases-count")?.textContent.trim(),
        "Showing the latest 7 releases",
      );
      assert.equal(capRefreshPostCount, 0, "must never POST releases-refresh at cache cap");
      capHandle.dispose();
    }

    // Local-only Git repo: zero GitHub requests, Releases hidden, Branches|Tags rendered, 0 notices.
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
    const localStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-local-1", repository: "" }),
    });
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
    const localHandle = await pulseView.renderPulseView(localContainer, { path: "" }, localMb, {
      fetch: localFetch,
    });
    await localHandle.ready;
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    assert.equal(
      localHealthProviders.size,
      0,
      "local-only Pulse view must not register remote health providers",
    );
    const localOnly = {
      githubCalls: localRequests.filter((u) => u.includes("/api/plugin/github/")).length,
      updatesCalls: localRequests.filter((u) => u.includes("/api/updates")).length,
      releasesHidden: localContainer.querySelector(".folder-pulse-releases")?.hidden === true,
      branchChip:
        localContainer
          .querySelector(".folder-pulse-branches-list button.git-ref")
          ?.textContent.trim() ?? null,
      tagChip:
        localContainer
          .querySelector(".folder-pulse-tags-list button.git-ref.git-ref-tag")
          ?.textContent.trim() ?? null,
      tagHasAgeLabel: localContainer
        .querySelectorAll(".folder-pulse-tags-list span.folder-pulse-ref-age")
        .some(
          (el) =>
            /\bage-\w+/.test(el.className) &&
            Boolean(el.textContent.trim()) &&
            Boolean(el.getAttribute("data-tip-text")),
        ),
      tagCommitHref:
        localContainer
          .querySelector(".folder-pulse-tags-list a.folder-pulse-ref-sha")
          ?.getAttribute("href") ?? null,
      noticeCount: localContainer.querySelectorAll(".notice").length,
    };
    localHandle.dispose();
    sandbox.METABROWSER_REPOSITORY_CONTEXT = prevCtx;

    steps.push({
      step: "mounted pulse view: 3 bands, paginated releases, two-column refs with inline menus, inert release notes, refresh, fragment handoff, local-only",
      sheetInjected,
      updatesRequestsMade,
      toolbarHasRefreshBtn,
      releasesScrolled,
      releasesPagination: {
        previewCount: releasesPreviewCount,
        afterShowAll: releasesAfterShowAll,
        afterLoadMore: releasesAfterLoadMore,
      },
      weekdayBarsCount,
      kpiStripUsesSharedPrimitive,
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
      refsFragmentHandoff: {
        collapsedBefore: refsCollapsedBeforeFragment,
        expandedAfter: refsExpandedAfterFragment,
        scrolled: refsScrolledOnFragment,
      },
      refresh: {
        returnedTrue: refreshReturnedTrue,
        avatarImgPreserved:
          Boolean(avatarBeforeRefresh) && avatarBeforeRefresh === avatarAfterRefresh,
      },
      branchQueryLifecycle: {
        coldBranchlessGhActivityCalls,
        firstGhActivityUrl,
        clearedBranchesQuery,
      },
      counterpartCalls,
      listenersAdded,
      listenersLeaked,
      ghActivityCalled: ghActivityCalls >= 1,
      localOnly,
    });
  }

  // ── Step 4: Timeline axes (24h hourly continuity, multi-month bucket_step) & Pulse DOM captions ──
  {
    const sparse24hPulse = samplePulse({
      window: "24h",
      cadence: {
        unit: "hour",
        buckets: [
          { start: "2026-12-20T02:00:00Z", end: "2026-12-20T03:00:00Z", commits: 2, authors: 1 },
          { start: "2026-12-20T14:00:00Z", end: "2026-12-20T15:00:00Z", commits: 5, authors: 2 },
          { start: "2026-12-20T22:00:00Z", end: "2026-12-20T23:00:00Z", commits: 1, authors: 1 },
        ],
      },
    });
    const desc24h = pulseModel.describePulseView(
      sparse24hPulse,
      null,
      null,
      null,
      { window: "24h", scope: "default" },
      { isGithub: false },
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
    const descQuarter = pulseModel.describePulseView(
      allQuarterPulse,
      null,
      null,
      null,
      { window: "all", scope: "default" },
      { isGithub: false },
    );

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
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      return makeResponse(404, {});
    };
    const tlStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-pulse-tl", repository: "" }),
    });
    storeApi.registerPulseProjections(tlStore, { fetch: fetch24, gitPollIntervalMs: 5 });
    let triggerWindowChange = null;
    const baseFc = fc ?? mb.filterControls;
    const tlMb = {
      ...mb,
      objects: tlStore,
      filterControls: {
        ...baseFc,
        bind(rootEl, handlers) {
          if (rootEl.classList?.contains?.("folder-pulse-toolbar")) {
            triggerWindowChange = handlers.onChange ?? null;
          }
          return baseFc ? baseFc.bind(rootEl, handlers) : () => {};
        },
      },
      navigation: {
        ...mb.navigation,
        current: () => ({ path: "", fragment: "pulse" }),
        open: async () => {},
        openRoute: () => true,
      },
    };
    const el = doc.createElement("div");
    doc.body.append(el);
    const handle = await pulseView.renderPulseView(el, { path: "" }, tlMb, {
      isGithub: false,
      fetch: fetch24,
    });
    await handle.ready;
    assert.ok(triggerWindowChange, "expected Pulse toolbar filterControls handler");
    triggerWindowChange("pulse-window", "24h", "one");
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const pulseDom = {
      cadenceCaption:
        el.querySelector(".folder-pulse-cadence-caption")?.textContent?.trim() ?? null,
      weekdayCaption:
        el.querySelector(".folder-pulse-weekday-caption")?.textContent?.trim() ?? null,
      slotCount: el.querySelectorAll(".folder-pulse-cadence-slot").length,
      tickCount: el.querySelectorAll(".folder-pulse-axis-labels .pulse-timeline-tick").length,
      firstTickLabel:
        el.querySelector(".folder-pulse-axis-labels .pulse-timeline-tick")?.textContent ?? null,
    };
    handle.dispose();
    el.remove();

    steps.push({
      step: "timeline axes: 24h hourly continuity & UTC ticks, multi-month bucket_step, and Pulse DOM captions",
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
      pulseDom,
    });
  }

  // ── Step 5: Stacked per-commit bars on Pulse with PR #N & Stack #S hierarchy, toggle, local fallback, and degradation ──
  {
    const OID_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const OID_B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    const OID_MERGE_HEAD = "cccccccccccccccccccccccccccccccccccccccc";
    const OID_MERGE = "dddddddddddddddddddddddddddddddddddddddd";
    const OID_BIN = "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee";
    const OID_LOCAL = "ffffffffffffffffffffffffffffffffffffffff";

    const commitBarsPayload = {
      is_repo: true,
      generation: "pulse-bars-1",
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
          subject: "Merge pull request #52 from octo/feat-pulse",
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
            title: "Wire Pulse commit bars",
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

    // Directly exercise pure timeline helpers as well to guarantee parity coverage.
    assert.equal(timelineMod.canRequestCommitBars(samplePulse()), true);
    const directAssigned = timelineMod.assignCommitGroups(
      commitBarsPayload.commits,
      ghActWithGroups.commit_groups,
      { allowPrLinks: true },
    );
    assert.equal(directAssigned.prBrackets.length, 3);
    assert.equal(directAssigned.stackBrackets.length, 1);

    const pulseBarsFetch = async (url) => {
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
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      return makeResponse(404, {});
    };

    const openedRoutes = [];
    let triggerChartMode = null;
    const baseFc = fc ?? mb.filterControls;
    const barsStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-pulse-bars", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(barsStore, {
      fetch: pulseBarsFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const barsMb = {
      ...mb,
      objects: barsStore,
      filterControls: {
        ...baseFc,
        bind(rootEl, handlers) {
          if (rootEl.classList?.contains?.("folder-pulse-charts-grid")) {
            triggerChartMode = handlers.onChange ?? null;
          }
          return baseFc ? baseFc.bind(rootEl, handlers) : () => {};
        },
      },
      navigation: {
        ...mb.navigation,
        current: () => ({ path: "", fragment: "pulse" }),
        open: async () => {},
        openRoute: (href) => {
          openedRoutes.push(href);
          return true;
        },
      },
    };
    const hostEl = doc.createElement("div");
    doc.body.append(hostEl);
    const pulseBarsHandle = await pulseView.renderPulseView(hostEl, { path: "" }, barsMb, {
      isGithub: true,
      fetch: pulseBarsFetch,
    });
    await pulseBarsHandle.ready;
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    const commitSlots = hostEl.querySelectorAll(".pulse-commit-bar-slot");
    const prBrackets = hostEl.querySelectorAll(".pulse-commit-bracket--pr");
    const stackBrackets = hostEl.querySelectorAll(".pulse-commit-bracket--stack");

    commitSlots[0]?.click();
    prBrackets[0]?.click();
    stackBrackets[0]?.click();

    const githubStackedDom = {
      timelineMode:
        hostEl.querySelector(".folder-pulse-timeline")?.getAttribute("data-timeline-mode") ?? null,
      hasModeSwitcher: Boolean(hostEl.querySelector(".folder-pulse-chart-controls")),
      caption: hostEl.querySelector(".folder-pulse-cadence-caption")?.textContent?.trim() ?? null,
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

    assert.ok(triggerChartMode, "expected Pulse chart mode switcher handler");
    triggerChartMode("pulse-cadence-mode", "cadence", "one");
    await turn();
    const afterSwitchToPeriod = {
      timelineMode:
        hostEl.querySelector(".folder-pulse-timeline")?.getAttribute("data-timeline-mode") ?? null,
      bucketSlots: hostEl.querySelectorAll(".folder-pulse-cadence-slot").length,
      stackedBars: hostEl.querySelectorAll(".pulse-commit-bar-slot").length,
    };

    triggerChartMode("pulse-cadence-mode", "commits", "one");
    await turn();
    const afterSwitchBackToCommits = {
      timelineMode:
        hostEl.querySelector(".folder-pulse-timeline")?.getAttribute("data-timeline-mode") ?? null,
      stackedBars: hostEl.querySelectorAll(".pulse-commit-bar-slot").length,
    };
    pulseBarsHandle.dispose();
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
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      return makeResponse(404, {});
    };
    const localBarsStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-loc-bars", repository: "" }),
    });
    storeApi.registerPulseProjections(localBarsStore, {
      fetch: localBarsFetch,
      gitPollIntervalMs: 5,
    });
    const localEl = doc.createElement("div");
    doc.body.append(localEl);
    const localBarsHandle = await pulseView.renderPulseView(
      localEl,
      { path: "" },
      { ...mb, objects: localBarsStore },
      { isGithub: false, fetch: localBarsFetch },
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

    // Shallow Pulse repo makes 0 `/api/git/pulse/commits` requests and degrades cleanly.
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
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      return makeResponse(404, {});
    };
    const shallowStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-shallow", repository: "" }),
    });
    storeApi.registerPulseProjections(shallowStore, { fetch: shallowFetch, gitPollIntervalMs: 5 });
    const shallowEl = doc.createElement("div");
    doc.body.append(shallowEl);
    const shallowHandle = await pulseView.renderPulseView(
      shallowEl,
      { path: "" },
      { ...mb, objects: shallowStore },
      { isGithub: false, fetch: shallowFetch },
    );
    await shallowHandle.ready;
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const shallowDegraded = {
      commitBarCalls: skippedCommitBarCalls,
      hasModeSwitcher: Boolean(shallowEl.querySelector(".folder-pulse-chart-controls")),
      bucketSlots: shallowEl.querySelectorAll(".folder-pulse-cadence-slot").length,
      stackedBars: shallowEl.querySelectorAll(".pulse-commit-bar-slot").length,
      noticeCount: shallowEl.querySelectorAll(".notice").length,
    };
    shallowHandle.dispose();
    shallowEl.remove();

    steps.push({
      step: "stacked per-commit bars on Pulse: PR #N & Stack #S hierarchy brackets, mode toggle, local-only fallback, and shallow degradation",
      githubStackedDom,
      afterSwitchToPeriod,
      afterSwitchBackToCommits,
      localFallbackDom,
      shallowDegraded,
    });
  }

  // ── Step 6 (mb-qdt9): Pulse flicker kill (RECREATED_LOADING === 0), 304 ETag releases polls, & cached github-activity reuse ──
  {
    // 6a. Loading node identity preserved across sibling projection & refs notifications while `git-pulse` is pending.
    let releasePulseReady = () => {};
    const pulseReadyGate = new Promise((resolve) => {
      releasePulseReady = resolve;
    });
    const flickerFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          is_repo: true,
          available: false,
          reason: "over_cap",
          commits: [],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        await pulseReadyGate;
        return makeResponse(200, samplePulse());
      }
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
        return makeResponse(200, {
          refresh: "not_due",
          releases: {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: "rel-tick-1",
            generation: "gen-tick-1",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: sampleGhActivity().releases,
            next_after: null,
            complete: true,
            truncated: false,
            cached_count: 2,
            total_count: 2,
            limit: 50,
          },
        });
      }
      if (u.startsWith("/api/plugin/github/releases")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          backing: "releases",
          revision: "rel-tick-1",
          generation: "gen-tick-1",
          refreshing: false,
          latest_release_id: "RE_v2",
          rows: sampleGhActivity().releases,
          next_after: null,
          complete: true,
          truncated: false,
          cached_count: 2,
          total_count: 2,
          limit: 50,
        });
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
          last_refresh: null,
          attributions_by_git_id: {},
          attributions_by_oid: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, sampleGhActivity());
      }
      throw new Error(`Unexpected Step 6a fetch ${method} ${u}`);
    };
    const flickerStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-pulse-flicker", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(flickerStore, {
      fetch: flickerFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    const flickerEl = doc.createElement("div");
    doc.body.append(flickerEl);
    const flickerHandle = await pulseView.renderPulseView(
      flickerEl,
      { path: "" },
      { ...mb, objects: flickerStore },
      { isGithub: true, fetch: flickerFetch },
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
    const loadingBefore = flickerEl.querySelector(".folder-pulse-loading");
    assert.ok(loadingBefore, "expected initial Pulse loading block while git-pulse is indexing");
    await waitForCondition(
      () =>
        flickerStore.peekProjection({ name: "repo-metadata" }) !== undefined &&
        flickerStore.peekProjection({ name: "github-releases" }) !== undefined,
      "sibling projections settled while git-pulse indexes",
    );
    const loadingAfter = flickerEl.querySelector(".folder-pulse-loading");
    const loadingPreserved = Boolean(loadingBefore) && loadingBefore === loadingAfter;
    assert.equal(loadingPreserved, true, "Pulse loading block must keep exact DOM node identity");
    releasePulseReady();
    await waitForCondition(
      () => !flickerEl.querySelector(".folder-pulse-loading"),
      "Pulse loading block cleared after git-pulse ready",
    );
    flickerHandle.dispose();
    flickerEl.remove();

    // 6b. Conditional 304 Not Modified polling & speculative refresh on `"github-releases"`.
    const relPostBodies = [];
    const relIfNoneMatch = [];
    let relPollStep = 0;
    const rel304Fetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
        relPostBodies.push(init.body ? JSON.parse(String(init.body)) : {});
        return makeResponse(202, {
          refresh: "started",
          releases: {
            state: "stale",
            reason: null,
            freshness: "stale",
            backing: "releases",
            revision: "rel-0",
            generation: "gen-0",
            refreshing: true,
            latest_release_id: "RE_v2",
            rows: sampleGhActivity().releases,
            next_after: null,
            complete: true,
            truncated: false,
            cached_count: 2,
            total_count: 15,
            limit: 50,
          },
        });
      }
      if (u.startsWith("/api/plugin/github/releases") && method === "GET") {
        const inm = init.headers?.["If-None-Match"] ?? null;
        if (inm) {
          relIfNoneMatch.push(inm);
        }
        relPollStep += 1;
        if (relPollStep === 1) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ etag: '"rel-stale-0"' }),
            json: async () => ({
              state: "stale",
              reason: null,
              freshness: "stale",
              backing: "releases",
              revision: "rel-0",
              generation: "gen-0",
              refreshing: false,
              latest_release_id: "RE_v2",
              rows: sampleGhActivity().releases,
              next_after: null,
              complete: true,
              truncated: false,
              cached_count: 2,
              total_count: 15,
              limit: 50,
            }),
          };
        }
        if (relPollStep === 2) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ etag: '"rel-refresh-1"' }),
            json: async () => ({
              state: "stale",
              reason: null,
              freshness: "stale",
              backing: "releases",
              revision: "rel-0",
              generation: "gen-0",
              refreshing: true,
              latest_release_id: "RE_v2",
              rows: sampleGhActivity().releases,
              next_after: null,
              complete: true,
              truncated: false,
              cached_count: 2,
              total_count: 15,
              limit: 50,
            }),
          };
        }
        if (relPollStep === 3 || relPollStep === 4) {
          assert.equal(inm, '"rel-refresh-1"');
          return {
            ok: false,
            status: 304,
            headers: new Headers({ etag: '"rel-refresh-1"' }),
            json: async () => {
              throw new Error("304 releases poll must not parse JSON");
            },
          };
        }
        assert.equal(inm, '"rel-refresh-1"');
        return {
          ok: true,
          status: 200,
          headers: new Headers({ etag: '"rel-done-2"' }),
          json: async () => ({
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: "rel-2",
            generation: "gen-2",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: sampleGhActivity().releases,
            next_after: null,
            complete: true,
            truncated: false,
            cached_count: 2,
            total_count: 15,
            limit: 50,
          }),
        };
      }
      throw new Error(`Unexpected Step 6b fetch ${method} ${u}`);
    };
    const rel304Store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-rel-304", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(rel304Store, {
      fetch: rel304Fetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });
    const relNotifications = [];
    const rel304Handle = rel304Store.projection({ name: "github-releases" }, { speculative: true });
    let resolveRelSettled = () => {};
    const relSettledPromise = new Promise((resolve) => {
      resolveRelSettled = resolve;
    });
    const unsubRel304 = rel304Handle.subscribe(() => {
      const snap = rel304Handle.get();
      relNotifications.push({
        freshness: rel304Handle.freshness(),
        rev: snap?.revision ?? null,
        refreshing: snap?.refreshing ?? null,
      });
      if (snap?.state === "current") {
        resolveRelSettled();
      }
    });
    if (rel304Handle.get()?.state === "current") {
      resolveRelSettled();
    }
    await Promise.race([
      relSettledPromise,
      new Promise((_, reject) =>
        setTimeout(() => reject(new Error("Timed out waiting for Step 6b 304 polling")), 5000),
      ),
    ]);
    await turn();
    const relSettledState = rel304Handle.get()?.state ?? null;
    const relSettledRev = rel304Handle.get()?.revision ?? null;
    unsubRel304();
    rel304Handle.release();

    const relRefreshingNotifications = relNotifications.filter((n) => n.refreshing === true).length;
    assert.deepEqual(relPostBodies, [{ speculative: true }]);
    assert.equal(relIfNoneMatch.length, 3);
    assert.equal(relRefreshingNotifications, 2);
    assert.equal(relSettledState, "current");
    assert.equal(relSettledRev, "rel-2");

    // 6c. Pulse immediately paints from warm cached `"github-activity"` (`{ window: "30d" }`) while branch-scoped query is in flight.
    let releaseBranchActivity = () => {};
    const branchActivityGate = new Promise((resolve) => {
      releaseBranchActivity = resolve;
    });
    let branchActivityDone = false;
    const reuseStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-pulse-reuse", repository: "github.com/octo/demo" }),
    });
    const reuseFetch = async (url) => {
      const u = String(url);
      if (u.startsWith("/api/plugin/github/activity") && u.includes("branch=")) {
        await branchActivityGate;
        branchActivityDone = true;
        return makeResponse(200, sampleGhActivity());
      }
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, sampleGhActivity());
      }
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          is_repo: true,
          available: false,
          reason: "over_cap",
          commits: [],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(200, samplePulse());
      }
      if (u.startsWith("/api/source/refs")) {
        return makeResponse(200, { refs: [] });
      }
      if (u.startsWith("/api/plugin/github/releases")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          backing: "releases",
          revision: "rel-reuse",
          generation: "gen-reuse",
          refreshing: false,
          latest_release_id: "RE_v2",
          rows: sampleGhActivity().releases,
          next_after: null,
          complete: true,
          truncated: false,
          cached_count: 2,
          total_count: 2,
          limit: 50,
        });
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
          last_refresh: null,
          attributions_by_git_id: {},
          attributions_by_oid: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      throw new Error(`Unexpected Step 6c fetch ${u}`);
    };
    storeApi.registerPulseProjections(reuseStore, { fetch: reuseFetch, gitPollIntervalMs: 5 });
    const prewarmedGh = reuseStore.projection({
      name: "github-activity",
      params: { window: "30d" },
    });
    const prewarmedPulse = reuseStore.projection({
      name: "git-pulse",
      params: { window: "30d", scope: "default", include_churn: "1", sync: "0" },
    });
    await waitForCondition(
      () => prewarmedGh.get() !== undefined && prewarmedPulse.get() !== undefined,
      "prewarmed github-activity and git-pulse projections",
    );
    const reuseEl = doc.createElement("div");
    doc.body.append(reuseEl);
    const reuseHandle = await pulseView.renderPulseView(
      reuseEl,
      { path: "" },
      { ...mb, objects: reuseStore },
      { isGithub: true, fetch: reuseFetch },
    );
    const pullsKpiImmediatelyAvailable = Boolean(
      reuseEl.querySelector(".folder-pulse-kpi-pulls")?.textContent?.includes("merged"),
    );
    assert.equal(pullsKpiImmediatelyAvailable, true);
    releaseBranchActivity();
    await waitForCondition(() => branchActivityDone, "branch-scoped activity settled");
    reuseHandle.dispose();
    reuseEl.remove();
    prewarmedGh.release();
    prewarmedPulse.release();

    // 6d. Review A regressions (A2 + A4):
    // - A2: repo_metadata-backed github-releases speculative decline (`not_due`) MUST NOT re-POST
    //   on subsequent non-speculative acquires or idle/resume tab switches!
    const metaBackedPosts = [];
    const metaBackedFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
        metaBackedPosts.push(init.body ? JSON.parse(String(init.body)) : {});
        return makeResponse(200, {
          refresh: "not_due",
          releases: {
            state: "stale",
            reason: null,
            freshness: "stale",
            backing: "repo_metadata",
            revision: "rm-0",
            generation: "gen-rm-0",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: sampleGhActivity().releases,
            next_after: null,
            complete: false,
            truncated: true,
            cached_count: 2,
            total_count: 15,
            limit: 50,
          },
        });
      }
      if (u.startsWith("/api/plugin/github/releases") && method === "GET") {
        return makeResponse(200, {
          state: "stale",
          reason: null,
          freshness: "stale",
          backing: "repo_metadata",
          revision: "rm-0",
          generation: "gen-rm-0",
          refreshing: false,
          latest_release_id: "RE_v2",
          rows: sampleGhActivity().releases,
          next_after: null,
          complete: false,
          truncated: true,
          cached_count: 2,
          total_count: 15,
          limit: 50,
        });
      }
      throw new Error(`Unexpected Step 6d-meta fetch ${method} ${u}`);
    };
    const metaBackedStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-rm-noloop", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(metaBackedStore, {
      fetch: metaBackedFetch,
      metadataPollIntervalMs: 5,
    });
    const rmSpec = metaBackedStore.projection({ name: "github-releases" }, { speculative: true });
    await waitForCondition(() => metaBackedPosts.length === 1, "initial repo_metadata spec POST");
    // Visible tab joins, releases to idle, and resumes multiple times -> ZERO extra speculative POSTs!
    const rmVis1 = metaBackedStore.projection({ name: "github-releases" });
    await turn();
    rmSpec.release();
    rmVis1.release();
    const rmVis2 = metaBackedStore.projection({ name: "github-releases" });
    await turn();
    rmVis2.release();
    assert.deepEqual(metaBackedPosts, [{ speculative: true }]);

    // - A2: releases-backed mid-read visible-tab upgrade sends `{}` (non-speculative).
    let releaseRelMidGet = () => {};
    const relMidGetGate = new Promise((resolve) => {
      releaseRelMidGet = resolve;
    });
    let relMidGetEntered = false;
    const relMidPosts = [];
    const relMidFetch = async (url, init = {}) => {
      const u = String(url);
      const method = init.method ?? "GET";
      if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
        relMidPosts.push(init.body ? JSON.parse(String(init.body)) : {});
        return makeResponse(200, {
          refresh: "not_due",
          releases: {
            state: "current",
            reason: null,
            freshness: "current",
            backing: "releases",
            revision: "rel-mid-1",
            generation: "gen-mid-1",
            refreshing: false,
            latest_release_id: "RE_v2",
            rows: sampleGhActivity().releases,
            next_after: null,
            complete: true,
            truncated: false,
            cached_count: 2,
            total_count: 2,
            limit: 50,
          },
        });
      }
      if (u.startsWith("/api/plugin/github/releases") && method === "GET") {
        relMidGetEntered = true;
        await relMidGetGate;
        return makeResponse(200, {
          state: "stale",
          reason: null,
          freshness: "stale",
          backing: "releases",
          revision: "rel-mid-0",
          generation: "gen-mid-0",
          refreshing: false,
          latest_release_id: "RE_v2",
          rows: sampleGhActivity().releases,
          next_after: null,
          complete: true,
          truncated: false,
          cached_count: 2,
          total_count: 2,
          limit: 50,
        });
      }
      throw new Error(`Unexpected Step 6d-mid fetch ${method} ${u}`);
    };
    const relMidStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-rel-mid", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(relMidStore, {
      fetch: relMidFetch,
      metadataPollIntervalMs: 5,
    });
    const relMidSpec = relMidStore.projection({ name: "github-releases" }, { speculative: true });
    await waitForCondition(() => relMidGetEntered, "releases mid-read speculative GET");
    const relMidVis = relMidStore.projection({ name: "github-releases" });
    releaseRelMidGet();
    await waitForCondition(() => relMidVis.get()?.state === "current", "releases mid-read upgrade");
    assert.deepEqual(relMidPosts, [{}]);
    relMidSpec.release();
    relMidVis.release();

    // - A4: ensurePulseStyles retries cleanly after stylesheet <link> load error.
    const pulseSheetLinks = [];
    const pulseSheetDoc = {
      head: {
        append(node) {
          pulseSheetLinks.push(node);
          if (pulseSheetLinks.length === 1) {
            queueMicrotask(() => node._emit("error"));
          } else {
            node.sheet = {};
            queueMicrotask(() => node._emit("load"));
          }
        },
      },
      querySelector() {
        return pulseSheetLinks.find((n) => n._connected) ?? null;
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
    await pulseView.ensurePulseStyles(pulseSheetDoc);
    assert.equal(pulseSheetLinks.length, 1);
    assert.equal(pulseSheetLinks[0]._connected, false);
    await pulseView.ensurePulseStyles(pulseSheetDoc);
    assert.equal(pulseSheetLinks.length, 2);
    assert.equal(pulseSheetLinks[1]._connected, true);

    steps.push({
      step: "mb-qdt9 Pulse flicker kill, 304 ETag releases polling, and warm github-activity reuse",
      recreatedLoading: loadingPreserved ? 0 : 1,
      releasesSpeculativePostBody: relPostBodies[0] ?? null,
      releasesIfNoneMatchCount: relIfNoneMatch.length,
      releasesRefreshingNotifications: relRefreshingNotifications,
      releasesSettledState: relSettledState,
      releasesSettledRev: relSettledRev,
      pullsKpiImmediatelyAvailable,
      repoMetadataSpeculativeNoLoopPosts: metaBackedPosts.length,
      releasesMidReadUpgradePosts: relMidPosts,
      pulseStylesheetRetrySucceeded:
        pulseSheetLinks.length === 2 && pulseSheetLinks[1]._connected === true,
    });

    // The window's counts come from lists that can be held only in part, while GitHub is
    // read or when it could not be.
    /** What Pulse shows of a window with these pull request and issue counts. */
    async function countsShown(pulls, issues) {
      const store = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-pulse-part", repository: "github.com/octo/demo" }),
      });
      const activity = sampleGhActivity({
        pull_velocity: { ...pulls, open_total: 1198, open_ready: 0, open_failing: 0 },
        issue_velocity: { ...issues, open_total: 2, covers_since: null },
      });
      const fetchPart = async (url) =>
        String(url).startsWith("/api/plugin/github/activity")
          ? makeResponse(200, activity)
          : reuseFetch(url);
      storeApi.registerPulseProjections(store, { fetch: fetchPart, gitPollIntervalMs: 5 });
      const held = [
        store.projection({ name: "github-activity", params: { window: "30d" } }),
        store.projection({
          name: "git-pulse",
          params: { window: "30d", scope: "default", include_churn: "1", sync: "0" },
        }),
      ];
      await waitForCondition(
        () => held.every((handle) => handle.get() !== undefined),
        "the window's counts",
      );
      const element = doc.createElement("div");
      doc.body.append(element);
      const view = await pulseView.renderPulseView(
        element,
        { path: "" },
        { ...mb, objects: store },
        { isGithub: true, fetch: fetchPart },
      );
      /** @param {string} name */
      const figures = (name) => {
        const box = element.querySelector(`.folder-pulse-kpi-${name}`);
        return [".pulse-kpi-value", ".pulse-kpi-sub"].map(
          (part) => box.querySelector(part)?.textContent ?? null,
        );
      };
      const shown = {
        pulls: figures("pulls"),
        issues: figures("issues"),
        bars: Array.from(element.querySelectorAll(".folder-pulse-velocity-row"), (row) => ({
          said: row.querySelector(".folder-pulse-velocity-legend").textContent,
          spoken: row.querySelector(".folder-pulse-velocity-track").getAttribute("aria-label"),
          tips: Array.from(row.querySelectorAll(".folder-pulse-velocity-seg"), (segment) =>
            segment.getAttribute("data-tip-text"),
          ),
        })),
      };
      view.dispose();
      element.remove();
      for (const handle of held) {
        handle.release();
      }
      return shown;
    }
    const some = { available: true, opened: 1200, merged: 5, closed: 0 };
    const none = { available: true, opened: 0, merged: 0, closed: 0 };
    const someIssues = { available: true, opened: 4, closed: 0 };
    const noIssues = { available: true, opened: 0, closed: 0 };
    steps.push({
      step: "counts from a whole list, and from the part of one that is held",
      whole: await countsShown({ ...some, limited: false }, { ...someIssues, bounded: false }),
      part: await countsShown({ ...some, limited: true }, { ...someIssues, bounded: true }),
      wholeNone: await countsShown({ ...none, limited: false }, { ...noIssues, bounded: false }),
      partNone: await countsShown({ ...none, limited: true }, { ...noIssues, bounded: true }),
    });
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
