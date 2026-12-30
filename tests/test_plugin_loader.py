"""Tests for metabrowser.plugin_loader — manifest, discovery, classifier, routes.

Covers the plugin contract end-to-end:

* manifest.toml validation (required fields, predicate emptiness, view
  uniqueness, default-per-kind, sidekick syntax);
* discovery from filesystem (built-in plugins + local plugin dirs);
* classifier compilation from declarative match rules;
* /plugin-static path-traversal guard + ETag round-trip.

The Python entry-point discovery path is covered by integration tests in
downstream plugins; installing a fixture distribution during collection is
more trouble than it is worth here.
"""

from __future__ import annotations

import importlib.metadata
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest
from pydantic import ValidationError

from metabrowser.file_kinds import FileContext
from metabrowser.paths_safe import _set_root_dir
from metabrowser.plugin_loader.classify import (
    _JSON_CLASSIFICATION_MAX_BYTES,
    CompiledKindRule,
    build_classifier,
    classify_identity,
    collect_folder_markers,
    frontmatter_from_bytes,
    json_mapping_from_bytes,
    parse_frontmatter_bytes,
    yaml_mapping_from_bytes,
)
from metabrowser.plugin_loader.discovery import (
    LoadedPlugin,
    _discover_entry_point_plugins,
    _try_load_plugin,
    discover_plugins,
)
from metabrowser.plugin_loader.manifest import (
    PLUGIN_SDK_VERSION,
    DataHookSpec,
    KindMatch,
    KindRule,
    PluginInfo,
    PluginManifest,
    ViewSpec,
    load_manifest,
)

# ── Fixtures ────────────────────────────────────────────────


@pytest.fixture
def make_plugin_dir(tmp_path: Path):
    """Build a plugin directory with the given manifest text."""

    def _build(name: str, manifest_text: str, *, with_index: bool = True) -> Path:
        plugin_dir = tmp_path / name
        plugin_dir.mkdir()
        (plugin_dir / "manifest.toml").write_text(manifest_text)
        if with_index:
            (plugin_dir / "index.js").write_text("// stub\n")
        return plugin_dir

    return _build


# ── Manifest validation ─────────────────────────────────────


def test_deferred_plugin_asset_lifecycle_is_sdk_0_5() -> None:
    """Selected-kind loading is a released lifecycle break, not an additive 0.4 change."""
    assert PLUGIN_SDK_VERSION == "0.10"


def test_manifest_minimum_fields(make_plugin_dir) -> None:
    plugin_dir = make_plugin_dir(
        "p1",
        """
[plugin]
name = "p1"
sdk_version = "0.10"

[[kind]]
id = "myk"
match = { ext = ".myk" }

[[view]]
kind = "myk"
id = "main"
label = "Main"
default = true
""",
    )
    manifest = load_manifest(plugin_dir / "manifest.toml")
    assert manifest.plugin.name == "p1"
    assert manifest.kind[0].id == "myk"
    assert manifest.view[0].id == "main"


def test_manifest_without_sdk_version_targets_the_original_sdk(make_plugin_dir) -> None:
    """Omission resolves to the original SDK, so it ages out with every bump.

    A 0.4.0-era manifest that omits the field targets ``0.1`` and nothing later.
    Once the host moves past ``0.1`` that resolved value fails the ordinary
    mismatch gate, which is the point: omission must not silently follow the
    host forward onto a contract the plugin was never written against.
    """

    plugin_dir = make_plugin_dir(
        "sdk-default",
        """
[plugin]
name = "sdk-default"

[[kind]]
id = "myk"
match = { ext = ".myk" }
""",
    )
    with pytest.raises(ValueError, match=r"targets browser SDK '0\.1'"):
        load_manifest(plugin_dir / "manifest.toml")


def test_manifest_rejects_a_foreign_sdk_version(make_plugin_dir) -> None:
    """An SDK break is refused at load time rather than absorbed by a shim."""

    plugin_dir = make_plugin_dir(
        "sdk-stale",
        """
[plugin]
name = "sdk-stale"
sdk_version = "0.0"

[[kind]]
id = "myk"
match = { ext = ".myk" }
""",
    )
    with pytest.raises(ValueError, match="targets browser SDK"):
        load_manifest(plugin_dir / "manifest.toml")


def test_manifest_rejects_the_eager_asset_lifecycle_sdk(make_plugin_dir) -> None:
    plugin_dir = make_plugin_dir(
        "sdk-eager-assets",
        """
[plugin]
name = "sdk-eager-assets"
sdk_version = "0.4"

[[kind]]
id = "myk"
match = { ext = ".myk" }
""",
    )
    with pytest.raises(ValueError, match=r"targets browser SDK '0\.4'.*provides '0\.10'"):
        load_manifest(plugin_dir / "manifest.toml")


def test_manifest_rejects_empty_match(make_plugin_dir) -> None:
    plugin_dir = make_plugin_dir(
        "p2",
        """
[plugin]
name = "p2"
sdk_version = "0.10"

[[kind]]
id = "myk"
match = {}
""",
    )
    with pytest.raises(ValueError, match="empty match predicate"):
        load_manifest(plugin_dir / "manifest.toml")


def test_manifest_rejects_duplicate_view_ids(make_plugin_dir) -> None:
    plugin_dir = make_plugin_dir(
        "p3",
        """
[plugin]
name = "p3"
sdk_version = "0.10"

[[kind]]
id = "myk"
match = { ext = ".x" }

[[view]]
kind = "myk"
id = "main"
label = "M"
[[view]]
kind = "myk"
id = "main"
label = "M2"
""",
    )
    with pytest.raises(ValueError, match="appears 2 times"):
        load_manifest(plugin_dir / "manifest.toml")


def test_manifest_rejects_multiple_defaults(make_plugin_dir) -> None:
    plugin_dir = make_plugin_dir(
        "p4",
        """
[plugin]
name = "p4"
sdk_version = "0.10"

[[kind]]
id = "myk"
match = { ext = ".x" }

[[view]]
kind = "myk"
id = "a"
label = "A"
default = true
[[view]]
kind = "myk"
id = "b"
label = "B"
default = true
""",
    )
    with pytest.raises(ValueError, match="multiple default views"):
        load_manifest(plugin_dir / "manifest.toml")


def test_manifest_rejects_bad_sidekick(make_plugin_dir) -> None:
    plugin_dir = make_plugin_dir(
        "p5",
        """
[plugin]
name = "p5"
sdk_version = "0.10"

[[kind]]
id = "myk"
match = { ext = ".x" }

[[data_hook]]
route = "viz-model"
sidekick = "this_is_not_a_module_callable"
""",
    )
    with pytest.raises(ValueError, match="malformed sidekick"):
        load_manifest(plugin_dir / "manifest.toml")


def test_manifest_rejects_invalid_plugin_name() -> None:
    # Plugin name pattern is enforced by Pydantic at construction time.
    with pytest.raises(ValidationError):
        PluginManifest(
            plugin=PluginInfo(name="Bad-Name", sdk_version=PLUGIN_SDK_VERSION),
            kind=[KindRule(id="x", match=KindMatch(ext=".x"))],
        )


def test_manifest_rejects_slashed_route() -> None:
    manifest = PluginManifest(
        plugin=PluginInfo(name="p", sdk_version=PLUGIN_SDK_VERSION),
        kind=[KindRule(id="x", match=KindMatch(ext=".x"))],
        data_hook=[DataHookSpec(route="not/ok", sidekick="m:fn")],
    )
    problems = manifest.validate_consistency()
    assert any("'/'" in p for p in problems)


def test_manifest_rejects_duplicate_data_hook_routes() -> None:
    manifest = PluginManifest(
        plugin=PluginInfo(name="p", sdk_version=PLUGIN_SDK_VERSION),
        kind=[KindRule(id="x", match=KindMatch(ext=".x"))],
        data_hook=[
            DataHookSpec(route="same", sidekick="m:first"),
            DataHookSpec(route="same", sidekick="m:second"),
        ],
    )
    problems = manifest.validate_consistency()
    assert any("data_hook route 'same' appears 2 times" in p for p in problems)


# ── Discovery ───────────────────────────────────────────────


def test_discovery_skips_dirs_without_manifest(tmp_path: Path) -> None:
    # Empty subdir under an extra_dir root should be silently ignored.
    extra = tmp_path / "plugins"
    extra.mkdir(parents=True)
    (extra / "scaffold").mkdir()  # no manifest.toml
    result = discover_plugins(extra_dirs=[extra])
    assert all("scaffold" not in (e or "") for e in result.errors)


def test_discovery_reports_manifest_missing_index_js(make_plugin_dir, tmp_path: Path) -> None:
    plugin_dir = make_plugin_dir(
        "broken",
        """
[plugin]
name = "broken"
sdk_version = "0.10"

[[kind]]
id = "x"
match = { ext = ".x" }
""",
        with_index=False,
    )
    result = _try_load_plugin(plugin_dir, source="local:test")
    assert isinstance(result, str)
    assert "index.js" in result


def test_discovery_finds_extra_dir_plugin(make_plugin_dir, tmp_path: Path) -> None:
    """A directory passed via extra_dirs (CLI / env var) is scanned for plugins.
    Auto-discovery from <served-root>/.metabrowser/plugins/ or ~/.cache/metabrowser/
    is intentionally not a source — the cut requires explicit operator opt-in.
    """
    extra = tmp_path / "plugins"
    extra.mkdir(parents=True)
    plugin_dir = extra / "myplug"
    plugin_dir.mkdir()
    (plugin_dir / "manifest.toml").write_text(
        """
[plugin]
name = "myplug"
sdk_version = "0.10"

[[kind]]
id = "myk"
match = { ext = ".myk" }
"""
    )
    (plugin_dir / "index.js").write_text("// ok\n")
    result = discover_plugins(extra_dirs=[extra])
    names = [p.name for p in result.plugins]
    assert "myplug" in names


def test_entry_point_calls_documented_plugin_dir_factory(
    make_plugin_dir, monkeypatch: pytest.MonkeyPatch
) -> None:
    plugin_dir = make_plugin_dir(
        "entrypoint-plugin",
        """
[plugin]
name = "entrypoint-plugin"
sdk_version = "0.10"

[[kind]]
id = "entrypoint-kind"
match = { ext = ".entrypoint" }
""",
    )
    module_name = "metabrowser_test_entrypoint_plugin"
    module = ModuleType(module_name)
    cast(Any, module).plugin_dir = lambda: plugin_dir
    monkeypatch.setitem(sys.modules, module_name, module)
    entry_point = importlib.metadata.EntryPoint(
        name="entrypoint-plugin",
        value=f"{module_name}:plugin_dir",
        group="metabrowser.plugins",
    )
    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda **_kwargs: [entry_point],
    )

    discovered = _discover_entry_point_plugins()

    assert len(discovered) == 1
    assert isinstance(discovered[0], LoadedPlugin)
    assert discovered[0].static_root == plugin_dir.resolve()
    assert discovered[0].source == "entry-point:entrypoint-plugin"


def _entry_point_plugin(
    make_plugin_dir, monkeypatch: pytest.MonkeyPatch, register: str
) -> list[LoadedPlugin | str]:
    plugin_dir = make_plugin_dir(
        "register-plugin",
        f"""
[plugin]
name = "register-plugin"
sdk_version = "0.10"
register = "{register}"

[[kind]]
id = "register-kind"
match = {{ ext = ".registerkind" }}
""",
    )
    module_name = "metabrowser_test_register_entrypoint"
    module = ModuleType(module_name)
    cast(Any, module).plugin_dir = lambda: plugin_dir
    monkeypatch.setitem(sys.modules, module_name, module)
    entry_point = importlib.metadata.EntryPoint(
        name="register-plugin", value=f"{module_name}:plugin_dir", group="metabrowser.plugins"
    )
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda **_kwargs: [entry_point])
    return _discover_entry_point_plugins()


def test_register_module_is_imported_once_at_discovery(
    make_plugin_dir, monkeypatch: pytest.MonkeyPatch
) -> None:
    register = "metabrowser_test_register_module"
    module = ModuleType(register)
    cast(Any, module).imports = 0
    monkeypatch.setitem(sys.modules, register, module)
    imported: list[str] = []
    real_import = importlib.import_module

    def counting_import(name: str, package: str | None = None) -> ModuleType:
        if name == register:
            imported.append(name)
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", counting_import)

    discovered = _entry_point_plugin(make_plugin_dir, monkeypatch, register)

    assert [p.name for p in discovered if isinstance(p, LoadedPlugin)] == ["register-plugin"]
    assert imported == [register]


def test_register_module_import_failure_is_a_load_error(
    make_plugin_dir, monkeypatch: pytest.MonkeyPatch
) -> None:
    discovered = _entry_point_plugin(
        make_plugin_dir, monkeypatch, "metabrowser_test_register_module_missing"
    )

    assert len(discovered) == 1
    assert isinstance(discovered[0], str)
    assert "metabrowser_test_register_module_missing" in discovered[0]
    assert "failed to import" in discovered[0]


def test_register_module_is_ignored_for_an_operator_directory_plugin(
    make_plugin_dir, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    extra = tmp_path / "extra"
    extra.mkdir()
    plugin_dir = extra / "localplug"
    plugin_dir.mkdir()
    (plugin_dir / "manifest.toml").write_text(
        """
[plugin]
name = "localplug"
sdk_version = "0.10"
register = "metabrowser_test_register_never_imported"

[[kind]]
id = "local-kind"
match = { ext = ".localkind" }
"""
    )
    (plugin_dir / "index.js").write_text("// ok\n")

    with caplog.at_level("WARNING"):
        result = discover_plugins(extra_dirs=[extra])

    assert "localplug" in [p.name for p in result.plugins]
    assert not [e for e in result.errors if "localplug" in e]
    assert "JavaScript-only" in caplog.text


def test_manifest_rejects_a_register_value_that_is_not_a_module_name(make_plugin_dir) -> None:
    plugin_dir = make_plugin_dir(
        "badregister",
        """
[plugin]
name = "badregister"
sdk_version = "0.10"
register = "not a module"

[[kind]]
id = "k"
match = { ext = ".k" }
""",
    )
    with pytest.raises(ValidationError):
        load_manifest(plugin_dir / "manifest.toml")


def test_entry_point_reports_directory_without_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plugin_dir = tmp_path / "incomplete-entrypoint-plugin"
    plugin_dir.mkdir()
    module_name = "metabrowser_test_incomplete_entrypoint_plugin"
    module = ModuleType(module_name)
    cast(Any, module).plugin_dir = lambda: plugin_dir
    monkeypatch.setitem(sys.modules, module_name, module)
    entry_point = importlib.metadata.EntryPoint(
        name="incomplete-entrypoint-plugin",
        value=f"{module_name}:plugin_dir",
        group="metabrowser.plugins",
    )
    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda **_kwargs: [entry_point],
    )

    discovered = _discover_entry_point_plugins()

    assert discovered == [
        f"entry-point incomplete-entrypoint-plugin: {plugin_dir}/manifest.toml missing"
    ]


# ── Classifier ─────────────────────────────────────────────


def _ctx(path: Path, ext: str = "", adapter: str | None = None) -> FileContext:
    return FileContext(path, ext or path.suffix, adapter)


def test_classifier_priority_wins(tmp_path: Path) -> None:
    f = tmp_path / "x.md"
    f.write_text("---\nreport:\n  name: p\n---\nbody\n")
    rules = [
        CompiledKindRule(
            rule=KindRule(
                id="markdown",
                match=KindMatch(ext=".md"),
                priority=0,
            ),
            plugin_name="builtin",
            discovery_index=0,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="report",
                match=KindMatch(ext=".md", frontmatter_has_key="report"),
                priority=100,
            ),
            plugin_name="reports",
            discovery_index=1,
        ),
    ]
    classifier = build_classifier(rules)
    assert classifier(_ctx(f)) == "report"


def test_classify_identity_matches_ext_adapter_and_content_predicates() -> None:
    rules = [
        CompiledKindRule(
            rule=KindRule(
                id="agent-log",
                match=KindMatch(ext=".jsonl", adapter="claude"),
                priority=100,
            ),
            plugin_name="agent-log",
            discovery_index=0,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="analysis-report",
                match=KindMatch(ext=".json", json_has_key="schema"),
                priority=100,
            ),
            plugin_name="reports",
            discovery_index=1,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="derived",
                match=KindMatch(ext=".md", path_glob="**/derived/**/*.md"),
                priority=50,
            ),
            plugin_name="derived",
            discovery_index=2,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="structured",
                match=KindMatch(exts=[".json", ".yaml", ".yml"]),
                priority=0,
            ),
            plugin_name="structured",
            discovery_index=3,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="diff",
                match=KindMatch(exts=[".patch", ".diff"]),
                priority=0,
            ),
            plugin_name="diff",
            discovery_index=4,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="report",
                match=KindMatch(ext=".md", frontmatter_has_key="report"),
                priority=100,
            ),
            plugin_name="reports-md",
            discovery_index=6,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="spec",
                match=KindMatch(ext=".yaml", yaml_has_key="kind"),
                priority=100,
            ),
            plugin_name="specs",
            discovery_index=7,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="marker",
                match=KindMatch(folder_marker="pyproject.toml"),
                priority=0,
            ),
            plugin_name="folder",
            discovery_index=5,
        ),
    ]
    assert classify_identity(rules, ext=".json", basename="config.json") == "structured"
    assert classify_identity(rules, ext=".patch", basename="change.patch") == "diff"
    assert classify_identity(rules, ext=".jsonl", basename="events.jsonl") is None
    assert (
        classify_identity(rules, ext=".jsonl", basename="events.jsonl", adapter="claude")
        == "agent-log"
    )
    assert (
        classify_identity(
            rules,
            ext=".json",
            basename="resources.json",
            json_top_level={"schema": "example.resources/v1"},
        )
        == "analysis-report"
    )
    assert (
        classify_identity(rules, ext=".json", basename="resources.json", json_top_level={"x": 1})
        == "structured"
    )
    assert (
        classify_identity(
            rules,
            ext=".md",
            basename="note.md",
            frontmatter={"report": True},
        )
        == "report"
    )
    assert classify_identity(rules, ext=".md", basename="note.md") is None
    assert (
        classify_identity(rules, ext=".yaml", basename="spec.yaml", yaml_top_level={"kind": "x"})
        == "spec"
    )
    assert classify_identity(rules, ext="", basename="pyproject.toml") == "marker"


def test_blob_content_mappings_from_bytes() -> None:
    assert json_mapping_from_bytes(b'{"name": "pin"}') == {"name": "pin"}
    assert json_mapping_from_bytes(b'["not", "an", "object"]') is None
    assert (
        json_mapping_from_bytes(b'{"x":"' + (b"y" * _JSON_CLASSIFICATION_MAX_BYTES) + b'"}') is None
    )
    assert yaml_mapping_from_bytes(b"kind: spec\ncount: 1\n") == {"kind": "spec", "count": 1}
    assert yaml_mapping_from_bytes(b"- not a mapping\n") is None
    assert frontmatter_from_bytes(b"---\nreport: true\n---\nbody\n") == {"report": True}
    assert frontmatter_from_bytes(b"# no frontmatter\n") is None
    assert parse_frontmatter_bytes(b"---\ntitle: Pin\n---\nbody\n") == ({"title": "Pin"}, None)
    mapping, error = parse_frontmatter_bytes(
        b"---\n: : : not valid yaml\nbad indent\n---\n\nbody\n"
    )
    assert mapping is None
    assert error
    assert parse_frontmatter_bytes(b"# no frontmatter\n") == (None, None)


def test_classifier_returns_none_when_nothing_matches(tmp_path: Path) -> None:
    f = tmp_path / "x.png"
    f.write_bytes(b"\x89PNG")
    rules = [
        CompiledKindRule(
            rule=KindRule(id="markdown", match=KindMatch(ext=".md")),
            plugin_name="builtin",
            discovery_index=0,
        ),
    ]
    assert build_classifier(rules)(_ctx(f)) is None


def test_classifier_json_value_prefix(tmp_path: Path) -> None:
    f = tmp_path / "resources.json"
    f.write_text('{"schema": "example.resources/v1", "x": 1}')
    rule = CompiledKindRule(
        rule=KindRule(
            id="analysis-report",
            match=KindMatch(
                ext=".json",
                basename="resources.json",
                json_has_key="schema",
                json_value_prefix="example.resources/",
            ),
            priority=100,
        ),
        plugin_name="reports",
        discovery_index=0,
    )
    assert build_classifier([rule])(_ctx(f)) == "analysis-report"


def test_classifier_json_value_prefix_rejects_mismatch(tmp_path: Path) -> None:
    f = tmp_path / "resources.json"
    f.write_text('{"schema": "something_else", "x": 1}')
    rule = CompiledKindRule(
        rule=KindRule(
            id="analysis-report",
            match=KindMatch(
                ext=".json",
                basename="resources.json",
                json_has_key="schema",
                json_value_prefix="example.resources/",
            ),
        ),
        plugin_name="reports",
        discovery_index=0,
    )
    assert build_classifier([rule])(_ctx(f)) is None


def test_classifier_rejects_json_above_content_classification_cap(tmp_path: Path) -> None:
    f = tmp_path / "resources.json"
    f.write_text(
        '{"schema":"example.resources/v1","padding":"' + "x" * _JSON_CLASSIFICATION_MAX_BYTES + '"}'
    )
    rule = CompiledKindRule(
        rule=KindRule(
            id="analysis-report",
            match=KindMatch(
                ext=".json",
                json_has_key="schema",
                json_value_prefix="example.resources/",
            ),
        ),
        plugin_name="reports",
        discovery_index=0,
    )

    assert build_classifier([rule])(_ctx(f)) is None


def test_classifier_caches_bounded_json_parse_on_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    f = tmp_path / "resources.json"
    f.write_text('{"schema":"example.resources/v1"}')
    context = _ctx(f)
    calls = 0

    from metabrowser.plugin_loader import classify as classify_module

    original = classify_module._json_top_level

    def counting_parser(path: Path):
        nonlocal calls
        calls += 1
        return original(path)

    monkeypatch.setattr(classify_module, "_json_top_level", counting_parser)

    assert context.json_top_level == {"schema": "example.resources/v1"}
    assert context.json_top_level == {"schema": "example.resources/v1"}
    assert calls == 1


def test_classifier_exts_list_match(tmp_path: Path) -> None:
    """A single [[kind]] block with match.exts = [...] matches any listed extension."""
    rule = CompiledKindRule(
        rule=KindRule(
            id="structured",
            match=KindMatch(exts=[".json", ".yaml", ".yml"]),
        ),
        plugin_name="structured",
        discovery_index=0,
    )
    classifier = build_classifier([rule])
    fj = tmp_path / "x.json"
    fj.write_text("{}")
    fy = tmp_path / "y.yaml"
    fy.write_text("a: 1")
    fyml = tmp_path / "z.yml"
    fyml.write_text("a: 1")
    fother = tmp_path / "n.txt"
    fother.write_text("nope")
    assert classifier(_ctx(fj)) == "structured"
    assert classifier(_ctx(fy)) == "structured"
    assert classifier(_ctx(fyml)) == "structured"
    assert classifier(_ctx(fother)) is None


def test_manifest_rejects_ext_and_exts_both_set() -> None:
    """Setting match.ext and match.exts on the same rule is a manifest error."""
    manifest = PluginManifest(
        plugin=PluginInfo(name="x", sdk_version=PLUGIN_SDK_VERSION),
        kind=[KindRule(id="x", match=KindMatch(ext=".json", exts=[".json"]))],
    )
    problems = manifest.validate_consistency()
    assert any("both match.ext and match.exts" in p for p in problems)


def test_manifest_rejects_empty_exts_list() -> None:
    manifest = PluginManifest(
        plugin=PluginInfo(name="x", sdk_version=PLUGIN_SDK_VERSION),
        kind=[KindRule(id="x", match=KindMatch(exts=[]))],
    )
    problems = manifest.validate_consistency()
    # Empty exts means the predicate is empty -> the empty-predicate check fires,
    # plus a friendlier-specific check; either is a problem.
    assert problems, "expected validation problem for empty exts"


def test_manifest_rejects_exts_entry_without_dot() -> None:
    manifest = PluginManifest(
        plugin=PluginInfo(name="x", sdk_version=PLUGIN_SDK_VERSION),
        kind=[KindRule(id="x", match=KindMatch(exts=["json"]))],
    )
    problems = manifest.validate_consistency()
    assert any("must be a string starting with '.'" in p for p in problems)


def test_classifier_adapter_match() -> None:
    fake = Path("/dev/null/fake.jsonl")
    rule = CompiledKindRule(
        rule=KindRule(
            id="agent-log",
            match=KindMatch(ext=".jsonl", adapter="claude"),
        ),
        plugin_name="builtin",
        discovery_index=0,
    )
    classifier = build_classifier([rule])
    assert classifier(FileContext(fake, ".jsonl", "claude")) == "agent-log"
    assert classifier(FileContext(fake, ".jsonl", "custom-adapter")) is None


# ── ViewSpec model unit ─────────────────────────────────────


def test_view_spec_default_is_false() -> None:
    v = ViewSpec(kind="x", id="y", label="Y")
    assert v.default is False
    assert v.printable is False
    assert v.print_profile == "plain"
    assert v.render_runtime is None


def test_view_spec_accepts_print_metadata() -> None:
    v = ViewSpec(
        kind="markdown",
        id="rendered",
        label="Document",
        printable=True,
        print_profile="document",
        render_runtime="kpress",
    )
    assert v.printable is True
    assert v.print_profile == "document"
    assert v.render_runtime == "kpress"


def test_view_spec_rejects_unknown_print_profile() -> None:
    with pytest.raises(ValidationError):
        ViewSpec(kind="x", id="y", label="Y", print_profile=cast(Any, "poster"))


def test_view_spec_key_is_optional_and_stored_lowercase() -> None:
    assert ViewSpec(kind="x", id="y", label="Y").key is None
    assert ViewSpec(kind="x", id="y", label="Y", key="V").key == "v"


def test_view_spec_rejects_a_key_that_is_not_one_letter() -> None:
    for key in ("", "1", "ab", "é", "/"):
        with pytest.raises(ValidationError, match="one letter"):
            ViewSpec(kind="x", id="y", label="Y", key=key)


def test_view_spec_rejects_an_always_reserved_shell_key() -> None:
    # The main tabs' letters, Quick Search's, and the row keys are reserved in every kind:
    # P is the Pulls tab (mb-6rfu).
    for key in ("t", "J", "f", "P", "h"):
        with pytest.raises(ValidationError, match="reserved"):
            ViewSpec(kind="x", id="y", label="Y", key=key)
    # Next and previous are Control-N and Control-P, which reserve no letter (mb-lnqj), and
    # R is free for a view.
    for key in ("n", "R"):
        assert ViewSpec(kind="x", id="y", label="Y", key=key).key == key.lower()


def test_manifest_with_a_reserved_view_key_is_refused_at_discovery(make_plugin_dir) -> None:
    plugin_dir = make_plugin_dir(
        "files-view",
        """
[plugin]
name = "files-view"
sdk_version = "0.10"

[[kind]]
id = "myk"
match = { ext = ".myk" }

[[view]]
kind = "myk"
id = "main"
label = "Main"
key = "f"
""",
    )
    result = _try_load_plugin(plugin_dir, source="local:test")
    assert isinstance(result, str)
    assert "key 'f' is reserved for the shell's Files tab" in result


# ── folder_marker + yaml matchers (Tier A of dataset-plugin spec) ───────


def test_classifier_folder_marker_matches_basename(tmp_path: Path) -> None:
    f = tmp_path / "dataset.yml"
    f.write_text("spec: ExampleDataset/0.1\n")
    rule = CompiledKindRule(
        rule=KindRule(id="dataset", match=KindMatch(folder_marker="dataset.yml"), priority=100),
        plugin_name="dataset",
        discovery_index=0,
    )
    other = tmp_path / "other.yml"
    other.write_text("nope: 1\n")
    classifier = build_classifier([rule])
    assert classifier(_ctx(f)) == "dataset"
    assert classifier(_ctx(other)) is None


def test_collect_folder_markers_aggregates_across_rules() -> None:
    rules = [
        CompiledKindRule(
            rule=KindRule(id="catalog", match=KindMatch(folder_marker="catalog.yml")),
            plugin_name="dataset",
            discovery_index=0,
        ),
        CompiledKindRule(
            rule=KindRule(id="dataset", match=KindMatch(folder_marker="dataset.yml")),
            plugin_name="dataset",
            discovery_index=1,
        ),
        CompiledKindRule(
            rule=KindRule(id="markdown", match=KindMatch(ext=".md")),
            plugin_name="builtin",
            discovery_index=2,
        ),
    ]
    assert collect_folder_markers(rules) == {"catalog.yml", "dataset.yml"}


def test_classifier_yaml_has_key(tmp_path: Path) -> None:
    f = tmp_path / "bundle.yaml"
    f.write_text("project: ALPHA\nspec: ReportBundle/0.1\nresults: []\n")
    rule = CompiledKindRule(
        rule=KindRule(
            id="report-bundle",
            match=KindMatch(
                ext=".yaml",
                yaml_has_key="spec",
                yaml_value_prefix="ReportBundle/",
            ),
            priority=100,
        ),
        plugin_name="report-bundle",
        discovery_index=0,
    )
    assert build_classifier([rule])(_ctx(f)) == "report-bundle"


def test_classifier_yaml_value_prefix_rejects_mismatch(tmp_path: Path) -> None:
    f = tmp_path / "bundle.yaml"
    f.write_text("spec: OtherBundle/0.1\n")
    rule = CompiledKindRule(
        rule=KindRule(
            id="report-bundle",
            match=KindMatch(
                ext=".yaml",
                yaml_has_key="spec",
                yaml_value_prefix="ReportBundle/",
            ),
        ),
        plugin_name="report-bundle",
        discovery_index=0,
    )
    assert build_classifier([rule])(_ctx(f)) is None


def test_classifier_yaml_has_key_skips_non_yaml(tmp_path: Path) -> None:
    f = tmp_path / "thing.json"
    f.write_text('{"spec": "ReportBundle/0.1"}')
    rule = CompiledKindRule(
        rule=KindRule(
            id="report-bundle",
            match=KindMatch(yaml_has_key="spec", yaml_value_prefix="ReportBundle/"),
        ),
        plugin_name="report-bundle",
        discovery_index=0,
    )
    # JSON file: yaml_has_key matcher must not claim it.
    assert build_classifier([rule])(_ctx(f)) is None


def test_classifier_yaml_bounded_parse_ignores_trailing_garbage(tmp_path: Path) -> None:
    f = tmp_path / "bundle.yaml"
    # Header parses cleanly within the 16 KiB prefix; trailing garbage past
    # the prefix is irrelevant. Use a large pad so we'd hit the prefix limit
    # well before the broken section.
    header = "spec: ReportBundle/0.1\nproject: ALPHA\n"
    pad = "comment: " + ("x" * (20 * 1024)) + "\n"
    f.write_text(header + pad)
    rule = CompiledKindRule(
        rule=KindRule(
            id="report-bundle",
            match=KindMatch(
                ext=".yaml",
                yaml_has_key="spec",
                yaml_value_prefix="ReportBundle/",
            ),
        ),
        plugin_name="report-bundle",
        discovery_index=0,
    )
    # A non-truncating safe-load of the full file should still parse fine here,
    # but the bounded read MUST also see the header; assert the classifier
    # claims the file regardless.
    assert build_classifier([rule])(_ctx(f)) == "report-bundle"


def test_classifier_yaml_unparseable_returns_none(tmp_path: Path) -> None:
    f = tmp_path / "broken.yaml"
    f.write_text(":\n:\n:")  # invalid yaml
    rule = CompiledKindRule(
        rule=KindRule(
            id="report-bundle",
            match=KindMatch(ext=".yaml", yaml_has_key="spec"),
        ),
        plugin_name="report-bundle",
        discovery_index=0,
    )
    assert build_classifier([rule])(_ctx(f)) is None


def test_yaml_top_level_caches_on_context(tmp_path: Path, monkeypatch) -> None:
    """Multiple rules consulting yaml_has_key against the same FileContext
    should parse the YAML prefix only once. The cache lives on the
    FileContext instance via the yaml_top_level property."""

    f = tmp_path / "bundle.yaml"
    f.write_text("spec: ReportBundle/0.1\nproject: ALPHA\n")
    rules = [
        CompiledKindRule(
            rule=KindRule(
                id="bundle-A",
                match=KindMatch(ext=".yaml", yaml_has_key="spec"),
            ),
            plugin_name="p1",
            discovery_index=0,
        ),
        CompiledKindRule(
            rule=KindRule(
                id="bundle-B",
                match=KindMatch(
                    ext=".yaml",
                    yaml_has_key="spec",
                    yaml_value_prefix="ReportBundle/",
                ),
            ),
            plugin_name="p2",
            discovery_index=1,
        ),
    ]
    classifier = build_classifier(rules)

    from metabrowser.plugin_loader import classify as classify_module

    call_count = {"n": 0}
    real_load = classify_module.load_bounded_yaml

    def counting_load(text: str, **options: Any) -> object:
        call_count["n"] += 1
        return real_load(text, **options)

    monkeypatch.setattr(classify_module, "load_bounded_yaml", counting_load)

    # Single FileContext consulted by both rules; assert the parse runs once.
    ctx = _ctx(f)
    result = classifier(ctx)
    # First rule has lower priority equality and matches first; both rules
    # match this file (so the classifier stops at the first), but the
    # second rule's predicate would also reuse the cached parse if asked.
    # The point of the test is that running the classifier doesn't double
    # parse the YAML.
    assert result is not None
    # Touch the property explicitly to ensure the cache is engaged for the
    # second rule's matching pass.
    _ = ctx.yaml_top_level
    assert call_count["n"] == 1


def test_classify_path_glob_matches_under_subtree(tmp_path: Path) -> None:
    """A file under `**/files/derived/**/*.md` matches the glob."""

    _set_root_dir(tmp_path)
    derived = tmp_path / "rooms" / "ALPHA" / "files" / "derived" / "abc"
    derived.mkdir(parents=True)
    md = derived / "defuddle-0.18.1.md"
    md.write_text("# derived\n")
    rule = CompiledKindRule(
        rule=KindRule(
            id="derived-markdown",
            match=KindMatch(ext=".md", path_glob="**/files/derived/**/*.md"),
            priority=100,
        ),
        plugin_name="dataset",
        discovery_index=0,
    )
    assert build_classifier([rule])(_ctx(md)) == "derived-markdown"


def test_classify_path_glob_rejects_outside_subtree(tmp_path: Path) -> None:

    _set_root_dir(tmp_path)
    plain = tmp_path / "notes.md"
    plain.write_text("# plain\n")
    rule = CompiledKindRule(
        rule=KindRule(
            id="derived-markdown",
            match=KindMatch(ext=".md", path_glob="**/files/derived/**/*.md"),
        ),
        plugin_name="dataset",
        discovery_index=0,
    )
    assert build_classifier([rule])(_ctx(plain)) is None


def test_manifest_rejects_yaml_value_prefix_without_key() -> None:
    manifest = PluginManifest(
        plugin=PluginInfo(name="x", sdk_version=PLUGIN_SDK_VERSION),
        kind=[KindRule(id="x", match=KindMatch(ext=".yaml", yaml_value_prefix="Foo/"))],
    )
    problems = manifest.validate_consistency()
    assert any("yaml_value_prefix without match.yaml_has_key" in p for p in problems), (
        f"expected validation problem, got: {problems}"
    )
