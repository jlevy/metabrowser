"""YAML timestamps keep authored text and ranges without weakening typed-key guards."""

from __future__ import annotations

from pathlib import Path
from typing import NoReturn

import pytest
from ruamel.yaml import YAML
from ruamel.yaml.constructor import SafeConstructor
from starlette.applications import Starlette
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.frontmatter_yaml import FRONTMATTER_MAX_EXPANDED_SIZE, load_bounded_yaml
from metabrowser.plugin_loader.static_assets import build_plugin_routes
from metabrowser.structured_nodes import project_structured


@pytest.mark.parametrize(
    ("token", "display"),
    [
        ("2031-05-17", "2031-05-17"),
        ("2031-05-17T09:08:07Z", "2031-05-17T09:08:07Z"),
        ("2031-05-17 09:08:07.1200 -05:30", "2031-05-17 09:08:07.1200 -05:30"),
        ("!!timestamp 2031-5-7 9:08:07 +2:30", "2031-5-7 9:08:07 +2:30"),
        ("!!timestamp '2031-05-17 09:08:07Z'", "2031-05-17 09:08:07Z"),
    ],
)
def test_timestamp_values_retain_authored_spelling_and_exact_source(
    token: str, display: str
) -> None:
    data = ('label: "🌊"\r\nwhen: ' + token + "\r\n").encode()
    page = project_structured(data, "yaml", path=["when"], presentation="yaml", tree=True)
    assert page["status"] == "ready", page
    assert page["node"]["kind"] == "string"
    assert page["node"]["value"] == page["tree_value"] == display
    span = page["node"]["source_range"]
    assert data[span["start_byte"] : span["end_byte"]] == token.encode()
    copied = project_structured(data, "yaml", path=["when"], copy_row=True)
    assert copied["copy_text"] == "when: " + token
    bounded = load_bounded_yaml(data.decode(), max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE)
    assert isinstance(bounded, dict) and isinstance(bounded["when"], str)


@pytest.mark.parametrize(
    "token",
    [
        "!!timestamp 2031-5-7 9:08:07 +2:30",
        "!!timestamp '2031-05-17 09:08:07Z'",
        "!!timestamp 2031-05-17 09:08:07.1200 -05:30",
    ],
)
def test_explicit_key_timestamp_row_copy_preserves_native_type_and_value(token: str) -> None:
    data = ("? when\r\n: " + token + "\r\n").encode()
    page = project_structured(data, "yaml", path=["when"], copy_row=True)
    assert page["status"] == "ready", page
    span = page["node"]["source_range"]
    assert data[span["start_byte"] : span["end_byte"]] == token.encode()
    original = YAML(typ="safe", pure=True).load(data)
    copied = YAML(typ="safe", pure=True).load(page["copy_text"])
    assert isinstance(original, dict) and isinstance(copied, dict)
    assert type(copied["when"]) is type(original["when"])
    assert copied == original


@pytest.mark.parametrize(
    "token",
    [
        "2031-02-29",
        "2031-13-01",
        "2031-05-17T25:08:07Z",
        "!!timestamp not-a-date",
        "!!timestamp 2031-05-17T09:08:61Z",
        "!!timestamp 2031-05-17T09:08:07+25:00",
    ],
)
def test_malformed_timestamps_stay_invalid_at_the_authored_scalar(token: str) -> None:
    data = ('label: "🌊"\r\nwhen: ' + token + "\r\n").encode()
    page = project_structured(data, "yaml")
    assert page["status"] == "invalid"
    assert page["error_byte"] == data.index(token.encode())


@pytest.mark.parametrize("key", ["2031-05-17", "!!timestamp 2031-05-17"])
def test_timestamp_mapping_keys_remain_typed_and_refused(key: str) -> None:
    data = ("first: ok\n" + key + ": value\n").encode()
    page = project_structured(data, "yaml")
    assert page["status"] == "invalid"
    assert page["diagnostic"] == "Mapping keys must be strings"
    assert page["error_byte"] == data.index(key.encode())


def test_explicit_string_date_keys_remain_strings_and_duplicates_are_refused() -> None:
    data = b"!!str 2031-05-17: first\n'2031-05-18': second\n"
    page = project_structured(data, "yaml", tree=True)
    assert page["status"] == "ready"
    assert page["tree_value"] == {"2031-05-17": "first", "2031-05-18": "second"}
    duplicate = data + b'"2031-05-17": duplicate\n'
    refused = project_structured(duplicate, "yaml")
    assert refused["status"] == "invalid"
    assert refused["diagnostic"] == "Duplicate mapping key"
    assert refused["error_byte"] == len(data)
    typed = data + b"2031-05-17: typed\n"
    refused = project_structured(typed, "yaml")
    assert refused["status"] == "invalid"
    assert refused["diagnostic"] == "Mapping keys must be strings"
    assert refused["error_byte"] == len(data)


@pytest.mark.parametrize("token", ["!unknown 2031-05-17", "!!binary YQ==", "!!float .nan"])
def test_timestamp_support_does_not_admit_other_scalar_tags(token: str) -> None:
    assert project_structured(("when: " + token).encode(), "yaml")["status"] == "invalid"


def test_timestamp_support_does_not_dispatch_yaml_constructors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> NoReturn:
        raise AssertionError("The ordered projection dispatched a YAML constructor")

    monkeypatch.setattr(SafeConstructor, "construct_object", refuse)
    monkeypatch.setattr(SafeConstructor, "construct_document", refuse)
    assert project_structured(b"when: 2031-05-17", "yaml")["status"] == "ready"


def test_frontmatter_and_standalone_timestamp_values_source_copy_and_tree_agree(
    tmp_path: Path,
) -> None:
    source = b"label: study\r\nwhen: 2031-05-17\r\n"
    markdown = b"---\r\n" + source + b"---\r\n# Study\r\n"
    (tmp_path / "study.md").write_bytes(markdown)
    (tmp_path / "study.yaml").write_bytes(source)
    server._set_root_dir(tmp_path)
    app = Starlette(
        routes=build_plugin_routes([p for p in server._LOADED_PLUGINS if p.name == "structured"])
    )
    with TestClient(app) as client:
        for name, data, extra in (
            ("study.yaml", source, {}),
            ("study.md", markdown, {"frontmatter": "1"}),
        ):
            params = {"path": name, "projection": "nodes", **extra}
            root = client.get("/api/plugin/structured/parsed", params=params).json()
            assert root["status"] == "ready"
            original = client.get(
                "/api/plugin/structured/parsed", params={**params, "source": "1"}
            ).json()
            assert original["status"] == "ready"
            if name.endswith(".md"):
                assert original["source_text"].encode() == source
            selected = client.get(
                "/api/plugin/structured/parsed",
                params={
                    **params,
                    "node": '["when"]',
                    "presentation": "values",
                    "source": "1",
                    "copy": "row",
                    "tree": "1",
                },
            ).json()
            assert selected["status"] == "ready"
            assert selected["node"]["value"] == selected["tree_value"] == "2031-05-17"
            assert selected["copy_text"] == "when: 2031-05-17"
            span = selected["node"]["source_range"]
            assert data[span["start_byte"] : span["end_byte"]] == b"2031-05-17"
            if name.endswith(".md"):
                assert selected["source_text"] == "2031-05-17"
