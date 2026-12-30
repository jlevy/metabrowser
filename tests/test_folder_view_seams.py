"""Tests for folder-tab SDK seams: topological before placement, distributionColor, and routing."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from metabrowser import server
from metabrowser.file_type_filters import (
    FILE_TYPE_GROUP_DISPLAY_ORDER,
    serialize_distribution_colors,
    serialize_file_type_registry,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_place_folder_views_preserves_contiguous_chains_across_discovery_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plugin sorting alphabetically before `folder` declaring `before = 'treemap'`
    must not split `folder`'s `pulse -> activity -> contributors -> treemap` chain.
    """
    monkeypatch.setattr(
        server,
        "_FOLDER_VIEW_BEFORE",
        {
            "code": "treemap",
            "pulse": "activity",
            "activity": "contributors",
            "contributors": "treemap",
            "table": "treemap",
        },
    )
    views = [
        {"id": "code"},
        {"id": "overview"},
        {"id": "pulse"},
        {"id": "activity"},
        {"id": "contributors"},
        {"id": "treemap"},
        {"id": "table"},
    ]
    server._place_folder_views(views)  # pyright: ignore[reportPrivateUsage]
    ids = [v["id"] for v in views]
    assert ids == ["overview", "code", "pulse", "activity", "contributors", "table", "treemap"]


def test_place_folder_views_ignores_cycles_and_missing_anchors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        server,
        "_FOLDER_VIEW_BEFORE",
        {
            "a": "b",
            "b": "a",
            "c": "missing-anchor",
        },
    )
    views = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    server._place_folder_views(views)  # pyright: ignore[reportPrivateUsage]
    assert sorted(v["id"] for v in views) == ["a", "b", "c"]


def test_browser_distribution_color_and_folder_fragment_routing() -> None:
    payload = {
        "registry": serialize_file_type_registry(),
        "order": list(FILE_TYPE_GROUP_DISPLAY_ORDER),
        "colors": serialize_distribution_colors(),
    }
    script = f"""
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const data = {json.dumps(payload)};
const fakeDocument = {{
  documentElement: {{ getAttribute: () => null, dataset: {{}} }},
  body: null,
  querySelector: () => null,
  querySelectorAll: () => [],
  getElementById: () => null,
  addEventListener: () => {{}},
  removeEventListener: () => {{}},
}};
const sandbox = {{
  window: {{}},
  document: fakeDocument,
  location: {{ pathname: "/view/", search: "", hash: "", origin: "http://127.0.0.1:8411", href: "http://127.0.0.1:8411/view/" }},
  history: {{ pushState: () => {{}}, replaceState: () => {{}} }},
  addEventListener: () => {{}},
  removeEventListener: () => {{}},
  URL,
  URLSearchParams,
  Intl,
  setTimeout,
  clearTimeout,
  console,
}};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
fakeDocument.defaultView = sandbox;
sandbox.METABROWSER_SETTINGS = {{
  FILE_TYPE_REGISTRY: data.registry,
  FILE_TYPE_GROUP_ORDER: data.order,
  DISTRIBUTION_COLORS: data.colors,
}};
vm.createContext(sandbox);

const staticDir = path.join({json.dumps(str(REPO_ROOT))}, "src/metabrowser/static");
for (const filename of [
  "file-type-taxonomy.js",
  "request-error.js",
  "formatters.js",
  "inventory-scope.js",
  "resource-context.js",
  "view-state.js",
  "navigation.js",
  "plugin-sdk.js",
  "plugin-sdk-views.js",
]) {{
  const filepath = path.join(staticDir, filename);
  vm.runInContext(fs.readFileSync(filepath, "utf8"), sandbox, {{ filename }});
}}

const tax = sandbox.metabrowser.fileTypes;
const py = tax.distributionColor("family:python");
const other = tax.distributionColor("");
const hashed1 = tax.distributionColor(".unusualext");
const hashed2 = tax.distributionColor(".unusualext");

const anchors = sandbox.MetabrowserSourceLineAnchors;
const folderViews = [{{ id: "overview" }}, {{ id: "code" }}, {{ id: "treemap" }}];
const rootViews = [
  {{ id: "overview" }},
  {{ id: "code" }},
  {{ id: "pulse" }},
  {{ id: "activity" }},
  {{ id: "contributors" }},
  {{ id: "treemap" }},
];

const out = {{
  pyKey: py?.key ?? null,
  pyLight: typeof py?.light === "string" && py.light.startsWith("oklch("),
  pyDark: typeof py?.dark === "string" && py.dark.startsWith("oklch("),
  otherIsNull: other === null,
  hashedStable: hashed1 !== null && hashed1.light === hashed2.light && hashed1.dark === hashed2.dark,
  rootCode: anchors.preferredView({{ path: "", fragment: "code" }}, rootViews),
  subfolderCode: anchors.preferredView({{ path: "src", fragment: "code" }}, folderViews),
  subfolderCodeQuery: anchors.preferredView({{ path: "src", fragment: "code?ignored=include" }}, folderViews),
  subfolderTreemap: anchors.preferredView({{ path: "src", fragment: "treemap" }}, folderViews),
  subfolderPulseBlocked: anchors.preferredView({{ path: "src", fragment: "pulse" }}, rootViews),
  fileHeadingUnchanged: anchors.preferredView({{ path: "README.md", fragment: "code" }}),
  unknownFragmentIgnored: anchors.preferredView({{ path: "src", fragment: "nonexistent" }}, folderViews),
}};
process.stdout.write(JSON.stringify(out));
"""
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout)
    assert out == {
        "pyKey": "family:python",
        "pyLight": True,
        "pyDark": True,
        "otherIsNull": True,
        "hashedStable": True,
        "rootCode": "code",
        "subfolderCode": "code",
        "subfolderCodeQuery": "code",
        "subfolderTreemap": "treemap",
        "subfolderPulseBlocked": None,
        "fileHeadingUnchanged": None,
        "unknownFragmentIgnored": None,
    }
