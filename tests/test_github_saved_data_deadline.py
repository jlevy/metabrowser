"""The page waits for a clear longer than the clear waits for the cache's lock.

``Reset saved data`` posts one clear, which every surface's button joins, and the page
stops waiting for it at ``SAVED_DATA_CLEAR_TIMEOUT_MS``. The server's clear waits for
the store's maintenance lock, as long as :class:`~metabrowser.cache.local_sqlite.DirLock`
waits when it is not told otherwise, and answers when it has the lock or when that wait
ends. Were the page's deadline the shorter, a clear that waited its turn behind a slow
holder would be reported as failed and then happen all the same.

The two numbers are written in two languages, so nothing but this holds them together.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path
from typing import Any

import pytest

import metabrowser
from metabrowser.builtin_plugins.github import pull_list
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import clear_pulls
from metabrowser.cache import local_sqlite
from metabrowser.cache.local_sqlite import DIR_LOCK_TIMEOUT_S, DirLock
from tests.cache_home_fixture import (
    FixtureSource,
    _stage_and_publish_source,  # pyright: ignore[reportPrivateUsage]
    build_empty_home,
)
from tests.github_pull_fixture import CANONICAL, FETCHED_AT, generated_item, seed_catalog
from tests.provider_store_support import (
    leases_released,  # noqa: F401  # pyright: ignore[reportUnusedImport]
)

_SHELL = Path(metabrowser.__file__).parent / "static" / "plugin-sdk-views.js"
_DEADLINE = re.compile(r"^ *const SAVED_DATA_CLEAR_TIMEOUT_MS = ([0-9][0-9_]*);$", re.MULTILINE)


def _page_deadline_ms() -> int:
    """How long the page waits for a clear, as its source says it."""

    found: list[str] = _DEADLINE.findall(_SHELL.read_text(encoding="utf-8"))
    assert len(found) == 1, (
        "SAVED_DATA_CLEAR_TIMEOUT_MS is no longer one whole number of milliseconds in "
        f"{_SHELL.name}, so nothing compares it with the wait for the cache's lock"
    )
    return int(found[0].replace("_", ""))


@pytest.mark.usefixtures("leases_released")
def test_the_page_outwaits_a_clear_that_waited_for_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every lock a clear takes gives up before the page gives up on the clear."""

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    home = tmp_path / "home"
    source = FixtureSource("https", CANONICAL)
    build_empty_home(home)
    _stage_and_publish_source(home, source, opened=False)
    repository = ListedRepository(home, source.slug, "octo", "demo")
    seed_catalog(repository, [generated_item(1)])
    waits: list[float] = []
    asked = inspect.signature(DirLock.__init__)

    class Watched(DirLock):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            bound = asked.bind(self, *args, **kwargs)
            bound.apply_defaults()
            waits.append(bound.arguments["timeout_s"])
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(local_sqlite, "DirLock", Watched)
    assert clear_pulls(home, source.slug) > 0

    assert waits == [DIR_LOCK_TIMEOUT_S], "a clear takes one lock, with the wait of any other"
    assert _page_deadline_ms() > max(waits) * 1000
