// Browserless session: `Contributors` (`C`) folder view (`contributors-view.js`), pure
// contributor unification & profile model (`contributors-model.js`), Overview Top
// Contributors drill-down (`repo-pulse-panel.js`), shared `mb.objects` projections
// (`"git-contributors"`, `"git-contributor"`, `"github-contributors"`), and
// `mountCounterpart(corner, page, { view: "contributors" })` + `preferredView` on the exact
// production sources.
//
// `node tests/dom/contributors-session.js` prints one JSON record, and
// `node tests/dom/contributors-session.js identities` prints the stories of
// `contributors-identity-stories.js`: what the tab asks GitHub about its rows' accounts,
// and `node tests/dom/contributors-session.js failures` those of requests that fail, with
// Overview's panel mounted beside the tab, and `node tests/dom/contributors-session.js
// reader` those of what a reader's Refresh, Retry and reset of saved data do to that ask.
// `tests/test_contributors_session.py` holds both to invariants and
// `tests/golden/cli-ui-contributors.tryscript.md` pins the transcripts.

const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./sdk-sandbox.js");
const {
  runFailureStories,
  runIdentityStories,
  runReaderStories,
} = require("./contributors-identity-stories.js");

const repoRoot = path.resolve(__dirname, "../..");
// Which record to print: the session's steps, or the `identities`, `failures` or `reader`
// stories.
const PART = process.argv[2] ?? "steps";

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

const modelFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/contributors-model.js",
);
const viewFile = path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/contributors-view.js");
const pulsePanelFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js",
);

function createMiniDocument() {
  const doc = {
    body: null,
    head: null,
    createTextNode(text) {
      return {
        nodeType: 3,
        data: String(text),
        parentNode: null,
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
        isConnected: true,
        dataset,
        _innerHTML: "",
        _textContent: "",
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
          ev.currentTarget = node;
          ev.defaultPrevented = false;
          ev.preventDefault = () => {
            ev.defaultPrevented = true;
          };
          for (const fn of [...(listeners.get(ev.type) ?? [])]) {
            fn(ev);
          }
          return !ev.defaultPrevented;
        },
        click() {
          node.dispatchEvent({
            type: "click",
            button: 0,
            metaKey: false,
            ctrlKey: false,
            shiftKey: false,
            altKey: false,
          });
        },
        get children() {
          return node.childNodes.filter((c) => c && c.nodeType === 1);
        },
        get parentElement() {
          return node.parentNode && node.parentNode.nodeType === 1 ? node.parentNode : null;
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
        remove() {
          if (node.parentNode) {
            node.parentNode.removeChild(node);
          }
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
          for (const existing of [...node.childNodes]) {
            existing.parentNode = null;
          }
          node.childNodes = [];
          node._innerHTML = "";
          node._textContent = "";
          node.append(...items);
        },
        matches(selector) {
          return matchesSimpleSelector(node, selector);
        },
        closest(selector) {
          let cur = node;
          while (cur) {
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
          const visit = (el) => {
            for (const child of el.children) {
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
    querySelector(selector) {
      return doc.body?.querySelector(selector) ?? doc.head?.querySelector(selector) ?? null;
    },
    querySelectorAll(selector) {
      return [
        ...(doc.head?.querySelectorAll(selector) ?? []),
        ...(doc.body?.querySelectorAll(selector) ?? []),
      ];
    },
    addEventListener() {},
    removeEventListener() {},
  };
  doc.head = doc.createElement("head");
  doc.body = doc.createElement("body");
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
    // Support simple descendant chains `A B` and compound class/tag/attr selectors.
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
  const tagMatch = /^[a-zA-Z][a-zA-Z0-9-]*/.exec(rest);
  if (tagMatch) {
    if (node.tagName !== tagMatch[0].toUpperCase()) {
      return false;
    }
    rest = rest.slice(tagMatch[0].length);
  }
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

const OID_A1 = "1111111111111111111111111111111111111111";
const OID_A2 = "2222222222222222222222222222222222222222";
const OID_BOB = "3333333333333333333333333333333333333333";
const OID_BOT = "4444444444444444444444444444444444444444";
const OID_UNRES = "5555555555555555555555555555555555555555";

const SAMPLE_TIMELINE = [
  { start: "2024-11-11T00:00:00Z", end: "2024-11-18T00:00:00Z", commits: 4, authors: 2 },
  { start: "2024-11-18T00:00:00Z", end: "2024-11-25T00:00:00Z", commits: 0, authors: 0 },
  { start: "2024-11-25T00:00:00Z", end: "2024-12-02T00:00:00Z", commits: 5, authors: 2 },
  { start: "2024-12-02T00:00:00Z", end: "2024-12-09T00:00:00Z", commits: 3, authors: 1 },
];

const SAMPLE_GIT_ROWS = [
  {
    type: "contributor",
    id: "git:aaaaaaaaaaaa",
    href: "/view/#contributor=git:aaaaaaaaaaaa",
    title: "Alice Work",
    updated_at: "2024-12-08T10:00:00Z",
    actor: {
      name: "Alice Work",
      login: null,
      avatar_url: null,
      is_bot: false,
      contributor_id: "git:aaaaaaaaaaaa",
    },
    commits: 5,
    coauthored_commits: 1,
    share: 0.4167,
    first_commit_at: "2024-11-15T10:00:00Z",
    last_commit_at: "2024-12-08T10:00:00Z",
    is_bot: false,
    emails_count: 1,
    sample_commit_oid: OID_A1,
    sparkline: [2, 0, 1, 2],
  },
  {
    type: "contributor",
    id: "git:bbbbbbbbbbbb",
    href: "/view/#contributor=git:bbbbbbbbbbbb",
    title: "Bob Local",
    updated_at: "2024-12-01T09:00:00Z",
    actor: {
      name: "Bob Local",
      login: null,
      avatar_url: null,
      is_bot: false,
      contributor_id: "git:bbbbbbbbbbbb",
    },
    commits: 3,
    coauthored_commits: 0,
    share: 0.25,
    first_commit_at: "2024-11-12T08:00:00Z",
    last_commit_at: "2024-12-01T09:00:00Z",
    is_bot: false,
    emails_count: 1,
    sample_commit_oid: OID_BOB,
    sparkline: [1, 0, 2, 0],
  },
  {
    type: "contributor",
    id: "git:cccccccccccc",
    href: "/view/#contributor=git:cccccccccccc",
    title: "Alice Personal",
    updated_at: "2024-11-30T14:00:00Z",
    actor: {
      name: "Alice Personal",
      login: null,
      avatar_url: null,
      is_bot: false,
      contributor_id: "git:cccccccccccc",
    },
    commits: 2,
    coauthored_commits: 2,
    share: 0.1667,
    first_commit_at: "2024-11-11T09:00:00Z",
    last_commit_at: "2024-11-30T14:00:00Z",
    is_bot: false,
    emails_count: 1,
    sample_commit_oid: OID_A2,
    sparkline: [1, 0, 1, 0],
  },
  {
    type: "contributor",
    id: "git:dddddddddddd",
    href: "/view/#contributor=git:dddddddddddd",
    title: "dependabot[bot]",
    updated_at: "2024-12-05T12:00:00Z",
    actor: {
      name: "dependabot[bot]",
      login: null,
      avatar_url: null,
      is_bot: true,
      contributor_id: "git:dddddddddddd",
    },
    commits: 2,
    coauthored_commits: 0,
    share: 0.1667,
    first_commit_at: "2024-11-28T12:00:00Z",
    last_commit_at: "2024-12-05T12:00:00Z",
    is_bot: true,
    emails_count: 1,
    sample_commit_oid: OID_BOT,
    sparkline: [0, 0, 1, 1],
  },
];

const SAMPLE_GH_SNAPSHOT = {
  state: "current",
  reason: null,
  freshness: "current",
  source: "https://github.com/octo/demo",
  reader: "gh:octo-reader",
  revision: "rev-gh-1",
  refreshing: false,
  last_refresh: { outcome: "succeeded", message: null, reset_at: null, at: "2024-12-09T00:00:00Z" },
  attributions_by_oid: {
    [OID_A1]: "OctoAlice",
    [OID_A2]: "octoalice",
    [OID_BOB]: null,
    [OID_BOT]: "dependabot[bot]",
  },
  attributions_by_git_id: {
    "git:aaaaaaaaaaaa": "OctoAlice",
    "git:cccccccccccc": "octoalice",
    "git:dddddddddddd": "dependabot[bot]",
  },
  profiles: {
    OctoAlice: {
      login: "OctoAlice",
      name: "Alice Octocat",
      avatar_url: "https://avatars.githubusercontent.com/u/583231?s=40",
      avatar_url_large: "https://avatars.githubusercontent.com/u/583231?s=80",
      is_bot: false,
      bio: "Maintains octo/demo.",
      company: "@octo",
      location: "San Francisco",
      website_url: "https://example.com/alice",
      html_url: "https://github.com/OctoAlice",
      followers: 42,
      public_repos: 18,
      created_at: "2018-03-14T10:00:00Z",
      fetched_at: "2024-12-09T00:00:00Z",
      stale: false,
    },
    "dependabot[bot]": {
      login: "dependabot[bot]",
      name: "Dependabot",
      avatar_url: "https://avatars.githubusercontent.com/in/29110?s=40",
      avatar_url_large: "https://avatars.githubusercontent.com/in/29110?s=80",
      is_bot: true,
      bio: null,
      company: null,
      location: null,
      website_url: "javascript:alert(1)",
      html_url: "https://github.com/apps/dependabot",
      followers: null,
      public_repos: null,
      created_at: null,
      fetched_at: "2024-12-09T00:00:00Z",
      stale: true,
    },
  },
  pulls_by_login: {
    OctoAlice: { open: 1, merged: 4, closed: 1, total: 6, reviews: 3 },
    "dependabot[bot]": { open: 2, merged: 8, closed: 0, total: 10, reviews: null },
  },
  pulls_limited: false,
  recent_pulls: [
    {
      number: 42,
      title: "Add contributor profiles",
      state: "open",
      href: "/pull/42",
      created_at: "2024-12-06T10:00:00Z",
      updated_at: "2024-12-08T18:00:00Z",
      merged_at: null,
      readiness: { verdict: "ready", tone: "success", label: "Ready to merge" },
    },
    {
      number: 41,
      title: "Unify multi-email identities",
      state: "merged",
      href: "/pull/41",
      created_at: "2024-11-29T09:00:00Z",
      updated_at: "2024-12-01T14:00:00Z",
      merged_at: "2024-12-01T14:00:00Z",
      readiness: null,
    },
  ],
  issues_by_login: {
    OctoAlice: { open: 1, completed: 1, not_planned: 0, closed: 1, total: 2 },
  },
  issues_limited: false,
  recent_issues: [
    {
      number: 101,
      title: "Track read-only issues",
      state: "open",
      state_reason: null,
      href: "/issue/101",
      created_at: "2024-12-05T10:00:00Z",
      updated_at: "2024-12-08T12:00:00Z",
      closed_at: null,
      comments_count: 3,
    },
  ],
};

const SAMPLE_GIT_ENV = {
  rows: SAMPLE_GIT_ROWS,
  next_after: null,
  complete: true,
  truncated: false,
  generation: "gen-1",
  is_repo: true,
  scope: "default",
  window: "all",
  default_branch: "main",
  served_ref: "main",
  shallow: false,
  shallow_since: null,
  progress: {
    state: "ready",
    commits_scanned: 12,
    truncated: false,
    covers_since: null,
    reason: null,
  },
  totals: {
    contributors_total: 4,
    contributors_matching: 4,
    contributors_active_30d: 3,
    commits_default: 12,
    commits_all: 16,
    commits_window: 12,
  },
  axis: {
    start: "2024-11-11T00:00:00Z",
    end: "2024-12-09T00:00:00Z",
    unit: "week",
    bucket_count: 4,
  },
  timeline: SAMPLE_TIMELINE,
};

const SAMPLE_GIT_DETAIL = {
  is_repo: true,
  generation: "gen-1",
  scope: "default",
  default_branch: "main",
  served_ref: "main",
  shallow: false,
  shallow_since: null,
  progress: {
    state: "ready",
    commits_scanned: 12,
    truncated: false,
    covers_since: null,
    reason: null,
  },
  contributor: {
    type: "contributor",
    id: "git:aaaaaaaaaaaa",
    href: "/view/#contributor=git:aaaaaaaaaaaa",
    title: "Alice Work",
    updated_at: "2024-12-08T10:00:00Z",
    actor: {
      name: "Alice Work",
      login: null,
      avatar_url: null,
      is_bot: false,
      contributor_id: "git:aaaaaaaaaaaa",
    },
    commits: 7,
    coauthored_commits: 3,
    commits_default: 7,
    commits_all: 9,
    share: 0.5833,
    first_commit_at: "2024-11-11T09:00:00Z",
    last_commit_at: "2024-12-08T10:00:00Z",
    is_bot: false,
    emails_count: 2,
    sample_commit_oid: OID_A1,
    identities: [],
  },
  recent_commits: [
    {
      type: "commit",
      id: OID_A1,
      href: `/commit/${OID_A1}`,
      title: "Ship contributors view",
      updated_at: "2024-12-08T10:00:00Z",
      actor: {
        name: "Alice Work",
        login: null,
        avatar_url: null,
        is_bot: false,
        contributor_id: "git:aaaaaaaaaaaa",
      },
    },
    {
      type: "commit",
      id: OID_A2,
      href: `/commit/${OID_A2}`,
      title: "Bootstrap repo",
      updated_at: "2024-11-11T09:00:00Z",
      actor: {
        name: "Alice Personal",
        login: null,
        avatar_url: null,
        is_bot: false,
        contributor_id: "git:cccccccccccc",
      },
    },
  ],
  areas: [
    { path: "src", commits: 5, share: 0.7143 },
    { path: "docs", commits: 2, share: 0.2857 },
  ],
  areas_commits_scanned: 7,
  areas_truncated: true,
  areas_unavailable_reason: null,
};

async function main() {
  globalThis.window = createSdkSandbox();
  const steps = [];
  const model = await import(pathToFileURL(modelFile).href);
  const viewMod = await import(pathToFileURL(viewFile).href);
  const pulseMod = await import(pathToFileURL(pulsePanelFile).href);

  const storiesOf = {
    identities: runIdentityStories,
    failures: runFailureStories,
    reader: runReaderStories,
  };
  if (Object.hasOwn(storiesOf, PART)) {
    const tell = storiesOf[/** @type {keyof typeof storiesOf} */ (PART)];
    const told = await tell({
      assert,
      createMiniDocument,
      model,
      viewMod,
      pulseMod,
      gitEnv: SAMPLE_GIT_ENV,
      gitDetail: SAMPLE_GIT_DETAIL,
    });
    process.stdout.write(`${JSON.stringify(told, null, 2)}\n`);
    return;
  }
  assert.equal(PART, "steps", `unknown part ${PART}`);

  // ── Step 1: Pure contributors-model.js unification, sorting, filtering, profile, Overview merge ──
  {
    const mergedDefault = model.describeContributorsView(
      SAMPLE_GIT_ENV,
      SAMPLE_GH_SNAPSHOT,
      {
        window: "all",
        scope: "default",
        sort: "commits",
        includeBots: true,
        includeCoauthors: true,
      },
      { isGithub: true },
    );
    const alice = mergedDefault.rows[0];
    assert.equal(alice.id, "gh:OctoAlice");
    assert.equal(alice.commits, 7);
    assert.equal(alice.coauthoredCommits, 3);
    assert.deepEqual([...alice.sparklineCounts], [3, 0, 2, 2]);
    assert.deepEqual([...alice.gitIds], ["git:aaaaaaaaaaaa", "git:cccccccccccc"]);
    assert.equal(alice.emailsCount, 2);
    assert.equal(alice.firstCommitAt, "2024-11-11T09:00:00Z");
    assert.equal(alice.lastCommitAt, "2024-12-08T10:00:00Z");

    const noBots = model.describeContributorsView(
      SAMPLE_GIT_ENV,
      SAMPLE_GH_SNAPSHOT,
      { sort: "commits", includeBots: false },
      { isGithub: true },
    );
    const sortPulls = model.describeContributorsView(
      SAMPLE_GIT_ENV,
      SAMPLE_GH_SNAPSHOT,
      { sort: "pulls", includeBots: true },
      { isGithub: true },
    );
    const sortName = model.describeContributorsView(
      SAMPLE_GIT_ENV,
      SAMPLE_GH_SNAPSHOT,
      { sort: "name", includeBots: true },
      { isGithub: true },
    );
    const searchLogin = model.describeContributorsView(
      SAMPLE_GIT_ENV,
      SAMPLE_GH_SNAPSHOT,
      { q: "@octoalice", includeBots: true },
      { isGithub: true, clientFilterQuery: true },
    );

    const targets = model.collectEnrichmentTargets(
      [
        ...SAMPLE_GIT_ROWS,
        { id: "git:eeeeeeeeeeee", sample_commit_oid: OID_UNRES, actor: { name: "New Dev" } },
      ],
      SAMPLE_GH_SNAPSHOT,
    );

    // What GitHub has said of each row's account, and what the tab says while it has not.
    // Pull request counts alone make a snapshot `stale`, with no identity in it.
    const countsOnly = {
      ...SAMPLE_GH_SNAPSHOT,
      state: "stale",
      freshness: "stale",
      last_refresh: null,
      attributions_by_oid: {},
      attributions_by_git_id: {},
      profiles: {},
    };
    const ceiling = { reason: "self_ceiling", retry_at: null };
    const identityCase = (snapshot, options = {}) => {
      const described = model.describeContributorsView(
        SAMPLE_GIT_ENV,
        snapshot,
        { includeBots: true },
        { isGithub: true, ...options },
      );
      return {
        rows: described.rows.map((r) => `${r.name}: ${r.identity}`),
        onTheirWay: described.identitiesPending,
        notice: described.githubNotice.show
          ? `${described.githubNotice.message} [${described.githubNotice.actionLabel}]`
          : null,
      };
    };
    const unknownBob = model
      .describeContributorsView(SAMPLE_GIT_ENV, countsOnly, {}, { isGithub: true })
      .rows.find((r) => r.id === "git:bbbbbbbbbbbb");
    const identities = {
      answered: identityCase(SAMPLE_GH_SNAPSHOT),
      answeredWhileAsking: identityCase(SAMPLE_GH_SNAPSHOT, { githubInFlight: true }),
      notAsked: identityCase(countsOnly),
      beingAsked: identityCase(countsOnly, { githubInFlight: true }),
      heldWithNoneShown: identityCase({ ...countsOnly, hold: ceiling }),
      heldWithSomeShown: identityCase({ ...SAMPLE_GH_SNAPSHOT, hold: ceiling }),
      failedWithNoneShown: identityCase({
        ...countsOnly,
        hold: { reason: "backoff", retry_at: "2024-12-09T00:01:00Z" },
        last_refresh: {
          outcome: "github_unavailable",
          message: "GitHub answered HTTP 500",
          reset_at: null,
          at: "2024-12-09T00:00:00Z",
        },
      }),
      notOnGitHub: model
        .describeContributorsView(SAMPLE_GIT_ENV, null, { includeBots: true }, { isGithub: false })
        .rows.map((r) => `${r.name}: ${r.identity}`),
      profileLabel: {
        unlinked: model.describeContributorProfile(
          mergedDefault.rows.find((r) => r.id === "git:bbbbbbbbbbbb"),
          null,
          SAMPLE_GH_SNAPSHOT,
          {},
        ).identities.label,
        unknown: model.describeContributorProfile(unknownBob, null, countsOnly, {}).identities
          .label,
      },
      // A capped batch names the selected contributor's commit first.
      cappedBatch: [
        ...model.collectEnrichmentTargets(SAMPLE_GIT_ROWS, countsOnly, { maxBatch: 2 }).sampleOids,
      ],
      cappedBatchWithSelection: [
        ...model.collectEnrichmentTargets(SAMPLE_GIT_ROWS, countsOnly, {
          maxBatch: 2,
          firstId: "git:dddddddddddd",
        }).sampleOids,
      ],
    };

    const detailWithIds = {
      ...SAMPLE_GIT_DETAIL,
      contributor: {
        ...SAMPLE_GIT_DETAIL.contributor,
        identities: [
          {
            contributor_id: "git:aaaaaaaaaaaa",
            name: "Alice Work",
            email: "alice@work.example",
            commits: 5,
          },
          {
            contributor_id: "git:cccccccccccc",
            name: "Alice Personal",
            email: "alice@home.example",
            commits: 2,
          },
        ],
      },
    };
    const shortCommit = (sha) => String(sha).slice(0, 7);
    const profileClosed = model.describeContributorProfile(
      alice,
      SAMPLE_GIT_DETAIL,
      SAMPLE_GH_SNAPSHOT,
      {
        shortCommit,
      },
    );
    const profileOpen = model.describeContributorProfile(alice, detailWithIds, SAMPLE_GH_SNAPSHOT, {
      shortCommit,
      identitiesExpanded: true,
    });
    // Identities are loading only while the detail that lists them is on its way.
    const identityStatus = (detail, options) =>
      model.describeContributorProfile(alice, detail, SAMPLE_GH_SNAPSHOT, {
        shortCommit,
        identitiesExpanded: true,
        ...options,
      }).identities.status;
    const identitiesStatus = {
      listed: identityStatus(detailWithIds, {}),
      detailInFlight: identityStatus(null, { detailLoading: true }),
      detailIndexing: identityStatus({ ...SAMPLE_GIT_DETAIL, progress: { state: "indexing" } }, {}),
      detailFailed: identityStatus(null, { detailError: new Error("HTTP 500") }),
      progressFailed: identityStatus(
        { ...SAMPLE_GIT_DETAIL, progress: { state: "failed" }, contributor: null },
        {},
      ),
      answeredWithout: identityStatus(SAMPLE_GIT_DETAIL, {}),
    };
    const botRow = mergedDefault.rows.find((r) => r.isBot);
    const botProfile = model.describeContributorProfile(botRow, null, SAMPLE_GH_SNAPSHOT, {
      shortCommit,
    });

    const overviewMerged = model.mergeOverviewTopContributors(SAMPLE_GIT_ROWS, SAMPLE_GH_SNAPSHOT, {
      limit: 5,
      totalCommits: 12,
    });
    const pulseDesc = pulseMod.describeRepoPulse(
      {
        is_repo: true,
        default_branch: "main",
        progress: { state: "ready", commits_scanned: 12, truncated: false },
        totals: {
          commits_default: 12,
          commits_all: 12,
          branches: 2,
          tags: 1,
          contributors_total: 4,
        },
        timeframe: {
          first_commit_at: "2024-11-11T09:00:00Z",
          last_commit_at: "2024-12-08T10:00:00Z",
        },
        cadence: { unit: "week", buckets: SAMPLE_TIMELINE },
        top_contributors: SAMPLE_GIT_ROWS,
        active_branches: [],
      },
      null,
      null,
      {
        isGithub: true,
        githubContributorsSnapshot: SAMPLE_GH_SNAPSHOT,
        mergeOverviewTopContributors: model.mergeOverviewTopContributors,
      },
    );

    steps.push({
      step: "pure model: multi-email GitHub merge, sorts, search, enrichment targets, profile, Overview merge",
      mergedOrder: mergedDefault.rows.map((r) => ({
        rank: r.rank,
        id: r.id,
        name: r.name,
        login: r.login,
        commits: r.commits,
        coauthored: r.coauthoredCommits,
        shareLabel: r.shareLabel,
        gitIds: [...r.gitIds],
        emailsCount: r.emailsCount,
        identity: r.identity,
        isBot: r.isBot,
        sparklineCounts: [...r.sparklineCounts],
      })),
      noBotsIds: noBots.rows.map((r) => r.id),
      sortPullsIds: sortPulls.rows.map((r) => r.id),
      sortNameIds: sortName.rows.map((r) => r.id),
      searchLoginIds: searchLogin.rows.map((r) => r.id),
      hasGitHubQueryMatch: {
        atHandle: model.hasGitHubQueryMatch(SAMPLE_GH_SNAPSHOT, "@octoalice"),
        profileName: model.hasGitHubQueryMatch(SAMPLE_GH_SNAPSHOT, "Alice Octocat"),
        unknown: model.hasGitHubQueryMatch(SAMPLE_GH_SNAPSHOT, "zzz-nobody"),
      },
      fragmentRoundTrip: {
        encoded: model.formatContributorFragment("gh:OctoAlice"),
        parsedEncoded: model.parseContributorFragment("#contributor=gh%3AOctoAlice"),
        parsedPlain: model.parseContributorFragment("contributor=git:aaaaaaaaaaaa"),
        resolvedMergedFromGitId:
          model.resolveSelectedContributor(mergedDefault.rows, "git:cccccccccccc")?.id ?? null,
      },
      enrichmentTargets: {
        sampleOids: [...targets.sampleOids],
        logins: [...targets.logins],
      },
      identities,
      profile: {
        id: profileClosed.id,
        avatarUrlLarge: profileClosed.avatarUrlLarge,
        githubProfileUrl: profileClosed.githubProfileUrl,
        bio: profileClosed.bio,
        facts: profileClosed.facts,
        identitiesClosedLabel: profileClosed.identities.label,
        identitiesClosedCount: profileClosed.identities.items.length,
        identitiesOpenEmails: profileOpen.identities.items.map((i) => i.email),
        identitiesStatus,
        areas: profileClosed.areas.items.map((a) => `${a.path}:${a.commits}:${a.sharePct}%`),
        areasTruncated: profileClosed.areas.truncated,
        recentCommits: profileClosed.recentCommits.map((c) => `${c.shortId}:${c.href}`),
        recentPulls: profileClosed.recentPulls.map(
          (p) => `#${p.number}:${p.state}:${p.readiness?.label ?? "none"}`,
        ),
        recentIssues: profileClosed.recentIssues.map(
          (i) => `#${i.number}:${i.displayState}:${i.href}`,
        ),
        issueMetricTotal: profileClosed.metrics.issues?.total ?? 0,
        unsafeWebsiteRejected: botProfile.facts.website === null,
      },
      overviewTopMerged: {
        mergedDuplicates: overviewMerged.mergedDuplicates,
        adjustedTotal: pulseDesc.topContributors.total,
        rows: pulseDesc.topContributors.rows.map((r) => ({
          id: r.id,
          name: r.name,
          login: r.login,
          commits: r.commits,
          href: r.href,
        })),
      },
    });
  }

  // ── Step 2: Shared projections (`git-contributors`, `git-contributor`, `github-contributors`) & counterpart view ──
  {
    const doc = createMiniDocument();
    const counterpartFetches = [];
    const sandbox = createSdkSandbox({
      document: doc,
      fetch: async (url) => {
        const u = String(url);
        counterpartFetches.push(u);
        if (u.includes("view=contributors")) {
          return makeResponse(200, {
            page: "/view/",
            counterpart: {
              provider: "github",
              label: "View on GitHub",
              url: "https://github.com/octo/demo/graphs/contributors",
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
      },
    });

    const preferredContributors = sandbox.MetabrowserSourceLineAnchors.preferredView({
      path: "",
      fragment: "contributor=gh:OctoAlice",
    });
    const preferredContributorsTab = sandbox.MetabrowserSourceLineAnchors.preferredView({
      path: "",
      fragment: "contributors",
    });
    const preferredSubfolder = sandbox.MetabrowserSourceLineAnchors.preferredView({
      path: "src",
      fragment: "contributor=gh:OctoAlice",
    });
    const preferredSubfolderTab = sandbox.MetabrowserSourceLineAnchors.preferredView({
      path: "src",
      fragment: "contributors",
    });

    const header = doc.createElement("div");
    const corner = doc.createElement("span");
    corner.className = "view-header-end";
    corner.setAttribute("data-counterpart", "");
    header.append(corner);
    doc.body.append(header);

    await sandbox.metabrowser.mountCounterpart(corner, "/view/");
    const defaultHref = corner.querySelector(".counterpart-open")?.getAttribute("href") ?? null;
    await sandbox.metabrowser.mountCounterpart(corner, "/view/", { view: "contributors" });
    const contributorsHref =
      corner.querySelector(".counterpart-open")?.getAttribute("href") ?? null;
    await sandbox.metabrowser.mountCounterpart(corner, "/view/");
    const restoredHref = corner.querySelector(".counterpart-open")?.getAttribute("href") ?? null;

    // Exercise all 3 projections in an isolated store.
    const projCalls = [];
    let dirPollStep = 0;
    let ghPostDone = false;
    const storeApi = sandbox.MetabrowserObjectStore;
    const store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(store, {
      fetch: async (url, init) => {
        const u = String(url);
        const method = init?.method ?? "GET";
        const body = init?.body ? JSON.parse(String(init.body)) : null;
        projCalls.push({ method, url: u, body });
        if (u.startsWith("/api/git/contributors")) {
          dirPollStep += 1;
          if (dirPollStep === 1) {
            return makeResponse(200, {
              ...SAMPLE_GIT_ENV,
              rows: [],
              progress: {
                state: "indexing",
                commits_scanned: 4,
                truncated: false,
                covers_since: null,
                reason: null,
              },
            });
          }
          return makeResponse(200, SAMPLE_GIT_ENV);
        }
        if (u.startsWith("/api/git/contributor?")) {
          if (u.includes("id=git%3A000000000000")) {
            return makeResponse(404, {
              error: "unknown contributor",
              code: "contributor_not_found",
            });
          }
          return makeResponse(200, SAMPLE_GIT_DETAIL);
        }
        if (u.startsWith("/api/plugin/github/contributors-refresh") && method === "POST") {
          if (body?.sample_oids?.includes("ffffffffffffffffffffffffffffffffffffffff")) {
            return makeResponse(
              409,
              { error: "pin changed", code: "pin_changed" },
              { "x-metabrowser-pin-changed": "rev-new" },
            );
          }
          ghPostDone = true;
          return makeResponse(202, {
            refresh: "started",
            contributors: { ...SAMPLE_GH_SNAPSHOT, refreshing: true },
            status_route: "/api/plugin/github/contributors",
          });
        }
        if (u.startsWith("/api/plugin/github/contributors")) {
          if (!ghPostDone) {
            return makeResponse(200, {
              state: "absent",
              reason: "not_cached",
              freshness: "absent",
              source: "https://github.com/octo/demo",
              reader: null,
              revision: null,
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
          return makeResponse(200, { ...SAMPLE_GH_SNAPSHOT, refreshing: false });
        }
        return makeResponse(404, { error: "not found" });
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });

    const dirHandle = store.projection({
      name: "git-contributors",
      params: { window: "all", scope: "default" },
    });
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const seededContrib = store.get({ type: "contributor", id: "git:aaaaaaaaaaaa" });

    const detailOk = store.projection({
      name: "git-contributor",
      params: {
        id: "git:aaaaaaaaaaaa,git:cccccccccccc",
        scope: "default",
        include_identities: "0",
      },
    });
    const detailMissing = store.projection({
      name: "git-contributor",
      params: { id: "git:000000000000", scope: "default" },
    });
    await turn();
    await new Promise((r) => setTimeout(r, 15));
    await turn();

    const ghProj = store.projection({ name: "github-contributors" });
    await turn();
    const ghBeforeRefresh = ghProj.get()?.state ?? null;
    await ghProj.refresh({ sample_oids: [OID_A1, OID_A2], logins: ["OctoAlice"], retry: true });
    await turn();
    const ghAfterRefresh = ghProj.get()?.state ?? null;
    const seededGhProfile = store.get({ type: "contributor", id: "gh:OctoAlice" });

    let pin409Code = null;
    try {
      await ghProj.refresh({ sample_oids: ["ffffffffffffffffffffffffffffffffffffffff"] });
    } catch (err) {
      pin409Code = err?.code ?? null;
    }

    dirHandle.release();
    detailOk.release();
    detailMissing.release();
    ghProj.release();

    steps.push({
      step: "shared projections and mountCounterpart view routing",
      preferredView: {
        rootContributor: preferredContributors,
        rootContributors: preferredContributorsTab,
        subfolderContributor: preferredSubfolder,
        subfolderContributors: preferredSubfolderTab,
      },
      counterpart: {
        fetches: counterpartFetches,
        defaultHref,
        contributorsHref,
        restoredHref,
      },
      gitContributors: {
        polls: dirPollStep,
        freshness: dirHandle.freshness(),
        rowCount: dirHandle.get()?.rows?.length ?? 0,
        seededGitContributorTitle: seededContrib?.title ?? null,
      },
      gitContributor: {
        okCommitsCount: detailOk.get()?.recent_commits?.length ?? 0,
        missingErrorCode: detailMissing.error()?.code ?? null,
      },
      githubContributors: {
        beforeRefresh: ghBeforeRefresh,
        afterRefresh: ghAfterRefresh,
        seededGhProfileTitle: seededGhProfile?.title ?? null,
        pin409Code,
        postBodies: projCalls.filter((c) => c.method === "POST").map((c) => c.body),
      },
    });
  }

  // ── Step 3: Mounted `renderContributorsView` lifecycle, pagination, fragment handoff, identities disclosure, avatar preservation, counterpart, local-only ──
  {
    const doc = createMiniDocument();
    const eventListeners = new Map();
    const navCalls = [];
    const openRoutes = [];
    const counterpartCalls = [];
    let activeListener = null;
    let currentFragment = "contributor=git%3Acccccccccccc";
    const apiLog = [];

    const page2Row = {
      type: "contributor",
      id: "git:eeeeeeeeeeee",
      href: "/view/#contributor=git:eeeeeeeeeeee",
      title: "Eve PageTwo",
      updated_at: "2024-11-14T10:00:00Z",
      actor: {
        name: "Eve PageTwo",
        login: null,
        avatar_url: null,
        is_bot: false,
        contributor_id: "git:eeeeeeeeeeee",
      },
      commits: 1,
      coauthored_commits: 0,
      share: 0.0769,
      first_commit_at: "2024-11-14T10:00:00Z",
      last_commit_at: "2024-11-14T10:00:00Z",
      is_bot: false,
      emails_count: 1,
      sample_commit_oid: OID_UNRES,
      sparkline: [1, 0, 0, 0],
    };

    const sandbox = createSdkSandbox({
      document: doc,
      addEventListener(type, fn) {
        if (!eventListeners.has(type)) {
          eventListeners.set(type, new Set());
        }
        eventListeners.get(type).add(fn);
      },
      removeEventListener(type, fn) {
        eventListeners.get(type)?.delete(fn);
      },
      dispatchEvent(ev) {
        for (const fn of [...(eventListeners.get(ev.type) ?? [])]) {
          fn(ev);
        }
        return true;
      },
      METABROWSER_REPOSITORY_CONTEXT: {
        owner: "octo",
        name: "demo",
        host: "github.com",
        served_prefix: "",
      },
    });

    // Attach window listener shim on globalThis for contributors-view.js ES module.
    const prevWindow = globalThis.window;
    const prevDocument = globalThis.document;
    globalThis.window = sandbox;
    globalThis.document = doc;

    try {
      const storeApi = sandbox.MetabrowserObjectStore;
      const store = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-view", repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(store, {
        fetch: async (url, init) => {
          const u = String(url);
          const method = init?.method ?? "GET";
          apiLog.push(`${method} ${u}`);
          if (u.startsWith("/api/git/contributors")) {
            if (u.includes("after=cursor-p2")) {
              return makeResponse(200, {
                ...SAMPLE_GIT_ENV,
                rows: [page2Row],
                next_after: null,
                complete: true,
                totals: {
                  ...SAMPLE_GIT_ENV.totals,
                  contributors_total: 5,
                  contributors_matching: 5,
                },
              });
            }
            return makeResponse(200, {
              ...SAMPLE_GIT_ENV,
              next_after: "cursor-p2",
              complete: true,
              totals: { ...SAMPLE_GIT_ENV.totals, contributors_total: 5, contributors_matching: 5 },
            });
          }
          if (u.startsWith("/api/git/contributor?")) {
            const withIds = u.includes("include_identities=1");
            return makeResponse(200, {
              ...SAMPLE_GIT_DETAIL,
              contributor: {
                ...SAMPLE_GIT_DETAIL.contributor,
                identities: withIds
                  ? [
                      {
                        contributor_id: "git:aaaaaaaaaaaa",
                        name: "Alice Work",
                        email: "alice@work.example",
                        commits: 5,
                      },
                      {
                        contributor_id: "git:cccccccccccc",
                        name: "Alice Personal",
                        email: "alice@home.example",
                        commits: 2,
                      },
                    ]
                  : [],
              },
            });
          }
          if (u.startsWith("/api/plugin/github/contributors-refresh")) {
            return makeResponse(200, {
              refresh: "not_due",
              contributors: SAMPLE_GH_SNAPSHOT,
              status_route: "/api/plugin/github/contributors",
            });
          }
          if (u.startsWith("/api/plugin/github/contributors")) {
            return makeResponse(200, SAMPLE_GH_SNAPSHOT);
          }
          return makeResponse(404, { error: "unexpected" });
        },
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });

      const stage = doc.createElement("div");
      const corner = doc.createElement("span");
      corner.className = "view-header-end";
      corner.setAttribute("data-counterpart", "");
      const container = doc.createElement("div");
      container.className = "content-body folder-contributors-host";
      container.clientHeight = 600;
      container.scrollHeight = 2000;
      stage.append(corner, container);
      doc.body.append(stage);

      const viewMb = Object.assign(Object.create(sandbox.metabrowser), {
        objects: store,
        navigation: {
          current: () => ({ path: "", fragment: currentFragment }),
          open: async (target, opts) => {
            navCalls.push({ target, opts });
            currentFragment = target.fragment ?? "";
          },
          openRoute: (href) => {
            openRoutes.push(href);
            return true;
          },
        },
        viewState: {
          subscribeActive(_el, listener) {
            activeListener = listener;
            listener(true);
            return () => {
              activeListener = null;
            };
          },
        },
        mountCounterpart: async (_el, page, opts) => {
          counterpartCalls.push({ page, view: opts?.view ?? "" });
          return null;
        },
      });

      const countViewListeners = () =>
        (eventListeners.get("metabrowser:navigation-fragment")?.size ?? 0) +
        (eventListeners.get("metabrowser:pin-changed")?.size ?? 0);
      const listenersBeforeMount = countViewListeners();

      const healthProviders = new Map();
      const observedStore = {
        ...store,
        registerHealthProvider(partId, fn) {
          healthProviders.set(partId, fn);
          return () => {
            if (healthProviders.get(partId) === fn) {
              healthProviders.delete(partId);
            }
          };
        },
      };
      const handle = await viewMod.renderContributorsView(
        container,
        { path: "" },
        Object.assign(Object.create(viewMb), { objects: observedStore }),
        {
          isGithub: true,
          pagePath: "/view/",
          debounceMs: 0,
        },
      );
      await handle.ready;
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      const listenersAddedOnMount = countViewListeners() - listenersBeforeMount;

      // Verify initial fragment (`git:cccccccccccc`) resolved onto merged `gh:OctoAlice`!
      const initialSelected =
        container
          .querySelector(".folder-contributors-profile")
          ?.getAttribute("data-selected-contributor") ?? null;
      const toolbarHasRefreshBtn = container
        .querySelectorAll(".folder-contributors-toolbar button")
        .some((b) => /refresh/i.test(b.textContent));
      assert.equal(
        container.querySelectorAll("select").length,
        0,
        "Contributors toolbar must use filterControls.menuGroupHtml instead of native <select>",
      );
      const sortWrapHtml = container.querySelector(".folder-contributors-sort")?.innerHTML ?? "";
      assert.ok(
        sortWrapHtml.includes('data-chip-menu="contributors-sort"') &&
          sortWrapHtml.includes("Commits"),
        "expected filterControls sort menu defaulting to Commits",
      );
      const sheetInjected = doc.head
        .querySelectorAll("link")
        .some((l) => String(l.href).endsWith("contributors.css"));

      // Capture avatar <img> DOM identity BEFORE refresh().
      const dirImgBefore = container.querySelector(".folder-contributors-row img");
      const profileImgBefore = container.querySelector(".folder-contributors-profile-identity img");
      assert.ok(dirImgBefore, "directory row avatar img missing");
      assert.ok(profileImgBefore, "profile 48px avatar img missing");

      // Expand Merged Git Identities disclosure -> triggers `include_identities=1`!
      const idToggle = container.querySelector(".folder-contributors-identities-toggle");
      assert.ok(idToggle, "identities disclosure toggle missing");
      const idBody = container.querySelector(".folder-contributors-identities-body");
      assert.ok(
        idToggle.getAttribute("aria-controls") &&
          idToggle.getAttribute("aria-controls") === idBody?.id,
        "identities disclosure toggle must wire aria-controls to its body id",
      );
      idToggle.click();
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      const disclosedEmails = container
        .querySelectorAll(".folder-contributors-identity-item")
        .map((el) => el.textContent);

      // Automatic scroll-driven pagination.
      const beforePageCount = container.querySelectorAll(".folder-contributors-row").length;
      const sentinel = container.querySelector(
        ".folder-contributors-pagination-sentinel .mb-infinite-scroll-sentinel",
      );
      assert.ok(
        sentinel &&
          !sentinel.closest("[hidden]") &&
          sentinel.getAttribute("data-state") === "ready",
        "infinite-scroll sentinel should be mounted and ready",
      );
      container.scrollTop = 1200;
      container.dispatchEvent({ type: "scroll" });
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      const afterPageCount = container.querySelectorAll(".folder-contributors-row").length;
      container.scrollTop = 0;

      // Refresh (`1`) preserves both directory and profile avatar <img> nodes!
      const refreshedOk = await handle.refresh();
      await turn();
      const dirImgAfter = container.querySelector(".folder-contributors-row img");
      const profileImgAfter = container.querySelector(".folder-contributors-profile-identity img");

      // Live fragment update selects Bob (`git:bbbbbbbbbbbb`).
      sandbox.dispatchEvent({
        type: "metabrowser:navigation-fragment",
        detail: { target: { path: "", fragment: "contributor=git:bbbbbbbbbbbb" } },
      });
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      const afterLiveFragSelected =
        container
          .querySelector(".folder-contributors-profile")
          ?.getAttribute("data-selected-contributor") ?? null;

      assert.equal(
        healthProviders.get("folder.contributors")?.()?.level,
        "online",
        "mounted Contributors view on GitHub root should register folder.contributors health provider",
      );
      // Deactivating tab restores default counterpart; disposing cleans up cleanly.
      activeListener?.(false);
      handle.dispose();
      assert.equal(
        healthProviders.has("folder.contributors"),
        false,
        "disposing Contributors view must unregister folder.contributors health provider",
      );
      const listenersLeakedAfterDispose = countViewListeners() - listenersBeforeMount;
      const githubCounterpartCalls = [...counterpartCalls];

      // Local-only Git repo mounts with ZERO GitHub requests and ZERO notices!
      const localApiLog = [];
      const localStore = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-local", repository: "local" }),
      });
      storeApi.registerPulseProjections(localStore, {
        fetch: async (url) => {
          const u = String(url);
          localApiLog.push(u);
          if (u.startsWith("/api/git/contributors")) {
            return makeResponse(200, SAMPLE_GIT_ENV);
          }
          if (u.startsWith("/api/git/contributor?")) {
            return makeResponse(200, SAMPLE_GIT_DETAIL);
          }
          return makeResponse(500, { error: "unexpected" });
        },
        gitPollIntervalMs: 5,
      });
      const localHealthProviders = new Map();
      const localObservedStore = {
        ...localStore,
        registerHealthProvider(partId, fn) {
          localHealthProviders.set(partId, fn);
          return () => localHealthProviders.delete(partId);
        },
      };
      const localContainer = doc.createElement("div");
      doc.body.append(localContainer);
      const localHandle = await viewMod.renderContributorsView(
        localContainer,
        { path: "" },
        Object.assign(Object.create(viewMb), {
          objects: localObservedStore,
          navigation: {
            current: () => ({ path: "", fragment: "" }),
            open: async () => {},
            openRoute: () => true,
          },
        }),
        { isGithub: false, pagePath: "/view/", debounceMs: 0 },
      );
      await localHandle.ready;
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      assert.equal(
        localHealthProviders.size,
        0,
        "local-only Contributors view must not register remote health providers",
      );
      const localGithubCalls = localApiLog.filter((u) => u.includes("/api/plugin/github/"));
      const localNoticeCount = localContainer.querySelectorAll(".notice").length;
      const localRowCount = localContainer.querySelectorAll(".folder-contributors-row").length;
      localHandle.dispose();

      steps.push({
        step: "mounted contributors view: fragment handoff, identities disclosure, pagination, avatar preservation, counterpart, local-only",
        sheetInjected,
        toolbarHasRefreshBtn,
        initialSelected,
        disclosedEmails,
        pagination: { beforePageCount, afterPageCount },
        refresh: {
          returnedTrue: refreshedOk === true,
          dirImgPreserved: dirImgBefore === dirImgAfter,
          profileImgPreserved: profileImgBefore === profileImgAfter,
          profileImgWidth: profileImgBefore.getAttribute("width"),
        },
        afterLiveFragSelected,
        counterpartCalls: githubCounterpartCalls,
        listenersAddedOnMount,
        listenersLeakedAfterDispose,
        includedIdentitiesRequested: apiLog.some((entry) => entry.includes("include_identities=1")),
        localOnly: {
          githubCalls: localGithubCalls.length,
          noticeCount: localNoticeCount,
          rowCount: localRowCount,
        },
      });
    } finally {
      globalThis.window = prevWindow;
      globalThis.document = prevDocument;
    }
  }

  // ── Step 4: Regression coverage (A1 Layer 1 pagination, A2 runProjection re-entrancy & cold-load race, A3 deep link & identities reset, A4 cold POST errors, A5 client-filtered pagination, A7 16-ID cap) ──
  {
    const coldGh = {
      state: "absent",
      reason: "not_cached",
      freshness: "absent",
      source: "https://github.com/octo/demo",
      reader: null,
      revision: null,
      refreshing: false,
      last_refresh: null,
      attributions_by_oid: {},
      attributions_by_git_id: {},
      profiles: {},
      pulls_by_login: {},
      pulls_limited: false,
      recent_pulls: [],
    };

    // A1: Layer 1 ready page (`complete: true` + non-null `next_after`) reports `hasMore: true`.
    const layer1Page = {
      ...SAMPLE_GIT_ENV,
      rows: SAMPLE_GIT_ROWS.slice(0, 2),
      next_after: "v1:gen-1:2",
      complete: true,
      totals: {
        ...SAMPLE_GIT_ENV.totals,
        contributors_total: 60,
        contributors_matching: 60,
      },
    };
    const a1Desc = model.describeContributorsView(layer1Page, null, {}, { isGithub: false });

    // A4: Cold-cache POST HTTP 500 and HTTP 429 `too_many` errors follow the Two-Tier Error UX
    // Grammar: suppressed inline over healthy local Git contributors (with Cloud Status health),
    // and preserved inline with Retry when no local Git contributor rows render.
    const err500 = Object.assign(new Error("POST failed (500)"), { status: 500, code: null });
    const err429 = Object.assign(new Error("POST failed (429)"), { status: 429, code: "too_many" });
    const a4Desc500 = model.describeContributorsView(
      layer1Page,
      coldGh,
      {},
      { isGithub: true, ghError: err500 },
    );
    const a4Desc429 = model.describeContributorsView(
      layer1Page,
      coldGh,
      {},
      { isGithub: true, ghError: err429 },
    );
    const a4Notice500 = a4Desc500.githubNotice;
    const a4Notice429 = a4Desc429.githubNotice;
    const emptyLayer1Page = { ...layer1Page, rows: [] };
    const a4EmptyNotice500 = model.describeContributorsView(
      emptyLayer1Page,
      coldGh,
      {},
      { isGithub: true, ghError: err500 },
    ).githubNotice;
    const a4EmptyNotice429 = model.describeContributorsView(
      emptyLayer1Page,
      coldGh,
      {},
      { isGithub: true, ghError: err429 },
    ).githubNotice;
    // Saved data a newer Metabrowser wrote: the notice offers the page's one reset over the
    // profiles the record still holds.
    const newerCacheNotice = model.describeContributorsView(
      layer1Page,
      {
        ...coldGh,
        state: "stale",
        reason: "newer_cache",
        profiles: { ZaraDev: { login: "ZaraDev", name: "Zara" } },
        last_refresh: {
          outcome: "newer_cache",
          at: "2026-12-20T15:55:00Z",
          message: "catalog schema 9 is newer than this build",
        },
      },
      {},
      { isGithub: true },
    ).githubNotice;

    // A5: Client-side `@login` filter with `hasMore: true` keeps loaded/total counts honest.
    const a5Desc = model.describeContributorsView(
      layer1Page,
      { ...coldGh, state: "current", profiles: { ZaraDev: { login: "ZaraDev", name: "Zara" } } },
      { q: "@zaradev" },
      { isGithub: true, clientFilterQuery: true },
    );

    // A7: Merging > 16 local Git emails sorts `gitIds` by highest commits first and caps detail IDs at 16.
    const prolificRows = Array.from({ length: 20 }, (_, i) => {
      const idx = i + 1;
      const hex = String(idx).padStart(12, "0");
      return {
        ...SAMPLE_GIT_ROWS[0],
        id: `git:${hex}`,
        title: `Prolific ${idx}`,
        actor: {
          name: `Prolific ${idx}`,
          login: null,
          avatar_url: null,
          is_bot: false,
          contributor_id: `git:${hex}`,
        },
        commits: idx * 2,
        sample_commit_oid: String(idx).padStart(40, "a"),
      };
    });
    const prolificGh = {
      ...SAMPLE_GH_SNAPSHOT,
      attributions_by_git_id: Object.fromEntries(prolificRows.map((r) => [r.id, "ProlificDev"])),
      profiles: {
        ProlificDev: {
          login: "ProlificDev",
          name: "Prolific Developer",
          avatar_url: null,
          avatar_url_large: null,
          is_bot: false,
          stale: false,
        },
      },
    };
    const prolificMerged = model.mergeGitAndGitHubContributors(prolificRows, prolificGh, {
      totalWindowCommits: 500,
    });
    const cappedDetailIds = model.capDetailGitIds(prolificMerged[0].gitIds);

    // A2 (SDK): Re-entrant `refresh(otherOpts)` inside start notification + `AbortError` isolation.
    const sdkDoc = createMiniDocument();
    const sdkSandbox = createSdkSandbox({ document: sdkDoc });
    const reentrantStore = sdkSandbox.MetabrowserObjectStore.createObjectStore();
    const invokedBatches = [];
    reentrantStore.registerProjection("reentrant-proj", () => ({
      scope: "revision",
      read: async () => ({ initial: true }),
      refresh: async (opts) => {
        invokedBatches.push(opts?.batch ?? "none");
        if (opts?.abortNow) {
          const err = new Error("Aborted");
          err.name = "AbortError";
          throw err;
        }
        return { batch: opts?.batch ?? "none" };
      },
    }));
    const reentrantHandle = reentrantStore.projection({ name: "reentrant-proj" });
    await turn();
    let triggeredReentrant = false;
    const unsubReentrant = reentrantHandle.subscribe(() => {
      if (!triggeredReentrant && reentrantHandle.freshness() === "refreshing") {
        triggeredReentrant = true;
        void reentrantHandle.refresh({ batch: "b" });
      }
    });
    await reentrantHandle.refresh({ batch: "a" });
    await new Promise((r) => setTimeout(r, 15));
    await turn();
    unsubReentrant();
    const reentrantWinner = reentrantHandle.get()?.batch ?? null;
    await reentrantHandle.refresh({ batch: "abort", abortNow: true }).catch(() => {});
    await turn();
    const abortPoisonedError = reentrantHandle.error();
    const abortFreshness = reentrantHandle.freshness();
    reentrantHandle.release();

    // A2 + A3 + A5 + A7 (Mounted view): Cold-cache direct mount with `#contributor=gh%3ABobGH`,
    // fallback selection resetting `identitiesExpanded`, client-filtered pagination copy, and
    // capped 16-ID `/api/git/contributor` request.
    const doc = createMiniDocument();
    const sandbox = createSdkSandbox({
      document: doc,
      METABROWSER_REPOSITORY_CONTEXT: {
        owner: "octo",
        name: "demo",
        host: "github.com",
        served_prefix: "",
      },
    });
    const prevWindow = globalThis.window;
    const prevDocument = globalThis.document;
    globalThis.window = sandbox;
    globalThis.document = doc;
    try {
      const storeApi = sandbox.MetabrowserObjectStore;
      const store = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-cold", repository: "github.com/octo/demo" }),
      });
      const coldOid1 = "1111111111111111111111111111111111111111";
      const coldOid2 = "2222222222222222222222222222222222222222";
      const coldRows = [
        {
          ...SAMPLE_GIT_ROWS[0],
          id: "git:111111111111",
          title: "Alice",
          sample_commit_oid: coldOid1,
        },
        {
          ...SAMPLE_GIT_ROWS[1],
          id: "git:222222222222",
          title: "Bob",
          sample_commit_oid: coldOid2,
        },
      ];
      const postLog = [];
      let abortedPosts = 0;
      let ghResolved = false;
      const detailUrls = [];

      const enrichedGh = {
        ...SAMPLE_GH_SNAPSHOT,
        attributions_by_oid: { [coldOid1]: "AliceGH", [coldOid2]: "BobGH" },
        attributions_by_git_id: {
          "git:111111111111": "AliceGH",
          "git:222222222222": "BobGH",
        },
        profiles: {
          AliceGH: { login: "AliceGH", name: "Alice GitHub", stale: false },
          BobGH: { login: "BobGH", name: "Bob GitHub", stale: false },
          ZaraDev: { login: "ZaraDev", name: "Zara Dev", stale: false },
        },
      };

      storeApi.registerPulseProjections(store, {
        fetch: async (url, init) => {
          const u = String(url);
          const method = init?.method ?? "GET";
          if (u.startsWith("/api/git/contributors")) {
            const parsedUrl = new URL(u, "http://localhost");
            const qParam = parsedUrl.searchParams.get("q") ?? "";
            if (qParam.toLowerCase().includes("alice")) {
              return makeResponse(200, {
                ...SAMPLE_GIT_ENV,
                rows: [coldRows[0]],
                next_after: null,
                complete: true,
                totals: {
                  ...SAMPLE_GIT_ENV.totals,
                  contributors_total: 60,
                  contributors_matching: 1,
                },
              });
            }
            return makeResponse(200, {
              ...SAMPLE_GIT_ENV,
              rows: coldRows,
              next_after: "v1:gen-1:2",
              complete: true,
              totals: {
                ...SAMPLE_GIT_ENV.totals,
                contributors_total: 60,
                contributors_matching: 60,
              },
            });
          }
          if (u.startsWith("/api/git/contributor?")) {
            detailUrls.push(u);
            if (u.includes("include_identities=1") && u.includes("git%3A222222222222")) {
              return makeResponse(500, { error: "identities boom" });
            }
            return makeResponse(200, {
              ...SAMPLE_GIT_DETAIL,
              contributor: {
                ...SAMPLE_GIT_DETAIL.contributor,
                identities: u.includes("include_identities=1")
                  ? [
                      {
                        contributor_id: "git:222222222222",
                        name: "Bob",
                        email: "bob@example.test",
                        commits: 3,
                      },
                    ]
                  : [],
              },
            });
          }
          if (u.startsWith("/api/plugin/github/contributors-refresh") && method === "POST") {
            const body = JSON.parse(String(init.body));
            const entry = { body, aborted: false };
            postLog.push(entry);
            init.signal?.addEventListener("abort", () => {
              entry.aborted = true;
              abortedPosts += 1;
            });
            await new Promise((r) => setTimeout(r, 15));
            if (init.signal?.aborted) {
              const err = new Error("Aborted");
              err.name = "AbortError";
              throw err;
            }
            ghResolved = true;
            return makeResponse(200, { refresh: "not_due", contributors: enrichedGh });
          }
          if (u.startsWith("/api/plugin/github/contributors")) {
            return makeResponse(200, ghResolved ? enrichedGh : coldGh);
          }
          return makeResponse(404, {});
        },
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });

      const container = doc.createElement("div");
      doc.body.append(container);
      const viewMb = Object.assign(Object.create(sandbox.metabrowser), {
        objects: store,
        navigation: {
          current: () => ({ path: "", fragment: "contributor=gh%3ABobGH" }),
          open: async () => {},
          openRoute: () => true,
        },
        viewState: {
          subscribeActive: (_el, fn) => {
            fn(true);
            return () => {};
          },
        },
        mountCounterpart: async () => null,
      });

      const healthProviders = new Map();
      const observedStore = {
        ...store,
        registerHealthProvider(partId, fn) {
          healthProviders.set(partId, fn);
          return () => {
            if (healthProviders.get(partId) === fn) {
              healthProviders.delete(partId);
            }
          };
        },
      };
      const handle = await viewMod.renderContributorsView(
        container,
        { path: "" },
        Object.assign(Object.create(viewMb), { objects: observedStore }),
        {
          isGithub: true,
          pagePath: "/view/",
          debounceMs: 0,
        },
      );
      await handle.ready;
      await new Promise((r) => setTimeout(r, 60));
      await turn();

      const ghProj = store.projection({ name: "github-contributors" });
      const coldGhState = ghProj.get()?.state ?? null;
      const coldGhFreshness = ghProj.freshness();
      const coldGhError = ghProj.error()?.message ?? null;
      ghProj.release();

      const deepLinkSelected =
        container
          .querySelector(".folder-contributors-profile")
          ?.getAttribute("data-selected-contributor") ?? null;
      const mergedRowIds = container
        .querySelectorAll(".folder-contributors-item")
        .map((el) => el.getAttribute("data-contributor-id"));

      // Expand Bob's identities disclosure, then filter to "Alice" -> fallback must reset disclosure!
      const bobToggle = container.querySelector(".folder-contributors-identities-toggle");
      assert.ok(bobToggle, "expected Bob identities toggle");
      bobToggle.click();
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      // Bob's identities request failed: the disclosure says so and never keeps a skeleton.
      const bobIdBody = container.querySelector(".folder-contributors-identities-body");
      const failedIdentities = {
        loading: Boolean(bobIdBody?.querySelector(".mb-delayed-loading")),
        note: bobIdBody?.querySelector(".folder-contributors-note")?.textContent ?? null,
        items: bobIdBody?.querySelectorAll(".folder-contributors-identity-item").length ?? 0,
      };

      const searchInput = container.querySelector(".folder-contributors-search");
      assert.ok(searchInput, "expected search input");
      searchInput.value = "Alice";
      searchInput.dispatchEvent({ type: "input" });
      await new Promise((r) => setTimeout(r, 20));
      await turn();

      const fallbackSelected =
        container
          .querySelector(".folder-contributors-profile")
          ?.getAttribute("data-selected-contributor") ?? null;
      const fallbackIdentitiesExpanded =
        container
          .querySelector(".folder-contributors-identities-toggle")
          ?.getAttribute("aria-expanded") ?? null;
      const leakedAliceIdentities = detailUrls.some(
        (u) => u.includes("git%3A111111111111") && u.includes("include_identities=1"),
      );

      // A5: Client-filtered `@zaradev` search with `hasMore` shows honest loaded/total copy!
      searchInput.value = "@zaradev";
      searchInput.dispatchEvent({ type: "input" });
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      const clientFilterEmptyText =
        container.querySelector(".folder-contributors-empty")?.textContent ?? null;
      const clientFilterPaginationText =
        container.querySelector(".folder-contributors-pagination-count")?.textContent ?? null;

      handle.dispose();

      // A7: Verify mounted view caps >16 merged gitIds to 16 on `/api/git/contributor`.
      const capStore = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-cap", repository: "github.com/octo/demo" }),
      });
      const capDetailIdsRequested = [];
      storeApi.registerPulseProjections(capStore, {
        fetch: async (url) => {
          const u = String(url);
          if (u.startsWith("/api/git/contributors")) {
            return makeResponse(200, {
              ...SAMPLE_GIT_ENV,
              rows: prolificRows,
              next_after: null,
              complete: true,
              totals: {
                ...SAMPLE_GIT_ENV.totals,
                contributors_total: 20,
                contributors_matching: 20,
              },
            });
          }
          if (u.startsWith("/api/git/contributor?")) {
            const idParam = new URL(u, "http://localhost").searchParams.get("id") ?? "";
            capDetailIdsRequested.push(idParam.split(",").filter(Boolean));
            return makeResponse(200, SAMPLE_GIT_DETAIL);
          }
          if (u.startsWith("/api/plugin/github/contributors")) {
            return makeResponse(200, prolificGh);
          }
          return makeResponse(404, {});
        },
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });
      const capContainer = doc.createElement("div");
      doc.body.append(capContainer);
      const capHandle = await viewMod.renderContributorsView(
        capContainer,
        { path: "" },
        Object.assign(Object.create(viewMb), {
          objects: capStore,
          navigation: {
            current: () => ({ path: "", fragment: "" }),
            open: async () => {},
            openRoute: () => true,
          },
        }),
        { isGithub: true, pagePath: "/view/", debounceMs: 0 },
      );
      await capHandle.ready;
      await new Promise((r) => setTimeout(r, 30));
      await turn();
      capHandle.dispose();

      steps.push({
        step: "regressions A1-A7: Layer 1 pagination, cold-cache race, deep link & identities reset, cold POST errors, client filter pagination, 16-ID detail cap",
        layer1Pagination: {
          nextAfter: a1Desc.pagination.nextAfter,
          hasMore: a1Desc.pagination.hasMore,
        },
        coldCacheDirectMount: {
          totalPosts: postLog.length,
          abortedPosts,
          postSpeculative: postLog[0]?.body?.speculative === true,
          postOidCount: postLog[0]?.body?.sample_oids?.length ?? 0,
          ghState: coldGhState,
          ghFreshness: coldGhFreshness,
          ghError: coldGhError,
          mergedRowIds,
          deepLinkSelected,
        },
        reentrantRunProjection: {
          invokedBatches,
          reentrantWinner,
          abortPoisonedError,
          abortFreshness,
        },
        fallbackIdentitiesReset: {
          fallbackSelected,
          fallbackIdentitiesExpanded,
          leakedAliceIdentities,
        },
        failedIdentities,
        coldPostErrors: {
          http500: a4Notice500,
          http500Health: a4Desc500.githubHealth,
          http429: a4Notice429,
          http429Health: a4Desc429.githubHealth,
          emptyHttp500: a4EmptyNotice500,
          emptyHttp429: a4EmptyNotice429,
          newerCache: newerCacheNotice,
        },
        clientFilterPagination: {
          modelPagination: a5Desc.pagination,
          emptyText: clientFilterEmptyText,
          paginationText: clientFilterPaginationText,
        },
        detailIdCap: {
          mergedGitIdsTotal: prolificMerged[0].gitIds.length,
          topGitId: prolificMerged[0].gitIds[0],
          cappedLength: cappedDetailIds.length,
          allRequestsWithinCap:
            capDetailIdsRequested.length > 0 &&
            capDetailIdsRequested.every((ids) => ids.length >= 1 && ids.length <= 16),
          finalRequestedIdCount:
            capDetailIdsRequested[capDetailIdsRequested.length - 1]?.length ?? 0,
          requestedTopId: capDetailIdsRequested[capDetailIdsRequested.length - 1]?.[0] ?? null,
        },
      });
    } finally {
      globalThis.window = prevWindow;
      globalThis.document = prevDocument;
    }
  }

  // ── Step 5: 30d same-month non-duplicate ticks, multi-month bucket_step, aligned sparkline guides ──
  {
    const mkIso = (epoch) => new Date(epoch * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
    const dec1 = Date.UTC(2026, 11, 1, 0, 0, 0) / 1000;
    const dec30Timeline = Array.from({ length: 30 }, (_, i) => ({
      start: mkIso(dec1 + i * 86400),
      end: mkIso(dec1 + (i + 1) * 86400),
      commits: i % 3 === 0 ? 2 : 0,
      authors: i % 3 === 0 ? 1 : 0,
    }));
    const env30d = {
      ...SAMPLE_GIT_ENV,
      window: "30d",
      axis: {
        start: dec30Timeline[0].start,
        end: dec30Timeline[29].end,
        unit: "day",
        bucket_count: 30,
      },
      timeline: dec30Timeline,
      rows: SAMPLE_GIT_ROWS.slice(0, 2).map((row) => ({
        ...row,
        sparkline: Array.from({ length: 30 }, (_, i) => (i % 5 === 0 ? 1 : 0)),
      })),
    };
    const desc30d = model.describeContributorsView(
      env30d,
      null,
      { window: "30d", scope: "default" },
      { isGithub: false },
    );

    const envTwoMonth = {
      ...SAMPLE_GIT_ENV,
      window: "all",
      axis: {
        start: "2020-01-01T00:00:00Z",
        end: "2020-07-01T00:00:00Z",
        unit: "month",
        bucket_step: 2,
        bucket_count: 3,
      },
      timeline: [
        { start: "2020-01-01T00:00:00Z", end: "2020-03-01T00:00:00Z", commits: 4, authors: 2 },
        { start: "2020-03-01T00:00:00Z", end: "2020-05-01T00:00:00Z", commits: 3, authors: 1 },
        { start: "2020-05-01T00:00:00Z", end: "2020-07-01T00:00:00Z", commits: 5, authors: 2 },
      ],
    };
    const descTwoMonth = model.describeContributorsView(
      envTwoMonth,
      null,
      { window: "all", scope: "default" },
      { isGithub: false },
    );

    // Review A (A2): live wire shape WITHOUT `axis.bucket_step` infers 2-month and 3-month
    // steps cleanly from `[start, end)` timeline timestamps.
    const envTwoMonthNoStep = {
      ...envTwoMonth,
      axis: {
        start: "2020-01-01T00:00:00Z",
        end: "2020-07-01T00:00:00Z",
        unit: "month",
        bucket_count: 3,
      },
    };
    const descTwoMonthInferred = model.describeContributorsView(
      envTwoMonthNoStep,
      null,
      { window: "all", scope: "default" },
      { isGithub: false },
    );
    assert.equal(
      descTwoMonthInferred.axis.bucketStep,
      2,
      "Contributors must infer 2-month step without axis.bucket_step",
    );
    assert.equal(descTwoMonthInferred.axis.caption, "Commits per 2 months · All time");
    assert.equal(
      descTwoMonthInferred.timeline[0]?.tooltip,
      "Jan – Feb 2020 · 4 commits (2 authors)",
    );

    const quarterTimeline20 = Array.from({ length: 20 }, (_, i) => {
      const y1 = 2020 + Math.floor((i * 3) / 12);
      const m1 = (i * 3) % 12;
      const y2 = 2020 + Math.floor(((i + 1) * 3) / 12);
      const m2 = ((i + 1) * 3) % 12;
      return {
        start: mkIso(Date.UTC(y1, m1, 1) / 1000),
        end: mkIso(Date.UTC(y2, m2, 1) / 1000),
        commits: i + 1,
        authors: 1,
      };
    });
    const envQuarterNoStep = {
      ...SAMPLE_GIT_ENV,
      window: "all",
      axis: {
        start: quarterTimeline20[0].start,
        end: quarterTimeline20[19].end,
        unit: "month",
        bucket_count: 20,
      },
      timeline: quarterTimeline20,
      rows: SAMPLE_GIT_ROWS.slice(0, 1).map((row) => ({
        ...row,
        sparkline: Array.from({ length: 20 }, () => 1),
      })),
    };
    const descQuarterInferred = model.describeContributorsView(
      envQuarterNoStep,
      null,
      { window: "all", scope: "default" },
      { isGithub: false },
    );
    assert.equal(
      descQuarterInferred.axis.bucketStep,
      3,
      "Contributors must infer 3-month quarter step without axis.bucket_step",
    );
    assert.equal(descQuarterInferred.axis.caption, "Commits per quarter · All time");

    // Review A (A1): verify wide-density minimum fractional tick gap >= 0.14 for count=10, 11, 20.
    for (const [count, stepMonths] of [
      [10, 1],
      [11, 1],
      [20, 3],
    ]) {
      const timeline = Array.from({ length: count }, (_, i) => {
        const y1 = 2020 + Math.floor((i * stepMonths) / 12);
        const m1 = (i * stepMonths) % 12;
        const y2 = 2020 + Math.floor(((i + 1) * stepMonths) / 12);
        const m2 = ((i + 1) * stepMonths) % 12;
        return {
          start: mkIso(Date.UTC(y1, m1, 1) / 1000),
          end: mkIso(Date.UTC(y2, m2, 1) / 1000),
          commits: 1,
          authors: 1,
        };
      });
      const d = model.describeContributorsView(
        {
          ...SAMPLE_GIT_ENV,
          window: "all",
          axis: {
            start: timeline[0].start,
            end: timeline[count - 1].end,
            unit: "month",
            bucket_count: count,
          },
          timeline,
          rows: SAMPLE_GIT_ROWS.slice(0, 1).map((row) => ({
            ...row,
            sparkline: Array.from({ length: count }, () => 1),
          })),
        },
        null,
        { window: "all", scope: "default" },
        { isGithub: false },
      );
      const wide = d.axis.ticks.wide;
      assert.ok(wide.length >= 3, `expected >= 3 wide ticks for count=${count}`);
      for (let i = 1; i < wide.length; i += 1) {
        const gap = (wide[i].positionPct - wide[i - 1].positionPct) / 100;
        assert.ok(
          gap >= 0.14 - 1e-4,
          `Contributors count=${count} wide tick gap ${gap.toFixed(4)} < 0.14 (${wide[i - 1].label} -> ${wide[i].label})`,
        );
      }
    }

    const doc = createMiniDocument();
    const sandbox = createSdkSandbox({ document: doc });
    const prevWindow = globalThis.window;
    const prevDocument = globalThis.document;
    globalThis.window = sandbox;
    globalThis.document = doc;
    let domCheck;
    try {
      const storeApi30d = sandbox.MetabrowserObjectStore;
      const store30d = storeApi30d.createObjectStore({
        getScope: () => ({ revision: "rev-contrib-30d", repository: "" }),
      });
      storeApi30d.registerPulseProjections(store30d, {
        fetch: async (url) => {
          const u = String(url);
          if (u.startsWith("/api/git/contributors")) {
            return makeResponse(200, env30d);
          }
          if (u.startsWith("/api/git/contributor?")) {
            return makeResponse(200, SAMPLE_GIT_DETAIL);
          }
          return makeResponse(404, {});
        },
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });
      let triggerToolbarChange = null;
      const mb30d = Object.assign(Object.create(sandbox.metabrowser), {
        objects: store30d,
        filterControls: Object.assign(Object.create(sandbox.metabrowser.filterControls), {
          bind(_root, handlers) {
            triggerToolbarChange = handlers.onChange ?? null;
            return () => {};
          },
        }),
        navigation: {
          current: () => ({ path: "", fragment: "" }),
          open: async () => {},
          openRoute: () => true,
        },
      });
      const container = doc.createElement("div");
      doc.body.append(container);
      const handle = await viewMod.renderContributorsView(container, { path: "" }, mb30d, {
        isGithub: false,
        pagePath: "/view/",
        debounceMs: 0,
      });
      await handle.ready;
      triggerToolbarChange?.("contributors-window", "30d", "one");
      await new Promise((r) => setTimeout(r, 30));
      await turn();
      const aggGuides = container
        .querySelectorAll(".folder-contributors-timeline-chart [data-guide-densities]")
        .map(
          (el) =>
            `${el.getAttribute("data-bucket-index")}:${el.getAttribute("data-guide-densities")}`,
        );
      const firstRowGuides = (
        container
          .querySelector(".folder-contributors-row-sparkline")
          ?.querySelectorAll("[data-guide-densities]") ?? []
      ).map(
        (el) =>
          `${el.getAttribute("data-bucket-index")}:${el.getAttribute("data-guide-densities")}`,
      );
      domCheck = {
        caption:
          container.querySelector(".folder-contributors-timeline-caption")?.textContent?.trim() ??
          null,
        tickLabels: container
          .querySelectorAll(".folder-contributors-axis-labels .pulse-timeline-tick")
          .map((el) => el.textContent),
        aggGuideCount: aggGuides.length,
        guidesMatchRowSparkline: JSON.stringify(aggGuides) === JSON.stringify(firstRowGuides),
      };
      handle.dispose();
    } finally {
      globalThis.window = prevWindow;
      globalThis.document = prevDocument;
    }

    steps.push({
      step: "timeline axes: 30d non-duplicate day ticks, multi-month bucket_step, and aligned per-row sparkline guides",
      window30d: {
        caption: desc30d.axis.caption,
        startLabel: desc30d.axis.startLabel,
        endLabel: desc30d.axis.endLabel,
        startDiffersFromEnd: desc30d.axis.startLabel !== desc30d.axis.endLabel,
        tickCounts: {
          narrow: desc30d.axis.ticks.narrow.length,
          medium: desc30d.axis.ticks.medium.length,
          wide: desc30d.axis.ticks.wide.length,
        },
        mediumLabels: desc30d.axis.ticks.medium.map((t) => t.label),
        allDensitiesUnique: [
          desc30d.axis.ticks.narrow,
          desc30d.axis.ticks.medium,
          desc30d.axis.ticks.wide,
        ].every((list) => new Set(list.map((t) => t.label)).size === list.length),
      },
      twoMonthAll: {
        bucketStep: descTwoMonth.axis.bucketStep,
        caption: descTwoMonth.axis.caption,
        firstTooltip: descTwoMonth.timeline[0]?.tooltip ?? null,
      },
      domCheck,
    });
  }

  // ── Step 6: `contributor_aliases` precedence (`attributions_by_git_id` > `attributions_by_oid`) ──
  {
    const aliasOverrideGh = {
      ...SAMPLE_GH_SNAPSHOT,
      attributions_by_git_id: {
        ...SAMPLE_GH_SNAPSHOT.attributions_by_git_id,
        "git:aaaaaaaaaaaa": "OctoAlice",
        "git:cccccccccccc": "OctoAlice",
        "git:bbbbbbbbbbbb": "OctoAlice",
      },
      attributions_by_oid: {
        ...SAMPLE_GH_SNAPSHOT.attributions_by_oid,
        [OID_A1]: "StaleOidLogin",
        [OID_BOB]: "StaleOidLogin",
      },
      profiles: {
        ...SAMPLE_GH_SNAPSHOT.profiles,
        StaleOidLogin: {
          login: "StaleOidLogin",
          name: "Stale OID Name",
          avatar_url: "https://avatars.githubusercontent.com/u/99?s=40",
          stale: false,
        },
      },
    };
    const aliasDesc = model.describeContributorsView(
      {
        ...SAMPLE_GIT_ENV,
        totals: {
          ...SAMPLE_GIT_ENV.totals,
          contributors_total: 4,
          contributors_matching: 4,
          contributors_active_30d: 4,
        },
      },
      aliasOverrideGh,
      { window: "all", scope: "default", sort: "commits", includeBots: true },
      { isGithub: true },
    );
    steps.push({
      step: "contributor_aliases override precedence and deduplicated summary tallies",
      mergedIds: aliasDesc.rows.map((r) => r.id),
      aliceMergedCommits: aliasDesc.rows[0]?.commits ?? 0,
      aliceMergedGitIds: aliasDesc.rows[0]?.gitIds ?? [],
      dedupedSummary: {
        contributorsTotal: aliasDesc.summary.contributorsTotal,
        contributorsActive30d: aliasDesc.summary.contributorsActive30d,
      },
    });
  }

  // ── Step 7 (mb-qdt9): Contributors flicker kill (`RECREATED_LOADING === 0`) ──
  {
    const doc = createMiniDocument();
    const flickerSandbox = createSdkSandbox({ document: doc });
    const prevWindow = globalThis.window;
    const prevDocument = globalThis.document;
    globalThis.window = flickerSandbox;
    globalThis.document = doc;
    let loadingPreserved = false;
    try {
      let releaseContributors = () => {};
      const contributorsGate = new Promise((resolve) => {
        releaseContributors = resolve;
      });
      const flickerFetch = async (url) => {
        const u = String(url);
        if (u.startsWith("/api/git/contributors")) {
          await contributorsGate;
          return makeResponse(200, SAMPLE_GIT_ENV);
        }
        if (u.startsWith("/api/git/contributor?")) {
          return makeResponse(200, SAMPLE_GIT_DETAIL);
        }
        if (u.startsWith("/api/plugin/github/contributors")) {
          return makeResponse(200, SAMPLE_GH_SNAPSHOT);
        }
        throw new Error(`Unexpected Step 7 fetch ${u}`);
      };
      const flickerStoreApi = flickerSandbox.MetabrowserObjectStore;
      const flickerStore = flickerStoreApi.createObjectStore({
        getScope: () => ({ revision: "rev-contrib-flicker", repository: "github.com/octo/demo" }),
      });
      flickerStoreApi.registerPulseProjections(flickerStore, {
        fetch: flickerFetch,
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
        maxPolls: 10,
      });
      const mbFlicker = Object.assign(Object.create(flickerSandbox.metabrowser), {
        objects: flickerStore,
        navigation: {
          current: () => ({ path: "", fragment: "" }),
          open: async () => {},
          openRoute: () => true,
        },
      });
      const container = doc.createElement("div");
      doc.body.append(container);
      const handle = await viewMod.renderContributorsView(container, { path: "" }, mbFlicker, {
        isGithub: true,
        pagePath: "/view/",
        debounceMs: 0,
      });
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
      const loadingBefore = container.querySelector(".folder-contributors-loading");
      assert.ok(loadingBefore, "expected initial Contributors loading block while pending");
      await waitForCondition(
        () => flickerStore.peekProjection({ name: "github-contributors" }) !== undefined,
        "github-contributors settled while git-contributors pending",
      );
      const loadingAfter = container.querySelector(".folder-contributors-loading");
      loadingPreserved = Boolean(loadingBefore) && loadingBefore === loadingAfter;
      assert.equal(
        loadingPreserved,
        true,
        "Contributors loading block must keep DOM node identity",
      );
      releaseContributors();
      await waitForCondition(
        () => !container.querySelector(".folder-contributors-loading"),
        "Contributors loading cleared",
      );
      handle.dispose();

      // A4: ensureContributorsStyles retries cleanly after stylesheet <link> load error.
      const contribSheetLinks = [];
      const contribSheetDoc = {
        head: {
          append(node) {
            contribSheetLinks.push(node);
            if (contribSheetLinks.length === 1) {
              queueMicrotask(() => node._emit("error"));
            } else {
              node.sheet = {};
              queueMicrotask(() => node._emit("load"));
            }
          },
        },
        querySelector() {
          return contribSheetLinks.find((n) => n._connected) ?? null;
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
      await viewMod.ensureContributorsStyles(contribSheetDoc);
      assert.equal(contribSheetLinks.length, 1);
      assert.equal(contribSheetLinks[0]._connected, false);
      await viewMod.ensureContributorsStyles(contribSheetDoc);
      assert.equal(contribSheetLinks.length, 2);
      assert.equal(contribSheetLinks[1]._connected, true);
    } finally {
      globalThis.window = prevWindow;
      globalThis.document = prevDocument;
    }

    steps.push({
      step: "mb-qdt9 Contributors flicker kill: loading node preserved across subscriber ticks",
      recreatedLoading: loadingPreserved ? 0 : 1,
      stylesheetRetrySucceeded: true,
    });
  }

  // ── Step 8: A held enrichment asks once the hold lifts, mounted or on the next mount ──
  {
    /**
     * Mount Contributors while the server holds its automatic asks with a budget floor
     * whose time the scenario then reaches, with the view mounted or between two mounts;
     * or, as the baseline, with no hold. The GitHub snapshot lacks a profile the rows
     * name, which the view's enrichment asks for.
     *
     * @param {"unheld" | "mounted" | "between"} lift
     */
    async function liftScenario(lift) {
      const doc = createMiniDocument();
      const liftSandbox = createSdkSandbox({ document: doc });
      const prevWindow = globalThis.window;
      const prevDocument = globalThis.document;
      globalThis.window = liftSandbox;
      globalThis.document = doc;
      let clockNow = Date.now();
      const holdUntil = lift === "unheld" ? clockNow : clockNow + 600_000;
      const timers = new Map();
      let nextTimer = 1;
      const posts = [];
      const liftFetch = async (url, init = {}) => {
        const u = String(url);
        if (u.startsWith("/api/git/contributors")) {
          return makeResponse(200, SAMPLE_GIT_ENV);
        }
        if (u.startsWith("/api/git/contributor?")) {
          return makeResponse(200, SAMPLE_GIT_DETAIL);
        }
        if (u.startsWith("/api/plugin/github/contributors-refresh")) {
          posts.push(JSON.parse(String(init.body ?? "null")));
          return makeResponse(200, {
            refresh: "not_due",
            contributors: { ...SAMPLE_GH_SNAPSHOT, hold: null },
          });
        }
        if (u.startsWith("/api/plugin/github/contributors")) {
          return makeResponse(200, {
            ...SAMPLE_GH_SNAPSHOT,
            hold:
              clockNow < holdUntil
                ? { reason: "budget_floor", retry_at: new Date(holdUntil).toISOString() }
                : null,
          });
        }
        throw new Error(`Unexpected Step 8 fetch ${u}`);
      };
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
      try {
        const liftStoreApi = liftSandbox.MetabrowserObjectStore;
        const liftStore = liftStoreApi.createObjectStore({
          getScope: () => ({ revision: "rev-contrib-lift", repository: "github.com/octo/demo" }),
          now: () => clockNow,
          setTimeout(fn, delayMs) {
            const id = nextTimer;
            nextTimer += 1;
            timers.set(id, { at: clockNow + delayMs, fn });
            return id;
          },
          clearTimeout: (id) => timers.delete(id),
        });
        liftStoreApi.registerPulseProjections(liftStore, {
          fetch: liftFetch,
          now: () => clockNow,
          gitPollIntervalMs: 5,
          metadataPollIntervalMs: 5,
          maxPolls: 10,
        });
        const mbLift = Object.assign(Object.create(liftSandbox.metabrowser), {
          objects: liftStore,
          navigation: {
            current: () => ({ path: "", fragment: "" }),
            open: async () => {},
            openRoute: () => true,
          },
        });
        const mount = async () => {
          const container = doc.createElement("div");
          doc.body.append(container);
          const handle = await viewMod.renderContributorsView(container, { path: "" }, mbLift, {
            isGithub: true,
            pagePath: "/view/",
            debounceMs: 0,
          });
          await waitForCondition(
            () =>
              liftStore.peekProjection({ name: "github-contributors" }) !== undefined &&
              !container.querySelector(".folder-contributors-loading"),
            "Contributors painted under the hold",
          );
          return handle;
        };
        const moveToLift = () => {
          clockNow = holdUntil;
          for (const [id, timer] of [...timers]) {
            if (timer.at <= clockNow) {
              timers.delete(id);
              timer.fn();
            }
          }
        };
        let handle = await mount();
        const postsWhileHeld = lift === "unheld" ? 0 : posts.length;
        if (lift === "mounted") {
          moveToLift();
        } else if (lift === "between") {
          handle.dispose();
          moveToLift();
          handle = await mount();
        }
        await waitForCondition(() => posts.length > postsWhileHeld, "enrichment after the lift");
        // Whatever else the enrichment asks arrives within its own turns.
        await new Promise((r) => setTimeout(r, 50));
        handle.dispose();
        return { postsWhileHeld, enrichment: posts.slice(postsWhileHeld) };
      } finally {
        globalThis.window = prevWindow;
        globalThis.document = prevDocument;
      }
    }

    const unheld = await liftScenario("unheld");
    const mounted = await liftScenario("mounted");
    const remounted = await liftScenario("between");
    assert.ok(unheld.enrichment.length > 0, "an unheld mount enriches");
    for (const scenario of [mounted, remounted]) {
      assert.equal(scenario.postsWhileHeld, 0, "a held enrichment asks nothing");
      assert.deepEqual(
        scenario.enrichment,
        unheld.enrichment,
        "once the hold lifts the enrichment asks what an unheld mount asks",
      );
    }
    steps.push({
      step: "A held enrichment asks once its hold lifts, mounted or on the next mount",
      unheld,
      liftWhileMounted: mounted,
      liftBetweenMounts: remounted,
    });
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
