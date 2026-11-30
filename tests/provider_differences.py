"""What a provider other than the reference does not do yet, each with the bead that
tracks it: the expected-difference list.

The conformance registry and the product suites run against whichever provider
``METABROWSER_INVENTORY_PROVIDER`` selects. A case listed here for that provider is
marked a strict expected failure when, and only when, that provider is selected
(:func:`pytest_collection_modifyitems`, which ``tests/conftest.py`` registers): it must
still fail there, so a difference fixed without removing its entry fails the lane as an
unexpected pass, and the list can only shrink as each bead lands. Every other provider's
run of the same case is untouched, the default lane's included.

An entry names a test function, all of its parametrizations included, the bead that
tracks the difference, and why the provider differs. ``tests/test_provider_differences.py``
holds every entry to a test that exists, is not marked ``python_provider`` (which serves
the Python provider whatever the run selects), and a bead in the project's form.

``DIGEST_DIFFERENCES`` is the same list for the digest differential
(``devtools/inventory_digest.py``): the routes, by corpus, whose answers a provider's
digest is expected to differ on from the Python provider's. ``make test-fdu`` compares
the built corpora against it exactly, in ``tests/test_fdu_digest.py``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import pytest

from devtools.inventory_digest import ROUTES
from metabrowser.inventory_engine.selection import (
    INVENTORY_PROVIDER_ENV,
    InventoryProvider,
    parse_inventory_provider,
)
from tests.provider_lane import PYTHON_PROVIDER_MARKER


@dataclass(frozen=True, slots=True)
class ExpectedDifference:
    """One test a provider is expected to fail, and why."""

    test: str
    """The test function, as ``tests/<module>.py::<function>``."""
    bead: str
    reason: str


EXPECTED_DIFFERENCES: Final[Mapping[InventoryProvider, tuple[ExpectedDifference, ...]]] = {
    InventoryProvider.FDU: (
        ExpectedDifference(
            "tests/test_inventory_provider_contract.py::"
            "test_provider_budget_counts_regular_files_and_stops_when_they_reach_it",
            "mb-8lc3",
            "fdu stops past max_files rather than at it: a tree holding exactly max_files "
            "regular files reads as complete",
        ),
        ExpectedDifference(
            "tests/test_inventory_provider_contract.py::"
            "test_provider_answers_an_unlisted_directory_with_an_empty_final_page",
            "mb-nri8",
            "the case holds discovery below the root, and fdu has no discovery gate there "
            "(F18), so the backend refuses the gate at open",
        ),
        ExpectedDifference(
            "tests/test_inventory_provider_contract.py::"
            "test_provider_reads_during_discovery_mark_pending_aggregates_and_unknown_presence",
            "mb-nri8",
            "the case holds discovery at a directory below the root, which fdu has no "
            "discovery gate for (F18)",
        ),
        ExpectedDifference(
            "tests/test_inventory_provider_contract.py::"
            "test_provider_observes_live_changes_through_its_own_change_stream",
            "mb-nri8",
            "the case makes changes while discovery is held below the root, which fdu has "
            "no discovery gate for (F18); test_fdu_observes_live_changes_through_its_own_"
            "change_stream runs its other steps against fdu",
        ),
        ExpectedDifference(
            "tests/test_inventory_provider_contract.py::"
            "test_provider_observes_live_changes_beside_an_unreadable_directory",
            "mb-tp2a",
            "fdu's observed open fails outright at a directory it cannot read (Permission "
            "denied), so the adapter reopens the root unobserved, its watcher failed with "
            "D5's ready, stale, and observation_gap, and no change anywhere in the root "
            "reaches its change stream; fdu does not yet watch around such a directory",
        ),
        ExpectedDifference(
            "tests/test_inventory_provider_contract.py::"
            "test_provider_observes_links_to_a_directory_removed_and_retargeted",
            "mb-oeiz",
            "fdu's watcher is notify's (8.2.0), which follows a link to a directory and gives "
            "the link and the directory one inotify watch, then removes that watch when the "
            "link is removed, so changes in the directory stop arriving, as the Python "
            "provider's do",
        ),
        ExpectedDifference(
            "tests/test_inventory_seams.py::"
            "test_a_deeper_gate_lets_discovery_publish_everything_before_it",
            "mb-nri8",
            "fdu has no discovery gate below the root (F18)",
        ),
        ExpectedDifference(
            "tests/test_browser_inventory_api.py::"
            "test_api_tree_uses_pending_inventory_without_filesystem_fallback",
            "mb-nri8",
            "the route test holds discovery below the root, and fdu has no discovery gate "
            "there (F18)",
        ),
        ExpectedDifference(
            "tests/test_perturbed_provider.py::"
            "test_replay_capacity_turns_an_older_resume_into_a_reset",
            "mb-urh5",
            "the wrapper shrinks replay by shrinking the provider's change queue to one slot, "
            "and fdu's journal cannot be smaller than its 64 KiB floor "
            "(NATIVE_MIN_JOURNAL_BYTES), which keeps both refreshes, so the older resume "
            "replays instead of resetting; replay capacity is the provider's budget (D8)",
        ),
        ExpectedDifference(
            "tests/test_browser_lifespan_e2e.py::"
            "test_watcher_detects_new_file_after_walker_completes",
            "mb-2pkb",
            "the case asks for polling observation, and fdu has no polling observer (F20), "
            "so the root is served unobserved with an observation gap (D5)",
        ),
    ),
}


@dataclass(frozen=True, slots=True)
class DigestDifference:
    """The routes of one differential corpus whose digests a provider differs on."""

    corpus: str
    routes: frozenset[str]
    bead: str
    reason: str


# The routes whose answers follow ignore rules: every route the digest reads but the
# index metadata, which counts every file and folder, ignored or not.
_IGNORE_ROUTES: Final = frozenset(ROUTES) - {"/api/index/meta"}

DIGEST_DIFFERENCES: Final[Mapping[InventoryProvider, tuple[DigestDifference, ...]]] = {
    InventoryProvider.FDU: (
        DigestDifference(
            "no-repo",
            _IGNORE_ROUTES,
            "mb-8u6t",
            "outside a Git repository the Python provider applies no .gitignore, and fdu "
            "applies every .gitignore below the root; which rule holds is D2",
        ),
        DigestDifference(
            "repo-subdirectory",
            _IGNORE_ROUTES,
            "mb-77tq",
            "serving a repository subdirectory, the Python provider applies the .gitignore "
            "files above the served root and fdu reads none of them (F21, under D2)",
        ),
        DigestDifference(
            "directory-glob",
            frozenset(
                {
                    "/api/tree?depth=3",
                    "/api/tree?depth=3&group_by=type",
                    "/api/rollup?path=&depth=3",
                    "/api/recent?window=all",
                }
            ),
            "mb-8u6t",
            "a rule matching what is inside a directory, such as **/gen/**, ignores the "
            "directory itself too for git check-ignore and the Python provider, and only "
            "what is inside it for fdu, so the directory reads unignored there",
        ),
        DigestDifference(
            "backslash",
            frozenset({"/api/catalog"}),
            "mb-pvc4",
            "fdu's portable grammar does not escape a POSIX backslash, so its catalog "
            "orders such a name by another spelling (F2, D10)",
        ),
    ),
}


def selected_provider() -> InventoryProvider | None:
    """The provider the environment selects, or ``None`` when the variable names none
    (``tests/inventory_harness.py`` reads it the same way)."""

    return parse_inventory_provider(os.environ.get(INVENTORY_PROVIDER_ENV, ""))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark the selected provider's expected differences as strict expected failures."""

    provider = selected_provider()
    if provider is None:
        return
    expected = {entry.test: entry for entry in EXPECTED_DIFFERENCES.get(provider, ())}
    if not expected:
        return
    for item in items:
        entry = expected.get(item.nodeid.partition("[")[0])
        # A python_provider test is served the Python provider whatever the run selects.
        if entry is not None and item.get_closest_marker(PYTHON_PROVIDER_MARKER) is None:
            item.add_marker(
                pytest.mark.xfail(
                    strict=True,
                    reason=f"expected {provider.value} difference ({entry.bead}): {entry.reason}",
                )
            )


__all__ = [
    "DIGEST_DIFFERENCES",
    "EXPECTED_DIFFERENCES",
    "DigestDifference",
    "ExpectedDifference",
    "pytest_collection_modifyitems",
    "selected_provider",
]
