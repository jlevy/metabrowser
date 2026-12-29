"""The provider format's id covers every version the GitHub plugin declares.

A build keeps a repository's GitHub data in a store named by
:func:`~metabrowser.builtin_plugins.github.provider_format.format_id`, so two builds
share a store only when the id is the same. A persisted shape the id leaves out is one
two builds can disagree on inside one store, which is the failure the id exists to make
impossible. So the gate here reads every module of the plugin and names each version it
declares that is not an input, and the rest holds the id to what a name of a format must
be: the same in every process and under every release of a dependency, and different
whenever an input is. ``tests/test_github_provider_shapes.py`` holds the one input that
is a digest, of the models' shapes, to what the models say.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import os
import re
import subprocess
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter
from pydantic.json_schema import GenerateJsonSchema

from metabrowser.builtin_plugins.github import (
    provider_format,
    pull_catalog,
    pull_list,
    pull_status,
)
from metabrowser.cache import provider_blobs, providers
from metabrowser.cache.locks import is_entry_name

PLUGIN = Path(provider_format.__file__).parent
PACKAGE = provider_format.__name__.rpartition(".")[0]

# A module-level name that says it holds a version of something persisted.
_VERSION_NAME = re.compile(r"^_?[A-Z][A-Z0-9_]*_(?:SCHEMA|PROJECTION|VERSION|PROTOCOL)$")
# A model's field that says which version of the model a payload is.
_VERSION_FIELDS = frozenset({"schema_version", "projection_version", "version"})
# Annotations of a module-level name that holds tables or names, not a number.
_COLLECTIONS = frozenset({"tuple", "frozenset", "dict", "list", "set", "Mapping", "Sequence"})
# Versions the plugin declares of something that is not in the provider store, and why.
_NOT_IN_THE_STORE: dict[str, str] = {
    "pull_manifest._ManifestRecord.schema_version": (
        "the manifest bank is kept beside a repository store, and clearing a "
        "repository's GitHub cache leaves it"
    ),
}


def _plugin_sources() -> dict[str, str]:
    return {
        path.relative_to(PLUGIN).with_suffix("").as_posix().replace("/", "."): path.read_text(
            encoding="utf-8"
        )
        for path in sorted(PLUGIN.rglob("*.py"))
    }


def _whole_number(node: ast.expr | None) -> int | None:
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    return None


def _holds_a_collection(annotation: ast.expr | None) -> bool:
    """Whether *annotation* is ``Final[tuple[...]]`` or the like: tables, not a number."""

    return annotation is not None and any(
        isinstance(node, ast.Name) and node.id in _COLLECTIONS for node in ast.walk(annotation)
    )


def _constants(tree: ast.Module) -> Iterator[tuple[str, ast.expr | None, ast.expr | None]]:
    """Each module-level name that reads as a version: its value and its annotation."""

    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value, annotation = node.targets[0], node.value, None
        elif isinstance(node, ast.AnnAssign):
            target, value, annotation = node.target, node.value, node.annotation
        else:
            continue
        if isinstance(target, ast.Name) and _VERSION_NAME.fullmatch(target.id):
            yield target.id, value, annotation


def _literal_versions(annotation: ast.expr) -> tuple[int, ...] | None:
    """The whole numbers of a ``Literal[...]`` annotation, or ``None`` for any other."""

    if not (
        isinstance(annotation, ast.Subscript)
        and isinstance(annotation.value, ast.Name)
        and annotation.value.id == "Literal"
    ):
        return None
    listed = (
        annotation.slice.elts if isinstance(annotation.slice, ast.Tuple) else [annotation.slice]
    )
    numbers = [_whole_number(item) for item in listed]
    return tuple(n for n in numbers if n is not None) if None not in numbers else None


def _version_fields(
    tree: ast.Module,
) -> Iterator[tuple[str, tuple[int, ...] | None, ast.expr | None]]:
    """Each ``<class>.<field>`` named as a version: what its ``Literal`` admits, its default.

    What it admits is ``None`` for a field of any other annotation, which a named
    constant has to govern.
    """

    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for statement in node.body:
            if (
                isinstance(statement, ast.AnnAssign)
                and isinstance(statement.target, ast.Name)
                and statement.target.id in _VERSION_FIELDS
            ):
                admitted = _literal_versions(statement.annotation)
                yield f"{node.name}.{statement.target.id}", admitted, statement.value


def undeclared_versions(sources: Mapping[str, str], inputs: Mapping[str, Any]) -> list[str]:
    """What *sources* declare a version of that *inputs* do not hold, one sentence each.

    *sources* maps a module's name below the plugin to its text, and *inputs* is
    :func:`~metabrowser.builtin_plugins.github.provider_format.format_inputs`.
    """

    versions: Mapping[str, int] = inputs["versions"]
    payloads: Mapping[str, list[int]] = inputs["payloads"]
    found: list[str] = []
    fields: set[str] = set()
    for module, source in sorted(sources.items()):
        tree = ast.parse(source)
        for name, value, annotation in _constants(tree):
            number = _whole_number(value)
            if number is not None:
                if versions.get(name) != number:
                    found.append(
                        f"{module}.{name} = {number} is a version the provider format's "
                        f"inputs give as {versions.get(name)}"
                    )
            elif (
                isinstance(value, ast.Attribute)
                and isinstance(value.value, ast.Name)
                and value.value.id == "provider_format"
                and value.attr == name
            ):
                if name not in versions:
                    found.append(f"{module}.{name} is no input of the provider format")
            elif not (
                _holds_a_collection(annotation)
                or (isinstance(value, ast.Constant) and isinstance(value.value, str))
            ):
                found.append(
                    f"{module}.{name} is computed: write a version as a whole number, so "
                    "that this gate can read it"
                )
        for field, admitted, default in _version_fields(tree):
            key = f"{module}.{field}"
            covered = key in _NOT_IN_THE_STORE
            if admitted is None:
                number = _whole_number(default)
                if number is not None and not covered:
                    found.append(
                        f"{key} defaults to {number}: declare it Literal[{number}] or default "
                        "it to a version constant, so that this gate can read it"
                    )
                continue
            fields.add(key)
            constant = default.id if isinstance(default, ast.Name) else None
            if (
                covered
                or (constant is not None and admitted == (versions.get(constant),))
                or payloads.get(key) == list(admitted)
            ):
                continue
            found.append(
                f"{key} admits {list(admitted)}, which the provider format's inputs give "
                f"as {payloads.get(key)}"
            )
    found.extend(
        f"PAYLOAD_VERSIONS names {key}, and no model declares that field"
        for key in sorted(set(payloads) - fields)
    )
    found.extend(
        f"the exemption of {key} names no field a model declares"
        for key in sorted(set(_NOT_IN_THE_STORE) - fields)
    )
    return found


def test_every_version_the_plugin_declares_is_an_input_of_the_provider_format() -> None:
    """A version left out is a shape two builds could disagree on inside one store.

    Add a constant to ``format_inputs`` where its module is one the catalog imports, and
    move it into ``provider_format.py`` otherwise; give a model's own version an entry in
    ``PAYLOAD_VERSIONS``.
    """

    assert undeclared_versions(_plugin_sources(), provider_format.format_inputs()) == []


_INPUTS: dict[str, Any] = {
    "versions": {"CATALOG_SCHEMA": 8, "REPO_THING_SCHEMA_VERSION": 1},
    "payloads": {"things.Thing.schema_version": [1]},
}
_THING = "class Thing:\n    schema_version: Literal[1] = 1\n"


@pytest.mark.parametrize(
    ("module", "source", "named"),
    [
        ("issue_record", "ISSUE_RECORD_SCHEMA = 1\n", "issue_record.ISSUE_RECORD_SCHEMA = 1"),
        ("issue_record", "ISSUE_PROJECTION: Final = 2\n", "issue_record.ISSUE_PROJECTION = 2"),
        ("other", "CATALOG_SCHEMA: Final[int] = 9\n", "other.CATALOG_SCHEMA = 9"),
        ("other", "_STORE_PROTOCOL = 3\n", "other._STORE_PROTOCOL = 3"),
        ("other", "NEXT_SCHEMA = CATALOG_SCHEMA + 1\n", "other.NEXT_SCHEMA is computed"),
        (
            "other",
            "ROW_VERSION: Final = provider_format.ROW_VERSION\n",
            "other.ROW_VERSION is no input",
        ),
        (
            "issues",
            "class Issue:\n    schema_version: Literal[1] = 1\n",
            "issues.Issue.schema_version admits [1]",
        ),
        (
            "things",
            "class Thing:\n    schema_version: Literal[1, 2] = 2\n",
            "things.Thing.schema_version admits [1, 2]",
        ),
        (
            "issues",
            "class Kept:\n    version: Literal[4]\n",
            "issues.Kept.version admits [4]",
        ),
        (
            "issues",
            "class Wide:\n    schema_version: Literal[1, 2] = REPO_THING_SCHEMA_VERSION\n",
            "issues.Wide.schema_version admits [1, 2]",
        ),
        (
            "issues",
            "class Bare:\n    schema_version: int = 3\n",
            "issues.Bare.schema_version defaults to 3",
        ),
    ],
)
def test_the_gate_names_a_version_that_is_not_an_input(
    module: str, source: str, named: str
) -> None:
    sources = {"things": _THING} | {module: source}
    found = undeclared_versions(sources, _INPUTS)
    assert len(found) >= 1 and found[0].startswith(named), found


def test_the_gate_names_a_copy_and_an_exemption_that_name_no_model() -> None:
    found = undeclared_versions({"things": "class Thing:\n    name: str\n"}, _INPUTS)
    assert found == [
        "PAYLOAD_VERSIONS names things.Thing.schema_version, and no model declares that field",
        *(
            f"the exemption of {key} names no field a model declares"
            for key in sorted(_NOT_IN_THE_STORE)
        ),
    ]


def test_the_gate_leaves_what_declares_no_version_of_the_store() -> None:
    exempt = {
        key.partition(".")[0]: (
            f"class {key.split('.')[1]}:\n    {key.split('.')[2]}: Literal[3] = 3\n"
        )
        for key in _NOT_IN_THE_STORE
    }
    sources = exempt | {
        "things": _THING,
        "catalog": (
            "CATALOG_SCHEMA = 8\n"
            "_TABLES_SCHEMA: Final[tuple[str, ...]] = _A + _B\n"
            "class State:\n    name: str\n"
        ),
        "gh": 'GITHUB_API_VERSION: Final = "2022-11-28"\n',
        "kept": (
            "REPO_THING_SCHEMA_VERSION: Final = provider_format.REPO_THING_SCHEMA_VERSION\n"
            "class Payload:\n"
            "    schema_version: Literal[1] = REPO_THING_SCHEMA_VERSION\n"
            "class Record:\n"
            "    schema_version: int\n"
            "    def read(self, version: int) -> None: ...\n"
        ),
    }
    assert undeclared_versions(sources, _INPUTS) == []


# ── The id ──────────────────────────────────────────────────────


def _defining_modules() -> dict[str, str]:
    """Where each version constant among the inputs is written as a number."""

    return {
        name: module
        for module, source in _plugin_sources().items()
        for name, value, _annotation in _constants(ast.parse(source))
        if _whole_number(value) is not None
    }


@pytest.mark.parametrize("name", sorted(provider_format.format_inputs()["versions"]))  # pyright: ignore[reportArgumentType, reportCallIssue]
def test_the_fingerprint_follows_each_version_where_it_is_defined(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Raising a version in the module that defines it moves the id, with no other edit."""

    before = provider_format.format_fingerprint()
    module = importlib.import_module(f"{PACKAGE}.{_defining_modules()[name]}")
    monkeypatch.setattr(module, name, getattr(module, name) + 1)
    assert provider_format.format_fingerprint() != before


@pytest.mark.parametrize("key", sorted(provider_format.PAYLOAD_VERSIONS))
def test_the_fingerprint_follows_each_payload_version(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    before = provider_format.format_fingerprint()
    raised = tuple(version + 1 for version in provider_format.PAYLOAD_VERSIONS[key])
    monkeypatch.setattr(
        provider_format, "PAYLOAD_VERSIONS", {**provider_format.PAYLOAD_VERSIONS, key: raised}
    )
    assert provider_format.format_fingerprint() != before


def test_the_fingerprint_follows_the_catalogs_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two builds with one schema number and different tables do not share a store."""

    before = provider_format.format_fingerprint()
    index = ("index", "pulls_extra", "pulls", "CREATE INDEX pulls_extra ON pulls(state)")
    monkeypatch.setattr(pull_catalog, "_SCHEMA", (*pull_catalog.catalog_shape(), index))
    assert provider_format.format_fingerprint() != before


def test_the_fingerprint_follows_the_models_shapes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two builds with one set of versions and a model that differs do not share a store."""

    before = provider_format.format_fingerprint()
    monkeypatch.setattr(provider_format, "PROVIDER_SHAPES", "f" * 64)
    assert provider_format.format_fingerprint() != before


def _leaves(value: object) -> Iterator[object]:
    if isinstance(value, dict):
        for key, inner in value.items():  # pyright: ignore[reportUnknownVariableType]
            yield key
            yield from _leaves(inner)
    elif isinstance(value, list):
        for inner in value:  # pyright: ignore[reportUnknownVariableType]
            yield from _leaves(inner)
    else:
        yield value


def test_every_input_of_the_id_is_text_or_a_whole_number_this_repository_spells() -> None:
    """An input a dependency renders would move a reader's store when it was upgraded.

    The versions and the shapes digest are literals by their gates. The catalog's rows
    are checked here: each name and each statement is a string the catalog's source, or
    the blob pointers', spells, and none is read back from SQLite.
    """

    inputs = provider_format.format_inputs()
    assert {type(leaf) for leaf in _leaves(inputs)} <= {str, int, type(None)}

    spelled = {
        node.value
        for module in (pull_catalog, provider_blobs)
        for node in ast.walk(ast.parse(inspect.getsource(module)))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    rows: list[list[str | None]] = inputs["catalog"]  # pyright: ignore[reportAssignmentType]
    assert rows and {text for row in rows for text in row if text is not None} <= spelled


def test_the_id_does_not_follow_how_a_dependency_renders_a_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An install is not locked, so the same Metabrowser runs over many Pydantic releases.

    Under one that words every JSON Schema differently, the id is the one it was.
    """

    before = provider_format.format_fingerprint(), provider_format.format_inputs()

    def reworded(self: GenerateJsonSchema, *_args: object, **_kwargs: object) -> dict[str, Any]:
        return {"title": "As another release words it", "type": "object"}

    monkeypatch.setattr(GenerateJsonSchema, "generate", reworded)
    for model in (pull_catalog.CatalogState, pull_list.PullListRow, pull_status.PullStatus):
        assert model.model_json_schema() == TypeAdapter(model).json_schema() == reworded(None)  # pyright: ignore[reportArgumentType]
    assert (provider_format.format_fingerprint(), provider_format.format_inputs()) == before


@pytest.mark.parametrize("seed", ["0", "1", "random"])
def test_the_id_is_the_same_in_every_process(seed: str) -> None:
    """A store's name cannot depend on a process's hash seed, or no two would share it."""

    script = f"from {provider_format.__name__} import format_id; print(format_id())"
    result = subprocess.run(
        [sys.executable, "-c", script],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONHASHSEED": seed},
    )
    assert result.stdout.strip() == provider_format.format_id()


def test_the_id_names_a_directory_and_core_refuses_one_that_does_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert is_entry_name(provider_format.format_id())
    assert providers.provider_store_format() == provider_format.format_id()
    for unusable in ("", "Github-C8", "github/c8", "..", "g" * 65):
        monkeypatch.setattr(provider_format, "format_id", lambda found=unusable: found)
        with pytest.raises(ValueError, match="not an entry name"):
            providers.provider_store_format()


def test_an_id_loads_no_more_of_the_plugin_than_the_catalog_does() -> None:
    """``metab doctor`` and ``metab cache`` spell a provider path with the catalog loaded.

    The path helpers are imported by every command, so importing them loads none of the
    plugin, and asking for an id loads the catalog and this module only.
    """

    script = (
        "import sys\n"
        "import metabrowser.cache.paths\n"
        f"assert not [m for m in sys.modules if m.startswith({PACKAGE!r})], 'at import'\n"
        f"import {pull_catalog.__name__}\n"
        "before = set(sys.modules)\n"
        "metabrowser.cache.paths.source_pulls_directory('octo-demo-0123456789a')\n"
        "print(sorted(m for m in set(sys.modules) - before if m.startswith('metabrowser')))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], check=True, capture_output=True, text=True
    )
    assert result.stdout.strip() == str([provider_format.__name__])
