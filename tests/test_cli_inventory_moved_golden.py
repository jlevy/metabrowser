"""Golden transcript: the inventory outcomes through ``metab --api``, ``--show``, ``--walk``.

A version that keeps moving past every bounded assembly attempt cannot be produced from
a tryscript subprocess: nothing a fixture writes holds the inventory moving for exactly
the length of one request, and the application has no switch that would, nor should
it. Nor can a fixture close a served inventory under a running request. So this
transcript runs ``metab`` in process, as the other ``.txt`` goldens do, with the selected
provider behind `tests/test_inventory_outcome.py`'s `FaultingBackend`, which fails the
reads each consumer makes. Each root names its fault: every command on ``movedroot``
finds the version moved on each read it makes, and every command on ``closedroot`` finds
the inventory closed. What it pins is everything a caller sees of both outcomes: each
route's 503 status and body, and the command-line error and exit status. No traceback
reaches stderr: a command shows the server's warning for an unavailable inventory as its
line (`command_console` in ``cli/common.py``). `run_metab` removes log lines, which are
not the console contract, so the rule that line follows is pinned in
`tests/test_cli_asgi_client.py` instead.
``/api/rollup`` is the route that falls back from its pinned read to an unpinned one, so
its block is the fallback failing too. `tests/test_inventory_outcome.py` asserts the
``Retry-After`` header, which ``--api`` does not print, and the event stream's resync.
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
    ReadFault,
    build_moved_fixture,
    closed,
    moved,
    reads_asking_for,
    route_catalog,
    serve_faulting,
)


def _any(*faults: ReadFault) -> ReadFault:
    """The first fault of *faults* that names a read, so one root can fail several."""

    def fault(request: ReadRequest) -> InventoryContractError | None:
        return next((error for each in faults if (error := each(request)) is not None), None)

    return fault


_MOVED = _any(
    moved(reads_asking_for(QueryKind.DIRECTORY)),
    moved(reads_asking_for(QueryKind.CATALOG, matching=route_catalog)),
    moved(reads_asking_for(QueryKind.ROLLUP)),
)
_CLOSED = _any(
    closed(reads_asking_for(QueryKind.DIRECTORY)),
    closed(reads_asking_for(QueryKind.ENTRY)),
    closed(reads_asking_for(QueryKind.RECENT)),
)

_RUNS: tuple[tuple[str, ReadFault, tuple[tuple[str, ...], ...]], ...] = (
    (
        "movedroot",
        _MOVED,
        (
            ("api", "/api/tree?depth=2", "-C", "{root}"),
            ("api", "/api/catalog", "-C", "{root}"),
            ("api", "/api/rollup", "-C", "{root}"),
            ("walk", "{root}", "--json"),
        ),
    ),
    (
        "closedroot",
        _CLOSED,
        (
            ("api", "/api/file?path=docs", "-C", "{root}"),
            ("show", "docs", "-C", "{root}"),
            ("api", "/api/recent", "-C", "{root}"),
            ("walk", "{root}", "--json"),
        ),
    ),
)


def test_golden_inventory_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("METABROWSER_PLUGINS_DIRS", raising=False)
    monkeypatch.delenv("METABROWSER_LOG_LEVEL", raising=False)
    switch = serve_faulting(monkeypatch)
    blocks: list[str] = []
    for name, fault, commands in _RUNS:
        root = build_moved_fixture(tmp_path / name)
        switch.fault = fault
        for arguments in commands:
            argv = [argument.format(root=str(root)) for argument in arguments]
            result = run_metab(argv)
            assert result.exit_code == 1, result.stdout + result.stderr
            shown = " ".join(
                quoted(argument.format(root=f"<ROOT>/{name}")) for argument in arguments
            )
            blocks.append(
                block(
                    f"metab {shown}",
                    result.exit_code,
                    normalize_console(result.stdout, tmp_path),
                    normalize_console(result.stderr, tmp_path),
                )
            )
    check_golden("cli-api-inventory-moved.txt", "\n".join(blocks))
