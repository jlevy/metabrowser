"""Browser behavior checks for the built-in agent-log plugin."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIM = Path(__file__).resolve().parent / "dom" / "agent-log-plugin-behavior.js"
PLUGIN_JS = REPO_ROOT / "src/metabrowser/builtin_plugins/agents/agent-log.js"
VIEW_COMPOSITION_JS = REPO_ROOT / "src/metabrowser/static/view-composition.js"


def test_agent_log_escapes_kinds_and_disposes_charts() -> None:
    require_node()

    result = subprocess.run(
        ["node", str(SHIM), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload == {
        "chartDisposeCalls": 1,
        "chartRenderCalls": 3,
        "chartRenderPayloads": [
            {"container": "primary", "id": "newer"},
            {"container": "left", "id": "left"},
            {"container": "right", "id": "right"},
        ],
        "dynamicEndsUnpressed": True,
        "dynamicEventHidden": True,
        "dynamicLabelIsReadable": True,
        "dynamicStartsPressed": True,
        "hasDelegatedClick": True,
        "hasEscapedImage": True,
        "hasInlineKindHandler": False,
        "hasRawImage": False,
        "independentWorkOverlaps": True,
        "mixedUnknownKindHasNoChip": True,
        "singleKindFilterHidden": True,
        "singleKnownKindVisible": True,
        "unknownFilterHidden": True,
        "unknownEventHiddenWhenFiltering": True,
        "unknownEventRestoredWithAllKinds": True,
        "unknownKindLabelHidden": True,
        "unknownSummaryLabelHidden": True,
        "unknownSummaryValueVisible": True,
        "usesSharedMultiSelect": True,
        "usesWrappedChipCluster": True,
    }


def test_agent_log_scopes_filter_and_raw_state_to_each_container() -> None:
    source = PLUGIN_JS.read_text()
    assert "const logViewStates = new WeakMap()" in source
    assert "logViewStates.set(container, state)" in source
    assert "logViewStates.delete(container)" in source
    assert "state.rawCache" in source
    assert "logFilterUnbind" not in source
    assert "_logEventRawCache" not in source


def test_shell_disposes_the_specific_plugin_container() -> None:
    block = VIEW_COMPOSITION_JS.read_text()
    assert "disposers.push(() =>" in block
    assert "renderer.dispose(container)" in block
    assert "record.handle.dispose()" in block
    assert "if (record.disposed)" in block


def test_agents_js_handles_prototype_keys_null_turns_and_empty_pages() -> None:
    require_node()
    script = """
import path from "node:path";
import { pathToFileURL } from "node:url";

const pluginDir = path.resolve(process.argv[1], "src/metabrowser/builtin_plugins/agents");
const load = (name) => import(pathToFileURL(path.join(pluginDir, name)).href);

const state = await load("session-list-state.js");
const rows = await load("session-rows.js");

const emptyOffsetPage = state.pageOf(
  { ...state.initialState(), offset: 50 },
  { total: 50, sessions: [] },
);
if (emptyOffsetPage.first !== 0 || emptyOffsetPage.last !== 0) {
  throw new Error(`unexpected emptyOffsetPage: ${JSON.stringify(emptyOffsetPage)}`);
}

const mb = {
  escapeHtml: (v) =>
    String(v)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;"),
  formatInteger: (n) => String(n),
  formatSize: (n) => `${n} B`,
  formatTimestamp: (s) => `t${s}`,
  ageLabelHtml: () => "now",
  navigation: { href: ({ path: p }) => `/view/${p}` },
};
const html = rows.sessionTableHtml(
  mb,
  [
    {
      agent: "claude",
      session_id: "s1",
      title: "Unsummarized",
      origin: "human",
      project: null,
      models: [],
      started_at: null,
      last_activity: 100,
      duration_seconds: null,
      turns: null,
      size_bytes: 10,
      status: "toString",
      source_paths: [],
    },
  ],
  {
    columns: ["turns", "status"],
    now: 200,
    sorting: { sort: "activity", order: "desc" },
    caption: "Sessions",
    empty: "none",
  },
);
if (!html.includes(">\\-<") && !html.includes(">-<")) {
  throw new Error(`null turns should render as '-', got: ${html}`);
}
if (!html.includes("badge-pending") || html.includes("function toString")) {
  throw new Error(`prototype status key leaked into badge class: ${html}`);
}
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script, str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_agent_log_handles_prototype_kind_and_escapes_summary_part_type() -> None:
    require_node()
    script = """
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = process.argv[1];
const container = {
  innerHTML: "",
  addEventListener: () => {},
  removeEventListener: () => {},
  querySelector: () => null,
  querySelectorAll: () => [],
};
const document = {
  addEventListener: () => {},
  removeEventListener: () => {},
  createElement: () => ({ appendChild: () => {} }),
  documentElement: {},
  querySelector: () => null,
  querySelectorAll: () => [],
};
container.ownerDocument = document;
const sandbox = {
  console,
  document,
  fetch: async () => ({ ok: true, json: async () => ({}) }),
  HTMLCanvasElement: function HTMLCanvasElement() {},
  Map,
  Promise,
  Set,
  URL,
  setTimeout,
  clearTimeout,
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
for (const rel of [
  "src/metabrowser/static/request-error.js",
  "src/metabrowser/static/formatters.js",
  "src/metabrowser/static/inventory-scope.js",
  "src/metabrowser/static/resource-context.js",
  "src/metabrowser/static/view-state.js",
  "src/metabrowser/static/navigation.js",
  "src/metabrowser/static/plugin-sdk.js",
  "src/metabrowser/static/filter-controls.js",
  "src/metabrowser/static/menus.js",
  "src/metabrowser/static/icons.js",
]) {
  const filename = path.join(repoRoot, rel);
  vm.runInContext(fs.readFileSync(filename, "utf8"), sandbox, { filename });
}
globalThis.window = sandbox;
require(path.join(repoRoot, "src/metabrowser/builtin_plugins/agents/index.js"));
require(path.join(repoRoot, "src/metabrowser/builtin_plugins/agents/agent-log.js"));

const logView = sandbox.metabrowser.getRegisteredView("agent-log", "log");
logView.render(container, {
  raw: {
    events: [
      {
        kind: "toString",
        summary: "proto kind",
        summary_parts: [{ type: 'x"><img src=x onerror=1>', text: "hello" }],
        raw: {},
      },
      { kind: "constructor", summary: "ctor kind", raw: {} },
    ],
    summary: {},
  },
});
if (container.innerHTML.includes("function toString") || container.innerHTML.includes("NaN")) {
  throw new Error(`prototype pollution in agent-log render: ${container.innerHTML}`);
}
if (!container.innerHTML.includes("kind-unknown")) {
  throw new Error(`prototype kind should fall back to kind-unknown: ${container.innerHTML}`);
}
if (container.innerHTML.includes("<img")) {
  throw new Error(`summary_parts.type was not escaped: ${container.innerHTML}`);
}
"""
    result = subprocess.run(
        ["node", "-e", script, str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_session_and_list_views_handle_dispose_during_styles_incomplete_filter_and_empty_reset() -> (
    None
):
    require_node()
    script = """
import path from "node:path";
import { pathToFileURL } from "node:url";

const pluginDir = path.resolve(process.argv[1], "src/metabrowser/builtin_plugins/agents");
const load = (name) => import(pathToFileURL(path.join(pluginDir, name)).href);

function makeNode(tag = "div") {
  const listeners = new Map();
  const attrs = new Map();
  const node = {
    tagName: tag.toUpperCase(),
    className: "",
    hidden: false,
    textContent: "",
    children: [],
    parentNode: null,
    _html: "",
    get innerHTML() {
      return this._html;
    },
    set innerHTML(v) {
      this._html = String(v);
    },
    get childElementCount() {
      return this.children.length;
    },
    append(...items) {
      for (const item of items) {
        if (item && typeof item === "object") {
          item.parentNode = this;
          this.children.push(item);
        }
      }
    },
    before(item) {
      if (this.parentNode) this.parentNode.append(item);
    },
    remove() {
      if (this.parentNode) {
        this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
        this.parentNode = null;
      }
    },
    replaceChildren(...items) {
      for (const c of this.children) c.parentNode = null;
      this.children = [];
      this._html = "";
      this.append(...items);
    },
    insertAdjacentHTML(_pos, html) {
      this._html += String(html);
    },
    setAttribute(k, v) {
      attrs.set(k, String(v));
    },
    getAttribute(k) {
      return attrs.get(k) ?? null;
    },
    removeAttribute(k) {
      attrs.delete(k);
    },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatch(type, event = {}) {
      for (const fn of [...(listeners.get(type) ?? [])]) fn(event);
    },
    contains(other) {
      return other === this || this.children.some((c) => c.contains?.(other));
    },
    querySelector(sel) {
      const cls = sel.startsWith(".") ? sel.slice(1) : null;
      if (cls) {
        if (!this._slots) this._slots = new Map();
        if (!this._slots.has(cls)) {
          const child = makeNode("div");
          child.className = cls;
          this.append(child);
          this._slots.set(cls, child);
        }
        return this._slots.get(cls);
      }
      return null;
    },
  };
  return node;
}

const styleLoads = [];
let holdStyleLoads = true;
const head = {
  append(link) {
    if (holdStyleLoads) {
      styleLoads.push(() => link.dispatch("load"));
    } else {
      queueMicrotask(() => link.dispatch("load"));
    }
  },
};
globalThis.document = {
  head,
  visibilityState: "visible",
  createElement: (tag) => makeNode(tag),
  addEventListener: () => {},
  removeEventListener: () => {},
};
globalThis.window = globalThis;

const sessionMod = await load("session.js");
const listMod = await load("session-list.js");

let sessionFetches = 0;
let filterBinds = 0;
function baseMb(fetchPluginData, filterCapture) {
  return {
    escapeHtml: (v) => String(v),
    formatInteger: (v) => String(v),
    formatSize: (v) => `${v} B`,
    formatTimestamp: (v) => String(v),
    ageLabelHtml: (v) => String(v ?? "-"),
    createLoadingProgress: () => makeNode("span"),
    renderIndexProgress: () => {},
    mountInfiniteScrollSentinel: () => ({ sync() {}, dispose() {} }),
    viewState: {
      isActive: () => true,
      subscribeActive: () => () => {},
    },
    navigation: {
      href: ({ path }) => `/view/${path}`,
      open: async () => {},
    },
    filterControls: {
      keepFocus: () => () => {},
      groupHtml: () => "<div></div>",
      menuGroupHtml: () => "<div></div>",
      bind: (_el, handlers) => {
        filterBinds += 1;
        filterCapture?.(handlers);
        return () => {};
      },
    },
    fetchPluginData,
  };
}

// 1. Dispose during stylesheet load must not paint or fetch in session.js or session-list.js.
const c1 = makeNode("div");
const h1 = sessionMod.mountSession(
  c1,
  { path: ".claude/a.jsonl", kind: "agent-log" },
  baseMb(async () => {
    sessionFetches += 1;
    return {};
  }),
  false,
);
const c2 = makeNode("div");
const h2 = listMod.mountSessionList(
  c2,
  { path: "" },
  baseMb(async () => {
    sessionFetches += 1;
    return {};
  }),
);
h1.dispose();
h2.dispose();
holdStyleLoads = false;
for (const fire of styleLoads) fire();
await h1.ready;
await h2.ready;
if (sessionFetches !== 0 || filterBinds !== 0) {
  throw new Error(`disposed view still ran: fetches=${sessionFetches} binds=${filterBinds}`);
}

// 2. In session.js, onMenuPick restarting catalogWait when records answers catalog_incomplete.
let capturedHandlers = null;
let recordCalls = 0;
let timerCount = 0;
const realSetTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms) => {
  timerCount += 1;
  return realSetTimeout(fn, ms);
};
const c3 = makeNode("div");
const h3 = sessionMod.mountSession(
  c3,
  { path: ".claude/a.jsonl", kind: "agent-log" },
  baseMb(
    async (_plugin, route) => {
      if (route === "records") {
        recordCalls += 1;
        if (recordCalls === 1) {
          return { events: [], next_cursor: null, truncated: false };
        }
        const err = new Error("incomplete");
        err.payload = { code: "catalog_incomplete", error: "still scanning", progress: { total: 0 } };
        throw err;
      }
      return {};
    },
    (handlers) => {
      capturedHandlers = handlers;
    },
  ),
  false,
);
await h3.ready;
const timersBeforePick = timerCount;
capturedHandlers.onMenuPick("kind", "error");
await new Promise((r) => realSetTimeout(r, 20));
h3.dispose();
globalThis.setTimeout = realSetTimeout;
if (timerCount <= timersBeforePick) {
  throw new Error("session.js onMenuPick did not restart catalogWait on catalog_incomplete");
}

// 3. In session-list.js, empty page with total === 0 resets offset so Previous is disabled.
let listCall = 0;
const c4 = makeNode("div");
const h4 = listMod.mountSessionList(
  c4,
  { path: "" },
  baseMb(async () => {
    listCall += 1;
    if (listCall === 1) {
      return {
        now: 1000,
        total: 120,
        available: 120,
        totals: { size_bytes: 100, running: 0 },
        facets: { agent: {}, origin: {}, status: {}, project: [], model: [] },
        progress: { state: "idle", total: 120, summarized: 120, failed: 0, complete: true },
        sessions: [{ agent: "claude", session_id: "s1", title: "t", status: "finished", size_bytes: 10, last_activity: 100, models: [], source_paths: [] }],
      };
    }
    return {
      now: 1000,
      total: 0,
      available: 0,
      totals: { size_bytes: 0, running: 0 },
      facets: { agent: {}, origin: {}, status: {}, project: [], model: [] },
      progress: { state: "idle", total: 0, summarized: 0, failed: 0, complete: true },
      sessions: [],
    };
  }),
);
await h4.ready;
// Click Next to reach offset=50 (page 2), which returns total=0.
c4.dispatch("click", {
  button: 0,
  target: {
    closest: (sel) =>
      sel === "[data-agents-page]" ? { getAttribute: () => "next" } : null,
  },
});
await new Promise((r) => realSetTimeout(r, 20));
const pagerHtml = c4.children[0]._slots.get("agents-pager").innerHTML;
h4.dispose();
if (!pagerHtml.includes('data-agents-page="previous" disabled')) {
  throw new Error(`Previous button should be disabled when total=0: ${pagerHtml}`);
}

// 4. Dynamic agentOptions facet filtering in session-list.js: shows only present agents
//    (plus an active selected agent even at count 0) and falls back cleanly on empty facets.
const capturedAgentGroups = [];
let listStep = 0;
let listHandlers = null;
const c5 = makeNode("div");
const mb5 = baseMb(
  async () => {
    listStep += 1;
    if (listStep === 1) {
      return {
        now: 1000,
        total: 3,
        available: 3,
        totals: { size_bytes: 300, running: 0 },
        facets: {
          agent: { antigravity: 2, gemini: 1 },
          origin: { human: 3 },
          status: { finished: 3 },
          project: [],
          model: [],
        },
        progress: { state: "idle", total: 3, summarized: 3, failed: 0, complete: true },
        sessions: [],
      };
    }
    return {
      now: 1000,
      total: 0,
      available: 0,
      totals: { size_bytes: 0, running: 0 },
      facets: { agent: {}, origin: {}, status: {}, project: [], model: [] },
      progress: { state: "idle", total: 0, summarized: 0, failed: 0, complete: true },
      sessions: [],
    };
  },
  (handlers) => {
    listHandlers = handlers;
  },
);
mb5.filterControls.groupHtml = (opts) => {
  if (opts.key === "agent") {
    capturedAgentGroups.push(opts.options.map((o) => o.value));
  }
  return "<div></div>";
};
const h5 = listMod.mountSessionList(c5, { path: "" }, mb5);
await h5.ready;
const afterFirstLoad = capturedAgentGroups[capturedAgentGroups.length - 1];
if (afterFirstLoad.join(",") !== "all,antigravity,gemini") {
  throw new Error(`unexpected facet agent chips: ${afterFirstLoad.join(",")}`);
}
listHandlers.onChange("agent", "antigravity");
await new Promise((r) => realSetTimeout(r, 20));
const afterZeroMatch = capturedAgentGroups[capturedAgentGroups.length - 1];
if (afterZeroMatch.join(",") !== "all,antigravity") {
  throw new Error(`selected agent must remain visible at count 0: ${afterZeroMatch.join(",")}`);
}
h5.dispose();

// 5. support.js titleOf() compacts opaque UUIDs while preserving titles and short IDs,
//    and session.js renders Children inside a closed-by-default <details> disclosure.
const supportMod = await load("support.js");
if (supportMod.titleOf({ title: "Real title", session_id: "073a3fbc-49c1-4bc4-8d77-8f29cca56e1c" }) !== "Real title") {
  throw new Error("titleOf should prefer explicit title");
}
if (supportMod.titleOf({ title: null, session_id: "073a3fbc-49c1-4bc4-8d77-8f29cca56e1c" }) !== "073a3fbc") {
  throw new Error("titleOf should shorten untitled UUIDs to 8 chars");
}
if (supportMod.titleOf({ title: null, session_id: "short-id" }) !== "short-id") {
  throw new Error("titleOf should keep non-UUID short ids intact");
}
const c6 = makeNode("div");
const mb6 = baseMb(async (_plugin, route) => {
  if (route === "session") {
    return {
      now: 1000,
      session: {
        agent: "antigravity",
        session_id: "11111111-1111-4111-8111-111111111111",
        title: "Parent",
        status: "finished",
        origin: "human",
        project: null,
        git_branch: null,
        models: ["gemini-3-pro"],
        started_at: 900,
        ended_at: 950,
        last_activity: 950,
        duration_seconds: 50,
        turns: 2,
        records: 10,
        replayed_records: 0,
        size_bytes: 1024,
        source_paths: ["brain/parent/transcript_full.jsonl"],
      },
      parent: null,
      children: [
        {
          agent: "antigravity",
          session_id: "073a3fbc-49c1-4bc4-8d77-8f29cca56e1c",
          title: null,
          status: "finished",
          duration_seconds: 30,
          size_bytes: 512,
          source_paths: ["brain/child/transcript_full.jsonl"],
        },
      ],
      children_total: 12,
    };
  }
  return { events: [], next_cursor: null, truncated: false };
});
mb6.ageLabelHtml = () => "1m ago";
mb6.countPartsNodes = (parts) =>
  parts.map((p) => p.separator ?? String(p.value ?? p.text ?? ""));
const h6 = sessionMod.mountSession(c6, { path: "brain/parent/transcript_full.jsonl" }, mb6, true);
await h6.ready;
const headerHtmlStr = c6.children[0]._slots.get("agents-session-header").innerHTML;
h6.dispose();
if (!headerHtmlStr.includes('<details class="agents-relatives agents-children-disclosure">')) {
  throw new Error(`Children should render in a closed-by-default <details>: ${headerHtmlStr}`);
}
if (headerHtmlStr.includes("<details open")) {
  throw new Error(`Children disclosure must start collapsed: ${headerHtmlStr}`);
}
if (!headerHtmlStr.includes(">12</span>") || !headerHtmlStr.includes(">073a3fbc</a>")) {
  throw new Error(`Children disclosure should show count tally and compact fallback id: ${headerHtmlStr}`);
}
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script, str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
