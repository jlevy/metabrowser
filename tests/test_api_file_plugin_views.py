"""api/file emits plugin-supplied views in the response.

Locks in the integration between the manifest-driven classifier
(_classify_with_plugins) and the view-list merger (_views_for_kind):

* Plugin [[kind]] rules win over the legacy detector chain when their
  priority is higher.
* Plugin [[view]] entries merge into the response alongside built-in
  VIEW_REGISTRY entries.
* Same-id plugin views override the built-in entry.
"""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from metabrowser import server
from metabrowser.plugin_loader.classify import CompiledKindRule, build_classifier
from metabrowser.plugin_loader.manifest import PluginManifest


class _FakeQuery:
    def __init__(self, params: dict[str, str]) -> None:
        self._params = params

    def get(self, key: str, default: str = "") -> str:
        return self._params.get(key, default)


def _api_file(path: str) -> dict[str, Any]:
    request = Mock(spec=["query_params", "headers"])
    request.query_params = _FakeQuery({"path": path})
    request.headers = {}
    response = asyncio.run(server.api_file(request))
    return json.loads(bytes(response.body))


def test_plain_markdown_resolves_via_markdown_plugin(tmp_path: Path) -> None:
    """A .md file with no frontmatter resolves to 'markdown' via the
    builtin markdown plugin manifest.
    """
    server._set_root_dir(tmp_path)
    md = tmp_path / "plain.md"
    md.write_text("# heading\n\nbody only.\n")
    result = _api_file("plain.md")
    assert result["kind"] == "markdown"
    view_ids = [v["id"] for v in result["views"]]
    # rendered + source come from both the legacy VIEW_REGISTRY and the
    # plugin manifest — should appear once each.
    assert view_ids.count("rendered") == 1
    assert view_ids.count("source") == 1
    views = {v["id"]: v for v in result["views"]}
    assert views["rendered"]["printable"] is True
    assert views["rendered"]["print_profile"] == "document"
    assert views["rendered"]["render_runtime"] == "kpress"
    assert views["source"]["printable"] is True
    assert views["source"]["print_profile"] == "source"


def test_markdown_envelope_carries_each_views_declared_key(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "plain.md").write_text("# heading\n")
    result = _api_file("plain.md")
    assert [(v["id"], v.get("key")) for v in result["views"]] == [
        ("rendered", "v"),
        ("source", "s"),
    ]


def test_a_duplicate_view_key_across_manifests_keeps_the_first(monkeypatch) -> None:
    """At run time a later view's duplicate key is dropped, never the plugin."""
    first = {"id": "main", "label": "Main", "default": True, "key": "m"}
    second = {"id": "alt", "label": "Alt", "key": "m"}
    monkeypatch.setitem(server._PLUGIN_VIEWS_BY_KIND, "myk", [first, second])

    views = server._views_for_kind("myk")

    assert [(v["id"], v.get("key")) for v in views] == [("main", "m"), ("alt", None)]


def test_plain_text_source_view_is_printable(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    txt = tmp_path / "notes.txt"
    txt.write_text("plain text\n")
    result = _api_file("notes.txt")
    assert result["kind"] == "text"
    assert result["views"] == [
        {
            "id": "source",
            "label": "Source",
            "default": True,
            "container_class": "content-body metabrowser-source-host",
            "printable": True,
            "print_profile": "source",
            "render_runtime": "client",
        }
    ]


def test_unknown_jsonl_gets_default_log_view(tmp_path: Path) -> None:
    """Unknown JSONL still needs an initial visible tab in the browser."""
    server._set_root_dir(tmp_path)
    log = tmp_path / "events.jsonl"
    log.write_text('{"event":"start"}\n')
    result = _api_file("events.jsonl")
    assert result["kind"] == "unknown-jsonl"
    assert [v["id"] for v in result["views"] if v.get("default")] == ["log"]


def test_binary_files_get_a_default_bytes_view(tmp_path: Path) -> None:
    """A binary file must not fall through to the shell's no-preview branch.

    ``VIEW_REGISTRY["binary"]`` is empty, so the view arrives purely from the
    built-in binary plugin's manifest. While it was absent, ``views`` came back
    empty and ``static/app.js`` painted "No preview is available for this
    binary file".
    """
    server._set_root_dir(tmp_path)
    blob = tmp_path / "opaque.bin"
    blob.write_bytes(bytes(range(256)) * 4096)

    result = _api_file("opaque.bin")

    assert result["kind"] == "binary"
    assert result["views"] == [
        {
            "id": "bytes",
            "label": "Bytes",
            "default": True,
            "container_class": "content-body metabrowser-binary-host",
            "printable": False,
            "print_profile": "plain",
            "render_runtime": "client",
        }
    ]


def test_image_files_get_a_default_plugin_preview(tmp_path: Path) -> None:
    """Image classification stays in the server; its view comes from the manifest."""
    server._set_root_dir(tmp_path)
    image = tmp_path / "pixel.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")

    result = _api_file("pixel.png")

    assert result["kind"] == "image"
    assert result["views"] == [
        {
            "id": "preview",
            "label": "Image",
            "default": True,
            "container_class": "content-body metabrowser-image-host",
            "printable": False,
            "print_profile": "plain",
            "render_runtime": "client",
        }
    ]


def test_plugin_classification_runs_off_the_request_event_loop(tmp_path: Path, monkeypatch) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "data.json").write_text('{"schema":"example"}\n')
    request_thread = threading.get_ident()
    classifier_threads: list[int] = []

    def _classify(*_args: Any, **_kwargs: Any) -> str:
        classifier_threads.append(threading.get_ident())
        return "text"

    monkeypatch.setattr(server, "_classify_with_plugins", _classify)
    _api_file("data.json")
    assert classifier_threads
    assert classifier_threads[0] != request_thread


def test_small_binary_reaches_the_bytes_view(tmp_path: Path) -> None:
    """A small file with no text extension is classified by its content.

    Size used to decide this: anything under 512 KiB was read as text with
    ``errors="replace"``, so a 4 KB binary rendered as a field of U+FFFD and
    the Bytes view was unreachable for exactly the files it exists to show.
    """
    server._set_root_dir(tmp_path)
    blob = tmp_path / "small.bin"
    blob.write_bytes(bytes(range(256)) * 16)
    result = _api_file("small.bin")
    assert result["kind"] == "binary"
    assert [v["id"] for v in result["views"]] == ["bytes"]
    # The bytes themselves never travel through the text envelope.
    assert "content" not in result


def test_small_extensionless_text_still_renders_as_source(tmp_path: Path) -> None:
    """The other direction: content decides, so LICENSE and Makefile stay text."""
    server._set_root_dir(tmp_path)
    (tmp_path / "LICENSE").write_text("Permission is hereby granted...\n")
    result = _api_file("LICENSE")
    assert result["kind"] == "text"
    assert [v["id"] for v in result["views"]] == ["source"]


def test_large_extensionless_text_is_no_longer_forced_to_binary(tmp_path: Path) -> None:
    """Size used to cut the other way too, above the old 512 KiB threshold."""
    server._set_root_dir(tmp_path)
    big = tmp_path / "CHANGELOG"
    big.write_text("a line of ordinary text\n" * 40_000)
    assert big.stat().st_size > 512 * 1024
    result = _api_file("CHANGELOG")
    assert result["kind"] == "text"


def test_binary_content_under_a_text_extension_is_still_text(tmp_path: Path) -> None:
    """A known text extension is trusted without reading the file.

    This is what keeps the content check off the path for almost everything:
    it is consulted only once the extension has failed to answer.
    """
    server._set_root_dir(tmp_path)
    odd = tmp_path / "weird.txt"
    odd.write_bytes(b"\x00\x01\x02\x03" * 64)
    result = _api_file("weird.txt")
    assert result["kind"] == "text"


def _thread_manifest(match: dict[str, Any], **kind: Any) -> PluginManifest:
    return PluginManifest.model_validate(
        {
            "plugin": {"name": "threads", "version": "0.0.1", "sdk_version": "0.10"},
            "kind": [{"id": "agent-thread", "match": match, "binary": True, **kind}],
        }
    )


@pytest.fixture
def thread_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    """A plugin kind claiming compressed rollouts in a format the server leaves binary."""
    manifest = _thread_manifest({"path_glob": "**/sessions/**/*.jsonl.lz4"})
    rules = [CompiledKindRule(rule=manifest.kind[0], plugin_name="threads", discovery_index=0)]
    monkeypatch.setattr(server, "_PLUGIN_BINARY_KIND_RULES", rules)
    monkeypatch.setattr(server, "_PLUGIN_CLASSIFY_BINARY", build_classifier(rules))
    view = {"id": "session", "label": "Session", "default": True, "container_class": "x"}
    monkeypatch.setitem(server._PLUGIN_VIEWS_BY_KIND, "agent-thread", [view])


@pytest.mark.usefixtures("thread_kind")
def test_a_binary_kind_rule_claims_a_binary_file_by_its_path(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    rollout = tmp_path / "sessions" / "2026" / "rollout.jsonl.lz4"
    rollout.parent.mkdir(parents=True)
    rollout.write_bytes(b"\x04\x22\x4d\x18" + bytes(range(256)) * 8)

    result = _api_file("sessions/2026/rollout.jsonl.lz4")

    assert result["type"] == "binary"
    assert result["kind"] == "agent-thread"
    assert [v["id"] for v in result["views"]] == ["session"]
    assert "content" not in result


@pytest.mark.usefixtures("thread_kind")
def test_a_binary_file_outside_the_rule_stays_binary(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "other.jsonl.lz4").write_bytes(bytes(range(256)) * 8)

    assert _api_file("other.jsonl.lz4")["kind"] == "binary"


@pytest.mark.usefixtures("thread_kind")
def test_a_binary_kind_rule_is_never_asked_about_a_text_file(tmp_path: Path) -> None:
    """The rule claims by path, so a text file at that path keeps its text kind."""
    server._set_root_dir(tmp_path)
    text = tmp_path / "sessions" / "notes.jsonl.lz4"
    text.parent.mkdir()
    text.write_text("plain text that happens to share the name\n")

    assert _api_file("sessions/notes.jsonl.lz4")["kind"] == "text"


def test_a_binary_kind_rule_matches_by_path_only() -> None:
    manifest = _thread_manifest({"ext": ".jsonl", "adapter": "codex-rollout"})
    assert any(
        "matches on content (adapter)" in problem for problem in manifest.validate_consistency()
    )


@pytest.mark.usefixtures("thread_kind")
def test_a_binary_claim_by_a_kind_without_views_keeps_the_bytes_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(server._PLUGIN_VIEWS_BY_KIND, "agent-thread")
    server._set_root_dir(tmp_path)
    rollout = tmp_path / "sessions" / "rollout.jsonl.lz4"
    rollout.parent.mkdir()
    rollout.write_bytes(bytes(range(256)) * 8)

    result = _api_file("sessions/rollout.jsonl.lz4")

    assert result["kind"] == "binary"
    assert [v["id"] for v in result["views"]] == ["bytes"]
