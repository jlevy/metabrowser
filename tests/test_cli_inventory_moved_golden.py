"""Golden transcript: the inventory outcomes through ``metab --api`` and ``--walk``.

A version that keeps moving past every bounded assembly attempt cannot be produced from
a tryscript subprocess: nothing a fixture writes holds the inventory moving for exactly
the length of one request, and the application has no switch that would, nor should
it. Nor can a fixture close a served inventory under a running request. So this
transcript runs ``metab`` in process, as the other ``.txt`` goldens do, with the selected
provider behind `tests/test_inventory_outcome.py`'s `FaultingBackend`, which fails the
reads each consumer makes. What it pins is everything a caller sees of both outcomes:
each route's 503 status and body, and the command-line error and exit status.
`tests/test_inventory_outcome.py` asserts the ``Retry-After`` header, which ``--api`` does
not print, and the event stream's resync.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from metabrowser.inventory_engine.contract import (
    InventoryContractError,
    QueryKind,
    ReadRequest,
)
from tests.golden_harness import block, check_golden, normalize_console, quoted, run_metab
from tests.test_inventory_outcome import (
    build_moved_fixture,
    closed,
    moved,
    reads_asking_for,
    route_catalog,
    serve_faulting,
)

_TREE = moved(reads_asking_for(QueryKind.DIRECTORY))
_CATALOG = moved(reads_asking_for(QueryKind.CATALOG, matching=route_catalog))
_FOLDER = closed(reads_asking_for(QueryKind.ENTRY))


def _fault(request: ReadRequest) -> InventoryContractError | None:
    return _TREE(request) or _CATALOG(request) or _FOLDER(request)


def test_golden_inventory_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("METABROWSER_PLUGINS_DIRS", raising=False)
    monkeypatch.delenv("METABROWSER_LOG_LEVEL", raising=False)
    root = build_moved_fixture(tmp_path / "movedroot")
    serve_faulting(monkeypatch, _fault)
    commands = [
        ("--api", "/api/tree?depth=2"),
        ("--api", "/api/catalog"),
        ("--api", "/api/file?path=docs"),
        ("--walk", "--format", "json"),
    ]
    blocks: list[str] = []
    for arguments in commands:
        result = run_metab([str(root), *arguments])
        assert result.exit_code == 1, result.stdout + result.stderr
        shown = " ".join(quoted(argument) for argument in arguments)
        blocks.append(
            block(
                f"metab <ROOT>/movedroot {shown}",
                result.exit_code,
                normalize_console(result.stdout, tmp_path),
                normalize_console(result.stderr, tmp_path),
            )
        )
    check_golden("cli-api-inventory-moved.txt", "\n".join(blocks))
