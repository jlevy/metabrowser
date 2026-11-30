"""The fdu provider over a tree with a directory it cannot read, reported as JSON.

``tests/test_fdu_provider.py`` runs this in a child process because the directory must
really be unreadable: as root, which bypasses file permissions, the child runs under
``setpriv`` without the two capabilities that do it. It prints one JSON object of what
the provider reported for each watch mode::

    python -m tests.fdu_unreadable_scenario <work directory>
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Final, Literal, cast

from metabrowser.inventory_engine.contract import (
    DiagnosticsProjection,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    EntryProjection,
    EntryQuery,
    EntryType,
    InventoryConfig,
    InventoryHandle,
    LifecyclePhase,
    ReadRequest,
    ReadResult,
    RefreshObservation,
    RefreshRequest,
    RollupQuery,
)
from metabrowser.inventory_engine.coordinator import discovery_ended
from metabrowser.inventory_engine.factory import create_inventory_backend
from metabrowser.inventory_engine.selection import InventoryProvider

LOCKED: Final = "locked"
type WatchMode = Literal["auto", "off"]
WATCH_MODES: Final[tuple[WatchMode, ...]] = ("auto", "off")


def permissions_bind(work: Path) -> bool:
    """Whether this process is refused a directory with no permissions, as a user is."""

    probe = work / "bypass-probe"
    probe.mkdir(parents=True, exist_ok=True)
    probe.chmod(0)
    try:
        os.listdir(probe)
    except PermissionError:
        return True
    else:
        return False
    finally:
        probe.chmod(0o700)


def build(root: Path) -> Path:
    (root / "ok").mkdir(parents=True)
    (root / "ok" / "a.txt").write_text("a", encoding="utf-8")
    (root / "b.md").write_text("b", encoding="utf-8")
    locked = root / LOCKED
    locked.mkdir()
    (locked / "secret.txt").write_text("s", encoding="utf-8")
    locked.chmod(0)
    return locked


async def settled(handle: InventoryHandle) -> ReadResult:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        result = await handle.read(ReadRequest())
        if result.state.phase not in {LifecyclePhase.OPENING, LifecyclePhase.DISCOVERING}:
            return result
        await asyncio.sleep(0.01)
    raise SystemExit("the fdu provider did not settle")


async def report(root: Path, watch_mode: WatchMode) -> dict[str, Any]:
    backend = create_inventory_backend(InventoryProvider.FDU)
    handle = await backend.open(root, InventoryConfig(watch_mode=watch_mode))
    try:
        await settled(handle)
        read = await handle.read(
            ReadRequest(
                queries=(
                    DiagnosticsQuery(query_id="diagnostics"),
                    EntryQuery(query_id="locked", path=LOCKED),
                    EntryQuery(query_id="below", path=f"{LOCKED}/secret.txt"),
                    DirectoryQuery(query_id="root", max_depth=1),
                    RollupQuery(query_id="rollup"),
                )
            )
        )
        diagnostics = read.projection("diagnostics")
        locked = read.projection("locked")
        below = read.projection("below")
        listing = read.projection("root")
        assert isinstance(diagnostics, DiagnosticsProjection)
        assert isinstance(locked, EntryProjection) and locked.entry is not None
        assert isinstance(below, EntryProjection)
        assert isinstance(listing, DirectoryProjection)
        (root / "ok" / "new.txt").write_text("n", encoding="utf-8")
        receipt = await handle.refresh(
            RefreshRequest(observations=(RefreshObservation(path="ok/new.txt"),))
        )
        state = read.state
        return {
            "phase": state.phase.value,
            "coverage": [
                state.coverage.complete,
                state.coverage.reason and state.coverage.reason.value,
            ],
            "freshness": state.freshness.value,
            "issues": [[issue.code.value, issue.path] for issue in state.issues],
            "discovery_ended": discovery_ended(state),
            "watch": [
                diagnostics.payload.watch_mode,
                diagnostics.payload.watch_state,
                diagnostics.payload.watch_reason,
            ],
            "locked_empty": locked.entry.empty,
            "below": below.presence.value,
            "listing": {
                entry.path: entry.empty
                for entry in listing.entries
                if entry.type is EntryType.DIRECTORY
            },
            "rollup": type(read.projection("rollup")).__name__,
            "refreshed": list(receipt.accepted_paths),
            "compositions": cast("Any", handle).compositions(),
        }
    finally:
        await handle.close()


async def main(work: Path) -> dict[str, Any]:
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    out: dict[str, Any] = {"permissions_bind": permissions_bind(work)}
    for watch_mode in WATCH_MODES:
        root = work / watch_mode
        locked = build(root)
        try:
            out[watch_mode] = await report(root, watch_mode)
        finally:
            locked.chmod(0o700)
    return out


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main(Path(sys.argv[1])))))
