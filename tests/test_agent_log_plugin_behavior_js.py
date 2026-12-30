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
