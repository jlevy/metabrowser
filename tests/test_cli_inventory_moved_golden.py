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
route's 503 status and body, the command-line error and exit status, and the traceback
an unavailable inventory leaves on stderr, its frames elided (`_elide_frames`).
``/api/rollup`` is the route that falls back from its pinned read to an unpinned one, so
its block is the fallback failing too. `tests/test_inventory_outcome.py` asserts the
``Retry-After`` header, which ``--api`` does not print, and the event stream's resync.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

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

_FRAMES: Final = re.compile(
    r"^(Traceback \(most recent call last\):\n)(?:[ \t].*\n)+", re.MULTILINE
)


def _elide_frames(text: str) -> str:
    """*text* with each traceback's frames elided, and the exception line under them kept.

    The frames name this checkout's paths and this interpreter's lines and markers; the
    exception line is what a reader of the log needs and what the transcript pins.
    """

    return _FRAMES.sub(r"\1  <frames>\n", text)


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
            ("--api", "/api/tree?depth=2"),
            ("--api", "/api/catalog"),
            ("--api", "/api/rollup"),
            ("--walk", "--format", "json"),
        ),
    ),
    (
        "closedroot",
        _CLOSED,
        (
            ("--api", "/api/file?path=docs"),
            ("--show", "docs"),
            ("--api", "/api/recent"),
            ("--walk", "--format", "json"),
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
            result = run_metab([str(root), *arguments])
            assert result.exit_code == 1, result.stdout + result.stderr
            shown = " ".join(quoted(argument) for argument in arguments)
            blocks.append(
                block(
                    f"metab <ROOT>/{name} {shown}",
                    result.exit_code,
                    normalize_console(result.stdout, tmp_path),
                    _elide_frames(normalize_console(result.stderr, tmp_path)),
                )
            )
    check_golden("cli-api-inventory-moved.txt", "\n".join(blocks))
