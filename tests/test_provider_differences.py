"""The expected-difference list (``tests/provider_differences.py``) names real tests and
beads, and marks them only where their provider is selected."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import pytest

from devtools.inventory_digest import ROUTES
from metabrowser.inventory_engine.selection import INVENTORY_PROVIDER_ENV, InventoryProvider
from tests import provider_differences
from tests.fdu_digest_corpora import CORPORA
from tests.provider_differences import DIGEST_DIFFERENCES, EXPECTED_DIFFERENCES
from tests.provider_lane import PYTHON_PROVIDER_MARKER

ROOT: Final = Path(__file__).resolve().parents[1]
BEAD: Final = re.compile(r"mb-[0-9a-z]{4}")


def _functions(module: Path) -> dict[str, ast.FunctionDef]:
    tree = ast.parse(module.read_text(encoding="utf-8"))
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def _python_provider(module: Path, function: ast.FunctionDef) -> bool:
    """Whether *function*, or its whole module, is marked ``python_provider``."""

    tree = ast.parse(module.read_text(encoding="utf-8"))
    marks = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "pytestmark" for target in node.targets
        )
    ]
    return any(
        isinstance(node, ast.Attribute) and node.attr == PYTHON_PROVIDER_MARKER
        for mark in (*function.decorator_list, *marks)
        for node in ast.walk(mark)
    )


def test_every_expected_difference_is_a_test_that_exists_with_its_bead() -> None:
    for provider, entries in EXPECTED_DIFFERENCES.items():
        assert provider is not InventoryProvider.PYTHON, "the reference has no differences"
        tests = [entry.test for entry in entries]
        assert len(set(tests)) == len(tests), provider
        for entry in entries:
            module, separator, function = entry.test.partition("::")
            assert separator and module.startswith("tests/test_"), entry.test
            assert function.startswith("test_") and "[" not in function, entry.test
            found = _functions(ROOT / module).get(function)
            assert found is not None, entry.test
            # Served the Python provider whatever the run selects, it cannot differ.
            assert not _python_provider(ROOT / module, found), entry.test
            assert BEAD.fullmatch(entry.bead), entry
            assert entry.reason, entry


def test_every_digest_difference_names_a_corpus_routes_and_its_bead() -> None:
    for entries in DIGEST_DIFFERENCES.values():
        corpora = [entry.corpus for entry in entries]
        assert len(set(corpora)) == len(corpora)
        for entry in entries:
            assert entry.corpus in CORPORA, entry.corpus
            assert entry.routes and entry.routes <= set(ROUTES), entry.corpus
            assert BEAD.fullmatch(entry.bead), entry
            assert entry.reason, entry


@dataclass
class _Item:
    nodeid: str
    markers: list[pytest.MarkDecorator] = field(default_factory=list)

    def add_marker(self, marker: pytest.MarkDecorator) -> None:
        self.markers.append(marker)

    def get_closest_marker(self, name: str) -> pytest.Mark | None:
        return next((marker.mark for marker in self.markers if marker.mark.name == name), None)


@pytest.mark.parametrize("selected", ["", "python", "fdu", " FDU "])
def test_a_difference_is_a_strict_expected_failure_only_where_its_provider_serves(
    monkeypatch: pytest.MonkeyPatch, selected: str
) -> None:
    (entry, *_rest) = EXPECTED_DIFFERENCES[InventoryProvider.FDU]
    listed = _Item(f"{entry.test}[fdu-renamed]")
    other = _Item(f"{entry.test}_too")
    served_python = _Item(entry.test, [pytest.mark.python_provider("an internal")])
    monkeypatch.setenv(INVENTORY_PROVIDER_ENV, selected)
    provider_differences.pytest_collection_modifyitems(
        [listed, other, served_python]  # type: ignore[list-item]
    )
    assert other.markers == []
    assert [marker.mark.name for marker in served_python.markers] == [PYTHON_PROVIDER_MARKER]
    if selected.strip().lower() != InventoryProvider.FDU.value:
        assert listed.markers == []
        return
    (marker,) = listed.markers
    assert marker.mark.name == "xfail" and marker.mark.kwargs["strict"] is True
    assert entry.bead in marker.mark.kwargs["reason"]
