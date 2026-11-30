"""Golden transcript: the inventory's three typed outcomes through ``metab --api`` and ``--walk``.

A version that keeps moving past every bounded assembly attempt cannot be produced from
a tryscript subprocess: nothing a fixture writes holds the inventory moving for exactly
the length of one request, and the application has no switch that would, nor should
it. Nor can a provider failure, or one that outlasts the recovery budget. So this
transcript runs ``metab`` in process, as the other ``.txt`` goldens do, with the selected
provider behind `tests/perturbed_provider.py`: its ``unavailable`` perturbation fails the
reads each consumer assembles from (``inventory_version_moved``), a fault seam fails one
read (``inventory_provider_failed``, `serve_provider_failure`), and others hold a root
while it is being reopened (`serve_recovering_root`) or fail it past its recovery budget
(``inventory_unavailable``, `serve_failed_root`), whose index routes still report it.
What it pins is everything a caller sees: each route's status
and body, and the command-line error and exit status. `tests/test_inventory_moved.py`
asserts the ``Retry-After`` header, which ``--api`` does not print, and the event
stream's resync.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest

from metabrowser.inventory_engine.contract import QueryKind, ReadRequest
from tests.golden_harness import block, check_golden, normalize_console, run_metab
from tests.perturbed_provider import reads_asking_for
from tests.test_inventory_moved import (
    build_moved_fixture,
    route_catalog,
    serve_provider_failure,
    serve_unavailable,
)
from tests.test_inventory_recovery import serve_failed_root, serve_recovering_root

_ROUTES = (
    "/api/tree?depth=2",
    "/api/tree?group_by=type&depth=2",
    "/api/catalog",
    "/api/rollup?path=&depth=0",
)

# A root the supervisor is reopening reads as an active scan with a transient
# `provider_failure` issue, and one left failed as failed, with a lasting one (D14).
_RECOVERING_ROOT_ROUTES = (
    "/api/index/progress",
    "/api/capabilities",
)
_FAILED_ROOT_ROUTES = (
    "/api/index/progress",
    "/api/index/meta",
    "/api/capabilities",
)

_TREES = reads_asking_for(QueryKind.DIRECTORY, QueryKind.GROUPED_TREE, QueryKind.ROLLUP)
_CATALOG = reads_asking_for(QueryKind.CATALOG, matching=route_catalog)


def _unavailable(request: ReadRequest) -> bool:
    return _TREES(request) or _CATALOG(request)


# What the host was asked to serve, and where that was chosen, follow whatever chose the
# provider: the variable in a lane that sets one, and otherwise the default. They are
# matched as the tryscripts match them (`devtools/golden_fixup.py`), while the
# provider's own name is renamed (`serve_failed_root`).
_SELECTION = (
    (re.compile(r'("provider_requested": ")[a-z][a-z0-9_-]*(")'), r"\1[PROVIDER]\2"),
    (re.compile(r'("provider_source": ")[a-z]+(")'), r"\1[..]\2"),
)


def _any_selection(text: str) -> str:
    for pattern, replacement in _SELECTION:
        text = pattern.sub(replacement, text)
    return text


@contextmanager
def _quiet_logs() -> Generator[None]:
    """Silence the package's log, which the server configures once, at import.

    Recovery logs each failure it meets with its traceback, which names this checkout's
    paths and line numbers; the transcript pins what a caller is told.
    """

    logger = logging.getLogger("metabrowser")
    previous = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        yield
    finally:
        logger.setLevel(previous)


def _blocks(
    root: Path, tmp_path: Path, commands: Sequence[tuple[str, ...]], *, exit_code: int
) -> list[str]:
    blocks: list[str] = []
    for arguments in commands:
        result = run_metab([str(root), *arguments])
        assert result.exit_code == exit_code, result.stdout + result.stderr
        shown = " ".join(f"'{argument}'" if "?" in argument else argument for argument in arguments)
        blocks.append(
            block(
                f"metab <ROOT>/{root.name} {shown}",
                result.exit_code,
                _any_selection(normalize_console(result.stdout, tmp_path)),
                normalize_console(result.stderr, tmp_path),
            )
        )
    return blocks


def test_golden_inventory_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("METABROWSER_PLUGINS_DIRS", raising=False)
    monkeypatch.delenv("METABROWSER_LOG_LEVEL", raising=False)
    with monkeypatch.context() as moved:
        root = build_moved_fixture(tmp_path / "movedroot")
        serve_unavailable(moved, _unavailable)
        blocks = _blocks(
            root,
            tmp_path,
            [*(("--api", route) for route in _ROUTES), ("--walk", "--format", "json")],
            exit_code=1,
        )
    with monkeypatch.context() as failing, _quiet_logs():
        root = build_moved_fixture(tmp_path / "failingroot")
        serve_provider_failure(failing, QueryKind.DIRECTORY)
        blocks += _blocks(
            root,
            tmp_path,
            [("--api", "/api/tree?depth=2"), ("--walk", "--format", "json")],
            exit_code=1,
        )
    with monkeypatch.context() as recovering, _quiet_logs():
        root = build_moved_fixture(tmp_path / "recoveringroot")
        serve_recovering_root(recovering)
        blocks += _blocks(
            root, tmp_path, [("--api", route) for route in _RECOVERING_ROOT_ROUTES], exit_code=0
        )
    with monkeypatch.context() as failed, _quiet_logs():
        root = build_moved_fixture(tmp_path / "failedroot")
        serve_failed_root(failed)
        blocks += _blocks(
            root, tmp_path, [("--api", route) for route in _FAILED_ROOT_ROUTES], exit_code=0
        )
        blocks += _blocks(root, tmp_path, [("--api", "/api/tree?depth=2")], exit_code=1)
    check_golden("cli-api-inventory-moved.txt", "\n".join(blocks))
