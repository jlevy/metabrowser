"""The observer is reported in a vocabulary the contract owns, and read only in it.

`ProviderDiagnostics` carries a provider's observer as `WatchState` and `WatchMode`, and
the provider's own words only in `watch_reason`; the host reads the typed fields alone,
and `/api/capabilities` says ``events.stream`` is ``off`` whenever nothing observes the
served root (The Observer in the Contract's Words, in
``docs/project/architecture/arch-inventory-provider.md``).
"""

from __future__ import annotations

import ast
import asyncio
import itertools
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from metabrowser import events_route, server
from metabrowser.cli.asgi_client import InProcessClient, wait_for_index
from metabrowser.events_route import _event_stream_status
from metabrowser.inventory_engine.contract import (
    BoundaryMetrics,
    ProviderDiagnostics,
    WatchMode,
    WatchState,
    WorkCounters,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _diagnostics(watch_mode: object, watch_state: object) -> ProviderDiagnostics:
    return ProviderDiagnostics(
        provider="any",
        contract="inventory-provider-v1",
        files_indexed=0,
        directories_indexed=1,
        watch_mode=cast(Any, watch_mode),
        watch_state=cast(Any, watch_state),
        watch_reason="the provider's own words",
        read_requests=0,
        cumulative_work=WorkCounters(),
        cumulative_metrics=BoundaryMetrics(),
    )


# The two combinations a host could misread: a running observer with no mode, and one
# that is off with a mode.
_REFUSED = {(WatchState.RUNNING, WatchMode.NONE)} | {
    (WatchState.OFF, mode) for mode in WatchMode if mode is not WatchMode.NONE
}
# Every observer the contract can describe.
_OBSERVERS = tuple(
    (state, mode)
    for state, mode in itertools.product(WatchState, WatchMode)
    if (state, mode) not in _REFUSED
)


def test_diagnostics_report_the_observer_only_in_the_contract_vocabulary() -> None:
    """A provider's own word is refused even where it spells a member, and the two
    combinations a host could misread cannot be built; every other combination can."""

    with pytest.raises(TypeError, match="WatchMode"):
        _diagnostics("native", WatchState.RUNNING)
    with pytest.raises(TypeError, match="WatchState"):
        _diagnostics(WatchMode.NATIVE, "running")
    for state, mode in _REFUSED:
        with pytest.raises(ValueError, match="observer"):
            _diagnostics(mode, state)
    for state, mode in _OBSERVERS:
        assert _diagnostics(mode, state).watch_state is state


@pytest.mark.parametrize("complete", [True, False], ids=["complete", "discovering"])
@pytest.mark.parametrize(("state", "mode"), _OBSERVERS, ids=str)
def test_the_event_stream_is_off_exactly_when_nothing_observes_the_root(
    state: WatchState, mode: WatchMode, complete: bool
) -> None:
    """``events.stream`` never claims a delivery nothing makes: it is ``off`` whenever
    the observer is off or has failed, and ``live`` only for a complete index a native
    observer keeps running; otherwise changes arrive late or the client polls progress."""

    stream, reason = _event_stream_status(complete=complete, watch_state=state, watch_mode=mode)

    assert (stream == "off") == (state in {WatchState.OFF, WatchState.FAILED})
    assert (stream == "live") == (
        complete and state is WatchState.RUNNING and mode is WatchMode.NATIVE
    )
    assert reason


def test_capabilities_say_nothing_observes_a_root_whose_observer_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A root with no watcher reports mode ``none`` and the stream ``off``, where it
    claimed ``polling`` though nothing polled."""

    (tmp_path / "README.md").write_text("# Off\n")
    real = events_route.default_inventory_config
    monkeypatch.setattr(
        events_route, "default_inventory_config", lambda: replace(real(), watch_mode="off")
    )

    async def run() -> dict[str, Any]:
        async with InProcessClient(server.app, label="watch-off") as client:
            settled = await wait_for_index(client)
            assert settled.completed, settled.detail
            response = await client.get("/api/capabilities")
            assert response.status_code == 200, response.text()
            return response.json()

    server._set_root_dir(tmp_path)
    body = asyncio.run(run())
    (backend,) = body["backends"]
    assert (backend["state"], backend["mode"]) == (WatchState.OFF.value, WatchMode.NONE.value)
    assert body["events"]["stream"] == "off"
    assert body["events"]["reason"]


# Attributes that carry a provider's observer; outside a provider, a comparison of one with
# a string literal reads a provider's own word, and `watch_reason` is never compared.
_WATCH_ATTRIBUTES = frozenset({"watch_mode", "watch_state", "watch_reason"})
# The providers and their watcher, which speak their own words, and the contract, whose
# `InventoryConfig.watch_mode` is a configured choice rather than a report.
_PROVIDER_SOURCES = (
    REPO_ROOT / "src/metabrowser/inventory_engine/providers",
    REPO_ROOT / "src/metabrowser/watch_backends.py",
    REPO_ROOT / "src/metabrowser/inventory_engine/contract.py",
)


def _compares_provider_words(node: ast.Compare) -> bool:
    operands = (node.left, *node.comparators)
    reads = [
        operand.attr
        for operand in operands
        if isinstance(operand, ast.Attribute) and operand.attr in _WATCH_ATTRIBUTES
    ]
    literal = any(
        isinstance(operand, ast.Constant | ast.Set | ast.Tuple | ast.List) for operand in operands
    )
    return bool(reads) and ("watch_reason" in reads or literal)


def test_the_host_reads_the_observer_through_the_contract_vocabulary_alone() -> None:
    """Outside the providers, nothing compares an observer field with a provider's words:
    the typed fields are compared with their members, and `watch_reason` is only shown.

    A `WatchState` equals the string that spells it, so only this check keeps a host
    comparison from reading a provider's word again."""

    offenders: list[str] = []
    for path in sorted((REPO_ROOT / "src/metabrowser").rglob("*.py")):
        if any(path == source or source in path.parents for source in _PROVIDER_SOURCES):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        offenders += [
            f"{path.relative_to(REPO_ROOT)}:{node.lineno}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Compare) and _compares_provider_words(node)
        ]
    assert offenders == []


def test_the_host_check_fails_on_a_planted_comparison() -> None:
    """The check reads the comparisons the host used to make."""

    for planted in (
        'meta.watch_state == "running"',
        'meta.watch_mode in {"native", "polling"}',
        "meta.watch_reason == other.watch_reason",
    ):
        node = ast.parse(planted, mode="eval").body
        assert isinstance(node, ast.Compare)
        assert _compares_provider_words(node), planted
    member = ast.parse("meta.watch_state is WatchState.RUNNING", mode="eval").body
    assert isinstance(member, ast.Compare)
    assert not _compares_provider_words(member)
