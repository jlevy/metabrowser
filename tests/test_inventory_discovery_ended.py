"""The host tells "complete with issues" from "still discovering" (decision D1's host half).

A provider that cannot read a directory leaves coverage partial with reason
`inaccessible` and names the hole as an issue (D1). Discovery has still ended, and the
status routes must say so, or a progress poll that waits for `complete` never stops.
The Python provider never reports `inaccessible`, so these tests wrap it in a backend
that rewrites the state it reports and leaves everything else its own.
"""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import AsyncGenerator
from dataclasses import replace
from pathlib import Path
from typing import Final

from metabrowser.events_route import _read_index_meta, _read_index_progress
from metabrowser.inventory_engine.contract import (
    ChangeBatch,
    ChangeCursor,
    Coverage,
    CoverageReason,
    Freshness,
    IndexState,
    InventoryBackend,
    InventoryConfig,
    InventoryHandle,
    InventoryIssue,
    IssueCode,
    LifecyclePhase,
    PriorityRequest,
    ReadRequest,
    ReadResult,
    RefreshReceipt,
    RefreshRequest,
    SourceKind,
)
from metabrowser.inventory_engine.coordinator import DISCOVERY_PHASES, discovery_ended
from tests.inventory_harness import inventory_harness

_CONFIG: Final = InventoryConfig(watch_mode="off")
_HOLE: Final = InventoryIssue(
    code=IssueCode.PERMISSION, detail="permission denied", path="locked", transient=False
)


def _with_hole(state: IndexState, *, phase: LifecyclePhase | None) -> IndexState:
    """*state* as a provider reports it that could not read `locked`."""

    return replace(
        state,
        phase=phase or state.phase,
        coverage=Coverage(complete=False, reason=CoverageReason.INACCESSIBLE),
        issues=(*state.issues, _HOLE),
    )


class _HoleHandle:
    def __init__(self, inner: InventoryHandle, phase: LifecyclePhase | None) -> None:
        self._inner = inner
        self._phase = phase

    async def read(self, request: ReadRequest) -> ReadResult:
        result = await self._inner.read(request)
        return replace(result, state=_with_hole(result.state, phase=self._phase))

    def changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch, None]:
        return self._changes(after=after)

    async def _changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch, None]:
        async for batch in self._inner.changes(after=after):
            yield replace(batch, state=_with_hole(batch.state, phase=self._phase))

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        return await self._inner.refresh(request)

    async def prioritize(self, request: PriorityRequest) -> None:
        await self._inner.prioritize(request)

    async def close(self) -> None:
        await self._inner.close()


class _HoleBackend:
    """Every state the wrapped provider reports, with an unreadable directory; and in
    *phase*, when given, rather than the provider's own."""

    def __init__(self, inner: InventoryBackend, phase: LifecyclePhase | None) -> None:
        self._inner = inner
        self._phase = phase

    async def open(self, root: Path, config: InventoryConfig) -> InventoryHandle:
        return _HoleHandle(await self._inner.open(root, config), self._phase)


def test_a_settled_root_with_an_unreadable_directory_reads_as_done(tmp_path: Path) -> None:
    (tmp_path / "readable.txt").write_text("one", encoding="utf-8")

    async def run() -> None:
        async with inventory_harness(
            tmp_path, config=_CONFIG, wrap=lambda inner: _HoleBackend(inner, None)
        ) as harness:
            progress, _session = await _read_index_progress(harness.runtime)
            meta, _etag = await _read_index_meta(harness.runtime)
        for envelope in (progress, meta):
            assert (envelope.status, envelope.complete, envelope.truncated) == (
                "done",
                True,
                False,
            )
            assert [issue["code"] for issue in envelope.issues] == ["permission"]
        assert not progress.active

    asyncio.run(run())


def test_a_root_still_discovering_with_an_unreadable_directory_reads_as_scanning(
    tmp_path: Path,
) -> None:
    (tmp_path / "readable.txt").write_text("one", encoding="utf-8")

    async def run() -> None:
        async with inventory_harness(
            tmp_path,
            config=_CONFIG,
            settle=False,
            wrap=lambda inner: _HoleBackend(inner, LifecyclePhase.DISCOVERING),
        ) as harness:
            progress, _session = await _read_index_progress(harness.runtime)
            meta, _etag = await _read_index_meta(harness.runtime)
        for envelope in (progress, meta):
            assert (envelope.status, envelope.complete) == ("scanning", False)
        assert progress.active

    asyncio.run(run())


def test_only_complete_coverage_or_a_settled_hole_ends_discovery() -> None:
    """Complete coverage has ended in any phase a provider reports it; partial coverage
    has ended only outside discovery and only for an unreadable or vanished directory,
    never for a budget stop, a cancellation, or a failure, which have answers of their
    own."""

    for phase, reason in itertools.product(LifecyclePhase, (None, *CoverageReason)):
        state = IndexState(
            phase=phase,
            coverage=Coverage(complete=reason is None, reason=reason),
            freshness=Freshness.FRESH,
            source=SourceKind.SCANNED,
        )
        settled_hole = reason is CoverageReason.INACCESSIBLE and phase not in DISCOVERY_PHASES
        assert discovery_ended(state) is (reason is None or settled_hole), (phase, reason)
