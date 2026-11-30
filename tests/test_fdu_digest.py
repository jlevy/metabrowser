"""The digest differential: fdu answers each corpus as the Python provider does, but for
the routes ``DIGEST_DIFFERENCES`` names, each with its bead.

``devtools/inventory_digest.py`` digests the inventory-backed routes for each provider in
a fresh process; this runs it on every corpus ``tests/fdu_digest_corpora.py`` builds and
holds the routes that differ to the checked-in list exactly, so a new difference fails
and so does one fixed without removing its entry. The module skips where fdu is not
installed (``tests/fdu_lane.py``); ``make test-fdu`` runs it.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from devtools import inventory_digest
from metabrowser.inventory_engine.selection import InventoryProvider
from tests.fdu_digest_corpora import CORPORA
from tests.fdu_lane import require_fdu
from tests.provider_differences import DIGEST_DIFFERENCES

require_fdu()

# How long one provider may take to finish a corpus's scan: the slowest test here, two
# fresh processes on the copy of this repository, took 4.4 s in all (2026-11-30), and this
# leaves room for a loaded machine inside the suite's per-test budget.
_INDEX_TIMEOUT_S = 20.0


@pytest.mark.parametrize("corpus", sorted(CORPORA))
def test_fdu_digests_each_corpus_as_python_does_but_for_its_listed_differences(
    tmp_path: Path, corpus: str
) -> None:
    root = CORPORA[corpus](tmp_path)
    as_of_ns = time.time_ns()
    results = [
        inventory_digest.digest_in_fresh_process(
            root, provider.value, inventory_digest.ROUTES, _INDEX_TIMEOUT_S, as_of_ns=as_of_ns
        )
        for provider in (InventoryProvider.PYTHON, InventoryProvider.FDU)
    ]
    expected = {
        route
        for entry in DIGEST_DIFFERENCES.get(InventoryProvider.FDU, ())
        if entry.corpus == corpus
        for route in entry.routes
    }
    assert set(inventory_digest.mismatched_routes(results)) == expected
