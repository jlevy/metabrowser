"""The page waits for a GitHub source's answer longer than the server can take to give it.

The repository header, Activity, Releases, and Contributors each read saved GitHub data
and ask for it to be refreshed, and the page stops waiting for either answer at
``GITHUB_SOURCE_REQUEST_TIMEOUT_MS``. Neither answer waits for GitHub: a read answers from
the store, and an ask is acknowledged once its job is admitted. What either can wait for
is the store. A request that finds this build's store unborn beside an earlier version's
waits :data:`~metabrowser.builtin_plugins.github.provider_seed.SEED_READ_WAIT_S` for the
store's lock, held by whoever is carrying the catalog over, and any read can then wait
out SQLite's busy timeout behind a writer. Were the page's deadline the shorter, a request
that waited its turn would be reported as failed with its answer on the way.

The numbers are written in two languages, so nothing but this holds them together.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path
from typing import Any

import pytest

import metabrowser
from metabrowser.builtin_plugins.github import pull_list
from metabrowser.builtin_plugins.github.provider_seed import SEED_READ_WAIT_S
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.cache.local_sqlite import BUSY_TIMEOUT_MS, DirLock
from metabrowser.cache.paths import legacy_pulls_directory, source_pulls_catalog
from tests.cache_home_fixture import (
    FixtureSource,
    _stage_and_publish_source,  # pyright: ignore[reportPrivateUsage]
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    Origin,
    account,
    clone_checkout,
    generated_item,
    install_fake_gh,
    repo_metadata_entries,
    seed_catalog,
)
from tests.provider_store_support import (
    built_apart,
    leases_released,  # noqa: F401  # pyright: ignore[reportUnusedImport]
)
from tests.test_github_repo_metadata import _serving  # pyright: ignore[reportPrivateUsage]

_SHELL = Path(metabrowser.__file__).parent / "static" / "plugin-sdk-views.js"
_DEADLINE = re.compile(
    r"^ *const GITHUB_SOURCE_REQUEST_TIMEOUT_MS = ([0-9][0-9_]*);$", re.MULTILINE
)
SOURCE = FixtureSource("https", CANONICAL)
#: The four sources' routes; each is read at its own name and asked at ``<name>-refresh``.
ROUTES = ("repo-metadata", "activity", "releases", "contributors")
#: How long the stand-in GitHub takes to answer. A job writes only what GitHub answered,
#: so no job reaches the store's lock while its ask is being acknowledged.
GITHUB_ANSWERS_AFTER_MS = 500


def page_deadline_ms() -> int:
    """How long the page waits for one answer of a GitHub source, as its source says it."""

    found: list[str] = _DEADLINE.findall(_SHELL.read_text(encoding="utf-8"))
    assert len(found) == 1, (
        "GITHUB_SOURCE_REQUEST_TIMEOUT_MS is no longer one whole number of milliseconds in "
        f"{_SHELL.name}, so nothing compares it with the server's waits for the store"
    )
    return int(found[0].replace("_", ""))


@pytest.mark.usefixtures("leases_released")
@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_the_page_outwaits_a_request_that_waited_for_the_stores_lock(
    method: str,
    route: str,
    pull_origin: Origin,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each source's read and ask, first to a store still unborn, takes one lock for a
    read's wait, and the page's deadline is past that wait and a busy database after it."""

    home = tmp_path / "home"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)

    def earlier_catalog(apart: ListedRepository) -> None:
        seed_catalog(apart, [generated_item(1)])

    built_apart(
        ListedRepository(home, SOURCE.slug, "octo", "demo"),
        legacy_pulls_directory(SOURCE.slug),
        earlier_catalog,
    )
    catalog = home / source_pulls_catalog(SOURCE.slug)
    assert not catalog.exists()
    answers = {
        "auth": account(),
        "api": repo_metadata_entries(pull_origin),
        "api_failure": None,
        "latency_ms": [[".*", GITHUB_ANSWERS_AFTER_MS]],
    }
    for key, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(key, value)
    waits: list[float] = []
    asked = inspect.signature(DirLock.__init__)
    construct = DirLock.__init__

    def watched(self: DirLock, *args: Any, **kwargs: Any) -> None:
        bound = asked.bind(self, *args, **kwargs)
        bound.apply_defaults()
        waits.append(bound.arguments["timeout_s"])
        construct(self, *args, **kwargs)

    monkeypatch.setattr(DirLock, "__init__", watched)
    with _serving(checkout) as client:
        if method == "GET":
            answer = client.get(f"/api/plugin/github/{route}")
        else:
            answer = client.post(
                f"/api/plugin/github/{route}-refresh",
                json={},
                headers={"origin": "http://testserver"},
            )
        taken = list(waits)

    assert answer.status_code in (200, 202), answer.text
    assert catalog.exists(), "the request carried the earlier catalog into this build's store"
    assert taken == [SEED_READ_WAIT_S], "a request takes one lock, with a read's wait for it"
    assert page_deadline_ms() > max(taken) * 1000 + BUSY_TIMEOUT_MS
